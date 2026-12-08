"""panelKeyboard: Aura mode, colour and the Extra window."""
from __future__ import annotations

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog

from ...backend import asusd
from ..theme import ColorButton, RButton, combo, px, tip, title_row
from .base import Section, cell, panel, table


class KeyboardSection(Section):
    def __init__(self, win):
        super().__init__(win)
        w, lay = panel(px(20), px(20), px(20), 0)                  # Padding(20, 20, 20, 0)
        hdr, _ = title_row("icons8-keyboard-32.png", "Laptop Keyboard")
        lay.addWidget(hdr)
        g = table(3, spacing=0)
        self.combo = combo()
        self.btn_color = ColorButton("Color")
        self.btn_color.clicked.connect(self.pick_color)
        self.btn_extra = RButton("Extra", "icons8-settings-32.png", secondary=True, radius=2, layout="before",
                                 height=px(48))
        self.btn_extra.clicked.connect(win.open_extra)
        g.addWidget(cell(self.combo, px(7), px(7), px(7), px(4)), 0, 0)
        g.addWidget(cell(self.btn_color, px(4), px(4), px(4), px(4)), 0, 1)
        g.addWidget(cell(self.btn_extra, px(4), px(4), px(4), px(4)), 0, 2)
        lay.addLayout(g)
        self.lab_backlight = tip()                                 # labelBacklight 34
        self.lab_backlight.setFixedHeight(px(34))
        self.lab_backlight.setContentsMargins(px(4), 0, px(4), 0)
        lay.addWidget(self.lab_backlight)
        self.lay.addWidget(w)
        aura = self.ctl.aura
        has_aura = bool(aura.path) and not self.ctl.model.no_aura   # AppConfig.NoAura(): hide the Aura combo
        if has_aura:
            try:
                for m in aura.supported_modes():
                    self.combo.addItem(asusd.AURA_MODES.get(m, f"Mode {m}"), m)
            except asusd.AsusdError:
                has_aura = False
        self.combo.setVisible(has_aura)
        self.btn_color.setVisible(has_aura)
        self.combo.currentIndexChanged.connect(self.set_mode)

    def refresh(self):
        if not self.combo.isVisible() and not self.ctl.aura.path:
            return
        try:
            st = self.ctl.aura.state()
        except asusd.AsusdError:
            return
        self.combo.blockSignals(True)
        self.combo.setCurrentIndex(max(0, self.combo.findData(st.mode)))
        self.combo.blockSignals(False)
        self.btn_color.set_swatch(tuple(st.colour1), None)

    def set_mode(self, _i):
        try:
            st = self.ctl.aura.state()
            self.ctl.aura.set(self.combo.currentData(), st.colour1, st.colour2, st.speed, st.direction)
        except asusd.AsusdError as e:
            self.win.err("Changing keyboard mode", e)

    def pick_color(self):
        try:
            st = self.ctl.aura.state()
        except asusd.AsusdError as e:
            return self.win.err("Reading keyboard colour", e)
        c = QColorDialog.getColor(QColor(*st.colour1), self, "Keyboard colour")
        if not c.isValid():
            return
        rgb = (c.red(), c.green(), c.blue())
        try:
            self.ctl.aura.set(st.mode, rgb, st.colour2, st.speed, st.direction)
            self.btn_color.set_swatch(rgb, None)
        except asusd.AsusdError as e:
            self.win.err("Changing keyboard colour", e)
