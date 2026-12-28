"""Desktop abstraction: what G-Helper needs from the compositor / desktop environment.

`Desktop` holds safe generic defaults (freedesktop notifications for the OSD, "unsupported" for the rest);
kde.py / gnome.py / wlroots.py / x11.py override what their desktop can do. Every method that fails raises
`DisplayError` -- FileNotFoundError, CalledProcessError and DBusException never escape."""
from __future__ import annotations

import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from ..backend.display import DisplayError

log = logging.getLogger("ghelper")

PANEL_RE = re.compile(r"^(?:eDP|LVDS|DSI)", re.I)
IDLE_CANDIDATES = [Path.home() / ".local/lib/ghelper-linux/ghelper-idle", Path("/usr/lib/ghelper-linux/ghelper-idle"),
                   Path(__file__).resolve().parent.parent.parent / "idle-helper/ghelper-idle"]


# ---------------------------------------------------------------- helpers
QT_TOOLS = {"kscreen-doctor", "kreadconfig6", "kwriteconfig6", "qdbus6", "qdbus-qt6"}


def qt_env() -> dict:
    """Environment for Qt-based CLI tools: QT_QPA_PLATFORM=offscreen (our smoke renders) makes kscreen-doctor
    return nothing, and QT_SCALE_FACTOR is meant for our own windows only."""
    env = dict(os.environ)
    env.pop("QT_QPA_PLATFORM", None)
    env.pop("QT_SCALE_FACTOR", None)
    return env


def run(argv: list[str], timeout: float = 10, check: bool = True, c_locale: bool = False) -> str:
    """Run a tool and return stdout; every failure becomes DisplayError. c_locale: untranslated output, for
    tools whose text is parsed (pactl prints "Mute: ja" in German)."""
    try:
        env = qt_env() if os.path.basename(argv[0]) in QT_TOOLS else None
        if c_locale:
            env = {**(env or os.environ), "LC_ALL": "C"}
        r = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, env=env)
    except FileNotFoundError as e:
        raise DisplayError(f"{argv[0]} not found") from e
    except subprocess.TimeoutExpired as e:
        raise DisplayError(f"{argv[0]} timed out") from e
    except OSError as e:
        raise DisplayError(f"{argv[0]}: {e}") from e
    if check and r.returncode:
        raise DisplayError((r.stderr or r.stdout or "").strip() or f"{argv[0]} failed ({r.returncode})")
    return r.stdout or ""


def which(tool: str) -> bool:
    import shutil
    return shutil.which(tool) is not None


def session_bus(private: bool = False):
    try:
        import dbus
        return dbus.SessionBus(private=private)
    except Exception as e:
        raise DisplayError(f"session bus unavailable: {e}") from e


def dbus_call(bus, name: str, path: str, iface: str, method: str, *args, signature: str | None = None,
              timeout: float = 5):
    """Blocking D-Bus method call; any failure becomes DisplayError."""
    try:
        obj = bus.get_object(name, path, introspect=False)
        fn = obj.get_dbus_method(method, iface)
        kw = {"timeout": timeout}
        if signature is not None:
            kw["signature"] = signature
        return fn(*args, **kw)
    except Exception as e:
        raise DisplayError(f"{name} {method}: {e}") from e


def name_has_owner(name: str) -> bool:
    try:
        bus = session_bus()
        return bool(dbus_call(bus, "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                              "NameHasOwner", name, timeout=2))
    except DisplayError:
        return False


def drm_dir() -> Path:
    """/sys/class/drm, honouring GHELPER_SYSFS_ROOT as a prefix for /sys (tests, containers)."""
    return Path(os.environ.get("GHELPER_SYSFS_ROOT", "") + "/sys/class/drm")


def detect_panel() -> str | None:
    """Connector name of the connected internal panel ('eDP-1'), from DRM sysfs."""
    d = drm_dir()
    try:
        entries = sorted(d.iterdir())
    except OSError:
        return None
    for p in entries:
        m = re.fullmatch(r"card\d+-((?:eDP|LVDS|DSI)-.+)", p.name)
        if not m:
            continue
        try:
            if (p / "status").read_text().strip() == "connected":
                return m.group(1)
        except OSError:
            continue
    return None


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def pick_panel(names: list[str], hint: str | None) -> str | None:
    """Choose the internal panel among compositor output names (the sysfs name may differ: eDP-1 vs eDP1)."""
    if hint:
        for n in names:
            if _norm(n) == _norm(hint):
                return n
    return next((n for n in names if PANEL_RE.match(n)), None)


def nearest(rates: list[int], hz: int) -> int:
    return min(rates, key=lambda r: abs(r - hz))


def idle_helper() -> Path | None:
    return next((p for p in IDLE_CANDIDATES if p.exists()), None)


# ---------------------------------------------------------------- idle watchers
class HelperIdleWatcher:
    """Runs the ext-idle-notify-v1 Wayland helper (idle-helper/ghelper-idle): prints 'idle' / 'resume'."""

    def __init__(self, on_idle=None, on_resume=None):
        self.on_idle, self.on_resume = on_idle, on_resume
        self.proc: subprocess.Popen | None = None
        self.seconds = 0
        self.quick_exits = 0                # restarts after a crash, capped so a broken helper can't loop

    def set_timeout(self, seconds: int):
        alive = self.proc is not None and self.proc.poll() is None
        if seconds == self.seconds and alive == (seconds > 0):
            return
        self.stop()
        self.seconds = seconds
        exe = idle_helper()
        if seconds <= 0 or not exe:
            return
        try:
            self.proc = subprocess.Popen([str(exe), str(seconds)], stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, text=True)
        except OSError as e:
            log.info("idle helper failed to start: %s", e)
            self.proc = None
            return
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()

    def _read(self, proc):
        started = time.monotonic()
        for line in proc.stdout:
            cb = self.on_idle if line.strip() == "idle" else self.on_resume
            if cb:
                try:
                    cb()
                except Exception:
                    pass
        # the helper died (compositor restart): start it again, or the backlight timeout stops working
        self.quick_exits = self.quick_exits + 1 if time.monotonic() - started < 60 else 0
        if self.quick_exits > 5:
            log.warning("idle helper keeps exiting: keyboard backlight timeout off until the next change")
            return
        time.sleep(5)
        if self.proc is proc and self.seconds > 0:
            log.info("idle helper exited: starting it again")
            self.set_timeout(self.seconds)

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None


class PollingIdleWatcher:
    """Idle detection by polling an idle-time source (ms since last input): GNOME Mutter, X11 XScreenSaver.

    `source_factory()` is called inside the polling thread and returns an object with read() -> ms and close().
    `tick(idle_ms)` is the whole state machine, so a QTimer can drive it instead of the thread."""

    def __init__(self, source_factory, on_idle=None, on_resume=None, interval: float = 2.0):
        self.source_factory, self.interval = source_factory, interval
        self.on_idle, self.on_resume = on_idle, on_resume
        self.seconds = 0
        self.idle = False
        self._stop: threading.Event | None = None

    def tick(self, idle_ms: float):
        limit = self.seconds * 1000
        if limit <= 0:
            return
        if not self.idle and idle_ms >= limit:
            self.idle = True
            cb = self.on_idle
        elif self.idle and idle_ms < limit:
            self.idle = False
            cb = self.on_resume
        else:
            return
        if cb:
            try:
                cb()
            except Exception:
                pass

    def set_timeout(self, seconds: int):
        if seconds == self.seconds and (self._stop is not None) == (seconds > 0):
            return
        self.stop()
        self.seconds = seconds
        if seconds <= 0:
            return
        self._stop = ev = threading.Event()
        threading.Thread(target=self._loop, args=(ev,), daemon=True).start()

    def _loop(self, ev: threading.Event):
        try:
            src = self.source_factory()
        except Exception as e:
            log.info("idle source unavailable: %s", e)
            return
        try:
            while not ev.wait(self.interval):
                try:
                    self.tick(src.read())
                except Exception as e:
                    log.debug("idle poll failed: %s", e)
        finally:
            try:
                src.close()
            except Exception:
                pass

    def stop(self):
        if self._stop is not None:
            self._stop.set()
        self._stop = None
        self.idle = False


# ---------------------------------------------------------------- generic notification OSD
class Notifier:
    """org.freedesktop.Notifications toast; each one replaces the previous (replaces_id), short expiry."""

    def __init__(self, bus_factory=None, expire_ms: int = 1500):
        self.bus_factory = bus_factory or (lambda: session_bus(private=True))
        self.expire_ms = expire_ms
        self.last_id = 0
        self.lock = threading.Lock()

    def notify(self, text: str, icon: str | None = None):
        with self.lock:
            bus = self.bus_factory()
            try:
                nid = dbus_call(bus, "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                                "org.freedesktop.Notifications", "Notify", "G-Helper", self.last_id,
                                icon or "preferences-system", "G-Helper", text, [],
                                {"transient": True, "urgency": 0}, self.expire_ms,
                                signature="susssasa{sv}i")
                self.last_id = int(nid)
            finally:
                try:
                    bus.close()
                except Exception:
                    pass

    def notify_async(self, text: str, icon: str | None = None):
        def work():
            try:
                self.notify(text, icon)
            except DisplayError as e:
                log.info("notification failed: %s", e)
        threading.Thread(target=work, daemon=True).start()


def alert(title: str, text: str, icon: str = "dialog-warning"):
    """A lasting desktop notification (kept in the history, unlike the OSD toast). Worker thread; never raises."""
    def work():
        bus = None
        try:
            bus = session_bus(private=True)
            dbus_call(bus, "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                      "org.freedesktop.Notifications", "Notify", "G-Helper Linux", 0, icon, title, text, [],
                      {"urgency": 1}, -1, signature="susssasa{sv}i")
        except Exception as e:  # noqa: BLE001
            log.info("notification failed: %s", e)
        finally:
            if bus is not None:
                try:
                    bus.close()
                except Exception:  # noqa: BLE001
                    pass
    threading.Thread(target=work, daemon=True).start()


# ---------------------------------------------------------------- Desktop
class Desktop:
    """Generic desktop: nothing but notifications (and the Wayland idle helper, if built)."""

    name = "generic"

    def __init__(self):
        self._notifier = Notifier()

    # ---- display
    def panel(self) -> str | None:
        """Internal panel connector name from DRM sysfs, e.g. 'eDP-1'."""
        return detect_panel()

    def _panel_info(self) -> dict | None:
        """{'name','width','height','current','rates'} for the panel at its current resolution, or None."""
        raise DisplayError(f"refresh rate control is not supported on {self.name}")

    def _apply_rate(self, info: dict, hz: int):
        raise DisplayError(f"refresh rate control is not supported on {self.name}")

    def internal(self) -> dict | None:
        return self._panel_info()

    def prefetch(self):
        """Run the slow reads behind internal() / hdr() ahead of time. Called on a worker thread."""

    def _need(self) -> dict:
        info = self._panel_info()
        if not info:
            raise DisplayError("No built-in display found")
        return info

    def refresh_rates(self) -> list[int]:
        return list(self._need()["rates"])

    def refresh_rate(self) -> int:
        return int(self._need()["current"])

    def set_refresh_rate(self, hz: int):
        info = self._need()
        self._apply_rate(info, nearest(info["rates"], hz))

    # ---- HDR
    def hdr_supported(self) -> bool:
        return False

    def hdr(self) -> bool:
        return False

    def set_hdr(self, on: bool):
        raise DisplayError(f"HDR control is not supported on {self.name}")

    # ---- ICC profile / Night Light: the building blocks of backend/color_visual.py
    def icc_supported(self) -> bool:
        """Can this desktop load a display (ICC) profile for the built-in panel?"""
        return False

    def icc_get(self) -> dict:
        """Current profile state ({'source': 'sRGB'|'EDID'|'ICC', 'path': str}) so it can be restored later."""
        return {}

    def icc_set(self, path: str | None, restore: dict | None = None):
        """Load the ICC file at `path` for the built-in panel; None removes ours and restores `restore`."""
        raise DisplayError(f"colour profiles are not supported on {self.name}")

    def vivid_supported(self) -> bool:
        """Can the built-in panel run without colour management (its full native gamut, for Vivid)?"""
        return False

    def set_vivid(self):
        """Stop colour-managing the built-in panel so colours use its full native gamut. icc_set(None, prev)
        puts the earlier state back."""
        raise DisplayError(f"Vivid is not supported on {self.name}")

    def night_light_supported(self) -> bool:
        return False

    def color_temp_supported(self) -> bool:
        return False

    def set_night_light(self, kelvin: int | None, restore: dict | None = None) -> dict | None:
        """Constant Night Light at `kelvin` (returns the previous settings), or None to put `restore` back."""
        raise DisplayError(f"Night Light is not supported on {self.name}")

    # colord (GNOME, X11): shared by those two backends
    def _colord_supported(self) -> bool:
        if not hasattr(self, "_colord_ok"):
            from ..backend import color_colord
            self._colord_ok = color_colord.available()
        return self._colord_ok

    def _colord_set(self, path: str | None):
        from ..backend import color_colord
        if path:
            color_colord.assign(path, self.panel(), "ghelper-" + Path(path).stem)
        else:
            color_colord.clear(self.panel(), "ghelper-")

    # ---- visual modes (GameVisual counterpart): names for the Fn+V cycle and the CLI
    def _visual(self):
        from ..backend import color_visual
        return color_visual.VisualControl(lambda: self, store=color_visual.control().store,
                                          vivo=color_visual.control().vivo)

    def visual_modes(self) -> list[str]:
        if not (self.icc_supported() or self.night_light_supported()):
            return []
        return self._visual().mode_names()

    def visual_mode(self) -> str:
        if not self.visual_modes():
            raise DisplayError(f"visual modes are not supported on {self.name}")
        return self._visual().current_name()

    def set_visual_mode(self, name: str):
        if not self.visual_modes():
            raise DisplayError(f"visual modes are not supported on {self.name}")
        self._visual().set_by_name(name)

    # ---- OSD
    def osd(self, text: str, icon_name: str | None = None):
        self._notifier.notify_async(text, icon_name)

    # ---- global shortcuts
    def shortcuts_supported(self) -> bool:
        return False

    def register_shortcuts(self, mapping: dict) -> bool:
        """mapping = {action_id: (description, default_key 'Ctrl+Shift+F12', command_argv)}."""
        return self.register_portal_shortcuts(mapping)

    def shortcut_on(self, key: str) -> bool:
        """Does a global shortcut, ours or another program's, act on `key` ('Launch (1)')?"""
        return False

    def unregister_shortcuts(self) -> bool:
        """Remove the shortcuts register_shortcuts added (install.sh --uninstall). False: nothing to do here."""
        return False

    def register_portal_shortcuts(self, mapping: dict) -> bool:
        """Best-effort XDG GlobalShortcuts portal. Needs a running GLib loop thread (PyGObject) and lives only
        as long as this process; see docs/not-ported/desktop.md."""
        from .portal import PortalShortcuts
        self._portal = PortalShortcuts(mapping)
        return self._portal.start()

    # ---- keyboard backlight idle timeout
    def idle_supported(self) -> bool:
        return bool(os.environ.get("WAYLAND_DISPLAY")) and idle_helper() is not None

    def idle_watcher(self, on_idle=None, on_resume=None):
        """Object with set_timeout(seconds)/stop(), or None when idle detection is unavailable."""
        return HelperIdleWatcher(on_idle, on_resume) if self.idle_supported() else None

    # ---- window placement
    def placement_supported(self) -> bool:
        return False

    def place_windows(self, topmost: bool = False) -> bool:
        return False

    def unplace_windows(self):
        pass

    # ---- monitors
    def set_output_enabled(self, name: str, on: bool):
        """Turn a monitor (connector name, HDMI-A-1) on or off in the desktop (Eco with a monitor on the dGPU)."""
        raise DisplayError(f"monitors can't be turned off from the app on {self.name}")

    # ---- clamshell
    def clamshell_supported(self) -> bool:
        return False

    def clamshell(self) -> bool:
        return False

    def set_clamshell(self, on: bool):
        raise DisplayError(f"clamshell mode cannot be changed on {self.name}")

    def capabilities(self) -> dict:
        return {"desktop": self.name, "refresh": type(self)._panel_info is not Desktop._panel_info,
                "hdr": self.hdr_supported(), "visual_modes": bool(self.visual_modes()), "icc": self.icc_supported(),
                "shortcuts": self.shortcuts_supported(), "idle": self.idle_supported(),
                "placement": self.placement_supported(), "clamshell": self.clamshell_supported()}
