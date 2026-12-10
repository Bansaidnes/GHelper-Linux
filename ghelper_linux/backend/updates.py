"""BIOS and software update checks (read-only; nothing is downloaded or installed).

The BIOS list comes from the same ROG support API as G-Helper (app/Updates.cs, UpdatesController.cs). G-Helper's
driver table lists ASUS Windows drivers matched against the Windows driver store; the Linux counterpart here is a
short list of the components a Linux user cares about (kernel, GPU driver, firmware, asusctl, cardwire), read
from the running system without touching a package manager's database for anything distro specific."""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import urllib.request

from .. import sysfs

API = "https://rog.asus.com/support/webapi/product/GetPDBIOS?website=global&model={m}&cpu={m}{rog}"
SKIP_TITLES = ("Armoury Crate & Aura Creator Installer", "MyASUS", "ASUS Smart Display Control", "Aura Wallpaper",
               "Virtual Pet", "Virtual Pet- Ultimate Edition", "Armoury Crate Control Interface", "Virtual Assistant")
UNKNOWN, OK, UPDATE = "unknown", "ok", "update"


def local_bios(model=None) -> tuple[str, str]:
    """(model, bios) as AppConfig.GetBiosAndModel: 'GU605CW.311' -> ('GU605CW', '311'). NUC boards use the short
    product name. Reads DMI through sysfs, so fixtures work."""
    from ..model import Model
    m = model or Model()
    name = m.bios_model
    if "nuc" in m.name.lower():
        name = m.short
    return name, m.bios


def is_rog(model=None) -> bool:
    from ..model import Model
    return (model or Model()).is_rog


def api_url(model_name: str, rog: bool, tag: int | None = None) -> str:
    url = API.format(m=model_name, rog="&systemCode=rog" if rog else "")
    return url + (f"&tag={tag}" if tag is not None else "")


def _get_json(url: str, timeout: int) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def _groups(data: dict) -> list:
    res = data.get("Result")
    return res.get("Obj", []) if isinstance(res, dict) else []


def parse_updates(data: dict, current_bios: str) -> list[dict]:
    """UpdatesController.FetchUpdates + ResolveStatus for the BIOS table: one row per title (newest first as the API
    lists them), skipped titles removed; BIOS rows are compared with the installed BIOS number. MCU and firmware
    rows can't be compared on Linux (Windows registry / device store) and stay grey."""
    out = []
    for group in _groups(data):
        old_title = ""
        for f in group.get("Files", []):
            title = str(f.get("Title", ""))
            ver = str(f.get("Version", "")).replace("V", "")
            if "Realtek LAN" in title:
                title += " " + ver.split(".")[0]
            if title != old_title and title not in SKIP_TITLES and "Armoury Crate" not in title:
                status = UNKNOWN
                num = ver if ver.isdigit() else ""
                if num and current_bios.isdigit() and "MCU" not in title and "Firmware" not in title:
                    status = UPDATE if int(num) > int(current_bios) else OK
                row = {"title": title, "version": ver.replace("latest version at the ", ""), "date": f.get("ReleaseDate", ""),
                       "url": (f.get("DownloadUrl") or {}).get("Global", ""), "status": status,
                       "category": group.get("Name", "BIOS")}
                if status != UNKNOWN:
                    row["tip"] = f"Download: {ver}\nInstalled: {current_bios}"
                out.append(row)
            old_title = title
    return out


def bios_updates(timeout: int = 15, model=None) -> list[dict]:
    """GetPDBIOS for this model; the API sometimes answers an empty list, so retry once with &tag=NN."""
    name, current = local_bios(model)
    canned = os.environ.get("GHELPER_UPDATES_JSON")        # simulation / tests: a saved API answer, no network
    if canned:
        with open(canned) as f:
            return parse_updates(json.load(f), current)
    if os.environ.get("GHELPER_OFFLINE"):
        raise RuntimeError("offline (simulation)")
    rog = is_rog(model)
    data = _get_json(api_url(name, rog), timeout)
    if not _groups(data):
        import random
        data = _get_json(api_url(name, rog, random.randint(10, 99)), timeout)
    return parse_updates(data, current)


# ---------------------------------------------------------------- the Linux "Drivers and Software" table
def _run(*cmd, timeout=4) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (r.stdout or r.stderr).strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def nvidia_version() -> str | None:
    """Installed NVIDIA driver from /proc/driver/nvidia/version ('NVRM version: ... 580.95.05 ...')."""
    text = sysfs.read("/proc/driver/nvidia/version", "") or ""
    m = re.search(r"\s(\d+\.\d+(?:\.\d+)?)\s", text.splitlines()[0] if text else "")
    return m.group(1) if m else None


def amdgpu_version() -> str | None:
    v = sysfs.read("/sys/module/amdgpu/version")
    if v:
        return v
    return platform.release() if sysfs.exists("/sys/module/amdgpu") else None


def firmware_version() -> str | None:
    """linux-firmware package version, from whichever package manager the distro has."""
    for cmd, pat in ((("pacman", "-Q", "linux-firmware"), r"linux-firmware\s+(\S+)"),
                     (("rpm", "-q", "--qf", "%{VERSION}-%{RELEASE}", "linux-firmware"), r"^(\d\S*)$"),
                     (("dpkg-query", "-W", "-f=${Version}", "linux-firmware"), r"^(\d\S*)$")):
        if shutil.which(cmd[0]):
            m = re.search(pat, _run(*cmd))
            if m:
                return m.group(1)
    return None


def tool_version(binary: str) -> str | None:
    """`asusctl --version` / `cardwire --version` -> '6.1.12'."""
    if not shutil.which(binary):
        return None
    m = re.search(r"(\d+\.\d+(?:\.\d+)?)", _run(binary, "--version"))
    if not m and binary == "asusctl":           # asusctl 6.5 dropped --version: `asusctl info` -> "asusctl v6.5.0"
        m = re.search(r"asusctl v(\d+\.\d+(?:\.\d+)?)", _run(binary, "info"))
    return m.group(1) if m else None


def linux_software(latest_app: str | None = None, app_version: str | None = None) -> list[dict]:
    """Rows for the Drivers and Software table: installed versions only (a Linux package's newest version is
    the distro's business), plus G-Helper Linux itself against its latest GitHub release when that is known."""
    rows = [{"category": "Kernel", "title": "Linux kernel", "version": platform.release(), "status": UNKNOWN,
             "url": "https://www.kernel.org/", "installed": platform.release()}]
    nv = nvidia_version()
    if nv:
        rows.append({"category": "Graphics", "title": "NVIDIA driver", "version": nv, "status": UNKNOWN,
                     "url": "https://www.nvidia.com/en-us/drivers/unix/", "installed": nv})
    amd = amdgpu_version()
    if amd:
        rows.append({"category": "Graphics", "title": "AMD GPU driver (amdgpu)", "version": amd, "status": UNKNOWN,
                     "url": "https://docs.kernel.org/gpu/amdgpu/", "installed": amd})
    for cat, title, ver, url in (("Firmware", "linux-firmware", firmware_version(),
                                  "https://git.kernel.org/pub/scm/linux/kernel/git/firmware/linux-firmware.git"),
                                 ("ASUS", "asusctl (asusd)", tool_version("asusctl"), "https://asus-linux.org/"),
                                 ("Graphics", "cardwire", tool_version("cardwire"), "https://github.com/OpenGamingCollective/cardwire")):
        if ver:
            rows.append({"category": cat, "title": title, "version": ver, "status": UNKNOWN, "url": url,
                         "installed": ver})
    if app_version:
        from ..services.update_check import RELEASES_URL, is_newer
        newer = bool(latest_app and is_newer(latest_app, app_version))
        rows.append({"category": "ASUS", "title": "G-Helper Linux", "version": latest_app if newer else app_version,
                     "status": UPDATE if newer else (OK if latest_app else UNKNOWN), "url": RELEASES_URL,
                     "installed": app_version})
    return rows


def serial_number() -> str | None:
    """DMI serial if readable by this user (it is root-only on most systems: then None)."""
    return sysfs.read("/sys/class/dmi/id/product_serial")
