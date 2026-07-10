"""
ELK-BLEDOM / MELK-OA 9-byte BLE command builders.

Protocol reference (reverse-engineered by open-source community):
  - Header: 0x7e
  - Footer: 0xef
  - Format: 7e [b1] [b2] [b3] [b4] [b5] [b6] [b7] ef

Service UUID:         0000fff0-0000-1000-8000-00805f9b34fb
Write Characteristic: 0000fff3-0000-1000-8000-00805f9b34fb  (or 0000ffe1-...)
Read Characteristic:  0000fff4-0000-1000-8000-00805f9b34fb  (or 0000ffe2-...)
"""

# BLE UUIDs
SERVICE_UUID = "0000fff0-0000-1000-8000-00805f9b34fb"

WRITE_UUIDS = [
    "0000fff3-0000-1000-8000-00805f9b34fb",
    "0000ffe1-0000-1000-8000-00805f9b34fb",
]

READ_UUIDS = [
    "0000fff4-0000-1000-8000-00805f9b34fb",
    "0000ffe2-0000-1000-8000-00805f9b34fb",
]

# Protocol constants
HEADER = 0x7E
FOOTER = 0xEF
COMMAND_LENGTH = 9


def _build_command(
    b1: int, b2: int, b3: int, b4: int, b5: int, b6: int, b7: int
) -> bytes:
    """Build a 9-byte command packet with header and footer."""
    return bytes([HEADER, b1, b2, b3, b4, b5, b6, b7, FOOTER])


def build_power_on() -> bytes:
    """Build the power-on command.

    Returns:
        9-byte command: 7e 00 04 f0 00 01 ff 00 ef
    """
    return _build_command(0x00, 0x04, 0xF0, 0x00, 0x01, 0xFF, 0x00)


def build_power_off() -> bytes:
    """Build the power-off command.

    Returns:
        9-byte command: 7e 00 04 00 00 00 ff 00 ef
    """
    return _build_command(0x00, 0x04, 0x00, 0x00, 0x00, 0xFF, 0x00)


def build_set_color(r: int, g: int, b: int) -> bytes:
    """Build a static color command.

    Args:
        r: Red component (0-255).
        g: Green component (0-255).
        b: Blue component (0-255).

    Returns:
        9-byte command: 7e 00 05 03 RR GG BB 00 ef
    """
    r = max(0, min(255, r))
    g = max(0, min(255, g))
    b = max(0, min(255, b))
    return _build_command(0x00, 0x05, 0x03, r, g, b, 0x00)


def build_set_brightness(level: int) -> bytes:
    """Build a brightness command.

    Args:
        level: Brightness level (0-100), mapped to 0x00-0x64.

    Returns:
        9-byte command: 7e 00 01 ZZ 00 00 00 00 ef
    """
    level = max(0, min(100, level))
    return _build_command(0x00, 0x01, level, 0x00, 0x00, 0x00, 0x00)


def build_init_melk() -> list[bytes]:
    """Build MELK-specific initialization commands.

    MELK devices may require these init commands on first connection.
    These are shorter (3-byte payloads) but we pad them to keep the
    interface consistent. Some MELK devices accept these as raw writes.

    Returns:
        List of initialization command byte sequences.
    """
    return [
        bytes([0x7E, 0x07, 0x83]),
        bytes([0x7E, 0x04, 0x04]),
    ]
