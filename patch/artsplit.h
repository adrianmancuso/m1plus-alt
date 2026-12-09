/* Artist split: one artist field naming several artists ("A feat. B", "A; B") listed under each name (docs/modules/artists.md "Separators" and "Split index").
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * On by default (the file below absent or empty). Off ("0", "o<n>"), nothing here is called and every page runs the stock queries as before. On, the Artists page's rows are built from the library's songs
 * (as_rows), and an artist row it made (as_is_row) is answered from the songs instead of the stock queries keyed on the whole field: its albums (as_albums), its songs (as_fill, as_load),
 * an album's tap (as_open_album) and its play (patch/songops.c so_play_own).
 */
#pragma once
#include "common.h" /* m1_split_opts */

#define AS_FILE \
    "/mnt/data/m1plus/library-artist-split" /* missing, empty or "1": on with M1_SPLIT_DEFAULT; "0": off; "m<decimal>": on with that M1_SPLIT_* mask (0: splits nothing); "o<decimal>": off, keeping that mask */
#define AS_EXCEPTIONS \
    "/mnt/mmc/artist-exceptions.txt" /* the card's own never-split names, one a line (blank lines and lines starting with # skipped), added to the built-in list */
#define AS_MARK 0x41535031 /* REC_CLASS of a row as_rows made ("ASP1"): stock rows leave it 0 */

#define AS_SEPS 10 /* the separators the page lists: M1_SPLIT_* bits 0 .. 9 */
#define AS_ALL ((1u << AS_SEPS) - 1)

/* The separators the setting asks for (M1_SPLIT_* bits), 0 when it is off. */
unsigned as_mask(void);
/* Settings > Library > Split Artists: the switch (1 on), its toggle, separator k's state and its toggle (the new state, -1: not saved, unchanged). */
int as_setting(void);
int as_toggle(void);
int as_sep(int k);
int as_sep_toggle(int k);
/* What the split's answers are made from (as_state): the library database's three files (database.db, -wal, -journal: size, mtime, nanoseconds, inode each), whether database.db could
 * be stat'ed (only then is an answer kept), the labels table's and the exceptions file's state, the labels' clears and the setting (on, mask). */
#define AS_LIBW 13 /* the library's words (the three files and the flag) */
#define AS_SIG (AS_LIBW + 11)
#define AS_RSIG \
    (AS_SIG + 2) /* as_rows_sig's: AS_SIG, then the songs' count and hash (their paths and artist fields, in order) */
/* The Artists page's rows (a deque of stSongInfo the caller destroys, one per distinct name, the "Unknown Artist" row, id -1, last), or NULL when there are no songs or no memory. A file's
 * names are its name tags' track side (patch/labels.h lb_names), else its artist field split; an artist's songs, albums and Look up artist follow the same rule. */
void *as_rows(void);
/* as_rows, sig (AS_RSIG words) filled with what the rows were made from (taken before the songs are read). */
void *as_rows_sig(unsigned *sig);
/* Rows as_rows_sig made at sig against the inputs now: 1 the same rows (sig brought up to date), 0 different (made again), -1 not known (sig not kept: compare a new build). Unchanged inputs
 * cost a few stat calls; a library database written since (a play) costs one song query and a hash of the songs' paths and artist fields. */
int as_rows_same(unsigned *sig);
/* A one-row deque (the caller destroys it) holding the row of a file's first name (its name tags' track side, else its artist field: the index's rule), or NULL when the setting is off or the
 * file has no name. path may be NULL (the field alone). */
void *as_first_row(const char *field, const char *path);
/* The album page's artist names (at most 8, each once by artist key) into out (size bytes), each ended by a NUL: the file's name set's album side (ALBUMARTISTS), else its track side
 * (ARTISTS), else the field split as the sections split it (the setting's separators and the comma). The count; 0 when the setting is off or there is no name. path may be NULL. */
int as_album_names(const char *field, const char *path, char *out, unsigned size);
/* A one-row deque (the caller destroys it) holding the split row of `name` (as as_rows makes it), or NULL for a blank name or no memory. */
void *as_name_row(const char *name);
/* 1 when the record is a row as_rows made. */
int as_is_row(void *rec);
/* The row's name and whether it is the Unknown Artist row. */
const char *as_row_name(void *row, int *unknown);
/* The artist's songs into *pdeq_showlist (replacing what it held) the way a stock class query leaves them; returns the count (0: none, the list is then empty). The browsing record is untouched. */
int as_fill(const char *name, int unknown);
/* as_fill after the stock queries that set the browsing record to the artist's songs (songs_artist_list's contract): the list is in *pdeq_showlist, good until the next query; NULL when none. */
void *as_load(void *row);
/* The artist's albums for coverflow_artist_albums: library album rows (cc_albums order) holding at least one of the songs, then the All songs record always last (counted when keep_card and two or more albums, or none; else kept past the count as the stock list does); keys by cc_album_key. */
int as_albums(void *row, int keep_card, void **albums, unsigned **keys);
/* The album page on album `index` of as_albums: the library album's own page (cc_open_album on the Albums list). -1 when it is not there. */
int as_open_album(void *row, int index);

/* The artist page's sections, in display order (an album is placed by the first match of Albums, Collaborations, Groups, Also known as, Appears on). */
enum { AS_SEC_MEMBERS, AS_SEC_ALBUMS, AS_SEC_COLLAB, AS_SEC_APPEARS, AS_SEC_GROUPS, AS_SEC_AKA, AS_SEC_ALL, AS_NSEC };
#define AS_STAMP \
    (AS_SIG + \
     6) /* as_sect_t.stamp: as_state, groups.txt's state, the library album rows' count and cover keys hashed in order */
typedef struct {
    void *
        albums; /* a deque of n stSongInfo copies: the Members records, then each section's library album rows in cc_albums order, then the All Songs record */
    unsigned *keys; /* per row: cc_album_key, 0 for the Members and All Songs records */
    unsigned *lrow; /* per row: the cc_albums row, (unsigned)-1 for the Members and All Songs records */
    unsigned *
        years; /* per row: the earliest year tag (1000..2999) among all the album's songs (cc_album_years' rule), 0 none */
    unsigned char *sec; /* per row: its AS_SEC_* */
    unsigned n;
    char **
        members; /* a group's members with a library artist row, in groups.txt order (at most GR_PER): the library's spelling of each */
    unsigned nmem;
    unsigned stamp[AS_STAMP]; /* what it was made from (as_sect_same) */
} as_sect_t;
/* 1 when sections made at st are what as_sections would make now for the same name (st brought up to date), or the album list cannot be read (cc_list_failed: the page keeps them); 0 when
 * they must be made again. Unchanged inputs cost a few stat calls; a library database written since (a play), or one that does not stat, costs the album query and a hash of their keys. */
int as_sect_same(unsigned st[AS_STAMP]);
/* The artist `name`'s page by sections, built from the library's album rows, its songs and the per-file name tags (patch/labels.h lb_names), whatever the Split Artists setting. A Members
 * record is an artist row as as_rows makes it (REC_CLASS AS_MARK, REC_ID 1 + its index, the name as REC_TITLE and REC_ARTIST). n, or -1 for a blank name (Unknown Artist), no memory or a
 * failed list: *out is then empty and the caller keeps the flat coverflow_artist_albums. */
int as_sections(const char *name, as_sect_t *out);
void as_sect_free(as_sect_t *s);
/* A display order (order[i]: the row at position i, a permutation of 0..n-1, a sort's result) partitioned by section, stably: the Members first, each section's albums in the sort's order, the
 * All Songs record last. The Members and All Songs records keep their row order. The Albums page and Cover Flow share it. */
void as_sect_order(unsigned *order, const unsigned char *sec, unsigned n);
/* 1 when the page of the artist record `rec` from the stock class `scope` is built by sections (as_sections): an Artists row (stock or split) in the Artists view, not Unknown Artist; a
 * composer's page and every page in the Album Artists view (ARTIST_TYPE 1) keep the flat list. The Albums page and Cover Flow share it. */
int as_sectioned(void *rec, unsigned scope);
