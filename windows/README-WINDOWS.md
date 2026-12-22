# Windows version

> **Disclaimer: This is an unofficial community tool. Things may not work correctly - do not expect everything to work. Use at your own risk.**

This is a minimal Windows launcher that also runs on Linux through Wine
or Proton. It only installs/updates, starts, stops and fixes networking.
The official Deceive server popup handles configuration and status.

## Use the .exe (easiest)

1. Download `DeceiveIncServer.exe`, put it in its own folder.
2. Double-click it. Windows SmartScreen may warn because the app is
   unsigned: **More info -> Run anyway**.
3. Press **Install / update**. This downloads SteamCMD and the Windows
   dedicated server (about 1 GB, no Steam account needed).
4. Press **Start**. The official Deceive server popup appears.
5. In that popup, press **Open Config** and set the server name, mode,
   password and every other setting there. Save, then use the popup's
   **Restart** button so the settings take effect.
6. Check the popup shows **EOS: Connected** and **UPnP: Mapped
   (UDP 7777 + 7778)**, then join from PS5 or PC through the in-game
   server browser.

The launcher has only four buttons:

- **Install / update**
- **Start**
- **Stop**
- **FIX EVERYTHING** - UPnP forward, Windows Firewall ports, then
  restart/start the server.

If friends cannot join, the server does not show, or ping is 9999:

- Turn VPN/Tailscale exit node off.
- Press **FIX EVERYTHING**.
- Approve the Windows Administrator prompt if Windows Firewall asks.
- If UPnP fails, forward UDP 7777 and 7778 on the router to the host
  PC's LAN IP shown in the launcher.
- In the official popup, confirm the name/mode/region in **Open Config**
  and that EOS is Connected.

Closing the launcher while the server is running asks whether to stop
the server too or leave it running.

## Linux through Wine or Proton

Run the same `DeceiveIncServer.exe` through Wine:

```sh
wine DeceiveIncServer.exe
```

Or add it to Steam as a non-Steam game and force a Proton version.
The app, SteamCMD and the Windows dedicated server then run through the
compatibility layer. Server data is created next to the executable (or
inside the Wine/Proton prefix location Steam uses for it).

Install/update health-checks SteamCMD every time, waits for its
self-update child process to finish, installs Microsoft Visual C++
Redistributable (x86) into the prefix if SteamCMD reports a missing
32-bit dependency, fetches the app record first, retries SteamCMD up to
three times, and checks for SteamCMD's success line plus the actual
server executable rather than trusting its exit code alone. The full
install output is kept in `deceive-server-data/install.log`.

UPnP is implemented directly and does not need PowerShell. Wine/Proton
cannot manage the Linux host firewall from inside the app, so open UDP
7777 and 7778 on the host/router yourself if needed.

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
