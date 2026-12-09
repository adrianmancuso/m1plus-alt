# Unheard

**Sources:** `patch/unheard.c`, `patch/unheard.h` (prefix `uh_`); the page in `patch/albums.c`
(`albums_open_unheard`, `AL_UNHEARD`); the Continue Playing mode in `patch/nextalbum.c`
(`na_unheard`); `tools/pod_pages.py`, `pod_i18n.py`, `mod_icons.py` (`hourglass`).
**Tests:** `test/pod/unheard.py`, `test/pod/albums.py`, `test/pod/nextalbum.py`
(`unheard_setting_tests`, `unheard_chain_tests`).

An album is unheard when it came to the card after the listening log began and has not been heard
since. The M1 records when it first saw each album in `seen`, and the listening view
([listens](listens.md)) says what was heard.

## The seen record

`seen` is under `CARD_DIR` (`/mnt/mmc/.m1plus`), appended by the M1: `<unix time>\t<title>` per line.
A title is the log's: tabs, CR and LF become spaces and it is cut at `LG_FIELD - 1` bytes, so its key
(`lg_key`) is the view's.

- **`uh_update()`** reads `seen`, makes `listens.log` when there is none (`lg_log_open`, so
  `#SINCE`), asks the library's album list once (as `na_end` does) and appends each title `seen`
  lacks in one write. The time is now; the first time (`seen` holds nothing) it is `#SINCE`, so the
  library that was there is never unheard. Titles appended within `UH_GRACE_S` (24 h) of `#SINCE`
  are also stamped `#SINCE`, so a library still being scanned is not new. It returns 1 when done
  and 0, appending nothing, with the kill switch, no card, an unset clock (before `SC_CLOCK_MIN`), no
  `#SINCE` or no album list. With nothing new there is no write. A last line cut short by a power
  loss gets its newline first.
- **Caps:** `UH_MAX` (8192) titles and `UH_READ_MAX` (1 MiB) read. A `seen` at either cap is still
  listed, and nothing more is appended to it. A title twice in `seen` takes its first line.

## The rule

Unheard: first seen after `#SINCE`, and the view has no record of the album, or it was never heard
and not marked heard, or it is marked unheard after the last time heard.

- **`uh_list(keys, titles, max)`** returns the unheard albums, waiting longest first (time first
  seen, then title by `cc_nocase`). The titles stay valid until the next `uh_list` or `uh_free()`.
  **`uh_is(title)`** answers for one. Neither queries the database. Both read `seen` again and hold
  the view only while they run; a caller that also calls `lg_find`, or calls `uh_update` and
  `uh_list` together, holds it with `lg_acquire`.
- **`uh_key(title)`** is the key `uh_list` gives a library album title (the same normalising).

## The page

The Unheard page is the Albums page's ([albums](albums.md)). The menu's Unheard row (id 27, key
`s`, `ACT_ALBUMS` with `AL_UNHEARD`, Library group after Shelves, hidden by default) opens it. It
lists the library albums that are unheard, waiting longest first.

## Continue Playing

Settings > Playback > Continue Playing > **Unheard** appends the album that has waited longest at
the end of a queue an album page started ([Continue Playing](nextalbum.md#unheard)).

## Constraints

- **Unheard needs a log** (Ruling 8). The rule needs `#SINCE`, so when `seen` is first made and
  there is no `listens.log`, the log is made with its two header lines then: on the Unheard page or
  at an Unheard queue end, never at boot. A card whose owner opened Unheard but never finished an
  album has an empty log.
- Nothing is read or written at boot, with the kill switch on, or with no card.
