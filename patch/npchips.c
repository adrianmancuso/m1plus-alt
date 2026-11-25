/* Now Playing's playlist chips (docs/modules/nowplaying.md "Playlist chips"; tools/mod_nowplaying.py chip_row and chip_layout are the asset and the model).
 *
 * Under a smaller cover (np_art_small), a row of the recent playlists (picker_recent, newest first, then the stock list's order) as chips, and a "+" that opens the
 * picker on the playing song. A tap on a chip adds the song to that playlist (the stock row add, as dp_save: checkPlayListExist, getPlayListMaxId, addPlayList), checks the
 * chip and makes it the newest recent playlist; a tap on a checked chip takes the song (every copy of it) out of that playlist alone (so_playlist_remove). The check is the song's real
 * membership (checkPlayListExist per chip), read when the track changes. The row is there only for a local song while at least one playlist exists: podcasts, audiobooks,
 * server tracks, streams and the radio keep the stock layout, with the row hidden and insensitive.
 *
 * Page scoped: the page's tick and window events (patch/nowplaying.c) drive it, on the UI thread. The playlists are read (loadLocalClassList, the browsing class,
 * classinfo[0..1] and the navigation title put back after it, as dp_look) when the page starts and each time it comes back to the front; a track change costs one
 * checkPlayListExist per chip; a tap one database write (a removal then one checkPlayListExist, the chip's state is what the table holds; a tap after a track change no
 * tick has seen first reads that song's membership). A page without the whole row (np_chips, np_chip0..2, np_chip_add and their _t pills) is left as it is. */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "covercache.h"
#include "podcasts.h"
#include "sbapi.h"
#include "sbsrc.h"
#include "radio.h"
#include "picker.h"
#include "songops.h"
#include "minibar.h"
#include "npchips.h"

static const char *const nc_names[NC_N + 1] = {"np_chip0", "np_chip1", "np_chip2", "np_chip_add"};

static struct {
    void *row, *b[NC_N + 1], *t[NC_N + 1]; /* np_chips, the chips (the last is "+") and their pills */
    int ok; /* 1: the page has the whole row */
    int stale; /* 1: the playlists are read again when the row next applies */
    int relay; /* ticks left that lay the chips out again (a label measures in its own font only once the window has opened) */
    int on; /* 1: the row is shown (and the cover small) */
    int got; /* the playlists picked (names, id), at most NC_N */
    int n; /* of them, the chips laid out (the room ends the row) */
    int id[NC_N]; /* each chip's playlist id */
    int in[NC_N]; /* 1: the playing song is in that playlist (the chip is checked) */
    int look[NC_N]; /* the pill's colours applied: 0 none yet, 1 off, 2 checked */
    unsigned key; /* mb_track_key of the song membership was read for, 0 none */
    char name[NC_N][NC_NAME]; /* the picked playlists' names (at most NC_NAME - 1 bytes, whole characters) */
} nc __attribute__((section(".scratch")));

/* The row applies to rec: a local song file (not a podcast episode or an audiobook part), not a server track, not a stream, no station playing. */
static int nc_applies(void *rec) {
    const char *path;
    if (!rec) return 0;
    path = cc_str(rec, REC_PATH);
    return path[0] == '/' && !pc_spoken_path(path) && !sba_rec_track(I(rec, REC_ID))[0] && !sbs_playing_stream() &&
           !rd_running();
}

/* The pill of chip i in its colours (only a change is applied). */
static void nc_look(int i) {
    unsigned v[4]; /* value_t: type at 0, the uint32 at 8 */
    int want = nc.in[i] ? 2 : 1;
    if (nc.look[i] == want) return;
    nc.look[i] = want;
    memset(v, 0, sizeof v);
    value_set_uint32(v, nc.in[i] ? NC_ON_BG : NC_OFF_BG);
    widget_set_style(nc.t[i], "normal:bg_color", v);
    memset(v, 0, sizeof v);
    value_set_uint32(v, nc.in[i] ? NC_ON_INK : NC_INK);
    widget_set_style(nc.t[i], "normal:text_color", v);
    widget_invalidate_force(nc.t[i], (void *)0);
}

/* The picked playlists as chips from NC_X0, as many as the room before the "+" holds (chip_layout is the model); the "+" after the last. */
static void nc_layout(void) {
    int x = NC_X0, end = NC_X1 - NC_ADD_W - NC_GAP, k, n = 0;
    for (k = 0; k < nc.got; ++k) {
        int room = end - x, w;
        if (room < NC_MIN) break;
        w = np_text_w(nc.t[k], nc.name[k]) + 2 * NC_PAD;
        if (w < NC_ADD_W) w = NC_ADD_W;
        if (w > NC_MAX) w = NC_MAX;
        if (w > room) w = room;
        np_fit(nc.t[k], nc.name[k], w - 2 * NC_PAD);
        widget_move(nc.b[k], x, 0);
        widget_resize(nc.b[k], w, NC_H);
        widget_resize(nc.t[k], w, NC_PILL_H);
        m1_show(nc.b[k], 1);
        x += w + NC_GAP;
        ++n;
    }
    for (k = n; k < NC_N; ++k) m1_show(nc.b[k], 0);
    widget_move(nc.b[NC_N], x, 0);
    if (n != nc.n) nc.key = 0; /* other chips: membership is read again */
    nc.n = n;
}

/* rec's name copied (whole characters, at most NC_NAME - 1 bytes) into chip k. */
static void nc_name(int k, void *rec) {
    const char *s = cc_str(rec, REC_TITLE);
    unsigned n = 0;
    while (s[n] && n < NC_NAME - 1) ++n;
    if (s[n])
        while (n && ((unsigned char)s[n] & 0xc0) == 0x80) --n;
    memcpy(nc.name[k], s, n);
    nc.name[k][n] = 0;
}

/* The playlists read: the recent ones that still exist, newest first, then the others in the stock list's order, at most NC_N, laid out. */
static void nc_load(void) {
    struct {
        int cls, ci[2];
        char title[NAV_TITLE_SIZE];
    } s;
    int recent[PICKER_RECENT], nr = picker_recent(recent, PICKER_RECENT), k, j;
    unsigned i, n;
    void *list;
    s.cls = *(int *)G_CLASS_TYPE;
    memcpy(s.ci, (void *)CLASSINFO, sizeof s.ci);
    memcpy(s.title, (void *)NAV_TITLE, sizeof s.title);
    nc.got = 0;
    loadLocalClassList(CLASS_PLAYLISTS);
    list = *(void **)PDEQ_PLAYLIST;
    n = list ? deque_size(list) : 0;
    for (k = 0; k < nr && nc.got < NC_N; ++k)
        for (i = 0; i < n; ++i)
            if (I(deque_at(list, i), REC_DISC) == recent[k]) {
                nc.id[nc.got] = recent[k];
                nc_name(nc.got++, deque_at(list, i));
                break;
            }
    for (i = 0; i < n && nc.got < NC_N; ++i) {
        int id = I(deque_at(list, i), REC_DISC);
        for (j = 0; j < nc.got && nc.id[j] != id; ++j) {
        }
        if (j < nc.got) continue;
        nc.id[nc.got] = id;
        nc_name(nc.got++, deque_at(list, i));
    }
    *(int *)G_CLASS_TYPE = s.cls;
    memcpy((void *)CLASSINFO, s.ci, sizeof s.ci);
    memcpy((void *)NAV_TITLE, s.title, sizeof s.title);
    nc.n = -1; /* membership is read again */
    nc_layout();
}

/* Whether rec is in chip k's playlist (stock's own test, on a copy of the record). */
static int nc_in(int k, void *rec) {
    unsigned char copy[REC_SIZE];
    memcpy(copy, rec, REC_SIZE);
    return checkPlayListExist(copy, nc.id[k]) != 0;
}

/* Whether rec is in each chip's playlist, for the song with track key key. */
static void nc_check(void *rec, unsigned key) {
    int k;
    nc.key = key;
    for (k = 0; k < nc.n; ++k) {
        nc.in[k] = nc_in(k, rec);
        nc_look(k);
    }
}

/* rec into the playlist pid as the stock batch add adds one (dp_save): 1 when it is there now. */
static int nc_add(int pid, void *rec) {
    unsigned char copy[REC_SIZE];
    int mx;
    memcpy(copy, rec, REC_SIZE);
    if (checkPlayListExist(copy, pid)) return 1;
    mx = getPlayListMaxId();
    I(copy, REC_ID) = (mx < 100 ? 100 : mx) + 1;
    I(copy, REC_DISC) = pid;
    return addPlayList(copy) == 1;
}

static int nc_on_chip(void *ctx, void *e) {
    int k = (int)(long)ctx;
    void *rec = cc_playing();
    unsigned key;
    (void)e;
    if (!nc.ok || !nc.on || !nc_applies(rec)) return RET_OK;
    if (k == NC_N) { /* "+": the picker on the song; the chips are read again when the page is back in front */
        if (picker_open_one(CLASS_ALL_SONGS, rec) >= 0) nc.stale = 1;
        return RET_OK;
    }
    if (k < 0 || k >= nc.n) return RET_OK;
    key = mb_track_key(rec);
    if (key != nc.key) nc_check(rec, key); /* the track changed since the last tick: its own membership decides */
    if (nc.in[k]) {
        /* what is there now: a failed delete, or one that matched no row, leaves the chip checked */
        so_playlist_remove(nc.id[k], rec);
        nc.in[k] = nc_in(k, rec);
    } else if (nc_add(nc.id[k], rec)) {
        nc.in[k] = 1;
        picker_note(nc.id[k]); /* the newest recent playlist (the chips keep their places while the page is up) */
    }
    nc_look(k);
    return RET_OK;
}

void nc_start(void *win) {
    char tn[24];
    int k;
    memset(&nc, 0, sizeof nc);
    nc.row = widget_lookup(win, "np_chips", 1);
    if (!nc.row) return;
    for (k = 0; k <= NC_N; ++k) {
        snprintf(tn, sizeof tn, "%s_t", nc_names[k]);
        nc.b[k] = widget_lookup(win, nc_names[k], 1);
        nc.t[k] = widget_lookup(win, tn, 1);
        if (!nc.b[k] || !nc.t[k]) {
            memset(&nc, 0, sizeof nc);
            return;
        }
    }
    for (k = 0; k <= NC_N; ++k)
        if (!widget_on(nc.b[k], EVT_CLICK, nc_on_chip, (void *)(long)k)) {
            memset(&nc, 0, sizeof nc); /* (a handler bound already finds nc.ok 0 and does nothing) */
            return;
        }
    nc.ok = nc.stale = 1;
    nc.relay = NP_RELAY;
}

void nc_tick(void) {
    void *rec;
    int app, on;
    unsigned key;
    if (!nc.ok) return;
    rec = cc_playing();
    app = nc_applies(rec);
    if (app && nc.stale) {
        nc.stale = 0;
        nc_load();
    } else if (app && nc.relay && nc.got)
        nc_layout();
    if (nc.relay) --nc.relay;
    on = app && nc.n > 0;
    if (on != nc.on) {
        nc.on = on;
        m1_show(nc.row, on);
        np_art_small(on);
        nc.key = 0;
    }
    if (!on) return;
    key = mb_track_key(rec);
    if (key != nc.key) nc_check(rec, key);
}

void nc_refresh(void) {
    if (!nc.ok) return;
    nc.stale = 1;
    nc.relay = NP_RELAY;
}

void nc_stop(void) { memset(&nc, 0, sizeof nc); }
