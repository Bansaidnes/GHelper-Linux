/* ghelper-idle <seconds>: prints "idle" after <seconds> without keyboard/mouse input and
 * "resume" on the next input. Uses ext_idle_notifier_v1 v2 get_input_idle_notification, which
 * (unlike swayidle) ignores idle inhibitors from video players, games, browsers etc. --
 * the same "last input" rule G-Helper uses for the keyboard backlight timeout on Windows. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wayland-client.h>
#include "ext-idle-notify-v1-client-protocol.h"

static struct wl_seat *seat;
static struct ext_idle_notifier_v1 *notifier;
static uint32_t notifier_version;

static void reg_global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t ver) {
    if (!strcmp(iface, wl_seat_interface.name) && !seat)
        seat = wl_registry_bind(r, name, &wl_seat_interface, 1);
    else if (!strcmp(iface, ext_idle_notifier_v1_interface.name)) {
        notifier_version = ver < 2 ? ver : 2;
        notifier = wl_registry_bind(r, name, &ext_idle_notifier_v1_interface, notifier_version);
    }
}
static void reg_remove(void *d, struct wl_registry *r, uint32_t name) {}
static const struct wl_registry_listener reg_listener = {reg_global, reg_remove};

static void on_idle(void *d, struct ext_idle_notification_v1 *n) { puts("idle"); fflush(stdout); }
static void on_resume(void *d, struct ext_idle_notification_v1 *n) { puts("resume"); fflush(stdout); }
static const struct ext_idle_notification_v1_listener idle_listener = {on_idle, on_resume};

int main(int argc, char **argv) {
    if (argc != 2 || atoi(argv[1]) <= 0) { fprintf(stderr, "usage: %s <seconds>\n", argv[0]); return 2; }
    struct wl_display *dpy = wl_display_connect(NULL);
    if (!dpy) { fprintf(stderr, "no Wayland display\n"); return 1; }
    struct wl_registry *reg = wl_display_get_registry(dpy);
    wl_registry_add_listener(reg, &reg_listener, NULL);
    wl_display_roundtrip(dpy);
    if (!seat || !notifier) { fprintf(stderr, "compositor lacks ext_idle_notifier_v1\n"); return 1; }
    uint32_t ms = (uint32_t)atoi(argv[1]) * 1000;
    struct ext_idle_notification_v1 *n = notifier_version >= 2
        ? ext_idle_notifier_v1_get_input_idle_notification(notifier, ms, seat)
        : ext_idle_notifier_v1_get_idle_notification(notifier, ms, seat);
    ext_idle_notification_v1_add_listener(n, &idle_listener, NULL);
    while (wl_display_dispatch(dpy) != -1) {}
    return 0;
}
