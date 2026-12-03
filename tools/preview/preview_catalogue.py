#!/usr/bin/env python3
"""Approximate PIL mock-up of a record label's page (patch/albums.c al_paint_label, al_pills; docs/modules/labels.md "Label page"): the large title, the count line
("4 albums · 2 artists", label_row_sub's style at AL_LB_META_Y), the Play and Shuffle pills at AL_LB_PILL_Y (Play alone AL_PLAY_SOLO_W wide while the Shuffle buttons are
hidden), the folder's logo and about text AL_LB_GAP under them, then the albums as list rows (cover, title over artist) under their section headers.
Drawn from the built tree (font, icons) and the payload's constants (offsets.inc); the count line's words come from tools/pod_i18n.py (a tree built before the keys lacks them);
the covers and logo are stand-ins. Not pixel-exact AWTK.

  preview_catalogue.py WORKDIR OUTDIR [--lang CODE ...]

WORKDIR is a built tree (work/mod-release or work/check/release/work/mod-release). Writes catalogue-<lang>.png to OUTDIR (en_US and ru_RU by default): Shuffle Buttons on and off,
with a folder, and scrolled.
"""
import argparse, os, sys
from PIL import Image, ImageDraw
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import preview_icons as PI
import preview_songs as PS
from preview_sections import HPX, HX, W, WIN, NAV, VIEW, HDR, ROW, RGAP, GREY
from preview_artists_photo import chevron, COMMON, HAIR
import pod_i18n

O = PI.offsets()
ALBUMS = [('Alpha', 'Kye Trio', 0), ('Beta Sessions, Recorded Live at the Old Church', 'Kye Trio', 1), ('Gamma', 'The Lambkins', 2), ('Kye Record', 'Kye Trio', 3)]
SHELF = [ALBUMS[3], ALBUMS[0], ALBUMS[2]]   # shelf order, not the alphabet
ABOUT = ['Founded in 1998 by two friends in a', 'rented room; home of drone, tape music', 'and the occasional pop record.']


def counted(loc, n, one, many):
    return pod_i18n.TEXT[one if n == 1 else many][loc].replace('%d', str(n))


def meta(loc, albums):
    """al_label_meta: the album count, then the distinct artists' (none: the albums alone)."""
    artists = {a.lower() for _, a, _ in albums if a}
    line = counted(loc, len(albums), '%d album', '%d albums')
    return line + ' · ' + counted(loc, len(artists), '%d artist', '%d artists') if artists else line


def heading(s, im, letter, y, band=False):
    """A section header: the letter SG_HDR_PX px at SG_HDR_X; the pinned copy on its black band."""
    if band: ImageDraw.Draw(im).rectangle((0, y, W - 1, y + HDR - 1), fill=(0, 0, 0))
    s.text(im, HX, y + (HDR - 1) / 2, letter, HPX)


def row(s, im, y, it):
    title, artist, ci = it
    im.alpha_composite(PI.rounded(PI.sample_cover(PI.ALBUMS[ci][2], O['LIST_ART']), O['LIST_R']), (O['LIST_ART_X'], y + O['LIST_ART_Y']))
    room = O['LIST_TEXT_W_CHEV']
    s.text(im, O['LIST_TEXT_X'], y + O['LIST_TITLE_Y'] + O['LIST_TITLE_H'] / 2, s.clip(title, 21, room), 21)
    s.text(im, O['LIST_TEXT_X'], y + O['LIST_SUB_Y'] + O['LIST_SUB_H'] / 2, s.clip(artist, 18, room), 18, GREY)
    ImageDraw.Draw(im).rectangle((O['LIST_TEXT_X'], y + ROW - 1, O['LIST_HAIR_END'] - 1, y + ROW - 1), fill=HAIR)
    bar, mask = chevron()
    im.paste(bar, (O['LIST_CHEV_X'], y + (ROW - COMMON['POD_CHEV_H']) // 2), mask)


def shelf_meta(loc, n, missing):
    """al_shelf_meta: the album count, then what is not on this card."""
    line = counted(loc, n, '%d album', '%d albums')
    return line + ' · ' + counted(loc, missing, "1 album isn't on this card", "%d albums aren't on this card") if missing else line


def page(s, loc, name, shuf=True, folder=False, scroll=0, shelf=False):
    """al_top: the pills end at AL_LB_PILLS_END; the folder AL_LB_GAP under them; the first row GRID_ROW_GAP under what is last.
    shelf: an Onpu shelf's page (albums_open_shelf): the rows in the shelf's order with no section headers, Play alone, the count line with what is missing."""
    base = O['AL_LB_PILLS_END']
    y = base
    if folder: y = base + O['AL_LB_GAP'] + O['AL_LB_LOGO'] + O['AL_LB_GAP'] + len(ABOUT) * O['AL_LB_PITCH']
    y += RGAP
    items = []
    if shelf:
        for it in SHELF: items.append(('row', y, it)); y += ROW
    else:
        for letter, group in (('A', ALBUMS[:1]), ('B', ALBUMS[1:2]), ('G', ALBUMS[2:3]), ('K', ALBUMS[3:])):
            items.append(('hdr', y, letter)); y += HDR
            for it in group: items.append(('row', y, it)); y += ROW
    h = y + RGAP
    scroll = max(0, min(scroll, h - VIEW))
    tall = Image.new('RGBA', (W, max(h, scroll + VIEW)), (0, 0, 0, 255))
    s.text(tall, O['SG_TITLE_X'], O['SG_TITLE_H'] / 2, PS.fit(s, name, 32, O['SG_TITLE_W']), 32)
    s.text(tall, O['SG_TITLE_X'], O['AL_LB_META_Y'] + O['AL_LB_META_H'] / 2, s.clip(shelf_meta(loc, len(SHELF), 2) if shelf else meta(loc, ALBUMS), 18, O['SG_TITLE_W']), 18, GREY)
    if shuf and not shelf:
        PS.pill(s, tall, O['AL_PLAY_X'], O['AL_LB_PILL_Y'], PS.tr(s, 'Play'), s.img('sg_play'), w=O['AL_PLAY_W'])
        PS.pill(s, tall, O['AL_SHUFFLE_X'], O['AL_LB_PILL_Y'], PS.tr(s, 'Shuffle'), s.img('sg_shuffle'), w=O['AL_SHUFFLE_W'])
    else:
        PS.pill(s, tall, O['AL_PLAY_X'], O['AL_LB_PILL_Y'], PS.tr(s, 'Play'), s.img('sg_play'), w=O['AL_PLAY_SOLO_W'])
    if folder:
        fy = base + O['AL_LB_GAP']
        ImageDraw.Draw(tall).rounded_rectangle((O['SG_TITLE_X'], fy, O['SG_TITLE_X'] + O['AL_LB_LOGO'] - 1, fy + O['AL_LB_LOGO'] - 1), 8, fill=(0xE8, 0xE2, 0xD0))
        s.text(tall, O['SG_TITLE_X'] + O['AL_LB_LOGO'] / 2, fy + O['AL_LB_LOGO'] / 2, 'KYE', 28, (0x20, 0x20, 0x20), 'm')
        for k, line in enumerate(ABOUT):
            s.text(tall, O['SG_TITLE_X'], fy + O['AL_LB_LOGO'] + O['AL_LB_GAP'] + k * O['AL_LB_PITCH'] + O['AL_LB_PITCH'] / 2, s.clip(line, 18, O['SG_TITLE_W']), 18, GREY)
    for kind, y, p in items:
        if kind == 'hdr': heading(s, tall, p, y)
        else: row(s, tall, y, p)
    view = tall.crop((0, scroll, W, scroll + VIEW))
    heads = [(y, p) for kind, y, p in items if kind == 'hdr']
    cur = [(y, p) for y, p in heads if y < scroll]
    if cur:
        nxt = [y for y, p in heads if y >= scroll]
        heading(s, view, cur[-1][1], min(0, nxt[0] - scroll - HDR) if nxt else 0, band=True)
    im = Image.new('RGBA', (W, WIN), (0, 0, 0, 255))
    im.alpha_composite(view, (0, NAV))
    PS.navbar(s, im, scroll, None, name, False, False)   # Cover Flow hidden: the "..." and Now Playing
    return im


def sheet(s, loc, out):
    name = 'Kye Records'
    panels = [('Shuffle Buttons on', page(s, loc, name)), ('Shuffle Buttons off', page(s, loc, name, shuf=False)),
              ('with a folder', page(s, loc, name, folder=True)), ('with a folder, scrolled', page(s, loc, name, folder=True, scroll=260)),
              ('an Onpu shelf, 2 missing', page(s, loc, 'Late Night', shelf=True))]
    pad, lab = 16, 22
    im = Image.new('RGB', (len(panels) * (W + pad) + pad, WIN + lab + 2 * pad), (0x2A, 0x2A, 0x2A))
    dr = ImageDraw.Draw(im)
    for i, (title, p) in enumerate(panels):
        x = pad + i * (W + pad)
        im.paste(p.convert('RGB'), (x, pad))
        dr.text((x, pad + WIN + 6), title, fill=GREY, font=PI.ANN)
    PI.save_compact(im, out)
    print('wrote', out, im.size, repr(meta(loc, ALBUMS)), s.font.width(meta(loc, ALBUMS), 18), 'px of', O['SG_TITLE_W'])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('workdir'); ap.add_argument('outdir'); ap.add_argument('--lang', nargs='*')
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)
    for loc in dict.fromkeys(a.lang or ['en_US', 'ru_RU']): sheet(PI.Side(a.workdir, True, loc), loc, os.path.join(a.outdir, f'catalogue-{loc}.png'))


if __name__ == '__main__': main()
