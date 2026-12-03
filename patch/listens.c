/* The listening log: sittings and the heard rule, in RAM (patch/listens.h).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * A sitting is one album heard: made at the first poll of a play of a local song file of that album (one getMusicByAlbum and one read of the durations table:
 * the album's running time), it ends LG_SITTING_MS after the last second heard of its tracks (dropped lazily, at a poll) or when a new album needs its slot (the
 * least recently heard of LG_SITTINGS goes). The running time is the tracks the durations table knows, a length the player reported for one it does not (kept
 * here, never written to the table), and the average of those for the rest. The album is heard once twice the seconds heard reach the running time; a play counts
 * at most its length (repeat one, a seek back). Podcasts, audiobooks, a station, DLNA, a stream and a Subsonic track are never a sitting.
 *
 * The heard event is one H line of listens.log (folder, album, album artist; tabs, CR and LF in a field become spaces), appended as sc_line appends: one open
 * (O_APPEND), write, fsync, close, the header and #SINCE with the first line of an empty file. No lock: the poll timers all run on the UI thread, and the upload's
 * lock guards a file it never touches. While the clock is before SC_CLOCK_MIN the line waits in RAM (LG_PENDING of them, the oldest drops) and is dated by the time
 * it has waited once the clock is set; no card or the kill switch drops it.
 *
 * lg_track and lg_heard make no call; lg_poll is the only entry that may (the clock, and a new sitting's query), and the poll calls it only with the kill switch off.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "covercache.h"
#include "durations.h"
#include "minibar.h"
#include "npchips.h"
#include "fnv.h"
#include "home.h"
#include "scrobble.h"
#include "favalbums.h"
#include "unheard.h"
#include "listens.h"

#define LG_LINE (3 * LG_FIELD + 8) /* folder, album, artist, their tabs and newline: the queued line without its time */

typedef struct {
    unsigned key; /* lg_key of the album; 0 a free slot */
    char album[LG_FIELD], artist[LG_FIELD], folder[LG_FIELD];
    unsigned last_ms; /* the clock at the last second heard of its tracks (its start while none is) */
    unsigned heard; /* seconds heard, each play at most its length */
    unsigned known; /* seconds of the tracks the durations table knows */
    unsigned nknown, nunknown; /* tracks known and not */
    struct {
        unsigned key, secs; /* an unknown track (mb_track_key) and the length the player reported for it (0 none yet) */
    } learnt[LG_TRACKS];
    unsigned nlearnt; /* learnt[] in use (the first LG_TRACKS unknown tracks) */
    unsigned char done, fresh; /* heard (the event fired); fresh: new to the card when it began (Love) */
} lg_sitting;

static struct {
    lg_sitting s[LG_SITTINGS];
    unsigned sit; /* the play's sitting, index + 1 (0 none) */
    unsigned tkey; /* the play's mb_track_key (once bound) */
    /* the play's seconds heard (at most play_len, once known) and its length (0 not yet) */
    unsigned play_heard, play_len;
    unsigned pend; /* seconds heard not yet added to the sitting */
    unsigned now; /* the clock at the last poll */
    unsigned npend; /* queue[] in use: H lines waiting, the oldest first */
    struct {
        unsigned ms; /* the clock (ms) at the event */
        char text[LG_LINE]; /* "<folder>\t<album>\t<artist>\n", sanitised */
    } queue[LG_PENDING];
    unsigned char bind, skip; /* bind: a new play, bound at the next poll; skip: it is never a sitting */
} lg __attribute__((section(".scratch")));

unsigned lg_total __attribute__((used, section(".scratch"))); /* every second heard, uncapped (the test reads it) */
unsigned lg_events __attribute__((used, section(".scratch"))); /* heard events fired (the test reads it) */

unsigned lg_key(const char *title) {
    unsigned h = m1_fnv_fold(FNV_SEED, title);
    return h | !h;
}

/* ms since last (a sitting's last second heard); 0 when last is ahead of now (lg_track dates the play's seconds lg.now + pend s, a few ms past the next poll). */
static unsigned lg_quiet(unsigned now, unsigned last) { return (int)(now - last) < 0 ? 0 : now - last; }

/* The play's pending seconds into its sitting, heard by `when`. */
static void lg_flush(unsigned when) {
    lg_sitting *s;
    if (!lg.sit || !lg.pend) return;
    s = &lg.s[lg.sit - 1];
    s->heard += lg.pend;
    s->last_ms = when;
    lg.pend = 0;
}

void lg_track(void *t, unsigned len) {
    (void)t;
    lg_flush(lg.now + lg.pend * 1000u); /* the end of the play before (the poll's gap): heard since the last poll */
    lg.sit = 0, lg.pend = 0, lg.play_heard = 0, lg.play_len = len;
    lg.bind = 1, lg.skip = 0;
}

void lg_heard(unsigned s) {
    unsigned add = s;
    lg_total += s;
    if (lg.play_len) {
        unsigned room = lg.play_len > lg.play_heard ? lg.play_len - lg.play_heard : 0;
        if (add > room) add = room;
    }
    lg.play_heard += add, lg.pend += add;
}

/* The bytes of s a field keeps: at most LG_FIELD - 1, cut at a whole UTF-8 character. */
static unsigned lg_cut(const char *s) {
    unsigned n = 0;
    while (s[n] && n < LG_FIELD - 1) ++n;
    if (s[n])
        while (n && ((unsigned char)s[n] & 0xc0) == 0x80) --n; /* (not inside a character) */
    return n;
}

/* A field of at most LG_FIELD - 1 bytes, cut at a whole UTF-8 character. */
static void lg_copy(char *d, const char *s) {
    unsigned n = lg_cut(s);
    memcpy(d, s, n);
    d[n] = 0;
}

void lg_norm(char *d, const char *s) {
    unsigned n = lg_cut(s), i;
    for (i = 0; i < n; ++i) d[i] = s[i] == '\t' || s[i] == '\r' || s[i] == '\n' ? ' ' : s[i];
    d[n] = 0;
}

/* The folder of a card path: without /mnt/mmc/ and the file's name. */
static void lg_folder(char *d, const char *path) {
    static const char card[] = "/mnt/mmc/";
    const char *p = path, *end;
    unsigned i;
    for (i = 0; i < sizeof card - 1 && p[i] == card[i]; ++i);
    if (i == sizeof card - 1) p += i;
    for (end = p + strlen(p); end > p && end[-1] != '/'; --end);
    if (end > p) --end;
    i = (unsigned)(end - p);
    if (i > LG_FIELD - 1)
        for (i = LG_FIELD - 1; i && ((unsigned char)p[i] & 0xc0) == 0x80; --i); /* (not inside a character) */
    memcpy(d, p, i);
    d[i] = 0;
}

/* A play of t is a sitting's: a local song file with an album, nothing else playing it (DLNA, a station, a stream, a server). */
static int lg_applies(void *t) {
    return t && *(volatile int *)DMR_SERVERFLAG != 1 && *cc_str(t, REC_ALBUM) && nc_applies(t);
}

/* A field into the line at d in the log's form (lg_norm); the end of d. */
static char *lg_put(char *d, const char *s) {
    lg_norm(d, s);
    return d + strlen(d);
}

/* Love's test, once per sitting at its start: the album is unheard (uh_is: seen after #SINCE, not heard) and has no heard record at all (one marked unheard after it
 * was heard is not new). The view held once around both (uh_is's own hold nests and reads nothing again). */
static int lg_fresh(const char *album) {
    const lg_rec_t *r;
    int fresh;
    lg_acquire();
    lg_view();
    r = lg_find(album);
    fresh = !(r && (r->times || r->mark == 'H')) && uh_is(album);
    lg_release();
    return fresh;
}

/* The sitting of t's album (index + 1), made when there is none: its running time from the album's rows and the durations table. */
static unsigned lg_sitting_of(void *t, unsigned now) {
    const char *alb = cc_str(t, REC_ALBUM);
    unsigned key = lg_key(alb), i, pick = 0, n = 0, j;
    lg_sitting *s;
    void *dq = (void *)0;
    for (i = 0; i < LG_SITTINGS; ++i)
        if (lg.s[i].key == key) return i + 1;
    for (i = 0; i < LG_SITTINGS; ++i) { /* a free slot, else the least recently heard */
        if (!lg.s[i].key) {
            pick = i;
            break;
        }
        if (lg_quiet(now, lg.s[i].last_ms) > lg_quiet(now, lg.s[pick].last_ms)) pick = i;
    }
    s = &lg.s[pick];
    memset(s, 0, sizeof *s);
    s->key = key, s->last_ms = now;
    lg_copy(s->album, alb);
    lg_copy(s->artist, cc_str(t, REC_ARTIST));
    if (getMusicByAlbum(alb) >= 0) dq = *(void **)PDEQ_TOOLS_TMP;
    if (dq) n = deque_size(dq);
    if (n) {
        void *r0 = deque_at(dq, 0);
        dur_acquire();
        for (j = 0; j < n; ++j) {
            void *r = deque_at(dq, j);
            unsigned size;
            int sec = dur_song(r, &size);
            if (sec > 0)
                s->known += (unsigned)sec, ++s->nknown;
            else {
                if (s->nlearnt < LG_TRACKS) s->learnt[s->nlearnt++].key = mb_track_key(r);
                ++s->nunknown;
            }
        }
        dur_release();
        lg_folder(s->folder, cc_str(r0, REC_PATH));
        if (*cc_str(r0, REC_ARTIST)) lg_copy(s->artist, cc_str(r0, REC_ARTIST));
    }
    /* the query's rows are not kept (as na_end does): nothing holds this deque across a tick */
    if (dq) deque_clear(dq);
    s->fresh = (unsigned char)lg_fresh(s->album);
    return pick + 1;
}

/* The heard event of s: its line queued (the oldest drops when LG_PENDING wait). */
static void lg_event(const lg_sitting *s) {
    char *d;
    if (lg.npend == LG_PENDING) {
        memmove(&lg.queue[0], &lg.queue[1], sizeof lg.queue[0] * (LG_PENDING - 1));
        --lg.npend;
    }
    lg.queue[lg.npend].ms = lg.now;
    d = lg_put(lg.queue[lg.npend].text, s->folder);
    *d++ = '\t';
    d = lg_put(d, s->album);
    *d++ = '\t';
    d = lg_put(d, s->artist);
    *d++ = '\n';
    *d = 0;
    ++lg.npend;
}

/* Appends `line` (queued at ms; NULL: only the file's header, as lg_log_open); 1 when it is on the card, 0 when it cannot be (no card, the kill switch, the clock
 * unset, a short write that is not repeated), -1 to try again at the next poll (the file not opened). */
static int lg_write(const char *line, unsigned ms) {
    char buf[LG_LINE + 64];
    unsigned now = (unsigned)time((long *)0), n = 0;
    int fd, w, fresh;
    if (now < SC_CLOCK_MIN || !m1_card_mounted() || home_off()) return 0;
    mkdir(CARD_DIR, 0755);
    fd = open(LG_LOG, O_WRONLY | O_CREAT | O_APPEND, 0644);
    if (fd < 0) return -1;
    fresh = lseek(fd, 0, 2) == 0;
    if (fresh) n = (unsigned)snprintf(buf, sizeof buf, "%s#SINCE\t%u\n", LG_HEADER, now);
    if (line) n += (unsigned)snprintf(buf + n, sizeof buf - n, "%u\tH\t%s", now - (lg.now - ms) / 1000, line);
    w = n && n < sizeof buf ? write(fd, buf, n) : (int)n; /* (nothing to write is done) */
    if (n) fsync(fd);
    close(fd);
    return w > 0 || !n;
}

__attribute__((used, retain)) /* the pages that need the log call it; the tests call it */
int lg_log_open(void) {
    return lg_write((const char *)0, 0);
}

/* The waiting lines, oldest first, as far as they can be written now. */
static void lg_drain(void) {
    unsigned i = 0;
    if (!lg.npend) return;
    if ((unsigned)time((long *)0) < SC_CLOCK_MIN) return; /* the clock is not set: they wait */
    if (!m1_card_mounted() || home_off()) i = lg.npend; /* no card, the kill switch: dropped */
    while (i < lg.npend && lg_write(lg.queue[i].text, lg.queue[i].ms) != -1) ++i;
    if (i) {
        lg.npend -= i;
        memmove(&lg.queue[0], &lg.queue[i], sizeof lg.queue[0] * lg.npend);
    }
}

/* Love's offer: one at a time, RAM only. */
static struct {
    char album[LG_FIELD], artist[LG_FIELD]; /* the sitting's album and album artist */
    unsigned k0, k1; /* the track current at the heard event; the first other track asked about (0 not yet) */
    unsigned done_ms; /* the clock at the tap that added it */
    unsigned char state; /* LOVE_NONE, LOVE_OFFER, LOVE_DONE */
} lo __attribute__((section(".scratch")));

/* The heard event of s: the offer before it goes; a new one when s's album was fresh and is not a favourite (one read of the list). */
static void lg_offer(const lg_sitting *s) {
    lo.state = LOVE_NONE;
    if (!s->fresh || favalbums_has(s->album)) return;
    memcpy(lo.album, s->album, LG_FIELD);
    memcpy(lo.artist, s->artist, LG_FIELD);
    lo.k0 = lg.tkey, lo.k1 = 0;
    lo.state = LOVE_OFFER;
}

/* The offer's lifetime, at each play the poll binds (lit or dark): k0's track again or the next one (k1) keep it, a third ends it for good. */
static void lg_love_play(unsigned key) {
    if (key == lo.k0 || key == lo.k1) return;
    if (!lo.k1)
        lo.k1 = key;
    else
        lo.state = LOVE_NONE;
}

/* Heard: twice the seconds heard reach the running time (the known, the learnt, the average of those for the rest). */
static void lg_judge(lg_sitting *s) {
    unsigned k, nl = 0, lsum = 0, n, avg, running;
    if (!s->key || s->done) return;
    for (k = 0; k < s->nlearnt; ++k)
        if (s->learnt[k].secs) lsum += s->learnt[k].secs, ++nl;
    n = s->nknown + nl;
    avg = n ? (s->known + lsum) / n : 0;
    running = s->known + lsum + (s->nunknown - nl) * avg;
    if (!running || 2u * s->heard < running) return;
    s->done = 1;
    ++lg_events; /* the heard event: its line is written by lg_drain */
    lg_event(s);
    lg_offer(s);
}

void lg_poll(void *t, unsigned len) {
    unsigned now = time_now_ms(), i;
    /* sittings over: LG_SITTING_MS since their last second heard (the play's pending seconds were heard just now) */
    for (i = 0; i < LG_SITTINGS; ++i) {
        lg_sitting *s = &lg.s[i];
        unsigned quiet = lg_quiet(now, s->last_ms);
        if (!s->key) continue;
        if (lg.sit == i + 1) quiet = quiet > lg.pend * 1000u ? quiet - lg.pend * 1000u : 0;
        if (quiet < LG_SITTING_MS) continue;
        s->key = 0;
        if (lg.sit == i + 1) lg.sit = 0;
    }
    lg.now = now;
    /* the play before was flushed into its sitting (lg_track): judged before this one binds, so a heard event its last seconds made takes its key as k0, and this play,
     * a sitting's or not, is the next */
    if (lg.bind)
        for (i = 0; i < LG_SITTINGS; ++i) lg_judge(&lg.s[i]);
    if (lg.bind) { /* a new play: its sitting now */
        lg.bind = 0;
        lg.skip = !lg_applies(t);
        if (!lg.skip) lg.tkey = mb_track_key(t), lg.sit = lg_sitting_of(t, now);
        if (lo.state == LOVE_OFFER && t) lg_love_play(lg.skip ? mb_track_key(t) : lg.tkey);
    } else if (!lg.sit && !lg.skip && lg.pend)
        lg.sit = lg_sitting_of(t, now); /* its sitting ended (a long pause): a new one, once something is heard again */
    if (len) {
        lg.play_len = len;
        if (lg.play_heard > len) { /* heard before the length was known: no more than it */
            unsigned x = lg.play_heard - len;
            if (x > lg.pend) x = lg.pend;
            lg.play_heard -= x, lg.pend -= x;
        }
        if (lg.sit) {
            lg_sitting *s = &lg.s[lg.sit - 1];
            for (i = 0; i < s->nlearnt; ++i)
                if (s->learnt[i].key == lg.tkey) {
                    if (!s->learnt[i].secs)
                        s->learnt[i].secs = len; /* RAM only: never merged into the durations table */
                    break;
                }
        }
    }
    lg_flush(now);
    for (i = 0; i < LG_SITTINGS; ++i) lg_judge(&lg.s[i]);
    lg_drain();
}

/* ---------------------------------------------------------------------------
 * The view: listens.log and Onpu's snapshot in one table sorted by lg_key, read when a page needs it (lg_view) and again only when either file's size or mtime
 * moved. Per album: Onpu's count plus the M1's H lines dated after the snapshot's mtime (all of them for an album the snapshot does not have, or with no
 * snapshot), the first and last heard of both, the latest mark of both by time (Onpu's dated by the snapshot's mtime). Heap only, held while a page holds it.
 */
#define LV_SLOTS (2 * LG_TABLE_MAX) /* the parse's open-addressing index (a power of two, never full) */
#define LV_HEAD 64 /* the log's head, read apart when only its tail is */

static struct {
    lg_rec_t *t; /* n entries by key */
    unsigned n, users, since, have;
    unsigned sig[4]; /* the log's size and mtime, the snapshot's (~0u: no file) */
} lv __attribute__((section(".scratch")));

static struct {
    lg_rec_t *r; /* entries in the order met */
    unsigned short *slot; /* LV_SLOTS: entry index + 1, 0 free */
    unsigned char *snap; /* the entry has a snapshot row */
    unsigned n;
} lvb __attribute__((section(".scratch")));

static void lv_free(void) {
    free(lv.t);
    lv.t = (lg_rec_t *)0, lv.n = 0, lv.since = 0, lv.have = 0;
}

void lg_acquire(void) { ++lv.users; }

void lg_release(void) {
    if (lv.users && --lv.users) return;
    lv_free();
}

static int lv_stat(const char *path, unsigned *sig) {
    unsigned st[40];
    memset(st, 0, sizeof st);
    if (__xstat(3, path, st) != 0) {
        sig[0] = sig[1] = ~0u;
        return 0;
    }
    sig[0] = st[0x30 / 4], sig[1] = st[0x40 / 4]; /* struct stat, MIPS o32: st_size, st_mtime */
    return 1;
}

/* The entry of title in the parse (made when add and there is room); NULL none. */
static lg_rec_t *lv_get(const char *title, int add) {
    unsigned key = lg_key(title), h = key & (LV_SLOTS - 1), s;
    lg_rec_t *r;
    while ((s = lvb.slot[h]) != 0) {
        if (lvb.r[s - 1].key == key) return &lvb.r[s - 1];
        h = (h + 1) & (LV_SLOTS - 1);
    }
    if (!add || lvb.n >= LG_TABLE_MAX) return (lg_rec_t *)0;
    r = &lvb.r[lvb.n++];
    lvb.slot[h] = (unsigned short)lvb.n;
    memset(r, 0, sizeof *r);
    r->key = key;
    return r;
}

/* A decimal field (empty: 0 when empty is allowed); 0 when it is not a number. */
static int lv_num(const char *s, unsigned *v, int empty) {
    unsigned n = 0, d = 0;
    if (!*s) {
        *v = 0;
        return empty;
    }
    for (; *s; ++s, ++d) {
        unsigned c = (unsigned)(*s - '0');
        if (c > 9u || d >= 10 || n > (0xFFFFFFFFu - c) / 10) return 0; /* (past 32 bits: malformed, never wrapped) */
        n = n * 10 + c;
    }
    *v = n;
    return 1;
}

/* The line [l, e) split at its tabs into f (NULs written over them); the field count, or 0 when it has more than max. */
static unsigned lv_fields(char *l, char *e, char **f, unsigned max) {
    unsigned n = 1;
    *e = 0;
    f[0] = l;
    for (; l < e; ++l)
        if (*l == '\t') {
            if (n == max) return 0;
            *l = 0;
            f[n++] = l + 1;
        }
    return n;
}

static void lv_heard(lg_rec_t *r, unsigned t) {
    if (t && (!r->first || t < r->first)) r->first = t;
    if (t > r->last) r->last = t;
}

/* A row of the snapshot: folder, album, artist, first, last, times, mark. */
static void lv_snap_row(char *l, char *e, unsigned mtime) {
    char *f[7];
    unsigned first, last, times;
    lg_rec_t *r;
    if (lv_fields(l, e, f, 7) != 7 || !*f[1] || !lv_num(f[3], &first, 1) || !lv_num(f[4], &last, 1) ||
        !lv_num(f[5], &times, 1))
        return;
    if (*f[6] && ((*f[6] != 'H' && *f[6] != 'U') || f[6][1])) return;
    if (!(r = lv_get(f[1], 1))) return;
    lvb.snap[r - lvb.r] = 1;
    r->times += times;
    lv_heard(r, first);
    lv_heard(r, last);
    if (*f[6] && mtime >= r->mark_t) r->mark = *f[6], r->mark_t = mtime;
}

/* A line of the log: time, kind (H, M or U), folder, album, artist. snap: the snapshot's mtime, 0 none. */
static void lv_log_row(char *l, char *e, unsigned snap) {
    char *f[5];
    unsigned t;
    lg_rec_t *r;
    if (lv_fields(l, e, f, 5) != 5 || !lv_num(f[0], &t, 0) || !t || f[1][1] || !*f[3]) return;
    if (*f[1] != 'H' && *f[1] != 'M' && *f[1] != 'U') return;
    if (!(r = lv_get(f[3], 1))) return;
    if (*f[1] == 'H') {
        lv_heard(r, t);
        if (!snap || t > snap || !lvb.snap[r - lvb.r])
            ++r->times; /* earlier lines are Onpu's count already (Ruling 4) */
    } else if (t > r->mark_t)
        r->mark = *f[1] == 'M' ? 'H' : 'U', r->mark_t = t;
}

/* Up to want bytes of fd from off into buf; the count read. */
static unsigned lv_load(int fd, unsigned off, char *buf, unsigned want) {
    unsigned n = 0;
    int r;
    if (off && lseek(fd, (long)off, 0) != (long)off) return 0;
    while (n < want && (r = read(fd, buf + n, want - n)) > 0) n += (unsigned)r;
    return n;
}

/* Each whole line of buf[s, n) (one not ended by a newline is dropped; '#' lines skipped) to row. */
static void lv_lines(char *buf, unsigned s, unsigned n, void (*row)(char *, char *, unsigned), unsigned arg) {
    while (s < n) {
        char *l = buf + s, *e = l;
        while (e < buf + n && *e != '\n') ++e;
        if (e == buf + n) break;
        s = (unsigned)(e - buf) + 1;
        if (*l != '#' && e > l) row(l, e, arg);
    }
}

static int lv_starts(const char *s, unsigned n, const char *p) {
    for (; *p; ++p, ++s, --n)
        if (!n || *s != *p) return 0;
    return 1;
}

/* The snapshot into the parse: its first LG_READ_MAX bytes, when it has its header. */
static void lv_snap(char *buf, unsigned size, unsigned mtime) {
    int fd = open(LG_ONPU, O_RDONLY, 0);
    unsigned n;
    if (fd < 0) return;
    n = lv_load(fd, 0, buf, size < LG_READ_MAX ? size : LG_READ_MAX);
    close(fd);
    if (lv_starts(buf, n, "#ONPU-LISTENS/1\n")) lv_lines(buf, 0, n, lv_snap_row, mtime);
}

/* #SINCE from the log's head (its second line), when the head has the header; 0 none. */
static unsigned lv_since(const char *h, unsigned n) {
    unsigned k = sizeof LG_HEADER - 1, v = 0;
    const char *p;
    if (!lv_starts(h, n, LG_HEADER) || !lv_starts(h + k, n - k, "#SINCE\t")) return 0;
    for (p = h + k + 7; p < h + n && (unsigned)(*p - '0') <= 9u; ++p) v = v * 10 + (unsigned)(*p - '0');
    return p < h + n && *p == '\n' ? v : 0;
}

/* The log into the parse: all of it up to LG_READ_MAX bytes, else its head (for the header and #SINCE) and its newest LG_READ_MAX bytes from the first line that
 * starts in them. snap: the snapshot's mtime, 0 none. */
static void lv_log(char *buf, unsigned size, unsigned snap) {
    char head[LV_HEAD];
    int fd = open(LG_LOG, O_RDONLY, 0);
    unsigned n, s = 0;
    if (fd < 0) return;
    if (size <= LG_READ_MAX) {
        n = lv_load(fd, 0, buf, LG_READ_MAX);
        lv.since = lv_since(buf, n);
    } else {
        lv.since = lv_since(head, lv_load(fd, 0, head, sizeof head));
        n = lv.since ? lv_load(fd, size - LG_READ_MAX - 1, buf, LG_READ_MAX + 1)
                     : 0; /* (the byte before: a line that starts at the cut is whole) */
        while (s < n && buf[s++] != '\n') {
        }
    }
    close(fd);
    if (lv.since) lv_lines(buf, s, n, lv_log_row, snap);
}

static const lg_rec_t *lv_sorting __attribute__((section(".scratch")));

static int lv_cmp(unsigned a, unsigned b) {
    if (lv_sorting[a].key != lv_sorting[b].key) return lv_sorting[a].key < lv_sorting[b].key ? -1 : 1;
    return a < b ? -1 : a > b;
}

/* Both files parsed into lv (which is empty); 0 when memory ran out (lv left empty, so the next view tries again). */
static int lv_parse(const unsigned *sig) {
    char *buf = calloc(LG_READ_MAX + 2, 1);
    unsigned *ord = (unsigned *)0, i;
    int ok;
    memset(&lvb, 0, sizeof lvb);
    lvb.r = calloc(LG_TABLE_MAX, sizeof *lvb.r);
    lvb.slot = calloc(LV_SLOTS, sizeof *lvb.slot);
    lvb.snap = calloc(LG_TABLE_MAX, 1);
    ok = buf && lvb.r && lvb.slot && lvb.snap;
    if (ok) {
        if (sig[2] != ~0u) lv_snap(buf, sig[2], sig[3]);
        if (sig[0] != ~0u) lv_log(buf, sig[0], sig[2] != ~0u ? sig[3] : 0);
    }
    free(buf);
    if (ok && lvb.n) {
        ord = calloc(lvb.n, sizeof *ord);
        lv.t = ord ? calloc(lvb.n, sizeof *lv.t) : (lg_rec_t *)0;
        if (lv.t) {
            for (i = 0; i < lvb.n; ++i) ord[i] = i;
            lv_sorting = lvb.r;
            cc_heapsort(ord, lvb.n, lv_cmp);
            for (i = 0; i < lvb.n; ++i) lv.t[i] = lvb.r[ord[i]];
            lv.n = lvb.n;
        } else
            ok = 0;
    }
    free(ord);
    free(lvb.r), free(lvb.slot), free(lvb.snap);
    memset(&lvb, 0, sizeof lvb);
    if (!ok) lv.since = 0;
    return ok;
}

int lg_view(void) {
    unsigned sig[4];
    if (home_off() || !m1_card_mounted()) {
        lv_free();
        return 0;
    }
    lv_stat(LG_LOG, sig);
    lv_stat(LG_ONPU, sig + 2);
    if (lv.have && sig[0] == lv.sig[0] && sig[1] == lv.sig[1] && sig[2] == lv.sig[2] && sig[3] == lv.sig[3])
        return (int)lv.n;
    lv_free();
    if ((sig[0] != ~0u || sig[2] != ~0u) && !lv_parse(sig))
        return 0; /* (no signature kept: the next view tries again; neither file: empty, nothing allocated) */
    memcpy(lv.sig, sig, sizeof sig);
    lv.have = 1;
    return (int)lv.n;
}

const lg_rec_t *lg_find(const char *title) {
    unsigned key, lo = 0, hi = lv.n;
    char norm[LG_FIELD];
    if (!title || !lv.n) return (const lg_rec_t *)0;
    lg_norm(norm, title); /* (the log's form: the view's key) */
    key = lg_key(norm);
    while (lo < hi) {
        unsigned mid = (lo + hi) / 2;
        if (lv.t[mid].key < key)
            lo = mid + 1;
        else
            hi = mid;
    }
    return lo < lv.n && lv.t[lo].key == key ? &lv.t[lo] : (const lg_rec_t *)0;
}

__attribute__((used, retain)) /* Unheard (Task 5) reads it; the tests call it */
unsigned
lg_since(void) {
    return lv.since;
}

/* ---------------------------------------------------------------------------
 * Love: the pill's state and its tap (the offer is made by lg_offer at the heard event).
 */
__attribute__((used, retain)) /* Now Playing and the mini player call it; the tests call it */
int love_state(unsigned track_key) {
    if (lo.state == LOVE_DONE && time_now_ms() - lo.done_ms >= LOVE_DONE_MS) lo.state = LOVE_NONE;
    if (lo.state != LOVE_OFFER) return lo.state;
    /* shown only on the offer's tracks (no track, or one the poll has not bound yet: not shown); nothing advanced here */
    return track_key && (track_key == lo.k0 || track_key == lo.k1) ? LOVE_OFFER : LOVE_NONE;
}

__attribute__((used, retain)) /* the pill's tap; the tests call it */
int love_tap(void) {
    if (lo.state != LOVE_OFFER) return 0;
    if (home_off() || favalbums_has(lo.album)) { /* a favourite meanwhile: never toggled off */
        lo.state = LOVE_NONE;
        return 0;
    }
    if (favalbums_toggle(lo.album, lo.artist) != 1) return 0; /* (not written: the offer stays) */
    lo.state = LOVE_DONE, lo.done_ms = time_now_ms();
    return 1;
}
