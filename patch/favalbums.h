/* Favourite Albums (patch/favalbums.c, docs/modules/favalbums.md): the list file, the library check, the Albums page's Show filter and the Home shelf.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#pragma once

/* The list. An album is its title, ASCII case aside (the stock album list has one row per title, NOCASE); its artist (the library row's) only
 * names its cover. Every call reads the file again: nothing is kept between calls. */
int favalbums_has(const char *album); /* 1 when the album is a favourite */
int favalbums_toggle(const char *album,
                     const char *artist); /* added at the front 1, removed 0, -1 nothing done (no title, no memory, the write failed) */

/* A copy of the list to walk (NULL: no memory; a missing or bad file is an empty list), newest first. */
void *favalbums_load(void);
unsigned favalbums_count(const void *l);
const char *favalbums_album(const void *l, unsigned i);
const char *favalbums_artist(const void *l, unsigned i);
int favalbums_find(const void *l, const char *album); /* the entry with that title (ASCII case aside), -1 none */
void favalbums_free(void *l);

/* The library check: the library's album rows (cc_albums, from a page in front) give each entry its row's artist (the file is written when
 * one changed) and mark the entries the library lacks; the shelf is refreshed. favalbums_present: 0 for an album the last check did not find
 * (1 before any check). */
void favalbums_rekey(void *albums);
int favalbums_present(const char *album);

/* The Albums page's Show filter (ALBUMS_SHOW_FILE): 1 favourites only. favalbums_set_show: the value written, or -1. */
int favalbums_show(void);
int favalbums_set_show(int on);

/* The Home menu's Favorite Albums shelf (patch/home.c, beside recent_start). */
void favshelf_start(void *win);
