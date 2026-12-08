"""AniMe Matrix and Slash: packets against the byte sequences in app/AnimeMatrix/SlashDevice.cs and
AnimeMatrixDevice.cs, geometry invariants, patterns."""
import os


from ghelper_linux.backend import slash  # noqa: E402


def p(cmd, rid=0x5D):
    return slash.packet(cmd, rid)


def test_slash_packet_shape():
    d = p([0xD2, 0x02, 0x01, 0x08, 0xAC])
    assert len(d) == 128 and d[:6] == bytes([0x5D, 0xD2, 0x02, 0x01, 0x08, 0xAC]) and not any(d[6:])
    assert p([0xC2], 0x5E)[:2] == bytes([0x5E, 0xC2])
    # AppendData never writes the last byte
    assert p([1] * 200)[127] == 0 and p([1] * 200)[126] == 1


def test_slash_custom_sequence_matches_upstream():
    assert slash.CUSTOM_PREAMBLE[0] == bytes.fromhex("D2020108AC")
    assert slash.CUSTOM_PREAMBLE[1] == bytes.fromhex("D3030108ACFFFF0105FFFF")
    assert slash.CUSTOM_PREAMBLE[2] == bytes.fromhex("D4000001AC")
    fr = slash.custom_frame_cmd(bytes(range(1, 8)), 7)
    assert fr == bytes.fromhex("D300000701020304050607")
    assert slash.custom_frame_cmd(bytes(40), 35) == bytes([0xD3, 0, 0, 35]) + bytes(35)


def test_slash_fixed_commands():
    assert slash.INIT == [bytes.fromhex("D7000001AC"), bytes.fromhex("D2020108AB")]
    assert slash.SAVE == bytes.fromhex("D4000001AB")
    assert slash.enabled_cmd(True) == bytes.fromhex("D802000100")
    assert slash.enabled_cmd(False) == bytes.fromhex("D802000180")
    assert slash.WAKE_UP[0] == b"ASUS Tech.Inc." and slash.WAKE_UP[1] == b"\xC2" and slash.WAKE_UP[2] == bytes.fromhex("D1010001")
    assert slash.options_cmd(True, 3, 2) == bytes.fromhex("D3030108ABFF0101" "06" "FF" "FF" "02")
    assert slash.options_cmd(False, 1, 0) == bytes.fromhex("D3030108ABFF0100" "06" "55" "FF" "00")
    assert slash.power_saving_cmd(True, 20) == bytes.fromhex("D500000300" "14")
    assert slash.power_saving_cmd(False, 100) == bytes.fromhex("D500000380" "FF")
    assert slash.on_battery_cmd(True) == bytes.fromhex("D801000100")
    assert slash.on_lid_close_cmd(False) == bytes.fromhex("D80000 02A580".replace(" ", ""))
    a, b = slash.battery_animation_cmds(True)
    assert a == bytes.fromhex("D2020108A3") and b == bytes.fromhex("D3030108A3" "02FF01" "02FF02")
    assert slash.battery_animation_cmds(False)[1][7] == 0x00
    assert slash.mode_fallback_cmd(0x1D) == bytes.fromhex("D30400" "0C01" "1D" "0242" "0313" "0411" "0512" "0613")
    assert slash.record_request(0xA1) == bytes.fromhex("D2020108A1")


def test_slash_modes_order_and_codes():
    names = [m[0] for m in slash.MODES]
    assert names[:5] == ["Bounce", "Slash", "Loading", "BitStream", "Transmission"]
    assert names[15:] == ["Static", "FX1", "FX2", "FX3", "BatteryLevel", "Audio", "Dark"]
    assert slash.IDX["Static"] == 15 and slash.IDX["BatteryLevel"] == 19 and slash.IDX["Dark"] == 21
    assert slash.IDX["AudioSpectrum"] == 22 and len(slash.MODES) == 22
    assert slash.mode_code(slash.IDX["Static"]) == 0x06 and slash.mode_code(slash.IDX["FX2"]) == 0x61
    assert slash.mode_code(slash.IDX["Audio"]) == 0
    assert slash.LABELS[3] == "Bit Stream" and slash.LABELS[12] == "Game Over"


def test_brightness_bytes():
    assert [slash.brightness_byte(i) for i in range(4)] == [0, 85, 170, 255]


def test_battery_pattern():
    assert slash.percentage_pattern(3, 100, 7) == bytes([255] * 7)
    assert slash.percentage_pattern(3, 0, 7) == bytes(7)
    # 50 %: step 14.28 -> bracket 3: last three full, the one above partially lit
    pat = slash.percentage_pattern(3, 50, 7)
    assert pat[4:] == bytes([255] * 3) and 0 < pat[3] < 255 and not any(pat[:3])
    assert len(slash.percentage_pattern(2, 33, 35)) == 35


def test_audio_pattern():
    assert slash.audio_pattern(3, 0, 0, 7) == bytes(7)
    pat = slash.audio_pattern(3, 100, 0, 7)
    assert pat == bytes([0x60] * 7)
    both = slash.audio_pattern(3, 100, 100, 7)
    assert both == bytes([0x60 | 0xF0] * 7)
    assert slash.audio_pattern(1, 50, 0, 7)[6] == 0x20 and slash.audio_pattern(1, 50, 0, 7)[0] == 0


def test_parse_custom():
    assert slash.parse_custom("00-FF-10") == b"\x00\xff\x10" and slash.parse_custom("") == b""


# ---------------------------------------------------------------- AniMe Matrix
import datetime as dt  # noqa: E402

import pytest  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage  # noqa: E402

from ghelper_linux.backend import anime  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QGuiApplication.instance() or QGuiApplication([])


def test_anime_packets_match_upstream():
    assert anime.WAKE_UP[:15] == b"\x5eASUS Tech.Inc." and len(anime.WAKE_UP) == 640
    assert anime.brightness_cmd(3)[:4] == bytes([0x5E, 0xC0, 0x04, 0x03])
    assert anime.display_cmd(True)[:4] == bytes([0x5E, 0xC3, 0x01, 0x00])
    assert anime.display_cmd(False)[3] == 0x80
    assert anime.builtin_enable_cmd(False)[:4] == bytes([0x5E, 0xC4, 0x01, 0x80])
    assert anime.builtin_anim_cmd(0x0A)[:3] == bytes([0x5E, 0xC5, 0x0A])
    assert anime.FLUSH[:3] == bytes([0x5E, 0xC0, 0x03])
    pg = anime.page_cmd(490, bytes([7] * 490))
    assert pg[:7] == bytes([0x5E, 0xC0, 0x02, 0xEB, 0x01, 0xEA, 0x01]) and pg[7:497] == bytes([7] * 490)
    assert anime.builtin_byte(1, 1, 1, 1) == 0x0F and anime.builtin_byte(0, 1, 0, 1) == 0x0A
    assert anime.builtin_byte(1, 0, 1, 0) == 0x05


@pytest.mark.parametrize("product,rows,total", [("GA401IV", 55, 1245), ("GA402XY", 61, 1450), ("GU604VY", 92, 1711)])
def test_geometry_fills_the_led_buffer(product, rows, total):
    m = anime.AnimeMatrix(product)
    # row start at MaxRows is the LED count (GA401 1245, GA402 1449+start, GU604 1711)
    end = m.row_to_linear(m.max_rows)
    if product.startswith("GU604"):
        assert end == 1861 and m.led_count == total     # upstream's own table runs past the buffer; clipped by SetLedLinear
    else:
        assert end in (total, total - 1), (end, total)
    assert m.led_count == total
    # every addressed LED is unique and in range
    seen = set()
    for y in range(m.max_rows):
        for x in range(m.row_first[y], m.row_width[y]):
            a = m.row_start[y] - m.row_first[y] + x
            assert a >= 0 and a not in seen
            seen.add(a)
    pages = m.present_packets()
    assert len(pages) == -(-total // m.update_page) + 1 and pages[-1] == anime.FLUSH


def test_strix_geometry():
    m = anime.AnimeMatrix("G835LX")
    assert m.kind == "STRIX" and m.led_count == 810 and m.width(10) == 6
    assert m.row_to_linear(m.max_rows) == 810


def test_planar_and_diagonal_mapping():
    m = anime.AnimeMatrix("GA402XY")
    assert m.planar(0, 0, 0, 0) == (0, 0) and m.planar(3, 1, 0, 0) == (1, 4)
    assert m.planar(0, 1, 0, 0) == (-1, 1)                  # dx - dy == -1 special case
    m.set_led_planar(5, 20, 200)
    snap = m.led_snapshot()
    assert snap[5][20] == 200 and sum(map(sum, snap)) == 200
    m.set_led_planar(99, 20, 1)                               # out of the row: ignored
    assert sum(map(sum, m.led_snapshot())) == 200


def test_picture_renders_both_rotations():
    img = QImage(40, 40, QImage.Format_RGB32)
    img.fill(QColor(255, 255, 255))
    for rot in (0, 1):
        m = anime.AnimeMatrix("GA402XY", {"matrix_rotation": rot})
        m.generate_picture_frame(img, 0, 0)
        assert sum(1 for v in m.buf if v) > 200
    dark = QImage(40, 40, QImage.Format_RGB32)
    dark.fill(QColor(0, 0, 0))
    m = anime.AnimeMatrix("GA402XY", {"matrix_rotation": 1})
    m.generate_picture_frame(dark, 0, 0)
    assert not any(m.buf)


def test_text_and_clock_draw():
    m = anime.AnimeMatrix("GA402XY", {"matrix_text": "Hi", "matrix_battery": 0}, battery=lambda: 80)
    m.present_text()
    assert any(m.buf)
    m.cfg["matrix_text_running"] = 1
    assert m.set_text() and len(m.frames) > m.max_rows
    m.present_clock(now=dt.datetime(2026, 12, 7, 13, 5, 0))
    assert any(m.buf)
    m.cfg["matrix_clock_battery"] = 1
    m.present_clock(now=dt.datetime(2026, 12, 7, 13, 5, 0))
    assert any(m.buf)


def test_bars_and_spectrogram():
    for prod in ("GA402XY", "G835LX"):
        m = anime.AnimeMatrix(prod)
        m.draw_bar(10, 14)
        assert any(m.buf)
        m.clear()
        m.draw_spectrogram_row(0, [200] * 20)
        assert any(m.buf)


def test_dotnet_format():
    t = dt.datetime(2026, 12, 7, 15, 4, 9)
    assert anime.dotnet_format(t, "HH:mm") == "15:04" and anime.dotnet_format(t, "yy.MM.dd") == "26.12.07"
    assert anime.dotnet_format(t, "h:mm tt") == "3:04 PM" and anime.dotnet_format(t, "dddd d MMM yyyy") == "Monday 7 Dec 2026"
    assert anime.dotnet_format(t, "HH'h'mm") == "15h04"


# ---------------------------------------------------------------- transports on fixtures (never touches /dev)
import subprocess  # noqa: E402
import sys  # noqa: E402

from ghelper_linux import hid, sysfs  # noqa: E402

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "sysfs")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_slash_device_writes_upstream_bytes(monkeypatch):
    monkeypatch.setattr(sysfs, "ROOT", os.path.join(FIX, "gu605cw"))
    dev = slash.detect()
    assert dev and dev.pid == 0x19B6 and dev.feature_len(0x5D) == 128
    hid.FAKE_LOG.clear()
    sd = slash.SlashDevice(dev, long=False)
    sd.set_custom(bytes([1, 2, 3, 4, 5, 6, 7]))
    sent = [d for _n, k, d in hid.FAKE_LOG if k == "feature"]
    assert sent[0][:6].hex() == "5dd2020108ac" and sent[1][:12].hex() == "5dd3030108acffff0105ffff"
    assert sent[2][:6].hex() == "5dd4000001ac" and sent[3][:11].hex() == "5dd3000007010203040506"
    assert all(len(d) == 128 for d in sent) and len(sent) == 4
    hid.FAKE_LOG.clear()
    sd.set_options(True, 2, 3)
    assert hid.FAKE_LOG[-1][2][1:13] == slash.options_cmd(True, 2, 3)


def test_slash_not_detected_without_hid(monkeypatch, tmp_path):
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    assert slash.detect() is None


def test_anime_transport_sends_pages(monkeypatch):
    monkeypatch.setattr(sysfs, "ROOT", os.path.join(FIX, "ga402_anime"))
    m = anime.AnimeMatrix("GA402XY")

    class NoAsusd:
        path = None
    tr = anime.AnimeTransport(NoAsusd(), m)
    assert tr.present and tr.dev.pid == 0x193B and tr.dev.feature_len(0x5E) == 640
    hid.FAKE_LOG.clear()
    m.buf[5] = 99
    tr.present_buffer()
    sent = [d for _n, k, d in hid.FAKE_LOG]
    assert len(sent) == 4 and all(len(d) == 640 for d in sent)
    assert sent[0][:7] == bytes([0x5E, 0xC0, 0x02, 0x01, 0x00, 0xEA, 0x01]) and sent[0][7 + 5] == 99
    assert sent[-1][:3] == bytes([0x5E, 0xC0, 0x03])
    m.display_on = False
    hid.FAKE_LOG.clear()
    tr.present_buffer()
    assert not hid.FAKE_LOG                                  # Present() is skipped while the display is off
    tr.set_display(True)
    tr.set_brightness(2)
    assert hid.FAKE_LOG[-2][2][:4] == bytes([0x5E, 0xC3, 0x01, 0x00]) and hid.FAKE_LOG[-1][2][:4] == bytes([0x5E, 0xC0, 0x04, 0x02])


@pytest.mark.parametrize("fixture,windows", [("gu605cw", ["settings", "slash", "matrix"]),
                                              ("ga402_anime", ["settings", "matrix"]),
                                              ("tuf_fa507", ["settings", "matrix"])])
def test_windows_build_for_matrix(fixture, windows):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=ROOT)
    import tempfile
    with tempfile.TemporaryDirectory() as shots:
        code = f"import sys; from ghelper_linux.simulate import run; sys.exit(run({fixture!r}, {shots!r}, {windows!r}))"
        r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, r.stderr[-3000:]
        assert len(os.listdir(shots)) == len(windows), r.stderr[-3000:]
