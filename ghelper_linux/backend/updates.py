"""BIOS and driver update checker (read-only; never downloads or installs).
BIOS list comes from the same ROG support API G-Helper uses."""
from __future__ import annotations

import json
import re
import subprocess
import urllib.request

API = "https://rog.asus.com/support/webapi/product/GetPDBIOS?website=global&model={m}&cpu={m}"


def _read(p):
    try:
        with open(p) as f:
            return f.read().strip()
    except OSError:
        return ""


def local_bios() -> tuple[str, str]:
    """(model, bios) e.g. ('GU605CW', '311') from 'GU605CW.311'."""
    v = _read("/sys/class/dmi/id/bios_version")
    model = _read("/sys/class/dmi/id/board_name") or v.split(".")[0]
    m = re.search(r"(\d+)$", v)
    return model, (m.group(1) if m else v)


def bios_updates(timeout: int = 15) -> list[dict]:
    model, current = local_bios()
    req = urllib.request.Request(API.format(m=model), headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.load(r)
    out = []
    for group in data.get("Result", {}).get("Obj", []):
        for f in group.get("Files", []):
            ver = str(f.get("Version", ""))
            num = re.sub(r"\D", "", ver)
            status = "unknown"
            if num and current.isdigit():
                status = "update" if int(num) > int(current) else "ok"
            out.append({"title": f.get("Title", ""), "version": ver, "date": f.get("ReleaseDate", ""),
                        "url": f.get("DownloadUrl", {}).get("Global", ""), "status": status,
                        "category": group.get("Name", "BIOS")})
    return out


def nvidia_driver() -> dict:
    """Installed vs. repo version of the NVIDIA driver (pacman)."""
    def ver(args):
        r = subprocess.run(args, capture_output=True, text=True)
        m = re.search(r"Version\s*:\s*(\S+)", r.stdout)
        return m.group(1) if m else ""
    pkg = "nvidia-utils"
    local, repo = ver(["pacman", "-Qi", pkg]), ver(["pacman", "-Si", pkg])
    status = "unknown" if not (local and repo) else ("ok" if local == repo else "update")
    return {"title": "NVIDIA driver (nvidia-utils)", "version": repo or "?", "installed": local or "?",
            "status": status, "url": "https://www.nvidia.com/en-us/drivers/unix/"}
