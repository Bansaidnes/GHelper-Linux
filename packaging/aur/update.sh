#!/bin/bash
# Point the AUR package at a release: packaging/aur/update.sh 0.5.19
# Sets pkgver (pkgrel back to 1), pins the source tarball's sha256 and regenerates .SRCINFO.
set -euo pipefail
ver=${1:?usage: update.sh <version, e.g. 0.5.19>}
cd "$(dirname "$0")"
url="https://github.com/Bansaidnes/GHelper-Linux/archive/refs/tags/v$ver.tar.gz"
sha=$(curl -fsSL "$url" | sha256sum | cut -d' ' -f1)
sed -i -e "s/^pkgver=.*/pkgver=$ver/" -e "s/^pkgrel=.*/pkgrel=1/" -e "s/^sha256sums=.*/sha256sums=('$sha')/" PKGBUILD
makepkg --printsrcinfo > .SRCINFO
echo "PKGBUILD and .SRCINFO now at $ver ($sha)"
