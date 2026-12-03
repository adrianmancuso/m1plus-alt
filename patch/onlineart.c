/* Find Cover: our page over Now Playing (docs/modules/onlineart.md).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * Opened from the More sheet's page 2 (patch/playmore.c): the playing track's album (else its title) is looked up online by ONE worker thread (patch/pcnet.c "Find Cover": the iTunes Search
 * API, then Deezer, the thumbnails one by one). The page never calls into the network: it asks pn_art / pn_art_fetch / pn_art_pick (UI thread: the guards, then the thread) and
 * afterwards only READS the status record from its own 250 ms timer, so AWTK is not touched from the thread.
 *
 * ui/m1plus_onlineart.bin is the Search page's frame: the stock navbar, a header (the album's or the artist's name), the line, and the list (list_view > scroll_view holding ONE content view, oa_view,
 * that this file paints: the cover thumbnails). The window has two modes:
 *   0  the grid;
 *   1  a cover's confirmation (a tap on a thumbnail): the larger picture (downloaded by pn_art_fetch, decoded to OA_DC_SIDE px), the album, the artist, the source and the pill; nothing is written until
 *      the pill (pn_art_pick); then back to the grid with that thumbnail marked current.
 * Back (btn_return) leaves mode 1 for 0 and, from 0, the page; hidden widgets are visible=false and sensitive=false.
 *
 * Content coordinates (the view is 320 wide): three 88 px thumbnails a row (x 16, 12 px apart) from y 8, the row pitch 98.
 */
#include "offsets.inc"
#include "stock.h"
#include "covercache.h"
#include "common.h"
#include "grid.h"
#include "home.h"
#include "i18n.h"
#include "podcasts.h"
#include "pcjson.h"
#include "pcnet.h"
#include "search.h"
#include "sbapi.h"
#include "entries.h"
#include "artistphoto.h"

#define OA_TILE 88
#define OA_GAP 12
#define OA_X0 16
#define OA_Y0 8
#define OA_PITCH 98 /* row to row */
#define OA_COLS 3
#define OA_BOTTOM 12 /* air under the last row */
#define OA_FRAME_RGB 0xffffffffu /* the current cover's frame */
#define OA_TICK_MS 250
#define OA_PATH 400
#define OA_DC_SIDE 240 /* the confirmation's cover (oa_dc_art, container x 40 y 8) */
#define OA_DC_R 8
/* The empty / failed state's block (tools/pod_ui.py OA_ES_*: the same numbers), window y: the glyph, the title (oa_status), the explanation (two lines) and the Try Again pill, centred on OA_ES_CENTRE as a whole */
#define OA_ES_CENTRE 260
#define OA_ES_ICON 40
#define OA_ES_ICON_GAP 14
#define OA_ES_TITLE_H 26
#define OA_ES_TITLE_GAP 4
#define OA_ES_TEXT_H 40
#define OA_ES_PILL_GAP 18
#define OA_ES_PILL_H 36
#define OA_ES_PILL_W 168
#define OA_ES_TEXT_W 260

static struct {
    void *win, *sep, *list, *sv, *view, *l_status, *l_hint, *l_head, *dc, *dc_art, *l_name, *l_artist, *l_source, *pill,
        *es_icon, *es_text, *retry;
    unsigned timer, gen;
    grid_t g, gd; /* thumbnails; the confirmation's cover */
    char artist[256], album[256], title[256]; /* (the worker's copies are cut on a character boundary) */
    char dir[OA_PATH];
    int mode, off; /* 0 the grid, 1 a cover; the grid's scroll offset while a cover is up */
    int want; /* the lookup has not started: a download is being paused, or another job ends */
    int loaded; /* thumbnails turned into tiles so far */
    int pend; /* a tapped cover waiting for the worker to end (its larger picture, or the save): its index, -1 none */
    int di; /* the confirmation's cover */
    int fetching, fpend; /* the larger picture is downloading; it waits for the worker to end */
    int ready; /* the confirmation's picture is decoded */
    int saving, picked; /* the pick runs; the current cover (index, -1 none) */
    int hint_code; /* the fetch's or the pick's failure (PN_*), 0 none */
    int replace; /* the album already has a picked cover */
    int ar; /* Find Artist Photo (onlineart_open_artist): the artist's photos in the covers' place, the artist's name the header */
    unsigned akey; /* that artist's key (ap_key) */
    int fail; /* the lookup could not start: its PN_* */
    int down, down_x, down_y;
    int drop; /* the larger picture is to be removed once no worker runs */
} oa __attribute__((section(".scratch")));

static const char *oa_word(int code) {
    switch (code) {
    case PN_NOWIFI:
        return TR("No Wi-Fi");
    case PN_NOCLOCK:
        return TR("Set the date first");
    case PN_NOCERT:
        return TR("Certificates missing");
    case PN_CERT:
        return TR("Certificate problem");
    case PN_HTTP:
    case PN_GONE:
    case PN_NOTFEED:
        return TR("Server error");
    case PN_STORAGE:
        return TR("Storage unavailable");
    case PN_MEM:
        return TR("Not enough memory");
    default:
        return TR("Can't connect");
    }
}

static int oa_off(void) { return oa.sv ? I(oa.sv, SC_YOFF) : 0; }
static void oa_redraw(void) { widget_invalidate_force(oa.sv, (void *)0); }

/* The tile of cover i, made on first use. */
static grid_tile_t *oa_tile(int i) {
    int fresh;
    grid_tile_t *t = grid_tile(&oa.g, i, 0, PN_ART_MAX - 1, &fresh);
    if (fresh) grid_set(t, "", "", 0);
    return t;
}

/* One thumbnail per tick: the file the worker wrote, decoded into its tile (a failed one is the placeholder). */
static void oa_load_one(void) {
    char path[120], url[130];
    int n = pn_art_count(), i = oa.loaded, st;
    if (pn_art_state() == PN_A_COVERS || i >= n || i >= PN_ART_MAX) return;
    if (grid_moving(oa.sv)) return; /* nothing is decoded while the list moves; the next tick asks again */
    st = pn_art_thumb_state(i);
    if (st == 0 && pn_job_busy()) return; /* the worker has not come to it yet */
    if (st == 1 && pn_art_thumb(i, path, sizeof path)) {
        snprintf(url, sizeof url, "file://%s", path);
        grid_art_url(&oa.g, oa_tile(i), url);
    } else
        grid_art_url(&oa.g, oa_tile(i), (const char *)0); /* it could not be had: the placeholder */
    ++oa.loaded;
    oa_redraw();
}

/* ---------------------------------------------------------------------------
 * The lookup's state on the page
 */
static int oa_covers_ready(void) {
    return !oa.fail && !oa.want && pn_art_state() != PN_A_COVERS && pn_art_state() != PN_A_IDLE &&
           pn_art_code() == PN_OK;
}

/* What the empty list says: a glyph (an image of the theme, "" for none), a title, an explanation under it and whether the Try Again pill is offered. */
typedef struct {
    const char *glyph, *title, *text;
    int retry;
} oa_es_t;

/* A lookup that failed (a PN_* code). Every failure that another try can cure offers the pill. */
static void oa_es_fail(oa_es_t *s, int code) {
    s->retry = 1;
    switch (code) {
    case PN_OVERLOAD:
        s->glyph = "pod_es_timer";
        s->title = oa.ar ? TR("Photo Service Busy") : TR("Cover Service Busy");
        s->text = oa.ar ? TR("The photo service is busy. Try again in a moment.")
                        : TR("iTunes and Deezer are busy. Try again in a moment.");
        break;
    case PN_NOWIFI:
        s->glyph = "pod_es_wifi", s->title = TR("No Wi-Fi"), s->text = TR("Turn on Wi-Fi to search online.");
        break;
    case PN_NOCLOCK:
        s->glyph = "pod_es_calendar", s->title = TR("Set the date first"),
        s->text = TR("Secure connections need the right date.");
        break;
    case PN_NOCERT:
        s->glyph = "pod_es_lock", s->title = TR("Certificates missing"),
        s->text = TR("This device has no certificate bundle."), s->retry = 0;
        break;
    case PN_CERT:
        s->glyph = "pod_es_lock", s->title = TR("Certificate problem"),
        s->text = TR("The server's certificate was not accepted.");
        break;
    case PN_HTTP:
    case PN_GONE:
    case PN_NOTFEED:
        s->glyph = "pod_es_info", s->title = TR("Server error"),
        s->text = TR("The server could not answer. Try again later.");
        break;
    case PN_STORAGE:
        s->glyph = "pod_es_card", s->title = TR("Storage unavailable"), s->text = TR("The SD card could not be used.");
        break;
    case PN_MEM:
        s->glyph = "pod_es_drive", s->title = TR("Not enough memory"),
        s->text = TR("There is not enough memory to search.");
        break;
    default:
        s->glyph = "pod_es_plug", s->title = TR("Can't connect"), s->text = TR("Check your Wi-Fi connection.");
        break;
    }
}

/* The state over the empty list; 0 when the grid has content (or nothing to say). */
static int oa_es_state(oa_es_t *s) {
    int astate = pn_art_state(), code = pn_art_code();
    s->glyph = s->title = s->text = "";
    s->retry = 0;
    if (oa.fail) {
        oa_es_fail(s, oa.fail);
        return 1;
    }
    if (oa.want || astate == PN_A_COVERS || astate == PN_A_IDLE) {
        s->title = TR("Searching…");
        return 1;
    }
    if (code == PN_CANCELLED) return 0;
    if (code != PN_OK) {
        oa_es_fail(s, code);
        return 1;
    }
    if (pn_art_count() > 0) return 0;
    s->glyph = "pod_es_image", s->title = oa.ar ? TR("No Photos Found") : TR("No Covers Found"),
    s->text = oa.ar ? TR("No photos online for this artist.") : TR("Nothing on iTunes or Deezer for this album.");
    return 1;
}

static void oa_vis(void *w, int on) {
    if (w) widget_set_visible(w, on, 0);
}

/* The block on the page: the parts it has, stacked and centred on OA_ES_CENTRE (the pill is the only one that takes touches). s NULL: nothing. */
static void oa_es_apply(const oa_es_t *s) {
    int g = s && s->glyph[0], t = s && s->text[0], p = s && s->retry, y;
    if (!s) {
        oa_vis(oa.l_status, 0);
        oa_vis(oa.es_icon, 0);
        oa_vis(oa.es_text, 0);
        m1_show(oa.retry, 0);
        return;
    }
    y = OA_ES_CENTRE - ((g ? OA_ES_ICON + OA_ES_ICON_GAP : 0) + OA_ES_TITLE_H +
                        (t ? OA_ES_TITLE_GAP + OA_ES_TEXT_H : 0) + (p ? OA_ES_PILL_GAP + OA_ES_PILL_H : 0)) /
                           2;
    if (g) {
        image_base_set_image(oa.es_icon, s->glyph);
        widget_move(oa.es_icon, (320 - OA_ES_ICON) / 2, y);
        y += OA_ES_ICON + OA_ES_ICON_GAP;
    }
    widget_set_text_utf8(oa.l_status, s->title);
    widget_move(oa.l_status, 16, y);
    y += OA_ES_TITLE_H;
    if (t) {
        y += OA_ES_TITLE_GAP;
        widget_set_text_utf8(oa.es_text, s->text);
        widget_move(oa.es_text, (320 - OA_ES_TEXT_W) / 2, y);
        y += OA_ES_TEXT_H;
    }
    if (p) {
        widget_set_text_utf8(oa.retry, TR("Try Again"));
        widget_move(oa.retry, (320 - OA_ES_PILL_W) / 2, y + OA_ES_PILL_GAP);
    }
    oa_vis(oa.es_icon, g);
    oa_vis(oa.l_status, 1);
    oa_vis(oa.es_text, t);
    m1_show(oa.retry, p);
}

/* The content view's height for what it shows, the list told so, the offset kept inside. */
static void oa_resize(void) {
    int off = oa_off(), rows = oa_covers_ready() ? (pn_art_count() + OA_COLS - 1) / OA_COLS : 0;
    int h = OA_Y0 + rows * OA_PITCH + OA_BOTTOM;
    if (h < SE_LIST_H) h = SE_LIST_H;
    widget_resize(oa.view, 320, h);
    widget_set_prop_int(oa.sv, "virtual_h", h);
    if (off > h - SE_LIST_H) widget_set_prop_int(oa.sv, "yoffset", h - SE_LIST_H);
}

/* The widgets of the mode. */
static void oa_modes(void) {
    int m = oa.mode;
    m1_show(oa.l_head, m == 0);
    m1_show(oa.sep, m == 0);
    m1_show(oa.list, m == 0);
    m1_show(oa.dc, m == 1);
    if (m != 0) oa_es_apply((const oa_es_t *)0);
}

/* Everything the worker's record says, put on the page's labels and pills. */
static void oa_sync(void) {
    if (oa.mode == 0) {
        oa_es_t es;
        oa_es_apply(oa_es_state(&es) ? &es : (const oa_es_t *)0);
        oa_resize();
    } else {
        const char *hint = oa.saving || (oa.pend >= 0 && oa.ready) ? "" : oa.hint_code ? oa_word(oa.hint_code) : "";
        int on = oa.ready;
        widget_set_text_utf8(oa.l_hint, hint);
        m1_show(oa.l_hint, *hint != 0);
        widget_set_text_utf8(oa.pill, oa.saving || oa.pend >= 0 ? TR("Saving…")
                                      : oa.ar      ? (oa.replace ? TR("Replace Photo") : TR("Use This Photo"))
                                      : oa.replace ? TR("Replace Cover")
                                                   : TR("Use This Cover"));
        m1_show(oa.pill, on);
    }
    oa_redraw();
}

/* The lookup, once no other job (a refresh, a search) is running; a Podcasts download goes on beside it. */
static void oa_start(void) {
    int rc;
    if (!oa.want) return;
    if (pn_busy() || pn_job_busy()) return;
    rc = oa.ar ? pn_artist(oa.artist) : pn_art(oa.artist, oa.album, oa.title);
    if (rc == PN_BUSY) return;
    oa.want = 0;
    oa.fail = rc, oa.loaded = 0;
    oa.gen = pn_art_gen() - 1;
}

/* The Try Again pill: the lookup again, when the job slot is free (a tick starts it otherwise). */
static int oa_on_retry(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (oa.mode != 0 || oa.want) return RET_OK;
    oa.want = 1;
    oa.fail = 0;
    oa_start();
    oa_sync();
    return RET_OK;
}

/* The key(s) the album's cover cache is under: the playing track's own, and the library's Albums row of that name when its (the compilation's representative artist's) key differs. */
static void oa_keys(unsigned *k0, unsigned *k1) {
    void *rec = cc_playing(), *list;
    int row;
    *k0 = rec ? cc_album_key(rec) : 0;
    *k1 = 0;
    if (!rec) return;
    row = cc_find_album(oa.album);
    list = *(void **)PDEQ_SHOWLIST;
    if (row >= 0 && list) {
        unsigned k = cc_album_key(deque_at(list, (unsigned)row));
        if (k != *k0) *k1 = k;
    }
}

/* Whether the album's cover is one the user picked (the .pick marker beside its cache file). */
static int oa_has_pick(void) {
    unsigned k[2];
    char p[80];
    int i;
    oa_keys(&k[0], &k[1]);
    for (i = 0; i < 2; ++i)
        if (k[i]) {
            cc_path(p, sizeof p, k[i], ".pick");
            if (!access(p, F_OK)) return 1;
        }
    return 0;
}

/* ---------------------------------------------------------------------------
 * The cover's confirmation (mode 1)
 */
static grid_tile_t *oa_dtile(void) {
    int fresh;
    return grid_tile(&oa.gd, 0, 0, 0, &fresh);
}

/* Ask for the larger picture, or wait for the worker (the lookup may still be on its thumbnails) to end. */
static void oa_fetch_start(void) {
    int rc;
    if (pn_job_busy() || pn_busy()) {
        oa.fpend = 1;
        return;
    }
    rc = pn_art_fetch(oa.di);
    if (rc == PN_BUSY) {
        oa.fpend = 1;
        return;
    }
    oa.fpend = 0;
    if (rc) {
        oa.hint_code = rc;
        return;
    }
    oa.fetching = 1;
}

/* The larger picture is there: decoded to the confirmation's size, off the worker's file. */
static void oa_dc_decode(void) {
    char path[120], url[130];
    grid_tile_t *t = oa_dtile();
    if (!pn_art_full_path(oa.di, path, sizeof path)) {
        oa.hint_code = PN_NOTFEED;
        return;
    }
    snprintf(url, sizeof url, "file://%s", path);
    grid_free_art(t);
    grid_art_url(&oa.gd, t, url);
    if (t->art != 1) {
        oa.hint_code = PN_NOTFEED; /* (the picture did not decode) */
        return;
    }
    oa.ready = 1;
    widget_invalidate_force(oa.dc_art, (void *)0);
}

static void oa_cover_open(int i) {
    const char *name = pn_art_name(i), *artist = pn_art_artist(i);
    oa.off = oa_off();
    oa.mode = 1, oa.di = i;
    oa.ready = oa.saving = oa.fetching = oa.fpend = 0;
    oa.pend = -1;
    oa.hint_code = 0;
    oa.replace = oa.ar ? ap_picked(oa.akey) : oa_has_pick();
    widget_set_text_utf8(oa.l_name, name);
    widget_set_text_utf8(oa.l_artist, artist);
    if (pn_art_source(i) == PN_SRC_NETEASE)
        widget_set_tr_text(oa.l_source, "NetEase");
    else
        widget_set_text_utf8(oa.l_source, pn_art_source(i) == PN_SRC_DEEZER ? "Deezer" : "iTunes");
    m1_show(oa.pill, 0);
    m1_show(oa.l_hint, 0);
    grid_drop(&oa.gd);
    grid_placeholder(&oa.gd);
    oa_dtile()->art = 2;
    oa_modes();
    oa_fetch_start();
    oa_sync();
}

/* The pill: the picture the confirmation shows becomes the album's cover. */
static void oa_pick_start(void) {
    unsigned k0, k1;
    int rc;
    if (oa.ar)
        rc = pn_artist_pick(oa.di, oa.akey);
    else {
        oa_keys(&k0, &k1);
        rc = pn_art_pick(oa.di, oa.dir[0] ? oa.dir : (const char *)0, k0, k1);
    }
    if (rc == PN_BUSY) {
        oa.pend = oa.di;
        return;
    }
    oa.pend = -1;
    oa.hint_code = rc;
    if (rc) return;
    oa.saving = 1;
}

/* Back to the grid: the confirmation's memory freed, the grid's scroll position back. */
static void oa_leave(void) {
    if (oa.mode == 0) return;
    oa.mode = 0;
    if (oa.fetching || oa.saving) pn_cancel(PN_K_ART); /* (it ends by itself) */
    oa.fetching = oa.fpend = oa.saving = oa.ready = 0;
    oa.pend = -1;
    oa.hint_code = 0;
    grid_drop(&oa.gd);
    oa.drop = 1;
    oa_modes();
    oa_sync();
    widget_set_prop_int(oa.sv, "yoffset", oa.off);
}

static int oa_on_back(void *ctx, void *e) {
    if (oa.mode) {
        oa_leave();
        return RET_OK;
    }
    return m1_on_back(ctx, e);
}

/* ---------------------------------------------------------------------------
 * The tick
 */
static int oa_tick(const void *timer) {
    int changed = 0;
    (void)timer;
    if (!oa.win) return RET_OK; /* (the destroy handler removes the timer: this only ends a stray one) */
    if (oa.want) {
        oa_start();
        changed = 1;
    }
    if (oa.mode == 1 && oa.fpend) {
        oa_fetch_start();
        changed = 1;
    }
    if (oa.mode == 1 && oa.pend >= 0) {
        oa_pick_start();
        changed = 1;
    }
    if (oa.mode == 1 && oa.fetching && pn_pick_state() == 2) {
        oa.fetching = 0;
        if (pn_pick_code() == PN_OK)
            oa_dc_decode();
        else
            oa.hint_code = pn_pick_code();
        changed = 1;
    }
    if (oa.mode == 1 && oa.saving && pn_pick_state() == 2) {
        oa.saving = 0;
        if (pn_pick_code() == PN_OK) {
            oa.picked = oa.di;
            oa_leave();
            changed = 1;
        } else {
            oa.hint_code = pn_pick_code();
            changed = 1;
        }
    }
    if (oa.drop && !pn_job_busy()) {
        pn_art_full_drop();
        oa.drop = 0;
    }
    if (oa.gen != pn_art_gen()) {
        oa.gen = pn_art_gen();
        changed = 1;
    }
    if (oa.loaded < pn_art_count() && !oa.want) oa_load_one();
    if (changed) oa_sync();
    return RET_REPEAT;
}

/* ---------------------------------------------------------------------------
 * Paint and touch of the list
 */
static void oa_cell(int i, int *x, int *y) {
    *x = OA_X0 + (i % OA_COLS) * (OA_TILE + OA_GAP);
    *y = OA_Y0 + (i / OA_COLS) * OA_PITCH;
}

/* The cover under the view point (x, y) (content coordinates), else -1. */
static int oa_at(int x, int y) {
    int i, n = pn_art_count();
    if (n > PN_ART_MAX) n = PN_ART_MAX;
    for (i = 0; i < n; ++i) {
        int cx, cy;
        oa_cell(i, &cx, &cy);
        if (x >= cx && x < cx + OA_TILE && y >= cy && y < cy + OA_TILE) return i;
    }
    return -1;
}

static void oa_paint_covers(void *canvas, int off) {
    int i, n = pn_art_count();
    if (!oa_covers_ready()) return;
    if (n > PN_ART_MAX) n = PN_ART_MAX;
    for (i = 0; i < n; ++i) {
        int x, y;
        oa_cell(i, &x, &y);
        y -= off;
        if (y + OA_TILE <= 0 || y >= SE_LIST_H) continue;
        grid_blit(canvas, &oa.g, oa_tile(i), x, y, SE_LIST_H);
        if (i == oa.picked && y >= 3 && y + OA_TILE + 3 <= SE_LIST_H) {
            canvas_set_fill_color(canvas, OA_FRAME_RGB);
            canvas_fill_rect(canvas, x - 3, y - 3, OA_TILE + 6, 2);
            canvas_fill_rect(canvas, x - 3, y + OA_TILE + 1, OA_TILE + 6, 2);
            canvas_fill_rect(canvas, x - 3, y - 1, 2, OA_TILE + 2);
            canvas_fill_rect(canvas, x + OA_TILE + 1, y - 1, 2, OA_TILE + 2);
        }
    }
}

/* The content view's EVT_AFTER_PAINT, in the list's coordinates (the Search page's: the scroll offset taken off the canvas). */
static int oa_on_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int off = oa_off();
    (void)ctx;
    if (!canvas || !oa.win || oa.mode == 1) return RET_OK;
    I(canvas, CANVAS_OY) += off;
    oa_paint_covers(canvas, off);
    I(canvas, CANVAS_OY) -= off;
    return RET_OK;
}

/* The confirmation's cover, in its own view's coordinates. */
static int oa_on_dc_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    (void)ctx;
    if (!canvas || !oa.win || oa.mode != 1 || !oa.gd.tiles) return RET_OK;
    grid_blit(canvas, &oa.gd, oa_dtile(), 0, 0, 0);
    return RET_OK;
}

static void oa_local(void *e, int *x, int *y) {
    int pt[2];
    pt[0] = I(e, PE_X), pt[1] = I(e, PE_Y);
    widget_to_local(oa.view, pt);
    *x = pt[0], *y = pt[1];
}

static int oa_on_down(void *ctx, void *e) {
    (void)ctx;
    oa.down = -1;
    if (!e || !oa.view || oa.mode) return RET_OK;
    oa_local(e, &oa.down_x, &oa.down_y);
    oa.down = oa_at(oa.down_x, oa.down_y);
    return RET_OK;
}

static int oa_on_up(void *ctx, void *e) {
    int x, y, a = oa.down;
    (void)ctx;
    oa.down = -1;
    if (a < 0 || !e || !oa.view || oa.mode) return RET_OK;
    oa_local(e, &x, &y);
    if (m1_abs(x - oa.down_x) >= SC_DRAG_PX || m1_abs(y - oa.down_y) >= SC_DRAG_PX || oa_at(x, y) != a) return RET_OK;
    if (oa.fail || oa.want) return RET_OK;
    oa_cover_open(a);
    return RET_OK;
}

/* The scroll_view took the gesture as a drag: the tap is gone. */
static int oa_on_abort(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    oa.down = -1;
    return RET_OK;
}

static int oa_on_use(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (oa.mode != 1 || !oa.ready || oa.saving || oa.pend >= 0) return RET_OK;
    oa.hint_code = 0;
    oa_pick_start();
    oa_sync();
    return RET_OK;
}

static int oa_on_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx != oa.win) return RET_OK; /* an earlier window's end leaves a newer page alone */
    m1_timer_stop(&oa.timer);
    if (pn_job_busy())
        pn_cancel(PN_K_ART); /* the worker ends by itself; its scratch files are removed by the next lookup */
    else
        pn_art_clean();
    grid_free(&oa.g);
    grid_free(&oa.gd);
    memset(&oa, 0, sizeof oa);
    return RET_OK;
}

/* The playing track's fields: artist, album, title and the folder (for the folder picture). */
static int oa_track(void) {
    void *rec = cc_playing();
    const char *path, *slash;
    unsigned n = 0, k;
    if (!rec) return 0;
    if (sba_rec_track(I(rec, REC_ID))[0])
        return 0; /* a server track: its path is a stream address (with the login) or a download, and its album key is the library's, which a picked cover would overwrite */
    path = cc_str(rec, REC_PATH);
    if (!*path) return 0;
    while (path[n] && n + 1 < OA_PATH) ++n;
    if (path[n]) return 0; /* a path that does not fit */
    slash = path;
    for (k = 0; path[k]; ++k)
        if (path[k] == '/') slash = path + k;
    k = (unsigned)(slash - path);
    if (*slash == '/' && k > 0 && k < n) { /* the folder: nothing of the card's root is made a folder picture */
        memcpy(oa.dir, path, k);
        oa.dir[k] = 0;
        if (!strcmp(oa.dir, "/mnt/mmc")) oa.dir[0] = 0;
    } else
        oa.dir[0] = 0;
    snprintf(oa.artist, sizeof oa.artist, "%s", cc_str(rec, REC_ARTIST));
    snprintf(oa.album, sizeof oa.album, "%s", cc_str(rec, REC_ALBUM));
    snprintf(oa.title, sizeof oa.title, "%s", cc_str(rec, REC_TITLE));
    if (!oa.title[0]) snprintf(oa.title, sizeof oa.title, "%s", cc_str(rec, REC_NAME));
    return 1;
}

/* The page for what oa holds (the playing track's fields, or oa.ar and the artist). 0 once it is up; -1 when it could not open (nothing is left of it). */
static int oa_open(void) {
    oa.win = window_open("m1plus_onlineart");
    if (!oa.win) {
        memset(&oa, 0, sizeof oa);
        return -1;
    }
    widget_on(oa.win, EVT_DESTROY, oa_on_destroy, oa.win);
    m1_bind(oa.win, "btn_return", oa_on_back, (void *)0);
    m1_bind(oa.win, "btn_backtoplayer", m1_on_player, (void *)0);
    oa.sep = widget_lookup(oa.win, "oa_sep", 1);
    oa.list = widget_lookup(oa.win, "oa_listview", 1);
    oa.sv = widget_lookup(oa.win, "oa_scrollview", 1);
    oa.view = widget_lookup(oa.win, "oa_view", 1);
    oa.l_status = widget_lookup(oa.win, "oa_status", 1);
    oa.es_icon = widget_lookup(oa.win, "oa_es_icon", 1);
    oa.es_text = widget_lookup(oa.win, "oa_es_text", 1);
    oa.l_hint = widget_lookup(oa.win, "oa_hint", 1);
    oa.l_head = widget_lookup(oa.win, "oa_dh_title", 1);
    oa.dc = widget_lookup(oa.win, "oa_dc", 1);
    oa.dc_art = widget_lookup(oa.win, "oa_dc_art", 1);
    oa.l_name = widget_lookup(oa.win, "oa_dc_name", 1);
    oa.l_artist = widget_lookup(oa.win, "oa_dc_artist", 1);
    oa.l_source = widget_lookup(oa.win, "oa_dc_source", 1);
    oa.pill = m1_bind(oa.win, "oa_save", oa_on_use, (void *)0);
    oa.retry = m1_bind(oa.win, "oa_es_retry", oa_on_retry, (void *)0);
    if (!oa.sep || !oa.list || !oa.sv || !oa.view || !oa.l_status || !oa.l_hint || !oa.l_head || !oa.dc || !oa.dc_art ||
        !oa.l_name || !oa.l_artist || !oa.l_source || !oa.pill || !oa.es_icon || !oa.es_text || !oa.retry ||
        !grid_init(&oa.g, oa.win, PN_ART_MAX, OA_TILE, 8) || !grid_init(&oa.gd, oa.win, 1, OA_DC_SIDE, OA_DC_R)) {
        navigator_back(); /* an asset that is not ours, or no memory: the destroy handler frees what exists */
        return -1;
    }
    grid_placeholder(&oa.g);
    label_set_line_wrap(oa.es_text, 1);
    widget_set_prop_bool(oa.es_text, "word_wrap", 1); /* (break at spaces) */
    oa.down = -1, oa.pend = -1, oa.picked = -1;
    oa.want = 1;
    if (oa.ar) { /* the artist's name is the header; the navbar says what the page finds */
        void *title = widget_lookup(oa.win, "label_title", 1);
        if (title) widget_set_text_utf8(title, TR("Artist Photo"));
        widget_set_text_utf8(oa.l_head, oa.artist);
        oa.g.person = oa.gd.person = 1;
    } else
        widget_set_text_utf8(oa.l_head, oa.album[0] ? oa.album : oa.title); /* what the covers are looked up for */
    widget_on(oa.view, EVT_POINTER_DOWN, oa_on_down, (void *)0);
    widget_on(oa.view, EVT_POINTER_UP, oa_on_up, (void *)0);
    widget_on(oa.view, EVT_POINTER_ABORT, oa_on_abort, (void *)0);
    widget_on(oa.view, EVT_AFTER_PAINT, oa_on_paint, (void *)0);
    widget_on(oa.dc_art, EVT_AFTER_PAINT, oa_on_dc_paint, (void *)0);
    m1_show(oa.l_hint, 0);
    m1_show(oa.pill, 0);
    oa_modes();
    oa_sync();
    oa.timer = timer_add(oa_tick, (void *)0, OA_TICK_MS);
    if (!oa.timer) {
        navigator_back();
        return -1;
    }
    oa_start();
    oa_sync();
    return 0;
}

/* Open: the More sheet's Find Cover row. 0 once the page is up (or already open); -1 when it could not open. */
int onlineart_open(void) {
    if (oa.win) return 0;
    memset(&oa, 0, sizeof oa);
    if (!oa_track()) {
        memset(&oa, 0, sizeof oa);
        return -1;
    }
    return oa_open();
}

/* Open for an artist of the library (the artist page's "..." card, Find Artist Photo): the photos Deezer has under that name; the one picked becomes the artist's photo (patch/artistphoto.c ap_pick). 0 once the
 * page is up (or already open); -1 when it could not open or the name has no key (blank). */
int onlineart_open_artist(const char *name) {
    unsigned key = ap_key(name);
    if (oa.win) return 0;
    memset(&oa, 0, sizeof oa);
    if (!key) return -1;
    oa.ar = 1, oa.akey = key;
    snprintf(oa.artist, sizeof oa.artist, "%s", name);
    return oa_open();
}
