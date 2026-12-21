#!/bin/sh
# Flatpak entry: install/update files into ~/DeceiveIncServer, run native GUI
DEST="${DECEIVE_HOME:-$HOME/DeceiveIncServer}"
mkdir -p "$DEST"
for f in deceive-gui.py deceive-gui-native.py deceive-server.sh README.md deceive-server.png; do
    cp -f "/app/share/deceive-server/$f" "$DEST/$f"
done
chmod +x "$DEST/deceive-server.sh" 2>/dev/null || true
cd "$DEST"
exec python3 deceive-gui-native.py "$@"
