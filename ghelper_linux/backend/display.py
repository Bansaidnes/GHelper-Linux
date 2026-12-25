"""Built-in screen: refresh rate, HDR, visual mode, clamshell. Thin shim over desktop.get() (KDE, GNOME,
wlroots, X11). The panel's own switches (overdrive, MiniLED mode, FHD/UHD) are firmware attributes: asus-armoury
or the older asus-nb-wmi files, written through asusd when it has them (ScreenControl.cs)."""
from __future__ import annotations

from . import screenpad

EYECARE_K = 4500


class DisplayError(RuntimeError):
    pass


def _d():
    from .. import desktop
    return desktop.get()


def __getattr__(name):  # VISUAL_MODES depends on the desktop; computed on access (KDE: Vivid/sRGB/Eyecare)
    if name == "VISUAL_MODES":
        return _d().visual_modes()
    raise AttributeError(name)


def panel() -> str | None:
    return _d().panel()


def internal() -> dict | None:
    """{'name','width','height','current','rates'} for the laptop panel (eDP)."""
    return _d().internal()


def prefetch():
    """Worker thread: have the screen state at hand, so that the reads right after it return at once."""
    _d().prefetch()


def available() -> tuple[bool, str]:
    try:
        return (internal() is not None, "No built-in display found")
    except DisplayError as e:
        return False, str(e)


def refresh_rates() -> list[int]:
    return _d().refresh_rates()


def refresh_rate() -> int:
    return _d().refresh_rate()


def set_rate(hz: int):
    _d().set_refresh_rate(hz)


def hdr_supported() -> bool:
    return _d().hdr_supported()


def hdr() -> bool:
    return _d().hdr()


def set_hdr(on: bool):
    _d().set_hdr(on)


def visual_modes() -> list[str]:
    return _d().visual_modes()


def visual_mode() -> str:
    return _d().visual_mode()


def set_visual_mode(name: str):
    _d().set_visual_mode(name)


def clamshell_supported() -> bool:
    return _d().clamshell_supported()


def clamshell() -> bool:
    try:
        return _d().clamshell()
    except DisplayError:
        return False


def set_clamshell(on: bool):
    _d().set_clamshell(on)


# ---------------------------------------------------------------- refresh-rate targets (ScreenControl.MIN_RATE/MAX_RATE)
def low_high(rates: list[int], cfg: dict | None = None) -> tuple[int, int]:
    """(low, high) refresh rates for the 60Hz / max buttons and Auto. The panel's own minimum and maximum, unless
    the config has `min_rate` / `max_rate` (upstream's keys), which are snapped to a rate the panel offers."""
    cfg = cfg or {}
    lo, hi = min(rates), max(rates)
    if int(cfg.get("min_rate") or 0) > 0:
        lo = min(rates, key=lambda r: abs(r - int(cfg["min_rate"])))
    if int(cfg.get("max_rate") or 0) > 0:
        hi = min(rates, key=lambda r: abs(r - int(cfg["max_rate"])))
    return lo, max(lo, hi)


# ---------------------------------------------------------------- firmware switches
PANEL_OD = screenpad.Attr("panel_overdrive", "panel_od")
PANEL_HD = screenpad.Attr("panel_hd_mode")           # 0 = UHD, 1 = FHD; needs a reboot
MINI_LED = screenpad.MINI_LED


def overdrive_available() -> bool:
    return PANEL_OD.available()


def overdrive() -> bool:
    return bool(PANEL_OD.get())


def set_overdrive(on: bool, armoury=None):
    try:
        PANEL_OD.set(1 if on else 0, armoury)
    except screenpad.HwError as e:
        raise DisplayError(str(e)) from e


def miniled_state() -> tuple[int, bool] | None:
    """(current value, three-state?) of the panel's MiniLED mode, or None. Kernel numbering for both panel
    generations: 0 = one zone (off), 1 = multi zone, 2 = multi zone strong (the driver remaps the raw ACPI
    values, which upstream still uses)."""
    cur = MINI_LED.get()
    return None if cur is None else (cur, 2 in MINI_LED.options())


MINILED_NAMES = {0: "One Zone", 1: "Multi Zone", 2: "Multi Zone Strong"}


def miniled_next(current: int, three_state: bool) -> tuple[int, str]:
    """ScreenControl.ToogleMiniled in kernel numbering: two-state flips 1 <-> 0; three-state goes
    strong -> one zone -> multi zone -> strong. Returns (new value, name of the new mode)."""
    if not three_state:
        new = 0 if current == 1 else 1
    else:
        new = {2: 0, 0: 1}.get(current, 2)
    return new, MINILED_NAMES[new]


def miniled_toggle(armoury=None) -> str:
    st = miniled_state()
    if st is None:
        raise DisplayError("This laptop has no MiniLED mode")
    new, name = miniled_next(*st)
    try:
        MINI_LED.set(new, armoury)
    except screenpad.HwError as e:
        raise DisplayError(str(e)) from e
    return name


def fhd() -> bool | None:
    """True = FHD, False = UHD, None = the laptop has no resolution switch (Duo / ScreenPad models)."""
    v = PANEL_HD.get()
    return None if v is None else bool(v)


def set_fhd(on: bool, armoury=None):
    try:
        PANEL_HD.set(1 if on else 0, armoury)
    except screenpad.HwError as e:
        raise DisplayError(str(e)) from e


# ---------------------------------------------------------------- optimal display brightness (Extra window)
OPTIMAL = screenpad.Attr("screen_auto_brightness")


def optimal_brightness() -> int | None:
    """Firmware "optimal brightness" switch (asus-armoury screen_auto_brightness); None = laptop has none."""
    return OPTIMAL.get()


def set_optimal_brightness(status: int, on_battery: bool, armoury=None):
    """ScreenControl.SetOptimalBrightness: 0 off, 1 always on, 2 only on battery."""
    value = (1 if on_battery else 0) if status == 2 else int(status)
    try:
        OPTIMAL.set(value, armoury)
    except screenpad.HwError as e:
        raise DisplayError(str(e)) from e
