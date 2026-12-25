"""panelVersion + panelFooter: version label (opens the releases page; turns red with "Download Update" when a newer
release exists, and then updates the app in place: services/self_update), Updates and Quit buttons.
Settings.SetVersionLabel / LabelVersion_Click / AutoUpdateControl."""
from __future__ import annotations

import logging
import os
import subprocess
import threading

from PySide6.QtCore import QProcess, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QMessageBox, QWidget

from ... import __version__
from ...services import appimage, self_update
from ...services.update_check import RELEASES_URL, UpdateChecker, label
from ..theme import COLOR_TURBO, RButton, px
from .base import Section

log = logging.getLogger("ghelper")


class FooterSection(Section):
    update_done = Signal(object, object)          # (UpdateResult or None, error text or None), from the worker
    update_progress = Signal(int, int)            # AppImage download: bytes done, total

    def __init__(self, win):
        super().__init__(win)
        v = QWidget()                                              # panelVersion: MinimumSize 50, Padding(20, 5, 24, 5)
        v.setFixedHeight(px(50))
        row = QHBoxLayout(v)
        row.setContentsMargins(px(20) + px(5), px(5), px(24), px(5))
        self.lab_version = QLabel(label(__version__, None))
        self.lab_version.setObjectName("version")
        self.lab_version.setCursor(Qt.PointingHandCursor)
        self.lab_version.mousePressEvent = lambda _e: self.version_clicked()
        row.addWidget(self.lab_version)
        row.addStretch(1)
        self.lay.addWidget(v)
        self.update_url = RELEASES_URL

        w = QWidget()                                              # panelFooter: Padding(20, 10, 20, 20)
        g = QGridLayout(w)
        g.setHorizontalSpacing(px(8))
        for c in range(3):
            g.setColumnStretch(c, 1)
        g.setColumnMinimumWidth(3, px(27) - px(8))
        b_upd = RButton("Updates", "icons8-software-32-white.png", secondary=True, radius=2, layout="before",
                        height=px(48))
        b_upd.clicked.connect(win.open_updates)
        b_quit = RButton("Quit", "icons8-quit-32.png", secondary=True, radius=2, layout="before", height=px(48))
        b_quit.clicked.connect(win.quit_app)
        self.b_check = RButton("Check for Updates", "icons8-refresh-32.png", secondary=True, radius=2,
                               layout="before", height=px(48))    # in buttonDonate's place (docs/NOT-PORTED.md)
        self.b_check.setToolTip("Ask GitHub for a newer release now, and install it if there is one")
        self.b_check.clicked.connect(self.check_now)
        g.addWidget(self.b_check, 0, 0)
        g.addWidget(b_upd, 0, 1)
        g.addWidget(b_quit, 0, 2)
        g.setContentsMargins(px(20) + px(4), px(10) + px(5), px(20), px(20) + px(5))  # + button Margin(4, 5)
        self.lay.addWidget(w)

        self.checker = UpdateChecker(self.ctl.cfg, self.ctl.save)
        self.checker.result.connect(self.on_result)
        self.checker.manual_result.connect(self.on_manual_result)
        self.asked = False
        self.checking = False                       # Check for Updates was clicked: its answer comes separately
        self.latest = None
        self.updating = False
        self.update_done.connect(self._update_finished)
        self.update_progress.connect(self._show_progress)
        self.on_result(self.checker.latest)
        # Linux: the app mostly sits in the tray, so check from there too (a minute after start, then hourly;
        # GitHub is asked at most every INTERVAL), and say so in a notification once per version
        from PySide6.QtCore import QTimer
        self._upd_timer = QTimer(self)
        self._upd_timer.timeout.connect(self._tray_check)
        self._upd_timer.start(3600 * 1000)
        QTimer.singleShot(60 * 1000, self._tray_check)

    def _tray_check(self):
        self.checker.check()

    # upstream checks when the Settings window becomes visible (CheckForUpdates, every 12 h; here at most hourly)
    def showEvent(self, e):
        self.checker.check()
        super().showEvent(e)

    def on_result(self, latest):
        if self.updating:
            return
        self.latest = latest
        self.lab_version.setText(label(__version__, latest["tag"] if latest else None))
        self.lab_version.setStyleSheet(f"color: {COLOR_TURBO};" if latest else "")
        self.update_url = latest["url"] if latest else RELEASES_URL
        if latest and not self.win.isVisible() and self.ctl.cfg.get("skip_version") != latest["tag"] \
                and self.ctl.cfg.get("update_notified") != latest["tag"]:
            self.ctl.cfg["update_notified"] = latest["tag"]
            self.ctl.save()
            from ...desktop.base import alert
            alert(f"G-Helper Linux {latest['tag']} is available",
                  "Open G-Helper Linux and click the version at the bottom to update.", "system-software-update")
        if latest and not self.asked and not self.checking and self.ctl.cfg.get("skip_version") != latest["tag"] and self.win.isVisible():
            self.asked = True                      # AutoUpdateControl: ask once; "No" skips this version
            box = QMessageBox(QMessageBox.Question, "Update", f"G-Helper Linux {latest['tag']} is available "
                              f"(you have {__version__}).", parent=self.win)
            now = box.addButton("Update now", QMessageBox.AcceptRole)
            box.addButton("Later", QMessageBox.RejectRole)
            skip = box.addButton("Skip this version", QMessageBox.DestructiveRole)
            box.exec()
            if box.clickedButton() is now:
                self.start_update(latest, confirmed=True)
            elif box.clickedButton() is skip:           # "Later" asks again next time the app starts
                self.ctl.cfg["skip_version"] = latest["tag"]
                self.ctl.save()

    def check_now(self):
        """Check for Updates: ask GitHub now, then install a newer release (even a skipped one) or say why not."""
        if self.updating:
            return
        self.checking = True
        self.b_check.setEnabled(False)
        self.b_check.setText("Checking...")
        self.checker.check(manual=True)

    def on_manual_result(self, latest, error):
        self.checking = False
        self.b_check.setEnabled(True)
        self.b_check.setText("Check for Updates")
        if error:
            QMessageBox.warning(self.win, "Check for Updates", f"Couldn't check for updates: {error}")
        elif latest:
            self.asked = True
            self.start_update(latest)
        else:
            QMessageBox.information(self.win, "Check for Updates",
                                    f"You have the latest version of G-Helper Linux ({__version__}).")

    def version_clicked(self):
        """LabelVersion_Click: with a newer release, update; otherwise open the releases page."""
        if self.latest and not self.updating:
            self.start_update(self.latest)
        elif not self.updating:
            self.open_releases()

    def open_releases(self):
        QDesktopServices.openUrl(QUrl(self.update_url))        # LoadReleases

    # ---------------------------------------------------------------- in-place update (AutoUpdate)
    def start_update(self, latest: dict, confirmed: bool = False):
        if self.updating:
            return
        tag = latest["tag"]
        st = self_update.status()
        if st.kind == "package":
            QMessageBox.information(self.win, "Update", f"G-Helper Linux {tag} is available.\n\nThis copy was "
                                    "installed from a package, so update it with your package manager.")
            return
        if st.kind == "appimage":
            self._start_appimage_update(tag, confirmed)
            return
        if st.kind != "git" or st.reason:
            why = f"It can't update itself here: {st.reason}.\n\n" if st.reason else ""
            if QMessageBox.question(self.win, "Update", f"{why}Open the releases page for {tag}?") == QMessageBox.Yes:
                self.open_releases()
            return
        if not confirmed and QMessageBox.question(
                self.win, "Update", f"Update G-Helper Linux from {__version__} to {tag}?\n\nThe app gets the release "
                "from GitHub, then restarts. If the release changes the system files, you are asked for your "
                "password.") != QMessageBox.Yes:
            return
        self.updating = True
        self.update_root = st.root
        self.lab_version.setText(f"Updating to {tag}...")
        threading.Thread(target=self._update_worker, args=(st.root, tag), daemon=True).start()

    def _start_appimage_update(self, tag, confirmed):
        dest = appimage.path()
        if not confirmed and QMessageBox.question(
                self.win, "Update", f"Update G-Helper Linux from {__version__} to {tag}?\n\nThe app downloads the "
                f"new AppImage from GitHub, replaces {dest.name} with it, then restarts.") != QMessageBox.Yes:
            return
        self.updating = True
        self.lab_version.setText(f"Downloading {tag}...")

        def work():
            try:
                appimage.download_update(tag, dest, progress=lambda d, t: self.update_progress.emit(d, t))
                self.update_done.emit(self_update.UpdateResult(__version__, tag, tag), None)
            except self_update.UpdateError as e:
                self.update_done.emit(None, str(e))
            except Exception as e:  # noqa: BLE001
                log.exception("update")
                self.update_done.emit(None, str(e))
        threading.Thread(target=work, daemon=True).start()

    def _show_progress(self, done, total):
        if self.updating and total:
            self.lab_version.setText(f"Downloading... {100 * done // total}%")

    def _update_worker(self, root, tag):
        try:
            res = self_update.update_git(root, tag)
            if res.updated:
                r = subprocess.run(self_update.user_install_cmd(root), capture_output=True, text=True, timeout=300)
                if r.returncode:
                    log.warning("install.sh --user: %s", (r.stderr or r.stdout).strip()[-500:])
            self.update_done.emit(res, None)
        except self_update.UpdateError as e:
            self.update_done.emit(None, str(e))
        except Exception as e:  # noqa: BLE001
            log.exception("update")
            self.update_done.emit(None, str(e))

    def _update_finished(self, res, err):
        if err:
            self.updating = False
            self.on_result(self.latest)
            if QMessageBox.warning(self.win, "Update", f"The update failed:\n{err}\n\nOpen the releases page?",
                                   QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
                self.open_releases()
            return
        if res.needs_system:
            self.lab_version.setText("Waiting for password...")
            proc = QProcess(self)
            proc.finished.connect(lambda code, _s, p=proc: self._system_done(code, p))
            proc.errorOccurred.connect(     # no pkexec: finished never comes
                lambda err, p=proc: self._system_done(127, p) if err == QProcess.FailedToStart else None)
            cmd = self_update.system_install_cmd(self.update_root)
            proc.start(cmd[0], cmd[1:])
            return
        self._restart()

    def _system_done(self, code, proc):
        if code:
            err = bytes(proc.readAllStandardError()).decode(errors="replace").strip()
            QMessageBox.warning(self.win, "Update", "The app is updated, but the system files were not installed"
                                + (f":\n{err[-400:]}" if err else ".") + "\n\nRun `bash install.sh --system` in "
                                f"{self.update_root} to finish.")
        self._restart()

    def _restart(self):
        self.lab_version.setText("Restarting...")
        cmd = self_update.restart_cmd(os.getpid())
        QProcess.startDetached(cmd[0], cmd[1:])
        self.win.quit_app()
