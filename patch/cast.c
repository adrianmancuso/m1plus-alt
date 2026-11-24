/* Play On's engine (declared in patch/cast.h): local playback mirrored to a UPnP renderer.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * Mirror mode: stock keeps playing the queue, muted, so its queue, auto-advance, Now Playing and scrobbling stay stock's; the engine mirrors the track, pause, resume and seeks to the
 * renderer with AVTransport:1 SOAP calls, and the renderer fetches the files from the media server (patch/castsrv.c).
 *
 * Two halves, both alive only while casting (docs/modules/safety.md):
 * - The UI thread's 500 ms timer (ce_tick): Wi-Fi, the worker's failure report, a snapshot of the player (status, position, the current and the next queue record), the mute (on while
 *   the current track is castable, off once it is not), the standby hold while playing, and the snapshot handed to the worker under a sequence word (odd while written: the worker
 *   copies, then checks the word is unchanged and even).
 * - The worker thread (ce_round every 250 ms, 1 s after a failed call): the SOAP calls, each net_perform with connect 2 s and total 5 s, cancelled by the transfer callback when casting
 *   ends. It reports failed calls in a row (3, over 4 s) through ce_failed; it never touches the timer, the mute or the server. Its state (w) is its own; a new worker is started only once the last one has left
 *   (ce_live), by cast_begin or else by the tick.
 *
 * Ending (cast_end: the user, Wi-Fi lost, the renderer failed) bumps the generation the worker runs under, removes the timer (unless the timer's own callback ends it: RET_OK), unmutes
 * and stops the server. A worker whose session the user ended sends one Stop (connect 2 s, total 3 s) as it leaves, so the renderer does not play on beside the player.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "covercache.h"
#include "cast.h"
#include "net.h"

#define CE_TICK_MS 500
#define CE_ROUND_US 250000
#define CE_SEEK_MS 3000 /* a jump of the local position beyond this from where the clock says it should be is a seek */
#define CE_RESTART_S 3 /* a backward jump to under this many seconds is the track starting again: sent again */
#define CE_POLL_MS 2000 /* GetPositionInfo */
#define CE_WAIT_MS 8000 /* local is on the queued next: the renderer is given this long to get there itself */
#define CE_END_S \
    5 /* the last look at a track this close to its end: its successor came by itself (else a skip, sent at once) */
#define CE_FAILS 3 /* failed calls in a row ... */
#define CE_FAIL_MS \
    4000 /* ... over at least this long (a renderer answers 701 while it changes track): the renderer is lost */
#define CE_RETRY_US 1000000 /* the worker's pause after a round with a failed call */
#define CE_PATH 512 /* cs_publish's limit */
#define CE_TEXT 192
#define CE_URL 160
#define CE_ENV 9216
#define CE_ARG 8192
#define CE_DIDL 3072
#define CE_RESP 4096

#define CE_STATE __attribute__((section(".scratch")))

typedef struct {
    int ok; /* castable */
    char path[CE_PATH], title[CE_TEXT], artist[CE_TEXT], album[CE_TEXT];
} ce_track_t;

typedef struct {
    int status, pos, len; /* mclGetPlayStatus; seconds into the track; its length (0 unknown) */
    int vol; /* the player's volume (0..100) */
    unsigned at; /* CLOCK_MONOTONIC ms when it was taken */
    ce_track_t cur, next; /* next.path "" when there is none */
} ce_snap_t;

/* UI thread */
static struct {
    struct cast_dev dev;
    unsigned timer;
    int on, why, muted, spawned, in_timer;
} ce CE_STATE;

static volatile unsigned ce_gen CE_STATE; /* the session; bumped by every begin and end */
static volatile int ce_live CE_STATE; /* a worker thread exists */
static volatile int ce_failed CE_STATE; /* worker -> tick: 3 failed calls in a row */
static volatile unsigned ce_bye CE_STATE; /* the session the user ended: its worker sends Stop as it leaves */
static volatile unsigned ce_seq CE_STATE; /* the snapshot's sequence: odd while written, 0 never */
static ce_snap_t ce_pub CE_STATE;

/* the worker's own */
static struct {
    unsigned gen, seq;
    ce_snap_t s;
    char control[sizeof ce.dev.control];
    char volume[sizeof ce.dev.volume]; /* RenderingControl ("" none) */
    int vol_ok, vol_base; /* the player's volume the renderer's last followed */
    char cur_path[CE_PATH], cur_url[CE_URL]; /* the track the renderer was given ("" none) */
    char next_path[CE_PATH], next_url[CE_URL]; /* the one given as Next */
    int sent; /* the transport state last asked for: 1 stopped, 2 playing, 3 paused */
    int stopped; /* Stop sent for an uncastable track */
    int fails, retry; /* failed calls in a row; a call of this round failed */
    unsigned fail_at; /* the first of them */
    int last_pos, last_len; /* the current track's position and length when last seen */
    int ref_ok, ref_pos, ref_play; /* where the local position was last seen, for the seek check */
    unsigned ref_at;
    unsigned poll_at; /* the last GetPositionInfo */
    int waiting;
    unsigned wait_at;
} w CE_STATE;

static int ce_same(const char *a, const char *b) {
    while (*a && *a == *b) a++, b++;
    return *a == *b;
}

static unsigned ce_len(const char *s) {
    unsigned n = 0;
    while (s[n]) n++;
    return n;
}

/* s (n bytes) into out, cut on a UTF-8 character boundary to fit: 1, or 0 when it was cut */
static int ce_copy(char *out, unsigned size, const char *s, unsigned n) {
    int whole = n < size;
    if (!whole) {
        n = size - 1;
        while (n && ((unsigned char)s[n] & 0xc0) == 0x80) n--;
    }
    memcpy(out, s, n);
    out[n] = 0;
    return whole;
}

static unsigned ce_ms(void) {
    struct {
        int sec, nsec;
    } ts = {0, 0};
    clock_gettime(1, &ts);
    return (unsigned)ts.sec * 1000u + (unsigned)ts.nsec / 1000000u;
}

/* ---- the snapshot (UI thread) */

/* A castable track: a file under /mnt/, not a CUE track, a type in the MIME map. */
static void ce_track(ce_track_t *t, void *rec) {
    const char *path = cc_str(rec, REC_PATH), *title = cc_str(rec, REC_TITLE), *p, *base = path, *dot = 0;
    int cue = *(int *)((char *)rec + REC_CUE_START) || *(int *)((char *)rec + REC_CUE_END);
    t->ok = ce_copy(t->path, sizeof t->path, path, ce_len(path)) && path[0] == '/' && path[1] == 'm' &&
            path[2] == 'n' && path[3] == 't' && path[4] == '/' && !cue && cx_mime(path);
    for (p = path; *p; p++)
        if (*p == '/')
            base = p + 1, dot = 0;
        else if (*p == '.')
            dot = p;
    if (*title)
        ce_copy(t->title, sizeof t->title, title, ce_len(title));
    else /* no tag title: the file name without its extension */
        ce_copy(t->title, sizeof t->title, base, (unsigned)((dot && dot > base ? dot : p) - base));
    title = cc_str(rec, REC_ARTIST);
    ce_copy(t->artist, sizeof t->artist, title, ce_len(title));
    title = cc_str(rec, REC_ALBUM);
    ce_copy(t->album, sizeof t->album, title, ce_len(title));
}

static void ce_snapshot(ce_snap_t *s) {
    void *q = *(void **)PLAY_QUEUE, *rec;
    int pos = mclGetPlayPos(), len = 0, mode, n, next;
    memset(s, 0, sizeof *s);
    s->status = mclGetPlayStatus();
    s->vol = *(int *)G_VOLUME;
    if (get_playtimeandlength(&s->pos, &len) != 1 || s->pos < 0) s->pos = len = 0;
    s->len = len > 0 ? len : 0;
    s->at = ce_ms();
    n = q ? (int)deque_size(q) : 0;
    if (pos < 0 || pos >= n || !(rec = deque_at(q, (unsigned)pos))) return;
    ce_track(&s->cur, rec);
    /* the track stock plays after this one: the next row in order (Shuffle reorders the queue itself), the first after the last with Repeat all, none with Repeat one */
    mode = mclGetPlayMode();
    next = mode == MODE_ORDER ? pos + 1 : mode == MODE_REPEAT_ALL ? (pos + 1 < n ? pos + 1 : 0) : -1;
    if (next >= 0 && next < n && next != pos && (rec = deque_at(q, (unsigned)next))) ce_track(&s->next, rec);
}

static void ce_publish(const ce_snap_t *s) {
    ++ce_seq;
    __sync_synchronize();
    memcpy(&ce_pub, s, sizeof ce_pub);
    __sync_synchronize();
    ++ce_seq;
}

/* ---- the UI side */

static void *ce_main(void *arg);

/* A worker for the current session, its state fresh (only when none is left: ce_live): 1, or 0 when the thread could not be made. */
static int ce_spawn(void) {
    unsigned long th = 0;
    memset(&w, 0, sizeof w);
    w.gen = ce_gen;
    memcpy(w.control, ce.dev.control, sizeof w.control);
    memcpy(w.volume, ce.dev.volume, sizeof w.volume);
    ce.spawned = 1;
    ce_live = 1;
    __sync_synchronize();
    if (pthread_create(&th, (const void *)0, ce_main, (void *)(unsigned long)w.gen)) {
        ce_live = 0;
        return 0;
    }
    pthread_detach(th);
    return 1;
}

static void ce_stop(int why, int bye) {
    if (!ce.on) return;
    ce.on = 0;
    ce.why = why;
    if (bye) ce_bye = ce_gen;
    __sync_synchronize();
    ++ce_gen;
    if (!ce.in_timer) m1_timer_stop(&ce.timer);
    mclSetMute(0);
    ce.muted = 0;
    cs_stop();
}

void cast_end(int why) { ce_stop(why, !why); }

void ce_tick(void) {
    ce_snap_t s;
    if (!ce.on) return;
    if (networkGetConnectStatus() <= 0) {
        cast_end(1);
        return;
    }
    if (ce_failed) {
        cast_end(2);
        return;
    }
    ce_snapshot(&s);
    if (s.cur.ok) { /* every tick: stock's own start of a track may unmute */
        mclSetMute(1);
        ce.muted = 1;
    } else if (ce.muted) {
        mclSetMute(0);
        ce.muted = 0;
    }
    if (s.status == 2) { /* the music plays on (elsewhere): no standby, as for a playing track */
        reset_poweroptions_timer(1, 1, 0);
        if (*(int *)DACOFF_TIME > 0) *(int *)DACOFF_TIME = 0;
    }
    ce_publish(&s);
    if (!ce.spawned && !ce_live && !ce_spawn()) cast_end(2);
}

static int ce_timer(const void *unused) {
    (void)unused;
    ce.in_timer = 1;
    ce_tick();
    ce.in_timer = 0;
    if (ce.on) return RET_REPEAT;
    ce.timer = 0;
    return RET_OK;
}

int cast_begin(const struct cast_dev *d) {
    if (!d || !d->control[0]) return 0;
    if (ce.on) cast_end(0);
    if (networkGetConnectStatus() <= 0) return 0;
    net_init();
    if (cs_start() < 0) return 0;
    memcpy(&ce.dev, d, sizeof ce.dev);
    ce.dev.name[sizeof ce.dev.name - 1] = 0;
    ce.dev.control[sizeof ce.dev.control - 1] = ce.dev.volume[sizeof ce.dev.volume - 1] = 0;
    ce_failed = 0;
    ce.why = ce.muted = ce.spawned = 0;
    ++ce_gen;
    ce.on = 1;
    ce.timer = timer_add(ce_timer, (void *)0, CE_TICK_MS);
    if (!ce.timer || (!ce_live && !ce_spawn())) {
        ce_stop(0, 0);
        return 0;
    }
    ce_tick();
    return ce.on;
}

int cast_active(void) { return ce.on; }

const char *cast_name(void) { return ce.dev.name; }

int cast_status(void) { return ce.on ? 1 : ce.why ? 2 : 0; }

int cast_why(void) { return ce.why; }

/* ---- the worker: SOAP */

typedef struct {
    char *buf;
    unsigned n, cap;
} ce_body_t;

static unsigned ce_write(char *data, unsigned size, unsigned nmemb, void *user) {
    ce_body_t *b = (ce_body_t *)user;
    unsigned n = size * nmemb, room = b->cap - 1 - b->n;
    if (n < room) room = n;
    memcpy(b->buf + b->n, data, room);
    b->n += room;
    return n; /* the rest of a long answer is dropped, not an error */
}

static int ce_xfer(void *user, long long dltotal, long long dlnow, long long ultotal, long long ulnow) {
    return ce_gen != (unsigned)(unsigned long)user;
}

static void ce_cat(char *out, unsigned *n, const char *s) {
    unsigned k = ce_len(s);
    memcpy(out + *n, s, k + 1);
    *n += k;
}

#define CE_BYE 1 /* the farewell Stop of an ended session: not cancelled, total 3 s, not counted */
#define CE_RC 2 /* a RenderingControl action (the volume): not counted */

/* action (args: raw XML) to the renderer; the answer into resp (rsize, may be 0). 1 done; 0 failed (counted unless flagged: the third in a row is reported) or cancelled (not
 * counted). flags: CE_BYE, CE_RC. */
static int ce_call(unsigned gen, const char *action, const char *args, char *resp, unsigned rsize, int flags) {
    int bye = flags & CE_BYE, rc = flags & CE_RC;
    char env[CE_ENV], hdr[96], sink[64];
    void *hl[6];
    ce_body_t b = {resp ? resp : sink, 0, resp ? rsize : sizeof sink};
    net_req_t q;
    unsigned n = 0;
    int len = cx_soap(env, sizeof env, rc, action, args);
    if (len < 0) return 0;
    ce_cat(hdr, &n,
           rc ? "SOAPACTION: \"urn:schemas-upnp-org:service:RenderingControl:1#"
              : "SOAPACTION: \"urn:schemas-upnp-org:service:AVTransport:1#");
    ce_cat(hdr, &n, action);
    ce_cat(hdr, &n, "\"");
    /* a curl_slist of three: the action, the type, and no "Expect: 100-continue" (a renderer may not answer it: a second's stall) */
    hl[0] = hdr, hl[1] = &hl[2];
    hl[2] = (void *)"Content-Type: text/xml; charset=\"utf-8\"", hl[3] = &hl[4];
    hl[4] = (void *)"Expect:", hl[5] = (void *)0;
    memset(&q, 0, sizeof q);
    q.url = rc ? w.volume : w.control;
    q.write = ce_write;
    q.wdata = &b;
    q.headers = hl;
    q.post = env;
    q.post_len = (unsigned)len;
    q.connect_s = 2, q.total_s = bye ? 3 : 5;
    q.flags = NET_FAIL;
    if (!bye) q.xfer = ce_xfer, q.xdata = (void *)(unsigned long)gen;
    net_perform(&q);
    b.buf[b.n] = 0;
    if (bye) return !q.rc;
    if (ce_gen != gen) return 0;
    if (rc) return !q.rc && q.http < 400;
    if (q.rc || q.http >= 400) {
        unsigned now = ce_ms();
        if (!w.fails++) w.fail_at = now;
        if (w.fails >= CE_FAILS && now - w.fail_at >= CE_FAIL_MS) ce_failed = 1;
        w.retry = 1;
        return 0;
    }
    w.fails = 0;
    return 1;
}

/* GetPositionInfo's TrackURI into uri ("" when it has none): 1, or 0 when the call failed */
static int ce_track_uri(unsigned gen, char *uri, unsigned size) {
    char resp[CE_RESP];
    uri[0] = 0;
    if (!ce_call(gen, "GetPositionInfo", "", resp, sizeof resp, 0)) return 0;
    if (!cx_value(resp, "TrackURI", uri, size)) uri[0] = 0;
    w.poll_at = ce_ms();
    return 1;
}

/* SetAVTransportURI (next 0) or SetNextAVTransportURI (1) of t at url, the DIDL-Lite escaped once more as the metadata argument (left empty when it does not fit) */
static int ce_set_uri(unsigned gen, const ce_track_t *t, const char *url, int next) {
    char didl[CE_DIDL], args[CE_ARG];
    unsigned n = 0;
    int k;
    ce_cat(args, &n, next ? "<NextURI>" : "<CurrentURI>");
    if ((k = cx_escape(url, args + n, CE_URL * 6)) < 0) return 0;
    n += (unsigned)k;
    ce_cat(args, &n, next ? "</NextURI><NextURIMetaData>" : "</CurrentURI><CurrentURIMetaData>");
    if (cx_didl(didl, sizeof didl, t->title, t->artist, t->album, url, cx_mime(t->path)) >= 0 &&
        (k = cx_escape(didl, args + n, sizeof args - n - 32)) >= 0)
        n += (unsigned)k;
    else
        args[n] = 0;
    ce_cat(args, &n, next ? "</NextURIMetaData>" : "</CurrentURIMetaData>");
    return ce_call(gen, next ? "SetNextAVTransportURI" : "SetAVTransportURI", args, 0, 0, 0);
}

/* the local position from now on is where the renderer is taken to be (pos seconds, at) */
static void ce_ref(int pos, unsigned at, int playing) {
    w.ref_ok = 1, w.ref_pos = pos, w.ref_at = at, w.ref_play = playing;
}

/* The current track sent: published (url NULL) or the URL it already has; the renderer is then stopped on it (the status rule plays or pauses it) and taken to be at 0 (the seek rule
 * moves it to the local position). */
static int ce_send(unsigned gen, const char *url) {
    char made[CE_URL];
    const ce_snap_t *s = &w.s;
    if (!url) {
        if (cs_url(cs_publish(s->cur.path), s->cur.path, made, sizeof made) < 0) return 0;
        url = made;
    }
    if (!ce_set_uri(gen, &s->cur, url, 0)) return 0;
    if (url != w.cur_url) ce_copy(w.cur_url, sizeof w.cur_url, url, ce_len(url));
    memcpy(w.cur_path, s->cur.path, sizeof w.cur_path);
    w.next_path[0] = w.next_url[0] = 0;
    w.sent = 1, w.stopped = w.waiting = 0;
    w.poll_at = ce_ms();
    ce_ref(0, s->at, 1);
    return 1;
}

/* The latest snapshot into w.s: 1 when there is one (it may be the one taken before) */
static int ce_take(void) {
    ce_snap_t tmp;
    unsigned q = ce_seq;
    if (q && !(q & 1) && q != w.seq) {
        __sync_synchronize();
        memcpy(&tmp, (const void *)&ce_pub, sizeof tmp);
        __sync_synchronize();
        if (ce_seq == q) {
            memcpy(&w.s, &tmp, sizeof w.s);
            w.seq = q;
        }
    }
    return w.seq != 0;
}

/* The player's volume step since the last look, made on the renderer's own level (kept when changed in its app): GetVolume, then SetVolume moved by the same step, 0..100. A failed
 * step is dropped. */
static void ce_volume(unsigned gen) {
    char resp[CE_RESP], v[8], args[96];
    unsigned n = 0;
    int cur = 0, i, step = w.s.vol - w.vol_base;
    w.vol_base = w.s.vol;
    if (!step || !w.volume[0] || !ce_call(gen, "GetVolume", "<Channel>Master</Channel>", resp, sizeof resp, CE_RC) ||
        !cx_value(resp, "CurrentVolume", v, sizeof v) || v[0] < '0' || v[0] > '9')
        return;
    for (i = 0; v[i] >= '0' && v[i] <= '9' && cur <= 100; ++i) cur = cur * 10 + v[i] - '0';
    cur += step;
    cur = cur < 0 ? 0 : cur > 100 ? 100 : cur;
    ce_cat(args, &n, "<Channel>Master</Channel><DesiredVolume>");
    if (cur >= 100) args[n++] = '1';
    if (cur >= 10) args[n++] = (char)('0' + cur / 10 % 10);
    args[n++] = (char)('0' + cur % 10);
    args[n] = 0;
    ce_cat(args, &n, "</DesiredVolume>");
    ce_call(gen, "SetVolume", args, 0, 0, CE_RC);
}

/* How far (ms) the local position s is from where the clock puts it since the last look (negative: behind) */
static int ce_drift(const ce_snap_t *s) {
    return s->pos * 1000 - (w.ref_pos * 1000 + (w.ref_play ? (int)(s->at - w.ref_at) : 0));
}

static void ce_round(unsigned gen) {
    const ce_snap_t *s = &w.s;
    char uri[CE_URL], args[64];
    unsigned now, n;
    int diff, st = 0;
    if (gen != ce_gen || gen != w.gen || !ce_take()) return;
    now = ce_ms();
    st = s->status;
    if (!w.vol_ok) w.vol_ok = 1, w.vol_base = s->vol; /* the renderer's volume is left as it is at the start */

    /* not castable: Stop once (only what we sent; the renderer's own music is left alone), then wait for a castable track */
    if (!s->cur.ok) {
        if (w.cur_url[0] && !w.stopped) {
            if (!ce_call(gen, "Stop", "", 0, 0, 0)) return;
            w.stopped = 1;
        }
        w.cur_path[0] = w.next_path[0] = 0;
        w.sent = 1, w.waiting = w.ref_ok = 0;
        w.vol_base = s->vol; /* the player's own volume while it is heard */
        return;
    }

    ce_volume(gen);

    /* the same track back at its start (Repeat one, Previous, a seek to 0): the renderer may have finished it, so it is sent again */
    if (w.ref_ok && st >= 2 && s->at != w.ref_at && s->pos < CE_RESTART_S && ce_drift(s) < -CE_SEEK_MS &&
        ce_same(s->cur.path, w.cur_path))
        w.cur_path[0] = 0;

    if (ce_same(s->cur.path, w.cur_path)) w.last_pos = s->pos, w.last_len = s->len;

    /* the track changed */
    if (!ce_same(s->cur.path, w.cur_path)) {
        int queued = w.next_path[0] && ce_same(s->cur.path, w.next_path);
        if (queued && w.last_len &&
            w.last_len - w.last_pos >
                CE_END_S) { /* a skip to it in mid-track: the renderer will not get there itself */
            if (!ce_send(gen, w.next_url)) return;
        } else if (queued) {
            /* the queued next: adopted once the renderer has got there by itself; forced after CE_WAIT_MS */
            int got = ce_track_uri(gen, uri, sizeof uri);
            if (gen != ce_gen) return;
            if (got && ce_same(uri, w.next_url)) {
                memcpy(w.cur_path, w.next_path, sizeof w.cur_path);
                memcpy(w.cur_url, w.next_url, sizeof w.cur_url);
                w.next_path[0] = w.next_url[0] = 0;
                w.sent = 2, w.waiting = 0;
                ce_ref(s->pos, s->at, st == 2); /* the renderer is at its own start: no seek for the lag */
            } else {
                if (!w.waiting) w.waiting = 1, w.wait_at = now;
                if (now - w.wait_at < CE_WAIT_MS || !ce_send(gen, w.next_url)) return;
            }
        } else if (!ce_send(gen, (const char *)0))
            return;
    }

    /* the local status: Pause, Play, Stop. A track sent while paused stays stopped (a stopped renderer rejects Pause and Seek) until Play, which starts it at 0. */
    if (st >= 1 && st <= 3 && st != w.sent && !(st == 3 && w.sent == 1)) {
        if (!ce_call(gen, st == 3 ? "Pause" : st == 2 ? "Play" : "Stop", st == 2 ? "<Speed>1</Speed>" : "", 0, 0, 0))
            return;
        if (st == 2 && w.sent == 1) ce_ref(0, s->at, 1);
        w.sent = st;
    }

    /* a seek: the local position away from where the clock puts it */
    if (w.ref_ok && s->at != w.ref_at && st >= 2 && w.sent != 1) {
        diff = ce_drift(s);
        if (diff > CE_SEEK_MS || diff < -CE_SEEK_MS) {
            n = 0;
            ce_cat(args, &n, "<Unit>REL_TIME</Unit><Target>");
            cx_fmt_hms(s->pos, args + n);
            n += ce_len(args + n);
            ce_cat(args, &n, "</Target>");
            if (!ce_call(gen, "Seek", args, 0, 0, 0)) return; /* the reference stays: the next round seeks again */
        }
        ce_ref(s->pos, s->at, st == 2);
    }

    /* every 2 s: where the renderer is; once it plays the current URL, the next castable track as its Next */
    if (st != 1 && now - w.poll_at >= CE_POLL_MS) {
        if (!ce_track_uri(gen, uri, sizeof uri)) return;
        if (ce_same(uri, w.cur_url) && s->next.ok && !ce_same(s->next.path, w.next_path)) {
            char made[CE_URL];
            if (cs_url(cs_publish(s->next.path), s->next.path, made, sizeof made) < 0 ||
                !ce_set_uri(gen, &s->next, made, 1))
                return;
            memcpy(w.next_path, s->next.path, sizeof w.next_path);
            memcpy(w.next_url, made, sizeof w.next_url);
        }
    }
}

void ce_step(void) { ce_round(ce_gen); }

/* The worker: a round every 250 ms while its session lasts; the user's end: one Stop on the way out. */
static void *ce_main(void *arg) {
    unsigned gen = (unsigned)(unsigned long)arg;
    while (ce_gen == gen) {
        w.retry = 0;
        ce_round(gen);
        if (ce_gen != gen) break;
        usleep(w.retry ? CE_RETRY_US : CE_ROUND_US);
    }
    if (ce_bye == gen && w.cur_url[0] && !w.stopped) ce_call(gen, "Stop", "", 0, 0, CE_BYE);
    __sync_synchronize();
    ce_live = 0;
    return (void *)0;
}
