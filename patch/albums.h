/* The Albums page (patch/albums.c) for callers that open it on a library source (patch/libsrc.h).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#pragma once
#include "libsrc.h"

/* The page on src's albums: artist NULL every album, else src's artist record (the caller keeps it) and that artist's. NULL or &lib_stock is the stock page. 0 once up, -1 window did not open, -2 asset not ours. */
int albums_open_src(const lib_src_t *src, void *artist);

int albums_open(void); /* Albums, our page in the mode used last (grid or list) */
/* 0 once up, -1 when the window will not open, -2 asset not ours */
int albums_open_artist(void *artists, unsigned index, unsigned scope);
int albums_open_label(
    const char *
        name); /* a record label's albums (patch/labels.h; the name is copied): 0 once up, -1 when the window will not open */
/* An album page's label tap (`over` its window): our open page swaps in place onto the label (Back returns) and comes over `over`, which closes; else albums_open_label. 0 once shown, -1 not. */
int albums_show_label(const char *name, void *over);
/* An album page's artist tap (`over` its window): the artist's albums, Split Artists on its split row, else the stock row of that name; our open page swaps in place as albums_show_label does.
 * 0 once shown, -1 not (nothing opened, `over` stays), -2 the new page's asset is not ours (it backed out; nothing else opens, `over` stays). */
int albums_show_artist(const char *name, void *over);
/* An Onpu shelf's albums (patch/shelves.h; the Shelves page's tap), by the shelf's name, in the shelf's order (our open page closes first): 0 once up, -1 if it could not open, -2 if the asset is not ours. */
int albums_open_shelf(const char *name);
#define AL_UNHEARD 1 /* ACT_ALBUMS's arg for the Unheard page (tools/pod_pages.py AL_UNHEARD); 0 is the Albums page */
/* The Unheard page (patch/unheard.h; the menu's Unheard row): the unheard albums, waiting longest first (our open page closes first): 0 once up, -1 if it could not open, -2 if the asset is not ours. */
int albums_open_unheard(void);
