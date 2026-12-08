"""Aura keyboard protocol and lighting maths, ported from G-Helper app/USB/Aura.cs, app/USB/AsusHid.cs,
app/AsusACPI.cs (TUF RGB) and app/Helpers/ColorUtilities.cs + AudioVisualizer.cs (seerge/g-helper, GPL-3.0).

Pure functions only (no I/O), so every packet can be checked byte for byte in tests. The transports
(asusd D-Bus, kernel kbd_rgb_mode, hidraw) live in backend/aura.py.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

Color = tuple[int, int, int]

AURA_ID = 0x5D          # AsusHid.AURA_ID
INPUT_ID = 0x5A         # AsusHid.INPUT_ID
MAIN_AURA_PIDS = [0x1A30, 0x1854, 0x1869, 0x1866, 0x19B6, 0x1822, 0x1837, 0x1854, 0x184A, 0x183D, 0x8502, 0x1807,
                  0x17E0, 0x1ABE, 0x1B4C, 0x1B6E, 0x1B2C, 0x8854, 0x1CE7, 0x1CE6, 0x1BF2, 0x1BF3, 0x1CD7, 0x1CD8,
                  0x4B42]
REAR_LIGHT_PIDS = [0x18C6]
ALL_PIDS = MAIN_AURA_PIDS + REAR_LIGHT_PIDS

# ------------------------------------------------------------------ AuraMode / AuraSpeed
STATIC, BREATHE, COLOR_CYCLE, RAINBOW, STAR, RAIN, HIGHLIGHT, LASER, RIPPLE = 0, 1, 2, 3, 4, 5, 6, 7, 8
STROBE, COMET, FLASH = 10, 11, 12
HEATMAP, GPUMODE, AMBIENT, BATTERY, GRADIENT, ZONETEST, AUDIO, AUDIOPULSE, CUSTOM = 20, 21, 22, 23, 24, 25, 26, 27, 28

HARDWARE_MODES = {STATIC, BREATHE, COLOR_CYCLE, RAINBOW, STAR, RAIN, HIGHLIGHT, LASER, RIPPLE, STROBE, COMET, FLASH}
SOFTWARE_MODES = {HEATMAP, GPUMODE, AMBIENT, BATTERY, GRADIENT, ZONETEST, AUDIO, AUDIOPULSE, CUSTOM}
STREAMING_MODES = {HEATMAP, AMBIENT, GRADIENT, ZONETEST, AUDIO, AUDIOPULSE, CUSTOM}   # AsusLampArray.SetMode

NAMES = {STATIC: "Static", BREATHE: "Breathe", COLOR_CYCLE: "Color Cycle", RAINBOW: "Rainbow", STAR: "Star",
         RAIN: "Rain", HIGHLIGHT: "Highlight", LASER: "Laser", RIPPLE: "Ripple", STROBE: "Strobe", COMET: "Comet",
         FLASH: "Flash", HEATMAP: "Heatmap", GPUMODE: "GPU Mode", AMBIENT: "Ambient", BATTERY: "Battery",
         GRADIENT: "Gradient", ZONETEST: "Zone Test", AUDIO: "Audio Spectrum", AUDIOPULSE: "Audio Pulse",
         CUSTOM: "Custom"}

SLOW, NORMAL, FAST = 0, 1, 2
SPEEDS = {SLOW: "Slow", NORMAL: "Normal", FAST: "Fast"}
ASUSD_SPEED = {SLOW: "Low", NORMAL: "Med", FAST: "High"}


def speed_byte(speed: int) -> int:
    """ApplyAura: Normal 0xeb, Fast 0xf5, otherwise (Slow) 0xe1."""
    return 0xEB if speed == NORMAL else 0xF5 if speed == FAST else 0xE1


# AuraBacklightType (probe byte 9)
BL_UNKNOWN, BL_MULTIZONE, BL_PERKEY, BL_SINGLE = 0x00, 0x02, 0x03, 0x04


@dataclass
class Family:
    """What Aura.cs knows about the keyboard: AppConfig predicates plus the DetectBacklightType probe."""
    backlight_type: int = BL_UNKNOWN
    is_white: bool = False
    is_acpi: bool = False             # TUF / Vivo / Zen / ProArt: ACPI (kernel kbd_rgb_mode) keyboard
    is_ally: bool = False
    dynamic_lighting_only: bool = False
    no_direct_rgb: bool = False
    has_logo: bool = False
    has_lightbar: bool = False
    has_rearglow: bool = False
    has_rear_strip: bool = False
    has_wheel: bool = False
    is_old_strix: bool = False
    is_iso: bool = False
    strix_numpad: bool = False
    strix_4zone_flipped: bool = False
    key_layout: str | None = None     # AppConfig "aura_layout"
    lamp_array: bool = False          # AsusLampArray.Available

    @property
    def per_key(self) -> bool:
        return self.backlight_type == BL_PERKEY

    @property
    def multi_zone(self) -> bool:
        return self.backlight_type == BL_MULTIZONE

    @property
    def is_strix(self) -> bool:
        """Aura.isStrix: the keyboard takes 8-zone / per-key direct colours."""
        return self.per_key or self.multi_zone


def family_from_model(model, cfg: dict | None = None) -> Family:
    """The AppConfig part of the Family (before any probe)."""
    cfg = cfg or {}
    has = model.has
    return Family(
        is_white=model.is_white,
        is_acpi=model.is_tuf or model.is_vivo_zen_pro,
        is_ally=model.is_ally,
        dynamic_lighting_only=has("S560", "M540", "UX760"),           # AppConfig.IsDynamicLightingOnly
        no_direct_rgb=model.is_no_direct_rgb,
        strix_numpad=model.is_strix_numpad,
        strix_4zone_flipped=model.is_strix_4zone_flipped,
        key_layout=cfg.get("aura_layout") or None,
    )


def get_modes(f: Family) -> dict[int, str]:
    """Aura.GetModes(), in upstream order."""
    if f.is_white:
        return {STATIC: "Static", BREATHE: "Breathe", STROBE: "Strobe"}
    if f.dynamic_lighting_only:
        return {STATIC: "Static", BREATHE: "Color Cycle", RAINBOW: "Rainbow", STROBE: "Strobe"}
    m = {STATIC: "Static", BREATHE: "Breathe", COLOR_CYCLE: "Color Cycle"}
    if f.is_strix:
        m[RAINBOW] = "Rainbow"
    if f.per_key:
        for k in (STAR, RAIN, HIGHLIGHT, LASER, RIPPLE):
            m[k] = NAMES[k]
    m[STROBE] = "Strobe"
    if f.per_key:
        m[COMET], m[FLASH] = "Comet", "Flash"
    if f.is_ally:
        m[BATTERY] = "Battery"
        return m
    for k in (HEATMAP, GPUMODE, AMBIENT, BATTERY, AUDIO, AUDIOPULSE):
        m[k] = NAMES[k]
    if f.is_strix:
        m[GRADIENT], m[ZONETEST] = "Gradient", "Zone Test"
    if (f.is_strix and not f.no_direct_rgb) or f.key_layout is not None:
        m[CUSTOM] = "Custom"
    return m


REAR_MODES = {STATIC: "Static", BREATHE: "Breathe", COLOR_CYCLE: "Color Cycle", RAINBOW: "Rainbow",
              STROBE: "Strobe"}


def has_second_color(f: Family, mode: int) -> bool:
    """Aura.HasSecondColor."""
    return mode in (BREATHE, GRADIENT) and (not f.is_acpi or f.dynamic_lighting_only)


def has_random_color(mode: int) -> bool:
    return mode in (STAR, HIGHLIGHT, LASER, RIPPLE)


# ------------------------------------------------------------------ 0x5D messages
MESSAGE_APPLY = bytes([AURA_ID, 0xB4])
MESSAGE_SET = bytes([AURA_ID, 0xB5, 0, 0, 0])
MESSAGE_WHEEL = bytes([AURA_ID, 0xBA, 0xC6, 0x64])           # ApplyWheel
MESSAGE_Z13_INIT = bytes([AURA_ID, 0xC0, 0x03, 0x01])        # Dynamic Lighting Init on Z13
PROBE_PRIMERS = [bytes([AURA_ID, 0xB9]), bytes([AURA_ID]) + b"ASUS Tech.Inc."]
PROBE_QUERY = bytes([AURA_ID, 0x05, 0x20, 0x31, 0x00, 0x20])
INPUT_INIT = bytes([INPUT_ID]) + b"ASUS Tech.Inc."
PROART_INIT = [bytes([INPUT_ID, 0x05, 0x20, 0x31, 0x00, 0x08]), bytes([INPUT_ID, 0xBA, 0xC5, 0xC4]),
               bytes([INPUT_ID, 0xD0, 0x8F, 0x01]), bytes([INPUT_ID, 0xD0, 0x85, 0xFF])]


def aura_message(mode: int, color: Color, color2: Color, speed: int, is_white: bool = False) -> bytes:
    """Aura.AuraMessage: 17 bytes, 0x5D 0xB3 zone mode RGB speed direction random RGB2."""
    msg = bytearray(17)
    msg[0], msg[1], msg[2], msg[3] = AURA_ID, 0xB3, 0x00, mode & 0xFF
    msg[4] = color[0]
    msg[5] = 0 if is_white else color[1]
    msg[6] = 0 if is_white else color[2]
    msg[7] = speed & 0xFF
    msg[8] = 0x00
    msg[9] = 0xFF if tuple(color) == (0, 0, 0) else (0x01 if mode == BREATHE else 0x00)
    msg[10] = color2[0]
    msg[11] = 0 if is_white else color2[1]
    msg[12] = 0 if is_white else color2[2]
    return bytes(msg)


def apply_aura_messages(mode, color, color2, speed, is_white=False) -> list[bytes]:
    """ApplyAura / ApplyRearLight write order: message, SET, APPLY."""
    return [aura_message(mode, color, color2, speed, is_white), MESSAGE_SET, MESSAGE_APPLY]


def static_messages(color: Color, is_white=False) -> list[bytes]:
    """CustomRGB.ApplyBattery / ApplyGPUColor order: message, APPLY, SET (speed 0xeb)."""
    return [aura_message(STATIC, color, color, 0xEB, is_white), MESSAGE_APPLY, MESSAGE_SET]


def brightness_input(level: int) -> bytes:
    """DirectBrightness on the 0x5A input device (and on the Ally as an 0x5D feature)."""
    return bytes([INPUT_ID, 0xBA, 0xC5, 0xC4, level & 0xFF])


def brightness_ally(level: int) -> bytes:
    return bytes([AURA_ID, 0xBA, 0xC5, 0xC4, level & 0xFF])


@dataclass
class AuraPower:
    boot_logo: bool = False
    boot_keyb: bool = False
    awake_logo: bool = False
    awake_keyb: bool = False
    sleep_logo: bool = False
    sleep_keyb: bool = False
    shutdown_logo: bool = False
    shutdown_keyb: bool = False
    boot_bar: bool = False
    awake_bar: bool = False
    sleep_bar: bool = False
    shutdown_bar: bool = False
    boot_lid: bool = False
    awake_lid: bool = False
    sleep_lid: bool = False
    shutdown_lid: bool = False
    boot_rear: bool = False
    awake_rear: bool = False
    sleep_rear: bool = False
    shutdown_rear: bool = False


def power_message(f: AuraPower) -> bytes:
    """Aura.AuraPowerMessage, quirks included (AwakeBar sets bits 0 and 2, lid/rear nibbles duplicated)."""
    keyb = bar = lid = rear = 0
    for bit, on in enumerate((f.boot_logo, f.boot_keyb, f.awake_logo, f.awake_keyb, f.sleep_logo, f.sleep_keyb,
                              f.shutdown_logo, f.shutdown_keyb)):
        keyb |= int(on) << bit
    for bit, on in enumerate((f.awake_bar, f.boot_bar, f.awake_bar, f.sleep_bar, f.shutdown_bar)):
        bar |= int(on) << bit
    for bit, on in enumerate((f.boot_lid, f.awake_lid, f.sleep_lid, f.shutdown_lid) * 2):
        lid |= int(on) << bit
    for bit, on in enumerate((f.boot_rear, f.awake_rear, f.sleep_rear, f.shutdown_rear) * 2):
        rear |= int(on) << bit
    return bytes([AURA_ID, 0xBD, 0x01, keyb, bar, lid, rear, 0xFF])


def ally_power_message(f: AuraPower) -> bytes:
    """Aura.ApplyAllyPower (0x5A input device)."""
    p = (0x01 if f.boot_keyb else 0) | (0x02 if f.awake_keyb else 0) | (0x04 if f.sleep_keyb else 0) | \
        (0x08 if f.shutdown_keyb else 0)
    return bytes([INPUT_ID, 0xD1, 0x09, 0x01, p])


def _on(cfg: dict, key: str) -> bool:
    """AppConfig.IsNotFalse."""
    v = cfg.get(key, 1)
    return v not in (0, False, "0", "false")


def _on_battery(cfg: dict, key: str) -> bool:
    """AppConfig.IsOnBattery: '<key>_bat' falling back to '<key>' (missing counts as 0 there)."""
    v = cfg.get(key + "_bat", cfg.get(key, -1))    # AppConfig.Get default is -1 (counts as on)
    return v not in (0, False, "0", "false", None)


def power_flags(cfg: dict, backlight_zones: bool, on_battery: bool, is_z13: bool = False) -> AuraPower:
    """Aura.ApplyPower: the flags from the keyboard_* config keys."""
    bat = backlight_zones and on_battery

    def awake(k):
        return _on_battery(cfg, k) if bat else _on(cfg, k)
    f = AuraPower(
        awake_keyb=awake("keyboard_awake"), boot_keyb=_on(cfg, "keyboard_boot"),
        sleep_keyb=_on(cfg, "keyboard_sleep"), shutdown_keyb=_on(cfg, "keyboard_shutdown"),
        awake_logo=awake("keyboard_awake_logo"), boot_logo=_on(cfg, "keyboard_boot_logo"),
        sleep_logo=_on(cfg, "keyboard_sleep_logo"), shutdown_logo=_on(cfg, "keyboard_shutdown_logo"),
        awake_bar=awake("keyboard_awake_bar"), boot_bar=_on(cfg, "keyboard_boot_bar"),
        sleep_bar=_on(cfg, "keyboard_sleep_bar"), shutdown_bar=_on(cfg, "keyboard_shutdown_bar"),
        awake_lid=awake("keyboard_awake_lid"), boot_lid=_on(cfg, "keyboard_boot_lid"),
        sleep_lid=_on(cfg, "keyboard_sleep_lid"), shutdown_lid=_on(cfg, "keyboard_shutdown_lid"),
        awake_rear=awake("keyboard_awake_lid"), boot_rear=_on(cfg, "keyboard_boot_lid"),
        sleep_rear=_on(cfg, "keyboard_sleep_lid"), shutdown_rear=_on(cfg, "keyboard_shutdown_lid"))
    if is_z13:   # the back panel light mixes several flags: merge them
        f.awake_bar = f.awake_lid = f.awake_logo
        f.boot_bar = f.boot_lid = f.boot_logo
        f.sleep_bar = f.sleep_lid = f.sleep_logo
        f.shutdown_bar = f.shutdown_lid = f.shutdown_logo
    return f


# ------------------------------------------------------------------ probe (DetectBacklightType)
FEAT1_LOGO, FEAT1_LIGHTBAR, FEAT1_VCUT, FEAT1_AERO, FEAT1_BUMP, FEAT1_REARGLOW = 0x01, 0x02, 0x10, 0x20, 0x40, 0x80
FEAT2_DEFAULT_COLOR, FEAT2_RGB_WHEEL, FEAT2_ONE_ZONE_RED, FEAT2_PER_KEY_MAP = 0x04, 0x08, 0x10, 0x40


def apply_probe(f: Family, response: bytes | None, is_strix_model: bool, is_z13: bool) -> Family:
    """DetectBacklightType: fill the Family from the 0x5D 0x05 0x20 0x31 feature response."""
    if response is None or len(response) < 18 or bytes(response[:4]) != PROBE_QUERY[:4]:
        return f
    type_byte, year, layout, feat1, feat2 = response[9], response[10], response[12], response[13], response[14]
    f.backlight_type = {BL_MULTIZONE: BL_MULTIZONE, BL_PERKEY: BL_PERKEY, BL_SINGLE: BL_SINGLE,
                        0x00: BL_SINGLE}.get(type_byte, BL_UNKNOWN)
    if f.backlight_type == BL_UNKNOWN:
        return f
    _ = year
    f.is_old_strix = feat1 == 0 and is_strix_model
    if f.is_old_strix:
        feat1 = FEAT1_LOGO | FEAT1_LIGHTBAR
    f.has_logo = bool(feat1 & FEAT1_LOGO) or is_z13
    f.has_lightbar = bool(feat1 & (FEAT1_LIGHTBAR | FEAT1_LOGO))
    f.has_rearglow = bool(feat1 & (FEAT1_REARGLOW | FEAT1_VCUT))
    f.has_rear_strip = bool(feat1 & FEAT1_REARGLOW)
    f.has_wheel = bool(feat2 & FEAT2_RGB_WHEEL)
    f.is_iso = layout == 0x02
    if type_byte != 0x00 and feat2 & FEAT2_ONE_ZONE_RED:
        f.is_white = True
    return f


# ------------------------------------------------------------------ direct colours (ApplyDirect)
AURA_ZONES = 8
LED_COUNT = 178
KEY_SET = 167
LEDS_PER_PACKET = 16
REAR_COUNT = 39

PACKET_MAP = bytes([
    2, 3, 4, 5, 6,
    21, 23, 24, 25, 26, 28, 29, 30, 31, 33, 34, 35, 36, 37, 38, 39, 40, 41,
    42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62,
    63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 79, 80, 81, 82, 83,
    84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104,
    105, 106, 107, 108, 109, 110, 111, 112, 113, 114, 115, 116, 117, 118, 119, 139, 121, 122, 123, 124, 125,
    126, 127, 128, 129, 131, 135, 136, 137, 138, 159, 160, 161, 142, 144, 145, 146,
    174, 173, 172, 120, 140, 141, 143, 171, 170, 169,
    0, 167, 176, 177,
])

PACKET_ZONE = bytes([
    0, 0, 1, 1, 1,
    0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 3, 3, 3,
    0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 3, 3, 3, 3, 3,
    0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 3, 3, 3,
    0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 3, 3, 3, 3, 3,
    0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 3, 3, 3, 3, 3,
    0, 0, 0, 0, 1, 2, 2, 2, 2, 3, 3, 3, 3, 3, 3, 3,
    5, 5, 4, 3, 3, 3, 3, 6, 7, 7,
    3, 0, 0, 3,
])

PACKET_ZONE_NUMPAD = bytes([
    0, 0, 0, 1, 1,
    0, 0, 0, 0, 1, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 3,
    0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 2, 2, 2, 2, 2, 2, 3, 3, 3, 3, 3,
    0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 3,
    0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 2, 2, 2, 2, 2, 2, 3, 3, 3, 3, 3,
    0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 2, 2, 2, 2, 2, 2, 3, 3, 3, 3, 3,
    0, 0, 0, 0, 1, 1, 2, 2, 2, 2, 2, 2, 3, 3, 3, 3,
    5, 5, 4, 2, 2, 2, 3, 6, 7, 7,
    3, 0, 0, 3,
])

PACKET_4ZONE = bytes([0, 1, 2, 3, 0, 0, 7, 7, 6, 5, 4, 4])
PACKET_4ZONE_FLIPPED = bytes([0, 1, 2, 3, 0, 0, 4, 4, 5, 6, 7, 7])
G835_EXTRA_IDS = [176, 176, 174, 173, 173, 172, 171, 171, 170, 169, 169, 177]


def weighted_average(c1: Color, c2: Color, weight: float) -> Color:
    """ColorUtils.GetWeightedAverage (Math.Round is banker's rounding, like Python's round)."""
    return tuple(min(255, max(0, round(a * (1 - weight) + b * weight))) for a, b in zip(c1, c2))  # type: ignore


def mid_color(c1: Color, c2: Color) -> Color:
    return tuple((a + b) // 2 for a, b in zip(c1, c2))  # type: ignore


def direct_init(f: Family) -> bytes:
    """ApplyDirect(Color[]) init feature: 0x5D 0xBC (1 for new 4-zone Strix, else 0)."""
    return bytes([AURA_ID, 0xBC, 1 if f.multi_zone and not f.is_old_strix else 0])


def direct_packets(f: Family, colors: list[Color], init: bool = False, keys: bool = False,
                   g835: bool = False) -> list[bytes]:
    """Aura.ApplyDirect(Color[] ...): the 0x5D 0xBC feature reports, in order, with upstream's buffer reuse.
    `colors`: 8 zones (0-3 keyboard, 4-7 lightbar) or, with keys=True, LED_COUNT per-LED colours."""
    out: list[bytes] = []
    buf = bytearray(64)
    key_buf = bytearray(3 * LED_COUNT)
    buf[0:8] = bytes([AURA_ID, 0xBC, 0, 1, 1, 1, 0, 0x10])
    if init:
        out.append(direct_init(f))
    strix4 = f.multi_zone
    if not strix4:                                         # per key
        if keys:
            for i in range(LED_COUNT):
                if i in (168, 175):
                    continue
                key_buf[3 * i:3 * i + 3] = bytes(colors[i])
        else:
            zone_map = PACKET_ZONE_NUMPAD if f.strix_numpad else PACKET_ZONE
            for led, off in enumerate(PACKET_MAP):
                key_buf[3 * off:3 * off + 3] = bytes(colors[zone_map[led]])
        for i in range(0, KEY_SET, LEDS_PER_PACKET):
            remaining = KEY_SET - i
            if remaining < LEDS_PER_PACKET:
                buf[7] = remaining
            buf[6] = i
            n = 3 * buf[7]
            buf[9:9 + n] = key_buf[3 * i:3 * i + n]
            out.append(bytes(buf))
        if keys and g835:
            extra = bytes([AURA_ID, 0xBC, 0x02, 0x01, 0, 0, 0, 0, 0])
            extra += b"".join(bytes(key_buf[3 * i:3 * i + 3]) for i in G835_EXTRA_IDS)
            out.append(extra)
    buf[4], buf[5], buf[6], buf[7] = 0x04, 0x00, 0x00, 0x00
    if strix4:                                             # per zone
        zmap = PACKET_4ZONE_FLIPPED if f.strix_4zone_flipped else PACKET_4ZONE
        for led, zone in enumerate(zmap):
            key_buf[3 * led:3 * led + 3] = bytes(colors[zone])
        buf[9:9 + 3 * len(zmap)] = key_buf[:3 * len(zmap)]
        out.append(bytes(buf))
        return out
    n = 3 * (LED_COUNT - KEY_SET)
    buf[9:9 + n] = key_buf[3 * KEY_SET:3 * KEY_SET + n]
    out.append(bytes(buf))
    if not f.has_rear_strip:
        return out
    buf[4] = 0x05
    for i in range(0, REAR_COUNT, LEDS_PER_PACKET):
        leds = min(LEDS_PER_PACKET, REAR_COUNT - i)
        buf[6], buf[7] = i + 1, leds
        for k in range(leds):
            t = (i + k) / (REAR_COUNT - 1) * 3
            z = min(2, int(t))
            c = weighted_average(colors[z], colors[z + 1], t - z)
            buf[9 + 3 * k:12 + 3 * k] = bytes(c)
        buf[9 + 3 * leds:] = bytes(len(buf) - 9 - 3 * leds)
        out.append(bytes(buf))
    return out


def direct_lightbar(f: Family, colors: list[Color]) -> bytes:
    """Aura.ApplyDirectLightbar."""
    zmap = PACKET_4ZONE_FLIPPED if f.strix_4zone_flipped else PACKET_4ZONE
    buf = bytearray(64)
    buf[0:5] = bytes([AURA_ID, 0xBC, 0, 1, 0x04])
    for i, zone in enumerate(zmap):
        buf[9 + 3 * i:12 + 3 * i] = bytes(colors[zone])
    return bytes(buf)


def direct_single(color: Color, init: bool = False) -> list[bytes]:
    """Aura.ApplyDirect(Color) for single-zone HID keyboards: init 0x5D 0xBC 1, then 12-byte colour report."""
    out = [bytes([AURA_ID, 0xBC, 1])] if init else []
    buf = bytearray(12)
    buf[0:4] = bytes([AURA_ID, 0xBC, 1, 1])
    buf[9:12] = bytes(color)
    out.append(bytes(buf))
    return out


def direct_no_rgb(color: Color) -> list[bytes]:
    """IsNoDirectRGB models: static Aura message + SET as feature reports."""
    return [aura_message(STATIC, color, color, 0xEB), MESSAGE_SET]


# ------------------------------------------------------------------ TUF / ACPI keyboards (kernel kbd_rgb_mode)
def tuf_rgb_mode(mode: int, color: Color, speed_raw: int, save: bool = True) -> str:
    """AsusACPI.TUFKeyboardRGB through asus-wmi's kbd_rgb_mode: 'cmd mode r g b speed'.
    cmd 1 = 0xb4 (save, what upstream sends), 0 = 0xb3. Kernel speed 0/1/2 = 0xe1/0xeb/0xf5."""
    sp = {0xE1: 0, 0xEB: 1, 0xF5: 2}.get(speed_raw, 1)
    return f"{1 if save else 0} {mode} {color[0]} {color[1]} {color[2]} {sp}"


def tuf_rgb_state(awake: bool, boot: bool, sleep: bool, shutdown: bool, save: bool = True) -> str:
    """AsusACPI.TUFKeyboardPower through kbd_rgb_state: 'cmd boot awake sleep shutdown'."""
    return f"{1 if save else 0} {int(boot)} {int(awake)} {int(sleep)} {int(shutdown)}"


# ------------------------------------------------------------------ HSV (ColorUtils.HSV)
def to_hsv(rgb: Color) -> tuple[float, float, float]:
    r, g, b = (x / 255.0 for x in rgb)
    mn, mx = min(r, g, b), max(r, g, b)
    d = mx - mn
    s = d / mx if mx else 0.0
    if d == 0:
        h = 0.0
    else:
        if r == mx:
            h = (g - b) / d + (6 if g < b else 0)
        elif g == mx:
            h = 2 + (b - r) / d
        else:
            h = 4 + (r - g) / d
        h /= 6
    return h, s, mx


def from_hsv(h: float, s: float, v: float) -> Color:
    if s == 0:
        r = g = b = v
    else:
        hh = h * 6
        i = math.floor(hh)
        fr = hh - i
        p, q, t = v * (1 - s), v * (1 - s * fr), v * (1 - s * (1 - fr))
        m = i % 6
        r = (v, q, p, p, t, v)[m]
        g = (t, v, v, q, p, p)[m]
        b = (p, p, t, v, v, q)[m]
    return (round(r * 255), round(g * 255), round(b * 255))


def up_saturation(rgb: Color, inc: float = 0.2) -> Color:
    if rgb[0] == rgb[1] == rgb[2]:
        return rgb
    h, s, v = to_hsv(rgb)
    return from_hsv(h, min(s + inc, 1.0), v)


# ------------------------------------------------------------------ CustomRGB colours
def hex_color(s: str, default: Color) -> Color:
    try:
        s = s.lstrip("#")
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except (ValueError, IndexError, AttributeError):
        return default


def int_color(v, default: Color = (255, 255, 255)) -> Color:
    """AppConfig colour ints are ARGB (Color.ToArgb()); also accept [r,g,b] lists."""
    if isinstance(v, (list, tuple)) and len(v) == 3:
        return tuple(int(x) & 0xFF for x in v)  # type: ignore
    try:
        v = int(v)
    except (TypeError, ValueError):
        return default
    return ((v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF)


def to_argb(c: Color) -> int:
    """Color.ToArgb() as AppConfig stores it (signed 32-bit, alpha 0xFF)."""
    v = 0xFF000000 | (c[0] << 16) | (c[1] << 8) | c[2]
    return v - (1 << 32)


@dataclass
class HeatmapConfig:
    temp_freeze: int = 20
    temp_cold: int = 40
    temp_warm: int = 65
    temp_hot: int = 90
    color_freeze: Color = (0, 0, 255)
    color_cold: Color = (0, 128, 0)
    color_warm: Color = (255, 255, 0)
    color_hot: Color = (255, 0, 0)

    @classmethod
    def from_cfg(cls, cfg: dict) -> HeatmapConfig:
        d = cls()
        return cls(int(cfg.get("temp_freeze", 20)), int(cfg.get("temp_cold", 40)), int(cfg.get("temp_warm", 65)),
                   int(cfg.get("temp_hot", 90)), hex_color(cfg.get("color_freeze", "#0000FF"), d.color_freeze),
                   hex_color(cfg.get("color_cold", "#008000"), d.color_cold),
                   hex_color(cfg.get("color_warm", "#FFFF00"), d.color_warm),
                   hex_color(cfg.get("color_hot", "#FF0000"), d.color_hot))


def heatmap_color(cpu_temp: float, h: HeatmapConfig | None = None) -> Color:
    """CustomRGB.ApplyHeatmap."""
    h = h or HeatmapConfig()
    if cpu_temp < h.temp_cold:
        return weighted_average(h.color_freeze, h.color_cold, (cpu_temp - h.temp_freeze) / (h.temp_cold - h.temp_freeze))
    if cpu_temp < h.temp_warm:
        return weighted_average(h.color_cold, h.color_warm, (cpu_temp - h.temp_cold) / (h.temp_warm - h.temp_cold))
    if cpu_temp < h.temp_hot:
        return weighted_average(h.color_warm, h.color_hot, (cpu_temp - h.temp_warm) / (h.temp_hot - h.temp_warm))
    return h.color_hot


def battery_color(pct: float) -> Color:
    """CustomRGB.ApplyBattery: red below 20 %, red->yellow to 60 %, yellow->lime to 100 %."""
    low, mid, high = (255, 0, 0), (255, 255, 0), (0, 255, 0)
    if pct < 20:
        return low
    if pct < 60:
        return weighted_average(low, mid, (pct - 20) / 40)
    if pct < 100:
        return weighted_average(mid, high, (pct - 60) / 40)
    return high


def gpu_mode_color(gpu_mode: str, cfg: dict | None = None) -> Color:
    """CustomRGB.ApplyGPUColor: Ultimate red, Eco green, anything else (Standard/Optimized) yellow."""
    cfg = cfg or {}
    if gpu_mode == "ultimate":
        return hex_color(cfg.get("color_ultimate", "#FF0000"), (255, 0, 0))
    if gpu_mode == "eco":
        return hex_color(cfg.get("color_eco", "#008000"), (0, 128, 0))
    return hex_color(cfg.get("color_standard", "#FFFF00"), (255, 255, 0))


def gradient_colors(c1: Color, c2: Color, lamp_array: bool = False) -> list[Color]:
    """CustomRGB.ApplyGradient: 4 keyboard zones and the 4 lightbar zones from colour 2 to colour 1."""
    colors: list[Color] = [(0, 0, 0)] * AURA_ZONES
    for z in range(4):
        colors[z] = weighted_average(c2, c1, z / 3)
    order = [4, 5, 6, 7] if lamp_array else [7, 6, 4, 5]
    for i, z in enumerate(order):
        colors[z] = weighted_average(c2, c1, i / 3)
    return colors


ZONE_TEST = [(0xFF, 0, 0), (0xFF, 0x80, 0), (0xFF, 0xFF, 0), (0, 0xFF, 0), (0, 0xFF, 0xFF), (0, 0, 0xFF),
             (0xFF, 0, 0xFF), (0xFF, 0xFF, 0xFF)]


def dim(color: Color, brightness: int) -> Color:
    """Aura.ColorDim (Ally lower-brightness fix): level 1 -> 10 %, 2 -> 30 %."""
    k = {1: 0.1, 2: 0.3}.get(brightness, 1.0)
    return tuple(int(x * k) for x in color)  # type: ignore


# ------------------------------------------------------------------ audio (AudioLevels)
@dataclass
class AudioLevels:
    decay: float = 0.70                  # audio_decay / 100
    bands: int = 8
    bars: list[float] = field(default_factory=lambda: [0.0] * 8)
    scale: float = 1.0
    brightness: float = 0.0
    _maxes: list[float] = field(default_factory=list)
    _peak: float = 0.0
    _envelope: float = 0.0
    _hue: float = 0.0

    def reset(self):
        self._maxes.clear()
        self._envelope = self._hue = 0.0

    def update(self, mags: list[float]) -> bool:
        """AudioLevels.Update with 8 FFT magnitudes (the caller rate-limits to 50 ms like upstream)."""
        if len(mags) < self.bands:
            return False
        self._peak = 0.0
        for i in range(self.bands):
            self.bars[i] = math.sqrt(max(0.0, mags[i]) * 10000)
            self._peak = max(self._peak, self.bars[i])
        self._maxes.append(self._peak)
        if len(self._maxes) > 100:
            self._maxes.pop(0)
        self.scale = max(1.0, sorted(self._maxes, reverse=True)[len(self._maxes) // 10])
        self._envelope = max(self._envelope * self.decay, self._peak)
        b = min(1.0, self._envelope / self.scale)
        self.brightness = b * b * b
        return True

    def dominant_color(self, base: Color) -> Color:
        dominant, best = 1, self.bars[1]
        for i in range(2, self.bands):
            w = self.bars[i] * (1 + (i - 1) * 0.15)
            if w > best:
                best, dominant = w, i
        if self._peak > self.scale * 0.3:
            target = (to_hsv(base)[0] + (dominant - 1) / (self.bands - 2) * (2 / 3)) % 1.0
            self._hue = self._hue * 0.6 + target * 0.4
        return from_hsv(self._hue, 1.0, self.brightness)

    def pulse_color(self, base: Color) -> Color:
        return tuple(int(x * self.brightness) & 0xFF for x in base)  # type: ignore

    def spectrum_zones(self, base: Color) -> list[Color]:
        """OnAudioSpectrum on 8-zone keyboards."""
        base_hue = to_hsv(base)[0]
        out = []
        for i in range(AURA_ZONES):
            hue = (base_hue + i / (AURA_ZONES - 1) * (2 / 3)) % 1.0
            r = min(1.0, self.bars[i] / self.scale)
            out.append(from_hsv(hue, 1.0, r * r * r))
        return out


def fft_bars(spectrum: list[float], rate: int, bands: int = 8, band_hz: float = 750.0) -> list[float]:
    """Upstream feeds AudioLevels the first 8 FFT bins of a 1 ms window (~750 Hz each at 48 kHz).
    Rebin our finer spectrum into the same 8 x 750 Hz bands (mean magnitude per band)."""
    if not spectrum:
        return [0.0] * bands
    bin_hz = rate / 2 / len(spectrum)
    out = []
    for i in range(bands):
        a = int(i * band_hz / bin_hz)
        b = max(a + 1, int((i + 1) * band_hz / bin_hz))
        seg = spectrum[a:b] or [0.0]
        out.append(sum(seg) / len(seg))
    return out


# ------------------------------------------------------------------ brightness levels
BACKLIGHT_NAMES = ["Off", "Low", "Medium", "High"]     # Strings.BacklightOff/Low/Mid/Max


def step_brightness(current: int, delta: int, maximum: int = 3) -> int:
    """InputDispatcher.SetBacklight: delta > max cycles, else clamps."""
    if delta > maximum:
        return (current + 1) % (maximum + 1)
    return max(0, min(maximum, current + delta))
