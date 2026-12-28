"""Speaker fix and tuning for the 2024+ Zephyrus G14 / G16 (GA403, GU605, GA605). A Linux-only extra.

What is wrong out of the box (measured on a GU605CW, 2026-12-09):
- **Volume mapping.** The tweeters hang off the Realtek codec's analog Master/Speaker controls, the woofers are
  driven digitally by the Cirrus CS35L56/CS35L41 amps, which ignore Master. PipeWire maps the volume slider to
  Master, so volume only moves the treble. Fix: software volume for the card (a WirePlumber rule,
  api.alsa.soft-mixer), with the hardware Master/Speaker/Headphone controls pinned at 0 dB.
- **Pinned levels drift.** With software volume, nobody sets the hardware controls any more, and the card's port
  switch (speakers <-> 3.5 mm jack) turns Speaker or Headphone off. The speakers daemon
  (`ghelper-linux --speakers-daemon`, a user unit) puts them back on every port change, and points the
  mic input to the port PipeWire chose.
- **Amp firmware.** Without their tuned firmware and calibration the amps run quiet and unprotected. Checked from
  the kernel log and reported (installing firmware needs the distro's linux-firmware, so it is not done here).

On top of the fix, an optional tuning: a PipeWire filter chain in front of the speakers (a WirePlumber "smart
filter", so the speakers stay the default device and the volume keys still work after it), run as its own
`pipewire -c` user unit. Presets Tuned and Bass were tuned by ear on a GU605CW; a 9-band equaliser sits on top, and
a leveller (LSP compressor) plus limiter give Windows-like loudness. EQ and leveller changes apply live through
`pw-cli set-param`; a preset change restarts only the filter unit. The daemon bypasses the filter on the headphone
jack.

Everything here is a user-level file or unit; nothing needs root. All external commands go through `Sys`, so tests
and --simulate use a fake.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("ghelper")

MODELS = ("GA403", "GU605", "GA605")          # Zephyrus G14 2024+, G16 2024+ (Intel), G16 2024+ (AMD)
MEASURED = ("GU605", "GA403")                 # where the presets were measured or extracted from Windows Dolby tuning

PCM_PIN = ("GA403",)                          # codecs whose PCM control goes above 0 dB and clips there

FILTER_NAME = "effect_input.ghelper_speakers"
FILTER_OUT = "effect_output.ghelper_speakers"
FILTER_UNIT = "ghelper-linux-speakers-filter.service"
DAEMON_UNIT = "ghelper-linux-speakers.service"
SPEAKER_PORT = "analog-output-speaker"

MODES = ("flat", "tuned", "bass")
MODE_NAMES = {"default": "Linux default", "flat": "Flat", "tuned": "Tuned", "bass": "Bass"}
HIGHPASS_HZ = 75.0          # the woofers play almost nothing below ~100 Hz; pushing them makes the amps pump
# speaker correction per preset: (freq Hz, Q, gain dB) peaking filters after the high-pass
PRESETS: dict[str, list[tuple[float, float, float]]] = {
    "flat": [],
    "tuned": [(180.0, 1.0, 3.0), (4500.0, 1.1, 4.0)],
    "bass": [(105.0, 1.0, 1.5), (170.0, 1.0, 3.5), (4500.0, 1.1, 4.0)],
}
# GA403WR (G14) presets derived from Windows Dolby Atmos DAX3 (DEV_0285_SUBSYS_10431024 audio-optimizer + movie):
# fills in the 844-2250 Hz vocal/presence band alongside 141-328 Hz upper-bass and 3-11 kHz detail.
MODEL_PRESETS: dict[str, dict[str, list[tuple[float, float, float]]]] = {
    "GA403": {
        "flat": [],
        "tuned": [(190.0, 0.9, 2.5), (1650.0, 0.85, 3.0), (6000.0, 0.85, 2.5)],
        "bass": [(140.0, 0.9, 4.0), (1650.0, 0.85, 2.5), (6000.0, 0.85, 2.5)],
    },
}
PEAKS = 3                   # correction peaks in the graph, whatever the preset: unused ones run at 0 dB, so a
                            # preset change is a live parameter change, never a restart
HIGHPASS_OFF_HZ = 5.0       # Flat: the high-pass parked far below anything a speaker or file holds
EQ_BANDS = (63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
EQ_Q = 1.41                 # one octave per band
EQ_RANGE = 12               # +- dB

COMP = {"g_in": 0.794, "al": 0.05, "cr": 3.0, "kn": 0.5, "at": 5.0, "rt": 120.0, "mk": 3.16}
LIM = {"th": 0.891, "lk": 5.0, "at": 5.0, "rt": 40.0, "mode": 0, "boost": 0}
LIM_GAIN_LOUD = 1.413       # +3 dB into the limiter with the leveller on, so loud masters stay as loud as before
# GA403WR Dolby movie loudness: volume-leveler (DRC, target -20 dB) + volmax-boost (+6.0 dB = 1.995x into -1 dB limiter)
MODEL_LOUDNESS: dict[str, tuple[dict[str, float], float]] = {
    "GA403": (
        {"g_in": 1.0, "al": 0.05, "cr": 3.5, "kn": 0.5, "at": 4.0, "rt": 110.0, "mk": 3.981},
        1.995,
    ),
}
LSP_URI = "http://lsp-plug.in/plugins/lv2/"


def presets_for(model_name: str = "") -> dict[str, list[tuple[float, float, float]]]:
    n = model_name.lower()
    for prefix, presets in MODEL_PRESETS.items():
        if prefix.lower() in n:
            return presets
    return PRESETS


def loudness_params(model_name: str = "") -> tuple[dict[str, float], float]:
    n = model_name.lower()
    for prefix, params in MODEL_LOUDNESS.items():
        if prefix.lower() in n:
            return params
    return COMP, LIM_GAIN_LOUD


class SpeakersError(Exception):
    pass


_LOCK = threading.RLock()       # one change at a time, whichever window or thread asks


def default_settings() -> dict:
    return {"mode": "default", "eq": [0.0] * len(EQ_BANDS), "loudness": True}


def settings(cfg: dict) -> dict:
    s = default_settings()
    s.update({k: v for k, v in (cfg.get("speakers") or {}).items() if k in s})
    eq = [float(x) for x in (s["eq"] or [])][:len(EQ_BANDS)]
    s["eq"] = eq + [0.0] * (len(EQ_BANDS) - len(eq))
    if s["mode"] not in MODES:
        s["mode"] = "default"
    return s


def model_supported(model_name: str) -> bool:
    n = model_name.lower()
    return any(m.lower() in n for m in MODELS)


def measured_model(model_name: str) -> bool:
    n = model_name.lower()
    return any(m.lower() in n for m in MEASURED)


# ==================================================================================== system access
class Sys:
    """Thin wrapper over the commands and files this module uses (a fake one replaces it in tests)."""

    def run(self, *cmd: str, timeout: float = 10) -> tuple[int, str]:
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            return p.returncode, p.stdout
        except (OSError, subprocess.SubprocessError) as e:
            return 127, str(e)

    def which(self, name: str) -> str | None:
        return shutil.which(name)

    def exists(self, path: str) -> bool:
        return os.path.exists(path)

    def listdir(self, path: str) -> list[str]:
        try:
            return os.listdir(path)
        except OSError:
            return []

    def kernel_log(self) -> str | None:
        """This boot's kernel messages, or None when they can't be read (no journal access, no dmesg)."""
        rc, out = self.run("journalctl", "-k", "-b", "-o", "cat", "--no-pager", "-q", timeout=15)
        if rc == 0 and out.strip():
            return out
        rc, out = self.run("dmesg")
        return out if rc == 0 and out.strip() else None

    def pgrep(self, name: str) -> bool:
        return self.run("pgrep", "-x", name)[0] == 0


class FakeSys(Sys):
    """For --simulate and tests: serves $GHELPER_SYSFS_ROOT/audio/{sinks.json,kernel.log}; commands are logged."""

    def __init__(self, root: str | Path | None = None):
        self.root = Path(root) if root else None
        self.calls: list[tuple[str, ...]] = []
        self.sinks: list[dict] = []
        self.cards: list[dict] = []
        self.sources: list[dict] = []
        self.default_sink = ""
        self.klog: str | None = None
        self.versions = {"wireplumber": "Compiled with libwireplumber 0.5.19"}
        self.present: set[str] = set()
        self.inactive: set[str] = set()         # units `systemctl is-active` reports as stopped
        self.rule_path: Path | None = None      # set by Speakers, so a fake WirePlumber restart can read the rule
        if self.root:
            p = self.root / "audio" / "sinks.json"
            if p.exists():
                self.sinks = json.loads(p.read_text())
            k = self.root / "audio" / "kernel.log"
            self.klog = k.read_text() if k.exists() else None
            amps = self.root / "audio" / "amps"
            if amps.exists():
                self.present.add("amps:" + amps.read_text().strip())

    def run(self, *cmd, timeout=10):
        self.calls.append(tuple(cmd))
        if cmd[:4] == ("pactl", "-f", "json", "list") and cmd[4] == "sinks":
            return 0, json.dumps(self.sinks)
        if cmd[:4] == ("pactl", "-f", "json", "list") and cmd[4] == "cards":
            return 0, json.dumps(self.cards)
        if cmd[:4] == ("pactl", "-f", "json", "list") and cmd[4] == "sources":
            return 0, json.dumps(self.sources)
        if cmd[:2] == ("pactl", "get-default-sink"):
            return 0, self.default_sink + "\n"
        if cmd[:2] == ("pactl", "set-default-sink"):
            self.default_sink = cmd[2]
        if cmd[:2] == ("pactl", "set-source-port"):
            for src in self.sources:
                if src.get("name") == cmd[2]:
                    src["active_port"] = cmd[3]
        if cmd[:2] == ("pactl", "set-card-profile"):
            for c in self.cards:
                if c.get("name") == cmd[2]:
                    c["active_profile"] = cmd[3]
        if cmd[:4] == ("systemctl", "--user", "is-active", "--quiet"):
            return (3 if cmd[4] in self.inactive else 0), ""
        # mimic what the real system would do, so simulated UIs show the applied state
        if cmd[:3] == ("systemctl", "--user", "restart") and cmd[3] == "wireplumber.service":
            on = bool(self.rule_path and self.rule_path.exists())
            for s in self.sinks:
                if str(s.get("name", "")).startswith("alsa_output."):
                    s.setdefault("properties", {})["api.alsa.soft-mixer"] = "true" if on else "false"
        if cmd[:3] == ("systemctl", "--user", "restart") and cmd[3] == FILTER_UNIT:
            if not any(s.get("name") == FILTER_NAME for s in self.sinks):
                self.sinks.append({"name": FILTER_NAME, "properties": {"object.id": "900"}, "ports": []})
        if cmd[:4] == ("systemctl", "--user", "disable", "--now") and cmd[4] == FILTER_UNIT:
            self.sinks = [s for s in self.sinks if s.get("name") != FILTER_NAME]
        if cmd[:2] == ("wireplumber", "--version"):
            return 0, self.versions["wireplumber"]
        return 0, ""

    def which(self, name):
        return f"/usr/bin/{name}"

    def exists(self, path):
        return path in self.present or "lsp-plugins.lv2" in path or "filter-graph-plugin-lv2" in path

    def listdir(self, path):
        for p in self.present:
            if p.startswith("amps:"):
                return p[5:].split()
        return []

    def kernel_log(self):
        return self.klog

    def pgrep(self, name):
        return False


# ==================================================================================== discovery
@dataclass
class Sink:
    name: str                   # alsa_output.pci-...analog-stereo
    device: str                 # alsa_card.pci-...  (what the WirePlumber rule matches)
    card: str                   # ALSA card index for amixer
    ports: list[str]
    active_port: str
    soft_mixer: bool

    @property
    def on_headphones(self) -> bool:
        return "headphone" in self.active_port


def sinks(sys_: Sys) -> list[dict]:
    rc, out = sys_.run("pactl", "-f", "json", "list", "sinks")
    if rc != 0:
        return []
    try:
        return json.loads(out)
    except ValueError:
        return []


def find_sink(all_sinks: list[dict]) -> Sink | None:
    """The laptop's analog card: one ACP sink with a built-in speaker port."""
    for s in all_sinks:
        p = s.get("properties") or {}
        ports = [x.get("name", "") for x in s.get("ports") or []]
        if not str(s.get("name", "")).startswith("alsa_output.") or SPEAKER_PORT not in ports:
            continue
        card = p.get("alsa.card") or p.get("api.alsa.card")
        if card is None or not p.get("device.name"):
            continue
        return Sink(s["name"], p["device.name"], str(card), ports, s.get("active_port") or "",
                    str(p.get("api.alsa.soft-mixer", "")).lower() == "true")
    return None


def find_source(sys_: Sys, device: str) -> dict | None:
    """The card's analog input as pactl lists it, None if none."""
    rc, out = sys_.run("pactl", "-f", "json", "list", "sources")
    if rc != 0:
        return None
    try:
        sources = json.loads(out or "[]")
    except ValueError:
        return None
    for src in sources:
        p = src.get("properties") or {}
        if str(src.get("name", "")).startswith("alsa_input.") and p.get("device.name") == device:
            return src
    return None


def mic_port(sys_: Sys, device: str) -> str:
    """The active port of the card's analog input (analog-input-internal-mic / -headset-mic / ...), '' if none."""
    src = find_source(sys_, device)
    return str(src.get("active_port") or "") if src else ""


INTERNAL_MIC = "analog-input-internal-mic"
# Ports to switch to when headphones go in. None for now: on the 2025 Zephyrus (GU605CW) the combo jack's mic
# stays silent in every configuration tested (headset mode CTIA and OMTP, plain "Mic", +30 dB boost; upstream's
# GA403W patch reports the same), so switching to it automatically only silenced calls. A port picked by hand is
# still honoured (MUX_ITEMS below).
JACK_MICS: tuple[str, ...] = ()
# ACP input port -> the codec's capture-mux item. In headset mode the kernel only connects the jack's mic while
# the mux is on "Headset Mic" (alc_update_headset_mode).
MUX_ITEMS = {"headset-mic": "Headset Mic", "internal-mic": "Internal Mic", "analog-input-mic": "Mic"}


def follow_jack(sys_: Sys, sink: Sink, last: tuple | None) -> str:
    """Move the input to the jack's mic when headphones go in, and back to the internal mic when they come out.
    PipeWire ranks the internal mic above the headset mic, so it never picks the headset's by itself. Only on a plug or unplug, so a manual choice in between stays. Returns the active port."""
    src = find_source(sys_, sink.device)
    if src is None:
        return ""
    port = str(src.get("active_port") or "")
    ports = [str(x.get("name", "")) for x in src.get("ports") or []]
    was_hp = last is not None and "headphone" in str(last[0])
    target = ""
    if sink.on_headphones and not was_hp and port == INTERNAL_MIC:
        target = next((p for p in JACK_MICS if p in ports), "")
    elif not sink.on_headphones and was_hp and port in JACK_MICS and INTERNAL_MIC in ports:
        target = INTERNAL_MIC
    if target:
        sys_.run("pactl", "set-source-port", str(src["name"]), target)
        log.info("speakers: headphones %s, mic input %s -> %s", "in" if sink.on_headphones else "out", port, target)
        return target
    return port


def fix_default(sys_: Sys, sink: Sink) -> bool:
    """The tuning filter's own sink must never be the default: it is a smart filter that sits in front of the
    speakers by itself, and on the headphone jack it is bypassed, so a default pointing at it plays into nothing
    (sound settings list it as "Speakers (G-Helper tuning)", so it can get picked). True if corrected."""
    rc, out = sys_.run("pactl", "get-default-sink")
    if rc != 0 or out.strip() != FILTER_NAME:
        return False
    sys_.run("pactl", "set-default-sink", sink.name)
    log.info("speakers: the default output was the tuning filter itself, set back to %s", sink.name)
    return True


def filter_id(all_sinks: list[dict]) -> int | None:
    for s in all_sinks:
        if s.get("name") == FILTER_NAME:
            try:
                return int((s.get("properties") or {}).get("object.id"))
            except (TypeError, ValueError):
                return None
    return None


def amps(sys_: Sys) -> list[str]:
    """Cirrus side-codec amps (CS35L56 = CSC3556, CS35L41 = CSC3551) on SPI or I2C."""
    found = []
    for bus in ("/sys/bus/spi/devices", "/sys/bus/i2c/devices"):
        found += [d for d in sys_.listdir(bus) if re.search(r"CSC355[16]", d)]
    return sorted(set(found))


def wireplumber_ok(sys_: Sys) -> bool:
    """Smart filters and wireplumber.conf.d rules need WirePlumber 0.5."""
    rc, out = sys_.run("wireplumber", "--version")
    m = re.search(r"libwireplumber (\d+)\.(\d+)", out or "")
    return rc == 0 and bool(m) and (int(m.group(1)), int(m.group(2))) >= (0, 5)


def _lv2_dirs() -> list[str]:
    dirs = [d for d in os.environ.get("LV2_PATH", "").split(":") if d]
    return dirs + [str(Path.home() / ".lv2"), "/usr/lib/lv2", "/usr/lib64/lv2", "/usr/local/lib/lv2",
                   "/usr/lib/x86_64-linux-gnu/lv2"]


def loudness_available(sys_: Sys) -> bool:
    """The leveller and limiter need PipeWire's LV2 filter-graph plugin and LSP's LV2 plugins."""
    graph = any(sys_.exists(f"{d}/spa-0.2/filter-graph/libspa-filter-graph-plugin-lv2.so")
                for d in ("/usr/lib", "/usr/lib64", "/usr/lib/x86_64-linux-gnu"))
    lsp = any(sys_.exists(f"{d}/lsp-plugins.lv2/compressor_stereo.ttl") for d in _lv2_dirs())
    return graph and lsp


# ==================================================================================== firmware check
@dataclass
class Firmware:
    status: str                 # "ok", "missing", "unknown"
    amps: int = 0
    detail: str = ""

    @property
    def text(self) -> str:
        if self.status == "ok":
            return f"Speaker amps: {self.amps} x Cirrus, firmware and calibration loaded"
        if self.status == "missing":
            return f"Speaker amp firmware missing: {self.detail}. Update linux-firmware and the kernel."
        return "Speaker amp firmware: couldn't check" + (f" ({self.detail})" if self.detail else "")


def check_firmware(sys_: Sys) -> Firmware:
    devices = amps(sys_)
    klog = sys_.kernel_log()
    if klog is None:
        return Firmware("unknown", len(devices), "kernel log not readable")
    lines = [ln for ln in klog.splitlines() if re.search(r"cs35l(56|41)", ln, re.I)]
    if not lines:
        return Firmware("unknown", len(devices), "no amp messages this boot")
    ids = sorted({m.group(0) for ln in lines for m in [re.search(r"cs35l(?:56|41)-hda[\w.:-]*\.\d+", ln)] if m})
    n = max(len(ids), len(devices))
    bad = [ln for ln in lines if re.search(r"fail|falling back|not found|no firmware|missing|error", ln, re.I)]
    good = [ln for ln in lines if re.search(r"calibration applied|firmware loaded|DSP1: Firmware:|\.bin \(v", ln, re.I)]
    if bad and len(good) < max(1, n):
        return Firmware("missing", n, bad[0].split(": ", 1)[-1][:120])
    if good:
        return Firmware("ok", n)
    return Firmware("unknown", n, "no firmware messages")


# ==================================================================================== filter graph
def _bq(name: str, label: str, freq: float, q: float, gain: float | None = None) -> str:
    ctl = f'"Freq" = {freq:.1f} "Q" = {q:.3f}' + (f' "Gain" = {gain:.2f}' if gain is not None else "")
    return f"{{ type = builtin label = {label} name = {name} control = {{ {ctl} }} }}"


def _lv2(name: str, plugin: str, ctl: dict) -> str:
    c = " ".join(f'"{k}" = {v}' for k, v in ctl.items())
    return f'{{ type = lv2 name = {name} plugin = "{LSP_URI}{plugin}" control = {{ {c} }} }}'


def _biquad_db(kind: str, f0: float, q: float, gain: float, f: float, sr: float = 48000.0) -> float:
    """Magnitude in dB at f of an RBJ cookbook biquad (what PipeWire's builtin bq_* filters are)."""
    import cmath
    import math
    w0 = 2 * math.pi * f0 / sr
    cw, alpha = math.cos(w0), math.sin(w0) / (2 * q)
    if kind == "highpass":
        b = ((1 + cw) / 2, -(1 + cw), (1 + cw) / 2)
        a = (1 + alpha, -2 * cw, 1 - alpha)
    else:
        amp = 10 ** (gain / 40)
        b = (1 + alpha * amp, -2 * cw, 1 - alpha * amp)
        a = (1 + alpha / amp, -2 * cw, 1 - alpha / amp)
    z = cmath.exp(-1j * 2 * math.pi * f / sr)
    h = (b[0] + b[1] * z + b[2] * z * z) / (a[0] + a[1] * z + a[2] * z * z)
    return 20 * math.log10(max(abs(h), 1e-9))


def preset_response(mode: str, f: float, model_name: str = "") -> float:
    """The speaker tuning's gain in dB at f (high-pass and peaks, not the leveller), for drawing it."""
    presets = presets_for(model_name)
    if mode not in presets or mode == "flat":
        return 0.0
    db = _biquad_db("highpass", HIGHPASS_HZ, 0.707, 0.0, f)
    return db + sum(_biquad_db("peaking", f0, q, g, f) for f0, q, g in presets[mode])


def preset_bands(mode: str, model_name: str = "") -> list[float]:
    """The tuning at each equaliser band, so the EQ window can show it under the user's own changes."""
    return [round(preset_response(mode, b, model_name), 1) for b in EQ_BANDS]


def pre_gain(mode: str, eq: list[float], model_name: str = "") -> float:
    """Linear headroom gain for chains without the limiter: cut by the largest boost so nothing clips."""
    presets = presets_for(model_name)
    boost = max([0.0] + [g for _f, _q, g in presets[mode]]) + max([0.0] + list(eq))
    return round(10 ** (-boost / 20), 4)


def _correction(mode: str, model_name: str = "") -> tuple[float, list[tuple[float, float, float]]]:
    """High-pass frequency and exactly PEAKS peaking filters for a preset (padded with 0 dB peaks)."""
    presets = presets_for(model_name)
    peaks = list(presets[mode]) + [(1000.0, 1.0, 0.0)] * (PEAKS - len(presets[mode]))
    return (HIGHPASS_OFF_HZ if mode == "flat" else HIGHPASS_HZ), peaks


def graph(mode: str, eq: list[float], loudness: bool, lv2: bool, model_name: str = "") -> str:
    """The filter.graph block: per channel [pre] -> [high-pass] -> preset peaks -> 9 EQ peaks -> [comp -> lim]."""
    nodes, links = [], []
    chains = {}
    for ch in "LR":
        names = []
        if not lv2:
            nodes.append(f'{{ type = builtin label = mixer name = pre{ch} control = {{ "Gain 1" = {pre_gain(mode, eq, model_name)} }} }}')
            names.append((f"pre{ch}", "In 1", "Out"))
        hp, peaks = _correction(mode, model_name)
        nodes.append(_bq(f"hp{ch}", "bq_highpass", hp, 0.707))
        names.append((f"hp{ch}", "In", "Out"))
        for i, (f, q, g) in enumerate(peaks):
            nodes.append(_bq(f"c{i}{ch}", "bq_peaking", f, q, g))
            names.append((f"c{i}{ch}", "In", "Out"))
        for i, f in enumerate(EQ_BANDS):
            nodes.append(_bq(f"e{i}{ch}", "bq_peaking", float(f), EQ_Q, float(eq[i])))
            names.append((f"e{i}{ch}", "In", "Out"))
        for (a, _ai, ao), (b, bi, _bo) in zip(names, names[1:]):
            links.append(f'{{ output = "{a}:{ao}" input = "{b}:{bi}" }}')
        chains[ch] = names
    if lv2:
        comp_base, lim_gain = loudness_params(model_name)
        comp = dict(comp_base, enabled=1 if loudness else 0)
        nodes.append(_lv2("comp", "compressor_stereo", comp))
        nodes.append(_lv2("lim", "limiter_stereo", dict(LIM, g_in=lim_gain if loudness else 1.0)))
        for ch, port in (("L", "l"), ("R", "r")):
            last, _i, out = chains[ch][-1]
            links.append(f'{{ output = "{last}:{out}" input = "comp:in_{port}" }}')
            links.append(f'{{ output = "comp:out_{port}" input = "lim:in_{port}" }}')
        outputs = '"lim:out_l" "lim:out_r"'
    else:
        outputs = " ".join(f'"{chains[ch][-1][0]}:Out"' for ch in "LR")
    inputs = " ".join(f'"{chains[ch][0][0]}:{chains[ch][0][1]}"' for ch in "LR")
    ind = "\n          "
    return (f"filter.graph = {{\n        nodes = [{ind}" + ind.join(nodes) + "\n        ]\n"
            f"        links = [{ind}" + ind.join(links) + "\n        ]\n"
            f"        inputs  = [ {inputs} ]\n        outputs = [ {outputs} ]\n      }}")


def filter_conf(sink: str, mode: str, eq: list[float], loudness: bool, lv2: bool, model_name: str = "") -> str:
    return f"""# G-Helper Linux speaker tuning (written by the app; edit it from the Speakers > Equalizer window).
# Runs as its own PipeWire process ({FILTER_UNIT}). A WirePlumber smart filter in front of
# {sink}. Preset: {mode}.
context.properties = {{ log.level = 0 }}
context.spa-libs = {{
  audio.convert.* = audioconvert/libspa-audioconvert
  support.*       = support/libspa-support
}}
context.modules = [
  {{ name = libpipewire-module-rt args = {{ }} flags = [ ifexists nofail ] }}
  {{ name = libpipewire-module-protocol-native }}
  {{ name = libpipewire-module-client-node }}
  {{ name = libpipewire-module-adapter }}
  {{ name = libpipewire-module-filter-chain
    args = {{
      node.description = "Speakers (G-Helper tuning)"
      media.name       = "Speakers (G-Helper tuning)"
      {graph(mode, eq, loudness, lv2, model_name)}
      audio.channels = 2
      audio.position = [ FL FR ]
      capture.props = {{
        node.name   = "{FILTER_NAME}"
        media.class = "Audio/Sink"
        filter.smart = true
        filter.smart.name = "ghelper-speakers"
        filter.smart.target = {{ node.name = "{sink}" }}
      }}
      playback.props = {{
        node.name    = "{FILTER_OUT}"
        node.passive = true
        stream.dont-remix = true
      }}
    }}
  }}
]
"""


def _topology(conf: str) -> list[str]:
    """The filter graph's node names: when they match, the running filter can be retuned live."""
    return sorted(re.findall(r"\btype = \w+ (?:label = \w+ )?name = (\w+)", conf))


def live_params(mode: str, eq: list[float], loudness: bool, lv2: bool, model_name: str = "") -> list:
    """`pw-cli set-param <filter> Props { params = [...] }` values for the controls that change without a restart."""
    p: list = []
    hp, peaks = _correction(mode, model_name)
    for ch in "LR":
        p += [f"hp{ch}:Freq", hp]
        for i, (f, q, g) in enumerate(peaks):
            p += [f"c{i}{ch}:Freq", f, f"c{i}{ch}:Q", q, f"c{i}{ch}:Gain", g]
    for i, g in enumerate(eq):
        for ch in "LR":
            p += [f"e{i}{ch}:Gain", float(g)]
    if lv2:
        _comp_base, lim_gain = loudness_params(model_name)
        p += ["comp:enabled", 1 if loudness else 0, "lim:g_in", lim_gain if loudness else 1.0]
    else:
        for ch in "LR":
            p += [f"pre{ch}:Gain 1", pre_gain(mode, eq, model_name)]
    return p


def wp_rule(device: str) -> str:
    return f"""# G-Helper Linux speaker fix (written by the app; removed by Speakers > Equalizer > Remove speaker fix).
# On these Zephyrus models the hardware Master only scales the tweeters (the woofers are driven by the Cirrus
# amps, which ignore it), so volume is done in software and the app keeps the hardware controls at 0 dB.
monitor.alsa.rules = [
  {{
    matches = [ {{ device.name = "{device}" }} ]
    actions = {{ update-props = {{ api.alsa.soft-mixer = true }} }}
  }}
]
"""


def unit_filter(pipewire: str, conf: Path) -> str:
    return f"""# G-Helper Linux: speaker tuning filter (written by the app).
[Unit]
Description=G-Helper Linux speaker tuning (PipeWire filter chain)
After=pipewire.service
BindsTo=pipewire.service
StartLimitIntervalSec=120
StartLimitBurst=5

[Service]
ExecStart={pipewire} -c {conf}
Restart=on-failure
RestartSec=3

[Install]
WantedBy=pipewire.service
"""


def unit_daemon(launcher: str) -> str:
    return f"""# G-Helper Linux: keeps the speakers' hardware levels at 0 dB under software volume and bypasses the speaker
# tuning on the headphone jack (written by the app).
[Unit]
Description=G-Helper Linux speaker fix
After=wireplumber.service pipewire-pulse.service
StartLimitIntervalSec=120
StartLimitBurst=5

[Service]
ExecStart={launcher} --speakers-daemon
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
"""


# ==================================================================================== state and actions
@dataclass
class Status:
    supported: bool
    reason: str = ""
    sink: Sink | None = None
    applied: bool = False           # our rule is installed and the card runs with software volume
    pending: bool = False           # rule installed but not active yet (WirePlumber not restarted)
    loudness: bool = False          # leveller/limiter plugins present
    easyeffects: bool = False
    firmware: Firmware | None = None
    notes: list[str] = field(default_factory=list)


class Speakers:
    def __init__(self, model_name: str, sys_: Sys | None = None, config_dir: Path | None = None,
                 launcher: str | None = None):
        self.model_name = model_name
        self.sys = sys_ or Sys()
        base = config_dir or Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
        self.rule = base / "wireplumber" / "wireplumber.conf.d" / "51-ghelper-linux-speakers.conf"
        self.conf = base / "ghelper-linux" / "speakers-filter.conf"
        self.units = base / "systemd" / "user"
        self._launcher = launcher
        self._fw: Firmware | None = None
        self._wp: bool | None = None
        if isinstance(self.sys, FakeSys):
            self.sys.rule_path = self.rule

    # -------------------------------------------------------------- reading
    def wireplumber_ok(self) -> bool:
        if self._wp is None:
            self._wp = wireplumber_ok(self.sys)
        return self._wp

    def firmware(self) -> Firmware:
        """Amp firmware state from this boot's kernel log (slow the first time: call it off the GUI thread)."""
        if self._fw is None:
            self._fw = check_firmware(self.sys)
        return self._fw

    def status(self, firmware: bool = True) -> Status:
        if not model_supported(self.model_name):
            return Status(False, "not a 2024+ Zephyrus G14/G16")
        if not self.sys.which("pactl"):
            return Status(False, "needs pactl (pipewire-pulse / libpulse)")
        sink = find_sink(sinks(self.sys))
        if sink is None:
            return Status(False, "no built-in speaker output found")
        st = Status(True, sink=sink)
        if not self.wireplumber_ok():
            st.supported, st.reason = False, "needs WirePlumber 0.5 or newer"
            return st
        st.applied = self.rule.exists() and sink.soft_mixer
        st.pending = self.rule.exists() and not sink.soft_mixer
        st.loudness = loudness_available(self.sys)
        st.easyeffects = self.sys.pgrep("easyeffects")
        if firmware or self._fw is not None:
            st.firmware = self.firmware()
        if not measured_model(self.model_name):
            st.notes.append("Tuned and Bass were tuned on a G16 (GU605); adjust with the Equalizer")
        if st.easyeffects:
            st.notes.append("EasyEffects is running: it stacks on top of this tuning")
        if not st.loudness:
            st.notes.append("Loudness leveler needs lsp-plugins (LV2)")
        return st

    # -------------------------------------------------------------- applying
    def _systemctl(self, *args):
        rc, out = self.sys.run("systemctl", "--user", *args, timeout=30)
        if rc != 0:
            log.info("systemctl --user %s: rc %s %s", " ".join(args), rc, out.strip())
        return rc

    def _launch(self) -> str:
        if self._launcher:
            return self._launcher
        from ..autostart import launcher
        return launcher()

    def _active(self, unit: str) -> bool:
        return self.sys.run("systemctl", "--user", "is-active", "--quiet", unit)[0] == 0

    def _restart(self, unit: str):
        self._systemctl("reset-failed", unit)       # clicks in quick succession must never leave it start-limited
        self._systemctl("restart", unit)

    @staticmethod
    def _write(path: Path, text: str) -> bool:
        """Write when different; True when it changed."""
        if path.exists() and path.read_text() == text:
            return False
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return True

    def apply(self, mode: str, eq: list[float], loudness: bool):
        """Install the fix (rule + daemon) and the tuning for `mode` ("flat" runs no filter when the EQ is flat).
        A running filter takes the new tuning live; units restart only when their files changed or they stopped."""
        if mode not in MODES:
            raise SpeakersError(f"unknown speaker mode {mode}")
        with _LOCK:
            sink = find_sink(sinks(self.sys))
            if sink is None:
                raise SpeakersError("no built-in speaker output found")
            if not self.wireplumber_ok():
                raise SpeakersError("the speaker fix needs WirePlumber 0.5 or newer")
            if fix_profile(self.sys, sink.device):          # 2.1 silences the woofers; the filter targets stereo
                for _ in range(25):
                    s2 = find_sink(sinks(self.sys))
                    if s2 is not None and "analog-surround-21" not in s2.name:
                        sink = s2
                        break
                    time.sleep(0.2)
                else:   # a filter aimed at the vanished 2.1 output would play nothing
                    raise SpeakersError("the sound card didn't switch to stereo: try again")
            rule_changed = self._write(self.rule, wp_rule(sink.device))
            daemon_changed = self._write(self.units / DAEMON_UNIT, unit_daemon(self._launch()))
            lv2 = loudness_available(self.sys)
            filtered = mode != "flat" or any(eq) or (loudness and lv2)
            filter_changed = False
            if filtered:
                pw = self.sys.which("pipewire") or "/usr/bin/pipewire"
                filter_changed = self._write(self.units / FILTER_UNIT, unit_filter(pw, self.conf))
            if rule_changed or daemon_changed or filter_changed:
                self._systemctl("daemon-reload")
            if rule_changed:                # software volume takes effect when WirePlumber re-reads its rules
                self._systemctl("restart", "wireplumber.service")
            if filtered:
                self._systemctl("enable", FILTER_UNIT)
                new_conf = filter_conf(sink.name, mode, eq, loudness, lv2, self.model_name)
                old_conf = self.conf.read_text() if self.conf.exists() else ""
                # a live update keeps the running filter's target: restart it when the speaker sink changed
                same_graph = (bool(old_conf) and _topology(old_conf) == _topology(new_conf)
                              and f'"{sink.name}"' in old_conf)
                live = (same_graph and not filter_changed and self._active(FILTER_UNIT)
                        and self.update_live(mode, eq, loudness))
                if not live:
                    self.conf.parent.mkdir(parents=True, exist_ok=True)
                    self.conf.write_text(new_conf)
                    self._restart(FILTER_UNIT)
            else:
                self._systemctl("disable", "--now", FILTER_UNIT)
                self._systemctl("reset-failed", FILTER_UNIT)
            self._systemctl("enable", DAEMON_UNIT)
            if daemon_changed or not self._active(DAEMON_UNIT):
                self._restart(DAEMON_UNIT)

    def update_live(self, mode: str, eq: list[float], loudness: bool) -> bool:
        """EQ / leveller change without restarting anything; rewrites the config for the next start. False when
        the filter isn't running (the caller then applies the mode)."""
        with _LOCK:
            return self._update_live(mode, eq, loudness)

    def _update_live(self, mode, eq, loudness) -> bool:
        all_sinks = sinks(self.sys)
        fid, sink = filter_id(all_sinks), find_sink(all_sinks)
        if fid is None or sink is None:
            return False
        lv2 = loudness_available(self.sys)
        new_conf = filter_conf(sink.name, mode, eq, loudness, lv2, self.model_name)
        old_conf = self.conf.read_text() if self.conf.exists() else ""
        if _topology(old_conf) != _topology(new_conf):
            return False                # the running filter lacks these nodes (lsp-plugins installed since it started)
        vals = live_params(mode, eq, loudness, lv2, self.model_name)
        body = " ".join(f'"{v}"' if isinstance(v, str) else (str(v) if isinstance(v, int) else f"{v:.4f}")
                        for v in vals)
        rc, _ = self.sys.run("pw-cli", "set-param", str(fid), "Props", f"{{ params = [ {body} ] }}")
        if rc != 0:
            return False
        self.conf.write_text(new_conf)
        return True

    def remove(self):
        """Back to the Linux default: no rule, no units, no filter; WirePlumber restarted to drop software volume."""
        with _LOCK:
            self._remove()

    def _remove(self):
        for unit in (FILTER_UNIT, DAEMON_UNIT):
            self._systemctl("disable", "--now", unit)
            self._systemctl("reset-failed", unit)
        for p in (self.rule, self.conf, self.units / FILTER_UNIT, self.units / DAEMON_UNIT):
            if p.exists():
                p.unlink()
        self._systemctl("daemon-reload")
        self._systemctl("restart", "wireplumber.service")


# ==================================================================================== daemon
def fix_profile(sys_: Sys, device: str) -> str | None:
    """Analog Stereo instead of Analog Surround 2.1. On these laptops 2.1 sends the woofers' amps a bass (LFE)
    channel that PipeWire leaves empty for stereo audio, so only the tweeters play. WirePlumber remembers a 2.1
    pick (from the desktop's sound settings) across restarts, and the tuning filter targets the stereo sink.
    Returns the profile switched to, or None when nothing had to change."""
    rc, out = sys_.run("pactl", "-f", "json", "list", "cards")
    if rc != 0:
        return None
    try:
        cards = json.loads(out or "[]")
    except ValueError:
        return None
    for c in cards:
        if c.get("name") != device:
            continue
        active = str(c.get("active_profile") or "")
        if "analog-surround-21" not in active:
            return None
        target = "output:analog-stereo" + ("+input:analog-stereo" if "input:analog-stereo" in active else "")
        if sys_.run("pactl", "set-card-profile", device, target)[0] != 0:
            return None
        log.info("speakers: %s was on %s (woofers silent), switched to %s", device, active, target)
        return target
    return None


UNMUTE_DELAY_S = 0.6        # after an unplug: time for WirePlumber to apply the speakers' saved volume


def pin_levels(sys_: Sys, sink: Sink, mic: str = "", model_name: str = ""):
    """Hardware controls to 0 dB for the active port. Only under software volume: otherwise they *are* the volume
    and pinning them would hold the speakers at full blast. Software volume also stops PipeWire from setting the
    capture mux, so the mic input follows the input port PipeWire chose (internal mic or the headset's)."""
    if not sink.soft_mixer:
        return
    mix = lambda *a: sys_.run("amixer", "-c", sink.card, "-q", "sset", *a)  # noqa: E731
    mix("Master", "100%", "unmute")
    if any(m.lower() in model_name.lower() for m in PCM_PIN):
        mix("PCM", "0dB")
    if sink.on_headphones:
        mix("Headphone", "100%", "unmute")
        # Unplugging moves the sound to the speakers in hardware at once, while WirePlumber swaps in the speakers'
        # own (software) volume a moment later: in between they played at the headphones' level, a loud blast.
        # Muted while on headphones; unmuted below once the port (and its volume) has switched to the speakers.
        mix("Speaker", "mute")
        mix("Bass Speaker", "mute")
    else:
        mix("Speaker", "100%", "unmute")
        mix("Bass Speaker", "unmute")
    item = next((v for k, v in MUX_ITEMS.items() if k in mic), "")
    if item:                          # the codec's capture mux: selecting one input deselects the others
        sys_.run("amixer", "-c", sink.card, "-q", "sset", item, "cap")


def set_bypass(sys_: Sys, fid: int, bypass: bool):
    sys_.run("pw-metadata", "-n", "filters", str(fid), "filter.smart.disabled", "true" if bypass else "false",
             "Spa:String:JSON")


def daemon_step(sys_: Sys, last: tuple | None, force_pin: bool = False, model_name: str = "") -> tuple | None:
    """One pass: act only when the port, software-volume state or filter node changed since `last`
    (or re-pin hardware levels when `force_pin` is set, e.g. on card/seat return from a greeter)."""
    all_sinks = sinks(sys_)
    sink = find_sink(all_sinks)
    if sink is None:                # card gone (WirePlumber restart, re-probe): re-pin when it comes back
        return None
    if fix_profile(sys_, sink.device):
        return None                 # the stereo sink replaces this one: the card event brings us back
    fid = filter_id(all_sinks)
    fix_default(sys_, sink)
    mic = follow_jack(sys_, sink, last)
    key = (sink.active_port, sink.soft_mixer, fid, mic)
    if key == last:
        if force_pin and sink.soft_mixer:
            pin_levels(sys_, sink, mic, model_name)
        return last
    if last is not None and "headphone" in str(last[0]) and not sink.on_headphones:
        # unplugged: the port event can come before the speakers' own volume is set; unmuting them at once
        # played the headphones' level through the speakers
        time.sleep(UNMUTE_DELAY_S)
        all_sinks = sinks(sys_)
        sink = find_sink(all_sinks) or sink
    pin_levels(sys_, sink, mic, model_name)
    if fid is not None:
        set_bypass(sys_, fid, sink.on_headphones)
    log.info("speakers: port %s, mic %s, software volume %s, tuning %s", sink.active_port or "?", mic or "?",
             sink.soft_mixer,
             "bypassed" if fid is not None and sink.on_headphones else ("on" if fid is not None else "off"))
    return key


def run_daemon(sys_: Sys | None = None):  # pragma: no cover - long-running loop around daemon_step
    from .. import model
    sys_ = sys_ or Sys()
    name = model.current().name
    last = None
    for _ in range(60):                         # wait for PipeWire
        if find_sink(sinks(sys_)):
            break
        time.sleep(1)
    while True:
        last = daemon_step(sys_, last, model_name=name)
        try:
            proc = subprocess.Popen(["pactl", "subscribe"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    text=True, env={**os.environ, "LC_ALL": "C"})     # pactl translates its events
        except OSError:
            time.sleep(5)
            continue
        for line in proc.stdout:
            if "Event 'change' on card #" in line:
                last = daemon_step(sys_, last, force_pin=True, model_name=name)
            elif "on sink #" in line:     # not "on sink-input #": every app that plays something
                last = daemon_step(sys_, last, model_name=name)
        proc.wait()
        time.sleep(2)                           # pipewire-pulse restarted: resubscribe
        last = None


def apply_mode(spk: Speakers, st: dict, mode: str):
    """Apply a speaker mode ("off" = Linux default) with the EQ / leveller settings `st`. Touches no config, so
    the UI can run it on a worker thread and store the result on the GUI thread (store_mode)."""
    if mode in ("off", "default"):
        spk.remove()
    else:
        spk.apply(mode, st["eq"], st["loudness"])


def store_mode(ctl, mode: str) -> str:
    st = settings(ctl.cfg)
    st["mode"] = "default" if mode in ("off", "default") else mode
    ctl.cfg["speakers"] = st
    ctl.save()
    return "speakers: " + MODE_NAMES[st["mode"]]


def set_mode(ctl, spk: Speakers, mode: str) -> str:
    """Apply a speaker mode and store it in the app config (command line)."""
    apply_mode(spk, settings(ctl.cfg), mode)
    return store_mode(ctl, mode)


def bind(ctl) -> Speakers:
    """The Speakers backend for the controller; a fake one under --simulate / tests."""
    root = os.environ.get("GHELPER_SYSFS_ROOT")
    if root or os.environ.get("GHELPER_OFFLINE"):
        import tempfile
        return Speakers(ctl.model.name, FakeSys(root), Path(tempfile.mkdtemp(prefix="ghelper-spk-")), "ghelper-linux")
    return Speakers(ctl.model.name)
