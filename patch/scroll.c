/* M1+ Music list gestures: a swipe never plays a song, and a touch on a coasting list stops it.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * Every stock list is list_view > scroll_view > list_item rows. The stock code (docs/modules/gestures.md)
 * has two holes. (1) A row cancels its press (and the scroll_view cancels it for every child) only when a MOVE crosses
 * the 10 px threshold. The scroll_view sees the pointer-up after its rows: a release far from the press with no MOVE
 * past the threshold in between (sparse touch samples in a quick flick) reaches the row as a click while the list
 * flings. (2) A touch on a list that is still animating its fling presses and clicks the row under the finger, and the
 * drag that follows cannot move the list until the animation ends.
 *
 * One hook, and no code of the stock app is overwritten: the on_event_before_children slot of g_scroll_view_vtable
 * (0x97a330, zero in stock), which widget_on_event_before_children (0x666c34) calls for every pointer event of a
 * scroll_view before the event goes down to its children. It runs only for touches inside a scroll_view; never at boot,
 * in paint or in the main loop. A MOVE costs two compares. No allocation, no syscall, no log: the kill switch
 * (/mnt/mmc/m1plus-off, or the flash one) is read once, at the first DOWN or UP, and the hook is a no-op for a session
 * that starts with it.
 *
 *  DOWN on a scroll_view whose scroll animator is running: the animator is destroyed and the stock end-of-animation
 *  handler runs (wa cleared, the end events), then the scroll_view takes the press itself (widget_dispatch: grab,
 *  velocity, press position) and the event is stopped, so the rows below never see this DOWN. The rest of the gesture
 *  is stock: a drag scrolls from here, a plain tap does nothing (the row was never pressed, so its UP is no click).
 *  UP after the finger moved the threshold from where it came down, without the stock MOVE path having noticed
 *  (dragged is still 0): the same EVT_POINTER_DOWN_ABORT the stock MOVE path sends, before the rows see the UP, so the
 *  row that was pressed drops its press and the release is no click.
 * The threshold is the stock one and the stock axes: slidable ones only, so a horizontal drag inside a vertical list (a
 * slider in a settings row) is left alone; a scroll_view that snaps to pages is left to stock.
 */
#include "offsets.inc"
#include "stock.h"
#include "scroll.h"
#include "home.h"
#include "scrolllog.h" /* DIAGNOSTIC */

#define B(w, off) (*(unsigned char *)((char *)(w) + (off)))
#define I(w, off) (*(int *)((char *)(w) + (off)))
#define P(w, off) (*(void **)((char *)(w) + (off)))

static int sc_state __attribute__((section(".scratch"))); /* 0 not read yet, 1 on, 2 kill switch */

static int sc_off(void) {
    if (!sc_state) sc_state = home_off() ? 2 : 1;
    return sc_state != 1;
}

__attribute__((noinline)) static int sc_down(void *w,
                                             void *e) { /* noinline: a MOVE (the common event) stays frameless */
    void *wa = P(w, SC_WA);
    if (!wa || B(w, SC_SNAP) || sc_off()) return RET_OK;
    if (I(wa, SC_AN_STATE) != SC_AN_RUNNING || P(wa, SC_AN_WIDGET) != w)
        return RET_OK; /* not a live animator of this list: stock */
    widget_animator_destroy(wa);
    stock_scroll_done(w, (void *)0);
    widget_dispatch(w, e);
    return SC_RET_STOP;
}

__attribute__((noinline)) static int sc_up(void *w, void *e) {
    unsigned ev[12];
    int dx, dy, d, i;
    if (!B(w, SC_PRESSED) || B(w, SC_DRAGGED) || B(w, SC_SNAP)) return RET_OK;
    dx = I(e, PE_X) - I(w, SC_DOWN_X);
    dy = I(e, PE_Y) - I(w, SC_DOWN_Y);
    if (dx < 0) dx = -dx;
    if (dy < 0) dy = -dy;
    d = B(w, SC_YSLIDE) ? dy : 0;
    if (B(w, SC_XSLIDE) && dx > d) d = dx;
    if (d < SC_DRAG_PX || sc_off()) return RET_OK;
    for (i = 0; i < 12; i++)
        ev[i] = ((unsigned *)e)[i]; /* the stock MOVE path's copy of the pointer event (0x30 bytes) */
    ev[0] = EVT_POINTER_ABORT;
    widget_dispatch_event_to_target_recursive(w, ev);
    return RET_OK;
}

/* DIAGNOSTIC: the timing log's path (patch/scrolllog.c), taken by every DOWN and, while the log is on, every event */
__attribute__((noinline)) static int sc_logged(void *w, void *e, unsigned type) {
    if (type == EVT_POINTER_DOWN) sl_down(w);
    if (sl_on) sl_pointer(w, e, type);
    if (type == EVT_POINTER_DOWN) return sc_down(w, e);
    if (type == EVT_POINTER_UP) return sc_up(w, e);
    return RET_OK;
}

/* g_scroll_view_vtable.on_event_before_children (tools/pod.py patch_scroll): widget_on_event_before_children passes the
 * widget and the event, both non-null. Anything but a pointer DOWN or UP is stock. */
int m1plus_scroll_event(void *w, void *e) {
    unsigned type = *(unsigned *)e & 0xffff;
    if (sl_on || type == EVT_POINTER_DOWN) return sc_logged(w, e, type); /* DIAGNOSTIC */
    if (type == EVT_POINTER_UP) return sc_up(w, e);
    return RET_OK;
}

/* The fling. The scroll_view's UP handler (0x6108d0) calls scroll_view_scroll_to(w, 0xa4, 0xa8, 200) when a gesture of
 * under 200 ms ends: the target is 2 v px past the offset (v the tracker's smoothed speed, px/s), reached in 200 ms on a
 * sin-out curve, so the list leaves the finger about 16 times faster than it moved, then stops dead. A gesture of 200 ms
 * or more gets no momentum. That call is redirected here (jal m1plus_fling, same arguments). For a vertical, non-snapping
 * list that the finger dragged at least SC_DRAG_PX, released at FL_V_MIN or faster, the list instead coasts on from the
 * finger's speed and slows at FL_DECEL: D = v T / 2 over T = |v| / FL_DECEL (FL_T_MIN..FL_T_MAX), stopped at the list's
 * ends, on quad-out (start speed 2 D / T = |v|). A list pulled past an end springs back as stock. The stock call still makes and starts the animator (its events, its end
 * handler, a running one retargeted); only its duration and easing are then rewritten, which every frame reads afresh.
 * Anything else is the stock call with the stock arguments. */
int m1plus_fling(void *w, int x, int y, int dur) {
    int v, a, t, d, y0, max, tgt, ret;
    float f;
    void *wa;
    if (sl_on) sl_rec('f', y, (int)*(float *)((char *)w + SC_VEL_VY), dur); /* DIAGNOSTIC */
    if (P(w, SC_WA) || !B(w, SC_YSLIDE) || B(w, SC_XSLIDE) || B(w, SC_SNAP)) return scroll_view_scroll_to(w, x, y, dur);
    f = *(float *)((char *)w + SC_VEL_VY);
    v = (int)(f < 0 ? f - 0.5f : f + 0.5f); /* to the nearest px/s */
    a = v < 0 ? -v : v;
    d = (int)*(float *)((char *)w + SC_VEL_Y) - I(w, SC_DOWN_Y);
    if (d < 0) d = -d;
    if (a < FL_V_MIN || d < SC_DRAG_PX || sc_off()) return scroll_view_scroll_to(w, x, y, dur);
    t = (a * 1000 + FL_DECEL / 2) / FL_DECEL;
    if (t < FL_T_MIN) t = FL_T_MIN;
    if (t > FL_T_MAX) t = FL_T_MAX;
    y0 = I(w, SC_YOFF);
    max = I(w, SC_VH) - I(w, W_H);
    if (max < 0) max = 0;
    if (y0 < 0 || y0 > max) return scroll_view_scroll_to(w, x, y, dur); /* pulled past an end: stock springs it back */
    tgt = y0 - v * t / 2000;
    if (tgt < 0) tgt = 0;
    if (tgt > max) tgt = max;
    d = tgt - y0;
    if (d < 0) d = -d;
    if (!d) return scroll_view_scroll_to(w, x, y, dur);
    if (d < a * t / 2000) { /* cut short by an end: the same start speed, over the shorter distance */
        t = 2000 * d / a;
        if (t < FL_EDGE_T_MIN) t = FL_EDGE_T_MIN;
    }
    if (sl_on) sl_rec('F', tgt, v, t); /* DIAGNOSTIC */
    x = I(w, SC_XOFF);
    I(w, SC_TARGET_X) = x;
    I(w, SC_TARGET_Y) = tgt;
    ret = scroll_view_scroll_to(w, x, tgt, t);
    wa = P(w, SC_WA);
    if (wa && P(wa, SC_AN_WIDGET) == w && I(wa, SC_AN_STATE) == SC_AN_RUNNING) {
        I(wa, SC_AN_DUR) = t;
        P(wa, SC_AN_EASING) = easing_get(FL_EASE_QUAD_OUT);
    }
    return ret;
}
