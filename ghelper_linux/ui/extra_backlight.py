"""Extra > Backlight: keyboard brightness, per-zone power states (awake/boot/sleep/battery),
animation speed and backlight timeout (G-Helper app/Extra.Designer.cs tableBacklight / panelBacklightExtra)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QGridLayout, QLabel, QSpinBox, QVBoxLayout, QWidget

from .. import idle
from ..backend import asusd
from ..backend.sensors import Sensors
from .theme import HeaderBar, Slider, combo, px

SPEEDS = [("Slow", "Low"), ("Normal", "Med"), ("Fast", "High")]       # G-Helper label, asusd speed
ZONES = [(1, "Keyboard"), (0, "Logo"), (2, "Lightbar"), (3, "Lid")]  # tableBacklight columns, asusd zones


class SecSpin(QSpinBox):
    """NumericUpDownWithUnit: seconds, 'Off' at 0."""

    def __init__(self):
        super().__init__()
        self.setRange(0, 3600)
        self.setSuffix(" sec")
        self.setSpecialValueText("Off")
        self.setFixedSize(px(139), px(39))
        self.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)


class BacklightPanel(QWidget):
    def __init__(self, ctl, run):
        super().__init__()
        self.ctl = ctl
        self._run = run                     # run(what, fn): call fn, show an error dialog on failure
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(0)
        if not ctl.aura.path:
            self.hide()
            return
        if True:
            self.slider_brightness = Slider(0, 3, 1)
            self.slider_brightness.setFixedWidth(px(501))
            try:
                self.slider_brightness.setValue(ctl.aura.brightness())
            except asusd.AsusdError:
                pass
            self.slider_brightness.valueChanged.connect(self.set_brightness)
            self.lay.addWidget(HeaderBar("backlight.png", "Backlight", self.slider_brightness))
            try:
                states = ctl.aura.power_states()
            except asusd.AsusdError:
                states = {}
            self.power_boxes = {}
            if states:
                g = QGridLayout()                   # tableBacklight: zones as columns, Padding(0, 5, 0, 5)
                g.setContentsMargins(0, px(5), 0, px(5))
                g.setHorizontalSpacing(px(10))
                g.setVerticalSpacing(0)
                col = 0
                awake_cfg = ctl.cfg.get("kbd_awake", {})
                battery_cfg = ctl.cfg.get("kbd_battery", {})
                for zone, name in ZONES:
                    if zone not in states:
                        continue
                    boot, awake, sleep, shutdown = states[zone]
                    awake = awake_cfg.get(str(zone), awake)
                    head = QLabel(name)
                    head.setObjectName("title")
                    head.setContentsMargins(px(9), px(5), px(7), px(5))
                    g.addWidget(head, 0, col)
                    boxes = {}
                    for r, (k, text, val) in enumerate((("awake", "Awake", awake),
                                                         ("boot", "Boot/Shutdown", boot or shutdown),
                                                         ("sleep", "Sleep", sleep),
                                                         ("battery", "Battery", battery_cfg.get(str(zone), True))),
                                                        start=1):
                        b = QCheckBox(text)
                        b.setChecked(bool(val))
                        b.setContentsMargins(px(16), px(3), px(7), px(3))
                        b.setStyleSheet(f"QCheckBox {{ padding-left: {px(16)}px; }}")
                        b.setFixedHeight(px(43))
                        b.toggled.connect(lambda _v, zone=zone: self.set_power_state(zone))
                        g.addWidget(b, r, col)
                        boxes[k] = b
                    self.power_boxes[zone] = boxes
                    col += 1
                for c in range(4):
                    g.setColumnMinimumWidth(c, px(227))
                g.setColumnStretch(4, 1)
                self.lay.addLayout(g)

            ex = QGridLayout()                      # panelBacklightExtra
            ex.setContentsMargins(px(16), px(11), px(21), px(5))
            ex.setHorizontalSpacing(px(10))
            ex.setVerticalSpacing(px(8))
            self.combo_speed = combo()
            self.combo_speed.setFixedWidth(px(293))
            for label, sp in SPEEDS:
                self.combo_speed.addItem(label, sp)
            try:
                self.combo_speed.setCurrentIndex(max(0, self.combo_speed.findData(ctl.aura.state().speed)))
            except asusd.AsusdError:
                pass
            self.combo_speed.currentIndexChanged.connect(self.set_speed)
            ex.addWidget(QLabel("Animation Speed"), 0, 0)
            ex.addWidget(self.combo_speed, 0, 1, 1, 2, Qt.AlignRight)
            if idle.available()[0]:
                self.spin_ac, self.spin_bat = SecSpin(), SecSpin()
                self.spin_ac.setValue(int(ctl.cfg.get("kbd_timeout_ac", 0)))
                self.spin_bat.setValue(int(ctl.cfg.get("kbd_timeout_battery", 0)))
                self.spin_ac.setToolTip("Backlight Timeout when plugged")
                self.spin_bat.setToolTip("Backlight Timeout when on battery")
                self.spin_ac.valueChanged.connect(lambda v: self.set_timeout("kbd_timeout_ac", v))
                self.spin_bat.valueChanged.connect(lambda v: self.set_timeout("kbd_timeout_battery", v))
                ex.addWidget(QLabel("Timeout when plugged / on battery"), 1, 0)
                ex.addWidget(self.spin_ac, 1, 1)
                ex.addWidget(self.spin_bat, 1, 2)
            ex.setColumnStretch(0, 1)
            self.lay.addLayout(ex)


    def set_power_state(self, zone):
        b = self.power_boxes[zone]
        self.ctl.cfg.setdefault("kbd_awake", {})[str(zone)] = b["awake"].isChecked()
        self.ctl.cfg.setdefault("kbd_battery", {})[str(zone)] = b["battery"].isChecked()
        self.ctl.save()
        boot = b["boot"].isChecked()
        on_bat = Sensors().read().on_battery
        awake = b["awake"].isChecked() and (b["battery"].isChecked() or not on_bat)
        self._run("Backlight power states",
                  lambda: self.ctl.aura.set_power_states(zone, [boot, awake, b["sleep"].isChecked(), boot]))

    def set_brightness(self, v):
        # one slider like G-Helper; remembered for both power sources
        self.ctl.cfg["kbd_brightness_ac"] = self.ctl.cfg["kbd_brightness_battery"] = v
        self.ctl.save()
        self._run("Keyboard brightness", lambda: self.ctl.aura.set_brightness(v))

    def set_timeout(self, key, seconds):
        self.ctl.cfg[key] = int(seconds)
        self.ctl.save()
        self.ctl.update_idle(Sensors().read().on_battery)

    def set_speed(self, _i):
        speed = self.combo_speed.currentData()

        def go():
            st = self.ctl.aura.state()
            self.ctl.aura.set(st.mode, st.colour1, st.colour2, speed, st.direction)
        self._run("Animation speed", go)
