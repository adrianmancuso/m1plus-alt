#!/usr/bin/env python3
"""The asset of the Navidrome root page (patch/ndroot.c, docs/modules/subsonic.md ND-11): the stock navbar (Back, the "..." capsule's left cap on the 214 slot, then Now Playing's
right cap; the hidden Search button is the capsule's left cap on the 168 slot while a server is saved) over a stock list holding one column: the large title, a grey status line under it (a 14 px glyph, nd_st_icon / the spinner nd_st_spin, then "Synced 5m ago"), seven menu rows (Albums, Artists, Songs, Playlists, Folders,
Favorites, Downloaded: the Main Menu rows' look, a 24 px glyph, the 21 px label, the shared chevron, a hairline) and a grey footer (nd_foot: "2431 songs", the library's footer) under them. The "..." card is the shared view-sort card
with two action rows, Sync Now and Server Settings (patch/ndroot.c; vs_item6 / vs_item7). Hidden over the list, the shared empty state of a page with no server
saved (the Find Cover block: tools/pod_ui.py OA_ES_*): a plug, "Not Connected", one sentence and the Add Server pill, and its own copy of the large title. The rows are named pod_row0..5
(the payload binds them); nothing here has a colour of its own (white, the grey of the cards and the Main Menu's hairline)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pod_roles import SUB_RGB

PP_TITLE_H, PP_LINE_Y, PP_LINE_H = 52, 52, 20   # patch/offsets.inc: the large title, then the grey line under it (the podcast pages' refresh line)
BIG_H = PP_LINE_Y + PP_LINE_H + 8   # the top item: the large title and the status line under it (the first row's centre lies 80 + 26 px down the page)
ES_DL_GAP = 12      # the empty state's Downloaded pill under the Add Server pill
ROW_H = 52          # tools/pod_ui.py ROW_H
FOOT_H = 64         # the footer's item: patch/offsets.inc SG_FOOT_H (the label SG_FOOT_GAP under the last row) and 12 px of air; the column is then 456 px of the 400 px list, so the offset reaches SG_COLLAPSE 46 (max 56)
SPIN_PX = 14        # the status glyph and the spinner (mod_icons nd_st_*, the Wi-Fi page's wf_spin frames)
SPIN_GAP = 6        # the glyph to the text
ICON_X, ICON_PX = 16, 24
TEXT_X = 56         # the label, after the glyph (patch/radiopage.c RP_TEXT_X)
CHEV_X, TEXT_END = 288, 278   # the shared list chevron's left edge and where a row with one ends its text
HAIR_RGB = '#222222'          # patch/offsets.inc LIST_HAIR
STATUS_PX = 15
GREY = SUB_RGB            # the empty state's sentence: the secondary grey (tools/pod_ui.py SUB_RGB)
ROW_GREY = SUB_RGB        # the status line: the grey must pass the build's 4.5:1 check on black (tools/mod_theme.py)
ROWS = (('Albums', 'pod_ic_albums'), ('Artists', 'pod_ic_artists'), ('Songs', 'pod_ic_songs'), ('Playlists', 'pod_ic_playlists'), ('Folders', 'pod_ic_folders'), ('Favorites', 'pod_ic_fav'), ('Downloaded', 'pod_sb_download'))


def column():
    """[(name, y, h)] of the column the stock layouter stacks, from y 0 in the scroll view, and its end."""
    y, out = 0, []
    out.append(('nd_top', y, BIG_H)); y += BIG_H
    for i in range(len(ROWS)):
        out.append((f'pod_row{i}', y, ROW_H)); y += ROW_H
    out.append(('nd_end', y, FOOT_H)); y += FOOT_H
    return out, y


def _row(i, label, icon, h):
    """A menu row: a stock list_item (the stock press look), the glyph, the stock label, the chevron and the hairline from the label to x 310 (the Radio page's rows: the theme's full-width border is off)."""
    from pod_ui import Widget, styled, STATES, CHEV_BTN_X
    from mod_icons import ROW_STATES
    import pod_i18n
    item = Widget('list_item', 0, 0, 310, h, [('name', f'pod_row{i}'), ('style', 'list_item_style')])
    item.children.append(Widget('image', ICON_X, (ROW_H - ICON_PX) // 2, ICON_PX, ICON_PX, [('name', f'pod_icon{i}'), ('image', icon), ('draw_type', 'icon'), ('sensitive', 'false')]))
    item.children.append(Widget('hscroll_label', TEXT_X, 0, TEXT_END - TEXT_X, h, [('name', f'pod_label{i}'), ('style', 'srlabel_leftwhite21_style'), pod_i18n.text_prop(label),
                                                                                   ('only_parent_focus', 'true'), ('ellipses', 'true'), ('yoyo', 'true'), ('loop', 'true')]))
    item.children.append(Widget('image', CHEV_BTN_X, 0, 13, ROW_H - 1, [('name', f'pod_chev{i}'), ('image', 'right_arrow'), ('draw_type', 'icon'), ('sensitive', 'false')]))
    for st in ROW_STATES: item.set(f'style:{st}:border_width', '0')   # the theme's full-width bottom border off (tools/mod_icons.py apply_pod_rows does the same): the inset hairline is the row's only line, as on the Radio page
    hair = Widget('view', TEXT_X, h - 1, 310 - TEXT_X, 1, [('name', f'pod_hair{i}'), ('sensitive', 'false')])   # under every row, the last too (patch/radiopage.c rp_paint_rows)
    for st in STATES: styled(hair, (st,), 'bg_color', HAIR_RGB)
    item.children.append(hair)
    return item


def build(page):
    from pod_ui import (Widget, styled, scroll_text, large_title, navbar, stock_list, nav_fade, cards_spacer, hidden, view_sort_card, wf_image, label as plain_label, SG_FOOT_RGB, VS_SORT_KEYS, _oa_label, _oa_pill, oa_es_layout, OFFSETS, STATES,
                        OA_ES_ICON, OA_ES_TITLE_H, OA_ES_TEXT_H, OA_ES_TEXT_W, OA_ES_PILL_W, OA_ES_PILL_H, OA_ES_TEXT_PX, SCREEN_W, NAVBAR_H)
    import pod_i18n
    root = Widget('window', 0, 0, 0, 0, [('name', page.name)])
    styled(root, ('normal', 'disable', 'focused'), 'bg_color', '#000000')
    nb = navbar(page.title, more_left=True, search=True)   # the capsule [Search | ... | Now Playing]: the "..." (btn_more: the Sync Now / Server Settings card) is the left cap and Search (hidden: patch/ndroot.c) goes in front of it
    hidden(nb.children[0])   # the small title stays (names are kept) but the large one speaks: the column starts with it
    root.children.append(nb)
    lv = stock_list([], True)
    lv.set('name', 'nd_list')
    sv = lv.children[0]

    def big(name):
        return large_title(name, page.title, STATES)
    placed, end = column()
    for name, y, h in placed:
        if name == 'nd_top':
            it = cards_spacer(name, h)
            it.children.append(big('nd_big'))
            ix = OFFSETS['SG_TITLE_X']
            iy = PP_LINE_Y + (PP_LINE_H - SPIN_PX) // 2
            it.children.append(wf_image('nd_st_icon', ix, iy, SPIN_PX, SPIN_PX, 'nd_st_ok', 'default'))
            it.children.append(hidden(wf_image('nd_st_spin', ix, iy, SPIN_PX, SPIN_PX, 'wf_spin0', 'default')))
            tx = ix + SPIN_PX + SPIN_GAP
            it.children.append(scroll_text('nd_status', tx, PP_LINE_Y, OFFSETS['SG_TITLE_X'] + OFFSETS['SG_TITLE_W'] - tx, PP_LINE_H, STATUS_PX, ROW_GREY, 'left'))
        elif name.startswith('pod_row'):
            i = int(name[7:])
            it = _row(i, ROWS[i][0], ROWS[i][1], h)
        else:   # the end: the library's footer, the count of the synced songs (empty until the first sync)
            it = cards_spacer(name, h)
            foot = plain_label('nd_foot', OFFSETS['SG_HDR_X'], OFFSETS['SG_FOOT_GAP'], SCREEN_W - 2 * OFFSETS['SG_HDR_X'], OFFSETS['SG_FOOT_TEXT_H'], '', OFFSETS['SG_FOOT_PX'], SG_FOOT_RGB, 'left')
            foot.set('sensitive', 'false')
            styled(foot, ('normal',), 'text_align_v', 'middle')
            it.children.append(foot)
        it.y = y
        sv.children.append(it)
    root.children.append(lv)
    root.children.append(nav_fade(shown=False))   # patch/ndroot.c shows it while the list is scrolled (at rest it would darken the large title)
    # the shared empty state: the block of the Find Cover page, its own large title (the list's is hidden with it)
    root.children.append(hidden(big('nd_es_big')))
    root.children[-1].y = NAVBAR_H
    iy, ty, xy, py = oa_es_layout('pod_es_plug', 'text', True)
    root.children.append(hidden(Widget('image', (SCREEN_W - OA_ES_ICON) // 2, iy, OA_ES_ICON, OA_ES_ICON, [('name', 'nd_es_icon'), ('image', 'pod_es_plug'), ('draw_type', 'center'), ('sensitive', 'false')])))
    root.children.append(hidden(_oa_label('nd_es_title', 16, ty, 288, OA_ES_TITLE_H, 18, '#FFFFFF', text='Not Connected')))
    root.children.append(hidden(_oa_label('nd_es_text', (SCREEN_W - OA_ES_TEXT_W) // 2, xy, OA_ES_TEXT_W, OA_ES_TEXT_H, OA_ES_TEXT_PX, GREY, text='Navidrome, Gonic, Airsonic and other Subsonic servers', valign='top')))
    pill = _oa_pill('nd_es_pill', (SCREEN_W - OA_ES_PILL_W) // 2, py, OA_ES_PILL_W, OA_ES_PILL_H)
    pill.set(*pod_i18n.text_prop('Add Server'))
    root.children.append(pill)
    dl = _oa_pill('nd_es_dl', (SCREEN_W - OA_ES_PILL_W) // 2, py + OA_ES_PILL_H + ES_DL_GAP, OA_ES_PILL_W, OA_ES_PILL_H)   # downloads stay on the card after Sign Out: reachable without a server
    dl.set(*pod_i18n.text_prop('Downloaded'))
    root.children.append(dl)
    scrim, card = view_sort_card(sort_keys=('Name',) * len(VS_SORT_KEYS), act_keys=('Sync Now', 'Server Settings'), act_glyphs=('pod_ic_vsrefresh', 'pod_ic_vsserver'))
    root.children.extend((scrim, card))   # last: above everything (the "..." card; vs_bind offers the two action rows, Server Settings alone with no server saved)
    return root


def build_folders(page):
    """The Folders browser (patch/ndfolders.c, docs/modules/subsonic.md "Folders"): the local Folders page's look (tools/pod_ui.py build_folders_page) over the Artists page's index: the glass navbar with Back, the
    small title and Now Playing's disc (no "..."), a stock list holding one content view that paints the rows, the large title and the hidden Play / Shuffle pills in it, the A-Z letters and rail beside it, the
    state line and the loading spinner, the row "..." sheet last."""
    from pod_ui import (Widget, styled, large_title, navbar, stock_list, nav_fade, hidden, sg_pill, row_menu, azlist_labels, azlist_rail, wf_image, label, style_labels, room_y,
                        SG_PILL_PRESS_RGB, OFFSETS, SCREEN_W, GRID_VIEW_H, HINT_RGB, WF_SPIN_PX, LIST_TITLE_PX, INK_RGB)
    o = OFFSETS
    root = Widget('window', 0, 0, 0, 0, [('name', page.name)])
    styled(root, ('normal', 'disable', 'focused'), 'bg_color', '#000000')
    nb = navbar(page.title)
    nb.children[0].set('visible', 'false')   # the small title: the payload shows it once the large title has scrolled away
    root.children.append(nb)
    lv = stock_list([], True)
    lv.set('name', 'nf_listview')
    sv = lv.children[0]
    sv.set('name', 'nf_scrollview')
    grid = Widget('view', 0, 0, SCREEN_W, GRID_VIEW_H, [('name', 'view_grid')])
    styled(grid, ('normal',), 'bg_color', '#000000')
    grid.children = [large_title('nf_title', page.title), hidden(sg_pill('btn_play', o['SG_PILL_X0'], o['SG_PILL_Y'], 'Play', 'sg_play', down=SG_PILL_PRESS_RGB)),
                     hidden(sg_pill('btn_shuffle', o['SG_PILL_X1'], o['SG_PILL_Y'], 'Shuffle', 'sg_shuffle', down=SG_PILL_PRESS_RGB))]
    sv.children.append(grid)
    root.children.append(lv)
    root.children.append(nav_fade(shown=False))   # patch/ndfolders.c shows it while yoffset > 0
    root.children.append(hidden(label('label_status', 10, room_y(30), SCREEN_W - 20, 30, '', 20, HINT_RGB)))
    root.children.append(hidden(wf_image('nf_spin', (SCREEN_W - WF_SPIN_PX) // 2, room_y(WF_SPIN_PX), WF_SPIN_PX, WF_SPIN_PX, 'wf_spin0', 'default')))   # ls_spin under the large title
    root.children += style_labels((('label_row_title', LIST_TITLE_PX, INK_RGB),))
    root.children.extend(azlist_labels())
    root.children.extend(azlist_rail())
    root.children.extend(row_menu())   # last: above everything (the song rows' "..." sheet, patch/rowmenu.c)
    return root
