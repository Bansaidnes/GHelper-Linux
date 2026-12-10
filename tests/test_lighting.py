"""Lighting workstream: Aura packets (checked against G-Helper app/USB/Aura.cs), layouts, LampArray, backends."""
from __future__ import annotations

import unittest

from ghelper_linux.backend import aura_lamparray as LA
from ghelper_linux.backend import aura_layouts as L
from ghelper_linux.backend import aura_proto as P
from ghelper_linux.model import Model


def model(name):
    return Model({"product_name": name, "bios_version": ""}, {})


class TestMessages(unittest.TestCase):
    def test_aura_message_static_red(self):
        # Aura.AuraMessage(AuraStatic, Red, Black, 0xeb)
        self.assertEqual(P.aura_message(P.STATIC, (255, 0, 0), (0, 0, 0), 0xEB).hex(" "),
                         "5d b3 00 00 ff 00 00 eb 00 00 00 00 00 00 00 00 00")

    def test_aura_message_breathe_random_and_white(self):
        m = P.aura_message(P.BREATHE, (1, 2, 3), (4, 5, 6), 0xE1)
        self.assertEqual(list(m[:13]), [0x5D, 0xB3, 0, 1, 1, 2, 3, 0xE1, 0, 1, 4, 5, 6])
        self.assertEqual(P.aura_message(P.STATIC, (0, 0, 0), (0, 0, 0), 0xEB)[9], 0xFF)   # black = random colour
        w = P.aura_message(P.STATIC, (200, 100, 50), (10, 20, 30), 0xEB, is_white=True)
        self.assertEqual(list(w[4:7]) + list(w[10:13]), [200, 0, 0, 10, 0, 0])

    def test_write_orders(self):
        a = P.apply_aura_messages(P.STATIC, (1, 1, 1), (0, 0, 0), 0xEB)
        self.assertEqual([m[1] for m in a], [0xB3, 0xB5, 0xB4])          # ApplyAura: msg, SET, APPLY
        s = P.static_messages((1, 1, 1))
        self.assertEqual([m[1] for m in s], [0xB3, 0xB4, 0xB5])          # Battery/GPU: msg, APPLY, SET
        self.assertEqual(P.MESSAGE_SET, bytes([0x5D, 0xB5, 0, 0, 0]))

    def test_speed_bytes(self):
        self.assertEqual([P.speed_byte(s) for s in (P.SLOW, P.NORMAL, P.FAST)], [0xE1, 0xEB, 0xF5])

    def test_brightness(self):
        self.assertEqual(P.brightness_input(2), bytes([0x5A, 0xBA, 0xC5, 0xC4, 2]))
        self.assertEqual(P.brightness_ally(3), bytes([0x5D, 0xBA, 0xC5, 0xC4, 3]))

    def test_power_all_on(self):
        f = P.AuraPower(**{k: True for k in P.AuraPower.__dataclass_fields__})
        self.assertEqual(P.power_message(f), bytes([0x5D, 0xBD, 0x01, 0xFF, 0x1F, 0xFF, 0xFF, 0xFF]))

    def test_power_quirks(self):
        # AwakeBar sets bits 0 and 2; lid and rear nibbles are mirrored
        self.assertEqual(P.power_message(P.AuraPower(awake_bar=True))[4], 0b101)
        self.assertEqual(P.power_message(P.AuraPower(boot_bar=True))[4], 0b10)
        self.assertEqual(P.power_message(P.AuraPower(awake_lid=True))[5], 0x22)
        self.assertEqual(P.power_message(P.AuraPower(sleep_rear=True))[6], 0x44)
        self.assertEqual(P.power_message(P.AuraPower(awake_keyb=True, shutdown_logo=True))[3], 0x08 | 0x40)
        self.assertEqual(P.power_message(P.AuraPower()), bytes([0x5D, 0xBD, 0x01, 0, 0, 0, 0, 0xFF]))

    def test_ally_power(self):
        self.assertEqual(P.ally_power_message(P.AuraPower(awake_keyb=True, sleep_keyb=True)),
                         bytes([0x5A, 0xD1, 0x09, 0x01, 0x06]))

    def test_power_flags_from_cfg(self):
        cfg = {"keyboard_awake": 1, "keyboard_awake_bat": 0, "keyboard_sleep": 0}
        f = P.power_flags(cfg, backlight_zones=True, on_battery=True)
        self.assertFalse(f.awake_keyb)
        self.assertFalse(f.sleep_keyb)
        self.assertTrue(f.boot_keyb)                       # missing = IsNotFalse
        self.assertTrue(P.power_flags(cfg, backlight_zones=False, on_battery=True).awake_keyb)
        z = P.power_flags({"keyboard_awake_logo": 0}, False, False, is_z13=True)
        self.assertFalse(z.awake_bar or z.awake_lid)

    def test_tuf(self):
        self.assertEqual(P.tuf_rgb_mode(P.BREATHE, (255, 0, 10), 0xF5), "1 1 255 0 10 2")
        self.assertEqual(P.tuf_rgb_mode(P.STATIC, (1, 2, 3), 0xEB), "1 0 1 2 3 1")
        self.assertEqual(P.tuf_rgb_state(awake=True, boot=False, sleep=True, shutdown=False), "1 0 1 1 0")


class TestDirect(unittest.TestCase):
    def test_single(self):
        self.assertEqual(P.direct_single((9, 8, 7), init=True),
                         [bytes([0x5D, 0xBC, 1]), bytes([0x5D, 0xBC, 1, 1, 0, 0, 0, 0, 0, 9, 8, 7])])

    def test_per_key_zones(self):
        f = P.Family(backlight_type=P.BL_PERKEY)
        cols = P.ZONE_TEST
        pk = P.direct_packets(f, cols, init=True)
        self.assertEqual(pk[0], bytes([0x5D, 0xBC, 0]))
        body = pk[1:]
        self.assertEqual(len(body), 11 + 1)                # 167 LEDs in 16s, then the 0x04 tail packet
        self.assertEqual(list(body[0][:9]), [0x5D, 0xBC, 0, 1, 1, 1, 0, 16, 0])
        # LED 2 (VDN) is zone 0: red, at offset 9 + 3*2
        self.assertEqual(list(body[0][15:18]), [0xFF, 0, 0])
        # LED 4 (MICM) is zone 1: orange
        self.assertEqual(list(body[0][21:24]), [0xFF, 0x80, 0])
        last = body[10]
        self.assertEqual((last[6], last[7]), (160, 7))
        tail = body[11]
        self.assertEqual(list(tail[:9]), [0x5D, 0xBC, 0, 1, 4, 0, 0, 0, 0])
        # LED 169 (LB6) zone 7 -> white, at 9 + 3*(169-167)
        self.assertEqual(list(tail[15:18]), [0xFF, 0xFF, 0xFF])
        self.assertTrue(all(len(p) == 64 for p in body))

    def test_4zone(self):
        f = P.Family(backlight_type=P.BL_MULTIZONE)
        pk = P.direct_packets(f, P.ZONE_TEST, init=True)
        self.assertEqual(pk[0], bytes([0x5D, 0xBC, 1]))
        self.assertEqual(len(pk), 2)
        p = pk[1]
        self.assertEqual(list(p[:9]), [0x5D, 0xBC, 0, 1, 4, 0, 0, 0, 0])
        self.assertEqual(list(p[9:12]), [0xFF, 0, 0])        # Z1
        self.assertEqual(list(p[27:30]), [0xFF, 0xFF, 0xFF])  # lightbar R1 -> zone 7
        old = P.Family(backlight_type=P.BL_MULTIZONE, is_old_strix=True)
        self.assertEqual(P.direct_init(old), bytes([0x5D, 0xBC, 0]))
        flipped = P.Family(backlight_type=P.BL_MULTIZONE, strix_4zone_flipped=True)
        self.assertEqual(list(P.direct_packets(flipped, P.ZONE_TEST)[0][27:30]), [0, 0xFF, 0xFF])

    def test_rear_strip(self):
        f = P.Family(backlight_type=P.BL_PERKEY, has_rear_strip=True)
        pk = P.direct_packets(f, P.ZONE_TEST)
        rear = pk[12:]
        self.assertEqual(len(rear), 3)                     # 39 LEDs: 16 + 16 + 7
        self.assertEqual([(r[4], r[6], r[7]) for r in rear], [(5, 1, 16), (5, 17, 16), (5, 33, 7)])
        self.assertEqual(list(rear[0][9:12]), [0xFF, 0, 0])
        self.assertEqual(list(rear[2][27:30]), [0, 0xFF, 0])   # last LED = zone 3
        self.assertEqual(rear[2][30:], bytes(34))

    def test_keys_mode(self):
        f = P.Family(backlight_type=P.BL_PERKEY)
        cols = [(i % 256, 0, 0) for i in range(P.LED_COUNT)]
        pk = P.direct_packets(f, cols, keys=True, g835=True)
        self.assertEqual(pk[0][9], 0)
        self.assertEqual(pk[1][9:12], bytes([16, 0, 0]))
        extra = pk[11]
        self.assertEqual(list(extra[:9]), [0x5D, 0xBC, 2, 1, 0, 0, 0, 0, 0])
        self.assertEqual(extra[9], 176)
        tail = pk[12]
        self.assertEqual(tail[9 + 3 * (168 - 167)], 0)     # LED 168 skipped

    def test_lightbar(self):
        p = P.direct_lightbar(P.Family(), P.ZONE_TEST)
        self.assertEqual(list(p[:5]), [0x5D, 0xBC, 0, 1, 4])
        self.assertEqual(list(p[9:12]), [0xFF, 0, 0])


class TestPinnedTables(unittest.TestCase):
    """The LED tables were checked once against Aura.cs; pin them so later edits can't drift."""

    def test_hashes(self):
        import hashlib
        want = {"PACKET_MAP": "e428dd77ae1b772d", "PACKET_ZONE": "a84c02f99e10478e",
                "PACKET_ZONE_NUMPAD": "03dece5b9aec4b49", "PACKET_4ZONE": "1927d38ac48a51f2",
                "PACKET_4ZONE_FLIPPED": "7af41800bcffe8a8"}
        got = {n: hashlib.sha256(repr(list(getattr(P, n))).encode()).hexdigest()[:16] for n in want}
        self.assertEqual(got, want)


class TestModes(unittest.TestCase):
    def test_white(self):
        self.assertEqual(list(P.get_modes(P.Family(is_white=True))), [P.STATIC, P.BREATHE, P.STROBE])

    def test_single_zone(self):
        m = list(P.get_modes(P.Family(backlight_type=P.BL_SINGLE)))
        self.assertEqual(m, [0, 1, 2, 10, 20, 21, 22, 23, 26, 27])

    def test_per_key(self):
        m = P.get_modes(P.Family(backlight_type=P.BL_PERKEY))
        self.assertEqual(list(m)[:12], [0, 1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12])
        self.assertIn(P.CUSTOM, m)
        self.assertNotIn(P.CUSTOM, P.get_modes(P.Family(backlight_type=P.BL_PERKEY, no_direct_rgb=True)))

    def test_ally(self):
        self.assertEqual(list(P.get_modes(P.Family(is_ally=True))), [0, 1, 2, 10, 23])

    def test_second_color(self):
        self.assertTrue(P.has_second_color(P.Family(), P.BREATHE))
        self.assertFalse(P.has_second_color(P.Family(is_acpi=True), P.BREATHE))

    def test_family_from_model(self):
        f = P.family_from_model(model("ASUS TUF Gaming A15 FA507NV_FA507NV"))
        self.assertTrue(f.is_acpi)
        self.assertTrue(P.family_from_model(model("ROG Zephyrus G16 GU605CW")).no_direct_rgb)

    def test_probe(self):
        r = bytearray(64)
        r[:4] = P.PROBE_QUERY[:4]
        r[9], r[10], r[12], r[13], r[14] = 0x03, 0x23, 0x02, 0x83, 0x08
        f = P.apply_probe(P.Family(), bytes(r), is_strix_model=True, is_z13=False)
        self.assertTrue(f.per_key and f.has_logo and f.has_lightbar and f.has_rearglow and f.has_rear_strip)
        self.assertTrue(f.is_iso and f.has_wheel)
        r[13] = 0
        self.assertTrue(P.apply_probe(P.Family(), bytes(r), True, False).is_old_strix)
        r[9], r[14] = 0x04, 0x10
        self.assertTrue(P.apply_probe(P.Family(), bytes(r), False, False).is_white)
        self.assertEqual(P.apply_probe(P.Family(), b"\x5d\x00" * 10, False, False).backlight_type, P.BL_UNKNOWN)


class TestColours(unittest.TestCase):
    def test_weighted(self):
        self.assertEqual(P.weighted_average((0, 0, 0), (255, 255, 255), 0.5), (128, 128, 128))  # 127.5 -> 128

    def test_heatmap(self):
        self.assertEqual(P.heatmap_color(10), (0, 0, 255))
        self.assertEqual(P.heatmap_color(40), (0, 128, 0))
        self.assertEqual(P.heatmap_color(95), (255, 0, 0))

    def test_battery(self):
        self.assertEqual(P.battery_color(10), (255, 0, 0))
        self.assertEqual(P.battery_color(60), (255, 255, 0))
        self.assertEqual(P.battery_color(100), (0, 255, 0))

    def test_gpu(self):
        self.assertEqual(P.gpu_mode_color("eco"), (0, 128, 0))
        self.assertEqual(P.gpu_mode_color("ultimate"), (255, 0, 0))
        self.assertEqual(P.gpu_mode_color("optimized"), (255, 255, 0))

    def test_hsv_roundtrip(self):
        for c in [(255, 0, 0), (12, 200, 99), (0, 0, 0), (40, 40, 200)]:
            self.assertEqual(P.from_hsv(*P.to_hsv(c)), c)

    def test_argb(self):
        self.assertEqual(P.int_color(P.to_argb((1, 2, 3))), (1, 2, 3))
        self.assertEqual(P.int_color(-16777216), (0, 0, 0))

    def test_gradient(self):
        g = P.gradient_colors((255, 255, 255), (0, 0, 0))
        self.assertEqual(g[0], (0, 0, 0))
        self.assertEqual(g[3], (255, 255, 255))
        self.assertEqual(g[7], (0, 0, 0))
        self.assertEqual(g[5], (255, 255, 255))

    def test_audio_levels(self):
        a = P.AudioLevels()
        self.assertTrue(a.update([1.0] * 8))
        self.assertGreater(a.brightness, 0)
        self.assertEqual(len(a.spectrum_zones((255, 0, 0))), 8)
        self.assertFalse(a.update([1.0] * 3))

    def test_step_brightness(self):
        self.assertEqual(P.step_brightness(3, 4), 0)
        self.assertEqual(P.step_brightness(3, 1), 3)
        self.assertEqual(P.step_brightness(0, -1), 0)


class TestLayouts(unittest.TestCase):
    def test_counts(self):
        for name in L.ROWS:
            rows, ids = L.laptop(model("x"), name)
            self.assertEqual(sum(len(r) for r in rows), len(ids), name)

    def test_model_layout_and_iso(self):
        m = model("ROG Strix SCAR 18 G835LX")
        rows, ids = L.laptop(m)
        self.assertEqual(len(ids), 122)
        rows_iso, ids_iso = L.laptop(m, iso=True)
        self.assertEqual(sum(len(r) for r in rows_iso), len(ids_iso))
        self.assertEqual(len(ids_iso), 123)
        self.assertIn(106, ids_iso)
        self.assertEqual(L.layout_for_model(model("ROG Strix G15 G513")), "Strix15")

    def test_zones(self):
        rows, _ = L.laptop(model("G614J"))
        z = L.zones(rows)
        self.assertEqual(len(z), sum(len(r) for r in rows))
        self.assertEqual(z[-4:], [4, 5, 6, 7])
        self.assertTrue(set(z[:-4]) <= {0, 1, 2, 3})

    def test_legend(self):
        self.assertEqual(L.culture_layout("de_DE.UTF-8"), 3)
        self.assertEqual(L.culture_layout("en_GB.UTF-8"), 4)
        self.assertEqual(L.culture_layout("en_US.UTF-8"), -1)
        self.assertEqual(L.legend("Y", 3), "Z")
        self.assertEqual(L.legend("Num 7", -1), "7")

    def test_from_lamps(self):
        lamps = [(i * 19000, 0, 0x04 + i, 1) for i in range(5)] + [(0, 30000, 0x2C, 1)]
        rows, targets = L.from_lamps(lamps)
        self.assertEqual(len(rows), 2)
        self.assertEqual([k.name for k in rows[0]], ["A", "B", "C", "D", "E"])
        self.assertEqual(sorted(targets), list(range(6)))

    def test_map_lamps(self):
        rows, _ = L.laptop(model("G614J"))
        lamps = [(i * 1000, 50000, 0, 1) for i in range(40)] + [(i * 4000, 200000, 0, 0) for i in range(4)]
        res = L.map_lamps(rows, lamps)
        self.assertIsNotNone(res)
        r, t = res
        self.assertEqual(sum(len(x) for x in r), len(t))


class TestLampArray(unittest.TestCase):
    def test_attributes(self):
        # read from the GU605CW (report 0x41): one lamp
        rep = bytes.fromhex("41 01 00 e0 c0 04 00 00 3f 02 00 02 00 00 00 01 00 00 00 b8 0b 00 00")
        self.assertEqual(LA.parse_attributes(rep), 1)

    def test_multi(self):
        reps = LA.multi_reports(0x40, [(1, 2, 3)] * 9)
        self.assertEqual(len(reps), 2)
        self.assertEqual(list(reps[0][:5]), [0x44, 8, 0, 0, 0])
        self.assertEqual(list(reps[0][19:23]), [1, 2, 3, 0xFF])
        self.assertEqual(list(reps[1][:5]), [0x44, 1, 1, 8, 0])
        self.assertEqual(len(reps[0]), 3 + 16 + 32)
        self.assertEqual(LA.control_report(0x40, True), bytes([0x46, 1]))

    def test_lamps_and_zones(self):
        raw = [(0, 0, 1, 4), (100, 0, 1, 5), (0, 9, 0, 0), (50, 9, 0, 0)]
        lamps = LA.build_lamps(raw)
        self.assertEqual([lp.zone for lp in lamps], [0, 0, 4, 4])
        self.assertEqual([lp.t for lp in lamps], [0.0, 1.0, 0.0, 1.0])
        cols = LA.zone_colors(lamps, P.ZONE_TEST)
        self.assertEqual(cols[0], P.ZONE_TEST[0])
        self.assertEqual(cols[1], P.ZONE_TEST[3])
        self.assertEqual(cols[3], P.ZONE_TEST[7])

    def test_request(self):
        self.assertEqual(LA.lamp_request(0x40, 0x102, 8), bytes([0x42, 0x02, 0x01, 0, 0, 0, 0, 0]))
        resp = bytearray(32)
        resp[3:7] = (1000).to_bytes(4, "little")
        resp[7:11] = (2000).to_bytes(4, "little")
        resp[19:23] = (1).to_bytes(4, "little")
        resp[28] = 0x04
        self.assertEqual(LA.parse_lamp(bytes(resp)), (1000, 2000, 1, 4))


if __name__ == "__main__":
    unittest.main()


# ---------------------------------------------------------------- backends on fixture trees
import os  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402

from ghelper_linux import hid, sysfs  # noqa: E402
from ghelper_linux.backend import aura as A  # noqa: E402

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "sysfs")


class FakeCtl:
    def __init__(self, root, cfg=None):
        dmi = {k: (sysfs.read(f"/sys/class/dmi/id/{k}", "") or "") for k in ("product_name", "bios_version")}
        self.cfg = cfg if cfg is not None else {}
        self.model = Model(dmi, self.cfg)
        self.saved = 0

    def save(self):
        self.saved += 1


class FixtureCase(unittest.TestCase):
    fixture = ""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.root = os.path.join(self.tmp, "root")
        shutil.copytree(os.path.join(FIX, self.fixture), self.root, symlinks=True)
        self._old = sysfs.ROOT
        sysfs.ROOT = self.root
        self._offline = os.environ.get("GHELPER_OFFLINE")
        os.environ["GHELPER_OFFLINE"] = "1"
        hid.FAKE_LOG.clear()
        self._amb = A.ambient_capture_available
        A.ambient_capture_available = lambda: False
        self.ctl = FakeCtl(self.root)
        self.lt = A.Lighting(self.ctl)

    def tearDown(self):
        sysfs.ROOT = self._old
        if self._offline is None:              # don't leak offline mode into later tests
            os.environ.pop("GHELPER_OFFLINE", None)
        else:
            os.environ["GHELPER_OFFLINE"] = self._offline
        A.ambient_capture_available = self._amb
        shutil.rmtree(self.tmp)

    def led(self, attr):
        with open(os.path.join(self.root, "sys/class/leds/asus::kbd_backlight", attr)) as f:
            return f.read()


class TestTuf(FixtureCase):
    fixture = "tuf_fa507"

    def test_backend(self):
        self.assertEqual(self.lt.kind, "sysfs")
        self.assertTrue(self.lt.family.is_acpi)
        self.assertEqual(list(self.lt.modes()), [0, 1, 2, 10, 20, 21, 23, 26, 27])
        self.assertEqual(self.lt.brightness(), 2)

    def test_apply_and_power(self):
        self.lt.set(P.BREATHE, (255, 0, 0), (0, 0, 255), "High")
        self.assertEqual(self.led("kbd_rgb_mode"), "1 1 255 0 0 2")
        self.assertEqual(self.ctl.cfg["aura_mode"], P.BREATHE)
        self.ctl.cfg["keyboard_sleep"] = 0
        self.lt.apply_power(on_battery=False)
        self.assertEqual(self.led("kbd_rgb_state"), "1 1 1 0 1")
        self.lt.set_brightness(3)
        self.assertEqual(self.led("brightness"), "3")

    def test_software_static(self):
        self.ctl.cfg["aura_mode"] = P.GPUMODE
        self.lt.apply()
        self.assertTrue(self.led("kbd_rgb_mode").startswith("1 0 "))


class TestStrixHid(FixtureCase):
    fixture = "strix_g634"

    def test_family(self):
        f = self.lt.family
        self.assertEqual(self.lt.kind, "hidraw")
        self.assertTrue(f.per_key and f.has_logo and f.has_lightbar and f.has_rear_strip and f.has_wheel)
        self.assertIn(P.CUSTOM, self.lt.modes())
        self.assertEqual(self.ctl.cfg["backlight_type"], 3)

    def test_apply_mode(self):
        _ = self.lt.family
        hid.FAKE_LOG.clear()
        self.lt.set(P.RAINBOW, (1, 2, 3), (0, 0, 0), "Med")
        out = [d for _n, k, d in hid.FAKE_LOG if k == "output"]
        self.assertEqual(out, P.apply_aura_messages(P.RAINBOW, (1, 2, 3), (0, 0, 0), 0xEB))

    def test_power_and_custom(self):
        _ = self.lt.family
        hid.FAKE_LOG.clear()
        self.lt.apply_power(on_battery=False)
        self.assertEqual(hid.FAKE_LOG[-1][2], bytes([0x5D, 0xBD, 1, 0xFF, 0x1F, 0xFF, 0xFF, 0xFF]))
        rows, targets = self.lt.key_layout()
        self.assertEqual(sum(len(r) for r in rows), len(targets))
        hid.FAKE_LOG.clear()
        self.lt.apply_keys(self.lt.key_colors(), init=True)
        feats = [d for _n, k, d in hid.FAKE_LOG if k == "feature"]
        self.assertEqual(feats[0][:3], bytes([0x5D, 0xBC, 0]))
        self.assertEqual(len(feats), 1 + 11 + 1 + 3)       # init, 11 key packets, tail, 3 rear strip

    def test_brightness(self):
        hid.FAKE_LOG.clear()
        self.lt.set_brightness(1)
        self.assertIn(bytes([0x5A, 0xBA, 0xC5, 0xC4, 1]), [d[:5] for _n, _k, d in hid.FAKE_LOG])
        self.assertEqual(self.led("brightness"), "1")


class TestGu605Offline(FixtureCase):
    fixture = "gu605cw"

    def test_single_zone(self):
        f = self.lt.family
        self.assertEqual(f.backlight_type, P.BL_SINGLE)
        self.assertTrue(f.no_direct_rgb)
        self.assertNotIn(P.RAINBOW, self.lt.modes())
        hid.FAKE_LOG.clear()
        self.lt.direct_one((10, 20, 30))
        feats = [d for _n, k, d in hid.FAKE_LOG if k == "feature"]
        self.assertEqual(feats[0][:7], bytes([0x5D, 0xB3, 0, 0, 10, 20, 30]))


class _FakeAsusdAura:
    path = "/xyz/ljones/aura/fake"

    def __init__(self, states):
        self.states = states
        self.written = []

    def state(self):
        raise A.AsusdError("no state")

    def power_states(self):
        return dict(self.states)

    def set_power_states(self, zone, states):
        self.written.append((zone, list(states)))
        self.states[zone] = list(states)


class TestMigration(unittest.TestCase):
    def test_power_cfg(self):
        ctl = FakeCtl("/", {"kbd_awake": {"1": False, "0": True}, "kbd_battery": {"1": True}})
        lt = A.Lighting(ctl, backend=None)
        lt.migrate_power_cfg()
        self.assertEqual(ctl.cfg, {"keyboard_awake": 0, "keyboard_awake_logo": 1, "keyboard_awake_bat": 1})

    def test_power_states_seeded_from_asusd(self):
        """A zone with Sleep off in asusd must not be switched on by the first apply_power."""
        aura = _FakeAsusdAura({A.Z_KEYBOARD: [True, True, False, True]})      # boot, awake, sleep, shutdown
        backend = A.AsusdBackend(aura)
        backend.power_zones = lambda: [A.Z_KEYBOARD]
        ctl = FakeCtl("/", {"aura_mode": P.STATIC, "keyboard_awake": 1})
        lt = A.Lighting(ctl, backend=backend)
        lt.migrate_power_cfg()
        lt.import_asusd()
        self.assertEqual((ctl.cfg["keyboard_sleep"], ctl.cfg["keyboard_boot"], ctl.cfg["keyboard_shutdown"]),
                         (0, 1, 1))
        self.assertEqual(ctl.cfg["keyboard_awake"], 1)                       # existing keys are kept
        fam = P.Family()
        backend.apply_power(P.power_flags(ctl.cfg, False, False, False), fam)
        self.assertEqual(aura.written, [])                                    # nothing to change

    def test_explicit_none_skips_probe(self):
        self.assertIsNone(A.Lighting(FakeCtl("/"), backend=None).backend)


class TestService(FixtureCase):
    fixture = "strix_g634"

    def test_software_modes(self):
        from PySide6.QtWidgets import QApplication
        _app = QApplication.instance() or QApplication([])  # noqa: F841 - a full app, later tests need fonts/widgets
        from ghelper_linux.services.lighting import LightingService, ambient_colors
        svc = LightingService(self.ctl)
        self.lt.software = svc
        _ = self.lt.family
        hid.FAKE_LOG.clear()
        self.ctl.cfg["aura_mode"] = P.ZONETEST
        self.lt.apply()
        feats = [d for _n, k, d in hid.FAKE_LOG if k == "feature"]
        self.assertEqual(feats[0], bytes([0x5D, 0xBC, 0]).ljust(len(feats[0]), b"\0"))
        self.ctl.cfg["aura_mode"] = P.HEATMAP
        self.lt.apply()
        self.assertTrue(svc.timer.isActive())
        self.assertEqual(svc.timer.interval(), 2000)
        self.ctl.cfg["aura_mode"] = P.STATIC
        self.lt.apply()
        self.assertFalse(svc.timer.isActive())
        self.ctl.cfg["aura_mode"] = P.HEATMAP                 # ApplyHeatmap(true) once, then ticks without init
        hid.FAKE_LOG.clear()
        self.lt.apply()
        inits = lambda: [d for _n, k, d in hid.FAKE_LOG if k == "feature" and d.rstrip(b"\0") == b"\x5d\xbc"]  # noqa: E731
        self.assertEqual(len(inits()), 1)
        hid.FAKE_LOG.clear()
        svc.tick()
        self.assertTrue(hid.FAKE_LOG)
        self.assertEqual(inits(), [])
        self.ctl.cfg["aura_mode"] = P.STATIC
        self.lt.apply()
        pix = [[(255, 0, 0)] * 4, [(0, 0, 255)] * 4]
        self.assertEqual(len(ambient_colors(pix, True, 3)), 8)
        self.assertEqual(ambient_colors(pix, False, 3)[0], P.up_saturation((127, 0, 127), 0.3))


class TestLeds(FixtureCase):
    fixture = "tuf_fa507"

    def test_leds_and_als(self):
        from ghelper_linux.backend import leds
        d = os.path.join(self.root, "sys/class/leds/platform::micmute")
        os.makedirs(d)
        for a, v in (("brightness", "1"), ("max_brightness", "1"), ("trigger", "none [audio-micmute] disk")):
            with open(os.path.join(d, a), "w") as f:
                f.write(v)
        st = leds.status_leds()
        self.assertEqual([x.name for x in st], ["platform::micmute"])
        self.assertTrue(st[0].on and st[0].follows_audio)
        self.assertEqual(leds.duo_micmute_report(True), bytes([0x5A, 0xD0, 0x7C, 1]))
        als = os.path.join(self.root, "sys/bus/iio/devices/iio:device0")
        os.makedirs(als)
        for a, v in (("in_illuminance_raw", "100"), ("in_illuminance_scale", "0.5")):
            with open(os.path.join(als, a), "w") as f:
                f.write(v)
        self.assertEqual(leds.lux(), 50.0)
        self.assertEqual([leds.ambient_level(x) for x in (0.1, 1, 5, 50)], [3, 2, 1, 0])
