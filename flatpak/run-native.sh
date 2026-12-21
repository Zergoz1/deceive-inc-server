#!/bin/sh
# Flatpak entry: install/update files into ~/DeceiveIncServer, run native GUI
DEST="${DECEIVE_HOME:-$HOME/DeceiveIncServer}"
mkdir -p "$DEST"
for f in deceive-gui.py deceive-gui-native.py deceive-server.sh README.md deceive-server.png; do
    cp -f "/app/share/deceive-server/$f" "$DEST/$f"
done
chmod +x "$DEST/deceive-server.sh" 2>/dev/null || true
export LD_LIBRARY_PATH="/app/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export TCL_LIBRARY="/app/lib/tcl8.6"
export TK_LIBRARY="/app/lib/tk8.6"
cd "$DEST"
exec python3 deceive-gui-native.py "$@"
