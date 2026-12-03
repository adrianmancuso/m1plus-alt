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
 * tick has seen first reads that song's membership). A page without the whole row (np_chips, np_chip0..2, np_chip_add and their _t pills) is left as it is.
 *
 * The Love pill (docs/modules/love.md): while love_state offers the playing track's album (and the kill switch is off) np_love leads the row at NC_X0, the row shows even
 * with no playlists, and the chips follow it; a tap calls love_tap once. A page without np_love, np_love_t and np_love_i has the chips alone. */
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
#include "listens.h"
#include "home.h"
#include "utf8.h"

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
    void *love, *love_t, *love_i; /* np_love, its pill and its heart (love 0: the page has none) */
    int lv; /* the pill's state shown: LOVE_NONE (hidden), LOVE_OFFER, LOVE_DONE */
    int lead; /* 1: the chips were laid out after the pill */
} nc __attribute__((section(".scratch")));

/* The row applies to rec: a local song file (not a podcast episode or an audiobook part), not a server track, not a stream, no station playing (also the
 * listening log's test, patch/listens.c). */
int nc_applies(void *rec) {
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

/* The Love pill's look, Now Playing's and the mini bar's: pill's colours and the heart, outline (offer) or filled (done, the on colours). */
void love_look(void *pill, void *heart, int done) {
    unsigned v[4]; /* value_t: type at 0, the uint32 at 8 */
    memset(v, 0, sizeof v);
    value_set_uint32(v, done ? NC_ON_BG : NC_OFF_BG);
    widget_set_style(pill, "normal:bg_color", v);
    memset(v, 0, sizeof v);
    value_set_uint32(v, done ? NC_ON_INK : NC_INK);
    widget_set_style(pill, "normal:text_color", v);
    image_base_set_image(heart, done ? "np_heart_on" : "np_heart");
    widget_invalidate_force(pill, (void *)0);
}

/* The pill's state for the track with key key: love_state, but nothing under the kill switch (asked only while there is something to show). */
int love_shown(unsigned key) {
    int s = love_state(key);
    return s && home_off() ? LOVE_NONE : s;
}

/* The pill shown in state s (only a change is applied). */
static void nc_love(int s) {
    if (s == nc.lv) return;
    if (!s != !nc.lv) m1_show(nc.love, s != 0);
    nc.lv = s;
    if (s) love_look(nc.love_t, nc.love_i, s == LOVE_DONE);
}

/* The picked playlists as chips from NC_X0 (after the Love pill while it shows), as many as the room before the "+" holds (chip_layout is the model); the "+" after the last. */
static void nc_layout(void) {
    int x = NC_X0 + (nc.lv ? NC_LOVE_W + NC_GAP : 0), end = NC_X1 - NC_ADD_W - NC_GAP, k, n = 0;
    nc.lead = nc.lv != 0;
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
    m1_show(nc.b[NC_N], n > 0); /* (no playlists, the pill alone: no "+") */
    if (n != nc.n) nc.key = 0; /* other chips: membership is read again */
    nc.n = n;
}

/* rec's name copied (whole characters, at most NC_NAME - 1 bytes) into chip k. */
static void nc_name(int k, void *rec) {
    const char *s = cc_str(rec, REC_TITLE);
    unsigned n = m1_utf8_cut(s, NC_NAME - 1);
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

/* The pill: love_tap once on an offer, then the state it left. */
static int nc_on_love(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (!nc.ok || !nc.love || nc.lv != LOVE_OFFER) return RET_OK;
    love_tap();
    nc_love(love_shown(mb_track_key(cc_playing())));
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
    nc.love = widget_lookup(win, "np_love", 1);
    nc.love_t = widget_lookup(win, "np_love_t", 1);
    nc.love_i = widget_lookup(win, "np_love_i", 1);
    if (!nc.love || !nc.love_t || !nc.love_i || !widget_on(nc.love, EVT_CLICK, nc_on_love, (void *)0))
        nc.love = 0; /* the chips alone */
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
    if (nc.love) nc_love(app ? love_shown(mb_track_key(rec)) : LOVE_NONE);
    if (app && nc.stale) {
        nc.stale = 0;
        nc_load();
    } else if (app && (nc.relay || nc.lead != (nc.lv != 0)) && nc.got)
        nc_layout();
    if (nc.relay) --nc.relay;
    on = app && (nc.n > 0 || nc.lv);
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
