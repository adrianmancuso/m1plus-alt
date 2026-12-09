/* M1+ Music bold face: the font of a single-line label picked from its text (patch/titleface.h).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * The bold face is lyrics.ttf (tools/mod_font.py LYRIC_FONT, AWTK font name "lyrics"), an Inter Bold subset of Latin, Greek and Cyrillic. AWTK takes a glyph from one font only, so a
 * text with any code point outside it is drawn in the default font instead.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "textgamma.h"
#include "titleface.h"

/* The code points of the bold face (the Inter Bold subset of tools/font_inter.py, less the combining marks and U+200B): test/pod/titleface.py checks every
 * code point up to U+2FFF against that file's cmap. */
static const unsigned short tf_bold[][2] = {
    {0x20, 0x7e},     {0xa0, 0xac},     {0xae, 0x148},    {0x14a, 0x1c3},   {0x1c5, 0x24f},   {0x374, 0x376},
    {0x37a, 0x37f},   {0x384, 0x38a},   {0x38c, 0x38c},   {0x38e, 0x3a1},   {0x3a3, 0x3d7},   {0x3dc, 0x3dd},
    {0x3f0, 0x3f6},   {0x3f9, 0x3fa},   {0x3fc, 0x479},   {0x480, 0x49d},   {0x4a0, 0x4ff},   {0x52f, 0x52f},
    {0x1e00, 0x1e9b}, {0x1e9d, 0x1eff}, {0x2000, 0x200a}, {0x2010, 0x2027}, {0x202f, 0x2055}, {0x2057, 0x2057},
    {0x205f, 0x205f}, {0x2070, 0x2071}, {0x2074, 0x208e}, {0x2090, 0x209c}, {0x20a0, 0x20af}, {0x20b1, 0x20b5},
    {0x20b8, 0x20ba}, {0x20bc, 0x20c0}, {0x2116, 0x2116}, {0x2122, 0x2122}};

/* Whether every code point of the UTF-8 text s is in the bold face. Anything else (CJK, kana, Hangul, symbols, malformed bytes) makes the text the default font's. */
__attribute__((noinline)) int tf_latin(const char *s) {
    const unsigned char *p = (const unsigned char *)s;
    while (*p) {
        unsigned c = *p++;
        if (c >= 0x80) {
            int n = c >= 0xf0 ? 3 : c >= 0xe0 ? 2 : c >= 0xc2 ? 1 : -1;
            if (n < 0 || c >= 0xf8) return 0;
            c &= 0x3f >> n;
            while (n--) {
                if ((*p & 0xc0) != 0x80) return 0;
                c = c << 6 | (*p++ & 0x3f);
            }
        }
        {
            unsigned k;
            for (k = 0; k < sizeof tf_bold / sizeof tf_bold[0]; ++k)
                if (c >= tf_bold[k][0] && c <= tf_bold[k][1]) break;
            if (k == sizeof tf_bold / sizeof tf_bold[0]) return 0;
        }
    }
    return 1;
}

/* The coverage gamma on the bold face (patch/textgamma.c; a no-op once installed). font_manager_get_font loads the font file when it is not loaded yet, and falls back to the default font when it cannot. */
void tf_font(void) {
    void *fm = font_manager();
    if (fm) tg_apply(fm, font_manager_get_font(fm, "lyrics", 0));
}

/* The face is the label's own font_name in its three states, set with the text (the bold face is loaded and gamma-mapped here). */
void title_face(void *w, const char *s) {
    static const char *const key[3] = {"style:normal:font_name", "style:disable:font_name", "style:focused:font_name"};
    int i, bold = tf_latin(s);
    if (bold) tf_font();
    for (i = 0; i < 3; ++i) widget_set_prop_str(w, key[i], bold ? "lyrics" : "default");
}
