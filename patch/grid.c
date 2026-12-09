/* The album grid shared by the Albums page and the Recently Played shelf (patch/grid.h has the design).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 * Moved from patch/albums.c (the Albums grid's tiles, loader, paint and hit test) with one addition: the corner radius.
 */
#include "offsets.inc"
#include "stock.h"
#include "covercache.h"
#include "common.h"
#include "grid.h"
#include "azlist.h"
#include "pcwrap.h"
#include "palette.h"

void grid_shape(grid_t *g, int side, int round, int blend) {
    if (round > GRID_MAX_ROUND) round = GRID_MAX_ROUND;
    if (round < 0) round = 0;
    g->side = side, g->round = round, g->blend = blend;
    if (round) m1_corner_fill(g->corner, (unsigned)round);
}

int grid_init(grid_t *g, void *win, int n, int side, int round) {
    memset(g, 0, sizeof *g);
    g->win = win, g->n = n;
    grid_shape(g, side, round, 0);
    g->tiles = calloc((unsigned)n, sizeof(grid_tile_t));
    return g->tiles != (grid_tile_t *)0;
}

void grid_free_art(grid_tile_t *t) {
    if (t->bmp) bitmap_destroy(t->bmp);
    t->bmp = (void *)0;
}

void grid_drop(grid_t *g) {
    int i;
    for (i = 0; g->tiles && i < g->n; ++i) grid_free_art(&g->tiles[i]);
    if (g->tiles) memset(g->tiles, 0, (unsigned)g->n * sizeof(grid_tile_t));
    if (g->placeholder) bitmap_destroy(g->placeholder);
    g->placeholder = (void *)0;
}

void grid_free(grid_t *g) {
    int i;
    grid_drop(g);
    for (i = 0; i < 8; ++i)
        if (g->spin[i]) bitmap_destroy(g->spin[i]);
    memset(g->spin, 0, sizeof g->spin);
    if (g->chev) bitmap_destroy(g->chev);
    g->chev = (void *)0;
    free(g->tiles);
    g->tiles = (grid_tile_t *)0;
}

/* The corners of the tiles made so far (the finished ones, art 1, and the placeholder) moved to the page's colour when it is no longer the one they were blended into (g->under):
 * the background, the scheme or Light Auto's clock changed. A tile is moved in place, never decoded again; an unfinished mosaic is rounded when it is finished. */
static void grid_move_one(grid_t *g, void *b, unsigned to) {
    unsigned *px = b ? (unsigned *)bitmap_lock_buffer_for_write(b) : (unsigned *)0;
    if (!px) return;
    m1_round_move(px, (unsigned)g->side, (unsigned)g->side, g->corner, (unsigned)g->round, g->under, to);
    bitmap_unlock_buffer(b);
}

void grid_under(grid_t *g) {
    unsigned u;
    int i;
    if (g->blend || !g->round || (u = m1_under()) == g->under) return;
    for (i = 0; g->tiles && i < g->n; ++i)
        if (g->tiles[i].art == 1) grid_move_one(g, g->tiles[i].bmp, u);
    grid_move_one(g, g->placeholder, u);
    g->under = u;
}

/* A side x side RGBA bitmap, its pixels locked in *px for the caller to fill (then bitmap_unlock_buffer), flagged opaque (a plain blit: the
 * rounded corners are blended into the page's colour in the pixels, grid_round) unless the corners are cut in the alpha (g->blend); NULL if it cannot be made. The tiles made
 * before are moved to the page's colour first (grid_under), so every rounded bitmap of the grid is blended into g->under. */
static void *grid_bitmap(grid_t *g, unsigned **px) {
    void *b;
    grid_under(g);
    b = bitmap_create_ex(g->side, g->side, g->side * 4, BITMAP_RGBA8888);
    unsigned *d = b ? (unsigned *)bitmap_lock_buffer_for_write(b) : (unsigned *)0;
    if (b && (!d || bitmap_get_line_length(b) != (unsigned)g->side * 4)) {
        if (d) bitmap_unlock_buffer(b);
        bitmap_destroy(b);
        return (void *)0;
    }
    if (b && !(g->blend && g->round)) *(unsigned short *)((char *)b + BITMAP_FLAGS) |= 1; /* OPAQUE: every pixel is */
    *px = d;
    return b;
}

/* The four corners blended into the colour the page paints under the grid (g->under: black, or the palette's mapping of it, m1_under), alpha 255 (m1_round_into). Done once per
 * tile, so a frame blits opaque tiles and blends nothing. With g->blend the corners are cut in the alpha instead: whatever lies behind shows. */
static void grid_round(grid_t *g, unsigned *px) {
    unsigned k, x, y, r = (unsigned)g->round, s = (unsigned)g->side;
    if (!g->blend) {
        m1_round_into(px, s, s, g->corner, r, g->under);
        return;
    }
    for (k = 0; r && k < 4; ++k)
        for (y = 0; y < r; ++y)
            for (x = 0; x < r; ++x) {
                unsigned *p = px + (k & 2 ? s - 1 - y : y) * s + (k & 1 ? s - 1 - x : x),
                         a = 255u - g->corner[y * r + x];
                if (a != 255) *p = (*p & 0xffffff) | a << 24;
            }
}

void grid_placeholder(grid_t *g) {
    unsigned *px;
    int i;
    g->placeholder = grid_bitmap(g, &px);
    if (!g->placeholder) return;
    for (i = 0; i < g->side * g->side; ++i) px[i] = GRID_GREY;
    cc_decode(g->win, GRID_PLACEHOLDER, 0, (unsigned)g->side, 1, px);
    grid_round(g, px);
    bitmap_unlock_buffer(g->placeholder);
}

/* ---- the round artist pictures (a source's Artists rows and artist header; the label logo's bitmap) */

void *grid_rgba(int d, unsigned **px) {
    void *b = bitmap_create_ex(d, d, d * 4, BITMAP_RGBA8888);
    unsigned *p = b ? (unsigned *)bitmap_lock_buffer_for_write(b) : (unsigned *)0;
    if (b && (!p || bitmap_get_line_length(b) != (unsigned)d * 4)) {
        if (p) bitmap_unlock_buffer(b);
        bitmap_destroy(b);
        return (void *)0;
    }
    *px = p;
    return b;
}

/* The coverage (0..255) of pixel (x, y) of the circle of diameter d: units of 1/16 px; the radius is 8 d, a pixel's centre at (16 x + 8, 16 y + 8). Away from the edge a distance test; on it 8 x 8 samples. */
static unsigned grid_circle_cover(int d, int x, int y) {
    int c = d * 8, dx = x * 16 + 8 - c, dy = y * 16 + 8 - c, i, j, n = 0;
    int q = dx * dx + dy * dy;
    if (q <= (c - 16) * (c - 16)) return 255;
    if (q >= (c + 16) * (c + 16)) return 0;
    for (i = 0; i < 8; ++i)
        for (j = 0; j < 8; ++j) {
            int sx = x * 16 + 2 * i + 1 - c, sy = y * 16 + 2 * j + 1 - c;
            n += sx * sx + sy * sy <= c * c;
        }
    return (unsigned)((n * 255 + 32) / 64);
}

void grid_circle(unsigned *px, int d) {
    int x, y;
    for (y = 0; y < d; ++y)
        for (x = 0; x < d; ++x) px[y * d + x] = (px[y * d + x] & 0xffffffu) | grid_circle_cover(d, x, y) << 24;
}

#define GRID_PERSON_CARD 0x333333u /* the album no-cover tile's colour (tools/mod_icons.py: the stock tile) */
#define GRID_PERSON_INK 0x8c /* the glyph's colour: the brightest channel of its ink */

void *grid_person_placeholder(void *win, int d) {
    unsigned *px, *gl;
    int gs = d * 52 / 100, i, x, y, o = (d - gs) / 2;
    void *b = grid_rgba(d, &px);
    if (!b) return b;
    for (i = 0; i < d * d; ++i) px[i] = 0xff000000u | GRID_PERSON_CARD;
    gl = calloc((unsigned)(gs * gs), 4);
    if (gl && cc_decode(win, GRID_PERSON_GLYPH, 1, (unsigned)gs, 1, gl))
        for (y = 0; y < gs; ++y)
            for (x = 0; x < gs; ++x) {
                unsigned c = gl[y * gs + x], m = c & 255, cov, ch = 0, sh;
                if ((c >> 8 & 255) > m) m = c >> 8 & 255;
                if ((c >> 16 & 255) > m) m = c >> 16 & 255;
                if (!m) continue;
                cov = m * 255 / GRID_PERSON_INK;
                if (cov > 255) cov = 255;
                for (sh = 0; sh < 24; sh += 8)
                    ch |= (((c >> sh & 255) + (GRID_PERSON_CARD >> sh & 255) * (255 - cov) / 255) & 255) << sh;
                px[(y + o) * d + x + o] = 0xff000000u | ch;
            }
    free(gl);
    grid_circle(px, d);
    bitmap_unlock_buffer(b);
    return b;
}

static int grid_width(void *canvas, const unsigned *s, unsigned n) {
    float w = canvas_measure_text(canvas, s, n);
    return (int)(w + 0.999f);
}

/* The wide string s (NUL-terminated), cut with an ellipsis to maxw px: the longest prefix whose width with the ellipsis fits (the widths
 * grow with the prefix, so a binary search). The canvas has the text's style. Its length. */
static int grid_fit(void *canvas, unsigned *s, int maxw) {
    unsigned len = 0, lo, hi;
    while (s[len]) len++;
    if (len && grid_width(canvas, s, len) > maxw) {
        lo = 0, hi = len - 1; /* the prefix kept; the last char never fits with the ellipsis after it */
        while (lo < hi) {
            unsigned mid = (lo + hi + 1) / 2, keep = s[mid];
            s[mid] = ELLIPSIS;
            if (grid_width(canvas, s, mid + 1) <= maxw)
                lo = mid;
            else
                hi = mid - 1;
            s[mid] = keep;
        }
        s[lo] = ELLIPSIS;
        s[lo + 1] = 0;
        len = lo + 1;
    }
    return (int)len;
}

static void grid_wide(unsigned *dst, const char *s) {
    unsigned n = 0;
    while (s[n] && n < 255) n++;
    tk_utf8_to_utf16_ex(s, n, dst, GRID_TEXT);
}

grid_tile_t *grid_find(grid_t *g, int a) {
    int i;
    for (i = 0; i < g->n; ++i)
        if (g->tiles[i].album == a + 1) return &g->tiles[i];
    return (grid_tile_t *)0;
}

void grid_dir(int off, int *seen, int *dir) {
    if (off != *seen) *dir = off > *seen ? 1 : -1;
    *seen = off;
}

int grid_moving(void *sv) {
    void *wa;
    if (!sv) return 0;
    if (*(unsigned char *)((char *)sv + SC_PRESSED) && *(unsigned char *)((char *)sv + SC_DRAGGED)) return 1;
    wa = *(void **)((char *)sv + SC_WA);
    return wa && *(int *)((char *)wa + SC_AN_STATE) == SC_AN_RUNNING && *(void **)((char *)wa + SC_AN_WIDGET) == sv;
}

grid_tile_t *grid_tile(grid_t *g, int a, int lo, int hi, int *fresh) {
    grid_tile_t *t = g->tiles, *victim = (grid_tile_t *)0, *any = g->tiles;
    int i;
    *fresh = 0;
    for (i = 0; i < g->n; ++i, ++t) {
        if (t->album == a + 1) {
            t->stamp = ++g->clock;
            return t;
        }
        if (!t->album) {
            if (!victim || victim->album) victim = t;
        } else {
            if (t->stamp < any->stamp || !any->album) any = t;
            if ((t->album - 1 < lo || t->album - 1 > hi) && (!victim || (victim->album && t->stamp < victim->stamp)))
                victim = t;
        }
    }
    t = victim ? victim : any;
    grid_free_art(t);
    memset(t, 0, sizeof *t);
    t->album = a + 1;
    t->stamp = ++g->clock;
    *fresh = 1;
    return t;
}

void grid_set(grid_tile_t *t, const char *album, const char *artist, unsigned ckey) {
    t->ckey = ckey;
    grid_wide(t->title, album);
    grid_wide(t->artist, artist);
}

static const char *grid_url(grid_t *g, char *out, unsigned key) { return g->url ? g->url(out, key) : cc_url(out, key); }

void grid_art(grid_t *g, grid_tile_t *t) {
    char url[80];
    grid_art_url(g, t, grid_url(g, url, t->ckey));
}

void grid_art_url(grid_t *g, grid_tile_t *t, const char *file) {
    unsigned *px;
    void *b;
    t->art = 2;
    if (!file || !(b = grid_bitmap(g, &px))) return;
    if (cc_decode(g->win, file, 1, (unsigned)g->side, g->person ? 2 : 1, px)) {
        grid_round(g, px);
        t->bmp = b, t->art = 1;
    }
    bitmap_unlock_buffer(b);
    if (!t->bmp) bitmap_destroy(b);
}

void grid_mosaic(grid_t *g, grid_tile_t *t, unsigned *tmp) {
    static const unsigned char QUAD[5][4] = {{0, 0, 0, 0},
                                             {0, 0, 0, 0},
                                             {0, 1, 1, 0},
                                             {0, 1, 2, 0},
                                             {0, 1, 2, 3}}; /* the source in each quadrant (row-major) */
    int half = g->side / 2, side = g->side, q, r, i = t->qi;
    char url[80];
    const char *file;
    unsigned *px;
    if (t->nq < 2) { /* no cover: the placeholder; one: the cover itself */
        t->ckey = t->nq ? t->qkey[0] : 0;
        grid_art(g, t);
        return;
    }
    if (t->nq > 4) t->nq = 4;
    if (!t->bmp) {
        int k;
        t->bmp = grid_bitmap(g, &px);
        if (!t->bmp) {
            t->art = 2;
            return;
        }
        for (k = 0; k < side * side; ++k) px[k] = GRID_GREY;
    } else
        px = (unsigned *)bitmap_lock_buffer_for_write(t->bmp);
    file = grid_url(g, url, t->qkey[i]);
    if (!file || !cc_decode(g->win, file, 1, (unsigned)half, 1, tmp))
        for (r = 0; r < half * half; ++r) tmp[r] = GRID_GREY;
    for (q = 0; q < 4; ++q) {
        if (QUAD[t->nq][q] != i) continue;
        for (r = 0; r < half; ++r)
            memcpy(px + ((q >> 1) * half + r) * side + (q & 1) * half, tmp + r * half, (unsigned)half * 4);
    }
    t->qi = ++i;
    if (i >= t->nq) {
        grid_round(g, px);
        t->art = 1;
    }
    bitmap_unlock_buffer(t->bmp);
}

int grid_cell_x(int i) { return GRID_MARGIN + i % GRID_COLS * GRID_COL_PITCH; }
int grid_cell_y(const grid_t *g, int i, int origin_y) { return origin_y + i / GRID_COLS * grid_pitch(g); }

int grid_cell_at(const grid_t *g, int x, int y, int origin_y, int count) {
    int cy = y - origin_y, cx = x - GRID_MARGIN, row, col, a, pitch = grid_pitch(g);
    if (cy < 0 || cx < 0) return -1;
    row = cy / pitch, col = cx / GRID_COL_PITCH;
    if (cy % pitch >= grid_cell_h(g) || cx % GRID_COL_PITCH >= GRID_COVER || col >= GRID_COLS) return -1;
    a = row * GRID_COLS + col;
    return a < count ? a : -1;
}

/* One frame of the cover spinner: the Wi-Fi page's grey arc (wf_spin<i>, or the 28 px wf_spinL<i>), flattened over black by cc_decode, so a channel is the grey
 * times the coverage: the bitmap keeps the grey (0xAA) and takes the coverage as its alpha, as the Album page's playing wave does. */
static void *grid_spin_frame(grid_t *g, const char *prefix, int px, int i) {
    char name[16];
    unsigned *d, k;
    int ok;
    void *b = bitmap_create_ex(px, px, px * 4, BITMAP_RGBA8888);
    if (!b) return b;
    d = (unsigned *)bitmap_lock_buffer_for_write(b);
    if (!d || bitmap_get_line_length(b) != (unsigned)px * 4) {
        if (d) bitmap_unlock_buffer(b);
        bitmap_destroy(b);
        return (void *)0;
    }
    snprintf(name, sizeof name, "%s%d", prefix, i);
    ok = cc_decode(g->win, name, 1, (unsigned)px, 1, d);
    for (k = 0; ok && k < (unsigned)(px * px); ++k) {
        unsigned a = (d[k] & 0xff) * 255 / 0xaa;
        d[k] = (a > 255 ? 255 : a) << 24 | 0xaaaaaau;
    }
    bitmap_unlock_buffer(b);
    if (!ok) {
        bitmap_destroy(b);
        return (void *)0;
    }
    return b;
}

void grid_spin_open(grid_t *g, const char *prefix, int px) {
    int i;
    if (g->spin[0] || g->spin_px) return; /* made (or tried: a failed set is not retried) */
    g->spin_px = px;
    for (i = 0; i < 8; ++i)
        if (!(g->spin[i] = grid_spin_frame(g, prefix, px, i))) {
            for (i = 0; i < 8; ++i)
                if (g->spin[i]) bitmap_destroy(g->spin[i]);
            memset(g->spin, 0, sizeof g->spin);
            return;
        }
}

int grid_spin_turn(grid_t *g) {
    int i, n = 0;
    ++g->spin_n;
    for (i = 0; g->spin[0] && g->tiles && i < g->n; ++i)
        if (g->tiles[i].album && g->tiles[i].load && g->tiles[i].art != 1) ++n;
    return n;
}

int grid_spin_draw(void *canvas, grid_t *g, int x, int y, int view_h) {
    if (!g->spin[0]) return 0;
    grid_blit_from(canvas, g->spin[g->spin_n & 7], 0, 0, g->spin_px, g->spin_px, x, y, view_h);
    return 1;
}

/* The empty level's status line (the Discover and search levels of Podcasts, the Audiobooks levels): grey, wrapped to the margins, its lines centred as a block in the room under the header and each line across the page. */
void grid_hint_paint(void *canvas, grid_t *g, void *style, const char *key, int busy, int top, int bottom, int off) {
    unsigned t[160], e[2], tmp[2];
    unsigned short adv[160];
    pw_line_t ln[4];
    int n, k, i, nl, len, w, x, y, sx = busy && g->spin[0] ? PS_SPIN_PX + PS_SPIN_GAP : 0;
    unsigned cap = 0;
    if (!key) return;
    while (key[cap] && cap < 640) ++cap;
    tk_utf8_to_utf16_ex(key, cap, t, 160);
    for (n = 0; t[n] && n < 159; ++n) {
    }
    tmp[1] = 0;
    for (i = 0; i < n; ++i) tmp[0] = t[i], adv[i] = (unsigned short)m1_text_w(style, tmp);
    e[0] = ELLIPSIS, e[1] = 0;
    nl = pw_wrap(t, n, adv, 320 - 2 * PP_LINE_X - sx, 4, m1_text_w(style, e), ln);
    widget_prepare_text_style(style, canvas);
    y = top + (bottom - top - nl * PS_TITLE_PITCH) / 2 - off;
    for (k = 0; k < nl; ++k, y += PS_TITLE_PITCH) {
        const unsigned *s = t + ln[k].start;
        int rect[4];
        for (len = ln[k].len; len > 0 && s[len - 1] == ' '; --len) {
        } /* (the space a line was broken after has no part in its width) */
        for (i = w = 0; i < len; ++i)
            tmp[0] = s[i], w += m1_text_w(style, tmp); /* (measured again: the last character may be the ellipsis) */
        x = (320 - sx - w) / 2 + sx;
        if (!k && sx) grid_spin_draw(canvas, g, x - sx, y + (PS_TITLE_PITCH - PS_SPIN_PX) / 2, GRID_VIEW_H);
        rect[0] = x, rect[1] = y, rect[2] = 320 - PP_LINE_X - x, rect[3] = PS_TITLE_PITCH;
        if (len > 0 && y >= 0 && y + PS_TITLE_PITCH <= GRID_VIEW_H)
            canvas_draw_text_in_rect(canvas, s, (unsigned)len, rect);
    }
}

void grid_blit_from(void *canvas, void *bmp, int sx, int sy, int w, int h, int x, int y, int view_h) {
    int top = y < 0 ? -y : 0, bottom = view_h > 0 && y + h > view_h ? view_h - y : h;
    int src[4], dst[4];
    if (!bmp || bottom <= top) return;
    src[0] = sx, src[1] = sy + top, src[2] = w, src[3] = bottom - top;
    dst[0] = x, dst[1] = y + top, dst[2] = w, dst[3] = bottom - top;
    canvas_draw_image(canvas, bmp, src, dst);
}

void grid_mark_draw(void *canvas, void *bmp, int x, int top, int view_h) {
    int src[4], dst[4];
    if (top < 0 || top + SG_MARK > view_h) return;
    src[0] = src[1] = 0, src[2] = src[3] = SG_MARK;
    dst[0] = x, dst[1] = top, dst[2] = dst[3] = SG_MARK;
    canvas_draw_image(canvas, bmp, src, dst);
}

/* The playing marker: the image ah_wave (white-ish bars on black, as cc_decode flattens it) as a bitmap whose alpha is the bars' coverage and whose colour is the accent's fill, or Neutral's AB_WAVE_COLOR
 * (#EEEEEC); made when the page opens. NULL when it did not decode. */
void *grid_wave_make(void *win) {
    unsigned *px, i, col;
    void *b = bitmap_create_ex(AB_WAVE, AB_WAVE, AB_WAVE * 4, BITMAP_RGBA8888);
    int ok;
    if (!b) return b;
    px = (unsigned *)bitmap_lock_buffer_for_write(b);
    if (!px || bitmap_get_line_length(b) != AB_WAVE * 4) {
        if (px) bitmap_unlock_buffer(b);
        bitmap_destroy(b);
        return (void *)0;
    }
    ok = cc_decode(win, "ah_wave", 1, AB_WAVE, 1, px);
    col = pal_fill() & 0xffffffu;
    for (i = 0; ok && i < AB_WAVE * AB_WAVE; ++i) px[i] = (px[i] & 0xff) * 255 / 0xee << 24 | col;
    bitmap_unlock_buffer(b);
    if (!ok) {
        bitmap_destroy(b);
        return (void *)0;
    }
    return b;
}

void grid_wave_draw(void *canvas, void *wave, int x, int top, int view_h) {
    int src[4], dst[4];
    if (!wave || top < 0 || top + AB_WAVE > view_h) return;
    src[0] = src[1] = 0, src[2] = src[3] = AB_WAVE;
    dst[0] = x, dst[1] = top, dst[2] = dst[3] = AB_WAVE;
    canvas_draw_image(canvas, wave, src, dst);
}

/* grid_blit after the grid's grid_under (a painter of many tiles moves the corners once per paint). */
static void grid_blit_tile(void *canvas, grid_t *g, grid_tile_t *t, int x, int y, int view_h) {
    void *bmp = t->art == 1 ? t->bmp : g->placeholder;
    int src[4], dst[4];
    grid_blit_from(canvas, bmp, 0, 0, g->side, g->side, x, y, view_h);
    if (bmp && t->load && t->art != 1 &&
        g->spin
            [0]) { /* a source's cover on its way: the spinner on the disc, cut at the view's edges as the cover is */
        int px = g->spin_px, sy = y + (g->side - px) / 2;
        int st = sy < 0 ? -sy : 0, sb = view_h > 0 && sy + px > view_h ? view_h - sy : px;
        if (sb <= st) return;
        src[0] = 0, src[1] = st, src[2] = px, src[3] = sb - st;
        dst[0] = x + (g->side - px) / 2, dst[1] = sy + st, dst[2] = px, dst[3] = sb - st;
        canvas_draw_image(canvas, g->spin[g->spin_n & 7], src, dst);
    }
}

void grid_blit(void *canvas, grid_t *g, grid_tile_t *t, int x, int y, int view_h) {
    grid_under(g);
    grid_blit_tile(canvas, g, t, x, y, view_h);
}

void grid_text(void *canvas, grid_tile_t *t, int pass, int x, int y, int w, int h, int view_h) {
    unsigned *s = pass ? t->artist : t->title;
    int *len = pass ? &t->aw : &t->tw, fit = pass ? GRID_FIT_ARTIST : GRID_FIT_TITLE;
    int rect[4];
    rect[0] = x, rect[1] = y, rect[2] = w, rect[3] = h;
    if (!(t->fit & fit)) *len = grid_fit(canvas, s, w), t->fit |= fit;
    if (*len && (view_h <= 0 || (y >= 0 && y + h <= view_h))) canvas_draw_text_in_rect(canvas, s, (unsigned)*len, rect);
}

/* A two-line grid's album at (x, y), w px wide: broken ONCE (with GRID_FIT_TITLE) into t->tl by pw_wrap, the shared line breaking (a title that fits w is
 * one line, measured once; a longer one is measured a character at a time, AWTK's width being the sum of the advances), then each line GRID_TITLE_LINE
 * under the one before in a GRID_TITLE_H rect. The canvas has the title style. */
static void grid_title2(void *canvas, grid_tile_t *t, int x, int y, int w) {
    unsigned short adv[GRID_TEXT];
    unsigned c[2], n = 0;
    int k, rect[4];
    if (!(t->fit & GRID_FIT_TITLE)) {
        while (n < GRID_TEXT - 1 && t->title[n]) n++;
        t->tl[0].start = 0, t->tl[0].len = (short)n, t->tn = n ? 1 : 0;
        if (n && grid_width(canvas, t->title, n) > w) {
            c[1] = 0;
            for (k = 0; k < (int)n; ++k) c[0] = t->title[k], adv[k] = (unsigned short)grid_width(canvas, c, 1);
            c[0] = ELLIPSIS;
            t->tn = pw_wrap(t->title, (int)n, adv, w, 2, grid_width(canvas, c, 1), t->tl);
        }
        t->fit |= GRID_FIT_TITLE;
    }
    rect[0] = x, rect[2] = w, rect[3] = GRID_TITLE_H;
    for (k = 0; k < t->tn; ++k)
        if (t->tl[k].len > 0)
            rect[1] = y + k * GRID_TITLE_LINE,
            canvas_draw_text_in_rect(canvas, t->title + t->tl[k].start, (unsigned)t->tl[k].len, rect);
}

void grid_paint_base(void *canvas, grid_t *g, int first, int last, int base, int origin_y, int view_h,
                     grid_tile_t *(*tile_of)(void *, int), void *ctx) {
    int a, pass;
    grid_under(g);
    for (a = first; a < last; ++a)
        grid_blit_tile(canvas, g, tile_of(ctx, a), grid_cell_x(a - base), grid_cell_y(g, a - base, origin_y), view_h);
    for (
        pass = 0; pass < 2;
        ++pass) { /* albums, then artists: one text style at a time, cut at the view's edges by the scroll_view's clip */
        widget_prepare_text_style(pass ? g->st_sub : g->st_title, canvas);
        for (a = first; a < last; ++a) {
            grid_tile_t *t = tile_of(ctx, a);
            int x = grid_cell_x(a - base), y = grid_cell_y(g, a - base, origin_y) + GRID_COVER + GRID_TITLE_GAP;
            if (g->lines != 2)
                grid_text(canvas, t, pass, x, y + (pass ? GRID_TITLE_H : 0), GRID_COVER,
                          pass ? GRID_SUB_H : GRID_TITLE_H, 0);
            else if (!pass)
                grid_title2(canvas, t, x, y, GRID_COVER);
            else /* the artist directly under the album's last line (the albums pass came first: tn is known) */
                grid_text(canvas, t, 1, x, y + GRID_TITLE_H + (t->tn > 1 ? GRID_TITLE_LINE : 0), GRID_COVER, GRID_SUB_H,
                          0);
        }
    }
}

void grid_paint(void *canvas, grid_t *g, int first, int last, int origin_y, int view_h,
                grid_tile_t *(*tile_of)(void *, int), void *ctx) {
    grid_paint_base(canvas, g, first, last, 0, origin_y, view_h, tile_of, ctx);
}

/* Fills x0..x1 of the rows [y0, y1) of the window with colour c (cut to the window by hand). */
static void grid_fill(void *canvas, int x0, int x1, int y0, int y1, unsigned c, int view_h) {
    if (y0 < 0) y0 = 0;
    if (y1 > view_h) y1 = view_h;
    if (y1 <= y0 || x1 <= x0) return;
    ui_fill_color(canvas, c);
    canvas_fill_rect(canvas, x0, y0, x1 - x0, y1 - y0);
}

/* The y of list row r in the content: after the section headers above it when the page has them (g->az), else r * LIST_ROW_H. */
static int grid_row_y(const grid_t *g, int r) { return g->az ? az_row_y((const az_t *)g->az, r) : r * LIST_ROW_H; }

void grid_list_paint(void *canvas, grid_t *g, void *st_title, void *st_sub, int r0, int r1, int off, int view_h,
                     int press, int shift, int chev, grid_tile_t *(*tile_of)(void *, int), void *ctx) {
    int r, pass,
        inset =
            g->az
                ? az_inset((const az_t *)g->az)
                : 0; /* the A-Z rail's footprint (patch/azlist.c): hairline end, chevron and text end move left by it */
    if (chev && !g->chev) g->chev = m1_make_chevron();
    grid_under(g);
    for (r = r0; r <= r1; ++r) {
        grid_tile_t *t = tile_of(ctx, r);
        int y = grid_row_y(g, r) - off;
        if (press == t->album) grid_fill(canvas, 0, GRID_LIST_W, y, y + LIST_ROW_H - 1, LIST_PRESS, view_h);
        grid_blit_tile(canvas, g, t, LIST_ART_X + shift, y + LIST_ART_Y, view_h);
        grid_fill(canvas, LIST_TEXT_X + shift, LIST_HAIR_END - inset, y + LIST_ROW_H - 1, y + LIST_ROW_H, LIST_HAIR,
                  view_h);
        if (chev && !t->nochev && g->chev) { /* centred on the row above its hairline, cut to the window by hand */
            grid_blit_from(canvas, g->chev, 0, 0, POD_CHEV_W, POD_CHEV_H, LIST_CHEV_X - inset,
                           y + (LIST_ROW_H - 1 - POD_CHEV_H) / 2, view_h);
        }
    }
    for (
        pass = 0; pass < 2;
        ++pass) { /* titles, then subtitles: one text style at a time, cut at the view's edges by the scroll_view's clip */
        widget_prepare_text_style(pass ? st_sub : st_title, canvas);
        for (r = r0; r <= r1; ++r)
            grid_text(canvas, tile_of(ctx, r), pass, LIST_TEXT_X + shift + (pass ? tile_of(ctx, r)->subx : 0),
                      grid_row_y(g, r) - off +
                          (pass                   ? LIST_SUB_Y
                           : tile_of(ctx, r)->mid ? (LIST_ROW_H - LIST_TITLE_H) / 2
                                                  : LIST_TITLE_Y),
                      (chev && !tile_of(ctx, r)->nochev ? LIST_TEXT_W_CHEV : LIST_TEXT_W) - shift - inset -
                          (pass ? tile_of(ctx, r)->subx : 0),
                      pass ? LIST_SUB_H : LIST_TITLE_H, 0);
    }
}

int grid_mosaic_keys(void *songs, void *albums, unsigned *key, int *miss) {
    unsigned tried[16];
    char url[80];
    int n = songs ? (int)deque_size(songs) : 0, k, i, ntried = 0, nk = 0, nofile = 0;
    for (k = 0; k < n && k < PL_SCAN && nk < 4; ++k) {
        void *r = deque_at(songs, (unsigned)k);
        unsigned own = cc_album_key(r), c;
        for (i = 0; i < ntried && tried[i] != own; ++i) {
        }
        if (i < ntried) continue; /* a later song of an album looked at: its cover is in, or there is none */
        if (ntried < 16) tried[ntried++] = own;
        c = cc_cover_key(albums, own, cc_str(r, REC_ALBUM),
                         url); /* its own file, else the library album of that name's */
        if (!*url) {
            if (own) nofile = 1; /* a key without a file: the file may be written later */
            continue;
        }
        for (i = 0; i < nk && key[i] != c; ++i) {
        }
        if (i == nk) key[nk++] = c;
    }
    if (miss) *miss = nofile;
    return nk;
}
