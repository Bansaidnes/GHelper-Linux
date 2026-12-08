"""Remove the parts of the PySide6-Essentials wheel the app never loads (Qt Quick/QML, Designer, SQL, ...).

Keeps the Python modules the app imports, the plugins a desktop session needs, and every Qt library those link to
(followed through readelf's NEEDED entries); everything else under PySide6 goes.

    python trim_qt.py <site-packages>/PySide6
"""
import re
import subprocess
import sys
from pathlib import Path

MODULES = {"QtCore", "QtGui", "QtWidgets", "QtNetwork"}
PLUGINS = {
    "platforms": ["libqxcb.so", "libqwayland.so", "libqoffscreen.so", "libqminimal.so"],
    "platformthemes": None,                 # None: the whole folder (xdg portal, gtk3)
    "platforminputcontexts": ["libcomposeplatforminputcontextplugin.so", "libibusplatforminputcontextplugin.so"],
    "iconengines": None,                    # svg icons
    "imageformats": None,                   # ico, svg, png ...
    "tls": None,
    "networkinformation": None,
    "wayland-decoration-client": None,
    "wayland-graphics-integration-client": None,
    "wayland-shell-integration": None,
    "xcbglintegrations": None,
}


def needed(path: Path) -> list[str]:
    out = subprocess.run(["readelf", "-d", str(path)], capture_output=True, text=True).stdout
    return re.findall(r"\(NEEDED\)\s+Shared library: \[([^\]]+)\]", out)


def main(pyside: Path):
    qt_lib, plugins = pyside / "Qt" / "lib", pyside / "Qt" / "plugins"
    keep_files: list[Path] = [pyside / f"{m}.abi3.so" for m in MODULES]
    libs = {p.name: p for p in qt_lib.iterdir() if p.is_file()}
    for folder in plugins.iterdir():
        want = PLUGINS.get(folder.name, [])
        for f in sorted(folder.glob("*.so")):
            # a plugin for a Qt module the wheel doesn't ship (libqpdf needs QtPdf) could never load
            broken = any(n.startswith("libQt6") and n not in libs for n in needed(f))
            if (want is None or f.name in want) and not broken:
                keep_files.append(f)
            else:
                f.unlink()
        if not any(folder.iterdir()):
            folder.rmdir()
    keep, todo = set(), list(keep_files)
    while todo:
        f = todo.pop()
        for name in needed(f):
            if name in libs and name not in keep:
                keep.add(name)
                todo.append(libs[name])
    for name, p in libs.items():
        if name not in keep:
            p.unlink()
    for f in pyside.glob("Qt*.abi3.so"):
        if f.name.split(".")[0] not in MODULES:
            f.unlink()
            for stub in (f.with_name(f.name.split(".")[0] + ".pyi"),):
                stub.unlink(missing_ok=True)
    print(f"kept {len(keep)} Qt libraries: {', '.join(sorted(keep))}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
