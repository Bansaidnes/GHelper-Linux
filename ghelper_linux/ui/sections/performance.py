"""panelPerformance: Silent / Balanced / Turbo / Fans + Power, with CPU temp and fan in the title.
A custom mode lights up Fans + Power with its base mode's colour (Settings.VisualiseMode); the title
shows the mode name, '+' with a custom fan curve and the custom power limit (ModeControl.SetModeLabel)."""
from __future__ import annotations

from PySide6.QtCore import Qt

from ...backend import power
from ..theme import RButton, px, title_row, unavailable
from .base import Section, panel, table

BASE_ACCENT = {"silent": "eco", "balanced": "standard", "turbo": "turbo"}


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
        self.fans = RButton("Fans + Power", "icons8-fan-48.png", secondary=True, checkable=True, height=px(120))
        self.fans.clicked.connect(self.open_fans)
        g.addWidget(self.fans, 0, 3)
        lay.addLayout(g)
        self.lay.addWidget(w)
        self._shown = None
        self._tip_set = False

    def open_fans(self):
        self.fans.setChecked(power.is_custom(self._shown or ""))
        self.win.open_fans()

    def _owner_tip(self):
        """Say who sets the firmware mode when power-profiles-daemon / tuned-ppd is involved."""
        if self._tip_set:
            return
        self._tip_set = True
        owner = self.ctl.profile_owner()
        if owner in ("power-profiles-daemon", "tuned-ppd"):
            t = f"Modes are switched through {owner}, which owns the platform profile (no conflict with it)."
        elif owner == "asusd":
            from ...backend import power_profiles
            t = ("Modes are switched by asusd; power-profiles-daemon follows the change."
                 if power_profiles.available() else "")
        else:
            t = ""
        for b in self.buttons.values():
            b.setToolTip(t)

    def refresh(self):
        try:
            m = self.ctl.mode()
            base = self.ctl.mode_base(m)
            custom = power.is_custom(m)
            for k, b in self.buttons.items():
                b.setEnabled(True)
                b.setChecked(k == m)
            self.fans.setChecked(custom)
            self.fans.set_accent(BASE_ACCENT.get(base, "standard") if custom else "standard")
            self.lab_title.setText(self.ctl.mode_label())
            self._shown = m
            self._owner_tip()
        except Exception as e:  # noqa: BLE001
            for b in self.buttons.values():
                unavailable(b, str(e))

    def sensors(self, s):
        # RefreshSensors: "CPU: 46°C  Fan: 66%"
        cpu = f": {s.cpu_temp}°C" if s.cpu_temp is not None else ""
        self.lab_cpu.setText(f"CPU{cpu}  Fan: {self.win.fan_text(s.cpu_fan_rpm)}")
        try:   # mode may have changed from a hotkey, asusctl or power-profiles-daemon
            m = self.ctl.mode()
            if m != self._shown or self.lab_title.text() != self.ctl.mode_label():
                self.refresh()
        except Exception:  # noqa: BLE001
            pass

    def set_mode(self, m):
        try:
            self.ctl.set_mode(m)
        except Exception as e:  # noqa: BLE001
            self.win.err("Changing performance mode", e)
        self.refresh()
