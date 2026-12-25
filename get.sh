#!/usr/bin/env bash
# One-line install of the G-Helper Linux AppImage:
#
#   curl -fsSL https://raw.githubusercontent.com/Bansaidnes/GHelper-Linux/main/get.sh | bash
#   curl -fsSL https://raw.githubusercontent.com/Bansaidnes/GHelper-Linux/main/get.sh | bash -s -- --uninstall
#
# Run it as your normal user, not with sudo: it asks for sudo itself, once, for the root helper and udev rules.
# It downloads the latest release's AppImage to ~/Applications (GHELPER_DIR to change), checks it against the
# release's SHA-256, sets up the menu entry, autostart and shortcuts, installs the root files, and starts the app.
# Running it again updates the AppImage to the latest release.
set -euo pipefail
# Everything is in main(), called on the last line: with `curl | bash`, bash then has the whole script before any
# command runs, so nothing can read the rest of it from stdin.
main() {

REPO=Bansaidnes/GHelper-Linux
NAME=GHelper-Linux-x86_64.AppImage
BASE="${GHELPER_URL:-https://github.com/$REPO/releases/latest/download}"
DIR="${GHELPER_DIR:-$HOME/Applications}"
IMG="$DIR/$NAME"

say() { printf '\033[1m%s\033[0m\n' "$*"; }
die() { printf 'G-Helper Linux installer: %s\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

[[ $EUID -ne 0 ]] || die "run this as your normal user, without sudo (it asks for sudo itself when needed)."
[[ $(uname -m) == x86_64 ]] || die "the AppImage is for x86_64 only."

if [[ ${1:-} == --uninstall ]]; then
  [[ -x $IMG ]] || die "$IMG not found (set GHELPER_DIR if you put it elsewhere)."
  say "Removing G-Helper Linux"
  "$IMG" --uninstall </dev/null
  rm -f "$IMG"
  say "Done. Your settings are kept in ~/.config/ghelper-linux."
  exit 0
fi

glibc=$(ldd --version 2>/dev/null | head -1 | grep -oE '[0-9]+\.[0-9]+$' || true)
if [[ -n $glibc ]] && (( ${glibc%.*} < 2 || (${glibc%.*} == 2 && ${glibc#*.} < 35) )); then
  die "glibc $glibc is too old: the AppImage needs 2.35 or newer (Ubuntu 22.04, Debian 12, Fedora 36 or newer)."
fi
if have curl; then fetch() { curl -fL --progress-bar -o "$2" "$1"; }
elif have wget; then fetch() { wget -q --show-progress -O "$2" "$1"; }
else die "needs curl or wget."; fi
have sha256sum || die "needs sha256sum (coreutils)."
if ! have fusermount3 && ! have fusermount; then
  say "Note: FUSE is not installed, so the AppImage can't mount itself. Install fuse3 (or fuse), then run this again."
  exit 1
fi

mkdir -p "$DIR"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
say "Downloading $NAME"
fetch "$BASE/$NAME" "$tmp/$NAME"
fetch "$BASE/$NAME.sha256" "$tmp/$NAME.sha256" 2>/dev/null || die "could not download the checksum. Try again in a minute."
(cd "$tmp" && sha256sum -c --quiet "$NAME.sha256") || die "the download does not match the release's checksum."
chmod +x "$tmp/$NAME"
pkill -f "python3 (-[EsI] )*-m ghelper_linux( |$)" 2>/dev/null && sleep 1 || true   # an older copy that runs
mv -f "$tmp/$NAME" "$IMG"
systemctl --user try-restart ghelper-linux-speakers.service 2>/dev/null || true   # stopped with the older copy
say "Installed $("$IMG" --version) to $IMG"

say "Setting up (sudo asks for your password once, for the root helper and udev rules)"
"$IMG" --install </dev/null

if [[ -n ${WAYLAND_DISPLAY:-}${DISPLAY:-} ]]; then
  (setsid "$IMG" --show >/dev/null 2>&1 &)
  say "G-Helper Linux is running. It starts in the tray at login; open it from the app menu or with Ctrl+Shift+F12."
else
  say "Done. Start G-Helper Linux from the app menu, or run: $IMG"
fi
say "If this was the first install, log out and back in so the new device permissions apply."
}

main "$@"
