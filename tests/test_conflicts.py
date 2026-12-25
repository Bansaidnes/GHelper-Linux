"""Conflict check (tlp / auto-cpufreq / TuneD, envycontrol, UPower charge limit), its helper command, and the
diagnostics report's redaction."""
import importlib.util
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

from ghelper_linux.backend import conflicts, diagnostics

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def env(monkeypatch):
    monkeypatch.delenv("GHELPER_OFFLINE", raising=False)
    st = {"active": set(), "envy": False, "upower": None}
    monkeypatch.setattr(conflicts, "_active", lambda u: u in st["active"])
    monkeypatch.setattr(conflicts, "_envycontrol", lambda: st["envy"])
    monkeypatch.setattr(conflicts, "upower_threshold", lambda: st["upower"])
    return st


def test_nothing_found(env):
    assert conflicts.find(80) == []


def test_power_tools_are_listed_with_a_fix(env):
    env["active"] = {"tlp.service", "tuned.service"}
    found = conflicts.find(80)
    assert [c.key for c in found] == ["tlp.service", "tuned.service"]
    assert found[0].fix == "Turn TLP off"


def test_envycontrol_has_no_automatic_fix(env):
    env["envy"] = True
    (c,) = conflicts.find(None)
    assert c.key == "envycontrol" and not c.fix and "envycontrol --reset" in c.text


def test_upower_limit_only_when_it_differs(env):
    env["upower"] = 80
    assert conflicts.find(80) == []
    assert conflicts.find(None) == []           # we set no limit: theirs doesn't fight ours
    (c,) = conflicts.find(60)
    assert c.key == "upower" and "80%" in c.text and "60%" in c.text


def test_fix_disables_units_through_the_helper(monkeypatch):
    from ghelper_linux import sysfs
    calls = []
    monkeypatch.setattr(sysfs, "run_helper", lambda *a: calls.append(a) or "")
    assert conflicts.fix(conflicts.Conflict("tlp.service", "x", "y")) == "TLP turned off"
    assert calls == [("disable-conflict", "tlp.service")]
    with pytest.raises(RuntimeError):
        conflicts.fix(conflicts.Conflict("envycontrol", "x"))


@pytest.fixture(scope="module")
def helper():
    loader = SourceFileLoader("ghelper_helper_c", str(ROOT / "helper" / "ghelper-linux-helper"))
    spec = importlib.util.spec_from_loader("ghelper_helper_c", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def test_helper_disables_only_known_units(helper, monkeypatch, capsys):
    monkeypatch.setattr(helper.os, "geteuid", lambda: 0)
    runs = []
    monkeypatch.setattr(helper, "xgm_run", lambda args, timeout=60: runs.append(args) or "")
    helper.main(["disable-conflict", "tlp.service"])
    assert runs == [["systemctl", "disable", "--now", "tlp.service"]]
    for bad in ("sshd.service", "tlp.service; rm", "../tlp.service"):
        with pytest.raises(SystemExit):
            helper.main(["disable-conflict", bad])
    assert len(runs) == 1


def test_helper_no_longer_accepts_pci_remove(helper):
    assert not any("remove" in r.pattern or "rescan" in r.pattern for r, _ in helper.WRITE_RULES)


def test_diagnostics_redacts_host_user_and_home(monkeypatch):
    monkeypatch.setattr(diagnostics.socket, "gethostname", lambda: "zephyrus-box")
    monkeypatch.setattr(diagnostics.getpass, "getuser", lambda: "alice")
    monkeypatch.setattr(diagnostics.os.path, "expanduser", lambda p: "/home/alice")
    out = diagnostics.redact("Dec 09 zephyrus-box ghelper[1]: /home/alice/.config/x by alice, malice")
    assert out == "Dec 09 <host> ghelper[1]: ~/.config/x by <user>, malice"


def test_diagnostics_issue_url_has_the_version():
    from ghelper_linux import __version__
    url = diagnostics.issue_url()
    assert url.startswith(diagnostics.ISSUES + "?body=") and __version__ in url


def test_upower_fix_sets_our_limit_again(monkeypatch):
    """UPower writes 100 when it turns its own limit off: the app's limit is set again after."""
    order = []
    monkeypatch.setattr(conflicts, "_with_battery", lambda fn: order.append("upower off") or True)
    conflicts.fix(conflicts.Conflict("upower", "x", "y"), lambda: order.append("ours again"))
    assert order == ["upower off", "ours again"]
    monkeypatch.setattr(conflicts, "_with_battery", lambda fn: None)
    with pytest.raises(RuntimeError, match="battery"):
        conflicts.fix(conflicts.Conflict("upower", "x", "y"))


def test_helper_restarts_only_known_gpu_monitors(helper, monkeypatch, capsys):
    monkeypatch.setattr(helper.os, "geteuid", lambda: 0)
    runs = []
    monkeypatch.setattr(helper, "xgm_run", lambda args, timeout=60: runs.append(args) or "")
    helper.main(["restart-gpu-monitor", "lactd.service"])
    assert runs == [["systemctl", "try-restart", "lactd.service"]]
    for bad in ("sshd.service", "lactd", "lactd.service x"):
        with pytest.raises(SystemExit):
            helper.main(["restart-gpu-monitor", bad])
    assert len(runs) == 1


def test_helper_announces_only_graphics_cards(helper, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(helper.os, "geteuid", lambda: 0)
    monkeypatch.setenv("GHELPER_HELPER_TEST", "1")
    monkeypatch.setenv("GHELPER_SYSFS_ROOT", str(tmp_path))
    for name in ("card0", "renderD128", "card0-HDMI-A-1"):
        d = tmp_path / "sys/class/drm" / name
        d.mkdir(parents=True)
        (d / "uevent").write_text("")
    helper.main(["announce-gpu", "card0"])
    assert (tmp_path / "sys/class/drm/card0/uevent").read_text() == "add"
    for bad in ("card9", "renderD128", "card0-HDMI-A-1", "../card0", "card0\n", ""):
        with pytest.raises(SystemExit):
            helper.main(["announce-gpu", bad])
    assert (tmp_path / "sys/class/drm/renderD128/uevent").read_text() == ""
