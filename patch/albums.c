/* M1+ Music Albums: the library's albums as a grid of covers or as a list, two modes of one page.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * One page, ui/m1plus_albums.bin: the navbar (Back, "Albums", Cover Flow, the mode toggle, Now Playing) over a stock list, list_view >
 * scroll_view (albums_scrollview), exactly the structure of the library lists, whose ONE child is a custom view, view_grid, that paints the
 * albums itself in its own EVT_AFTER_PAINT, as the Recently Played shelf of the menu does (patch/recent.c). There is no widget per album: a
 * library of any size costs the album deque (the stock list, copied as Cover Flow copies it) and a small ring of decoded covers. The stock
 * scroll_view does the scrolling: the drag, the fling and its animation, the catch of a coasting list (patch/scroll.c), the clamp.
 *
 *   grid mode  GRID_COLS (2) columns of GRID_COVER (144) px covers, GRID_GAP px apart, an album of up to two
 *              lines (the second cut with an ellipsis) and a one-line artist under each (two text styles taken from the hidden labels label_grid_title and
 *              label_grid_sub); (patch/offsets.inc); row r starts GRID_ROW_GAP + r * PITCH px down the content.
 *   list mode  LIST_ROW_H px rows: a LIST_ART px cover, the album and the artist (two sizes and colours, taken
 *              from two hidden labels of the page, label_row_title and label_row_sub, with
 *              widget_prepare_text_style), a hairline under each row, the row under the finger filled LIST_PRESS.
 *   content    view_grid is as high as the whole content (grid: GRID_ROW_GAP + rows * PITCH, list: count * LIST_ROW_H) and the scroll_view's
 *              virtual_h is set to match (the list_view layouter sums its children's heights into it too); the scroll_view shows it through its
 *              GRID_VIEW_H window at yoffset. The paint moves the canvas origin down by yoffset, so what it draws is in window coordinates (the
 *              top of the window is 0) and only what intersects [0, GRID_VIEW_H) is drawn: a cover with canvas_draw_image (clipped by hand to
 *              the window; the scroll_view also sets the canvas clip to its rectangle), text with canvas_draw_text_in_rect, cut at the window's
 *              edges by that clip.
 *   tiles      GRID_TILES (12) entries. A tile is the album's cover reduced from the Cover Flow cache file (168 px,
 *              box filter) to the mode's cover size (the finished bitmap is kept, not the JPEG). PAINT NEVER DECODES:
 *              it draws the resident tiles and the placeholder for the rest. A page-owned timer (al_on_load, armed
 *              when the view moves or a mode starts, ended when nothing is left to load, removed with the page)
 *              decodes ONE cover per 16 ms tick: the missing cell nearest the middle of the view first (the cells in
 *              view before any other), then the next AL_AHEAD rows in the scroll direction. A tile in that window
 *              is never replaced; the rest of the ring (at least two tiles) is the history, least recently used
 *              replaced, so a reversal finds what it just left. Texts are converted to wide chars with the tile's
 *              record and cut to their width with an ellipsis (measured with the canvas' own font, in the text's own
 *              style) the first time they are drawn.
 *              The loader decodes nothing while the scroll_view is moving (a finger dragging it, or its scroll animator running): a decode
 *              is a few ms on the UI thread and the next touch would wait behind it. Meanwhile it only polls (a compare per tick), and the
 *              scroll events (EVT_SCROLL, the scroll end) re-arm it.
 *              Memory: GRID_TILES (12) bitmaps of at most GRID_COVER^2 * 4 (81 KB) plus one for the placeholder
 *              = 1.08 MB, whatever the library; a decode also holds the 168 px source (113 KB) for its duration.
 *   art        the cover cache (patch/covercache.c); a missing or empty cache file shows the stock placeholder disc
 *              (p_default). Missing files are built in the background by the shared worker (see "The background cache
 *              build" below); the tiles that found no file try again as the worker advances.
 *   touch      the scroll_view's: a drag scrolls, a release flings, a touch on a coasting list stops it and presses nothing. The content view
 *              only sees the pointer events the scroll_view passes on, as the shelf does: DOWN remembers the cell or row under the finger (the
 *              list mode fills the row LIST_PRESS), ABORT (the scroll_view took the gesture as a drag) forgets it, and a release closer than
 *              SC_DRAG_PX (the scroll_view's own drag threshold) to the press on both axes, on the same cell or row, opens the stock album
 *              page as Cover Flow does (cc_open_album). Coordinates go through widget_to_local, which includes the scroll offset.
 *
 * An artist's or composer's page opens with the header instead of the large title: the artist's circle (an artist's only; a composer's header never has one) (AL_PHOTO_D px, made by the loader's first tick, patch/artistphoto.c), the
 * name under it (al_name) and the pills under that; al_top() is where the rows start (docs/modules/albums.md "Scoped to an artist"). An artist with no photo in the cache has the same header without the circle
 * (no placeholder): the name and the pills PH_SHIFT higher, the rows with them. When the page opens it asks the cover worker to look at this artist again (al_recheck, after the page's own cover build); a photo
 * found or removed switches the circle in place (al_layout). A source's artist has the circle when the picture file of its coverArt id is cached, or when it arrives while the page is up (the shared cover poll, al_cp_ask).
 *
 * The navbar is Cover Flow, "..." and Now Playing; the "..." card (patch/viewsort.c) searches (Search Albums; not on a scoped page), sorts (Title, Artist, Recently Added, Year: cc_album_order, saved in
 * ALBUMS_SORT_FILE) and switches the mode. The switch is in place (no window opens or closes): the tiles are dropped, the
 * content is resized and the scroll keeps the first album in view, and the choice is persisted
 * (ALBUMS_FILE, written as the Start-in setting is). The menu's Albums row opens the page in the saved mode; if
 * the page cannot open it falls back to the stock Albums list through the Home dispatcher. No stock function is
 * hooked; everything runs from this page's widgets and timers.
 */
#include "offsets.inc"
#include "stock.h"
#include "home.h"
#include "scroll.h"
#include "covercache.h"
#include "common.h"
#include "grid.h"
#include "azlist.h"
#include "i18n.h"
#include "viewsort.h"
#include "search.h"
#include "songops.h"
#include "libsrc.h"
#include "albums.h"
#include "labels.h"
#include "nextalbum.h"
#include "artistphoto.h"
#include "coverflow.h"
#include "entries.h"
#include "pcdetail.h"
#include "artsplit.h"
#include "favalbums.h"
#include "shelves.h"
#include "listens.h"
#include "unheard.h"

/* patch/songs.c: our Songs page on all the artist's (or composer's: scope CLASS_COMPOSERS) songs; -1 when it did not open */

#define CELL_H GRID_CELL2_H /* the cell geometry is the grid's two-line one (patch/grid.h, al.g.lines 2) */
#define PITCH GRID_PITCH2
#define AL_W \
    320 /* the content's width: the list_view's (its layouter gives a child a mobile scroll bar's list the full width; the scroll_view clips at 310, the covers end at 308) */
#define AL_MORE_MS 16 /* the loader's tick */
#define AL_AHEAD (al.list ? 2 : 1) /* rows loaded beyond the view in the scroll direction */
/* the most cells a frame can touch: (view + cell) / pitch + 1 rows of GRID_COLS; the ring must hold them, the next
 * row in the scroll direction and leave two tiles of history */
#if GRID_TILES < GRID_COLS * ((GRID_VIEW_H + CELL_H) / PITCH + 2 + 1) + 2
#error GRID_TILES cannot hold the visible cells, the next row and the history
#endif
#if GRID_TILES < (GRID_VIEW_H / LIST_ROW_H) + 2 + 2 + 2
#error GRID_TILES cannot hold the visible rows, the next two and the history
#endif

#define P(w, off) (*(void **)((char *)(w) + (off)))
#define AL_BACK 4 /* the pages a Members or label hop keeps for Back */

typedef grid_tile_t tile_t; /* the grid's tile (patch/grid.h) */

/* A page Back returns to: an artist (row, a one-row deque the entry owns, with its scope and sections flag), a label (label, its name on the heap), a shelf (shelf, its name on the heap), Unheard (unheard), or all
 * albums (all NULL); off its scroll offset. */
typedef struct {
    void *row;
    char *label, *shelf;
    int unheard; /* the Unheard page */
    unsigned scope;
    int sect, off;
} al_back_t;

static struct {
    void *win, *view, *sv, *status, *btn; /* btn: the "..." button */
    void *st_title, *st_sub; /* hidden labels whose styles are the list's two text styles */
    void *st_gtitle, *st_gsub; /* and the grid's two */
    void *albums; /* our copy of the stock album rows */
    /* scoped to one artist or composer (albums_open_artist), else all NULL / 0: artist_row is a deque holding a copy of the stock row,
     * scope its list class, keys the albums' cache keys (the library albums' of the same names; NULL: each album keys itself) */
    void *artist_row;
    unsigned scope, *keys;
    unsigned *
        order; /* display order as stock row numbers (cc_album_order, Settings > Library > Album Order); NULL = stock order */
    unsigned count;
    int list; /* 1 list mode, 0 grid */
    int press; /* list: the row under the finger, + 1 */
    int seen; /* the scroll offset the loader last looked at (the direction is read from its change) */
    int dir; /* the way the content last went: 1 down the list, -1 back up */
    int noscroll; /* the scroll events could not be registered: the loader keeps polling for as long as the page is up */
    int down; /* the cell or row a press began on, + 1 (0 none) */
    m1_tap_t tap; /* and where (screen coordinates) */
    unsigned more_timer; /* the loader's */
    /* the background cache build (the shared worker, patch/covercache.c): build_timer is the one-shot start, then the poll;
     * own = this page holds the worker's job set; done = the worker's done counter at the last poll */
    unsigned build_timer;
    int own, done;
    void *fade; /* the navbar's fade (img_nb_fade, optional): shown only while the list is scrolled */
    void *small,
        *big; /* label_title (the navbar's small title) and al_title (the large one, the first thing in the content); either may be missing */
    int title_on; /* the small title is shown (the large one has scrolled away, or the scroll events are missing) */
    /* the scan that queues the missing albums runs in AL_SCAN_BATCH steps on build_timer: scanning = a scan is under
     * way (own set held, worker not started); scan_cur / scan_centre = the cc_build_near_step cursor and the album it
     * is centred on; scanned = a finished scan found nothing missing (kept until the page closes: al is cleared on open) */
    int scanning, scanned;
    unsigned scan_cur, scan_centre;
    int fg;
    int sort,
        rev; /* the order shown (cc_sort_mode: CC_SORT_*) and its direction (cc_sort_rev: 1 = Z-A, Oldest First) */
    vs_t vs; /* the "..." card */
    /* an artist's or composer's page under the name: the Play and Shuffle pills (pills: both widgets exist) and each album's year
     * (cc_album_years of the artist's songs, one entry per stock row, 0 = none; NULL: no years); the library's page has neither */
    void *btn_play, *btn_shuffle;
    int pills;
    unsigned *years;
    unsigned *
        ykey; /* the library page in the Year order: the earliest year tag by stock row (0 none; the same pass as the order), the list's sections and rail; else NULL */
    /* an artist's or composer's page with the name header (head: pills, and the asset's al_name label; a composer never has a photo): the circle (hdr: the photo, else the placeholder; made by the loader, hdr_done once tried)
     * and the name under it (name_lbl) replace the large title (al_title hidden) */
    int head, hdr_done;
    void *name_lbl, *hdr;
    az_t
        az; /* the list mode's sections, rail and pinned header (patch/azlist.c; az.nsec 0: a plain list: the scoped page, a grid) */
    az_t
        gz; /* the grid's sections (Year order, library page): by decade, counted in grid rows of PITCH px (az_decade_sections; gz.nsec 0: the plain grid); gstart[s] = the first album of section s */
    unsigned gstart[SG_MAX_SEC];
    int az_ok; /* the page's rail, bubble and header text styles were found: the list may have sections */
    void *spin; /* a source's loading spinner (al_spin, optional) */
    /* a library source other than the stock one (albums_open_src; NULL = stock, every line below idle): src gives the list (re-read when its gen moves: gen, gen_timer) and the covers
     * (cp asks again while a cover is being fetched); started = the handlers are bound (a page that opened empty binds them at its first album) */
    const lib_src_t *src;
    unsigned gen, rows, gen_timer; /* the source's gen and gen_rows at the last read, and the timer that watches them */
    int started;
    /* circ: the artist has a photo in the cache, so the circle is drawn and the name and pills are PH_SHIFT lower; without it the same header (name, pills, rows) is PH_SHIFT higher (the circle's room is gone, nothing else differs).
     * rk: the re-check of this artist (patch/artistphoto.c ap_recheck) 0 not made, 1 running on the page's set, 2 done (a source's page: 2 = the server has no picture for the artist); rk_ep: ap_epoch() when it started */
    int circ, rk;
    unsigned rk_ep;
    int finding; /* Find Artist Photo is open over this page (the "..." card's row): al_on_fg looks at the photo again when it comes back */
    ls_cpoll_t
        cp; /* the shared cover poll (patch/libsrc.c ls_cover_poll): asks again and turns the cover spinners while a tile's cover is on its way */
    grid_t
        g; /* the tile ring (GRID_TILES, heap), the placeholder, the mode's cover size (g.side): patch/grid.c; (test/pod/albums.py reads the fields above by index) */
    /* a record label's albums (albums_open_label; NULL / NULL on every other page): label the name (heap), lrow the library Albums row of each album of the page's list (cc_open_album opens that row) */
    char *label;
    unsigned *lrow;
    /* an Onpu shelf's albums (albums_open_shelf; NULL on every other page): the shelf's name (heap), the shelves held (sh_acquire) while it is set; lrow as on a label's page. The shelf is found
     * again by name after every sh_read (an index or a shelves string is never kept) */
    char *shelf;
    /* the Unheard page (albums_open_unheard; 0 on every other page): the listening view held (lg_acquire) while it is set; uh_keys the unheard albums' keys (uh_key) waiting longest first,
     * uh_ord their indexes by key, uh_n of each (heap; read again with the list); lrow as on a label's page */
    int unheard;
    unsigned *uh_keys, *uh_ord, uh_n;
    /* the label's folder (lb_extras): its logo (AL_LB_LOGO px, NULL none), its about text wrapped (lb_text wide chars, lb_ln lb_nl lines); lbh the room both take under the large title */
    void *lb_logo;
    unsigned *lb_text;
    pw_line_t *lb_ln;
    int lb_nl, lbh;
    /* a label's page: its count line ("4 albums . 2 artists", lb_mlen wide chars; al_label_meta), shuf the Shuffle buttons setting read at open (off: Play alone), lbpill the pills are where the
     * label's page put them (another page puts them back) */
    unsigned lb_meta[64];
    int lb_mlen, shuf, lbpill;
    /* a library artist's page by sections (as_sections; sect 0: the flat coverflow_artist_albums page): sec the section of each stock row (AS_SEC_*), nmem the Members records first (lrow holds each
     * album's library row, as on a label's page); back the pages a Members tap or a label hop left (nback of them, the oldest first), Back returns to the last */
    int sect;
    unsigned char *sec;
    unsigned nmem;
    al_back_t back[AL_BACK];
    int nback;
    int bound; /* the pills' clicks are bound (once: m1_bind adds a handler each call) */
    int fresh; /* a label hop read the list: the restack's own foreground (inside window_manager_switch_to) does not read it again; 0 again after the call */
    int moved; /* (al_scoped_reload for al_reload_with) the sections or the library rows changed: the tiles are made again */
    unsigned stamp
        [AS_STAMP]; /* what the sections shown were made from (as_sect_stamp; stamped 0: none): a foreground with the same inputs keeps them */
    int stamped;
    int fav; /* the library's page with the Show filter on (favalbums_show): the favourites the library has (al_fav_list), lrow the library row of each */
} al __attribute__((section(".scratch")));

/* The room of the circle, when the artist page has none (no photo): everything under it is this much higher. */
static int al_gone(void) { return al.circ ? 0 : PH_SHIFT; }

static int al_rows(void) { return ((int)al.count + GRID_COLS - 1) / GRID_COLS; }
/* A label's page: under the large title the count line, the pills (when the asset has them), then the label's folder AL_LB_GAP under them; al_lb_base where the pills end (the count line's
 * end without them), al_lb_folder the folder's top. */
static int al_lb_base(void) { return al.pills ? AL_LB_PILLS_END : AL_LB_META_Y + AL_LB_META_H; }
static int al_lb_folder(void) { return al_lb_base() + AL_LB_GAP; }
/* A label's, a shelf's or the Unheard page: the count line under the large title, the pills under it (a shelf's and Unheard have no folder: lbh 0; Unheard has no pills). */
static int al_lbpage(void) { return al.label || al.shelf || al.unheard; }
/* The content starts with the large title (the Songs and Artists pages' block); the rows, or the grid's first gap, follow it. An artist's page has the pills
 * under the title: the block ends at AL_PILLS_END and the list's first row is GRID_ROW_GAP under it (the grid's first gap is its own). A label's page ends at its pills or count line, or under
 * its folder (lbh holds the air under the folder's last part: the list's GRID_ROW_GAP replaces it). */
static int al_top(void) {
    int end = al_lbpage() ? (al.lbh ? al_lb_folder() + al.lbh - AL_LB_GAP : al_lb_base())
              : al.head   ? AL_HEAD_END - al_gone()
                          : AL_PILLS_END;
    return !al.pills && !al_lbpage() ? SG_TITLE_H : al.list ? end + GRID_ROW_GAP : end;
}
/* The list's content is the az_t's (its top is al_top(), al_size keeps it; the section headers between the rows when the Title order has them). */
static int al_gsec(void) { return !al.list && al.gz.nsec; } /* the grid has its decade sections now */
static int al_content(void) {
    return al.list     ? az_rows_end(&al.az)
           : al_gsec() ? az_rows_end(&al.gz)
                       : al_top() + (al_rows() ? GRID_ROW_GAP + al_rows() * PITCH : 0);
}
/* The section header's height above the first row now: 0 in a plain grid or list and with Section Headers off. */
static int al_hh(void) { return al.list ? (al.az.nsec ? al.az.hdr_h : 0) : al.gz.nsec ? al.gz.hdr_h : 0; }

/* The sectioned grid's map between albums and grid rows (gz counts rows; a section starts a row of its own): the section of album a, its grid row, the first and the last album of a row, the album range's end. */
static int al_gs_of(int a) {
    int s = al.gz.nsec - 1;
    while (s > 0 && (int)al.gstart[s] > a) --s;
    return s;
}
static int al_g_row(int a) {
    int s = al_gs_of(a);
    return (int)al.gz.sec_start[s] + (a - (int)al.gstart[s]) / GRID_COLS;
}
static int al_g_end(int s) { return s + 1 < al.gz.nsec ? (int)al.gstart[s + 1] : (int)al.count; }
static int al_g_first(int row) {
    int s = az_sec_of(&al.gz, row);
    return (int)al.gstart[s] + (row - (int)al.gz.sec_start[s]) * GRID_COLS;
}
static int al_g_last(int row) {
    int e = al_g_end(az_sec_of(&al.gz, row)) - 1, a = al_g_first(row) + GRID_COLS - 1;
    return a > e ? e : a;
}
/* The content y of album a's cell (its row's top). */
static int al_cell_y(int a) {
    return al.list     ? az_row_y(&al.az, a)
           : al_gsec() ? az_row_y(&al.gz, al_g_row(a))
                       : al_top() + GRID_ROW_GAP + a / GRID_COLS * PITCH;
}
static int al_max_scroll(void) {
    int m = al_content() - GRID_VIEW_H;
    return m > 0 ? m : 0;
}

/* The scroll_view's offset: px down the content that the top of the window is. */
static int al_off(void) { return grid_sv_off(al.sv); }

/* The same offset measured from the top of the rows (negative while the title block is in view). */
static int al_coff(void) { return al_off() - al_top(); }

/* The navbar's fade (an insensitive image, built hidden) is for rows passing under the bar: shown while the list is scrolled, hidden at rest, where the
 * first row would be darkened by it. Visible and sensitive move together (never a touch target). No fade widget = nothing happens. The small title
 * is the navbar's once the large one has scrolled away (m1_title_gone, the rule every large-title page shares); without the scroll events it stays. */
static void al_fade(void) {
    m1_title_set(al.small, &al.title_on,
                 al.noscroll || m1_title_gone(al_off(), al.head ? AL_HEAD_COLLAPSE - al_gone() : 0));
    if (!al.fade) return;
    grid_fade(al.fade, al_off() > 0);
}

/* The persisted mode: "1" the grid, "0" the list, anything else ALBUMS_DEFAULT_GRID. */
static int al_use_grid(void) {
    int c = set_read(ALBUMS_FILE, 0);
    return c == '1' ? 1 : c == '0' ? 0 : ALBUMS_DEFAULT_GRID;
}

/* The window repaints (the scroll_view's rectangle: the content view itself is as high as the library). */
static void al_redraw(void) { grid_sv_redraw(al.sv); }

/* ---------------------------------------------------------------------------
 * Tiles
 */

/* The first grid row that touches the view, or the row of scroll offset s. */
static int al_row_of(int s) { return s > GRID_ROW_GAP + CELL_H ? (s - GRID_ROW_GAP - CELL_H) / PITCH + 1 : 0; }

/* The rows (grid rows, or list rows = albums) that touch the view: [*r0, *r1], r1 < r0 for none. The offset is outside
 * [0, max] while a drag pulls the list past an end (the stock scroll_view's overscroll, the gap above the first row): the
 * rows are kept inside [0, n - 1], never a row before the first (album -1 read past the album list and crashed the app). */
static void al_span(int *r0, int *r1) {
    int n = al.list ? (int)al.count : al_gsec() ? al.gz.count : al_rows(), s = al_coff();
    if (al.list)
        az_span(&al.az, r0, r1);
    else if (al_gsec())
        az_span(&al.gz, r0, r1);
    else
        *r0 = al_row_of(s), *r1 = (s + GRID_VIEW_H - GRID_ROW_GAP + PITCH - 1) / PITCH - 1;
    if (*r0 < 0) *r0 = 0;
    if (*r1 > n - 1) *r1 = n - 1;
}

/* The albums [*lo, *hi] the tiles are kept for: those in view and AL_AHEAD rows beyond them in the scroll direction. */
static void al_window(int *lo, int *hi) {
    int per = al.list ? 1 : GRID_COLS, n = al.list ? (int)al.count : al_gsec() ? al.gz.count : al_rows(), r0, r1;
    al_span(&r0, &r1);
    if (al.dir < 0)
        r0 -= AL_AHEAD;
    else
        r1 += AL_AHEAD;
    if (r0 < 0) r0 = 0;
    if (r1 > n - 1) r1 = n - 1;
    *lo = al_gsec() ? al_g_first(r0) : r0 * per;
    *hi = al_gsec() ? al_g_last(r1) : (r1 + 1) * per - 1;
    if (*hi > (int)al.count - 1) *hi = (int)al.count - 1;
}

/* The scoped list's stock "All songs" row (kept as the last tile with two albums or more). */
static int al_is_card(void *rec) { return al.artist_row && rec && I(rec, REC_ID) == ID_ALL_SONGS; }

/* The tile that holds album a, or NULL. */
static tile_t *al_find(int a) { return grid_find(&al.g, a); }

/* The tile of album a: the one it has, else a free one, else the least recently used one outside the window (the
 * window is never replaced: it holds the cells in view and the ones about to be). A new tile gets its texts and cover key. */
static tile_t *al_tile(int a) {
    int lo, hi, fresh;
    tile_t *t;
    al_window(&lo, &hi);
    t = grid_tile(&al.g, a, lo, hi, &fresh);
    if (fresh) {
        void *rec = cc_row(al.albums, al.order, (unsigned)a);
        unsigned row = al.order ? al.order[a] : (unsigned)a; /* (keys and years are by stock row) */
        if (al_is_card(
                rec)) /* All Songs over the artist: no cover file (key 0), the placeholder; an artist's page has no line under it */
            grid_set(t, TR("local_allsong"), "", 0);
        else if (al.sect &&
                 al.sec[row] == AS_SEC_MEMBERS) /* a group's member: the name, the placeholder, no line under it */
            grid_set(t, cc_str(rec, REC_TITLE), "", 0);
        else if (
            al.artist_row) { /* an artist's or composer's album: its year as the grey line, none when no song of it has one */
            char year[5];
            unsigned y = al.src     ? (unsigned)I(rec, REC_YEAR)
                         : al.years ? al.years[row]
                                    : 0; /* (a source's record carries its year) */
            if (y < 1000 || y > 2999) y = 0;
            year[0] = y ? (char)('0' + y / 1000) : 0, year[1] = (char)('0' + y / 100 % 10),
            year[2] = (char)('0' + y / 10 % 10), year[3] = (char)('0' + y % 10), year[4] = 0;
            grid_set(t, cc_str(rec, REC_ALBUM), year, al.keys ? al.keys[row] : cc_album_key(rec));
        } else
            grid_set(t, cc_str(rec, REC_ALBUM), cc_str(rec, REC_ARTIST), al.keys ? al.keys[row] : cc_album_key(rec));
    }
    return t;
}

/* The cover from the cache file, reduced to the mode's size with the box filter. */
static void al_cover_wait(void);
static void al_art(tile_t *t, int a) {
    char url[80];
    int r;
    if (!al.src) {
        grid_art(&al.g, t);
        return;
    }
    memcpy(
        url, "file://",
        8); /* the source's cover file (the Cover Flow cache file of the key): 1 there, 0 asked for (look again shortly), -1 none (the placeholder) */
    r = t->ckey ? al.src->cover(al.src, cc_row(al.albums, al.order, (unsigned)a), t->ckey, url + 7, sizeof url - 7)
                : -1;
    t->load = 0;
    if (r == 1)
        grid_art_url(&al.g, t, url);
    else {
        t->art = 2;
        if (r == 0)
            al_cover_wait(), t->load = 1; /* (the spinner on the disc until the file is there or the source has none) */
    }
}

/* ---------------------------------------------------------------------------
 * Paint (the cell paint is the grid's, patch/grid.c; the list mode's rows are this page's own)
 */

static tile_t *al_tile(int a);
static tile_t *al_tile_of(void *ctx, int a) {
    (void)ctx;
    return al_tile(a);
}

static void al_paint_grid(void *canvas) {
    int r0, r1, last;
    al_span(&r0, &r1);
    if (r1 < r0) return;
    if (al_gsec()) { /* each section is a run of cells from its own first row; the headers over them */
        int s, s1 = az_sec_of(&al.gz, r1);
        for (s = az_sec_of(&al.gz, r0); s <= s1; ++s) {
            int a0 = al_g_first(r0) > (int)al.gstart[s] ? al_g_first(r0) : (int)al.gstart[s];
            int a1 = al_g_last(r1) + 1 < al_g_end(s) ? al_g_last(r1) + 1 : al_g_end(s);
            grid_paint_base(canvas, &al.g, a0, a1, (int)al.gstart[s],
                            az_row_y(&al.gz, (int)al.gz.sec_start[s]) - al_off(), GRID_VIEW_H, al_tile_of, (void *)0);
        }
        az_paint_heads(&al.gz, canvas);
        return;
    }
    last = (r1 + 1) * GRID_COLS;
    if (last > (int)al.count) last = (int)al.count;
    grid_paint(canvas, &al.g, r0 * GRID_COLS, last, GRID_ROW_GAP - al_coff(), GRID_VIEW_H, al_tile_of, (void *)0);
}

static void al_paint_list(void *canvas) {
    int r0, r1;
    al_span(&r0, &r1);
    grid_list_paint(canvas, &al.g, al.st_title, al.st_sub, r0, r1, al_off(), GRID_VIEW_H, al.press, 0, 1, al_tile_of,
                    (void *)0); /* patch/grid.c */
    az_paint_heads(&al.az, canvas); /* the section letters, then over everything the pinned band and its letter */
}

/* The artist's circle (AL_PHOTO_D px at AL_PHOTO_X, AL_PHOTO_Y in the content; the loader made it): the part inside the window. */
static void al_paint_head(void *canvas) {
    int y = AL_PHOTO_Y - al_off(), top = y < 0 ? -y : 0,
        bottom = y + AL_PHOTO_D > GRID_VIEW_H ? GRID_VIEW_H - y : AL_PHOTO_D;
    int src[4], dst[4];
    if (!al.hdr || bottom <= top) return;
    src[0] = 0, src[1] = top, src[2] = AL_PHOTO_D, src[3] = bottom - top;
    dst[0] = AL_PHOTO_X, dst[1] = y + top, dst[2] = AL_PHOTO_D, dst[3] = bottom - top;
    canvas_draw_image(canvas, al.hdr, src, dst);
}

/* A label's count line under the large title, its logo and about text under the pills, the parts inside the window (a text line wholly or not at all: AWTK does not clip text). */
static void al_paint_label(void *canvas) {
    int y = AL_LB_META_Y - al_off(), k;
    widget_prepare_text_style(al.st_sub, canvas);
    if (al.lb_mlen && y >= 0 && y + AL_LB_META_H <= GRID_VIEW_H) {
        int rect[4];
        rect[0] = SG_TITLE_X, rect[1] = y, rect[2] = SG_TITLE_W, rect[3] = AL_LB_META_H;
        canvas_draw_text_in_rect(canvas, al.lb_meta, (unsigned)al.lb_mlen, rect);
    }
    y = al_lb_folder() - al_off();
    if (al.lb_logo) {
        int top = y < 0 ? -y : 0, bottom = y + AL_LB_LOGO > GRID_VIEW_H ? GRID_VIEW_H - y : AL_LB_LOGO;
        int src[4], dst[4];
        if (bottom > top) {
            src[0] = 0, src[1] = top, src[2] = AL_LB_LOGO, src[3] = bottom - top;
            dst[0] = SG_TITLE_X, dst[1] = y + top, dst[2] = AL_LB_LOGO, dst[3] = bottom - top;
            canvas_draw_image(canvas, al.lb_logo, src, dst);
        }
        y += AL_LB_LOGO + AL_LB_GAP;
    }
    if (!al.lb_nl) return;
    for (k = 0; k < al.lb_nl; ++k, y += AL_LB_PITCH) {
        int rect[4];
        if (y < 0 || y + AL_LB_PITCH > GRID_VIEW_H) continue;
        rect[0] = SG_TITLE_X, rect[1] = y, rect[2] = SG_TITLE_W, rect[3] = AL_LB_PITCH;
        canvas_draw_text_in_rect(canvas, al.lb_text + al.lb_ln[k].start, (unsigned)al.lb_ln[k].len, rect);
    }
}

/* The count line `line` (UTF-8) as wide characters for al_paint_label; fit: one line cut with an ellipsis to SG_TITLE_W in the line's style (pd_lines; no memory: the whole text). */
static void al_meta(const char *line, int fit) {
    pd_t *d;
    memset(al.lb_meta, 0, sizeof al.lb_meta);
    tk_utf8_to_utf16_ex(line, strlen(line), al.lb_meta, sizeof al.lb_meta / sizeof al.lb_meta[0] - 1);
    al.lb_mlen = 0;
    while (al.lb_meta[al.lb_mlen]) ++al.lb_mlen;
    if (fit && al.lb_mlen && (d = calloc(1, sizeof *d)) != (pd_t *)0) {
        pw_line_t ln;
        if (pd_lines(d, al.st_sub, al.lb_meta, al.lb_mlen, SG_TITLE_W, 1, &ln) == 1) al.lb_mlen = ln.len;
        free(d);
    }
}

/* The label's count line for the list shown: "4 albums . 2 artists" (the albums' distinct artist fields, ASCII case aside; none: the albums alone), as wide characters for al_paint_label. */
static void al_label_meta(void) {
    char a[48], b[48], line[104];
    unsigned i, j, n = 0;
    for (i = 0; al.albums && i < al.count; ++i) {
        const char *s = cc_str(deque_at(al.albums, i), REC_ARTIST);
        if (!s || !*s) continue;
        for (j = 0; j < i && !lb_same(cc_str(deque_at(al.albums, j), REC_ARTIST), s);) ++j;
        n += j == i;
    }
    m1_fmt(a, sizeof a, TR(al.count == 1 ? "%d album" : "%d albums"), (int)al.count);
    m1_fmt(b, sizeof b, TR(n == 1 ? "%d artist" : "%d artists"), (int)n);
    if (n)
        snprintf(line, sizeof line, "%s \xc2\xb7 %s", a, b);
    else
        snprintf(line, sizeof line, "%s", a);
    al_meta(line, 0);
}

/* A shelf's count line: "3 albums" and, when some of the shelf's albums have no files on the card (sh_missing), " . 1 album isn't on this card", cut with an ellipsis to SG_TITLE_W. */
static void al_shelf_meta(void) {
    char a[48], b[64], line[120];
    int i = sh_find(al.shelf);
    unsigned gone = i < 0 ? 0 : sh_missing((unsigned)i);
    m1_fmt(a, sizeof a, TR(al.count == 1 ? "%d album" : "%d albums"), (int)al.count);
    if (gone == 1)
        snprintf(line, sizeof line, "%s \xc2\xb7 %s", a, TR("1 album isn't on this card"));
    else if (gone) {
        m1_fmt(b, sizeof b, TR("%d albums aren't on this card"), (int)gone);
        snprintf(line, sizeof line, "%s \xc2\xb7 %s", a, b);
    } else
        snprintf(line, sizeof line, "%s", a);
    al_meta(line, 1);
}

/* The Unheard page's count line: "2 albums", cut with an ellipsis to SG_TITLE_W; none when there are none ("Nothing unheard." says it). */
static void al_unheard_meta(void) {
    char line[48] = "";
    if (al.count) m1_fmt(line, sizeof line, TR(al.count == 1 ? "%d album" : "%d albums"), (int)al.count);
    al_meta(line, 1);
}

/* The label's folder, once at open: the logo decoded (fitted whole, nothing cut), the about text wrapped to SG_TITLE_W; lbh their room. What is missing or does not decode takes none. */
static void al_label_head(void) {
    char url[LB_MAX + 48], *about = calloc(LB_ABOUT, 1);
    unsigned *px;
    pd_t *d;
    int n = 0;
    lb_extras(al.label, url, sizeof url, about, about ? LB_ABOUT : 0);
    if (url[0] && (al.lb_logo = ap_bitmap(AL_LB_LOGO, &px)) != (void *)0) {
        int ok = cc_decode_fit(al.win, url, 1, AL_LB_LOGO, 0, px);
        bitmap_unlock_buffer(al.lb_logo);
        if (!ok) bitmap_destroy(al.lb_logo), al.lb_logo = (void *)0;
    }
    if (about && about[0] && (al.lb_text = calloc(LB_ABOUT + 1, 4)) != (unsigned *)0 &&
        (al.lb_ln = calloc(AL_LB_LINES, sizeof *al.lb_ln)) != (pw_line_t *)0 &&
        (d = calloc(1, sizeof *d)) != (pd_t *)0) {
        tk_utf8_to_utf16_ex(about, strlen(about), al.lb_text, LB_ABOUT);
        while (n < LB_ABOUT && al.lb_text[n]) ++n;
        al.lb_nl = n ? pd_lines(d, al.st_sub, al.lb_text, n, SG_TITLE_W, AL_LB_LINES, al.lb_ln) : 0;
        free(d);
    }
    free(about);
    al.lbh = (al.lb_logo ? AL_LB_LOGO + AL_LB_GAP : 0) + (al.lb_nl ? al.lb_nl * AL_LB_PITCH + AL_LB_GAP : 0);
}

/* The view's own EVT_AFTER_PAINT: the visible cells or rows and nothing else. It draws what is resident and the placeholder for the rest; it
 * decodes nothing and arms no timer (al_on_load does that). The canvas origin is the content view's, which the scroll_view has moved up by
 * yoffset: it is moved back down by that for the duration of the paint (what canvas_translate does, CANVAS_OY), so the window's top is 0. */
static int al_on_paint(void *ctx, void *e) {
    void *canvas = e ? *(void **)((char *)e + EVENT_PAINT_CANVAS) : (void *)0;
    int off = al_off();
    (void)ctx;
    if (!canvas || !al.view || !al.g.tiles || !al.count) return RET_OK;
    I(canvas, CANVAS_OY) += off;
    if (al.circ) al_paint_head(canvas);
    if (al_lbpage()) al_paint_label(canvas);
    if (al.list)
        al_paint_list(canvas);
    else
        al_paint_grid(canvas);
    I(canvas, CANVAS_OY) -= off;
    return RET_OK;
}

/* ---------------------------------------------------------------------------
 * The loader: one cover per tick on the page's own timer
 */

/* The album to decode next, or -1: of the window's albums without a tile that was tried, the cell nearest the middle
 * of the view, the cells in view before the rest (the window is the view and the rows ahead). */
static int al_next_load(void) {
    int lo, hi, a, best = -1, bd = 0x7fffffff, s = al_off();
    if (!al.g.tiles || !al.count) return -1;
    al_window(&lo, &hi);
    for (a = lo; a <= hi; ++a) {
        tile_t *t = al_find(a);
        int top, h, d;
        if (t && t->art) continue;
        top = al_cell_y(a) - s, h = al.list ? LIST_ROW_H : CELL_H;
        d = m1_abs(top + h / 2 - GRID_VIEW_H / 2);
        if (top >= GRID_VIEW_H || top + h <= 0) d += 100000; /* ahead of the view */
        if (d < bd) bd = d, best = a;
    }
    return best;
}

static int al_on_load(const void *unused);
static int al_first(void);
static void al_layout(int circ);
_Static_assert(PH_SHIFT == AL_PHOTO_Y + AL_PHOTO_D && AL_HEAD_END - PH_SHIFT == AL_PILLS_END &&
                   AL_HEAD_PILL_Y - PH_SHIFT == SG_PILL_Y,
               "the artist header without a circle is the one with it, PH_SHIFT higher");

static void al_pic_wait(void);

/* The artist's picture file as "file://<path>" in url (80 bytes), 1 when there is one: a library artist's non-empty -168 file of its key (or of the lead artist's); a source's artist: the file the source keeps for
 * the artist's coverArt id, asked for when it is missing (0 while it is on its way: the shared cover poll looks again, al_pic_wait; -1 none, the empty marker too). */
static int al_head_url(char *url) {
    int st;
    if (al.src) {
        memcpy(url, "file://", 8);
        st = al.src->cover(al.src, deque_at(al.artist_row, 0), 0, url + 7, 80 - 7);
        if (st == 0) al_pic_wait();
        if (st < 0) al.rk = 2; /* (a source's page: the server has no picture, the poll does not ask again) */
        return st == 1;
    }
    st = ap_lookup(cc_str(deque_at(al.artist_row, 0), REC_TITLE), AP_HEAD, url);
    return st == AP_PHOTO || st == AP_LEAD;
}

/* An artist's page of the library (not a composer's, a source's or Unknown Artist's): the "..." card has Find Artist Photo. */
static int al_can_find(void) {
    const char *name;
    if (!al.head || al.src || al.scope != CLASS_ARTISTS || !al.artist_row) return 0;
    name = cc_str(deque_at(al.artist_row, 0), REC_TITLE);
    return I(deque_at(al.artist_row, 0), REC_ID) != -1 && ap_key(name) && ap_key(name) != ap_key("Unknown Artist");
}

/* Is there a photo for this artist now? */
static int al_has_photo(void) {
    char url[80];
    return al_head_url(url);
}

/* The header's circle, once: the artist's -168 photo (or the lead artist's, ap_lookup; a source's picture file) cut to a circle, a portrait file from its top third (cc_decode box 2, as pv_square cuts it). A photo that
 * does not decode leaves the plain page. */
static void al_head_load(void) {
    char url[80];
    unsigned *px;
    void *b;
    al.hdr_done = 1;
    if (al_head_url(url)) {
        b = ap_bitmap(AL_PHOTO_D, &px);
        if (b) {
            int ok = cc_decode(al.win, url, 1, AL_PHOTO_D, 2, px);
            if (ok) ap_circle(px, AL_PHOTO_D);
            bitmap_unlock_buffer(b);
            if (ok) {
                al.hdr = b;
                return;
            }
            bitmap_destroy(b);
        }
    }
    al_layout(0);
}

/* Arms the loader if there is something to load and it is not running. */
static void al_kick(void) {
    if (al.fg && !al.more_timer && al.view && (al.noscroll || (al.circ && !al.hdr_done) || al_next_load() >= 0))
        al.more_timer = timer_add(al_on_load, (void *)0, AL_MORE_MS);
}

static int al_on_load(const void *unused) {
    int a;
    (void)unused;
    al.more_timer = 0;
    if (!al.view || !al.fg) return RET_OK;
    grid_dir(al_off(), &al.seen, &al.dir);
    if (grid_moving(
            al.sv)) { /* nothing is decoded while it moves: look again next tick (the polling ends with the page, or when nothing is left to load) */
        al_kick();
        return RET_OK;
    }
    if (al.circ && !al.hdr_done) { /* the header's circle first (it is the first thing in view) */
        al_head_load();
        al_redraw();
        al_kick();
        return RET_OK;
    }
    a = al_next_load();
    if (a >= 0) {
        tile_t *t = al_tile(a);
        int top = al_cell_y(a) - al_off();
        al_art(t, a);
        if (top < GRID_VIEW_H && top + (al.list ? LIST_ROW_H : CELL_H) > 0) al_redraw();
    }
    al_kick();
    return RET_OK;
}

/* The scroll_view's EVT_SCROLL (every change of its offset: the drag, the fling, a scroll_to) and its scroll end: the direction is read and the
 * loader armed. */
static int al_on_scroll(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (!al.view) return RET_OK;
    al_fade();
    grid_dir(al_off(), &al.seen, &al.dir);
    al_kick();
    return RET_OK;
}

/* ---------------------------------------------------------------------------
 * The background cache build. Albums with no cache file (neither a picture nor the "no art" marker) are built by the
 * shared worker thread (patch/covercache.c) while the page is up: no Preparing screen, the grid shows the placeholder
 * disc until a cover's file appears. The jobs are the albums nearest the first one in view first. A one-shot timer
 * starts it a moment after the page is up (the scan stats every album's file, so it is not part of opening); a poll
 * every AL_BUILD_MS then watches the worker's done counter and, when it advanced, lets the tiles that found no file try
 * again (al_retry); the loader (al_kick) decodes them one per tick as before. One worker at a time app-wide: when
 * Cover Flow (or another page) holds it, nothing is started. Cancelled and joined when the page goes (or Cover Flow opens).
 */
#define AL_BUILD_START_MS 50
#define AL_BUILD_MS 500
static int al_uh_place(const char *title);
static const unsigned *al_uh_at
    __attribute__((section(".scratch"))); /* (al_order: each album's place, while it sorts) */
static int al_uh_cmp_at(unsigned a, unsigned b) {
    if (al_uh_at[a] != al_uh_at[b]) return al_uh_at[a] < al_uh_at[b] ? -1 : 1;
    return a < b ? -1 : a > b;
}

/* The display order of the list: the saved sort. A source has no song library to read the Recently Added and Year orders from: they follow the album records' own
 * creation time and year (cc_album_order_src). */
static unsigned *al_order(void) {
    free(al.ykey);
    al.ykey = (unsigned *)0;
    if (al.shelf) { /* a shelf's page: the shelf's order (each album at its first place on the shelf), whatever the saved sort */
        int s = sh_find(al.shelf);
        unsigned n = al.albums ? deque_size(al.albums) : 0, *o = n ? calloc(n, sizeof *o) : (unsigned *)0,
                 *at = n ? calloc(n, sizeof *at) : (unsigned *)0, i, j;
        if (o && at)
            for (i = 0; i < n; ++i) { /* (stable: rows at the same place keep the library's order) */
                unsigned p = s < 0 ? 0 : (unsigned)sh_has((unsigned)s, cc_str(deque_at(al.albums, i), REC_ALBUM));
                for (j = i; j > 0 && at[j - 1] > p; --j) o[j] = o[j - 1], at[j] = at[j - 1];
                o[j] = i, at[j] = p;
            }
        else
            free(o), o = (unsigned *)0;
        free(at);
        return o;
    }
    if (al.unheard) { /* the Unheard page: waiting longest first (the unheard list's order), whatever the saved sort */
        unsigned n = al.albums ? deque_size(al.albums) : 0, *o = n ? calloc(n, sizeof *o) : (unsigned *)0,
                 *at = n ? calloc(n, sizeof *at) : (unsigned *)0, i;
        if (o && at) {
            for (i = 0; i < n; ++i) o[i] = i, at[i] = (unsigned)al_uh_place(cc_str(deque_at(al.albums, i), REC_ALBUM));
            al_uh_at = at;
            cc_heapsort(o, n, al_uh_cmp_at);
            al_uh_at = (const unsigned *)0;
        } else
            free(o), o = (unsigned *)0;
        free(at);
        return o;
    }
    if (!al.src && !al.artist_row &&
        al.sort == CC_SORT_YEAR) /* the library's Year order: its scan's years are the list's sections */
        return cc_album_order_years(al.albums, al.rev, &al.ykey);
    if (al.sect) { /* an artist's sections: the sort within each, the Members first and All Songs last (as_sect_order) */
        unsigned n = al.albums ? deque_size(al.albums) : 0, *o = cc_album_order_mode(al.albums, al.sort, al.rev),
                 i; /* (over the whole list: a dropped All Songs record stays past the count) */
        if (!o && n && (o = calloc(n, sizeof *o)) != (unsigned *)0)
            for (i = 0; i < n; ++i) o[i] = i;
        if (o) as_sect_order(o, al.sec, n);
        return o;
    }
    return (al.src ? cc_album_order_src : cc_album_order_mode)(al.albums, al.sort, al.rev);
}

#define AL_SCAN_BATCH 64 /* albums stat'ed per scan step */
#define AL_SCAN_MS 20 /* between steps: input is served in between */

/* The tiles that were shown as the placeholder for want of a cache file, and whose file exists now, try again. */
static void al_retry(void) {
    char url[80];
    int i, any = 0;
    for (i = 0; al.g.tiles && i < GRID_TILES; ++i) {
        tile_t *t = &al.g.tiles[i];
        if (t->album && t->art == 2 && cc_url(url, t->ckey)) t->art = 0, any = 1;
    }
    if (any) al_kick();
}

static int al_on_build(const void *unused);
static void al_recheck(void);
static void al_recheck_done(void);

/* A source's covers on the shared poll (patch/libsrc.c ls_cover_poll): a cover the source is fetching (cover() returned 0) is asked for again every LS_COVER_MS while the page is on top, as every tile
 * without a picture is (a tile the source has none for answers -1 again at once); the tiles with load set (patch/grid.c grid_spin_*) show the spinner meanwhile, turned and redrawn by the same tick,
 * and the poll ends when nothing is being fetched or gives up. */
static void al_cp_ask(void) {
    int i;
    if (!al.view || !al.src) return;
    if (al.head && al.scope == CLASS_ARTISTS && !al.circ && al.rk != 2 && al_has_photo())
        al_layout(
            1); /* the artist's picture has arrived: the circle appears in place (still on its way: al_has_photo keeps the poll) */
    for (i = 0; al.g.tiles && i < GRID_TILES; ++i)
        if (al.g.tiles[i].album && al.g.tiles[i].art == 2) al.g.tiles[i].art = 0;
    al_kick();
}
static int al_cp_spin(void) {
    int n = grid_spin_turn(&al.g);
    if (al.view) al_redraw();
    return n;
}
static void al_cp_giveup(void) {
    int i;
    for (i = 0; al.g.tiles && i < GRID_TILES; ++i) al.g.tiles[i].load = 0; /* (the placeholder stays, no spinner) */
    if (al.view) al_redraw();
}
static void al_cover_wait(void) {
    grid_spin_open(&al.g, "wf_spin", 14);
    if (al.view) ls_cover_poll(&al.cp, al.win, al_cp_ask, al_cp_spin, al_cp_giveup);
}
/* The artist's picture (a source's page, no circle yet) is on its way: no spinner, the page is the plain header until the poll finds the file. */
static void al_pic_wait(void) {
    if (al.view) ls_cover_poll(&al.cp, al.win, al_cp_ask, al_cp_spin, al_cp_giveup);
}

/* The page's build set released: a running worker is cancelled (joined if it has finished, else left to exit on its own, cc_build_stop). */
static void al_build_end(void) {
    m1_timer_stop(&al.build_timer);
    if (al.own) cc_build_stop();
    al.own = 0;
    al.scanning = 0;
    if (al.rk == 1) al.rk = 0; /* (a re-check cut short is asked for again) */
}

static int al_on_build(const void *unused) {
    int done;
    (void)unused;
    al.build_timer = 0;
    if (!al.view || !al.own) return RET_OK;
    done = cc_build_done();
    if (done != al.done) al.done = done, al_retry();
    if (done >= cc_build_total()) {
        int rk = al.rk == 1;
        al_build_end();
        if (rk)
            al.rk = 2, al_recheck_done();
        else
            al_recheck(); /* the cover build is over: this artist's photo is looked at */
        return RET_OK;
    }
    al.build_timer = timer_add(al_on_build, (void *)0, AL_BUILD_MS);
    if (!al.build_timer) al_build_end(); /* no way to watch it: stop, the covers built so far stay */
    return RET_OK;
}

/* The scan in steps: the first call (the one-shot AL_BUILD_START_MS) opens the set, every call considers AL_SCAN_BATCH
 * albums (nearest the first one in view first, as cc_build_near_step) and, while more remains, re-arms itself AL_SCAN_MS
 * later so input is served between steps. The worker starts only after the last step: it never reads a job being written. */
static int al_on_build_start(const void *unused) {
    (void)unused;
    al.build_timer = 0;
    if (!al.view || !al.count) return RET_OK;
    if (!al.scanning) {
        if (al.own || al.scanned) return RET_OK;
        if (!cc_build_open(al.count, CC_MISSING)) {
            if (cc_build_orphan()) /* a worker stopped by the page before is still inside a job: ask again shortly */
                al.build_timer = timer_add(al_on_build_start, (void *)0, AL_BUILD_MS);
            return RET_OK;
        }
        al.own = al.scanning = 1;
        al.scan_cur = 0, al.scan_centre = (unsigned)al_first();
    }
    if (!cc_build_near_step(al.albums, al.order, al.keys, al.scan_centre, &al.scan_cur, AL_SCAN_BATCH)) {
        al.build_timer = timer_add(al_on_build_start, (void *)0, AL_SCAN_MS);
        if (!al.build_timer) al_build_end(); /* no way to continue: nothing built, the next foreground retries */
        return RET_OK;
    }
    al.scanning = 0;
    if (!cc_build_total())
        al.scanned = 1; /* everything has its file or marker: no more scans until the page is opened again */
    if (!cc_build_start()) { /* nothing missing, no card, no space, no thread: the set is already freed */
        al.own = 0;
        al_recheck();
        return RET_OK;
    }
    al.done = 0;
    al.build_timer = timer_add(al_on_build, (void *)0, AL_BUILD_MS);
    if (!al.build_timer) al_build_end();
    return RET_OK;
}

/* Starts the build a moment from now unless one is going or already due. */
static void al_build_later(void) {
    if (al.view && al.g.tiles && !al.src && !al.own && !al.scanned &&
        !al.build_timer) /* (a source makes its own covers: no cache worker) */
        al.build_timer = timer_add(al_on_build_start, (void *)0, AL_BUILD_START_MS);
}

static void al_reload_with(void *albums, unsigned n, unsigned *keys, unsigned *years);
static void al_scoped_reload(int fg);
static int al_same_u(const unsigned *a, const unsigned *b, unsigned n);

/* The library Albums rows (cc_albums) that keep(row, ctx) takes, Unknown Album never, copied in the library's order into a list the page owns; *lrow (heap) the library row of each. NULL (and
 * *lrow NULL) when none is taken or there is no memory. */
static void *al_rows_where(int (*keep)(void *, const void *), const void *ctx, unsigned **lrow) {
    void *all = cc_albums(), *out = (void *)0;
    unsigned i, n = all ? deque_size(all) : 0, k = 0, *rows = n ? calloc(n, sizeof *rows) : (unsigned *)0;
    *lrow = (unsigned *)0;
    if (rows && (out = _create_deque("stSongInfo")) != (void *)0) {
        deque_init(out);
        for (i = 0; i < n; ++i) {
            void *rec = deque_at(all, i);
            if (I(rec, REC_ID) == -1 || !keep(rec, ctx)) continue;
            _deque_push_back(out, rec); /* (the stock copy: the record and its strings) */
            if (deque_size(out) != k + 1) break;
            rows[k++] = i;
        }
    }
    if (all) deque_destroy(all);
    if (!k) {
        if (out) deque_destroy(out);
        free(rows);
        return (void *)0;
    }
    *lrow = rows;
    return out;
}

/* A label's albums: the rows whose first track's file has the label (labels.h lb_path, ASCII case aside; an album's label is its first track's). */
static int al_has_label(void *rec, const void *ctx) {
    (void)ctx;
    return lb_same(lb_path(cc_str(rec, REC_PATH)), al.label);
}

static void *al_label_list(unsigned **lrow) { return al_rows_where(al_has_label, (const void *)0, lrow); }

/* A shelf's albums: the shelves read again (sh_read: only when the folder changed), the shelf found by name, the rows whose title it names (sh_has, ASCII case aside). NULL when the shelf is gone. */
static int al_on_shelf(void *rec, const void *s) { return sh_has(*(const unsigned *)s, cc_str(rec, REC_ALBUM)) >= 0; }

static void *al_shelf_list(unsigned **lrow) {
    int s;
    unsigned i;
    *lrow = (unsigned *)0;
    sh_read();
    s = sh_find(al.shelf);
    if (s < 0) return (void *)0;
    i = (unsigned)s;
    return al_rows_where(al_on_shelf, &i, lrow);
}

/* The Unheard page's albums: the place in the unheard list (waiting longest first) of a library title (uh_key; a binary search of uh_ord), or -1. */
static int al_uh_place(const char *title) {
    unsigned k = uh_key(title), lo = 0, hi = al.uh_n;
    while (k && lo < hi) {
        unsigned mid = lo + (hi - lo) / 2, m = al.uh_keys[al.uh_ord[mid]];
        if (m == k) return (int)al.uh_ord[mid];
        if (m < k)
            lo = mid + 1;
        else
            hi = mid;
    }
    return -1;
}

static int al_uh_cmp(unsigned a, unsigned b) {
    if (al.uh_keys[a] != al.uh_keys[b]) return al.uh_keys[a] < al.uh_keys[b] ? -1 : 1;
    return a < b ? -1 : a > b;
}

/* A row is kept when its title is unheard and its place not taken yet (taken: a byte per place; two rows of one title show once). */
static int al_on_unheard(void *rec, const void *taken) {
    int p = al_uh_place(cc_str(rec, REC_ALBUM));
    if (p < 0 || ((unsigned char *)taken)[p]) return 0;
    ((unsigned char *)taken)[p] = 1;
    return 1;
}

/* The seen record brought up to date (uh_update: one album-list query, an append when something is new), the unheard list read (uh_list; its titles let go at once), the library rows of those
 * titles found (uh_key; a title with no row shows nothing and is not counted). NULL under the kill switch, with nothing unheard or no memory. */
static void *al_unheard_list(unsigned **lrow) {
    const char **titles;
    unsigned char *taken;
    void *out = (void *)0;
    unsigned i;
    *lrow = (unsigned *)0;
    free(al.uh_keys);
    free(al.uh_ord);
    al.uh_keys = al.uh_ord = (unsigned *)0, al.uh_n = 0;
    if (home_off()) return (void *)0;
    uh_update();
    al.uh_keys = calloc(UH_MAX, sizeof *al.uh_keys);
    titles = calloc(UH_MAX, sizeof *titles);
    if (al.uh_keys && titles) al.uh_n = uh_list(al.uh_keys, titles, UH_MAX);
    uh_free(); /* (the keys are all the page keeps) */
    free(titles);
    al.uh_ord = al.uh_n ? calloc(al.uh_n, sizeof *al.uh_ord) : (unsigned *)0;
    taken = al.uh_n ? calloc(al.uh_n, 1) : (unsigned char *)0;
    if (al.uh_ord && taken) {
        for (i = 0; i < al.uh_n; ++i) al.uh_ord[i] = i;
        cc_heapsort(al.uh_ord, al.uh_n, al_uh_cmp);
        out = al_rows_where(al_on_unheard, taken, lrow);
    } else
        al.uh_n = 0;
    free(taken);
    return out;
}

/* The Show filter's albums: the rows whose title is in the favourites' list (favalbums_find, ASCII case aside), read once. */
static int al_is_fav(void *rec, const void *l) { return favalbums_find(l, cc_str(rec, REC_ALBUM)) >= 0; }

static void *al_fav_list(unsigned **lrow) {
    void *l = favalbums_load(), *out = (void *)0;
    *lrow = (unsigned *)0;
    if (l && favalbums_count(l)) out = al_rows_where(al_is_fav, l, lrow);
    favalbums_free(l);
    return out;
}

/* The library's own list (no artist, label or source): every album, or with the Show filter on the favourites (and their library rows). */
static void *al_lib_list(unsigned **lrow) {
    *lrow = (unsigned *)0;
    return al.fav ? al_fav_list(lrow) : cc_albums();
}

/* The Favorites row's star: filled while the Show filter is on. */
static void al_fav_glyph(void) {
    if (al.vs.glyph[VS_SELECT - VS_SORTS])
        image_base_set_image(al.vs.glyph[VS_SELECT - VS_SORTS], al.fav ? "pod_ic_vsfaved" : "pod_ic_vsfav");
}

static int al_on_fg(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    al.fg = 1;
    /* The local library's list is read once at open: songs deleted on an album page above leave the removed album in the grid, and its tile then opens
     * whatever the stock query makes of the stale row. The unscoped list is read again (same list: the records swap, nothing redraws). A label hop's
     * restack (albums_show_label) has just read it: that foreground, inside the restack call, reads nothing. */
    if (al.fresh)
        al.fresh = 0;
    else if (al.started && !al.src) {
        if (al.artist_row)
            al_scoped_reload(1);
        else if (
            al.label || al.shelf || al.unheard ||
            al.fav) { /* a label's, a shelf's (the shelves read again), Unheard (seen and the log read again), the favourites': the rows found again (the new row numbers with them) */
            unsigned *rows;
            void *fresh = al.label     ? al_label_list(&rows)
                          : al.shelf   ? al_shelf_list(&rows)
                          : al.unheard ? al_unheard_list(&rows)
                                       : al_fav_list(&rows);
            if (fresh || !cc_list_failed()) {
                free(al.lrow);
                al.lrow = rows;
                al_reload_with(fresh, fresh ? deque_size(fresh) : 0, (unsigned *)0, (unsigned *)0);
                if (al.label) al_label_meta();
                if (al.shelf) al_shelf_meta();
                if (al.unheard) al_unheard_meta();
            } else
                free(rows);
        } else {
            void *fresh = cc_albums();
            if (fresh || !cc_list_failed())
                al_reload_with(fresh, fresh ? deque_size(fresh) : 0, (unsigned *)0,
                               (unsigned *)0); /* (a failed read keeps the grid) */
        }
    }
    if (al.finding) { /* back from Find Artist Photo: a photo that was picked shows at once */
        al.finding = 0;
        if (ap_epoch() != al.rk_ep) al_recheck_done();
    }
    al_kick();
    al_build_later();
    return RET_OK;
}

/* ---------------------------------------------------------------------------
 * Touch (the pointer events the scroll_view passes down to the content view)
 */

/* The grid album under content point (x, y), or -1 for a gap, the margins and the empty tail of the last row. */
static int al_cell_at(int x, int y) {
    if (al_gsec()) { /* a header (the pinned band too) and the gaps are dead; a section's row r holds its albums from its first */
        int row = az_at(&al.gz, y), cx = x - GRID_MARGIN, ry, a;
        if (row < 0 || cx < 0 || az_pin_hit(&al.gz, y)) return -1;
        ry = y - az_row_y(&al.gz, row);
        if (ry >= CELL_H || cx % GRID_COL_PITCH >= GRID_COVER || cx / GRID_COL_PITCH >= GRID_COLS) return -1;
        a = al_g_first(row) + cx / GRID_COL_PITCH;
        return a <= al_g_last(row) ? a : -1;
    }
    y -= al_top(); /* (the title block above the grid is no cell) */
    if (y < 0 || y >= al_content() - al_top()) return -1;
    return grid_cell_at(&al.g, x, y, GRID_ROW_GAP, (int)al.count);
}

/* The list album under content point y, or -1 below the last row. */
static int al_row_at(int y) {
    return az_pin_hit(&al.az, y)
               ? -1
               : az_at(&al.az, y); /* -1 for a header (the pinned band too), the air below and above */
}

/* The album under the pointer event: its screen position into the content view's coordinates (widget_to_local includes the scroll offset). */
static int al_item_of(void *e) {
    int pt[2];
    grid_ev_local(al.view, e, pt);
    return al.list ? al_row_at(pt[1]) : al_cell_at(pt[0], pt[1]);
}

/* ---------------------------------------------------------------------------
 * Hops in place (the window is single-instance): an artist's Members tile swaps the page onto the member, an album page's label tap (albums_show_label) onto the label's albums; Back returns to the
 * page before it
 */

static void al_stop_scroll(void);
static void al_pills(void);
static void al_shape(int list);

/* The page onto another view: an artist (row, a one-row deque, scope its class, sect by sections), a label (label, a heap name), a shelf (shelf, a heap name), Unheard (unheard), or all albums (all
 * NULL / 0). The page owns what it is given; the caller keeps the row and the names it showed. Everything al_open sets by the view is set again (the title or the name header with the pills, the label's
 * folder, Cover Flow and the "..." card's rows, the order), the list read again and made anew, scrolled to `off` (clamped). */
static void al_show(void *row, char *label, char *shelf, int unheard, unsigned scope, int sect, int off) {
    const char *name = row       ? cc_str(deque_at(row, 0), REC_TITLE)
                       : label   ? label
                       : shelf   ? shelf
                       : unheard ? TR("Unheard")
                                 : TR("Albums");
    int max, find, want, lp = label || shelf || unheard;
    al_stop_scroll();
    m1_timer_stop(&al.more_timer);
    al_build_end(); /* (the cover scan and the photo re-check were for the other page) */
    al.scanned = 0, al.rk = 0;
    if (al.vs.on) vs_menu(&al.vs, 0, al.sort, al.rev, al.list);
    if (al.hdr) bitmap_destroy(al.hdr);
    al.hdr = (void *)0, al.hdr_done = 0;
    al.stamped = 0; /* (another artist: made again) */
    if (label != al.label) { /* the labels table is held while a label is shown; its folder read again */
        if (label) lb_acquire();
        if (al.label) lb_release();
        if (al.lb_logo) bitmap_destroy(al.lb_logo);
        free(al.lb_text);
        free(al.lb_ln);
        al.lb_logo = (void *)0, al.lb_text = (unsigned *)0, al.lb_ln = (pw_line_t *)0, al.lb_nl = al.lbh = 0;
        al.label = label;
        if (label) al_label_head();
    }
    if (shelf != al.shelf) { /* the shelves are held while a shelf is shown */
        if (shelf) sh_acquire();
        if (al.shelf) sh_release();
        al.shelf = shelf;
    }
    if (!unheard != !al.unheard) { /* the listening view is held while Unheard is shown */
        if (unheard) lg_acquire();
        if (al.unheard) {
            free(al.uh_keys);
            free(al.uh_ord);
            al.uh_keys = al.uh_ord = (unsigned *)0, al.uh_n = 0;
            uh_free();
            lg_release();
        }
        al.unheard = unheard;
    }
    al.artist_row = row, al.scope = row ? scope : 0, al.sect = row ? sect : 0;
    al.pills = (row || (lp && !unheard)) && al.btn_play && al.btn_shuffle; /* (Unheard: no pills) */
    al.head = row && al.pills && al.name_lbl;
    al.circ = al.head && al.scope == CLASS_ARTISTS && al_has_photo();
    al.shuf = ps_shufbtn();
    if (al.pills)
        al_pills();
    else
        m1_show(al.btn_play, 0), m1_show(al.btn_shuffle, 0);
    m1_show(widget_lookup(al.win, "btn_coverflow", 1),
            !lp); /* (a label's or a shelf's page: Cover Flow is the library's) */
    if (al.btn) { /* (the capsule's left cap without Cover Flow, else its middle piece) */
        grid_icons(al.btn, lp ? "pod_nav_more" : "pod_nav_moremid", lp ? "pod_nav_more_down" : "pod_nav_moremid_down");
    }
    if (al.small) grid_title_end(al.small, lp ? NAV_VIEW_X : NAV_CF_X);
    az_fit(al.big, name);
    az_fit(al.small, name);
    if (al.head) {
        az_fit(al.name_lbl, name);
        widget_move(al.name_lbl, PH_NAME_X, AL_NAME_Y - al_gone());
    }
    m1_show(al.name_lbl, al.head);
    m1_show(al.big, !al.head);
    find = row && al_can_find();
    al.fav = !row && !lp && !al.src && favalbums_show();
    vs_offer(&al.vs,
             shelf || unheard
                 ? VS_WITH_VIEWS /* (a shelf's page, Unheard: its own order, the views alone) */
                 : (row ? VS_ALL_SORTS & ~(1u << CC_SORT_ARTIST) : VS_ALL_SORTS) | VS_WITH_VIEWS |
                       (find || (!row && !label && ls_caps(al.src) & LS_CAP_SEARCH) ? VS_WITH_SEARCH : 0) |
                       (!row && !label && !al.src ? VS_WITH_SELECT : 0)); /* (the library's page: the Favorites row) */
    al_fav_glyph();
    widget_set_tr_text(al.vs.label[VS_SEARCH], find ? "Find Artist Photo" : "Search Albums");
    if (al.vs.glyph[VS_SEARCH - VS_SORTS])
        image_base_set_image(al.vs.glyph[VS_SEARCH - VS_SORTS], find ? "pod_ic_vsphoto" : "pod_ic_vssearch");
    al.sort = row ? cc_scoped_sort() : cc_sort_mode();
    al.rev = cc_sort_rev();
    want = label ? 1 : !al_use_grid(); /* a label's page is a list; the others the saved view */
    if (want != al.list) {
        az_rail_end(&al.az);
        al.list = want, al.press = 0, al.down = 0, al.dir = 1;
        if (al.g.tiles) grid_drop(&al.g), al_shape(want);
        vs_view(&al.vs, want);
    }
    al.az.top = al.gz.top = al_top();
    al.count = 0; /* (another list: the tiles made anew, never the same-list swap) */
    if (row)
        al_scoped_reload(0);
    else {
        unsigned *rows = (unsigned *)0;
        void *list = label     ? al_label_list(&rows)
                     : shelf   ? al_shelf_list(&rows)
                     : unheard ? al_unheard_list(&rows)
                               : al_lib_list(&rows);
        free(al.lrow);
        free(al.sec);
        al.lrow = rows, al.sec = (unsigned char *)0, al.nmem = 0;
        al_reload_with(list, list ? deque_size(list) : 0, (unsigned *)0, (unsigned *)0);
        if (label) al_label_meta();
        if (shelf) al_shelf_meta();
        if (unheard) al_unheard_meta();
    }
    max = al_max_scroll();
    widget_set_prop_int(al.sv, "yoffset", off < 0 ? 0 : off > max ? max : off);
    al.seen = al_off();
    al_fade();
    al_redraw();
    al_kick();
    al_build_later();
}

/* The library's Artists row named `name` (ASCII case aside) as a one-row deque, or NULL (Split Artists off: a member's record is a split row, whose songs only the split index answers). */
static void *al_stock_artist(const char *name) {
    void *list;
    unsigned i, n;
    if (loadLocalClassList(CLASS_ARTISTS) <= 0) return (void *)0;
    list = *(void **)PDEQ_SHOWLIST;
    for (i = 0, n = list ? deque_size(list) : 0; i < n; ++i) {
        void *r = deque_at(list, i);
        if (I(r, REC_ID) != -1 && !cc_nocase(cc_str(r, REC_TITLE), name)) return so_row_deque(r);
    }
    return (void *)0;
}

/* The page shown now kept for Back (AL_BACK at most, the oldest dropped): its artist row and label move to the entry (al_show takes the next page's). */
static void al_push(void) {
    al_back_t *b;
    if (al.nback == AL_BACK) {
        unsigned i;
        if (al.back[0].row) deque_destroy(al.back[0].row);
        free(al.back[0].label);
        free(al.back[0].shelf);
        for (i = 1; i < AL_BACK; ++i) al.back[i - 1] = al.back[i];
        --al.nback;
    }
    b = &al.back[al.nback++];
    b->row = al.artist_row, b->label = al.label, b->shelf = al.shelf, b->unheard = al.unheard, b->scope = al.scope,
    b->sect = al.sect, b->off = al_off();
}

/* A member's tile: the artist shown now kept for Back, the page on the member. */
static void al_member(void *rec) {
    void *d = as_mask() ? so_row_deque(rec) : al_stock_artist(cc_str(rec, REC_TITLE));
    if (!d) return;
    al_push();
    al_show(d, (char *)0, (char *)0, 0, CLASS_ARTISTS, 1, 0);
}

/* Back: the page a Members tap or a label hop left (where it was scrolled), else the page closes. */
static int al_on_back(void *ctx, void *e) {
    if (al.view && al.nback) {
        void *cur = al.artist_row;
        char *lab = al.label, *shf = al.shelf;
        al_back_t b = al.back[--al.nback];
        memset(&al.back[al.nback], 0, sizeof b);
        al_show(b.row, b.label, b.shelf, b.unheard, b.scope, b.sect, b.off);
        if (cur) deque_destroy(cur);
        free(lab);
        free(shf);
        return RET_OK;
    }
    return m1_on_back(ctx, e);
}

static int al_on_down(void *ctx, void *e) {
    int a;
    (void)ctx;
    al.down = 0;
    if (!e || !al.view) return RET_OK;
    a = al_item_of(e);
    al.down = a + 1, m1_tap_at(&al.tap, e);
    if (al.list) grid_set_press(&al.press, a + 1, al.sv);
    return RET_OK;
}

static int al_on_up(void *ctx, void *e) {
    int a = al.down - 1;
    (void)ctx;
    al.down = 0;
    if (al.list) grid_set_press(&al.press, 0, al.sv);
    if (a < 0 || !e || !al.view) return RET_OK;
    if (m1_tap_near(&al.tap, e) && al_item_of(e) == a) {
        int row = (int)(al.order ? al.order[a] : (unsigned)a); /* the stock row */
        if (al.src) { /* a source's album: its album page; an artist's All Songs tile: the source's songs of that artist */
            void *rec = deque_at(al.albums, (unsigned)row);
            if (al_is_card(
                    rec)) /* the tile's own record (ID_ALL_SONGS, the artist's id in its path), so the source lists the artist's songs */
                songs_open_src_in(al.src, LS_SONGS, rec, cc_str(deque_at(al.artist_row, 0), REC_TITLE));
            else
                album_open_src(al.src, 0, rec);
            return RET_OK;
        }
        /* the All Songs tile of an artist or a composer: our Songs page on every song (Cover Flow's All albums card; a page that does not open
         * leaves the stock page on the All songs row) */
        if (al_is_card(deque_at(al.albums, (unsigned)row)) &&
            songs_open_artist(deque_at(al.artist_row, 0), al.scope) != -1)
            return RET_OK;
        if (al.sect) { /* an artist's sections: a member's tile swaps the page onto the member; an album opens its library row, the whole album (as a label's page) */
            if (al.sec[row] == AS_SEC_MEMBERS)
                al_member(deque_at(al.albums, (unsigned)row));
            else if (al.sec[row] != AS_SEC_ALL) {
                /* Next Album: the albums in the order shown past the Members (na_note_albums leaves All Songs out), in the library scope as the album opens: na_end finds each by its
                 * library album name, so an Appears on, Groups or Also known as album plays whole (the artist's stock getters would not find it) */
                if (al.order) na_note_albums(al.albums, al.order + al.nmem, al.count - al.nmem, 0, (void *)0);
                cc_open_album((void *)0, 0, (int)al.lrow[row]);
                na_note_drop();
            }
            return RET_OK;
        }
        na_note_albums(al.albums, al.order, al.count, al.scope,
                       al.artist_row); /* the order shown, for Continue with Next Album */
        cc_open_album(
            al.artist_row, al.scope,
            al.lrow ? (int)al.lrow[row]
                    : row); /* scoped: the artist's list, class 0xff01 / 0xff02; a label's album: its library row */
        na_note_drop();
    }
    return RET_OK;
}

/* The scroll_view took the gesture as a drag (it aborts its children's press), or the window went to the background. */
static int al_on_abort(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    al.down = 0;
    if (al.list) grid_set_press(&al.press, 0, al.sv);
    return RET_OK;
}

static int al_on_bg(void *ctx, void *e) {
    az_rail_end(&al.az);
    al_on_abort(ctx, e);
    al.fg = 0;
    m1_timer_stop(&al.more_timer);
    return RET_OK;
}

/* ---------------------------------------------------------------------------
 * The page and the toggle
 */
/* The navbar's Cover Flow button: the same open as the menu's row (the playing album, else the last), over this
 * page, so Back returns here. */
static int al_on_cover(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (al.src) return RET_OK; /* HOOK: Cover Flow is the stock library's window; a source has none yet */
    al_build_end(); /* one worker at a time: Cover Flow builds what is missing itself, with its Preparing screen */
    if (al.artist_row)
        coverflow_artist(al.artist_row, 0, al.scope); /* the same artist's covers */
    else
        coverflow_open();
    return RET_OK;
}

/* A source's artist page: the pills play the source's songs of the artist, the list the All Songs tile opens (the deque's last record, ID_ALL_SONGS, whose path carries the artist's id): in order from the first, or
 * shuffled from a random one. A DSD track that is not on the card asks to download (ls_dsd_confirm copies its row, so the list can go). */
static void al_play_src(int how) {
    void *all, *list;
    int r;
    if (!al.albums || !deque_size(al.albums)) return;
    all = deque_at(al.albums, deque_size(al.albums) - 1);
    if (!al_is_card(all)) return;
    list = al.src->list(al.src, LS_SONGS, all);
    if (!list) { /* the artist's songs are not derived yet (the fill makes the artist files): say so, not nothing */
        if (al.src->state && al.src->state(al.src, LS_SONGS, all) == LS_ST_LOADING)
            pod_toast(TR("Loading…"));
        else
            pod_toast(TR("Can't play"));
        return;
    }
    r = so_play_src(al.src, CLASS_ARTISTS, list, how == SO_SHUFFLE ? -1 : 0, how, pod_open_player);
    if (r == -2) ls_dsd_confirm(al.src, list, how == SO_SHUFFLE ? -1 : 0);
    deque_destroy(list);
}

/* Track a comes after track b on its album: by disc, then by track number. */
static int al_track_after(void *a, void *b) {
    return I(a, REC_DISC) != I(b, REC_DISC) ? I(a, REC_DISC) > I(b, REC_DISC) : I(a, REC_TRACK) > I(b, REC_TRACK);
}

/* A label's track: its own label is the page's (labels.h). */
static int al_label_song(void *song) { return lb_same(lb_path(cc_str(song, REC_PATH)), al.label); }
/* A shelf's: any track of the albums shown. */
static int al_any_song(void *song) {
    (void)song;
    return 1;
}

/* A label's or a shelf's page: the library's tracks that mine() takes, album by album in the page's order, each album by disc then track (an album name the page shows twice takes its tracks
 * once), played as the queue itself: in order from the first, or in the stock Shuffle mode from a random one. */
static void al_play_albums(int (*mine_of)(void *), int how) {
    void *all = cc_songs(), *q = (void *)0, **mine = (void **)0;
    unsigned n = all ? deque_size(all) : 0, m = 0, k = 0, i, a;
    if (n && (mine = calloc(n, sizeof *mine)) != (void **)0) {
        for (i = 0; i < n; ++i) {
            void *r = deque_at(all, i);
            if (mine_of(r)) mine[m++] = r;
        }
        for (a = 0; a < al.count; ++a) { /* the album's tracks to the front of what is left, then sorted there */
            const char *name = cc_str(cc_row(al.albums, al.order, a), REC_ALBUM);
            unsigned s0 = k;
            for (i = k; i < m; ++i)
                if (lb_same(cc_str(mine[i], REC_ALBUM), name)) {
                    void *t = mine[i];
                    mine[i] = mine[k], mine[k++] = t;
                }
            for (i = s0 + 1; i < k; ++i) {
                void *t = mine[i];
                unsigned j = i;
                for (; j > s0 && al_track_after(mine[j - 1], t); --j) mine[j] = mine[j - 1];
                mine[j] = t;
            }
        }
        if (k && (q = _create_deque("stSongInfo")) != (void *)0) {
            deque_init(q);
            for (i = 0; i < k; ++i) _deque_push_back(q, mine[i]); /* (the stock copy: the record and its strings) */
            if (deque_size(q) == k) so_play_own(q, how == SO_SHUFFLE ? -1 : 0, how, pod_start_player);
            deque_destroy(q);
        }
        free(mine);
    }
    if (all) deque_destroy(all);
}

/* An artist's page: Play is every song of the artist in order from the first, Shuffle the stock Shuffle mode from a random one (the Songs page's pills on the artist's list). A label's: its tracks
 * (al_play_albums); a shelf's: its albums in the shelf's order (Play alone). */
static int al_on_play(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (al.src && al.artist_row && al.count)
        al_play_src(SO_IN_ORDER);
    else if (al.artist_row && al.count)
        songs_play_artist(deque_at(al.artist_row, 0), al.scope, SO_IN_ORDER);
    else if (al.label && al.count)
        al_play_albums(al_label_song, SO_IN_ORDER);
    else if (al.shelf && al.count)
        al_play_albums(al_any_song, SO_IN_ORDER);
    return RET_OK;
}

static int al_on_shuffle(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (al.src && al.artist_row && al.count)
        al_play_src(SO_SHUFFLE);
    else if (al.artist_row && al.count)
        songs_play_artist(deque_at(al.artist_row, 0), al.scope, SO_SHUFFLE);
    else if (al.label && al.count)
        al_play_albums(al_label_song, SO_SHUFFLE);
    return RET_OK;
}

/* The page's state let go: its timers, worker, bitmaps, lists and back stack (the window is left to its owner). */
static void al_release(void) {
    m1_timer_stop(&al.more_timer);
    m1_timer_stop(&al.gen_timer);
    ls_cover_end(&al.cp);
    ls_spin_end(al.spin);
    al_build_end(); /* the timer removed, the worker cancelled (cc_build_stop) */
    grid_free(&al.g);
    if (al.hdr) bitmap_destroy(al.hdr);
    az_free(&al.az);
    if (al.albums) deque_destroy(al.albums);
    if (al.artist_row) deque_destroy(al.artist_row);
    free(al.keys);
    free(al.years);
    free(al.ykey);
    free(al.order);
    if (al.label) lb_release();
    if (al.lb_logo) bitmap_destroy(al.lb_logo);
    free(al.lb_text);
    free(al.lb_ln);
    free(al.label);
    if (al.shelf) sh_release();
    free(al.shelf);
    if (al.unheard) uh_free(), lg_release();
    free(al.uh_keys);
    free(al.uh_ord);
    free(al.lrow);
    free(al.sec);
    while (al.nback > 0) {
        al_back_t *b = &al.back[--al.nback];
        if (b->row) deque_destroy(b->row);
        free(b->label);
        free(b->shelf);
    }
    memset(&al, 0, sizeof al);
}

/* ctx: the window the handler was bound on (0: the page's own). A window albums_show_label closed after letting its state go is no longer the page's: its destroy leaves the page alone. */
static int al_on_destroy(void *ctx, void *e) {
    (void)e;
    if (!ctx || ctx == al.win) al_release();
    return RET_OK;
}

/* The rail of the list mode: shown with sections (and the Index Rail switch on), hidden in the grid. */
static void al_rail(void) {
    if (!al.az_ok) return;
    if (al.list)
        az_rail_fit(&al.az, GRID_VIEW_H);
    else {
        m1_show(al.az.rail, 0);
        m1_show(al.az.bubble, 0);
    }
}

static int al_on_rail(void *ctx, void *e) {
    (void)ctx;
    if (al.view && al.list) az_rail_event(&al.az, e);
    return RET_OK;
}

static int al_on_rail_paint(void *ctx, void *e) {
    (void)ctx;
    if (al.view && al.list) az_rail_paint(&al.az, e);
    return RET_OK;
}

/* The sections of the library list in the Title order only: the rank of the first letter of the album's title (cc_name_initial: a CJK title as its pinyin initial, kana
 * as its Hepburn initial), az_sections' labelling (the list keeps its order, a stray stays in the section around it). Z-A mirrors the ranks as the Songs page does
 * (Z is rank 0 .. A rank 25, "#" last, so they still rise down the list) and its letters back. The Artist, Recently Added and Year orders, the artist's own albums (their
 * order is Cover Flow's) and a page without memory or without the furniture: a plain list. */
/* An artist's sections (al.sect): a heading per section in the display order, only for a section that has albums, the All Songs tile under the last one (a page of All Songs alone: none;
 * a group with members and no albums: its own Songs heading, not under Members). The list has no rail (the headings are named); in the grid each section starts a row of its own (gstart),
 * and with Section Headers off it is the plain grid, the sections' order kept. */
static const char *const al_sec_keys[AS_NSEC] = {"Members", "Albums",        "Collaborations", "Appears on",
                                                 "Groups",  "Also known as", "Songs"};
static void al_named(void) {
    unsigned char *sec = calloc(al.count, 1);
    unsigned i;
    if (!sec) return;
    for (i = 0; i < al.count; ++i) {
        unsigned s = al.sec[al.order ? al.order[i] : i];
        sec[i] = (unsigned char)(s == AS_SEC_ALL && i && sec[i - 1] != AS_SEC_MEMBERS ? sec[i - 1] : s);
    }
    if (sec[0] != AS_SEC_ALL) {
        az_named_sections(&al.az, sec, (int)al.count, 1, (unsigned *)0, al_sec_keys);
        al.az.norail = 1;
        al.gz.sv = al.sv, al.gz.st_hdr = al.az.st_hdr, al.gz.hdr_h = al.az.hdr_h, al.gz.row = PITCH,
        al.gz.top = al_top();
        if (al.gz.hdr_h) az_named_sections(&al.gz, sec, (int)al.count, GRID_COLS, al.gstart, al_sec_keys);
    }
    free(sec);
}

static void al_sections(void) {
    unsigned char *rank;
    unsigned i;
    al.az.nsec = al.az.years = al.az.nrail = al.gz.nsec = al.gz.count = 0;
    al.az.sec_text = al.gz.sec_text = (const char *const *)0, al.az.named = al.gz.named = 0;
    if (al.az_ok && al.sect && al.count) {
        al_named();
        return;
    }
    if (!al.az_ok || al.artist_row || al.shelf || al.unheard || !al.count)
        return; /* (a shelf's and Unheard's own order: no sections, no rail) */
    if (al.sort ==
        CC_SORT_YEAR) { /* the library's Year order: a section per year (the Unknown ones last), the rail by decade (az_year_sections) */
        unsigned short *year = al.ykey && al.order && !al.src ? calloc(al.count, sizeof *year) : (unsigned short *)0;
        if (!year) return;
        for (i = 0; i < al.count; ++i) {
            unsigned y = al.ykey[al.order[i]];
            year[i] = y >= 1000 && y <= 2999 ? (unsigned short)y : 0;
        }
        az_year_sections(&al.az, year);
        al.gz.sv = al.sv, al.gz.st_hdr = al.az.st_hdr, al.gz.hdr_h = al.az.hdr_h, al.gz.row = PITCH,
        al.gz.top = al_top();
        if (al.gz.hdr_h) /* the grid: by decade (Section Headers off: the plain grid) */
            az_decade_sections(&al.gz, year, (int)al.count, GRID_COLS, al.gstart);
        free(year);
        return;
    }
    if (al.sort != CC_SORT_TITLE) return;
    rank = calloc(al.count, 1);
    if (!rank) return;
    for (i = 0; i < al.count; ++i) {
        int k = az_rank_of(cc_name_initial(cc_str(cc_row(al.albums, al.order, i), REC_ALBUM)));
        rank[i] = (unsigned char)(al.rev ? az_flip_rank(k) : k);
    }
    az_sections(&al.az, rank, 1);
    free(rank);
    if (al.rev) /* the letters of the mirrored ranks: rank 0 is Z, 25 is A, 26 is "#" */
        az_flip_letters(&al.az);
}

/* The first album in view: its row's first album in the grid, the top row in the list; inside [0, count - 1] also while
 * the list is pulled past an end (overscroll). */
static int al_first(void) {
    int a = al.list     ? az_row_from(&al.az, al_off() + al_hh()) /* (the row just under the pinned band) */
            : al_gsec() ? (al.count ? al_g_first(az_row_from(&al.gz, al_off() + al_hh())) : 0)
                        : al_row_of(al_coff()) * GRID_COLS;
    if (a > (int)al.count - 1) a = (int)al.count - 1;
    return a < 0 ? 0 : a;
}

/* The covers of a mode: the grid's GRID_COVER px with the shelf's GRID_R corners blended into black (the view is black, tiles stay opaque);
 * the list's LIST_ART px with LIST_R corners cut in the alpha (a pressed row's fill lies behind them). */
static void al_shape(int list) { grid_shape(&al.g, list ? LIST_ART : GRID_COVER, list ? LIST_R : GRID_R, list); }

/* The content view as high as the mode's content, and the scroll_view told the same (the list_view layouter sums it again at the next layout). */
static void al_size(void) {
    int h;
    al.az.top = al.gz.top = al_top();
    h = al_content();
    al.az.content = h;
    widget_resize(al.view, AL_W, h);
    widget_set_prop_int(al.sv, "virtual_h", h);
}

/* A coasting list stops (patch/scroll.c sc_down). */
static void al_stop_scroll(void) {
    void *wa = P(al.sv, SC_WA);
    if (wa && I(wa, SC_AN_STATE) == SC_AN_RUNNING && P(wa, SC_AN_WIDGET) == al.sv) {
        widget_animator_destroy(wa);
        stock_scroll_done(al.sv, (void *)0);
    }
}

/* The circle in place: circ 1 draws it with the name and the pills below (AL_NAME_Y, AL_HEAD_PILL_Y); 0 takes its room (PH_SHIFT) out: the same name and pills, the rows with them. The scroll offset is kept inside the new content. */
static void al_layout(int circ) {
    int max;
    if (!al.head || circ == al.circ || !al.view) return;
    al.circ = circ;
    widget_move(al.name_lbl, PH_NAME_X, AL_NAME_Y - al_gone());
    widget_move(al.btn_play, AL_PLAY_X, AL_HEAD_PILL_Y - al_gone());
    widget_move(al.btn_shuffle, AL_SHUFFLE_X, AL_HEAD_PILL_Y - al_gone());
    if (al.hdr) bitmap_destroy(al.hdr);
    al.hdr = (void *)0, al.hdr_done = 0;
    al_stop_scroll();
    al_size();
    max = al_max_scroll();
    if (al_off() > max) widget_set_prop_int(al.sv, "yoffset", max);
    al.seen = al_off();
    al_fade();
    al_redraw();
    al_kick();
}

/* The artist's photo is looked at again by the cover worker (never the UI thread): once, after the page's own cover build, and only when the worker is free (otherwise Home's pass covers it). The albums' first
 * tracks are what the page has. The page's build timer polls it as it does the cover build. */
#define AL_RC_BUF 4096
static void al_recheck(void) {
    char *buf;
    unsigned i, n = 0;
    if (!al.view || !al.head || al.src || al.scope != CLASS_ARTISTS || al.rk || al.own || al.build_timer || !al.albums)
        return;
    al.rk = 2; /* (asked once per open) */
    buf = calloc(1, AL_RC_BUF);
    if (!buf) return;
    for (i = 0; i < (unsigned)deque_size(al.albums); ++i) {
        void *r = deque_at(al.albums, i);
        const char *path = r && I(r, REC_ID) != ID_ALL_SONGS ? cc_str(r, REC_PATH) : "";
        unsigned len = 0;
        while (path[len]) ++len;
        if (!len) continue;
        if (n + len + 2 > AL_RC_BUF) break;
        memcpy(buf + n, path, len);
        n += len;
        buf[n++] = '\n';
    }
    buf[n] = 0;
    al.rk_ep = ap_epoch();
    if (n && ap_recheck(cc_str(deque_at(al.artist_row, 0), REC_TITLE), buf)) {
        al.own = 1, al.rk = 1, al.done = 0;
        al.build_timer = timer_add(al_on_build, (void *)0, AL_BUILD_MS);
        if (!al.build_timer) al_build_end(), al.rk = 2;
    }
    free(buf);
}

/* The re-check is over: if a photo appeared or went, the header switches; a replaced one is read again. */
static void al_recheck_done(void) {
    int want;
    if (!al.view || !al.head || al.src || al.scope != CLASS_ARTISTS) return;
    want = al_has_photo();
    if (want != al.circ)
        al_layout(want);
    else if (want && ap_epoch() != al.rk_ep) {
        if (al.hdr) bitmap_destroy(al.hdr);
        al.hdr = (void *)0, al.hdr_done = 0;
        al_redraw();
        al_kick();
    }
}

/* Switches the mode in place: nothing opens or closes. The first album in view stays at the top. */
static void al_set_mode(int list) {
    int first = al_first(), max;
    al_stop_scroll();
    m1_timer_stop(&al.more_timer);
    az_rail_end(&al.az);
    al.list = list, al.press = 0, al.down = 0, al.dir = 1;
    grid_drop(&al.g); /* the tiles were made for the other shape */
    al_shape(list);
    if (al.g.tiles) grid_placeholder(&al.g);
    al_size();
    al_rail();
    max = al_max_scroll();
    first = !first ? 0
            : list ? az_row_y(&al.az, first) - al_hh() /* (a section's first album brings its header to the top) */
            : al_gsec()
                ? az_row_y(&al.gz, al_g_row(first)) - al_hh()
                : al_top() + first / GRID_COLS * PITCH; /* (the first album is at the top: the title block with it) */
    widget_set_prop_int(al.sv, "yoffset", first > max ? max : first);
    al.seen = al_off();
    al_fade();
    vs_view(&al.vs, list);
    al_redraw();
    al_kick();
}

/* The order changed: the tiles are dropped (they were for other albums), the list starts at the top, the cover scan starts again (nearest the first album in view first). */
static void al_resort(void) {
    free(al.order);
    al.order = al_order();
    if (!al.view || !al.g.tiles) return;
    al_stop_scroll();
    m1_timer_stop(&al.more_timer);
    al_build_end();
    al.scanned = 0;
    al.press = 0, al.down = 0, al.dir = 1;
    grid_drop(&al.g);
    grid_placeholder(&al.g);
    al_sections(); /* (the Title order has them, the others are plain) */
    al_size();
    al_rail();
    widget_set_prop_int(al.sv, "yoffset", 0);
    al.seen = al_off();
    al_fade();
    al_redraw();
    al_kick();
    al_build_later();
}

/* The "..." card's rows: a sort row sets the order in its default direction, the row already ticked reverses it (saved first: a save that fails leaves the old order and its tick); the Grid / List row
 * the other mode, in place, saved (a label's page: not saved, the label opens as a list; the ticked view does nothing); the Search row opens the Search page scoped to albums (patch/search.c; the library search where that will not open). The card closes. */
static int al_on_item(void *ctx, void *e) {
    int k = (int)(long)ctx;
    (void)e;
    if (!al.view) return RET_OK;
    vs_menu(&al.vs, 0, al.sort, al.rev, al.list);
    if (k == VS_SEARCH && al_can_find()) {
        al.rk_ep = ap_epoch(); /* (what the page shows now: al_on_fg looks again when the Find page closes) */
        al.finding = onlineart_open_artist(cc_str(deque_at(al.artist_row, 0), REC_TITLE)) == 0;
    } else if (k == VS_SEARCH) {
        if (al.src)
            search_open_src_in(al.src, SEARCH_ALBUMS); /* the server's search, not the card's */
        else if (search_open_in(SEARCH_ALBUMS) < 0)
            search_open();
    } else if (
        k == VS_SELECT && !al.artist_row && !al_lbpage() &&
        !al.src) { /* the Favorites row: the Show filter the other way, saved first, the list read again from the top */
        unsigned *rows;
        void *list;
        if (favalbums_set_show(!al.fav) < 0) return RET_OK;
        al.fav = !al.fav;
        al_fav_glyph();
        list = al_lib_list(&rows);
        free(al.lrow);
        al.lrow = rows;
        widget_set_prop_int(al.sv, "yoffset", 0);
        al_reload_with(list, list ? deque_size(list) : 0, (unsigned *)0, (unsigned *)0);
    } else if (k == VS_SORTS || k == VS_SORTS + 1) {
        int list = k == VS_SORTS + 1;
        if (list == al.list) return RET_OK;
        al_set_mode(list);
        if (!al.label) /* a label's page: for this visit only */
            home_write_atomic(ALBUMS_FILE, ALBUMS_TMP, al.list ? "0\n" : "1\n");
    } else if (k >= 0 && k < VS_SORTS) {
        int rev = k == al.sort ? !al.rev : 0;
        if (cc_sort_mode_set(k, rev) == k) {
            al.sort = k, al.rev = rev;
            al_resort();
        }
    }
    return RET_OK;
}

static int al_on_scrim(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    vs_menu(&al.vs, 0, al.sort, al.rev, al.list);
    return RET_OK;
}

static int al_on_more(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    if (al.win && al.vs.card) vs_menu(&al.vs, !al.vs.on, al.sort, al.rev, al.list);
    return RET_OK;
}

/* An artist's, a label's or a shelf's page: under the large title the pills as the Songs page's (the label and glyph centred as a pair), shown and live (bound once). A label's and a shelf's sit under the count line,
 * Play alone across both places while the Shuffle buttons are hidden (ps_shufbtn), and always on a shelf's; another page puts them back where the asset has them. */
static void al_pills(void) {
    int solo = (al.label && !al.shuf) || al.shelf, pw = solo ? AL_PLAY_SOLO_W : AL_PLAY_W;
    if (!al.bound) {
        m1_bind(al.win, "btn_play", al_on_play, (void *)0);
        m1_bind(al.win, "btn_shuffle", al_on_shuffle, (void *)0);
        al.bound = 1;
    }
    if (al_lbpage() || al.lbpill) widget_resize(al.btn_play, pw, SG_PILL_H);
    m1_centre_pill(al.btn_play, pw);
    m1_centre_pill(al.btn_shuffle, AL_SHUFFLE_W);
    /* the pills sit under the name, the label's count line, or back at the asset's y */
    if (al.head || al_lbpage() || al.lbpill) {
        int y = al.head ? AL_HEAD_PILL_Y - al_gone() : al_lbpage() ? AL_LB_PILL_Y : SG_PILL_Y;
        widget_move(al.btn_play, AL_PLAY_X, y);
        widget_move(al.btn_shuffle, AL_SHUFFLE_X, y);
    }
    al.lbpill = al_lbpage();
    m1_show(al.btn_play, 1);
    m1_show(al.btn_shuffle, !solo);
}

/* The grid and the handlers, once there is a list to show (at open; a source's page that opened empty gets them at its first album). 0 if the grid could not be made. */
static int al_begin(void) {
    if (!grid_init(&al.g, al.win, GRID_TILES, GRID_COVER, 0)) {
        grid_free(&al.g);
        return 0;
    }
    al.g.lines = 2; /* the album wraps to two lines (the list mode draws its rows itself) */
    if (al.pills) al_pills();
    al.g.az = &al.az; /* (list rows lie below the headers) */
    al_shape(al.list);
    al.g.st_title = al.st_gtitle,
    al.g.st_sub = al.st_gsub; /* the grid's two text styles (the list mode's are drawn by this page) */
    grid_placeholder(&al.g);
    al_sections();
    al_size();
    al_rail();
    al.dir = 1;
    al.fg = 1;
    al.noscroll = grid_scroll_bind(al.sv, al_on_scroll, al.small, &al.title_on);
    al_kick();
    al_build_later();
    if (widget_on(al.win, EVT_WINDOW_TO_FG, al_on_fg, (void *)0))
        widget_on(al.win, EVT_WINDOW_TO_BG, al_on_bg, (void *)0);
    else
        widget_on(al.win, EVT_WINDOW_TO_BG, al_on_abort, (void *)0);
    widget_on(al.view, EVT_POINTER_DOWN, al_on_down, (void *)0);
    widget_on(al.view, EVT_POINTER_UP, al_on_up, (void *)0);
    widget_on(al.view, EVT_POINTER_ABORT, al_on_abort, (void *)0);
    widget_on(al.view, EVT_AFTER_PAINT, al_on_paint, (void *)0);
    if (al.az_ok) {
        az_make_disc(&al.az);
        az_bind_rail(&al.az, al_on_rail, al_on_rail_paint);
    }
    al.started = 1;
    return 1;
}

/* The empty page: the status line says why. A source's page keeps the large title (the content view) and shows, by the source's state: while the list is on its way only the one spinner;
 * no Wi-Fi or a failed request, the reason; else "No albums". */
static void al_empty(void) {
    int st = LS_ST_READY;
    if (al.src && !al.count && al.src->state)
        st = al.src->state(al.src, LS_ALBUMS, al.artist_row ? deque_at(al.artist_row, 0) : (void *)0);
    m1_show(al.view, (al.src != (const lib_src_t *)0 || al.unheard) && !al.count);
    ls_room(al.status, al.spin,
            LS_ROOM_NAV +
                ((!al.src && !al.unheard) || al.count ? 0
                 : al.head
                     ? AL_HEAD_END - al_gone()
                     : SG_TITLE_H)); /* (under the title, or the artist's header, the source's page and Unheard keep) */
    m1_show(al.status, !(st == LS_ST_LOADING && al.spin));
    ls_spin(al.spin, st == LS_ST_LOADING && al.spin != (void *)0);
    if (al.az_ok) m1_show(al.az.rail, 0), m1_show(al.az.bubble, 0); /* (nothing to index) */
    widget_set_tr_text(al.status, al.count                                 ? "Not enough memory"
                                  : al.fav                                 ? "No favorite albums"
                                  : al.unheard                             ? "Nothing unheard."
                                  : al.artist_row || al.src || al_lbpage() ? ls_empty_key(st, "No albums")
                                                                           : "Update Local Music first");
}

/* The source's gen moved: the list is read again and, if it changed, the tiles are made again (the scroll position stays where the content allows). A list that is the same swaps the records only:
 * a sync that finished with the same albums does not stop a fling or blank the covers. */
static void al_src_reload(void) {
    void *albums = al.src->list(al.src, LS_ALBUMS, al.artist_row ? deque_at(al.artist_row, 0) : (void *)0);
    unsigned n = albums ? deque_size(albums) : 0;
    if (n && al.artist_row && I(deque_at(albums, n - 1), REC_ID) == ID_ALL_SONGS && n - 1 < 2)
        --n; /* (the stock rule: the All Songs tile needs two albums) */
    al_reload_with(albums, n, (unsigned *)0, (unsigned *)0);
}

/* The scoped local list again (an artist's, a composer's): the albums, their cache keys and the years, as al_open reads them. */
/* The scoped local list (an artist's, a composer's) as al_open reads it: the albums, their cache keys and years by stock row, the count shown. A library artist's page (al.sect) by sections
 * (as_sections: *sec, *lrow and *nmem with them, the All Songs record kept with two albums or more or none, as the stock rule); where those cannot be made, the flat list (sect 0).
 * A foreground's read (fg) of sections whose inputs did not change (al.stamp), or that could not read the library (cc_list_failed): AL_KEEP, the page keeps what it shows. */
#define AL_KEEP ((unsigned)-1)
static unsigned al_scoped_read(void **albums, unsigned **keys, unsigned **years, unsigned char **sec, unsigned **lrow,
                               unsigned *nmem, int fg) {
    as_sect_t s;
    void *songs;
    unsigned now[AS_STAMP];
    int n;
    *albums = (void *)0, *keys = *years = *lrow = (unsigned *)0, *sec = (unsigned char *)0, *nmem = 0;
    if (al.sect && fg && al.stamped) {
        if (!as_sect_stamp(now) || al_same_u(now, al.stamp, AS_STAMP)) return AL_KEEP;
    }
    if (al.sect && as_sections(cc_str(deque_at(al.artist_row, 0), REC_TITLE), &s) >= 0) {
        n = (int)s.n - (s.n - s.nmem - 1 == 1); /* (one album: no All Songs tile, it stays past the count) */
        *albums = s.albums, *keys = s.keys, *years = s.years, *sec = s.sec, *lrow = s.lrow, *nmem = s.nmem;
        memcpy(al.stamp, s.stamp, sizeof al.stamp), al.stamped = 1;
        s.albums = (void *)0, s.keys = s.years = s.lrow = (unsigned *)0, s.sec = (unsigned char *)0;
        as_sect_free(&s); /* (the members' names) */
        return (unsigned)n;
    }
    if (al.sect && fg && cc_list_failed()) return AL_KEEP; /* (a failed read keeps the page, as a label's) */
    al.sect = 0, al.stamped = 0;
    n = coverflow_artist_albums(al.artist_row, al.scope, 1, albums, keys);
    if (n < 0) n = 0;
    if (n && (songs = songs_artist_list(deque_at(al.artist_row, 0), al.scope)) != (void *)0)
        *years = cc_album_years(*albums, songs);
    return (unsigned)n;
}

/* The scoped list again: at a foreground (fg) only when the sections' inputs changed (a flat page is read again each time, as before). */
static void al_scoped_reload(int fg) {
    void *albums;
    unsigned *keys, *years, *lrow, *olrow = al.lrow, n, i, nmem;
    unsigned char *sec, *osec = al.sec;
    int was = al.sect;
    n = al_scoped_read(&albums, &keys, &years, &sec, &lrow, &nmem, fg);
    if (n == AL_KEEP) return;
    al.nmem = nmem;
    al.sec = sec, al.lrow = lrow; /* (al_order partitions by the new sections) */
    al.moved = was != al.sect || (al.sect && (!osec || al.count != n || !al_same_u(olrow, lrow, n)));
    for (i = 0; al.sect && !al.moved && i < n; ++i) al.moved = osec[i] != sec[i];
    al_reload_with(albums, n, keys, years);
    al.moved = 0;
    free(osec);
    free(olrow);
}

static int al_same_u(const unsigned *a, const unsigned *b, unsigned n) {
    unsigned i;
    if (!a || !b) return a == b;
    for (i = 0; i < n; ++i)
        if (a[i] != b[i]) return 0;
    return 1;
}

/* The list is now albums (n of them, with keys and years by stock row for a scoped page; the page owns all three). The same albums in the same order with the same years and keys swap the records only; anything else
 * makes the tiles again, which are by display position and hold the years as text and the cover keys. */
static void al_reload_with(void *albums, unsigned n, unsigned *keys, unsigned *years) {
    int max, same = 0;
    if (al.started && n && al.count == n && ls_same_list(al.albums, n, albums, n)) {
        unsigned *old = al.order, *oldy = al.ykey;
        al.ykey = (unsigned *)0; /* (al_order frees it: kept to compare) */
        deque_destroy(al.albums);
        al.albums = albums;
        al.order = al_order();
        /* (a deleted track can move an album in the Year or Recently Added order with the rows the same, change a year, or, for a compilation whose library representative was deleted, its cover key: the tiles are by display position and hold the year and the key, so they are made again) */
        same = !al.moved && old && al.order && al_same_u(old, al.order, n) && al_same_u(al.years, years, n) &&
               al_same_u(al.keys, keys, n) && (!al.ykey || (oldy && al_same_u(oldy, al.ykey, n)));
        free(old);
        free(oldy);
    } else {
        free(al.order);
        if (al.albums) deque_destroy(al.albums);
        al.albums = albums;
        al.order = al_order();
    }
    free(al.keys);
    free(al.years);
    al.keys = keys, al.years = years;
    if (same) return;
    al.count = n;
    al.az.count = (int)n;
    if (n) ls_spin(al.spin, 0);
    if (!al.started) {
        if (!n || !al_begin()) {
            al_empty();
            return;
        }
        m1_show(al.status, 0);
        m1_show(al.view, 1);
        return;
    }
    al_stop_scroll();
    al.press = 0, al.down = 0, al.dir = 1;
    grid_drop(&al.g); /* the tiles were for the old list */
    grid_placeholder(&al.g);
    al_sections();
    if (n)
        m1_show(al.status, 0), m1_show(al.view, 1);
    else
        al_empty();
    al_size();
    al_rail();
    max = al_max_scroll();
    if (al_off() > max) widget_set_prop_int(al.sv, "yoffset", max);
    al.seen = al_off();
    al_fade();
    al_redraw();
    al_kick();
}

static int al_on_gen(const void *unused) {
    unsigned g;
    (void)unused;
    al.gen_timer = 0;
    if (!al.view || !al.src) return RET_OK;
    g = al.src->gen(al.src);
    if (g != al.gen) {
        al.gen = g;
        if (ls_gen_rows(al.src) != al.rows)
            al.rows = ls_gen_rows(al.src), al_src_reload(); /* (a download's progress alone moves no albums) */
    }
    al.gen_timer = timer_add(al_on_gen, (void *)0, LS_GEN_MS);
    return RET_OK;
}

static char *al_pending
    __attribute__((section(".scratch"))); /* albums_open_label's name, taken by al_open (which clears al) */
static char *al_pshelf __attribute__((section(".scratch"))); /* albums_open_shelf's, the same way */
static int al_punheard __attribute__((section(".scratch"))); /* albums_open_unheard's, the same way */

/* The page in the given mode. 0 once it is up, -1 if the window could not open, -2 if the asset is not ours (the
 * page is left again). artist_row (a deque holding the stock row of an artist, or a composer when scope says so) scopes it to that artist's albums: the
 * page then owns the deque, from the moment the window is up. */
static int al_open(int list, void *artist_row, unsigned scope, const lib_src_t *src) {
    char *label = al_pending, *shelf = al_pshelf;
    int unheard = al_punheard;
    al_pending = al_pshelf = (char *)0;
    al_punheard = 0;
    if (al.win) {
        free(label);
        free(shelf);
        return -1;
    }
    memset(&al, 0, sizeof al);
    al.win = window_open("m1plus_albums");
    if (!al.win) {
        free(label);
        free(shelf);
        return -1;
    }
    if (label) lb_acquire(); /* (released with the page) */
    if (shelf) sh_acquire();
    if (unheard) lg_acquire(); /* (the listening view, held while the page is up) */
    al.label = label;
    al.shelf = shelf;
    al.unheard = unheard;
    al.list = list;
    al.artist_row = artist_row, al.scope = scope;
    al.src = src == &lib_stock ? (const lib_src_t *)0 : src; /* (the stock source is no source: today's code) */
    widget_on(al.win, EVT_DESTROY, al_on_destroy, al.win);
    m1_bind(al.win, "btn_return", al_on_back,
            (void *)0); /* (an artist's page goes back through the members it showed first) */
    m1_bind(al.win, "btn_backtoplayer", m1_on_player, (void *)0);
    m1_bind(al.win, "btn_coverflow", al_on_cover, (void *)0);
    m1_bind(al.win, "btn_more", al_on_more, (void *)0);
    al.btn = widget_lookup(al.win, "btn_more", 1);
    al.view = widget_lookup(al.win, "view_grid", 1);
    al.sv = widget_lookup(al.win, "albums_scrollview", 1);
    al.status = widget_lookup(al.win, "label_status", 1);
    al.spin = widget_lookup(al.win, "al_spin", 1); /* optional */
    al.btn_play = widget_lookup(al.win, "btn_play", 1); /* optional: an artist's page only */
    al.btn_shuffle = widget_lookup(al.win, "btn_shuffle", 1);
    al.pills = (artist_row || (al_lbpage() && !al.unheard)) && al.btn_play &&
               al.btn_shuffle; /* (a label's or a shelf's page: its Play; Unheard has none) */
    if (al.unheard) m1_show(al.btn_play, 0), m1_show(al.btn_shuffle, 0);
    al.shuf = ps_shufbtn();
    al.name_lbl = widget_lookup(al.win, "al_name", 1); /* optional: the photo header's name */
    al.head = artist_row && al.pills && al.name_lbl;
    al.circ =
        al.head && scope == CLASS_ARTISTS &&
        al_has_photo(); /* (the cache says: a photo, else the header has no circle; a composer: none; a source's artist: its picture file, the circle appears when it arrives) */
    al.fade = widget_lookup(al.win, "img_nb_fade", 1); /* optional */
    al.st_title = widget_lookup(al.win, "label_row_title", 1);
    al.st_sub = widget_lookup(al.win, "label_row_sub", 1);
    al.st_gtitle = widget_lookup(al.win, "label_grid_title", 1);
    al.st_gsub = widget_lookup(al.win, "label_grid_sub", 1);
    if (!al.view || !al.sv || !al.status || !al.st_title || !al.st_sub || !al.st_gtitle || !al.st_gsub) {
        navigator_back(); /* an asset that is not ours */
        return -2;
    }
    if (vs_bind(&al.vs, al.win, al_on_item, al_on_scrim,
                al.shelf || al.unheard
                    ? VS_WITH_VIEWS /* (a shelf's page, Unheard: its own order, the views alone) */
                    : (artist_row ? VS_ALL_SORTS & ~(1u << CC_SORT_ARTIST) : VS_ALL_SORTS) | VS_WITH_VIEWS |
                          ((artist_row ? al_can_find() : !al.label && ls_caps(al.src) & LS_CAP_SEARCH) ? VS_WITH_SEARCH
                                                                                                       : 0) |
                          (!artist_row && !al.label && !al.src ? VS_WITH_SELECT : 0))) {
        /* (the library's page: the Favorites row) */ /* (one artist's albums: no Artist row, and no Search row: it searched the whole library's albums; a source without Search: no row. A library artist's page has Find Artist Photo in the Search row's slot) */
        navigator_back(); /* an asset that is not ours */
        return -2;
    }
    if (artist_row && al_can_find()) { /* the slot's own text and glyph */
        widget_set_tr_text(al.vs.label[VS_SEARCH], "Find Artist Photo");
        if (al.vs.glyph[VS_SEARCH - VS_SORTS])
            image_base_set_image(al.vs.glyph[VS_SEARCH - VS_SORTS], "pod_ic_vsphoto");
    }
    al.sort = artist_row ? cc_scoped_sort() : cc_sort_mode();
    al.rev = cc_sort_rev();
    vs_view(&al.vs, list);
    al.az.win = al.win, al.az.sv = al.sv, al.az.top = al_top(), al.az.row = LIST_ROW_H;
    az_prefs(&al.az);
    al.az_ok = az_bind(&al.az, al.win);
    m1_show(al.status, 0);
    al.small = widget_lookup(al.win, "label_title", 1);
    al.big = widget_lookup(al.win, "al_title", 1);
    if (al_lbpage() || !(ls_caps(al.src) & LS_CAP_COVERFLOW)) {
        /* (a label's or a shelf's page too: Cover Flow is the library's) */ /* no Cover Flow for this source: its button goes and the "..." takes the capsule's left cap (the Artists page's), with the title running to it */
        m1_show(widget_lookup(al.win, "btn_coverflow", 1), 0);
        if (al.btn) {
            grid_icons(al.btn, "pod_nav_more", "pod_nav_more_down");
        }
        if (al.small) grid_title_end(al.small, NAV_VIEW_X);
    }
    if (artist_row) { /* the artist's albums and, with two or more, the All Songs row last, titled with the artist (Cover Flow's scoped list) */
        const char *name = cc_str(deque_at(artist_row, 0), REC_TITLE);
        if (al.src) { /* the source's albums of the artist (its record); keys stay NULL: each album keys itself */
            al.albums = al.src->list(al.src, LS_ALBUMS, deque_at(artist_row, 0));
            al.count = al.albums ? deque_size(al.albums) : 0;
            if (al.count && I(deque_at(al.albums, al.count - 1), REC_ID) == ID_ALL_SONGS && al.count - 1 < 2)
                --al.count;
        } else { /* a library artist's page (not a composer's, nor in the Album Artists view) by sections, else the flat list; the years: one read of the artist's (composer's) songs (the stock queries of the Songs page's artist list) */
            al.sect = as_sectioned(deque_at(artist_row, 0), scope);
            al.count = al_scoped_read(&al.albums, &al.keys, &al.years, &al.sec, &al.lrow, &al.nmem, 0);
        }
        al.order = al_order(); /* the chosen order (Artist as Title); the keys and years stay by stock row */
        az_fit(al.big,
               name); /* both titles cut with an ellipsis to their room (296 px; the 110 px before Cover Flow) */
        az_fit(al.small, name);
        if (al.head) { /* the name under the circle, centred (22 px), in place of the large title */
            az_fit(al.name_lbl, name);
            m1_show(al.name_lbl, 1);
            m1_show(al.big, 0);
            if (!al.circ) widget_move(al.name_lbl, PH_NAME_X, AL_NAME_Y - PH_SHIFT);
        }
    } else if (al.label) { /* a label's albums, the label as the title */
        az_fit(al.big, al.label);
        az_fit(al.small, al.label);
        al_label_head();
        al.albums = al_label_list(&al.lrow);
        al.count = al.albums ? deque_size(al.albums) : 0;
        al.order = al_order();
        al_label_meta();
    } else if (al.shelf) { /* a shelf's albums in the shelf's order, the shelf as the title */
        az_fit(al.big, al.shelf);
        az_fit(al.small, al.shelf);
        al.albums = al_shelf_list(&al.lrow);
        al.count = al.albums ? deque_size(al.albums) : 0;
        al.order = al_order();
        al_shelf_meta();
    } else if (al.unheard) { /* the unheard albums, waiting longest first, "Unheard" as the title */
        az_fit(al.big, TR("Unheard"));
        az_fit(al.small, TR("Unheard"));
        al.albums = al_unheard_list(&al.lrow);
        al.count = al.albums ? deque_size(al.albums) : 0;
        al.order = al_order();
        al_unheard_meta();
    } else {
        az_fit(al.big, TR("Albums")); /* (the language's word) */
        az_fit(al.small, TR("Albums"));
        al.fav = !al.src && favalbums_show(); /* (the Show filter: the library's page alone) */
        al_fav_glyph();
        al.albums = al.src ? al.src->list(al.src, LS_ALBUMS, (void *)0) : al_lib_list(&al.lrow);
        al.count = al.albums ? deque_size(al.albums) : 0;
        al.order = al_order();
    }
    if (al.src) {
        al.gen = al.src->gen(al.src);
        al.rows = ls_gen_rows(al.src);
        al.gen_timer = timer_add(al_on_gen, (void *)0, LS_GEN_MS);
    }
    al.az.count = (int)al.count;
    if (!al.count || !al_begin()) {
        al_empty();
        return 0;
    }
    return 0;
}

/* The M1+ Music menu's Albums row: the mode used last (the grid on a first use). A window that will not open leaves
 * the stock Albums list, through the Home dispatcher. 0 once something is requested. */
int albums_open(void) {
    int r = al_open(!al_use_grid(), (void *)0, 0, (const lib_src_t *)0);
    if (r == -1 && !al.win) return pod_home_open(HOME_ALBUM);
    return r;
}

/* The page on a library source's albums (patch/libsrc.h): `artist` NULL every album, else the source's artist record (the caller keeps it) and that artist's. NULL or &lib_stock is the stock page
 * (albums_open; an artist then opens as albums_open_artist does). The list is src->list(LS_ALBUMS), re-read when src->gen moves; the covers are src->cover (no cache worker); the Recently Added and Year
 * rows show the source's own order; an album tap opens album_open_src, the All Songs tile songs_open_src_in (the artist's songs); the pills play the artist's songs (al_play_src); the Cover Flow button does nothing for a source. 0 once the page is up, -1 if
 * the window could not open (a source has no stock page to fall back on), -2 if the asset is not ours. */
static int al_open_artist(void *row, unsigned scope, const lib_src_t *src) {
    void *d;
    int r;
    if (al.win || !row) return -1;
    d = so_row_deque(row);
    if (!d) return -1;
    r = al_open(!al_use_grid(), d, scope == CLASS_COMPOSERS ? CLASS_COMPOSERS : CLASS_ARTISTS, src);
    if (!al.win) deque_destroy(d); /* else the window's destroy frees it */
    return r;
}

int albums_open_src(const lib_src_t *src, void *artist) {
    if (src == &lib_stock) src = (const lib_src_t *)0;
    if (artist) return al_open_artist(artist, CLASS_ARTISTS, src);
    return src ? al_open(!al_use_grid(), (void *)0, 0, src) : albums_open();
}

/* A record label's albums (patch/labels.h; the Labels page's tap): the library page as a list (the card's Grid row switches for the visit), on the albums whose first track has the label `name`
 * (copied), the name as the title, the count line and the pills under it. The "..." card has the orders and views, no Search; no Cover Flow button. 0 once the page is up, -1 if it could not open, -2 if the asset is not ours. */
int albums_open_label(const char *name) {
    unsigned n = name ? (unsigned)strlen(name) : 0;
    if (al.win || !n) return -1;
    al_pending = calloc(n + 1, 1);
    if (!al_pending) return -1;
    memcpy(al_pending, name, n + 1);
    return al_open(1, (void *)0, 0, (const lib_src_t *)0);
}

/* An Onpu shelf's albums (patch/shelves.h; the Shelves page's tap): the library page in the mode used last on the albums the shelf `name` (copied) names, in the shelf's order, the name as the
 * title, the count line and Play alone under it. The "..." card has the views only; no Cover Flow button. Our Albums page already open lets its state go and closes first. 0 once the page is up,
 * -1 if it could not open (an empty name, no memory), -2 if the asset is not ours. */
int albums_open_shelf(const char *name) {
    unsigned n = name ? (unsigned)strlen(name) : 0;
    if (!n) return -1;
    if (al.win) {
        void *old = al.win;
        al_release(); /* (the window's own destroy, later, finds it is no longer the page's) */
        window_close(old);
    }
    al_pshelf = calloc(n + 1, 1);
    if (!al_pshelf) return -1;
    memcpy(al_pshelf, name, n + 1);
    return al_open(!al_use_grid(), (void *)0, 0, (const lib_src_t *)0);
}

/* The Unheard page (the menu's Unheard row; patch/unheard.h): the library page in the mode used last on the albums that came after the listening log began and have not been heard, waiting longest
 * first, "Unheard" as the title and the count line under it; no pills, no Cover Flow button, the "..." card's views alone; "Nothing unheard." when there are none. Our Albums page already open lets
 * its state go and closes first. 0 once the page is up, -1 if it could not open, -2 if the asset is not ours. */
int albums_open_unheard(void) {
    if (al.win) {
        void *old = al.win;
        al_release(); /* (the window's own destroy, later, finds it is no longer the page's) */
        window_close(old);
    }
    al_punheard = 1;
    return al_open(!al_use_grid(), (void *)0, 0, (const lib_src_t *)0);
}

/* An album page's label tap (patch/albumpage.c; `over` its window): with our page open (the library's) the single window swaps in place onto the label's albums, the page it showed kept for Back,
 * and is brought over `over`, which closes (the label's page on top; the same label shown already: only `over` closes). With a source's page open (the library's label page cannot share its
 * window) that page lets its state go and closes, and albums_open_label's new page opens over the album page, as when no page is open. 0 once the label is shown, -1 if it could not be (an empty
 * name, no memory), else albums_open_label's. */
int albums_show_label(const char *name, void *over) {
    unsigned n = name ? (unsigned)strlen(name) : 0;
    int hop = 0;
    if (!n) return -1;
    if (al.win && al.src) {
        void *old = al.win;
        al_release(); /* (the window's own destroy, later, finds it is no longer the page's) */
        window_close(old);
    }
    if (!al.win) return albums_open_label(name);
    if (!al.view) return -1;
    if (!lb_same(al.label, name)) {
        char *copy = calloc(n + 1, 1);
        if (!copy) return -1;
        memcpy(copy, name, n + 1);
        al_push();
        al_show((void *)0, copy, (char *)0, 0, 0, 0, 0);
        hop = 1;
    }
    if (over && over != al.win) {
        void *wm = window_manager();
        al.fresh = hop; /* (the restack's foreground, delivered inside the call: the list was just read) */
        if (wm) window_manager_switch_to(wm, over, al.win, 0);
        al.fresh = 0; /* (a restack that brought no foreground leaves the next one to read) */
        window_close(over);
    }
    return 0;
}

/* The Artists page's row `index` of `artists` (patch/artists.c; the caller keeps its list): the same page, in the mode used last, on that artist's
 * albums (scope CLASS_ARTISTS, or CLASS_COMPOSERS for a composer), the name as its title. 0 once the page is up, -1 if it could not open (the caller
 * opens Cover Flow on the artist), -2 if the asset is not ours. */
int albums_open_artist(void *artists, unsigned index, unsigned scope) {
    return al_open_artist(artists && index < deque_size(artists) ? deque_at(artists, index) : (void *)0, scope,
                          (const lib_src_t *)0);
}
