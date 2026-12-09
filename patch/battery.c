/* M1+ Music Battery Percentage: the fuel gauge's exact charge, as a number beside the battery outline or alone in its place (docs/modules/battery.md "The percentage", "Number Only").
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * Stock never reads the AXP2101 gauge: get_battery_capacity (0x4e6dd8) buckets the battery voltage into 0/20/40/60/80/100 (another table, and a +10 animation, while
 * charging) and leaves the result in the global power_capacity (0xa059ec), which show_sysbar_face (0x544b48, the status bar's 1 s timer) and the pull-down's face read
 * for the fill; the return value is dropped there. The one hook is the call-site word `jalr get_battery_capacity` at 0x5450f8 in show_sysbar_face, now `jal bp_capacity`.
 * bp_capacity runs stock's function first, and then, only while Settings > Battery > Percentage is not Off and the kill switch /mnt/mmc/m1plus-off is absent and
 * /sys/class/power_supply/battery/capacity reads a plain integer 0..100, stores that percentage in power_capacity (so the fill, the charging picture's fill and the
 * pull-down's bar use the real level, charging included) and shows "N%" in the label pod_pct that sits left of the outline (its twin pod_pct_dd in the pull-down's bar).
 * At BP_LOW (5) percent or less on battery (and when stock's own bucket is 0) the stored value is 0, which is how stock's own test shows the red bar_lowpower (battery.md "BP_LOW").
 * The lock screen (screensaver_page) draws its gauge from the same power_capacity; its label pod_pct_lk is set by the same tick and, at once, by bp_lock at the page's init. The pull-down's label pod_pct_dd is set at once the same way, by bp_pulldown at its init.
 * In every other case the stock value stays and the labels are hidden (visible and sensitive off). With Beside Icon the icon pictures stay stock's (charging, low).
 * Number Only (BP_ONLY) hides the outline and fill (visible and sensitive off), moves the number BP_ICONLESS_DX px right to end where the outline did, and shows charging (green)
 * and low (red) by the number's text_color style, from stock's own picture tests (bp_tone); any other case restores stock's look. Widgets change only when the look does (bp_look).
 * The same tick hides stock's clock bar_dclock (visible and sensitive off) while the wall clock is outside 2022 .. 2050 (stock's Set Date range: the time was never set),
 * shows it again once it is set, and then never checks again (battery.md "The clock"); the pull-down's copy is hidden at its init (bp_pulldown). The kill switch: stock's clock.
 * The same tick then runs the Charge Limit's check (patch/charging.c chg_tick: the kill switch and, when it was read here, the gauge).
 * Two more hooks, the call-site words `jalr toolSetBackLight` at 0x4e71cc (on) and 0x4e71fc (off) in screen_action (0x4e71a4), now `jal bp_light_on` / `jal bp_light_off`, repaint the
 * status bar when the screen wakes (battery.md "The wake repaint"): cost on a wake only (one access, ~34 ms), none while the screen stays lit.
 *
 * The right icon group lays its visible children out right-aligned, so the label (the group's last child but the Screenshot camera, hidden in the asset) makes the icons
 * to its left move aside by its width; the width follows the text (BP_W2 .. BP_W4, measured at build time), and a change of it asks the group to lay out again.
 *
 * Cost: one access (the kill switch), and, with the setting on, one open / read / close of a 4 byte file and a lookup in the small status bar tree per second; the setting
 * is cached (read at the first tick, kept by the Settings picker). Number Only adds a few compares per surface while its look is unchanged. Not on the boot path (tools/reach.py), but the first call comes with the status bar window at UI start, so with the setting off (the default) it adds only stock's own call, the access and the cached flag.
 */
#include "offsets.inc"
#include "stock.h"
#include "home.h"
#include "battery.h"
#include "charging.h"
#include "batthist.h"
#include "scrobble.h"
#include "palette.h"

/* The three surfaces showing the number: the status bar, the pull-down's bar, the lock screen. */
enum { BS_BAR, BS_DD, BS_LK, BS_COUNT };

static struct {
    int state; /* the setting: 0 not read yet, else BP_OFF / BP_BESIDE / BP_ONLY + 1 */
    int shown; /* a label (or Number Only's look) may be showing: the hide path has work to do */
    int dark; /* the backlight went off (bp_light_off) and has not come on since: the wake repaint is due */
    int stored; /* a tick has stored the gauge's reading in power_capacity: until then its 0 is not a reading (bp_tone: not low) */
    struct {
        void *lab; /* the label the look below was applied to (another label: its page is new, stock's look) */
        int only; /* the outline and fill hidden and the number moved */
        unsigned color; /* the number's colour as set, 0 = the asset's */
    } s[BS_COUNT];
    int clk; /* the status bar clock: 0 not checked, 1 hidden (the time not set), 2 the time is set (never checked again) */
} bp __attribute__((section(".scratch")));

static int bp_read_setting(void) {
    int c = set_read(BP_FILE, 0);
    return c == '1' ? BP_BESIDE : c == '2' ? BP_ONLY : BP_OFF;
}

static int bp_mode(void) {
    if (bp.state == 0) bp.state = bp_read_setting() + 1;
    return bp.state - 1;
}

/* Settings > Battery > Battery Percentage: BP_OFF (the default), BP_BESIDE or BP_ONLY (the picker's rows, patch/m1plus.c). */
int battpct_setting(void) { return bp_read_setting(); }

int battpct_set(int mode) {
    if (home_set_digit(BP_FILE, BP_TMP, mode, BP_ONLY) < 0) return -1;
    bp.state = mode + 1;
    return mode;
}

/* The gauge as a plain integer 0..100 (digits, then the end or a newline): the value, else -1. Also the Charge Limit's input (patch/charging.c). */
int battery_gauge(void) {
    char b[8];
    int fd = open(BP_GAUGE, O_RDONLY, 0), n, i = 0, v = 0;
    if (fd < 0) return -1;
    n = read(fd, b, sizeof b - 1);
    close(fd);
    if (n < 1) return -1;
    b[n] = 0;
    while (i < n && b[i] >= '0' && b[i] <= '9' && i < 4) v = v * 10 + (b[i++] - '0');
    if (i == 0 || i > 3 || v > 100) return -1;
    if (i < n && b[i] == '\n') i++;
    return i == n ? v : -1;
}

/* Show the percentage in the label w (the number as its text, its width fitted), or hide it for pct < 0. */
static void bp_label(void *w, int pct, int fit) {
    char t[5];
    int n = 0;
    if (!w) return;
    if (pct < 0) {
        widget_set_visible(w, 0, 0);
        widget_set_sensitive(w, 0);
        return;
    }
    if (pct >= 100)
        t[n++] = '1', t[n++] = '0', t[n++] = '0';
    else {
        if (pct >= 10) t[n++] = (char)('0' + pct / 10);
        t[n++] = (char)('0' + pct % 10);
    }
    t[n++] = '%';
    t[n] = 0;
    if (fit) {
        int want = n == 4 ? BP_W4 : n == 3 ? BP_W3 : BP_W2;
        int *geo = (int *)w;
        if (geo[BP_W_W / 4] != want) {
            widget_resize(w, want, geo[BP_W_H / 4]);
            if (geo[BP_W_PARENT / 4]) widget_set_need_relayout_children((void *)geo[BP_W_PARENT / 4]);
        }
    }
    widget_set_text_utf8(w, t);
    widget_set_visible(w, 1, 0);
}

/* Stock's low / normal test (show_sysbar_face 0x54510c..0x54514c): 1 when the low or the plain picture is drawn, 0 for the charging pictures (bar_charge, or the full battery when
 * pmucharge_status is 2: 0x5452e4..0x5452f0). */
static int bp_low_test(void) {
    return *(volatile int *)POWER_EXT != 1 ||
           (*(volatile int *)POWER_USBSTATE == 2 && *(volatile char *)POWER_FLAG == 1 &&
            *(volatile int *)USBDAC_CHARGEFLAG == 0);
}

/* Number Only's colour of the number: green where stock draws bar_charge, red where it draws bar_lowpower (power_capacity 0 in the low test), else 0 (the asset's). On a light
 * page (pal_light) the bar's and the pull-down's colour keeps AB_LABEL_DIM % of each channel, as the album page's record label; the lock screen keeps its colours (dim 0). */
static unsigned bp_tone(int dim) {
    unsigned c, out = 0xff000000u, s;
    if (!bp_low_test())
        c = *(volatile int *)PMUCHARGE_STATUS != 2 ? BP_GREEN : 0;
    else
        c = bp.stored && *(volatile int *)POWER_CAPACITY <= 0
                ? BP_RED
                : 0; /* (before the first tick's reading: the normal colour) */
    if (!c || !dim || !pal_light()) return c;
    for (s = 0; s < 24; s += 8) out |= (c >> s & 255) * AB_LABEL_DIM / 100 << s;
    return out;
}

/* Surface i's look: Number Only (only) hides the outline and fill (visible and sensitive off) and moves the number BP_ICONLESS_DX px right (the bar's right group, or the lock
 * screen's label), and colours the number (color, 0 the asset's white); else stock's. Each widget is touched only when its part of the look changes. The outline and fill are
 * found from the label: siblings of its group (the bar, the pull-down's bar) or of the label (the lock screen). */
static void bp_look(int i, void *lab, int only, unsigned color) {
    if (lab != bp.s[i].lab) bp.s[i].lab = lab, bp.s[i].only = 0, bp.s[i].color = 0; /* a new page: stock's look */
    if (!lab) return;
    if (only != bp.s[i].only) {
        void *mv = i == BS_LK ? lab : *(void **)((char *)lab + BP_W_PARENT),
             *box = mv ? *(void **)((char *)mv + BP_W_PARENT) : (void *)0;
        void *icon[2];
        int k;
        icon[0] = box ? widget_lookup(box, BP_IMG, 1) : (void *)0;
        icon[1] = box ? widget_lookup(box, BP_PGBAR, 1) : (void *)0;
        for (k = 0; k < 2; k++)
            if (icon[k]) widget_set_visible(icon[k], !only, 0), widget_set_sensitive(icon[k], !only);
        if (mv)
            widget_move(mv, (i == BS_LK ? BP_LK_X : BP_GROUP_X) + (only ? BP_ICONLESS_DX : 0),
                        i == BS_LK ? BP_LK_Y : BP_GROUP_Y);
        bp.s[i].only = only;
    }
    if (color != bp.s[i].color) {
        static const char *const key[3] = {"normal:text_color", "disable:text_color", "focused:text_color"};
        unsigned v[4]; /* value_t: the uint32 at 8 */
        int k;
        memset(v, 0, sizeof v);
        value_set_uint32(v, color ? color : BP_WHITE);
        for (k = 0; k < 3; k++) widget_set_style(lab, key[k], v);
        bp.s[i].color = color;
    }
}

/* Surface i with the percentage pct (or -1: hidden, stock's look). */
static void bp_show(int i, void *lab, int pct) {
    int only = pct >= 0 && bp_mode() == BP_ONLY;
    bp_label(lab, pct, i != BS_LK);
    bp_look(i, lab, only, only ? bp_tone(i != BS_LK) : 0);
}

/* A page's label at its init (after stock's init; the lock screen's only without the kill switch): the percentage (and Number Only's look) at once, where the status bar's tick would
 * show it up to a second later. The page is new, so its look is stock's; the label is hidden in the asset, so with the setting off or an unreadable gauge nothing is touched. */
static void bp_init_label(int i, void *win, const char *name) {
    int pct;
    bp.s[i].lab = 0; /* the page's widgets are new, even at the old address */
    if (bp_mode() == BP_OFF || (pct = battery_gauge()) < 0) return;
    bp_show(i, widget_lookup(win, name, 1), pct);
    bp.shown = 1;
}

static void bp_clock_show(void *w, int on) {
    if (!w) return;
    widget_set_visible(w, on, 0);
    widget_set_sensitive(w, on);
}

/* The status bar clock (bp.clk): hidden while the time is not set, shown again once it is or with the kill switch. Called by the tick until the time is set. */
static void bp_clock(int killed) {
    void *bar = *(void **)SYSTEM_BAR;
    unsigned long t = killed ? 0 : (unsigned long)time((long *)0);
    if (killed || (t >= BP_CLOCK_MIN && t < BP_CLOCK_END)) {
        if (bp.clk == 1 && bar) bp_clock_show(widget_lookup(bar, BP_CLOCK, 1), 1);
        bp.clk = killed ? 0 : 2;
    } else if (bp.clk == 0 && bar) {
        bp_clock_show(widget_lookup(bar, BP_CLOCK, 1), 0);
        bp.clk = 1;
    }
}

/* The lock screen's label (patch/lockscreen.c). Its box is fixed (the widest text, right-aligned). */
void bp_lock(void *win) { bp_init_label(BS_LK, win, BP_LABEL_LK); }

/* The pull-down's label (patch/pulldown.c m1plus_pulldown_init): fitted like the status bar's; its clock hidden while the status bar's is. */
void bp_pulldown(void *dlg) {
    if (bp.clk == 1) bp_clock_show(widget_lookup(dlg, BP_CLOCK, 1), 0);
    bp_init_label(BS_DD, dlg, BP_LABEL_DD);
}

/* The hook (tools/pod.py BATTERY_SITE): stock's get_battery_capacity, then the real percentage when asked for. Returns what stock's function returned, or the percentage. */
int bp_capacity(void) {
    int cap = get_battery_capacity(), pct = -1, killed = access(KILL_SD, F_OK) == 0;
    void *bar, *wm;
    if (!killed && bp_mode() != BP_OFF) pct = battery_gauge();
    if (bp.clk != 2) bp_clock(killed); /* the clock until the time is set */
    chg_tick(killed, pct); /* the Charge Limit (patch/charging.c), on the same tick */
    if (!killed) bh_poll(); /* Battery History (patch/batthist.c): starts its recorder thread while the setting is on */
    if (!killed)
        scrobble_auto_tick(); /* the automatic scrobble upload (patch/scrobble.c): a compare while Auto Upload is off */
    if (pct < 0 && !bp.shown) return cap; /* off and nothing to hide: stock, no lookups */
    if (pct >=
        0) /* stock picks bar_lowpower only for power_capacity <= 0, and only when it reaches that test (not on the charging / full pictures) */
        *(int *)POWER_CAPACITY = cap = bp_low_test() && (pct <= BP_LOW || cap <= 0) ? 0 : pct, bp.stored = 1;
    bar = *(void **)SYSTEM_BAR;
    bp_show(BS_BAR, bar ? widget_lookup(bar, BP_LABEL, 1) : (void *)0, pct);
    wm = window_manager();
    bp_show(BS_DD, wm ? widget_lookup(wm, BP_LABEL_DD, 1) : (void *)0, pct);
    bp_show(BS_LK, wm ? widget_lookup(wm, BP_LABEL_LK, 1) : (void *)0, pct);
    bp.shown = pct >= 0;
    return cap;
}

/* The wake repaint (tools/pod_pins.py LIGHT_ON_SITE / LIGHT_OFF_SITE): screen_action's two toolSetBackLight calls, the one place every path (awake_screen, the power key) turns the backlight
 * on or off. Off: remember it (bp.dark). On, after an off: before the backlight comes on, on the UI thread, show_sysbar_face(0) (the status bar's own timer call; it runs bp_capacity, so the
 * battery labels follow), widget_invalidate_force(wm, null) (the whole screen dirty), then the main loop's own pair window_manager_check_and_layout (a label whose width
 * changed asks its group to lay out again) and window_manager_paint, so the first frame the panel shows is a fresh one. A screen_action(1)
 * while lit paints nothing. The kill switch present: toolSetBackLight only. */
int bp_light_on(int level) {
    if (bp.dark && access(KILL_SD, F_OK) != 0) {
        void *wm = window_manager();
        show_sysbar_face(0);
        if (wm) widget_invalidate_force(wm, (void *)0), window_manager_check_and_layout(wm), window_manager_paint(wm);
    }
    bp.dark = 0;
    return toolSetBackLight(level);
}

int bp_light_off(int level) {
    bp.dark = 1;
    return toolSetBackLight(level);
}
