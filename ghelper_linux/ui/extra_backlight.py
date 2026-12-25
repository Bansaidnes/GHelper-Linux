"""Extra > Backlight (G-Helper app/Extra.Designer.cs panelBacklight: tableBacklight + panelBacklightExtra,
app/Extra.cs InitBacklight / CheckPower_CheckedChanged): keyboard brightness, power states per zone
(Keyboard / Logo / Lightbar / Lid, rows Awake, Boot/Shutdown, Sleep, Battery), animation speed,
backlight timeout and the ambient light sensor."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QGridLayout, QLabel, QSpinBox, QVBoxLayout, QWidget

from .. import idle
from ..backend import aura_proto as P
from ..backend import leds
from ..backend.aura import lighting
from .theme import HeaderBar, Slider, combo, px

log = logging.getLogger("ghelper")
# tableBacklight columns: (config suffix, title, family flag that shows the column)
ZONES = [("", "Keyboard", None), ("_logo", "Logo", "has_logo"), ("_bar", "Lightbar", "has_lightbar"),
         ("_lid", "Lid", "has_rearglow")]
ROWS = [("awake", "Awake"), ("boot", "Boot/Shutdown"), ("sleep", "Sleep"), ("battery", "Battery")]


def _on(cfg, key):
    v = cfg.get(key, 1)
    return v not in (0, False, "0", "false")


def _on_battery(cfg, key):
    v = cfg.get(key + "_bat", cfg.get(key, -1))    # AppConfig.Get default is -1 (counts as on)
    return v not in (0, False, "0", "false", None)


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
        self.lt = lighting(ctl)
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(0)
        if self.lt.backend is None:
            self.hide()
            return
        try:
            self.lt.migrate_power_cfg()
            self.lt.import_asusd()          # seed power boxes from asusd's LedPower
            fam = self.lt.family
            power = bool(self.lt.supported_power_zones())
        except Exception as e:  # noqa: BLE001 - never break the Extra window
            log.warning("backlight panel: %s", e)
            fam, power = P.Family(), False

        # panelBacklightTitle: icon, "Backlight", brightness slider (0..3)
        self.slider_brightness = Slider(0, max(1, self.lt.max_brightness()), 1)
        self.slider_brightness.setFixedWidth(px(501))
        self.slider_brightness.setValue(self.lt.brightness_level())
        self.slider_brightness.valueChanged.connect(self.set_brightness)
        self.lay.addWidget(HeaderBar("backlight.png", "Backlight", self.slider_brightness))

        # tableBacklight
        self.boxes: dict[str, dict[str, QCheckBox]] = {}
        if power:
            cfg = ctl.cfg
            zones_model = ctl.model.is_backlight_zones
            g = QGridLayout()
            g.setContentsMargins(px(10), px(5), 0, px(5))   # boxes line up with Other's
            g.setHorizontalSpacing(px(10))
            g.setVerticalSpacing(0)
            col = 0
            for suffix, title, flag in ZONES:
                if flag and not getattr(fam, flag):
                    continue
                head = QLabel(title)
                head.setObjectName("title")
                head.setContentsMargins(px(9), px(5), px(7), px(5))
                # keyboard label and battery box only on backlight-zone models (Strix, Z13), not on ARCNM
                head.setVisible(bool(suffix) or (zones_model and not ctl.model.is_arcnm))
                g.addWidget(head, 0, col)
                values = {"awake": _on(cfg, f"keyboard_awake{suffix}"), "boot": _on(cfg, f"keyboard_boot{suffix}"),
                          "sleep": _on(cfg, f"keyboard_sleep{suffix}"),
                          "battery": _on_battery(cfg, f"keyboard_awake{suffix}")}
                boxes = {}
                for r, (key, text) in enumerate(ROWS, start=1):
                    b = QCheckBox(text)
                    b.setChecked(values[key])
                    b.setStyleSheet(f"QCheckBox {{ padding-left: {px(16)}px; }}")
                    b.setFixedHeight(px(43))
                    if key == "battery":
                        b.setVisible(zones_model and (bool(suffix) or not ctl.model.is_arcnm))
                    b.toggled.connect(self.set_power)
                    g.addWidget(b, r, col)
                    boxes[key] = b
                self.boxes[suffix] = boxes
                col += 1
            for c in range(col):
                g.setColumnMinimumWidth(c, px(227))
            g.setColumnStretch(col, 1)
            self.lay.addLayout(g)

        # panelBacklightExtra
        ex = QGridLayout()
        ex.setContentsMargins(px(26), px(11), px(11), px(5))   # same edges as Other's rows
        ex.setHorizontalSpacing(px(10))
        ex.setVerticalSpacing(px(8))
        self.combo_speed = combo()
        self.combo_speed.setFixedWidth(px(309))       # as wide as Other's combos
        for sp, label in P.SPEEDS.items():
            self.combo_speed.addItem(label, sp)
        self.combo_speed.setCurrentIndex(max(0, self.combo_speed.findData(self.lt.speed())))
        self.combo_speed.currentIndexChanged.connect(self.set_speed)
        row = 0
        if not fam.is_white:
            ex.addWidget(QLabel("Animation Speed"), row, 0)
            ex.addWidget(self.combo_speed, row, 1, 1, 2, Qt.AlignRight)
            row += 1
        else:
            self.combo_speed.hide()
        if idle.available()[0]:
            self.spin_ac, self.spin_bat = SecSpin(), SecSpin()
            self.spin_ac.setValue(int(ctl.cfg.get("kbd_timeout_ac", 0)))
            self.spin_bat.setValue(int(ctl.cfg.get("kbd_timeout_battery", 0)))
            self.spin_ac.setToolTip("Backlight Timeout when plugged")
            self.spin_bat.setToolTip("Backlight Timeout when on battery")
            self.spin_ac.valueChanged.connect(lambda v: self.set_timeout("kbd_timeout_ac", v))
            self.spin_bat.valueChanged.connect(lambda v: self.set_timeout("kbd_timeout_battery", v))
            ex.addWidget(QLabel("Timeout when plugged / on battery"), row, 0)
            ex.addWidget(self.spin_ac, row, 1)
            ex.addWidget(self.spin_bat, row, 2)
            row += 1
        if leds.light_sensor():                     # checkAmbient: AmbientLight.IsSupported()
            self.check_ambient = QCheckBox("Ambient light sensor")
            self.check_ambient.setFixedHeight(px(42))
            self.check_ambient.setChecked(bool(ctl.cfg.get("backlight_ambient")))
            self.check_ambient.toggled.connect(self.set_ambient)
            ex.addWidget(self.check_ambient, row, 0, 1, 3)
        ex.setColumnStretch(0, 1)
        self.lay.addLayout(ex)

    # ------------------------------------------------------------------ handlers
    def _on_battery(self) -> bool:
        """The events loop's last reading: a full sensor read (NVML included) per slider tick froze the window."""
        from ..events import events
        try:
            ob = events().on_battery
            if ob is None:
                from ..backend import sensors
                ob = sensors.on_battery()
            return bool(ob)
        except Exception:  # noqa: BLE001
            return False

    def set_power(self, _v=None):
        """CheckPower_CheckedChanged: Boot/Shutdown is one box; battery boxes only on zone models."""
        cfg = self.ctl.cfg
        for suffix, b in self.boxes.items():
            cfg[f"keyboard_awake{suffix}"] = int(b["awake"].isChecked())
            cfg[f"keyboard_boot{suffix}"] = int(b["boot"].isChecked())
            cfg[f"keyboard_sleep{suffix}"] = int(b["sleep"].isChecked())
            cfg[f"keyboard_shutdown{suffix}"] = int(b["boot"].isChecked())
            if self.ctl.model.is_backlight_zones:
                cfg[f"keyboard_awake{suffix}_bat"] = int(b["battery"].isChecked())
        self.ctl.save()

        def go():
            self.lt.apply_power(self._on_battery())
            if self.lt.family.is_old_strix:
                self.lt.apply()
        self._run("Backlight power states", go)

    def set_brightness(self, v):
        """SliderBrightness_ValueChanged: remembered for the current power source."""
        self.ctl.cfg["kbd_brightness_battery" if self._on_battery() else "kbd_brightness_ac"] = int(v)
        self.ctl.save()
        self._run("Keyboard brightness", lambda: self.ctl.set_kbd_brightness(int(v)))

    def visualise_brightness(self, v):
        self.slider_brightness.blockSignals(True)
        self.slider_brightness.setValue(int(v))
        self.slider_brightness.blockSignals(False)

    def set_timeout(self, key, seconds):
        self.ctl.cfg[key] = int(seconds)
        self.ctl.save()
        self.ctl.update_idle(self._on_battery())

    def set_speed(self, _i):
        self.lt.store(aura_speed=int(self.combo_speed.currentData()))
        self._run("Animation speed", self.lt.apply)

    def set_ambient(self, v):
        self.ctl.cfg["backlight_ambient"] = int(bool(v))
        self.ctl.save()
