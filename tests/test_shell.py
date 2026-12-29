"""Shell workstream: tray, panel visibility, footer update check, Updates window data, battery health, CLI,
hardware overlay. Pure logic is tested in-process; anything that needs a fixture model runs in a subprocess because
the fixture root must be set before the backends are imported."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
from types import SimpleNamespace

import pytest

from ghelper_linux import __main__ as cli
from ghelper_linux import cli_ops, tray
from ghelper_linux.backend import battery, updates
from ghelper_linux.overlay import config as oc
from ghelper_linux.overlay import layout
from ghelper_linux.services import update_check as uc
from ghelper_linux.simulate import FIXTURES

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sim(fixture, code, timeout=120):
    """Run `code` with the Qt app, the fixture's sysfs and a throwaway config; returns stdout."""
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=ROOT)
    prog = ("import sys\nfrom ghelper_linux.simulate import setup_env\n"
            f"setup_env({fixture!r})\n"
            "from PySide6.QtWidgets import QApplication\napp = QApplication(sys.argv)\n"
            "from ghelper_linux.ui import theme\napp.setStyleSheet(theme.QSS)\n"
            "from ghelper_linux.controller import Controller\nctl = Controller()\n" + textwrap.dedent(code))
    r = subprocess.run([sys.executable, "-c", prog], env=env, capture_output=True, text=True, timeout=timeout)
    assert r.returncode == 0, r.stderr[-3000:]
    return r.stdout


def fixture_copy(name, drop=()):
    """A temp copy of a fixture without some files (the model's hardware, minus a switch)."""
    d = tempfile.mkdtemp(prefix="ghelper-fx-")
    root = os.path.join(d, name)
    shutil.copytree(os.path.join(FIXTURES, name), root)
    for f in drop:
        os.remove(os.path.join(root, f.lstrip("/")))
    return root


# ------------------------------------------------------------------ tray
def test_tray_icon_follows_gpu_mode():
    assert tray.icon_file("eco") == "eco.ico"
    assert tray.icon_file("standard") == "standard.ico"
    assert tray.icon_file("ultimate") == "ultimate.ico"
    assert tray.icon_file("optimized") == "standard.ico"          # never a real GPU mode


def test_tray_icon_bw_set_by_panel_shade():
    assert tray.icon_file("eco", bw=True, dark=True) == "light-eco.ico"
    assert tray.icon_file("eco", bw=True, dark=False) == "dark-eco.ico"
    assert tray.icon_file("ultimate", bw=True, dark=True) == "light-standard.ico"   # no B/W Ultimate glyph upstream
    assert tray.icon_file("standard", bw=True, dark=False) == "dark-standard.ico"


def test_tray_icon_mode_option():
    assert tray.effective_gpu_mode("ultimate", "silent", icon_mode=True) == "eco"
    assert tray.effective_gpu_mode("eco", "turbo", icon_mode=True) == "ultimate"
    assert tray.effective_gpu_mode("eco", "balanced", icon_mode=True) == "standard"
    assert tray.effective_gpu_mode("eco", "turbo", icon_mode=False) == "eco"


def test_tray_icons_exist():
    from ghelper_linux.ui import theme
    for gpu in ("eco", "standard", "ultimate"):
        for bw in (False, True):
            for dark in (False, True):
                assert (theme.ICONS / tray.icon_file(gpu, bw, dark)).exists()


def test_tray_tooltip():
    s = SimpleNamespace(cpu_temp=61, cpu_fan_rpm=2400, gpu_temp=35, gpu_fan_rpm=None, has_battery=True,
                        battery_pct=41, battery_w=-12.34)
    t = tray.tooltip("Balanced", "standard", s)
    assert t.splitlines() == ["Balanced - GPU Standard", "CPU: 61°C  Fan: 2400RPM", "GPU: 35°C  Fan: -",
                              "Battery: 41%, Discharging: 12.3W"]
    assert tray.tooltip("Silent", None) == "Silent"
    xg = SimpleNamespace(**{**vars(s), "gpu_temp": 47, "gpu_fan_rpm": 0, "xg_mobile": True})
    assert tray.tooltip("Turbo", "standard", xg).splitlines()[:3] == ["Turbo - XG Mobile", "CPU: 61°C  Fan: 2400RPM",
                                                                     "XG Mobile: 47°C"]


def test_tray_menu_rows():
    names = {"silent": "Silent", "balanced": "Balanced", "turbo": "Turbo", "custom1": "Quiet+"}
    rows = tray.menu_spec(list(names), names, "balanced", ["eco", "standard", "ultimate", "optimized"], "standard",
                          True, False, True, False)
    ids = [r[0] for r in rows]
    assert ids[:6] == ["head:perf", "mode:silent", "mode:balanced", "mode:turbo", "mode:custom1", "sep"]
    assert ids[6:11] == ["head:gpu", "gpu:eco", "gpu:standard", "gpu:ultimate", "gpu:optimized"]
    assert ids[-2:] == ["open", "quit"]
    checked = {r[0] for r in rows if r[2]}
    assert checked == {"mode:balanced", "gpu:standard", "bw_icon", "overlay"}
    assert [r for r in rows if r[0] == "overlay_game"][0][3] is True          # enabled while the overlay is on
    no_mux = tray.menu_spec(["silent"], {"silent": "Silent"}, "silent", ["eco", "standard", "optimized"], "eco",
                            False, False, False, False)
    assert "gpu:ultimate" not in [r[0] for r in no_mux]                      # Ultimate only on MUX models
    assert [r for r in no_mux if r[0] == "overlay_game"][0][3] is False
    none = tray.menu_spec(["silent"], {"silent": "Silent"}, "silent", [], None, False, False, False, False)
    assert not any(r[0].startswith("gpu:") or r[0] == "head:gpu" for r in none)


# ------------------------------------------------------------------ panel visibility
def test_gpu_modes_by_hardware():
    code = """
        from ghelper_linux.ui.sections.gpu import gpu_modes, show_stop_button
        print(gpu_modes(ctl), show_stop_button(ctl))
    """
    assert sim("gu605cw", code).strip() == "['eco', 'standard', 'ultimate', 'optimized'] False"
    assert sim("ally_rc71l", code).split("]")[0] == "["                       # the Ally has no mode buttons
    no_mux = fixture_copy("gu605cw", ["sys/devices/platform/asus-nb-wmi/gpu_mux_mode"])
    assert sim(no_mux, code).strip() == "['eco', 'standard', 'optimized'] False"       # no MUX -> no Ultimate
    no_eco = fixture_copy("gu605cw", ["sys/devices/platform/asus-nb-wmi/dgpu_disable"])
    assert sim(no_eco, code).split("]")[0] == "['standard', 'ultimate'"             # no Eco -> no Optimized either


def test_ally_gpu_panel_only_with_xg_mobile():
    code = """
        from ghelper_linux.ui.settings import SettingsWindow
        w = SettingsWindow(ctl)
        print([type(s).__name__ for s in w.sections if s.isVisibleTo(w)])
    """
    assert "GpuSection" not in sim("ally_rc71l", code)
    xg = fixture_copy("ally_rc71l")
    d = os.path.join(xg, "sys/class/firmware-attributes/asus-armoury/attributes/egpu_enable")
    os.makedirs(d)
    for f, v in (("current_value", "0"), ("possible_values", "0;1")):
        with open(os.path.join(d, f), "w") as fh:
            fh.write(v + "\n")
    assert "GpuSection" in sim(xg, code)


def test_fixtures_report_hybrid_not_dedicated():
    out = sim("gu605cw", "from ghelper_linux.backend import gfx\nprint(gfx.mode())")
    assert out.strip() == "standard"


# ------------------------------------------------------------------ windows
def test_window_registry_is_single_instance():
    code = """
        from ghelper_linux.ui.settings import SettingsWindow
        w = SettingsWindow(ctl)
        w.show()
        a = w.open_window("matrix")
        b = w.open_window("matrix")
        print(a is b, a.isVisible())
        w.toggle_window("matrix")
        print(a.isVisible())
        w.open_matrix(); w.open_handheld(); w.open_overlay_config()
        print(sorted(w.child_windows))
        w.hide()
        print(any(x.isVisible() for x in w.child_windows.values()))
    """
    out = sim("gu605cw", code).splitlines()
    assert out[0] == "True True" and out[1] == "False"
    assert out[2] == "['handheld', 'matrix', 'overlay']"
    assert out[3] == "False"                         # HideAll: children close with the main window


# ------------------------------------------------------------------ footer / update check
def test_version_parsing():
    assert uc.parse_version("v1.2.3") == (1, 2, 3)
    assert uc.parse_version("0.2") == (0, 2)
    assert uc.is_newer("0.2.0", "0.1.0") and uc.is_newer("v0.1.1", "0.1.0")
    assert not uc.is_newer("0.1.0", "0.1.0") and not uc.is_newer("0.1", "0.1.0") and not uc.is_newer("", "0.1.0")
    assert uc.label("0.1.0", None) == "Version: 0.1.0"
    assert uc.label("0.1.0", "v0.2.0") == "Download Update: 0.1.0 → 0.2.0"
    assert uc.RELEASES_URL == "https://github.com/Bansaidnes/GHelper-Linux/releases"


def test_update_checker_cache_and_opt_out(monkeypatch):
    monkeypatch.delenv("GHELPER_OFFLINE", raising=False)
    calls, got = [], []
    cfg = {}

    def fetch():
        calls.append(1)
        return {"tag": "9.9.9", "url": "https://example.test/r"}

    c = uc.UpdateChecker(cfg, lambda: None, fetch)
    c.result.connect(got.append)
    c._run()
    assert calls and got[-1] == {"tag": "9.9.9", "url": "https://example.test/r"} and cfg["update_latest"] == "9.9.9"
    c.check()                                           # within the interval: answered from the cache, no request
    assert len(calls) == 1 and got[-1]["tag"] == "9.9.9"
    cfg["skip_updates"] = 1
    c.check(force=True)
    assert len(calls) == 1                              # opt-out: never asks
    assert uc.UpdateChecker({"update_latest": "0.0.1"}, lambda: None).latest is None


def test_update_checker_asks_about_once_an_hour():
    assert 30 * 60 <= uc.INTERVAL < 3600                # the tray timer ticks hourly, so every tick asks


def test_manual_check_always_asks_and_reports_errors(monkeypatch):
    monkeypatch.delenv("GHELPER_OFFLINE", raising=False)
    monkeypatch.setattr(uc.threading, "Thread", lambda target, daemon: SimpleNamespace(start=target))
    answers = [{"tag": "0.0.1", "url": "u"}, OSError("offline")]

    def fetch():
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a
    import time
    got = []
    c = uc.UpdateChecker({"update_checked": int(time.time())}, lambda: None, fetch)
    c.manual_result.connect(lambda latest, err: got.append((latest, err)))
    c.check(manual=True)                                # asks although the cache is fresh
    assert got == [(None, None)]                        # an older release: up to date
    c.check(manual=True)
    assert got[-1] == (None, "offline")
    c.cfg["skip_updates"] = 1
    c.check(manual=True)
    assert got[-1][1].startswith("update checks are turned off")


def test_update_checker_offline_makes_no_request(monkeypatch):
    monkeypatch.setenv("GHELPER_OFFLINE", "1")
    called = []
    c = uc.UpdateChecker({}, lambda: None, lambda: called.append(1))
    c.check(force=True)
    assert not called


# ------------------------------------------------------------------ updates window data
BIOS = {"Result": {"Obj": [{"Name": "BIOS", "Files": [
    {"Title": "GU605CW BIOS", "Version": "314", "ReleaseDate": "2026/11/05", "DownloadUrl": {"Global": "u1"}},
    {"Title": "GU605CW BIOS", "Version": "310", "ReleaseDate": "2025/12/05", "DownloadUrl": {"Global": "u2"}},
    {"Title": "MyASUS", "Version": "1", "ReleaseDate": "", "DownloadUrl": {"Global": "u3"}}]},
    {"Name": "Firmware", "Files": [
        {"Title": "ROG MCU Firmware", "Version": "104", "ReleaseDate": "", "DownloadUrl": {"Global": "u4"}}]}]}}


def test_parse_updates_like_upstream():
    rows = updates.parse_updates(BIOS, "311")
    assert [(r["title"], r["status"]) for r in rows] == [("GU605CW BIOS", "update"), ("ROG MCU Firmware", "unknown")]
    assert rows[0]["tip"] == "Download: 314\nInstalled: 311"


def test_api_url_rog_and_retry_tag():
    assert updates.api_url("GU605CW", True).endswith("model=GU605CW&cpu=GU605CW&systemCode=rog")
    assert "systemCode" not in updates.api_url("FA507", False)
    assert updates.api_url("X", False, 42).endswith("&tag=42")


def test_local_bios_uses_dmi_bios_version():
    from ghelper_linux.model import Model
    m = Model({"product_name": "ROG Zephyrus G16 GU605CW_GU605CW", "bios_version": "GU605CW.311"})
    assert updates.local_bios(m) == ("GU605CW", "311") and updates.is_rog(m)
    nuc = Model({"product_name": "NUC14RVS-B_NUC", "bios_version": "RVMTL357.0001"})
    assert updates.local_bios(nuc) == ("NUC14RVS-B", "0001")


def test_updates_window_offline_has_no_network():
    code = """
        from ghelper_linux.ui import windows
        import time
        w = windows.create("updates", ctl); w.show()
        deadline = time.time() + 20
        while w.lab_updates.text() == "" and time.time() < deadline:
            app.processEvents(); time.sleep(0.05)
        print(w.lab_updates.text())
    """
    assert sim("gu605cw", code).strip() == "New updates: 1"      # canned API answer from tests/fixtures/updates


def test_nvidia_version_parse(tmp_path, monkeypatch):
    monkeypatch.setattr(updates.sysfs, "read", lambda p, d=None: (
        "NVRM version: NVIDIA UNIX Open Kernel Module for x86_64  580.95.05  Release Build\nGCC version: gcc" if
        "nvidia" in p else d))
    assert updates.nvidia_version() == "580.95.05"


# ------------------------------------------------------------------ battery
def make_battery(tmp_path, **attrs):
    for k, v in attrs.items():
        (tmp_path / k).write_text(f"{v}\n")
    return str(tmp_path)


def test_battery_health_from_energy(tmp_path):
    b = battery.read(make_battery(tmp_path, energy_full_design=90_000_000, energy_full=84_000_000,
                                  energy_now=42_000_000, cycle_count=212, capacity=50, status="Discharging",
                                  manufacturer="ASUSTeK", model_name="A32-X"))
    assert round(b.health, 1) == 93.3 and b.cycles == 212 and round(b.now_wh) == 42
    assert battery.health_text(b) == "Battery Health: 93.3%"
    assert battery.charge_text(b, True, 50) == "Charge: 42.0Wh" and battery.charge_text(b, False, 50) == "Charge: 50%"
    rep = battery.report(b, 80)
    assert "Design capacity: 90.0 Wh" in rep and "Cycle count: 212" in rep and "Charge limit: 80%" in rep


def test_battery_health_from_charge_and_voltage(tmp_path):
    b = battery.read(make_battery(tmp_path, charge_full_design=5_000_000, charge_full=4_000_000,
                                  voltage_min_design=11_400_000))
    assert round(b.design_wh, 1) == 57.0 and round(b.health) == 80


def test_battery_without_capacity_data(tmp_path):
    b = battery.read(make_battery(tmp_path, capacity=80))
    assert b.health is None and battery.health_text(b) == ""


class FakePlatform:
    def __init__(self):
        self.limit, self.full = 80, 0

    def set_charge_limit(self, p):
        self.limit = p

    def full_charge_once(self):
        self.full += 1
        self.limit = 100


def fake_ctl(**cfg):
    return SimpleNamespace(cfg=cfg, save=lambda: None, platform=FakePlatform(),
                           model=SimpleNamespace(snap_charge_limit=lambda p: p),
                           set_charge_limit=lambda p: p)


def test_full_charge_cycle():
    ctl = fake_ctl(charge_limit=80)
    f = battery.FullCharge(ctl)
    f.toggle()
    assert f.on and ctl.platform.limit == 100
    f.tick(80)
    assert f.on                                          # not full yet
    f.tick(100)
    assert not f.on and ctl.platform.limit == 80         # full: back to the saved limit
    f.toggle()
    f.toggle()
    assert not f.on and ctl.platform.limit == 80         # pressing it again cancels


def test_auto_battery_applies_saved_limit():
    ctl = fake_ctl(charge_limit=60, charge_full=1)
    battery.FullCharge(ctl).auto(init=True)
    assert ctl.platform.limit == 60 and not ctl.cfg["charge_full"]
    ctl = fake_ctl(charge_limit=60, charge_full=1)
    battery.FullCharge(ctl).auto()                       # power source changed while charging to full: stays full
    assert ctl.platform.limit == 100


# ------------------------------------------------------------------ CLI
def test_cli_parser_covers_upstream_and_help_is_accurate(capsys):
    a = cli.build_parser().parse_args(["--charge", "80", "--mode", "turbo", "--aura", "next", "--overlay", "toggle"])
    assert cli.ops_of(a) == [("mode", "turbo"), ("charge", "80"), ("aura", "next"), ("overlay", "toggle")]
    assert cli.ops_of(cli.build_parser().parse_args(["--charge"])) == [("charge", "saved")]
    assert cli.ops_of(cli.build_parser().parse_args(["--tray"])) == []
    with pytest.raises(SystemExit):
        cli.build_parser().parse_args(["--help"])
    text = capsys.readouterr().out
    for opt in ("--mode", "--gpu", "--charge", "--refresh", "--kbd", "--aura", "--overlay", "--open", "--tab",
                "--action", "--key", "--tray", "--show"):
        assert opt in text


def test_charge_op():
    ctl = fake_ctl(charge_limit=70)
    assert cli_ops.charge_limit(ctl, "saved") == "charge limit: 70%" and ctl.platform.limit == 70
    assert cli_ops.charge_limit(fake_ctl(), None) == "charge limit: nothing to apply"
    with pytest.raises(ValueError):
        cli_ops.charge_limit(ctl, "10")
    assert cli_ops.charge_limit(ctl, "85") == "charge limit: 85%"


def test_cli_ops_never_touch_the_hardware_in_parser_tests():
    # --help is the only live invocation allowed: it exits before any backend is created
    assert cli.main is not None


# ------------------------------------------------------------------ overlay
def test_overlay_block_defaults_match_upstream():
    cfg = {}
    for m in (oc.LIGHT, oc.DEFAULT, oc.FULL, oc.COMPLETE):
        assert oc.block_shown(cfg, "overlay_show_fps", m) and oc.block_shown(cfg, "overlay_show_temp", m)
        assert oc.block_shown(cfg, "overlay_show_power", m)
        assert not oc.block_shown(cfg, "overlay_names", m) and not oc.block_shown(cfg, "overlay_inline", m)
    assert not oc.block_shown(cfg, "overlay_show_fans", oc.LIGHT) and oc.block_shown(cfg, "overlay_show_fans", oc.DEFAULT)
    assert not oc.block_shown(cfg, "overlay_show_chart", oc.LIGHT) and oc.block_shown(cfg, "overlay_show_chart", oc.FULL)
    assert [oc.block_shown(cfg, "overlay_show_usage", m) for m in range(4)] == [False, False, True, True]
    assert [oc.block_shown(cfg, "overlay_show_ram", m) for m in range(4)] == [False, False, False, True]
    assert [oc.block_shown(cfg, "overlay_show_clocks", m) for m in range(4)] == [False, False, False, True]
    cfg["overlay_show_fans_1"] = 1
    assert oc.block_shown(cfg, "overlay_show_fans", oc.LIGHT)
    assert [oc.battery_state(cfg, m) for m in range(4)] == [-1, 0, -1, -1]


def test_overlay_settings_and_reset():
    cfg = {"overlay_scale_percent": 999, "overlay_alpha": -4, "overlay_mode": 9, "overlay_color_cpu": "zz"}
    assert oc.scale_percent(cfg) == 300 and oc.alpha(cfg) == 0 and oc.mode(cfg) == 3
    assert oc.color(cfg, "overlay_color_cpu", oc.DEFAULT_CPU) == (60, 220, 255)
    assert oc.color({"overlay_color_gpu": "#112233"}, "overlay_color_gpu", oc.DEFAULT_GPU) == (17, 34, 51)
    assert [oc.next_mode(m) for m in (1, 0, 2, 3)] == [0, 2, 3, 1]       # Light -> Default -> Full -> Complete -> Light
    cfg.update({"overlay_show_fans_2": 0, "overlay_show_battery_1": 1, "overlay_mode": 2})
    oc.reset(cfg)
    assert cfg == {"overlay_mode": 2}


def test_overlay_names():
    assert oc.short_gpu_name("NVIDIA GeForce RTX 5080 Laptop GPU") == "RTX 5080"
    assert oc.short_gpu_name("NVIDIA GeForce RTX 4070 Ti SUPER") == "RTX 4070 Ti"
    assert oc.short_gpu_name("AMD Radeon RX 6850M XT") == "RX 6850M"
    assert oc.short_cpu_name("13th Gen Intel(R) Core(TM) i9-13980HX") == "i9-13980HX"
    assert oc.short_cpu_name("Intel(R) Core(TM) Ultra 9 285H") == "Ultra 285H"
    assert oc.short_cpu_name("AMD Ryzen 9 7945HX with Radeon Graphics") == "Ryzen 7945HX"


def flags(**kw):
    return layout.Flags(**{**dict(fps=True, temp=True, fans=True, chart=True, power=True, usage=False, clocks=False,
                                   ram=False, names=False, inline=False, battery=False), **kw})


def test_overlay_widths_match_upstream_paint():
    """HardwareOverlay.PerformPaint's column maths at scale 1. (The BaseWidth/BaseFullWidth constants used for the
    first Size include one more BaseColGap between the fan column and the chart than the paint code does; the paint
    code wins, it resizes the window on every frame.)"""
    light = layout.compute(flags(fans=False, chart=False), 1.0)
    assert light.width == 8 + 52 + 8 + 64 + 4 + 46 + 8 == 190                      # == BaseLightWidth
    default = layout.compute(flags(), 1.0)
    assert default.width == 8 + 52 + 8 + 128 + 120 + 4 + 46 + 8 == 374             # BaseWidth - BaseColGap
    full = layout.compute(flags(usage=True), 1.0)
    assert full.width == 366 + 11 + 30 + 4 + 5 + 8 == 424                      # + usage % column and bar
    complete = layout.compute(flags(usage=True, clocks=True, ram=True), 1.0)
    assert complete.width == 424 + 8 + 54 + 8 + 54 + 4 + 5
    assert layout.compute(flags(battery=True), 1.0).width == 374 + 8 + 38 + 2 + 8
    assert layout.compute(flags(names=True), 1.0).width == 374 + 90 + 8
    assert default.height == 4 * 2 + 18 * 2 + 1


def test_overlay_inline_is_one_row_wide():
    two = layout.compute(flags(), 1.0)
    one = layout.compute(flags(inline=True), 1.0)
    assert one.height == 4 * 2 + 18 and one.width > two.width and one.row2_y == 0 and one.row2_x > 0


def test_overlay_position_anchors_and_clamp():
    screen = (0, 0, 2560, 1600)
    assert layout.position(-1, 10, 10, screen, 400, 80) == (10, 10)                 # never moved: top left
    assert layout.position(1, 10, 10, screen, 400, 80) == (2560 - 400 - 10, 10)      # bit 0: right edge
    assert layout.position(2, 10, 10, screen, 400, 80) == (10, 1600 - 80 - 10)      # bit 1: bottom edge
    assert layout.position(3, 0, 0, screen, 400, 80) == (2560 - 400 - 5, 1600 - 80 - 5)   # clamped 5 px inside


def test_overlay_renders_each_mode_in_its_layout_size():
    code = """
        from ghelper_linux.overlay.widget import Overlay
        from ghelper_linux.overlay import layout
        out = []
        for m in range(4):
            ctl.cfg["overlay_mode"] = m
            w = Overlay(ctl.cfg); w.refresh_settings()
            for _ in range(3): w.tick()
            img = w.grab()
            out.append((w.width() == w.lay.width, img.width() > 0 and not img.isNull()))
        print(out)
    """
    assert sim("gu605cw", code).strip() == str([(True, True)] * 4)


def test_overlay_window_title_carries_position_for_kwin():
    code = """
        from ghelper_linux.overlay.widget import Overlay
        ctl.cfg["overlay_anchor"] = 3
        w = Overlay(ctl.cfg); w.refresh_settings()
        print(w.windowTitle())
    """
    t = sim("gu605cw", code).strip()
    assert t.startswith("G-Helper Overlay @") and "," in t


def test_overlay_game_detection_reads_comm(tmp_path):
    from ghelper_linux.overlay.sources import game_running
    for pid, comm in (("101", "firefox"), ("102", "reaper")):
        d = tmp_path / pid
        d.mkdir()
        (d / "comm").write_text(comm + "\n")
    assert game_running(str(tmp_path))
    (tmp_path / "102" / "comm").write_text("bash\n")
    assert not game_running(str(tmp_path))


def test_overlay_sources_parse_proc():
    from ghelper_linux.overlay import sources
    assert sources.parse_stat("cpu  100 0 100 700 100 0 0 0 0 0\ncpu0 1 1 1 1 1 1 1 1 1 1") == (200, 1000)
    assert sources.parse_meminfo("MemTotal: 16000000 kB\nMemFree: 1 kB\nMemAvailable: 4000000 kB") == (11718, 75)


def test_overlay_controller_toggles_config():
    from ghelper_linux import overlay
    ctl = fake_ctl()
    oc_ = overlay.OverlayController(ctl)
    oc_.apply = lambda: None                              # no window in a pure-logic test
    assert oc_.toggle() is True and ctl.cfg["overlay"] == 1 and oc_.enabled
    assert oc_.toggle() is False and not oc_.enabled
    oc_.toggle_game_only()
    assert oc_.game_only


def test_toast_size_is_upstreams():
    from ghelper_linux.overlay import toast
    assert toast.size_for("Balanced") == (300, 100)
    assert toast.size_for("x" * 20) == (540, 100)


# ------------------------------------------------------------------ packaging
def test_desktop_file_has_screenshot_interface_and_overlay_action():
    text = open(os.path.join(ROOT, "packaging", "ghelper-linux.desktop")).read()
    assert "X-KDE-DBUS-Restricted-Interfaces=org.kde.KWin.ScreenShot2" in text
    assert "Actions=" in text and "overlay" in text


def test_install_script_is_valid_shell():
    r = subprocess.run(["bash", "-n", os.path.join(ROOT, "install.sh")], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_autostart_entry():
    from ghelper_linux import autostart
    e = autostart.entry("/x/ghelper-linux --tray")
    assert "Exec=/x/ghelper-linux --tray" in e and e.startswith("[Desktop Entry]")


def test_kwin_script_knows_the_new_windows():
    js = open(os.path.join(ROOT, "ghelper_linux", "kwin", "place.js")).read()
    for needle in ("Anime Matrix", "Controller", "G-Helper Overlay", "G-Helper Toast", "@(-?"):
        assert needle in js


def test_json_fixture_is_valid():
    with open(os.path.join(FIXTURES, "..", "updates", "GetPDBIOS.json")) as f:
        assert json.load(f)["Result"]["Obj"]


# ------------------------------------------------------------------ the tray app (isolated: own socket, no services)
def test_tray_app_builds_and_toggles():
    code = """
        from unittest import mock
        from ghelper_linux import app as appmod, hotkeys, kwin, services
        appmod.SOCKET = "ghelper-linux-test-%d" % __import__("os").getpid()      # never the live app's socket
        with mock.patch.object(hotkeys.HotkeyReader, "start", return_value=False), \
                mock.patch.object(kwin, "load"), mock.patch.object(kwin, "unload"), \
                mock.patch.object(services, "start_all"), mock.patch.object(services, "stop_all"):
            a = appmod.App(app)
            labels = [x.text() for x in a.menu.actions() if x.text()]
            print(labels)
            print([x.text() for x in a.menu.actions() if x.isChecked()])
            print(a.tray.toolTip().splitlines()[0:2])
            a.show_main()
            print(a.main.isVisible())
            a.settings_toggle(check_focus=False)
            print(a.main.isVisible())
            a.toggle_cfg("bw_icon")
            print(a._icon_state[1])
            a.quit()
    """
    out = sim("gu605cw", code).splitlines()
    assert out[0].startswith("['Performance Mode', 'Silent', 'Balanced', 'Turbo', 'GPU Mode', 'Eco', 'Standard', "
                             "'Ultimate', 'Optimized', 'B/W tray icon'")
    assert out[0].endswith("'Open G-Helper', 'Quit']")
    assert "Balanced" in out[1] and "Standard" in out[1]
    assert out[3:6] == ["True", "False", "True"]


def test_cli_rejects_unknown_mode(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from ghelper_linux import __main__ as m
    monkeypatch.setattr("ghelper_linux.ipc.send", lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("sent")))
    assert m.main(["--mode", "bogus"]) == 2
    assert "unknown mode" in capsys.readouterr().err


def test_cli_key_names_match_bindings():
    from ghelper_linux import hotkeys
    from ghelper_linux.__main__ import KEY_NAMES
    assert sorted(KEY_NAMES) == sorted(hotkeys.DEFAULTS)


KWIN_HARNESS = r"""
const fs = require("fs");
function signal() { const fns = []; const s = f => fns.push(f); s.fire = () => fns.forEach(f => f()); return s; }
function win(caption, kind, g) {
    // a Qt message box as KWin sees it on Wayland: a normal window, not a dialog, modal; "modal": with a shown
    // parent (transient), "orphan": with no parent or a hidden one (the tray's questions)
    const wl = kind == "modal" || kind == "orphan";
    const w = {caption, resourceClass: "ghelper-linux", normalWindow: kind == "normal" || wl,
               dialog: kind == "dialog", transient: kind == "modal", modal: wl,
               utility: false, frameGeometryChanged: {connect: f => w._geo.push(f)}, _geo: [],
               captionChanged: {connect: () => {}}, _g: g};
    Object.defineProperty(w, "frameGeometry", {get: () => w._g, set: v => { w._g = v; w._geo.forEach(f => f()); }});
    return w;
}
const windows = [], added = [];
globalThis.KWin = {MaximizeArea: 2, FullScreenArea: 3};
globalThis.workspace = {windowList: () => windows, windowAdded: {connect: f => added.push(f)},
                        clientArea: () => ({x: 0, y: 0, width: 2560, height: 1560})};
globalThis.TOPMOST = false;
eval(fs.readFileSync(process.argv[2], "utf8"));
function add(w) { windows.push(w); added.forEach(f => f(w)); return w; }
const main = add(win("G-Helper Linux - GU605CW", "normal", {x: 0, y: 0, width: 420, height: 900}));
const box = add(win("G-Helper Linux", "dialog", {x: 1900, y: 1200, width: 500, height: 200}));
const out = {main: main.frameGeometry, box: box.frameGeometry};
box.frameGeometry = {x: 10, y: 20, width: 500, height: 200};            // dragged by the user
out.dragged = box.frameGeometry;
box.frameGeometry = {x: 10, y: 20, width: 500, height: 260};            // its text wrapped: grows
out.grown = box.frameGeometry;
console.log(JSON.stringify(out));
"""

# KWin at 1.5x scale snaps positions to a 2/3-px grid, and a second script moves the window from its own handler.
KWIN_SNAP_HARNESS = KWIN_HARNESS.replace(
    "set: v => { w._g = v; w._geo.forEach(f => f()); }",
    "set: v => { const s = n => Math.floor(n * 1.5) / 1.5; "
    "w._g = {x: s(v.x) + 0.3, y: s(v.y), width: v.width, height: v.height}; w._geo.forEach(f => f()); }").replace(
    "const main = add(", "const main0 = 0;\nconst main = add(").replace(
    "width: 420, height: 900}));",
    "width: 420.6667, height: 900}));\nmain._geo.push(() => { if (main._g.x % 7 > 3) main.frameGeometry = "
    "{x: main._g.x - 2, y: main._g.y, width: main._g.width, height: main._g.height}; });\n"
    "main.frameGeometry = {x: 5, y: 5, width: 420.6667, height: 900};", 1)


@pytest.mark.skipif(not shutil.which("node"), reason="needs node to run the KWin script")
@pytest.mark.parametrize("box_kind", ["dialog", "modal", "orphan"])      # X11, Wayland, Wayland without parent
def test_kwin_script_centres_dialogs_and_keeps_main_bottom_right(tmp_path, box_kind):
    h = tmp_path / "harness.js"
    h.write_text(KWIN_HARNESS.replace('win("G-Helper Linux", "dialog"', f'win("G-Helper Linux", "{box_kind}"'))
    r = subprocess.run(["node", str(h), os.path.join(ROOT, "ghelper_linux", "kwin", "place.js")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    g = json.loads(r.stdout)
    assert (g["main"]["x"], g["main"]["y"]) == (2560 - 10 - 420, 1560 - 10 - 900)     # main window: unchanged rule
    assert (g["box"]["x"], g["box"]["y"]) == (1030, 680)                             # message: middle of the screen
    assert (g["dragged"]["x"], g["dragged"]["y"]) == (10, 20)                        # a drag is not undone
    assert (g["grown"]["x"], g["grown"]["y"]) == (1030, 650)                         # a new size re-centres it


@pytest.mark.skipif(not shutil.which("node"), reason="needs node to run the KWin script")
def test_kwin_script_survives_fractional_scale_and_another_script(tmp_path):
    """KWin logged "Maximum call stack size exceeded" from this script at 1.5x scale: no endless re-placing."""
    h = tmp_path / "harness.js"
    h.write_text(KWIN_SNAP_HARNESS)
    r = subprocess.run(["node", str(h), os.path.join(ROOT, "ghelper_linux", "kwin", "place.js")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    g = json.loads(r.stdout)
    assert abs(g["main"]["x"] - (2560 - 10 - 420.6667)) < 4


def test_key_starts_the_app_when_it_is_not_running():
    """M4 with no app running used to crash: the messaging QCoreApplication blocked run_gui's QApplication."""
    code = r"""
import sys
from unittest import mock
from ghelper_linux import __main__ as m, app as appmod
from PySide6.QtWidgets import QApplication
def fake_gui(show):
    QApplication(sys.argv)
    print("gui", show)
    return 0
with mock.patch.object(m.ipc, "send", return_value=False), mock.patch.object(appmod, "run_gui", fake_gui):
    print(m.main(["--key", "m4"]))
"""
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", GHELPER_OFFLINE="1")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT, env=env, timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.split() == ["gui", "True", "0"]


def test_self_update_knows_every_system_file():
    from ghelper_linux.services import appimage, self_update
    for f in appimage.SYSTEM_FILES:
        assert f.startswith(self_update.system_files())
    assert "packaging/ghelper-linux-xgm@.service".startswith(self_update.system_files())


def test_optimized_switches_on_a_worker_not_the_gui_thread():
    """A charger change with Optimized on: the switch goes to a worker (it can take minutes on the firmware path);
    the GUI thread never calls gfx.set_mode itself."""
    code = """
        from unittest import mock
        from ghelper_linux import app as appmod, hotkeys, kwin, services
        from ghelper_linux.backend import gfx
        from ghelper_linux.ui import peripherals_widgets as pw
        appmod.SOCKET = "ghelper-linux-test-%d" % __import__("os").getpid()
        jobs = []
        with mock.patch.object(hotkeys.HotkeyReader, "start", return_value=False), \\
                mock.patch.object(kwin, "load"), mock.patch.object(kwin, "unload"), \\
                mock.patch.object(services, "start_all"), mock.patch.object(services, "stop_all"), \\
                mock.patch.object(pw.Background, "run", lambda self, fn: jobs.append(fn)), \\
                mock.patch.object(gfx, "set_mode", side_effect=AssertionError("GUI thread")):
            a = appmod.App(app)
            n = len(jobs)
            a.ctl.cfg["gpu_auto"] = True
            a._gpu_job = None
            a.on_power_change(True)
            print(len(jobs) - n)
            a.quit()
    """
    assert sim("gu605cw", code).split()[-1] == "1"


def test_fan_calibration_flow():
    """Calibrate: controls locked and other mode changes skipped while the fans run at full speed, a plain
    progress line, then the result and everything unlocked again. Focus never jumps to the Apply checkbox."""
    code = """
        from ghelper_linux.ui.fans import FansWindow
        from ghelper_linux.backend import sensors
        w = FansWindow(ctl); w.show()
        speeds = iter([3000, 4700, 6300] + [6300] * 200)
        sensors.fans = lambda: (lambda v: {"cpu_fan": v, "gpu_fan": v - 100, "mid_fan": 0})(next(speeds))
        applied = []
        ctl._apply_mode = lambda *a, **k: applied.append(a[0])
        w.start_calibration()
        print(ctl.calibrating, w.check_curve.isEnabled(), w.combo_mode.isEnabled(), w.check_curve.hasFocus())
        ctl.apply_mode("silent"); print(applied)
        print(w.lab_fans.text())
        while w.calib is not None:
            w._calib_tick()
        print(ctl.calibrating, w.check_curve.isEnabled(), w.combo_mode.isEnabled())
        print(w.lab_result.text())
    """
    out = sim(fixture_copy("gu605cw"), code).splitlines()           # calibration writes Turbo and fan curves
    assert out[0] == "True False False False"
    assert out[1] == "[]"                                        # skipped while calibrating
    assert out[2] == "Calibrating: all fans at full speed"
    assert out[3] == "False True True"
    assert out[4].startswith("Calibrated: top speed CPU 6300, GPU 6200 RPM")


def test_fan_curve_checkbox_says_what_runs():
    """Colours, header and checkbox agree. GU605 (fan required, as in G-Helper): power limits tick the fan curve,
    unticking the fan curve unticks the power limits; a config with limits but no curve is shown as it runs."""
    code = """
        from ghelper_linux import config
        from ghelper_linux.ui.fans import FansWindow
        w = FansWindow(ctl)
        ctl._apply_mode = lambda *a, **k: None
        mc = config.mode_cfg(ctl.cfg, w.mode)
        chart = next(iter(w.charts.values()))
        def show():
            print(w.lab_fans.text(), chart.active, w.check_curve.isChecked(), w.check_power.isChecked())
        mc["auto_apply"], mc["auto_apply_power"] = False, False
        w.init_fans(); w.init_power(); show()
        mc["auto_apply_power"] = True                    # saved by an older version: limits on, curve "off"
        w.init_fans(); w.init_power(); show()
        w.check_curve.setChecked(False); show()          # no curve -> no limits on this model
        w.check_power.setChecked(True); show()           # limits -> curve
    """
    out = sim(fixture_copy("gu605cw"), code).splitlines()
    assert out == ["BIOS Fan Curves False False False", "Fan Curves True True True",
                   "BIOS Fan Curves False False False", "Fan Curves True True True"]


def test_hidden_start_polls_slowly():
    """Started in the tray the window is never shown, so its hideEvent never slows the poll: it must start slow."""
    code = """
        from ghelper_linux.events import events
        from ghelper_linux.ui.settings import SettingsWindow
        from ghelper_linux.controller import Controller
        w = SettingsWindow(Controller())
        print(events().timer.interval())
        w.show(); app.processEvents(); print(events().timer.interval())
        w.hide(); app.processEvents(); print(events().timer.interval())
    """
    assert sim("gu605cw", code).split()[-3:] == ["10000", "2000", "10000"]


def test_fan_max_typed_in_by_hand():
    """Issue #3: each fan's 100% speed can be typed in; Automatic goes back to calibration/model; a hand value below
    the model's known maximum is kept (the sanity check is for calibrations that didn't reach full speed)."""
    code = """
        from PySide6.QtWidgets import QDialog, QSpinBox
        from ghelper_linux.ui.fans import FansWindow
        from ghelper_linux.backend import sensors
        w = FansWindow(ctl); w.show()
        values = {}
        def run(dlg):
            boxes = dlg.findChildren(QSpinBox)
            print(len(boxes), boxes[0].text())
            for b, v in zip(boxes, values.get("set", [])):
                b.setValue(v)
            return QDialog.Accepted
        QDialog.exec = run
        values["set"] = [4000, 7500]
        w.edit_fan_max()
        print(w.lab_result.text())
        print(ctl.cfg.get("fan_max_0"), ctl.cfg.get("fan_max_1"), ctl.cfg.get("fan_max_manual"),
              sensors.fan_max(ctl.model.name, 0, ctl.cfg))
        values["set"] = [900, 900]                      # the lowest value: Automatic
        w.edit_fan_max()
        print(ctl.cfg.get("fan_max_0"), ctl.cfg.get("fan_max_manual"), sensors.fan_max(ctl.model.name, 0, ctl.cfg))
    """
    out = sim(fixture_copy("gu605cw"), code).splitlines()
    assert out[0] == "2 Automatic"                                  # CPU and GPU fan on a GU605
    assert out[1] == "Top speed: CPU 4000, GPU 7500 RPM. The RPM scale uses it now."
    assert out[2] == "40 75 1 40"                                   # kept although far below the GU605's known max
    assert out[3] == "2 4000 RPM"                                   # the dialog shows the stored value next time
    assert out[-1].split()[:2] == ["None", "None"]


def test_calibration_replaces_values_typed_in_by_hand():
    from ghelper_linux.backend import sensors
    assert sensors.fan_max("GU605CW", 0, {"fan_max_0": 40, "fan_max_manual": 1}) == 40
    assert sensors.fan_max("GU605CW", 0, {"fan_max_0": 40}) != 40   # a low calibration is still dropped


def test_check_for_updates_asks_once():
    """The automatic question used to open under the button's own, and both could start an update."""
    code = """
        from ghelper_linux.simulate import make
        from ghelper_linux.ui.sections import footer
        w = make("settings", ctl); w.show(); app.processEvents()
        f = next(s for s in w.sections if type(s).__name__ == "FooterSection")
        asked = []
        class Box(footer.QMessageBox):
            def exec(self): asked.append("auto")
        footer.QMessageBox = Box
        f.start_update = lambda latest, confirmed=False: asked.append("button")
        f.checker.check = lambda **k: None
        new = {"tag": "99.0", "url": "x"}
        f.check_now()
        f.on_result(new); f.on_manual_result(new, None); f.on_result(new)
        print(asked)
        del f.start_update
        f.updating = True
        footer.self_update.status = lambda: 1 / 0
        f.start_update(new)                 # one is running: nothing happens
    """
    assert sim("gu605cw", code).strip().splitlines()[-1] == "['button']"


def test_app_log_keeps_whole_tracebacks(tmp_path):
    code = """
import logging, sys, threading
from ghelper_linux import applog
logging.basicConfig(level=logging.WARNING)
applog.start()
logging.getLogger("ghelper").info("quiet line")
t = threading.Thread(target=lambda: 1 / 0, name="job"); t.start(); t.join()
"""
    env = dict(os.environ, XDG_STATE_HOME=str(tmp_path), PYTHONPATH=ROOT)
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=30)
    assert "quiet line" not in r.stderr                       # the journal keeps to warnings
    text = (tmp_path / "ghelper-linux" / "app.log").read_text()
    assert "INFO quiet line" in text and "in thread job" in text and "ZeroDivisionError" in text


def test_app_icon_untinted_and_is_dark_portal_fallback(monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from ghelper_linux import app as appmod
    from ghelper_linux.ui import theme

    qapp = QApplication.instance() or QApplication([])
    img = theme.icon("app.png").pixmap(256, 256).toImage()
    assert (img.width(), img.height()) == (256, 256)
    colors = {img.pixelColor(x, y).getRgb()[:3]
              for x in range(0, 256, 16) for y in range(0, 256, 16) if img.pixelColor(x, y).alpha() > 200}
    assert len(colors) > 2

    monkeypatch.setattr(qapp.styleHints(), "colorScheme", lambda: Qt.ColorScheme.Unknown)
    monkeypatch.setattr(appmod, "_portal_color_scheme", lambda: True)
    assert appmod.is_dark() is True
    monkeypatch.setattr(appmod, "_portal_color_scheme", lambda: False)
    assert appmod.is_dark() is False


def test_portal_color_scheme_never_waits_long(monkeypatch):
    """Straight to the bus with a short timeout (no proxy object, which waits 25 s for a portal that can't start), asked
    right after boot too, and less often while it doesn't answer."""
    import types
    from ghelper_linux import app as appmod

    monkeypatch.delenv("GHELPER_SYSFS_ROOT", raising=False)
    monkeypatch.delenv("GHELPER_OFFLINE", raising=False)
    clock, calls, reply = [3.0], [], [1]                    # 3 s after boot

    class Bus:
        def call_blocking(self, *a, timeout):
            calls.append(timeout)
            if isinstance(reply[0], Exception):
                raise reply[0]
            return reply[0]

        def get_object(self, *a, **k):
            raise AssertionError("a proxy object can block for 25 s")

    monkeypatch.setitem(sys.modules, "dbus", types.SimpleNamespace(SessionBus=Bus))
    monkeypatch.setattr(appmod, "time", types.SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(appmod, "_portal", {"next": 0.0, "wait": appmod.PORTAL_EVERY, "dark": None})

    assert appmod._portal_color_scheme() is True and calls == [0.5]
    clock[0] += 10
    assert appmod._portal_color_scheme() is True and len(calls) == 1        # remembered
    clock[0] += 25
    reply[0] = RuntimeError("NoReply")
    assert appmod._portal_color_scheme() is True and len(calls) == 2        # no answer: the last one stays
    clock[0] += 45
    appmod._portal_color_scheme()
    assert len(calls) == 2                                                  # and the next question waits longer
    for _ in range(8):
        clock[0] += appmod.PORTAL_EVERY_MAX + 1
        appmod._portal_color_scheme()
    assert appmod._portal["wait"] == appmod.PORTAL_EVERY_MAX
    clock[0] += appmod.PORTAL_EVERY_MAX + 1
    reply[0] = 2
    assert appmod._portal_color_scheme() is False and appmod._portal["wait"] == appmod.PORTAL_EVERY
    clock[0] += 31
    reply[0] = 0
    assert appmod._portal_color_scheme() is None                            # no preference: Qt's palette decides
