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


def _supergfxd() -> bool:
    if os.environ.get("GHELPER_OFFLINE"):
        return False
    try:
        _call("Version")
        return True
    except GfxError:
        return False


def backend() -> str:
    """'supergfxd', 'sysfs' (ASUS firmware attributes, like G-Helper's ACPI calls) or '' (no GPU switching)."""
    if _supergfxd():
        return "supergfxd"
    return "sysfs" if _attr("dgpu_disable") or _attr("gpu_mux_mode") else ""


def available() -> tuple[bool, str]:
    if backend():
        return True, ""
    return False, "No GPU switching on this laptop (no supergfxd and no dgpu_disable/gpu_mux_mode firmware attribute)"


def supported() -> list[str]:
    if backend() == "sysfs":
        return _sysfs_supported()
    return [GFX_TO_MODE[int(m)] for m in _call("Supported") if int(m) in GFX_TO_MODE]


def mode() -> str:
    if backend() == "sysfs":
        return _sysfs_mode()
    return GFX_TO_MODE.get(int(_call("Mode")), "standard")


def pending_mode() -> str | None:
    if backend() == "sysfs":
        return _pending.get("mode")
    return GFX_TO_MODE.get(int(_call("PendingMode")))


def pending_action() -> str:
    if backend() == "sysfs":
        return "reboot" if sysfs.read(f"{ARMOURY}/pending_reboot") == "1" or _pending.get("mode") else "nothing"
    return ACTIONS.get(int(_call("PendingUserAction")), "nothing")


def set_mode(name: str) -> str:
    """Switch GPU mode. Returns what the user must do next: nothing / logout / reboot."""
    if name not in MODE_TO_GFX:
        raise GfxError(f"unknown GPU mode {name!r}")
    if backend() == "sysfs":
        return _sysfs_set_mode(name)
    return ACTIONS.get(int(_call("SetMode", dbus.UInt32(MODE_TO_GFX[name]))), "nothing")


# ---------------------------------------------------------------- without supergfxd
# G-Helper flips the same firmware switches through ACPI (GPUEco 0x00090020, GPUMux 0x00090016).
# Linux also needs the dGPU detached from PCI before it is powered off, and a rescan after.
ARMOURY = "/sys/class/firmware-attributes/asus-armoury/attributes"
NB_WMI = "/sys/devices/platform/asus-nb-wmi"
_pending: dict = {}


def _attr(name: str) -> str | None:
    """Writable path of a GPU firmware switch: asus-armoury, else the older asus-nb-wmi node."""
    for path in (f"{ARMOURY}/{name}/current_value", f"{NB_WMI}/{name}"):
        if sysfs.exists(path):
            return path
    return None


def _sysfs_supported() -> list[str]:
    out = []
    if _attr("dgpu_disable"):
        out += ["eco", "standard"]
    if _attr("gpu_mux_mode"):
        out += ["standard", "ultimate"] if "standard" not in out else ["ultimate"]
    return out


def _sysfs_mode() -> str:
    mux = _attr("gpu_mux_mode")
    if mux and sysfs.read_int(mux) == 0:
        return "ultimate"
    eco = _attr("dgpu_disable")
    if eco and sysfs.read_int(eco) == 1:
        return "eco"
    return "standard"


def _write(path: str, value):
    try:
        sysfs.write(path, value)
    except sysfs.SysfsError as e:
        raise GfxError(str(e)) from e


def _sysfs_set_mode(name: str) -> str:
    cur = _sysfs_mode()
    if name == cur:
        return "nothing"
    mux = _attr("gpu_mux_mode")
    if name == "ultimate" or cur == "ultimate":     # MUX switch: takes effect after a reboot
        if not mux:
            raise GfxError("This laptop has no GPU MUX")
        _write(mux, 0 if name == "ultimate" else 1)
        _pending["mode"] = name
        return "reboot"
    eco = _attr("dgpu_disable")
    if not eco:
        raise GfxError("This laptop can't turn the dGPU off")
    if name == "eco":
        if gpu_processes():
            raise GfxError("Apps are still using the dGPU")
        g = pci.dgpu()
        if g:   # detach every function of the dGPU slot (GPU + HDMI audio), like supergfxd
            slot = g.bdf.rsplit(".", 1)[0]
            for fn in sysfs.glob(f"/sys/bus/pci/devices/{slot}.*"):
                _write(f"{fn}/remove", 1)
        _write(eco, 1)
    else:
        _write(eco, 0)
        _write("/sys/bus/pci/rescan", 1)
    return "nothing"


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
