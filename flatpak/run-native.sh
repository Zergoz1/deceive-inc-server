#!/bin/sh
# Flatpak entry: everything lives inside the sandboxed app data folder
# (~/.var/app/<id>/data) so deleting the Flatpak + its data removes all
# server files too.
DEST="${DECEIVE_HOME:-${XDG_DATA_HOME:-$HOME/.var/app/$FLATPAK_ID/data}/DeceiveIncServer}"
mkdir -p "$DEST"
# One-time migration from the old ~/DeceiveIncServer location
if [ -d "$HOME/DeceiveIncServer/deceive-server-data" ] && [ ! -d "$DEST/deceive-server-data" ]; then
    mv "$HOME/DeceiveIncServer/deceive-server-data" "$DEST/deceive-server-data" 2>/dev/null || true
fi
for f in deceive-gui.py deceive-gui-native.py deceive-server.sh README.md deceive-server.png; do
    cp -f "/app/share/deceive-server/$f" "$DEST/$f"
done
chmod +x "$DEST/deceive-server.sh" 2>/dev/null || true
export LD_LIBRARY_PATH="/app/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export TCL_LIBRARY="/app/lib/tcl8.6"
export TK_LIBRARY="/app/lib/tk8.6"
cd "$DEST"
exec python3 deceive-gui-native.py "$@"
