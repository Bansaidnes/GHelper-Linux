"""ghelper-linux [--tray | --show] [--mode ...] [--gpu ...] [--charge [N]] [--refresh ...] [--kbd ...] [--aura ...]
             [--overlay ...] [--open WINDOW [--tab cpu|gpu|uv]] [--action NAME] [--key KEY]"""
from __future__ import annotations

import argparse
import logging
import os
import sys

from . import __version__

EPILOG = """\
Operations run in the tray app when it is running (so its settings stay current), otherwise directly.

  --mode silent|balanced|turbo|<custom mode id>   switch performance mode; next / prev cycle through all of them
  --gpu eco|standard|optimized|ultimate           switch GPU mode (Ultimate needs a MUX model and a reboot)
  --charge 80                                     set the battery charge limit (40-100, or 60/80/100 on some models)
  --charge                                        re-apply the saved charge limit (run at boot, like upstream's `charge`)
  --refresh toggle|auto|low|high                  screen refresh rate
  --kbd up|down                                   keyboard backlight brightness
  --aura next|prev                                keyboard lighting mode
  --overlay on|off|toggle                         hardware overlay
  --speakers flat|tuned|bass|off                  2024+ Zephyrus G14/G16: speaker fix and tuning (off = Linux default)
  --open fans|extra|slash|updates|matrix|...      open a window; with fans, --tab cpu|gpu|uv picks the tab
  --action mode|aura|screen|gpu|...               run a hotkey action in the running app
  --key m1..m5|fn_f4|fn_f5|fnc|fnv|fne|cc|paddle  act as if that ASUS key was pressed (uses its binding)
"""

TABS = {"cpu": 0, "gpu": 1, "uv": 2}
# the bindable ASUS keys (hotkeys.DEFAULTS; listed here so --help needs no evdev import)
KEY_NAMES = ["m1", "m2", "m3", "m4", "m5", "fn_f4", "fn_f5", "fnc", "fnv", "fne", "cc", "paddle"]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ghelper-linux", description="G-Helper for Linux (ASUS ROG)", epilog=EPILOG,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--tray", action="store_true", help="start in the tray (autostart)")
    p.add_argument("--show", action="store_true", help="open the main window")
    p.add_argument("--mode", metavar="MODE", help="next, prev, silent, balanced, turbo or a custom mode id")
    p.add_argument("--gpu", choices=["eco", "standard", "optimized", "ultimate"])
    p.add_argument("--charge-full", action="store_true", dest="charge_full",
                   help="charge to 100%% once (again: back to the charge limit)")
    p.add_argument("--status", action="store_true", help="print the current mode, GPU mode, temperatures, fans...")
    p.add_argument("--json", action="store_true", help="with --status: one JSON object")
    p.add_argument("--charge", nargs="?", const="saved", metavar="N",
                   help="set the charge limit to N percent; without N apply the saved limit")
    p.add_argument("--refresh", choices=["toggle", "auto", "low", "high"])
    p.add_argument("--kbd", choices=["up", "down"])
    p.add_argument("--aura", choices=["next", "prev"], help="cycle the keyboard lighting mode")
    p.add_argument("--overlay", choices=["on", "off", "toggle"], help="hardware overlay")
    p.add_argument("--speakers", choices=["flat", "tuned", "bass", "off"],
                   help="2024+ Zephyrus G14/G16: speaker fix and tuning (off = Linux default)")
    p.add_argument("--speakers-daemon", action="store_true", dest="speakers_daemon", help=argparse.SUPPRESS)
    p.add_argument("--import-windows", metavar="CONFIG_JSON", dest="import_windows",
                   help="add the custom modes from Windows G-Helper's config.json (%%APPDATA%%\\GHelper)")
    p.add_argument("--open", metavar="WINDOW", help="open a window in the running app (fans, extra, slash, updates...)")
    p.add_argument("--tab", choices=list(TABS), help="with --open fans: the tab to show")
    p.add_argument("--action", help="run a hotkey action (mode, aura, screen, gpu) in the running app")
    p.add_argument("--key", choices=KEY_NAMES, help="act as if an ASUS key was pressed (uses its binding)")
    p.add_argument("--simulate", metavar="FIXTURE", help="show the UI for another model from tests/fixtures/sysfs")
    p.add_argument("--shots", metavar="DIR", help="with --simulate: save PNGs of every window and exit")
    p.add_argument("--setup-system", action="store_true", dest="setup_system",
                   help="AppImage: install the root helper, polkit policy and udev rules (asks for sudo)")
    p.add_argument("--uninstall", action="store_true", help="AppImage: remove what it installed (asks for sudo)")
    p.add_argument("--install", action="store_true",
                   help="AppImage: set up the menu entry, autostart and shortcuts, then the root files (asks for sudo)")
    p.add_argument("--xgm-kde", action="store_true", dest="xgm_kde",
                   help="KDE Plasma: keep KWin on the integrated GPU so the XG Mobile can switch live (opt-in)")
    p.add_argument("--xgm-report", action="store_true", dest="xgm_report",
                   help="print an XG Mobile diagnostics report to paste into a GitHub issue (read-only)")
    p.add_argument("--dgpu", nargs=argparse.REMAINDER, metavar="CMD",
                   help="start a program on the NVIDIA GPU (through cardwire when it runs, else PRIME offload)")
    p.add_argument("--diagnostics", action="store_true",
                   help="print a diagnostics report (host and user names left out) to paste into a GitHub issue")
    p.add_argument("--version", action="version", version=f"G-Helper Linux {__version__}")
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def ops_of(a) -> list:
    """The machine-changing operations in the order upstream's hotkeys would apply them."""
    ops = [(k, getattr(a, k)) for k in ("import_windows", "mode", "gpu", "charge", "refresh", "kbd", "aura", "overlay",
                                       "speakers")
           if getattr(a, k) is not None]
    if getattr(a, "charge_full", False):
        ops.append(("charge_full", "toggle"))
    return ops


def appimage_install(arg: str) -> int:
    """--install / --setup-system / --uninstall: run the AppImage's install.sh in this terminal (sudo asks for the
    password). --install first sets up the user files from inside the AppImage, then the root files."""
    import subprocess
    from .services import appimage
    img = appimage.path()
    if img is None:
        print("ghelper-linux: this is not the AppImage. From a git checkout, run: bash install.sh "
              + ("" if arg == "--install" else arg), file=sys.stderr)
        return 2
    env = appimage.user_setup_env(img)
    if arg == "--install":
        if subprocess.run(appimage.user_setup_cmd(), env=env).returncode:
            return 1
        from . import config
        cfg = config.load()
        cfg["appimage_setup"] = __version__
        config.save(cfg)
        arg = "--system"
    stage = appimage.stage_system()       # sudo's root can't read the AppImage's mount either
    os.execve("/bin/bash", ["bash", str(stage / "install.sh"), arg], env)


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    if a.xgm_kde:
        # user files only (~/.config): install.sh runs straight from the AppImage's mount or the git checkout
        import subprocess
        from .services import appimage
        return subprocess.run(["/bin/bash", str(appimage.ROOT / "install.sh"), "--xgm-kde"]).returncode
    if a.dgpu is not None:
        from .backend import smart
        try:
            argv, env = smart.launch_argv(a.dgpu)
        except smart.SmartError as e:
            print(e, file=sys.stderr)
            return 2
        try:
            os.execvpe(argv[0], argv, {**os.environ, **env})
        except OSError as e:
            print(f"{argv[0]}: {e}", file=sys.stderr)
            return 127
    if a.status:
        logging.basicConfig(level=logging.ERROR)
        from . import status
        sys.stdout.write(status.render(a.json))
        return 0
    if a.action:
        from . import hotkeys
        if a.action not in hotkeys.ACTIONS and a.action not in ("kbd_idle", "kbd_wake"):
            print(f"ghelper-linux: unknown action {a.action!r}. Actions: " + ", ".join(sorted(hotkeys.ACTIONS)),
                  file=sys.stderr)
            return 2
    if a.open:
        from .ui import windows
        if a.open not in windows.names():
            print(f"ghelper-linux: unknown window {a.open!r}. Windows: " + ", ".join(sorted(windows.names())),
                  file=sys.stderr)
            return 2
    if a.diagnostics:
        from . import config
        from .backend import diagnostics
        sys.stdout.write(diagnostics.build(config.load()))
        return 0
    if a.xgm_report:
        from .backend import xgm_report
        sys.stdout.write(xgm_report.build())
        return 0
    if a.setup_system or a.uninstall or a.install:
        return appimage_install("--system" if a.setup_system else "--uninstall" if a.uninstall else "--install")
    if a.simulate:
        from .simulate import run
        return 1 if run(a.simulate, a.shots) else 0
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING, format="%(name)s: %(message)s")
    if a.speakers_daemon:
        logging.getLogger().setLevel(logging.INFO)
        from .backend import speakers
        speakers.run_daemon()
        return 0

    if a.import_windows:
        a.import_windows = os.path.abspath(os.path.expanduser(a.import_windows))   # the tray app has another cwd
    ops = ops_of(a)
    bad = next((v for k, v in ops if k == "mode" and v not in ("next", "prev")), None)
    if bad is not None:
        from . import config
        from .backend import power
        cfg = config.load()
        if not power.exists(cfg, bad):
            print(f"ghelper-linux: unknown mode {bad!r} (silent, balanced, turbo, next, prev"
                  + "".join(f", {m}" for m in cfg.get("modes", {}) if power.exists(cfg, m)
                            and m not in power.BASES) + ")", file=sys.stderr)
            return 2
    if ops:
        import json
        from PySide6.QtCore import QCoreApplication
        from .app import send_to_running
        QCoreApplication(sys.argv)
        if send_to_running("ops:" + json.dumps(ops)):
            return 0
        from . import cli_ops
        from .controller import Controller
        try:
            for line in cli_ops.run_ops(Controller(), ops):
                print(line)
        except Exception as e:
            print(f"ghelper-linux: {e}", file=sys.stderr)
            return 1
        return 0

    if a.open:
        from PySide6.QtCore import QCoreApplication
        from .app import send_to_running
        QCoreApplication(sys.argv)
        msg = "open:" + a.open + (f":{TABS[a.tab]}" if a.tab and a.open == "fans" else "")
        if send_to_running(msg):
            return 0
        print("ghelper-linux is not running (start it, then use --open)", file=sys.stderr)
        return 1

    if a.action:
        from PySide6.QtCore import QCoreApplication
        from .app import send_to_running
        QCoreApplication(sys.argv)
        if not send_to_running(a.action):
            print("ghelper-linux is not running", file=sys.stderr)
            return 1
        return 0

    if a.key:
        from PySide6.QtCore import QCoreApplication
        from .app import send_to_running
        core = QCoreApplication(sys.argv)
        if send_to_running("key:" + a.key):
            return 0
        a.show = True  # not running yet: M4 starts it
        # run_gui needs a QApplication, and Qt allows one application object per process
        core.shutdown()
        del core

    from .app import run_gui
    return run_gui(show=a.show or not a.tray)


if __name__ == "__main__":
    sys.exit(main())
