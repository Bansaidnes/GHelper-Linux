"""panelGamma: Visual Mode (colour profile through the desktop's colour management)."""
from __future__ import annotations

from ...backend import display
from ..theme import combo, px, title_row
from .base import Section, cell, panel, table


class VisualSection(Section):
    def __init__(self, win):
        super().__init__(win)
        w, lay = panel(px(20), px(11), px(20), px(11))             # Padding(20, 11, 20, 11)
        hdr, _ = title_row("icons8-brightness-32.png", "Visual Mode")
        lay.addWidget(hdr)
        g = table(3, pad=px(3))
        self.combo = combo()
        try:   # the desktop layer reports which modes this desktop can do
            modes = display.visual_modes() if hasattr(display, "visual_modes") else list(display.VISUAL_MODES)
        except Exception:  # noqa: BLE001
            modes = []
        self.combo.addItems(modes)
        self.combo.setToolTip("Vivid: full native panel gamut\nsRGB: colour-accurate (desktop colour management)\n"
                              f"Eyecare: sRGB + warm night light ({display.EYECARE_K} K)")
        self.combo.currentTextChanged.connect(self.set_visual)
        g.addWidget(cell(self.combo, px(7), px(8), px(7), px(4)), 0, 0)
        lay.addLayout(g)
        self.lay.addWidget(w)

    def present(self) -> bool:
        return self.combo.count() > 0

    def refresh(self):
        try:
            cur = display.visual_mode()
        except Exception:  # noqa: BLE001
            return
        self.combo.blockSignals(True)
        self.combo.setCurrentText(cur)
        self.combo.blockSignals(False)

    def set_visual(self, name):
        try:
            display.set_visual_mode(name)
        except Exception as e:  # noqa: BLE001
            self.win.err("Changing visual mode", e)
