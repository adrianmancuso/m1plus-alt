# Favourite Albums

**Sources:** `patch/favalbums.c`, `patch/favalbums.h`, the star in `patch/albumpage.c`, the Show
filter in `patch/albums.c`, `menu_favshelf` in `patch/menu.c`, the library check call in
`patch/homecover.c`, the assets in `tools/pod_ui.py` and `tools/mod_icons.py`.
**Tests:** `test/pod/favalbums.py`, `test/pod/favshelf.py`, `test/pod/albumpage.py`.

No stock function is hooked. Three places read one list: a star on the album page, a
Favorites row in the Albums "..." card and a Home shelf under Recently Played.

## The list file

`/mnt/data/m1plus/favourite-albums` (`FAVALB_FILE`), one album a line, newest first, at most
`FA_MAX` (500):

```
<album>\t<artist>\n
```

- An album is its title, ASCII case aside. The stock album list (`getAllAlbum`, `group by album
  COLLATE NOCASE`) has one row per title, so a title names the same album after a rescan.
- The artist is the library row's. It only names the cover (`cc_key_of`).
- Each name is cut to `FA_STR - 1` (127) bytes on a character boundary; control bytes become
  spaces.
- Reading skips malformed lines: no tab, two tabs, an empty title, a control byte, a name too long
  or a repeated title. A missing or unreadable file is an empty list.
- Every change rewrites the whole file through `home_write_atomic` (`FAVALB_TMP`, then rename).
  Adding at the front drops the oldest past `FA_MAX`.
- Nothing is kept in RAM between calls except the library check's absent titles.
- The file is listed in Settings > Files and removed by Reset All Settings ([settings](settings.md)).

| Call | Does |
|---|---|
| `favalbums_has(album)` | 1 when the title is in the list |
| `favalbums_toggle(album, artist)` | Adds at the front (1) or removes (0); -1 on no title, no memory or a failed write, with the file unchanged |
| `favalbums_load` / `count` / `album` / `artist` / `find` / `free` | A parsed copy to walk; `find` cuts the title as the file does, then looks it up by hash (ASCII case aside) |
| `favalbums_rekey(albums)` | The library check (below) |
| `favalbums_present(album)` | 0 for a title the last check did not find; 1 before any check |
| `favalbums_show` / `favalbums_set_show(on)` | The Albums Show filter (`albums-show`) |

## Library check

After the Home cover pass reads the library's album rows, `patch/homecover.c` calls
`favalbums_rekey(cc_albums)`:

- It indexes the rows by title (NOCASE; Unknown Album is skipped).
- Each entry takes its row's artist. The file is rewritten only when an artist changed.
- Entries the library lacks are remembered as absent. They stay in the file, so they come back
  after a rescan that finds them.
- With an empty list, the library is not walked.
- The shelf is refreshed afterwards.

## Album page star

`btn_fav` sits in the playback row beside Play, as a 44 × 44 target with a 20 px star
(`ah_fav` / `ah_faved`, plus `_down` pressed images; not tinted by the accent).

| Shuffle Buttons | Shuffle | Play | Star |
|---|---|---|---|
| On | x 16 (`AH_FAV_SHUF_X`) | x 70 (`AH_FAV_PLAY_X`) | x 260 (`AH_FAV_X`) |
| Off | hidden, insensitive | x 44 (`AH_FAV_SOLO_PLAY_X`) | x 234 (`AH_FAV_SOLO_X`) |

- The star is outlined when the album is not a favourite and filled when it is.
- A tap toggles the album and saves at once. A failed save leaves the star as it was.
- The star is not offered in select mode, and it is read again when the page returns to the front.
- It is hidden and insensitive (and the stock row positions are kept) for Unknown Album (id -1),
  an empty title, a source's page or an asset without `btn_fav`.

## Albums Show filter

On the library Albums page, the "..." card's slot 7 (`VS_SELECT`, unused on Albums) becomes the
**Favorites** row ([albums](albums.md#view-sort-card)):

- The glyph is `pod_ic_vsfav` (outline) while every album shows and `pod_ic_vsfaved` (filled)
  while the filter is on. The card becomes eight rows (`vs_glass8`).
- A tap saves `albums-show` first, then reloads from the top. A failed save changes nothing.
- With the filter on, the page lists the library rows whose title is in the list (`favalbums_find`)
  in the page's current order, in grid and list. Back on the page (`al_on_fg`), the list is read
  again.
- With nothing to show, the status reads "No favorite albums".
- Artist, label and source pages neither offer the row nor filter.
- Next Album follows the shown order. Cover Flow keeps the full library.

## Home shelf

`pod_favshelf` (header `pod_fs_head` "Favorite Albums", style labels `pod_fs_title` /
`pod_fs_sub`) is the Recently Played shelf's twin ([recent](recent.md#the-shelf)). It is placed
after `pod_shelf` and before `pod_pad`.

- It shows the first `SH_TILES` (6) favourites not marked absent, newest first, in
  ceil(n / 2) rows of covers.
- Covers come from the Cover Flow cache file of artist + album, decoded one per `RC_TICK_MS` tick
  once the shelf is within a row of the viewport. Paint never decodes.
- A tap (press and release on the same cell, moving less than `RC_TAP_PX`) opens the album:
  `cc_find_album(title)` then `cc_open_album`. An album gone from the library opens nothing.
- The list is read again on `EVT_WINDOW_TO_FG` and after the library check.
- With nothing to show, the shelf is hidden and insensitive (`menu_favshelf`) and the menu keeps
  its plain height.
- A missing widget means no handler, no timer and no shelf.
- There is no Settings switch.

## Limits

- Matching is by title, so two albums that share a title (ASCII case aside) are one favourite, as
  in the stock album list.
- A title longer than 127 bytes is stored cut. The filter and the star match it. The library check
  compares the cut title with the full one, so the shelf counts that album as absent.
- The library check costs a hash table of the album rows when the list is non-empty.
