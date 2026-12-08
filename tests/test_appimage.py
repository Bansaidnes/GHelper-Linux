"""AppImage support: user setup through install.sh, the root-file check, and replacing the AppImage on update."""
import hashlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

from ghelper_linux import __version__
from ghelper_linux.services import appimage, self_update
from ghelper_linux.services.self_update import ROOT, UpdateError


@pytest.fixture
def fake_appimage(tmp_path, monkeypatch):
    img = tmp_path / "Apps" / "GHelper-Linux-x86_64.AppImage"
    img.parent.mkdir()
    img.write_bytes(b"old appimage")
    img.chmod(0o755)
    monkeypatch.setenv("APPIMAGE", str(img))
    monkeypatch.setenv("APPDIR", str(ROOT))          # as if this checkout were the mounted image
    return img


def test_detects_appimage_only_with_the_env_and_file(fake_appimage, monkeypatch):
    assert appimage.path() == fake_appimage
    assert self_update.status().kind == "appimage"
    monkeypatch.setenv("APPIMAGE", str(fake_appimage) + ".missing")
    assert appimage.path() is None
    monkeypatch.delenv("APPIMAGE")
    assert not appimage.active()


def test_another_apps_appimage_env_is_ignored(fake_appimage, tmp_path, monkeypatch):
    """A git copy started from a terminal inside some other AppImage app inherits its APPIMAGE and APPDIR."""
    other = tmp_path / "other-appdir"
    other.mkdir()
    monkeypatch.setenv("APPDIR", str(other))
    assert appimage.path() is None
    assert self_update.status().kind != "appimage"
    monkeypatch.delenv("APPDIR")
    assert appimage.path() is None
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert str(fake_appimage) not in self_update.restart_cmd(1)[-1]


def test_user_setup_needed_until_the_launcher_runs_this_appimage(fake_appimage, tmp_path):
    launcher = tmp_path / "ghelper-linux"
    assert appimage.needs_user_setup({}, fake_appimage, launcher)
    launcher.write_text(appimage.launcher_text(fake_appimage))
    assert appimage.needs_user_setup({}, fake_appimage, launcher)                  # version not set up yet
    assert not appimage.needs_user_setup({"appimage_setup": __version__}, fake_appimage, launcher)
    moved = fake_appimage.with_name("renamed.AppImage")
    assert appimage.needs_user_setup({"appimage_setup": __version__}, moved, launcher)


def test_system_files_compared_with_the_bundled_ones(tmp_path):
    prefix = str(tmp_path)
    assert appimage.system_outdated(ROOT, prefix) == list(appimage.SYSTEM_FILES.values())
    for src, dest in appimage.SYSTEM_FILES.items():
        d = Path(prefix + dest)
        d.parent.mkdir(parents=True, exist_ok=True)
        d.write_bytes((ROOT / src).read_bytes())
    assert appimage.system_outdated(ROOT, prefix) == []
    helper = Path(prefix + appimage.SYSTEM_FILES["helper/ghelper-linux-helper"])
    helper.write_text("#!/usr/bin/python3\n# older helper\n")
    assert appimage.system_outdated(ROOT, prefix) == [appimage.SYSTEM_FILES["helper/ghelper-linux-helper"]]
    pkg = Path(prefix + str(appimage.PACKAGE_HELPER))                              # a distro package owns them
    pkg.parent.mkdir(parents=True)
    pkg.write_text("")
    assert appimage.system_outdated(ROOT, prefix) == []


def test_stage_copies_what_install_system_needs():
    stage = appimage.stage_system(ROOT)
    try:
        assert (stage / "install.sh").is_file() and (stage / "helper/ghelper-linux-helper").is_file()
        assert (stage / "packaging/ghelper-linux-gpu.service").is_file()
        assert not (stage / "packaging/aur").exists()
        assert appimage.system_setup_cmd(stage) == ["pkexec", "/bin/bash", str(stage / "install.sh"), "--system"]
    finally:
        import shutil
        shutil.rmtree(stage)


def release(tmp_path, data: bytes, digest: str | None = "auto", name=appimage.ASSET):
    src = tmp_path / "download.AppImage"
    src.write_bytes(data)
    if digest == "auto":
        digest = "sha256:" + hashlib.sha256(data).hexdigest()
    asset = {"name": name, "browser_download_url": src.as_uri(), "size": len(data), "digest": digest}
    calls = []

    def fetch(url):
        calls.append(url)
        return {"assets": [{"name": "Source code"}, asset]}
    return fetch, calls


def test_download_replaces_the_appimage(fake_appimage, tmp_path):
    fetch, calls = release(tmp_path, b"new appimage v9")
    seen = []
    appimage.download_update("0.9.0", fake_appimage, fetch=fetch, progress=lambda d, t: seen.append((d, t)))
    assert fake_appimage.read_bytes() == b"new appimage v9"
    assert os.access(fake_appimage, os.X_OK)
    assert calls == [appimage.API_TAG.format(ref="v0.9.0")]
    assert seen[-1] == (15, 15)
    assert not list(fake_appimage.parent.glob(".*.part"))


@pytest.mark.parametrize("digest,size_fix,err", [
    ("sha256:" + "0" * 64, 0, "checksum"),
    ("auto", 5, "incomplete"),
])
def test_bad_download_keeps_the_old_appimage(fake_appimage, tmp_path, digest, size_fix, err):
    fetch, _ = release(tmp_path, b"new appimage v9", digest)
    if size_fix:
        orig = fetch

        def fetch(url):
            rel = orig(url)
            rel["assets"][1]["size"] += size_fix
            return rel
    with pytest.raises(UpdateError, match=err):
        appimage.download_update("0.9.0", fake_appimage, fetch=fetch)
    assert fake_appimage.read_bytes() == b"old appimage"
    assert not list(fake_appimage.parent.glob(".*.part"))


def test_release_without_an_appimage(tmp_path):
    fetch, _ = release(tmp_path, b"x", name="other.tar.gz")
    with pytest.raises(UpdateError, match="has no"):
        appimage.release_asset("0.9.0", fetch)


def test_restart_runs_the_appimage_without_a_launcher(fake_appimage, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    cmd = self_update.restart_cmd(123)
    assert cmd[-1].endswith(f'exec "{fake_appimage}" --show')


def test_cli_install_flags_refuse_outside_the_appimage(monkeypatch, capsys):
    from ghelper_linux.__main__ import main
    monkeypatch.delenv("APPIMAGE", raising=False)
    assert main(["--uninstall"]) == 2
    assert "bash install.sh --uninstall" in capsys.readouterr().err


def test_install_user_writes_an_appimage_launcher(fake_appimage, tmp_path):
    """install.sh --user as the AppImage runs it: bundled Python, launcher that starts the AppImage. Desktop tools
    are stubbed and the session bus is cut off, so nothing outside tmp_path changes."""
    home, stubs = tmp_path / "home", tmp_path / "stubs"
    home.mkdir()
    stubs.mkdir()
    for tool in ("systemctl", "kwriteconfig6", "kbuildsycoca6", "update-desktop-database", "gsettings", "make"):
        (stubs / tool).write_text("#!/bin/sh\nexit 0\n")
        (stubs / tool).chmod(0o755)
    env = {k: v for k, v in appimage.user_setup_env(fake_appimage).items()
           if not k.startswith(("DBUS_", "XDG_", "KDE", "DESKTOP_SESSION", "WAYLAND", "DISPLAY"))}
    env.update(HOME=str(home), PATH=f"{stubs}:{os.environ['PATH']}", XDG_CONFIG_HOME=str(home / ".config"),
               XDG_DATA_HOME=str(home / ".local/share"), DBUS_SESSION_BUS_ADDRESS="unix:path=/nonexistent",
               QT_QPA_PLATFORM="offscreen", GHELPER_PYTHON=sys.executable)
    r = subprocess.run(appimage.user_setup_cmd(ROOT), env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr + r.stdout
    launcher = home / ".local/bin/ghelper-linux"
    assert launcher.read_text() == appimage.launcher_text(fake_appimage)
    desktop = (home / ".local/share/applications/ghelper-linux.desktop").read_text()
    assert f"Exec={launcher}" in desktop
    assert f"Exec={launcher} --tray" in (home / ".config/autostart/ghelper-linux.desktop").read_text()


class FakeCtl:
    def __init__(self, cfg=None):
        self.cfg, self.saved = dict(cfg or {}), 0

    def save(self):
        self.saved += 1


@pytest.mark.parametrize("kind,outdated,declined,asks", [
    ("git", ["/usr/local/libexec/ghelper-linux-helper"], None, True),      # a git install with an old helper
    ("appimage", ["/usr/local/libexec/ghelper-linux-helper"], None, True),
    ("package", ["/usr/local/libexec/ghelper-linux-helper"], None, False),  # the package owns them
    ("git", [], None, False),                                               # up to date
    ("git", ["x"], __version__, False),                                     # declined for this version
])
def test_offer_system_files(monkeypatch, kind, outdated, declined, asks):
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QMessageBox

    from ghelper_linux.ui import setup_prompt
    _app = QApplication.instance() or QApplication([])  # noqa: F841
    monkeypatch.setattr(self_update, "status", lambda: self_update.Status(kind, ROOT))
    monkeypatch.setattr(appimage, "system_outdated", lambda: outdated)
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a[2]) or QMessageBox.No)
    ctl = FakeCtl({"setup_declined": declined} if declined else {})
    s = setup_prompt.AppImageSetup(ctl, None)
    s.offer_system()
    s.offer_system()                                   # only once per run
    assert len(asked) == (1 if asks else 0)
    if asks:
        assert ctl.cfg["setup_declined"] == __version__
