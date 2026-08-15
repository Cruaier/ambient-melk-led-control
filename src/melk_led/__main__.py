"""
MELK LED Controller daemon entry point.

Starts the D-Bus service, initializes the event loop, and optionally
auto-connects to a configured device.
"""

import asyncio
import logging
import os
import signal
import sys
import threading

from melk_led.config.settings import load_settings
from melk_led.service.dbus_service import MelkLEDInterface, create_dbus_service

logger = logging.getLogger(__name__)


def setup_logging() -> None:
    """Configure logging for the daemon."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stderr,
    )


def _turn_off_for_system_power_event(service: MelkLEDInterface, event: str) -> None:
    """Turn off the LEDs before the host changes power state."""
    logger.info("System %s detected; turning off LEDs", event)
    try:
        if not service._power_off_for_system_power_event():
            logger.warning(
                "Could not turn off LEDs before %s: device is disconnected", event
            )
    except Exception as exc:
        logger.warning("Could not turn off LEDs before %s: %s", event, exc)


def main() -> None:
    """Main entry point for the MELK LED Controller daemon."""
    setup_logging()
    logger.info("Starting MELK LED Controller daemon")

    # Load configuration
    settings = load_settings()
    logger.info("Configuration loaded")

    # Create asyncio event loop in a background thread
    loop = asyncio.new_event_loop()
    loop_thread = threading.Thread(target=loop.run_forever, daemon=True)
    loop_thread.start()

    try:
        # Create and register D-Bus service
        service = create_dbus_service(settings=settings, loop=loop)

        # Run the GLib main loop for D-Bus
        from gi.repository import Gio, GLib

        main_loop = GLib.MainLoop()
        auto_connect = bool(settings.device.auto_connect and settings.device.address)
        shutdown_power_event_handled = False

        def _auto_connect(repeat: bool = True) -> bool:
            """Try once; repeat when invoked by the GLib retry timer."""
            try:
                if not service._auto_connect():
                    logger.warning(
                        "Will retry auto-connect to %s in %d seconds",
                        settings.device.address,
                        settings.device.reconnect_interval,
                    )
            except Exception as exc:
                logger.error("Auto-connect failed: %s", exc)
            return repeat

        if auto_connect:
            GLib.idle_add(_auto_connect, False)
            GLib.timeout_add_seconds(
                settings.device.reconnect_interval,
                _auto_connect,
            )

        # logind emits these before and after sleep and shutdown transitions.
        if settings.system.turn_off_on_suspend_or_shutdown or auto_connect:
            try:
                system_bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
                inhibitor_fd: int | None = None

                def _acquire_inhibitor() -> None:
                    nonlocal inhibitor_fd
                    try:
                        reply, fd_list = system_bus.call_with_unix_fd_list_sync(
                            "org.freedesktop.login1",
                            "/org/freedesktop/login1",
                            "org.freedesktop.login1.Manager",
                            "Inhibit",
                            GLib.Variant(
                                "(ssss)",
                                (
                                    "shutdown:sleep",
                                    "melk-led-daemon",
                                    "Turn off Bluetooth LEDs",
                                    "delay",
                                ),
                            ),
                            GLib.VariantType.new("(h)"),
                            Gio.DBusCallFlags.NONE,
                            -1,
                            None,
                            None,
                        )
                        inhibitor_fd = fd_list.get(reply.unpack()[0])
                    except GLib.Error as exc:
                        logger.warning("Could not inhibit system power events: %s", exc)

                def _release_inhibitor() -> None:
                    nonlocal inhibitor_fd
                    if inhibitor_fd is not None:
                        os.close(inhibitor_fd)
                        inhibitor_fd = None

                def _on_prepare_for_sleep(
                    _connection,
                    _sender_name,
                    _object_path,
                    _interface_name,
                    _signal_name,
                    parameters,
                ) -> None:
                    going_to_sleep = parameters.unpack()[0]
                    if going_to_sleep:
                        try:
                            if settings.system.turn_off_on_suspend_or_shutdown:
                                _turn_off_for_system_power_event(service, "sleep")
                        finally:
                            _release_inhibitor()
                        if auto_connect:
                            service._disconnect(allow_reconnect=True)
                    else:
                        _acquire_inhibitor()
                        if auto_connect:
                            logger.info(
                                "System resumed; reconnecting to configured device"
                            )
                            _auto_connect()

                system_bus.signal_subscribe(
                    "org.freedesktop.login1",
                    "org.freedesktop.login1.Manager",
                    "PrepareForSleep",
                    "/org/freedesktop/login1",
                    None,
                    Gio.DBusSignalFlags.NONE,
                    _on_prepare_for_sleep,
                )

                if settings.system.turn_off_on_suspend_or_shutdown:

                    def _on_prepare_for_shutdown(
                        _connection,
                        _sender_name,
                        _object_path,
                        _interface_name,
                        _signal_name,
                        parameters,
                    ) -> None:
                        nonlocal shutdown_power_event_handled
                        if parameters.unpack()[0] and not shutdown_power_event_handled:
                            shutdown_power_event_handled = True
                            try:
                                _turn_off_for_system_power_event(service, "shutdown")
                            finally:
                                _release_inhibitor()

                    system_bus.signal_subscribe(
                        "org.freedesktop.login1",
                        "org.freedesktop.login1.Manager",
                        "PrepareForShutdown",
                        "/org/freedesktop/login1",
                        None,
                        Gio.DBusSignalFlags.NONE,
                        _on_prepare_for_shutdown,
                    )

                _acquire_inhibitor()
            except GLib.Error as exc:
                logger.warning("Could not subscribe to logind power events: %s", exc)

        # Handle shutdown signals
        def _shutdown(signum: int, frame: object) -> None:
            nonlocal shutdown_power_event_handled
            logger.info("Received signal %d, shutting down...", signum)
            if (
                settings.system.turn_off_on_suspend_or_shutdown
                and not shutdown_power_event_handled
            ):
                shutdown_power_event_handled = True
                _turn_off_for_system_power_event(service, "shutdown")
            try:
                service.Disconnect()
            except Exception:
                pass
            main_loop.quit()

        signal.signal(signal.SIGTERM, _shutdown)
        signal.signal(signal.SIGINT, _shutdown)

        logger.info("Daemon ready. Listening on D-Bus session bus.")
        main_loop.run()

    except KeyboardInterrupt:
        logger.info("Interrupted, shutting down...")
    except Exception as exc:
        logger.error("Daemon error: %s", exc, exc_info=True)
        sys.exit(1)
    finally:
        # Stop the asyncio loop
        loop.call_soon_threadsafe(loop.stop)
        loop_thread.join(timeout=5)
        logger.info("Daemon stopped")


if __name__ == "__main__":
    main()
