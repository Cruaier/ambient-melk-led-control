"""
BLE device discovery for MELK-OA / ELK-BLEDOM LED controllers.

Scans for nearby BLE devices and filters by known name prefixes.
"""

import asyncio
import logging

from bleak import BleakScanner
from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData

logger = logging.getLogger(__name__)

# Known device name prefixes for compatible controllers
KNOWN_PREFIXES = (
    "MELK",
    "ELK-BLE",
    "ELK-BULB",
    "ELK-BTC",
    "ELK-LAMPL",
    "LEDBLE",
    "LED-",
    "JACKYLED",
    "XROCKER",
    "DMRRBA",
)


class DeviceInfo:
    """Discovered BLE LED controller device."""

    def __init__(self, address: str, name: str, rssi: int | None = None) -> None:
        self.address = address
        self.name = name
        self.rssi = rssi

    def __repr__(self) -> str:
        rssi_str = f", rssi={self.rssi}" if self.rssi is not None else ""
        return f"DeviceInfo(address='{self.address}', name='{self.name}'{rssi_str})"

    def __str__(self) -> str:
        rssi_str = f" ({self.rssi} dBm)" if self.rssi is not None else ""
        return f"{self.name} [{self.address}]{rssi_str}"


def _is_compatible_device(device: BLEDevice, adv_data: AdvertisementData) -> bool:
    """Check if a discovered device matches known LED controller prefixes."""
    name = device.name or adv_data.local_name or ""
    return any(name.upper().startswith(prefix.upper()) for prefix in KNOWN_PREFIXES)


async def scan_for_devices(timeout: float = 10.0) -> list[DeviceInfo]:
    """Scan for compatible MELK-OA / ELK-BLEDOM BLE devices.

    Args:
        timeout: Scan duration in seconds.

    Returns:
        List of discovered DeviceInfo objects, sorted by signal strength.
    """
    logger.info("Scanning for MELK/ELK-BLEDOM devices (%.1fs timeout)...", timeout)
    discovered: list[DeviceInfo] = []

    def _detection_callback(device: BLEDevice, adv_data: AdvertisementData) -> None:
        if _is_compatible_device(device, adv_data):
            name = device.name or adv_data.local_name or "Unknown"
            info = DeviceInfo(
                address=device.address,
                name=name,
                rssi=adv_data.rssi,
            )
            # Avoid duplicates
            if not any(d.address == info.address for d in discovered):
                logger.info("Found: %s", info)
                discovered.append(info)

    scanner = BleakScanner(detection_callback=_detection_callback)
    await scanner.start()
    await asyncio.sleep(timeout)
    await scanner.stop()

    # Sort by signal strength (strongest first)
    discovered.sort(key=lambda d: d.rssi or -999, reverse=True)

    logger.info("Scan complete. Found %d device(s).", len(discovered))
    return discovered
