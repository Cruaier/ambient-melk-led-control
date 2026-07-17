"""
BLE connection manager for MELK-OA / ELK-BLEDOM LED controllers.

Handles connecting, disconnecting, reconnecting, and writing GATT
characteristics. Automatically detects the correct write UUID.
"""

import asyncio
import logging

from bleak import BleakClient, BleakScanner
from bleak.backends.service import BleakGATTServiceCollection

from melk_led.protocol.commands import WRITE_UUIDS

logger = logging.getLogger(__name__)


def _format_exception(exc: Exception) -> str:
    message = str(exc)
    return f"{type(exc).__name__}: {message}" if message else type(exc).__name__


class ConnectionError(Exception):
    """Raised when a BLE connection operation fails."""


class BLEConnection:
    """Manages a single BLE connection to a MELK-OA device.

    This class handles:
    - Connecting to a device by MAC address
    - Auto-detecting the correct write characteristic UUID
    - Writing commands with optional retry logic
    - Disconnection and cleanup
    - Auto-reconnection on connection loss
    """

    def __init__(
        self,
        address: str,
        write_uuid: str = "auto",
        connect_timeout: float = 60.0,
        on_disconnect: callable = None,
    ) -> None:
        """Initialize the connection manager.

        Args:
            address: BLE MAC address of the target device.
            write_uuid: Specific write UUID to use, or "auto" to detect.
            connect_timeout: Timeout in seconds for BLE connection attempts.
            on_disconnect: Optional callback invoked on unexpected disconnect.
        """
        self.address = address
        self._configured_write_uuid = write_uuid
        self._connect_timeout = connect_timeout
        self._on_disconnect_cb = on_disconnect
        self._write_uuid: str | None = None
        self._client: BleakClient | None = None
        self._connected = False
        self._lock = asyncio.Lock()

    @property
    def is_connected(self) -> bool:
        """Check if currently connected to the device."""
        return (
            self._connected and self._client is not None and self._client.is_connected
        )

    async def connect(self) -> bool:
        """Establish a BLE connection to the device.

        Returns:
            True if connection was successful.

        Raises:
            ConnectionError: If connection fails.
        """
        async with self._lock:
            if self.is_connected:
                logger.debug("Already connected to %s", self.address)
                return True

            logger.info("Connecting to %s...", self.address)
            try:
                device = await BleakScanner.find_device_by_address(
                    self.address,
                    timeout=10.0,
                )
                if device is None:
                    raise ConnectionError(
                        f"Device {self.address} was not found during scan"
                    )

                self._client = BleakClient(
                    device,
                    disconnected_callback=self._on_disconnect,
                    timeout=self._connect_timeout,
                )
                await self._client.connect()
                self._connected = True

                # Detect write UUID
                self._write_uuid = await self._detect_write_uuid(self._client.services)
                if not self._write_uuid:
                    await self._client.disconnect()
                    self._connected = False
                    raise ConnectionError(
                        f"No compatible write characteristic found on {self.address}. "
                        "Device may not be a MELK/ELK-BLEDOM controller."
                    )

                logger.info(
                    "Connected to %s (write UUID: %s)",
                    self.address,
                    self._write_uuid,
                )
                return True

            except Exception as exc:
                self._connected = False
                self._client = None
                reason = _format_exception(exc)
                logger.error("Failed to connect to %s: %s", self.address, reason)
                raise ConnectionError(f"Connection failed: {reason}") from exc

    async def disconnect(self) -> None:
        """Disconnect from the device."""
        async with self._lock:
            client = self._client
            self._connected = False
            self._client = None
            self._write_uuid = None

            if client and client.is_connected:
                logger.info("Disconnecting from %s...", self.address)
                try:
                    await client.disconnect()
                except Exception as exc:
                    logger.warning("Error during disconnect: %s", exc)

    async def write(self, data: bytes, retries: int = 2) -> bool:
        """Write data to the device's write characteristic.

        Args:
            data: Byte sequence to write.
            retries: Number of retry attempts on failure.

        Returns:
            True if write was successful.
        """
        for attempt in range(retries + 1):
            if not self.is_connected:
                logger.warning("Not connected. Cannot write to %s.", self.address)
                return False

            try:
                await self._client.write_gatt_char(
                    self._write_uuid,
                    data,
                    response=False,  # Write-without-response for stability
                )
                logger.debug(
                    "Wrote %d bytes to %s: %s",
                    len(data),
                    self.address,
                    data.hex(" "),
                )
                return True

            except Exception as exc:
                logger.warning(
                    "Write attempt %d/%d failed: %s",
                    attempt + 1,
                    retries + 1,
                    exc,
                )
                if attempt < retries:
                    await asyncio.sleep(0.1 * (attempt + 1))

        logger.error("All write attempts failed for %s", self.address)
        return False

    async def _detect_write_uuid(
        self, services: BleakGATTServiceCollection
    ) -> str | None:
        """Detect the correct write characteristic UUID.

        If a specific UUID was configured, validate it exists.
        Otherwise, try known UUIDs in order.

        Returns:
            The detected write UUID string, or None if not found.
        """
        if self._configured_write_uuid != "auto":
            # Validate the configured UUID exists on the device
            for service in services:
                for char in service.characteristics:
                    if char.uuid == self._configured_write_uuid:
                        return self._configured_write_uuid
            logger.warning(
                "Configured write UUID %s not found on device",
                self._configured_write_uuid,
            )
            return None

        # Auto-detect: try known UUIDs
        available_uuids = set()
        for service in services:
            for char in service.characteristics:
                available_uuids.add(char.uuid)

        for uuid in WRITE_UUIDS:
            if uuid in available_uuids:
                logger.debug("Auto-detected write UUID: %s", uuid)
                return uuid

        logger.warning(
            "No known write UUID found. Available: %s",
            available_uuids,
        )
        return None

    def _on_disconnect(self, client: BleakClient) -> None:
        """Callback invoked when the BLE device disconnects unexpectedly."""
        if client is not self._client:
            return

        logger.warning("Device %s disconnected.", self.address)
        self._connected = False
        self._client = None
        self._write_uuid = None
        if self._on_disconnect_cb:
            try:
                self._on_disconnect_cb()
            except Exception as exc:
                logger.debug("on_disconnect callback error: %s", exc)
