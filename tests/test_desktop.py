"""Desktop abstraction tests: mocked subprocess output / D-Bus data, no running desktop needed."""
import json
import subprocess
from pathlib import Path

import pytest

from ghelper_linux import desktop, idle, osd, shortcuts
from ghelper_linux.backend import display
from ghelper_linux.backend.display import DisplayError
from ghelper_linux.desktop import base, gnome, niri, portal, wlroots, x11
from ghelper_linux.desktop.base import Desktop, Notifier, PollingIdleWatcher
from ghelper_linux.desktop.gnome import GNOME
from ghelper_linux.desktop.kde import KDE
from ghelper_linux.desktop.niri import Niri
from ghelper_linux.desktop.wlroots import Wlroots
from ghelper_linux.desktop.x11 import X11

DATA = Path(__file__).parent / "data"


def data(name):
    return (DATA / name).read_text()


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    desktop.reset()
    monkeypatch.delenv("GHELPER_DESKTOP", raising=False)
    monkeypatch.delenv("GHELPER_SYSFS_ROOT", raising=False)
    yield
    desktop.reset()


class FakeRun:
    """Replaces subprocess.run: `table` maps a command-line prefix tuple to stdout (or a (rc, out, err) tuple)."""

    def __init__(self, table):
        self.table, self.calls = table, []

    def __call__(self, argv, **kw):
        self.calls.append(list(argv))
        for prefix, res in self.table.items():
            if tuple(argv[:len(prefix)]) == prefix:
                rc, out, err = res if isinstance(res, tuple) else (0, res, "")
                return subprocess.CompletedProcess(argv, rc, out, err)
        raise FileNotFoundError(argv[0])


def fake(monkeypatch, table):
    f = FakeRun(table)
    monkeypatch.setattr(subprocess, "run", f)
    return f


# ---------------------------------------------------------------- detection
def test_detect():
    d = desktop.detect
    nothing = lambda _t: None  # noqa: E731
    assert d({"XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": "wayland"}, nothing) == "kde"
    assert d({"XDG_CURRENT_DESKTOP": "ubuntu:GNOME"}, nothing) == "gnome"
    assert d({"XDG_CURRENT_DESKTOP": "GNOME-Classic:GNOME"}, nothing) == "gnome"
    assert d({"XDG_CURRENT_DESKTOP": "niri", "WAYLAND_DISPLAY": "wayland-1"}, nothing) == "niri"
    assert d({"NIRI_SOCKET": "/run/user/1000/niri.wayland-1.sock"}, nothing) == "niri"
    assert d({"XDG_CURRENT_DESKTOP": "sway", "WAYLAND_DISPLAY": "wayland-1"}, nothing) == "wlroots"
    assert d({"HYPRLAND_INSTANCE_SIGNATURE": "abc"}, nothing) == "wlroots"
    assert d({"XDG_SESSION_TYPE": "wayland"}, lambda t: "/usr/bin/wlr-randr" if t == "wlr-randr" else None) == "wlroots"
    assert d({"XDG_SESSION_TYPE": "wayland"}, nothing) == "generic"
    assert d({"XDG_CURRENT_DESKTOP": "XFCE", "DISPLAY": ":0", "XDG_SESSION_TYPE": "x11"}, nothing) == "x11"
    assert d({}, nothing) == "generic"
    assert d({"XDG_CURRENT_DESKTOP": "KDE", "GHELPER_DESKTOP": "x11"}, nothing) == "x11"
    assert d({"GHELPER_DESKTOP": "bogus", "DISPLAY": ":0"}, nothing) == "x11"


def test_get_is_cached_and_overridable(monkeypatch):
    monkeypatch.setenv("GHELPER_DESKTOP", "gnome")
    a = desktop.get()
    assert isinstance(a, GNOME) and desktop.get() is a
    desktop.reset()
    monkeypatch.setenv("GHELPER_DESKTOP", "generic")
    assert type(desktop.get()) is Desktop


# ---------------------------------------------------------------- panel() from DRM sysfs
def test_panel_from_fake_sysfs(tmp_path, monkeypatch):
    drm = tmp_path / "sys/class/drm"
    for name, status in [("card0-eDP-2", "disconnected"), ("card1-eDP-1", "connected"),
                         ("card1-HDMI-A-1", "connected"), ("card1-DP-1", "disconnected")]:
        (drm / name).mkdir(parents=True)
        (drm / name / "status").write_text(status + "\n")
    (drm / "card1").mkdir()
    monkeypatch.setenv("GHELPER_SYSFS_ROOT", str(tmp_path))
    assert Desktop().panel() == "eDP-1"
    (drm / "card1-eDP-1/status").write_text("disconnected\n")
    assert Desktop().panel() is None
    (drm / "card0-LVDS-1").mkdir()
    (drm / "card0-LVDS-1/status").write_text("connected\n")
    assert Desktop().panel() == "LVDS-1"


def test_panel_no_sysfs(tmp_path, monkeypatch):
    monkeypatch.setenv("GHELPER_SYSFS_ROOT", str(tmp_path / "nope"))
    assert Desktop().panel() is None


def test_pick_panel_normalises_names():
    assert base.pick_panel(["HDMI-1", "eDP1"], "eDP-1") == "eDP1"
    assert base.pick_panel(["HDMI-1", "eDP-1"], None) == "eDP-1"
    assert base.pick_panel(["HDMI-1"], "eDP-1") is None


# ---------------------------------------------------------------- KDE
def kde_table(extra=None):
    t = {("kscreen-doctor", "-j"): data("kscreen-doctor-j.json"), ("kscreen-doctor", "-o"): data("kscreen-doctor-o.txt")}
    t.update(extra or {})
    return t


def test_kde_refresh(monkeypatch):
    f = fake(monkeypatch, kde_table({("kscreen-doctor", "output.eDP-1.mode.2560x1600@60"): ""}))
    d = KDE()
    assert d.internal() == {"name": "eDP-1", "width": 2560, "height": 1600, "current": 240, "rates": [60, 240]}
    assert d.refresh_rates() == [60, 240] and d.refresh_rate() == 240
    d.set_refresh_rate(50)  # nearest available
    assert f.calls[-1] == ["kscreen-doctor", "output.eDP-1.mode.2560x1600@60"]


def test_kde_hdr_incapable_and_capable(monkeypatch):
    monkeypatch.setattr(KDE, "OUTPUTS_TTL_S", 0)            # the screens change between the steps
    fake(monkeypatch, kde_table())
    d = KDE()
    assert not d.hdr_supported() and not d.hdr()
    with pytest.raises(DisplayError):
        d.set_hdr(True)
    state = json.loads(data("kscreen-doctor-j.json"))
    state["outputs"][0]["hdr"] = False
    f = fake(monkeypatch, {("kscreen-doctor", "-j"): json.dumps(state), ("kscreen-doctor", "output.eDP-1.hdr.enable"): ""})
    assert d.hdr_supported() and not d.hdr()
    d.set_hdr(True)
    assert f.calls[-1] == ["kscreen-doctor", "output.eDP-1.hdr.enable"]
    state["outputs"][0]["hdr"] = True
    fake(monkeypatch, {("kscreen-doctor", "-j"): json.dumps(state)})
    assert d.hdr()


def test_kde_hdr_text_fallback(monkeypatch):
    text = data("kscreen-doctor-o.txt").replace("HDR: incapable", "HDR: enabled")
    fake(monkeypatch, {("kscreen-doctor", "-j"): data("kscreen-doctor-j.json"), ("kscreen-doctor", "-o"): text})
    assert KDE().hdr_supported() and KDE().hdr()


GU605 = str(Path(__file__).parent / "fixtures" / "sysfs" / "gu605cw")


def kde_colour(monkeypatch, extra=None):
    """KDE with kscreen-doctor that knows `iccprofile` (Plasma 6.4+), on the GU605CW fixture's panel + EDID."""
    monkeypatch.setenv("GHELPER_SYSFS_ROOT", GU605)
    monkeypatch.setattr("shutil.which", lambda t: "/usr/bin/" + t)
    return fake(monkeypatch, kde_table({("kscreen-doctor", "--help"): "output.X.iccprofile.<path>",
                                        ("kreadconfig6",): "false\n", **(extra or {})}))


def test_kde_visual_modes(monkeypatch):
    from ghelper_linux.backend import color_visual
    color_visual.reset()
    kde_colour(monkeypatch)
    d = KDE()
    assert d.visual_modes() == ["Default", "Vivid", "Eyecare", "Disabled"]
    assert d.visual_mode() == "Default"
    with pytest.raises(DisplayError):
        d.set_visual_mode("nope")


def test_kde_icc_set_and_restore(monkeypatch):
    f = kde_colour(monkeypatch, {("kscreen-doctor",): ""})
    d = KDE()
    d.icc_set("/home/u/.local/share/ghelper-linux/icc/a.b.icc")
    assert f.calls[-1] == ["kscreen-doctor", "output.eDP-1.iccprofile./home/u/.local/share/ghelper-linux/icc/a.b.icc",
                           "output.eDP-1.colorProfileSource.ICC"]          # one call, dots in the path are fine
    d.icc_set(None, {"source": "EDID", "path": ""})
    assert f.calls[-1] == ["kscreen-doctor", "output.eDP-1.colorProfileSource.EDID"]
    d.icc_set(None, {"source": "ICC", "path": "/x/y.icc"})
    assert f.calls[-1] == ["kscreen-doctor", "output.eDP-1.iccprofile./x/y.icc", "output.eDP-1.colorProfileSource.ICC"]
    d.icc_set(None)
    assert f.calls[-1] == ["kscreen-doctor", "output.eDP-1.colorProfileSource.sRGB"]
    assert d.icc_get() == {"source": "sRGB", "path": "", "wcg": False}


def test_kde_icc_turns_wide_color_gamut_off_and_back(monkeypatch):
    """KWin ignores the ICC profile while Wide Color Gamut is on (it falls back to the EDID colours)."""
    state = json.loads(data("kscreen-doctor-j.json"))
    for o in state["outputs"]:
        o["wcg"] = True
    f = kde_colour(monkeypatch, {("kscreen-doctor", "-j"): json.dumps(state), ("kscreen-doctor",): ""})
    d = KDE()
    prev = d.icc_get()
    assert prev["wcg"] is True
    d.icc_set("/p/a.icc")
    assert f.calls[-1][-1] == "output.eDP-1.wcg.disable"
    for o in state["outputs"]:
        o["wcg"] = False
    f.table[("kscreen-doctor", "-j")] = json.dumps(state)
    d.icc_set(None, prev)
    assert f.calls[-1][-1] == "output.eDP-1.wcg.enable"
    d.icc_set(None, {"source": "EDID", "path": ""})                      # WCG was off before: leave it
    assert "output.eDP-1.wcg.enable" not in f.calls[-1]


def test_kde_night_light_roundtrip(monkeypatch):
    f = kde_colour(monkeypatch, {("kwriteconfig6",): "", ("qdbus6",): ""})
    d = KDE()
    prev = d.set_night_light(4500)
    assert set(prev) == {"Active", "Mode", "NightTemperature"}
    writes = [c for c in f.calls if c[0] == "kwriteconfig6"]
    assert [w[-1] for w in writes][-3:] == ["Constant", "4500", "true"]
    f.calls.clear()
    d.set_night_light(None, {"Active": "false", "Mode": "Automatic", "NightTemperature": "5000"})
    assert [c[-1] for c in f.calls if c[0] == "kwriteconfig6"] == ["false", "Automatic", "5000"]


def test_kde_night_light_on_plasmas_default_schedule_comes_back(monkeypatch):
    """Keys that aren't in kwinrc mean Plasma's defaults (follow day and night), not "always warm"."""
    f = kde_colour(monkeypatch, {("kreadconfig6",): "\n", ("kwriteconfig6",): "", ("qdbus6",): ""})
    prev = KDE().set_night_light(4500)
    assert prev == {"Active": None, "Mode": None, "NightTemperature": None}
    f.calls.clear()
    KDE().set_night_light(None, prev)
    assert [c[-1] for c in f.calls if c[0] == "kwriteconfig6"] == ["--delete"] * 3


def test_kde_missing_tool_is_display_error(monkeypatch):
    fake(monkeypatch, {})
    with pytest.raises(DisplayError):
        KDE().internal()
    with pytest.raises(DisplayError):
        KDE().clamshell()


def test_kde_clamshell(monkeypatch):
    f = fake(monkeypatch, {("kreadconfig6",): "false\n", ("kwriteconfig6",): "", ("qdbus6",): ""})
    d = KDE()
    assert d.clamshell() is False
    d.set_clamshell(True)
    writes = [c for c in f.calls if c[0] == "kwriteconfig6"]
    assert len(writes) == 3 and writes[0][-1] == "true"


def test_kde_qt_key_matches_old_constants():
    assert KDE.qt_key("Ctrl+Shift+F12") == 117440571
    assert KDE.qt_key("Launch (1)") == 16777379
    assert dict((a, k) for a, _d, k in shortcuts.shortcuts())["mode"] == 117440564


# ---------------------------------------------------------------- Niri
NIRI_OUTPUTS = json.dumps({
    "eDP-1": {
        "name": "eDP-1",
        "modes": [
            {"width": 2880, "height": 1800, "refresh_rate": 120000, "is_preferred": True},
            {"width": 2880, "height": 1800, "refresh_rate": 60001, "is_preferred": True},
            {"width": 1920, "height": 1200, "refresh_rate": 120000, "is_preferred": False},
        ],
        "current_mode": 0,
    },
    "HDMI-A-1": {
        "name": "HDMI-A-1",
        "modes": [{"width": 1920, "height": 1080, "refresh_rate": 60000, "is_preferred": True}],
        "current_mode": 0,
    },
})


def test_niri_refresh_and_output_toggle(monkeypatch):
    f = fake(monkeypatch, {("niri", "msg", "--json", "outputs"): NIRI_OUTPUTS, ("niri", "msg", "output"): ""})
    d = Niri()
    info = d.internal()
    assert (info["name"], info["width"], info["height"], info["current"], info["rates"]) == \
        ("eDP-1", 2880, 1800, 120, [60, 120])
    d.set_refresh_rate(60)
    assert f.calls[-1] == ["niri", "msg", "output", "eDP-1", "mode", "2880x1800@60.001"]
    d.set_refresh_rate(120)
    assert f.calls[-1] == ["niri", "msg", "output", "eDP-1", "mode", "2880x1800@120.000"]
    d.set_output_enabled("HDMI-A-1", False)
    assert f.calls[-1] == ["niri", "msg", "output", "HDMI-A-1", "off"]
    d.set_output_enabled("HDMI-A-1", True)
    assert f.calls[-1] == ["niri", "msg", "output", "HDMI-A-1", "on"]


def test_niri_edge_cases(monkeypatch):
    assert niri.parse_niri_outputs(json.dumps({"HDMI-A-1": {"modes": [], "current_mode": None}})) is None
    assert niri.parse_niri_outputs(json.dumps({"eDP-1": {"modes": [], "current_mode": None}})) is None
    with pytest.raises(DisplayError):
        niri.parse_niri_outputs("not json")
    fake(monkeypatch, {})
    with pytest.raises(DisplayError):
        Niri().refresh_rates()


def test_niri_color_temp_and_eyecare(monkeypatch, tmp_path):
    from ghelper_linux.backend import color_visual as cv
    exe = tmp_path / "ghelper-gamma"
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-1")
    monkeypatch.setattr(niri, "GAMMA_CANDIDATES", [exe])

    spawned = []

    class FakeProc:
        def __init__(self, argv, **_kw):
            self.argv = list(argv)
            self.terminated = False
            self.stdin = self.stdout = self.stderr = self
            self.closed = 0
            spawned.append(self)

        def poll(self):
            return 0 if self.terminated else None

        def terminate(self):
            self.terminated = True

        def wait(self, timeout=None):
            return 0

        def readline(self):
            return "ok\n"

        def read(self):
            return ""

        def close(self):
            self.closed += 1

    class FakeSel:
        def register(self, *_a): pass
        def select(self, timeout=None): return [True]
        def close(self): pass

    monkeypatch.setattr(niri.subprocess, "Popen", FakeProc)
    monkeypatch.setattr(niri.selectors, "DefaultSelector", FakeSel)

    d = Niri()
    monkeypatch.setattr(d, "panel", lambda: "eDP-1")
    assert d.night_light_supported() and d.color_temp_supported() and not d.icc_supported()

    vc = cv.VisualControl(lambda: d, store=cv.DictStore())
    assert vc.available()
    assert list(vc.gamut_modes()) == [cv.GAMUT_NATIVE]
    assert vc.plan(cv.DEFAULT, 30, cv.GAMUT_NATIVE) == {"profile": None, "night_light": 5200}
    assert vc.plan(cv.DEFAULT, 70, cv.GAMUT_NATIVE) == {"profile": None, "night_light": 7800}
    assert vc.plan(cv.EYECARE, cv.DEFAULT_TEMP, cv.GAMUT_NATIVE) == {"profile": None, "night_light": cv.EYECARE_K}
    assert vc.plan(cv.DISABLED, 30, cv.GAMUT_NATIVE) == {"profile": None, "night_light": None}

    vc.apply(cv.DEFAULT, 30, cv.GAMUT_NATIVE)
    assert len(spawned) == 1 and spawned[0].argv[:2] == [str(exe), "eDP-1"] and spawned[0].closed == 2
    vc.apply(cv.EYECARE, cv.DEFAULT_TEMP, cv.GAMUT_NATIVE)
    assert spawned[0].terminated and len(spawned) == 2

    # Non-ICC desktops with Night Light only (GNOME without colord, KDE < 6.4) must not hijack Night Light for cool temps
    class NightLightOnly(Desktop):
        def panel(self): return "eDP-1"
        def night_light_supported(self): return True

    vc_nl = cv.VisualControl(lambda: NightLightOnly(), store=cv.DictStore())
    assert vc_nl.plan(cv.DEFAULT, 70, cv.GAMUT_NATIVE) == {"profile": ("native", 7800), "night_light": None}
    assert vc_nl.plan(cv.EYECARE, cv.DEFAULT_TEMP, cv.GAMUT_NATIVE) == {"profile": None, "night_light": cv.EYECARE_K}
    vc.apply(cv.DISABLED, cv.DEFAULT_TEMP, cv.GAMUT_NATIVE)
    assert spawned[1].terminated and d._gamma_proc is None


def test_niri_turns_the_screen_off(monkeypatch):
    from ghelper_linux.backend import toggles
    ran = []
    monkeypatch.setattr(toggles, "_desktop", lambda: "niri")
    monkeypatch.setattr(toggles, "_run", lambda argv, *a, **kw: ran.append(argv) or "")
    toggles.screen_off()
    assert ran == [["niri", "msg", "action", "power-off-monitors"]]


def gamma_script(monkeypatch, tmp_path, body):
    exe = tmp_path / "ghelper-gamma"
    exe.write_text("#!/bin/sh\n" + body)
    exe.chmod(0o755)
    monkeypatch.setattr(niri, "GAMMA_CANDIDATES", [exe])
    d = Niri()
    monkeypatch.setattr(d, "panel", lambda: "eDP-1")
    return d


def test_niri_gamma_helper_that_says_nothing_or_fails(monkeypatch, tmp_path):
    import time
    d = gamma_script(monkeypatch, tmp_path, "exec sleep 60\n")
    t = time.monotonic()
    with pytest.raises(DisplayError, match="failed to apply"):
        d.set_night_light(5000)
    assert time.monotonic() - t < 6 and d._gamma_proc is None and not d._gamma_lock.locked()
    d = gamma_script(monkeypatch, tmp_path, "echo 'gamma control failed or revoked' >&2\nexit 1\n")
    with pytest.raises(DisplayError, match="revoked"):
        d.set_night_light(5000)


def test_niri_gamma_helper_sees_the_app_die(monkeypatch, tmp_path):
    """Its stdin is a pipe only the app holds: killed, crashed or quit, the helper gets end of file and exits."""
    d = gamma_script(monkeypatch, tmp_path, "echo ok\ncat >/dev/null\n")
    d.set_night_light(5000)
    proc = d._gamma_proc
    assert proc.poll() is None
    proc.stdin.close()                          # what the kernel does when the app is gone
    assert proc.wait(timeout=5) == 0
    d.set_night_light(None)
    assert d._gamma_proc is None


# ---------------------------------------------------------------- wlroots
def test_wlr_randr(monkeypatch):
    f = fake(monkeypatch, {("wlr-randr", "--json"): data("wlr-randr.json"), ("wlr-randr", "--output"): ""})
    monkeypatch.delenv("HYPRLAND_INSTANCE_SIGNATURE", raising=False)
    d = Wlroots()
    info = d.internal()
    assert (info["name"], info["current"], info["rates"]) == ("eDP-1", 240, [60, 240])
    d.set_refresh_rate(60)
    assert f.calls[-1] == ["wlr-randr", "--output", "eDP-1", "--mode", "2560x1600@60.002Hz"]


def test_hyprctl(monkeypatch):
    monkeypatch.setenv("HYPRLAND_INSTANCE_SIGNATURE", "x")
    monkeypatch.setattr(wlroots, "which", lambda t: True)
    f = fake(monkeypatch, {("hyprctl", "-j"): data("hyprctl-monitors.json"), ("hyprctl", "keyword"): "ok"})
    d = Wlroots()
    assert d.refresh_rates() == [60, 240]
    d.set_refresh_rate(60)
    assert f.calls[-1] == ["hyprctl", "keyword", "monitor", "eDP-1,2560x1600@60.00,0x0,1.5"]
    fake(monkeypatch, {("hyprctl", "-j"): data("hyprctl-monitors.json"), ("hyprctl", "keyword"): "invalid"})
    with pytest.raises(DisplayError):
        d.set_refresh_rate(60)


def test_wlroots_unsupported_bits():
    d = Wlroots()
    assert not d.placement_supported() and d.place_windows(True) is False
    assert not d.clamshell_supported() and not d.hdr_supported() and d.visual_modes() == []


# ---------------------------------------------------------------- X11
def test_xrandr(monkeypatch):
    f = fake(monkeypatch, {("xrandr", "--query"): data("xrandr.txt"), ("xrandr", "--output"): ""})
    d = X11()
    info = d.internal()
    assert (info["name"], info["width"], info["height"], info["current"], info["rates"]) == \
        ("eDP-1", 2560, 1600, 240, [60, 240])
    d.set_refresh_rate(60)
    assert f.calls[-1] == ["xrandr", "--output", "eDP-1", "--mode", "2560x1600", "--rate", "60.00"]


def test_xrandr_no_panel():
    assert x11.parse_xrandr("Screen 0: minimum 16 x 16\nHDMI-1 connected 1920x1080+0+0\n   1920x1080 60.00*+\n") is None


def test_xrandr_missing_binary(monkeypatch):
    fake(monkeypatch, {})
    with pytest.raises(DisplayError):
        X11().refresh_rates()


# ---------------------------------------------------------------- GNOME / Mutter
EDP = ("eDP-1", "BOE", "0x0ca4", "0x00000000")
HDMI = ("HDMI-1", "DEL", "DELL U2723QE", "ABC")


def mutter_state():
    scales = [1.0, 1.25, 1.5, 2.0]
    mon_edp = (EDP, [("2560x1600@240.000", 2560, 1600, 240.0, 1.0, scales, {"is-current": True, "is-preferred": True}),
                     ("2560x1600@60.002", 2560, 1600, 60.002, 1.0, scales, {}),
                     ("1920x1200@239.944", 1920, 1200, 239.944, 1.0, scales, {})], {"display-name": "Built-in display"})
    mon_hdmi = (HDMI, [("1920x1080@60.000", 1920, 1080, 60.0, 1.0, [1.0], {"is-current": True})], {})
    lms = [(0, 0, 1.5, 0, True, [EDP], {}), (1707, 0, 1.0, 0, False, [HDMI], {})]
    return (7, [mon_edp, mon_hdmi], lms, {"layout-mode": 1, "supports-changing-layout-mode": False})


def test_gnome_rates_and_apply(monkeypatch):
    calls = []

    def fake_call(bus, name, path, iface, method, *args, **kw):
        calls.append((method, args, kw))
        return mutter_state() if method == "GetCurrentState" else None

    monkeypatch.setattr(gnome, "dbus_call", fake_call)
    monkeypatch.setattr(gnome, "session_bus", lambda private=False: object())
    d = GNOME()
    assert d.refresh_rates() == [60, 240] and d.refresh_rate() == 240
    d.set_refresh_rate(60)
    method, args, kw = calls[-1]
    assert method == "ApplyMonitorsConfig" and kw["signature"] == gnome.APPLY_SIG
    serial, how, lms, props = args
    assert (serial, how) == (7, 2) and "layout-mode" not in props      # Mutter refuses it when it can't be changed
    assert lms == [(0, 0, 1.5, 0, True, [("eDP-1", "2560x1600@60.002", {})]),
                   (1707, 0, 1.0, 0, False, [("HDMI-1", "1920x1080@60.000", {})])]


def test_gnome_apply_falls_back_to_temporary(monkeypatch):
    methods = []

    def fake_call(bus, name, path, iface, method, *args, **kw):
        if method == "GetCurrentState":
            return mutter_state()
        methods.append(args[1])
        if args[1] == 2:
            raise DisplayError("persistent not allowed")

    monkeypatch.setattr(gnome, "dbus_call", fake_call)
    monkeypatch.setattr(gnome, "session_bus", lambda private=False: object())
    GNOME().set_refresh_rate(60)
    assert methods == [2, 1]


def test_gnome_dbus_failure_is_display_error(monkeypatch):
    class Boom:
        def get_object(self, *a, **k):
            raise RuntimeError("DBusException: no such name")

    monkeypatch.setattr(gnome, "session_bus", lambda private=False: Boom())
    with pytest.raises(DisplayError):
        GNOME().refresh_rates()


def test_gtk_accelerator():
    assert gnome.gtk_accelerator("Ctrl+Shift+F12") == "<Control><Shift>F12"
    assert gnome.gtk_accelerator("Launch (1)") == "XF86Launch1"
    assert gnome.gtk_accelerator("Meta+Alt+g") == "<Super><Alt>g"


def test_parse_str_list():
    assert gnome.parse_str_list("@as []") == []
    assert gnome.parse_str_list("['/a/', '/b/']\n") == ["/a/", "/b/"]
    with pytest.raises(DisplayError):
        gnome.parse_str_list("garbage here")


def test_gnome_shortcuts_preserve_existing(monkeypatch):
    other = gnome.KB_BASE + "custom0/"
    f = fake(monkeypatch, {("gsettings", "get"): f"['{other}']\n", ("gsettings", "set"): ""})
    m = {"mode": ("Toggle performance mode", "Ctrl+Shift+F5", ["/bin/g", "--mode", "next"]),
         "_launch": ("G-Helper Linux", "Ctrl+Shift+F12", ["/bin/g", "--show"])}
    assert GNOME().register_shortcuts(m) is True
    sets = [c for c in f.calls if c[1] == "set"]
    final = sets[-1]
    assert final[2:4] == [gnome.KB_SCHEMA, "custom-keybindings"]
    assert other in final[4] and gnome.KB_BASE + "ghelper-linux-mode/" in final[4]
    assert gnome.KB_BASE + "ghelper-linux-launch/" in final[4]
    cmds = [c for c in sets if "command" in c]
    assert cmds[0][-1] == "'/bin/g --mode next'"
    # idempotent: second run does not rewrite the list
    existing = [other, gnome.KB_BASE + "ghelper-linux-mode/", gnome.KB_BASE + "ghelper-linux-launch/"]
    f = fake(monkeypatch, {("gsettings", "get"): str(existing), ("gsettings", "set"): ""})
    assert GNOME().register_shortcuts(m) is True
    assert not [c for c in f.calls if c[1] == "set" and c[2] == gnome.KB_SCHEMA]


def test_gnome_shortcut_on(monkeypatch):
    path = gnome.KB_BASE + "ghelper-linux-m4/"
    fake(monkeypatch, {("gsettings", "get", gnome.KB_SCHEMA): f"['{path}']\n",
                       ("gsettings", "get", f"{gnome.KB_ITEM}:{path}"): "'XF86Launch1'\n"})
    assert GNOME().shortcut_on("Launch (1)") is True
    assert GNOME().shortcut_on("Launch (3)") is False
    fake(monkeypatch, {("gsettings", "get"): "@as []\n"})
    assert GNOME().shortcut_on("Launch (1)") is False


def test_kde_shortcut_on(monkeypatch):
    from ghelper_linux.desktop import kde
    asked = []

    def call(bus, name, path, iface, method, *args, **kw):
        asked.append((method, args))
        return ["ghelper-linux.desktop", "m4"] if args == (16777379,) else []
    monkeypatch.setattr(kde, "session_bus", lambda: None)
    monkeypatch.setattr(kde, "dbus_call", call)
    assert kde.KDE().shortcut_on("Launch (1)") is True
    assert kde.KDE().shortcut_on("Launch (3)") is False
    assert [m for m, _ in asked] == ["action", "action"]


def test_gnome_unregister_keeps_other_shortcuts(monkeypatch):
    other = gnome.KB_BASE + "custom0/"
    ours = gnome.KB_BASE + "ghelper-linux-mode/"
    f = fake(monkeypatch, {("gsettings", "get"): str([other, ours]), ("gsettings", "set"): "",
                           ("gsettings", "reset-recursively"): ""})
    assert GNOME().unregister_shortcuts() is True
    assert ["gsettings", "reset-recursively", f"{gnome.KB_ITEM}:{ours}"] in f.calls
    final = [c for c in f.calls if c[1] == "set"][-1]
    assert other in final[4] and ours not in final[4]
    f = fake(monkeypatch, {("gsettings", "get"): str([ours]), ("gsettings", "set"): "",
                           ("gsettings", "reset-recursively"): ""})
    GNOME().unregister_shortcuts()
    assert [c for c in f.calls if c[1] == "set"][-1][-1] == "@as []"


def test_gnome_osd_falls_back_to_notification(monkeypatch):
    seen = []
    monkeypatch.setattr(gnome, "session_bus", lambda private=False: (_ for _ in ()).throw(DisplayError("x")))
    monkeypatch.setattr(Desktop, "osd", lambda self, text, icon=None: seen.append((text, icon)))
    GNOME().osd("Turbo", "speedometer")
    assert seen == [("Turbo", "speedometer")]


# ---------------------------------------------------------------- idle
def test_polling_idle_state_machine():
    ev = []
    w = PollingIdleWatcher(lambda: None, lambda: ev.append("idle"), lambda: ev.append("resume"))
    w.seconds = 30
    for ms in (1000, 29999, 30000, 45000, 100, 200):
        w.tick(ms)
    assert ev == ["idle", "resume"]
    w.seconds = 0
    w.tick(10 ** 9)
    assert ev == ["idle", "resume"]


def test_idle_shim_uses_desktop(monkeypatch):
    created = []

    class W:
        def set_timeout(self, s):
            created.append(s)

        def stop(self):
            created.append("stop")

    class D(Desktop):
        def idle_supported(self):
            return True

        def idle_watcher(self, a=None, b=None):
            return W()

    desktop._cached = D()
    assert idle.available()[0]
    w = idle.IdleWatcher()
    w.set_timeout(0)
    assert created == []
    w.set_timeout(15)
    w.stop()
    assert created == [15, "stop"]
    desktop._cached = Desktop()
    monkeypatch.setenv("WAYLAND_DISPLAY", "")
    assert not idle.available()[0]
    w2 = idle.IdleWatcher()
    w2.set_timeout(30)  # unsupported: silently nothing
    w2.stop()


def test_x11_idle_supported_needs_display(monkeypatch):
    monkeypatch.delenv("DISPLAY", raising=False)
    assert not X11().idle_supported()


# ---------------------------------------------------------------- OSD / notifications
class FakeBus:
    def __init__(self):
        self.calls, self.closed = [], False

    def get_object(self, name, path, introspect=False):
        bus = self

        class Obj:
            def get_dbus_method(self, method, iface):
                def call(*args, **kw):
                    bus.calls.append((name, method, args, kw))
                    return 40 + len(bus.calls)
                return call
        return Obj()

    def close(self):
        self.closed = True


def test_notifier_replaces_previous():
    bus = FakeBus()
    n = Notifier(lambda: bus, expire_ms=1500)
    n.notify("Silent", "speedometer")
    n.notify("Turbo")
    first, second = bus.calls
    assert first[1] == "Notify" and first[2][1] == 0 and first[2][3] == "G-Helper" and first[2][4] == "Silent"
    assert second[2][1] == 41                      # replaces_id = id returned by the first toast
    assert first[2][-1] == 1500                    # short expire timeout
    assert bus.closed


def test_notifier_no_daemon_is_display_error():
    class NoBus:
        def get_object(self, *a, **k):
            raise RuntimeError("org.freedesktop.DBus.Error.ServiceUnknown")

        def close(self):
            pass

    with pytest.raises(DisplayError):
        Notifier(lambda: NoBus()).notify("x")


def test_osd_shim_never_raises(monkeypatch):
    class D(Desktop):
        def osd(self, text, icon_name=None):
            raise DisplayError("nope")

    desktop._cached = D()
    osd.show("hi")


# ---------------------------------------------------------------- generic / shims
def test_generic_desktop_reports_unsupported(monkeypatch):
    monkeypatch.setenv("GHELPER_DESKTOP", "generic")
    assert display.VISUAL_MODES == [] and display.visual_modes() == []
    assert display.clamshell() is False and not display.clamshell_supported()
    assert display.hdr() is False and not display.hdr_supported()
    for fn in (display.internal, display.refresh_rates, lambda: display.set_rate(60), display.visual_mode,
               lambda: display.set_hdr(True), lambda: display.set_clamshell(True)):
        with pytest.raises(DisplayError):
            fn()
    assert display.available()[0] is False
    assert kwin_load_is_noop()


def kwin_load_is_noop():
    from ghelper_linux import kwin
    kwin.unload()
    return kwin.load(True) is False


def test_display_shim_on_kde(monkeypatch):
    monkeypatch.setenv("GHELPER_DESKTOP", "kde")
    kde_colour(monkeypatch)
    assert display.internal()["rates"] == [60, 240]
    assert display.VISUAL_MODES == ["Default", "Vivid", "Eyecare", "Disabled"] and display.EYECARE_K == 4500
    assert display.available() == (True, "No built-in display found")


def test_capabilities_keys():
    caps = Desktop().capabilities()
    assert caps["desktop"] == "generic" and caps["refresh"] is False and caps["clamshell"] is False


def test_shortcuts_mapping_shape():
    m = shortcuts.mapping()
    assert set(m) == {"_launch", "mode", "m4"}
    for desc, key, argv in m.values():
        assert desc and key and isinstance(argv, list)


def test_shortcuts_register_uses_desktop(monkeypatch):
    got = {}

    class D(Desktop):
        def register_shortcuts(self, mapping):
            got.update(mapping)
            return True

    desktop._cached = D()
    assert shortcuts.register() is True and "mode" in got


def test_portal_trigger():
    assert portal.portal_trigger("Ctrl+Shift+F12") == "CTRL+SHIFT+F12"
    assert portal.portal_trigger("Launch (1)") == "XF86Launch1"


def test_portal_unavailable_returns_false(monkeypatch):
    def boom(self):
        return False
    monkeypatch.setattr(portal.PortalShortcuts, "start", boom)
    assert Desktop().register_shortcuts({"a": ("d", "Ctrl+F1", ["x"])}) is False


def test_qt_tools_run_without_offscreen_platform(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("QT_SCALE_FACTOR", "2")
    envs = []

    def rec(argv, **kw):
        envs.append(kw.get("env"))
        return subprocess.CompletedProcess(argv, 0, data("kscreen-doctor-j.json") if "-j" in argv else "false\n", "")

    monkeypatch.setattr(subprocess, "run", rec)
    d = KDE()
    d.internal()
    d.clamshell()
    assert envs and all(e is not None and "QT_QPA_PLATFORM" not in e and "QT_SCALE_FACTOR" not in e for e in envs)


class RulesRC:
    """Stateful kreadconfig6/kwriteconfig6 for kwinrulesrc."""
    def __init__(self, ini=None, version=""):
        self.ini = ini or {}
        self.version = version
        self.calls = []

    def __call__(self, cmd, *a, **k):
        self.calls.append(cmd)
        out = f"kwin {self.version}" if cmd[0] == "kwin_wayland" else ""
        if cmd[0] in ("kreadconfig6", "kwriteconfig6"):
            g, key = cmd[cmd.index("--group") + 1], cmd[cmd.index("--key") + 1]
            if cmd[0] == "kreadconfig6":
                out = self.ini.get(g, {}).get(key, "")
            elif cmd[-1] == "--delete":
                self.ini.get(g, {}).pop(key, None)
            else:
                self.ini.setdefault(g, {})[key] = cmd[-1]
        return subprocess.CompletedProcess(cmd, 0, out, "")


def test_kde_overlay_rule_added_once_and_keeps_other_rules(monkeypatch):
    from ghelper_linux.desktop.kde import OVERLAY_RULE, OVERLAY_RULE_ID
    rc = RulesRC({"General": {"Order": "abc"}, "abc": {"title": "Steam"}})
    monkeypatch.setattr(subprocess, "run", rc)
    d = KDE()
    assert d.ensure_overlay_rule() is True
    assert rc.ini["General"] == {"Order": f"abc,{OVERLAY_RULE_ID}"}       # never the legacy "rules" list
    assert rc.ini[OVERLAY_RULE_ID] == OVERLAY_RULE and rc.ini["abc"] == {"title": "Steam"}
    assert ["qdbus6", "org.kde.KWin", "/KWin", "reconfigure"] in rc.calls
    rc.calls.clear()
    assert d.ensure_overlay_rule() is False
    assert not [c for c in rc.calls if c[0] in ("kwriteconfig6", "qdbus6")]


def test_kde_overlay_rule_fresh_file_and_legacy_list(monkeypatch):
    from ghelper_linux.desktop.kde import OVERLAY_RULE, OVERLAY_RULE_ID
    rc = RulesRC()
    monkeypatch.setattr(subprocess, "run", rc)
    assert KDE().ensure_overlay_rule() is True and rc.ini["General"] == {"Order": OVERLAY_RULE_ID}
    for version, general in (("6.8.4", {"Order": OVERLAY_RULE_ID}),
                             ("6.7.2", {"rules": OVERLAY_RULE_ID, "count": "1"})):      # it doesn't know Order
        rc = RulesRC(version=version)
        monkeypatch.setattr(subprocess, "run", rc)
        assert KDE().ensure_overlay_rule() is True and rc.ini["General"] == general
        assert KDE().ensure_overlay_rule() is False
    # an earlier release wrote Order there, which that KWin never read: repaired
    rc = RulesRC({"General": {"Order": OVERLAY_RULE_ID}, OVERLAY_RULE_ID: dict(OVERLAY_RULE)}, version="6.6.0")
    monkeypatch.setattr(subprocess, "run", rc)
    assert KDE().ensure_overlay_rule() is True and rc.ini["General"]["rules"] == OVERLAY_RULE_ID
    rc = RulesRC({"General": {"rules": "a,b", "count": "2"}})
    monkeypatch.setattr(subprocess, "run", rc)
    assert KDE().ensure_overlay_rule() is True
    assert rc.ini["General"] == {"rules": f"a,b,{OVERLAY_RULE_ID}", "count": "3"}


def test_kde_overlay_rule_repaired_and_removed(monkeypatch):
    from ghelper_linux.desktop.kde import OVERLAY_RULE, OVERLAY_RULE_ID
    rc = RulesRC({"General": {"Order": f"x,{OVERLAY_RULE_ID}"}, "x": {"title": "X"},
                  OVERLAY_RULE_ID: {**OVERLAY_RULE, "layer": "above"}})
    monkeypatch.setattr(subprocess, "run", rc)
    d = KDE()
    assert d.ensure_overlay_rule() is True and rc.ini[OVERLAY_RULE_ID]["layer"] == "popup"
    assert rc.ini["General"] == {"Order": f"x,{OVERLAY_RULE_ID}"}
    assert d.remove_overlay_rule() is True
    assert rc.ini[OVERLAY_RULE_ID] == {} and rc.ini["General"] == {"Order": "x"} and rc.ini["x"] == {"title": "X"}
    assert d.remove_overlay_rule() is False


def test_combo_ignores_wheel_until_clicked():
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication, QComboBox

    from ghelper_linux.ui.theme import Combo
    app = QApplication.instance() or QApplication([])

    def wheel(c):
        e = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120), Qt.NoButton, Qt.NoModifier,
                        Qt.NoScrollPhase, False)
        app.sendEvent(c, e)

    plain, ours = QComboBox(), Combo()
    for c in (plain, ours):
        c.addItems(["Silent", "Balanced", "Turbo"])
        c.setCurrentIndex(1)
        wheel(c)
    assert plain.currentIndex() != 1                      # Qt's own combo moves under a passing scroll
    assert ours.currentIndex() == 1                       # ours doesn't, until it has the focus


def test_kde_reads_the_outputs_once_per_refresh(monkeypatch):
    """kscreen-doctor takes ~27 ms a run, and one refresh of the main window needs its answer five times."""
    f = fake(monkeypatch, kde_table({("kscreen-doctor", "output.eDP-1.mode.2560x1600@60"): ""}))
    d = KDE()
    reads = lambda: f.calls.count(["kscreen-doctor", "-j"])             # noqa: E731
    d.internal(), d.hdr_supported(), d.hdr(), d.internal()
    assert reads() == 1
    d.set_refresh_rate(60)
    d.internal()
    assert reads() == 2                                                 # our own change: read again
    d.prefetch()
    assert reads() == 3                                                 # a refresh always starts with a new read
    monkeypatch.setattr(KDE, "OUTPUTS_TTL_S", 0)
    d.internal()
    assert reads() == 4
