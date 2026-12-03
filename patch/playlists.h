/* The Playlists page (patch/playlists.c, docs/modules/playlists.md). */
#pragma once
#include "libsrc.h"

/* The Playlists page over a library source: the grid (mosaics of the tracks' covers via src->cover, "N tracks") from src->list(LS_PLAYLISTS, NULL), a tap on a playlist opens its page
 * (songs_open_src_in, the Songs page of its tracks) or, if that does not open, plays it in order through so_play_src. Read-only for a non-stock source: no list-plus button (New Playlist, Import, Export, Delete Playlists,
 * Clean Up). A change of src->gen() reads again. src NULL or &lib_stock is playlists_open (today's page). 0 once up, < 0 where the window did not open. */
int playlists_open_src(const lib_src_t *src);

int playlists_open(void); /* Playlists, a grid of mosaics of each playlist's covers */

#define PL_SHELVES \
    1 /* ACT_PLAYLISTS's arg for the Shelves page (tools/pod_pages.py PL_SHELVES); 0 is the Playlists page */
/* The Shelves page: the same grid over Onpu's shelves (patch/shelves.h; a tile per shelf, "N albums", a mosaic of its albums' covers), read-only (no list-plus button, the "..." card has Grid / List),
 * a tap opens the shelf's Albums page (albums_open_shelf). The shelves are read on open and when the window comes back to the front. 0 once up, < 0 if the window did not open (no stock fallback). */
int playlists_open_shelves(void);
int playlists_pick(void); /* the page in pick mode; 0 open, < 0 not */
