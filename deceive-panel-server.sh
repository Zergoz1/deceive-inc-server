#!/bin/sh
# Web panel for hosting on a real server (remote access with login).
# Usage: DECEIVE_GUI_PASSWORD=yourpassword ./deceive-panel-server.sh
cd "$(dirname "$0")" || exit 1
if [ -z "$DECEIVE_GUI_PASSWORD" ]; then
    echo "Set a panel password first:"
    echo "  DECEIVE_GUI_PASSWORD=yourpassword ./deceive-panel-server.sh"
    exit 1
fi
exec python3 deceive-gui.py --host 0.0.0.0 --port "${DECEIVE_GUI_PORT:-8765}" --no-browser
