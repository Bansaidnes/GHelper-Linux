import os
import subprocess

from ghelper_linux.overlay import mangohud

HEADER = ("v1\n0.8.4\n---------------------SYSTEM INFO---------------------\nos,cpu,gpu,ram,kernel,driver,cpuscheduler\n"
          "x,y,z,1,k,d,s\n--------------------FRAME METRICS--------------------\nfps,frametime,cpu_load\n")


def setup(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    d = mangohud.ensure_dir()
    assert d == tmp_path / "ghelper-linux" / "mangohud" and d.is_dir()
    return d


def test_config_and_launch_option(monkeypatch, tmp_path):
    d = setup(monkeypatch, tmp_path)
    c = (d / "ghelper.conf").read_text()
    lines = c.splitlines()
    assert "no_display" not in lines and "autostart_log=1" in lines and f"output_folder={d}" in lines
    assert "alpha=0" in lines and "background_alpha=0" in lines and "log_interval=50" in lines
    assert mangohud.launch_option() == f'MANGOHUD_CONFIGFILE="{d}/ghelper.conf" mangohud %command%'


def test_read_fps_newest_fresh_log(monkeypatch, tmp_path):
    d = setup(monkeypatch, tmp_path)
    assert mangohud.read_fps() is None
    old = d / "tlou-ii.exe_2026-12-12_20-00-00.csv"
    old.write_text(HEADER + "30.0,33,1\n")
    os.utime(old, (1000, 1000))
    new = d / "sober_2026-12-12_21-00-00.csv"
    new.write_text(HEADER + "50,20,1\n3000,0.33,1\n50,20,1\n40,25,1\n61.")   # last line still being written
    os.utime(new, (2000, 2000))
    (d / "sober_2026-12-12_21-00-00.csv_summary.csv").write_text("0.1% Min FPS\n1,2\n")
    assert round(mangohud.read_fps(now=2001), 1) == round(4000 / 65.33, 1)    # mean frame time, not one frame
    assert mangohud.read_fps(now=2000 + mangohud.FRESH_S + 1) is None          # the game has ended


def test_read_fps_before_first_frame_line(monkeypatch, tmp_path):
    d = setup(monkeypatch, tmp_path)
    (d / "game_x.csv").write_text(HEADER)
    assert mangohud.read_fps() is None


def test_cleanup_keeps_live_logs(monkeypatch, tmp_path):
    d = setup(monkeypatch, tmp_path)
    live, dead, other = d / "a.csv", d / "b.csv", d / "notes.txt"
    for p in (live, dead, other):
        p.write_text("x")
    os.utime(live, (5000, 5000))
    os.utime(dead, (100, 100))
    os.utime(other, (100, 100))
    mangohud.cleanup(now=5010)
    assert live.exists() and not dead.exists() and other.exists()


def test_flatpak_metadata_parsing():
    app = "[Application]\nname=org.vinegarhq.Sober\nruntime=org.gnome.Platform/x86_64/51\nsdk=org.gnome.Sdk/x86_64/51\n"
    assert mangohud.parse_runtime(app) == "org.gnome.Platform//51"
    rt = ("[Runtime]\nname=org.gnome.Platform\n\n[Extension org.freedesktop.Platform.GL]\nversion=26.08\n\n"
          "[Extension org.freedesktop.Platform.VulkanLayer]\nversion = 26.08\ndirectory = lib/extensions/vulkan\n")
    assert mangohud.parse_layer_branch(rt) == "26.08"
    assert mangohud.parse_layer_branch("[Runtime]\n") is None


class Flatpak:
    def __init__(self, have_ext=False):
        self.calls, self.have_ext = [], have_ext

    def __call__(self, cmd, *a, **k):
        self.calls.append(cmd)
        out, rc = "", 0
        if cmd[:3] == ["flatpak", "info", "-m"]:
            ref = cmd[3]
            if ref == mangohud.SOBER:
                out = "[Application]\nruntime=org.gnome.Platform/x86_64/51\n"
            elif ref == "org.gnome.Platform//51":
                out = "[Extension org.freedesktop.Platform.VulkanLayer]\nversion=26.08\n"
            elif ref == f"{mangohud.EXT}//26.08" and self.have_ext:
                out = "[Runtime]\n"
            else:
                rc = 1
        elif cmd[:2] == ["flatpak", "install"]:
            self.have_ext = True
        return subprocess.CompletedProcess(cmd, rc, out, "")


def test_setup_sober_installs_layer_and_overrides(monkeypatch, tmp_path):
    d = setup(monkeypatch, tmp_path)
    fp = Flatpak()
    monkeypatch.setattr(subprocess, "run", fp)
    assert mangohud.setup_sober() == ""
    installs = [c for c in fp.calls if c[:2] == ["flatpak", "install"]]
    assert installs == [["flatpak", "install", "--user", "-y", "--noninteractive", "flathub", f"{mangohud.EXT}//26.08"]]
    ov = [c for c in fp.calls if c[:2] == ["flatpak", "override"]][0]
    assert "--env=MANGOHUD=1" in ov and f"--env=MANGOHUD_CONFIGFILE={d}/ghelper.conf" in ov
    assert "--unset-env=MANGOHUD_CONFIG" in ov
    assert f"--filesystem={d}:create" in ov and ov[-1] == mangohud.SOBER
    fp.calls.clear()
    assert mangohud.setup_sober() == ""                    # already installed: no second download
    assert not [c for c in fp.calls if c[:2] == ["flatpak", "install"]]


def test_sober_ready_reads_override(monkeypatch, tmp_path):
    setup(monkeypatch, tmp_path)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(subprocess, "run", Flatpak(have_ext=True))
    assert mangohud.sober_ready() is False
    f = tmp_path / "data" / "flatpak" / "overrides" / mangohud.SOBER
    f.parent.mkdir(parents=True)
    f.write_text(f"[Environment]\nMANGOHUD=1\nMANGOHUD_CONFIG=old\nMANGOHUD_CONFIGFILE={mangohud.config_path()}\n")
    assert mangohud.sober_ready() is False                 # the old inline config is still set
    f.write_text(f"[Context]\nunset-environment=MANGOHUD_CONFIG;\n\n[Environment]\nMANGOHUD_CONFIG=\nMANGOHUD=1\n"
                 f"MANGOHUD_CONFIGFILE={mangohud.config_path()}\n")             # what flatpak override writes
    assert mangohud.sober_ready() is True


def test_fps_uses_only_recent_samples(monkeypatch, tmp_path):
    d = setup(monkeypatch, tmp_path)
    f = d / "g.csv"
    f.write_text(HEADER + "".join("30,33.3,1\n" for _ in range(20)) + "".join("100,10,1\n" for _ in range(30)))
    assert mangohud.last_fps(f) == 100.0


def test_refresh_only_once_set_up(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    mangohud.refresh()
    assert not mangohud.log_dir().exists()
    mangohud.log_dir().mkdir(parents=True)
    old = mangohud.log_dir() / "game_old.csv"
    old.write_text("x")
    os.utime(old, (100, 100))
    mangohud.refresh()
    assert mangohud.config_path().read_text() == mangohud.config_text()
    assert not old.exists()                                # cleaned at app start too
