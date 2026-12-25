"""The other ASUS headsets (app/Peripherals/Headset/Models): ROG Delta II, Pelta, Clavis, Cetra RGB, Cetra SpeedNova
and Strix Go 2.4. The expected bytes are copied from upstream's .cs files, not from the port."""
import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from ghelper_linux import hid
from ghelper_linux.backend.peripherals import LightMode
from ghelper_linux.backend.peripherals import fake
from ghelper_linux.backend.peripherals.headset import (HEADSETS, PELTA_EQ_PRESETS, CetraRgb, CetraSpeedNova, Clavis,
                                                       DeltaII, HeadsetError, Pelta, StrixGo24, matches)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def stub(cls, output=None, feature=None):
    size = cls.packet_size - 1
    return SimpleNamespace(node="/dev/hidraw98", vid=0x0B05, pid=cls.pid, fake=True, sys="", interface="1.3",
                           name=cls.name, reports=hid.Reports(output=output if output is not None else {0xCC: size},
                                                              input={0xCC: size}, feature=feature or {}),
                           feature_len=lambda rid, default=64: (feature or {}).get(rid, default - 1) + 1)


def make(cls, responder=None, cfg=None):
    """A headset on a stub device answering like upstream's FakeResponse; `.sent` holds every packet."""
    dev = stub(cls)
    h = cls(dev, cfg if cfg is not None else {}, None)
    h.sent = []

    def respond(d, packet):
        h.sent.append(bytes(packet).rstrip(b"\0"))
        if responder is not None:
            return responder(d, packet)
        return None if h.write_only else fake.headset_response(d, packet)
    h.channel.responder = respond
    return h


def test_every_upstream_model_is_registered():
    assert {f"{pid:04x}" for pid in HEADSETS} == {"1943", "195b", "1afa", "1d41", "1b84", "1965", "1ad3", "18d6"}


# ------------------------------------------------------------------------------------------ Delta II (the base)
def test_delta_ii_sync_reads_battery_lighting_and_audio():
    h = make(DeltaII)
    h.synchronize()
    assert h.ready and h.battery == 77 and h.charging
    assert (h.sleep_timer, h.low_battery_warning, h.low_battery_prompt) == (5, 20, True)
    assert (h.mode, h.brightness, h.color) == (LightMode.STATIC, 100, (255, 0, 64))
    assert h.eq_enabled and h.eq_gains == [50, 50, 100, 100, 50, 50, 50, 50, 66, 66]
    assert (h.sidetone_enabled, h.sidetone) == (True, 10)
    assert (h.nc_enabled, h.nc_level) == (True, 1)
    assert h.voice_prompt == 1
    assert h.sent[:2] == [bytes([0xCC, 0x12, 0x07]), bytes([0xCC, 0x12, 0x08])]


def test_delta_ii_lighting_packet_and_led_switch():
    h = make(DeltaII)
    h.ready, h.mode, h.brightness = True, LightMode.OFF, 80
    h.set_lighting(LightMode.BREATHING, (1, 2, 3))
    assert h.sent == [bytes([0xCC, 0x51, 0x10, 0, 0, 0x01]),
                      bytes([0xCC, 0x51, 0x28, 0, 0, 2, 80, 1, 2, 3])]
    h.sent.clear()
    h.set_lighting(LightMode.OFF, (1, 2, 3))
    assert h.sent == [bytes([0xCC, 0x51, 0x10])]       # 51 10 00 00 00, trailing zeros trimmed


def test_delta_ii_equalizer_table_and_every_band():
    h = make(DeltaII)
    h.ready = True
    gains = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    h.set_eq_gains(gains)
    assert h.sent[0] == bytes([0xCC, 0x41, 0x03, 0, 0, 0x01])
    assert h.sent[1] == bytes([0xCC, 0x41, 0x04, 0, 0, *gains])
    assert h.sent[2:] == [bytes([0xCC, 0x41, 0x06, 0, 0, band, g]) for band, g in enumerate(gains)]


def test_delta_ii_sidetone_noise_voice_energy_reset():
    h = make(DeltaII)
    h.ready = True
    h.set_sidetone(True, 30)                            # clamped to MaxSidetone 20
    h.set_noise_reduction(True, 2)
    h.set_voice_prompt(0)
    h.set_energy(30, 10)
    h.reset_to_defaults()
    assert h.sent == [bytes([0xCC, 0x41, 0x11, 0, 0, 1]), bytes([0xCC, 0x61, 0x11, 0, 0, 20]),
                      bytes([0xCC, 0x41, 0x02, 0, 0, 1]), bytes([0xCC, 0x41, 0x10, 0, 0, 2]),
                      bytes([0xCC, 0x41, 0x0A]),
                      bytes([0xCC, 0x51, 0x37, 0, 0, 10, 30, 1]),
                      bytes([0xCC, 0x50, 0x40])]


def test_custom_presets_use_upstream_config_keys():
    cfg = {}
    h = make(DeltaII, cfg=cfg)
    assert h.custom_preset(1) == [50] * 10
    h.save_custom_preset(2, [1] * 10)
    assert cfg == {"headset_eq2_DeltaII": "1,1,1,1,1,1,1,1,1,1"}
    assert h.custom_preset(2) == [1] * 10


def test_a_headset_that_stops_answering_stops_the_sync_at_once():
    h = make(DeltaII, responder=lambda d, p: (bytes(p[:5]) + bytes(59)) if p[1:3] in (b"\x12\x07", b"\x12\x08")
             else None)
    h.synchronize()
    assert h.ready
    assert len(h.sent) == 3                             # battery, charging, then the first unanswered read


# ------------------------------------------------------------------------------------------ Pelta
def test_pelta_has_its_own_scale_presets_and_no_noise_level():
    h = make(Pelta)
    h.ready = True
    assert h.max_eq_gain == 24 and h.max_sidetone == 100 and h.eq_presets is PELTA_EQ_PRESETS
    h.set_noise_reduction(True, 2)
    assert h.sent == [bytes([0xCC, 0x41, 0x02, 0, 0, 1])]
    assert LightMode.RAINBOW not in h.modes


# ------------------------------------------------------------------------------------------ Clavis
def test_clavis_lighting_is_written_black_first_with_apply():
    h = make(Clavis)
    h.ready, h.mode = True, LightMode.STATIC
    h.set_lighting(LightMode.BREATHING, (9, 8, 7))
    pkt = [0xCC, 0x51, 0x28, 0, 0, 2, 1, 0x04, 0, 0]
    assert h.sent == [bytes(pkt[:8]), bytes([0xCC, 0x50, 0x55]), bytes(pkt + [9, 8, 7]), bytes([0xCC, 0x50, 0x55])]


def test_clavis_microphone_type_is_a_dsp_write_kept_in_the_config():
    cfg = {}
    h = make(Clavis, cfg=cfg)
    h.ready = True
    h.set_mic_type(2)
    head = [0xCC, 0x80, 0x00, 0xBA, 0x00, 0x04, 0x2A, 0x0C, 0x20]
    assert h.sent[:2] == [bytes(head + [0x10, 0x04, 2]), bytes(head + [0x0C, 0x04, 0x0C, 0, 0, 0x21])]
    assert cfg == {"headset_mic_Clavis": 2}
    assert not h.has_battery() and not h.has_power_settings and not h.has_equalizer


# ------------------------------------------------------------------------------------------ Cetra RGB
def test_cetra_rgb_is_found_on_its_32_byte_report():
    assert matches(CetraRgb, stub(CetraRgb, output={0xCC: 31}))
    assert matches(CetraRgb, stub(CetraRgb, output={0: 32}))
    assert not matches(CetraRgb, stub(CetraRgb, output={0xCC: 15}))


def test_cetra_rgb_only_writes_and_keeps_its_lighting_in_the_config():
    cfg = {}
    h = make(CetraRgb, cfg=cfg)
    h.synchronize()
    assert h.ready and h.sent == []                     # nothing to read
    h.set_lighting(LightMode.COLOR_CYCLE, (5, 6, 7))
    assert h.sent == [bytes([0xCC, 0x51, 0x28, 0, 0, 4, 1, 0, 0xFF]), bytes([0xCC, 0x50, 0x55])]
    assert all(len(p) <= 32 for p in h.sent)
    assert cfg["headset_mode_CetraRgb"] == 4
    h.sent.clear()
    h.set_lighting(LightMode.OFF, (5, 6, 7))
    assert h.sent == [bytes([0xCC, 0x51, 0x28, 0, 0, 1, 0, 0, 0xFF]), bytes([0xCC, 0x50, 0x55])]
    assert cfg["headset_mode_CetraRgb"] == 0


def test_cetra_rgb_without_report_id_reports_its_unconfirmed_framing():
    h = CetraRgb(stub(CetraRgb, output={0: 32}), {}, None)
    assert "write only, not confirmed" in h.layout()


# ------------------------------------------------------------------------------------------ Cetra SpeedNova
def test_speednova_reads_three_batteries_and_charging_bits():
    h = make(CetraSpeedNova)
    h.synchronize()
    assert (h.battery_left, h.battery_right, h.battery_case, h.battery) == (80, 75, 60, 75)
    assert h.battery_text() == "L 80%  R 75%  Case 60%"
    assert h.parse_charging(bytes([0] * 5 + [2])) and not h.parse_charging(bytes([0] * 5 + [4]))
    assert not h.has_power_settings and h.has_anc and h.has_dirac
    assert (h.effect, h.color) == (LightMode.BREATHING, (255, 0, 64))


def test_speednova_lighting_anc_and_dirac():
    h = make(CetraSpeedNova)
    h.ready, h.mode = True, LightMode.STATIC
    h.set_lighting(LightMode.STROBING, (1, 2, 3))
    h.set_anc_level(True, 3)
    h.set_anc(1)
    h.set_dirac(True)
    assert h.sent == [bytes([0xCC, 0x51, 0x28, 0, 0, 1, 3, 1, 2, 3]), bytes([0xCC, 0x50, 0x55]),
                      bytes([0xCC, 0x41, 0x0D, 0, 0, 1]), bytes([0xCC, 0x41, 0x0C, 0, 0, 3]),
                      bytes([0xCC, 0x41, 0x08, 0, 0, 1]),
                      bytes([0xCC, 0x41, 0x0D, 0, 0, 1]), bytes([0xCC, 0x41, 0x0C, 0, 0, 3]),
                      bytes([0xCC, 0x41, 0x05, 0, 0, 1])]


# ------------------------------------------------------------------------------------------ Strix Go 2.4
class FeatureDev(SimpleNamespace):
    def set_feature(self, data, pad=True):
        self.sets.append(bytes(data))

    def get_feature(self, rid, length=None):
        return self.answer(rid, length)


def strix(answer):
    dev = FeatureDev(node="/dev/hidraw97", vid=0x0B05, pid=StrixGo24.pid, fake=True, sys="", interface="0",
                     name="Strix Go", reports=hid.Reports(feature={0xFF: 63}), sets=[], answer=answer,
                     feature_len=lambda rid, default=64: 64)
    return StrixGo24(dev, {}, None), dev


def test_strix_go_is_found_by_its_0xff_feature_report_only():
    assert matches(StrixGo24, SimpleNamespace(vid=0x0B05, pid=0x18D6, reports=hid.Reports(feature={0xFF: 63})))
    assert not matches(StrixGo24, SimpleNamespace(vid=0x0B05, pid=0x18D6, reports=hid.Reports(feature={0x5A: 63})))


@pytest.mark.parametrize("mv,pct", [(4150, 100), (3900, 75), (3750, 50), (3600, 25), (3300, 10)])
def test_strix_go_battery_from_millivolts(mv, pct):
    def answer(rid, n):
        out = bytearray(n)
        out[0], out[1], out[9], out[11], out[12], out[21], out[22] = 0xFF, 0x1B, 0x0A, mv & 0xFF, mv >> 8, 0x58, 0x02
        return bytes(out)
    h, dev = strix(answer)
    h.read_battery()
    assert h.ready and h.battery == pct and h.charging and h.sleep_timer == 10
    assert dev.sets == [bytes([0xFF, 0x08, 0x00, 0xFD, 0x04, 0x12, 0xF1, 0x03, 0x52, 0x01]).ljust(64, b"\0")]


def test_strix_go_not_ready_without_its_answer_and_no_lighting():
    h, _dev = strix(lambda rid, n: bytes([rid]) + bytes(n - 1))
    h.read_battery()
    assert not h.ready and h.battery == -1
    h.ready = True
    assert h.sync_from_keyboard_aura(1, (1, 2, 3)) is False


def test_strix_go_noise_reduction_and_auto_power_off():
    h, dev = strix(lambda rid, n: bytes([rid]) + bytes(n - 1))
    h.set_noise_reduction(True)
    h.set_energy(0, 30)
    assert [s.rstrip(b"\0") for s in dev.sets] == [
        bytes([0xFF, 0x08, 0x00, 0xFF, 0x04, 0x12, 0xF1, 0x03, 0x52, 0x0D]),
        bytes([0xFF, 0x0A, 0x00, 0xFF, 0x04, 0x12, 0xF1, 0x05, 0x52, 0x0B, 0x08, 0x07])]


def test_unanswered_strix_go_request_raises():
    def broken(rid, n):
        raise hid.HidError("gone")
    h, _dev = strix(broken)
    with pytest.raises(HeadsetError):
        h.set_noise_reduction(False)


# ------------------------------------------------------------------------------------------ window
WINDOW = r"""
import sys
from types import SimpleNamespace
from PySide6.QtWidgets import QApplication
from ghelper_linux import hid
from ghelper_linux.backend.peripherals import fake
from ghelper_linux.backend.peripherals.headset import HEADSETS
from ghelper_linux.ui.headset import HeadsetWindow
app = QApplication([])
fake.install()
for pid, cls in HEADSETS.items():
    feature = {0xFF: 63} if cls.report_id == 0xFF else {}
    out = {} if feature else {0xCC: cls.packet_size - 1}
    dev = hid.Device.__new__(hid.Device)
    dev.__dict__.update(node="/dev/hidraw9", vid=0x0B05, pid=pid, sys="", interface="1.3", name=cls.name,
                        reports=hid.Reports(output=out, input=dict(out), feature=feature))
    h = cls(dev, {}, None)
    h.channel.responder = None if not h.write_only else (lambda d, p: None)
    h.synchronize()
    w = HeadsetWindow(SimpleNamespace(cfg={}), h)
    w.show()
    app.processEvents()
    assert w.height() < 1400, (cls.name, w.height())
    print(cls.name, h.ready, w.height())
"""


def test_every_model_window_builds(tmp_path):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=ROOT, GHELPER_SYSFS_ROOT=str(tmp_path))
    r = subprocess.run([sys.executable, "-c", WINDOW], env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:]
    lines = r.stdout.strip().splitlines()
    assert len(lines) == len(HEADSETS)
    assert all(" True " in line for line in lines), lines


PRESET = WINDOW.split("for pid, cls")[0] + r"""
from ghelper_linux.backend.peripherals.headset import HEADSETS
cls = next(c for c in HEADSETS.values() if getattr(c, "eq_presets", None) and c.report_id != 0xFF)
out = {0xCC: cls.packet_size - 1}
dev = hid.Device.__new__(hid.Device)
dev.__dict__.update(node="/dev/hidraw9", vid=0x0B05, pid=1, sys="", interface="1.3", name=cls.name,
                    reports=hid.Reports(output=out, input=dict(out), feature={}))
h = cls(dev, {}, None)
h.channel.responder = None if not h.write_only else (lambda d, p: None)
h.synchronize()
w = HeadsetWindow(SimpleNamespace(cfg={}), h)
h.send = lambda *a: None
w.run = lambda fn: (fn(), w.visualize())
n = len(h.eq_presets)
w.combo_eq.setCurrentIndex(n); w.on_preset(n)
assert w.combo_eq.currentIndex() == n, w.combo_eq.currentIndex()
w.bands[0].setValue(w.bands[0].maximum()); w.on_band(0)
assert w.combo_eq.currentIndex() == n and h.custom_preset(1) == list(h.eq_gains) and any(h.custom_preset(1))
"""


def test_an_unused_custom_preset_can_be_filled(tmp_path):
    """It is flat like "Default": the selector jumped back there and the change wasn't saved."""
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=ROOT, GHELPER_SYSFS_ROOT=str(tmp_path))
    r = subprocess.run([sys.executable, "-c", PRESET], env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:]
