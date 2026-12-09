"""Keep the installation complete. The AppImage sets up its user files quietly on its first start (and on each new
version). Once the main window is on screen, the AppImage and git installs offer to install the root files (helper,
polkit policy, udev rules, GPU unit) when they are missing or older than the app's own copies, once per version.
See services/appimage."""
from __future__ import annotations

import logging
import shutil
import subprocess
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer, Signal
from PySide6.QtWidgets import QMessageBox

from .. import __version__
from ..services import appimage, self_update

log = logging.getLogger("ghelper")


class AppImageSetup(QObject):
    user_done = Signal(bool, str)

    def __init__(self, ctl, parent_window):
        super().__init__()
        self.ctl, self.win = ctl, parent_window
        self.asked = False
        self.hold = False                            # a first-run dialog is open: the other one waits
        self.user_done.connect(self._user_finished)

    def start(self):
        """Called at app start: refresh the launcher, menu entry, autostart, icon, idle helper and shortcuts."""
        img = appimage.path()
        if img is None or not appimage.needs_user_setup(self.ctl.cfg, img):
            return

        def work():
            try:
                r = subprocess.run(appimage.user_setup_cmd(), env=appimage.user_setup_env(img),
                                   capture_output=True, text=True, timeout=180)
                self.user_done.emit(r.returncode == 0, (r.stderr or r.stdout).strip()[-500:])
            except Exception as e:  # noqa: BLE001
                self.user_done.emit(False, str(e))
        threading.Thread(target=work, daemon=True).start()

    def _user_finished(self, ok, out):
        if ok:
            self.ctl.cfg["appimage_setup"] = __version__
            self.ctl.save()
        else:
            log.warning("AppImage user setup: %s", out)

    def offer_system(self):
        """Called when the main window is shown: offer the root files once per version."""
        if self.asked:
            return
        if self.hold:                                # the asusctl question is open: ask after it
            QTimer.singleShot(1000, self.offer_system)
            return
        self.asked = True
        if self_update.status().kind not in ("appimage", "git"):
            return                                   # a distro package owns the root files
        missing = appimage.system_outdated()
        if not missing or self.ctl.cfg.get("setup_declined") == __version__:
            return
        fresh = not Path(appimage.SYSTEM_FILES["helper/ghelper-linux-helper"]).exists()
        what = "Finish setting up G-Helper Linux?" if fresh else "Update G-Helper Linux's system files?"
        self.hold = True
        ans = QMessageBox.question(
            self.win, "G-Helper Linux", f"{what}\n\nFan curves, power limits, the battery charge limit, the ASUS "
            "keys and other settings that write to the hardware need a small helper that runs as root, plus polkit "
            "and udev rules. You are asked for your password once.\n\nWithout them the app still shows everything, "
            "but those settings can't be changed.")
        self.hold = False
        if ans != QMessageBox.Yes:
            self.ctl.cfg["setup_declined"] = __version__
            self.ctl.save()
            return
        self.run_system()

    def offer_asusctl(self):
        """First start ever: offer asusctl (ui/asusctl_prompt), unless another first-run dialog is open."""
        if self.hold:
            QTimer.singleShot(1000, self.offer_asusctl)
            return
        from . import asusctl_prompt
        self.hold = True
        try:
            asusctl_prompt.first_run(self.ctl)
        except Exception:  # noqa: BLE001 - never break the start
            log.exception("asusctl prompt")
        finally:
            self.hold = False

    def run_system(self):
        try:
            stage = appimage.stage_system()
        except OSError as e:
            QMessageBox.warning(self.win, "G-Helper Linux", f"Couldn't prepare the system files: {e}")
            return
        proc = QProcess(self)
        cmd = appimage.system_setup_cmd(stage)

        def done(code, _status):
            err = bytes(proc.readAllStandardError()).decode(errors="replace").strip()
            shutil.rmtree(stage, ignore_errors=True)
            if code == 0:
                self.ctl.cfg.pop("setup_declined", None)
                self.ctl.save()
            elif code not in (126, 127):          # 126/127: the polkit dialog was dismissed
                QMessageBox.warning(self.win, "G-Helper Linux", "The system files were not installed"
                                    + (f":\n{err[-400:]}" if err else "."))

        def failed(err):
            if err == QProcess.FailedToStart:
                shutil.rmtree(stage, ignore_errors=True)
                QMessageBox.warning(self.win, "G-Helper Linux", "pkexec (polkit) is not installed, so the system "
                                    "files can't be installed from here. Install polkit, or run the AppImage with "
                                    "--setup-system in a terminal.")
        proc.finished.connect(done)
        proc.errorOccurred.connect(failed)
        proc.start(cmd[0], cmd[1:])
