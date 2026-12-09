/* The listening log (patch/listens.c): what the scrobble poll hears, whatever the Scrobbling switch says. Called only from patch/scrobble.c.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#pragma once

#include "covercache.h" /* CARD_DIR */

#define LG_SITTINGS 4 /* sittings kept; the least recently heard goes first */
#define LG_SITTING_MS 1800000u /* 30 min */
#define LG_TRACKS 64 /* lengths learnt per sitting (track key + seconds) */
#define LG_FIELD 256 /* bytes kept of folder, album, artist */

#define LG_LOG CARD_DIR "/listens.log"
#define LG_HEADER "#M1PLUS-LISTENS/1\n"
#define LG_PENDING 4 /* H lines waiting for a set clock */

unsigned lg_key(const char *title); /* FNV-1a of the ASCII-lowercased title, never 0 */
/* s in the log's form into d (LG_FIELD bytes): a tab, CR or LF a space, cut at LG_FIELD - 1 bytes on a UTF-8 character boundary. The H lines, seen, the snapshot and
 * lg_find all key this form. */
void lg_norm(char *d, const char *s);

/* a new play of track t began (sc_begin with len 0, and a restart under SC_SLACK_S with the player's length); RAM only, no call */
void lg_track(void *t, unsigned len);
/* s seconds of the current play actually heard (the same s added to sc.heard); RAM only, no call */
void lg_heard(unsigned s);
/* once per poll that reached the player, after accounting, with the length the player reports (0 none yet); the only lg_* entry that may do I/O, and only with
 * the kill switch off (the poll checked it). A new album's sitting costs one getMusicByAlbum and one durations read here. */
void lg_poll(void *t, unsigned len);
/* the log exists with its header (#M1PLUS-LISTENS/1 and #SINCE <now>; made now, and only with the card mounted, the kill switch off and a set clock); 1 when it is there, 0 not.
 * The heard event's line is written by lg_poll (its own open, write, fsync, close; the header with the first line of an empty file). */
int lg_log_open(void);
/* the heard event fires once per sitting, at the poll the rule is met: its H line is queued here and written at that poll (or, with the clock unset, at the first
 * poll after it is set), and it makes the Love offer below */

/* ---- The view: the log and Onpu's snapshot read into one table by album title (lg_key), for the pages that show it (patch/listens.c, docs/modules/listens.md) */
#define LG_ONPU CARD_DIR "/listens-onpu" /* Onpu's snapshot: read here, never written */
#define LG_READ_MAX 1048576 /* bytes read per file; listens.log: its newest 1 MiB (header read apart) */
#define LG_TABLE_MAX 4096 /* albums in the view */

typedef struct {
    unsigned key, first, last, times, mark_t; /* first and last heard (0 never), times heard, the mark's time */
    char mark; /* 'H', 'U' or 0 */
} lg_rec_t;

void lg_acquire(void); /* a page holds the view (refcount) */
void lg_release(void); /* the last release frees it */
int lg_view(void); /* re-read when either file's size or mtime moved; the entry count (0 when off / none) */
const lg_rec_t *lg_find(const char *title); /* the library's title (lg_norm here); NULL: never heard or marked */
unsigned lg_since(void); /* #SINCE, 0 when no log */

/* ---- Love: the offer to make an album a favourite after its first full listen (patch/listens.c, docs/modules/listens.md). Made at the heard event of a sitting whose
 * album was unheard when it began (uh_is) with no heard record (lg_find), and is not a favourite. One offer at a time: every heard event replaces it. RAM only. */
#define LOVE_NONE 0
#define LOVE_OFFER 1
#define LOVE_DONE 2
#define LOVE_DONE_MS 1500u /* the filled heart shows this long, then the pill goes */
/* The pill's state for the track now current (mb_track_key, the key the poll binds each play by; 0 none). The offer lives through k0 (the play at the heard event)
 * and the next play the poll binds (k1), lit or dark; a third play ends it for good. love_state only reads: OFFER for k0 or k1, NONE for any other key; it expires
 * LOVE_DONE. Makes no call while offering (no file, no kill-switch check). */
int love_state(unsigned track_key);
/* favalbums_toggle(album, album artist) once: 1 added (LOVE_DONE follows), 0 nothing (no offer, already a favourite, the kill switch, the write failed). */
int love_tap(void);
