"""ToastForm (app/Helpers/ToastForm.cs, OSDBase.cs): a rounded translucent box with the action's text, shown for two
seconds near the bottom centre of the screen. It is the on-screen display on desktops without a native OSD and the
opt-in look of G-Helper (config `osd_style` = "toast"). `disable_osd` turns every display off, as upstream.

Wayland compositors place the window themselves; on KDE kwin/place.js puts it at the bottom centre."""
from __future__ import annotations

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

TITLE = "G-Helper Toast"
SHOWN_MS = 2000
ICON_PX = 64


def size_for(text: str, scale: float = 1.0) -> tuple[int, int]:
    """ToastForm.RunToast: Width = max(300, 100 + len * 22), Height 100 (physical pixels at 2x -> logical)."""
    return round(max(300, 100 + len(text) * 22) * scale), round(100 * scale)


class Toast(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(TITLE)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus
                            | Qt.WindowTransparentForInput | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.text, self.pix = "", None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)

    def scale(self) -> float:
        return 1.0 / (self.devicePixelRatioF() or 1.0)

    def run(self, text: str, icon_name: str | None = None):
        self.timer.stop()
        self.text = text
        ic = QIcon.fromTheme(icon_name) if icon_name else QIcon()
        self.pix = ic.pixmap(ICON_PX, ICON_PX) if not ic.isNull() else None
        w, h = size_for(text, self.scale())
        self.setFixedSize(w, h)
        scr = (QGuiApplication.screenAt(self.pos()) or QGuiApplication.primaryScreen()).geometry()
        self.move(scr.x() + (scr.width() - w) // 2, scr.y() + scr.height() - round(300 * self.scale()) - h)
        self.show()
        self.update()
        self.timer.start(SHOWN_MS)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        sc = self.scale()
        p.setPen(Qt.NoPen)
        p.setBrush(Qt.black)
        p.setOpacity(150 / 255)
        p.drawRoundedRect(QRectF(self.rect()), 10 * sc, 10 * sc)
        p.setOpacity(1)
        shift = 0.0
        if self.pix is not None:
            side = 64 * sc
            pm: QPixmap = self.pix
            p.drawPixmap(QRectF(18 * sc, 18 * sc, side, side), pm, QRectF(pm.rect()))
            shift = 40 * sc
        f = QFont(self.font())
        f.setBold(True)
        f.setPixelSize(max(8, round(36 * sc)))
        p.setFont(f)
        p.setPen(Qt.white)
        p.drawText(QRectF(shift, 0, self.width(), self.height()), Qt.AlignCenter, self.text)


class ToastBridge(QObject):
    """Lets any thread ask for a toast (the mode cycle runs on a timer thread): the signal is queued onto the Qt
    thread this object lives in."""
    requested = Signal(str, str)

    def __init__(self):
        super().__init__()
        self.toast = None
        self.requested.connect(self._show)

    def _show(self, text: str, icon: str):
        if self.toast is None:
            self.toast = Toast()
        self.toast.run(text, icon or None)
