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
#include "listens.h"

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
    ++lg_events; /* the heard event: Task 3 writes the line, Task 8 makes the offer */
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
}
