"""
Dominant color extraction from screen captures.

Supports two algorithms:
- Average: Simple mean RGB of all pixels (fast, good for uniform screens)
- Dominant: K-means clustering to find the most prominent color (better quality)
"""

import logging

import numpy as np

logger = logging.getLogger(__name__)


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


def extract_dominant_color(
    frame: np.ndarray, n_clusters: int = 5
) -> tuple[int, int, int]:
    """Extract the dominant color using K-means clustering.

    Groups all pixels into clusters and returns the color of the
    largest cluster. More accurate than simple averaging for scenes
    with multiple distinct colors.

    Args:
        frame: RGB frame of shape (H, W, 3).
        n_clusters: Number of color clusters for K-means.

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

    # Find the cluster with the most pixels
    labels, counts = np.unique(kmeans.labels_, return_counts=True)
    dominant_idx = labels[np.argmax(counts)]
    dominant = kmeans.cluster_centers_[dominant_idx]

    return int(dominant[0]), int(dominant[1]), int(dominant[2])


def extract_color(
    frame: np.ndarray,
    algorithm: str = "dominant",
    downscale_width: int = 100,
) -> tuple[int, int, int]:
    """Extract a representative color from a screen frame.

    This is the main entry point for color analysis. It downscales the
    frame and applies the selected algorithm.

    Args:
        frame: RGB frame of shape (H, W, 3).
        algorithm: "average" or "dominant".
        downscale_width: Width to downscale to before analysis.

    Returns:
        Tuple of (R, G, B) color values (0-255 each).
    """
    # Downscale for performance
    small = downscale_frame(frame, target_width=downscale_width)

    if algorithm == "average":
        return extract_average_color(small)
    elif algorithm == "dominant":
        return extract_dominant_color(small)
    else:
        logger.warning("Unknown algorithm '%s', using 'dominant'", algorithm)
        return extract_dominant_color(small)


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
