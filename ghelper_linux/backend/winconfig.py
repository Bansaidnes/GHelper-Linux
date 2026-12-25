"""Import custom performance modes from Windows G-Helper's config.json
(%APPDATA%\\GHelper\\config.json, written by app/AppConfig.cs).

Upstream keeps every per-mode setting as a flat key with the mode number as suffix ("limit_total_3",
"fan_profile_cpu_3", "mode_name_3", ...). Modes 0/1/2 are Balanced/Turbo/Silent; 3..19 are custom modes with
mode_base_N and mode_name_N. Only custom modes are imported: the three built-in modes keep whatever is already
set up here. An imported mode never replaces an existing custom mode with the same name.
"""
from __future__ import annotations

import json

from . import power

UPSTREAM_BASE = {0: "balanced", 1: "turbo", 2: "silent"}   # AsusACPI.PerformanceBalanced/Turbo/Silent
FAN_KEYS = {"fan_profile_cpu": "fan_cpu", "fan_profile_gpu": "fan_gpu", "fan_profile_mid": "fan_mid"}
INT_KEYS = {"gpu_core": "gpu_core", "gpu_memory": "gpu_memory", "gpu_clock_limit": "gpu_clock_limit"}
FLAG_KEYS = {"auto_apply": "auto_apply", "auto_apply_power": "auto_apply_power"}


class WinConfigError(ValueError):
    pass


def parse_curve(text) -> list[int] | None:
    """'14-3F-44-...' (16 hex bytes: 8 temperatures, then 8 fan percentages) -> list of 16 ints."""
    try:
        curve = [int(b, 16) for b in str(text).split("-")]
    except ValueError:
        return None
    return curve if power.valid_curve(curve) else None


def custom_modes(win: dict) -> dict[int, dict]:
    """{upstream mode number: our mode settings} for every custom mode in a Windows config."""
    out = {}
    for n in range(3, power.MAX_MODES):
        if f"mode_name_{n}" not in win and f"mode_base_{n}" not in win:
            continue
        try:
            base = UPSTREAM_BASE.get(int(win.get(f"mode_base_{n}", 0)), "balanced")
        except (TypeError, ValueError):
            base = "balanced"
        m: dict = {"base": base, "name": str(win.get(f"mode_name_{n}") or f"Custom {n - 2}")}
        for up, ours in FAN_KEYS.items():
            curve = parse_curve(win.get(f"{up}_{n}"))
            if curve:
                m[ours] = curve
        limits = {}
        for spec in power.LIMITS:
            v = win.get(f"{spec.upstream}_{n}")
            if isinstance(v, (int, float)) and v > 0:
                limits[spec.key] = int(v)
        gpu = win.get(f"gpu_power_{n}")
        if isinstance(gpu, (int, float)) and gpu >= 0:
            limits["nv_tgp_raw"] = int(gpu)     # the same unit as Windows: used where the app writes it directly
        if limits:
            m["limits"] = limits
        for up, ours in INT_KEYS.items():
            v = win.get(f"{up}_{n}")
            if isinstance(v, (int, float)):
                m[ours] = int(v)
        for up, ours in FLAG_KEYS.items():
            if f"{up}_{n}" in win:
                m[ours] = bool(win[f"{up}_{n}"])
        out[n] = m
    return out


def import_file(cfg: dict, path: str) -> list[str]:
    """Add the Windows config's custom modes to cfg; returns the names that were added."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            win = json.load(f)
    except (OSError, ValueError) as e:
        raise WinConfigError(f"Can't read {path}: {e}") from e
    if not isinstance(win, dict):
        raise WinConfigError(f"{path} is not a G-Helper config")
    modes = cfg.setdefault("modes", {})
    have = {power.name(cfg, m) for m in power.ids(cfg)}
    added = []
    for m in custom_modes(win).values():
        if m["name"] in have:
            continue
        slot = next((power.custom_id(i) for i in range(3, power.MAX_MODES)
                     if not power.exists(cfg, power.custom_id(i))), None)
        if slot is None:
            break
        modes[slot] = m
        have.add(m["name"])
        added.append(m["name"])
    return added
