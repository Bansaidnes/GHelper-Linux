"""Speaker fix and tuning for the 2024+ Zephyrus G14/G16 (backend/speakers.py), against the GU605CW fixture."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from ghelper_linux.backend import speakers as sp

FIX = Path(__file__).parent / "fixtures" / "sysfs" / "gu605cw"
SINK = "alsa_output.pci-0000_00_1f.3.analog-stereo"


@pytest.fixture
def fake():
    return sp.FakeSys(FIX)


@pytest.fixture
def spk(fake, tmp_path):
    return sp.Speakers("ROG Zephyrus G16 GU605CW_GU605CW", fake, tmp_path, "/home/u/.local/bin/ghelper-linux")


def test_models():
    for name in ("ROG Zephyrus G14 GA403UV_GA403UV", "ROG Zephyrus G16 GU605CW_GU605CW",
                 "ROG Zephyrus G16 GA605WV_GA605WV"):
        assert sp.model_supported(name)
    for name in ("ROG Zephyrus G16 GU604VY_GU604VY", "ROG Zephyrus G14 GA402XV_GA402XV", "ROG Strix G834JY"):
        assert not sp.model_supported(name)
    assert sp.measured_model("ROG Zephyrus G16 GU605CW_GU605CW")
    assert sp.measured_model("ROG Zephyrus G14 GA403UV_GA403UV")
    assert not sp.measured_model("ROG Zephyrus G16 GA605WV_GA605WV")


def test_presets_match_what_was_tuned_by_ear():
    assert sp.PRESETS["tuned"] == [(180.0, 1.0, 3.0), (4500.0, 1.1, 4.0)]
    assert sp.PRESETS["bass"] == [(105.0, 1.0, 1.5), (170.0, 1.0, 3.5), (4500.0, 1.1, 4.0)]
    assert sp.PRESETS["flat"] == []
    assert sp.HIGHPASS_HZ == 75.0


def test_settings_normalise():
    assert sp.settings({}) == sp.default_settings()
    s = sp.settings({"speakers": {"mode": "bogus", "eq": [1, 2], "loudness": False, "junk": 1}})
    assert s["mode"] == "default" and s["eq"] == [1.0, 2.0] + [0.0] * 7 and s["loudness"] is False
    assert "junk" not in s


def test_find_sink_and_filter(fake):
    s = sp.find_sink(fake.sinks)
    assert s.name == SINK and s.device == "alsa_card.pci-0000_00_1f.3" and s.card == "1"
    assert not s.soft_mixer and not s.on_headphones
    assert sp.filter_id(fake.sinks) is None
    with_filter = fake.sinks + [{"name": sp.FILTER_NAME, "properties": {"object.id": "77"}}]
    assert sp.filter_id(with_filter) == 77
    hdmi = [{"name": "alsa_output.pci-0000_01_00.1.hdmi-stereo", "properties": {"alsa.card": "0",
             "device.name": "alsa_card.pci-0000_01_00.1"}, "ports": [{"name": "hdmi-output-0"}]}]
    assert sp.find_sink(hdmi) is None


def test_wireplumber_version(fake):
    assert sp.wireplumber_ok(fake)
    fake.versions["wireplumber"] = "Compiled with libwireplumber 0.4.17"
    assert not sp.wireplumber_ok(fake)


def test_preset_response_matches_measurement():
    # measured through the live filter on a GU605CW (tones at -30 dBFS, relative to 1 kHz)
    measured = {63: -3.8, 105: 2.0, 170: 3.7, 500: 0.3, 2000: 0.5, 4500: 3.7, 10000: 0.3}
    for f, db in measured.items():
        assert sp.preset_response("bass", f) - sp.preset_response("bass", 1000) == pytest.approx(db, abs=0.2)
    assert sp.preset_bands("flat") == [0.0] * 9
    assert sp.preset_bands("tuned")[6] == pytest.approx(3.7, abs=0.1)        # the 4.5 kHz presence lift at 4k
    assert len(sp.preset_bands("bass")) == len(sp.EQ_BANDS)


def test_graph_presets():
    g = sp.graph("bass", [0.0] * 9, True, True)
    assert '"Freq" = 105.0 "Q" = 1.000 "Gain" = 1.50' in g and '"Freq" = 170.0' in g
    assert "bq_highpass name = hpL" in g and "compressor_stereo" in g and "limiter_stereo" in g
    assert '"enabled" = 1' in g and '"g_in" = 1.413' in g
    t = sp.graph("tuned", [0.0] * 9, False, True)
    assert '"Freq" = 180.0' in t and '"enabled" = 0' in t and '"g_in" = 1.0' in t
    f = sp.graph("flat", [0.0] * 9, True, True)
    assert '"Freq" = 5.0' in f and '"Gain" = 0.00' in f            # same nodes, parked high-pass and 0 dB peaks
    assert sp._topology(f) == sp._topology(g) == sp._topology(t)   # so presets switch live
    # every node of the chain is linked in order, per channel: 1 hp + 3 peaks + 9 EQ = 13 nodes -> 12 links each
    assert g.count('{ output = "') == 2 * 12 + 4


def test_graph_without_lv2_has_headroom_and_no_plugins():
    g = sp.graph("tuned", [3.0] + [0.0] * 8, True, False)
    assert "lv2" not in g and "preL" in g
    assert sp.pre_gain("tuned", [3.0] + [0.0] * 8) == pytest.approx(10 ** (-7 / 20), abs=1e-4)
    assert '"preL:In 1" "preR:In 1"' in g and '"e8L:Out" "e8R:Out"' in g
    assert sp._topology(g) != sp._topology(sp.graph("tuned", [0.0] * 9, True, True))


def test_live_params():
    p = sp.live_params("tuned", [1.0, 0, 0, 0, 0, 0, 0, 0, -2.0], False, True)
    pairs = dict(zip(p[::2], p[1::2]))
    assert pairs["e0L:Gain"] == 1.0 and pairs["e8R:Gain"] == -2.0
    assert pairs["comp:enabled"] == 0 and pairs["lim:g_in"] == 1.0
    assert pairs["hpL:Freq"] == sp.HIGHPASS_HZ and pairs["c0R:Freq"] == 180.0 and pairs["c2L:Gain"] == 0.0
    q = dict(zip(*[iter(sp.live_params("bass", [0.0] * 9, True, False))] * 2))
    assert "comp:enabled" not in q and q["preL:Gain 1"] == sp.pre_gain("bass", [0.0] * 9)


def test_firmware_check(fake):
    fw = sp.check_firmware(fake)
    assert fw.status == "ok" and fw.amps == 2 and "loaded" in fw.text
    fake.klog = "cs35l56-hda spi1-CSC3556:00-cs35l56-hda.0: Failed to load firmware cirrus/x.wmfw\n" \
                "cs35l56-hda spi1-CSC3556:00-cs35l56-hda.1: Failed to load firmware cirrus/x.wmfw\n"
    fw = sp.check_firmware(fake)
    assert fw.status == "missing" and "linux-firmware" in fw.text
    fake.klog = None
    assert sp.check_firmware(fake).status == "unknown"       # unreadable log is never reported as missing
    fake.klog = "nothing about amps here\n"
    assert sp.check_firmware(fake).status == "unknown"


def test_apply_tuned_then_remove(spk, fake, tmp_path):
    assert not spk.status().applied
    spk.apply("tuned", [0.0] * 9, True)
    rule = (tmp_path / "wireplumber/wireplumber.conf.d/51-ghelper-linux-speakers.conf").read_text()
    assert 'device.name = "alsa_card.pci-0000_00_1f.3"' in rule and "api.alsa.soft-mixer = true" in rule
    conf = (tmp_path / "ghelper-linux/speakers-filter.conf").read_text()
    assert f'filter.smart.target = {{ node.name = "{SINK}" }}' in conf and '"Freq" = 180.0' in conf
    assert "ExecStart=/home/u/.local/bin/ghelper-linux --speakers-daemon" in (tmp_path / "systemd/user" / sp.DAEMON_UNIT).read_text()
    assert f"-c {tmp_path}/ghelper-linux/speakers-filter.conf" in (tmp_path / "systemd/user" / sp.FILTER_UNIT).read_text()
    calls = [c[2:] for c in fake.calls if c[:2] == ("systemctl", "--user")]
    assert ("restart", "wireplumber.service") in calls and ("restart", sp.FILTER_UNIT) in calls
    assert ("enable", sp.DAEMON_UNIT) in calls
    st = spk.status()
    assert st.applied and not st.pending
    # another preset retunes the running filter live: nothing restarts, not even WirePlumber
    fake.calls.clear()
    spk.apply("bass", [0.0] * 9, True)
    assert not any(c[:3] == ("systemctl", "--user", "restart") for c in fake.calls)
    assert any(c[0] == "pw-cli" and '"c0L:Freq" 105.0000' in c[4] for c in fake.calls)
    assert '"Freq" = 105.0' in (tmp_path / "ghelper-linux/speakers-filter.conf").read_text()
    # a stopped filter is restarted, with its start limit cleared first
    fake.calls.clear()
    fake.inactive.add(sp.FILTER_UNIT)
    spk.apply("bass", [0.0] * 9, True)
    calls = [c[2:] for c in fake.calls if c[:2] == ("systemctl", "--user")]
    assert calls.index(("reset-failed", sp.FILTER_UNIT)) < calls.index(("restart", sp.FILTER_UNIT))
    fake.inactive.clear()
    spk.remove()
    assert not any((tmp_path / p).exists() for p in ("wireplumber/wireplumber.conf.d/51-ghelper-linux-speakers.conf",
                                                       "ghelper-linux/speakers-filter.conf"))
    assert ("systemctl", "--user", "disable", "--now", sp.DAEMON_UNIT) in fake.calls
    assert not spk.status().applied


def test_flat_with_flat_eq_runs_no_filter(spk, fake, tmp_path):
    spk.apply("flat", [0.0] * 9, False)
    assert ("systemctl", "--user", "disable", "--now", sp.FILTER_UNIT) in fake.calls
    assert not (tmp_path / "ghelper-linux/speakers-filter.conf").exists()


def test_update_live(spk, fake):
    assert not spk.update_live("tuned", [0.0] * 9, True)       # no filter running yet
    spk.apply("tuned", [0.0] * 9, True)
    fake.calls.clear()
    assert spk.update_live("tuned", [2.0] + [0.0] * 8, False)
    cmd = next(c for c in fake.calls if c[0] == "pw-cli")
    assert cmd[1:4] == ("set-param", "900", "Props") and '"e0L:Gain" 2.0000' in cmd[4] and '"comp:enabled" 0' in cmd[4]
    assert not any(c[:2] == ("systemctl", "--user") for c in fake.calls)     # nothing restarted


def test_unsupported(fake, tmp_path):
    assert not sp.Speakers("ROG Strix G834JY", fake, tmp_path).status().supported
    fake.sinks = []
    st = sp.Speakers("ROG Zephyrus G16 GU605CW", fake, tmp_path).status()
    assert not st.supported and "speaker output" in st.reason
    with pytest.raises(sp.SpeakersError):
        sp.Speakers("ROG Zephyrus G16 GU605CW", fake, tmp_path).apply("tuned", [0.0] * 9, True)


def _sinks(port="analog-output-speaker", soft=True, fid=None):
    s = json.loads((FIX / "audio/sinks.json").read_text())
    s[0]["properties"]["api.alsa.soft-mixer"] = "true" if soft else "false"
    s[0]["active_port"] = port
    if fid:
        s.append({"name": sp.FILTER_NAME, "properties": {"object.id": str(fid)}})
    return s


def test_daemon_pins_levels_only_under_software_volume(fake):
    fake.sinks = _sinks(soft=False)
    sp.daemon_step(fake, None)
    assert not any(c[0] == "amixer" for c in fake.calls)       # hardware volume: never pin it to 100%


def test_daemon_speakers_headphones_and_dedupe(fake):
    fake.sinks = _sinks(fid=77)
    last = sp.daemon_step(fake, None)
    assert ("amixer", "-c", "1", "-q", "sset", "Speaker", "100%", "unmute") in fake.calls
    assert ("pw-metadata", "-n", "filters", "77", "filter.smart.disabled", "false", "Spa:String:JSON") in fake.calls
    fake.calls.clear()
    assert sp.daemon_step(fake, last) == last and not any(c[0] in ("amixer", "pw-metadata") for c in fake.calls)
    fake.sinks = _sinks(port="analog-output-headphones", fid=77)
    sp.daemon_step(fake, last)
    assert ("amixer", "-c", "1", "-q", "sset", "Headphone", "100%", "unmute") in fake.calls
    assert ("pw-metadata", "-n", "filters", "77", "filter.smart.disabled", "true", "Spa:String:JSON") in fake.calls
    # no blast on unplug: the speakers stay muted until the port has moved back to them
    assert ("amixer", "-c", "1", "-q", "sset", "Speaker", "mute") in fake.calls
    assert ("amixer", "-c", "1", "-q", "sset", "Bass Speaker", "mute") in fake.calls


def _source(fake, port, ports=("analog-input-internal-mic", "analog-input-headset-mic")):
    dev = fake.sinks[0]["properties"]["device.name"]
    fake.sources = [{"name": "alsa_input.pci-0000_00_1f.3.analog-stereo", "active_port": port,
                     "ports": [{"name": p} for p in ports], "properties": {"device.name": dev}}]


GU605_PORTS = ("analog-input-internal-mic", "analog-input-headset-mic")     # headset-mode patch on the GU605


def test_daemon_leaves_the_mic_alone_on_plug_by_default(fake):
    fake.sinks = _sinks()
    _source(fake, "analog-input-internal-mic")
    last = sp.daemon_step(fake, None)
    fake.sinks = _sinks(port="analog-output-headphones")
    sp.daemon_step(fake, last)
    assert not any(c[:2] == ("pactl", "set-source-port") for c in fake.calls)


def test_daemon_never_moves_to_a_plain_jack_mic(fake):
    """Without headset mode the jack's plain "Mic" input carries noise, not the headset's mic."""
    fake.sinks = _sinks()
    _source(fake, "analog-input-internal-mic", ("analog-input-internal-mic", "analog-input-mic"))
    last = sp.daemon_step(fake, None)
    fake.sinks = _sinks(port="analog-output-headphones")
    sp.daemon_step(fake, last)
    assert not any(c[:2] == ("pactl", "set-source-port") for c in fake.calls)


def test_daemon_moves_the_mic_to_the_jack_when_headphones_go_in(fake, monkeypatch):
    """PipeWire ranks the internal mic above the headset's and, under software volume, never sets the capture mux:
    in headset mode the jack's mic stayed off. Plugging in now selects the headset mic, unplugging the internal
    mic again. (Off by default until a model's jack mic is known to work.)"""
    monkeypatch.setattr(sp, "JACK_MICS", ("analog-input-headset-mic",))
    fake.sinks = _sinks()
    _source(fake, "analog-input-internal-mic", GU605_PORTS)
    last = sp.daemon_step(fake, None)
    assert not any(c[:2] == ("pactl", "set-source-port") for c in fake.calls)
    fake.calls.clear()
    fake.sinks = _sinks(port="analog-output-headphones")
    last = sp.daemon_step(fake, last)
    assert ("pactl", "set-source-port", "alsa_input.pci-0000_00_1f.3.analog-stereo",
            "analog-input-headset-mic") in fake.calls
    assert ("amixer", "-c", "1", "-q", "sset", "Headset Mic", "cap") in fake.calls
    fake.calls.clear()
    fake.sources[0]["active_port"] = "analog-input-internal-mic"     # user picks the laptop mic by hand
    last = sp.daemon_step(fake, last)
    assert not any(c[:2] == ("pactl", "set-source-port") for c in fake.calls)    # a manual choice stays
    assert ("amixer", "-c", "1", "-q", "sset", "Internal Mic", "cap") in fake.calls
    fake.sources[0]["active_port"] = "analog-input-headset-mic"
    last = sp.daemon_step(fake, last)
    fake.calls.clear()
    fake.sinks = _sinks()                                              # unplugged
    sp.daemon_step(fake, last)
    assert ("pactl", "set-source-port", "alsa_input.pci-0000_00_1f.3.analog-stereo",
            "analog-input-internal-mic") in fake.calls
    assert ("amixer", "-c", "1", "-q", "sset", "Internal Mic", "cap") in fake.calls


def test_daemon_mic_input_follows_the_port_pipewire_chose(fake):
    """Software volume stops PipeWire from setting the capture mux; the daemon used to force the internal mic on
    every port change, which silenced a headset's inline mic."""
    fake.sinks = _sinks()
    _source(fake, "analog-input-internal-mic")
    last = sp.daemon_step(fake, None)
    assert ("amixer", "-c", "1", "-q", "sset", "Internal Mic", "cap") in fake.calls
    fake.calls.clear()
    fake.sinks = _sinks(port="analog-output-headphones")
    _source(fake, "analog-input-headset-mic")                 # headset plugged: both ports move
    sp.daemon_step(fake, last)
    assert ("amixer", "-c", "1", "-q", "sset", "Headset Mic", "cap") in fake.calls
    assert ("amixer", "-c", "1", "-q", "sset", "Internal Mic", "cap") not in fake.calls


def test_daemon_waits_before_unmuting_the_speakers_after_an_unplug(fake, monkeypatch):
    waited = []
    monkeypatch.setattr(sp.time, "sleep", waited.append)
    fake.sinks = _sinks(port="analog-output-headphones")
    last = sp.daemon_step(fake, None)
    assert waited == []
    fake.sinks = _sinks()
    sp.daemon_step(fake, last)
    assert waited == [sp.UNMUTE_DELAY_S]
    assert ("amixer", "-c", "1", "-q", "sset", "Speaker", "100%", "unmute") in fake.calls


def test_daemon_moves_the_default_off_the_tuning_filter(fake):
    """Headphones bypass the filter; a default sink pointing at the filter itself then played into nothing."""
    fake.sinks = _sinks(port="analog-output-headphones", fid=77)
    fake.default_sink = sp.FILTER_NAME
    sp.daemon_step(fake, None)
    assert fake.default_sink == fake.sinks[0]["name"]
    fake.calls.clear()
    sp.daemon_step(fake, None)
    assert not any(c[:2] == ("pactl", "set-default-sink") for c in fake.calls)


def test_daemon_repins_after_card_comes_back(fake):
    fake.sinks = _sinks(fid=77)
    last = sp.daemon_step(fake, None)
    fake.sinks = []                                     # WirePlumber restarting
    last = sp.daemon_step(fake, last)
    assert last is None
    fake.sinks = _sinks(fid=77)
    fake.calls.clear()
    sp.daemon_step(fake, last)
    assert ("amixer", "-c", "1", "-q", "sset", "Speaker", "100%", "unmute") in fake.calls


def test_flat_without_lsp_runs_no_filter(fake, tmp_path, monkeypatch):
    monkeypatch.setattr(sp, "loudness_available", lambda _s: False)
    spk = sp.Speakers("ROG Zephyrus G16 GU605CW", fake, tmp_path, "x")
    spk.apply("flat", [0.0] * 9, True)
    assert ("systemctl", "--user", "disable", "--now", sp.FILTER_UNIT) in fake.calls


def test_set_mode_stores_config(spk):
    class Ctl:
        cfg: dict = {}
        saved = 0

        def save(self):
            self.saved += 1
    ctl = Ctl()
    ctl.cfg = {"speakers": {"eq": [1.0] * 9}}
    assert sp.set_mode(ctl, spk, "bass") == "speakers: Bass"
    assert ctl.cfg["speakers"]["mode"] == "bass" and ctl.cfg["speakers"]["eq"] == [1.0] * 9 and ctl.saved == 1
    assert sp.set_mode(ctl, spk, "off") == "speakers: Linux default"
    assert ctl.cfg["speakers"]["mode"] == "default"


def test_fixture_untouched():
    # the shared fixture must stay as recorded (FakeSys mutates its own copy only)
    s = json.loads((FIX / "audio/sinks.json").read_text())
    assert s[0]["properties"]["api.alsa.soft-mixer"] == "false" and copy.deepcopy(s) == s


def _card(profile):
    return [{"name": "alsa_card.pci-0000_00_1f.3", "active_profile": profile}]


def test_daemon_moves_the_card_off_surround_21(fake):
    """Analog Surround 2.1 silences the woofers (their amps get an empty LFE channel): back to stereo."""
    fake.sinks = _sinks(fid=77)
    fake.cards = _card("output:analog-surround-21+input:analog-stereo")
    assert sp.daemon_step(fake, None) is None              # the stereo sink replaces this one: wait for it
    assert ("pactl", "set-card-profile", "alsa_card.pci-0000_00_1f.3",
            "output:analog-stereo+input:analog-stereo") in fake.calls
    fake.calls.clear()
    assert sp.daemon_step(fake, None) is not None          # now on stereo: pins as usual, no more switching
    assert not any(c[:2] == ("pactl", "set-card-profile") for c in fake.calls)


def test_output_only_21_goes_to_output_only_stereo(fake):
    fake.cards = _card("output:analog-surround-21")
    assert sp.fix_profile(fake, "alsa_card.pci-0000_00_1f.3") == "output:analog-stereo"


def test_stereo_and_other_cards_are_left_alone(fake):
    fake.cards = _card("output:analog-stereo+input:analog-stereo")
    assert sp.fix_profile(fake, "alsa_card.pci-0000_00_1f.3") is None
    fake.cards = [{"name": "alsa_card.pci-0000_01_00.1", "active_profile": "output:analog-surround-21"}]
    assert sp.fix_profile(fake, "alsa_card.pci-0000_00_1f.3") is None


def test_applying_the_fix_switches_off_surround_21(fake, tmp_path):
    fake.cards = _card("output:analog-surround-21+input:analog-stereo")
    sp.Speakers("ROG Zephyrus G16 GU605CW", fake, tmp_path, "x").apply("bass", [0.0] * 9, False)
    assert fake.cards[0]["active_profile"] == "output:analog-stereo+input:analog-stereo"


def test_filter_restarts_when_its_target_sink_changed(fake, tmp_path):
    """A live EQ update keeps the running filter's target, so a conf still aimed at another sink (e.g. the 2.1
    one) must restart the filter instead."""
    spk = sp.Speakers("ROG Zephyrus G16 GU605CW", fake, tmp_path, "x")
    spk.apply("tuned", [0.0] * 9, False)
    spk.conf.write_text(spk.conf.read_text().replace(sp.find_sink(fake.sinks).name, "alsa_output.x.analog-surround-21"))
    fake.calls.clear()
    spk.apply("tuned", [0.0] * 9, False)
    assert ("systemctl", "--user", "restart", sp.FILTER_UNIT) in fake.calls
    assert sp.find_sink(fake.sinks).name in spk.conf.read_text()


def test_apply_fails_when_the_card_doesnt_switch_to_stereo(fake, tmp_path, monkeypatch):
    """No filter aimed at a 2.1 output that is about to vanish: the user is told to try again."""
    fake.cards = _card("output:analog-surround-21+input:analog-stereo")
    for s in fake.sinks:
        if s["name"].startswith("alsa_output."):
            s["name"] = s["name"].rsplit(".", 1)[0] + ".analog-surround-21"
    monkeypatch.setattr(sp.time, "sleep", lambda s: None)
    with pytest.raises(sp.SpeakersError, match="stereo"):
        sp.Speakers("ROG Zephyrus G16 GU605CW", fake, tmp_path, "x").apply("bass", [0.0] * 9, False)


def test_ga403_dolby_tuning_and_pcm_pin(fake, tmp_path):
    """GA403 (2024/2025 G14) uses its Dolby-derived 3-peak preset + loudness boost and pins PCM to 0 dB."""
    for model in ("ROG Zephyrus G14 GA403WR_GA403WR", "ROG Zephyrus G14 GA403UI"):
        assert sp.measured_model(model)
        assert sp.presets_for(model)["tuned"] == [(190.0, 0.9, 2.5), (1650.0, 0.85, 3.0), (6000.0, 0.85, 2.5)]
    comp, lim_gain = sp.loudness_params("ROG Zephyrus G14 GA403WR_GA403WR")
    assert comp["mk"] == pytest.approx(3.981) and lim_gain == pytest.approx(1.995)

    spk = sp.Speakers("ROG Zephyrus G14 GA403WR_GA403WR", fake, tmp_path, "x")
    spk.apply("tuned", [0.0] * 9, True)
    conf = spk.conf.read_text()
    assert '"Freq" = 1650.0 "Q" = 0.850 "Gain" = 3.00' in conf
    assert '"mk" = 3.981' in conf and '"g_in" = 1.995' in conf

    sink = sp.find_sink(fake.sinks)
    sink.soft_mixer = True
    pcm = ("amixer", "-c", sink.card, "-q", "sset", "PCM", "0dB")
    sp.pin_levels(fake, sink, model_name="ROG Zephyrus G14 GA403WR_GA403WR")
    assert pcm in fake.calls
    # the G16s keep their PCM level: their tuning was made with it as it is
    for model in ("ROG Zephyrus G16 GU605CW_GU605CW", "ROG Zephyrus G16 GA605WV_GA605WV"):
        fake.calls.clear()
        sp.pin_levels(fake, sink, model_name=model)
        assert fake.calls and pcm not in fake.calls


def test_daemon_force_pin_and_service_is_enabled(fake, tmp_path, monkeypatch):
    from ghelper_linux.services.speakers import SpeakersService

    # daemon_step(force_pin=True) re-pins even when state key is unchanged
    fake.sinks[0]["properties"]["api.alsa.soft-mixer"] = "true"
    last = sp.daemon_step(fake, None)
    fake.calls.clear()
    assert sp.daemon_step(fake, last, force_pin=False) == last
    assert not any(c[0] == "amixer" for c in fake.calls)
    assert sp.daemon_step(fake, last, force_pin=True) == last
    assert any(c[0] == "amixer" and "Master" in c for c in fake.calls)

    # SpeakersService only restarts ghelper-linux-speakers.service when enabled
    unit = tmp_path / "systemd" / "user" / sp.DAEMON_UNIT
    unit.parent.mkdir(parents=True)
    unit.write_text("[Unit]\n")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    calls = []
    enabled = [False]

    class FakeSys:
        def run(self, *args):
            calls.append(args)
            if "is-enabled" in args:
                return (0 if enabled[0] else 1), ""
            return 0, ""

    monkeypatch.setattr(sp, "Sys", FakeSys)
    SpeakersService._restart_daemon()
    assert not any("restart" in c for c in calls)
    calls.clear()
    enabled[0] = True
    SpeakersService._restart_daemon()
    assert any("restart" in c for c in calls)
