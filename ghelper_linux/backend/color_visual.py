"""Visual modes, gamut and colour temperature: the Linux counterpart of G-Helper's VisualControl.cs.

Upstream runs AsusSplendid.exe (GameVisual) and loads ASUS ICC files. Here the same three combo boxes drive ICC
profiles we generate from the panel's EDID (backend/color.py), applied through the desktop layer:
KDE `kscreen-doctor output.X.iccprofile`, GNOME/X11 colord. Eyecare uses the desktop's Night Light where it has
one (KDE, GNOME) and a warm VCGT otherwise.

Settings use upstream's config keys and enum values: `visual` (SplendidCommand), `color_temp` (0..100, 50 =
neutral) and `gamut` (SplendidGamut)."""
from __future__ import annotations

import logging
import os
from pathlib import Path

from . import color, edid
from .display import DisplayError

log = logging.getLogger("ghelper")

# SplendidGamut
GAMUT_NATIVE, GAMUT_SRGB, GAMUT_DCIP3 = 50, 51, 53
GAMUT_NAMES = {GAMUT_NATIVE: "native", GAMUT_SRGB: "srgb", GAMUT_DCIP3: "dcip3"}
GAMUT_LABELS = {GAMUT_NATIVE: "Gamut: Native", GAMUT_SRGB: "Gamut: sRGB", GAMUT_DCIP3: "Gamut: DCIP3"}
# SplendidCommand (the modes that have a Linux meaning; Racing, Scenery, RTS, FPS, Cinema, E-Reading do not)
DEFAULT, VIVID, EYECARE, DISABLED = 11, 13, 17, 18
VIVO_NORMAL, VIVO_VIVID, VIVO_MANUAL, VIVO_EYECARE = 1, 2, 6, 7
DEFAULT_TEMP = 50
EYECARE_K = 4500
ICC_PREFIX = "ghelper-"

# VisualControl.GetTemperatures() -> correlated colour temperature of the white point
TEMPERATURES = {0: "Warmest", 15: "Warmer", 30: "Warm", 50: "Neutral", 70: "Cold", 85: "Colder", 100: "Coldest"}
TEMP_KELVIN = {0: 3500, 15: 4300, 30: 5200, 50: 6500, 70: 7800, 85: 8800, 100: 9800}


def icc_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")
    return Path(base) / "ghelper-linux" / "icc"


def kelvin_for(temp: int) -> int:
    """Interpolate the 7 combo steps (any 0..100 value works)."""
    pts = sorted(TEMP_KELVIN.items())
    t = min(max(int(temp), 0), 100)
    for (a, ka), (b, kb) in zip(pts, pts[1:]):
        if a <= t <= b:
            return round(ka + (kb - ka) * (t - a) / (b - a))
    return 6500


class DictStore:
    """Where settings live: the controller's cfg dict (so they are saved with the rest), or a plain dict."""

    def __init__(self, data: dict | None = None, save=None):
        self.data = {} if data is None else data
        self._save = save

    def get(self, key, default=None):
        v = self.data.get(key, default)
        return default if v is None else v

    def set(self, key, value):
        self.data[key] = value

    def save(self):
        if self._save:
            self._save()


def simulated() -> bool:
    """Fixture / offline runs never touch the real desktop's colour state."""
    return bool(os.environ.get("GHELPER_SYSFS_ROOT") or os.environ.get("GHELPER_OFFLINE"))


class VisualControl:
    def __init__(self, desktop_fn=None, store: DictStore | None = None, vivo: bool = False):
        self._desktop = desktop_fn
        self.store = store or DictStore()
        self.vivo = vivo

    # ---------------------------------------------------------------- plumbing
    def d(self):
        if self._desktop:
            return self._desktop()
        from .. import desktop
        return desktop.get()

    def available(self) -> bool:
        """The desktop can load a display profile or Night Light, and there is a built-in panel."""
        try:
            d = self.d()
            return bool(d.icc_supported() or d.night_light_supported()) and d.panel() is not None
        except DisplayError:
            return False

    def edid(self):
        try:
            return edid.read_panel(self.d().panel())
        except DisplayError:
            return None

    def panel(self) -> color.Primaries:
        e = self.edid()
        return color.from_edid(e) if e and e.has_chromaticity else color.SRGB

    # ---------------------------------------------------------------- the three combo boxes
    def gamut_modes(self) -> dict[int, str]:
        """Native always; sRGB / DCIP3 where the panel is wide enough. A single entry hides the combo."""
        e = self.edid()
        if not e or not e.has_chromaticity or not self.d().icc_supported():
            return {GAMUT_NATIVE: GAMUT_LABELS[GAMUT_NATIVE]}
        want = color.supported_gamuts(color.from_edid(e))
        return {k: GAMUT_LABELS[k] for k, n in GAMUT_NAMES.items() if n in want}

    def visual_modes(self) -> dict[int, str]:
        if self.vivo:
            return {VIVO_NORMAL: "Default", VIVO_VIVID: "Vivid", VIVO_MANUAL: "Manual", VIVO_EYECARE: "Eyecare"}
        return {DEFAULT: "Default", VIVID: "Vivid", EYECARE: "Eyecare", DISABLED: "Disabled"}

    def temperatures(self) -> dict[int, str]:
        return dict(TEMPERATURES)

    def default_visual(self) -> int:
        return VIVO_NORMAL if self.vivo else DEFAULT

    def state(self) -> tuple[int, int, int]:
        """(visual, colour temperature step, gamut) as saved; values no longer on offer fall back to defaults."""
        modes = self.visual_modes()
        v = int(self.store.get("visual", self.default_visual()))
        if v not in modes:
            v = self.default_visual()
        gamuts = self.gamut_modes()
        g = int(self.store.get("gamut", GAMUT_NATIVE))
        if g not in gamuts:
            g = GAMUT_NATIVE
        return v, int(self.store.get("color_temp", DEFAULT_TEMP)), g

    # ---------------------------------------------------------------- applying
    def _is(self, visual: int, *names: str) -> bool:
        return self.visual_modes().get(visual) in names

    def plan(self, visual: int, temp: int, gamut: int) -> dict:
        """What the screen should look like for these settings (pure, no desktop calls except capability checks):
        {'profile': (gamut name, kelvin|None) | None, 'night_light': kelvin | None}."""
        d = self.d()
        if self._is(visual, "Disabled"):
            return {"profile": None, "night_light": None}
        if self._is(visual, "Vivid") and temp == DEFAULT_TEMP and d.vivid_supported():
            # Vivid with a neutral white point: the panel's full gamut, colour management off
            return {"profile": None, "night_light": None, "vivid": True}
        g = GAMUT_NAMES.get(gamut, "native")
        if g not in color.supported_gamuts(self.panel()) and g != "native":
            g = "native"
        if self._is(visual, "Vivid"):
            g = "native"                              # Vivid = the panel's full native gamut
        kelvin: int | None = None if temp == DEFAULT_TEMP else kelvin_for(temp)
        night = None
        if self._is(visual, "Eyecare"):
            kelvin = None
            if d.night_light_supported():
                night = EYECARE_K
            else:
                kelvin = EYECARE_K
        elif kelvin is not None and not d.icc_supported() and d.color_temp_supported():
            night = kelvin
            kelvin = None
        if g == "native" and kelvin is None:
            return {"profile": None, "night_light": night}
        return {"profile": (g, kelvin), "night_light": night}

    def profile_file(self, g: str, kelvin: int | None) -> Path:
        e = self.edid()
        panel = self.panel()
        gains = color.temperature_gains(panel, kelvin) if kelvin else None
        name = f"{ICC_PREFIX}{e.id if e else 'panel'}-{g}-{kelvin or 0}.icc"
        data = color.build_profile(panel, g, gains, description=f"G-Helper {g}" + (f" {kelvin}K" if kelvin else ""),
                                   when=1767225600)
        path = icc_dir() / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or path.read_bytes() != data:
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(path)
        self._prune(path)
        return path

    @staticmethod
    def _prune(keep: Path, retain: int = 4):
        files = sorted((p for p in icc_dir().glob(f"{ICC_PREFIX}*.icc") if p != keep),
                       key=lambda p: p.stat().st_mtime, reverse=True)
        for p in files[retain:]:
            try:
                p.unlink()
            except OSError:
                pass

    def apply(self, visual: int, temp: int, gamut: int):
        """Make the screen match. Raises DisplayError; nothing happens while HDR is on (upstream skips it too)."""
        d = self.d()
        try:
            if d.hdr_supported() and d.hdr():
                log.info("visual mode skipped: HDR is on")
                return
        except DisplayError:
            pass
        plan = self.plan(visual, temp, gamut)
        err = None
        # night light
        try:
            if plan["night_light"]:
                if not self.store.get("nl_ours", False):
                    self.store.set("nl_prev", d.set_night_light(plan["night_light"]))
                    self.store.set("nl_ours", True)
                else:
                    d.set_night_light(plan["night_light"])
            elif self.store.get("nl_ours", False):
                d.set_night_light(None, self.store.get("nl_prev"))
                self.store.set("nl_ours", False)
        except DisplayError as e:
            err = e
        # display profile (or none at all, for Vivid)
        try:
            if plan.get("vivid"):
                if not self.store.get("icc_ours", False):
                    self.store.set("icc_prev", self._own_state(d))
                d.set_vivid()
                self.store.set("icc_ours", True)
            elif plan["profile"] is None:
                if self.store.get("icc_ours", False):
                    d.icc_set(None, self.store.get("icc_prev"))
                    self.store.set("icc_ours", False)
            else:
                if not self.store.get("icc_ours", False):
                    self.store.set("icc_prev", self._own_state(d))
                path = self.profile_file(*plan["profile"])
                d.icc_set(str(path), None)
                self.store.set("icc_ours", True)
        except (DisplayError, OSError) as e:
            err = DisplayError(str(e))
        self.store.save()
        if err:
            raise err

    @staticmethod
    def _own_state(d) -> dict:
        """The desktop's profile state to restore later, minus any profile file of ours left from an earlier run
        (pruned files would otherwise be restored as a missing path)."""
        prev = dict(d.icc_get() or {})
        if Path(prev.get("path") or "").name.startswith(ICC_PREFIX):
            prev["path"] = ""
            if prev.get("source") == "ICC":
                prev["source"] = "sRGB"
        return prev

    def _persist(self, visual: int, temp: int, gamut: int):
        self.store.set("visual", int(visual))
        self.store.set("color_temp", int(temp))
        self.store.set("gamut", int(gamut))
        self.store.save()

    def set_visual(self, visual: int, temp: int | None = None):
        _v, t, g = self.state()
        temp = t if temp is None else temp
        self._persist(visual, temp, g)
        self.apply(visual, temp, g)

    def set_gamut(self, gamut: int):
        v, t, _g = self.state()
        self._persist(v, t, gamut)
        self.apply(v, t, gamut)

    def init(self):
        """Re-apply the saved settings at start-up and after resume. Defaults are left alone (upstream skips
        them on init too), and simulated runs never touch the desktop."""
        if simulated() or not self.available():
            return
        v, t, g = self.state()
        if v == self.default_visual() and t == DEFAULT_TEMP and g == GAMUT_NATIVE and not self.store.get("icc_ours") \
                and not self.store.get("nl_ours"):
            return
        try:
            self.apply(v, t, g)
        except DisplayError as e:
            log.warning("visual mode: %s", e)

    # ---------------------------------------------------------------- by name (Fn+V, the desktop shim)
    def mode_names(self) -> list[str]:
        return list(self.visual_modes().values()) if self.available() else []

    def current_name(self) -> str:
        return self.visual_modes()[self.state()[0]]

    def set_by_name(self, name: str):
        for k, v in self.visual_modes().items():
            if v.lower() == name.lower():
                self.set_visual(k)
                return
        raise DisplayError(f"unknown visual mode {name}")


_control: VisualControl | None = None


def control() -> VisualControl:
    global _control
    if _control is None:
        _control = VisualControl()
    return _control


def bind(ctl) -> VisualControl:
    """Keep the settings in the controller's config (called by the service and the Visual section)."""
    c = control()
    if c.store.data is not ctl.cfg:
        c.store = DictStore(ctl.cfg, ctl.save)
    c.vivo = bool(getattr(ctl.model, "is_vivo_zen_pro", False))
    return c


def reset():
    global _control
    _control = None

