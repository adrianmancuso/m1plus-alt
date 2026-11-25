/* M1+ Music Favourite Albums (docs/modules/favalbums.md): the star of an album page (patch/albumpage.c), the Albums page's Show filter
 * (patch/albums.c) and a shelf of the favourites' covers on Home under Recently Played.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * No stock function is hooked. The list is FAVALB_FILE, one album a line, the newest first, at most FA_MAX:
 *     <album>\t<artist>\n
 * An album is its title, ASCII case aside: the stock album list (getAllAlbum: "group by album COLLATE NOCASE") has one row per title, so a
 * title names the same album after a rescan. The artist is the library row's (its cover key, cc_key_of). Each name is at most FA_STR - 1
 * bytes, cut on a character boundary, control bytes made spaces. Reading skips a line that is malformed (no tab or two, an empty title, a
 * control byte, a name too long) or repeats a title; a missing or unreadable file is an empty list. Every change rewrites the whole file
 * through home_write_atomic. Nothing is kept in RAM between calls but the library check's list of absent titles.
 */
#include "offsets.inc"
#include "stock.h"
#include "home.h"
#include "covercache.h"
#include "common.h"
#include "fnv.h"
#include "grid.h"
#include "favalbums.h"

#define FA_SLOTS 1024 /* the list's title index: a power of two, at least twice FA_MAX */

#if FA_SLOTS < 2 * FA_MAX
#error the title index needs at least twice FA_MAX slots
#endif

typedef struct {
    char *buf; /* the file (m1_read_file), split in place */
    unsigned n;
    const char *alb[FA_MAX], *art[FA_MAX];
    unsigned short slot[FA_SLOTS]; /* open addressing by fa_hash: entry + 1, 0 empty */
} fa_list_t;

static struct {
    unsigned *miss; /* the titles (fa_hash) the last library check did not find (heap), nmiss of them */
    unsigned nmiss;
    int known; /* a library check has run */
} fa __attribute__((section(".scratch")));

static unsigned fa_hash(const char *s) {
    unsigned h = m1_fnv_fold(FNV_SEED, s);
    return h | !h;
}

static int fa_bad(unsigned char c) { return c < 0x20 || c == 0x7f; }

/* s into out (FA_STR bytes with the NUL), control bytes as spaces, cut before a UTF-8 continuation byte that would be split. */
static void fa_copy(char *out, const char *s) {
    unsigned n = 0, j;
    while (s[n]) ++n;
    if (n >= FA_STR) {
        n = FA_STR - 1;
        while (n && ((unsigned char)s[n] & 0xc0) == 0x80) --n;
    }
    for (j = 0; j < n; ++j) out[j] = fa_bad((unsigned char)s[j]) ? ' ' : s[j];
    out[n] = 0;
}

int favalbums_find(const void *lv, const char *album) {
    const fa_list_t *l = lv;
    char a[FA_STR];
    unsigned k;
    if (!l) return -1;
    fa_copy(a, album); /* (a library title as the list keeps it: cut, control bytes as spaces) */
    if (!*a) return -1;
    for (k = fa_hash(a) & (FA_SLOTS - 1); l->slot[k]; k = (k + 1) & (FA_SLOTS - 1))
        if (!cc_nocase(l->alb[l->slot[k] - 1], a)) return l->slot[k] - 1;
    return -1;
}

static void fa_add(fa_list_t *l, const char *album, const char *artist) {
    unsigned k;
    for (k = fa_hash(album) & (FA_SLOTS - 1); l->slot[k]; k = (k + 1) & (FA_SLOTS - 1)) {
    }
    l->slot[k] = (unsigned short)(l->n + 1);
    l->alb[l->n] = album, l->art[l->n] = artist;
    ++l->n;
}

/* One line (NUL-terminated, no newline) into the list, in place; a malformed line or a repeated title is skipped. */
static void fa_line(fa_list_t *l, char *p) {
    char *tab = (char *)0, *q;
    for (q = p; *q; ++q) {
        if (*q == '\t') {
            if (tab) return; /* a second tab */
            tab = q;
        } else if (fa_bad((unsigned char)*q))
            return;
    }
    if (!tab || tab == p || tab - p >= FA_STR || q - tab - 1 >= FA_STR) return;
    *tab = 0;
    if (favalbums_find(l, p) < 0) fa_add(l, p, tab + 1);
}

void *favalbums_load(void) {
    fa_list_t *l = calloc(1, sizeof *l);
    unsigned n = 0;
    char *p, *end;
    if (!l) return l;
    l->buf = m1_read_file(FAVALB_FILE, FA_FILE_MAX, &n);
    if (!l->buf) return l;
    end = l->buf + n;
    for (p = l->buf; p < end && l->n < FA_MAX;) {
        char *nl = p;
        while (nl < end && *nl != '\n') ++nl;
        if (nl == end && n == FA_FILE_MAX) break; /* the read stopped inside this line */
        *nl = 0;
        fa_line(l, p);
        p = nl + 1;
    }
    return l;
}

unsigned favalbums_count(const void *l) { return l ? ((const fa_list_t *)l)->n : 0; }
const char *favalbums_album(const void *l, unsigned i) { return ((const fa_list_t *)l)->alb[i]; }
const char *favalbums_artist(const void *l, unsigned i) { return ((const fa_list_t *)l)->art[i]; }

void favalbums_free(void *lv) {
    fa_list_t *l = lv;
    if (!l) return;
    free(l->buf);
    free(l);
}

int favalbums_has(const char *album) {
    char a[FA_STR];
    void *l;
    int at;
    fa_copy(a, album);
    if (!*a) return 0;
    l = favalbums_load();
    at = favalbums_find(l, a);
    favalbums_free(l);
    return at >= 0;
}

static void fa_put(char **o, const char *s) {
    while (*s) *(*o)++ = *s++;
}

/* The list as the file holds it: first (when not NULL) the line first / first_art, then the list's entries but `skip`, FA_MAX at most;
 * artist[i] (when not NULL) for entry i's artist. 0 when written. */
static int fa_save(const fa_list_t *l, const char *first, const char *first_art, int skip, const char *const *artist) {
    char *buf = calloc(FA_FILE_MAX + 2 * FA_STR + 1, 1), *o = buf;
    unsigned i, k = 0;
    int r;
    if (!buf) return -1;
    if (first) {
        fa_put(&o, first), fa_put(&o, "\t"), fa_put(&o, first_art), fa_put(&o, "\n");
        ++k;
    }
    for (i = 0; i < l->n && k < FA_MAX; ++i) {
        if ((int)i == skip) continue;
        fa_put(&o, l->alb[i]);
        fa_put(&o, "\t");
        fa_put(&o, artist && artist[i] ? artist[i] : l->art[i]);
        fa_put(&o, "\n");
        ++k;
    }
    *o = 0;
    r = home_write_atomic(FAVALB_FILE, FAVALB_TMP, buf);
    free(buf);
    return r;
}

/* A title the library check marked absent is there again (an album page added it). */
static void fa_found(unsigned h) {
    unsigned i;
    for (i = 0; i < fa.nmiss; ++i)
        if (fa.miss[i] == h) fa.miss[i] = fa.miss[--fa.nmiss];
}

int favalbums_toggle(const char *album, const char *artist) {
    char a[FA_STR], r[FA_STR];
    fa_list_t *l;
    int at, ok;
    fa_copy(a, album);
    fa_copy(r, artist ? artist : "");
    if (!*a || !(l = favalbums_load())) return -1;
    at = favalbums_find(l, a);
    ok = at >= 0 ? fa_save(l, (const char *)0, (const char *)0, at, (const char *const *)0)
                 : fa_save(l, a, r, -1, (const char *const *)0);
    favalbums_free(l);
    if (ok) return -1;
    if (at < 0) fa_found(fa_hash(a));
    return at < 0;
}

/* ---------------------------------------------------------------------------
 * The library check
 */
int favalbums_present(const char *album) {
    unsigned h, i;
    if (!fa.known) return 1;
    h = fa_hash(album);
    for (i = 0; i < fa.nmiss; ++i)
        if (fa.miss[i] == h) return 0;
    return 1;
}

static void fs_refresh(void);

/* The library's rows by title: an open-addressed table of row + 1 (size a power of two, at least twice the rows), the first row of a title kept. */
static unsigned *fa_rows(void *albums, unsigned n, unsigned *mask) {
    unsigned size = 16, i, k, *t;
    while (size < 2 * n) size <<= 1;
    t = calloc(size, sizeof *t);
    if (!t) return t;
    *mask = size - 1;
    for (i = 0; i < n; ++i) {
        void *r = deque_at(albums, i);
        const char *title = cc_str(r, REC_ALBUM);
        if (I(r, REC_ID) == -1 || !*title) continue; /* (Unknown Album: never a favourite's row) */
        for (k = fa_hash(title) & *mask; t[k] && cc_nocase(cc_str(deque_at(albums, t[k] - 1), REC_ALBUM), title);
             k = (k + 1) & *mask) {
        }
        if (!t[k]) t[k] = i + 1;
    }
    return t;
}

void favalbums_rekey(void *albums) {
    unsigned n, mask = 0, *t, *miss, nmiss = 0, i, k;
    fa_list_t *l;
    const char **artist;
    char (*cut)[FA_STR];
    int changed = 0;
    if (!albums || !(l = favalbums_load())) return;
    if (!l->n) { /* no favourite: the library is not walked (the scan's first callback stays bounded) */
        fa.nmiss = 0, fa.known = 1;
        favalbums_free(l);
        fs_refresh();
        return;
    }
    n = deque_size(albums);
    t = fa_rows(albums, n, &mask);
    miss = calloc(FA_MAX, sizeof *miss);
    artist = calloc(FA_MAX, sizeof *artist);
    cut = calloc(FA_MAX, sizeof *cut);
    if (t && l && miss && artist && cut) {
        for (i = 0; i < l->n; ++i) {
            void *row = (void *)0;
            for (k = fa_hash(l->alb[i]) & mask; t[k]; k = (k + 1) & mask)
                if (!cc_nocase(cc_str(deque_at(albums, t[k] - 1), REC_ALBUM), l->alb[i])) {
                    row = deque_at(albums, t[k] - 1);
                    break;
                }
            if (!row) {
                miss[nmiss++] = fa_hash(l->alb[i]);
                continue;
            }
            fa_copy(cut[i], cc_str(row, REC_ARTIST));
            if (strcmp(cut[i], l->art[i])) artist[i] = cut[i], changed = 1;
        }
        if (changed) fa_save(l, (const char *)0, (const char *)0, -1, artist);
        free(fa.miss);
        fa.miss = miss, fa.nmiss = nmiss, fa.known = 1;
        miss = (unsigned *)0;
        fs_refresh();
    }
    free(miss);
    free(artist);
    free(cut);
    favalbums_free(l);
    free(t);
}

/* ---------------------------------------------------------------------------
 * The Albums page's Show filter
 */
int favalbums_show(void) { return set_read(ALBUMS_SHOW_FILE, '0') == '1'; }

int favalbums_set_show(int on) { return home_set_digit(ALBUMS_SHOW_FILE, ALBUMS_SHOW_TMP, on ? 1 : 0, 1); }

/* ---------------------------------------------------------------------------
 * The Home shelf: the Recently Played shelf's twin (patch/recent.c), pod_favshelf under it. Its cells show the first SH_TILES favourites the
 * library check did not mark absent, newest first; ceil(albums / 2) rows. A cover is the Cover Flow cache file of the entry's artist + album
 * (cc_key_of: rekey keeps the artist the library row's), ONE per RC_TICK_MS tick once the shelf is within a row of the viewport; paint never
 * decodes. A tap (press and release on the same cell, closer than RC_TAP_PX) opens the library row of that title (cc_find_album, then
 * cc_open_album). EVT_WINDOW_TO_FG and the library check read the list again; nothing to show: hidden and insensitive (menu_favshelf).
 */
static struct {
    void *win, *shelf, *sv;
    unsigned timer; /* the one-shot or the decode tick, 0 none */
    int fg, warm, shown, noscroll;
    int down, down_x, down_y; /* the tile a press began on + 1, and where (screen coordinates) */
    unsigned n; /* albums shown */
    unsigned id[SH_TILES], ckey[SH_TILES]; /* each cell's title (fa_hash) and cover key */
    char alb[SH_TILES][FA_STR], art[SH_TILES][FA_STR];
    grid_t g; /* SH_TILES tiles, cell i shows album i */
} fs __attribute__((section(".scratch")));

/* The first SH_TILES favourites the library has, from a fresh read of the file. */
static void fs_load(void) {
    void *l = favalbums_load();
    unsigned i, c = favalbums_count(l);
    fs.n = 0;
    for (i = 0; i < c && fs.n < SH_TILES; ++i) {
        const char *a = favalbums_album(l, i), *r = favalbums_artist(l, i);
        if (!favalbums_present(a)) continue;
        fa_copy(fs.alb[fs.n], a);
        fa_copy(fs.art[fs.n], r);
        fs.ckey[fs.n] = cc_key_of(r, a);
        fs.id[fs.n] = fa_hash(a);
        ++fs.n;
    }
    favalbums_free(l);
}

/* The tiles for the albums: a tile whose album and cover key moved keeps its cover, the others are made again (a tick makes the cover). */
static void fs_tiles(const unsigned *oid) {
    grid_tile_t old[SH_TILES];
    unsigned i, j, used = 0;
    char url[80];
    memcpy(old, fs.g.tiles, sizeof old);
    memset(fs.g.tiles, 0, sizeof old);
    for (i = 0; i < fs.n; ++i) {
        for (j = 0; j < SH_TILES; ++j)
            if (!(used >> j & 1) && old[j].album && oid[j] == fs.id[i] && old[j].ckey == fs.ckey[i]) {
                used |= 1u << j;
                memcpy(&fs.g.tiles[i], &old[j], sizeof old[j]);
                if (old[j].art == 2 && cc_url(url, fs.ckey[i])) fs.g.tiles[i].art = 0; /* the cover exists now */
                break;
            }
        if (j == SH_TILES) grid_set(&fs.g.tiles[i], fs.alb[i], fs.art[i], fs.ckey[i]);
        fs.g.tiles[i].album = (int)i + 1;
    }
    for (j = 0; j < SH_TILES; ++j)
        if (!(used >> j & 1)) grid_free_art(&old[j]);
}

static int fs_near(int i) {
    if (fs.noscroll) return 1;
    return widget_get_prop_int(fs.shelf, "y", 0) + SH_TOP + i / GRID_COLS * GRID_PITCH <
           widget_get_prop_int(fs.sv, "yoffset", 0) + widget_get_prop_int(fs.sv, "h", 0) + POD_ROW_H;
}

static int fs_next(void) {
    unsigned i;
    if (!fs.shown || !fs.g.tiles) return -1;
    for (i = 0; i < fs.n; ++i)
        if (!fs.g.tiles[i].art && fs_near((int)i)) return (int)i;
    return -1;
}

/* The next waiting cover; 1 while another waits. */
static int fs_work(void) {
    int i = fs_next();
    if (i >= 0) {
        grid_art(&fs.g, &fs.g.tiles[i]);
        if (fs.g.tiles[i].art == 2 && !fs.g.placeholder) grid_placeholder(&fs.g);
        widget_invalidate_force(fs.shelf, (void *)0);
    }
    return fs_next() >= 0;
}

static int fs_dark(const void *timer);

static int fs_tick(const void *timer) {
    (void)timer;
    if (!fs.win || !fs.fg) {
        fs.timer = 0;
        return RET_OK;
    }
    if (!m1_screen_lit()) {
        fs.timer = timer_add(fs_dark, (void *)0, POD_DARK_MS);
        return RET_OK;
    }
    if (!fs_work()) {
        fs.timer = 0;
        return RET_OK;
    }
    return RET_REPEAT;
}

/* The screen was dark, or the one-shot: the tick again when a cover waits. */
static int fs_dark(const void *timer) {
    (void)timer;
    fs.timer = 0;
    if (!fs.win || !fs.fg) return RET_OK;
    if (!m1_screen_lit())
        fs.timer = timer_add(fs_dark, (void *)0, POD_DARK_MS);
    else if (fs_next() >= 0) {
        fs.timer = timer_add(fs_tick, (void *)0, RC_TICK_MS);
        if (fs.timer && !fs_work()) m1_timer_stop(&fs.timer);
    }
    return RET_OK;
}

static int fs_first(const void *timer) {
    fs.warm = 1;
    return fs_dark(timer);
}

static void fs_kick(void) {
    if (fs.timer || !fs.win || !fs.fg || fs_next() < 0) return;
    fs.timer = fs.warm ? timer_add(fs_tick, (void *)0, RC_TICK_MS) : timer_add(fs_first, (void *)0, RC_FIRST_MS);
}

static int fs_on_scroll(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (fs.win) fs_kick();
    return RET_OK;
}

static void fs_apply(void) {
    unsigned oid[SH_TILES];
    int want;
    if (!fs.g.tiles) return;
    memcpy(oid, fs.id, sizeof oid);
    fs_load();
    fs_tiles(oid);
    want = fs.n > 0;
    if (want) widget_resize(fs.shelf, SH_W, SH_H((int)(fs.n + GRID_COLS - 1) / GRID_COLS));
    if (want || want != fs.shown) menu_favshelf(fs.win, want);
    fs.shown = want;
    if (want) {
        widget_invalidate_force(fs.shelf, (void *)0);
        fs_kick();
    }
}

static void fs_refresh(void) {
    if (fs.win && fs.fg) fs_apply();
}

static grid_tile_t *fs_tile_of(void *ctx, int a) {
    (void)ctx;
    return &fs.g.tiles[a];
}

static int fs_on_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    (void)ctx;
    if (!canvas || !fs.win || !fs.shown || !fs.g.tiles) return RET_OK;
    grid_paint(canvas, &fs.g, 0, (int)fs.n, SH_TOP, 0, fs_tile_of, (void *)0);
    return RET_OK;
}

static int fs_pe(void *e, int field) { return *(int *)((char *)e + field); }

static int fs_local(void *e) {
    int pt[2];
    pt[0] = fs_pe(e, PE_X), pt[1] = fs_pe(e, PE_Y);
    widget_to_local(fs.shelf, pt);
    return grid_cell_at(&fs.g, pt[0], pt[1], SH_TOP, (int)fs.n);
}

static int fs_on_down(void *ctx, void *e) {
    (void)ctx;
    fs.down = 0;
    if (!e || !fs.win) return RET_OK;
    fs.down = fs_local(e) + 1;
    fs.down_x = fs_pe(e, PE_X), fs.down_y = fs_pe(e, PE_Y);
    return RET_OK;
}

static int fs_on_up(void *ctx, void *e) {
    int a = fs.down - 1, dx, dy, row;
    (void)ctx;
    fs.down = 0;
    if (a < 0 || !e || !fs.win || !fs.shown) return RET_OK;
    dx = fs_pe(e, PE_X) - fs.down_x;
    dy = fs_pe(e, PE_Y) - fs.down_y;
    if (dx < 0) dx = -dx;
    if (dy < 0) dy = -dy;
    if (dx >= RC_TAP_PX || dy >= RC_TAP_PX || fs_local(e) != a) return RET_OK;
    row = cc_find_album(fs.alb[a]);
    if (row >= 0) cc_open_album((void *)0, 0, row);
    return RET_OK;
}

static int fs_on_abort(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    fs.down = 0;
    return RET_OK;
}

static void fs_stop(void) {
    m1_timer_stop(&fs.timer);
    grid_free(&fs.g);
    memset(&fs, 0, sizeof fs);
}

static int fs_on_destroy(void *ctx, void *e) {
    (void)e;
    if (ctx == fs.win) fs_stop();
    return RET_OK;
}

static int fs_on_background(void *ctx, void *e) {
    (void)e;
    if (!fs.win || ctx != fs.win) return RET_OK;
    fs.fg = 0;
    fs.down = 0;
    m1_timer_stop(&fs.timer);
    return RET_OK;
}

static int fs_on_foreground(void *ctx, void *e) {
    (void)e;
    if (!fs.win || ctx != fs.win) return RET_OK;
    fs.fg = 1;
    fs_apply();
    return RET_OK;
}

/* The Home instance of the menu is up (patch/home.c, after recent_start). Any widget, registration or the timer missing: nothing shown. */
void favshelf_start(void *win) {
    void *st_title, *st_sub;
    if (!win) return;
    if (fs.win) fs_stop();
    fs.win = win;
    fs.shelf = widget_lookup(win, "pod_favshelf", 1);
    fs.sv = widget_lookup(win, "pod_scrollview", 1);
    st_title = widget_lookup(win, "pod_fs_title", 1);
    st_sub = widget_lookup(win, "pod_fs_sub", 1);
    fs.fg = 1;
    if (!fs.shelf || !fs.sv || !st_title || !st_sub || !widget_on(win, EVT_DESTROY, fs_on_destroy, win) ||
        !widget_on(win, EVT_WINDOW_TO_BG, fs_on_background, win) ||
        !widget_on(win, EVT_WINDOW_TO_FG, fs_on_foreground, win) ||
        !widget_on(fs.shelf, EVT_AFTER_PAINT, fs_on_paint, (void *)0) ||
        !widget_on(fs.shelf, EVT_POINTER_DOWN, fs_on_down, (void *)0) ||
        !widget_on(fs.shelf, EVT_POINTER_UP, fs_on_up, (void *)0) ||
        !widget_on(fs.shelf, EVT_POINTER_ABORT, fs_on_abort, (void *)0)) {
        fs_stop();
        return;
    }
    fs.timer = timer_add(fs_first, (void *)0, RC_FIRST_MS);
    if (!fs.timer || !grid_init(&fs.g, win, SH_TILES, GRID_COVER, GRID_R)) {
        fs_stop();
        return;
    }
    fs.noscroll = !widget_on(fs.sv, EVT_SCROLL, fs_on_scroll, (void *)0);
    fs.g.st_title = st_title, fs.g.st_sub = st_sub;
    fs_apply();
}
