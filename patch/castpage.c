/* M1+ Music Settings > Network Services > Play On (docs/modules/cast.md): the page that picks where the music plays. One card: This Player (pod_row0), then the renderers the page's search found
 * (pod_row1 .. 8); a grey status line (pod_note0); Search Again (pod_row9). The search (patch/castdisc.c) is the page's own: it starts as the page opens with Wi-Fi up and on Search Again, and is cancelled
 * when the page leaves the front or goes. A 200 ms timer reads its state while the page is in front. A tap on a renderer casts to it (patch/cast.c cast_begin), This Player ends the session (cast_end).
 * The renderer being cast to stays a row (first) when a later search does not list it. Nothing runs at boot and nothing is saved.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#include "offsets.inc"
#include "stock.h"
#include "i18n.h"
#include "home.h"
#include "common.h"
#include "entries.h"
#include "cast.h"

#define PON_MS 200
#define PON_ROWS CD_MAX /* the renderer rows, pod_row1 .. 8 */
#define PON_AGAIN (PON_ROWS + 1) /* pod_row9: Search Again */

static struct {
    void *win;
    int page;
    unsigned timer;
    int want; /* a search is asked for: started at the next try (the last one, cancelled, may still be ending) */
    int busy; /* the page's search runs */
    int cut; /* a search was cancelled when the page left the front: it runs again when the page is back */
    int done; /* a search of this page ended: No speakers found when it found none */
    int nf;
    struct cast_dev found[CD_MAX]; /* the last search's renderers */
    int nd;
    struct cast_dev disp[PON_ROWS]; /* the rows shown, pod_row1 .. */
    unsigned char piece[PON_ROWS + 1];
} pon __attribute__((section(".scratch")));

static struct cast_dev pon_cur __attribute__((
    section(".scratch"))); /* the renderer this page cast to (kept while casting: the session outlives the page) */

static int pon_wifi(void) { return networkGetConnectStatus() > 0; }

/* The asked-for search started when Wi-Fi is up and the last one has ended; Wi-Fi off drops the ask. */
static void pon_try(void) {
    if (!pon.want) return;
    if (!pon_wifi())
        pon.want = 0;
    else if (cd_start())
        pon.want = 0, pon.busy = 1, pon.done = 0;
}

/* The running search ended: its renderers kept (none when it was cancelled). */
static void pon_poll(void) {
    int s, i, n;
    if (!pon.busy) return;
    s = cd_state();
    if (s == 1) return;
    pon.busy = 0;
    pon.done = 1;
    pon.nf = 0;
    if (s != 2) return;
    n = cd_count();
    for (i = 0; i < n && pon.nf < CD_MAX; i++)
        if (cd_get(i, &pon.found[pon.nf])) pon.nf++;
}

static int pon_same(const struct cast_dev *a, const struct cast_dev *b) {
    return a->control[0] && strcmp(a->control, b->control) == 0;
}

static void *pon_get(void *win, const char *fmt, int i) {
    char nm[24];
    snprintf(nm, sizeof nm, fmt, i);
    return widget_lookup(win, nm, 1);
}

/* page_refresh's part (patch/m1plus.c): the rows, the checks and the status line from the search and the session. */
void castpage_show(void *win) {
    int i, on, wifi = pon_wifi(), active = cast_active(), searching;
    char line[160];
    void *w, *note;
    pon_poll();
    pon.nd = 0;
    on = 0; /* the renderer being cast to is among the search's */
    for (i = 0; wifi && i < pon.nf; i++)
        if (pon_same(&pon.found[i], &pon_cur)) on = 1;
    if (active && pon_cur.control[0] && !on)
        memcpy(&pon.disp[pon.nd++], &pon_cur, sizeof pon_cur); /* not found again: first */
    for (i = 0; wifi && i < pon.nf && pon.nd < PON_ROWS; i++)
        memcpy(&pon.disp[pon.nd++], &pon.found[i], sizeof pon.found[i]);
    w = pon_get(win, "pod_row%d", 0);
    if (w) {
        wp_piece(w, &pon.piece[0], pon.nd ? WP_P_TOP : WP_P_SINGLE);
        wp_vis(widget_lookup(w, "pod_hair", 1), pon.nd > 0);
    }
    wp_vis(pon_get(win, "pod_check%d", 0), !active);
    for (i = 0; i < PON_ROWS; i++) {
        w = pon_get(win, "pod_row%d", i + 1);
        if (!w) continue;
        on = i < pon.nd;
        if (on) {
            void *l = pon_get(win, "pod_label%d", i + 1);
            if (l) widget_set_text_utf8(l, pon.disp[i].name);
            wp_piece(w, &pon.piece[i + 1], wp_pos(i + 1, pon.nd + 1));
            wp_vis(widget_lookup(w, "pod_hair", 1), i < pon.nd - 1);
            wp_vis(pon_get(win, "pod_check%d", i + 1), active && pon_same(&pon.disp[i], &pon_cur));
        }
        m1_show(w, on);
    }
    searching = pon.want || pon.busy;
    note = pon_get(win, "pod_note%d_t", 0);
    on = 1;
    if (!note)
        on = 0;
    else if (!wifi)
        widget_set_tr_text(note, "Wi-Fi is off");
    else if (searching)
        widget_set_tr_text(note, "Searching…");
    else if (!active && cast_status() == 2 && pon_cur.name[0]) {
        wk_subst(line, sizeof line, TR("Stopped: lost %s"), pon_cur.name);
        widget_set_text_utf8(note, line);
    } else if (pon.done && !pon.nd)
        widget_set_tr_text(note, "No speakers found");
    else
        on = 0;
    wp_vis(pon_get(win, "pod_note%d", 0), on); /* (the note is insensitive in the asset) */
    m1_show(pon_get(win, "pod_row%d", PON_AGAIN), wifi && !searching);
}

static int pon_tick(const void *timer) {
    (void)timer;
    if (!pon.win) return RET_OK;
    pon_try();
    pod_page_refresh(pon.page);
    return RET_REPEAT;
}

static void pon_stop(void) { m1_timer_stop(&pon.timer); }

/* The search ends with the page's time in front: a running or asked-for one is asked again when the page is back. */
static void pon_cancel(void) {
    if (pon.busy || pon.want) pon.cut = 1;
    pon.want = 0;
    pon.busy = 0;
    cd_cancel();
}

static int pon_on_background(void *ctx, void *e) {
    (void)e;
    if (ctx == pon.win) pon_cancel(), pon_stop();
    return RET_OK;
}

/* The page's window is up (open_page, before its first refresh): the search when Wi-Fi is up, and the timer. */
void castpage_opened(void *win, int page) {
    pon_stop();
    memset(&pon, 0, sizeof pon); /* (pon_cur stays: the session, or the name of the one that was lost) */
    pon.page = page;
    pon.want = pon_wifi();
    pon_try();
    if (!widget_on(win, EVT_WINDOW_TO_BG, pon_on_background, win))
        return; /* no timer: the page shows what it has at each refresh */
    pon.win = win;
    pon.timer = timer_add(pon_tick, (void *)0, PON_MS);
}

/* Back in front: the timer again, and the search the page's leaving cancelled. */
void castpage_front(void) {
    if (!pon.win) return;
    if (!pon.timer) pon.timer = timer_add(pon_tick, (void *)0, PON_MS);
    if (pon.cut) { /* (the refresh before this one showed the page without it) */
        pon.cut = 0, pon.want = 1;
        pon_try();
        pod_page_refresh(pon.page);
    }
}

/* The window is destroyed: the search and the timer go with it. */
void castpage_gone(void) {
    pon_cancel();
    pon_stop();
    pon.win = (void *)0;
}

/* A row of the card: 0 This Player, 1 .. a renderer shown. */
void castpage_tap(int arg) {
    if (arg == 0) {
        if (cast_active()) cast_end(0);
    } else if (arg >= 1 && arg <= pon.nd) {
        struct cast_dev *d = &pon.disp[arg - 1];
        if (!(cast_active() && pon_same(d, &pon_cur)) && cast_begin(d)) memcpy(&pon_cur, d, sizeof pon_cur);
    }
    pod_page_refresh(pon.page);
}

/* Search Again. */
void castpage_search(void) {
    pon.want = 1;
    pon_try();
    pod_page_refresh(pon.page);
}

/* The Network Services row's value: the renderer being cast to, else NULL (This Player). */
const char *castpage_target(void) { return cast_active() ? cast_name() : (const char *)0; }
