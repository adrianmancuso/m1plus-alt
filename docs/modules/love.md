# Love

**Sources:** `love_state` / `love_tap` in `patch/listens.c` and `patch/listens.h`; the pills in
`patch/npchips.c` (`love_look`, `love_shown`, Now Playing) and `patch/minibar.c` (`mb_love`);
`tools/mod_nowplaying.py` (`love_pill`), `tools/pod_ui.py` (`mb_love`), `tools/mod_icons.py`
(`np_heart`, `np_heart_on`); `NC_LOVE_W`, `MB_LOVE_W` in `offsets.inc`.
**Tests:** `test/pod/listens.py`, `test/pod/npchips.py` (`love_tests`), `test/pod/minibar.py`
(`love_tests`), `test/pod/assets.py`.
**Preview:** `tools/preview/preview_nowplaying.py` (`love=offer|done`), `tools/preview/preview.py`
(`minibar-love-offer.png`, `minibar-love-done.png`).

When an album is heard for the first time, the M1 offers to make it a favourite: a ♥ Love pill on
Now Playing and on the mini player. Album identity and the heard event are the listening log's
([listens](listens.md)).

## Offer

- **Fresh:** worked out once, when the sitting starts (where that start's I/O already is). The
  album is fresh when `uh_is` says it is unheard ([unheard](unheard.md)) and the view has no heard
  record for it (`times > 0` or mark `H`). An album marked unheard after it was heard is not fresh.
  One view hold covers both; the heard event itself does no extra I/O for it.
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
| `LOVE_NONE` | 0 | hidden and insensitive |
| `LOVE_OFFER` | 1 | outline heart and "Love": `#FFFFFF2E` with white text |
| `LOVE_DONE` | 2 | filled heart: white with `#111111` text |

## Pills

Both pages ask `love_shown(mb_track_key(track))` from their existing page timers and apply only a
change (`love_look` sets the colours and the heart). A tap calls `love_tap` only on `LOVE_OFFER`,
then shows the state it left. "Love" is English in every language.

- **Now Playing** (`patch/npchips.c`): `np_love` is a 96 x 44 button first in the playlist chip row
  at x 28, holding the 30 px pill `np_love_t` and the 16 px heart `np_love_i`. While it shows the
  chips flow after it (`chip_layout(..., lead=CHIP_LOVE_W + CHIP_GAP)`), and the row shows for the
  pill alone when there are no playlists, then without "+". It applies where the chips do: a local
  song file, never a podcast episode, stream or the radio
  ([Now Playing](nowplaying.md#playlist-chips)).
- **Mini player** (`patch/minibar.c`): `pod_mb_love` is an 80 x 27 button at card (60, 29), in the
  artist line's place, holding a 20 px pill `pod_mb_love_t` and the heart `pod_mb_love_i`. While it
  shows the artist label is hidden (it stays insensitive). The tap is the pill's own, so it never
  opens Now Playing; the title and the rest of the card still do. Never while a station owns the bar
  ([mini player](minibar.md)). Its target is the artist band (80 x 27), an exception to the 44 px
  rule, because the 56 px bar's top band belongs to the title; Now Playing has the full-size pill.
- A page whose asset lacks the three widgets shows no pill; the chips and the bar work as before.

## Constraints

- `love_state` is RAM only and does not check the kill switch. `love_shown` asks `home_off()` only
  while the state is not `LOVE_NONE` and hides the pill under `/mnt/mmc/m1plus-off`, including an
  offer made before the switch went on. `love_tap` checks `home_off()` itself.
- No hook, no paint or main-loop work: the pages' existing ticks and click events drive it. Nothing
  is read at boot.
- Bluetooth and `hciplayer` are untouched.
