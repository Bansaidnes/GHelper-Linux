"""Main window, laid out like G-Helper's Settings form (app/Settings.Designer.cs):
Performance Mode, GPU Mode, Screen, Laptop Keyboard, Slash, Battery Charge Limit, footer."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QGridLayout, QHBoxLayout, QLabel,
                               QMessageBox, QPushButton, QSlider, QVBoxLayout, QWidget)

from .. import __version__
from ..backend import asusd, display, gfx
from ..backend.sensors import Sensors, Snapshot
from ..backend.updates import local_bios
from . import theme
from .theme import mode_button, tip, title_row, unavailable

log = logging.getLogger("ghelper")

GPU_TIPS = {
    "eco": "Disables dGPU for battery savings",
    "standard": "Enables dGPU for standard use",
    "optimized": "Switch to Eco on battery and to Standard when plugged in",
    "ultimate": "Routes laptop screen to dGPU, maximizing FPS (needs reboot)",
}
MODE_ACCENT = {"silent": "eco", "balanced": "standard", "turbo": "turbo"}
SLASH_LEVELS = [("Off", 0), ("Dim", 85), ("Medium", 170), ("Bright", 255)]


class SettingsWindow(QWidget):
    def __init__(self, ctl, open_fans, open_extra, open_slash, open_updates, quit_app, autostart):
        super().__init__()
        self.ctl = ctl
        self.sensors = Sensors()
        self.autostart = autostart
        self._on_battery = None
        self.setWindowTitle(f"G-Helper Linux {__version__} - {local_bios()[0]}")
        self.setWindowFlag(Qt.WindowStaysOnTopHint, False)
        self.setFixedWidth(460)
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 6, 14, 10)
        root.setSpacing(2)

        # ---------------- Performance Mode
        hdr, self.lab_cpu = title_row("icons8-gauge-32.png", "Performance Mode")
        self.lab_cpu.setCursor(Qt.PointingHandCursor)
        self.lab_cpu.mousePressEvent = self._toggle_rpm
        root.addWidget(hdr)
        g = QGridLayout()
        g.setSpacing(6)
        self.btn_mode = {
            "silent": mode_button("Silent", "icons8-bicycle-48.png", "eco"),
            "balanced": mode_button("Balanced", "icons8-fiat-500-48.png", "standard"),
            "turbo": mode_button("Turbo", "icons8-rocket-48.png", "turbo"),
        }
        for i, (m, b) in enumerate(self.btn_mode.items()):
            b.clicked.connect(lambda _=False, m=m: self.set_mode(m))
            g.addWidget(b, 0, i)
        fans = mode_button("Fans + Power", "icons8-fan-48.png", secondary=True)
        fans.clicked.connect(open_fans)
        g.addWidget(fans, 0, 3)
        root.addLayout(g)

        # ---------------- GPU Mode
        hdr, self.lab_gpu = title_row("icons8-video-card-32.png", "GPU Mode")
        root.addWidget(hdr)
        g = QGridLayout()
        g.setSpacing(6)
        self.btn_gpu = {
            "eco": mode_button("Eco", "icons8-leaf-48.png", "eco"),
            "standard": mode_button("Standard", "icons8-spa-flower-48.png", "standard"),
            "optimized": mode_button("Optimized", "icons8-project-management-48.png", "eco"),
            "ultimate": mode_button("Ultimate", "icons8-game-controller-48.png", "turbo"),
        }
        for i, (m, b) in enumerate(self.btn_gpu.items()):
            b.clicked.connect(lambda _=False, m=m: self.set_gpu(m))
            b.setToolTip(GPU_TIPS[m])
            g.addWidget(b, 0, i)
        root.addLayout(g)
        self.tip_gpu = tip()
        root.addWidget(self.tip_gpu)

        # ---------------- Screen
        hdr, self.lab_mid = title_row("icons8-laptop-32.png", "Screen")
        root.addWidget(hdr)
        g = QGridLayout()
        g.setSpacing(6)
        self.btn_auto = mode_button("Auto", None, "standard")
        self.btn_low = mode_button("60Hz", None, "standard")
        self.btn_high = mode_button("240Hz + OD", None, "standard")
        for i, b in enumerate((self.btn_auto, self.btn_low, self.btn_high)):
            g.addWidget(b, 0, i)
        self.btn_auto.clicked.connect(lambda: self.set_screen("auto"))
        self.btn_low.clicked.connect(lambda: self.set_screen("low"))
        self.btn_high.clicked.connect(lambda: self.set_screen("high"))
        root.addLayout(g)
        row = QHBoxLayout()
        self.combo_visual = QComboBox()
        self.combo_visual.addItems(display.VISUAL_MODES)
        self.combo_visual.setToolTip("Vivid: full native OLED gamut\nsRGB: colour-accurate (Plasma colour management)\n"
                                     f"Eyecare: sRGB + warm Night Light ({display.EYECARE_K} K)")
        try:
            self.combo_visual.setCurrentText(display.visual_mode())
        except display.DisplayError:
            pass
        self.combo_visual.currentTextChanged.connect(self.set_visual)
        row.addWidget(QLabel("Visual Mode"))
        row.addWidget(self.combo_visual, 1)
        root.addLayout(row)
        self.tip_screen = tip()
        root.addWidget(self.tip_screen)

        # ---------------- Laptop Keyboard
        hdr, _ = title_row("icons8-keyboard-32.png", "Laptop Keyboard")
        root.addWidget(hdr)
        row = QHBoxLayout()
        self.combo_aura = QComboBox()
        self.btn_color = QPushButton("  Color  ")
        self.btn_color.clicked.connect(self.pick_color)
        self.btn_extra = QPushButton("Extra")
        self.btn_extra.setObjectName("secondary")
        self.btn_extra.clicked.connect(open_extra)
        row.addWidget(self.combo_aura, 2)
        row.addWidget(self.btn_color, 1)
        row.addWidget(self.btn_extra, 1)
        root.addLayout(row)
        self.lab_backlight = tip()
        root.addWidget(self.lab_backlight)
        ok, why = ctl.aura.available()
        if ok:
            modes = ctl.aura.supported_modes()
            for m in modes:
                self.combo_aura.addItem(asusd.AURA_MODES.get(m, f"Mode {m}"), m)
            self.combo_aura.currentIndexChanged.connect(self.set_aura_mode)
        else:
            unavailable(self.combo_aura, why)
            unavailable(self.btn_color, why)

        # ---------------- Slash
        hdr, _ = title_row("slash-32.png", "Slash Lighting")
        root.addWidget(hdr)
        row = QHBoxLayout()
        self.combo_slash = QComboBox()
        self.combo_slash.addItems(asusd.SLASH_MODES)
        self.combo_slash_level = QComboBox()
        for name, _v in SLASH_LEVELS:
            self.combo_slash_level.addItem(name)
        btn_slash = QPushButton("Settings")
        btn_slash.setObjectName("secondary")
        btn_slash.clicked.connect(open_slash)
        row.addWidget(self.combo_slash, 2)
        row.addWidget(self.combo_slash_level, 1)
        row.addWidget(btn_slash, 1)
        root.addLayout(row)
        ok, why = ctl.slash.available()
        if ok:
            self.combo_slash.currentTextChanged.connect(self.set_slash_mode)
            self.combo_slash_level.currentIndexChanged.connect(self.set_slash_level)
        else:
            for w in (self.combo_slash, self.combo_slash_level, btn_slash):
                unavailable(w, why)

        # ---------------- Battery
        hdr, self.lab_battery = title_row("icons8-charging-battery-32.png", "Battery Charge Limit")
        root.addWidget(hdr)
        row = QHBoxLayout()
        self.slider_battery = QSlider(Qt.Horizontal)
        self.slider_battery.setRange(40, 100)
        self.slider_battery.setSingleStep(5)
        self.slider_battery.setPageStep(5)
        self.slider_battery.setTickInterval(5)
        self.lab_limit = QLabel("")
        self.lab_limit.setFixedWidth(40)
        self.btn_full = theme.small_button("100%")
        self.btn_full.setToolTip("Charge to 100% once, then go back to the limit")
        self.btn_full.clicked.connect(self.full_charge)
        self.slider_battery.valueChanged.connect(lambda v: self.lab_limit.setText(f"{v}%"))
        self.slider_battery.sliderReleased.connect(self.set_battery_limit)
        row.addWidget(self.slider_battery, 1)
        row.addWidget(self.lab_limit)
        row.addWidget(self.btn_full)
        root.addLayout(row)

        # ---------------- Footer
        root.addSpacing(8)
        row = QHBoxLayout()
        self.check_startup = QCheckBox("Run on Startup")
        self.check_startup.setChecked(autostart.enabled())
        self.check_startup.toggled.connect(autostart.set_enabled)
        self.lab_version = tip(f"v{__version__}")
        b_upd = QPushButton("Updates")
        b_upd.setObjectName("secondary")
        b_upd.clicked.connect(open_updates)
        b_quit = QPushButton("Quit")
        b_quit.setObjectName("secondary")
        b_quit.clicked.connect(quit_app)
        row.addWidget(self.check_startup)
        row.addWidget(self.lab_version)
        row.addStretch(1)
        row.addWidget(b_upd)
        row.addWidget(b_quit)
        root.addLayout(row)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_sensors)
        self.timer.start(2000)
        self.refresh()

    # ================================================================ refresh
    def showEvent(self, e):
        self.refresh()
        self.timer.start(2000)
        super().showEvent(e)

    def hideEvent(self, e):
        self.timer.start(10000)  # keep background checks cheap while hidden
        super().hideEvent(e)

    def _toggle_rpm(self, _e):
        self.ctl.cfg["fan_rpm"] = not self.ctl.cfg.get("fan_rpm")
        self.ctl.save()
        self.refresh_sensors()

    def _fan(self, rpm):
        if rpm is None:
            return "-"
        return f"{rpm}RPM" if self.ctl.cfg.get("fan_rpm") else f"{Snapshot.pct(rpm)}%"

    def refresh_sensors(self):
        s = self.sensors.read()
        if self._on_battery is not None and s.on_battery != self._on_battery:
            self.ctl.on_power_change(s.on_battery)
            self.refresh()
        self._on_battery = s.on_battery
        if not self.isVisible():
            return
        cpu = f"{s.cpu_temp}°C" if s.cpu_temp is not None else "-"
        self.lab_cpu.setText(f"CPU: {cpu} Fan: {self._fan(s.cpu_fan_rpm)}")
        gpu = f"{s.gpu_temp}°C " if s.gpu_temp is not None else ""
        self.lab_gpu.setText(f"GPU: {gpu}Fan: {self._fan(s.gpu_fan_rpm)}")
        if s.battery_w is not None:
            if s.battery_w > 0.1:
                self.lab_battery.setText(f"Charging: {s.battery_w:.1f}W")
            elif s.battery_w < -0.1:
                self.lab_battery.setText(f"Discharging: {-s.battery_w:.1f}W")
            else:
                self.lab_battery.setText(f"{s.battery_status} {s.battery_pct}%")
        # mode may have changed from a hotkey/asusctl
        try:
            m = self.ctl.mode()
            if not self.btn_mode[m].isChecked():
                self.refresh()
        except asusd.AsusdError:
            pass

    def refresh(self):
        try:
            m = self.ctl.mode()
            for k, b in self.btn_mode.items():
                b.setChecked(k == m)
        except asusd.AsusdError as e:
            for b in self.btn_mode.values():
                unavailable(b, str(e))
        ok, why = gfx.available()
        if ok:
            gm = self.ctl.gpu_mode()
            sup = gfx.supported() + ["optimized"]
            for k, b in self.btn_gpu.items():
                b.setChecked(k == gm)
                b.setVisible(k in sup)
            action = gfx.pending_action()
            pend = gfx.pending_mode()
            if action in ("logout", "reboot") and pend:
                self.tip_gpu.setText(f"Switching to {pend.capitalize()}: {action} required")
            else:
                self.tip_gpu.setText(GPU_TIPS.get(gm, ""))
        else:
            for b in self.btn_gpu.values():
                unavailable(b, why)
        try:
            d = display.internal()
            if d:
                lo, hi = min(d["rates"]), max(d["rates"])
                self.btn_low.setText(f"{lo}Hz")
                self.btn_high.setText(f"{hi}Hz + OD")
                auto = self.ctl.cfg.get("screen_auto")
                self.btn_auto.setChecked(bool(auto))
                self.btn_low.setChecked(not auto and d["current"] == lo)
                self.btn_high.setChecked(not auto and d["current"] == hi)
                self.tip_screen.setText(
                    f"Auto: {lo}Hz on battery, {hi}Hz plugged in" if auto else f"{d['width']}x{d['height']} @ {d['current']}Hz")
        except display.DisplayError as e:
            for b in (self.btn_auto, self.btn_low, self.btn_high):
                unavailable(b, str(e))
        if self.ctl.aura.path:
            try:
                st = self.ctl.aura.state()
                i = self.combo_aura.findData(st.mode)
                self.combo_aura.blockSignals(True)
                self.combo_aura.setCurrentIndex(max(0, i))
                self.combo_aura.blockSignals(False)
                self._paint_color(st.colour1)
                self.lab_backlight.setText(f"Backlight: {['Off', 'Low', 'Medium', 'High'][st.brightness]}")
            except asusd.AsusdError:
                pass
        if self.ctl.slash.path:
            try:
                self.combo_slash.blockSignals(True)
                self.combo_slash.setCurrentText(self.ctl.slash.mode())
                self.combo_slash.blockSignals(False)
                on, br = self.ctl.slash.get("Enabled"), self.ctl.slash.get("Brightness")
                lvl = 0 if not on else min(range(1, 4), key=lambda i: abs(SLASH_LEVELS[i][1] - br))
                self.combo_slash_level.blockSignals(True)
                self.combo_slash_level.setCurrentIndex(lvl)
                self.combo_slash_level.blockSignals(False)
            except asusd.AsusdError:
                pass
        try:
            lim = self.ctl.platform.charge_limit()
            self.slider_battery.blockSignals(True)
            self.slider_battery.setValue(lim)
            self.slider_battery.blockSignals(False)
            self.lab_limit.setText(f"{lim}%")
        except asusd.AsusdError as e:
            unavailable(self.slider_battery, str(e))
        self.refresh_sensors()

    # ================================================================ actions
    def _err(self, what, e):
        log.warning("%s: %s", what, e)
        QMessageBox.warning(self, "G-Helper Linux", f"{what} failed:\n{e}")

    def set_mode(self, m):
        try:
            self.ctl.set_mode(m)
        except Exception as e:
            self._err("Changing performance mode", e)
        self.refresh()

    def set_gpu(self, m):
        if m == "ultimate" and QMessageBox.question(
                self, "Ultimate mode", "Ultimate routes the screen to the NVIDIA GPU and needs a reboot. Continue?"
        ) != QMessageBox.Yes:
            self.refresh()
            return
        if m in ("eco", "optimized") and not self.stop_gpu_apps(m):
            self.refresh()
            return
        try:
            action = self.ctl.set_gpu_mode(m, bool(self._on_battery))
            if action in ("logout", "reboot"):
                QMessageBox.information(self, "GPU Mode", f"GPU mode change will finish after you {action}.")
        except Exception as e:
            self._err("Changing GPU mode", e)
        self.refresh()

    def stop_gpu_apps(self, m) -> bool:
        """Apps holding the dGPU block Eco (G-Helper: 'Stop GPU applications'). False = user cancelled."""
        if m == "optimized" and self.ctl.optimized_target(bool(self._on_battery)) != "eco":
            return True
        procs = gfx.gpu_processes()
        if not procs:
            return True
        names = ", ".join(sorted({n for _, n in procs}))
        if not self.ctl.cfg.get("gpu_stop_apps") and QMessageBox.question(
                self, "Eco mode", f"These apps are using the NVIDIA GPU and block Eco mode:\n{names}\n\nStop them?"
        ) != QMessageBox.Yes:
            return False
        gfx.stop_gpu_apps()
        return True

    def set_visual(self, name):
        try:
            display.set_visual_mode(name)
        except Exception as e:
            self._err("Changing visual mode", e)

    def set_screen(self, which):
        try:
            self.ctl.set_refresh(which, bool(self._on_battery))
            if self.ctl.armoury.has("panel_overdrive"):
                self.ctl.armoury.set("panel_overdrive", 1 if which in ("high", "auto") else 0)
        except Exception as e:
            self._err("Changing refresh rate", e)
        QTimer.singleShot(800, self.refresh)

    def _paint_color(self, rgb):
        self.btn_color.setStyleSheet(f"border-left: 6px solid rgb{tuple(rgb)};")

    def set_aura_mode(self, _i):
        try:
            st = self.ctl.aura.state()
            self.ctl.aura.set(self.combo_aura.currentData(), st.colour1, st.colour2, st.speed, st.direction)
        except asusd.AsusdError as e:
            self._err("Changing keyboard mode", e)

    def pick_color(self):
        try:
            st = self.ctl.aura.state()
        except asusd.AsusdError as e:
            return self._err("Reading keyboard colour", e)
        c = QColorDialog.getColor(QColor(*st.colour1), self, "Keyboard colour")
        if not c.isValid():
            return
        rgb = (c.red(), c.green(), c.blue())
        try:
            self.ctl.aura.set(st.mode, rgb, st.colour2, st.speed, st.direction)
            self._paint_color(rgb)
        except asusd.AsusdError as e:
            self._err("Changing keyboard colour", e)

    def set_slash_mode(self, name):
        try:
            self.ctl.slash.set_mode(name)
        except asusd.AsusdError as e:
            self._err("Changing Slash animation", e)

    def set_slash_level(self, i):
        try:
            if i == 0:
                self.ctl.slash.set("Enabled", False)
            else:
                self.ctl.slash.set("Enabled", True)
                self.ctl.slash.set("Brightness", SLASH_LEVELS[i][1])
        except asusd.AsusdError as e:
            self._err("Changing Slash brightness", e)

    def set_battery_limit(self):
        v = round(self.slider_battery.value() / 5) * 5
        self.slider_battery.setValue(v)
        try:
            self.ctl.platform.set_charge_limit(v)
        except asusd.AsusdError as e:
            self._err("Setting charge limit", e)

    def full_charge(self):
        try:
            self.ctl.platform.full_charge_once()
            self.lab_battery.setText("Charging to 100% once")
        except Exception as e:
            self._err("Full charge", e)
