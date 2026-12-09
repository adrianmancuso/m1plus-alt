# Record labels

**Sources:** `patch/labels.c`, `patch/labels.h`, the `CC_LABELS` mode in `patch/covercache.c`, the
label stage in `patch/homecover.c`, the Labels page in `patch/artists.c` and `patch/albums.c`
(the label folder's logo and about text).
**Tests:** `test/pod/labels.py`, `test/pod/artists.py` (`label_page_tests`).

The stock database has no label column, so each file's record label is read from its tags on the
shared worker during the Home pass ([homecover](homecover.md#record-labels)) and kept on the card.

## Reader

`lb_probe(path, label, lsize, names, nsize)` uses only `open`, `read`, `lseek` and `close`, reads at
most `LB_READ` (64 KB) of one block, packet or frame and seeks past the rest (pictures). ID3 frames
and the MP4 item list are read through a window of at least `LB_WIN` (4 KB), so small frames cost one
read. The label and the name set come from the same visit; asking for names (`names` non-NULL)
does not change the file's opens, reads or seeks.

| Format | Tags, best first |
|---|---|
| FLAC | Vorbis comment `LABEL`, `ORGANIZATION`, `PUBLISHER` (block type 4, at most 256 blocks walked) |
| Ogg Vorbis, Opus | the same, from the comment packet reassembled over at most 64 pages |
| MP3 (ID3v2.2–2.4) | `TXXX:LABEL` (`TXX`), then `TPUB` (`TPB`); FLAC after an ID3 tag is read when the tag has none |
| WAV, AIFF, AIFC | the ID3v2 tag in the top-level `id3 ` or `ID3 ` chunk, read as for MP3; chunks are walked by seeking (at most 256), so the audio costs nothing |
| MP4 (M4A) | iTunes freeform `----:…:LABEL`, `ORGANIZATION`, `PUBLISHER` in `moov/udta/meta/ilst` (or `moov/meta`); boxes are walked by seeking, so `moov` after `mdat` and cover art cost nothing |

Tag names compare case-insensitively. ID3 text in encodings 0–3 becomes UTF-8. Compressed,
encrypted or unsynchronised frames are skipped, and a frame the file cuts short is not taken. The
value is trimmed, control characters become spaces, and it is cut to `LB_MAX - 1` (127) bytes at a
character boundary. DSF, RF64 and WAV `LIST`/`INFO` tags are not read (no label, no names). An MP4 box past 4 GB and a
WAV or AIFF chunk past 2 GB stop the walk.

### Name sets

The same reader collects two sides of artist names:

| Side | Tags, best first |
|---|---|
| Track | `ARTISTS` (multi-value) |
| Album | `ALBUMARTISTS` / `ALBUM ARTISTS` (multi-value), then the single `ALBUMARTIST` / `ALBUM ARTIST` (ID3 `TPE2` / `TP2`, MP4 `aART`) |

A multi-value tag is repeated Vorbis fields, one ID3 `TXXX` of NUL-separated values, or one MP4
`----` item of several `data` boxes. A better source replaces a worse one in any order; sources of
equal rank append, exact repeats once. A single-value source takes its first value only.

The set string is `track \x1e album`, names in a side joined by `\x1f`. A leading `\x1d` (`LB_SPLIT`)
marks a side read from a single source or from one value, for the page to split later. An empty side
is no tag; with both empty the set is `""`. Values are trimmed, empty ones skipped and control
characters become spaces. A side is stored empty (never a cut name) when it has more than `LB_PER`
(8) values, a name over `LB_NAME` (127) UTF-8 bytes, or does not fit the set; a field `LB_READ` cuts
gives no name. When both sides do not fit `nsize` (`LB_NAMES`, 384) the longer is dropped, then both.
A file with no set falls back to its stock artist field. The artist page's sections read the sets
([artists](artists.md#sections)).

### Album artist

A local album row's artist is its first track's (`REC_PATH`) album side, not the row's `REC_ARTIST`
(the first track's artist). `lb_album_side(path)` returns the side, with a leading `LB_SPLIT`
skipped, or NULL. `lb_album_join(side, out, size)` joins its names as `A`, `A & B` or
`A, B & C` (`LB_ALBUM_ARTIST` bytes hold any side; a cut ends at a character boundary, never inside
a separator, and drops a separator with nothing after it; `lb_album_len` is the whole length).
`lb_album_artist(rec, out, size)` is that join of the row's side. A split single value is shown as
it is. With no entry, no album side or the table not held, it returns the row's `REC_ARTIST`.
`lb_ready()` says the table is held and has entries, so a NULL lookup means "no entry" rather than
"no table". The stock SQL and the Navidrome source are unchanged.

Callers hold the table while they show rows: the Albums grid and list and the Artist sort
([albums](albums.md)), the album page's artist line ([album page](album-page.md)), Cover Flow,
the album list and the iPod's Cover Flow captions ([coverflow](coverflow.md)), the iPod's album rows
([ipod](ipod.md)), Recently Played and Recently Added tiles, and Search's album rows. Track
displays (Now Playing, the mini bar) keep the track's artist. Cover keys (`cc_album_key`) and Search
matching keep `REC_ARTIST`.

## Table

`/mnt/mmc/.m1plus/labels` (`LB_FILE`, written through `LB_TMP` and renamed):

- A 28-byte header: magic `M1L3` (`LB_MAGIC`), entry count, label count, label pool bytes, set count,
  set pool bytes, FNV-1a of the body.
- Entries `{key, size, lab, set}`, sorted by `key = lb_key(path)` (FNV-1a). `lab` 0 means read with no
  label; otherwise it is 1 + the label's index. `set` is the same for the name set.
- The label pool, then the set pool: NUL-terminated, each string distinct and used by some entry.

An older `M1L2` table fails validation; `lb_current()` (the file's magic is this format's) makes the
Home pass read the songs again.

A file fails validation and is rebuilt when any of these hold:

- The magic, sizes or checksum are wrong.
- The keys are out of order.
- An index is out of range.
- The pool is malformed.
- It has more than `LB_MAX_ENTRIES` entries.

Labels are deduplicated: first by exact match, then case-insensitively, so the first spelling seen is
kept. There are at most `LB_MAX_LABELS` distinct labels; a new label past that limit reads as none.
Sets are shared by exact match, at most `LB_MAX_SETS` (16384) and `LB_SET_POOL` (1 MB); a new set
past either reads as none and keeps its label. Either way (an over-limit side, a set past the
caps) the entry is stored as read with that side or set empty, so the file is not read again until
its size changes.

- `lb_file(path, size)` / `lb_song(rec, &size)`: the label, `""` when the file has none, or NULL
  when the file is not read yet or its size changed.
- `lb_names(path)`: the name set of the file's entry of any size; NULL when it has none or no entry.
- `lb_merge` replaces entries with equal keys (the last one wins), drops unused labels and sets and
  writes the file. `lb_merge_by(n, get, ctx)` is the same with the entries asked for one at a time
  into one `lb_add_t`, so the Home pass's save holds no array of them (its transient is the
  interned 16-byte entries, not `n` 520-byte ones).
- `lb_pass_begin` / `lb_pass_seen` / `lb_pass_end` prune as the durations table does. An empty pass
  prunes nothing.
- `lb_count` / `lb_name(i)` list the distinct labels.
- `lb_clear` deletes the file and bumps `lb_epoch`, which resets the Home pass's complete mark.
- `lb_acquire` reads the file on the first hold; `lb_release` drops it from view on the last.
  The read refuses a pool with a label twice, ASCII case aside (a written file never has one),
  checked through a hash of the folded names rather than pairwise. A table that is the file
  (its size, mtime, nanoseconds and inode taken before the read or after a write) is kept unseen
  after the last release, for a file of at most `LB_KEEP_MAX` (512 KiB, about 27k tracks and
  0.65 MB parsed). The next first acquire takes it back while the file's state and `lb_version()`
  are the same; otherwise it is freed and the file read. A larger table is freed at the last
  release and read again on the next first acquire. `lb_version()` counts clears, merges and
  pruning passes.
- `lb_path(path)`: the label of the file's entry of any size; NULL when it has none or no entry.
  `lb_same(a, b)`: ASCII case-insensitive equality (0 when either is NULL).

## Labels page

Menu item 25 `Labels` (`ACT_ARTISTS` with `AR_LABELS` 64; Library group after Composers) opens
the Artists page on our own class `CLASS_LABELS` (`0x4c42`, never given to a stock query). The page
holds the table (`lb_acquire` at open, `lb_release` on destroy).

- The rows are the table's labels (`lb_rows(max)`: a new deque of class rows, `REC_ID` -3 - index, the name in
  `REC_TITLE`), sorted by the name keys as Artists are; Name A-Z / Z-A in `labels-sort`. The title is
  "Labels"; with no label read yet the page says "No labels". The card has Search Labels (the
  asset's `vs_label6` retitled; [search](search.md) scoped to `SEARCH_LABELS`) and Name. The rows are
  read at open, not again while the page is up.
- A tap is `albums_open_label(name)`: the [label page](#label-page) on the library albums
  (`cc_albums`) whose first track's file has the label (`lb_path` of `REC_PATH`, `lb_same`), in
  library order, the label as the title. An album with tracks from several labels is filed under
  its first track's. The card has the views and orders but no Search; the Cover Flow button is
  hidden and insensitive. An album tap opens its library row (`cc_open_album(NULL, 0, lrow[row])`).
  The list is found again on foreground; an empty one says "No albums".

## Label page

A label's Albums page is a release list, whatever view is saved:

- Under the large title, the count line at `AL_LB_META_Y` (52), `AL_LB_META_H` (22) px, in
  `label_row_sub`'s style across `SG_TITLE_W`: "4 albums · 2 artists" (`al_label_meta`; the
  artists are the album rows' distinct `REC_ARTIST`, ASCII case aside; none: the albums alone).
  Its keys are `%d album` / `%d albums` and `%d artist` / `%d artists`, by n == 1.
- The pills at `AL_LB_PILL_Y` (82), ending at `AL_LB_PILLS_END` (122): Play at `AL_PLAY_X` and
  Shuffle at `AL_SHUFFLE_X`, both 145 wide. With the Shuffle Buttons setting off (`ps_shufbtn`,
  read at open and at each hop), Play is `AL_PLAY_SOLO_W` (300) wide and Shuffle is hidden and
  insensitive. Another view puts the pills back (`al.lbpill`).
- Play queues the label's tracks (each track's own `lb_path`) album by album in the page's order,
  each album by disc, then track (`al_label_play`, the queue itself through `so_play_own`).
  Shuffle is the same queue in the stock Shuffle mode from a random track.
- The rows are the list mode's: a 52 px cover, the title over the artist, 64 px rows, section
  headers as the order has them. The first row is `GRID_ROW_GAP` under the pills (or the folder).
- The card's Grid row switches to the grid for this visit; it is not saved (`albums-view` is
  untouched). Every label opens as a list.

## Label folder

`lb_extras(label, logo, lsize, about, asize)` reads the label's folder under `/mnt/mmc/Labels`
(`LB_DIR`). The folder's name matches the label in any ASCII case.

- **Logo:** the folder's `logo.jpg`, `logo.jpeg` or `logo.png` (any case; the earlier name wins),
  returned as a `file://` URL.
- **About text:** the first `LB_ABOUT - 1` bytes of `about.txt`.
  - Control characters and line ends become one space.
  - Runs of spaces collapse; the ends are trimmed.
  - A UTF-8 character cut by the size is dropped.
- Either is empty when missing.

A label's Albums page reads the folder once at open (`al_label_head` in `patch/albums.c`).
`AL_LB_GAP` under the pills (under the count line without them) it shows:

- the logo, decoded once, fitted whole into `AL_LB_LOGO` (96) px at `SG_TITLE_X`;
- under the logo, the about text in `label_row_sub`'s style, wrapped to `SG_TITLE_W`, at most
  `AL_LB_LINES` (8) lines of `AL_LB_PITCH` (22) px, with an ellipsis ending a cut last line.

`AL_LB_GAP` (12) px follows each part. The rows move down by the room both take. A part that is
missing, or a logo that does not decode, takes no room. The header is painted by the page's own
`EVT_AFTER_PAINT`, so a label with no albums shows only "No albums". Paragraph breaks in
`about.txt` are not kept.
