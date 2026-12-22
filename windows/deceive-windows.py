"""Deceive Inc. Server - Windows and Wine/Proton control panel.

This is a complete Windows rewrite that also runs through Wine or Proton
on Linux. It uses Windows process creation, Windows Firewall (netsh) on
real Windows, native UPnP, SteamCMD for Windows and the Windows
dedicated-server executable. Under Wine/Proton it detects the
compatibility layer and avoids Windows-only host tools that are not
available there.

Build the single-file executable with build-windows.bat.
"""

import ctypes
import json
import math
import os
import queue
import random
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import tkinter as tk
from tkinter import messagebox, ttk


WINDOWS_BUILD = "Windows + Wine/Proton rewrite - config sync fix"
CREATE_NO_WINDOW = 0x08000000
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NEW_CONSOLE = 0x00000010
STEAMCMD_URL = "https://steamcdn-a.akamaihd.net/client/installer/steamcmd.zip"
VC_REDIST_X86_URL = "https://aka.ms/vs/17/release/vc_redist.x86.exe"
GAME_PORT = 7777
QUERY_PORT = 7778

BG, CARD, LINE, TXT, MUT = "#0b0e14", "#141a26", "#26314a", "#e8ecf4", "#8b96b0"
ACC, ACC2, OK, BAD, CYAN = "#ffb347", "#ff7847", "#3ddc84", "#ff5470", "#4dd8ff"


_IS_WINE = None


def is_wine():
    """True when the Windows executable is running through Wine/Proton."""
    global _IS_WINE
    if _IS_WINE is not None:
        return _IS_WINE
    if sys.platform != "win32":
        _IS_WINE = False
        return _IS_WINE
    if any(os.environ.get(name) for name in ("WINEPREFIX", "WINELOADER", "STEAM_COMPAT_DATA_PATH")):
        _IS_WINE = True
        return _IS_WINE
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Wine"):
            _IS_WINE = True
    except Exception:
        _IS_WINE = False
    return _IS_WINE


def platform_label():
    return "Wine/Proton" if is_wine() else "Windows"


def require_windows_or_wine():
    if sys.platform != "win32":
        raise SystemExit(
            "Run DeceiveIncServer.exe on Windows, or through Wine/Proton "
            "on Linux. For a native Linux install, use the Linux version from the repository."
        )


def app_folder():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def font(size, bold=False):
    return ("Segoe UI", -round(size * 2.0), "bold" if bold else "normal")


def valid_ipv4(value):
    parts = str(value).split(".")
    return len(parts) == 4 and all(
        part.isdigit() and 0 <= int(part) <= 255 for part in parts
    )


class ServerManager:
    """All Windows server operations, separated from the Tk interface."""

    DEFAULT_SETTINGS = {
        "server_name": "Deceive Inc. Server",
        "password": "",
        "mode": "Solo",
        "bots": "off",
        "min_players": "2",
        "max_players": "12",
        "region": "eu",
    }

    def __init__(self, root=None):
        self.root = Path(root) if root else app_folder()
        self.data = self.root / "deceive-server-data"
        self.steamcmd_dir = self.data / "steamcmd"
        self.steamcmd = self.steamcmd_dir / "steamcmd.exe"
        self.server_dir = self.data / "server"
        self.config_dir = self.data / "config"
        self.config = self.config_dir / "TripwireServer.ini"
        self.settings_file = self.data / "settings.json"
        self.log_file = self.data / "server.log"
        self.old_log_file = self.data / "server.log.old"
        self.pid_file = self.data / "server.pid"
        self.blocked_file = self.data / "blocked-ips.txt"
        self.install_log = self.data / "install.log"
        self.vc_redist_marker = self.data / "vc-redist-x86-installed.txt"
        self.proc = None
        self.job_proc = None
        self.started_at = None
        self._lock = threading.Lock()

    # ---------- paths, settings and config ----------

    def ensure_dirs(self):
        for folder in (
            self.data,
            self.steamcmd_dir,
            self.server_dir,
            self.config_dir,
        ):
            folder.mkdir(parents=True, exist_ok=True)

    def find_binary(self):
        if not self.server_dir.exists():
            return None
        preferred = (
            "DeceiveIncServer-Win64-Shipping.exe",
            "DeceiveIncServer.exe",
        )
        for name in preferred:
            matches = sorted(self.server_dir.rglob(name))
            if matches:
                return matches[0]
        matches = [
            path
            for path in sorted(self.server_dir.rglob("DeceiveIncServer*.exe"))
            if "steamcmd" not in str(path).lower()
        ]
        return matches[0] if matches else None

    def is_installed(self):
        return self.find_binary() is not None

    def load_settings(self):
        settings = dict(self.DEFAULT_SETTINGS)
        try:
            saved = json.loads(self.settings_file.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                for key in settings:
                    if key in saved:
                        settings[key] = str(saved[key])
        except (OSError, ValueError):
            pass
        if not settings["server_name"].strip():
            settings["server_name"] = self.DEFAULT_SETTINGS["server_name"]
        if settings["mode"] not in ("Solo", "Duo", "Trio"):
            settings["mode"] = "Solo"
        if settings["bots"] not in ("off", "on"):
            settings["bots"] = "off"
        return settings

    def save_settings(self, settings):
        clean = dict(self.DEFAULT_SETTINGS)
        for key in clean:
            if key in settings:
                clean[key] = str(settings[key]).strip()
        if not clean["server_name"]:
            clean["server_name"] = self.DEFAULT_SETTINGS["server_name"]
        self.ensure_dirs()
        self.settings_file.write_text(
            json.dumps(clean, indent=2) + "\n", encoding="utf-8"
        )
        return clean

    def packaged_config(self):
        direct = self.server_dir / "DeceiveInc" / "TripwireServer.ini"
        if direct.exists():
            return direct
        if self.server_dir.exists():
            matches = sorted(self.server_dir.rglob("TripwireServer.ini"))
            for match in matches:
                if match.resolve() != self.config.resolve():
                    return match
        return None

    def seed_config(self):
        """Restore the full packaged config if the live one is stripped."""
        self.ensure_dirs()
        packaged = self.packaged_config()
        if packaged and (
            not self.config.exists() or self.config.stat().st_size < 1000
        ):
            shutil.copyfile(packaged, self.config)
            return True
        return False

    def read_config(self):
        values = {}
        try:
            lines = self.config.read_text(
                encoding="utf-8", errors="replace"
            ).splitlines()
        except OSError:
            return values
        for line in lines:
            match = re.match(r"\s*([^=;#]+?)\s*=\s*(.*)", line)
            if match:
                values[match.group(1).strip()] = match.group(2).strip()
        return values

    def config_targets(self):
        """Every place the Windows server/popup may read its config from.

        The Linux server honours -TripwireServerConfig=<external file>.
        The Windows build opens the official configuration/status popup
        and, from real testing, can ignore that external file and show
        defaults such as "Player Server" / Trio. Sync the same settings
        into the packaged and Saved config locations too.
        """
        targets = [
            self.config,
            self.server_dir / "DeceiveInc" / "TripwireServer.ini",
            self.server_dir
            / "DeceiveInc"
            / "Saved"
            / "Config"
            / "WindowsServer"
            / "TripwireServer.ini",
            self.server_dir
            / "DeceiveInc"
            / "Saved"
            / "Config"
            / "Windows"
            / "TripwireServer.ini",
        ]
        unique = []
        seen = set()
        for target in targets:
            key = str(target).lower()
            if key not in seen:
                seen.add(key)
                unique.append(target)
        return unique

    def _config_template_lines(self):
        packaged = self.packaged_config()
        for candidate in (self.config, packaged):
            if candidate and candidate.exists() and candidate.stat().st_size >= 1000:
                return candidate.read_text(
                    encoding="utf-8", errors="replace"
                ).splitlines()
        return []

    def _write_config_file(self, path, updates, template_lines):
        try:
            if path.exists() and path.stat().st_size >= 1000:
                lines = path.read_text(
                    encoding="utf-8", errors="replace"
                ).splitlines()
            else:
                lines = list(template_lines)
        except OSError:
            lines = list(template_lines)

        for key, value in updates.items():
            pattern = re.compile(rf"^\s*{re.escape(key)}\s*=")
            replaced = False
            new_lines = []
            for line in lines:
                if pattern.match(line):
                    if not replaced:
                        new_lines.append(f"{key}={value}")
                        replaced = True
                    continue
                new_lines.append(line)
            lines = new_lines
            if not replaced:
                lines.append(f"{key}={value}")

        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path == self.config:
            shutil.copyfile(path, self.config_dir / "TripwireServer.ini.bak")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def write_config(self, updates):
        self.seed_config()
        template_lines = self._config_template_lines()
        for target in self.config_targets():
            # Only sync into the server install once it exists; the live
            # external config is always written.
            if target != self.config and not self.server_dir.exists():
                continue
            self._write_config_file(target, updates, template_lines)

    def apply_settings(self, settings=None):
        settings = self.save_settings(settings or self.load_settings())
        self.write_config(
            {
                "ServerName": settings["server_name"],
                "Password": settings["password"],
                "GameMode": settings["mode"],
                "bFillWithBots": "true" if settings["bots"] == "on" else "false",
                "MinimumDeployedPlayersToStart": settings["min_players"] or "2",
                "MaxPlayers": settings["max_players"] or "12",
                "ServerRegion": settings["region"] or "eu",
                "GamePort": str(GAME_PORT),
                "QueryPort": str(QUERY_PORT),
                "bEnableUPnP": "true",
                "bCrossplay": "true",
            }
        )
        return settings

    # ---------- Windows process handling ----------

    def is_admin(self):
        require_windows_or_wine()
        if is_wine():
            return False
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False

    def _pid_from_file(self):
        try:
            return int(self.pid_file.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            return None

    def process_exists(self, pid):
        require_windows_or_wine()
        if not pid:
            return False
        process_query_limited_information = 0x1000
        still_active = 259
        try:
            handle = ctypes.windll.kernel32.OpenProcess(
                process_query_limited_information, False, int(pid)
            )
        except Exception:
            return False
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            ok = ctypes.windll.kernel32.GetExitCodeProcess(
                handle, ctypes.byref(exit_code)
            )
            return bool(ok and exit_code.value == still_active)
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)

    def running_pid(self):
        if self.proc is not None:
            if self.proc.poll() is None:
                return self.proc.pid
            self.proc = None
            self.started_at = None
        pid = self._pid_from_file()
        if pid and self.process_exists(pid):
            return pid
        return None

    def is_running(self):
        return self.running_pid() is not None

    def _creation_flags(self):
        return CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP

    def _wait_for_steamcmd_children(self, report, timeout=180):
        """Wait for SteamCMD's self-update child process to finish.

        SteamCMD's parent can exit 7 while a relaunched child is still
        extracting/installing its update. Starting another SteamCMD at
        that moment races it and can produce the 32-bit dependency error.
        """
        deadline = time.time() + timeout
        announced = False
        while time.time() < deadline:
            try:
                result = subprocess.run(
                    [
                        "tasklist.exe",
                        "/FI",
                        "IMAGENAME eq steamcmd.exe",
                        "/FO",
                        "CSV",
                        "/NH",
                    ],
                    capture_output=True,
                    text=True,
                    errors="replace",
                    creationflags=CREATE_NO_WINDOW,
                    timeout=10,
                )
            except Exception:
                return False
            if "steamcmd.exe" not in (result.stdout or "").lower():
                return True
            if not announced:
                report("Waiting for SteamCMD self-update child process to finish...")
                announced = True
            time.sleep(1)
        report("Timed out waiting for SteamCMD self-update child process.")
        return False

    def _install_vc_redist_x86(self, report):
        if self.vc_redist_marker.exists():
            return True
        report(
            "SteamCMD is missing a 32-bit dependency. Installing Microsoft "
            "Visual C++ Redistributable (x86) into this Windows/Wine prefix..."
        )
        installer = self.data / "vc_redist.x86.exe"
        urllib.request.urlretrieve(VC_REDIST_X86_URL, installer)
        return_code, _output = self._run_steamcmd(
            [str(installer), "/install", "/quiet", "/norestart"],
            report,
            "Microsoft Visual C++ Redistributable x86 install",
        )
        # 1638 = another version already installed; 3010 = success, reboot advised.
        if return_code in (0, 1638, 3010):
            self.vc_redist_marker.write_text(
                f"installed exit code {return_code}\n", encoding="utf-8"
            )
            report("Visual C++ x86 runtime installed; rechecking SteamCMD...")
            return True
        report(f"Visual C++ x86 installer exited with code {return_code}.")
        return False

    def _ensure_steamcmd_ready(self, report):
        """Bootstrap/health-check SteamCMD before every install.

        This also repairs an existing partial SteamCMD folder, not only a
        freshly downloaded one.
        """
        report("Checking SteamCMD is ready...")
        last_code = None
        last_output = ""
        for attempt in range(1, 7):
            last_code, last_output = self._run_steamcmd(
                [str(self.steamcmd), "+quit"],
                report,
                f"SteamCMD health check {attempt}",
            )
            missing_dependency = (
                "missing a 32-bit dependency" in last_output
                or "ClientAPI_InitGlobalInstance" in last_output
            )
            if not missing_dependency and (
                last_code == 0 or "Loading Steam API...OK" in last_output
            ):
                report(f"SteamCMD ready (health-check exit code {last_code}).")
                return True
            report(
                f"SteamCMD health check {attempt} not ready "
                f"(exit code {last_code}"
                + (", missing 32-bit dependency" if missing_dependency else "")
                + ")."
            )
            if missing_dependency and attempt == 2:
                self._install_vc_redist_x86(report)
            if attempt < 6:
                time.sleep(3)
        raise RuntimeError(
            "SteamCMD still cannot load its 32-bit Steam client dependency "
            f"(last exit code {last_code}). Full log: {self.install_log}"
        )

    def _run_steamcmd(self, command, report, label, echo=True):
        """Run SteamCMD, stream useful output and keep a full install log."""
        self.ensure_dirs()
        lines = []
        with open(self.install_log, "a", encoding="utf-8", errors="replace") as log:
            log.write(f"\n=== {label} ===\n")
            log.write(" ".join(str(part) for part in command) + "\n")
            log.flush()
            self.job_proc = subprocess.Popen(
                command,
                cwd=str(self.steamcmd_dir),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=self._creation_flags(),
            )
            try:
                if self.job_proc.stdout:
                    for raw_line in self.job_proc.stdout:
                        line = re.sub(r"\x1b\[[0-9;]*m", "", raw_line).rstrip()
                        lines.append(line)
                        log.write(line + "\n")
                        log.flush()
                        if echo and line.strip():
                            report(line)
                return_code = self.job_proc.wait()
            finally:
                self.job_proc = None
            if "steamcmd" in str(command[0]).lower():
                self._wait_for_steamcmd_children(report)
            log.write(f"=== exit code {return_code} ===\n")
        return return_code, "\n".join(lines)

    def install(self, report):
        require_windows_or_wine()
        with self._lock:
            self.ensure_dirs()
            downloaded_steamcmd = False
            if not self.steamcmd.exists():
                report("Downloading SteamCMD for Windows...")
                archive = self.data / "steamcmd.zip"
                urllib.request.urlretrieve(STEAMCMD_URL, archive)
                self._extract_zip_safely(archive, self.steamcmd_dir)
                archive.unlink(missing_ok=True)
                downloaded_steamcmd = True
            if not self.steamcmd.exists():
                raise RuntimeError("SteamCMD download did not produce steamcmd.exe")

            # A fresh SteamCMD updates/relaunches itself first and commonly
            # exits 7 (sometimes 8) even when it worked. Health-check every
            # install so an existing partial SteamCMD is repaired too.
            self._ensure_steamcmd_ready(report)

            # Fetch the app record in a signed-in session first. On a fresh
            # SteamCMD, skipping this can make the first app_update fail
            # with "Missing configuration" before downloading anything.
            report("Fetching dedicated-server information from Steam...")
            preflight_code, _preflight_output = self._run_steamcmd(
                [
                    str(self.steamcmd),
                    "+login",
                    "anonymous",
                    "+app_info_update",
                    "1",
                    "+app_info_print",
                    "5007710",
                    "+quit",
                ],
                report,
                "SteamCMD app-info preflight",
                echo=False,
            )
            report(f"Steam app-info check exit code {preflight_code}; continuing to install.")

            command = [
                str(self.steamcmd),
                "+force_install_dir",
                str(self.server_dir),
                "+login",
                "anonymous",
                "+app_update",
                "5007710",
                "validate",
                "+quit",
            ]
            last_code = None
            last_output = ""
            for attempt in range(1, 4):
                report(
                    "Installing/updating the Windows dedicated server "
                    f"(app 5007710, attempt {attempt}/3)..."
                )
                last_code, last_output = self._run_steamcmd(
                    command, report, f"SteamCMD install attempt {attempt}"
                )
                binary = self.find_binary()
                success_line = (
                    "Success! App '5007710' fully installed." in last_output
                    or "Success! App '5007710' already up to date." in last_output
                )
                # SteamCMD exit codes are unreliable on a fresh/self-updated
                # install: 7 can accompany a successful install. The success
                # line plus the actual server executable is the real check.
                if binary and (success_line or last_code == 0):
                    self.seed_config()
                    self.apply_settings()
                    report(
                        f"Install complete (SteamCMD exit code {last_code}). Press Start."
                    )
                    return True
                if attempt < 3:
                    report(
                        f"SteamCMD attempt {attempt} did not finish cleanly "
                        f"(exit code {last_code}); retrying automatically..."
                    )
                    time.sleep(2)

            tail = [line for line in last_output.splitlines() if line.strip()][-8:]
            detail = " | ".join(tail) if tail else "SteamCMD produced no output"
            raise RuntimeError(
                f"SteamCMD failed after 3 attempts (last exit code {last_code}). "
                f"{detail}. Full log: {self.install_log}"
            )

    def _extract_zip_safely(self, archive, destination):
        destination = destination.resolve()
        with zipfile.ZipFile(archive) as bundle:
            for member in bundle.infolist():
                target = (destination / member.filename).resolve()
                if destination not in target.parents and target != destination:
                    raise RuntimeError("SteamCMD archive contained an unsafe path")
            bundle.extractall(destination)

    def start(self, report):
        require_windows_or_wine()
        pid = self.running_pid()
        if pid:
            report(f"Server is already running (PID {pid}).")
            return pid
        binary = self.find_binary()
        if not binary:
            raise RuntimeError("Server is not installed. Press Install / update first.")
        self.ensure_dirs()
        self.seed_config()
        settings = self.apply_settings()
        report(
            "Config synced: "
            f"name={settings['server_name']!r}, mode={settings['mode']}, "
            f"region={settings['region']}, bots={settings['bots']}"
        )
        report(f"Config file: {self.config}")
        if self.log_file.exists():
            shutil.copyfile(self.log_file, self.old_log_file)
        log_handle = open(self.log_file, "ab")
        try:
            self.proc = subprocess.Popen(
                [
                    str(binary),
                    "DeceiveInc",
                    f"-TripwireServerConfig={self.config}",
                    "-log",
                ],
                cwd=str(self.server_dir),
                stdin=subprocess.PIPE,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
                creationflags=self._creation_flags(),
            )
        finally:
            log_handle.close()
        self.started_at = time.time()
        self.pid_file.write_text(str(self.proc.pid), encoding="utf-8")
        report(f"Started Windows server (PID {self.proc.pid}).")
        report("Join from the in-game server browser, region EU.")
        return self.proc.pid

    def stop(self, report):
        require_windows_or_wine()
        pid = self.running_pid()
        if not pid:
            report("Server is not running.")
            self.pid_file.unlink(missing_ok=True)
            return False
        report(f"Stopping server (PID {pid})...")
        if self.proc is not None and self.proc.poll() is None:
            try:
                if self.proc.stdin:
                    self.proc.stdin.write(b"quit\n")
                    self.proc.stdin.flush()
            except (BrokenPipeError, OSError):
                pass
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(timeout=5)
        else:
            subprocess.run(
                ["taskkill.exe", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                text=True,
                creationflags=CREATE_NO_WINDOW,
                timeout=15,
            )
        self.proc = None
        self.started_at = None
        self.pid_file.unlink(missing_ok=True)
        report("Server stopped.")
        return True

    def restart(self, report):
        self.stop(report)
        time.sleep(1)
        return self.start(report)

    def cancel_job(self):
        if self.job_proc is not None and self.job_proc.poll() is None:
            self.job_proc.terminate()
            return True
        return False

    # ---------- log, peers and blocked list ----------

    def log_tail(self, count=60):
        try:
            return self.log_file.read_text(
                encoding="utf-8", errors="replace"
            ).splitlines()[-count:]
        except OSError:
            return []

    def log_info(self):
        info = {
            "map": None,
            "state": None,
            "faction": None,
            "botfill": None,
            "joins": 0,
        }
        try:
            text = self.log_file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return info
        maps = re.findall(r"LoadMap\(/Game/Levels/[^)]+", text)
        if maps:
            info["map"] = maps[-1].split("/")[-1]
        states = re.findall(r"Match State Changed from (\w+) to (\w+)", text)
        if states:
            info["state"] = f"{states[-1][0]} -> {states[-1][1]}"
        factions = re.findall(r"FactionSize : \[(\d+)\], nbr Teams : \[(\d+)\]", text)
        if factions:
            info["faction"] = f"{factions[-1][0]} per team, {factions[-1][1]} teams"
        botfill = re.findall(r"botfill mode to \[(TRUE|FALSE)\]", text)
        if botfill:
            info["botfill"] = "bots ON" if botfill[-1] == "TRUE" else "bots OFF"
        info["joins"] = text.count("NotifyAcceptingConnection")
        return info

    def peers_from_log(self):
        peers = {}
        last_endpoint = None
        try:
            lines = self.log_file.read_text(
                encoding="utf-8", errors="replace"
            ).splitlines()
        except OSError:
            return []
        for line in lines:
            accepted = re.search(
                r"NotifyAcceptingConnection accepted from: ([0-9.]+):(\d+)", line
            )
            if accepted:
                last_endpoint = f"{accepted.group(1)}:{accepted.group(2)}"
                peers.setdefault(last_endpoint, last_endpoint)
                continue
            login = re.search(r"Login request:.*?[?&]Name=([^ ?]+)", line)
            if login and last_endpoint:
                peers[last_endpoint] = f"{login.group(1)} ({last_endpoint})"
                continue
            left = re.search(
                r"(?:UChannel::Close|CloseBunch|Disconnect|Disconnected|"
                r"RemoveClientConnection|ConnectionLost|NotifyClientDisconnect|"
                r"Client disconnected).*?([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+):(\d+)",
                line,
                re.IGNORECASE,
            )
            if left:
                peers.pop(f"{left.group(1)}:{left.group(2)}", None)
        return sorted(peers.values())

    def blocked_ips(self):
        try:
            values = self.blocked_file.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        result = []
        for value in values:
            value = value.strip()
            if valid_ipv4(value) and value not in result:
                result.append(value)
        return result

    def _write_blocked(self, values):
        self.ensure_dirs()
        unique = []
        for value in values:
            if valid_ipv4(value) and value not in unique:
                unique.append(value)
        self.blocked_file.write_text(
            "".join(f"{value}\n" for value in unique), encoding="utf-8"
        )

    # ---------- Windows Firewall and UPnP ----------

    def _upnp_discover(self):
        """Find a router UPnP control endpoint using SSDP.

        This works on real Windows and through Wine/Proton, where
        PowerShell COM may not exist.
        """
        locations = []
        search = (
            "M-SEARCH * HTTP/1.1\r\n"
            "HOST: 239.255.255.250:1900\r\n"
            "MAN: \"ssdp:discover\"\r\n"
            "MX: 2\r\n"
            "ST: urn:schemas-upnp-org:device:InternetGatewayDevice:1\r\n\r\n"
        ).encode("ascii")
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.settimeout(3)
            sock.sendto(search, ("239.255.255.250", 1900))
            while True:
                try:
                    data, _address = sock.recvfrom(65535)
                except socket.timeout:
                    break
                for line in data.decode("utf-8", errors="replace").splitlines():
                    if line.lower().startswith("location:"):
                        location = line.split(":", 1)[1].strip()
                        if location and location not in locations:
                            locations.append(location)
        finally:
            sock.close()
        if not locations:
            raise RuntimeError("No UPnP router answered SSDP discovery")
        return locations

    def _upnp_control(self, location):
        with urllib.request.urlopen(location, timeout=5) as response:
            root = ET.fromstring(response.read())
        for service in root.iter():
            if not service.tag.endswith("service"):
                continue
            service_type = ""
            control_url = ""
            for child in service:
                if child.tag.endswith("serviceType"):
                    service_type = (child.text or "").strip()
                elif child.tag.endswith("controlURL"):
                    control_url = (child.text or "").strip()
            if control_url and (
                "WANIPConnection" in service_type
                or "WANPPPConnection" in service_type
            ):
                return service_type, urllib.parse.urljoin(location, control_url)
        raise RuntimeError("Router description had no WAN connection service")

    def _upnp_soap(self, control_url, service_type, action, arguments):
        fields = "".join(
            f"<{name}>{value}</{name}>" for name, value in arguments.items()
        )
        body = (
            '<?xml version="1.0"?>'
            '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">' 
            "<s:Body>"
            f'<u:{action} xmlns:u="{service_type}">{fields}</u:{action}>'
            "</s:Body></s:Envelope>"
        ).encode("utf-8")
        request = urllib.request.Request(
            control_url,
            data=body,
            headers={
                "Content-Type": 'text/xml; charset="utf-8"',
                "SOAPAction": f'"{service_type}#{action}"',
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            if response.status >= 400:
                raise RuntimeError(f"UPnP {action} failed with HTTP {response.status}")

    def _upnp_native(self, remove_only=False):
        lan = self.lan_ip()
        if not lan or not valid_ipv4(lan):
            raise RuntimeError("Could not find the LAN IPv4 address")
        last_error = None
        for location in self._upnp_discover():
            try:
                service_type, control_url = self._upnp_control(location)
                for port in (GAME_PORT, QUERY_PORT):
                    try:
                        self._upnp_soap(
                            control_url,
                            service_type,
                            "DeletePortMapping",
                            {
                                "NewRemoteHost": "",
                                "NewExternalPort": port,
                                "NewProtocol": "UDP",
                            },
                        )
                    except Exception:
                        pass
                    if not remove_only:
                        self._upnp_soap(
                            control_url,
                            service_type,
                            "AddPortMapping",
                            {
                                "NewRemoteHost": "",
                                "NewExternalPort": port,
                                "NewProtocol": "UDP",
                                "NewInternalPort": port,
                                "NewInternalClient": lan,
                                "NewEnabled": 1,
                                "NewPortMappingDescription": "Deceive Inc Server",
                                "NewLeaseDuration": 0,
                            },
                        )
                return True
            except Exception as error:
                last_error = error
        raise RuntimeError(str(last_error or "UPnP failed"))

    def _powershell(self, script):
        require_windows_or_wine()
        return subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                script,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
            timeout=60,
        )

    def _netsh(self, arguments, elevate_on_failure=True):
        require_windows_or_wine()
        command = ["netsh.exe", "advfirewall", "firewall"] + list(arguments)
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=CREATE_NO_WINDOW,
            timeout=60,
        )
        if result.returncode == 0 or not elevate_on_failure or self.is_admin():
            return result
        argument_text = " ".join(
            "'" + str(part).replace("'", "''") + "'"
            for part in ["advfirewall", "firewall"] + list(arguments)
        )
        script = (
            "$p = Start-Process -FilePath 'netsh.exe' "
            f"-ArgumentList {argument_text} -Verb RunAs -Wait -PassThru; "
            "exit $p.ExitCode"
        )
        return self._powershell(script)

    def open_firewall_ports(self, report):
        if is_wine():
            report(
                "Wine/Proton cannot manage the host firewall. Open UDP "
                f"{GAME_PORT} and {QUERY_PORT} on the Linux host/router instead."
            )
            return False
        success = True
        for port in (GAME_PORT, QUERY_PORT):
            name = f"Deceive Inc Server UDP {port}"
            self._netsh(
                ["delete", "rule", f"name={name}"],
                elevate_on_failure=False,
            )
            result = self._netsh(
                [
                    "add",
                    "rule",
                    f"name={name}",
                    "dir=in",
                    "action=allow",
                    "protocol=UDP",
                    f"localport={port}",
                    "profile=any",
                ]
            )
            ok = result.returncode == 0
            success = success and ok
            report(
                f"Windows Firewall UDP {port}: "
                + ("allowed" if ok else "failed; approve the Administrator prompt")
            )
        return success

    def _block_rule_name(self, ip):
        return f"Deceive Inc Block {ip}"

    def block_ip(self, ip, report, record=True):
        if not valid_ipv4(ip):
            raise ValueError("Invalid IP address")
        if is_wine():
            if record:
                self._write_blocked(self.blocked_ips() + [ip])
                report(
                    f"Recorded {ip} as blocked, but Wine/Proton cannot enforce "
                    "it in the host firewall. Block it on the Linux host instead."
                )
            else:
                report("Wine/Proton cannot apply the temporary host-firewall kick drop.")
            return False
        name = self._block_rule_name(ip)
        self._netsh(["delete", "rule", f"name={name}"], elevate_on_failure=False)
        result = self._netsh(
            [
                "add",
                "rule",
                f"name={name}",
                "dir=in",
                "action=block",
                "protocol=UDP",
                f"localport={GAME_PORT}",
                f"remoteip={ip}",
                "profile=any",
            ]
        )
        if result.returncode != 0:
            report(f"Block failed for {ip}; approve the Administrator prompt.")
            return False
        if record:
            self._write_blocked(self.blocked_ips() + [ip])
        report(f"Blocked {ip}. They cannot rejoin until unblocked.")
        return True

    def unblock_ip(self, ip, report):
        if not valid_ipv4(ip):
            raise ValueError("Invalid IP address")
        if is_wine():
            self._write_blocked([value for value in self.blocked_ips() if value != ip])
            report(f"Removed {ip} from the blocked list. Remove any host-firewall rule manually.")
            return True
        result = self._netsh(
            ["delete", "rule", f"name={self._block_rule_name(ip)}"]
        )
        self._write_blocked([value for value in self.blocked_ips() if value != ip])
        if result.returncode == 0:
            report(f"Unblocked {ip}.")
            return True
        report(f"Removed {ip} from the list, but Windows Firewall rule deletion failed.")
        return False

    def kick_ip(self, ip, name, report):
        if not valid_ipv4(ip):
            raise ValueError("Invalid IP address")
        safe_name = re.sub(r"[^A-Za-z0-9_\-]", "", name or "")
        if self.proc is not None and self.proc.poll() is None and self.proc.stdin:
            try:
                self.proc.stdin.write(f"kick {safe_name or ip}\n".encode())
                self.proc.stdin.flush()
            except (BrokenPipeError, OSError):
                pass
        if is_wine():
            report(f"Kick command sent for {safe_name or ip}; host-firewall drop is unavailable under Wine/Proton.")
            return True
        report(f"Kicking {safe_name or ip}; temporary Windows Firewall drop for 15 seconds.")
        if not self.block_ip(ip, report, record=False):
            return False

        def remove_temporary_block():
            time.sleep(15)
            self._netsh(
                ["delete", "rule", f"name={self._block_rule_name(ip)}"],
                elevate_on_failure=False,
            )
            report(f"Temporary kick block removed for {ip}; they can rejoin.")

        threading.Thread(target=remove_temporary_block, daemon=True).start()
        return True

    def lan_ip(self):
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(("8.8.8.8", 80))
            return probe.getsockname()[0]
        except OSError:
            try:
                return socket.gethostbyname(socket.gethostname())
            except OSError:
                return None
        finally:
            probe.close()

    def upnp_forward(self, report):
        lan = self.lan_ip()
        if not lan or not valid_ipv4(lan):
            report("UPnP failed: could not find this PC's LAN IPv4 address.")
            return False
        try:
            self._upnp_native(remove_only=False)
            report(f"UPnP forwarded UDP {GAME_PORT} and {QUERY_PORT} to {lan}.")
            return True
        except Exception as error:
            if is_wine():
                report(f"UPnP failed under Wine/Proton ({error}). Forward UDP {GAME_PORT} and {QUERY_PORT} on the router manually.")
                return False
        script = (
            "$ErrorActionPreference='Stop';"
            "$nat=New-Object -ComObject HNetCfg.NATUPnP;"
            "$maps=$nat.StaticPortMappingCollection;"
            f"foreach($port in @({GAME_PORT},{QUERY_PORT})){{"
            "try{$maps.Remove($port,'UDP')}catch{};"
            f"$maps.Add($port,'UDP',$port,'{lan}',$true,'Deceive Inc Server')"
            "}"
        )
        result = self._powershell(script)
        if result.returncode == 0:
            report(f"UPnP forwarded UDP {GAME_PORT} and {QUERY_PORT} to {lan}.")
            return True
        report("UPnP failed. Enable UPnP on the router or forward UDP 7777 and 7778 manually.")
        return False

    def upnp_remove(self, report):
        try:
            self._upnp_native(remove_only=True)
            report("UPnP mappings removed.")
            return True
        except Exception:
            if is_wine():
                report("UPnP removal was not confirmed under Wine/Proton.")
                return False
        script = (
            "$nat=New-Object -ComObject HNetCfg.NATUPnP;"
            "$maps=$nat.StaticPortMappingCollection;"
            f"foreach($port in @({GAME_PORT},{QUERY_PORT})){{"
            "try{$maps.Remove($port,'UDP')}catch{}}"
        )
        result = self._powershell(script)
        report("UPnP mappings removed." if result.returncode == 0 else "UPnP removal was not confirmed.")
        return result.returncode == 0

    def fix_everything(self, report):
        report("FIX EVERYTHING: settings, UPnP, Windows Firewall, then restart...")
        self.apply_settings()
        self.upnp_forward(report)
        self.open_firewall_ports(report)
        if self.is_running():
            self.restart(report)
        else:
            self.start(report)
        report("FIX EVERYTHING finished.")
        return True

    def uninstall(self, report):
        require_windows_or_wine()
        self.cancel_job()
        self.stop(report)
        for ip in self.blocked_ips():
            self._netsh(
                ["delete", "rule", f"name={self._block_rule_name(ip)}"],
                elevate_on_failure=False,
            )
        for port in (GAME_PORT, QUERY_PORT):
            self._netsh(
                ["delete", "rule", f"name=Deceive Inc Server UDP {port}"],
                elevate_on_failure=False,
            )
        self.upnp_remove(report)
        shutil.rmtree(self.data, ignore_errors=True)
        report("Uninstalled. Server files, config, firewall rules and UPnP mappings were removed.")
        report("The Windows executable itself was kept.")
        return True


class App(tk.Tk):
    def __init__(self, manager=None):
        require_windows_or_wine()
        super().__init__()
        self.manager = manager or ServerManager()
        self.messages = queue.Queue()
        self.busy = False
        self._peer_signature = None
        self._blocked_signature = None
        self._log_signature = None
        self._after_ids = set()
        self.title("Deceive Inc. Server - Windows / Wine Control Panel")
        self.geometry("1080x820")
        self.minsize(860, 600)
        self.configure(bg=BG)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.build()
        self.refresh()
        self._schedule(250, self.pump_messages)
        self._schedule(2000, self.tick)

    def _schedule(self, delay, callback):
        identifier = self.after(delay, callback)
        self._after_ids.add(identifier)
        return identifier

    def destroy(self):
        for identifier in list(getattr(self, "_after_ids", ())):
            try:
                self.after_cancel(identifier)
            except tk.TclError:
                pass
        self._after_ids = set()
        super().destroy()

    # ---------- interface helpers ----------

    def card(self, parent, title):
        frame = tk.Frame(
            parent, bg=CARD, highlightbackground=LINE, highlightthickness=1,
            padx=14, pady=12,
        )
        tk.Label(frame, text=title, bg=CARD, fg=ACC, font=font(11, True)).pack(
            anchor="w", pady=(0, 10)
        )
        return frame

    def button(self, parent, text, command, primary=False, danger=False):
        background = ACC if primary else ("#c81e3a" if danger else "#1a2233")
        foreground = "#1a1206" if primary else TXT
        widget = tk.Button(
            parent, text=text, command=command, bg=background, fg=foreground,
            activebackground=ACC2, activeforeground="#fff", relief="flat",
            font=font(10, True), padx=14, pady=8, cursor="hand2",
        )
        widget.pack(side="left", padx=(0, 8), pady=4)
        widget.bind("<Enter>", lambda _event: widget.config(bg=ACC2 if primary else "#26314a"))
        widget.bind("<Leave>", lambda _event: widget.config(bg=background))
        return widget

    def entry(self, parent, label, value=""):
        tk.Label(parent, text=label, bg=CARD, fg=MUT, font=font(8, True)).pack(
            anchor="w", pady=(8, 2)
        )
        widget = tk.Entry(
            parent, bg="#0d1220", fg=TXT, insertbackground=TXT,
            relief="flat", font=font(11),
        )
        widget.insert(0, value)
        widget.pack(fill="x", ipady=6)
        return widget

    def build(self):
        settings = self.manager.load_settings()
        self.banner = tk.Canvas(self, height=74, bg="#0d1220", highlightthickness=0)
        self.banner.pack(fill="x")
        self.orbs = [
            {
                "x": random.uniform(0, 980),
                "y": random.uniform(6, 68),
                "r": random.uniform(2, 26),
                "vx": random.uniform(-0.7, 0.7),
                "vy": random.uniform(-0.25, 0.25),
                "c": random.choice(["#ffb347", "#ff7847", "#4dd8ff", "#ff5470"]),
            }
            for _ in range(34)
        ]
        self.started = time.time()
        self.animate_banner()

        head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=18, pady=(16, 8))
        tk.Label(head, text=" DECEIVE INC. SERVER", bg=BG, fg=TXT,
                 font=font(20, True)).pack(side="left")
        self.pill = tk.Label(
            head, text="* checking...", bg=CARD, fg=MUT,
            font=font(11, True), padx=14, pady=6,
        )
        self.pill.pack(side="right")
        self.subtitle = tk.Label(self, text="", bg=BG, fg=MUT, font=font(10))
        self.subtitle.pack(anchor="w", padx=18)
        tk.Label(
            self,
            text=(
                "Disclaimer: unofficial tool - things may not work correctly, "
                "do not expect everything to work."
            ),
            bg=BG, fg="#e0a030", font=font(8), wraplength=950, justify="left",
        ).pack(anchor="w", padx=18, pady=(2, 6))

        wrap = tk.Frame(self, bg=BG)
        wrap.pack(fill="both", expand=True)
        canvas = tk.Canvas(wrap, bg=BG, highlightthickness=0)
        scrollbar = tk.Scrollbar(wrap, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        main = tk.Frame(canvas, bg=BG, padx=18, pady=12)
        window = canvas.create_window((0, 0), window=main, anchor="nw")
        main.bind(
            "<Configure>",
            lambda _event: canvas.configure(scrollregion=canvas.bbox("all")),
        )
        canvas.bind(
            "<Configure>",
            lambda event: canvas.itemconfig(window, width=event.width),
        )
        canvas.bind_all(
            "<MouseWheel>",
            lambda event: canvas.yview_scroll(int(-event.delta / 120), "units"),
        )
        left = tk.Frame(main, bg=BG)
        left.pack(side="left", fill="both", expand=True)
        right = tk.Frame(main, bg=BG)
        right.pack(side="right", fill="both", expand=True, padx=(14, 0))

        card = self.card(left, ">  SERVER CONTROL")
        card.pack(fill="x", pady=(0, 12))
        row = tk.Frame(card, bg=CARD)
        row.pack(anchor="w")
        self.button(row, "> Start", lambda: self.run_job(self.manager.start), primary=True)
        self.button(row, "# Stop", lambda: self.run_job(self.manager.stop))
        self.button(row, "@ Restart", lambda: self.run_job(self.manager.restart))
        self.button(row, "v Install / update", lambda: self.run_job(self.manager.install))
        row = tk.Frame(card, bg=CARD)
        row.pack(anchor="w")
        self.button(row, "! FIX EVERYTHING", lambda: self.run_job(self.manager.fix_everything), primary=True)
        self.button(row, "UPnP forward", lambda: self.run_job(self.manager.upnp_forward))
        self.button(row, "Firewall ports", lambda: self.run_job(self.manager.open_firewall_ports))
        self.console = tk.Text(
            card, height=8, bg="#080b11", fg="#a9c7a9", relief="flat",
            font=("Consolas", 11), wrap="word",
        )
        self.console.pack(fill="x", pady=(10, 0))
        row = tk.Frame(card, bg=CARD)
        row.pack(anchor="w")
        self.button(row, "Clear console", self.clear_console)
        self.button(row, "Uninstall everything", self.uninstall, danger=True)

        card = self.card(left, "  LIVE STATUS")
        card.pack(fill="x", pady=(0, 12))
        self.live = tk.Label(
            card, text="...", bg=CARD, fg=TXT, justify="left",
            font=font(11), anchor="w",
        )
        self.live.pack(fill="x")

        card = self.card(left, "  CONNECTED PEERS")
        card.pack(fill="both", expand=True)
        self.peers = tk.Frame(card, bg=CARD)
        self.peers.pack(fill="x")
        tk.Label(card, text="BLOCKED IPS", bg=CARD, fg=MUT,
                 font=font(8, True)).pack(anchor="w", pady=(10, 2))
        self.blocked = tk.Frame(card, bg=CARD)
        self.blocked.pack(fill="x")

        card = self.card(right, "  CONNECTION")
        card.pack(fill="x", pady=(0, 12))
        self.connection = tk.Label(
            card, text="", bg=CARD, fg=TXT, justify="left",
            font=font(11), anchor="w",
        )
        self.connection.pack(fill="x")

        card = self.card(right, "  NAME & PASSWORD")
        card.pack(fill="x", pady=(0, 12))
        self.name_entry = self.entry(card, "SERVER NAME", settings["server_name"])
        self.password_entry = self.entry(
            card, "PASSWORD (EMPTY = UNLOCKED)", settings["password"]
        )
        row = tk.Frame(card, bg=CARD)
        row.pack(anchor="w", pady=(10, 0))
        self.button(row, "Save", lambda: self.save(False), primary=True)
        self.button(row, "Save + restart", lambda: self.save(True))

        card = self.card(right, "  GAME SETTINGS")
        card.pack(fill="x", pady=(0, 12))
        tk.Label(card, text="MODE", bg=CARD, fg=MUT, font=font(8, True)).pack(anchor="w")
        self.mode = ttk.Combobox(card, values=["Solo", "Duo", "Trio"], state="readonly")
        self.mode.set(settings["mode"])
        self.mode.pack(fill="x", pady=(2, 6))
        tk.Label(card, text="BOTS", bg=CARD, fg=MUT, font=font(8, True)).pack(anchor="w")
        self.bots = ttk.Combobox(card, values=["off", "on"], state="readonly")
        self.bots.set(settings["bots"])
        self.bots.pack(fill="x", pady=(2, 6))
        self.min_entry = self.entry(card, "MIN PLAYERS TO START", settings["min_players"])
        self.max_entry = self.entry(card, "MAX PLAYERS", settings["max_players"])
        row = tk.Frame(card, bg=CARD)
        row.pack(anchor="w", pady=(10, 0))
        self.button(row, "Save settings", lambda: self.save(False), primary=True)
        self.button(row, "Save + restart", lambda: self.save(True))

        card = self.card(right, "  SERVER LOG")
        card.pack(fill="both", expand=True)
        self.log = tk.Text(
            card, bg="#080b11", fg="#a9c7a9", relief="flat",
            font=("Consolas", 11), wrap="word",
        )
        self.log.pack(fill="both", expand=True)

    def animate_banner(self):
        try:
            canvas = self.banner
            width = max(canvas.winfo_width(), 400)
            canvas.delete("all")
            elapsed = time.time() - self.started
            for index, colour in enumerate(["#1b2a4a", "#2a1e3f", "#12303a"]):
                points = []
                for x in range(0, width + 40, 40):
                    points += [
                        x,
                        38 + 20 * math.sin(
                            x / 150 + elapsed * (0.7 + index * 0.35) + index * 2
                        ),
                    ]
                canvas.create_line(
                    *points, fill=colour, width=26, smooth=True, capstyle="round"
                )
            for orb in self.orbs:
                orb["x"] += orb["vx"]
                orb["y"] += orb["vy"]
                if orb["x"] < -30:
                    orb["x"] = width + 30
                if orb["x"] > width + 30:
                    orb["x"] = -30
                if orb["y"] < 2 or orb["y"] > 72:
                    orb["vy"] *= -1
                radius = orb["r"] * (0.75 + 0.25 * math.sin(elapsed * 2 + orb["x"] / 60))
                canvas.create_oval(
                    orb["x"] - radius, orb["y"] - radius,
                    orb["x"] + radius, orb["y"] + radius,
                    fill=orb["c"], outline="", stipple="gray50",
                )
            canvas.create_text(
                18, 37, anchor="w", fill="#ffffff", font=font(17, True),
                text="  DECEIVE INC. SERVER",
            )
            canvas.create_text(
                width - 18, 37, anchor="e", fill=ACC, font=font(10, True),
                text="WINDOWS / WINE CONTROL PANEL",
            )
            self._schedule(33, self.animate_banner)
        except tk.TclError:
            pass

    # ---------- actions ----------

    def report(self, message):
        self.messages.put(str(message))

    def pump_messages(self):
        try:
            while True:
                message = self.messages.get_nowait()
                if message == "__REFRESH__":
                    self.refresh()
                    continue
                self.console.insert("end", message + "\n")
                self.console.see("end")
        except queue.Empty:
            pass
        self._schedule(250, self.pump_messages)

    def run_job(self, function, *arguments):
        if self.busy:
            self.report("Another job is already running.")
            return

        self.busy = True
        def worker():
            try:
                function(*arguments, self.report)
            except Exception as error:
                self.report(f"ERROR: {error}")
            finally:
                self.busy = False
                self.messages.put("__REFRESH__")

        threading.Thread(target=worker, daemon=True).start()

    def current_settings(self):
        return {
            "server_name": self.name_entry.get().strip() or "Deceive Inc. Server",
            "password": self.password_entry.get().strip(),
            "mode": self.mode.get(),
            "bots": self.bots.get(),
            "min_players": self.min_entry.get().strip() or "2",
            "max_players": self.max_entry.get().strip() or "12",
            "region": "eu",
        }

    def save(self, restart=False):
        settings = self.manager.apply_settings(self.current_settings())
        self.report(
            "Settings saved"
            + ("; server is unlocked (no password)." if not settings["password"] else ".")
        )
        if restart:
            self.run_job(self.manager.restart)
        self.refresh()

    def clear_console(self):
        self.console.delete("1.0", "end")

    def uninstall(self):
        if messagebox.askyesno(
            "Uninstall everything?",
            "Stop the server and delete all server files, config, Windows "
            "Firewall rules and UPnP mappings? The executable itself stays.",
        ):
            self.run_job(self.manager.uninstall)

    def kick(self, ip, label):
        name = label.split(" (")[0] if " (" in label else ""
        if messagebox.askyesno("Kick", f"Kick {label}? They can rejoin after 15 seconds."):
            self.run_job(self.manager.kick_ip, ip, name)

    def block(self, ip, label):
        if messagebox.askyesno(
            "Block",
            f"Block {label} in Windows Firewall? They cannot rejoin until unblocked.",
        ):
            self.run_job(self.manager.block_ip, ip)

    def unblock(self, ip):
        self.run_job(self.manager.unblock_ip, ip)

    # ---------- refresh and exit ----------

    def _replace_rows(self, frame, values, empty_text, buttons):
        for child in frame.winfo_children():
            child.destroy()
        if not values:
            tk.Label(frame, text=empty_text, bg=CARD, fg=MUT).pack(anchor="w")
            return
        for value in values:
            row = tk.Frame(frame, bg=CARD)
            row.pack(fill="x", pady=2)
            tk.Label(row, text=f" {value}", bg=CARD, fg=TXT,
                     font=font(11)).pack(side="left")
            match = re.search(r"([0-9]+\.[0-9]+\.[0-9]+\.[0-9]+)", value)
            ip = match.group(1) if match else value
            for text, colour, command in buttons:
                tk.Button(
                    row, text=text, bg=colour, fg="#fff", relief="flat",
                    font=font(9, True),
                    command=lambda ip=ip, value=value, command=command: command(ip, value),
                ).pack(side="right", padx=(4, 0))

    def refresh(self):
        try:
            settings = self.manager.load_settings()
            pid = self.manager.running_pid()
            installed = self.manager.is_installed()
            info = self.manager.log_info()
            lan = self.manager.lan_ip() or "not found"
            admin = self.manager.is_admin()
        except Exception as error:
            self.live.config(text=f"Status check failed: {error}")
            return

        self.pill.config(
            text=f"* RUNNING (PID {pid})" if pid else "* STOPPED",
            fg=OK if pid else BAD,
        )
        self.subtitle.config(
            text=(
                f"{settings['server_name']} - {settings['mode']} - "
                f"bots {settings['bots']} - "
                f"{'unlocked' if not settings['password'] else 'password set'} - "
                f"region EU - {WINDOWS_BUILD}"
            )
        )
        self.live.config(
            text=(
                f"State: {'running, PID ' + str(pid) if pid else 'stopped'}\n"
                f"Installed: {'yes' if installed else 'no - press Install / update'}\n"
                f"Map: {info['map'] or '-'}\n"
                f"Match state: {info['state'] or '-'}\n"
                f"Mode: {info['faction'] or settings['mode']}\n"
                f"Bots: {info['botfill'] or settings['bots']}\n"
                f"Connections accepted: {info['joins']}"
            )
        )
        vpn_warning = ""
        if lan.startswith("100."):
            vpn_warning = "\nWarning: this looks like a VPN address; turn VPN off."
        self.connection.config(
            text=(
                f"LAN IP: {lan}\n"
                f"Ports: UDP {GAME_PORT} (game) + {QUERY_PORT} (browser)\n"
                + (
                    "Runtime: Wine/Proton - host firewall is managed outside the app\n"
                    if is_wine()
                    else f"Administrator: {'yes' if admin else 'no - firewall actions may prompt'}\n"
                )
                + "Join: server browser, region EU\n"
                "9999 ping? VPN off, UPnP forward, firewall ports."
                f"{vpn_warning}"
            )
        )

        peers = self.manager.peers_from_log()
        peer_signature = tuple(peers)
        if peer_signature != self._peer_signature:
            self._peer_signature = peer_signature
            self._replace_rows(
                self.peers,
                peers,
                "nobody connected",
                [
                    ("Block", "#7a1f2b", self.block),
                    ("Kick", "#c81e3a", self.kick),
                ],
            )
        blocked = self.manager.blocked_ips()
        blocked_signature = tuple(blocked)
        if blocked_signature != self._blocked_signature:
            self._blocked_signature = blocked_signature
            self._replace_rows(
                self.blocked,
                blocked,
                "nobody blocked",
                [("Unblock", "#1f7a3a", lambda ip, _value: self.unblock(ip))],
            )

        log_lines = self.manager.log_tail(60)
        log_signature = tuple(log_lines)
        if log_signature != self._log_signature:
            self._log_signature = log_signature
            at_bottom = self.log.yview()[1] >= 0.999
            self.log.delete("1.0", "end")
            self.log.insert("end", "\n".join(log_lines))
            if at_bottom:
                self.log.see("end")

    def tick(self):
        self.refresh()
        self._schedule(2000, self.tick)

    def close(self):
        if self.busy:
            answer = messagebox.askyesnocancel(
                "Job running",
                "An install or control job is still running.\n\n"
                "Yes - cancel the job and exit\n"
                "No - exit anyway\n"
                "Cancel - stay in the GUI",
            )
            if answer is None:
                return
            if answer:
                self.manager.cancel_job()
        if self.manager.is_running():
            answer = messagebox.askyesnocancel(
                "Server is running",
                "The game server is still running.\n\n"
                "Yes - stop the server and exit (nothing left running)\n"
                "No - exit GUI only, leave the server up\n"
                "Cancel - stay in the GUI",
            )
            if answer is None:
                return
            if answer:
                self.manager.stop(self.report)
        self.destroy()


def main():
    require_windows_or_wine()
    # Windows DPI awareness keeps the fixed-pixel interface sharp.
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    App().mainloop()


if __name__ == "__main__":
    main()
