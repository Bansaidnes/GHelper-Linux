"""Command-line operations that change the machine, shared by `ghelper-linux --mode ...` (run here when no tray
app is running) and the tray app's IPC (it runs them so its config stays current). Upstream's CLI is the `charge`
argument of Program.Main (apply the saved charge limit at boot); the rest are the actions of the hotkeys and tray.

Kinds: mode, gpu, refresh, kbd (actions.run_ops), plus charge, aura, overlay, speakers."""
from __future__ import annotations

from . import actions, osd

OWN = ("charge", "charge_full", "aura", "overlay", "import_windows", "speakers")


def charge_limit(ctl, value) -> str:
    """`--charge N` sets and stores a limit; `--charge` alone re-applies the saved one (upstream `Charge()`, run at
    boot by a scheduled task: here by the systemd user unit in packaging/)."""
    if value in (None, "", "saved"):
        value = ctl.cfg.get("charge_limit")
        if not value or not 40 <= int(value) < 100:
            return "charge limit: nothing to apply"
        ctl.platform.set_charge_limit(ctl.model.snap_charge_limit(int(value)))
        return f"charge limit: {ctl.model.snap_charge_limit(int(value))}%"
    pct = int(value)
    if not 40 <= pct <= 100:
        raise ValueError("charge limit must be between 40 and 100")
    return f"charge limit: {ctl.set_charge_limit(pct)}%"


def run_ops(ctl, ops: list, overlay=None) -> list[str]:
    out: list[str] = []
    rest = []
    for kind, val in ops:
        if kind not in OWN:
            rest.append((kind, val))
            continue
        if kind == "import_windows":
            from .backend import winconfig
            added = winconfig.import_file(ctl.cfg, val)
            ctl.save()
            out.append("imported modes: " + ", ".join(added) if added else "no new custom modes to import")
        elif kind == "charge":
            out.append(charge_limit(ctl, val))
        elif kind == "charge_full":
            from .backend.battery import FullCharge
            fc = FullCharge(ctl)
            fc.toggle()
            out.append("full charge once: " + ("on (back to the limit when full, while the app runs)" if fc.on else "off"))
        elif kind == "aura":
            if val not in ("next", "prev"):
                raise ValueError("--aura takes next or prev")
            out.append(actions.cycle_aura(ctl, 1 if val == "next" else -1))
        elif kind == "speakers":
            from .backend import speakers
            spk = speakers.bind(ctl)
            st = spk.status(firmware=False)
            if not st.supported:
                raise ValueError(f"speaker fix: {st.reason}")
            out.append(speakers.set_mode(ctl, spk, val))
        elif kind == "overlay":
            if overlay is None:
                from .overlay import controller
                overlay = controller(ctl)
            want = {"on": True, "off": False}.get(val)
            if want is None and val != "toggle":
                raise ValueError("--overlay takes on, off or toggle")
            if want is None or want != overlay.enabled:
                from PySide6.QtCore import QCoreApplication
                if QCoreApplication.instance() is None:     # the app isn't running: it shows from its next start
                    ctl.cfg["overlay"] = int(not overlay.enabled)
                    ctl.save()
                else:
                    overlay.toggle()
            out.append("overlay " + ("on" if overlay.enabled else "off"))
    if rest:
        out += actions.run_ops(ctl, rest)
    osd_text = [o for o in out if o.startswith("overlay")]
    if osd_text:
        osd.show(osd_text[-1].capitalize(), "video-display")
    return out
