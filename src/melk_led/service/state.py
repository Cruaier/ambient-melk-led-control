"""
Internal state model for the MELK LED Controller.

Tracks the current state of the LED device and provides change
notifications via callbacks.
"""

import logging
from dataclasses import dataclass, field
from typing import Callable

from dasbus.typing import Bool, List, Str, UInt32, get_variant

logger = logging.getLogger(__name__)


@dataclass
class LEDState:
    """Represents the full state of the LED controller.

    All state is maintained internally (write-only BLE protocol —
    we never read state from the device).
    """

    is_powered: bool = False
    mode: str = "off"  # "off", "direct", "ambient"
    color: tuple[int, int, int] = (255, 255, 255)
    brightness: int = 100

    connected_device: str = ""
    available_devices: list[str] = field(default_factory=list)
    capture_screen: str = ""
    last_error: str = ""

    def to_dict(self) -> dict:
        """Convert state to a D-Bus serializable dictionary.

        Each value is wrapped with get_variant so dasbus can
        correctly marshal it into a GLib.Variant (a{sv}).
        """
        return {
            "is_powered": get_variant(Bool, self.is_powered),
            "mode": get_variant(Str, self.mode),
            "color_r": get_variant(UInt32, self.color[0]),
            "color_g": get_variant(UInt32, self.color[1]),
            "color_b": get_variant(UInt32, self.color[2]),
            "brightness": get_variant(UInt32, self.brightness),
            "connected_device": get_variant(Str, self.connected_device),
            "available_devices": get_variant(List[Str], self.available_devices),
            "capture_screen": get_variant(Str, self.capture_screen),
            "last_error": get_variant(Str, self.last_error),
        }


class StateManager:
    """Manages internal state and emits change notifications.

    Acts as the single source of truth for the LED device state.
    Provides methods for each state mutation and notifies listeners.
    """

    def __init__(self) -> None:
        self._state = LEDState()
        self._on_change_callbacks: list[Callable[[LEDState], None]] = []

    @property
    def state(self) -> LEDState:
        """Get the current state (read-only reference)."""
        return self._state

    def on_change(self, callback: Callable[[LEDState], None]) -> None:
        """Register a callback for state changes.

        Args:
            callback: Function called with the new state on each change.
        """
        self._on_change_callbacks.append(callback)

    def _notify(self) -> None:
        """Notify all registered listeners of a state change."""
        for cb in self._on_change_callbacks:
            try:
                cb(self._state)
            except Exception as exc:
                logger.error("State change callback error: %s", exc)

    def set_powered(self, powered: bool) -> None:
        """Update power state."""
        self._state.is_powered = powered
        if powered and self._state.mode == "off":
            self._state.mode = "direct"
        elif not powered:
            self._state.mode = "off"
            self._state.capture_screen = ""
        self._notify()

    def set_color(self, r: int, g: int, b: int) -> None:
        """Update the current color."""
        self._state.color = (r, g, b)
        self._state.mode = "direct"
        self._state.capture_screen = ""
        self._notify()

    def set_brightness(self, level: int) -> None:
        """Update the brightness level."""
        self._state.brightness = max(0, min(100, level))
        self._notify()

    def set_ambient_mode(self, active: bool, capture_screen: str = "") -> None:
        """Toggle ambient mode and track its active capture source."""
        if active:
            self._state.mode = "ambient"
            self._state.capture_screen = capture_screen
        else:
            self._state.mode = "direct" if self._state.is_powered else "off"
            self._state.capture_screen = ""
        self._notify()

    def set_ambient_color(self, r: int, g: int, b: int) -> None:
        """Update the current ambient color (does not change mode)."""
        self._state.color = (r, g, b)
        # No _notify() here — ambient color updates are high-frequency
        # and the D-Bus service emits AmbientColorChanged separately.

    def set_connected_device(self, address: str) -> None:
        """Update the connected device address."""
        self._state.connected_device = address
        self._state.last_error = ""
        self._notify()

    def set_disconnected(self) -> None:
        """Mark the device as disconnected without forgetting desired LED state."""
        self._state.connected_device = ""
        self._state.capture_screen = ""
        self._notify()

    def set_error(self, message: str) -> None:
        """Store the last user-visible daemon error."""
        self._state.last_error = message
        self._notify()

    def set_available_devices(self, devices: list[str]) -> None:
        """Update the list of discovered devices."""
        self._state.available_devices = devices
        self._notify()
