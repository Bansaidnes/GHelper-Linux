"""Unit tests with D-Bus / sysfs / network mocked out. Run: python3 -m unittest -v"""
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
        d = mock.Mock()
        d.Mode.return_value = dbus.UInt32(1)
        d.Supported.return_value = [dbus.UInt32(0), dbus.UInt32(1), dbus.UInt32(5)]
        with mock.patch.object(gfx, "_d", return_value=d):
            self.assertEqual(gfx.mode(), "eco")
            self.assertEqual(gfx.supported(), ["standard", "eco", "ultimate"])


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
