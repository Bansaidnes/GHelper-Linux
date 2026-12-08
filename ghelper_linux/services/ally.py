"""ROG Ally controller control: the Linux counterpart of the runtime half of G-Helper's AllyControl.cs.

One AllyControl per Controller (`control(ctl)`), shared by the main-window panel, the Handheld window and the
background Service. It owns the 300 ms timer for Auto controller mode (Gamepad while the iGPU is busy, else
Mouse) and Auto TDP, re-applies the settings after resume, and stays hands-off when HHD / InputPlumber own the
controller. Settings are G-Helper's AppConfig keys inside ctl.cfg["ally"]. Hardware errors are logged only.
"""
from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QTimer, Signal

from ..backend import ally as be
from ..backend import power, ryzen
from ..events import events
from . import Service, register

log = logging.getLogger("ghelper")
_controls: dict[int, "AllyControl"] = {}
ACPI_KEYS = ("ppt_pl2_sppt", "ppt_pl1_spl", "ppt_pl3_fppt")   # PPT_APUA0 / APUA3 / APUC1


def control(ctl) -> "AllyControl":
    c = _controls.get(id(ctl))
    if c is None:
        c = _controls[id(ctl)] = AllyControl(ctl)
    return c


class AllyControl(QObject):
    changed = Signal()      # mode / fps / backlight / auto tdp changed

    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.cfg = ctl.cfg.setdefault("ally", {})
        self.dev = be.Ally(self.cfg, xbox=ctl.model.is_xbox_ally)
        self.mode = be.ControllerMode(int(self.cfg.get("controller_mode", 0)))
        self.fps_limit = -1
        self.auto_tdp = False
        self.tdp: be.AutoTdp | None = None
        self.auto_count = 0
        self.started = False
        self.timer: QTimer | None = None

    # ------------------------------------------------------------ availability
    def present(self) -> bool:
        """Ally model with a controller interface (0x5A) or a daemon that owns it (then only a note shows)."""
        return self.ctl.model.is_ally and (be.available() or self.deferred() is not None)

    def deferred(self) -> str | None:
        return be.deferred()

    def fps_available(self) -> bool:
        return be.mangohud_installed()

    def save(self):
        self.ctl.save()

    # ------------------------------------------------------------ lifecycle
    def start(self):
        """AllyControl.Init."""
        if self.started or not self.ctl.model.is_ally:
            return
        self.started = True
        if self.fps_available():
            self.fps_limit = be.read_fps_limit()
        else:
            log.info("Ally: MangoHud not installed, FPS limit hidden")
        self.set_mode(self.mode, init=True)
        self.timer = QTimer(self)
        self.timer.setInterval(300)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        events().resumed.connect(lambda: self.apply(init=True))

    def stop(self):
        if self.timer:
            self.timer.stop()
        self.started = False

    def _write_ok(self) -> bool:
        who = self.deferred()
        if who:
            log.info("Ally controller is managed by %s, not writing HID", who)
            return False
        return True

    def apply(self, init: bool = False):
        if self._write_ok():
            self.dev.apply_mode(self.mode, init)

    # ------------------------------------------------------------ controller mode
    def set_mode(self, mode: int, init: bool = False):
        self.mode = be.ControllerMode(mode)
        self.cfg["controller_mode"] = int(mode)
        self.save()
        self.apply(init)
        self.changed.emit()

    def toggle_mode(self):
        self.set_mode(be.next_mode(self.mode))

    def toggle_mode_hotkey(self):
        """ToggleModeHotkey: Gamepad <-> Mouse."""
        self.set_mode(be.ControllerMode.MOUSE if self.dev.apply_mode_now == be.ControllerMode.GAMEPAD
                      else be.ControllerMode.GAMEPAD)

    def mode_text(self) -> str:
        return be.mode_text(self.mode)

    # ------------------------------------------------------------ settings written by the Handheld window
    def settings_changed(self):
        """After a binding / turbo change (AllyControl.ApplyMode)."""
        self.save()
        self.apply()

    def deadzones_changed(self):
        self.save()
        if self._write_ok():
            self.dev.set_deadzones()

    def set_disabled(self, disabled: bool):
        self.cfg["controller_disabled"] = int(disabled)
        self.save()
        if self._write_ok():
            self.dev.disable_controller(disabled)

    def set_enhanced_vibration(self, on: bool):
        self.cfg["vibra_enhanced"] = int(on)
        self.save()
        if self._write_ok():
            self.dev.set_vibration_mode()

    # ------------------------------------------------------------ FPS limit (MangoHud)
    def toggle_fps(self):
        if not self.fps_available():
            return
        self.fps_limit = be.next_fps_limit(self.fps_limit)
        try:
            be.write_fps_limit(self.fps_limit)
        except OSError as e:
            log.warning("MangoHud fps_limit: %s", e)
        log.info("FPS Limit %s", self.fps_limit)
        self.changed.emit()

    def fps_text(self) -> str:
        return be.fps_text(self.fps_limit)

    # ------------------------------------------------------------ backlight (keyboard, through Aura)
    def backlight(self) -> int | None:
        try:
            return int(self.ctl.aura.brightness())
        except Exception:  # noqa: BLE001
            return None

    def toggle_backlight(self):
        cur = self.backlight()
        if cur is None:
            return
        try:
            self.ctl.aura.set_brightness((cur + 1) % 4)
        except Exception as e:  # noqa: BLE001
            log.warning("backlight: %s", e)
        self.changed.emit()

    # ------------------------------------------------------------ Auto TDP
    def auto_tdp_available(self) -> bool:
        return ryzen.available() or power.resolve("ppt_pl1_spl", self.ctl.armoury_keys()) is not None

    def toggle_auto_tdp(self):
        self.auto_tdp = not self.auto_tdp
        self.tdp = None
        if not self.auto_tdp:
            try:
                self.ctl.apply_mode_settings(self.ctl.mode())     # SetPerformanceMode: back to the mode's limits
            except Exception as e:  # noqa: BLE001
                log.warning("auto tdp off: %s", e)
        log.info("Auto TDP: %s", self.auto_tdp)
        self.changed.emit()

    def _set_tdp(self, watts: int):
        keys = self.ctl.armoury_keys()
        if power.resolve("ppt_pl1_spl", keys) is not None:
            for k in ACPI_KEYS:
                self.ctl.set_limit(k, watts)
        elif ryzen.available():
            ryzen.apply(stapm=watts, fast=watts, slow=watts)

    def tick(self):
        """Timer_Elapsed (300 ms)."""
        try:
            if not self.auto_tdp and self.mode != be.ControllerMode.AUTO:
                return
            busy = be.igpu_busy()
            if busy is None:
                return
            if self.auto_tdp:
                if self.tdp is None:
                    lim = self.ctl.mode_limits(self.ctl.mode()).get("ppt_pl1_spl")
                    self.tdp = be.AutoTdp(be.max_tdp(lim, self.ctl.mode_base()))
                new = self.tdp.step(busy, be.igpu_power_w())
                if new is not None:
                    self._set_tdp(new)
            if self.mode == be.ControllerMode.AUTO:
                new_mode = be.ControllerMode.GAMEPAD if busy > 15 else be.ControllerMode.MOUSE
                self.auto_count = self.auto_count + 1 if self.dev.apply_mode_now != new_mode else 0
                if self.auto_count == 3:
                    self.auto_count = 0
                    log.info("Controller Mode (USAGE=%s%%): %s", busy, new_mode.name)
                    if self._write_ok():
                        self.dev.apply_mode(new_mode)
        except Exception:  # noqa: BLE001
            log.exception("ally tick")


class AllyService(Service):
    def start(self):
        control(self.ctl).start()

    def stop(self):
        control(self.ctl).stop()


register(AllyService)
