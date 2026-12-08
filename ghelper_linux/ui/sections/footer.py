"""panelVersion + panelFooter: version label (opens the releases page; turns red with "Download Update" when a newer
release exists), Updates and Quit buttons. Settings.SetVersionLabel / LabelVersion_Click / AutoUpdateControl."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QMessageBox, QWidget

from ... import __version__
from ...services.update_check import RELEASES_URL, UpdateChecker, label
from ..theme import COLOR_TURBO, RButton, px
from .base import Section

log = logging.getLogger("ghelper")


class FooterSection(Section):
    def __init__(self, win):
        super().__init__(win)
        v = QWidget()                                              # panelVersion: MinimumSize 50, Padding(20, 5, 24, 5)
        v.setFixedHeight(px(50))
        row = QHBoxLayout(v)
        row.setContentsMargins(px(20) + px(5), px(5), px(24), px(5))
        self.lab_version = QLabel(label(__version__, None))
        self.lab_version.setObjectName("version")
        self.lab_version.setCursor(Qt.PointingHandCursor)
        self.lab_version.mousePressEvent = lambda _e: self.open_releases()
        row.addWidget(self.lab_version)
        row.addStretch(1)
        self.lay.addWidget(v)
        self.update_url = RELEASES_URL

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

        self.checker = UpdateChecker(self.ctl.cfg, self.ctl.save)
        self.checker.result.connect(self.on_result)
        self.asked = False
        self.on_result(self.checker.latest)

    # upstream checks when the Settings window becomes visible (CheckForUpdates, every 12 h)
    def showEvent(self, e):
        self.checker.check()
        super().showEvent(e)

    def on_result(self, latest):
        self.lab_version.setText(label(__version__, latest["tag"] if latest else None))
        self.lab_version.setStyleSheet(f"color: {COLOR_TURBO};" if latest else "")
        self.update_url = latest["url"] if latest else RELEASES_URL
        if latest and not self.asked and self.ctl.cfg.get("skip_version") != latest["tag"] and self.win.isVisible():
            self.asked = True                      # AutoUpdateControl: ask once; "No" skips this version
            ans = QMessageBox.question(self.win, "Update", f"Download Update: G-Helper Linux {latest['tag']}?\n"
                                       "This opens the releases page; nothing is downloaded automatically.")
            if ans == QMessageBox.Yes:
                self.open_releases()
            else:
                self.ctl.cfg["skip_version"] = latest["tag"]
                self.ctl.save()

    def open_releases(self):
        QDesktopServices.openUrl(QUrl(self.update_url))        # LoadReleases
