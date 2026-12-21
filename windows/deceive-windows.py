#!/usr/bin/env python3
"""Deceive Inc. Server - Windows GUI (single-file, Tkinter).
Installs the dedicated server via SteamCMD, configures it, starts/stops
it, shows live log/status. Build to .exe with build-windows.bat.
"""
import os, re, subprocess, sys, threading, time, urllib.request, zipfile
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
BG, CARD, TXT, MUT, ACC = "#0b0e14", "#141a26", "#e8ecf4", "#8b96b0", "#ffb347"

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

    def build(self):
        tk.Label(self, text="DECEIVE INC. SERVER", bg=BG, fg=ACC,
                 font=("Segoe UI", 20, "bold")).pack(pady=12)
        self.status = tk.Label(self, text="", bg=BG, fg=TXT,
                               font=("Segoe UI", 12))
        self.status.pack()
        row = tk.Frame(self, bg=BG); row.pack(pady=10)
        for label, fn in [("Install / Update", self.install),
                          ("Start", self.start), ("Stop", self.stop),
                          ("Restart", self.restart),
                          ("Open Firewall Ports", self.firewall),
                          ("UPnP Forward", self.upnp)]:
            tk.Button(row, text=label, command=fn, bg=CARD, fg=TXT,
                      font=("Segoe UI", 11, "bold"), padx=12, pady=8
                      ).pack(side="left", padx=4)
        form = tk.Frame(self, bg=BG); form.pack(pady=6)
        cfg = read_config()
        self.fields = {}
        for i, (label, key, default) in enumerate([
                ("Server name", "ServerName", "Deceive Inc. Server"),
                ("Password (empty = unlocked)", "Password", ""),
                ("Mode (Solo/Duo/Trio)", "GameMode", "Solo"),
                ("Bots (true/false)", "bFillWithBots", "false"),
                ("Min players to start", "MinimumDeployedPlayersToStart", "2"),
                ("Lobby countdown (s)", "LobbyCountdownTime", "10")]):
            tk.Label(form, text=label, bg=BG, fg=MUT,
                     font=("Segoe UI", 11)).grid(row=i, column=0, sticky="e", padx=6, pady=3)
            e = tk.Entry(form, width=34, font=("Segoe UI", 11))
            e.insert(0, cfg.get(key, default)); e.grid(row=i, column=1, pady=3)
            self.fields[key] = e
        tk.Button(self, text="Save Settings", command=self.save, bg=ACC,
                  fg="#000000", font=("Segoe UI", 11, "bold"),
                  padx=16, pady=8).pack(pady=8)
        self.log = tk.Text(self, bg="#0e1420", fg="#b8c4dc",
                           font=("Consolas", 9), height=14)
        self.log.pack(fill="both", expand=True, padx=12, pady=8)

    def say(self, msg):
        self.log.insert("end", msg + "\n"); self.log.see("end")

    def run_bg(self, fn):
        threading.Thread(target=fn, daemon=True).start()

    def install(self):
        def job():
            DATA.mkdir(parents=True, exist_ok=True)
            if not STEAMCMD.exists():
                self.say("Downloading SteamCMD...")
                z = DATA / "steamcmd.zip"
                urllib.request.urlretrieve(
                    "https://steamcdn-a.akamaihd.net/client/installer/steamcmd.zip", z)
                (DATA / "steamcmd").mkdir(exist_ok=True)
                zipfile.ZipFile(z).extractall(DATA / "steamcmd")
            self.say("Installing/updating server (app 5007710, ~1 GB)...")
            SERVER_DIR.mkdir(parents=True, exist_ok=True)
            p = subprocess.Popen([str(STEAMCMD), "+force_install_dir",
                                  str(SERVER_DIR), "+login", "anonymous",
                                  "+app_update", "5007710", "validate", "+quit"],
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                 text=True, creationflags=0x08000000)
            for line in p.stdout: self.say(line.rstrip())
            p.wait()
            # Seed config from packaged file if present
            if not CONFIG.exists():
                for cand in SERVER_DIR.rglob("TripwireServer.ini"):
                    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
                    CONFIG.write_bytes(cand.read_bytes()); break
            self.save()
            self.say("Install done. Press Start.")
            self.refresh()
        self.run_bg(job)

    def save(self):
        updates = {k: e.get().strip() for k, e in self.fields.items()}
        updates.update({"ServerRegion": "eu", "GamePort": "7777",
                        "QueryPort": "7778", "bEnableUPnP": "true",
                        "bCrossplay": "true"})
        write_config(updates)
        self.say("Settings saved (restart server to apply).")

    def start(self):
        if self.proc and self.proc.poll() is None:
            self.say("Already running."); return
        binary = find_binary()
        if not binary:
            messagebox.showerror("Not installed", "Press Install / Update first.")
            return
        self.save()
        DATA.mkdir(parents=True, exist_ok=True)
        logf = open(LOG, "ab")
        self.proc = subprocess.Popen(
            [str(binary), f'-TripwireServerConfig="{CONFIG}"'],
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
        # Needs admin; netsh will fail with a clear message otherwise.
        for port in ("7777", "7778"):
            r = subprocess.run(["netsh", "advfirewall", "firewall", "add", "rule",
                                f"name=Deceive Inc Server {port}", "dir=in",
                                "action=allow", "protocol=UDP",
                                f"localport={port}"],
                               capture_output=True, text=True)
            self.say(f"Firewall UDP {port}: "
                     + ("ok" if r.returncode == 0 else
                        "FAILED - run as Administrator"))
    
    def upnp(self):
        import socket
        lan = socket.gethostbyname(socket.gethostname())
        ps = ("$n=New-Object -ComObject HNetCfg.NATUPnP;"
              "$m=$n.StaticPortMappingCollection;"
              f"$m.Add(7777,'UDP',7777,'{lan}', $true, 'Deceive Inc Server');"
              f"$m.Add(7778,'UDP',7778,'{lan}', $true, 'Deceive Inc Server')")
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                           capture_output=True, text=True)
        self.say("UPnP: " + ("forwarded 7777/7778 to " + lan
                             if r.returncode == 0 else
                             "failed (router UPnP off?) - forward UDP 7777+7778 manually"))

    def refresh(self):
        running = self.proc and self.proc.poll() is None
        installed = find_binary() is not None
        self.status.config(text=("RUNNING" if running else
                                 "Installed, stopped" if installed else
                                 "Not installed - press Install / Update"))

    def tick(self):
        self.refresh()
        if LOG.exists():
            tail = LOG.read_bytes()[-4000:].decode(errors="ignore")
            cur = self.log.get("1.0", "end")
            if tail and tail[-200:] not in cur:
                self.say(tail.splitlines()[-1] if tail.splitlines() else "")
        self.after(2000, self.tick)

if __name__ == "__main__":
    App().mainloop()
