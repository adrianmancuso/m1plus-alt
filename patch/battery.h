/* Battery Percentage (patch/battery.c, docs/modules/battery.md "The percentage"): constants the payload and test/pod/battery.py share.
 * The test parses the #defines in this file, so a change cannot leave the mocks behind.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#pragma once

#define BP_FILE \
    "/mnt/data/m1plus/battery-percentage" /* "1" = on, anything else or missing = off (Settings > Battery) */
#define BP_TMP "/mnt/data/m1plus/battery-percentage.tmp"
#define BP_GAUGE \
    "/sys/class/power_supply/battery/capacity" /* the AXP2101 fuel gauge: an integer 0..100 and a newline */
#define BP_LABEL "pod_pct" /* the hidden label tools/pod_ui.py adds to the system bar's right group */
#define BP_LABEL_DD "pod_pct_dd" /* its twin in the pull-down's own bar (view_sysbar of dropdown_dialog.bin) */
#define BP_LABEL_LK \
    "pod_pct_lk" /* the lock screen's (tools/mod_lockscreen.py PCT_WIDGET): a fixed box left of the page's gauge */

#define BP_LOW \
    5 /* a gauge reading of at most this, on battery, is stored as 0: stock's red bar_lowpower (and its other low-battery readers) */

#define BP_CLOCK "bar_dclock" /* stock's status bar clock (and the pull-down's): hidden until the time is set */
#define BP_CLOCK_MIN 1640995200 /* the time is set from 2022-01-01 00:00 UTC ... */
#define BP_CLOCK_END 2556144000u /* ... to before 2051-01-01: stock's Set Date years, 2022 .. 2050 */

/* widget_t fields the label's fit reads and writes (pinned by BATTERY_PINS in tools/pod.py against widget_resize and widget_set_visible) */
#define BP_W_W 8 /* widget->w */
#define BP_W_H 0xc /* widget->h */
#define BP_W_PARENT 0x44 /* widget->parent */

void bp_lock(
    void *win); /* the lock screen's init: show the percentage in its label at once (setting on, gauge readable) */
void bp_pulldown(void *dlg); /* the pull-down's init: the same for its label BP_LABEL_DD */
int battery_gauge(void); /* the gauge, 0..100, or -1 (patch/battery.c; the Charge Limit's input too) */
int bp_light_on(
    int level); /* the hooks at screen_action's two toolSetBackLight calls (tools/pod.py LIGHT_ON_SITE, LIGHT_OFF_SITE): repaint at once on wake */
int bp_light_off(int level);
