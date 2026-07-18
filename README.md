# Ambient MELK LED Control

A Linux-based solution to control **MELK-OA** (ELK-BLEDOM family) Bluetooth LED lights with ambient screen color mode and a KDE Plasma 6 widget.

## Features

- **Power Control** — Turn LED lights on/off via Bluetooth Low Energy
- **Direct Mode** — Set static colors (RGB) and brightness
- **Ambient Mode** — Automatically sync LED color to your screen content (Wayland-compatible)
- **Plasma 6 Widget** — Control everything from your KDE panel
- **CLI Tool** — Full command-line interface for scripting and headless usage

## Plasma Widget

| Direct color control                                                       | Ambient screen capture                                                       |
| -------------------------------------------------------------------------- | ---------------------------------------------------------------------------- |
| ![Direct mode in the MELK LED Controller Plasma widget](assets/direct.png) | ![Ambient mode in the MELK LED Controller Plasma widget](assets/ambient.png) |

## Architecture

```
┌─────────────────┐  ┌───────────────┐
│ Plasma 6 Widget │  │ CLI: melk-led │
└──────┬──────────┘  └──────┬────────┘
       │  D-Bus Session     │
       │      Bus           │
┌──────┴────────────────────┴──────┐
│         melk-led-daemon          │
├──────────────────────────────────┤
│  BLE Manager    │ Ambient Engine │
│  (bleak)        │ (PipeWire)     │
└───────┬─────────┴────────┬───────┘
        │                  │
    Bluetooth        Screen Capture
        │             (xdg-portal)
 ┌──────┴──────┐
 │ MELK-OA LED │
 └─────────────┘
```

## Requirements

- **Linux** with Bluetooth Low Energy support (BlueZ ≥ 5.55) and a systemd user session
- **Python** ≥ 3.10 with `venv` support
- **PipeWire** and **xdg-desktop-portal** (for ambient mode on Wayland)
- **KDE Plasma 6** and `kpackagetool6` (for the widget; optional)

## Quick Start

### Installation

```bash
git clone https://github.com/Cruaier/ambient-melk-led-control.git
cd ambient-melk-led-control

# Standard installation (includes Plasma widget)
./scripts/install.sh

# Installation without the Plasma widget (e.g. for non-KDE environments)
./scripts/install.sh --skip-plasma
```

The install script will:

1. Install the Python package (in a virtual environment)
2. Install the systemd service running as a user service
3. Install the Plasma 6 widget (optional)
4. Create a default config at `~/.config/melk-led/config.yaml`

### Uninstallation

```bash
# Remove the service, virtual environment, CLI symlinks, and Plasma widget
./scripts/uninstall.sh

# Also remove user configuration at ~/.config/melk-led
./scripts/uninstall.sh --purge-config
```

## Usage

### CLI

```bash
# Discover devices
melk-led scan

# Connect to your LED strip
melk-led connect AA:BB:CC:DD:EE:FF

# Connect and save it for automatic startup/resume reconnection
melk-led connect --auto-connect AA:BB:CC:DD:EE:FF

# Power on or off
melk-led on
melk-led off

# Set a color
melk-led color 255 0 128
melk-led color "#ff0080"

# Set brightness
melk-led brightness 75

# Start ambient mode
melk-led ambient

# Stop ambient mode
melk-led ambient --stop

# Check status, or disconnect
melk-led status
melk-led disconnect
```

## Configuration

The installer creates `~/.config/melk-led/config.yaml`. It contains device auto-connect, ambient color extraction, Bluetooth timeout, and suspend/shutdown behavior settings. After editing it manually, restart the daemon:

```bash
systemctl --user restart melk-led-daemon
```

## Supported Devices

Device discovery recognizes these advertised name prefixes:

- `MELK`
- `ELK-BLE`
- `ELK-BULB`
- `ELK-BTC`
- `ELK-LAMPL`
- `LEDBLE`
- `LED-`
- `JACKYLED`
- `XROCKER`
- `DMRRBA`

Controllers must also use a compatible ELK-BLEDOM command protocol and writable GATT characteristic.

## Troubleshooting

### Device not found during scan

- Ensure the device is powered on and within Bluetooth range (~10m)
- Disconnect the device from any mobile app (only one connection at a time)
- Check Bluetooth is working: `bluetoothctl scan on`

### Ambient mode not working

- Ensure PipeWire is running: `systemctl --user status pipewire`
- Ensure xdg-desktop-portal is running: `systemctl --user status xdg-desktop-portal`
- Install the correct portal backend for your DE (e.g., `xdg-desktop-portal-kde`)
- Grant screen capture permission when prompted

## License

[MIT](LICENSE)
