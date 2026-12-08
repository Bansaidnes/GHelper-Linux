"""supergfxd GPU modes, named like G-Helper: Eco / Standard / Ultimate (+ Optimized, done in the app)."""
from __future__ import annotations

import dbus

BUS, PATH, IF = "org.supergfxctl.Daemon", "/org/supergfxctl/Gfx", "org.supergfxctl.Daemon"
HYBRID, INTEGRATED, ASUS_MUX_DGPU = 0, 1, 5
MODE_TO_GFX = {"eco": INTEGRATED, "standard": HYBRID, "ultimate": ASUS_MUX_DGPU}
GFX_TO_MODE = {v: k for k, v in MODE_TO_GFX.items()}
# supergfxd UserActionRequired
ACTIONS = {0: "logout", 1: "reboot", 2: "switch_to_integrated", 3: "asus_egpu_disable", 4: "nothing"}


class GfxError(RuntimeError):
    pass


def _d():
    try:
        return dbus.Interface(dbus.SystemBus().get_object(BUS, PATH), IF)
    except dbus.DBusException as e:
        raise GfxError(f"supergfxd not reachable: {e.get_dbus_message()}") from e


def available() -> tuple[bool, str]:
    try:
        _d().Version()
        return True, ""
    except (GfxError, dbus.DBusException) as e:
        return False, f"supergfxd is not running ({e})"


def supported() -> list[str]:
    return [GFX_TO_MODE[int(m)] for m in _d().Supported() if int(m) in GFX_TO_MODE]


def mode() -> str:
    return GFX_TO_MODE.get(int(_d().Mode()), "standard")


def pending_mode() -> str | None:
    m = int(_d().PendingMode())
    return GFX_TO_MODE.get(m)


def pending_action() -> str:
    return ACTIONS.get(int(_d().PendingUserAction()), "nothing")


def set_mode(name: str) -> str:
    """Switch GPU mode. Returns what the user must do next: nothing / logout / reboot."""
    try:
        return ACTIONS.get(int(_d().SetMode(dbus.UInt32(MODE_TO_GFX[name]))), "nothing")
    except dbus.DBusException as e:
        raise GfxError(e.get_dbus_message()) from e
