Host your own Deceive Inc. community server (Solo/Duo/Trio, bots on/off).
PS5/console players can join via crossplay.

> **Disclaimer:** unofficial tool - things may not work correctly, do not expect everything to work. Known issues include kick, block/unblock and player-leave detection not always working as expected.

**Downloads**
- Windows / Wine / Proton: `DeceiveIncServer.exe` (SmartScreen: More info -> Run anyway)
- Linux Flatpak: `DeceiveServer.flatpak` (`flatpak install DeceiveServer.flatpak`)
- Linux AppImage: `Deceive-Inc-Server-x86_64.AppImage`
- Everything + scripts: `deceive-inc-server-complete.zip`

Empty password = unlocked server.

9999 ping? Turn VPN/Tailscale exit node off, use FIX EVERYTHING / UPnP forward, and make sure UDP 7777+7778 reach the host PC.

Windows/Wine install note: Install/update health-checks SteamCMD, retries automatically, and installs the Microsoft Visual C++ x86 runtime into the prefix if SteamCMD reports a missing 32-bit dependency. Full install output is saved in `deceive-server-data/install.log`.
