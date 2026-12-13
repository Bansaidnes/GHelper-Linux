"""Settings in ~/.config/ghelper-linux/config.json (G-Helper-style keys where they apply)."""
from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path

PATH = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "ghelper-linux" / "config.json"

DEFAULTS = {
    "gpu_auto": False,            # Optimized: Eco on battery, Standard on AC
    "gpu_stop_apps": True,        # Eco stops the apps holding the dGPU without asking (toggle in Extra)
    "screen_auto": False,         # Auto refresh: 60 Hz on battery, max on AC
    "fan_rpm": False,             # header shows RPM instead of %
    "game_mode": False,           # Extra: switch mode while a game runs (off unless the user turns it on)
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


_SAVE_LOCK = threading.Lock()


def save(cfg: dict):
    """Atomic, and safe from several threads (GUI, mode sequence, update checker, GPU switch): one writer at a
    time, each through its own temp file."""
    with _SAVE_LOCK:
        PATH.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(5):
            try:            # Python < 3.14 encodes indent= in pure Python, walking cfg lazily: another thread
                text = json.dumps(cfg, indent=2)        # changing it meanwhile raises RuntimeError
                break
            except RuntimeError:
                if attempt == 4:
                    raise
        fd, tmp = tempfile.mkstemp(prefix=".config-", suffix=".tmp", dir=PATH.parent)
        try:
            with os.fdopen(fd, "w") as f:
                f.write(text)
            os.replace(tmp, PATH)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise


def mode_cfg(cfg: dict, mode: str) -> dict:
    return cfg.setdefault("modes", {}).setdefault(mode, {"auto_apply_power": False, "limits": {},
                                                         "gpu_core": 0, "gpu_memory": 0, "auto_apply_gpu": False})
