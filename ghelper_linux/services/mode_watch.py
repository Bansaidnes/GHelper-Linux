"""Follow performance mode changes made outside the app. On recent kernels asus-wmi handles Fn+F5 itself: it
cycles platform_profile (platform_profile_cycle) and sends no key, so the app never sees the press. asusctl,
asusd's AC/battery profiles and the desktop's power profile menu change it the same way.

When the firmware mode stops matching the app's mode, the app takes it over like a mode switch of its own
(ModeControl.SetPerformanceMode): the mode's fan curves, power limits and clocks are applied again (a
platform_profile write drops a custom fan curve), and the "<Mode> mode" popup shows, as for Fn+F5 on Windows.
Checked every half second by reading one sysfs file, with or without the window (the sensor tick slows to 10 s
while the window is hidden, which made the popup late or missing); the mode itself is only looked up when it changed."""
from __future__ import annotations

import logging
import threading

from . import Service, register

log = logging.getLogger("ghelper")
CHECK_MS = 500
PROFILE_FILES = ("/sys/firmware/acpi/platform_profile", "/sys/devices/platform/asus-nb-wmi/throttle_thermal_policy")


def read_profile() -> str | None:
    from .. import sysfs
    for p in PROFILE_FILES:
        v = sysfs.read(p)
        if v is not None:
            return v.strip()
    return None


class ModeWatch(Service):
    def __init__(self, ctl):
        super().__init__(ctl)
        self.last = read_profile()
        self.busy = False

    def start(self):
        if self.last is None:
            return                      # no firmware mode to watch (fixture or unsupported model)
        from PySide6.QtCore import QTimer
        self.timer = QTimer()
        self.timer.timeout.connect(self.on_tick)
        self.timer.start(CHECK_MS)

    def stop(self):
        timer = getattr(self, "timer", None)
        if timer is not None:
            timer.stop()

    def on_tick(self, _snap=None):
        now = read_profile()
        if now is None or now == self.last or self.busy:
            return                      # busy: a second quick press is followed at a later tick, not dropped
        self.last = now
        self._power_source()
        self.busy = True
        threading.Thread(target=self.follow, daemon=True).start()

    @staticmethod
    def _power_source():
        """asusd switches the profile itself when the charger is plugged or unplugged. Let the app handle the new
        power source first (its own check comes up to 10 s later): it knows a custom mode used there last."""
        from .. import events
        from ..backend import sensors
        ev = events._events
        if ev is not None and ev.on_battery is not None and sensors.on_battery() != ev.on_battery:
            ev.poll()

    def follow(self):
        try:
            self._follow()
        except Exception as e:  # noqa: BLE001 - worker thread
            log.warning("mode change from outside: %s", e)
        finally:
            self.busy = False

    def _follow(self):
        from ..backend import power
        ctl = self.ctl
        if getattr(ctl, "_cycle_pending", None) or getattr(ctl, "calibrating", False) or getattr(ctl, "mode_hops", 0):
            return                      # the app's own Fn+F5 cycle is about to switch, a calibration runs, or the
            #                             app sets another mode for a moment (mode reset, Balanced for sleep)
        base = ctl.platform.mode()
        mine = ctl.cfg.get("performance_mode")
        if mine and power.exists(ctl.cfg, mine) and power.base(ctl.cfg, mine) == base:
            return                      # the app's own switch (it records the mode before writing it)
        from .. import osd
        from ..backend import sensors
        last = ctl.cfg.get("mode_battery" if sensors.on_battery() else "mode_ac")
        if last and power.exists(ctl.cfg, last) and power.base(ctl.cfg, last) == base:
            mode = last                 # the charger changed: a custom mode on this base was used here last
        else:
            mode = base
        log.info("performance mode changed outside the app (Fn+F5, asusctl...): %s", mode)
        osd.show(f"{ctl.mode_name(mode)} mode")
        ctl.follow_mode(mode)


register(ModeWatch)
