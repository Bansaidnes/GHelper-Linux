"""Per-game performance mode (an idea from the other Linux tools): while a game runs on AC, switch to the mode
chosen in Extra (Turbo by default), and back to the previous mode when it exits, unless the mode was changed
in the meantime. Games: Steam/Proton (SteamAppId in the environment), Windows games under Wine/Proton
(an .exe that isn't one of Wine's own programs), and process names the user lists in config ("game_apps").
Checked every 5 seconds, this user's processes only; each process is looked at once."""
from __future__ import annotations

import logging
import os
import time

from .. import sysfs
from . import Service, register

log = logging.getLogger("ghelper")
CHECK_S = 5.0
COMM_LEN = 15                       # /proc/PID/comm is cut to 15 characters
STEAM_WRAPPERS = {"reaper", "steam-launch-wrapper", "pressure-vessel-wrap", "pv-bwrap", "pv-adverb", "srt-bwrap",
                  "steam", "steamwebhelper", "python3", "sh", "bash", "wineserver", "wine64-preloader",
                  "wine-preloader", "proton"}
_WRAPPER_COMMS = {w[:COMM_LEN] for w in STEAM_WRAPPERS}
WINE_PROGRAMS = {"services.exe", "explorer.exe", "winedevice.exe", "plugplay.exe", "svchost.exe", "rpcss.exe",
                 "conhost.exe", "start.exe", "wineboot.exe", "winemenubuilder.exe", "tabtip.exe", "rundll32.exe",
                 "steam.exe", "steamwebhelper.exe", "steamerrorreporter.exe", "crashpad_handler.exe",
                 "unitycrashhandler64.exe", "easyanticheat_eos_setup.exe", "regsvr32.exe", "msiexec.exe",
                 "cmd.exe", "iexplore.exe", "mscorsvw.exe", "ngen.exe", "winecfg.exe", "reg.exe"}


def _read(path: str, binary=False):
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    return data if binary else data.decode("utf-8", "replace").strip()


def game_name(pid: str, extra: set[str] = frozenset()) -> str | None:
    """The game a process belongs to (a display name), or None."""
    proc = sysfs.p("/proc")
    comm = _read(f"{proc}/{pid}/comm")
    if not comm:
        return None
    if comm in extra:
        return comm
    cmd = _read(f"{proc}/{pid}/cmdline", binary=True)
    if cmd:
        exe = cmd.split(b"\0")[0].decode("utf-8", "replace").replace("\\", "/").rsplit("/", 1)[-1]
        if exe.lower().endswith(".exe") and exe.lower() not in WINE_PROGRAMS:
            return exe[:-4]
    env = _read(f"{proc}/{pid}/environ", binary=True) or b""
    for var in env.split(b"\0"):
        if var.startswith(b"SteamAppId="):
            app = var[11:].decode("ascii", "replace")
            if app and app != "0" and comm[:COMM_LEN] not in _WRAPPER_COMMS:
                return comm
    return None


class Scanner:
    """This user's running games; each process is classified once (by pid and name: a launcher that execs the
    game keeps its pid but gets a new name)."""

    def __init__(self):
        self.seen: dict[str, tuple[str, str | None]] = {}

    def scan(self, extra: set[str] = frozenset()) -> list[str]:
        proc = sysfs.p("/proc")
        me, alive, found = os.getuid(), set(), []
        try:
            pids = [p for p in os.listdir(proc) if p.isdigit()]
        except OSError:
            return []
        for pid in pids:
            alive.add(pid)
            comm = _read(f"{proc}/{pid}/comm")
            if comm is None:            # exited since listdir
                continue
            if pid not in self.seen or self.seen[pid][0] != comm:
                try:
                    mine = os.stat(f"{proc}/{pid}").st_uid == me
                except OSError:
                    continue
                self.seen[pid] = (comm, game_name(pid, extra) if mine else None)
            if self.seen[pid][1]:
                found.append(self.seen[pid][1])
        for pid in set(self.seen) - alive:
            del self.seen[pid]
        return sorted(set(found))


class GameMode(Service):
    def __init__(self, ctl):
        super().__init__(ctl)
        self.scanner = Scanner()
        self.last = 0.0
        # the mode before the game, kept in config so a restart of the app mid-game still returns to it
        self.prev: str | None = ctl.cfg.get("game_mode_prev")
        self.active = bool(self.prev)

    def start(self):
        from ..events import events
        events().tick.connect(self.on_tick)

    def stop(self):
        from ..events import events
        try:
            events().tick.disconnect(self.on_tick)
        except (RuntimeError, TypeError):
            pass

    def target(self) -> str:
        m = self.ctl.cfg.get("game_mode_perf", "turbo")
        return m if m in self.ctl.modes() else "turbo"

    def on_tick(self, snap):
        if not self.ctl.cfg.get("game_mode") and not self.active:   # active: a game switch still to undo
            return
        if getattr(self.ctl, "calibrating", False):     # fans at full speed for a measurement: no mode changes
            return
        now = time.monotonic()
        if now - self.last < CHECK_S:
            return
        self.last = now
        try:
            games = self.scanner.scan(set(self.ctl.cfg.get("game_apps") or []))
            self.step(games, on_ac=not getattr(snap, "on_battery", False))
        except Exception:  # noqa: BLE001 - a service never raises
            log.exception("game mode")

    def step(self, games: list[str], on_ac: bool):
        from .. import osd
        want = self.target()
        if games and on_ac and self.ctl.cfg.get("game_mode"):
            if not self.active:
                self.active, self.prev = True, self.ctl.mode()
                self.ctl.cfg["game_mode_prev"] = self.prev
                self.ctl.save()
                if self.prev != want:
                    remembered = self.ctl.cfg.get("mode_ac")
                    log.info("game %s: %s mode", games[0], want)
                    self.ctl.set_mode(want, notify=lambda t: osd.show(f"{t} ({games[0]})"))
                    if remembered is not None:       # the AC mode to return to stays the user's own
                        self.ctl.cfg["mode_ac"] = remembered
                        self.ctl.save()
            return
        if self.active:
            self.active = False
            if not on_ac and self.prev and self.prev != want:
                # unplugged mid-game: Turbo is still asusd's mode for the charger (set_mode made it so), and the
                # next replug would bring it back. Only now, on battery: asusd applies an AC profile at once on AC.
                self.ctl.keep_ac_profile(self.ctl.cfg.get("mode_ac") or self.prev)
            done = not games or not self.ctl.cfg.get("game_mode")       # closed, or game mode was turned off mid-game
            if done and self.prev and self.prev != want and self.ctl.mode() == want:
                log.info("game mode over: back to %s", self.prev)
                self.ctl.set_mode(self.prev, notify=osd.show)
            self.prev = None
            self.ctl.cfg.pop("game_mode_prev", None)
            self.ctl.save()


register(GameMode)
