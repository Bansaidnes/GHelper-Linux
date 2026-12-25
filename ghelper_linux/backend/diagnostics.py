"""A bug-report text: what G-Helper Linux sees on this laptop, as Markdown to paste into a GitHub issue.

Read-only, nothing is sent anywhere: the user copies it. The host name, user name and home folder are replaced
by placeholders, and no serial numbers are read (the root-only DMI serial isn't asked for)."""
from __future__ import annotations

import getpass
import os
import platform
import re
import socket

from .. import __version__, sysfs
from . import xgm_report as R

ISSUES = "https://github.com/Bansaidnes/GHelper-Linux/issues/new"
USER_UNITS = ("ghelper-linux-speakers", "ghelper-linux-speakers-filter")


def _gpu() -> list[str]:
    from . import gfx
    try:
        b = gfx.backend() or "none"
        return [f"backend {b}", f"mode {gfx.mode()}", f"modes {', '.join(gfx.supported())}",
                f"pending {gfx.pending_action()}"]
    except Exception as e:  # noqa: BLE001
        return [f"(GPU modes: {e})"]


def _audio() -> list[str]:
    rows = [r.strip() for r in R._run("env", "LC_ALL=C", "pactl", "list", "cards").splitlines()
            if r.strip().startswith(("Name:", "Active Profile:"))]
    for u in USER_UNITS:
        rows.append(f"{u}: {R._run('systemctl', '--user', 'is-active', u).strip() or '-'}")
    return rows or ["(pactl not available)"]


def _conflicts(cfg: dict) -> list[str]:
    from . import conflicts
    try:
        return [c.text for c in conflicts.find(cfg.get("charge_limit"))] or ["none found"]
    except Exception as e:  # noqa: BLE001
        return [f"(check failed: {e})"]


def _app_log() -> list[str]:
    from .. import applog
    if rows := applog.tail():
        return rows
    text = R._run("journalctl", "--user", "-b", "-q", "--no-pager", "-o", "short-monotonic", "--grep",
                  "ghelper", timeout=20)
    return text.splitlines()[-60:] or ["(nothing in the user journal)"]


def _headsets() -> list[str]:
    """ASUS headsets: every hidraw node of a ported model, and what the app made of it."""
    rows = []
    try:
        from .. import hid
        from .peripherals import HEADSETS, peripherals
        from .peripherals.headset import descriptor_hex
        for d in hid.find_all(hid.ASUS_VID, list(HEADSETS)):
            rows.append(f"{d.node} {d.pid:04x} {d.name!r} interface {d.interface or '?'} "
                        f"output {sorted(f'{k:#04x}:{v}' for k, v in d.reports.output.items())} "
                        f"input {sorted(f'{k:#04x}:{v}' for k, v in d.reports.input.items())}")
            rows.append(f"  descriptor {descriptor_hex(d)}")
        for h in peripherals().headset_snapshot():
            rows += h.diagnostics()
    except Exception as e:  # noqa: BLE001
        rows.append(f"(headsets: {e})")
    return rows


def redact(text: str) -> str:
    home = os.path.expanduser("~")
    try:
        user = getpass.getuser()
    except Exception:  # noqa: BLE001
        user = ""
    host = socket.gethostname()
    if home and home != "/":
        text = text.replace(home, "~")
    for word, mask in ((host, "<host>"), (user, "<user>")):
        if word and len(word) > 2:
            text = re.sub(rf"\b{re.escape(word)}\b", mask, text)
    return text


def build(cfg: dict | None = None) -> str:
    cfg = cfg or {}
    model = f"{R._read('/sys/class/dmi/id/product_name')} (BIOS {R._read('/sys/class/dmi/id/bios_version')})"
    from .updates import tool_version
    sections = [
        ("System", [f"G-Helper Linux {__version__}", f"kernel {platform.release()}", f"model {model}",
                    f"asusctl {tool_version('asusctl') or '-'}", f"cardwire {tool_version('cardwire') or '-'}",
                    f"session {os.environ.get('XDG_CURRENT_DESKTOP', '-')} / "
                    f"{os.environ.get('XDG_SESSION_TYPE', '-')}"]),
        ("GPU modes", _gpu()),
        ("Firmware switches", R._attrs()),
        ("PCI GPUs", R._pci()),
        ("dGPU power", _dgpu_power()),
        ("Firmware attributes and power profiles", _armoury_all()),
        ("Services", R._services()),
        ("Audio", _audio()),
        *([("ASUS headsets", rows)] if (rows := _headsets()) else []),
        ("Conflicting tools", _conflicts(cfg)),
        ("G-Helper Linux log", _app_log()),
        ("Kernel (this boot)", R._journal("-k", "--grep", R.KERNEL_GREP, lines=40)),
    ]
    out = ["### G-Helper Linux diagnostics", ""]
    for title, rows in sections:
        out += [f"**{title}**", "```", *rows, "```", ""]
    return redact("\n".join(out).rstrip() + "\n")


def _armoury_all() -> list[str]:
    """Every asus-armoury attribute with its value and range, and the kernel's platform profiles: new kernels add
    attributes (CPU cores, power limits) that a report then shows without access to the laptop."""
    rows = []
    for d in sorted(sysfs.glob(f"{R.ARMOURY}/*/current_value")):
        name = d.split("/")[-2]
        rng = [f"{k} {sysfs.read(d[:-13] + k)}" for k in ("min_value", "max_value", "possible_values")
               if sysfs.read(d[:-13] + k) is not None]
        rows.append(f"{name} = {sysfs.read(d) or '?'}" + (f"  ({', '.join(rng)})" if rng else ""))
    choices = sysfs.read("/sys/firmware/acpi/platform_profile_choices")
    rows.append(f"platform_profile = {sysfs.read('/sys/firmware/acpi/platform_profile') or '?'}  "
                f"(choices: {choices or '?'})")
    return rows or ["no asus-armoury attributes"]


def _dgpu_power() -> list[str]:
    """Why a dGPU stays powered in Eco: runtime PM state, the driver's RTD3, monitors on its own ports."""
    from . import gfx, pci
    rows = []
    try:
        if gfx.backend() == "cardwire":
            rows += _cardwire_rows(gfx)
    except Exception as e:  # noqa: BLE001
        rows.append(f"(cardwire: {e})")
    g = pci.dgpu()
    if g is None:
        return rows + ["no dGPU on the bus" + (" (cardwire hides it in Eco)" if rows else "")]
    dev = f"/sys/bus/pci/devices/{g.bdf}"
    rows += [f"runtime_status {sysfs.read(dev + '/power/runtime_status') or '?'}  "
            f"control {sysfs.read(dev + '/power/control') or '?'}"]
    for line in (sysfs.read(f"/proc/driver/nvidia/gpus/{g.bdf}/power") or "").splitlines():
        if line.startswith(("Runtime D3 status", "Video Memory:")):
            rows.append(" ".join(line.split()))
    if g.card:
        for st in sorted(sysfs.glob(f"/sys/class/drm/{g.card}-*/status")):
            name = st.split("/")[-2]
            rows.append(f"{name}: {sysfs.read(st) or '?'}, {sysfs.read(st[:-6] + 'enabled') or '?'}")
    return rows


def _cardwire_rows(gfx) -> list[str]:
    """What cardwire sees of the dGPU: in Eco it hides the dGPU from everyone else, so this is the only view."""
    rows = [f"cardwire dGPU {gfx.cardwire_dgpu_bdf() or '?'}  power {gfx.cardwire_dgpu_power() or '?'}"]
    lsof = gfx.cardwire_dgpu_lsof()
    rows += ["open by:"] + [f"  {line}" for line in lsof] if lsof else ["open by: nothing"]
    log = gfx.cardwired_log()
    if log:
        rows += ["cardwired warnings this boot:"] + [f"  {line}" for line in log]
    return rows


def issue_url() -> str:
    """A new-issue page with the version filled in (the report itself is pasted by the user)."""
    from urllib.parse import quote
    body = (f"**What happened**\n\n\n**What you expected**\n\n\n**G-Helper Linux {__version__}**: paste the "
            "report from Extra > Copy diagnostics below.\n\n")
    return f"{ISSUES}?body={quote(body)}"
