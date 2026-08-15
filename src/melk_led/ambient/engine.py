"""
Ambient mode engine — the main loop that ties screen capture to LED color.

Continuously captures frames, extracts the dominant color, smooths
transitions, and sends the resulting color to the LED controller.
"""

import asyncio
import logging
from typing import Callable

from melk_led.ambient.analyzer import extract_color, smooth_color
from melk_led.ambient.capture import ScreenCapture
from melk_led.ble.controller import LEDController

logger = logging.getLogger(__name__)


class AmbientEngine:
    """Runs the ambient lighting loop.

    Captures screen frames at a configurable FPS, extracts the dominant
    color, and sends it to the LED controller with smooth transitions.
    """

    def __init__(
        self,
        controller: LEDController,
        fps: int = 10,
        algorithm: str = "dominant",
        smoothing: float = 0.3,
        downscale_width: int = 100,
        on_color_change: Callable[[int, int, int], None] | None = None,
    ) -> None:
        """Initialize the ambient engine.

        Args:
            controller: LEDController instance to send colors to.
            fps: Target frames per second.
            algorithm: Color extraction algorithm ("average" or "dominant").
            smoothing: Smoothing factor for transitions (0.0-1.0).
            downscale_width: Frame downscale width for analysis.
            on_color_change: Optional callback when color changes.
        """
        self._controller = controller
        self._fps = fps
        self._algorithm = algorithm
        self._smoothing = smoothing
        self._downscale_width = downscale_width
        self._on_color_change = on_color_change

        self._capture: ScreenCapture | None = None
        self._task: asyncio.Task | None = None
        self._running = False
        self._current_color: tuple[int, int, int] = (0, 0, 0)
        self._target_color: tuple[int, int, int] | None = None
        self._reported_first_frame = False
        self._missing_frame_count = 0
        self._write_in_progress = False
        self.capture_screen = ""
        self.last_error = ""

    @property
    def is_running(self) -> bool:
        """Check if the ambient loop is currently active."""
        return self._running

    @property
    def current_color(self) -> tuple[int, int, int]:
        """Get the current ambient color being displayed."""
        return self._current_color

    async def start(self, force_prompt: bool = False) -> bool:
        """Start the ambient capture loop.

        Returns:
            True if started successfully.
        """
        if self._running:
            logger.warning("Ambient engine already running")
            return True

        # Initialize screen capture
        self._capture = ScreenCapture()
        if not await self._capture.initialize(force_prompt=force_prompt):
            self.last_error = (
                self._capture.last_error or "Failed to initialize screen capture"
            )
            logger.error(self.last_error)
            return False

        self.capture_screen = self._capture.capture_screen
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info(
            "Ambient engine started (fps=%d, algorithm=%s)",
            self._fps,
            self._algorithm,
        )
        return True

    async def stop(self, cleanup: bool = True) -> None:
        """Stop the ambient capture loop.

        Args:
            cleanup: Release the screen-capture session. System power events
                defer it until after the BLE power-off command is sent.
        """
        self._running = False

        if self._task:
            if not self._write_in_progress:
                self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

        if cleanup:
            await self.cleanup()

        logger.info("Ambient engine stopped")

    async def cleanup(self) -> None:
        """Release the screen-capture session after the loop has stopped."""
        if self._capture:
            await self._capture.cleanup()
            self._capture = None
        self.capture_screen = ""

    async def _loop(self) -> None:
        """Main ambient loop — capture, analyze, send."""
        interval = 1.0 / self._fps

        while self._running:
            loop_start = asyncio.get_event_loop().time()

            try:
                # Capture frame
                capture = self._capture
                if capture is None:
                    break
                frame = await capture.capture_frame()
                if frame is None:
                    self._missing_frame_count += 1
                    if self._missing_frame_count == self._fps:
                        logger.warning(
                            "Ambient capture produced no frames for ~1 second"
                        )
                    await asyncio.sleep(interval)
                    continue

                if not self._reported_first_frame:
                    self._reported_first_frame = True
                    logger.info(
                        "Ambient capture received first frame: shape=%s", frame.shape
                    )

                target_color = await asyncio.to_thread(
                    extract_color,
                    frame,
                    algorithm=self._algorithm,
                    downscale_width=self._downscale_width,
                    previous_color=self._target_color,
                )
                self._target_color = target_color
                if not self._running:
                    break

                # Smooth transition
                new_color = smooth_color(
                    self._current_color,
                    target_color,
                    factor=self._smoothing,
                )

                # Only send if color actually changed
                if new_color != self._current_color:
                    self._current_color = new_color
                    self._write_in_progress = True
                    try:
                        sent = await self._controller.set_color(*new_color)
                    finally:
                        self._write_in_progress = False
                    if not sent:
                        logger.warning(
                            "Ambient color write failed: RGB(%d, %d, %d)", *new_color
                        )

                    if self._on_color_change:
                        self._on_color_change(*new_color)

            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.error("Ambient loop error: %s", exc)

            # Maintain target FPS
            elapsed = asyncio.get_event_loop().time() - loop_start
            sleep_time = max(0, interval - elapsed)
            if sleep_time > 0:
                await asyncio.sleep(sleep_time)

    def update_settings(
        self,
        fps: int | None = None,
        algorithm: str | None = None,
        smoothing: float | None = None,
    ) -> None:
        """Update ambient settings without restarting.

        Args:
            fps: New target FPS.
            algorithm: New color algorithm.
            smoothing: New smoothing factor.
        """
        if fps is not None:
            self._fps = max(1, min(60, fps))
        if algorithm is not None and algorithm != self._algorithm:
            self._algorithm = algorithm
            self._target_color = None
        if smoothing is not None:
            self._smoothing = max(0.0, min(1.0, smoothing))
