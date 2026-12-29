#!/usr/bin/env bash
# Install G-Helper Linux for this user, plus the few system files that need root (asks for sudo once).
#   bash install.sh            install / update
#   bash install.sh --uninstall
#   bash install.sh --user     only the user files (no root): launcher, desktop entries, idle helper, shortcuts
#   bash install.sh --system   only the root files (run as root, e.g. through pkexec by the in-app updater)
#   bash install.sh --xgm-kde  KDE Plasma: keep KWin on the integrated GPU, so the XG Mobile can be switched without a
#                              reboot (log in again after it). Not on laptops whose external ports are wired to the dGPU.
# The AppImage runs this same script from inside itself with GHELPER_APPIMAGE (its own file) and GHELPER_PYTHON (its
# bundled Python): the launcher then starts the AppImage, and the Python checks use the bundled Python. (Not the
# runtime's APPIMAGE: a terminal inside some other AppImage app has that set too.)
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
BIN="$HOME/.local/bin/ghelper-linux"
CONF="${XDG_CONFIG_HOME:-$HOME/.config}"
APPS="$HOME/.local/share/applications"
ICON="$HOME/.local/share/icons/hicolor/256x256/apps/ghelper-linux.png"
HELPER=/usr/local/libexec/ghelper-linux-helper
POLICY=/usr/share/polkit-1/actions/org.ghelperlinux.helper.policy
UDEV=/etc/udev/rules.d/70-ghelper-linux-hotkeys.rules
UDEV_HID=/etc/udev/rules.d/70-ghelper-linux-hid.rules
UNIT=/etc/systemd/system/ghelper-linux-gpu.service
DGPU_ON_UNIT=/etc/systemd/system/ghelper-linux-dgpu-on.service
XGM_UNIT=/etc/systemd/system/ghelper-linux-xgm@.service
UDEV_EGPU=/etc/udev/rules.d/72-ghelper-linux-egpu.rules
UDEV_IGPU=/etc/udev/rules.d/70-ghelper-linux-igpu.rules
KWIN_ENV="$CONF/plasma-workspace/env/ghelper-linux-kwin.sh"
KWIN_DROPIN="$CONF/systemd/user/plasma-kwin_wayland.service.d/ghelper-linux.conf"
EGPU_ARMOURY=/sys/class/firmware-attributes/asus-armoury/attributes/egpu_enable
EGPU_NB_WMI=/sys/devices/platform/asus-nb-wmi/egpu_enable
CHARGE_UNIT="$CONF/systemd/user/ghelper-linux-charge.service"
PY="${GHELPER_PYTHON:-python3}"
APPIMAGE="${GHELPER_APPIMAGE:-}"

have() { command -v "$1" >/dev/null 2>&1; }
MODE=all
case "${1:-}" in --user) MODE=user ;; --system) MODE=system ;; --xgm-kde) MODE=xgm-kde ;; esac
SUDO=sudo; [[ $EUID -eq 0 ]] && SUDO=""

# Package names for the python dependencies, by package manager (hints only: nothing is installed for you).
dep_hints() {
  if have pacman; then
    echo "  required: sudo pacman -S pyside6 python-dbus        optional: python-numpy python-evdev ryzenadj mangohud"
  elif have apt-get; then
    echo "  required: sudo apt install python3-pyside6.qtwidgets python3-pyside6.qtnetwork python3-dbus"
    echo "  optional: sudo apt install python3-numpy python3-evdev mangohud   (ryzenadj: build from github.com/FlyGoat/RyzenAdj)"
  elif have dnf; then
    echo "  required: sudo dnf install python3-pyside6 python3-dbus"
    echo "  optional: sudo dnf install python3-numpy python3-evdev mangohud   (ryzenadj: github.com/FlyGoat/RyzenAdj)"
  elif have zypper; then
    echo "  required: sudo zypper install python3-pyside6 python3-dbus-python"
    echo "  optional: sudo zypper install python3-numpy python3-evdev MangoHud   (ryzenadj: github.com/FlyGoat/RyzenAdj)"
  else
    echo "  required: PySide6 (Qt for Python 6) and dbus-python (pip: pip install --user PySide6 dbus-python)"
    echo "  optional: numpy, evdev, ryzenadj, MangoHud"
  fi
  echo "  also needed: cardwire (GPU modes; installed for you where the distro has it) and, for the full feature set,"
  echo "  asusctl (asusd) from https://asus-linux.org"
}

if [[ "${1:-}" == "--uninstall" ]]; then
  pkill -f "python3 (-[EsI] )*-m ghelper_linux( |$)" 2>/dev/null || true   # git or AppImage copy
  PYTHONPATH="$ROOT" "$PY" -m ghelper_linux.shortcuts --remove 2>/dev/null || true   # GNOME custom keybindings
  PYTHONPATH="$ROOT" "$PY" -m ghelper_linux.kwin --remove 2>/dev/null || true       # KDE window script and overlay rule
  PYTHONPATH="$ROOT" "$PY" -m ghelper_linux.overlay.mangohud --remove 2>/dev/null || true   # Sober's FPS log
  rm -rf "$HOME/.local/lib/ghelper-linux"
  rm -f "$BIN" "$APPS/ghelper-linux.desktop" "$ICON" "$CONF/autostart/ghelper-linux.desktop"
  rm -f "$KWIN_ENV" "$KWIN_DROPIN"
  systemctl --user disable ghelper-linux-charge.service 2>/dev/null || true
  rm -f "$CHARGE_UNIT"
  systemctl --user disable --now ghelper-linux-speakers.service ghelper-linux-speakers-filter.service 2>/dev/null || true
  SPK_RULE="$CONF/wireplumber/wireplumber.conf.d/51-ghelper-linux-speakers.conf"
  had_spk=0; [[ -f $SPK_RULE ]] && had_spk=1
  rm -f "$SPK_RULE" "$CONF/ghelper-linux/speakers-filter.conf" \
        "$CONF"/systemd/user/ghelper-linux-speakers{,-filter}.service
  systemctl --user daemon-reload 2>/dev/null || true
  (( had_spk )) && { systemctl --user restart wireplumber.service 2>/dev/null || true; }
  $SUDO systemctl disable ghelper-linux-gpu.service ghelper-linux-dgpu-on.service 2>/dev/null || true
  $SUDO rm -f "$HELPER" "$POLICY" "$UDEV" "$UDEV_HID" "$UNIT" "$DGPU_ON_UNIT" "$XGM_UNIT" "$UDEV_EGPU" "$UDEV_IGPU"
  if [[ -e /etc/modprobe.d/ghelper-linux-jack-mic.conf ]]; then       # headset microphone (needs a restart to finish)
    $SUDO rm -f /etc/modprobe.d/ghelper-linux-jack-mic.conf /usr/lib/firmware/ghelper-linux-jack-mic.fw
  fi
  $SUDO rm -rf /var/lib/ghelper-linux              # the clock offsets and limit re-applied at boot
  $SUDO systemctl daemon-reload; $SUDO udevadm control --reload
  if have kwriteconfig6; then
    for key in _launch mode m4; do
      kwriteconfig6 --file kglobalshortcutsrc --group services --group ghelper-linux.desktop --key "$key" --delete 2>/dev/null || true
    done
  fi
  echo "Uninstalled (settings kept in ~/.config/ghelper-linux)."
  exit 0
fi

if [[ $MODE == xgm-kde ]]; then
  # XG Mobile without a reboot needs KWin off the NVIDIA card (packaging/kde/ghelper-linux-kwin.sh). Opt-in: with KWin
  # on the iGPU, outputs wired to the dGPU (HDMI on many ROG laptops) stay dark.
  [[ -e $EGPU_ARMOURY || -e $EGPU_NB_WMI ]] || { echo "This laptop has no XG Mobile port (no egpu_enable)."; exit 1; }
  [[ -e /usr/lib/systemd/user/plasma-kwin_wayland.service ]] || { echo "Only for KDE Plasma (Wayland)."; exit 1; }
  install -Dm644 "$ROOT/packaging/kde/ghelper-linux-kwin.sh" "$KWIN_ENV"
  install -Dm644 "$ROOT/packaging/kde/ghelper-linux.conf" "$KWIN_DROPIN"
  echo "KWin stays on the integrated GPU from the next login (log out and in again)."
  echo "Undo: rm $KWIN_ENV $KWIN_DROPIN, then log in again."
  exit 0
fi

if [[ $MODE != system ]]; then
"$PY" -c 'import PySide6.QtWidgets, PySide6.QtNetwork, dbus' 2>/dev/null || {
  echo "Missing Python dependencies (PySide6 and dbus-python):"; dep_hints; exit 1; }
for opt in numpy evdev; do
  "$PY" -c "import $opt" 2>/dev/null || echo "note: python '$opt' is not installed (optional: some features stay hidden)"
done
have ryzenadj || echo "note: ryzenadj not found (optional: AMD power limits)"
have mangohud || echo "note: mangohud not found (optional: Ally FPS limit)"
have pkexec || echo "note: pkexec (polkit) not found: settings that need root will not work"

echo "== user files"
# keyboard backlight timeout helper (needs gcc, make and the wayland client headers); the app works without it
# (the AppImage ships it prebuilt)
if [[ -z $APPIMAGE ]] && have make && have gcc; then make -s -C "$ROOT/idle-helper" 2>/dev/null || true; fi
if [[ -x "$ROOT/idle-helper/ghelper-idle" ]]; then
  install -Dm755 "$ROOT/idle-helper/ghelper-idle" "$HOME/.local/lib/ghelper-linux/ghelper-idle"
else
  echo "note: idle helper not built (needs make, gcc and wayland headers): the keyboard backlight timeout stays off"
fi
if [[ -z $APPIMAGE ]] && have make && have gcc; then make -s -C "$ROOT/gamma-helper" 2>/dev/null || true; fi
if [[ -x "$ROOT/gamma-helper/ghelper-gamma" ]]; then
  install -Dm755 "$ROOT/gamma-helper/ghelper-gamma" "$HOME/.local/lib/ghelper-linux/ghelper-gamma"
else
  echo "note: gamma helper not built (needs make, gcc and wayland headers): Niri color temperature stays off"
fi
FIRST=1; [[ -e $BIN ]] && FIRST=0      # an update keeps what you changed: autostart, the charge unit, shortcut keys
mkdir -p "$(dirname "$BIN")" "$APPS" "$(dirname "$ICON")"
if [[ -n $APPIMAGE ]]; then
# shortcuts go straight to the running app; keep in step with launcher_text() in services/appimage.py
install -Dm644 "$ROOT/ghelper_linux/ipc.py" "$HOME/.local/lib/ghelper-linux/ipc.py"
cat > "$BIN" <<SH
#!/bin/sh
case "\${1-}" in --key|--show)
  python3 -I -S "\$HOME/.local/lib/ghelper-linux/ipc.py" "\$@" 2>/dev/null && exit 0 ;;
esac
exec "$APPIMAGE" "\$@"
SH
else
cat > "$BIN" <<SH
#!/bin/sh
export PYTHONPATH="$ROOT\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m ghelper_linux "\$@"
SH
fi
chmod +x "$BIN"
sed "s|@BIN@|$BIN|g" "$ROOT/packaging/ghelper-linux.desktop" > "$APPS/ghelper-linux.desktop"
install -Dm644 "$ROOT/ghelper_linux/ui/icons/app.png" "$ICON"
if (( FIRST )); then
mkdir -p "$CONF/autostart"
cat > "$CONF/autostart/ghelper-linux.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=G-Helper Linux
Exec=$BIN --tray
Icon=ghelper-linux
X-KDE-autostart-after=panel
DESK
fi
# The charge limit: re-apply it at login (upstream's scheduled `GHelper charge` task); a systemd user unit
if have systemctl; then
  mkdir -p "$(dirname "$CHARGE_UNIT")"
  sed "s|@BIN@|$BIN|g" "$ROOT/packaging/ghelper-linux-charge.service" > "$CHARGE_UNIT"
  systemctl --user daemon-reload 2>/dev/null || true
  (( FIRST )) && { systemctl --user enable ghelper-linux-charge.service 2>/dev/null || true; }
fi
# KDE global shortcuts like G-Helper: Ctrl+Shift+F12 opens it, Ctrl+Shift+F5 toggles the mode (other desktops: bind
# a key to `ghelper-linux --show` / `ghelper-linux --mode next` yourself).
if (( FIRST )) && have kwriteconfig6; then
  kwriteconfig6 --file kglobalshortcutsrc --group services --group ghelper-linux.desktop --key _launch "Ctrl+Shift+F12"
  kwriteconfig6 --file kglobalshortcutsrc --group services --group ghelper-linux.desktop --key mode "Ctrl+Shift+F5"
  # M4 (ROG key) comes from the keyboard as KEY_PROG1 on newer models, not from asus-nb-wmi
  kwriteconfig6 --file kglobalshortcutsrc --group services --group ghelper-linux.desktop --key m4 "Launch (1)"
fi
have update-desktop-database && update-desktop-database "$APPS" 2>/dev/null || true
have kbuildsycoca6 && { kbuildsycoca6 >/dev/null 2>&1 || true; }
if (( FIRST )); then PYTHONPATH="$ROOT" "$PY" -m ghelper_linux.shortcuts || true; fi   # live, no re-login needed

fi

if [[ $MODE != user ]]; then
echo "== system files (sudo)"
$SUDO install -Dm755 "$ROOT/helper/ghelper-linux-helper" "$HELPER"
$SUDO install -Dm644 "$ROOT/helper/org.ghelperlinux.helper.policy" "$POLICY"
$SUDO install -Dm644 "$ROOT/packaging/70-ghelper-linux-hotkeys.rules" "$UDEV"
$SUDO install -Dm644 "$ROOT/packaging/70-ghelper-linux-hid.rules" "$UDEV_HID"
$SUDO install -Dm644 "$ROOT/packaging/ghelper-linux-gpu.service" "$UNIT"
$SUDO install -Dm644 "$ROOT/packaging/ghelper-linux-dgpu-on.service" "$DGPU_ON_UNIT"
$SUDO install -Dm644 "$ROOT/packaging/ghelper-linux-xgm@.service" "$XGM_UNIT"
$SUDO install -Dm644 "$ROOT/packaging/72-ghelper-linux-egpu.rules" "$UDEV_EGPU"
$SUDO install -Dm644 "$ROOT/packaging/70-ghelper-linux-igpu.rules" "$UDEV_IGPU"
have setpci || echo "note: setpci (pciutils) not found: the XG Mobile can't be switched without a reboot"
# GPU modes (Eco, Standard, Optimized) need cardwire: install it where the distro has it, then keep it as the
# GPU-mode service (supergfxd off for good, cardwired enabled at boot)
dgpu=0
for c in /sys/bus/pci/devices/*/class; do [[ $(cat "$c" 2>/dev/null) == 0x03* ]] && dgpu=$((dgpu + 1)); done
if (( dgpu >= 2 )) && ! have cardwire; then        # only laptops with a dGPU need it
  if have pacman && pacman -Si cardwire >/dev/null 2>&1; then
    $SUDO pacman -S --needed --noconfirm cardwire || true
  elif have dnf && dnf -q info cardwire >/dev/null 2>&1; then
    $SUDO dnf -y install cardwire || true
  fi
fi
if (( dgpu < 2 )); then
  :
elif have cardwire; then
  $SUDO "$HELPER" use-cardwire || echo "note: cardwire couldn't be started (journalctl -u cardwired)"
else
  echo "note: GPU modes need cardwire, which isn't in this distro's repositories:"
  echo "      https://opengamingcollective.github.io/cardwire/getting-started/installation.html"
fi
$SUDO systemctl daemon-reload
$SUDO systemctl enable ghelper-linux-gpu.service ghelper-linux-dgpu-on.service
$SUDO udevadm control --reload
$SUDO udevadm trigger --action=change --subsystem-match=input
$SUDO udevadm trigger --action=change --subsystem-match=hidraw
$SUDO udevadm trigger --action=change --subsystem-match=drm --sysname-match='card[0-9]*' 2>/dev/null || true
fi
[[ $MODE != all ]] && exit 0
echo
echo "Installed. Start it from the app menu (G-Helper Linux) or: ghelper-linux"
echo "Shortcuts: Ctrl+Shift+F12 open, Ctrl+Shift+F5 / Fn+F5 performance mode, M4 (ROG key) open."
