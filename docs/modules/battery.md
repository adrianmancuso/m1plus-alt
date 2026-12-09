# The battery art

**Sources:** `tools/battery_art.py`, `tools/mod_battery.py`, `tools/statusbar.py` (art);
`patch/battery.c`, `patch/battery.h` (percentage; hook 8 in [payload](payload.md)); `BATTERY_PINS`
in `tools/pod_pins.py`. **Tests:** `test/pod/battery.py`. **Preview:**
`tools/preview/preview_battery.py`, `tools/preview/preview.py`.

The [Charge Limit](charging.md), [Battery History](batthist.md), the
[automatic scrobble upload](scrobble.md#automatic-upload) and [the clock](#the-clock) run on the
same status bar hook, independently of the Battery Percentage setting.

## One battery

The app swaps `img_battery`'s image between `bar_power`, `bar_charge` (charging) and `bar_lowpower`
(capacity 0 only) and feeds `pgbar_battery` the capacity (100 when charge is done), in the status
bar and in the pull-down's own bar. The fill is drawn under the image, so the image is the outline
and the fill lands inside.

Stock has no real number: `get_battery_capacity` buckets the battery voltage into 0/20/40/60/80/100
(another table while charging). The optional exact percentage below reads the gauge instead.

One drawing, two sizes: 1.5 px outline (the status-icon stroke), rounded body corners, a 2 px
rounded nub, 8x supersampled, written as a plain zlib PNG (bytes independent of Pillow).

| Look | Outline | Fill |
|---|---|---|
| Normal | white | white level |
| Charging | green `#34C759`, bolt with a 0.5 px black keyline | level |
| Low | red `#FF1448` | level |

| Place | Image | Fill | Right edge |
|---|---|---|---|
| Status bar and pull-down (`STATUS`) | 22x12 at (288, 9): body 20x12, nub 2x6, corner radius 3 | 16x8 at (290, 11) | x 310 as stock |
| Lock screen (`screens_battery/charge/lowbattery`) | same size, at (288, 12) on the date line | same, under the picture | same |

The right icon group ends 4 px before the image (its box is x 183..284). `fill_gap` asserts the
fill stays inside the outline.

## The percentage

**Setting:** Settings > Battery > **Percentage**, a value row opening the **Battery Percentage**
picker: **Off** (the default), **Beside Icon** or **Number Only**, in
`/mnt/data/m1plus/battery-percentage` (`1` Beside Icon, `2` Number Only; missing or anything else
Off; [settings](settings.md)). Either on, the status bar shows the AXP2101 fuel gauge's charge as a
number, and the fill, the charging picture's fill and the pull-down's fill use the same value.
Beside Icon puts it just left of the outline; Number Only shows it alone ([below](#number-only)).

**Hook.** Stock's `show_sysbar_face` (the status bar's 1 s timer) calls `get_battery_capacity`,
drops the return value and draws from the global `power_capacity` the function leaves; the pull-down
reads the same global. The hook replaces the `jalr` of that call with `bp_capacity`. **Stock's
function runs first**, so its side effects (USB and charge state, power-option timers, RGB LED) are
untouched. Then, if the setting is not Off, `/mnt/mmc/m1plus-off` is absent and
`/sys/class/power_supply/battery/capacity` is a plain integer 0..100 (one to three digits and at
most one newline), the percentage is written to `power_capacity` and the label `pod_pct` shows
`N%`. Otherwise stock's value stays, the label is hidden and Number Only's look is undone. The platform_init and power-off calls
stay stock.

- **Charging:** stock adds 10 to `power_capacity` per call as a fill animation; with the setting on
  the real percentage replaces it every tick. The bolt picture stays stock's logic.
- **Cost:** setting off, one `access` and a cached flag (read once from the 1-byte file; a hand edit
  applies after a restart). On: one open/read/close of the gauge and three lookups per second;
  Number Only adds a few compares (widgets are touched only when the look changes). No
  allocation, timer or thread. The hook first runs when the UI starts, not at boot.
- **Accuracy** is the AXP2101's own estimate.

## The wake repaint

After a wake the status bar showed the battery value from before the screen went dark for up to a
second, although the 1 s tick keeps running while dark (a device log: no suspend, the label already
current). The likely cause: the framebuffer is blanked while dark (`disable_fb`), so what the UI drew
then never reached the panel, and only the next change repainted it. Two call-site hooks in stock's `screen_action` (`0x4e71a4`, every backlight
change: the idle timeout, the power key) fix that. The `jalr toolSetBackLight` words at `0x4e71cc`
(on) and `0x4e71fc` (off) become `jal bp_light_on` / `jal bp_light_off`. Off sets a flag (`bp.dark`)
and calls `toolSetBackLight`. On, when the flag is set and `/mnt/mmc/m1plus-off` is absent, first runs
`show_sysbar_face(0)` (the bar's own timer call, so the labels follow), then marks the whole window
manager dirty (`widget_invalidate_force`), lays it out and paints it as the main loop does
(`window_manager_check_and_layout`, then `window_manager_paint`; a label whose width changed has asked
its group to lay out again), clears the flag and
calls `toolSetBackLight` with the same argument. So the first frame the panel shows is a fresh one.
**Cost:** about 34 ms on a wake (measured on the device), nothing while the screen stays lit (the
flag is clear, so a second on paints nothing). With the kill switch present both hooks are a plain
`toolSetBackLight` call. Tests: `test/pod/battery.py` section 9.

## The clock

Stock's status bar clock `bar_dclock` (a `digit_clock`) shows a meaningless time until the time is
set. The same tick (`bp_clock`) reads `time()` and, while it is before 2022 or from 2051 on
(`BP_CLOCK_MIN` / `BP_CLOCK_END`: stock's Set Date years, 2022 .. 2050, as UTC), hides the clock
(visible and sensitive off). The first tick with a set time shows it again, and from then on the tick
only tests a cached flag. Setting the time (Settings > General > Date & Time, or Set Automatically)
shows it within a second. `bp_pulldown` hides the pull-down's copy at its init while the status
bar's is hidden. The clock is absolutely placed, so nothing else moves. Stock never changes its
visibility (its only lookup, `change_time24h_12h`, sets the format). The kill switch: the clock is
shown (stock) and not checked. **Cost** while unset: one `time()` per tick after the one hide; set:
none. The lock screen's clock is unchanged. Tests: `test/pod/battery.py` section 10.

## BP_LOW

Stock chooses `bar_lowpower` only for `power_capacity <= 0`, re-sets the picture every tick, and
only on the path that is not the charging or full picture. The readers of 0 (the power-off page's
low-battery screen, the on-device update and OTG refusals) never shut down or open a page.

- **With the setting on, `power_capacity` is stored as 0 at a gauge reading of 5% or less on
  battery** (`BP_LOW`), and whenever stock's own bucket is 0 (never later than stock). These are
  stock's low-battery behaviours, now from 5% instead of below 3.535 V.
- The hook mirrors stock's test and stores 0 only when stock would reach it, so a charging battery
  keeps the real value.
- The label always shows the real number. A fill of 0 is empty (5% of 16 px is under 1 px).

## The label

`pod_pct` is a hidden, insensitive `label` appended to the right icon group `view_bar_right` of
`ui/system_bar.bin`, before the Screenshot camera `pod_shot`. `pod_pct_dd` is the same in
`dropdown_dialog.bin` (the pull-down covers the real bar; it can show the number up to a second
after it opens). White, 13 px, right-aligned and vertically centred, its right edge 4 px before the
outline (x 284).

- The group's layouter skips an invisible child, so the label **makes room**: icons to its left
  move left by its width + 4.
- Width follows the text: `BP_W2` 18, `BP_W3` 25, `BP_W4` 32 px for `5%`, `87%`, `100%`
  (`pct_widths` in `tools/pod_ui.py`, written into `stock.h`). When it changes, the hook resizes the
  label and asks the group to lay out again.
- With Bluetooth, SyncLink, Wi-Fi and `100%` the ink starts at x 189, 3 px clear of the 12 h clock's
  end (186); the tests require at least 3 px, also with the Screenshot camera.

## The lock screen

Stock's lock page draws its gauge from the same `power_capacity`, so its fill and picture already
follow the percentage. Its label `pod_pct_lk` (`tools/mod_lockscreen.py`: a child of `view_timeinfo`,
so Show Time off hides it with the gauge; a fixed 32 px box, right-aligned) is set by the same tick
and by `bp_lock` at the page's init (`patch/lockscreen.c`, not with the kill switch), so the number
is there in the first frame. The pull-down's `pod_pct_dd` is set the same way by `bp_pulldown` at the
dialog's init (`patch/pulldown.c`, not with the kill switch). With the setting off or a bad gauge the
label stays hidden.

## Number Only

The setting's `2`. In the status bar, the pull-down's bar and on the lock screen:

- **Icons.** `img_battery` and `pgbar_battery` are hidden and insensitive (siblings of the right
  group `view_bar_right`, or of `pod_pct_lk` in `view_timeinfo`; found from the label's parent).
- **Place.** The right group moves from x 183 to 209 and `pod_pct_lk` from (252, 10) to (278, 10)
  (`BP_ICONLESS_DX` 26), so the number ends at x 310 where the outline did.
- **Colour.** Set through the label's `text_color` style (normal, disable and focused states; no
  paint hook): green `#34C759` where stock draws `bar_charge` (its charging test: `power_ext`, the USB
  state and flags, then `pmucharge_status` `0xa059e8` not 2 at `0x5452e4..0x5452f0`), red
  `#FF1448` where it draws `bar_lowpower` (`power_capacity` 0 on that test, so at `BP_LOW` too; not
  before the first tick has stored a reading, `bp.stored`), else the asset's white. On light pages (`pal_light`) the bar's and the pull-down's colour keeps
  `AB_LABEL_DIM` % of each channel, like the album page's record label; the lock screen's is never
  dimmed.
- **State.** `bp.s[]` keeps, per surface, the label the look was applied to, whether the icons are
  hidden and the colour set. Each part is written only when it changes; a new label (a reopened
  page) starts from stock's look. `bp_pulldown` and `bp_lock` apply it at the page's init.
- **Restore.** Off or Beside Icon chosen, `/mnt/mmc/m1plus-off` present, or an unreadable gauge:
  the next tick shows the icons (visible and sensitive), returns the group and the lock label to
  their stock places and the colour to white. Stock never changes these widgets itself.
