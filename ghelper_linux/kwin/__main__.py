"""`python -m ghelper_linux.kwin --remove`: install.sh --uninstall drops the overlay's KWin window rule."""
import sys

from .. import desktop

if __name__ == "__main__" and "--remove" in sys.argv[1:]:
    d = desktop.get()
    d.unplace_windows()
    if hasattr(d, "remove_overlay_rule"):
        try:
            d.remove_overlay_rule()
        except Exception as e:  # noqa: BLE001
            print(f"overlay window rule not removed: {e}", file=sys.stderr)
