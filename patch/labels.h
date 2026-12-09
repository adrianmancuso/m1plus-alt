/* Record labels: each file's label tag, read from the file and kept on the card by path hash (docs/modules/labels.md).
 *
 * The stock database has no label column, so the label is read from the file itself on the shared worker: FLAC and Ogg (Vorbis, Opus)
 * Vorbis comments LABEL, ORGANIZATION, PUBLISHER; MP3 ID3v2.2-2.4 TXXX:LABEL, TPUB (TPB); MP4 (M4A)
 * ----:com.apple.iTunes:LABEL, ORGANIZATION, PUBLISHER. In the same visit it reads the artist names (ARTISTS, ALBUMARTISTS, ALBUM ARTISTS; the
 * single-value ALBUMARTIST, ALBUM ARTIST, TPE2 and aART below them) as a name set. The reader uses only open, read, lseek and close,
 * reads at most LB_READ bytes of one block or frame and skips the rest (pictures) by seeking. The table follows the durations table
 * (patch/durations.h): entries {key, size, label, set} sorted by key, a changed size read again, a pass that drops the files nobody named.
 */
#pragma once
#include "covercache.h"

#define LB_FILE CARD_DIR "/labels"
#define LB_TMP CARD_DIR "/labels.tmp"
#define LB_MAX 128 /* a label's bytes with its NUL; a longer one is cut at a character boundary */
#define LB_READ 65536 /* the most of one comment block, Ogg packet or ID3 frame read */
#define LB_MAX_ENTRIES 200000 /* a table of more is refused (and rebuilt) */
#define LB_DIR \
    "/mnt/mmc/Labels" /* a label's own folder: LB_DIR/<label>/logo.jpg|jpeg|png and about.txt (names ASCII case aside) */
#define LB_ABOUT 1024 /* the about text's bytes read */
#define LB_MAX_LABELS 8192 /* distinct labels; a file with a new label past this reads as none */
#define LB_MAGIC 0x334c314du /* "M1L3": the table with name sets ("M1L2" and older tables are rebuilt) */
/* A file's name set: the track side (ARTISTS) and the album side (ALBUMARTISTS, ...), "track\x1ealbum", a side's names joined by \x1f. An empty
 * side has no tag. A side with a leading \x1d is one value to split at page time (a single-value tag, or a multi-value tag with one value). */
#define LB_NAMES 384 /* a set string's bytes with its NUL */
#define LB_NAME 127 /* the longest name; a side with a longer one is stored empty */
#define LB_PER 8 /* names per side; a side with more is stored empty */
#define LB_MAX_SETS 16384 /* distinct sets; a file with a new set past this (or past LB_SET_POOL bytes) has none */
#define LB_SET_POOL (1u << 20)
#define LB_SEP_SIDE '\x1e'
#define LB_SEP_NAME '\x1f'
#define LB_SPLIT '\x1d'

typedef struct {
    unsigned key; /* lb_key(path) */
    unsigned size; /* the file's size when read */
    char label[LB_MAX]; /* "" = read, no label (not read again until the size changes) */
    char names[LB_NAMES]; /* the name set, "" = none */
} lb_add_t;

unsigned lb_key(const char *path);
/* The worker's read: path's label into label (trimmed, at most lsize - 1 bytes, UTF-8), its name set into names ("" when none; nsize 0: not
 * written); the label's length, 0 when it has none or cannot be read. The file's reads do not depend on names. */
int lb_probe(const char *path, char *label, unsigned lsize, char *names, unsigned nsize);
/* The table on the card is of this build's format (a missing or older one: the Home pass reads the library again). */
int lb_current(void);
/* The table is read on the first acquire and dropped from view on the last release. A table that matched the file (its size, mtime and inode) is kept unseen (at most LB_KEEP_MAX bytes)
 * and taken back by the next first acquire while the file's state is the same and nothing changed it in memory (lb_version); anything else reads the file. */
void lb_acquire(void);
void lb_release(void);
/* The table is held and has entries (a missing, empty or unreadable file has none): a NULL lookup then means the path has no entry. */
int lb_ready(void);
/* path's label when its entry has this size ("" = it has none); NULL when there is no entry or the size differs (it must be read). */
const char *lb_file(const char *path, unsigned size);
/* A track record's label: as lb_file for its file's size; NULL when not read yet (*size, when given, the size to read it with). */
const char *lb_song(void *rec, unsigned *size);
/* The entries merged in (a key already there replaced, the last of equal keys wins) and the file written; 0, or -1 when it could not be written. */
int lb_merge(const lb_add_t *add, unsigned n);
/* lb_merge of the entries get gives for i = 0 .. n-1 (0: no entry at i), asked one at a time into one lb_add_t: the caller need not hold them all. */
int lb_merge_by(unsigned n, int (*get)(void *ctx, unsigned i, lb_add_t *e), void *ctx);
/* A pass over the library, as dur_pass_*: the entries nobody named dropped (nothing when no song was named). */
void lb_pass_begin(void);
void lb_pass_seen(const char *path);
unsigned lb_pass_end(void);
int lb_has(const char *path); /* an entry for path, any size */
/* The distinct labels some entry names (acquired): lb_count of them, lb_name(i) for 0 <= i < lb_count, in no particular order. */
unsigned lb_count(void);
const char *lb_name(unsigned i);
/* path's label (acquired), any size; NULL when it has none or no entry. */
const char *lb_path(const char *path);
/* path's name set (acquired), any size; NULL when it has none or no entry. */
const char *lb_names(const char *path);
/* path's album side (acquired): the text after LB_SEP_SIDE (a leading LB_SPLIT skipped), its names joined by LB_SEP_NAME, NUL-ended, valid while the table is held; NULL when it has
 * none. */
const char *lb_album_side(const char *path);
/* lb_album_artist's out: a side of LB_PER names with ", " and " & " between them */
#define LB_ALBUM_ARTIST (LB_NAMES + 2 * LB_PER)
/* An album side (lb_album_side) as shown: the names joined "A", "A & B", "A, B & C" (a side of one value as it is) into out, cut to size - 1 bytes at a character boundary and never
 * inside a separator; strlen of the whole join is lb_album_len(side). Returns out. */
const char *lb_album_join(const char *side, char *out, unsigned size);
unsigned lb_album_len(const char *side);
/* The artist an album row (a local library row: REC_PATH its first track) shows (docs/modules/labels.md "Album artist"): its first track's album side (acquired), joined by
 * lb_album_join into out; else (no entry, no album side, a table not held) the row's REC_ARTIST. Returns out or that field. */
const char *lb_album_artist(void *rec, char *out, unsigned size);
/* The two labels are one (ASCII case aside): the Labels page lists them once and a label's albums take either. */
int lb_same(const char *a, const char *b);
/* The labels (acquired) as a new deque of class rows (REC_TYPE 4, REC_ID -3 - i, REC_TITLE lb_name(i), copied): the Labels page's rows and Search's. NULL when there is none,
 * more than max, or no memory. */
void *lb_rows(unsigned max);
/* The label's folder under LB_DIR (ASCII case aside): its logo as a file:// url into logo, its about text (at most asize - 1 bytes, line ends and runs of white space as one space,
 * a character the cut splits dropped) into about; "" for what is missing. */
void lb_extras(const char *label, char *logo, unsigned lsize, char *about, unsigned asize);
void lb_clear(void); /* the file deleted and the table in memory emptied */
unsigned lb_epoch(void); /* counts the clears */
unsigned lb_version(void); /* counts the clears and the changes made in memory (a merge, a pass that dropped entries) */
