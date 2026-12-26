"""Input plumbing for the ASUS hotkeys (G-Helper app/Input/InputDispatcher.cs, KeyboardHook.cs):

* device discovery from /proc/bus/input/devices (readable nodes only; we never grab a device),
* a raw `struct input_event` reader (python-evdev is not needed; it would read the same nodes),
* the Linux key code -> G-Helper binding tables,
* KeySender: the "Custom keys" action. Upstream sends Windows virtual-key codes given as hex ("11 10 41");
  here the same hex VK codes work, and so do names ("ctrl+alt+t"). Keys go out through /dev/uinput,
  or ydotool / wtype / xdotool when /dev/uinput is not writable.
"""
from __future__ import annotations

import os
import re
import shutil
import struct
import subprocess
import threading
import time

from .. import sysfs

EV_KEY, EV_SW = 1, 5
SW_TABLET_MODE = 1
_FMT = "llHHi"
_SIZE = struct.calcsize(_FMT)

# Linux key codes (linux/input-event-codes.h)
KEY_PROG1, KEY_PROG2, KEY_PROG3, KEY_PROG4 = 148, 149, 202, 203
KEY_CALC, KEY_MICMUTE, KEY_FN_F5 = 140, 248, 470

# Per source: asus-nb-wmi sparse keymap events (upstream WMI EventID in comments) ...
WMI_KEYS = {KEY_PROG3: "m4",        # 0x38 / 56  ROG key
            KEY_PROG4: "fn_f4",     # 0xB3 / 179 Fn+F4
            KEY_FN_F5: "fn_f5",     # 0xAE / 174 Fn+F5
            KEY_PROG1: "fnv",       # 0x8A / 138 Fn+V
            KEY_CALC: "fne",        # 0xB5 / 181 Fn+NumpadEnter
            KEY_MICMUTE: "m3"}      # 0x7C / 124 M3 (mic mute)
# ... and the hid-asus keyboard (vendor 0b05): the ROG key arrives as KEY_PROG1 (see shortcuts.py).
# On the GU605CX all three keys arrive here (not on the WMI node): M4 = KEY_PROG1, Fn+F4 (AUR) = KEY_PROG3,
# Fn+F5 = KEY_PROG4. Fn+F5 is left to asusd (the app notices the mode change), so only M4 and Fn+F4 are read.
KBD_KEYS = {KEY_PROG1: "m4", KEY_PROG3: "fn_f4"}
# the same keys as the desktop's shortcut settings name them (Qt portable text)
KBD_SHORTCUTS = {KEY_PROG1: "Launch (1)", KEY_PROG3: "Launch (3)"}
# keys the desktop already acts on by itself: only forwarded when the user rebinds them
DESKTOP_HANDLED = {"m3", "fne"}


class InputDevice:
    def __init__(self, name: str, phys: str, vendor: int, product: int, handlers: list[str], sw: bool = False):
        self.name, self.phys, self.vendor, self.product = name, phys, vendor, product
        self.event = next((h for h in handlers if h.startswith("event")), None)
        self.sw = sw

    @property
    def path(self) -> str:
        return f"/dev/input/{self.event}"

    @property
    def kind(self) -> str | None:
        if "asus wmi hotkeys" in self.name.lower():
            return "wmi"
        if self.vendor == 0x0B05 and self.event:
            return "kbd"
        return None

    def readable(self) -> bool:
        return bool(self.event) and (bool(sysfs.ROOT) or os.access(self.path, os.R_OK))   # fixtures: pretend


def devices(text: str | None = None) -> list[InputDevice]:
    """Parse /proc/bus/input/devices (or `text`, for tests)."""
    if text is None:
        text = sysfs.read("/proc/bus/input/devices", "") or ""
    out = []
    for block in text.strip().split("\n\n"):
        name = phys = ""
        vendor = product = 0
        handlers: list[str] = []
        sw = False
        for line in block.splitlines():
            if line.startswith("I:"):
                m = re.search(r"Vendor=([0-9a-f]+) Product=([0-9a-f]+)", line)
                if m:
                    vendor, product = int(m.group(1), 16), int(m.group(2), 16)
            elif line.startswith("N:"):
                name = line.split("Name=", 1)[-1].strip().strip('"')
            elif line.startswith("P:"):
                phys = line.split("Phys=", 1)[-1].strip()
            elif line.startswith("H:"):
                handlers = line.split("Handlers=", 1)[-1].split()
            elif line.startswith("B: SW="):
                sw = bool(int(line.split("=", 1)[1].split()[0] or 0, 16) & (1 << SW_TABLET_MODE))
        if name:
            out.append(InputDevice(name, phys, vendor, product, handlers, sw))
    return out


def hotkey_devices(text: str | None = None) -> list[InputDevice]:
    return [d for d in devices(text) if d.kind and d.event]


def tablet_switch_devices(text: str | None = None) -> list[InputDevice]:
    return [d for d in devices(text) if d.sw and d.event and ("asus" in d.name.lower() or d.vendor == 0x0B05)]


def decode(data: bytes) -> tuple[int, int, int]:
    """(type, code, value) of one 64-bit struct input_event."""
    _s, _us, typ, code, value = struct.unpack(_FMT, data)
    return typ, code, value


class EventReader(threading.Thread):
    """Reads one event node (read-only, never EVIOCGRAB) and calls on_event(type, code, value)."""

    def __init__(self, path: str, on_event):
        super().__init__(daemon=True)
        self.path, self.on_event = path, on_event
        self._halt = threading.Event()
        self._fd = -1

    def run(self):
        try:
            self._fd = os.open(self.path, os.O_RDONLY | os.O_NONBLOCK)
        except OSError:
            return
        import select
        try:
            while not self._halt.is_set():
                r, _, _ = select.select([self._fd], [], [], 0.5)
                if not r:
                    continue
                try:
                    data = os.read(self._fd, _SIZE * 16)
                except BlockingIOError:
                    continue
                except OSError:
                    return                      # device removed
                for i in range(0, len(data) - _SIZE + 1, _SIZE):
                    try:
                        self.on_event(*decode(data[i:i + _SIZE]))
                    except Exception:           # noqa: BLE001
                        pass
        finally:
            os.close(self._fd)

    def stop(self):
        self._halt.set()


# ---------------------------------------------------------------- key combos (Custom keys action)
# Windows virtual-key code -> Linux key name (the subset G-Helper users bind)
VK = {0x08: "backspace", 0x09: "tab", 0x0D: "enter", 0x10: "shift", 0x11: "ctrl", 0x12: "alt", 0x1B: "esc",
      0x20: "space", 0x21: "pageup", 0x22: "pagedown", 0x23: "end", 0x24: "home", 0x25: "left", 0x26: "up",
      0x27: "right", 0x28: "down", 0x2C: "sysrq", 0x2D: "insert", 0x2E: "delete", 0x5B: "meta", 0x5C: "meta",
      0xA0: "shift", 0xA1: "shift", 0xA2: "ctrl", 0xA3: "ctrl", 0xA4: "alt", 0xA5: "alt",
      0xAD: "mute", 0xAE: "volumedown", 0xAF: "volumeup", 0xB0: "nextsong", 0xB1: "previoussong",
      0xB3: "playpause", 0xBA: "semicolon", 0xBB: "equal", 0xBC: "comma", 0xBD: "minus", 0xBE: "dot",
      0xBF: "slash", 0xC0: "grave", 0xDB: "leftbrace", 0xDC: "backslash", 0xDD: "rightbrace", 0xDE: "apostrophe"}
VK.update({0x30 + i: str(i) for i in range(10)})
VK.update({0x41 + i: chr(97 + i) for i in range(26)})
VK.update({0x70 + i: f"f{i + 1}" for i in range(24)})
ALIASES = {"control": "ctrl", "win": "meta", "super": "meta", "windows": "meta", "return": "enter",
           "escape": "esc", "del": "delete", "ins": "insert", "pgup": "pageup", "pgdn": "pagedown",
           "printscreen": "sysrq", "print": "sysrq", "prtsc": "sysrq", "vol+": "volumeup", "vol-": "volumedown"}
_HEX = r"(?:0x[0-9A-Fa-f]{1,2}|[0-9A-Fa-f]{1,2})"


def parse_hex_keys(text: str) -> list[int]:
    """InputDispatcher.ParseHexValues: '11 10 41' or '0x11 0x10 0x41' -> [0x11, 0x10, 0x41]; [] if not hex."""
    text = text.strip()
    if not re.fullmatch(rf"{_HEX}(?:\s+{_HEX})*", text):
        return []
    return [int(t, 16) for t in text.split()]


def parse_combo(text: str) -> list[str]:
    """Key names from 'ctrl+alt+t' or from upstream hex VK codes ('11 12 54'). [] when it isn't a key combo."""
    vks = [] if re.fullmatch(r"\s*[A-Fa-f]\s*", text) else parse_hex_keys(text)     # a lone "d" is the D key
    if vks and len(vks) <= 4:
        names = [VK.get(v) for v in vks]
        if all(names):
            return names                # else maybe a key name that looks like hex: "f5"
    if not re.fullmatch(r"[A-Za-z0-9_+\- ]+", text.strip() or "?") or " " in text.strip() and "+" not in text:
        return []
    names = [ALIASES.get(t.strip().lower(), t.strip().lower()) for t in text.split("+") if t.strip()]
    return names if 1 <= len(names) <= 4 and all(n in VK.values() or n in _ECODE_EXTRA for n in names) else []


_ECODE_EXTRA = {"mute", "volumedown", "volumeup", "nextsong", "previoussong", "playpause", "stopcd", "calc"}


def key_codes(names: list[str]) -> list[int]:
    """Linux key codes for key names, via python-evdev's table (KEY_<NAME>)."""
    from evdev import ecodes
    codes = []
    for n in names:
        key = {"meta": "LEFTMETA", "ctrl": "LEFTCTRL", "shift": "LEFTSHIFT", "alt": "LEFTALT", "left": "LEFT",
               "leftbrace": "LEFTBRACE", "rightbrace": "RIGHTBRACE"}.get(n, n.upper())
        code = getattr(ecodes, "KEY_" + key, None)
        if code is None:
            raise ValueError(f"unknown key {n!r}")
        codes.append(code)
    return codes


def send_keys(names: list[str]):
    """Press the keys together, then release them in reverse order (KeyboardHook.KeyKeyPress)."""
    try:
        codes = key_codes(names)
    except ImportError:
        codes = []
    if codes and os.access("/dev/uinput", os.W_OK):
        from evdev import UInput, ecodes
        with UInput({ecodes.EV_KEY: codes}, name="ghelper-linux virtual keyboard") as ui:
            time.sleep(0.15)
            for c in codes:
                ui.write(ecodes.EV_KEY, c, 1)
                ui.syn()
            time.sleep(0.03)
            for c in reversed(codes):
                ui.write(ecodes.EV_KEY, c, 0)
                ui.syn()
            time.sleep(0.05)
        return
    if codes and shutil.which("ydotool"):
        seq = [f"{c}:1" for c in codes] + [f"{c}:0" for c in reversed(codes)]
        subprocess.run(["ydotool", "key", *seq], check=True, timeout=5)
        return
    if shutil.which("wtype"):
        mods = {"ctrl": "ctrl", "shift": "shift", "alt": "alt", "meta": "logo"}
        argv = ["wtype"]
        for n in names[:-1]:
            argv += ["-M", mods.get(n, n)]
        argv += ["-k", names[-1]] if len(names[-1]) > 1 else [names[-1]]
        for n in reversed(names[:-1]):
            argv += ["-m", mods.get(n, n)]
        subprocess.run(argv, check=True, timeout=5)
        return
    if shutil.which("xdotool"):
        subprocess.run(["xdotool", "key", "+".join({"meta": "super"}.get(n, n) for n in names)], check=True, timeout=5)
        return
    raise RuntimeError("cannot send keys: /dev/uinput is not writable and neither ydotool, wtype nor xdotool is installed")
