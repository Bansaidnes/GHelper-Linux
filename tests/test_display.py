"""Display workstream: EDID, ICC profiles, visual modes, MiniLED / overdrive / refresh logic, colord, GNOME HDR,
the display service and the Screen / Visual panels (offscreen, KDE tool stubs from tests/fixtures/bin)."""
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from ghelper_linux import desktop
from ghelper_linux.backend import color, color_colord, color_visual, display, edid
from ghelper_linux.backend.display import DisplayError
from ghelper_linux.desktop.base import Desktop

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures" / "sysfs"
GU605 = FIX / "gu605cw"
EDID_BYTES = (GU605 / "sys/class/drm/card1-eDP-1/edid").read_bytes()


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.delenv("GHELPER_DESKTOP", raising=False)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    desktop.reset()
    color_visual.reset()
    yield
    desktop.reset()
    color_visual.reset()


# ---------------------------------------------------------------- EDID
def test_edid_real_panel():
    e = edid.parse(EDID_BYTES)
    assert e.name == "ATNA60DL01-0" and e.manufacturer == "SDC" and (e.width_mm, e.height_mm) == (340, 220)
    assert e.gamma == 2.2 and e.has_chromaticity and not e.hdr
    assert [round(v, 3) for v in e.red + e.green + e.blue + e.white] == [0.680, 0.320, 0.237, 0.723, 0.140, 0.050,
                                                                         0.312, 0.329]


def test_edid_rejects_garbage_and_reads_hdr_block():
    assert edid.parse(b"") is None and edid.parse(b"\x01" * 256) is None
    ext = bytearray(128)
    ext[0], ext[1], ext[2] = 0x02, 3, 4 + 7        # CTA-861, data blocks from byte 4 up to byte 11
    ext[4] = (7 << 5) | 6                          # extended-tag block, 6 bytes
    ext[5:11] = bytes([6, 0x0C, 0x01, 0x00, 0x60, 0x00])   # HDR static metadata: PQ + HLG, max luminance code 0x60
    base = bytearray(EDID_BYTES[:128])
    base[126] = 1
    e = edid.parse(bytes(base) + bytes(ext))
    assert e.hdr and e.max_nits == int(50 * 2 ** (0x60 / 32))


def test_read_panel_skips_disconnected_empty_connector(monkeypatch, tmp_path):
    drm = tmp_path / "sys/class/drm"
    (drm / "card0-eDP-2").mkdir(parents=True)
    (drm / "card0-eDP-2/status").write_text("disconnected\n")
    (drm / "card0-eDP-2/edid").write_bytes(b"")
    (drm / "card1-eDP-1").mkdir()
    (drm / "card1-eDP-1/status").write_text("connected\n")
    (drm / "card1-eDP-1/edid").write_bytes(EDID_BYTES)
    monkeypatch.setenv("GHELPER_SYSFS_ROOT", str(tmp_path))
    assert edid.read_panel("eDP-1").name == "ATNA60DL01-0"
    (drm / "card1-eDP-1/status").write_text("disconnected\n")
    assert edid.read_panel() is None


# ---------------------------------------------------------------- colour maths
def test_srgb_matrix_and_adaptation():
    m = color.SRGB.matrix()
    assert [round(v, 4) for v in m[0]] == [0.4124, 0.3576, 0.1805]
    assert [round(v, 4) for v in m[1]] == [0.2126, 0.7152, 0.0722]
    chad = color.adaptation(color.xy_to_xyz(color.D65_XY), color.D50)
    r = color.mat_vec(chad, color.xy_to_xyz(color.D65_XY))
    assert all(abs(a - b) < 1e-9 for a, b in zip(r, color.D50))
    d50 = color.mat_vec(chad, color.mat_vec(m, (1, 1, 1)))                # sRGB white in D50 (Bradford)
    assert all(abs(a - b) < 2e-3 for a, b in zip(d50, color.D50))


def test_temperature():
    assert [round(v, 3) for v in color.cct_to_xy(6500)] == [0.313, 0.329]
    assert 2600 < color.kelvin_of(color.cct_to_xy(2700)) < 2800
    p = color.from_edid(edid.parse(EDID_BYTES))
    assert color.temperature_gains(p, 6500) == (1.0, 1.0, 1.0)
    w = color.temperature_gains(p, 3500)
    assert w[0] == 1.0 and w[2] < w[1] < 1.0                               # warm: blue cut hardest
    c = color.temperature_gains(p, 9800)
    assert c[2] == 1.0 and c[0] < c[1] < 1.0                               # cold: red cut hardest


def test_gamut_support_from_coverage():
    panel = color.from_edid(edid.parse(EDID_BYTES))
    assert color.coverage(panel, color.SRGB) > 0.99 and color.coverage(panel, color.DCI_P3) > 0.99
    assert color.supported_gamuts(panel) == ["native", "srgb", "dcip3"]
    assert color.supported_gamuts(color.SRGB) == ["native"]                # an sRGB panel has nothing to clamp
    narrow = color.Primaries((0.62, 0.34), (0.30, 0.58), (0.15, 0.07))
    assert color.supported_gamuts(narrow) == ["native"]
    mid = color.Primaries((0.66, 0.33), (0.25, 0.68), (0.15, 0.06))        # wider than sRGB, not P3-wide
    assert color.supported_gamuts(mid) == ["native", "srgb"]


# ---------------------------------------------------------------- ICC profiles
def test_icc_structure():
    p = color.from_edid(edid.parse(EDID_BYTES))
    blob = color.build_profile(p, "srgb", color.temperature_gains(p, 4500), "t", when=0)
    assert int.from_bytes(blob[:4], "big") == len(blob) and blob[36:40] == b"acsp"
    assert blob[12:16] == b"mntr" and blob[16:20] == b"RGB " and blob[20:24] == b"XYZ "
    tags = color.read_tags(blob)
    assert set(tags) == {"desc", "cprt", "wtpt", "chad", "rXYZ", "gXYZ", "bXYZ", "rTRC", "gTRC", "bTRC", "vcgt"}
    r, g, b = (color.read_xyz(tags[k]) for k in ("rXYZ", "gXYZ", "bXYZ"))
    assert all(abs(sum(c[i] for c in (r, g, b)) - color.D50[i]) < 1e-3 for i in range(3))   # colorants sum to D50
    v = color.read_vcgt(tags["vcgt"])
    assert len(v) == 3 and v[0][-1] == 65535 and v[2][-1] < v[1][-1] < v[0][-1]
    assert v[0] == sorted(v[0])
    assert color.profile_id(blob) != "00" * 16
    assert color.build_profile(p, "srgb", None, "t", when=0) == color.build_profile(p, "srgb", None, "t", when=0)
    assert "vcgt" not in color.read_tags(color.build_profile(p, "native"))


def test_icc_validated_by_lcms():
    ImageCms = pytest.importorskip("PIL.ImageCms")
    from PIL import Image
    p = color.from_edid(edid.parse(EDID_BYTES))

    def convert(target, px):
        prof = ImageCms.ImageCmsProfile(io.BytesIO(color.build_profile(p, target, None)))
        tr = ImageCms.buildTransform(ImageCms.createProfile("sRGB"), prof, "RGB", "RGB",
                                     ImageCms.Intent.RELATIVE_COLORIMETRIC)
        im = Image.new("RGB", (len(px), 1))
        im.putdata(px)
        out = ImageCms.applyTransform(im, tr)
        return [out.getpixel((i, 0)) for i in range(len(px))]
    pts = [(255, 0, 0), (0, 255, 0), (255, 255, 255), (128, 128, 128)]
    assert convert("native", pts) == pts                                   # unmanaged: sRGB values pass straight through
    s = convert("srgb", pts)
    assert s[2] == (255, 255, 255) and s[3] == (128, 128, 128)
    assert s[0][0] < 255 and s[0][1] > 0 and s[1][0] > 0 and s[1][1] < 255   # clamp: sRGB primaries are inside the panel
    d = convert("dcip3", pts)
    assert d[0] == (242, 0, 0) or (d[0][0] > s[0][0] and d[0][1] < s[0][1])  # between native and the clamp


# ---------------------------------------------------------------- visual control with a fake desktop
class FakeDesktop(Desktop):
    name = "fake"

    def __init__(self, icc=True, night=True, hdr=False):
        super().__init__()
        self.calls, self._icc, self._night, self._hdr = [], icc, night, hdr
        self.icc_state = {"source": "EDID", "path": ""}

    def panel(self):
        return "eDP-1"

    def icc_supported(self):
        return self._icc

    def icc_get(self):
        return dict(self.icc_state)

    def icc_set(self, path, restore=None):
        self.calls.append(("icc", path, restore))

    def night_light_supported(self):
        return self._night

    def set_night_light(self, kelvin, restore=None):
        self.calls.append(("nl", kelvin, restore))
        return {"Active": "false"} if kelvin else None

    def hdr_supported(self):
        return self._hdr

    def hdr(self):
        return self._hdr


@pytest.fixture
def vc(monkeypatch):
    monkeypatch.setenv("GHELPER_SYSFS_ROOT", str(GU605))
    d = FakeDesktop()
    return color_visual.VisualControl(lambda: d), d


def test_visual_lists(vc):
    c, _ = vc
    assert list(c.gamut_modes().values()) == ["Gamut: Native", "Gamut: sRGB", "Gamut: DCIP3"]
    assert list(c.gamut_modes()) == [50, 51, 53]                          # upstream SplendidGamut values
    assert list(c.visual_modes().values()) == ["Default", "Vivid", "Eyecare", "Disabled"]
    assert list(c.temperatures().values())[3] == "Neutral" and c.state() == (11, 50, 50)
    c.vivo = True
    assert list(c.visual_modes()) == [1, 2, 6, 7]


def test_visual_gamut_hidden_without_icc_support(monkeypatch):
    monkeypatch.setenv("GHELPER_SYSFS_ROOT", str(GU605))
    d = FakeDesktop(icc=False)
    assert list(color_visual.VisualControl(lambda: d).gamut_modes()) == [50]


def test_plan(vc):
    c, d = vc
    assert c.plan(11, 50, 50) == {"profile": None, "night_light": None}
    assert c.plan(11, 50, 51) == {"profile": ("srgb", None), "night_light": None}
    assert c.plan(11, 30, 53) == {"profile": ("dcip3", 5200), "night_light": None}
    assert c.plan(13, 50, 51) == {"profile": None, "night_light": None}      # Vivid = native gamut
    assert c.plan(17, 100, 51) == {"profile": ("srgb", None), "night_light": 4500}
    d._night = False
    assert c.plan(17, 100, 50) == {"profile": ("native", 4500), "night_light": None}   # no Night Light: warm VCGT
    assert c.plan(18, 0, 51) == {"profile": None, "night_light": None}


def test_apply_writes_distinct_profile_files_and_restores(vc):
    c, d = vc
    c.apply(11, 50, 51)
    kind, path, restore = d.calls[-1]
    assert kind == "icc" and Path(path).exists() and Path(path).parent == color_visual.icc_dir()
    first = path
    assert c.store.get("icc_prev") == {"source": "EDID", "path": ""}
    c.apply(11, 30, 51)
    second = d.calls[-1][1]
    assert second != first and Path(second).exists()                         # new parameters -> new file name
    tags = color.read_tags(Path(second).read_bytes())
    assert "vcgt" in tags
    c.apply(11, 50, 50)
    assert d.calls[-1] == ("icc", None, {"source": "EDID", "path": ""})      # back to what the desktop had
    n = len(d.calls)
    c.apply(11, 50, 50)
    assert len(d.calls) == n                                                 # nothing of ours to remove: no call


def test_apply_eyecare_uses_night_light_and_restores(vc):
    c, d = vc
    c.apply(17, 50, 50)
    assert d.calls[0] == ("nl", 4500, None) and c.store.get("nl_prev") == {"Active": "false"}
    c.apply(11, 50, 50)
    assert d.calls[-1] == ("nl", None, {"Active": "false"}) and not c.store.get("nl_ours")


def test_apply_skips_while_hdr_is_on(monkeypatch):
    monkeypatch.setenv("GHELPER_SYSFS_ROOT", str(GU605))
    d = FakeDesktop(hdr=True)
    color_visual.VisualControl(lambda: d).apply(11, 30, 51)
    assert d.calls == []


def test_set_visual_persists_and_survives_errors(vc):
    c, d = vc
    c.set_visual(11, 15)
    c.set_gamut(51)
    assert c.state() == (11, 15, 51)
    d.icc_set = lambda *a, **k: (_ for _ in ()).throw(DisplayError("boom"))
    with pytest.raises(DisplayError):
        c.set_visual(11, 70)
    assert c.state()[1] == 70                                               # the choice is kept even if applying failed


def test_init_never_touches_a_simulated_desktop(vc, monkeypatch):
    c, d = vc
    c.store.set("visual", 17)
    c.init()
    assert d.calls == []                                                    # GHELPER_SYSFS_ROOT is set
    monkeypatch.delenv("GHELPER_SYSFS_ROOT")
    monkeypatch.setattr(color_visual.VisualControl, "available", lambda self: True)
    monkeypatch.setattr(color_visual.VisualControl, "edid", lambda self: edid.parse(EDID_BYTES))
    c.init()
    assert d.calls and d.calls[0][0] == "nl"
    d.calls.clear()
    c.store.data.clear()
    c.init()
    assert d.calls == []                                                    # defaults are left alone at start


def test_kelvin_steps():
    assert [color_visual.kelvin_for(t) for t in (0, 50, 100)] == [3500, 6500, 9800]
    assert 4300 < color_visual.kelvin_for(20) < 5200


def test_desktop_shim_cycles_through_visual_control(monkeypatch):
    monkeypatch.setenv("GHELPER_SYSFS_ROOT", str(GU605))
    d = FakeDesktop()
    assert d.visual_modes() == ["Default", "Vivid", "Eyecare", "Disabled"]
    d.set_visual_mode("vivid")
    assert d.visual_mode() == "Vivid"
    assert Desktop().visual_modes() == []


# ---------------------------------------------------------------- refresh / firmware switches
def test_low_high():
    assert display.low_high([48, 120]) == (48, 120)
    assert display.low_high([60, 120, 240], {"min_rate": 60, "max_rate": 120}) == (60, 120)
    assert display.low_high([48, 60, 120], {"min_rate": 55}) == (60, 120)    # snapped to a rate the panel offers
    assert display.low_high([60], {"min_rate": 120}) == (60, 60)


def test_miniled_cycle_uses_kernel_numbering():
    # 2-state: 0 one zone, 1 multi zone
    assert display.miniled_next(1, False) == (0, "One Zone") and display.miniled_next(0, False) == (1, "Multi Zone")
    # 3-state: strong(2) -> one zone(0) -> multi zone(1) -> strong(2): the order of upstream's ACPI values 1, 2, 0
    seen, v = [], 2
    for _ in range(3):
        v, name = display.miniled_next(v, True)
        seen.append((v, name))
    assert seen == [(0, "One Zone"), (1, "Multi Zone"), (2, "Multi Zone Strong")]


def test_firmware_switches_from_fixture(monkeypatch):
    from ghelper_linux import sysfs
    monkeypatch.setattr(sysfs, "ROOT", str(FIX / "duo_gx650"))
    assert display.overdrive_available() and display.overdrive()
    assert display.miniled_state() == (1, True) and display.fhd() is True
    monkeypatch.setattr(sysfs, "ROOT", str(FIX / "amd_ga403"))
    assert display.miniled_state() is None and display.fhd() is None


def test_optimal_brightness_power_rule(monkeypatch):
    got = []
    monkeypatch.setattr(display.OPTIMAL, "set", lambda v, a=None: got.append(v))
    for status, battery in ((0, True), (1, False), (2, True), (2, False)):
        display.set_optimal_brightness(status, battery)
    assert got == [0, 1, 1, 0]


# ---------------------------------------------------------------- colord
class FakeColord:
    def __init__(self, devices=None):
        self.calls = []
        self.devices = devices or {"/org/freedesktop/ColorManager/devices/d1": {"XRANDR_name": "eDP-1"},
                                   "/org/freedesktop/ColorManager/devices/d2": {"XRANDR_name": "DP-1"}}
        self.profiles, self.added = {}, []

    def call(self, bus, path, iface, method, *args, signature=None):
        self.calls.append((path, method, args))
        if method == "GetDevicesByKind":
            return list(self.devices)
        if method == "Get":
            what = args[1]
            if what == "Metadata":
                return self.devices[path]
            if what == "Embedded":
                return path.endswith("d1")
            if what == "Profiles":
                return list(self.added) if "/devices/" in path else list(self.profiles)
            if what == "ProfileId":
                return self.profiles[path]
        if method == "FindProfileById":
            for p, pid in self.profiles.items():
                if pid == args[0]:
                    return p
            raise DisplayError("none")
        if method == "CreateProfileWithFd":
            p = "/org/freedesktop/ColorManager/profiles/p1"
            self.profiles[p] = args[0]
            return p
        if method == "AddProfile":
            if args[1] in self.added:
                raise DisplayError("profile has already been added")       # as colord does
            self.added.append(args[1])
        return None


def test_colord_assign_and_clear(monkeypatch):
    fc = FakeColord()
    monkeypatch.setattr(color_colord, "_call", fc.call)
    monkeypatch.setattr(color_colord, "_bus", lambda: None)
    assert color_colord.find_device("eDP-1") == "/org/freedesktop/ColorManager/devices/d1"
    assert color_colord.find_device("eDP1") == "/org/freedesktop/ColorManager/devices/d1"
    prof = ROOT / "tests" / "data" / "kscreen-doctor-j.json"                # any readable file
    p = color_colord.assign(str(prof), "eDP-1", "ghelper-x")
    methods = [c[1] for c in fc.calls]
    assert methods[-2:] == ["AddProfile", "MakeProfileDefault"] and "CreateProfileWithFd" in methods
    assert fc.calls[-2][2] == ("hard", p)
    color_colord.assign(str(prof), "eDP-1", "ghelper-x")                    # existing profile is reused
    methods = [c[1] for c in fc.calls]
    assert methods.count("CreateProfileWithFd") == 1 and methods.count("AddProfile") == 1
    assert methods[-1] == "MakeProfileDefault"
    color_colord.clear("eDP-1", "ghelper-")
    assert fc.calls[-1][1] == "RemoveProfile"


def test_colord_missing_is_unavailable(monkeypatch):
    def boom(*a, **k):
        raise DisplayError("no colord")
    monkeypatch.setattr(color_colord, "_call", boom)
    monkeypatch.setattr(color_colord, "_bus", lambda: None)
    assert color_colord.available() is False


# ---------------------------------------------------------------- GNOME: HDR via colour mode, props carried over
def gnome_state(color_mode=0, supported=(0, 1)):
    mon = (("eDP-1", "SDC", "x", "1"),
           [("2560x1600@240", 2560, 1600, 240.0, 1.0, [1.0], {"is-current": True}),
            ("2560x1600@60", 2560, 1600, 60.0, 1.0, [1.0], {})],
           {"is-builtin": True, "is-underscanning": False, "color-mode": color_mode,
            "supported-color-modes": list(supported)})
    lm = (0, 0, 1.0, 0, True, [("eDP-1", "SDC", "x", "1", {})], {})
    return (7, [mon], [lm], {"layout-mode": 1, "supports-changing-layout-mode": True})


def test_gnome_hdr_and_property_carry(monkeypatch):
    from ghelper_linux.desktop import gnome
    g = gnome.GNOME()
    monkeypatch.setattr(g, "panel", lambda: "eDP-1")
    state = {"v": gnome_state()}
    monkeypatch.setattr(g, "_state", lambda: state["v"])
    sent = []
    monkeypatch.setattr(gnome, "dbus_call", lambda bus, *a, **k: sent.append(a))
    monkeypatch.setattr(gnome, "session_bus", lambda **k: None)
    assert g.hdr_supported() and not g.hdr()
    g.set_hdr(True)
    method, serial, _kind, lms, props = sent[-1][3], sent[-1][4], sent[-1][5], sent[-1][6], sent[-1][7]
    assert method == "ApplyMonitorsConfig" and serial == 7
    conn, mode, mprops = lms[0][5][0]
    assert (conn, mode) == ("eDP-1", "2560x1600@240") and int(mprops["color-mode"]) == 1
    assert mprops["underscanning"] is not None and int(props["layout-mode"]) == 1
    # a refresh-rate change keeps HDR on
    state["v"] = gnome_state(color_mode=1)
    assert g.hdr()
    g.set_refresh_rate(60)
    mprops = sent[-1][6][0][5][0][2]
    assert int(mprops["color-mode"]) == 1
    # not offered when the monitor lists no BT.2100 mode
    state["v"] = gnome_state(supported=(0,))
    assert not g.hdr_supported()
    with pytest.raises(DisplayError):
        g.set_hdr(True)


# ---------------------------------------------------------------- the service
class FakeCtl:
    def __init__(self, **cfg):
        self.cfg, self.saved = dict(cfg), 0
        self.model = SimpleNamespace(is_no_overdrive=False, is_force_miniled=False, is_vivo_zen_pro=False)
        self.armoury = None

    def save(self):
        self.saved += 1


def test_service_auto_refresh_and_overdrive(monkeypatch):
    pytest.importorskip("PySide6")
    from ghelper_linux.services.display import DisplayService
    state = {"hz": 240, "od": True}
    monkeypatch.setattr(display, "internal", lambda: {"current": state["hz"], "rates": [60, 240]})
    monkeypatch.setattr(display, "set_rate", lambda hz: state.update(hz=hz))
    monkeypatch.setattr(display, "overdrive_available", lambda: True)
    monkeypatch.setattr(display, "overdrive", lambda: state["od"])
    monkeypatch.setattr(display, "set_overdrive", lambda on, a=None: state.update(od=on))
    monkeypatch.setattr(color_visual, "bind", lambda ctl: color_visual.VisualControl())
    s = DisplayService(FakeCtl(screen_auto=True))
    s.on_power(True)
    assert state == {"hz": 60, "od": False} and s.ctl.cfg["overdrive"] == 0       # battery: low rate, overdrive off
    s.on_power(False)
    assert state == {"hz": 240, "od": True}                                        # AC: max rate, overdrive on
    s.ctl.cfg["screen_auto"] = False
    s.on_power(True)
    assert state == {"hz": 240, "od": True}                                        # only acts in Auto
    s.ctl.model.is_no_overdrive = True
    state["od"] = False
    s.set_overdrive(True)
    assert state["od"] is False                                                    # NoOverdrive models never get it


# ---------------------------------------------------------------- the panels, rendered offscreen from fixtures
PROBE = r"""
import json, sys
from ghelper_linux.simulate import setup_env
setup_env(sys.argv[1])
from PySide6.QtWidgets import QApplication
app = QApplication([])
from ghelper_linux.controller import Controller
from ghelper_linux.simulate import make
from ghelper_linux.ui.sections.screen import ScreenSection
from ghelper_linux.ui.sections.visual import VisualSection
w = make("settings", Controller())
w.show()
out = {}
for sec in w.sections:
    if isinstance(sec, ScreenSection):
        out["screen"] = {"title": sec.lab_title.text(), "visible": sec.isVisible(),
                         "buttons": {n: [b.text(), b.isVisibleTo(sec), b.isChecked()] for n, b in
                                     (("auto", sec.btn_auto), ("low", sec.btn_low), ("high", sec.btn_high),
                                      ("mini", sec.btn_miniled), ("fhd", sec.btn_fhd), ("hdr", sec.btn_hdr))}}
    if isinstance(sec, VisualSection):
        out["visual"] = {"visible": sec.isVisible(), "gamut": [sec.gamut.itemText(i) for i in range(sec.gamut.count())],
                         "gamut_shown": sec.gamut_cell.isVisibleTo(sec), "modes": [sec.combo.itemText(i) for i in range(sec.combo.count())]}
print(json.dumps(out))
"""


def probe(fixture, desktop_name="kde"):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=str(ROOT), GHELPER_DESKTOP=desktop_name,
               PATH=str(ROOT / "tests/fixtures/bin") + os.pathsep + os.environ["PATH"])
    r = subprocess.run([sys.executable, "-c", PROBE, fixture], env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-3000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_panels_gu605cw_kde():
    o = probe("gu605cw")
    s = o["screen"]
    assert s["visible"] and s["title"] == "Screen: 240Hz + Overdrive"
    b = s["buttons"]
    assert b["auto"][1] and b["low"][0] == "60Hz" and b["high"][0] == "240Hz + OD" and b["high"][2]
    assert not b["mini"][1] and not b["fhd"][1] and not b["hdr"][1]          # no MiniLED / FHD / HDR on this panel
    assert o["visual"]["visible"] and o["visual"]["gamut_shown"]
    assert o["visual"]["gamut"] == ["Gamut: Native", "Gamut: sRGB", "Gamut: DCIP3"]


def test_panels_duo_kde_has_miniled_fhd_hdr():
    b = probe("duo_gx650")["screen"]["buttons"]
    assert b["mini"][1] and b["mini"][0] == "Multi Zone" and b["mini"][2]    # kernel value 1 = multi zone
    assert b["fhd"][1] and b["fhd"][0] == "FHD" and b["hdr"][1] and not b["hdr"][2]


def test_panels_hidden_without_a_desktop_backend():
    o = probe("gu605cw", "generic")
    assert not o["screen"]["visible"] and "visual" not in o                    # nothing to control: hidden, not greyed


class VividDesktop(FakeDesktop):
    def vivid_supported(self):
        return True

    def set_vivid(self):
        self.calls.append(("vivid",))


def test_vivid_turns_colour_management_off_and_back(monkeypatch, tmp_path):
    monkeypatch.setenv("GHELPER_SYSFS_ROOT", str(GU605))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    d = VividDesktop()
    d.icc_state = {"source": "ICC", "path": str(color_visual.icc_dir() / "ghelper-old-native-0.icc"), "wcg": True}
    c = color_visual.VisualControl(lambda: d)
    c.set_visual(color_visual.VIVID)
    assert d.calls == [("vivid",)]                       # Default and Vivid used to look the same
    assert c.store.get("icc_ours") is True
    assert c.store.get("icc_prev") == {"source": "sRGB", "path": "", "wcg": True}   # our old file isn't kept
    d.calls.clear()
    c.set_visual(color_visual.DEFAULT)
    assert d.calls == [("icc", None, {"source": "sRGB", "path": "", "wcg": True})]
    assert c.store.get("icc_ours") is False


def test_vivid_with_a_white_point_still_uses_a_profile(monkeypatch, tmp_path):
    monkeypatch.setenv("GHELPER_SYSFS_ROOT", str(GU605))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    d = VividDesktop()
    color_visual.VisualControl(lambda: d).apply(color_visual.VIVID, 30, 50)
    assert d.calls[0][0] == "icc" and d.calls[0][1].endswith("-native-5200.icc")


def test_kde_night_light_writes_notify_kwin(monkeypatch):
    from ghelper_linux.desktop import kde
    runs = []
    monkeypatch.setattr(kde.subprocess, "run", lambda cmd, **kw: runs.append(cmd) or type("R", (), {"stdout": ""})())
    kde.KDE().set_night_light(4500)
    writes = [c for c in runs if c[0] == "kwriteconfig6"]
    assert writes and all("--notify" in c for c in writes)   # KWin 6.8 ignores Night Light changes otherwise
