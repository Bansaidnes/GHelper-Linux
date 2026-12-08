"""Extra window (G-Helper app/Extra.Designer.cs): Bindings, Backlight, Other."""
from __future__ import annotations

import logging

from PySide6.QtWidgets import (QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QSlider, QVBoxLayout, QWidget)
from PySide6.QtCore import Qt

from .. import hotkeys
from ..backend import asusd
from .theme import tip, title_row, unavailable

log = logging.getLogger("ghelper")
LEVELS = ["Off", "Low", "Medium", "High"]


class ExtraWindow(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.setWindowTitle("Extra Settings")
        self.setFixedWidth(520)
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 8, 14, 12)

        # ---------------- Bindings
        hdr, _ = title_row("icons8-keyboard-32.png", "Bindings")
        root.addWidget(hdr)
        g = QGridLayout()
        bindings = {**hotkeys.DEFAULT_BINDINGS, **ctl.cfg.get("bindings", {})}
        self.combos = {}
        ok, why = hotkeys.available()
        for r, (key, label) in enumerate((("m4", "M4/ROG:"), ("fn_f4", "FN+F4:"), ("fn_f5", "FN+F5:"))):
            c = QComboBox()
            for k, text in hotkeys.ACTIONS.items():
                c.addItem(text, k)
            c.setCurrentIndex(max(0, c.findData(bindings.get(key, "none"))))
            c.currentIndexChanged.connect(lambda _i, key=key, c=c: self.set_binding(key, c.currentData()))
            if not ok:
                unavailable(c, why)
            g.addWidget(QLabel(label), r, 0)
            g.addWidget(c, r, 1)
            self.combos[key] = c
        for r, label in enumerate(("FN+C:", "FN+V:"), start=3):
            c = QComboBox()
            c.addItem("Fn-Lock" if label == "FN+C:" else "Visual Mode")
            unavailable(c, "This key is handled by the keyboard firmware / has no Linux backend.")
            g.addWidget(QLabel(label), r, 0)
            g.addWidget(c, r, 1)
        root.addLayout(g)
        root.addWidget(tip("Also: Ctrl+Shift+F5 toggles performance mode, Ctrl+Shift+F12 opens G-Helper "
                            "(KDE shortcuts, change them in System Settings → Shortcuts)."))

        # ---------------- Backlight
        hdr, _ = title_row("icons8-color-32.png", "Backlight")
        root.addWidget(hdr)
        g = QGridLayout()
        self.kbd = {}
        for r, (key, label) in enumerate((("kbd_brightness_ac", "Keyboard plugged in"),
                                           ("kbd_brightness_battery", "Keyboard on battery"))):
            s = QSlider(Qt.Horizontal)
            s.setRange(0, 3)
            s.setValue(int(ctl.cfg.get(key, 3)))
            val = QLabel(LEVELS[s.value()])
            s.valueChanged.connect(lambda v, key=key, val=val: self.set_kbd(key, v, val))
            g.addWidget(QLabel(label), r, 0)
            g.addWidget(s, r, 1)
            g.addWidget(val, r, 2)
            if not ctl.aura.path:
                unavailable(s, "No Aura keyboard found")
        timeout = QComboBox()
        timeout.addItems(["Never", "60 s", "120 s", "300 s"])
        unavailable(timeout, "KDE doesn't give apps the idle time on Wayland, and the keyboard firmware has no "
                             "timeout setting on Linux. Plasma dims the keyboard with the screen instead.")
        g.addWidget(QLabel("Timeout plugged / on battery"), 2, 0)
        g.addWidget(timeout, 2, 1)
        root.addLayout(g)
        self.aura_speed = QComboBox()
        self.aura_speed.addItems(asusd.AURA_SPEEDS)
        row = QHBoxLayout()
        row.addWidget(QLabel("Animation Speed"))
        row.addWidget(self.aura_speed, 1)
        root.addLayout(row)
        if ctl.aura.path:
            try:
                self.aura_speed.setCurrentText(ctl.aura.state().speed)
            except asusd.AsusdError:
                pass
            self.aura_speed.currentTextChanged.connect(self.set_speed)
        else:
            unavailable(self.aura_speed, "No Aura keyboard found")

        # ---------------- Other
        hdr, _ = title_row("icons8-settings-32.png", "Other")
        root.addWidget(hdr)
        self.check_boot = QCheckBox("Boot Sound")
        if ctl.armoury.has("boot_sound"):
            self.check_boot.setChecked(bool(ctl.armoury.get("boot_sound").value))
            self.check_boot.toggled.connect(lambda v: self._armoury("boot_sound", int(v)))
        else:
            unavailable(self.check_boot, "No boot sound setting in firmware")
        root.addWidget(self.check_boot)
        self.check_auto = QCheckBox("Switch performance mode with power source")
        self.combo_ac, self.combo_bat = QComboBox(), QComboBox()
        for c in (self.combo_ac, self.combo_bat):
            c.addItems(["Silent", "Balanced", "Turbo"])
        try:
            a = ctl.platform.auto_switch()
            self.check_auto.setChecked(a["on_ac"] and a["on_battery"])
            self.combo_ac.setCurrentText(a["ac_mode"].capitalize())
            self.combo_bat.setCurrentText(a["battery_mode"].capitalize())
        except asusd.AsusdError as e:
            unavailable(self.check_auto, str(e))
        for w in (self.check_auto, self.combo_ac, self.combo_bat):
            (w.toggled if isinstance(w, QCheckBox) else w.currentTextChanged).connect(lambda *_: self.set_auto())
        root.addWidget(self.check_auto)
        row = QHBoxLayout()
        row.addWidget(QLabel("Plugged in"))
        row.addWidget(self.combo_ac, 1)
        row.addWidget(QLabel("On battery"))
        row.addWidget(self.combo_bat, 1)
        root.addLayout(row)
        for text, why in (("Stop all apps using GPU when switching to Eco",
                           "supergfxd refuses the switch while apps use the GPU instead of killing them."),
                          ("Keep GPU disabled on USB-C charger in Optimized mode",
                           "Linux reports USB-C and barrel chargers the same way here."),
                          ("Disable PCIe Link State Management (plugged in)", "Windows-only power setting."),
                          ("Disable networking in Modern Standby", "Windows-only (Modern Standby)."),
                          ("Stop/Start NVIDIA services based on dGPU state",
                           "Linux handles this itself (nvidia-powerd / runtime power management).")):
            c = QCheckBox(text)
            unavailable(c, why)
            root.addWidget(c)
        row = QHBoxLayout()
        lab = QLabel("Asus Services Running: none (Linux)")
        b = QPushButton("Start Services")
        b.setObjectName("secondary")
        unavailable(b, "There are no ASUS Windows services on Linux; asusd and supergfxd are used instead.")
        row.addWidget(lab, 1)
        row.addWidget(b)
        root.addLayout(row)

    def _err(self, what, e):
        log.warning("%s: %s", what, e)
        QMessageBox.warning(self, "Extra", f"{what} failed:\n{e}")

    def _armoury(self, key, v):
        try:
            self.ctl.armoury.set(key, v)
        except asusd.AsusdError as e:
            self._err(key, e)

    def set_binding(self, key, action):
        self.ctl.cfg.setdefault("bindings", {})[key] = action
        self.ctl.save()

    def set_kbd(self, key, v, val_label):
        val_label.setText(LEVELS[v])
        self.ctl.cfg[key] = v
        self.ctl.save()
        try:
            from ..backend.sensors import Sensors
            on_bat = Sensors().read().on_battery
            if (key == "kbd_brightness_battery") == on_bat:
                self.ctl.aura.set_brightness(v)
        except Exception as e:
            self._err("Keyboard brightness", e)

    def set_speed(self, speed):
        try:
            st = self.ctl.aura.state()
            self.ctl.aura.set(st.mode, st.colour1, st.colour2, speed, st.direction)
        except asusd.AsusdError as e:
            self._err("Animation speed", e)

    def set_auto(self):
        on = self.check_auto.isChecked()
        try:
            self.ctl.platform.set_auto_switch(on, on, self.combo_ac.currentText().lower(),
                                              self.combo_bat.currentText().lower())
        except asusd.AsusdError as e:
            self._err("Auto switch", e)
