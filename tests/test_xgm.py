"""XG Mobile dock: packets byte for byte against app/USB/XGM.cs, discovery, padding, and the mode apply."""
import pytest

from ghelper_linux import config, hid, sysfs
from ghelper_linux.backend import aura_proto as P
from ghelper_linux.backend import power, screenpad, xgm

from .test_perf import ctl  # noqa: F401 - controller fixture


def desc(feature_bytes: int) -> bytes:
    """Vendor page, feature report 0x5E of the given size."""
    return bytes([0x06, 0x31, 0xFF, 0x09, 0x76, 0xA1, 0x01, 0x85, 0x5E, 0x75, 0x08,
                  0x96, feature_bytes & 0xFF, feature_bytes >> 8, 0xB1, 0x02, 0xC0])


def dock(tmp_path, monkeypatch, pid=0x1C29, size=299):
    d = tmp_path / "sys/class/hidraw/hidraw4/device"
    d.mkdir(parents=True)
    (d / "uevent").write_text(f"HID_ID=0003:00000B05:0000{pid:04X}\nHID_NAME=ASUS XG Mobile\n")
    (d / "report_descriptor").write_bytes(desc(size))
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    hid.FAKE_LOG.clear()


def test_packets_match_upstream():
    assert xgm.HANDSHAKE[0] == 0x5E and xgm.HANDSHAKE[1:] == b"ASUS Tech.Inc."
    assert xgm.light_cmds(True) == [bytes([0x5E, 0xC5, 0x50]), bytes([0x5E, 0xBD, 0x00, 0x01])]
    assert xgm.light_cmds(False) == [bytes([0x5E, 0xC5, 0x00]), bytes([0x5E, 0xBD, 0x00, 0x00])]
    assert xgm.brightness_cmd(3) == bytes([0x5E, 0xBA, 0xC5, 0xC4, 3])
    assert xgm.init_cmds(False)[:2] == [xgm.HANDSHAKE, bytes([0x5E, 0xE4, 0x02])]
    assert xgm.SHUTDOWN == bytes([0x5E, 0xE4, 0x01]) and xgm.RESET_FAN == bytes([0x5E, 0xD1, 0x02])


def test_fan_packet_and_invalid_curve():
    curve = power.default_curve("turbo", "xgm")
    assert xgm.fan_cmd(curve) == bytes([0x5E, 0xD1, 0x01, *curve])
    assert xgm.fan_cmd([0] * 16) is None and xgm.fan_cmd([1, 2]) is None


def test_light_mode_is_the_aura_message_with_the_dock_id():
    msgs = xgm.light_mode_cmds(P.BREATHE, (255, 0, 0), (0, 0, 255), P.FAST)
    aura = P.aura_message(P.BREATHE, (255, 0, 0), (0, 0, 255), 0xF5)
    assert msgs[0] == bytes([0x5E]) + aura[1:]
    assert msgs[1:] == [bytes([0x5E, 0xB4]), bytes([0x5E, 0xB5])]


def test_found_by_pid_and_300_byte_report(tmp_path, monkeypatch):
    dock(tmp_path, monkeypatch)
    assert xgm.connected()
    assert xgm.set_fan(power.default_curve("balanced", "xgm"))
    node, kind, data = hid.FAKE_LOG[-1]
    assert node == "/dev/hidraw4" and kind == "feature" and len(data) == 300 and data[:3] == b"\x5e\xd1\x01"


@pytest.mark.parametrize("pid,size", [(0x1C29, 63), (0x19B6, 299)])
def test_not_found_with_short_report_or_other_pid(tmp_path, monkeypatch, pid, size):
    dock(tmp_path, monkeypatch, pid, size)
    assert not xgm.connected()
    assert not xgm.set_light(True) and hid.FAKE_LOG == []


def test_xg_connected_attribute(tmp_path, monkeypatch):
    a = tmp_path / "sys/devices/platform/asus-nb-wmi"
    a.mkdir(parents=True)
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    assert not screenpad.xg_connected()
    (a / "egpu_enable").write_text("0\n")
    assert screenpad.xg_connected()                 # no egpu_connected: the switch alone counts
    (a / "egpu_connected").write_text("0\n")
    assert not screenpad.xg_connected()
    (a / "egpu_connected").write_text("1\n")
    assert screenpad.xg_connected()


def test_mode_apply_sends_dock_curve_or_reset(ctl, monkeypatch):  # noqa: F811
    c = ctl()
    sent = []
    monkeypatch.setattr(xgm, "connected", lambda: True)
    monkeypatch.setattr(xgm, "set_fan", lambda curve: sent.append(("fan", list(curve))))
    monkeypatch.setattr(xgm, "reset_fan", lambda: sent.append(("reset",)))
    mc = config.mode_cfg(c.cfg, "turbo")
    mc["auto_apply"] = True
    mc["fan_xgm"] = power.default_curve("turbo", "gpu")
    c.set_mode("turbo")
    assert sent == [("fan", power.default_curve("turbo", "gpu"))]
    sent.clear()
    config.mode_cfg(c.cfg, "silent")["auto_apply"] = False
    c.set_mode("silent")
    assert sent == [("reset",)]


def test_no_dock_no_writes(ctl, monkeypatch):  # noqa: F811
    c = ctl()
    monkeypatch.setattr(xgm, "connected", lambda: False)
    monkeypatch.setattr(xgm, "send", lambda p: pytest.fail("wrote to a missing dock"))
    config.mode_cfg(c.cfg, "turbo")["auto_apply"] = True
    c.set_mode("turbo")


def armoury_egpu(tmp_path, monkeypatch, value="0"):
    a = tmp_path / "sys/class/firmware-attributes/asus-armoury/attributes"
    (a / "egpu_enable").mkdir(parents=True)
    (a / "egpu_enable/current_value").write_text(value + "\n")
    (a / "egpu_enable/possible_values").write_text("0;1;2;3\n")
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    return a


def test_6850m_dock_gets_0x101_on_new_kernels(tmp_path, monkeypatch):
    a = armoury_egpu(tmp_path, monkeypatch)
    assert screenpad.xg_enable_value({}) == 1
    assert screenpad.xg_enable_value({"xgm_special": 1}) == 2       # enum 2 = ACPI 0x101
    (a / "egpu_enable/possible_values").write_text("0;1\n")
    assert screenpad.xg_enable_value({"xgm_special": 1}) == 1       # kernel without the special value


def test_6850m_detected_by_pci_id(tmp_path, monkeypatch):
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    assert not screenpad.xg_special_gpu()
    d = tmp_path / "sys/bus/pci/devices/0000:04:00.0"
    d.mkdir(parents=True)
    for k, v in (("vendor", "0x1002"), ("device", "0x73df"), ("subsystem_vendor", "0x1043")):
        (d / k).write_text(v + "\n")
    assert screenpad.xg_special_gpu()
    (d / "subsystem_vendor").write_text("0x1458\n")                  # a desktop RX 6750 XT is not the dock
    assert not screenpad.xg_special_gpu()


def test_special_value_counts_as_on_and_reboot_flag(tmp_path, monkeypatch):
    a = armoury_egpu(tmp_path, monkeypatch, "2")
    assert screenpad.xg_active()
    (a / "egpu_enable/current_value").write_text("0\n")
    assert not screenpad.xg_active() and not screenpad.pending_reboot()
    (a / "pending_reboot").write_text("1\n")
    assert screenpad.pending_reboot()


def test_6850m_dock_known_from_its_usb_name(tmp_path, monkeypatch):
    dock(tmp_path, monkeypatch)                     # named "ASUS XG Mobile": model unknown
    a = tmp_path / "sys/class/firmware-attributes/asus-armoury/attributes/egpu_enable"
    a.mkdir(parents=True)
    (a / "current_value").write_text("0\n")
    (a / "possible_values").write_text("0;1;2;3\n")
    assert not xgm.special_model() and screenpad.xg_enable_value({}) == 1
    (tmp_path / "sys/class/hidraw/hidraw4/device/uevent").write_text(
        "HID_ID=0003:00000B05:00001A9A\nHID_NAME=ASUSTek Computer Inc. ASUS XG Mobile(GC32)\n")
    assert xgm.special_model() and screenpad.xg_enable_value({}) == 2
