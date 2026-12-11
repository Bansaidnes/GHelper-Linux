"""Unit tests with D-Bus / sysfs / network mocked out. Run: python3 -m unittest -v"""
import pytest
import io
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import dbus

from ghelper_linux import config, hotkeys
from ghelper_linux.backend import asusd, gfx, updates


class FanCurveTest(unittest.TestCase):
    def test_percent_roundtrip(self):
        c = asusd.FanCurve("CPU", [30, 40, 50, 60, 70, 80, 90, 100], [0, 26, 51, 76, 102, 153, 204, 255], True)
        self.assertEqual(c.percent, [0, 10, 20, 30, 40, 60, 80, 100])
        self.assertEqual(asusd.FanCurve.pwm_from_percent(c.percent), c.pwm)


class PlatformTest(unittest.TestCase):
    def test_mode_mapping(self):
        with mock.patch.object(asusd, "_get", return_value=dbus.UInt32(2)):
            self.assertEqual(asusd.Platform().mode(), "silent")
        with mock.patch.object(asusd, "_set") as s:
            asusd.Platform().set_mode("turbo")
            self.assertEqual(int(s.call_args[0][3]), asusd.MODE_TO_PROFILE["turbo"])

    def test_next_mode_cycles_like_ghelper(self):
        p = asusd.Platform()
        self.assertEqual(p.next_mode("balanced"), "turbo")
        self.assertEqual(p.next_mode("turbo"), "silent")
        self.assertEqual(p.next_mode("silent", reverse=True), "turbo")


class GfxTest(unittest.TestCase):
    def test_mode_names(self):
        # cardwired modes: 0 integrated, 1 hybrid, 3 smart (dGPU on demand)
        modes = {"mode": 0}
        with mock.patch.object(gfx, "_cardwire", side_effect=lambda m=None: [0, 1, 3] if m else modes["mode"]), \
                mock.patch.object(gfx, "_attr", return_value=None):
            self.assertEqual(gfx.mode(), "eco")
            modes["mode"] = 3
            self.assertEqual(gfx.mode(), "standard")
            self.assertEqual(gfx.supported(), ["eco", "standard"])


class ConfigTest(unittest.TestCase):
    def test_save_load_and_mode_cfg(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(config, "PATH", Path(d) / "c.json"):
            cfg = config.load()
            config.mode_cfg(cfg, "turbo")["limits"]["nv_tgp"] = 110
            config.save(cfg)
            self.assertEqual(config.load()["modes"]["turbo"]["limits"]["nv_tgp"], 110)
            self.assertFalse(config.load()["gpu_auto"])


class UpdatesTest(unittest.TestCase):
    def test_bios_status(self):
        payload = {"Result": {"Obj": [{"Name": "BIOS", "Files": [
            {"Title": "BIOS", "Version": "314", "ReleaseDate": "2026/11/05", "DownloadUrl": {"Global": "u"}},
            {"Title": "BIOS", "Version": "310", "ReleaseDate": "2025/12/05", "DownloadUrl": {"Global": "u"}}]}]}}
        resp = mock.MagicMock()
        resp.__enter__.return_value = io.BytesIO(json.dumps(payload).encode())
        with mock.patch.object(updates, "local_bios", return_value=("GU605CW", "311")), \
                mock.patch("urllib.request.urlopen", return_value=resp):
            r = updates.bios_updates()
        self.assertEqual([x["status"] for x in r], ["update"])     # same title twice in a row: one row (UpdatesController)


class HotkeyTest(unittest.TestCase):
    def test_event_decoding(self):
        ev = struct.pack(hotkeys._FMT, 0, 0, hotkeys.EV_KEY, 470, 1)
        _s, _u, typ, code, val = struct.unpack(hotkeys._FMT, ev)
        self.assertEqual(hotkeys.KEYS[code], "fn_f5")
        self.assertTrue(set(hotkeys.DEFAULT_BINDINGS.values()) <= set(hotkeys.ACTIONS))


if __name__ == "__main__":
    unittest.main()




def test_sync_gpu_attrs_gives_asusd_the_current_values(monkeypatch):
    """asusd 6.5 queues GPU switches for shutdown: after ours it gets the same values, which empties its queue."""
    from ghelper_linux import sysfs
    from ghelper_linux.backend import asusd
    sent = {}

    class FakeArmoury:
        def keys(self):
            return ["egpu_enable", "dgpu_disable", "gpu_mux_mode", "ppt_pl1_spl"]

        def set(self, key, value):
            sent[key] = value
    monkeypatch.delenv("GHELPER_OFFLINE", raising=False)
    monkeypatch.setattr(sysfs, "ROOT", "")
    monkeypatch.setattr(asusd, "Armoury", FakeArmoury)
    monkeypatch.setattr(sysfs, "read_int", lambda p: {"egpu_enable": 2, "dgpu_disable": 0, "gpu_mux_mode": 1}[
        p.split("/")[-2]])
    assert asusd.sync_gpu_attrs({"gpu_mux_mode": 0}) == ["egpu_enable", "dgpu_disable", "gpu_mux_mode"]
    assert sent == {"egpu_enable": 2, "dgpu_disable": 0, "gpu_mux_mode": 0}


def test_sync_gpu_attrs_without_asusd_does_nothing(monkeypatch):
    from ghelper_linux import sysfs
    from ghelper_linux.backend import asusd

    class Gone:
        def keys(self):
            raise asusd.AsusdError("asusd not running")
    monkeypatch.delenv("GHELPER_OFFLINE", raising=False)
    monkeypatch.setattr(sysfs, "ROOT", "")
    monkeypatch.setattr(asusd, "Armoury", Gone)
    assert asusd.sync_gpu_attrs() == []


def test_power_limit_retried_with_the_fan_curve_on_after_ebusy(monkeypatch):
    """Linux 7.3: asus-armoury answers EBUSY to PPT writes on ~30 models unless a custom fan curve is on."""
    from ghelper_linux.backend import platform_sysfs as ps
    from ghelper_linux.backend.asusd import AsusdError
    calls, state = [], {"curve": False}

    def write(path, value):
        calls.append((path.rsplit("/", 2)[-2], value))
        if not state["curve"]:
            raise AsusdError("write failed: [Errno 16] Device or resource busy")
    monkeypatch.setattr(ps, "_write", write)
    monkeypatch.setattr(ps.SysfsFanCurves, "available", lambda self: True)
    monkeypatch.setattr(ps.SysfsFanCurves, "set_enabled", lambda self, mode, on: state.update(curve=on))
    ps.SysfsArmoury().set("ppt_pl1_spl", 80)
    assert calls == [("ppt_pl1_spl", 80), ("ppt_pl1_spl", 80)] and state["curve"]
    # other attributes and other errors are not retried
    state["curve"] = False
    with pytest.raises(AsusdError):
        ps.SysfsArmoury().set("nv_dynamic_boost", 5)
    assert not state["curve"]


def test_power_limit_still_refused_says_what_to_do(monkeypatch):
    from ghelper_linux.backend import platform_sysfs as ps
    from ghelper_linux.backend.asusd import AsusdError
    monkeypatch.setattr(ps, "_write", lambda p, v: (_ for _ in ()).throw(AsusdError("[Errno 16] busy")))
    monkeypatch.setattr(ps.SysfsFanCurves, "available", lambda self: True)
    monkeypatch.setattr(ps.SysfsFanCurves, "set_enabled", lambda self, mode, on: None)
    with pytest.raises(AsusdError, match="Apply Fan Curve"):
        ps.SysfsArmoury().set("ppt_pl2_sppt", 90)


def test_charge_limit_checked_again_after_a_full_charge(monkeypatch):
    """asusd may restore a reset limit of its own after its one-shot: ours wins for a while after."""
    from ghelper_linux.backend import battery

    class Platform:
        lim = 80
        def charge_limit(self):
            return self.lim
        def set_charge_limit(self, v):
            self.lim = v
        def full_charge_once(self):
            self.lim = 100

    class Model:
        def snap_charge_limit(self, v):
            return v

    class Ctl:
        cfg = {"charge_limit": 80}
        platform, model = Platform(), Model()
        def save(self):
            pass

    fc = battery.FullCharge(Ctl())
    fc.toggle()
    assert Ctl.platform.lim == 100
    fc.tick(100)                        # full: back to 80
    assert Ctl.platform.lim == 80
    Ctl.platform.lim = 100              # asusd's own restore
    fc.tick(100)
    assert Ctl.platform.lim == 80
    fc._verify_until = 1.0              # window over: left alone
    Ctl.platform.lim = 60
    fc.tick(90)
    assert Ctl.platform.lim == 60


def test_config_saves_from_several_threads(tmp_path, monkeypatch):
    import threading

    from ghelper_linux import config
    monkeypatch.setattr(config, "PATH", tmp_path / "config.json")
    errors = []

    def worker(i):
        try:
            for j in range(30):
                config.save({"n": i, "j": j})
        except Exception as e:  # noqa: BLE001
            errors.append(e)
    ts = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert not errors
    import json
    assert json.loads((tmp_path / "config.json").read_text())["j"] == 29
    assert [p.name for p in tmp_path.iterdir()] == ["config.json"]       # no temp files left behind


def test_start_mode_restores_the_mode_for_the_power_source():
    """Issue #3: the app started in Balanced (the firmware's boot mode) instead of the last mode."""
    from types import SimpleNamespace as NS

    from ghelper_linux.controller import Controller
    calls = []
    c = Controller.__new__(Controller)
    c.cfg = {"mode_ac": "turbo", "mode_battery": "silent", "performance_mode": "silent"}
    c.platform = NS(mode=lambda: "balanced")
    c.apply_mode = lambda m, old=None, set_profile=True: calls.append(("apply", m, old))
    c.apply_mode_settings = lambda m: calls.append(("settings", m))
    assert c.start_mode(False) == "turbo" and calls[-1] == ("apply", "turbo", "balanced")
    assert c.start_mode(True) == "silent" and c.cfg["performance_mode"] == "silent"
    c.cfg = {}
    assert c.start_mode(False) == "balanced" and calls[-1] == ("settings", "balanced")     # nothing saved yet
    # restarted while game mode had switched for a running game: its mode stays (game mode restores it later)
    c.cfg = {"mode_ac": "balanced", "game_mode_prev": "balanced"}
    c.platform = NS(mode=lambda: "silent")
    c._game_running = lambda: True
    assert c.start_mode(False) == "silent" and calls[-1] == ("settings", "silent")
    c._game_running = lambda: False                 # the game ended while the app was off (a reboot): restore
    assert c.start_mode(False) == "balanced" and calls[-1] == ("apply", "balanced", "silent")


def test_calibration_that_fails_to_start_puts_the_mode_back():
    """Turbo was set but a fan curve write failed: the fans must not stay at 100 % in Turbo, and later mode changes
    must not be skipped as if a calibration were running."""
    from types import SimpleNamespace as NS

    from ghelper_linux.controller import Controller
    c = Controller.__new__(Controller)
    c.cfg = {"performance_mode": "silent"}
    c.delay_scale = 0
    calls = []
    c.set_base = lambda m: calls.append(("base", m))
    c.backend_curves = lambda m: ["cpu", "gpu"]

    def fail(*a):
        raise RuntimeError("asusd: curve refused")
    c.fans = NS(set=fail, set_enabled=lambda *a: calls.append(("enabled",) + a))
    c.set_mode = lambda m: calls.append(("mode", m))
    assert c.start_calibration() is False
    assert c.calibrating is False
    assert calls == [("base", "turbo"), ("mode", "silent")]


def test_calibration_ignores_fans_that_never_reached_full_speed(monkeypatch):
    """Issue #3: a calibration that stored 5200/3400 RPM squeezed the fan scale. Results far below the model's
    maximum are dropped (with any earlier stored value); plausible ones are kept."""
    from types import SimpleNamespace as NS

    from ghelper_linux.backend import sensors
    from ghelper_linux.controller import Controller
    c = Controller.__new__(Controller)
    c.model = NS(name="GU605CW")
    c.cfg = {"fan_max_1": 34, "performance_mode": "balanced"}
    c.save = lambda: None
    c.set_mode = lambda m: None
    monkeypatch.setattr(sensors, "set_fan_max_rpm", lambda v: None)
    default = sensors.fan_max("GU605CW", 0)
    c.finish_calibration({"cpu": default * 100, "gpu": 3400, "mid": 0})
    assert c.cfg.get("fan_max_0") == default and "fan_max_1" not in c.cfg
    c.cfg = {}
    c.finish_calibration({"cpu": 5200, "gpu": 6100})                # the issue's 5200 on a GU605 (max 6200)
    assert "fan_max_0" not in c.cfg and c.cfg["fan_max_1"] == 61
    # stored before this fix: ignored on read; models without a table entry keep what they measured
    assert sensors.fan_max("GU605CW", 1, {"fan_max_1": 34}) == 62
    assert sensors.fan_max("UNKNOWN1", 0, {"fan_max_0": 34}) == 34


def test_dynamic_boost_below_5_w_reads_off():
    """The firmware turns Dynamic Boost off for any value under 5 (GV301RA and GU605CW tables)."""
    from ghelper_linux.backend import power
    assert [power.boost_text(v) for v in (0, 4, 5, 25)] == ["Off", "Off", "5W", "25W"]
