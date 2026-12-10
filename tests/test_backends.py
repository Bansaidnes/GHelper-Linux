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


def test_firmware_eco_refused_while_supergfxd_runs(monkeypatch):
    """supergfxd switches the dGPU back on when it restarts: the app points to cardwire instead of fighting it."""
    from ghelper_linux.backend import gfx
    monkeypatch.setattr(gfx, "backend", lambda: "sysfs")
    monkeypatch.setattr(gfx, "_sysfs_mode", lambda: "standard")
    monkeypatch.setattr(gfx, "_attr", lambda name: f"/fake/{name}")
    monkeypatch.setattr(gfx, "gpu_processes", lambda: [])
    monkeypatch.setattr(gfx, "supergfxd_active", lambda: True)
    with pytest.raises(gfx.GfxError, match="cardwire"):
        gfx.set_mode("eco")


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
