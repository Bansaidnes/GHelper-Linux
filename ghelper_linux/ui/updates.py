"""BIOS and Driver Updates window, laid out like G-Helper's Updates form (app/Updates.Designer.cs, Updates.cs).
Read-only: shows status and links."""
from __future__ import annotations

import os
import threading

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from .. import __version__
from ..backend import nvgpu, updates
from . import theme
from .theme import Picture, RButton, px

SYMBOL_UPDATED, SYMBOL_NEW = "•", "⬤"
SERIAL_HINT = "Click to show the serial number (asks for permission)"
COLS = (23, 40, 15, 0, 22)   # tableBios column styles (percent; col 3 is 44 px absolute)


class _Loader(QObject):
    done = Signal(object, object, object)
    serial = Signal(str)


def _title(icon, text, height):
    w = QWidget()
    w.setFixedHeight(height)
    lay = QHBoxLayout(w)
    lay.setContentsMargins(px(28), 0, px(12), 0)
    lay.setSpacing(px(8))
    lay.addWidget(Picture(icon), 0, Qt.AlignVCenter)
    t = QLabel(text)
    t.setObjectName("title")
    lay.addWidget(t, 0, Qt.AlignVCenter)
    lay.addStretch(1)
    return w, lay


def _table():
    g = QGridLayout()
    g.setContentsMargins(px(20), px(20), px(20), px(20))
    g.setHorizontalSpacing(0)
    g.setVerticalSpacing(0)
    for c, pct in enumerate(COLS):
        if pct:
            g.setColumnStretch(c, pct)
        else:
            g.setColumnMinimumWidth(c, px(44))
    return g


class UpdatesWindow(QWidget):
    def __init__(self, ctl=None):
        super().__init__()
        self.ctl = ctl
        self.anchor: QWidget | None = None
        model, bios = updates.local_bios()
        self.setWindowTitle(f"BIOS and Driver Updates: {model} {bios}")
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint | Qt.WindowMaximizeButtonHint)  # MinimizeBox/MaximizeBox as in the Designer
        self.setMinimumWidth(px(1310))
        self.resize(px(1310), px(690))
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        hdr, lay = _title("icons8-processor-32.png", "BIOS", px(60))     # panelBiosTitle
        self.lab_updates = QLabel("")
        self.lab_updates.setObjectName("title")
        lay.addWidget(self.lab_updates, 0, Qt.AlignVCenter)
        lay.addSpacing(px(6))
        refresh = RButton("", "icons8-refresh-32.png", secondary=True, radius=5, layout="before")
        refresh.setFixedSize(px(52), px(46))
        refresh.clicked.connect(self.load)
        lay.addWidget(refresh, 0, Qt.AlignVCenter)
        root.addWidget(hdr)
        self.grid_bios = _table()
        root.addLayout(self.grid_bios)
        hdr, _ = _title("icons8-software-32-white.png", "Drivers and Software", px(44))
        root.addWidget(hdr)
        self.grid_drv = _table()
        root.addLayout(self.grid_drv)
        root.addStretch(1)

        legend = QGridLayout()                       # tableLayoutLegend: Padding(10, 0, 10, 20)
        legend.setContentsMargins(px(10), 0, px(10), px(20))
        legend.setHorizontalSpacing(px(20))
        legend.setVerticalSpacing(px(16))
        for c, (text, bg) in enumerate((("Legend", None), (f"{SYMBOL_UPDATED} Updated", theme.COLOR_ECO),
                                        ("Can't check local version", "#808080"),
                                        (f"{SYMBOL_NEW} Update Available", theme.COLOR_TURBO))):
            lab = QLabel(text)
            lab.setContentsMargins(px(5), px(5), px(5), px(5))
            if bg:
                lab.setStyleSheet(f"background: {bg}; color: white;")
            else:
                lab.setObjectName("title")
            legend.addWidget(lab, 0, c)
        lab = QLabel("Serial")
        lab.setObjectName("title")
        lab.setContentsMargins(px(5), px(5), px(5), px(5))
        legend.addWidget(lab, 1, 0)
        self.text_serial = QLineEdit()
        self.text_serial.setReadOnly(True)
        self.text_serial.mousePressEvent = lambda e: (self.read_serial(), QLineEdit.mousePressEvent(self.text_serial, e))
        self.text_serial.setStyleSheet(f"background: {theme.FORM_BACK}; border: 1px solid {theme.BORDER_MAIN};")
        legend.addWidget(self.text_serial, 1, 1)
        for c in range(1, 4):
            legend.setColumnStretch(c, 1)
        root.addLayout(legend)

        self._serial_busy = False
        self.loader = _Loader()
        self.loader.done.connect(self.show_results)
        self.loader.serial.connect(self.text_serial.setText)
        self.started = False

    def position(self):
        """Updates_Shown: same height as the settings window, 5 px to its left."""
        a = self.anchor
        if a is not None and a.isVisible():
            g = a.frameGeometry()
            self.resize(self.width(), a.height())
            self.move(g.left() - self.frameGeometry().width() - 5, g.top())

    def read_serial(self):
        """The DMI serial is root-only: asked for with a click so the window itself never prompts."""
        if self.text_serial.text() not in ("", SERIAL_HINT) or self._serial_busy:
            return
        self._serial_busy = True
        threading.Thread(target=self._serial, daemon=True).start()

    def _serial(self):
        try:
            self.loader.serial.emit(nvgpu._helper("serial"))
        except Exception as e:  # noqa: BLE001
            self.loader.serial.emit(f"unavailable: {e}")
        finally:
            self._serial_busy = False

    def showEvent(self, e):
        if not self.started:
            self.started = True
            self.load()
        super().showEvent(e)

    def load(self):
        for g in (self.grid_bios, self.grid_drv):
            while g.count():
                w = g.takeAt(0).widget()
                if w:
                    w.deleteLater()
        self.lab_updates.setText("")
        threading.Thread(target=self._fetch, daemon=True).start()

    def _fetch(self):
        """LoadUpdates: the serial (if readable without a prompt), the BIOS list, the Linux software table."""
        if os.environ.get("GHELPER_OFFLINE"):
            self.loader.serial.emit("")
        else:
            self.loader.serial.emit(updates.serial_number() or SERIAL_HINT)
        err = None
        bios = []
        try:
            bios = updates.bios_updates()
        except Exception as e:
            err = f"BIOS check failed: {e}"
        from .. import config
        latest = (self.ctl.cfg if self.ctl is not None else config.load()).get("update_latest")
        try:
            drv = updates.linux_software(latest, __version__)
        except Exception as e:  # noqa: BLE001
            drv, err = [], (err + "; " if err else "") + f"software check failed: {e}"
        self.loader.done.emit(bios, drv, err)

    def _row(self, grid, r, item):
        """AddDriverRow: category | title | date | symbol | version link."""
        cells = [QLabel(item.get("category", "")), QLabel(item["title"]), QLabel(item.get("date", ""))]
        for c, lab in enumerate(cells):
            lab.setContentsMargins(px(5), px(5), px(5), px(5))
            grid.addWidget(lab, r, c)
        sym = QLabel("")
        sym.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        sym.setContentsMargins(0, px(5), px(4), px(5))
        link = QLabel(item["version"])
        link.setContentsMargins(0, px(5), px(5), px(5))
        f = QFont(link.font())
        f.setUnderline(True)
        color = theme.COLOR_ECO
        if item["status"] == "update":
            f.setBold(True)
            color = theme.COLOR_TURBO
            sym.setText(SYMBOL_NEW)
            sym.setStyleSheet(f"color: {theme.COLOR_TURBO};")
        elif item["status"] == "ok":
            sym.setText(SYMBOL_UPDATED)
            sym.setStyleSheet(f"color: {theme.COLOR_ECO};")
        else:
            color = "#808080"
        link.setFont(f)
        link.setStyleSheet(f"color: {color};")
        if item.get("tip"):
            link.setToolTip(item["tip"])
        elif item.get("installed"):
            link.setToolTip(f"Installed: {item['installed']}")
        if item.get("url"):
            link.setCursor(Qt.PointingHandCursor)
            link.mousePressEvent = lambda _e, u=item["url"]: QDesktopServices.openUrl(QUrl(u))
        grid.addWidget(sym, r, 3)
        grid.addWidget(link, r, 4)

    def show_results(self, bios, drv, err):
        for r, item in enumerate(bios):
            self._row(self.grid_bios, r, item)
        for r, item in enumerate(drv):
            self._row(self.grid_drv, r, item)
        n = sum(1 for i in bios + drv if i["status"] == "update")
        f = QFont(self.lab_updates.font())
        f.setBold(True)
        f.setUnderline(bool(n))
        self.lab_updates.setFont(f)
        if err:
            self.lab_updates.setText(err)
            self.lab_updates.setStyleSheet(f"color: {theme.COLOR_TURBO};")
        elif n:
            self.lab_updates.setText(f"New updates: {n}")
            self.lab_updates.setStyleSheet(f"color: {theme.COLOR_TURBO};")
        else:
            self.lab_updates.setText("No new updates")
            self.lab_updates.setStyleSheet(f"color: {theme.COLOR_ECO};")
