"""
Configuration loader for the MELK LED Controller daemon.

Loads settings from YAML config file with defaults and environment
variable overrides.

Config file search order:
  1. Path specified by MELK_LED_CONFIG environment variable
  2. ~/.config/melk-led/config.yaml
  3. /etc/melk-led/config.yaml
  4. Built-in defaults
"""

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)


def _clamp(value: int | float, low: int | float, high: int | float) -> int | float:
    return max(low, min(high, value))


# Default config file locations (in priority order)
CONFIG_PATHS = [
    Path.home() / ".config" / "melk-led" / "config.yaml",
    Path("/etc/melk-led/config.yaml"),
]


@dataclass
class DeviceConfig:
    """BLE device connection settings."""

    address: str = ""
    auto_connect: bool = True
    reconnect_interval: int = 30


@dataclass
class AmbientConfig:
    """Ambient mode settings."""

    fps: int = 10
    algorithm: str = "dominant"
    smoothing: float = 0.3
    downscale_width: int = 100


@dataclass
class BluetoothConfig:
    """Bluetooth communication settings."""

    scan_timeout: int = 10
    connect_timeout: int = 60
    write_uuid: str = "auto"


@dataclass
class SystemConfig:
    """Settings for host power-state changes."""

    turn_off_on_suspend_or_shutdown: bool = True


@dataclass
class Settings:
    """Root configuration container."""

    device: DeviceConfig = field(default_factory=DeviceConfig)
    ambient: AmbientConfig = field(default_factory=AmbientConfig)
    bluetooth: BluetoothConfig = field(default_factory=BluetoothConfig)
    system: SystemConfig = field(default_factory=SystemConfig)


def _find_config_file() -> Path | None:
    """Find the first available config file.

    Checks the MELK_LED_CONFIG environment variable first,
    then the standard locations.

    Returns:
        Path to the config file, or None if not found.
    """
    env_path = os.environ.get("MELK_LED_CONFIG")
    if env_path:
        path = Path(env_path)
        if path.is_file():
            return path
        logger.warning("MELK_LED_CONFIG points to non-existent file: %s", env_path)

    for path in CONFIG_PATHS:
        if path.is_file():
            return path

    return None


def _apply_env_overrides(settings: Settings) -> None:
    """Apply environment variable overrides to settings.

    Environment variables use the prefix MELK_LED_ and follow the
    structure: MELK_LED_{SECTION}_{KEY}

    Examples:
        MELK_LED_DEVICE_ADDRESS=AA:BB:CC:DD:EE:FF
        MELK_LED_AMBIENT_FPS=15
        MELK_LED_AMBIENT_ALGORITHM=average
        MELK_LED_BLUETOOTH_SCAN_TIMEOUT=20
    """
    env_map = {
        "MELK_LED_DEVICE_ADDRESS": ("device", "address", str),
        "MELK_LED_DEVICE_AUTO_CONNECT": (
            "device",
            "auto_connect",
            lambda v: v.lower() in ("true", "1", "yes"),
        ),
        "MELK_LED_DEVICE_RECONNECT_INTERVAL": ("device", "reconnect_interval", int),
        "MELK_LED_AMBIENT_FPS": ("ambient", "fps", int),
        "MELK_LED_AMBIENT_ALGORITHM": ("ambient", "algorithm", str),
        "MELK_LED_AMBIENT_SMOOTHING": ("ambient", "smoothing", float),
        "MELK_LED_AMBIENT_DOWNSCALE_WIDTH": ("ambient", "downscale_width", int),
        "MELK_LED_BLUETOOTH_SCAN_TIMEOUT": ("bluetooth", "scan_timeout", int),
        "MELK_LED_BLUETOOTH_CONNECT_TIMEOUT": ("bluetooth", "connect_timeout", int),
        "MELK_LED_BLUETOOTH_WRITE_UUID": ("bluetooth", "write_uuid", str),
        "MELK_LED_SYSTEM_TURN_OFF_ON_SUSPEND_OR_SHUTDOWN": (
            "system",
            "turn_off_on_suspend_or_shutdown",
            lambda v: v.lower() in ("true", "1", "yes"),
        ),
    }

    for env_key, (section, attr, converter) in env_map.items():
        value = os.environ.get(env_key)
        if value is not None:
            try:
                section_obj = getattr(settings, section)
                setattr(section_obj, attr, converter(value))
                logger.debug("Applied env override: %s=%s", env_key, value)
            except (ValueError, TypeError) as exc:
                logger.warning("Invalid env override %s=%s: %s", env_key, value, exc)


def _writable_config_path() -> Path:
    """Return the config path used for saving user settings."""
    env_path = os.environ.get("MELK_LED_CONFIG")
    return Path(env_path) if env_path else CONFIG_PATHS[0]


def save_auto_connect_device(settings: Settings, address: str) -> Path:
    """Persist the device address and enable auto-connect."""
    config_path = _writable_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)

    data = {}
    if config_path.is_file():
        with open(config_path) as f:
            data = yaml.safe_load(f) or {}

    device = data.setdefault("device", {})
    device["address"] = address
    device["auto_connect"] = True

    with open(config_path, "w") as f:
        yaml.safe_dump(data, f, sort_keys=False)

    settings.device.address = address
    settings.device.auto_connect = True
    return config_path


def _validate_settings(settings: Settings) -> None:
    """Clamp user-provided config to safe runtime ranges."""
    settings.device.reconnect_interval = int(
        _clamp(settings.device.reconnect_interval, 1, 3600)
    )

    settings.ambient.fps = int(_clamp(settings.ambient.fps, 1, 60))
    if settings.ambient.algorithm not in ("average", "dominant"):
        logger.warning(
            "Invalid ambient algorithm %r; using 'dominant'",
            settings.ambient.algorithm,
        )
        settings.ambient.algorithm = "dominant"
    settings.ambient.smoothing = float(_clamp(settings.ambient.smoothing, 0.0, 1.0))
    settings.ambient.downscale_width = int(
        _clamp(settings.ambient.downscale_width, 1, 1000)
    )

    settings.bluetooth.scan_timeout = int(
        _clamp(settings.bluetooth.scan_timeout, 1, 300)
    )
    settings.bluetooth.connect_timeout = int(
        _clamp(settings.bluetooth.connect_timeout, 1, 300)
    )


def load_settings() -> Settings:
    """Load settings from config file with defaults and env overrides.

    Returns:
        Fully resolved Settings instance.
    """
    settings = Settings()

    # Load from config file
    config_path = _find_config_file()
    if config_path:
        logger.info("Loading config from %s", config_path)
        try:
            with open(config_path) as f:
                data = yaml.safe_load(f) or {}

            # Device settings
            if "device" in data:
                dev = data["device"]
                if "address" in dev:
                    settings.device.address = str(dev["address"])
                if "auto_connect" in dev:
                    settings.device.auto_connect = bool(dev["auto_connect"])
                if "reconnect_interval" in dev:
                    settings.device.reconnect_interval = int(dev["reconnect_interval"])

            # Ambient settings
            if "ambient" in data:
                amb = data["ambient"]
                if "fps" in amb:
                    settings.ambient.fps = int(amb["fps"])
                if "algorithm" in amb:
                    settings.ambient.algorithm = str(amb["algorithm"])
                if "smoothing" in amb:
                    settings.ambient.smoothing = float(amb["smoothing"])
                if "downscale_width" in amb:
                    settings.ambient.downscale_width = int(amb["downscale_width"])

            # Bluetooth settings
            if "bluetooth" in data:
                bt = data["bluetooth"]
                if "scan_timeout" in bt:
                    settings.bluetooth.scan_timeout = int(bt["scan_timeout"])
                if "connect_timeout" in bt:
                    settings.bluetooth.connect_timeout = int(bt["connect_timeout"])
                if "write_uuid" in bt:
                    settings.bluetooth.write_uuid = str(bt["write_uuid"])

            # System power-state settings
            if "system" in data:
                system = data["system"]
                if "turn_off_on_suspend_or_shutdown" in system:
                    settings.system.turn_off_on_suspend_or_shutdown = str(
                        system["turn_off_on_suspend_or_shutdown"]
                    ).lower() in ("true", "1", "yes")

        except Exception as exc:
            logger.error("Failed to load config from %s: %s", config_path, exc)
    else:
        logger.info("No config file found; using defaults")

    # Apply environment variable overrides (highest priority)
    _apply_env_overrides(settings)
    _validate_settings(settings)

    return settings
