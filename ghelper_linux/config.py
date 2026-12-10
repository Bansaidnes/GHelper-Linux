"""Settings in ~/.config/ghelper-linux/config.json (G-Helper-style keys where they apply)."""
from __future__ import annotations

import json
import os
from pathlib import Path

PATH = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "ghelper-linux" / "config.json"

DEFAULTS = {
    "gpu_auto": False,            # Optimized: Eco on battery, Standard on AC
    "gpu_stop_apps": True,        # Eco stops the apps holding the dGPU without asking (toggle in Extra)
    "screen_auto": False,         # Auto refresh: 60 Hz on battery, max on AC
    "fan_rpm": False,             # header shows RPM instead of %
    "startup": True,
    "kbd_brightness_ac": 3,
    "kbd_brightness_battery": 1,
    # per mode ("silent"/"balanced"/"turbo"): {"auto_apply_power": bool, "limits": {key: value},
    #   "gpu_core": int, "gpu_memory": int, "auto_apply_gpu": bool}
    "modes": {},
}


def load() -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    try:
        cfg.update(json.loads(PATH.read_text()))
    except (OSError, ValueError):
        pass
    return cfg


def save(cfg: dict):
    PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2))
    tmp.replace(PATH)


def mode_cfg(cfg: dict, mode: str) -> dict:
    return cfg.setdefault("modes", {}).setdefault(mode, {"auto_apply_power": False, "limits": {},
                                                         "gpu_core": 0, "gpu_memory": 0, "auto_apply_gpu": False})
