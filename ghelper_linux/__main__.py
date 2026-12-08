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
    p.add_argument("--mode", choices=["next", "prev", "silent", "balanced", "turbo"])
    p.add_argument("--gpu", choices=["eco", "standard", "optimized", "ultimate"])
    p.add_argument("--refresh", choices=["toggle", "auto", "low", "high"])
    p.add_argument("--kbd", choices=["up", "down"])
    p.add_argument("--action", help="run a hotkey action (mode, aura, screen, gpu) in the running app")
    p.add_argument("-v", "--verbose", action="store_true")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO if a.verbose else logging.WARNING, format="%(name)s: %(message)s")

    if a.mode or a.gpu or a.refresh or a.kbd:
        from . import actions, osd
        from .backend.sensors import Sensors
        from .controller import Controller
        ctl = Controller()
        try:
            if a.mode in ("next", "prev"):
                ctl.cycle_mode(reverse=a.mode == "prev", notify=osd.show)
            elif a.mode:
                ctl.set_mode(a.mode, notify=osd.show)
            if a.gpu:
                act = ctl.set_gpu_mode(a.gpu, Sensors().read().on_battery)
                print(f"GPU {a.gpu}: {act}")
            if a.refresh == "toggle":
                actions.run(ctl, "screen")
            elif a.refresh:
                ctl.set_refresh(a.refresh, Sensors().read().on_battery)
            if a.kbd:
                actions.run(ctl, f"kbd_{a.kbd}")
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

    from .app import run_gui
    return run_gui(show=a.show or not a.tray)


if __name__ == "__main__":
    sys.exit(main())
