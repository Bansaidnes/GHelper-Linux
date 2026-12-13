"""The overlay's "FPS setup" window: how to let MangoHud feed the FPS counter (overlay/mangohud.py)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout

from ..ui.peripherals_widgets import Background
from ..ui.theme import RButton, px
from . import mangohud


class FpsSetup(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Overlay FPS")
        mangohud.ensure_dir()                    # the launch option points at the config written here
        self.setFixedWidth(px(900))
        root = QVBoxLayout(self)
        root.setContentsMargins(px(20), px(20), px(20), px(20))
        root.setSpacing(px(12))

        def label(text: str, dark: bool = False) -> QLabel:
            lab = QLabel(text)
            lab.setWordWrap(True)
            if dark:
                lab.setObjectName("dark")
            root.addWidget(lab)
            return lab

        label("The FPS counter comes from MangoHud, which runs inside the game with its own display made invisible. "
              "Games started without it show --.")
        if not mangohud.installed():
            label("MangoHud isn't installed. Install it first (Arch, CachyOS: mangohud and lib32-mangohud).")

        label("<b>Steam games</b>: right-click the game → Properties → Launch Options, and paste:")
        row = QHBoxLayout()
        self.edit = QLineEdit(mangohud.launch_option())
        self.edit.setReadOnly(True)
        self.edit.setCursorPosition(0)
        copy = RButton("Copy", radius=2, height=px(52))
        copy.setFixedWidth(px(140))
        copy.clicked.connect(self.copy)
        row.addWidget(self.edit, 1)
        row.addWidget(copy)
        root.addLayout(row)
        label("If the game already has launch options, put them in front of %command% in this line.", dark=True)

        self.sober_status = self.sober_btn = None
        if mangohud.sober_installed():
            label("<b>Sober (Roblox)</b>: Flatpaks can't see your system MangoHud. Set up installs the MangoHud "
                  "layer for Flatpak (a download from Flathub) and turns it on for Sober only. Restart Sober afterwards.")
            row = QHBoxLayout()
            self.sober_status = QLabel("")
            self.sober_btn = RButton("", radius=2, height=px(52))
            self.sober_btn.setFixedWidth(px(260))
            self.sober_btn.clicked.connect(self.toggle_sober)
            row.addWidget(self.sober_status, 1)
            row.addWidget(self.sober_btn)
            root.addLayout(row)
            self.bg = Background()
            self.bg.done.connect(self.sober_done)
            self.ready = False
            self.refresh_sober()

    def copy(self):
        QGuiApplication.clipboard().setText(self.edit.text())

    def refresh_sober(self, msg: str = ""):
        self.ready = mangohud.sober_ready()
        self.sober_status.setText(msg or ("Set up: Sober reports FPS." if self.ready else "Not set up."))
        self.sober_btn.setText("Remove from Sober" if self.ready else "Set up Sober")
        self.sober_btn.setEnabled(True)

    def toggle_sober(self):
        self.sober_btn.setEnabled(False)
        self.sober_status.setText("Removing…" if self.ready else "Setting up… (downloading MangoHud for Flatpak)")
        self.bg.run(mangohud.remove_sober if self.ready else mangohud.setup_sober)

    def sober_done(self, result):
        err = str(result) if isinstance(result, Exception) else result
        self.refresh_sober(err)
        if err:
            self.sober_status.setTextInteractionFlags(Qt.TextSelectableByMouse)


def show(parent=None):
    FpsSetup(parent).exec()
