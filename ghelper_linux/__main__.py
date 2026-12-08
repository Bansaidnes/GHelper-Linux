"""ghelper-linux [--tray | --show] [--mode next|silent|balanced|turbo] [--gpu eco|standard|optimized|ultimate]
             [--refresh toggle|auto|low|high] [--kbd up|down] [--action NAME]"""
from __future__ import annotations

import argparse
import logging
import sys


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="ghelper-linux", description="G-Helper for Linux (ASUS ROG)")
    p.add_argument("--tray", action="store_true", help="start in the tray (autostart)")
    p.add_argument("--show", action="store_true", help="open the main window")
    p.add_argument("--mode", metavar="MODE", help="next, prev, silent, balanced, turbo or a custom mode id")
    p.add_argument("--gpu", choices=["eco", "standard", "optimized", "ultimate"])
    p.add_argument("--refresh", choices=["toggle", "auto", "low", "high"])
    p.add_argument("--kbd", choices=["up", "down"])
    p.add_argument("--action", help="run a hotkey action (mode, aura, screen, gpu) in the running app")
    p.add_argument("--key", choices=["m4", "fn_f4", "fn_f5"], help="act as if an ASUS key was pressed (uses its binding)")
    p.add_argument("--simulate", metavar="FIXTURE", help="show the UI for another model from tests/fixtures/sysfs")
    p.add_argument("--shots", metavar="DIR", help="with --simulate: save PNGs of every window and exit")
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args(argv)
    if a.simulate:
        from .simulate import run
        return 1 if run(a.simulate, a.shots) else 0
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING, format="%(name)s: %(message)s")

    ops = [(k, getattr(a, k)) for k in ("mode", "gpu", "refresh", "kbd") if getattr(a, k)]
    if ops:
        import json
        from PySide6.QtCore import QCoreApplication
        from .app import send_to_running
        QCoreApplication(sys.argv)
        if send_to_running("ops:" + json.dumps(ops)):
            return 0
        from . import actions
        from .controller import Controller
        try:
            for line in actions.run_ops(Controller(), ops):
                print(line)
        except Exception as e:
            print(f"ghelper-linux: {e}", file=sys.stderr)
            return 1
        return 0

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
        QCoreApplication(sys.argv)
        if send_to_running("key:" + a.key):
            return 0
        a.show = True  # not running yet: M4 starts it

    from .app import run_gui
    return run_gui(show=a.show or not a.tray)


if __name__ == "__main__":
    sys.exit(main())
