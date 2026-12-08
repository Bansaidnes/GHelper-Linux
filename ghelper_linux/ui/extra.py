"""Extra window, laid out like G-Helper's Extra form (app/Extra.Designer.cs): Bindings, Backlight, Other.
Only controls with a working Linux backend on this laptop are shown."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QSpinBox, QVBoxLayout,
                               QWidget)

from .. import hotkeys, idle, kwin
from ..backend import asusd, display
from ..backend.sensors import Sensors
from .theme import HeaderBar, Slider, combo, px

log = logging.getLogger("ghelper")
SPEEDS = [("Slow", "Low"), ("Normal", "Med"), ("Fast", "High")]       # G-Helper label, asusd speed
ZONES = [(1, "Keyboard"), (0, "Logo"), (2, "Lightbar"), (3, "Lid")]  # tableBacklight columns, asusd zones
BINDINGS = [("m4", "M4/ROG:"), ("fn_f4", "FN+F4:")]


class SecSpin(QSpinBox):
    """NumericUpDownWithUnit: seconds, 'Off' at 0."""

    def __init__(self):
        super().__init__()
        self.setRange(0, 3600)
        self.setSuffix(" sec")
        self.setSpecialValueText("Off")
        self.setFixedSize(px(139), px(39))
        self.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)


class ExtraWindow(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.setWindowTitle("Extra Settings")
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)  # MinimizeBox/MaximizeBox as in the Designer
        self.setFixedWidth(px(1013))
        root = QVBoxLayout(self)
        root.setContentsMargins(px(15), px(15), px(15), px(15))
        root.setSpacing(0)

        # ---------------- Bindings
        if hotkeys.available()[0]:
            root.addWidget(HeaderBar("icons8-keyboard-32.png", "Bindings"))
            g = QGridLayout()                       # tableBindings: Padding(16, 11, 0, 11)
            g.setContentsMargins(px(16), px(11), px(11), px(11) + px(5))
            g.setHorizontalSpacing(0)
            g.setVerticalSpacing(px(6))
            g.setColumnMinimumWidth(0, px(189))
            bindings = {**hotkeys.DEFAULT_BINDINGS, **ctl.cfg.get("bindings", {})}
            for r, (key, label) in enumerate(BINDINGS):
                c = combo()
                c.setFixedWidth(px(358))
                for k, text in hotkeys.ACTIONS.items():
                    c.addItem(text, k)
                c.setCurrentIndex(max(0, c.findData(bindings.get(key, "none"))))
                c.currentIndexChanged.connect(lambda _i, key=key, c=c: self.set_binding(key, c.currentData()))
                lab = QLabel(label)
                lab.setContentsMargins(px(5), 0, 0, 0)
                g.addWidget(lab, r, 0)
                g.addWidget(c, r, 1)
            g.setColumnStretch(2, 1)
            root.addLayout(g)

        # ---------------- Backlight
        if ctl.aura.path:
            self.slider_brightness = Slider(0, 3, 1)
            self.slider_brightness.setFixedWidth(px(501))
            try:
                self.slider_brightness.setValue(ctl.aura.brightness())
            except asusd.AsusdError:
                pass
            self.slider_brightness.valueChanged.connect(self.set_brightness)
            root.addWidget(HeaderBar("backlight.png", "Backlight", self.slider_brightness))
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
                root.addLayout(g)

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
            root.addLayout(ex)

        # ---------------- Other
        root.addWidget(HeaderBar("icons8-settings-32.png", "Other"))
        lay = QVBoxLayout()                         # panelSettings: Padding(21, 5, 11, 5)
        lay.setContentsMargins(px(21), px(5), px(11), px(5))
        lay.setSpacing(0)

        def check(text, checked, slot, tip=None):
            c = QCheckBox(text)
            c.setFixedHeight(px(42))
            c.setChecked(bool(checked))
            if tip:
                c.setToolTip(tip)
            c.toggled.connect(slot)
            lay.addWidget(c)
            return c

        check("Stop all apps using GPU when switching to Eco", ctl.cfg.get("gpu_stop_apps"),
              lambda v: self.set_cfg("gpu_stop_apps", v),
              "Without asking, close your apps that hold the NVIDIA GPU so Eco can switch")
        check("Keep GPU disabled on USB-C charger in Optimized mode", ctl.cfg.get("gpu_usbc_eco"),
              lambda v: self.set_cfg("gpu_usbc_eco", v),
              "Optimized treats a USB-C charger like battery and keeps the GPU off")
        if ctl.armoury.has("boot_sound"):
            check("Boot Sound", ctl.armoury.get("boot_sound").value, lambda v: self._armoury("boot_sound", int(v)))
        if ctl.armoury.has("panel_overdrive"):
            check("Disable screen overdrive", ctl.cfg.get("no_overdrive"), self.set_no_overdrive)
        check("Keep app window always on top", ctl.cfg.get("topmost"), self.set_topmost)
        check("Auto Toggle Clamshell Mode", display.clamshell(),
              lambda v: self._run("Clamshell mode", lambda: display.set_clamshell(v)),
              "Closing the lid doesn't sleep while an external monitor is connected")
        root.addLayout(lay)
        root.addStretch(1)

    def _err(self, what, e):
        log.warning("%s: %s", what, e)
        QMessageBox.warning(self, "Extra", f"{what} failed:\n{e}")

    def _run(self, what, fn):
        try:
            fn()
        except Exception as e:
            self._err(what, e)

    def _armoury(self, key, v):
        self._run(key, lambda: self.ctl.armoury.set(key, v))

    def set_cfg(self, key, v):
        self.ctl.cfg[key] = bool(v)
        self.ctl.save()

    def set_binding(self, key, action):
        self.ctl.cfg.setdefault("bindings", {})[key] = action
        self.ctl.save()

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

    def set_no_overdrive(self, v):
        self.ctl.cfg["no_overdrive"] = bool(v)
        self.ctl.save()
        if v:
            self._armoury("panel_overdrive", 0)

    def set_topmost(self, v):
        self.ctl.cfg["topmost"] = bool(v)
        self.ctl.save()
        kwin.load(topmost=bool(v))
