"""ROG Ally: packet bytes (taken from AllyControl.cs), fixtures, MangoHud FPS limit, Auto TDP, daemon deferral."""
import os

from ghelper_linux import hid, sysfs
from ghelper_linux.backend import ally as a

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "sysfs")


def test_simple_reports():
    assert a.mode_report(a.ControllerMode.GAMEPAD) == bytes([0x5A, 0xD1, 0x01, 0x01, 0x01])
    assert a.mode_report(a.ControllerMode.MOUSE) == bytes([0x5A, 0xD1, 0x01, 0x01, 0x03])
    assert a.disable_report(True) == bytes([0x5A, 0xD1, 0x0B, 0x01, 0x02])
    assert a.disable_report(False) == bytes([0x5A, 0xD1, 0x0B, 0x01, 0x01])
    assert a.vibration_mode_report(True) == bytes([0x5A, 0xD1, 0x1F, 0x01, 0x01])
    assert a.wake_report() == bytes([0x5A]) + b"ASUS Tech.Inc."


def test_deadzones():
    r = a.deadzone_reports({})
    assert r == [bytes([0x5A, 0xD1, 4, 4, 0, 100, 0, 100]), bytes([0x5A, 0xD1, 5, 4, 0, 100, 0, 100]),
                 bytes([0x5A, 0xD1, 6, 2, 100, 100])]
    r = a.deadzone_reports({"ls_min": 5, "rt_max": 90, "vibra": 40}, xbox=True)
    assert r[0][4:] == bytes([5, 100, 0, 100]) and r[1][4:] == bytes([0, 100, 0, 90])
    assert r[2] == bytes([0x5A, 0xD1, 6, 2, 40, 40]) and r[3] == bytes([0x5A, 0xD1, 0x1C, 2, 40, 40])


def test_decode_binding():
    assert a.decode_binding("") == bytes(2) and a.decode_binding("zz") == bytes(2)
    assert a.decode_binding("01-0D") == bytes([1, 0x0D]) + bytes(8)
    assert a.decode_binding("02-5A") == bytes([2, 0, 0x5A]) + bytes(7)
    assert a.decode_binding("03-01") == bytes([3, 0, 0, 0, 1]) + bytes(5)
    assert a.decode_binding("05-03") == bytes([5, 0, 0, 3]) + bytes(6)
    assert a.decode_binding("04-03-8C-88-76") == bytes([4, 0, 0, 0, 0, 3, 0x8C, 0x88, 0x76, 0])
    assert a.decode_binding("04-04-8C-88-8A-06") == bytes([4, 0, 0, 0, 0, 4, 0x8C, 0x88, 0x8A, 6])
    assert len(a.decode_binding("04-04-8C-88-8A-06")) == 10


def test_bind_zone_defaults_and_overrides():
    r = a.bind_zone(a.Zone.AB, {}, a.ControllerMode.GAMEPAD)
    assert len(r) == 50 and r[:5] == bytes([0x5A, 0xD1, 0x02, 0x05, 0x2C])
    assert r[5:7] == bytes([1, 1]) and r[27:29] == bytes([1, 2])      # A, B
    assert r[16:18] == bytes(2) and r[38:40] == bytes(2)
    d = a.bind_zone(a.Zone.AB, {}, a.ControllerMode.MOUSE)            # Mouse mode: Enter / Esc
    assert d[5:8] == bytes([2, 0, 0x5A]) and d[27:30] == bytes([2, 0, 0x76])
    r = a.bind_zone(a.Zone.STICK_CLICK, {"bind_ls": "00-00", "bind2_rs": "03-02"}, a.ControllerMode.GAMEPAD)
    assert r[3] == 3 and r[5:7] == bytes(2) and r[38:40] == bytes([3, 0])   # R2 = right click... mouse code
    assert r[42] == 2
    m = a.bind_zone(a.Zone.M1M2, {}, 1)                               # M2 left, M1 right, secondaries repeat them
    assert m[5:7] == bytes([2, 0]) and m[7] == 0x8E and m[27:29] == bytes([2, 0]) and m[29] == 0x8F
    assert m[18] == 0x8E and m[40] == 0x8F
    assert a.bind_zone(a.Zone.AB, {"bind_a": "", "bind_b": ""}, 1) is None


def test_turbo():
    t = a.turbo_report({})
    assert len(t) == 64 and t[:4] == bytes([0x5A, 0xD1, 0x0F, 0x20]) and not any(t[4:])
    t = a.turbo_report({"turbo_a": 100, "turbo2_b": 500, "turbo_m1": 50})
    assert t[4 + 4 * 4] == 2 and t[4 + 4 * 4 + 3] == 10 and t[4 + 7 * 4 + 2] == 1


def test_emit_stick():
    r = a.emit_stick_report(1, 1.0, -1.0)
    assert r[:10] == bytes([0x5A, 0xD1, 0x15, 1, 4, 0, 0x7F, 0xFF, 0x80, 0x00])


def test_cycles_and_texts():
    assert [a.next_mode(m) for m in (0, 1, 3, -1)] == [1, 3, -1, 0]
    assert a.next_fps_limit(-1) == 30 and a.next_fps_limit(30) == 40 and a.next_fps_limit(120) == 240
    assert a.next_fps_limit(240) == 30
    assert a.fps_text(60) == "FPS Limit 60" and a.fps_text(240) == "FPS Limit OFF" and a.fps_text(-1).endswith("OFF")
    assert a.backlight_text(3) == "100%" and a.backlight_text(1) == "33%"
    assert len(a.BINDING_GROUPS) == 9 and sum(len(i) for _, i in a.BINDING_GROUPS) == 148


def _fixture(monkeypatch, name):
    monkeypatch.setattr(sysfs, "ROOT", os.path.join(FIX, name))
    hid.FAKE_LOG.clear()


def test_fixture_detects_device_and_writes(monkeypatch):
    _fixture(monkeypatch, "ally_rc71l")
    devs = a.devices()
    assert len(devs) == 1 and devs[0].pid == 0x1ABE
    a.Ally({"controller_disabled": 1}).apply_mode(a.ControllerMode.GAMEPAD, init=True)
    sent = [d for _n, k, d in hid.FAKE_LOG if k == "feature"]
    assert all(len(d) == 64 for d in sent) and all(d[0] == 0x5A for d in sent)
    assert sent[0][:15] == a.wake_report()
    assert sent[1][:5] == bytes([0x5A, 0xD1, 0x0B, 0x01, 0x01])         # controller enabled first
    assert sent[2][:5] == a.mode_report(1)
    assert sent[-1][:5] == bytes([0x5A, 0xD1, 0x0B, 0x01, 0x02])        # then disabled again


def test_xbox_extras(monkeypatch):
    _fixture(monkeypatch, "ally_xbox")
    a.Ally({}, xbox=True).apply_mode(a.ControllerMode.MOUSE)
    sent = [d[:4] for _n, _k, d in hid.FAKE_LOG]
    assert bytes([0x5A, 0xD1, 0x1C, 2]) in sent and bytes([0x5A, 0xD1, 0x1F, 1]) in sent
    _fixture(monkeypatch, "ally_rc71l")
    a.Ally({}).apply_mode(a.ControllerMode.MOUSE)
    assert bytes([0x5A, 0xD1, 0x1C, 2]) not in [d[:4] for _n, _k, d in hid.FAKE_LOG]


def test_skip_writes_nothing(monkeypatch):
    _fixture(monkeypatch, "ally_rc71l")
    a.Ally({}).apply_mode(a.ControllerMode.SKIP)
    assert not hid.FAKE_LOG


def test_no_device_on_other_models(monkeypatch):
    _fixture(monkeypatch, "gu605cw")
    assert a.devices() == [] or all(d.pid != 0x1ABE for d in a.devices())


def test_deferred(monkeypatch, tmp_path):
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    assert a.deferred() is None
    p = tmp_path / "proc" / "123"
    p.mkdir(parents=True)
    (p / "comm").write_text("hhd\n")
    assert "HHD" in a.deferred()
    (p / "comm").write_text("inputplumber\n")
    assert a.deferred() == "InputPlumber"


def test_mangohud_fps_limit(tmp_path):
    f = str(tmp_path / "MangoHud" / "MangoHud.conf")
    assert a.read_fps_limit(f) == -1
    a.write_fps_limit(60, f)
    assert a.read_fps_limit(f) == 60
    with open(f, "a") as h:
        h.write("fps_color_change\n")
    a.write_fps_limit(240, f)
    text = open(f).read()
    assert "fps_limit=0" in text and "fps_color_change" in text and text.count("fps_limit") == 1
    assert a.read_fps_limit(f) == 0


def test_auto_tdp():
    assert a.max_tdp(None, "turbo") == 25 and a.max_tdp(None, "silent") == 10 and a.max_tdp(0, "balanced") == 15
    assert a.max_tdp(18, "turbo") == 18
    t = a.AutoTdp(15)
    t.current = 10
    assert t.step(99, 9) == 11 and t.step(99, 9) == 12            # busy GPU: +1 W per sample
    t.current = 15
    assert t.step(99, 9) is None                                  # at max
    for _ in range(7):
        assert t.step(50, 8) is None
    assert t.step(50, 8) == 14                                    # 8th idle sample: -1 W
    t.current = 6
    t.down = 7
    assert t.step(10, 3) is None                                  # never below 6 W


def test_section_and_window_build(monkeypatch):
    import subprocess
    import sys
    code = ("from ghelper_linux import simulate; import sys; sys.exit(simulate.run('ally_rc71l', "
            "shots=sys.argv[1], windows=['settings', 'handheld']))")
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
        r = subprocess.run([sys.executable, "-c", code, d], env=env, capture_output=True, text=True,
                           cwd=os.path.dirname(os.path.dirname(__file__)))
        assert r.returncode == 0, r.stderr
        assert os.path.exists(os.path.join(d, "ally_rc71l-handheld.png"))
