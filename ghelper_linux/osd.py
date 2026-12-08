"""KDE on-screen display for hotkey actions (G-Helper shows its own toast)."""
import subprocess


def show(text: str, icon: str = "speedometer"):
    try:
        subprocess.Popen(["qdbus6", "org.kde.plasmashell", "/org/kde/osdService", "org.kde.osdService.showText",
                          icon, text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except FileNotFoundError:
        pass
