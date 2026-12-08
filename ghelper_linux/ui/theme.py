"""G-Helper's dark theme (colours from app/UI/RForm.cs) as a Qt stylesheet + shared widgets."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QToolButton,
                               QVBoxLayout, QWidget)

ICONS = Path(__file__).parent / "icons"

COLOR_ECO = "#06b48a"
COLOR_STANDARD = "#3aaeef"
COLOR_TURBO = "#ff2020"
COLOR_CUSTOM = "#ff8000"
COLOR_GRAY = "#a8a8a8"
BUTTON_MAIN = "#2e2e2e"
BUTTON_SECOND = "#242424"
FORM_BACK = "#1c1c1c"
FORE_MAIN = "#f0f0f0"
BORDER_MAIN = "#373737"
BORDER_SECOND = "#2a2a2a"
CHART_MAIN = "#232323"
CHART_GRID = "#464646"

QSS = f"""
QWidget {{ background: {FORM_BACK}; color: {FORE_MAIN}; font-family: "Segoe UI", "Noto Sans"; font-size: 9pt; }}
QLabel#title {{ font-weight: bold; }}
QLabel#tip {{ color: {COLOR_GRAY}; font-size: 8pt; }}
QLabel#sensor {{ color: {FORE_MAIN}; }}
QToolButton, QPushButton {{
    background: {BUTTON_MAIN}; border: 2px solid {BORDER_MAIN}; border-radius: 5px; padding: 4px;
}}
QPushButton#secondary, QToolButton#secondary {{ background: {BUTTON_SECOND}; border-color: {BORDER_SECOND}; }}
QToolButton:hover, QPushButton:hover {{ border-color: #5a5a5a; }}
QToolButton:checked {{ border-width: 2px; }}
QToolButton[accent="eco"]:checked {{ border-color: {COLOR_ECO}; }}
QToolButton[accent="standard"]:checked {{ border-color: {COLOR_STANDARD}; }}
QToolButton[accent="turbo"]:checked {{ border-color: {COLOR_TURBO}; }}
QToolButton[accent="custom"]:checked {{ border-color: {COLOR_CUSTOM}; }}
QToolButton:disabled, QPushButton:disabled, QComboBox:disabled, QCheckBox:disabled, QSlider:disabled, QLabel:disabled {{
    color: #6a6a6a;
}}
QComboBox {{ background: {BUTTON_MAIN}; border: 1px solid {BORDER_MAIN}; border-radius: 4px; padding: 3px 6px; }}
QComboBox QAbstractItemView {{ background: {BUTTON_MAIN}; selection-background-color: {COLOR_STANDARD}; }}
QSlider::groove:horizontal {{ height: 4px; background: {BORDER_MAIN}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {COLOR_STANDARD}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {FORE_MAIN}; width: 14px; margin: -6px 0; border-radius: 7px; }}
QCheckBox::indicator {{ width: 14px; height: 14px; }}
QFrame#panel {{ background: {FORM_BACK}; }}
QFrame#sep {{ background: {BORDER_SECOND}; max-height: 1px; }}
QToolTip {{ background: {BUTTON_MAIN}; color: {FORE_MAIN}; border: 1px solid {BORDER_MAIN}; }}
"""


_cache: dict[str, QIcon] = {}


def icon(name: str) -> QIcon:
    """Upstream icons are black glyphs; G-Helper recolours them to the text colour in dark mode.
    .ico files (tray / app icons) are full colour and stay as they are."""
    if name in _cache:
        return _cache[name]
    path = str(ICONS / name)
    if name.endswith(".ico"):
        ic = QIcon(path)
    else:
        src = QPixmap(path)
        out = QPixmap(src.size())
        out.fill(Qt.transparent)
        p = QPainter(out)
        p.drawPixmap(0, 0, src)
        p.setCompositionMode(QPainter.CompositionMode_SourceIn)
        p.fillRect(out.rect(), QColor(FORE_MAIN))
        p.end()
        ic = QIcon(out)
    _cache[name] = ic
    return ic


def title_row(icon_name: str, text: str) -> tuple[QWidget, QLabel]:
    """G-Helper panel header: icon + bold title, sensor text on the right."""
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 6, 0, 2)
    pic = QLabel()
    pic.setPixmap(icon(icon_name).pixmap(QSize(18, 18)))
    t = QLabel(text)
    t.setObjectName("title")
    right = QLabel("")
    right.setObjectName("sensor")
    right.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
    lay.addWidget(pic)
    lay.addWidget(t)
    lay.addStretch(1)
    lay.addWidget(right)
    return w, right


def mode_button(text: str, icon_name: str | None, accent: str = "standard", secondary=False) -> QToolButton:
    b = QToolButton()
    b.setText(text)
    if icon_name:
        b.setIcon(icon(icon_name))
        b.setIconSize(QSize(28, 28))
    b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon if icon_name else Qt.ToolButtonTextOnly)
    b.setCheckable(not secondary)
    b.setProperty("accent", accent)
    if secondary:
        b.setObjectName("secondary")
    b.setMinimumHeight(64 if icon_name else 40)
    b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    return b


def tip(text: str = "") -> QLabel:
    lab = QLabel(text)
    lab.setObjectName("tip")
    lab.setWordWrap(True)
    return lab


def unavailable(widget: QWidget, reason: str):
    """Grey out a control G-Helper has but this machine/Linux can't do, and say why."""
    widget.setEnabled(False)
    widget.setToolTip(f"Not available on Linux / this laptop:\n{reason}")


def separator() -> QFrame:
    f = QFrame()
    f.setObjectName("sep")
    f.setFrameShape(QFrame.HLine)
    return f


def small_button(text: str) -> QPushButton:
    b = QPushButton(text)
    b.setObjectName("secondary")
    b.setStyleSheet("font-size: 7pt; font-weight: bold; padding: 2px 6px;")
    return b


def vbox(*widgets, margins=(0, 0, 0, 0), spacing=4) -> QVBoxLayout:
    lay = QVBoxLayout()
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    for w in widgets:
        lay.addWidget(w)
    return lay
