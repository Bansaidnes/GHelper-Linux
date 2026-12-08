"""HID LampArray on ASUS keyboards (G614/G615/G634/G635/G814/G815/G834/G835 and the Slash models), ported from
G-Helper app/USB/AsusLampArray.cs (seerge/g-helper, GPL-3.0). Plain feature reports, so hidraw carries them.

Report ids are relative to a base (0x00 or 0x40): +1 attributes, +2 lamp attributes request, +3 lamp attributes
response, +4 multi-update, +6 control (AutonomousMode).
"""
from __future__ import annotations

import logging
import struct
from dataclasses import dataclass

from .. import hid
from . import aura_proto as P

log = logging.getLogger("ghelper")
FLAG_COMPLETE = 0x01
MULTI_MAX = 8
PURPOSE_CONTROL = 0x01


@dataclass
class Lamp:
    zone: int        # 0 keyboard, 4 lightbar
    t: float         # 0..1 position left -> right within its group
    x: int
    y: int
    binding: int     # HID usage of the key
    purpose: int


def parse_attributes(report: bytes) -> int:
    """LampArrayAttributesReport -> lamp count (0 if implausible)."""
    if len(report) < 3:
        return 0
    count = report[1] | (report[2] << 8)
    return count if 0 < count <= 512 else 0


def lamp_request(rid_base: int, index: int, length: int) -> bytes:
    return bytes([rid_base + 0x02, index & 0xFF, (index >> 8) & 0xFF]).ljust(length, b"\0")


def parse_lamp(resp: bytes) -> tuple[int, int, int, int]:
    """LampAttributesResponseReport -> (x, y, purpose, binding)."""
    x, y = struct.unpack_from("<ii", resp, 3)
    purpose = struct.unpack_from("<I", resp, 19)[0]
    return x, y, purpose, resp[28] if len(resp) > 28 else 0


def build_lamps(raw: list[tuple[int, int, int, int]]) -> list[Lamp]:
    """AsusLampArray.ReadLamps: split into keyboard / bar groups and normalise x within each."""
    kb = [r for r in raw if r[2] & PURPOSE_CONTROL]
    bars = [r for r in raw if not r[2] & PURPOSE_CONTROL]
    kmin, kmax = (min(r[0] for r in kb), max(r[0] for r in kb)) if kb else (0, 0)
    bmin, bmax = (min(r[0] for r in bars), max(r[0] for r in bars)) if bars else (0, 0)
    out = []
    for x, y, purpose, binding in raw:
        key = bool(purpose & PURPOSE_CONTROL)
        lo, hi = (kmin, kmax) if key else (bmin, bmax)
        out.append(Lamp(0 if key else 4, (x - lo) / max(1, hi - lo), x, y, binding, purpose))
    return out


def blend(zones: list[P.Color], off: int, t: float) -> P.Color:
    f = min(1.0, max(0.0, t)) * 3
    a = int(f)
    return P.weighted_average(zones[off + a], zones[off + min(3, a + 1)], f - a)


def zone_colors(lamps: list[Lamp], zones: list[P.Color]) -> list[P.Color]:
    """SetColors: 8 G-Helper zones (0-3 keyboard, 4-7 lightbar) spread over the lamps."""
    return [blend(zones, lp.zone, lp.t) for lp in lamps]


def multi_reports(rid_base: int, colors: list[P.Color]) -> list[bytes]:
    """SendMulti: LampMultiUpdateReport, 8 lamps per report, last one flagged complete."""
    out = []
    for start in range(0, len(colors), MULTI_MAX):
        n = min(MULTI_MAX, len(colors) - start)
        rep = bytearray(3 + MULTI_MAX * 2 + MULTI_MAX * 4)
        rep[0] = rid_base + 0x04
        rep[1] = n
        rep[2] = FLAG_COMPLETE if start + n >= len(colors) else 0
        for i in range(n):
            lamp = start + i
            rep[3 + 2 * i] = lamp & 0xFF
            rep[4 + 2 * i] = lamp >> 8
            c = colors[lamp]
            o = 3 + MULTI_MAX * 2 + 4 * i
            rep[o:o + 4] = bytes([c[0], c[1], c[2], 0xFF])
        out.append(bytes(rep))
    return out


def control_report(rid_base: int, autonomous: bool) -> bytes:
    return bytes([rid_base + 0x06, 0x01 if autonomous else 0x00])


RELEASE_AURA = bytes([P.AURA_ID, 0xC0, 0x04, 0x01, 0x01])     # AsusLampArray.Reset


class LampArray:
    """One LampArray keyboard over hidraw. Probing reads lamp attributes, which needs a SetFeature request
    per lamp, so it only runs in the hidraw backend (never while asusd owns the keyboard)."""

    def __init__(self, dev: hid.Device, rid_base: int):
        self.dev = dev
        self.rid = rid_base
        self.lamps: list[Lamp] = []
        self.controlled = False

    @staticmethod
    def find(pids=None) -> LampArray | None:
        for base in (0x00, 0x40):
            for d in hid.find_all(hid.ASUS_VID, pids or P.MAIN_AURA_PIDS, report_id=base + 0x04):
                if base + 0x06 in d.reports.feature:
                    return LampArray(d, base)
        return None

    def probe(self) -> bool:
        try:
            n = parse_attributes(self.dev.get_feature(self.rid + 0x01))
            length = self.dev.feature_len(self.rid + 0x02)
            raw = []
            for i in range(n):
                self.dev.set_feature(lamp_request(self.rid, i, length))
                raw.append(parse_lamp(self.dev.get_feature(self.rid + 0x03)))
        except hid.HidError as e:
            log.warning("LampArray probe: %s", e)
            return False
        self.lamps = build_lamps(raw)
        return bool(self.lamps)

    def take_control(self, aura_dev: hid.Device | None):
        if aura_dev is not None:
            aura_dev.set_feature(P.MESSAGE_Z13_INIT)
        self.dev.set_feature(control_report(self.rid, True))
        self.dev.set_feature(control_report(self.rid, False))
        self.controlled = True

    def release(self, aura_dev: hid.Device | None):
        self.dev.set_feature(control_report(self.rid, True))
        if aura_dev is not None:
            aura_dev.set_feature(RELEASE_AURA)
        self.controlled = False

    def set_lamps(self, colors: list[P.Color]):
        for rep in multi_reports(self.rid, colors):
            self.dev.set_feature(rep)

    def lamp_tuples(self) -> list[tuple[int, int, int, int]]:
        """(x, y, usage, purpose) for the layout mapper."""
        return [(lp.x, lp.y, lp.binding, lp.purpose) for lp in self.lamps]
