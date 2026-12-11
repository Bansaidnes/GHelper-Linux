"""Small backend fixes: backlight choice, MangoHud fps_limit, config saves racing a writer."""
import threading

from ghelper_linux import config
from ghelper_linux.backend import ally, toggles


def _bl(root, name, kind):
    d = root / name
    d.mkdir()
    (d / "brightness").write_text("10\n")
    (d / "type").write_text(kind + "\n")
    return str(d)


def test_brightness_key_never_picks_the_screenpad(tmp_path):
    devs = [_bl(tmp_path, "asus_screenpad", "raw"), _bl(tmp_path, "intel_backlight", "raw"),
            _bl(tmp_path, "acpi_video0", "firmware")]
    assert toggles.main_backlight(devs).endswith("intel_backlight")


def test_brightness_key_prefers_raw_over_platform(tmp_path):
    devs = [_bl(tmp_path, "acpi_video0", "platform"), _bl(tmp_path, "nvidia_0", "raw"),
            _bl(tmp_path, "amdgpu_bl1", "raw")]
    assert toggles.main_backlight(devs).endswith("amdgpu_bl1")


def test_fps_limit_method_is_not_the_limit(tmp_path):
    conf = tmp_path / "MangoHud.conf"
    conf.write_text("fps_limit_method=late\nfps_limit=60\nlegacy_layout=0\n")
    assert ally.read_fps_limit(str(conf)) == 60
    ally.write_fps_limit(90, str(conf))
    assert conf.read_text().splitlines()[:2] == ["fps_limit_method=late", "fps_limit=90"]


def test_config_save_survives_a_writer_on_another_thread(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PATH", tmp_path / "config.json")
    cfg = {f"k{i}": {"v": i} for i in range(2000)}
    stop = threading.Event()

    def writer():
        i = 0
        while not stop.is_set():
            cfg[f"x{i % 50}"] = i
            cfg.pop(f"x{(i + 25) % 50}", None)
            i += 1
    t = threading.Thread(target=writer, daemon=True)
    t.start()
    try:
        for _ in range(20):
            config.save(cfg)
    finally:
        stop.set()
        t.join()
    assert (tmp_path / "config.json").exists()
