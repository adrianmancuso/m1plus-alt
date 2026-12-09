#!/usr/bin/env python3
"""Approximate PIL mock-up of an artist's Albums page by sections (patch/albums.c al_sections, patch/azlist.c az_named_sections, patch/artsplit.c as_sections; docs/modules/albums.md):
a heading per non-empty section (Members, Albums, Collaborations, Appears on, Groups, Also known as) SG_HDR_H high, the text SG_HDR_PX px at x SG_HDR_X in a 200 px box (AZ_TEXT_W),
then the section's rows; in the grid each section starts a row of its own. The All Songs tile is last, under the last heading (none on a page with a single album). A member's tile
is the placeholder with the name and no line under it. The grey line is the year under Albums and the album's artist under the other sections. The heading at the top of the view stays pinned (SG_HDR_BG) and the next one pushes it up.
Drawn from the built tree (font, strings, icons) and the payload's constants (offsets.inc); the covers are stand-in gradients. Not pixel-exact AWTK.

  preview_sections.py WORKDIR OUTDIR [--lang CODE ...]

WORKDIR is a built tree (work/mod-release or work/check/release/work/mod-release). Writes sections-<lang>.png to OUTDIR for en_US and the language whose headings are widest
(or the --lang codes given): Graham Lambkin (every section) and The Shadow Ring (Members first), grid and list, at rest and scrolled to show the pinned heading.
Prints the widest heading per language and fails when one passes the 200 px box.
"""
import argparse, os, sys
from PIL import Image, ImageDraw
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import cdefs
import preview_icons as PI
import preview_songs as PS
import pod_ui

W, WIN, NAV = 320, 450, 50
VIEW = WIN - NAV
O = PI.offsets()
AZ = cdefs.defines(os.path.join(PI.M.ROOT, 'patch', 'azlist.c'), ['AZ_TEXT_W'])
COMMON = cdefs.defines(os.path.join(PI.M.ROOT, 'patch', 'common.h'), ['POD_CHEV_W', 'POD_CHEV_H'])
CHEV_RGB, HAIR = (0x8A,) * 3, (0x22, 0x22, 0x22)
HDR, HPX, HX, TEXT_W = O['SG_HDR_H'], pod_ui.SG_HDR_PX, O['SG_HDR_X'], AZ['AZ_TEXT_W']
COVER, TGAP, TH, SH, RGAP = O['GRID_COVER'], O['GRID_TITLE_GAP'], O['GRID_TITLE_H'], O['GRID_SUB_H'], O['GRID_ROW_GAP']
PITCH, CPITCH, ROW = COVER + TGAP + TH + O['GRID_TITLE_LINE'] + SH + RGAP, COVER + O['GRID_GAP'], O['LIST_ROW_H']
KEYS = ('Members', 'Albums', 'Collaborations', 'Appears on', 'Groups', 'Also known as')
GREY = (0xAA,) * 3

# (heading, [(title, grey line or '', cover index or None: the placeholder)]) in display order; All Songs is the last section's last item. The grey line: the year under Albums,
# the album row's artist under the other sections
LAMBKIN = [('Albums', [('Solo One', '1997', 0)]), ('Collaborations', [('Comma Joint', 'Graham Lambkin', 1), ('Duo Record', 'Graham Lambkin & Tim Goss', 2), ('Tagged Duo', 'Graham Lambkin', 3)]),
           ('Appears on', [('Jazz Comp', 'Various Artists', 4), ('Tagged Guest', 'Darren Smith', 8)]), ('Groups', [('Wax Ring', 'The Shadow Ring', 6)]),
           ('Also known as', [('Kye Record', 'Kye', 7), (None, '', None)])]
SHADOW = [('Members', [('Graham Lambkin', '', None), ('Tim Goss', '', None)]), ('Albums', [('Wax Ring', '1994', 6)])]


def chevron():
    k = 4; im = Image.new('L', (COMMON['POD_CHEV_W'] * k, COMMON['POD_CHEV_H'] * k), 0)
    ImageDraw.Draw(im).line([(1.5 * k, 2.5 * k), (8.0 * k, 8.0 * k), (1.5 * k, 13.5 * k)], fill=255, width=int(2.2 * k), joint='curve')
    return Image.new('RGBA', (COMMON['POD_CHEV_W'], COMMON['POD_CHEV_H']), CHEV_RGB + (255,)), im.resize((COMMON['POD_CHEV_W'], COMMON['POD_CHEV_H']), Image.LANCZOS)


def flow(secs, grid):
    """[(kind, content y, payload)] from the page's first heading: ('hdr', y, text) and ('item', y, (column, item)); the content height after the last row."""
    y = O['AL_HEAD_END'] - O['PH_SHIFT'] + (0 if grid else RGAP)   # no photo: the block ends at AL_PILLS_END; a list's first row (here its heading) is RGAP under it
    out = []
    for head, items in secs:
        out.append(('hdr', y, head)); y += HDR
        for i, it in enumerate(items):
            if grid:
                out.append(('item', y + i // 2 * PITCH, (i % 2, it)))
            else:
                out.append(('item', y + i * ROW, (0, it)))
        y += (len(items) + 1) // 2 * PITCH if grid else len(items) * ROW
    return out, y + (0 if grid else RGAP)


def heading(s, im, text, y, band=False):
    if band: ImageDraw.Draw(im).rectangle((0, y, W - 1, y + HDR - 1), fill=(0, 0, 0))
    t = PS.tr(s, text)
    assert s.font.width(t, HPX) <= TEXT_W, f'{t!r} passes the {TEXT_W} px heading box'
    s.text(im, HX, y + (HDR - 1) / 2, t, HPX)


def tile(s, im, y, col, it):
    title, year, ci = it
    x = O['GRID_MARGIN'] + col * CPITCH
    im.alpha_composite(PI.rounded(PI.sample_cover(PI.ALBUMS[ci][2] if ci is not None else None, COVER), O['GRID_R']), (x, y))
    sy = PI.grid_title2(s, im, x, y + COVER + TGAP, PS.tr(s, 'All Songs') if title is None else title, 0, im.height)   # the two-line album (patch/grid.c)
    if year: s.text(im, x, sy + SH / 2, s.clip(year, 15, COVER), 15, GREY)


def row(s, im, y, it):
    title, year, ci = it
    d = ImageDraw.Draw(im)
    im.alpha_composite(PI.rounded(PI.sample_cover(PI.ALBUMS[ci][2] if ci is not None else None, O['LIST_ART']), O['LIST_R']), (O['LIST_ART_X'], y + O['LIST_ART_Y']))
    room = O['LIST_TEXT_W_CHEV']
    if year:
        s.text(im, O['LIST_TEXT_X'], y + O['LIST_TITLE_Y'] + O['LIST_TITLE_H'] / 2, s.clip(PS.tr(s, 'All Songs') if title is None else title, 21, room), 21)
        s.text(im, O['LIST_TEXT_X'], y + O['LIST_SUB_Y'] + O['LIST_SUB_H'] / 2, s.clip(year, 18, room), 18, GREY)
    else:   # All Songs, a member: the title alone, centred in the row
        s.text(im, O['LIST_TEXT_X'], y + ROW / 2, s.clip(PS.tr(s, 'All Songs') if title is None else title, 21, room), 21)
    d.rectangle((O['LIST_TEXT_X'], y + ROW - 1, O['LIST_HAIR_END'] - 1, y + ROW - 1), fill=HAIR)
    bar, mask = chevron()
    im.paste(bar, (O['LIST_CHEV_X'], y + (ROW - COMMON['POD_CHEV_H']) // 2), mask)


def page(s, name, secs, grid, scroll=0):
    """The artist's page (no photo: the name and the pills PH_SHIFT up) at `scroll` (clamped to the content)."""
    gone = O['PH_SHIFT']
    items, h = flow(secs, grid)
    scroll = max(0, min(scroll, h - VIEW))
    tall = Image.new('RGBA', (W, max(h, scroll + VIEW)), (0, 0, 0, 255))
    s.text(tall, O['PH_NAME_X'] + O['PH_NAME_W'] / 2, O['AL_NAME_Y'] - gone + O['PH_NAME_H'] / 2, s.clip(name, 22, O['PH_NAME_W']), 22, anchor='m')
    PS.pill(s, tall, O['AL_PLAY_X'], O['AL_HEAD_PILL_Y'] - gone, PS.tr(s, 'Play'), s.img('sg_play'), w=O['AL_PLAY_W'])
    PS.pill(s, tall, O['AL_SHUFFLE_X'], O['AL_HEAD_PILL_Y'] - gone, PS.tr(s, 'Shuffle'), s.img('sg_shuffle'), w=O['AL_SHUFFLE_W'])
    for kind, y, p in items:
        if kind == 'hdr': heading(s, tall, p, y)
        elif grid: tile(s, tall, y, *p)
        else: row(s, tall, y, p[1])
    view = tall.crop((0, scroll, W, scroll + VIEW))
    # the pinned heading: the section at the view's top, pushed up by the next heading
    heads = [(y, p) for kind, y, p in items if kind == 'hdr']
    cur = [(y, p) for y, p in heads if y < scroll]
    if cur:
        nxt = [y for y, p in heads if y >= scroll]
        top = min(0, nxt[0] - scroll - HDR) if nxt else 0
        heading(s, view, cur[-1][1], top, band=True)
    im = Image.new('RGBA', (W, WIN), (0, 0, 0, 255))
    im.alpha_composite(view, (0, NAV))
    PS.navbar(s, im, scroll - (O['AL_HEAD_COLLAPSE'] - gone - O['SG_COLLAPSE']), None, name, True, True)
    return im


def widest(s):
    return max((s.font.width(PS.tr(s, k), HPX), PS.tr(s, k)) for k in KEYS)


def sheet(s, out):
    panels = [('Lambkin grid', page(s, 'Graham Lambkin', LAMBKIN, True)), ('Lambkin grid, scrolled', page(s, 'Graham Lambkin', LAMBKIN, True, 560)),
              ('Lambkin list', page(s, 'Graham Lambkin', LAMBKIN, False)), ('Lambkin list, pinned', page(s, 'Graham Lambkin', LAMBKIN, False, 330)),
              ('Shadow Ring grid', page(s, 'The Shadow Ring', SHADOW, True)), ('Shadow Ring list', page(s, 'The Shadow Ring', SHADOW, False))]
    pad, lab = 16, 22
    im = Image.new('RGB', (len(panels) * (W + pad) + pad, WIN + lab + 2 * pad), (0x2A, 0x2A, 0x2A))
    dr = ImageDraw.Draw(im)
    for i, (title, p) in enumerate(panels):
        x = pad + i * (W + pad)
        im.paste(p.convert('RGB'), (x, pad))
        dr.text((x, pad + WIN + 6), title, fill=GREY, font=PI.ANN)
    PI.save_compact(im, out)
    print('wrote', out, im.size)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('workdir'); ap.add_argument('outdir'); ap.add_argument('--lang', nargs='*')
    a = ap.parse_args()
    sdir = os.path.join(a.workdir, PI.RAW, 'strings')
    locs = sorted(f[:-4] for f in os.listdir(sdir) if f.endswith('.bin'))
    width = {loc: widest(PI.Side(a.workdir, True, loc)) for loc in locs}
    for loc in locs: print(f'{loc}: widest heading {width[loc][1]!r} {width[loc][0]} px (box {TEXT_W})')
    langs = a.lang or ['en_US', max(locs, key=lambda loc: width[loc][0])]
    os.makedirs(a.outdir, exist_ok=True)
    for loc in dict.fromkeys(langs): sheet(PI.Side(a.workdir, True, loc), os.path.join(a.outdir, f'sections-{loc}.png'))


if __name__ == '__main__': main()
