#!/usr/bin/env python3
"""Previews of Favourite Albums (docs/modules/favalbums.md), drawn from a built tree with its font, strings and icons. Approximate, not AWTK; sample data.

  out/preview/favalbums-albumpage.png   the album page's playback row with the star (patch/albumpage.c, AH_FAV_*): Shuffle Buttons on and off, the star outlined and filled
  out/preview/favalbums-home.png        Home's whole list: Recently Played, then the Favorite Albums shelf (patch/favalbums.c, the Recently Played shelf's twin)
  out/preview/favalbums-albums.png      Albums: the "..." card with the Favorites row (vs_glass8), then the filtered grid and list
  out/preview/favalbums-unheard.png     Unheard (patch/albums.c albums_open_unheard): two albums in the grid and the list, waiting longest first, the count line, no pills; then none

  uv run python -I tools/preview/preview_favalbums.py WORKDIR [OUTDIR]     (WORKDIR: a built tree; default OUTDIR out/preview)
"""
import argparse, os, sys
from PIL import Image, ImageDraw
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import preview_icons as PI, preview_songs as PS, preview as PV

FAVS = [('Homogenic', 'Björk', (190, 90, 120)), ('Kind of Blue', 'Miles Davis', (70, 110, 190)), ('Mezzanine', 'Massive Attack', (110, 90, 130)),
        ('Dummy', 'Portishead', (150, 120, 70))]


class Once(list):
    """PI.albums_grid / albums_list draw ALBUMS * 2 (a long sample library); a filtered page is just these albums."""
    def __mul__(self, n): return list(self)


def albumpage(s, shuf, faved):
    """The album page's header as patch/albumpage.c places it with the star: Shuffle (when on), Play and the star moved to AH_FAV_* in the AH_BTN_Y row."""
    O = PI.offsets()
    im = Image.new('RGBA', (320, 450), (0x24, 0x24, 0x28, 255)); d = ImageDraw.Draw(im)
    for y in range(450): d.line((0, y, 319, y), fill=(int(40 * .55), int(60 * .55), int(105 * .55), 255))
    im.alpha_composite(PI.rounded(PI.sample_cover((70, 110, 190), O['AH_ART']), O['AH_CORNER']), (O['AH_ART_X'], O['AH_ART_Y']))
    s.text(im, O['AH_TEXT_X'], O['AH_TITLE_Y'] + O['AH_TITLE_H'] / 2, 'Kind of Blue', 20)
    s.text(im, O['AH_TEXT_X'], O['AH_ARTIST_Y'] + O['AH_ARTIST_H'] / 2, 'Miles Davis', 17, (0xAA,) * 3)
    s.text(im, O['AH_TEXT_X'], O['AH_LABEL_Y'] + O['AH_LABEL_H'] / 2, '1959 · 8 tracks', 14, (0x9C,) * 3)
    by, bh = O['AH_BTN_Y'], O['AH_BTN_H']
    if shuf:
        disc = s.img('ah_shuffle'); im.alpha_composite(disc, (O['AH_FAV_SHUF_X'] + (O['AH_SHUF_W'] - disc.width) // 2, by + (bh - disc.height) // 2))
    px = O['AH_FAV_PLAY_X'] if shuf else O['AH_FAV_SOLO_PLAY_X']
    im.alpha_composite(s.img('ah_pill'), (px, by + (bh - O['AH_PILL_H']) // 2))
    word = PS.tr(s, 'Play'); tw = s.font.width(word, 18)
    gx = px + (O['AH_PLAY_W'] - (O['AH_PILL_GLYPH'] + O['AH_PILL_GAP'] + tw)) // 2
    im.alpha_composite(s.img('ah_play'), (gx, by + (bh - O['AH_PILL_GLYPH']) // 2))
    s.text(im, gx + O['AH_PILL_GLYPH'] + O['AH_PILL_GAP'], by + bh / 2, word, 18, (0x14, 0x14, 0x14))
    star = s.img('ah_faved' if faved else 'ah_fav')
    fx = O['AH_FAV_X'] if shuf else O['AH_FAV_SOLO_X']
    im.alpha_composite(star, (fx + (O['AH_SHUF_W'] - star.width) // 2, by + (bh - star.height) // 2))
    row = O['LIST_ROW_H']
    for i, t in enumerate(['So What', 'Freddie Freeloader', 'Blue in Green']):
        y = O['AH_HDR_H'] + i * row
        d.rectangle((0, y + row - 1, 309, y + row - 1), fill=(0x3A, 0x3A, 0x3E))
        s.text(im, O['AB_NUM_X'] + O['ROW_NUM_W'], y + O['AB_TEXT_Y'] + O['AB_TEXT_H'] / 2, str(i + 1), 21, (0xAA,) * 3, 'r')
        s.text(im, O['AB_NUM_X'] + O['ROW_NUM_W'] + O['AB_NUM_GAP'], y + O['AB_TEXT_Y'] + O['AB_TEXT_H'] / 2, t, 21)
    PS.glass(s, im, 'ah_nav_back', 7, 44); PS.glass(s, im, 'ah_nav_play', 260, 60); PS.glass(s, im, 'pod_nav_more', 214)
    return im


def home(s):
    """The Home menu's whole scroll content (taller than the 430 px window): the rows, the Recently Played shelf, the Favorite Albums shelf under it
    (menu child order, patch/menu.c)."""
    import pod_ui as U
    nrows = len(PV.P.DEFAULT_MENU) + 1
    base = PV.menu_page(s, None, home=True).convert('RGBA')
    parts = [PV.shelf_image(s, PV.SHELF_ALBUMS[:3]), PV.shelf_image(s, FAVS, PS.tr(s, 'Favorite Albums'))]
    content = Image.new('RGBA', (320, nrows * U.ROW_H + sum(p.height for p in parts)), (0, 0, 0, 255))
    content.paste(base.crop((0, 10, 320, 10 + nrows * U.ROW_H)), (0, 0))
    y = nrows * U.ROW_H
    for p in parts: content.paste(p, (0, y)); y += p.height
    return content


UNHEARD = [('Mezzanine', 'Massive Attack', (110, 90, 130)), ('Dummy', 'Portishead', (150, 120, 70))]   # waiting longest first


def unheard(s, albums, list_mode=False):
    """The Unheard page as patch/albums.c lays it out: the large title "Unheard", the count line at AL_LB_META_Y (none when empty), no pills (al_top: the count line's end;
    the list's first row GRID_ROW_GAP under it, the grid's first gap its own); the navbar Back | "..." | Now Playing (Cover Flow hidden). No albums: "Nothing unheard." centred
    in the room under the title (al_empty)."""
    from preview_sections import W, WIN, NAV, GREY
    O = PI.offsets()
    im = Image.new('RGBA', (W, WIN), (0, 0, 0, 255))
    s.text(im, O['SG_TITLE_X'], NAV + O['SG_TITLE_H'] / 2, PS.fit(s, PS.tr(s, 'Unheard'), 32, O['SG_TITLE_W']), 32)
    if albums:
        one, many = '%d album', '%d albums'
        line = s.strings.get(one if len(albums) == 1 else many, many).replace('%d', str(len(albums)))
        s.text(im, O['SG_TITLE_X'], NAV + O['AL_LB_META_Y'] + O['AL_LB_META_H'] / 2, s.clip(line, 18, O['SG_TITLE_W']), 18, GREY)
    else:
        t = PS.tr(s, 'Nothing unheard.'); top = NAV + O['SG_TITLE_H']
        s.text(im, (W - s.font.width(t, 20)) // 2, (top + WIN) / 2, t, 20, GREY)
    end = NAV + O['AL_LB_META_Y'] + O['AL_LB_META_H']
    if list_mode:
        rh = O['LIST_ROW_H']; d = ImageDraw.Draw(im)
        for r, (title, artist, rgb) in enumerate(albums):
            y = end + O['GRID_ROW_GAP'] + r * rh
            d.rectangle((0, y + rh - 1, W - 1, y + rh - 1), fill=(0x22, 0x22, 0x22))
            im.alpha_composite(PI.rounded(PI.sample_cover(rgb, O['LIST_ART']), O['LIST_R']), (O['LIST_ART_X'], y + O['LIST_ART_Y']))
            s.text(im, O['LIST_TEXT_X'], y + O['LIST_TITLE_Y'] + O['LIST_TITLE_H'] / 2, s.clip(title, 21, O['LIST_TEXT_W']), 21)
            s.text(im, O['LIST_TEXT_X'], y + O['LIST_SUB_Y'] + O['LIST_SUB_H'] / 2, s.clip(artist, 18, O['LIST_TEXT_W']), 18, GREY)
    else:
        cover = O['GRID_COVER']
        for a, (title, artist, rgb) in enumerate(albums):
            x, top = O['GRID_MARGIN'] + (a % O['GRID_COLS']) * (cover + O['GRID_GAP']), end + O['GRID_ROW_GAP']
            im.alpha_composite(PI.rounded(PI.sample_cover(rgb, cover), O['GRID_R']), (x, top))
            sy = PI.grid_title2(s, im, x, top + cover + O['GRID_TITLE_GAP'], title, NAV, WIN)
            s.text(im, x, sy + O['GRID_SUB_H'] / 2, s.clip(artist, 15, cover), 15, GREY)
    PS.navbar(s, im, 0, None, PS.tr(s, 'Unheard'), False, False)   # Cover Flow hidden: the "..." and Now Playing
    return im


def label(im, text):
    out = Image.new('RGBA', (im.width, im.height + 24), (0x2A, 0x2A, 0x2A, 255)); out.alpha_composite(im, (0, 24))
    ImageDraw.Draw(out).text((6, 6), text, fill=(255, 255, 255))
    return out


def sheet(panels):
    w = sum(p.width for p in panels) + 10 * (len(panels) + 1); h = max(p.height for p in panels) + 20
    out = Image.new('RGBA', (w, h), (0x2A, 0x2A, 0x2A, 255)); x = 10
    for p in panels: out.alpha_composite(p, (x, 10)); x += p.width + 10
    return out.convert('RGB')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('workdir'); ap.add_argument('outdir', nargs='?', default='out/preview')
    a = ap.parse_args()
    s = PI.Side(a.workdir, True); os.makedirs(a.outdir, exist_ok=True)
    pages = [label(albumpage(s, sh, f), f'Shuffle Buttons {"on" if sh else "off"}, {"favourite" if f else "not a favourite"}') for sh in (True, False) for f in (False, True)]
    sheet(pages).save(os.path.join(a.outdir, 'favalbums-albumpage.png'))
    sheet([label(home(s), 'Home, the whole list: Recently Played, then Favorite Albums')]).save(os.path.join(a.outdir, 'favalbums-home.png'))
    orig = PI.ALBUMS
    try:
        card = PI.albums_card(s)
        PI.ALBUMS = Once(FAVS)
        grid, lst = PI.albums_grid(s), PI.albums_list(s, pressed=-1)
        card_on = PI.albums_card(s, fav=True, base=grid)
    finally: PI.ALBUMS = orig
    sheet([label(card, 'The card: Favorites (off)'), label(card_on, 'The card: Favorites on'), label(grid, 'Favorites: grid'), label(lst, 'Favorites: list')]).save(
        os.path.join(a.outdir, 'favalbums-albums.png'))
    sheet([label(unheard(s, UNHEARD), 'Unheard: grid'), label(unheard(s, UNHEARD, True), 'Unheard: list'), label(unheard(s, []), 'Unheard: none')]).save(
        os.path.join(a.outdir, 'favalbums-unheard.png'))
    print('wrote 4 PNGs to', a.outdir)


if __name__ == '__main__':
    main()
