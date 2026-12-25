"""The asusctl offer: asked once, at the first start, in the middle of the screen; afterwards the Install button in
Extra (shown while asusd isn't running) does the same. See services/asusctl."""
from __future__ import annotations

import logging
import os

from PySide6.QtCore import QObject, QProcess, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox

from ..services import asusctl, self_update

log = logging.getLogger("ghelper")

TITLE = "Set up asusctl"            # kwin/place.js centres windows with this caption
CFG_KEY = "asusctl_offered"
WHY = ("G-Helper Linux works without it, through the kernel. With asusctl, ASUS's Linux service (asusd) handles "
       "modes, fan curves, power limits, keyboard lighting and the charge limit, and Slash lighting needs it.")
BUTTON = {"install": "Install asusctl", "start": "Start asusd", "guide": "Open install guide"}
_quit = None


def set_quit(fn):
    """The app's quit (stops services, hides the tray) for the restart after installing."""
    global _quit
    _quit = fn


def explain(action: str) -> str:
    if action == "start":
        return "asusctl is installed, but its service asusd isn't running. " + WHY + " Starting it asks for " \
               "your password."
    if action == "guide":
        return "asusctl isn't installed. " + WHY + " Your distribution needs it installed by hand: the install " \
               "guide shows how."
    extra = " On Fedora this may add the asus-linux COPR repository." if asusctl.package_manager() == "dnf" else ""
    return "asusctl isn't installed. " + WHY + " It comes from your distribution's packages; you're asked for " \
           "your password." + extra


def centre(w):
    """X11 places it here; on KDE Wayland kwin/place.js centres it by its title; other compositors decide."""
    w.adjustSize()
    scr = QGuiApplication.primaryScreen().availableGeometry()
    w.move(scr.center().x() - w.width() // 2, scr.center().y() - w.height() // 2)


class Installer(QObject):
    """Runs the install (pkexec) without blocking the UI, then offers the restart that switches to asusd."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.proc: QProcess | None = None
        self.dialog_parent = None
        self.on_done = None

    def busy(self) -> bool:
        return self.proc is not None

    def run(self, parent=None, on_done=None):
        act = asusctl.action()
        if act == "guide":
            QDesktopServices.openUrl(QUrl(asusctl.guide_url()))
            return
        if self.busy():
            return
        self.dialog_parent, self.on_done = parent, on_done
        cmd = asusctl.install_cmd(asusctl.package_manager())
        self.proc = QProcess(self)
        self.proc.finished.connect(self._finished)
        self.proc.errorOccurred.connect(self._error)
        self.proc.start(cmd[0], cmd[1:])

    def _error(self, err):
        if err == QProcess.FailedToStart:
            self.proc = None
            if self.on_done:
                self.on_done(False)
            self._failed("pkexec (polkit) is not installed, so asusctl can't be installed from here.")

    def _finished(self, code, _status):
        out = bytes(self.proc.readAllStandardError()).decode(errors="replace").strip()
        self.proc = None
        if self.on_done:
            self.on_done(code == 0)
        if code == 0:
            ans = QMessageBox.question(self.dialog_parent, TITLE, "asusctl is installed and asusd is running.\n\n"
                                       "Restart G-Helper Linux now to use it?")
            if ans == QMessageBox.Yes:
                QProcess.startDetached(*_split(self_update.restart_cmd(os.getpid())))
                (_quit or QApplication.quit)()
        elif code in (126, 127):                      # the password dialog was dismissed
            return
        elif code == asusctl.NOT_AVAILABLE:
            self._failed("Your package manager couldn't install asusctl" + (f":\n{out[-400:]}" if out else "."))
        else:
            log.warning("asusctl install: exit %s %s", code, out[-400:])
            self._failed("asusctl was installed, but asusd didn't start" + (f":\n{out[-400:]}" if out else "."))

    def _failed(self, text):
        box = QMessageBox(QMessageBox.Warning, TITLE, text, parent=self.dialog_parent)
        guide = box.addButton("Open install guide", QMessageBox.AcceptRole)
        box.addButton(QMessageBox.Close)
        box.exec()
        if box.clickedButton() is guide:
            QDesktopServices.openUrl(QUrl(asusctl.guide_url()))


def _split(cmd):
    return cmd[0], cmd[1:]


_installer: Installer | None = None


def installer() -> Installer:
    global _installer
    if _installer is None:
        _installer = Installer()
    return _installer


def first_run(ctl) -> bool:
    """Ask once, ever. Returns True when the question was shown."""
    if ctl.cfg.get(CFG_KEY):
        return False
    ctl.cfg[CFG_KEY] = True                   # asked once, whatever the answer: Extra keeps the button
    ctl.save()
    try:
        if asusctl.running():
            return False
    except Exception:  # noqa: BLE001 - never block the start
        return False
    act = asusctl.action()
    box = QMessageBox(QMessageBox.Question, TITLE, "Install asusctl?" if act != "start" else "Start asusd?")
    box.setInformativeText(explain(act) + "\n\nYou can do this later from Extra.")
    yes = box.addButton(BUTTON[act], QMessageBox.AcceptRole)
    box.addButton("Not now", QMessageBox.RejectRole)
    box.setDefaultButton(yes)
    centre(box)
    box.exec()
    if box.clickedButton() is yes:
        installer().run(None)
    return True
