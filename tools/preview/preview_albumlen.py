#!/usr/bin/env python3
"""Previews of the album footer (docs/modules/album-page.md "Album length"): out/preview/album-footer.png is the page scrolled to its end in English, Chinese and Japanese (the count line), then the no-footer case
(rows and footer at the payload's own numbers, patch/offsets.inc AH_* AB_*), out/preview/album-length.png the footer line in every language (a typical album, one track,
the widest case: 999 tracks, 24 hours, 59 minutes) against the room it has, drawn with the built font and the tree's strings tables. out/preview/album-label.png is the
header's text block with the record label on its own line and the heard line under the count (docs/modules/album-page.md "Layout"; "Not heard yet" in both forms, and the
lowest ink row of any heard line printed against the pills' top): Neutral, Teal, a long label cut, no label, Chinese, placed as
patch/albumpage.c ab_texts places them, then Light (Neutral, Teal) and riso schemes by day and night, coloured through tools/palette.py. Approximate, not AWTK; sample data.

  uv run python -I tools/preview/preview_albumlen.py WORKDIR [OUT.png]     (WORKDIR: a built tree, e.g. out/dev/<tag>/tree; default out/preview/album-length.png)
"""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from PIL import Image, ImageDraw
import preview_icons as PI, pod_i18n, palette as PM

O = PI.offsets()
GREY, RULE, FOOT = (0x9C, 0x9C, 0x9C), (0x30, 0x30, 0x30), (0xAA, 0xAA, 0xAA)
TEXT_W = 320 - O['AB_NUM_X'] - O['AB_FOOT_R']   # the footer's room from the number column's left edge


def duration(b, sec):
    """dur_text (patch/durations.c): minutes rounded, at least one; hours and minutes by their own key per language."""
    m = max(1, (sec + 30) // 60)
    h, m = divmod(m, 60)
    one = lambda n, k1, k2: b[k1 if n == 1 else k2].replace('%d', str(n))
    if not h: return one(m, '%d minute', '%d minutes')
    if not m: return one(h, '%d hour', '%d hours')
    key = ('%d hour' if h == 1 else '%d hours') + ', ' + ('%d minute' if m == 1 else '%d minutes')
    return b[key].replace('%d', str(h), 1).replace('%d', str(m), 1)


def footer(b, n, sec):
    return b['%d track, %s' if n == 1 else '%d tracks, %s'].replace('%d', str(n)).replace('%s', duration(b, sec))


TRACKS = ['So What', 'Freddie Freeloader', 'Blue in Green', 'All Blues', 'Flamenco Sketches', 'Flamenco Sketches (Alt)', 'So What (Alt)', 'Blue in Green (Alt)']


def page(s, n=8, sec=2745, scroll=None, playing=2):
    """The album page's list scrolled to its end (patch/albumpage.c: rows from AH_HDR_H, LIST_ROW_H high; the footer AB_FOOT_GAP under the last one at x AB_NUM_X: the
    count with the duration, only when known, AB_FOOT_PAD under it), under the 30 px status bar."""
    row, hdr, win = O['LIST_ROW_H'], O['AH_HDR_H'], O['AH_WIN_H']
    lines = [footer(s.strings, n, sec)] if sec else []
    foot_h = O['AB_FOOT_GAP'] + len(lines) * O['AB_FOOT_TEXT_H'] + O['AB_FOOT_PAD'] if lines else 0
    content = hdr + n * row + foot_h
    off = max(0, content - win) if scroll is None else scroll
    im = Image.new('RGBA', (320, 30 + win), (0x24, 0x24, 0x28, 255))
    d = ImageDraw.Draw(im)
    for i in range(n):
        y = 30 + hdr + i * row - off
        if y + row < 30 or y > 30 + win: continue
        d.rectangle((0, y + row - 1, 309, y + row - 1), fill=(0x3A, 0x3A, 0x3E))
        if i == playing:   # the playing track: the wave (ah_wave) in place of the number, the title stays white
            im.alpha_composite(s.img('ah_wave'), (O['AB_NUM_X'] + O['ROW_NUM_W'] - O['AB_WAVE'], y + O['AB_WAVE_Y']))
        else:
            s.text(im, O['AB_NUM_X'] + O['ROW_NUM_W'], y + O['AB_TEXT_Y'] + O['AB_TEXT_H'] / 2, str(i + 1), 21, (0xAA, 0xAA, 0xAA), 'r')
        s.text(im, O['AB_NUM_X'] + O['ROW_NUM_W'] + O['AB_NUM_GAP'], y + O['AB_TEXT_Y'] + O['AB_TEXT_H'] / 2, TRACKS[i % len(TRACKS)], 21)
    fy = 30 + hdr + n * row + O['AB_FOOT_GAP'] - off
    for k, line in enumerate(lines):
        s.text(im, O['AB_NUM_X'], fy + k * O['AB_FOOT_TEXT_H'] + O['AB_FOOT_TEXT_H'] / 2, line, O['AB_FOOT_PX'], FOOT)
    d.rectangle((0, 0, 319, 29), fill=(0, 0, 0))
    return im


def label_colour(accent, bg='black', scheme='classic', day=True):
    """patch/albumpage.c ab_label_color: the fill; on a light page (Light, a riso scheme by day) a coloured fill at AB_LABEL_DIM % of each channel."""
    fill = PM.scheme_accent(scheme) if PM.riso(scheme) else PM.ACCENT_RGB.get(accent, PM.NEUTRAL_FILL)
    if (bg == 'light' or (PM.riso(scheme) and day)) and not PM.neutral(fill): fill = tuple(v * O['AB_LABEL_DIM'] // 100 for v in fill)
    return fill


HEARD_INK = [0]   # the lowest ink row of any heard line drawn (page y), against the pill's top


def heard_text(s, times, when):
    """patch/albumpage.c ab_heard_line: "Heard N times . last <when>", "Heard once . last <when>", or "Not heard yet" (times 0)."""
    if not times: return s.strings['Not heard yet']
    return s.strings['Heard once · last %s' if times == 1 else 'Heard %d times · last %s'].replace('%d', str(times)).replace('%s', when)


def header_text(s, album, artist, year, n, label, accent, bg='black', scheme='classic', day=True, heard=(3, 'Nov 12')):
    """The header's text block (y AH_TITLE_Y - 14 .. AH_BTN_Y + 4) as patch/albumpage.c lays it out: the title, the artist, the label (in the accent, cut with an ellipsis),
    "year . N tracks" left-aligned in AH_TEXT_W at the cover's right, and the heard line under it (AH_HEARD_Y; heard: (times, when), None hides it); with no label the count
    line takes the label's place and the heard line the count's (AH_META_Y). Every colour goes through palette.map_colour (bg, scheme, day); the page is the mapped black (the
    cover tone and the tint plate left out)."""
    m = lambda c: PM.map_colour(c, bg, accent, True, scheme, day)
    grey, foot, rule = m(GREY), m(FOOT), m(RULE)
    x, w, top = O['AH_TEXT_X'], O['AH_TEXT_W'], O['AH_TITLE_Y'] - 14
    im = Image.new('RGBA', (320, O['AH_BTN_Y'] + 4 - top), m((0, 0, 0)) + (255,))
    d = ImageDraw.Draw(im)
    mid = lambda y, h: y - top + h / 2
    d.rectangle((O['AH_ART_X'], O['AH_ART_Y'] - top, O['AH_ART_X'] + O['AH_ART'] - 1, O['AH_ART_Y'] + O['AH_ART'] - 1 - top), fill=rule)   # the cover's place
    s.text(im, x, mid(O['AH_TITLE_Y'], O['AH_TITLE_H']), s.clip(album, 22, w), 22, m((0xFF, 0xFF, 0xFF)))
    s.text(im, x, mid(O['AH_ARTIST_Y'], O['AH_ARTIST_H']), s.clip(artist, 18, w), 18, foot)
    count = s.strings['%d track' if n == 1 else '%d tracks'].replace('%d', str(n))
    line = f'{year} · {count}' if year else count
    if label: s.text(im, x, mid(O['AH_LABEL_Y'], O['AH_LABEL_H']), s.clip(label, 15, w), 15, m(label_colour(accent, bg, scheme, day)))
    s.text(im, x, mid(O['AH_META_Y'] if label else O['AH_LABEL_Y'], O['AH_META_H']), s.clip(line, 15, w), 15, grey)
    if heard is not None:
        hy = O['AH_HEARD_Y'] if label else O['AH_META_Y']
        ink = Image.new('RGBA', im.size, (0, 0, 0, 0))
        s.text(ink, x, mid(hy, O['AH_HEARD_H']), s.clip(heard_text(s, *heard), 14, w), 14, grey)
        box = ink.getbbox()
        if box: HEARD_INK[0] = max(HEARD_INK[0], box[3] + top)
        im.alpha_composite(ink)
    d.rectangle((x, O['AH_BTN_Y'] - top, x + w - 1, O['AH_BTN_Y'] - top), fill=rule)   # where the pills begin: the band a tap on the label covers ends here
    return im


def label_sheet(tree, out):
    cases = [('en_US', 'Kind of Blue', 'Miles Davis', 1995, 9, 'Kye Records', 'neutral'), ('en_US', 'Kind of Blue', 'Miles Davis', 1995, 9, 'Kye Records', 'teal'),
             ('en_US', 'Selected Ambient Works 85-92', 'Aphex Twin', 1992, 13, 'Apollo / R&S Records International Distribution', 'orange'),
             ('en_US', 'Kind of Blue', 'Miles Davis', 1959, 8, '', 'teal'), ('zh_CN', 'Kind of Blue', 'Miles Davis', 1995, 1, 'Kye Records', 'green'),
             ('en_US', 'Untitled', 'Grouper', 0, 12, 'Kranky', 'purple'), ('en_US', 'In a Silent Way', 'Miles Davis', 1969, 3, '', 'neutral'),
             ('en_US', 'Bitches Brew', 'Miles Davis', 1970, 6, 'Columbia', 'neutral')]
    heards = [(3, 'Nov 12'), (1, 'Nov 12'), (12, 'Nov 12, 2025'), (3, 'Nov 12'), (3, 'Nov 12'), (2, 'Sep 30'), (0, ''), (0, '')]   # the last two: "Not heard yet", no label and label
    kb = ('en_US', 'Kind of Blue', 'Miles Davis', 1995, 9, 'Kye Records')
    heards += [(3, 'Nov 12')] * 6
    looks = [dict()] * len(cases) + [dict(bg='light'), dict(bg='light'), dict(scheme='purple-yellow'), dict(scheme='purple-yellow', day=False), dict(scheme='teal-sunflower'),
                                     dict(scheme='burgundy-mint')]
    cases += [kb + ('neutral',), kb + ('teal',)] + [kb + ('neutral',)] * 4
    rows = (len(cases) + 1) // 2
    pitch = O['AH_BTN_Y'] + 4 - (O['AH_TITLE_Y'] - 14) + 22   # a header block and its caption
    sheet = Image.new('RGBA', (2 * 330, rows * pitch + 6), (0x18, 0x18, 0x18, 255))
    for j, ((loc, album, artist, year, n, label, accent), look, heard) in enumerate(zip(cases, looks, heards)):
        s = PI.Side(tree, True, loc)
        im = header_text(s, album, artist, year, n, label, accent, heard=heard, **look)
        sheet.alpha_composite(im, ((j % 2) * 330 + 5, (j // 2) * pitch + 5))
        what = f'{look["scheme"]} {"day" if look.get("day", True) else "night"}' if 'scheme' in look else f'{look.get("bg", "black")} {accent}'
        s.text(sheet, (j % 2) * 330 + 5, (j // 2) * pitch + 5 + im.height + 8, f'{loc}  {what}  {"no label" if not label else ""}', 11, (0x60, 0x60, 0x60))
    sheet = sheet.resize((sheet.width * 2, sheet.height * 2), Image.NEAREST)
    sheet.convert('RGB').save(out)
    return out


def main():
    if len(sys.argv) < 2: sys.exit(__doc__)
    tree = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.dirname(HERE)), 'out', 'preview', 'album-length.png')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    samples = [(2002, 13, 49 * 60 + 12, 'typical'), (1959, 1, 90, 'one track'), (2999, 999, 24 * 3600 + 59 * 60, 'widest')]
    im = Image.new('RGBA', (3 * 330, 13 * 60 + 10), (0, 0, 0, 255))
    d = ImageDraw.Draw(im)
    worst = 0
    for i, loc in enumerate(pod_i18n.LOCALES):
        s = PI.Side(tree, True, loc)
        b = s.strings
        for j, (year, n, sec, what) in enumerate(samples):
            x0, y0 = j * 330 + 5, 5 + i * 60
            line = footer(b, n, sec)
            w = s.font.width(line, 15)
            worst = max(worst, w)
            s.text(im, x0 + O['AB_NUM_X'], y0 + 16, line, 15, FOOT)
            d.rectangle((x0 + O['AB_NUM_X'], y0 + 30, x0 + O['AB_NUM_X'] + TEXT_W - 1, y0 + 30), fill=RULE)
            d.rectangle((x0 + O['AB_NUM_X'], y0 + 30, x0 + O['AB_NUM_X'] + min(w, TEXT_W) - 1, y0 + 30), fill=(0x60, 0x60, 0x60) if w <= TEXT_W else (0xC0, 0x30, 0x30))
            s.text(im, x0, y0 + 42, f'{loc}  {what}  {w} px', 11, (0x60, 0x60, 0x60))
    im.convert('RGB').save(out)
    pg = os.path.join(os.path.dirname(out), 'album-footer.png')
    sheet = Image.new('RGBA', (3 * 330, 2 * 490), (0, 0, 0, 255))
    cases = [('en_US', 13, 3480), ('zh_CN', 13, 3480), ('ja_JP', 13, 5040), ('en_US', 8, 0)]   # the count line in three languages, and no footer (duration unknown)
    for j, (loc, n, sec) in enumerate(cases):
        sheet.alpha_composite(page(PI.Side(tree, True, loc), n, sec), ((j % 3) * 330 + 5, (j // 3) * 490 + 5))
    sheet.convert('RGB').save(pg)
    print(pg)
    print(label_sheet(tree, os.path.join(os.path.dirname(out), 'album-label.png')))
    print(f'{out}: widest line {worst} px of {TEXT_W}')
    print(f'heard line: ink ends at y {HEARD_INK[0]} (box to {O["AH_HEARD_Y"] + O["AH_HEARD_H"]}), the pills from {O["AH_BTN_Y"]}')


if __name__ == '__main__': main()
