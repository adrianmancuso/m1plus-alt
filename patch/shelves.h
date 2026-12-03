/* Shelves: Onpu's shelf files on the card, read as lists of library albums (patch/shelves.c).
 *
 * A shelf is a *.m3u8 in SH_DIR (any case, not recursive, ._ files skipped) whose first SH_HEAD bytes hold a line #ONPU-SHELF:<id>. Its name is
 * the #PLAYLIST: line, else the file name without the extension. Its entries (paths relative to SH_DIR, or absolute) are grouped by folder and
 * each group becomes the album its first entry in the library names (the song row's album title). Read only: nothing is written.
 */
#pragma once

#define SH_DIR "/mnt/mmc/Music"
#define SH_MAX 64
#define SH_FILE_MAX 262144
#define SH_HEAD 4096
#define SH_ALBUMS_MAX 512 /* albums kept per shelf; the rest count as missing */
void sh_acquire(void); /* a page holds the data (refcount) */
void sh_release(void); /* the last release frees everything and forgets the signature */
int sh_read(void); /* re-read if the signature changed; the shelf count (0 when off, empty or failed) */
unsigned sh_gen(void); /* bumped by every re-parse (pages rebuild when it moved) */
unsigned sh_count(void);
const char *sh_name(unsigned i); /* shelves in name order (cc_nocase, then byte order) */
unsigned sh_albums(unsigned i); /* albums present, shelf order */
unsigned sh_missing(unsigned i); /* album groups not on the card */
const char *sh_title(unsigned i, unsigned a); /* the album title (the song row's REC_ALBUM) */
unsigned sh_key(unsigned i, unsigned a); /* cc_album_rep_key(title), computed on first call and kept; 0 unknown */
int sh_find(const char *name); /* the index of the shelf with that name (exact bytes), -1 none */
int sh_has(unsigned i, const char *title); /* the album's position on shelf i (cc_nocase), -1 none */
/* Out-of-range arguments return 0 / "" / -1. */
