"""Favourite Albums (patch/favalbums.c, docs/modules/favalbums.md): the list file (round trip, newest first, the cap, NOCASE matching, malformed
lines skipped, a missing or bad file, atomic writes, a failed write), the library check (rekey: the artist follows the library row, albums the
library lacks are absent), the Albums page's Show setting, and the Home shelf (its asset, the tiles, a tap, hidden and insensitive when nothing shows)."""
import os
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

FAV, FAV_TMP = '/mnt/data/m1plus/favourite-albums', '/mnt/data/m1plus/favourite-albums.tmp'
SHOW, SHOW_TMP = '/mnt/data/m1plus/albums-show', '/mnt/data/m1plus/albums-show.tmp'
FA_MAX, FA_STR = O['FA_MAX'], O['FA_STR']


def writes(m, tmp=FAV_TMP): return [c for c in m.calls if c[0] == 'write' and c[1] == tmp]


def has(m, album): return m.call(PSYMS['favalbums_has'], a0=m.cstr(album), count=40000000)


def toggle(m, album, artist=''):
    r = m.call(PSYMS['favalbums_toggle'], a0=m.cstr(album), a1=m.cstr(artist), count=200000000)
    return r - (1 << 32) if r >= 1 << 31 else r


def listed(m):
    """The list as favalbums_load reads it: (album, artist) pairs, newest first."""
    l = m.call(PSYMS['favalbums_load'], count=200000000)
    if not l: return None
    n = m.call(PSYMS['favalbums_count'], a0=l)
    out = [(m.read_cstr(m.call(PSYMS['favalbums_album'], a0=l, a1=i)), m.read_cstr(m.call(PSYMS['favalbums_artist'], a0=l, a1=i))) for i in range(n)]
    m.call(PSYMS['favalbums_free'], a0=l)
    return out


def storage_tests(ctx):
    expect = ctx.expect
    expect(FA_MAX >= 500 and FA_STR >= 128, f'room for {FA_MAX} albums of {FA_STR - 1} bytes')
    # no file: nothing is a favourite, reading writes nothing
    m = Machine()
    expect(has(m, 'Kind of Blue') == 0 and listed(m) == [] and FAV not in m.fs and not writes(m), 'no file: an empty list, nothing written')
    # a toggle adds, newest first, one atomic write each
    expect(toggle(m, 'Kind of Blue', 'Miles Davis') == 1, 'a new album is added (1)')
    expect(m.fs.get(FAV) == b'Kind of Blue\tMiles Davis\n' and len(writes(m)) == 1 and ('rename', FAV_TMP, FAV) in m.calls, f'one line, written through the temp file ({m.fs.get(FAV)})')
    expect(toggle(m, 'Dummy', 'Portishead') == 1 and m.fs[FAV] == b'Dummy\tPortishead\nKind of Blue\tMiles Davis\n', 'the newest first')
    expect(has(m, 'kind OF blue') == 1 and has(m, 'Kind of Blu') == 0 and has(m, '') == 0, 'matched by title, ASCII case aside')
    expect(listed(m) == [('Dummy', 'Portishead'), ('Kind of Blue', 'Miles Davis')], 'the list reads back')
    # a toggle of a favourite (any case) removes it
    expect(toggle(m, 'KIND OF BLUE', 'Someone') == 0 and m.fs[FAV] == b'Dummy\tPortishead\n', f'a favourite is removed (0) ({m.fs[FAV]})')
    expect(toggle(m, 'Dummy') == 0 and m.fs[FAV] == b'' and has(m, 'Dummy') == 0, 'the last one goes: an empty file')
    # nothing to key: refused, nothing written
    m = Machine()
    expect(toggle(m, '', 'A') == -1 and FAV not in m.fs and not writes(m), 'an empty title writes nothing')
    # control bytes become spaces, a long title is cut on a character boundary, an empty artist is kept
    m = Machine()
    long = 'é' * 100
    expect(toggle(m, 'A\tB\nC', 'X\tY') == 1 and m.fs[FAV] == b'A B C\tX Y\n', f'tabs and newlines become spaces ({m.fs[FAV]})')
    expect(toggle(m, long, '') == 1, 'a long title is added')
    line = m.fs[FAV].split(b'\n')[0]
    expect(line == ('é' * ((FA_STR - 1) // 2)).encode() + b'\t', f'cut to {FA_STR - 1} bytes on a character boundary ({len(line)})')
    expect(has(m, long) == 1 and toggle(m, long) == 0, 'the long title matches its cut entry and toggles it off')
    # the cap: the oldest goes
    m = Machine()
    m.fs[FAV] = b''.join(f'Album {i}\tArtist {i}\n'.encode() for i in range(FA_MAX))
    expect(toggle(m, 'New', 'One') == 1, 'a full list takes a new album')
    lines = m.fs[FAV].split(b'\n')[:-1]
    expect(len(lines) == FA_MAX and lines[0] == b'New\tOne' and lines[-1] == f'Album {FA_MAX - 2}\tArtist {FA_MAX - 2}'.encode(), f'{FA_MAX} kept, the oldest dropped')
    # malformed lines are skipped, a duplicate keeps the first, the next write cleans the file
    m = Machine()
    m.fs[FAV] = b'Good\tOne\nno tab\n\n\tNo title\nCtl\x01\tX\nTwo\tTabs\tHere\ngood\tDup\n' + b'L' * FA_STR + b'\tlong\nLast\tNo newline'
    expect(listed(m) == [('Good', 'One'), ('Last', 'No newline')], f'bad lines skipped, a last line without a newline taken ({listed(m)})')
    expect(has(m, 'GOOD') == 1 and has(m, 'no tab') == 0 and not writes(m), 'reading writes nothing')
    expect(toggle(m, 'Third', 'T') == 1 and m.fs[FAV] == b'Third\tT\nGood\tOne\nLast\tNo newline\n', f'the next write keeps only the good lines ({m.fs[FAV]})')
    # a binary file: no crash, an empty list
    m = Machine()
    m.fs[FAV] = bytes(range(256)) * 4
    expect(listed(m) == [] and has(m, 'x') == 0, 'a binary file reads as an empty list')
    # a failed write: -1, the file as it was
    m = Machine()
    m.fs[FAV] = b'Good\tOne\n'
    m.fail.add(('rename', FAV))
    expect(toggle(m, 'Other', 'X') == -1 and m.fs[FAV] == b'Good\tOne\n', 'a failed write returns -1 and leaves the file')


def rekey_tests(ctx):
    """The library check (patch/homecover.c's scan hands its album list over): an entry's artist becomes its library row's (the cover key's), an
    entry the library lacks is absent until a toggle adds it again."""
    expect = ctx.expect
    m = Machine()
    m.fs[FAV] = b'Kind of Blue\tWrong Artist\nGone Album\tNobody\nDummy\tPortishead\n'
    present = lambda a: m.call(PSYMS['favalbums_present'], a0=m.cstr(a), count=4000000)
    expect(present('Gone Album') == 1 and present('Kind of Blue') == 1, 'before the library is read every entry counts as there')
    rows = [m.record(album='kind of blue', artist='Miles Davis', rid=1), m.record(album='Dummy', artist='Portishead', rid=2),
            m.record(album='Unknown Album', artist='', rid=-1), m.record(album='Other', artist='X', rid=3)]
    m.call(PSYMS['favalbums_rekey'], a0=m.new_deque(rows), count=200000000)
    expect(m.fs[FAV] == b'Kind of Blue\tMiles Davis\nGone Album\tNobody\nDummy\tPortishead\n' and len(writes(m)) == 1, f'the artist follows the library row, one write ({m.fs[FAV]})')
    expect(present('Gone Album') == 0 and present('KIND OF BLUE') == 1 and present('Dummy') == 1 and present('Other') == 1, 'an entry the library lacks is absent')
    m.call(PSYMS['favalbums_rekey'], a0=m.new_deque(rows), count=200000000)
    expect(not writes(m), 'nothing changed: nothing written')
    expect(toggle(m, 'Gone Album', 'Nobody') == 0 and toggle(m, 'Gone Album', 'Nobody') == 1 and present('Gone Album') == 1, 'added again from an album page: there')


def show_tests(ctx):
    """The Albums page's Show setting: "1" favourites only, anything else (or no file) every album."""
    expect = ctx.expect
    m = Machine()
    show = lambda: m.call(PSYMS['favalbums_show'])
    expect(show() == 0 and SHOW not in m.fs, 'no file: every album')
    expect(m.call(PSYMS['favalbums_set_show'], a0=1) == 1 and m.fs[SHOW] == b'1\n' and writes(m, SHOW_TMP) and show() == 1, 'set: written atomically')
    expect(m.call(PSYMS['favalbums_set_show'], a0=0) == 0 and m.fs[SHOW] == b'0\n' and show() == 0, 'cleared')
    for bad in (b'x', b'11', b''):
        m.fs[SHOW] = bad
        expect(show() == 0, f'{bad}: every album')


def filter_tests(ctx):
    """The Albums page's Show filter (patch/albums.c, the "..." card's Favorites row, slot 7): offered on the library's page alone; a tap saves the setting and shows only the
    favourites the library has, in the page's order, grid and list; a tap opens the album's library row; nothing to show: "No favorite albums"."""
    expect = ctx.expect
    AL = sibling('albums')
    favs = b'Gamma\tZed\nalpha\tZed\nNot In Library\tNobody\n'
    def mk(fav=favs, show=None, list_mode=True):
        m = AL.sort_machine(list_mode=list_mode, **{AL.SORT_FILE: b'0\n'})
        if fav is not None: m.fs[FAV] = fav
        if show is not None: m.fs[SHOW] = show
        AL.open_grid(m)
        return m
    def grid_titles(m):
        _, texts = AL.settle(m)
        t, _ = AL.grid_texts(m, texts)
        return sorted(t, key=lambda k: (t[k][1], t[k][0]))
    card = lambda m: m.widgets['vs_card']
    m = mk()
    expect(AL.shown(m) == ['Alpha', 'beta', 'Delta', 'Epsilon', 'Gamma'] and SHOW not in m.fs, 'no setting: every album')
    m.click('btn_more')
    expect(vis(m, 'vs_item7') == (1, 1) and m.props.get((card(m), 'style:normal:bg_image')) == 'vs_glass8', 'the library\'s card offers the Favorites row: the eight-row glass')
    m.calls = []; m.click('vs_item7')
    star = [c[2] for c in m.calls if c[0] == 'image_base_set_image' and c[1] == m.widgets['vs_glyph7']]
    expect(m.fs.get(SHOW) == b'1\n' and AL.shown(m) == ['Alpha', 'Gamma'] and vis(m, 'vs_card') == (0, 0),
           f'a tap saves the filter and shows the favourites the library has, in the page\'s order ({AL.shown(m)})')
    expect(star == ['pod_ic_vsfaved'], f'the row\'s star is filled while the filter is on ({star})')
    calls = AL.tap_at(m, 100, AL.TOP + AL.ROW + 10)
    expect(('navigator_to_with_context', 'albuminfo_page', O['CLASS_ALBUMS'], 2) in calls, 'a tap on the second row (Gamma) opens its library row 2')
    m.click('btn_more'); m.calls = []; m.click('vs_item7')
    star = [c[2] for c in m.calls if c[0] == 'image_base_set_image' and c[1] == m.widgets['vs_glyph7']]
    expect(m.fs.get(SHOW) == b'0\n' and len(AL.shown(m)) == 5 and star == ['pod_ic_vsfav'], f'a second tap: every album again, the outline star ({star})')
    # the saved setting at open, both modes
    m = mk(show=b'1\n')
    expect(AL.shown(m) == ['Alpha', 'Gamma'], f'list: the favourites at open ({AL.shown(m)})')
    m = mk(show=b'1\n', list_mode=False)
    expect(grid_titles(m) == ['Alpha', 'Gamma'], f'grid: the favourites at open ({grid_titles(m)})')
    # back on the page: the list read again
    m = mk(show=b'1\n'); m.fs[FAV] = b'Delta\tThe Xu\n' + favs
    fired(m, 'al_on_fg')
    expect(AL.shown(m) == ['Alpha', 'Delta', 'Gamma'], f'a favourite added elsewhere shows at foreground ({AL.shown(m)})')
    # nothing to show
    for fav in (None, b'', b'Not In Library\tNobody\n'):
        m = AL.sort_machine(**{AL.SORT_FILE: b'0\n'}); m.fs[SHOW] = b'1\n'
        if fav is not None: m.fs[FAV] = fav
        calls = AL.open_grid(m)
        said = ('widget_set_text_utf8', m.widgets['label_status'], 'No favorite albums') in calls
        expect(said and vis(m, 'label_status')[0] and AL.shown(m) == [], f'{fav!r}: no favourites shown, the status says so')
    # a source's page: no Favorites row, every album
    m = AL.fake_albums_machine(6, grid=False); m.fs[SHOW] = b'1\n'; m.fs[FAV] = b'Fake Album 1\tFake Artist 1\n'
    m.call(PSYMS['albums_open_src'], a0=m.fake_src, a1=0, count=20000000); m.click('btn_more')
    expect(vis(m, 'vs_item7') == (0, 0) and AL.content_h(m) == AL.TOP + 6 * AL.ROW, 'a source\'s page: no Favorites row, its albums unfiltered')


def filter_asset_tests(ctx):
    expect = ctx.expect
    tree = awtk_ui.parse(open(os.path.join(WORK, 'rootfs', 'release/assets/default/raw/ui/m1plus_albums.bin'), 'rb').read())
    lab, g = tree.find('vs_label7'), tree.find('vs_glyph7')
    expect(lab is not None and lab.get('tr_text') == 'Favorites' and g is not None and g.get('image') == 'pod_ic_vsfav', 'the Albums card\'s slot 7 is Favorites, with the star')
    png = os.path.join(WORK, 'rootfs', 'release/assets/default/raw/images/xx')
    expect(all(os.path.exists(os.path.join(png, n + '.png')) for n in ('vs_glass8', 'pod_ic_vsfav', 'pod_ic_vsfaved')), 'the eight-row glass and both stars are built')
    ink = {n: open(os.path.join(png, n + '.png'), 'rb').read() for n in ('pod_ic_vsfav', 'pod_ic_vsfaved')}
    expect(ink['pod_ic_vsfav'] != ink['pod_ic_vsfaved'], 'the filled star is not the outline')


SECTIONS = [storage_tests, rekey_tests, show_tests, filter_tests, filter_asset_tests]
