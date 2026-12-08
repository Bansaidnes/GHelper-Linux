"""hidraw transport: descriptor parsing, device discovery from fake sysfs, packet padding."""
from ghelper_linux import hid, sysfs

# Vendor page with feature report 0x5D (127 bytes) and output report 0x5A (63 bytes)
DESC = bytes([0x06, 0x31, 0xFF, 0x09, 0x76, 0xA1, 0x01,
              0x85, 0x5D, 0x75, 0x08, 0x95, 0x7F, 0xB1, 0x02,
              0x85, 0x5A, 0x95, 0x3F, 0x91, 0x02, 0xC0])


def test_parse_descriptor():
    r = hid.parse_descriptor(DESC)
    assert r.feature == {0x5D: 127} and r.output == {0x5A: 63} and r.usage_page == 0xFF31


def test_find_and_fake_write(tmp_path, monkeypatch):
    d = tmp_path / "sys/class/hidraw/hidraw7/device"
    d.mkdir(parents=True)
    (d / "uevent").write_text("HID_ID=0003:00000B05:000019B6\nHID_NAME=ITE Tech. Inc. ITE Device(8910)\n")
    (d / "report_descriptor").write_bytes(DESC)
    monkeypatch.setattr(sysfs, "ROOT", str(tmp_path))
    hid.FAKE_LOG.clear()
    dev = hid.find(hid.ASUS_VID, [0x1A30, 0x19B6], report_id=0x5D)
    assert dev and dev.node == "/dev/hidraw7" and dev.pid == 0x19B6
    assert hid.find(hid.ASUS_VID, [0x193B]) is None
    dev.set_feature(bytes([0x5D, 0xB9]))
    node, kind, data = hid.FAKE_LOG[-1]
    assert kind == "feature" and len(data) == 128 and data[:2] == b"\x5d\xb9"


def test_ioctl_numbers():
    assert hid.HIDIOCSFEATURE(128) == 0xC0804806 and hid.HIDIOCGFEATURE(64) == 0xC0404807
