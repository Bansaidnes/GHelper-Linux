"""On-screen display for hotkey actions (G-Helper shows its own toast). Delegates to desktop.get().osd()."""
from .backend.display import DisplayError


def show(text: str, icon: str = "speedometer"):
    try:
        from . import desktop
        desktop.get().osd(text, icon)
    except DisplayError:
        pass
