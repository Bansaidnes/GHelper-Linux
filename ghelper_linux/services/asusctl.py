"""asusctl (asusd) installation: G-Helper Linux works without it (kernel sysfs, backend order in docs), but asusd is
the preferred backend and Slash lighting needs it. The first start offers to install it; until it runs, Extra has an
Install button. The package comes from the distro's own package manager, run through pkexec; where that can't work
(Debian/Ubuntu have no package, image-based systems can't install packages this way) the asus-linux.org guide opens.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

GUIDES = "https://asus-linux.org/guides/"
GUIDE = {"arch": GUIDES + "arch-guide/", "fedora": GUIDES + "fedora-guide/"}
COPR = "lukenukem/asus-linux"                       # the asus-linux project's Fedora repository (their guide)

# exit codes of the install script
OK, NOT_AVAILABLE = 0, 3


def os_release(text: str | None = None) -> dict:
    if text is None:
        try:
            text = Path("/etc/os-release").read_text()
        except OSError:
            text = ""
    out = {}
    for line in text.splitlines():
        k, sep, v = line.partition("=")
        if sep:
            out[k.strip()] = v.strip().strip('"')
    return out


def family(rel: dict) -> str:
    ids = [rel.get("ID", "")] + rel.get("ID_LIKE", "").split()
    for fam in ("arch", "fedora", "opensuse", "suse", "debian", "ubuntu"):
        if fam in ids or any(i.startswith(fam) for i in ids):
            return {"suse": "opensuse", "ubuntu": "debian"}.get(fam, fam)
    return ""


def guide_url(rel: dict | None = None) -> str:
    return GUIDE.get(family(rel if rel is not None else os_release()), GUIDES)


def running() -> bool:
    from ..backend import asusd
    return asusd.available()[0]


def installed() -> bool:
    return bool(shutil.which("asusd") or Path("/usr/bin/asusd").exists())


def package_manager(rel: dict | None = None, which=shutil.which, exists=os.path.exists) -> str:
    """The package manager the app can install asusctl with, or "" (then only the guide is offered)."""
    if exists("/run/ostree-booted"):                 # Silverblue, Bazzite, SteamOS-like images: rpm-ostree, not dnf
        return ""
    fam = family(rel if rel is not None else os_release())
    for pm, fams in (("pacman", ("arch",)), ("dnf", ("fedora",)), ("zypper", ("opensuse",))):
        if fam in fams and which(pm):
            return pm
    return ""


def install_script(pm: str) -> str:
    """Root script: install asusctl (unless it already is) and start asusd. Exit NOT_AVAILABLE when the package
    manager can't provide it. Partial upgrades are avoided on Arch (-S without -y)."""
    install = {
        "pacman": "pacman -S --needed --noconfirm asusctl",
        "dnf": f"dnf -y install asusctl || {{ dnf -y copr enable {COPR} && dnf -y install asusctl; }}",
        "zypper": "zypper --non-interactive install asusctl",
    }.get(pm, "false")
    return ("set -u\n"
            "if ! command -v asusd >/dev/null 2>&1; then\n"
            f"  {install} || exit {NOT_AVAILABLE}\n"
            "fi\n"
            "systemctl daemon-reload\n"
            "udevadm control --reload 2>/dev/null; udevadm trigger --subsystem-match=dmi 2>/dev/null\n"
            "systemctl start asusd.service\n")


def install_cmd(pm: str) -> list[str]:
    return ["pkexec", "/bin/bash", "-c", install_script(pm)]


def action() -> str:
    """What the Install button does here: "start" (installed, not running), "install", or "guide"."""
    if installed():
        return "start"
    return "install" if package_manager() else "guide"
