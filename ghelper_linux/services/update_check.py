"""Release check for the footer's version label (app/AutoUpdate/AutoUpdateControl.cs), against this project's GitHub
releases. This module only finds out whether a newer release exists; the footer then offers the in-app update
(services/appimage.py, services/self_update.py) or the releases page. Opt out with the config key `skip_updates` (upstream's key); checks run at most about once an hour (the tray timer is hourly), the answer is
cached in the config (`update_checked`, `update_latest`, `update_url`)."""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import urllib.request

from PySide6.QtCore import QObject, Signal

from .. import __version__

log = logging.getLogger("ghelper")
REPO = "Bansaidnes/GHelper-Linux"
RELEASES_URL = f"https://github.com/{REPO}/releases"
API_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
INTERVAL = 55 * 60          # a little under the tray's hourly timer, so each tick really asks GitHub


def parse_version(tag: str) -> tuple[int, ...]:
    """'v1.2.3' / '1.2' -> (1, 2, 3); anything that has no number -> ()."""
    return tuple(int(x) for x in re.findall(r"\d+", re.sub(r"^[^\d]*", "", str(tag)).split("-")[0]))


def is_newer(tag: str, current: str = __version__) -> bool:
    new, cur = parse_version(tag), parse_version(current)
    n = max(len(new), len(cur))
    return bool(new) and new + (0,) * (n - len(new)) > cur + (0,) * (n - len(cur))


def label(current: str, latest: str | None) -> str:
    """The footer text: 'Version: 0.1.0' or 'Download Update: 0.1.0 → 0.2.0' (SetVersionLabel)."""
    if latest and is_newer(latest, current):
        return f"Download Update: {current} → {latest.lstrip('vV')}"
    return f"Version: {current}"


def fetch_latest(timeout: float = 10) -> dict:
    """{'tag': '0.2.0', 'url': release page}. Raises on network or format errors."""
    req = urllib.request.Request(API_URL, headers={"User-Agent": "G-Helper Linux", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.load(r)
    return {"tag": str(data["tag_name"]).lstrip("vV"), "url": data.get("html_url") or RELEASES_URL}


class UpdateChecker(QObject):
    """check() is cheap to call often: it asks GitHub at most every INTERVAL and emits `result` (a dict with 'tag' and
    'url' when a newer release exists, else None) on the Qt thread. check(manual=True) always asks and also emits
    `manual_result(latest, error)`, error being the failure text (offline, rate limited...) or None."""
    result = Signal(object)
    manual_result = Signal(object, object)

    def __init__(self, cfg: dict, save, fetch=fetch_latest):
        super().__init__()
        self.cfg, self.save, self.fetch = cfg, save, fetch
        self.latest: dict | None = None
        self._busy = False
        self._manual = False
        self._load_cached()

    def enabled(self) -> bool:
        return not self.cfg.get("skip_updates") and not os.environ.get("GHELPER_OFFLINE")

    def _load_cached(self):
        tag = self.cfg.get("update_latest")
        if tag and is_newer(tag):
            self.latest = {"tag": tag, "url": self.cfg.get("update_url") or RELEASES_URL}

    def check(self, force: bool = False, manual: bool = False):
        if manual:
            force = self._manual = True
        if not self.enabled():
            if manual:
                self._manual = False
                self.manual_result.emit(None, "update checks are turned off (skip_updates or GHELPER_OFFLINE)")
            return
        if self._busy:
            return                      # the running check reports to a manual request too
        if not force and abs(time.time() - float(self.cfg.get("update_checked", 0))) < INTERVAL:
            self.result.emit(self.latest)
            return
        self._busy = True
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        found = None
        error = None
        try:
            found = self.fetch()
            self.cfg["update_checked"] = int(time.time())
            self.cfg["update_latest"], self.cfg["update_url"] = found["tag"], found["url"]
            self.save()
            self.latest = found if is_newer(found["tag"]) else None
        except Exception as e:  # noqa: BLE001 - offline, rate limited, no release yet...
            log.info("update check failed: %s", e)
            error = str(e) or type(e).__name__
        finally:
            self._busy = False
        manual, self._manual = self._manual, False
        self.result.emit(self.latest)
        if manual:
            self.manual_result.emit(self.latest, error)
