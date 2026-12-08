"""panelGPU: Eco / Standard / Optimized / Ultimate, with GPU temp and fan in the title."""
from __future__ import annotations

from PySide6.QtWidgets import QMessageBox

from ...backend import gfx
from ..theme import RButton, px, tip, title_row, unavailable
from .base import Section, panel, table

GPU_TIPS = {  # Strings.resx
    "eco": "Disables dGPU to save battery",
    "standard": "Enables dGPU for standard use",
    "optimized": "Switch to Eco on battery and to Standard when plugged in",
    "ultimate": "Routes laptop screen to dGPU, maximizing FPS",
}
GPU_TITLES = {"eco": "iGPU only", "standard": "iGPU + dGPU", "ultimate": "dGPU exclusive"}


class GpuSection(Section):
    def __init__(self, win):
        super().__init__(win)
        w, lay = panel(px(20), px(20), px(20), 0)                 # Padding(20, 20, 20, 0)
        hdr, self.lab_gpu = title_row("icons8-video-card-32.png", "GPU Mode")
        self.lab_title = hdr.label
        lay.addWidget(hdr)
        g = table(4)
        g.setContentsMargins(px(4), px(4), px(4), px(4))
        self.buttons = {
            "eco": RButton("Eco", "icons8-leaf-48.png", accent="eco", checkable=True, height=px(120)),
            "standard": RButton("Standard", "icons8-spa-flower-48.png", accent="standard", checkable=True,
                                height=px(120)),
            "optimized": RButton("Optimized", "icons8-project-management-48.png", accent="eco", checkable=True,
                                 height=px(120)),
            "ultimate": RButton("Ultimate", "icons8-game-controller-48.png", accent="turbo", checkable=True,
                                height=px(120)),
        }
        for i, (m, b) in enumerate(self.buttons.items()):
            b.clicked.connect(lambda _=False, m=m: self.set_gpu(m))
            b.enterEvent = lambda _e, m=m: self.tip.setText(GPU_TIPS[m])
            b.leaveEvent = lambda _e: self.tip.setText("")
            g.addWidget(b, 0, i)
        lay.addLayout(g)
        self.tip = tip()                                          # labelTipGPU 36
        self.tip.setWordWrap(False)
        self.tip.setFixedHeight(px(36))
        self.tip.setContentsMargins(px(4), 0, 0, 0)
        lay.addWidget(self.tip)
        self.lay.addWidget(w)

    def present(self) -> bool:
        return not self.ctl.model.no_gpu            # AppConfig.NoGpu(): models without a dGPU

    def refresh(self):
        ok, _why = gfx.available()
        if not ok:
            self.hide()                     # no supergfxd and no firmware GPU switch
            return
        self.show()
        try:
            gm = self.ctl.gpu_mode()
            sup = gfx.supported() + ["optimized"]
            for k, b in self.buttons.items():
                b.setEnabled(True)
                b.setChecked(k == gm)
                b.setVisible(k in sup)
            action, pend, real = gfx.pending_action(), gfx.pending_mode(), gfx.mode()
        except gfx.GfxError as e:
            for b in self.buttons.values():
                unavailable(b, str(e))
            return
        self.buttons["optimized"].set_accent("eco" if real == "eco" else "standard")
        self.lab_title.setText(f"GPU Mode: {GPU_TITLES.get(real, GPU_TITLES.get(gm, ''))}".rstrip(": "))
        if action in ("logout", "reboot") and pend:
            self.tip.setText(f"Switching to {pend.capitalize()}: {action} required")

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
