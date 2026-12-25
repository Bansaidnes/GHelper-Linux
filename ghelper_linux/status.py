"""`ghelper-linux --status [--json]`: the current state for status bars (waybar, polybar) and scripts. Read here,
in the CLI process, so it works whether or not the tray app is running; nothing is changed."""
from __future__ import annotations

import json


def collect(ctl=None) -> dict:
    from . import __version__
    from .backend import gfx
    from .backend.sensors import GpuReading, Sensors, on_battery
    if ctl is None:
        from .controller import Controller
        ctl = Controller()
    out: dict = {"version": __version__, "model": ctl.model.name}

    def get(key, fn):
        try:
            out[key] = fn()
        except Exception:  # noqa: BLE001 - a part this laptop or session doesn't have stays out
            out[key] = None
    get("mode", ctl.mode)
    out["mode_name"] = ctl.mode_name(out["mode"]) if out["mode"] else None
    get("gpu_mode", lambda: gfx.mode() if gfx.available()[0] else None)
    get("charge_limit", ctl.platform.charge_limit)

    def refresh():
        from .backend import display
        return display.refresh_rate() if display.available()[0] else None
    get("refresh_hz", refresh)
    try:
        # on battery without the GPU: a status bar that polls this every few seconds would keep it from sleeping
        s = Sensors().read(GpuReading()) if on_battery() else Sensors().read()
        out.update(cpu_temp=s.cpu_temp, gpu_temp=s.gpu_temp, cpu_fan_rpm=s.cpu_fan_rpm, gpu_fan_rpm=s.gpu_fan_rpm,
                   mid_fan_rpm=s.mid_fan_rpm, battery_pct=s.battery_pct, battery_w=s.battery_w,
                   on_battery=s.on_battery)
    except Exception:  # noqa: BLE001
        pass
    return out


def text(st: dict) -> str:
    """Human-readable, one fact per line; parts that aren't there are left out."""
    rows = [("G-Helper Linux", st.get("version")), ("Model", st.get("model")), ("Mode", st.get("mode_name")),
            ("GPU mode", (st.get("gpu_mode") or "").capitalize() or None),
            ("Charge limit", f"{st['charge_limit']}%" if st.get("charge_limit") else None),
            ("Refresh rate", f"{st['refresh_hz']} Hz" if st.get("refresh_hz") else None),
            ("CPU", f"{st['cpu_temp']}°C" if st.get("cpu_temp") is not None else None),
            ("GPU", f"{st['gpu_temp']}°C" if st.get("gpu_temp") is not None else None),
            ("CPU fan", f"{st['cpu_fan_rpm']} RPM" if st.get("cpu_fan_rpm") is not None else None),
            ("GPU fan", f"{st['gpu_fan_rpm']} RPM" if st.get("gpu_fan_rpm") is not None else None),
            ("Battery", (f"{st['battery_pct']}%" + (f", {st['battery_w']:+.1f} W" if st.get("battery_w") else "")
                         + (" (on battery)" if st.get("on_battery") else ""))
             if st.get("battery_pct") is not None else None)]
    return "\n".join(f"{k}: {v}" for k, v in rows if v is not None) + "\n"


def render(as_json: bool, ctl=None) -> str:
    st = collect(ctl)
    return json.dumps(st) + "\n" if as_json else text(st)
