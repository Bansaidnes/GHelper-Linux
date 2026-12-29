"""Tray app: one instance, tray icon that follows the GPU mode (like G-Helper), the main window,
the sub-windows, and the ASUS hotkey actions."""
from __future__ import annotations

import logging
import os
import sys
import time

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QAction, QGuiApplication
from PySide6.QtNetwork import QLocalServer
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import __version__, actions, applog, cli_ops, hotkeys, ipc, kwin, osd, tray
from .autostart import Autostart
from .backend import asusd, gfx, gpu_switch, xgm_live
from .backend import sensors
from .controller import Controller
from .events import events
from .ui import theme

log = logging.getLogger("ghelper")
SOCKET = ipc.NAME


PORTAL_EVERY = 30.0                     # seconds between questions to the portal: the tray ticks every 2 s
PORTAL_EVERY_MAX = 600.0
_portal = {"next": 0.0, "wait": PORTAL_EVERY, "dark": None}


def _portal_color_scheme() -> bool | None:
    """The desktop portal's dark/light preference, for desktops Qt can't tell (Niri, Hyprland, Sway). Runs on the GUI
    thread, so the call goes straight to the bus: a dbus proxy object would first wait up to 25 s for a portal that
    doesn't start, whatever the timeout. A portal that doesn't answer is asked less and less often."""
    if os.environ.get("GHELPER_SYSFS_ROOT") or os.environ.get("GHELPER_OFFLINE"):
        return None
    if time.monotonic() < _portal["next"]:
        return _portal["dark"]
    wait = PORTAL_EVERY
    try:
        import dbus
        val = int(dbus.SessionBus().call_blocking(
            "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop", "org.freedesktop.portal.Settings",
            "Read", "ss", ("org.freedesktop.appearance", "color-scheme"), timeout=0.5))
        _portal["dark"] = {1: True, 2: False}.get(val)      # 0: no preference
    except Exception as e:  # noqa: BLE001  (no dbus, no portal, no answer: keep the last known one)
        log.debug("portal color scheme: %s", e)
        wait = min(_portal["wait"] * 2, PORTAL_EVERY_MAX)
    _portal["wait"], _portal["next"] = wait, time.monotonic() + wait
    return _portal["dark"]


def is_dark() -> bool:
    """Dark system theme (CheckSystemDarkModeStatus): picks the light B/W tray icons."""
    from PySide6.QtCore import Qt
    hints = QGuiApplication.styleHints()
    try:
        scheme = hints.colorScheme()
        if scheme != Qt.ColorScheme.Unknown:
            return scheme == Qt.ColorScheme.Dark
    except AttributeError:
        pass
    portal = _portal_color_scheme()
    if portal is not None:
        return portal
    return QGuiApplication.palette().window().color().lightness() < 128


class IdleBridge(QObject):
    """Brings the idle watcher's callbacks to the GUI thread: a backlight change can restart the lighting timers, and
    a QTimer only runs on the thread it belongs to."""
    idle = Signal()
    wake = Signal()

    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.idle.connect(self._idle)
        self.wake.connect(self._wake)
        ctl.idle.on_idle, ctl.idle.on_resume = self.idle.emit, self.wake.emit

    def _idle(self):
        self.ctl.kbd_idle()

    def _wake(self):
        self.ctl.kbd_wake()


class App:
    def __init__(self, qapp: QApplication):
        self.qapp = qapp
        from . import config
        self.first_start = not config.PATH.exists()          # before anything saves: never run on this account
        self._gpu_job = None                                 # the GPU switch running on a worker, if any
        self._optimized_again = False                        # the power source changed while it ran
        self._resumed_at = -1e9
        self.ctl = Controller()
        self.autostart = Autostart()
        from .ui.settings import SettingsWindow
        # fans/extra/slash/updates/matrix/handheld/mouse/overlay windows are managed by the main window
        self.main = SettingsWindow(self.ctl, quit_app=self.quit, autostart=self.autostart,
                                   window_icon=theme.icon("app.png"))
        self.main.setWindowIcon(theme.icon("app.png"))
        self.main.toggle_overlay = self.toggle_overlay
        from .ui.setup_prompt import AppImageSetup
        self.setup = AppImageSetup(self.ctl, self.main)      # AppImage: user files now, root files when shown
        self.setup.start()
        from .ui import asusctl_prompt
        asusctl_prompt.set_quit(self.quit)
        if self.first_start:
            QTimer.singleShot(1500, self.setup.offer_asusctl)   # first start ever: offer asusctl, centred

        self.server = QLocalServer()
        QLocalServer.removeServer(ipc.own(SOCKET))
        if not self.server.listen(ipc.own(SOCKET)):
            log.warning("shortcuts can't reach the app: %s", self.server.errorString())
        self.server.newConnection.connect(self._on_message)

        from . import overlay
        from .backend import battery
        osd.install_toast()
        self.overlay = overlay.controller(self.ctl)
        self.charge = battery.FullCharge(self.ctl)
        self._icon_state = None
        self._snap = None
        self.tray = QSystemTrayIcon(theme.icon("standard.ico"))
        self.tray.setToolTip("G-Helper Linux")
        self.tray.activated.connect(self._on_tray)
        self.menu = QMenu()                               # keep a reference: Qt doesn't own a tray menu
        self.menu.aboutToShow.connect(self.rebuild_menu)  # SetContextMenu: modes, GPU modes and checks stay current
        self.rebuild_menu()
        self.tray.setContextMenu(self.menu)
        self.tray.show()
        self._was_eco = False
        events().tick.connect(self.on_tick)
        self.update_tray()

        self._last_key: dict[str, float] = {}
        self.keys = hotkeys.HotkeyReader()
        self.keys.pressed.connect(self.on_hotkey)
        if not self.keys.start():
            log.info("hotkeys off: %s", hotkeys.available()[1])

        self.idle_bridge = IdleBridge(self.ctl)
        self.ctl.update_idle(sensors.on_battery())
        ev = events()                      # power source, resume and lid, for every feature
        ev.power_changed.connect(self.on_power_change)
        ev.resumed.connect(self.on_resume)
        kwin.load(bool(self.ctl.cfg.get("topmost")))  # G-Helper window placement (bottom-right, sub-windows to the left)

        from . import services
        services.start_all(self.ctl)
        self.overlay.apply()               # "if (AppConfig.IsOverlay()) hardwareOverlay.StartOverlay()"

        self.run_quiet(lambda: self.charge.auto(init=True))     # AutoBattery(init): the saved charge limit

        # The mode last used on this power source, with its saved limits (G-Helper's AutoPerformance on launch)
        try:
            log.info("mode at start: %s", self.ctl.start_mode(ev.on_battery))
        except asusd.AsusdError as e:
            log.warning("startup apply: %s", e)
        from .logind import model_hooks                 # before sleep/shutdown resets (a few models only)
        self.hooks = model_hooks(self.ctl)
        self.hooks.after_sleep = ev.woke.emit
        if self.hooks.start():
            log.info("sleep/shutdown hooks on")
        on_bat = sensors.on_battery()           # boot fixes for the GPU, then Optimized
        self.switch_gpu(lambda: gpu_switch.startup(self.ctl, on_bat), quiet=True)

    # ------------------------------------------------------------ windows
    @property
    def windows(self) -> dict:
        return self.main.child_windows

    def open(self, name: str, toggle: bool = False):
        return self.main.open_window(name, toggle=toggle)

    def on_power_change(self, on_battery: bool):
        self.ctl.on_power_change(on_battery)
        self.optimized_check()
        self.run_quiet(self.charge.auto)
        self.update_tray()
        if self.main.isVisible():
            self.main.refresh_soon()

    RESUME_DELAY_MS = 3000          # upstream waits for the EC after wake
    RESUME_DEBOUNCE_S = 10.0        # ... and ignores a second wake event within 10 s

    def on_resume(self):
        import time
        now = time.clock_gettime(time.CLOCK_BOOTTIME)       # counts sleep: a short wake, then hours asleep, isn't twice
        if now - self._resumed_at < self.RESUME_DEBOUNCE_S:
            return
        self._resumed_at = now
        QTimer.singleShot(self.RESUME_DELAY_MS, self._after_resume)

    def _after_resume(self):
        """Firmware can drop custom fan curves / limits across sleep (G-Helper re-applies on wake). After the
        sleep reset (Balanced before sleep) the user's mode is set again as a whole."""
        self.run_quiet(self.charge.auto)
        try:
            hooks = getattr(self, "hooks", None)
            if hooks is not None and hooks.reset_done:
                hooks.reset_done = False
                try:
                    self.ctl.apply_mode(self.ctl.cfg.get("performance_mode") or "balanced", set_profile=True)
                finally:
                    self.ctl.mode_hops -= 1
            else:
                self.ctl.apply_mode_settings(self.ctl.mode())
        except Exception as e:  # noqa: BLE001
            log.warning("resume apply: %s", e)
        self.optimized_check()

    def show_main(self):
        if not self.main.isVisible():
            self.place_main()
        self.main.show()
        self.main.raise_()
        self.main.activateWindow()
        if not self.setup.asked:
            QTimer.singleShot(400, self.setup.offer_system)

    def place_main(self):
        """Settings.SettingsToggle: bottom-right of the work area, 10 px from the edges (on Wayland a window
        manager script does this: kwin/place.js)."""
        if QGuiApplication.platformName() not in ("xcb", "windows", "cocoa"):
            return
        scr = QGuiApplication.primaryScreen().availableGeometry()
        self.main.adjustSize()
        w, h = self.main.width(), self.main.height()
        y = scr.bottom() - 10 - h
        if self.ctl.model.is_ally:
            y = max(10, scr.height() - 110 - h)
        self.main.move(scr.right() - 10 - w, max(scr.top() + 10, y))

    def settings_toggle(self, check_focus: bool = True, tray_click: bool = False):
        """Program.SettingsToggle: a visible window that lost the focus is raised first, a focused one is hidden
        (HideAll closes every window); a tray click that just took the focus away still counts as focused."""
        if self.main.isVisible():
            if check_focus and not self.main.has_any_focus(tray_click) and not self.ctl.cfg.get("topmost"):
                self.main.raise_()
                self.main.activateWindow()
            else:
                self.main.hide()
        else:
            self.show_main()

    def toggle_main(self):
        self.settings_toggle()

    def toggle_overlay(self):
        self.overlay.toggle()
        self.rebuild_menu()
        if self.main.isVisible():
            self.main.refresh_soon()

    def quit(self):
        from . import services
        services.stop_all()
        self.overlay.stop()
        self.ctl.idle.stop()
        if getattr(self, "hooks", None) is not None:
            self.hooks.stop()
        kwin.unload()
        self.tray.hide()
        self.qapp.quit()

    # ------------------------------------------------------------ tray
    def rebuild_menu(self):
        """Settings.SetContextMenu: Performance Mode, GPU Mode (where the laptop has them), tray icon options,
        Overlay, Open, Quit (rows from tray.menu_spec)."""
        if xgm_live.busy:               # the firmware attributes block (~25 s) while the XG Mobile switches
            return
        from .ui.sections.gpu import gpu_modes
        m = self.menu
        m.clear()
        cfg = self.ctl.cfg
        current = gm = None
        try:
            current = self.ctl.mode()
        except Exception:  # noqa: BLE001
            pass
        modes = gpu_modes(self.ctl)
        if modes:
            try:
                gm = self.ctl.gpu_mode()
            except Exception:  # noqa: BLE001
                gm = None
        actions_ = {"bw_icon": lambda: self.toggle_cfg("bw_icon"), "icon_mode": lambda: self.toggle_cfg("icon_mode"),
                    "overlay": self.toggle_overlay, "overlay_game": self.toggle_overlay_game_only,
                    "open": self.show_main, "quit": self.quit}
        for key, text, checked, enabled in tray.menu_spec(
                self.ctl.modes(), {x: self.ctl.mode_name(x) for x in self.ctl.modes()}, current, modes, gm,
                cfg.get("bw_icon"), cfg.get("icon_mode"), self.overlay.enabled, self.overlay.game_only):
            if key == "sep":
                m.addSeparator()
                continue
            a = QAction(text, m)
            a.setEnabled(enabled)
            if checked is not None:
                a.setCheckable(True)
                a.setChecked(checked)
            if key.startswith("mode:"):
                mode = key[5:]
                a.triggered.connect(lambda _=False, mode=mode: self.run(lambda: self.ctl.set_mode(mode, osd.show)))
            elif key.startswith("gpu:"):
                a.triggered.connect(lambda _=False, g=key[4:]: self.set_gpu(g))
            elif key in actions_:
                a.triggered.connect(lambda _=False, fn=actions_[key]: fn())
            m.addAction(a)

    def toggle_cfg(self, key: str):
        self.ctl.cfg[key] = 0 if self.ctl.cfg.get(key) else 1
        self.ctl.save()
        self.update_tray()

    def toggle_overlay_game_only(self):
        self.overlay.toggle_game_only()
        self.rebuild_menu()

    def _on_tray(self, reason):
        if reason == QSystemTrayIcon.Trigger:               # left click: TrayIcon_MouseClick -> SettingsToggle
            self.settings_toggle(tray_click=True)

    def run_quiet(self, fn):
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - no charge control on this battery, asusd missing...
            log.info("%s", e)

    def on_tick(self, snap):
        self._snap = snap
        self.run_quiet(lambda: self.charge.tick(snap.battery_pct))
        self.update_tray()

    def update_tray(self):
        """VisualiseIcon + the tray text: icon by GPU mode (or performance mode), B/W set for light/dark panels."""
        if xgm_live.busy:
            return
        try:
            mode = self.ctl.mode()
            base = self.ctl.mode_base(mode)
            try:
                real = gfx.mode()
                gpu_name = None if self.ctl.model.no_gpu else real
            except gfx.GfxError:                # no GPU modes
                real, gpu_name = "standard", None
        except Exception:  # noqa: BLE001
            return
        if self._gpu_job is None:
            if self._was_eco and real != "eco":     # GPU limits aren't written in Eco: do it now
                import threading

                def gpu_limits():
                    self.run_quiet(lambda: self.ctl.set_gpu_power(mode))
                    self.run_quiet(lambda: self.ctl.apply_gpu_clocks(mode))
                threading.Thread(target=gpu_limits, daemon=True).start()
            self._was_eco = real == "eco"
        cfg = self.ctl.cfg
        gpu = tray.effective_gpu_mode(real, base, bool(cfg.get("icon_mode")))
        bw = bool(cfg.get("bw_icon"))
        state = (gpu, bw, is_dark() if bw else False)
        if state != self._icon_state:
            self._icon_state = state
            self.tray.setIcon(theme.icon(tray.icon_file(*state)))
        tip = "G-Helper Linux\n" + tray.tooltip(self.ctl.mode_name(mode), gpu_name, self._snap, self.main.fan_text)
        if tip != self.tray.toolTip():              # each one goes to the desktop's panel over D-Bus
            self.tray.setToolTip(tip)

    def set_gpu(self, name):
        if name == "ultimate" and self.ctl.gpu_mode() != "ultimate":
            from PySide6.QtWidgets import QMessageBox
            if QMessageBox.question(None, "Ultimate mode", gpu_switch.ULTIMATE_TEXT) != QMessageBox.Yes:
                return
        on_bat = sensors.on_battery()
        p = gpu_switch.plan(self.ctl, name, on_bat)
        confirmed = False
        if gpu_switch.needs_confirm(self.ctl, p):
            from PySide6.QtWidgets import QMessageBox
            if QMessageBox.question(None, "Eco mode", gpu_switch.confirm_text(self.ctl, p)) != QMessageBox.Yes:
                return
            confirmed = True
        if self._gpu_job is None:          # feedback right away: a switch can take a while
            osd.show(f"Switching to {p.target.capitalize()}...", "video-display")
        self.switch_gpu(lambda: gpu_switch.run(self.ctl, name, on_bat, confirmed=confirmed, check_sleep=True))

    def switch_gpu(self, job, quiet: bool = False):
        """A GPU switch on a worker thread (pkexec and the firmware can take minutes); one at a time."""
        from .ui.peripherals_widgets import Background
        if self._gpu_job is not None:
            if not quiet:
                osd.show("A GPU switch is still running", "video-display")
            return
        self._gpu_job = Background()
        self._gpu_job.done.connect(lambda res: self._gpu_done(res, quiet))
        self._gpu_job.run(job)

    def _gpu_done(self, res, quiet: bool):
        self._gpu_job = None
        if isinstance(res, Exception):
            log.warning("gpu switch: %s", res)
            if not quiet:
                self.tray.showMessage("G-Helper Linux", str(res), QSystemTrayIcon.Warning, 4000)
        elif res.error or res.skipped:
            log.info("gpu switch: %s", gpu_switch.describe(res))
            if res.error and not quiet:
                self.tray.showMessage("G-Helper Linux", res.error, QSystemTrayIcon.Warning, 4000)
        elif res.warning and not quiet:
            log.info("gpu switch: %s", gpu_switch.describe(res))
            self.tray.showMessage("G-Helper Linux", res.warning, QSystemTrayIcon.Warning, 8000)
        elif res.action != "nothing" or not quiet:
            osd.show(gpu_switch.describe(res), "video-display")
        self.update_tray()
        if self.main.isVisible():
            self.main.refresh_soon()
        if self._optimized_again:
            self._optimized_again = False
            self.optimized_check()

    def optimized_check(self):
        """Optimized: Eco on battery, Standard on the charger. On a charger change, at start and after resume
        (upstream re-checks there too: booting on battery must not leave the dGPU on)."""
        if not self.ctl.cfg.get("gpu_auto"):
            return
        if self._gpu_job is not None:               # checked again when that switch is done
            self._optimized_again = True
            return
        on_bat = sensors.on_battery()
        self.switch_gpu(lambda: gpu_switch.run(self.ctl, "optimized", on_bat, auto=True), quiet=True)

    def run(self, fn):
        try:
            fn()
        except Exception as e:
            log.warning("%s", e)
            self.tray.showMessage("G-Helper Linux", str(e), QSystemTrayIcon.Warning, 4000)
        if self.main.isVisible():
            self.main.refresh_soon()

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
        elif action == "gpu":
            self.run(lambda: self.gpu_op(actions.gpu_toggle_target(self.ctl)))
        elif action != "none":
            self.run(lambda: actions.run(self.ctl, action))
            self.update_tray()

    def gpu_op(self, name: str):
        """A GPU switch asked for by a hotkey or the command line: on the worker, one at a time, like the tray's."""
        on_bat = sensors.on_battery()
        self.switch_gpu(lambda: gpu_switch.run(self.ctl, name, on_bat))

    def _on_message(self):
        conn = self.server.nextPendingConnection()
        conn.disconnected.connect(conn.deleteLater)
        conn.waitForReadyRead(300)
        msg = bytes(conn.readAll()).decode(errors="ignore").strip()
        conn.disconnectFromServer()
        if msg == "show":
            self.show_main()
        elif msg.startswith("key:") and msg[4:] in hotkeys.DEFAULT_BINDINGS:
            self.on_hotkey(msg[4:])
        elif msg.startswith("open:"):
            from .ui import windows
            name, _, arg = msg[5:].partition(":")
            if name in windows.names():
                self.show_main()
                w = self.open(name)
                if name == "fans" and arg.isdigit() and w is not None:      # upstream: `GHelper cpu|gpu|uv`
                    w.show_tab(int(arg))
        elif msg.startswith("ops:"):
            import json
            try:
                ops = json.loads(msg[4:])
            except ValueError:
                return
            gpu = [v for k, v in ops if k == "gpu"]
            self.run(lambda: cli_ops.run_ops(self.ctl, [o for o in ops if o[0] != "gpu"], self.overlay))
            for name in gpu[-1:]:           # takes seconds to minutes: not on the GUI thread
                self.run(lambda: self.gpu_op(name))
            self.rebuild_menu()
            self.update_tray()
        elif msg in hotkeys.ACTIONS or msg in ("kbd_idle", "kbd_wake"):
            self.do(msg)


def run_gui(show: bool) -> int:
    if ipc.send("show" if show else "tray", SOCKET):        # one instance: the running one takes over
        return 0
    applog.start()
    log.info("G-Helper Linux %s starts", __version__)
    QGuiApplication.setDesktopFileName("ghelper-linux")
    qapp = QApplication(sys.argv)
    qapp.setApplicationName("G-Helper Linux")
    qapp.setQuitOnLastWindowClosed(False)
    qapp.setStyleSheet(theme.QSS)
    qapp.setWindowIcon(theme.icon("app.png"))
    if not QSystemTrayIcon.isSystemTrayAvailable():
        show = True
    app = App(qapp)
    if show:
        app.show_main()
    return qapp.exec()
