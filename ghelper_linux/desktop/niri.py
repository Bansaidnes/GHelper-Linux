"""Niri compositor (Smithay-based): `niri msg --json outputs` and `niri msg output`."""
from __future__ import annotations

import json

from ..backend.display import DisplayError
from .base import Desktop, pick_panel, run


def parse_niri_outputs(text: str, hint: str | None = None) -> dict | None:
    """Panel info from `niri msg --json outputs` (refresh_rate is in millihertz)."""
    try:
        outs = json.loads(text)
    except ValueError as e:
        raise DisplayError(f"niri: bad JSON: {e}") from e
    if not isinstance(outs, dict):
        raise DisplayError("niri: expected JSON object from outputs")
    by_name = {k: v for k, v in outs.items() if isinstance(v, dict)}
    name = pick_panel(list(by_name), hint)
    if not name:
        return None
    o = by_name[name]
    modes = o.get("modes") or []
    idx = o.get("current_mode")
    if idx is None or not isinstance(idx, int) or not (0 <= idx < len(modes)):
        return None
    cur = modes[idx]
    w, h = int(cur["width"]), int(cur["height"])
    parsed = [(int(m["width"]), int(m["height"]), float(m["refresh_rate"]) / 1000.0)
              for m in modes if isinstance(m, dict) and "refresh_rate" in m]
    rates = sorted({round(r) for mw, mh, r in parsed if (mw, mh) == (w, h)})
    return {"name": name, "width": w, "height": h, "current": round(float(cur["refresh_rate"]) / 1000.0),
            "rates": rates, "modes": parsed}


class Niri(Desktop):
    name = "niri"

    def _panel_info(self) -> dict | None:
        return parse_niri_outputs(run(["niri", "msg", "--json", "outputs"]), self.panel())

    def _apply_rate(self, info: dict, hz: int):
        w, h = info["width"], info["height"]
        exact = [r for mw, mh, r in info.get("modes", []) if (mw, mh) == (w, h) and round(r) == hz]
        rate = min(exact, key=lambda r: abs(r - hz)) if exact else float(hz)
        run(["niri", "msg", "output", info["name"], "mode", f"{w}x{h}@{rate:.3f}"])

    def set_output_enabled(self, name: str, on: bool):
        run(["niri", "msg", "output", name, "on" if on else "off"])
