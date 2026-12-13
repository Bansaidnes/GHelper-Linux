"""Handheld window (app/Handheld.cs + Handheld.Designer.cs): button bindings with primary / secondary action and
turbo repeat, stick and trigger deadzones, vibration strength, Disable Controller, Enhanced Vibration (Xbox Ally).
Designer values are 192 DPI, px() halves them."""
from __future__ import annotations

import logging

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QCheckBox, QComboBox, QLabel, QWidget

from ..backend import ally as be
from ..services.ally import control
from .theme import Combo, Picture, RButton, TrackBar, icon, px

log = logging.getLogger("ghelper")

# (name, designer x, y) of the 18 binding buttons on the Ally picture (147 x 55 each)
BUTTON_POS = {"lb": (20, 25), "lt": (20, 88), "du": (20, 151), "dd": (20, 214), "dl": (20, 277), "dr": (20, 340),
              "ls": (20, 403), "vb": (175, 26), "m2": (330, 26), "m1": (897, 26), "mb": (1052, 26),
              "rb": (1209, 25), "rt": (1209, 88), "x": (1209, 151), "y": (1209, 214), "a": (1209, 277),
              "b": (1209, 340), "rs": (1209, 403)}
BUTTON_TEXT = {"lb": "LBumper", "lt": "LTrigger", "du": "DpadUp", "dd": "DpadDown", "dl": "DpadLeft",
               "dr": "DpadRight", "ls": "LStick", "vb": "View", "m2": "M2", "m1": "M1", "mb": "Menu", "rb": "RBumper",
               "rt": "RTrigger", "x": "X", "y": "Y", "a": "A", "b": "B", "rs": "RStick"}
BUTTON_LABEL = dict(be.HANDHELD_BUTTONS)

# deadzone panels: (config prefix, title, icon, designer x of panel, y of panel, icon x/y, title x/y)
DEADZONES = [("ls", "Left Stick Deadzones", "icons8-joystick-32.png", 0, 0, 20, 13, 56, 13),
             ("lt", "Left Trigger Deadzones", "icons8-xbox-lt-32.png", 0, 124, 20, 14, 60, 14),
             ("rs", "Right Stick Deadzones", "icons8-joystick-32.png", 690, 0, 16, 14, 56, 14),
             ("rt", "Right Trigger Deadzones", "icons8-xbox-rt-32.png", 690, 124, 16, 18, 56, 16)]


def _label(parent, text, x, y, bold=False, gray=False):
    lab = QLabel(text, parent)
    f = QFont(lab.font())
    f.setBold(bold)
    lab.setFont(f)
    if gray:
        lab.setObjectName("gray")
    lab.move(px(x), px(y))
    lab.adjustSize()
    return lab


def _pic(parent, name, x, y):
    p = Picture(name)
    p.setParent(parent)
    p.move(px(x), px(y))
    return p


def _combo(parent, x, y, w):
    c = Combo(parent)
    c.setGeometry(px(x), px(y), px(w), px(40))
    return c


class HandheldWindow(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.ac = control(ctl)
        self.cfg = self.ac.cfg
        self.anchor: QWidget | None = None
        self.active = ""
        self.buttons: dict[str, RButton] = {}
        self._updating = False
        self.setWindowTitle("Controller")
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        xbox = ctl.model.is_xbox_ally
        self.setFixedSize(px(1400), px(919 + (90 if xbox else 0)))
        self.setStyleSheet("QWidget#gray { color: #8c8c8c; }")

        # ---- panelBindings (10, 10) 1380 x 517
        pb = QWidget(self)
        pb.setGeometry(px(10), px(10), px(1380), px(517))
        pic = QLabel(pb)
        pic.setGeometry(px(174), px(85), px(1028), px(424))
        dpr = self.devicePixelRatioF()
        src = icon("ally.png").pixmap(QSize(1456, 600))          # tinted like every upstream glyph
        pm = src.scaled(pic.size() * dpr, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        pm.setDevicePixelRatio(dpr)
        pic.setPixmap(pm)
        pic.setAlignment(Qt.AlignCenter)
        for key, (x, y) in BUTTON_POS.items():
            b = RButton(BUTTON_TEXT[key], None, secondary=True, checkable=True, height=px(55))
            b.setParent(pb)
            b.setGeometry(px(x), px(y), px(147), px(55))
            b.clicked.connect(lambda _c=False, k=key: self.select(k))
            self.buttons[key] = b
            self.visualise(key)
        self.panel_binding = pbp = QWidget(pb)
        pbp.setGeometry(px(397), px(192), px(583), px(203))
        pbp.setAutoFillBackground(True)
        pbp.hide()
        self.lab_binding = _label(pbp, "Binding", 8, 15, bold=True)
        _label(pbp, "Primary", 8, 65)
        _label(pbp, "Secondary", 8, 123)
        _label(pbp, "Repeat (ms)", 429, 14, gray=True)
        self.combo_primary = _combo(pbp, 138, 60, 295)
        self.combo_secondary = _combo(pbp, 138, 121, 295)
        self.turbo_primary = _combo(pbp, 441, 60, 127)
        self.turbo_secondary = _combo(pbp, 441, 121, 127)
        for c in (self.combo_primary, self.combo_secondary):
            self.fill_bindings(c)
            c.currentIndexChanged.connect(lambda _i, c=c: self.binding_changed(c))
        for c in (self.turbo_primary, self.turbo_secondary):
            for ms in be.TURBO_CHOICES:
                c.addItem("Off" if ms == 0 else str(ms), ms)
            c.currentIndexChanged.connect(lambda _i, c=c: self.turbo_changed(c))
        pbp.raise_()

        # ---- panelDeadzones (10, 527) 1380 x 258
        pd = QWidget(self)
        pd.setGeometry(px(10), px(527), px(1380), px(258))
        self.tracks: dict[str, TrackBar] = {}
        self.dz_labels: dict[str, QLabel] = {}
        for pre, title, ic, ox, oy, ix, iy, tx, ty in DEADZONES:
            _pic(pd, ic, ox + ix, oy + iy)
            _label(pd, title, ox + tx, oy + ty)
            self.dz_labels[pre] = _label(pd, "0 - 100%", ox + 492, oy + 13, bold=True)
            lo = TrackBar(0, 50, 1, 5)
            hi = TrackBar(50, 100, 1, 5)
            for t, name, x in ((lo, pre + "_min", 5), (hi, pre + "_max", 340)):
                t.setParent(pd)
                t.setGeometry(px(ox + x), px(oy + 48), px(345), px(90))
                t.setValue(int(self.cfg.get(name, 0 if name.endswith("min") else 100)))
                t.valueChanged.connect(lambda _v, p=pre: self.deadzone_moved(p))
                t.sliderReleased.connect(self.ac.deadzones_changed)
                t.actionTriggered.connect(lambda _a: self.ac.deadzones_changed())
                self.tracks[name] = t
            self.dz_text(pre)

        # ---- panelVibra (10, 785) 1380 x 124
        pv = QWidget(self)
        pv.setGeometry(px(10), px(785), px(1380), px(124 + (90 if xbox else 0)))
        _pic(pv, "icons8-soonvibes-32.png", 13, 14)
        _label(pv, "Vibration Strength", 54, 14)
        self.lab_vibra = _label(pv, "100%", 498, 14, bold=True)
        self.track_vibra = TrackBar(0, 100, 1, 5)
        self.track_vibra.setParent(pv)
        self.track_vibra.setGeometry(px(6), px(48), px(679), px(90))
        self.track_vibra.setValue(int(self.cfg.get("vibra", 100)))
        self.track_vibra.valueChanged.connect(self.vibra_moved)
        self.track_vibra.sliderReleased.connect(self.ac.deadzones_changed)
        self.vibra_text()
        self.check_controller = QCheckBox("Disable Controller", pv)
        self.check_controller.move(px(897), px(40))
        self.check_controller.setChecked(bool(self.cfg.get("controller_disabled")))
        self.check_controller.toggled.connect(self.ac.set_disabled)
        self.check_vibra = QCheckBox("Enhanced Vibration", pv)
        self.check_vibra.move(px(13), px(130))
        self.check_vibra.setChecked(bool(self.cfg.get("vibra_enhanced")))
        self.check_vibra.setVisible(xbox)
        self.check_vibra.toggled.connect(self.ac.set_enhanced_vibration)
        self.b_reset = RButton("Reset", None, secondary=True, height=px(50))
        self.b_reset.setParent(pv)
        self.b_reset.setGeometry(px(1191), px(38), px(165), px(50))
        self.b_reset.clicked.connect(self.reset)
        for w in (self.check_controller, self.check_vibra):
            w.adjustSize()

    # ------------------------------------------------------------ bindings
    def fill_bindings(self, c: QComboBox):
        for group, items in be.BINDING_GROUPS:
            if group:
                c.addItem(group, None)
                it = c.model().item(c.count() - 1)
                f = it.font()
                f.setBold(True)
                it.setFont(f)
                it.setFlags(Qt.NoItemFlags)
            for code, name in items:
                c.addItem(name, code)

    def has_binding(self, key: str) -> bool:
        return bool(self.cfg.get("bind_" + key) or self.cfg.get("bind2_" + key))

    def visualise(self, key: str):
        b = self.buttons[key]
        b.setChecked(self.has_binding(key))

    def select(self, key: str):
        self.active = key
        for k in self.buttons:
            self.visualise(k)
        self.panel_binding.show()
        self.lab_binding.setText("Binding: " + BUTTON_LABEL[key])
        self.lab_binding.adjustSize()
        self._updating = True
        try:
            for c, name in ((self.combo_primary, "bind_"), (self.combo_secondary, "bind2_")):
                v = self.cfg.get(name + key, "")
                i = c.findData(v) if v else 0
                c.setCurrentIndex(i if i >= 0 else 0)
            for c, name in ((self.turbo_primary, "turbo_"), (self.turbo_secondary, "turbo2_")):
                i = c.findData(int(self.cfg.get(name + key, 0)))
                c.setCurrentIndex(i if i >= 0 else 0)
        finally:
            self._updating = False

    def binding_changed(self, c: QComboBox):
        if self._updating or not self.active:
            return
        code = c.currentData()
        if code is None:                         # group header: jump to its first item
            c.setCurrentIndex(c.currentIndex() + 1)
            return
        name = ("bind_" if c is self.combo_primary else "bind2_") + self.active
        if code != "":
            self.cfg[name] = code
        else:
            self.cfg.pop(name, None)
        self.visualise(self.active)
        self.ac.settings_changed()

    def turbo_changed(self, c: QComboBox):
        if self._updating or not self.active:
            return
        ms = int(c.currentData() or 0)
        name = ("turbo_" if c is self.turbo_primary else "turbo2_") + self.active
        if ms > 0:
            self.cfg[name] = ms
        else:
            self.cfg.pop(name, None)
        self.ac.settings_changed()

    # ------------------------------------------------------------ deadzones / vibration
    def dz_text(self, pre: str):
        lo, hi = self.tracks[pre + "_min"].value(), self.tracks[pre + "_max"].value()
        self.dz_labels[pre].setText(f"{lo} - {hi}%")
        self.dz_labels[pre].adjustSize()

    def deadzone_moved(self, pre: str):
        for n in ("_min", "_max"):
            self.cfg[pre + n] = self.tracks[pre + n].value()
        self.dz_text(pre)

    def vibra_text(self):
        self.lab_vibra.setText(f"{self.track_vibra.value()}%")
        self.lab_vibra.adjustSize()

    def vibra_moved(self, v):
        self.cfg["vibra"] = int(v)
        self.vibra_text()

    def reset(self):
        for name, t in self.tracks.items():
            t.setValue(0 if name.endswith("min") else 100)
        self.track_vibra.setValue(100)
        self.check_vibra.setChecked(False)
        for k in ("ls", "rs", "lt", "rt"):
            self.cfg.pop(k + "_min", None)
            self.cfg.pop(k + "_max", None)
        for k in ("vibra", "vibra_enhanced"):
            self.cfg.pop(k, None)
        for pre in ("ls", "rs", "lt", "rt"):
            self.dz_text(pre)
        self.vibra_text()
        self.ac.deadzones_changed()

    # ------------------------------------------------------------ position (Handheld_Shown)
    def position(self):
        if self.anchor is not None:
            g = self.anchor.frameGeometry()
            self.move(g.left() - self.frameGeometry().width() - 5, g.top())


def open_window(section, toggle=False):
    win = getattr(section, "handheld_window", None)
    if win is None:
        from .windows import create
        win = section.handheld_window = create("handheld", section.ctl)
        win.anchor = section.win
    if win.isVisible():
        if toggle:
            win.close()
        return win
    win.position()
    win.show()
    return win
