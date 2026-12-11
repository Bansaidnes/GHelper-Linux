"""ASUS headsets (app/Peripherals/Headset): the ROG Delta S packets against upstream's byte sequences
(Models/DeltaS.cs, Models/Clavis.cs, AsusHeadset.cs), the echo/NAK handling, detection on the fixture and the
window."""
import os
import subprocess
import sys
import tempfile
from types import SimpleNamespace

import pytest

from ghelper_linux import hid, sysfs
from ghelper_linux.backend.peripherals import DeltaS, LightMode, Peripherals, channel
from ghelper_linux.backend.peripherals.headset import HeadsetError, argb

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE = os.path.join(ROOT, "tests", "fixtures", "sysfs", "gu605cw_mice")


def echo(_dev, packet):
    out = bytearray(len(packet))
    out[0:5] = packet[0:5]
    return bytes(out)


def make(responder=echo, cfg=None):
    """A Delta S on a stub device: every packet it sends is in `.sent` (64 bytes, report id first)."""
    dev = SimpleNamespace(node="/dev/hidraw99", vid=0x0B05, pid=0x1943, fake=True, sys="", interface="1.3",
                          name="Asus ROG DELTA S", reports=hid.Reports(output={0xCC: 63}, input={0xCC: 63}))
    h = DeltaS(dev, cfg if cfg is not None else {}, None)
    h.sent = []

    def respond(d, packet):
        h.sent.append(bytes(packet))
        return responder(d, packet)
    h.channel.responder = respond
    h.ready = True
    return h


def reg(controller, register, *data):
    """WriteRegister as DeltaS.cs builds it."""
    return bytes([0xCC, 0x80, 0x00, controller, 0x00, 0x01, register, len(data), *data])


PAUSE = bytes([0xCC, 0x60, 0x10, 0x00, 0x00, 0x00])
RESUME = bytes([0xCC, 0x60, 0x10, 0x00, 0x00, 0x01])


def frame(mode, color):
    """The packets of one WriteFrame."""
    out = [PAUSE]
    if color is not None:
        r, g, b = color
        leds = bytes([0x18]) + bytes([r, b, g]) * 8
        for c in (0xCC, 0xCE):
            out += [reg(c, 0x00, 0x81, 0x60), reg(c, 0x03, *leds)]
        out += [RESUME, PAUSE]
    config = bytearray(17)
    config[0], config[2], config[16] = 0x10, int(mode), 0x01
    for c in (0xCC, 0xCE):
        out += [reg(c, 0x00, 0x80, 0x20), reg(c, 0x03, *config)]
    for commit in (0x55, 0xAA):
        for c in (0xCC, 0xCE):
            out += [reg(c, 0x00, 0x80, 0xA0), reg(c, 0x01, commit)]
    return out + [RESUME]


def heads(h):
    return [p.rstrip(b"\0") for p in h.sent]


def padded(packets):
    return [p.rstrip(b"\0") for p in packets]


# ------------------------------------------------------------------------------------------ lighting
def test_static_writes_a_black_frame_then_the_color_in_r_b_g_order():
    h = make()
    h.set_lighting(LightMode.STATIC, (10, 20, 30))
    assert heads(h) == padded(frame(LightMode.STATIC, (0, 0, 0)) + frame(LightMode.STATIC, (10, 20, 30)))
    assert all(len(p) == 64 and p[0] == 0xCC for p in h.sent)
    leds = [p for p in h.sent if p[6] == 0x03 and p[7] == 25]
    assert len(leds) == 4 and leds[0][8:12] == bytes([0x18, 0, 0, 0]) and leds[-1][8:12] == bytes([0x18, 10, 30, 20])
    assert h.cfg == {"headset_mode_DeltaS": 1, "headset_color_DeltaS": argb((10, 20, 30))}
    assert (h.mode, h.effect, h.color) == (LightMode.STATIC, LightMode.STATIC, (10, 20, 30))


@pytest.mark.parametrize("mode", [LightMode.COLOR_CYCLE, LightMode.RAINBOW])
def test_color_cycle_and_rainbow_send_no_color(mode):
    h = make()
    h.set_lighting(mode, (1, 2, 3))
    assert heads(h) == padded(frame(mode, None) * 2)


def test_off_is_static_black_twice_and_remembered():
    h = make()
    h.set_lighting(LightMode.OFF, (1, 2, 3))
    assert heads(h) == padded(frame(LightMode.STATIC, (0, 0, 0)) * 2)
    assert h.cfg["headset_mode_DeltaS"] == 0 and h.mode == LightMode.OFF


def test_argb_matches_color_to_argb():
    assert argb((255, 0, 0)) == -65536                  # Color.Red.ToArgb()
    assert argb((0, 0, 0)) == -16777216


def test_lighting_is_read_back_from_the_config_with_upstream_keys():
    h = make(cfg={"headset_mode_DeltaS": 3, "headset_color_DeltaS": argb((0, 128, 255)), "headset_nc_DeltaS": 2})
    h.read_lighting()
    h.read_noise_reduction()
    assert (h.mode, h.effect, h.color) == (LightMode.STROBING, LightMode.STROBING, (0, 128, 255))
    assert (h.nc_enabled, h.nc_level) == (True, 2)
    h = make(cfg={})
    h.read_lighting()
    h.read_noise_reduction()
    assert (h.mode, h.color, h.nc_enabled) == (LightMode.STATIC, (255, 0, 0), False)


@pytest.mark.parametrize("aura,expected", [(0, LightMode.STATIC), (1, LightMode.BREATHING),
                                           (2, LightMode.COLOR_CYCLE), (3, LightMode.RAINBOW),
                                           (10, LightMode.STROBING), (11, LightMode.STATIC)])
def test_sync_from_laptop_aura(aura, expected):
    h = make()
    assert h.sync_from_keyboard_aura(aura, (9, 8, 7))
    assert h.mode == expected


# ------------------------------------------------------------------------------------------ music
def test_music_mode_pauses_the_bus_and_streams_rbg_frames():
    h = make()
    h.enter_music()
    direct = [PAUSE]
    for c in (0xCC, 0xCE):
        direct += [reg(c, 0x00, 0x80, 0x20), reg(c, 0x01, 1), reg(c, 0x00, 0x80, 0x2F), reg(c, 0x01, 0x01)]
    assert heads(h) == padded(direct)                    # no resume: the bus stays paused while streaming
    h.sent.clear()
    h.write_music_color((10, 20, 30))
    assert h.sent == [(bytes([0xCC, 0x60, 0x20, 0, 0]) + bytes([10, 30, 20]) * 16).ljust(64, b"\0")]
    h.sent.clear()
    h.exit_music()
    off = [PAUSE]
    for c in (0xCC, 0xCE):
        off += [reg(c, 0x00, 0x80, 0x20), reg(c, 0x01, 0), reg(c, 0x00, 0x80, 0x2F), reg(c, 0x01, 0x01)]
    assert heads(h) == padded(off + [RESUME])


# ------------------------------------------------------------------------------------------ noise cancellation
def nc(parameter, value):
    head = bytes([0xCC, 0x80, 0x00, 0xBA, 0x00, 0x04, 0x2A, 0x0C, 0x20])
    return [head + bytes([0x10, 0x04, value]), head + bytes([0x0C, 0x04, parameter, 0, 0, 0x21]),
            head + bytes([0x08, 0x04, 0x01]), bytes([0xCC, 0x80, 0x01, 0xBA, 0x00, 0x04, 0x2A, 0x0C, 0x20, 0x08, 0x04])]


def test_noise_reduction_on_sends_the_level_plus_one():
    h = make()
    h.set_noise_reduction(True, 1)
    assert heads(h) == padded(nc(0x00, 1) + nc(0x14, 2))
    assert h.cfg["headset_nc_DeltaS"] == 1 and h.nc_enabled


def test_noise_reduction_off_sends_no_level():
    h = make()
    h.set_noise_reduction(False, 2)
    assert heads(h) == padded(nc(0x00, 0))
    assert h.cfg["headset_nc_DeltaS"] == -1 and not h.nc_enabled


def test_reset():
    h = make()
    h.reset_to_defaults()
    assert heads(h) == [bytes([0xCC, 0x50, 0x40])]


# ------------------------------------------------------------------------------------------ transport
def test_a_refused_command_is_recorded_and_the_change_goes_on():
    """Upstream ignores the answers of a Delta S sequence, so one FF AA must not stop it."""
    def responder(_d, p):
        if p[6] == 0x01 and p[8] == 0x55:                # the first commit is refused
            return bytes([0xCC, 0xFF, 0xAA]) + bytes(61)
        return echo(_d, p)
    h = make(responder)
    h.set_lighting(LightMode.STATIC, (1, 2, 3))
    assert len(h.sent) == 40 and h.cfg["headset_mode_DeltaS"] == 1
    assert list(h.refused)[0] == "CC-80-00-CC-00-01-01-01" and h.last_echo is True
    assert any(r.startswith("refused commands: CC-80-00-CC") for r in h.diagnostics())
    h = make(lambda _d, p: p[:5] + bytes([0xFF, 0xAA]) + bytes(57))
    h.reset_to_defaults()
    assert len(h.refused) == 1


def test_a_silent_headset_stops_the_lighting_change_at_the_first_request():
    h = make(lambda _d, _p: None)
    with pytest.raises(HeadsetError, match="did not answer"):
        h.set_lighting(LightMode.STATIC, (1, 2, 3))
    assert heads(h) == padded([PAUSE])                   # nothing more is sent after the first silence
    assert h.cfg == {} and h.mode == LightMode.STATIC and h.last_echo is False


def test_a_failure_inside_a_frame_tries_once_to_resume_the_bus():
    def responder(_d, p):
        return None if p[6] == 0x03 else echo(_d, p)    # the LED data write is not answered
    h = make(responder)
    with pytest.raises(HeadsetError):
        h.set_lighting(LightMode.STATIC, (1, 2, 3))
    assert heads(h) == padded([PAUSE, reg(0xCC, 0x00, 0x81, 0x60), h.sent[2], RESUME])


def test_stray_reports_before_the_echo_are_skipped():
    queue = []

    def responder(_d, p):
        queue.append(bytes([0xCC, 0x12, 0x07]) + bytes(61))   # an unrelated event first
        return None
    h = make(responder)
    real_read = h.channel.read

    def read(timeout=None):
        if queue:
            return queue.pop(0)
        return echo(None, h.sent[-1])
    h.channel.read = read
    assert h.write_for_response(bytes([0xCC, 0x50, 0x40]))[1:3] == b"\x50\x40"
    assert any(t.startswith("EVT CC-12-07") for t in h.trace)
    h.channel.read = real_read


# ------------------------------------------------------------------------------------------ detection
@pytest.fixture
def fx(monkeypatch):
    monkeypatch.setattr(sysfs, "ROOT", FIXTURE)
    monkeypatch.setattr(channel, "RESPONDER", None)
    yield
    channel.RESPONDER = None


def test_the_fixture_delta_s_is_found_although_its_first_usage_page_is_consumer(fx):
    d = [x for x in hid.devices() if x.pid == 0x1943][0]
    assert d.reports.usage_page == 0x0C and d.reports.output == {0xCC: 63}
    p = Peripherals({})
    assert p.scan() is True
    hs = p.headset_snapshot()
    assert [h.name for h in hs] == ["ROG Delta S"] and hs[0].ready
    assert len(p.snapshot()) == 2 and p.devices()[-1] is hs[0]      # mice first, then the headset
    assert p.scan() is False and len(p.headset_snapshot()) == 1
    p.close()


def test_a_node_without_the_0xcc_output_report_is_not_the_headset():
    from ghelper_linux.backend.peripherals.headset import matches
    dev = SimpleNamespace(vid=0x0B05, pid=0x1943, fake=False, reports=hid.Reports(output={0x01: 1}))
    assert not matches(DeltaS, dev)
    dev.reports = hid.Reports(output={0xCC: 63})
    assert matches(DeltaS, dev)
    dev.reports = hid.Reports(output={0x00: 64})          # FrenchThylacine's Delta S: no report id
    assert matches(DeltaS, dev)
    dev.reports = hid.Reports(output={0x00: 8})
    assert not matches(DeltaS, dev)


def _unnumbered(monkeypatch, answers_when):
    """A Delta S control interface without report ids (FrenchThylacine's 1.4) behind the real channel code: it
    echoes a command's first bytes only when `answers_when(wire)` is true."""
    dev = SimpleNamespace(node="/dev/hidraw7", vid=0x0B05, pid=0x1943, fake=False, sys="", interface="1.4",
                          name="Asus ROG DELTA S", reports=hid.Reports(output={0x00: 64}, input={0x00: 64}))
    h = DeltaS(dev, {}, None)
    wrote, pending = [], []

    def fake_write(fd, data):
        data = bytes(data)
        wrote.append(data)
        if answers_when(data):
            pending.append(data[1:4] + bytes(61))           # 64 bytes back, no report id in front
        return len(data)
    monkeypatch.setattr(channel.os, "open", lambda *a: 99)
    monkeypatch.setattr(channel.os, "write", fake_write)
    monkeypatch.setattr(channel.os, "read", lambda fd, n: pending.pop(0))
    monkeypatch.setattr(channel.select, "select", lambda r, w, x, t: (r if pending else [], [], []))
    h.timeout = h.channel.timeout = 0.05
    return h, wrote


def test_without_a_report_id_the_0xcc_is_dropped_on_the_wire_first(monkeypatch):
    """hidraw on an interface without report ids takes 0 + 64 bytes of report (the kernel doesn't send the 0).
    The receiver of the Delta S Wireless takes the commands without 0xCC, so that framing goes first."""
    h, wrote = _unnumbered(monkeypatch, lambda w: w[1] != 0xCC)
    assert not h.numbered and h.channel.rid == 0
    resp = h.write_for_response(bytes([0xCC, 0x51, 0x10, 0x00, 0x00, 0x01]))
    assert wrote == [bytes([0x00, 0x51, 0x10, 0x00, 0x00, 0x01]) + bytes(59)] and len(wrote[0]) == 65
    assert resp[1:3] == b"\x51\x10" and h.last_echo is True and h.framing == DeltaS.DROP
    h.write_stream(bytes([0xCC, 0x60, 0x20, 0x00, 0x00, 1, 2, 3]))
    assert wrote[-1][:8] == bytes([0x00, 0x60, 0x20, 0x00, 0x00, 1, 2, 3]) and len(wrote[-1]) == 65
    rows = h.diagnostics()
    assert any("no report id, 0xCC dropped" in r for r in rows) and any("OUT 00-51-10" in r for r in rows)


def test_without_a_report_id_0xcc_kept_is_tried_when_dropping_it_gets_no_answer(monkeypatch):
    h, wrote = _unnumbered(monkeypatch, lambda w: w[1] == 0xCC)
    resp = h.write_for_response(bytes([0xCC, 0x51, 0x10, 0x00, 0x00, 0x01]))
    assert [w[:3] for w in wrote] == [bytes([0, 0x51, 0x10]), bytes([0, 0xCC, 0x51])]
    assert all(len(w) == 65 for w in wrote)
    assert resp[1:3] == b"\x51\x10" and h.framing == DeltaS.KEEP
    h.write_for_response(bytes([0xCC, 0x60, 0x10, 0x00, 0x00, 0x00]))     # found: no second try
    assert wrote[-1][:3] == bytes([0, 0xCC, 0x60]) and len(wrote) == 3


def test_a_headset_that_answers_neither_framing_is_reported(monkeypatch):
    h, wrote = _unnumbered(monkeypatch, lambda w: False)
    with pytest.raises(HeadsetError):
        h.write_for_response(bytes([0xCC, 0x51, 0x10]))
    assert len(wrote) == 2 and h.framing is None and h.last_echo is False


def test_his_three_interfaces_pick_the_control_one(monkeypatch):
    """FrenchThylacine's Delta S: three hidraw nodes, only interface 1.4 has an output report (64 bytes, no id)."""
    from ghelper_linux.backend.peripherals import provider as prov
    nodes = [SimpleNamespace(node=f"/dev/hidraw{n}", vid=0x0B05, pid=0x1943, fake=True, sys="", interface=i,
                             name="Asus ROG DELTA S", reports=hid.Reports(output=o, input={0x00: 64}))
             for n, i, o in ((6, "1.3", {}), (7, "1.4", {0x00: 64}), (8, "1.5", {}))]
    monkeypatch.setattr(prov.hid, "find_all", lambda *a, **k: list(nodes))
    monkeypatch.setattr(channel, "RESPONDER", lambda d, p: bytes(p[:4]))
    p = Peripherals({})
    p.scan()
    hs = p.headset_snapshot()
    assert [h.path for h in hs] == ["/dev/hidraw7"] and not hs[0].numbered
    p.close()

def test_headset_sync_follows_its_own_setting(fx):
    p = Peripherals({})
    p.scan()
    h = p.headset_snapshot()[0]
    p.sync_headsets_with_aura(1, (1, 2, 3))
    assert h.mode == LightMode.STATIC                    # off by default
    p.set_headset_aura_sync(True)
    p.sync_headsets_with_aura(1, (1, 2, 3))
    assert (h.mode, h.color, p.cfg["headset_aura_sync"]) == (LightMode.BREATHING, (1, 2, 3), 1)
    p.close()


def test_diagnostics_list_the_headset(fx, monkeypatch):
    from ghelper_linux.backend import diagnostics
    from ghelper_linux.backend.peripherals import provider
    monkeypatch.setattr(provider, "_instance", Peripherals({}))
    provider._instance.scan()
    rows = diagnostics._headsets()
    assert any("1943" in r and "0xcc:63" in r for r in rows)
    assert any("ROG Delta S on /dev/hidraw22" in r for r in rows) and "opened: yes" in rows
    provider._instance.close()


# ------------------------------------------------------------------------------------------ UI
@pytest.mark.parametrize("fixture", ["gu605cw_mice", "gu605cw"])
def test_headset_window_builds(fixture):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=ROOT)
    with tempfile.TemporaryDirectory() as shots:
        code = ("import sys; from ghelper_linux.simulate import run; "
                f"sys.exit(run({fixture!r}, {shots!r}, ['headset']))")
        r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr[-3000:]
        assert os.listdir(shots) == [f"{fixture}-headset.png"], r.stderr[-3000:]
