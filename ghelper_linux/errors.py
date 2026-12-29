"""Turn the errors users actually hit into one line of advice, for the warning dialogs. The raw message stays in
the log (callers log it before showing the dialog)."""
from __future__ import annotations

import errno


def _setup_cmd() -> str:
    try:
        from .services import appimage
        if appimage.path() is not None:
            return "ghelper-linux --setup-system"
    except Exception:  # noqa: BLE001 - advice only
        pass
    return "bash install.sh --system (in the app's folder), or reinstall the package"


def advice(e) -> str | None:
    """A short hint for a known cause, or None."""
    text = str(e)
    low = text.lower()
    if "request dismissed" in low or "not authorized" in low:
        return None                                      # handled as "cancelled" by explain()
    if "asusd not reachable" in low or "serviceunknown" in low or "was not provided by any" in low:
        return "asusd isn't running. Start it with: sudo systemctl enable --now asusd"
    if "root helper not installed" in low or "pkexec not found" in low:
        return f"The app's system files aren't installed. Run: {_setup_cmd()}"
    if (isinstance(e, PermissionError) or getattr(e, "errno", None) == errno.EACCES
            or "permission denied" in low or "not permitted" in low):
        return f"Permission denied. Updating the app's system files usually fixes this: {_setup_cmd()}"
    return None


def outdated() -> str:
    """The installed root helper is older than the app."""
    return f"The app's system files are out of date. Update them with: {_setup_cmd()}"


def cancelled(e) -> bool:
    """The polkit password dialog was dismissed."""
    low = str(e).lower()
    return "request dismissed" in low or "not authorized" in low


def explain(what: str | None, e) -> str:
    """Dialog text: what failed, the error, and the advice if the cause is known."""
    if cancelled(e):
        return f"{what}: cancelled at the password prompt." if what else "Cancelled at the password prompt."
    head = f"{what} failed:\n{e}" if what else str(e)
    tip = advice(e)
    return f"{head}\n\n{tip}" if tip else head
