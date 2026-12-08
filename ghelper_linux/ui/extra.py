"""Extra window (G-Helper app/Extra.Designer.cs): Bindings, Backlight, Other.
Only controls with a working Linux backend on this laptop are shown."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QSlider,
                               QVBoxLayout, QWidget)

from .. import hotkeys, idle
from ..backend import asusd, display
from ..backend.sensors import Sensors
from .theme import tip, title_row

log = logging.getLogger("ghelper")
LEVELS = ["Off", "Low", "Medium", "High"]
POWER_STATES = ["Boot", "Awake", "Sleep", "Shutdown"]
ZONES = {0: "Logo", 1: "Keyboard", 2: "Lightbar", 3: "Lid", 4: "Rear Glow", 5: "Keyboard + Lightbar"}  # asusd PowerZones


def _timeout_label(s: int) -> str:
    return "Off" if s == 0 else (f"{s} s" if s < 60 else f"{s // 60} min")


class ExtraWindow(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.setWindowTitle("Extra Settings")
        self.setFixedWidth(520)
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 8, 14, 12)

        # ---------------- Bindings
        if hotkeys.available()[0]:
            hdr, _ = title_row("icons8-keyboard-32.png", "Bindings")
            root.addWidget(hdr)
            g = QGridLayout()
            bindings = {**hotkeys.DEFAULT_BINDINGS, **ctl.cfg.get("bindings", {})}
            for r, (key, label) in enumerate((("m4", "M4/ROG:"), ("fn_f4", "FN+F4:"), ("fn_f5", "FN+F5:"))):
                c = QComboBox()
                for k, text in hotkeys.ACTIONS.items():
                    c.addItem(text, k)
                c.setCurrentIndex(max(0, c.findData(bindings.get(key, "none"))))
                c.currentIndexChanged.connect(lambda _i, key=key, c=c: self.set_binding(key, c.currentData()))
                g.addWidget(QLabel(label), r, 0)
                g.addWidget(c, r, 1)
            g.setColumnStretch(1, 1)
            root.addLayout(g)
            root.addWidget(tip("Ctrl+Shift+F5 toggles performance mode, Ctrl+Shift+F12 opens G-Helper "
                               "(KDE shortcuts: System Settings → Shortcuts)."))

        # ---------------- Backlight
        if ctl.aura.path:
            hdr, _ = title_row("icons8-color-32.png", "Backlight")
            root.addWidget(hdr)
            try:
                states = ctl.aura.power_states()
            except asusd.AsusdError:
                states = {}
            if states:
                g = QGridLayout()
                for c, name in enumerate(POWER_STATES, start=1):
                    lab = QLabel(name)
                    lab.setAlignment(Qt.AlignCenter)
                    g.addWidget(lab, 0, c)
                for r, (zone, vals) in enumerate(states.items(), start=1):
                    g.addWidget(QLabel(ZONES.get(zone, f"Zone {zone}")), r, 0)
                    for c, on in enumerate(vals, start=1):
                        box = QCheckBox()
                        box.setChecked(on)
                        box.toggled.connect(lambda _v, zone=zone: self.set_power_state(zone))
                        g.addWidget(box, r, c, alignment=Qt.AlignCenter)
                        self.__dict__.setdefault("power_boxes", {}).setdefault(zone, []).append(box)
                g.setColumnStretch(0, 1)
                root.addLayout(g)

            g = QGridLayout()
            for r, (key, label) in enumerate((("kbd_brightness_ac", "Keyboard plugged in"),
                                               ("kbd_brightness_battery", "Keyboard on battery"))):
                s = QSlider(Qt.Horizontal)
                s.setRange(0, 3)
                s.setValue(int(ctl.cfg.get(key, 3)))
                val = QLabel(LEVELS[s.value()])
                val.setFixedWidth(56)
                s.valueChanged.connect(lambda v, key=key, val=val: self.set_kbd(key, v, val))
                g.addWidget(QLabel(label), r, 0)
                g.addWidget(s, r, 1)
                g.addWidget(val, r, 2)
            if idle.available()[0]:
                row = QHBoxLayout()
                for key in ("kbd_timeout_ac", "kbd_timeout_battery"):
                    c = QComboBox()
                    for t in idle.TIMEOUTS:
                        c.addItem(_timeout_label(t), t)
                    c.setCurrentIndex(max(0, c.findData(int(ctl.cfg.get(key, 0)))))
                    c.currentIndexChanged.connect(lambda _i, key=key, c=c: self.set_timeout(key, c.currentData()))
                    row.addWidget(c)
                g.addWidget(QLabel("Timeout plugged / on battery"), 2, 0)
                g.addLayout(row, 2, 1, 1, 2)
            g.setColumnStretch(1, 1)
            root.addLayout(g)

            self.aura_speed = QComboBox()
            self.aura_speed.addItems(asusd.AURA_SPEEDS)
            try:
                self.aura_speed.setCurrentText(ctl.aura.state().speed)
            except asusd.AsusdError:
                pass
            self.aura_speed.currentTextChanged.connect(self.set_speed)
            row = QHBoxLayout()
            row.addWidget(QLabel("Animation Speed"))
            row.addWidget(self.aura_speed, 1)
            root.addLayout(row)

        # ---------------- Other
        hdr, _ = title_row("icons8-settings-32.png", "Other")
        root.addWidget(hdr)
        if ctl.armoury.has("boot_sound"):
            c = QCheckBox("Boot Sound")
            c.setChecked(bool(ctl.armoury.get("boot_sound").value))
            c.toggled.connect(lambda v: self._armoury("boot_sound", int(v)))
            root.addWidget(c)

        c = QCheckBox("Auto Toggle Clamshell Mode")
        c.setToolTip("Closing the lid doesn't sleep while an external monitor is connected")
        c.setChecked(display.clamshell())
        c.toggled.connect(lambda v: self._run("Clamshell mode", lambda: display.set_clamshell(v)))
        root.addWidget(c)

        for key, text, tipText in (
                ("gpu_stop_apps", "Stop all apps using GPU when switching to Eco",
                 "Without asking, close your apps that hold the NVIDIA GPU so Eco can switch"),
                ("gpu_usbc_eco", "Keep GPU disabled on USB-C charger in Optimized mode",
                 "Optimized treats a USB-C charger like battery and keeps the GPU off")):
            c = QCheckBox(text)
            c.setToolTip(tipText)
            c.setChecked(bool(ctl.cfg.get(key)))
            c.toggled.connect(lambda v, key=key: self.set_cfg(key, v))
            root.addWidget(c)

        self.check_auto = QCheckBox("Switch performance mode with power source")
        self.combo_ac, self.combo_bat = QComboBox(), QComboBox()
        for c in (self.combo_ac, self.combo_bat):
            c.addItems(["Silent", "Balanced", "Turbo"])
        try:
            a = ctl.platform.auto_switch()
            self.check_auto.setChecked(a["on_ac"] and a["on_battery"])
            self.combo_ac.setCurrentText(a["ac_mode"].capitalize())
            self.combo_bat.setCurrentText(a["battery_mode"].capitalize())
            for w in (self.check_auto, self.combo_ac, self.combo_bat):
                (w.toggled if isinstance(w, QCheckBox) else w.currentTextChanged).connect(lambda *_: self.set_auto())
            root.addWidget(self.check_auto)
            row = QHBoxLayout()
            row.addWidget(QLabel("Plugged in"))
            row.addWidget(self.combo_ac, 1)
            row.addWidget(QLabel("On battery"))
            row.addWidget(self.combo_bat, 1)
            root.addLayout(row)
        except asusd.AsusdError as e:
            log.warning("auto switch: %s", e)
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
        vals = [b.isChecked() for b in self.power_boxes[zone]]
        self._run("Backlight power states", lambda: self.ctl.aura.set_power_states(zone, vals))

    def set_kbd(self, key, v, val_label):
        val_label.setText(LEVELS[v])
        self.ctl.cfg[key] = v
        self.ctl.save()
        on_bat = Sensors().read().on_battery
        if (key == "kbd_brightness_battery") == on_bat:
            self._run("Keyboard brightness", lambda: self.ctl.aura.set_brightness(v))

    def set_timeout(self, key, seconds):
        self.ctl.cfg[key] = int(seconds)
        self.ctl.save()
        self.ctl.update_idle(Sensors().read().on_battery)

    def set_speed(self, speed):
        def go():
            st = self.ctl.aura.state()
            self.ctl.aura.set(st.mode, st.colour1, st.colour2, speed, st.direction)
        self._run("Animation speed", go)

    def set_auto(self):
        on = self.check_auto.isChecked()
        self._run("Auto switch", lambda: self.ctl.platform.set_auto_switch(
            on, on, self.combo_ac.currentText().lower(), self.combo_bat.currentText().lower()))
