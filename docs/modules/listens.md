# Listening

**Sources:** `patch/listens.c`, `patch/listens.h`, the poll in `patch/scrobble.c`, the heard line in
`patch/albumpage.c` (`ab_heard_line`); `ab_heard` in `tools/pod_ui.py` (`build_album_page`);
`AH_HEARD_*` in `offsets.inc`.
**Tests:** `test/pod/listens.py`, `test/pod/scrobble.py`, `test/pod/albumpage.py` (`heard_tests`).
**Preview:** `tools/preview/preview_albumlen.py` (`album-label.png`: the heard line in both header forms).

The M1 notes each album it hears in full in a card log that Onpu, on a computer, reads. It also reads Onpu's snapshot of its own counts and marks, so the album page can
show how often an album has been heard. Album identity is the library album **title**, ASCII case
aside (`lg_key`: FNV-1a over the ASCII-lowercased title, never 0).

## Files

All three files are under `CARD_DIR` (`/mnt/mmc/.m1plus`). Fields are tab-separated. Tabs, CR and LF
inside a field become spaces.

| File | Writer | Format |
|---|---|---|
| `listens.log` | the M1 (appends) | `#M1PLUS-LISTENS/1`, `#SINCE\t<unix time the file was made>`, then `<unix time>\t<kind>\t<folder>\t<album>\t<album artist>` per line. The M1 writes only `H` (heard). `M` (marked heard) and `U` (marked unheard) are accepted when read |
| `listens-onpu` | Onpu (read only here) | `#ONPU-LISTENS/1`, then `<folder>\t<album>\t<album artist>\t<first heard>\t<last heard>\t<times heard>\t<mark: H, U or empty>` per line |
| `seen` | the M1 (appends) | when an album was first seen ([unheard](unheard.md)) |

- `<folder>` is the card-relative folder of the album's first track (`Music/坂本龍一/Async`).
- `<album artist>` in an M1 line is the first library row's `REC_ARTIST`. Song rows carry no
  `REC_ALBUM_ARTIST`. The stock album row takes its artist from the album's first track via `min()`,
  so the two agree. Onpu matches by folder; the artist is informational.
- Each line is written as `sc_line` writes: one `open(O_APPEND)`, `write`, `fsync`, `close`. The
  header and `#SINCE` go with the first line of an empty or missing file.

## Heard

A **sitting** is one album being heard. It starts at the first poll of a play of a local song file
of that album, which costs one `getMusicByAlbum` and one durations read for the running time. It
ends `LG_SITTING_MS` (30 min, monotonic) after the last second heard of its tracks. Up to
`LG_SITTINGS` (4) sittings are kept, and a new album takes the slot of the least recently heard.

- **Running time:** the album's tracks that the durations table knows, plus a length the player
  reported for one it does not (kept in RAM, `LG_TRACKS` per sitting). The remaining tracks count at
  the average of those.
- **Rule:** the album is heard when `2 * heard >= running`. One H line is written per sitting.
- **Heard seconds:** the scrobble poll's own (`lg_heard`, the same seconds `sc_add` counts). Seeks
  and pauses add nothing. A play adds at most its own length (repeat one, a seek back).
- **Not albums:** podcasts, audiobooks, radio, DLNA, streams and Subsonic tracks are never a sitting.
- **Clock:** before `SC_CLOCK_MIN` a line waits in RAM. `LG_PENDING` (4) lines wait, and the oldest
  drops. Once the clock is set the line is dated back by the time it waited. With no card or the
  kill switch on, the waiting line is dropped.

## Scrobble split

The scrobble poll (`scrobble_note`) asks the player whatever the Scrobbling switch says, and
counts heard seconds for both. The switch gates only the scrobble judging and the
`.scrobbler.log` line ([scrobble](scrobble.md)). `lg_track` and `lg_heard` make no call.
`lg_poll` is the only listening entry that does I/O, and the poll calls it only with the kill
switch off.

## View

`lg_view()` reads both files into one sorted table by `lg_key`, and `lg_find(title)` looks an album
up. Pages hold the table with `lg_acquire` / `lg_release`; the last release frees it. A page calls
`lg_view` when it opens or comes to the foreground. When neither file's size nor mtime has moved,
the table is reused and nothing is opened.

| Field | From |
|---|---|
| `times` | Onpu's count, plus the M1 H lines dated after the snapshot's mtime. Earlier lines still count for an album the snapshot has no row for. Without a snapshot, every H line counts |
| `first`, `last` | the earliest and latest of Onpu's dates and the H lines |
| `mark`, `mark_t` | the latest mark. Onpu's mark is dated by the snapshot's mtime; an `M` line reads as `H` |

- **Caps:** `LG_READ_MAX` (1 MiB) per file. A longer log is read from its newest 1 MiB, starting at
  the first whole line, and its header is read apart. `LG_TABLE_MAX` (4096) albums; later albums are
  dropped.
- **Malformed lines** are skipped: a wrong field count, a non-numeric time or count (or one past
  32 bits), an unknown kind or mark, an empty album, or a last line without a newline.
- **Neither file:** the view is empty and nothing is allocated.
- **No memory:** the view is empty and keeps no signature, so the next `lg_view` reads again.
- **Missing header:** a log without `#M1PLUS-LISTENS/1` and `#SINCE` contributes nothing, and
  `lg_since()` is 0. A snapshot without `#ONPU-LISTENS/1` is ignored.
- **Kill switch or no card:** `lg_view` frees the table, opens nothing and returns 0.

## Album page

The heard line `ab_heard` is 14 px `#9C9C9C`, left-aligned at x 124 in 182 px and cut with an
ellipsis. It sits under the metadata line at y 146 (`AH_HEARD_Y`), or at y 128 (`AH_META_Y`) when
the album has no label line. It ends at y 160, above the pills at 164.

- **Text:** `Heard 3 times · last Nov 12` or `Heard once · last Nov 12`. In another year the date
  reads `Nov 12, 2025` (the month keys and `, %d`, as `pc_when`). An album with no heard count
  and no `H` mark reads `Not heard yet`.
- **Read:** the view is read when the page opens and again when it returns to the foreground,
  never in paint. A page opened with no card or under the kill switch shows its line at the first
  foreground after the card returns.
- **Hidden** (and insensitive, as always): on a source's page, with no card, with the kill switch
  on, while tracks load, for an album marked heard with no count, or with an asset that lacks
  `ab_heard`. The line is in the label tap band
  and stays insensitive, so a tap there still opens the label.

## Love

When an album is heard for the first time, the M1 offers to make it a favourite. The pill on Now
Playing and the mini player draws from `love_state` and taps `love_tap`.

- **Fresh:** worked out once, when the sitting starts (where that start's I/O already is). The
  album is fresh when `uh_is` says it is unheard and the view has no heard record for it
  (`times > 0` or mark `H`). An album marked unheard after it was heard is not fresh. One view
  hold covers both; the heard event itself does no extra I/O for it.
- **Offer:** made at the heard event when the sitting was fresh and `favalbums_has` says the album
  is not already a favourite. It keeps the sitting's album title and album artist (the first library
  row's `REC_ARTIST`). There is one offer at a time, and every heard event replaces it.
- **Lifetime:** advanced by `lg_poll` at each play it binds, with the screen lit or dark. `k0` is
  the play whose seconds made the album heard (`mb_track_key`). Its last seconds are counted at the
  poll that finds the next play, and that poll judges them before it binds the new play. The next
  play of another track becomes `k1`, whether or not it is an album's. A third track ends the offer
  for good. The same track played again changes nothing. Podcasts do not bind, so they do not count.
- **State:** `love_state(mb_track_key)` only reads. It returns `LOVE_OFFER` for `k0` or `k1` and
  `LOVE_NONE` for any other key or 0, and it expires `LOVE_DONE`.
- **Tap:** `love_tap` calls `favalbums_toggle(album, artist)` once and returns 1. The state is then
  `LOVE_DONE` for `LOVE_DONE_MS` (1500 ms, the monotonic ms clock), then `LOVE_NONE`. A tap with no
  live offer does nothing. A tap on an album that became a favourite meanwhile, or with the kill
  switch on, ends the offer without a toggle. When the write fails, the offer stays.

| State | Value | Pill |
|---|---|---|
| `LOVE_NONE` | 0 | hidden |
| `LOVE_OFFER` | 1 | ♥ Love |
| `LOVE_DONE` | 2 | the filled heart |

`love_state` runs from the page timers. It is RAM only, makes no call while offering and reads no
file, so it does not check the kill switch. No offer is made under the kill switch, because
`lg_poll` does not run. An offer made before the switch went on still reads `LOVE_OFFER`, so the
pill's page timer must hide the pill. Its tap toggles nothing (`love_tap` checks `home_off()`).

## Unheard

The albums not heard yet, the `seen` record and the Unheard page: [unheard](unheard.md).

## Constraints

1. Player-reported lengths are not merged into `durations`. `dur_merge` rewrites the whole table,
   which is not bounded work for a poll timer. They are kept in the sitting's RAM.
2. With Scrobbling off, the poll still asks the player (at most every `SC_POLL_MS`). Nothing is
   written to `.scrobbler.log`, and the setting file is not read at boot.
3. The tag-reader hook (`scrobble_started`) waits for a poll to have run since start (`sc.polled`).
   It reads no file and makes no query, and copies tags only with Scrobbling on.
4. Times heard is not a plain sum. With a snapshot, only H lines dated after its mtime are added to
   Onpu's count, because earlier ones are taken as already imported.
5. Onpu's marks carry no time, so they are dated by the snapshot's mtime. A later M1 `M` / `U`
   line wins.

- Nothing is read at boot. No new hook, and no paint or main-loop work. Bluetooth and `hciplayer`
  are untouched.
- The kill switch (`/mnt/mmc/m1plus-off`) stops all reads, writes and display.
