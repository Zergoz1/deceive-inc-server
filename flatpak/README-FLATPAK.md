# Flatpak build — and the honest Flathub assessment

## Build it locally (Arch)
```sh
chmod +x build-flatpak.sh
./build-flatpak.sh
flatpak run io.github.deceivecommunity.DeceiveServer
```
First build downloads the Freedesktop runtime (~500 MB).

## Why AppImage is probably better for this app
This panel is not a normal desktop app. It needs to:
- download and run a proprietary game server via SteamCMD
- run host network tools (`ss`, `ip`, `upnpc`/UPnP to your router)
- change firewall rules, remove IP addresses, talk to systemd
- read/write a server folder in your home directory

Flatpak's whole point is sandboxing apps away from exactly that.
The manifest therefore asks for `--filesystem=home`,
`--share=network` and `--talk-name=org.freedesktop.Flatpak`
(host command execution), which effectively escapes the sandbox.

## Flathub reality check
Flathub would very likely reject this as-is:
1. **Sandbox escape permission** — reviewers reject
   `org.freedesktop.Flatpak` talk access for almost everything.
2. **Downloads proprietary software at runtime** (the game server
   from Steam) — needs extra-data style handling and licensing care.
3. **Trademark** — "Deceive Inc." is Sweet Bandits/Tripwire's name;
   you'd need to present it clearly as an unofficial tool and may
   need to rename (e.g. "Community Server Panel for Deceive Inc.").
4. **App ID ownership** — `io.github.deceivecommunity.*` only works if that
   GitHub account is yours; otherwise use your real account/domain.
5. Tkinter availability in the runtime and general polish/QA.

None of that stops you building and sharing a `.flatpak` bundle
yourself (see build-flatpak.sh) — it just won't sail through
Flathub review without a big rework (host portal APIs, no sudo,
no firewall/IP manipulation, renamed, etc.).

**Recommendation:** AppImage for sharing (works everywhere,
self-integrates into the launcher, no sandbox fighting),
Flatpak bundle if you personally prefer Flatpak on your machines.

## Runtime version note
Pinned to Freedesktop 24.08 because 25.08 removed Tkinter from the
runtime (ModuleNotFoundError: tkinter). 24.08 is end-of-life but
works. Long-term fixes: bundle Tcl/Tk + _tkinter in the manifest,
or switch the Flatpak entry point to the web panel.
