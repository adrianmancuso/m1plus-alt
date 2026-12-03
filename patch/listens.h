/* The listening log (patch/listens.c): what the scrobble poll hears, whatever the Scrobbling switch says. Called only from patch/scrobble.c.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#pragma once

#define LG_SITTINGS 4 /* sittings kept; the least recently heard goes first */
#define LG_SITTING_MS 1800000u /* 30 min */
#define LG_TRACKS 64 /* lengths learnt per sitting (track key + seconds) */
#define LG_FIELD 256 /* bytes kept of folder, album, artist */

unsigned lg_key(const char *title); /* FNV-1a of the ASCII-lowercased title, never 0 */

/* a new play of track t began (sc_begin with len 0, and a restart under SC_SLACK_S with the player's length); RAM only, no call */
void lg_track(void *t, unsigned len);
/* s seconds of the current play actually heard (the same s added to sc.heard); RAM only, no call */
void lg_heard(unsigned s);
/* once per poll that reached the player, after accounting, with the length the player reports (0 none yet); the only lg_* entry that may do I/O, and only with
 * the kill switch off (the poll checked it). A new album's sitting costs one getMusicByAlbum and one durations read here. */
void lg_poll(void *t, unsigned len);
/* the heard event fires once per sitting, at the poll the rule is met: Task 3 writes the line, Task 8 makes the offer */
