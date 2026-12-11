"""ROG Ally / Xbox Ally controller over HID (report 0x5A, command 0xD1), the Linux counterpart of
G-Helper's app/Ally/AllyControl.cs (seerge/g-helper, GPL-3.0) plus the FPS limit and Auto TDP helpers.

Every packet builder here is pure (bytes in, bytes out) and mirrors the upstream byte layout; `Ally` sends
them through ghelper_linux.hid. Settings live in a plain dict with upstream's AppConfig keys (controller_mode,
bind_a, bind2_a, turbo_a, ls_min, ls_max, ..., vibra, vibra_enhanced, controller_disabled).

On handhelds running HHD (Handheld Daemon) or InputPlumber the controller belongs to that daemon: `deferred()`
says so and nothing is written.
"""
from __future__ import annotations

import logging
import os
import shutil
from enum import IntEnum

from .. import hid, sysfs

log = logging.getLogger("ghelper")

INPUT_ID = 0x5A
AURA_ID = 0x5D
# AsusHid.ALL_PIDS (MAIN_AURA_PIDS + REAR_LIGHT_PIDS): upstream writes to every device exposing feature report 0x5A.
ALL_PIDS = [0x1A30, 0x1854, 0x1869, 0x1866, 0x19B6, 0x1822, 0x1837, 0x184A, 0x183D, 0x8502, 0x1807, 0x17E0,
            0x1ABE, 0x1B4C, 0x1B6E, 0x1B2C, 0x8854, 0x1CE7, 0x1CE6, 0x1BF2, 0x1BF3, 0x1CD7, 0x1CD8, 0x4B42, 0x18C6]
ALLY_PIDS = [0x1ABE, 0x1B4C]                  # ROG Ally / Ally X
XBOX_ALLY_PIDS = [0x1B6E, 0x1B2C]             # present in upstream's list; Xbox Ally models are told apart by DMI (RC73)


class ControllerMode(IntEnum):
    SKIP = -1
    AUTO = 0
    GAMEPAD = 1
    WASD = 2
    MOUSE = 3


MODE_TEXT = {ControllerMode.AUTO: "Auto", ControllerMode.GAMEPAD: "Gamepad", ControllerMode.MOUSE: "Mouse",
             ControllerMode.SKIP: "Skip", ControllerMode.WASD: "WASD"}


class Zone(IntEnum):
    DPAD_UP_DOWN = 1
    DPAD_LEFT_RIGHT = 2
    STICK_CLICK = 3
    BUMPER = 4
    AB = 5
    XY = 6
    VIEW_MENU = 7
    M1M2 = 8
    TRIGGER = 9


BIND_A = '01-01'
BIND_B = '01-02'
BIND_X = '01-03'
BIND_Y = '01-04'
BIND_LB = '01-05'
BIND_RB = '01-06'
BIND_LS = '01-07'
BIND_RS = '01-08'
BIND_DU = '01-09'
BIND_DD = '01-0A'
BIND_DL = '01-0B'
BIND_DR = '01-0C'
BIND_VB = '01-11'
BIND_MB = '01-12'
BIND_M1 = '02-8F'
BIND_M2 = '02-8E'
BIND_LT = '01-0D'
BIND_RT = '01-0E'
BIND_XB = '01-13'
BIND_MOUSE_L = '03-01'
BIND_MOUSE_R = '03-02'
BIND_KBU = '02-98'
BIND_KBD = '02-99'
BIND_KBL = '02-9A'
BIND_KBR = '02-9B'
BIND_TAB = '02-0D'
BIND_ENTER = '02-5A'
BIND_BACK = '02-66'
BIND_ESC = '02-76'
BIND_PG_U = '02-96'
BIND_PG_D = '02-97'
BIND_SHIFT = '02-88'
BIND_CTRL = '02-8C'
BIND_ALT = '02-8A'
BIND_WIN = '02-82'
BIND_TASK_MANAGER = '04-03-8C-88-76'
BIND_CLOSE_WINDOW = '04-02-8A-0C'
BIND_BRIGHTNESS_DOWN = '04-04-8C-88-8A-05'
BIND_BRIGHTNESS_UP = '04-04-8C-88-8A-06'
BIND_XGM = '04-04-8C-88-8A-04'
BIND_TOGGLE_MODE = '04-04-8C-88-8A-0C'
BIND_TOGGLE_FPS_LIMIT = '04-04-8C-88-8A-01'
BIND_TOGGLE_TOUCH_SCREEN = '04-04-8C-88-8A-0B'
BIND_AMD_OVERLAY = '04-03-8C-88-44'
BIND_OVERLAY = '04-04-8C-88-8A-44'
BIND_SHIFT_TAB = '04-02-88-0D'
BIND_ALT_TAB = '04-02-8A-0D'
BIND_WIN_TAB = '04-02-82-0D'
BIND_VOL_UP = '05-03'
BIND_VOL_DOWN = '05-02'
BIND_PRINT_SCRN = '02-C3'
BIND_PAUSE = '02-91'
BIND_WIN_P = '04-02-82-4D'
BIND_WIN_H = '04-02-82-33'
BIND_SCREENSHOT = '04-03-82-88-1B'
BIND_SHOW_DESKTOP = '04-02-82-23'
BIND_SHOW_KEYBOARD = '05-19'

BINDING_GROUPS = [
    ('', [
        ('', '----------'),
        ('00-00', '[ Disabled ]'),
    ]),
    ('Controller', [
        ('01-01', 'A'),
        ('01-02', 'B'),
        ('01-03', 'X'),
        ('01-04', 'Y'),
        ('01-0D', 'L-Trigger'),
        ('01-0E', 'R-Trigger'),
        ('01-05', 'L-Bumper'),
        ('01-06', 'R-Bumper'),
        ('01-07', 'L-Stick Click'),
        ('01-08', 'R-Stick Click'),
        ('01-09', 'D-Pad Up'),
        ('01-0A', 'D-Pad Down'),
        ('01-0B', 'D-Pad Left'),
        ('01-0C', 'D-Pad Right'),
        ('01-11', 'View Button'),
        ('01-12', 'Menu Button'),
        ('01-13', 'XBox/Steam'),
        ('02-8F', 'M1'),
        ('02-8E', 'M2'),
    ]),
    ('Mouse', [
        ('03-01', 'Left Click'),
        ('03-02', 'Right Click'),
        ('03-03', 'Middle Click'),
        ('03-04', 'Scroll Up'),
        ('03-05', 'Scroll Down'),
    ]),
    ('System', [
        ('04-04-8C-88-8A-0C', 'ControllerMode'),
        ('04-04-8C-88-8A-01', 'FPS Limit'),
        ('04-04-8C-88-8A-0B', 'TouchScr.Toggle'),
        ('05-03', 'Vol Up'),
        ('05-02', 'Vol Down'),
        ('04-04-8C-88-8A-06', 'Bright Up'),
        ('04-04-8C-88-8A-05', 'Bright Down'),
        ('05-19', 'Show Keyboard'),
        ('04-02-82-23', 'Show Desktop'),
        ('04-03-82-88-1B', 'Screenshot'),
        ('04-04-8C-88-8A-44', 'Overlay'),
        ('04-03-8C-88-44', 'AMD Overlay'),
        ('04-03-8C-88-76', 'Task Manager'),
        ('04-02-8A-0C', 'Close Window'),
        ('04-02-88-0D', 'Shift-Tab'),
        ('04-02-8A-0D', 'Alt-Tab'),
        ('04-02-82-0D', 'Win-Tab'),
        ('04-04-8C-88-8A-04', 'XGM Toggle'),
        ('04-02-82-4D', 'Project Mode'),
        ('05-1E', 'Start Recording'),
        ('05-01', 'Mic off'),
    ]),
    ('Modifiers', [
        ('02-76', 'Esc'),
        ('02-66', 'Backspace'),
        ('02-0D', 'Tab'),
        ('02-5A', 'Enter'),
        ('02-88', 'L-Shift'),
        ('02-8A', 'L-Alt'),
        ('02-8C', 'L-Ctl'),
        ('02-82', 'Win'),
        ('02-89', 'R-Shift'),
        ('02-8B', 'R-Alt'),
        ('02-8D', 'R-Ctl'),
        ('02-84', 'App menu'),
        ('02-58', 'Caps'),
        ('02-29', 'Space'),
        ('02-C3', 'PrntScn'),
        ('02-91', 'Pause'),
        ('02-7E', 'ScrLk'),
    ]),
    ('Navigation', [
        ('02-96', 'Pg-Up'),
        ('02-97', 'Pg-Dwn'),
        ('02-98', 'Up-Arrow'),
        ('02-99', 'Down-Arrow'),
        ('02-9A', 'Left-Arrow'),
        ('02-9B', 'Right-Arrow'),
        ('02-C2', 'Insert'),
        ('02-C0', 'Delete'),
        ('02-94', 'Home'),
        ('02-95', 'End'),
    ]),
    ('Function Keys', [
        ('02-05', 'F1'),
        ('02-06', 'F2'),
        ('02-04', 'F3'),
        ('02-0C', 'F4'),
        ('02-03', 'F5'),
        ('02-0B', 'F6'),
        ('02-80', 'F7'),
        ('02-0A', 'F8'),
        ('02-01', 'F9'),
        ('02-09', 'F10'),
        ('02-78', 'F11'),
        ('02-07', 'F12'),
    ]),
    ('Keyboard', [
        ('02-0E', '`'),
        ('02-16', '1'),
        ('02-1E', '2'),
        ('02-26', '3'),
        ('02-25', '4'),
        ('02-2E', '5'),
        ('02-36', '6'),
        ('02-3D', '7'),
        ('02-3E', '8'),
        ('02-46', '9'),
        ('02-45', '0'),
        ('02-4E', '-'),
        ('02-55', '='),
        ('02-15', 'Q'),
        ('02-1D', 'W'),
        ('02-24', 'E'),
        ('02-2D', 'R'),
        ('02-2C', 'T'),
        ('02-35', 'Y'),
        ('02-3C', 'U'),
        ('02-44', 'O'),
        ('02-4D', 'P'),
        ('02-54', '['),
        ('02-5B', ']'),
        ('02-5D', '|'),
        ('02-1C', 'A'),
        ('02-1B', 'S'),
        ('02-23', 'D'),
        ('02-2B', 'F'),
        ('02-34', 'G'),
        ('02-33', 'H'),
        ('02-3B', 'J'),
        ('02-42', 'k'),
        ('02-4B', 'l'),
        ('02-4C', ';'),
        ('02-52', "'"),
        ('02-22', 'X'),
        ('02-1A', 'Z'),
        ('02-21', 'C'),
        ('02-2A', 'V'),
        ('02-32', 'B'),
        ('02-31', 'N'),
        ('02-3A', 'M'),
        ('02-41', ','),
        ('02-49', '.'),
    ]),
    ('Numpad', [
        ('02-77', 'NumLock'),
        ('02-90', 'NumSlash'),
        ('02-7C', 'NumStar'),
        ('02-7B', 'NumHyphen'),
        ('02-79', 'NumPlus'),
        ('02-81', 'NumEnter'),
        ('02-71', 'NumPeriod'),
        ('02-70', 'Num0'),
        ('02-69', 'Num1'),
        ('02-72', 'Num2'),
        ('02-7A', 'Num3'),
        ('02-6B', 'Num4'),
        ('02-73', 'Num5'),
        ('02-74', 'Num6'),
        ('02-6C', 'Num7'),
        ('02-75', 'Num8'),
        ('02-7D', 'Num9'),
    ]),
]


FPS_STEPS = [30, 40, 45, 50, 60, 75, 90, 120, 240]     # AllyControl.ToggleFPSLimit; > 120 means OFF
TURBO_CHOICES = [0, 50, 100, 150, 200, 250, 300, 400, 500]   # Handheld.ComboTurbo (ms)

# zone -> ((key L1, default desktop, default gamepad), (R1...), L2 default, R2 default), AllyControl.BindZone
_ZONES = {
    Zone.DPAD_UP_DOWN: (("du", BIND_KBU, BIND_DU), ("dd", BIND_KBD, BIND_DD), BIND_SHOW_KEYBOARD, BIND_SHOW_DESKTOP),
    Zone.DPAD_LEFT_RIGHT: (("dl", BIND_KBL, BIND_DL), ("dr", BIND_KBR, BIND_DR), BIND_BRIGHTNESS_DOWN,
                           BIND_BRIGHTNESS_UP),
    Zone.STICK_CLICK: (("ls", BIND_SHIFT, BIND_LS), ("rs", BIND_MOUSE_L, BIND_RS), "", BIND_TOGGLE_MODE),
    Zone.BUMPER: (("lb", BIND_TAB, BIND_LB), ("rb", BIND_MOUSE_L, BIND_RB), "", ""),
    Zone.AB: (("a", BIND_ENTER, BIND_A), ("b", BIND_ESC, BIND_B), "", ""),
    Zone.XY: (("x", BIND_PG_D, BIND_X), ("y", BIND_PG_U, BIND_Y), BIND_SCREENSHOT, BIND_OVERLAY),
    Zone.VIEW_MENU: (("vb", BIND_VB, BIND_VB), ("mb", BIND_MB, BIND_MB), "", ""),
    Zone.M1M2: (("m2", BIND_M2, BIND_M2), ("m1", BIND_M1, BIND_M1), BIND_M2, BIND_M1),
    Zone.TRIGGER: (("lt", BIND_SHIFT_TAB, BIND_LT), ("rt", BIND_MOUSE_R, BIND_RT), "", ""),
}

# SetTurbo: zone -> config keys for [L1, L2, R1, R2]
_TURBO = {
    1: ("turbo_du", "turbo2_du", "turbo_dd", "turbo2_dd"),
    2: ("turbo_dl", "turbo2_dl", "turbo_dr", "turbo2_dr"),
    3: ("turbo_ls", "turbo2_ls", "turbo_rs", "turbo2_rs"),
    4: ("turbo_lb", "turbo2_lb", "turbo_rb", "turbo2_rb"),
    5: ("turbo_a", "turbo2_a", "turbo_b", "turbo2_b"),
    6: ("turbo_x", "turbo2_x", "turbo_y", "turbo2_y"),
    7: ("turbo_vb", "turbo2_vb", "turbo_mb", "turbo2_mb"),
    8: ("turbo_m2", "turbo2_m2", "turbo_m1", "turbo2_m1"),
    9: ("turbo_lt", "turbo2_lt", "turbo_rt", "turbo2_rt"),
}

# Handheld buttons -> config binding key. Upstream registers the left stick as "ll" in Handheld.cs but reads
# "ls" in AllyControl.BindZone, so a binding made on LStick never reached the controller; "ls" is used here.
HANDHELD_BUTTONS = [("m1", "M1"), ("m2", "M2"), ("a", "A"), ("b", "B"), ("x", "X"), ("y", "Y"),
                    ("du", "DPad Up"), ("dd", "DPad Down"), ("dl", "DPad Left"), ("dr", "DPad Right"),
                    ("rt", "Right Trigger"), ("lt", "Left Trigger"), ("rb", "Right Bumper"),
                    ("lb", "Left Bumper"), ("rs", "Right Stick"), ("ls", "Left Stick"), ("vb", "View"),
                    ("mb", "Menu")]


# ---------------------------------------------------------------- packet builders (pure)
def decode_binding(binding: str | None = "") -> bytes:
    """AllyControl.DecodeBinding: "02-5A" -> 10 bytes (keyboard code at [2]); empty/invalid -> 2 zero bytes."""
    if not binding:
        return bytes(2)
    try:
        b = bytes(int(x, 16) for x in binding.split("-"))
        if not b:
            return bytes(2)
        code = bytearray(10)
        code[0] = b[0]
        if b[0] == 0x02:
            code[2] = b[1]
        elif b[0] == 0x03:
            code[4] = b[1]
        elif b[0] == 0x04:
            code[5:5 + len(b) - 1] = b[1:]
        elif b[0] == 0x05:
            code[3] = b[1]
        else:
            code[1] = b[1]
        return bytes(code[:10])
    except (ValueError, IndexError):
        return bytes(2)


def bind_zone(zone: int, cfg: dict, apply_mode: int) -> bytes | None:
    """AllyControl.BindZone: 50-byte report, or None when both primary keys are empty."""
    desktop = apply_mode == ControllerMode.MOUSE
    (k1, d1, g1), (k2, d2, g2), l2, r2 = _ZONES[Zone(zone)]
    l1_key, r1_key = k1, k2
    key_l1 = cfg.get("bind_" + l1_key, d1 if desktop else g1)
    key_r1 = cfg.get("bind_" + r1_key, d2 if desktop else g2)
    key_l2 = cfg.get("bind2_" + l1_key, l2)
    key_r2 = cfg.get("bind2_" + r1_key, r2)
    if key_l1 == "" and key_r1 == "":
        return None
    out = bytearray(50)
    out[0:5] = bytes([INPUT_ID, 0xD1, 0x02, int(zone), 0x2C])
    for off, key in ((5, key_l1), (16, key_l2), (27, key_r1), (38, key_r2)):
        d = decode_binding(key)
        out[off:off + len(d)] = d
    return bytes(out)


def turbo_report(cfg: dict) -> bytes:
    """AllyControl.SetTurbo: 64 bytes, 4 bytes per zone [L1, L2, R1, R2] = ms / 50."""
    t = bytearray(64)
    t[0:4] = bytes([INPUT_ID, 0xD1, 0x0F, 0x20])
    for zone, keys in _TURBO.items():
        o = 4 + (zone - 1) * 4
        for i, k in enumerate(keys):
            t[o + i] = (int(cfg.get(k, 0)) // 50) & 0xFF
    return bytes(t)


def _b(v) -> int:
    return int(v) & 0xFF


def deadzone_reports(cfg: dict, xbox: bool = False) -> list[bytes]:
    """AllyControl.SetDeadzones: sticks, triggers, vibration (+ the Xbox Ally's second vibration report)."""
    g = lambda k, d: _b(cfg.get(k, d))  # noqa: E731
    out = [bytes([INPUT_ID, 0xD1, 4, 4, g("ls_min", 0), g("ls_max", 100), g("rs_min", 0), g("rs_max", 100)]),
           bytes([INPUT_ID, 0xD1, 5, 4, g("lt_min", 0), g("lt_max", 100), g("rt_min", 0), g("rt_max", 100)]),
           bytes([INPUT_ID, 0xD1, 6, 2, g("vibra", 100), g("vibra", 100)])]
    if xbox:
        out.append(bytes([INPUT_ID, 0xD1, 0x1C, 2, g("vibra", 100), g("vibra", 100)]))
    return out


def mode_report(mode: int) -> bytes:
    return bytes([INPUT_ID, 0xD1, 0x01, 0x01, _b(mode)])


def disable_report(disabled: bool) -> bytes:
    return bytes([INPUT_ID, 0xD1, 0x0B, 0x01, 0x02 if disabled else 0x01])


def vibration_mode_report(enhanced: bool) -> bytes:
    return bytes([INPUT_ID, 0xD1, 0x1F, 0x01, 1 if enhanced else 0])


def wake_report() -> bytes:
    """AsusHid.InitInput: 0x5A + "ASUS Tech.Inc."."""
    return bytes([INPUT_ID]) + b"ASUS Tech.Inc."


def emit_stick_report(stick: int, x: float, y: float) -> bytes:
    """AllyControl.EmitStick (stick 0 = left, 1 = right); axes are big-endian int16."""
    def i16(v):
        v = max(-1.0, min(1.0, v))
        return -32768 if v <= -1.0 else int(v * 32767)
    sx, sy = i16(x) & 0xFFFF, i16(y) & 0xFFFF
    r = bytearray(64)
    r[0:6] = bytes([INPUT_ID, 0xD1, 0x15, stick & 0xFF, 0x04, 0x00])
    r[6:10] = bytes([sx >> 8, sx & 0xFF, sy >> 8, sy & 0xFF])
    return bytes(r)


def next_fps_limit(current: int) -> int:
    """ToggleFPSLimit's cycle: 30 -> 40 -> ... -> 240 (off) -> 30; anything unknown starts at 30."""
    if current in FPS_STEPS[:-1]:
        return FPS_STEPS[FPS_STEPS.index(current) + 1]
    return 30


def fps_text(limit: int) -> str:
    return "FPS Limit " + (str(limit) if 0 < limit <= 120 else "OFF")


def next_mode(mode: int) -> int:
    """ToggleMode: Auto -> Gamepad -> Mouse -> Skip -> Auto."""
    return {ControllerMode.AUTO: ControllerMode.GAMEPAD, ControllerMode.GAMEPAD: ControllerMode.MOUSE,
            ControllerMode.MOUSE: ControllerMode.SKIP}.get(ControllerMode(mode), ControllerMode.AUTO)


def mode_text(mode: int) -> str:
    return MODE_TEXT.get(ControllerMode(mode), "Auto")


def backlight_text(level: int) -> str:
    return f"{round(level * 33.33)}%"


# ---------------------------------------------------------------- devices / daemons
def devices() -> list[hid.Device]:
    """Every ASUS HID interface that has feature report 0x5A (AsusHid.FindDevices(INPUT_ID))."""
    return hid.find_all(hid.ASUS_VID, ALL_PIDS, report_id=INPUT_ID)


def available() -> bool:
    return bool(devices())


def _proc_names() -> set[str]:
    out = set()
    for p in sysfs.glob("/proc/[0-9]*/comm"):
        n = sysfs.read(p, "")
        if n:
            out.add(n.strip())
    return out


def deferred() -> str | None:
    """Name of a daemon that owns the controller (HHD, InputPlumber), else None."""
    names = _proc_names()
    if any(n == "hhd" or n.startswith("hhd-") for n in names):
        return "Handheld Daemon (HHD)"
    if "inputplumber" in names:
        return "InputPlumber"
    if sysfs.ROOT or os.environ.get("GHELPER_OFFLINE"):
        return None
    try:
        import dbus
        if dbus.SystemBus().name_has_owner("org.shadowblip.InputPlumber"):
            return "InputPlumber"
    except Exception:  # noqa: BLE001
        pass
    return None


# ---------------------------------------------------------------- MangoHud FPS limit
def mangohud_conf() -> str:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "MangoHud", "MangoHud.conf")


def mangohud_installed() -> bool:
    return shutil.which("mangohud") is not None or sysfs.exists("/usr/bin/mangohud")


def read_fps_limit(path: str | None = None) -> int:
    """fps_limit from MangoHud.conf (first value of a comma list), -1 when not set."""
    try:
        with open(path or mangohud_conf()) as f:
            for line in f:
                line = line.strip()
                if line.partition("=")[0].strip() == "fps_limit":      # not fps_limit_method
                    v = line.partition("=")[2].split(",")[0].strip()
                    return int(v) if v else -1
    except (OSError, ValueError):
        pass
    return -1


def write_fps_limit(limit: int, path: str | None = None):
    """Set fps_limit (0 = unlimited for > 120) keeping the rest of the file."""
    path = path or mangohud_conf()
    value = limit if 0 < limit <= 120 else 0
    try:
        with open(path) as f:
            lines = f.read().splitlines()
    except OSError:
        lines = []
    done, out = False, []
    for line in lines:
        if line.partition("=")[0].strip() == "fps_limit":
            if not done:
                out.append(f"fps_limit={value}")
            done = True
        else:
            out.append(line)
    if not done:
        out.append(f"fps_limit={value}")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("\n".join(out) + "\n")


# ---------------------------------------------------------------- Auto TDP (AllyControl.Timer_Elapsed, GPU-busy based)
class AutoTdp:
    """Upstream steers the APU limit from measured FPS vs the FPS limit; Linux has no FPS counter, so the iGPU
    busy percentage stands in: busy >= UP_BUSY raises the limit by 1 W at once, busy <= DOWN_BUSY for 8
    consecutive samples lowers it by 1 W while the APU draws less than the limit (same up/down counters)."""
    TDP_MIN = 6
    UP_BUSY = 95
    DOWN_BUSY = 80

    def __init__(self, max_tdp: int):
        self.max = max_tdp
        self.current = max_tdp
        self.up = self.down = 0

    def clamp(self, tdp: int) -> int:
        return max(self.TDP_MIN, min(self.max, tdp))

    def step(self, busy: int, power_w: float) -> int | None:
        """One 300 ms sample; returns the new limit to apply or None."""
        self.up = self.up + 1 if busy >= self.UP_BUSY else 0
        self.down = self.down + 1 if busy <= self.DOWN_BUSY else 0
        new = None
        if self.up >= 1:
            self.up = self.down = 0
            new = self.clamp(self.current + 1)
        elif self.down >= 8 and power_w < self.current:
            self.down -= 1
            new = self.clamp(self.current - 1)
        if new is None or new == self.current:
            return None
        self.current = new
        return new


def max_tdp(limit_total: int | None, base_mode: str) -> int:
    """AllyControl.GetMaxTDP: the mode's total limit, else 25 (turbo) / 10 (silent) / 15."""
    if limit_total and limit_total > 0:
        return int(limit_total)
    return {"turbo": 25, "silent": 10}.get(base_mode, 15)


def igpu_busy() -> int | None:
    for p in sysfs.glob("/sys/bus/pci/devices/*/gpu_busy_percent"):
        v = sysfs.read(p, "")
        try:
            return int(v)
        except (TypeError, ValueError):
            continue
    return None


def igpu_power_w() -> float:
    for p in (sysfs.glob("/sys/bus/pci/devices/*/hwmon/hwmon*/power1_average")
              or sysfs.glob("/sys/bus/pci/devices/*/hwmon/hwmon*/power1_input")):     # newer amdgpu: input only
        try:
            return int(sysfs.read(p, "0")) / 1_000_000
        except (TypeError, ValueError):
            continue
    return 0.0


# ---------------------------------------------------------------- the device
class Ally:
    """Sends the reports; `cfg` is the settings dict, `xbox` selects the Xbox Ally extras."""

    def __init__(self, cfg: dict, xbox: bool = False):
        self.cfg = cfg
        self.xbox = xbox
        self.apply_mode_now = ControllerMode.MOUSE        # _applyMode: Auto never sets it, upstream starts at Mouse

    def write(self, data: bytes, log_text: str | None = None) -> int:
        """AsusHid.WriteInput: the report goes to every 0x5A device; errors are logged, never raised."""
        n = 0
        for d in devices():
            try:
                d.set_feature(data)
                n += 1
            except Exception as e:  # noqa: BLE001
                log.warning("ally %s: %s", d.node, e)
        if log_text and n:
            log.info("%s: %s", log_text, data.hex("-"))
        return n

    def wake(self):
        self.write(wake_report(), "Input Init")

    def set_deadzones(self):
        for r in deadzone_reports(self.cfg, self.xbox):
            self.write(r)

    def set_turbo(self):
        self.write(turbo_report(self.cfg))

    def disable_controller(self, disabled: bool):
        self.write(disable_report(disabled), f"ControllerDisabled: {disabled}")

    def set_vibration_mode(self):
        self.write(vibration_mode_report(bool(self.cfg.get("vibra_enhanced"))), "VibrationEnhanced")

    def apply_mode(self, mode: int = ControllerMode.AUTO, init: bool = False):
        """AllyControl.ApplyMode (without the wait-for-device loop, the service does that)."""
        if mode == ControllerMode.SKIP:
            return
        if mode != ControllerMode.AUTO:
            self.apply_mode_now = ControllerMode(mode)
        if init:
            self.wake()
            self.disable_controller(False)
        self.write(mode_report(self.apply_mode_now), "Controller")
        for z in (Zone.M1M2, Zone.DPAD_UP_DOWN, Zone.DPAD_LEFT_RIGHT, Zone.STICK_CLICK, Zone.BUMPER, Zone.AB,
                  Zone.XY, Zone.VIEW_MENU, Zone.TRIGGER):
            r = bind_zone(z, self.cfg, self.apply_mode_now)
            if r:
                self.write(r)
        self.set_turbo()
        self.set_deadzones()
        if self.xbox:
            self.set_vibration_mode()
        if init and self.cfg.get("controller_disabled"):
            self.disable_controller(True)

    def emit_stick(self, stick: int, x: float, y: float):
        self.write(emit_stick_report(stick, x, y))
