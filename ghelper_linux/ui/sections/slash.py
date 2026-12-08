"""panelMatrix as Slash Lighting: brightness, animation and the Slash settings window."""
from __future__ import annotations

from ...backend import asusd
from ..theme import RButton, combo, px, title_row
from .base import Section, cell, panel, table

SLASH_LEVELS = [("Off", 0), ("Dim", 85), ("Medium", 170), ("Bright", 255)]


class SlashSection(Section):
    def __init__(self, win):
        super().__init__(win)
        w, lay = panel(px(20), px(20), px(20), px(11))             # Padding(20, 20, 20, 11)
        hdr, _ = title_row("slash-32.png", "Slash Lighting")
        lay.addWidget(hdr)
        g = table(3, spacing=0, pad=px(3))
        self.combo_level = combo()
        for name, _v in SLASH_LEVELS:
            self.combo_level.addItem(name)
        self.combo_mode = combo()
        self.combo_mode.addItems(asusd.SLASH_MODES)
        btn = RButton("Slash", "icons8-settings-32.png", secondary=True, radius=2, layout="before", height=px(48))
        btn.clicked.connect(win.open_slash)
        g.addWidget(cell(self.combo_level, px(7), px(8), px(7), px(4)), 0, 0)
        g.addWidget(cell(self.combo_mode, px(7), px(8), px(7), px(4)), 0, 1)
        g.addWidget(cell(btn, px(4), px(4), px(4), px(4)), 0, 2)
        lay.addLayout(g)
        self.lay.addWidget(w)
        self.combo_mode.currentTextChanged.connect(self.set_mode)
        self.combo_level.currentIndexChanged.connect(self.set_level)

    def present(self) -> bool:
        return bool(self.ctl.slash.path)            # InitMatrix: no device -> panel hidden

    def refresh(self):
        if not self.ctl.slash.path:
            return
        try:
            self.combo_mode.blockSignals(True)
            self.combo_mode.setCurrentText(self.ctl.slash.mode())
            self.combo_mode.blockSignals(False)
            on, br = self.ctl.slash.get("Enabled"), self.ctl.slash.get("Brightness")
            lvl = 0 if not on else min(range(1, 4), key=lambda i: abs(SLASH_LEVELS[i][1] - br))
            self.combo_level.blockSignals(True)
            self.combo_level.setCurrentIndex(lvl)
            self.combo_level.blockSignals(False)
        except asusd.AsusdError:
            pass

    def set_mode(self, name):
        try:
            self.ctl.slash.set_mode(name)
        except asusd.AsusdError as e:
            self.win.err("Changing Slash animation", e)

    def set_level(self, i):
        try:
            if i == 0:
                self.ctl.slash.set("Enabled", False)
            else:
                self.ctl.slash.set("Enabled", True)
                self.ctl.slash.set("Brightness", SLASH_LEVELS[i][1])
        except asusd.AsusdError as e:
            self.win.err("Changing Slash brightness", e)
