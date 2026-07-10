"""
MELK LED Controller daemon entry point.

Starts the D-Bus service, initializes the event loop, and optionally
auto-connects to a configured device.
"""

import asyncio
import logging
import signal
import sys
import threading

from melk_led.config.settings import load_settings
from melk_led.service.dbus_service import create_dbus_service

logger = logging.getLogger(__name__)


def setup_logging() -> None:
    """Configure logging for the daemon."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stderr,
    )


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

        # Auto-connect if configured
        if settings.device.auto_connect and settings.device.address:
            logger.info("Auto-connecting to %s...", settings.device.address)
            try:
                service.Connect(settings.device.address)
            except Exception as exc:
                logger.error("Auto-connect failed: %s", exc)

        # Run the GLib main loop for D-Bus
        from gi.repository import GLib
        main_loop = GLib.MainLoop()

        # Handle shutdown signals
        def _shutdown(signum: int, frame: object) -> None:
            logger.info("Received signal %d, shutting down...", signum)
            # Disconnect device gracefully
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
