"""Slash window (G-Helper app/Slash.Designer.cs): animation, interval, power options."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QLabel, QMessageBox, QSlider, QVBoxLayout, QWidget

from ..backend import asusd
from .theme import title_row, unavailable

OPTIONS = [  # (G-Helper label, asusd property)
    ("Startup and shutdown animation", ("ShowOnBoot", "ShowOnShutdown")),
    ("Sleep animation", ("ShowOnSleep",)),
    ("Disable on battery", ("ShowOnBattery",)),       # inverted
    ("Low battery alert", ("ShowBatteryWarning",)),
    ("Disable on lid close", ("ShowOnLidClosed",)),   # inverted
]
INVERTED = {"Disable on battery", "Disable on lid close"}


class SlashWindow(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.setWindowTitle("Slash Lighting")
        self.setFixedWidth(420)
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 8, 14, 12)
        ok, why = ctl.slash.available()
        hdr, _ = title_row("slash-32.png", "Animations")
        root.addWidget(hdr)
        self.combo = QComboBox()
        self.combo.addItems(asusd.SLASH_MODES)
        root.addWidget(self.combo)
        row = QHBoxLayout()
        row.addWidget(QLabel("Interval"))
        self.interval = QSlider(Qt.Horizontal)
        self.interval.setRange(0, 5)
        self.lab_int = QLabel()
        row.addWidget(self.interval, 1)
        row.addWidget(self.lab_int)
        root.addLayout(row)
        hdr, _ = title_row("icons8-charging-battery-32.png", "Power")
        root.addWidget(hdr)
        self.checks = {}
        for label, props in OPTIONS:
            c = QCheckBox(label)
            self.checks[label] = (c, props)
            root.addWidget(c)
        for text in ("Battery level indicator", "Dim on low battery"):
            c = QCheckBox(text)
            unavailable(c, "asusd does not expose this Slash option.")
            root.addWidget(c)
        if not ok:
            for w in [self.combo, self.interval] + [c for c, _ in self.checks.values()]:
                unavailable(w, why)
            return
        self.load()
        self.combo.currentTextChanged.connect(self._mode)
        self.interval.valueChanged.connect(lambda v: self.lab_int.setText(str(v)))
        self.interval.sliderReleased.connect(lambda: self._set("Interval", self.interval.value()))
        for label, (c, props) in self.checks.items():
            c.toggled.connect(lambda v, label=label, props=props: [
                self._set(p, (not v) if label in INVERTED else v) for p in props])

    def load(self):
        s = self.ctl.slash
        try:
            self.combo.setCurrentText(s.mode())
            self.interval.setValue(s.get("Interval"))
            self.lab_int.setText(str(s.get("Interval")))
            for label, (c, props) in self.checks.items():
                try:
                    v = s.get(props[0])
                except asusd.AsusdError:
                    unavailable(c, f"asusd has no {props[0]}")
                    continue
                c.setChecked((not v) if label in INVERTED else v)
        except asusd.AsusdError as e:
            QMessageBox.warning(self, "Slash", str(e))

    def _mode(self, name):
        try:
            self.ctl.slash.set_mode(name)
        except asusd.AsusdError as e:
            QMessageBox.warning(self, "Slash", str(e))

    def _set(self, prop, v):
        try:
            self.ctl.slash.set(prop, v)
        except asusd.AsusdError as e:
            QMessageBox.warning(self, "Slash", f"{prop}: {e}")
