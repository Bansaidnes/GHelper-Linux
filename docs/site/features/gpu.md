---
title: GPU
description: Switch GPU modes, and tune GPU power, thermal target and NVIDIA clocks for each performance mode.
---

This page covers two things: the GPU mode (which GPU drives the system) and the GPU settings in the [Fans and Power](features/fans-and-power.md) window.

## GPU modes

The GPU Mode panel in the main window has up to four buttons. Only the modes your laptop supports are shown. The panel is hidden if the laptop has no discrete GPU or no way to switch it.

| Mode | What it does | Needs |
|---|---|---|
| Eco | Turns the discrete GPU off. Only the integrated GPU is used. | cardwire, or firmware support for turning the dGPU off. |
| Standard | Both GPUs are on. The discrete GPU is used on demand. | Always offered when the panel is shown. |
| Optimized | Uses Eco on battery and Standard on AC. | Same as Eco. |
| Ultimate | Routes the laptop screen to the discrete GPU. | A MUX switch. A reboot finishes the change. |

The title of the panel names the active state: iGPU only, iGPU + dGPU or dGPU exclusive.

### How modes are switched

G-Helper Linux uses the first of these that works:

GPU modes go through [cardwire](https://github.com/OpenGamingCollective/cardwire). Eco is `cardwire set integrated` and Standard is `cardwire set hybrid` (or `smart`, below). Neither needs a reboot or a logout, and both work while the desktop has the NVIDIA card open: cardwire blocks the card and lets it power down instead of taking it off the PCI bus. cardwire's Smart mode is shown as Standard. Ultimate is the firmware MUX switch (`gpu_mux_mode`) and needs a reboot.

cardwire is required, and the app keeps it that way:

- At every start, if cardwire is installed but `cardwired` isn't running, or supergfxd is back, the app runs the root helper's `use-cardwire`: supergfxd is stopped and disabled, a firmware Eco left behind by supergfxd or an older version of this app is undone, and `cardwired` is enabled and started. In the active session this needs no password.
- If cardwire doesn't offer Eco, the app restarts `cardwired` once. cardwire decides which GPU is discrete when it starts, and early in boot the NVIDIA driver may not answer yet: the laptop is then treated as a desktop with two GPUs (Hybrid and Manual only). `cardwire list` shows it: the NVIDIA GPU without a mark under DISCRETE.
- Without cardwire, the GPU panel shows **Install cardwire for GPU modes**. It installs cardwire where the distro has it (CachyOS's repository, or Fedora with Terra; it asks for your password) and starts it. Elsewhere it opens [cardwire's install guide](https://opengamingcollective.github.io/cardwire/getting-started/installation.html) (AUR: `cardwire-bin`; Debian and Ubuntu: the `.deb` from its releases); press the button again afterwards.

`install.sh` and the AUR package install cardwire too, where they can.

supergfxd is not used: its repository was archived upstream, and it switches the dGPU back on whenever it restarts, which undoes Eco.

Some models (the GV601RE) leave asus-armoury's `pending_reboot` at 1 after every XG Mobile switch. The app only asks for a reboot when its own switch set the flag.

If neither exists, the app reports that there is no GPU switching on this laptop. See [Backends](hardware/backends.md).

### Eco

Apps that use the NVIDIA GPU block Eco. By default the app stops them without asking: with cardwire the dGPU is blocked first, then the apps get SIGTERM (SIGKILL after three seconds), so apps that restart their GPU process, like Chrome, come back on the integrated GPU. Turn off **Stop all apps using GPU when switching to Eco** in Extra to see the list and be asked first. Compositors and X servers are never stopped. Virtual machines using the dGPU (QEMU, VirtualBox) are never stopped without asking: Eco lists them and asks, even with the setting on.

Only programs that hold the NVIDIA GPU itself count (`/dev/nvidia0`, its `/dev/dri` nodes). Apps that load NVIDIA's libraries but render on the integrated GPU, like Chrome or Discord, only hold the shared `/dev/nvidiactl`, which doesn't keep the GPU powered, so Eco leaves them running.

GPU monitoring daemons that start at boot, before cardwire switches to Eco, open every GPU and keep waking the NVIDIA GPU: [LACT](https://github.com/ilya-zlobintsev/LACT)'s `lactd` does. The app restarts `lactd` through the root helper whenever it holds the NVIDIA GPU in Eco: when you switch, and within a minute when the laptop started in Eco. cardwire then keeps it off the NVIDIA GPU, and LACT goes on with the integrated GPU. Leaving Eco restarts it again, because LACT doesn't pick the NVIDIA GPU up again by itself. Turn this off with `eco_restart_gpu_monitors: false` in the config.

On models whose dGPU cannot be switched off, a **Stop GPU Applications** button takes the place of Eco.

> [!NOTE]
> Only processes of your own user are checked.

### Optimized

Optimized stores a setting in the app and picks Eco or Standard from the power source:

- On battery, it switches to Eco.
- On AC, it switches to Standard.
- With **Keep GPU disabled on USB-C charger in Optimized mode** on in Extra, a USB-C charger counts as battery.

The switch happens when you plug in or unplug the charger. The app does not switch while an earlier switch is still waiting for a logout or reboot.

### Ultimate

Ultimate asks for confirmation, because it needs a reboot. The change takes effect after the reboot. Models without a MUX switch do not show the button.

### Other ways to switch

```bash
ghelper-linux --gpu eco
ghelper-linux --gpu standard
ghelper-linux --gpu optimized
ghelper-linux --gpu ultimate
```

The command prints the next step (`nothing`, `logout` or `reboot`). The tray menu lists the GPU modes too.

### Monitors on the NVIDIA GPU's ports

On some laptops the HDMI port is wired to the NVIDIA GPU (the 2024 G14 GA403, for example). A monitor there works in Standard, in Optimized on the charger and in Ultimate. In Eco the port is off, as on Windows, and so it is in Smart mode.

KDE only uses the graphics cards it finds at login, plus those announced later. When the laptop starts in Eco, cardwire hides the NVIDIA GPU, so KDE misses it. When Eco ends, the app has the root helper announce the GPU again, and KDE picks it up without a new login. Other desktops may need you to log out and in again after a start in Eco.

### Smart mode (cardwire)

cardwire's Smart mode keeps the NVIDIA GPU for the apps you allow; the rest run on the integrated GPU, so the NVIDIA GPU can sleep more. Turn it on in Extra with **Standard: NVIDIA GPU only for apps you allow (Smart)**: Standard (and Optimized on AC) then uses Smart instead of Hybrid. **Apps on the NVIDIA GPU** in Extra lists the apps cardwire has seen asking for the GPU, with a box to allow each. To start one program on the NVIDIA GPU regardless:

```bash
ghelper-linux --dgpu blender
```

Without cardwire, `--dgpu` starts the program with PRIME render offload instead.

### Notices

- On battery, a notification names an app that keeps the NVIDIA GPU awake (once per app). The check runs a minute after unplugging and then once a minute, and doesn't wake the GPU.
- If the kernel reports that the NVIDIA GPU fell off the bus (Xid 79), a notification says to restart: the GPU can't be used again before that.

### XG Mobile

While an XG Mobile dock is plugged in (firmware attribute `egpu_connected`), an **XG Mobile** button joins the GPU modes, as in G-Helper on Windows. On the ROG Ally it is the only button in the GPU panel.

- **Turning it on** switches the eGPU on (see below), sends the dock its start-up handshake and light state, and 15 seconds later the current mode's XG Mobile fan curve (if **Apply Fan Curve** is on for the mode).
- **Turning it off** first asks whether you closed every app running on the XG Mobile. It then gives the dock back its own fan curve, stops apps still using the GPU and switches the eGPU off.
- While it is on, the panel title reads **XG Mobile** and the label next to it shows the dock GPU's temperature. The dock's fan speed has no Linux interface (Windows G-Helper doesn't read it either), so no fan value is shown.
- While it is on, the GPU mode buttons are locked. It can't be turned on in Eco, except on models with an AMD iGPU.
- The 2022 dock with a Radeon RX 6850M XT needs a different activation value (0x101), as on Windows. The app recognises that dock from its USB name (GC32) before switching it on, or learns it the first time it sees its GPU, and sends that value (on kernels with asus-armoury). If the firmware still switches only partly, the app says a reboot is needed.

#### Switching without a reboot

Writing `egpu_enable` while the NVIDIA driver is bound to the card, the way G-Helper does on Windows, fails on Linux. On a ROG Flow X16 (GV601RE) it reset the machine on kernel 7.2, and on kernel 7.3 it left the NVIDIA driver stuck ("Attempting to remove device with non-zero usage count") until a reboot. So the root helper unplugs the card in software first. It runs as the `ghelper-linux-xgm@on|off.service` unit, so it finishes even if the app is closed, and takes about 45 seconds, most of it inside the firmware call:

1. Stops the services that hold the card (`cardwired`, `nvidia-powerd`, `nvidia-persistenced`, `supergfxd`).
2. Makes the card's device nodes inaccessible and gives up, changing nothing, if any process still has one open. The tip shows which.
3. Unbinds the drivers, resets the bus below the card's PCIe root port, removes the PCI functions and disables the port's link.
4. Writes `egpu_enable`.
5. Enables the link, waits for it to come up (the XG Mobile cable needs about 8 seconds), rescans PCI and lets the NVIDIA driver bind to the new card. Then it starts the services again.

With an AMD dock (the RX 6850M XT) and no NVIDIA card in the laptop, there is no driver to unplug, so the helper writes `egpu_enable` directly. The GV301RA's firmware tables show how that switch works:
- **Switching on:** the firmware powers the dock, then checks for 20 seconds that the dock answers through its PCIe root port. If Linux has that port asleep (runtime power management), the check likely sees nothing. The firmware then reports the switch as only partly done ("a reboot is strongly advised" in the kernel log). So the helper keeps the dock's root port awake for the switch and while the dock is on (the port remembered from the last switch-off, else every root port with a hotplug slot), and puts the setting back when the dock is switched off. GV301QH owners found the same fix for the NVIDIA dock.
- **If the GPU still doesn't appear** after about 6 seconds, the helper disables and enables the link on the dock's root port, waits up to 20 seconds for it and rescans PCI. It only does this to a PCI bridge with nothing attached below it whose link is down.
- **Switching off** is one firmware write. The firmware first asks Linux to release ("eject") the dock's GPU and waits 20 seconds for an answer. A dock that was on since boot is answered at once. After a switch-on without a reboot, Linux has been seen attaching the dock's devices to the firmware node meant for NVIDIA docks (on kernel 7.3.8), so the request reaches nothing and the switch-off fails. The app only treats this as a problem where the firmware also has the node the request goes to. On a GV301RA with an AMD dock, the app first sets `dgpu_disable` to 0, which makes the firmware send its request to that NVIDIA-dock node instead. Linux answers it there, and the switch-off goes through. This was tested by hand on one GV301RA. The app checks the firmware's state after that write and stops if it isn't right. On other models, or if that step fails, the app doesn't close any apps or wait for the firmware: it says to restart with the XG Mobile on (it stays on), then switch it off; that works. It says the same right after such a switch-on, and when the switch-on in this boot was only partly done. If the firmware refuses anyway, the app names any app that still has the dock's GPU open, and otherwise gives the same advice.

Keeping the port awake is untested on real hardware. If it misbehaves, **Copy XG Mobile report** in Extra shows what happened, including every switch of the current boot, the port's power state and which firmware node Linux bound each of the dock's PCI devices to.

The sequence is ported from [Asus GPU Tray](https://github.com/jkocon/Asus_GPU_Tray), where it is tested on the GV601RE with an XG Mobile GC31 (RTX 3070), in both directions. It needs `setpci` (pciutils). If Asus GPU Tray is installed too, the two never switch at the same time: both take its lock.

The desktop must not use the NVIDIA card either. On KDE Plasma, `ghelper-linux --xgm-kde` (or `bash install.sh --xgm-kde` from a git checkout) keeps KWin on the integrated GPU (log in again after it). Don't use it on a laptop whose external ports are wired to the dGPU: displays on those ports stay dark. Without the helper the app falls back to G-Helper's plain firmware write.

While the XG Mobile is on, a udev rule keeps its GPU out of D3cold. Waking it from D3cold lost the GPU on the GV601RE ("Unable to change power state from D3cold to D0") until a reboot.

The dock's own controls go over USB HID (vendor 0x0B05, feature report 0x5E), ported from G-Helper: its fan curve in [Fans + Power](features/fans-and-power.md), and its light under **XG Mobile light** in Extra, which follows the keyboard's colour and effect. The app sends the handshake again after sleep and a shutdown notice when it quits.

If a switch doesn't behave, use **Copy XG Mobile report** in Extra (or run `ghelper-linux --xgm-report`) and paste the result into a GitHub issue. It only reads: the firmware switches, the GPUs on the PCI bus and their drivers, the services that take part, the live switch's steps and the related kernel and asusd log lines.

## GPU settings

The **GPU** tab of the Fans and Power window is shown when an NVIDIA GPU is on the PCI bus, or when the firmware exposes the ASUS GPU power attributes. All values are stored per [performance mode](features/performance-modes.md) and applied when the mode is applied.

### Power settings

These three sliders write `asus-armoury` firmware attributes. Each is shown only when the firmware has the attribute.

| Slider | Attribute | Notes |
|---|---|---|
| GPU Power | `nv_tgp` | Total graphics power. See below. |
| Dynamic Boost | `nv_dynamic_boost` | NVIDIA Dynamic Boost limit, in watts. The firmware turns Dynamic Boost off below 5 W, so those values show as Off. |
| Thermal Target | `nv_temp_target` | Temperature target in °C. |

The range comes from the firmware. If the firmware gives no maximum, a per-model range is used. The defaults are 5 to 25 W for Dynamic Boost, 75 to 87 °C for the thermal target and 0 to 75 W for GPU Power. Some models override them. Hover over a slider to see its range and default.

Releasing a slider saves the value for the mode and writes it. Values you have saved are written every time the mode is applied, even if **Apply Power Limits** is off. Writing power attributes through asusd follows the same rule as the CPU limits: see [the asusd rule](features/fans-and-power.md#the-asusd-rule-for-power-limits).

**GPU Power** shows the total the GPU may draw: its base power (`nv_base_tgp`) plus the setting, as on Windows, up to the GPU's maximum minus the Dynamic Boost headroom. Where the kernel's range starts at the base value, the setting is taken as the total, except on models measured to add it to the base.

On the GU605CW the kernel's `nv_tgp` only allows 80–110, and the firmware adds that to the 80 W base, so every one of those values already reaches the GPU's maximum. So on that model the app writes the firmware's own setting instead, as Windows G-Helper does: the root helper sends the value through `asus-nb-wmi`'s debug interface, and the slider gets Windows' full range (base to the GPU's maximum minus Dynamic Boost, 80–155 W with a 175 W vBIOS). The firmware also resets the value itself when the mode or fan curve changes, so the app writes it again after every change.

That debug interface only exists on kernels that aren't locked down. CachyOS's anti-cheat kernel (`linux-cachyos-eac`) forces lockdown for Easy Anti-Cheat, so there the slider is greyed out at full power, and a red "i" next to its title explains why. Boot the regular `linux-cachyos` kernel to change it. Secure Boot on its own doesn't lock the regular kernel down.

> [!NOTE]
> On a GU605C, the slider's tooltip lists values measured under load on a GU605CW: +20 is about 90 W, +40 about 124 W, +60 about 143 W, and +75 and above about 164 W (a plateau). On the GU605CW the value is watts added to the 80 W base, and the extra power is only drawn while nvidia-powerd runs. Other models are not measured.

### nvidia-powerd

`nvidia-powerd` is NVIDIA's Dynamic Boost daemon. It sets the live power limit while the GPU is under load. Without it, the GPU is held at its base power.

When the `nvidia-powerd` unit is installed but not running, the GPU tab shows a warning that the GPU is stuck at its base power, and a **Start nvidia-powerd** button.

The button asks for your password through polkit (`pkexec`) and runs:

```bash
systemctl reset-failed nvidia-powerd.service
systemctl enable --now nvidia-powerd.service
```

This matters because asusd restarts `nvidia-powerd` on every GPU power write. After too many restarts systemd gives up and the unit stays failed. The app skips writes that would not change a value, to reduce restarts.

If the unit is not installed at all, the button is not shown. It is part of NVIDIA's driver packages (on Arch, `nvidia-utils`).

### NVIDIA clocks

These sliders appear only while the NVIDIA GPU is present, which excludes Eco mode. They use NVML through the root helper and ask for your password through polkit.

| Slider | Range | Notes |
|---|---|---|
| Core Clock Limit | Up to the GPU's maximum clock, in 15 MHz steps | Below 300 MHz it reads "Default" and removes the limit. It is the same as `nvidia-smi -lgc`. |
| Core Clock Offset | -250 to +250 MHz, in 5 MHz steps | Narrowed to the driver's allowed range if that is smaller. |
| Memory Clock Offset | The driver's allowed range, limited to -500 to +1500 MHz, in 50 MHz steps | |

If the driver reports no clock offset support, the offset sliders are hidden. If the root helper or `pkexec` is missing, the sliders are disabled and the tooltip says why.

The helper checks every value against the driver's range before it writes. It also stores the last offsets and clock limit. The `ghelper-linux-gpu.service` unit, which the installer enables, restores them at boot and after suspend or hibernate. When the mode changes, the new mode's values are applied. A mode with no offsets resets them, once any mode uses offsets.

The GPU power limit itself is not offered as a slider on the NVML side: NVIDIA's driver refuses to set it on laptop GPUs. The firmware GPU Power slider and nvidia-powerd are the route for that.

> [!WARNING]
> Offsets and clock limits can make the GPU unstable. Change them in small steps.

## AMD discrete GPUs

The code has a backend for AMD dGPU tuning (the overdrive table, core offset, clock caps and power cap), but no window uses it. It is untested on hardware. See [Not ported](reference/not-ported.md).

## Untested on hardware

Only the GU605CW (Intel and NVIDIA) was available for development. These paths are untested:

- AMD dGPU controls.
- How `nv_tgp` maps to watts on models other than the GU605CW (see the note above).
- XG Mobile on anything but a ROG Flow X16 GV601RE with the GC31 dock (RTX 3070), and every AMD (6850M) dock. Reports are welcome.

## Not available on Linux

Cross Loading and GPU-to-CPU Dynamic Boost have no firmware attribute on Linux and are not shown. See [Not ported](reference/not-ported.md).
