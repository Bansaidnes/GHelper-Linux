"""Main window, laid out like G-Helper's Settings form (app/Settings.Designer.cs):
Performance Mode, GPU Mode, Screen, Laptop Keyboard, Slash, Battery Charge Limit, footer."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QGridLayout, QHBoxLayout, QLabel, QMessageBox,
                               QVBoxLayout, QWidget)

from .. import __version__
from ..backend import asusd, display, gfx
from ..backend.sensors import Sensors, Snapshot
from ..backend.updates import local_bios
from . import theme
from .theme import ColorButton, RButton, Slider, combo, px, small_font, tip, title_row, unavailable

log = logging.getLogger("ghelper")

GPU_TIPS = {  # Strings.resx
    "eco": "Disables dGPU to save battery",
    "standard": "Enables dGPU for standard use",
    "optimized": "Switch to Eco on battery and to Standard when plugged in",
    "ultimate": "Routes laptop screen to dGPU, maximizing FPS",
}
GPU_TITLES = {"eco": "iGPU only", "standard": "iGPU + dGPU", "ultimate": "dGPU exclusive"}
MODE_ACCENT = {"silent": "eco", "balanced": "standard", "turbo": "turbo"}
SLASH_LEVELS = [("Off", 0), ("Dim", 85), ("Medium", 170), ("Bright", 255)]


def _panel(left, top, right, bottom):
    """A docked G-Helper panel (panelX) with its Designer padding, in logical px."""
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(left, top, right, bottom)
    lay.setSpacing(0)
    return w, lay


def _table(cols, margin=2, spacing=4, pad=0):
    """TableLayoutPanel with equal percentage columns; children have Margin(4) -> 2 px each side."""
    g = QGridLayout()
    g.setContentsMargins(pad, 0, pad, 0)
    g.setHorizontalSpacing(spacing)
    g.setVerticalSpacing(0)
    for c in range(cols):
        g.setColumnStretch(c, 1)
    return g


def _cell(widget, left, top, right, bottom):
    """Wrap a control so it keeps its Designer margin inside a table cell."""
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(left, top, right, bottom)
    lay.setSpacing(0)
    lay.addWidget(widget)
    if widget.minimumHeight() == widget.maximumHeight():   # fixed-height control: keep the cell's height
        box.setFixedHeight(widget.minimumHeight() + top + bottom)
    return box


class SettingsWindow(QWidget):
    def __init__(self, ctl, open_fans, open_extra, open_slash, open_updates, quit_app, autostart):
        super().__init__()
        self.ctl = ctl
        self.sensors = Sensors()
        self.autostart = autostart
        self.open_updates = open_updates
        self._on_battery = None
        self.setWindowTitle(f"G-Helper Linux - {local_bios()[0]}")  # Settings.cs: "G-Helper - <model>"
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)  # MinimizeBox/MaximizeBox as in the Designer
        self.setFixedWidth(px(849))                     # ClientSize 849
        root = QVBoxLayout(self)
        root.setContentsMargins(6, 6, 6, 6)             # Padding 11
        root.setSpacing(0)

        # ---------------- panelPerformance: Padding(20)
        w, lay = _panel(px(20), px(20), px(20), px(20))
        hdr, self.lab_cpu = title_row("icons8-gauge-32.png", "Mode")
        self.lab_perf = hdr.label
        self.lab_cpu.setCursor(Qt.PointingHandCursor)
        self.lab_cpu.mousePressEvent = self._toggle_rpm
        lay.addWidget(hdr)
        g = _table(4)
        g.setContentsMargins(px(4), px(4), px(4), px(4))
        self.btn_mode = {
            "silent": RButton("Silent", "icons8-bicycle-48.png", accent="eco", checkable=True, height=px(120)),
            "balanced": RButton("Balanced", "icons8-fiat-500-48.png", accent="standard", checkable=True, height=px(120)),
            "turbo": RButton("Turbo", "icons8-rocket-48.png", accent="turbo", checkable=True, height=px(120)),
        }
        for i, (m, b) in enumerate(self.btn_mode.items()):
            b.clicked.connect(lambda _=False, m=m: self.set_mode(m))
            g.addWidget(b, 0, i)
        fans = RButton("Fans + Power", "icons8-fan-48.png", secondary=True, height=px(120))
        fans.clicked.connect(open_fans)
        g.addWidget(fans, 0, 3)
        lay.addLayout(g)
        root.addWidget(w)

        # ---------------- panelGPU: Padding(20, 20, 20, 0)
        w, lay = _panel(px(20), px(20), px(20), 0)
        hdr, self.lab_gpu = title_row("icons8-video-card-32.png", "GPU Mode")
        self.lab_gpu_title = hdr.label
        lay.addWidget(hdr)
        g = _table(4)
        g.setContentsMargins(px(4), px(4), px(4), px(4))
        self.btn_gpu = {
            "eco": RButton("Eco", "icons8-leaf-48.png", accent="eco", checkable=True, height=px(120)),
            "standard": RButton("Standard", "icons8-spa-flower-48.png", accent="standard", checkable=True,
                                height=px(120)),
            "optimized": RButton("Optimized", "icons8-project-management-48.png", accent="eco", checkable=True,
                                 height=px(120)),
            "ultimate": RButton("Ultimate", "icons8-game-controller-48.png", accent="turbo", checkable=True,
                                height=px(120)),
        }
        for i, (m, b) in enumerate(self.btn_gpu.items()):
            b.clicked.connect(lambda _=False, m=m: self.set_gpu(m))
            b.enterEvent = lambda _e, m=m: self.tip_gpu.setText(GPU_TIPS[m])
            b.leaveEvent = lambda _e: self.tip_gpu.setText("")
            g.addWidget(b, 0, i)
        lay.addLayout(g)
        self.tip_gpu = tip()                            # labelTipGPU 36
        self.tip_gpu.setWordWrap(False)
        self.tip_gpu.setFixedHeight(px(36))
        self.tip_gpu.setContentsMargins(px(4), 0, 0, 0)
        lay.addWidget(self.tip_gpu)
        root.addWidget(w)

        # ---------------- panelScreen: Padding(20, 11, 20, 0)
        w, lay = _panel(px(20), px(11), px(20), 0)
        hdr, self.lab_mid = title_row("icons8-laptop-32.png", "Screen")
        self.lab_screen = hdr.label
        lay.addWidget(hdr)
        g = _table(4)
        g.setContentsMargins(px(4), px(4), px(4), px(4))
        self.btn_auto = RButton("Auto", accent="gray", checkable=True, height=px(72))
        self.btn_low = RButton("60Hz", accent="gray", checkable=True, height=px(72))
        self.btn_high = RButton("240Hz + OD", accent="gray", checkable=True, height=px(72))
        for i, (b, which) in enumerate(((self.btn_auto, "auto"), (self.btn_low, "low"), (self.btn_high, "high"))):
            g.addWidget(b, 0, i)
            b.clicked.connect(lambda _=False, which=which: self.set_screen(which))
            b.enterEvent = lambda _e, which=which: self.tip_screen.setText(self._screen_tip(which))
            b.leaveEvent = lambda _e: self.tip_screen.setText("")
        lay.addLayout(g)
        self.tip_screen = tip()                         # labelTipScreen
        self.tip_screen.setWordWrap(False)
        self.tip_screen.setFixedHeight(px(36))
        self.tip_screen.setContentsMargins(px(4), 0, 0, 0)
        lay.addWidget(self.tip_screen)
        root.addWidget(w)

        # ---------------- panelGamma (Visual Mode): Padding(20, 11, 20, 11)
        w, lay = _panel(px(20), px(11), px(20), px(11))
        hdr, _ = title_row("icons8-brightness-32.png", "Visual Mode")
        lay.addWidget(hdr)
        g = _table(3, pad=px(3))
        self.combo_visual = combo()
        self.combo_visual.addItems(display.VISUAL_MODES)
        self.combo_visual.setToolTip("Vivid: full native OLED gamut\nsRGB: colour-accurate (Plasma colour management)\n"
                                     f"Eyecare: sRGB + warm Night Light ({display.EYECARE_K} K)")
        try:
            self.combo_visual.setCurrentText(display.visual_mode())
        except display.DisplayError:
            pass
        self.combo_visual.currentTextChanged.connect(self.set_visual)
        g.addWidget(_cell(self.combo_visual, px(7), px(8), px(7), px(4)), 0, 0)
        lay.addLayout(g)
        root.addWidget(w)

        # ---------------- panelMatrix (Slash Lighting): Padding(20, 20, 20, 11)
        self.panel_slash, lay = _panel(px(20), px(20), px(20), px(11))
        hdr, _ = title_row("slash-32.png", "Slash Lighting")
        lay.addWidget(hdr)
        g = _table(3, spacing=0, pad=px(3))
        self.combo_slash_level = combo()
        for name, _v in SLASH_LEVELS:
            self.combo_slash_level.addItem(name)
        self.combo_slash = combo()
        self.combo_slash.addItems(asusd.SLASH_MODES)
        btn_slash = RButton("Slash", "icons8-settings-32.png", secondary=True, radius=2, layout="before",
                           height=px(48))
        btn_slash.clicked.connect(open_slash)
        g.addWidget(_cell(self.combo_slash_level, px(7), px(8), px(7), px(4)), 0, 0)
        g.addWidget(_cell(self.combo_slash, px(7), px(8), px(7), px(4)), 0, 1)
        g.addWidget(_cell(btn_slash, px(4), px(4), px(4), px(4)), 0, 2)
        lay.addLayout(g)
        root.addWidget(self.panel_slash)
        ok, why = ctl.slash.available()
        if ok:
            self.combo_slash.currentTextChanged.connect(self.set_slash_mode)
            self.combo_slash_level.currentIndexChanged.connect(self.set_slash_level)
        else:
            self.panel_slash.hide()                     # InitMatrix: no device -> panel hidden

        # ---------------- panelKeyboard: Padding(20, 20, 20, 0)
        w, lay = _panel(px(20), px(20), px(20), 0)
        hdr, _ = title_row("icons8-keyboard-32.png", "Laptop Keyboard")
        lay.addWidget(hdr)
        g = _table(3, spacing=0)
        self.combo_aura = combo()
        self.btn_color = ColorButton("Color")
        self.btn_color.clicked.connect(self.pick_color)
        self.btn_extra = RButton("Extra", "icons8-settings-32.png", secondary=True, radius=2, layout="before",
                                 height=px(48))
        self.btn_extra.clicked.connect(open_extra)
        g.addWidget(_cell(self.combo_aura, px(7), px(7), px(7), px(4)), 0, 0)
        g.addWidget(_cell(self.btn_color, px(4), px(4), px(4), px(4)), 0, 1)
        g.addWidget(_cell(self.btn_extra, px(4), px(4), px(4), px(4)), 0, 2)
        lay.addLayout(g)
        self.lab_backlight = tip()                      # labelBacklight 34
        self.lab_backlight.setFixedHeight(px(34))
        self.lab_backlight.setContentsMargins(px(4), 0, px(4), 0)
        lay.addWidget(self.lab_backlight)
        root.addWidget(w)
        ok, why = ctl.aura.available()
        if ok:
            for m in ctl.aura.supported_modes():
                self.combo_aura.addItem(asusd.AURA_MODES.get(m, f"Mode {m}"), m)
            self.combo_aura.currentIndexChanged.connect(self.set_aura_mode)
        else:
            unavailable(self.combo_aura, why)
            unavailable(self.btn_color, why)

        # ---------------- panelBattery: Padding(20, 15, 20, 0)
        w, lay = _panel(px(20), px(15), px(20), 0)
        hdr, self.lab_battery = title_row("icons8-charging-battery-32.png", "Battery Charge Limit")
        self.lab_battery_title = hdr.label
        hdr.setFixedHeight(px(44))                      # panelBatteryTitle 44 incl. Padding bottom 4
        lay.addWidget(hdr)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, px(4))
        row.setSpacing(px(1))
        self.slider_battery = Slider(40, 100, 5)
        self.btn_full = RButton("100%", secondary=True, radius=2, borderless=True)
        self.btn_full.setFont(small_font())
        self.btn_full.setFixedSize(px(73), px(36))
        self.btn_full.setToolTip("One time charge to 100%")
        self.btn_full.clicked.connect(self.full_charge)
        self.btn_full.enterEvent = lambda _e: self.lab_charge.setText("One time charge to 100%")
        self.btn_full.leaveEvent = lambda _e: self.refresh_sensors()
        self.slider_battery.valueChanged.connect(self._battery_title)
        self.slider_battery.sliderReleased.connect(self.set_battery_limit)
        row.addWidget(self.slider_battery, 1)
        row.addWidget(self.btn_full, 0, Qt.AlignVCenter)
        lay.addLayout(row)
        root.addWidget(w)

        # ---------------- panelStartup: 50 high, Padding(20, 0, 20, 0)
        w = QWidget()
        w.setFixedHeight(px(50))
        row = QHBoxLayout(w)
        row.setContentsMargins(px(20) + px(10), 0, px(20), 0)
        self.check_startup = QCheckBox("Run on Startup")
        self.check_startup.setChecked(autostart.enabled())
        self.check_startup.toggled.connect(autostart.set_enabled)
        self.lab_charge = QLabel("")
        self.lab_charge.setObjectName("dark")
        self.lab_charge.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row.addWidget(self.check_startup)
        row.addStretch(1)
        row.addWidget(self.lab_charge)
        root.addWidget(w)

        # ---------------- panelVersion: MinimumSize 50, Padding(20, 5, 24, 5)
        w = QWidget()
        w.setFixedHeight(px(50))
        row = QHBoxLayout(w)
        row.setContentsMargins(px(20) + px(5), px(5), px(24), px(5))
        self.lab_version = QLabel(f"Version: {__version__}")
        self.lab_version.setObjectName("version")
        self.lab_version.setCursor(Qt.PointingHandCursor)
        self.lab_version.mousePressEvent = lambda _e: self.open_updates()
        row.addWidget(self.lab_version)
        row.addStretch(1)
        root.addWidget(w)

        # ---------------- panelFooter: Padding(20, 10, 20, 20), tableButtons 3 x 33 % + 27 px
        w = QWidget()
        g = QGridLayout(w)
        g.setHorizontalSpacing(px(8))
        for c in range(3):
            g.setColumnStretch(c, 1)
        g.setColumnMinimumWidth(3, px(27) - px(8))
        b_upd = RButton("Updates", "icons8-software-32-white.png", secondary=True, radius=2, layout="before",
                        height=px(48))
        b_upd.clicked.connect(open_updates)
        b_quit = RButton("Quit", "icons8-quit-32.png", secondary=True, radius=2, layout="before", height=px(48))
        b_quit.clicked.connect(quit_app)
        spacer = QWidget()
        spacer.setFixedHeight(px(48))
        g.addWidget(spacer, 0, 0)                      # buttonDonate (not ported)
        g.addWidget(b_upd, 0, 1)
        g.addWidget(b_quit, 0, 2)
        g.setContentsMargins(px(20) + px(4), px(10) + px(5), px(20), px(20) + px(5))  # + button Margin(4, 5)
        root.addWidget(w)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh_sensors)
        self.timer.start(2000)
        self.refresh()

    def _battery_title(self, v):
        self.lab_battery_title.setText(f"Battery Charge Limit: {v}%")

    def _screen_tip(self, which):
        try:
            d = display.internal()
            lo = min(d["rates"]) if d else 60
        except display.DisplayError:
            lo = 60
        return {"auto": f"Sets {lo}Hz to save battery, and back when plugged",
                "low": f"{lo}Hz refresh rate to save battery",
                "high": "Max refresh rate for lower latency"}[which]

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
        # RefreshSensors: "CPU: 46°C  Fan: 66%"
        cpu = f": {s.cpu_temp}°C" if s.cpu_temp is not None else ""
        self.lab_cpu.setText(f"CPU{cpu}  Fan: {self._fan(s.cpu_fan_rpm)}")
        gpu = f": {s.gpu_temp}°C" if s.gpu_temp is not None else ""
        self.lab_gpu.setText(f"GPU{gpu}  Fan: {self._fan(s.gpu_fan_rpm)}")
        battery = ""
        if s.battery_w is not None:
            if s.battery_w > 0.1:
                battery = f"Charging: {round(s.battery_w, 1)}W"
            elif s.battery_w < -0.1:
                battery = f"Discharging: {round(-s.battery_w, 1)}W"
        self.lab_battery.setText(battery)
        if not self.btn_full.underMouse():
            self.lab_charge.setText(f"Charge: {s.battery_pct}%" if s.battery_pct is not None else "")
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
            self.lab_perf.setText(f"Mode: {m.capitalize()}")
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
            real = gfx.mode()
            self.btn_gpu["optimized"].set_accent("eco" if real == "eco" else "standard")
            self.lab_gpu_title.setText(f"GPU Mode: {GPU_TITLES.get(real, GPU_TITLES.get(gm, ''))}".rstrip(": "))
            if action in ("logout", "reboot") and pend:
                self.tip_gpu.setText(f"Switching to {pend.capitalize()}: {action} required")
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
                od = self.ctl.armoury.has("panel_overdrive") and self.ctl.armoury.get("panel_overdrive").value
                self.lab_screen.setText(f"Screen: {d['current']}Hz" + (" + Overdrive" if od else ""))
                self.btn_low.setText(f"{lo}Hz")
                self.btn_high.setText(f"{hi}Hz" + ("" if self.ctl.cfg.get("no_overdrive") else " + OD"))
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
            self._battery_title(lim)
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
                self.ctl.armoury.set("panel_overdrive",
                                    1 if which in ("high", "auto") and not self.ctl.cfg.get("no_overdrive") else 0)
        except Exception as e:
            self._err("Changing refresh rate", e)
        QTimer.singleShot(800, self.refresh)

    def _paint_color(self, rgb, rgb2=None):
        self.btn_color.set_swatch(tuple(rgb), tuple(rgb2) if rgb2 else None)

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
            self.lab_charge.setText("One time charge to 100%")
        except Exception as e:
            self._err("Full charge", e)
