#!/usr/bin/env python3
"""Deceive Inc. Server - Windows GUI (single-file, Tkinter).
Installs the dedicated server via SteamCMD, configures it, starts/stops
it, shows live log/status. Build to .exe with build-windows.bat.
"""
import math, os, random, re, socket, subprocess, sys, threading, time, urllib.request, zipfile
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox

APP = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) \
    else Path(__file__).resolve().parent
DATA = APP / "deceive-server-data"
STEAMCMD = DATA / "steamcmd" / "steamcmd.exe"
SERVER_DIR = DATA / "server"
CONFIG_DIR = DATA / "config"
CONFIG = CONFIG_DIR / "TripwireServer.ini"
LOG = DATA / "server.log"
BG, CARD, LINE, TXT, MUT = "#0b0e14", "#141a26", "#26314a", "#e8ecf4", "#8b96b0"
ACC, ACC2, OK, BAD, CYAN = "#ffb347", "#ff7847", "#3ddc84", "#ff5470", "#4dd8ff"
UI_SCALE = 1.0
def F(size, bold=False):
    return ("Segoe UI", -round(size * 2.0 * UI_SCALE), "bold" if bold else "normal")

def find_binary():
    for p in SERVER_DIR.rglob("DeceiveIncServer*.exe"):
        return p
    return None

def read_config():
    vals = {}
    if CONFIG.exists():
        for line in CONFIG.read_text(errors="ignore").splitlines():
            m = re.match(r"\s*([^=;#]+?)\s*=\s*(.*)", line)
            if m: vals[m.group(1).strip()] = m.group(2).strip()
    return vals

def write_config(updates):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    text = CONFIG.read_text(errors="ignore") if CONFIG.exists() else ""
    for key, val in updates.items():
        pat = re.compile(rf"(?m)^(\s*{re.escape(key)}\s*=).*$")
        if pat.search(text):
            text = pat.sub(rf"\g<1> {val}", text, count=1)
        else:
            text += f"\n{key} = {val}\n"
    CONFIG.write_text(text)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Deceive Inc. Server - Control Panel")
        self.geometry("980x680"); self.minsize(820, 560)
        self.configure(bg=BG)
        self.proc = None
        self.build(); self.refresh()
        self.after(2000, self.tick)

    def card(self, parent, title):
        f = tk.Frame(parent, bg=CARD, highlightbackground=LINE,
                     highlightthickness=1, padx=14, pady=12)
        tk.Label(f, text=title, bg=CARD, fg=ACC, font=F(11, True)).pack(anchor="w", pady=(0, 10))
        return f

    def btn(self, parent, text, cmd, primary=False):
        bg = ACC if primary else "#1a2233"
        fg = "#1a1206" if primary else TXT
        b = tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg,
                      activebackground=ACC2, activeforeground="#fff",
                      relief="flat", font=F(10, True), padx=14, pady=8, cursor="hand2")
        b.pack(side="left", padx=(0, 8), pady=4)
        b.bind("<Enter>", lambda e: b.config(bg=ACC2 if primary else "#26314a"))
        b.bind("<Leave>", lambda e: b.config(bg=bg))
        return b

    def entry(self, parent, label, value=""):
        tk.Label(parent, text=label, bg=CARD, fg=MUT, font=F(8, True)).pack(anchor="w", pady=(8, 2))
        e = tk.Entry(parent, bg="#0d1220", fg=TXT, insertbackground=TXT, relief="flat", font=F(11))
        e.insert(0, value); e.pack(fill="x", ipady=6)
        return e

    def build(self):
        self.banner = tk.Canvas(self, height=74, bg="#0d1220", highlightthickness=0)
        self.banner.pack(fill="x")
        self.orbs = [{"x": random.uniform(0, 980), "y": random.uniform(6, 68),
                      "r": random.uniform(2, 26), "vx": random.uniform(-.7, .7),
                      "vy": random.uniform(-.25, .25),
                      "c": random.choice(["#ffb347", "#ff7847", "#4dd8ff", "#ff5470"])}
                     for _ in range(34)]
        self.t0 = time.time(); self.animate_banner()
        head = tk.Frame(self, bg=BG); head.pack(fill="x", padx=18, pady=(16, 8))
        tk.Label(head, text=" DECEIVE INC. SERVER", bg=BG, fg=TXT, font=F(20, True)).pack(side="left")
        self.pill = tk.Label(head, text="* checking...", bg=CARD, fg=MUT, font=F(11, True), padx=14, pady=6)
        self.pill.pack(side="right")
        self.subtitle = tk.Label(self, text="", bg=BG, fg=MUT, font=F(10))
        self.subtitle.pack(anchor="w", padx=18)
        main = tk.Frame(self, bg=BG); main.pack(fill="both", expand=True, padx=18, pady=12)
        left = tk.Frame(main, bg=BG); left.pack(side="left", fill="both", expand=True)
        right = tk.Frame(main, bg=BG); right.pack(side="right", fill="both", expand=True, padx=(14, 0))
        c = self.card(left, ">  SERVER CONTROL"); c.pack(fill="x", pady=(0, 12))
        row = tk.Frame(c, bg=CARD); row.pack(anchor="w")
        self.btn(row, "> Start", self.start, primary=True)
        self.btn(row, "# Stop", self.stop)
        self.btn(row, "@ Restart", self.restart)
        self.btn(row, "v Install / update", self.install)
        row2 = tk.Frame(c, bg=CARD); row2.pack(anchor="w")
        self.btn(row2, "! FIX EVERYTHING", self.fixall, primary=True)
        self.btn(row2, " UPnP forward", self.upnp)
        self.btn(row2, " Firewall ports", self.firewall)
        self.btn(row2, "Uninstall everything", self.uninstall)
        self.job = tk.Text(c, height=7, bg="#080b11", fg="#a9c7a9", relief="flat", font=("Consolas", 9), wrap="word")
        self.job.pack(fill="x", pady=(10, 0))
        c = self.card(left, "  LIVE STATUS"); c.pack(fill="x", pady=(0, 12))
        self.live = tk.Label(c, text="...", bg=CARD, fg=TXT, justify="left", font=F(11), anchor="w")
        self.live.pack(fill="x")
        c = self.card(left, "  CONNECTION"); c.pack(fill="both", expand=True)
        self.conn = tk.Label(c, text="", bg=CARD, fg=TXT, justify="left", font=F(11), anchor="w")
        self.conn.pack(fill="x")
        cfg = read_config()
        c = self.card(right, "  NAME & PASSWORD"); c.pack(fill="x", pady=(0, 12))
        self.name_e = self.entry(c, "SERVER NAME", cfg.get("ServerName", "Deceive Inc. Server"))
        self.pw_e = self.entry(c, "PASSWORD (EMPTY = UNLOCKED)", cfg.get("Password", ""))
        row = tk.Frame(c, bg=CARD); row.pack(anchor="w", pady=(10, 0))
        self.btn(row, "Save", self.save, primary=True)
        self.btn(row, "Save + restart", lambda: self.save(True))
        c = self.card(right, "  GAME SETTINGS"); c.pack(fill="x", pady=(0, 12))
        tk.Label(c, text="MODE", bg=CARD, fg=MUT, font=F(8, True)).pack(anchor="w")
        self.mode = ttk.Combobox(c, values=["Solo", "Duo", "Trio"], state="readonly")
        self.mode.set(cfg.get("GameMode", "Solo")); self.mode.pack(fill="x", pady=(2, 6))
        tk.Label(c, text="BOTS", bg=CARD, fg=MUT, font=F(8, True)).pack(anchor="w")
        self.bots = ttk.Combobox(c, values=["off", "on"], state="readonly")
        self.bots.set("on" if cfg.get("bFillWithBots") == "true" else "off"); self.bots.pack(fill="x", pady=(2, 6))
        self.minp = self.entry(c, "MIN PLAYERS TO START", cfg.get("MinimumDeployedPlayersToStart", "2"))
        self.maxp = self.entry(c, "MAX PLAYERS", cfg.get("MaxPlayers", "12"))
        tk.Label(c, text="LOBBY COUNTDOWN (SECONDS)", bg=CARD, fg=MUT, font=F(8, True)).pack(anchor="w", pady=(10, 2))
        self.cd = tk.Scale(c, from_=0, to=90, orient="horizontal", bg=CARD, fg=TXT,
                           troughcolor="#0d1220", highlightthickness=0, activebackground=ACC)
        try: self.cd.set(int(float(cfg.get("LobbyCountdownTime", "10"))))
        except Exception: self.cd.set(10)
        self.cd.pack(fill="x")
        row = tk.Frame(c, bg=CARD); row.pack(anchor="w", pady=(10, 0))
        self.btn(row, "Save settings", self.save, primary=True)
        self.btn(row, "Save + restart", lambda: self.save(True))
        c = self.card(right, "  SERVER LOG"); c.pack(fill="both", expand=True)
        self.log = tk.Text(c, bg="#080b11", fg="#a9c7a9", relief="flat", font=("Consolas", 9), wrap="word")
        self.log.pack(fill="both", expand=True)

    def animate_banner(self):
        try:
            c = self.banner; w = max(c.winfo_width(), 400); c.delete("all")
            t = time.time() - self.t0
            for i, col in enumerate(["#1b2a4a", "#2a1e3f", "#12303a"]):
                pts = []
                for x in range(0, w + 40, 40):
                    pts += [x, 38 + 20 * math.sin(x / 150 + t * (0.7 + i * 0.35) + i * 2)]
                c.create_line(*pts, fill=col, width=26, smooth=True, capstyle="round")
            for o in self.orbs:
                o["x"] += o["vx"]; o["y"] += o["vy"]
                if o["x"] < -30: o["x"] = w + 30
                if o["x"] > w + 30: o["x"] = -30
                if o["y"] < 2 or o["y"] > 72: o["vy"] *= -1
                r = o["r"] * (0.75 + 0.25 * math.sin(t * 2 + o["x"] / 60))
                c.create_oval(o["x"]-r, o["y"]-r, o["x"]+r, o["y"]+r, fill=o["c"], outline="", stipple="gray50")
            c.create_text(18, 37, anchor="w", fill="#ffffff", font=F(17, True), text="  DECEIVE INC. SERVER")
            c.create_text(w - 18, 37, anchor="e", fill="#ffb347", font=F(10, True), text="CONTROL PANEL")
            self.after(33, self.animate_banner)
        except tk.TclError:
            pass

    def say(self, msg):
        for w in (self.job, self.log):
            w.insert("end", str(msg) + "\n"); w.see("end")

    def run_bg(self, fn):
        threading.Thread(target=fn, daemon=True).start()

    def install(self):
        def job():
            DATA.mkdir(parents=True, exist_ok=True)
            if not STEAMCMD.exists():
                self.say("Downloading SteamCMD...")
                z = DATA / "steamcmd.zip"
                urllib.request.urlretrieve("https://steamcdn-a.akamaihd.net/client/installer/steamcmd.zip", z)
                (DATA / "steamcmd").mkdir(exist_ok=True)
                zipfile.ZipFile(z).extractall(DATA / "steamcmd")
            self.say("Installing/updating server (app 5007710, ~1 GB)...")
            SERVER_DIR.mkdir(parents=True, exist_ok=True)
            kw = {"creationflags": 0x08000000} if os.name == "nt" else {}
            p = subprocess.Popen([str(STEAMCMD), "+force_install_dir", str(SERVER_DIR),
                                  "+login", "anonymous", "+app_update", "5007710",
                                  "validate", "+quit"], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True, **kw)
            for line in p.stdout: self.say(line.rstrip())
            p.wait()
            if not CONFIG.exists():
                for cand in SERVER_DIR.rglob("TripwireServer.ini"):
                    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
                    CONFIG.write_bytes(cand.read_bytes()); break
            self.save(); self.say("Install done. Press Start."); self.refresh()
        self.run_bg(job)

    def save(self, restart=False):
        write_config({
            "ServerName": self.name_e.get().strip() or "Deceive Inc. Server",
            "Password": self.pw_e.get().strip(),
            "GameMode": self.mode.get(),
            "bFillWithBots": "true" if self.bots.get() == "on" else "false",
            "MinimumDeployedPlayersToStart": self.minp.get().strip() or "2",
            "MaxPlayers": self.maxp.get().strip() or "12",
            "LobbyCountdownTime": str(self.cd.get()),
            "ServerRegion": "eu", "GamePort": "7777", "QueryPort": "7778",
            "bEnableUPnP": "true", "bCrossplay": "true"})
        self.say("Settings saved" + (" (unlocked)" if not self.pw_e.get().strip() else "") + ".")
        if restart: self.restart()

    def start(self):
        if self.proc and self.proc.poll() is None:
            self.say("Already running."); return
        binary = find_binary()
        if not binary:
            messagebox.showerror("Not installed", "Press Install / update first."); return
        self.save(); DATA.mkdir(parents=True, exist_ok=True)
        logf = open(LOG, "ab")
        self.proc = subprocess.Popen([str(binary), f'-TripwireServerConfig="{CONFIG}"'],
                                     cwd=str(binary.parent), stdout=logf, stderr=subprocess.STDOUT)
        self.say(f"Started (PID {self.proc.pid}). Join via server browser, region EU.")
        self.refresh()

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try: self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired: self.proc.kill()
            self.say("Stopped.")
        self.refresh()

    def restart(self):
        self.stop(); time.sleep(1); self.start()

    def firewall(self):
        for port in ("7777", "7778"):
            r = subprocess.run(["netsh", "advfirewall", "firewall", "add", "rule",
                                f"name=Deceive Inc Server {port}", "dir=in", "action=allow",
                                "protocol=UDP", f"localport={port}"],
                               capture_output=True, text=True)
            self.say(f"Firewall UDP {port}: " + ("ok" if r.returncode == 0 else "FAILED - run as Administrator"))

    def upnp(self):
        lan = socket.gethostbyname(socket.gethostname())
        ps = ("$n=New-Object -ComObject HNetCfg.NATUPnP;$m=$n.StaticPortMappingCollection;"
              f"$m.Add(7777,'UDP',7777,'{lan}',$true,'Deceive Inc Server');"
              f"$m.Add(7778,'UDP',7778,'{lan}',$true,'Deceive Inc Server')")
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True)
        self.say("UPnP: " + (f"forwarded 7777/7778 to {lan}" if r.returncode == 0
                             else "failed (router UPnP off?) - forward UDP 7777+7778 manually"))

    def uninstall(self):
        import shutil
        if messagebox.askyesno("Uninstall everything?",
                "Stop the server and delete ALL server files and config? "
                "The exe itself stays."):
            self.stop()
            shutil.rmtree(DATA, ignore_errors=True)
            self.say("Uninstalled. Server files deleted.")
            self.refresh()

    def fixall(self):
        self.say("FIX EVERYTHING: UPnP + firewall + restart...")
        self.upnp(); self.firewall()
        if self.proc and self.proc.poll() is None: self.restart()
        else: self.start()

    def refresh(self):
        running = bool(self.proc and self.proc.poll() is None)
        installed = find_binary() is not None
        cfg = read_config()
        self.pill.config(text="* RUNNING" if running else "* STOPPED",
                         fg=OK if running else BAD)
        self.subtitle.config(text=f"{cfg.get('ServerName','Deceive Inc. Server')}  -  "
                                  f"{'unlocked' if not cfg.get('Password') else 'password set'}  -  region EU")
        try: lan = socket.gethostbyname(socket.gethostname())
        except Exception: lan = "?"
        self.live.config(text=f"State: {'running, PID ' + str(self.proc.pid) if running else 'stopped'}\n"
                              f"Installed: {'yes' if installed else 'no - press Install / update'}\n"
                              f"Mode: {cfg.get('GameMode','Solo')}   Bots: {cfg.get('bFillWithBots','false')}")
        self.conn.config(text=f"LAN IP: {lan}\nPorts: UDP 7777 (game) + 7778 (browser)\n"
                              "Join: server browser, region EU\n9999 ping? VPN off, UPnP forward, firewall ports.")

    def tick(self):
        self.refresh(); self.after(2000, self.tick)

if __name__ == "__main__":
    App().mainloop()
