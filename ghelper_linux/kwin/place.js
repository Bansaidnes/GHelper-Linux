// G-Helper window placement for KWin (Wayland apps can't place their own windows).
// Rules from upstream: Settings.FormPosition, Fans.FormPosition, Extra.Keyboard_Shown, Updates_Shown.
//  main:    bottom-right of the work area, 10 px margin
//  fans:    5 px left of main; taller than main -> bottom-aligned (not above work area),
//           otherwise stretched to main's height and top-aligned
//  extra:   5 px left of main; taller -> bottom-aligned, clipped to main's height if it would go off-screen
//  updates: 5 px left of main, same height, top-aligned
//  slash:   like extra
const MAIN = "G-Helper Linux";
const KINDS = [["Fans and Power", "fans"], ["Extra Settings", "extra"], ["Slash Lighting", "slash"],
               ["BIOS and Driver Updates", "updates"]];

function isOurs(w) {
    return w && w.normalWindow && (w.resourceClass == "ghelper-linux" || w.resourceClass == "python3");
}
function kind(w) {
    if (!isOurs(w)) return null;
    if (w.caption.indexOf(MAIN) == 0) return "main";
    for (const [prefix, k] of KINDS) if (w.caption.indexOf(prefix) == 0) return k;
    return null;
}
function findMain() {
    for (const w of workspace.windowList()) if (kind(w) == "main") return w;
    return null;
}
function placeMain(w) {
    w.keepAbove = TOPMOST;
    const a = workspace.clientArea(KWin.MaximizeArea, w);
    const g = w.frameGeometry;
    const x = a.x + a.width - 10 - g.width, y = a.y + a.height - 10 - g.height;
    if (g.x != x || g.y != y) w.frameGeometry = {x: x, y: y, width: g.width, height: g.height};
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
    w.frameGeometry = {x: mg.x - g.width - 5, y: y, width: g.width, height: h};
}
function place(w) {
    const k = kind(w);
    if (k == "main") placeMain(w);
    else if (k) placeChild(w, k);
}
function watch(w) {
    if (!isOurs(w)) return;
    place(w);
    // captions are set before mapping, but re-check once the window settles its size
    w.frameGeometryChanged.connect(function () { if (kind(w) == "main") placeMain(w); });
}
workspace.windowAdded.connect(watch);
for (const w of workspace.windowList()) watch(w);
