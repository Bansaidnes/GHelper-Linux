"""ASUS hotkeys (G-Helper app/Input/InputDispatcher.cs, app/Extra.cs SetKeyCombo).

Key sources, all read-only (no device is ever grabbed):
  * the "Asus WMI hotkeys" node (asus-nb-wmi): ROG key on some models, Fn+F4, Fn+F5, Fn+V, Fn+NumpadEnter, M3;
  * the ASUS keyboard's own event node (hid-asus): M4 (KEY_PROG1) and Fn+F4 (KEY_PROG3) arrive here on e.g. the
    GU605. Our udev rule doesn't cover this node, because it carries every keystroke: it is only read where the
    system already lets the user (the input group, or another package's rule);
  * on desktops with global shortcuts (KDE, GNOME) install.sh registers M4 as a normal shortcut (shortcuts.py).
    While a shortcut is set on a key, the keyboard node's press of it is dropped, or one press would run twice.
A udev rule (installed by install.sh) gives the logged-in user read access to the WMI node.

Bindings live in cfg['bindings'][key] as an action id; a missing key means the upstream default for that key.
'custom:<command or key combo>' stores the "Custom" action together with its text, so every consumer that only
looks at the binding value (app.on_hotkey) keeps working."""
from __future__ import annotations

import logging
import os

from PySide6.QtCore import QObject, Signal

from .backend import input as inp

log = logging.getLogger(__name__)

DEVICE = "/dev/input/by-path/platform-asus-nb-wmi-event"      # kept for the udev rule / old callers
_FMT, EV_KEY = inp._FMT, inp.EV_KEY
KEYS = {inp.KEY_PROG3: "m4", inp.KEY_FN_F5: "fn_f5", inp.KEY_PROG4: "fn_f4"}    # old name, WMI subset

EMPTY = "--------------"
# id -> label, the SetKeyCombo list in upstream order (Strings.resx), then the Linux-side extras
ACTIONS = {
    "none": "Do nothing",
    "volume_down": "Volume Down", "volume_up": "Volume Up", "backlight_down": "Backlight Down",
    "backlight_up": "Backlight Up", "mute": "Volume Mute", "screenshot": "PrintScreen", "play": "Play / Pause",
    "aura": "Toggle Aura", "mode": "Mode", "screen_off": "Toggle Screen", "lock": "Lock Screen",
    "miniled": "Toggle Miniled (if supported)", "fnlock": "Toggle Fn-Lock", "brightness_down": "Brightness Down",
    "brightness_up": "Brightness Up", "visual": "Visual Mode", "touchpad": "Toggle Touchpad",
    "touchscreen": "Toggle Touchscreen", "micmute": "Mute Mic", "app": "Open G-Helper window",
    "calculator": "Calculator", "screenpad_down": "Screenpad Brightness Down",
    "screenpad_up": "Screenpad Brightness Up", "custom": "Custom",
    # not upstream: kept from the first Linux version and used by --action / the tray
    "controller": "Controller Mode", "ally_fps": "FPS Limit",
    "screen": "Toggle refresh rate", "gpu": "Toggle Eco / Standard", "camera": "Toggle Camera",
    "matrix_brightness": "AniMe Matrix / Slash brightness",
}
UPSTREAM_ORDER = ["volume_down", "volume_up", "backlight_down", "backlight_up", "mute", "screenshot", "play",
                  "aura", "mode", "screen_off", "lock", "miniled", "fnlock", "brightness_down", "brightness_up",
                  "visual", "touchpad", "touchscreen", "micmute", "app", "custom"]
# upstream's default action per key (the "" entry of the combo); None = the desktop already handles the key
DEFAULTS = {"m1": ("none", "Volume Down"), "m2": ("none", "Volume Up"), "m3": ("none", "Mute Mic"),
            "m4": ("app", "Open G-Helper window"), "m5": ("mode", "Mode"), "fn_f4": ("aura", "Toggle Aura"),
            "fn_f5": ("mode", "Mode"), "fnc": ("fnlock", "Toggle Fn-Lock"), "fnv": ("visual", "Visual Mode"),
            "fne": ("none", "Calculator"), "cc": ("none", EMPTY), "paddle": ("none", EMPTY)}
DEFAULT_BINDINGS = {k: v[0] for k, v in DEFAULTS.items()}
# upstream action ids that differ from ours. Its "screen" (display off) isn't here: "screen" is this app's own id for
# the refresh rate toggle (--action screen, --refresh toggle), and translating it turned the display off instead.
UPSTREAM_IDS = {"ghelper": "app", "performance": "mode"}


def default_action(key: str) -> str:
    return DEFAULTS.get(key, ("none", ""))[0]


def rows(model) -> list[tuple[str, str]]:
    """The visible binding rows [(key, label)] in Extra.Designer order (M1, M2, M3, M5, M4, FN+F4, FN+C, FN+V, FN+NmEnt),
    after the model rules of the Extra constructor."""
    r = {"m1": "M1:", "m2": "M2:", "m3": "M3:", "m5": "M4:", "m4": "M4/ROG:", "fn_f4": "FN+F4:",
         "fnc": "FN+C:", "fnv": "FN+V:", "fne": "FN+NmEnt:"}
    show = {k: True for k in r}
    show["m5"] = False
    if model.is_arcnm:
        r["m3"] = "FN+F6:"
        show.update(m1=False, m2=False, m4=False, fn_f4=False)
    if model.no_m_keys:
        r.update(m1="FN+F2:", m2="FN+F3:", m3="FN+F4:")
        show["m4"] = model.is_m4_button
        show["fn_f4"] = False
    if model.is_vivo_zen_pro:
        show.update(m1=False, m2=False, m3=False, fn_f4=False)
        r["m4"] = "FN+F12:"
    if model.is_proart:
        show["fnc"] = False
        r["fnv"] = "FN+C:"
    if model.media_keys:
        show["fn_f4"] = False
    if not model.is_fn_numpad:
        show["fne"] = False
    if model.is_no_fnv:
        show["fnv"] = False
    if model.is_ally:
        show.update(m1=False, m2=False, fnc=False, fnv=False)
        r.update(m3="Cmd Center:", m4="ROG:", fn_f4="Back Paddles:")
    if model.is_strix:
        r["m4"] = "M5/ROG:"
        show["m5"] = True
    order = ["m1", "m2", "m3", "m5", "m4", "fn_f4", "fnc", "fnv", "fne"]
    return [(k, r[k]) for k in order if show[k]]


def storage_key(key: str, model) -> str:
    """Ally rows use their own config keys (cc, paddle)."""
    if model.is_ally:
        return {"m3": "cc", "fn_f4": "paddle"}.get(key, key)
    return key


def combo_actions(key: str, model) -> list[tuple[str, str]]:
    """SetKeyCombo's list for one key: [(id, label)], first entry '' = the default action."""
    skey = storage_key(key, model)
    acts = {i: ACTIONS[i] for i in UPSTREAM_ORDER}
    if model.is_ally:
        acts.update(controller=ACTIONS["controller"], ally_fps=ACTIONS["ally_fps"])
    if model.is_duo:
        acts.update(screenpad_down=ACTIONS["screenpad_down"], screenpad_up=ACTIONS["screenpad_up"])
    if model.is_slash or model.is_anime_matrix:
        acts["matrix_brightness"] = ACTIONS["matrix_brightness"]
    acts["camera"] = ACTIONS["camera"]
    default_label = DEFAULTS.get(skey, ("none", EMPTY))[1]
    drop = {"m1": ("volume_down", "volume_up"), "m2": ("volume_down", "volume_up"), "m3": ("micmute",),
            "m4": ("app",), "m5": ("mode",), "fn_f4": ("aura",), "fnc": ("fnlock",), "fnv": ("visual",)}.get(skey, ())
    for d in drop:
        acts.pop(d, None)
    return [("", default_label)] + list(acts.items())


def effective(cfg: dict, key: str) -> str:
    return cfg.get("bindings", {}).get(key) or default_action(key)


def normalize(action: str) -> str:
    base, sep, rest = action.partition(":")
    return UPSTREAM_IDS.get(base, base) + sep + rest


def set_binding(cfg: dict, key: str, action: str, custom: str = ""):
    b = cfg.setdefault("bindings", {})
    if not action:
        b.pop(key, None)
    elif action == "custom":
        b[key] = "custom:" + custom
    else:
        b[key] = action


def reset(cfg: dict):
    cfg.pop("bindings", None)


# ---------------------------------------------------------------- sources
def sources() -> list[tuple[inp.InputDevice, dict[int, str]]]:
    """[(device, {key code: binding key})] for the readable hotkey nodes."""
    out = []
    for d in inp.hotkey_devices():
        if not d.readable():
            continue
        if d.kind == "wmi":
            out.append((d, dict(inp.WMI_KEYS)))
        else:
            # Also on KDE/GNOME: the desktop shortcut is only registered by install.sh, so on a package install
            # nothing else would ever see the key. HotkeyReader drops a press that a shortcut handles.
            out.append((d, dict(inp.KBD_KEYS)))
    return out


def desktop_handles(code: int) -> bool:
    """Is a desktop shortcut set on this key of the keyboard node? Asked at every press, since the shortcut can be
    added or removed while the app runs. (on_hotkey's debounce can't replace this: when opening the window takes
    longer than the debounce, the shortcut's press counts as a second one and closes the window again.)"""
    try:
        from . import desktop
        return desktop.get().shortcut_on(inp.KBD_SHORTCUTS[code])
    except Exception as e:                               # noqa: BLE001 - can't tell: leave the key to the desktop
        log.info("desktop shortcut lookup: %s", e)
        return _desktop_owns_m4()


def _desktop_owns_m4() -> bool:
    try:
        from . import desktop
        return desktop.get().name in ("kde", "gnome") and desktop.get().shortcuts_supported()
    except Exception:                                    # noqa: BLE001
        return False


def available() -> tuple[bool, str]:
    if sources():
        return True, ""
    if _desktop_owns_m4():
        return True, ""                                  # M4 comes through the desktop's global shortcut
    devs = inp.hotkey_devices()
    if devs:
        return False, "No read access to the ASUS hotkey devices (run install.sh for the udev rule, then log out and in)"
    if os.path.exists(DEVICE):
        return False, "No read access to the ASUS hotkey device (run install.sh for the udev rule, then log out and in)"
    return False, "no ASUS hotkey device found"


class HotkeyReader(QObject):
    pressed = Signal(str)
    _keyboard = Signal(int)            # a key of the keyboard node, from its reader thread to this object's thread

    def __init__(self):
        super().__init__()
        self.readers: list[inp.EventReader] = []
        self._keyboard.connect(self._on_keyboard)

    def _on_keyboard(self, code: int):
        if not desktop_handles(code):
            self.pressed.emit(inp.KBD_KEYS[code])

    def start(self):
        srcs = sources()
        for dev, table in srcs:
            def on_event(typ, code, value, table=table, kbd=dev.kind == "kbd"):
                if typ == inp.EV_KEY and value == 1 and code in table:
                    if kbd:
                        self._keyboard.emit(code)
                    else:
                        self.pressed.emit(table[code])
            r = inp.EventReader(dev.path, on_event)
            r.start()
            self.readers.append(r)
        return bool(srcs)

    def stop(self):
        for r in self.readers:
            r.stop()
        self.readers.clear()
