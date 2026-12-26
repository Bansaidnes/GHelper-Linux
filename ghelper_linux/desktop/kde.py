"""KDE Plasma (Wayland or X11): kscreen-doctor, kreadconfig6/kwriteconfig6, qdbus6, KWin scripting, kglobalaccel."""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from ..backend.display import DisplayError
from .base import Desktop, dbus_call, pick_panel, qt_env, run, session_bus

KDE_TIMEOUT_S = 5                   # a hung KWin/PowerDevil must not freeze the caller (often the GUI thread)

log = logging.getLogger("ghelper")

COMPONENT, FRIENDLY = "ghelper-linux.desktop", "G-Helper Linux"
SCRIPT = Path(__file__).resolve().parent.parent / "kwin" / "place.js"
SCRIPT_NAME = "ghelper-linux-placement"
# KWin keeps "keep above" windows below an active fullscreen window, so the overlay vanished under fullscreen games.
# This window rule puts the overlay window (matched by its title) in the layer just above fullscreen windows.
OVERLAY_RULE_ID = "ghelper-linux-overlay"
OVERLAY_RULE = {"Description": "G-Helper Linux: hardware overlay above fullscreen games",
                "title": "^G-Helper Overlay @", "titlematch": "3",              # 3 = regular expression
                "wmclass": "^(ghelper-linux|python3)$", "wmclassmatch": "3",
                "layer": "popup", "layerrule": "2"}                             # 2 = force


def qdbus() -> str:
    """Qt's D-Bus tool: Fedora calls it qdbus-qt6."""
    return next((t for t in ("qdbus6", "qdbus-qt6") if shutil.which(t)), "qdbus6")


def strip_ansi(s: str) -> str:
    return re.sub(r"\x1b\[[0-9;]*m", "", s)


class KDE(Desktop):
    name = "kde"

    # ---- kscreen-doctor
    OUTPUTS_TTL_S = 0.5             # one refresh of the main window asks five times, at ~27 ms a run
    _outs: tuple[float, list[dict]] | None = None
    _writes = 0

    def _doctor(self, *args) -> str:
        """Any call but a plain listing changes the screens, so what was read before it no longer counts."""
        try:
            return strip_ansi(run(["kscreen-doctor", *args]))
        finally:
            if args != ("-o",):
                self._writes += 1
                self._outs = None

    def _outputs(self) -> list[dict]:
        cached = self._outs
        if cached and time.monotonic() - cached[0] < self.OUTPUTS_TTL_S:
            return cached[1]
        writes = self._writes
        try:
            data = json.loads(run(["kscreen-doctor", "-j"]))
        except ValueError as e:
            raise DisplayError(f"kscreen-doctor -j: bad JSON: {e}") from e
        outs = [o for o in data.get("outputs", []) if isinstance(o, dict)]
        if writes == self._writes:                  # not changed (from another thread) while this was being read
            self._outs = (time.monotonic(), outs)
        return outs

    def prefetch(self):
        self._outs = None
        self._outputs()

    def set_output_enabled(self, name: str, on: bool):
        outs = self._outputs()
        if not any(o.get("name") == name for o in outs):
            raise DisplayError(f"KDE doesn't list a monitor called {name}")
        if not on and not any(o.get("enabled") and o.get("name") != name for o in outs):
            raise DisplayError("it's the only screen in use")
        self._doctor(f"output.{name}.{'enable' if on else 'disable'}")

    def _panel_output(self) -> dict | None:
        outs = self._outputs()
        name = pick_panel([o.get("name", "") for o in outs], self.panel())
        return next((o for o in outs if o.get("name") == name), None)

    def _panel_info(self) -> dict | None:
        o = self._panel_output()
        if not o:
            return None
        modes = o.get("modes", [])
        cur = next((m for m in modes if str(m.get("id")) == str(o.get("currentModeId"))), None)
        if not cur:
            return None
        w, h = cur["size"]["width"], cur["size"]["height"]
        rates = sorted({round(float(m["refreshRate"])) for m in modes
                        if m["size"]["width"] == w and m["size"]["height"] == h})
        return {"name": o["name"], "width": int(w), "height": int(h),
                "current": round(float(cur["refreshRate"])), "rates": rates}

    def _apply_rate(self, info: dict, hz: int):
        self._doctor(f"output.{info['name']}.mode.{info['width']}x{info['height']}@{hz}")

    # ---- HDR
    def _hdr_state(self) -> tuple[bool, bool]:
        """(supported, enabled): the JSON 'hdr' flag when kscreen-doctor reports it, else the -o text."""
        o = self._panel_output()
        if o is None:
            return False, False
        if isinstance(o.get("hdr"), bool):
            return True, o["hdr"]
        try:
            text = self._doctor("-o")
        except DisplayError:
            return False, False
        for block in text.split("Output:")[1:]:
            if block.split()[1:2] == [o["name"]]:
                m = re.search(r"^\s*HDR:\s*(\w+)", block, re.M)
                if m:
                    state = m.group(1).lower()
                    return state != "incapable", state == "enabled"
        return False, False

    def hdr_supported(self) -> bool:
        try:
            return self._hdr_state()[0]
        except DisplayError:
            return False

    def hdr(self) -> bool:
        return self._hdr_state()[1]

    def set_hdr(self, on: bool):
        o = self._panel_output()
        if not o:
            raise DisplayError("No built-in display found")
        if not self._hdr_state()[0]:
            raise DisplayError("This display does not support HDR")
        self._doctor(f"output.{o['name']}.hdr.{'enable' if on else 'disable'}")

    # ---- colour: ICC profile (Plasma 6.4+: kscreen-doctor output.X.iccprofile) and Night Light
    def icc_supported(self) -> bool:
        if not hasattr(self, "_icc_ok"):
            try:
                self._icc_ok = "iccprofile" in run(["kscreen-doctor", "--help"], check=False)
            except DisplayError:
                self._icc_ok = False
        return self._icc_ok

    def _output_block(self) -> str:
        o = self._panel_output()
        if not o:
            raise DisplayError("No built-in display found")
        for block in self._doctor("-o").split("Output:")[1:]:
            if block.split()[1:2] == [o["name"]]:
                return block
        raise DisplayError("No built-in display found")

    def icc_get(self) -> dict:
        try:
            block = self._output_block()
        except DisplayError:
            return {}
        src = re.search(r"Color profile source:\s*(\w+)", block)
        path = re.search(r"^\s*ICC profile:\s*(.+?)\s*$", block, re.M)
        p = path.group(1) if path else ""
        out = {"source": src.group(1) if src else "sRGB", "path": "" if p.lower() == "none" else p}
        try:
            out["wcg"] = bool((self._panel_output() or {}).get("wcg", False))
        except DisplayError:
            pass
        return out

    def icc_set(self, path: str | None, restore: dict | None = None):
        """One kscreen-doctor call sets path and source together. File names carry the parameters, so a
        changed profile always has a new path (KWin does not necessarily re-read a rewritten file).
        KWin ignores the ICC profile while Wide Color Gamut is on (it uses the EDID colours instead), so setting a
        profile turns WCG off; restoring turns it back on when it was on before (`restore['wcg']`)."""
        n = self._need()["name"]
        wcg = bool((self._panel_output() or {}).get("wcg", False))
        if path:
            args = [f"output.{n}.iccprofile.{path}", f"output.{n}.colorProfileSource.ICC"]
            if wcg:
                args.append(f"output.{n}.wcg.disable")
        else:
            r = restore or {}
            src = r.get("source") if r.get("source") in ("sRGB", "EDID", "ICC") else "sRGB"
            if src == "ICC" and not r.get("path"):
                src = "sRGB"
            args = ([f"output.{n}.iccprofile.{r['path']}"] if src == "ICC" else []) + \
                   [f"output.{n}.colorProfileSource.{src}"]
            if r.get("wcg") and not wcg:
                args.append(f"output.{n}.wcg.enable")
        self._doctor(*args)

    def vivid_supported(self) -> bool:
        return self.icc_supported()

    def set_vivid(self):
        """KWin colour-manages the panel when Wide Color Gamut is on or the profile source is EDID/ICC. Turning
        both off sends sRGB colours to the panel as they are, so a wide-gamut panel shows them more saturated."""
        n = self._need()["name"]
        args = [f"output.{n}.colorProfileSource.sRGB"]
        if (self._panel_output() or {}).get("wcg", False):
            args.append(f"output.{n}.wcg.disable")
        self._doctor(*args)

    def _kwin(self, group: str, key: str, value: str | None = None, delete: bool = False) -> str:
        try:
            if value is None and not delete:
                r = subprocess.run(["kreadconfig6", "--file", "kwinrc", "--group", group, "--key", key],
                                   capture_output=True, text=True, env=qt_env(), timeout=KDE_TIMEOUT_S)
                return r.stdout.strip()
            # --notify: KWin 6.8 watches kwinrc for change notifications (Night Light ignores a plain reconfigure)
            subprocess.run(["kwriteconfig6", "--notify", "--file", "kwinrc", "--group", group, "--key", key,
                            "--delete" if delete else value], check=True, env=qt_env(), timeout=KDE_TIMEOUT_S)
        except (OSError, subprocess.SubprocessError) as e:
            raise DisplayError(f"kwinrc {group}/{key}: {e}") from e
        return value or ""

    def _rules(self, group: str, key: str, value: str | None = None, delete: bool = False) -> str:
        """kwinrulesrc: KWin's window rules."""
        base = ["--file", "kwinrulesrc", "--group", group, "--key", key]
        try:
            if value is None and not delete:
                return subprocess.run(["kreadconfig6", *base], capture_output=True, text=True, env=qt_env(),
                                      timeout=KDE_TIMEOUT_S).stdout.strip()
            subprocess.run(["kwriteconfig6", *base, *(["--delete"] if delete else [value])], check=True,
                           env=qt_env(), timeout=KDE_TIMEOUT_S)
        except (OSError, subprocess.SubprocessError) as e:
            raise DisplayError(f"kwinrulesrc {group}/{key}: {e}") from e
        return value or ""

    def _kwin_reads_order(self) -> bool:
        """KWin 6.8 and newer (assumed when the version can't be read)."""
        try:
            m = re.search(r"(\d+)\.(\d+)", run(["kwin_wayland", "--version"], timeout=KDE_TIMEOUT_S, check=False))
        except DisplayError:
            m = None
        return m is None or (int(m[1]), int(m[2])) >= (6, 8)

    def _rule_lists(self) -> tuple[list[str], list[str]]:
        """(Order, rules). KWin 6.8 keeps the rule order in General/Order and picks up any rule group missing from it
        by itself; there, never write the older "rules" list unless it is already set: KWin then deletes every rule
        group it doesn't name. KWin up to 6.7 knows only "rules" and "count"."""
        def split(key):
            return [r for r in self._rules("General", key).split(",") if r]
        return split("Order"), split("rules")

    def ensure_overlay_rule(self) -> bool:
        """Add (or repair) the overlay's window rule; True when kwinrulesrc changed. Other rules stay as they are."""
        order, legacy = self._rule_lists()
        by_order = not legacy and self._kwin_reads_order()
        listed = OVERLAY_RULE_ID in (order if by_order else legacy)
        if listed and all(self._rules(OVERLAY_RULE_ID, k) == v for k, v in OVERLAY_RULE.items()):
            return False
        for k, v in OVERLAY_RULE.items():
            self._rules(OVERLAY_RULE_ID, k, v)
        if not listed:
            if by_order:
                self._rules("General", "Order", ",".join([*order, OVERLAY_RULE_ID]))
            else:                                       # an older KWin's list: keep it complete
                self._rules("General", "rules", ",".join([*legacy, OVERLAY_RULE_ID]))
                self._rules("General", "count", str(len(legacy) + 1))
        self._reconfigure()
        return True

    def remove_overlay_rule(self) -> bool:
        """Uninstall: drop the rule and its entry in the rule list."""
        order, legacy = self._rule_lists()
        present = bool(self._rules(OVERLAY_RULE_ID, "title"))
        if not present and OVERLAY_RULE_ID not in order + legacy:
            return False
        for k in OVERLAY_RULE:
            self._rules(OVERLAY_RULE_ID, k, delete=True)
        if OVERLAY_RULE_ID in order:
            self._rules("General", "Order", ",".join(r for r in order if r != OVERLAY_RULE_ID))
        if OVERLAY_RULE_ID in legacy:
            rest = [r for r in legacy if r != OVERLAY_RULE_ID]
            self._rules("General", "rules", ",".join(rest))
            self._rules("General", "count", str(len(rest)))
        self._reconfigure()
        return True

    def _reconfigure(self):
        try:
            subprocess.run([qdbus(), "org.kde.KWin", "/KWin", "reconfigure"], capture_output=True, env=qt_env(),
                           timeout=KDE_TIMEOUT_S)
        except (OSError, subprocess.SubprocessError):
            pass

    def night_light_supported(self) -> bool:
        from .base import which
        return which("kreadconfig6") and which("kwriteconfig6")

    def set_night_light(self, kelvin: int | None, restore: dict | None = None) -> dict | None:
        """Plasma Night Light in constant mode at `kelvin`; returns what was there before (None = not set: Plasma's
        default, e.g. following day and night). Passing None puts `restore` back (or just switches it off if it is
        still our constant setting)."""
        if kelvin:
            prev = {k: self._kwin("NightColor", k) or None for k in ("Active", "Mode", "NightTemperature")}
            self._kwin("NightColor", "Mode", "Constant")
            self._kwin("NightColor", "NightTemperature", str(int(kelvin)))
            self._kwin("NightColor", "Active", "true")
            self._reconfigure()
            return prev
        if restore:
            for k, v in restore.items():
                self._kwin("NightColor", k, None if v is None else str(v), delete=v is None)
        else:
            self._kwin("NightColor", "Active", "false")
        self._reconfigure()
        return None

    # ---- OSD
    def osd(self, text: str, icon_name: str | None = None):
        try:
            subprocess.Popen([qdbus(), "org.kde.plasmashell", "/org/kde/osdService", "org.kde.osdService.showText",
                              icon_name or "speedometer", text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=qt_env())
        except OSError:
            super().osd(text, icon_name)

    # ---- global shortcuts (kglobalaccel; the .desktop file's actions run the command)
    def shortcuts_supported(self) -> bool:
        return True

    @staticmethod
    def qt_key(key: str) -> int:
        from PySide6.QtGui import QKeySequence
        ks = QKeySequence(key, QKeySequence.SequenceFormat.PortableText)
        if ks.isEmpty():
            raise DisplayError(f"bad key {key!r}")
        return ks[0].toCombined()

    def register_shortcuts(self, mapping: dict) -> bool:
        try:
            import dbus
            ka = dbus.Interface(session_bus().get_object("org.kde.kglobalaccel", "/kglobalaccel"),
                                "org.kde.KGlobalAccel")
            for action, (desc, key, _argv) in mapping.items():
                aid = dbus.Array([COMPONENT, action, FRIENDLY, desc], signature="s")
                ka.doRegister(aid)
                ka.setShortcut(aid, dbus.Array([self.qt_key(key)], signature="i"), dbus.UInt32(4))  # 4 = NoAutoloading
            return True
        except Exception as e:  # kglobalaccel not running
            log.info("kglobalaccel registration failed: %s", e)
            return False

    def shortcut_on(self, key: str) -> bool:
        owner = dbus_call(session_bus(), "org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel", "action",
                          self.qt_key(key), signature="i", timeout=1)      # [component, action, ...] or []
        return bool(owner)

    # ---- window placement (KWin script)
    def placement_supported(self) -> bool:
        return True

    @staticmethod
    def _script(topmost: bool) -> Path:
        """place.js with the 'Keep app window always on top' flag filled in."""
        out = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "ghelper-linux-place.js"
        out.write_text(f"const TOPMOST = {'true' if topmost else 'false'};\n" + SCRIPT.read_text())
        return out

    def place_windows(self, topmost: bool = False) -> bool:
        try:
            self.ensure_overlay_rule()
        except DisplayError as e:
            log.info("overlay window rule not written: %s", e)
        try:
            import dbus
            bus = dbus.SessionBus()
            sc = dbus.Interface(bus.get_object("org.kde.KWin", "/Scripting"), "org.kde.kwin.Scripting")
            if sc.isScriptLoaded(SCRIPT_NAME):
                sc.unloadScript(SCRIPT_NAME)
            sid = int(sc.get_dbus_method("loadScript", "org.kde.kwin.Scripting")(
                str(self._script(topmost)), SCRIPT_NAME, signature="ss"))
            if sid < 0:
                return False
            for path in (f"/Scripting/Script{sid}", f"/{sid}"):
                try:
                    dbus.Interface(bus.get_object("org.kde.KWin", path), "org.kde.kwin.Script").run()
                    return True
                except dbus.DBusException:
                    continue
            sc.start()
            return True
        except Exception as e:  # KWin not reachable
            log.info("window placement script not loaded: %s", e)
            return False

    def unplace_windows(self):
        try:
            import dbus
            sc = dbus.Interface(dbus.SessionBus().get_object("org.kde.KWin", "/Scripting"), "org.kde.kwin.Scripting")
            sc.unloadScript(SCRIPT_NAME)
        except Exception:
            pass

    # ---- clamshell (Power Management)
    def clamshell_supported(self) -> bool:
        from .base import which
        return which("kreadconfig6") and which("kwriteconfig6")

    def clamshell(self) -> bool:
        """Lid close does nothing while an external monitor is connected (KDE Power Management)."""
        try:
            r = subprocess.run(["kreadconfig6", "--file", "powerdevilrc", "--group", "AC", "--group",
                                "SuspendAndShutdown", "--key", "InhibitLidActionWhenExternalMonitorPresent",
                                "--default", "true"], capture_output=True, text=True, env=qt_env(),
                               timeout=KDE_TIMEOUT_S)
        except (OSError, subprocess.SubprocessError) as e:
            raise DisplayError(f"kreadconfig6: {e}") from e
        return r.stdout.strip() != "false"

    def set_clamshell(self, on: bool):
        try:
            for prof in ("AC", "Battery", "LowBattery"):
                subprocess.run(["kwriteconfig6", "--file", "powerdevilrc", "--group", prof, "--group",
                                "SuspendAndShutdown", "--key", "InhibitLidActionWhenExternalMonitorPresent",
                                "true" if on else "false"], check=True, env=qt_env(),
                               timeout=KDE_TIMEOUT_S)
            subprocess.run([qdbus(), "org.kde.Solid.PowerManagement", "/org/kde/Solid/PowerManagement",
                            "org.kde.Solid.PowerManagement.reparseConfiguration"], capture_output=True, env=qt_env(),
                           timeout=KDE_TIMEOUT_S)
        except (OSError, subprocess.SubprocessError) as e:
            raise DisplayError(f"clamshell: {e}") from e


