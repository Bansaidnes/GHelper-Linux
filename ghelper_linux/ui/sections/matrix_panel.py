"""panelMatrix (app/Settings.Designer.cs): title, brightness combo, running-mode combo and the button that
opens the Matrix / Slash window. G-Helper uses one panel for both devices; MatrixSection and SlashSection
are its two faces, and each hides itself when the laptop has the other (or neither)."""
from __future__ import annotations

from ...backend import anime as am
from ...backend import slash as sl
from ...services.matrix import BRIGHTNESS, control
from ..theme import RButton, combo, px, title_row
from .base import Section, cell, panel, table


class MatrixPanel(Section):
    TITLE, ICON, BUTTON = "Anime Matrix", "icons8-matrix-32.png", "Picture / Gif"
    MODES: list[str] = am.RUNNING_LABELS

    def __init__(self, win):
        super().__init__(win)
        self.mc = control(self.ctl)
        w, lay = panel(px(20), px(20), px(20), px(11))             # Padding(20, 20, 20, 11)
        self.title, _ = title_row(self.ICON, self.TITLE)
        lay.addWidget(self.title)
        g = table(3, spacing=0, pad=px(3))
        self.combo_level = combo(px(40))
        self.combo_level.addItems(BRIGHTNESS)
        self.combo_mode = combo(px(40))
        self.combo_mode.addItems(self.MODES)
        self.button = RButton(self.BUTTON, None, secondary=True, radius=2, height=px(48))
        self.button.clicked.connect(self.on_button)
        g.addWidget(cell(self.combo_level, px(7), px(8), px(7), px(4)), 0, 0)
        g.addWidget(cell(self.combo_mode, px(7), px(8), px(7), px(4)), 0, 1)
        g.addWidget(cell(self.button, px(4), px(4), px(4), px(4)), 0, 2)
        lay.addLayout(g)
        self.lay.addWidget(w)
        self.refresh()
        self.combo_level.activated.connect(self.mc.set_brightness)
        self.combo_mode.activated.connect(self.set_mode)

    def refresh(self):
        if not self.mc.valid:
            return
        for c, v in ((self.combo_level, self.mc.brightness), (self.combo_mode, self.mc.running)):
            c.blockSignals(True)
            c.setCurrentIndex(max(0, min(v, c.count() - 1)))
            c.blockSignals(False)

    def set_mode(self, i):
        try:
            self.mc.set_running(i)
        except Exception as e:  # noqa: BLE001
            self.win.err("Changing the matrix mode", e)

    def on_button(self):
        raise NotImplementedError


class MatrixSection(MatrixPanel):
    def present(self) -> bool:
        return self.mc.matrix is not None                 # InitMatrix: no device -> panel hidden

    def on_button(self):
        from ..matrix import toggle_window
        toggle_window(self)

    def set_mode(self, i):
        super().set_mode(i)
        if i == am.TEXT:                                   # selecting Text opens the editor
            from ..matrix import open_window
            open_window(self)


class SlashSection(MatrixPanel):
    TITLE, ICON, BUTTON = "Slash Lighting", "slash-32.png", "Slash"
    MODES = sl.LABELS

    def __init__(self, win):
        super().__init__(win)
        self.mc.audio_level.connect(self.visualise_audio)

    def present(self) -> bool:
        return self.mc.slash is not None

    def on_button(self):
        self.win.open_slash()

    def visualise_audio(self, level: float):
        n = int(round(level / 6))
        self.title.label.setText("Slash Lighting: " + "|" * n if self.mc.running == sl.IDX["Audio"] else "Slash Lighting")
