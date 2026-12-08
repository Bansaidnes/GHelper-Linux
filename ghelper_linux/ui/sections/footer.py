"""panelVersion + panelFooter: version link (opens Updates), Updates and Quit buttons."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QWidget

from ... import __version__
from ..theme import RButton, px
from .base import Section


class FooterSection(Section):
    def __init__(self, win):
        super().__init__(win)
        v = QWidget()                                              # panelVersion: MinimumSize 50, Padding(20, 5, 24, 5)
        v.setFixedHeight(px(50))
        row = QHBoxLayout(v)
        row.setContentsMargins(px(20) + px(5), px(5), px(24), px(5))
        self.lab_version = QLabel(f"Version: {__version__}")
        self.lab_version.setObjectName("version")
        self.lab_version.setCursor(Qt.PointingHandCursor)
        self.lab_version.mousePressEvent = lambda _e: win.open_updates()
        row.addWidget(self.lab_version)
        row.addStretch(1)
        self.lay.addWidget(v)

        w = QWidget()                                              # panelFooter: Padding(20, 10, 20, 20)
        g = QGridLayout(w)
        g.setHorizontalSpacing(px(8))
        for c in range(3):
            g.setColumnStretch(c, 1)
        g.setColumnMinimumWidth(3, px(27) - px(8))
        b_upd = RButton("Updates", "icons8-software-32-white.png", secondary=True, radius=2, layout="before",
                        height=px(48))
        b_upd.clicked.connect(win.open_updates)
        b_quit = RButton("Quit", "icons8-quit-32.png", secondary=True, radius=2, layout="before", height=px(48))
        b_quit.clicked.connect(win.quit_app)
        spacer = QWidget()
        spacer.setFixedHeight(px(48))
        g.addWidget(spacer, 0, 0)                                  # buttonDonate: see docs/NOT-PORTED.md
        g.addWidget(b_upd, 0, 1)
        g.addWidget(b_quit, 0, 2)
        g.setContentsMargins(px(20) + px(4), px(10) + px(5), px(20), px(20) + px(5))  # + button Margin(4, 5)
        self.lay.addWidget(w)
