/* The listening log (patch/listens.c): what the scrobble poll hears, whatever the Scrobbling switch says. Called only from patch/scrobble.c.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#pragma once

void lg_track(
    void *t,
    unsigned
        len); /* a new play of track t began (sc_begin, and a restart under SC_SLACK_S); copies what it needs, no I/O */
void lg_heard(unsigned s); /* s seconds of the current play actually heard (the same s added to sc.heard) */
void lg_poll(
    void *t); /* once per poll that reached the player, after accounting; the only lg_* entry that may do I/O */
