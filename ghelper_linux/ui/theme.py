"""G-Helper's dark theme and custom controls, ported from app/UI (RForm, RButton, Slider, RComboBox,
RCheckBox, ControlHelper) so windows look 1:1.

G-Helper's forms are designed at 192 DPI (AutoScaleDimensions 192) and drawn 1:1 at 200 % scaling,
so a Designer value of N pixels is N/2 logical pixels here; px() does that conversion. Its icons are
32 px bitmaps drawn unscaled at 200 %, i.e. 16 logical px."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap,
                           QPolygonF)
from PySide6.QtWidgets import (QAbstractButton, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel,
                               QSizePolicy, QSlider, QWidget)

ICONS = Path(__file__).parent / "icons"

COLOR_ECO = "#06b48a"
COLOR_STANDARD = "#3aaeef"
COLOR_TURBO = "#ff2020"
COLOR_CUSTOM = "#ff8000"
COLOR_GRAY = "#a8a8a8"
BUTTON_MAIN = "#2e2e2e"
BUTTON_SECOND = "#242424"
FORM_BACK = "#1c1c1c"
FORE_MAIN = "#f0f0f0"
BORDER_MAIN = "#373737"
BORDER_SECOND = "#2a2a2a"
CHART_MAIN = "#232323"
CHART_GRID = "#464646"
CONTROL_DARK = "#a0a0a0"   # SystemColors.ControlDark (version / charge labels)
GRAY_TEXT = "#8c8c8c"      # SystemColors.GrayText as it reads on G-Helper's dark form
CHECK_ACCENT = "#0078d4"   # Windows dark-mode checkbox

FONT = '"Segoe UI", "Selawik", "Noto Sans"'


def px(designer: float) -> int:
    """Designer pixels (192 DPI) to logical pixels."""
    return int(designer / 2 + 0.5)


QSS = f"""
QWidget {{ background: {FORM_BACK}; color: {FORE_MAIN}; font-family: {FONT}; font-size: 12px; }}
QLabel {{ background: transparent; }}
QLabel#title {{ font-weight: bold; }}
QLabel#value {{ font-weight: bold; }}
QLabel#tip, QLabel#gray {{ color: {GRAY_TEXT}; }}
QLabel#dark {{ color: {CONTROL_DARK}; }}
QLabel#version {{ color: {CONTROL_DARK}; text-decoration: underline; }}
QFrame#header {{ background: {BUTTON_SECOND}; }}
QFrame#header QLabel, QFrame#header QWidget {{ background: transparent; }}
QComboBox {{
    background: {BUTTON_MAIN}; border: 1px solid {BORDER_MAIN}; border-radius: 3px;
    padding: 0px 4px 0px 5px; min-height: 0px;
}}
QComboBox::drop-down {{ border: none; width: 17px; }}
QComboBox::down-arrow {{ image: url({(ICONS / 'arrow.svg').as_posix()}); width: 8px; height: 5px; }}
QComboBox QAbstractItemView {{
    background: {BUTTON_MAIN}; border: 1px solid {BORDER_MAIN}; selection-background-color: {BORDER_MAIN};
    outline: 0;
}}
QComboBox:disabled {{ color: #6a6a6a; }}
QSpinBox {{ background: {BUTTON_MAIN}; border: 1px solid {BORDER_MAIN}; border-radius: 3px; padding: 0 2px; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0px; border: none; }}
QCheckBox {{ spacing: 5px; background: transparent; }}
QCheckBox::indicator {{ width: 13px; height: 13px; border: 1px solid #9a9a9a; border-radius: 3px; background: #262626; }}
QCheckBox::indicator:hover {{ border-color: #c0c0c0; }}
QCheckBox::indicator:checked {{
    background: {CHECK_ACCENT}; border-color: {CHECK_ACCENT}; image: url({(ICONS / 'check.svg').as_posix()});
}}
QCheckBox:disabled {{ color: #6a6a6a; }}
QCheckBox#applycheck {{
    background: {BUTTON_SECOND}; border: 1px solid {BORDER_SECOND}; border-radius: 2px; padding: 3px 8px;
}}
QToolTip {{ background: {BUTTON_MAIN}; color: {FORE_MAIN}; border: 1px solid {BORDER_MAIN}; }}
QPushButton {{ background: {BUTTON_SECOND}; border: 1px solid {BORDER_SECOND}; border-radius: 2px; padding: 2px 8px; }}
QPushButton:hover {{ background: #2c2c2c; }}
"""


_cache: dict[str, QIcon] = {}


def icon(name: str) -> QIcon:
    """Upstream icons are black glyphs; G-Helper tints them with the text colour in dark mode
    (ControlHelper.TintImage). .ico files (tray / app icons) are full colour and stay as they are."""
    if name in _cache:
        return _cache[name]
    path = str(ICONS / name)
    if name.endswith(".ico") or name == "app.png":
        ic = QIcon(path)
    else:
        src = QPixmap(path)
        out = QPixmap(src.size())
        out.fill(Qt.transparent)
        p = QPainter(out)
        p.drawPixmap(0, 0, src)
        p.setCompositionMode(QPainter.CompositionMode_SourceIn)
        p.fillRect(out.rect(), QColor(FORE_MAIN))
        p.end()
        ic = QIcon(out)
    _cache[name] = ic
    return ic


def draw_icon(p: QPainter, name: str, rect: QRectF, enabled=True):
    """Draw at device resolution so 16 px icons stay sharp at 150 %."""
    dpr = p.device().devicePixelRatioF() if p.device() else 1.0
    pm = icon(name).pixmap(QSize(int(rect.width()), int(rect.height())), dpr,
                           QIcon.Normal if enabled else QIcon.Disabled)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.drawPixmap(rect, pm, QRectF(pm.rect()))


class Picture(QWidget):
    """PictureBox with a Zoom-laid-out background image (16 x 16 logical)."""

    def __init__(self, name: str, size: int = 16):
        super().__init__()
        self.name = name
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WA_TranslucentBackground)

    def set_icon(self, name):
        self.name = name
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        draw_icon(p, self.name, QRectF(self.rect()))


def _shift(c: QColor, target: QColor, amount: float) -> QColor:
    return QColor(int(c.red() + (target.red() - c.red()) * amount),
                  int(c.green() + (target.green() - c.green()) * amount),
                  int(c.blue() + (target.blue() - c.blue()) * amount))


def _lighten(c: QColor, amount: float) -> QColor:
    return _shift(c, QColor(255, 255, 255), amount)


class RButton(QAbstractButton):
    """G-Helper RButton: flat rounded button, 1 px border at rest, a thick accent border plus a short
    accent gradient when activated. layout: 'above' (icon over text), 'before' (icon then text), 'text'."""

    ACCENTS = {"eco": COLOR_ECO, "standard": COLOR_STANDARD, "turbo": COLOR_TURBO, "custom": COLOR_CUSTOM,
               "gray": COLOR_GRAY}

    def __init__(self, text="", icon_name=None, secondary=False, accent="standard", radius=5,
                 layout=None, checkable=False, borderless=False, height=None):
        super().__init__()
        self.setText(text)
        self.icon_name = icon_name
        self.secondary = secondary
        self.accent = self.ACCENTS.get(accent, accent)
        self.radius = radius  # Designer BorderRadius
        self.layout_kind = layout or ("above" if icon_name else "text")
        self.borderless = borderless
        self.setCheckable(checkable)
        self.setCursor(Qt.ArrowCursor)
        self.setAttribute(Qt.WA_Hover)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        if height:
            self.setFixedHeight(height)

    def set_accent(self, accent):
        self.accent = self.ACCENTS.get(accent, accent)
        self.update()

    _kbd_focus = False

    def focusInEvent(self, e):
        self._kbd_focus = e.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason, Qt.ShortcutFocusReason)
        super().focusInEvent(e)

    def focusOutEvent(self, e):
        self._kbd_focus = False
        super().focusOutEvent(e)

    def setToolTip(self, tip):
        """Icon-only buttons are named by their tooltip for screen readers."""
        super().setToolTip(tip)
        if not self.text() and tip:
            self.setAccessibleName(tip.split("\n", 1)[0])

    def sizeHint(self):
        fm = self.fontMetrics()
        w = fm.horizontalAdvance(self.text().replace("&", "")) + 24 + (20 if self.icon_name else 0)
        return QSize(w, self.height() or 24)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        bg = QColor(BUTTON_SECOND if self.secondary else BUTTON_MAIN)
        if self.isEnabled():
            if self.isDown():
                bg = _shift(bg, QColor(255, 255, 255), 0.08)
            elif self.underMouse():
                bg = _shift(bg, QColor(255, 255, 255), 0.04)
        border = 2.5          # (5 px at 192 DPI) - RButton.borderSize
        rad = self.radius / 2 + 0.5
        path = QPainterPath()
        path.addRoundedRect(r, rad + border / 2, rad + border / 2)
        p.fillPath(path, bg)
        if self.isChecked() and not self.borderless:
            acc = QColor(self.accent)
            inner = r.adjusted(border / 2, border / 2, -border / 2, -border / 2)
            if self.isEnabled():
                g = QLinearGradient(0, inner.top(), 0, inner.bottom())
                top = QColor(acc)
                top.setAlpha(32)
                clear = QColor(acc)
                clear.setAlpha(0)
                g.setColorAt(0, top)
                g.setColorAt(0.2, clear)
                g.setColorAt(1, clear)
                ip = QPainterPath()
                ip.addRoundedRect(inner, rad, rad)
                p.fillPath(ip, g)
            pen_g = QLinearGradient(0, inner.top(), 0, inner.bottom())
            pen_g.setColorAt(0, _lighten(acc, 0.15))
            pen_g.setColorAt(0.5, acc)
            pen_g.setColorAt(1, acc)
            p.setPen(QPen(pen_g, border))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(inner, rad, rad)
        elif not self.borderless and self.isEnabled():
            dpr = self.devicePixelRatioF()
            w = 1 / dpr
            c = QColor(BORDER_SECOND if self.secondary else BORDER_MAIN)
            pen_g = QLinearGradient(0, 0, 0, r.height())
            pen_g.setColorAt(0, _lighten(c, 0.1))
            pen_g.setColorAt(1, c)
            p.setPen(QPen(pen_g, w))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(w / 2 + 0.5, w / 2 + 0.5, -w / 2 - 0.5, -w / 2 - 0.5), rad + 1, rad + 1)
        if self.hasFocus() and self._kbd_focus and self.isEnabled():
            ring = QColor(COLOR_STANDARD)       # keyboard focus (Tab) has to be visible; not after a mouse click
            ring.setAlpha(200)
            p.setPen(QPen(ring, 1.5, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(3, 3, -3, -3), rad, rad)
        # content
        p.setPen(QColor(FORE_MAIN) if self.isEnabled() else QColor("#6a6a6a"))
        text = self.text().replace("&", "")
        fm = self.fontMetrics()
        isz = 16
        if self.layout_kind == "above" and self.icon_name:
            th = fm.height()
            total = isz + 2 + th
            top = (r.height() - total) / 2
            draw_icon(p, self.icon_name, QRectF((r.width() - isz) / 2, top, isz, isz), self.isEnabled())
            p.drawText(QRectF(0, top + isz + 2, r.width(), th), Qt.AlignHCenter | Qt.AlignTop, text)
        elif self.layout_kind == "before" and self.icon_name:
            tw = fm.horizontalAdvance(text)
            gap = 3
            total = isz + gap + tw
            left = (r.width() - total) / 2
            draw_icon(p, self.icon_name, QRectF(left, (r.height() - isz) / 2, isz, isz), self.isEnabled())
            p.drawText(QRectF(left + isz + gap, 0, tw + 2, r.height()), Qt.AlignLeft | Qt.AlignVCenter, text)
        else:
            p.drawText(r, Qt.AlignCenter, text)


class UserSlider(QSlider):
    """Saving and applying hang on sliderReleased, which Qt sends only for the mouse: a change with the arrow keys or
    the wheel sends it too, a moment after the last step. The wheel only works on a slider that was clicked (see
    Combo)."""
    SETTLE_MS = 400

    def __init__(self, orientation=Qt.Horizontal):
        super().__init__(orientation)
        self.setFocusPolicy(Qt.StrongFocus)
        self.settle = QTimer(self)
        self.settle.setSingleShot(True)
        self.settle.setInterval(self.SETTLE_MS)
        self.settle.timeout.connect(self.sliderReleased.emit)

    def wheelEvent(self, e):
        if not self.hasFocus():
            e.ignore()                       # pass it on to the scrolling parent
            return
        before = self.value()
        super().wheelEvent(e)
        if self.value() != before:
            self.settle.start()

    def keyPressEvent(self, e):
        before = self.value()
        super().keyPressEvent(e)
        if self.value() != before:
            self.settle.start()


class Slider(UserSlider):
    """G-Helper's custom Slider (app/UI/Slider.cs): thin grey bar, accent fill, round thumb with a dark
    ring; clicking jumps to the spot. Height is 40 Designer px (20 logical)."""

    def __init__(self, lo=0, hi=100, step=1):
        super().__init__(Qt.Horizontal)
        self.setRange(lo, hi)
        self.setSingleStep(step)
        self.setPageStep(step)
        self.step = step
        self.setFixedHeight(20)
        self.setAttribute(Qt.WA_Hover)
        self.setMouseTracking(True)

    def _geom(self):
        h = self.height()
        rad = 0.4 * h
        bar_h = 0.15 * h
        return rad, QRectF(rad, (h - bar_h) / 2, self.width() - 2 * rad, bar_h)

    def _x(self, v):
        rad, bar = self._geom()
        span = max(1, self.maximum() - self.minimum())
        return bar.left() + bar.width() * (v - self.minimum()) / span

    def _value_at(self, x):
        rad, bar = self._geom()
        t = min(1.0, max(0.0, (x - bar.left()) / bar.width()))
        v = self.minimum() + t * (self.maximum() - self.minimum())
        return int(round(v / self.step) * self.step)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        rad, bar = self._geom()
        p.fillRect(bar, QColor(CHART_GRID))
        x = self._x(self.value())
        acc = QColor(COLOR_STANDARD if self.isEnabled() else "#5a5a5a")
        p.fillRect(QRectF(bar.left(), bar.top(), x - bar.left(), bar.height()), acc)
        cy = self.height() / 2
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(BUTTON_MAIN))
        p.drawEllipse(QPointF(x, cy), rad, rad)
        inner = 10 / 22 if self.isSliderDown() else (16 / 22 if self.underMouse() else 12 / 22)
        p.setBrush(acc)
        p.drawEllipse(QPointF(x, cy), rad * inner, rad * inner)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        self.setSliderDown(True)
        self.setValue(self._value_at(e.position().x()))
        self.update()

    def mouseMoveEvent(self, e):
        if self.isSliderDown():
            self.setValue(self._value_at(e.position().x()))
        self.update()

    def mouseReleaseEvent(self, e):
        if self.isSliderDown():
            self.setValue(self._value_at(e.position().x()))
            self.setSliderDown(False)
        self.update()


class TrackBar(UserSlider):
    """WinForms TrackBar with TickStyle.TopLeft, as used in G-Helper's Fans window: ticks above a light
    channel and a blue thumb pointing up at them. 90 Designer px tall (45 logical)."""

    def __init__(self, lo=0, hi=100, step=1, tick=5):
        super().__init__(Qt.Horizontal)
        self.setRange(lo, hi)
        self.setSingleStep(step)
        self.setPageStep(step)
        self.tick = tick
        self.setFixedHeight(px(90))
        self.setAttribute(Qt.WA_Hover)

    def set_tick(self, tick):
        self.tick = tick
        self.update()

    def _span(self):
        return 6.0, self.width() - 6.0

    def _x(self, v):
        a, b = self._span()
        return a + (b - a) * (v - self.minimum()) / max(1, self.maximum() - self.minimum())

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        a, b = self._span()
        track_y = 22.0
        # channel
        # RTrackBar repaints the native channel with chartGrid
        p.fillRect(QRectF(a, track_y - 2, b - a, 4), QColor(CHART_GRID))
        # ticks above (TopLeft)
        p.setPen(QPen(QColor("#9a9a9a"), 1))
        span = self.maximum() - self.minimum()
        n = span // self.tick if self.tick else 0
        if 0 < n <= 200:
            first = self.minimum() + (-self.minimum()) % self.tick if self.minimum() % self.tick else self.minimum()
            v = first
            while v <= self.maximum():
                x = round(self._x(v)) + 0.5
                p.drawLine(QPointF(x, 9), QPointF(x, 12))
                v += self.tick
        for v in (self.minimum(), self.maximum()):
            x = round(self._x(v)) + 0.5
            p.drawLine(QPointF(x, 8), QPointF(x, 12))
        # thumb: 11 x 21 pentagon pointing up
        x = self._x(self.value())
        acc = QColor("#0078d4")
        if not self.isEnabled():
            acc = QColor("#6a6a6a")
        elif self.isSliderDown():
            acc = QColor("#cccccc")
        elif self.underMouse():
            acc = QColor("#1a90ff")
        w, top, bot = 5.5, track_y - 10, track_y + 10
        poly = QPolygonF([QPointF(x, top), QPointF(x + w, top + 5), QPointF(x + w, bot),
                          QPointF(x - w, bot), QPointF(x - w, top + 5)])
        p.setPen(Qt.NoPen)
        p.setBrush(acc)
        p.drawPolygon(poly)

    def _value_at(self, x):
        a, b = self._span()
        t = min(1.0, max(0.0, (x - a) / (b - a)))
        v = self.minimum() + t * (self.maximum() - self.minimum())
        s = self.singleStep() or 1
        return int(round(v / s) * s)

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        self.setSliderDown(True)
        self.setValue(self._value_at(e.position().x()))

    def mouseMoveEvent(self, e):
        if self.isSliderDown():
            self.setValue(self._value_at(e.position().x()))

    def mouseReleaseEvent(self, _e):
        if self.isSliderDown():
            self.setSliderDown(False)
        self.update()


class ColorButton(RButton):
    """RColorButton: RButton with the Aura colour swatch(es) drawn at the right edge."""

    def __init__(self, text):
        super().__init__(text, radius=2, height=px(48))
        self.swatch = None
        self.swatch2 = None

    def set_swatch(self, rgb, rgb2=None):
        self.swatch, self.swatch2 = rgb, rgb2
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.swatch:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height()
        size = round(h * 0.45)
        margin = (h - size) // 2
        x = self.width() - margin - size
        for rgb in (self.swatch, self.swatch2):
            if not rgb:
                continue
            p.setPen(QPen(QColor(BORDER_MAIN), 1))
            p.setBrush(QColor(*rgb))
            p.drawRoundedRect(QRectF(x, margin, size, size), 2, 2)
            x -= size + 3


class Combo(QComboBox):
    """A combo box the mouse wheel only changes once it has been clicked: Qt's own changes its value under a
    wheel scroll that only meant to scroll the window (a scroll up through Extra can set the game mode to Silent)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)

    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()                       # pass it on to the scrolling parent


def combo(height=20) -> QComboBox:
    """RComboBox: 40 Designer px tall."""
    c = Combo()
    c.setFixedHeight(height)
    return c


def title_row(icon_name: str, text: str, right_text=True) -> tuple[QWidget, QLabel]:
    """Settings panel title (panelXTitle, 40 Designer px): 16 px picture at x=4, bold label at x=20,
    sensor label right-aligned (TextAlign TopRight)."""
    w = QWidget()
    w.setFixedHeight(px(40))
    lay = QHBoxLayout(w)
    lay.setContentsMargins(px(8), 0, 0, 0)
    lay.setSpacing(1)
    pic = Picture(icon_name)
    t = QLabel(text)
    t.setObjectName("title")
    right = QLabel("")
    right.setObjectName("sensor")
    right.setAlignment(Qt.AlignRight | Qt.AlignTop)
    lay.addWidget(pic, 0, Qt.AlignTop)
    lay.addWidget(t, 0, Qt.AlignTop)
    lay.addStretch(1)
    lay.addWidget(right, 0, Qt.AlignTop)
    w.pic, w.label = pic, t
    return w, right


def fans_title(icon_name: str, text: str) -> tuple[QWidget, QLabel]:
    """Fans window section title (panelTitleX, 60 Designer px): picture at (10,18), label at (46,18)."""
    w = QWidget()
    w.setFixedHeight(px(60))
    lay = QHBoxLayout(w)
    lay.setContentsMargins(px(10), px(18), 0, 0)
    lay.setSpacing(px(4))
    pic = Picture(icon_name)
    t = QLabel(text)
    t.setObjectName("title")
    lay.addWidget(pic, 0, Qt.AlignTop)
    lay.addWidget(t, 0, Qt.AlignTop)
    lay.addStretch(1)
    w.label = t
    return w, t


class HeaderBar(QFrame):
    """Extra / Slash section header (panelXHeader): full-width buttonSecond bar 51 Designer px tall,
    picture at x=21, bold label at x=56; optional control on the right."""

    def __init__(self, icon_name: str | None, text: str, right: QWidget | None = None):
        super().__init__()
        self.setObjectName("header")
        self.setFixedHeight(px(51))
        lay = QHBoxLayout(self)
        lay.setContentsMargins(px(21), 0, px(11), 0)
        lay.setSpacing(px(3))
        if icon_name:
            lay.addWidget(Picture(icon_name), 0, Qt.AlignVCenter)
        else:                                   # header with only a label (Slash): label at x = 21
            lay.setContentsMargins(px(21), 0, px(11), 0)
        self.label = QLabel(text)
        self.label.setObjectName("title")
        lay.addWidget(self.label, 0, Qt.AlignVCenter)
        lay.addStretch(1)
        if right is not None:
            lay.addWidget(right, 0, Qt.AlignVCenter)


def tip(text: str = "") -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("tip")
    lab.setWordWrap(True)
    return lab


def unavailable(widget: QWidget, reason: str):
    """A control whose backend failed at runtime: disable it and say why."""
    widget.setEnabled(False)
    widget.setToolTip(reason)


def enable(widget: QWidget, on: bool, reason: str = ""):
    """Enable or disable a control that is only off for a while (a setting elsewhere); while off its tooltip says
    why, and the normal tooltip comes back with it."""
    if widget.property("tip0") is None:
        widget.setProperty("tip0", widget.toolTip())
    widget.setEnabled(on)
    widget.setToolTip(widget.property("tip0") if on or not reason else reason)


def ui_font(px_size=12, bold=False) -> QFont:
    """Segoe UI 9 pt (12 px); Selawik is its metric-compatible stand-in on Linux."""
    f = QFont()
    f.setFamilies(["Segoe UI", "Selawik", "Noto Sans"])
    f.setPixelSize(px_size)
    f.setBold(bold)
    return f


def small_font(bold=True) -> QFont:
    f = ui_font()
    f.setPixelSize(10)  # 7.125 pt
    f.setBold(bold)
    return f


def apply_check(text: str) -> QCheckBox:
    """RCheckBox with a buttonSecond background (checkApplyPower / checkApplyFans)."""
    c = QCheckBox(text)
    c.setObjectName("applycheck")
    return c
