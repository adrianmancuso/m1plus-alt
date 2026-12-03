/* Unheard: the seen record and the list (patch/unheard.h, docs/modules/listens.md).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * seen is "<unix time>\t<title>\n" per album, appended: when the album was first seen. An album is unheard when it was first seen after the listening log began
 * (the time is past #SINCE) and has not been heard since: no heard record, or none heard and not marked heard, or marked unheard after the last time heard. The first
 * update on a card (seen holds nothing), and any within UH_GRACE_S after #SINCE, stamps albums with #SINCE, so the existing library is never unheard. A title is the log's: tabs, CR and LF become
 * spaces and it is cut at LG_FIELD - 1 bytes on a character boundary, so the keys (lg_key) match the log's.
 *
 * uh_update costs one album-list query (the one na_end makes) and one append, none when nothing is new. The other entries read seen again and keep nothing but the
 * titles uh_list returned. All of them hold the listening view only while they run. The kill switch, no card: nothing is read, written or kept.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "covercache.h"
#include "home.h"
#include "listens.h"
#include "unheard.h"

#define I(w, off) (*(int *)((char *)(w) + (off)))

typedef struct {
    unsigned t, key; /* the time first seen, lg_key of the title */
    const char *title; /* into the file's buffer, NUL ended */
} uh_ent;

typedef struct {
    char *buf; /* the file */
    uh_ent *e; /* one entry per title (the earliest line), by key */
    unsigned n;
    unsigned lines; /* valid lines met (the cap counts them) */
    unsigned char full; /* the file is cut at UH_READ_MAX or holds UH_MAX lines: nothing is appended */
    unsigned char open; /* the last byte is not a newline (a write that was cut): the next line starts a new one */
} uh_seen;

static struct {
    char *pool; /* the titles the last uh_list returned */
    const uh_ent *sorting; /* the entries the sort compares */
} uh __attribute__((section(".scratch")));

/* A title as the log keeps it: the album text with tabs, CR and LF as spaces, cut whole at LG_FIELD - 1 bytes. */
static void uh_norm(char *d, const char *s) {
    unsigned n = 0;
    while (s[n] && n < LG_FIELD - 1) ++n;
    if (s[n])
        while (n && ((unsigned char)s[n] & 0xc0) == 0x80) --n;
    for (unsigned i = 0; i < n; ++i) d[i] = s[i] == '\t' || s[i] == '\r' || s[i] == '\n' ? ' ' : s[i];
    d[n] = 0;
}

static int uh_cmp_key(unsigned a, unsigned b) {
    if (uh.sorting[a].key != uh.sorting[b].key) return uh.sorting[a].key < uh.sorting[b].key ? -1 : 1;
    return a < b ? -1 : a > b; /* (the earliest line first: it is the one kept) */
}

/* The seen file read and parsed into s; 0 when memory ran out. A missing file is an empty one. */
static int uh_load(uh_seen *s) {
    unsigned st[40], size = 0, n = 0, i, w = 0;
    unsigned *ord;
    uh_ent *raw, *sorted;
    int fd, r;
    memset(s, 0, sizeof *s);
    memset(st, 0, sizeof st);
    if (__xstat(3, UH_SEEN, st) == 0) size = st[0x30 / 4]; /* struct stat, MIPS o32: st_size */
    if (size > UH_READ_MAX) size = UH_READ_MAX, s->full = 1;
    s->buf = calloc(size + 1, 1);
    raw = calloc(UH_MAX, sizeof *raw);
    ord = calloc(UH_MAX, sizeof *ord);
    sorted = calloc(UH_MAX, sizeof *sorted);
    if (!s->buf || !raw || !ord || !sorted) goto fail;
    fd = size ? open(UH_SEEN, O_RDONLY, 0) : -1;
    if (fd >= 0) {
        while (n < size && (r = read(fd, s->buf + n, size - n)) > 0) n += (unsigned)r;
        close(fd);
    }
    s->open = n && s->buf[n - 1] != '\n';
    for (i = 0; i < n;) { /* the whole lines */
        char *l = s->buf + i, *e = l, *p;
        unsigned t = 0, d = 0;
        while (e < s->buf + n && *e != '\n') ++e;
        if (e == s->buf + n) break; /* (a last line without its newline is dropped) */
        i = (unsigned)(e - s->buf) + 1;
        *e = 0;
        for (p = l; *p && (unsigned)(*p - '0') <= 9u && d < 10 && t <= (0xFFFFFFFFu - (unsigned)(*p - '0')) / 10;
             ++p, ++d)
            t = t * 10 + (unsigned)(*p - '0');
        if (!d || *p != '\t' || !t || !p[1]) continue;
        for (l = p + 1; *l && *l != '\t'; ++l);
        if (*l || (unsigned)(l - p - 1) >= LG_FIELD) continue;
        if (s->lines == UH_MAX) {
            s->full = 1;
            break;
        }
        raw[s->lines].t = t, raw[s->lines].title = p + 1, raw[s->lines].key = lg_key(p + 1);
        ++s->lines;
    }
    if (s->lines >= UH_MAX) s->full = 1;
    for (i = 0; i < s->lines; ++i) ord[i] = i;
    uh.sorting = raw;
    cc_heapsort(ord, s->lines, uh_cmp_key);
    for (i = 0; i < s->lines; ++i) /* one entry per key (the earliest line), by key */
        if (!i || raw[ord[i]].key != raw[ord[i - 1]].key) sorted[w++] = raw[ord[i]];
    free(ord), free(raw);
    s->e = sorted, s->n = w;
    return 1;
fail:
    free(s->buf), free(raw), free(ord), free(sorted);
    memset(s, 0, sizeof *s);
    return 0;
}

static void uh_unload(uh_seen *s) {
    free(s->buf), free(s->e);
    memset(s, 0, sizeof *s);
}

static const uh_ent *uh_find(const uh_seen *s, unsigned key) {
    unsigned lo = 0, hi = s->n;
    while (lo < hi) {
        unsigned mid = (lo + hi) / 2;
        if (s->e[mid].key < key)
            lo = mid + 1;
        else
            hi = mid;
    }
    return lo < s->n && s->e[lo].key == key ? &s->e[lo] : (const uh_ent *)0;
}

/* Unheard: first seen after #SINCE, and never heard, or heard only by a mark that is not heard, or marked unheard after the last time heard. The view is held. */
static int uh_rule(const uh_ent *e, unsigned since) {
    const lg_rec_t *r;
    if (e->t <= since) return 0;
    r = lg_find(e->title);
    return !r || (r->times == 0 && r->mark != 'H') || (r->mark == 'U' && r->mark_t > r->last);
}

/* The view held and read, and its #SINCE in *since (0: none); 0 with nothing held under the kill switch or with no card. A 1 is paired with lg_release. */
static int uh_hold(unsigned *since) {
    *since = 0;
    if (home_off() || !m1_card_mounted()) return 0;
    lg_acquire();
    lg_view();
    *since = lg_since();
    return 1;
}

__attribute__((used, retain)) /* the Unheard page and Continue Playing call it; the tests call it */
int uh_update(void) {
    unsigned now = (unsigned)time((long *)0), since, stamp, i, count = 0, bytes = 0, pass, room;
    uh_seen s;
    void *list;
    char *add = (char *)0, *d = (char *)0, title[LG_FIELD];
    int fd, ok = 0;
    if (home_off() || !m1_card_mounted() || now < SC_CLOCK_MIN) return 0;
    if (lg_log_open() != 1) return 0;
    if (!uh_hold(&since)) return 0;
    lg_release(); /* (only #SINCE is wanted of the view) */
    if (!since || !uh_load(&s)) return 0;
    if (toolsQueryDbTable(STOCK_DB_PATH, STOCK_ALBUM_SQL, STOCK_ALBUM_ROW, 0) < 0) goto out;
    list = *(void **)PDEQ_TOOLS_TMP;
    stamp = (!s.lines || now < since + UH_GRACE_S) ? since : now;
    room = s.full ? 0 : UH_MAX - s.lines;
    for (pass = 0; pass < 2 && list; ++pass) { /* once to size the new lines, once to write them */
        count = 0;
        for (i = 0; i < deque_size(list) && count < room; ++i) {
            void *row = deque_at(list, i);
            if (I(row, REC_ID) == ID_ALL_SONGS || I(row, REC_ID) == -1 || !*cc_str(row, REC_ALBUM)) continue;
            uh_norm(title, cc_str(row, REC_ALBUM));
            if (!*title || uh_find(&s, lg_key(title))) continue;
            if (pass == 0)
                bytes += 12 + (unsigned)strlen(title);
            else
                d += snprintf(d, bytes + 1 - (unsigned)(d - add), "%u\t%s\n", stamp, title);
            ++count;
        }
        if (pass == 0) {
            if (!count) break;
            bytes += s.open;
            add = calloc(bytes + 1, 1);
            if (!add) break;
            d = add;
            if (s.open) *d++ = '\n';
        }
    }
    if (list) deque_clear(list); /* (as na_end: nothing holds the query's rows) */
    if (!list || (count && !add)) goto out;
    ok = 1;
    if (count) {
        unsigned n = (unsigned)(d - add);
        int w;
        mkdir(CARD_DIR, 0755);
        fd = open(UH_SEEN, O_WRONLY | O_CREAT | O_APPEND, 0644);
        if (fd < 0) {
            ok = 0;
            goto out;
        }
        w = write(fd, add, n);
        fsync(fd);
        close(fd);
        ok = w == (int)n;
    }
out:
    free(add);
    uh_unload(&s);
    return ok;
}

static int uh_cmp_wait(unsigned a, unsigned b) {
    const uh_ent *x = &uh.sorting[a], *y = &uh.sorting[b];
    int c;
    if (x->t != y->t) return x->t < y->t ? -1 : 1;
    c = cc_nocase(x->title, y->title);
    if (c) return c < 0 ? -1 : 1;
    return a < b ? -1 : a > b;
}

void uh_free(void) {
    if (!uh.pool) return;
    free(uh.pool);
    uh.pool = (char *)0;
}

__attribute__((used, retain)) /* the Unheard page and Continue Playing call it; the tests call it */
unsigned
uh_list(unsigned *keys, const char **titles, unsigned max) {
    uh_seen s;
    unsigned since, n = 0, i, bytes = 0;
    unsigned *ord;
    uh_free();
    if (!max || !uh_hold(&since)) return 0;
    if (!since || !uh_load(&s)) goto done;
    ord = calloc(s.n + 1, sizeof *ord);
    if (!ord) goto unload;
    for (i = 0; i < s.n; ++i)
        if (uh_rule(&s.e[i], since)) ord[n++] = i;
    uh.sorting = s.e;
    cc_heapsort(ord, n, uh_cmp_wait);
    if (n > max) n = max;
    for (i = 0; i < n; ++i) bytes += (unsigned)strlen(s.e[ord[i]].title) + 1;
    uh.pool = calloc(bytes + 1, 1);
    if (!uh.pool) n = 0;
    for (i = 0, bytes = 0; i < n; ++i) {
        const uh_ent *e = &s.e[ord[i]];
        unsigned len = (unsigned)strlen(e->title) + 1;
        memcpy(uh.pool + bytes, e->title, len);
        if (keys) keys[i] = e->key;
        if (titles) titles[i] = uh.pool + bytes;
        bytes += len;
    }
    free(ord);
unload:
    uh_unload(&s);
done:
    lg_release();
    return n;
}

unsigned uh_key(const char *title) {
    char norm[LG_FIELD];
    if (!title) return 0;
    uh_norm(norm, title);
    return *norm ? lg_key(norm) : 0;
}

__attribute__((used, retain)) /* Love (Task 8) calls it; the tests call it */
int uh_is(const char *title) {
    uh_seen s;
    unsigned since;
    const uh_ent *e;
    char norm[LG_FIELD];
    int r = 0;
    if (!title || !uh_hold(&since)) return 0;
    uh_norm(norm, title);
    if (since && uh_load(&s)) {
        e = *norm ? uh_find(&s, lg_key(norm)) : (const uh_ent *)0;
        r = e && uh_rule(e, since);
        uh_unload(&s);
    }
    lg_release();
    return r;
}
