/* Artist split: the Artists index and an artist's albums and songs when one artist field names several artists (patch/artsplit.h, docs/modules/artists.md "Split index").
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * Stateless: the index lives only in the Artists page's rows; every answer (an artist's albums, songs, an album's tap) is computed from the library's songs (cc_songs) at that moment,
 * so there is no second copy of the library to go stale. A row's songs are found by splitting each song's artist field with the shared splitter (m1_artist_split) and comparing the
 * names ASCII case-insensitively; a cheap substring test first skips the fields that cannot hold the name.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "covercache.h"
#include "libsrc.h"
#include "entries.h"
#include "home.h"
#include "artistphoto.h"
#include "labels.h"
#include "groups.h"
#include "artsplit.h"

#define AS_MAX 20000 /* distinct names kept (the Artists page's MAX_ARTISTS) */
#define AS_PER 8 /* names taken from one field */
#define AS_NAME 255 /* a row's name is cut here (the browsing record's field is 0x100 bytes) */
#define AS_EXC_MAX 64 /* names read from the card's exceptions file */
#define AS_EXC_BYTES 4096 /* the exceptions file is read up to this size */
#define AS_P(w, off) (*(char **)((char *)(w) + (off)))

static int as_fold(int c) { return c >= 'A' && c <= 'Z' ? c + 32 : c; }

/* The saved setting: on or off and the mask kept for it. Missing or empty (the default) and "1" on with the default mask, "m<n>" on with mask n, "o<n>" off keeping mask n (so a switch
 * turned off and on again keeps the separators), anything else ("0") off with the default mask. */
static void as_parse(int *on, unsigned *mask) {
    unsigned n, v = M1_SPLIT_DEFAULT;
    char *s = m1_read_file(AS_FILE, 32, &n), *p = s;
    *on = 1;
    if (s) {
        while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r') ++p;
        if (*p == 'm' || *p == 'o') {
            *on = *p == 'm';
            for (v = 0, ++p; *p >= '0' && *p <= '9' && v < 0x100000u; ++p) v = v * 10 + (unsigned)(*p - '0');
            v &= AS_ALL;
        } else if (*p && !(*p == '1' && (p[1] == 0 || p[1] == '\n' || p[1] == '\r' || p[1] == ' ')))
            *on = 0;
        free(s);
    }
    *mask = v;
}

/* The separators in force: 0 off, else the mask (an on setting with no separator splits nothing). */
unsigned as_mask(void) {
    int on;
    unsigned v;
    as_parse(&on, &v);
    return on ? v : 0;
}

/* Settings > Library > Split Artists: the switch (1 on) and the ten separator switches (bit k of the kept mask). A toggle saves first and returns the new state, or -1 when the save failed. */
int as_setting(void) {
    int on;
    unsigned v;
    as_parse(&on, &v);
    return on;
}

static int as_save(int on, unsigned mask) {
    char buf[16], d[8];
    unsigned i = 0, k = 0;
    buf[k++] = on ? 'm' : 'o';
    do d[i++] = (char)('0' + mask % 10), mask /= 10;
    while (mask && i < sizeof d);
    while (i) buf[k++] = d[--i];
    buf[k++] = '\n', buf[k] = 0;
    return home_write_atomic(AS_FILE, AS_FILE ".tmp", buf) != 0 ? -1 : on;
}

int as_toggle(void) {
    int on;
    unsigned v;
    as_parse(&on, &v);
    return as_save(!on, v);
}

int as_sep(int k) {
    int on;
    unsigned v;
    as_parse(&on, &v);
    return k >= 0 && k < AS_SEPS && (v >> k & 1);
}

int as_sep_toggle(int k) {
    int on;
    unsigned v;
    if (k < 0 || k >= AS_SEPS) return -1;
    as_parse(&on, &v);
    v ^= 1u << k;
    return as_save(on, v) < 0 ? -1 : (int)(v >> k & 1);
}

/* The splitter's options: the setting's mask and the built-in exceptions plus the card's file. */
typedef struct {
    m1_split_opts o;
    char *buf;
    const char **ex;
} as_opts_t;

static void as_opts_free(as_opts_t *a) {
    free(a->buf);
    free((void *)a->ex);
    a->buf = (char *)0, a->ex = (const char **)0;
}

/* The options for this mask filled (the caller as_opts_free's them). */
static void as_opts_mask(as_opts_t *a, unsigned mask) {
    const char *const *b = m1_artist_split_exceptions();
    unsigned nb = 0, ne, n = 0, i;
    memset(a, 0, sizeof *a);
    a->o.mask = mask;
    a->o.except = b;
    while (b[nb]) ++nb;
    a->ex = calloc(nb + AS_EXC_MAX + 1, sizeof *a->ex);
    if (!a->ex) return; /* the built-in names alone */
    for (ne = 0; ne < nb; ++ne) a->ex[ne] = b[ne];
    a->buf = m1_read_file(AS_EXCEPTIONS, AS_EXC_BYTES, &n);
    for (i = 0; a->buf && i < n && ne < nb + AS_EXC_MAX;) {
        unsigned s = i, e;
        while (i < n && a->buf[i] != '\n') ++i;
        e = i;
        if (i < n) a->buf[i++] = 0;
        while (s < e && (a->buf[s] == ' ' || a->buf[s] == '\t')) ++s;
        while (e > s && (a->buf[e - 1] == ' ' || a->buf[e - 1] == '\t' || a->buf[e - 1] == '\r')) a->buf[--e] = 0;
        if (e > s && a->buf[s] != '#') a->ex[ne++] = a->buf + s;
    }
    a->o.except = a->ex;
}

/* 1 with the options filled (the caller as_opts_free's them), 0 when the setting is off. */
static int as_opts(as_opts_t *a) {
    unsigned mask = as_mask();
    memset(a, 0, sizeof *a);
    if (!mask) return 0;
    as_opts_mask(a, mask);
    return 1;
}

/* The Home photo pass's session: the options (the mask and the exceptions file) read once for the pass, not once per album. as_session(1) opens it (1 when the setting is on), as_session(0) ends it. */
static as_opts_t as_sess __attribute__((section(".scratch")));
static int as_sess_on __attribute__((section(".scratch")));

int as_session(int open) {
    if (as_sess_on) as_opts_free(&as_sess), as_sess_on = 0;
    if (open) as_sess_on = as_opts(&as_sess);
    return as_sess_on;
}

/* With a session open, the first name of an artist field into out (n bytes): 1 when there is one that fits. */
int as_lead(const char *field, char *out, unsigned n) {
    m1_artist_span sp[1];
    if (!as_sess_on || !field || m1_artist_split(field, sp, 1, &as_sess.o) < 1 || sp[0].n >= n) return 0;
    memcpy(out, sp[0].p, sp[0].n);
    out[sp[0].n] = 0;
    return 1;
}

static int as_blank(const char *f) {
    for (; *f; ++f)
        if (*f != ' ' && *f != '\t') return 0;
    return 1;
}

static int as_eq(const char *a, unsigned an, const char *b, unsigned bn) {
    unsigned i;
    if (an != bn) return 0;
    for (i = 0; i < an; ++i)
        if (as_fold((unsigned char)a[i]) != as_fold((unsigned char)b[i])) return 0;
    return 1;
}

static unsigned as_hash(const char *p, unsigned n) {
    unsigned h = 2166136261u, i;
    for (i = 0; i < n; ++i) h = (h ^ (unsigned)as_fold((unsigned char)p[i])) * 16777619u;
    return h;
}

/* 1 when the n bytes at `field` hold `name` somewhere (ASCII case folded): the cheap test before a field is split. */
static int as_hasn(const char *field, unsigned n, const char *name, unsigned nn) {
    unsigned i;
    int first, last;
    if (!nn) return 1;
    first = as_fold((unsigned char)name[0]), last = as_fold((unsigned char)name[nn - 1]);
    for (; n >= nn; ++field, --n) { /* the first and last bytes before the rest */
        if (as_fold((unsigned char)field[0]) != first || as_fold((unsigned char)field[nn - 1]) != last) continue;
        for (i = 1; i < nn - 1 && as_fold((unsigned char)field[i]) == as_fold((unsigned char)name[i]); ++i) {
        }
        if (i >= nn - 1) return 1;
    }
    return 0;
}

static int as_has(const char *field, const char *name, unsigned nn) { return as_hasn(field, strlen(field), name, nn); }

/* ------------------------------------------------------------------------------------------------------------------------------------------
 * A file's names, the one rule of the index (docs/modules/artists.md "Split index"): its name set's track side (patch/labels.h lb_names: ARTISTS), else its artist field. A side's names
 * are taken as they are; a side of one value (LB_SPLIT) is split as the sections split it (side_o: the separators plus the comma); the field with the Split Artists separators (field_o).
 */

typedef struct {
    const char *p; /* the side (n bytes, no NUL at its end) or the field */
    unsigned n;
    int side;
} as_src_t;

/* The source of a file's names (path NULL: the field alone). The side points into the labels table: valid while the caller holds it (lb_acquire). */
static void as_src(const char *path, const char *field, as_src_t *s) {
    const char *t = path ? lb_names(path) : (const char *)0;
    if (t && *t && *t != LB_SEP_SIDE) {
        for (s->n = 0; t[s->n] && t[s->n] != LB_SEP_SIDE; ++s->n) {
        }
        s->p = t, s->side = 1;
        return;
    }
    s->p = field ? field : "", s->n = strlen(s->p), s->side = 0;
}

/* The source's names into sp (at most AS_PER), each a span into the source or, for a side to split, into buf (LB_NAMES bytes). 0: none (Unknown Artist). */
static int as_split_src(const as_src_t *s, const m1_split_opts *side_o, const m1_split_opts *field_o, char *buf,
                        m1_artist_span *sp) {
    unsigned i = 0, e, n = s->n;
    int k = 0;
    if (s->side && *s->p != LB_SPLIT) {
        while (i < n && k < AS_PER) {
            for (e = i; e < n && s->p[e] != LB_SEP_NAME; ++e) {
            }
            if (e > i) sp[k].p = s->p + i, sp[k].n = e - i, ++k;
            i = e + 1;
        }
        return k;
    }
    if (s->side) {
        if (--n >= LB_NAMES) n = LB_NAMES - 1;
        memcpy(buf, s->p + 1, n);
        buf[n] = 0;
    }
    if (as_blank(s->side ? buf : s->p)) return 0;
    k = m1_artist_split(s->side ? buf : s->p, sp, AS_PER, s->side ? side_o : field_o);
    return k > 0 ? k : 0;
}

static unsigned as_skey(const char *p, unsigned n);

/* 1 when the file names `name` (nn bytes) by the rule: key 0 compares as as_rows merges (as_eq), else by artist key (ap_key; name is then as_bare's). The cheap test first. Table held. */
static int as_names_file(void *rec, const char *name, unsigned nn, unsigned key, const m1_split_opts *side_o,
                         const m1_split_opts *field_o) {
    as_src_t s;
    char b[LB_NAMES];
    m1_artist_span sp[AS_PER];
    int c, i;
    as_src(cc_str(rec, REC_PATH), cc_str(rec, REC_ARTIST), &s);
    if (!as_hasn(s.p, s.n, name, nn)) return 0;
    c = as_split_src(&s, side_o, field_o, b, sp);
    for (i = 0; i < c; ++i)
        if (key ? as_skey(sp[i].p, sp[i].n) == key : as_eq(sp[i].p, sp[i].n, name, nn)) return 1;
    return 0;
}

/* Kept copies of names split from a temporary buffer while as_rows runs: blocks freed together. */
#define AS_BLK 4096
typedef struct as_blk {
    struct as_blk *next;
    unsigned used;
    char d[AS_BLK];
} as_blk_t;

static const char *as_keep(as_blk_t **a, const char *p, unsigned n) {
    if (n > AS_BLK) n = AS_BLK;
    if (!*a || (*a)->used + n > AS_BLK) {
        as_blk_t *b = calloc(1, sizeof *b);
        if (!b) return (const char *)0;
        b->next = *a, *a = b;
    }
    memcpy((*a)->d + (*a)->used, p, n);
    (*a)->used += n;
    return (*a)->d + (*a)->used - n;
}

static void as_keep_free(as_blk_t *a) {
    while (a) {
        as_blk_t *n = a->next;
        free(a);
        a = n;
    }
}

static void *as_new(void) {
    void *q = _create_deque("stSongInfo");
    if (q) deque_init(q);
    return q;
}

int as_is_row(void *rec) { return rec && I(rec, REC_CLASS) == AS_MARK; }

const char *as_row_name(void *row, int *unknown) {
    *unknown = I(row, REC_ID) == -1;
    return cc_str(row, REC_TITLE);
}

/* One row: the name (cut to AS_NAME bytes, not inside a character) as title and artist, class AS_MARK. */
static int as_push_row(void *q, const char *p, unsigned n, int id) {
    unsigned rec[REC_SIZE / 4], before = deque_size(q);
    char name[AS_NAME + 1];
    if (n > AS_NAME) {
        n = AS_NAME;
        while (n && ((unsigned char)p[n] & 0xc0) == 0x80) --n;
    }
    memcpy(name, p, n);
    name[n] = 0;
    memset(rec, 0, sizeof rec);
    I(rec, REC_ID) = id;
    AS_P(rec, REC_TITLE) = name;
    AS_P(rec, REC_ARTIST) = name;
    I(rec, REC_TYPE) = 4;
    I(rec, REC_CLASS) = AS_MARK;
    _deque_push_back(q, rec); /* the stock copy: the record, then every string */
    return deque_size(q) > before;
}

/* The rule's two splitters when the setting is on (1; the caller as_opts_free's a): the field's (the setting's) in a->o, a side's (with the comma) in side. 0 when off. */
static int as_rule(as_opts_t *a, m1_split_opts *side) {
    if (!as_opts(a)) return 0;
    *side = a->o, side->mask |= M1_SPLIT_COMMA;
    return 1;
}

/* A one-row deque (the caller destroys it) for the first name of a file (its name tags, else its artist field), as the Artists page's row of that name: Now Playing's "Look up artist". NULL
 * when the setting is off, the file has no name or there is no memory (the caller then keeps the stock behaviour). */
void *as_first_row(const char *field, const char *path) {
    as_opts_t op;
    m1_split_opts so;
    as_src_t s;
    char b[LB_NAMES];
    m1_artist_span sp[AS_PER];
    void *q = (void *)0;
    if (!as_rule(&op, &so)) return (void *)0;
    lb_acquire();
    as_src(path, field, &s);
    if (as_split_src(&s, &so, &op.o, b, sp) > 0 && (q = as_new()) && !as_push_row(q, sp[0].p, sp[0].n, 1))
        deque_destroy(q), q = (void *)0;
    lb_release();
    as_opts_free(&op);
    return q;
}

void *as_rows(void) {
    as_opts_t op;
    m1_split_opts so;
    as_src_t s;
    as_blk_t *kept = (as_blk_t *)0;
    char b[LB_NAMES];
    void *all, *out = (void *)0;
    unsigned n, i, k, capn, tsize, nn = 0, unk = 0, bad = 0, *tab = (unsigned *)0;
    m1_artist_span *nm = (m1_artist_span *)0, sp[AS_PER];
    if (!as_rule(&op, &so)) return (void *)0;
    lb_acquire(); /* (the name spans point into the table until the rows are copied) */
    all = cc_songs();
    if (!all) {
        lb_release();
        as_opts_free(&op);
        return (void *)0;
    }
    n = deque_size(all);
    capn = n >= AS_MAX / AS_PER ? AS_MAX : n * AS_PER + 1; /* a file names up to AS_PER */
    for (tsize = 64; tsize < capn * 2; tsize <<= 1) {
    }
    tab = calloc(tsize, sizeof *tab);
    nm = calloc(capn, sizeof *nm);
    if (tab && nm) {
        for (i = 0; i < n && !bad; ++i) {
            void *rec = deque_at(all, i);
            int c;
            as_src(cc_str(rec, REC_PATH), cc_str(rec, REC_ARTIST), &s);
            c = as_split_src(&s, &so, &op.o, b, sp);
            if (c <= 0) {
                unk = 1;
                continue;
            }
            for (k = 0; k < (unsigned)c; ++k) {
                unsigned j = as_hash(sp[k].p, sp[k].n) & (tsize - 1);
                while (tab[j] && !as_eq(nm[tab[j] - 1].p, nm[tab[j] - 1].n, sp[k].p, sp[k].n))
                    j = (j + 1) & (tsize - 1);
                if (tab[j] || nn >= capn || nn >= AS_MAX) continue; /* the first spelling seen stays */
                if (sp[k].p >= b && sp[k].p < b + sizeof b && !(sp[k].p = as_keep(&kept, sp[k].p, sp[k].n))) {
                    bad = 1; /* a split side's name is in b: kept */
                    break;
                }
                nm[nn] = sp[k], tab[j] = ++nn;
            }
        }
        out = bad ? (void *)0 : as_new();
        for (i = 0; out && i < nn; ++i)
            if (!as_push_row(out, nm[i].p, nm[i].n, (int)i + 1)) break;
        if (out && (deque_size(out) < nn || (unk && !as_push_row(out, "Unknown Artist", 14, -1)))) {
            deque_destroy(out);
            out = (void *)0;
        }
        if (out && !deque_size(out)) deque_destroy(out), out = (void *)0;
    }
    lb_release();
    as_keep_free(kept);
    free(tab);
    free(nm);
    deque_destroy(all);
    as_opts_free(&op);
    return out;
}

static const char *as_bare(const char *s, unsigned *n);

/* The artist's songs: copies of the library's records (a deque the caller destroys), or NULL when none or no memory. A song is his when the rule names him (as as_rows, so every row has
 * songs); Unknown Artist's are those it names no one. With Split Artists off only a group's Members record reaches here (patch/albums.c al_member): the rule then splits with the
 * sections' separators and compares artist keys, as the sections name a track's artists. */
static void *as_tracks(const char *name, int unknown) {
    as_opts_t op;
    m1_split_opts so;
    as_src_t s;
    char b[LB_NAMES];
    m1_artist_span sp[AS_PER];
    void *all, *res;
    unsigned n, i, nn = unknown ? 0 : strlen(name), key = 0, v;
    const char *bare = name;
    int on;
    if (!as_rule(&op, &so)) { /* off: a Members record (its name by artist key) */
        if (unknown || !(key = ap_key(name))) return (void *)0;
        as_parse(&on, &v);
        as_opts_mask(&op, v | M1_SPLIT_COMMA);
        so = op.o;
        bare = as_bare(name, &nn);
    }
    lb_acquire();
    all = cc_songs();
    res = all ? as_new() : (void *)0;
    n = all ? deque_size(all) : 0;
    for (i = 0; res && i < n; ++i) {
        void *rec = deque_at(all, i);
        int hit;
        if (unknown) {
            as_src(cc_str(rec, REC_PATH), cc_str(rec, REC_ARTIST), &s);
            hit = as_split_src(&s, &so, &op.o, b, sp) <= 0;
        } else
            hit = as_names_file(rec, bare, nn, key, &so, &op.o);
        if (hit) _deque_push_back(res, rec);
    }
    if (all) deque_destroy(all);
    lb_release();
    as_opts_free(&op);
    if (res && !deque_size(res)) deque_destroy(res), res = (void *)0;
    return res;
}

int as_fill(const char *name, int unknown) {
    void *res = as_tracks(name, unknown), *dst = *(void **)PDEQ_SHOWLIST;
    unsigned n = res ? deque_size(res) : 0;
    if (dst) deque_clear(dst);
    if (dst && n && !lib_deque_swap(dst, res)) deque_assign(dst, res);
    if (res) deque_destroy(res);
    return dst ? (int)n : 0;
}

void *as_load(void *row) {
    unsigned rec[REC_SIZE / 4], card[REC_SIZE / 4];
    int unknown;
    const char *name = as_row_name(row, &unknown);
    memset(rec, 0, sizeof rec), memset(card, 0, sizeof card);
    I(rec, REC_ID) = unknown ? -1 : 1;
    AS_P(rec, REC_TITLE) = AS_P(rec, REC_ARTIST) = (char *)name;
    I(rec, REC_TYPE) = 4;
    loadAlbumList(CLASS_ARTISTS,
                  rec); /* the browsing record as the stock artist page leaves it (its albums are not used) */
    I(card, REC_ID) = ID_ALL_SONGS;
    AS_P(card, REC_ALBUM) = "local_allsong";
    AS_P(card, REC_ARTIST) = (char *)name;
    I(card, REC_TYPE) = 4;
    loadAlbumdetailList(CLASS_ARTIST_ALBUMS, card); /* classinfo[0] = 0xff11, the all-songs flag set */
    return as_fill(name, unknown) ? *(void **)PDEQ_SHOWLIST : (void *)0;
}

int as_albums(void *row, int keep_card, void **albums, unsigned **keys) {
    int unknown;
    const char *name = as_row_name(row, &unknown);
    void *tr = as_tracks(name, unknown), *lib, *res = (void *)0;
    unsigned nt = tr ? deque_size(tr) : 0, nl, i, j, tsize, n, card, *tab;
    *albums = (void *)0, *keys = (unsigned *)0;
    if (!tr) return 0;
    lib = cc_albums();
    for (tsize = 16; tsize < nt * 2; tsize <<= 1) {
    }
    tab = lib ? calloc(tsize, sizeof *tab) : (unsigned *)0;
    for (i = 0; tab && i < nt;
         ++i) { /* the albums the songs name (ASCII case folded, as the library's one row per album name) */
        const char *a = cc_str(deque_at(tr, i), REC_ALBUM);
        j = as_hash(a, strlen(a)) & (tsize - 1);
        while (tab[j] && cc_nocase(cc_str(deque_at(tr, tab[j] - 1), REC_ALBUM), a)) j = (j + 1) & (tsize - 1);
        if (!tab[j] && *a) tab[j] = i + 1;
    }
    nl = lib ? deque_size(lib) : 0;
    if (tab) res = as_new();
    for (i = 0; res && i < nl; ++i) {
        void *r = deque_at(lib, i);
        const char *a = cc_str(r, REC_ALBUM);
        if (I(r, REC_ID) == -1 || !*a) continue; /* "Unknown Album": its songs are in All Songs only */
        j = as_hash(a, strlen(a)) & (tsize - 1);
        while (tab[j] && cc_nocase(cc_str(deque_at(tr, tab[j] - 1), REC_ALBUM), a)) j = (j + 1) & (tsize - 1);
        if (tab[j]) _deque_push_back(res, r);
    }
    free(tab);
    if (lib) deque_destroy(lib);
    deque_destroy(tr);
    if (!res) return 0;
    n = deque_size(res);
    { /* the All Songs record always ends the list (the stock list does: Cover Flow's Songs button reads it); it counts only when kept and with two albums or more (or none, so the page has a tile that opens his songs) */
        unsigned rec[REC_SIZE / 4];
        memset(rec, 0, sizeof rec);
        I(rec, REC_ID) = ID_ALL_SONGS;
        AS_P(rec, REC_ALBUM) = "local_allsong";
        AS_P(rec, REC_ARTIST) = (char *)name;
        I(rec, REC_TYPE) = 4;
        _deque_push_back(res, rec);
    }
    card = keep_card && (n >= 2 || !n); /* with no named album the card is the only route to his songs */
    *albums = res;
    if (n + card) *keys = calloc(n + card, sizeof **keys); /* none: each album keys itself */
    for (i = 0; *keys && i < n; ++i) (*keys)[i] = cc_album_key(deque_at(res, i));
    return (int)(n + card);
}

int as_open_album(void *row, int index) {
    void *albums;
    unsigned *keys;
    char name[AS_NAME + 1];
    int n = as_albums(row, 0, &albums, &keys), r = -1;
    if (index >= 0 && index < n) {
        const char *a = cc_str(deque_at(albums, (unsigned)index), REC_ALBUM);
        unsigned i;
        for (i = 0; a[i] && i < AS_NAME; ++i) name[i] = a[i];
        name[i] = 0;
        r = cc_find_album(name);
    }
    if (albums) deque_destroy(albums);
    free(keys);
    return r >= 0 ? cc_open_album((void *)0, 0, r) : -1;
}

/* ------------------------------------------------------------------------------------------------------------------------------------------
 * The artist page's sections (docs/modules/artists.md "Sections"): every name is compared by its artist key (ap_key), whatever the setting.
 */

#define AS_GR 64 /* groups and aliases of one artist taken from groups.txt */

/* The key of n bytes of a name. */
static unsigned as_skey(const char *p, unsigned n) {
    char b[AS_NAME + 1];
    if (n > AS_NAME) n = AS_NAME;
    memcpy(b, p, n);
    b[n] = 0;
    return ap_key(b);
}

static char *as_dup(const char *p, unsigned n) {
    char *s = calloc(n + 1, 1);
    if (s) memcpy(s, p, n);
    return s;
}

/* The name without leading white space and a leading "The " (ap_key's rule), *n its length without trailing white space: what the cheap test looks for. */
static const char *as_bare(const char *s, unsigned *n) {
    unsigned e;
    while (*s == ' ' || *s == '\t') ++s;
    if (as_fold((unsigned char)s[0]) == 't' && as_fold((unsigned char)s[1]) == 'h' &&
        as_fold((unsigned char)s[2]) == 'e' && s[3] == ' ') {
        const char *q = s + 4;
        while (*q == ' ' || *q == '\t') ++q;
        if (*q) s = q;
    }
    for (e = strlen(s); e && (s[e - 1] == ' ' || s[e - 1] == '\t'); --e) {
    }
    *n = e;
    return s;
}

/* The keys (at most AS_PER, blank names left out) of a name set's side (n > 0 bytes: names joined by LB_SEP_NAME, or LB_SPLIT and one value to split) or, side NULL, of an artist field (split). */
static int as_keys(const char *side, unsigned n, const char *field, const m1_split_opts *o, unsigned *out) {
    char b[LB_NAMES];
    m1_artist_span sp[AS_PER];
    as_src_t s;
    int c, i, k = 0;
    s.p = side ? side : field, s.n = side ? n : strlen(field), s.side = side != (const char *)0;
    c = as_split_src(&s, o, o, b, sp);
    for (i = 0; i < c; ++i)
        if ((out[k] = as_skey(sp[i].p, sp[i].n)) != 0) ++k;
    return k;
}

static int as_in(unsigned k, const unsigned *v, int n) {
    while (n-- > 0)
        if (v[n] == k) return 1;
    return 0;
}

/* An album's section by its album artists' keys (a[na]), AS_NSEC when they do not place it (a track may still: Appears on). */
static int as_class(const unsigned *a, int na, unsigned k, const unsigned *grp, int ng, const unsigned *ali, int nal) {
    int i, self = 0, other = 0;
    for (i = 0; i < na; ++i)
        if (a[i] == k)
            self = 1;
        else
            other = 1;
    if (self) return other ? AS_SEC_COLLAB : AS_SEC_ALBUMS;
    for (i = 0; i < na; ++i)
        if (as_in(a[i], grp, ng)) return AS_SEC_GROUPS;
    for (i = 0; i < na; ++i)
        if (as_in(a[i], ali, nal)) return AS_SEC_AKA;
    return AS_NSEC;
}

/* An album name's filter bit (0..255): its length and its first and last bytes, ASCII case folded (cc_nocase's equality keeps all three). */
static unsigned as_bloom(const char *a, unsigned n) {
    return (n * 31u + (unsigned)as_fold((unsigned char)a[0]) * 7u + (unsigned)as_fold((unsigned char)a[n - 1])) & 255u;
}

/* The slot of album name a in the open-addressed table of the library's rows (tab[slot] = row + 1, 0 = not there). */
static unsigned as_slot(void *lib, const unsigned *tab, unsigned mask, const char *a) {
    unsigned j = as_hash(a, strlen(a)) & mask;
    while (tab[j] && cc_nocase(cc_str(deque_at(lib, tab[j] - 1), REC_ALBUM), a)) j = (j + 1) & mask;
    return j;
}

/* One row of the result: the record copied (the stock copy), and its key, library row, year and section. */
static int as_put(void *res, as_sect_t *o, void *rec, unsigned key, unsigned lrow, unsigned year, int sec) {
    unsigned i = deque_size(res);
    _deque_push_back(res, rec);
    if (deque_size(res) != i + 1) return 0;
    o->keys[i] = key, o->lrow[i] = lrow, o->years[i] = year, o->sec[i] = (unsigned char)sec;
    return 1;
}

void as_sect_free(as_sect_t *s) {
    unsigned i;
    if (s->albums) deque_destroy(s->albums);
    free(s->keys);
    free(s->lrow);
    free(s->years);
    free(s->sec);
    for (i = 0; s->members && i < s->nmem; ++i) free(s->members[i]);
    free(s->members);
    memset(s, 0, sizeof *s);
}

void as_sect_order(unsigned *order, const unsigned char *sec, unsigned n) {
    unsigned *tmp = n ? (unsigned *)calloc(n, sizeof *tmp) : (unsigned *)0, i, j, k = 0, r;
    int s;
    if (!tmp) { /* no memory: a stable insertion sort by the same key (the section, then the row for the Members and All Songs records), in place */
        for (i = 1; i < n; ++i) {
            for (r = order[i], j = i; j; --j) {
                k = order[j - 1];
                if (sec[k] < sec[r] ||
                    (sec[k] == sec[r] && (!(sec[r] == AS_SEC_MEMBERS || sec[r] == AS_SEC_ALL) || k < r)))
                    break;
                order[j] = k;
            }
            order[j] = r;
        }
        return;
    }
    for (s = 0; s < AS_NSEC; ++s)
        for (i = 0; i < n; ++i) {
            r = s == AS_SEC_MEMBERS || s == AS_SEC_ALL
                    ? i
                    : order[i]; /* the Members and All Songs records keep their own order */
            if (sec[r] == s) tmp[k++] = r;
        }
    if (k == n) memcpy(order, tmp, n * sizeof *tmp);
    free(tmp);
}

int as_sectioned(void *rec, unsigned scope) {
    return scope == CLASS_ARTISTS && *(volatile int *)ARTIST_TYPE != 1 && rec && I(rec, REC_ID) != -1;
}

/* The stamp's words: groups.txt's and the labels table's size, mtime and nanoseconds (0 when absent; struct stat, MIPS o32: st_size at +0x30, st_mtime at +0x40, nanoseconds at +0x44), the
 * labels' clears, the setting (on, mask), the library's album rows (count, cover keys hashed in order: lrow stays good). */
static void as_stamp_of(void *lib, int on, unsigned mask, unsigned *st) {
    static const char *const path[2] = {GR_FILE, LB_FILE};
    unsigned s[40], i, n = lib ? deque_size(lib) : 0, h = 0;
    for (i = 0; i < 2; ++i) {
        memset(s, 0, sizeof s);
        if (__xstat(3, path[i], s) != 0) memset(s, 0, sizeof s);
        st[3 * i] = s[0x30 / 4], st[3 * i + 1] = s[0x40 / 4], st[3 * i + 2] = s[0x44 / 4];
    }
    for (i = 0; i < n; ++i) h = h * 31 + cc_album_key(deque_at(lib, i));
    st[6] = lb_epoch(), st[7] = (unsigned)on, st[8] = mask, st[9] = n, st[10] = h;
}

int as_sect_stamp(unsigned st[AS_STAMP]) {
    int on;
    unsigned v;
    void *lib = cc_albums();
    if (!lib && cc_list_failed()) return 0;
    as_parse(&on, &v);
    as_stamp_of(lib, on, v, st);
    if (lib) deque_destroy(lib);
    return 1;
}

int as_sections(const char *name, as_sect_t *out) {
    as_opts_t op, rows;
    m1_artist_span sp[AS_PER];
    const m1_split_opts *ro; /* the members' splitter: on, the setting's (rows); off, the sections' (op) */
    const char *mem[GR_PER], *mb[GR_PER], *nm;
    char *mname[GR_PER];
    unsigned char named[GR_PER];
    unsigned k = ap_key(name), grp[AS_GR], ali[AS_GR], ak[AS_PER], mk[GR_PER], mbn[GR_PER], nn, v, nl = 0, ns, i, j,
             cap, tsize, bloom[8], *tab = (unsigned *)0, *year = (unsigned *)0;
    unsigned char *place = (unsigned char *)0;
    int ng, na, nmem, left = 0, on, c, m, s, bad = 0;
    void *lib = (void *)0, *songs = (void *)0, *res = (void *)0;
    memset(out, 0, sizeof *out);
    if (!k) return -1; /* Unknown Artist: no name to key */
    nm = as_bare(name, &nn);
    as_parse(&on, &v);
    as_opts_mask(&op, v | M1_SPLIT_COMMA);
    memset(&rows, 0, sizeof rows);
    memset(mname, 0, sizeof mname);
    memset(named, 0, sizeof named);
    gr_load();
    ng = gr_groups_of(k, grp, AS_GR);
    na = gr_aliases_of(k, ali, AS_GR);
    nmem = gr_members_of(k, mem, GR_PER);
    for (m = 0; m < nmem; ++m) mk[m] = ap_key(mem[m]), mb[m] = as_bare(mem[m], &mbn[m]);
    if (nmem &&
        on) /* a member is listed when the library names him: Split Artists on, a split row (the setting's own options, as as_rows), else a stock row, else an artist field (split) or a name tag */
        as_opts_mask(&rows, v), left = nmem;
    else if (nmem &&
             loadLocalClassList(CLASS_ARTISTS) >
                 0) { /* off: the stock Artists rows (read before the album and song lists replace *pdeq_showlist) */
        void *al = *(void **)PDEQ_SHOWLIST;
        unsigned n = al ? deque_size(al) : 0;
        for (j = 0; j < n && !bad; ++j) {
            void *r = deque_at(al, j);
            const char *t = cc_str(r, REC_TITLE);
            unsigned rk = I(r, REC_ID) == -1 ? 0 : ap_key(t);
            for (m = 0; rk && m < nmem; ++m)
                if (!mname[m] && mk[m] == rk && !(mname[m] = as_dup(t, strlen(t)))) bad = 1;
        }
    }
    if (nmem &&
        !on) /* off: a member with no stock row (only collaborations) is still looked for in the artist fields, split as the sections split them */
        for (m = 0; m < nmem; ++m) left += !mname[m];
    ro = on ? &rows.o : &op.o; /* (op's own, not a copy of it: both are freed below) */
    lb_acquire();
    lib = bad ? (void *)0 : cc_albums();
    if (bad || (!lib && cc_list_failed())) goto done;
    nl = lib ? deque_size(lib) : 0;
    as_stamp_of(lib, on, v, out->stamp);
    for (tsize = 16; tsize < nl * 2; tsize <<= 1) {
    }
    tab = calloc(tsize, sizeof *tab);
    place = calloc(nl + 1, 1);
    year = calloc(nl + 1, sizeof *year);
    if (!tab || !place || !year) goto done;
    for (
        i = 0; i < nl;
        ++i) { /* the album pass: each album's album artists (its first track's tags, else its artist field split), its section when they place it */
        void *r = deque_at(lib, i);
        const char *a = cc_str(r, REC_ALBUM), *t;
        place[i] = AS_NSEC;
        if (I(r, REC_ID) == -1 || !*a) continue; /* "Unknown Album": its songs are in All Songs only */
        j = as_slot(lib, tab, tsize - 1, a);
        if (tab[j]) continue;
        tab[j] = i + 1;
        t = lb_names(cc_str(r, REC_PATH));
        if (t && (t = strchr(t, LB_SEP_SIDE)) != (const char *)0 && *++t)
            c = as_keys(t, strlen(t), (const char *)0, &op.o, ak);
        else
            c = as_keys((const char *)0, 0, cc_str(r, REC_ARTIST), &op.o, ak);
        place[i] = (unsigned char)as_class(ak, c, k, grp, ng, ali, na);
        for (m = 0; left && m < nmem; ++m) named[m] |= as_in(mk[m], ak, c); /* a member an album artist names */
    }
    songs = cc_songs();
    if (!songs && cc_list_failed()) goto done;
    ns = songs ? deque_size(songs) : 0;
    for (
        i = 0; i < ns && !bad;
        ++i) { /* the song pass: an album its album artists did not place marked by a track naming him (Appears on), the split rows of members */
        void *r = deque_at(songs, i);
        const char *a = cc_str(r, REC_ALBUM), *t, *f;
        unsigned at, tn = 0;
        for (m = 0; left && m < nmem; ++m) {
            f = cc_str(r, REC_ARTIST);
            if (mname[m] || !as_has(f, mb[m], mbn[m]) || as_blank(f)) continue;
            c = m1_artist_split(f, sp, AS_PER, ro);
            for (s = 0; s < c; ++s)
                if (as_skey(sp[s].p, sp[s].n) == mk[m]) {
                    if (!(mname[m] = as_dup(sp[s].p, sp[s].n))) bad = 1;
                    --left;
                    break;
                }
        }
        if (!*a) continue;
        t = lb_names(
            cc_str(r, REC_PATH)); /* the cheap test first: the album is looked up only for a track that may name him */
        if (t && *t != LB_SEP_SIDE)
            for (tn = 0; t[tn] && t[tn] != LB_SEP_SIDE; ++tn) {
            }
        else
            t = (const char *)0;
        for (m = 0; t && left && m < nmem; ++m) /* a member the track's tags name: the cheap test first */
            if (!mname[m] && !named[m] && as_has(t, mb[m], mbn[m])) {
                c = as_keys(t, tn, (const char *)0, &op.o, ak);
                for (s = 0; s < nmem; ++s) named[s] |= as_in(mk[s], ak, c);
                break;
            }
        f = t ? t : cc_str(r, REC_ARTIST);
        if (!as_has(f, nm, nn) || !tab[j = as_slot(lib, tab, tsize - 1, a)] || place[at = tab[j] - 1] != AS_NSEC)
            continue; /* or placed already */
        c = t ? as_keys(t, tn, (const char *)0, &op.o, ak) : as_keys((const char *)0, 0, f, &op.o, ak);
        if (as_in(k, ak, c)) place[at] = AS_SEC_APPEARS;
    }
    for (m = 0; !bad && m < nmem; ++m) /* named by tags only: the spelling groups.txt gives */
        if (!mname[m] && named[m] && !(mname[m] = as_dup(mem[m], strlen(mem[m])))) bad = 1;
    if (bad) goto done;
    memset(bloom, 0, sizeof bloom);
    for (i = 0; i < nl; ++i)
        if (place[i] != AS_NSEC) {
            const char *a = cc_str(deque_at(lib, i), REC_ALBUM);
            j = as_bloom(a, strlen(a));
            bloom[(j >> 5) & 7] |= 1u << (j & 31);
        }
    for (
        i = 0; i < ns;
        ++i) { /* the placed albums' years: the earliest year tag (1000..2999) of all their songs (cc_album_years' rule), a song's album looked up only when the filter lets it by */
        void *r = deque_at(songs, i);
        const char *a = cc_str(r, REC_ALBUM);
        int y = I(r, REC_YEAR);
        unsigned at;
        if (y < 1000 || y > 2999 || !*a) continue;
        j = as_bloom(a, strlen(a));
        if (!(bloom[(j >> 5) & 7] & 1u << (j & 31)) || !tab[j = as_slot(lib, tab, tsize - 1, a)] ||
            place[at = tab[j] - 1] == AS_NSEC)
            continue;
        if (!year[at] || (unsigned)y < year[at]) year[at] = (unsigned)y;
    }
    for (m = 0, j = 0; m < nmem; ++m) j += mname[m] != (char *)0;
    cap = j + nl + 1;
    out->keys = calloc(cap, sizeof *out->keys);
    out->lrow = calloc(cap, sizeof *out->lrow);
    out->years = calloc(cap, sizeof *out->years);
    out->sec = calloc(cap, 1);
    out->members = calloc(j + 1, sizeof *out->members);
    if (!out->keys || !out->lrow || !out->years || !out->sec || !out->members || !(res = as_new())) goto done;
    for (m = 0; m < nmem; ++m) { /* the Members records: each an artist row as as_rows makes it */
        if (!mname[m]) continue;
        if (!as_push_row(res, mname[m], strlen(mname[m]), (int)out->nmem + 1)) goto done;
        j = deque_size(res) - 1;
        out->keys[j] = 0, out->lrow[j] = (unsigned)-1, out->years[j] = 0, out->sec[j] = AS_SEC_MEMBERS;
        out->members[out->nmem++] = mname[m], mname[m] = (char *)0;
    }
    for (s = AS_SEC_ALBUMS; s < AS_SEC_ALL; ++s)
        for (i = 0; i < nl; ++i)
            if (place[i] == s && !as_put(res, out, deque_at(lib, i), cc_album_key(deque_at(lib, i)), i, year[i], s))
                goto done;
    { /* the All Songs record ends the list, as as_albums' */
        unsigned rec[REC_SIZE / 4];
        memset(rec, 0, sizeof rec);
        I(rec, REC_ID) = ID_ALL_SONGS;
        AS_P(rec, REC_ALBUM) = "local_allsong";
        AS_P(rec, REC_ARTIST) = (char *)name;
        I(rec, REC_TYPE) = 4;
        if (!as_put(res, out, rec, 0, (unsigned)-1, 0, AS_SEC_ALL)) goto done;
    }
    out->albums = res, res = (void *)0;
    out->n = deque_size(out->albums);
done:
    lb_release();
    if (res) deque_destroy(res);
    if (lib) deque_destroy(lib);
    if (songs) deque_destroy(songs);
    free(tab);
    free(place);
    free(year);
    for (m = 0; m < GR_PER; ++m) free(mname[m]);
    as_opts_free(&op);
    as_opts_free(&rows);
    if (!out->albums) {
        as_sect_free(out);
        return -1;
    }
    return (int)out->n;
}
