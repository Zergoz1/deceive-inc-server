#!/bin/sh
# Build everything locally for PRIVATE testing.
# Nothing is uploaded anywhere. Outputs land in ./dist/
#   dist/DeceiveServer.flatpak
#   dist/Deceive-Inc-Server-x86_64.AppImage (if appimagetool available)
#   dist/deceive-inc-server-complete.zip
set -e
cd "$(dirname "$0")"
mkdir -p dist

echo "== Icon =="
python3 tools/make-icon.py || pip install --user pillow && python3 tools/make-icon.py
echo "== Flatpak =="
cd flatpak
sh build-flatpak.sh
cp DeceiveServer.flatpak ../dist/
cd ..

echo "== AppImage =="
if command -v appimagetool >/dev/null 2>&1; then
    rm -rf /tmp/DeceiveServer.AppDir
    mkdir -p /tmp/DeceiveServer.AppDir/usr/share/deceive-server
    cp deceive-gui.py deceive-gui-native.py deceive-server.sh README.md \
       deceive-server.png /tmp/DeceiveServer.AppDir/usr/share/deceive-server/ 2>/dev/null || \
    cp deceive-gui.py deceive-gui-native.py deceive-server.sh README.md \
       /tmp/DeceiveServer.AppDir/usr/share/deceive-server/
    cp flatpak/deceive-server.png /tmp/DeceiveServer.AppDir/deceive-server.png
    cat > /tmp/DeceiveServer.AppDir/deceive-server.desktop << 'DESK'
[Desktop Entry]
Type=Application
Name=Deceive Inc. Server
Comment=GUI control panel for your Deceive Inc. community server
Exec=AppRun
Icon=deceive-server
Terminal=false
Categories=Game;
DESK
    cat > /tmp/DeceiveServer.AppDir/AppRun << 'RUN'
#!/bin/sh
set -e
APPDIR="$(dirname "$(readlink -f "$0")")"
SRC="$APPDIR/usr/share/deceive-server"
DEST="${DECEIVE_HOME:-$HOME/DeceiveIncServer}"
mkdir -p "$DEST"
for f in deceive-gui.py deceive-gui-native.py deceive-server.sh README.md deceive-server.png; do
    [ -f "$SRC/$f" ] && cp -f "$SRC/$f" "$DEST/$f"
done
chmod +x "$DEST/deceive-server.sh" 2>/dev/null || true
if [ -n "$APPIMAGE" ] && [ "$1" != "--no-integrate" ]; then
    APPS="$HOME/.local/share/applications"
    ICONS="$HOME/.local/share/icons/hicolor/256x256/apps"
    DESKTOP="$APPS/deceive-inc-server.desktop"
    mkdir -p "$APPS" "$ICONS"
    cp -f "$APPDIR/deceive-server.png" "$ICONS/deceive-server.png" 2>/dev/null || true
    if [ ! -f "$DESKTOP" ] || ! grep -qF "$APPIMAGE" "$DESKTOP"; then
        cat > "$DESKTOP" << DESKEOF
[Desktop Entry]
Type=Application
Name=Deceive Inc. Server
Comment=GUI control panel for your Deceive Inc. community server
Exec="$APPIMAGE"
Icon=deceive-server
Terminal=false
Categories=Game;
DESKEOF
        chmod +x "$DESKTOP"
        update-desktop-database "$APPS" >/dev/null 2>&1 || true
    fi
fi
cd "$DEST"
exec python3 deceive-gui-native.py "$@"
RUN
    chmod +x /tmp/DeceiveServer.AppDir/AppRun
    chmod -R a+rX /tmp/DeceiveServer.AppDir
    ARCH=x86_64 appimagetool /tmp/DeceiveServer.AppDir \
        dist/Deceive-Inc-Server-x86_64.AppImage
else
    echo "appimagetool not found - skipping AppImage."
    echo "Get it from https://github.com/AppImage/appimagetool/releases"
fi

echo "== Zip =="
python3 - << 'PY'
import zipfile, os
skip_dirs = {'.git', 'dist', 'build-dir', 'repo', '__pycache__'}
with zipfile.ZipFile('dist/deceive-inc-server-complete.zip', 'w',
                     zipfile.ZIP_DEFLATED) as z:
    for root, dirs, files in os.walk('.'):
        dirs[:] = [d for d in dirs if d not in skip_dirs]
        for f in files:
            if f.endswith(('.flatpak', '.AppImage')):
                continue
            p = os.path.join(root, f)
            z.write(p, os.path.join('deceive-inc-server', p[2:]))
print('zip done')
PY

echo ""
echo "Private test builds in ./dist/:"
ls -lh dist/
