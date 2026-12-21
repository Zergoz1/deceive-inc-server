#!/bin/sh
# Double-click launcher for the Deceive Inc. Server GUI
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
    echo "python3 not found - installing..."
    sudo pacman -S --needed python || exit 1
fi
# If a GUI is already running, just open the page again
if curl -s -m 2 http://127.0.0.1:8765/api/status >/dev/null 2>&1; then
    xdg-open http://127.0.0.1:8765/ >/dev/null 2>&1
    exit 0
fi
exec python3 deceive-gui.py
