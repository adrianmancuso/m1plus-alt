# Now Playing

**Sources:** `patch/nowplaying.c`, `patch/npchips.c`, `tools/mod_nowplaying.py`, `patch/common.c`. **Tests:**
`test/pod/nowplaying.py`, `test/pod/npchips.py`, `test/pod/shared.py`. **Preview:**
`tools/preview/preview_nowplaying.py`.

The stock `playing_page` gets cover-coloured backgrounds, rounded artwork, elapsed/remaining time
and reformatted track information. Playback and the slider stay stock. Stock's lyrics page
leaves the slide view: it stays in the tree, hidden and insensitive, so the pages are art and info.
[Queue](queue.md), [More](playmore.md) and [podcasts](podcasts.md) have their
own docs.

## Hook and lifecycle

The init hook calls `playing_page_init` through its trampoline and returns the stock result. After
a successful init with a window, `np_start` attaches page listeners and a repeating timer: 500 ms
lit, 1000 ms dark. A refused timer or listener leaves stock behaviour. Every tick also notes the
seconds heard for [scrobbling](scrobble.md).

- A replacement page stops the previous timer.
- Destroy acts only on the current window: it restores the status bar, removes timers and clears
  state. Stale callbacks end without touching widgets.
- A covered normal page skips cover, time and info work. A dialog can leave the page partly
  visible, so its data keeps updating beneath it.

## Layout and assets

The window is 320 x 450 px. `tools/mod_nowplaying.py` defines widget geometry and page styles;
`tools/mod_icons.py` supplies the transport, mode, queue and favourite glyphs. The 264 px cover
has 12 px corners. Existing widget names are kept.

- Art page: `np_tint.png`, a black gradient with alpha 38..235 over the window tone.
- Info page: `np_scrim.png`, 320 x 324 at y 8, alpha 128 in the centre, 36-row linear edges.
- Pages: the slide view holds the art page and the info page (`NPI_PAGE` 1); two page dots
  (`max` 2) centred at 151,296. `view_lyrics` (stock's lyric widgets) is a hidden, insensitive
  child of `view_local` so the names stock looks up stay.
- Decorative images and time labels are insensitive.
- Mode and queue glyphs are `#C8C8C8` (repeat-off `#6E6E6E`).
- The stock `slider_play` keeps its 30 px seek target and 6 px track (30% white track,
  `#FFFFFFEB` fill, radius 4).
- The mode button keeps its four steps and looks; the shown mode follows the Shuffle flag, see
  [shuffle](shuffle.md). With Shuffle Buttons off its click skips Shuffle. While an audiobook part plays it is hidden and insensitive (`np_mode_sync`, each tick):
  a book plays its parts in order (`bk_play` sets List play). Only a button `np_mode_sync` hid is shown again.
- Favourite is a filled or outline star. While a podcast plays it is a saved/unsaved bookmark.
  While a server track plays it is the server's favourite ([subsonic](subsonic.md)); stock's
  `manage_myfav` never writes the stream record.

## Playlist chips

`patch/npchips.c` adds a row of one-tap playlist chips under the cover (`np_chips`, y 248, 44 px
high). The page's tick, start, return to the front and end drive it; there is no paint work.

- **Contents.** Up to three chips (`np_chip0..2`), then `np_chip_add` ("+"). The chips are the
  recent playlists (`picker_recent`, newest first) that still exist, then the stock list's order.
  They flow left from x 28: name width plus 12 px padding a side, 44..140 px, 8 px apart, as many
  as fit before the "+". Names end in "..." (`np_fit`). `chip_layout` is the model.
- **Taps.** A chip adds the playing song to its playlist the stock way (`checkPlayListExist`,
  `getPlayListMaxId`, `addPlayList`), checks the chip and makes the playlist the newest recent
  one (`picker_note`). A checked chip removes the song from that playlist only
  (`so_playlist_remove`: one `delete from playlist where id > 100 and cd_num=..` on the columns
  `checkPlayListExist` matches, so every copy of the song in that playlist goes), then reads
  membership again: the chip shows what the table holds. A tap after a track change the tick has
  not seen yet reads the new song's membership first. A failed add leaves the chip as it was.
  "+" opens the picker on
  the song (`picker_open_one`). Chips keep their places while the page is up.
- **Checked state.** A checked pill is white with `#111111` text, otherwise `#FFFFFF2E` with
  white text. Membership is `checkPlayListExist` per chip, read when the track key changes.
- **Reads.** The playlist list (`loadLocalClassList`, browsing class, classinfo and navigation
  title put back) is read when the page starts and each time it returns to the front.
- **Applies.** Only to a local song file while at least one playlist exists. Podcast episodes,
  audiobook parts, server tracks, streams, the radio and an empty queue hide the row (hidden and
  insensitive) and keep the stock layout. While the row shows, the cover is 216 px at x 52
  (`np_art_small`), its shadow follows with `np_shadow_s.png`, and the corners and a server
  cover are painted at that size. The star keeps its bookmark and server-favourite roles.
- A page without the whole row (`np_chips`, the four chips and their `_t` pills) is left as it is.

While `love_state` offers the playing album ([love](love.md)), the ♥ Love pill `np_love` (96 px) leads
the row at x 28 and the chips flow after it. With no playlists the row shows for the pill alone,
without "+", and the cover is small as with chips. The pill's state is read on the same tick, and a
change of it lays the row out again. A page without `np_love`, `np_love_t` and `np_love_i` has the
chips alone.

## Cover tone and corners

Stock's `parseplaycover_thd` writes `/tmp/coverpic.jpg` or `/tmp/externpic.jpg`. A playing
Navidrome track has no such file, so its cached server cover is drawn over `img_playcover`, see
[subsonic](subsonic.md). The previous server cover stays (never stock's placeholder) until the new
one is decoded, and the decode is never in paint: a 30 ms one-shot starts it on a new record. A
track with no cover file yet keeps the previous cover for `NP_SB_WAIT` (10) ticks, then stock's
picture shows. While a server track plays, `np_prefetch` asks for the next queue record's cover
once. A local track draws nothing of ours, except an audiobook part stock has no picture of (`COVER_SRC` not
busy, not 2, 3 or 5): `np_cover_file` then answers the book's cover (`np_book_cover`: `bk_art_cover`, asked once per
track path, so one folder read per track change; `np_cover_file` forgets the answer whenever the playing track
is not the one it is for, whatever the stock source, and while stock is busy, so an art cache file built
meanwhile shows when the part plays again), the
tone comes from it, and `np_server_art` decodes it into the same bitmap (`sbbook`), drawn over stock's placeholder.
A part with a picture of its own keeps stock's. The mini player bar, the Pod theme and the
[big cover page](bigcover.md) read `np_cover_file`, so they show the book cover too (the bar and Pod cover first
use the album's cache file when one exists). `COVER_SRC` is 1 while busy, 2 for embedded art, 3 for folder art, 5
for cached art. The payload reads files only in the ready states and never waits on the extraction
mutex. Unreadable or empty files are retried; a rejected decode is retried only after the file
changes.

A cheap signature of source, file length and track path avoids rereading unchanged art. Changed
art first checks the shared album-tone cache, then decodes the 168 px cover cache, falling back to
the playing cover file. The full file key hashes at most 512 KiB plus length. A same-length
replacement under the same track and source can go unnoticed until the track changes.

`m1_tone` maps the maximum channel value to 32..192 and keeps 23/25 of saturation; black uses
`#202020`. `m1_tone_get/put` caches 64 album tones in RAM, shared with the
[album page](album-page.md). A failed style update keeps the previous colour.

`img_playcover`'s own `EVT_AFTER_PAINT` blends a precomputed 12 x 12 corner mask against the
gradient at that row. Only cover repaints run it. There is no global paint hook; without the
payload the cover is square.

## Status bar

`m1_bar_tint` and `m1_bar_black` in `patch/common.c` share one owner between Now Playing and the
album page. Only the owning window can restore black. The bar uses the page's top-row tone,
darkened until white text keeps at least 4.5:1 contrast. It is found by the `system_bar` type; no
widget pointer is cached.

Background and foreground listeners restore black or apply the tint. A top-window check in the
timer covers missed events. Foreground work refreshes page data before retinting. Missing bars,
failed style calls or refused listeners leave the bar untouched.

## Information page

Page 3 (`view_info`) is text and hairlines on the existing `np_scrim`. Everything but the scrim is
inside one scroll container, `np_i_scroll` (y 36, 320 x 252), which clips it. Y values below are
at offset 0.

| part | layout |
|---|---|
| Header | cover (`mb_art_t`, 64 px, 8 px corners, at (16, 36), decoded on the tick, never in paint); title 20 px white at y 38, up to two lines 24 px apart; artist and album 16 px `#AAAAAA` below it. Text is `REC_TITLE` (else file name), `REC_ARTIST`, `REC_ALBUM`, cut below 200 bytes, x 92, 212 px wide |
| Badge | `HI-RES` or `DSD` (not translated): gold `#E3C16F` 1 px outline picture, 8 px left of the Format value, never tinted by the accent |
| Rows | hairline above each row, rows 33 px apart from y 112: Format, Sample Rate, Bit Depth, Bitrate, Genre, Year, File Size, Location. Label 16 px `#AAAAAA` at x 16, value 16 px white right-aligned to 304. A row with no value (empty, or zero for rate, bit depth and bitrate) is left out and the rows below move up |
| Location | label on its own line, the path below it wrapped to up to two 288 px lines; only the last 200 bytes are shown |

- **Title.** One line when it fits; otherwise it breaks at the last space that fits 212 px, even
  when line 2 then ends in an ellipsis. Only with no such space (CJK, a first word wider than the
  line) does it break at the last character that fits. With a two-line title the artist and album
  and everything below move 24 px down.
- **Plain labels.** Every text of ours on this page is a plain `label`, and `np_fit` cuts a long
  title line 2, artist, album or value to its room with `...` after it. Stock's `hscroll_label`
  clips to its resting screen position (`widget_to_screen` in its paint, `0x609e54`), not to the
  canvas offset, so its text was cut off while the `slide_view` dragged the page sideways.
- **Badge rule** is `np_badge` (one `mclGetInfo`): lossless
  and (over 48 kHz, or 24 bit from 44.1 kHz) is HI-RES, 1 bit is DSD, nothing for CD quality or
  lossy. DSD files are also recognised by extension when the player has no stream yet.
- Format, Sample Rate, Bit Depth and Bitrate are read from stock's quality line (`label_info`).
  Genre, Year and File Size are our keys; Location is stock's word in the app language.
- Stock's `label_*` widgets stay as the data source, never rewritten, and are hidden once ours
  show.
- The tick (`np_info`) lays a part out when its stock text or the track changed (`mb_track_key`).
  Header labels are shown after the page opens, and for `NP_RELAY` (3) ticks after it starts or
  returns, because a label measures in its own style only once the window is open.
- While the playing record is a server stream (`REC_ID <= -2`), `np_stream_text` writes the size
  and location lines itself, since stock's come from the stream address (with token and salt).
  Size is `N.NN MB` from the server size in the queue map, else "Unknown". Location is the saved
  server's scheme and host[:port] ([subsonic](subsonic.md)). A downloaded track keeps stock's lines.
- Fallback is per part: a part whose widgets the asset lacks, or whose stock text is unreadable,
  shows stock's label again. The next good text takes it back.
- **Scrolling.** `np_info_scroll(off)` is the one place that moves the content, clamped to
  `0..ih-252`. A vertical drag of 10 px or more moves the content with the finger; no overscroll
  and no fling. A sideways move still turns the page, and a tap does nothing. Only the container
  takes touches; the stock fallback labels do not move.
- **Reset.** The content goes back to the top when the page is entered, when Now Playing comes to
  the front, and on a track change. A content that got shorter pulls the offset back.
- **Edge fades.** The top and bottom 16 rows of the scroll area fade into the scrim, painted over
  the content in the colour behind it, and only where content lies beyond that edge. No decode;
  at most 32 one-row fills per paint.

## Pins and safety

`tools/pod.py` pins the init hook, called functions and `COVER_SRC`. The A-B marker geometry is a
separate pinned asset patch (`mod_nowplaying.patch_markers`) with prologue and call-site checks;
the affected functions are outside the boot path.

Runtime work is page-scoped, with no new thread or lock. Widgets and styles use stock setters, and
fallbacks keep stock behaviour. Only the cover widget has paint-time payload work. The playlist
chips write the database and the recent file only on a tap.
