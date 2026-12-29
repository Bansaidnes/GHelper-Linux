"""Running from the AppImage: setting up this user's files, installing the root files, and replacing the AppImage
with a newer release.

The AppImage holds the app, its own Python and Qt, and the same install.sh, helper and packaging files as a git
checkout. Its contents are mounted at a new path on every start, so nothing may point inside it: the launcher
~/.local/bin/ghelper-linux runs the AppImage file itself ($APPIMAGE, set by the AppImage runtime), and the menu entry,
autostart entry, charge unit and shortcuts all run that launcher.

- User files: `install.sh --user`, run from the AppImage with its bundled Python, whenever the launcher doesn't start
  this AppImage or this version hasn't set them up yet. No password.
- Root files (helper, polkit policy, udev rules, GPU unit): root can't read the AppImage's mount, so they are copied
  to a temporary folder and `install.sh --system` runs from there through pkexec. Offered when they are missing or
  differ from the ones in this AppImage, so an updated AppImage brings its new helper along.
- Update: download the release's AppImage next to the current one, check its size and SHA-256 against GitHub's
  release data, and rename it over the old file. The running copy keeps its mount until it exits.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path

from .. import __version__
from .self_update import ROOT, UpdateError
from .update_check import REPO

ASSET = "GHelper-Linux-x86_64.AppImage"
API_TAG = f"https://api.github.com/repos/{REPO}/releases/tags/{{ref}}"
LAUNCHER = Path.home() / ".local/bin/ghelper-linux"
PACKAGE_HELPER = Path("/usr/lib/ghelper-linux/ghelper-linux-helper")
# bundled file -> where install.sh --system puts it
SYSTEM_FILES = {
    "helper/ghelper-linux-helper": "/usr/local/libexec/ghelper-linux-helper",
    "helper/org.ghelperlinux.helper.policy": "/usr/share/polkit-1/actions/org.ghelperlinux.helper.policy",
    "packaging/70-ghelper-linux-hotkeys.rules": "/etc/udev/rules.d/70-ghelper-linux-hotkeys.rules",
    "packaging/70-ghelper-linux-hid.rules": "/etc/udev/rules.d/70-ghelper-linux-hid.rules",
    "packaging/ghelper-linux-gpu.service": "/etc/systemd/system/ghelper-linux-gpu.service",
    "packaging/ghelper-linux-dgpu-on.service": "/etc/systemd/system/ghelper-linux-dgpu-on.service",
    "packaging/ghelper-linux-xgm@.service": "/etc/systemd/system/ghelper-linux-xgm@.service",
    "packaging/70-ghelper-linux-igpu.rules": "/etc/udev/rules.d/70-ghelper-linux-igpu.rules",
    "packaging/72-ghelper-linux-egpu.rules": "/etc/udev/rules.d/72-ghelper-linux-egpu.rules",
}


def path() -> Path | None:
    """The AppImage file this copy runs from, or None when it isn't one. APPIMAGE alone is not enough: a git copy
    started from a terminal inside some other AppImage inherits that app's APPIMAGE and APPDIR, so this code must
    also live inside APPDIR (the mounted or extracted image)."""
    p, appdir = os.environ.get("APPIMAGE"), os.environ.get("APPDIR")
    if not p or not appdir or not Path(p).is_file() or not (ROOT / "install.sh").is_file():
        return None
    try:
        if not ROOT.is_relative_to(Path(appdir).resolve()):
            return None
    except OSError:
        return None
    return Path(p)


def active() -> bool:
    return path() is not None


# ------------------------------------------------------------------ user files
def launcher_text(appimage: Path) -> str:
    """What install.sh writes to ~/.local/bin/ghelper-linux for an AppImage. Shortcuts go straight to the running app
    (ipc.py, copied out of the AppImage): mounting the AppImage for each key press takes far longer."""
    return ('#!/bin/sh\n'
            'case "${1-}" in --key|--show)\n'
            '  python3 -I -S "$HOME/.local/lib/ghelper-linux/ipc.py" "$@" 2>/dev/null && exit 0 ;;\n'
            'esac\n'
            f'exec "{appimage}" "$@"\n')


def needs_user_setup(cfg: dict, appimage: Path, launcher: Path = LAUNCHER) -> bool:
    try:
        current = launcher.read_text()
    except OSError:
        current = ""
    return current != launcher_text(appimage) or cfg.get("appimage_setup") != __version__


def user_setup_env(appimage: Path) -> dict:
    """install.sh reads GHELPER_APPIMAGE (never APPIMAGE, which may belong to another app) for the launcher."""
    return {**os.environ, "GHELPER_APPIMAGE": str(appimage), "GHELPER_PYTHON": sys.executable}


def user_setup_cmd(root: Path = ROOT) -> list[str]:
    return ["/bin/bash", str(root / "install.sh"), "--user"]


# ------------------------------------------------------------------ root files
def system_outdated(root: Path = ROOT, prefix: str = "") -> list[str]:
    """Installed root files that are missing or differ from this AppImage's ('' prefix = the real system). Empty
    when a distribution package provides the helper: that package owns the root files."""
    if Path(prefix + str(PACKAGE_HELPER)).exists():
        return []
    out = []
    for src, dest in SYSTEM_FILES.items():
        try:
            same = Path(prefix + dest).read_bytes() == (root / src).read_bytes()
        except OSError:
            same = False
        if not same:
            out.append(dest)
    return out


def stage_system(root: Path = ROOT) -> Path:
    """Copy install.sh and the root files out of the AppImage's mount, which root can't read."""
    stage = Path(tempfile.mkdtemp(prefix="ghelper-linux-setup-"))
    shutil.copy2(root / "install.sh", stage / "install.sh")
    shutil.copytree(root / "helper", stage / "helper")
    shutil.copytree(root / "packaging", stage / "packaging", ignore=shutil.ignore_patterns("aur"))
    os.chmod(stage, 0o755)
    return stage


def system_setup_cmd(stage: Path) -> list[str]:
    return ["pkexec", "/bin/bash", str(stage / "install.sh"), "--system"]


# ------------------------------------------------------------------ update
def fetch_json(url: str, timeout: float = 15) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "G-Helper Linux", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def release_asset(tag: str, fetch=fetch_json) -> dict:
    """{'url', 'size', 'sha256' (or None)} of the release's AppImage."""
    ref = tag if tag.startswith("v") else f"v{tag}"
    try:
        rel = fetch(API_TAG.format(ref=ref))
    except Exception as e:  # noqa: BLE001
        raise UpdateError(f"Couldn't read release {ref} from GitHub: {e}") from e
    for a in rel.get("assets", []):
        if a.get("name") == ASSET:
            digest = str(a.get("digest") or "")
            return {"url": a["browser_download_url"], "size": int(a.get("size") or 0),
                    "sha256": digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else None}
    raise UpdateError(f"Release {ref} has no {ASSET} to download.")


def download_update(tag: str, dest: Path, fetch=fetch_json, opener=urllib.request.urlopen, progress=None) -> Path:
    """Replace `dest` (the AppImage) with the release's AppImage. The new file is written next to it first and only
    renamed over it once the size and checksum match, so a failed download leaves the old one untouched."""
    asset = release_asset(tag, fetch)
    if not os.access(dest.parent, os.W_OK):
        raise UpdateError(f"Can't write to {dest.parent}. Move the AppImage to a folder you own, or download "
                          "the new one yourself.")
    part = dest.with_name(f".{dest.name}.part")
    h, done = hashlib.sha256(), 0
    try:
        req = urllib.request.Request(asset["url"], headers={"User-Agent": "G-Helper Linux"})
        with opener(req, timeout=60) as r, open(part, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, asset["size"])
        if asset["size"] and done != asset["size"]:
            raise UpdateError(f"The download is incomplete ({done} of {asset['size']} bytes).")
        if asset["sha256"] and h.hexdigest() != asset["sha256"]:
            raise UpdateError("The download doesn't match the release's checksum.")
        os.chmod(part, 0o755)
        os.replace(part, dest)
    except UpdateError:
        part.unlink(missing_ok=True)
        raise
    except Exception as e:  # noqa: BLE001
        part.unlink(missing_ok=True)
        raise UpdateError(f"The download failed: {e}") from e
    return dest
