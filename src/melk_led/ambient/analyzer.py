"""
Dominant color extraction from screen captures.

Supports two algorithms:
- Average: Simple mean RGB of all pixels (fast, good for uniform screens)
- Dominant: K-means clustering to find the most prominent color (better quality)
"""

import logging

import numpy as np

logger = logging.getLogger(__name__)

_DOMINANT_SWITCH_RATIO = 1.15
_DOMINANT_TRACK_DISTANCE = 80
_DOMINANT_MIN_ACCENT_SHARE = 0.10
_DOMINANT_MIN_ACCENT_CHROMA = 24


def downscale_frame(frame: np.ndarray, target_width: int = 100) -> np.ndarray:
    """Downscale a frame for faster color analysis.

    Uses simple slicing (nearest-neighbor) to avoid heavy dependencies.

    Args:
        frame: Input frame of shape (H, W, 3).
        target_width: Desired width; height is scaled proportionally.

    Returns:
        Downscaled frame.
    """
    h, w = frame.shape[:2]
    if w <= target_width:
        return frame

    scale = target_width / w
    target_height = max(1, int(h * scale))

    # Nearest-neighbor downscale via slicing
    row_indices = np.linspace(0, h - 1, target_height, dtype=int)
    col_indices = np.linspace(0, w - 1, target_width, dtype=int)
    return frame[np.ix_(row_indices, col_indices)]


def extract_average_color(frame: np.ndarray) -> tuple[int, int, int]:
    """Extract the average color from a frame.

    Fast and simple — works well when the screen has a uniform hue.

    Args:
        frame: RGB frame of shape (H, W, 3).

    Returns:
        Tuple of (R, G, B) average values (0-255 each).
    """
    pixels = frame.reshape(-1, 3).astype(np.float64)
    avg = pixels.mean(axis=0)
    return int(avg[0]), int(avg[1]), int(avg[2])


def _select_dominant_cluster(
    centers: np.ndarray,
    counts: np.ndarray,
    previous_color: tuple[int, int, int] | None,
) -> int:
    """Select a stable, perceptually useful dominant cluster.

    >>> centers = np.array([[220.0, 20.0, 20.0], [20.0, 20.0, 220.0]])
    >>> _select_dominant_cluster(centers, np.array([51, 49]), (20, 20, 220))
    1
    >>> _select_dominant_cluster(centers, np.array([65, 35]), (20, 20, 220))
    0
    >>> dark_scene = np.array([[8.0, 8.0, 8.0], [25.0, 45.0, 90.0], [220.0, 220.0, 220.0]])
    >>> _select_dominant_cluster(dark_scene, np.array([800, 150, 50]), None)
    1
    >>> _select_dominant_cluster(dark_scene, np.array([920, 40, 40]), None)
    0
    >>> split_accents = np.array([[8.0] * 3, [20.0, 40.0, 80.0], [80.0, 20.0, 20.0]])
    >>> _select_dominant_cluster(split_accents, np.array([88, 7, 5]), None)
    1
    >>> _select_dominant_cluster(np.array([[8.0] * 3, [60.0] * 3]), np.array([70, 30]), None)
    0
    """
    shares = counts / counts.sum()
    chroma = np.ptp(centers, axis=1)
    accent_mask = chroma >= _DOMINANT_MIN_ACCENT_CHROMA
    if shares[accent_mask].sum() >= _DOMINANT_MIN_ACCENT_SHARE:
        candidates = np.flatnonzero(accent_mask)
    else:
        candidates = np.arange(len(counts))

    winner = int(candidates[np.argmax(counts[candidates])])
    if previous_color is None:
        return winner

    distances = np.linalg.norm(
        centers - np.asarray(previous_color, dtype=np.float64), axis=1
    )
    incumbent = int(candidates[np.argmin(distances[candidates])])

    if (
        distances[incumbent] <= _DOMINANT_TRACK_DISTANCE
        and counts[winner] <= counts[incumbent] * _DOMINANT_SWITCH_RATIO
    ):
        return incumbent
    return winner


def extract_dominant_color(
    frame: np.ndarray,
    n_clusters: int = 5,
    previous_color: tuple[int, int, int] | None = None,
) -> tuple[int, int, int]:
    """Extract the dominant color using K-means clustering.

    Groups pixels into clusters and returns the largest substantial
    colorful cluster, falling back to the largest cluster for neutral
    scenes. This avoids letting darkness or gray UI overpower the scene mood.

    Args:
        frame: RGB frame of shape (H, W, 3).
        n_clusters: Number of color clusters for K-means.
        previous_color: Previous dominant result, used to stabilize near ties.

    Returns:
        Tuple of (R, G, B) dominant color values (0-255 each).
    """
    try:
        from sklearn.cluster import MiniBatchKMeans
    except ImportError:
        logger.warning("scikit-learn not available; falling back to average color")
        return extract_average_color(frame)

    pixels = frame.reshape(-1, 3).astype(np.float64)

    # Use MiniBatchKMeans for speed on potentially large pixel arrays
    kmeans = MiniBatchKMeans(
        n_clusters=n_clusters,
        n_init=1,
        max_iter=20,
        batch_size=min(1000, len(pixels)),
        random_state=42,
    )
    kmeans.fit(pixels)

    counts = np.bincount(kmeans.labels_, minlength=len(kmeans.cluster_centers_))
    dominant_idx = _select_dominant_cluster(
        kmeans.cluster_centers_, counts, previous_color
    )
    dominant = kmeans.cluster_centers_[dominant_idx]

    return int(dominant[0]), int(dominant[1]), int(dominant[2])


def extract_color(
    frame: np.ndarray,
    algorithm: str = "dominant",
    downscale_width: int = 100,
    previous_color: tuple[int, int, int] | None = None,
) -> tuple[int, int, int]:
    """Extract a representative color from a screen frame.

    This is the main entry point for color analysis. It downscales the
    frame and applies the selected algorithm.

    Args:
        frame: RGB frame of shape (H, W, 3).
        algorithm: "average" or "dominant".
        downscale_width: Width to downscale to before analysis.
        previous_color: Previous extracted color, used to stabilize dominant mode.

    Returns:
        Tuple of (R, G, B) color values (0-255 each).
    """
    # Downscale for performance
    small = downscale_frame(frame, target_width=downscale_width)

    if algorithm == "average":
        return extract_average_color(small)
    elif algorithm == "dominant":
        return extract_dominant_color(small, previous_color=previous_color)
    else:
        logger.warning("Unknown algorithm '%s', using 'dominant'", algorithm)
        return extract_dominant_color(small, previous_color=previous_color)


def smooth_color(
    current: tuple[int, int, int],
    target: tuple[int, int, int],
    factor: float = 0.3,
) -> tuple[int, int, int]:
    """Smooth color transition using exponential moving average.

    Prevents jarring color jumps by blending the current color toward
    the target color over multiple frames.

    Args:
        current: Current RGB color.
        target: Target RGB color.
        factor: Smoothing factor (0.0-1.0).
            0.0 = no change (fully smooth)
            1.0 = instant change (no smoothing)

    Returns:
        Smoothed RGB color.
    """
    factor = max(0.0, min(1.0, factor))
    r = int(current[0] + (target[0] - current[0]) * factor)
    g = int(current[1] + (target[1] - current[1]) * factor)
    b = int(current[2] + (target[2] - current[2]) * factor)
    return (r, g, b)
