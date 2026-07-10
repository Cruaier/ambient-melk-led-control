#!/usr/bin/env bash
#
# MELK LED Controller — Uninstallation Script
#
# Removes the Python virtual environment, CLI symlinks, systemd user service,
# and Plasma 6 widget. User config is kept unless --purge-config is passed.
#
set -euo pipefail

SERVICE_NAME="melk-led-daemon.service"
SERVICE_DEST="$HOME/.config/systemd/user/$SERVICE_NAME"
VENV_DIR="$HOME/.local/share/melk-led/venv"
DATA_DIR="$HOME/.local/share/melk-led"
CONFIG_DIR="$HOME/.config/melk-led"
WIDGET_ID="org.melkled.controller"
WIDGET_DEST="$HOME/.local/share/plasma/plasmoids/$WIDGET_ID"
PURGE_CONFIG=false
SKIP_PLASMA=false

while [[ $# -gt 0 ]]; do
    case $1 in
        --purge-config)
            PURGE_CONFIG=true
            shift
            ;;
        --skip-plasma)
            SKIP_PLASMA=true
            shift
            ;;
        -h|--help)
            echo "Usage: $0 [--purge-config] [--skip-plasma]"
            echo "  --purge-config  Also remove $CONFIG_DIR"
            echo "  --skip-plasma   Skip removal of the KDE Plasma 6 widget"
            exit 0
            ;;
        *)
            echo "Unknown option: $1" >&2
            echo "Usage: $0 [--purge-config] [--skip-plasma]" >&2
            exit 1
            ;;
    esac
done

echo "╭──────────────────────────────────────╮"
echo "│  MELK LED Controller — Uninstaller   │"
echo "╰──────────────────────────────────────╯"
echo ""

# ── Step 1: Stop and disable systemd user service ──────────────
echo "Stopping systemd user service..."
if systemctl --user list-unit-files "$SERVICE_NAME" --no-legend 2>/dev/null | grep -q "^$SERVICE_NAME" || [ -f "$SERVICE_DEST" ]; then
    systemctl --user disable --now "$SERVICE_NAME" 2>/dev/null || true
else
    echo "Service is not installed (skipped)"
fi

if [ -f "$SERVICE_DEST" ]; then
    rm -f "$SERVICE_DEST"
    systemctl --user daemon-reload 2>/dev/null || true
    echo "Removed $SERVICE_DEST"
fi
echo ""

# ── Step 2: Remove Plasma 6 widget ─────────────────────────────
if [ "$SKIP_PLASMA" = true ]; then
    echo "Skipping Plasma 6 widget removal."
else
    echo "Removing Plasma 6 widget..."
    if command -v kpackagetool6 &>/dev/null && kpackagetool6 -t Plasma/Applet -l 2>/dev/null | grep -q "$WIDGET_ID"; then
        kpackagetool6 -t Plasma/Applet -r "$WIDGET_ID" || true
        echo "Removed widget via kpackagetool6"
    elif [ -d "$WIDGET_DEST" ]; then
        rm -rf "$WIDGET_DEST"
        echo "Removed $WIDGET_DEST"
    else
        echo "Widget is not installed (skipped)"
    fi
fi
echo ""

# ── Step 3: Remove Python package venv and CLI symlinks ────────
echo "Removing Python package installation..."
rm -f "$HOME/.local/bin/melk-led" "$HOME/.local/bin/melk-led-daemon"
rm -rf "$VENV_DIR"

if [ -d "$DATA_DIR" ] && [ -z "$(find "$DATA_DIR" -mindepth 1 -maxdepth 1 2>/dev/null)" ]; then
    rmdir "$DATA_DIR"
fi

echo "Removed CLI symlinks and virtual environment"
echo ""

# ── Step 4: Optionally remove config ───────────────────────────
if [ "$PURGE_CONFIG" = true ]; then
    rm -rf "$CONFIG_DIR"
    echo "Removed configuration: $CONFIG_DIR"
else
    echo "Kept configuration: $CONFIG_DIR"
    echo "Run with --purge-config to remove it."
fi
echo ""

echo "╭──────────────────────────────────────╮"
echo "│       Uninstallation complete!       │"
echo "╰──────────────────────────────────────╯"
echo ""
if [ "$SKIP_PLASMA" = false ]; then
    echo "If the Plasma widget was on a panel, restart Plasma or remove the stale panel entry manually."
    echo "Run: systemctl --user restart plasma-plasmashell.service"
    echo ""
fi
