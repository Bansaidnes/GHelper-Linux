"""Built-in screen: refresh rate, HDR, visual mode, clamshell. Thin shim over desktop.get() (KDE, GNOME,
wlroots, X11); overdrive is in asusd (panel_overdrive)."""
from __future__ import annotations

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
