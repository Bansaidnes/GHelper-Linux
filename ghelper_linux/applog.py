"""The tray app's own log, ~/.local/state/ghelper-linux/app.log (512 KB, plus the previous one). It has what the
journal can't give a bug report: INFO lines, and whole tracebacks of errors nobody caught."""
from __future__ import annotations

import logging
import logging.handlers
import os
import sys
import threading
from pathlib import Path

SIZE = 512 * 1024


def path() -> Path:
    state = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(state) / "ghelper-linux" / "app.log"


def start():
    log = logging.getLogger("ghelper")
    try:
        path().parent.mkdir(parents=True, exist_ok=True)
        h = logging.handlers.RotatingFileHandler(path(), maxBytes=SIZE, backupCount=1, encoding="utf-8", delay=True)
    except OSError as e:
        log.info("no log file: %s", e)
        return
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(h)
    for other in logging.getLogger().handlers:      # stderr (the journal) keeps to warnings unless -v
        other.setLevel(logging.getLogger().level)
    log.setLevel(min(logging.INFO, log.getEffectiveLevel()))

    def caught(kind, value, tb, where=""):
        if not issubclass(kind, KeyboardInterrupt):
            log.error("uncaught error%s", where, exc_info=(kind, value, tb))
    sys.excepthook = caught
    threading.excepthook = lambda a: caught(a.exc_type, a.exc_value, a.exc_traceback,
                                            f" in thread {a.thread.name}" if a.thread else "")


def tail(lines: int = 80) -> list[str]:
    try:
        return path().read_text(errors="replace").splitlines()[-lines:]
    except OSError:
        return []
