"""Artists: the list page and Cover Flow scoped to one artist."""
import os, struct
import mod_icons
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

VIEW_H, TOP, HDR, ROW, BOTTOM = O['GRID_VIEW_H'], O['SG_TITLE_H'], O['SG_HDR_H'], 52, 12
INSET = O['SG_RAIL_INSET']   # the rows give up this much on the right while the A-Z rail is shown (patch/azlist.c az_inset); rail off: the list-row spec (chevron x 288, text to 278, hairline to 310)
TEXT_X, TEXT_Y, TEXT_H, TEXT_END = 24, (52 - O['LIST_TITLE_H']) // 2, O['LIST_TITLE_H'], O['LIST_TEXT_X'] + O['LIST_TEXT_W_CHEV'] - INSET
CHEV_X, CHEV_W, CHEV_H = O['LIST_CHEV_X'] - INSET, 10, 16
PHOTO, PHOTO_X, NAME_X = 40, 16, 68   # a source's Artists rows: a 40 px circle at x 16, the name and the hairline from x 68; the library's rows keep TEXT_X
HAIR_END = O['LIST_HAIR_END'] - INSET
SCREEN_Y0, SC_YOFF = 80, O['SC_YOFF']   # the list's top on the screen (30 px system bar + 50 px navbar)


def artists_tests(ctx):
    """The menu's Artists row, the Artists page and Cover Flow scoped to one artist."""
    expect, page, cover_asset = ctx.expect, ctx.page, ctx.cover_asset
    import awtk_ui
    row = artists_row(page)
    open_ = PSYMS['artists_open']
    page_tests(expect, cover_asset)

    # 27. The menu's Artists row opens our list, not the stock Artists page; nothing else moved.
    m = artists_machine()
    m.call(PSYMS['on_row'], a0=PSYMS['pod_rows_0'] + 12 * row, count=5000000)
    expect(('window_open', 'm1plus_artists') in m.calls, 'the Artists row opens m1plus_artists')
    expect('stock_resume' not in m.names(), 'the Artists row no longer opens the stock page')
    P = pod_pages
    expect([(r.label, r.arg) for r in page.rows[:9] if r.action == P.ACT_HOME] == [],
           'no library row opens a stock Home page any more: Albums (the grid), Artists, Genres (our Artists page), Songs, Playlists (the mosaic grid) and Folders (our page) are ours')

    # 32. Tap an artist: Cover Flow on exactly that artist's albums (the stock loadAlbumList(0xf004)),
    #     titled with the artist, the All albums card last, the covers the library's cached files. These run in Album Artists (flat): an Artists-view
    #     artist's shelf follows his page's sections (test/pod/albums.py sections_order_tests).
    m = flat(artists_machine())
    m.call(open_, count=5000000)
    m.call(PSYMS['ar_open'], a0=0, count=8000000)
    open_calls = list(m.calls)
    expect(('window_open', 'm1plus_cover') in m.calls, 'an artist opens the Cover Flow page')
    la = [c for c in m.calls if c[0] == 'loadAlbumList']
    expect(la and la[0][1] == O['CLASS_ARTISTS'] and la[0][3] == 'Miles Davis', f'the stock artist query runs for that artist ({la[:1]})')
    expect(any(c[0] == '_deque_push_back' for c in m.calls), "the artist's row is copied")
    expect(('widget_set_text_utf8', m.widgets['label_title'], 'Miles Davis') in m.calls, 'the title is the artist')
    expect(('widget_set_text_utf8', m.widgets['label_album'], 'Bitches Brew') in m.calls, 'the first album is centred')
    expect('pthread_create' not in m.names(), "the library's cached covers are used: nothing to build")
    expect(not any(c[0] in ('open', 'read') and c[1].endswith('coverflow-position') for c in m.calls),
           "the main Cover Flow's last album is not read")
    jazz = art_file(fnv(fnv(O["FNV_SEED"], "Various Artists"), "Jazz Hits"))
    loads = [c[1] for c in open_calls if c[0] == 'widget_load_image']   # decoded when the shelf is built (the centre) ...
    for _ in range(10):                                                  # ... and by the loader, one a tick, not in paint
        if not any(c[0] == 'timer_add' and c[1] == PSYMS['on_load'] for c in m.calls): break
        m.call(PSYMS['on_load'], count=20000000)
        loads += [c[1] for c in m.calls if c[0] == 'widget_load_image']
    expect(('file://' + jazz) in loads, f"the compilation shows the library's cover file ({loads})")
    expect(not any('00000000' in u for u in loads), 'the card has no cover file of its own')
    files = [u for u in loads if u.startswith('file://')]
    expect(len(files) == len(set(files)) == 3, f'the shelf asks for nothing past its ends: three albums, each once ({files})')
    paint(m)
    expect(not any(c[0] in ('widget_load_image', 'fopen', 'access') for c in m.calls), 'paint loads nothing')
    put_value(m, 3); m.call(PSYMS['on_changed'], count=2000000)
    card = ('widget_set_text_utf8', m.widgets['label_album'], 'All albums') in m.calls
    put_value(m, 4); m.call(PSYMS['on_changed'], count=2000000)
    expect(card and not any(c[0] == 'widget_set_text_utf8' for c in m.calls), 'three albums and the All albums card, no more')
    put_value(m, 0); m.call(PSYMS['on_changed'], count=2000000)
    b, data, w, h = m.bitmap
    frame = bytes(m.u.mem_read(data, w * h * 4))
    host = host_frame(0, ring=[None] * 3 + [True] * 4)
    # q2-pod's bounded artist shelf: nothing left of the first album, no repeats
    expect(frame == host, 'at the first album nothing is drawn to its left (the host frame of that ring)')

    # 32b. Landscape on an artist's Cover Flow (the choice is shared with the main one): the body-sized frame, the card's
    #      caption All albums over the artist, and the shelf still has its ends.
    lw, lh = O['CFL_W'], O['CFL_H']
    ml = flat(artists_machine()); ml.fs['/mnt/data/m1plus/coverflow-landscape'] = b'1\n'; ml.canvas_mem = ml.alloc(0x80)
    ml.call(open_, count=5000000); ml.call(PSYMS['ar_open'], a0=0, count=8000000)
    expect([(c[1], c[2]) for c in ml.calls if c[0] == 'bitmap_create_ex'] == [(lh, lw)], 'the artist\'s Cover Flow opens in landscape when that is saved')
    def paint_land(m):
        ev = m.alloc(0x40); m.u.mem_write(ev, bytes(0x40)); m.setword(ev + O['EVENT_PAINT_CANVAS'], m.canvas_mem)
        m.glyphs.clear(); m.call(PSYMS['on_paint'], a0=0, a1=ev, count=400000000)
    put_value(ml, 3); ml.call(PSYMS['on_changed'], count=2000000); paint_land(ml)
    text = lambda size: ''.join(chr(c) for c, s in ml.glyphs if s == size)
    expect(text(22).startswith('All albums') and text(18).startswith('Miles Davis'), 'the card reads All albums over the artist in landscape too')
    put_value(ml, 0); ml.call(PSYMS['on_changed'], count=2000000); paint_land(ml)
    b, data, w, h = ml.bitmap
    frame = bytes(ml.u.mem_read(data, w * h * 4))
    host = host_frame(0, ring=[None] * 3 + [True] * 4, land=True)
    at = lambda x, y: (x * lh + lh - 1 - y) * 4
    ok = all(frame[at(x, y):at(x, y) + 4] == host[at(x, y):at(x, y) + 4]
             for y in range(0, O['CFL_ALBUM_Y'] - 6, 3) for x in range(0, lw, 2))
    expect(ok, 'at the first album nothing is drawn to its left in landscape (the host frame of that ring)')

    # 33. The card: All albums over the artist; it opens our Songs page on all the artist's songs (the Songs button's call: the artist is put into the
    #     browsing record by loadAlbumList(0xf004, artist), loadAlbumdetailList turns it into the All songs class 0xff11), not an album page.
    put_value(m, 3)
    m.call(PSYMS['on_changed'], count=2000000)
    expect(('widget_set_text_utf8', m.widgets['label_album'], 'All albums') in m.calls, 'the card reads All albums')
    expect(('widget_set_text_utf8', m.widgets['label_artist'], 'Miles Davis') in m.calls, 'over the artist')
    m3 = flat(artists_machine()); m3.call(open_, count=5000000); m3.call(PSYMS['ar_open'], a0=0, count=8000000)
    put_value(m3, 3); m3.call(PSYMS['on_changed'], count=2000000)
    m3.tap(O['CF_CX'], count=900000000)
    calls = [c for c in m3.calls if c[0] in ('loadAlbumList', 'loadAlbumdetailList', 'window_open', 'navigator_to_with_context') and c[1] != 'm1plus_cover']
    la = [c for c in calls if c[0] == 'loadAlbumList']
    expect([c[:2] for c in calls][:3] == [('loadAlbumList', O['CLASS_ARTISTS']), ('loadAlbumdetailList', O['CLASS_ARTIST_ALBUMS']), ('window_open', 'm1plus_songs')]
           and la[0][3] == 'Miles Davis' and not any(c[0] == 'navigator_to_with_context' and c[1] == 'albuminfo_page' for c in calls),
           f'a tap on the card opens our Songs page on the artist\'s songs, no album page ({calls})')
    expect(not any(c[0] in ('list_item_create', 'loadSongList') for c in m3.calls), 'no track list or play code of our own')
    m3 = flat(artists_machine()); m3.windows['m1plus_songs'] = 0; m3.call(open_, count=5000000); m3.call(PSYMS['ar_open'], a0=0, count=8000000)
    put_value(m3, 3); m3.call(PSYMS['on_changed'], count=2000000)
    m3.tap(O['CF_CX'], count=900000000)
    expect(('navigator_to_with_context', 'albuminfo_page', O['CLASS_ARTIST_ALBUMS'], 3) in m3.calls and ('albumcoverinfo_init', m3.opened_album[2]) in m3.calls,
           'a Songs page that will not open: the card falls back to the plain stock albuminfo_page on the All songs row')

    # 34. A centre album: the same, with its own row; Back from the covers returns to the Artists list.
    put_value(m, 1)
    m.call(PSYMS['on_changed'], count=2000000)
    m.tap(O['CF_CX'])
    expect(('navigator_to_with_context', 'albuminfo_page', O['CLASS_ARTIST_ALBUMS'], 1) in m.calls
           and m.read_cstr(m.word(m.deques[m.opened_album[2]][1] + O['REC_ALBUM'])) == 'Jazz Hits',
           'the centre album opens as the stock artist page opens it (class 0xff01, its row)')
    m.call(PSYMS['on_back'], count=2000000)
    expect('navigator_back' in m.names(), 'Back from the covers returns to the Artists list')

    # 35. The shelf has ends: a drag right from the first album does not wrap to the card, a drag
    #     left from the card does not wrap to the first album.
    put_value(m, 0)
    m.touch('down', 60, t=9000); m.touch('move', 120, t=9300); m.touch('move', 200, t=9600)
    off = struct.unpack('<i', struct.pack('<I', shelf_off(m) & 0xffffffff))[0]
    m.touch('up', 200, t=9900); m.settle()
    expect(0 < off <= O['CF_VIEW_H'] * O['OVER_NUM'] // O['OVER_DEN'] and shelf_off(m) == 0 and shelf_value(m) == 0 and not any(c[0] == 'set_value' for c in m.calls),
           f'the first album is an end: stretched by the rubber band (xoffset {off}), then back at 0 with no wrap')
    put_value(m, 3)
    m.touch('down', 250, t=12000); m.touch('move', 150, t=12300); m.touch('move', 20, t=12600)
    m.touch('up', 20, t=12610); m.settle()
    expect(not any(c[0] == 'set_value' for c in m.calls), 'the card is the other end')
    put_value(m, 3)
    m.touch('down', 100, t=15000); m.touch('move', 200, t=15300); m.touch('move', 290, t=15600)
    m.touch('up', 290, t=15900); m.settle()
    expect(('set_value', 1) in m.calls, 'a drag of two spacings from the card goes back two albums')

    # 36. Closing: the scoped page writes no last album, and the main Cover Flow still reads its own.
    m.call(PSYMS['on_destroy'], count=2000000)
    expect(not any(c[0] in ('open', 'write', 'rename') and 'coverflow-position' in str(c) for c in m.calls), "scoped browsing leaves the main Cover Flow's last album alone")
    expect(sum(1 for c in m.calls if c[0] == 'deque_destroy') >= 2, "the artist's albums and row are freed")
    m.fs['/mnt/mmc/.m1plus/coverflow-position'] = b'1234abcd\n'
    m.call(PSYMS['coverflow_open'], count=8000000)
    expect(('open', '/mnt/mmc/.m1plus/coverflow-position', 0) in m.calls,
           'the main Cover Flow still reads its last album')

    # 37. One album: no card. No albums: the message. Cover Flow already open: refused.
    m = flat(artists_machine()); m.call(open_, count=5000000)
    m.call(PSYMS['ar_open'], a0=1, count=8000000)
    shown =('widget_set_text_utf8', m.widgets['label_album'], 'Pastel Blues') in m.calls
    put_value(m, 1); m.call(PSYMS['on_changed'], count=2000000)
    expect(shown and not any(c[0] == 'widget_set_text_utf8' for c in m.calls), 'an artist with one album gets no card')
    put_value(m, 0)
    r2 = m.call(PSYMS['ar_open'], a0=0, count=200000)
    expect(('window_open', 'm1plus_cover') not in m.calls, f'Cover Flow does not open twice ({r2}, {m.calls[:6]})')
    m = flat(artists_machine()); m.call(open_, count=5000000)
    m.call(PSYMS['ar_open'], a0=2, count=8000000)
    expect('view' not in m.names() and
           any(c[0] == 'widget_set_text_utf8' and c[2] == 'No albums' for c in m.calls),
           'an artist without albums says No albums')
    expect(m.props.get((m.widgets['view_covers'], 'sensitive')) == 0, 'and its empty frame takes no touch')

    # 38. Kill switch: the entry falls through, so neither page can open.
    m = artists_machine(); m.present.add('/mnt/mmc/m1plus-off')
    m.call(PSYMS['m1plus_home_click'], a0=m.icon(str(pod_pages.HOME_ENTRY)), count=200000)
    expect('window_open' not in m.names() and 'stock_resume' in m.names(), 'the kill switch keeps Artists closed')

    # 39. The scoped page's hit test: the covers take touches through the touch layer.
    m = flat(artists_machine()); m.call(open_, count=5000000); m.call(PSYMS['ar_open'], a0=0, count=8000000)
    got = stock_target(m, cover_page_tree(m, cover_asset), 160, CF_FRAME_Y + 80)
    expect(got[-1] == 'touch_layer', f"the artist's covers take touches ({got})")

    # 39b. The Songs button (btn_songs): our Songs page on all the artist's songs. The capsule's left cap on the 214 slot, Now Playing its right cap, the same for
    #      one album or many (every artist or composer whose stock list had the All songs row); never on the main Cover Flow or while preparing.
    tree = awtk_ui.parse(open(cover_asset, 'rb').read())
    flags = lambda w: {k: v for k, v in w.props}
    sb = tree.find('btn_songs')
    expect(sb and (sb.x, sb.y, sb.w, sb.h) == (O['NAV_VIEW_X'], 0, O['NAV_VIEW_W'], pod_ui.NAVBAR_H)
           and flags(sb).get('visible') == 'false' and flags(sb).get('sensitive') == 'false' and 'pod_nav_listl_down' in str(sb.props) and 'pod_nav_listl' in str(sb.props)
           and mod_icons.NAV_VIEW_POS['pod_nav_listl'] == 'left' and 'NAV_SONGS_X' not in O,
           'the asset has the Songs button at x 214, 46 wide, hidden and insensitive, with its left-cap glyph and pressed glyph')
    expect(tree.find('btn_allalbums') is None and flags(tree.find('btn_backtoplayer')).get('style:normal:icon') == 'ah_nav_np',
           'the asset has no All albums button, and Now Playing is the disc (the main Cover Flow keeps it)')
    def seed(m): m.props[(m.widgets['label_title'], 'x')] = 58; m.props[(m.widgets['label_title'], 'h')] = 22
    def scentre(m):
        b = node(cover_page_tree(m, cover_asset), 'btn_songs')
        return b.x + b.w // 2, b.y + b.h // 2
    def songs_shown(m): return m.props.get((m.widgets['btn_songs'], 'visible')) == 1 and m.props.get((m.widgets['btn_songs'], 'sensitive')) == 1
    def hit(m, name): return stock_target(m, cover_page_tree(m, cover_asset), *scentre(m))[-1] == name
    def np_cap(m):
        np = m.widgets['btn_backtoplayer']
        return (m.props.get((np, 'style:normal:icon')), m.props.get((np, 'style:over:icon')), m.props.get((np, 'style:pressed:icon')))
    for a0, what in ((0, 'with the card (two albums)'), (1, 'with one album (no card)')):
        m = flat(artists_machine()); seed(m); m.call(open_, count=5000000); m.call(PSYMS['ar_open'], a0=a0, count=8000000)
        opened = list(m.calls)   # (the touch simulation below clears m.calls)
        expect(songs_shown(m) and not any(c[0] == 'widget_move' and c[1] == m.widgets['btn_songs'] for c in opened),
               f'an artist {what}: Songs is shown, at the asset\'s x 214 (not moved)')
        expect(('widget_resize', m.widgets['label_title'], O['NAV_VIEW_X'] - 58, 22) in opened,
               f'an artist {what}: the title ends before the capsule ({[c for c in opened if c[0] == "widget_resize" and c[1] == m.widgets["label_title"]]})')
        expect(hit(m, 'btn_songs'), f'an artist {what}: a touch on Songs reaches it ({stock_target(m, cover_page_tree(m, cover_asset), *scentre(m))[-1]})')
        right = stock_target(m, cover_page_tree(m, cover_asset), O['NAV_VIEW_X'] + O['NAV_VIEW_W'] + 2, 25)[-1]
        expect(right == 'btn_backtoplayer', f'an artist {what}: right of Songs is Now Playing ({right})')
        expect(np_cap(m) == ('ah_nav_play', 'ah_nav_play', 'ah_nav_play_down'), f'an artist {what}: Now Playing is the capsule\'s right cap ({np_cap(m)})')
    m = flat(artists_machine()); seed(m); m.call(open_, count=5000000); m.call(PSYMS['ar_open'], a0=0, count=8000000)
    m.click('btn_songs', count=900000000)
    calls = [c for c in m.calls if c[0] in ('loadAlbumList', 'loadAlbumdetailList', 'window_open', 'navigator_to_with_context') and c[1] != 'm1plus_cover']
    expect([c[:2] for c in calls][:3] == [('loadAlbumList', O['CLASS_ARTISTS']), ('loadAlbumdetailList', O['CLASS_ARTIST_ALBUMS']), ('window_open', 'm1plus_songs')]
           and not any(c[0] == 'navigator_to_with_context' and c[1] == 'albuminfo_page' for c in calls), f'a tap opens our Songs page on the artist ({calls})')
    m.call(PSYMS['on_destroy'], count=2000000)
    m = flat(artists_machine()); seed(m); m.windows['m1plus_songs'] = 0; m.call(open_, count=5000000); m.call(PSYMS['ar_open'], a0=0, count=8000000)
    m.click('btn_songs', count=900000000)
    expect(('navigator_to_with_context', 'albuminfo_page', O['CLASS_ARTIST_ALBUMS'], 3) in m.calls, 'a page that will not open falls back to the stock album page on the All songs row')
    m = flat(artists_machine()); seed(m); m.windows['m1plus_songs'] = 0; m.call(open_, count=5000000); m.call(PSYMS['ar_open'], a0=1, count=8000000)
    m.click('btn_songs', count=900000000)
    expect(('navigator_to_with_context', 'albuminfo_page', O['CLASS_ARTIST_ALBUMS'], 1) in m.calls, 'and also for an artist whose card was dropped (one album: the All songs row is the second)')
    m = flat(artists_machine()); seed(m); m.call(open_, count=5000000); m.call(PSYMS['ar_open'], a0=2, count=8000000)
    m.click('btn_songs', count=2000000)
    expect(not songs_shown(m) and np_cap(m)[0] != 'ah_nav_play' and not [c for c in m.calls if c[0] in ('loadAlbumdetailList', 'navigator_to_with_context')],
           'an artist with no albums (No albums): no Songs button, Now Playing keeps its disc, a stray click opens nothing')
    mm = cover_machine(albums=3); seed(mm); mm.call(PSYMS['coverflow_open'], count=5000000)
    mm.click('btn_songs', count=2000000)
    expect(not songs_shown(mm) and np_cap(mm)[0] != 'ah_nav_play' and not any(c[0] == 'widget_resize' and c[1] == mm.widgets['label_title'] for c in mm.calls)
           and not [c for c in mm.calls if c[0] in ('loadAlbumdetailList', 'loadAlbumList', 'navigator_to_with_context')] and not hit(mm, 'btn_songs'),
           'the main Cover Flow keeps Songs hidden, Now Playing the disc and the title full width; a stray click does nothing')
    mp = flat(artists_machine()); seed(mp)
    for f in [f for f in mp.present if f.startswith('/mnt/mmc/.m1plus/covers/')]: mp.present.discard(f)
    mp.call(open_, count=5000000); mp.call(PSYMS['ar_open'], a0=0, count=8000000)
    mp.click('btn_songs', count=2000000)
    expect(not songs_shown(mp) and np_cap(mp)[0] != 'ah_nav_play' and not [c for c in mp.calls if c[0] in ('loadAlbumdetailList', 'navigator_to_with_context')],
           'while preparing the Songs button is hidden, Now Playing the disc, and a stray click does nothing')

    # closing frees the handle: a following main Cover Flow starts clean
    m.call(PSYMS['on_destroy'], count=2000000)


def ar_paint(m, off=0):
    """One EVT_AFTER_PAINT on the content view at scroll offset off: (blits, texts, styles, fills) of that frame."""
    m.setword(m.sv + SC_YOFF, off & 0xffffffff)
    ev = m.paint_event()
    m.setword(m.canvas + O['CANVAS_OY'], (SCREEN_Y0 - off) & 0xffffffff)
    m.blits.clear(); m.texts.clear(); m.text_styles.clear(); m.fills.clear()
    m.call(PSYMS['ar_on_paint'], a0=0, a1=ev, count=400000000)
    return list(m.blits), list(m.texts), list(m.text_styles), list(m.fills)


def rank_of(name):
    k = name_sort_key(name)
    return ord(k[0][1].upper()) - 64 if k and k[0][0] == 2 else 0


def sections_of(ranks):
    """The non-decreasing labelling with the most rows under their own letter (a tie starts a section late): [(first row, letter)] (patch/azlist.c az_sections, written again)."""
    best, came = [[0] * 27], []
    for k in ranks:
        prev, row, low = best[-1], [], []
        for r in range(27):
            d = prev[r] + (r == k)
            lower = r > 0 and row[r - 1] >= d
            row.append(row[r - 1] if lower else d); low.append(lower)
        best.append(row); came.append(low)
    lab, labels = 26, []
    for i in range(len(ranks) - 1, -1, -1):
        while lab and came[i][lab]: lab -= 1
        labels.append(lab)
    labels.reverse()
    return [(i, '#' if l == 0 else chr(64 + l)) for i, l in enumerate(labels) if i == 0 or l != labels[i - 1]]


class Model:
    """The page's geometry from the display-order names (the payload's, written again); the Unknown row (the name 'Unknown ...') takes the rank of the row before it."""
    def __init__(self, names, hh=HDR):   # hh: the header height, 0 with Section Headers off
        self.hh = hh
        ranks = []
        for i, n in enumerate(names): ranks.append(ranks[-1] if n.startswith('Unknown') and i else rank_of(n))
        self.n, self.secs = len(names), sections_of(ranks) if names else []
    def hdr_y(self, s): return TOP + s * self.hh + self.secs[s][0] * ROW
    def sec_of(self, i): return max(k for k, (st, _) in enumerate(self.secs) if st <= i)
    def row_y(self, i): return TOP + (self.sec_of(i) + 1) * self.hh + i * ROW
    def content(self): return TOP + len(self.secs) * self.hh + self.n * ROW + BOTTOM


def headers(m):
    """{content y: letter} of every section header the page paints (the pinned copy at the window's top excluded), over the whole content."""
    out, vh = {}, m.props.get((m.sv, 'virtual_h'), 0) or VIEW_H
    for off in range(0, max(vh - VIEW_H, 0) + 200, 200):
        _, texts, styles, _ = ar_paint(m, off)
        for (t, (x, y, w, h)), st in zip(texts, styles):
            if x == O['SG_HDR_X'] and st == 'label_hdr' and y > 0: out[y + off] = t
    return out


def card_texts(m):
    """The card's texts as the asset's labels give them (the machine measures a text from widget_get_text), and a 60 px measure: the card is fitted to 180 px."""
    for i, t in enumerate(('Name', 'Name', 'Name', 'Name', 'Artists', 'Album Artists', 'Search Artists')): m.wtext[m.widgets[f'vs_label{i}']] = t
    for i in range(4): m.wtext[m.widgets[f'vs_sub{i}']] = 'A–Z'
    m.measure = lambda t: 60


def pick(m, row, count=20000000):
    """Opens the "..." card and taps its row `row` (0 Name, 4 Artists, 5 Album Artists, 6 Search Artists)."""
    m.click('btn_more')
    return m.click(f'vs_item{row}', count=count)


def page_tests(expect, cover_asset):
    """The Artists page in the Songs page's manner: one painted content view in the stock list, section letters with a pinned header, the compact A-Z rail, the
    large title that collapses into the navbar, the rows' touch; the asset; Genres and Composers share all of it (genre_composer_tests)."""
    import awtk_ui, awtk_strings
    open_ = PSYMS['artists_open']
    asset = os.path.join(WORK, 'rootfs', 'release/assets/default/raw/ui/m1plus_artists.bin')

    # 28. Open: the stock Artists query and one copy of it, no widget per row, the handlers bound, the content as tall as the sections and rows make it
    m = artists_machine()
    expect(m.call(open_, count=5000000) == 0, 'artists_open returns 0')
    opened = list(m.calls)
    expect(('loadLocalClassList', O['CLASS_ARTISTS']) in opened and [c[2] for c in opened if c[0] == 'lib_deque_swap'] == [1] and 'deque_assign' not in [c[0] for c in opened]
           and m.deques[m.word(pod.DATA['PDEQ_SHOWLIST'][0])] == [], 'the list is the stock Artists query, taken and not copied: *pdeq_showlist is left empty')
    expect(not [c for c in opened if c[0] in ('list_item_create', 'hscroll_label_create', 'image_create', 'image_base_set_image')],
           'no widget is made per artist: the content view paints the rows')
    mod = Model(['Miles Davis', 'Nina Simone', 'Unknown Artist'])
    expect(mod.secs == [(0, 'M'), (1, 'N')], f'sections M, N (the Unknown row stays with the section before it): {mod.secs}')
    expect(m.props.get((m.sv, 'virtual_h')) == mod.content() and ('widget_resize', m.view, 320, mod.content()) in opened,
           f'the scroll_view and the content view are {mod.content()} px high (large title, two headers, three rows, the air under them)')
    expect(m.props.get((m.sv, 'yoffset')) == 0 and vis(m, 'artists_listview') == (1, 1) and vis(m, 'label_status')[0] == 0, 'the list shows, at the top; the message is hidden')
    for ev in ('EVT_AFTER_PAINT', 'EVT_POINTER_DOWN', 'EVT_POINTER_UP', 'EVT_POINTER_ABORT'):
        expect((m.view, O[ev]) in m.bound, f'the content view handles {ev}')
    expect(all((m.rail, O[e]) in m.bound for e in ('EVT_POINTER_DOWN', 'EVT_POINTER_MOVE', 'EVT_POINTER_UP', 'EVT_POINTER_ABORT', 'EVT_AFTER_PAINT')), 'the rail handles its touch and paints')
    expect((m.sv, O['EVT_SCROLL']) in m.bound and (m.sv, O['EVT_SCROLL_END']) in m.bound, 'the scroll_view\'s scroll events are bound (the title collapse, the fade)')
    expect([c for c in opened if c[0] == 'bitmap_create_ex'][:2] == [('bitmap_create_ex', O['SG_RAIL_DISC'], O['SG_RAIL_DISC']), ('bitmap_create_ex', CHEV_W, CHEV_H)],
           'the rail\'s disc and the chevron (a bitmap of our own, 10 x 16: the stock right_arrow is 13 x 22, and the loader only makes squares) are made at open')

    # 29. Paint: the names (the Albums page's tile text, 21 px white), the chevrons, the hairlines, the section letters
    blits, texts, styles, fills = ar_paint(m, 0)
    rows = [(t, r) for (t, r), s in zip(texts, styles) if s == 'label_row_title']
    want = [(n, (TEXT_X, mod.row_y(i) + TEXT_Y, TEXT_END - TEXT_X, TEXT_H)) for i, n in enumerate(['Miles Davis', 'Nina Simone', 'Unknown Artist'])]
    expect(rows == want, f'the names are drawn in their 24 px boxes from x {TEXT_X}, up to x {TEXT_END} (the chevron\'s room): {rows}')
    expect(not [b for b in blits if b[2][0] == PHOTO_X and b[2][2] == PHOTO], 'the library\'s rows have no circle')
    hd = [(t, r[1]) for (t, r), s in zip(texts, styles) if s == 'label_hdr']
    expect(hd == [('M', mod.hdr_y(0)), ('N', mod.hdr_y(1))], f'the section letters at their headers, the Songs page\'s (x {O["SG_HDR_X"]}, 20 px): {hd}')
    chev = [b for b in blits if tuple(b[2][2:]) == (CHEV_W, CHEV_H)]
    expect([tuple(b[2]) for b in chev] == [(CHEV_X, mod.row_y(i) + (ROW - CHEV_H) // 2, CHEV_W, CHEV_H) for i in range(3)], 'a chevron at the right of every row, centred in its row')
    hair = [f for f in fills if f[0] == O['LIST_HAIR'] and f[3] == HAIR_END - TEXT_X]
    expect([(f[1], f[2], f[4]) for f in hair] == [(TEXT_X, mod.row_y(i) + ROW - 1, 1) for i in range(3)], 'a hairline under every row from the text\'s x')
    expect(not [f for f in fills if f[0] == O['SG_HDR_BG']], 'no pinned header at the top (the first header has not reached the window\'s top)')
    # the chevron's pixels: a stroke of two segments, the grey of the rail's dots, antialiased in the alpha
    data, w, h = m.bitmaps[chev[0][0]]
    px = lambda x, y: struct.unpack('<I', m.u.mem_read(data + (y * w + x) * 4, 4))[0]
    expect((w, h) == (CHEV_W, CHEV_H) and px(0, 0) >> 24 == 0 and px(0, CHEV_H - 1) >> 24 == 0 and px(CHEV_W - 1, 0) >> 24 == 0 and px(CHEV_W - 1, CHEV_H - 1) >> 24 == 0,
           'the chevron\'s corners are clear ' + str([[px(x, y) >> 24 for x in range(CHEV_W)] for y in range(CHEV_H)]))
    tip = max(px(x, CHEV_H // 2) >> 24 for x in range(CHEV_W)); mid_row = [px(x, CHEV_H // 2 - 1) >> 24 for x in range(CHEV_W)]
    expect(tip == 255 and max(px(x, 3) >> 24 for x in range(CHEV_W)) > 200 and all(px(x, 5) & 0xffffff == 0x8a8a8a for x in range(CHEV_W) if px(x, 5) >> 24),
           f'the stroke is solid at its tip and its arms, in #8A8A8A ({tip}, {mid_row})')
    # the window is 400 px: a row is drawn once its 24 px text box and its chevron are wholly inside
    blits, texts, styles, fills = ar_paint(m, mod.row_y(1) - 10)
    got = [t for (t, r), s in zip(texts, styles) if s == 'label_row_title']
    expect(got == ['Nina Simone', 'Unknown Artist'], f'a row whose text box has scrolled out of the window shows nothing of it ({got})')

    # 29a. The press: the row under the finger is filled #333333, a tap opens the artist, nothing else does
    def down(y, x=100): m.touch('down', x, SCREEN_Y0 + y, 1000, fn='ar_on_down')
    ar_paint(m, 0)   # (back to the top: the page's offset is where the last scrolled paint left it)
    down(mod.row_y(1) + 10)
    _, _, _, fills = ar_paint(m, 0)
    expect((O['LIST_PRESS'], 0, mod.row_y(1), 320, ROW - 1) in fills and not [f for f in fills if f[0] == O['LIST_PRESS'] and f[2] != mod.row_y(1)], 'the pressed row is filled')
    m.touch('up', 100, SCREEN_Y0 + mod.row_y(1) + 10, 1080, fn='ar_on_up', count=30000000)
    expect(cover_artist(m) == 'Nina Simone', 'a tap on a row opens Cover Flow on that artist')
    _, _, _, fills = ar_paint(m, 0)
    expect(not [f for f in fills if f[0] == O['LIST_PRESS']], 'the fill is gone on release')
    # the pinned header's band over scrolled rows is dead (az_pin_hit); the row just below it opens
    mm = artists_machine(); mm.call(open_, count=5000000)
    off = mod.row_y(1) + 5   # (the pinned header covers the top of row 1)
    mm.setword(mm.sv + 0x70, SV_VT)   # a real scroll_view's vtable: demo's widget_to_local adds its offset to a tap
    ar_paint(mm, off)
    for y0 in (10, mod.hh + 5):
        mm.calls.clear()
        mm.touch('down', 100, SCREEN_Y0 + y0, 1000, fn='ar_on_down'); mm.touch('up', 100, SCREEN_Y0 + y0, 1080, fn='ar_on_up', count=30000000)
        if y0 == 10: expect(('window_open', 'm1plus_cover') not in mm.calls, 'a tap on the pinned header band opens nothing')
        else: expect(cover_artist(mm) == 'Nina Simone', 'a tap just below the band opens that row')
    for what, y0, dy in (('the large title block', 10, 0), ('a section header', mod.hdr_y(0) + 8, 0), ('the air below the last row', mod.content() - 5, 0), ('a drag past the threshold', mod.row_y(0) + 10, 14)):
        mm = artists_machine(); mm.call(open_, count=5000000)
        mm.touch('down', 100, SCREEN_Y0 + y0, 1000, fn='ar_on_down'); mm.touch('up', 100, SCREEN_Y0 + y0 + dy, 1080, fn='ar_on_up', count=30000000)
        expect(('window_open', 'm1plus_cover') not in mm.calls and 'loadAlbumList' not in mm.names(), f'a touch on {what} opens nothing')
    mm = artists_machine(); mm.call(open_, count=5000000)
    mm.touch('down', 100, SCREEN_Y0 + mod.row_y(0) + 5, 1000, fn='ar_on_down'); mm.touch('up', 100, SCREEN_Y0 + mod.row_y(1) + 5, 1080, fn='ar_on_up', count=30000000)
    expect('loadAlbumList' not in mm.names(), 'a press on one row released on another opens nothing')
    mm.touch('down', 100, SCREEN_Y0 + mod.row_y(0) + 5, 2000, fn='ar_on_down'); mm.touch('abort', 100, SCREEN_Y0 + mod.row_y(0) + 5, 2010, fn='ar_on_abort')
    mm.touch('up', 100, SCREEN_Y0 + mod.row_y(0) + 5, 2020, fn='ar_on_up', count=30000000)
    expect('loadAlbumList' not in mm.names(), 'an aborted press opens nothing')

    # 29b. Sections: the display order's letters, the labelling that keeps a stray in the section around it; the headers are where the model puts them
    stock = ['the Beatles', 'Zed', 'The Who', 'Theo', 'Them', 'Abba', 'Beach Boys', 'THE ROLLING STONES', 'Miles Davis', '1999', 'Unknown Artist']
    order = sort_model(stock)[0]
    mod = Model(order)
    mm = artists_machine(stock); mm.call(open_, count=20000000)
    expect(shown(mm) == order, f'the rows are the sorted order ({shown(mm)})')
    expect(headers(mm) == {mod.hdr_y(s): l for s, (_, l) in enumerate(mod.secs)}, f'the headers are the sections of the labelling ({sorted(headers(mm).values())} for {mod.secs})')
    expect([l for _, l in mod.secs][:3] == ['#', 'A', 'B'] or [l for _, l in mod.secs][0] in '#A', f'Initials: "The Beatles" files under B, "THE ROLLING STONES" under R, the "1999" under # ({mod.secs})')
    expect(mm.props.get((mm.sv, 'virtual_h')) == mod.content(), 'and the content is as tall as they make it')
    # a plain list (no memory for the ranks): no headers, no rail, the rows from the title block's end
    mp = artists_machine(stock); mp.calloc_fail_size = len(stock); mp.call(open_, count=20000000)
    expect(mp.props.get((mp.sv, 'virtual_h')) == TOP + len(stock) * ROW + BOTTOM and not headers(mp) and vis(mp, 'sg_rail')[0] == 0 and vis(mp, 'sg_rail')[1] == 0 and shown(mp) == order,
           'no memory for the section ranks: a plain list, no headers, no rail, the same rows')

    # 29c. The rail: the compact index on the Songs page's metrics (patch/azlist.c, tested at length in test/pod/songs.py): shown with sections, the geometry, a jump
    mm = artists_machine([f'{chr(65 + i)} Band' for i in range(26)] + [f'{chr(65 + i)}2 Band' for i in range(0, 26, 5)]); mm.call(open_, count=40000000)
    names = shown(mm); mod = Model(names)
    expect(len(mod.secs) == 26 and vis(mm, 'sg_rail') == (1, 1), 'the rail shows for 26 sections')
    span = (2 * 9 - 1) * O['SG_RAIL_PITCH']   # 26 sections: every third letter and the last, 9 letters with a dot between each (the plan of patch/azlist.c, tested in test/pod/songs.py)
    geo = tuple(mm.props.get((mm.rail, k)) for k in 'xywh')
    expect(geo[0] == O['SG_RAIL_X'] and geo[2] == O['SG_RAIL_W'] and geo[3] == span + 2 * O['SG_RAIL_PAD'] and abs(geo[1] + geo[3] / 2 - (50 + VIEW_H / 2)) <= 1,
           f'the rail is the Songs page\'s column (x 284, 36 wide, the span {span} px and the margins), centred on the list ({geo})')
    def rail_touch(kind, i, n=len(mod.secs)):
        sp = geo[3] - 2 * O['SG_RAIL_PAD']
        y = 30 + geo[1] + O['SG_RAIL_PAD'] + int((i + 0.5) * sp / n)
        mm.touch(kind, 300, y, 3000, fn='ar_on_rail', count=40000000)
    for i in (5, 20):
        mm.calls = []
        rail_touch('down', i)
        want = min(mod.hdr_y(i), mod.content() - VIEW_H)
        expect(('widget_grab', mm.window, mm.rail) in mm.calls and ('widget_set_prop_int', mm.sv, 'yoffset', want) in mm.calls and vis(mm, 'sg_bubble')[0] == 1,
               f'a touch on the rail grabs it and jumps to section {mod.secs[i][1]}\'s header ({want}), the bubble shows')
        expect(('widget_set_text_utf8', mm.widgets['sg_bubble_letter'], mod.secs[i][1]) in mm.calls, 'the bubble shows the letter')
        mm.touch('up', 300, 200, 3100, fn='ar_on_rail', count=4000000)
        expect(('widget_ungrab', mm.window, mm.rail) in mm.calls and vis(mm, 'sg_bubble')[0] == 0, 'the release lets go and hides the bubble')
    mm.calls = []; rail_touch('down', 0)
    expect(('widget_set_prop_int', mm.sv, 'yoffset', 0) in mm.calls, 'the first section: the top of the list, the large title with it')
    mm.touch('up', 300, 200, 3100, fn='ar_on_rail', count=4000000)
    # the page behind another window lets the rail go
    mm.calls = []; rail_touch('down', 3)
    mm.call(PSYMS['ar_on_bg'], count=4000000)
    expect(('widget_ungrab', mm.window, mm.rail) in mm.calls and vis(mm, 'sg_bubble')[0] == 0, 'a window put in front releases the rail')

    # 29f. The Index Rail and Section Headers switches (patch/azlist.c az_prefs, read when the page opens): both on by default; with the headers off the rows close up (header height 0), the
    # rail (when on) still jumps to the section's first row, nothing paints a letter or a pinned band; the rows keep the full list-row width with the rail off and give up SG_RAIL_INSET with it on
    bands = [f'{chr(65 + i)} Band' for i in range(26)] + [f'{chr(65 + i)}2 Band' for i in range(0, 26, 5)]
    for rail, heads in ((b'0\n', b'1\n'), (b'0\n', b'0\n'), (b'1\n', b'0\n'), (b'1\n', b'1\n')):
        mm = artists_machine(bands); mm.fs[AZRAIL_FILE], mm.fs[AZHEAD_FILE] = rail, heads
        mm.call(open_, count=40000000)
        hh = 0 if heads == b'0\n' else HDR
        mod = Model(shown(mm), hh)
        what = f'rail {rail.strip().decode()}, headers {heads.strip().decode()}'
        expect(mm.props.get((mm.sv, 'virtual_h')) == mod.content() and vis(mm, 'sg_rail') == ((1, 1) if rail == b'1\n' else (0, 0)),
               f'{what}: the content is {mod.content()} px (header height {hh}) and the rail is {"shown" if rail == b"1\n" else "hidden and insensitive"}')
        letters = []
        for off in range(0, mod.content() - VIEW_H, 150):
            _, texts, styles, _ = ar_paint(mm, off)
            letters += [t for (t, r), s in zip(texts, styles) if s == 'label_hdr']
        _, _, _, fills = ar_paint(mm, 300)
        expect(bool(letters) == bool(hh) and bool([f for f in fills if f[0] == O['SG_HDR_BG']]) == bool(hh), f'{what}: section letters and the pinned band only with the headers')
        _, texts, styles, fills = ar_paint(mm, 0)
        rows = [r[1] for (t, r), s in zip(texts, styles) if s == 'label_row_title']
        expect(rows[:3] == [mod.row_y(i) + TEXT_Y for i in range(3)], f'{what}: the rows start at {mod.row_y(0)}')
        hair = [f for f in fills if f[0] == O['LIST_HAIR']]
        gap = INSET if rail == b'1\n' else 0   # the rail's footprint: hairline end, chevron x and text end move left by it, with the rail off the rows keep the list-row spec
        expect(hair and all(f[1] == TEXT_X and f[3] == O['LIST_HAIR_END'] - gap - TEXT_X for f in hair), f'{what}: the hairlines end at {O["LIST_HAIR_END"] - gap}')
        blits, texts, styles, _ = ar_paint(mm, 0)
        chev = [tuple(b[2]) for b in blits if tuple(b[2][2:]) == (CHEV_W, CHEV_H)]
        names = [r for (t, r), s in zip(texts, styles) if s == 'label_row_title']
        expect(chev and all(c[0] == O['LIST_CHEV_X'] - gap for c in chev) and names and all(r[0] + r[2] == O['LIST_TEXT_X'] + O['LIST_TEXT_W_CHEV'] - gap for r in names),
               f'{what}: the chevrons at x {O["LIST_CHEV_X"] - gap} and the names cut at x {O["LIST_TEXT_X"] + O["LIST_TEXT_W_CHEV"] - gap}')
        if rail == b'1\n':
            geo = tuple(mm.props.get((mm.rail, k)) for k in 'xywh')
            sp = geo[3] - 2 * O['SG_RAIL_PAD']
            mm.calls = []
            mm.touch('down', 300, 30 + geo[1] + O['SG_RAIL_PAD'] + int((5 + 0.5) * sp / len(mod.secs)), 3000, fn='ar_on_rail', count=40000000)
            want = min(mod.hdr_y(5), mod.content() - VIEW_H)
            got = [c for c in mm.calls if c[0] == 'widget_set_prop_int' and c[2] == 'yoffset']
            expect(got and got[0][3] == want and (hh or want == min(mod.row_y(mod.secs[5][0]), mod.content() - VIEW_H)), f'{what}: the rail jumps to section {mod.secs[5][1]} at {want}' + ('' if hh else ' (its first row)'))
            mm.touch('up', 300, 200, 3100, fn='ar_on_rail', count=4000000)

    # 29d. The large title collapses: the navbar's small title appears once the large one has scrolled away; the fade shows while the list is scrolled
    mm = artists_machine(); mm.call(open_, count=5000000)
    t, fade = mm.widgets['label_title'], mm.widgets['img_nb_fade']
    expect(('widget_set_visible', t, 1) not in mm.calls and mm.props.get((fade, 'visible'), 0) == 0, 'at rest the large title is the title: the small one and the fade are hidden')
    scroll_to(mm, O['SG_COLLAPSE'] + 1)
    expect(mm.props.get((t, 'visible')) == 1 and mm.props.get((fade, 'visible')) == 1 and mm.props.get((fade, 'sensitive')) == 0, 'past SG_COLLAPSE the small title shows and the fade (insensitive)')
    scroll_to(mm, 0)
    expect(mm.props.get((t, 'visible')) == 0 and mm.props.get((fade, 'visible')) == 0, 'back at the top they go')
    mm = artists_machine(); mm.widget_on_fail = frozenset({O['EVT_SCROLL']}); mm.call(open_, count=5000000)
    expect(('widget_set_visible', mm.widgets['label_title'], 1) in mm.calls, 'without the scroll events the navbar keeps its title')

    # 29e. The titles in every language, cut with an ellipsis to the large label (296 px, 32 px) and the navbar's room (156 px): measured in the real font
    from awtk_text import Ttf, StbText
    raw = os.path.join(WORK, 'rootfs', 'release', 'assets', 'default', 'raw')
    font = Ttf(os.path.join(raw, 'fonts', 'default.ttf'))
    built = {loc: dict(awtk_strings.load(os.path.join(raw, 'strings', loc + '.bin'))) for loc in pod_i18n.LOCALES}
    import awtk_style
    npx = awtk_style.parse(open(os.path.join(raw, 'styles/default.bin'), 'rb').read()).find('label', 'navbar_label_white', 'normal')[0].get('font_size')
    AT = pod.DATA['ARTIST_TYPE'][0]
    cut = []
    for loc in pod_i18n.LOCALES:
        for key, home, kw, album in (('Artists', 0, {}, 0), ('Album Artists', 0, {}, 1), ('Genres', pod_pages.HOME_GENRE, {'genres': ('Rock',)}, 0),
                                     ('Composers', pod_pages.HOME_COMPOSER, {'composers': ('Bach',)}, 0)):
            for name, room, px in (('ar_title', O['SG_TITLE_W'], 32), ('label_title', O['NAV_VIEW_X'] - O['NAV_TITLE_X'], npx)):
                mm = artists_machine(**kw); mm.set_language(loc); mm.setword(AT, album)
                st = StbText(font, px); mm.measure = lambda s, st=st: st.layout(s)[1]
                mm.call(open_, a0=home, count=5000000)
                full = built[loc].get(key, key)
                text = [c[2] for c in mm.calls if c[0] == 'widget_set_text_utf8' and c[1] == mm.widgets[name]][-1:]
                got = text[0].encode('latin-1').decode('utf-8') if text else ''
                expect(got == full or (got.endswith('…') and got[:-1] and full.startswith(got[:-1].rstrip()) and st.layout(got)[1] <= room),
                       f'{loc}: {name} "{full}" fits {room} px or is cut with an ellipsis that fits ({got!r})')
                if got != full: cut.append((loc, key, name))
    print(f'  titles cut with an ellipsis (a title that fits is never cut): {cut}')

    # 30. The asset: the Songs page's structure, hidden and insensitive where the payload shows later, hit tests by demo's own widget_find_target
    tree = awtk_ui.parse(open(asset, 'rb').read())
    lv = tree.find('artists_listview')
    expect(lv.y == pod_ui.NAVBAR_H and lv.y + lv.h == CLIENT_H and [c.type for c in lv.children] == ['scroll_view', 'scroll_bar_m'], 'list_view (50-450) > scroll_view + scroll_bar_m, as stock')
    sv = lv.children[0]
    expect(sv.name == 'artists_scrollview' and [c.name for c in sv.children] == ['view_grid'] and sv.w == 310, 'the scroll_view holds the one content view')
    vg = sv.children[0]
    expect([c.name for c in vg.children] == ['ar_title'] and vg.children[0].get('sensitive') == 'false' and (vg.children[0].x, vg.children[0].w, vg.children[0].h) == (O['SG_TITLE_X'], O['SG_TITLE_W'], O['SG_TITLE_H']),
           'the content view holds the large title only (insensitive, as the Songs page\'s)')
    for name in ('label_status', 'img_nb_fade', 'label_row_title', 'label_hdr', 'label_rail', 'label_rail_on', 'sg_bubble', 'label_title'):
        w = tree.find(name)
        expect(w is not None and w.get('visible') == 'false' and w.get('sensitive') == ('true' if name == 'label_title' else 'false') or name == 'label_title' and w.get('visible') == 'false',
               f'{name} starts hidden (and insensitive)')
    rail = tree.find('sg_rail')
    expect((rail.x, rail.y, rail.w, rail.h) == (O['SG_RAIL_X'], 50, O['SG_RAIL_W'], VIEW_H) and rail.get('visible') != 'false', 'the rail is the Songs page\'s column')
    names = [w.name for w in tree.walk() if w.name]
    expect(all(n in names for n in ('btn_return', 'btn_backtoplayer', 'btn_more', 'label_title', 'navigationbar_view', 'sg_bubble_letter')) and 'btn_artisttype' not in names and
           not [n for n in names if n in ('pod_listview', 'pod_scrollview')], 'the navbar keeps its buttons and title, the "..." replaces the switch; the old list names are gone')
    tog = tree.find('btn_more')
    expect((tog.x, tog.y, tog.w, tog.h) == (O['NAV_VIEW_X'], 0, O['NAV_VIEW_W'], O['NAV_H']) and tog.x + tog.w == tree.find('btn_backtoplayer').x and tog.get('visible') != 'false', 'btn_more is the capsule\'s left cap in the 214 slot, flush left of Now Playing')
    lbl = tree.find('label_title')
    expect(lbl.x + lbl.w == O['NAV_VIEW_X'], 'the small title ends where the "..." begins')
    expect(tog.get('style:normal:icon') == 'pod_nav_more' and tog.get('style:pressed:icon') == 'pod_nav_more_down' and tree.find('btn_backtoplayer').get('style:normal:icon') == 'ah_nav_play',
           'the "..." is the left cap and Now Playing the right cap of one capsule')
    mm = artists_machine(); mm.call(open_, count=5000000)
    root = asset_tree(asset)
    node(root, 'view_grid').h = 3000
    r = node(root, 'sg_rail'); r.x, r.y, r.w, r.h = (mm.props.get((mm.rail, k), v) for k, v in zip('xywh', (r.x, r.y, r.w, r.h)))
    expect(stock_target(mm, root, 150, 300)[-1] == 'view_grid' and 'artists_scrollview' in stock_target(mm, root, 150, 300), 'a touch in the list is the content view\'s, through the scroll view')
    expect(stock_target(mm, root, 40, 25)[-1] == 'btn_return' and stock_target(mm, root, 290, 25)[-1] == 'btn_backtoplayer' and stock_target(mm, root, O['NAV_VIEW_X'] + 20, 25)[-1] == 'btn_more',
           'Back, Now Playing and the "..." are hit')
    expect(stock_target(mm, root, 300, r.y + r.h // 2)[-1] == 'sg_rail', 'a touch in the rail\'s column within its span reaches the rail, never the scroll view')
    expect('label_status' not in stock_target(mm, root, 160, 225) and 'sg_bubble' not in stock_target(mm, root, 160, 225), 'the hidden message and the bubble take no touch')

    # 31. The Show group: the stock switch's writes, the other mode's list, the titles (the large one too), the ticks
    AT, RELOAD = pod.DATA['ARTIST_TYPE'][0], pod.DATA['ARTIST_RELOAD'][0]
    m = artists_machine(); m.call(open_, count=5000000)
    big, title = m.widgets['ar_title'], m.widgets['label_title']
    expect(('widget_set_text_utf8', title, 'Artists') in m.calls and ('widget_set_text_utf8', big, 'Artists') in m.calls, 'artist_type 0: both titles read "Artists"')
    mclicks = [c for c in opened if c[0] == 'widget_on' and c[1] == m.widgets['btn_more'] and c[2] == O['EVT_CLICK']]
    expect(len(mclicks) == 1 and mclicks[0][3] == PSYMS['ar_on_more'], 'the "..." button is bound')
    m.click('btn_more')
    expect(vis(m, 'vs_card') == (1, 1) and [vis(m, f'vs_tick{i}')[0] for i in (0, 4, 5)] == [1, 1, 0], 'the card opens with Name and Artists ticked')
    scroll_to(m, 300)
    pick(m, 5)
    new = m.calls
    expect(m.word(AT) == 1 and ('write_int_config', 1, 'PLAYSET', 'ARTISTTYPE') in new and m.u.mem_read(RELOAD, 1)[0] == 1, 'the Album Artists row sets artist_type, saves [PLAYSET] ARTISTTYPE and raises the stock reload flag')
    expect(('widget_set_text_utf8', title, 'Album Artists') in new and ('widget_set_text_utf8', big, 'Album Artists') in new and vis(m, 'vs_card') == (0, 0), 'both titles read "Album Artists", the card closes')
    expect(('loadLocalClassList', O['CLASS_ARTISTS']) in new and ('widget_set_prop_int', m.sv, 'yoffset', 0) in new and 'deque_destroy' in [c[0] for c in new],
           'the stock query runs again, the list is at the top, the previous copy is freed')
    expect(shown(m) == ['Miles Davis', 'Various Artists'] and m.props.get((m.sv, 'virtual_h')) == Model(['Miles Davis', 'Various Artists']).content(), 'the list is the album-artist list (sorted: stock has Various Artists first)')
    m.click('btn_more')
    expect([vis(m, f'vs_tick{i}')[0] for i in (4, 5)] == [0, 1], 'reopened, Album Artists is ticked')
    m.calls = []
    m.click('vs_item5', count=20000000)
    expect(m.word(AT) == 1 and not [c for c in m.calls if c[0] in ('write_int_config', 'loadLocalClassList')] and vis(m, 'vs_card') == (0, 0), 'the ticked row does nothing but close the card')
    pick(m, 4)
    expect(m.word(AT) == 0 and ('write_int_config', 0, 'PLAYSET', 'ARTISTTYPE') in m.calls and ('widget_set_text_utf8', title, 'Artists') in m.calls, 'the Artists row sets Artist again, titles with it')
    m3 = artists_machine(); m3.setword(AT, 1); m3.call(open_, count=5000000); calls3 = list(m3.calls)
    m3.click('btn_more')
    expect(shown(m3) == ['Miles Davis', 'Various Artists'] and ('widget_set_text_utf8', m3.widgets['label_title'], 'Album Artists') in calls3 and [vis(m3, f'vs_tick{i}')[0] for i in (4, 5)] == [0, 1],
           'opening with album artist set lists them, titled "Album Artists", ticked in the card')
    m4 = artists_machine(); del m4.widgets['label_title']; del m4.widgets['ar_title']
    m4.call(open_, count=5000000)
    expect(shown(m4) == ['Miles Davis', 'Nina Simone', 'Unknown Artist'] and 'navigator_back' not in m4.names(), 'a page without the titles still lists')

    # 32. Back leaves the Artists page; closing it frees its copy and bitmaps. An empty library: the message, no list. A broken asset: leave.
    m.call(PSYMS['m1_on_back'], count=200000)
    expect('navigator_back' in m.names(), 'Back on the Artists page goes back')
    m.call(PSYMS['ar_on_destroy'], count=2000000)
    expect('deque_destroy' in m.names() and sum(1 for c in m.calls if c[0] == 'bitmap_destroy') == 2, 'closing the Artists page frees its list and its bitmaps (the rail disc, the chevron)')
    m = artists_machine(artists=())
    m.call(open_, count=2000000)
    expect(any(c[0] == 'widget_set_text_utf8' and 'Update Local Music' in c[2] for c in m.calls), 'no artists says so')
    expect(m.props.get((m.lv, 'sensitive')) == 0 and m.props.get((m.widgets['label_status'], 'visible')) == 1 and vis(m, 'sg_rail')[0] == 0, 'the empty list is hidden, the message shown, no rail')
    expect(('widget_move', m.widgets['label_status'], 10, 235) in m.calls, 'the title is hidden with the list: the message is centred in the 400 px under the navbar (y 235, 30 px high)')
    for gone in ('artists_scrollview', 'view_grid', 'sg_rail', 'label_hdr', 'label_row_title', 'sg_bubble_letter', 'artists_listview'):
        m = artists_machine(); del m.widgets[gone]
        expect(m.call(open_, count=2000000) == 0xffffffff and 'navigator_back' in m.names(), f'an Artists asset without {gone} closes')

    # 32a. 5000 artists (the old page stopped at 2000: one widget each): the rows are painted, the sections and the rail work, the cost is bounded
    big = [f'{chr(65 + i % 26)}{chr(97 + (i * 7) % 26)}{i:05d}' for i in range(5000)]
    m = artists_machine(big).count(); m.call(open_, count=900000000)
    spent = m.icount
    mod = Model(sort_model(big)[0])
    expect(m.props.get((m.sv, 'virtual_h')) == mod.content() and len(mod.secs) == 26, f'5000 artists: {mod.content()} px of content in 26 sections, none dropped')
    print(f'  5000 artists open: {spent:,} payload instructions')
    expect(spent < 200000000, f'open is bounded ({spent:,} payload instructions)')
    _, texts, styles, _ = ar_paint(m, mod.content() - VIEW_H)
    last = [t for (t, r), s in zip(texts, styles) if s == 'label_row_title'][-1]
    expect(last == sort_model(big)[0][-1], 'the last artist is painted at the end of the content')
    expect(sum(1 for c in m.calls if c[0] == 'widget_set_text_utf8') == 0 and len(m.texts) < 60, 'a paint draws only the rows in view')


def shown(m):
    """The artist names of the rows of the page, top to bottom: the page painted at offsets 200 px apart over the whole content, the names (the texts at the
    rows' text x) collected by their content y."""
    names, vh = {}, m.props.get((m.sv, 'virtual_h'), 0) or VIEW_H
    for off in range(0, max(vh - VIEW_H, 0) + 200, 200):
        _, texts, _, _ = ar_paint(m, off)
        for t, (x, y, w, h) in texts:
            if x in (TEXT_X, NAME_X): names[y + off] = t
    return [names[y] for y in sorted(names)]


def sort_model(names):
    """Independent model: every row but Unknown Artist sorted by (name_sort_key, stock position); Unknown Artist rows keep their stock positions."""
    fixed = [i for i, n in enumerate(names) if n == 'Unknown Artist']
    rest = iter(sorted((i for i in range(len(names)) if i not in fixed), key=lambda k: (name_sort_key(names[k]), k)))
    out = [i if i in fixed else next(rest) for i in range(len(names))]
    return [names[k] for k in out], out


def sort_tests(ctx):
    expect = ctx.expect
    open_ = PSYMS['artists_open']
    # 40. The sort: the album Artist order's rule (ASCII case aside, a leading "The " dropped, ties stable).
    stock = ['the Beatles', 'Zed', 'The Who', 'Theo', 'Them', 'Abba', 'Beach Boys', 'THE ROLLING STONES', 'The', 'The ',
             'Abba', 'abba', 'Miles Davis', 'Unknown Artist']
    want, order = sort_model(stock)
    m = artists_machine(stock)
    m.call(open_, count=20000000)
    got = shown(m)
    expect(got == want, f'artists sorted: {got}')
    ix = got.index
    expect(ix('Beach Boys') < ix('the Beatles') < ix('Miles Davis') < ix('THE ROLLING STONES') < ix('Them') < ix('Theo') < ix('The Who') < ix('Zed'),
           '"The " (any case) is ignored (Beatles under B, Rolling Stones under R, The Who under W); "Them" and "Theo" are not stripped and file under T')
    expect(got[:3] == ['Abba', 'Abba', 'abba'], 'ties keep the stock order: the two "Abba" rows (stock 5, 10) before "abba" (11)')
    expect(got[-1] == 'Unknown Artist', 'Unknown Artist stays last')
    expect(got.index('The') < got.index('The ') < got.index('Them'),
           '"The" and "The " (nothing after it) are not stripped: they file under T, ahead of "Them"')
    # the tap on a display position opens the artist shown there (the stock row behind it)
    for k in (0, 1, 5, len(stock) - 1):
        m2 = artists_machine(stock); m2.call(open_, count=20000000)
        artists_tap(m2, k, starts=[s for s, _ in Model(got).secs])   # a real tap on the row, the headers in the way counted
        expect(cover_artist(m2) == got[k], f'a tap on row {k} opens {got[k]!r} ({cover_artist(m2)!r})')

    # 41. Non-Latin names: a CJK name is placed by its pinyin initials and a kana name by its romaji initials among the Latin names, an accented Latin letter its base letter, any other script leads with the symbols; only Unknown Artist is fixed.
    stock = ['Zed', '周杰伦', 'The Beatles', 'Abba', 'Мумий Тролль', 'Bob', 'Éric', 'Aaa', 'あいみょん', 'Unknown Artist']
    want, _ = sort_model(stock)
    m = artists_machine(stock); m.call(open_, count=20000000)
    got = shown(m)
    expect(got == want, f'mixed scripts: {got}')
    expect(got == ['Мумий Тролль', 'Aaa', 'Abba', 'あいみょん', 'The Beatles', 'Bob', 'Éric', 'Zed', '周杰伦', 'Unknown Artist'],
           'other scripts first by byte (symbols), then the Latin names (あいみょん = "aimyon" after Abba; Éric = "eric" after Bob; Zed before 周杰伦 = "zjl"); Unknown Artist last')
    # 41b. Kana by romaji initial (the Album Artists page listed ヨルシカ under Z), the rest of the non-ASCII names with the symbols under "#".
    stock = ['Zedd', 'ヨルシカ', '米津玄師', 'Ólafur Arnalds', '아이유', '123', 'Yorushika', 'ガール', 'ひかる', 'ーx', 'ヴァ', 'ヲ', 'Éric', 'Eric', 'Beyoncé', 'Mумий Тролль', 'Ångström', '×÷', 'Þór', 'Łódź', 'Æon', 'Straße']
    m = artists_machine(stock); m.call(open_, count=20000000)
    got = shown(m)
    expect(got == sort_model(stock)[0], f'kana model: {got}')
    pos = got.index
    expect(pos('123') < pos('×÷') < pos('아이유') < pos('Ångström') and pos('ガール') < pos('Zedd') and pos('Yorushika') < pos('ヨルシカ') < pos('Zedd'),
           f'digits, then non-ASCII with no initial (米津玄師 "mjxs" is a letter), then letters; ヨルシカ "yrsk" files under Y, ガール "gr" under G: {got}')
    expect(pos('Ångström') < pos('Æon') < pos('Beyoncé') < pos('Éric') < pos('Eric') < pos('ガール') < pos('Łódź') < pos('Mумий Тролль') < pos('Ólafur Arnalds') < pos('Straße') < pos('Þór') < pos('Yorushika'),
           f'accented Latin letters file under their base letter (Æ a, Ł l, ß s, Þ t); Éric and Eric tie on "eric": stock order; × ÷ are symbols: {got}')
    mod = Model(got)
    hd = headers(m)
    expect(hd == {mod.hdr_y(s): l for s, (_, l) in enumerate(mod.secs)} and [l for _, l in mod.secs][-1] == 'Z' and 'Y' in [l for _, l in mod.secs],
           f'sections: ヨルシカ files under Y, not Z ({sorted(hd.values())})')
    expect('#' in hd.values() and all(l in hd.values() for l in 'AEOSTL'), f'sections: an accented name has its base letter header ({sorted(hd.values())})')
    m2 = artists_machine(stock); m2.call(open_, count=20000000)
    m2.call(PSYMS['ar_open'], a0=got.index('ヨルシカ'), count=8000000)
    expect(cover_artist(m2) == 'ヨルシカ', 'a tap opens the right artist')
    stock = ['Zed', 'Zebra', '周杰伦', 'Abc', '孙燕姿', 'Sam', 'Bob', '陈奕迅', 'Yo', 'The Chef']
    m = artists_machine(stock); m.call(open_, count=20000000)
    got = shown(m)
    expect(got == ['Abc', 'Bob', 'The Chef', '陈奕迅', 'Sam', '孙燕姿', 'Yo', 'Zebra', 'Zed', '周杰伦'] and got == sort_model(stock)[0],
           f'CJK names sort by pinyin initials among the Latin ones (陈奕迅 "cyx" after "Chef", 孙燕姿 "syz" after Sam; Zed before 周杰伦 "zjl"): {got}')
    mod = Model(got)
    expect(headers(m) == {mod.hdr_y(s): l for s, (_, l) in enumerate(mod.secs)} and [l for _, l in mod.secs] == ['A', 'B', 'C', 'S', 'Y', 'Z'],
           f'sections: a CJK name files under its pinyin initial, not "#" ({sorted(headers(m).values())})')
    # The Beatles reaches B across a fixed row
    stock = ['Zed', 'Unknown Artist', 'The Beatles', 'Abba', 'Unknown Artist']
    m = artists_machine(stock); m.call(open_, count=20000000)
    expect(shown(m) == ['Abba', 'Unknown Artist', 'The Beatles', 'Zed', 'Unknown Artist'], f'ASCII names are one set across the fixed rows ({shown(m)})')
    # digit runs by value, digits before letters, symbols before letters, leading white space skipped, ties stable
    stock = ['Vol. 10', 'vol. 2', 'Vol. 1', '  Zed', '2 Pac', '10 Pac', '_&', 'Abc', '007', '7', '  Abc']
    m = artists_machine(stock); m.call(open_, count=20000000)
    got = shown(m)
    expect(got == sort_model(stock)[0], f'natural order: {got}')
    expect(got.index('Vol. 1') < got.index('vol. 2') < got.index('Vol. 10'), 'digit runs compare by value ("Vol. 2" before "Vol. 10")')
    expect(got.index('2 Pac') < got.index('10 Pac') < got.index('_&') < got.index('Abc'), 'digits before symbols before letters')
    expect(got.index('Abc') < got.index('  Abc') < got.index('Vol. 1') and got[-1] == '  Zed', 'leading white space is skipped; the equal names keep the stock order (Abc 7, "  Abc" 10)')
    expect(got.index('007') < got.index('7'), 'equal values keep the stock order ("007" is stock row 8, "7" row 9)')

    # 42. Both modes and the toggle: each mode's list is sorted, a tap opens the right one, the toggle re-sorts.
    m = artists_machine(); m.album_artists = [artist_rec(m, a, i + 1) for i, a in enumerate(('The Zed', 'Various Artists', 'the Abba', '周'))]
    m.call(open_, count=20000000)
    m.calls = []
    pick(m, 5)
    expect(shown(m) == ['the Abba', 'Various Artists', '周', 'The Zed'],
           'Album Artist mode is sorted too (The Zed files under Z, after 周 "z")')
    m.calls = []
    m.call(PSYMS['ar_open'], a0=0, count=8000000)
    expect([c for c in m.calls if c[0] == 'loadAlbumList'][:1] and [c for c in m.calls if c[0] == 'loadAlbumList'][0][3] == 'the Abba',
           'a tap on the first Album Artist row opens it')
    m.calls = []
    pick(m, 4)
    freed = 'free' in m.names()
    expect(shown(m) == ['Miles Davis', 'Nina Simone', 'Unknown Artist'] and freed, 'toggling back re-sorts the Artist list; the old order is freed')

    # 43. Bounds: a large library is capped as before, the sort is bounded and its memory freed on closing.
    big = [f'Artist {(i * 37) % 3000:04d}' for i in range(3000)]
    big[10] = 'The ' + big[10]
    m = artists_machine(big).count(); m.call(open_, count=300000000)
    spent, callocs = m.icount, [c for c in m.calls if c[0] == 'calloc']
    got = shown(m)
    cap = 3000   # (the page lists up to MAX_ARTISTS 20000 now that no widget is made per row)
    expect(len(got) == cap and got == sort_model(big[:cap])[0], '3000 artists: all are listed, sorted')
    print(f'  sort of {cap} artists on open: {spent:,} payload instructions')
    expect(spent < 150000000, f'the sort and the rows are bounded ({spent:,} payload instructions)')
    expect(sorted(c[1] for c in callocs if c[1] in (cap * 4,)) == [cap * 4] * 4, 'four arrays of 4 bytes per artist: the order, the row pointers, the keys, the sections\' scratch (the ranks are a byte each)')
    m.call(PSYMS['ar_on_destroy'], count=200000)
    expect('free' in m.names(), 'closing frees the order')

    # 44. No memory for the order: the stock order, everything works.
    stock = ['Zed', 'The Beatles', 'Abba']
    m = artists_machine(stock); m.calloc_fail_size = 4 * len(stock)   # the order and the row pointers (and the sections' scratch): refused
    expect(m.call(open_, count=20000000) == 0 and shown(m) == stock, 'allocation failure: the stock order')
    m.call(PSYMS['ar_open'], a0=1, count=8000000)
    expect(cover_artist(m) == 'The Beatles', 'and a tap opens the right artist')
    stock = ['Zed', '周杰伦', 'The Beatles', 'Abba']
    m = artists_machine(stock); m.calloc_fail_size = 4 * len(stock) + len('周杰伦'.encode()) + 1   # only the keys (with the copy of the CJK name): refused
    expect(m.call(open_, count=20000000) == 0 and shown(m) == stock, 'no memory for the keys: the stock order')
    m.call(PSYMS['ar_open'], a0=2, count=8000000)
    expect(cover_artist(m) == 'The Beatles', 'and a tap opens the right artist')
    m = artists_machine(['Solo']); m.call(open_, count=20000000)
    expect(shown(m) == ['Solo'] and not [c for c in m.calls if c[0] == 'calloc' and c[1] == 4], 'one artist needs no order')
    m = artists_machine(); m.calloc_fail = True   # no memory for the text ring: the page is left (the tile's stock page opens for Genres and Composers)
    expect(m.call(open_, count=2000000) == 0xffffffff and 'navigator_back' in m.names(), 'no memory for the ring: the page closes')
    # 41c. Leading punctuation is skipped when something follows it (cc_name_keys / cc_name_initial, so_name): "(What's the Story)" files under W, "¡Viva" under V, "「すずめ」" under S,
    # "(The Best Of)" under B (the "The " after the punctuation goes too), "   (x" under X, "+44" is the digits "44" (under "#"); names of punctuation only ("!!!", "...", "=", "÷") stay under "#".
    stock_p = ["(What's the Story)", 'Wall', '\u00a1Viva', 'Vaca', '\u300c\u3059\u305a\u3081\u300d', 'Sam', '(The Best Of)', 'Bob', '   (x', 'Xylo', '+44', '45', '!!!', '...', '=', '\u00f7', 'Zed', 'Wish']
    mp = artists_machine(stock_p); mp.call(open_, count=20000000)
    got_p = shown(mp)
    expect(got_p == sort_model(stock_p)[0], f'leading punctuation model: {got_p}')
    pos = got_p.index
    expect(pos('Wall') < pos("(What's the Story)") < pos('Wish') and pos('Vaca') < pos('\u00a1Viva') < pos('Wall') and pos('Sam') < pos('\u300c\u3059\u305a\u3081\u300d') < pos('Wall')
           and pos('(The Best Of)') < pos('Bob') < pos('Sam') and pos('   (x') < pos('Xylo') < pos('Zed') and pos('+44') < pos('45'), f'W, V, S, B, X placed by the first letter after the punctuation, +44 as 44: {got_p}')
    expect(all(pos(x) < pos('Bob') for x in ('!!!', '...', '=', '\u00f7', '+44', '45')), f'punctuation-only names and digits stay with the symbols: {got_p}')
    hd_p = headers(mp)
    expect(sorted(set(hd_p.values())) == sorted(['#', 'B', 'S', 'V', 'W', 'X', 'Z']), f'sections: #, B, S, V, W, X, Z only ({sorted(hd_p.values())})')


def index_tests(ctx):
    """An artist's albums take the cache key of the library's album of the same name (ASCII case folded, the FIRST
    library row of a name), through an index when there are IDX_MIN or more of them and a scan below that. Both give the
    same keys; the index does far less work on a big library."""
    expect = ctx.expect
    ascii_fold = lambda s: ''.join(c.lower() if c.isascii() else c for c in s)
    def keys(m, n):   # cf.keys: the word of cf that holds an n-key calloc (no struct offset assumed); cf.order (the Title order's rows) is an n-word block too, made after the keys
        made = [c[2] for c in m.calls if c[0] == 'calloc' and c[1] == 4 * n and c[2]]
        at = sorted({m.word(PSYMS['cf'] + o) for o in range(0, 512, 4) if m.word(PSYMS['cf'] + o) in made}, key=made.index)
        return [m.word(at[0] + 4 * i) for i in range(n)] if at else None
    def build(lib_n, k):
        m = flat(artists_machine(['Miles Davis']))   # (the flat shelf, coverflow_artist_albums: an Artists-view shelf takes as_sections' keys)
        library, lib = [], []
        names = [f'Album {i}' for i in range(lib_n)]
        names[lib_n // 2] = 'ALBUM 7'                      # a later duplicate in another case: the first row (7) wins
        names[lib_n - 2] = 'album 3'                       # ... and again, at the end
        names[10] = 'Éclat'                                # not ASCII: no folding
        for i, nm in enumerate(names):
            artist = f'Lib {i}'
            library.append(m.record(album=nm, artist=artist, path=f'/mnt/mmc/L/{i}/1.flac', rid=i + 1)); lib.append((artist, nm))
        wants = ['album 7', 'ALBUM 3', 'éclat', 'Éclat', 'No such album', 'aLbUm 12'] + [f'Album {lib_n - 1 - j}' for j in range(k)]
        wants = wants[:k] if k < len(wants) else wants
        arts = [m.record(album=w, artist='Miles Davis', path=f'/mnt/mmc/M/{j}/1.flac', rid=500 + j) for j, w in enumerate(wants)]
        m.artist_albums['Miles Davis'] = arts
        m.class_lists[O['CLASS_ALBUMS']] = library; m.showlist = library
        exp = []
        for w in wants:
            row = next((i for i, (_, nm) in enumerate(lib) if ascii_fold(nm) == ascii_fold(w)), None)
            a, nm = lib[row] if row is not None else ('Miles Davis', w)
            exp.append(fnv(fnv(O['FNV_SEED'], a), nm) or 1)
        return m, exp + [0]                                # the All albums card: key 0
    for lib_n, k in ((1000, 16), (1000, 30), (1000, 200), (40, 30)):
        m, exp = build(lib_n, k)
        if PERF: m.count()
        m.call(PSYMS['artists_open'], count=5000000)
        m.call(PSYMS['ar_open'], a0=0, count=900000000)
        got = keys(m, len(exp))
        expect(got == exp, f'{k} artist albums over {lib_n} library albums: every key is the first case-insensitive match\'s (or its own)')
        if PERF: INDEX_COST[(lib_n, k)] = m.icount
        idx = [c for c in m.calls if c[0] == 'calloc' and c[1] == 4 * 2048]
        frees = [c[1] for c in m.calls if c[0] == 'free']
        expect(bool(idx) == (k >= 24 and lib_n == 1000) and all(c[2] in frees for c in idx), f'{k} albums: the index is built only from 24 albums up, and freed')
    # no memory for the index: the scan gives the same keys
    m, exp = build(1000, 200)
    if PERF: m.count()
    m.calloc_fail_size = 4 * 2048
    m.call(PSYMS['artists_open'], count=5000000)
    m.call(PSYMS['ar_open'], a0=0, count=900000000)
    got = keys(m, len(exp))
    expect(got == exp and not [c for c in m.calls if c[0] == 'calloc' and c[1] == 4 * 2048 and c[2]], 'a refused index: the scan finds the same keys')
    if PERF: expect(INDEX_COST[(1000, 200)] < 1500000 and m.icount > 5000000,
           f'200 albums over 1000: {INDEX_COST[(1000, 200)]:,} payload instructions with the index, {m.icount:,} with the scan (10.2 M before the index existed; the index run includes the Title sort of the 200 albums)')


INDEX_COST = {}


def genre_composer_tests(ctx):
    """Genres and Composers on the Artists page (ACT_ARTISTS with the stock Home tile as its argument): the rows, the stock class queried, the stock order, the title
    of the menu row, the Artist / Album Artist switch gone (hidden and insensitive, a stray click does nothing), a genre's tap on our Songs page, a composer's in Cover
    Flow (loadAlbumList(0xf005): class 0xff02), and the fallbacks to the tile's stock page."""
    expect, page, P = ctx.expect, ctx.page, pod_pages
    on_row, rows0, open_ = PSYMS['on_row'], PSYMS['pod_rows_0'], PSYMS['artists_open']
    asset = os.path.join(WORK, 'rootfs', 'release/assets/default/raw/ui/m1plus_artists.bin')
    CI = pod.DATA['CLASSINFO'][0]
    row = {label: next(i for i, r in enumerate(page.rows) if r.label == label) for label in ('Artists', 'Genres', 'Composers')}
    expect([(page.rows[row[k]].action, page.rows[row[k]].arg) for k in row] ==
           [(P.ACT_ARTISTS, 0), (P.ACT_ARTISTS, P.HOME_GENRE), (P.ACT_ARTISTS, P.HOME_COMPOSER)]
           and O['HOME_GENRE'] == P.HOME_GENRE and O['HOME_COMPOSER'] == P.HOME_COMPOSER
           and (O['CLASS_GENRES'], O['CLASS_COMPOSERS'], O['CLASS_COMPOSER_ALBUMS'], O['CLASS_GENRE_SONGS']) == (0xf006, 0xf005, 0xff02, 0xff09),
           'the Artists, Genres and Composers rows are ACT_ARTISTS with the tile as the argument; offsets.inc has the tiles and classes of docs/modules/addresses.md')
    expect(pod_i18n.key_for('Genres') == 'Genres' and pod_i18n.key_for('Composers') == 'Composers', 'the titles\' keys are the menu rows\'')

    # the page on each class: the stock query, the stock order (no sort), the title, no switch
    for label, home, cls, names in (('Genres', P.HOME_GENRE, 0xf006, ('Rock', 'jazz', '周', 'Unknown Genre')),
                                    ('Composers', P.HOME_COMPOSER, 0xf005, ('Mozart', 'Bach', 'The Beatles', 'Unknown Composer'))):
        m = artists_machine(genres=names if cls == 0xf006 else (), composers=names if cls == 0xf005 else ())
        m.call(on_row, a0=rows0 + 12 * row[label], count=20000000)
        calls = list(m.calls)
        title = m.widgets['label_title']
        expect(('window_open', 'm1plus_artists') in calls and [c[1] for c in calls if c[0] == 'loadLocalClassList'] == [cls] and 'stock_resume' not in m.names(),
               f'{label}: our Artists page lists class {cls:#x}')
        expect(shown(m) == list(names),
               f'{label}: the rows are the stock list in its own order, unsorted ({shown(m)})')
        expect(('widget_set_text_utf8', title, label) in calls and not any(c[0] == 'widget_set_text_utf8' and c[1] == title and c[2] in ('Artists', 'Album Artists') for c in calls),
               f'{label}: the title is the menu row\'s text')
        np = m.widgets['btn_backtoplayer']
        expect((np, 'style:normal:icon') not in m.props, f'{label}: Now Playing keeps the capsule\'s right cap beside the "..."')
        card_texts(m)
        m.click('btn_more')
        expect([vis(m, f'vs_item{i}') for i in range(7)] == [(1, 1)] + [(0, 0)] * 6 and vis(m, 'vs_card') == (1, 1) and vis(m, 'vs_hair')[0] == 0,
               f'{label}: the card has the Name row alone (no Search: no search scope; no Show group), the hairline under Search hidden')
        expect([c[2:] for c in m.calls if c[0] == 'widget_resize' and c[1] == m.widgets['vs_card']][-1][1] == 50
               and all(m.props.get((m.widgets['vs_card'], f'style:{st}:bg_image')) == 'vs_glass1' for st in ('normal', 'pressed', 'over'))
               and all(m.props.get((m.widgets['vs_item0'], f'style:{st}:border_width')) == 0 for st in ('normal', 'pressed', 'over')),
               f'{label}: a 50 px card in its one-row glass, no stray hairline above the row')
        said = [utf8(c[2]) for c in m.calls if c[0] == 'widget_set_tr_text' and c[1] == m.widgets['vs_sub0']]
        expect(vis(m, 'vs_tick0')[0] == 1 and vis(m, 'vs_sub0')[0] == 1 and said and said[-1] == 'A–Z', f'{label}: Name is ticked, A–Z under it')
        root = asset_tree(asset)
        expect(stock_target(m, root, O['NAV_VIEW_X'] + 20, 25)[-1] == 'btn_more' and stock_target(m, root, 290, 25)[-1] == 'btn_backtoplayer' and stock_target(m, root, 40, 25)[-1] == 'btn_return', f'{label}: Back, the "..." and Now Playing are hit')
        at = m.word(pod.DATA['ARTIST_TYPE'][0])
        m.calls = []
        m.click('vs_item4', count=20000000)
        expect(m.word(pod.DATA['ARTIST_TYPE'][0]) == at and not [c for c in m.calls if c[0] in ('write_int_config', 'loadLocalClassList')],
               f'{label}: a stray click on a hidden Show row changes no setting and queries nothing')
        m.call(PSYMS['m1_on_back'], count=200000)
        expect('navigator_back' in m.names(), f'{label}: Back goes back')
        m.call(PSYMS['ar_on_destroy'], count=200000)
        expect('deque_destroy' in m.names(), f'{label}: closing frees the copy')
        # no memory for the page's widgets / window: the tile's stock page
        m = artists_machine(genres=names if cls == 0xf006 else (), composers=names if cls == 0xf005 else ()); m.windows['m1plus_artists'] = 0
        m.call(on_row, a0=rows0 + 12 * row[label], count=2000000)
        expect(('stock_resume', str(home)) in m.calls and 'loadLocalClassList' not in m.names(), f'{label}: a window that will not open leaves the tile\'s stock page')
        m = artists_machine(genres=names if cls == 0xf006 else (), composers=names if cls == 0xf005 else ()); del m.widgets['artists_scrollview']
        m.call(on_row, a0=rows0 + 12 * row[label], count=2000000)
        expect('navigator_back' in m.names() and ('stock_resume', str(home)) in m.calls, f'{label}: an asset that is not ours is left for the tile\'s stock page')
        m = artists_machine(genres=(), composers=()); m.class_lists[cls] = []
        m.call(on_row, a0=rows0 + 12 * row[label], count=2000000)
        expect('list_item_create' not in m.names() and any(c[0] == 'widget_set_text_utf8' and 'Update Local Music' in c[2] for c in m.calls),
               f'{label}: an empty library says so, no rows')

    # Artists itself: sorted, the "..." card with Search Artists, the Show group and Name, and the title Artists
    m = artists_machine(); m.call(on_row, a0=rows0 + 12 * row['Artists'], count=20000000)
    expect(('widget_set_text_utf8', m.widgets['label_title'], 'Artists') in m.calls and [c[1] for c in m.calls if c[0] == 'loadLocalClassList'] == [O['CLASS_ARTISTS']], 'the Artists row: the title is Artists, class 0xf004')
    expect((m.widgets['btn_backtoplayer'], 'style:normal:icon') not in m.props, 'and Now Playing keeps the capsule\'s right cap')
    card_texts(m)
    m.click('btn_more')
    expect([vis(m, f'vs_item{i}') for i in (0, 4, 5, 6)] == [(1, 1)] * 4 and [vis(m, f'vs_item{i}') for i in (1, 2, 3)] == [(0, 0)] * 3 and vis(m, 'vs_hair') == (1, 1),
           'the Artists card has Search Artists, Artists, Album Artists and Name, with the hairline under Search')
    moves = {i: [c[2:] for c in m.calls if c[0] == 'widget_move' and c[1] == m.widgets[f'vs_item{i}']][-1] for i in (6, 4, 5, 0)}
    expect(moves == {6: (0, 0), 4: (0, 50), 5: (0, 100), 0: (0, 150)} and [c[2:] for c in m.calls if c[0] == 'widget_resize' and c[1] == m.widgets['vs_card']][-1][1] == 200
           and all(m.props.get((m.widgets['vs_card'], f'style:{st}:bg_image')) == 'vs_glass4' for st in ('normal', 'pressed', 'over'))
           and (m.widgets['vs_item0'], 'style:normal:border_width') not in m.props, f'the rows are packed Search, Artists, Album Artists, Name; a 200 px card in the four-row glass; the hairline above Name stays ({moves})')
    m.calls = []
    m.click('vs_item6', count=40000000)
    expect(('window_open', 'm1plus_search') in m.calls and vis(m, 'vs_card') == (0, 0), 'Search Artists closes the card and opens the Search page')

    # a genre's tap: our Songs page (songs_open_genre), the genre's name and the Unknown byte; the stock row tap's own sequence when that window will not open
    names = ('Rock', 'Jazz', 'Unknown Genre')
    for k, (name, unknown) in enumerate(zip(names, (0, 0, 1))):
        m = artists_machine(genres=names); m.call(open_, a0=P.HOME_GENRE, count=20000000)
        m.calls = []
        m.call(PSYMS['ar_open'], a0=k, count=8000000)
        expect(('window_open', 'm1plus_songs') in m.calls and 'loadAlbumList' not in m.names()
               and not any(c == ('window_open', 'm1plus_cover') for c in m.calls), f'a tap on genre {name!r} opens our Songs page, not Cover Flow')
        m = artists_machine(genres=names); m.call(open_, a0=P.HOME_GENRE, count=20000000); m.windows['m1plus_songs'] = 0
        m.calls = []
        m.call(PSYMS['ar_open'], a0=k, count=8000000)
        nav = [c for c in m.calls if c[0] == 'navigator_to_with_context']
        expect(nav and nav[0][:3] == ('navigator_to_with_context', 'allmusic_page', O['CLASS_GENRE_SONGS']) and m.word(CI) == O['CLASS_GENRE_SONGS']
               and m.read_cstr(CI + O['CLASSINFO_GENRE']) == name and m.u.mem_read(CI + O['CLASSINFO_GENRE_UNKNOWN'], 1)[0] == unknown,
               f'songs window will not open: the stock row tap\'s sequence for {name!r} (classinfo[0] 0xff09, the name at +0x30d, byte +0xc = {unknown}, then allmusic_page 0xff09)')

    # a composer's tap: Cover Flow on that composer's albums (loadAlbumList(0xf005, row) = getAlbumByComposer, the All songs row last, class 0xff02)
    comps = ('Mozart', 'Bach', 'Unknown Composer')
    m = artists_machine(composers=comps); m.call(open_, a0=P.HOME_COMPOSER, count=20000000)
    m.calls = []
    m.call(PSYMS['ar_open'], a0=1, count=8000000)   # Bach: two albums and the card
    la = [c for c in m.calls if c[0] == 'loadAlbumList']
    expect(('window_open', 'm1plus_cover') in m.calls and la and la[0][1] == O['CLASS_COMPOSERS'] and la[0][3] == 'Bach' and ('window_open', 'm1plus_songs') not in m.calls,
           f'a composer opens Cover Flow with loadAlbumList(0xf005, that composer) ({la[:1]})')
    expect(('widget_set_text_utf8', m.widgets['label_title'], 'Bach') in m.calls and ('widget_set_text_utf8', m.widgets['label_album'], 'Cello Suites') in m.calls,
           'titled with the composer, centred on his first album')
    put_value(m, 2); m.call(PSYMS['on_changed'], count=2000000)
    expect(('widget_set_text_utf8', m.widgets['label_album'], 'All albums') in m.calls and ('widget_set_text_utf8', m.widgets['label_artist'], 'Bach') in m.calls,
           'two albums: the All albums card over the composer')
    m.calls = []
    m.click('btn_songs', count=900000000)
    npw = m.widgets['btn_backtoplayer']
    lad = [c[:2] for c in m.calls if c[0] in ('loadAlbumList', 'loadAlbumdetailList')]
    expect(m.props.get((m.widgets['btn_songs'], 'visible')) == 1 and m.props.get((npw, 'style:normal:icon')) == 'ah_nav_play'
           and lad[:2] == [('loadAlbumList', O['CLASS_COMPOSERS']), ('loadAlbumdetailList', O['CLASS_COMPOSER_ALBUMS'])]
           and ('window_open', 'm1plus_songs') in m.calls and m.word(CI) == O['CLASS_14'],
           f'a composer\'s page has the Songs button too (Now Playing its right cap): our Songs page on the composer\'s songs (0xf005, then 0xff02 on the All songs row: class 0xff14) ({lad})')
    m.call(PSYMS['sg_on_destroy'], count=4000000)
    m.calls = []
    m.tap(O['CF_CX'], count=900000000)
    expect(('window_open', 'm1plus_songs') in m.calls and not any(c[0] == 'navigator_to_with_context' and c[1] == 'albuminfo_page' for c in m.calls),
           'the card: our Songs page on the composer\'s songs, as an artist\'s card')
    m.call(PSYMS['sg_on_destroy'], count=4000000)
    m.windows['m1plus_songs'] = 0   # our page will not open: the stock page on the All songs row
    m.calls = []
    m.tap(O['CF_CX'])
    order = [c[0] for c in m.calls if c[0] in ('loadAlbumList', 'albumcoverinfo_init', 'navigator_to_with_context')][-3:]
    la = [c for c in m.calls if c[0] == 'loadAlbumList']
    expect(order == ['loadAlbumList', 'albumcoverinfo_init', 'navigator_to_with_context'] and la[-1][1] == O['CLASS_COMPOSERS'] and la[-1][3] == 'Bach'
           and ('navigator_to_with_context', 'albuminfo_page', O['CLASS_COMPOSER_ALBUMS'], 2) in m.calls,
           'the card when our page will not open: the composer into the browsing record again, then albuminfo_page with class 0xff02 and the card row')
    cls, rowi, shown_list = m.opened_album
    expect(m.word(m.deques[shown_list][rowi] + O['REC_ID']) == O['ID_ALL_SONGS'] & 0xffffffff, 'that row is the stock All songs row')
    put_value(m, 1); m.call(PSYMS['on_changed'], count=2000000)
    m.tap(O['CF_CX'])
    expect(('navigator_to_with_context', 'albuminfo_page', O['CLASS_COMPOSER_ALBUMS'], 1) in m.calls
           and m.read_cstr(m.word(m.deques[m.opened_album[2]][1] + O['REC_ALBUM'])) == 'Goldberg Variations', 'a centre album opens as the stock composer page opens it (class 0xff02, its row)')
    m.call(PSYMS['on_destroy'], count=2000000)
    # the artist's own scope is untouched by a composer's (the scope is per open)
    m = flat(artists_machine(composers=comps)); m.call(open_, count=20000000); m.call(PSYMS['ar_open'], a0=0, count=8000000)   # (the flat shelf: the stock artist query)
    la = [c for c in m.calls if c[0] == 'loadAlbumList']
    put_value(m, 3); m.call(PSYMS['on_changed'], count=2000000); m.tap(O['CF_CX'], count=900000000)
    expect(la[0][1] == O['CLASS_ARTISTS'] and ('loadAlbumdetailList', O['CLASS_ARTIST_ALBUMS']) in [c[:2] for c in m.calls] and ('window_open', 'm1plus_songs') in m.calls, 'an artist after a composer: class 0xf004 and 0xff01 again, its card opens our Songs page')
    # a composer with one album: no card; the Unknown Composer row: No albums
    m = artists_machine(composers=comps); m.call(open_, a0=P.HOME_COMPOSER, count=20000000)
    m.call(PSYMS['ar_open'], a0=0, count=8000000)
    shown_one = ('widget_set_text_utf8', m.widgets['label_album'], 'Requiem') in m.calls
    put_value(m, 1); m.call(PSYMS['on_changed'], count=2000000)
    expect(shown_one and not any(c[0] == 'widget_set_text_utf8' for c in m.calls), 'a composer with one album gets no card')
    m = artists_machine(composers=comps); m.call(open_, a0=P.HOME_COMPOSER, count=20000000)
    m.call(PSYMS['ar_open'], a0=2, count=8000000)
    expect(any(c[0] == 'widget_set_text_utf8' and c[2] == 'No albums' for c in m.calls), 'a composer without albums says No albums')


def scoped_albums_tests(ctx):
    """A tap on an artist or composer opens our Albums page scoped to them (the shared grid / list mode, the name as the title, the All songs row dropped);
    its Cover Flow button opens the old scoped Cover Flow; a window that will not open falls back to Cover Flow."""
    expect = ctx.expect
    open_ = PSYMS['artists_open']
    ROWH, RGAP = O['LIST_ROW_H'], O['GRID_ROW_GAP']
    CELL_PITCH = O['GRID_COVER'] + O['GRID_TITLE_GAP'] + O['GRID_TITLE_H'] + O['GRID_TITLE_LINE'] + O['GRID_SUB_H'] + RGAP   # the two-line grid's row pitch (patch/grid.h GRID_PITCH2)
    def block(m): return O['AL_HEAD_END'] - O['PH_SHIFT'] + (0 if m.fs.get('/mnt/data/m1plus/albums-view') == b'1\n' else RGAP)   # the name and pills block above the rows (the header without a circle; a list's first row is RGAP under it; the grid's gap is its own)

    def content(m): return [c[3] for c in m.calls if c[0] == 'widget_resize' and c[1] == m.view][-1] - block(m)   # (the rows' height: the block above them is not counted)
    def tap(m, x, y):
        sv_y = SCREEN_Y0 + block(m)
        m.touch('down', x, sv_y + y, 1000, fn='al_on_down'); calls = list(m.calls)
        m.touch('up', x, sv_y + y, 1080, fn='al_on_up', count=40000000); m.calls = calls + m.calls
    def opened(artists=('Miles Davis', 'Nina Simone', 'Unknown Artist'), composers=(), view=b'0\n', i=0, home=0, files=None):
        m = flat(artists_machine(artists=artists, composers=composers, albums_page=True))
        if files: m.fs.update(files)
        if view is not None: m.fs['/mnt/data/m1plus/albums-view'] = view
        m.call(open_, a0=home, count=20000000)
        m.calls = []
        m.call(PSYMS['ar_open'], a0=i, count=40000000)
        return m

    # an artist: the Albums page (list mode as saved), the artist's albums without the All songs row, the artist as the title
    m = opened()
    la = [c for c in m.calls if c[0] == 'loadAlbumList']
    expect(('window_open', 'm1plus_albums') in m.calls and ('window_open', 'm1plus_cover') not in m.calls,
           'a tap on an artist opens the Albums page, not Cover Flow')
    expect(la and la[0][1] == O['CLASS_ARTISTS'] and la[0][3] == 'Miles Davis', f'the stock artist query runs for that artist ({la[:1]})')
    expect(content(m) == 4 * ROWH, f'three albums and the All Songs row last ({content(m)} px of list rows)')
    expect(m.props.get((m.widgets['sg_rail'], 'visible')) == 0 and m.props.get((m.widgets['sg_rail'], 'sensitive')) == 0 and not [f for f in m.fills if f[0] == O['SG_HDR_BG']],
           'the artist\'s own list has no sections and no rail (the Index Rail switch is on here: the rail of the Artists page behind it is hidden)')
    expect(('widget_set_text_utf8', m.widgets['label_title'], 'Miles Davis') in m.calls, 'the title is the artist')
    expect(m.fs['/mnt/data/m1plus/albums-view'] == b'0\n' and m.props.get((m.widgets['vs_tick5'], 'visible')) == 1,
           'the list mode saved for Albums is the mode used, the "..." card ticks List')
    # the covers are the library's files (Jazz Hits is filed under Various Artists there)
    loads = []
    for _ in range(12):
        m.call(PSYMS['al_on_load'], count=40000000); loads += [c[1] for c in m.calls if c[0] == 'widget_load_image' and c[1].startswith('file://')]
        if not any(c[0] == 'timer_add' and c[1] == PSYMS['al_on_load'] for c in m.calls): break
    jazz = 'file://' + art_file(fnv(fnv(O['FNV_SEED'], 'Various Artists'), 'Jazz Hits'))
    expect(jazz in loads and len(set(loads)) == 3, f'the covers take the library album\'s cache keys ({loads})')
    # a tap on the second row opens the artist's album page (class 0xff01)
    m.calls = []
    tap(m, 100, ROWH + 10)
    expect(('navigator_to_with_context', 'albuminfo_page', O['CLASS_ARTIST_ALBUMS'], 1) in m.calls
           and [c for c in m.calls if c[0] == 'loadAlbumList'][-1][3] == 'Miles Davis', 'a tap on an album opens its page as the artist\'s album (0xff01, its row)')
    # the page's order (its "..." card, albums-sort; the stock order here, Title, unless the file says another): the Artist order sorts the artist's albums by title and keeps the All Songs row last;
    # a tap still opens the stock row, and the covers are still the library albums' (the keys follow the stock row, not the position)
    ms = opened(files={'/mnt/data/m1plus/albums-sort': b'1\n'})
    ms.calls = []
    tap(ms, 100, 10)
    expect(('navigator_to_with_context', 'albuminfo_page', O['CLASS_ARTIST_ALBUMS'], 0) in ms.calls, 'the saved Artist order is Title on one artist\'s page (the stock order): the first row is stock row 0')
    ms.calls = []
    tap(ms, 100, 3 * ROWH + 10)
    expect(not [c for c in ms.calls if c[:2] == ('navigator_to_with_context', 'albuminfo_page') and c[3] < 3], 'the All Songs row stays last: the fourth row opens none of the three albums')
    ms.calls = []
    loads = []
    for _ in range(12):
        ms.call(PSYMS['al_on_load'], count=40000000); loads += [c[1] for c in ms.calls if c[0] == 'widget_load_image' and c[1].startswith('file://')]
        if not any(c[0] == 'timer_add' and c[1] == PSYMS['al_on_load'] for c in ms.calls): break
    jazz = 'file://' + art_file(fnv(fnv(O['FNV_SEED'], 'Various Artists'), 'Jazz Hits'))
    expect(jazz in loads and len(set(loads)) == 3, f'the covers still take the library albums\' keys under the sorted order ({loads})')
    # the toggle persists in the shared file and keeps the artist's albums
    m.calls = []
    view_switch(m, 40000000)
    expect(m.fs.get('/mnt/data/m1plus/albums-view') == b'1\n' and content(m) == RGAP + 2 * CELL_PITCH, 'the toggle switches to the grid and writes the shared file')
    # Cover Flow, one tap away, on the same artist
    m.calls = []
    m.call(PSYMS['al_on_cover'], count=40000000)
    la = [c for c in m.calls if c[0] == 'loadAlbumList']
    expect(('window_open', 'm1plus_cover') in m.calls and la and la[0][3] == 'Miles Davis' and ('widget_set_text_utf8', m.widgets['label_title'], 'Miles Davis') in m.calls,
           'the Cover Flow button opens Cover Flow scoped to the same artist')
    expect(m.fs.get('/mnt/data/m1plus/albums-view') == b'1\n', 'Cover Flow is never stored as the mode: the file still says grid')
    m.call(PSYMS['m1_on_back'], count=2000000)
    m.calls = []
    m.call(PSYMS['al_on_destroy'], count=2000000)
    expect(m.names().count('deque_destroy') >= 2, 'closing frees the album list and the artist row')
    expect(m.fs.get('/mnt/data/m1plus/albums-view') == b'1\n', 'Back from the scoped page leaves the stored mode alone')

    # the mode is the one shared file: the grid chosen on the artist's page is the next artist's and Home > Albums', and the other way round
    grid = lambda m: m.props.get((m.widgets['vs_tick4'], 'visible')) == 1
    m2 = opened(view=b'1\n', i=1)
    expect(grid(m2) and content(m2) == RGAP + CELL_PITCH, 'an artist tap opens the grid when the grid was chosen last')
    m3 = artists_machine(albums_page=True); m3.fs.update(m.fs); m3.call(PSYMS['albums_open'], count=20000000)
    expect(grid(m3), 'Home > Albums opens in the mode chosen on the artist page')
    view_switch(m3, 40000000)
    expect(m3.fs.get('/mnt/data/m1plus/albums-view') == b'0\n', 'toggled on Home > Albums: list')
    m4 = flat(artists_machine(albums_page=True)); m4.fs.update(m3.fs); m4.call(open_, count=5000000); m4.calls = []
    m4.call(PSYMS['ar_open'], a0=0, count=40000000)
    expect(not grid(m4) and content(m4) == 4 * ROWH and ('window_open', 'm1plus_cover') not in m4.calls, 'and the next artist tap opens the list, never Cover Flow')

    # the All Songs row: the last tile, the artist as its second line, our Songs page on every song of the artist
    m = opened(); m.strings = {'local_allsong': 'All Songs'}
    m.canvas = m.alloc(0x80); m.oy_canvas = m.canvas
    ev = m.paint_event()
    m.setword(m.canvas + O['CANVAS_OY'], SCREEN_Y0 & 0xffffffff)
    m.texts.clear(); m.blits.clear()
    m.setword(m.sv + SC_YOFF, 200 - O['PH_SHIFT'])   # (the rows start under the name and the pills)
    m.call(PSYMS['al_on_paint'], a0=0, a1=ev, count=400000000)
    tx = [t for t, r in m.texts]
    expect(tx == ['Bitches Brew', 'Jazz Hits', 'Kind of Blue', 'All Songs'], f'the fourth row is All Songs, with no line under it (an artist\'s albums show their years) ({tx})')
    m.calls = []
    tap(m, 100, 3 * ROWH + 10)
    expect(('window_open', 'm1plus_songs') in m.calls and not any(c[0] == 'navigator_to_with_context' for c in m.calls), 'a tap on All Songs opens our Songs page on the artist\'s songs')
    m = opened(); m.windows['m1plus_songs'] = 0; m.calls = []
    tap(m, 100, 3 * ROWH + 10)
    expect(('navigator_to_with_context', 'albuminfo_page', O['CLASS_ARTIST_ALBUMS'], 3) in m.calls, 'the Songs page will not open: the stock page on the All songs row')
    m = opened(i=1, view=b'1\n')
    expect(content(m) == RGAP + CELL_PITCH, 'one album: no All Songs tile')
    m = opened(i=0, view=b'1\n'); m.calls = []
    tap(m, O['GRID_MARGIN'] + O['GRID_COVER'] + O['GRID_GAP'] + 10, RGAP + CELL_PITCH + 10)   # the grid's fourth tile: row 1, column 1
    expect(('window_open', 'm1plus_songs') in m.calls, 'the grid\'s last tile is All Songs too')

    # one album, none
    m = opened(i=1)
    expect(content(m) == ROWH, 'one album: one row')
    m = opened(i=2)
    expect(any(c[0] == 'widget_set_text_utf8' and c[2] == 'No albums' for c in m.calls), 'an artist without albums says No albums')

    # a composer: loadAlbumList(0xf005), class 0xff02
    m = opened(composers=('Mozart', 'Bach', 'Unknown Composer'), home=pod_pages.HOME_COMPOSER, i=1)
    la = [c for c in m.calls if c[0] == 'loadAlbumList']
    expect(('window_open', 'm1plus_albums') in m.calls and la and la[0][1] == O['CLASS_COMPOSERS'] and la[0][3] == 'Bach'
           and ('widget_set_text_utf8', m.widgets['label_title'], 'Bach') in m.calls and content(m) == 3 * ROWH, 'a composer: his two albums and the All Songs row on the Albums page')
    m.calls = []
    tap(m, 100, 10)
    expect(any(c[:3] == ('navigator_to_with_context', 'albuminfo_page', O['CLASS_COMPOSER_ALBUMS']) for c in m.calls), 'and his album page opens as a composer\'s (0xff02)')
    m.calls = []
    tap(m, 100, 2 * ROWH + 10)
    lad = [c[:2] for c in m.calls if c[0] in ('loadAlbumList', 'loadAlbumdetailList')]
    expect(('window_open', 'm1plus_songs') in m.calls and lad[-1:] == [('loadAlbumdetailList', O['CLASS_COMPOSER_ALBUMS'])]
           and not any(c[0] == 'navigator_to_with_context' and c[1] == 'albuminfo_page' for c in m.calls) and m.word(pod.DATA['CLASSINFO'][0]) == O['CLASS_14'],
           f'a composer\'s All Songs row opens our Songs page on the composer\'s songs (class 0xff14), as Cover Flow\'s card ({lad})')

    # a window that will not open: Cover Flow on the artist, as before
    m = artists_machine(); m.call(open_, count=5000000); m.calls = []
    m.call(PSYMS['ar_open'], a0=0, count=8000000)
    expect(('window_open', 'm1plus_albums') in m.calls and ('window_open', 'm1plus_cover') in m.calls, 'the Albums window will not open: Cover Flow on the artist')


SORT_FILE = '/mnt/data/m1plus/albums-sort'
# Miles Davis's albums in the stock order (by title, which is also our Title order): Bitches Brew (0), Jazz Hits (1), Kind of Blue (2); the library songs, newest first, with their years
SCOPED_SONGS = [('Bitches Brew', 1970), ('Kind of Blue', 1959), ('Jazz Hits', 1990)]
SCOPED_ORDERS = {0: [0, 1, 2], 1: [0, 1, 2],   # Title; the saved Artist is Title here
                 2: [0, 2, 1],                  # Recently Added: Bitches Brew, Kind of Blue, Jazz Hits
                 3: [1, 0, 2]}                  # Year, newest first: Jazz Hits 1990, Bitches Brew 1970, Kind of Blue 1959
SCOPED_REV = {0: [2, 1, 0], 1: [2, 1, 0],       # Z-A (the saved Artist's letter b is Title, Z-A here)
              2: [1, 2, 0],                     # Oldest First, by newest song: Jazz Hits, Kind of Blue, Bitches Brew
              3: [2, 0, 1]}                     # Oldest First: Kind of Blue 1959, Bitches Brew 1970, Jazz Hits 1990


def flat(m):
    """The Album Artists flavour (ARTIST_TYPE 1): an artist's page there keeps the flat album list without section headings (patch/albums.c al_open), the page these tests measure; the
    Artists flavour's headed page is test/pod/albums.py sections_*_tests."""
    m.setword(pod.DATA['ARTIST_TYPE'][0], 1)
    m.album_artists = []   # (the Artists page keeps the same rows, so a test's row index names the same artist)
    return m


def cover_artist(m):
    """The artist Cover Flow last opened on, by its title (coverflow_artist sets label_title to the row's name): an Artists-view artist's shelf is by sections (as_sections reads the library
    lists), so no loadAlbumList names him."""
    at = [i for i, c in enumerate(m.calls) if c == ('window_open', 'm1plus_cover')]
    t = [c[2] for c in m.calls[at[-1]:] if c[0] == 'widget_set_text_utf8' and c[1] == m.widgets.get('label_title')] if at else []
    return t[0].encode('latin-1').decode() if t else None


def scoped_machine(sort=None, albums_page=True, view=b'0\n'):
    m = flat(artists_machine(albums_page=albums_page))
    rows = []
    for i, (album, year) in enumerate(SCOPED_SONGS):
        r = m.record(album=album, artist='x', path=f'/mnt/mmc/s/{i}.flac', rid=700 + i)
        m.setword(r + O['REC_YEAR'], year); rows.append(r)
    m.class_lists[O['CLASS_ALL_SONGS']] = rows
    m.fs['/mnt/data/m1plus/albums-view'] = view
    m.fs.pop(SORT_FILE, None)   # (the default, Artist, unless the test gives one)
    if sort is not None: m.fs[SORT_FILE] = sort
    if albums_page:
        for i, t in enumerate(('Title', 'Artist', 'Recently Added', 'Year', 'Grid', 'List', 'Search Albums')): m.wtext[m.widgets[f'vs_label{i}']] = t
        for i in range(4): m.wtext[m.widgets[f'vs_sub{i}']] = 'A–Z'
    m.measure = lambda t: 60   # (the card is fitted: 180 px)
    m.call(PSYMS['artists_open'], a0=0, count=20000000)
    forget_card(m)   # (the machine's widgets are shared by both pages: the Artists page's bind hid rows of the card the Albums page finds whole in its own window)
    m.calls = []
    return m


def scoped_sort_tests(ctx):
    """One album order for every album list (docs/modules/albums.md): the artist's page offers Title, Recently Added and Year (no Artist row, a 200 px card), shows the saved Artist
    order as Title, writes the shared albums-sort; the artist's Cover Flow follows the same order."""
    expect = ctx.expect
    ROWH = O['LIST_ROW_H']
    TOP_ROWS = O['AL_HEAD_END'] - O['PH_SHIFT'] + O['GRID_ROW_GAP']   # the list's first row (the name and the pills above it)
    def tap(m, y):
        m.calls = []
        m.touch('down', 100, 80 + TOP_ROWS + y, 1000, fn='al_on_down')
        m.touch('up', 100, 80 + TOP_ROWS + y, 1080, fn='al_on_up', count=40000000)
        return [c[3] for c in m.calls if c[:2] == ('navigator_to_with_context', 'albuminfo_page')]
    # the card: Grid, List and three sort rows, packed, 250 px, the five-row glass; no Search row (it searched every album, not the artist's); hidden rows are insensitive; the names are all there
    m = scoped_machine(); m.call(PSYMS['ar_open'], a0=0, count=40000000)
    m.click('btn_more')
    expect(vis(m, 'vs_item1') == (0, 0) and vis(m, 'vs_item6') == (0, 0), 'the scoped card has no Artist row and no Search row: hidden and insensitive')
    expect(all(vis(m, f'vs_item{i}') == (1, 1) for i in (0, 2, 3, 4, 5)) and vis(m, 'vs_card') == (1, 1), 'Grid, List, Title, Recently Added and Year are shown')
    moves = {i: [c[2:] for c in m.calls if c[0] == 'widget_move' and c[1] == m.widgets[f'vs_item{i}']] for i in (0, 2, 3, 4, 5)}
    expect(moves == {4: [(0, 0)], 5: [(0, 50)], 0: [(0, 100)], 2: [(0, 150)], 3: [(0, 200)]}, f'the rows are packed from the top, Grid and List first ({moves})')
    expect(vis(m, 'vs_hair')[0] == 0, 'no hairline over Grid (nothing above it)')
    expect(all(m.props.get((m.widgets['vs_card'], f'style:{st}:bg_image')) == 'vs_glass5' for st in ('normal', 'pressed', 'over')), 'the card is drawn in the 250 px, five-row glass')
    expect([c[2:] for c in m.calls if c[0] == 'widget_resize' and c[1] == m.widgets['vs_card']][-1][1] == 250, 'the card is 250 px high')
    expect([vis(m, f'vs_tick{i}')[0] for i in range(4)] == [1, 0, 0, 0], 'the saved Artist (the default) shows as Title: Title is ticked')
    # the library page keeps four sorts and adds the Favorites row: eight rows, the eight-row glass
    ml = scoped_machine(); ml.call(PSYMS['albums_open'], count=20000000); ml.calls = []; ml.click('btn_more')
    expect(all(vis(ml, f'vs_item{i}') == (1, 1) for i in range(8)) and ml.props.get((ml.widgets['vs_card'], 'style:normal:bg_image')) == 'vs_glass8',
           'the library page keeps its rows and the Favorites row, in the eight-row glass')
    # each saved order on the scoped page: the list, the tick, the stock row a tap opens
    for k, order in SCOPED_ORDERS.items():
        m = scoped_machine(f'{k}\n'.encode()); m.call(PSYMS['ar_open'], a0=0, count=40000000)
        got = [tap(m, r * ROWH + 10) for r in range(3)]
        expect(got == [[o] for o in order], f'albums-sort {k}: the artist\'s rows open stock rows {order} ({got})')
        m.click('btn_more')
        tk = 0 if k == 1 else k
        expect([vis(m, f'vs_tick{i}')[0] for i in range(4)] == [int(i == tk) for i in range(4)], f'albums-sort {k}: the tick is on row {tk}')
    # a row writes the shared file and re-sorts; the library page then reads it
    m = scoped_machine(); m.call(PSYMS['ar_open'], a0=0, count=40000000)
    m.calls = []; m.click('btn_more'); m.click('vs_item3')
    expect(m.fs.get(SORT_FILE) == b'3\n' and ('rename', SORT_FILE + '.tmp', SORT_FILE) in m.calls, 'Year on the artist page writes albums-sort, atomically')
    got = [tap(m, r * ROWH + 10) for r in range(3)]
    expect(got == [[o] for o in SCOPED_ORDERS[3]], f'and the list is in the Year order ({got})')
    m.calls = []; m.click('btn_more'); m.click('vs_item0')
    expect(m.fs.get(SORT_FILE) == b'0\n', 'Title writes 0 once another order is saved')
    # Title is ticked when Artist is saved: a tap on it is the tap on the ticked row, so it reverses the shown Title order (saved as Title, Z-A)
    m = scoped_machine(); m.call(PSYMS['ar_open'], a0=0, count=40000000)
    m.calls = []; m.click('btn_more'); m.click('vs_item0')
    expect(m.fs.get(SORT_FILE) == b'a\n', 'the ticked Title row flips the direction: albums-sort is Title, Z-A')
    got = [tap(m, r * ROWH + 10) for r in range(4)]
    expect(got == [[2], [1], [0], []], f'the artist\'s rows are reversed and the All Songs row stays last ({got})')
    # reversed orders: the second line, the order, the All Songs row last, the library page and the artist's Cover Flow follow
    for k, order in SCOPED_REV.items():
        data = chr(ord('a') + k).encode() + b'\n'
        m = scoped_machine(data); m.call(PSYMS['ar_open'], a0=0, count=40000000)
        got = [tap(m, r * ROWH + 10) for r in range(3)]
        expect(got == [[o] for o in order], f'albums-sort {data!r}: the artist\'s rows open stock rows {order} ({got})')
        m.calls = []; m.click('btn_more')
        tk = 0 if k == 1 else k
        said = {i: [c[2] for c in m.calls if c[0] == 'widget_set_tr_text' and c[1] == m.widgets[f'vs_sub{i}']] for i in range(4)}
        want = ('Z\u2013A' if tk < 2 else 'Oldest First')
        expect(said[tk] and utf8(said[tk][-1]) == want and vis(m, f'vs_sub{tk}')[0] == 1 and all(vis(m, f'vs_sub{i}')[0] == 0 for i in range(4) if i != tk), f'albums-sort {data!r}: only row {tk} shows "{want}"')
        m.click(f'vs_item{tk}')
        expect(m.fs.get(SORT_FILE) == f'{tk}\n'.encode(), 'a tap on the ticked row flips it back to the default direction')
        expect(tap(m, 3 * ROWH + 10) == [] , 'the All Songs row is still the fourth')   # (it opens the Songs page, which binds the shared "..." name: last)
        ml = scoped_machine(data, albums_page=False); ml.call(PSYMS['ar_open'], a0=0, count=8000000)
        seen = []
        for c in range(3):
            put_value(ml, c); ml.call(PSYMS['on_changed'], count=2000000)
            ml.tap(O['CF_CX'])
            seen += [x[3] for x in ml.calls if x[:2] == ('navigator_to_with_context', 'albuminfo_page')]
        expect(seen == order, f'albums-sort {data!r}: the artist\'s Cover Flow shelf opens stock rows {order} ({seen})')
    m = scoped_machine(b'2\n'); m.call(PSYMS['albums_open'], count=20000000)
    expect(m.fs[SORT_FILE] == b'2\n', 'the library page reads the same file')
    # the artist's Cover Flow: the same order (Artist as Title), the covers keyed by stock row
    for k, order in SCOPED_ORDERS.items():
        m = scoped_machine(f'{k}\n'.encode() if k != 1 else b'1\n', albums_page=False); m.call(PSYMS['ar_open'], a0=0, count=8000000)
        seen = []
        for c in range(3):
            put_value(m, c); m.call(PSYMS['on_changed'], count=2000000)
            m.tap(O['CF_CX'])
            seen += [x[3] for x in m.calls if x[:2] == ('navigator_to_with_context', 'albuminfo_page')]
        expect(seen == order, f'albums-sort {k}: the artist\'s Cover Flow shelf opens stock rows {order} ({seen})')


# Miles Davis's songs as the stock artist query lists them (class 0xff11): the albums' tracks with their year tags. Kind of Blue: 1962, 1959 and no tag (earliest wins);
# Bitches Brew 1970; Jazz Hits has no usable year (999 and 3000 are out of the 1000..2999 range); a song of an album the page does not list is ignored.
PAGE_SONGS = [('Kind of Blue', 1962), ('Kind of Blue', 1959), ('Kind of Blue', 0), ('Bitches Brew', 1970), ('Jazz Hits', 999), ('Jazz Hits', 3000), ('Other Album', 1980)]


def pills_machine(view=b'0\n', sort=None, home=0, i=0, songs=True):
    m = flat(artists_machine(albums_page=True))
    recs = []
    for n, (album, year) in enumerate(PAGE_SONGS):
        path = f'/mnt/mmc/Miles Davis/{album}/{n}.flac'
        r = m.record(album=album, artist='Miles Davis', path=path, rid=800 + n)
        m.setword(r + O['REC_YEAR'], year); m.present.add(path); recs.append(r)
    if songs: m.artist_songs['Miles Davis'] = recs
    m.tracklist = recs
    m.fs['/mnt/data/m1plus/albums-view'] = view
    if sort is not None: m.fs['/mnt/data/m1plus/albums-sort'] = sort
    for n, t in (('btn_play', 'Play'), ('btn_shuffle', 'Shuffle')): m.wtext[m.widgets[n]] = t
    m.call(PSYMS['artists_open'], a0=home, count=20000000)
    m.calls = []
    m.call(PSYMS['ar_open'], a0=i, count=40000000)
    m.open_calls = list(m.calls)
    return m


def scoped_pills_tests(ctx):
    """An artist's albums page (docs/modules/albums.md "Artist page"): Play and Shuffle pills under the large title, the albums' years as their grey line."""
    expect = ctx.expect
    ROWH, RGAP, END = O['LIST_ROW_H'], O['GRID_ROW_GAP'], O['AL_HEAD_END'] - O['PH_SHIFT']   # END: the artist header's block (no circle)
    PITCH = O['GRID_COVER'] + O['GRID_TITLE_GAP'] + O['GRID_TITLE_H'] + O['GRID_TITLE_LINE'] + O['GRID_SUB_H'] + RGAP
    expect(O['AL_PILLS_END'] == O['SG_PILL_Y'] + O['SG_PILL_H'] == END and O['AL_HEAD_END'] == O['AL_HEAD_PILL_Y'] + O['SG_PILL_H'] and O['AL_PLAY_W'] == 145 and O['AL_SHUFFLE_W'] == 145 and O['AL_PLAY_X'] == 10 and O['AL_SHUFFLE_X'] == 165 and O['AL_SHUFFLE_X'] - (O['AL_PLAY_X'] + O['AL_PLAY_W']) == 10, 'the pill block ends where the Songs page\'s pills do (52 + 40) and, under a source artist\'s circle, 148 + 40; the page\'s Play and Shuffle pills are 145 wide, Play at x 10 and Shuffle at x 165 (a 10 px gap)')
    # the asset: two hidden pills in the content view after the large title, the Songs page's look; Play 145 wide at x 10, Shuffle 145 wide at x 165
    tree = awtk_ui.parse(open(os.path.join(WORK, 'rootfs', 'release/assets/default/raw/ui/m1plus_albums.bin'), 'rb').read())
    grid = tree.find('view_grid')
    kids = {c.name: c for c in grid.children}
    expect(list(kids) == ['al_title', 'btn_play', 'btn_shuffle', 'al_name'], f'the content view holds the large title, the two pills and the header\'s name ({list(kids)})')
    for nm, x, w, icon in (('btn_play', 10, 145, 'sg_play'), ('btn_shuffle', 165, 145, 'sg_shuffle')):
        b = kids[nm]
        expect((b.x, b.y, b.w, b.h) == (x, O['SG_PILL_Y'], w, O['SG_PILL_H']) and b.type == 'button' and b.get('visible') == 'false' and b.get('sensitive') == 'false'
               and b.get('style:normal:bg_color') == '#1C1C1E' and b.get('style:pressed:bg_color') == '#333335' and b.get('style:normal:round_radius') == '20'
               and b.get('style:normal:icon') == icon and b.get('style:normal:font_size') == '18', f'{nm}: the Songs page\'s flat pill ({w} x 40 at x {x}), hidden and insensitive until the payload shows it')

    # the library Albums page has none
    m = artists_machine(albums_page=True); m.fs['/mnt/data/m1plus/albums-view'] = b'0\n'; m.call(PSYMS['albums_open'], count=20000000)
    expect(all(m.props.get((m.widgets[n], 'visible'), 0) != 1 for n in ('btn_play', 'btn_shuffle')) and m.props.get((m.widgets['btn_play'], 'sensitive'), 0) != 1,
           'the library Albums page keeps the pills hidden')
    expect(('widget_set_text_utf8', m.widgets['al_title'], 'Albums') in m.calls, 'and its title is Albums')

    for mode, view in (('list', b'0\n'), ('grid', b'1\n')):
        m = pills_machine(view)
        top = END + RGAP   # list rows right under the block's gap; the grid's first gap is the same RGAP
        for nm in ('btn_play', 'btn_shuffle'):
            w = m.widgets[nm]
            expect(m.props.get((w, 'visible')) == 1 and m.props.get((w, 'sensitive')) == 1 and (w, O['EVT_CLICK']) in m.bound, f'{mode}: {nm} is shown, sensitive and bound')
        expect(('widget_set_text_utf8', m.widgets['al_title'], 'Miles Davis') in m.calls, f'{mode}: the large title is the artist')
        h = [c[3] for c in m.calls if c[0] == 'widget_resize' and c[1] == m.view][-1]
        want = (top + 4 * ROWH) if mode == 'list' else (END + RGAP + 2 * PITCH)
        expect(h == want, f'{mode}: the content is the title block, the pills and the albums ({h}, want {want})')
    # years: the grey line, as the Year order reads them (earliest tag 1000..2999 of the album's songs), empty without one; the All Songs row has none
    for mode, view in (('list', b'0\n'), ('grid', b'1\n')):
        m = pills_machine(view)
        m.strings = {'local_allsong': 'All Songs'}
        m.canvas = m.alloc(0x80); m.oy_canvas = m.canvas
        ev = m.paint_event()
        m.setword(m.canvas + O['CANVAS_OY'], SCREEN_Y0 & 0xffffffff)
        m.texts.clear(); m.blits.clear()
        m.setword(m.sv + SC_YOFF, 200 - O['PH_SHIFT'])   # (the rows start under the name and the pills: scrolled so the whole list is in the window)
        m.call(PSYMS['al_on_paint'], a0=0, a1=ev, count=400000000)
        tx = [t for t, r in m.texts]
        expect(tx[:4] == ['Bitches Brew', 'Jazz Hits', 'Kind of Blue', 'All Songs'], f'{mode}: titles ({tx})')
        expect(tx[4:] == ['1970', '1959'], f'{mode}: Bitches Brew 1970, Kind of Blue 1959 (the earliest tag), Jazz Hits and All Songs empty ({tx})')
    # one read of the artist's songs; none for the sorts that need no years beyond it
    qs = [c for c in m.open_calls if c[0] == 'loadAlbumdetailList']
    expect(len(qs) == 1 and qs[0][1] == O['CLASS_ARTIST_ALBUMS'], f'one read of the artist\'s songs on open ({qs})')
    expect(not [c for c in m.open_calls if c[0] == 'loadLocalClassList' and c[1] == O['CLASS_ALL_SONGS']], 'no scan of the library')
    # no songs read: no years, the page still opens
    m = pills_machine(b'0\n', songs=False)
    expect(m.props.get((m.widgets['btn_play'], 'visible')) == 1, 'an artist query that gives no songs still opens the page with its pills')

    # Play: the artist's songs in order from the first; Shuffle: the stock Shuffle mode from a random one
    m = pills_machine(); m.mode = 2
    m.calls = []
    m.click('btn_play', count=900000000)
    calls = list(m.calls)
    ls = [c for c in calls if c[0] == 'loadAlbumdetailList']
    expect(m.played and m.played[1] == 0 and m.played[0] == m.tracklist and m.mode == 0 and [c[3] for c in calls if c[0] == 'loadSongList'] == [O['CLASS_ARTIST_SONGS']]
           and ls, 'Play: every song of the artist in order from the first (class 0xff11), Shuffle mode off')
    m = pills_machine(); m.mode = 0
    m.calls = []
    m.click('btn_shuffle', count=900000000)
    nav = [c for c in m.calls if c[0] == 'navigator_to_with_context' and c[1] == 'playing_page']
    expect(('mclSetPlayMode', 2) in m.calls and nav and m.played[0] == m.tracklist and 0 <= m.played[1] < len(m.tracklist), 'Shuffle: the same list in the stock Shuffle mode from a random song')
    expect(not [c for c in m.calls if c[0] == 'loadLocalClassList' and c[1] == O['CLASS_ALL_SONGS']], 'Shuffle reads no library list')

    # taps: the first row is at the pill block's end, a tap on the pill block plays/opens no album
    m = pills_machine(b'0\n')
    for y, want in ((END + RGAP - 3, False), (END + RGAP + 5, True)):
        m.calls = []
        m.touch('down', 100, SCREEN_Y0 + y, 1000, fn='al_on_down'); m.touch('up', 100, SCREEN_Y0 + y, 1080, fn='al_on_up', count=40000000)
        expect(bool([c for c in m.calls if c[:2] == ('navigator_to_with_context', 'albuminfo_page')]) == want, f'list: a tap at content y {y} {"opens the first album" if want else "opens nothing"}')
    # the small title appears once the name has scrolled away (AL_HEAD_COLLAPSE: the name's box bottom, as the playlist header's)
    m = pills_machine(b'0\n')
    small = m.widgets['label_title']
    m.setword(m.sv + O['SC_YOFF'], O['AL_HEAD_COLLAPSE'] - O['PH_SHIFT'] - 1); m.call(PSYMS['al_on_scroll'], count=4000000)
    expect(m.props.get((small, 'visible'), 0) == 0, 'one px short of AL_HEAD_COLLAPSE - PH_SHIFT the small title is hidden')
    m.setword(m.sv + O['SC_YOFF'], O['AL_HEAD_COLLAPSE'] - O['PH_SHIFT']); m.call(PSYMS['al_on_scroll'], count=4000000)
    expect(m.props.get((small, 'visible')) == 1, 'at AL_HEAD_COLLAPSE - PH_SHIFT (36) it shows')

    # a composer's page: the same pills and years, the composer's songs through the stock composer queries (0xf005, then 0xff02 on the All songs row: class 0xff14)
    def composer_machine():
        m = artists_machine(composers=('Mozart', 'Bach', 'Unknown Composer'), albums_page=True)
        recs = []
        for n, (album, year) in enumerate((('Cello Suites', 1720), ('Goldberg Variations', 1741), ('Goldberg Variations', 0))):
            r = m.record(album=album, artist='Glenn Gould', path=f'/mnt/mmc/Bach/{album}/{n}.flac', rid=900 + n)
            m.setword(r + O['REC_YEAR'], year); m.present.add(f'/mnt/mmc/Bach/{album}/{n}.flac'); recs.append(r)
        m.composer_songs['Bach'] = recs; m.tracklist = recs
        m.fs['/mnt/data/m1plus/albums-view'] = b'0\n'
        for n, t in (('btn_play', 'Play'), ('btn_shuffle', 'Shuffle')): m.wtext[m.widgets[n]] = t
        m.call(PSYMS['artists_open'], a0=pod_pages.HOME_COMPOSER, count=20000000); m.calls = []
        m.call(PSYMS['ar_open'], a0=1, count=40000000); m.open_calls = list(m.calls)
        return m
    m = composer_machine()
    qs = [c for c in m.open_calls if c[0] in ('loadAlbumList', 'loadAlbumdetailList')]
    expect(all(m.props.get((m.widgets[n], 'visible')) == 1 and m.props.get((m.widgets[n], 'sensitive')) == 1 for n in ('btn_play', 'btn_shuffle'))
           and [c[:2] for c in qs][-2:] == [('loadAlbumList', O['CLASS_COMPOSERS']), ('loadAlbumdetailList', O['CLASS_COMPOSER_ALBUMS'])],
           f'a composer\'s page has the pills and reads the composer\'s songs once ({[c[:2] for c in qs]})')
    m.strings = {'local_allsong': 'All Songs'}
    m.canvas = m.alloc(0x80); m.oy_canvas = m.canvas
    ev = m.paint_event()
    m.setword(m.canvas + O['CANVAS_OY'], SCREEN_Y0 & 0xffffffff)
    m.texts.clear(); m.blits.clear()
    m.setword(m.sv + SC_YOFF, 0)   # (the header without the circle is short: the three rows are in view)
    m.call(PSYMS['al_on_paint'], a0=0, a1=ev, count=400000000)
    tx = [t for t, r in m.texts]
    expect(tx == ['Cello Suites', 'Goldberg Variations', 'All Songs', '1720', '1741'], f'a composer\'s albums show their years; All Songs has no line (not the composer\'s name) ({tx})')
    m.calls = []
    m.click('btn_play', count=900000000)
    expect(m.played and m.played[1] == 0 and [c[3] for c in m.calls if c[0] == 'loadSongList'] == [O['CLASS_14']],
           'Play on a composer\'s page: every song of the composer from the first, class 0xff14 (what the stock All songs row leaves)')
    m = composer_machine(); m.calls = []
    m.click('btn_shuffle', count=900000000)
    expect(m.played and [c[3] for c in m.calls if c[0] == 'loadSongList'] == [O['CLASS_14']], 'Shuffle on a composer\'s page plays the composer\'s songs (0xff14)')


def name_order_tests(ctx):
    """The Name order of the "..." card (docs/modules/artists.md): A-Z is today's order, Z-A its mirror (sections and rail Z..A, "#" last, the Unknown row still last), tapping the ticked row
    reverses and saves per page (artists-sort, genres-sort, composers-sort: "a" Z-A, anything else A-Z), a save that fails changes nothing."""
    expect = ctx.expect
    open_ = PSYMS['artists_open']
    D = '/mnt/data/m1plus/'
    stock = ['the Beatles', 'Zed', 'Abba', 'Miles Davis', '2 Pac', 'Unknown Artist']
    def letters(m): return [l for _, l in sorted(headers(m).items())]
    def rail_on(m): return m.props.get((m.rail, 'visible')) != 0 and m.props.get((m.rail, 'sensitive')) != 0
    def sub(m): return [utf8(c[2]) for c in m.calls if c[0] == 'widget_set_tr_text' and c[1] == m.widgets['vs_sub0']]
    # no file, and files that are not "a": A-Z; "a": Z-A with the Unknown row still last
    for data, rev in ((None, False), (b'0\n', False), (b'x\n', False), (b'1\n', False), (b'a\n', True), (b'a', True)):
        m = artists_machine(stock)
        if data is not None: m.fs[D + 'artists-sort'] = data
        m.call(open_, count=20000000)
        want = ['Zed', 'Miles Davis', 'the Beatles', 'Abba', '2 Pac', 'Unknown Artist'] if rev else ['2 Pac', 'Abba', 'the Beatles', 'Miles Davis', 'Zed', 'Unknown Artist']
        expect(shown(m) == want, f'artists-sort {data!r}: {want}')
        expect(letters(m) == (['Z', 'M', 'B', 'A', '#'] if rev else ['#', 'A', 'B', 'M', 'Z']) and rail_on(m), f'artists-sort {data!r}: the sections run {"Z to A, # last" if rev else "# then A to Z"}, the rail is there')
        card_texts(m); m.click('btn_more')
        expect(vis(m, 'vs_tick0')[0] == 1 and (sub(m) or [''])[-1] == ('Z–A' if rev else 'A–Z'), f'artists-sort {data!r}: Name is ticked with {"Z–A" if rev else "A–Z"} under it')
        if rev:   # a tap opens the artist shown there
            m.click('btn_more')
            m.calls = []
            artists_tap(m, 0, starts=[s for s, _ in Model(['Zed', 'Miles Davis', 'the Beatles', 'Abba', '2 Pac', 'Unknown Artist']).secs])
            expect(cover_artist(m) == 'Zed', f'Z-A: a tap on the first row opens Zed ({cover_artist(m)})')
    # a tap on the ticked Name row reverses and saves, atomically; again, back to A-Z; the scroll goes to the top and the stock query runs again
    m = artists_machine(stock); m.call(open_, count=20000000); card_texts(m)
    scroll_to(m, 100)
    m.calls = []
    m.click('btn_more'); m.click('vs_item0', count=20000000)
    calls = list(m.calls)
    expect(m.fs.get(D + 'artists-sort') == b'a\n' and ('rename', D + 'artists-sort.tmp', D + 'artists-sort') in calls, 'the Name row writes artists-sort "a", atomically')
    expect(('widget_set_prop_int', m.sv, 'yoffset', 0) in calls and ('loadLocalClassList', O['CLASS_ARTISTS']) in calls and vis(m, 'vs_card') == (0, 0) and shown(m)[0] == 'Zed', 'the list is Z-A from the top, the card is closed')
    m.calls = []
    m.click('btn_more')
    expect((sub(m) or [''])[-1] == 'Z–A', 'reopened, Z–A is under Name')
    m.click('vs_item0', count=20000000)
    expect(m.fs.get(D + 'artists-sort') == b'0\n' and shown(m)[0] == '2 Pac', 'the second tap writes "0" and the list is A-Z again')
    # the Show group and the order are independent: Album Artists keeps Z-A, the other page's file is not touched
    m = artists_machine(stock); m.fs[D + 'artists-sort'] = b'a\n'; m.call(open_, count=20000000); card_texts(m)
    pick(m, 5)
    expect(shown(m) == ['Various Artists', 'Miles Davis'], 'Album Artists keep the saved Z-A')
    expect(D + 'genres-sort' not in m.fs and D + 'composers-sort' not in m.fs, 'only artists-sort is written')
    # a save that fails: the order, the list and the tick stay
    m = artists_machine(stock); m.call(open_, count=20000000); card_texts(m)
    m.fail.add(('write', D + 'artists-sort.tmp')); m.calls = []
    m.click('btn_more'); m.click('vs_item0', count=20000000)
    reloaded = 'loadLocalClassList' in m.names()
    expect(D + 'artists-sort' not in m.fs and shown(m)[0] == '2 Pac' and not reloaded, 'a save that fails leaves the order and the list as they were')
    # Genres and Composers: stock order is A-Z (the default), Z-A mirrors it with the Unknown row last, each page its own file
    P = pod_pages
    for label, home, cls, fname, names in (('Genres', P.HOME_GENRE, 0xf006, 'genres-sort', ('Rock', 'jazz', '周', 'Unknown Genre')),
                                           ('Composers', P.HOME_COMPOSER, 0xf005, 'composers-sort', ('Mozart', 'Bach', 'The Beatles', 'Unknown Composer'))):
        kw = {'genres': names} if cls == 0xf006 else {'composers': names}
        m = artists_machine(**kw); m.call(open_, a0=home, count=20000000)
        expect(shown(m) == list(names), f'{label}: no file, the stock order')
        m = artists_machine(**kw); m.fs[D + fname] = b'a\n'; m.fs[D + 'artists-sort'] = b'0\n'; m.call(open_, a0=home, count=20000000)
        expect(shown(m) == list(names[:3][::-1]) + [names[3]], f'{label}: {fname} "a" reverses the stock order, the Unknown row stays last ({shown(m)})')
        m = artists_machine(**kw); m.fs[D + 'artists-sort'] = b'a\n'; m.call(open_, a0=home, count=20000000)
        expect(shown(m) == list(names), f'{label}: artists-sort does not touch this page')
        m = artists_machine(**kw); m.call(open_, a0=home, count=20000000); card_texts(m)
        m.click('btn_more'); m.click('vs_item0', count=20000000)
        expect(m.fs.get(D + fname) == b'a\n' and shown(m) == list(names[:3][::-1]) + [names[3]] and (D + 'artists-sort') not in m.fs, f'{label}: the Name row writes {fname} "a" only and reverses the list')
    # Z-A with a large library: the sections never exceed 27 and the other-script names come first, "#" last
    names = ['Zed', 'Abba', '周', 'Привет', '7 Seas', 'Miles', 'Unknown Artist']
    m = artists_machine(names); m.fs[D + 'artists-sort'] = b'a\n'; m.call(open_, count=20000000)
    got = shown(m)
    expect(got[-1] == 'Unknown Artist' and got.index('Zed') < got.index('Miles') < got.index('Abba') < got.index('7 Seas') and len(letters(m)) <= 27, f'Z-A mirrors the order; letters {letters(m)} ({got})')

SRC_PIC = '/mnt/mmc/.m1plus/subsonic/covers/%s-168.jpg'   # (the fake source's picture file of an artist, by name)


def src_imports():
    from unicorn.mips_const import UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2, UC_MIPS_REG_A3, UC_MIPS_REG_V0, UC_MIPS_REG_PC, UC_MIPS_REG_RA
    globals().update(UC_MIPS_REG_A0=UC_MIPS_REG_A0, UC_MIPS_REG_A1=UC_MIPS_REG_A1, UC_MIPS_REG_A2=UC_MIPS_REG_A2, UC_MIPS_REG_A3=UC_MIPS_REG_A3, UC_MIPS_REG_V0=UC_MIPS_REG_V0, UC_MIPS_REG_PC=UC_MIPS_REG_PC, UC_MIPS_REG_RA=UC_MIPS_REG_RA)


def fake_ar_source(m, names, caps=0):
    """A lib_src_t made in the machine's memory (docs/modules/subsonic.md "The seam"), its list, rec_id and gen trapped to Python: list(LS_ARTISTS) gives a fresh deque of the names
    (synthetic ids -2, -3, ...; a name None = no list), gen returns m.fake_ar_gen, and albums_open_src is trapped too (fake_ar_albums). Returns the struct's address."""
    m.fake_ar_gen, m.fake_ar_names, m.fake_ar_hook_ret = 1, list(names), 0
    m.top_main = m.window   # m1_is_top: the page is in front
    addrs = {}
    m.fake_ar_state = 0   # what src->state answers (LS_ST_*)
    m.fake_ar_pic = {}   # name -> src->cover's answer for that artist: 1 the file is there (SRC_PIC % name), 0 asked (on its way), -1 none (the default)
    for n in ('fake_ar_list', 'fake_ar_rec_id', 'fake_ar_gen', 'fake_ar_albums', 'fake_ar_state', 'fake_ar_cover'):
        addrs[n] = m.alloc(16); m.handlers[addrs[n]] = n
    src = m.alloc(0x40); m.u.mem_write(src, bytes(0x40)); name = m.alloc(16); m.u.mem_write(name, b'fake_ar\0')
    m.setword(src + 0x30, caps)   # lib_src_t.caps
    m.setword(src, name); m.setword(src + 4, addrs['fake_ar_list']); m.setword(src + 8, addrs['fake_ar_rec_id'])
    m.setword(src + 0x20, addrs['fake_ar_gen'])
    m.setword(src + 56, addrs['fake_ar_state'])   # lib_src_t.state
    for off in (0xc, 0x14, 0x18, 0x1c): m.setword(src + off, 0)
    m.setword(src + 0x10, addrs['fake_ar_cover'])
    m.handlers[PSYMS['albums_open_src']] = 'fake_ar_albums'
    m.handlers[PSYMS['search_open_src_in']] = 'fake_ar_search'
    orig = m._hook

    def hook_(u, address, size, _):
        nm = m.handlers.get(address, '')
        if not nm.startswith('fake_ar_'): return orig(u, address, size, _)
        a0, a1, a2, a3 = (u.reg_read(r) for r in (UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2, UC_MIPS_REG_A3))
        ret = 0
        if nm == 'fake_ar_cover':   # (s, rec, key, path, cap)
            who = m.read_cstr(m.word(a1 + O['REC_TITLE']))
            m.calls.append(('fake_ar_cover', who, a2))
            ret = m.fake_ar_pic.get(who, -1)
            if ret == 1: m.u.mem_write(a3, (SRC_PIC % who).encode() + b'\0')
        elif nm == 'fake_ar_list':
            m.calls.append(('fake_ar_list', a1, a2))
            if m.fake_ar_names is not None and a1 == 1 and not a2:
                recs = [artist_rec(m, n, -2 - i) for i, n in enumerate(m.fake_ar_names)]
                ret = m.new_deque(recs) if recs else 0
        elif nm == 'fake_ar_gen':
            ret = m.fake_ar_gen
        elif nm == 'fake_ar_state':
            m.calls.append(('fake_ar_state', a1, a2)); ret = m.fake_ar_state
        elif nm == 'fake_ar_search':
            m.calls.append(('fake_ar_search', a0, a1))   # (src, scope)
        elif nm == 'fake_ar_albums':
            m.calls.append(('fake_ar_albums', a0, m.read_cstr(m.word(a1 + O['REC_TITLE']))))   # (src, the artist's record)
            ret = m.fake_ar_hook_ret
        u.reg_write(UC_MIPS_REG_V0, ret & 0xffffffff)
        u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))
    m._hook = hook_
    return src


def source_tests(ctx):
    """ND-07: artists_open_src. NULL and &lib_stock are today's page; a fake source's artists are listed sorted with their sections, a tap calls albums_open_src with that source's record,
    a changed gen reads the list again, an empty list says so."""
    expect = ctx.expect
    src_imports()
    open_src, D = PSYMS['artists_open_src'], '/mnt/data/m1plus/'
    stock = ['Miles Davis', 'Nina Simone', 'Unknown Artist']
    # 1. NULL and &lib_stock: the stock query, no source call, the same rows and calls as artists_open
    ref = artists_machine(stock); ref.call(PSYMS['artists_open'], count=20000000); ref_calls = list(ref.calls); ref_rows = shown(ref)
    for a0, what in ((0, 'NULL'), (PSYMS['lib_stock'], '&lib_stock')):
        m = artists_machine(stock)
        expect(m.call(open_src, a0=a0, count=20000000) == 0, f'artists_open_src({what}) returns 0')
        opened = list(m.calls)
        expect(opened == ref_calls and shown(m) == ref_rows == stock, f'artists_open_src({what}) is artists_open(0): the same calls and rows')
        expect(('loadLocalClassList', O['CLASS_ARTISTS']) in opened and not any(c[0] == 'timer_add' and c[1] == PSYMS['ar_on_gen'] for c in opened), f'{what}: the stock query, no gen timer')
        artists_tap(m, 0, starts=[s for s, _ in Model(stock).secs])
        expect(cover_artist(m) == 'Miles Davis', f'{what}: a tap opens the artist as today')
    # 2. a fake source: its list (LS_ARTISTS, no scope) instead of the stock query, sorted by the name rules, with sections and the rail
    names = ['zeta', 'The Alpha', 'Beta', '10cc', 'Nina']
    want = ['10cc', 'The Alpha', 'Beta', 'Nina', 'zeta']
    m = artists_machine(stock); src = fake_ar_source(m, names)
    expect(m.call(open_src, a0=src, count=20000000) == 0, 'artists_open_src(fake) returns 0')
    opened = list(m.calls)
    expect(('fake_ar_list', 1, 0) in opened and not any(c[0] == 'loadLocalClassList' for c in opened), 'the list is src->list(LS_ARTISTS, NULL), not the stock query')
    expect(shown(m) == want, f'the fake source\'s artists, name order ({shown(m)})')
    mod = Model(want)
    expect([l for _, l in sorted(headers(m).items())] == [l for _, l in mod.secs] == ['#', 'A', 'B', 'N', 'Z'], 'sections # A B N Z')
    expect(m.props.get((m.rail, 'visible')) != 0 and m.props.get((m.sv, 'virtual_h')) == mod.content(), 'the rail is there and the content is as tall as the sections and rows make it')
    expect(any(c[0] == 'timer_add' and c[1] == PSYMS['ar_on_gen'] and c[2] == 500 for c in opened), 'a timer watches gen')
    expect(('widget_set_text_utf8', m.widgets['ar_title'], 'Artists') in opened, 'the large title is Artists (never Album Artists: a source has no such switch)')
    # 2b. a source's rows (docs/modules/artists.md "Source artists"): a 40 px circle at x 16 in every row, centred, the shared placeholder,
    #     the names and hairlines from x 68, the chevrons unchanged; the source is asked for each visible row's picture (none here: -1)
    ms = artists_machine(stock); srcs = fake_ar_source(ms, names); ms.load_image = 0
    ms.images['pod_ic_ar_art'] = (24, 24, bytes((0x8c, 0x8c, 0x8c, 255)) * (24 * 24))
    ms.call(open_src, a0=srcs, count=20000000)
    kicked = list(ms.calls)
    nvis = 4   # (the rows the first screen shows)
    blits, texts, styles, fills = ar_paint(ms, 0)
    ph = circles(ms, blits)
    ys = [mod.row_y(i) + (ROW - PHOTO) // 2 for i in range(nvis)]
    expect([y for y, _ in ph] == ys and len({b for _, b in ph}) == 1, f'a source\'s rows: a 40 px circle at x 16 in each, all the one placeholder bitmap ({ph})')
    p = ph[0][1]
    expect(bmp_px(ms, p, 20, 6) == 0xff333333 and bmp_px(ms, p, 0, 0) >> 24 == 0 and bmp_px(ms, p, 20, 20) & 0xffffff == 0x8c8c8c, 'the placeholder: the #333333 circle (corners clear) with the #8C8C8C glyph')
    rows = [(t, r) for (t, r), st in zip(texts, styles) if st == 'label_row_title']
    expect(rows == [(n, (NAME_X, mod.row_y(i) + TEXT_Y, TEXT_END - NAME_X, TEXT_H)) for i, n in enumerate(want[:nvis])], f'the names start at x {NAME_X}, past the circle ({rows})')
    expect([(f[1], f[3]) for f in fills if f[0] == O['LIST_HAIR']] == [(NAME_X, O['LIST_HAIR_END'] - INSET - NAME_X)] * nvis, 'the hairlines run from x 68')
    expect([b[2][0] for b in blits if tuple(b[2][2:]) == (CHEV_W, CHEV_H)] == [CHEV_X] * nvis, 'the chevrons stay at x 262')
    seen = list(kicked) + list(ms.calls)
    seen += photo_tick(ms)
    expect(not [c for c in seen if c[0] == 'widget_load_image' and str(c[1]).startswith('file://')]
           and not [c for c in seen if c[0] == 'timer_add' and c[1] == PSYMS['ls_cover_tick']]
           and sorted({c[1] for c in seen if c[0] == 'fake_ar_cover'}) == sorted(want[:nvis]), 'the visible rows asked the source for a picture, which has none: no picture file is opened, no cover poll is armed')
    ms.fake_ar_names = names + ['Aretha']; ms.fake_ar_gen = 2; ms.call(PSYMS['ar_on_gen'], count=20000000)
    blits, texts, styles, fills = ar_paint(ms, 0)
    expect(len(circles(ms, blits)) >= nvis - 1 and len({b for _, b in circles(ms, blits)}) == 1 and shown(ms)[2] == 'Aretha', 'a re-read for a moved gen: the circles are the placeholder again')
    # 3. a tap on a row: albums_open_src gets the source and the artist's record (the row's place in the source's list)
    m.calls = []
    artists_tap(m, 2, starts=[s for s, _ in mod.secs])
    hk = [c for c in m.calls if c[0] == 'fake_ar_albums']
    expect(hk and hk[0][1] == src and hk[0][2] == 'Beta', f'a tap on row 2 calls albums_open_src with the source and Beta ({hk})')
    expect(not any(c[0] in ('loadAlbumList', 'window_open') for c in m.calls), 'no stock album query or window of its own')
    # 4. gen: unchanged, the timer does nothing; moved, the list is read again (new rows, same scroll top)
    m.calls = []; m.call(PSYMS['ar_on_gen'], count=20000000)
    expect(not any(c[0] == 'fake_ar_list' for c in m.calls), 'gen unchanged: no re-read')
    m.fake_ar_names = names + ['Aretha']; m.fake_ar_gen = 2; m.calls = []
    m.call(PSYMS['ar_on_gen'], count=20000000)
    expect(('fake_ar_list', 1, 0) in m.calls and shown(m) == ['10cc', 'The Alpha', 'Aretha', 'Beta', 'Nina', 'zeta'], f'gen moved: the list is read again ({shown(m)})')
    # 5. Z-A from the saved file; the card has the Name row alone
    m = artists_machine(stock); src = fake_ar_source(m, names); m.fs[D + 'artists-sort'] = b'a\n'
    m.call(open_src, a0=src, count=20000000)
    expect(shown(m) == want[::-1], f'artists-sort a: Z-A ({shown(m)})')
    # 6. an empty list (the source has none): READY says so ("No artists"), the large title stays, the rail is hidden, no spinner
    m = artists_machine(stock); src = fake_ar_source(m, [])
    expect(m.call(open_src, a0=src, count=20000000) == 0 and vis(m, 'label_status') == (1, 1) and ('widget_set_tr_text', m.widgets['label_status'], 'No artists') in m.calls,
           'an empty source: the empty line is shown ("No artists", not the stock local-library hint)')
    expect(('fake_ar_state', 1, 0) in m.calls and vis(m, 'ar_spin')[0] == 0 and vis(m, 'artists_listview')[0] == 1, 'it asked src->state(LS_ARTISTS, NULL); no spinner; the content view (the large title) stays')
    # 6b. loading: the one spinner, no status line, no rows; the rows arrive: the spinner goes. Failed / offline: the reason.
    m = artists_machine(stock); src = fake_ar_source(m, []); m.fake_ar_state = 1
    m.call(open_src, a0=src, count=20000000)
    expect(vis(m, 'ar_spin')[0] == 1 and vis(m, 'label_status')[0] == 0 and ('timer_add', PSYMS['ls_spin_tick'], 250) in m.calls and vis(m, 'artists_listview')[0] == 1 and vis(m, 'sg_rail')[0] == 0,
           'loading: one spinner on its timer, no status line, the title block shows, no rail')
    room = lambda h: 102 + (450 - 102 - h) // 2   # the room under the navbar (50) and the large title (SG_TITLE_H 52) the source's page keeps: patch/libsrc.c ls_room
    expect(('widget_move', m.widgets['ar_spin'], 153, room(14)) in m.calls and ('widget_move', m.widgets['label_status'], 10, room(30)) in m.calls,
           'the spinner and the status line are centred in the room under the large title')
    m.fake_ar_names, m.fake_ar_state, m.fake_ar_gen = names, 0, 2
    m.call(PSYMS['ar_on_gen'], count=20000000)
    expect(vis(m, 'ar_spin')[0] == 0 and vis(m, 'label_status')[0] == 0 and shown(m) == want, f'the artists arrive: the spinner goes, the rows show ({shown(m)})')
    for st, text in ((2, "Can't connect to the server"), (3, 'Connect to Wi-Fi first')):
        m = artists_machine(stock); src = fake_ar_source(m, []); m.fake_ar_state = st
        m.call(open_src, a0=src, count=20000000)
        expect(vis(m, 'ar_spin')[0] == 0 and vis(m, 'label_status')[0] == 1 and ('widget_set_tr_text', m.widgets['label_status'], text) in m.calls, f'state {st}: {text!r}, no spinner')
    # 6c. a source's list that has rows is not asked for its state (cached rows show at once, even while a refresh runs)
    m = artists_machine(stock); src = fake_ar_source(m, names); m.fake_ar_state = 1
    m.call(open_src, a0=src, count=20000000)
    expect(not any(c[0] == 'fake_ar_state' for c in m.calls) and vis(m, 'ar_spin')[0] == 0 and shown(m) == want, 'cached rows: shown, no spinner, state not asked')
    # 6e. the gen guards: a moved gen is not read while the page is buried, the list moves, a finger is down or the card is open (it is looked at again next tick); a moved gen with the same rows keeps the tiles
    #     (no grid drop, no re-read of the layout), and a gen that moved with other rows reads them
    m = artists_machine(stock); src = fake_ar_source(m, names)
    m.call(open_src, a0=src, count=20000000)
    m.fake_ar_names = names + ['Aretha']; m.fake_ar_gen = 2
    def tick(why, reads):
        m.calls = []
        r = m.call(PSYMS['ar_on_gen'], a0=0x5a5a5a50, count=20000000)
        got = sum(1 for c in m.calls if c[0] == 'fake_ar_list')
        expect(r == 8 and got == reads, f'{why}: {"read" if reads else "not read"}, the timer repeats ({got}, {r})')
    m.top_main = 0; tick('buried', 0); m.top_main = m.window
    m.u.mem_write(m.sv + O['SC_PRESSED'], b'\x01'); m.u.mem_write(m.sv + O['SC_DRAGGED'], b'\x01'); tick('the list moving', 0)
    m.u.mem_write(m.sv + O['SC_PRESSED'], b'\x00'); m.u.mem_write(m.sv + O['SC_DRAGGED'], b'\x00')
    m.touch('down', 100, 80 + artists_row_y(1, [s for s, _ in Model(sorted(names, key=str.lower)).secs]), 1000, fn='ar_on_down', count=30000000); tick('a finger down', 0)
    m.touch('up', 100, 20, 1080, fn='ar_on_abort', count=30000000)
    tick('in front and still', 1)
    expect(shown(m)[2] == 'Aretha', f'the list read once the guards were off ({shown(m)})')
    m.fake_ar_gen = 3; m.calls = []
    m.call(PSYMS['ar_on_gen'], a0=0, count=20000000)
    names_ = [c[0] for c in m.calls]
    expect(any(c[0] == 'fake_ar_list' for c in m.calls) and 'bitmap_destroy' not in names_ and 'widget_resize' not in names_ and shown(m)[2] == 'Aretha',
           f'a gen that moved with the same rows: the list is read, the tiles and layout stay ({sorted(set(names_))})')
    m.calls = []; m.call(PSYMS['ar_on_gen'], a0=0, count=20000000)
    expect(not any(c[0] == 'fake_ar_list' for c in m.calls), 'the unchanged list took the new gen: no more reads')
    # 6d. a re-read for a moved gen keeps the scroll offset: the list is not first put back to the top
    many = [f'Artist {chr(65 + i % 26)}{i:03d}' for i in range(80)]
    m = artists_machine(stock); src = fake_ar_source(m, many)
    m.call(open_src, a0=src, count=20000000)
    m.setword(m.sv + SC_YOFF, 300)
    m.fake_ar_names = many + ['Zz extra']; m.fake_ar_gen = 2; m.calls = []
    m.call(PSYMS['ar_on_gen'], count=20000000)
    expect(('widget_set_prop_int', m.sv, 'yoffset', 0) not in m.calls and ('widget_set_prop_int', m.sv, 'yoffset', 300) in m.calls, 'a gen move keeps the scroll offset (no reset to the top)')
    # a source with the Search control (lib_nd): the card has Search Artists, which opens the source's search scoped to artists; without it the card has the Name row alone
    m = artists_machine(stock); src = fake_ar_source(m, names)
    m.call(open_src, a0=src, count=20000000); card_texts(m); m.click('btn_more')
    expect([vis(m, f'vs_item{i}') for i in (0, 4, 5, 6)] == [(1, 1), (0, 0), (0, 0), (0, 0)], 'a source without LS_CAP_SEARCH: the card has the Name row alone')
    m = artists_machine(stock); src = fake_ar_source(m, names, caps=2)
    m.call(open_src, a0=src, count=20000000); card_texts(m); m.click('btn_more')
    expect([vis(m, f'vs_item{i}') for i in (0, 4, 5, 6)] == [(1, 1), (0, 0), (0, 0), (1, 1)], 'a source with LS_CAP_SEARCH: Search Artists and Name, no Show group')
    m.calls = []
    m.click('vs_item6', count=40000000)
    expect(('fake_ar_search', src, 1) in m.calls and not any(c[0] == 'window_open' and c[1] == 'm1plus_search' for c in m.calls), f'Search Artists opens search_open_src_in(source, SEARCH_ARTISTS) ({[c for c in m.calls if c[0] == "fake_ar_search"]})')
    # a source page destroyed: the timer is removed
    m.calls = []; m.call(PSYMS['ar_on_destroy'], count=2000000)
    expect(any(c[0] == 'timer_remove' for c in m.calls), 'closing removes the gen timer')


def scoped_nextalbum_tests(ctx):
    """Continue with Next Album, phase 1 (patch/nextalbum.c): an album tapped on an artist's page notes that artist's albums in the order shown, the scope and a copy of the artist row;
    the All Songs row is not in it."""
    expect = ctx.expect
    NA = sibling('nextalbum')
    ROWH = O['LIST_ROW_H']
    FILE = NA.FILE

    def block(m): return O['AL_HEAD_END'] - O['PH_SHIFT']   # the header and pills block above the list rows (the artist's header without a circle; the list view: the first row directly under it)

    def tap(m, x, y):
        sv_y = SCREEN_Y0 + block(m)
        m.touch('down', x, sv_y + y, 1000, fn='al_on_down'); calls = list(m.calls)
        m.touch('up', x, sv_y + y, 1080, fn='al_on_up', count=40000000); m.calls = calls + m.calls

    def opened(extra=None, composers=(), home=0, i=0):
        m = NA.snap(flat(artists_machine(composers=composers, albums_page=True)))
        m.fs['/mnt/data/m1plus/albums-view'] = b'0\n'
        if extra: m.fs.update(extra)
        m.call(PSYMS['artists_open'], a0=home, count=20000000)
        m.calls = []
        m.call(PSYMS['ar_open'], a0=i, count=40000000)
        return m

    def keys_of(m, artist): return [album_key(m.read_cstr(m.word(r + O['REC_ARTIST'])), m.read_cstr(m.word(r + O['REC_ALBUM']))) for r in m.artist_albums[artist]]

    m = opened({FILE: b'1\n'})
    tap(m, 100, ROWH + 10)
    n = m.noted
    expect(n and n['keys'] == keys_of(m, 'Miles Davis') and n['scope'] == O['CLASS_ARTISTS'] and n['artist'] and len(n['artist_rows']) == 1
           and m.read_cstr(m.word(n['artist_rows'][0] + O['REC_TITLE'])) == 'Miles Davis',
           'an artist\'s page: the three albums in the stock order (the All Songs row is not one), the artist scope and a copy of the artist row')
    expect(NA.state(m)['pending'] is None, 'the note is dropped when cc_open_album returns')
    tap(m, 100, 3 * ROWH + 10)   # the All Songs row: our Songs page, no album
    m2 = opened({FILE: b'1\n'})
    m2.noted = None
    tap(m2, 100, 3 * ROWH + 10)
    expect(m2.noted is None, 'the All Songs row opens the Songs page: nothing is noted')
    # the sorted view: Title on the scoped page is the stock order; reversed it is the reverse of the albums, the card still left out
    ms = opened({FILE: b'1\n', '/mnt/data/m1plus/albums-sort': b'a\n'})
    tap(ms, 100, 10)
    expect(ms.noted and ms.noted['keys'] == keys_of(ms, 'Miles Davis')[::-1], f'Z-A on the artist\'s page: the reversed order ({ms.noted and [hex(k) for k in ms.noted["keys"]]})')
    # setting off: nothing noted
    mo = opened()
    tap(mo, 100, ROWH + 10)
    expect(mo.noted is None, 'setting off: nothing is noted')


def source_photo_tests(ctx):
    """A source's Artists rows carry the server's picture (docs/modules/artists.md "Source artists", docs/modules/subsonic.md): src->cover on the artist's record answers 1 (the file: decoded into the 40 px circle by the
    page's loader, a portrait cut from its top third), 0 (asked: the placeholder with the 14 px cover spinner, the shared cover poll asks again) or -1 (none: the placeholder alone, remembered)."""
    expect = ctx.expect
    src_imports()
    open_src = PSYMS['artists_open_src']
    names = ['Abba', 'Beta', 'Cher', 'Dido']
    m = artists_machine(['Miles Davis'])
    src = fake_ar_source(m, names)
    m.load_image = 0
    m.images['pod_ic_ar_art'] = (24, 24, bytes((0x8c, 0x8c, 0x8c, 255)) * (24 * 24))
    for i in range(8): m.images[f'wf_spin{i}'] = (14, 14, bytes((0x55, 0x55, 0x55, 255)) * 196)
    red = bytes((200, 30, 30, 255)) * (168 * 168)
    # Dido's file is a portrait 84 x 140: blue, with rows 18..27 yellow (the top third of the extra 56 rows starts at 18; a centred cut starts at 28)
    port = b''.join(bytes((250, 250, 30, 255)) * 84 if 18 <= y < 28 else bytes((30, 30, 220, 255)) * 84 for y in range(140))
    m.images['file://' + SRC_PIC % 'Abba'] = (168, 168, red)
    m.images['file://' + SRC_PIC % 'Dido'] = (84, 140, port)
    m.fake_ar_pic = {'Abba': 1, 'Beta': 0, 'Cher': -1, 'Dido': 1}
    m.call(open_src, a0=src, count=20000000)
    opened = list(m.calls)
    mod = Model(names)
    ys = [mod.row_y(i) + (ROW - PHOTO) // 2 for i in range(len(names))]
    touched = lambda calls: [c for c in calls if c[0] == 'widget_load_image' and str(c[1]).startswith('file://')]
    blits, _, _, _ = ar_paint(m, 0)
    ph = circles(m, blits)
    expect([y for y, _ in ph] == ys and len({b for _, b in ph}) == 1 and not touched(m.calls) and not touched(opened), 'before the loader: the placeholder in every circle, paint and open decode nothing')
    seen = photo_tick(m)
    asked = [c[1] for c in seen if c[0] == 'fake_ar_cover']
    expect(sorted(asked) == sorted(names) and all(c[2] == 0 for c in seen if c[0] == 'fake_ar_cover'), f'the loader asked the source once for each row\'s picture, key 0 ({asked})')
    expect(sorted(c[1] for c in touched(seen)) == sorted('file://' + SRC_PIC % n for n in ('Abba', 'Dido')), f'only the two files that are there are decoded ({[c[1] for c in touched(seen)]})')
    blits, _, _, _ = ar_paint(m, 0)
    got = dict(circles(m, blits))
    ph0 = ph[0][1]
    expect([y for y in ys if got[y] != ph0] == [ys[0], ys[3]] and got[ys[1]] == ph0 and got[ys[2]] == ph0, 'Abba and Dido have their picture in the circle; Beta (on its way) and Cher (none) keep the one placeholder')
    v = bmp_px(m, got[ys[0]], 20, 20)
    expect(v >> 24 == 255 and abs((v & 255) - 200) <= 3 and bmp_px(m, got[ys[0]], 0, 0) >> 24 == 0 and bmp_px(m, got[ys[0]], 20, 0) >> 24 > 200, 'Abba: the red picture, cut to the circle (corners clear)')
    top, mid = bmp_px(m, got[ys[3]], 20, 2), bmp_px(m, got[ys[3]], 20, 20)
    expect((top & 255) > 220 and (top >> 8 & 255) > 220 and (top >> 16 & 255) < 60 and (mid >> 16 & 255) > 200 and (mid & 255) < 60,
           f'Dido\'s portrait file is cut from its top third (yellow at the top of the circle, blue under it), ({top:#x}, {mid:#x})')
    spin = [b for b in blits if tuple(b[2][2:]) == (14, 14) and m.bitmaps[b[0]][1:] == (14, 14)]
    expect(len(spin) == 1 and tuple(spin[0][2][:2]) == (PHOTO_X + (PHOTO - 14) // 2, ys[1] + (PHOTO - 14) // 2), f'one spinner, centred on Beta\'s placeholder circle: the picture on its way ({[b[2] for b in spin]})')
    expect(('timer_add', PSYMS['ls_cover_tick'], 250) in seen, 'the pending picture armed the shared 250 ms cover poll')
    # the poll: a tick asks the pending rows again (Beta only: Cher's "none" is remembered); still on its way: the spinner turns, the poll goes on
    m.calls = []
    r = m.call(PSYMS['ls_cover_tick'], a0=0x5a5a5a50, count=40000000)
    seen = photo_tick(m)
    expect(r == 8 and [c[1] for c in seen if c[0] == 'fake_ar_cover'] == ['Beta'], f'a tick: the pending row is asked again, none of the others ({[c[1] for c in seen if c[0] == "fake_ar_cover"]})')
    blits, _, _, _ = ar_paint(m, 0)
    expect(len([b for b in blits if m.bitmaps[b[0]][1:] == (14, 14)]) == 1, 'still on its way: the spinner stays')
    # the picture arrives: the next tick finds it and decodes it into the circle; the spinner goes
    m.fake_ar_pic['Beta'] = 1
    m.images['file://' + SRC_PIC % 'Beta'] = (168, 112, bytes((30, 200, 30, 255)) * (168 * 112))   # (a landscape file: the centred square)
    m.calls = []
    m.call(PSYMS['ls_cover_tick'], count=40000000)
    seen = photo_tick(m)
    blits, _, _, _ = ar_paint(m, 0)
    got = dict(circles(m, blits))
    v = bmp_px(m, got[ys[1]], 20, 20)
    expect(got[ys[1]] != ph0 and (v >> 8 & 255) > 180 and not [b for b in blits if m.bitmaps[b[0]][1:] == (14, 14)], 'Beta\'s picture arrived while the page was up: it is in the circle, no spinner')
    rets = [m.call(PSYMS['ls_cover_tick'], count=40000000) for _ in range(4)]
    expect(rets[-1] != 8, f'nothing on its way: the poll ends after two quiet ticks ({rets})')
    # a row that scrolls away and back: Abba's picture is decoded again from its file (a stat, a decode), Cher is not asked again
    m2 = artists_machine(['Miles Davis'])
    many = [f'A{i:02d}' for i in range(1, 41)]
    src2 = fake_ar_source(m2, many)
    m2.load_image = 0
    m2.images['pod_ic_ar_art'] = (24, 24, bytes((0x8c, 0x8c, 0x8c, 255)) * (24 * 24))
    m2.images['file://' + SRC_PIC % 'A03'] = (168, 168, red)
    m2.fake_ar_pic = {'A03': 1}
    m2.call(open_src, a0=src2, count=20000000)
    log = []
    log += photo_tick(m2)
    scroll_to(m2, 1200); log += photo_tick(m2)
    scroll_to(m2, 0); log += photo_tick(m2)
    cnt = lambda who: sum(1 for c in log if c[:2] == ('fake_ar_cover', who))
    expect(cnt('A03') == 2 and cnt('A02') == 1, f'scrolled away and back: a row with a picture is asked again for its file, a row the source has none for is not (A03 {cnt("A03")}, A02 {cnt("A02")})')
    expect(len([c for c in log if c[0] == 'widget_load_image' and c[1] == 'file://' + SRC_PIC % 'A03']) == 2, 'and its picture decoded again')
    # a picture that does not decode is "none"; a moving list decodes nothing
    m3 = artists_machine(['Miles Davis'])
    src3 = fake_ar_source(m3, names)
    m3.load_image = 0
    m3.images['pod_ic_ar_art'] = (24, 24, bytes((0x8c, 0x8c, 0x8c, 255)) * (24 * 24))
    m3.fake_ar_pic = {'Abba': 1}
    m3.images['file://' + SRC_PIC % 'Abba'] = (168, 168, red)
    m3.call(open_src, a0=src3, count=20000000)
    m3.u.mem_write(m3.sv + O['SC_PRESSED'], b'\x01'); m3.u.mem_write(m3.sv + O['SC_DRAGGED'], b'\x01')
    m3.calls = []
    m3.call(PSYMS['ar_on_photo'], a0=0, count=40000000)
    expect(not touched(m3.calls) and not [c for c in m3.calls if c[0] == 'fake_ar_cover'] and any(c[0] == 'timer_add' for c in m3.calls), 'while the list moves nothing is asked or decoded: the timer polls')
    m3.u.mem_write(m3.sv + O['SC_PRESSED'], b'\x00'); m3.u.mem_write(m3.sv + O['SC_DRAGGED'], b'\x00')
    del m3.images['file://' + SRC_PIC % 'Abba']
    m3.load_image = 1   # (the stock loader fails)
    seen = photo_tick(m3)
    blits, _, _, _ = ar_paint(m3, 0)
    expect(len({b for _, b in circles(m3, blits)}) == 1 and len(touched(seen)) >= 1, 'a file that does not decode leaves the placeholder')
    # closing the page ends the poll's use of it
    m.calls = []
    m.call(PSYMS['ar_on_destroy'], count=4000000)
    expect(not any(c[0] == 'timer_add' for c in m.calls), 'closing the page arms nothing')


def photo_tick(m, limit=60):
    """The photo loader's timer fires until it does not re-arm itself; the calls of all the ticks."""
    seen = []
    for _ in range(limit):
        m.calls = []
        m.call(PSYMS['ar_on_photo'], a0=0, count=40000000)
        seen += m.calls
        if not any(c[0] == 'timer_add' and c[1] == PSYMS['ar_on_photo'] for c in m.calls): return seen
    raise AssertionError('the photo loader never finished')


def circles(m, blits):
    """The row circles of a frame: [(dst y, bitmap handle)] of the 40 px blits at x 16."""
    return sorted((b[2][1], b[0]) for b in blits if b[2][0] == PHOTO_X and b[2][2] == PHOTO)


def bmp_px(m, bmp, x, y):
    data, w, h = m.bitmaps[bmp]
    return struct.unpack('<I', m.u.mem_read(data + (y * w + x) * 4, 4))[0]


def al_paint(m, off=0):
    """One EVT_AFTER_PAINT of the Albums page's content view at scroll offset off: the frame's blits."""
    m.canvas = m.alloc(0x80); m.oy_canvas = m.canvas
    ev = m.paint_event()
    m.setword(m.canvas + O['CANVAS_OY'], SCREEN_Y0 & 0xffffffff)
    m.setword(m.sv + SC_YOFF, off)
    m.blits.clear(); m.texts.clear()
    m.call(PSYMS['al_on_paint'], a0=0, a1=ev, count=400000000)
    return list(m.blits)


def al_settle(m, limit=30):
    """The Albums page's loader timer fires until it stops re-arming (the header first, then the covers)."""
    for _ in range(limit):
        m.calls = []
        m.call(PSYMS['al_on_load'], count=40000000)
        if not any(c[0] == 'timer_add' and c[1] == PSYMS['al_on_load'] for c in m.calls): return
    raise AssertionError('the Albums loader never finished')


def head_machine(view=b'0\n', drop=(), home=0):
    """The artist-scoped Albums page of Miles Davis (the library's: the header without a circle)."""
    m = flat(artists_machine(albums_page=True))
    for w in drop: del m.widgets[w]
    m.load_image = 0
    m.fs['/mnt/data/m1plus/albums-view'] = view
    m.images['pod_ic_ar_art'] = (24, 24, bytes((0x8c, 0x8c, 0x8c, 255)) * (24 * 24))
    for n, t in (('btn_play', 'Play'), ('btn_shuffle', 'Shuffle')): m.wtext[m.widgets[n]] = t
    m.call(PSYMS['artists_open'], a0=home, count=20000000)
    m.calls = []
    m.call(PSYMS['ar_open'], a0=0, count=40000000)
    m.open_calls = list(m.calls)
    return m


def scoped_head_tests(ctx):
    """The artist page's header (docs/modules/albums.md "Scoped to an artist"): the name (22 px white, centred, al_name) and the pills under it, PH_SHIFT higher than a source artist's header with
    its circle (same gaps and x); every offset of the page (rows, hit tests, loader, collapse) starts the header's height further down; no circle, no placeholder; a composer's page has the same
    header; an asset without al_name and the library's page keep the large title."""
    import awtk_ui
    expect = ctx.expect
    END, RGAP, ROWH, SH = O['AL_HEAD_END'], O['GRID_ROW_GAP'], O['LIST_ROW_H'], O['PH_SHIFT']
    PITCH = O['GRID_COVER'] + O['GRID_TITLE_GAP'] + O['GRID_TITLE_H'] + O['GRID_TITLE_LINE'] + O['GRID_SUB_H'] + RGAP
    CY, CD = O['AL_PHOTO_Y'], O['AL_PHOTO_D']
    NX, NY, NH = O['PH_NAME_X'], O['AL_NAME_Y'], O['PH_NAME_H']
    PY, PX1, PX2 = O['AL_HEAD_PILL_Y'], O['AL_PLAY_X'], O['AL_SHUFFLE_X']
    expect((O['PH_NAME_X'], O['PH_NAME_W'], O['AL_NAME_Y'], O['PH_NAME_H']) == (17, 286, 110, 22) and PY == NY + NH + 16 and END == PY + O['SG_PILL_H'] == 188,
           'the name is 22 px high in the album page\'s 286 px; the pills are 16 px under the name\'s box')
    expect(SH == CY + CD == 96 and NY - SH == 14 and PY - SH == O['SG_PILL_Y'] == 52 and END - SH == O['AL_PILLS_END'] == 92 and O['AL_HEAD_COLLAPSE'] - SH == 36,
           'without the circle\'s room (8 + 88 px): name y 14, pills y 52, block end 92, collapse 36')
    tree = awtk_ui.parse(open(os.path.join(WORK, 'rootfs', 'release/assets/default/raw/ui/m1plus_albums.bin'), 'rb').read())
    nm = tree.find('al_name')
    expect(nm is not None and nm in tree.find('view_grid').children and (nm.x, nm.y, nm.w, nm.h) == (17, 110, 286, 22) and nm.get('visible') == 'false' and nm.get('sensitive') == 'false'
           and nm.get('style:normal:font_size') == '22' and nm.get('style:normal:text_color') == '#FFFFFF' and nm.get('style:normal:text_align_h') == 'center',
           'the asset has al_name in the content view: 22 px white, centred, in the album page\'s title box, hidden and insensitive')
    expect(mod_icons.ARTIST_ART == ('pod_ic_ar_art', 'mic-vocal') and mod_icons.COVER_FRAC == 0.52 and os.path.exists(os.path.join(WORK, 'rootfs', 'release/assets/default/raw/images/xx/pod_ic_ar_art.png')),
           'the person placeholder\'s glyph is the Lucide mic-vocal asset pod_ic_ar_art (the no-cover tile rule: 0.52 of the circle)')
    moves = lambda m, n: [c[2:] for c in m.open_calls if c[0] == 'widget_move' and c[1] == m.widgets[n]]
    for mode, view in (('list', b'0\n'), ('grid', b'1\n')):
        m = head_machine(view)
        w = lambda n: (m.props.get((m.widgets[n], 'visible'), 1), m.props.get((m.widgets[n], 'sensitive'), 1))
        expect(('widget_set_text_utf8', m.widgets['al_name'], 'Miles Davis') in m.open_calls and w('al_name') == (1, 1) and w('al_title') == (0, 0),
               f'{mode}: the name is on al_name, shown; the large title is hidden and insensitive')
        expect(('widget_set_text_utf8', m.widgets['label_title'], 'Miles Davis') in m.open_calls and m.props.get((m.widgets['label_title'], 'visible'), 0) != 1, f'{mode}: the navbar\'s small title is the name, hidden at rest')
        pn, pp, ps = moves(m, 'al_name'), moves(m, 'btn_play'), moves(m, 'btn_shuffle')
        expect(pn == [(NX, NY - SH)] and pp == [(PX1, PY - SH)] and ps == [(PX2, PY - SH)], f'{mode}: the name and the pills at y {NY - SH} / {PY - SH} ({pn}, {pp}, {ps})')
        h = [c[3] for c in m.open_calls if c[0] == 'widget_resize' and c[1] == m.view][-1]
        expect(h == END - SH + (RGAP + 4 * ROWH if mode == 'list' else RGAP + 2 * PITCH), f'{mode}: the content is the header block (92) and the albums ({h})')
        al_settle(m)
        expect(not [b for b in al_paint(m) if b[2][2] == CD] and not [c for c in m.calls if c[0] == 'widget_load_image' and c[1] == 'pod_ic_ar_art'], f'{mode}: no circle, no placeholder')
        opened = lambda calls: [c for c in calls if c[:2] == ('navigator_to_with_context', 'albuminfo_page')]
        def tap(y, x=30):
            m.calls = []
            m.touch('down', x, SCREEN_Y0 + y, 1000, fn='al_on_down'); m.touch('up', x, SCREEN_Y0 + y, 1080, fn='al_on_up', count=40000000)
            return opened(m.calls)
        m.setword(m.sv + SC_YOFF, 0)
        first = END - SH + RGAP
        expect(not tap(30) and not tap(first - 3) and tap(first + 5), f'{mode}: the name and the pills block open nothing; the first row/cell starts at {first}')
        small = m.widgets['label_title']
        m.setword(m.sv + SC_YOFF, O['AL_HEAD_COLLAPSE'] - SH - 1); m.call(PSYMS['al_on_scroll'], count=4000000)
        a = m.props.get((small, 'visible'), 0)
        m.setword(m.sv + SC_YOFF, O['AL_HEAD_COLLAPSE'] - SH); m.call(PSYMS['al_on_scroll'], count=4000000)
        expect(a == 0 and m.props.get((small, 'visible')) == 1, f'{mode}: the navbar\'s title shows at 36 (the name\'s box has scrolled away)')

    # an asset without al_name and the library's page keep the large title and the old block; a composer's page has the artist header
    m = head_machine(drop=('al_name',))
    expect(m.props.get((m.widgets['al_title'], 'visible'), 1) != 0 and [c[3] for c in m.open_calls if c[0] == 'widget_resize' and c[1] == m.view][-1] == O['AL_PILLS_END'] + RGAP + 4 * ROWH
           and not [c for c in m.open_calls if c[0] == 'widget_move' and c[1] == m.widgets['btn_play']], 'a page without al_name: the large title and the pills at 52, as before')
    m = artists_machine(composers=('Mozart', 'Bach', 'Unknown Composer'), albums_page=True)
    m.fs['/mnt/data/m1plus/albums-view'] = b'0\n'; m.load_image = 0
    m.call(PSYMS['artists_open'], a0=pod_pages.HOME_COMPOSER, count=20000000); m.calls = []
    m.call(PSYMS['ar_open'], a0=1, count=40000000)
    expect(m.props.get((m.widgets['al_name'], 'visible')) == 1 and m.props.get((m.widgets['al_title'], 'visible'), 1) == 0 and ('widget_set_text_utf8', m.widgets['al_name'], 'Bach') in m.calls
           and [c[3] for c in m.calls if c[0] == 'widget_resize' and c[1] == m.view][-1] == O['AL_HEAD_END'] - O['PH_SHIFT'] + RGAP + 3 * ROWH, 'a composer\'s page: the artist header (centred name, pills)')
    al_settle(m)
    expect(not [b for b in al_paint(m) if b[2][2] == CD], 'and no circle')
    m = artists_machine(albums_page=True); m.fs['/mnt/data/m1plus/albums-view'] = b'0\n'; m.call(PSYMS['albums_open'], count=20000000)
    expect(m.props.get((m.widgets['al_name'], 'visible'), 0) != 1 and ('widget_set_text_utf8', m.widgets['al_title'], 'Albums') in m.calls, 'the library Albums page: unchanged')


def reread_tests(ctx):
    """Back on a page after songs were deleted above it, the local list is read again (docs/modules/artists.md, albums.md "Returning to the page"): an artist with no songs left is gone from
    the Artists page and an album with none from the artist's page, and a row opens the one it shows."""
    expect = ctx.expect
    open_ = PSYMS['artists_open']
    def names(m):
        blits, texts, styles, fills = ar_paint(m, 0)
        return [t[0] for t, sty in zip(texts, styles) if sty == 'label_row_title']
    m = artists_machine(); m.call(open_, a0=0, count=20000000)
    expect(names(m) == ['Miles Davis', 'Nina Simone', 'Unknown Artist'], f'three artists at open ({names(m)})')
    m.calls = []
    fired(m, 'ar_on_fg')
    fg = list(m.calls)   # (names() paints: the calls of the foreground event are kept first)
    expect(not [c for c in fg if c[0] in ('deque_assign', 'lib_deque_swap')] and names(m) == ['Miles Davis', 'Nina Simone', 'Unknown Artist'], 'the same list at foreground is not taken or copied again')
    expect(('deque_clear', m.word(pod.DATA['PDEQ_SHOWLIST'][0])) in fg and m.deques[m.word(pod.DATA['PDEQ_SHOWLIST'][0])] == [], 'and the list read for the comparison is freed')
    mf = artists_machine(); mf.swap_fail = True; mf.call(open_, a0=0, count=20000000); op = list(mf.calls)
    expect(names(mf) == ['Miles Davis', 'Nina Simone', 'Unknown Artist'] and [c[0] for c in op if c[0] in ('lib_deque_swap', 'deque_assign')] == ['lib_deque_swap', 'deque_assign']
           and len(mf.deques[mf.word(pod.DATA['PDEQ_SHOWLIST'][0])]) == 3, 'an exchange that is refused: the list is copied as before and the page shows the same rows')
    m.class_lists[O['CLASS_ARTISTS']] = m.class_lists[O['CLASS_ARTISTS']][:1] + m.class_lists[O['CLASS_ARTISTS']][2:]   # Nina Simone's songs were all removed
    fired(m, 'ar_on_fg')
    expect(names(m) == ['Miles Davis', 'Unknown Artist'], f'an artist with no songs left is gone at foreground ({names(m)})')
    m.calls = []
    m.touch('down', 100, SCREEN_Y0 + HDR + TOP + ROW + 10, 1000, fn='ar_on_down'); m.touch('up', 100, SCREEN_Y0 + HDR + TOP + ROW + 10, 1080, fn='ar_on_up', count=20000000)
    expect(not [c for c in m.calls if c[0] == 'loadAlbumList' and c[3] == 'Nina Simone'], 'no row opens the removed artist')
    # the artist's own Albums page: Jazz Hits is gone from the artist's list
    m = flat(artists_machine(albums_page=True)); m.fs['/mnt/data/m1plus/albums-view'] = b'0\n'; m.call(open_, a0=0, count=20000000); m.calls = []
    m.call(PSYMS['ar_open'], a0=0, count=40000000)
    def al_names(m):
        al_paint(m, 0)
        return [t[0] for t, sty in zip(m.texts, m.text_styles) if sty == 'label_row_title']
    before = al_names(m)
    expect(before[:3] == ['Bitches Brew', 'Jazz Hits', 'Kind of Blue'], f'the artist\'s three albums at open ({before})')
    rows = m.artist_albums['Miles Davis']
    m.artist_albums['Miles Davis'] = rows[:1] + rows[2:]
    fired(m, 'al_on_fg')
    after = al_names(m)
    expect(after[:2] == ['Bitches Brew', 'Kind of Blue'] and 'Jazz Hits' not in after, f'the album with no songs left is gone from the artist\'s page at foreground ({after})')

    # a compilation's library representative was deleted: the albums, order and years are the same but the cover key is another, so the tile is made again and loads the new file
    m = flat(artists_machine(albums_page=True)); m.fs['/mnt/data/m1plus/albums-view'] = b'0\n'; m.call(open_, a0=0, count=20000000); m.calls = []
    m.call(PSYMS['ar_open'], a0=0, count=40000000)
    def loaded(m):
        got = []
        for _ in range(12):
            m.calls = []; m.call(PSYMS['al_on_load'], count=40000000)
            got += [c[1] for c in m.calls if c[0] == 'widget_load_image' and c[1].startswith('file://')]
            if not any(c[0] == 'timer_add' and c[1] == PSYMS['al_on_load'] for c in m.calls): break
        return got
    loaded(m)
    lib = m.class_lists[O['CLASS_ALBUMS']]
    other = art_file(fnv(fnv(O['FNV_SEED'], 'Other Artist'), 'Jazz Hits'))
    m.present.add(other); m.files[other] = 4096
    m.class_lists[O['CLASS_ALBUMS']] = lib[:1] + [m.record(album='Jazz Hits', artist='Other Artist', path='/mnt/mmc/o/1.flac', rid=900)] + lib[2:]
    fired(m, 'al_on_fg')
    expect('file://' + other in loaded(m), 'the same albums with a new cover key (the compilation\'s representative changed): the tile loads the new cover')


SPLIT_FILE, SPLIT_EXC = '/mnt/data/m1plus/library-artist-split', '/mnt/mmc/artist-exceptions.txt'
DB_FILE = '/mnt/data/database.db'   # the library database: its state (size, mtime) keeps the split's answers (patch/artsplit.c as_state)


def stat_as(m, path, mtime, size=None):
    """__xstat answers path with this mtime (the machine's own dict: the class default is shared)."""
    m.db = dict(m.db); m.db[path] = [mtime, 0, len(m.fs.get(path, b'')) if size is None else size]
SPLIT_SONGS = [   # (artist field, album, title)
    ('Miles Davis feat. John Coltrane', 'Kind of Blue', 'So What'),
    ('Miles Davis', 'Bitches Brew', 'Pharaoh'),
    ('john coltrane', 'Blue Train', 'Moment'),
    ('John Coltrane', 'Blue Train', 'Locomotion'),
    ('Simon & Garfunkel', 'Bookends', 'America'),
    ('周杰伦/蔡依林', 'Duet', 'One'),
    ('Jay-Z; Beyoncé', 'Everything Is Love', 'Apeshit'),
    ('Custom & Band', 'Own', 'Song'),
    ('', 'Lost', 'Nameless'),
    ('Miles Davis; John Coltrane & Cannonball Adderley', 'Kind of Blue', 'Blue in Green'),
]


class SplitMachine(ListMachine):
    """The stock deque's copy: _deque_push_back copies the 0x58 byte record and strdups the strings at +4..+0x2c (docs/modules/addresses.md), as the device does."""
    def _hook(self, u, address, size, _):
        if self.handlers.get(address, '') == '_deque_push_back':
            a0, a1 = u.reg_read(UC_MIPS_REG_A0), u.reg_read(UC_MIPS_REG_A1)
            rec = bytearray(bytes(u.mem_read(a1, 0x58)))
            for off in range(4, 0x30, 4):
                p = struct.unpack_from('<I', rec, off)[0]
                if p:
                    t = self.read_cstr(p).encode('latin-1'); a = self.malloc(len(t) + 1)
                    u.mem_write(a, t + b'\0'); struct.pack_into('<I', rec, off, a)
            c = self.malloc(0x58); u.mem_write(c, bytes(rec))
            self.deques.setdefault(a0, []).append(c); self.calls.append(('_deque_push_back', a0, c))
            u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))
            return
        return super()._hook(u, address, size, _)


def split_machine(setting=b'1\n', exceptions=None, songs=SPLIT_SONGS, view=b'0\n', albums_page=True, db=False):
    """The Artists page over a library whose artist fields name several artists, the split setting as given (None: no file); db: the library database stat's (what keeps answers)."""
    m = artists_machine(albums_page=albums_page, artists=('Miles Davis', 'Nina Simone', 'Unknown Artist'), cls=SplitMachine)
    m.db = {DB_FILE: [100, 0, 4096]} if db else {}
    if len(songs) > 2000: m.next = m.malloc(12 << 20)   # (the records and their texts: more than the small data area holds)
    recs, albums, seen = [], [], set()
    for n, (artist, album, title) in enumerate(songs):
        path = f'/mnt/mmc/Lib/{n}.flac'
        recs.append(m.record(album=album, artist=artist, title=title, path=path, name=f'{n}.flac', rid=500 + n)); m.present.add(path)
        if album.lower() not in seen:
            seen.add(album.lower()); albums.append(m.record(album=album, artist=artist, path=path, rid=700 + len(albums)))
    m.class_lists[0xf001] = recs
    m.class_lists[O['CLASS_ALBUMS']] = albums
    m.fs['/mnt/data/m1plus/albums-view'] = view
    if setting is not None: m.fs[SPLIT_FILE] = setting
    else: m.fs.pop(SPLIT_FILE, None)
    if exceptions is not None: m.fs[SPLIT_EXC] = exceptions
    for n, t in (('btn_play', 'Play'), ('btn_shuffle', 'Shuffle')):
        if n in m.widgets: m.wtext[m.widgets[n]] = t
    m.calls = []
    if PERF: m.count()
    m.call(PSYMS['artists_open'], a0=0, count=2000000000)
    m.open_icount = m.icount if PERF else 0
    return m


def split_names(m):
    """Every row's name in display order (the page painted down its whole length)."""
    got = []
    for off in range(0, 1500, 200):
        blits, texts, styles, fills = ar_paint(m, off)
        got += [t[0] for t, sty in zip(texts, styles) if sty == 'label_row_title' and t[0] not in got]
    return got


def split_tests(ctx):
    """The artist split (docs/modules/artists.md "Split index"): off = the stock rows; on = one row per name from the songs, merged ASCII case-insensitively, exceptions, the artist's albums and songs."""
    expect = ctx.expect
    for off in (b'0\n', b'o23\n', b'm0\n', b'x\n'):   # off: today's code path, no library scan (missing is on: split_liner_tests)
        m = split_machine(off)
        expect(split_names(m) == ['Miles Davis', 'Nina Simone', 'Unknown Artist'] and not [c for c in m.calls if c[0] == 'loadLocalClassList' and c[1] == 0xf001], f'setting {off!r}: the stock rows, no scan of the songs ({split_names(m)})')
    m = split_machine()
    names = split_names(m)
    want = ['Beyoncé', 'Cannonball Adderley', 'Jay-Z', 'John Coltrane', 'Miles Davis', 'Simon & Garfunkel', 'Custom', 'Band', '周杰伦', '蔡依林', 'Unknown Artist']
    expect(sorted(names) == sorted(want), f'one row per name, merged ({names})')
    expect(names.count('John Coltrane') == 1 and 'john coltrane' not in names, 'the first spelling seen is the row (John Coltrane, case-merged)')
    expect(names[-1] == 'Unknown Artist', 'Unknown Artist stays last')
    # the mask from the file: "m1" is semicolons alone, so feat. and & stay inside the name
    m = split_machine(b'm1\n')
    names = split_names(m)
    expect('Jay-Z' in names and 'Beyoncé' in names and any(n.startswith('Miles Davis feat.') for n in names) and any(n.startswith('John Coltrane &') for n in names), f'm1: semicolons only ({names})')
    # exceptions: the built-in Simon & Garfunkel stays whole (above); the card's file adds a name
    m = split_machine(exceptions=b'# mine\n  Custom & Band \r\n\n')
    names = split_names(m)
    expect('Custom & Band' in names and 'Custom' not in names and 'Band' not in names, f'the card file keeps Custom & Band whole ({names})')
    m = split_machine()
    names = split_names(m)
    expect('Custom' in names and 'Band' in names and 'Custom & Band' not in names, f'without the file it splits ({names})')
    # an artist's albums, songs, Play and an album's tap
    def row_of(m, name, unknown=False):
        r = artist_rec(m, name, -1 if unknown else 3); m.setword(r + O['REC_CLASS'], 0x41535031); return r
    def paths(m, recs): return [m.read_cstr(m.word(r + O['REC_PATH'])) for r in recs]
    lib = lambda *ix: [f'/mnt/mmc/Lib/{i}.flac' for i in ix]
    m = split_machine()
    row = row_of(m, 'John Coltrane')
    m.calls = []
    m.call(PSYMS['songs_artist_list'], a0=row, a1=O['CLASS_ARTISTS'], count=400000000)
    show = m.word(pod.DATA['PDEQ_SHOWLIST'][0])
    expect(paths(m, m.deques[show]) == lib(0, 2, 3, 9), f"Coltrane's songs, in library order, under every spelling and as a featured name ({paths(m, m.deques[show])})")
    expect([c for c in m.calls if c[0] == 'loadAlbumList'][0][3] == 'John Coltrane' and m.word(pod.DATA['CLASSINFO'][0]) == O['CLASS_ARTIST_SONGS'], 'the browsing record is set as the stock artist songs page leaves it (class 0xff11, the artist)')
    row = row_of(m, 'Unknown Artist', True)
    m.call(PSYMS['songs_artist_list'], a0=row, a1=O['CLASS_ARTIST_ALBUMS'], count=400000000)
    expect(paths(m, m.deques[m.word(pod.DATA['PDEQ_SHOWLIST'][0])]) == lib(8), 'the Unknown Artist row lists the songs with no artist')
    # the artist page: albums (library rows holding one of his songs) and the All Songs tile; Play queues exactly the artist's songs
    m = split_machine()
    pos = split_names(m).index('John Coltrane')
    m.calls = []
    m.call(PSYMS['ar_open'], a0=pos, count=400000000)
    al_paint(m, 0)
    tx = [t for t, r in m.texts]
    expect('Kind of Blue' in tx and 'Blue Train' in tx and 'Bitches Brew' not in tx and 'Bookends' not in tx, f"Coltrane's page lists the albums that hold his songs ({tx})")
    expect(not [c for c in m.calls if c[0] == 'loadAlbumList' and c[1] == O['CLASS_ARTISTS']], "the albums are not the stock artist query's")
    m.mode = 0
    m.calls = []
    m.click('btn_play', count=900000000)
    expect(m.played and paths(m, m.played[0]) == lib(0, 2, 3, 9) and m.played[1] == 0 and not [c for c in m.calls if c[0] == 'loadSongList']
           and all(m.word(r + O['REC_CLASS']) == O['CLASS_ALL_SONGS'] for r in m.played[0]), f'Play: exactly his songs, class All Songs (so a restart resumes the track), no stock query of the queue ({m.played and paths(m, m.played[0])})')
    m.mode = 0
    m.calls = []
    m.click('btn_shuffle', count=900000000)
    expect(m.played and sorted(paths(m, m.played[0])) == lib(0, 2, 3, 9) and ('mclSetPlayMode', 2) in m.calls, 'Shuffle: the same songs in Shuffle mode')
    # an album tap: the library album's own page (class 0xf003 and its row), not a browsing record keyed on the name
    m = split_machine()
    row = row_of(m, 'John Coltrane')
    dq = m.new_deque([row])
    m.calls = []
    m.call(PSYMS['cc_open_album'], a0=dq, a1=O['CLASS_ARTISTS'], a2=1, count=400000000)
    nav = [c for c in m.calls if c[0] == 'navigator_to_with_context' and c[1] == 'albuminfo_page']
    expect(nav and nav[0][2:] == (0xf003, 2), f"the second of Coltrane's albums (Blue Train) opens as library album 2 ({nav})")

    # Cover Flow's and the Albums page's list (coverflow_artist_albums asks as_albums): the library album rows holding his songs, the All Songs card last with their cache keys
    m = split_machine()
    row = row_of(m, 'John Coltrane')
    out, outk = m.alloc(4), m.alloc(4); m.setword(out, 0); m.setword(outk, 0)
    n = m.call(PSYMS['as_albums'], a0=row, a1=1, a2=out, a3=outk, count=400000000)
    albs, keys = m.deques[m.word(out)], m.word(outk)
    expect(n == 3 and [m.read_cstr(m.word(r + O['REC_ALBUM'])) for r in albs[:2]] == ['Kind of Blue', 'Blue Train'] and m.word(albs[2] + O['REC_ID']) == O['ID_ALL_SONGS'] & 0xffffffff
           and keys and m.word(keys + 8) == 0 and m.word(keys) and m.word(keys + 4), f'Cover Flow: two albums and the All Songs card, keyed ({n})')
    m = split_machine(albums_page=False)
    m.call(PSYMS['ar_open'], a0=split_names(m).index('John Coltrane'), count=400000000)
    expect(('window_open', 'm1plus_cover') in m.calls and ('widget_set_text_utf8', m.widgets['label_title'], 'John Coltrane') in m.calls, 'Cover Flow on a split artist (the Albums window will not open) opens on his albums')
    # back on the page the rows are built again and compared: the same library keeps the rows, a library without Custom & Band loses both names
    m = split_machine(); n0 = split_names(m)
    fired(m, 'ar_on_fg')
    expect(split_names(m) == n0, 'foreground: the same library, the same rows')
    m.class_lists[0xf001] = [r for r in m.class_lists[0xf001] if m.read_cstr(m.word(r + O['REC_ARTIST'])) != 'Custom & Band']
    fired(m, 'ar_on_fg')
    names = split_names(m)
    expect('Custom' not in names and 'Band' not in names and 'Beyoncé' in names, f'foreground: a name with no songs left is gone ({names})')

    # one field naming four artists lists all four (the index holds up to eight names a song)
    m = split_machine(songs=[('Alpha; Beta; Gamma; Delta', 'Quartet', 'One')])
    names = split_names(m)
    expect(sorted(names) == ['Alpha', 'Beta', 'Delta', 'Gamma'], f'a four-name tag: every name is a row ({names})')
    # an artist whose songs have no album tag: no albums, but the All Songs record is kept (as the stock list), so his songs open and play
    m = split_machine(songs=[('Solo', '', 'Loose 1'), ('Solo', '', 'Loose 2')])
    row = row_of(m, 'Solo')
    out, outk = m.alloc(4), m.alloc(4); m.setword(out, 0); m.setword(outk, 0)
    n = m.call(PSYMS['as_albums'], a0=row, a1=1, a2=out, a3=outk, count=400000000)
    albs = m.deques.get(m.word(out), [])
    expect(n == 1 and len(albs) == 1 and m.word(albs[0] + O['REC_ID']) == O['ID_ALL_SONGS'] & 0xffffffff, f'no album tags: the All Songs card alone is the list ({n}, {len(albs)})')
    m = split_machine(songs=[('Solo', '', 'Loose 1'), ('Solo', '', 'Loose 2')])
    m.call(PSYMS['ar_open'], a0=split_names(m).index('Solo'), count=400000000)
    m.mode = 0
    m.calls = []
    m.click('btn_play', count=900000000)
    expect(m.played and len(m.played[0]) == 2, 'no album tags: Play queues his songs')
    m = split_machine(songs=[('Solo', '', 'Loose 1')], albums_page=False)
    m.props[(m.widgets['label_title'], 'x')] = 58; m.props[(m.widgets['label_title'], 'h')] = 22
    m.call(PSYMS['ar_open'], a0=split_names(m).index('Solo'), count=400000000)
    expect(m.props.get((m.widgets['btn_songs'], 'visible')) == 1, 'no album tags: Cover Flow shows the Songs button')
    # a single-album artist: the card is kept in the list but not counted, so Cover Flow's Songs button stays
    m = split_machine(songs=[('Solo', 'Only Album', 'One'), ('Solo', 'Only Album', 'Two')])
    row = row_of(m, 'Solo')
    out, outk = m.alloc(4), m.alloc(4); m.setword(out, 0); m.setword(outk, 0)
    n = m.call(PSYMS['as_albums'], a0=row, a1=1, a2=out, a3=outk, count=400000000)
    albs = m.deques.get(m.word(out), [])
    expect(n == 1 and len(albs) == 2 and m.word(albs[1] + O['REC_ID']) == O['ID_ALL_SONGS'] & 0xffffffff, f'one album: counted once, the All Songs record kept after it ({n}, {len(albs)})')
    m = split_machine(songs=[('Solo', 'Only Album', 'One')], albums_page=False)
    m.present.add(art_file(fnv(fnv(O['FNV_SEED'], 'Solo'), 'Only Album')))   # (the cover is cached: the shelf shows at once, as the stock artist's)
    m.props[(m.widgets['label_title'], 'x')] = 58; m.props[(m.widgets['label_title'], 'h')] = 22
    m.call(PSYMS['ar_open'], a0=split_names(m).index('Solo'), count=400000000)
    expect(m.props.get((m.widgets['btn_songs'], 'visible')) == 1, 'one album: Cover Flow shows the Songs button')

    # a larger library: 20,000 songs by 6,000 names, a fifth of the fields naming two or three (the cost the doc reports; the instruction counts need PERF=1)
    songs = []
    for i in range(20000):
        a = f'Artist {i % 6000:04d}'
        if i % 5 == 0: a += f' feat. Guest {i % 1500:04d}'
        elif i % 7 == 0: a += f'; Artist {(i * 7) % 6000:04d} & Artist {(i * 13) % 6000:04d}'
        songs.append((a, f'Album {i % 2500:04d}', f'Title {i}'))
    m = split_machine(songs=songs)
    expect(split_names(m)[:2] == ['Artist 0000', 'Artist 0001'], 'the big library: the rows are in name order')
    if PERF:
        m.count(); m.call(PSYMS['as_rows'], count=2000000000); print(f'artist split: as_rows alone (split, merge, rows): {m.icount:,}')
    if PERF: print(f'artist split: 20,000 songs, 7,500 rows: open {m.open_icount:,} payload instructions (index and sort)')
    pos = 42   # ('Artist 0042': the names sort Artist 0000 .. 5999 then the guests)
    if PERF: m.count()
    m.call(PSYMS['ar_open'], a0=pos, count=2000000000)
    if PERF: print(f'artist split: one artist tap (its albums, the page): {m.icount:,}')
    m.mode = 0
    if PERF: m.count()
    m.click('btn_play', count=2000000000)
    if PERF: print(f'artist split: Play (its songs, the queue): {m.icount:,}')
    expect(m.played and all(m.read_cstr(m.word(r + O['REC_ARTIST'])).startswith('Artist 0042') or 'Artist 0042' in m.read_cstr(m.word(r + O['REC_ARTIST'])) for r in m.played[0]) and len(m.played[0]) >= 3, 'the big library: Play queues only his songs')


def song_queries(m): return len([c for c in m.calls if c[0] == 'loadLocalClassList' and c[1] == 0xf001])


def split_cache_tests(ctx):
    """The split's kept answers (docs/modules/artists.md "Kept answers"): Back to Artists keeps the rows while their inputs (the library database, the labels table, the exceptions file, the
    setting) are unchanged, checks the songs once after a play, and builds once for each input that changed; an artist's songs, albums and album taps share one song query."""
    expect = ctx.expect
    def back(m):
        m.calls = []; fired(m, 'ar_on_fg', count=2000000000)
        return song_queries(m), len([c for c in m.calls if c[0] == 'as_rows_sig'])
    def fresh():
        m = split_machine(db=True); m.watch[PSYMS['as_rows_sig']] = 'as_rows_sig'; return m
    m = fresh(); n0 = split_names(m)
    expect(back(m) == (0, 0) and back(m) == (0, 0) and split_names(m) == n0, 'Back to Artists, nothing changed: no song query, no rows built')
    stat_as(m, DB_FILE, 101)
    expect(back(m) == (1, 0) and split_names(m) == n0, 'a play wrote the database, the songs are the same: one song query, the rows kept')
    expect(back(m) == (0, 0), 'and the next Back is free again')
    m.class_lists[0xf001] = [r for r in m.class_lists[0xf001] if m.read_cstr(m.word(r + O['REC_ARTIST'])) != 'Custom & Band']
    stat_as(m, DB_FILE, 102, 4000)
    got = back(m); names = split_names(m)
    expect(got == (2, 1) and 'Custom' not in names and 'Band' not in names and 'Beyoncé' in names, f'a rescan: the songs differ, the rows built once ({got}, {names})')
    expect(back(m) == (0, 0), 'and kept after it')
    # each input of the rows: built again once
    m.call(PSYMS['as_sep_toggle'], a0=0, count=40000000)   # (; off)
    got = back(m); names = split_names(m)
    expect(got[1] == 1 and 'Jay-Z; Beyoncé' in names and 'Jay-Z' not in names, f'a separator toggled: built again ({got}, {names})')
    m.call(PSYMS['as_sep_toggle'], a0=0, count=40000000)
    back(m)
    m.fs[SPLIT_EXC] = b'Miles Davis; John Coltrane & Cannonball Adderley\n'; stat_as(m, SPLIT_EXC, 5)
    got = back(m); names = split_names(m)
    expect(got[1] == 1 and any(n.startswith('Miles Davis; John Coltrane') for n in names), f'the exceptions file written: built again ({got}, {names})')
    expect(back(m) == (0, 0), 'and kept after it')
    m.fs[SPLIT_EXC] = b'Simon\n'; stat_as(m, SPLIT_EXC, 6)
    got = back(m); names = split_names(m)
    expect(got[1] == 1 and not any(n.startswith('Miles Davis; John Coltrane') for n in names), f'the exceptions file edited again: built again ({got})')
    # a read that fails (the card busy) is not kept as "no exceptions": the next Back reads the file again at the same state
    m.fs[SPLIT_EXC] = 'Jay-Z; Beyoncé\n'.encode(); stat_as(m, SPLIT_EXC, 8); m.fail.add(('open', SPLIT_EXC))
    back(m); names = split_names(m)
    expect('Jay-Z' in names and 'Jay-Z; Beyoncé' not in names, f'the exceptions file unreadable: the built-in names alone ({names})')
    m.fail.discard(('open', SPLIT_EXC))
    got = back(m); names = split_names(m)
    expect(got[1] == 1 and 'Jay-Z; Beyoncé' in names and 'Jay-Z' not in names, f'readable again at the same state: read and built again ({got}, {names})')
    expect(back(m) == (0, 0), 'and kept after it')
    m.fs[SPLIT_EXC] = b''; stat_as(m, SPLIT_EXC, 9)
    got = back(m); names = split_names(m)
    expect(got[1] == 1 and 'Jay-Z' in names and back(m) == (0, 0), f'an empty file: built once and kept ({got}, {names})')
    m.fs[SPLIT_EXC] = b'Simon\n'; stat_as(m, SPLIT_EXC, 10); back(m)
    m.fs[LB_TABLE] = names_table({'/mnt/mmc/Lib/1.flac': 'Miles Davis\x1fTagged Person\x1e'}); stat_as(m, LB_TABLE, 7)
    got = back(m); names = split_names(m)
    expect(got[1] == 1 and 'Tagged Person' in names, f'the labels table written (the Home pass): built again ({got}, {names})')
    expect(back(m) == (0, 0), 'and kept after it')
    m.call(PSYMS['lb_clear'], count=4000000)
    got = back(m); names = split_names(m)
    expect(got[1] == 1 and 'Tagged Person' not in names, f'the labels table cleared: built again ({got}, {names})')
    m.call(PSYMS['as_toggle'], count=40000000)
    back(m)
    expect(split_names(m) == ['Miles Davis', 'Nina Simone', 'Unknown Artist'], f'Split Artists off: the stock rows ({split_names(m)})')
    # the setting file kept parsed by its state: a toggle saved in the same second, at the same size, is still seen
    m = fresh(); stat_as(m, SPLIT_FILE, 9, 3)
    before = m.call(PSYMS['as_mask'], count=4000000)
    m.call(PSYMS['as_sep_toggle'], a0=1, count=40000000)
    after = m.call(PSYMS['as_mask'], count=4000000)
    expect(before == 0x17 and after == 0x15, f'a separator toggle invalidates the parsed setting ({before:#x}, {after:#x})')
    m.call(PSYMS['as_toggle'], count=40000000)
    expect(m.call(PSYMS['as_mask'], count=4000000) == 0 and m.call(PSYMS['as_setting'], count=4000000) == 0, 'and the switch toggle')
    m.fs[SPLIT_FILE] = b'm1\n'; stat_as(m, SPLIT_FILE, 10, 3)
    expect(m.call(PSYMS['as_mask'], count=4000000) == 1, 'a setting file written elsewhere (a restore) is read again')

    # an artist's page: the songs read once for the albums, the songs list and an album's tap; the same answers as without a kept copy
    def row_of(m, name):
        r = artist_rec(m, name, 3); m.setword(r + O['REC_CLASS'], 0x41535031); return r
    def page(m, name):
        row = row_of(m, name)
        out, outk = m.alloc(4), m.alloc(4); m.setword(out, 0); m.setword(outk, 0)
        n = m.call(PSYMS['as_albums'], a0=row, a1=1, a2=out, a3=outk, count=400000000)
        q = song_queries(m)   # (each call starts its own record of calls)
        albs = [(m.read_cstr(m.word(r + O['REC_ALBUM'])), m.word(r + O['REC_ID'])) for r in m.deques.get(m.word(out), [])]
        keys = [m.word(m.word(outk) + 4 * i) for i in range(n)] if m.word(outk) else []
        m.call(PSYMS['songs_artist_list'], a0=row, a1=O['CLASS_ARTISTS'], count=400000000)
        songs = [m.read_cstr(m.word(r + O['REC_PATH'])) for r in m.deques.get(m.word(pod.DATA['PDEQ_SHOWLIST'][0]), [])]
        q += song_queries(m)
        m.call(PSYMS['cc_open_album'], a0=m.new_deque([row]), a1=O['CLASS_ARTISTS'], a2=1, count=400000000)
        nav = [c[2:] for c in m.calls if c[0] == 'navigator_to_with_context' and c[1] == 'albuminfo_page']
        return (n, albs, keys, songs, nav), q, song_queries(m)
    plain, q0, _ = page(split_machine(), 'John Coltrane')
    m = split_machine(db=True)
    kept, q, qo = page(m, 'John Coltrane')
    expect(kept == plain and plain[4] == [(0xf003, 2)], f'kept: the same albums, keys, songs and album tap as without ({kept} vs {plain})')
    expect(q0 == 2 and q == 1 and qo == 0, f'one song query for the albums and the songs (two without), none for the album tap ({q0}, {q}, {qo})')
    again, q, qo = page(m, 'John Coltrane')
    expect(again == plain and q == 0 and qo == 0, f'the page again (Back on it): no song query ({q}, {qo})')
    other, q, _ = page(m, 'Miles Davis')
    expect(other == page(split_machine(), 'Miles Davis')[0] and q == 1, f'another artist: his own songs ({other})')
    stat_as(m, DB_FILE, 200)
    got, q, _ = page(m, 'Miles Davis')
    expect(got == other and q == 1, f'the database written: read again ({q})')
    m.fs[SPLIT_EXC] = b'Miles Davis feat. John Coltrane\n'; stat_as(m, SPLIT_EXC, 3)
    got, q, _ = page(m, 'Miles Davis')
    expect(q == 1 and got[3] == ['/mnt/mmc/Lib/1.flac', '/mnt/mmc/Lib/9.flac'], f'the exceptions file written: read again, his songs without the kept name ({got[3]})')
    # no memory for the kept copy: the answers as before, read each time
    m = split_machine(db=True)
    m.calloc_fail_size = 20   # (the kept copy's keys and library rows of his two albums: patch/artsplit.c as_memo_albums)
    got, q, _ = page(m, 'John Coltrane')
    m.calloc_fail_size = 0
    expect(got == plain and q >= 1, f'no memory to keep: the same answers ({got})')
    # an artist with more songs than are kept: answered each time
    many = [('Prolific', f'Album {i // 10}', f'T{i}') for i in range(4100)]
    m = split_machine(songs=many, db=True)
    out, outk = m.alloc(4), m.alloc(4)
    q = 0
    for _ in range(2):
        m.call(PSYMS['as_albums'], a0=row_of(m, 'Prolific'), a1=1, a2=out, a3=outk, count=2000000000)
        q += song_queries(m)
    expect(q == 2, f'past the kept cap: read each time ({q})')


def split_cache_perf_tests(ctx):
    """PERF=1: the kept answers over 20,000 songs (the split's big library): Back to Artists, an artist tap, his page again, against the same library whose database does not stat."""
    expect = ctx.expect
    if not PERF: return
    songs = []
    for i in range(20000):
        a = f'Artist {i % 6000:04d}'
        if i % 5 == 0: a += f' feat. Guest {i % 1500:04d}'
        elif i % 7 == 0: a += f'; Artist {(i * 7) % 6000:04d} & Artist {(i * 13) % 6000:04d}'
        songs.append((a, f'Album {i % 2500:04d}', f'Title {i}'))
    res = {}
    for db in (False, True):
        m = split_machine(songs=songs, db=db)
        r = {}
        m.calls = []; m.count(); fired(m, 'ar_on_fg', count=2000000000); r['back'] = (m.icount, song_queries(m))
        if db:
            stat_as(m, DB_FILE, 101)
            m.calls = []; m.count(); fired(m, 'ar_on_fg', count=2000000000); r['back after a play'] = (m.icount, song_queries(m))
        m.calls = []; m.count(); m.call(PSYMS['ar_open'], a0=42, count=2000000000); r['artist tap'] = (m.icount, song_queries(m))
        m.calls = []; m.count(); fired(m, 'al_on_fg', count=2000000000); r['his page again'] = (m.icount, song_queries(m))
        res[db] = r
        for k, (n, q) in r.items(): print(f'artist split kept ({"database stats" if db else "no database state"}): {k}: {n:,} payload instructions, {q} song queries')
    expect(res[True]['back'][1] == 0 and res[True]['back'][0] < 2000000, f'Back to Artists, nothing changed: no song query, under 2 M ({res[True]["back"]})')
    expect(res[True]['back after a play'][0] < res[False]['back'][0] / 4, f'after a play: the songs hashed, not split ({res[True]["back after a play"]})')
    expect(res[True]['artist tap'][1] <= 1 and res[True]['his page again'][1] == 0, f'an artist tap reads the songs once, his page again none ({res[True]})')


def split_lookup_tests(ctx):
    """The split's other entry point (docs/modules/artists.md "Split index"): Now Playing's Look up artist gets the first name's row (as_first_row)."""
    expect = ctx.expect
    def u8(t): return t.encode('latin-1').decode('utf-8')
    def first(m, field):
        d = m.call(PSYMS['as_first_row'], a0=m.cstr(field), count=4000000)
        if not d: return None
        r = m.deques[d][0]
        return (u8(m.read_cstr(m.word(r + O['REC_TITLE']))), u8(m.read_cstr(m.word(r + O['REC_ARTIST']))), m.word(r + O['REC_ID']), m.word(r + O['REC_CLASS']), len(m.deques[d]))
    m = split_machine()
    expect(first(m, 'Miles Davis feat. John Coltrane') == ('Miles Davis', 'Miles Davis', 1, 0x41535031, 1) and first(m, '周杰伦/蔡依林')[0] == '周杰伦' and first(m, 'Simon & Garfunkel')[0] == 'Simon & Garfunkel'
           and first(m, 'Beyoncé')[0] == 'Beyoncé' and first(m, '') is None, 'Look up artist: the first name as a marked one-row deque (a name that is one stays; an exception stays whole; no name: none)')
    expect(first(split_machine(b'm1\n'), 'A & B; C') [0] == 'A & B' and first(split_machine(b'm4\n'), 'A & B; C')[0] == 'A', 'the mask decides what the first name is')
    for off in (b'0\n', b'o23\n', b'm0\n'):
        expect(first(split_machine(off), 'A feat. B') is None, f'setting {off!r}: Look up artist keeps the stock lookup (no row)')


def album_names_tests(ctx):
    """The album page's artist names (as_album_names): the first track's album side, else its track side, else the field split as the sections split it, at most 8, each once; every name's
    page by sections lists the album. as_name_row: the name's split row."""
    expect = ctx.expect
    def u8(t): return t.encode('latin-1').decode('utf-8')
    def names(m, field, path='/mnt/mmc/Lib/0.flac'):
        out = m.alloc(512)
        n = m.call(PSYMS['as_album_names'], a0=m.cstr(field), a1=m.cstr(path) if path else 0, a2=out, a3=512, count=40000000)
        got, p = [], out
        for _ in range(n if n < 1 << 31 else 0):
            got.append(u8(m.read_cstr(p))); p += len(m.read_cstr(p).encode('latin-1')) + 1
        return got
    def lists(m, name, album):
        got = sections(m, name)
        return bool(got) and album in [a for s, a, *_ in got[0] if s not in ('members', 'all')]

    cases = [('album side', 'Various Artists', 'AA One\x1fAA Two', {0: 'T One\x1fT Two\x1eAA One\x1fAA Two'}, ['AA One', 'AA Two']),
             ('track side', 'Whoever', 'T One\x1fT Two', {0: 'T Two\x1fT One\x1e'}, ['T Two', 'T One']),
             ('field', 'F One feat. F Two, F Three', None, None, ['F One', 'F Two', 'F Three']),
             ('field, an exception', 'Simon & Garfunkel; Bob', None, None, ['Simon & Garfunkel', 'Bob'])]
    for what, field, _, sets, want in cases:
        songs = [(field, 'The Album', 'a', 2000), ('Somebody Else', 'Other Album', 'b', 2001)]
        m = sect_machine(songs, names=sets)
        got = names(m, field)
        expect(got == want, f'{what}: the names ({got})')
        for name in got:
            expect(lists(m, name, 'The Album'), f'{what}: {name}\'s page lists the album ({sections(m, name)})')
            d = m.call(PSYMS['as_name_row'], a0=m.cstr(name), count=4000000)
            r = m.deques[d][0] if d else 0
            expect(d and len(m.deques[d]) == 1 and u8(m.read_cstr(m.word(r + O['REC_TITLE']))) == name and m.word(r + O['REC_CLASS']) == 0x41535031,
                   f'{what}: {name}\'s split row')
    m = sect_machine([('A; a; B', 'X', 'a')])
    expect(names(m, 'A; a; B') == ['A', 'B'], 'a name twice (case aside): once')
    many = ', '.join(f'N{i}' for i in range(10))
    expect(names(sect_machine([(many, 'X', 'a')]), many) == [f'N{i}' for i in range(8)], 'at most 8')
    expect(names(sect_machine([('A; B', 'X', 'a')]), 'C; D', path=None) == ['C', 'D'], 'no path: the field')
    m = sect_machine([('A; B', 'X', 'a')])
    expect(names(m, '') == [] and not m.call(PSYMS['as_name_row'], a0=m.cstr(''), count=4000000), 'no name: none, no row')
    for off in (b'0\n', b'o23\n'):
        expect(names(sect_machine([('A; B', 'X', 'a')], setting=off), 'A; B') == [], f'setting {off!r}: none')


def artist_key(name):
    """patch/common.c m1_artist_key, written again: FNV of the name trimmed, ASCII case folded, without a leading "The "."""
    s = ''.join(chr(ord(c) + 32) if 'A' <= c <= 'Z' else c for c in name.strip(' \t'))
    if len(s) > 4 and s.startswith('the '): s = s[4:].lstrip(' \t')
    h = fnv(O['FNV_SEED'], s)
    return h or 1


def artist_names_tests(ctx):
    """The artist key (m1_artist_key: groups' rules and the page's sections compare names by it) and the name split (m1_artist_split: Split Artists, sections) in patch/common.c."""
    expect = ctx.expect
    m = artists_machine(['Miles Davis'])
    def key(name): return m.call(PSYMS['m1_artist_key'], a0=m.cstr(name), count=1 << 40)
    k = key
    expect(k('Beatles') == k('The Beatles') == k('  THE   beatles ') == k('the beatles'), 'a leading "The ", case and surrounding space do not change the key')
    expect(k('Theodore') != k('odore') and k('The') != 0 and k('The') != k(''), '"Theodore" keeps its "The"; a name that is only "The" is a name')
    expect(k('') == 0 and k('   ') == 0, 'a blank name has no key')
    expect(k('Beyonce') != k('Beyoncé') and k('A feat. B') != k('A') and k('Simon & Garfunkel') != k('Simon'), 'no accent folding and no splitting of feat. or &')
    expect(k('Abba') != k('Queen'), 'different names, different keys')
    expect(all(k(n) == artist_key(n) for n in ('Abba', 'The Shadow Ring', ' Graham Lambkin ', 'Kye')), 'the test\'s artist_key is the payload\'s')
    spans = m.alloc(8 * 8)
    opts = m.alloc(8)
    ex = m.call(PSYMS['m1_artist_split_exceptions'], count=1 << 40)
    ALL = 0x3ff
    SEMI, SLASH, AMP, COMMA, FEAT, VS, X, PLUS, WITH, AND = (1 << k for k in range(10))
    def split(field, mx=8, mask=None, exc=None):
        f = m.cstr(field)
        o = 0
        if mask is not None:
            o = opts
            m.u.mem_write(opts, struct.pack('<II', mask, exc if exc is not None else 0))
        c = m.call(PSYMS['m1_artist_split'], a0=f, a1=spans, a2=mx, a3=o, count=1 << 40)
        raw = field.encode('utf-8')
        return [raw[m.word(spans + 8 * i) - f:][:m.word(spans + 8 * i + 4)].decode('utf-8') for i in range(c)]
    # no opts: the default mask (semicolon, slash, ampersand, feat), no exceptions
    for field, want in (('Anna Jones feat. Ben Ito & Cy', ['Anna Jones', 'Ben Ito', 'Cy']), ('AC/DC', ['AC', 'DC']), ('Simon & Garfunkel', ['Simon', 'Garfunkel']), ('Tom;Jerry', ['Tom', 'Jerry']),
                        ('A, B', ['A, B']), ('A x B', ['A x B']), ('A + B', ['A + B']), ('A with B and C vs D', ['A with B and C vs D']), ('  A  &  B  ', ['A', 'B']), ('A & ; B', ['A', 'B']), (' & B', ['B']), ('A & ', ['A']),
                        ('', []), ('   ', []), ('A ft. B', ['A', 'B']), ('A FEATURING B', ['A', 'B']), ('A feat B', ['A', 'B']), ('A feat.', ['A']), ('Afeat. B', ['Afeat. B']), ('Afeat B', ['Afeat B']),
                        ('A/B；C／D＆E', ['A', 'B', 'C', 'D', 'E']), ('A & B & a & b', ['A', 'B'])):
        expect(split(field) == want, f'default names of {field!r}: {want!r} (got {split(field)!r})')
    for field, want in (('A, B; C x D FT. E Featuring F', ['A', 'B', 'C', 'D', 'E', 'F']), ('周杰伦/蔡依林', ['周杰伦', '蔡依林']), ('周杰伦、蔡依林，方文山；A＋B', ['周杰伦', '蔡依林', '方文山', 'A', 'B']),
                        ('A + B+C＋D', ['A', 'B', 'C', 'D']), ('A × B', ['A', 'B']), ('Malcolm X', ['Malcolm X']), ('Malcolm X & Y', ['Malcolm X', 'Y']), ('A X B', ['A X B']), ('A x B', ['A', 'B']), ('Ax B', ['Ax B']), ('A xB', ['A xB']),
                        ('A VS. B versus C Vs D', ['A', 'B', 'C', 'D']), ('A with B WITH C', ['A', 'B', 'C']), ('A and B And C', ['A', 'B', 'C']), ('Band and Brand', ['Band', 'Brand']), ('Withers with Sand', ['Withers', 'Sand']),
                        ('A (feat. B & C)', ['A', 'B', 'C']), ('A (feat. B)', ['A', 'B']), ('A [ft. B]', ['A', 'B']), ('A (B & C)', ['A (B & C)']), ('A (Live and Acoustic)', ['A (Live and Acoustic)']),
                        ('A (B x C)', ['A (B x C)']), ('A (with B)', ['A (with B)']), ('A (Live) & B', ['A (Live)', 'B']), ('A (feat. B) & C', ['A', 'B', 'C']), ('A (feat. B (live) & C)', ['A', 'B (live)', 'C']),
                        ('A [feat. B & C] / D', ['A', 'B', 'C', 'D']), ('A (B & C) & D (feat. E & F)', ['A (B & C)', 'D', 'E', 'F']), ('(feat. B)', ['B']), ('A & (B', ['A', 'B']), ('A (', ['A'])):
        expect(split(field, mask=ALL) == want, f'all-bits names of {field!r}: {want!r} (got {split(field, mask=ALL)!r})')
    for field, mask, want in (('A/B & C', AMP, ['A/B', 'C']), ('A/B & C', SLASH, ['A', 'B & C']), ('A;B', SLASH | AMP | FEAT, ['A;B']), ('A, B', ALL & ~COMMA, ['A, B']), ('A ft. B', ALL & ~FEAT, ['A ft. B']),
                              ('A vs B', FEAT, ['A vs B']), ('A vs B', VS, ['A', 'B']), ('A x B × C', ALL & ~X, ['A x B × C']), ('A + B', ALL & ~PLUS, ['A + B']), ('A＋B', ALL & ~PLUS, ['A＋B']),
                              ('A with B', ALL & ~WITH, ['A with B']), ('A and B', ALL & ~AND, ['A and B']), ('A、B', ALL & ~COMMA, ['A、B']), ('A、B', COMMA, ['A', 'B']), ('A (ft. B & C)', ALL & ~FEAT, ['A (ft. B & C)']),
                              ('A (feat. B & C)', FEAT, ['A', 'B & C']), ('A feat. B', 0, ['A feat. B'])):
        expect(split(field, mask=mask) == want, f'mask {mask:#x} names of {field!r}: {want!r} (got {split(field, mask=mask)!r})')
    for field, want in (('AC/DC', ['AC/DC']), ('ac/dc & Hall & Oates', ['ac/dc', 'Hall & Oates']), ('Simon & Garfunkel feat. Z', ['Simon & Garfunkel', 'Z']), ('Z; Earth, Wind & Fire', ['Z', 'Earth, Wind & Fire']),
                        ('Florence + The Machine', ['Florence + The Machine']), ('Tyler, The Creator & Z', ['Tyler, The Creator', 'Z']), ('Crosby, Stills, Nash & Young', ['Crosby, Stills, Nash & Young']),
                        ('Simon & Garfunkel', ['Simon & Garfunkel']), ('AC/DC/Z', ['AC/DC', 'Z']), ('Hall & Oates, Hall & Oates', ['Hall & Oates'])):
        expect(split(field, mask=ALL, exc=ex) == want, f'exceptions: names of {field!r}: {want!r} (got {split(field, mask=ALL, exc=ex)!r})')
    expect(split('AC/DC', mask=ALL) == ['AC', 'DC'] and split('Tyler, the Creator', mask=ALL) == ['Tyler', 'the Creator'], 'exceptions NULL: nothing is protected')
    expect(split('A & B & C & D', 2) == ['A', 'B'] and split('A & B', 0) == [] and split('A & A & B & C', 3) == ['A', 'B', 'C'], 'at most max names (repeats do not count); none for max 0')
    expect(m.call(PSYMS['m1_artist_split'], a0=0, a1=spans, a2=8, a3=0, count=1 << 40) == 0, 'no field: no names')
    expect(key('Adele feat. Someone') != key('Adele') and key('The Weeknd & Drake') != key('Weeknd'), 'm1_artist_key itself never splits')


GR_FILE, LB_TABLE = '/mnt/mmc/groups.txt', '/mnt/mmc/.m1plus/labels'
SEC_NAMES = ['members', 'albums', 'collab', 'appears', 'groups', 'aka', 'all']   # patch/artsplit.h AS_SEC_*, display order
AS_STAMP = 30   # patch/artsplit.h: as_sect_t.stamp words (AS_SIG 24, then 6)


def set_groups(m, text, mtime=1, size=None):
    """groups.txt on the card with this mtime (what __xstat answers)."""
    m.fs[GR_FILE] = text
    m.db = {GR_FILE: [mtime, 0, len(text) if size is None else size]}


def gr_opens(m): return len([c for c in m.calls if c[0] == 'open' and c[1] == GR_FILE])


def gr_query(m, fn, name, max_=64):
    """gr_groups_of / gr_aliases_of (keys) or gr_members_of (the names) of the name's key."""
    out = m.alloc(4 * max_)
    n = m.call(PSYMS[fn], a0=artist_key(name), a1=out, a2=max_, count=4000000)
    vals = [m.word(out + 4 * i) for i in range(n)]
    return [m.read_cstr(v).encode('latin-1').decode('utf-8') for v in vals] if fn == 'gr_members_of' else vals


def names_table(sets):
    """The labels table (patch/labels.c M1L3) holding name sets only: {path: set string} (track side \\x1e album side)."""
    pool = sorted(set(sets.values()))
    ents = sorted(((fnv(O['FNV_SEED'], p) or 1), 1, 0, pool.index(s) + 1) for p, s in sets.items())
    spool = b''.join(s.encode() + b'\0' for s in pool)
    body = b''.join(struct.pack('<4I', *e) for e in ents) + spool
    return struct.pack('<7I', 0x334c314d, len(ents), 0, 0, len(pool), len(spool), fnv_plain(body)) + body


def album_artist(names_set, field):
    """The artist an album row shows (labels.h lb_album_artist): its first track's album side, the names joined "A", "A & B", "A, B & C" (a split single value as it is),
    else the row's artist field."""
    side = names_set.split('\x1e', 1)[1] if names_set and '\x1e' in names_set else ''
    side = side[1:] if side.startswith('\x1d') else side
    if not side: return field
    n = side.split('\x1f')
    return n[0] if len(n) == 1 else ', '.join(n[:-1]) + ' & ' + n[-1]


def sect_machine(songs, setting=b'1\n', album_artists=None, names=None, groups=None):
    """A library for the artist page's sections: songs (artist field, album, title[, year]) at /mnt/mmc/Lib/<n>.flac, one album row per album name (its first song's path and
    artist field, or album_artists[album]); the stock Artists rows the distinct artist fields; names {song index: set string} as the labels table; groups the groups.txt bytes."""
    m = split_machine(setting, songs=[s[:3] for s in songs])
    for r, s in zip(m.class_lists[0xf001], songs):
        if len(s) > 3: m.setword(r + O['REC_YEAR'], s[3])
    for a in m.class_lists[O['CLASS_ALBUMS']]:
        name = m.read_cstr(m.word(a + O['REC_ALBUM']))
        if album_artists and name in album_artists: m.setword(a + O['REC_ARTIST'], m.cstr(album_artists[name]))
    seen = []
    for s in songs:
        if s[0] and s[0].lower() not in [x.lower() for x in seen]: seen.append(s[0])
    m.class_lists[O['CLASS_ARTISTS']] = [artist_rec(m, a, i + 1) for i, a in enumerate(seen)]
    if names: m.fs[LB_TABLE] = names_table({f'/mnt/mmc/Lib/{i}.flac': s for i, s in names.items()})
    if groups is not None: set_groups(m, groups)
    return m


def sections(m, name, count=400000000, cost=None):
    """as_sections(name): None on -1, else ([(section, album, lrow, key, year)], [members], the record list)."""
    out = m.alloc(4 * (8 + AS_STAMP))   # (as_sect_t: eight words, then the stamp)
    m.u.mem_write(out, bytes(4 * (8 + AS_STAMP)))
    n = m.call(PSYMS['as_sections'], a0=m.cstr(name), a1=out, count=count)
    if cost is not None: cost.append(m.icount)
    if n >= 1 << 31: return None
    w = [m.word(out + 4 * i) for i in range(8)]
    recs = m.deques[w[0]]
    rows = []
    for i, r in enumerate(recs):
        lrow = m.word(w[2] + 4 * i)
        rows.append((SEC_NAMES[m.u.mem_read(w[4] + i, 1)[0]], m.read_cstr(m.word(r + O['REC_ALBUM' if lrow != 0xffffffff else 'REC_ARTIST'])),
                     lrow, m.word(w[1] + 4 * i), m.word(w[3] + 4 * i)))
    mem = [m.read_cstr(m.word(w[6] + 4 * i)) for i in range(w[7])]
    assert n == w[5] == len(recs), (n, w[5], len(recs))
    m.call(PSYMS['as_sect_free'], a0=out, count=4000000)
    return rows, mem, recs


def groups_parse_tests(ctx):
    """groups.txt (patch/groups.c): the two kinds of rule, names by artist key, comments, CRLF and BOM, malformed lines, the caps, and a re-read only when its size or mtime changed."""
    expect = ctx.expect
    load = lambda m: m.call(PSYMS['gr_load'], count=40000000)
    m = split_machine()
    expect(load(m) == 0 and not gr_opens(m), 'no groups.txt: no rules, nothing opened')
    set_groups(m, b'The Shadow Ring: Graham Lambkin; Tim Goss; Darren Harris\nGraham Lambkin = Kye\n')
    expect(load(m) == 2, 'the two example lines are two rules')
    ring = artist_key('The Shadow Ring')
    expect(gr_query(m, 'gr_groups_of', 'Graham Lambkin') == [ring] and gr_query(m, 'gr_groups_of', 'tim goss') == [ring] and gr_query(m, 'gr_groups_of', 'Kye') == [],
           'a member names its group (ASCII case aside)')
    expect(gr_query(m, 'gr_aliases_of', 'Graham Lambkin') == [artist_key('Kye')] and gr_query(m, 'gr_aliases_of', 'Kye') == [artist_key('Graham Lambkin')] and gr_query(m, 'gr_aliases_of', 'The Shadow Ring') == [],
           'a name gives its aliases, and an alias the name')
    m2 = split_machine()
    set_groups(m2, b'Terre Thaemlitz = DJ Sprinkles; Terre\'s Neu Wuss Fusion\nDJ Sprinkles = K-S.H.E\n')
    expect(load(m2) == 2 and gr_query(m2, 'gr_aliases_of', 'dj sprinkles') == [artist_key('Terre Thaemlitz'), artist_key("Terre's Neu Wuss Fusion"), artist_key('K-S.H.E')]
           and gr_query(m2, 'gr_aliases_of', "Terre's Neu Wuss Fusion") == [artist_key('Terre Thaemlitz'), artist_key('DJ Sprinkles')], 'an alias: the rule\'s name and its other aliases, in file order, each once')
    want = ['Graham Lambkin', 'Tim Goss', 'Darren Harris']
    expect(gr_query(m, 'gr_members_of', 'Shadow Ring') == want and gr_query(m, 'gr_members_of', 'the shadow ring') == want and gr_query(m, 'gr_members_of', 'Graham Lambkin') == [],
           f'"Shadow Ring" and "the shadow ring" are The Shadow Ring: its members as written, in file order ({gr_query(m, "gr_members_of", "Shadow Ring")})')
    expect(gr_query(m, 'gr_members_of', 'Shadow Ring', 2) == want[:2], 'members: at most max')

    m = split_machine()
    set_groups(m, b'# my groups\n\n   \n\t# indented comment\nA: B\n#C: D\n')
    expect(load(m) == 1 and gr_query(m, 'gr_groups_of', 'B') == [artist_key('A')] and gr_query(m, 'gr_groups_of', 'D') == [], 'comments and blank lines are skipped')
    m = split_machine()
    set_groups(m, b'\xef\xbb\xbfThe Shadow Ring: Graham Lambkin; Tim Goss\r\nGraham Lambkin = Kye\r\n')
    expect(load(m) == 2 and gr_query(m, 'gr_groups_of', 'Graham Lambkin') == [ring] and gr_query(m, 'gr_members_of', 'Shadow Ring') == ['Graham Lambkin', 'Tim Goss']
           and gr_query(m, 'gr_aliases_of', 'Graham Lambkin') == [artist_key('Kye')], 'a UTF-8 BOM and CRLF line ends are stripped')
    m = split_machine()
    set_groups(m, b'The Shadow Ring: Graham Lambkin; Tim Goss\rGraham Lambkin = Kye\r\rA: B\r\nC: D')
    expect(load(m) == 4 and gr_query(m, 'gr_members_of', 'Shadow Ring') == ['Graham Lambkin', 'Tim Goss'] and gr_query(m, 'gr_aliases_of', 'Graham Lambkin') == [artist_key('Kye')]
           and gr_query(m, 'gr_groups_of', 'B') == [artist_key('A')] and gr_query(m, 'gr_groups_of', 'D') == [artist_key('C')], 'a bare CR (classic Mac) ends a line; CRLF in the same file too')
    m = split_machine()
    set_groups(m, b'no separator here\n: no head\nX:\nY = ;  ; \nZ: Z; z; The Z\nName = alias: x\nG: m; ; M ; n\nSigur R\xc3\xb3s: J\xc3\xb3nsi\n')
    expect(load(m) == 3, f'malformed lines are not rules (no separator, no name, no member, only itself): {load(m)}')
    expect(gr_query(m, 'gr_aliases_of', 'Name') == [artist_key('alias: x')] and gr_query(m, 'gr_groups_of', 'x') == [], "a line's first separator decides its kind")
    expect(gr_query(m, 'gr_members_of', 'G') == ['m', 'n'], 'blank names and repeats (by key) are dropped')
    expect(gr_query(m, 'gr_members_of', 'Sigur Rós') == ['Jónsi'], 'UTF-8 names')
    m = split_machine()
    set_groups(m, b'Kye = Kye; KYE; The Kye; Ky\nThe Band: Band; Robbie\nBand: The Band\n')
    expect(load(m) == 2 and gr_query(m, 'gr_aliases_of', 'Kye') == [artist_key('Ky')] and gr_query(m, 'gr_members_of', 'The Band') == ['Robbie'],
           'an alias equal to the name itself, a member equal to the group, are ignored')

    # the caps: 512 rules, 16 names a rule, the first 64 KB in whole lines
    m = split_machine()
    set_groups(m, b''.join(b'G%d: M%d\n' % (i, i) for i in range(600)))
    expect(load(m) == 512 and gr_query(m, 'gr_groups_of', 'M511') == [artist_key('G511')] and gr_query(m, 'gr_groups_of', 'M512') == [], 'rules past 512 are dropped')
    m = split_machine()
    set_groups(m, b'Big: ' + b'; '.join(b'N%d' % i for i in range(20)) + b'\n')
    expect(load(m) == 1 and gr_query(m, 'gr_members_of', 'Big') == [f'N{i}' for i in range(16)] and gr_query(m, 'gr_groups_of', 'N16') == [], 'names past 16 are dropped')
    head = b'A: B\n'
    pad = b''.join(b'#' + b'x' * 98 + b'\n' for _ in range(655))   # 65,500 bytes of comments
    cut = b'Cut: Line\n'
    text = head + pad + b'Kept: In\n' + b'#' * (65536 - len(head) - len(pad) - 9 - 4) + b'\n' + cut + b'After: X\n'
    m = split_machine()
    set_groups(m, text)
    expect(len(text) > 65536 and text.index(cut) < 65536 < text.index(cut) + len(cut), 'the fixture: a rule across the 64 KB mark')
    expect(load(m) == 2 and gr_query(m, 'gr_groups_of', 'In') == [artist_key('Kept')] and gr_query(m, 'gr_groups_of', 'Line') == [] and gr_query(m, 'gr_groups_of', 'X') == [],
           'past 64 KB: the whole lines of the first 64 KB only (the line across the mark and those after are dropped)')

    # read again only when the size or mtime changed
    m = split_machine()
    set_groups(m, b'A: B\n', mtime=10)
    load(m); expect(gr_opens(m) == 1, 'the first load reads the file')
    load(m); expect(gr_opens(m) == 0 and load(m) == 1, 'unchanged: the rules held, the file not opened')
    set_groups(m, b'A: C\n', mtime=11)
    n = load(m)
    expect(gr_opens(m) == 1 and n == 1 and gr_query(m, 'gr_groups_of', 'C') == [artist_key('A')] and gr_query(m, 'gr_groups_of', 'B') == [], 'a new mtime: read again')
    set_groups(m, b'A: B; D\n', mtime=11)
    load(m); expect(gr_opens(m) == 1 and gr_query(m, 'gr_groups_of', 'D') == [artist_key('A')], 'a new size: read again')
    set_groups(m, b'', mtime=12)
    expect(load(m) == 0 and gr_opens(m) == 0 and gr_query(m, 'gr_groups_of', 'D') == [], 'an empty file: no rules, nothing read')
    m.db = {}; del m.fs[GR_FILE]
    expect(load(m) == 0 and gr_query(m, 'gr_groups_of', 'B') == [], 'the file removed: no rules')


LAMBKIN_SONGS = [   # (artist field, album, title, year)
    ('Graham Lambkin', 'Solo One', 'a', 1999),
    ('Graham Lambkin', 'Solo One', 'b', 1997),
    ('Graham Lambkin & Tim Goss', 'Duo Record', 'c', 2003),
    ('Graham Lambkin', 'Tagged Duo', 'd', 2005),
    ('Other Person', 'Jazz Comp', 'e', 1980),
    ('Graham Lambkin', 'Jazz Comp', 'f', 1990),
    ('The Shadow Ring', 'Wax Ring', 'g', 1994),
    ('The Shadow Ring; Graham Lambkin', 'Wax Ring', 'h', 1995),
    ('Kye', 'Kye Record', 'i', 2010),
    ('Graham Lambkin, Jason Lescalleet', 'Comma Joint', 'j', 2008),
    ('Nobody', 'Other Album', 'k', 2000),
    ('Graham Lambkin', '', 'l', 2001),
    ('Darren Smith', 'Tagged Guest', 'm', 2011),
]
LAMBKIN_ALBUM_ARTISTS = {'Jazz Comp': 'Various Artists', 'Comma Joint': 'Graham Lambkin'}
LAMBKIN_NAMES = {3: 'Graham Lambkin\x1eGraham Lambkin\x1fTim Goss',   # Tagged Duo: ALBUMARTISTS [Graham Lambkin, Tim Goss] (the album row's field says Lambkin alone)
                 9: '\x1e\x1dGraham Lambkin, Jason Lescalleet',          # Comma Joint: the MP3's comma-joined ALBUMARTISTS (one value, split)
                 12: 'Darren Smith\x1fgraham lambkin\x1e'}               # Tagged Guest: ARTISTS names him though the artist field does not
LAMBKIN_GROUPS = b'The Shadow Ring: Graham Lambkin; Tim Goss; Darren Harris\nGraham Lambkin = Kye\n'


def lambkin_machine(setting=b'1\n', names=True, groups=True):
    return sect_machine(LAMBKIN_SONGS, setting, LAMBKIN_ALBUM_ARTISTS, LAMBKIN_NAMES if names else None, LAMBKIN_GROUPS if groups else None)


def sect_order_tests(ctx):
    """as_sect_order: the rows by section in display order, the given (sort) order inside each, the Members and All Songs records in their own row order; with no memory for its buffer
    the in-place fallback gives the same order."""
    expect = ctx.expect
    sec = [6, 0, 2, 1, 0, 2, 3, 1, 0, 5, 4, 2]   # AS_SEC_* by row: Members at rows 1, 4, 8, All Songs at 0
    sort = [11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0]   # the sort's order: rows backwards
    n = len(sec)
    want = [1, 4, 8] + [r for s in range(1, 6) for r in sort if sec[r] == s] + [0]
    for fail in (False, True):
        m = split_machine()
        o, s = m.alloc(4 * n), m.alloc(n)
        m.u.mem_write(o, b''.join(struct.pack('<I', r) for r in sort)); m.u.mem_write(s, bytes(sec))
        m.calloc_fail_size = 4 * n if fail else 0
        m.calls = []; m.call(PSYMS['as_sect_order'], a0=o, a1=s, a2=n, count=4000000)
        got = list(struct.unpack(f'<{n}I', bytes(m.u.mem_read(o, 4 * n))))
        refused = any(c[0] == 'calloc' and c[-1] == 0 for c in m.calls)
        expect(got == want and refused == fail, f'{"no memory (the in-place fallback)" if fail else "the buffer"}: Members in row order, the sections in the sort\'s order, All Songs last ({got}, {want})')


def sections_classify_tests(ctx):
    """The artist page's sections (patch/artsplit.c as_sections): each album in the first section that matches (Albums, Collaborations, Groups, Also known as, Appears on), shown in display
    order, library rows, keys and years, the All Songs record last; the same with Split Artists on and off."""
    expect = ctx.expect
    want = [('albums', 'Solo One'), ('collab', 'Duo Record'), ('collab', 'Tagged Duo'), ('collab', 'Comma Joint'), ('appears', 'Jazz Comp'), ('appears', 'Tagged Guest'),
            ('groups', 'Wax Ring'), ('aka', 'Kye Record'), ('all', 'Graham Lambkin')]
    years = {'Solo One': 1997, 'Duo Record': 2003, 'Tagged Duo': 2005, 'Comma Joint': 2008, 'Jazz Comp': 1980, 'Tagged Guest': 2011, 'Wax Ring': 1994, 'Kye Record': 2010}
    for setting in (b'1\n', None, b'0\n', b'm1\n', b'o4\n'):
        m = lambkin_machine(setting)
        got = sections(m, 'Graham Lambkin')
        expect(got is not None, f'setting {setting!r}: a page')
        if not got: continue
        rows, mem, recs = got
        expect([(s, a) for s, a, *_ in rows] == [w for w in want if setting != b'm1\n' or w[1] != 'Duo Record'], f'setting {setting!r}: solo -> Albums; "A & B", ALBUMARTISTS [A, B] and the comma-joined MP3 -> Collaborations; a compilation and an ARTISTS tag -> '
               f'Appears on; The Shadow Ring with him on a track -> Groups; Kye -> Also known as; display order; with only ";" split (m1) "A & B" is not his ({[(s, a) for s, a, *_ in rows]})')
        lib = m.class_lists[O['CLASS_ALBUMS']]
        expect(all(m.read_cstr(m.word(lib[lrow] + O['REC_ALBUM'])) == a for s, a, lrow, k, y in rows[:-1]) and rows[-1][2] == 0xffffffff, f'lrow is the cc_albums row ({[r[2] for r in rows]})')
        expect(all(k == m.call(PSYMS['cc_album_key'], a0=lib[lrow], count=400000) for s, a, lrow, k, y in rows[:-1]) and rows[-1][3] == 0, 'keys: cc_album_key; 0 for All Songs')
        expect(all(y == years[a] for s, a, lrow, k, y in rows[:-1]), f'years: the earliest over all the album\'s songs, not only his ({[(a, y) for s, a, lrow, k, y in rows]})')
        last = recs[-1]
        expect(m.word(last + O['REC_ID']) == O['ID_ALL_SONGS'] & 0xffffffff and m.read_cstr(m.word(last + O['REC_ALBUM'])) == 'local_allsong', 'the All Songs record is last')
        expect(mem == [], 'not a group: no members')
    # the group's own page and the alias's
    m = lambkin_machine()
    rows, mem, _ = sections(m, 'Shadow Ring')
    expect([(s, a) for s, a, *_ in rows if s != 'members'] == [('albums', 'Wax Ring'), ('all', 'Shadow Ring')], f'the group\'s page: its album under Albums ({rows})')
    rows, mem, _ = sections(m, 'kye')
    expect([(s, a) for s, a, *_ in rows] == [('albums', 'Kye Record'), ('aka', 'Solo One'), ('aka', 'Duo Record'), ('aka', 'Tagged Duo'), ('aka', 'Comma Joint'), ('all', 'kye')],
           f'the alias\'s page: the albums his name is an album artist of, under Also known as ({rows})')
    rows, mem, _ = sections(m, 'Tim Goss')
    expect([(s, a) for s, a, *_ in rows] == [('collab', 'Duo Record'), ('collab', 'Tagged Duo'), ('groups', 'Wax Ring'), ('all', 'Tim Goss')], f'a member: collaborations and his group ({rows})')
    # without groups.txt the group and alias albums are not his
    m = lambkin_machine(groups=False)
    rows, _, _ = sections(m, 'Graham Lambkin')
    expect([(s, a) for s, a, *_ in rows] == [('albums', 'Solo One'), ('collab', 'Duo Record'), ('collab', 'Tagged Duo'), ('collab', 'Comma Joint'), ('appears', 'Jazz Comp'), ('appears', 'Wax Ring'),
                                              ('appears', 'Tagged Guest'), ('all', 'Graham Lambkin')], f'no groups.txt: The Shadow Ring is Appears on by his track; Kye is not his ({rows})')
    # without the tags: the album row's field and the artist fields split
    m = lambkin_machine(names=False)
    rows, _, _ = sections(m, 'Graham Lambkin')
    expect([(s, a) for s, a, *_ in rows] == [('albums', 'Solo One'), ('albums', 'Tagged Duo'), ('albums', 'Comma Joint'), ('collab', 'Duo Record'), ('appears', 'Jazz Comp'), ('groups', 'Wax Ring'),
                                              ('aka', 'Kye Record'), ('all', 'Graham Lambkin')], f'no tags: Tagged Duo and Comma Joint are his alone by their album fields, Tagged Guest is not his ({rows})')
    expect(sections(m, '') is None and sections(m, '  ') is None, 'a blank name (Unknown Artist): -1, the caller keeps the flat list')
    m = lambkin_machine()
    m.class_lists[0xf001] = []
    rows, _, _ = sections(m, 'Graham Lambkin')
    expect([(s, a) for s, a, *_ in rows] == [('albums', 'Solo One'), ('collab', 'Duo Record'), ('collab', 'Tagged Duo'), ('collab', 'Comma Joint'), ('groups', 'Wax Ring'), ('aka', 'Kye Record'), ('all', 'Graham Lambkin')],
           f'no songs: the album rows alone, no years ({rows})')


def sections_scope_tests(ctx):
    """A library without tags or groups.txt: one Albums section holding as_albums' albums (today's page plus at most a heading); every album as_albums finds is in some section."""
    expect = ctx.expect
    def as_albums_set(m, name):
        row = artist_rec(m, name, 3); m.setword(row + O['REC_CLASS'], 0x41535031)
        out, outk = m.alloc(4), m.alloc(4); m.setword(out, 0); m.setword(outk, 0)
        m.call(PSYMS['as_albums'], a0=row, a1=1, a2=out, a3=outk, count=400000000)
        return [m.read_cstr(m.word(r + O['REC_ALBUM'])) for r in m.deques[m.word(out)] if m.word(r + O['REC_ID']) != O['ID_ALL_SONGS'] & 0xffffffff]
    solo = [('Miles Davis', 'Kind of Blue', 'So What'), ('Nina Simone', 'Pastel Blues', 'Be My Husband'), ('Miles Davis', 'Bitches Brew', 'Pharaoh'), ('Miles Davis', 'Kind of Blue', 'Freddie')]
    m = sect_machine(solo)
    for name in ('Miles Davis', 'Nina Simone'):
        rows, mem, _ = sections(m, name)
        secs = {s for s, *_ in rows[:-1]}
        expect(secs == {'albums'} and [a for s, a, *_ in rows[:-1]] == as_albums_set(m, name) and not mem, f'{name}: one Albums section, as_albums\' albums in its order ({rows})')
    m = split_machine()
    for name in ('John Coltrane', 'Miles Davis', 'Jay-Z'):
        rows, _, _ = sections(m, name)
        expect(sorted(a for s, a, *_ in rows[:-1]) == sorted(as_albums_set(m, name)), f'{name}: the sections hold as_albums\' albums ({rows})')
    rows, _, _ = sections(m, 'John Coltrane')
    expect([(s, a) for s, a, *_ in rows[:-1]] == [('albums', 'Blue Train'), ('collab', 'Kind of Blue')], f'Coltrane: his own album, and Kind of Blue (Miles Davis feat. John Coltrane) a collaboration ({rows})')


def sect_stamp_tests(ctx):
    """The sections' stamp (as_sect_same): a foreground keeps the page while the library database is not written and groups.txt, the labels table, the exceptions file and the setting are
    the same; a written database is checked by the album list (one query), anything else makes the sections again."""
    expect = ctx.expect
    solo = [('Miles Davis', 'Kind of Blue', 'So What'), ('Nina Simone', 'Pastel Blues', 'Be My Husband'), ('Miles Davis', 'Bitches Brew', 'Pharaoh')]
    def album_queries(m): return len([c for c in m.calls if c[0] == 'loadLocalClassList' and c[1] == O['CLASS_ALBUMS']])
    def stamped(m):
        out = m.alloc(4 * (8 + AS_STAMP)); m.u.mem_write(out, bytes(4 * (8 + AS_STAMP)))
        m.call(PSYMS['as_sections'], a0=m.cstr('Miles Davis'), a1=out, count=400000000)
        return out
    def same(m, out):
        r = m.call(PSYMS['as_sect_same'], a0=out + 32, count=400000000)
        return r, album_queries(m)
    def machine():
        m = sect_machine(solo, groups=b'Band: Miles Davis; Nina Simone\n'); stat_as(m, DB_FILE, 100, 4096)
        return m
    m = machine(); out = stamped(m)
    expect(same(m, out) == (1, 0), 'nothing written: the same, no album query')
    stat_as(m, DB_FILE, 101, 4096)
    expect(same(m, out) == (1, 1), 'the database written (a play), the same albums: the same, after one album query')
    expect(same(m, out) == (1, 0), 'and the next foreground: no query (the database\'s state taken)')
    m.class_lists[O['CLASS_ALBUMS']] = m.class_lists[O['CLASS_ALBUMS']][:1]; stat_as(m, DB_FILE, 102, 4096)
    expect(same(m, out)[0] == 0, 'the database written, an album gone: made again')
    for what, edit in (('groups.txt edited', lambda m: (set_groups(m, b'Band: Miles Davis\n', 2), stat_as(m, DB_FILE, 100, 4096))),
                       ('the labels table written', lambda m: (m.fs.__setitem__(LB_TABLE, names_table({'/mnt/mmc/Lib/0.flac': 'Miles Davis\x1e'})), stat_as(m, LB_TABLE, 5))),
                       ('the labels table cleared', lambda m: m.call(PSYMS['lb_clear'], count=4000000)),
                       ('the exceptions file written', lambda m: (m.fs.__setitem__(SPLIT_EXC, b'Miles Davis & Nina Simone\n'), stat_as(m, SPLIT_EXC, 5))),
                       ('a separator toggled', lambda m: m.call(PSYMS['as_sep_toggle'], a0=0, count=40000000)),
                       ('Split Artists toggled', lambda m: m.call(PSYMS['as_toggle'], count=40000000))):
        m = machine(); out = stamped(m)
        edit(m)
        expect(same(m, out)[0] == 0, f'{what}: made again')
    m = sect_machine(solo); out = stamped(m)
    expect(same(m, out) == (1, 1), 'a database that does not stat: checked by the album list each time')


def sections_members_tests(ctx):
    """A group's page lists the members the library names (a split row with Split Artists on; off, a stock row, else an artist field split or a name tag), in groups.txt order, as artist rows;
    a member with no music has none."""
    expect = ctx.expect
    for setting, want in ((b'0\n', ['Graham Lambkin']), (b'1\n', ['Graham Lambkin', 'Tim Goss'])):
        m = lambkin_machine(setting)
        m.class_lists[O['CLASS_ARTISTS']] = [artist_rec(m, a, i + 1) for i, a in enumerate(('graham lambkin', 'Graham Lambkin & Tim Goss', 'The Shadow Ring', 'Kye'))] + [artist_rec(m, 'Unknown Artist', -1)]
        if setting == b'0\n': want = ['graham lambkin', 'Tim Goss']   # (the stock row's spelling; Tim Goss has no stock row, only "Graham Lambkin & Tim Goss")
        rows, mem, recs = sections(m, 'The Shadow Ring')
        nm = len(want)
        expect(mem == want and [(s, a) for s, a, *_ in rows[:nm]] == [('members', w) for w in want], f'setting {setting!r}: the members the library names, in file order (Darren Harris has no music) ({mem}, {rows[:3]})')
        expect(all(m.word(r + O['REC_CLASS']) == 0x41535031 and m.word(r + O['REC_ID']) == i + 1 and m.read_cstr(m.word(r + O['REC_ARTIST'])) == want[i] for i, r in enumerate(recs[:nm]))
               and all(lrow == 0xffffffff and k == 0 for s, a, lrow, k, y in rows[:nm]), 'a Members record is an artist row as as_rows makes it (no library row, no key)')
        expect([(s, a) for s, a, *_ in rows[nm:]] == [('albums', 'Wax Ring'), ('all', 'The Shadow Ring')], f'then the group\'s albums ({rows})')
        expect(sections(m, 'Graham Lambkin')[1] == [], 'a non-group: no members')
    for setting in (b'0\n', b'1\n'):   # Jason Lescalleet: only Comma Joint's ALBUMARTISTS tag names him (its album row says Graham Lambkin)
        m = lambkin_machine(setting)
        m.class_lists[O['CLASS_ARTISTS']] = [artist_rec(m, 'graham lambkin', 1)]
        set_groups(m, b'Lescalleet Club: jason lescalleet; Nobody Here\n')
        rows, mem, _ = sections(m, 'Lescalleet Club')
        want = ['Jason Lescalleet'] if setting == b'0\n' else ['jason lescalleet']
        expect(mem == want, f'setting {setting!r}: a member with no Artists row is listed: off, by the comma-split artist field (its spelling); on (no comma split), by the name tag alone '
               f'(groups.txt\'s spelling) ({mem})')
    m = lambkin_machine(None)
    set_groups(m, b'Group: Nobody Here; Also Nobody\n')
    rows, mem, _ = sections(m, 'Group')
    expect(mem == [] and [s for s, *_ in rows] == ['all'], f'no member has music: no Members records ({rows})')


def sections_perf_tests(ctx):
    """PERF=1: as_sections over 20,000 songs and 2,000 albums (a tenth of the files with name tags, groups.txt) against as_albums on the same library."""
    expect = ctx.expect
    if not PERF: return
    songs, names = [], {}
    for i in range(20000):
        a = f'Artist {i % 600:03d}'
        if i % 5 == 0: a += f' feat. Guest {i % 150:03d}'
        songs.append((a, f'Album {i % 2000:04d}', f'Title {i}', 1990 + i % 30))
        if i % 10 == 3: names[i] = f'{a}\x1fArtist {(i * 7) % 600:03d}\x1e\x1d{a}'
    m = sect_machine(songs, names=names, groups=b'Artist 042: Artist 007; Artist 300\nArtist 007 = Artist 008\n')
    row = artist_rec(m, 'Artist 007', 3); m.setword(row + O['REC_CLASS'], 0x41535031)
    out, outk = m.alloc(4), m.alloc(4); m.setword(out, 0); m.setword(outk, 0)
    m.count(); m.call(PSYMS['as_albums'], a0=row, a1=1, a2=out, a3=outk, count=2000000000); base = m.icount
    spent = []
    m.count(); got = sections(m, 'Artist 007', count=2000000000, cost=spent); cost = spent[0]
    print(f'artist sections: 20,000 songs, 2,000 albums: as_albums {base:,}, as_sections {cost:,} ({cost / base:.2f}x)')
    expect(got and len(got[0]) > 2, 'the big library: a page')
    # measured: as_albums 13.3 M, as_sections 24.3 M (1.8x): both read every song's name tags (lb_names, a path hash each)
    expect(cost <= 6.5 * base and cost <= 26000000, f'as_sections costs at most 6.5x as_albums and 26 M ({cost:,} vs {base:,})')


LINER_SONGS = [   # (artist field, album, title); LINER_NAMES the name sets (track side \x1e album side)
    ('Visible Cloaks feat. Yo Irie', 'Serenitatem', 'a'),          # 0 ARTISTS [Visible Cloaks, Yo Irie]
    ('Graham Lambkin with Jason Lescalleet', 'Air Supply', 'b'),    # 1 ARTISTS [Graham Lambkin, Jason Lescalleet] ("with" is not a default separator)
    ('Graham Lambkin with Jason Lescalleet', 'Air Supply', 'c'),    # 2 the same
    ('Michael Pisaro', 'Schwarze Riesenfalter', 'd'),               # 3 one comma-joined ARTISTS value (LB_SPLIT): Michael Pisaro, graham lambkin
    ('Taku Unami & Takahiro Kawaguchi', 'Teatro', 'e'),             # 4 no name set: the field split
    ('visible cloaks', 'Reassemblage', 'f'),                        # 5 no name set: merges with the tag's spelling
    ('', 'Lost', 'g'),                                              # 6 no name at all: Unknown Artist
    ('Somebody', 'Blank Tags', 'h'),                                # 7 an album side only: the field
    ('', 'Tagged Blank', 'i'),                                      # 8 no field, ARTISTS [Yo Irie]
]
LINER_NAMES = {0: 'Visible Cloaks\x1fYo Irie\x1e', 1: 'Graham Lambkin\x1fJason Lescalleet\x1e', 2: 'Graham Lambkin\x1fJason Lescalleet\x1e',
               3: '\x1dMichael Pisaro, graham lambkin\x1e', 7: '\x1eAlbum Person', 8: 'Yo Irie\x1e'}
LINER_ROWS = ['Graham Lambkin', 'Jason Lescalleet', 'Michael Pisaro', 'Somebody', 'Takahiro Kawaguchi', 'Taku Unami', 'Visible Cloaks', 'Yo Irie']


def liner_machine(setting=b'1\n', names=True, songs=LINER_SONGS, name_sets=LINER_NAMES):
    m = sect_machine(songs, setting, names=name_sets if names else None)
    if names: fired(m, 'ar_on_fg', count=2000000000)   # (the page opened before the table was on the card: back on it, the rows are built again)
    return m


def split_liner_tests(ctx):
    """The split index's names (docs/modules/artists.md "Split index"): a file's names are its ARTISTS tags (the name set's track side, a one-value side split with commas), else its
    artist field split; one row per name, and every row opens exactly the songs and albums that name him; Split Artists is on when the setting file is missing."""
    expect = ctx.expect
    lib = lambda *ix: [f'/mnt/mmc/Lib/{i}.flac' for i in ix]
    def row_of(m, name, unknown=False):
        r = artist_rec(m, name, -1 if unknown else 3); m.setword(r + O['REC_CLASS'], 0x41535031); return r
    def songs_of(m, name, unknown=False):
        m.call(PSYMS['songs_artist_list'], a0=row_of(m, name, unknown), a1=O['CLASS_ARTISTS'], count=400000000)
        return [m.read_cstr(m.word(r + O['REC_PATH'])) for r in m.deques.get(m.word(pod.DATA['PDEQ_SHOWLIST'][0]), [])]
    def albums_of(m, name):
        out, outk = m.alloc(4), m.alloc(4); m.setword(out, 0); m.setword(outk, 0)
        m.call(PSYMS['as_albums'], a0=row_of(m, name), a1=1, a2=out, a3=outk, count=400000000)
        return [m.read_cstr(m.word(r + O['REC_ALBUM'])) for r in m.deques.get(m.word(out), []) if m.word(r + O['REC_ID']) != O['ID_ALL_SONGS'] & 0xffffffff]

    m = liner_machine()
    names = split_names(m)
    expect(sorted(names[:-1]) == LINER_ROWS and names[-1] == 'Unknown Artist',
           f'one row per credited name: tag-only people (Jason Lescalleet), a one-value side split on commas (Michael Pisaro), an untagged field split (Taku Unami); no combined field, '
           f'no album-side name ({names})')
    expect(names.count('Visible Cloaks') == 1 and 'visible cloaks' not in names and names.count('Graham Lambkin') == 1,
           'the first spelling seen is the row, merged ASCII case-insensitively across tags and fields')
    want = {'Jason Lescalleet': lib(1, 2), 'Graham Lambkin': lib(1, 2, 3), 'Visible Cloaks': lib(0, 5), 'Yo Irie': lib(0, 8), 'Michael Pisaro': lib(3), 'Taku Unami': lib(4),
            'Somebody': lib(7), 'visible CLOAKS': lib(0, 5)}
    for name, paths in want.items():
        got = songs_of(m, name)
        expect(got == paths, f'{name}: his songs by the same names, in library order ({got})')
    expect(songs_of(m, 'Unknown Artist', True) == lib(6), f'Unknown Artist: the songs no rule names ({songs_of(m, "Unknown Artist", True)})')
    expect(songs_of(m, 'Visible Cloaks feat. Yo Irie') == [] and songs_of(m, 'Graham Lambkin with Jason Lescalleet') == [], 'a combined field opens nothing (it is no row)')
    expect(all(songs_of(m, n) for n in names[:-1]), 'every row opens a page with songs')
    expect(albums_of(m, 'Jason Lescalleet') == ['Air Supply'] and albums_of(m, 'Graham Lambkin') == ['Air Supply', 'Schwarze Riesenfalter'],
           f'a tag-only name\'s albums ({albums_of(m, "Jason Lescalleet")}, {albums_of(m, "Graham Lambkin")})')
    pos = names.index('Jason Lescalleet')
    m.call(PSYMS['ar_open'], a0=pos, count=400000000)
    al_paint(m, 0)
    tx = [t for t, r in m.texts]
    expect('Air Supply' in tx and 'Serenitatem' not in tx, f'a tap on the tag-only row opens his page ({tx})')

    # without a labels table: the fields split, as before (the combined "with" field stays one name)
    m = liner_machine(names=False)
    names = split_names(m)
    expect(any(n.startswith('Graham Lambkin with') for n in names) and 'Jason Lescalleet' not in names and 'Visible Cloaks' in names and 'Yo Irie' in names,
           f'no name sets: each field split with the Split Artists separators ({names})')
    expect(songs_of(m, 'Graham Lambkin with Jason Lescalleet') == lib(1, 2), 'and its rows open their songs')

    # Look up artist: the first name by the same rule (the playing file's tags, else its field)
    def first(m, field, path):
        d = m.call(PSYMS['as_first_row'], a0=m.cstr(field), a1=m.cstr(path), count=4000000)
        return m.read_cstr(m.word(m.deques[d][0] + O['REC_TITLE'])) if d else None
    m = liner_machine()
    got = [first(m, f, p) for f, p in (('Graham Lambkin with Jason Lescalleet', lib(1)[0]), ('Michael Pisaro', lib(3)[0]), ('Taku Unami & Takahiro Kawaguchi', lib(4)[0]),
                                       ('', lib(8)[0]), ('', lib(6)[0]), ('Visible Cloaks feat. Yo Irie', '/mnt/mmc/elsewhere.flac'))]
    expect(got == ['Graham Lambkin', 'Michael Pisaro', 'Taku Unami', 'Yo Irie', None, 'Visible Cloaks'], f'Look up artist: the first tagged name, else the field\'s first ({got})')
    expect(first(liner_machine(b'0\n'), 'A feat. B', lib(1)[0]) is None, 'Look up artist with the setting off: no row (the stock lookup)')

    # the default: a missing or empty setting file is on with the default separators; "0" and "o<n>" stay off (the stock rows)
    for setting in (None, b'', b'\n'):
        m = liner_machine(setting)
        expect(sorted(split_names(m)[:-1]) == LINER_ROWS and m.call(PSYMS['as_mask'], count=2000000) == 0x17 and m.call(PSYMS['as_setting'], count=2000000) == 1,
               f'setting {setting!r}: on with the default mask ({split_names(m)})')
    for setting in (b'0\n', b'o23\n', b'o4\n'):
        m = liner_machine(setting)
        expect(not [c for c in m.calls if c[0] == 'loadLocalClassList' and c[1] == 0xf001] and m.call(PSYMS['as_mask'], count=2000000) == 0 and m.call(PSYMS['as_setting'], count=2000000) == 0,
               f'setting {setting!r}: off, the stock rows ({split_names(m)})')
    m = liner_machine(None)
    expect(m.call(PSYMS['as_toggle'], count=2000000) == 0 and m.fs.get(SPLIT_FILE) == b'o23\n' and m.call(PSYMS['as_setting'], count=2000000) == 0,
           'a toggle from the missing file turns it off, keeping the default mask')

    # a row of a table the page could not hold: songs are matched with the table held (lb_acquire and lb_release balanced)
    m = liner_machine()
    m.calls = []
    m.call(PSYMS['as_rows'], count=400000000)
    songs_of(m, 'Jason Lescalleet')
    first(m, 'x', lib(1)[0])
    opened = [c for c in m.calls if c[0] == 'open' and c[1] == LB_TABLE]
    expect(opened and m.call(PSYMS['lb_names'], a0=m.cstr(lib(1)[0]), count=400000) == 0, f'the table is read while held and freed after each ({len(opened)})')


def split_liner_perf_tests(ctx):
    """PERF=1: as_rows over 20,000 songs (a tenth with name sets) against the same library without the labels table."""
    expect = ctx.expect
    if not PERF: return
    songs, names = [], {}
    for i in range(20000):
        a = f'Artist {i % 6000:04d}'
        if i % 5 == 0: a += f' feat. Guest {i % 1500:04d}'
        songs.append((a, f'Album {i % 2500:04d}', f'Title {i}'))
        if i % 10 == 3: names[i] = f'{a}\x1fArtist {(i * 7) % 6000:04d}\x1e' if i % 20 == 3 else f'\x1d{a}, Tagged {i % 900:03d}\x1e'
    cost = []
    for nm in (None, names):
        m = liner_machine(songs=songs, name_sets=nm, names=nm is not None)
        m.count(); m.call(PSYMS['as_rows'], count=2000000000); cost.append(m.icount)
    base, tagged = cost
    print(f'artist split: as_rows over 20,000 songs: no labels table {base:,}, a tenth tagged {tagged:,} ({tagged / base:.2f}x)')
    # measured: 49.0 M without the table, 56.5 M with it (1.15x)
    expect(tagged <= 2.5 * base and tagged <= 60000000, f'as_rows with name sets costs at most 2.5x without and 60 M ({tagged:,} vs {base:,})')


def label_table(rows, names):
    """The record labels' table file (patch/labels.c, as test/pod/labels.py builds it) for [(path, size, label index)] and the pool's names."""
    ents = sorted(((fnv(O['FNV_SEED'], p) or 1), z, l, 0) for p, z, l in rows)
    pool = b''.join(n.encode() + b'\0' for n in names)
    body = b''.join(struct.pack('<4I', *e) for e in ents) + pool
    return struct.pack('<7I', 0x334c314d, len(ents), len(names), len(pool), 0, 0, fnv_plain(body)) + body


def label_page_tests(ctx):
    """The Labels page (artists_open(AR_LABELS)): one row per label of the table, sorted by name, titled "Labels", "No labels" when the
    table names none; a tap opens our Albums page on the label's albums (each album's first track's label), the label as its title, no Search row
    and no Cover Flow button; a tap on an album opens its library row; closing releases the table."""
    expect, P = ctx.expect, pod_pages
    open_, LBF = PSYMS['artists_open'], '/mnt/mmc/.m1plus/labels'
    ROWH = O['LIST_ROW_H']
    TOPL, FOLDER = O['AL_LB_PILLS_END'] + O['GRID_ROW_GAP'], O['AL_LB_PILLS_END'] + O['AL_LB_GAP']   # a label's list rows start under its count line and pills; its folder AL_LB_GAP under them
    def path(artist, album): return f'/mnt/mmc/{artist}/{album}/1.flac'
    # Bitches Brew and Kind of Blue: Columbia; Pastel Blues: Philips; Jazz Hits: read, no label; a file of no library album: ECM (an entry's label: 1 + its pool index, 0 none)
    rows = [(path('Miles Davis', 'Bitches Brew'), 10, 1), (path('Miles Davis', 'Kind of Blue'), 11, 1), (path('Nina Simone', 'Pastel Blues'), 12, 2),
            (path('Miles Davis', 'Jazz Hits'), 13, 0), ('/mnt/mmc/x/y/1.flac', 14, 3)]
    names = ['Columbia', 'Philips', 'ECM']
    def machine(table=True):
        m = artists_machine(albums_page=True, cls=SplitMachine)   # (the stock deque's copy: the page's rows are records on its stack)
        if table: m.fs[LBF] = label_table(rows, names)
        m.fs['/mnt/data/m1plus/albums-view'] = b'0\n'
        return m

    expect(P.AR_LABELS == 64 and any(r.label == 'Labels' and (r.action, r.arg) == (P.ACT_ARTISTS, P.AR_LABELS) for r in P.ITEMS),
           'the Labels menu row opens the Artists page with AR_LABELS')
    m = machine()
    m.call(open_, a0=P.AR_LABELS, count=40000000)
    calls = list(m.calls)
    expect(('window_open', 'm1plus_artists') in calls and 'loadLocalClassList' not in m.names() and 'stock_resume' not in m.names(),
           'the Labels page opens our Artists page and asks no stock class')
    expect(shown(m) == ['Columbia', 'ECM', 'Philips'], f'one row per label, sorted by name ({shown(m)})')
    expect(('widget_set_text_utf8', m.widgets['label_title'], 'Labels') in calls, 'the title is "Labels"')
    expect(('widget_set_tr_text', m.widgets['vs_label6'], 'Search Labels') in calls, 'the card\'s Search row says Search Labels')
    m.click('btn_more')
    expect(vis(m, 'vs_item6') == (1, 1) and vis(m, 'vs_item4') == (0, 0), 'the "..." card: Search Labels and Name, no Show group')
    m.calls = []
    m.click('vs_item6', count=40000000)
    expect(('window_open', 'm1plus_search') in m.calls, 'Search Labels opens the Search page')
    m = machine()
    m.call(open_, a0=P.AR_LABELS, count=40000000)

    # a tap: the label's albums, its name as the title, no Search, no Cover Flow
    m.calls = []
    m.call(PSYMS['ar_open'], a0=0, count=40000000)
    expect(('window_open', 'm1plus_albums') in m.calls and not [c for c in m.calls if c[0] == 'loadAlbumList' and c[1] != O['CLASS_ALBUMS']],
           'a tap on a label opens the Albums page on the library albums')
    expect(('widget_set_text_utf8', m.widgets['label_title'], 'Columbia') in m.calls, 'the title is the label')
    vh = [c[3] for c in m.calls if c[0] == 'widget_resize' and c[1] == m.view]
    pushed = [c[2] for c in m.calls if c[0] == '_deque_push_back']
    expect([m.read_cstr(m.word(r + O['REC_ALBUM'])) for r in pushed] == ['Bitches Brew', 'Kind of Blue'] and vh and vh[-1] == TOPL + 2 * O['SG_HDR_H'] + 2 * ROWH,
           f'the label\'s two albums as a list, in the library order, Jazz Hits (no label) and Pastel Blues (Philips) left out, under their B and K headers ({vh[-1:]}, {TOPL}, {O['SG_HDR_H']}, {ROWH})')
    expect(m.props.get((m.widgets['btn_coverflow'], 'visible')) == 0 and m.props.get((m.widgets['btn_coverflow'], 'sensitive')) == 0,
           'no Cover Flow button (hidden and insensitive)')
    m.click('btn_more')
    expect(vis(m, 'vs_item6') == (0, 0) and vis(m, 'vs_item1') == (1, 1), 'the "..." card has no Search row (hidden and insensitive); the Artist order stays')
    m.call(PSYMS['m1_on_back'], count=200000)
    # the second row (Kind of Blue) opens library row 2 (getAllAlbum: Bitches Brew 0, Jazz Hits 1, Kind of Blue 2, Pastel Blues 3)
    y = SCREEN_Y0 + TOPL + 2 * O['SG_HDR_H'] + ROWH + 10   # (the window's top, the title block, the count line and pills, the two headers, the first row)
    m.calls = []
    m.touch('down', 100, y, 1000, fn='al_on_down'); calls = list(m.calls)
    m.touch('up', 100, y, 1080, fn='al_on_up', count=40000000); m.calls = calls + m.calls
    expect(('navigator_to_with_context', 'albuminfo_page', O['CLASS_ALBUMS'], 2) in m.calls,
           f'a tap on Kind of Blue opens library album row 2 ({[c for c in m.calls if c[0].startswith("navigator")]})')
    m.call(PSYMS['al_on_destroy'], count=2000000)
    m.call(PSYMS['ar_on_destroy'], count=2000000)

    # the label's folder (/mnt/mmc/Labels/<label>, any case): its logo and about text under the title, the rows below them
    LD = '/mnt/mmc/Labels'
    def with_folder(logo=True, folder=True, about=b'Founded  in 1887.\nHome of Miles Davis, Bob Dylan and many more artists of every kind.'):
        mm = machine()
        mm.load_image = 0   # (images decode)
        mm.listing[LD] = [('.', 4), ('COLUMBIA', 4), ('Philips', 8)]
        if folder: mm.listing[LD + '/COLUMBIA'] = [('About.TXT', 8)] + ([('logo.png', 8)] if logo else [])
        if about is not None: mm.fs[LD + '/COLUMBIA/About.TXT'] = about
        mm.images['file://' + LD + '/COLUMBIA/logo.png'] = (4, 2, bytes([200, 0, 0, 255]) * 8)
        mm.call(open_, a0=P.AR_LABELS, count=40000000)
        mm.calls = []
        mm.call(PSYMS['ar_open'], a0=0, count=40000000)
        return mm
    def paint(mm, off):
        mm.canvas = mm.alloc(0x80); mm.oy_canvas = mm.canvas
        ev = mm.paint_event()
        mm.setword(mm.canvas + O['CANVAS_OY'], SCREEN_Y0 & 0xffffffff)
        mm.texts.clear(); mm.blits.clear()
        mm.setword(mm.sv + SC_YOFF, off)
        mm.call(PSYMS['al_on_paint'], a0=0, a1=ev, count=400000000)
        return list(mm.blits), list(mm.texts)
    LOGO, PITCH, GAP = O['AL_LB_LOGO'], O['AL_LB_PITCH'], O['AL_LB_GAP']
    m = with_folder()
    base = TOPL + 2 * O['SG_HDR_H'] + 2 * ROWH
    vh = [c[3] for c in m.calls if c[0] == 'widget_resize' and c[1] == m.view]
    blits, texts = paint(m, 0)
    logo = [b for b in blits if tuple(b[2]) == (O['SG_TITLE_X'], FOLDER, LOGO, LOGO)]
    about = [(t, r) for t, r in texts if r[0] == O['SG_TITLE_X'] and r[2] == O['SG_TITLE_W'] and r[1] >= FOLDER + LOGO]
    joined = ' '.join(t.strip() for t, r in about)
    expect(logo and 'file://' + LD + '/COLUMBIA/logo.png' in m.loads, f'the logo, found in any case, fitted at the title\'s left under the pills ({blits[:3]})')
    expect(about and joined.startswith('Founded in 1887. Home of Miles Davis') and about[0][1][1] == FOLDER + LOGO + GAP
           and all(b[1][1] - a[1][1] == PITCH for a, b in zip(about, about[1:])),
           f'the about text under the logo (the harness measures no width: one line), its newline and double space one space ({about})')
    expect(vh and vh[-1] == base + LOGO + GAP + len(about) * PITCH + GAP, f'the rows move down by the logo and the text ({vh[-1:]}, {base})')
    blits, texts = paint(m, FOLDER + 40)
    expect(any(tuple(b[1]) == (0, 40, LOGO, LOGO - 40) for b in blits) and not [t for t, r in texts if r[1] < 0], 'scrolled: the logo cut at the top, no text line drawn above the window')
    m.call(PSYMS['al_on_destroy'], count=2000000)
    expect(any(c[0] == 'bitmap_destroy' for c in m.calls), 'closing frees the logo')
    m.call(PSYMS['ar_on_destroy'], count=2000000)
    for what, kw, h in (('no logo', dict(logo=False), None), ('no folder', dict(folder=False), 0)):
        mm = with_folder(**kw)
        vh = [c[3] for c in mm.calls if c[0] == 'widget_resize' and c[1] == mm.view]
        blits, texts = paint(mm, 0)
        if h is None:
            n = len([t for t, r in texts if r[0] == O['SG_TITLE_X'] and r[2] == O['SG_TITLE_W'] and r[1] >= FOLDER])
            expect(n == 1 and vh[-1] == base + n * PITCH + GAP and not [b for b in blits if tuple(b[2][2:]) == (LOGO, LOGO)],
                   f'no logo: the text right under the pills ({n}, {vh[-1:]})')
        else:
            expect(vh[-1] == base and not [b for b in blits if tuple(b[2][2:]) == (LOGO, LOGO)], 'no folder: the page as before')

    # a label of no library album: the page says No albums
    m = machine()
    m.call(open_, a0=P.AR_LABELS, count=40000000)
    m.calls = []
    m.call(PSYMS['ar_open'], a0=1, count=40000000)
    expect(('window_open', 'm1plus_albums') in m.calls and ('widget_set_text_utf8', m.widgets['label_title'], 'ECM') in m.calls
           and any(c[0] == 'widget_set_tr_text' and c[2] == 'No albums' for c in m.calls), 'a label no library album has: the page says No albums')

    # no table: No labels
    m = machine(table=False)
    m.call(open_, a0=P.AR_LABELS, count=40000000)
    said = [c[2] for c in m.calls if c[0] == 'widget_set_tr_text' and c[1] == m.widgets['label_status']]
    expect(said[-1:] == ['No labels'] and shown(m) == [], f'no labels read yet: the page says No labels ({said})')


SECTIONS = [artists_tests, scoped_albums_tests, scoped_nextalbum_tests, scoped_pills_tests, scoped_sort_tests, genre_composer_tests, index_tests, sort_tests, name_order_tests, source_tests, source_photo_tests, scoped_head_tests, reread_tests, split_tests, split_cache_tests, split_cache_perf_tests, split_lookup_tests, album_names_tests, artist_names_tests, groups_parse_tests, sect_order_tests, sections_classify_tests, sections_scope_tests, sect_stamp_tests, sections_members_tests, sections_perf_tests, split_liner_tests, split_liner_perf_tests, label_page_tests]
