"""On-screen display for hotkey actions. By default the desktop's own OSD (Plasma's, a notification elsewhere); with
config `osd_style` = "toast" G-Helper's own toast (overlay/toast.py). `disable_osd` switches both off (upstream key)."""
from . import config
from .backend.display import DisplayError

_bridge = None


def install_toast():
    """Create the toast bridge on the Qt thread (called once by the tray app); without it only the desktop OSD runs."""
    global _bridge
    if _bridge is None:
        from .overlay.toast import ToastBridge
        _bridge = ToastBridge()


def show(text: str, icon: str = "speedometer"):
    cfg = config.load()
    if cfg.get("disable_osd"):
        return
    if _bridge is not None and cfg.get("osd_style") == "toast":
        _bridge.requested.emit(text, icon)
        return
    try:
        from . import desktop
        desktop.get().osd(text, icon)
    except DisplayError:
        pass
