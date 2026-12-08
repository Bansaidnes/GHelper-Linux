"""panelAlly: controller mode, keyboard backlight and the Controller (Handheld) window button, plus FPS limit
and Auto TDP.

Upstream puts FPS Limit / AutoTDP / Overlay into tableAMD inside the GPU panel (Ally branch); here they are a
second row of this panel so the GPU section stays untouched. The Overlay button (AMD overlay) has no Linux
counterpart and is not shown."""
from __future__ import annotations

import logging



from ...services.ally import control
from ..theme import RButton, px, tip, title_row
from .base import Section, cell, panel, table

log = logging.getLogger("ghelper")


class AllySection(Section):
    def __init__(self, win):
        super().__init__(win)
        self.ac = control(self.ctl)
        w, lay = panel(px(20), px(20), px(20), 0)                 # Padding(20, 20, 20, 0)
        hdr, _ = title_row("icons8-controller-32.png", "Ally Controller")
        lay.addWidget(hdr)
        self.note = tip()
        self.note.setContentsMargins(px(8), 0, 0, px(8))
        lay.addWidget(self.note)
        h = px(80)
        g = table(3)
        g.setContentsMargins(px(8), px(4), px(8), px(4))
        self.b_mode = RButton("Auto", "icons8-game-controller-48.png", layout="before", height=h)
        self.b_light = RButton("100%", "backlight.png", layout="before", height=h)
        self.b_ctrl = RButton("Controller", "icons8-controls-32.png", secondary=True, layout="before", height=h)
        for i, b in enumerate((self.b_mode, self.b_light, self.b_ctrl)):
            g.addWidget(cell(b, px(4), px(4), px(4), px(4)), 0, i)
        lay.addLayout(g)
        g2 = table(3)
        g2.setContentsMargins(px(8), px(4), px(8), px(4))
        self.b_fps = RButton("FPS Limit OFF", "icons8-animation-32.png", layout="before", height=h)
        self.b_tdp = RButton("AutoTDP", "icons8-gauge-32.png", accent="turbo", layout="before", height=h,
                            checkable=True)
        g2.addWidget(cell(self.b_fps, px(4), px(4), px(4), px(4)), 0, 0)
        g2.addWidget(cell(self.b_tdp, px(4), px(4), px(4), px(4)), 0, 1)
        self.row2 = g2
        lay.addLayout(g2)
        self.lay.addWidget(w)
        self.b_mode.clicked.connect(self.ac.toggle_mode)
        self.b_light.clicked.connect(self.ac.toggle_backlight)
        self.b_ctrl.clicked.connect(self.open_handheld)
        self.b_fps.clicked.connect(self.ac.toggle_fps)
        self.b_tdp.clicked.connect(self.ac.toggle_auto_tdp)
        self.ac.changed.connect(self.refresh)

    def present(self) -> bool:
        return self.ac.present()

    def open_handheld(self):
        from ..handheld import open_window
        open_window(self, toggle=True)

    def refresh(self):
        try:
            who = self.ac.deferred()
            self.note.setVisible(bool(who))
            if who:
                self.note.setText(f"The controller is managed by {who}; G-Helper does not change it.")
            for b in (self.b_mode, self.b_ctrl):
                b.setVisible(not who)
            self.b_mode.setText(self.ac.mode_text())
            bl = self.ac.backlight()
            self.b_light.setVisible(bl is not None)
            if bl is not None:
                from ...backend.ally import backlight_text
                self.b_light.setText(backlight_text(bl))
            fps = self.ac.fps_available()
            self.b_fps.setVisible(fps)
            self.b_fps.setText(self.ac.fps_text())
            tdp = self.ac.auto_tdp_available()
            self.b_tdp.setVisible(tdp)
            self.b_tdp.setChecked(self.ac.auto_tdp)
        except Exception:  # noqa: BLE001
            log.exception("ally panel")



