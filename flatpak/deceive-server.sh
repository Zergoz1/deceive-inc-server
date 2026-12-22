#!/bin/sh
# Deceive Inc. dedicated server manager for Arch Linux
# Run it with:  sh deceive-server.sh
# Press Enter in the menu and it installs, configures and starts everything.
# Server: Solo, bots off, starts with 2 players (all changeable in Configure).

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
BASE="$SCRIPT_DIR/deceive-server-data"
STEAMCMD_DIR="$BASE/steamcmd"
SERVER_DIR="$BASE/server"
CONFIG_DIR="$BASE/config"
CONFIG_FILE="$CONFIG_DIR/TripwireServer.ini"
SETTINGS_FILE="$BASE/settings.conf"
CHANGES_FILE="$BASE/config-changes.txt"
LOG_FILE="$BASE/server.log"
EVENTS_FILE="$BASE/server-events.log"
WRAPPER="$BASE/run-server.sh"
PID_FILE="$BASE/server.pid"
STDIN_FIFO="$BASE/server.stdin"
HOLDER_PID_FILE="$BASE/stdin-holder.pid"
APP_ID=5007710

# Defaults (overridden by settings.conf, editable in the Configure menu)
SERVER_NAME="Deceive Inc. Server"
SERVER_PASSWORD=""
REGION="eu"
GAME_PORT=7777
QUERY_PORT=7778
MODE="Solo"
BOTS="off"
MIN_PLAYERS=2
MAX_PLAYERS=12

if [ -t 1 ]; then
    C_OK=$(printf '\033[32m'); C_WARN=$(printf '\033[33m'); C_ERR=$(printf '\033[31m')
    C_HEAD=$(printf '\033[36m'); C_OFF=$(printf '\033[0m')
else
    C_OK=""; C_WARN=""; C_ERR=""; C_HEAD=""; C_OFF=""
fi

say()  { printf '%s\n' "$*"; }
ok()   { printf '%s%s%s\n' "$C_OK" "$*" "$C_OFF"; }
warn() { printf '%s%s%s\n' "$C_WARN" "$*" "$C_OFF"; }
err()  { printf '%s%s%s\n' "$C_ERR" "$*" "$C_OFF"; }
head2(){ printf '\n%s%s%s\n' "$C_HEAD" "$*" "$C_OFF"; }

pause() { printf '\nPress Enter to go back to the menu...'; read -r _dummy; }

# No TTY (GUI console): sudo password input gets mangled, so use the
# graphical pkexec prompt instead. In a real terminal, normal sudo.
sudo() {
    if [ -t 0 ] && [ -t 1 ]; then
        command sudo "$@"
    elif command -v pkexec >/dev/null 2>&1; then
        case "$1" in
            -n) shift; pkexec "$@" ;;
            *) pkexec "$@" ;;
        esac
    else
        command sudo "$@"
    fi
}

ensure_dirs() { mkdir -p "$STEAMCMD_DIR" "$SERVER_DIR" "$CONFIG_DIR"; }

load_settings() {
    [ -f "$SETTINGS_FILE" ] || return 0
    while IFS='=' read -r key value; do
        case "$key" in
            SERVER_NAME) SERVER_NAME=$value ;;
            SERVER_PASSWORD) SERVER_PASSWORD=$value ;;
            REGION) REGION=$value ;;
            GAME_PORT) GAME_PORT=$value ;;
            QUERY_PORT) QUERY_PORT=$value ;;
            MODE) MODE=$value ;;
            BOTS) BOTS=$value ;;
            MIN_PLAYERS) MIN_PLAYERS=$value ;;
            MAX_PLAYERS) MAX_PLAYERS=$value ;;
        esac
    done < "$SETTINGS_FILE"
}

save_settings() {
    ensure_dirs
    {
        printf 'SERVER_NAME=%s\n' "$SERVER_NAME"
        printf 'SERVER_PASSWORD=%s\n' "$SERVER_PASSWORD"
        printf 'REGION=%s\n' "$REGION"
        printf 'GAME_PORT=%s\n' "$GAME_PORT"
        printf 'QUERY_PORT=%s\n' "$QUERY_PORT"
        printf 'MODE=%s\n' "$MODE"
        printf 'BOTS=%s\n' "$BOTS"
        printf 'MIN_PLAYERS=%s\n' "$MIN_PLAYERS"
        printf 'MAX_PLAYERS=%s\n' "$MAX_PLAYERS"
    } > "$SETTINGS_FILE"
}

find_exe() {
    if [ -f "$SERVER_DIR/DeceiveInc/Binaries/Linux/DeceiveIncServer-Linux-Shipping" ]; then
        printf '%s\n' "$SERVER_DIR/DeceiveInc/Binaries/Linux/DeceiveIncServer-Linux-Shipping"
        return 0
    fi
    find "$SERVER_DIR" -name '*Server*Shipping' -type f 2>/dev/null | head -n 1
}

is_installed() { [ -n "$(find_exe)" ]; }

server_pid() {
    if [ -f "$PID_FILE" ]; then
        pid=$(cat "$PID_FILE" 2>/dev/null)
        if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
            printf '%s\n' "$pid"; return 0
        fi
    fi
    return 1
}

lan_ip() {
    # Real home LAN address: RFC1918 on a physical interface.
    # Deliberately ignores VPN/Tailscale (100.64.0.0/10), Docker and
    # virtual interfaces, and does NOT just use the default route,
    # which points through the VPN when one is active.
    ip -4 -o addr show scope global 2>/dev/null | awk '
        $2 ~ /^(tailscale|wg|tun|tap|docker|virbr|veth|br-)/ { next }
        {
            split($4, a, "/"); ip = a[1]
            if (ip ~ /^192\.168\./ || ip ~ /^10\./ ||
                ip ~ /^172\.(1[6-9]|2[0-9]|3[01])\./) { print ip; exit }
        }'
}

default_route_src() {
    ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -n 1
}

vpn_warning() {
    src=$(default_route_src)
    case "$src" in
        100.6[4-9].*|100.[7-9][0-9].*|100.1[0-1][0-9].*|100.12[0-7].*)
            warn "WARNING: your default route goes through a VPN/Tailscale"
            warn "exit node (source IP $src). Server traffic will try to"
            warn "leave via the VPN, which breaks joining and ping."
            warn "Disconnect the VPN / exit node while hosting, or set up"
            warn "split tunnelling so the server uses your home connection."
            ;;
    esac
}

public_ip() {
    curl -s -m 5 https://api.ipify.org 2>/dev/null || printf 'unknown'
}

# ---------- dependencies (Arch) ----------
check_deps() {
    missing=""
    for cmd in curl tar python3; do
        command -v "$cmd" >/dev/null 2>&1 || missing="$missing $cmd"
    done
    if [ -n "$missing" ]; then
        warn "Missing tools:$missing"
        printf 'Install them with pacman now? [Y/n] '; read -r ans
        case "$ans" in
            n|N) err "Cannot continue without:$missing"; return 1 ;;
            *) sudo pacman -S --needed curl tar python || return 1 ;;
        esac
    fi

    # SteamCMD is 32-bit: needs lib32-glibc + lib32-gcc-libs from [multilib]
    if [ ! -e /usr/lib32/ld-linux.so.2 ] && [ ! -e /lib/ld-linux.so.2 ]; then
        warn "SteamCMD needs 32-bit libraries (lib32-glibc, lib32-gcc-libs)."
        if ! grep -q '^\[multilib\]' /etc/pacman.conf 2>/dev/null; then
            warn "The [multilib] repo is not enabled in /etc/pacman.conf."
            printf 'Enable multilib and install the libraries now? [Y/n] '; read -r ans
            case "$ans" in
                n|N) err "Enable [multilib] in /etc/pacman.conf, then run: sudo pacman -Sy lib32-glibc lib32-gcc-libs"; return 1 ;;
                *)
                    sudo cp /etc/pacman.conf /etc/pacman.conf.bak-deceive
                    sudo sed -i '/^#\[multilib\]/{s/^#//;n;s/^#//}' /etc/pacman.conf
                    ;;
            esac
        fi
        sudo pacman -Sy --needed lib32-glibc lib32-gcc-libs || return 1
    fi
    return 0
}

# ---------- config ----------
apply_config() {
    ensure_dirs
    packaged="$SERVER_DIR/DeceiveInc/TripwireServer.ini"
    if [ ! -f "$packaged" ]; then
        packaged=$(find "$SERVER_DIR" -name 'TripwireServer.ini' -type f 2>/dev/null | head -n 1)
    fi
    # Stripped/tiny config breaks browser advertisement: restore full
    if [ -f "$CONFIG_FILE" ] && [ -f "$packaged" ] && [ "$(wc -c < "$CONFIG_FILE")" -lt 1000 ]; then
        warn "Config was stripped/incomplete - restoring full packaged config."
        cp "$packaged" "$CONFIG_FILE"
    fi
    if [ ! -f "$CONFIG_FILE" ]; then
        if [ -n "$packaged" ] && [ -f "$packaged" ]; then
            cp "$packaged" "$CONFIG_FILE"
            say "Copied the packaged default config."
        else
            : > "$CONFIG_FILE"
            warn "No packaged TripwireServer.ini found - creating one from your settings."
        fi
    else
        cp "$CONFIG_FILE" "$CONFIG_FILE.bak"
    fi

    SERVER_NAME="$SERVER_NAME" SERVER_PASSWORD="$SERVER_PASSWORD" REGION="$REGION" \
    GAME_PORT="$GAME_PORT" QUERY_PORT="$QUERY_PORT" MODE="$MODE" BOTS="$BOTS" \
    MIN_PLAYERS="$MIN_PLAYERS" MAX_PLAYERS="$MAX_PLAYERS" \
    CONFIG_FILE="$CONFIG_FILE" CHANGES_FILE="$CHANGES_FILE" \
    python3 - <<'PYEOF'
import os, re

cfg = os.environ["CONFIG_FILE"]
changes_file = os.environ["CHANGES_FILE"]
name = os.environ["SERVER_NAME"]; password = os.environ["SERVER_PASSWORD"]
region = os.environ["REGION"]; game_port = os.environ["GAME_PORT"]
query_port = os.environ["QUERY_PORT"]; mode = os.environ["MODE"]
bots_on = os.environ["BOTS"].lower() in ("on", "yes", "true", "1")
min_players = os.environ["MIN_PLAYERS"]; max_players = os.environ["MAX_PLAYERS"]
team_size = {"Solo": "1", "Duo": "2", "Trio": "3"}.get(mode, "1")

with open(cfg, "r", errors="replace") as f:
    lines = f.read().splitlines()

changes = []
out = []
for line in lines:
    m = re.match(r'^\s*([^=;#\[]+?)\s*=\s*(.*?)\s*$', line)
    if not m:
        out.append(line); continue
    key, value = m.group(1).strip(), m.group(2).strip()
    new = None
    if re.search(r'ServerName$', key):
        new = name
    elif re.match(r'^(ServerPassword|JoinPassword|Password)$', key):
        new = password
    elif re.match(r'^(ServerRegion|Region)$', key):
        new = region
    elif key == "GamePort":
        new = game_port
    elif key == "QueryPort":
        new = query_port
    elif re.search(r'EnableUPnP$', key):
        new = "true"
    elif re.search(r'MinimumDeployedPlayersToStart|Min.*Players.*Start|MinimumPlayers', key):
        new = min_players
    elif re.match(r'^(MaxPlayers|MaxPlayerCount)$', key):
        new = max_players
    elif re.search(r'DisableBots|NoBots|BotsDisabled', key):
        new = "false" if bots_on else "true"
    elif "Bot" in key:
        if re.match(r'^(true|false)$', value):
            new = "true" if bots_on else "false"
        elif re.match(r'^-?\d+(\.\d+)?$', value):
            new = None if bots_on else "0"
    elif re.search(r'TeamSize|PlayersPerTeam|Team.*Size', key):
        if re.match(r'^\d+$', value):
            new = team_size
        elif re.search(r'Solo|Duo|Trio', value):
            new = re.sub(r'Solo|Duo|Trio', mode, value)
    elif re.search(r'GameMode|MatchMode|Mode$', key):
        if re.search(r'Solo|Duo|Trio', value):
            new = re.sub(r'Solo|Duo|Trio', mode, value)
    elif "Solo" in key and re.match(r'^(true|false)$', value):
        new = "true" if mode == "Solo" else "false"
    elif re.search(r'Duo|Trio', key) and re.match(r'^(true|false)$', value):
        new = "true" if mode in key else "false"

    if new is not None and new != value:
        changes.append("%s : %s -> %s" % (key, value, new))
        out.append("%s=%s" % (key, new))
    else:
        out.append(line)

essential = {
    "ServerName": name, "ServerRegion": region,
    "GamePort": game_port, "QueryPort": query_port, "bEnableUPnP": "true",
    "MinimumDeployedPlayersToStart": min_players,
}
if re.search(r'(?m)^\s*Password\s*=', "\n".join(out)):
    out = [l for l in out if not re.match(r'^\s*ServerPassword\s*=', l)]
else:
    essential["Password"] = password
text = "\n".join(out)
for k, v in essential.items():
    if not re.search(r'(?m)^\s*%s\s*=' % re.escape(k), text):
        out.append("%s=%s" % (k, v))
        changes.append("%s : (missing) -> %s" % (k, v))

with open(cfg, "w") as f:
    f.write("\n".join(out) + "\n")
if changes or not os.path.exists(changes_file):
    with open(changes_file, "w") as f:
        f.write("\n".join(changes) + ("\n" if changes else ""))

print("Config changes (saved in config-changes.txt):")
if changes:
    for c in changes:
        print("  " + c)
else:
    print("  (none - already set)")
PYEOF
}

# ---------- firewall ----------
check_firewall() {
    if command -v ufw >/dev/null 2>&1; then
        if ufw status 2>/dev/null | grep -qi 'Status: active'; then
            printf 'UFW firewall is active. Allow UDP %s + %s? [Y/n] ' "$GAME_PORT" "$QUERY_PORT"
            read -r ans
            case "$ans" in
                n|N) warn "Skipped. You may need: sudo ufw allow $GAME_PORT,$QUERY_PORT/udp" ;;
                *) sudo ufw allow "$GAME_PORT,$QUERY_PORT/udp" ;;
            esac
        fi
    elif command -v firewall-cmd >/dev/null 2>&1; then
        if [ "$(firewall-cmd --state 2>/dev/null)" = "running" ]; then
            printf 'firewalld is running. Allow UDP %s + %s? [Y/n] ' "$GAME_PORT" "$QUERY_PORT"
            read -r ans
            case "$ans" in
                n|N) warn "Skipped." ;;
                *)
                    sudo firewall-cmd --permanent --add-port="$GAME_PORT/udp" --add-port="$QUERY_PORT/udp"
                    sudo firewall-cmd --reload
                    ;;
            esac
        fi
    fi
}

# ---------- install / update ----------
install_server() {
    ensure_dirs
    if [ ! -f "$SETTINGS_FILE" ]; then
        head2 "--- First setup: name your server ---"
        say "Press Enter to keep the name default. For the password," 
        say "Enter means NO password (unlocked) - type one to set it."
        SERVER_NAME=$(prompt_value "Server name" "$SERVER_NAME")
        SERVER_PASSWORD=$(prompt_password)
        save_settings
    fi
    check_deps || return 1

    if [ ! -f "$STEAMCMD_DIR/steamcmd.sh" ]; then
        say "Downloading SteamCMD from Valve..."
        curl -sSL -o "$STEAMCMD_DIR/steamcmd_linux.tar.gz" \
            https://steamcdn-a.akamaihd.net/client/installer/steamcmd_linux.tar.gz || return 1
        tar -xzf "$STEAMCMD_DIR/steamcmd_linux.tar.gz" -C "$STEAMCMD_DIR" --no-same-owner
        rm -f "$STEAMCMD_DIR/steamcmd_linux.tar.gz"
        chmod +x "$STEAMCMD_DIR/steamcmd.sh" "$STEAMCMD_DIR/linux32/steamcmd" 2>/dev/null
    fi

    say "Downloading / updating the Deceive Inc. server (about 1 GB, no Steam account needed)..."
    "$STEAMCMD_DIR/steamcmd.sh" +force_install_dir "$SERVER_DIR" \
        +login anonymous +app_update "$APP_ID" validate +quit
    if ! is_installed; then
        err "Download finished but no server binary was found. Scroll up for SteamCMD errors."
        return 1
    fi

    exe=$(find_exe); chmod +x "$exe"
    # steamclient.so setup the Linux server expects
    if [ -f "$SERVER_DIR/linux64/steamclient.so" ]; then
        mkdir -p "$SERVER_DIR/Engine/Binaries/Linux" "$HOME/.steam/sdk64"
        ln -sf "$SERVER_DIR/linux64/steamclient.so" "$SERVER_DIR/Engine/Binaries/Linux/steamclient.so"
        cp -f "$SERVER_DIR/linux64/"* "$HOME/.steam/sdk64/" 2>/dev/null
    fi

    save_settings
    apply_config
    check_firewall
    if ! command -v upnpc >/dev/null 2>&1; then
        printf 'Install miniupnpc so ports can be forwarded automatically via UPnP? [Y/n] '
        read -r ans
        case "$ans" in
            n|N) say "Skipped - you can do it later from menu option 14." ;;
            *) sudo pacman -S --needed miniupnpc ;;
        esac
    fi
    ok "Installed and configured."
}

# ---------- start / stop / status ----------
show_join_info() {
    head2 "=================================================="
    ok " $SERVER_NAME is running"
    say " Mode: $MODE, bots $BOTS, starts with $MIN_PLAYERS players"
    say " Region: $REGION    Password: $(password_display)"
    say " Ports: UDP $GAME_PORT + $QUERY_PORT"
    lip=$(lan_ip); [ -n "$lip" ] && say " This PC's LAN IP (for router port forwarding): $lip"
    say " Public IP: $(public_ip)"
    head2 "=================================================="
    say "On PS5: server browser, region EU, look for '$SERVER_NAME',"
    if [ -n "$SERVER_PASSWORD" ]; then say "join with password: $SERVER_PASSWORD"; else say "join freely - no password (unlocked)"; fi
    say "If it shows 9999 ping, forward UDP $GAME_PORT + $QUERY_PORT"
    say "on your router to this PC's LAN IP, then restart the server."
}

seed_contained_home() {
    # Flatpak: HOME is inside app data. Seed EOS config from real home
    # once so browser registration works; everything stays contained after.
    if [ -n "${DECEIVE_REAL_HOME:-}" ] && [ "$DECEIVE_REAL_HOME" != "$HOME" ]; then
        mkdir -p "$HOME/.config" "$HOME/.local/share" "$HOME/.cache" "$HOME/.steam/sdk64"
        if [ -d "$DECEIVE_REAL_HOME/.config/Epic" ] && [ ! -d "$HOME/.config/Epic" ]; then
            cp -r "$DECEIVE_REAL_HOME/.config/Epic" "$HOME/.config/Epic" 2>/dev/null || true
        fi
    fi
}

start_server() {
    seed_contained_home
    if pid=$(server_pid); then
        warn "Server is already running (PID $pid)."
        show_join_info
        return 0
    fi
    if ! is_installed; then
        say "Server is not installed yet - installing first..."
        install_server || return 1
    else
        save_settings
        apply_config
    fi
    exe=$(find_exe)
    vpn_warning
    say "Starting server..."
    cd "$SERVER_DIR" || return 1
    # FIFO stdin: lets the menu send console commands to the running server
    [ -p "$STDIN_FIFO" ] || mkfifo "$STDIN_FIFO"
    if [ ! -f "$HOLDER_PID_FILE" ] || ! kill -0 "$(cat "$HOLDER_PID_FILE" 2>/dev/null)" 2>/dev/null; then
        nohup sleep infinity > "$STDIN_FIFO" 2>/dev/null &
        echo $! > "$HOLDER_PID_FILE"
    fi
    cat > "$WRAPPER" << WRAPEOF
#!/bin/sh
# Auto-generated by deceive-server.sh - crash watchdog for the server
cd "$SERVER_DIR" || exit 1
attempt=0
child=""
stop=0
trap 'stop=1; [ -n "\$child" ] && kill "\$child" 2>/dev/null' TERM INT
while [ "\$stop" -eq 0 ]; do
    attempt=\$((attempt+1))
    echo "[\$(date '+%F %T')] server starting (attempt \$attempt)" >> "$EVENTS_FILE"
    "$exe" DeceiveInc "-TripwireServerConfig=$CONFIG_FILE" -log &
    child=\$!
    wait "\$child"
    code=\$?
    child=""
    echo "[\$(date '+%F %T')] server exited with code \$code" >> "$EVENTS_FILE"
    [ "\$stop" -eq 1 ] && break
    if [ "\$attempt" -ge 10 ]; then
        echo "[\$(date '+%F %T')] giving up after 10 crashes - check server.log" >> "$EVENTS_FILE"
        break
    fi
    echo "[\$(date '+%F %T')] crashed - auto-restarting in 5 seconds" >> "$EVENTS_FILE"
    sleep 5
done
WRAPEOF
    chmod +x "$WRAPPER"
    echo "[$(date '+%F %T')] start requested from menu" >> "$EVENTS_FILE"
    # Fresh log each start so live status never shows stale state
    [ -f "$LOG_FILE" ] && mv "$LOG_FILE" "$LOG_FILE.old" 2>/dev/null
    : > "$LOG_FILE"
    nohup sh "$WRAPPER" < "$STDIN_FIFO" >> "$LOG_FILE" 2>&1 &
    echo $! > "$PID_FILE"
    sleep 5
    if command -v upnpc >/dev/null 2>&1; then
        say "Requesting UPnP port mappings..."
        lip=$(upnp_target_ip)
        if [ -n "$lip" ]; then
            upnpc -m "$lip" -e "Deceive Inc Server" -a "$lip" "$GAME_PORT" "$GAME_PORT" UDP >/dev/null 2>&1
            upnpc -m "$lip" -e "Deceive Inc Server" -a "$lip" "$QUERY_PORT" "$QUERY_PORT" UDP >/dev/null 2>&1
            say "UPnP mappings requested for UDP $GAME_PORT + $QUERY_PORT -> $lip"
        fi
    fi
    if pid=$(server_pid); then
        ok "Server started (PID $pid). Log: $LOG_FILE"
        tail -n 15 "$LOG_FILE" 2>/dev/null
        show_join_info
    else
        err "Server exited straight away. Last log lines:"
        tail -n 40 "$LOG_FILE" 2>/dev/null
        return 1
    fi
}

stop_server() {
    if pid=$(server_pid); then
        echo "[$(date '+%F %T')] stop requested from menu" >> "$EVENTS_FILE"
    say "Stopping server (PID $pid)..."
        kill "$pid" 2>/dev/null
        i=0
        while kill -0 "$pid" 2>/dev/null && [ $i -lt 10 ]; do sleep 1; i=$((i+1)); done
        if kill -0 "$pid" 2>/dev/null; then
            warn "Still running, forcing stop..."
            kill -9 "$pid" 2>/dev/null
        fi
        rm -f "$PID_FILE"
        if [ -f "$HOLDER_PID_FILE" ]; then
            kill "$(cat "$HOLDER_PID_FILE" 2>/dev/null)" 2>/dev/null
            rm -f "$HOLDER_PID_FILE"
        fi
        ok "Server stopped."
    else
        say "Server is not running."
        rm -f "$PID_FILE"
    fi
}

status_server() {
    head2 "--- Status ---"
    if is_installed; then say "Installed: yes"; else say "Installed: no (choose option 1)"; fi
    if pid=$(server_pid); then
        ok "Running: yes (PID $pid)"
        ps -o pid,etime,%cpu,%mem,cmd -p "$pid" 2>/dev/null
        say "Listening UDP ports:"
        ss -lunp 2>/dev/null | grep -E ":($GAME_PORT|$QUERY_PORT) " || say "  (none found yet - check the log)"
    else
        say "Running: no"
    fi
    say ""
    say "Name: $SERVER_NAME   Password: $(password_display)   Region: $REGION"
    say "Mode: $MODE   Bots: $BOTS   Min players to start: $MIN_PLAYERS   Max: $MAX_PLAYERS"
    say "Ports: UDP $GAME_PORT + $QUERY_PORT   LAN IP: $(lan_ip)   Public IP: $(public_ip)"
    say "Files: $BASE"
}

# ---------- configure ----------
prompt_value() {
    # $1 label, $2 current value -> prints new value (Enter keeps current)
    printf '%s [%s]: ' "$1" "$2" >&2
    read -r input
    if [ -n "$input" ]; then printf '%s' "$input"; else printf '%s' "$2"; fi
}

password_display() {
    if [ -n "$SERVER_PASSWORD" ]; then printf '%s' "$SERVER_PASSWORD";
    else printf '(none - unlocked)'; fi
}

prompt_password() {
    # Empty input = NO password (unlocked server).
    # Type a password to set one. There is no default password.
    printf 'Password (Enter = no password / unlocked) [%s]: ' "$(password_display)" >&2
    read -r input
    printf '%s' "$input"
}

quick_name_password() {
    head2 "--- Server name + password ---"
    SERVER_NAME=$(prompt_value "Server name" "$SERVER_NAME")
    SERVER_PASSWORD=$(prompt_password)
    save_settings
    if is_installed; then apply_config; fi
    ok "Saved: '$SERVER_NAME' / password '$(password_display)'"
    if server_pid >/dev/null; then
        warn "Server is running - restart it (menu option 4) for the new name/password to show."
    fi
}

configure_menu() {
    while :; do
        head2 "--- Configure ---"
        say " 1) Server name        : $SERVER_NAME"
        say " 2) Password           : $(password_display)"
        say " 3) Region             : $REGION  (eu, us-east, us-central, us-west, oce, br, asia, me)"
        say " 4) Mode               : $MODE  (Solo / Duo / Trio)"
        say " 5) Bots               : $BOTS  (on / off)"
        say " 6) Min players to start: $MIN_PLAYERS"
        say " 7) Max players        : $MAX_PLAYERS"
        say " 8) Game port (UDP)    : $GAME_PORT"
        say " 9) Query port (UDP)   : $QUERY_PORT"
        say "10) Edit raw config file (TripwireServer.ini)"
        say " 0) Back"
        printf 'Choose: '; read -r choice
        case "$choice" in
            1) SERVER_NAME=$(prompt_value "Server name" "$SERVER_NAME") ;;
            2) SERVER_PASSWORD=$(prompt_password) ;;
            3) REGION=$(prompt_value "Region" "$REGION") ;;
            4)
                say "1) Solo  2) Duo  3) Trio"
                printf 'Choose: '; read -r m
                case "$m" in 1) MODE="Solo";; 2) MODE="Duo";; 3) MODE="Trio";; *) warn "Kept $MODE";; esac
                ;;
            5)
                printf 'Bots on or off? [%s]: ' "$BOTS"; read -r b
                case "$b" in on|off) BOTS=$b ;; "") ;; *) warn "Type on or off" ;; esac
                ;;
            6) MIN_PLAYERS=$(prompt_value "Min players to start" "$MIN_PLAYERS") ;;
            7) MAX_PLAYERS=$(prompt_value "Max players" "$MAX_PLAYERS") ;;
            8) GAME_PORT=$(prompt_value "Game port" "$GAME_PORT") ;;
            9) QUERY_PORT=$(prompt_value "Query port" "$QUERY_PORT") ;;
            10)
                ensure_dirs
                [ -f "$CONFIG_FILE" ] || apply_config
                "${EDITOR:-nano}" "$CONFIG_FILE"
                ;;
            0|"") break ;;
            *) warn "Pick a number from the list." ;;
        esac
        save_settings
        if is_installed && [ "$choice" != "10" ]; then apply_config; fi
        if server_pid >/dev/null; then
            warn "Server is running - restart it (menu option 4) for changes to take effect."
        fi
    done
    save_settings
}

# ---------- live status + kick ----------
console_cmd() {
    if [ -p "$STDIN_FIFO" ]; then
        printf '%s\n' "$1" > "$STDIN_FIFO"
        return 0
    fi
    return 1
}

query_a2s() {
    GAME_PORT="$GAME_PORT" QUERY_PORT="$QUERY_PORT" python3 - <<'PYEOF'
import os, socket, struct

def cstr(data, off):
    end = data.index(b"\x00", off)
    return data[off:end].decode("utf-8", "replace"), end + 1

def query(port, payload, expect):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(1.5)
    try:
        sock.sendto(payload, ("127.0.0.1", port))
        data, _ = sock.recvfrom(8192)
        if len(data) >= 9 and data[4] == 0x41:  # challenge
            challenge = data[5:9]
            if payload[4] == 0x54:
                sock.sendto(payload + challenge, ("127.0.0.1", port))
            else:
                sock.sendto(payload[:5] + challenge, ("127.0.0.1", port))
            data, _ = sock.recvfrom(8192)
        if len(data) > 5 and data[4] == expect:
            return data
    except Exception:
        pass
    finally:
        sock.close()
    return None

ports = []
for key in ("QUERY_PORT", "GAME_PORT"):
    try:
        p = int(os.environ[key])
        if p not in ports:
            ports.append(p)
    except Exception:
        pass

info = None
used_port = None
for port in ports:
    info = query(port, b"\xff\xff\xff\xff\x54Source Engine Query\x00", 0x49)
    if info:
        used_port = port
        break

if not info:
    print("Player query: no answer on query/game port (server may not support A2S queries)")
else:
    try:
        off = 6  # header + type + protocol
        name, off = cstr(info, off)
        mapname, off = cstr(info, off)
        folder, off = cstr(info, off)
        game, off = cstr(info, off)
        off += 2  # app id
        players, maxplayers, bots = info[off], info[off+1], info[off+2]
        print("Server: %s | Map: %s | Players: %d/%d | Bots: %d" % (name, mapname, players, maxplayers, bots))
    except Exception as e:
        print("Player query: answered on port %d but could not parse info (%s)" % (used_port, e))

    pdata = query(used_port, b"\xff\xff\xff\xff\x55\xff\xff\xff\xff", 0x44)
    if pdata and len(pdata) > 6:
        try:
            count = pdata[5]
            off = 6
            print("Players online (%d):" % count)
            for _ in range(count):
                off += 1  # index
                pname, off = cstr(pdata, off)
                score, duration = struct.unpack_from("<if", pdata, off)
                off += 8
                mins = int(duration // 60); secs = int(duration % 60)
                print("  - %s (score %d, connected %dm %02ds)" % (pname, score, mins, secs))
            if count == 0:
                print("  (nobody yet)")
        except Exception:
            print("Players online: list could not be parsed")
PYEOF
}

connected_peers() {
    # Unique peer IP:port talking UDP to the game/query ports
    ss -uan 2>/dev/null | awk -v gp=":$GAME_PORT" -v qp=":$QUERY_PORT" '
        $5 ~ (gp"$") || $5 ~ (qp"$") {
            peer = $6
            if (peer !~ /^\*:/ && peer !~ /^0\.0\.0\.0:/ && peer !~ /^\[::\]:/) print peer
        }' | sort -u
}

timed_input() {
    # Prints one line if typed within $1 seconds; exit 1 on timeout.
    python3 - "$1" <<'PYEOF'
import os, select, sys
timeout = float(sys.argv[1])
try:
    fd = os.open("/dev/tty", os.O_RDONLY)
except OSError:
    fd = 0
buf = b""
while True:
    ready, _, _ = select.select([fd], [], [], timeout)
    if not ready:
        sys.exit(1)
    chunk = os.read(fd, 1)
    if not chunk:
        break
    if chunk == b"\n":
        break
    buf += chunk
    timeout = 5
sys.stdout.write(buf.decode("utf-8", "replace").strip())
PYEOF
}

live_status() {
    while :; do
        clear 2>/dev/null
        head2 "=== LIVE STATUS - $SERVER_NAME ==="
        if pid=$(server_pid); then
            ok "Running (PID $pid)"
            ps -o pid,etime,%cpu,%mem -p "$pid" 2>/dev/null | tail -n 1
        else
            err "Server is NOT running. Start it from the menu first."
        fi
        if [ -f "$LOG_FILE" ]; then
            map=$(grep -oE 'LoadMap\(/Game/Levels/[^)]+' "$LOG_FILE" 2>/dev/null | tail -n 1 | sed 's|.*/||')
            state=$(grep -oE 'Match State Changed from [A-Za-z]+ to [A-Za-z]+' "$LOG_FILE" 2>/dev/null | tail -n 1)
            faction=$(grep -oE 'FactionSize : \[[0-9]+\], nbr Teams : \[[0-9]+\]' "$LOG_FILE" 2>/dev/null | tail -n 1)
            botfill=$(grep -oE 'botfill mode to \[(TRUE|FALSE)\]' "$LOG_FILE" 2>/dev/null | tail -n 1)
            [ -n "$map" ] && say "Map        : $map"
            [ -n "$state" ] && say "Match state: ${state#Match State Changed from }"
            [ -n "$faction" ] && say "Mode       : $faction  $botfill"
            joins=$(grep -c 'NotifyAcceptingConnection' "$LOG_FILE" 2>/dev/null || echo 0)
            say "Connection attempts accepted (this run): $joins"
        fi
        say "Listening UDP sockets:"
        ss -lun 2>/dev/null | grep -E ":($GAME_PORT|$QUERY_PORT) " | sed 's/^/  /' || say "  (none - server not listening on $GAME_PORT/$QUERY_PORT)"
        say ""
        query_a2s
        say ""
        say "Connected UDP peers (game port $GAME_PORT):"
        peers=$(connected_peers)
        if [ -n "$peers" ]; then
            printf '%s\n' "$peers" | sed 's/^/  - /'
            say "  ($(printf '%s\n' "$peers" | wc -l) connection(s) - includes players and browser ping checks)"
        else
            say "  (none seen - nobody connected, or the server uses one shared socket)"
        fi
        say ""
        say "Recent join/leave events from the log:"
        if [ -f "$LOG_FILE" ]; then
            grep -iE 'join|connect|login|disconnect|kick|player.*(entered|left)' "$LOG_FILE" 2>/dev/null | tail -n 8 | sed 's/^/  /'
        else
            say "  (no log yet)"
        fi
        printf '\nRefreshing every 3 seconds. [Enter]=back  k=kick a player  '
        choice=$(timed_input 3)
        if [ $? -eq 0 ]; then
            case "$choice" in
                k|K) kick_menu ;;
                "") return 0 ;;
            esac
        fi
    done
}

kick_menu() {
    head2 "--- Kick a player ---"
    say "Deceive Inc. has no documented admin/RCON kick command, so this"
    say "tries the server console first, then can firewall-block their IP,"
    say "which definitely cuts their connection."
    say ""
    query_a2s
    say ""
    peers=$(connected_peers)
    if [ -z "$peers" ]; then
        warn "No connected peers seen, so there is no IP to block."
        printf 'Player name to try console-kicking (blank to cancel): '; read -r pname
        [ -n "$pname" ] || return 0
        console_cmd "kick $pname" && say "Sent console command: kick $pname"
        console_cmd "KickPlayer $pname"
        say "Check the live status / log to see if it worked."
        pause
        return 0
    fi
    say "Connected peers:"
    i=1
    printf '%s\n' "$peers" | while IFS= read -r peer; do
        printf ' %s) %s\n' "$i" "$peer"; i=$((i+1))
    done
    printf 'Number to kick (blank to cancel): '; read -r num
    [ -n "$num" ] || return 0
    peer=$(printf '%s\n' "$peers" | sed -n "${num}p")
    if [ -z "$peer" ]; then warn "No such number."; pause; return 0; fi
    ip=$(printf '%s' "$peer" | sed -E 's/^\[?([0-9a-fA-F.:]+)\]?:[0-9]+$/\1/')
    lip=$(lan_ip)
    case "$ip" in
        192.168.*|10.*|172.1[6-9].*|172.2[0-9].*|172.3[01].*|127.*)
            warn "WARNING: $ip is a local/LAN address - that could be YOU on PS5 in the same house." ;;
    esac
    [ "$ip" = "$lip" ] && warn "WARNING: that is this PC's own LAN IP."
    printf 'Kick %s? Type yes: ' "$peer"; read -r confirm
    [ "$confirm" = "yes" ] || { say "Cancelled."; pause; return 0; }

    printf 'Player name if you know it (for console kick, blank to skip): '; read -r pname
    if [ -n "$pname" ]; then
        console_cmd "kick $pname" && say "Sent console command: kick $pname"
        console_cmd "KickPlayer $pname"
        sleep 2
    fi
    printf 'Also firewall-block %s from the game port? [Y/n] ' "$ip"; read -r ans
    case "$ans" in
        n|N) say "Console kick only. Check live status to see if they dropped." ;;
        *)
            if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -qi 'Status: active'; then
                sudo ufw deny from "$ip" to any port "$GAME_PORT" proto udp
            elif command -v nft >/dev/null 2>&1; then
                sudo nft add rule inet filter input ip saddr "$ip" udp dport "$GAME_PORT" drop 2>/dev/null \
                || sudo iptables -I INPUT -s "$ip" -p udp --dport "$GAME_PORT" -j DROP
            else
                sudo iptables -I INPUT -s "$ip" -p udp --dport "$GAME_PORT" -j DROP
            fi
            printf '%s\n' "$ip" >> "$BASE/blocked-ips.txt"
            ok "Blocked $ip on UDP $GAME_PORT. Their connection will drop/time out."
            say "To unblock later: menu option 12, or remove the firewall rule for $ip."
            ;;
    esac
    pause
}

unblock_menu() {
    head2 "--- Blocked IPs ---"
    if [ ! -s "$BASE/blocked-ips.txt" ]; then
        say "Nobody is blocked."
        pause; return 0
    fi
    cat -n "$BASE/blocked-ips.txt"
    printf 'Number to unblock (blank to cancel): '; read -r num
    [ -n "$num" ] || return 0
    ip=$(sed -n "${num}p" "$BASE/blocked-ips.txt")
    [ -n "$ip" ] || { warn "No such number."; pause; return 0; }
    if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -qi 'Status: active'; then
        sudo ufw delete deny from "$ip" to any port "$GAME_PORT" proto udp
    fi
    sudo iptables -D INPUT -s "$ip" -p udp --dport "$GAME_PORT" -j DROP 2>/dev/null
    # nft rules need a handle; show matching rules if any remain
    if command -v nft >/dev/null 2>&1; then
        sudo nft -a list ruleset 2>/dev/null | grep "$ip" || true
    fi
    grep -v "^$ip\$" "$BASE/blocked-ips.txt" > "$BASE/blocked-ips.txt.tmp" 2>/dev/null
    mv "$BASE/blocked-ips.txt.tmp" "$BASE/blocked-ips.txt"
    ok "Unblocked $ip (if an nft rule was listed above, delete it with: sudo nft delete rule inet filter input handle <number>)"
    pause
}

connection_check() {
    head2 "--- Connection check (999 / 9999 ping) ---"
    say "Officially, a server showing 9999 ping in the browser means the"
    say "UDP ports are not reachable from outside. In-game 999 usually"
    say "means the same query path is failing, even if gameplay connects."
    say ""
    if pid=$(server_pid); then ok "Server running (PID $pid)"; else err "Server NOT running"; fi
    say ""
    say "Config file port settings ($CONFIG_FILE):"
    if [ -f "$CONFIG_FILE" ]; then
        grep -iE '^(GamePort|QueryPort|bEnableUPnP|ServerRegion|ServerName)=' "$CONFIG_FILE" | sed 's/^/  /'
    else
        say "  (no config file yet)"
    fi
    say "Script settings: game UDP $GAME_PORT, query UDP $QUERY_PORT, region $REGION"
    say ""
    say "Listening UDP sockets:"
    ss -lunp 2>/dev/null | grep -E ":($GAME_PORT|$QUERY_PORT) " | sed 's/^/  /' \
        || ss -lun 2>/dev/null | grep -E ":($GAME_PORT|$QUERY_PORT) " | sed 's/^/  /' \
        || say "  NONE - the server is not listening on those ports. Check the log."
    say ""
    lip=$(lan_ip)
    vpn_warning
    say "Network interfaces:"
    ip -4 -o addr show scope global 2>/dev/null | awk '{split($4,a,"/"); print "  " $2 "  " a[1]}'
    say "This PC LAN IP : $lip"
    say "Default route source IP: $(default_route_src)"
    say "Public IP      : $(public_ip)"
    say ""
    say "UPnP / port lines from the server log:"
    if [ -f "$LOG_FILE" ]; then
        grep -iE 'upnp|port.*(forward|map|open)|nat' "$LOG_FILE" 2>/dev/null | tail -n 10 | sed 's/^/  /'
    fi
    say ""
    head2 "Fix checklist:"
    say "1. Router: forward BOTH UDP $GAME_PORT and UDP $QUERY_PORT to $lip"
    say "   (not just $GAME_PORT - the query port is what ping uses)."
    say "2. Restart the server after forwarding (menu option 4)."
    say "3. If your friend sees a normal ping but YOUR PS5 shows 999,"
    say "   that is your router not hairpinning (looping back) to your"
    say "   own public IP. Gameplay is usually fine; it is cosmetic."
    say "4. If everyone sees 999/9999: check the router WAN IP matches"
    say "   the public IP above. If it starts 100.64-100.127, your ISP"
    say "   uses CGNAT and port forwarding cannot work - ask the ISP"
    say "   for a public IP, or use a tunnel/VPN with a public endpoint."
    say "5. Make sure no firewall is blocking UDP $QUERY_PORT:"
    say "   sudo ufw status   /   sudo firewall-cmd --list-ports"
    pause
}

# ---------- UPnP port forwarding ----------
ensure_upnpc() {
    if command -v upnpc >/dev/null 2>&1; then return 0; fi
    warn "miniupnpc (the upnpc tool) is not installed."
    printf 'Install it with pacman now? [Y/n] '; read -r ans
    case "$ans" in
        n|N) return 1 ;;
        *) sudo pacman -S --needed miniupnpc ;;
    esac
}


upnp_target_ip() {
    # The LAN IP the router sees this PC as (may differ from lan_ip when
    # the PC has both Wi-Fi and Ethernet). Falls back to lan_ip.
    lip=$(lan_ip)
    seen=$(upnpc -m "$lip" -s 2>/dev/null | sed -n 's/.*Local LAN ip address : \([0-9.]*\).*/\1/p' | head -n 1)
    if [ -n "$seen" ]; then printf '%s\n' "$seen"; else printf '%s\n' "$lip"; fi
}

upnp_forward() {
    ensure_upnpc || return 1
    lip=$(upnp_target_ip)
    if [ -z "$lip" ]; then err "Could not work out this PC's LAN IP."; return 1; fi
    head2 "--- UPnP: asking your router to forward UDP $GAME_PORT + $QUERY_PORT to $lip ---"
    vpn_warning
    say "Router / gateway info:"
    upnpc -m "$lip" -s 2>&1 | sed -n '1,12p' | sed 's/^/  /'
    say ""
    ok_count=0
    for port in "$GAME_PORT" "$QUERY_PORT"; do
        say "Requesting UDP $port -> $lip:$port ..."
        if upnpc -m "$lip" -e "Deceive Inc Server" -a "$lip" "$port" "$port" UDP 2>&1 | tee /tmp/deceive-upnp-last.txt | sed 's/^/  /'; then
            if grep -qiE 'is redirected|success|added' /tmp/deceive-upnp-last.txt; then
                ok_count=$((ok_count+1))
            fi
        fi
    done
    say ""
    say "Current UPnP mappings on the router:"
    mappings=$(upnpc -m "$(lan_ip)" -l 2>&1)
    printf '%s\n' "$mappings" | grep -E "UDP +($GAME_PORT|$QUERY_PORT)( |->)" | sed 's/^/  /' \
        || printf '%s\n' "$mappings" | tail -n 15 | sed 's/^/  /'
    # Mappings may already exist (e.g. created by the game itself) even
    # if our AddPortMapping was rejected - that still counts as success.
    existing=$(printf '%s\n' "$mappings" | grep -cE "UDP +($GAME_PORT|$QUERY_PORT)( |->)")
    if [ "$existing" -ge 2 ]; then ok_count=2; fi
    say ""
    if [ "$ok_count" -ge 1 ]; then
        ok "UPnP mapping requested. Restart the server (menu 4), then check ping on PS5."
        say "Mappings usually last until the router reboots - the script re-requests"
        say "them every time the server starts (if upnpc is installed)."
    else
        warn "The router did not confirm the mappings. Likely causes:"
        say "  - Code 402 (Invalid Args): router only accepts mappings for"
        say "    the exact LAN IP making the request - this script now"
        say "    detects that IP automatically, so update and retry"
        say "  - UPnP is switched off in your router settings (enable it there)"
        say "  - Your ISP uses CGNAT (router WAN IP 100.64-100.127) - UPnP cannot fix that"
        say "  - A second router / mesh node is in the way (double NAT)"
        say "Run menu option 13 for the full connection check."
    fi
}


upnp_delete_all() {
    # Delete EVERY mapping for our ports, including duplicates
    # (the game and this script can each create their own).
    command -v upnpc >/dev/null 2>&1 || return 0
    lip=$(lan_ip)
    for port in "$GAME_PORT" "$QUERY_PORT"; do
        i=0
        while [ $i -lt 20 ]; do
            remaining=$(upnpc -m "$lip" -l 2>/dev/null \
                | grep -cE "UDP +$port( |->)")
            [ "$remaining" -eq 0 ] && break
            upnpc -m "$lip" -d "$port" UDP >/dev/null 2>&1
            i=$((i+1))
        done
        remaining=$(upnpc -m "$lip" -l 2>/dev/null \
            | grep -cE "UDP +$port( |->)")
        if [ "$remaining" -eq 0 ]; then
            say "  UDP $port: all mappings deleted ($i removed)"
        else
            warn "  UDP $port: $remaining mapping(s) still there after $i tries"
        fi
    done
}

upnp_remove() {
    ensure_upnpc || return 1
    say "Removing ALL UPnP mappings for UDP $GAME_PORT + $QUERY_PORT (including duplicates)..."
    upnp_delete_all
    ok "UPnP mappings removed."
}

upnp_menu() {
    while :; do
        head2 "--- UPnP automatic port forwarding ---"
        say "This asks your router to forward UDP $GAME_PORT + $QUERY_PORT"
        say "to this PC automatically - no manual router rules needed,"
        say "as long as UPnP is enabled in the router settings."
        say ""
        say " 1) Forward ports now (UPnP)"
        say " 2) Show current UPnP mappings"
        say " 3) Remove UPnP mappings"
        say " 0) Back"
        printf 'Choose: '; read -r choice
        case "$choice" in
            1) upnp_forward; pause ;;
            2) ensure_upnpc && upnpc -m "$(lan_ip)" -l 2>&1 | sed 's/^/  /'; pause ;;
            3) upnp_remove; pause ;;
            0|"") return 0 ;;
            *) warn "Pick a number from the list." ;;
        esac
    done
}

join_diagnose() {
    head2 "--- Join problem diagnostic ---"
    say "Symptom: entering the password does nothing / bounces back"
    say "with no error. That means the join handshake never finished."
    say ""
    if pid=$(server_pid); then
        ok "Server process running (PID $pid)"
        ps -o pid,etime,%cpu,%mem -p "$pid" 2>/dev/null | sed 's/^/  /'
    else
        err "Server process NOT running - that alone explains it."
    fi
    say ""
    say "Server start / crash / exit history (last 15):"
    if [ -f "$EVENTS_FILE" ]; then
        tail -n 15 "$EVENTS_FILE" | sed 's/^/  /'
        crashes=$(grep -c 'crashed' "$EVENTS_FILE" 2>/dev/null || echo 0)
        say "  Total auto-restarts after crashes: $crashes"
        if [ "$crashes" -gt 0 ] 2>/dev/null; then
            warn "The server HAS been crashing. If a crash lines up with a"
            warn "join attempt, the server dies when someone joins - send"
            warn "server.log + server-events.log to Muse."
        fi
    else
        say "  (no history yet - start the server with this script version first)"
    fi
    say ""
    say "Last join / login / error lines from the server log:"
    if [ -f "$LOG_FILE" ]; then
        grep -iE 'join|login|connect|password|error|fatal|crash|assert|disconnect|timeout' "$LOG_FILE" 2>/dev/null | tail -n 20 | sed 's/^/  /'
    fi
    say ""
    say "Current settings the game must match:"
    say "  Server name : $SERVER_NAME"
    say "  Password    : $(password_display)  (case-sensitive, no spaces)"
    say "  Region      : $REGION  (PS5 browser region filter must include this)"
    say "  Mode        : $MODE, bots $BOTS, starts at $MIN_PLAYERS players, max $MAX_PLAYERS"
    say ""
    say "Listening UDP sockets:"
    ss -lun 2>/dev/null | grep -E ":($GAME_PORT|$QUERY_PORT) " | sed 's/^/  /' || say "  NONE"
    if command -v upnpc >/dev/null 2>&1; then
        say ""
        say "UPnP mappings on the router:"
        upnpc -m "$(lan_ip)" -l 2>&1 | grep -E "UDP +($GAME_PORT|$QUERY_PORT)( |->)" | sed 's/^/  /' \
            || say "  none found - run menu 14 option 1"
    fi
    say ""
    head2 "Most common causes, in order:"
    say "1. Ports not forwarded (999 ping = same problem). Menu 14 (UPnP)"
    say "   or forward UDP $GAME_PORT + $QUERY_PORT manually, then restart."
    say "2. Joining too soon after starting - give it 30-60 seconds to"
    say "   register in the browser before joining."
    say "3. Your own PS5 joining via the public IP when the router will"
    say "   not hairpin. Test: if your FRIEND joins fine but you cannot,"
    say "   it is hairpin/NAT loopback, not the server."
    say "4. Password typed with wrong case / extra space. It is shown above."
    say "5. Server crashing on join - check the crash history above."
    say ""
    say "If it still fails, note the exact time of a failed join, then"
    say "send Muse: server-events.log, the last 100 lines of"
    say "server.log, and this screen."
    pause
}

firewall_check() {
    head2 "--- PC firewall check ---"
    say "Even with router forwarding working, a firewall on this PC"
    say "can silently drop the incoming UDP - that gives 9999 ping"
    say "and joins that bounce back to the lobby list."
    say ""
    if command -v ufw >/dev/null 2>&1; then
        say "UFW:"
        sudo -n ufw status 2>/dev/null | sed 's/^/  /' || ufw status 2>&1 | sed 's/^/  /'
    fi
    if command -v firewall-cmd >/dev/null 2>&1 && firewall-cmd --state >/dev/null 2>&1; then
        say "firewalld: running, open ports:"
        firewall-cmd --list-ports 2>/dev/null | sed 's/^/  /'
    fi
    if command -v nft >/dev/null 2>&1; then
        say "nftables input rules mentioning drop/reject or our ports:"
        sudo -n nft list ruleset 2>/dev/null | grep -iE "drop|reject|$GAME_PORT|$QUERY_PORT" | head -n 20 | sed 's/^/  /' \
            || say "  (could not read nftables without sudo)"
    fi
    say ""
    say "Server listening sockets (check the IP - it must include"
    say "0.0.0.0 or the address the router forwards to):"
    ss -lun 2>/dev/null | grep -E ":($GAME_PORT|$QUERY_PORT) " | sed 's/^/  /' || say "  NONE - server not listening"
    say ""
    printf 'Open UDP %s + %s in the PC firewall now? [y/N] ' "$GAME_PORT" "$QUERY_PORT"
    read -r ans
    case "$ans" in
        y|Y)
            if command -v ufw >/dev/null 2>&1; then
                sudo ufw allow "$GAME_PORT/udp"
                sudo ufw allow "$QUERY_PORT/udp"
                sudo ufw status | sed 's/^/  /'
            fi
            if command -v firewall-cmd >/dev/null 2>&1 && firewall-cmd --state >/dev/null 2>&1; then
                sudo firewall-cmd --permanent --add-port="$GAME_PORT/udp"
                sudo firewall-cmd --permanent --add-port="$QUERY_PORT/udp"
                sudo firewall-cmd --reload
            fi
            if command -v nft >/dev/null 2>&1; then
                sudo nft add rule inet filter input udp dport "$GAME_PORT" accept 2>/dev/null \
                    || sudo nft add rule ip filter INPUT udp dport "$GAME_PORT" accept 2>/dev/null
                sudo nft add rule inet filter input udp dport "$QUERY_PORT" accept 2>/dev/null \
                    || sudo nft add rule ip filter INPUT udp dport "$QUERY_PORT" accept 2>/dev/null
                say "nftables accept rules added (temporary until reboot unless saved)."
            fi
            ok "Firewall opened for UDP $GAME_PORT + $QUERY_PORT. Restart server (menu 4) and retest."
            ;;
        *) say "Left firewall unchanged." ;;
    esac
    pause
}

packet_test() {
    head2 "--- Packet test: do join attempts reach this PC? ---"
    if ! command -v tcpdump >/dev/null 2>&1; then
        warn "tcpdump is not installed."
        printf 'Install it with pacman now? [Y/n] '; read -r ans
        case "$ans" in
            n|N) return 1 ;;
            *) sudo pacman -S --needed tcpdump ;;
        esac
    fi
    say "Server listening sockets:"
    ss -lun 2>/dev/null | grep -E ":($GAME_PORT|$QUERY_PORT) " | sed 's/^/  /' || say "  NONE - start the server first"
    say ""
    say "Public IP (what the internet sees): $(public_ip)"
    if command -v upnpc >/dev/null 2>&1; then
        say "Router external IP / mappings:"
        upnpc -m "$(lan_ip)" -s 2>/dev/null | grep -E 'ExternalIPAddress|Local LAN' | sed 's/^/  /'
        upnpc -m "$(lan_ip)" -l 2>/dev/null | grep -E "UDP +($GAME_PORT|$QUERY_PORT)( |->)" | sed 's/^/  /'
    fi
    say ""
    say "Now watching UDP $GAME_PORT + $QUERY_PORT for 45 seconds."
    say ">>> Tell your friend to refresh the server list and try to"
    say ">>> join NOW, while this is running. <<<"
    say ""
    out=$(sudo timeout 45 tcpdump -ni any -c 40 "udp port $GAME_PORT or udp port $QUERY_PORT" 2>/dev/null)
    if [ -z "$out" ]; then
        err "NO packets arrived at all in 45 seconds."
        say "That means traffic is not reaching this PC: router forwarding"
        say "is not actually delivering, or the game is sending your friend"
        say "to a different IP than your public IP above."
        say "Compare: public IP above vs router external IP - if they"
        say "differ, there is another NAT layer (double NAT / CGNAT)."
    else
        printf '%s\n' "$out" | sed 's/^/  /'
        say ""
        say "Packets ARE reaching this PC. If joins still fail, the server"
        say "is not replying or is replying from the wrong interface/IP."
        say "Send this output plus menu 15 to Muse."
    fi
    pause
}

fix_reply_ip() {
    head2 "--- Fix wrong reply IP ---"
    say "If this PC has two LAN addresses (e.g. .29 and .31), replies"
    say "can leave from the wrong one. The router only forwards to"
    say "one of them, so players see 9999 ping and joins bounce,"
    say "even though packets flow in both directions."
    say ""
    say "LAN addresses on this PC:"
    ip -4 -o addr show scope global 2>/dev/null | awk '{split($4,a,"/"); print "  " $2 "  " a[1]}'
    target=$(upnp_target_ip 2>/dev/null || lan_ip)
    say ""
    say "Router forwards to : $target"
    say "Default route      : $(ip -4 route show default 2>/dev/null | head -n 1)"
    say "Current reply IP   : $(default_route_src)"
    say ""
    if [ "$(default_route_src)" = "$target" ]; then
        ok "Reply IP already matches the forwarded address. Nothing to fix."
        pause; return 0
    fi
    gw=$(ip -4 route show default 2>/dev/null | sed -n 's/.*via \([0-9.]*\).*/\1/p' | head -n 1)
    dev=$(ip -4 route show default 2>/dev/null | sed -n 's/.*dev \([^ ]*\).*/\1/p' | head -n 1)
    if [ -z "$gw" ] || [ -z "$dev" ]; then
        err "Could not work out the default gateway/interface."
        pause; return 1
    fi
    say "Fix: set the preferred source address to $target on the"
    say "default route (via $gw dev $dev). Temporary until reboot /"
    say "network restart. The permanent fix is removing the extra"
    say "IP address from this PC so it only has $target."
    printf 'Apply the fix now (sudo)? [Y/n] '; read -r ans
    case "$ans" in
        n|N) say "Left unchanged." ;;
        *)
            route_line=$(ip -4 route show default 2>/dev/null | head -n 1)
            proto=$(printf '%s' "$route_line" | sed -n 's/.*proto \([^ ]*\).*/\1/p')
            metric=$(printf '%s' "$route_line" | sed -n 's/.*metric \([0-9]*\).*/\1/p')
            if sudo ip route replace default via "$gw" dev "$dev" src "$target" \
                    ${proto:+proto "$proto"} ${metric:+metric "$metric"} 2>/dev/null; then
                ok "Done. Reply IP is now: $(default_route_src)"
                say "No server restart needed - get your friend to refresh"
                say "the server list and check the ping, then join."
            else
                warn "Route change rejected. Trying source-rewrite (SNAT) instead:"
                say "replies on UDP $GAME_PORT/$QUERY_PORT will be rewritten to $target."
                if sudo nft add table ip deceive_nat 2>/dev/null; sudo nft add chain ip deceive_nat postrouting '{ type nat hook postrouting priority 100 ; }' 2>/dev/null; \
                   sudo nft add rule ip deceive_nat postrouting udp sport "{ $GAME_PORT, $QUERY_PORT }" snat to "$target" 2>/dev/null; then
                    ok "SNAT rule added. Replies will now leave as $target."
                    say "Temporary until reboot. Get your friend to refresh + join."
                elif command -v iptables >/dev/null 2>&1 && \
                     sudo iptables -t nat -A POSTROUTING -p udp --sport "$GAME_PORT" -j SNAT --to-source "$target" && \
                     sudo iptables -t nat -A POSTROUTING -p udp --sport "$QUERY_PORT" -j SNAT --to-source "$target"; then
                    ok "iptables SNAT rules added. Replies will now leave as $target."
                    say "Temporary until reboot. Get your friend to refresh + join."
                else
                    err "SNAT failed too. Last resort: remove the extra IP."
                    extra=$(default_route_src)
                    say "That is: sudo ip addr del $extra/24 dev $dev"
                    printf 'Remove %s now? [y/N] ' "$extra"; read -r ans2
                    case "$ans2" in
                        y|Y) sudo ip addr del "$extra/24" dev "$dev" \
                                 && ok "Removed. Reply IP is now: $(default_route_src)" ;;
                        *) say "Left unchanged." ;;
                    esac
                fi
            fi
            ;;
    esac
    pause
}

fix_everything() {
    head2 "=== FIX EVERYTHING (automatic repair) ==="
    say "This does, in order:"
    say " 1. Check for VPN/Tailscale exit node in the default route"
    say " 2. Remove extra LAN IP addresses (the .29/.31 problem)"
    say " 3. Request UPnP port forwarding to the correct address"
    say " 4. Restart the server"
    say " 5. Verify listening sockets, mappings and reply IP"
    say ""

    # 1. VPN check
    vpn_warning
    src=$(default_route_src)
    case "$src" in
        100.6[4-9].*|100.[7-9][0-9].*|100.1[0-1][0-9].*|100.12[0-7].*)
            if command -v tailscale >/dev/null 2>&1; then
                printf 'Turn off the Tailscale exit node now? [Y/n] '; read -r ans
                case "$ans" in
                    n|N) warn "Left VPN on - joins will probably still fail." ;;
                    *) sudo tailscale set --exit-node= 2>/dev/null \
                           || tailscale set --exit-node= 2>/dev/null \
                           || warn "Could not turn it off automatically - do it manually."
                       sleep 2 ;;
                esac
            else
                warn "Turn your VPN off manually, then run this again."
            fi
            ;;
        *) ok "1. No VPN in the default route." ;;
    esac

    # 2. Extra LAN addresses
    target=$(upnp_target_ip 2>/dev/null || lan_ip)
    say ""
    say "2. Router forwards to: $target"
    extras=$(ip -4 -o addr show scope global 2>/dev/null | awk -v t="$target" '
        $2 ~ /^(tailscale|wg|tun|tap|docker|virbr|veth|br-)/ { next }
        { split($4, a, "/"); ip = a[1]
          if ((ip ~ /^192\.168\./ || ip ~ /^10\./ ||
               ip ~ /^172\.(1[6-9]|2[0-9]|3[01])\./) && ip != t)
              print $2, ip }')
    if [ -z "$extras" ]; then
        ok "   Only one LAN address - nothing to remove."
    else
        say "   Extra LAN addresses found:"
        printf '%s\n' "$extras" | sed 's/^/     /'
        say "   These make replies leave from the wrong address"
        say "   (9999 ping, joins bouncing). Removing them is"
        say "   temporary - DHCP may bring them back on reboot."
        printf '   Remove them now (sudo)? [Y/n] '; read -r ans
        case "$ans" in
            n|N) warn "   Left extra addresses in place." ;;
            *)
                printf '%s\n' "$extras" | while read -r dev ip; do
                    sudo ip addr del "$ip/24" dev "$dev" 2>/dev/null \
                        && say "   Removed $ip from $dev" \
                        || warn "   Could not remove $ip from $dev"
                    sudo ip route del default dev "$dev" src "$ip" 2>/dev/null
                done
                ;;
        esac
    fi

    # 3. UPnP
    say ""
    say "3. Requesting UPnP forwarding..."
    if ensure_upnpc; then
        lip=$(upnp_target_ip)
        upnpc -m "$lip" -e "Deceive Inc Server" -a "$lip" "$GAME_PORT" "$GAME_PORT" UDP 2>&1 \
            | grep -iE 'redirected|failed' | sed 's/^/   /'
        upnpc -m "$lip" -e "Deceive Inc Server" -a "$lip" "$QUERY_PORT" "$QUERY_PORT" UDP 2>&1 \
            | grep -iE 'redirected|failed' | sed 's/^/   /'
        upnpc -m "$lip" -l 2>/dev/null \
            | grep -E "UDP +($GAME_PORT|$QUERY_PORT)( |->)" | sed 's/^/   /'
    fi

    # 4. Restart server
    say ""
    say "4. Restarting the server..."
    stop_server
    start_server

    # 5. Verify
    say ""
    head2 "--- Verification ---"
    say "Reply IP        : $(default_route_src)"
    say "Forwarded to    : $(upnp_target_ip 2>/dev/null || lan_ip)"
    if [ "$(default_route_src)" = "$(upnp_target_ip 2>/dev/null || lan_ip)" ]; then
        ok "Reply IP matches forwarded address."
    else
        warn "Reply IP still differs - check for a VPN or extra address."
    fi
    say "Listening:"
    ss -lun 2>/dev/null | grep -E ":($GAME_PORT|$QUERY_PORT) " | sed 's/^/  /' \
        || err "  server not listening"
    say "Public IP       : $(public_ip)"
    say ""
    ok "Done. Wait ~30 seconds, then join on PS5 / friend refreshes."
    say "If ping is still 9999, run menu 17 (packet test) during a join."
    pause
}

# ---------- game settings (TripwireServer.ini + balance profile) ----------
balance_file() {
    find "$SERVER_DIR" -iname 'CommunityBalanceProfile*.json' 2>/dev/null | head -n 1
}

list_config_keys() {
    # $1 = optional search word
    python3 - "$CONFIG_FILE" "$1" << 'PYEOF'
import re, sys
path, search = sys.argv[1], sys.argv[2].lower()
try:
    lines = open(path, encoding='utf-8', errors='replace').read().splitlines()
except OSError:
    print("  (no config file yet - install/start once first)"); sys.exit()
comment = ""
n = 0
for line in lines:
    stripped = line.strip()
    if stripped.startswith(('#', ';')):
        comment = stripped.lstrip('#; ').strip()
        continue
    m = re.match(r'^([A-Za-z0-9_]+)\s*=\s*(.*)$', stripped)
    if m:
        n += 1
        key, val = m.group(1), m.group(2)
        if search and search not in key.lower() and search not in comment.lower():
            comment = ""
            continue
        print(f"  {n:3d}) {key} = {val}")
        if comment:
            print(f"       {comment[:110]}")
        comment = ""
PYEOF
}

edit_config_key() {
    # $1 = key number as shown by list_config_keys
    python3 - "$CONFIG_FILE" "$1" << 'PYEOF'
import re, sys
path, want = sys.argv[1], int(sys.argv[2])
lines = open(path, encoding='utf-8', errors='replace').read().splitlines()
comment, n, found = "", 0, None
for i, line in enumerate(lines):
    stripped = line.strip()
    if stripped.startswith(('#', ';')):
        comment = stripped.lstrip('#; ').strip(); continue
    m = re.match(r'^([A-Za-z0-9_]+)\s*=\s*(.*)$', stripped)
    if m:
        n += 1
        if n == want:
            found = (i, m.group(1), m.group(2), comment); break
        comment = ""
if not found:
    print("NOTFOUND"); sys.exit()
i, key, val, comment = found
print(f"KEY={key}")
print(f"VAL={val}")
print(f"COMMENT={comment}")
PYEOF
}

game_settings() {
    while :; do
        head2 "--- Game settings ---"
        say "Every option in TripwireServer.ini is documented with a"
        say "comment in the file. Changes need a server restart."
        say ""
        say " 1) Show ALL settings"
        say " 2) Search settings (e.g. countdown, timer, heat, map, bot)"
        say " 3) Edit a setting by number"
        say " 4) Countdown / timer hunt (config + balance profile)"
        say " 5) Open raw config in editor"
        say " 6) Quick: lobby countdown time (currently $(grep -E '^LobbyCountdownTime=' "$CONFIG_FILE" 2>/dev/null | cut -d= -f2)s)"
        say " 7) Quick presets (sandbox / bots / random map / crossplay)"
        say " 0) Back"
        printf 'Choose: '; read -r choice || return 0
        case "$choice" in
            1) list_config_keys ""; pause ;;
            2) printf 'Search word: '; read -r word
               list_config_keys "$word"; pause ;;
            3) printf 'Setting number (from option 1/2 list): '; read -r num
               info=$(edit_config_key "$num")
               if [ "$info" = "NOTFOUND" ]; then
                   warn "No setting with that number."
               else
                   key=$(printf '%s\n' "$info" | sed -n 's/^KEY=//p')
                   val=$(printf '%s\n' "$info" | sed -n 's/^VAL=//p')
                   comment=$(printf '%s\n' "$info" | sed -n 's/^COMMENT=//p')
                   say ""
                   say "$key = $val"
                   [ -n "$comment" ] && say "  $comment"
                   printf 'New value (Enter = keep): '; read -r newval
                   if [ -n "$newval" ]; then
                       cp "$CONFIG_FILE" "$CONFIG_FILE.bak"
                       python3 - "$CONFIG_FILE" "$num" "$newval" << 'PYEOF'
import re, sys
path, want, newval = sys.argv[1], int(sys.argv[2]), sys.argv[3]
lines = open(path, encoding='utf-8', errors='replace').read().splitlines()
n = 0
for i, line in enumerate(lines):
    m = re.match(r'^(\s*[A-Za-z0-9_]+\s*=\s*).*$', line.strip())
    if m and not line.strip().startswith(('#', ';')):
        n += 1
        if n == want:
            lines[i] = m.group(1) + newval
            break
open(path, 'w', encoding='utf-8').write("\n".join(lines) + "\n")
print("saved")
PYEOF
                       ok "$key set to $newval (backup: TripwireServer.ini.bak)"
                       printf 'Restart server now to apply? [Y/n] '; read -r ans
                       case "$ans" in
                           n|N) say "Restart later with menu option 4." ;;
                           *) stop_server; start_server ;;
                       esac
                   fi
               fi
               pause ;;
            4) say "Matches in TripwireServer.ini:"
               grep -inE 'countdown|timer|delay|wait|deploy|ready|start.*time|time.*start' "$CONFIG_FILE" 2>/dev/null | sed 's/^/  /' \
                   || say "  (none)"
               bf=$(balance_file)
               say ""
               if [ -n "$bf" ]; then
                   say "Matches in balance profile ($bf):"
                   grep -inE 'countdown|timer|delay|wait|deploy|ready' "$bf" 2>/dev/null | head -n 30 | sed 's/^/  /' \
                       || say "  (none)"
               else
                   say "No CommunityBalanceProfile.json found."
               fi
               say ""
               say "If a countdown value shows above, edit it with option 3"
               say "(config) or tell Muse the exact line for the balance file."
               pause ;;
            5) ${EDITOR:-nano} "$CONFIG_FILE" ;;
            6) cur=$(grep -E '^LobbyCountdownTime=' "$CONFIG_FILE" 2>/dev/null | cut -d= -f2)
               say "LobbyCountdownTime is currently ${cur:-unknown} seconds."
               say "Note: total wait may be deploy phase + this countdown."
               printf 'New countdown seconds (e.g. 5, 10, 15): '; read -r secs
               case "$secs" in
                   ''|*[!0-9]*) warn "Numbers only." ;;
                   *) cp "$CONFIG_FILE" "$CONFIG_FILE.bak"
                      if grep -qE '^LobbyCountdownTime=' "$CONFIG_FILE"; then
                          sed -i "s/^LobbyCountdownTime=.*/LobbyCountdownTime=$secs/" "$CONFIG_FILE"
                      else
                          printf 'LobbyCountdownTime=%s\n' "$secs" >> "$CONFIG_FILE"
                      fi
                      ok "Lobby countdown set to ${secs}s."
                      printf 'Restart server now to apply? [Y/n] '; read -r ans
                      case "$ans" in
                          n|N) say "Restart later with menu option 4." ;;
                          *) stop_server; start_server ;;
                      esac ;;
               esac
               pause ;;
            7) say "Current values:"
               grep -E '^(bSandboxMode|bFillWithBots|BotsAmount|BotsDifficulty|bRandomizeMap|bCrossplay|bTournamentMode|MinimumDeployedPlayersToStart|MaxPlayers|GameMode)=' "$CONFIG_FILE" 2>/dev/null | sed 's/^/  /'
               say ""
               say "Edit any of these by number via option 1 + 3, e.g."
               say "sandbox on = any agent/loadout unlocked for everyone;"
               say "bFillWithBots + BotsAmount = bot fill; bRandomizeMap;"
               say "MinimumDeployedPlayersToStart = players needed to start."
               pause ;;

            0|"") return 0 ;;
            *) warn "Pick a number from the list." ;;
        esac
    done
}

# ---------- logs / uninstall ----------
show_logs() {
    if [ ! -f "$LOG_FILE" ]; then say "No log yet - start the server first."; return; fi
    head2 "--- Last 100 log lines ---"
    tail -n 100 "$LOG_FILE"
    printf '\nFollow the log live? [y/N] '; read -r ans
    case "$ans" in
        y|Y)
            say "Following log - press Ctrl+C to stop following."
            trap ' ' INT
            tail -f "$LOG_FILE"
            trap - INT
            ;;
    esac
}

uninstall_server() {
    warn "FULL CLEAN-OUT - this removes everything the server made:"
    say "  - Server files, SteamCMD, config, settings, logs, backups"
    say "    ($BASE)"
    say "  - UPnP port mappings on your router (UDP $GAME_PORT/$QUERY_PORT)"
    say "  - Firewall / nftables rules this script added"
    say "  - Blocked-IP rules for kicked players"
    say "  - Steam SDK copies in ~/.steam/sdk64 made during install"
    say "  - Temporary files"
    say ""
    say "It does NOT delete this script itself:"
    say "  $SCRIPT_DIR/$(basename "$0")"
    say "and it does not touch your normal Steam installation."
    say ""
    printf 'Type yes to delete everything: '; read -r ans
    if [ "$ans" != "yes" ]; then
        say "Cancelled - nothing deleted."
        return 0
    fi

    say "Stopping server..."
    stop_server

    # UPnP mappings (all duplicates)
    if command -v upnpc >/dev/null 2>&1; then
        say "Removing UPnP mappings (including duplicates)..."
        upnp_delete_all
    fi

    # Blocked IPs (kick firewall blocks)
    if [ -f "$BASE/blocked-ips.txt" ]; then
        while read -r bip; do
            [ -n "$bip" ] || continue
            sudo ufw delete deny from "$bip" to any port "$GAME_PORT" proto udp >/dev/null 2>&1
            sudo iptables -D INPUT -s "$bip" -p udp --dport "$GAME_PORT" -j DROP >/dev/null 2>&1
        done < "$BASE/blocked-ips.txt"
        say "Blocked-IP rules removed."
    fi

    # Firewall rules this script may have added
    if command -v ufw >/dev/null 2>&1; then
        sudo ufw delete allow "$GAME_PORT/udp" >/dev/null 2>&1
        sudo ufw delete allow "$QUERY_PORT/udp" >/dev/null 2>&1
    fi
    if command -v firewall-cmd >/dev/null 2>&1 && firewall-cmd --state >/dev/null 2>&1; then
        sudo firewall-cmd --permanent --remove-port="$GAME_PORT/udp" >/dev/null 2>&1
        sudo firewall-cmd --permanent --remove-port="$QUERY_PORT/udp" >/dev/null 2>&1
        sudo firewall-cmd --reload >/dev/null 2>&1
    fi
    # nftables SNAT table + accept rules from the reply-IP/firewall fixes
    sudo nft delete table ip deceive_nat >/dev/null 2>&1
    sudo nft delete rule inet filter input udp dport "$GAME_PORT" accept >/dev/null 2>&1
    sudo nft delete rule inet filter input udp dport "$QUERY_PORT" accept >/dev/null 2>&1
    say "Firewall rules cleaned."

    # Steam SDK copies made during install (only the sdk64 folder
    # this script populated; never the whole ~/.steam)
    if [ -d "$HOME/.steam/sdk64" ]; then
        rm -rf "$HOME/.steam/sdk64"
        say "Removed ~/.steam/sdk64 copies."
    fi

    # Temp files
    rm -f /tmp/deceive-upnp-last.txt

    # The data folder itself (server, steamcmd, config, logs, settings)
    case "$BASE" in
        */deceive-server-data)
            rm -rf "$BASE"
            ok "Deleted $BASE"
            ;;
        *) err "Refusing to delete unexpected path: $BASE" ;;
    esac

    ok "Clean-out complete. It is like the server was never here."
    say "Kept: $SCRIPT_DIR/$(basename "$0")"
    say "Run it and press Enter any time to install fresh."
}

# ---------- main ----------
load_settings

case "$1" in
    start)   start_server; exit $? ;;
    stop)    stop_server; exit 0 ;;
    restart) stop_server; start_server; exit $? ;;
    status)  status_server; exit 0 ;;
    install) install_server; exit $? ;;
    logs)    show_logs; exit 0 ;;
    live)    live_status; exit 0 ;;
    kick)    kick_menu; exit 0 ;;
    check)   connection_check; exit 0 ;;
    upnp)    upnp_forward; exit 0 ;;
    diagnose) join_diagnose; exit 0 ;;
    firewall) firewall_check; exit 0 ;;
    packets) packet_test; exit 0 ;;
    fixip)   fix_reply_ip; exit 0 ;;
    fixall)  fix_everything; exit 0 ;;
    settings) game_settings; exit 0 ;;
esac

while :; do
    head2 "=========================================="
    head2 " Deceive Inc. Server - $SERVER_NAME"
    head2 "=========================================="
    if pid=$(server_pid); then
        ok "Status: RUNNING (PID $pid) - $MODE, bots $BOTS, password $(password_display)"
    elif is_installed; then
        say "Status: installed, not running"
    else
        say "Status: not installed yet"
    fi
    say ""
    say " 1) Install / update + START   <- just press Enter"
    say " 2) Start server"
    say " 3) Stop server"
    say " 4) Restart server"
    say " 5) Configure (name, password, mode, bots, ports...)"
    say " 6) Status + connection info"
    say " 7) View log"
    say " 8) Uninstall (FULL clean-out, keeps this .sh file)"
    say " 9) Change server name / password  (now: '$SERVER_NAME' / '$(password_display)')"
    say "10) Shut down server and exit"
    say "11) LIVE status - players online + kick"
    say "12) Unblock a kicked IP"
    say "13) Connection check (999 / 9999 ping fix)"
    say "14) UPnP automatic port forwarding"
    say "15) Join problem diagnostic (password does nothing)"
    say "16) PC firewall check + open ports"
    say "17) Packet test (do join attempts reach this PC?)"
    say "18) Fix wrong reply IP (9999 ping with packets flowing)"
    say "19) FIX EVERYTHING automatically (VPN + extra IPs + UPnP + restart)"
    say "20) Game settings (countdown, heat, maps, bots...)"
    say " 0) Exit (server keeps running in the background)"
    printf '\nChoose [1]: '; read -r choice || exit 0
    case "$choice" in
        ""|1) install_server && start_server; pause ;;
        2) start_server; pause ;;
        3) stop_server; pause ;;
        4) stop_server; start_server; pause ;;
        5) configure_menu ;;
        6) status_server; pause ;;
        7) show_logs; pause ;;
        8) uninstall_server; pause ;;
        9) quick_name_password; pause ;;
       10) stop_server; say "Bye. Run 'sh deceive-server.sh' any time to manage it."; exit 0 ;;
       11) live_status ;;
       12) unblock_menu ;;
       13) connection_check ;;
       14) upnp_menu ;;
       15) join_diagnose ;;
       16) firewall_check ;;
       17) packet_test ;;
       18) fix_reply_ip ;;
       19) fix_everything ;;
       20) game_settings ;;
        0) say "Bye. Run 'sh deceive-server.sh' any time to manage it."; exit 0 ;;
        *) warn "Pick a number from the list." ;;
    esac
done
