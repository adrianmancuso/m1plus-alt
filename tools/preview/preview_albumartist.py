#!/usr/bin/env python3
"""Preview of the album page's artist tap (docs/modules/album-page.md "Artist tap"): out/preview/album-artist.png is the header's title and artist lines with the tap band (from under the
title to the artist line's end, AH_TEXT_X .. + AH_TEXT_W) and each name's hit range over it, as patch/albumpage.c ab_artist_ranges and ab_on_artist place them: a boundary at the middle
of the separator between two names, the outer ends to the first and last name, a single name or Split Artists off the whole line, a long line by its scroll offset (xoffset). Drawn with
the built font; approximate, not AWTK; sample data.

  uv run python -I tools/preview/preview_albumartist.py WORKDIR [OUT.png]     (WORKDIR: a built tree, e.g. out/dev/<tag>/tree; default out/preview/album-artist.png)
"""
import os, re, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from PIL import Image, ImageDraw
import preview_icons as PI

O = PI.offsets()
FOOT, BAND = (0xAA, 0xAA, 0xAA), (0x50, 0x50, 0x50)
FILLS = [(0x40, 0x90, 0xE0, 90), (0xE0, 0x90, 0x30, 90), (0x50, 0xC0, 0x70, 90), (0xC0, 0x50, 0xC0, 90)]
OPEN = 32000


def ranges(s, field, names):
    """ab_artist_ranges: each name found (whole words, case aside, not overlapping one found before) sorted by place; fewer than two: the whole line; else the midpoints of the gaps."""
    found, taken = [], []
    for name in names:
        for mt in re.finditer(r'(?<!\w)' + re.escape(name) + r'(?!\w)', field, re.I):
            if not any(mt.start() < e and mt.end() > b for b, e in taken):
                found.append((mt.start(), mt.end(), name)); taken.append((mt.start(), mt.end())); break
    found.sort()
    if len(found) < 2: return [(-OPEN, OPEN, found[0][2] if found else names[0])]
    w = lambda i: s.font.width(field[:i], 18)
    x = [(w(b), w(e)) for b, e, _ in found]
    return [((x[j - 1][1] + x[j][0]) // 2 if j else -OPEN, (x[j][1] + x[j + 1][0]) // 2 if j + 1 < len(x) else OPEN, found[j][2]) for j in range(len(found))]


def header(s, album, field, names, xoff=0):
    """The title and the artist line (y AH_TITLE_Y - 6 .. AH_ARTIST_Y + AH_ARTIST_H + 6), the tap band outlined and each name's range filled over it."""
    x, w, top = O['AH_TEXT_X'], O['AH_TEXT_W'], O['AH_TITLE_Y'] - 6
    im = Image.new('RGBA', (320, O['AH_ARTIST_Y'] + O['AH_ARTIST_H'] + 6 - top), (0, 0, 0, 255))
    d = ImageDraw.Draw(im)
    s.text(im, x + w / 2, O['AH_TITLE_Y'] - top + O['AH_TITLE_H'] / 2, s.clip(album, 22, w), 22, (0xFF, 0xFF, 0xFF), 'm')
    tw = s.font.width(field, 18)
    ox = x + (w - tw) // 2 if tw <= w else x - xoff   # (ab_on_artist's origin: centred, else the scroll offset)
    ay = O['AH_ARTIST_Y'] - top + O['AH_ARTIST_H'] / 2
    line = Image.new('RGBA', (max(tw, w) + 2 * w, im.height), (0, 0, 0, 0))
    s.text(line, w, ay, field, 18, FOOT)
    im.alpha_composite(line.crop((w + x - ox, 0, w + x - ox + w, im.height)), (x, 0))
    y0, y1 = O['AH_TITLE_Y'] + O['AH_TITLE_H'] - top, O['AH_ARTIST_Y'] + O['AH_ARTIST_H'] - top
    ov = Image.new('RGBA', im.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    rs = ranges(s, field, names)
    for j, (lo, hi, _) in enumerate(rs):
        a, b = max(x, ox + lo), min(x + w, ox + hi)
        if a < b: od.rectangle((a, y0, b - 1, y1 - 1), fill=FILLS[j % len(FILLS)])
    im.alpha_composite(ov)
    d.rectangle((x, y0, x + w - 1, y1 - 1), outline=BAND)
    return im, rs


def main():
    if len(sys.argv) < 2: sys.exit(__doc__)
    tree = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.dirname(HERE)), 'out', 'preview', 'album-artist.png')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    long = 'Keith Jarrett, Gary Peacock, Jack DeJohnette, Paul Motian, Charlie Haden'
    cases = [('en_US', 'Kind of Blue', 'Miles Davis feat. John Coltrane', ['Miles Davis', 'John Coltrane'], 0, 'two names (field split)'),
             ('en_US', 'Duo Two', 'Graham Lambkin & Jason Lescalleet, Michael Pisaro', ['Jason Lescalleet', 'Graham Lambkin', 'Michael Pisaro'], 0, 'three, tag order differs'),
             ('en_US', 'Bookends', 'Simon & Garfunkel', ['Simon & Garfunkel'], 0, 'one name (an exception): the whole line'),
             ('en_US', 'Kind of Blue', 'Miles Davis feat. John Coltrane', [], 0, 'Split off / Album Artists: the whole line'),
             ('en_US', 'Trio Live', long, ['Keith Jarrett', 'Gary Peacock', 'Jack DeJohnette', 'Paul Motian', 'Charlie Haden'], 0, 'long line, not scrolled'),
             ('en_US', 'Trio Live', long, ['Keith Jarrett', 'Gary Peacock', 'Jack DeJohnette', 'Paul Motian', 'Charlie Haden'], 160, 'long line, xoffset 160'),
             ('zh_CN', '不能说的秘密', '周杰伦/蔡依林', ['周杰伦', '蔡依林'], 0, 'CJK, "/"'),
             ('en_US', 'Sampler', 'Various Artists', ['Aphex Twin', 'Boards of Canada'], 0, 'no name in the text: the whole line, the first')]
    rows = (len(cases) + 1) // 2
    cell = 330
    first, _ = header(PI.Side(tree, True, 'en_US'), 'x', 'x', ['x'])
    hh = first.height + 34
    sheet = Image.new('RGBA', (2 * cell, rows * hh + 6), (0x18, 0x18, 0x18, 255))
    for j, (loc, album, field, names, xoff, what) in enumerate(cases):
        s = PI.Side(tree, True, loc)
        im, rs = header(s, album, field, names or [field], xoff)
        cx, cy = (j % 2) * cell + 5, (j // 2) * hh + 5
        sheet.alpha_composite(im, (cx, cy))
        opens = ' | '.join(n for _, _, n in rs)
        s.text(sheet, cx, cy + im.height + 8, what, 11, (0x80, 0x80, 0x80))
        s.text(sheet, cx, cy + im.height + 21, s.clip('opens: ' + opens, 11, 310), 11, (0x60, 0x60, 0x60))
    sheet = sheet.resize((sheet.width * 2, sheet.height * 2), Image.NEAREST)
    sheet.convert('RGB').save(out)
    print(out)


if __name__ == '__main__': main()
