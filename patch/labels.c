/* Record labels: the tag reader and the table (patch/labels.h, docs/modules/labels.md).
 *
 * The file: a 28 byte header {magic, count, labels, label pool bytes, sets, set pool bytes, FNV-1a of the body}, then the body: count
 * {key, size, label, set} entries sorted by key (label, set 0 = none, else 1 + an index into its pool), then the label pool, then the set pool:
 * the strings, each with its NUL, each pool's strings distinct and every one named by some entry. A file whose magic, size, order, indexes,
 * pools or checksum is wrong is ignored (and replaced by the next write).
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "covercache.h"
#include "labels.h"
#include "fnv.h"

#define P(w, off) (*(void **)((char *)(w) + (off)))

#define LB_HDR 28
#define LB_SLOTS (2 * LB_MAX_SETS) /* the set hash's slots (a power of two) */
#define LB_WIN 4096 /* the least an ID3 tag or MP4 item list is read in at once */

typedef struct {
    unsigned key, size, lab, set;
} lb_ent_t;

/* A table kept between acquires comes from a file of at most this size: about 27k tracks, about 0.65 MB resident once parsed (the entries, the names, the set pool and its hash). A larger
 * table is read on each first acquire (about 10 instructions a byte) and freed at the last release, so nothing that size stays in the player process while no page holds it. */
#define LB_KEEP_MAX (512u << 10)

typedef struct {
    lb_ent_t *tab;
    unsigned n, users;
    char **names; /* nlab labels, strdup'd; an entry's lab is 1 + its index */
    unsigned nlab, cap;
    unsigned char *seen;
    unsigned named;
    char *spool; /* the name sets, each with its NUL: set i at spool + soff[i]; an entry's set is 1 + i */
    unsigned *soff, nset, scap, sbytes, spcap;
    unsigned short *shash; /* LB_SLOTS slots: 0 empty, else 1 + a set index */
    /* sok: the table is the file whose state (size, mtime, nanoseconds, inode) is st, at lb_ver sver */
    unsigned st[4], sver;
    int sok;
} lb_t;

static lb_t lb __attribute__((section(".scratch")));
static lb_t lbk __attribute__((section(".scratch"))); /* the table kept unseen after the last release (lb_acquire) */

static unsigned lb_clears __attribute__((section(".scratch")));
static unsigned lb_ver __attribute__((section(".scratch"))); /* lb_version */

unsigned lb_key(const char *path) {
    unsigned k = cc_fnv(FNV_SEED, path);
    return k ? k : 1;
}

/* ------------------------------------------------------------------------------------------------------------------------------------------
 * The reader. Runs on the worker: no globals, nothing but open, read, lseek, close, calloc and free.
 */

static unsigned le32(const unsigned char *b) { return b[0] | b[1] << 8 | b[2] << 16 | (unsigned)b[3] << 24; }
static unsigned be32(const unsigned char *b) { return (unsigned)b[0] << 24 | b[1] << 16 | b[2] << 8 | b[3]; }
static unsigned sync32(const unsigned char *b) {
    return (b[0] & 0x7f) << 21 | (b[1] & 0x7f) << 14 | (b[2] & 0x7f) << 7 | (b[3] & 0x7f);
}

/* n bytes at pos into buf; the bytes got. */
static unsigned lb_rd(int fd, unsigned pos, void *buf, unsigned n) {
    unsigned got = 0;
    int r = 1;
    if (lseek(fd, (long)pos, 0) != (long)pos) return 0;
    while (r > 0 && got < n) {
        r = read(fd, (char *)buf + got, n - got);
        if (r > 0) got += (unsigned)r;
    }
    return got;
}

/* src (n bytes, or to a NUL) into out trimmed, controls as spaces, cut at a character boundary to size - 1; its length. */
static int lb_put(char *out, unsigned size, const unsigned char *src, unsigned n) {
    unsigned i = 0, k, o;
    for (k = 0; k < n && src[k]; ++k);
    n = k;
    while (i < n && src[i] <= ' ') ++i;
    while (n > i && src[n - 1] <= ' ') --n;
    if (n - i > size - 1) {
        n = i + size - 1;
        while (n > i && (src[n] & 0xc0) == 0x80)
            --n; /* src[n] is where the cut falls: a continuation byte is backed off */
        while (n > i && src[n - 1] <= ' ') --n;
    }
    for (o = 0; i < n; ++i) out[o++] = (char)(src[i] < ' ' ? ' ' : src[i]);
    out[o] = 0;
    return (int)o;
}

static int lb_eq(const unsigned char *a, const char *b, unsigned n) {
    while (n--)
        if (*a++ != (unsigned char)*b++) return 0;
    return 1;
}

static int lb_keyis(const unsigned char *s, unsigned n, const char *k) {
    unsigned i;
    for (i = 0; i < n && k[i]; ++i)
        if ((s[i] | 0x20) != (k[i] | 0x20)) return 0;
    return i == n && !k[i];
}

/* The names of a file's two sides (0 the track's ARTISTS, 1 the album's) as they are read. A side takes the values of its best source: rank 2
 * a multi-value tag (every value, and every field or data item of it), rank 1 a single-value one (its first value). */
typedef struct {
    unsigned char rank[2], n[2], bad[2]; /* bad: past a limit, the side is stored empty */
    unsigned short len[2];
    char s[2][LB_NAMES]; /* the side's names joined by LB_SEP_NAME, no NUL */
} lb_names_t;

/* One value (n bytes, or to a NUL) for side sd from a source of rank r: trimmed, controls as spaces (as lb_put), never cut: a name longer than
 * LB_NAME, a value past LB_PER or a side past what a set holds makes the side bad. An empty value and an exact repeat are skipped. */
static void lb_nval(lb_names_t *nm, int sd, unsigned r, const unsigned char *src, unsigned n) {
    unsigned i = 0, k, o, l, at;
    char *s = nm->s[sd];
    for (k = 0; k < n && src[k]; ++k);
    n = k;
    while (i < n && src[i] <= ' ') ++i;
    while (n > i && src[n - 1] <= ' ') --n;
    if (i == n || r < nm->rank[sd]) return;
    if (r > nm->rank[sd])
        nm->rank[sd] = (unsigned char)r, nm->n[sd] = nm->bad[sd] = 0, nm->len[sd] = 0;
    else if (r < 2)
        return; /* a single value: the first is kept */
    if (nm->bad[sd]) return;
    l = n - i;
    at = nm->len[sd] + (nm->n[sd] ? 1u : 0u);
    if (l > LB_NAME || nm->n[sd] >= LB_PER ||
        at + l > LB_NAMES - 3) { /* (room for the mark, LB_SEP_SIDE and the NUL) */
        nm->bad[sd] = 1;
        return;
    }
    for (o = 0; o < l; ++o) s[at + o] = (char)(src[i + o] < ' ' ? ' ' : src[i + o]);
    for (k = 0; k < at;) { /* an exact repeat (ALBUMARTISTS and ALBUM ARTISTS both written) */
        unsigned e = k;
        while (e < nm->len[sd] && s[e] != LB_SEP_NAME) ++e;
        if (e - k == l) {
            for (o = 0; o < l && s[k + o] == s[at + o]; ++o);
            if (o == l) return;
        }
        k = e + 1;
    }
    if (nm->n[sd]) s[at - 1] = LB_SEP_NAME;
    nm->len[sd] = (unsigned short)(at + l);
    ++nm->n[sd];
}

/* The set string into out (size bytes with its NUL): "" when neither side has names; a side that does not fit is dropped, the longer first. */
static void lb_nput(const lb_names_t *nm, char *out, unsigned size) {
    unsigned sz[2], mk[2], sd, o = 0;
    if (!out || !size) return;
    out[0] = 0;
    for (sd = 0; sd < 2; ++sd) {
        mk[sd] = nm->rank[sd] < 2 || nm->n[sd] == 1;
        sz[sd] = nm->bad[sd] || !nm->n[sd] ? 0 : nm->len[sd] + mk[sd];
    }
    if (sz[0] + sz[1] + 2 > size) sz[sz[1] >= sz[0]] = 0;
    if (sz[0] + sz[1] + 2 > size) sz[0] = sz[1] = 0;
    if (!sz[0] && !sz[1]) return;
    for (sd = 0; sd < 2; ++sd) {
        if (sd) out[o++] = LB_SEP_SIDE;
        if (!sz[sd]) continue;
        if (mk[sd]) out[o++] = LB_SPLIT;
        memcpy(out + o, nm->s[sd], nm->len[sd]);
        o += nm->len[sd];
    }
    out[o] = 0;
}

/* A name tag's side and rank (0 when key is none): ARTISTS the track side; ALBUMARTISTS and ALBUM ARTISTS the album side, the single-value
 * ALBUMARTIST and ALBUM ARTIST below them. */
static unsigned lb_nkey(const unsigned char *k, unsigned n, int *sd) {
    *sd = 1;
    if (!n || (k[0] | 0x20) != 'a') return 0; /* (every name key starts with A: most fields stop here) */
    if (lb_keyis(k, n, "ARTISTS")) return *sd = 0, 2;
    if (lb_keyis(k, n, "ALBUMARTISTS") || lb_keyis(k, n, "ALBUM ARTISTS")) return 2;
    if (lb_keyis(k, n, "ALBUMARTIST") || lb_keyis(k, n, "ALBUM ARTIST")) return 1;
    return 0;
}

/* A window on the file in the reader's buffer: bytes [at, at + n) of [0, end), read again from at (at least LB_WIN bytes, at most LB_READ, not
 * past end) when the window does not hold them, so the frames or items of one region cost one read; NULL when the file has fewer. */
typedef struct {
    int fd;
    unsigned char *buf;
    unsigned pos, got;
} lb_win_t;

static const unsigned char *lb_at(lb_win_t *w, unsigned at, unsigned n, unsigned end) {
    unsigned len;
    if (n > LB_READ || at > end || n > end - at) return (const unsigned char *)0;
    if (at >= w->pos && at - w->pos <= w->got && n <= w->got - (at - w->pos)) return w->buf + (at - w->pos);
    len = n > LB_WIN ? n : LB_WIN;
    if (len > end - at) len = end - at;
    w->pos = at;
    w->got = lb_rd(w->fd, at, w->buf, len);
    return w->got >= n ? w->buf : (const unsigned char *)0;
}

/* A Vorbis comment (FLAC block 4, Vorbis and Opus header packets): LABEL, else ORGANIZATION, else PUBLISHER; and the name fields. */
static int lb_vorbis(const unsigned char *b, unsigned n, char *out, unsigned size, lb_names_t *nm) {
    unsigned p, cnt, i, best = 0;
    int len = 0;
    if (n < 8 || le32(b) > n - 8) return 0;
    p = 4 + le32(b);
    cnt = le32(b + p);
    p += 4;
    for (i = 0; i < cnt && n - p >= 4; ++i) {
        unsigned l = le32(b + p), e, rank, cut = 0;
        int sd;
        p += 4;
        if (l > n - p) l = n - p, cut = 1; /* cut by LB_READ: what is there is read */
        for (e = 0; e < l && b[p + e] != '='; ++e);
        rank = e >= l                               ? 0
               : lb_keyis(b + p, e, "LABEL")        ? 3
               : lb_keyis(b + p, e, "ORGANIZATION") ? 2
               : lb_keyis(b + p, e, "PUBLISHER")    ? 1
                                                    : 0;
        if (rank > best) {
            int got = lb_put(out, size, b + p + e + 1, l - e - 1);
            if (got) best = rank, len = got;
        } else if (e < l && !cut && (b[p] | 0x20) == 'a' &&
                   (rank = lb_nkey(b + p, e, &sd)) !=
                       0) /* (a name the cut splits is not taken; every name key starts with A) */
            lb_nval(nm, sd, rank, b + p + e + 1, l - e - 1);
        p += l;
    }
    return len;
}

static int lb_flac(int fd, unsigned pos, unsigned char *buf, char *out, unsigned size, lb_names_t *nm) {
    unsigned char h[4];
    unsigned i;
    for (i = 0; i < 256; ++i) {
        unsigned len;
        if (lb_rd(fd, pos, h, 4) != 4) return 0;
        len = (unsigned)h[1] << 16 | h[2] << 8 | h[3];
        if ((h[0] & 0x7f) == 4)
            return lb_vorbis(buf, lb_rd(fd, pos + 4, buf, len < LB_READ ? len : LB_READ), out, size, nm);
        if (h[0] & 0x80) return 0; /* the last block, and no comment */
        pos += 4 + len;
    }
    return 0;
}

/* The second packet of the first logical stream, put together from its pages' segments: Vorbis "\3vorbis" or Opus "OpusTags", then a comment. */
static int lb_ogg(int fd, unsigned char *buf, char *out, unsigned size, lb_names_t *nm) {
    unsigned char h[27], seg[255], *page = calloc(1, 255 * 255);
    unsigned pos = 0, got = 0, pk = 0, i;
    int len = 0;
    for (i = 0; page && i < 64 && pk < 2; ++i) {
        unsigned ns, total = 0, s, off = 0;
        if (lb_rd(fd, pos, h, 27) != 27 || h[0] != 'O' || h[1] != 'g' || h[2] != 'g' || h[3] != 'S') break;
        ns = h[26];
        if (lb_rd(fd, pos + 27, seg, ns) != ns) break;
        for (s = 0; s < ns; ++s) total += seg[s];
        if (lb_rd(fd, pos + 27 + ns, page, total) != total) break;
        for (s = 0; s < ns && pk < 2; ++s) {
            if (pk == 1) {
                unsigned c = seg[s] < LB_READ - got ? seg[s] : LB_READ - got;
                memcpy(buf + got, page + off, c);
                got += c;
            }
            off += seg[s];
            if (seg[s] < 255) ++pk;
        }
        pos += 27 + ns + total;
    }
    free(page);
    if (got >= 7 && buf[0] == 3 && lb_eq(buf + 1, "vorbis", 6))
        len = lb_vorbis(buf + 7, got - 7, out, size, nm);
    else if (got >= 8 && lb_eq(buf, "OpusTags", 8))
        len = lb_vorbis(buf + 8, got - 8, out, size, nm);
    return len;
}

static unsigned lb_utf8(unsigned char *o, unsigned c) {
    if (c < 0x80) return o[0] = (unsigned char)c, 1;
    if (c < 0x800) return o[0] = (unsigned char)(0xc0 | c >> 6), o[1] = (unsigned char)(0x80 | (c & 0x3f)), 2;
    if (c < 0x10000)
        return o[0] = (unsigned char)(0xe0 | c >> 12), o[1] = (unsigned char)(0x80 | (c >> 6 & 0x3f)),
               o[2] = (unsigned char)(0x80 | (c & 0x3f)), 3;
    return o[0] = (unsigned char)(0xf0 | c >> 18), o[1] = (unsigned char)(0x80 | (c >> 12 & 0x3f)),
           o[2] = (unsigned char)(0x80 | (c >> 6 & 0x3f)), o[3] = (unsigned char)(0x80 | (c & 0x3f)), 4;
}

/* One ID3 string of encoding enc (0 Latin-1, 1 UTF-16 with a BOM, 2 UTF-16BE, 3 UTF-8) from b (n bytes) as UTF-8 into t (cap bytes with its NUL),
 * to its terminator; the bytes it took, the terminator included. */
static unsigned lb_id3str(unsigned enc, const unsigned char *b, unsigned n, unsigned char *t, unsigned cap) {
    unsigned p = 0, o = 0, big = enc == 2;
    if (enc == 1 && n >= 2 && (b[0] == 0xfe || b[0] == 0xff) && (b[0] ^ b[1]) == 1) big = b[0] == 0xfe, p = 2;
    while (p < n) {
        unsigned c;
        if (enc == 1 || enc == 2) {
            if (n - p < 2) break;
            c = big ? (unsigned)b[p] << 8 | b[p + 1] : (unsigned)b[p + 1] << 8 | b[p];
            p += 2;
            if (!c) break;
            if (c >= 0xd800 && c < 0xdc00 && n - p >= 2) {
                unsigned d = big ? (unsigned)b[p] << 8 | b[p + 1] : (unsigned)b[p + 1] << 8 | b[p];
                if (d >= 0xdc00 && d < 0xe000) c = 0x10000 + ((c - 0xd800) << 10) + (d - 0xdc00), p += 2;
            }
        } else {
            c = b[p++];
            if (!c) break;
        }
        if (enc == 3 || c < 0x80) {
            if (o + 1 < cap) t[o++] = (unsigned char)c; /* UTF-8 is copied as it is */
        } else if (o + 5 < cap)
            o += lb_utf8(t + o, c);
    }
    t[o] = 0;
    return p;
}

/* An ID3v2.2-2.4 tag at base (h: its 10 byte header): TXXX:LABEL, else TPUB (v2.2 TXX, TPB); the names of TXXX:ARTISTS, :ALBUMARTISTS and
 * :ALBUM ARTISTS (each NUL-separated value), and TPE2 (TP2). The tag is read through a window, so its small frames cost one read together and a
 * picture is seeked over. *end gets the tag's end (a FLAC may follow). */
static int lb_id3(int fd, unsigned base, const unsigned char *h, unsigned char *buf, char *out, unsigned size,
                  lb_names_t *nm, unsigned *end) {
    unsigned ver = h[3], fl = h[5], pos = base + 10, hl = ver == 2 ? 6 : 10, i, best = 0,
             tend = base + 10 + sync32(h + 6);
    unsigned char t[LB_MAX * 2]; /* (more than LB_NAME + 1: a value it cuts is too long a name) */
    const unsigned char *f;
    lb_win_t w;
    int len = 0;
    w.fd = fd, w.buf = buf, w.pos = w.got = 0;
    *end = tend;
    if (fl & 0x10) *end += 10; /* (a v2.4 footer) */
    if (ver < 2 || ver > 4) return 0;
    if (ver >= 3 && fl & 0x40) { /* an extended header */
        if (!(f = lb_at(&w, pos, 4, tend))) return 0;
        pos += ver == 3 ? 4 + be32(f) : sync32(f);
    }
    for (i = 0; i < 1024 && pos + hl <= tend; ++i) {
        unsigned fs, rank, txxx, tpe2, n, p, enc;
        if (!(f = lb_at(&w, pos, hl, tend)) || !f[0]) break; /* padding */
        fs = ver == 2 ? (unsigned)f[3] << 16 | f[4] << 8 | f[5] : ver == 3 ? be32(f + 4) : sync32(f + 4);
        txxx = ver == 2 ? lb_eq(f, "TXX", 3) : lb_eq(f, "TXXX", 4);
        tpe2 = ver == 2 ? lb_eq(f, "TP2", 3) : lb_eq(f, "TPE2", 4);
        rank = txxx ? 2 : (ver == 2 ? lb_eq(f, "TPB", 3) : lb_eq(f, "TPUB", 4)) ? 1 : 0;
        if ((ver == 3 && f[9] & 0xe0) || (ver == 4 && f[9] & 0x4f))
            rank = txxx = tpe2 = 0; /* compressed, encrypted, grouped or unsynchronised: not read */
        n = fs < LB_READ - hl ? fs : LB_READ - hl;
        if ((rank > best || txxx || tpe2) && fs >= 2 &&
            (f = lb_at(&w, pos, hl + n, tend)) != 0) { /* (a frame the file cuts short is not taken) */
            const unsigned char *b = f + hl;
            int sd = 1;
            unsigned nr = tpe2 ? 1 : 0;
            enc = b[0], p = 1;
            if (txxx) {
                unsigned dl;
                p += lb_id3str(enc, b + 1, n - 1, t, sizeof t);
                dl = (unsigned)strlen((char *)t);
                nr = (t[0] | 0x20) == 'a' ? lb_nkey(t, dl, &sd) : 0;
                if (!lb_keyis(t, dl, "LABEL")) rank = 0;
            }
            if (rank > best && p < n) {
                int got;
                lb_id3str(enc, b + p, n - p, t, sizeof t);
                got = lb_put(out, size, t, sizeof t);
                if (got) best = rank, len = got;
            } else if (nr && fs <= n) /* (a frame cut by LB_READ gives no names) */
                while (p < n) { /* each value, its terminator (and in UTF-16 its BOM) its own */
                    unsigned took = lb_id3str(enc, b + p, n - p, t, sizeof t);
                    if (!took) break;
                    lb_nval(nm, sd, nr, t, sizeof t);
                    if (nr < 2) break;
                    p += took;
                }
        }
        pos += hl + fs;
    }
    return len;
}

/* A RIFF WAVE (le: little-endian sizes) or AIFF/AIFC FORM file: the ID3v2 tag in its top-level "id3 " or "ID3 " chunk. Chunks are walked by
 * seeking (at most 256 looked at), so the audio costs nothing; a chunk past 2 GB stops the walk. */
static int lb_chunks(int fd, int le, unsigned char *buf, char *out, unsigned size, lb_names_t *nm) {
    unsigned char h[10];
    unsigned pos = 12, i, n, end;
    for (i = 0; i < 256 && lb_rd(fd, pos, h, 8) == 8; ++i) {
        n = le ? le32(h + 4) : be32(h + 4);
        if ((lb_eq(h, "id3 ", 4) || lb_eq(h, "ID3 ", 4)) && n >= 10) {
            if (lb_rd(fd, pos + 8, h, 10) != 10 || !lb_eq(h, "ID3", 3)) return 0;
            return lb_id3(fd, pos + 8, h, buf, out, size, nm, &end);
        }
        if (n > 0x7ffffff0u - pos) return 0;
        pos += 8 + n + (n & 1); /* (chunks are padded to an even size) */
    }
    return 0;
}

/* The child box of type t in [pos, end) (at most 256 looked at): *at its start, *len its size; 0 when there is none. A 64-bit size past 4 GB and
 * a box that overruns end stop the walk; size 0 runs to end. */
static int lb_box(int fd, unsigned pos, unsigned end, const char *t, unsigned *at, unsigned *len) {
    unsigned char h[16];
    unsigned i;
    for (i = 0; i < 256 && pos < end && end - pos >= 8; ++i) {
        unsigned n, hdr = 8;
        if (lb_rd(fd, pos, h, 16) < 8) return 0;
        n = be32(h);
        if (n == 1) {
            if (be32(h + 8)) return 0;
            n = be32(h + 12), hdr = 16;
        } else if (!n)
            n = end - pos;
        if (n < hdr || n > end - pos) return 0;
        if (lb_eq(h + 4, t, 4)) return *at = pos, *len = n, 1;
        pos += n;
    }
    return 0;
}

/* An MP4 data box's value (b: the box, cn its bytes; type 0 or 1 UTF-8, 2 UTF-16BE) as UTF-8 into t (cap bytes); 0 for another type. */
static int lb_mp4str(const unsigned char *b, unsigned cn, unsigned char *t, unsigned cap) {
    unsigned ty = be32(b + 8) & 0xffffff;
    if (ty == 2)
        lb_id3str(2, b + 16, cn - 16, t, cap);
    else if (ty <= 1) {
        unsigned k = cn - 16 < cap - 1 ? cn - 16 : cap - 1;
        memcpy(t, b + 16, k);
        t[k] = 0;
    } else
        return 0;
    return 1;
}

/* An MP4 (M4A) file: the freeform iTunes items ----:com.apple.iTunes:LABEL, else :ORGANIZATION, else :PUBLISHER, under moov/udta/meta/ilst; the
 * names of ----:ARTISTS, :ALBUMARTISTS and :ALBUM ARTISTS (each data box) and aART. The item list is read through a window, so a cover costs a
 * seek. */
static int lb_mp4(int fd, unsigned char *buf, char *out, unsigned size, lb_names_t *nm) {
    unsigned char h[8], t[LB_MAX * 2];
    const unsigned char *b;
    unsigned at, n, end, i, pos, best = 0;
    lb_win_t w;
    int len = 0;
    if (!lb_box(fd, 0, 0xffffffffu, "moov", &at, &n)) return 0;
    end = at + n;
    if (!(lb_box(fd, at + 8, end, "udta", &i, &n) && lb_box(fd, i + 8, i + n, "meta", &at, &n)) &&
        !lb_box(fd, at + 8, end, "meta", &at, &n))
        return 0; /* udta/meta (iTunes), else meta in moov */
    end = at + n;
    pos = at + 8;
    if (lb_rd(fd, pos, h, 8) != 8) return 0;
    if (!lb_eq(h + 4, "hdlr", 4)) pos += 4; /* the full box's version and flags (QuickTime's meta has none) */
    if (!lb_box(fd, pos, end, "ilst", &at, &n)) return 0;
    end = at + n;
    w.fd = fd, w.buf = buf, w.pos = w.got = 0;
    for (pos = at + 8, i = 0; i < 1024 && pos < end && end - pos >= 8; ++i) {
        unsigned in, p, rank = 0, nr = 0, dat = 0, dn = 0, ff, aart;
        int sd = 1;
        if (!(b = lb_at(&w, pos, 8, end))) break;
        in = be32(b);
        if (in < 8 || in > end - pos) break;
        ff = lb_eq(b + 4, "----", 4), aart = lb_eq(b + 4, "aART", 4);
        if ((ff || aart) && in <= LB_READ && (b = lb_at(&w, pos, in, end)) != 0) {
            nr = aart; /* (aART: one value, the album side) */
            for (p = 8; in - p >= 8;) {
                unsigned cn = be32(b + p);
                if (cn < 8 || cn > in - p) break;
                if (ff && lb_eq(b + p + 4, "name", 4) && cn >= 12) {
                    rank = lb_keyis(b + p + 12, cn - 12, "LABEL")          ? 3
                           : lb_keyis(b + p + 12, cn - 12, "ORGANIZATION") ? 2
                           : lb_keyis(b + p + 12, cn - 12, "PUBLISHER")    ? 1
                                                                           : 0;
                    nr = lb_nkey(b + p + 12, cn - 12, &sd);
                } else if (lb_eq(b + p + 4, "data", 4) && cn >= 16) {
                    if (!dat) dat = p, dn = cn;
                    if (nr && lb_mp4str(b + p, cn, t, sizeof t))
                        lb_nval(nm, sd, nr, t, sizeof t); /* (each data box a value) */
                }
                p += cn;
            }
            if (rank > best && dat) {
                unsigned ty = be32(b + dat + 8) & 0xffffff;
                int got = 0;
                if (ty == 1 || ty == 0)
                    got = lb_put(out, size, b + dat + 16, dn - 16);
                else if (ty == 2) {
                    lb_id3str(2, b + dat + 16, dn - 16, t, sizeof t);
                    got = lb_put(out, size, t, sizeof t);
                }
                if (got) best = rank, len = got;
            }
        }
        pos += in;
    }
    return len;
}

int lb_probe(const char *path, char *out, unsigned size, char *names, unsigned nsize) {
    unsigned char h[10], *buf;
    unsigned end;
    int fd, len = 0;
    lb_names_t *nm;
    if (names && nsize) names[0] = 0;
    if (!out || size < 2) return 0;
    out[0] = 0;
    if (!path || !*path) return 0;
    buf = calloc(1, LB_READ + sizeof *nm); /* (the names after the buffer: the worker's stack is not asked for them) */
    nm = (lb_names_t *)(buf + LB_READ);
    fd = buf ? open(path, O_RDONLY, 0) : -1;
    if (fd < 0) {
        free(buf);
        return 0;
    }
    if (lb_rd(fd, 0, h, 10) == 10) {
        if (lb_eq(h, "fLaC", 4))
            len = lb_flac(fd, 4, buf, out, size, nm);
        else if (lb_eq(h, "OggS", 4))
            len = lb_ogg(fd, buf, out, size, nm);
        else if (lb_eq(h, "ID3", 3)) {
            len = lb_id3(fd, 0, h, buf, out, size, nm, &end);
            if (!len && lb_rd(fd, end, h, 4) == 4 && lb_eq(h, "fLaC", 4))
                len = lb_flac(fd, end + 4, buf, out, size, nm);
        } else if (lb_eq(h + 4, "ftyp", 4))
            len = lb_mp4(fd, buf, out, size, nm);
        else if (lb_eq(h, "RIFF", 4) && lb_rd(fd, 8, h, 4) == 4 && lb_eq(h, "WAVE", 4))
            len = lb_chunks(fd, 1, buf, out, size, nm);
        else if (lb_eq(h, "FORM", 4) && lb_rd(fd, 8, h, 4) == 4 && (lb_eq(h, "AIFF", 4) || lb_eq(h, "AIFC", 4)))
            len = lb_chunks(fd, 0, buf, out, size, nm);
    }
    close(fd);
    lb_nput(nm, names, nsize);
    free(buf);
    if (!len) out[0] = 0;
    return len;
}

/* ------------------------------------------------------------------------------------------------------------------------------------------
 * The table.
 */

static unsigned lb_sum(const unsigned char *p, unsigned n, unsigned h) {
    unsigned i;
    for (i = 0; i < n; ++i) h = (h ^ p[i]) * FNV_PRIME;
    return h;
}

static void lb_free_names(void) {
    unsigned i;
    for (i = 0; i < lb.nlab; ++i) free(lb.names[i]);
    free(lb.names);
    lb.names = (char **)0;
    lb.nlab = lb.cap = 0;
}

/* The index + 1 of label s, added when new; 0 for "" or when the table of labels is full. */
static unsigned lb_intern(const char *s) {
    unsigned i;
    char *d;
    if (!s || !*s) return 0;
    for (i = 0; i < lb.nlab; ++i)
        if (!strcmp(lb.names[i], s)) return i + 1;
    for (i = 0; i < lb.nlab; ++i)
        if (!cc_nocase(lb.names[i], s))
            return i + 1; /* "Warp Records" and "WARP RECORDS" are one label: the first spelling kept */
    if (lb.nlab >= LB_MAX_LABELS) return 0;
    if (lb.nlab == lb.cap) {
        unsigned cap = lb.cap ? lb.cap * 2 : 64;
        char **v = calloc(cap, sizeof *v);
        if (!v) return 0;
        if (lb.nlab) memcpy(v, lb.names, lb.nlab * sizeof *v);
        free(lb.names);
        lb.names = v;
        lb.cap = cap;
    }
    d = strdup(s);
    if (!d) return 0;
    lb.names[lb.nlab] = d;
    return ++lb.nlab;
}

static void lb_free_sets(void) {
    free(lb.spool);
    free(lb.soff);
    free(lb.shash);
    lb.spool = (char *)0;
    lb.soff = (unsigned *)0;
    lb.shash = (unsigned short *)0;
    lb.nset = lb.scap = lb.sbytes = lb.spcap = 0;
}

/* The set's slot in the hash: its own, or the empty one it would take. */
static unsigned lb_slot(const char *s) {
    unsigned i = cc_fnv(FNV_SEED, s) & (LB_SLOTS - 1);
    while (lb.shash[i] && strcmp(lb.spool + lb.soff[lb.shash[i] - 1], s)) i = (i + 1) & (LB_SLOTS - 1);
    return i;
}

/* The index + 1 of set s, added when new; 0 for "" or when the sets are full (LB_MAX_SETS, LB_SET_POOL bytes) or out of memory. */
static unsigned lb_sintern(const char *s) {
    unsigned i, l;
    if (!s || !*s) return 0;
    if (!lb.shash && !(lb.shash = calloc(LB_SLOTS, sizeof *lb.shash))) return 0;
    i = lb_slot(s);
    if (lb.shash[i]) return lb.shash[i];
    l = (unsigned)strlen(s) + 1;
    if (lb.nset >= LB_MAX_SETS || l > LB_SET_POOL - lb.sbytes) return 0;
    if (lb.nset == lb.scap) {
        unsigned cap = lb.scap ? lb.scap * 2 : 256, *v = calloc(cap, sizeof *v);
        if (!v) return 0;
        if (lb.nset) memcpy(v, lb.soff, lb.nset * sizeof *v);
        free(lb.soff);
        lb.soff = v, lb.scap = cap;
    }
    if (lb.sbytes + l > lb.spcap) {
        unsigned cap = lb.spcap ? lb.spcap * 2 : 16384;
        char *v;
        while (cap < lb.sbytes + l) cap *= 2;
        if (cap > LB_SET_POOL) cap = LB_SET_POOL;
        if (!(v = calloc(1, cap))) return 0;
        if (lb.sbytes) memcpy(v, lb.spool, lb.sbytes);
        free(lb.spool);
        lb.spool = v, lb.spcap = cap;
    }
    memcpy(lb.spool + lb.sbytes, s, l);
    lb.soff[lb.nset] = lb.sbytes;
    lb.sbytes += l;
    lb.shash[i] = (unsigned short)++lb.nset;
    return lb.nset;
}

/* FNV of s with ASCII case folded (cc_nocase's equality): equal names, case aside, hash the same. */
static unsigned lb_fold_hash(const char *s) {
    unsigned h = FNV_SEED;
    for (; *s; ++s) h = (h ^ (unsigned)(*s >= 'A' && *s <= 'Z' ? *s + 32 : (unsigned char)*s)) * FNV_PRIME;
    return h;
}

/* 1 when the nl names in lb.names are distinct, case aside (lb_intern's rule: lb_write never writes two): one pass over an open-addressed hash of the folded names, not a pairwise check;
 * 0 for a duplicate or no memory for the hash. */
static int lb_names_distinct(unsigned nl) {
    unsigned slots = 64, i, j;
    unsigned short *hs;
    while (slots < nl * 2) slots *= 2;
    if (!nl) return 1;
    if (!(hs = calloc(slots, sizeof *hs))) return 0;
    for (i = 0; i < nl; ++i) {
        for (j = lb_fold_hash(lb.names[i]) & (slots - 1); hs[j]; j = (j + 1) & (slots - 1))
            if (!cc_nocase(lb.names[hs[j] - 1], lb.names[i])) {
                free(hs);
                return 0;
            }
        hs[j] = (unsigned short)(i + 1);
    }
    free(hs);
    return 1;
}

static void lb_read(void) {
    long size = m1_card_mounted() ? cc_file_size(LB_FILE) : 0;
    unsigned char *buf;
    unsigned *h, n, nl, pb, ns, sb, i, ok = 1;
    int fd, got = 0, r = 1;
    lb.tab = (lb_ent_t *)0;
    lb.n = 0;
    if (size < LB_HDR || size > LB_HDR + (long)LB_MAX_ENTRIES * 16 + (long)LB_MAX_LABELS * LB_MAX + (long)LB_SET_POOL)
        return;
    buf = calloc(1, (unsigned)size + 1);
    fd = buf ? open(LB_FILE, O_RDONLY, 0) : -1;
    if (fd < 0) {
        free(buf);
        return;
    }
    while (r > 0 && got < size) {
        r = read(fd, buf + got, (unsigned)(size - got));
        if (r > 0) got += r;
    }
    close(fd);
    h = (unsigned *)buf, n = h[1], nl = h[2], pb = h[3], ns = h[4], sb = h[5];
    if (got != size || h[0] != LB_MAGIC || n > LB_MAX_ENTRIES || nl > LB_MAX_LABELS || pb > (unsigned)size ||
        ns > LB_MAX_SETS || sb > LB_SET_POOL || (unsigned)size != LB_HDR + n * 16 + pb + sb ||
        h[6] != lb_sum(buf + LB_HDR, (unsigned)size - LB_HDR, FNV_SEED)) {
        free(buf);
        return;
    }
    {
        const lb_ent_t *e = (const lb_ent_t *)(buf + LB_HDR);
        const char *pool = (const char *)(buf + LB_HDR + n * 16), *s = pool, *spool = pool + pb;
        for (i = 0; ok && i < n; ++i)
            if ((i && e[i - 1].key >= e[i].key) || e[i].lab > nl || e[i].set > ns) ok = 0;
        if (ok && nl && !(lb.names = calloc(nl, sizeof *lb.names))) ok = 0;
        lb.cap = lb.names ? nl : 0;
        /* nl strings, each with its NUL, filling the pool exactly (distinct: lb_write writes lb_intern's) */
        for (i = 0; ok && i < nl; ++i) {
            unsigned l = 0;
            while (s + l < pool + pb && s[l]) ++l;
            if (s + l >= pool + pb || !l || !(lb.names[lb.nlab] = strdup(s)))
                ok = 0;
            else
                ++lb.nlab;
            s += l + 1;
        }
        if (ok && (s != pool + pb || !lb_names_distinct(nl))) ok = 0;
        for (i = 0; ok && i < ns; ++i) { /* the same for the sets, each distinct */
            unsigned l = 0;
            while (s + l < spool + sb && s[l]) ++l;
            if (s + l >= spool + sb || !l || lb_sintern(s) != i + 1) ok = 0;
            s += l + 1;
        }
        if (ok && s != spool + sb) ok = 0;
        if (ok && n) {
            lb.tab = calloc(n, sizeof *lb.tab);
            if (lb.tab) memcpy(lb.tab, e, n * sizeof *e), lb.n = n;
        }
        if (!ok || !lb.tab) lb_free_names(), lb_free_sets();
    }
    free(buf);
}

/* The file's state in w[4] (as patch/artsplit.c as_fstat): 1 when it stats. */
static int lb_fstat(unsigned *w) {
    unsigned s[40];
    memset(s, 0, sizeof s);
    if (!m1_card_mounted() || __xstat(3, LB_FILE, s) != 0) return 0;
    w[0] = s[0x30 / 4], w[1] = s[0x40 / 4], w[2] = s[0x44 / 4], w[3] = s[0x10 / 4];
    return 1;
}

/* The table in lb freed (lb zeroed). */
static void lb_free_all(void) {
    free(lb.tab);
    free(lb.seen);
    lb_free_names();
    lb_free_sets();
    memset(&lb, 0, sizeof lb);
}

/* The kept table freed. */
static void lb_drop_kept(void) {
    lb_t cur;
    if (!lbk.tab && !lbk.names && !lbk.spool && !lbk.soff && !lbk.shash) return;
    cur = lb, lb = lbk;
    lb_free_all();
    lb = cur;
    memset(&lbk, 0, sizeof lbk);
}

void lb_acquire(void) {
    unsigned st[4];
    int ok;
    if (lb.users++) return;
    ok = lb_fstat(st); /* (before the file is read) */
    /* the kept table is the file's */
    if (ok && lbk.sok && lbk.sver == lb_ver && lbk.st[0] == st[0] && lbk.st[1] == st[1] && lbk.st[2] == st[2] &&
        lbk.st[3] == st[3]) {
        lb = lbk, lb.users = 1;
        memset(&lbk, 0, sizeof lbk);
        return;
    }
    lb_drop_kept();
    lb_read();
    if (ok) memcpy(lb.st, st, sizeof st), lb.sver = lb_ver, lb.sok = 1;
}

int lb_ready(void) { return lb.users && lb.n; }

void lb_release(void) {
    if (!lb.users || --lb.users) return;
    free(lb.seen);
    lb.seen = (unsigned char *)0;
    lb_drop_kept();
    /* kept unseen: the next acquire takes it back while the file is the same */
    if (lb.sok && lb.sver == lb_ver && lb.n && lb.st[0] <= LB_KEEP_MAX) {
        lbk = lb, lbk.users = 0;
        memset(&lb, 0, sizeof lb);
    } else
        lb_free_all();
}

unsigned lb_epoch(void) { return lb_clears; }

unsigned lb_version(void) { return lb_ver; }

void lb_clear(void) {
    if (m1_card_mounted()) unlink(LB_FILE), unlink(LB_TMP);
    ++lb_clears, ++lb_ver;
    lb.sok = 0;
    lb_drop_kept();
    free(lb.seen);
    lb.seen = (unsigned char *)0;
    lb.n = 0;
    lb_free_names();
    lb_free_sets();
}

static int lb_find(unsigned key) {
    unsigned lo = 0, hi = lb.n;
    while (lo < hi) {
        unsigned mid = lo + (hi - lo) / 2;
        if (lb.tab[mid].key < key)
            lo = mid + 1;
        else
            hi = mid;
    }
    return lo < lb.n && lb.tab[lo].key == key ? (int)lo : -1;
}

const char *lb_file(const char *path, unsigned size) {
    int at = path && *path ? lb_find(lb_key(path)) : -1;
    if (at < 0 || lb.tab[at].size != size) return (const char *)0;
    return lb.tab[at].lab ? lb.names[lb.tab[at].lab - 1] : "";
}

const char *lb_song(void *rec, unsigned *size) {
    const char *path = rec ? (const char *)P(rec, REC_PATH) : (const char *)0;
    long sz = path && *path ? cc_file_size(path) : 0;
    if (sz <= 0 || sz > 0x7fffffff) return (const char *)0;
    if (size) *size = (unsigned)sz;
    return lb_file(path, (unsigned)sz);
}

int lb_has(const char *path) { return path && *path && lb_find(lb_key(path)) >= 0; }

unsigned lb_count(void) { return lb.nlab; }

const char *lb_name(unsigned i) { return i < lb.nlab ? lb.names[i] : (const char *)0; }

const char *lb_path(const char *path) {
    int at = path && *path ? lb_find(lb_key(path)) : -1;
    return at >= 0 && lb.tab[at].lab ? lb.names[lb.tab[at].lab - 1] : (const char *)0;
}

const char *lb_names(const char *path) {
    int at = path && *path ? lb_find(lb_key(path)) : -1;
    return at >= 0 && lb.tab[at].set ? lb.spool + lb.soff[lb.tab[at].set - 1] : (const char *)0;
}

const char *lb_album_side(const char *path) {
    const char *t = lb_names(path);
    if (!t) return (const char *)0;
    while (*t && *t != LB_SEP_SIDE) ++t;
    if (!*t) return (const char *)0;
    if (*++t == LB_SPLIT) ++t;
    return *t ? t : (const char *)0;
}

/* n bytes of s after out's used bytes, as many as fit before size - 1 (not inside a character; whole: all or none); 0 when it did not all fit. */
static int lb_join(char *out, unsigned size, unsigned *used, const char *s, unsigned n, int whole) {
    unsigned room = size - 1 - *used, k = n < room ? n : whole ? 0 : room;
    if (k < n)
        while (k && ((unsigned char)s[k] & 0xc0) == 0x80) --k;
    memcpy(out + *used, s, k);
    *used += k;
    out[*used] = 0;
    return k == n;
}

unsigned lb_album_len(const char *side) {
    unsigned n = 0, seps = 0;
    for (; side && side[n]; ++n) seps += side[n] == LB_SEP_NAME;
    return n + seps + (seps ? 1 : 0); /* each separator ", " (one byte more), the last " & " (two) */
}

const char *lb_album_join(const char *s, char *out, unsigned size) {
    const char *p, *e;
    unsigned used = 0, names = 1, k = 0;
    if (!out || !size) return out;
    out[0] = 0;
    if (!s || size < 2) return out;
    for (p = s; *p; ++p) names += *p == LB_SEP_NAME;
    for (p = s;; p = e + 1, ++k) {
        unsigned was = used;
        for (e = p; *e && *e != LB_SEP_NAME; ++e) {
        }
        if (k && !lb_join(out, size, &used, k + 1 == names ? " & " : ", ", k + 1 == names ? 3 : 2, 1)) break;
        if (!lb_join(out, size, &used, p, (unsigned)(e - p), 0)) {
            /* (no byte of the name fits: no separator either) */
            if (k && used == was + (k + 1 == names ? 3 : 2)) out[used = was] = 0;
            break;
        }
        if (!*e) break;
    }
    return out;
}

const char *lb_album_artist(void *rec, char *out, unsigned size) {
    const char *s = rec ? lb_album_side(cc_str(rec, REC_PATH)) : (const char *)0;
    if (!s || !out || size < 2) return rec ? cc_str(rec, REC_ARTIST) : "";
    return lb_album_join(s, out, size);
}

int lb_current(void) {
    unsigned m = 0;
    int fd = open(LB_FILE, O_RDONLY, 0), ok;
    if (fd < 0) return 0;
    ok = read(fd, &m, 4) == 4 && m == LB_MAGIC;
    close(fd);
    return ok;
}

int lb_same(const char *a, const char *b) {
    unsigned x, y;
    if (!a || !b) return 0;
    do {
        x = (unsigned char)*a++, y = (unsigned char)*b++;
        if (x - 'A' < 26) x += 32;
        if (y - 'A' < 26) y += 32;
    } while (x == y && x);
    return x == y;
}

/* The sets no entry names dropped, the rest kept in order (the pool compacted, the hash made again) and the entries renumbered; 0, or -1
 * without memory (nothing changed). */
static int lb_prune_sets(void) {
    unsigned *map = lb.nset ? calloc(lb.nset, sizeof *map) : (unsigned *)0, i, k = 0, o = 0;
    if (!lb.nset) return 0;
    if (!map) return -1;
    for (i = 0; i < lb.n; ++i)
        if (lb.tab[i].set) map[lb.tab[i].set - 1] = 1;
    for (i = 0; i < lb.nset; ++i)
        if (map[i]) {
            unsigned l = (unsigned)strlen(lb.spool + lb.soff[i]) + 1;
            for (char *d = lb.spool + o, *s = lb.spool + lb.soff[i], *e = s + l; s < e;)
                *d++ = *s++; /* (o <= soff[i]: moved down in order) */
            lb.soff[k] = o, o += l;
            map[i] = ++k;
        }
    if (k != lb.nset) {
        lb.nset = k, lb.sbytes = o;
        for (i = 0; i < lb.n; ++i)
            if (lb.tab[i].set) lb.tab[i].set = map[lb.tab[i].set - 1];
        memset(lb.shash, 0, LB_SLOTS * sizeof *lb.shash);
        for (i = 0; i < k; ++i) lb.shash[lb_slot(lb.spool + lb.soff[i])] = (unsigned short)(i + 1);
    }
    free(map);
    return 0;
}

/* The labels and sets no entry names dropped and the entries renumbered, then the whole table written through LB_TMP. */
static int lb_write(void) {
    unsigned *map = lb.nlab ? calloc(lb.nlab, sizeof *map) : (unsigned *)0, i, k = 0, pb = 0, h[7];
    unsigned char *body;
    int r;
    lb.sok = 0; /* (until the table is written) */
    if ((lb.nlab && !map) || lb_prune_sets()) {
        free(map);
        return -1;
    }
    for (i = 0; i < lb.n; ++i)
        if (lb.tab[i].lab) map[lb.tab[i].lab - 1] = 1;
    for (i = 0; i < lb.nlab; ++i)
        if (map[i]) {
            lb.names[k] = lb.names[i];
            map[i] = ++k;
        } else
            free(lb.names[i]);
    lb.nlab = k;
    for (i = 0; i < lb.n; ++i)
        if (lb.tab[i].lab) lb.tab[i].lab = map[lb.tab[i].lab - 1];
    free(map);
    for (i = 0; i < lb.nlab; ++i) pb += (unsigned)strlen(lb.names[i]) + 1;
    body = calloc(1, lb.n * 16 + pb + lb.sbytes + 1);
    if (!body) return -1;
    if (lb.n) memcpy(body, lb.tab, lb.n * 16);
    for (i = 0, k = lb.n * 16; i < lb.nlab; ++i) {
        unsigned l = (unsigned)strlen(lb.names[i]) + 1;
        memcpy(body + k, lb.names[i], l);
        k += l;
    }
    if (lb.sbytes) memcpy(body + k, lb.spool, lb.sbytes), k += lb.sbytes;
    h[0] = LB_MAGIC, h[1] = lb.n, h[2] = lb.nlab, h[3] = pb, h[4] = lb.nset, h[5] = lb.sbytes,
    h[6] = lb_sum(body, k, FNV_SEED);
    r = m1_card_write(CARD_DIR, LB_FILE, LB_TMP, h, LB_HDR, body, k);
    free(body);
    /* the table is the file just written; a failed write leaves it the table alone */
    lb.sok = !r && lb_fstat(lb.st);
    lb.sver = lb_ver;
    return r;
}

static int lb_add_at(void *ctx, unsigned i, lb_add_t *e) {
    *e = ((const lb_add_t *)ctx)[i];
    return 1;
}

int lb_merge(const lb_add_t *add, unsigned n) { return add ? lb_merge_by(n, lb_add_at, (void *)add) : 0; }

int lb_merge_by(unsigned n, int (*get)(void *ctx, unsigned i, lb_add_t *e), void *ctx) {
    lb_ent_t *a, *out;
    lb_add_t e1; /* (one entry at a time: the caller's n entries are never all held) */
    unsigned i = 0, j = 0, k = 0, m = 0;
    if (!lb.users || !get || !n) return 0;
    a = calloc(n, sizeof *a);
    out = calloc(lb.n + n + 1, sizeof *out);
    if (!a || !out) {
        free(a);
        free(out);
        return -1;
    }
    for (i = 0; i < n; ++i) {
        memset(&e1, 0, sizeof e1);
        if (!get(ctx, i, &e1)) continue;
        e1.label[sizeof e1.label - 1] = 0, e1.names[sizeof e1.names - 1] = 0;
        a[m].key = e1.key, a[m].size = e1.size, a[m].lab = lb_intern(e1.label), a[m].set = lb_sintern(e1.names), ++m;
    }
    if (!m) {
        free(a);
        free(out);
        return 0;
    }
    n = m;
    /* (an insertion order sort keeps equal keys in order: the last of them wins below) */
    for (i = 1; i < n; ++i) {
        lb_ent_t t = a[i];
        for (j = i; j && a[j - 1].key > t.key; --j) a[j] = a[j - 1];
        a[j] = t;
    }
    i = j = 0;
    while (i < lb.n || j < n) {
        lb_ent_t e;
        if (j >= n || (i < lb.n && lb.tab[i].key < a[j].key))
            e = lb.tab[i++];
        else {
            e = a[j++];
            if (i < lb.n && lb.tab[i].key == e.key) ++i;
        }
        if (k && out[k - 1].key == e.key)
            out[k - 1] = e;
        else
            out[k++] = e;
    }
    free(a);
    free(lb.tab);
    free(lb.seen);
    lb.seen = (unsigned char *)0;
    lb.tab = out;
    lb.n = k;
    ++lb_ver;
    return lb_write();
}

void lb_pass_begin(void) {
    free(lb.seen);
    lb.seen = lb.n ? calloc((lb.n + 7) / 8, 1) : (unsigned char *)0;
    lb.named = 0;
}

void lb_pass_seen(const char *path) {
    int at;
    if (!path || !*path) return;
    ++lb.named;
    at = lb.seen ? lb_find(lb_key(path)) : -1;
    if (at >= 0) lb.seen[at >> 3] |= (unsigned char)(1 << (at & 7));
}

unsigned lb_pass_end(void) {
    unsigned i, k = 0, gone;
    if (!lb.seen || !lb.named) {
        free(lb.seen);
        lb.seen = (unsigned char *)0;
        return 0;
    }
    for (i = 0; i < lb.n; ++i)
        if (lb.seen[i >> 3] >> (i & 7) & 1) lb.tab[k++] = lb.tab[i];
    gone = lb.n - k;
    free(lb.seen);
    lb.seen = (unsigned char *)0;
    if (gone) {
        lb.n = k;
        ++lb_ver;
        lb_write();
    }
    return gone;
}

void *lb_rows(unsigned max) {
    unsigned i, n = lb_count();
    void *q = n && n <= max ? _create_deque("stSongInfo") : (void *)0;
    if (!q) return (void *)0;
    deque_init(q);
    for (i = 0; i < n; ++i) {
        unsigned rec[REC_SIZE / 4];
        memset(rec, 0, sizeof rec);
        I(rec, REC_ID) = -3 - (int)i;
        *(const char **)((char *)rec + REC_TITLE) = lb_name(i);
        I(rec, REC_TYPE) = 4;
        _deque_push_back(q, rec); /* (the stock copy: the record and its strings) */
    }
    if (!deque_size(q)) {
        deque_destroy(q);
        return (void *)0;
    }
    return q;
}

/* The entry of dir that is a folder (dir 1) or a regular file named one of names[0..nn) (ASCII case aside; an earlier name wins) as dir/entry into out; 1 when found. */
static int lb_entry(const char *dir, int folder, const char *const *names, int nn, char *out, unsigned size) {
    void *d = opendir(dir);
    char *ent;
    int best = nn, r;
    if (!d) return 0;
    while ((ent = readdir(d)) != (char *)0) {
        const char *name = ent + 11; /* struct dirent: d_type at 10, d_name at 11 */
        if (ent[10] != (folder ? 4 : 8)) continue;
        for (r = 0; r < best; ++r)
            if (!cc_nocase(name, names[r])) {
                if ((unsigned)snprintf(out, size, "%s/%s", dir, name) < size) best = r;
                break;
            }
    }
    closedir(d);
    return best < nn;
}

void lb_extras(const char *label, char *logo, unsigned lsize, char *about, unsigned asize) {
    static const char *const pics[3] = {"logo.jpg", "logo.jpeg", "logo.png"}, *const txt[1] = {"about.txt"};
    char dir[LB_MAX + sizeof LB_DIR + 1], path[sizeof dir + 16];
    int fd, n = 0, r, i, o;
    if (lsize) logo[0] = 0;
    if (asize) about[0] = 0;
    if (!label || !*label || !lb_entry(LB_DIR, 1, &label, 1, dir, sizeof dir)) return;
    if (lsize > 8 && lb_entry(dir, 0, pics, 3, path, sizeof path) && strlen(path) + 8 <= lsize)
        snprintf(logo, lsize, "file://%s", path);
    if (asize < 2 || !lb_entry(dir, 0, txt, 1, path, sizeof path) || (fd = open(path, O_RDONLY, 0)) < 0) return;
    while (n < (int)asize - 1 && (r = read(fd, about + n, asize - 1 - (unsigned)n)) > 0) n += r;
    close(fd);
    for (i = o = 0; i < n; ++i) { /* control characters (line ends) as one space; no leading or trailing space */
        char c = (unsigned char)about[i] < 32 ? ' ' : about[i];
        if (c == ' ' && (!o || about[o - 1] == ' ')) continue;
        about[o++] = c;
    }
    if (o) { /* a character the size cut is dropped */
        int k = o - 1;
        unsigned char c;
        while (k > 0 && ((unsigned char)about[k] & 0xc0) == 0x80) --k;
        c = (unsigned char)about[k];
        if (c >= 0xc0 && o - k < (c >= 0xf0 ? 4 : c >= 0xe0 ? 3 : 2)) o = k;
    }
    while (o && about[o - 1] == ' ') --o;
    about[o] = 0;
}
