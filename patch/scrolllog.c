/* DIAGNOSTIC, not for release: a timing log of list touches, scrolling and painting, to find what makes scrolling
 * judder.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * Off unless the card holds /mnt/mmc/m1plus-scrolllog (read once, at the first DOWN on a scroll_view; the kill switch
 * also turns it off). When on, every pointer event a scroll_view sees and every change of a bound scroll_view's offset
 * (EVT_SCROLL: the drag, the coast and every programmatic scroll) is kept in a RAM ring with its CLOCK_MONOTONIC time in
 * microseconds; each offset change also records the window manager's last paint. No paint hook: the paint fields are
 * read from the window manager when the offset changes. The ring is written as text to /mnt/mmc/m1plus-scrolllog.txt
 * (appended) at the next DOWN on a list, before that DOWN is recorded, so a session should end with a tap on a list. A
 * full ring drops records until then and says how many.
 *
 * Lines: "<us> <kind> <a> <b> <c> <d>"
 *   D/M/U  pointer down/move/up: a = screen y, b = the scroll_view's yoffset, c = the scroll_view (low 16 bits),
 *          d = the event's own time (ms, low 32 bits: when the input layer read the touch)
 *   S      offset change: a = yoffset, b = virtual height, c = the scroll_view (low 16 bits), d = 0
 *   P      with every S, the window manager's last paint: a = its start (ms, the clock of d above), b = its cost (ms),
 *          c = the frame rate it computed, d = 0
 *   W      the previous flush: a = records written, b = records dropped, c = its own duration in ms, d = 0
 *   V      once per boot, the panel's mode (FBIOGET_VSCREENINFO): a = xres, b = yres, c = pixclock (ps),
 *          d = (left + right + hsync) << 16 | (upper + lower + vsync); refresh = 1e12 / pixclock / htotal / vtotal
 */
#include "offsets.inc"
#include "stock.h"
#include "home.h"
#include "shot.h"
#include "scrolllog.h"

#define I(w, off) (*(int *)((char *)(w) + (off)))

#define SL_FLAG "/mnt/mmc/m1plus-scrolllog"
#define SL_FILE "/mnt/mmc/m1plus-scrolllog.txt"
#define SL_N 2048
#define SL_BOUND 32
#define SL_VH 0x7c        /* scroll_view_t virtual_h */
#define SL_EV_TIME 0x08   /* event_t.time (u64 ms, the low word on this little-endian core) */
#define SL_WM_FPS 0xac    /* window manager paint: the frame rate it computes (trunc.w.s, sw @0x691eec) */
#define SL_WM_COST 0xb0   /* the last paint's cost in ms (now - start, sw @0x691ffc, @0x692248) */
#define SL_WM_START 0xb8  /* the last paint's start in ms (time_now_ms, sw @0x692238) */

struct sl_rec {
    unsigned us;
    int kind;
    int a, b, c, d;
};

static struct {
    int state; /* 0 not read yet, 1 on, 2 off */
    int n, dropped, last_n, last_dropped, last_ms, mode_done;
    void *bound[SL_BOUND];
    struct sl_rec ring[SL_N];
    char line[4096];
} sl __attribute__((section(".scratch")));

int sl_on __attribute__((section(".scratch")));

static unsigned sl_us(void) {
    struct {
        int sec, nsec;
    } ts;
    if (clock_gettime(1, &ts)) return 0;
    return (unsigned)ts.sec * 1000000u + (unsigned)ts.nsec / 1000u;
}

static void sl_rec(int kind, int a, int b, int c, int d) {
    struct sl_rec *r;
    if (sl.n >= SL_N) {
        sl.dropped++;
        return;
    }
    r = &sl.ring[sl.n++];
    r->us = sl_us();
    r->kind = kind;
    r->a = a;
    r->b = b;
    r->c = c;
    r->d = d;
}

static int sl_scroll(void *ctx, void *e) {
    void *wm = window_manager();
    (void)e;
    sl_rec('S', I(ctx, SC_YOFF), I(ctx, SL_VH), (int)((unsigned)ctx & 0xffff), 0);
    if (wm) sl_rec('P', I(wm, SL_WM_START), I(wm, SL_WM_COST), I(wm, SL_WM_FPS), 0);
    return RET_OK;
}

static int sl_destroy(void *ctx, void *e) {
    int i;
    (void)e;
    for (i = 0; i < SL_BOUND; i++)
        if (sl.bound[i] == ctx) sl.bound[i] = 0;
    return RET_OK;
}

static void sl_bind(void *w) {
    int i, free_slot = -1;
    for (i = 0; i < SL_BOUND; i++) {
        if (sl.bound[i] == w) return;
        if (!sl.bound[i] && free_slot < 0) free_slot = i;
    }
    if (free_slot < 0) return;
    sl.bound[free_slot] = w;
    widget_on(w, EVT_SCROLL, sl_scroll, w);
    widget_on(w, EVT_DESTROY, sl_destroy, w);
}

static int sl_mode(void) {
    unsigned v[FBV_WORDS];
    int fd, len;
    memset(v, 0, sizeof v);
    fd = open(SHOT_FB, O_RDONLY, 0);
    if (fd < 0) return 0;
    len = ioctl(fd, FBIOGET_VSCREENINFO, v);
    close(fd);
    if (len) return 0;
    /* pixclock 25, left/right/upper/lower margins 26..29, hsync 30, vsync 31 */
    return snprintf(sl.line, sizeof sl.line, "%u V %u %u %u %u\n", sl_us(), v[FBV_XRES], v[FBV_YRES], v[25],
                    (v[26] + v[27] + v[30]) << 16 | (v[28] + v[29] + v[31]));
}

static void sl_flush(void) {
    unsigned t0 = sl_us();
    int fd, i, len = 0, n = sl.n;
    if (!n) return;
    fd = open(SL_FILE, O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (fd >= 0) {
        if (!sl.mode_done) {
            sl.mode_done = 1;
            len = sl_mode();
        }
        len += snprintf(sl.line + len, sizeof sl.line - len, "%u W %d %d %d 0\n", t0, sl.last_n, sl.last_dropped,
                        sl.last_ms);
        for (i = 0; i < n; i++) {
            struct sl_rec *r = &sl.ring[i];
            char k[2];
            k[0] = (char)r->kind;
            k[1] = 0;
            if (len > (int)sizeof sl.line - 80) {
                write(fd, sl.line, len);
                len = 0;
            }
            len += snprintf(sl.line + len, sizeof sl.line - len, "%u %s %d %d %d %d\n", r->us, k, r->a, r->b, r->c,
                            r->d);
        }
        if (len) write(fd, sl.line, len);
        fsync(fd);
        close(fd);
    }
    sl.last_n = n;
    sl.last_dropped = sl.dropped;
    sl.n = sl.dropped = 0;
    sl.last_ms = (int)(sl_us() - t0) / 1000;
}

/* m1plus_scroll_event, a DOWN on a scroll_view: decide once, flush the last gesture, bind this list */
void sl_down(void *w) {
    if (!sl.state) {
        sl.state = access(SL_FLAG, F_OK) == 0 && !home_off() ? 1 : 2;
        sl_on = sl.state == 1;
    }
    if (!sl_on) return;
    sl_flush();
    sl_bind(w);
}

/* m1plus_scroll_event, any pointer event while on */
void sl_pointer(void *w, void *e, unsigned type) {
    int k = type == EVT_POINTER_DOWN ? 'D' : type == EVT_POINTER_MOVE ? 'M' : type == EVT_POINTER_UP ? 'U' : 0;
    if (k) sl_rec(k, I(e, PE_Y), I(w, SC_YOFF), (int)((unsigned)w & 0xffff), I(e, SL_EV_TIME));
}
