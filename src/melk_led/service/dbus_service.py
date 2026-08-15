"""
D-Bus service for the MELK LED Controller.

Registers org.melkled.Controller on the session bus and exposes
methods for controlling the LED device. All clients (CLI, Plasma
widget) communicate through this interface.

Uses the dasbus library for D-Bus bindings.
"""

import asyncio
import logging
from concurrent.futures import TimeoutError as FutureTimeoutError
from typing import Any

from dasbus.connection import SessionMessageBus
from dasbus.identifier import DBusServiceIdentifier
from dasbus.server.interface import dbus_interface, dbus_signal
from dasbus.typing import Bool, List, Str, Structure, UInt32

from melk_led.ambient.engine import AmbientEngine
from melk_led.ble.connection import BLEConnection
from melk_led.ble.controller import LEDController
from melk_led.ble.scanner import scan_for_devices
from melk_led.config.settings import Settings, save_auto_connect_device
from melk_led.service.state import StateManager

logger = logging.getLogger(__name__)

# D-Bus service identity
DBUS_BUS_NAME = "org.melkled.Controller"
DBUS_OBJECT_PATH = "/org/melkled/Controller"
DBUS_INTERFACE = "org.melkled.Controller1"

MELK_LED = DBusServiceIdentifier(
    namespace=("org", "melkled"),
    service_version=1,
    message_bus=SessionMessageBus(),
)


@dbus_interface(DBUS_INTERFACE)
class MelkLEDInterface:
    """D-Bus interface for the MELK LED Controller.

    Provides methods for power control, color setting, ambient mode,
    device scanning, and connection management.
    """

    def __init__(
        self,
        settings: Settings,
        loop: asyncio.AbstractEventLoop,
    ) -> None:
        """Initialize the D-Bus interface.

        Args:
            settings: Application settings.
            loop: The asyncio event loop (for running async operations).
        """
        self._settings = settings
        self._loop = loop
        self._state = StateManager()
        self._controller: LEDController | None = None
        self._ambient: AmbientEngine | None = None
        self._auto_reconnect_enabled = bool(
            settings.device.auto_connect and settings.device.address
        )

        # Register state change handler
        self._state.on_change(self._on_state_changed)

    # ── D-Bus Methods ──────────────────────────────────────────────

    def PowerOn(self) -> Bool:
        """Turn the LEDs on."""
        if not self._ensure_connected():
            return False
        result = self._run_async(self._controller.power_on())
        if result:
            self._state.set_powered(True)
        return result

    def PowerOff(self) -> Bool:
        """Turn the LEDs off."""
        return self._power_off(cleanup_ambient=True)

    def SetColor(self, r: UInt32, g: UInt32, b: UInt32) -> Bool:
        """Set a static RGB color."""
        if not self._ensure_connected():
            return False

        # Stop ambient mode if running
        if self._ambient and self._ambient.is_running:
            self._run_async(self._ambient.stop())

        result = self._run_async(self._controller.set_color(r, g, b))
        if result:
            self._state.set_color(r, g, b)
        return result

    def SetBrightness(self, level: UInt32) -> Bool:
        """Set brightness level (0-100)."""
        if not self._ensure_connected():
            return False
        result = self._run_async(self._controller.set_brightness(level))
        if result:
            self._state.set_brightness(level)
        return result

    def StartAmbient(self) -> Bool:
        """Start ambient mode, reusing the saved portal selection."""
        return self._start_ambient(force_prompt=False)

    def ReselectCaptureScreen(self) -> Bool:
        """Show the portal picker again and restart ambient capture."""
        return self._start_ambient(force_prompt=True)

    def _start_ambient(self, force_prompt: bool) -> bool:
        if not self._ensure_connected():
            return False
        controller = self._controller
        if controller is None:
            return False

        if self._ambient and self._ambient.is_running:
            self._run_async(self._ambient.stop())
        if self._state.state.mode == "ambient":
            self._state.set_ambient_mode(False)

        if not self._state.state.is_powered:
            result = self._run_async(controller.power_on())
            if not result:
                self._state.set_error("Failed to power on before ambient mode")
                return False
            self._state.set_powered(True)

        self._ambient = AmbientEngine(
            controller=controller,
            fps=self._settings.ambient.fps,
            algorithm=self._settings.ambient.algorithm,
            smoothing=self._settings.ambient.smoothing,
            downscale_width=self._settings.ambient.downscale_width,
            on_color_change=self._on_ambient_color,
        )

        result = self._run_async(
            self._ambient.start(force_prompt=force_prompt), timeout=130
        )
        if result:
            self._state.set_error("")
            self._state.set_ambient_mode(True, self._ambient.capture_screen)
        else:
            last_error = (
                self._ambient.last_error or "Failed to initialize screen capture"
            )
            self._ambient = None
            self._state.set_error(last_error)
        return result

    def StopAmbient(self) -> Bool:
        """Stop ambient mode."""
        if self._ambient and self._ambient.is_running:
            self._run_async(self._ambient.stop())
            self._state.set_ambient_mode(False)
            return True
        return False

    def GetState(self) -> Structure:
        """Get the full current state as a dictionary."""
        return self._state.state.to_dict()

    def Scan(self) -> List[Str]:
        """Scan for MELK-OA devices and return their addresses."""
        timeout = self._settings.bluetooth.scan_timeout
        devices = self._run_async(scan_for_devices(timeout=timeout))
        addresses = [str(d) for d in devices]
        self._state.set_available_devices([d.address for d in devices])
        return addresses

    def Connect(self, address: Str) -> Bool:
        """Connect to a MELK-OA device by BLE address."""
        if (
            self._controller
            and self._controller.is_connected
            and self._controller.address.lower() == address.lower()
        ):
            return True

        logger.info("Connecting to %s...", address)
        if self._controller:
            self._disconnect(allow_reconnect=True)

        connect_timeout = self._settings.bluetooth.connect_timeout
        connection = BLEConnection(
            address=address,
            write_uuid=self._settings.bluetooth.write_uuid,
            connect_timeout=connect_timeout,
            on_disconnect=self._on_ble_disconnect,
        )
        controller = LEDController(connection)
        self._controller = controller

        try:
            result = self._run_async(controller.connect(), timeout=connect_timeout + 15)
            if result:
                if self._controller is not controller or not controller.is_connected:
                    self._state.set_error("Device disconnected during connection")
                    return False

                self._state.set_connected_device(address)

                self._run_async(controller.initialize_melk())
                if self._controller is not controller or not controller.is_connected:
                    self._state.set_error("Device disconnected during initialization")
                    return False

                if not self._restore_after_connect(controller):
                    self._state.set_error("Device disconnected during state restore")
                    return False

                self.DeviceConnected(address)
            return result
        except Exception as exc:
            reason = str(exc) or type(exc).__name__
            logger.error("Connection to %s failed: %s", address, reason, exc_info=True)
            if self._controller is controller:
                self._controller = None
            self._state.set_disconnected()
            self._state.set_error(reason)
            return False

    def SetAutoConnectDevice(self, address: Str) -> Bool:
        """Save a device address and enable daemon auto-connect."""
        try:
            path = save_auto_connect_device(self._settings, address)
            self._auto_reconnect_enabled = True
            logger.info("Saved auto-connect device %s to %s", address, path)
            return True
        except Exception as exc:
            logger.error("Failed to save auto-connect device %s: %s", address, exc)
            self._state.set_error(str(exc) or type(exc).__name__)
            return False

    def Disconnect(self) -> Bool:
        """Disconnect from the current device and pause automatic reconnects."""
        return self._disconnect(allow_reconnect=False)

    # ── D-Bus Signals ──────────────────────────────────────────────

    @dbus_signal
    def StateChanged(self, state: Structure) -> None:
        """Emitted on any state change."""
        ...

    @dbus_signal
    def DeviceConnected(self, address: Str) -> None:
        """Emitted when a device connects."""
        ...

    @dbus_signal
    def DeviceDisconnected(self) -> None:
        """Emitted when a device disconnects."""
        ...

    @dbus_signal
    def AmbientColorChanged(self, r: UInt32, g: UInt32, b: UInt32) -> None:
        """Emitted when the ambient color updates."""
        ...

    # ── Internal Helpers ───────────────────────────────────────────

    def _power_off_for_system_power_event(self) -> bool:
        """Turn off LEDs without waiting for screen-capture cleanup.

        logind allows only a short delay before completing suspend or shutdown.
        Cancelling ambient updates first prevents them from overwriting the
        power-off packet. Capture cleanup is scheduled afterward so it cannot
        delay that packet.
        """
        return self._power_off(cleanup_ambient=False)

    def _power_off(self, cleanup_ambient: bool) -> bool:
        """Stop ambient updates and send the LED power-off command."""
        if not self._ensure_connected():
            return False

        ambient = self._ambient
        if ambient:
            self._run_async(ambient.stop(cleanup=cleanup_ambient))
            self._ambient = None
        self._state.set_ambient_mode(False)

        controller = self._controller
        if controller is None:
            return False
        result = self._run_async(controller.power_off())
        if result:
            self._state.set_powered(False)
            if not cleanup_ambient:
                self._run_async(asyncio.sleep(0.25))

        if ambient and not cleanup_ambient:
            self._loop.call_soon_threadsafe(self._loop.create_task, ambient.cleanup())
        return result

    def _ensure_connected(self) -> bool:
        """Check that a controller is connected."""
        if self._controller is None or not self._controller.is_connected:
            logger.warning("No device connected")
            return False
        return True

    def _auto_connect(self) -> bool:
        """Connect to the configured device when automatic reconnect is armed."""
        if not self._auto_reconnect_enabled:
            return True
        if self._controller and self._controller.is_connected:
            return True
        return bool(self.Connect(self._settings.device.address))

    def _disconnect(self, allow_reconnect: bool) -> bool:
        """Disconnect while optionally keeping automatic reconnect armed."""
        self._auto_reconnect_enabled = allow_reconnect and bool(
            self._settings.device.auto_connect and self._settings.device.address
        )

        if self._ambient and self._ambient.is_running:
            self._run_async(self._ambient.stop())
        self._ambient = None

        if self._controller:
            self._run_async(self._controller.disconnect())
            self._controller = None

        self._state.set_disconnected()
        self.DeviceDisconnected()
        return True

    def _run_async(self, coro: Any, timeout: float = 30) -> Any:
        """Run an async coroutine from synchronous D-Bus handler context."""
        future = asyncio.run_coroutine_threadsafe(coro, self._loop)
        try:
            return future.result(timeout=timeout)
        except FutureTimeoutError as exc:
            future.cancel()
            raise TimeoutError(f"operation timed out after {timeout:g}s") from exc

    def _restore_after_connect(self, controller: LEDController) -> bool:
        """Restore the last desired LED state after a BLE reconnect."""
        state = self._state.state

        if state.is_powered:
            if not self._run_async(controller.power_on()):
                return False
            if not self._run_async(controller.set_brightness(state.brightness)):
                return False

            if state.mode == "ambient":
                self._ambient = AmbientEngine(
                    controller=controller,
                    fps=self._settings.ambient.fps,
                    algorithm=self._settings.ambient.algorithm,
                    smoothing=self._settings.ambient.smoothing,
                    downscale_width=self._settings.ambient.downscale_width,
                    on_color_change=self._on_ambient_color,
                )
                restored = bool(self._run_async(self._ambient.start(), timeout=130))
                if restored:
                    self._state.set_ambient_mode(True, self._ambient.capture_screen)
                return restored

            return bool(self._run_async(controller.set_color(*state.color)))

        return bool(self._run_async(controller.power_off()))

    def _on_state_changed(self, state: Any) -> None:
        """Handle internal state changes and emit D-Bus signal."""
        try:
            self.StateChanged(state.to_dict())
        except Exception as exc:
            logger.debug("Could not emit StateChanged signal: %s", exc)

    def _on_ambient_color(self, r: int, g: int, b: int) -> None:
        """Handle ambient color changes and emit D-Bus signal."""
        self._state.set_ambient_color(r, g, b)
        try:
            self.AmbientColorChanged(r, g, b)
        except Exception as exc:
            logger.debug("Could not emit AmbientColorChanged signal: %s", exc)

    def _on_ble_disconnect(self) -> None:
        """Handle unexpected BLE disconnection.

        Stops any running ambient engine, updates internal state,
        and emits the DeviceDisconnected signal so clients (widget, CLI)
        are notified that the device is gone.
        """
        logger.warning("BLE device disconnected unexpectedly")

        # Bleak invokes this callback on the asyncio thread, so stopping the
        # ambient engine must be scheduled rather than blocking that same loop.
        if self._ambient and self._ambient.is_running:
            ambient = self._ambient
            self._loop.call_soon_threadsafe(self._loop.create_task, ambient.stop())
            self._ambient = None

        self._controller = None
        self._state.set_disconnected()

        try:
            self.DeviceDisconnected()
        except Exception as exc:
            logger.debug("Could not emit DeviceDisconnected signal: %s", exc)


def create_dbus_service(
    settings: Settings,
    loop: asyncio.AbstractEventLoop,
) -> MelkLEDInterface:
    """Create and register the D-Bus service on the session bus.

    Args:
        settings: Application settings.
        loop: The asyncio event loop.

    Returns:
        The MelkLEDInterface instance.
    """
    bus = SessionMessageBus()

    interface = MelkLEDInterface(settings=settings, loop=loop)

    bus.publish_object(DBUS_OBJECT_PATH, interface)
    bus.register_service(DBUS_BUS_NAME)

    logger.info(
        "D-Bus service registered: %s at %s",
        DBUS_BUS_NAME,
        DBUS_OBJECT_PATH,
    )

    return interface
