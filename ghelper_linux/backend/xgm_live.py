"""XG Mobile on/off without a reboot, through the root helper (`ghelper-linux-helper xgm`).

Writing egpu_enable on a running system, the way G-Helper does on Windows, is not safe on Linux while the NVIDIA
driver is bound: on a ROG Flow X16 GV601RE it reset the machine (kernel 7.2, "data fabric sync flood") or left the
driver wedged until a reboot (kernel 7.3, "remove device with non-zero usage count"). The helper does the sequence
ported from Asus GPU Tray and tested on that laptop: stop the services holding the card, refuse while anything
else holds it, unbind, secondary bus reset, remove, link down/up around egpu_enable, rescan. It runs as the
ghelper-linux-xgm@<mode>.service unit, so it finishes even if the app goes away.

KWin must not hold the NVIDIA card either: `ghelper-linux --xgm-kde` keeps it on the integrated GPU in KDE Plasma
(packaging/kde, opt-in). Otherwise the helper reports the compositor as the holder and changes nothing.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time

from .. import sysfs

UNITS = ("/etc/systemd/system/ghelper-linux-xgm@.service", "/usr/lib/systemd/system/ghelper-linux-xgm@.service")
PROGRESS = "/run/ghelper-linux/xgm-progress"
RESULT = "/run/ghelper-linux/xgm-result"     # "<exit code> <message>", written by the unit
TIMEOUT_S = 600                     # the password prompt + the unit's own TimeoutStartSec (300)
WAIT_S = 330                        # after our timeout: how long the still running unit is waited for
COMPOSITORS = ("kwin_wayland", "Xwayland", "gnome-shell", "Xorg", "kwin_x11")
# While a switch runs the app opens no NVIDIA device (sensors, overlay): the helper refuses while anything holds it.
busy = False
last_code = 0                       # the helper's exit code of the last switch (8: the firmware finishes it at reboot)
IN_USE = 4                          # apps still have the dock's GPU open: close them and switch again
NOT_LIVE = 8
UNKNOWN = 9                         # ours: no answer, and the outcome couldn't be read either
NEEDS_RESTART = 10                  # the firmware refuses to switch the dock off until a restart
PARTIAL = "/run/ghelper-linux/xgm-partial"  # the helper's mark: the firmware finished a switch-on only partly


def partial() -> bool:
    """The XG Mobile was switched on in this boot without the firmware finishing it: switching it off needs a
    restart first (the dock stays on through it)."""
    return os.path.exists(PARTIAL)


PEGP_PREP_MODELS = ("GV301RA",)     # the helper's list: firmware read for its PEGP preparation
DGPU_ATTRS = ("/sys/class/firmware-attributes/asus-armoury/attributes/dgpu_disable/current_value",
              "/sys/devices/platform/asus-nb-wmi/dgpu_disable")


def _unanswerable_gpus() -> list[str]:
    """Display GPUs (/sys/bus/pci/devices/<bdf>) that eject_unanswerable() is about."""
    acpi = {sysfs.read(d) or "" for d in sysfs.glob("/sys/bus/acpi/devices/*/path")}
    out = []
    for dev in sorted(os.listdir(sysfs.p("/sys/bus/pci/devices")) if os.path.isdir(sysfs.p("/sys/bus/pci/devices"))
                      else []):
        base = f"/sys/bus/pci/devices/{dev}"
        if not (sysfs.read(base + "/class") or "").startswith("0x03") or os.path.exists(sysfs.p(base + "/firmware_node")):
            continue
        path = os.path.dirname(os.path.realpath(sysfs.p(base)))
        while os.path.basename(path).count(":") == 2:      # 0000:01:00.0 style parents, up to the root bus
            node = os.path.join(path, "firmware_node", "path")
            try:
                with open(node) as f:
                    node = f.read().strip()
                if node.endswith(".PEGP") and node[:-len("PEGP")] + "SWUS" in acpi:   # PEGP alone is answered
                    out.append(base)
                    break
            except OSError:
                pass
            path = os.path.dirname(path)
    return out


def pegp_prep_possible() -> bool:
    """The root helper can point the firmware's eject request at PEGP before switching off (its
    pegp_prep_possible(): a GV301RA, an AMD dock GPU, no NVIDIA GPU, a dgpu_disable attribute)."""
    model = " ".join(sysfs.read(f"/sys/class/dmi/id/{n}") or "" for n in ("board_name", "product_name"))
    if not any(m in model for m in PEGP_PREP_MODELS) or not any(os.path.exists(sysfs.p(a)) for a in DGPU_ATTRS):
        return False
    devs = sysfs.p("/sys/bus/pci/devices")
    if any((sysfs.read(f"/sys/bus/pci/devices/{d}/vendor") or "").lower() == "0x10de"
           for d in (os.listdir(devs) if os.path.isdir(devs) else [])):
        return False
    gpus = _unanswerable_gpus()
    return bool(gpus) and all((sysfs.read(g + "/vendor") or "").lower() == "0x1002" for g in gpus)


def eject_unanswerable() -> bool:
    """After a live switch-on of the 6850M dock (GV301RA, issue #1) the firmware can't switch it off: a display GPU
    has no firmware node while a bridge above it is bound to PEGP, so the firmware's eject request reaches no one
    (seen on kernel 7.3.8; commit b91ad39f is the suspected cause). Only where the firmware has a SWUS node next
    to PEGP. The root helper checks the same before trying."""
    return bool(_unanswerable_gpus())


def off_needs_restart() -> str | None:
    """Why switching the XG Mobile off can only work after a restart, else None."""
    if partial():
        return "partial"
    if eject_unanswerable() and not pegp_prep_possible():
        return "eject"
    return None


def available() -> bool:
    """The helper, its unit and pkexec are installed."""
    return (os.path.exists(sysfs.HELPER) and any(os.path.exists(u) for u in UNITS)
            and shutil.which("pkexec") is not None)


def progress() -> str:
    """The helper's last step, e.g. '12:00:01 egpu_enable -> 1'."""
    try:
        with open(PROGRESS, encoding="utf-8", errors="replace") as f:
            lines = f.read().strip().splitlines()
    except OSError:
        return ""
    return lines[-1] if lines else ""


def switch(on: bool, value: int = 1) -> tuple[bool, str]:
    """Blocking (~45 s): switch the XG Mobile, return (ok, message). Call it off the GUI thread.
    value 2 is asus-armoury's activation value for the 6850M dock (0x101)."""
    global busy, last_code
    last_code = 1
    mode = ("on2" if value == 2 else "on") if on else "off"
    busy = True
    started = time.time()
    try:
        time.sleep(0.5)             # a sensor read that already opened NVML finishes and closes it
        p = subprocess.run(["pkexec", sysfs.HELPER, "xgm", mode], stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=TIMEOUT_S)
    except (subprocess.TimeoutExpired, PermissionError):
        # we gave up waiting (PermissionError: the timeout's kill() of the now root-owned child was refused), but
        # the unit may still be switching: never start a second switch on top of it
        return _after_timeout(mode, started)
    except OSError as e:
        return False, f"XG Mobile switch: {e}"
    finally:
        busy = False
    last_code = p.returncode
    msg = (p.stdout.strip() or p.stderr.strip()).splitlines()
    text = msg[-1] if msg else f"XG Mobile switch failed (exit {p.returncode})"
    if p.returncode == 4 and any(c in text for c in COMPOSITORS):
        text += ("\n\nThe desktop itself has the GPU open. On KDE Plasma, `ghelper-linux --xgm-kde` keeps it on "
                 "the integrated GPU (log in again after it).")
    return p.returncode == 0, text


def _unit_active(mode: str) -> bool:
    try:
        return subprocess.run(["systemctl", "is-active", "--quiet", f"ghelper-linux-xgm@{mode}.service"],
                              stdin=subprocess.DEVNULL, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


MTIME_SLACK_S = 1.0


def _after_timeout(mode: str, started: float) -> tuple[bool, str]:
    """The unit's own result once it has finished (waited for up to WAIT_S)."""
    global busy, last_code
    busy = True
    try:
        end = time.time() + WAIT_S
        while _unit_active(mode) and time.time() < end:
            time.sleep(2)
        try:
            # file times come from the kernel's coarse clock, a few ms behind time.time(): a result written
            # right after the start could otherwise look older than the switch and be ignored
            if os.stat(RESULT).st_mtime >= started - MTIME_SLACK_S:
                with open(RESULT, encoding="utf-8", errors="replace") as f:
                    code, _, msg = f.read().strip().partition(" ")
                last_code = int(code) if code.isdigit() else 1
                return last_code == 0, msg or f"XG Mobile switch finished (exit {last_code})"
        except OSError:
            pass
    finally:
        busy = False
    last_code = UNKNOWN
    still = _unit_active(mode)
    return False, ("The XG Mobile switch is still running: wait for it, then check the GPU panel" if still else
                   "The XG Mobile switch didn't report back: check the GPU panel, or "
                   "journalctl -u 'ghelper-linux-xgm@*'")
