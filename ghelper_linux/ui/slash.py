"""Slash window, laid out like G-Helper's Slash form (app/Slash.Designer.cs): Power, Interval, Animations.
Animation and brightness are on the main window, as in G-Helper."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QMessageBox, QVBoxLayout, QWidget

from ..backend import slash as sl
from ..services.matrix import control
from .theme import HeaderBar, Slider, combo, px
from .. import errors

log = logging.getLogger("ghelper")


class SlashWindow(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.mc = control(ctl)
        self.slash = self.mc.slash
        self.setWindowTitle("Slash Lighting")
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.setFixedWidth(px(800))
        root = QVBoxLayout(self)
        root.setContentsMargins(px(15), px(15), px(15), px(15))
        root.setSpacing(0)
        cfg = ctl.cfg
        s = self.slash

        def check(text):
            c = QCheckBox(text)
            c.setFixedHeight(px(42))
            return c

        def block(widgets):
            lay = QVBoxLayout()                     # Padding(21, 5, 11, 5)
            lay.setContentsMargins(px(21), px(5), px(11), px(5))
            lay.setSpacing(0)
            for w in widgets:
                lay.addWidget(w)
            root.addLayout(lay)

        def with_combo(chk, cmb):
            row = QWidget()
            row.setFixedHeight(px(48))
            h = QHBoxLayout(row)
            h.setContentsMargins(0, px(3), 0, px(3))
            h.addWidget(chk)
            h.addStretch(1)
            cmb.setFixedWidth(px(300))
            h.addWidget(cmb)
            return row

        root.addWidget(HeaderBar(None, "Power"))
        self.check_auto = check("Disable on battery")
        self.check_lid = check("Disable on lid close")
        block([self.check_auto, self.check_lid])

        self.slider = Slider(0, 5, 1)
        self.slider.setFixedWidth(px(395))
        self.header_interval = HeaderBar(None, "Interval", self.slider)
        root.addWidget(self.header_interval)
        root.addSpacing(px(16))                     # panelSpacer
        root.addWidget(HeaderBar(None, "Animations"))
        self.check_boot = check("Startup and shutdown animation")
        self.check_sleep = check("Sleep animation")
        self.combo_sleep = combo(px(40))
        self.combo_sleep.addItems(["System Default", "Animation Pattern"])
        self.check_low = check("Low battery alert")
        self.check_level = check("Battery level indicator")
        self.check_dim = check("Dim on low battery")
        self.combo_dim = combo(px(40))
        for lv in sl.DIM_LEVELS:
            self.combo_dim.addItem("Always" if lv == 100 else f"{lv} %")
        self.row_sleep = with_combo(self.check_sleep, self.combo_sleep)
        self.row_dim = with_combo(self.check_dim, self.combo_dim)
        block([self.check_boot, self.row_sleep, self.check_low, self.check_level, self.row_dim])
        root.addStretch(1)

        # hardware-only records: no asusd property, so they need the hidraw node
        hid_only = [self.row_sleep, self.check_level, self.row_dim]
        if s is not None and not s.has_hid():
            for w in hid_only:
                w.hide()
        if s is None:
            return

        self.check_auto.setChecked(bool(cfg.get("matrix_auto")))
        self.check_lid.setChecked(bool(cfg.get("matrix_lid")))
        self.slider.setValue(min(int(cfg.get("matrix_interval", 0)), 5))
        self.visualise_interval()
        dim = int(cfg.get("slash_dim", 20))
        self.combo_dim.setCurrentIndex(max(0, sl.DIM_LEVELS.index(dim)) if dim in sl.DIM_LEVELS else 1)
        self.load_flags()

        self.check_auto.toggled.connect(lambda v: self.option("matrix_auto", v, lambda: s.set_on_battery(not v)))
        self.check_lid.toggled.connect(lambda v: self.option("matrix_lid", v, lambda: s.set_on_lid_closed(not v)))
        self.slider.valueChanged.connect(lambda _v: self.visualise_interval())
        self.slider.sliderReleased.connect(self.commit_interval)
        self.check_boot.toggled.connect(lambda v: self.guard(lambda: s.set_flag(0xA0, v)))
        self.check_sleep.toggled.connect(lambda v: self.guard(lambda: s.set_flag(0xA1, v)))
        self.combo_sleep.activated.connect(self.set_sleep_pattern)
        self.check_low.toggled.connect(lambda v: self.guard(lambda: s.set_flag(0xA2, v)))
        self.check_level.toggled.connect(self.set_battery_level)
        self.check_dim.toggled.connect(self.set_power_saving)
        self.combo_dim.activated.connect(self.set_dim)

    # -------------------------------------------------------------- helpers
    def guard(self, fn):
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - never crash on a USB/D-Bus error
            log.warning("Slash: %s", e)
            QMessageBox.warning(self, "Slash", errors.explain(None, e))

    def option(self, key, value, apply):
        self.ctl.cfg[key] = 1 if value else 0
        self.ctl.save()
        self.guard(apply)

    def visualise_interval(self):
        v = self.slider.value()
        self.header_interval.label.setText("Interval Off" if v == 0 else f"Interval {v}s")

    def commit_interval(self):
        v = self.slider.value()
        if int(self.ctl.cfg.get("matrix_interval", 0)) == v:
            return
        self.ctl.cfg["matrix_interval"] = v
        self.ctl.save()
        self.mc.set_device()

    def load_flags(self):
        s = self.slash
        for chk, region in ((self.check_boot, 0xA0), (self.check_low, 0xA2), (self.check_level, 0xA3),
                            (self.check_dim, 0xA8)):
            try:
                v = s.get_flag(region)
            except Exception as e:  # noqa: BLE001
                log.debug("Slash flag %02X: %s", region, e)
                continue
            if v is not None:
                chk.blockSignals(True)
                chk.setChecked(v)
                chk.blockSignals(False)
        try:
            self.check_sleep.blockSignals(True)
            self.combo_sleep.blockSignals(True)
            rec = s.hid.get_record(0xA1) if s.hid else None
            if rec is not None:
                self.check_sleep.setChecked(rec[8] == 0x01)
                self.combo_sleep.setCurrentIndex(0 if rec[6] == 0 else 1)
            elif s.get_flag(0xA1) is not None:
                self.check_sleep.setChecked(bool(s.get_flag(0xA1)))
        except Exception as e:  # noqa: BLE001
            log.debug("Slash sleep record: %s", e)
        finally:
            self.check_sleep.blockSignals(False)
            self.combo_sleep.blockSignals(False)

    def set_sleep_pattern(self, index):
        def go():
            code = 0 if index == 0 else sl.mode_code(int(self.ctl.cfg.get("matrix_running", 0)))
            self.slash.hid.set_record_byte(0xA1, 6, code)
        self.guard(go)

    def set_battery_level(self, on):
        def go():
            self.slash.hid.set_battery_animation(on)
            self.slash.hid.set_flag(0xA5, on)
        self.guard(go)

    def set_power_saving(self, on):
        def go():
            self.slash.hid.set_power_saving(on, int(self.ctl.cfg.get("slash_dim", 20)))
            self.slash.hid.set_flag(0xA8, on)
        self.guard(go)

    def set_dim(self, index):
        level = sl.DIM_LEVELS[max(0, index)]
        self.ctl.cfg["slash_dim"] = level
        self.ctl.save()
        self.guard(lambda: self.slash.hid.set_power_saving(self.check_dim.isChecked(), level))



