"""cardwire Smart mode: Standard as Smart, the app list, --dgpu."""
import os

import pytest

from ghelper_linux.backend import gfx, smart


@pytest.fixture
def cw(monkeypatch):
    st = {"mode": gfx.CW_HYBRID, "cli": [], "avail": [0, 1, 3]}
    monkeypatch.setattr(gfx, "_cardwire", lambda method=None: st["mode"] if method is None else
                        st["avail"] if method == "AvailableModes" else None)
    monkeypatch.setattr(gfx, "backend", lambda: "cardwire")
    monkeypatch.setattr(gfx, "mode", lambda: gfx.CW_TO_MODE[st["mode"]])

    def cli(*args):
        st["cli"].append(args)
        return ""
    monkeypatch.setattr(gfx, "_cardwire_cli", cli)
    monkeypatch.setattr(gfx, "standard_smart", False)
    return st


def test_smart_offered_only_when_cardwire_lists_it(cw):
    assert gfx.smart_available()
    cw["avail"] = [0, 1]
    assert not gfx.smart_available()


def test_turning_smart_on_in_standard_switches_now(cw):
    gfx.set_standard_smart(True)
    assert gfx.standard_smart and cw["cli"] == [("set", "smart")]
    cw["mode"] = gfx.CW_SMART
    gfx.set_standard_smart(False)
    assert cw["cli"][-1] == ("set", "hybrid")


def test_turning_smart_on_in_eco_waits_for_standard(cw):
    cw["mode"] = gfx.CW_INTEGRATED
    gfx.set_standard_smart(True)
    assert cw["cli"] == [] and gfx.standard_smart


def test_standard_goes_to_smart_when_chosen(cw, monkeypatch):
    import subprocess
    sets = []
    def run(cmd, **kw):
        sets.append(cmd[2])
        cw["mode"] = {"integrated": gfx.CW_INTEGRATED, "hybrid": gfx.CW_HYBRID, "smart": gfx.CW_SMART}[cmd[2]]
        return subprocess.CompletedProcess(cmd, 0, "", "")
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(gfx, "sync_asusd", lambda values=None: None)
    monkeypatch.setattr(gfx, "_attr", lambda name: None)
    cw["mode"] = gfx.CW_INTEGRATED
    monkeypatch.setattr(gfx, "standard_smart", True)
    gfx._cardwire_set_mode("standard")
    cw["mode"] = gfx.CW_INTEGRATED
    monkeypatch.setattr(gfx, "standard_smart", False)
    gfx._cardwire_set_mode("standard")
    assert sets == ["smart", "hybrid"]


class Iface:
    def __init__(self):
        self.set = []

    def GetAppPolicies(self):                         # noqa: N802 - D-Bus method name
        return {"org.mozilla.firefox": ("Firefox", ["org.mozilla.firefox.desktop"], ["firefox"], 0),
                "steam": ("", [], [], 1)}

    def SetAppPolicy(self, app_id, policy):             # noqa: N802
        self.set.append((app_id, int(policy)))


def test_app_list_and_policy(monkeypatch):
    i = Iface()
    monkeypatch.setattr(smart, "_iface", lambda: i)
    assert [(a.name, a.allowed) for a in smart.apps()] == [("Firefox", False), ("steam", True)]
    smart.set_allowed("steam", False)
    assert i.set == [("steam", 0)]


def test_dgpu_launch_through_cardwire_or_offload(monkeypatch):
    monkeypatch.setattr(gfx, "backend", lambda: "cardwire")
    monkeypatch.setattr(smart.shutil, "which", lambda n: "/usr/bin/cardwire")
    assert smart.launch_argv(["blender"]) == (["cardwire", "launch", "--", "blender"], {})
    monkeypatch.setattr(gfx, "backend", lambda: "sysfs")
    argv, env = smart.launch_argv(["blender", "-b"])
    assert argv == ["blender", "-b"] and env["__NV_PRIME_RENDER_OFFLOAD"] == "1"
    with pytest.raises(smart.SmartError, match="usage"):
        smart.launch_argv([])


def test_app_list_dialog(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QCheckBox
    QApplication.instance() or QApplication([])
    from ghelper_linux.ui.smart_apps import SmartApps
    i = Iface()
    monkeypatch.setattr(smart, "_iface", lambda: i)
    d = SmartApps()
    boxes = d.area.widget().findChildren(QCheckBox)
    assert [b.text() for b in boxes] == ["Firefox", "steam"]
    boxes[0].setChecked(True)
    assert i.set == [("org.mozilla.firefox", 1)]
