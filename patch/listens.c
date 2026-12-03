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
    unsigned char done, fresh; /* heard (the event fired); fresh: made and not yet offered (Task 9) */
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

/* A field of at most LG_FIELD - 1 bytes, cut at a whole UTF-8 character. */
static void lg_copy(char *d, const char *s) {
    unsigned n = 0;
    while (s[n] && n < LG_FIELD - 1) ++n;
    if (s[n])
        while (n && ((unsigned char)s[n] & 0xc0) == 0x80) --n; /* (not inside a character) */
    memcpy(d, s, n);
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
        if (now - lg.s[i].last_ms > now - lg.s[pick].last_ms) pick = i;
    }
    s = &lg.s[pick];
    memset(s, 0, sizeof *s);
    s->key = key, s->last_ms = now, s->fresh = 1;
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
    return pick + 1;
}

/* A field into the line at d, a tab, CR or LF a space; the end of d. */
static char *lg_put(char *d, const char *s) {
    for (; *s; ++s) *d++ = *s == '\t' || *s == '\r' || *s == '\n' ? ' ' : *s;
    return d;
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
    ++lg_events; /* the heard event: its line is written by lg_drain, Task 8 makes the offer */
    lg_event(s);
}

void lg_poll(void *t, unsigned len) {
    unsigned now = time_now_ms(), i;
    /* sittings over: LG_SITTING_MS since their last second heard (the play's pending seconds were heard just now) */
    for (i = 0; i < LG_SITTINGS; ++i) {
        lg_sitting *s = &lg.s[i];
        unsigned quiet = now - s->last_ms;
        if (!s->key) continue;
        if (lg.sit == i + 1) quiet = quiet > lg.pend * 1000u ? quiet - lg.pend * 1000u : 0;
        if (quiet < LG_SITTING_MS) continue;
        s->key = 0;
        if (lg.sit == i + 1) lg.sit = 0;
    }
    lg.now = now;
    if (lg.bind) { /* a new play: its sitting now */
        lg.bind = 0;
        lg.skip = !lg_applies(t);
        if (!lg.skip) lg.tkey = mb_track_key(t), lg.sit = lg_sitting_of(t, now);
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
