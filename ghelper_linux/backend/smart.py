"""cardwire's Smart mode: the NVIDIA GPU only for the apps allowed in cardwire's list (SmartPolicy on
org.opengamingcollective.cardwire). cardwire adds an app the first time it asks for the dGPU in Smart; the
user allows or blocks it here. `ghelper-linux --dgpu CMD` starts one program on the dGPU."""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass

from . import gfx

SMART_IF = "org.opengamingcollective.cardwire.SmartPolicy"
BLOCKED, ALLOWED = 0, 1
# PRIME render offload, for --dgpu without cardwire (what `prime-run` sets)
OFFLOAD_ENV = {"__NV_PRIME_RENDER_OFFLOAD": "1", "__GLX_VENDOR_LIBRARY_NAME": "nvidia",
               "__VK_LAYER_NV_optimus": "NVIDIA_only", "DRI_PRIME": "1"}


class SmartError(RuntimeError):
    pass


@dataclass
class App:
    app_id: str
    name: str
    allowed: bool


def _iface():
    import dbus
    if os.environ.get("GHELPER_OFFLINE"):
        raise SmartError("cardwire isn't available")
    try:
        return dbus.Interface(dbus.SystemBus().get_object(gfx.CW_BUS, gfx.CW_PATH), SMART_IF)
    except dbus.DBusException as e:
        raise SmartError(f"cardwire: {e.get_dbus_message() or e}") from e


def apps() -> list[App]:
    """cardwire's app list, by name. The value is (display_name, desktop_file_id?, icon_name?, policy)."""
    import dbus
    try:
        raw = _iface().GetAppPolicies()
    except dbus.DBusException as e:
        raise SmartError(f"cardwire: {e.get_dbus_message() or e}") from e
    out = [App(str(k), str(v[0]) or str(k), int(v[3]) == ALLOWED) for k, v in raw.items()]
    return sorted(out, key=lambda a: a.name.lower())


def set_allowed(app_id: str, allowed: bool):
    import dbus
    try:
        _iface().SetAppPolicy(app_id, dbus.Int32(ALLOWED if allowed else BLOCKED))
    except dbus.DBusException as e:
        raise SmartError(f"cardwire: {e.get_dbus_message() or e}") from e


def launch_argv(cmd: list[str]) -> tuple[list[str], dict]:
    """How to start cmd on the dGPU: through `cardwire launch` (it lets the process past Smart's block and sets
    the offload variables), else with the PRIME offload variables alone."""
    if not cmd:
        raise SmartError("usage: ghelper-linux --dgpu PROGRAM [ARGS...]")
    if gfx.backend() == "cardwire" and shutil.which("cardwire"):
        return ["cardwire", "launch", "--", *cmd], {}
    return list(cmd), dict(OFFLOAD_ENV)
