"""Now Playing's playlist chips (patch/npchips.c, tools/mod_nowplaying.py chip_layout, docs/modules/nowplaying.md "Playlist chips"): a row under a smaller cover with the
recent playlists (picker_recent, then the list's order) as chips and a "+" that opens the picker. A tap adds the playing song (the stock row add: checkPlayListExist, getPlayListMaxId,
addPlayList) and checks the chip; a tap on a checked chip removes it from that playlist alone (one DELETE through toolsUpdateDbTable). The row and the smaller cover are only there for
a local song with at least one playlist; podcasts, audiobooks, server tracks and streams keep the stock layout."""
import importlib.util, math, os, sys
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)
import mod_nowplaying as mn


def np_module():
    """test/pod/nowplaying.py's machine, loaded as test/patch.py loads it."""
    mod = sys.modules.get('podtest_nowplaying')
    if mod is None:
        spec = importlib.util.spec_from_file_location('podtest_nowplaying', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'nowplaying.py'))
        mod = importlib.util.module_from_spec(spec)
        sys.modules['podtest_nowplaying'] = mod
        spec.loader.exec_module(mod)
    return mod


RECENT = '/mnt/data/m1plus/playlists-recent'
CHIPS = [f'np_chip{i}' for i in range(mn.CHIP_N)] + ['np_chip_add']
LISTS = [(1, 'Road Trip'), (2, 'Late Night'), (3, 'Focus'), (4, 'Sunday Morning Coffee And Long Walks')]
SONG = dict(title='Song', artist='A', album='B', path="/mnt/mmc/a/it's.flac", name="it's.flac", rid=7)


def machine(NP, lists=LISTS, recent=None, song=SONG, chips=True):
    m = NP.NowMachine(); m.page(); m.src(0)
    m.widget('img_np_shadow')
    if chips:
        m.widget('np_chips')
        for n in CHIPS: m.widget(n); m.px[m.widget(n + '_t')] = mn.CHIP_PX
    m.playlists = []
    for pid, name in lists:
        r = m.record(album='', artist='', title=name, rid=pid); m.setword(r + O['REC_DISC'], pid); m.playlists.append(r)
    if recent is not None: m.fs[RECENT] = recent
    if song is not None:
        m.song = m.record(**song); m.setword(m.song + O['REC_CUE_START'], 0); m.play([m.song], 0)
    else:
        m.play([], -1)
    m.watch[PSYMS['picker_open_one']] = 'picker_open_one'
    return m


def shown(m): return m.props.get((m.widgets['np_chips'], 'visible')) == 1 and m.props.get((m.widgets['np_chips'], 'sensitive')) == 1
def hidden(m): return m.props.get((m.widgets['np_chips'], 'visible'), 0) == 0 and m.props.get((m.widgets['np_chips'], 'sensitive'), 0) == 0


def run(ctx):
    expect = ctx.expect
    NP = np_module()
    from awtk_text import Ttf, StbText
    raw = os.path.join(WORK, 'rootfs', 'release/assets/default/raw')
    ttf = Ttf(os.path.join(raw, 'fonts', 'default.ttf'))
    ms = lambda t, px: StbText(ttf, px).layout(t)[1] if t else 0
    NP.NowMachine.measure_px = staticmethod(ms)
    measure = lambda t: math.ceil(ms(t, mn.CHIP_PX))
    C = lambda m, i: m.widgets[CHIPS[i]]
    T = lambda m, i: m.widgets[CHIPS[i] + '_t']

    # ------------------------------------------------------------------ the constants are shared
    expect((mn.CHIP_ART, mn.CHIP_ART_X, mn.CHIP_N, mn.CHIP_X0, mn.CHIP_X1, mn.CHIP_PAD, mn.CHIP_GAP, mn.CHIP_MIN, mn.CHIP_MAX, mn.CHIP_ADD_W, mn.CHIP_H, mn.CHIP_PILL_H, mn.SHADOW_PAD)
           == tuple(O[k] for k in ('NC_ART', 'NC_ART_X', 'NC_N', 'NC_X0', 'NC_X1', 'NC_PAD', 'NC_GAP', 'NC_MIN', 'NC_MAX', 'NC_ADD_W', 'NC_H', 'NC_PILL_H', 'NC_SHADOW_PAD'))
           and mn.CHIP_N == 3 and mn.ART_Y + mn.CHIP_ART <= mn.CHIP_Y and mn.CHIP_Y + mn.CHIP_H <= mn.DOTS[1] and mn.CHIP_H >= 44 and mn.CHIP_ADD_W >= 44,
           'the chip constants are the payload\'s; the row fits between the smaller cover and the page dots with 44 px targets')

    # ------------------------------------------------------------------ shown: recent first, then the list's order; the cover is smaller
    m = machine(NP, recent=b'3\n1\n'); m.init()
    names, plus = mn.chip_layout(['Focus', 'Road Trip', 'Late Night'], measure)
    expect(shown(m), 'a local song and playlists: the row is shown (visible and sensitive)')
    got = [(m.props.get((C(m, i), 'x')), m.props.get((C(m, i), 'w')), m.label(CHIPS[i] + '_t')) for i in range(len(names))]
    expect(got == [(x, w, t) for x, w, t in names], f'the chips are the recent playlists, then the list\'s order, laid out as chip_layout ({got} vs {names})')
    expect(all(m.props.get((T(m, i), 'w')) == names[i][1] for i in range(len(names))), 'each pill is as wide as its chip')
    expect(m.props.get((C(m, mn.CHIP_N), 'x')) == plus and m.props.get((C(m, mn.CHIP_N), 'visible')) != 0, f'the + chip follows the last name ({plus})')
    for i in range(len(names), mn.CHIP_N): expect(m.props.get((C(m, i), 'visible')) == 0 and m.props.get((C(m, i), 'sensitive')) == 0, f'chip {i} has no room: hidden and insensitive')
    art, sh = m.widgets['img_playcover'], m.widgets['img_np_shadow']
    expect((m.props.get((art, 'x')), m.props.get((art, 'y')), m.props.get((art, 'w')), m.props.get((art, 'h'))) == (mn.CHIP_ART_X, mn.ART_Y, mn.CHIP_ART, mn.CHIP_ART),
           'the cover is CHIP_ART px, centred, at the same top')
    expect((m.props.get((sh, 'x')), m.props.get((sh, 'y')), m.props.get((sh, 'w'))) == (mn.CHIP_ART_X - mn.SHADOW_PAD, mn.ART_Y - mn.SHADOW_PAD, mn.CHIP_ART + 2 * mn.SHADOW_PAD)
           and ('image_base_set_image', sh, 'np_shadow_s') in m.calls, 'the shadow follows with its own picture')
    expect(not any(c[0] == 'widget_set_style' and c[1] in (T(m, 0), T(m, 1)) and c[2] == 'normal:bg_color' and c[3] == O['NC_ON_BG'] for c in m.calls), 'the song is in none of them: no chip is checked')
    ci = pod.DATA['CLASSINFO'][0]
    expect(m.calls.count(('loadLocalClassList', O['CLASS_PLAYLISTS'])) == 1, 'one playlist query at the start')
    # the corners at the smaller size
    ev = m.alloc(0x40); m.u.mem_write(ev, bytes(0x40)); m.setword(ev + O['EVENT_PAINT_CANVAS'], 0x7000a000)
    m.fills = []; m.call(PSYMS['np_on_art_paint'], a0=0, a1=ev, count=2000000)
    expect(m.fills and max(f[1] for f in m.fills) == mn.CHIP_ART - 1 and max(f[2] for f in m.fills) == mn.CHIP_ART - 1, 'the corners are painted at the smaller size')

    # the browsing record the stock query changes is put back
    m = machine(NP); m.setword(pod.DATA['G_CLASS_TYPE'][0], 0xf001); m.setword(ci, 0x1234); m.setword(ci + 4, 55); m.u.mem_write(pod.DATA['NAV_TITLE'][0], b'Songs\0')
    m.clobber_load = True; m.init()
    expect(m.word(pod.DATA['G_CLASS_TYPE'][0]) == 0xf001 and m.word(ci) == 0x1234 and m.word(ci + 4) == 55 and m.read_cstr(pod.DATA['NAV_TITLE'][0]) == 'Songs',
           'the browsing class, classinfo[0..1] and the navigation title are as they were')
    got = [m.label(CHIPS[i] + '_t') for i in range(mn.CHIP_N) if m.props.get((C(m, i), 'visible')) != 0]
    expect(got[0] == 'Road Trip', f'no recent file: the list\'s order ({got})')

    # a long name is cut with "..." to fit CHIP_MAX
    m = machine(NP, recent=b'4\n'); m.init()
    names, plus = mn.chip_layout([LISTS[3][1], 'Road Trip', 'Late Night'], measure)
    expect(m.label('np_chip0_t') == names[0][2] and names[0][2].endswith('...') and m.props.get((C(m, 0), 'w')) == mn.CHIP_MAX, f'a long name ends in "..." ({names[0]})')

    # ------------------------------------------------------------------ checked: the song in a playlist, again on a track change
    m = machine(NP, recent=b'1\n2\n'); m.pl_rows = [(101, 2, SONG['path'], 'Song')]; m.init()
    on = lambda m, i: [c[3] for c in m.calls if c[0] == 'widget_set_style' and c[1] == T(m, i) and c[2] == 'normal:bg_color']
    expect(on(m, 1)[-1:] == [O['NC_ON_BG']] and on(m, 0)[-1:] == [O['NC_OFF_BG']], 'the chip of a playlist the song is in is checked')
    m.calls = []; m.tick()
    expect(not any(c[0] in ('checkPlayListExist', 'loadLocalClassList') for c in m.calls), 'the same track: no query on a tick')
    other = m.record(title='Other', path='/mnt/mmc/a/2.flac', name='2.flac', rid=8); m.play([other], 0); m.calls = []; m.tick()
    expect(on(m, 1)[-1:] == [O['NC_OFF_BG']] and sum(c[0] == 'checkPlayListExist' for c in m.calls) == 2, 'a track change: membership is read again (one check per chip)')

    # ------------------------------------------------------------------ tap: add, then undo
    m = machine(NP, recent=b'1\n2\n'); m.pl_rows = [(150, 9, '/x.flac', 'x')]; m.init(); m.calls = []
    m.click('np_chip1')
    add = [c for c in m.calls if c[0] == 'addPlayList']
    expect(add == [('addPlayList', 151, 2, SONG['path'], 'Song')], f'a tap adds the song to that playlist with the next row id ({add})')
    expect(on(m, 1)[-1:] == [O['NC_ON_BG']] and m.fs.get(RECENT) == b'2\n1\n', f'the chip is checked and the playlist is the newest recent one ({m.fs.get(RECENT)!r})')
    expect(m.props.get((C(m, 0), 'x')) == mn.CHIP_X0 and m.label('np_chip0_t') == 'Road Trip', 'the chips keep their order while the page is up')
    m.calls = []; m.click('np_chip1')
    sql = [c for c in m.calls if c[0] == 'toolsUpdateDbTable']
    want = ("delete from playlist where id > 100 and cd_num=2 and filename='it''s.flac' and fileurl='/mnt/mmc/a/it''s.flac' and time=0 and time_end=0")
    expect(sql == [('toolsUpdateDbTable', '/mnt/data/database.db', want)], f'a tap on a checked chip removes the song from that playlist alone ({sql})')
    expect(on(m, 1)[-1:] == [O['NC_OFF_BG']] and not [r for r in m.pl_rows if r[1] == 2], 'and the chip is unchecked')
    m.update_fails = True; m.calls = []; m.click('np_chip1')
    expect(on(m, 1)[-1:] == [O['NC_ON_BG']], 'added again')
    m.calls = []; m.click('np_chip1')
    expect(not on(m, 1) and [r for r in m.pl_rows if r[1] == 2], 'a failed remove leaves the chip checked')
    # a track change no tick has seen yet: the tap reads the new song's membership first
    m = machine(NP, recent=b'1\n2\n'); m.pl_rows = [(101, 2, SONG['path'], 'Song')]; m.init()
    other = m.record(title='Other', path='/mnt/mmc/a/2.flac', name='2.flac', rid=8); m.play([other], 0); m.calls = []
    m.click('np_chip1')
    add = [c for c in m.calls if c[0] == 'addPlayList']
    expect(add == [('addPlayList', 102, 2, '/mnt/mmc/a/2.flac', 'Other')] and on(m, 1)[-1:] == [O['NC_ON_BG']] and not any(c[0] == 'toolsUpdateDbTable' for c in m.calls),
           f'the stale check of the last song does not turn the tap into a remove: the new song is added and the chip checked ({add})')
    # a delete that ran but matched no row: the chip shows the song's real membership
    m = machine(NP, recent=b'1\n2\n'); m.pl_rows = [(101, 2, SONG['path'], 'Song')]; m.init(); m.delete_matches_none = True; m.calls = []
    m.click('np_chip1')
    expect(any(c[0] == 'toolsUpdateDbTable' for c in m.calls) and on(m, 1)[-1:] != [O['NC_OFF_BG']] and [r for r in m.pl_rows if r[1] == 2],
           'a remove that took no row out leaves the chip checked (membership is read after the delete)')
    m = machine(NP, recent=b'1\n2\n'); m.init()
    # the + chip opens the picker on the playing song
    m.calls = []; m.click('np_chip_add')
    expect(('picker_open_one', O['CLASS_ALL_SONGS']) in m.calls, 'the + chip opens the picker on the playing song')
    m.calls = []; m.fire(O['EVT_WINDOW_TO_FG'], NP.WIN)
    expect(m.calls.count(('loadLocalClassList', O['CLASS_PLAYLISTS'])) == 1, 'back in front: the playlists are read again')

    # ------------------------------------------------------------------ hidden: the stock layout
    cases = [('a podcast episode', dict(SONG, path='/mnt/mmc/Podcasts/Show/1.mp3')), ('an audiobook part', dict(SONG, path='/mnt/mmc/Audiobooks/Book/1.mp3')),
             ('a stream', dict(SONG, path='http://x/s.mp3')), ('a server track', dict(SONG, rid=-5))]
    for what, song in cases:
        m = machine(NP, song=song); m.sbtrack = {-5: 'tr1'}; m.init()
        expect(hidden(m) and not any(c[0] == 'widget_resize' and c[1] == m.widgets['img_playcover'] for c in m.calls), f'{what}: no row, the cover as stock')
    m = machine(NP, lists=[]); m.init()
    expect(hidden(m), 'no playlists: no row')
    m = machine(NP, song=None); m.init()
    expect(hidden(m), 'nothing playing: no row')
    m = machine(NP, chips=False); m.init()
    expect(not any(c[0] == 'widget_resize' for c in m.calls) and not any(c == ('loadLocalClassList', O['CLASS_PLAYLISTS']) for c in m.calls), 'a page without the row: nothing changes')
    # shown, then an episode plays: the row goes and the cover is back
    m = machine(NP); m.init(); m.play([m.record(**dict(SONG, path='/mnt/mmc/Podcasts/Show/1.mp3'))], 0); m.calls = []; m.tick()
    art = m.widgets['img_playcover']
    expect(hidden(m) and (m.props.get((art, 'x')), m.props.get((art, 'w'))) == (mn.ART_X, mn.ART) and ('image_base_set_image', m.widgets['img_np_shadow'], 'np_shadow') in m.calls,
           'the row hides and the cover and shadow are as stock when the track stops applying')
