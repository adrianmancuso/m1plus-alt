/* Unheard (patch/unheard.c, docs/modules/unheard.md): the card's record of when each album was first seen, and the albums that came after the listening log began and
 * have not been heard.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#pragma once

#include "covercache.h" /* CARD_DIR */

#define UH_SEEN CARD_DIR "/seen" /* "<unix time>\t<title>\n" per album, appended */
#define UH_MAX 8192 /* titles kept from seen; more are ignored (and none is appended) */
#define UH_GRACE_S \
    86400 /* titles appended this soon after #SINCE are stamped #SINCE: a library still filling is not new */
#define UH_READ_MAX 1048576 /* bytes of seen read; a longer file counts as full */

/* Reads seen and appends the library's titles it does not have (one album-list query): with the time now, the first time (seen holds nothing) with #SINCE. Makes
 * listens.log (its #SINCE) when there is none. 1 when done, 0 with the kill switch, no card, an unset clock, no #SINCE or no album list; nothing is appended then. */
int uh_update(void);
/* The unheard albums, waiting longest first (seen time, then title by cc_nocase): up to max keys (lg_key) and titles. The titles stay valid until the next uh_list or
 * uh_free; the count. */
unsigned uh_list(unsigned *keys, const char **titles, unsigned max);
int uh_is(const char *title); /* 1: unheard */
unsigned
uh_key(const char *title); /* the key uh_list gives a library title (seen's normalising, then lg_key); 0 for none */
void uh_free(void); /* the titles uh_list gave */
