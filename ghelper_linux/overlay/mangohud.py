"""FPS for the overlay, from MangoHud. Windows G-Helper reads frame times from ETW; on Linux only something inside
the game sees its frames, so MangoHud runs in the game with its own HUD made invisible and logs to a folder of ours
(autostart_log, one line per log_interval, flushed line by line). The overlay reads the newest line.

Not no_display: MangoHud 0.8 only starts autostart_log from code that no_display skips, so nothing is ever logged.
Its HUD stays on, reduced to the FPS line, with text and background fully transparent.

Games get MANGOHUD_CONFIGFILE pointing at our config (written by ensure_dir()), so its settings can change without
anyone pasting a new launch option, and MangoHud then reads no other config file (the user's MangoHud.conf is left
alone). The config sits in the log folder, which is also the one folder the Sober Flatpak is given.

Games opt in: Steam games through a launch option (launch_option()), Sober (Roblox, a Flatpak) through the
MangoHud Vulkan layer extension plus a Flatpak override (setup_sober())."""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import time
from pathlib import Path

log = logging.getLogger("ghelper")

INTERVAL_MS = 50                     # MangoHud log_interval: each line is one frame's time, sampled this often
FRESH_S = 2.0                        # a log not written for this long belongs to a game that has ended
KEEP_S = 300                         # cleanup(): drop logs not written for 5 minutes
SOBER = "org.vinegarhq.Sober"
EXT = "org.freedesktop.Platform.VulkanLayer.MangoHud"
FLATPAK_TIMEOUT_S = 15


def log_dir() -> Path:
    state = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(state) / "ghelper-linux" / "mangohud"


def config_path() -> Path:
    return log_dir() / "ghelper.conf"


def config_text() -> str:
    return "\n".join(("# Written by G-Helper Linux: MangoHud logs FPS for its overlay, with its own display invisible.",
                      "fps_only", "alpha=0", "background_alpha=0", "autostart_log=1", f"log_interval={INTERVAL_MS}",
                      f"output_folder={log_dir()}", ""))


def launch_option() -> str:
    return f'MANGOHUD_CONFIGFILE="{config_path()}" mangohud %command%'


def installed() -> bool:
    return shutil.which("mangohud") is not None


def ensure_dir() -> Path:
    """The log folder (MangoHud doesn't create it) and our config in it."""
    d = log_dir()
    try:
        d.mkdir(parents=True, exist_ok=True)
        cfg = config_path()
        text = config_text()
        if not cfg.exists() or cfg.read_text() != text:
            cfg.write_text(text)
    except OSError as e:
        log.info("MangoHud log folder %s: %s", d, e)
    return d


def refresh():
    """App start: once FPS has been set up (the folder exists), keep our config there current, overlay on or off.
    A game started with the launch option and no config would show MangoHud's normal display instead."""
    if log_dir().is_dir():
        ensure_dir()
        cleanup()


def _logs(d: Path) -> list[Path]:
    try:
        return [p for p in d.iterdir() if p.suffix == ".csv" and not p.name.endswith("_summary.csv")]
    except OSError:
        return []


SAMPLES = 30                         # 1.5 seconds of log lines at INTERVAL_MS


def last_fps(path: Path) -> float | None:
    """FPS from the newest lines of a MangoHud log. Each line holds one frame's time (columns fps, frametime ms),
    so a single line jumps around (a 0.3 ms frame reads as 3000 FPS). The mean frame time of the last SAMPLES
    lines is the average FPS, as MangoHud's own counter shows it (frames over time; a median would read high
    when frame times are uneven). None before the first frame line."""
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 8192))
            tail = f.read().decode("utf-8", "replace")
    except OSError:
        return None
    lines = tail.split("\n")
    if not tail.endswith("\n"):
        lines = lines[:-1]                       # a line MangoHud is still writing
    times = []
    for line in reversed(lines):
        if len(times) >= SAMPLES:
            break
        if not line.strip():
            continue
        parts = line.split(",")
        try:
            ft = float(parts[1])
        except (IndexError, ValueError):
            break                                # header or system-info lines: no older frame lines
        if ft > 0:
            times.append(ft)
    if not times:
        return None
    return 1000.0 * len(times) / sum(times)


def read_fps(now: float | None = None) -> float | None:
    """FPS of the game logging most recently, or None when no game with MangoHud has written in FRESH_S."""
    now = time.time() if now is None else now
    best, best_m = None, 0.0
    for p in _logs(log_dir()):
        try:
            m = p.stat().st_mtime
        except OSError:
            continue
        if m > best_m:
            best, best_m = p, m
    if best is None or now - best_m > FRESH_S:
        return None
    return last_fps(best)


def cleanup(now: float | None = None):
    """Logs grow while a game runs (about 7 MB an hour at 20 lines a second); drop the ones no game has written to
    lately."""
    now = time.time() if now is None else now
    try:
        files = list(log_dir().iterdir())
    except OSError:
        return
    for p in files:
        try:
            if p.suffix == ".csv" and now - p.stat().st_mtime > KEEP_S:
                p.unlink()
        except OSError:
            continue


# ------------------------------------------------------------------ Sober (Flatpak)
def _flatpak(*args: str) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(["flatpak", *args], capture_output=True, text=True, timeout=FLATPAK_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError):
        return None


def _meta(ref: str) -> str:
    r = _flatpak("info", "-m", ref)
    return r.stdout if r and r.returncode == 0 else ""


def parse_runtime(meta: str) -> str | None:
    """'org.gnome.Platform//51' from an app's metadata ([Application] runtime=org.gnome.Platform/x86_64/51)."""
    for line in meta.splitlines():
        if line.startswith("runtime="):
            parts = line.split("=", 1)[1].strip().split("/")
            if len(parts) == 3:
                return f"{parts[0]}//{parts[2]}"
    return None


def parse_layer_branch(meta: str) -> str | None:
    """The Vulkan layer extension branch a runtime takes (its [Extension org.freedesktop.Platform.VulkanLayer] version)."""
    inside = False
    for line in meta.splitlines():
        s = line.strip()
        if s.startswith("["):
            inside = s == "[Extension org.freedesktop.Platform.VulkanLayer]"
        elif inside and s.startswith("version"):
            return s.split("=", 1)[1].strip()
    return None


def sober_installed() -> bool:
    return shutil.which("flatpak") is not None and bool(_meta(SOBER))


def sober_branch() -> str | None:
    runtime = parse_runtime(_meta(SOBER))
    return parse_layer_branch(_meta(runtime)) if runtime else None


def _override_file() -> Path:
    data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(data) / "flatpak" / "overrides" / SOBER


def sober_ready() -> bool:
    """Our override is in place and the MangoHud layer for Sober's runtime is installed."""
    try:
        text = _override_file().read_text()
    except OSError:
        return False
    env = {}
    for line in text.splitlines():
        k, sep, v = line.partition("=")
        if sep:
            env[k.strip()] = v.strip()
    if env.get("MANGOHUD") != "1" or env.get("MANGOHUD_CONFIGFILE") != str(config_path()) or env.get("MANGOHUD_CONFIG"):
        return False                             # an inline MANGOHUD_CONFIG would win over our config file
    branch = sober_branch()
    return bool(branch and _meta(f"{EXT}//{branch}"))


def setup_sober() -> str:
    """Install the MangoHud layer for Sober's runtime (a download from Flathub) and turn it on for Sober only.
    Returns an error message, or "" when done. Runs flatpak, so call it off the GUI thread."""
    branch = sober_branch()
    if not branch:
        return "Couldn't find which Flatpak runtime Sober uses."
    if not _meta(f"{EXT}//{branch}"):
        try:
            r = subprocess.run(["flatpak", "install", "--user", "-y", "--noninteractive", "flathub", f"{EXT}//{branch}"],
                               capture_output=True, text=True, timeout=600)
        except (OSError, subprocess.SubprocessError) as e:
            return f"Installing MangoHud for Flatpak failed: {e}"
        if r.returncode != 0:
            return f"Installing MangoHud for Flatpak failed: {(r.stderr or r.stdout).strip()[-300:]}"
    d = ensure_dir()
    r = _flatpak("override", "--user", "--env=MANGOHUD=1", f"--env=MANGOHUD_CONFIGFILE={config_path()}",
                 "--unset-env=MANGOHUD_CONFIG", f"--filesystem={d}:create", SOBER)
    if r is None or r.returncode != 0:
        return f"flatpak override failed: {(r.stderr if r else '').strip()}"
    return ""


def remove_sober() -> str:
    """Undo setup_sober()'s override (the MangoHud extension stays installed: other Flatpaks may use it)."""
    r = _flatpak("override", "--user", "--unset-env=MANGOHUD", "--unset-env=MANGOHUD_CONFIGFILE",
                 "--unset-env=MANGOHUD_CONFIG",
                 f"--nofilesystem={log_dir()}", SOBER)
    if r is None or r.returncode != 0:
        return f"flatpak override failed: {(r.stderr if r else '').strip()}"
    return ""


def uninstall():
    """install.sh --uninstall: without the app nothing deletes the logs, so nothing may keep writing them."""
    try:
        ours = str(config_path()) in _override_file().read_text()
    except OSError:
        ours = False
    if ours:
        err = remove_sober()
        if err:
            print(err)
    if log_dir().exists():
        shutil.rmtree(log_dir(), ignore_errors=True)
        print("If a Steam game's launch options have MANGOHUD_CONFIGFILE=...ghelper.conf, remove that.")


if __name__ == "__main__":
    import sys
    if "--remove" in sys.argv[1:]:
        uninstall()
