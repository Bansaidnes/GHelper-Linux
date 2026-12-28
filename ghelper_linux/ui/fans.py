"""Fans + Power window, after G-Helper's Fans form (app/Fans.cs, app/Fans.Designer.cs):
CPU | GPU | Advanced tabs with power, GPU and Ryzen sliders on the left; the mode selector (remove,
rename, modes, add) and the fan curves (CPU, GPU, Mid, XG Mobile) of the current mode on the right."""
from __future__ import annotations

import logging

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QHBoxLayout, QLabel, QMessageBox, QStackedWidget,
                               QVBoxLayout, QWidget)

from .. import config
from ..backend import asusd, gfx, nvgpu, power, ryzen, sensors
from ..controller import CPU_LIMITS  # noqa: F401 - kept for callers importing it from here
from . import theme
from .theme import RButton, TrackBar, apply_check, combo, fans_title, px, tip
from .. import errors

log = logging.getLogger("ghelper")
MODES = list(power.BASES)
TMIN, TMAX = 20, 110  # Fans.cs tempMin / tempMax
FAN_INDEX = {"cpu": 0, "gpu": 1, "mid": 2, "xgm": 3}
CHART_TITLES = {"cpu": "CPU Fan Profile", "gpu": "GPU Fan Profile", "mid": "Mid Fan Profile", "xgm": "XG Mobile"}
CHART_COLORS = {"cpu": theme.COLOR_STANDARD, "gpu": theme.COLOR_TURBO, "mid": theme.COLOR_ECO, "xgm": "#FFA500"}
RISKY = ("Undervolting is an experimental and risky feature. If applied values are too low for your hardware, "
         "it can become unstable, shut down or cause data corruption. If you want to try - start from small "
         "values first, click Apply and test what works for you.")


class FanChart(QWidget):
    """8-point fan curve, temperature (x) vs fan % (y); points are draggable like in G-Helper
    (ChartCPU_MouseMove / AdjustAllLevels: neighbours follow, Shift drags the whole curve, the
    'dymin' rule keeps high temperatures from getting too low a speed). Clicking the Y axis switches
    between RPM and % labels."""
    changed = Signal()
    axis_clicked = Signal()
    hint = Signal(bool)

    def __init__(self, fan: str, product: str = "", cfg: dict | None = None):
        super().__init__()
        self.fan = fan
        self.product, self.cfg = product, cfg or {}
        self.title = CHART_TITLES[fan] + ", RPM/°C"
        self.color = QColor(CHART_COLORS[fan])
        self.active = True
        self.rpm = True
        self.temps = [30, 40, 50, 60, 70, 80, 90, 100]
        self.pct = [0] * 8
        self.drag = None
        self.hover = None
        self.clamp = True
        self.setMinimumSize(380, 200)
        self.setMouseTracking(True)

    def set_curve(self, curve: list[int]):
        self.temps, self.pct = list(curve[:8]), list(curve[8:])
        self.update()

    def curve(self) -> list[int]:
        return [int(round(t)) for t in self.temps] + [int(round(p)) for p in self.pct]

    def y_label(self, p: int, unit: str = "") -> str:
        """Fans.ChartYLabel."""
        if p == 0:
            return "OFF"
        if self.rpm:
            i = FAN_INDEX[self.fan]
            lo, hi = sensors.fan_min(self.product, i), sensors.fan_max(self.product, i, self.cfg)
            return f"{int(200 * ((lo * 100 + (hi - lo) * p) // 200))}{unit}"
        return f"{p}%"

    def _area(self) -> QRectF:
        # MS Chart inner plot area: title on top, Y labels left, X labels below
        return QRectF(46, 26, self.width() - 58, self.height() - 26 - 22)

    def _xy(self, t, p) -> QPointF:
        a = self._area()
        t = min(TMAX, max(TMIN, t))
        return QPointF(a.left() + (t - TMIN) / (TMAX - TMIN) * a.width(), a.bottom() - p / 100 * a.height())

    def _tp(self, pos) -> tuple[float, float]:
        a = self._area()
        t = TMIN + (pos.x() - a.left()) / a.width() * (TMAX - TMIN)
        p = (a.bottom() - pos.y()) / a.height() * 100
        return t, p

    def paintEvent(self, _e):
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        q.fillRect(self.rect(), QColor(theme.CHART_MAIN))
        a = self._area()
        axis = QFont("Arial")
        axis.setPixelSize(10)            # Arial 7 pt
        q.setFont(axis)
        grid = QPen(QColor(theme.CHART_GRID), 1)
        fore = QColor(theme.FORE_MAIN)
        for t in range(TMIN, TMAX + 1, 10):
            x = self._xy(t, 0).x()
            q.setPen(grid)
            q.drawLine(QPointF(x, a.top()), QPointF(x, a.bottom()))
            q.setPen(fore)
            q.drawLine(QPointF(x, a.bottom()), QPointF(x, a.bottom() + 3))
            q.drawText(QRectF(x - 15, a.bottom() + 4, 30, 14), Qt.AlignHCenter | Qt.AlignTop, str(t))
        for p in range(0, 101, 10):
            y = self._xy(TMIN, p).y()
            q.setPen(grid)
            q.drawLine(QPointF(a.left(), y), QPointF(a.right(), y))
            q.setPen(fore)
            q.drawLine(QPointF(a.left() - 3, y), QPointF(a.left(), y))
            q.drawText(QRectF(0, y - 7, a.left() - 5, 14), Qt.AlignRight | Qt.AlignVCenter, self.y_label(p))
        tf = theme.ui_font(12)
        q.setFont(tf)
        q.setPen(fore)
        q.drawText(QRectF(0, 4, self.width(), 18), Qt.AlignHCenter | Qt.AlignTop, self.title)
        color = self.color if self.active else QColor("gray")
        pts = [self._xy(t, p) for t, p in zip(self.temps, self.pct)]
        q.setPen(QPen(color, 1.5))
        for i in range(7):
            q.drawLine(pts[i], pts[i + 1])
        q.setPen(Qt.NoPen)
        q.setBrush(color)
        for i, pt in enumerate(pts):
            r = 5.5 if i == self.drag else 4.5   # MarkerSize 10
            q.drawEllipse(pt, r, r)
        shown = self.drag if self.drag is not None else self.hover
        if shown is not None:            # labelTip
            pt = pts[shown]
            text = f"{round(self.temps[shown])}°C, {self.y_label(round(self.pct[shown]), ' RPM')}"
            q.setFont(tf)
            w = q.fontMetrics().horizontalAdvance(text) + 8
            box = QRectF(min(pt.x() + 8, self.width() - w - 2), max(2, pt.y() - 26), w, 20)
            q.fillRect(box, QColor(theme.BUTTON_MAIN))
            q.setPen(fore)
            q.drawText(box, Qt.AlignCenter, text)

    def _nearest(self, pos):
        pts = [self._xy(t, p) for t, p in zip(self.temps, self.pct)]
        d = [(pt - pos).manhattanLength() for pt in pts]
        i = min(range(8), key=lambda k: d[k])
        return i if d[i] < 24 else None

    def mousePressEvent(self, e):
        if e.position().x() < self._area().left():      # Y axis labels: RPM <-> %
            self.axis_clicked.emit()
            return
        self.drag = self._nearest(e.position())
        self.update()

    def leaveEvent(self, _e):
        self.hover = None
        self.hint.emit(False)
        self.update()

    def mouseMoveEvent(self, e):
        if self.drag is None:
            h = self._nearest(e.position())
            if h != self.hover:
                self.hover = h
                self.hint.emit(h is not None)
                self.update()
            return
        i = self.drag
        dx, dy = self._tp(e.position())
        dx = max(TMIN, min(TMAX, dx))
        dy = max(0.0, min(100.0, dy))
        dy = max(dy, (dx - 70) * 1.2)                   # dymin
        if self.clamp:
            dx = max(30 + i * 10, min(30 + i * 10 + 9, dx))
        if QApplication.keyboardModifiers() & Qt.ShiftModifier:
            delta = dy - self.pct[i]
            self.pct = [max(0.0, min(100.0, p + delta)) for p in self.pct]
            self.temps[i] = dx
        else:
            self.temps[i], self.pct[i] = dx, dy
            adjust_levels(self.temps, self.pct, i, dx, dy)
        self.update()

    def mouseReleaseEvent(self, _e):
        if self.drag is not None:
            self.drag = None
            self.temps = [round(t) for t in self.temps]
            self.pct = [round(p) for p in self.pct]
            self.update()
            self.changed.emit()


def adjust_levels(temps: list, pct: list, index: int, x: float, y: float):
    """Fans.AdjustAllLevels: points after a dragged point are raised to it (speed and temperature),
    points before it are lowered."""
    n = len(pct)
    if index < n - 1:
        if y > pct[index + 1]:
            for i in range(index + 1, n):
                if pct[i] >= y:
                    break
                pct[i] = y
        if x > temps[index + 1]:
            for i in range(index + 1, n):
                if temps[i] >= x:
                    break
                temps[i] = x
    if index > 0:
        if y <= int(pct[index - 1]):
            for i in range(index - 1, -1, -1):
                if pct[i] < y:
                    break
                pct[i] = int(y)
        if x < temps[index - 1]:
            for i in range(index - 1, -1, -1):
                if temps[i] <= x:
                    break
                temps[i] = x


EPP_TIP = "CPU energy preference (EPP) for this performance mode,\nthe Linux counterpart of Windows power modes."
POWER_MODES = [("Best power efficiency", asusd.EPP["power"]), ("Balanced power", asusd.EPP["balance_power"]),
               ("Balanced performance", asusd.EPP["balance_performance"]), ("Best performance", asusd.EPP["performance"])]


class InfoIcon(QLabel):
    """A small "i" next to a slider's title: hovering or clicking it shows why the slider is the way it is,
    which a greyed-out slider can't say on its own."""

    def __init__(self, parent):
        super().__init__("i", parent)
        self.setCursor(Qt.PointingHandCursor)
        self.setAlignment(Qt.AlignCenter)
        self.setFixedSize(px(30), px(30))
        self.setFocusPolicy(Qt.StrongFocus)
        self.hide()

    def paintEvent(self, _e):
        """A red ring with an "i" (drawn, so it stays round at any scale)."""
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        color = QColor("#3aaeef" if self.hasFocus() else theme.COLOR_TURBO)
        w = max(2, self.width() // 12)
        p.setPen(QPen(color, w))
        p.drawEllipse(QRectF(w, w, self.width() - 2 * w, self.height() - 2 * w))
        f = QFont(self.font())
        f.setBold(True)
        f.setPixelSize(int(self.height() * 0.6))
        p.setFont(f)
        p.drawText(self.rect(), Qt.AlignCenter, "i")

    def _show_text(self):
        from PySide6.QtWidgets import QToolTip
        QToolTip.showText(self.mapToGlobal(self.rect().bottomLeft()), self.toolTip(), self)

    def enterEvent(self, e):
        self._show_text()
        super().enterEvent(e)

    def mousePressEvent(self, _e):
        self._show_text()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self._show_text()
        else:
            super().keyPressEvent(e)


class SliderRow(QWidget):
    """Fans slider panel (panelX, 124 Designer px): title label at (10,10), bold value right-aligned
    at the right edge, RTrackBar underneath at (6,48)."""
    released = Signal(int)
    moved = Signal(int)

    def __init__(self, title, unit="W", lo=0, hi=100, step=1, signed=False, tick=5, fmt=None):
        super().__init__()
        self.unit, self.signed, self.step, self.fmt = unit, signed, step, fmt
        self.setFixedHeight(px(124))
        self.lab = QLabel(title, self)
        self.lab.move(px(10), px(10))
        self.val = QLabel(self)
        self.val.setObjectName("value")
        self.val.setAlignment(Qt.AlignRight | Qt.AlignTop)
        self.s = TrackBar(lo, hi, step, tick)
        self.s.setParent(self)
        self.s.valueChanged.connect(self._show)
        self.s.valueChanged.connect(self.moved.emit)
        self.s.sliderReleased.connect(lambda: self.released.emit(self.value()))
        self.info = InfoIcon(self)
        self._show(self.s.value())

    def set_info(self, text: str | None):
        """Show the "i" icon with this explanation (None hides it). Blank lines split paragraphs; the tooltip is
        rich text in a fixed-width cell so it wraps instead of running across the screen."""
        import html
        paras = "".join(f"<p>{html.escape(t.strip(), quote=False)}</p>" for t in (text or "").split("\n\n") if t.strip())
        self.info.setToolTip(f"<table width='{px(520)}'><tr><td>{paras}</td></tr></table>" if text else "")
        self.info.setAccessibleName(" ".join((text or "").split()))
        self.info.setVisible(bool(text))
        self._place_info()

    def _place_info(self):
        from PySide6.QtGui import QFontMetrics
        self.lab.adjustSize()
        fm = QFontMetrics(self.lab.font())
        top = self.lab.y() + self.lab.contentsRect().y() + (self.lab.contentsRect().height() - fm.height()) // 2
        cap_mid = top + fm.ascent() - fm.capHeight() / 2
        self.info.move(self.lab.x() + self.lab.width() + px(8), round(cap_mid - self.info.height() / 2))

    def resizeEvent(self, e):
        w = self.width()
        self.val.setGeometry(w - px(10) - px(176), px(10), px(176), px(32) + 4)
        self._place_info()
        self.s.setGeometry(px(6), px(48), w - px(12), px(90))
        super().resizeEvent(e)

    def set_title(self, text):
        self.lab.setText(text)
        self.lab.adjustSize()

    def _show(self, v):
        if self.fmt:
            self.val.setText(self.fmt(v))
        else:
            self.val.setText(f"{v:+d} {self.unit}" if self.signed else f"{v}{self.unit}")

    def set(self, v, lo=None, hi=None):
        self.s.settle.stop()            # a key press still waiting to be saved belongs to the mode shown before
        self.s.blockSignals(True)
        if lo is not None:
            self.s.setRange(lo, hi)
        self.s.setValue(int(v))
        self.s.blockSignals(False)
        self._show(self.s.value())

    def value(self):
        return self.s.value()


BOOST_MODES = [("Disabled", 0), ("Enabled", 1)]


class FansWindow(QWidget):
    applied = Signal()

    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.product = ctl.model.name
        self.setWindowTitle("Fans and Power")
        cpu = power.cpu_name()
        if cpu:                                       # InitCPU
            self.setWindowTitle(f"Fans and Power - {cpu}")
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint | Qt.WindowMaximizeButtonHint)
        self.resize(px(1350), px(1100))               # ClientSize 1350 x 1100
        self.setMinimumHeight(px(2 * 200 + 100))      # Fans.cs: chartCount * 200 + 100
        self.armoury = ctl.armoury_keys()
        self.amd = power.is_amd_cpu()
        self.all_amd = power.is_all_amd(self.armoury, ctl.model)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ================= panelSliders: Dock Left, 530 wide, Padding(10, 0, 0, 0)
        left_w = QWidget()
        left_w.setFixedWidth(px(530))
        left = QVBoxLayout(left_w)
        left.setContentsMargins(px(10), 0, 0, 0)
        left.setSpacing(0)
        nav_w = QWidget()                               # tableNav: Padding(0, 3, 0, 1), buttons Margin(4, 2)
        nav = QHBoxLayout(nav_w)
        nav.setContentsMargins(px(4), px(3) + px(2), px(4), px(1) + px(2))
        nav.setSpacing(px(8))
        self.btn_cpu = RButton("CPU", secondary=True, accent="standard", radius=2, checkable=True, height=px(58))
        self.btn_gpu = RButton("GPU", secondary=True, accent="turbo", radius=2, checkable=True, height=px(58))
        self.btn_adv = RButton("Advanced", secondary=True, accent="gray", radius=2, checkable=True, height=px(58))
        for b in (self.btn_cpu, self.btn_gpu, self.btn_adv):
            nav.addWidget(b)
        left.addWidget(nav_w)
        self.pages = QStackedWidget()
        left.addWidget(self.pages, 1)
        self.btn_cpu.clicked.connect(lambda: self.show_tab(0))
        self.btn_gpu.clicked.connect(lambda: self.show_tab(1))
        self.btn_adv.clicked.connect(lambda: self.show_tab(2))
        self.pages.addWidget(self._build_cpu())
        self.pages.addWidget(self._build_gpu())
        self.pages.addWidget(self._build_advanced())
        root.addWidget(left_w)
        root.addWidget(self._build_fans(), 1)
        # the GPU tab only when the dGPU is active (hidden in Eco mode, matching Windows G-Helper)
        self._update_gpu_tab()
        self.btn_adv.setVisible(self.amd)              # buttonAdvanced.Visible = CpuInfo.IsAMD
        self.show_tab(0)
        self._gpu_info_loaded = False
        self.calib = None
        self._shown_mode = None                       # the mode whose curves/limits are on screen
        self.applied.connect(self.mode_applied)
        self._mode_watch = QTimer(self)               # catches mode changes made elsewhere (asusctl, Fn+F5,
        self._mode_watch.setInterval(1000)            # power-profiles-daemon, AC/battery auto-switch)
        self._mode_watch.timeout.connect(self.check_mode)

    # ================================================================== layout
    def _combo_panel(self, c):
        """panelPowerMode / panelBoost: 64 high, combo 329 wide at (13, 12)."""
        w = QWidget()
        w.setFixedHeight(px(64))
        c.setParent(w)
        c.setGeometry(px(13), px(12), px(329), px(40))
        return w

    def _build_cpu(self) -> QWidget:
        """panelPower: Power Mode, CPU Boost, Power Limits (SPL/PL1, sPPT/PL2, fPPT, CPU), Apply."""
        cpu = QWidget()
        cl = QVBoxLayout(cpu)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        self.combo_epp = combo()
        for text, val in POWER_MODES:
            self.combo_epp.addItem(text, val)
        self.combo_epp.setToolTip(EPP_TIP)
        self.combo_epp.currentIndexChanged.connect(self.set_epp)
        self.epp_widgets = [fans_title("icons8-gauge-32.png", "Power Mode")[0], self._combo_panel(self.combo_epp)]
        self.combo_boost = combo()
        for text, val in BOOST_MODES:
            self.combo_boost.addItem(text, val)
        self.combo_boost.setToolTip(("AMD Core Performance Boost" if self.amd else "Intel Turbo Boost")
                                    + " for this performance mode")
        self.combo_boost.currentIndexChanged.connect(self.set_boost)
        self.boost_widgets = [fans_title("icons8-rocket-32.png", "CPU Boost")[0], self._combo_panel(self.combo_boost)]
        for w in self.epp_widgets + self.boost_widgets:
            cl.addWidget(w)
        self.limits_title = fans_title("icons8-processor-32.png", "Power Limits")[0]
        cl.addWidget(self.limits_title)
        self.cpu_rows: dict[str, SliderRow] = {}
        self.cpu_keys = power.visible_cpu_keys(self.armoury, self.amd, self.all_amd, self.ctl.ryzen_power())
        for key in power.CPU_KEYS:
            r = SliderRow(power.cpu_label(key, self.amd, self.all_amd))
            r.moved.connect(lambda v, k=key: self.cpu_moved(k, v))
            r.released.connect(lambda v, k=key: self.limit_changed(k, v))
            self.cpu_rows[key] = r
            r.setVisible(key in self.cpu_keys)
            cl.addWidget(r)
        box = QWidget()                                 # panelApplyPower: Padding(15)
        bl = QVBoxLayout(box)
        bl.setContentsMargins(px(15), px(15), px(15), px(15))
        self.check_power = apply_check("Apply Power Limits")
        self.check_power.setFixedHeight(px(46))
        self.check_power.toggled.connect(self.toggle_power)
        bl.addWidget(self.check_power)
        cl.addWidget(box)
        self.limits_title.setVisible(bool(self.cpu_keys))   # panelTitleCPU / panelApplyPower
        box.setVisible(bool(self.cpu_keys))
        if self.ctl.ryzen_power() and self.cpu_keys:
            self.check_power.setToolTip("Sets the CPU's power limits directly, since this model's firmware doesn't offer them (uses ryzenadj)")
        cl.addStretch(1)
        return cpu

    def _build_gpu(self) -> QWidget:
        """panelGPU: Core Clock Limit, Core / Memory Clock Offset, GPU Power, Dynamic Boost, Thermal Target."""
        gpu = QWidget()
        gl = QVBoxLayout(gpu)
        gl.setContentsMargins(0, 0, 0, px(18))         # Padding(0, 0, 0, 18)
        gl.setSpacing(0)
        hdr, self.lab_gpu = fans_title("icons8-video-card-32.png", "GPU Settings")
        gl.addWidget(hdr)
        self.row_clk = SliderRow("Core Clock Limit", "MHz", 0, 3135, 15, tick=50,
                                 fmt=lambda v: "Default" if v < 300 else f"{v} MHz")
        self.row_clk.setToolTip("Caps the NVIDIA GPU's core clock: cooler and quieter, a little slower. Default = no limit")
        self.row_clk.released.connect(lambda _v: self.gpu_clock_limit())
        self.row_core = SliderRow("Core Clock Offset", "MHz", -250, 250, 5, tick=50, fmt=lambda v: f"{v} MHz")
        self.row_mem = SliderRow("Memory Clock Offset", "MHz", -500, 1500, 50, tick=50, fmt=lambda v: f"{v} MHz")
        self.row_core.released.connect(lambda _v: self.gpu_offsets())
        self.row_mem.released.connect(lambda _v: self.gpu_offsets())
        for r in (self.row_clk, self.row_core, self.row_mem):
            r.setVisible(nvgpu.gpu_present())
            gl.addWidget(r)
        self.base_tgp = None
        self.gpu_max_w = None                          # the GPU's own power maximum, once the driver reports it
        if power.BASE_TGP in self.armoury:
            try:
                self.base_tgp = self.ctl.armoury.get(power.BASE_TGP).value or None
            except Exception:  # noqa: BLE001
                self.base_tgp = None
        self.gpu_rows: dict[str, SliderRow] = {}
        for key, label, unit in (("nv_tgp", "GPU Power", "W"), ("nv_dynamic_boost", "Dynamic Boost", "W"),
                                 ("nv_temp_target", "Thermal Target", "°C")):
            fmt = self._tgp_fmt if key == "nv_tgp" else power.boost_text if key == "nv_dynamic_boost" else None
            r = SliderRow(label, unit, fmt=fmt)
            r.released.connect(lambda v, k=key: self.limit_changed(k, v))
            r.setVisible(power.resolve(key, self.armoury) is not None)
            self.gpu_rows[key] = r
            gl.addWidget(r)
        self.lab_vbios = tip()
        self.lab_vbios.setContentsMargins(px(10), px(10), px(10), 0)
        gl.addWidget(self.lab_vbios)
        # nvidia-powerd down (asusd restarts it on every GPU write; too many restarts and systemd gives up):
        # one button that asks for the admin password through polkit and brings it back
        row = QHBoxLayout()
        row.setContentsMargins(px(10), px(8), px(10), 0)
        self.btn_powerd = RButton("Start nvidia-powerd", secondary=True, radius=2, height=px(48))
        self.btn_powerd.setToolTip("Starts NVIDIA's power service, which Dynamic Boost and the GPU power limits "
                                   "need. Asks for your password")
        self.btn_powerd.clicked.connect(self.start_powerd)
        self.btn_powerd.hide()
        row.addWidget(self.btn_powerd)
        row.addStretch(1)
        gl.addLayout(row)
        gl.addStretch(1)
        return gpu

    # ------------------------------------------------------------------ nvidia-powerd
    def start_powerd(self):
        from PySide6.QtCore import QProcess
        if getattr(self, "_powerd_proc", None):
            return
        self.btn_powerd.setEnabled(False)
        self.btn_powerd.setText("Waiting for password...")
        proc = QProcess(self)
        proc.finished.connect(lambda code, _st: self._powerd_done(code, proc))
        proc.errorOccurred.connect(lambda _e: self._powerd_done(-1, proc))
        self._powerd_proc = proc
        proc.start("pkexec", nvgpu.powerd_start_cmd())

    def _powerd_done(self, code, proc):
        if getattr(self, "_powerd_proc", None) is not proc:
            return
        self._powerd_proc = None
        err = bytes(proc.readAllStandardError()).decode(errors="replace").strip()
        self.btn_powerd.setEnabled(True)
        self.btn_powerd.setText("Start nvidia-powerd")
        if code in (126, 127) and not err:          # pkexec: dialog dismissed / not authorised
            return
        if code != 0 or not nvgpu.powerd_running():
            self._err("Starting nvidia-powerd", err or f"exit code {code}")
        self.load_gpu_info()

    def _tgp_args(self):
        r = self.gpu_rows.get("nv_tgp")
        b = self.gpu_rows.get("nv_dynamic_boost")
        boost = b.s.maximum() if b and not b.isHidden() else None
        return (self.base_tgp, r.s.minimum() if r else 0, power.tgp_cap(self.gpu_max_w, boost),
                self.ctl.model.has(*power.TGP_ADDED_MODELS))

    def _tgp_fmt(self, v):
        return power.tgp_text(v, *self._tgp_args())

    def _tgp_tooltip(self):
        r = self.gpu_rows.get("nv_tgp")
        base, lo, cap, added = self._tgp_args()
        if not r or not base:
            return
        if power.tgp_pinned(base, lo, cap, added):
            r.s.setEnabled(False)
            r.setToolTip("")
            if self.ctl.raw_tgp() == "locked" and power.lockdown_by_eac():
                why = ("Your GPU wattage is locked down by the EAC (anti-cheat) kernel, so the GPU always runs at "
                       "full power. To change it, boot the regular CachyOS kernel.")
            elif self.ctl.raw_tgp() == "unavailable":
                err = getattr(self.ctl, "raw_tgp_error", "")
                why = ("Your kernel allows changing GPU Power, but the app's system files are out of date. Accept "
                       "the system-files update when the app offers it, then restart the app."
                       if err.startswith("Root helper for G-Helper Linux") or "unknown" in err.lower() else
                       f"GPU Power couldn't be unlocked: {err or 'the root helper failed'}.")
            elif self.ctl.raw_tgp() == "locked":
                why = ("Your GPU wattage is locked down by the kernel's lockdown mode, so the GPU always runs at "
                       "full power. To change it, boot a kernel without lockdown.")
            else:
                why = "Linux can't lower GPU power on this laptop, even its lowest setting runs the GPU at full power."
            r.set_info(f"{why}\n\nTo use less power now, lower Core Clock Limit.")
        else:
            r.s.setEnabled(True)
            r.set_info(None)
            r.setToolTip(f"How much power the NVIDIA GPU can use: its {base} W base plus this setting, "
                         f"up to {self._tgp_fmt(r.s.maximum())}.")

    def _build_advanced(self) -> QWidget:
        """panelAdvanced: Temp Limit, Undervolting (CPU, iGPU), risk note, Apply, Auto Apply (AMD only)."""
        adv = QWidget()
        al = QVBoxLayout(adv)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(0)
        self.adv_ok = ryzen.available()
        if not self.adv_ok:                              # panelDownload: PawnIO -> ryzenadj on Linux
            t = tip("Temperature limit and undervolting need ryzenadj (install it from your distribution, "
                    "e.g. the 'ryzenadj' package) and the G-Helper Linux root helper (install.sh).")
            t.setContentsMargins(px(20), px(20), px(20), px(20))
            al.addWidget(t)
            al.addStretch(1)
            return adv
        rng = ryzen.ranges(self.ctl.cfg)
        al.addWidget(fans_title("icons8-temperature-32.png", "Temp Limit")[0])
        lo, hi = rng["cpu_temp"]
        self.row_temp = SliderRow("CPU Temp Limit", "°C", lo, hi, 1,
                                  fmt=lambda v, hi=hi: "Default" if v >= hi else f"{v}°C")
        self.row_temp.moved.connect(self.advanced_scroll)
        al.addWidget(self.row_temp)
        self.uv_title = fans_title("icons8-voltage-32.png", "Undervolting")[0]
        al.addWidget(self.uv_title)
        self.row_uv = SliderRow("CPU", "", *rng["cpu_uv"], 1, fmt=str)
        self.row_uv_igpu = SliderRow("iGPU", "", *rng["igpu_uv"], 1, fmt=str)
        for r in (self.row_uv, self.row_uv_igpu):
            r.moved.connect(self.advanced_scroll)
            al.addWidget(r)
        self.lab_risky = tip(RISKY)
        self.lab_risky.setContentsMargins(px(10), px(10), px(10), px(5))
        al.addWidget(self.lab_risky)
        uv = ryzen.supports_uv()
        for w in (self.uv_title, self.row_uv, self.lab_risky):
            w.setVisible(uv)
        self.row_uv_igpu.setVisible(ryzen.supports_uv_igpu())
        box = QWidget()                                 # panelAdvancedApply: Padding(15)
        bl = QVBoxLayout(box)
        bl.setContentsMargins(px(15), px(15), px(15), px(15))
        b = RButton("Apply", secondary=True, radius=2, height=px(50))
        b.clicked.connect(self.apply_advanced)
        bl.addWidget(b)
        al.addWidget(box)
        box2 = QWidget()                                # panelAdvancedAlways: Padding(16, 0, 16, 15)
        b2 = QVBoxLayout(box2)
        b2.setContentsMargins(px(16), 0, px(16), px(15))
        self.check_uv = apply_check("Auto Apply")
        self.check_uv.setFixedHeight(px(46))
        self.check_uv.toggled.connect(self.toggle_uv)
        b2.addWidget(self.check_uv)
        al.addWidget(box2)
        al.addStretch(1)
        return adv

    def _build_fans(self) -> QWidget:
        """panelFans: title with the mode table, fan charts, Factory Defaults / Calibrate / Apply."""
        fans_w = QWidget()
        right = QVBoxLayout(fans_w)
        right.setContentsMargins(0, 0, px(10), 0)       # Padding(0, 0, 10, 0)
        right.setSpacing(0)
        title = QWidget()                               # panelTitleFans 66: picture (18,18), label (53,17)
        title.setFixedHeight(px(66))
        tl = QHBoxLayout(title)
        tl.setContentsMargins(px(18), 0, px(4), 0)
        tl.setSpacing(px(3))
        tl.addWidget(theme.Picture("icons8-fan-32.png"), 0, Qt.AlignVCenter)
        self.lab_fans = QLabel("BIOS Fan Curves")
        self.lab_fans.setObjectName("title")
        tl.addWidget(self.lab_fans, 0, Qt.AlignVCenter)
        tl.addStretch(1)
        # tableLayoutModes: remove 60 | rename 60 | combo | add 60, buttons 54 x 46
        self.btn_remove = RButton("", "icons8-remove-64.png", secondary=True, radius=2, layout="before", height=px(46))
        self.btn_rename = RButton("", "icons8-edit-32.png", secondary=True, radius=2, layout="before", height=px(46))
        self.btn_add = RButton("", "icons8-add-64.png", secondary=True, radius=2, layout="before", height=px(46))
        for b, t in ((self.btn_remove, "Remove this custom mode"), (self.btn_rename, "Rename this custom mode"),
                     (self.btn_add, "Add a custom mode based on the current one")):
            b.setFixedWidth(px(54))
            b.setToolTip(t)
        self.btn_remove.clicked.connect(self.remove_mode)
        self.btn_rename.clicked.connect(self.rename_toggle)
        self.btn_add.clicked.connect(self.add_mode)
        self.combo_mode = combo()                       # comboModes 290 wide
        self.combo_mode.setFixedWidth(px(290))
        self.combo_mode.activated.connect(self.mode_selected)
        tl.addWidget(self.btn_remove, 0, Qt.AlignVCenter)
        tl.addWidget(self.btn_rename, 0, Qt.AlignVCenter)
        tl.addWidget(self.combo_mode, 0, Qt.AlignVCenter)
        tl.addWidget(self.btn_add, 0, Qt.AlignVCenter)
        right.addWidget(title)
        charts = QVBoxLayout()                          # tableFanCharts: Padding(10, 0, 10, 5), Margin(2, 10)
        charts.setContentsMargins(px(12), px(10), px(12), px(15))
        charts.setSpacing(px(20))
        backend_fans = self.ctl.fan_names()
        self.has_curves = bool(backend_fans)
        self.charts: dict[str, FanChart] = {}
        from ..backend import screenpad, xgm
        dock = screenpad.XG_CONNECTED.get() == 1 or xgm.connected()     # IsXGConnected() || XGM.IsConnected()
        self.ctl.cfg["xgm_fan"] = int(dock)
        for fan in ("cpu", "gpu", "mid", "xgm"):
            c = FanChart(fan, self.product, self.ctl.cfg)
            c.setMinimumSize(0, px(160))
            c.changed.connect(self.curve_edited)
            c.axis_clicked.connect(self.toggle_axis)
            c.hint.connect(self.drag_hint)
            # CPU/GPU always (G-Helper shows both), Mid when the fan has a curve, XG Mobile while it's plugged in
            c.setVisible(fan in ("cpu", "gpu") or (fan == "mid" and "mid" in backend_fans) or (fan == "xgm" and dock))
            if not self.has_curves and fan != "xgm":    # read-only: nothing to write the curve to
                c.setEnabled(False)
                c.setToolTip("This model's firmware doesn't offer custom fan curves")
            self.charts[fan] = c
            charts.addWidget(c, 1)
        count = sum(not c.isHidden() for c in self.charts.values())
        self.setMinimumHeight(px(count * 200 + 100))
        right.addLayout(charts, 1)
        bottom = QWidget()                              # panelApplyFans 116
        bottom.setFixedHeight(px(116))
        self.lab_result = QLabel(bottom)                # labelFansResult (18, 2) 771 x 32
        self.lab_result.setGeometry(px(18), px(2), px(771), px(32))
        self.lab_result.setStyleSheet(f"color: {theme.COLOR_TURBO};")
        self.lab_result.hide()
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(px(15), px(36), px(15), px(116 - 90))
        bl.setSpacing(px(8))
        self.b_def = b_def = RButton("Factory Defaults", secondary=True, radius=2, height=px(54))
        b_def.setFixedWidth(px(252))
        b_def.clicked.connect(self.factory_defaults)
        self.btn_calib = RButton("Calibrate", secondary=True, radius=2, height=px(54))
        self.btn_calib.setFixedWidth(px(141))
        self.btn_calib.setToolTip(
            "Measures how fast this laptop's fans really spin at 100%, so the RPM scale on the left matches it.\n"
            "The fans run at full speed in Turbo for 20-90 seconds (loud), then your mode and fan curve come back.\n"
            "Works whether or not the fan curve is applied. Your curves aren't changed.")
        self.btn_calib.clicked.connect(self.start_calibration)
        self.btn_calib.setVisible(self.has_curves)      # needs DevsCPUFanCurve upstream
        self.check_curve = apply_check("Apply Fan Curve")
        self.check_curve.setFixedHeight(px(48))
        self.check_curve.toggled.connect(self.toggle_curve)
        self.check_curve.setVisible(self.has_curves)
        b_def.setVisible(self.has_curves)
        bl.addWidget(b_def, 0, Qt.AlignBottom)
        bl.addWidget(self.btn_calib, 0, Qt.AlignBottom)
        self.btn_fanmax = RButton("Max RPM", secondary=True, radius=2, height=px(54))
        self.btn_fanmax.setFixedWidth(px(141))
        self.btn_fanmax.setToolTip("Type in how fast the fans spin at 100%, if Calibrate can't measure it.\n"
                                   "Only the RPM scale changes: the fan curves are percentages.")
        self.btn_fanmax.clicked.connect(self.edit_fan_max)
        self.btn_fanmax.setVisible(self.has_curves)
        bl.addWidget(self.btn_fanmax, 0, Qt.AlignBottom)
        bl.addStretch(1)
        bl.addWidget(self.check_curve, 0, Qt.AlignBottom)
        self.lab_result.raise_()
        right.addWidget(bottom)
        # checkFanClamp floats over the top-left of the charts (Location 18, 80; Segoe UI 8 pt)
        self.check_clamp = QCheckBox("Clamp to Grid", fans_w)
        self.check_clamp.setStyleSheet("font-size: 11px;")
        self.check_clamp.setChecked(self.ctl.fan_clamp())
        self.check_clamp.toggled.connect(self.toggle_clamp)
        self.check_clamp.move(px(18) + px(8), px(80))
        self.check_clamp.adjustSize()
        self.check_clamp.raise_()
        self.check_clamp.setVisible(self.has_curves)
        for c in self.charts.values():
            c.clamp = self.check_clamp.isChecked()
        return fans_w

    # ================================================================== navigation / modes
    def show_tab(self, i):
        self.pages.setCurrentIndex(i)
        self.btn_cpu.setChecked(i == 0)
        self.btn_gpu.setChecked(i == 1)
        self.btn_adv.setChecked(i == 2)

    def showEvent(self, e):
        self.ctl.on_applied = self.applied.emit       # Signal emit is thread-safe (queued to the UI)
        self.init_all()
        self._mode_watch.start()
        if not self._gpu_info_loaded and nvgpu.gpu_present():
            self.load_gpu_info()
        super().showEvent(e)

    def hideEvent(self, e):
        if self.ctl.on_applied == self.applied.emit:
            self.ctl.on_applied = None
        self._mode_watch.stop()
        super().hideEvent(e)

    @property
    def mode(self) -> str:
        try:
            return self.ctl.mode()
        except Exception:  # noqa: BLE001
            return self.ctl.cfg.get("performance_mode") or "balanced"

    def fill_modes(self):
        """FillModes + InitMode."""
        cur = self.mode
        self.combo_mode.blockSignals(True)
        self.combo_mode.setEditable(False)
        self.combo_mode.clear()
        for m in self.ctl.modes():
            self.combo_mode.addItem(self.ctl.mode_name(m), m)
        self.combo_mode.setCurrentIndex(max(0, self.combo_mode.findData(cur)))
        self.combo_mode.blockSignals(False)
        custom = power.is_custom(cur)
        self.btn_rename.setVisible(custom)
        self.btn_remove.setVisible(custom)

    def mode_selected(self, _i):
        m = self.combo_mode.currentData()
        if m is None or m == self.mode:
            return
        self.switch_mode(m)

    def switch_mode(self, m):
        try:
            self.ctl.set_mode(m)
        except Exception as e:  # noqa: BLE001
            self._err("Changing performance mode", e)
        self.init_all()

    def add_mode(self):
        try:
            self.ctl.add_mode()
        except Exception as e:  # noqa: BLE001
            self._err("Adding a mode", e)
        self.init_all()

    def remove_mode(self):
        m = self.mode
        if not power.is_custom(m):
            return
        try:
            self.ctl.remove_mode(m)
        except Exception as e:  # noqa: BLE001
            self._err("Removing a mode", e)
        self.init_all()

    def rename_toggle(self):
        """RenameToggle: the combo becomes editable; Enter (or the button again) keeps the name."""
        if not self.combo_mode.isEditable():
            self.combo_mode.setEditable(True)
            self.combo_mode.setCompleter(None)          # "Turb" + Enter completed to Turbo and switched to it
            self.combo_mode.setInsertPolicy(QComboBox.NoInsert)
            le = self.combo_mode.lineEdit()
            le.selectAll()
            le.setFocus()
            le.returnPressed.connect(self.rename_commit)
        else:
            self.rename_commit()

    def rename_commit(self):
        if self.combo_mode.isEditable():
            self.ctl.rename_mode(self.mode, self.combo_mode.currentText())
        self.fill_modes()

    def _update_gpu_tab(self, off: bool | None = None):
        self._gpu_tab_off = self.ctl.gpu_off() if off is None else off
        has_gpu = (not self._gpu_tab_off) and (
            nvgpu.gpu_present() or any(power.resolve(k, self.armoury) for k in power.GPU_KEYS)
        )
        self.btn_gpu.setVisible(has_gpu)
        if not has_gpu and self.pages.currentIndex() == 1:
            self.show_tab(0)

    def init_all(self):
        """Fans.InitAll for the current mode."""
        self._shown_mode = self.mode
        self._update_gpu_tab()
        self.fill_modes()
        self.init_fans()
        self.init_power()
        self.init_power_plan()
        self.init_uv()
        self.init_gpu()
        self.after_apply()

    _shown_error = ""

    def mode_applied(self):
        """A mode was set or finished applying (main window, tray, hotkey, CLI or this window): show the
        new mode's curves, limits and GPU settings if it isn't the one on screen."""
        if self.isVisible() and self.mode != self._shown_mode:
            self.init_all()
        else:
            self.after_apply()

    def check_mode(self):
        if self.calib is None and not self.combo_mode.isEditable() and QApplication.mouseButtons() == Qt.NoButton:
            off = gfx.last_mode() == "eco"      # the tray keeps it current; asking cardwired every second fills its log
            if off != self._gpu_tab_off:
                self._update_gpu_tab(off)
            if self.mode != self._shown_mode:
                self.init_all()

    def after_apply(self):
        res = "\n".join(r for r in (self.ctl.fans_result, self.ctl.power_result) if r)
        if res and self.calib is None:
            self.result(res)
        elif not res and self._shown_error and self.lab_result.text() == self._shown_error:
            self.result("")             # written fine since
        self._shown_error = res
        self.update_curve_colors()

    def _err(self, what, e):
        log.warning("%s: %s", what, e)
        QMessageBox.warning(self, "Fans and Power", errors.explain(what, e))

    def result(self, text: str, gray=False):
        """LabelFansResult."""
        self.lab_result.setText(text)
        self.lab_result.setStyleSheet(f"color: {theme.COLOR_GRAY if gray else theme.COLOR_TURBO};")
        self.lab_result.setVisible(bool(text))

    def drag_hint(self, show):
        if self.calib is None:
            self.result("Hold SHIFT to drag all points together" if show else "", gray=True)

    # ================================================================== fans
    def mc(self) -> dict:
        return config.mode_cfg(self.ctl.cfg, self.mode)

    def init_fans(self):
        m = self.mode
        for fan, c in self.charts.items():
            if c.isHidden():
                continue
            c.set_curve(self.ctl.mode_curve(m, fan))
        self._link_fans_to_power()
        if self.ctl.model.is_fan_required:
            self.check_curve.setToolTip(self.FAN_REQUIRED_TIP)
            self.check_power.setToolTip(self.FAN_REQUIRED_TIP)
        self.check_curve.blockSignals(True)
        self.check_curve.setChecked(bool(self.mc().get("auto_apply")))
        self.check_curve.blockSignals(False)
        self.update_curve_colors()

    FAN_REQUIRED_TIP = ("On this model the firmware takes power limits only together with a custom fan curve, "
                        "so Apply Power Limits applies the fan curve too (as in G-Helper).")

    def _link_fans_to_power(self) -> bool:
        """IsFanRequired models (GU605 and others): power limits are applied with the fan curve, so 'Apply Power
        Limits' ticks 'Apply Fan Curve' too, and the checkbox always says whether the curve runs. True if changed."""
        mc = self.mc()
        if self.ctl.model.is_fan_required and mc.get("auto_apply_power") and not mc.get("auto_apply"):
            mc["auto_apply"] = True
            self.ctl.save()
            self.check_curve.blockSignals(True)
            self.check_curve.setChecked(True)
            self.check_curve.blockSignals(False)
            return True
        return False

    def update_curve_colors(self):
        on = bool(self.mc().get("auto_apply"))
        for c in self.charts.values():
            c.active = on
            c.update()
        self.lab_fans.setText("Fan Curves" if on else "BIOS Fan Curves")
        self.lab_fans.setToolTip("" if on else "Gray: not applied, the BIOS curve runs. Tick 'Apply Fan Curve' "
                                               "to use this one.")

    def toggle_clamp(self, v):
        for c in self.charts.values():
            c.clamp = v
        self.ctl.cfg["fan_clamp"] = bool(v)
        self.ctl.save()

    def toggle_axis(self):
        for c in self.charts.values():
            c.rpm = not c.rpm
            c.update()

    def curve_edited(self):
        """Chart_Save: store every curve of this mode, then AutoFans (applies when 'Apply Fan Curve' is on)."""
        m = self.mode
        for fan, c in self.charts.items():
            if not c.isHidden():
                self.ctl.set_mode_curve(m, fan, c.curve())
        if self.mc().get("auto_apply"):
            self._queue_curve(m)

    def _queue_curve(self, m):
        """Off the GUI thread: a second or more on some models, and a root-helper call per point without asusd."""
        gen = self.ctl._gen

        def done(res):
            if isinstance(res, Exception):
                self._err("Applying fan curve", res)
            self.after_apply()
        self.queue().submit("fan curve", lambda: self.ctl._alive(gen) and self.ctl.auto_fans(m), done)

    def toggle_curve(self, on):
        """CheckApplyFans_Click: store the flag and re-apply the mode. Fan-required models: no fan curve means no
        power limits either."""
        mc = self.mc()
        mc["auto_apply"] = bool(on)
        if not on and mc.get("auto_apply_power") and self.ctl.model.is_fan_required:
            mc["auto_apply_power"] = False
            self.check_power.blockSignals(True)
            self.check_power.setChecked(False)
            self.check_power.blockSignals(False)
            self.result("Power limits turned off too: this model takes them only with the fan curve", gray=True)
        self.ctl.save()
        self.switch_mode_apply()

    def switch_mode_apply(self):
        try:
            self.ctl.apply_mode(self.mode, set_profile=True)
        except Exception as e:  # noqa: BLE001
            self._err("Applying mode", e)
        self.update_curve_colors()

    def _run(self, fn, what):
        try:
            fn()
        except Exception as e:  # noqa: BLE001
            self._err(what, e)
        self.after_apply()

    def _bg(self, fn, what, done=None, failed=None):
        """A change through the root helper (pkexec may ask for the password) on a worker thread, so the window
        keeps repainting. done(result) / failed() run on the GUI thread."""
        from .peripherals_widgets import Background
        job = Background()
        self._jobs = getattr(self, "_jobs", set())
        self._jobs.add(job)

        def finished(res):
            self._jobs.discard(job)
            if isinstance(res, Exception):
                if failed:
                    failed()
                self._err(what, res)
            elif done:
                done(res)
        job.done.connect(finished)
        job.run(fn)

    def factory_defaults(self):
        """ButtonReset_Click: firmware curves, no custom fans/power, default GPU and Ryzen settings."""
        m, base = self.mode, self.ctl.mode_base()
        mc = self.mc()
        try:
            self.ctl.fans.reset(base)
        except Exception as e:  # noqa: BLE001
            log.warning("reset curves: %s", e)
        from ..backend import xgm
        if xgm.connected():                                             # ButtonReset_Click: XGM.Reset()
            xgm.reset_fan()
        for fan in ("cpu", "gpu", "mid", "xgm"):
            mc.pop(f"fan_{fan}", None)
        mc["auto_apply"] = False
        mc["auto_apply_power"] = False
        mc["auto_uv"] = False
        for k in ("cpu_temp", "cpu_uv", "igpu_uv", "gpu_core", "gpu_memory", "gpu_clock_limit"):
            mc.pop(k, None)
        old = dict(self.ctl.mode_limits(m))
        mc["limits"] = {}
        self.ctl.save()
        for key in old:
            attr = power.resolve(key, self.armoury)
            if attr:
                try:
                    self.ctl.armoury.restore_default(attr)
                except Exception as e:  # noqa: BLE001
                    log.warning("restore %s: %s", attr, e)
        self.ctl.seed_mode(m)
        mc["auto_apply"] = False
        self.ctl.save()
        gpu_reset = nvgpu.gpu_present() and bool(old or self.row_core.value() or self.row_mem.value()
                                                 or self.row_clk.value())

        def reset():                    # ryzenadj and two root-helper calls: off the GUI thread
            try:
                self.ctl.reset_ryzen()
                if gpu_reset:
                    nvgpu.apply_offsets(0, 0)
                    nvgpu.set_clock_limit(0)
            except Exception as e:  # noqa: BLE001
                log.warning("reset gpu: %s", e)

        def finish(_res=None):
            self.result("")
            self.switch_mode_apply()
            self.init_all()
        self.result("Resetting...", gray=True)
        self._bg(reset, "Factory defaults", done=finish, failed=finish)

    # ------------------------------------------------------------------ calibration (FanSensorControl)
    CALIB_MIN_S, CALIB_STEADY_S, CALIB_MAX_S = 20, 15, 90

    def _calib_controls(self, enabled: bool):
        """Nothing that would change the fans while they run at full speed for the measurement."""
        for w in (self.btn_calib, self.btn_fanmax, self.b_def, self.check_curve, self.combo_mode,
                  *self.charts.values()):
            w.setEnabled(enabled)
        # the laptop runs in Turbo meanwhile: a limit set now would be saved for that mode
        if not enabled:
            self._calib_off = [w for w in (self.check_power, self.btn_add, self.btn_remove, self.btn_rename,
                                           *self.cpu_rows.values(), *self.gpu_rows.values(), self.row_clk,
                                           self.row_core, self.row_mem, self.combo_boost, self.combo_epp)
                               if w.isEnabled()]
        for w in self._calib_off:
            w.setEnabled(enabled)

    def start_calibration(self):
        self.setFocus()                 # not to the next control: KDE draws a focus ring around it (the "halo")
        self._calib_controls(False)
        if not self.ctl.start_calibration():
            self._calib_controls(True)
            self.result("Calibration failed: custom fan curves could not be set")
            return
        self.lab_fans.setText("Calibrating: all fans at full speed")
        self.calib = {"max": {"cpu": 0, "gpu": 0, "mid": 0}, "same": 0, "secs": 0}
        self._calib_timer = QTimer(self)
        self._calib_timer.timeout.connect(self._calib_tick)
        self._calib_timer.start(1000)
        self._calib_tick()

    def edit_fan_max(self):
        """Each fan's 100% speed by hand (issue #3: a calibration can't always reach full speed)."""
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QLabel, QSpinBox
        dlg = QDialog(self)
        dlg.setWindowTitle("Fan maximum")
        form = QFormLayout(dlg)
        note = QLabel("How fast each fan spins at 100%. Automatic uses Calibrate's measurement,\n"
                      "else the value known for this model. Only the RPM scale changes.")
        form.addRow(note)
        lo, hi = self.ctl.FAN_MAX_RANGE
        boxes = {}
        for fan, label in (("cpu", "CPU fan"), ("gpu", "GPU fan"), ("mid", "Mid fan")):
            if fan not in self.charts or not self.charts[fan].isVisibleTo(self):
                continue
            i = FAN_INDEX[fan]
            sb = QSpinBox()
            sb.setRange(lo - 100, hi)               # the lowest value reads "Automatic"
            sb.setSingleStep(100)
            sb.setSuffix(" RPM")
            sb.setSpecialValueText("Automatic")
            v = self.ctl.cfg.get(f"fan_max_{i}")
            sb.setValue(int(v) * 100 if v else lo - 100)
            form.addRow(label, sb)
            boxes[i] = sb
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        form.addRow(buttons)
        if dlg.exec() != QDialog.Accepted:
            return
        try:
            self.ctl.set_fan_max({i: (sb.value() if sb.value() >= lo else None) for i, sb in boxes.items()})
        except ValueError as e:
            self.result(str(e))
            return
        cfg = self.ctl.cfg
        cpu, gpu, mid = (sensors.fan_max(self.ctl.model.name, i, cfg) * 100 if i in boxes else 0 for i in range(3))
        self.result(f"Top speed: {self._rpm_text(cpu, gpu, mid)}. The RPM scale uses it now.", gray=True)
        self.update_curve_colors()
        for c in self.charts.values():
            c.update()

    @staticmethod
    def _rpm_text(cpu, gpu, mid) -> str:
        text = f"CPU {cpu}, GPU {gpu}"
        return text + (f", Mid {mid}" if mid and mid > 1000 else "") + " RPM"

    def _calib_tick(self):
        f = sensors.fans()
        same = True
        for fan in ("cpu", "gpu", "mid"):
            v = f.get(f"{fan}_fan", 0) or 0
            if v > self.calib["max"][fan]:
                self.calib["max"][fan] = v
                same = False
        self.calib["same"] = self.calib["same"] + 1 if same else 0
        self.calib["secs"] += 1
        mx = self.calib["max"]
        self.result(f"Measuring top fan speed ({self.calib['secs']} s): highest so far "
                    f"{self._rpm_text(mx['cpu'], mx['gpu'], mx['mid'])}", gray=True)
        steady = self.calib["same"] >= self.CALIB_STEADY_S and self.calib["secs"] >= self.CALIB_MIN_S
        if not steady and self.calib["secs"] < self.CALIB_MAX_S:      # fans take a while to spin up fully
            return
        self._calib_timer.stop()
        self.ctl.finish_calibration(mx)
        cfg = self.ctl.cfg
        self.calib = None
        self._calib_controls(True)
        self.update_curve_colors()
        if not cfg.get("fan_max_0") and not cfg.get("fan_max_1"):
            self.result("The fans didn't reach full speed, so the built-in maximum stays", gray=True)
        else:
            self.result("Calibrated: top speed " + self._rpm_text(cfg.get("fan_max_0", 0) * 100,
                        cfg.get("fan_max_1", 0) * 100, cfg.get("fan_max_2", 0) * 100) +
                        ". The RPM scale uses it now.", gray=True)
        for c in self.charts.values():
            c.update()

    # ================================================================== power
    def init_power(self):
        mc = self.mc()
        lim = self.ctl.mode_limits(self.mode)
        for key, row in self.cpu_rows.items():
            if key not in self.cpu_keys:
                continue
            lo, hi, default = self.ctl.limit_range(key)
            cur = lim.get(key)
            if cur is None:
                attr = power.resolve(key, self.armoury)
                try:
                    cur = self.ctl.armoury.get(attr).value if attr else default
                except Exception:  # noqa: BLE001
                    cur = default
            row.set(max(lo, min(hi, int(cur))), lo, hi)
            row.setToolTip(f"Range {lo}-{hi}, default {default}")
        for key, row in self.gpu_rows.items():
            attr = power.resolve(key, self.armoury)
            if not attr:
                continue
            lo, hi, default = self.ctl.limit_range(key)
            cur = lim.get(key)
            if key == "nv_tgp" and self.ctl.raw_tgp() == "raw":     # the firmware's own value, 0..max
                cur = lim.get("nv_tgp_raw", getattr(self.ctl, "raw_tgp_now", default))
            if cur is None:
                try:
                    cur = self.ctl.armoury.get(attr).value
                except Exception:  # noqa: BLE001
                    cur = default
            row.set(max(lo, min(hi, int(cur))), lo, hi)
            if key == "nv_tgp" and self.base_tgp:
                self._tgp_tooltip()
            elif not row.toolTip() or row.toolTip().startswith("Range"):
                row.setToolTip(f"Range {lo}-{hi}, default {default}")
        self.check_power.blockSignals(True)
        self.check_power.setChecked(bool(mc.get("auto_apply_power")))
        self.check_power.blockSignals(False)

    def cpu_moved(self, key, v):
        """TrackTotal/Slow/Fast/CPU_Scroll: keep SPL <= sPPT <= fPPT and CPU <= SPL."""
        r = self.cpu_rows

        def bump(k, cond, val):
            if k in self.cpu_keys and cond(r[k].value()):
                r[k].set(val)
        if key == "ppt_pl1_spl":
            bump("ppt_pl2_sppt", lambda x: x < v, v)
            bump("ppt_pl3_fppt", lambda x: x < v, v)
            bump("ppt_apu_sppt", lambda x: x > v, v)
        elif key == "ppt_pl2_sppt":
            bump("ppt_pl1_spl", lambda x: x > v, v)
            bump("ppt_pl3_fppt", lambda x: x < v, v)
        elif key == "ppt_pl3_fppt":
            bump("ppt_pl2_sppt", lambda x: x > v, v)
            bump("ppt_pl1_spl", lambda x: x > v, v)
        elif key == "ppt_apu_sppt":
            bump("ppt_pl1_spl", lambda x: x < v, v)

    def limit_changed(self, key, value):
        """TrackPower_MouseUp / TrackGPU_MouseUp: save this mode's limits and apply them."""
        m = self.mode
        lim = self.ctl.mode_limits(m)
        if key in self.cpu_rows:                         # SavePower: every visible CPU limit
            for k in self.cpu_keys:
                lim[k] = int(self.cpu_rows[k].value())
        if key == "nv_tgp" and self.ctl.raw_tgp() == "raw":
            lim["nv_tgp_raw"] = int(value)               # watts over the base, apart from the kernel's 80-110
        else:
            lim[key] = int(value)
        mc = self.mc()
        if key in self.cpu_rows and not mc.get("auto_apply_power"):
            mc["auto_apply_power"] = True               # moving a power slider means "use it"
            self.check_power.blockSignals(True)
            self.check_power.setChecked(True)
            self.check_power.blockSignals(False)
            if self._link_fans_to_power():
                self.update_curve_colors()
                self._queue_curve(m)                    # before the limits: the firmware wants the curve first
        self.ctl.save()
        cpu, gen = key in self.cpu_rows, self.ctl._gen
        write = self.ctl.auto_power if cpu else self.ctl.set_gpu_power

        def apply():
            if self.ctl._alive(gen):                 # else another mode was applied since, with its saved limits
                write(m)

        def done(res):
            if isinstance(res, Exception):
                self._err(f"Setting {key}", res)
            self.after_apply()
            if not cpu and nvgpu.gpu_present():
                self.load_gpu_info()
        self.queue().submit("cpu limits" if cpu else "gpu limits", apply, done)
        self.update_curve_colors()

    def queue(self):
        """The sliders' writes: they wait for the firmware (0.5 s and more) and must not freeze the window."""
        if not hasattr(self, "_queue"):
            from .peripherals_widgets import Queue
            self._queue = Queue()
        return self._queue

    def _submit(self, key, fn, what):
        self.queue().submit(key, fn, lambda res: self._err(what, res) if isinstance(res, Exception) else None)

    def toggle_power(self, on):
        mc = self.mc()
        mc["auto_apply_power"] = bool(on)
        self._link_fans_to_power()
        if on:
            lim = self.ctl.mode_limits(self.mode)
            for key in self.cpu_keys:
                lim[key] = self.cpu_rows[key].value()
        self.ctl.save()
        self.switch_mode_apply()

    def init_power_plan(self):
        """InitPowerPlan: CPU boost and energy preference (asusd's per-profile EPP)."""
        mc = self.mc()
        boost_now = self.ctl.cpu_boost()
        for w in self.boost_widgets:
            w.setVisible(boost_now is not None)
        boost = mc.get("cpu_boost", 0 if boost_now is False else 1)
        self.combo_boost.blockSignals(True)
        self.combo_boost.setCurrentIndex(max(0, self.combo_boost.findData(int(boost))))
        self.combo_boost.blockSignals(False)
        # Shown as before the port: disabled with the reason when asusd (which owns per-profile EPP) is absent
        try:
            if self.ctl.backend != "asusd":
                raise asusd.AsusdError("Power Mode needs asusd (per-profile energy preference)")
            epp = mc.get("epp", self.ctl.platform.epp(self.ctl.mode_base()))
            self.combo_epp.setEnabled(True)
            self.combo_epp.setToolTip(EPP_TIP)
            self.combo_epp.blockSignals(True)
            self.combo_epp.setCurrentIndex(max(0, self.combo_epp.findData(int(epp))))
            self.combo_epp.blockSignals(False)
        except Exception as e:  # noqa: BLE001
            theme.unavailable(self.combo_epp, str(e))

    def set_boost(self, _i):
        mc = self.mc()
        new = int(self.combo_boost.currentData())
        prev = mc.get("cpu_boost", 1 - new)

        def saved(_res):
            mc["cpu_boost"] = new
            self.ctl.save()

        def back():
            self.combo_boost.blockSignals(True)
            self.combo_boost.setCurrentIndex(max(0, self.combo_boost.findData(prev)))
            self.combo_boost.blockSignals(False)
        self._bg(lambda: self.ctl.set_cpu_boost(bool(new)), "Setting CPU boost", done=saved, failed=back)

    def set_epp(self, _i):
        val = int(self.combo_epp.currentData())
        try:
            self.ctl.set_mode_epp(self.mode, val)
        except asusd.AsusdError as e:
            self._err("Setting power mode", e)

    # ================================================================== advanced (Ryzen)
    def init_uv(self):
        if not self.adv_ok:
            return
        mc = self.mc()
        rng = ryzen.ranges(self.ctl.cfg)
        lo, hi = rng["cpu_temp"]
        t = mc.get("cpu_temp", hi)
        t = hi if not lo <= int(t) <= hi else int(t)
        self.row_temp.set(t)
        self.row_uv.set(max(rng["cpu_uv"][0], min(rng["cpu_uv"][1], int(mc.get("cpu_uv", 0)))))
        self.row_uv_igpu.set(max(rng["igpu_uv"][0], min(rng["igpu_uv"][1], int(mc.get("igpu_uv", 0)))))
        self.check_uv.blockSignals(True)
        self.check_uv.setChecked(bool(mc.get("auto_uv")))
        theme.enable(self.check_uv, bool(mc.get("auto_uv")),
                     "Click Apply first: Auto Apply is off until the new values are applied")
        self.check_uv.blockSignals(False)

    def advanced_scroll(self, _v=None):
        """AdvancedScroll: moving a slider turns Auto Apply off until Apply is clicked."""
        mc = self.mc()
        mc["auto_uv"] = False
        self.check_uv.blockSignals(True)
        self.check_uv.setChecked(False)
        theme.enable(self.check_uv, False, "Click Apply first: Auto Apply is off until the new values are applied")
        self.check_uv.blockSignals(False)
        mc["cpu_temp"] = self.row_temp.value()
        mc["cpu_uv"] = self.row_uv.value()
        mc["igpu_uv"] = self.row_uv_igpu.value()
        self.ctl.save()

    def apply_advanced(self):
        mode = self.mode

        def shown(text):
            theme.enable(self.check_uv, True)
            if text:
                self.lab_risky.setText(text)
                self.lab_risky.show()
        self._bg(lambda: self.ctl.set_ryzen(mode), "Applying Ryzen settings", done=shown)

    def toggle_uv(self, on):
        self.mc()["auto_uv"] = bool(on)
        self.ctl.save()
        self._run(lambda: self.ctl.auto_ryzen(self.mode), "Applying Ryzen settings")

    # ================================================================== GPU
    def init_gpu(self):
        mc = self.mc()
        self.row_clk.set(mc.get("gpu_clock_limit", 0))
        self.row_core.set(mc.get("gpu_core", 0))
        self.row_mem.set(mc.get("gpu_memory", 0))

    def load_gpu_info(self):
        ok, why = nvgpu.helper_available()
        try:
            info = nvgpu.info()
        except Exception as e:  # noqa: BLE001 - GPU asleep / in Eco: keep the saved values
            log.info("NVIDIA GPU not reachable: %s", e)
            return
        self._gpu_info_loaded = True
        if info.get("name"):
            self.lab_gpu.setText(str(info["name"]))     # labelGPU.Text = nvControl.FullName
        core, mem = info.get("core", {}), info.get("memory", {})
        # G-Helper default range is +-250; the driver allows more, keep G-Helper's safe default
        if "min" in core:
            self.row_core.set(self.row_core.value(), max(core["min"], -250), min(core["max"], 250))
        else:
            self.row_core.hide()                        # panelGPUCore.Visible = IsClockOffsetSupported
            self.row_mem.hide()
        if "min" in mem:
            self.row_mem.set(self.row_mem.value(), max(mem["min"], -500), min(mem["max"], 1500))
        if not ok:
            for r in (self.row_core, self.row_mem, self.row_clk):
                theme.unavailable(r, why)
        try:
            top = nvgpu.max_core_clock()
            self.row_clk.set(self.row_clk.value(), 0, top)
        except Exception:  # noqa: BLE001
            pass
        self.lab_vbios.hide()
        if "power_range" in info:
            self.gpu_max_w = info["power_range"][1] or None
            r = self.gpu_rows.get("nv_tgp")
            if r and not r.isHidden():
                r.set(r.value(), r.s.minimum(), r.s.maximum())   # relabel with the GPU's maximum
                self._tgp_tooltip()
            down = nvgpu.powerd_installed() and not nvgpu.powerd_running()
            self.btn_powerd.setVisible(down)
            if down:
                self.lab_vbios.setText(f"<span style='color:{theme.COLOR_TURBO}'>NVIDIA's power service isn't "
                                       f"running, so the GPU is stuck at {info.get('power_default')} W.</span>")
                self.lab_vbios.show()

    def gpu_offsets(self):
        mc = self.mc()
        mc["gpu_core"], mc["gpu_memory"] = self.row_core.value(), self.row_mem.value()
        self.ctl.save()
        core, mem = mc["gpu_core"], mc["gpu_memory"]
        self._submit("offsets", lambda: nvgpu.apply_offsets(core, mem), "Setting GPU clock offsets")

    def gpu_clock_limit(self):
        mc = self.mc()
        v = self.row_clk.value()
        v = 0 if v < 300 else v
        mc["gpu_clock_limit"] = v
        self.ctl.save()
        self._submit("clock limit", lambda: nvgpu.set_clock_limit(v), "Setting GPU clock limit")
