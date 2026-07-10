#!/usr/bin/env bash
#
# MELK LED Controller — Installation Script
#
# Installs the Python package, systemd service, and optionally the Plasma 6 widget.
#
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WIDGET_SRC="$SCRIPT_DIR/plasma-widget/org.melkled.controller"
WIDGET_DEST="$HOME/.local/share/plasma/plasmoids/org.melkled.controller"
SERVICE_SRC="$SCRIPT_DIR/melk-led-daemon.service"
SERVICE_DEST="$HOME/.config/systemd/user/melk-led-daemon.service"
CONFIG_SRC="$SCRIPT_DIR/config.example.yaml"
CONFIG_DEST="$HOME/.config/melk-led/config.yaml"

SKIP_PLASMA=false

# Parse command line arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        --skip-plasma)
            SKIP_PLASMA=true
            shift
            ;;
        -h|--help)
            echo "Usage: $0 [--skip-plasma]"
            echo "  --skip-plasma  Skip installation of the KDE Plasma 6 widget"
            exit 0
            ;;
        *)
            echo "Unknown option: $1"
            echo "Usage: $0 [--skip-plasma]"
            exit 1
            ;;
    esac
done

echo "╭──────────────────────────────────────╮"
echo "│   MELK LED Controller — Installer    │"
echo "╰──────────────────────────────────────╯"
echo ""

# ── Step 1: Check Python and install Python package ───────────
echo "Checking Python installation..."
PYTHON_BIN=""
for cmd in python3 python; do
    if command -v "$cmd" &>/dev/null; then
        # Check if Python is version 3 and version >= 3.10
        if "$cmd" -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" &>/dev/null; then
            PYTHON_BIN="$cmd"
            break
        fi
    fi
done

if [ -z "$PYTHON_BIN" ]; then
    echo "Error: Python 3 (>= 3.10) is required but was not found." >&2
    exit 1
fi

echo "Installing Python package via virtual environment (venv)..."
VENV_DIR="$HOME/.local/share/melk-led/venv"
mkdir -p "$(dirname "$VENV_DIR")"

# Create virtual environment using the verified Python binary with system packages enabled
$PYTHON_BIN -m venv --system-site-packages "$VENV_DIR"

# Install package
"$VENV_DIR/bin/pip" install --upgrade pip
"$VENV_DIR/bin/pip" install "$SCRIPT_DIR"

# Create symlinks in ~/.local/bin
mkdir -p "$HOME/.local/bin"
ln -sf "$VENV_DIR/bin/melk-led-daemon" "$HOME/.local/bin/melk-led-daemon"
ln -sf "$VENV_DIR/bin/melk-led" "$HOME/.local/bin/melk-led"

echo "Python package installed in venv and symlinked to ~/.local/bin/"
echo ""

# ── Step 2: Install systemd service ───────────────────────────
echo "Installing systemd user service..."
mkdir -p "$(dirname "$SERVICE_DEST")"
cp "$SERVICE_SRC" "$SERVICE_DEST"
systemctl --user daemon-reload
echo "Service installed to $SERVICE_DEST"
echo ""

# ── Step 3: Install Plasma 6 widget ──────────────────────────
if [ "$SKIP_PLASMA" = true ]; then
    echo "Skipping Plasma 6 widget installation."
else
    echo "Installing Plasma 6 widget..."
    if ! command -v kpackagetool6 &>/dev/null; then
        echo "Error: kpackagetool6 was not found but is required to install the Plasma 6 widget." >&2
        echo "Please install kpackagetool6 (typically part of plasma-sdk) or run with --skip-plasma." >&2
        exit 1
    fi

    if kpackagetool6 -t Plasma/Applet -l | grep -q "org.melkled.controller"; then
        echo "Widget is already installed. Upgrading..."
        kpackagetool6 -t Plasma/Applet -u "$WIDGET_SRC"
        echo "You have to restart your Plasma session for the changes to take effect."
        echo "Run: systemctl --user restart plasma-plasmashell.service"
    else
        echo "Installing widget..."
        kpackagetool6 -t Plasma/Applet -i "$WIDGET_SRC"
    fi
    echo "Widget installed successfully"
fi
echo ""

# ── Step 4: Create default config ────────────────────────────
if [ ! -f "$CONFIG_DEST" ]; then
    echo "Creating default configuration..."
    mkdir -p "$(dirname "$CONFIG_DEST")"
    cp "$CONFIG_SRC" "$CONFIG_DEST"
    echo "Config created at $CONFIG_DEST"
    echo "Edit this file to set your device address"
else
    echo "Configuration already exists at $CONFIG_DEST (skipped)"
fi
echo ""

# ── Step 5: Enable and start service ─────────────────────────
echo "Enabling the daemon..."

# Check whether the systemd user service already exists
SERVICE_ALREADY_EXISTS=false
if [ -f "$SERVICE_DEST" ] || systemctl --user list-unit-files melk-led-daemon.service --no-legend 2>/dev/null | grep -q '^melk-led-daemon.service'; then
    SERVICE_ALREADY_EXISTS=true
fi

systemctl --user enable melk-led-daemon.service

if [ "$SERVICE_ALREADY_EXISTS" = true ]; then
    echo "Daemon already exists. Restarting..."
    systemctl --user restart melk-led-daemon.service
    echo "Daemon restarted"
else
    echo "Starting the daemon..."
    systemctl --user start melk-led-daemon.service
    echo "Daemon enabled and started"
fi
echo ""

# ── Done ──────────────────────────────────────────────────────
echo "╭──────────────────────────────────────╮"
echo "│        Installation complete!        │"
echo "╰──────────────────────────────────────╯"
echo ""
echo "Next steps:"
echo "  1. Edit your config:      $CONFIG_DEST"
echo "  2. Scan for devices:      melk-led scan"
echo "  3. Connect to a device:   melk-led connect <address>"
echo "  4. Turn on the lights:    melk-led on"
echo "  5. Set a color:           melk-led color 255 0 128"
echo "  6. Try ambient mode:      melk-led ambient"
echo ""
echo "  Service management:"
echo "    systemctl --user status melk-led-daemon"
echo "    journalctl --user -u melk-led-daemon -f"
echo ""
if [ "$SKIP_PLASMA" = false ]; then
    echo "  Add the 'MELK LED Controller' widget to your Plasma panel!"
    echo ""
fi
