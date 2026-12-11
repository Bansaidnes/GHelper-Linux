"""XG Mobile diagnostics: one block of text a tester pastes into a GitHub issue.

Everything here is read-only and works without root. No serial numbers, MAC addresses or user names: only the
firmware switches, the PCI GPUs and their drivers, the services that take part in a switch, the helper's step log
and the kernel lines about GPUs."""
from __future__ import annotations

import os
import platform
import re
import subprocess

from .. import __version__, sysfs

ARMOURY = "/sys/class/firmware-attributes/asus-armoury/attributes"
NB_WMI = "/sys/devices/platform/asus-nb-wmi"
PCI = "/sys/bus/pci/devices"
PARTIAL = "/run/ghelper-linux/xgm-partial"
ATTRS = ("egpu_enable", "egpu_connected", "dgpu_disable", "dgpu_power_state", "gpu_mux_mode")   # power_state: 7.4
SERVICES = ("asusd", "asus-shutdown", "cardwired", "supergfxd", "nvidia-powerd", "nvidia-persistenced")
KERNEL_GREP = r"egpu|xg.?mobile|NVRM|nvidia|amdgpu|pciehp|pcieport|asus.armoury|asus.wmi|AER|D3cold|fallen off"
ASUSD_GREP = r"egpu|GPU attribute|deferred|gpu_mux|dgpu"
# harmless NVIDIA driver chatter that would push the useful lines out
NOISE = ("nvAssertOkFailedNoLog", "GetNumTpcsForGpc", "Enabling HDA controller", "uses VM inv eng")


def _run(*cmd, timeout=10) -> str:
    try:
        r = subprocess.run(list(cmd), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"({cmd[0]}: {e})"
    return (r.stdout or r.stderr).strip()


def _read(path: str) -> str:
    v = sysfs.read(path)
    return "-" if v is None else v


def _attrs() -> list[str]:
    out = []
    for name in ATTRS:
        for path in (f"{ARMOURY}/{name}/current_value", f"{NB_WMI}/{name}"):
            if sysfs.exists(path):
                extra = ""
                opts = f"{ARMOURY}/{name}/possible_values"
                if path.startswith(ARMOURY) and sysfs.exists(opts):
                    extra = f"  (possible: {_read(opts)})"
                out.append(f"{name} = {_read(path)}  [{'asus-armoury' if path.startswith(ARMOURY) else 'asus-nb-wmi'}]"
                           + extra)
                break
        else:
            out.append(f"{name}: not present")
    out.append(f"pending_reboot = {_read(f'{ARMOURY}/pending_reboot')}")
    return out


def _pci() -> list[str]:
    """Display (0x03) and audio (0x0403) functions with ids, driver, power state and the port above them."""
    out = []
    base = sysfs.p(PCI)
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return ["(no PCI bus)"]
    for n in names:
        cls = _read(f"{PCI}/{n}/class")
        if not (cls.startswith("0x03") or cls.startswith("0x0403")):
            continue
        ids = f"{_read(f'{PCI}/{n}/vendor')[2:]}:{_read(f'{PCI}/{n}/device')[2:]}"
        sub = f"{_read(f'{PCI}/{n}/subsystem_vendor')[2:]}:{_read(f'{PCI}/{n}/subsystem_device')[2:]}"
        drv = os.path.basename(os.path.realpath(f"{base}/{n}/driver")) if os.path.exists(f"{base}/{n}/driver") else "-"
        port = os.path.basename(os.path.dirname(os.path.realpath(f"{base}/{n}")))
        out.append(f"{n}  class {cls}  {ids} (sub {sub})  driver {drv}  power {_read(f'{PCI}/{n}/power_state')}"
                   f"  d3cold_allowed {_read(f'{PCI}/{n}/d3cold_allowed')}  port {port}")
    return out or ["(no GPU on the PCI bus)"]


def _services() -> list[str]:
    out = []
    for s in SERVICES:
        active = _run("systemctl", "is-active", f"{s}.service")
        enabled = _run("systemctl", "is-enabled", f"{s}.service")
        if "could not be found" in enabled or enabled in ("", "not-found"):
            continue
        out.append(f"{s}: {active}, {enabled}")
    return out or ["(none of them installed)"]


def _dock() -> list[str]:
    try:
        from . import xgm
        d = xgm.device()
    except Exception as e:  # noqa: BLE001
        return [f"(USB check failed: {e})"]
    if d is None:
        return ["no XG Mobile on USB"]
    return [f"USB: {d.name} (pid {d.pid:#06x})" if hasattr(d, "pid") else f"USB: {d.name}"]


def _kwin_drm_devices(proc: str = "/proc", home: str | None = None) -> str:
    """Whether `--xgm-kde` is in place and which GPUs KWin was told to use. KWin's own environment is readable
    by root only (kwin_wayland has a file capability), so this reads the user manager's environment, which
    Plasma's startup fills from ~/.config/plasma-workspace/env, and KWin's /proc entry only where it can."""
    home = home or os.path.expanduser("~")
    installed = os.path.exists(f"{home}/.config/plasma-workspace/env/ghelper-linux-kwin.sh")
    value = None
    for pid in (p for p in os.listdir(proc) if p.isdigit()):
        try:
            with open(f"{proc}/{pid}/comm", "rb") as f:      # bytes: comm can end in half a UTF-8 character
                if f.read().decode("utf-8", "replace").strip() != "kwin_wayland":
                    continue
            with open(f"{proc}/{pid}/environ", "rb") as f:
                env = f.read().split(b"\0")
        except OSError:
            continue
        value = next((e.split(b"=", 1)[1].decode(errors="replace") for e in env
                      if e.startswith(b"KWIN_DRM_DEVICES=")), "")
        break
    if value is None:
        try:
            out = subprocess.run(["systemctl", "--user", "show-environment"], capture_output=True, text=True,
                                 timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        value = next((ln.split("=", 1)[1] for ln in out.splitlines() if ln.startswith("KWIN_DRM_DEVICES=")), "")
    return (f"--xgm-kde {'installed' if installed else 'not installed'}; "
            f"KWIN_DRM_DEVICES {value or 'not set (KWin uses every GPU)'}")

def _helper() -> list[str]:
    from . import xgm_live
    out = [f"root helper: {'installed' if os.path.exists(sysfs.HELPER) else 'missing'} ({sysfs.HELPER})",
           f"live switch unit: {'installed' if any(os.path.exists(u) for u in xgm_live.UNITS) else 'missing'}",
           f"iGPU link for KWin: {'yes' if os.path.exists('/dev/dri/ghelper-igpu-card') else 'no'}",
           f"KWin: {_kwin_drm_devices()}"]
    for name, path in (("last result", "/run/ghelper-linux/xgm-result"), ("steps", xgm_live.PROGRESS)):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read().strip()
        except OSError:
            text = "(none this boot)"
        out.append(f"{name}:")
        out += ["  " + line for line in text.splitlines()[-40:]] or ["  (empty)"]
    return out


def _holders() -> list[str]:
    from . import gfx
    try:
        procs = gfx.gpu_processes(shared=True)
    except Exception as e:  # noqa: BLE001
        return [f"(failed: {e})"]
    return [f"{pid} {name}" for pid, name in procs] or ["none of your apps"]


def _journal(*args, lines=60) -> list[str]:
    text = _run("journalctl", "-b", "-q", "--no-pager", "-o", "short-monotonic", *args, timeout=20)
    rows = [r for r in text.splitlines() if not any(n in r for n in NOISE)][-lines:]
    return rows or ["(nothing, or no permission to read the journal)"]


def _port() -> list[str]:
    """Every PCI hotplug slot (pciehp's and ACPI's: an ACPI slot on the dock GPU's own bus means Linux can answer
    the firmware's eject request), then each root port that owns one: its runtime PM and power state, and the ACPI
    node Linux bound every function below it to (the 6850M dock's switch should be ...GPP0.SWUS)."""
    import glob
    bdf = re.compile(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]")
    slots = {os.path.basename(f): _read(f"/sys/bus/pci/slots/{os.path.basename(f)}/address")
             for f in sorted(glob.glob(sysfs.p("/sys/bus/pci/slots/*")))}
    out = [f"slot {name}: {addr}" for name, addr in slots.items()]
    for addr in slots.values():
        bus = addr.rsplit(":", 1)[0]
        for b in sorted(glob.glob(sysfs.p(f"/sys/devices/pci*/*/pci_bus/{bus}"))):
            port = b.split("/")[-3]
            out.append(f"port {port} ({bus}): power/control {_read(f'{PCI}/{port}/power/control')}, "
                       f"runtime_status {_read(f'{PCI}/{port}/power/runtime_status')}, "
                       f"power_state {_read(f'{PCI}/{port}/power_state')}")
            for d, dirs, _files in os.walk(os.path.dirname(os.path.dirname(b))):
                dirs[:] = sorted(n for n in dirs if bdf.fullmatch(n))
                out += [f"  {n} -> {_read(f'{PCI}/{n}/firmware_node/path') or '-'}" for n in dirs]
    out.append(f"partly finished switch-on in this boot: {'yes' if os.path.exists(sysfs.p(PARTIAL)) else 'no'}")
    awake = sysfs.read("/run/ghelper-linux/xgm-awake") or ""
    out.append(f"ports kept awake while the dock is on: {', '.join(awake.splitlines()) or 'none'}")
    return out


def build() -> str:
    """The whole report as Markdown, ready to paste into a GitHub issue."""
    model = f"{_read('/sys/class/dmi/id/product_name')} (BIOS {_read('/sys/class/dmi/id/bios_version')})"
    from .updates import tool_version
    asusd = [tool_version("asusctl") or "-"]
    sections = [
        ("System", [f"G-Helper Linux {__version__}", f"kernel {platform.release()}", f"model {model}",
                    f"asusctl {asusd[-1] if asusd else '-'}",
                    f"session {os.environ.get('XDG_CURRENT_DESKTOP', '-')} / {os.environ.get('XDG_SESSION_TYPE', '-')}"]),
        ("Firmware switches", _attrs()),
        ("XG Mobile dock", _dock()),
        ("PCI GPUs", _pci()),
        ("XG Mobile port", _port()),
        ("Services", _services()),
        ("Your apps using the dGPU", _holders()),
        ("Live switch", _helper()),
        # every helper run of this boot: the steps file only keeps the last one
        ("Live switch runs (this boot)", _journal("-u", "ghelper-linux-xgm@*", lines=120)),
        ("asusd (this boot)", _journal("-u", "asusd", "--grep", ASUSD_GREP, lines=30)),
        ("Kernel (this boot)", _journal("-k", "--grep", KERNEL_GREP, lines=150)),
    ]
    out = ["### XG Mobile report", ""]
    for title, rows in sections:
        out += [f"**{title}**", "```", *rows, "```", ""]
    return "\n".join(out).rstrip() + "\n"
