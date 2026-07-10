"""
High-level LED controller combining protocol commands with BLE connection.

Provides a clean API for controlling MELK-OA / ELK-BLEDOM LED strips:
power on/off, set color, and brightness.
"""

import asyncio
import logging

from melk_led.ble.connection import BLEConnection
from melk_led.protocol import commands

logger = logging.getLogger(__name__)


class LEDController:
    """High-level controller for a MELK-OA / ELK-BLEDOM LED device.

    Wraps BLEConnection with the ELK-BLEDOM protocol to provide
    intuitive methods for controlling the LED strip.
    """

    def __init__(self, connection: BLEConnection) -> None:
        """Initialize the controller with an existing BLE connection.

        Args:
            connection: A BLEConnection instance (connected or not).
        """
        self._conn = connection
        self._write_lock = asyncio.Lock()

    @property
    def is_connected(self) -> bool:
        """Check if the underlying BLE connection is active."""
        return self._conn.is_connected

    @property
    def address(self) -> str:
        """Get the BLE MAC address of the connected device."""
        return self._conn.address

    async def connect(self) -> bool:
        """Connect to the LED device.

        Returns:
            True if connection was successful.
        """
        return await self._conn.connect()

    async def disconnect(self) -> None:
        """Disconnect from the LED device."""
        await self._conn.disconnect()

    async def power_on(self) -> bool:
        """Turn the LEDs on.

        Returns:
            True if the command was sent successfully.
        """
        logger.info("Powering on LEDs")
        async with self._write_lock:
            return await self._conn.write(commands.build_power_on())

    async def power_off(self) -> bool:
        """Turn the LEDs off.

        Returns:
            True if the command was sent successfully.
        """
        logger.info("Powering off LEDs")
        async with self._write_lock:
            return await self._conn.write(commands.build_power_off())

    async def set_color(self, r: int, g: int, b: int) -> bool:
        """Set a static RGB color.

        Args:
            r: Red component (0-255).
            g: Green component (0-255).
            b: Blue component (0-255).

        Returns:
            True if the command was sent successfully.
        """
        logger.info("Setting color to RGB(%d, %d, %d)", r, g, b)
        async with self._write_lock:
            return await self._conn.write(commands.build_set_color(r, g, b))

    async def set_brightness(self, level: int) -> bool:
        """Set the brightness level.

        Args:
            level: Brightness (0-100).

        Returns:
            True if the command was sent successfully.
        """
        logger.info("Setting brightness to %d%%", level)
        async with self._write_lock:
            return await self._conn.write(commands.build_set_brightness(level))

    async def initialize_melk(self) -> bool:
        """Send MELK-specific initialization commands.

        Some MELK devices require these commands on first connection
        before they will respond to standard commands.

        Returns:
            True if all init commands were sent successfully.
        """
        logger.info("Sending MELK initialization sequence")
        async with self._write_lock:
            for cmd in commands.build_init_melk():
                success = await self._conn.write(cmd)
                if not success:
                    logger.error("MELK init sequence failed")
                    return False
                await asyncio.sleep(0.1)  # Small delay between init commands
        logger.info("MELK initialization complete")
        return True
