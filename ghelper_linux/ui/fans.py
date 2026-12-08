"""Fans + Power window, after G-Helper's Fans form (app/Fans.Designer.cs):
CPU | GPU tabs with power and GPU sliders on the left, fan curves per mode on the right."""
from __future__ import annotations

import logging

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QMessageBox,
                               QPushButton, QSlider, QStackedWidget, QVBoxLayout, QWidget)

from .. import config
from ..backend import asusd, nvgpu
from ..controller import CPU_LIMITS
from . import theme
from .theme import tip, title_row, unavailable

log = logging.getLogger("ghelper")
MODES = ["silent", "balanced", "turbo"]
TMIN, TMAX = 0, 110  # chart temperature axis (asusd curves start at 0 °C)


class FanChart(QWidget):
    """8-point fan curve, temperature (x) vs fan % (y); points are draggable like in G-Helper."""
    changed = Signal()

    def __init__(self, title: str, color: str):
        super().__init__()
        self.title, self.color = title, QColor(color)
        self.temps = [30, 40, 50, 60, 70, 80, 90, 100]
        self.pct = [0] * 8
        self.drag = None
        self.clamp = True
        self.setMinimumSize(380, 200)
        self.setMouseTracking(True)

    def set_curve(self, temps, pct):
        self.temps, self.pct = list(temps), list(pct)
        self.update()

    def _area(self) -> QRectF:
        return QRectF(36, 22, self.width() - 48, self.height() - 46)

    def _xy(self, t, p) -> QPointF:
        a = self._area()
        return QPointF(a.left() + (t - TMIN) / (TMAX - TMIN) * a.width(), a.bottom() - p / 100 * a.height())

    def _tp(self, pos) -> tuple[int, int]:
        a = self._area()
        t = TMIN + (pos.x() - a.left()) / a.width() * (TMAX - TMIN)
        p = (a.bottom() - pos.y()) / a.height() * 100
        return round(t), round(p)

    def paintEvent(self, _e):
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        q.fillRect(self.rect(), QColor(theme.CHART_MAIN))
        a = self._area()
        q.setPen(QPen(QColor(theme.CHART_GRID), 1))
        f = QFont()
        f.setPointSize(7)
        q.setFont(f)
        for t in range(TMIN, TMAX + 1, 10):
            x = self._xy(t, 0).x()
            q.drawLine(QPointF(x, a.top()), QPointF(x, a.bottom()))
            q.drawText(QPointF(x - 8, a.bottom() + 14), f"{t}°")
        for p in range(0, 101, 20):
            y = self._xy(TMIN, p).y()
            q.drawLine(QPointF(a.left(), y), QPointF(a.right(), y))
            q.drawText(QPointF(4, y + 4), f"{p}%")
        q.setPen(QColor(theme.FORE_MAIN))
        f.setBold(True)
        f.setPointSize(8)
        q.setFont(f)
        q.drawText(QPointF(a.left(), 15), self.title)
        pts = [self._xy(t, p) for t, p in zip(self.temps, self.pct)]
        q.setPen(QPen(self.color, 2))
        for i in range(7):
            q.drawLine(pts[i], pts[i + 1])
        q.setBrush(self.color)
        for i, pt in enumerate(pts):
            q.drawEllipse(pt, 5 if i != self.drag else 7, 5 if i != self.drag else 7)
        if self.drag is not None:
            q.setPen(QColor(theme.FORE_MAIN))
            pt = pts[self.drag]
            q.drawText(pt + QPointF(8, -8), f"{self.temps[self.drag]}°C, {self.pct[self.drag]}%")

    def mousePressEvent(self, e):
        pts = [self._xy(t, p) for t, p in zip(self.temps, self.pct)]
        d = [(pt - e.position()).manhattanLength() for pt in pts]
        i = min(range(8), key=lambda k: d[k])
        self.drag = i if d[i] < 24 else None
        self.update()

    def mouseMoveEvent(self, e):
        if self.drag is None:
            return
        i = self.drag
        t, p = self._tp(e.position())
        lo_t = self.temps[i - 1] + 1 if i else TMIN
        hi_t = self.temps[i + 1] - 1 if i < 7 else TMAX
        t = max(lo_t, min(hi_t, t))
        if self.clamp:
            p = round(p / 5) * 5
        p = max(0, min(100, p))
        self.temps[i], self.pct[i] = t, p
        # curves must not go down as temperature rises (asusd/firmware rule)
        for k in range(i + 1, 8):
            self.pct[k] = max(self.pct[k], p)
        for k in range(i):
            self.pct[k] = min(self.pct[k], p)
        self.update()

    def mouseReleaseEvent(self, _e):
        if self.drag is not None:
            self.drag = None
            self.update()
            self.changed.emit()


POWER_MODES = [("Best power efficiency", asusd.EPP["power"]), ("Balanced power", asusd.EPP["balance_power"]),
               ("Balanced performance", asusd.EPP["balance_performance"]), ("Best performance", asusd.EPP["performance"])]


class SliderRow(QWidget):
    """G-Helper slider panel: title on the left, value on the right, full-width slider underneath."""
    released = Signal(int)

    def __init__(self, title, unit="W", lo=0, hi=100, step=1, signed=False):
        super().__init__()
        self.unit, self.signed, self.step = unit, signed, step
        self.zero_off = title == "Core Clock Limit"
        lay = QGridLayout(self)
        lay.setContentsMargins(4, 6, 4, 2)
        lay.setVerticalSpacing(2)
        self.lab = QLabel(title)
        self.val = QLabel()
        self.val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.val.setStyleSheet("font-weight: bold;")
        self.s = QSlider(Qt.Horizontal)
        self.s.setRange(lo, hi)
        self.s.setSingleStep(step)
        lay.addWidget(self.lab, 0, 0)
        lay.addWidget(self.val, 0, 1)
        lay.addWidget(self.s, 1, 0, 1, 2)
        self.s.valueChanged.connect(self._show)
        self.s.sliderReleased.connect(lambda: self.released.emit(self.value()))
        self._show(self.s.value())

    def _show(self, v):
        if self.zero_off and v < 300:
            self.val.setText("Off")
            return
        self.val.setText(f"{v:+d} {self.unit}" if self.signed else f"{v} {self.unit}")

    def set(self, v, lo=None, hi=None):
        self.s.blockSignals(True)
        if lo is not None:
            self.s.setRange(lo, hi)
        self.s.setValue(int(v))
        self.s.blockSignals(False)
        self._show(int(v))

    def value(self):
        return self.s.value()


CPU_LABELS = {"ppt_pl1_spl": "CPU Sustained (SPL)", "ppt_pl2_sppt": "CPU Slow (sPPT)", "ppt_fppt": "CPU Fast (fPPT)"}
BOOST_MODES = [("Disabled", 0), ("Enabled", 1)]


class FansWindow(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.setWindowTitle("Fans and Power")
        self.resize(700, 600)
        root = QHBoxLayout(self)
        root.setContentsMargins(10, 8, 10, 10)
        root.setSpacing(12)

        # ================= left: CPU | GPU tabs (G-Helper panelSliders)
        left_w = QWidget()
        left_w.setFixedWidth(270)
        left = QVBoxLayout(left_w)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(2)
        nav = QHBoxLayout()
        self.btn_cpu = theme.mode_button("CPU", None, "standard")
        self.btn_gpu = theme.mode_button("GPU", None, "turbo")
        for b in (self.btn_cpu, self.btn_gpu):
            b.setMinimumHeight(32)
            nav.addWidget(b)
        left.addLayout(nav)
        self.pages = QStackedWidget()
        left.addWidget(self.pages)
        self.btn_cpu.clicked.connect(lambda: self.show_tab(0))
        self.btn_gpu.clicked.connect(lambda: self.show_tab(1))

        # ---- CPU page (panelPower)
        cpu = QWidget()
        cl = QVBoxLayout(cpu)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(2)
        hdr, _ = title_row("icons8-gauge-32.png", "Power Mode")
        cl.addWidget(hdr)
        self.combo_epp = QComboBox()
        for text, val in POWER_MODES:
            self.combo_epp.addItem(text, val)
        self.combo_epp.setToolTip("CPU energy preference (EPP) for this performance mode,\n"
                                  "the Linux counterpart of Windows power modes.")
        self.combo_epp.currentIndexChanged.connect(self.set_epp)
        cl.addWidget(self.combo_epp)
        hdr, _ = title_row("icons8-rocket-48.png", "CPU Boost")
        cl.addWidget(hdr)
        self.combo_boost = QComboBox()
        for text, val in BOOST_MODES:
            self.combo_boost.addItem(text, val)
        self.combo_boost.setToolTip("Intel Turbo Boost for this performance mode")
        self.combo_boost.currentIndexChanged.connect(self.set_boost)
        cl.addWidget(self.combo_boost)
        hdr, _ = title_row("icons8-processor-32.png", "Power Limits")
        cl.addWidget(hdr)
        self.cpu_rows = {}
        for key, _label in CPU_LIMITS:
            r = SliderRow(CPU_LABELS.get(key, key))
            r.released.connect(lambda v, k=key: self.limit_changed(k, v))
            self.cpu_rows[key] = r
            cl.addWidget(r)
        self.check_power = QCheckBox("Apply Power Limits")
        self.check_power.toggled.connect(self.toggle_power)
        cl.addSpacing(6)
        cl.addWidget(self.check_power)
        cl.addStretch(1)
        self.pages.addWidget(cpu)

        # ---- GPU page (panelGPU)
        gpu = QWidget()
        gl = QVBoxLayout(gpu)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.setSpacing(2)
        hdr, _ = title_row("icons8-video-card-32.png", "GPU Settings")
        gl.addWidget(hdr)
        self.row_clk = SliderRow("Core Clock Limit", "MHz", 0, 3135, 15)
        self.row_clk.setToolTip("Maximum GPU core clock (Off = no limit), like nvidia-smi -lgc")
        self.row_clk.released.connect(lambda _v: self.gpu_clock_limit())
        self.row_core = SliderRow("Core Clock Offset", "MHz", -250, 250, 5, signed=True)
        self.row_mem = SliderRow("Memory Clock Offset", "MHz", -250, 250, 50, signed=True)
        self.row_core.released.connect(lambda _v: self.gpu_offsets())
        self.row_mem.released.connect(lambda _v: self.gpu_offsets())
        for r in (self.row_clk, self.row_core, self.row_mem):
            gl.addWidget(r)
        self.gpu_rows = {}
        for key, label, unit in (("nv_tgp", "GPU Power", "W"), ("nv_dynamic_boost", "Dynamic Boost", "W"),
                                 ("nv_temp_target", "Thermal Target", "°C")):
            r = SliderRow(label, unit)
            r.released.connect(lambda v, k=key: self.limit_changed(k, v))
            self.gpu_rows[key] = r
            gl.addWidget(r)
        self.gpu_rows["nv_tgp"].setToolTip(
            "Watts the firmware adds on top of the 80 W base (G-Helper on Windows: 0-75 with this vBIOS).\n"
            "Measured under load: +20 = 90 W, +40 = 124 W, +60 = 143 W, +75 and above = ~164 W (plateau).\n"
            "The Linux minimum (80) is already past Windows G-Helper's maximum.")
        self.lab_vbios = tip()
        gl.addWidget(self.lab_vbios)
        self.check_gpu = QCheckBox("Auto Apply")
        self.check_gpu.setToolTip("Re-apply this profile's GPU clocks every time you switch to it")
        self.check_gpu.toggled.connect(self.toggle_gpu_apply)
        gl.addSpacing(6)
        gl.addWidget(self.check_gpu)
        gl.addStretch(1)
        self.pages.addWidget(gpu)
        root.addWidget(left_w)

        # ================= right: fan curves (G-Helper panelFans)
        right = QVBoxLayout()
        right.setSpacing(6)
        hdr, _ = title_row("icons8-fan-32.png", "Fan Curves")
        self.lab_fans = hdr.findChild(QLabel, "title")
        self.combo_mode = QComboBox()
        self.combo_mode.addItems([m.capitalize() for m in MODES])
        self.combo_mode.setMinimumWidth(130)
        self.combo_mode.currentIndexChanged.connect(self.load_mode)
        hdr.layout().addWidget(self.combo_mode)
        right.addWidget(hdr)
        self.chart_cpu = FanChart("CPU Fan", theme.COLOR_STANDARD)
        self.chart_gpu = FanChart("GPU Fan", theme.COLOR_TURBO)
        for c in (self.chart_cpu, self.chart_gpu):
            c.changed.connect(self.curve_edited)
            right.addWidget(c, 1)
        row = QHBoxLayout()
        b_def = QPushButton("Factory Defaults")
        b_def.setObjectName("secondary")
        b_def.clicked.connect(self.factory_defaults)
        self.check_clamp = QCheckBox("Clamp")
        self.check_clamp.setToolTip("Snap fan speeds to 5% steps")
        self.check_clamp.setChecked(True)
        self.check_clamp.toggled.connect(lambda v: [setattr(c, "clamp", v) for c in (self.chart_cpu, self.chart_gpu)])
        self.check_curve = QCheckBox("Apply Custom Curve")
        self.check_curve.toggled.connect(self.toggle_curve)
        row.addWidget(b_def)
        row.addStretch(1)
        row.addWidget(self.check_clamp)
        row.addWidget(self.check_curve)
        right.addLayout(row)
        root.addLayout(right, 1)
        self.show_tab(0)

        self._gpu_info_loaded = False

    # ------------------------------------------------------------------
    def show_tab(self, i):
        self.pages.setCurrentIndex(i)
        self.btn_cpu.setChecked(i == 0)
        self.btn_gpu.setChecked(i == 1)

    def showEvent(self, e):
        try:
            m = self.ctl.mode()
            self.combo_mode.blockSignals(True)
            self.combo_mode.setCurrentIndex(MODES.index(m))
            self.combo_mode.blockSignals(False)
        except asusd.AsusdError:
            pass
        self.load_mode()
        if not self._gpu_info_loaded:
            self.load_gpu_info()
        super().showEvent(e)

    @property
    def mode(self):
        return MODES[self.combo_mode.currentIndex()]

    def _err(self, what, e):
        log.warning("%s: %s", what, e)
        QMessageBox.warning(self, "Fans and Power", f"{what} failed:\n{e}")

    def load_mode(self, *_):
        mc = config.mode_cfg(self.ctl.cfg, self.mode)
        try:
            curves = {c.fan.upper(): c for c in self.ctl.fans.get(self.mode)}
            if "CPU" in curves:
                self.chart_cpu.set_curve(curves["CPU"].temps, curves["CPU"].percent)
            if "GPU" in curves:
                self.chart_gpu.set_curve(curves["GPU"].temps, curves["GPU"].percent)
            custom = any(c.enabled for c in curves.values())
            self.check_curve.blockSignals(True)
            self.check_curve.setChecked(custom)
            self.check_curve.blockSignals(False)
            self.lab_fans.setText("Fan Curves" if custom else "BIOS Fan Curves")
        except asusd.AsusdError as e:
            for w in (self.chart_cpu, self.chart_gpu, self.check_curve):
                unavailable(w, str(e))
        keys = self.ctl.armoury.keys()
        for key, row in {**self.cpu_rows, **self.gpu_rows}.items():
            if key not in keys:
                row.hide()  # e.g. FPPT: not on this laptop
                continue
            lim = self.ctl.armoury.get(key)
            saved = mc.get("limits", {}).get(key)
            row.set(saved if saved is not None else lim.value, lim.min, lim.max)
            row.setToolTip(f"Range {lim.min}-{lim.max}, default {lim.default}")
        self.check_power.blockSignals(True)
        self.check_power.setChecked(bool(mc.get("auto_apply_power")))
        self.check_power.blockSignals(False)
        self.check_gpu.blockSignals(True)
        self.check_gpu.setChecked(bool(mc.get("auto_apply_gpu")))
        self.check_gpu.blockSignals(False)
        self.row_clk.set(mc.get("gpu_clock_limit", 0))
        boost = mc.get("cpu_boost", 0 if self.ctl.cpu_boost() is False else 1)
        self.combo_boost.blockSignals(True)
        self.combo_boost.setCurrentIndex(max(0, self.combo_boost.findData(int(boost))))
        self.combo_boost.blockSignals(False)
        try:
            self.combo_epp.blockSignals(True)
            self.combo_epp.setCurrentIndex(max(0, self.combo_epp.findData(self.ctl.platform.epp(self.mode))))
            self.combo_epp.blockSignals(False)
        except asusd.AsusdError as e:
            unavailable(self.combo_epp, str(e))
        self.row_core.set(mc.get("gpu_core", 0))
        self.row_mem.set(mc.get("gpu_memory", 0))

    def load_gpu_info(self):
        ok, why = nvgpu.helper_available()
        try:
            info = nvgpu.info()
        except Exception as e:
            for r in (self.row_core, self.row_mem):
                unavailable(r, f"NVIDIA GPU not reachable: {e}")
            return
        self._gpu_info_loaded = True
        core, mem = info.get("core", {}), info.get("memory", {})
        # G-Helper default range is +-250; the driver allows more, keep G-Helper's safe default
        if "min" in core:
            self.row_core.set(self.row_core.value(), max(core["min"], -250), min(core["max"], 250))
        if "min" in mem:
            self.row_mem.set(self.row_mem.value(), max(mem["min"], -500), min(mem["max"], 1500))
        if not ok:
            for r in (self.row_core, self.row_mem, self.row_clk):
                unavailable(r, why)
        try:
            top = nvgpu.max_core_clock()
            self.row_clk.set(self.row_clk.value(), 0, top)
        except Exception:
            pass
        if "power_range" in info:
            lo, hi = info["power_range"]
            self.lab_vbios.setText(f"vBIOS power range {lo}-{hi} W (default {info.get('power_default')} W), "
                                   f"live limit now {info.get('power_enforced')} W. nvidia-powerd sets the live "
                                   f"limit under load (measured ~150-168 W); keep it running.")
            import subprocess
            if subprocess.run(["systemctl", "is-active", "--quiet", "nvidia-powerd"]).returncode:
                self.lab_vbios.setText(f"<span style='color:{theme.COLOR_TURBO}'>nvidia-powerd is not running: the GPU "
                                       f"is held at its {info.get('power_default')} W base. Run: sudo systemctl "
                                       f"reset-failed nvidia-powerd; sudo systemctl start nvidia-powerd</span>")

    # ------------------------------------------------------------------ fan curves
    def _curve(self, chart: FanChart, fan: str, enabled: bool) -> asusd.FanCurve:
        return asusd.FanCurve(fan, chart.temps, asusd.FanCurve.pwm_from_percent(chart.pct), enabled)

    def curve_edited(self):
        if not self.check_curve.isChecked():
            self.check_curve.setChecked(True)  # editing implies using the custom curve
            return
        self.write_curves(True)

    def write_curves(self, enabled: bool):
        try:
            self.ctl.fans.set(self.mode, self._curve(self.chart_cpu, "CPU", enabled))
            self.ctl.fans.set(self.mode, self._curve(self.chart_gpu, "GPU", enabled))
            self.ctl.fans.set_enabled(self.mode, enabled)
        except Exception as e:
            self._err("Applying fan curve", e)

    def toggle_curve(self, on):
        self.write_curves(on)
        self.lab_fans.setText("Fan Curves" if on else "BIOS Fan Curves")

    def factory_defaults(self):
        try:
            self.ctl.fans.reset(self.mode)
            mc = config.mode_cfg(self.ctl.cfg, self.mode)
            mc["limits"] = {}
            mc["auto_apply_power"] = False
            self.ctl.save()
            for key in [k for k, _ in CPU_LIMITS] + list(self.gpu_rows):
                if self.ctl.armoury.has(key):
                    self.ctl.armoury.restore_default(key)
        except Exception as e:
            self._err("Factory defaults", e)
        self.load_mode()

    # ------------------------------------------------------------------ limits
    def limit_changed(self, key, value):
        mc = config.mode_cfg(self.ctl.cfg, self.mode)
        mc.setdefault("limits", {})[key] = int(value)
        if not mc.get("auto_apply_power"):
            mc["auto_apply_power"] = True
            self.check_power.blockSignals(True)
            self.check_power.setChecked(True)
            self.check_power.blockSignals(False)
        self.ctl.save()
        if self.mode == self.ctl.mode():
            try:
                self.ctl.set_limit(key, int(value))
            except asusd.AsusdError as e:
                self._err(f"Setting {key}", e)
            self.check_curve.blockSignals(True)
            self.check_curve.setChecked(True)  # asusd turned the custom curve on for tuning
            self.check_curve.blockSignals(False)
        self.load_gpu_info() if key.startswith("nv_") else None

    def toggle_power(self, on):
        mc = config.mode_cfg(self.ctl.cfg, self.mode)
        mc["auto_apply_power"] = on
        if on:
            for key, row in {**self.cpu_rows, **self.gpu_rows}.items():
                if row.isEnabled():
                    mc.setdefault("limits", {})[key] = row.value()
        self.ctl.save()
        if on and self.mode == self.ctl.mode():
            self.ctl.apply_mode_settings(self.mode)

    # ------------------------------------------------------------------ GPU offsets
    def gpu_offsets(self):
        mc = config.mode_cfg(self.ctl.cfg, self.mode)
        mc["gpu_core"], mc["gpu_memory"] = self.row_core.value(), self.row_mem.value()
        self.ctl.save()
        if self.mode != self.ctl.mode():
            return
        try:
            nvgpu.apply_offsets(mc["gpu_core"], mc["gpu_memory"])
        except Exception as e:
            self._err("Setting GPU clock offsets", e)

    def gpu_clock_limit(self):
        mc = config.mode_cfg(self.ctl.cfg, self.mode)
        v = self.row_clk.value()
        v = 0 if v < 300 else v
        mc["gpu_clock_limit"] = v
        self.ctl.save()
        if self.mode != self.ctl.mode():
            return
        try:
            nvgpu.set_clock_limit(v)
        except Exception as e:
            self._err("Setting GPU clock limit", e)

    def set_boost(self, _i):
        mc = config.mode_cfg(self.ctl.cfg, self.mode)
        mc["cpu_boost"] = int(self.combo_boost.currentData())
        self.ctl.save()
        if self.mode == self.ctl.mode():
            try:
                self.ctl.set_cpu_boost(bool(mc["cpu_boost"]))
            except Exception as e:
                self._err("Setting CPU boost", e)

    def set_epp(self, _i):
        try:
            self.ctl.platform.set_epp(self.mode, self.combo_epp.currentData())
        except asusd.AsusdError as e:
            self._err("Setting power mode", e)

    def toggle_gpu_apply(self, on):
        config.mode_cfg(self.ctl.cfg, self.mode)["auto_apply_gpu"] = on
        self.ctl.save()
