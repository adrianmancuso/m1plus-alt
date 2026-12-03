/* Shelves: the reader of Onpu's shelf files (patch/shelves.h).
 *
 * Data: up to SH_MAX shelves in name order, each its name and up to SH_ALBUMS_MAX album titles (copied from the library's song rows) with their cover
 * keys, asked lazily (cc_album_rep_key is one query each), and the count of its album groups that are not on the card. Heap only (calloc), held while
 * a page holds it (sh_acquire) and freed by the last sh_release and by every re-parse.
 *
 * Cost: sh_read lists SH_DIR and stats each candidate (at most SH_SCAN) every call; it re-parses only when the signature (the folder's mtime and,
 * per candidate in readdir order, the hash of its name, its size and mtime) changed. A re-parse reads each candidate's first SH_HEAD bytes, the
 * rest only for a shelf, and the library's song list once (cc_songs, only when some shelf has an entry), indexed by path hash for the lookups
 * and freed before it returns. Nothing runs at boot; nothing is read while /mnt/mmc/m1plus-off exists (home_off).
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "covercache.h"
#include "home.h"
#include "shelves.h"

#define SH_SCAN 512 /* candidates looked at per read; the rest of the folder is not */
#define SH_PATH 1024 /* a resolved path's bytes with its NUL */

typedef struct {
    char *title;
    unsigned key, got;
} sh_album_t;

typedef struct {
    char *name;
    sh_album_t *al;
    unsigned n, missing;
} sh_shelf_t;

static struct {
    sh_shelf_t *s; /* SH_MAX */
    unsigned n, users, gen, have, sig;
} sh __attribute__((section(".scratch")));

/* The library index of one re-parse: the song rows, their path hashes and the rows sorted by hash (then row). */
static struct {
    void *songs;
    unsigned *hash, *ord, n, built;
} ix __attribute__((section(".scratch")));

static char *sh_dup(const char *s, unsigned len) {
    char *d = calloc(len + 1, 1);
    if (d) memcpy(d, s, len);
    return d;
}

static int sh_same(const char *a, const char *b, unsigned n) {
    while (n && *a == *b) --n, ++a, ++b;
    return !n;
}

static void sh_free(void) {
    unsigned i, a;
    if (sh.s) {
        for (i = 0; i < sh.n; ++i) {
            for (a = 0; a < sh.s[i].n; ++a) free(sh.s[i].al[a].title);
            free(sh.s[i].al);
            free(sh.s[i].name);
        }
        free(sh.s);
    }
    sh.s = (sh_shelf_t *)0;
    sh.n = 0;
}

void sh_acquire(void) { ++sh.users; }

void sh_release(void) {
    if (sh.users && --sh.users) return;
    sh_free();
    sh.have = 0;
}

unsigned sh_gen(void) { return sh.gen; }
unsigned sh_count(void) { return sh.n; }
const char *sh_name(unsigned i) { return i < sh.n ? sh.s[i].name : ""; }
unsigned sh_albums(unsigned i) { return i < sh.n ? sh.s[i].n : 0; }
unsigned sh_missing(unsigned i) { return i < sh.n ? sh.s[i].missing : 0; }
const char *sh_title(unsigned i, unsigned a) { return i < sh.n && a < sh.s[i].n ? sh.s[i].al[a].title : ""; }

unsigned sh_key(unsigned i, unsigned a) {
    sh_album_t *al;
    if (i >= sh.n || a >= sh.s[i].n) return 0;
    al = &sh.s[i].al[a];
    if (!al->got) al->key = cc_album_rep_key(al->title), al->got = 1;
    return al->key;
}

int sh_find(const char *name) {
    unsigned i;
    for (i = 0; name && i < sh.n; ++i)
        if (!strcmp(sh.s[i].name, name)) return (int)i;
    return -1;
}

int sh_has(unsigned i, const char *title) {
    unsigned a;
    for (a = 0; title && i < sh.n && a < sh.s[i].n; ++a)
        if (!cc_nocase(sh.s[i].al[a].title, title)) return (int)a;
    return -1;
}

/* ---- the library index */

static int ix_cmp(unsigned a, unsigned b) {
    if (ix.hash[a] != ix.hash[b]) return ix.hash[a] < ix.hash[b] ? -1 : 1;
    return a < b ? -1 : a > b;
}

/* Built on the first lookup of a re-parse: ONE cc_songs. Without songs or memory every lookup misses. */
static void ix_build(void) {
    unsigned i;
    ix.built = 1;
    if (!(ix.songs = cc_songs())) return;
    ix.n = deque_size(ix.songs);
    ix.hash = calloc(ix.n, sizeof *ix.hash);
    ix.ord = calloc(ix.n, sizeof *ix.ord);
    if (!ix.hash || !ix.ord) {
        ix.n = 0;
        return;
    }
    for (i = 0; i < ix.n; ++i) ix.hash[i] = cc_fnv(FNV_SEED, cc_str(deque_at(ix.songs, i), REC_PATH)), ix.ord[i] = i;
    cc_heapsort(ix.ord, ix.n, ix_cmp);
}

static void ix_free(void) {
    free(ix.hash);
    free(ix.ord);
    if (ix.songs) deque_destroy(ix.songs);
    memset(&ix, 0, sizeof ix);
}

/* The song row with exactly that path, NULL none. */
static void *ix_find(const char *path) {
    unsigned h = cc_fnv(FNV_SEED, path), lo = 0, hi, mid;
    if (!ix.built) ix_build();
    hi = ix.n;
    while (lo < hi) {
        mid = lo + (hi - lo) / 2;
        if (ix.hash[ix.ord[mid]] < h)
            lo = mid + 1;
        else
            hi = mid;
    }
    for (; lo < ix.n && ix.hash[ix.ord[lo]] == h; ++lo) {
        void *r = deque_at(ix.songs, ix.ord[lo]);
        if (!strcmp(cc_str(r, REC_PATH), path)) return r;
    }
    return (void *)0;
}

/* ---- one shelf file */

/* The segments of s[0..len) appended to out (o bytes so far): empty and . dropped, .. pops one (never above /). The new length, -1 over SH_PATH - 1. */
static int sh_join(char *out, int o, const char *s, unsigned len) {
    unsigned i = 0, j;
    while (i < len) {
        for (j = i; j < len && s[j] != '/'; ++j) {
        }
        if (j - i == 2 && s[i] == '.' && s[i + 1] == '.')
            while (o > 0 && out[--o] != '/') {
            }
        else if (j > i && !(j - i == 1 && s[i] == '.')) {
            if (o + 1 + (int)(j - i) > SH_PATH - 1) return -1;
            out[o++] = '/';
            memcpy(out + o, s + i, j - i), o += (int)(j - i);
        }
        i = j + 1;
    }
    out[o] = 0;
    return o;
}

/* An entry as a path on the card: absolute as it is, else under SH_DIR; the length, -1 too long. */
static int sh_resolve(const char *e, unsigned len, char *out) {
    int o = 0;
    if (*e != '/') o = sh_join(out, 0, SH_DIR, sizeof SH_DIR - 1);
    o = sh_join(out, o, e, len);
    if (!o) out[0] = '/', out[1] = 0, o = 1;
    return o;
}

/* The parse of one shelf's text: the group being read and the albums kept. */
typedef struct {
    char parent[SH_PATH], path[SH_PATH];
    unsigned plen, open;
    const char *title; /* the group's (a song row's string, valid until ix_free), NULL: none found yet */
    char **kept; /* SH_ALBUMS_MAX */
    unsigned n, missing;
} sh_parse_t;

static void sh_close_group(sh_parse_t *p) {
    unsigned a;
    if (!p->open) return;
    p->open = 0;
    if (!p->title || !*p->title) {
        ++p->missing;
        return;
    }
    for (a = 0; a < p->n; ++a)
        if (!cc_nocase(p->kept[a], p->title)) return; /* the same album again: merged into the earlier place */
    if (p->n < SH_ALBUMS_MAX && (p->kept[p->n] = sh_dup(p->title, strlen(p->title))) != (char *)0)
        ++p->n;
    else
        ++p->missing;
}

static void sh_entry(sh_parse_t *p, const char *e, unsigned len) {
    int o = sh_resolve(e, len, p->path), cut;
    void *r;
    if (o < 0) { /* too long: not found, a group of its own */
        sh_close_group(p);
        p->open = 1, p->plen = ~0u, p->title = (const char *)0;
        return;
    }
    for (cut = o; cut > 0 && p->path[cut - 1] != '/'; --cut) {
    }
    if (!p->open || p->plen != (unsigned)cut || !sh_same(p->parent, p->path, (unsigned)cut)) {
        sh_close_group(p);
        memcpy(p->parent, p->path, (unsigned)cut), p->plen = (unsigned)cut;
        p->open = 1, p->title = (const char *)0;
    }
    if (!p->title && (r = ix_find(p->path)) != (void *)0) p->title = cc_str(r, REC_ALBUM);
}

static int sh_space(char c) { return c == ' ' || c == '\t' || c == '\r'; }

static int sh_bom(const char *buf, unsigned len) {
    return len >= 3 && (unsigned char)buf[0] == 0xef && (unsigned char)buf[1] == 0xbb && (unsigned char)buf[2] == 0xbf
               ? 3
               : 0;
}

/* The text of buf[0..len) has a line #ONPU-SHELF: (after a BOM and blanks) whose mark ends within its first SH_HEAD bytes. */
static int sh_marked(const char *buf, unsigned len) {
    static const char mark[] = "#ONPU-SHELF:";
    unsigned b, e;
    for (b = (unsigned)sh_bom(buf, len); b < len && b + sizeof mark - 1 <= SH_HEAD; b = e + 1) {
        for (e = b; e < len && buf[e] != '\n'; ++e) {
        }
        while (b < e && sh_space(buf[b])) ++b;
        if (b + sizeof mark - 1 <= SH_HEAD && e - b >= sizeof mark - 1 && sh_same(buf + b, mark, sizeof mark - 1))
            return 1;
    }
    return 0;
}

/* buf[0..len) (NUL at len) is the text of a file in SH_DIR named file: a shelf into *s (1), or 0. kept is the parse's scratch (SH_ALBUMS_MAX). */
static int sh_parse(char *buf, unsigned len, const char *file, char **kept, sh_shelf_t *s) {
    static const char pl[] = "#PLAYLIST:";
    sh_parse_t *p;
    unsigned i, e, b, nb = 0, a;
    const char *name = (const char *)0;
    i = (unsigned)sh_bom(buf, len);
    if (!sh_marked(buf, len) || !(p = calloc(1, sizeof *p))) return 0;
    p->kept = kept;
    for (; i < len; i = e + 1) {
        for (e = i; e < len && buf[e] != '\n'; ++e) {
        }
        for (b = i; b < e && sh_space(buf[b]); ++b) {
        }
        for (a = e; a > b && sh_space(buf[a - 1]); --a) {
        }
        if (a == b) continue;
        if (buf[b] != '#') {
            buf[a] = 0;
            sh_entry(p, buf + b, a - b);
        } else if (!name && a - b >= sizeof pl - 1 && sh_same(buf + b, pl, sizeof pl - 1)) {
            for (b += sizeof pl - 1; b < a && sh_space(buf[b]); ++b) {
            }
            if (b < a) name = buf + b, nb = a - b;
        }
    }
    sh_close_group(p);
    if (!name) name = file, nb = strlen(file) - 5; /* (".m3u8") */
    s->name = sh_dup(name, nb);
    s->al = p->n ? calloc(p->n, sizeof *s->al) : (sh_album_t *)0;
    s->missing = p->missing;
    if (s->name && (s->al || !p->n)) {
        for (a = 0; a < p->n; ++a) s->al[a].title = kept[a];
        s->n = p->n;
    } else {
        for (a = 0; a < p->n; ++a) free(kept[a]);
        free(s->name), free(s->al);
        s->name = (char *)0, s->al = (sh_album_t *)0;
    }
    free(p);
    return s->name != (char *)0;
}

/* ---- the folder */

static int sh_candidate(const char *ent) {
    const char *name = ent + 11; /* struct dirent: d_type at 10, d_name at 11 */
    unsigned n = strlen(name);
    return ent[10] == 8 && !(name[0] == '.' && name[1] == '_') && n > 5 && !strcasecmp(name + n - 5, ".m3u8");
}

/* A file's state (struct stat, MIPS o32: st_size at +0x30, st_mtime at +0x40); 0 when it cannot be read. */
static int sh_stat(const char *path, unsigned *size, unsigned *mtime) {
    unsigned st[40];
    memset(st, 0, sizeof st);
    if (__xstat(3, path, st) != 0) return 0;
    *size = st[0x30 / 4], *mtime = st[0x40 / 4];
    return 1;
}

static unsigned sh_mix(unsigned h, unsigned v) {
    unsigned i;
    for (i = 0; i < 4; ++i, v >>= 8) h = (h ^ (v & 0xff)) * 16777619u;
    return h;
}

/* A shelf candidate's text (its first SH_HEAD bytes, all of it only when the head has the mark) into buf (SH_FILE_MAX + 1 bytes and a NUL); its length, -1 unreadable or over SH_FILE_MAX. */
static int sh_load(const char *path, char *buf) {
    int fd = open(path, O_RDONLY, 0), n = 0, r;
    unsigned want = SH_HEAD;
    if (fd < 0) return -1;
    for (;;) {
        while ((unsigned)n < want && (r = read(fd, buf + n, want - (unsigned)n)) > 0) n += r;
        if ((unsigned)n < want || want > SH_FILE_MAX) break;
        if (!sh_marked(buf, (unsigned)n)) break;
        want = SH_FILE_MAX + 1;
    }
    close(fd);
    if (n > SH_FILE_MAX) return -1;
    buf[n] = 0;
    return n;
}

/* The folder walked once: the signature into *sig; with parse, every shelf read into sh (which is empty). 0 when the folder cannot be listed. */
static int sh_walk(unsigned *sig, int parse) {
    char path[sizeof SH_DIR + 256 + 1], *buf = (char *)0, **kept = (char **)0, *ent;
    unsigned size, mtime, h = FNV_SEED, seen = 0;
    void *d;
    h = sh_stat(SH_DIR, &size, &mtime) ? sh_mix(h, mtime) : sh_mix(h, ~0u);
    if (!(d = opendir(SH_DIR))) return 0;
    if (parse) {
        buf = calloc(SH_FILE_MAX + 2, 1);
        kept = calloc(SH_ALBUMS_MAX, sizeof *kept);
        sh.s = calloc(SH_MAX, sizeof *sh.s);
    }
    while (seen < SH_SCAN && (ent = readdir(d)) != (char *)0) {
        int ok, len;
        if (!sh_candidate(ent) || (unsigned)snprintf(path, sizeof path, "%s/%s", SH_DIR, ent + 11) >= sizeof path)
            continue;
        ++seen;
        ok = sh_stat(path, &size, &mtime);
        h = sh_mix(sh_mix(sh_mix(h, cc_fnv(FNV_SEED, ent + 11)), ok ? size : ~0u), ok ? mtime : ~0u);
        if (!parse || !ok || size > SH_FILE_MAX || !buf || !kept || !sh.s || sh.n >= SH_MAX) continue;
        if ((len = sh_load(path, buf)) >= 0 && sh_parse(buf, (unsigned)len, ent + 11, kept, &sh.s[sh.n])) ++sh.n;
    }
    closedir(d);
    *sig = sh_mix(h, seen);
    if (parse) ix_free(), free(buf), free(kept);
    return 1;
}

static int sh_before(const sh_shelf_t *a, const sh_shelf_t *b) {
    int c = cc_nocase(a->name, b->name);
    return (c ? c : strcmp(a->name, b->name)) < 0;
}

int sh_read(void) {
    unsigned sig = 0, i, j;
    if (home_off()) {
        if (sh.n || sh.have) ++sh.gen; /* the data a page may hold is gone: it rebuilds */
        sh_free();
        sh.have = 0;
        return 0;
    }
    if (!sh_walk(&sig, 0)) sig = 0;
    if (sh.have && sig == sh.sig) return (int)sh.n;
    sh_free();
    ++sh.gen;
    if (sig && !sh_walk(&sig, 1)) sig = 0;
    for (i = 1; i < sh.n; ++i) { /* name order */
        sh_shelf_t t = sh.s[i];
        for (j = i; j > 0 && sh_before(&t, &sh.s[j - 1]); --j) sh.s[j] = sh.s[j - 1];
        sh.s[j] = t;
    }
    sh.sig = sig, sh.have = 1;
    return (int)sh.n;
}
