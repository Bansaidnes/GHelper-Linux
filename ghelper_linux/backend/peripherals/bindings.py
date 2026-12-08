"""Button-binding code tables (app/Peripherals/Mouse/AsusMouse.cs and the per-model *BindingGroups).
A binding is a 16-bit code the mouse firmware understands; the dropdown groups are what upstream offers.
The "Combos" group (F13-F24 passthrough codes that G-Helper turns into key chords with a global hotkey)
is not offered: see docs/not-ported/peripherals.md."""
from __future__ import annotations

MULTIMEDIA = [(0x00F6, "Volume Up"), (0x00F5, "Volume Down"), (0x00F2, "Next Track"), (0x00F3, "Previous Track"),
              (0x00F4, "Mute"), (0x00F0, "Play/Pause"), (0x00F1, "Stop")]

_LETTERS = [(0x04 + i, c) for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ")]
_DIGITS = [(0x1E + i, c) for i, c in enumerate("1234567890")]
KEYBOARD = (
    _LETTERS + _DIGITS
    + [(0x28, "Enter"), (0x29, "Escape"), (0x2A, "Backspace"), (0x2B, "Tab"), (0x2C, "Space"), (0x2D, "-"),
       (0x2E, "="), (0x2F, "["), (0x30, "]"), (0x33, ";"), (0x34, "'"), (0x36, ","), (0x37, "."), (0x38, "/")]
    + [(0x3A + i, f"F{i + 1}") for i in range(12)]
    + [(0x68 + i, f"F{13 + i}") for i in range(12)]
    + [(0x46, "Print Screen"), (0x49, "Insert"), (0x4A, "Home"), (0x4B, "Page Up"), (0x4C, "Delete"), (0x4D, "End"),
       (0x4E, "Page Down"), (0x4F, "Right"), (0x50, "Left"), (0x51, "Down"), (0x52, "Up")]
    + [(0x59 + i, f"Num {n}") for i, n in enumerate("123456789")] + [(0x62, "Num 0"), (0x63, "Num .")]
    + [(0xE0, "Left Ctrl"), (0xE1, "Left Shift"), (0xE2, "Left Alt"), (0xE3, "Left Win"), (0xE4, "Right Ctrl"),
       (0xE5, "Right Shift"), (0xE6, "Right Alt"), (0xE7, "Right Win")])

MOUSE = [(0x01F0, "Mouse Left"), (0x01F1, "Mouse Right"), (0x01F2, "Mouse Middle"), (0x01E3, "Double Click"),
         (0x01E4, "Mouse Back"), (0x01E5, "Mouse Forward"), (0x01E6, "DPI Switch"), (0x01E7, "Target Focus"),
         (0x01E8, "Scroll Up"), (0x01E9, "Scroll Down"), (0x01C0, "RapidFire (Toggle)"),
         (0x01C1, "RapidFire (Hold)"), (0x0000, "Disabled")]

SPEED_SHIFT = 0x00FD
RAPIDFIRE = (0x01C0, 0x01C1)

JOYSTICK = [(0x01D0, "Joystick Up"), (0x01D1, "Joystick Down"), (0x01D2, "Joystick Fwd"), (0x01D3, "Joystick Back"),
            (0x01D7, "Joystick -Y"), (0x01D8, "Joystick +Y"), (0x01DA, "Joystick -X"), (0x01DB, "Joystick +X")]

_STD_MOUSE_TAIL = [(0x01C0, "RapidFire (Toggle)"), (0x01C1, "RapidFire (Hold)")]


def _groups(mouse):
    return [("Mouse", mouse), ("Multimedia", MULTIMEDIA), ("Keyboard", KEYBOARD)]


DEFAULT_GROUPS = _groups(MOUSE)
SPEEDSHIFT_GROUPS = _groups(MOUSE + [(SPEED_SHIFT, "Speed Shift")])
CHAKRAM_GROUPS = _groups(MOUSE[:10] + _STD_MOUSE_TAIL + JOYSTICK + [(0x0000, "Disabled")])
CHAKRAMX_GROUPS = _groups([
    (0x01F0, "Mouse Left"), (0x01F1, "Mouse Right"), (0x01F2, "Mouse Middle"), (0x01E3, "Double Click"),
    (0x01E4, "Back (L)"), (0x01E5, "Forward (L)"), (0x01E1, "Back (R)"), (0x01E2, "Forward (R)"),
    (0x01E6, "DPI Switch"), (0x01E7, "Target Focus"), (0x01E8, "Scroll Up"), (0x01E9, "Scroll Down"),
    (0x01EA, "Side Button A"), (0x01EB, "Side Button B"), (0x01EC, "Side Button C"), (0x01ED, "Side Button D"),
    (0x01EE, "Side Button E"), (0x01EF, "Side Button F")] + JOYSTICK + [(0x0000, "Disabled")])
SPATHAX_GROUPS = _groups([
    (0x01F0, "Mouse Left"), (0x01F1, "Mouse Right"), (0x01F2, "Mouse Middle"), (0x01E3, "Double Click"),
    (0x01E4, "Back"), (0x01E5, "Forward"), (0x01E6, "DPI Switch"), (0x01E7, "Target Focus"),
    (0x01E8, "Scroll Up"), (0x01E9, "Scroll Down"), (0x01EA, "Side Button 1"), (0x01EB, "Side Button 2"),
    (0x01EC, "Side Button 3"), (0x01ED, "Side Button 4"), (0x01EE, "Side Button 5"), (0x01EF, "Side Button 6")]
    + _STD_MOUSE_TAIL + [(0x0000, "Disabled")])

GROUPS = {"default": DEFAULT_GROUPS, "speedshift": SPEEDSHIFT_GROUPS, "chakram": CHAKRAM_GROUPS,
          "chakramx": CHAKRAMX_GROUPS, "spathax": SPATHAX_GROUPS}

# slot -> (source code, name)
STD_SLOTS = {0: (0x01F0, "Left Click"), 1: (0x01F1, "Right Click"), 2: (0x01F2, "Scroll Click"),
             3: (0x01E4, "Side Back"), 4: (0x01E5, "Side Forward"), 5: (0x01E6, "DPI Button"),
             6: (0x01E8, "Scroll Up"), 7: (0x01E9, "Scroll Down")}
CHAKRAM_SLOTS = {**STD_SLOTS, 8: (0x01D0, "Joystick Up"), 9: (0x01D1, "Joystick Down"),
                 10: (0x01D2, "Joystick Fwd"), 11: (0x01D3, "Joystick Back")}
CHAKRAMX_SLOTS = {0: (0x01F0, "Left Click"), 1: (0x01F1, "Right Click"), 2: (0x01F2, "Scroll Click"),
                  3: (0x01E6, "DPI Button"), 4: (0x01E8, "Scroll Up"), 5: (0x01E9, "Scroll Down"),
                  6: (0x01D0, "Joystick Up"), 7: (0x01D1, "Joystick Down"), 8: (0x01D2, "Joystick Fwd"),
                  9: (0x01D3, "Joystick Back"), 10: (0x01EA, "Side Button A"), 11: (0x01EB, "Side Button B"),
                  12: (0x01EC, "Side Button C"), 13: (0x01ED, "Side Button D")}
SPATHAX_SLOTS = {**STD_SLOTS, 8: (0x01EA, "Side Button 1"), 9: (0x01EB, "Side Button 2"),
                 10: (0x01EC, "Side Button 3"), 11: (0x01ED, "Side Button 4"), 12: (0x01EE, "Side Button 5"),
                 13: (0x01EF, "Side Button 6")}
SLOTS = {"std": STD_SLOTS, "chakram": CHAKRAM_SLOTS, "chakramx": CHAKRAMX_SLOTS, "spathax": SPATHAX_SLOTS}

_ALL_NAMES: dict[int, str] = {}
for _g in (SPEEDSHIFT_GROUPS, CHAKRAMX_GROUPS, SPATHAX_GROUPS, CHAKRAM_GROUPS):
    for _label, _items in _g:
        for _c, _n in _items:
            _ALL_NAMES.setdefault(_c, _n)


def label_for(code: int) -> str:
    return _ALL_NAMES.get(code, f"Unknown (0x{code:04X})")
