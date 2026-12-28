"""panelGPU: Eco / Standard / Optimized / Ultimate, with GPU temp and fan in the title."""
from __future__ import annotations

from PySide6.QtWidgets import QMessageBox

from ...backend import gfx, gpu_switch, pci
from ..theme import RButton, px, tip, title_row, unavailable
from .base import Section, cell, panel, table

GPU_TIPS = {  # Strings.resx
    "eco": "Disables dGPU to save battery",
    "standard": "Enables dGPU for standard use",
    "optimized": "Switch to Eco on battery and to Standard when plugged in",
    "ultimate": "Routes laptop screen to dGPU, maximizing FPS",
}
GPU_TITLES = {"eco": "iGPU only", "standard": "iGPU + dGPU", "ultimate": "dGPU exclusive"}


def gpu_modes(ctl) -> list[str]:
    """Which GPU modes exist on this laptop, in G-Helper's button order (GPUModeControl.InitGPUMode +
    Settings.VisualiseGPUButtons / HideGPUModes). Shared by the panel and the tray menu.

    - no dGPU (NoGpu) and the Ally (it has no mode switch): none
    - no GPU switching at all: none
    - Eco is only offered where the firmware/cardwire can turn the dGPU off, and then so is Optimized
    - Ultimate only on models with a MUX switch
    Standard is shown whenever the panel has any mode."""
    if ctl.model.no_gpu or ctl.model.is_ally:
        return []
    ok, _why = gfx.available()
    if not ok:
        return []
    try:
        sup = gfx.supported()
    except gfx.GfxError:
        return []
    eco, mux = "eco" in sup, "ultimate" in sup
    if not eco and not mux:
        return []
    if ctl.model.is_always_ultimate:            # FA507NUR/FA506NCR/FA507NVR: the dGPU always drives the screen
        return ["ultimate"] if mux else []
    return [m for m, have in (("eco", eco), ("standard", True), ("ultimate", mux), ("optimized", eco)) if have]


def needs_cardwire(ctl) -> bool:
    """GPU modes need cardwire: it isn't running (or supergfxd is back) on a laptop with a dGPU."""
    if ctl.model.no_gpu or ctl.model.is_ally:
        return False
    if gfx.backend() and not gfx.supergfxd_active():
        return False
    return pci.dgpu() is not None or bool(gfx._attr("dgpu_disable"))


def show_stop_button(ctl) -> bool:
    """buttonStopGPU replaces Eco on models whose dGPU can't be switched off ("Stop GPU Applications")."""
    if ctl.model.no_gpu or ctl.model.is_ally or pci.dgpu() is None:
        return False
    return "eco" not in gpu_modes(ctl)


def xg_mobile_panel(ctl) -> bool:
    """The Ally's GPU panel is only there for the XG Mobile button (tableAMD / buttonXGM)."""
    from ...backend import screenpad
    return bool(ctl.model.is_ally and screenpad.XG_MOBILE.available())


def xg_mobile_button(ctl) -> bool:
    """Settings.VisualizeXGM: on laptops buttonXGM joins the GPU modes while the dock is plugged in."""
    from ...backend import screenpad
    return bool(not ctl.model.is_ally and screenpad.XG_MOBILE.available() and screenpad.xg_connected())


XGM_TIP = "XG Mobile toggle works only in Standard mode"
XGM_SETTLE_MS = 15000            # ToggleXGM waits 15 s for the eGPU to appear or go away
PARTIAL_TEXT = ("The XG Mobile is on, but the firmware didn't finish the switch by itself, so it will only switch "
                "off after a restart. The XG Mobile stays on through the restart.")
EJECT_ON_TEXT = ("The XG Mobile is on. Because it was switched on without a reboot, it can only be switched off "
                 "after a restart. When you want it off, restart with the XG Mobile on (it stays on), then switch "
                 "it off.")
EJECT_OFF_TEXT = ("The XG Mobile can't be switched off without a restart this time. It was switched on without a "
                  "reboot, and since then the firmware's request to release its GPU can't reach Linux. Restart with "
                  "the XG Mobile on (it stays on), then switch it off.")
RESTART_TEXT = ("The XG Mobile was switched on in this boot without the firmware finishing it, so it can't be "
                "switched off yet. Restart the laptop with the XG Mobile on (it stays on), then switch it off.")


class GpuSection(Section):
    def __init__(self, win):
        super().__init__(win)
        w, lay = panel(px(20), px(20), px(20), 0)                 # Padding(20, 20, 20, 0)
        hdr, self.lab_gpu = title_row("icons8-video-card-32.png", "GPU Mode")
        self.lab_title = hdr.label
        lay.addWidget(hdr)
        self.grid = table(4)
        self.grid.setContentsMargins(px(4), px(4), px(4), px(4))
        self.buttons = {
            "eco": RButton("Eco", "icons8-leaf-48.png", accent="eco", checkable=True, height=px(120)),
            "standard": RButton("Standard", "icons8-spa-flower-48.png", accent="standard", checkable=True,
                                height=px(120)),
            "optimized": RButton("Optimized", "icons8-project-management-48.png", accent="eco", checkable=True,
                                 height=px(120)),
            "ultimate": RButton("Ultimate", "icons8-game-controller-48.png", accent="turbo", checkable=True,
                                height=px(120)),
        }
        for m, b in self.buttons.items():
            b.clicked.connect(lambda _=False, m=m: self.set_gpu(m))
            self._hover(b, GPU_TIPS[m])
        # buttonStopGPU: stands in for Eco where the dGPU can't be switched off; buttonXGM: the Ally's XG Mobile
        self.b_stop = RButton("Stop GPU Applications", "icons8-leaf-48.png", height=px(120))
        self.b_stop.clicked.connect(self.stop_apps)
        self._xgm_busy = False
        self.b_xgm = RButton("XG Mobile", "icons8-video-card-32.png", accent="turbo", checkable=True, height=px(120))
        self.b_xgm.clicked.connect(self.toggle_xgm)
        self._hover(self.b_xgm, XGM_TIP)
        for b in (*self.buttons.values(), self.b_stop, self.b_xgm):
            b.hide()
        lay.addLayout(self.grid)
        # GPU modes need cardwire: install or start it from here (supergfxd, archived, is turned off for good)
        self.b_cardwire = RButton("Install cardwire for GPU modes", "icons8-video-card-32.png", layout="before",
                                  height=px(48))
        self.b_cardwire.clicked.connect(self.setup_cardwire)
        self._hover(self.b_cardwire, "Eco, Standard and Optimized switch through cardwire")
        self._cw_busy = False
        self._gpu_busy = False
        self.cw_box = cell(self.b_cardwire, px(6), px(2), px(6), 0)
        self.cw_box.hide()
        lay.addWidget(self.cw_box)
        self.tip = tip()                                          # labelTipGPU 36
        self._hover_text, self._held = None, ""          # see _hover()
        self.tip.setWordWrap(False)
        self.tip.setFixedHeight(px(36))
        self.tip.setContentsMargins(px(4), 0, 0, 0)
        lay.addWidget(self.tip)
        self.lay.addWidget(w)

    def present(self) -> bool:
        return not self.ctl.model.no_gpu            # AppConfig.NoGpu(): models without a dGPU

    def _flow(self, shown: list):
        """tableGPU.ColumnCount = number of visible buttons: they share the row equally."""
        for b in (*self.buttons.values(), self.b_stop, self.b_xgm):
            self.grid.removeWidget(b)
            b.setVisible(b in shown)
        for c in range(5):
            self.grid.setColumnStretch(c, 1 if c < len(shown) else 0)
        for c, b in enumerate(shown):
            self.grid.addWidget(b, 0, c)

    def refresh(self):
        if self._xgm_busy or self._gpu_busy:    # the firmware attributes block during a switch
            return
        modes, stop, xg = gpu_modes(self.ctl), show_stop_button(self.ctl), xg_mobile_panel(self.ctl)
        xg_btn = xg_mobile_button(self.ctl)
        need_cw = needs_cardwire(self.ctl)
        if not (modes or stop or xg or xg_btn or need_cw):
            self.hide()                     # no dGPU, or nothing to switch (Ally without XG Mobile)
            return
        self.show()
        self.cw_box.setVisible(self._cw_busy or need_cw)
        if need_cw and not self._cw_busy:
            self.b_cardwire.setText(("Start" if gfx.cardwire_installed() else "Install") + " cardwire for GPU modes")
        if xg:                              # Ally: "GPU" with the XG Mobile button (VisualiseGPUMode, IsAlly)
            self.lab_title.setText("GPU")
            self._flow([self.b_xgm])
            from ...backend import screenpad
            self.b_xgm.setChecked(screenpad.xg_active())
            return
        shown = ([self.b_stop] if stop else []) + [self.buttons[m] for m in
                                                    ("eco", "standard", "optimized", "ultimate") if m in modes]
        self._flow(shown + ([self.b_xgm] if xg_btn else []))
        if not modes:
            self.lab_title.setText("GPU Mode")
            if xg_btn:
                self._xgm_state(None)
            return
        try:
            gm = self.ctl.gpu_mode()
            for k, b in self.buttons.items():
                b.setEnabled(True)
                b.setChecked(k == gm)
            action, pend, real = gfx.pending_action(), gfx.pending_mode(), gfx.mode()
        except gfx.GfxError as e:
            for b in self.buttons.values():
                unavailable(b, str(e))
            return
        self.buttons["optimized"].set_accent("eco" if real == "eco" else "standard")
        self.lab_title.setText(f"GPU Mode: {GPU_TITLES.get(real, GPU_TITLES.get(gm, ''))}".rstrip(": "))
        if action in ("logout", "reboot") and pend:
            self.tip.setText(f"Switching to {pend.capitalize()}: " +
                             ("log out to finish" if action == "logout" else "restart to finish"))
        if xg_btn:
            self._xgm_state(real)

    def _hover(self, b, text):
        """labelTipGPU on hover, as upstream. Leaving puts back what the label said before (a switch's progress
        or a pending reboot), unless a new status arrived meanwhile."""
        b.setAccessibleDescription(text)

        def enter(_e):
            if self._hover_text is None:
                self._held = self.tip.text()
            self._hover_text = text
            self.tip.setText(text)

        def leave(_e):
            if self.tip.text() == self._hover_text:
                self.tip.setText(self._held)
            self._hover_text = None
        b.enterEvent, b.leaveEvent = enter, leave

    def _xgm_state(self, gpu_mode):
        """VisualizeXGM: the button shows the eGPU state; while it's on the mode buttons are locked, and it
        can't be turned on in Eco (the dGPU path is off) except on AMD-iGPU models."""
        from ...backend import screenpad
        on = screenpad.xg_active()
        if on:
            self._learn_special()
            self.lab_title.setText("GPU Mode: XG Mobile")
        self.b_xgm.setChecked(on)
        self.b_xgm.setEnabled(on or self.ctl.model.is_amd_igpu or gpu_mode != "eco")
        for b in self.buttons.values():
            b.setEnabled(not on)

    def toggle_xgm(self):
        """GPUModeControl.ToggleXGM. Off: ask, hand the dock its own fan curve, stop the apps on the eGPU,
        switch off. On: switch on, handshake and light, then after the eGPU settles the mode's dock curve.
        The switch itself goes through the root helper's live sequence (backend/xgm_live) when it is installed;
        the plain firmware write below is G-Helper's own way, kept for setups without the helper."""
        from PySide6.QtCore import QTimer

        from ...backend import screenpad, xgm, xgm_live
        if self._xgm_busy:
            return
        if xgm_live.available():
            self._toggle_xgm_live()
            return
        from ..peripherals_widgets import Background
        pending_before = screenpad.pending_reboot()
        on = not screenpad.xg_active()
        if not on and QMessageBox.question(self, "Disabling XG Mobile",
                                           "Did you close all applications running on XG Mobile?") != QMessageBox.Yes:
            self.refresh()
            return
        value = screenpad.xg_enable_value(self.ctl.cfg) if on else 0

        def work():                     # the firmware call takes ~40 s, stopping apps up to 3 s: off the GUI thread
            if not on:
                xgm.reset_fan()
                gfx.stop_gpu_apps(shared=True)
            screenpad.XG_MOBILE.set(value)
            gfx.sync_asusd()

        def done(res):
            self._xgm_busy = False
            self.b_xgm.setEnabled(True)
            self.tip.setText("")
            if isinstance(res, Exception):
                self.win.err("XG Mobile", res)
            elif on:
                xgm.init(bool(self.ctl.cfg.get("xmg_light", 1)))
                QTimer.singleShot(XGM_SETTLE_MS, self._xgm_settled)
            self.refresh()
            if screenpad.pending_reboot() and not pending_before:     # set by this switch, not an older one
                QMessageBox.information(self, "XG Mobile", "The firmware switched the XG Mobile only partly. "
                                        "Reboot to finish the switch.")
        self._xgm_busy = True
        self.b_xgm.setEnabled(False)
        self.tip.setText(f"{'Enabling' if on else 'Disabling'} XG Mobile...")
        self._xgm_job = Background()
        self._xgm_job.done.connect(done)
        self._xgm_job.run(work)

    def _toggle_xgm_live(self):
        """The switch on a worker thread (~40 s, most of it in the firmware call); the button shows the helper's
        progress. Nothing here reads the firmware attributes meanwhile: they block while the call runs."""
        from PySide6.QtCore import QTimer

        from ...backend import screenpad, xgm, xgm_live
        from ..peripherals_widgets import Background
        on = not screenpad.xg_active()
        why = None if on else xgm_live.off_needs_restart()
        if why:                         # the helper would refuse: stop no apps and wait for no firmware
            QMessageBox.information(self, "XG Mobile", RESTART_TEXT if why == "partial" else EJECT_OFF_TEXT)
            self.refresh()
            return
        if not on:
            if QMessageBox.question(self, "Disabling XG Mobile",
                                    "Did you close all applications running on XG Mobile?") != QMessageBox.Yes:
                self.refresh()
                return
            xgm.reset_fan()
        # the helper refuses while anything holds the card (the session itself is never stopped). Switching on asks
        # like Eco does: VMs, or apps when automatic stopping is off; switching off was confirmed just above.
        try:
            procs = gfx.gpu_processes(shared=True)
        except Exception:  # noqa: BLE001
            procs = []
        vms = any(gfx.is_vm(n) for _, n in procs)
        if on and procs and (vms or not self.ctl.cfg.get("gpu_stop_apps", True)):
            names = ", ".join(sorted({n for _, n in procs}))
            if QMessageBox.question(self, "Enabling XG Mobile", f"These apps are using the laptop's NVIDIA GPU and must "
                                    f"stop for the switch:\n{names}\n\nStop them?") != QMessageBox.Yes:
                self.refresh()
                return
        self._xgm_busy = True
        self.b_xgm.setEnabled(False)
        self.b_xgm.setChecked(on)
        for b in self.buttons.values():
            b.setEnabled(False)
        self.tip.setText(f"{'Enabling' if on else 'Disabling'} XG Mobile (~45 s)...")
        self._xgm_timer = QTimer(self)
        self._xgm_timer.timeout.connect(lambda: self.tip.setText(xgm_live.progress()[:90] or self.tip.text()))
        self._xgm_timer.start(1000)
        self._xgm_job = Background()
        self._xgm_job.done.connect(lambda res, on=on: self._xgm_live_done(on, res))
        value = screenpad.xg_enable_value(self.ctl.cfg) if on else 0
        self._xgm_value = value
        stop_vms = on and vms

        def work():                     # stopping apps waits up to 3 s: on the worker, before the switch
            gfx.stop_gpu_apps(include_vms=stop_vms, shared=True)
            return xgm_live.switch(on, value)
        self._xgm_job.run(work)

    def _xgm_live_done(self, on, res):
        from PySide6.QtCore import QTimer

        from ...backend import xgm, xgm_live
        self._xgm_timer.stop()
        self._xgm_busy = False
        ok, msg = res if isinstance(res, tuple) else (False, str(res))
        gfx.sync_asusd()                # whatever the firmware is now, asusd's shutdown step must not undo it
        self.tip.setText(msg[:90])
        if ok and on:
            xgm.init(bool(self.ctl.cfg.get("xmg_light", 1)))
            QTimer.singleShot(XGM_SETTLE_MS, self._xgm_settled)
            why = xgm_live.off_needs_restart()
            if why:
                QMessageBox.information(self, "XG Mobile", PARTIAL_TEXT if why == "partial" else EJECT_ON_TEXT)
        elif not ok and xgm_live.last_code in (xgm_live.NOT_LIVE, xgm_live.NEEDS_RESTART):
            QMessageBox.information(self, "XG Mobile", f"{msg}.")
        elif not ok and xgm_live.last_code == xgm_live.IN_USE:
            QMessageBox.warning(self, "XG Mobile", f"{msg}.\n\nClose them, then switch again.")
        elif not ok and xgm_live.last_code == xgm_live.UNKNOWN:
            QMessageBox.warning(self, "XG Mobile", msg)        # no "at the next reboot" on top of a running switch
        elif not ok:
            self._offer_xgm_at_reboot(msg)
        self.refresh()

    def _offer_xgm_at_reboot(self, msg):
        """The live switch refused: asusd can still do it the safe way, while the machine shuts down."""
        arm = self.ctl.armoury
        try:
            queue = hasattr(arm, "has") and type(arm).__name__ == "Armoury" and arm.has("egpu_enable")
        except Exception:  # noqa: BLE001
            queue = False
        if not queue:
            QMessageBox.warning(self, "XG Mobile", msg)
            return
        if QMessageBox.question(self, "XG Mobile", f"{msg}\n\nSwitch it at the next reboot instead? asusd does the "
                                                   "switch while the laptop shuts down.") != QMessageBox.Yes:
            return
        try:
            arm.set("egpu_enable", int(self._xgm_value))
            self.tip.setText("XG Mobile: switches at the next reboot")
        except Exception as e:  # noqa: BLE001
            self.win.err("XG Mobile", e)

    def _learn_special(self):
        """HardwareControl: once the 6850M dock's GPU has been seen, activate it with 0x101 from then on."""
        from ...backend import screenpad
        if not self.ctl.cfg.get("xgm_special") and screenpad.xg_special_gpu():
            self.ctl.cfg["xgm_special"] = 1
            self.ctl.save()

    def _xgm_settled(self):
        self._learn_special()
        from ...backend import xgm
        from ...config import mode_cfg
        mode = self.ctl.mode()
        if mode_cfg(self.ctl.cfg, mode).get("auto_apply"):
            xgm.set_fan(self.ctl.mode_curve(mode, "xgm"))
        self.refresh()

    def setup_cardwire(self):
        from ..peripherals_widgets import Background
        installed = gfx.cardwire_installed()
        if QMessageBox.question(
                self, "cardwire",
                ("cardwire is installed but not running." if installed else
                 "GPU modes (Eco, Standard, Optimized) switch through cardwire, which isn't installed yet.") +
                "\n\nThis " + ("" if installed else "installs cardwire (your password is asked for), ") +
                "turns supergfxd off for good if it is there, and starts cardwire now and at every boot.\n\n"
                "Continue?") != QMessageBox.Yes:
            return
        self._cw_busy = True
        self.b_cardwire.setEnabled(False)
        self.tip.setText("Setting up cardwire...")
        self._cw_job = Background()
        self._cw_job.done.connect(self._cardwire_done)
        self._cw_job.run(gfx.setup_cardwire)

    def _cardwire_done(self, res):
        self._cw_busy = False
        self.b_cardwire.setEnabled(True)
        if isinstance(res, Exception):
            self.tip.setText("")
            QMessageBox.warning(self, "cardwire", str(res))
            if "guide" in str(res):
                from PySide6.QtCore import QUrl
                from PySide6.QtGui import QDesktopServices
                QDesktopServices.openUrl(QUrl(gfx.CARDWIRE_GUIDE))
        else:
            self.tip.setText(str(res))
        self.refresh()

    def stop_apps(self):
        """SIGTERM, then up to 3 s of waiting: on a worker thread."""
        from ..peripherals_widgets import Background

        def work():
            names = gfx.stop_gpu_apps()
            return names, sorted({n for _, n in gfx.gpu_processes() if gfx.is_vm(n)})

        def done(res):
            self.b_stop.setEnabled(True)
            if isinstance(res, Exception):
                self.win.err("Stop GPU applications", res)
                return
            names, vms = res
            text = f"Stopped: {', '.join(sorted(set(names)))}" if names else "No apps were using the NVIDIA GPU"
            self.tip.setText(text + (f"; left running: {', '.join(vms)}" if vms else ""))
        self.b_stop.setEnabled(False)
        self._stop_job = Background()
        self._stop_job.done.connect(done)
        self._stop_job.run(work)

    def sensors(self, s):
        gpu = f": {s.gpu_temp}°C" if s.gpu_temp is not None else ""
        if getattr(s, "xg_mobile", False):
            # the dock's GPU; its fan speed has no Linux interface, and the laptop's GPU fan is idle meanwhile
            self.lab_gpu.setText(f"XG Mobile{gpu}")
        else:
            label = "iGPU" if getattr(s, "gpu_is_igpu", False) else "GPU"
            self.lab_gpu.setText(f"{label}{gpu}  Fan: {self.win.fan_text(s.gpu_fan_rpm)}")

    def set_gpu(self, m):
        """Confirmation here, on the GUI thread; the switch on a worker (the firmware path asks for the password
        and can take minutes)."""
        if self._gpu_busy:
            return
        if m == "ultimate" and QMessageBox.question(
                self, "Ultimate mode", gpu_switch.ULTIMATE_TEXT) != QMessageBox.Yes:
            self.refresh()
            return
        on_bat = bool(self.win.on_battery)
        p = gpu_switch.plan(self.ctl, m, on_bat)
        confirmed = False
        if gpu_switch.needs_confirm(self.ctl, p):
            if QMessageBox.question(self, "Eco mode", gpu_switch.confirm_text(self.ctl, p)) != QMessageBox.Yes:
                self.refresh()
                return
            confirmed = True
        from ..peripherals_widgets import Background
        self._gpu_busy = True
        for b in (*self.buttons.values(), self.b_stop):
            b.setEnabled(False)
        self.tip.setText(f"Switching to {m.capitalize()}...")
        self._gpu_job = Background()
        self._gpu_job.done.connect(self._gpu_done)
        self._gpu_job.run(lambda: gpu_switch.run(self.ctl, m, on_bat, confirmed=confirmed, check_sleep=True))

    def _gpu_done(self, res):
        self._gpu_busy = False
        for b in (*self.buttons.values(), self.b_stop):
            b.setEnabled(True)
        if isinstance(res, Exception) or res.error:
            self.tip.setText("")
            self.win.err("Changing GPU mode", res if isinstance(res, Exception) else res.error)
        else:
            self.tip.setText(gpu_switch.describe(res)[:90])
            if res.warning:
                QMessageBox.warning(self, "GPU Mode", res.warning)
            if res.action in ("logout", "reboot"):
                QMessageBox.information(self, "GPU Mode", "GPU mode change will finish after you " +
                                        ("log out." if res.action == "logout" else "restart the laptop."))
        self.refresh()
