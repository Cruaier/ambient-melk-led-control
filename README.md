# Ambient MELK LED Control

A Linux-based solution to control **MELK-OA** (ELK-BLEDOM family) Bluetooth LED strips with ambient screen color mode and a KDE Plasma 6 widget.

## Features

- **Power Control** — Turn LED strips on/off via Bluetooth Low Energy
- **Direct Mode** — Set static colors (RGB) and brightness
- **Ambient Mode** — Automatically sync LED color to your screen content (Wayland-compatible)
- **Plasma 6 Widget** — Control everything from your KDE panel
- **CLI Tool** — Full command-line interface for scripting and headless usage

## Architecture

```
┌─────────────┐  ┌─────────────┐
│ Plasma 6    │  │   CLI Tool  │
│ Widget      │  │  melk-led   │
└──────┬──────┘  └──────┬──────┘
       │  D-Bus Session │
       │      Bus       │
┌──────┴────────────────┴──────┐
│     melk-led-daemon          │
│  org.melkled.Controller      │
├──────────────────────────────┤
│  BLE Manager  │  Ambient     │
│  (bleak)      │  Engine      │
│               │  (PipeWire)  │
└───────┬───────┴──────┬───────┘
        │              │
   Bluetooth      Screen Capture
        │         (xdg-portal)
   ┌────┴────┐
   │ MELK-OA │
   │ LED     │
   └─────────┘
```

## Requirements

- **Linux** with Bluetooth Low Energy support (BlueZ ≥ 5.55)
- **Python** ≥ 3.10
- **PipeWire** and **xdg-desktop-portal** (for ambient mode on Wayland)
- **KDE Plasma 6** (for the widget; optional)

## Quick Start

### Installation

```bash
git clone https://github.com/Cruaier/ambient-melk-led-control.git
cd ambient-melk-led-control

# Standard installation (includes Plasma widget)
bash scripts/install.sh

# Installation without the Plasma widget (e.g. for non-KDE environments)
bash scripts/install.sh --skip-plasma
```

The install script will:

1. Install the Python package (in a virtual environment)
2. Install the systemd service running as a user service
3. Install the Plasma 6 widget (optional)
4. Create a default config at `~/.config/melk-led/config.yaml`

### Uninstallation

```bash
# Remove the service, virtual environment, CLI symlinks, and Plasma widget
bash scripts/uninstall.sh

# Also remove user configuration at ~/.config/melk-led
bash scripts/uninstall.sh --purge-config
```

## Usage

### CLI

```bash
# Discover devices
melk-led scan

# Connect to your LED strip
melk-led connect AA:BB:CC:DD:EE:FF

# Connect and save it for daemon auto-connect on startup
melk-led connect --auto-connect AA:BB:CC:DD:EE:FF

# Power on
melk-led on

# Set a color
melk-led color 255 0 128
melk-led color "#ff0080"

# Set brightness
melk-led brightness 75

# Start ambient mode
melk-led ambient

# Stop ambient mode
melk-led ambient --stop

# Check status
melk-led status
```

## Configuration

Edit `~/.config/melk-led/config.yaml`:

```yaml
device:
  address: "AA:BB:CC:DD:EE:FF" # Your device's BLE address
  auto_connect: true
  reconnect_interval: 30

ambient:
  fps: 10 # Update rate (1-60)
  algorithm: "dominant" # "average" or "dominant"
  smoothing: 0.3 # Transition smoothing (0.0-1.0)

bluetooth:
  scan_timeout: 10
  write_uuid: "auto" # Auto-detect or specify UUID

system:
  # Also applies before sleep and hibernation.
  turn_off_on_suspend_or_shutdown: true
```

`system.turn_off_on_suspend_or_shutdown` defaults to `true`. Set it to `false` to leave the LEDs unchanged when the computer shuts down, sleeps, or hibernates.

All settings can be overridden via environment variables with the `MELK_LED_` prefix:

```bash
MELK_LED_DEVICE_ADDRESS=AA:BB:CC:DD:EE:FF
MELK_LED_AMBIENT_FPS=15
MELK_LED_AMBIENT_ALGORITHM=average
```

## Supported Devices

Any BLE LED controller from the ELK-BLEDOM family:

| Device Prefix                 | Status       |
| ----------------------------- | ------------ |
| MELK-OA\*                     | ✅ Supported |
| MELK-OC*, MELK-OF*, MELK-OG\* | ✅ Supported |
| ELK-BLEDOM, ELK-BLEDOB        | ✅ Supported |
| ELK-BULB, ELK-BTC, ELK-LAMPL  | ✅ Supported |
| LEDBLE, LED-                  | ✅ Supported |
| JACKYLED, XROCKER             | ✅ Supported |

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

MIT
