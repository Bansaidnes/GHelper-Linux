/* ghelper-gamma <output> <r> <g> <b>: applies per-channel 1D RGB gamma gains (0.0..1.0) to a
 * Wayland output via zwlr_gamma_control_manager_v1 and holds the control alive until SIGTERM/SIGINT
 * (destroying the control restores the compositor's default gamma ramp). When stdin is a pipe, it also
 * exits once the other end closes: the app holds that end, so the helper never outlives it. */
#define _GNU_SOURCE
#include <errno.h>
#include <math.h>
#include <poll.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#include <wayland-client.h>
#include "wlr-gamma-control-unstable-v1-client-protocol.h"

#define MAX_OUTPUTS 16

struct output_info {
    struct wl_output *wl;
    char name[64];
};

static struct zwlr_gamma_control_manager_v1 *gamma_mgr;
static struct output_info outputs[MAX_OUTPUTS];
static int n_outputs;
static double gains[3] = {1.0, 1.0, 1.0};
static int applied;
static volatile sig_atomic_t stop_req;

static void on_sig(int sig) { (void)sig; stop_req = 1; }

static void out_geometry(void *d, struct wl_output *o, int32_t x, int32_t y, int32_t pw, int32_t ph,
                         int32_t sub, const char *mk, const char *md, int32_t tr) {
    (void)d; (void)o; (void)x; (void)y; (void)pw; (void)ph; (void)sub; (void)mk; (void)md; (void)tr;
}
static void out_mode(void *d, struct wl_output *o, uint32_t f, int32_t w, int32_t h, int32_t r) {
    (void)d; (void)o; (void)f; (void)w; (void)h; (void)r;
}
static void out_done(void *d, struct wl_output *o) { (void)d; (void)o; }
static void out_scale(void *d, struct wl_output *o, int32_t s) { (void)d; (void)o; (void)s; }
static void out_name(void *d, struct wl_output *o, const char *name) {
    (void)o;
    struct output_info *info = d;
    if (name) {
        strncpy(info->name, name, sizeof(info->name) - 1);
        info->name[sizeof(info->name) - 1] = '\0';
    }
}
static void out_desc(void *d, struct wl_output *o, const char *desc) { (void)d; (void)o; (void)desc; }

static const struct wl_output_listener out_listener = {
    .geometry = out_geometry,
    .mode = out_mode,
    .done = out_done,
    .scale = out_scale,
    .name = out_name,
    .description = out_desc,
};

static void reg_global(void *d, struct wl_registry *r, uint32_t name, const char *iface, uint32_t ver) {
    (void)d;
    if (!strcmp(iface, zwlr_gamma_control_manager_v1_interface.name) && !gamma_mgr) {
        gamma_mgr = wl_registry_bind(r, name, &zwlr_gamma_control_manager_v1_interface, 1);
    } else if (!strcmp(iface, wl_output_interface.name) && n_outputs < MAX_OUTPUTS) {
        uint32_t bind_ver = ver >= 4 ? 4 : ver;
        struct output_info *info = &outputs[n_outputs++];
        info->wl = wl_registry_bind(r, name, &wl_output_interface, bind_ver);
        info->name[0] = '\0';
        wl_output_add_listener(info->wl, &out_listener, info);
    }
}
static void reg_remove(void *d, struct wl_registry *r, uint32_t name) { (void)d; (void)r; (void)name; }
static const struct wl_registry_listener reg_listener = {reg_global, reg_remove};

static int write_all(int fd, const void *buf, size_t len) {
    const uint8_t *p = buf;
    while (len > 0) {
        ssize_t n = write(fd, p, len);
        if (n < 0) {
            if (errno == EINTR) continue;
            return -1;
        }
        p += n;
        len -= (size_t)n;
    }
    return 0;
}

static void on_gamma_size(void *d, struct zwlr_gamma_control_v1 *ctrl, uint32_t size) {
    (void)d;
    if (size < 2) { fprintf(stderr, "invalid gamma size %u\n", size); exit(1); }
    size_t bytes = (size_t)size * 3 * sizeof(uint16_t);
    uint16_t *table = malloc(bytes);
    if (!table) { perror("malloc"); exit(1); }
    for (int ch = 0; ch < 3; ch++) {
        double g = gains[ch];
        if (g < 0.0) g = 0.0;
        if (g > 1.0) g = 1.0;
        for (uint32_t i = 0; i < size; i++) {
            double v = g * ((double)i / (double)(size - 1)) * 65535.0;
            if (v > 65535.0) v = 65535.0;
            table[(size_t)ch * size + i] = (uint16_t)llround(v);
        }
    }
    int fd = memfd_create("ghelper-gamma", MFD_CLOEXEC);
    if (fd < 0) { perror("memfd_create"); free(table); exit(1); }
    if (write_all(fd, table, bytes) < 0 || lseek(fd, 0, SEEK_SET) < 0) {
        perror("write gamma table");
        close(fd);
        free(table);
        exit(1);
    }
    free(table);
    zwlr_gamma_control_v1_set_gamma(ctrl, fd);
    close(fd);
    applied = 1;
    puts("ok");
    fflush(stdout);
}

static void on_gamma_failed(void *d, struct zwlr_gamma_control_v1 *ctrl) {
    (void)d; (void)ctrl;
    fprintf(stderr, "gamma control failed or revoked\n");
    stop_req = 1;
}

static const struct zwlr_gamma_control_v1_listener gamma_listener = {
    .gamma_size = on_gamma_size,
    .failed = on_gamma_failed,
};

static double parse_gain(const char *s) {
    char *end = NULL;
    double v = strtod(s, &end);
    if (!end || *end != '\0' || v <= 0.0 || v > 1.0) return -1.0;
    return v;
}

int main(int argc, char **argv) {
    if (argc != 5) {
        fprintf(stderr, "usage: %s <output> <r_gain> <g_gain> <b_gain>\n", argv[0]);
        return 2;
    }
    const char *want = argv[1];
    for (int i = 0; i < 3; i++) {
        gains[i] = parse_gain(argv[2 + i]);
        if (gains[i] < 0.0) {
            fprintf(stderr, "invalid gain '%s' (expected 0.0 < g <= 1.0)\n", argv[2 + i]);
            return 2;
        }
    }

    struct sigaction sa = {0};
    sa.sa_handler = on_sig;
    sigaction(SIGTERM, &sa, NULL);
    sigaction(SIGINT, &sa, NULL);

    struct wl_display *dpy = wl_display_connect(NULL);
    if (!dpy) { fprintf(stderr, "no Wayland display\n"); return 1; }
    struct wl_registry *reg = wl_display_get_registry(dpy);
    wl_registry_add_listener(reg, &reg_listener, NULL);
    wl_display_roundtrip(dpy);
    wl_display_roundtrip(dpy);

    if (!gamma_mgr) { fprintf(stderr, "compositor lacks zwlr_gamma_control_manager_v1\n"); return 1; }

    struct wl_output *target = NULL;
    for (int i = 0; i < n_outputs; i++) {
        if (!strcmp(outputs[i].name, want)) { target = outputs[i].wl; break; }
    }
    if (!target) {
        fprintf(stderr, "output '%s' not found\n", want);
        return 1;
    }

    struct zwlr_gamma_control_v1 *ctrl = zwlr_gamma_control_manager_v1_get_gamma_control(gamma_mgr, target);
    zwlr_gamma_control_v1_add_listener(ctrl, &gamma_listener, NULL);
    wl_display_roundtrip(dpy);
    if (!applied || stop_req) {
        zwlr_gamma_control_v1_destroy(ctrl);
        wl_display_flush(dpy);
        wl_display_disconnect(dpy);
        return 1;
    }

    struct stat st;
    int piped = fstat(STDIN_FILENO, &st) == 0 && S_ISFIFO(st.st_mode);
    struct pollfd pfd[2] = {
        {.fd = wl_display_get_fd(dpy), .events = POLLIN},
        {.fd = piped ? STDIN_FILENO : -1, .events = 0},     /* POLLHUP is always reported; -1 is ignored */
    };
    while (!stop_req) {
        while (wl_display_prepare_read(dpy) != 0)
            wl_display_dispatch_pending(dpy);
        wl_display_flush(dpy);
        int pr = poll(pfd, 2, -1);
        if (pr < 0) {
            wl_display_cancel_read(dpy);
            if (errno == EINTR && stop_req) break;
            if (errno == EINTR) continue;
            break;
        }
        if ((pfd[0].revents | pfd[1].revents) & (POLLERR | POLLHUP)) {
            wl_display_cancel_read(dpy);
            break;
        }
        if (wl_display_read_events(dpy) == -1) break;
        wl_display_dispatch_pending(dpy);
    }

    zwlr_gamma_control_v1_destroy(ctrl);
    wl_display_flush(dpy);
    wl_display_disconnect(dpy);
    return 0;
}
