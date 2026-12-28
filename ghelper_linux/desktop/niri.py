"""Niri compositor (Smithay-based): `niri msg --json outputs`, `niri msg output`, and
`zwlr_gamma_control_manager_v1` color temperature via `gamma-helper/ghelper-gamma`."""
from __future__ import annotations

import atexit
import json
import os
import selectors
import subprocess
import threading
from pathlib import Path

from ..backend import color, edid
from ..backend.display import DisplayError
from .base import Desktop, pick_panel, run

GAMMA_CANDIDATES = [Path.home() / ".local/lib/ghelper-linux/ghelper-gamma",
                    Path("/usr/lib/ghelper-linux/ghelper-gamma"),
                    Path(__file__).resolve().parent.parent.parent / "gamma-helper/ghelper-gamma"]


def gamma_helper() -> Path | None:
    return next((p for p in GAMMA_CANDIDATES if p.is_file() and os.access(p, os.X_OK)), None)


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

    def __init__(self):
        super().__init__()
        self._gamma_lock = threading.Lock()
        self._gamma_proc: subprocess.Popen | None = None
        atexit.register(self._stop_gamma)

    def _panel_info(self) -> dict | None:
        return parse_niri_outputs(run(["niri", "msg", "--json", "outputs"]), self.panel())

    def _apply_rate(self, info: dict, hz: int):
        w, h = info["width"], info["height"]
        exact = [r for mw, mh, r in info.get("modes", []) if (mw, mh) == (w, h) and round(r) == hz]
        rate = min(exact, key=lambda r: abs(r - hz)) if exact else float(hz)
        run(["niri", "msg", "output", info["name"], "mode", f"{w}x{h}@{rate:.3f}"])

    def set_output_enabled(self, name: str, on: bool):
        run(["niri", "msg", "output", name, "on" if on else "off"])

    # ---- color temperature / Eyecare via zwlr_gamma_control_manager_v1
    def night_light_supported(self) -> bool:
        return bool(os.environ.get("WAYLAND_DISPLAY")) and gamma_helper() is not None

    def color_temp_supported(self) -> bool:
        return self.night_light_supported()

    @staticmethod
    def _end(proc: subprocess.Popen) -> str:
        """Stop a helper, whatever state it is in, and return what it wrote to stderr."""
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=1)
        err = ""
        if proc.stderr and not proc.stderr.closed:
            err = proc.stderr.read().strip()            # only now: while the helper runs, this waits for it
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            if pipe:
                pipe.close()
        return err

    def _stop_gamma(self):
        proc, self._gamma_proc = self._gamma_proc, None
        if proc is not None:
            self._end(proc)

    def _panel_primaries(self, panel_name: str) -> color.Primaries:
        try:
            e = edid.read_panel(panel_name)
            if e and e.has_chromaticity:
                return color.from_edid(e)
        except Exception:
            pass
        return color.SRGB

    def set_night_light(self, kelvin: int | None, restore: dict | None = None) -> dict | None:
        with self._gamma_lock:
            self._stop_gamma()
            if kelvin is None:
                return None
            exe = gamma_helper()
            if not exe:
                raise DisplayError("ghelper-gamma helper not found")
            panel_name = self.panel()
            if not panel_name:
                info = self._panel_info()
                panel_name = info["name"] if info else None
            if not panel_name:
                raise DisplayError("No built-in display found")
            r, g, b = color.temperature_gains(self._panel_primaries(panel_name), float(kelvin))
            try:
                # its stdin is never written to: it closes when this app dies, however that happens, and the helper
                # then exits instead of keeping the panel's gamma control from the next start
                proc = subprocess.Popen([str(exe), panel_name, f"{r:.6f}", f"{g:.6f}", f"{b:.6f}"],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                        text=True)
            except OSError as e:
                raise DisplayError(f"ghelper-gamma: {e}") from e
            # Wait briefly for "ok" so failures (e.g. another gamma controller active) surface cleanly.
            sel = selectors.DefaultSelector()
            sel.register(proc.stdout, selectors.EVENT_READ)
            try:
                ready = sel.select(timeout=2.0)
                line = proc.stdout.readline().strip() if ready else ""
            finally:
                sel.close()
            if line != "ok":
                raise DisplayError(self._end(proc) or "ghelper-gamma failed to apply color temperature")
            proc.stdout.close()
            proc.stderr.close()
            self._gamma_proc = proc
            return None
