"""Shared pieces for the main-window sections (G-Helper app/Settings.Designer.cs panels)."""
from __future__ import annotations

from PySide6.QtWidgets import QGridLayout, QVBoxLayout, QWidget


def panel(left, top, right, bottom):
    """A docked G-Helper panel (panelX) with its Designer padding, in logical px."""
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(left, top, right, bottom)
    lay.setSpacing(0)
    return w, lay


def table(cols, spacing=4, pad=0):
    """TableLayoutPanel with equal percentage columns; children have Margin(4) -> 2 px each side."""
    g = QGridLayout()
    g.setContentsMargins(pad, 0, pad, 0)
    g.setHorizontalSpacing(spacing)
    g.setVerticalSpacing(0)
    for c in range(cols):
        g.setColumnStretch(c, 1)
    return g


def cell(widget, left, top, right, bottom):
    """Wrap a control so it keeps its Designer margin inside a table cell."""
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(left, top, right, bottom)
    lay.setSpacing(0)
    lay.addWidget(widget)
    if widget.minimumHeight() == widget.maximumHeight():   # fixed-height control: keep the cell's height
        box.setFixedHeight(widget.minimumHeight() + top + bottom)
    return box


class Section(QWidget):
    """One main-window panel. `win` is the SettingsWindow: it gives access to the controller (win.ctl),
    the last power state (win.on_battery), window callbacks (win.open_*) and error reporting (win.err).

    Sections hide themselves when the hardware or backend is missing (G-Helper hides panels the
    model doesn't have), and must never raise out of refresh()/sensors()."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.ctl = win.ctl
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(0)

    def present(self) -> bool:
        """False hides the section entirely."""
        return True

    slow = False        # refresh() starts programs: with refresh_soon() it runs after prefetch() has, on a worker

    def prefetch(self):
        """slow sections: do the slow reads (on a worker thread: no widgets), so the refresh() after it is quick."""

    def refresh(self):
        """Re-read state from the backends."""

    def sensors(self, snap):
        """Update live readings (called every 2 s while visible) with a sensors Snapshot."""
