# Windows version

> **Disclaimer: This is an unofficial community tool. Things may not work correctly - do not expect everything to work. Known issues include kick/block/unblock and player-leave detection being unreliable. Use at your own risk.**

## Use the .exe (easiest)
1. Download `DeceiveIncServer.exe`, put it in its own folder.
2. Double-click it. Windows SmartScreen may warn (unsigned app):
   **More info -> Run anyway**.
3. Press **Install / Update** (downloads SteamCMD + server, ~1 GB,
   no Steam account needed).
4. Set server name/password (empty password = unlocked), **Save**,
   then **Start**.
5. If friends can't join (9999 ping): press **UPnP Forward**, and
   **Open Firewall Ports** (run exe as Administrator for that one),
   or forward UDP 7777+7778 on your router manually. Turn VPN off.
6. Join on PS5/PC: server browser, region EU, find your server name.

Slow laptop note: server needs roughly 2-4 GB RAM. 8 GB+ is comfortable
for 2 players; 4 GB/Celeron may lag.

## Build the .exe yourself
Needs Python 3 from python.org (tick "Add to PATH"):
```bat
cd windows
build-windows.bat
```
Output: `windows\dist\DeceiveIncServer.exe` (single file).

## Run without building
```bat
python deceive-windows.py
```
