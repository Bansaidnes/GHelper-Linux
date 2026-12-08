"""panelGPU: Eco / Standard / Optimized / Ultimate, with GPU temp and fan in the title."""
from __future__ import annotations

from PySide6.QtWidgets import QMessageBox

from ...backend import gfx, pci
from ..theme import RButton, px, tip, title_row, unavailable
from .base import Section, panel, table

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
    - Eco is only offered where the firmware/supergfxd can turn the dGPU off, and then so is Optimized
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
    return [m for m, have in (("eco", eco), ("standard", True), ("ultimate", mux), ("optimized", eco)) if have]


def show_stop_button(ctl) -> bool:
    """buttonStopGPU replaces Eco on models whose dGPU can't be switched off ("Stop GPU Applications")."""
    if ctl.model.no_gpu or ctl.model.is_ally or pci.dgpu() is None:
        return False
    return "eco" not in gpu_modes(ctl)


def xg_mobile_panel(ctl) -> bool:
    """The Ally's GPU panel is only there for the XG Mobile button (tableAMD / buttonXGM)."""
    from ...backend import screenpad
    return bool(ctl.model.is_ally and screenpad.XG_MOBILE.available())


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
            b.enterEvent = lambda _e, m=m: self.tip.setText(GPU_TIPS[m])
            b.leaveEvent = lambda _e: self.tip.setText("")
        # buttonStopGPU: stands in for Eco where the dGPU can't be switched off; buttonXGM: the Ally's XG Mobile
        self.b_stop = RButton("Stop GPU Applications", "icons8-leaf-48.png", height=px(120))
        self.b_stop.clicked.connect(self.stop_apps)
        self.b_xgm = RButton("XG Mobile", "icons8-video-card-32.png", accent="turbo", checkable=True, height=px(120))
        self.b_xgm.clicked.connect(self.toggle_xgm)
        for b in (*self.buttons.values(), self.b_stop, self.b_xgm):
            b.hide()
        lay.addLayout(self.grid)
        self.tip = tip()                                          # labelTipGPU 36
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
        for c in range(4):
            self.grid.setColumnStretch(c, 1 if c < len(shown) else 0)
        for c, b in enumerate(shown):
            self.grid.addWidget(b, 0, c)

    def refresh(self):
        modes, stop, xg = gpu_modes(self.ctl), show_stop_button(self.ctl), xg_mobile_panel(self.ctl)
        if not (modes or stop or xg):
            self.hide()                     # no dGPU, or nothing to switch (Ally without XG Mobile)
            return
        self.show()
        if xg:                              # Ally: "GPU" with the XG Mobile button (VisualiseGPUMode, IsAlly)
            self.lab_title.setText("GPU")
            self._flow([self.b_xgm])
            from ...backend import screenpad
            self.b_xgm.setChecked(bool(screenpad.XG_MOBILE.get()))
            return
        shown = ([self.b_stop] if stop else []) + [self.buttons[m] for m in
                                                    ("eco", "standard", "optimized", "ultimate") if m in modes]
        self._flow(shown)
        if not modes:
            self.lab_title.setText("GPU Mode")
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
            self.tip.setText(f"Switching to {pend.capitalize()}: {action} required")

    def toggle_xgm(self):
        from ...backend import screenpad
        try:
            screenpad.XG_MOBILE.set(int(self.b_xgm.isChecked()), self.ctl.armoury)
        except Exception as e:  # noqa: BLE001
            self.win.err("XG Mobile", e)
        self.refresh()

    def stop_apps(self):
        gfx.stop_gpu_apps()

    def sensors(self, s):
        gpu = f": {s.gpu_temp}°C" if s.gpu_temp is not None else ""
        self.lab_gpu.setText(f"GPU{gpu}  Fan: {self.win.fan_text(s.gpu_fan_rpm)}")

    def set_gpu(self, m):
        if m == "ultimate" and QMessageBox.question(
                self, "Ultimate mode", "Ultimate routes the laptop screen to the dedicated GPU and needs a reboot. "
                                       "Continue?") != QMessageBox.Yes:
            self.refresh()
            return
        if m in ("eco", "optimized") and not self.stop_gpu_apps(m):
            self.refresh()
            return
        try:
            action = self.ctl.set_gpu_mode(m, bool(self.win.on_battery))
            if action in ("logout", "reboot"):
                QMessageBox.information(self, "GPU Mode", f"GPU mode change will finish after you {action}.")
        except Exception as e:  # noqa: BLE001
            self.win.err("Changing GPU mode", e)
        self.refresh()

    def stop_gpu_apps(self, m) -> bool:
        """Apps holding the dGPU block Eco (G-Helper: 'Stop GPU applications'). False = user cancelled."""
        if m == "optimized" and self.ctl.optimized_target(bool(self.win.on_battery)) != "eco":
            return True
        try:
            procs = gfx.gpu_processes()
        except Exception:  # noqa: BLE001
            return True
        if not procs:
            return True
        names = ", ".join(sorted({n for _, n in procs}))
        if not self.ctl.cfg.get("gpu_stop_apps") and QMessageBox.question(
                self, "Eco mode", f"These apps are using the dedicated GPU and block Eco mode:\n{names}\n\nStop them?"
        ) != QMessageBox.Yes:
            return False
        gfx.stop_gpu_apps()
        return True
