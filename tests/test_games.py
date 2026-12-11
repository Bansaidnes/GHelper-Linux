"""Per-game performance mode: detection and the mode switch / restore."""
from types import SimpleNamespace as NS

import pytest

from ghelper_linux import sysfs
from ghelper_linux.services import games


def proc(root, pid, comm, cmd=(), env=()):
    d = root / "proc" / str(pid)
    d.mkdir(parents=True)
    (d / "comm").write_text(comm + "\n")
    (d / "cmdline").write_bytes(b"\0".join(c.encode() for c in cmd) + b"\0")
    (d / "environ").write_bytes(b"\0".join(e.encode() for e in env) + b"\0")


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    (tmp_path / "proc").mkdir()
    return tmp_path


def test_detection(root):
    proc(root, 10, "eldenring.exe", [r"Z:\games\ELDEN RING\Game\eldenring.exe"], ["SteamAppId=1245620"])
    proc(root, 11, "reaper", ["reaper", "SteamLaunch"], ["SteamAppId=1245620"])
    proc(root, 12, "wineserver", ["wineserver"])
    proc(root, 13, "services.exe", [r"C:\windows\system32\services.exe"])
    proc(root, 14, "Celeste", ["/games/Celeste/Celeste"], ["SteamAppId=504230"])
    proc(root, 15, "chrome", ["/opt/google/chrome/chrome"], ["SteamAppId=0"])
    proc(root, 16, "minecraft", ["java", "-jar"])
    s = games.Scanner()
    assert s.scan() == ["Celeste", "eldenring"]
    assert s.scan({"minecraft"}) == ["Celeste", "eldenring"]      # pids are classified once
    assert games.Scanner().scan({"minecraft"}) == ["Celeste", "eldenring", "minecraft"]


def test_cut_wrapper_names_are_still_wrappers(root):
    """comm holds 15 characters: 'steam-launch-wrapper' is 'steam-launch-wr'."""
    proc(root, 30, "steam-launch-wr", ["steam-launch-wrapper", "--"], ["SteamAppId=730"])
    proc(root, 31, "pressure-vessel", ["pressure-vessel-wrap"], ["SteamAppId=730"])
    assert games.Scanner().scan() == []


def test_a_launcher_that_execs_the_game_is_seen_again(root):
    proc(root, 40, "sh", ["sh", "-c", "exec ./game"], [])
    s = games.Scanner()
    assert s.scan() == []
    d = root / "proc" / "40"
    (d / "comm").write_text("game\n")
    (d / "environ").write_bytes(b"SteamAppId=99\0")
    assert s.scan() == ["game"]


def test_a_process_that_exits_during_the_scan_is_skipped(root):
    """Seen in the tray's log: a pid listed by listdir but gone before its comm was read raised KeyError and lost
    the whole check."""
    proc(root, 50, "Celeste", ["/g/Celeste"], ["SteamAppId=1"])
    (root / "proc" / "51").mkdir()                     # no comm: exited between listdir and the read
    assert games.Scanner().scan() == ["Celeste"]

def test_exited_processes_are_forgotten(root):
    proc(root, 20, "Celeste", ["/g/Celeste"], ["SteamAppId=1"])
    s = games.Scanner()
    assert s.scan() == ["Celeste"]
    import shutil
    shutil.rmtree(root / "proc" / "20")
    assert s.scan() == [] and s.seen == {}


class Ctl:
    def __init__(self, mode="balanced"):
        self.cfg = {"game_mode": True, "mode_ac": mode}
        self.cur = mode
        self.sets = []

    def modes(self):
        return ["silent", "balanced", "turbo"]

    def mode(self):
        return self.cur

    def set_mode(self, m, notify=None):
        self.cur = m
        self.cfg["mode_ac"] = m
        self.sets.append(m)

    def save(self):
        pass

    def keep_ac_profile(self, m):
        self.kept = m


@pytest.fixture(autouse=True)
def no_osd(monkeypatch):
    from ghelper_linux import osd
    monkeypatch.setattr(osd, "show", lambda *a, **k: None)


def test_turbo_while_playing_then_back():
    ctl = Ctl()
    g = games.GameMode(ctl)
    g.step(["eldenring"], on_ac=True)
    g.step(["eldenring"], on_ac=True)
    assert ctl.sets == ["turbo"] and ctl.cfg["mode_ac"] == "balanced"     # the user's AC mode is kept
    assert not hasattr(ctl, "kept")         # asusd's AC profile isn't touched on AC (asusd applies it at once)
    g.step([], on_ac=True)
    assert ctl.sets == ["turbo", "balanced"]


def test_no_restore_when_the_user_changed_mode_meanwhile():
    ctl = Ctl()
    g = games.GameMode(ctl)
    g.step(["x"], on_ac=True)
    ctl.cur = "silent"
    g.step([], on_ac=True)
    assert ctl.sets == ["turbo"]


def test_nothing_on_battery_or_when_off():
    ctl = Ctl()
    g = games.GameMode(ctl)
    g.step(["x"], on_ac=False)
    ctl.cfg["game_mode"] = False
    g.step(["x"], on_ac=True)
    assert ctl.sets == []


def test_already_in_the_game_mode_changes_nothing():
    ctl = Ctl("turbo")
    g = games.GameMode(ctl)
    g.step(["x"], on_ac=True)
    g.step([], on_ac=True)
    assert ctl.sets == []


def test_checked_every_five_seconds(monkeypatch):
    ctl = Ctl()
    g = games.GameMode(ctl)
    scans = []
    g.scanner = NS(scan=lambda extra: scans.append(1) or [])
    t = [100.0]
    monkeypatch.setattr(games.time, "monotonic", lambda: t[0])
    g.on_tick(NS(on_battery=False))
    t[0] += 2
    g.on_tick(NS(on_battery=False))
    t[0] += 4
    g.on_tick(NS(on_battery=False))
    assert len(scans) == 2
    ctl.cfg["game_mode"] = False
    t[0] += 10
    g.on_tick(NS(on_battery=False))
    assert len(scans) == 2


def test_restart_mid_game_still_returns_to_the_old_mode():
    ctl = Ctl()
    games.GameMode(ctl).step(["x"], on_ac=True)
    assert ctl.cfg["game_mode_prev"] == "balanced"
    g = games.GameMode(ctl)                         # the app restarted while the game ran
    g.step(["x"], on_ac=True)
    assert ctl.sets == ["turbo"]
    g.step([], on_ac=True)
    assert ctl.sets == ["turbo", "balanced"] and "game_mode_prev" not in ctl.cfg


def test_game_mode_waits_while_fans_are_calibrated():
    from types import SimpleNamespace as NS

    from ghelper_linux.services import games
    g = games.GameMode.__new__(games.GameMode)
    g.ctl = NS(cfg={"game_mode": 1}, calibrating=True)
    g.active, g.last = False, 0.0
    g.scanner = NS(scan=lambda extra: (_ for _ in ()).throw(AssertionError("scanned while calibrating")))
    g.on_tick(NS(on_battery=False))


def test_unplugged_mid_game_puts_the_users_ac_mode_back_in_asusd():
    ctl = Ctl()
    g = games.GameMode(ctl)
    g.step(["x"], on_ac=True)
    g.step(["x"], on_ac=False)
    assert ctl.kept == "balanced"
