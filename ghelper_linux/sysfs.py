"""Thin sysfs/procfs access layer.

All paths in and out of this module are *logical* (``/sys/...``, ``/proc/...``).
Setting ``GHELPER_SYSFS_ROOT`` (tests) re-roots them under a fake tree, so the
backends can be exercised against fixtures for other laptop models.

Writes go straight to the file when it is writable, otherwise through the polkit
gated root helper (``pkexec <helper> write <path> <value>``), which validates the
path against a strict allowlist. With a fake ROOT the helper is never invoked.
"""
from __future__ import annotations

import glob as _glob
import errno
import os
import shutil
import subprocess

ROOT = os.environ.get("GHELPER_SYSFS_ROOT", "")
# install.sh puts the root helper in /usr/local/libexec; distro packages use /usr/lib/ghelper-linux
HELPER = next((h for h in ("/usr/local/libexec/ghelper-linux-helper", "/usr/lib/ghelper-linux/ghelper-linux-helper")
               if os.path.exists(h)), "/usr/local/libexec/ghelper-linux-helper")


class SysfsError(RuntimeError):
    """A sysfs read/write (or the root helper behind it) failed."""


def p(path: str) -> str:
    """Map a logical absolute path to the real (or fixture) location."""
    if ROOT and path.startswith("/"):
        return ROOT.rstrip("/") + path
    return path


def _logical(real: str) -> str:
    if ROOT and real.startswith(ROOT.rstrip("/") + "/"):
        return real[len(ROOT.rstrip("/")):]
    return real


def read(path: str, default=None):
    """Bytes decoded with replacement: /proc/PID/comm is cut at 15 bytes and can end in half a UTF-8 character,
    which a text-mode read raises on (UnicodeDecodeError, not an OSError)."""
    try:
        with open(p(path), "rb") as f:
            return f.read().decode("utf-8", "replace").strip()
    except OSError:
        return default


def proc_comm(pid) -> str | None:
    """A process's name from /proc, None once it has exited."""
    return read(f"/proc/{pid}/comm")


def read_int(path: str, default=None):
    v = read(path)
    if v is None:
        return default
    try:
        return int(v, 0)
    except ValueError:
        return default


def exists(path: str) -> bool:
    return os.path.exists(p(path))


def listdir(path: str) -> list[str]:
    try:
        return sorted(os.listdir(p(path)))
    except OSError:
        return []


def glob(pattern: str) -> list[str]:
    """Sorted matches, returned as logical paths."""
    return sorted(_logical(m) for m in _glob.glob(p(pattern)))


def helper_available() -> tuple[bool, str]:
    if not os.path.exists(HELPER):
        return False, "Root helper not installed (run install.sh)"
    if not shutil.which("pkexec"):
        return False, "pkexec not found"
    return True, ""


def run_helper(*args) -> str:
    """Run a root-helper subcommand through pkexec. Raises SysfsError."""
    ok, why = helper_available()
    if not ok:
        raise SysfsError(why)
    try:
        r = subprocess.run(["pkexec", HELPER, *map(str, args)], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        raise SysfsError(f"helper failed: {e}") from e
    if r.returncode:
        raise SysfsError(r.stderr.strip() or r.stdout.strip() or "helper failed")
    return r.stdout.strip()


def write_once(real: str, value) -> None:
    """One write() to a sysfs file. A buffered text file sends a failed write again when it is closed, so a refused
    firmware call ran twice (issue #1)."""
    data = str(value).encode()
    fd = os.open(real, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o666)    # the flags open("w") uses
    try:
        n = os.write(fd, data)
    finally:
        os.close(fd)
    if n != len(data):
        raise OSError(5, f"short write to {real}")


def write(path: str, value) -> None:
    """Write ``value`` to a sysfs file; escalate through the root helper if needed."""
    val = str(value)
    real = p(path)
    if os.access(real, os.W_OK):
        try:
            write_once(real, val)
            return
        except OSError as e:
            if ROOT or e.errno not in (errno.EACCES, errno.EPERM):    # the kernel refused: writing again repeats it
                raise SysfsError(f"write {path}: {e}") from e
            # fall through to the helper (EACCES despite access())
    if ROOT:
        raise SysfsError(f"{path} not writable (fake root; helper disabled)")
    run_helper("write", path, val)
