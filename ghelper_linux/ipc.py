"""Talk to the running app without loading Qt.

Each press of a desktop shortcut starts a new `ghelper-linux --key m4`. Importing the app for that takes about 0.3 s
before the window can even start to open, so this module needs nothing but the standard library: __main__ tries
quick() before any other import, and install.sh copies this file next to the launcher so that an AppImage isn't
mounted for every key press either (`python3 -I -S ipc.py --key m4`: exit status 0 = delivered, 3 = start the app).

The app listens with a QLocalServer, which on Linux is a plain stream socket in Qt's temporary folder."""
import os
import socket
import sys

NAME = "ghelper-linux"
# the bindable ASUS keys (hotkeys.DEFAULTS; listed here so neither this nor --help needs an evdev import)
KEYS = ("m1", "m2", "m3", "m4", "m5", "fn_f4", "fn_f5", "fnc", "fnv", "fne", "cc", "paddle")
TIMEOUT_S = 0.3


def own(name: str = NAME) -> str:
    """The socket's name: one per user, because the folder is shared."""
    return f"{name}-{os.getuid()}"


def path(name: str) -> str:
    return os.path.join(os.environ.get("TMPDIR") or "/tmp", name)


def _find(name: str) -> str:
    """This user's socket. Up to 0.6.0 the name had no user ID: an app still running from before an update."""
    p, old = path(own(name)), path(name)
    try:
        if not os.path.exists(p) and os.stat(old).st_uid == os.getuid():
            return old
    except OSError:
        pass
    return p


def send(msg: str, name: str = NAME) -> bool:
    """Hand `msg` to the running app. False when it isn't running (or doesn't answer)."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(TIMEOUT_S)
    try:
        s.connect(_find(name))
        s.sendall(msg.encode())
    except OSError:
        return False
    finally:
        s.close()
    return True


def message(argv: list) -> "str | None":
    """The message for the command lines behind the desktop shortcuts and the menu entry; None: use the full parser."""
    if argv in ([], ["--show"]):
        return "show"
    if len(argv) == 2 and argv[0] == "--key" and argv[1] in KEYS:
        return "key:" + argv[1]
    return None


def quick(argv: list) -> bool:
    msg = message(argv)
    return msg is not None and send(msg)


if __name__ == "__main__":
    sys.exit(0 if quick(sys.argv[1:]) else 3)
