"""panelPerformance: Silent / Balanced / Turbo / Fans + Power, with CPU temp and fan in the title."""
from __future__ import annotations

from PySide6.QtCore import Qt

from ...backend import asusd
from ..theme import RButton, px, title_row, unavailable
from .base import Section, panel, table


class PerformanceSection(Section):
    def __init__(self, win):
        super().__init__(win)
        w, lay = panel(px(20), px(20), px(20), px(20))            # Padding(20)
        hdr, self.lab_cpu = title_row("icons8-gauge-32.png", "Mode")
        self.lab_title = hdr.label
        self.lab_cpu.setCursor(Qt.PointingHandCursor)
        self.lab_cpu.mousePressEvent = lambda _e: win.toggle_rpm()
        lay.addWidget(hdr)
        g = table(4)
        g.setContentsMargins(px(4), px(4), px(4), px(4))
        self.buttons = {
            "silent": RButton("Silent", "icons8-bicycle-48.png", accent="eco", checkable=True, height=px(120)),
            "balanced": RButton("Balanced", "icons8-fiat-500-48.png", accent="standard", checkable=True,
                                height=px(120)),
            "turbo": RButton("Turbo", "icons8-rocket-48.png", accent="turbo", checkable=True, height=px(120)),
        }
        for i, (m, b) in enumerate(self.buttons.items()):
            b.clicked.connect(lambda _=False, m=m: self.set_mode(m))
            g.addWidget(b, 0, i)
        fans = RButton("Fans + Power", "icons8-fan-48.png", secondary=True, height=px(120))
        fans.clicked.connect(win.open_fans)
        g.addWidget(fans, 0, 3)
        lay.addLayout(g)
        self.lay.addWidget(w)

    def refresh(self):
        try:
            m = self.ctl.mode()
            for k, b in self.buttons.items():
                b.setEnabled(True)
                b.setChecked(k == m)
            self.lab_title.setText(f"Mode: {m.capitalize()}")
        except asusd.AsusdError as e:
            for b in self.buttons.values():
                unavailable(b, str(e))

    def sensors(self, s):
        # RefreshSensors: "CPU: 46°C  Fan: 66%"
        cpu = f": {s.cpu_temp}°C" if s.cpu_temp is not None else ""
        self.lab_cpu.setText(f"CPU{cpu}  Fan: {self.win.fan_text(s.cpu_fan_rpm)}")
        try:   # mode may have changed from a hotkey or asusctl
            m = self.ctl.mode()
            if m in self.buttons and not self.buttons[m].isChecked():
                self.refresh()
        except asusd.AsusdError:
            pass

    def set_mode(self, m):
        try:
            self.ctl.set_mode(m)
        except Exception as e:  # noqa: BLE001
            self.win.err("Changing performance mode", e)
        self.refresh()
