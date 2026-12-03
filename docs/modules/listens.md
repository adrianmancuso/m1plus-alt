# Listening

**Sources:** `patch/listens.c`, `patch/listens.h`, `patch/unheard.c`, `patch/unheard.h`, the poll in `patch/scrobble.c`, the heard line in
`patch/albumpage.c` (`ab_heard_line`); `ab_heard` in `tools/pod_ui.py` (`build_album_page`);
`AH_HEARD_*` in `offsets.inc`.
**Tests:** `test/pod/listens.py`, `test/pod/unheard.py`, `test/pod/scrobble.py`, `test/pod/albumpage.py` (`heard_tests`).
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
| `seen` | the M1 (appends) | `<unix time>\t<title>` per line: when an album was first seen (Unheard) |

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

## Unheard

`patch/unheard.c` keeps `seen` and answers which albums are unheard. A title is the log's: tabs, CR
and LF become spaces and it is cut at `LG_FIELD - 1` bytes, so its key (`lg_key`) is the view's.

- **`uh_update()`** reads `seen`, makes `listens.log` when there is none (`lg_log_open`, so
  `#SINCE`), asks the library's album list once (as `na_end` does) and appends each title `seen`
  lacks in one write. The time is now; the first time (`seen` holds nothing) it is `#SINCE`, so the
  library that was there is never unheard. Titles appended within `UH_GRACE_S` (24 h) of `#SINCE`
  are also stamped `#SINCE`, so a library still being scanned is not new. It returns 1 when done and 0, appending nothing, with the
  kill switch, no card, an unset clock (before `SC_CLOCK_MIN`), no `#SINCE` or no album list. With
  nothing new there is no write. A last line cut short by a power loss gets its newline first.
- **Unheard:** first seen after `#SINCE`, and the view has no record of the album, or it was never
  heard and not marked heard, or it is marked unheard after the last time heard.
- **`uh_list(keys, titles, max)`** returns the unheard albums, waiting longest first (time first
  seen, then title by `cc_nocase`). The titles stay valid until the next `uh_list` or `uh_free()`.
  **`uh_is(title)`** answers for one. Neither queries the database. Both read `seen` again and hold
  the view only while they run; a page that also calls `lg_find` holds it with `lg_acquire`.
  **`uh_key(title)`** is the key `uh_list` gives a library album title (the same normalising).
- **The Unheard page** is the Albums page's ([albums](albums.md)): the menu's Unheard row (id 27,
  hidden by default) opens it. It lists the library albums that are unheard, waiting longest first.
- **Caps:** `UH_MAX` (8192) titles and `UH_READ_MAX` (1 MiB) read. A `seen` at either cap is still
  listed, and nothing more is appended to it. A title twice in `seen` takes its first line.
- Nothing is read or written with the kill switch on or no card.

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
