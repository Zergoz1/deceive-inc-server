#!/bin/sh
# Build a single-file .flatpak bundle to share. Does NOT install it.
set -e
cd "$(dirname "$0")"
if ! command -v flatpak-builder >/dev/null 2>&1; then
    echo "Installing flatpak + flatpak-builder..."
    sudo pacman -S --needed flatpak flatpak-builder
fi
flatpak remote-add --user --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
flatpak install --user -y flathub \
    org.freedesktop.Platform//24.08 \
    org.freedesktop.Sdk//24.08
# Build into a local repo, then export one .flatpak file
flatpak-builder --user --repo=repo --force-clean \
    --install-deps-from=flathub \
    build-dir io.github.deceivecommunity.DeceiveServer.yml
flatpak build-bundle repo DeceiveServer.flatpak \
    io.github.deceivecommunity.DeceiveServer
echo ""
echo "Done: DeceiveServer.flatpak  (share this file)"
echo "Anyone can install it with:"
echo "  flatpak install DeceiveServer.flatpak"
echo "  flatpak run io.github.deceivecommunity.DeceiveServer"
