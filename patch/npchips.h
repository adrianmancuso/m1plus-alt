#pragma once

/* Now Playing's playlist chips (patch/npchips.c, docs/modules/nowplaying.md "Playlist chips"). The page (patch/nowplaying.c) calls nc_start once it is set up, nc_tick from
 * its work (the tick, the start, the return to the front), nc_refresh when it comes back to the front and nc_stop when it ends. */
void nc_start(void *win);
void nc_tick(void);
void nc_refresh(void);
void nc_stop(void);
/* rec is a local song file: not a podcast or audiobook part, a server track, a stream, nor played while a station is (also patch/listens.c's test) */
int nc_applies(void *rec);

/* patch/nowplaying.c for the chips: the cover NC_ART px (on) or the asset's size; v in the label w, room px wide, with "..." when it is too long; the text's width in w's font. */
void np_art_small(int on);
void np_fit(void *w, const char *v, int room);
int np_text_w(void *w, const char *s);
