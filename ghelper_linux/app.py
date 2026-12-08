"""Tray app: one instance, tray icon that follows the GPU mode (like G-Helper), the main window,
the sub-windows, and the ASUS hotkey actions."""
from __future__ import annotations

import logging
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import actions, hotkeys, kwin, osd
from .autostart import Autostart
from .backend import asusd, gfx
from .backend.sensors import Sensors
from .controller import Controller
from .events import events
from .ui import theme

log = logging.getLogger("ghelper")
SOCKET = "ghelper-linux"
TRAY_ICON = {"eco": "eco.ico", "standard": "standard.ico", "optimized": "standard.ico", "ultimate": "ultimate.ico"}


def send_to_running(msg: str) -> bool:
    s = QLocalSocket()
    s.connectToServer(SOCKET)
    if not s.waitForConnected(300):
        return False
    s.write(msg.encode())
    s.flush()
    s.waitForBytesWritten(300)
    s.disconnectFromServer()
    return True


class App:
    def __init__(self, qapp: QApplication):
        self.qapp = qapp
        self.ctl = Controller()
        self.autostart = Autostart()
        self.windows = {}
        from .ui.settings import SettingsWindow
        self.main = SettingsWindow(self.ctl, open_fans=lambda: self.open("fans"), open_extra=lambda: self.open("extra"),
                                   open_slash=lambda: self.open("slash"), open_updates=lambda: self.open("updates"),
                                   quit_app=self.quit, autostart=self.autostart)
        self.main.setWindowIcon(theme.icon("standard.ico"))

        self.server = QLocalServer()
        QLocalServer.removeServer(SOCKET)
        self.server.listen(SOCKET)
        self.server.newConnection.connect(self._on_message)

        self.tray = QSystemTrayIcon(theme.icon("standard.ico"))
        self.tray.setToolTip("G-Helper Linux")
        self.tray.activated.connect(self._on_tray)
        self.menu = self._menu()  # keep a reference: Qt doesn't own a tray menu
        self.tray.setContextMenu(self.menu)
        self.tray.show()
        self._tray_timer = QTimer()
        self._tray_timer.timeout.connect(self.update_tray)
        self._tray_timer.start(5000)
        self.update_tray()

        self._last_key: dict[str, float] = {}
        self.keys = hotkeys.HotkeyReader()
        self.keys.pressed.connect(self.on_hotkey)
        if not self.keys.start():
            log.info("hotkeys off: %s", hotkeys.available()[1])

        self.ctl.update_idle(Sensors().read().on_battery)
        ev = events()                      # power source, resume and lid, for every feature
        ev.power_changed.connect(self.on_power_change)
        ev.resumed.connect(self.on_resume)
        kwin.load(bool(self.ctl.cfg.get("topmost")))  # G-Helper window placement (bottom-right, sub-windows to the left)

        from . import services
        services.start_all(self.ctl)

        # Apply the current mode's saved limits once at start (G-Helper does this on launch).
        try:
            self.ctl.apply_mode_settings(self.ctl.mode())
        except asusd.AsusdError as e:
            log.warning("startup apply: %s", e)

    # ------------------------------------------------------------ windows
    def open(self, name: str):
        w = self.windows.get(name)
        if w is None:
            from .ui import windows
            w = windows.create(name, self.ctl)
            w.setWindowIcon(theme.icon("standard.ico"))
            self.windows[name] = w
        w.show()
        w.raise_()
        w.activateWindow()

    def on_power_change(self, on_battery: bool):
        self.ctl.on_power_change(on_battery)
        self.update_tray()
        if self.main.isVisible():
            self.main.refresh()

    def on_resume(self):
        """Firmware can drop custom fan curves / limits across sleep (G-Helper re-applies on wake)."""
        try:
            self.ctl.apply_mode_settings(self.ctl.mode())
        except Exception as e:  # noqa: BLE001
            log.warning("resume apply: %s", e)

    def show_main(self):
        self.main.show()
        self.main.raise_()
        self.main.activateWindow()

    def toggle_main(self):
        if self.main.isVisible() and self.main.isActiveWindow():
            self.main.hide()
        else:
            self.show_main()

    def quit(self):
        from . import services
        services.stop_all()
        self.ctl.idle.stop()
        kwin.unload()
        self.tray.hide()
        self.qapp.quit()

    # ------------------------------------------------------------ tray
    def _menu(self) -> QMenu:
        m = QMenu()
        for mode in self.ctl.modes():                       # Silent, Balanced, Turbo, then custom modes
            a = QAction(self.ctl.mode_name(mode), m)
            a.triggered.connect(lambda _=False, mode=mode: self.run(lambda: self.ctl.set_mode(mode, osd.show)))
            m.addAction(a)
        m.addSeparator()
        for g in ("eco", "standard", "optimized", "ultimate"):
            a = QAction(g.capitalize(), m)
            a.triggered.connect(lambda _=False, g=g: self.set_gpu(g))
            m.addAction(a)
        m.addSeparator()
        a = QAction("Open G-Helper", m)
        a.triggered.connect(self.show_main)
        m.addAction(a)
        a = QAction("Quit", m)
        a.triggered.connect(self.quit)
        m.addAction(a)
        return m

    def _on_tray(self, reason):
        if reason == QSystemTrayIcon.Trigger:
            self.toggle_main()

    def update_tray(self):
        try:
            gm = self.ctl.gpu_mode()
            mode = self.ctl.mode()
        except Exception:
            return
        self.tray.setIcon(theme.icon(TRAY_ICON.get(gm, "standard.ico")))
        self.tray.setToolTip(f"G-Helper Linux\n{mode.capitalize()} · GPU {gm.capitalize()}")

    def set_gpu(self, name):
        if name == "ultimate" and self.ctl.gpu_mode() != "ultimate":
            from PySide6.QtWidgets import QMessageBox
            if QMessageBox.question(None, "G-Helper Linux", "Switching to Ultimate needs a reboot. Continue?") \
                    != QMessageBox.Yes:
                return
        def go():
            on_bat = Sensors().read().on_battery
            target = self.ctl.optimized_target(on_bat) if name == "optimized" else name
            if target == "eco" and gfx.gpu_processes():
                from PySide6.QtWidgets import QMessageBox
                names = ", ".join(sorted({n for _, n in gfx.gpu_processes()}))
                if not self.ctl.cfg.get("gpu_stop_apps") and QMessageBox.question(
                        None, "Eco mode", f"These apps use the NVIDIA GPU and block Eco mode:\n{names}\n\nStop them?"
                ) != QMessageBox.Yes:
                    return
                gfx.stop_gpu_apps()
            act = self.ctl.set_gpu_mode(name, on_bat)
            if act in ("logout", "reboot"):
                osd.show(f"GPU {name.capitalize()}: {act} to finish", "video-display")
            self.main.refresh()
            self.update_tray()
        self.run(go)

    def run(self, fn):
        try:
            fn()
        except Exception as e:
            log.warning("%s", e)
            self.tray.showMessage("G-Helper Linux", str(e), QSystemTrayIcon.Warning, 4000)
        if self.main.isVisible():
            self.main.refresh()

    # ------------------------------------------------------------ hotkeys / IPC
    def on_hotkey(self, key: str):
        import time
        now = time.monotonic()
        if now - self._last_key.get(key, 0) < 0.35:  # one action per press
            return
        self._last_key[key] = now
        action = {**hotkeys.DEFAULT_BINDINGS, **self.ctl.cfg.get("bindings", {})}.get(key, "none")
        self.do(action)

    def do(self, action: str):
        if action == "app":
            self.toggle_main()
        elif action != "none":
            self.run(lambda: actions.run(self.ctl, action))
            self.update_tray()

    def _on_message(self):
        conn = self.server.nextPendingConnection()
        conn.waitForReadyRead(300)
        msg = bytes(conn.readAll()).decode(errors="ignore").strip()
        conn.disconnectFromServer()
        if msg == "show":
            self.show_main()
        elif msg.startswith("key:") and msg[4:] in hotkeys.DEFAULT_BINDINGS:
            self.on_hotkey(msg[4:])
        elif msg.startswith("open:") and msg[5:] in __import__("ghelper_linux.ui.windows", fromlist=["names"]).names():
            self.show_main()
            self.open(msg[5:])
        elif msg.startswith("ops:"):
            import json
            try:
                ops = json.loads(msg[4:])
            except ValueError:
                return
            self.run(lambda: actions.run_ops(self.ctl, ops))
            self.update_tray()
        elif msg in hotkeys.ACTIONS or msg in ("kbd_idle", "kbd_wake"):
            self.do(msg)


def run_gui(show: bool) -> int:
    QGuiApplication.setDesktopFileName("ghelper-linux")
    qapp = QApplication(sys.argv)
    qapp.setApplicationName("G-Helper Linux")
    qapp.setQuitOnLastWindowClosed(False)
    if send_to_running("show" if show else "tray"):
        return 0
    qapp.setStyleSheet(theme.QSS)
    qapp.setWindowIcon(theme.icon("standard.ico"))
    if not QSystemTrayIcon.isSystemTrayAvailable():
        show = True
    app = App(qapp)
    if show:
        app.show_main()
    return qapp.exec()
