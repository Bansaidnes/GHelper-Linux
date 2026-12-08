"""AniMe Matrix and Slash: packets against the byte sequences in app/AnimeMatrix/SlashDevice.cs and
AnimeMatrixDevice.cs, geometry invariants, patterns."""
import os

os.environ.setdefault("GHELPER_OFFLINE", "1")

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
