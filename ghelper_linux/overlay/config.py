"""Hardware overlay settings: upstream's AppConfig keys (app/Overlay/HardwareOverlay.cs, OverlayConfig.cs).

Pure functions on the config dict, no Qt, so the defaults can be tested."""
from __future__ import annotations

DEFAULT, LIGHT, FULL, COMPLETE = 0, 1, 2, 3          # OverlayMode (button order in the config window is different)
MODE_NAMES = {LIGHT: "Light", DEFAULT: "Default", FULL: "Full", COMPLETE: "Complete"}
MIN_SCALE, MAX_SCALE, SCALE_STEP = 35, 300, 10
DEFAULT_GPU, DEFAULT_CPU = "00FF50", "3CDCFF"          # Color.FromArgb(0, 255, 80) / (60, 220, 255)
BLOCKS = ("overlay_show_fps", "overlay_show_temp", "overlay_show_fans", "overlay_show_chart", "overlay_show_power",
          "overlay_show_usage", "overlay_show_clocks", "overlay_show_ram", "overlay_names", "overlay_inline")


def _get(cfg: dict, key: str, default: int) -> int:
    try:
        return int(cfg.get(key, default))
    except (TypeError, ValueError):
        return default


def is_overlay(cfg: dict) -> bool:
    return bool(_get(cfg, "overlay", 0))


def is_game_only(cfg: dict) -> bool:
    return bool(_get(cfg, "overlay_game_only", 0))


def mode(cfg: dict) -> int:
    return max(0, min(3, _get(cfg, "overlay_mode", 0)))


def scale_percent(cfg: dict) -> int:
    return max(MIN_SCALE, min(MAX_SCALE, _get(cfg, "overlay_scale_percent", 100)))


def alpha(cfg: dict) -> int:
    return max(0, min(255, _get(cfg, "overlay_alpha", 128)))


def mode_key(key: str, mode_: int) -> str:
    return f"{key}_{mode_}"


def block_shown(cfg: dict, key: str, mode_: int) -> bool:
    """HardwareOverlay.BlockShown: per-mode switch with the mode's default."""
    if key in ("overlay_show_fans", "overlay_show_chart"):
        default = mode_ != LIGHT
    elif key == "overlay_show_usage":
        default = mode_ in (FULL, COMPLETE)
    elif key in ("overlay_show_ram", "overlay_show_clocks"):
        default = mode_ == COMPLETE
    elif key in ("overlay_names", "overlay_inline"):
        default = False
    else:
        default = True
    return _get(cfg, mode_key(key, mode_), 1 if default else 0) != 0


def battery_state(cfg: dict, mode_: int) -> int:
    """-1 only on battery, 0 off, 1 always."""
    return _get(cfg, mode_key("overlay_show_battery", mode_), 0 if mode_ == LIGHT else -1)


def color(cfg: dict, key: str, default: str) -> tuple[int, int, int]:
    h = str(cfg.get(key) or default).lstrip("#")
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        h = default
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def next_mode(m: int) -> int:
    """Click on the overlay: Light -> Default -> Full -> Complete -> Light."""
    return {LIGHT: DEFAULT, DEFAULT: FULL, FULL: COMPLETE}.get(m, LIGHT)


def reset(cfg: dict):
    """OverlayConfig.ButtonReset_Click."""
    for m in range(4):
        for key in (*BLOCKS, "overlay_show_battery"):
            cfg.pop(mode_key(key, m), None)
    for key in ("overlay_scale_percent", "overlay_alpha", "overlay_color_cpu", "overlay_color_gpu"):
        cfg.pop(key, None)


def short_gpu_name(full: str | None) -> str:
    """"NVIDIA GeForce RTX 4070 Laptop GPU" -> "RTX 4070", "AMD Radeon RX 6850M XT" -> "RX 6850M"."""
    if not full:
        return ""
    low = full.lower()
    for tag in ("RTX", "GTX", "RX", "Arc"):
        i = low.find(tag.lower())
        if i < 0:
            continue
        p = full[i:].split()
        s = f"{p[0]} {p[1]}" if len(p) >= 2 else p[0]
        if len(p) >= 3 and p[2] == "Ti":
            s += " Ti"
        return s
    return full


def short_cpu_name(name: str) -> str:
    """"...Core(TM) i9-13980HX" -> "i9-13980HX", "...Core(TM) Ultra 9 285H" -> "Ultra 285H"."""
    import re
    if not name:
        return ""
    m = re.search(r"i[3579]-\w+", name)
    if m:
        return m.group(0)
    m = re.search(r"Ultra\s+\d+\s+(\w*\d\w*)", name)
    if m:
        return "Ultra " + m.group(1)
    if "ryzen" in name.lower():
        m = re.search(r"(?:[A-Z]{2,}\s+)?\d{3,}\w*", name)
        return "Ryzen " + m.group(0) if m else "Ryzen"
    parts = name.split()
    return parts[0] if parts else ""
