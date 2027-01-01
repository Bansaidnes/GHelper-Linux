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
RESTORE_DELAY_S = 2.0               # let the dGPU/cardwire settle after boot before restoring saved GPU mode
ULTIMATE_TEXT = "Ultimate drives the laptop screen from the NVIDIA GPU and needs a restart. Continue?"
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
        name = os.path.basename(os.path.dirname(st)).split("-", 1)[1]
        if name.startswith(("eDP", "LVDS", "DSI")):
            continue                    # the laptop's own screen (Ultimate), not a monitor on a port
        if (sysfs.read(st) or "").strip() == "connected":
            out.append(name)
    return out


def dgpu_display_connected() -> bool:
    return bool(dgpu_displays())


SYSTEM_USERS = {"cardwired", "nvidia-powerd", "nvidia-persistenced", "systemd", "systemd-logind"}
# system daemons that open every GPU at boot (often before cardwire switches to Eco) and then hold the dGPU, which
# keeps waking it: process name -> systemd unit. Restarted in Eco, they can't reopen the dGPU (cardwire blocks it)
# and go on with the iGPU; restarted again on leaving Eco, they pick the dGPU up again (they don't by themselves).
# The root helper restarts only these units.
GPU_MONITORS = {"lact": "lactd.service"}


def _power() -> str | None:
    """D0 / D3Hot / D3Cold, or None when unknown. cardwire hides the dGPU's sysfs entries in Eco, so it is asked
    first; sysfs is the fallback (other backends, older cardwire)."""
    if gfx.backend() == "cardwire":
        st = gfx.cardwire_dgpu_power()
        if st:
            return st
    g = pci.dgpu()
    if g is None:
        return None
    rs = sysfs.read(f"/sys/bus/pci/devices/{g.bdf}/power/runtime_status") or ""
    return "D0" if rs == "active" else ("D3" if rs == "suspended" else None)


def awake_reasons(displays: list[str] | None = None) -> list[str]:
    """Why the dGPU didn't power down after an Eco switch. `displays` from before the switch: in Eco cardwire
    hides the dGPU's connectors too."""
    out = []
    try:
        if gfx.mode() != "eco":
            out.append("cardwire switched back to Hybrid" + (" because a monitor is on the NVIDIA GPU's port"
                                                              if displays else ""))
    except gfx.GfxError:
        pass
    shown = displays if displays is not None else dgpu_displays()
    if shown:
        out.append(f"a monitor is connected to its port ({', '.join(shown)})")
    g = pci.dgpu()
    if g is not None:
        if (sysfs.read(f"/sys/bus/pci/devices/{g.bdf}/power/control") or "") == "on":
            out.append("runtime power management is off for it (power/control is 'on')")
        rtd3 = sysfs.read(f"/proc/driver/nvidia/gpus/{g.bdf}/power") or ""
        if re.search(r"Runtime D3 status:\s*Disabled", rtd3):
            out.append("the NVIDIA driver's runtime power-down (RTD3) is disabled")
    users = [f"{u} (the {GPU_MONITORS[u]} system service: sudo systemctl restart {GPU_MONITORS[u]})"
             if u in GPU_MONITORS else u for u in dgpu_holders()]
    if users:
        out.append("in use by " + ", ".join(users))
    return out


def dgpu_holders() -> list[str]:
    """Programs holding the dGPU's own device nodes, without the desktop session and cardwire itself."""
    try:
        names = gfx.cardwire_dgpu_users() if gfx.backend() == "cardwire" else \
            sorted({n for _, n in gfx.gpu_processes()})
    except Exception:  # noqa: BLE001
        return []
    return [u for u in names if u not in SYSTEM_USERS and u not in gfx.SESSION_COMMS]


def active_monitor_units() -> list[str]:
    """GPU_MONITORS units that are running (systemctl is-active needs no root)."""
    import subprocess
    units = sorted(set(GPU_MONITORS.values()))
    try:
        r = subprocess.run(["systemctl", "is-active", *units], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return []
    return [u for u, st in zip(units, r.stdout.split()) if st == "active"]


def restart_monitor_units(units: list[str], why: str) -> list[str]:
    done = []
    for unit in units:
        try:
            sysfs.run_helper("restart-gpu-monitor", unit)
        except sysfs.SysfsError as e:
            log.warning("%s: couldn't restart %s: %s", why, unit, e)
            continue
        log.info("%s: restarted %s", why, unit)
        done.append(unit)
    return done


def release_monitors(holders: list[str] | None = None) -> list[str]:
    """Restart the GPU_MONITORS daemons among the dGPU's holders (root helper). Returns the units restarted."""
    units = list(dict.fromkeys(GPU_MONITORS[n] for n in (dgpu_holders() if holders is None else holders)
                               if n in GPU_MONITORS))
    return restart_monitor_units(units, "Eco, holding the NVIDIA GPU")


def wait_asleep(timeout: float = None) -> bool | None:
    """True once the dGPU has powered down within `timeout` seconds, False if it stayed on, None if its power
    state can't be read (then nothing is claimed either way)."""
    deadline = time.monotonic() + (SLEEP_WAIT_S if timeout is None else timeout)
    while True:
        st = _power()
        if st is None:
            return None
        if st.startswith("D3"):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(1.0)


def _prepare_display_eco(ctl, names: list[str], res: Result):
    """Eco with a monitor on the dGPU's port: the monitor goes off in the desktop, and cardwire's own "switch back
    to Hybrid for an external monitor" setting is paused while in Eco (both undone when leaving Eco)."""
    _outputs_off(ctl, names, res)
    try:
        if gfx.cardwire_display_switch() and gfx.set_cardwire_display_switch(False):
            ctl.cfg["eco_cw_display_switch"] = True
            ctl.save()
    except Exception as e:  # noqa: BLE001
        log.info("cardwire display switch: %s", e)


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
    if ctl.cfg.pop("eco_cw_display_switch", None):
        try:
            gfx.set_cardwire_display_switch(True)
        except Exception as e:  # noqa: BLE001
            log.info("cardwire display switch: %s", e)
        ctl.save()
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
    left = [n for n in names if n not in back]
    if left:                            # tried again at the next switch or start
        ctl.cfg["eco_outputs_off"] = left
    else:
        ctl.cfg.pop("eco_outputs_off", None)
    ctl.save()
    return f"monitor {', '.join(back)} turned back on" if back else ""


KWIN_OPEN_WAIT_S = 5.0


def give_desktop_the_dgpu() -> str:
    """KDE on Wayland: make KWin open the dGPU if it doesn't have it. Monitors on the dGPU's own ports (HDMI on the
    G14 GA403) stay dark otherwise (issue #5). KWin opens the GPUs it finds when it starts and those the kernel
    announces later; when the laptop starts in Eco, cardwire hides the dGPU from it, and nothing announces the dGPU
    when Eco ends. The root helper repeats that announcement ("add" event); KWin ignores it for a GPU it already has.
    Only for KWin: Mutter crashed on GPUs that appear late (cardwire issue #179). Returns what was done, '' for
    nothing. Blocking."""
    from .. import desktop
    if os.environ.get("KWIN_DRM_DEVICES") or desktop.detect() != "kde" or not os.environ.get("WAYLAND_DISPLAY"):
        return ""                   # KWIN_DRM_DEVICES: kept off the dGPU on purpose (install.sh --xgm-kde)
    if not gfx.cardwire_hybrid():
        return ""
    found = gfx.cardwire_dgpu_card()
    if not found or "kwin_wayland" in found[1]:
        return ""
    card = found[0]
    sysfs.run_helper("announce-gpu", card)
    deadline = time.monotonic() + KWIN_OPEN_WAIT_S
    while time.monotonic() < deadline:
        time.sleep(0.5)
        now = gfx.cardwire_dgpu_card()
        if now and "kwin_wayland" in now[1]:
            return f"KWin opened the NVIDIA GPU ({card}), its display ports work now"
    return f"KWin still doesn't use the NVIDIA GPU ({card}): monitors on its ports need a new login"


def _give_desktop_the_dgpu():
    try:
        done = give_desktop_the_dgpu()
        if done:
            log.info("%s", done)
    except Exception as e:  # noqa: BLE001 - an older root helper, no cardwire: the switch itself went through
        log.warning("the desktop and the NVIDIA GPU: %s", e)


def auto_skip_reason() -> str:
    """Optimized leaves the GPU alone (upstream AutoGPUMode guards)."""
    from . import xgm
    try:
        if xgm.connected():
            return "an XG Mobile is connected"
    except Exception:  # noqa: BLE001
        pass
    try:
        if gfx.mode() == "ultimate":
            return "Ultimate drives the laptop screen from the dGPU"
    except gfx.GfxError as e:
        return str(e)
    if dgpu_display_connected():
        return "a display is connected to the dGPU"
    try:
        if gfx.pending_action() != "nothing":
            return "a GPU switch is waiting for a reboot"
    except gfx.GfxError as e:
        return str(e)
    return ""


def _stop(res: Result, include_vms: bool, procs=None):
    res.stopped += gfx.stop_gpu_apps(include_vms=include_vms, procs=procs)


def _still_running(procs: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """The apps seen on the dGPU before Eco that still run (same pid and name)."""
    return [(pid, name) for pid, name in procs if sysfs.proc_comm(pid) == name]


def outputs_waiting(ctl) -> bool:
    return bool(ctl.cfg.get("eco_outputs_off") or ctl.cfg.get("eco_cw_display_switch"))


def run(ctl, name: str, on_battery: bool, confirmed: bool = False, auto: bool = False,
        check_sleep: bool = False) -> Result:
    """Switch to `name` (eco / standard / ultimate / optimized). confirmed: the user agreed to stop what plan()
    listed (VMs included). auto: an Optimized trigger (charger, start, resume): never asks, so it skips instead of
    stopping VMs or apps the user wants to be asked about, and the config's GPU mode isn't touched. check_sleep:
    after Eco, wait up to SLEEP_WAIT_S for the dGPU to power down and say why it didn't (worker threads only)."""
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
    if p.target == "eco" and p.displays and confirmed and gfx.backend() == "cardwire":
        _prepare_display_eco(ctl, p.displays, res)      # before the switch: cardwire may switch back otherwise
    dgpu = pci.dgpu()
    # cardwire: switch first, then stop what still holds the dGPU (cardwire blocks new opens, so an app that
    # restarts its GPU process, like Chrome, lands on the iGPU instead of grabbing the dGPU again)
    try:
        res.action = gfx.set_mode(p.target) if auto else ctl.set_gpu_mode(name, on_battery)
    except Exception as e:  # noqa: BLE001
        res.error = str(e)
        try:
            if outputs_waiting(ctl) and gfx.mode() != "eco":
                outputs_on(ctl)         # no Eco after all: the monitor turned off for it comes back
        except gfx.GfxError:
            pass
        return res
    if p.target == "eco" and (p.apps or p.vms):
        try:
            if gfx.mode() == "eco":
                # An AMD dGPU's nodes can't be told any more once cardwire hides it: then the apps seen before
                hidden = dgpu is not None and dgpu.is_amd and pci.dgpu() is None
                procs = _still_running(p.apps + p.vms) if hidden else gfx.gpu_processes()
                if procs:
                    _stop(res, include_vms=confirmed, procs=procs)
        except gfx.GfxError:
            pass
    if (p.target == "eco" and res.action == "nothing" and gfx.backend() == "cardwire"
            and ctl.cfg.get("eco_restart_gpu_monitors", True)):
        release_monitors()          # a daemon holding the dGPU keeps waking it, even if it is asleep right now
    if p.target == "eco" and res.action == "nothing" and gfx.backend() == "cardwire" and check_sleep:
        if wait_asleep() is False:  # cardwire blocks new opens; the dGPU still has to power itself down
            why = awake_reasons(p.displays)
            if why:                 # nothing to name: no dialog (it may just be slow to settle)
                res.warning = res.warning or "Eco is on, but the NVIDIA GPU is still powered: " + "; ".join(why)
            else:
                log.info("Eco: the dGPU is still in D0 after %.0f s, no reason found", SLEEP_WAIT_S)
    if p.target == "standard" and before == "eco" and res.action == "nothing" and gfx.backend() == "cardwire":
        _give_desktop_the_dgpu()    # before outputs_on: KWin can only turn a monitor on once it has the GPU
    if p.target != "eco" and outputs_waiting(ctl):      # also when Eco ended outside the app
        outputs_on(ctl)
    if (p.target != "eco" and before == "eco" and res.action == "nothing" and gfx.backend() == "cardwire"
            and ctl.cfg.get("eco_restart_gpu_monitors", True)):
        restart_monitor_units(active_monitor_units(), "Leaving Eco")   # so they control the NVIDIA GPU again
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
    """At start: the boot fixes, then Optimized or the last saved GPU mode (one worker job, so they can't race)."""
    # the dGPU back on the bus first (leftover firmware Eco, GU605 half-state), then cardwire's GPU detection
    for step in (gfx.ensure_cardwire, lambda: boot_probe(ctl, on_battery), give_desktop_the_dgpu,
                 lambda: outputs_on(ctl) if outputs_waiting(ctl) and gfx.mode() != "eco" else "",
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
    saved = ctl.cfg.get("gpu_mode")
    if saved in ("eco", "standard"):
        try:
            cur = gfx.mode()
        except gfx.GfxError:
            return Result(skipped="")
        if cur in ("eco", "standard") and cur != saved:
            time.sleep(RESTORE_DELAY_S)
            return run(ctl, saved, on_battery, auto=True)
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
