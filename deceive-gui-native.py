#!/usr/bin/env python3
"""
Deceive Inc. Server - dedicated native GUI (Tkinter, no browser)
Double-click deceive-gui-native.sh, or: python3 deceive-gui-native.py
Talks to the same local panel backend (auto-started if needed).
"""
import json, math, os, random, subprocess, sys, threading, time, urllib.request
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox

HERE = Path(__file__).resolve().parent
BASE = "http://127.0.0.1:8765"
BG, CARD, LINE, TXT, MUT = "#0b0e14", "#141a26", "#26314a", "#e8ecf4", "#8b96b0"
ACC, ACC2, OK, BAD, CYAN = "#ffb347", "#ff7847", "#3ddc84", "#ff5470", "#4dd8ff"

# Flatpak/XWayland ignores host display scaling, rendering ~2.2x small.
# Scale fonts up only inside Flatpak; host/AppImage stays normal.
IN_FLATPAK = bool(os.environ.get("FLATPAK_ID"))
# Universal UI scale: derived from screen width at startup (see App),
# identical on host, AppImage and Flatpak, any display scaling.
UI_SCALE = 1.0
def F(size, bold=False):
    return ("DejaVu Sans", -round(size * 2.0 * UI_SCALE),
            "bold" if bold else "normal")

def api(path, data=None):
    try:
        if data is None:
            with urllib.request.urlopen(BASE + path, timeout=4) as r:
                return json.loads(r.read())
        req = urllib.request.Request(
            BASE + path, data=json.dumps(data).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())
    except Exception:
        return None

def ensure_backend():
    if api("/api/status") is not None:
        return None
    proc = subprocess.Popen(
        [sys.executable, str(HERE / "deceive-gui.py"), "--no-browser"],
        cwd=str(HERE), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(40):
        if api("/api/status") is not None:
            break
        time.sleep(0.25)
    return proc

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        # Fixed pixel-based UI: identical rendering everywhere,
        # independent of display scaling / DPI / sandbox.
        self.title("Deceive Inc. Server - Control Panel")
        # Window/taskbar icon (matches launcher icon)
        try:
            _icon = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                 "deceive-server.png")
            if os.path.exists(_icon):
                self._icon_img = tk.PhotoImage(file=_icon)
                self.iconphoto(True, self._icon_img)
        except Exception:
            pass
        self.geometry("1020x780")
        self.minsize(820, 560)
        self.configure(bg=BG)
        self.backend = ensure_backend()
        self.status = {}
        self.entries = []
        self.build()
        self.refresh()
        self.after(2000, self.tick)

    # ---------- styling helpers ----------
    def card(self, parent, title):
        f = tk.Frame(parent, bg=CARD, highlightbackground=LINE,
                     highlightthickness=1, padx=14, pady=12)
        tk.Label(f, text=title, bg=CARD, fg=ACC,
                 font=F(11, True)).pack(anchor="w", pady=(0, 10))
        return f

    def btn(self, parent, text, cmd, primary=False, danger=False):
        bg = ACC if primary else ("#c81e3a" if danger else "#1a2233")
        fg = "#1a1206" if primary else TXT
        b = tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg,
                      activebackground=ACC2, activeforeground="#fff",
                      relief="flat", font=F(10, True),
                      padx=14, pady=8, cursor="hand2")
        b.pack(side="left", padx=(0, 8), pady=4)
        base_bg = bg
        b.bind("<Enter>", lambda e: b.config(bg=ACC2 if primary else "#26314a"))
        b.bind("<Leave>", lambda e: b.config(bg=base_bg))
        return b

    def entry(self, parent, label, value=""):
        tk.Label(parent, text=label, bg=CARD, fg=MUT,
                 font=F(8, True)).pack(anchor="w", pady=(8, 2))
        e = tk.Entry(parent, bg="#0d1220", fg=TXT, insertbackground=TXT,
                     relief="flat", font=F(11))
        e.insert(0, value)
        e.pack(fill="x", ipady=6)
        return e

    # ---------- layout ----------
    def build(self):
        self.banner = tk.Canvas(self, height=74, bg="#0d1220",
                                highlightthickness=0)
        self.banner.pack(fill="x")
        self.orbs = [{"x": random.uniform(0, 980), "y": random.uniform(6, 68),
                      "r": random.uniform(2, 26),
                      "vx": random.uniform(-.7, .7), "vy": random.uniform(-.25, .25),
                      "c": random.choice(["#ffb347", "#ff7847", "#4dd8ff", "#ff5470"])}
                     for _ in range(34)]
        self.t0 = time.time()
        self.animate_banner()
        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=18, pady=(16, 8))
        tk.Label(head, text=" DECEIVE INC. SERVER", bg=BG, fg=TXT,
                 font=F(20, True)).pack(side="left")
        self.pill = tk.Label(head, text="* checking...", bg=CARD, fg=MUT,
                             font=F(11, True), padx=14, pady=6)
        self.pill.pack(side="right")
        self.subtitle = tk.Label(self, text="", bg=BG, fg=MUT,
                                 font=F(10))
        self.subtitle.pack(anchor="w", padx=18)
        tk.Label(self, text="Disclaimer: unofficial tool - things may not work correctly, do not expect everything to work.",
                 bg=BG, fg="#e0a030", font=F(8), wraplength=900, justify="left").pack(anchor="w", padx=18, pady=(2, 6))

        # Scrollable main area so save buttons/slider never get cut off
        _wrap = tk.Frame(self, bg=BG); _wrap.pack(fill="both", expand=True)
        _canvas = tk.Canvas(_wrap, bg=BG, highlightthickness=0)
        _scroll = tk.Scrollbar(_wrap, orient="vertical", command=_canvas.yview)
        _canvas.configure(yscrollcommand=_scroll.set)
        _scroll.pack(side="right", fill="y")
        _canvas.pack(side="left", fill="both", expand=True)
        main = tk.Frame(_canvas, bg=BG)
        _win = _canvas.create_window((0, 0), window=main, anchor="nw")
        main.bind("<Configure>", lambda e: _canvas.configure(
            scrollregion=_canvas.bbox("all")))
        _canvas.bind("<Configure>", lambda e: _canvas.itemconfig(
            _win, width=e.width))
        _canvas.bind_all("<MouseWheel>", lambda e: _canvas.yview_scroll(
            int(-e.delta / 120), "units"))
        _canvas.bind_all("<Button-4>", lambda e: _canvas.yview_scroll(-1, "units"))
        _canvas.bind_all("<Button-5>", lambda e: _canvas.yview_scroll(1, "units"))
        main.configure(padx=18, pady=12)
        left = tk.Frame(main, bg=BG); left.pack(side="left", fill="both", expand=True)
        right = tk.Frame(main, bg=BG); right.pack(side="right", fill="both", expand=True, padx=(14, 0))

        c = self.card(left, ">  SERVER CONTROL"); c.pack(fill="x", pady=(0, 12))
        row = tk.Frame(c, bg=CARD); row.pack(anchor="w")
        self.btn(row, "> Start", lambda: self.act("start"), primary=True)
        self.btn(row, "# Stop", lambda: self.act("stop"))
        self.btn(row, "@ Restart", lambda: self.act("restart"))
        self.btn(row, "v Install / update", lambda: self.act("install"))
        row2 = tk.Frame(c, bg=CARD); row2.pack(anchor="w")
        self.btn(row2, "! FIX EVERYTHING", lambda: self.act("fixall"), primary=True)
        self.btn(row2, " UPnP forward", lambda: self.act("upnp"))
        self.job = tk.Text(c, height=7, bg="#080b11", fg="#a9c7a9",
                           relief="flat", font=("Consolas", 11), wrap="word")
        self.job.pack(fill="x", pady=(10, 0))
        _clr = tk.Frame(c, bg=CARD); _clr.pack(anchor="w")
        self.btn(_clr, "Clear console", self.clear_console)
        self.btn(_clr, "Uninstall everything", self.uninstall, danger=True)

        c = self.card(left, "  LIVE STATUS"); c.pack(fill="x", pady=(0, 12))
        self.live = tk.Label(c, text="...", bg=CARD, fg=TXT, justify="left",
                             font=F(11), anchor="w")
        self.live.pack(fill="x")

        c = self.card(left, "  CONNECTED PEERS"); c.pack(fill="both", expand=True)
        self.peers = tk.Frame(c, bg=CARD); self.peers.pack(fill="x")
        tk.Label(c, text="BLOCKED IPS", bg=CARD, fg=MUT, font=F(8, True)).pack(anchor="w", pady=(10, 2))
        self.blocked = tk.Frame(c, bg=CARD); self.blocked.pack(fill="x")

        c = self.card(right, "  NAME & PASSWORD"); c.pack(fill="x", pady=(0, 12))
        self.name_e = self.entry(c, "SERVER NAME")
        self.pw_e = self.entry(c, "PASSWORD (EMPTY = UNLOCKED)")
        row = tk.Frame(c, bg=CARD); row.pack(anchor="w", pady=(10, 0))
        self.btn(row, "Save", self.save_name_pw, primary=True)
        self.btn(row, "Save + restart", lambda: self.save_name_pw(True))

        c = self.card(right, "  GAME SETTINGS"); c.pack(fill="x", pady=(0, 12))
        self.mode = ttk.Combobox(c, values=["Solo", "Duo", "Trio"], state="readonly")
        tk.Label(c, text="MODE", bg=CARD, fg=MUT, font=F(8, True)).pack(anchor="w")
        self.mode.pack(fill="x", pady=(2, 6))
        self.bots = ttk.Combobox(c, values=["off", "on"], state="readonly")
        tk.Label(c, text="BOTS", bg=CARD, fg=MUT, font=F(8, True)).pack(anchor="w")
        self.bots.pack(fill="x", pady=(2, 6))
        self.minp = self.entry(c, "MIN PLAYERS TO START", "2")
        self.maxp = self.entry(c, "MAX PLAYERS", "12")
        row = tk.Frame(c, bg=CARD); row.pack(anchor="w", pady=(10, 0))
        self.btn(row, "Save settings", self.save_quick, primary=True)
        self.btn(row, "Save + restart", lambda: self.save_quick(True))

        c = self.card(right, "  SERVER LOG"); c.pack(fill="both", expand=True)
        self.log = tk.Text(c, bg="#080b11", fg="#a9c7a9", relief="flat",
                           font=("Consolas", 11), wrap="word")
        self.log.pack(fill="both", expand=True)

        self.protocol("WM_DELETE_WINDOW", self.close)


    def uninstall(self):
        if messagebox.askyesno("Uninstall everything?",
                "Stop the server and delete ALL server files, config, "
                "port forwards and firewall rules? The GUI/app itself stays."):
            threading.Thread(target=lambda: api("/api/uninstall",
                             {"confirm": "yes"}), daemon=True).start()
            self.after(600, self.refresh)

    def clear_console(self):
        # Clear backend job history too, else refresh repopulates it
        threading.Thread(target=lambda: api("/api/clear_console", {}),
                         daemon=True).start()
        for w in (getattr(self, "job", None), getattr(self, "log", None)):
            if w is not None:
                w.delete("1.0", "end"); w._last_text = ""

    def animate_banner(self):
        try:
            c = self.banner
            w = max(c.winfo_width(), 400)
            c.delete("all")
            t = time.time() - self.t0
            # layered aurora bands
            for i, col in enumerate(["#1b2a4a", "#2a1e3f", "#12303a"]):
                pts = []
                for x in range(0, w + 40, 40):
                    y = 38 + 20 * math.sin(x / 150 + t * (0.7 + i * 0.35) + i * 2)
                    pts += [x, y]
                c.create_line(*pts, fill=col, width=26, smooth=True,
                              capstyle="round")
            # drifting glowing orbs + links
            for o in self.orbs:
                o["x"] += o["vx"]; o["y"] += o["vy"]
                if o["x"] < -30: o["x"] = w + 30
                if o["x"] > w + 30: o["x"] = -30
                if o["y"] < 2 or o["y"] > 72: o["vy"] *= -1
                r = o["r"] * (0.75 + 0.25 * math.sin(t * 2 + o["x"] / 60))
                c.create_oval(o["x"]-r, o["y"]-r, o["x"]+r, o["y"]+r,
                              fill=o["c"], outline="", stipple="gray50")
            c.create_text(18, 37, anchor="w", fill="#ffffff",
                          font=F(17, True),
                          text="  DECEIVE INC. SERVER")
            c.create_text(w - 18, 37, anchor="e", fill="#ffb347",
                          font=F(10, True),
                          text="CONTROL PANEL")
            self.after(33, self.animate_banner)
        except tk.TclError:
            pass

    # ---------- actions ----------
    def act(self, name):
        threading.Thread(target=lambda: api(f"/api/{name}", {}),
                         daemon=True).start()
        self.after(600, self.refresh)

    def save_name_pw(self, restart=False):
        api("/api/name_password",
            {"name": self.name_e.get(), "password": self.pw_e.get()})
        messagebox.showinfo("Saved", "Unlocked " if not self.pw_e.get()
                            else "Saved with password ")
        if restart:
            self.act("restart")
        self.refresh()

    def save_quick(self, restart=False):
        api("/api/quick", {"MODE": self.mode.get(), "BOTS": self.bots.get(),
                           "MIN_PLAYERS": self.minp.get(),
                           "MAX_PLAYERS": self.maxp.get()})
        messagebox.showinfo("Saved", "Settings saved. Restart to apply.")
        if restart:
            self.act("restart")
        self.refresh()

    def kick(self, ip, label=""):
        name = label.split(" (")[0] if " (" in label else ""
        if messagebox.askyesno("Kick", f"Kick {label or ip}? (they can rejoin)"):
            api("/api/kick", {"ip": ip, "name": name})
            self.refresh()

    def block(self, ip):
        if messagebox.askyesno("Block", f"Block {ip} at the firewall? They cannot rejoin until unblocked."):
            threading.Thread(target=lambda: api("/api/block", {"ip": ip}), daemon=True).start()
            self.after(800, self.refresh)

    def unblock(self, ip):
        threading.Thread(target=lambda: api("/api/unblock", {"ip": ip}), daemon=True).start()
        self.after(800, self.refresh)

    # ---------- refresh ----------
    def tick(self):
        self.refresh()
        self.after(2000, self.tick)

    def _set_text(self, widget, text):
        # Only rewrite when changed; preserve scroll unless at bottom
        if getattr(widget, "_last_text", None) == text:
            return
        at_bottom = widget.yview()[1] >= 0.99
        pos = widget.yview()[0]
        widget.delete("1.0", "end")
        widget.insert("end", text)
        widget._last_text = text
        if at_bottom:
            widget.see("end")
        else:
            widget.yview_moveto(pos)

    def refresh(self):
        s = api("/api/status")
        if not s:
            self.pill.config(text="* panel offline", fg=BAD)
            return
        first = not self.status
        self.status = s
        st, log = s["settings"], s["log"]
        self.pill.config(
            text=f"* LIVE - PID {s['pid']}" if s["running"]
                 else ("* installed - stopped" if s["installed"]
                       else "* not installed"),
            fg=OK if s["running"] else BAD)
        self.subtitle.config(
            text=f"{st['SERVER_NAME']} - {st['MODE']} - bots {st['BOTS']} - "
                 f"{' password set' if st['SERVER_PASSWORD'] else ' unlocked'}"
                 f" - region {st['REGION']}")
        self.live.config(text="\n".join([
            f"Map:  {log.get('map') or '-'}",
            f"Match state:  {log.get('state') or '-'}",
            f"Mode:  {log.get('faction') or '-'}   {log.get('botfill') or ''}",
            f"Uptime:  {s['stats'].get('uptime', '-')}    "
            f"CPU {s['stats'].get('cpu', '-')}%   RAM {s['stats'].get('mem', '-')}%",
            f"Connections accepted:  {log.get('joins', 0)}",
            f"Ports:  UDP {st['GAME_PORT']} + {st['QUERY_PORT']}",
            f"Reply IP:  {s.get('default_src') or '-'}",
            f"LAN:  {', '.join(x['ip'] for x in s['lan']) or '-'}",
        ]))
        for w in self.peers.winfo_children():
            w.destroy()
        if s["peers"]:
            for p in s["peers"]:
                row = tk.Frame(self.peers, bg=CARD); row.pack(fill="x", pady=2)
                tk.Label(row, text=f" {p}", bg=CARD, fg=TXT,
                         font=F(11)).pack(side="left")
                import re as _re
                _m = _re.search(r"([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+)", p)
                ip = _m.group(1) if _m else p.split(":")[0]
                tk.Button(row, text="Block", bg="#7a1f2b", fg="#fff",
                          relief="flat", font=F(9, True),
                          command=lambda ip=ip: self.block(ip)).pack(side="right", padx=(4, 0))
                tk.Button(row, text="Kick", bg="#c81e3a", fg="#fff",
                          relief="flat", font=F(9, True),
                          command=lambda ip=ip, p=p: self.kick(ip, p)).pack(side="right")
        else:
            tk.Label(self.peers, text="nobody connected", bg=CARD, fg=MUT).pack(anchor="w")
        for w in self.blocked.winfo_children():
            w.destroy()
        if s.get("blocked"):
            for ip in s["blocked"]:
                row = tk.Frame(self.blocked, bg=CARD); row.pack(fill="x", pady=2)
                tk.Label(row, text=f" {ip}", bg=CARD, fg=TXT, font=F(11)).pack(side="left")
                tk.Button(row, text="Unblock", bg="#1f7a3a", fg="#fff",
                          relief="flat", font=F(9, True),
                          command=lambda ip=ip: self.unblock(ip)).pack(side="right")
        else:
            tk.Label(self.blocked, text="nobody blocked", bg=CARD, fg=MUT).pack(anchor="w")
        jobs = s.get("jobs", {})
        job_text = "".join(
            f"[{k} {'running' if v['running'] else 'done'}]\n"
            + "\n".join(v["output"][-60:]) + "\n"
            for k, v in jobs.items())
        self._set_text(self.job, job_text)
        self._set_text(self.log, "\n".join(s["log_tail"]))
        if first:
            self.name_e.delete(0, "end"); self.name_e.insert(0, st["SERVER_NAME"])
            self.pw_e.delete(0, "end"); self.pw_e.insert(0, st["SERVER_PASSWORD"])
            self.mode.set(st["MODE"]); self.bots.set(st["BOTS"])
            self.minp.delete(0, "end"); self.minp.insert(0, st["MIN_PLAYERS"])
            self.maxp.delete(0, "end"); self.maxp.insert(0, st["MAX_PLAYERS"])

    def close(self):
        # Kill backend so nothing runs in background after exit.
        # If the game server is up, ask whether to stop it too
        # (Yes = stop everything, No = leave server running).
        stop_server = False
        st = api("/api/status")
        if st and st.get("running"):
            ans = messagebox.askyesnocancel(
                "Server is running",
                "The game server is still running.\n\n"
                "Yes - stop the server and exit (nothing left running)\n"
                "No - exit GUI only, leave the server up\n"
                "Cancel - stay in the GUI")
            if ans is None:
                return
            stop_server = bool(ans)
        try:
            api("/api/shutdown", {"stop_server": stop_server})
        except Exception:
            pass
        self.destroy()

if __name__ == "__main__":
    App().mainloop()
