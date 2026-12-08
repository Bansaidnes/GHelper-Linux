"""Built-in screen refresh rate via kscreen-doctor (KDE Wayland). Overdrive is in asusd (panel_overdrive)."""
from __future__ import annotations

import re
import subprocess


class DisplayError(RuntimeError):
    pass


def _doctor(*args) -> str:
    try:
        r = subprocess.run(["kscreen-doctor", *args], capture_output=True, text=True, timeout=10)
    except FileNotFoundError as e:
        raise DisplayError("kscreen-doctor not found (KDE only)") from e
    if r.returncode:
        raise DisplayError(r.stderr.strip() or "kscreen-doctor failed")
    return re.sub(r"\x1b\[[0-9;]*m", "", r.stdout)


def internal() -> dict | None:
    """{'name','width','height','current','rates'} for the laptop panel (eDP)."""
    out = _doctor("-o")
    for block in out.split("Output:")[1:]:
        head = block.split()
        name = head[1] if len(head) > 1 else ""
        if not name.startswith("eDP"):
            continue
        modes = re.findall(r"(\d+):(\d+)x(\d+)@([\d.]+)(\*?)(!?)", block)
        cur = next((m for m in modes if m[4] == "*"), modes[0] if modes else None)
        if not cur:
            return None
        w, h = cur[1], cur[2]
        rates = sorted({round(float(m[3])) for m in modes if m[1] == w and m[2] == h})
        return {"name": name, "width": int(w), "height": int(h), "current": round(float(cur[3])), "rates": rates}
    return None


def available() -> tuple[bool, str]:
    try:
        return (internal() is not None, "No built-in display found")
    except DisplayError as e:
        return False, str(e)


def set_rate(hz: int):
    d = internal()
    if not d:
        raise DisplayError("No built-in display found")
    best = min(d["rates"], key=lambda r: abs(r - hz))
    _doctor(f"output.{d['name']}.mode.{d['width']}x{d['height']}@{best}")
