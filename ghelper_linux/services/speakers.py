"""Speaker service: restarts the speaker-fix daemon at app start-up and after resume so hardware ALSA
controls (Master / Speaker / Bass Speaker) are re-pinned to 0 dB after a display-manager logout/login
(e.g. SDDM resetting Master) or suspend/resume."""
from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

from ..backend import speakers
from ..events import events
from . import Service, register

log = logging.getLogger("ghelper")


class SpeakersService(Service):
    def start(self):
        events().resumed.connect(self.ensure_pinned)
        self.ensure_pinned()

    def stop(self):
        try:
            events().resumed.disconnect(self.ensure_pinned)
        except (RuntimeError, TypeError):
            pass

    def ensure_pinned(self):
        if os.environ.get("GHELPER_SYSFS_ROOT") or os.environ.get("GHELPER_OFFLINE"):
            return
        if not speakers.model_supported(self.ctl.model.name):
            return
        if speakers.settings(self.ctl.cfg).get("mode", "default") == "default":
            return
        threading.Thread(target=self._restart_daemon, name="speakers-pin", daemon=True).start()

    @staticmethod
    def _restart_daemon():
        try:
            base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
            unit_file = base / "systemd" / "user" / speakers.DAEMON_UNIT
            if not unit_file.exists():
                return
            sys_ = speakers.Sys()
            rc, _ = sys_.run("systemctl", "--user", "is-enabled", "--quiet", speakers.DAEMON_UNIT)
            if rc != 0:
                return
            rc, out = sys_.run("systemctl", "--user", "restart", speakers.DAEMON_UNIT)
            if rc != 0:
                log.info("speakers service restart failed (%s): %s", rc, out.strip())
        except Exception:  # noqa: BLE001
            log.exception("speakers service restart")


register(SpeakersService)
