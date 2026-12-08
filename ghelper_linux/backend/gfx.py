"""supergfxd GPU modes, named like G-Helper: Eco / Standard / Ultimate (+ Optimized, done in the app)."""
from __future__ import annotations

import os

import dbus

from .. import sysfs
from . import pci

BUS, PATH, IF = "org.supergfxctl.Daemon", "/org/supergfxctl/Gfx", "org.supergfxctl.Daemon"
HYBRID, INTEGRATED, ASUS_MUX_DGPU = 0, 1, 5
MODE_TO_GFX = {"eco": INTEGRATED, "standard": HYBRID, "ultimate": ASUS_MUX_DGPU}
GFX_TO_MODE = {v: k for k, v in MODE_TO_GFX.items()}
# supergfxd UserActionRequired
ACTIONS = {0: "logout", 1: "reboot", 2: "switch_to_integrated", 3: "asus_egpu_disable", 4: "nothing"}


class GfxError(RuntimeError):
    pass


def _msg(e: dbus.DBusException) -> str:
    return e.get_dbus_message() or str(e)


def _d():
    try:
        return dbus.Interface(dbus.SystemBus().get_object(BUS, PATH), IF)
    except dbus.DBusException as e:
        raise GfxError(f"supergfxd not reachable: {_msg(e)}") from e


def _call(method: str, *args):
    """Call a supergfxd method; only GfxError escapes."""
    if os.environ.get("GHELPER_OFFLINE"):
        raise GfxError("supergfxd is not running (simulation)")
    try:
        return getattr(_d(), method)(*args)
    except dbus.DBusException as e:
        raise GfxError(f"supergfxd {method}: {_msg(e)}") from e


def available() -> tuple[bool, str]:
    if os.environ.get("GHELPER_OFFLINE"):
        return False, "supergfxd is not running (simulation)"
    try:
        _call("Version")
        return True, ""
    except GfxError as e:
        return False, f"supergfxd is not running ({e})"


def supported() -> list[str]:
    return [GFX_TO_MODE[int(m)] for m in _call("Supported") if int(m) in GFX_TO_MODE]


def mode() -> str:
    return GFX_TO_MODE.get(int(_call("Mode")), "standard")


def pending_mode() -> str | None:
    return GFX_TO_MODE.get(int(_call("PendingMode")))


def pending_action() -> str:
    return ACTIONS.get(int(_call("PendingUserAction")), "nothing")


def set_mode(name: str) -> str:
    """Switch GPU mode. Returns what the user must do next: nothing / logout / reboot."""
    if name not in MODE_TO_GFX:
        raise GfxError(f"unknown GPU mode {name!r}")
    return ACTIONS.get(int(_call("SetMode", dbus.UInt32(MODE_TO_GFX[name]))), "nothing")


# ---------------------------------------------------------------- apps holding the dGPU
# Compositors/X servers keep every GPU's DRI node open; never offer to kill them.
SESSION_COMMS = {"kwin_wayland", "kwin_x11", "Xorg", "Xwayland", "gnome-shell", "mutter", "sway", "Hyprland",
                 "plasmashell", "labwc", "weston", "cosmic-comp", "gnome-shell-wayland", "niri", "river"}


def gpu_device_nodes() -> set[str]:
    """Device nodes whose open fds block powering the dGPU off: /dev/nvidia* (prefix) and the dGPU render node."""
    nodes = set()
    g = pci.dgpu()
    if g and g.render_node:
        nodes.add(g.render_node)
    return nodes


def gpu_processes() -> list[tuple[int, str]]:
    """This user's processes holding the dGPU (/dev/nvidia* or its /dev/dri render node)."""
    me, out = os.getuid(), []
    proc = sysfs.p("/proc")
    nodes = gpu_device_nodes()
    for pid in filter(str.isdigit, os.listdir(proc)):
        try:
            if os.stat(f"{proc}/{pid}").st_uid != me or int(pid) == os.getpid():
                continue
            with open(f"{proc}/{pid}/comm") as f:
                comm = f.read().strip()
            for fd in os.listdir(f"{proc}/{pid}/fd"):
                tgt = os.readlink(f"{proc}/{pid}/fd/{fd}")
                if tgt.startswith("/dev/nvidia") or (tgt in nodes and comm not in SESSION_COMMS):
                    out.append((int(pid), comm))
                    break
        except OSError:
            continue
    return out


def stop_gpu_apps(timeout: float = 3.0) -> list[str]:
    """SIGTERM (then SIGKILL) this user's apps using the dGPU, like G-Helper's 'Stop GPU applications'."""
    import signal
    import time
    procs = gpu_processes()
    for pid, _ in procs:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    end = time.time() + timeout
    while time.time() < end and any(os.path.exists(f"/proc/{p}") for p, _ in procs):
        time.sleep(0.2)
    for pid, _ in procs:
        if os.path.exists(f"/proc/{pid}"):
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
    return [name for _, name in procs]
