"""AppStream metadata: well-formed, and its newest release is this version with the changelog's date."""
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from ghelper_linux import __version__

ROOT = Path(__file__).resolve().parent.parent
META = ROOT / "packaging" / "io.github.Bansaidnes.GHelper_Linux.metainfo.xml"


def test_newest_release_is_this_version():
    rel = ET.parse(META).getroot().find("releases").findall("release")
    assert rel[0].get("version") == __version__
    log = (ROOT / "docs/site/changelog.md").read_text()
    dates = dict(re.findall(r"^## (\d+\.\d+\.\d+) \((\d{4}-\d\d-\d\d)\)", log, re.M))
    for r in rel:
        assert dates.get(r.get("version")) == r.get("date"), r.get("version")


def test_launchable_is_the_installed_desktop_file():
    root = ET.parse(META).getroot()
    assert root.find("launchable").text == "ghelper-linux.desktop"
    assert (ROOT / "packaging" / "ghelper-linux.desktop").exists()
    for shot in root.iter("image"):
        name = shot.text.rsplit("/", 1)[-1]
        assert (ROOT / "docs/site/shots" / name).exists(), name


@pytest.mark.skipif(not shutil.which("appstreamcli"), reason="appstreamcli not installed")
def test_appstreamcli_validates():
    p = subprocess.run(["appstreamcli", "validate", "--no-net", str(META)], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
