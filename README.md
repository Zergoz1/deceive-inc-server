# Deceive Inc. Server — Setup & Control Panel

> **Disclaimer: This is an unofficial community tool. Things may not work correctly - do not expect everything to work. Known issues include kick/block/unblock and player-leave detection being unreliable. Use at your own risk.**

Host your own Deceive Inc. community server (Solo/Duo/Trio, bots on/off)
that shows up in the in-game server browser. PS5/console players can join
via crossplay. Built and tested on Arch Linux (KDE), December 2026.

---

## TL;DR — fresh install

1. Put all these files in one folder, e.g. `~/deceive-server/`:
   - `deceive-server.sh` — the main menu script (does everything)
   - `deceive-gui.py` — web panel backend
   - `deceive-gui.sh` — web panel launcher (browser, local)
   - `deceive-gui-native.py` / `deceive-gui-native.sh` — native GUI
   - `deceive-panel-server.sh` — web panel for a real server (remote)
   - `deceive-panel.service` — systemd unit for the web panel
2. Make launchers executable (once):
   ```sh
   chmod +x deceive-server.sh deceive-gui.sh deceive-gui-native.sh deceive-panel-server.sh
   ```
3. Run the script and press **Enter** — it installs and starts everything:
   ```sh
   sh deceive-server.sh
   ```
   First setup asks for a server name and password.
   **Empty password = unlocked server (no password).**
4. Wait for the ~1 GB server download (SteamCMD, no Steam account needed).
   If it asks about `lib32-glibc`/`lib32-gcc-libs` (multilib) or firewall
   ports, say yes — SteamCMD is 32-bit and needs those libraries.
5. On PS5: server browser → region **EU** → find your server name → join.

The server keeps running in the background when you exit the menu
(option 0). Option 10 shuts the server down and exits.

---

## Windows (.exe)

Single-file Windows GUI: install/update, start/stop/restart, settings,
firewall + UPnP buttons, live log. Full guide: `windows/README-WINDOWS.md`.

- **Use it:** download `DeceiveIncServer.exe`, double-click
  (SmartScreen: More info -> Run anyway), press **Install / Update**,
  set name/password (empty = unlocked), **Start**.
- **Build it yourself** (Python 3 from python.org):
  ```bat
  cd windows
  build-windows.bat
  ```
  Output: `windows\dist\DeceiveIncServer.exe`.
- Slow laptop: needs ~2-4 GB RAM; 8 GB+ comfortable for 2 players.

## Get the code / build everything (Linux)

```sh
git clone https://github.com/Zergoz1/deceive-inc-server.git
cd deceive-inc-server
sh build-all.sh   # Flatpak + AppImage + zip into dist/
```

---

## The three ways to control it

All three share the same backend/files, so settings stay in sync.

### 1. Native GUI (laptop / self-hosting)
Double-click **`deceive-gui-native.sh`**, or:
```sh
./deceive-gui-native.sh
```
Native window: live status, start/stop/restart, FIX EVERYTHING,
kick players, name/password, game settings, countdown slider, log.
Needs Tkinter — launcher offers to install Arch's `tk` package.
If double-clicking opens a text editor (KDE setting), right-click →
Open With → Konsole, or set the file executable in Dolphin
(right-click → Properties → Permissions → "Is executable").

### 2. Web panel on your own PC
```sh
./deceive-gui.sh
```
Opens http://127.0.0.1:8765/ in your browser. Local only, no login.
Leave the terminal open while using it; closing it does **not**
stop the game server.

### 3. Web panel on a real server (remote access)
```sh
DECEIVE_GUI_PASSWORD=yourpassword ./deceive-panel-server.sh
```
Browse to `http://<server-ip>:8765/` from anywhere and log in.
- The panel **refuses** remote access without a password.
- Open port 8765 in the server firewall if needed.
- Plain HTTP is unencrypted — for internet use put it behind HTTPS
  (Caddy/nginx reverse proxy) or reach it via VPN/Tailscale only.
- Run permanently with systemd: edit `deceive-panel.service`
  (user, folder, password), then:
  ```sh
  sudo cp deceive-panel.service /etc/systemd/system/
  sudo systemctl daemon-reload
  sudo systemctl enable --now deceive-panel
  ```

---

## Menu script reference (`sh deceive-server.sh`)

| # | Option |
|---|--------|
| Enter / 1 | Install / update + START |
| 2 | Start server |
| 3 | Stop server |
| 4 | Restart server |
| 5 | Configure (name, password, mode, bots, ports…) |
| 6 | Status + connection info |
| 7 | View log |
| 8 | Uninstall — FULL clean-out (keeps the .sh file) |
| 9 | Change server name / password |
| 10 | Shut down server and exit |
| 11 | LIVE status — players online + kick |
| 12 | Unblock a kicked IP |
| 13 | Connection check (999 / 9999 ping fix) |
| 14 | UPnP automatic port forwarding |
| 15 | Join problem diagnostic (password does nothing) |
| 16 | PC firewall check + open ports |
| 17 | Packet test (do join attempts reach this PC?) |
| 18 | Fix wrong reply IP |
| 19 | **FIX EVERYTHING automatically** |
| 20 | Game settings (countdown, heat, maps, bots…) |
| 0 | Exit (server keeps running) |

CLI shortcuts: `sh deceive-server.sh start|stop|restart|status|install|logs|live|kick|check|upnp|diagnose|firewall|packets|fixip|fixall|settings`

---

## Ports & networking (the important bit)

- Game: **UDP 7777**, Query/ping: **UDP 7778**. Both must be reachable.
- **9999 ping** in the browser = ports not reachable. Joins silently
  bouncing back to the lobby list = same problem.
- Easiest: menu **14 → 1** (UPnP) asks your router to forward both ports
  automatically. UPnP must be enabled in router settings.
  Once `miniupnpc` is installed, mappings are re-requested on every start.
- Or forward UDP 7777 + 7778 manually in the router to your PC's LAN IP
  (the script prints it). Forward **both** — 7778 is what ping uses.
- **Turn your VPN / Tailscale exit node OFF while hosting.** If the
  default route goes through a VPN (source IP 100.64–100.127), the
  server registers from the wrong address and nobody can join.
- **Two LAN IP addresses break everything.** If your PC has two
  addresses on one interface (e.g. 192.168.0.29 *and* .31, from two
  network profiles both grabbing DHCP leases), replies leave from the
  wrong one and joins fail even though packets flow. Menu **19
  (FIX EVERYTHING)** removes the extra address, re-forwards UPnP and
  restarts. Permanent cure: delete the duplicate network profile
  (`nmcli connection show`) so the PC only gets one address.
- If your friend sees normal ping but **your own PS5 shows 999**, that's
  your router not hairpinning to your own public IP. Cosmetic; play on.
- ISP CGNAT (router WAN IP 100.64–100.127) makes port forwarding
  impossible — ask the ISP for a public IP.

### If joins break again
1. Menu **19** (FIX EVERYTHING). Fixes VPN exit node, extra IPs,
   UPnP, restarts, verifies.
2. Still broken? Menu **17** packet test while a friend joins:
   - No packets arrive → forwarding/backend sending them elsewhere.
   - Packets in, replies out from a different IP → extra-address problem.
   - Packets in, no replies → server not responding; check log (menu 7/15).

---

## Game settings

Menu **20** reads the real `TripwireServer.ini` (every option is
documented with a comment in the file):
- Show all / search / edit any setting by number
- **Quick lobby countdown** — `LobbyCountdownTime` (default 30s;
  total pre-game wait may be deploy phase + countdown)
- Key settings: `GameMode` (Solo/Duo/Trio), `Password` (empty =
  unlocked), `MinimumDeployedPlayersToStart`, `MaxPlayers`,
  `bFillWithBots` + `BotsAmount` + `BotsDifficulty`,
  `bSandboxMode` (any agent/loadout unlocked for everyone),
  `bRandomizeMap`, `bCrossplay`, heat values
  (`HeatPercentDamagingCivilian/Staff/Guard/Technician/VIP`, decay…)
- Changes need a server restart (the menu offers it).
- Deeper balance tweaks live in `CommunityBalanceProfile.json`
  inside the server folder.

## Live status & kicking

Deceive Inc. has **no Minecraft-style status query** — the query port
only answers a tiny custom ping for the browser, no player list.
Live status (menu 11 / GUI) is built from the server log + connected
UDP peers: map, match state, mode, uptime, CPU/RAM, peers.
Kick = firewall-block that IP on the game port (menu 12 unblocks).
Careful: a 192.168.x peer could be your own PS5.

## Files the server creates

Everything lives in `deceive-server-data/` next to the script:
```
deceive-server-data/
  steamcmd/            SteamCMD
  server/              the game server (~1 GB)
  config/TripwireServer.ini
  settings.conf        name/password/mode/etc chosen in menus
  server.log           game log
  server-events.log    start/crash/exit history (watchdog)
  config-changes.txt   what the config editor changed
  blocked-ips.txt      kicked IPs
```
Replacing `deceive-server.sh` does **not** wipe any of this.
The server runs under a crash watchdog: auto-restart after 5s,
up to 10 times, all logged in `server-events.log`.

## Uninstall (menu 8)

Full clean-out, like the server was never there: data folder,
UPnP mappings **including duplicates** (loop-deleted until none
remain), firewall/nftables rules the script added, blocked-IP
rules, `~/.steam/sdk64` copies, temp files.
Keeps `deceive-server.sh` (and the GUI files) so you can reinstall
by pressing Enter. Does not touch your normal Steam installation.

## Troubleshooting quick list

- **Server not in browser:** wait 30–60s after start; check region
  filter includes EU; check it's actually running (menu 6).
- **9999 ping / password bounces:** ports, VPN, dual IP — see above,
  run menu 19, then 13/15/17.
- **Bots appearing:** menu 20, `bFillWithBots=false`, restart.
- **Match won't start with 2 players:** `MinimumDeployedPlayersToStart=2`.
- **Countdown too long:** menu 20 → 6, set 5–10s, restart.
- **GUI won't open:** check python3 installed; native GUI needs `tk`;
  web panel is at http://127.0.0.1:8765/ — only one copy runs at a time.
- **Remote panel won't load:** password set? port 8765 open?
  `systemctl status deceive-panel` if using systemd.
