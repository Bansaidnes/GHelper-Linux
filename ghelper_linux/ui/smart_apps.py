"""Extra > "Apps on the NVIDIA GPU": cardwire Smart's app list with an allow box per app."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QDialog, QLabel, QMessageBox, QScrollArea, QVBoxLayout, QWidget

from ..backend import smart
from .theme import GRAY_TEXT, RButton, px
from .. import errors

EMPTY = ("No apps yet. In Smart mode cardwire adds an app here the first time it asks for the NVIDIA GPU; "
         "until you allow it, it runs on the integrated GPU.")


class SmartApps(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Apps on the NVIDIA GPU")
        self.setMinimumWidth(px(520))
        lay = QVBoxLayout(self)
        intro = QLabel("Ticked apps may use the NVIDIA GPU in Smart mode; the rest run on the integrated GPU. "
                       "An app that is already running may need a restart to pick up a change.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setMinimumHeight(px(260))
        lay.addWidget(self.area)
        close = RButton("Close", secondary=True, height=px(36))
        close.setFixedWidth(px(140))
        close.clicked.connect(self.accept)
        lay.addWidget(close, 0, Qt.AlignRight)
        self.fill()

    def fill(self):
        box = QWidget()
        rows = QVBoxLayout(box)
        try:
            apps = smart.apps()
        except smart.SmartError as e:
            apps, err = [], str(e)
        else:
            err = ""
        if err or not apps:
            note = QLabel(err or EMPTY)
            note.setWordWrap(True)
            note.setStyleSheet(f"color: {GRAY_TEXT};")
            rows.addWidget(note)
        for a in apps:
            c = QCheckBox(a.name)
            c.setChecked(a.allowed)
            c.setToolTip(a.app_id)
            c.toggled.connect(lambda v, a=a, c=c: self.set_allowed(a, v, c))
            rows.addWidget(c)
        rows.addStretch(1)
        self.area.setWidget(box)

    def set_allowed(self, app, allowed, box):
        try:
            smart.set_allowed(app.app_id, allowed)
        except smart.SmartError as e:
            QMessageBox.warning(self, "Apps on the NVIDIA GPU", errors.explain(None, e))
            box.blockSignals(True)
            box.setChecked(not allowed)
            box.blockSignals(False)
