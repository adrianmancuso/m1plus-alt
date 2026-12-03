# Menu and Extras layout

**Sources:** `tools/pod_pages.py` (rows, actions), `tools/pod_ui.py` (assets), `patch/menu.c`
(runtime arrangement). **Tests:** the menu tests under `test/pod/` compare the Python and C models
and run stock layout and hit-testing. User instructions: the
[guide](../guide.md#find-your-way-around).

The M1+ Music Home menu and Extras: which rows exist, their order, and what the user may hide.

## Menu instances

| Instance | Layout |
|---|---|
| Home | No navbar; list y 10–440. Daily Mix, Recently Played and the mini player may be shown |
| Normal | 50 px navbar with Back, title and Now Playing; no Home-only sections or mini player |

Both use stock `list_view > scroll_view` with `scroll_bar_m`, 52 px `list_item` rows and the
stock row theme. The asset contains one row per `ITEMS` entry, then Extras. Never hard-code the
row count: Pod, Podcasts, Search, Radio, Audiobooks and Labels are items too. Item ids are frozen (`ITEM_IDS`, asserted at build): `home-menu` stores them, so a new item is appended, never inserted, removed or reordered.

Default shown IDs are `12345j`: Cover Flow, Albums, Artists, Songs, Playlists and Settings (one
tap from Home). A saved `home-menu` keeps its own items. Extras is always visible and last. Later
items, but Settings, are hidden by default and live in Extras:

| ID | Char | Item |
|---|---|---|
| 18 | `j` | Settings (shown by default; stays reachable from the Extras navbar; cannot be off) |
| 19 | `k` | Pod |
| 20 | `l` | Podcasts |
| 21 | `m` | Search (the library search page, else the stock `search_page`; Library group) |
| 22 | `n` | Radio ([radio](radio.md); Library group after Podcasts) |
| 23 | `o` | Subsonic (Streaming group; [subsonic](subsonic.md)) |
| 24 | `p` | Audiobooks ([audiobooks](audiobooks.md); Library group after Podcasts) |
| 25 | `q` | Labels ([labels](labels.md#labels-page); Library group after Composers) |
| 26 | `r` | Shelves ([shelves](shelves.md); Library group after Labels; hidden by default) |
| 27 | `s` | Unheard ([listens](listens.md#unheard); `ACT_ALBUMS` with `AL_UNHEARD`; Library group after Shelves; hidden by default) |

Their actions and pages are defined once in `pod_pages.py`.

Hidden rows are invisible, insensitive, parked at y 0 and restacked after shown children.
`menu_arrange` sets positions, `virtual_h` and a clamped scroll offset, preserving the user's
place when a page returns to the foreground. The scroll bar and hit tests follow that layout.

## Home content

Child order is shown rows, Daily Mix section, Recently Played shelf, Favorite Albums shelf, hidden
rows, spacer. `menu_daily`, `menu_shelf` and `menu_favshelf` share `mn_section` to show/resize/hide their section and arrange
again without losing scroll position. A hidden section contributes no height.

The mini player is the window's last child: hidden/insensitive `pod_minibar`, at (8, 384),
304 × 56. A queued track shows it and the 64 px `pod_pad` spacer, letting the final list item
scroll above the floating pill. Details: [mini player](minibar.md), [Daily Mix](dailymix.md),
[Recently Played](recent.md), [Favourite Albums](favalbums.md) and the [cover build line](homecover.md).

## Saved menu

`/mnt/data/m1plus/home-menu` contains `<shown IDs in order>[-<off IDs>]` with an optional final
newline. Characters are `ID_CHARS` (`0`–`8`, then `a`–`p`); total file length must be nonzero
and less than `MENU_FILE_MAX` (28 bytes: 25 item characters, the `-`, a newline and NUL).

- Each ID may appear once across both parts; at most one `-` is allowed.
- Settings cannot be off. Unknown characters, duplicates or oversized/missing data select
  the default menu with no off items.
- An empty body represented by a newline, or `-`, is valid: only Extras is shown.
- Showing an item clears its off flag; hiding it again returns it to Extras.

`parse_menu_full` and `mn_load` implement the same rules; tests compare a corpus and random
inputs. `format_menu`/`mn_save` serialize off IDs in Extras order. Saves are atomic; failures
restore the prior state.

## Extras and its settings

`EXTRAS_GROUPS` defines Play, Library, Collections, Streaming (Subsonic, Tidal) and Tools. Extras shows items absent from
the main menu unless they are off; empty groups have no header. Each `pod_hdr0..4` is a 40 px
insensitive view with the group caption (18 px secondary-grey #AAAAAA text ink at x 17, the left of the rows' glyph ink, label box x 14; `pod_roles.CAPTION_*`), not a clickable row. Shown headers/rows are restacked
in display order; hidden children follow. A missing header only removes that heading.

The navbar's `btn_settings` replaces the menu's Settings row on this page. It opens the
same Settings page, and failure to find it binds nothing. Existing names such as
`pod_rowN`, `pod_listview`, `pod_scrollview` and `scroll_bar_m` remain unchanged.

Settings → Extras lists only items hidden from the main menu, with switches for whether
they appear on Extras. Settings has no off switch. Rows stay in place while toggled; Extras
rereads the file when foregrounded. Both pages use `extras_display`/`extras_layout` and the C
equivalents; stock relayout is tested with headers and variable-height sections.

Stock destinations retain Home-dispatch fallback. Collection rows use the Songs page;
Genres/Composers use the Artists page; Update Library, Tidal and CD Ripper use stock pages.
See [Songs](songs.md), [Artists](artists.md) and [settings](settings.md).

## Other page assets

The navbar, icon slots and title widths follow [navbars](navbar.md). Cover Flow's
`view_covers`, caption/progress/cancel widgets must match `CF_*` in `offsets.inc`; landscape
rotates content inside the body without rotating the navbar. See [Cover Flow](coverflow.md).
Screenshot is a Developer action, not a menu item; its indicator/countdown is documented
in [Screenshot](screenshot.md).
