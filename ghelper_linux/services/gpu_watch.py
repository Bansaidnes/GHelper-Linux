"""dGPU watchers (ideas from the other Linux tools):
- In Eco, a GPU daemon that opened the dGPU before cardwire switched (LACT's lactd starts before it at boot, and
  reopens GPUs after a resume in Standard) holds it and wakes it up again and again: it is restarted once per stay
  in Eco, after which cardwire keeps it off the dGPU. Checked once a minute (cardwire lists the dGPU's open files
  from /proc, without waking it). When Eco ends outside this app, KWin gets the dGPU back (gpu_switch).
- On battery, an app keeping the NVIDIA GPU awake: one notification per app per session (Eco or closing it
  saves power). Checked once a minute, without waking the GPU (runtime_status is read, nothing is opened).
- The dGPU "fell off the bus" (Xid 79 / "GPU has fallen off the bus"): one notification saying a restart
  brings it back. Follows the kernel log with journalctl (the user's journal access, no root)."""
from __future__ import annotations

import logging
import re
import subprocess
import threading
import time

from . import Service, register

log = logging.getLogger("ghelper")
CHECK_S = 60
FALLEN = re.compile(r"fallen off the bus|GPU has fallen|Xid \(PCI:[^)]*\): 79\b")


def dgpu_awake() -> bool:
    """The dGPU is powered (runtime PM 'active'); reading this doesn't wake it."""
    from .. import sysfs
    from ..backend import pci
    g = pci.dgpu()
    if g is None:
        return False
    try:
        with open(sysfs.p(f"/sys/bus/pci/devices/{g.bdf}/power/runtime_status")) as f:
            return f.read().strip() == "active"
    except OSError:
        return False


def awake_apps(gfx_mode: str) -> list[str]:
    """Names of this user's apps holding a powered dGPU, '' list when there's nothing to say."""
    from ..backend import gfx
    if gfx_mode == "eco" or not dgpu_awake():
        return []
    return sorted({name for _pid, name in gfx.gpu_processes()})


class AwakeNotice(Service):
    def __init__(self, ctl):
        super().__init__(ctl)
        self.told: set[str] = set()
        self.last = 0.0
        self.was_battery = False

    def start(self):
        from ..events import events
        events().tick.connect(self.on_tick)

    def stop(self):
        from ..events import events
        try:
            events().tick.disconnect(self.on_tick)
        except (RuntimeError, TypeError):
            pass

    def on_tick(self, snap):
        now = time.monotonic()
        battery = bool(getattr(snap, "on_battery", False))
        if battery and not self.was_battery:
            self.last = now             # first look a minute after unplugging: Optimized's Eco may be stopping apps
        self.was_battery = battery
        if not battery or now - self.last < CHECK_S:
            return
        self.last = now
        from ..backend import gfx
        try:
            mode = gfx.mode()           # here, on the GUI thread, like every other cardwire call
        except Exception:  # noqa: BLE001
            return
        threading.Thread(target=self.check, args=(mode,), daemon=True).start()

    def check(self, mode: str):
        try:
            new = [a for a in awake_apps(mode) if a not in self.told]
        except Exception as e:  # noqa: BLE001
            log.debug("dGPU awake check: %s", e)
            return
        if not new:
            return
        self.told.update(new)
        from ..desktop.base import alert
        who = ", ".join(new)
        log.info("on battery, the dGPU is kept awake by %s", who)
        alert("NVIDIA GPU awake on battery",
              f"{who} {'keeps' if len(new) == 1 else 'keep'} the NVIDIA GPU awake. "
              "Eco mode, or closing it, saves battery.", "battery-caution")


class EcoMonitorRelease(Service):
    def __init__(self, ctl):
        super().__init__(ctl)
        self.last = time.monotonic()        # first look a minute after start: cardwire may still be switching
        self.done: set[str] = set()         # units restarted during this stay in Eco
        self.eco = False
        self.busy = False

    def start(self):
        from ..events import events
        events().tick.connect(self.on_tick)

    def stop(self):
        from ..events import events
        try:
            events().tick.disconnect(self.on_tick)
        except (RuntimeError, TypeError):
            pass

    def on_tick(self, _snap):
        now = time.monotonic()
        if self.busy or now - self.last < CHECK_S:
            return
        self.last = now
        from ..backend import gfx
        try:
            if gfx.backend() != "cardwire" or gfx.mode() != "eco":   # on the GUI thread, like every cardwire call
                self.done.clear()           # out of Eco: the daemon may reopen the dGPU, so the next Eco re-arms
                if self.eco:                # maybe by someone else (cardwire's tray, its own auto-switch)
                    self.eco, self.busy = False, True
                    threading.Thread(target=self.left_eco, daemon=True).start()
                return
        except Exception:  # noqa: BLE001
            return
        self.eco = True
        if not self.ctl.cfg.get("eco_restart_gpu_monitors", True):
            return
        self.busy = True
        threading.Thread(target=self.check, daemon=True).start()

    def left_eco(self):
        from ..backend import gpu_switch
        try:
            done = gpu_switch.give_desktop_the_dgpu()
            if done:
                log.info("%s", done)
        except Exception as e:  # noqa: BLE001
            log.debug("the desktop and the NVIDIA GPU: %s", e)
        try:
            if gpu_switch.outputs_waiting(self.ctl):
                log.info("%s", gpu_switch.outputs_on(self.ctl) or "monitors turned off for Eco: not back on yet")
        except Exception as e:  # noqa: BLE001
            log.debug("monitors after Eco: %s", e)
        finally:
            self.busy = False

    def check(self):
        from ..backend import gpu_switch
        try:
            if not gpu_switch.active_monitor_units():       # nothing to release: don't ask cardwire who uses the GPU
                return
            holders = [h for h in gpu_switch.dgpu_holders()
                       if h in gpu_switch.GPU_MONITORS and gpu_switch.GPU_MONITORS[h] not in self.done]
            if holders:
                self.done.update(gpu_switch.GPU_MONITORS[h] for h in holders)   # once per session, even if it fails
                gpu_switch.release_monitors(holders)
        except Exception as e:  # noqa: BLE001
            log.debug("Eco GPU daemon check: %s", e)
        finally:
            self.busy = False


class FallenWatch(Service):
    def __init__(self, ctl):
        super().__init__(ctl)
        self.proc = None
        self.told = False

    def start(self):
        import os
        if os.environ.get("GHELPER_OFFLINE"):
            return
        threading.Thread(target=self.follow, daemon=True).start()

    def follow(self):
        try:
            self.proc = subprocess.Popen(["journalctl", "-k", "-f", "-n", "0", "-o", "cat", "-q"],
                                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, text=True, errors="replace")
        except OSError as e:
            log.info("kernel log watch: %s", e)
            return
        for line in self.proc.stdout:
            self.on_line(line)

    def on_line(self, line: str):
        if self.told or not FALLEN.search(line):
            return
        self.told = True
        log.warning("dGPU fell off the bus: %s", line.strip())
        from ..desktop.base import alert
        alert("NVIDIA GPU stopped responding",
              "The NVIDIA GPU fell off the bus and can't be used until the laptop restarts. "
              "Save your work and restart.")

    def stop(self):
        if self.proc is not None:
            self.proc.terminate()


register(AwakeNotice)
register(EcoMonitorRelease)
register(FallenWatch)
