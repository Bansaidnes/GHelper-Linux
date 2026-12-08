"""Slash window, laid out like G-Helper's Slash form (app/Slash.Designer.cs): Power, Interval, Animations.
Animation and brightness are on the main window, as in G-Helper."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QMessageBox, QVBoxLayout, QWidget

from ..backend import asusd
from .theme import HeaderBar, Slider, px, unavailable

# (G-Helper label, asusd properties, inverted)
POWER = [("Disable on battery", ("ShowOnBattery",), True),
         ("Disable on lid close", ("ShowOnLidClosed",), True)]
ANIMATIONS = [("Startup and shutdown animation", ("ShowOnBoot", "ShowOnShutdown"), False),
              ("Sleep animation", ("ShowOnSleep",), False),
              ("Low battery alert", ("ShowBatteryWarning",), False)]


class SlashWindow(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.setWindowTitle("Slash Lighting")
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)  # MinimizeBox/MaximizeBox as in the Designer
        self.setFixedWidth(px(800))
        root = QVBoxLayout(self)
        root.setContentsMargins(px(15), px(15), px(15), px(15))
        root.setSpacing(0)
        ok, why = ctl.slash.available()
        self.checks = []

        def section(items):
            lay = QVBoxLayout()                     # Padding(21, 5, 11, 5), CheckBox 42 high
            lay.setContentsMargins(px(21), px(5), px(11), px(5))
            lay.setSpacing(0)
            for label, props, inv in items:
                c = QCheckBox(label)
                c.setFixedHeight(px(42))
                self.checks.append((c, props, inv))
                lay.addWidget(c)
            root.addLayout(lay)

        root.addWidget(HeaderBar(None, "Power"))
        section(POWER)
        self.interval = Slider(0, 5, 1)
        self.interval.setFixedWidth(px(395))
        root.addWidget(HeaderBar(None, "Interval", self.interval))
        root.addSpacing(px(16))                     # panelSpacer
        root.addWidget(HeaderBar(None, "Animations"))
        section(ANIMATIONS)
        root.addStretch(1)
        if not ok:
            for w in [self.interval] + [c for c, _, _ in self.checks]:
                unavailable(w, why)
            return
        self.load()
        self.interval.sliderReleased.connect(lambda: self._set("Interval", self.interval.value()))
        for c, props, inv in self.checks:
            c.toggled.connect(lambda v, props=props, inv=inv: [self._set(p, (not v) if inv else v) for p in props])

    def load(self):
        s = self.ctl.slash
        try:
            self.interval.setValue(s.get("Interval"))
        except asusd.AsusdError as e:
            unavailable(self.interval, str(e))
        for c, props, inv in self.checks:
            try:
                v = s.get(props[0])
            except asusd.AsusdError:
                c.hide()                            # no backend on this asusd: leave it out
                continue
            c.setChecked((not v) if inv else bool(v))

    def _set(self, prop, v):
        try:
            self.ctl.slash.set(prop, v)
        except asusd.AsusdError as e:
            QMessageBox.warning(self, "Slash", f"{prop}: {e}")
