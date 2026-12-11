"""hidraw transport for ASUS USB/I2C HID devices (Aura keyboards, AniMe/Slash, Ally, XG Mobile, mice,
keyboards, headsets), the Linux counterpart of G-Helper's app/USB/AsusHid.cs (HidSharp).

Devices are found the way upstream does it: USB vendor 0x0B05 (or another vendor), product id in a
list, and the wanted feature/input report id present in the HID report descriptor.

    from ghelper_linux import hid
    dev = hid.find(0x0B05, [0x19B6, 0x1A30], report_id=0x5D)
    if dev:
        dev.set_feature(bytes([0x5D, 0xB9]))

Access needs the udev rule packaging/70-ghelper-linux-hid.rules (uaccess on ASUS hidraw nodes).
Tests: GHELPER_SYSFS_ROOT fixtures may contain /sys/class/hidraw/hidrawN/device/{uevent,report_descriptor};
writes then go to a FakeDevice log instead of /dev (see FAKE_LOG).
"""
from __future__ import annotations

import errno
import fcntl
import os
import re
from dataclasses import dataclass, field

from . import sysfs

ASUS_VID = 0x0B05
FAKE_LOG: list[tuple[str, str, bytes]] = []   # (devnode, "feature"|"output", data) when running on fixtures
FEATURE_RESPONDER = None   # fixtures: (device, report id, length) -> a feature report answer, or None


class HidError(RuntimeError):
    pass


def _ioc(direction: int, nr: int, size: int) -> int:
    return (direction << 30) | (size << 16) | (ord("H") << 8) | nr


def HIDIOCSFEATURE(n: int) -> int:  # noqa: N802 - kernel macro names
    return _ioc(3, 0x06, n)


def HIDIOCGFEATURE(n: int) -> int:  # noqa: N802
    return _ioc(3, 0x07, n)


# ---------------------------------------------------------------- report descriptor
@dataclass
class Reports:
    """Report ids with their payload sizes in bytes (without the id byte)."""
    input: dict[int, int] = field(default_factory=dict)
    output: dict[int, int] = field(default_factory=dict)
    feature: dict[int, int] = field(default_factory=dict)
    usage_page: int = 0


def parse_descriptor(desc: bytes) -> Reports:
    """Minimal HID report-descriptor parser: report ids and sizes per main item type."""
    r = Reports()
    bits: dict[str, dict[int, int]] = {"input": {}, "output": {}, "feature": {}}
    size = count = rid = 0
    i = 0
    while i < len(desc):
        b = desc[i]
        if b == 0xFE:                               # long item
            i += 3 + (desc[i + 1] if i + 1 < len(desc) else 0)
            continue
        n = (0, 1, 2, 4)[b & 3]
        val = int.from_bytes(desc[i + 1:i + 1 + n], "little")
        tag = b & 0xFC
        if tag == 0x04 and not r.usage_page:        # Usage Page (first one = top-level collection)
            r.usage_page = val
        elif tag == 0x74:                           # Report Size
            size = val
        elif tag == 0x94:                           # Report Count
            count = val
        elif tag == 0x84:                           # Report ID
            rid = val
        elif tag in (0x80, 0x90, 0xB0):             # Input / Output / Feature
            kind = {0x80: "input", 0x90: "output", 0xB0: "feature"}[tag]
            bits[kind][rid] = bits[kind].get(rid, 0) + size * count
        i += 1 + n
    for kind, d in bits.items():
        setattr(r, kind, {k: (v + 7) // 8 for k, v in d.items()})
    return r


# ---------------------------------------------------------------- devices
@dataclass
class Device:
    node: str                    # /dev/hidrawN
    sys: str                     # /sys/class/hidraw/hidrawN (logical)
    bus: int
    vid: int
    pid: int
    name: str
    reports: Reports
    interface: str = ""          # e.g. "1.0" usb interface, for multi-interface devices

    def __repr__(self):
        return f"<hid {self.node} {self.vid:04x}:{self.pid:04x} {self.name!r} feature={sorted(self.reports.feature)}>"

    @property
    def fake(self) -> bool:
        return bool(sysfs.ROOT)

    def has_report(self, rid: int) -> bool:
        return rid in self.reports.feature or rid in self.reports.input or rid in self.reports.output

    def feature_len(self, rid: int, default: int = 64) -> int:
        return self.reports.feature.get(rid, default - 1) + 1

    def _open(self, flags=os.O_RDWR):
        try:
            return os.open(self.node, flags | os.O_NONBLOCK)
        except OSError as e:
            if e.errno in (errno.EACCES, errno.EPERM):
                raise HidError(f"No permission for {self.node}: install the udev rule (install.sh)") from e
            raise HidError(f"{self.node}: {e.strerror}") from e

    def set_feature(self, data: bytes, pad: bool = True):
        """Send a feature report; data[0] is the report id. Padded to the descriptor's length."""
        data = bytes(data)
        if pad:
            n = self.feature_len(data[0], len(data))
            data = data.ljust(n, b"\0")
        if self.fake:
            FAKE_LOG.append((self.node, "feature", data))
            return
        fd = self._open()
        try:
            fcntl.ioctl(fd, HIDIOCSFEATURE(len(data)), data)
        except OSError as e:
            raise HidError(f"{self.node} set feature {data[0]:#04x}: {e.strerror}") from e
        finally:
            os.close(fd)

    def get_feature(self, rid: int, length: int | None = None) -> bytes:
        n = length or self.feature_len(rid)
        if self.fake:
            answer = FEATURE_RESPONDER(self, rid, n) if FEATURE_RESPONDER else None
            return answer or bytes([rid]) + b"\0" * (n - 1)
        buf = bytearray(n)
        buf[0] = rid
        fd = self._open()
        try:
            got = fcntl.ioctl(fd, HIDIOCGFEATURE(n), buf, True)
        except OSError as e:
            raise HidError(f"{self.node} get feature {rid:#04x}: {e.strerror}") from e
        finally:
            os.close(fd)
        return bytes(buf[:got if isinstance(got, int) and got > 0 else n])

    def write(self, data: bytes):
        """Output report (interrupt OUT / SET_REPORT output); data[0] is the report id."""
        if self.fake:
            FAKE_LOG.append((self.node, "output", bytes(data)))
            return
        fd = self._open(os.O_WRONLY)
        try:
            os.write(fd, bytes(data))
        except OSError as e:
            raise HidError(f"{self.node} write: {e.strerror}") from e
        finally:
            os.close(fd)

    def read(self, length: int = 64, timeout_ms: int = 100) -> bytes | None:
        """One input report, or None on timeout."""
        if self.fake:
            return None
        import select
        fd = self._open(os.O_RDONLY)
        try:
            ready, _, _ = select.select([fd], [], [], timeout_ms / 1000)
            return os.read(fd, length) if ready else None
        except OSError as e:
            raise HidError(f"{self.node} read: {e.strerror}") from e
        finally:
            os.close(fd)


def _uevent(path: str) -> dict:
    out = {}
    for line in (sysfs.read(path, "") or "").splitlines():
        k, _, v = line.partition("=")
        out[k] = v
    return out


def devices() -> list[Device]:
    out = []
    for d in sysfs.glob("/sys/class/hidraw/hidraw*"):
        ev = _uevent(f"{d}/device/uevent")
        m = re.match(r"([0-9A-Fa-f]+):([0-9A-Fa-f]+):([0-9A-Fa-f]+)", ev.get("HID_ID", ""))
        if not m:
            continue
        try:
            with open(sysfs.p(f"{d}/device/report_descriptor"), "rb") as f:
                desc = f.read()
        except OSError:
            desc = b""
        iface = ""
        try:   # .../usb1/1-8/1-8:1.0/0003:0B05:19B6.0001/hidraw/hidraw3 -> "1.0"
            real = os.path.realpath(sysfs.p(f"{d}/device"))
            mi = re.search(r":(\d+\.\d+)/[0-9A-F]{4}:[0-9A-F]{4}:[0-9A-F]{4}\.[0-9A-F]{4}$", real)
            iface = mi.group(1) if mi else ""
        except OSError:
            pass
        name = d.rsplit("/", 1)[1]
        out.append(Device(f"/dev/{name}", d, int(m.group(1), 16), int(m.group(2), 16), int(m.group(3), 16),
                          ev.get("HID_NAME", ""), parse_descriptor(desc), iface))
    return out


def find_all(vid: int = ASUS_VID, pids=None, report_id: int | None = None, min_feature_len: int = 0) -> list[Device]:
    """Devices matching vendor, product ids (any if None) and having a report id (feature, input or output)."""
    res = []
    for d in devices():
        if d.vid != vid or (pids is not None and d.pid not in pids):
            continue
        if report_id is not None and not d.has_report(report_id):
            continue
        if min_feature_len and report_id is not None and d.feature_len(report_id, 0) < min_feature_len:
            continue
        res.append(d)
    return res


def find(vid: int = ASUS_VID, pids=None, report_id: int | None = None, min_feature_len: int = 0) -> Device | None:
    """First match, in the order of `pids` (upstream picks the first PID from its list that exists)."""
    found = find_all(vid, pids, report_id, min_feature_len)
    if pids is not None:
        order = {p: i for i, p in enumerate(pids)}
        found.sort(key=lambda d: order.get(d.pid, 1 << 30))
    return found[0] if found else None
