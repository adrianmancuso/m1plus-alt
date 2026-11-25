"""The Favorite Albums shelf of the menu's Home instance (patch/favalbums.c, tools/pod_ui.py shelf(FS_NAMES), docs/modules/favalbums.md): the asset, the
shelf placed below Recently Played, the newest favourites first (at most SH_TILES), the albums the library lacks left out, hidden and insensitive when
nothing shows, a tap opening the album through the Albums grid's sequence, the refresh when Home is in front again, and a missing widget falling back to
the plain menu. The machine is the Recently Played shelf's (test/pod/recent.py ST) with the second shelf added."""
import os, struct
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

recent = sibling('recent')
ST, ALBUMS, ents, cut = recent.ST, recent.ALBUMS, recent.ents, recent.cut
FAV = '/mnt/data/m1plus/favourite-albums'
EVT_FG, EVT_BG = O['EVT_WINDOW_TO_FG'], O['EVT_WINDOW_TO_BG']
SH_TILES, SH_TOP = O['SH_TILES'], O['SH_TOP']
ROW_H = recent.ROW_H


def favs(*idx): return b''.join(f'{ALBUMS[i][1]}\t{ALBUMS[i][0]}\n'.encode() for i in idx)


class FS(ST):
    """The menu with both shelves: [rows..., pod_shelf, pod_favshelf, pod_pad]."""

    def __init__(self, fav=None, entries=None, start=True, **kw):
        super().__init__(entries, start=False, **kw)
        self.fsh = self.widget(self.zv, 0, 0, pod_ui.SH_W, recent.SH_H3, self.sv, emitter=True)
        self.u.mem_write(self.fsh + 0x24, struct.pack('<H', 0x1))     # the asset's: enabled, hidden, insensitive
        self.fhead = self.widget(self.zv, pod_ui.SH_HEAD_X, pod_ui.SH_HEAD_TOP, pod_ui.SH_HEAD_W, pod_ui.SH_HEAD_H, self.fsh)
        self.u.mem_write(self.fhead + 0x24, struct.pack('<H', 0x5))
        self.flab = [self.widget(self.zv, 0, 0, 10, 10, self.fsh) for _ in range(2)]
        for lab in self.flab: self.u.mem_write(lab + 0x24, struct.pack('<H', 0x1))
        self.kids(self.fsh, [self.fhead] + self.flab)
        self.kids(self.sv, self.rows + [self.shelf, self.fsh, self.pad])
        self.widgets.update(dict(zip(pod_ui.FS_NAMES, [self.fsh, self.fhead] + self.flab)))
        if fav is not None: self.fs[FAV] = fav
        self.arrange(); self.relayout()
        if start: self.fstart()

    def fstart(self, both=False):
        self.calls = []
        if both: self.call(PSYMS['recent_start'], a0=self.root, count=8000000)
        self.call(PSYMS['favshelf_start'], a0=self.root, count=8000000)
        self.relayout()
        calls = list(self.calls)
        if self.is_shown(self.fsh): self.setword(self.sv + 0x84, max(0, self.vh() - 430))
        return calls

    def fs_up(self): return self.is_shown(self.fsh)
    def fs_hidden(self): return self.flags(self.fsh) & 12 == 0     # neither visible nor sensitive

    def fpaint(self):
        e = self.alloc(0x40); self.u.mem_write(e, bytes(0x40)); self.setword(e + O['EVENT_PAINT_CANVAS'], 0x22220000)
        self.blits.clear(); self.texts.clear(); self.measures.clear(); self.text_styles.clear()
        self.call(PSYMS['fs_on_paint'], a0=0, a1=e, count=40000000)
        return list(self.blits), list(self.texts)

    def titles(self):
        """The albums one paint draws, by cell."""
        _, texts = self.fpaint()
        by = {(r[0], r[1]): s for s, r in texts}
        return [by[k] for k in ((recent.tile_x(i), recent.cell_y(i) + recent.TITLE_OFF) for i in range(SH_TILES)) if k in by]

    def fsy(self, c): return O['HOME_PAD'] + self.y_of(self.fsh) - self.yoff() + c

    def fticks(self, limit=12):
        self.call(PSYMS['fs_first'], count=40000000)
        n = 1
        while self.call(PSYMS['fs_tick'], count=40000000) == O['RET_REPEAT'] and n < limit: n += 1


def lib(m, idx):
    """The stock album list: ALBUMS[i] for i in idx, rows 0.. in that order."""
    m.showlist = [m.record(album=ALBUMS[i][1], artist=ALBUMS[i][0], path=f'/mnt/mmc/{ALBUMS[i][0]}/{ALBUMS[i][1]}/1.flac', rid=k + 1) for k, i in enumerate(idx)]


def asset_tests(ctx):
    expect = ctx.expect
    menu = os.path.join(WORK, 'rootfs', 'release/assets/default/raw', 'ui', 'm1plus_menu.bin')
    tree = awtk_ui.parse(open(menu, 'rb').read())
    sv = next(w for w in tree.walk() if w.name == 'pod_scrollview')
    kids = [c.name for c in sv.children]
    expect(kids[-4:] == ['pod_daily', 'pod_shelf', 'pod_favshelf', 'pod_pad'], f'the favourites\' shelf follows Recently Played, before the spacer ({kids[-4:]})')
    sh = sv.find('pod_favshelf')
    expect((sh.w, sh.h) == (pod_ui.SH_W, pod_ui.SH_HMAX) and sh.get('visible') == 'false' and sh.get('sensitive') == 'false', 'pod_favshelf: the shelf\'s size, hidden and insensitive')
    expect([c.name for c in sh.children] == list(pod_ui.FS_NAMES[1:]), f'the header and the two style labels ({[c.name for c in sh.children]})')
    head = sh.find('pod_fs_head')
    expect(head.type == 'hscroll_label' and head.get('sensitive') == 'false' and 'Favorite Albums' in str(head.props), 'the header: "Favorite Albums", insensitive')
    expect(all(sh.find(n).get('visible') == 'false' and sh.find(n).get('sensitive') == 'false' for n in pod_ui.FS_NAMES[2:]), 'the style labels are hidden and insensitive')


def shelf_tests(ctx):
    expect = ctx.expect
    # no file, an empty file: hidden and insensitive, the menu as it was
    for fav in (None, b'', b'garbage without a tab\n'):
        m = FS(fav)
        expect(m.fs_hidden() and m.vh() == 8 * ROW_H, f'{fav!r}: no shelf, nothing moved ({m.flags(m.fsh):#x}, {m.vh()})')
    # three favourites: shown, newest first, below the rows
    m = FS(favs(2, 0, 1))
    expect(m.fs_up() and m.y_of(m.fsh) == 8 * ROW_H and m.vh() == 8 * ROW_H + recent.SH_H2, f'shown below the rows, two rows of covers ({m.y_of(m.fsh)}, {m.vh()})')
    expect(m.titles() == [cut(ALBUMS[i][1]) for i in (2, 0, 1)], f'the newest first ({m.titles()})')
    expect(m.text_styles[:3] == ['pod_fs_title'] * 3, 'the texts in the shelf\'s own styles')
    # at most SH_TILES
    m = FS(favs(*range(8)))
    expect(len(m.titles()) == SH_TILES and m.vh() == 8 * ROW_H + recent.SH_H3, f'at most {SH_TILES} albums ({len(m.titles())})')
    # below Recently Played when both show
    m = FS(favs(0), entries=ents(3), start=False); m.fstart(both=True)
    expect(m.shelf_up() and m.fs_up() and m.y_of(m.fsh) == m.y_of(m.shelf) + recent.SH_H2 and m.vh() == 8 * ROW_H + recent.SH_H2 + recent.SH_H1,
           f'under the Recently Played shelf ({m.y_of(m.shelf)}, {m.y_of(m.fsh)}, {m.vh()})')
    # the covers: one per tick, none in paint, the album row's key
    m = FS(favs(0, 1))
    k = recent.album_key(*ALBUMS[0]); m.cover(*ALBUMS[0])
    blits, _ = m.fpaint()
    expect(blits == [] and not [c for c in m.calls if c[0] in ('widget_load_image', 'bitmap_create_ex')], 'paint decodes nothing')
    m.call(PSYMS['fs_first'], count=40000000)
    expect(('widget_load_image', 'file://' + art_file(k)) in m.calls and len(m.bitmaps) == 1, 'the one-shot makes the first cover from the Cover Flow cache file of artist + album')
    m.fticks()
    expect(len(m.bitmaps) == 2, f'the ticks make the rest (the second has no file: the placeholder) ({len(m.bitmaps)})')
    blits, _ = m.fpaint()
    expect(len(blits) == 2, f'and paint draws the cover and the placeholder ({len(blits)})')
    # the library check: absent favourites are left out; none left: hidden
    m = FS(favs(0, 1, 2))
    lib(m, [1, 3])
    m.call(PSYMS['favalbums_rekey'], a0=m.new_deque(list(m.showlist)), count=200000000); m.relayout()
    expect(m.fs_up() and m.titles() == [cut(ALBUMS[1][1])], f'only the favourites the library has ({m.titles()})')
    lib(m, [3])
    m.call(PSYMS['favalbums_rekey'], a0=m.new_deque(list(m.showlist)), count=200000000); m.relayout()
    expect(m.fs_hidden() and m.vh() == 8 * ROW_H, 'nothing the library has: hidden and insensitive')
    # the refresh when Home is in front again
    m = FS(favs(0))
    m.fire(EVT_BG); m.fs[FAV] = favs(3, 0); m.fire(EVT_FG); m.relayout()
    expect(m.titles() == [cut(ALBUMS[i][1]) for i in (3, 0)], f'to-foreground reads the list again ({m.titles()})')
    m.fire(EVT_BG); m.fs[FAV] = b''; m.fire(EVT_FG); m.relayout()
    expect(m.fs_hidden() and m.vh() == 8 * ROW_H, 'the last favourite removed: hidden again')
    # a tap opens the album's library row
    m = FS(favs(2, 0))
    lib(m, [4, 0, 2])
    m.calls = []
    m.tap(recent.cx(0), m.fsy(SH_TOP + 48))
    expect(m.opened() == [(O['CLASS_ALBUMS'], 2)], f'the first tile opens its stock row ({m.opened()})')
    m.tap(recent.cx(1), m.fsy(SH_TOP + 48))
    expect(m.opened() == [(O['CLASS_ALBUMS'], 1)], f'the second tile too ({m.opened()})')
    lib(m, [4])
    m.tap(recent.cx(0), m.fsy(SH_TOP + 48))
    expect(m.opened() == [], 'an album gone from the library: nothing opens')
    # a missing widget: nothing hooked, nothing shown
    for gone in pod_ui.FS_NAMES[0:1] + pod_ui.FS_NAMES[2:] + ('pod_scrollview',):
        m = FS(favs(0, 1), start=False); m.widgets.pop(gone); calls = m.fstart()
        hooked = [c for c in calls if c[0] in ('widget_on', 'timer_add')]
        expect(not hooked and not m.fs_up() and m.vh() == 8 * ROW_H, f'no {gone}: no handler, no timer, no shelf ({hooked})')


SECTIONS = [asset_tests, shelf_tests]
