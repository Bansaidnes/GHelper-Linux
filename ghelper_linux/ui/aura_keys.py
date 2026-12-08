"""Per-key colour editor for Aura Custom mode (G-Helper app/AuraKeys.cs + AuraKeys.Designer.cs, app/UI/KeyGrid.cs):
paint colour, a 14-colour palette, Fill All, an optional layout picker, and the keyboard grid where a click
paints a key (keys whose LEDs repeat under one legend, like Space or Backspace, are merged as upstream does)."""
from __future__ import annotations

import logging

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from ..backend import aura_layouts as L
from ..backend.aura import lighting
from .aura_widgets import DualColorButton, pick_color
from .theme import BUTTON_MAIN, FORE_MAIN, RButton, combo, px
from .windows import register

log = logging.getLogger("ghelper")
PALETTE = [(0, 0, 0), (255, 255, 255), (255, 0, 0), (255, 128, 0), (255, 255, 0), (128, 255, 0), (0, 255, 0),
           (0, 255, 255), (0, 128, 255), (0, 0, 255), (128, 0, 255), (255, 0, 255), (255, 0, 128), (128, 128, 128)]
GRAY = (128, 128, 128)


class KeyGrid(QWidget):
    """KeyGrid.Build / Key_Paint / Key_Click on one painted widget."""
    painted = Signal()

    def __init__(self, rows, targets, colors, multi_layout=-1):
        super().__init__()
        self.colors = list(colors)
        self.targets = list(targets)
        self.paint_color = (255, 255, 255)
        self.keys: list[dict] = []          # {rect, text, led, span}
        unit = px(84)
        gap = px(4)
        self.border = max(2, px(2))
        led = 0
        width = y = 0.0
        for row in rows:
            x = 0.0
            prev = None
            for d in row:
                x += d.gap * unit
                text = L.legend(d.name, multi_layout)
                if prev is not None and d.gap == 0 and prev["text"] != "" and d.name != "Lightbar" \
                        and text == prev["text"]:
                    r = prev["rect"]
                    prev["rect"] = QRectF(r.x(), r.y(), int(x + d.width * unit) - r.x() - gap, r.height())
                    prev["span"] += 1
                    x += d.width * unit
                    led += 1
                    continue
                k = {"rect": QRectF(int(x), int((y + d.top) * unit), int(d.width * unit) - gap,
                                    int(d.height * unit) - gap), "text": text, "led": led, "span": 1}
                self.keys.append(k)
                x += d.width * unit
                led += 1
                prev = k
            width = max(width, x)
            y += min(1.0, max((d.top + d.height for d in row), default=1.0))
        self.setFixedSize(int(width), int(y * unit))
        self.font_ = QFont()
        self.font_.setPixelSize(max(6, int(unit * 0.245)))

    def target(self, led):
        return self.targets[led] if led < len(self.targets) else led

    def key_color(self, led):
        t = self.target(led)
        return self.colors[t] if 0 <= t < len(self.colors) else GRAY

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(self.font_)
        radius = max(1, px(6))
        for k in self.keys:
            r = k["rect"].adjusted(self.border / 2, self.border / 2, -self.border / 2, -self.border / 2)
            p.setPen(QPen(QColor(*self.key_color(k["led"])), self.border))
            p.setBrush(QColor(BUTTON_MAIN))
            p.drawRoundedRect(r, radius, radius)
            p.setPen(QColor(FORE_MAIN))
            p.drawText(k["rect"], Qt.AlignCenter, k["text"])

    def mousePressEvent(self, e):
        pos = e.position()
        for k in self.keys:
            if k["rect"].contains(pos):
                changed = False
                for i in range(k["span"]):
                    t = self.target(k["led"] + i)
                    if 0 <= t < len(self.colors) and tuple(self.colors[t]) != tuple(self.paint_color):
                        self.colors[t] = tuple(self.paint_color)
                        changed = True
                if changed:
                    self.update()
                    self.painted.emit()
                return

    def fill(self):
        self.colors = [tuple(self.paint_color)] * len(self.colors)
        self.update()
        self.painted.emit()


class AuraKeysWindow(QWidget):
    def __init__(self, ctl, anchor=None):
        super().__init__()
        self.ctl = ctl
        self.anchor = anchor
        self.lt = lighting(ctl)
        self.setWindowTitle("Laptop Keyboard")
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        root = QVBoxLayout(self)
        root.setContentsMargins(px(24), px(24), px(24), px(24))
        root.setSpacing(px(24))

        rows, targets = self.lt.key_layout()
        self.grid = KeyGrid(rows, targets, self.lt.key_colors(), L.culture_layout())
        self.grid.paint_color = self.lt.color1()

        top = QHBoxLayout()
        top.setSpacing(px(20))
        self.btn_paint = DualColorButton("Color")                  # buttonPaintColor 180x50
        self.btn_paint.setFixedSize(px(180), px(50))
        self.btn_paint.set_swatch(self.grid.paint_color)
        self.btn_paint.clicked.connect(self.pick_paint)
        top.addWidget(self.btn_paint)
        pal = QHBoxLayout()                                        # panelPalette: 40 px swatches, 4 px gap
        pal.setSpacing(px(4))
        for c in PALETTE:
            b = QPushButton()
            b.setFixedSize(px(40), px(40))
            b.setStyleSheet(f"QPushButton {{ background: rgb{c}; border: 1px solid #373737; border-radius: 0; }}")
            b.clicked.connect(lambda _=False, c=c: self.set_paint(c))
            pal.addWidget(b)
        top.addLayout(pal)
        top.addStretch(1)
        self.btn_fill = RButton("  Fill All", secondary=True, radius=2, height=px(50))   # buttonFillAll 180x50
        self.btn_fill.setFixedWidth(px(180))
        self.btn_fill.clicked.connect(self.grid.fill)
        top.addWidget(self.btn_fill)
        root.addLayout(top)

        if ctl.cfg.get("aura_layout"):                             # comboBoxLayout only when a layout is forced
            self.combo_layout = combo()
            self.combo_layout.setFixedWidth(px(378))
            self.combo_layout.addItem("(auto)", None)
            for n in L.laptop_names():
                self.combo_layout.addItem(n, n)
            self.combo_layout.setCurrentIndex(max(0, self.combo_layout.findData(ctl.cfg.get("aura_layout"))))
            self.combo_layout.currentIndexChanged.connect(self.set_layout)
            root.addWidget(self.combo_layout)

        root.addWidget(self.grid)
        self.grid.painted.connect(self.on_painted)
        self.apply_timer = QTimer(self)          # coalesce quick clicks into one frame, on the UI thread
        self.apply_timer.setSingleShot(True)
        self.apply_timer.setInterval(30)
        self.apply_timer.timeout.connect(self.apply)
        self.adjustSize()

    def showEvent(self, e):
        """AuraKeys_Shown: dock to the left of the main window."""
        super().showEvent(e)
        a = self.anchor
        if a is not None and a.isVisible():
            top = a.y() + a.height() - self.height() if self.height() > a.height() else a.y()
            self.move(a.x() - self.frameGeometry().width() - 5, top)

    def set_paint(self, c):
        self.grid.paint_color = tuple(c)
        self.btn_paint.set_swatch(tuple(c))

    def pick_paint(self):
        rgb = pick_color(self, self.grid.paint_color, "Paint colour")
        if rgb:
            self.set_paint(rgb)

    def set_layout(self, _i):
        name = self.combo_layout.currentData()
        if name:
            self.ctl.cfg["aura_layout"] = name
        else:
            self.ctl.cfg.pop("aura_layout", None)
        self.ctl.save()
        self.lt._family = None                  # key_layout depends on the layout name
        self.close()

    def on_painted(self):
        """KeyGrid_Painted: store, then apply (upstream runs it as a Task; here one coalesced frame on the UI
        thread, so D-Bus and hidraw writes never interleave with the lighting service)."""
        self.lt.store_key_colors(list(self.grid.colors))
        self.apply_timer.start()

    def apply(self):
        try:
            self.lt.apply_keys(list(self.grid.colors))
        except Exception as e:  # noqa: BLE001
            log.warning("aura keys: %s", e)


register("aura_keys", lambda ctl: AuraKeysWindow(ctl))
