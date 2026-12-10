// G-Helper window placement for KWin (Wayland apps can't place their own windows).
// Rules from upstream: Settings.FormPosition, Fans.FormPosition, Extra.Keyboard_Shown, Updates_Shown.
//  main:    bottom-right of the work area, 10 px margin
//  fans:    5 px left of main; taller than main -> bottom-aligned (not above work area),
//           otherwise stretched to main's height and top-aligned
//  extra:   5 px left of main; taller -> bottom-aligned, clipped to main's height if it would go off-screen
//  updates: 5 px left of main, same height, top-aligned
//  slash:   like extra
//  matrix, handheld (Controller), keyboard, overlay settings, mouse: like extra (any other window of ours that is
//           not main, the overlay or the toast is placed like extra, e.g. the mouse window named after the device)
//  overlay: the hardware overlay: always on top, no taskbar entry, at the position its title carries
//           ("G-Helper Overlay @x,y")
//  toast:   bottom centre of the screen, 300 px above the edge (ToastForm)
//  centre:  first-start questions ("Set up asusctl") and every dialog of ours (messages, questions, errors,
//           pickers): the middle of the screen. Re-centred when its size changes, never when it is dragged
const MAIN = "G-Helper Linux";
const KINDS = [["Fans and Power", "fans"], ["Extra Settings", "extra"], ["Slash Lighting", "slash"],
               ["BIOS and Driver Updates", "updates"], ["Anime Matrix", "extra"], ["Controller", "extra"],
               ["Laptop Keyboard", "extra"], ["Overlay", "extra"]];
const OVERLAY = "G-Helper Overlay", TOAST = "G-Helper Toast", CENTRE = "Set up asusctl";

// Every move goes through setGeometry. On a fractional scale (1.5x) KWin snaps a requested position to the
// device-pixel grid, so "is it where we want it?" must allow a pixel of slack, or each frameGeometryChanged
// would request the same move again until the stack runs out. The busy flag also stops a ping-pong with
// another script that moves the window from its own frameGeometryChanged handler.
let busy = false;
function setGeometry(w, x, y, width, height) {
    const g = w.frameGeometry;
    if (busy || (Math.abs(g.x - x) < 1 && Math.abs(g.y - y) < 1 && Math.abs(g.width - width) < 1
                 && Math.abs(g.height - height) < 1)) return;
    busy = true;
    try { w.frameGeometry = {x: Math.round(x), y: Math.round(y), width: width, height: height}; }
    finally { busy = false; }
}
function isOurs(w) {
    return w && (w.normalWindow || w.utility || w.dialog) && (w.resourceClass == "ghelper-linux" || w.resourceClass == "python3");
}
function kind(w) {
    if (!isOurs(w)) return null;
    if (w.caption.indexOf(OVERLAY) == 0) return "overlay";
    if (w.caption.indexOf(TOAST) == 0) return "toast";
    if (w.caption.indexOf(CENTRE) == 0) return "centre";
    // QMessageBox, QInputDialog, colour/file pickers. On X11 KWin types them as dialogs; on Wayland they arrive as
    // normal windows that are only modal (transient too when their parent is shown), and a message titled
    // "G-Helper Linux" was placed as the main window (bottom-right corner), others as child windows.
    if (w.dialog || w.modal) return "centre";
    if (!w.normalWindow) return null;
    if (w.caption.indexOf(MAIN) == 0) return "main";
    for (const [prefix, k] of KINDS) if (w.caption.indexOf(prefix) == 0) return k;
    return w.caption.length && w.resourceClass == "ghelper-linux" ? "extra" : null;   // e.g. the mouse window
}
function placeOverlay(w) {
    w.keepAbove = true;
    w.skipTaskbar = true; w.skipPager = true; w.skipSwitcher = true;
    const m = /@(-?\d+),(-?\d+)/.exec(w.caption);
    if (!m) return;
    const g = w.frameGeometry, x = parseInt(m[1]), y = parseInt(m[2]);
    setGeometry(w, x, y, g.width, g.height);
}
function placeToast(w) {
    w.keepAbove = true;
    w.skipTaskbar = true; w.skipPager = true; w.skipSwitcher = true;
    const a = workspace.clientArea(KWin.FullScreenArea, w), g = w.frameGeometry;
    setGeometry(w, a.x + (a.width - g.width) / 2, a.y + a.height - 300 - g.height, g.width, g.height);
}
function placeCentre(w) {
    const a = workspace.clientArea(KWin.MaximizeArea, w), g = w.frameGeometry;
    setGeometry(w, a.x + (a.width - g.width) / 2, a.y + (a.height - g.height) / 2, g.width, g.height);
}
function findMain() {
    for (const w of workspace.windowList()) if (kind(w) == "main") return w;
    return null;
}
function placeMain(w) {
    w.keepAbove = TOPMOST;
    const a = workspace.clientArea(KWin.MaximizeArea, w);
    const g = w.frameGeometry;
    setGeometry(w, a.x + a.width - 10 - g.width, a.y + a.height - 10 - g.height, g.width, g.height);
}
function placeChild(w, k) {
    w.keepAbove = TOPMOST;
    const m = findMain();
    if (!m) return;
    const a = workspace.clientArea(KWin.MaximizeArea, m);
    const mg = m.frameGeometry, g = w.frameGeometry;
    let h = g.height, y;
    if (k == "updates") {
        h = mg.height; y = mg.y;
    } else if (g.height > mg.height) {
        y = mg.y + mg.height - g.height;
        if (y < a.y) {
            if (k == "fans") { y = a.y; } else { y = mg.y; h = mg.height; }
        }
    } else {
        y = mg.y;
        if (k == "fans") h = mg.height;
    }
    setGeometry(w, mg.x - g.width - 5, y, g.width, h);
}
function place(w) {
    const k = kind(w);
    if (k == "main") placeMain(w);
    else if (k == "overlay") placeOverlay(w);
    else if (k == "toast") placeToast(w);
    else if (k == "centre") placeCentre(w);
    else if (k) placeChild(w, k);
}
function watch(w) {
    if (!isOurs(w)) return;
    place(w);
    // captions are set before mapping, but re-check once the window settles its size. A centred window is only
    // re-centred when its size changes (a message box wrapping its text), so it can still be dragged away.
    let size = w.frameGeometry.width + "x" + w.frameGeometry.height;
    w.frameGeometryChanged.connect(function () {
        const k = kind(w), now = w.frameGeometry.width + "x" + w.frameGeometry.height;
        if (k == "main") placeMain(w);
        else if (k == "centre" && now != size) placeCentre(w);
        size = now;
    });
    w.captionChanged.connect(function () { if (kind(w) == "overlay") placeOverlay(w); });
}
workspace.windowAdded.connect(watch);
for (const w of workspace.windowList()) watch(w);
