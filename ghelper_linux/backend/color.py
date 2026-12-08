"""Colour maths and a small ICC v2 writer for matrix/TRC display profiles (pure Python, no numpy, no lcms).

What the app needs from it (G-Helper's gamut and colour-temperature controls, done with ICC profiles):

* the panel's real primaries (EDID) -> a display profile that makes colour-managed sRGB content accurate
  ("sRGB" gamut; the clamp), or treats untagged content as DCI-P3 ("DCIP3"), or leaves the panel unmanaged
  ("Native", no profile at all);
* colour temperature as per-channel gains in a VCGT tag (applied by KWin, colord/gnome-settings-daemon).

Profile model. A display profile describes the panel: linear device RGB -> XYZ. The compositor converts sRGB
content with  dev = M_profile^-1 * M_sRGB * rgb.  Writing M_profile = M_sRGB * M_T^-1 * M_panel makes the panel
show untagged content as colour space T:  panel_out = M_panel * dev = M_T * rgb.   T = sRGB gives M_panel (the
accurate profile), T = the panel itself gives M_sRGB (no gamut mapping), T = P3 gives the P3 emulation."""
from __future__ import annotations

import hashlib
import struct
import time
from dataclasses import dataclass

Vec = tuple[float, float, float]
Mat = tuple[Vec, Vec, Vec]
XY = tuple[float, float]

D50: Vec = (0.9642, 1.0, 0.8249)
D65_XY: XY = (0.3127, 0.3290)


# ---------------------------------------------------------------- linear algebra (3x3)
def mat_vec(m: Mat, v: Vec) -> Vec:
    return tuple(sum(m[i][j] * v[j] for j in range(3)) for i in range(3))  # type: ignore[return-value]


def mat_mul(a: Mat, b: Mat) -> Mat:
    return tuple(tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3))  # type: ignore


def mat_inv(m: Mat) -> Mat:
    (a, b, c), (d, e, f), (g, h, i) = m
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    if abs(det) < 1e-12:
        raise ValueError("singular matrix")
    return (((e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det),
            ((f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det),
            ((d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det))


def transpose(m: Mat) -> Mat:
    return tuple(tuple(m[j][i] for j in range(3)) for i in range(3))  # type: ignore[return-value]


IDENTITY: Mat = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
BRADFORD: Mat = ((0.8951, 0.2664, -0.1614), (-0.7502, 1.7135, 0.0367), (0.0389, -0.0685, 1.0296))


def xy_to_xyz(xy: XY, y: float = 1.0) -> Vec:
    x, yy = xy
    return (x * y / yy, y, (1 - x - yy) * y / yy)


def adaptation(src_white: Vec, dst_white: Vec) -> Mat:
    """Bradford chromatic adaptation matrix (XYZ under src_white -> XYZ under dst_white)."""
    s, d = mat_vec(BRADFORD, src_white), mat_vec(BRADFORD, dst_white)
    scale: Mat = ((d[0] / s[0], 0.0, 0.0), (0.0, d[1] / s[1], 0.0), (0.0, 0.0, d[2] / s[2]))
    return mat_mul(mat_inv(BRADFORD), mat_mul(scale, BRADFORD))


# ---------------------------------------------------------------- colour spaces
@dataclass(frozen=True)
class Primaries:
    red: XY
    green: XY
    blue: XY
    white: XY = D65_XY

    def matrix(self) -> Mat:
        """Linear RGB -> XYZ (columns are the primaries scaled so that RGB (1,1,1) is the white at Y = 1)."""
        cols = [xy_to_xyz(p) for p in (self.red, self.green, self.blue)]
        m = transpose(tuple(cols))  # type: ignore[arg-type]
        s = mat_vec(mat_inv(m), xy_to_xyz(self.white))
        return tuple(tuple(m[i][j] * s[j] for j in range(3)) for i in range(3))  # type: ignore[return-value]

    def triangle(self) -> list[XY]:
        return [self.red, self.green, self.blue]


SRGB = Primaries((0.640, 0.330), (0.300, 0.600), (0.150, 0.060))
DCI_P3 = Primaries((0.680, 0.320), (0.265, 0.690), (0.150, 0.060))      # P3 primaries, D65 white (Display P3)


def from_edid(e) -> Primaries:
    return Primaries(e.red, e.green, e.blue, e.white)


def _area(poly: list[XY]) -> float:
    return abs(sum(poly[i][0] * poly[(i + 1) % len(poly)][1] - poly[(i + 1) % len(poly)][0] * poly[i][1]
                   for i in range(len(poly)))) / 2


def _clip(subject: list[XY], clip: list[XY]) -> list[XY]:
    """Sutherland-Hodgman: subject polygon clipped to a convex clip polygon."""
    if _area(clip) == 0:
        return []
    sign = 1 if sum((clip[(i + 1) % len(clip)][0] - clip[i][0]) * (clip[(i + 2) % len(clip)][1] - clip[(i + 1) % len(clip)][1])
                    - (clip[(i + 1) % len(clip)][1] - clip[i][1]) * (clip[(i + 2) % len(clip)][0] - clip[(i + 1) % len(clip)][0])
                    for i in range(len(clip))) > 0 else -1

    def inside(p, a, b):
        return sign * ((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) >= -1e-12

    def cross(p, q, a, b):
        x1, y1, x2, y2, x3, y3, x4, y4 = p[0], p[1], q[0], q[1], a[0], a[1], b[0], b[1]
        den = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
        if abs(den) < 1e-18:
            return q
        t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / den
        return (x1 + t * (x2 - x1), y1 + t * (y2 - y1))

    out = subject
    for i in range(len(clip)):
        a, b = clip[i], clip[(i + 1) % len(clip)]
        inp, out = out, []
        if not inp:
            break
        prev = inp[-1]
        for cur in inp:
            if inside(cur, a, b):
                if not inside(prev, a, b):
                    out.append(cross(prev, cur, a, b))
                out.append(cur)
            elif inside(prev, a, b):
                out.append(cross(prev, cur, a, b))
            prev = cur
    return out


def coverage(panel: Primaries, target: Primaries) -> float:
    """Share of the target gamut triangle (CIE xy) that lies inside the panel's triangle, 0..1."""
    inter = _clip(target.triangle(), panel.triangle())
    return _area(inter) / _area(target.triangle()) if len(inter) >= 3 else 0.0


def area_ratio(a: Primaries, b: Primaries) -> float:
    return _area(a.triangle()) / _area(b.triangle())


SUPPORT_COVERAGE = 0.97     # a gamut mode is offered when the panel covers this much of it


def supported_gamuts(panel: Primaries) -> list[str]:
    """Gamut names ('native', 'srgb', 'dcip3') this panel can show. sRGB only when the panel is clearly wider
    than sRGB (otherwise it already is sRGB and Native says it all)."""
    out = ["native"]
    if coverage(panel, SRGB) >= SUPPORT_COVERAGE and area_ratio(panel, SRGB) > 1.08:
        out.append("srgb")
        if coverage(panel, DCI_P3) >= SUPPORT_COVERAGE:
            out.append("dcip3")
    return out


# ---------------------------------------------------------------- colour temperature
def cct_to_xy(kelvin: float) -> XY:
    """Chromaticity of a white at this correlated colour temperature: CIE daylight locus above 4000 K,
    Planckian locus (Kim et al. cubic spline) below."""
    t = float(min(max(kelvin, 1700.0), 25000.0))
    if t >= 4000:
        if t <= 7000:
            x = -4.6070e9 / t ** 3 + 2.9678e6 / t ** 2 + 0.09911e3 / t + 0.244063
        else:
            x = -2.0064e9 / t ** 3 + 1.9018e6 / t ** 2 + 0.24748e3 / t + 0.237040
        y = -3.000 * x * x + 2.870 * x - 0.275
    else:
        x = -0.2661239e9 / t ** 3 - 0.2343589e6 / t ** 2 + 0.8776956e3 / t + 0.179910
        if t < 2222:
            y = -1.1063814 * x ** 3 - 1.34811020 * x ** 2 + 2.18555832 * x - 0.20219683
        else:
            y = -0.9549476 * x ** 3 - 1.37418593 * x ** 2 + 2.09137015 * x - 0.16748867
    return (x, y)


NEUTRAL_K = 6500


def temperature_gains(panel: Primaries, kelvin: float, neutral: float = NEUTRAL_K, gamma: float = 2.2) -> Vec:
    """Per-channel gains (on encoded values, max 1.0) that move the panel white from `neutral` to `kelvin`."""
    inv = mat_inv(panel.matrix())
    want = mat_vec(inv, xy_to_xyz(cct_to_xy(kelvin)))
    ref = mat_vec(inv, xy_to_xyz(cct_to_xy(neutral)))
    lin = [max(1e-3, w / r) if r > 1e-9 else 1.0 for w, r in zip(want, ref)]
    peak = max(lin)
    return tuple(min(1.0, (g / peak) ** (1.0 / gamma)) for g in lin)  # type: ignore[return-value]


# ---------------------------------------------------------------- ICC v2 writer
def _s15(v: float) -> bytes:
    return struct.pack(">i", int(round(v * 65536.0)))


def _xyz_tag(v: Vec) -> bytes:
    return b"XYZ \0\0\0\0" + b"".join(_s15(c) for c in v)


def _text_tag(s: str) -> bytes:
    return b"text\0\0\0\0" + s.encode("ascii", "replace") + b"\0"


def _desc_tag(s: str) -> bytes:
    a = s.encode("ascii", "replace") + b"\0"
    return (b"desc\0\0\0\0" + struct.pack(">I", len(a)) + a + struct.pack(">II", 0, 0) + struct.pack(">HB", 0, 0)
            + b"\0" * 67)


def srgb_eotf(v: float) -> float:
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _curv_tag(entries: int = 1024) -> bytes:
    """'curv' table of the sRGB transfer function (encoded -> linear)."""
    vals = [round(srgb_eotf(i / (entries - 1)) * 65535) for i in range(entries)]
    return b"curv\0\0\0\0" + struct.pack(">I", entries) + struct.pack(f">{entries}H", *vals)


def _chad_tag(m: Mat) -> bytes:
    return b"sf32\0\0\0\0" + b"".join(_s15(c) for row in m for c in row)


def _vcgt_tag(gains: Vec, entries: int = 256) -> bytes:
    """Video card gamma table: out = gain * in, per channel (16-bit entries)."""
    body = b"vcgt\0\0\0\0" + struct.pack(">IHHH", 0, 3, entries, 2)
    for g in gains:
        body += struct.pack(f">{entries}H", *(round(min(1.0, g * i / (entries - 1)) * 65535) for i in range(entries)))
    return body


def profile_matrix(panel: Primaries, target: str = "native") -> Mat:
    """M_profile (linear device RGB -> XYZ, D65-ish white) for a gamut mode: see the module docstring."""
    m_panel, m_srgb = panel.matrix(), SRGB.matrix()
    if target == "srgb":
        return m_panel
    if target == "dcip3":
        return mat_mul(m_srgb, mat_mul(mat_inv(DCI_P3.matrix()), m_panel))
    return m_srgb                       # native: sRGB content shows with the panel's own primaries


def build_profile(panel: Primaries, target: str = "native", gains: Vec | None = None,
                  description: str = "G-Helper Linux display profile", when: float | None = None) -> bytes:
    """ICC v2 matrix/TRC display profile for the panel in gamut mode `target` ('native', 'srgb', 'dcip3'),
    with an optional VCGT for colour temperature."""
    m = profile_matrix(panel, target)
    white = mat_vec(m, (1.0, 1.0, 1.0))
    chad = adaptation(white, D50)
    cols = [mat_vec(chad, tuple(m[i][c] for i in range(3))) for c in range(3)]   # colorants adapted to D50
    curv = _curv_tag()
    tags: list[tuple[bytes, bytes]] = [
        (b"desc", _desc_tag(description)),
        (b"cprt", _text_tag("Public domain. Generated by G-Helper Linux.")),
        (b"wtpt", _xyz_tag(D50)),
        (b"chad", _chad_tag(chad)),
        (b"rXYZ", _xyz_tag(cols[0])), (b"gXYZ", _xyz_tag(cols[1])), (b"bXYZ", _xyz_tag(cols[2])),
        (b"rTRC", curv), (b"gTRC", curv), (b"bTRC", curv),
    ]
    if gains is not None and any(g < 0.9999 for g in gains):
        tags.append((b"vcgt", _vcgt_tag(gains)))
    # tag table; identical tag data is shared (the three curves)
    n = len(tags)
    off = 128 + 4 + 12 * n
    table, blobs, seen = b"", b"", {}
    for sig, data in tags:
        if data in seen:
            o = seen[data]
        else:
            o = off + len(blobs)
            seen[data] = o
            blobs += data + b"\0" * (-len(data) % 4)
        table += sig + struct.pack(">II", o, len(data))
    body = struct.pack(">I", n) + table + blobs
    t = time.gmtime(when if when is not None else time.time())
    header = bytearray(128)
    struct.pack_into(">I4sI4s4s4s", header, 0, 128 + len(body), b"lcms", 0x02400000, b"mntr", b"RGB ", b"XYZ ")
    struct.pack_into(">6H", header, 24, t.tm_year, t.tm_mon, t.tm_mday, t.tm_hour, t.tm_min, t.tm_sec)
    header[36:40] = b"acsp"
    struct.pack_into(">I", header, 64, 0)                         # perceptual
    header[68:80] = b"".join(_s15(c) for c in D50)
    header[80:84] = b"ghlp"
    data = bytes(header) + body
    # profile ID: MD5 of the profile with flags, intent and the ID field zeroed (ICC.1 header rules)
    z = bytearray(data)
    z[44:48] = bytes(4)
    z[64:68] = bytes(4)
    z[84:100] = bytes(16)
    out = bytearray(data)
    out[84:100] = hashlib.md5(bytes(z)).digest()
    return bytes(out)


# ---------------------------------------------------------------- reading (tests, sanity checks)
def read_tags(data: bytes) -> dict[str, bytes]:
    if len(data) < 132 or data[36:40] != b"acsp":
        raise ValueError("not an ICC profile")
    n = struct.unpack_from(">I", data, 128)[0]
    tags = {}
    for i in range(n):
        sig, off, size = struct.unpack_from(">4sII", data, 132 + 12 * i)
        tags[sig.decode("ascii")] = data[off:off + size]
    return tags


def read_xyz(tag: bytes) -> Vec:
    return tuple(struct.unpack_from(">i", tag, 8 + 4 * i)[0] / 65536.0 for i in range(3))  # type: ignore[return-value]


def read_vcgt(tag: bytes) -> list[list[int]]:
    kind, ch, n, size = struct.unpack_from(">IHHH", tag, 8)
    if kind != 0 or size != 2:
        raise ValueError("unsupported vcgt")
    return [list(struct.unpack_from(f">{n}H", tag, 18 + c * n * 2)) for c in range(ch)]


def profile_id(data: bytes) -> str:
    return data[84:100].hex()


def kelvin_of(xy: XY) -> float:
    """McCamy's approximation, for display and tests."""
    n = (xy[0] - 0.3320) / (0.1858 - xy[1])
    return 449 * n ** 3 + 3525 * n ** 2 + 6823.3 * n + 5520.33

