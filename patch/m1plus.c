/* M1+ Music: new pages inside the Shanling M1 Plus UI app (/release/bin/demo).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 * The injection scheme -- a non-PIC payload in an appended PT_LOAD at 0xb00000, checked PIC-prologue
 * jumps, a $gp-restoring trampoline, stock functions reached through absolute-address macros, and
 * libc only through demo's own GOT slots -- follows q2-pod's design (https://github.com/DiamondBond/q2-pod).
 *
 * Exactly one stock function is hooked: the Home screen's icon click dispatcher (0x533b80, unnamed,
 * registered per icon during home_page_init). It runs only when the user taps a Home icon -- never
 * on the boot path, in the main loop or during paint. Any tap that is not the M1+ Music icon (id 99, added to
 * the grid by patch/home.c; Tidal is a normal icon again), or
 * when the kill-switch file exists, or if the page fails to open, continues into stock behaviour
 * through the trampoline.
 *
 * A second hook, home_page_init, does its work in patch/home.c behind a crash marker (the boot
 * guard, docs/architecture.md); m1plus.c only has the two launcher rows and the entry-page open
 * used by the Home timer (the menu's own arrangement, which items show and in which order, is patch/menu.c).
 */
#include "offsets.inc"

/* ACT_* mirror tools/pod_pages.py. */
enum {
    ACT_HOME = 0,
    ACT_PAGE = 1,
    ACT_PLAYER = 2,
    ACT_COVER = 3,
    ACT_SHUFFLE = 4,
    ACT_ARTISTS = 8,
    ACT_GRID = 9,
    ACT_STARTUP = 10,
    ACT_ALBUMS = 11,
    ACT_LANDSCAPE = 12,
    ACT_VOLKEYS = 89,
    ACT_SHOT = 14,
    ACT_REBUILD = 15,
    ACT_SHELF = 16,
    ACT_PLAYLISTS = 17,
    ACT_SONGS = 18,
    ACT_DAILY = 19,
    ACT_REGEN = 20,
    ACT_LIST = 21,
    ACT_IPOD = 22,
    ACT_PODCASTS = 23,
    ACT_CTHEME = 24,
    ACT_SEARCH = 35,
    ACT_KB_EN = 27,
    ACT_KB_ZH = 28,
    ACT_STOCK = 29,
    ACT_THEMESET = 31,
    ACT_INFO = 33,
    ACT_PCSEARCH = 34,
    ACT_PCDIR =
        137, /* Settings > Library > Podcasts > Directory: a value row opening its picker; dimmed and inert while Podcast Discover is off (as Podcast Region) */
    ACT_PCDIRSET = 138, /* the Podcast Directory picker's rows (arg = PCDIR_APPLE or PCDIR_INDEX) */
    ACT_BATTPCT = 36,
    ACT_FOLDERS = 37,
    ACT_VREC = 38,
    ACT_RECSET = 39,
    ACT_VTHEME = 40,
    ACT_VTHSET = 41,
    ACT_CLEARCACHE = 42,
    ACT_CCLIST = 43,
    ACT_CLEARDUR = 44,
    ACT_UPDATE = 45,
    ACT_BG = 46,
    ACT_BGSET = 47,
    ACT_ACCENT = 48,
    ACT_ACCENTSET = 49,
    ACT_RADIO = 50,
    ACT_BOOKS = 144,
    ACT_NETAIR = 166, /* Settings > Network Services: AirPlay, a switch row (patch/netservice.c) */
    ACT_NETDLNA = 167, /* ... DLNA */
    ACT_NETTRANS = 168, /* ... Wi-Fi Transfer, a link row: our page, or a toast without Wi-Fi */
    ACT_SLEEPSET = 170, /* the Sleep Timer page's rows (arg = the row: 0 Off, 1 .. 6 the times; patch/sleeptimer.c) */
    ACT_SLEEPLEFT =
        171, /* the Sleep Timer page's Time Left: an information row in a card shown while a timer runs (patch/sleeptimer.c st_left_text) */
    ACT_SFDEL = 51,
    ACT_SFOLD = 52, /* Settings Files: Unsupported Files, a count (a chevron and the list only when it is not zero) */
    ACT_SFDELALL = 53, /* Settings Files: Delete Unsupported Files, an action row */
    ACT_RESETALL = 54, /* Developer > Tools: Reset All Settings, an action row (a confirm, then setfiles_reset_all) */
    ACT_REGION = 55,
    ACT_REGIONSET = 56,
    ACT_PEQ = 57,
    ACT_AZRAIL = 77, /* Settings > Library > Index Rail: a switch row, on by default (patch/azlist.c azrail_toggle) */
    ACT_AZHEAD =
        78, /* Settings > Library > Section Headers: a switch row, on by default (patch/azlist.c azhead_toggle) */
    ACT_LOCKSET = 88,
    ACT_LOCKON = 79,
    ACT_CHGLIM = 80, /* Settings > Battery: Charge Limit, a value row opening its picker */
    ACT_CHGLIMSET = 81, /* the Charge Limit picker's rows (arg = the limit, 80 .. 100) */
    ACT_IDLE =
        82, /* Settings > Now Playing > Idle Display: a value row (Off, Album Cover, Cassette, Vinyl, Lyrics, VU Meter) opening its picker */
    ACT_IDLESET = 83, /* the picker's rows (arg 0 Off, 1 Album Cover, 2 Cassette, 3 Vinyl, 4 Lyrics, 5 VU Meter) */
    ACT_LOCKWP = 84, /* Settings > Lock Screen > Wallpaper: our picker page (patch/lockscreen.c lkwp_open) */
    ACT_LOCKSTYLE =
        85, /* Settings > Lock Screen > Player Style: a value row (Large Cover / Mini Player) opening its picker */
    ACT_LOCKTIME =
        86, /* Settings > Lock Screen > Show Time: a switch row, stock's own clock switch (patch/lockscreen.c lk_time_toggle) */
    ACT_LOCKINFO =
        87, /* Settings > Lock Screen > Custom Wallpaper: the instructions page (patch/relnotes.c lockinfo_open) */
    ACT_NEXTALBUM = 90, /* Settings > Playback: Continue Playing, a value row opening its picker */
    ACT_NASET = 91, /* the Continue Playing picker's rows (arg = NA_OFF or NA_ALBUMS) */
    ACT_LIGHT = 97, /* Settings > Display: Screen Timeout, a value row opening its picker */
    ACT_LIGHTSET = 98, /* the Screen Timeout picker's rows (arg = stock's backlight time index, 0 .. 4) */
    ACT_LED = 99, /* Settings > Display: LED Light, a value row opening its picker */
    ACT_LEDSET = 100, /* the LED Light picker's rows (arg = stock's lamp mode: 0 off, 1 green, 2 blue) */
    ACT_LEDFOLLOW = 101, /* Settings > Display > LED Light: Follow Screen, a switch row, stock's own switch */
    ACT_KEYLOCK = 102, /* Settings > Buttons & Power: Button Lock, a value row opening its picker */
    ACT_KEYLOCKSET =
        103, /* the Button Lock picker's rows (arg = 0 off, else stock's mode: 1 volume keys, 2 the other keys, 3 both) */
    ACT_TAPWAKE = 104, /* Buttons & Power: Tap to Wake, a switch row, stock's own byte */
    ACT_STANDBY = 105, /* Buttons & Power: Auto-Standby, a switch row, stock's own switch */
    ACT_SHUTDOWN = 106, /* Buttons & Power: Auto-Shutdown, a value row opening its picker */
    ACT_LYRSIZE =
        135, /* Settings > Now Playing > Lyrics Text Size: a value row (Small, Medium, Large) opening its picker */
    ACT_LYRSIZESET = 136, /* the picker's rows (arg 0 Small, 1 Medium, 2 Large) */
    ACT_SHUTDOWNSET =
        107, /* the Auto-Shutdown picker's rows (arg = stock's word: 0 off, 1 .. 4 = 1, 3, 5, 10 minutes) */
    ACT_RGBTHEME = 140, /* the Theme picker's rows (arg = the theme 0 .. 5; patch/tracklamp.c) */
    ACT_ROTATE = 153, /* Settings > Display: Screen Rotation, a switch row (stock's 0 / 180 degrees choices) */
    ACT_CARMODE = 154, /* Settings > Buttons & Power: Car Mode, a switch row, stock's own byte */
    ACT_PLAYMODE = 129, /* Settings > Playback Settings: Play Mode, a value row opening its picker */
    ACT_PLAYMODESET =
        130, /* the Play Mode picker's rows (arg = the mode as shown: 0 List Play, 1 Repeat Track, 2 Shuffle, 3 Repeat All) */
    ACT_GAPLESS = 133, /* Playback Settings: Gapless, a switch row, stock's own switch */
    ACT_MEMPLAY = 134, /* Playback Settings: Memory Playback, a value row opening its picker */
    ACT_MEMPLAYSET = 131, /* the Memory Playback picker's rows (arg = stock's word: 0 off, 1 track, 2 location) */
    ACT_FOLDERSKIP = 132, /* Playback Settings: Folder Skip, a switch row, stock's own switch */
    ACT_GAIN = 114, /* Playback Settings: Gain, a value row opening its picker; dimmed and inert while Line Out is on */
    ACT_GAINSET = 115, /* the Gain picker's rows (arg = stock's mode: 0 low, 1 high) */
    ACT_REPLAYGAIN = 116, /* Playback Settings: ReplayGain, a value row opening its picker */
    ACT_RGSET = 117, /* the ReplayGain picker's rows (arg = stock's word: 0 off, 1 track, 2 album) */
    ACT_FILTERSET =
        118, /* the Digital Filter picker's rows (arg = stock's filter 0 .. 7); the Digital Filter row is a plain link */
    ACT_DSD = 119, /* Playback Settings: DSD Output Mode, a value row opening its picker */
    ACT_DSDSET = 120, /* the DSD Output Mode picker's rows (arg = stock's word: 0 D2P, 1 DOP, 2 Native) */
    ACT_DIGITAL = 121, /* Playback Settings: Digital Output, a switch row, stock's own switch */
    ACT_USBVOL = 122, /* Playback Settings: USB Volume, a value row opening its picker */
    ACT_USBVOLSET = 123, /* the USB Volume picker's rows (arg = stock's word: 0 fixed, 1 variable) */
    ACT_FOLDERCOVER = 124, /* Settings > Library: Folder Album Cover, a switch row, stock's own byte */
    ACT_MAXVOL = 125, /* Playback Settings: Max Volume, a value row opening its slider page */
    ACT_BOOTVOL = 126, /* Playback Settings: Default Volume, a value row opening its page */
    ACT_BALANCE = 127, /* Playback Settings: Channel Balance, a value row opening its slider page */
    ACT_MONO = 145, /* Playback Settings: Mono Audio, a switch row, ours (patch/stereoset.c) */
    ACT_XFEED = 146, /* Playback Settings: Crossfeed, a value row opening its picker */
    ACT_XFEEDSET = 147, /* the Crossfeed picker's rows (arg = the level: 0 off, 1 low, 2 medium, 3 high) */
    ACT_BOOTMEM = 128, /* the Default Volume page: Volume Memory, a switch row, stock's own byte */
    ACT_SUBSONIC = 93, /* the Navidrome root page (tools/pod_pages.py); ids 93 .. 95 are the Navidrome rows */
    ACT_SCROBBLE =
        96, /* Settings > Library > Scrobbling: a switch row, off by default (patch/scrobble.c scrobble_toggle) */
    ACT_LB =
        108, /* Settings > Library > Scrobbling > ListenBrainz: a value row (the account's user name) opening the ListenBrainz page */
    ACT_SCROBUP =
        109, /* Settings > Library > Scrobbling > Upload Scrobbles: an action row (patch/scrobpage.c lb_upload_tap) */
    ACT_LBAUTO =
        112, /* Settings > Library > Scrobbling > Auto Upload: a switch row, off by default (patch/scrobble.c scrobble_auto_toggle) */
    ACT_LF =
        113, /* Settings > Library > Scrobbling > Last.fm: a value row (the account's user name) opening the Last.fm page */
    ACT_SCROBPAGE = 139, /* Settings > Library > Scrobbling: a value row (On or Off) opening the Scrobbling page */
    ACT_ASPAGE = 172, /* Settings > Library > Split Artists: a value row (On or Off) opening the Split Artists page */
    ACT_ASPLIT = 173, /* Split Artists page: the switch, on by default (patch/artsplit.c as_toggle) */
    ACT_ASSEP0 = 174, /* ... and the separator switches, one per M1_SPLIT_* bit (as_sep_toggle) */
    ACT_ASSEP1 = 175,
    ACT_ASSEP2 = 176,
    ACT_ASSEP3 = 177,
    ACT_ASSEP4 = 178,
    ACT_ASSEP5 = 179,
    ACT_ASSEP6 = 180,
    ACT_ASSEP7 = 181,
    ACT_ASSEP8 = 182,
    ACT_ASSEP9 = 183,
    ACT_RGBROW =
        143, /* Settings > Display > LED Light: Theme, a value row shown while Dynamic is chosen, opening the Theme page */
    ACT_LANG = 150, /* Settings > General: Language, a value row (the language's own name) opening its picker */
    ACT_LANGSET = 151, /* the Language picker's rows (arg = stock's language word 0 .. 12; patch/language.c) */
    ACT_DTAUTO = 157, /* Settings > General > Date & Time: Set Automatically, a switch row, stock's own switch */
    ACT_DTZONE =
        158, /* ... Time Zone, a value row opening the zone picker (always live, whatever Set Automatically says) */
    ACT_DTZONESET = 159, /* the zone picker's rows (arg = stock's saved zone index) */
    ACT_DTDATE = 160, /* Date, a value row opening the Date page (dimmed while Set Automatically is on) */
    ACT_DTTIME = 161, /* Time, a value row opening the Time page (dimmed while Set Automatically is on) */
    ACT_DT24 = 162, /* 24-Hour Time, a switch row, stock's own switch */
    ACT_DTFIELD = 163, /* the Date and Time pages' Year, Month, Day, Hour, Minute: value rows opening their picker */
    ACT_DTSET = 164, /* the field pickers' rows (arg = field * 4096 + value) */
    ACT_DTAPPLY = 165, /* Set Date (arg 0) and Set Time (arg 1): stock's set_systime, then back */
    ACT_BTCODECSET =
        184, /* the Bluetooth page's Audio Codec picker's rows (arg = stock's btcoding 0 .. 7; patch/btpage.c) */
    ACT_BATTHIST = 188, /* Battery History page: the switch (patch/batthist.c) */
    ACT_BHPAGE = 190, /* Settings > Battery: Battery History, a value row (On or Off) opening its page */
    ACT_SCHEME = 191, /* Settings > Appearance > Scheme: a value row (the scheme's name) opening its picker */
    ACT_SCHEMESET = 192, /* the Scheme picker's rows (arg = the scheme 0 .. 8) */
    ACT_BATTPCTSET = 193, /* the Battery Percentage picker's rows (arg = BP_OFF, BP_BESIDE or BP_ONLY) */
    ACT_CAST =
        194, /* Settings > Network Services: Play On, a value row (This Player or the renderer) opening its page */
    ACT_CASTSET =
        195, /* the Play On page's card (arg 0 This Player, 1 .. 8 a renderer; patch/castpage.c castpage_tap) */
    ACT_CASTSEARCH = 196 /* the Play On page's Search Again (patch/castpage.c castpage_search) */
};

struct pod_row {
    const char *name; /* row widget name in the asset (pod_row0, pod_row1, ...) */
    int action; /* ACT_* */
    int arg; /* HOME_* id, or a page index */
};

struct pod_page {
    const char *asset; /* window resource name (ui/<asset>.bin) */
    const struct pod_row *rows;
    int count;
    unsigned
        wrap_notes; /* bit n: the page's note pod_note<n>_t is a wrapping (plain) label, Note lines > 1: its wrap is turned on as the page opens */
};

struct pod_stock {
    const char *name; /* a stock page, for navigator_to */
    const char *
        window; /* its window's name (the asset's root), restacked when opened; 0: always opened afresh (Wi-Fi, Bluetooth: init does what a restack would not redo) */
    int value; /* the value the row shows at the right: VK_* (0: none) */
};

/* The values a Settings row shows at the right (tools/pod_pages.py STOCK_VALUES in this order, then the two of ours). */
/* ACT_INFO's arg: where an About row's value comes from (tools/pod_pages.py INFO_*). */
enum {
    INFO_TAG = 0,
    INFO_FW,
    INFO_MODEL,
    INFO_SN,
    INFO_MAC,
    INFO_IP,
    INFO_CAP,
    INFO_FREE,
    INFO_CC, /* the Cache page's seven Covers values start here: homecover_stat(kind - INFO_CC) */
    INFO_SF = INFO_CC + 7, /* the Settings Files page's 55 values: setfiles_stat(kind - INFO_SF) */
    INFO_SFOLD = INFO_SF + 55, /* the Unsupported Files count (setfiles_old_count), above those rows */
    INFO_DUR = INFO_SFOLD + 1, /* the Cache page's Measured Tracks: dur_stat (patch/durations.c) */
    INFO_LBACCT = INFO_DUR + 3, /* the ListenBrainz page's Account row: lb_account_text (patch/scrobpage.c) */
    INFO_LFACCT = INFO_DUR + 4 /* the Last.fm page's: lf_account_text */
};

enum {
    VK_NONE = 0,
    VK_WIFI,
    VK_BLUETOOTH,
    VK_EQ,
    VK_THEME,
    VK_RECORD,
    VK_VTHEME,
    VK_BG,
    VK_ACCENT,
    VK_SCHEME,
    VK_REGION,
    VK_CHGLIM,
    VK_LOCKSTYLE,
    VK_IDLE,
    VK_LYRSIZE,
    VK_NA,
    VK_LIGHT,
    VK_LED,
    VK_KEYLOCK,
    VK_SHUTDOWN,
    VK_LB, /* the Scrobbling page's ListenBrainz row */
    VK_LF, /* ... and its Last.fm row */
    VK_BATTHIST, /* the Battery page's Battery History row: On or Off, as the switch on its page */
    VK_SCROB, /* the Library page's Scrobbling row: On or Off, as the switch on the Scrobbling page */
    VK_PSMODE, /* the Playback Settings value rows, in the order of entries.h PS_CTL_* (value_text asks ps_value_key) */
    VK_PSMEM,
    VK_PSGAIN,
    VK_PSRG,
    VK_PSDSD,
    VK_PSUSB,
    VK_PSMAXVOL,
    VK_PSBOOTVOL,
    VK_PSBAL,
    VK_PCDIR,
    VK_ASPLIT, /* the Library page's Split Artists row: On or Off */
    VK_RGBTHEME, /* the LED Light page's Theme row: the Dynamic lamp's theme's name */
    VK_XFEED, /* the Playback Settings Crossfeed row: Off, Low, Medium or High */
    VK_BATTPCT, /* the Battery page's Battery Percentage row: Off, Beside Icon or Number Only */
    VK_LANG, /* the Language row: the loaded language's own name (stock's key lan_*) */
    VK_DTZONE, /* Date & Time: the zone's label (our table, patch/datetime.c) */
    VK_DTDATE, /* ... the date and the time of day */
    VK_DTTIME,
    VK_DTF0, /* the Date and Time pages' fields, VK_DTF0 + 0 .. 4: Year, Month, Day, Hour, Minute (the date being typed) */
    VK_DTF1,
    VK_DTF2,
    VK_DTF3,
    VK_DTF4,
    VK_CAST /* Network Services' Play On row: This Player, or the renderer being cast to (patch/castpage.c) */
};

/* stock.h (generated by tools/pod.py) supplies the stock-function address macros, the libc GOT
 * stubs and the externs (the trampoline, coverflow_open); pages.h, from the same generator, the
 * stage's POD_PAGES/POD_PAGE_COUNT tables and the constants POD_ENTRY_ID and POD_ENTRY_PAGE. */
#include "stock.h"
#include "pages.h"
#include "covercache.h"
#include "durations.h" /* Clear Track Durations */

/* The stock Home dispatcher reads only the clicked icon's name (widget_t + W_NAME): it atoi()s it
 * to a Home id and opens that destination. A fake icon with a numeric name reuses it to open any
 * stock Home page without touching the real widget tree. */
struct fake_icon {
    char pad[W_NAME];
    const char *name;
};

static const char HOME_NAMES[18][3] = {"0", "1",  "2",  "3",  "4",  "5",  "6",  "7",  "8",
                                       "9", "10", "11", "12", "13", "14", "15", "16", "17"};

#include "home.h"
#include "common.h"
#include "i18n.h"
#include "pcregion.h"
#include "charging.h"
#include "batthist.h"
#include "nextalbum.h"
#include "stereo.h"
#include "albums.h"
#include "artists.h"
#include "entries.h"
#include "lyrics.h"
#include "peqlib.h"
#include "peqpage.h"
#include "playlists.h"
#include "podcasts.h"
#include "radio.h"
#include "search.h"
#include "shot.h"
#include "tenband.h"
#include "tracklamp.h"
#include "scrobble.h"
#include "artsplit.h" /* Split Artists */
#include "scrobpage.h"
static int pod_off(void) { return home_off(); } /* the SD file and the flash one */

static int home_open(int id) {
    struct fake_icon icon;
    int i;
    for (i = 0; i < W_NAME; i++) icon.pad[i] = 0;
    if (id < 0 || id >= HOME_IDS) return -1;
    icon.name = HOME_NAMES[id];
    return stock_home_click_trampoline(&icon, (void *)0);
}

/* A stock Home destination through the dispatcher (the Albums toggle opens the stock list this way). */
int pod_home_open(int id) { return home_open(id); }

static int open_page(int index, int as_home);

/* The Extras page's Settings button: the page a Settings row opens (ACT_PAGE), over the Extras page (patch/home.c knows it for the Shanling Home exit). */
static int on_settings(void *ctx, void *e) {
    (void)ctx;
    (void)e;
    open_page(POD_SETTINGS_PAGE, 0);
    return RET_OK;
}

static int on_menu_fg(void *ctx, void *e) {
    (void)e;
    menu_arrange(ctx, 0);
    return RET_OK;
}

#define POD_SCRIM_COLOR 0x82000000u /* #00000082 (PL_DIM) as value_t's uint32: AWTK's colour, alpha in the top byte */

/* Whether win is still a window of the window manager. Only pointers are compared: a window that closed is never read. */
static int pod_window_open(void *wm, void *win) {
    unsigned i, n;
    for (n = widget_count_children(wm), i = 0; i < n; ++i)
        if (widget_get_child(wm, i) == win) return 1;
    return 0;
}

/* The confirm dialog over the page. The stock dialog's highlighter does not dim the window below on the device, so while the modal
 * dialog is up a full-window scrim (#00000082, our popups' colour) is a view on the top main window: its last child, insensitive, and
 * removed when the call returns (or never touched when that window has closed meanwhile). Pinned stock functions only. The result is
 * the dialog's raw result (CONFIRM_YES for Yes). */
int pod_confirm_dialog(void *info) {
    void *wm = window_manager(), *win = wm ? window_manager_get_top_main_window(wm) : (void *)0, *scrim = (void *)0;
    unsigned v[4], i, n;
    int r;
    if (win) {
        scrim = view_create(win, 0, 0, *(int *)((char *)win + W_W), *(int *)((char *)win + W_H));
        if (scrim) {
            memset(v, 0, sizeof v);
            value_set_uint32(v, POD_SCRIM_COLOR);
            widget_set_style(scrim, "normal:bg_color", v);
            widget_set_sensitive(scrim, 0);
        }
    }
    r = navigator_to_with_context("dialog/confirminfo_dialog", info);
    if (scrim && pod_window_open(wm, win))
        for (n = widget_count_children(win), i = 0; i < n; ++i)
            if (widget_get_child(win, i) == scrim) {
                widget_set_visible(scrim, 0, 0);
                widget_set_sensitive(scrim, 0);
                widget_destroy(scrim);
                break;
            }
    return r;
}

/* Settings > Library > Rebuild Covers: the stock yes/no dialog (dialog/confirminfo_dialog, the one the equaliser
 * reset and the Bluetooth reconnect use) with a wrapped message; the call is modal and returns CONFIRM_YES for Yes.
 * No (or the dialog failing to open) does nothing at all; Yes stays on Settings, writes the request file (REBUILD_FILE) that
 * Home's cover build (patch/homecover.c) acts on, and shows a toast. */
int pod_confirm_code(const char *s) { /* the dialog's raw result; also patch/shot.c: Take / Cancel the screenshot */
    struct {
        int kind, ms;
        char text[MSGINFO_TEXT], text2[MSGINFO_TEXT];
    } info;
    unsigned i;
    memset(&info, 0, sizeof info);
    info.kind = CONFIRM_KIND_WRAP;
    for (i = 0; s[i] && i < sizeof info.text - 1; ++i) info.text[i] = s[i];
    return pod_confirm_dialog(&info);
}

int pod_confirm(const char *s) { return pod_confirm_code(s) == CONFIRM_YES; }

static void rebuild_ask(void) {
    if (!pod_confirm(TR("Rebuild all covers? This may take a few minutes."))) return;
    if (home_write_atomic(REBUILD_FILE, REBUILD_TMP, "1\n") == 0) {
        cc_clear_bad();
        homecover_rebuild_asked();
        pod_toast(TR("Covers will rebuild on Home"));
    } else
        pod_toast(TR("Storage unavailable"));
}

void pod_page_refresh(int index);

/* Settings > Developer > Clear Cover Cache: the same confirm dialog; refused (a toast) while the cover worker is busy. */
__attribute__((noinline)) static void clear_ask(void) {
    if (cc_build_busy()) {
        pod_toast(TR("Covers are being made, try later"));
        return;
    }
    if (pod_confirm(TR("Delete all cached covers? They will be made again on Home.")) && !homecover_clear())
        pod_toast(TR("Covers are being made, try later"));
}

/* Settings > Developer > Clear Track Durations: the confirm dialog, then the table is deleted (Home measures the songs again) and the
 * Cache page's Measured Tracks reads the file again (0 now). */
__attribute__((noinline)) static void durations_clear_ask(void) {
    if (!pod_confirm(TR("Delete all measured track durations? They will be measured again on Home."))) return;
    dur_clear();
    dur_stat_open();
    pod_page_refresh(POD_CACHE_PAGE);
    homecover_stamp_drop(2); /* Home measures them again */
    pod_toast(TR("Track durations cleared"));
}

/* Settings > Developer > Tools > Settings Files: a setting file's row (tappable only while its file is there): the confirm dialog, then the file
 * is deleted and its row reads again (the page is refreshed). Storage that refuses the delete: a toast. */
__attribute__((noinline)) static void setfiles_delete_ask(int idx) {
    if (!pod_confirm(TR("Delete this settings file?"))) return;
    if (setfiles_delete(idx) == 0) {
        pod_page_refresh(POD_FILES_PAGE);
        pod_toast(TR("Settings file deleted"));
    } else
        pod_toast(TR("Storage unavailable"));
}

/* Settings > Developer > Tools > Settings Files > Delete Unsupported Files: nothing to delete is a toast; else a confirm, then every retired file
 * (the old builds' leftovers, setfiles.c) is deleted and the page's count reads again. Storage that keeps one: a toast. */
__attribute__((noinline)) static void unsupported_delete_ask(void) {
    if (setfiles_old_count() == 0) {
        pod_toast(TR("No unsupported files"));
        return;
    }
    if (!pod_confirm(TR("Delete all unsupported files?"))) return;
    if (setfiles_old_delete_all() == 0)
        pod_toast(TR("Unsupported files deleted"));
    else
        pod_toast(TR("Storage unavailable"));
    pod_page_refresh(POD_FILES_PAGE);
}

/* Settings > Developer > Tools > Reset All Settings: the confirm dialog, then every settings file is deleted (patch/setfiles.c). No reboot:
 * the values in memory keep until the device restarts. */
__attribute__((noinline)) static void reset_all_ask(void) {
    if (!pod_confirm(TR("Reset all settings to their defaults?"))) return;
    if (setfiles_reset_all() == 0)
        pod_toast(TR("Settings reset. Restart to apply."));
    else
        pod_toast(TR("Storage unavailable"));
}

static void pick_choose(const struct pod_row *row);

/* The value rows (act: a row showing the value of vk and opening its picker page) and the pickers' check rows (set_act: a row that sets and checks
 * a choice with set, and shows it with get). An action in neither does nothing here. */
static const struct pick_def {
    int act, vk, set_act;
    int (*get)(void);
    int (*set)(int);
} pick_tab[] = {
    {ACT_CTHEME, VK_THEME, ACT_THEMESET, tape_theme, tape_theme_set},
    {ACT_VREC, VK_RECORD, ACT_RECSET, vinyl_record, vinyl_record_set},
    {ACT_VTHEME, VK_VTHEME, ACT_VTHSET, vinyl_theme, vinyl_theme_set},
    {ACT_BG, VK_BG, ACT_BGSET, pal_bg_mode, pal_bg_set},
    {ACT_ACCENT, VK_ACCENT, ACT_ACCENTSET, pal_accent_saved, pal_accent_set},
    {ACT_SCHEME, VK_SCHEME, ACT_SCHEMESET, pal_scheme, pal_scheme_set},
    {ACT_REGION, VK_REGION, ACT_REGIONSET, pcregion_saved, pcregion_set},
    {ACT_PCDIR, VK_PCDIR, ACT_PCDIRSET, pcdir_setting, pcdir_set},
    {ACT_PEQ, VK_EQ, 0, (int (*)(void))0, (int (*)(int))0},
    {ACT_CHGLIM, VK_CHGLIM, ACT_CHGLIMSET, chg_limit, chg_set},
    {ACT_LOCKSTYLE, VK_LOCKSTYLE, ACT_LOCKSET, lk_layout, lk_layout_set},
    {ACT_IDLE, VK_IDLE, ACT_IDLESET, idle_choice, idle_set},
    {ACT_LYRSIZE, VK_LYRSIZE, ACT_LYRSIZESET, ly_size, ly_size_set},
    {ACT_NEXTALBUM, VK_NA, ACT_NASET, na_setting, na_set},
    {ACT_LIGHT, VK_LIGHT, ACT_LIGHTSET, disp_light, disp_light_set},
    {ACT_LED, VK_LED, ACT_LEDSET, tl_led, tl_led_set},
    {ACT_KEYLOCK, VK_KEYLOCK, ACT_KEYLOCKSET, kp_lock, kp_lock_set},
    {ACT_SHUTDOWN, VK_SHUTDOWN, ACT_SHUTDOWNSET, kp_shutdown, kp_shutdown_set},
    {ACT_RGBROW, VK_RGBTHEME, ACT_RGBTHEME, tl_theme,
     tl_theme_set}, /* the LED Light page's Theme row, and its picker's rows */
    {ACT_LB, VK_LB, 0, (int (*)(void))0, (int (*)(int))0},
    {ACT_LF, VK_LF, 0, (int (*)(void))0, (int (*)(int))0},
    {ACT_BHPAGE, VK_BATTHIST, 0, (int (*)(void))0, (int (*)(int))0},
    {ACT_SCROBPAGE, VK_SCROB, 0, (int (*)(void))0, (int (*)(int))0},
    {ACT_ASPAGE, VK_ASPLIT, 0, (int (*)(void))0, (int (*)(int))0},
    {ACT_PLAYMODE, VK_PSMODE, ACT_PLAYMODESET, ps_playmode, ps_playmode_set},
    {ACT_MEMPLAY, VK_PSMEM, ACT_MEMPLAYSET, ps_memplay, ps_memplay_set},
    {ACT_GAIN, VK_PSGAIN, ACT_GAINSET, ps_gain, ps_gain_set},
    {ACT_REPLAYGAIN, VK_PSRG, ACT_RGSET, ps_replaygain, ps_replaygain_set},
    {-1, VK_NONE, ACT_FILTERSET, ps_filter, ps_filter_set}, /* the Digital Filter row is a plain link: no value */
    {ACT_DSD, VK_PSDSD, ACT_DSDSET, ps_dsd, ps_dsd_set},
    {ACT_USBVOL, VK_PSUSB, ACT_USBVOLSET, ps_usbvol, ps_usbvol_set},
    {ACT_MAXVOL, VK_PSMAXVOL, 0, (int (*)(void))0,
     (int (*)(int))0}, /* the loudness rows open their own slider pages: no picker */
    {-1, VK_NONE, ACT_SLEEPSET, st_choice,
     st_set}, /* the Sleep Timer page: a plain page of check rows, opened by the More sheet and the Control Center tile */
    {ACT_BOOTVOL, VK_PSBOOTVOL, 0, (int (*)(void))0, (int (*)(int))0},
    {ACT_BALANCE, VK_PSBAL, 0, (int (*)(void))0, (int (*)(int))0},
    {ACT_XFEED, VK_XFEED, ACT_XFEEDSET, stereo_crossfeed, stereo_crossfeed_set},
    {ACT_BATTPCT, VK_BATTPCT, ACT_BATTPCTSET, battpct_setting, battpct_set}, /* patch/battery.c */
    {ACT_LANG, VK_LANG, ACT_LANGSET, lang_get, lang_set},
    {ACT_DTZONE, VK_DTZONE, ACT_DTZONESET, dt_zone, dt_zone_set}, /* Date & Time (patch/datetime.c) */
    {-1, VK_NONE, ACT_BTCODECSET, bp_codec,
     bp_codec_set}, /* the Bluetooth page's Audio Codec picker: a plain page of check rows, opened by the page's codec row (patch/btpage.c) */
    {ACT_DTDATE, VK_DTDATE, 0, (int (*)(void))0, (int (*)(int))0},
    {ACT_DTTIME, VK_DTTIME, 0, (int (*)(void))0, (int (*)(int))0},
    {ACT_DTFIELD, VK_DTF0, ACT_DTSET, (int (*)(void))0,
     dt_set}, /* (the chosen row and the field's text: pick_chosen, row_value) */
    {ACT_CAST, VK_CAST, 0, (int (*)(void))0, (int (*)(int))0}, /* Play On: its page is no picker (patch/castpage.c) */
};

static const struct pick_def *pick_value_of(int act) {
    unsigned i;
    for (i = 0; i < sizeof pick_tab / sizeof pick_tab[0]; i++)
        if (pick_tab[i].act == act) return &pick_tab[i];
    return (const struct pick_def *)0;
}

static const struct pick_def *pick_set_of(int act) {
    unsigned i;
    for (i = 0; i < sizeof pick_tab / sizeof pick_tab[0]; i++)
        if (pick_tab[i].set && pick_tab[i].set_act == act) return &pick_tab[i];
    return (const struct pick_def *)0;
}

static int is_pick(const struct pod_row *row) { return pick_set_of(row->action) != (const struct pick_def *)0; }

static void *stock_front __attribute__((section(
    ".scratch"))); /* the window an ACT_STOCK row opened; forgotten when a Settings page is back in front (page_refresh) */

static int on_row(void *ctx, void *e) {
    const struct pod_row *row = ctx;
    (void)e;
    if (!row) return RET_OK;
    if (row->action == ACT_HOME)
        home_open(row->arg);
    else if (row->action == ACT_NETTRANS) {
        if (ns_transfer_ok())
            open_page(row->arg, 0); /* Wi-Fi Transfer: the page starts the server (patch/netservice.c) */
    } else if (row->action == ACT_SCROBUP)
        lb_upload_tap(); /* the scrobble log to the services now: a toast, no page */
    else if (row->action == ACT_CASTSET)
        castpage_tap(row->arg); /* Play On: This Player or a renderer (patch/castpage.c) */
    else if (row->action == ACT_CASTSEARCH)
        castpage_search();
    else if (
        row->action ==
        ACT_DTAPPLY) { /* Set Date / Set Time: stock's set_systime, then back to Date & Time, as stock's confirm does */
        if (dt_apply(row->arg) == 0) m1_on_back((void *)0, (void *)0);
    } else if (row->action == ACT_PAGE || pick_value_of(row->action)) /* the value rows open their picker page */
        open_page(row->arg, 0);
    else if (row->action == ACT_PLAYER)
        m1_open_now_playing();
    else if (row->action == ACT_COVER)
        coverflow_open(); /* patch/coverflow.c; its own page */
    else if (row->action == ACT_ARTISTS)
        artists_open(row->arg);
    else if (row->action == ACT_ALBUMS)
        albums_open();
    else if (row->action == ACT_PLAYLISTS)
        playlists_open();
    else if (row->action == ACT_SONGS)
        songs_open();
    else if (row->action == ACT_FOLDERS)
        folders_open(row->arg);
    else if (row->action == ACT_IPOD)
        ipod_open();
    else if (row->action == ACT_PODCASTS)
        podcasts_open();
    else if (row->action == ACT_RADIO)
        radio_open();
    else if (row->action == ACT_BOOKS)
        books_open();
    else if (row->action == ACT_SUBSONIC)
        nd_root_open();
    else if (row->action == ACT_SEARCH) {
        if (search_open() < 0)
            navigator_to_with_context(
                "search_page",
                (const void
                     *)0); /* the stock page where ours will not open, as the Songs page's Search (patch/songs.c) */
    } else if (row->action == ACT_LIST)
        songs_open_list(row->arg);
    else if (row->action == ACT_SHUFFLE)
        shuffle_play(row->arg); /* patch/shuffle.c; plays, no page */
    else if (row->action == ACT_GRID)
        home_to_grid(); /* patch/home.c: the stock grid */
    else if (row->action == ACT_SHOT)
        shot_start(); /* patch/shot.c; a timer, no page */
    else if (row->action == ACT_REBUILD)
        rebuild_ask(); /* a confirm dialog, then a request for Home's cover build */
    else if (row->action == ACT_CCLIST)
        homecover_list_open(
            row->arg -
            INFO_CC); /* the albums with no art / no cache file, a plain list (nothing when the count is 0 or still being made) */
    else if (row->action == ACT_LOCKWP)
        lkwp_open(); /* patch/lockscreen.c: the wallpaper grid, our page (nothing when it will not open) */
    else if (row->action == ACT_LOCKINFO)
        lockinfo_open(); /* patch/relnotes.c: the instructions, a Release Notes page (nothing when it will not open) */
    else if (row->action == ACT_UPDATE)
        update_open(); /* patch/update.c: our page; the check, the download and the hand-over to the firmware's TF card update */
    else if (row->action == ACT_CLEARCACHE)
        clear_ask(); /* a confirm dialog, then the cache files are removed in steps */
    else if (row->action == ACT_CLEARDUR)
        durations_clear_ask(); /* a confirm dialog, then the track durations table is deleted */
    else if (row->action == ACT_SFDEL)
        setfiles_delete_ask(row->arg - INFO_SF); /* Settings Files: a confirm, then that file is deleted */
    else if (row->action == ACT_SFOLD)
        covlist_open(2, (const unsigned short *)0, 0); /* Settings Files: the Unsupported Files list */
    else if (row->action == ACT_SFDELALL)
        unsupported_delete_ask(); /* Settings Files: a confirm, then every retired file is deleted */
    else if (row->action == ACT_RESETALL)
        reset_all_ask(); /* Developer > Tools: a confirm, then every settings file is deleted */
    else if (row->action == ACT_REGEN)
        dailymix_regen(); /* patch/dailymix.c: no page, a toast when asked; the card is made again when the Home menu is back in front */
    else if (row->action == ACT_STOCK) {
        if (row->arg == 0 /* STOCK_WIFI */ && wifipage_open() == 0)
            return RET_OK; /* patch/wifipage.c: our Wi-Fi page; the stock page where it will not open */
        if (row->arg == 1 /* STOCK_BLUETOOTH */ && btpage_open() == 0)
            return RET_OK; /* patch/btpage.c: our Bluetooth page; the stock page where it will not open */
        {
            void *wm = window_manager(), *top = wm ? window_manager_get_top_main_window(wm) : (void *)0;
            if (top && top == stock_front)
                return RET_OK; /* the stock page this row opened is still the front window: a repeated tap opens no second one */
            m1_open_stock(POD_STOCK[row->arg].name,
                          POD_STOCK[row->arg].window); /* stock's navigator_to, or the page's window if in the stack */
            top = wm ? window_manager_get_top_main_window(wm) : (void *)0;
            stock_front = top;
        }
    } else if (is_pick(row))
        pick_choose(ctx); /* a picker row */
    return RET_OK;
}

/* The Settings pages' rows (docs/modules/settings.md): switches, rows with a value at the right, and the pickers' check rows. The pages are generic (tools/pod_ui.py build_cards_page): a row is bound
 * by name (pod_row<i>), its switch image is pod_switch<i>, its value label pod_value<i> (the row's own label pod_label<i>), a picker row's check pod_check<i>. page_refresh sets all of them from
 * the saved or stock state when the page opens and each time it is back in front (a stock page or a picker may have changed what it shows). */
static void *pod_fg[POD_PAGE_COUNT] __attribute__((section(".scratch")));

static void switch_show(void *img, int on) {
    if (img) image_base_set_image(img, on ? "sset_on" : "sset_off");
}

/* Settings > Home Screen > Regenerate Daily Mix: its row and its note are hidden (not visible, not sensitive: the list_view layouter skips them and the rows below close up, though
 * there are none) while no mix can be made (the Daily Mix switch off, or a library under MIX_MIN_LIB songs); the Daily Mix switch updates them in place. The row is a card of its own
 * (a single piece) at the end of the page, so nothing else changes with it. They are the page's last row and fourth note (pod_note3; tools/pod_pages.py HOMESET_PAGE, pinned by test). */
static void *regen_row __attribute__((section(".scratch"))), *regen_note __attribute__((section(".scratch")));
#define KB_EN_DIM 153 /* 60 %: Settings > General > Keyboards > English, always on and not switchable */

/* Settings > Library > Podcasts: the Directory and Podcast Region rows are dimmed and take no tap while Podcast Discover is off (there is then no search to ask and no Discover to show). */
static void *pcdir_row __attribute__((section(".scratch"))), *pcreg_row __attribute__((section(".scratch")));
static void pcdir_show(void) {
    int on = pcsearch_setting();
    if (pcdir_row) widget_set_opacity(pcdir_row, on ? 255 : KB_EN_DIM), widget_set_sensitive(pcdir_row, on);
    if (pcreg_row) widget_set_opacity(pcreg_row, on ? 255 : KB_EN_DIM), widget_set_sensitive(pcreg_row, on);
}

static void regen_show(void) {
    int on = dailymix_can_regen();
    if (regen_row) widget_set_visible(regen_row, on, 0), widget_set_sensitive(regen_row, on);
    if (regen_note)
        widget_set_visible(regen_note, on, 0),
            widget_set_sensitive(regen_note, 0); /* the note is never a touch target */
}

/* The switch rows, the one list of them (tools/pod_pages.py SWITCH_ACTIONS but the Equalizer's, which its own page binds): the action, its state (1 on) and its toggle (the new
 * state, -1: not saved, unchanged). A new switch is one line here. */
#define AS_SEP_FN(k) \
    static int sw_as##k(void) { return as_sep(k); } \
    static int sw_as##k##_t(void) { return as_sep_toggle(k); }
AS_SEP_FN(0)
AS_SEP_FN(1)
AS_SEP_FN(2)
AS_SEP_FN(3)
AS_SEP_FN(4)
AS_SEP_FN(5)
AS_SEP_FN(6)
AS_SEP_FN(7)
AS_SEP_FN(8)
AS_SEP_FN(9)
static int sw_always(void) { return 1; } /* Keyboards > English: always on, and its row takes no tap */

static const struct pod_switch {
    int action;
    int (*state)(void), (*toggle)(void);
} sw_tab[] = {
    {ACT_STARTUP, home_start, home_toggle},
    {ACT_LANDSCAPE, coverflow_landscape, coverflow_landscape_toggle},
    {ACT_SHELF, recent_setting, recent_toggle},
    {ACT_DAILY, dailymix_setting, dailymix_toggle},
    {ACT_KB_EN, sw_always, sw_always},
    {ACT_KB_ZH, kb_zh_setting, kb_zh_toggle},
    {ACT_PCSEARCH, pcsearch_setting, pcsearch_toggle},
    {ACT_BATTHIST, bh_setting, bh_toggle},
    {ACT_AZRAIL, azrail_setting, azrail_toggle},
    {ACT_AZHEAD, azhead_setting, azhead_toggle},
    {ACT_LOCKON, lk_enabled, lk_enabled_toggle},
    {ACT_LOCKTIME, lk_time, lk_time_toggle},
    {ACT_VOLKEYS, coverflow_volkeys, coverflow_volkeys_toggle},
    {ACT_LEDFOLLOW, disp_follow, disp_follow_toggle},
    {ACT_TAPWAKE, kp_tap, kp_tap_toggle},
    {ACT_STANDBY, kp_standby, kp_standby_toggle},
    {ACT_ROTATE, disp_rotate, disp_rotate_toggle},
    {ACT_CARMODE, kp_car, kp_car_toggle},
    {ACT_NETAIR, ns_airplay, ns_airplay_toggle}, /* Network Services (patch/netservice.c) */
    {ACT_NETDLNA, ns_dlna, ns_dlna_toggle},

    {ACT_SCROBBLE, scrobble_setting, scrobble_toggle},
    {ACT_ASPLIT, as_setting, as_toggle},
    {ACT_ASSEP0, sw_as0, sw_as0_t},
    {ACT_ASSEP1, sw_as1, sw_as1_t},
    {ACT_ASSEP2, sw_as2, sw_as2_t},
    {ACT_ASSEP3, sw_as3, sw_as3_t},
    {ACT_ASSEP4, sw_as4, sw_as4_t},
    {ACT_ASSEP5, sw_as5, sw_as5_t},
    {ACT_ASSEP6, sw_as6, sw_as6_t},
    {ACT_ASSEP7, sw_as7, sw_as7_t},
    {ACT_ASSEP8, sw_as8, sw_as8_t},
    {ACT_ASSEP9, sw_as9, sw_as9_t},
    {ACT_LBAUTO, scrobble_auto_setting, scrobble_auto_toggle},
    {ACT_GAPLESS, ps_gapless, ps_gapless_toggle},
    {ACT_FOLDERSKIP, ps_folderskip, ps_folderskip_toggle},
    {ACT_DIGITAL, ps_digital, ps_digital_toggle},
    {ACT_FOLDERCOVER, ps_foldercover, ps_foldercover_toggle},
    {ACT_BOOTMEM, ps_bootmem, ps_bootmem_toggle},
    {ACT_MONO, stereo_mono, stereo_mono_toggle},
    {ACT_DTAUTO, dt_auto, dt_auto_toggle},
    {ACT_DT24, dt_24h, dt_24h_toggle},
};
#define SW_N ((int)(sizeof sw_tab / sizeof *sw_tab))
struct swctx {
    const struct pod_switch *sw;
    void *img;
};
static struct swctx sw_slot[sizeof sw_tab / sizeof *sw_tab] __attribute__((section(".scratch")));

/* The switch of a row's action: its place in sw_tab, -1 for a row that is not a switch. */
static int switch_of(int action) {
    int k;
    for (k = 0; k < SW_N; k++)
        if (sw_tab[k].action == action) return k;
    return -1;
}

void pod_page_refresh(int index);

static int on_switch(void *ctx, void *e) {
    const struct swctx *s = ctx;
    int on;
    (void)e;
    if (!s || !s->sw) return RET_OK;
    on = s->sw->toggle();
    if (on >= 0) switch_show(s->img, on);
    if (s->sw->action == ACT_DAILY) regen_show();
    if (s->sw->action == ACT_PCSEARCH) pcdir_show();
    if (s->sw->action == ACT_BATTHIST)
        pod_page_refresh(POD_BATTHIST_PAGE); /* the charts show and hide with the switch */
    if (s->sw->action == ACT_ASPLIT)
        pod_page_refresh(POD_ASPLIT_PAGE); /* the separators dim and wake with the switch */
    if (s->sw->action == ACT_STANDBY) pod_page_refresh(POD_KEYSPOWER_PAGE); /* turning it on turned Auto-Shutdown off */
    if (s->sw->action == ACT_BOOTMEM) pod_page_refresh(POD_PSBOOTVOL_PAGE); /* the slider's cards follow the switch */
    if (s->sw->action == ACT_DTAUTO || s->sw->action == ACT_DT24)
        pod_page_refresh(
            POD_DATETIME_PAGE); /* Date and Time are dimmed by Set Automatically, Time Zone never; the Time reads in 12 or 24 hours */
    return RET_OK;
}

static void bind_switch(void *win, unsigned i, const struct pod_row *row) {
    char name[24];
    void *r = widget_lookup(win, row->name, 1);
    int k = switch_of(row->action);
    if (k < 0) return;
    snprintf(name, sizeof name, "pod_switch%u", i);
    sw_slot[k].sw = &sw_tab[k];
    sw_slot[k].img = widget_lookup(win, name, 1);
    if (row->action == ACT_KB_EN) { /* English cannot be turned off: on, dimmed, and the row takes no tap */
        if (r) widget_set_opacity(r, KB_EN_DIM), widget_set_sensitive(r, 0);
        return;
    }
    if (r) widget_on(r, EVT_CLICK, on_switch, &sw_slot[k]);
}

/* The values (tr keys of the stock tables where the value is stock's own, so they follow Settings > General > Language): Wi-Fi and Bluetooth On / Off (the flags the status bar reads), the EQ (Off, or the preset's name from stock's own lookup), the album order and the
 * cassette theme (ours). */
static const char *const idle_key[6] = {"Off", "Album Cover", "Cassette", "Vinyl", "Lyrics", "VU Meter"};
static const char *const lyrsize_key[3] = {"Small", "Medium", "Large"};
static const char *const tape_theme_key[4] = {"Normal", "Chrome", "Metal", "Auto"};
static const char *const record_key[VN_RECS] = {"Black", "Cover"};
static const char *const vtheme_key[VN_THEMES] = {"Graphite", "Snow"};
static const char *const accent_key[PAL_ACCENTS] = {
    "Neutral", "Red", "Orange", "Green", "Teal", "Purple", "Champagne"}; /* tools/pod_pages.py ACCENT_VALUES */
static const char *const scheme_key[9] = {"Classic",
                                          "Navy & Coral",
                                          "Teal & Sunflower",
                                          "Federal Blue & Fluoro Orange",
                                          "Green & Bright Red",
                                          "Purple & Yellow",
                                          "Burgundy & Mint",
                                          "Black & Fluoro Pink",
                                          "Greyscale"}; /* tools/pod_pages.py SCHEME_VALUES */

static void value_text(void *label, int kind) {
    char buf[64]; /* a preset name: PEQ_NAME */
    const char *key = "";
    if (kind == VK_WIFI)
        key = *(volatile unsigned char *)WIFI_FLAG ? "On" : "Off";
    else if (kind == VK_BLUETOOTH)
        key = *(volatile unsigned char *)BT_FLAG ? "On" : "Off";
    else if (
        kind ==
        VK_EQ) /* Off, the APO / AutoEQ preset that plays (a file name: no key, shown as it is), or the 10-Band EQ's curve (Flat, Rock, Custom: keys) */
        key = !*(volatile unsigned char *)EQ_FLAG ? "Off" : peq_playing_name(buf, sizeof buf) ? buf : "Off";
    else if (kind == VK_THEME)
        key = tape_theme_key[tape_theme()];
    else if (kind == VK_IDLE)
        key = idle_key[idle_choice()];
    else if (kind == VK_LYRSIZE)
        key = lyrsize_key[ly_size()];
    else if (kind == VK_RECORD)
        key = record_key[vinyl_record()];
    else if (kind == VK_VTHEME)
        key = vtheme_key[vinyl_theme()];
    else if (kind == VK_BG)
        key = pal_bg_mode() == 1 ? "Tinted" : "Black"; /* (Light, 2 and 3, is not in the picker) */
    else if (kind == VK_ACCENT)
        key = accent_key[pal_accent_saved()];
    else if (kind == VK_SCHEME)
        key = scheme_key[pal_scheme() < 9 ? pal_scheme() : 0];
    else if (kind == VK_REGION) { /* the storefront's name (English in every language), or Automatic */
        pcregion_value(buf, sizeof buf);
        widget_set_text_utf8(label, buf);
        return;
    } else if (kind == VK_PCDIR) { /* the two directories are names, the same in every language */
        key = pcdir_setting() == PCDIR_INDEX ? "Podcast Index" : "Apple Podcasts";
    } else if (kind == VK_LOCKSTYLE) {
        key = lk_layout() == 1 ? "Mini Player" : "Large Cover";
    } else if (
        kind ==
        VK_NA) { /* Off, Albums (the picker says Next Albums: the full text does not fit beside the label in English) */
        key = na_setting() == NA_ALBUMS ? "Albums" : "Off";
    } else if (kind == VK_LIGHT) { /* Never, or stock's own plain texts (the same in every language) */
        static const char *const light[] = {"Never", "15s", "30s", "1min", "5min"};
        int v = disp_light();
        if (v) {
            widget_set_text_utf8(label, light[v]);
            return;
        }
        key = light[0];
    } else if (kind == VK_LED) {
        key = tl_led() == 3 ? "Dynamic" : disp_led() == 1 ? "Green" : disp_led() == 2 ? "Blue" : "Off";
    } else if (kind == VK_RGBTHEME) {
        static const char *const theme[] = {"Reference", "Gentle Breathe", "Heartbeat", "Lighthouse", "Candle", "Wave"};
        key = theme[tl_theme()];
    } else if (kind == VK_KEYLOCK) {
        static const char *const lock[] = {"Off", "Volume", "Buttons", "Both"};
        key = lock[kp_lock()];
    } else if (kind == VK_SHUTDOWN) { /* Off, or stock's own plain texts (the same in every language) */
        static const char *const off[] = {"Off", "1min", "3min", "5min", "10min"};
        int v = kp_shutdown();
        if (v) {
            widget_set_text_utf8(label, off[v]);
            return;
        }
        key = off[0];
    } else if (kind == VK_LANG) { /* the language's own name: stock's key, the same text in every table */
        key = lang_key(lang_get());
    } else if (kind == VK_DTZONE) { /* our table's English label of stock's saved zone */
        widget_set_text_utf8(label, tz_label_of((unsigned)dt_zone()));
        return;
    } else if (kind == VK_DTDATE || kind == VK_DTTIME) {
        dt_text(kind == VK_DTTIME, buf, sizeof buf);
        widget_set_text_utf8(label, buf);
        return;
    } else if (kind == VK_CAST) { /* the renderer's name as it gave it, else This Player */
        if (castpage_target()) {
            widget_set_text_utf8(label, castpage_target());
            return;
        }
        key = "This Player";
    } else if (kind >= VK_DTF0 && kind <= VK_DTF4) { /* the date being typed (patch/datetime.c) */
        dt_field_text(kind - VK_DTF0, buf, sizeof buf);
        widget_set_text_utf8(label, buf);
        return;
    } else if (kind == VK_BATTHIST) {
        key = bh_setting() ? "On" : "Off";
    } else if (kind == VK_SCROB) {
        key = scrobble_setting() ? "On" : "Off";
    } else if (kind == VK_ASPLIT) {
        key = as_setting() ? "On" : "Off";
    } else if (kind == VK_LB ||
               kind == VK_LF) { /* a scrobble account (patch/scrobpage.c): already translated, or a user name */
        if (kind == VK_LB)
            lb_row_text(buf, sizeof buf);
        else
            lf_row_text(buf, sizeof buf);
        widget_set_text_utf8(label, buf);
        return;
    } else if (
        kind >= VK_PSMODE &&
        kind <=
            VK_PSBAL) { /* Playback Settings: stock's own state, as its picker names it (the loudness rows: a number) */
        if (ps_value_text(kind - VK_PSMODE, buf, sizeof buf)) {
            widget_set_text_utf8(label, buf);
            return;
        }
        key = ps_value_key(kind - VK_PSMODE);
    } else if (
        kind ==
        VK_XFEED) { /* the level the user chose (the player's own may be off for the output: patch/stereoset.c) */
        static const char *const xfeed[] = {"Off", "Low", "Medium", "High"};
        key = xfeed[stereo_crossfeed()];
    } else if (kind == VK_BATTPCT) {
        static const char *const bpk[] = {"Off", "Beside Icon", "Number Only"};
        key = bpk[battpct_setting()];
    } else if (kind == VK_CHGLIM) { /* "80%" .. "100%" (100: no limit) */
        snprintf(buf, sizeof buf, "%d%%", chg_limit());
        widget_set_text_utf8(label, buf);
        return;
    }
    widget_set_tr_text(label, key);
}

/* The value takes the room its text needs (at most POD_VALUE_MAX), right aligned at the same edge, and the row's label gets the rest. */
static void value_fit(void *win, unsigned i, void *val, int right, int max, int label_x) {
    char name[24];
    const unsigned *text = widget_get_text(val);
    void *lab;
    int vw = text && *text ? m1_text_w(val, text) + 6 : 8;
    if (vw > max) vw = max;
    snprintf(name, sizeof name, "pod_label%u", i);
    lab = widget_lookup(win, name, 1);
    widget_move(val, right - vw, widget_get_prop_int(val, "y", 0));
    widget_resize(val, vw, widget_get_prop_int(val, "h", 0));
    if (lab) widget_resize(lab, right - vw - POD_VALUE_GAP - label_x, widget_get_prop_int(lab, "h", 0));
}

/* The About page's values (docs/modules/settings.md "About"), read the way the stock About page's widget walk does (the callback of systemset_about_page_init, @0x4a1240..0x4a170c): the model and
 * the firmware version are demo's own literals (so the firmware row follows stock), the serial number and the Wi-Fi MAC are the strings product_sncode and wifi_mac, the IP address is
 * networkGetIPAddr while networkGetConnectStatus says connected, and the card's capacity and free space come from getDiskMemoryInfo("/mnt/mmc") once /tmp/mmc_add says a card is in
 * (an empty one reads as stock's 0). Gigabytes with two decimals as stock's "%.2fG", made with integers (no float printf). An empty value reads "-". */
static void disk_gb(float *cap, float *rem) {
    *cap = *rem = 0.0f;
    if (access("/tmp/mmc_add", 4) == 0) getDiskMemoryInfo("/mnt/mmc", cap, rem);
}

static void info_text(void *label, int kind) {
    char buf[64];
    const char *s = buf;
    float cap, rem;
    buf[0] = 0;
    if (kind == INFO_LBACCT || kind == INFO_LFACCT) { /* a scrobble account's user name or state, or nothing (no "-") */
        if (kind == INFO_LBACCT)
            lb_account_text(buf, sizeof buf);
        else
            lf_account_text(buf, sizeof buf);
        widget_set_text_utf8(label, buf);
        return;
    }
    if (kind == INFO_DUR)
        dur_stat(buf, sizeof buf);
    else if (kind == INFO_SFOLD)
        snprintf(buf, sizeof buf, "%d", setfiles_old_count());
    else if (kind >= INFO_SF)
        setfiles_stat(kind - INFO_SF, buf, sizeof buf);
    else if (kind >= INFO_CC)
        homecover_stat(kind - INFO_CC, buf, sizeof buf);
    else if (kind == INFO_TAG)
        s = M1PLUS_TAG;
    else if (kind == INFO_FW)
        s = (const char *)ABOUT_FW;
    else if (kind == INFO_MODEL)
        s = (const char *)ABOUT_MODEL;
    else if (kind == INFO_SN)
        s = (const char *)PRODUCT_SN;
    else if (kind == INFO_MAC)
        s = (const char *)WIFI_MAC;
    else if (kind == INFO_IP) {
        memset(buf, 0, sizeof buf);
        if (networkGetConnectStatus() > 0) networkGetIPAddr(0, buf);
    } else if (kind == INFO_CAP || kind == INFO_FREE) {
        int g;
        disk_gb(&cap, &rem);
        g = (int)((kind == INFO_CAP ? cap : rem) * 100.0f + 0.5f);
        snprintf(buf, sizeof buf, "%d.%02d GB", g / 100, g % 100);
    }
    widget_set_text_utf8(label, s[0] ? s : "-");
}

static int row_value(const struct pod_row *row) {
    const struct pick_def *d;
    if (row->action == ACT_STOCK) return POD_STOCK[row->arg].value;
    if (row->action == ACT_DTFIELD)
        return VK_DTF0 +
               (row->arg -
                POD_DTYEAR_PAGE); /* the field is the picker page's place (tools/pod_pages.py DTFIELD_PAGES) */
    d = pick_value_of(row->action);
    return d ? d->vk : VK_NONE;
}

/* The chosen picker row: the one whose argument is the setting's saved value. */
static int pick_chosen(const struct pod_row *row) {
    const struct pick_def *d = pick_set_of(row->action);
    if (row->action == ACT_DTSET) return dt_chosen(row->arg);
    return d && row->arg == d->get();
}

/* LED Light > Theme: the note above the cards describes the chosen theme's colours (the page starts with the first; tools/pod_pages.py RGB_NOTES). */
static void rgb_note(void *win) {
    static const char *const note[] = {"Red to blue to green as the sample rate rises",
                                       "Red to blue to green as the sample rate rises",
                                       "Rose to lavender to lime as the sample rate rises",
                                       "Red to blue to green as the sample rate rises",
                                       "Warm amber, the same for every file",
                                       "All colors in turn, the same for every file"};
    void *w = widget_lookup(win, "pod_note0_t", 1);
    if (w) widget_set_tr_text(w, note[tl_theme()]);
}

static void page_refresh(void *win, const struct pod_page *page) {
    char name[24];
    int i;
    stock_front = (void *)0;
    if (page == &POD_PAGES[POD_DISPLAY_PAGE]) disp_refresh(win); /* the slider follows the pull-down's */
    if (page == &POD_PAGES[POD_RGB_THEME_PAGE]) rgb_note(win);
    if (page == &POD_PAGES[POD_BATTHIST_PAGE])
        bhpage_show(win); /* Battery History's charts: shown while the switch is on */
    if (page == &POD_PAGES[POD_SCROBBLING_PAGE]) lb_note(win); /* the note under Upload Scrobbles: the last upload */
    if (page == &POD_PAGES[POD_PSMAXVOL_PAGE])
        ps_vol_refresh(win, PS_VOL_MAX); /* stock's refresh: the label and the slider from the word */
    if (page == &POD_PAGES[POD_PSBOOTVOL_PAGE])
        ps_vol_refresh(win, PS_VOL_BOOT); /* ... and the cards dimmed under Volume Memory */
    if (page == &POD_PAGES[POD_PSBAL_PAGE]) ps_vol_refresh(win, PS_VOL_BAL);
    if (page == &POD_PAGES[POD_CAST_PAGE]) castpage_show(win); /* Play On's rows and status (patch/castpage.c) */
    for (i = 0; i < page->count; i++) {
        const struct pod_row *row = &page->rows[i];
        void *w;
        int kind = row_value(row);
        if (row->action == ACT_PCDIR)
            pcdir_show(); /* Podcast Discover's state, each time the Podcasts page is back in front */
        if (row->action >= ACT_ASSEP0 &&
            row->action <=
                ACT_ASSEP9) { /* Split Artists: the separators are dimmed and inert while the switch is off */
            void *item = widget_lookup(win, row->name, 1);
            int on = as_setting();
            if (item) widget_set_opacity(item, on ? 255 : KB_EN_DIM), widget_set_sensitive(item, on);
        }
        if (row->action ==
            ACT_GAIN) { /* stock greys the Gain row and ignores its click while Line Out is on (the Line Out byte) */
            void *item = widget_lookup(win, row->name, 1);
            int off = ps_gain_locked();
            if (item) widget_set_opacity(item, off ? KB_EN_DIM : 255), widget_set_sensitive(item, !off);
        }
        if (row->action ==
            ACT_RGBROW) { /* LED Light > Theme: its own card, there only while Dynamic is the chosen lamp (hidden rows close up, as Regenerate Daily Mix) */
            void *item = widget_lookup(win, row->name, 1);
            int on = tl_led() == 3;
            if (item) widget_set_visible(item, on, 0), widget_set_sensitive(item, on);
        }
        if (row->action == ACT_BG ||
            row->action ==
                ACT_ACCENT) { /* a scheme chooses the colours itself: Background and Accent are there only under Classic */
            void *item = widget_lookup(win, row->name, 1);
            int on = pal_scheme() == 0;
            if (item) widget_set_visible(item, on, 0), widget_set_sensitive(item, on);
        }
        if (row->action == ACT_DTDATE || row->action == ACT_DTTIME) {
            /* stock disables its Manual (date and time) row while Set Automatically is on: Date and Time are dimmed and take no tap then
               (Time Zone is always live: stock's zone list is only a layout choice, its click handler tests nothing) */
            void *item = widget_lookup(win, row->name, 1);
            int on = !dt_auto();
            if (item) widget_set_opacity(item, on ? 255 : KB_EN_DIM), widget_set_sensitive(item, on);
        }
        if (row->action == ACT_SLEEPLEFT) { /* Sleep Timer > Time Left: its own card, there only while a timer runs */
            void *item = widget_lookup(win, row->name, 1);
            char left[16];
            int on = st_left_text(left, sizeof left);
            snprintf(name, sizeof name, "pod_value%d", i);
            w = widget_lookup(win, name, 1);
            if (item) widget_set_visible(item, on, 0), widget_set_sensitive(item, 0);
            if (w && on)
                widget_set_text_utf8(w, left),
                    value_fit(win, (unsigned)i, w, POD_INFO_RIGHT, POD_INFO_MAX, POD_INFO_LABEL_X);
        } else if (switch_of(row->action) >= 0) {
            snprintf(name, sizeof name, "pod_switch%d", i);
            switch_show(widget_lookup(win, name, 1), sw_tab[switch_of(row->action)].state());
        } else if (row->action == ACT_CCLIST || row->action == ACT_SFOLD) {
            /* Cache's No art / Missing, and Unsupported Files: a value; the chevron and the tap only while there is a list to open */
            int on = row->action == ACT_SFOLD ? setfiles_old_count() > 0 : homecover_tappable(row->arg - INFO_CC);
            void *item = widget_lookup(win, row->name, 1),
                 *chev = item ? widget_lookup(item, "pod_chevron", 1) : (void *)0;
            snprintf(name, sizeof name, "pod_value%d", i);
            w = widget_lookup(win, name, 1);
            if (chev) widget_set_visible(chev, on, 0);
            if (item) widget_set_sensitive(item, on);
            if (w) {
                info_text(w, row->arg);
                if (on)
                    value_fit(win, (unsigned)i, w, POD_VALUE_RIGHT, POD_VALUE_MAX, POD_INFO_LABEL_X);
                else
                    value_fit(win, (unsigned)i, w, POD_INFO_RIGHT, POD_INFO_MAX, POD_INFO_LABEL_X);
            }
        } else if (row->action == ACT_INFO || row->action == ACT_SFDEL) {
            snprintf(name, sizeof name, "pod_value%d", i);
            w = widget_lookup(win, name, 1);
            if (w)
                info_text(w, row->arg), value_fit(win, (unsigned)i, w, POD_INFO_RIGHT, POD_INFO_MAX, POD_INFO_LABEL_X);
            if (row->action == ACT_SFDEL) { /* a setting file's row takes the tap only while its file is there */
                void *item = widget_lookup(win, row->name, 1);
                if (item) widget_set_sensitive(item, setfiles_present(row->arg - INFO_SF));
            }
        } else if (kind) {
            snprintf(name, sizeof name, "pod_value%d", i);
            w = widget_lookup(win, name, 1);
            if (w)
                value_text(w, kind),
                    value_fit(
                        win, (unsigned)i, w, POD_VALUE_RIGHT, POD_VALUE_MAX,
                        (row->action == ACT_REGION || row->action == ACT_PCDIR || row->action == ACT_RGBROW)
                            ? POD_INFO_LABEL_X
                            : POD_LABEL_X); /* (the Podcast Region, Podcast Directory and LED Light Theme rows have no glyph) */
        } else if (is_pick(row)) {
            snprintf(name, sizeof name, "pod_check%d", i);
            w = widget_lookup(win, name, 1);
            if (w) widget_set_visible(w, pick_chosen(row), 0);
            if (row->action == ACT_REGIONSET && row->arg == 0) { /* Automatic names the storefront it gives */
                char label[64];
                snprintf(name, sizeof name, "pod_label%d", i);
                w = widget_lookup(win, name, 1);
                pcregion_auto_label(label, sizeof label);
                if (w) widget_set_text_utf8(w, label);
            }
        }
    }
}

/* A page whose values changed on their own (the Cache page's counts and status): read them again. */
void pod_page_refresh(int index) {
    if (index >= 0 && index < POD_PAGE_COUNT && pod_fg[index]) page_refresh(pod_fg[index], &POD_PAGES[index]);
}

/* The Scrobbling page and the two account pages read the accounts' rows again (patch/scrobpage.c: the file changed, or a check ended). */
void pod_lb_refresh(void) {
    pod_page_refresh(POD_SCROBBLING_PAGE);
    pod_page_refresh(POD_LB_PAGE);
    pod_page_refresh(POD_LF_PAGE);
}

/* A picker row (Cassette Theme, Record, Background, Accent): choose it (saved first: a failed save leaves the old choice and its check), then the checks follow. */
static void pick_choose(const struct pod_row *row) {
    void *win = (void *)0;
    int i;
    for (i = 0; i < POD_PAGE_COUNT; i++)
        if (POD_PAGES[i].rows && row >= POD_PAGES[i].rows && row < POD_PAGES[i].rows + POD_PAGES[i].count) {
            const struct pick_def *d = pick_set_of(row->action);
            if (d && d->set(row->arg) >= 0) {
                win = pod_fg[i];
                if (win) page_refresh(win, &POD_PAGES[i]);
            }
            return;
        }
}

/* Each of our pages with rows to refresh keeps its window here (the page is open once: a settings page opens over its parent, never twice), for the window's
 * foreground event and for pick_choose. */
static int on_page_fg(void *ctx, void *e) {
    long i = (long)ctx;
    (void)e;
    if (pod_fg[i]) page_refresh(pod_fg[i], &POD_PAGES[i]);
    if (i == POD_SCROBBLING_PAGE || i == POD_LB_PAGE || i == POD_LF_PAGE)
        lb_on_front(); /* the scrobble.ini watch (patch/scrobpage.c) */
    if (i == POD_SLEEPTIMER_PAGE) st_front(); /* the page's refresh timer runs again (patch/sleeptimer.c) */
    if (i == POD_CAST_PAGE) castpage_front(); /* the timer, and the search leaving cancelled (patch/castpage.c) */
    if (i == POD_WIFITRANSFER_PAGE)
        wt_front(); /* the file server again after the player was in front (patch/netservice.c) */
    return RET_OK;
}

static int on_page_gone(void *ctx, void *e) {
    long i = (long)ctx;
    int k;
    (void)e;
    pod_fg[i] = (void *)0;
    if (i == POD_SLEEPTIMER_PAGE) st_gone(); /* its refresh timer goes with the window */
    if (i == POD_CAST_PAGE) castpage_gone(); /* the search and the timer go with the window */
    for (k = 0; k < POD_PAGES[i].count; k++)
        if (POD_PAGES[i].rows[k].action == ACT_PCDIR)
            pcdir_row = pcreg_row = (void *)0; /* the Podcasts page: its rows go with the window */
    return RET_OK;
}

/* Open POD_PAGES[index]; 0 once its window is up, -1 if AWTK could not open the asset. as_home: the entry
 * page as the Home instance (no navbar); 0 gives the normal instance with Back. */
static int open_page(int index, int as_home) {
    const struct pod_page *page;
    void *win;
    int i, refresh = 0, pcrows = 0;
    if (index < 0 || index >= POD_PAGE_COUNT) return -1;
    page = &POD_PAGES[index];
    win = window_open(page->asset);
    if (!win) return -1;
    for (i = 0; i < page->count; i++)
        if (page->rows[i].action == ACT_PCDIR)
            pcdir_row = pcreg_row = (void *)0; /* the rows of its last window are gone */
    if (index == POD_FILES_PAGE) setfiles_open(); /* the files, read once as the page opens */
    if (index == POD_DTDATE_PAGE || index == POD_DTTIME_PAGE)
        dt_edit_start(); /* the date being typed starts from the clock */
    for (i = 0; i < 32; i++)
        if (page->wrap_notes >> i & 1) { /* a note of more than one line is a plain label: its wrap is on at run time */
            char nm[16];
            void *note;
            snprintf(nm, sizeof nm, "pod_note%d_t", i);
            note = widget_lookup(win, nm, 1);
            if (note) { /* break at spaces, as the lyrics lines (a character break cut a word in two) */
                label_set_line_wrap(note, 1);
                widget_set_prop_bool(note, "word_wrap", 1);
            }
        }
    if (index == POD_CACHE_PAGE) dur_stat_open(); /* the track table's header, read once as the page opens */
    if (index !=
        POD_PEQBAND_PAGE) { /* the band page asks about unsaved changes first: it binds both itself (patch/peqband.c) */
        m1_bind(win, "btn_return", m1_on_back, (void *)0);
        m1_bind(win, "btn_backtoplayer", m1_on_player, (void *)0);
    }
    for (i = 0; i < page->count; i++) {
        const struct pod_row *row = &page->rows[i];
        if (switch_of(row->action) >= 0)
            bind_switch(win, i, row), refresh = 1;
        else {
            if (row->action != ACT_INFO && row->action != ACT_SLEEPLEFT)
                m1_bind(win, row->name, on_row, row); /* an information row takes no tap */
            if (row->action == ACT_INFO || row->action == ACT_SLEEPLEFT || row->action == ACT_SFDEL ||
                row->action == ACT_CCLIST || row->action == ACT_SFOLD || row_value(row) || is_pick(row))
                refresh = 1;
        }
        if (row->action == ACT_PCDIR) pcdir_row = widget_lookup(win, row->name, 1), pcrows = 1;
        if (row->action == ACT_REGION) pcreg_row = widget_lookup(win, row->name, 1), pcrows = 1;
        if (row->action == ACT_REGEN) {
            regen_row = widget_lookup(win, row->name, 1);
            regen_note = widget_lookup(win, "pod_note3", 1);
            regen_show();
        }
    }
    if (pcrows) pcdir_show(); /* once both rows are this window's: never through a row of the page's last window */
    if (index >= POD_PSMAXVOL_PAGE && index <= POD_PSBAL_PAGE)
        refresh = 1; /* the loudness pages follow stock's words when they are back in front */
    if (index == POD_SCROBBLING_PAGE || index == POD_LB_PAGE || index == POD_LF_PAGE)
        refresh = 1; /* back in front: the page's rows and the scrobble.ini watch (on_page_fg) */
    if (index == POD_WIFITRANSFER_PAGE)
        refresh =
            1; /* back in front: the address and the file server again (on_page_fg, patch/netservice.c wt_front) */
    if (index == POD_CAST_PAGE)
        castpage_opened(win, index),
            refresh = 1; /* the search and the timer, before the first refresh shows them (patch/castpage.c) */
    if (refresh) { /* the state the page shows, now and each time it is back in front */
        pod_fg[index] = win;
        page_refresh(win, page);
        widget_on(win, EVT_WINDOW_TO_FG, on_page_fg, (void *)(long)index);
        widget_on(win, EVT_DESTROY, on_page_gone, (void *)(long)index);
    }
    if (index == POD_WIFITRANSFER_PAGE)
        wt_opened(win); /* stock's page init: the player stops, the file server starts (patch/netservice.c) */
    if (index == POD_SLEEPTIMER_PAGE && refresh)
        st_opened(win, index); /* Time Left follows the countdown while the page is in front (patch/sleeptimer.c) */
    if (index == POD_CACHE_PAGE)
        homecover_cache_open(win, index); /* counts the cache folder in steps while the page is open */
    if (index == POD_MENU_PAGE) {
        menu_arrange(win, 0);
        widget_on(win, EVT_WINDOW_TO_FG, on_menu_fg, win); /* back in front after the Main Menu page: arrange again */
    } else if (index == POD_EXTRAS_PAGE) {
        menu_arrange(win, 1);
        home_extras_opened(win);
        m1_bind(win, "btn_settings", on_settings,
                (void *)0); /* the navbar's Settings button (a missing one: stock-safe, nothing happens) */
    } else if (index == POD_MENUCFG_PAGE)
        menu_custom_opened(win);
    else if (index == POD_PULLDOWN_PAGE)
        pulldown_page_opened(win);
    else if (index == POD_EXTRASCFG_PAGE)
        menu_extras_opened(win);
    else if (index == POD_PEQ_PAGE)
        peq_opened(win);
    else if (index == POD_PEQP_PAGE)
        peqpage_opened(win);
    else if (index == POD_PEQLIB_PAGE)
        peqlib_opened(win);
    else if (index == POD_TENBAND_PAGE)
        tenband_opened(win);
    else if (index == POD_TENCURVE_PAGE)
        tencurve_opened(win);
    else if (index == POD_TENPREAMP_PAGE)
        tenpreamp_opened(win);
    else if (index == POD_PEQBAND_PAGE)
        peqband_opened(win);
    else if (index == POD_DISPLAY_PAGE)
        disp_opened(win); /* the brightness card: stock's slider handlers */
    else if (index == POD_SCROBBLING_PAGE || index == POD_LB_PAGE || index == POD_LF_PAGE)
        lb_opened(
            win,
            index == POD_LB_PAGE ? 1
            : index == POD_LF_PAGE
                ? 2
                : 0); /* the card's scrobble.ini read again, and the upload's or a check's result while the page is up */
    else if (index == POD_PSMAXVOL_PAGE)
        ps_vol_opened(win, PS_VOL_MAX); /* stock's own slider and button handlers, bound to our widgets */
    else if (index == POD_PSBOOTVOL_PAGE)
        ps_vol_opened(win, PS_VOL_BOOT);
    else if (index == POD_PSBAL_PAGE)
        ps_vol_opened(win, PS_VOL_BAL);
    { /* the Settings page is the way out to the grid; the menu may be the Home instance (no navbar) */
        int entry = as_home && index == POD_ENTRY_PAGE;
        if (index == POD_SETTINGS_PAGE || entry) home_menu_opened(win, index == POD_SETTINGS_PAGE, entry);
    }
    return 0;
}

int m1plus_open_entry(void) { return open_page(POD_ENTRY_PAGE, 1); }

/* The Lock Screen page, for stock's Display page Lock Screen row (patch/lockscreen.c lk_redirect): the normal instance, with Back. */
int pod_open_lock(void) { return open_page(POD_LOCK_PAGE, 0); }

/* The preset page, for the Presets page's rows (patch/peqpage.c): the normal instance, with Back. */
int pod_open_peqpage(void) { return open_page(POD_PEQP_PAGE, 0); }

/* The Playback Settings page, for the pull-down's Playback tile (patch/pulldown.c): the normal instance, with Back. */
int pod_open_playset(void) { return open_page(POD_PLAYSET_PAGE, 0); }

/* The Settings root page, for the pull-down's Settings tile (patch/pulldown.c): the normal instance, with Back. */
int pod_open_settings(void) { return open_page(POD_SETTINGS_PAGE, 0); }

/* The Equalizer page, for the All Playback Settings Equalizer row (patch/peq_ui.c peq_open): the normal instance, with Back. */
int pod_open_peq(void) { return open_page(POD_PEQ_PAGE, 0); }

/* The Sleep Timer page, for Now Playing's More sheet row and the pull-down's Sleep Timer tile (patch/playmore.c, patch/pulldown.c): the normal instance, with Back. */
int pod_open_sleeptimer(void) { return open_page(POD_SLEEPTIMER_PAGE, 0); }

/* The Audio Codec picker, for the Bluetooth page's codec row (patch/btpage.c): the normal instance, with Back. */
int pod_open_btcodec(void) { return open_page(POD_BTCODEC_PAGE, 0); }

/* The 10-Band editor and its Curve and Preamp pages (patch/tenband.c): the normal instance, with Back. */
int pod_open_tenband(void) { return open_page(POD_TENBAND_PAGE, 0); }
int pod_open_tencurve(void) { return open_page(POD_TENCURVE_PAGE, 0); }
int pod_open_tenpreamp(void) { return open_page(POD_TENPREAMP_PAGE, 0); }

/* The band page of a preset (patch/peqband.c): the normal instance, with Back. */
int pod_open_peqband(void) { return open_page(POD_PEQBAND_PAGE, 0); }

/* The Presets page, for the Equalizer page's Presets card (patch/peqlib.c): the normal instance, with Back. */
int pod_open_peqlib(void) { return open_page(POD_PEQLIB_PAGE, 0); }

/* Recovery: while the boot guard's bad note exists the grid has no M1+ Music icon (it is boot-created), so the
 * Tidal icon (id 1) opens the menu (normal instance, with Back) to reach Settings > Developer > Boot to M1+ Music (Settings is
 * a menu item that can be hidden from the default list, but the menu then still shows Extras, whose navbar has the Settings button). */
#define TIDAL_ID 1
static int recovery_tap(int id) { return id == TIDAL_ID && access(BAD_NOTE, F_OK) == 0; }

/* Installed over the stock Home icon click dispatcher's PIC prologue (tools/pod.py). */
int m1plus_home_click(void *icon, void *e) {
    const char *name = icon ? *(const char **)((char *)icon + W_NAME) : (const char *)0;
    int id = (name && name[0]) ? atoi(name) : -1;
    if (id == POD_ENTRY_ID && !pod_off()) {
        int restored = home_restore(); /* after "Shanling Home": this tap makes M1+ Music Home again */
        if (open_page(POD_ENTRY_PAGE, 1) == 0) return RET_OK;
        home_restore_failed(restored);
    } else if (recovery_tap(id) && !pod_off()) {
        if (open_page(POD_ENTRY_PAGE, 0) == 0) return RET_OK;
    }
    return stock_home_click_trampoline(icon, e);
}
