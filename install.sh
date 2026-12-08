#!/usr/bin/env bash
# Install G-Helper Linux for this user, plus the few system files that need root (asks for sudo once).
#   bash install.sh            install / update
#   bash install.sh --uninstall
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
BIN="$HOME/.local/bin/ghelper-linux"
APPS="$HOME/.local/share/applications"
ICON="$HOME/.local/share/icons/hicolor/256x256/apps/ghelper-linux.png"
HELPER=/usr/local/libexec/ghelper-linux-helper
POLICY=/usr/share/polkit-1/actions/org.ghelperlinux.helper.policy
UDEV=/etc/udev/rules.d/70-ghelper-linux-hotkeys.rules
UDEV_HID=/etc/udev/rules.d/70-ghelper-linux-hid.rules
UNIT=/etc/systemd/system/ghelper-linux-gpu.service

if [[ "${1:-}" == "--uninstall" ]]; then
  pkill -x -f "python3 -m ghelper_linux.*" 2>/dev/null || true
  rm -rf "$HOME/.local/lib/ghelper-linux"
  rm -f "$BIN" "$APPS/ghelper-linux.desktop" "$ICON" "$HOME/.config/autostart/ghelper-linux.desktop"
  sudo systemctl disable ghelper-linux-gpu.service 2>/dev/null || true
  sudo rm -f "$HELPER" "$POLICY" "$UDEV" "$UDEV_HID" "$UNIT"
  sudo systemctl daemon-reload; sudo udevadm control --reload
  kwriteconfig6 --file kglobalshortcutsrc --group services --group ghelper-linux.desktop --key _launch --delete 2>/dev/null || true
  echo "Uninstalled (settings kept in ~/.config/ghelper-linux)."
  exit 0
fi

python3 -c 'import PySide6, dbus' || { echo "Needs python-pyside6 and python-dbus: sudo pacman -S pyside6 python-dbus"; exit 1; }

echo "== user files"
make -s -C "$ROOT/idle-helper"   # keyboard backlight timeout helper (needs gcc, wayland)
install -Dm755 "$ROOT/idle-helper/ghelper-idle" "$HOME/.local/lib/ghelper-linux/ghelper-idle"
mkdir -p "$(dirname "$BIN")" "$APPS" "$(dirname "$ICON")"
cat > "$BIN" <<SH
#!/bin/sh
export PYTHONPATH="$ROOT\${PYTHONPATH:+:\$PYTHONPATH}"
exec python3 -m ghelper_linux "\$@"
SH
chmod +x "$BIN"
sed "s|@BIN@|$BIN|g" "$ROOT/packaging/ghelper-linux.desktop" > "$APPS/ghelper-linux.desktop"
QT_QPA_PLATFORM=offscreen python3 - "$ROOT/ghelper_linux/ui/icons/standard.ico" "$ICON" <<'PY'
import sys
from PySide6.QtGui import QGuiApplication, QIcon
app = QGuiApplication([])
QIcon(sys.argv[1]).pixmap(256, 256).save(sys.argv[2])
PY
mkdir -p "$HOME/.config/autostart"
cat > "$HOME/.config/autostart/ghelper-linux.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=G-Helper Linux
Exec=$BIN --tray
Icon=ghelper-linux
X-KDE-autostart-after=panel
DESK
# KDE global shortcuts like G-Helper: Ctrl+Shift+F12 opens it, Ctrl+Shift+F5 toggles the mode.
kwriteconfig6 --file kglobalshortcutsrc --group services --group ghelper-linux.desktop --key _launch "Ctrl+Shift+F12"
kwriteconfig6 --file kglobalshortcutsrc --group services --group ghelper-linux.desktop --key mode "Ctrl+Shift+F5"
# M4 (ROG key) comes from the keyboard as KEY_PROG1 on newer models, not from asus-nb-wmi
kwriteconfig6 --file kglobalshortcutsrc --group services --group ghelper-linux.desktop --key m4 "Launch (1)"
update-desktop-database "$APPS" 2>/dev/null || true
kbuildsycoca6 >/dev/null 2>&1 || true
PYTHONPATH="$ROOT" python3 -m ghelper_linux.shortcuts || true   # live, no re-login needed

echo "== system files (sudo)"
sudo install -Dm755 "$ROOT/helper/ghelper-linux-helper" "$HELPER"
sudo install -Dm644 "$ROOT/helper/org.ghelperlinux.helper.policy" "$POLICY"
sudo install -Dm644 "$ROOT/packaging/70-ghelper-linux-hotkeys.rules" "$UDEV"
sudo install -Dm644 "$ROOT/packaging/70-ghelper-linux-hid.rules" "$UDEV_HID"
sudo install -Dm644 "$ROOT/packaging/ghelper-linux-gpu.service" "$UNIT"
sudo systemctl daemon-reload
sudo systemctl enable ghelper-linux-gpu.service
sudo udevadm control --reload
sudo udevadm trigger --action=change --subsystem-match=input
sudo udevadm trigger --action=change --subsystem-match=hidraw
echo
echo "Installed. Start it from the app menu (G-Helper Linux) or: ghelper-linux"
echo "Shortcuts: Ctrl+Shift+F12 open, Ctrl+Shift+F5 / Fn+F5 performance mode, M4 (ROG key) open."
