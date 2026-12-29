"""Root-helper allowlist logic, tested against fake sysfs trees (GHELPER_HELPER_TEST=1)."""
import importlib.util
import shutil
from importlib.machinery import SourceFileLoader
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).parent / "fixtures" / "sysfs"


@pytest.fixture(scope="module")
def helper():
    loader = SourceFileLoader("ghelper_helper", str(ROOT / "helper" / "ghelper-linux-helper"))
    spec = importlib.util.spec_from_loader("ghelper_helper", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """A writable copy of a fixture tree."""
    def make(name):
        dst = tmp_path / name
        shutil.copytree(FIX / name, dst)
        monkeypatch.setenv("GHELPER_HELPER_TEST", "1")
        monkeypatch.setenv("GHELPER_SYSFS_ROOT", str(dst))
        return dst
    return make


def test_root_ignored_without_test_flag(helper, monkeypatch):
    monkeypatch.delenv("GHELPER_HELPER_TEST", raising=False)
    monkeypatch.setenv("GHELPER_SYSFS_ROOT", "/tmp/evil")
    assert helper.root() == "" and helper.rp("/sys/x") == "/sys/x"
    monkeypatch.setenv("GHELPER_HELPER_TEST", "0")
    assert helper.root() == ""


GOOD = [
    ("/sys/class/firmware-attributes/asus-armoury/attributes/ppt_pl1_spl/current_value", "65"),
    ("/sys/firmware/acpi/platform_profile", "quiet"),
    ("/sys/class/power_supply/BAT1/charge_control_end_threshold", "80"),
    ("/sys/class/hwmon/hwmon7/pwm1_enable", "1"),
    ("/sys/class/hwmon/hwmon7/pwm1_auto_point1_pwm", "255"),
    ("/sys/class/hwmon/hwmon7/pwm1_auto_point1_temp", "30"),
    ("/sys/devices/platform/asus-nb-wmi/panel_od", "1"),
    ("/sys/devices/platform/asus-nb-wmi/throttle_thermal_policy", "2"),
]


@pytest.mark.parametrize("path,val", GOOD)
def test_allowed_writes(helper, fake, path, val):
    root = fake("gu605cw")
    helper.do_write(path, val)
    assert (root / path.lstrip("/")).read_text() == val


def test_leds_allowed(helper, fake):
    root = fake("gu605cw")
    led = root / "sys/class/leds/asus::kbd_backlight"
    led.mkdir(parents=True)
    for a in ("brightness", "kbd_rgb_mode", "multi_intensity", "kbd_rgb_state", "other"):
        (led / a).write_text("0\n")
    helper.do_write("/sys/class/leds/asus::kbd_backlight/brightness", "3")
    helper.do_write("/sys/class/leds/asus::kbd_backlight/kbd_rgb_mode", "0 1 255 0 0 0")
    helper.do_write("/sys/class/leds/asus::kbd_backlight/multi_intensity", "255 0 0")
    with pytest.raises(helper.WriteRefused):
        helper.do_write("/sys/class/leds/asus::kbd_backlight/other", "1")
    with pytest.raises(helper.WriteRefused):
        helper.do_write("/sys/class/leds/input3::capslock/brightness", "1")


BAD = [
    "/etc/passwd",
    "/sys/class/hwmon/hwmon6/pwm1_enable",                   # the plain asus hwmon, not the curve one
    "/sys/class/hwmon/hwmon7/pwm4_enable",
    "/sys/class/hwmon/hwmon7/pwm1_auto_point9_pwm",
    "/sys/class/hwmon/hwmon7/name",
    "/sys/devices/platform/asus-nb-wmi/../../../../etc/passwd",
    "/sys/class/hwmon/../../etc/shadow",
    "/sys/devices/platform/asus-nb-wmi/hwmon/hwmon7/pwm1_enable",
    "/sys/devices/platform/asus-nb-wmi/evil",
    "/sys/class/power_supply/ACAD/online",
    "/sys/class/power_supply/BAT1/charge_control_end_threshold/",
    "sys/firmware/acpi/platform_profile",
    "/sys/class/drm/card0/device/pp_od_clk_voltage",          # card0 is NVIDIA here
    "/sys/firmware/acpi//platform_profile",
    "/sys/class/hwmon/hwmon7/pwm1_enable\0x",
]


@pytest.mark.parametrize("path", BAD)
def test_refused_paths(helper, fake, path):
    fake("gu605cw")
    with pytest.raises(helper.WriteRefused):
        helper.validate_write(path, "1")


@pytest.mark.parametrize("val", ["", "1;rm", "$(id)", "a/b", "1\n2", "a" * 65, "1.5", "../x", "`x`", "é"])
def test_refused_values(helper, fake, val):
    fake("gu605cw")
    with pytest.raises(helper.WriteRefused):
        helper.validate_write("/sys/firmware/acpi/platform_profile", val)


@pytest.mark.parametrize("val", ["-1", "0", "balanced", "low-power", "a b_c", "255 0 0"])
def test_accepted_values(helper, fake, val):
    fake("gu605cw")
    assert helper.validate_write("/sys/firmware/acpi/platform_profile", val)


def test_symlink_escape_refused(helper, fake, tmp_path):
    root = fake("gu605cw")
    secret = tmp_path / "secret"
    secret.write_text("x")
    link = root / "sys/firmware/acpi/platform_profile"
    link.unlink()
    link.symlink_to(secret)
    with pytest.raises(helper.WriteRefused):
        helper.validate_write("/sys/firmware/acpi/platform_profile", "1")


def test_drm_amd_only(helper, fake):
    root = fake("tuf_fa507")
    helper.do_write("/sys/class/drm/card0/device/power_dpm_force_performance_level", "manual")
    helper.do_write("/sys/class/drm/card0/device/pp_od_clk_voltage", "c")
    assert (root / "sys/class/drm/card0/device/power_dpm_force_performance_level").read_text() == "manual"
    (root / "sys/class/drm/card0/device/vendor").write_text("0x10de\n")
    with pytest.raises(helper.WriteRefused):
        helper.validate_write("/sys/class/drm/card0/device/pp_od_clk_voltage", "c")


def test_boost_intel_vs_amd(helper, fake):
    root = fake("tuf_fa507")  # AMD: cpufreq/boost
    helper.set_boost(False)
    assert (root / "sys/devices/system/cpu/cpufreq/boost").read_text() == "0"
    helper.set_boost(True)
    assert (root / "sys/devices/system/cpu/cpufreq/boost").read_text() == "1"
    nt = root / "sys/devices/system/cpu/intel_pstate/no_turbo"  # intel_pstate wins when present, inverted
    nt.parent.mkdir(parents=True)
    nt.write_text("0")
    helper.set_boost(False)
    assert nt.read_text() == "1"


def test_boost_unavailable_dies(helper, fake):
    root = fake("gu605cw")
    (root / "sys/devices/system/cpu/intel_pstate/no_turbo").unlink()   # neither boost control present
    with pytest.raises(SystemExit):
        helper.set_boost(True)


def test_find_nvidia_bdf(helper, fake):
    fake("gu605cw")
    assert helper.find_nvidia_bdf() == "0000:01:00.0"
    fake("ally_rc71l")
    assert helper.find_nvidia_bdf() is None
    fake("amd_ga403")
    assert helper.find_nvidia_bdf() == "0000:01:00.0"


def test_ryzenadj_validation(helper):
    assert helper.validate_ryzenadj(["--stapm-limit", "45000", "--set-coall=-20"]) == \
        ["--stapm-limit=45000", "--set-coall=-20"]
    for bad in (["--stapm-limit"], ["--stapm-limit", "x"], ["--power-saving"], ["--info"], ["--tctl-temp=9;ls"],
                ["--slow-limit", "1", "--dump-table"], [], ["--stapm-limit", "0x10"], ["-q"]):
        with pytest.raises(helper.WriteRefused):
            helper.validate_ryzenadj(bad)


def test_ryzenadj_only_trusted_dirs(helper):
    assert helper.RYZENADJ_DIRS == ("/usr/bin", "/usr/local/bin")


def test_usb_camera_authorized(helper, fake):
    root = fake("gu605cw")
    cam = root / "sys/bus/usb/devices/3-5"
    (cam / "3-5:1.0").mkdir(parents=True)
    (cam / "3-5:1.0/bInterfaceClass").write_text("0e\n")
    (cam / "authorized").write_text("1\n")
    (root / "run").mkdir()
    disk = root / "sys/bus/usb/devices/3-7"
    (disk / "3-7:1.0").mkdir(parents=True)
    (disk / "3-7:1.0/bInterfaceClass").write_text("08\n")
    (disk / "authorized").write_text("0\n")
    with pytest.raises(helper.WriteRefused):          # not a camera
        helper.validate_write("/sys/bus/usb/devices/3-7/authorized", "0")
    with pytest.raises(helper.WriteRefused):          # never switched off by us
        helper.validate_write("/sys/bus/usb/devices/3-7/authorized", "1")
    with pytest.raises(helper.WriteRefused):
        helper.validate_write("/sys/bus/usb/devices/3-5/authorized", "2")
    helper.do_write("/sys/bus/usb/devices/3-5/authorized", "0")
    assert (cam / "authorized").read_text() == "0"
    (cam / "3-5:1.0/bInterfaceClass").unlink()        # interfaces vanish while de-authorised
    helper.do_write("/sys/bus/usb/devices/3-5/authorized", "1")
    assert (cam / "authorized").read_text() == "1"
    assert (root / "run/ghelper-linux-cameras").read_text() == ""


def test_fnlock_and_screenpad_rules(helper):
    for p in ("/sys/devices/platform/asus-nb-wmi/fnlock_default", "/sys/devices/platform/asus-nb-wmi/camera",
              "/sys/bus/hid/drivers/asus/0003:0B05:19B6.0001/fn_lock",
              "/sys/class/backlight/asus_screenpad/brightness"):
        assert any(rx.fullmatch(p) for rx, _ in helper.WRITE_RULES), p
    assert not any(rx.fullmatch("/sys/class/backlight/intel_backlight/brightness") for rx, _ in helper.WRITE_RULES)


# ------------------------------------------------------------------ tgp-raw: GPU Power through asus-nb-wmi debugfs
def _wmi(root, value):
    d = root / "sys/kernel/debug/asus-nb-wmi"
    d.mkdir(parents=True)
    for n in ("dev_id", "ctrl_param"):
        (d / n).write_text("0x00000000\n")
    (d / "devs").write_text(f"DEVS(0x120098, {value:#x}) = 0x1\n")     # what the kernel prints after the call
    (d / "dsts").write_text(f"DSTS(0x120098) = {0x10000 | value:#x}\n")
    return d


def test_tgp_raw_writes_dev_id_and_value_and_checks_readback(helper, fake, monkeypatch):
    root = fake("gu605cw")
    d = _wmi(root, 20)
    monkeypatch.setattr(helper, "raw_tgp_max", lambda: 75)
    helper.set_raw_tgp(20)
    assert (d / "dev_id").read_text() == "0x120098" and (d / "ctrl_param").read_text() == "0x14"


def test_tgp_raw_refuses_out_of_range_other_boards_and_locked_kernels(helper, fake, monkeypatch):
    root = fake("gu605cw")
    _wmi(root, 20)
    monkeypatch.setattr(helper, "raw_tgp_max", lambda: 75)
    with pytest.raises(helper.WriteRefused):
        helper.set_raw_tgp(76)
    with pytest.raises(helper.WriteRefused):
        helper.set_raw_tgp(-1)
    (root / "sys/kernel/security").mkdir(parents=True)
    (root / "sys/kernel/security/lockdown").write_text("none [integrity] confidentiality\n")
    with pytest.raises(SystemExit) as e:
        helper.set_raw_tgp(20)
    assert e.value.code == 5
    (root / "sys/kernel/security/lockdown").write_text("[none] integrity confidentiality\n")
    (root / "sys/class/dmi/id/board_name").write_text("GU605CP\n")
    with pytest.raises(helper.WriteRefused):
        helper.set_raw_tgp(20)


def test_tgp_raw_fails_when_the_firmware_disagrees(helper, fake, monkeypatch):
    root = fake("gu605cw")
    _wmi(root, 30)                                   # dsts reads back 30 after writing 20
    monkeypatch.setattr(helper, "raw_tgp_max", lambda: 75)
    with pytest.raises(SystemExit) as e:
        helper.set_raw_tgp(20)
    assert e.value.code == 1


def test_tgp_raw_max_without_nvml_uses_upstreams_fallback(helper, fake, monkeypatch, tmp_path):
    fake("gu605cw")
    monkeypatch.setattr(helper, "STATE", str(tmp_path / "gpu.json"))
    monkeypatch.setattr(helper, "nvml", lambda: (_ for _ in ()).throw(SystemExit(1)))
    assert helper.raw_tgp_max() == helper.RAW_TGP_FALLBACK_MAX
    helper.save_state(raw_tgp_max=75)                 # read once through NVML, then kept
    assert helper.raw_tgp_max() == 75


def test_tgp_raw_probe_is_read_only(helper, fake, monkeypatch, capsys):
    root = fake("gu605cw")
    d = _wmi(root, 20)
    monkeypatch.setattr(helper, "raw_tgp_max", lambda: 75)
    helper.probe_raw_tgp()
    assert capsys.readouterr().out.split() == ["20", "75"]
    assert (d / "ctrl_param").read_text() == "0x00000000\n"       # nothing written but the selector
    (d / "dsts").write_text("DSTS(0x120098) = 0xfffffffe\n")      # the firmware doesn't know the ID
    with pytest.raises(SystemExit) as e:
        helper.probe_raw_tgp()
    assert e.value.code == 6


# ------------------------------------------------------------------ headset mic on the 3.5 mm jack
@pytest.fixture
def jack(helper, fake, monkeypatch):
    root = fake("gu605cw")
    for d in ("etc/modprobe.d", "usr/lib/modprobe.d", "usr/lib/firmware", "sys/module/snd_hda_intel/parameters"):
        (root / d).mkdir(parents=True, exist_ok=True)
    (root / "sys/module/snd_hda_intel/parameters/patch").write_text("(null)\n")
    (root / "sys/class/sound/hwC1D0/init_verbs").write_text("")
    live, verbs = [], []
    monkeypatch.setattr(helper, "hda_write_coefs", lambda card, coefs: live.append((card, coefs)))
    real = helper._write_sys_err

    def write(path, value):
        if path.endswith("/init_verbs"):                    # each write adds a line, as in the kernel
            verbs.append(value)
            (root / path.lstrip("/")).write_text("\n".join(verbs) + "\n")
            return None, 0
        return real(path, value)
    monkeypatch.setattr(helper, "_write_sys_err", write)
    return root, live, verbs


FW, CONF = "usr/lib/firmware/ghelper-linux-jack-mic.fw", "etc/modprobe.d/ghelper-linux-jack-mic.conf"


def test_jack_mic_on_and_off(helper, jack):
    jack, live, verbs = jack
    helper.jack_mic(True)
    assert (jack / FW).read_text() == ("[codec]\n0x10ec0285 0x10431034 0\n\n[verb]\n0x20 0x500 0x0045\n"
                                       "0x20 0x400 0xd689\n0x20 0x500 0x004a\n0x20 0x400 0x2010\n")
    assert "\noptions snd-hda-intel patch=ghelper-linux-jack-mic.fw,ghelper-linux-jack-mic.fw," in (jack / CONF).read_text()
    assert live == [("hwC1D0", ((0x45, 0xd689), (0x4a, 0x2010)))]
    assert verbs == ["0x20 0x500 0x0045", "0x20 0x400 0xd689", "0x20 0x500 0x004a", "0x20 0x400 0x2010"]
    helper.jack_mic(True)
    assert len(verbs) == 4                             # not added a second time
    helper.jack_mic(False)
    assert not (jack / FW).exists() and not (jack / CONF).exists() and live[-1] == ("hwC1D0", ((0x45, 0x5289),))
    helper.jack_mic(False)                                  # nothing there: fine


def test_jack_mic_refusals_install_nothing(helper, jack, monkeypatch):
    jack = jack[0]

    def refused(match, exc=helper.WriteRefused):
        with pytest.raises(exc, match=match):
            helper.jack_mic(True)
        assert not (jack / FW).exists() and not (jack / CONF).exists()

    other = jack / "etc/modprobe.d/gu605-boom-mic.conf"
    other.write_text("# x\noptions snd-hda-intel patch=a.fw,a.fw\n")
    refused("gu605-boom-mic.conf already sets a patch")
    other.write_text("#options snd-hda-intel patch=a.fw\noptions snd-hda-intel power_save=1 probe_mask=1\n")
    assert helper.other_hda_patch() is None
    ssid = jack / "sys/class/sound/hwC1D0/subsystem_id"
    ssid.write_text("0x10431024\n")
    refused("isn't the one")
    ssid.write_text("0x10431034\n")
    param = jack / "sys/module/snd_hda_intel/parameters/patch"
    param.unlink()
    refused("can't load sound patch files")
    param.write_text("(null)\n")

    def broken(_card, _coefs):
        raise OSError(5, "the codec kept 0x5289 in 0x45")
    monkeypatch.setattr(helper, "hda_write_coefs", broken)
    refused("the codec kept", OSError)


def test_hda_verb_encoding(helper, fake, monkeypatch):
    """The same words the tested installer sent: coefficient index, value, then a read-back."""
    import fcntl
    import struct
    root = fake("gu605cw")
    (root / "dev/snd").mkdir(parents=True)
    (root / "dev/snd/hwC1D0").write_text("")
    sent, codec = [], {"i": 0, 0x45: 0x5289}

    def ioctl(_fd, req, buf):
        assert req == 0xC0084811
        word = struct.unpack("II", buf)[0]
        sent.append(word)
        verb, param = word >> 16 & 0xff, word & 0xffff
        res = 0
        if verb == 5:
            codec["i"] = param
        elif verb == 4:
            codec[codec["i"]] = param
        elif verb == 0xC:
            res = codec[codec["i"]]
        buf[:] = struct.pack("II", word, res)
    monkeypatch.setattr(fcntl, "ioctl", ioctl)
    helper.hda_write_coefs("hwC1D0", ((0x45, 0xd689),))
    assert sent == [0x20050045, 0x2004d689, 0x20050045, 0x200C0000]
