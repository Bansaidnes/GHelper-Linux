"""Update G-Helper Linux in place to a GitHub release (the Linux side of upstream's AutoUpdateControl, which downloads
the new zip and swaps the exe).

A git checkout installed with install.sh updates itself here: the code is fetched from the checkout's remote and
fast-forwarded to the release tag, `install.sh --user` refreshes the launcher, desktop files and the idle helper, and
`install.sh --system` (through pkexec, so the usual polkit password dialog) reinstalls the root helper, polkit policy,
udev rules and the GPU unit, but only when the release changed them. Then the app restarts.

A distribution package (the Arch PKGBUILD) owns its files, so its updates come from the package manager; anything
else (pip, a copied folder) gets the releases page as before. The AppImage replaces itself: services/appimage.

    st = status()                  # Status(kind='git' | 'appimage' | 'package' | 'other', root, reason)
    res = update_git(st.root, "0.2.2")   # UpdateResult; raises UpdateError with a message for the user
"""
from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]           # the folder that holds ghelper_linux/
# files install.sh --system copies as root; a release that touches one of them needs the pkexec step
def system_files() -> tuple[str, ...]:
    """Repo paths whose change needs `install.sh --system`: the same list the AppImage installs."""
    from .appimage import SYSTEM_FILES as installed      # imported late: appimage imports this module
    return ("helper/", "install.sh", *installed)


class UpdateError(RuntimeError):
    pass


@dataclass
class Status:
    kind: str                     # 'git', 'appimage', 'package' or 'other'
    root: Path
    reason: str = ""              # why a git checkout can't update right now ('' = it can)


@dataclass
class UpdateResult:
    old: str                      # commit before
    new: str                      # commit after
    tag: str
    changed: list[str] = field(default_factory=list)

    @property
    def updated(self) -> bool:
        return self.old != self.new

    @property
    def needs_system(self) -> bool:
        return any(p.startswith(system_files()) for p in self.changed)


def git(root: Path, *args: str, timeout: float = 60) -> str:
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=timeout,
                           env={**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"})
    except FileNotFoundError as e:
        raise UpdateError("git is not installed") from e
    except subprocess.TimeoutExpired as e:
        raise UpdateError(f"git {args[0]} timed out") from e
    if r.returncode:
        raise UpdateError((r.stderr or r.stdout).strip() or f"git {args[0]} failed")
    return r.stdout.strip()


def _ok(root: Path, *args: str) -> bool:
    try:
        git(root, *args)
        return True
    except UpdateError:
        return False


def status(root: Path = ROOT) -> Status:
    from . import appimage
    if root == ROOT and appimage.active():
        return Status("appimage", root)
    if str(root).startswith(("/usr/", "/opt/")) and not (root / ".git").exists():
        return Status("package", root)
    if not (root / ".git").exists() or not (root / "install.sh").exists():
        return Status("other", root)
    if not _ok(root, "rev-parse", "--is-inside-work-tree"):
        return Status("other", root)
    try:
        dirty = git(root, "status", "--porcelain", "--untracked-files=no")
    except UpdateError as e:
        return Status("git", root, str(e))
    if dirty:
        return Status("git", root, "the checkout has changes that are not committed")
    return Status("git", root)


def update_git(root: Path, tag: str, remote: str = "origin") -> UpdateResult:
    """Fetch the release tag and fast-forward the checkout to it. Never merges, rebases or discards anything."""
    st = status(root)
    if st.kind != "git":
        raise UpdateError("this installation is not a git checkout")
    if st.reason:
        raise UpdateError(f"Can't update: {st.reason} ({root}).")
    ref = tag if tag.startswith("v") else f"v{tag}"
    git(root, "fetch", "--quiet", "--tags", remote, timeout=120)
    if not _ok(root, "rev-parse", "--verify", "--quiet", f"refs/tags/{ref}^{{commit}}"):
        raise UpdateError(f"The release tag {ref} was not found on {remote}.")
    old = git(root, "rev-parse", "HEAD")
    new = git(root, "rev-parse", f"refs/tags/{ref}^{{commit}}")
    if old == new or _ok(root, "merge-base", "--is-ancestor", new, old):
        return UpdateResult(old, old, ref)                   # already at (or past) the release
    if not _ok(root, "merge-base", "--is-ancestor", old, new):
        raise UpdateError(f"Can't update: the checkout has commits that are not in {ref}. "
                          "Update it with git yourself.")
    if _ok(root, "symbolic-ref", "--quiet", "HEAD"):
        git(root, "merge", "--ff-only", "--quiet", ref)       # stay on the branch (e.g. main)
    else:
        git(root, "checkout", "--quiet", ref)                  # detached checkout: move to the tag
    changed = [p for p in git(root, "diff", "--name-only", old, new).splitlines() if p]
    return UpdateResult(old, new, ref, changed)


def user_install_cmd(root: Path) -> list[str]:
    return ["/bin/bash", str(root / "install.sh"), "--user"]


def system_install_cmd(root: Path) -> list[str]:
    """Run through pkexec: the polkit dialog asks for the password."""
    return ["pkexec", "/bin/bash", str(root / "install.sh"), "--system"]


def restart_cmd(pid: int) -> list[str]:
    """Start a new instance once process `pid` (this one) has exited: while it still holds the single-instance
    socket, a new start would just hand over to it. Gives up waiting after 15 s."""
    launcher = Path.home() / ".local/bin/ghelper-linux"
    from . import appimage
    img = appimage.path()
    if launcher.exists():
        exe = f'"{launcher}"'
    elif img:
        exe = f'"{img}"'
    else:
        exe = f'PYTHONPATH="{ROOT}" python3 -m ghelper_linux'
    wait = f"i=0; while kill -0 {int(pid)} 2>/dev/null && [ $i -lt 75 ]; do sleep 0.2; i=$((i+1)); done"
    return ["/bin/sh", "-c", f"{wait}; exec {exe} --show"]
