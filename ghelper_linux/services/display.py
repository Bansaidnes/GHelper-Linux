"""Display service: ScreenControl.AutoScreen / InitMiniled and VisualControl.InitGamut as a background service.

* Auto refresh: on a power-source change, low rate + overdrive off on battery, max rate + overdrive on when
  plugged in (upstream AutoScreen). controller.on_power_change already switches the rate; this adds overdrive and
  is idempotent, so both can run.
* At start and after resume: re-apply the saved optimal-brightness switch, overdrive (non-Auto), MiniLED mode on
  (IsForceMiniled) and the saved visual mode / gamut / colour temperature.
* Never touches the desktop or the panel in simulated runs (GHELPER_SYSFS_ROOT / GHELPER_OFFLINE)."""
from __future__ import annotations

import logging

from PySide6.QtCore import QTimer

from ..backend import color_visual, display
from ..events import events
from . import Service, register

log = logging.getLogger("ghelper")


class DisplayService(Service):
    def __init__(self, ctl):
        super().__init__(ctl)
        self.visual = color_visual.bind(ctl)

    def start(self):
        ev = events()
        ev.power_changed.connect(self.on_power)
        ev.resumed.connect(self.on_resume)
        if not color_visual.simulated():
            QTimer.singleShot(2000, self.apply_saved)       # let the compositor settle after login

    def stop(self):
        try:
            ev = events()
            ev.power_changed.disconnect(self.on_power)
            ev.resumed.disconnect(self.on_resume)
        except (RuntimeError, TypeError):
            pass

    # ---------------------------------------------------------------- Auto
    def overdrive_allowed(self) -> bool:
        return display.overdrive_available() and not (self.ctl.model.is_no_overdrive or self.ctl.cfg.get("no_overdrive"))

    def apply_auto(self, on_battery: bool):
        """AutoScreen(): max rate + overdrive on AC, low rate + overdrive off on battery."""
        try:
            d = display.internal()
        except display.DisplayError as e:
            log.info("auto refresh: %s", e)
            d = None
        if d and d.get("rates"):
            lo, hi = display.low_high(d["rates"], self.ctl.cfg)
            hz = lo if on_battery else hi
            if d["current"] != hz:
                try:
                    display.set_rate(hz)
                except display.DisplayError as e:
                    log.warning("auto refresh: %s", e)
        self.set_overdrive(not on_battery)

    def set_overdrive(self, on: bool):
        if not self.overdrive_allowed():
            return
        try:
            if display.overdrive() != on:
                display.set_overdrive(on, self.ctl.armoury)
            self.ctl.cfg["overdrive"] = int(on)
        except display.DisplayError as e:
            log.warning("overdrive: %s", e)

    def apply_optimal(self, on_battery: bool):
        """InitOptimalBrightness / the power-source half of SetOptimalBrightness (config key optimal_brightness)."""
        status = self.ctl.cfg.get("optimal_brightness")
        if status in (0, 1, 2) and display.optimal_brightness() is not None:
            try:
                display.set_optimal_brightness(int(status), on_battery, self.ctl.armoury)
            except display.DisplayError as e:
                log.info("optimal brightness: %s", e)

    def on_power(self, on_battery: bool):
        try:
            self.apply_optimal(on_battery)
            if self.ctl.cfg.get("screen_auto"):
                self.apply_auto(on_battery)
        except Exception:  # noqa: BLE001 - services never raise
            log.exception("display power change")

    # ---------------------------------------------------------------- start / resume
    def on_resume(self):
        QTimer.singleShot(3000, self.apply_saved)           # displays come back a moment after resume

    def apply_saved(self):
        try:
            self.apply_optimal(bool(events().on_battery))
            if self.ctl.cfg.get("screen_auto"):
                self.apply_auto(bool(events().on_battery))
            elif "overdrive" in self.ctl.cfg:
                self.set_overdrive(bool(self.ctl.cfg["overdrive"]))
            if self.ctl.model.is_force_miniled and "miniled" in self.ctl.cfg:
                self.init_miniled()
            self.visual.init()
        except Exception:  # noqa: BLE001
            log.exception("display init")

    def init_miniled(self):
        """InitMiniled(): some models forget the MiniLED mode after boot; unless HDR is on, put it back."""
        try:
            if display.hdr_supported() and display.hdr():
                return
            st = display.miniled_state()
            want = int(self.ctl.cfg["miniled"])
            if st is not None and st[0] != want:
                display.MINI_LED.set(want, self.ctl.armoury)
        except Exception as e:  # noqa: BLE001
            log.info("miniled init: %s", e)


register(DisplayService)
