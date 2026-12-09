"""asusctl offer: distro detection, the install script, the once-only first-start question and the Extra panel."""
from __future__ import annotations

import os

import pytest

from ghelper_linux.services import asusctl

CACHY = 'NAME="CachyOS Linux"\nID=cachyos\nID_LIKE=arch\n'
FEDORA = 'NAME="Fedora Linux"\nID=fedora\nVERSION_ID=43\n'
TW = 'NAME="openSUSE Tumbleweed"\nID="opensuse-tumbleweed"\nID_LIKE="opensuse suse"\n'
UBUNTU = 'NAME="Ubuntu"\nID=ubuntu\nID_LIKE=debian\n'
MINT = 'NAME="Linux Mint"\nID=linuxmint\nID_LIKE="ubuntu debian"\n'


def test_family_and_guide():
    rel = asusctl.os_release
    assert asusctl.family(rel(CACHY)) == "arch" and asusctl.guide_url(rel(CACHY)).endswith("/arch-guide/")
    assert asusctl.family(rel(FEDORA)) == "fedora" and asusctl.guide_url(rel(FEDORA)).endswith("/fedora-guide/")
    assert asusctl.family(rel(TW)) == "opensuse"
    assert asusctl.family(rel(MINT)) == "debian" and asusctl.guide_url(rel(MINT)) == asusctl.GUIDES
    assert asusctl.family({}) == ""


def test_package_manager():
    rel, have = asusctl.os_release, (lambda name: f"/usr/bin/{name}")
    no = lambda _p: False  # noqa: E731
    assert asusctl.package_manager(rel(CACHY), have, no) == "pacman"
    assert asusctl.package_manager(rel(FEDORA), have, no) == "dnf"
    assert asusctl.package_manager(rel(TW), have, no) == "zypper"
    assert asusctl.package_manager(rel(UBUNTU), have, no) == ""           # no asusctl package: guide
    assert asusctl.package_manager(rel(FEDORA), have, lambda p: p == "/run/ostree-booted") == ""   # Silverblue
    assert asusctl.package_manager(rel(CACHY), lambda _n: None, no) == ""


def test_install_script():
    s = asusctl.install_script("pacman")
    assert "pacman -S --needed --noconfirm asusctl" in s and " -Sy" not in s     # never a partial upgrade
    assert f"|| exit {asusctl.NOT_AVAILABLE}" in s and "systemctl start asusd.service" in s
    assert "if ! command -v asusd" in s                                         # installed: only start it
    assert f"copr enable {asusctl.COPR}" in asusctl.install_script("dnf")
    assert asusctl.install_cmd("pacman")[:3] == ["pkexec", "/bin/bash", "-c"]


class FakeCtl:
    def __init__(self, cfg=None):
        self.cfg, self.saved = cfg or {}, 0

    def save(self):
        self.saved += 1


@pytest.fixture
def qt(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    shown = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: shown.append((self.windowTitle(), self.text(),
                                                                         [b.text() for b in self.buttons()])) or 0)
    monkeypatch.setattr(asusctl, "installed", lambda: False)
    monkeypatch.setattr(asusctl, "package_manager", lambda *a, **k: "pacman")
    return app, shown


def test_first_run_asks_once_centred(qt, monkeypatch):
    from ghelper_linux.ui import asusctl_prompt
    _app, shown = qt
    monkeypatch.setattr(asusctl, "running", lambda: False)
    centred = []
    monkeypatch.setattr(asusctl_prompt, "centre", lambda w: centred.append(w))
    ctl = FakeCtl()
    assert asusctl_prompt.first_run(ctl)
    assert shown == [("Set up asusctl", "Install asusctl?", ["Install asusctl", "Not now"])] and centred
    assert ctl.cfg[asusctl_prompt.CFG_KEY] is True
    assert not asusctl_prompt.first_run(ctl) and len(shown) == 1               # never again


def test_first_run_quiet_when_asusd_runs(qt, monkeypatch):
    from ghelper_linux.ui import asusctl_prompt
    _app, shown = qt
    monkeypatch.setattr(asusctl, "running", lambda: True)
    ctl = FakeCtl()
    assert not asusctl_prompt.first_run(ctl) and not shown and ctl.cfg[asusctl_prompt.CFG_KEY]


def test_first_run_offers_start_when_installed(qt, monkeypatch):
    from ghelper_linux.ui import asusctl_prompt
    _app, shown = qt
    monkeypatch.setattr(asusctl, "running", lambda: False)
    monkeypatch.setattr(asusctl, "installed", lambda: True)
    asusctl_prompt.first_run(FakeCtl())
    assert shown[0][1] == "Start asusd?" and shown[0][2][0] == "Start asusd"


def test_extra_panel_only_without_asusd(qt, monkeypatch):
    from PySide6.QtWidgets import QVBoxLayout, QWidget

    from ghelper_linux.ui.extra import ExtraWindow
    host = QWidget()
    lay = QVBoxLayout(host)
    monkeypatch.setattr(asusctl, "running", lambda: True)
    ExtraWindow.asusctl_panel(None, lay)
    assert lay.count() == 0
    monkeypatch.setattr(asusctl, "running", lambda: False)
    ExtraWindow.asusctl_panel(None, lay)
    assert lay.count() == 1
    texts = [w.text() for w in host.findChildren(QWidget) if hasattr(w, "text") and callable(w.text)]
    assert "Install asusctl" in texts and any("Slash lighting needs it" in t for t in texts)
