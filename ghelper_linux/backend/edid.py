"""EDID parsing for the built-in panel: native primaries and white point (colour profiles), gamma, size, name,
and HDR capability. Reads /sys/class/drm/card*-eDP-*/edid (GHELPER_SYSFS_ROOT aware, like the rest of the app).

Only the base block and the CTA-861 extension are looked at; everything is optional and a damaged EDID yields
None rather than an exception."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

HEADER = bytes.fromhex("00ffffffffffff00")
PANEL_RE = re.compile(r"^card\d+-((?:eDP|LVDS|DSI)-\d+)$")


@dataclass
class Edid:
    manufacturer: str = ""
    product: int = 0
    serial: int = 0
    name: str = ""                       # monitor name descriptor (0xFC), e.g. "ATNA60DL01-0"
    width_mm: int = 0
    height_mm: int = 0
    gamma: float = 2.2
    # CIE 1931 xy chromaticities as the panel reports them
    red: tuple[float, float] = (0.64, 0.33)
    green: tuple[float, float] = (0.30, 0.60)
    blue: tuple[float, float] = (0.15, 0.06)
    white: tuple[float, float] = (0.3127, 0.3290)
    has_chromaticity: bool = False       # False: the block was all zeros, the numbers above are sRGB defaults
    hdr: bool = False                    # CTA HDR static metadata block with SMPTE ST 2084 (PQ) or HLG
    max_nits: int | None = None          # desired content max luminance from the HDR block
    raw: bytes = field(default=b"", repr=False)

    @property
    def primaries(self):
        return self.red, self.green, self.blue, self.white

    @property
    def id(self) -> str:
        """Stable short id used in profile file names: 'ATN41A3'."""
        return f"{self.manufacturer}{self.product:04X}"


def _chromaticity(b: bytes):
    """10-bit xy values from bytes 0x19..0x22 (EDID 1.4 section 3.7)."""
    lo1, lo2 = b[0x19], b[0x1A]

    def val(hi: int, lo: int) -> float:
        return ((hi << 2) | (lo & 3)) / 1024.0
    rx, ry = val(b[0x1B], lo1 >> 6), val(b[0x1C], lo1 >> 4)
    gx, gy = val(b[0x1D], lo1 >> 2), val(b[0x1E], lo1)
    bx, by = val(b[0x1F], lo2 >> 6), val(b[0x20], lo2 >> 4)
    wx, wy = val(b[0x21], lo2 >> 2), val(b[0x22], lo2)
    return (rx, ry), (gx, gy), (bx, by), (wx, wy)


def parse(data: bytes) -> Edid | None:
    """Parse an EDID blob (128 bytes or more). None when it is not an EDID."""
    if len(data) < 128 or data[:8] != HEADER:
        return None
    e = Edid(raw=bytes(data))
    m = (data[8] << 8) | data[9]
    e.manufacturer = "".join(chr(((m >> s) & 0x1F) + 64) for s in (10, 5, 0))
    e.product = data[10] | (data[11] << 8)
    e.serial = int.from_bytes(data[12:16], "little")
    e.width_mm, e.height_mm = data[0x15] * 10, data[0x16] * 10
    if data[0x17] != 0xFF:
        e.gamma = (data[0x17] + 100) / 100.0
    try:
        r, g, b, w = _chromaticity(data)
    except IndexError:
        r = g = b = w = (0.0, 0.0)
    if all(c[0] > 0 and c[1] > 0 for c in (r, g, b, w)):
        e.red, e.green, e.blue, e.white = r, g, b, w
        e.has_chromaticity = True
    for off in (54, 72, 90, 108):                      # four 18-byte descriptors
        d = data[off:off + 18]
        if d[:3] == b"\x00\x00\x00" and d[3] == 0xFC:
            e.name = d[5:18].split(b"\n")[0].decode("ascii", "replace").strip()
    for blk in range(1, min(data[126] + 1, len(data) // 128)):
        ext = data[blk * 128:(blk + 1) * 128]
        if len(ext) == 128 and ext[0] == 0x02:         # CTA-861
            _cta(ext, e)
    return e


def _cta(ext: bytes, e: Edid):
    end = ext[2]
    i = 4
    while 4 <= i < min(end, 127):
        tag, ln = ext[i] >> 5, ext[i] & 0x1F
        body = ext[i + 1:i + 1 + ln]
        if tag == 7 and body and body[0] == 6 and len(body) >= 3:   # extended tag 6: HDR static metadata
            if body[1] & 0x0C:                         # bit 2 = SMPTE ST 2084, bit 3 = HLG
                e.hdr = True
                if len(body) >= 5 and body[4]:
                    e.max_nits = int(50 * 2 ** (body[4] / 32.0))
        i += 1 + ln


def drm_dir() -> Path:
    return Path(os.environ.get("GHELPER_SYSFS_ROOT", "") + "/sys/class/drm")


def panel_connectors() -> list[str]:
    """Connected internal-panel connector directories, e.g. ['card1-eDP-1']."""
    out = []
    try:
        entries = sorted(drm_dir().iterdir())
    except OSError:
        return out
    for p in entries:
        if PANEL_RE.match(p.name):
            try:
                if (p / "status").read_text().strip() == "connected":
                    out.append(p.name)
            except OSError:
                continue
    return out


def read_panel(connector: str | None = None) -> Edid | None:
    """EDID of the connected built-in panel. Machines with two eDP connectors (hybrid mux) have one that is
    disconnected with an empty edid file: only a connected one with a valid EDID counts. `connector` may be a
    bare name like 'eDP-1' (the compositor's name) to prefer."""
    names = panel_connectors()
    if connector:
        want = re.sub(r"[^a-z0-9]", "", connector.lower())
        names.sort(key=lambda n: re.sub(r"[^a-z0-9]", "", n.split("-", 1)[1].lower()) != want)
    for n in names:
        try:
            e = parse((drm_dir() / n / "edid").read_bytes())
        except OSError:
            continue
        if e:
            return e
    return None
