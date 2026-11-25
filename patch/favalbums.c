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
    unsigned k;
    if (!l || !*album) return -1;
    for (k = fa_hash(album) & (FA_SLOTS - 1); l->slot[k]; k = (k + 1) & (FA_SLOTS - 1))
        if (!cc_nocase(l->alb[l->slot[k] - 1], album)) return l->slot[k] - 1;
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
    if (!albums) return;
    n = deque_size(albums);
    t = fa_rows(albums, n, &mask);
    l = favalbums_load();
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
 * The Home shelf
 */
static void fs_refresh(void) {}

void favshelf_start(void *win) { (void)win; }
