# G-Helper Linux (XG Mobile without a reboot): KWin uses only the integrated GPU and Mesa's EGL, so it never
# holds the NVIDIA card open and the card can be unplugged in software. Installed to
# ~/.config/plasma-workspace/env/ with ghelper-linux.conf as KWin's drop-in by `install.sh --xgm-kde` (opt-in: outputs
# wired to the dGPU stay dark); `install.sh --uninstall` removes both (log in again to undo). Ported from Asus GPU Tray
# (github.com/jkocon/Asus_GPU_Tray, kde/asus-gpu-tray-kwin.sh).
# /dev/dri/ghelper-igpu-card comes from /etc/udev/rules.d/70-ghelper-linux-igpu.rules. Not in MUX mode: the panel
# is wired to the dGPU then, and KWin on the iGPU would find no outputs (black screen).
env_file="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/ghelper-linux-kwin.env"
rm -f "$env_file"
mux=$(cat /sys/class/firmware-attributes/asus-armoury/attributes/gpu_mux_mode/current_value 2>/dev/null ||
      cat /sys/devices/platform/asus-nb-wmi/gpu_mux_mode 2>/dev/null)
if [ -e /dev/dri/ghelper-igpu-card ] && [ "$mux" != 0 ]; then
    # Resolved to /dev/dri/cardN: KWin 6.8.0 matches udev paths literally, so with the link it fails to re-add
    # the GPU on resume and the panel stays black (KDE bug 527309).
    export KWIN_DRM_DEVICES="$(readlink -f /dev/dri/ghelper-igpu-card)"
    # Read by the KWin service only (ghelper-linux.conf), so apps still get NVIDIA's EGL.
    [ -e /usr/share/glvnd/egl_vendor.d/50_mesa.json ] &&
        echo __EGL_VENDOR_LIBRARY_FILENAMES=/usr/share/glvnd/egl_vendor.d/50_mesa.json > "$env_file"
fi
