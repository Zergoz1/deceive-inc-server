# Windows version

> **Disclaimer: This is an unofficial community tool. Things may not work correctly - do not expect everything to work. Known issues include kick/block/unblock and player-leave detection being unreliable. Use at your own risk.**

This is a complete Windows rewrite that also runs on Linux through Wine
or Proton. It uses the Windows dedicated server, SteamCMD for Windows,
Windows Firewall on real Windows, native UPnP and Windows process
controls. Under Wine/Proton it detects the compatibility layer and
avoids host tools that are not available there.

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

## Linux through Wine or Proton

Run the same `DeceiveIncServer.exe` through Wine:

```sh
wine DeceiveIncServer.exe
```

Or add it to Steam as a non-Steam game and force a Proton version.
The app, SteamCMD and the Windows dedicated server then run through the
compatibility layer. Server data is created next to the executable (or
inside the Wine/Proton prefix location Steam uses for it).

The Windows server opens its official configuration/status popup.
Settings from this app are synced into the external config, the packaged
`DeceiveInc/TripwireServer.ini`, and the Saved WindowsServer/Windows
config locations, because the popup can otherwise show defaults such as
"Player Server" and Trio. Start reports the name/mode/region it wrote.

Install/update health-checks SteamCMD every time, waits for its
self-update child process to finish, installs Microsoft Visual C++
Redistributable (x86) into the prefix if SteamCMD reports a missing
32-bit dependency, fetches the app record first, retries SteamCMD up to
three times, and checks for SteamCMD's success line plus the actual
server executable rather than trusting its exit code alone. The full
install output is kept in `deceive-server-data/install.log`.

UPnP is implemented directly and does not need PowerShell. Wine/Proton
cannot manage the Linux host firewall from inside the app, so open UDP
7777 and 7778 on the host/router yourself if needed. Kick still sends
the console command, but the temporary firewall drop and enforced Block
rules need the host firewall to be managed outside the app.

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

On Windows:

```bat
python deceive-windows.py
```

On Linux, run the built `.exe` through Wine/Proton rather than running
this file with native Python.
