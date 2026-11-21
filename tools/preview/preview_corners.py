#!/usr/bin/env python3
"""out/preview/corners.png: the Albums grid's opaque cover tiles in Light and in a riso scheme (Navy & Coral by day and by night), before and after their rounded corners were
blended into the page colour (patch/common.c m1_under: black as the palette maps it) instead of black. Each panel is two rows of the grid with a 6x zoom of one corner beside it.
Text colours go through tools/palette.py map_colour; drawn with the built font; approximate (PIL, not AWTK); sample covers.

  uv run python -I tools/preview/preview_corners.py WORKDIR [OUT.png]     (WORKDIR: a built tree, e.g. out/dev/<tag>/tree)
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from PIL import Image
import palette as PM
import preview_icons as PI

O = PI.offsets()
ZOOM = 6


def tile(rgb, under):
    """A cover with its GRID_R corners blended into under, every pixel opaque (patch/grid.c grid_round, blend 0)."""
    c = PI.rounded(PI.sample_cover(rgb, O['GRID_COVER']), O['GRID_R'])
    out = Image.new('RGBA', c.size, under + (255,))
    out.alpha_composite(c)
    return out


def panel(s, under, page, ink, sub):
    """Two rows of the grid on the page colour, the tiles' corners blended into under."""
    cover, gap, m, tg, th, sh, rg = (O[k] for k in ('GRID_COVER', 'GRID_GAP', 'GRID_MARGIN', 'GRID_TITLE_GAP', 'GRID_TITLE_H', 'GRID_SUB_H', 'GRID_ROW_GAP'))
    pitch = cover + tg + th + sh + rg
    im = Image.new('RGBA', (320, 2 * pitch + rg), page + (255,))
    for a, (title, artist, rgb) in enumerate(PI.ALBUMS[:4]):
        x, top = m + a % O['GRID_COLS'] * (cover + gap), rg + a // O['GRID_COLS'] * pitch
        im.alpha_composite(tile(rgb, under), (x, top))
        ty = top + cover + tg
        s.text(im, x, ty + th / 2, s.clip(title, 18, cover), 18, ink)
        s.text(im, x, ty + th + sh / 2, s.clip(artist, 15, cover), 15, sub)
    r = 3 * O['GRID_R']
    z = im.crop((m - 4, rg - 4, m - 4 + r, rg - 4 + r)).resize((r * ZOOM, r * ZOOM), Image.NEAREST)
    return im, z


def main():
    if len(sys.argv) < 2: sys.exit(__doc__)
    tree = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.dirname(HERE)), 'out', 'preview', 'corners.png')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    s = PI.Side(tree, True, 'en_US')
    cases = [('Light', dict(bg='light')), ('Navy & Coral, day', dict(scheme='navy-coral', day=True)), ('Navy & Coral, night', dict(scheme='navy-coral', day=False))]
    rows = []
    for name, kw in cases:
        mp = lambda c: tuple(PM.map_colour(c + (255,), **kw)[:3])
        page, ink, sub = mp((0, 0, 0)), mp((255, 255, 255)), mp((0xAA, 0xAA, 0xAA))
        rows.append((name, [panel(s, (0, 0, 0), page, ink, sub), panel(s, page, page, ink, sub)], page))
    pw, ph = 320, rows[0][1][0][0].height
    zw = rows[0][1][0][1].width
    head = 24
    sheet = Image.new('RGBA', (2 * (pw + zw + 16) + 8, len(rows) * (ph + head) + 8), (0x30, 0x30, 0x30, 255))
    for j, (name, panels, _) in enumerate(rows):
        y = 4 + j * (ph + head)
        for k, (im, z) in enumerate(panels):
            x = 4 + k * (pw + zw + 16)
            s.text(sheet, x, y + head / 2, f'{name}: {"before (corners into black)" if k == 0 else "after (corners into the page colour)"}', 13, (0xE0, 0xE0, 0xE0))
            sheet.alpha_composite(im, (x, y + head))
            sheet.alpha_composite(z, (x + pw + 8, y + head))
    sheet.convert('RGB').save(out)
    print(out)


if __name__ == '__main__': main()
