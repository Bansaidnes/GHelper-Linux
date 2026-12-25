"""Widgets of the mouse settings window and the main-window peripheral buttons (app/AsusMouseSettings.cs,
app/Settings.cs VisualizePeripherals)."""
from __future__ import annotations

import math
import threading

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QComboBox

from .theme import COLOR_ECO, COLOR_STANDARD, COLOR_TURBO, FORE_MAIN, RButton, Slider, draw_icon, px


class ExpSlider(Slider):
    """Slider.Exponential: the DPI slider gives the low values more room (a 100..36000 range)."""

    RES = 1000

    def __init__(self, lo, hi, step):
        super().__init__(0, self.RES, 1)
        self.lo, self.hi, self.dpi_step = max(1, lo), hi, step

    def configure(self, lo, hi, step):
        self.lo, self.hi, self.dpi_step = max(1, lo), hi, step

    def dpi(self) -> int:
        t = self.value() / self.RES
        v = self.lo * math.pow(self.hi / self.lo, t)
        return min(self.hi, max(self.lo, int(round(v / self.dpi_step)) * self.dpi_step))

    def set_dpi(self, dpi: int):
        dpi = min(self.hi, max(self.lo, dpi))
        t = math.log(dpi / self.lo) / math.log(self.hi / self.lo) if self.hi > self.lo else 0
        self.setValue(int(round(t * self.RES)))

    def _value_at(self, x):
        rad, bar = self._geom()
        t = min(1.0, max(0.0, (x - bar.left()) / bar.width()))
        return int(round(t * self.RES))


def commit_on_release(slider, fn, delay_ms: int = 350):
    """G-Helper commits slider values on MouseUp / KeyUp: here sliderReleased, or a quiet moment after keyboard
    changes. `slider.loading` (set by the window while it fills the controls) suppresses commits."""
    timer = QTimer(slider)
    timer.setSingleShot(True)
    timer.timeout.connect(fn)
    slider.sliderReleased.connect(lambda: (timer.stop(), fn()))

    def changed(_v):
        if not slider.isSliderDown() and not getattr(slider, "loading", False):
            timer.start(delay_ms)

    slider.valueChanged.connect(changed)


class Background(QObject):
    """Run a blocking mouse read on a worker thread, deliver the result on the Qt thread."""
    done = Signal(object)

    def run(self, fn):
        def work():
            try:
                self.done.emit(fn())
            except Exception as e:  # noqa: BLE001
                self.done.emit(e)
        threading.Thread(target=work, daemon=True).start()


class Queue(QObject):
    """Slow changes from sliders, one after the other on a worker thread. A newer change replaces one with the same
    key that is still waiting, so a quick run of drags ends with the last value. done(result or exception) runs on
    the Qt thread."""
    _finished = Signal(object, object)

    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()
        self._todo: dict = {}
        self._running = False
        self._finished.connect(self._finish)

    def submit(self, key, fn, done=None):
        with self._lock:
            self._todo[key] = (fn, done)
            if self._running:
                return
            self._running = True
        threading.Thread(target=self._work, daemon=True).start()

    def _work(self):
        while True:
            with self._lock:
                if not self._todo:
                    self._running = False
                    return
                fn, done = self._todo.pop(next(iter(self._todo)))
            try:
                res = fn()
            except Exception as e:  # noqa: BLE001
                res = e
            self._finished.emit(done, res)

    def _finish(self, done, res):
        if done:
            done(res)


class DpiButton(RButton):
    """buttonDPI1..4: colour dot above "DPI n" and the value; the active profile gets the accent border in the
    profile's colour. With a variable profile count a "+" slot adds one and a cross (hover, top right) deletes."""

    def __init__(self):
        super().__init__("", secondary=False, radius=5, height=px(120))
        self.caption = ""
        self.dot: tuple | None = None
        self.deletable = False
        self.plus = False
        self.setMouseTracking(True)
        self._press = QPointF()

    def set_caption(self, caption):
        self.caption = caption
        self.update()

    def over_delete(self, pos) -> bool:
        size = 8 + 3
        return self.deletable and pos.x() > self.width() - size - 3 and pos.y() < size + 3

    def mousePressEvent(self, e):
        self._press = e.position()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        self.update()
        super().mouseMoveEvent(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        p.setPen(QColor(FORE_MAIN))
        font = QFont(self.font())
        if self.plus:
            font.setPixelSize(22)
            p.setFont(font)
            p.drawText(r, Qt.AlignCenter, "+")
            return
        lines = self.caption.split("\n")
        fm = self.fontMetrics()
        dot = 12 if self.dot else 0
        total = dot + (4 if dot else 0) + fm.height() * len(lines)
        y = (r.height() - total) / 2
        if self.dot:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(*self.dot))
            p.drawEllipse(QRectF((r.width() - dot) / 2, y, dot, dot))
            y += dot + 4
        p.setPen(QColor(FORE_MAIN))
        for ln in lines:
            p.drawText(QRectF(0, y, r.width(), fm.height()), Qt.AlignHCenter | Qt.AlignTop, ln)
            y += fm.height()
        if self.deletable and self.underMouse():
            pen = QPen(QColor(170, 170, 170), 1.3)
            p.setPen(pen)
            x0, y0 = r.width() - 14, 6
            p.drawLine(QPointF(x0, y0), QPointF(x0 + 8, y0 + 8))
            p.drawLine(QPointF(x0 + 8, y0), QPointF(x0, y0 + 8))


class PeripheralButton(RButton):
    """buttonPeripheral1..3: icon on the left (battery bars under it, a badge for charging / not ready), the
    device name and its battery percentage as text."""

    def __init__(self):
        super().__init__("", secondary=True, radius=5, height=px(120))
        self.caption = ""
        self.icon_file = "icons8-maus-48.png"
        self.level = -1               # 0..5 bars, -1 none
        self.charging = False
        self.not_ready = False
        self.on_hover = None
        small = QFont(self.font())
        small.setPixelSize(11)        # 8 pt
        self.setFont(small)

    def enterEvent(self, e):
        if self.on_hover:
            self.on_hover()
        super().enterEvent(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        isz = 24
        ix = 8
        iy = (self.height() - isz - 8) / 2 - 1
        draw_icon(p, self.icon_file, QRectF(ix, iy, isz, isz), self.isEnabled())
        if self.not_ready:
            self.badge(p, "icons8-cancel-48.png", COLOR_TURBO, ix, iy, isz)
        elif self.level >= 0:
            if self.charging:
                self.badge(p, "icons8-flash-48.png", COLOR_ECO, ix, iy, isz)
            col = QColor(COLOR_TURBO if self.level <= 1 else COLOR_STANDARD if self.level <= 3 else COLOR_ECO)
            s = isz / 48
            bw, bh, gap = max(1, round(4 * s)), max(2, round(10 * s)), max(1, round(2 * s))
            used = bw * 5 + gap * 4
            x0 = ix + (isz - used) / 2
            y0 = iy + isz + max(2, round(3 * s))
            for i in range(5):
                c = QColor(col)
                if i >= self.level:
                    c.setAlpha(72)
                p.fillRect(QRectF(x0 + i * (bw + gap), y0, bw, bh), c)
        p.setPen(QColor(FORE_MAIN))
        tx = ix + isz + 6
        p.drawText(QRectF(tx, 0, self.width() - tx - 4, self.height()), Qt.AlignCenter | Qt.TextWordWrap,
                   self.caption)

    @staticmethod
    def badge(p, icon_file, color, ix, iy, isz):
        size = isz * 0.5
        x = ix + isz - size + size * 0.18
        y = iy + isz - size + size * 0.18
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawEllipse(QRectF(x, y, size, size))
        draw_icon(p, icon_file, QRectF(x + size * 0.12, y + size * 0.12, size * 0.76, size * 0.76))


def set_combo_items(c: QComboBox, items):
    c.blockSignals(True)
    c.clear()
    c.addItems(list(items))
    c.blockSignals(False)
