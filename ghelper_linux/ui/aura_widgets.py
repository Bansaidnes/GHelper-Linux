"""Small widgets for the lighting UI: RColorButton with a clickable second swatch, colour picking."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QColorDialog

from .theme import ColorButton


class DualColorButton(ColorButton):
    """RColorButton: Click picks colour 1, a click on the second swatch raises swatch2_clicked."""
    swatch2_clicked = Signal()

    def mousePressEvent(self, e):
        if self.swatch2:
            h = self.height()
            size = round(h * 0.45)
            margin = (h - size) // 2
            x2 = self.width() - margin - 2 * size - 3     # second swatch sits left of the first
            if x2 <= e.position().x() <= x2 + size:
                self._swatch2_press = True
                e.accept()
                return
        self._swatch2_press = False
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if getattr(self, "_swatch2_press", False):
            self._swatch2_press = False
            self.swatch2_clicked.emit()
            e.accept()
            return
        super().mouseReleaseEvent(e)


def pick_color(parent, rgb, title="Color"):
    """RColorPicker counterpart: the Qt colour dialog. Returns (r, g, b) or None."""
    c = QColorDialog.getColor(QColor(*rgb), parent, title)
    return (c.red(), c.green(), c.blue()) if c.isValid() else None
