"""Quick actions shared by hotkeys, the tray and the CLI (no Qt)."""
from __future__ import annotations

from . import osd
from .backend import asusd, display
from .backend.sensors import Sensors


def _on_battery() -> bool:
    return Sensors().read().on_battery


def run(ctl, action: str):
    if action == "mode":
        ctl.cycle_mode(notify=osd.show)
    elif action == "aura":
        if not ctl.aura.path:
            raise asusd.AsusdError("No Aura keyboard")
        modes = ctl.aura.supported_modes()
        st = ctl.aura.state()
        nxt = modes[(modes.index(st.mode) + 1) % len(modes)] if st.mode in modes else modes[0]
        ctl.aura.set(nxt, st.colour1, st.colour2, st.speed, st.direction)
        osd.show(asusd.AURA_MODES.get(nxt, str(nxt)), "input-keyboard")
    elif action == "screen":
        d = display.internal()
        if d:
            which = "low" if d["current"] == max(d["rates"]) else "high"
            ctl.set_refresh(which, _on_battery())
            osd.show(f"{min(d['rates']) if which == 'low' else max(d['rates'])}Hz", "video-display")
    elif action == "gpu":
        target = "standard" if ctl.gpu_mode() == "eco" else "eco"
        act = ctl.set_gpu_mode(target, _on_battery())
        osd.show(f"GPU {target.capitalize()}" + (f": {act} to finish" if act in ("logout", "reboot") else ""),
                 "video-display")
    elif action in ("kbd_up", "kbd_down"):
        b = ctl.aura.brightness() + (1 if action == "kbd_up" else -1)
        b = max(0, min(3, b))
        ctl.aura.set_brightness(b)
        osd.show(f"Keyboard: {['Off', 'Low', 'Medium', 'High'][b]}", "input-keyboard")
    elif action == "kbd_idle":
        ctl.kbd_idle()
    elif action == "kbd_wake":
        ctl.kbd_wake()
    else:
        raise ValueError(f"unknown action {action}")


def run_ops(ctl, ops: list) -> list[str]:
    """CLI operations [(kind, value)], run in the tray app when it is running (so its config stays current)."""
    out = []
    for kind, val in ops:
        if kind == "mode":
            if val in ("next", "prev"):
                ctl.cycle_mode(reverse=val == "prev", notify=osd.show)
            else:
                from .backend import power
                if not power.exists(ctl.cfg, val):
                    raise ValueError(f"unknown mode {val!r} (have: {', '.join(ctl.modes())})")
                ctl.set_mode(val, notify=osd.show)
        elif kind == "gpu":
            act = ctl.set_gpu_mode(val, _on_battery())
            osd.show(f"GPU {val.capitalize()}" + (f": {act} to finish" if act in ("logout", "reboot") else ""),
                     "video-display")
            out.append(f"GPU {val}: {act}")
        elif kind == "refresh":
            if val == "toggle":
                run(ctl, "screen")
            else:
                ctl.set_refresh(val, _on_battery())
        elif kind == "kbd":
            run(ctl, f"kbd_{val}")
    return out
