#!/usr/bin/env bash
# Build dist/GHelper-Linux-x86_64.AppImage: the app with its own Python, PySide6 (Qt 6) and dbus-python, so it runs
# on distributions that don't package PySide6 (Ubuntu 24.04) and needs no dependencies installed.
#
#   bash packaging/appimage/build.sh --docker   build in an Ubuntu 22.04 container (needs docker)
#   bash packaging/appimage/build.sh            build on this machine; must be Ubuntu 22.04 (the GitHub workflow)
#
# Ubuntu 22.04 (glibc 2.35) is the oldest base the PySide6 wheels (manylinux_2_34) run on, so the AppImage runs on
# Ubuntu 22.04+, Debian 12+, Fedora 36+ and current Arch, openSUSE Tumbleweed and the like.
set -euo pipefail
SRC="$(cd "$(dirname "$0")/../.." && pwd)"
OUT="${OUT:-$SRC/dist}"
PY_VER=3.13
PY_URL="https://github.com/astral-sh/python-build-standalone/releases/download/20261201/cpython-3.13.18%2B20261201-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"
PY_SHA=6b9a3ca15bd1a14613d89ad374d7bd2e020e7a5ac7df2ad0159fd10d8605a182
PYSIDE=6.12.1
DBUS_PYTHON=1.5.1
NUMPY=2.5.5        # audio-reactive lighting
EVDEV=2.0.0        # key names and sending keys for custom key bindings
# The xcb (X11) platform plugin needs these; GTK desktops (Ubuntu, Fedora Workstation) don't install them. Wayland
# sessions use the wayland plugin, which needs only libraries every Wayland desktop has. libxkbcommon-x11 is NOT
# bundled: it must match the system's libxkbcommon (a 22.04 copy crashes against Arch's), and X11 desktops have it.
XCB_PKGS="libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 libxcb-shape0 libxcb-util1 libxcb-xkb1"
XCB_LIBS="libxcb-cursor.so.0 libxcb-icccm.so.4 libxcb-image.so.0 libxcb-keysyms.so.1 libxcb-render-util.so.0 libxcb-shape.so.0 libxcb-util.so.1 libxcb-xkb.so.1"
TOOL_URL="https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"
IMAGE=GHelper-Linux-x86_64.AppImage

if [[ ${1:-} == --docker ]]; then
  mkdir -p "$OUT"
  exec docker run --rm -v "$SRC":/src:ro -v "$OUT":/out -e OUT=/out -e OWNER="$(id -u):$(id -g)" \
    ubuntu:22.04 bash /src/packaging/appimage/build.sh
fi

(. /etc/os-release; [[ $ID == ubuntu && $VERSION_ID == 22.04 ]] ||
  echo "warning: building on $PRETTY_NAME, not Ubuntu 22.04: the AppImage may need a newer glibc")
SUDO=; [[ $EUID -ne 0 ]] && SUDO=sudo
export DEBIAN_FRONTEND=noninteractive
echo "== build tools"
$SUDO apt-get update -qq
$SUDO apt-get install -y -qq --no-install-recommends ca-certificates curl file build-essential pkg-config \
  libdbus-1-dev libglib2.0-dev libwayland-dev libwayland-bin patchelf $XCB_PKGS \
  libegl1 libgl1 libfontconfig1 libxkbcommon0 >/dev/null

WORK="$(mktemp -d)"
APPDIR="$WORK/AppDir"
APP="$APPDIR/usr/share/ghelper-linux"
PY="$APPDIR/usr/python/bin/python3"
SITE="$APPDIR/usr/python/lib/python$PY_VER/site-packages"
mkdir -p "$APPDIR/usr" "$APP" "$OUT"

echo "== python $PY_VER (python-build-standalone)"
curl -fsSL "$PY_URL" -o "$WORK/python.tar.gz"
echo "$PY_SHA  $WORK/python.tar.gz" | sha256sum -c --quiet
tar -xzf "$WORK/python.tar.gz" -C "$APPDIR/usr"
# Tk and the test suite are never used
rm -rf "$APPDIR/usr/python/lib/python$PY_VER/"{test,idlelib,tkinter,turtledemo,ensurepip} \
  "$APPDIR/usr/python/lib/"{tcl*,tk*,itcl*,thread*,libtcl*,libtk*} "$APPDIR/usr/python/share"

echo "== PySide6 $PYSIDE, dbus-python $DBUS_PYTHON, numpy $NUMPY, evdev $EVDEV"
CC=gcc CXX=g++ "$PY" -m pip install -q --root-user-action=ignore --no-cache-dir --disable-pip-version-check \
  "PySide6-Essentials==$PYSIDE" "dbus-python==$DBUS_PYTHON" "numpy==$NUMPY" "evdev==$EVDEV"
"$PY" -m pip uninstall -q -y --root-user-action=ignore pip
QT="$SITE/PySide6/Qt"
# Qt Quick/QML, Designer and the translations are not used by the app (widgets only)
rm -rf "$QT/qml" "$QT/translations" "$SITE/PySide6/"{designer,assistant,linguist,lupdate,lrelease,qmlls,qmllint,qmlformat} \
  "$SITE/PySide6/"{examples,include,glue,typesystems,scripts}
for lib in $XCB_LIBS; do
  cp -L "/usr/lib/x86_64-linux-gnu/$lib" "$QT/lib/"
  patchelf --set-rpath '$ORIGIN' "$QT/lib/$lib"       # find each other there too
done
"$PY" -E -s "$SRC/packaging/appimage/trim_qt.py" "$SITE/PySide6"   # keep only what the imported Qt modules need

echo "== app"
cp -r "$SRC/ghelper_linux" "$SRC/helper" "$SRC/install.sh" "$SRC/LICENSE" "$APP/"
mkdir -p "$APP/packaging" "$APP/idle-helper" "$APP/gamma-helper"
cp "$SRC"/packaging/*.rules "$SRC"/packaging/*.service "$SRC"/packaging/*.desktop "$APP/packaging/"
cp -r "$SRC/packaging/kde" "$APP/packaging/"           # ghelper-linux --xgm-kde
find "$APP" -name __pycache__ -prune -exec rm -rf {} +
cp -r "$SRC/idle-helper" "$WORK/idle"
make -s -C "$WORK/idle" clean
make -s -C "$WORK/idle"
install -m755 "$WORK/idle/ghelper-idle" "$APP/idle-helper/ghelper-idle"
cp -r "$SRC/gamma-helper" "$WORK/gamma"
make -s -C "$WORK/gamma" clean
make -s -C "$WORK/gamma"
install -m755 "$WORK/gamma/ghelper-gamma" "$APP/gamma-helper/ghelper-gamma"
echo "../../../../share/ghelper-linux" > "$SITE/ghelper-linux.pth"
"$PY" -m compileall -q "$APP/ghelper_linux" "$APPDIR/usr/python/lib/python$PY_VER"

cat > "$APPDIR/AppRun" <<'SH'
#!/bin/sh
# -E: ignore PYTHONPATH/PYTHONHOME from the host; -s: ignore the user's site-packages
HERE="$(dirname "$(readlink -f "$0")")"
export APPDIR="${APPDIR:-$HERE}"
exec "$HERE/usr/python/bin/python3" -E -s -m ghelper_linux "$@"
SH
chmod +x "$APPDIR/AppRun"
sed 's|@BIN@|ghelper-linux|g' "$SRC/packaging/ghelper-linux.desktop" > "$APPDIR/ghelper-linux.desktop"
QT_QPA_PLATFORM=offscreen "$PY" -E -s - "$SRC/ghelper_linux/ui/icons/standard.ico" "$APPDIR/ghelper-linux.png" <<'PY'
import sys
from PySide6.QtGui import QGuiApplication, QIcon
app = QGuiApplication([])
assert QIcon(sys.argv[1]).pixmap(256, 256).save(sys.argv[2])
PY
ln -s ghelper-linux.png "$APPDIR/.DirIcon"
# AppStream metadata for AppImage catalogues; appimagetool looks for <desktop file name>.appdata.xml
install -Dm644 "$SRC/packaging/io.github.Bansaidnes.GHelper_Linux.metainfo.xml" "$APPDIR/usr/share/metainfo/ghelper-linux.appdata.xml"

echo "== smoke test"
QT_QPA_PLATFORM=offscreen "$APPDIR/AppRun" --help >/dev/null
QT_QPA_PLATFORM=offscreen "$PY" -E -s -c 'import PySide6.QtWidgets, PySide6.QtNetwork, dbus, dbus.mainloop.glib, numpy, evdev.ecodes, ghelper_linux.app; print("imports ok")'

echo "== appimagetool"
curl -fsSL "$TOOL_URL" -o "$WORK/appimagetool"
chmod +x "$WORK/appimagetool"
ARCH=x86_64 "$WORK/appimagetool" --appimage-extract-and-run --no-appstream "$APPDIR" "$OUT/$IMAGE" >/dev/null
(cd "$OUT" && sha256sum "$IMAGE" > "$IMAGE.sha256")
[[ -n ${OWNER:-} ]] && chown "$OWNER" "$OUT/$IMAGE" "$OUT/$IMAGE.sha256"
rm -rf "$WORK"
ls -la "$OUT/$IMAGE"
