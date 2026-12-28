"""GPU modes, named like G-Helper: Eco / Standard / Ultimate (+ Optimized, done in the app).

Backends, first that works: cardwire (cardwired over D-Bus: Eco = Integrated, Standard = Hybrid, both without a
reboot, the dGPU is blocked with eBPF; Ultimate stays the firmware MUX); the ASUS firmware attributes
(dgpu_disable / gpu_mux_mode, like G-Helper's ACPI calls). supergfxd is not used: archived upstream."""
from __future__ import annotations

import os
import re
import time
import subprocess

import dbus

from .. import sysfs
from . import pci

MODES = ("eco", "standard", "ultimate")
CW_BUS, CW_PATH = "org.opengamingcollective.cardwire", "/org/opengamingcollective/cardwire"
CW_MODE_IF = "org.opengamingcollective.cardwire.Mode"
CW_INTEGRATED, CW_HYBRID, CW_SMART = 0, 1, 3
CW_TO_MODE = {CW_INTEGRATED: "eco", CW_HYBRID: "standard", CW_SMART: "standard"}   # smart: dGPU on demand
MODE_TO_CW = {"eco": "integrated", "standard": "hybrid"}
CW_CONFIRM_TRIES = 10                 # x 0.3 s: cardwire's Mode must show the switch
DGPU_TIMEOUT_S = 330
NONE_MSG = "GPU modes need cardwire, and cardwired isn't running"


class GfxError(RuntimeError):
    pass


READ_TIMEOUT_S = 5          # not D-Bus's 25 s: a hung cardwired must not freeze the window for that long
_SIM: dict = {}             # --simulate / fixtures: a cardwire that follows the fixture's firmware


def _simulated() -> bool:
    return bool(os.environ.get("GHELPER_OFFLINE") or sysfs.ROOT)


def _sim_cardwire(method: str | None):
    eco = _attr("dgpu_disable")
    if not eco and not _attr("gpu_mux_mode"):
        return None
    if "mode" not in _SIM:
        _SIM["mode"] = CW_INTEGRATED if eco and sysfs.read_int(eco) == 1 else CW_HYBRID
    if method is None:
        return _SIM["mode"]
    if method == "AvailableModes":
        return [CW_INTEGRATED, CW_HYBRID, CW_SMART] if eco else [CW_HYBRID]
    return None


def _cardwire(method: str | None = None):
    """cardwired's Mode: the property (method None) or a method's result; None when cardwired isn't there."""
    if _simulated():                                            # simulation / fixtures: never the real machine
        return _sim_cardwire(method)
    try:
        obj = dbus.SystemBus().get_object(CW_BUS, CW_PATH, introspect=False)   # no XML round trip each call
        if method is None:
            return int(dbus.Interface(obj, "org.freedesktop.DBus.Properties").Get(CW_MODE_IF, "Mode",
                                                                                    timeout=READ_TIMEOUT_S))
        return getattr(dbus.Interface(obj, CW_MODE_IF), method)()
    except (dbus.DBusException, TypeError, ValueError):
        return None


def backend() -> str:
    """'cardwire' while cardwired runs, else '' (no GPU modes). cardwire is required: it keeps the dGPU blocked and
    powered down without taking it off the bus, which works while the desktop has the card open. The firmware's
    dgpu_disable is only touched to undo a leftover from supergfxd or older versions of this app."""
    return "cardwire" if _cardwire() is not None else ""


def cardwire_installed() -> bool:
    import shutil
    return bool(shutil.which("cardwire") or os.path.exists("/usr/bin/cardwired"))


_redetected: list = [False]


def redetect_eco() -> bool:
    """cardwire offers Integrated (Eco) only when it sees a discrete GPU next to the default integrated one. It
    decides the GPU types once, when it starts, and cardwired starts early in boot, before the NVIDIA driver
    answers Vulkan/NVML: the dGPU is then not marked discrete and only Hybrid/Manual are offered (seen on a GU605CW
    with an RTX 5080). A restart of cardwired after login detects it correctly; done once per app run, through the
    root helper. Returns True when Eco is offered now."""
    def has_eco():
        try:
            return CW_INTEGRATED in {int(m) for m in (_cardwire("AvailableModes") or [])}
        except (TypeError, ValueError):
            return False
    if has_eco():
        return True
    mux = _attr("gpu_mux_mode")
    if mux and sysfs.read_int(mux) == 0:
        return False                    # Ultimate: the dGPU is the default GPU, a restart can't change that
    if _redetected[0] or not _attr("dgpu_disable") or backend() != "cardwire":
        return False                    # no switchable dGPU in the firmware: nothing to detect
    _redetected[0] = True
    import time
    try:
        sysfs.run_helper("restart-cardwire")
    except sysfs.SysfsError as e:
        raise GfxError(f"cardwire: {e}") from e
    for _ in range(30):                 # cardwired takes a moment to claim its D-Bus name again
        time.sleep(0.5)
        if has_eco():
            return True
    return False


# ---------------------------------------------------------------- supergfxd -> cardwire
_sgfx_cache: list = [0.0, False]


def supergfxd_active() -> bool:
    """supergfxd.service running (cached 5 s: the GPU panel asks on every refresh)."""
    import time
    if os.environ.get("GHELPER_OFFLINE") or sysfs.ROOT:
        return False
    if time.monotonic() - _sgfx_cache[0] > 5:
        try:
            r = subprocess.run(["systemctl", "-q", "is-active", "supergfxd.service"], stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=5)
            _sgfx_cache[1] = r.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            _sgfx_cache[1] = False
        _sgfx_cache[0] = time.monotonic()
    return _sgfx_cache[1]


CARDWIRE_GUIDE = "https://opengamingcollective.github.io/cardwire/getting-started/installation.html"


def cardwire_install_cmd() -> list[str] | None:
    """How to install cardwire from this distro's repositories: [] when it is installed, None when the app can't
    (Arch without CachyOS's repo: AUR; Debian/Ubuntu: a .deb; image-based systems), then the guide opens."""
    import shutil
    if cardwire_installed():
        return []
    if os.path.exists("/run/ostree-booted"):
        return None
    try:
        if shutil.which("pacman") and subprocess.run(["pacman", "-Si", "cardwire"], stdin=subprocess.DEVNULL,
                                                     capture_output=True, timeout=30).returncode == 0:
            return ["pacman", "-S", "--needed", "--noconfirm", "cardwire"]
        if shutil.which("dnf") and subprocess.run(["dnf", "-q", "info", "cardwire"], stdin=subprocess.DEVNULL,
                                                  capture_output=True, timeout=120).returncode == 0:
            return ["dnf", "-y", "install", "cardwire"]     # Fedora with the Terra repository
    except (OSError, subprocess.TimeoutExpired):
        return None
    return None


def setup_cardwire() -> str:
    """Install cardwire if the distro has it (pkexec asks for the password), then the root helper disables
    supergfxd, undoes a firmware Eco left over, and enables and starts cardwired. Blocking: off the UI thread."""
    import time
    cmd = cardwire_install_cmd()
    if cmd is None:
        raise GfxError("cardwire isn't in this distro's repositories. Install it with its guide (it opens now), "
                       "then press this button again.")
    if cmd:
        r = subprocess.run(["pkexec", *cmd], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=900)
        if r.returncode:
            lines = (r.stderr.strip() or r.stdout.strip()).splitlines()
            raise GfxError(f"Installing cardwire failed: {lines[-1] if lines else r.returncode}")
    _use_cardwire()
    for _ in range(20):                         # cardwired takes a moment to claim its D-Bus name
        if _cardwire() is not None:
            break
        time.sleep(0.5)
    return "GPU modes now use cardwire" + (" (installed)" if cmd else "")


def _use_cardwire():
    r = subprocess.run(["pkexec", sysfs.HELPER, "use-cardwire"], stdin=subprocess.DEVNULL, capture_output=True,
                       text=True, timeout=300)
    _sgfx_cache[0] = 0.0
    if r.returncode:
        lines = (r.stderr.strip() or r.stdout.strip()).splitlines()
        raise GfxError(lines[-1] if lines else f"Starting cardwire failed (exit {r.returncode})")


def ensure_cardwire() -> str:
    """At every start: cardwire stays the GPU-mode service. Installed but not running (stopped, disabled, or
    supergfxd back): enabled and started again through the root helper (no password in the active session).
    Returns what was done, '' when nothing was needed or cardwire isn't installed."""
    if os.environ.get("GHELPER_OFFLINE") or sysfs.ROOT or not cardwire_installed():
        return ""
    if _cardwire() is not None and not supergfxd_active():
        return ""
    ok, _why = sysfs.helper_available()
    if not ok:
        return ""
    _use_cardwire()
    return "cardwired started again"


def _cardwire_cli(*args: str) -> str | None:
    """`cardwire <args>` output, None when it fails or cardwire isn't there."""
    if os.environ.get("GHELPER_OFFLINE") or sysfs.ROOT:
        return None
    try:
        r = subprocess.run(["cardwire", *args], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def cardwire_dgpu_id() -> str | None:
    """cardwire's id of the offload dGPU (`cardwire list`: the DISCRETE row that isn't DEFAULT)."""
    out = _cardwire_cli("list") or ""
    for line in out.splitlines():
        cols = line.split()
        if cols and cols[0].isdigit() and "(*)" in line:
            flags = re.findall(r"\((\*| )\)", line)       # DEFAULT, DISCRETE
            if len(flags) >= 2 and flags[0] == " " and flags[1] == "*":
                return cols[0]
    return None


def cardwire_dgpu_power() -> str | None:
    """The dGPU's power state as cardwired reads it (D0, D3Hot, D3Cold). In Eco cardwire hides the dGPU's sysfs
    entries from everyone else, so this is the only way to see whether it powered down."""
    gid = cardwire_dgpu_id()
    out = _cardwire_cli("gpu", "--power", gid) if gid else None
    return out.strip() or None if out else None


def cardwire_dgpu_bdf() -> str | None:
    """The PCI address of cardwire's offload dGPU (`cardwire list`), readable while Eco hides it from lspci/sysfs."""
    gid = cardwire_dgpu_id()
    for line in (_cardwire_cli("list") or "").splitlines():
        cols = line.split()
        if gid and cols and cols[0] == gid:
            m = re.search(r"\b[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]\b", line)
            return m.group(0) if m else None
    return None


def cardwire_dgpu_lsof() -> list[str]:
    """`cardwire gpu --lsof` as lines: every open dGPU node with the programs holding it, the desktop included."""
    gid = cardwire_dgpu_id()
    out = _cardwire_cli("gpu", "--lsof", gid) if gid else None
    return [" ".join(line.split()) for line in (out or "").splitlines() if line.strip()]


def cardwired_log(pattern: str = r"^\[(WARN|ERROR) ?\]", limit: int = 12) -> list[str]:
    """cardwired's own warnings and errors this boot (the system journal, readable without root on most distros),
    without the BPF verifier dump that follows a failed program load."""
    if os.environ.get("GHELPER_OFFLINE") or sysfs.ROOT:
        return []
    try:
        r = subprocess.run(["journalctl", "-b", "-u", "cardwired.service", "-o", "cat", "--no-pager", "-q"],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return []
    rows = [line.strip() for line in r.stdout.splitlines()
            if re.search(pattern, line.strip()) and "not fully ready" not in line]
    rows = [re.sub(r"Verifier output:.*", "Verifier output: ...", line) for line in rows]
    return list(dict.fromkeys(rows))[-limit:]


def cardwire_dgpu_card() -> tuple[str, list[str]] | None:
    """The dGPU's display node and the programs that have it open: ("card0", ["kwin_wayland", ...]). None when
    cardwire doesn't say."""
    for line in cardwire_dgpu_lsof():
        m = re.match(r"/dev/dri/(card\d+):", line)
        if m:
            return m.group(1), re.findall(r'"([^"]+)"', line)
    return None


def cardwire_hybrid() -> bool:
    """cardwire hides the dGPU from nobody (in Smart it still does, from every app not on its list)."""
    return _cardwire() == CW_HYBRID


def cardwire_dgpu_users() -> list[str]:
    """Process names with the dGPU's own device nodes open (`cardwire gpu --lsof`). The shared NVIDIA nodes
    (/dev/nvidiactl, nvidia-uvm, nvidia-modeset) don't count: apps that render on the iGPU open them too, and
    holding them doesn't keep the dGPU powered."""
    gid = cardwire_dgpu_id()
    out = _cardwire_cli("gpu", "--lsof", gid) if gid else None
    names = set()
    for line in (out or "").splitlines():
        m = re.match(r"\s*(\S+?):\s*\[", line)
        if m and is_shared_nvidia_node(m.group(1)):
            continue
        names.update(re.findall(r'"([^"]+)"', line))
    return sorted(names)


def cardwire_display_switch() -> bool:
    """cardwire's ExternalDisplayAutoSwitch: Integrated goes back to Hybrid while a monitor is on the dGPU."""
    out = _cardwire_cli("config", "external-display-auto-switch")
    return bool(out and out.strip().lower().endswith("true"))


def set_cardwire_display_switch(on: bool) -> bool:
    if _cardwire_cli("config", "external-display-auto-switch", "true" if on else "false") is None:
        return False
    _cardwire_cli("config", "save")
    return True


def cardwire_battery_auto() -> bool:
    """cardwire's own AC/battery switching (Config BatteryAutoSwitch), which would fight Optimized."""
    out = _cardwire_cli("config", "battery-auto-switch")
    return bool(out and out.strip().lower().endswith("true"))


def disable_cardwire_battery_auto() -> bool:
    """Turn cardwire's battery auto-switch off and save its config (any user may: cardwire has no polkit)."""
    if _cardwire_cli("config", "battery-auto-switch", "false") is None:
        return False
    _cardwire_cli("config", "save")
    return True


def _need() -> str:
    b = backend()
    if not b:
        raise GfxError(NONE_MSG)
    return b


def available() -> tuple[bool, str]:
    return (True, "") if backend() else (False, NONE_MSG)


def supported() -> list[str]:
    _need()
    avail = {int(m) for m in (_cardwire("AvailableModes") or [])}
    out = (["eco"] if CW_INTEGRATED in avail else []) + ["standard"]
    return out + (["ultimate"] if _attr("gpu_mux_mode") else [])


_last_mode: list[str | None] = [None]


def mode() -> str:
    cur = _cardwire()               # one call: cardwired logs every one of them
    if cur is None:
        _last_mode[0] = None
        raise GfxError(NONE_MSG)
    mux = _attr("gpu_mux_mode")
    if mux and sysfs.read_int(mux) == 0:
        _last_mode[0] = "ultimate"
    else:
        _last_mode[0] = CW_TO_MODE.get(cur, "standard")
    return _last_mode[0]


def last_mode() -> str | None:
    """What mode() said last, without asking cardwired: for timers. None: never asked, or no GPU modes."""
    return _last_mode[0]


def pending_mode() -> str | None:
    _need()
    return _pending.get("mode")


def pending_action() -> str:
    """nothing / reboot. asus-armoury's pending_reboot stays 1 after every XG Mobile switch on some models
    (GV601RE) although nothing is pending: it only counts when a switch of ours set it."""
    _need()
    return "reboot" if _pending.get("mode") else "nothing"


def set_mode(name: str) -> str:
    """Switch GPU mode. Returns what the user must do next: nothing / reboot."""
    if name not in MODES:
        raise GfxError(f"unknown GPU mode {name!r}")
    _need()
    return _cardwire_set_mode(name)


# ---------------------------------------------------------------- firmware attributes
# G-Helper flips the same firmware switches through ACPI (GPUEco 0x00090020, GPUMux 0x00090016). Here only the
# MUX (Ultimate) is switched in the firmware; Eco is cardwire's Integrated mode.
ARMOURY = "/sys/class/firmware-attributes/asus-armoury/attributes"
NB_WMI = "/sys/devices/platform/asus-nb-wmi"
_pending: dict = {}


def _attr(name: str) -> str | None:
    """Writable path of a GPU firmware switch: asus-armoury, else the older asus-nb-wmi node."""
    for path in (f"{ARMOURY}/{name}/current_value", f"{NB_WMI}/{name}"):
        if sysfs.exists(path):
            return path
    return None


def _write(path: str, value):
    try:
        sysfs.write(path, value)
    except sysfs.SysfsError as e:
        raise GfxError(str(e)) from e



def sync_asusd(values: dict | None = None):
    """Empty asusd's deferred GPU queue after a switch of ours, so its shutdown step can't undo it."""
    from . import asusd
    asusd.sync_gpu_attrs(values)


def _mux_switch(name: str) -> str:
    """The firmware MUX (Ultimate): takes effect after a reboot."""
    mux = _attr("gpu_mux_mode")
    if not mux:
        raise GfxError("This laptop has no GPU MUX")
    _write(mux, 0 if name == "ultimate" else 1)
    sync_asusd({"gpu_mux_mode": 0 if name == "ultimate" else 1})
    _pending["mode"] = name
    return "reboot"


_cw_memory: dict = {}              # "smart": cardwire was in Smart before Eco, so Standard goes back to it
standard_smart = False             # the user's choice (Extra): Standard is cardwire's Smart, not Hybrid


def smart_available() -> bool:
    """cardwire offers Smart: the dGPU only for the apps allowed in its list."""
    try:
        return backend() == "cardwire" and CW_SMART in {int(m) for m in (_cardwire("AvailableModes") or [])}
    except (TypeError, ValueError):
        return False


def set_standard_smart(on: bool):
    """Remember the choice; in Standard, switch cardwire between Hybrid and Smart right away."""
    global standard_smart
    standard_smart = bool(on)
    cur = _cardwire()
    want = CW_SMART if on else CW_HYBRID
    if cur in (CW_HYBRID, CW_SMART) and cur != want and mode() == "standard":
        if _cardwire_cli("set", "smart" if on else "hybrid") is None:
            raise GfxError("cardwire didn't switch")


def _cardwire_set_mode(name: str) -> str:
    cur = mode()
    if name == cur:
        return "nothing"
    if name == "ultimate" or cur == "ultimate":
        return _mux_switch(name)
    target = MODE_TO_CW[name]
    if name == "eco":
        _cw_memory["smart"] = _cardwire() == CW_SMART
    elif _cw_memory.pop("smart", False) or standard_smart:
        target = "smart"            # Optimized/Standard after Eco must not drop a Smart user into Hybrid
    # No refusal while apps hold the dGPU: cardwire blocks new opens, so the caller stops them *after* the switch
    # (an app that restarts its GPU process, like Chrome, then lands on the iGPU instead of grabbing the dGPU again).
    if os.environ.get("GHELPER_OFFLINE"):          # --simulate (fixture tests stub `cardwire set` themselves)
        _SIM["mode"] = {"integrated": CW_INTEGRATED, "hybrid": CW_HYBRID, "smart": CW_SMART}[target]
        return "nothing"
    try:
        r = subprocess.run(["cardwire", "set", target], stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise GfxError(f"cardwire: {e}") from e
    if r.returncode:
        raise GfxError(f"cardwire: {(r.stderr or r.stdout).strip() or 'failed'}")
    # `cardwire set` returning 0 isn't proof (issue #3: the panel showed the new mode, the GPU stayed as it was)
    want = {"integrated": CW_INTEGRATED, "hybrid": CW_HYBRID, "smart": CW_SMART}[target]
    now = None
    for _ in range(CW_CONFIRM_TRIES):
        now = _cardwire()
        if now == want:
            break
        time.sleep(0.3)
    else:
        names = {CW_INTEGRATED: "Integrated", CW_HYBRID: "Hybrid", CW_SMART: "Smart"}
        raise GfxError(f"cardwire accepted the switch to {target.capitalize()}, but it is still in "
                       f"{names.get(now, 'an unknown')} mode")
    sync_asusd()                    # a dgpu_disable=1 still queued in asusd would cut the dGPU at shutdown
    return "nothing"


def firmware_standard_for_boot():
    """FX506HC/FA808U (upstream StandardModeFix): these don't boot properly with the dGPU off, so Eco is undone in
    the firmware before shutdown. No rescan: the next boot finds the dGPU."""
    eco = _attr("dgpu_disable")
    if eco and sysfs.read_int(eco) == 1:
        _write(eco, 0)
        sync_asusd({"dgpu_disable": 0})


def _dgpu_helper(state: str):
    """`ghelper-linux-helper dgpu on`: dgpu_disable 0 and a PCI rescan (a dGPU missing at start, GU605/H7606)."""
    try:
        r = subprocess.run(["pkexec", sysfs.HELPER, "dgpu", state], stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=DGPU_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise GfxError(f"dGPU {state}: {e}") from e
    if r.returncode:
        lines = (r.stdout.strip() or r.stderr.strip()).splitlines()
        raise GfxError(lines[-1] if lines else f"dGPU {state} failed (exit {r.returncode})")


# ---------------------------------------------------------------- apps holding the dGPU
# Compositors/X servers keep every GPU's DRI node open; never offer to kill them.
VM_PREFIXES = ("qemu-system", "VBoxHeadless", "VirtualBoxVM")   # virtual machines: never stopped without asking


def is_vm(comm: str) -> bool:
    return comm.startswith(VM_PREFIXES)


SESSION_COMMS = {"kwin_wayland", "kwin_x11", "Xorg", "Xwayland", "gnome-shell", "mutter", "sway", "Hyprland",
                 "plasmashell", "labwc", "weston", "cosmic-comp", "gnome-shell-wayland", "niri", "river"}


SHARED_NVIDIA = re.compile(r"/dev/nvidia(ctl|-uvm|-uvm-tools|-modeset|-caps/.*)")


def is_shared_nvidia_node(path: str) -> bool:
    """/dev/nvidiactl and friends: one node for all NVIDIA GPUs, opened by NVIDIA's libraries in every app that
    loads them, even one that renders on the iGPU. /dev/nvidia0, 1, ... are the GPUs themselves."""
    return bool(SHARED_NVIDIA.fullmatch(path))


def gpu_device_nodes() -> set[str]:
    """Device nodes whose open fds block powering the dGPU off: /dev/nvidia* (prefix) and the dGPU's DRM nodes
    (render and card, as the root helper counts them)."""
    nodes = set()
    g = pci.dgpu()
    if g:
        nodes.update(n for n in (g.render_node, g.card_node) if n)
    return nodes


def gpu_processes(shared: bool = False) -> list[tuple[int, str]]:
    """This user's processes holding the dGPU: /dev/nvidia0, 1, ... or its /dev/dri nodes, the ones that keep it
    powered. shared: also the shared NVIDIA nodes (/dev/nvidiactl ...), which must close before the driver lets
    go of a GPU (the XG Mobile switch) but don't keep a GPU awake (Eco)."""
    me, out = os.getuid(), []
    proc = sysfs.p("/proc")
    nodes = gpu_device_nodes()
    for pid in filter(str.isdigit, os.listdir(proc)):
        try:
            if os.stat(f"{proc}/{pid}").st_uid != me or int(pid) == os.getpid():
                continue
            comm = sysfs.proc_comm(pid)
            if comm is None or comm in SESSION_COMMS:   # gone, or the compositor (killing it ends the session)
                continue
            fds = os.listdir(f"{proc}/{pid}/fd")
        except OSError:
            continue
        for fd in fds:
            try:                            # GPU processes open and close fds all the time: one gone is no reason
                tgt = os.readlink(f"{proc}/{pid}/fd/{fd}")     # to skip the whole process
            except OSError:
                continue
            if tgt in nodes or (tgt.startswith("/dev/nvidia") and (shared or not is_shared_nvidia_node(tgt))):
                out.append((int(pid), comm))
                break
    return out


def stop_gpu_apps(timeout: float = 3.0, include_vms: bool = False, shared: bool = False, procs=None) -> list[str]:
    """SIGTERM (then SIGKILL) this user's apps using the dGPU, like G-Helper's 'Stop GPU applications'.
    Virtual machines only with include_vms (after the user confirmed): killing one loses its guest's work.
    shared: as gpu_processes (the XG Mobile switch). procs: stop these instead of looking them up."""
    import signal
    import time
    procs = [p for p in (gpu_processes(shared=shared) if procs is None else procs) if include_vms or not is_vm(p[1])]
    for pid, _ in procs:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    end = time.time() + timeout
    while time.time() < end and any(os.path.exists(f"/proc/{p}") for p, _ in procs):
        time.sleep(0.2)
    killed = []
    for pid, _ in procs:
        if os.path.exists(f"/proc/{pid}"):
            try:
                os.kill(pid, signal.SIGKILL)
                killed.append(pid)
            except OSError:
                pass
    end = time.time() + 1.0             # SIGKILL isn't instant either: the switch checks right after this
    while killed and time.time() < end and any(os.path.exists(f"/proc/{p}") for p in killed):
        time.sleep(0.1)
    return [name for _, name in procs]
