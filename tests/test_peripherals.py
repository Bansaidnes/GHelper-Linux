"""ASUS mouse protocol (app/Peripherals/AsusMouse.cs and friends): packet builders against byte sequences from the
upstream source, parsers, profile blobs, OMNI receiver handling, scanning and the fixture with two fake mice."""
import os
import subprocess
import sys
import tempfile
from types import SimpleNamespace

import pytest

from ghelper_linux import hid, sysfs
from ghelper_linux.backend.peripherals import DETECT, MODELS, OMNI_MODELS, AsusMouse, Peripherals, channel, fake
from ghelper_linux.backend.peripherals.models import HARPE2_EXTREME, HARPE2_WIRELESS, OMNI_PID
from ghelper_linux.backend.peripherals.values import (Debounce, Direction, DpiSetting, LiftOff, LightingSetting,
                                                      Mode, PollingRate, PowerOff, Speed, Zone)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "sysfs", "gu605cw_mice")


class Sent(list):
    pass


def make(key, responses=None, **state):
    """An AsusMouse on a stub device; every packet it sends lands in `.sent`, replies come from `responses`."""
    spec = MODELS[key] if isinstance(key, str) else key
    dev = SimpleNamespace(node="/dev/hidraw99", pid=spec.pid, vid=spec.vid, fake=True, sys="", interface="")
    m = AsusMouse(spec, dev, {}, None)
    m.sent = Sent()
    replies = responses or {}

    def wfr(packet, match=3):
        m.sent.append(bytes(packet))
        for k, v in replies.items():
            if bytes(packet[1:]).startswith(k):
                return v
        return None
    m.write_for_response = wfr
    for k, v in state.items():
        setattr(m, k, v)
    return m


def reply(*head, size=65, **at):
    b = bytearray(size)
    b[:len(head)] = bytes(head)
    for k, v in at.items():
        b[int(k[1:])] = v
    return bytes(b)


# ------------------------------------------------------------------------------------------ tables
def test_every_upstream_model_class_has_a_spec():
    assert len(MODELS) >= 60
    assert set(DETECT) <= set(MODELS)
    for k, s in MODELS.items():
        assert s.name and s.pid and s.vid == 0x0B05, k
        assert s.packet_size in (64, 65), k
        assert s.dpi_profiles >= 0 and s.max_dpi >= s.min_dpi, k


def test_omni_receiver_models_use_report_3_and_interface_2():
    assert OMNI_PID == 0x1ACE
    for pid, s in OMNI_MODELS.items():
        assert s.pid == OMNI_PID and s.omni and s.report_id == 0x03 and s.iface == 2 and s.packet_size == 64, hex(pid)
    assert HARPE2_WIRELESS.report_id == 0x03 and HARPE2_EXTREME.dpi_inc == 1


# ------------------------------------------------------------------------------------------ builders
def test_battery_read_and_parse():
    m = make("chakram_x_wired")
    p = reply(0, 0x12, 0x07, b5=3, b10=1)
    assert m.parse_battery(p) == 3 * m.spec.battery_scale
    assert m.parse_battery(reply(0, 0x12, 0x08)) == -1
    m = make("chakram_x", {b"\x12\x07": reply(0, 0x12, 0x07, b5=77, b6=3, b7=20, b10=1)})
    m.read_battery()
    assert m.sent[0][:3] == bytes([0, 0x12, 0x07])
    assert (m.battery, m.charging) == (77 * m.spec.battery_scale, True)


def test_battery_scale_for_zero_to_four_models():
    m = make("chakram")
    assert m.spec.battery_scale == 25 and m.parse_battery(reply(0, 0x12, 0x07, b5=4)) == 100


def test_polling_packet_modern_and_legacy():
    m = make("chakram_x")
    m.set_polling(PollingRate.HZ500)
    assert m.sent[0][:6] == bytes([0, 0x51, 0x31, 0x04, 0x00, 2])
    assert m.sent[-1][1:3] == bytes([0x50, 0x03])           # flush
    g = make("gladius2_origin")
    g.set_polling(PollingRate.HZ500)
    assert g.sent[0][:6] == bytes([0, 0x51, 0x31, 0x02, 0x00, 2])


def test_polling_rejected_when_unsupported():
    m = make("chakram_x")
    m.set_polling(PollingRate.HZ8000)
    assert not m.sent and m.polling != PollingRate.HZ8000


def test_angle_snapping_and_tuning_packets():
    m = make("chakram_x")
    m.set_angle_snapping(True)
    assert m.sent[0][:6] == bytes([0, 0x51, 0x31, 0x06, 0x00, 1])
    m.sent.clear()
    m.set_angle_adjust(-5)
    assert m.sent[0][:7] == bytes([0, 0x51, 0x31, 0x0B, 0x00, 0xFB, 0xFF])
    g = make("gladius2_origin")
    g.set_angle_snapping(False)
    assert g.sent[0][:6] == bytes([0, 0x51, 0x31, 0x04, 0x00, 0])


def test_debounce_acceleration_motion_sync_packets():
    m = make("chakram_x")
    m.set_debounce(Debounce.MS16)
    assert m.sent[0][:6] == bytes([0, 0x51, 0x31, 0x05, 0x00, 3])
    g = make("gladius2_origin")
    g.set_debounce(Debounce.MS16)
    assert g.sent[0][:6] == bytes([0, 0x51, 0x31, 0x03, 0x00, 3])
    for key in MODELS:
        s = MODELS[key]
        if s.accel:
            a = make(key)
            a.set_acceleration(2)
            assert a.sent[0][:6] == bytes([a.spec.report_id, 0x51, 0x31, 0x07, 0x00, 2])
            break
    for key in MODELS:
        if MODELS[key].motion_sync:
            a = make(key, polling=PollingRate.HZ1000)
            a.set_motion_sync(True)
            assert a.sent[0][1:6] == bytes([0x51, 0x31, 0x12, 0x00, 1])
            a.sent.clear()
            a.polling = PollingRate.HZ8000
            a.set_motion_sync(True)
            assert not a.sent                     # not possible at 8000 Hz
            break


def test_lift_off_packets():
    m = make("chakram_x")
    m.set_lift_off(LiftOff.HIGH)
    assert m.sent[0][:7] == bytes([0, 0x51, 0x35, 0xFF, 0x00, 0xFF, 1])
    for key, s in MODELS.items():
        if "liftoff5" in s.quirks:
            a = make(key)
            a.set_lift_off(LiftOff.HIGH)
            assert a.sent[0][:6] == bytes([0, 0x51, 0x35, 0x00, 0x00, 1])
            break
    else:
        pytest.skip("no liftoff5 model")


def test_dpi_packet():
    m = make("chakram_x")                       # 100 dpi step, colours
    pk = m.dpi_packet(DpiSetting(1600, (1, 2, 3)), 2)
    enc = (1600 - m.spec.dpi_inc) // m.spec.dpi_inc
    assert pk[:6] == bytes([0, 0x51, 0x31, 1, 0x00, enc]) and pk[6] == 0 and pk[7:10] == bytes([1, 2, 3])
    assert m.dpi_packet(DpiSetting(m.max_dpi() + 100), 1) is None
    m.set_dpi(DpiSetting(800), 5)               # profile out of range
    assert not m.sent
    m.set_dpi_profile(3)
    assert m.sent[0][:6] == bytes([0, 0x51, 0x31, 0x09, 0x00, 3 - (1 if 'dpi_alt_cmds' in m.spec.quirks else 0)])


def test_energy_packet():
    m = make("chakram_x")
    pk = m.energy_packet(30, list(PowerOff)[1])
    assert pk[:5] == bytes([0, 0x51, 0x37, 0x00, 0x00]) and pk[6] == 0 and pk[7] == 30 // m.spec.lowbatt_scale


def test_zone_mode_and_profile_packets():
    for key, s in MODELS.items():
        if s.zone_mode:
            m = make(key, zone_dpi=1600, zone_polling=PollingRate.HZ4000)
            pk = m.zone_mode_packet(True)
            v = (1600 - s.dpi_inc) // s.dpi_inc
            assert pk[1:9] == bytes([0x51, 0x44, 0x00, 0x00, 1, 5, v & 0xFF, v >> 8])
            break
    m = make("chakram_x")
    m.set_profile(2)
    assert m.sent[0][1:3] == bytes([0x50, 0x02])


def test_flush_is_0x50_0x03_and_0x52_for_the_dock():
    m = make("chakram_x")
    m.flush()
    assert m.sent[0][:3] == bytes([0, 0x50, 0x03])
    dock = [k for k, s in MODELS.items() if s.light_write == "dock"]
    if dock:
        d = make(dock[0])
        d.flush()
        assert d.sent[0][1] == 0x52


def test_binding_packets():
    assert AsusMouse.binding_packet(0, 0x0101, 0x0202)[:9] == bytes([0, 0x51, 0x21, 0, 0, 0x01, 0x01, 0x02, 0x02])
    assert AsusMouse.binding_packet(0, 1, 2, 0x23)[2] == 0x23
    m = make("chakram_x")
    slot = next(iter(m.button_slots()))
    m.set_binding(slot, 0x0100)
    assert m.sent[0][1:3] == bytes([0x51, 0x21]) and m.bindings[slot] == 0x0100
    m.sent.clear()
    m.set_shift_binding(slot, 0x0200)
    assert m.sent[0][2] == 0x23 and m.shift_binding(slot) == 0x0200


# ------------------------------------------------------------------------------------------ lighting
def test_standard_lighting_packet():
    m = make("chakram_x")
    ls = LightingSetting(Mode.STATIC, 50, (10, 20, 30), False, Speed.FAST, Direction.CLOCKWISE)
    pk = m.lighting_packet(ls, Zone.LOGO)
    assert pk[:5] == bytes([0, 0x51, 0x28, int(Zone.LOGO), 0x00]) and pk[5] == m.index_for_mode(Mode.STATIC)
    assert pk[6] == 50 and pk[7:10] == bytes([10, 20, 30])


def test_lighting_packet_variants_have_distinct_layouts():
    by = {}
    for key, s in MODELS.items():
        if s.rgb:
            by.setdefault(s.light_write, key)
    ls = LightingSetting(Mode.STATIC, 3, (9, 8, 7))
    for w, key in by.items():
        m = make(key)
        pk = m.lighting_packet(ls, m.spec.zones[0] if m.spec.zones else Zone.LOGO)
        assert pk[0] == m.spec.report_id and len(pk) > 8, w
    if "balteus" in by:
        m = make(by["balteus"])
        pk = m.lighting_packet(ls, Zone.ALL)
        assert pk[1:5] == bytes([0x51, 0x28, 0x00, 0x00]) and pk[10:13] == bytes([9, 8, 7])
    if "dock" in by:
        m = make(by["dock"])
        pk = m.lighting_packet(ls, Zone.ALL)
        assert pk[1:5] == bytes([0x51, 0x00, 0x00, 0x00]) and pk[7:10] == bytes([9, 8, 7]) and pk[13] == 0xFF
    if "impact" in by:
        m = make(by["impact"])
        pk = m.lighting_packet(ls, Zone.ALL)
        assert pk[1:5] == bytes([0x51, 0x28, 0x00, 0x00]) and pk[6] == 3 and pk[7:10] == bytes([9, 8, 7])


def test_gladius_rainbow_speed_bytes():
    key = next(k for k, s in MODELS.items() if s.light_write == "gladius")
    m = make(key)
    z = m.spec.zones[0]
    for sp, b in ((Speed.SLOW, 0x3F), (Speed.MEDIUM, 0x64), (Speed.FAST, 0x8C)):
        pk = m.lighting_packet(LightingSetting(Mode.RAINBOW, 2, speed=sp), z)
        assert pk[5] == m.index_for_mode(Mode.RAINBOW) and pk[7] == 0xFF
        if m.supports_speed(Mode.RAINBOW):
            assert pk[12] == b


def test_pink_speed_bytes():
    key = next(k for k, s in MODELS.items() if s.light_write == "pink")
    m = make(key)
    for sp, b in ((Speed.SLOW, 0x8C), (Speed.MEDIUM, 0x64), (Speed.FAST, 0x3F)):
        pk = m.lighting_packet(LightingSetting(Mode.RAINBOW, 2, (1, 2, 3), speed=sp), m.spec.zones[0])
        assert pk[-1] == b and pk[8:11] == bytes([1, 2, 3])
    assert m.lighting_packet(LightingSetting(Mode.STATIC, 2, (1, 2, 3)), m.spec.zones[0])[-1] == 0


def test_lighting_clamps_unsupported_mode_and_brightness():
    key = next(k for k, s in MODELS.items() if s.rgb and s.light_write == "std")
    m = make(key)
    bad = LightingSetting(Mode.COMET, 200)
    m.lighting_packet(bad, m.spec.zones[0])
    assert bad.brightness <= m.spec.max_brightness


def test_parse_standard_lighting_answer():
    m = make("chakram_x")
    p = reply(0, 0x12, 0x03, b5=m.index_for_mode(Mode.BREATHING), b6=40, b7=1, b8=2, b9=3, b11=1, b12=1, b13=2)
    ls = m._parse_light(p)
    assert ls.mode == Mode.BREATHING and ls.brightness == 40 and ls.color == (1, 2, 3)
    assert m._parse_light(reply(0, 0x12, 0x04)) is None


def test_parse_multi_zone_offsets():
    key = next(k for k, s in MODELS.items() if s.light_read == "multi" and len(s.zones) == 3)
    m = make(key)
    p = bytearray(65)
    p[1:3] = b"\x12\x03"
    for z in range(3):
        o = 5 + z * 5
        p[o:o + 5] = bytes([0, 10 + z, z, z + 1, z + 2])
    for z in m.spec.zones:
        ls = m._parse_multi(bytes(p), z)
        assert ls.brightness == 10 + int(z) and ls.color == (int(z), int(z) + 1, int(z) + 2)
    assert m._parse_multi(reply(0, 0x12, 0x05), Zone.LOGO) is None


# ------------------------------------------------------------------------------------------ parsers
def test_polling_parse_and_booster():
    m = make("chakram_x")
    assert m.parse_polling(reply(0, 0x12, 0x04, 0, b13=3)) == PollingRate.HZ1000
    assert m.parse_polling(reply(0, 0x12, 0x05)) in m.supported_polling()
    omni = make(OMNI_MODELS[0x1C0E], booster=True)
    assert PollingRate.HZ8000 in omni.supported_polling()


def test_debounce_is_clamped_to_the_supported_range():
    m = make("chakram_x", {b"\x12\x04\x00": reply(0, 0x12, 0x04, 0, b15=0xEE)})
    m.read_debounce()
    assert int(m.debounce) <= int(m.max_debounce) and int(m.debounce) >= int(m.min_debounce)


def test_acceleration_read():
    key = next(k for k, s in MODELS.items() if s.accel and s.decel)
    m = make(key, {b"\x12\x04\x01": reply(0, 0x12, 0x04, 0x01, b5=4, b7=6)})
    m.read_acceleration()
    assert (m.acceleration, m.deceleration) == (4, 6)


def test_all_zero_reads_do_not_crash():
    for key, s in MODELS.items():
        m = make(key)
        m.write_for_response = lambda p, match=3: bytes(s.packet_size)
        m.synchronize()
        m.export_profile()


# ------------------------------------------------------------------------------------------ profile blob
def test_profile_blob_round_trip():
    m = make("chakram_x")
    m.dpi = [DpiSetting(800 + 100 * i, (i, 2 * i, 3 * i)) for i in range(m.spec.dpi_profiles)]
    m.lighting = [LightingSetting(Mode.STATIC, 3, (i, 5, 6), False, Speed.FAST, Direction.CLOCKWISE)
                  for i in range(len(m.lighting))]
    m.polling, m.angle_snapping, m.angle_adjust = PollingRate.HZ500, True, -12
    m.debounce, m.acceleration, m.deceleration = Debounce.MS16, 3, 2
    m.low_battery_warning, m.power_off, m.lift_off = 50, PowerOff.NEVER, LiftOff.HIGH
    blob = m.export_profile()
    assert blob[:4] == b"GMP1"
    assert len(blob) == 4 + len(m.lighting) * 12 + 6 + len(m.dpi) * 8 + 13
    n = make("chakram_x")
    assert n.import_profile(blob)
    assert n.dpi == m.dpi and n.lighting == m.lighting
    assert (n.polling, n.angle_snapping, n.angle_adjust) == (PollingRate.HZ500, True, -12)
    assert (n.debounce, n.acceleration, n.deceleration) == (Debounce.MS16, 3, 2)
    assert not n.import_profile(blob[:-1]) and not n.import_profile(b"XXXX" + blob[4:])


def test_dpi_and_lighting_blobs():
    d = DpiSetting(1234, (1, 2, 3))
    e = DpiSetting()
    assert e.load(d.export()) and e == d and not e.load(b"\0")
    ls = LightingSetting(Mode.BREATHING, 77, (4, 5, 6), True, Speed.SLOW, Direction.COUNTER_CLOCKWISE)
    t = LightingSetting()
    assert len(ls.export()) == 12 and t.load(ls.export()) and t == ls


# ------------------------------------------------------------------------------------------ scan / OMNI
def fx(monkeypatch):
    monkeypatch.setattr(sysfs, "ROOT", FIXTURE)
    hid.FAKE_LOG.clear()
    monkeypatch.setattr(channel, "RESPONDER", None)


def test_scan_finds_the_wired_mouse_and_the_omni_mouse(monkeypatch):
    fx(monkeypatch)
    p = Peripherals({})
    assert p.scan() is True
    names = sorted(m.name for m in p.snapshot())
    assert len(names) == 2 and any("OMNI" in n for n in names) and any("Wired" in n for n in names)
    assert all(m.ready and m.battery == fake.BATTERY_PERCENT for m in p.snapshot())
    assert p.scan() is False                       # nothing changed, no duplicates
    assert len(p.snapshot()) == 2
    p.close()


def test_scan_logs_only_to_the_fake_log_and_never_touches_the_laptop_keyboard(monkeypatch):
    fx(monkeypatch)
    p = Peripherals({})
    p.scan()
    m = p.snapshot()[0]
    m.set_polling(PollingRate.HZ500)
    assert any(k == "output" and d[1:3] == b"\x51\x31" for _n, k, d in hid.FAKE_LOG)
    kb = [d for d in hid.devices() if d.pid == 0x19B6]
    assert all(n != k.node for k in kb for n, _k, _d in hid.FAKE_LOG)
    p.close()


def test_omni_pair_list_skips_unknown_and_takes_first_mouse(monkeypatch):
    fx(monkeypatch)
    monkeypatch.setattr(fake, "PAIRED", [0x1234, 0x1C0E])
    p = Peripherals({})
    p.scan()
    assert any(m.spec.pid == OMNI_PID and m.spec is OMNI_MODELS[0x1C0E] for m in p.snapshot())
    p.close()


def test_omni_booster_adds_high_polling_rates(monkeypatch):
    fx(monkeypatch)
    p = Peripherals({})
    p.scan()
    om = next(m for m in p.snapshot() if m.spec.omni)
    assert om.booster and PollingRate.HZ8000 in om.supported_polling()
    p.close()


def test_hot_unplug_drops_the_mouse(monkeypatch):
    fx(monkeypatch)
    p = Peripherals({})
    p.scan()
    seen = []
    p.subscribe(lambda: seen.append(1))
    monkeypatch.setattr(hid, "find_all", lambda *a, **k: [])
    assert p.scan() is True and not p.snapshot() and seen
    p.close()


def test_no_mouse_no_crash_on_the_plain_fixture(monkeypatch):
    monkeypatch.setattr(sysfs, "ROOT", os.path.join(ROOT, "tests", "fixtures", "sysfs", "gu605cw"))
    p = Peripherals({})
    assert p.scan() is False and p.snapshot() == []


# ------------------------------------------------------------------------------------------ UI
@pytest.mark.parametrize("fixture,files", [("gu605cw_mice", {"settings", "mouse", "mouse2"}),
                                           ("gu605cw", {"settings", "mouse", "mouse2"})])
def test_ui_builds(fixture, files):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=ROOT)
    with tempfile.TemporaryDirectory() as shots:
        code = ("import sys; from ghelper_linux.simulate import run; "
                f"sys.exit(run({fixture!r}, {shots!r}, ['settings', 'mouse', 'mouse2']))")
        r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr[-3000:]
        assert {f.split("-", 1)[1][:-4] for f in os.listdir(shots)} == files, r.stderr[-3000:]
