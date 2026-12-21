#!/bin/sh
# Double-click launcher for the dedicated native GUI
cd "$(dirname "$0")" || exit 1
if ! python3 -c "import tkinter" >/dev/null 2>&1; then
    echo "Tkinter not found - installing (Arch: tk package)..."
    sudo pacman -S --needed tk python || exit 1
fi
exec python3 deceive-gui-native.py
