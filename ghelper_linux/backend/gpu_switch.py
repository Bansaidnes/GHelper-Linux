"""One GPU mode switch for the GPU panel, the tray menu and Optimized (G-Helper's GPUModeControl.SetGPUMode /
AutoGPUMode).

- plan(): what a switch would do (target mode, apps and VMs holding the dGPU), cheap, for the confirmation
  dialog on the GUI thread.
- run(): the switch itself. Blocking (pkexec, the root helper, up to minutes on the firmware path): call it from a
  worker thread, never the GUI thread.

Order: cardwire blocks new opens of the dGPU, so it switches first and the apps are stopped after (an app that
restarts its GPU process, like Chrome, then lands on the iGPU). The firmware path needs the apps gone first.
Virtual machines are never stopped without the user's confirmation. After waking the dGPU (Eco -> Standard) the
mode's settings are applied again: NVIDIA power limits and Dynamic Boost don't survive the power-off (upstream
SetGPUEco -> AutoPerformance)."""
from __future__ import annotations

import logging
import os
import re
import time
from dataclasses import dataclass, field

from .. import sysfs
from . import gfx, pci

log = logging.getLogger(__name__)
REAPPLY_DELAY_S = 1.0
SLEEP_WAIT_S = 20.0                 # after Eco, how long the dGPU gets to power down before the app says why not


@dataclass
class Plan:
    target: str
    apps: list[tuple[int, str]] = field(default_factory=list)     # stopped without asking when gpu_stop_apps is on
    vms: list[tuple[int, str]] = field(default_factory=list)      # only after a confirmation
    displays: list[str] = field(default_factory=list)             # monitors on the dGPU's own ports (HDMI-A-1)

    def names(self) -> str:
        return ", ".join(sorted({n for _, n in self.apps + self.vms}))


@dataclass
class Result:
    target: str = ""
    action: str = "nothing"         # nothing / reboot (what the user must do)
    stopped: list[str] = field(default_factory=list)
    error: str = ""
    skipped: str = ""               # why nothing was done (Optimized guards, confirmation missing)
    warning: str = ""               # switched, but something the user should know (the dGPU didn't power down)


def target_for(ctl, name: str, on_battery: bool) -> str:
    return ctl.optimized_target(on_battery) if name == "optimized" else name


def plan(ctl, name: str, on_battery: bool) -> Plan:
    p = Plan(target_for(ctl, name, on_battery))
    if p.target != "eco":
        return p
    p.displays = dgpu_displays()
    try:
        procs = gfx.gpu_processes()
    except Exception:  # noqa: BLE001 - no /proc access: the switch reports what holds the card
        return p
    p.apps = [x for x in procs if not gfx.is_vm(x[1])]
    p.vms = [x for x in procs if gfx.is_vm(x[1])]
    return p


def needs_confirm(ctl, p: Plan) -> bool:
    """Ask first: a monitor is on the dGPU's port (Eco turns it off), a VM holds the dGPU, or apps do and
    automatic stopping is off (Extra)."""
    return bool(p.displays) or bool(p.vms) or (bool(p.apps) and not ctl.cfg.get("gpu_stop_apps", True))


def confirm_text(ctl, p: Plan) -> str:
    """The question before an Eco switch, the same from the GPU panel and the tray."""
    parts = []
    if p.displays:
        parts.append(f"A monitor is connected to the NVIDIA GPU's own port ({', '.join(p.displays)}). The NVIDIA "
                     "GPU can't power off while it drives a monitor, so Eco turns that monitor off, as on Windows.")
    if p.vms or (p.apps and not ctl.cfg.get("gpu_stop_apps", True)):
        parts.append(f"These apps use the NVIDIA GPU and are stopped: {p.names()}")
        if p.vms:
            parts.append("A virtual machine is among them: save its work first.")
    elif p.apps:
        parts.append(f"These apps use the NVIDIA GPU and are stopped: {p.names()}")
    return "\n\n".join(parts + ["Switch to Eco?"])


def dgpu_displays() -> list[str]:
    """Monitors on the dGPU's own outputs (HDMI/DP wired to it), by connector name as KWin and kscreen-doctor
    call them (HDMI-A-1). Reads the connector state the driver already has (no probe, so a sleeping dGPU stays
    asleep)."""
    g = pci.dgpu()
    if not g or not g.card:
        return []
    out = []
    for st in sorted(sysfs.glob(f"/sys/class/drm/{g.card}-*/status")):
        if (sysfs.read(st) or "").strip() == "connected":
            out.append(os.path.basename(os.path.dirname(st)).split("-", 1)[1])
    return out


def dgpu_display_connected() -> bool:
    return bool(dgpu_displays())


def _awake(g) -> bool:
    return (sysfs.read(f"/sys/bus/pci/devices/{g.bdf}/power/runtime_status") or "") == "active"


def awake_reasons() -> list[str]:
    """Why a powered dGPU can't go to sleep, for the message after an Eco switch that didn't power it down."""
    g = pci.dgpu()
    if g is None:
        return []
    out = []
    shown = dgpu_displays()
    if shown:
        out.append(f"a monitor is connected to its port ({', '.join(shown)})")
    if (sysfs.read(f"/sys/bus/pci/devices/{g.bdf}/power/control") or "") == "on":
        out.append("runtime power management is off for it (power/control is 'on')")
    rtd3 = sysfs.read(f"/proc/driver/nvidia/gpus/{g.bdf}/power") or ""
    if re.search(r"Runtime D3 status:\s*Disabled", rtd3):
        out.append("the NVIDIA driver's runtime power-down (RTD3) is disabled")
    try:
        apps = sorted({n for _, n in gfx.gpu_processes()})
    except Exception:  # noqa: BLE001
        apps = []
    if apps:
        out.append("still in use by " + ", ".join(apps))
    return out


def wait_asleep(timeout: float = None) -> bool:
    """True once the dGPU has powered down (or left the bus) within `timeout` seconds."""
    deadline = time.monotonic() + (SLEEP_WAIT_S if timeout is None else timeout)
    while True:
        g = pci.dgpu()
        if g is None or not _awake(g):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(1.0)


def _outputs_off(ctl, names: list[str], res: Result):
    """Eco with a monitor on the dGPU's port: turn that monitor off in the desktop, so the dGPU can power down
    (Windows' Eco cuts it too). Remembered, and turned back on when leaving Eco."""
    from .. import desktop
    off = []
    for n in names:
        try:
            desktop.get().set_output_enabled(n, False)
            off.append(n)
        except Exception as e:  # noqa: BLE001
            res.warning = f"Couldn't turn off the monitor on {n} ({e}). Unplug it, so the NVIDIA GPU can power off."
    if off:
        ctl.cfg["eco_outputs_off"] = sorted(set(ctl.cfg.get("eco_outputs_off") or []) | set(off))
        ctl.save()


def outputs_on(ctl) -> str:
    """Turn the monitors Eco turned off back on (after leaving Eco, or at start when no longer in Eco)."""
    names = ctl.cfg.get("eco_outputs_off") or []
    if not names:
        return ""
    from .. import desktop
    back = []
    for n in names:
        try:
            desktop.get().set_output_enabled(n, True)
            back.append(n)
        except Exception as e:  # noqa: BLE001
            log.info("turning %s back on: %s", n, e)
    ctl.cfg.pop("eco_outputs_off", None)
    ctl.save()
    return f"monitor {', '.join(back)} turned back on" if back else ""


def auto_skip_reason() -> str:
    """Optimized leaves the GPU alone (upstream AutoGPUMode guards)."""
    from . import xgm
    try:
        if xgm.connected():
            return "an XG Mobile is connected"
    except Exception:  # noqa: BLE001
        pass
    if dgpu_display_connected():
        return "a display is connected to the dGPU"
    try:
        if gfx.pending_action() != "nothing":
            return "a GPU switch is waiting for a reboot"
    except gfx.GfxError as e:
        return str(e)
    return ""


def _stop(res: Result, include_vms: bool):
    res.stopped += gfx.stop_gpu_apps(include_vms=include_vms)


def run(ctl, name: str, on_battery: bool, confirmed: bool = False, auto: bool = False) -> Result:
    """Switch to `name` (eco / standard / ultimate / optimized). confirmed: the user agreed to stop what plan()
    listed (VMs included). auto: an Optimized trigger (charger, start, resume): never asks, so it skips instead of
    stopping VMs or apps the user wants to be asked about, and the config's GPU mode isn't touched."""
    p = plan(ctl, name, on_battery)
    res = Result(target=p.target)
    try:
        before = gfx.mode()
    except gfx.GfxError as e:
        res.error = str(e)
        return res
    if auto:
        if before == p.target:
            return res
        why = auto_skip_reason()
        if why:
            res.skipped = why
            return res
        if needs_confirm(ctl, p):
            res.skipped = f"apps use the dGPU: {p.names()}"
            return res
    elif needs_confirm(ctl, p) and not confirmed:
        res.skipped = (f"{p.names()} use the dGPU (switch from the GPU panel to stop them)" if p.apps or p.vms else
                       "a monitor is connected to the NVIDIA GPU (switch from the GPU panel to turn it off)")
        return res
    if name == "optimized" and not auto:
        try:
            if gfx.cardwire_battery_auto():
                gfx.disable_cardwire_battery_auto()     # two auto-switchers would fight on every charger change
        except Exception as e:  # noqa: BLE001
            log.info("cardwire battery auto-switch: %s", e)
    # cardwire: switch first, then stop what still holds the dGPU (cardwire blocks new opens, so an app that
    # restarts its GPU process, like Chrome, lands on the iGPU instead of grabbing the dGPU again)
    try:
        res.action = gfx.set_mode(p.target) if auto else ctl.set_gpu_mode(name, on_battery)
    except Exception as e:  # noqa: BLE001
        res.error = str(e)
        return res
    if p.target == "eco" and (p.apps or p.vms):
        try:
            if gfx.mode() == "eco" and gfx.gpu_processes():
                _stop(res, include_vms=confirmed)
        except gfx.GfxError:
            pass
    if p.target == "eco" and res.action == "nothing" and gfx.backend() == "cardwire":
        if p.displays and confirmed:
            _outputs_off(ctl, p.displays, res)
        if not wait_asleep():       # cardwire blocks new opens; the dGPU still has to power itself down
            why = awake_reasons()
            res.warning = res.warning or ("Eco is on, but the NVIDIA GPU is still powered" +
                                          (": " + "; ".join(why) if why else
                                           ". Extra > Copy diagnostics shows the details."))
    elif p.target != "eco" and before == "eco" and ctl.cfg.get("eco_outputs_off"):
        outputs_on(ctl)
    if before == "eco" and p.target == "standard" and res.action == "nothing" and ctl.model.is_mode_reapply:
        time.sleep(REAPPLY_DELAY_S)
        try:
            ctl.apply_mode_settings(ctl.mode())
        except Exception as e:  # noqa: BLE001
            log.warning("re-apply after the dGPU woke: %s", e)
    return res


def boot_probe(ctl, on_battery: bool) -> str:
    """Upstream's GPU fixes at start (worker thread; the root helper needs no password for these). Returns what
    was done, '' when nothing was needed.
    - Standard half-state (GU605/H7606): dgpu_disable=0 but the dGPU isn't on the bus -> power it on again.
    - dgpu_disable=1 without the XG Mobile: a firmware Eco left over (supergfxd, older versions of this app), undone
      so cardwire can see the dGPU. (Upstream's Eco boot fix belongs to firmware Eco, which isn't used any more.)
    - Force-set GPU mode ("503" models): the last mode chosen in the app, set again."""
    m = ctl.model
    eco = gfx._attr("dgpu_disable")
    ok, _why = sysfs.helper_available()
    if eco and ok and not sysfs.ROOT:
        flag = sysfs.read_int(eco)
        xg = gfx._attr("egpu_enable")
        xg_on = bool(xg) and sysfs.read_int(xg) not in (None, 0)
        present = pci.dgpu() is not None
        cw_eco = gfx._cardwire() == gfx.CW_INTEGRATED      # cardwire's own Eco may take the dGPU off the bus
        if m.is_standard_force_fix and flag == 0 and not present and not xg_on and not cw_eco:
            gfx._dgpu_helper("on")
            return "dGPU was missing in Standard: powered on again"
        if flag == 1 and not xg_on:     # a firmware Eco left over (supergfxd, older versions): cardwire does Eco
            if gfx.cardwire_installed():
                gfx._use_cardwire()
            else:                       # no way back to Standard in the app without cardwire: power it on now
                gfx._dgpu_helper("on")
            return "the firmware's Eco left over was undone (cardwire handles Eco)"
    if m.is_force_set_gpu_mode and not ctl.cfg.get("gpu_auto"):
        saved = ctl.cfg.get("gpu_mode")
        try:
            if saved in ("eco", "standard") and gfx.mode() != saved:
                return describe(run(ctl, saved, on_battery, auto=True))
        except gfx.GfxError as e:
            return str(e)
    return ""


def startup(ctl, on_battery: bool) -> Result:
    """At start: the boot fixes, then Optimized (one worker job, so they can't race)."""
    # the dGPU back on the bus first (leftover firmware Eco, GU605 half-state), then cardwire's GPU detection
    for step in (gfx.ensure_cardwire, lambda: boot_probe(ctl, on_battery),
                 lambda: outputs_on(ctl) if ctl.cfg.get("eco_outputs_off") and gfx.mode() != "eco" else "",
                 lambda: "" if gfx.redetect_eco() or gfx.backend() != "cardwire" else
                 "cardwire still doesn't offer Eco after a restart"):
        try:
            done = step()
            if done:
                log.info("gpu at start: %s", done)
        except Exception as e:  # noqa: BLE001
            log.warning("gpu at start: %s", e)
    if ctl.cfg.get("gpu_auto"):
        return run(ctl, "optimized", on_battery, auto=True)
    return Result(skipped="")


def describe(res: Result) -> str:
    """One line for the tip / tray message."""
    if res.error:
        return res.error
    if res.skipped:
        return f"GPU mode unchanged: {res.skipped}"
    out = f"GPU {res.target.capitalize()}"
    if res.stopped:
        out += f" (stopped {', '.join(sorted(set(res.stopped)))})"
    if res.action in ("logout", "reboot"):
        out += f": {res.action} to finish"
    if res.warning:
        out += f". {res.warning}"
    return out
