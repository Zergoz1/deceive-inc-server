#!/usr/bin/env python3
"""
Deceive Inc. Server - GUI control panel
Double-click deceive-gui.sh (or run: python3 deceive-gui.py)
Opens a local dashboard in your browser. No internet needed.
Drives deceive-server.sh in the same folder.
"""
import argparse, hashlib, hmac, json, os, re, secrets, subprocess, sys, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "deceive-server.sh"
DATA = HERE / "deceive-server-data"
CONFIG = DATA / "config" / "TripwireServer.ini"
SETTINGS = DATA / "settings.conf"
LOG = DATA / "server.log"
EVENTS = DATA / "server-events.log"
PIDFILE = DATA / "server.pid"
PORT = 8765
HOST = "127.0.0.1"
PASSWORD = os.environ.get("DECEIVE_GUI_PASSWORD", "")
SESSIONS = set()

# ---------------- state helpers ----------------
def read_settings():
    s = {"SERVER_NAME": "Deceive Inc. Server", "SERVER_PASSWORD": "",
         "REGION": "eu", "MODE": "Solo", "BOTS": "off",
         "MIN_PLAYERS": "2", "MAX_PLAYERS": "12",
         "GAME_PORT": "7777", "QUERY_PORT": "7778"}
    try:
        for line in SETTINGS.read_text(errors="replace").splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                if k.strip() in s:
                    s[k.strip()] = v.strip()
    except OSError:
        pass
    return s

def write_settings(s):
    DATA.mkdir(parents=True, exist_ok=True)
    SETTINGS.write_text("".join(f"{k}={v}\n" for k, v in s.items()))

def server_pid():
    try:
        pid = int(PIDFILE.read_text().strip())
        if os.environ.get("FLATPAK_ID"):
            # Host PID namespace differs inside sandbox; ask the host
            r = subprocess.run(["flatpak-spawn", "--host", "kill", "-0",
                                str(pid)], capture_output=True, timeout=5)
            return pid if r.returncode == 0 else None
        os.kill(pid, 0)
        return pid
    except Exception:
        return None

def is_installed():
    srv = DATA / "server"
    return srv.exists() and any(srv.rglob("*Server*Shipping"))

def tail(path, n=60):
    try:
        lines = path.read_text(errors="replace").splitlines()
        return lines[-n:]
    except OSError:
        return []

def log_info():
    info = {"map": None, "state": None, "faction": None,
            "botfill": None, "joins": 0, "events": []}
    try:
        text = LOG.read_text(errors="replace")
    except OSError:
        return info
    m = re.findall(r"LoadMap\(/Game/Levels/[^)]+", text)
    if m:
        info["map"] = m[-1].split("/")[-1]
    m = re.findall(r"Match State Changed from (\w+) to (\w+)", text)
    if m:
        info["state"] = f"{m[-1][0]} → {m[-1][1]}"
    m = re.findall(r"FactionSize : \[(\d+)\], nbr Teams : \[(\d+)\]", text)
    if m:
        info["faction"] = f"{m[-1][0]} per team · {m[-1][1]} teams"
    m = re.findall(r"botfill mode to \[(TRUE|FALSE)\]", text)
    if m:
        info["botfill"] = "bots ON" if m[-1] == "TRUE" else "bots OFF"
    info["joins"] = text.count("NotifyAcceptingConnection")
    ev = [l for l in text.splitlines()
          if re.search(r"join|connect|login|disconnect|kick|Match State|LoadMap", l, re.I)]
    info["events"] = ev[-10:]
    return info

def peers(game_port):
    out = []
    try:
        cmd = (["flatpak-spawn", "--host", "ss", "-uan"]
               if os.environ.get("FLATPAK_ID") else ["ss", "-uan"])
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        for line in r.stdout.splitlines():
            if f":{game_port} " in line or f":{game_port}\t" in line:
                parts = line.split()
                # ss -uan: State Recv-Q Send-Q Local Peer [Process]
                if len(parts) >= 5 and parts[4] not in ("*:*", "0.0.0.0:*", "[::]:*"):
                    out.append(parts[4])
    except Exception:
        pass
    return sorted(set(out))

def peers_from_log():
    # UDP listening socket shows no peers in ss; parse join log instead.
    peers = {}
    try:
        text = LOG.read_text(errors="replace")
    except OSError:
        return []
    last_ip = None
    for line in text.splitlines():
        m = re.search(r"NotifyAcceptingConnection accepted from: ([0-9.]+):(\d+)", line)
        if m:
            last_ip = f"{m.group(1)}:{m.group(2)}"
            peers.setdefault(last_ip, last_ip)
            continue
        m = re.search(r"Login request:.*?[?&]Name=([^ ?]+)", line)
        if m and last_ip:
            peers[last_ip] = f"{m.group(1)} ({last_ip})"
            continue
        m = re.search(r"(?:Close|Disconnect|RemoveClientConnection|ConnectionLost).*?([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+):(\d+)", line, re.I)
        if m:
            peers.pop(f"{m.group(1)}:{m.group(2)}", None)
    return sorted(peers.values())

def listening(game_port, query_port):
    out = []
    try:
        cmd = (["flatpak-spawn", "--host", "ss", "-lun"]
               if os.environ.get("FLATPAK_ID") else ["ss", "-lun"])
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
        for line in r.stdout.splitlines():
            if f":{game_port} " in line or f":{query_port} " in line:
                out.append(" ".join(line.split()))
    except Exception:
        pass
    return out

def proc_stats(pid):
    try:
        r = subprocess.run(["ps", "-o", "etime=,%cpu=,%mem=", "-p", str(pid)],
                           capture_output=True, text=True, timeout=5)
        parts = r.stdout.split()
        if len(parts) == 3:
            return {"uptime": parts[0], "cpu": parts[1], "mem": parts[2]}
    except Exception:
        pass
    return {}

def lan_ips():
    out = []
    try:
        r = subprocess.run(["ip", "-4", "-o", "addr", "show", "scope", "global"],
                           capture_output=True, text=True, timeout=5)
        for line in r.stdout.splitlines():
            parts = line.split()
            if len(parts) >= 4:
                out.append({"dev": parts[1], "ip": parts[3].split("/")[0]})
    except Exception:
        pass
    return out

def default_src():
    try:
        r = subprocess.run(["ip", "-4", "route", "get", "1.1.1.1"],
                           capture_output=True, text=True, timeout=5)
        m = re.search(r"src ([0-9.]+)", r.stdout)
        return m.group(1) if m else None
    except Exception:
        return None

def config_entries():
    entries, comment = [], ""
    try:
        lines = CONFIG.read_text(errors="replace").splitlines()
    except OSError:
        return entries
    for line in lines:
        st = line.strip()
        if st.startswith(("#", ";")):
            comment = st.lstrip("#; ").strip()
            continue
        m = re.match(r"^([A-Za-z0-9_]+)\s*=\s*(.*)$", st)
        if m:
            entries.append({"key": m.group(1), "value": m.group(2),
                            "comment": comment})
            comment = ""
    return entries

def set_config(key, value):
    # Seed full packaged config first; a stripped config hides the
    # server from the browser.
    packaged = DATA / "server" / "DeceiveInc" / "TripwireServer.ini"
    try:
        if packaged.exists() and (not CONFIG.exists()
                                  or CONFIG.stat().st_size < 1000):
            CONFIG.parent.mkdir(parents=True, exist_ok=True)
            CONFIG.write_bytes(packaged.read_bytes())
    except OSError:
        pass
    try:
        lines = CONFIG.read_text(errors="replace").splitlines()
    except OSError:
        lines = []
    done = False
    for i, line in enumerate(lines):
        if re.match(rf"^\s*{re.escape(key)}\s*=", line):
            lines[i] = f"{key}={value}"
            done = True
            break
    if not done:
        lines.append(f"{key}={value}")
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    if CONFIG.exists():
        (CONFIG.parent / "TripwireServer.ini.bak").write_text(
            CONFIG.read_text(errors="replace"))
    CONFIG.write_text("\n".join(lines) + "\n")

# ---------------- background jobs ----------------
JOBS = {}
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
JOB_LOCK = threading.Lock()

def run_job(name, cmd, stdin_data=None):
    with JOB_LOCK:
        if name in JOBS and JOBS[name]["running"]:
            return False
        JOBS[name] = {"running": True, "output": [], "started": time.time(), "proc": None}
    def worker():
        try:
            p = subprocess.Popen(cmd, cwd=str(HERE), stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, bufsize=1)
            with JOB_LOCK:
                JOBS[name]["proc"] = p
            if stdin_data:
                try:
                    p.stdin.write(stdin_data)
                    p.stdin.close()
                except Exception:
                    pass
            for line in p.stdout:
                with JOB_LOCK:
                    JOBS[name]["output"].append(ANSI_RE.sub("", line).rstrip())
                    JOBS[name]["output"] = JOBS[name]["output"][-300:]
            p.wait()
            with JOB_LOCK:
                JOBS[name]["output"].append(f"[finished, exit code {p.returncode}]")
        except Exception as e:
            with JOB_LOCK:
                JOBS[name]["output"].append(f"[error: {e}]")
        finally:
            with JOB_LOCK:
                JOBS[name]["running"] = False
    threading.Thread(target=worker, daemon=True).start()
    return True

def script_cmd(*args):
    # Inside Flatpak the sandbox has no sudo/pacman/host tools, so run
    # the script on the host (manifest grants org.freedesktop.Flatpak).
    if os.environ.get("FLATPAK_ID"):
        fake_home = HERE / "home"
        for sub in (".config", ".local/share", ".cache", ".steam/sdk64"):
            (fake_home / sub).mkdir(parents=True, exist_ok=True)
        return ["flatpak-spawn", "--host", f"--directory={HERE}",
                f"--env=HOME={fake_home}",
                f"--env=DECEIVE_REAL_HOME={Path.home()}",
                "sh", str(SCRIPT), *args]
    return ["sh", str(SCRIPT), *args]


def check_auth(handler):
    if not PASSWORD:
        return True
    cookie = handler.headers.get("Cookie", "")
    for part in cookie.split(";"):
        part = part.strip()
        if part.startswith("session=") and part[8:] in SESSIONS:
            return True
    # API token header (for scripts / native GUI)
    if hmac.compare_digest(handler.headers.get("X-Panel-Token", ""), PASSWORD):
        return True
    return False

LOGIN_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8">
<title>Deceive Inc. Server - Login</title><style>
body{background:#0b0e14;color:#e8ecf4;font-family:system-ui,sans-serif;
display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0}
.card{background:#141a26;border:1px solid #26314a;border-radius:16px;padding:34px;
width:320px;text-align:center;box-shadow:0 16px 40px #000a}
h1{font-size:20px}h1 span{color:#ffb347}
input{width:100%;box-sizing:border-box;background:#0d1220;color:#e8ecf4;
border:1px solid #26314a;border-radius:9px;padding:12px;margin:16px 0;font-size:15px}
button{width:100%;background:linear-gradient(135deg,#ffb347,#ff7847);border:0;
padding:12px;border-radius:11px;font-weight:700;cursor:pointer;font-size:15px}
.err{color:#ff5470;font-size:13px;min-height:18px}

/* ===== v2 design: aurora, glass, motion ===== */
body::before,body::after{content:"";position:fixed;inset:-40%;z-index:-2;pointer-events:none;
background:conic-gradient(from 0deg at 50% 50%,transparent 0deg,#ffb34722 60deg,transparent 130deg,#4dd8ff1e 210deg,transparent 290deg,#ff54701c 340deg,transparent 360deg);
animation:aurora 26s linear infinite;filter:blur(60px)}
body::after{animation-duration:38s;animation-direction:reverse;opacity:.7}
@keyframes aurora{to{transform:rotate(360deg) scale(1.15)}}
#particles{position:fixed;inset:0;z-index:-1;pointer-events:none}
.card{background:linear-gradient(160deg,#1c2740cc,#111827d9);backdrop-filter:blur(14px);
border:1px solid #ffffff1f;transition:transform .35s cubic-bezier(.2,1.2,.3,1),box-shadow .35s,border-color .35s;
transform-style:preserve-3d;will-change:transform}
.card:hover{border-color:#ffb34766;box-shadow:0 22px 50px #000c,0 0 0 1px #ffb34733,0 0 42px #ffb34722}
.card h2{background:linear-gradient(90deg,var(--acc),var(--cyan),var(--acc));
background-size:200% 100%;-webkit-background-clip:text;background-clip:text;color:transparent;
animation:shine 5s linear infinite}
@keyframes shine{to{background-position:200% 0}}
button{position:relative;overflow:hidden}
button::after{content:"";position:absolute;inset:0;
background:linear-gradient(115deg,transparent 30%,#ffffff55 50%,transparent 70%);
transform:translateX(-120%);transition:transform .6s}
button:hover::after{transform:translateX(120%)}
.pill{backdrop-filter:blur(10px);transition:all .4s}
.row b{transition:color .3s}
pre{scroll-behavior:smooth}
input,select{transition:border-color .25s,box-shadow .25s,transform .25s}
input:focus,select:focus{box-shadow:0 0 0 3px #ffb34744,0 6px 18px #0007;transform:translateY(-1px)}
.logo{animation:float 3s ease-in-out infinite,glow 2.4s ease-in-out infinite}
@keyframes glow{0%,100%{filter:drop-shadow(0 0 8px #ffb34766)}50%{filter:drop-shadow(0 0 22px #ffb347cc)}}
h1 span{background-size:200% 100%;animation:shine 4s linear infinite}
.peer{animation:rise .4s both}
::-webkit-scrollbar{width:9px;height:9px}::-webkit-scrollbar-thumb{
background:linear-gradient(var(--acc),var(--acc2));border-radius:99px}
::-webkit-scrollbar-track{background:#0d1220}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
</style></head><body>
<canvas id="particles"></canvas><form class="card" method="POST" action="/login">
<div style="font-size:42px">🕵️</div>
<h1>DECEIVE INC. <span>SERVER</span></h1>
<p style="color:#8b96b0;font-size:13px">Enter the panel password</p>
<input type="password" name="password" autofocus placeholder="Password">
<div class="err">__ERR__</div>
<button>Unlock panel</button></form></body></html>"""

# ---------------- HTTP ----------------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not check_auth(self):
            body = LOGIN_HTML.replace("__ERR__", "").encode()
            self.send_response(401)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers(); self.wfile.write(body); return
        if self.path in ("/", "/index.html"):
            body = HTML.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/status":
            s = read_settings()
            pid = server_pid()
            self.send_json({
                "running": pid is not None, "pid": pid,
                "installed": is_installed(),
                "settings": s,
                "stats": proc_stats(pid) if pid else {},
                "log": log_info(),
                 "peers": sorted(set(peers(s["GAME_PORT"]) + peers_from_log())),
                "blocked": [l.strip() for l in (DATA/"blocked-ips.txt").read_text().splitlines() if l.strip()] if (DATA/"blocked-ips.txt").exists() else [],
                "listening": listening(s["GAME_PORT"], s["QUERY_PORT"]),
                "lan": lan_ips(), "default_src": default_src(),
                "log_tail": tail(LOG, 40),
                "events_tail": tail(EVENTS, 15),
                "jobs": {k: {"running": v["running"],
                             "output": v["output"][-60:]}
                         for k, v in JOBS.items()},
            })
        elif self.path == "/api/settings":
            self.send_json({"entries": config_entries()})
        else:
            self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        if self.path == "/login":
            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length).decode(errors="replace")
            from urllib.parse import parse_qs
            pw = parse_qs(body).get("password", [""])[0]
            if PASSWORD and hmac.compare_digest(pw, PASSWORD):
                token = secrets.token_hex(24)
                SESSIONS.add(token)
                self.send_response(303)
                self.send_header("Location", "/")
                self.send_header("Set-Cookie",
                    f"session={token}; HttpOnly; Path=/; SameSite=Strict")
                self.end_headers()
            else:
                page = LOGIN_HTML.replace("__ERR__", "Wrong password").encode()
                self.send_response(401)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers(); self.wfile.write(page)
            return
        if not check_auth(self):
            return self.send_json({"ok": False, "error": "login required"}, 401)
        try:
            length = int(self.headers.get("Content-Length", 0))
            data = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            data = {}
        action = self.path.replace("/api/", "")
        s = read_settings()

        if action == "shutdown":
            stop_server = bool(data.get("stop_server"))
            self.send_json({"ok": True})
            def _shutdown():
                time.sleep(0.3)
                # Kill any job still running (install/start/etc.) so
                # nothing is left orphaned in the background.
                with JOB_LOCK:
                    procs = [j.get("proc") for j in JOBS.values()
                             if j.get("running") and j.get("proc")]
                for p in procs:
                    try:
                        p.terminate()
                    except Exception:
                        pass
                if stop_server:
                    try:
                        subprocess.run(script_cmd("stop"), cwd=str(HERE),
                                       timeout=30,
                                       stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL)
                    except Exception:
                        pass
                os._exit(0)
            threading.Thread(target=_shutdown, daemon=True).start()
            return
        elif action == "clear_console":
            with JOB_LOCK:
                for _j in JOBS.values():
                    _j["output"] = []
            ok = True
        elif action == "start":
            ok = run_job("server", script_cmd("start"))
        elif action == "stop":
            ok = run_job("server", script_cmd("stop"))
        elif action == "restart":
            ok = run_job("server", script_cmd("restart"))
        elif action == "install":
            ok = run_job("install", script_cmd("install"),
                         stdin_data="\n\n\n\n")
        elif action == "fixall":
            # answers: yes to exit-node off, yes to remove extra IPs
            ok = run_job("fixall", script_cmd("fixall"),
                         stdin_data="y\ny\n\n\n")
        elif action == "upnp":
            ok = run_job("upnp", script_cmd("upnp"))
        elif action == "name_password":
            s["SERVER_NAME"] = data.get("name", s["SERVER_NAME"]) or s["SERVER_NAME"]
            s["SERVER_PASSWORD"] = data.get("password", "")  # empty = unlocked
            write_settings(s)
            set_config("ServerName", s["SERVER_NAME"])
            set_config("Password", s["SERVER_PASSWORD"])
            ok = True
        elif action == "quick":
            for k in ("MODE", "BOTS", "MIN_PLAYERS", "MAX_PLAYERS", "REGION"):
                if k in data:
                    s[k] = str(data[k])
            write_settings(s)
            set_config("GameMode", s["MODE"])
            set_config("bFillWithBots", "true" if s["BOTS"] == "on" else "false")
            set_config("MinimumDeployedPlayersToStart", s["MIN_PLAYERS"])
            set_config("MaxPlayers", s["MAX_PLAYERS"])
            set_config("ServerRegion", s["REGION"])
            ok = True
        elif action == "countdown":
            secs = str(int(data.get("seconds", 10)))
            set_config("LobbyCountdownTime", secs)
            ok = True
        elif action == "set_config":
            set_config(data["key"], str(data["value"]))
            ok = True
        elif action in ("kick", "block", "unblock"):
            ip = data.get("ip", "")
            name = re.sub(r"[^A-Za-z0-9_\-]", "", data.get("name", ""))
            if not re.match(r"^[0-9.]+$", ip):
                return self.send_json({"ok": False, "error": "bad ip"})
            if action == "kick":
                # Kick only: console command via stdin FIFO, no firewall
                fifo = DATA / "server.stdin"
                try:
                    fd = os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
                    os.write(fd, f"kick {name or ip}\n".encode())
                    os.close(fd)
                    ok = True
                except OSError:
                    ok = False
                # Console kick is often ignored; brief firewall drop
                # guarantees disconnect, auto-removed so they can rejoin.
                cmd = (f"pkexec sh -c 'iptables -I INPUT 1 -s {ip} -p udp --dport {s['GAME_PORT']} -j DROP; "
                       f"sleep 15; iptables -D INPUT -s {ip} -p udp --dport {s['GAME_PORT']} -j DROP'; echo kicked {ip}")
                c = ["sh", "-c", cmd]
                if os.environ.get("FLATPAK_ID"):
                    c = ["flatpak-spawn", "--host", f"--directory={HERE}"] + c
                ok = run_job("kick", c)
            elif action == "block":
                cmd = (f"if ufw status 2>/dev/null | grep -qi 'Status: active'; then "
                       f"pkexec ufw deny from {ip} to any port {s['GAME_PORT']} proto udp; "
                       f"else pkexec iptables -I INPUT 1 -s {ip} -p udp --dport {s['GAME_PORT']} -j DROP; fi; "
                       f"grep -qx {ip} {DATA}/blocked-ips.txt 2>/dev/null || echo {ip} >> {DATA}/blocked-ips.txt; echo blocked {ip}")
                c = ["sh", "-c", cmd]
                if os.environ.get("FLATPAK_ID"):
                    c = ["flatpak-spawn", "--host", f"--directory={HERE}"] + c
                ok = run_job("block", c)
            else:  # unblock
                cmd = (f"pkexec ufw delete deny from {ip} to any port {s['GAME_PORT']} proto udp "
                       f"2>/dev/null; pkexec iptables -D INPUT -s {ip} -p udp "
                       f"--dport {s['GAME_PORT']} -j DROP 2>/dev/null; "
                       f"grep -v '^{ip}$' {DATA}/blocked-ips.txt > {DATA}/blocked-ips.txt.tmp 2>/dev/null; "
                       f"mv {DATA}/blocked-ips.txt.tmp {DATA}/blocked-ips.txt 2>/dev/null; echo unblocked {ip}")
                c = ["sh", "-c", cmd]
                if os.environ.get("FLATPAWN_ID") or os.environ.get("FLATPAK_ID"):
                    c = ["flatpak-spawn", "--host", f"--directory={HERE}"] + c
                ok = run_job("unblock", c)
        elif action == "uninstall":
            if data.get("confirm") != "yes":
                return self.send_json({"ok": False, "error": "type yes"})
            _cmd = ["sh", "-c", f"printf '8\\nyes\\n\\n0\\n' | sh {SCRIPT}"]
            if os.environ.get("FLATPAK_ID"):
                _fh = HERE / "home"
                for _sub in (".config", ".local/share", ".cache", ".steam/sdk64"):
                    (_fh / _sub).mkdir(parents=True, exist_ok=True)
                _cmd = ["flatpak-spawn", "--host", f"--directory={HERE}",
                        f"--env=HOME={_fh}",
                        f"--env=DECEIVE_REAL_HOME={Path.home()}"] + _cmd
            ok = run_job("uninstall", _cmd)
        else:
            return self.send_json({"ok": False, "error": "unknown action"}, 404)
        self.send_json({"ok": bool(ok)})

HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Deceive Inc. Server — Control Panel</title>
<style>
:root{--bg:#0b0e14;--card:#141a26;--card2:#1a2233;--line:#26314a;
--txt:#e8ecf4;--mut:#8b96b0;--acc:#ffb347;--acc2:#ff7847;--ok:#3ddc84;
--bad:#ff5470;--cyan:#4dd8ff}
*{box-sizing:border-box;margin:0;padding:0}
body{background:radial-gradient(1200px 600px at 80% -10%,#2a1e3f 0,transparent 60%),
radial-gradient(900px 500px at -10% 110%,#12303a 0,transparent 55%),var(--bg);
color:var(--txt);font-family:"Segoe UI",system-ui,sans-serif;min-height:100vh;padding:22px}
header{display:flex;align-items:center;gap:16px;margin-bottom:20px;flex-wrap:wrap}
.logo{font-size:34px;filter:drop-shadow(0 0 12px #ffb34788);animation:float 3s ease-in-out infinite}
@keyframes float{0%,100%{transform:translateY(0) rotate(-4deg)}50%{transform:translateY(-6px) rotate(4deg)}}
h1{font-size:26px;letter-spacing:.5px}
h1 span{background:linear-gradient(90deg,var(--acc),var(--acc2));-webkit-background-clip:text;background-clip:text;color:transparent}
.sub{color:var(--mut);font-size:13px}
.pill{margin-left:auto;padding:8px 16px;border-radius:999px;font-weight:700;font-size:13px;
border:1px solid var(--line);background:var(--card);display:flex;gap:8px;align-items:center}
.dot{width:10px;height:10px;border-radius:50%;background:var(--bad)}
.dot.on{background:var(--ok);box-shadow:0 0 12px var(--ok);animation:pulse 1.6s infinite}
@keyframes pulse{0%{box-shadow:0 0 0 0 #3ddc8466}70%{box-shadow:0 0 0 10px transparent}100%{box-shadow:0 0 0 0 transparent}}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:16px}
.card{background:linear-gradient(160deg,var(--card2),var(--card));border:1px solid var(--line);
border-radius:16px;padding:18px;box-shadow:0 10px 30px #0008;animation:rise .5s both}
.card:nth-child(2){animation-delay:.06s}.card:nth-child(3){animation-delay:.12s}
.card:nth-child(4){animation-delay:.18s}.card:nth-child(5){animation-delay:.24s}
.card:nth-child(6){animation-delay:.3s}
@keyframes rise{from{opacity:0;transform:translateY(14px)}to{opacity:1;transform:none}}
.card h2{font-size:15px;text-transform:uppercase;letter-spacing:1.5px;color:var(--acc);margin-bottom:14px}
.row{display:flex;justify-content:space-between;padding:6px 0;border-bottom:1px dashed #26314a55;font-size:14px}
.row b{color:var(--cyan);font-weight:600;text-align:right}
.btns{display:flex;flex-wrap:wrap;gap:10px}
button{background:linear-gradient(135deg,var(--acc),var(--acc2));color:#1a1206;border:0;
padding:11px 18px;border-radius:11px;font-weight:700;cursor:pointer;font-size:14px;
transition:transform .15s,box-shadow .15s;box-shadow:0 4px 14px #ff784744}
button:hover{transform:translateY(-2px) scale(1.02);box-shadow:0 8px 22px #ff784766}
button:active{transform:scale(.97)}
button.ghost{background:var(--card2);color:var(--txt);border:1px solid var(--line);box-shadow:none}
button.danger{background:linear-gradient(135deg,#ff5470,#c81e3a);color:#fff}
button:disabled{opacity:.45;cursor:wait;transform:none}
input,select{background:#0d1220;color:var(--txt);border:1px solid var(--line);
border-radius:9px;padding:10px 12px;font-size:14px;width:100%}
input:focus,select:focus{outline:2px solid var(--acc);border-color:transparent}
label{font-size:12px;color:var(--mut);display:block;margin:10px 0 5px;text-transform:uppercase;letter-spacing:1px}
pre{background:#080b11;border:1px solid var(--line);border-radius:11px;padding:12px;
font-size:11.5px;line-height:1.5;max-height:260px;overflow:auto;white-space:pre-wrap;word-break:break-all;color:#a9c7a9}
.peer{display:flex;justify-content:space-between;align-items:center;padding:7px 0;border-bottom:1px dashed #26314a55;font-size:14px}
.peer button{padding:5px 12px;font-size:12px}
table{width:100%;border-collapse:collapse;font-size:13px}
td{padding:6px 4px;border-bottom:1px dashed #26314a55;vertical-align:top}
td.k{color:var(--cyan);white-space:nowrap}td.c{color:var(--mut);font-size:11.5px}
td input{padding:6px 8px;font-size:13px}
.toast{position:fixed;bottom:22px;left:50%;transform:translate(-50%,80px);background:#1d2a1d;
border:1px solid var(--ok);color:#d6ffe6;padding:13px 22px;border-radius:12px;font-weight:600;
transition:transform .35s cubic-bezier(.2,1.4,.4,1);z-index:9;box-shadow:0 12px 30px #000a}
.toast.show{transform:translate(-50%,0)}
.slider{display:flex;align-items:center;gap:12px}
input[type=range]{accent-color:var(--acc)}
.big{font-size:30px;font-weight:800;color:var(--acc);min-width:74px;text-align:center}
.warn{color:var(--bad);font-size:13px}
.ok{color:var(--ok)}
</style></head><body>
<header>
 <div class="logo">🕵️</div>
 <div><h1>DECEIVE INC. <span>SERVER</span></h1>
 <div class="sub" id="subtitle">Control panel · live status every 2 seconds</div></div>
 <div class="pill"><span class="dot" id="dot"></span><span id="pilltext">checking…</span></div>
</header>

<div class="grid">
 <section class="card"><h2>▶ Server control</h2>
  <div class="btns">
   <button onclick="act('start')">▶ Start</button>
   <button class="ghost" onclick="act('stop')">■ Stop</button>
   <button class="ghost" onclick="act('restart')">↻ Restart</button>
   <button class="ghost" onclick="act('install')">⬇ Install / update</button>
  </div>
  <label>One-button repair (VPN · extra IPs · UPnP · restart)</label>
  <div class="btns"><button onclick="act('fixall')">🛠 FIX EVERYTHING</button>
  <button class="ghost" onclick="act('upnp')">🌐 UPnP forward ports</button></div>
  <div id="jobout" style="margin-top:14px"></div>
 </section>

 <section class="card"><h2>📡 Live status</h2>
  <div id="live"></div>
 </section>

 <section class="card"><h2>👥 Connected peers</h2>
  <div id="peers"><span class="sub">nobody connected</span></div>
  <label style="margin-top:12px">Blocked IPs</label>
  <div id="blocked"><span class="sub">nobody blocked</span></div>
  <p class="sub" style="margin-top:10px">Kick = remove only, they can rejoin.
  Block = firewall-block until unblocked. Careful: 192.168.x could be your own PS5.</p>
 </section>

 <section class="card"><h2>🔐 Name &amp; password</h2>
  <label>Server name</label><input id="name">
  <label>Password (empty = unlocked, no password)</label>
  <input id="password" placeholder="(none - unlocked)">
  <div class="btns" style="margin-top:14px">
   <button onclick="saveNamePw()">Save</button>
   <button class="ghost" onclick="saveNamePw(true)">Save + restart</button>
  </div>
 </section>

 <section class="card"><h2>🎮 Game settings</h2>
  <label>Mode</label>
  <select id="mode"><option>Solo</option><option>Duo</option><option>Trio</option></select>
  <label>Bots</label>
  <select id="bots"><option value="off">Off</option><option value="on">On (fill)</option></select>
  <label>Min players to start</label><input id="minp" type="number" min="1" max="15">
  <label>Max players</label><input id="maxp" type="number" min="1" max="15">
  <label>Region</label>
  <select id="region"><option>eu</option><option>us-east</option><option>us-central</option>
  <option>us-west</option><option>oce</option><option>br</option><option>asia</option><option>me</option></select>
  <div class="btns" style="margin-top:14px">
   <button onclick="saveQuick()">Save settings</button>
   <button class="ghost" onclick="saveQuick(true)">Save + restart</button>
  </div>
 </section>

 <section class="card"><h2>⚙ All config settings</h2>
  <input id="search" placeholder="Search… countdown, heat, map, bot" oninput="renderSettings()">
  <div style="max-height:330px;overflow:auto;margin-top:10px"><table id="settings"></table></div>
  <p class="sub" style="margin-top:8px">Edit a value and press Enter. Restart to apply.</p>
 </section>

 <section class="card"><h2>📜 Server log</h2>
  <pre id="log">…</pre>
 </section>

 <section class="card"><h2>🧹 Danger zone</h2>
  <p class="sub">Full clean-out: server files, config, logs, UPnP mappings
  (including duplicates), firewall rules. Keeps the .sh script and this GUI.</p>
  <label>Type yes to confirm</label><input id="uninstallconfirm" placeholder="yes">
  <div class="btns" style="margin-top:14px">
   <button class="danger" onclick="uninstall()">🗑 Uninstall everything</button>
  </div>
 </section>
</div>
<p class="sub" style="text-align:center;color:#e0a030;padding:12px">Disclaimer: unofficial tool - things may not work correctly, do not expect everything to work.</p>
<div class="toast" id="toast"></div>

<script>
let S=null, ENTRIES=[], firstLoad=true;
const $=id=>document.getElementById(id);
function toast(msg){const t=$('toast');t.textContent=msg;t.classList.add('show');
 setTimeout(()=>t.classList.remove('show'),2600)}
async function post(path,data={}){const r=await fetch(path,{method:'POST',
 headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
 return r.json()}
async function act(name){toast('Working: '+name+'…');await post('/api/'+name);refresh()}
async function saveNamePw(restart=false){
 await post('/api/name_password',{name:$('name').value,password:$('password').value});
 toast($('password').value?'Saved with password':'Saved — server unlocked 🔓');
 if(restart)act('restart');refresh()}
async function saveQuick(restart=false){
 await post('/api/quick',{MODE:$('mode').value,BOTS:$('bots').value,
  MIN_PLAYERS:$('minp').value,MAX_PLAYERS:$('maxp').value,REGION:$('region').value});
 toast('Settings saved');if(restart)act('restart');refresh()}
async function kick(ip,name){if(confirm('Kick '+(name||ip)+'? They can rejoin.')){
 await post('/api/kick',{ip,name});toast('Kicked '+ip);refresh()}}
async function blockIp(ip){if(confirm('Block '+ip+'? Cannot rejoin until unblocked.')){
 await post('/api/block',{ip});toast('Blocked '+ip);refresh()}}
async function unblockIp(ip){await post('/api/unblock',{ip});toast('Unblocked '+ip);refresh()}
async function uninstall(){const r=await post('/api/uninstall',
 {confirm:$('uninstallconfirm').value});
 toast(r.ok?'Clean-out running…':'Type yes first');refresh()}
async function setCfg(key,value){await post('/api/set_config',{key,value});
 toast(key+' = '+value+' (restart to apply)')}
function renderSettings(){const q=$('search').value.toLowerCase();
 $('settings').innerHTML=ENTRIES
 .filter(e=>!q||e.key.toLowerCase().includes(q)||e.comment.toLowerCase().includes(q))
 .map(e=>`<tr><td class="k">${e.key}<div class="c">${e.comment}</div></td>
  <td><input value="${e.value.replace(/"/g,'&quot;')}"
   onchange="setCfg('${e.key}',this.value)"></td></tr>`).join('')}
async function refresh(){
 try{
  S=await(await fetch('/api/status')).json();
  const st=S.settings;
  $('dot').className='dot'+(S.running?' on':'');
  $('pilltext').textContent=S.running?`LIVE · PID ${S.pid}`:
    (S.installed?'installed · stopped':'not installed');
  $('subtitle').textContent=`${st.SERVER_NAME} · ${st.MODE} · bots ${st.BOTS} · `+
   (st.SERVER_PASSWORD?'🔐 password set':'🔓 unlocked')+` · region ${st.REGION}`;
  const L=S.log, rows=[
   ['Map',L.map||'—'],['Match state',L.state||'—'],
   ['Mode',L.faction||'—'],['Bots',L.botfill||'—'],
   ['Uptime',S.stats.uptime||'—'],
   ['CPU / RAM',(S.stats.cpu||'—')+'% / '+(S.stats.mem||'—')+'%'],
   ['Connections accepted',L.joins],
   ['Ports',`UDP ${st.GAME_PORT} + ${st.QUERY_PORT}`],
   ['Reply IP',S.default_src||'—'],
   ['LAN addresses',S.lan.map(x=>x.ip).join(', ')||'—']];
  $('live').innerHTML=rows.map(r=>`<div class="row"><span>${r[0]}</span><b>${r[1]}</b></div>`).join('')
   +(S.listening.length?'':'<p class="warn" style="margin-top:8px">⚠ not listening on game/query ports</p>');
  $('peers').innerHTML=S.peers.length?S.peers.map(p=>{
    const ip=(p.match(/([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+)/)||[])[1]||'';
    const name=p.includes(' (')?p.split(' (')[0]:'';
    return `<div class="peer"><span>🎮 ${p}</span>
     <button class="danger" onclick="kick('${ip}','${name}')">Kick</button>
     <button class="danger" onclick="blockIp('${ip}')">Block</button></div>`}).join('')
   :'<span class="sub">nobody connected</span>';
  $('blocked').innerHTML=(S.blocked&&S.blocked.length)?S.blocked.map(ip=>
    `<div class="peer"><span>${ip}</span>
     <button onclick="unblockIp('${ip}')">Unblock</button></div>`).join('')
   :'<span class="sub">nobody blocked</span>';
  $('log').textContent=S.log_tail.join('\n')||'(no log yet)';
  $('log').scrollTop=$('log').scrollHeight;
  const jobs=Object.entries(S.jobs);
  $('jobout').innerHTML=jobs.length?jobs.map(([k,v])=>
   `<label>${k} ${v.running?'⏳ running':'✔ done'}</label><pre>${v.output.join('\n')}</pre>`).join(''):'';
  if(firstLoad){
   $('name').value=st.SERVER_NAME;$('password').value=st.SERVER_PASSWORD;
   $('mode').value=st.MODE;$('bots').value=st.BOTS;
   $('minp').value=st.MIN_PLAYERS;$('maxp').value=st.MAX_PLAYERS;
   $('region').value=st.REGION;
   ENTRIES=(await(await fetch('/api/settings')).json()).entries;
   renderSettings();firstLoad=false;
  }
 }catch(e){$('pilltext').textContent='panel offline?'}
}
refresh();setInterval(refresh,2000);

// ---- animated particle field + card tilt ----
(function(){
 const cv=document.getElementById('particles'),ctx=cv.getContext('2d');
 let W,H,pts=[];
 function resize(){W=cv.width=innerWidth;H=cv.height=innerHeight;
  pts=Array.from({length:Math.min(90,W/14)},()=>({
   x:Math.random()*W,y:Math.random()*H,r:Math.random()*1.8+.4,
   vx:(Math.random()-.5)*.35,vy:(Math.random()-.5)*.35,
   c:['#ffb347','#4dd8ff','#ff5470'][Math.floor(Math.random()*3)]}))}
 resize();addEventListener('resize',resize);
 (function draw(){ctx.clearRect(0,0,W,H);
  for(const p of pts){p.x+=p.vx;p.y+=p.vy;
   if(p.x<0||p.x>W)p.vx*=-1;if(p.y<0||p.y>H)p.vy*=-1;
   ctx.beginPath();ctx.arc(p.x,p.y,p.r,0,7);ctx.fillStyle=p.c+'99';ctx.fill()}
  for(let i=0;i<pts.length;i++)for(let j=i+1;j<pts.length;j++){
   const a=pts[i],b=pts[j],dx=a.x-b.x,dy=a.y-b.y,d=dx*dx+dy*dy;
   if(d<11000){ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);
    ctx.strokeStyle=`rgba(255,179,71,${.14*(1-d/11000)})`;ctx.stroke()}}
  requestAnimationFrame(draw)})();
 document.querySelectorAll('.card').forEach(card=>{
  card.addEventListener('mousemove',e=>{
   const r=card.getBoundingClientRect(),
   x=(e.clientX-r.left)/r.width-.5,y=(e.clientY-r.top)/r.height-.5;
   card.style.transform=`perspective(900px) rotateY(${x*5}deg) rotateX(${-y*5}deg) translateY(-3px)`});
  card.addEventListener('mouseleave',()=>card.style.transform='')});
})();

</script></body></html>
"""

def main():
    global HOST, PORT, PASSWORD
    ap = argparse.ArgumentParser(description="Deceive Inc. Server GUI / web panel")
    ap.add_argument("--host", default=os.environ.get("DECEIVE_GUI_HOST", "127.0.0.1"),
                    help="127.0.0.1 = this PC only (default). "
                         "0.0.0.0 = reachable from other devices (needs --password)")
    ap.add_argument("--port", type=int,
                    default=int(os.environ.get("DECEIVE_GUI_PORT", "8765")))
    ap.add_argument("--password", default=PASSWORD,
                    help="Panel login password (or set DECEIVE_GUI_PASSWORD). "
                         "Required for remote access.")
    ap.add_argument("--allow-insecure", action="store_true",
                    help="Allow remote access with NO password (not recommended)")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    HOST, PORT, PASSWORD = args.host, args.port, args.password

    if not SCRIPT.exists():
        print(f"ERROR: deceive-server.sh not found next to this GUI ({HERE})")
        print("Keep the GUI files and deceive-server.sh together.")
        sys.exit(1)
    if HOST not in ("127.0.0.1", "localhost", "::1") and not PASSWORD \
            and not args.allow_insecure:
        print("REFUSING to expose the panel remotely with no password.")
        print("Use:  python3 deceive-gui.py --host 0.0.0.0 --password YOURPASSWORD")
        print("or set DECEIVE_GUI_PASSWORD. (--allow-insecure overrides.)")
        sys.exit(1)

    server = ThreadingHTTPServer((HOST, PORT), Handler)
    local_url = f"http://127.0.0.1:{PORT}/"
    print(f"Deceive Inc. Server panel: {local_url}")
    if HOST not in ("127.0.0.1", "localhost", "::1"):
        print(f"Remote access ON: http://<this-server-ip>:{PORT}/ "
              f"(login password {'set' if PASSWORD else 'NOT SET'})")
        print("Tip: put it behind HTTPS (Caddy/nginx) or a VPN/Tailscale "
              "for use over the internet.")
    print("Leave this running while using the panel. Ctrl+C to close.")
    if not args.no_browser and HOST in ("127.0.0.1", "localhost", "::1", "0.0.0.0"):
        threading.Timer(0.6, lambda: webbrowser.open(local_url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nPanel closed. (The game server keeps running if it was started.)")

if __name__ == "__main__":
    main()
