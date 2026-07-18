"""
Wayland-compatible live screen capture via xdg-desktop-portal and PipeWire.

Captures whole monitors (all of them, if the user selects more than one) by
negotiating the ScreenCast portal ourselves (see `portal.py`) and using
`pipewire_capture.CaptureStream` for the actual frame grabbing.
"""

import asyncio
import logging

import numpy as np

from melk_led.ambient import portal

logger = logging.getLogger(__name__)

# Try to import pipewire-capture for the PipeWire frame grabbing.
_HAS_PIPEWIRE_CAPTURE = False
try:
    import pipewire_capture  # noqa: F401

    _HAS_PIPEWIRE_CAPTURE = True
except ImportError:
    logger.debug("pipewire-capture not available")

# Width each monitor is sampled down to before combining, so monitors of
# different resolutions contribute comparably to the extracted color.
_COMBINE_WIDTH = 128
_COMBINE_MAX_ROWS = 128


def _to_rgb(frame: np.ndarray) -> np.ndarray:
    """Convert a pipewire-capture BGRA frame to RGB."""
    if frame.ndim == 3 and frame.shape[2] == 4:
        return frame[:, :, [2, 1, 0]]  # BGRA -> RGB
    return frame


def combine_frames(frames: list[np.ndarray | None]) -> np.ndarray | None:
    """Stack per-monitor frames into a single RGB frame for color analysis.

    Each frame is sampled to a common width (and capped height) so monitors
    of differing resolutions contribute proportionally, then stacked.
    """
    parts = []
    for frame in frames:
        if frame is None:
            continue
        frame = _to_rgb(frame)
        h, w = frame.shape[:2]
        if h == 0 or w == 0:
            continue
        cols = np.linspace(0, w - 1, min(_COMBINE_WIDTH, w), dtype=int)
        if h > _COMBINE_MAX_ROWS:
            rows = np.linspace(0, h - 1, _COMBINE_MAX_ROWS, dtype=int)
            frame = frame[rows]
        parts.append(frame[:, cols])

    if not parts:
        return None
    if len(parts) == 1:
        return parts[0]
    # Force equal widths (differing only when a monitor is narrower than
    # _COMBINE_WIDTH) before stacking rows.
    target_w = min(p.shape[1] for p in parts)
    parts = [p[:, np.linspace(0, p.shape[1] - 1, target_w, dtype=int)] for p in parts]
    return np.vstack(parts)


class ScreenCapture:
    """Captures all selected monitors on Wayland via portal/PipeWire."""

    def __init__(self) -> None:
        self._session: portal.ScreenCastSession | None = None
        self._streams: list = []
        self._initialized = False
        self.capture_screen = ""
        self.last_error = ""

    async def initialize(self, force_prompt: bool = False) -> bool:
        """Negotiate the portal and start the PipeWire streams.

        The first time this runs it triggers the xdg-desktop-portal picker so
        the user can grant access to their monitor(s); a restore token is
        persisted so later runs skip the prompt.

        Returns:
            True if initialization succeeded.
        """
        if not _HAS_PIPEWIRE_CAPTURE:
            self.last_error = "PipeWire capture unavailable: install pipewire-capture"
            logger.error(self.last_error)
            return False

        try:
            # The portal picker blocks on user input, so run it off the loop.
            session = await asyncio.to_thread(portal.open_monitors, True, force_prompt)
        except portal.PortalError as exc:
            self.last_error = str(exc)
            logger.error("Screen capture init failed: %s", exc)
            return False

        try:
            streams = []
            for fd, node_id, width, height in session.streams:
                stream = pipewire_capture.CaptureStream(fd, node_id, width, height)
                stream.start()
                streams.append(stream)
        except Exception as exc:
            self.last_error = f"PipeWire stream start failed: {exc}"
            logger.error(self.last_error)
            session.close()
            return False

        self._session = session
        self._streams = streams
        self._initialized = True
        self.capture_screen = session.description
        self.last_error = ""
        logger.info("Screen capture initialized (%d monitor stream(s))", len(streams))
        return True

    @property
    def is_streaming(self) -> bool:
        """Return True when live PipeWire streams are active."""
        return bool(self._streams)

    async def capture_frame(self) -> np.ndarray | None:
        """Capture and combine one frame from every monitor.

        Returns:
            NumPy array of shape (H, W, 3) in RGB format, or None on failure.
        """
        if not self._initialized:
            logger.error("Screen capture not initialized. Call initialize() first.")
            return None

        try:
            frames = [stream.get_frame() for stream in self._streams]
        except Exception as exc:
            self.last_error = f"PipeWire frame capture failed: {exc}"
            logger.warning(self.last_error)
            return None
        return combine_frames(frames)

    async def cleanup(self) -> None:
        """Stop the streams and close the portal session."""
        for stream in self._streams:
            try:
                stream.stop()
            except Exception:
                pass
        self._streams = []
        if self._session is not None:
            self._session.close()
            self._session = None
        self._initialized = False
        self.capture_screen = ""
