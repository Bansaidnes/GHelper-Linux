# Sensors / GPU discovery / root helper: not made generic

- **Fan maximum RPM** is still a single default (6800). `sensors.FAN_MAX_BY_MODEL` and
  `Sensors(fan_max_rpm=...)` / `set_fan_max_rpm()` exist but nothing fills them: the model layer must
  supply per-model values (TODO in `sensors.py`).
- **AMD iGPU detection** relies on `boot_vga` or being on PCI bus 00. Ryzen iGPUs normally sit on a
  non-zero bus, so an AMD iGPU is only recognised as integrated while it is the boot GPU. A hybrid
  laptop in dGPU-mux mode where the NVIDIA GPU is boot VGA could list the AMD iGPU as a "dGPU"
  candidate; `pci.dgpu()` prefers NVIDIA, which hides this, but an AMD-iGPU + AMD-dGPU laptop with the
  dGPU as boot GPU is untested (no hardware).
- **Intel Arc / Intel dGPU** sensors are not read (no hwmon/power parsing); only discovery works.
- **NVIDIA readings need NVML.** Nouveau / no proprietary driver gives no GPU temperature.
- **Dedicated GPU power-limit / clock tuning on AMD** is allowlisted in the helper
  (`pp_od_clk_voltage`, `power_dpm_force_performance_level`) but no backend code uses it yet.
- **Process detection for Eco switching** only checks `/dev/nvidia*` and the dGPU *render* node.
  Compositors and X servers (kwin, Xorg, gnome-shell ...) are excluded from the DRI match so the app
  can never offer to kill the session; they can still hold the card node and block a switch, which
  supergfxd then reports. Other users' processes are invisible without root.
- **`ryzenadj`** is passed through with integer-only allowlisted flags; no range checks per CPU
  generation (RyzenAdj itself rejects unsupported values). Hex values and `--info`-style read flags are
  refused. Per-model limits belong to the model layer.
- **`asus-nb-wmi` attributes**: `dgpu_disable`, `egpu_enable` and `gpu_mux_mode` are writable through the
  helper as requested; supergfxd normally owns them, so writing them from the app is discouraged.
- **Helper `write`** only handles single-attribute writes; the `asus_custom_fan_curve` hwmon is
  matched by *name* of the resolved directory, and the `pwm*_enable` of the plain `asus` hwmon is
  deliberately not writable.
- **`restore`** (boot/resume) re-applies NVIDIA offsets/limit only; CPU boost, fan curves, ryzenadj
  limits are not persisted by the helper.
- **Tests** use plain-directory fake trees (no symlinks), so `/sys/class/*` -> `/sys/devices/*`
  resolution is covered by the helper's realpath logic only on the real system.
