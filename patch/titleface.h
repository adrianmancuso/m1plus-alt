/* The bold face lyrics.ttf (Inter Bold, AWTK font name "lyrics") for single-line labels: patch/titleface.c.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#pragma once

/* Whether every code point of the UTF-8 text is in the bold face (Latin, Greek, Cyrillic); any other text is drawn in the default font. */
int tf_latin(const char *s);
/* Loads the bold face if needed and installs the coverage gamma on it (idempotent). */
void tf_font(void);
/* A single-line label (the Battery History page's figures): sets its font to the bold face when s is all in it, else the default font, and makes sure the bold face is
 * loaded with the gamma. Call before setting the text. */
void title_face(void *w, const char *s);
