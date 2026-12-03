/* DIAGNOSTIC, not for release: a timing log of list touches and scrolling, to find what makes scrolling judder.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * Off unless the card holds /mnt/mmc/m1plus-scrolllog (read once, at the first DOWN on a scroll_view; the kill switch
 * also turns it off). When on, every pointer event a scroll_view sees, every change of a bound scroll_view's offset
 * (EVT_SCROLL: the drag, the fling and every programmatic scroll) and every fling decision is kept in a RAM ring with
 * its CLOCK_MONOTONIC time in microseconds. The ring is written as text to /mnt/mmc/m1plus-scrolllog.txt (appended) at
 * the next DOWN on a list, before that DOWN is recorded, so a session should end with a tap on a list. A full ring
 * drops records until then and says how many.
 *
 * Lines: "<us> <kind> <a> <b> <c>"
 *   D/M/U  pointer down/move/up: a = screen y, b = the scroll_view's yoffset, c = the scroll_view (low 16 bits)
 *   S      offset change: a = yoffset, b = virtual height, c = the scroll_view (low 16 bits)
 *   f      the UP handler's scroll_to: a = its target y, b = speed px/s, c = its duration ms
 *   F      the fling took over: a = target y, b = speed px/s, c = duration ms
 *   W      the previous flush: a = records written, b = records dropped, c = its own duration in ms
 */
#include "offsets.inc"
#include "stock.h"
#include "home.h"
#include "scrolllog.h"

#define I(w, off) (*(int *)((char *)(w) + (off)))

#define SL_FLAG "/mnt/mmc/m1plus-scrolllog"
#define SL_FILE "/mnt/mmc/m1plus-scrolllog.txt"
#define SL_N 2048
#define SL_BOUND 32

struct sl_rec {
    unsigned us;
    int kind;
    int a, b, c;
};

static struct {
    int state; /* 0 not read yet, 1 on, 2 off */
    int n, dropped, last_n, last_dropped, last_ms;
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

void sl_rec(int kind, int a, int b, int c) {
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
}

static int sl_scroll(void *ctx, void *e) {
    (void)e;
    sl_rec('S', I(ctx, SC_YOFF), I(ctx, SC_VH), (int)((unsigned)ctx & 0xffff));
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

static void sl_flush(void) {
    unsigned t0 = sl_us();
    int fd, i, len = 0, n = sl.n;
    if (!n) return;
    fd = open(SL_FILE, O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (fd >= 0) {
        len = snprintf(sl.line, sizeof sl.line, "%u W %d %d %d\n", t0, sl.last_n, sl.last_dropped, sl.last_ms);
        for (i = 0; i < n; i++) {
            struct sl_rec *r = &sl.ring[i];
            char k[2];
            k[0] = (char)r->kind;
            k[1] = 0;
            if (len > (int)sizeof sl.line - 64) {
                write(fd, sl.line, len);
                len = 0;
            }
            len += snprintf(sl.line + len, sizeof sl.line - len, "%u %s %d %d %d\n", r->us, k, r->a, r->b, r->c);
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
    if (k) sl_rec(k, I(e, PE_Y), I(w, SC_YOFF), (int)((unsigned)w & 0xffff));
}
