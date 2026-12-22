# Windows version

> **Disclaimer: This is an unofficial community tool. Things may not work correctly - do not expect everything to work. Known issues include kick/block/unblock and player-leave detection being unreliable. Use at your own risk.**

This is a complete Windows-only rewrite. It uses the Windows dedicated
server, SteamCMD for Windows, Windows Firewall, PowerShell UPnP and
Windows process controls. It refuses to run on other operating systems.

## Use the .exe (easiest)

1. Download `DeceiveIncServer.exe`, put it in its own folder.
2. Double-click it. Windows SmartScreen may warn because the app is
   unsigned: **More info -> Run anyway**.
3. Press **Install / update**. This downloads SteamCMD and the Windows
   dedicated server (about 1 GB, no Steam account needed).
4. Set the server name and password. Empty password means unlocked.
5. Press **Save**, then **Start**.
6. Join from PS5 or PC through the in-game server browser, region EU.

If friends cannot join or see 9999 ping:

- Turn VPN off.
- Press **FIX EVERYTHING**, or use **UPnP forward** and
  **Firewall ports** separately.
- Approve the Windows Administrator prompt if Windows Firewall asks.
- If UPnP fails, forward UDP 7777 and 7778 on the router to the
  Windows PC's LAN IP shown in the app.

Connected peers have separate **Kick** and **Block** buttons. Blocked
addresses appear in the **Blocked IPs** section with **Unblock**.
Closing the app while the server is running asks whether to stop the
server too or leave it running. **Uninstall everything** stops the
server and removes its files, Windows Firewall rules and UPnP mappings;
the executable itself stays.

Slow laptop note: the server needs roughly 2-4 GB RAM. 8 GB or more is
comfortable for two players; 4 GB or a slow Celeron may lag.

## Build the .exe yourself

This must be built on Windows. Install Python 3 for Windows from
python.org and tick **Add python.exe to PATH**, then run:

```bat
cd windows
build-windows.bat
```

Output: `windows\dist\DeceiveIncServer.exe` (single file).

## Run without building

On Windows only:

```bat
python deceive-windows.py
```
