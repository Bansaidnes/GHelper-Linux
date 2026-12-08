"""panelBattery + panelStartup: charge limit slider, one-time full charge, Run on Startup, charge %."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QWidget

from ...backend import asusd
from ..theme import RButton, Slider, px, small_font, title_row, unavailable
from .base import Section, panel


class BatterySection(Section):
    def __init__(self, win):
        super().__init__(win)
        w, lay = panel(px(20), px(15), px(20), 0)                  # Padding(20, 15, 20, 0)
        hdr, self.lab_rate = title_row("icons8-charging-battery-32.png", "Battery Charge Limit")
        self.lab_title = hdr.label
        hdr.setFixedHeight(px(44))                                 # panelBatteryTitle 44 incl. Padding bottom 4
        lay.addWidget(hdr)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, px(4))
        row.setSpacing(px(1))
        stops = self.ctl.model.charge_limits()                     # 40-100, or 60/80/100 models
        self.slider = Slider(stops[0], 100, 5)
        self.btn_full = RButton("100%", secondary=True, radius=2, borderless=True)
        self.btn_full.setFont(small_font())
        self.btn_full.setFixedSize(px(73), px(36))
        self.btn_full.setToolTip("One time charge to 100%")
        self.btn_full.clicked.connect(self.full_charge)
        self.btn_full.enterEvent = lambda _e: self.lab_charge.setText("One time charge to 100%")
        self.btn_full.leaveEvent = lambda _e: self.win.refresh_sensors()
        self.slider.valueChanged.connect(self._title)
        self.slider.sliderReleased.connect(self.set_limit)
        row.addWidget(self.slider, 1)
        row.addWidget(self.btn_full, 0, Qt.AlignVCenter)
        lay.addLayout(row)
        self.lay.addWidget(w)

        # panelStartup: 50 high, Padding(20, 0, 20, 0)
        st = QWidget()
        st.setFixedHeight(px(50))
        row = QHBoxLayout(st)
        row.setContentsMargins(px(20) + px(10), 0, px(20), 0)
        self.check_startup = QCheckBox("Run on Startup")
        self.check_startup.setChecked(win.autostart.enabled())
        self.check_startup.toggled.connect(win.autostart.set_enabled)
        self.lab_charge = QLabel("")
        self.lab_charge.setObjectName("dark")
        self.lab_charge.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(self.check_startup)
        row.addStretch(1)
        row.addWidget(self.lab_charge)
        self.lay.addWidget(st)

    def _title(self, v):
        self.lab_title.setText(f"Battery Charge Limit: {v}%")

    def refresh(self):
        try:
            lim = self.ctl.platform.charge_limit()
        except asusd.AsusdError as e:
            unavailable(self.slider, str(e))
            unavailable(self.btn_full, str(e))
            return
        self.slider.setEnabled(True)
        self.slider.blockSignals(True)
        self.slider.setValue(lim)
        self.slider.blockSignals(False)
        self._title(lim)

    def sensors(self, s):
        rate = ""
        if s.battery_w is not None:
            if s.battery_w > 0.1:
                rate = f"Charging: {round(s.battery_w, 1)}W"
            elif s.battery_w < -0.1:
                rate = f"Discharging: {round(-s.battery_w, 1)}W"
        self.lab_rate.setText(rate)
        if not self.btn_full.underMouse():
            self.lab_charge.setText(f"Charge: {s.battery_pct}%" if s.battery_pct is not None else "")

    def set_limit(self):
        v = round(self.slider.value() / 5) * 5
        try:
            v = self.ctl.set_charge_limit(v)
        except asusd.AsusdError as e:
            self.win.err("Setting charge limit", e)
        self.slider.blockSignals(True)
        self.slider.setValue(v)
        self.slider.blockSignals(False)
        self._title(v)

    def full_charge(self):
        try:
            self.ctl.platform.full_charge_once()
            self.lab_charge.setText("One time charge to 100%")
        except Exception as e:  # noqa: BLE001
            self.win.err("Full charge", e)
