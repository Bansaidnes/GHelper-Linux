import os
import unittest
from pathlib import Path
from unittest import mock

FIX = Path(__file__).parent / "fixtures" / "sysfs"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from ghelper_linux import hotkeys, sysfs  # noqa: E402
from ghelper_linux.backend import input as inp  # noqa: E402
from ghelper_linux.backend import screenpad as sp  # noqa: E402
from ghelper_linux.model import Model  # noqa: E402

PROC = """I: Bus=0019 Vendor=0000 Product=0000 Version=0000
N: Name="Asus WMI hotkeys"
P: Phys=asus-nb-wmi/input0
H: Handlers=kbd event14 rfkill
B: EV=100013

I: Bus=0003 Vendor=0b05 Product=19b6 Version=0110
N: Name="ITE Device"
H: Handlers=sysrq kbd event10 leds

I: Bus=0003 Vendor=1234 Product=0001 Version=0110
N: Name="Mouse"
H: Handlers=mouse0 event3
"""


def model(name):
    return Model({"product_name": name, "sys_vendor": "ASUSTeK COMPUTER INC."}, {})


class KeyTests(unittest.TestCase):
    def test_devices(self):
        d = inp.hotkey_devices(PROC)
        self.assertEqual([(x.kind, x.event) for x in d], [("wmi", "event14"), ("kbd", "event10")])

    def test_kbd_keys_include_fn_f4(self):
        # On the GU605CX the keyboard node (not the WMI node) carries M4 and Fn+F4.
        self.assertEqual(inp.KBD_KEYS, {inp.KEY_PROG1: "m4", inp.KEY_PROG3: "fn_f4"})

    def _press(self, code, desk):
        """One key press on the keyboard node, on a desktop: the keys the app acts on."""
        seen = []
        r = hotkeys.HotkeyReader()
        r.pressed.connect(seen.append)
        with mock.patch("ghelper_linux.desktop.get", lambda: desk):
            r._on_keyboard(code)
        return seen

    def test_kbd_press_dropped_only_while_a_shortcut_has_the_key(self):
        # with the shortcut set, the desktop starts `--key m4` itself: acting on both would close the window again
        desk = mock.Mock()
        desk.shortcut_on = lambda key: key == "Launch (1)"
        self.assertEqual(self._press(inp.KEY_PROG1, desk), [])
        self.assertEqual(self._press(inp.KEY_PROG3, desk), ["fn_f4"])
        desk.shortcut_on = lambda key: False             # package install, or the shortcut was removed
        self.assertEqual(self._press(inp.KEY_PROG1, desk), ["m4"])

    def test_kbd_press_when_the_shortcut_lookup_fails(self):
        desk = mock.Mock()
        desk.shortcut_on.side_effect = RuntimeError("no kglobalaccel")
        desk.shortcuts_supported.return_value = True
        desk.name = "kde"
        self.assertEqual(self._press(inp.KEY_PROG1, desk), [])
        desk.name = "sway"
        self.assertEqual(self._press(inp.KEY_PROG1, desk), ["m4"])

    def test_every_kbd_key_has_a_shortcut_name(self):
        self.assertEqual(set(inp.KBD_SHORTCUTS), set(inp.KBD_KEYS))

    def test_kbd_node_read_even_when_desktop_owns_m4(self):
        # Package installs never register the KDE shortcut, so suppressing the keyboard node
        # on KDE/GNOME would leave M4 dead. It must be read regardless.
        orig = inp.hotkey_devices
        with mock.patch.object(inp, "hotkey_devices", lambda text=None: orig(PROC)), \
             mock.patch.object(inp.InputDevice, "readable", lambda self: True), \
             mock.patch.object(hotkeys, "_desktop_owns_m4", lambda: True):
            kbd = [t for d, t in hotkeys.sources() if d.kind == "kbd"]
        self.assertEqual(kbd, [{inp.KEY_PROG1: "m4", inp.KEY_PROG3: "fn_f4"}])

    def test_decode(self):
        import struct
        ev = struct.pack("llHHi", 0, 0, 1, 470, 1)
        self.assertEqual(inp.decode(ev), (1, 470, 1))
        self.assertEqual(inp.WMI_KEYS[470], "fn_f5")

    def test_hex_vk_upstream(self):
        self.assertEqual(inp.parse_hex_keys("11 10 41"), [0x11, 0x10, 0x41])
        self.assertEqual(inp.parse_hex_keys("0x5B 0x44"), [0x5B, 0x44])
        self.assertEqual(inp.parse_hex_keys("notepad"), [])
        self.assertEqual(inp.parse_combo("5B 44"), ["meta", "d"])
        self.assertEqual(inp.parse_combo("ctrl+alt+t"), ["ctrl", "alt", "t"])
        self.assertEqual(inp.parse_combo("firefox --private"), [])
        self.assertEqual(inp.parse_combo("kcalc"), [])


class BindingTests(unittest.TestCase):
    def test_defaults_valid(self):
        self.assertTrue(set(hotkeys.DEFAULT_BINDINGS.values()) <= set(hotkeys.ACTIONS))

    def test_rows(self):
        keys = lambda n: [k for k, _ in hotkeys.rows(model(n))]  # noqa: E731
        self.assertEqual(keys("ROG Zephyrus G16 GU605CW"), ["m1", "m2", "m3", "m4", "fn_f4", "fnc", "fnv"])
        self.assertEqual(keys("ROG Strix SCAR 16 G634JYR")[:5], ["m1", "m2", "m3", "m5", "m4"])
        self.assertIn("fne", keys("TUF Gaming A15 FA507NV"))
        self.assertNotIn("fnc", keys("ProArt PX13 HN7306"))

    def test_custom_roundtrip(self):
        cfg = {}
        hotkeys.set_binding(cfg, "m3", "custom", "ctrl+alt+t")
        self.assertEqual(cfg["bindings"]["m3"], "custom:ctrl+alt+t")
        hotkeys.set_binding(cfg, "m3", "")
        self.assertNotIn("m3", cfg["bindings"])
        self.assertEqual(hotkeys.effective(cfg, "m4"), "app")

    def test_upstream_ids(self):
        self.assertEqual(hotkeys.normalize("ghelper"), "app")
        self.assertEqual(hotkeys.normalize("performance"), "mode")


class AuraCycleTests(unittest.TestCase):
    def test_uses_ctl_modes_and_names(self):
        from ghelper_linux import actions
        ctl = mock.MagicMock()
        ctl.aura.path = "x"
        ctl.aura.modes.return_value = {0: "Static", 1: "Breathing", 20: "Rainbow wave"}
        ctl.aura.mode.return_value = 1
        self.assertEqual(actions.cycle_aura(ctl), "Rainbow wave")
        ctl.aura.store.assert_called_with(aura_mode=20)

    def test_backlight_saved_per_power_source(self):
        from ghelper_linux import actions
        ctl = mock.MagicMock()
        ctl.aura.path = "x"
        ctl.aura.max_brightness.return_value = 3
        ctl.cfg = {"kbd_brightness_ac": 1, "kbd_brightness_battery": 2}
        for bat, key in ((False, "kbd_brightness_ac"), (True, "kbd_brightness_battery")):
            with mock.patch.object(actions, "_on_battery", return_value=bat), mock.patch.object(actions.osd, "show"):
                actions.set_backlight(ctl, 1)
        self.assertEqual((ctl.cfg["kbd_brightness_ac"], ctl.cfg["kbd_brightness_battery"]), (2, 3))


class HardwareTests(unittest.TestCase):
    def setUp(self):
        self.old = sysfs.ROOT
        sysfs.ROOT = str(FIX / "duo_gx650")

    def tearDown(self):
        sysfs.ROOT = self.old

    def test_attrs(self):
        self.assertTrue(sp.MINI_LED.available())
        self.assertEqual(sp.MINI_LED.options(), [0, 1, 2])
        self.assertTrue(sp.screenpad_supported())
        self.assertEqual(sp.screenpad_get(), 50)

    def test_miniled_cycle(self):
        # kernel numbering: 0 one zone, 1 multi zone, 2 strong (see backend/display.py)
        self.assertEqual(sp.miniled_next(1, True), (2, "Multi Zone Strong"))
        self.assertEqual(sp.miniled_next(2, True)[0], 0)
        self.assertEqual(sp.miniled_next(0, True)[0], 1)
        self.assertEqual(sp.miniled_next(1, False)[0], 0)

    def test_screenpad_step(self):
        cfg = {"screenpad": 100}
        with mock.patch.object(sp, "screenpad_set") as s:
            self.assertEqual(sp.screenpad_step(cfg, -10), 90)
            self.assertEqual(sp.screenpad_step({"screenpad": 100}, 100), 0)
            self.assertEqual(sp.screenpad_step({"screenpad": 0}, 100), -1)
            s.assert_called()

    def test_missing_hidden(self):
        sysfs.ROOT = str(FIX / "gu605cw")
        self.assertFalse(sp.MINI_LED.available())
        self.assertFalse(sp.screenpad_supported())


if __name__ == "__main__":
    unittest.main()


def test_switched_off_camera_still_found(tmp_path, monkeypatch):
    from ghelper_linux import sysfs
    from ghelper_linux.backend import toggles
    cam = tmp_path / "sys/bus/usb/devices/3-5"
    cam.mkdir(parents=True)
    (cam / "product").write_text("USB2.0 FHD UVC WebCam\n")
    (cam / "authorized").write_text("0\n")                       # interfaces are gone while de-authorised
    (tmp_path / "run").mkdir()
    (tmp_path / "run/ghelper-linux-cameras").write_text("3-5")
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    monkeypatch.setattr(toggles, "camera_attr", lambda: None)
    assert toggles.uvc_cameras() == ["3-5"]
    assert toggles.camera_enabled() is False
