"""BIOS and Driver Updates window (G-Helper app/Updates.Designer.cs). Read-only: shows status and links."""
from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QGridLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..backend import updates
from . import theme
from .theme import tip, title_row

COLORS = {"ok": theme.COLOR_ECO, "update": theme.COLOR_TURBO, "unknown": theme.COLOR_GRAY}


class _Loader(QObject):
    done = Signal(object, object, object)


class UpdatesWindow(QWidget):
    def __init__(self):
        super().__init__()
        model, bios = updates.local_bios()
        self.setWindowTitle(f"BIOS and Driver Updates: {model} {bios}")
        self.setMinimumWidth(620)
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 8, 14, 12)
        hdr, _ = title_row("icons8-processor-32.png", "BIOS")
        root.addWidget(hdr)
        self.grid_bios = QGridLayout()
        root.addLayout(self.grid_bios)
        hdr, _ = title_row("icons8-software-32-white.png", "Drivers and Software")
        root.addWidget(hdr)
        self.grid_drv = QGridLayout()
        root.addLayout(self.grid_drv)
        root.addWidget(tip("Legend:  green = Updated,  red = Update Available,  grey = Can't check local version.\n"
                           "BIOS files are Windows installers: update the BIOS from Windows (MyASUS) or with "
                           "EZ Flash in the BIOS setup. With a flashed vBIOS, read the release notes first."))
        self.status = tip("Checking…")
        root.addWidget(self.status)
        root.addStretch(1)
        self.loader = _Loader()
        self.loader.done.connect(self.show_results)
        self.started = False

    def showEvent(self, e):
        if not self.started:
            self.started = True
            threading.Thread(target=self._fetch, daemon=True).start()
        super().showEvent(e)

    def _fetch(self):
        err = None
        bios = drv = []
        try:
            bios = updates.bios_updates()
        except Exception as e:
            err = f"BIOS check failed: {e}"
        try:
            drv = [updates.nvidia_driver()]
        except Exception as e:
            err = (err + "; " if err else "") + f"driver check failed: {e}"
        self.loader.done.emit(bios, drv, err)

    def _row(self, grid, r, item):
        color = COLORS.get(item["status"], theme.COLOR_GRAY)
        t = QLabel(item["title"])
        v = QLabel(f"<b style='color:{color}'>{item['version']}</b>" +
                   (f"  (installed {item['installed']})" if item.get("installed") else ""))
        d = QLabel(item.get("date", ""))
        b = QPushButton("Download" if "dlcdnets" in item.get("url", "") else "Open")
        b.setObjectName("secondary")
        b.clicked.connect(lambda _=False, u=item["url"]: QDesktopServices.openUrl(QUrl(u)))
        b.setEnabled(bool(item.get("url")))
        for c, w in enumerate((t, v, d, b)):
            grid.addWidget(w, r, c, alignment=Qt.AlignVCenter)

    def show_results(self, bios, drv, err):
        bios = [b for b in bios if "bios" in b["category"].lower() or "bios" in b["title"].lower()][:6]
        for r, item in enumerate(bios):
            self._row(self.grid_bios, r, item)
        for r, item in enumerate(drv):
            self._row(self.grid_drv, r, item)
        n = sum(1 for i in bios + drv if i["status"] == "update")
        self.status.setText(err or (f"Updates Available: {n}" if n else "Everything is up to date"))
