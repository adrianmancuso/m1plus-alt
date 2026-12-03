# Shelves

**Sources:** `patch/shelves.c`, `patch/shelves.h` (prefix `sh_`), the Shelves mode of
`patch/playlists.c` (`playlists_open_shelves`), the shelf page in `patch/albums.c`
(`albums_open_shelf`), `tools/pod_pages.py` (`PL_SHELVES`), `tools/pod_i18n.py`.
**Tests:** `test/pod/shelves.py`, `playlists.py`, `albums.py`, `menu.py`.

A shelf is a list of albums made in Onpu and sent to the card as an `*.m3u8` file. The Shelves page
lists them; a shelf opens as an Albums page of its albums, in the shelf's order. Read only: nothing is
written.

## Reader

- **Source:** `*.m3u8` (any case) directly in `/mnt/mmc/Music` (`SH_DIR`), not recursive. Dot-files
  are skipped. A file is a shelf when its first 4096 bytes (`SH_HEAD`) hold `#ONPU-SHELF:`. Files over
  262144 bytes (`SH_FILE_MAX`) are skipped. At most 64 shelves (`SH_MAX`), kept in name order
  (case-insensitive, then bytes); at most 512 albums (`SH_ALBUMS_MAX`) per shelf.
- **Name:** the `#PLAYLIST:` line, else the file name without the extension.
- **Albums:** entries (paths relative to `SH_DIR`, or absolute) are grouped by folder. A group
  becomes the library album named by its first entry that the library knows (the song row's album
  title); a group with none counts as missing (`sh_missing`), as do albums past the 512.
- **Re-read:** `sh_read` runs when the Shelves page or a shelf page opens and when either returns to
  the foreground. It lists the folder and stats each candidate every call, but re-parses only when
  the signature (folder mtime, and per candidate its name hash, size and mtime) changed. A re-parse
  reads the library's song list once (only when a shelf has entries), indexed by path hash, and
  frees it before returning. `sh_gen` moves on every re-parse; pages rebuild when it moved.
- **Memory:** heap only, held while a page holds it (`sh_acquire`/`sh_release`) and freed by the last
  release. Nothing runs at boot.
- **Kill switch:** with `/mnt/mmc/m1plus-off` nothing is read and the Shelves page is empty.
- **Cover keys:** `sh_key` asks `cc_album_rep_key` lazily, one query per album, and keeps the result.

## Menu item

Shelves is menu item 26 (saved character `r`), in the Extras Library group after Labels, hidden by
default ([menu](menu.md)). Its row runs `ACT_PLAYLISTS` with `PL_SHELVES`. Icon `pod_ic_shelves`
(Lucide `gallery-horizontal`).

## Shelves page

The Playlists page in `pl.shelves` mode ([playlists](playlists.md#shelves-mode)): large title
"Shelves", a row or tile per shelf with its name and "N albums" and a mosaic of its first albums'
covers. Grid or List is the Playlists page's saved view (one shared file). The "..." card offers
the views only; the shelves stay in name order. No list-plus button, select mode or Now Playing
capsule. Empty: "No shelves. Send a shelf from Onpu to this card." A tap opens the shelf page.

## Shelf page

`albums_open_shelf(name)` opens the Albums page on the shelf's albums ([albums](albums.md)):

- The last-used Albums view (grid or list) with the shelf's own order, whatever the saved sort.
- The shelf's name as the large title, a count line "N albums" and, when some are missing,
  " · N albums aren't on this card" (singular "1 album isn't on this card"), then Play.
- Play queues the whole shelf album by album in the shelf's order. No Shuffle, no Cover Flow, no A-Z
  rail; the "..." card offers the views only.
- Opening an album from the shelf makes the shelf the Next Albums source ([nextalbum](nextalbum.md)).
- The shelf is found again by name after every `sh_read`; a shelf that is gone leaves the page open with no albums (count line "0 albums").
