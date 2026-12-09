"""Settings > Network Services > Play On (patch/castpage.c, docs/modules/cast.md): the page that picks where the music plays. This Player, then the renderers a search found, a grey status line and Search Again.
The search (patch/castdisc.c cd_*) and the engine (patch/cast.c cast_*) are modelled here: the test scripts their answers and records every call; the page runs for real under the emulator."""
import os
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)
import awtk_ui

UI = os.path.join(WORK, 'rootfs', 'release/assets/default/raw/ui/m1plus_cast.bin') if WORK else None
CAST = ('cd_start', 'cd_state', 'cd_count', 'cd_get', 'cd_cancel', 'cast_begin', 'cast_end', 'cast_active', 'cast_name', 'cast_status', 'cast_why')
NAME, CTL, DEV = 64, 160, 64 + 160 + 160 + 160   # struct cast_dev: name[64], control[160], loc[160], volume[160]
ROOM = ('Living Room', 'http://192.168.1.20:49152/upnp/control/rendertransport1', 'http://192.168.1.20:49152/description.xml')
KITCHEN = ('Kitchen', 'http://192.168.1.31:59152/upnp/control/AVTransport1', 'http://192.168.1.31:59152/desc.xml')
OFFICE = ('Office WiiM', 'http://192.168.1.40:49152/upnp/control/rendertransport1', 'http://192.168.1.40:49152/desc.xml')


def U(s): return s.encode('utf-8').decode('latin-1')   # a text as read_cstr gives it back


class CM(Machine):
    """The search and the engine as the page sees them. cd: 0 idle, 1 searching, 2 done (devs readable); active: the (name, control) being cast to, or None; status / why: cast_status / cast_why."""
    def __init__(self, net=1, devs=(), cd=0):
        super().__init__()
        self.net, self.devs, self.cd = net, list(devs), cd
        self.active, self.status, self.why, self.refuse = None, 0, 0, False
        self.name_buf = self.alloc(NAME)
        for n in CAST: self.handlers[PSYMS[n]] = n

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address)
        if name not in CAST: return super()._hook(u, address, size, _)
        a0, a1 = (u.reg_read(r) for r in (UC_MIPS_REG_A0, UC_MIPS_REG_A1))
        ret = 0
        if name == 'cd_start':
            if self.cd != 1: self.cd, ret = 1, 1
            self.calls.append((name,) if ret else ('cd_start_refused',))
        elif name == 'cd_state': ret = self.cd
        elif name == 'cd_count': ret = len(self.devs) if self.cd == 2 else 0
        elif name == 'cd_get':
            if self.cd == 2 and 0 <= a0 < len(self.devs):
                d = self.devs[a0]
                self.u.mem_write(a1, d[0].encode().ljust(NAME, b'\0') + d[1].encode().ljust(CTL, b'\0') + d[2].encode().ljust(CTL, b'\0') + bytes(CTL)); ret = 1
        elif name == 'cd_cancel':
            self.calls.append((name,))
            if self.cd == 2: self.cd = 0   # done results dropped; a running search ends later (the test sets cd 0)
        elif name == 'cast_begin':
            nm, ctl = self.read_cstr(a0), self.read_cstr(a0 + NAME)
            self.calls.append((name, nm, ctl))
            if ctl and self.net > 0 and not self.refuse: self.active, self.status, self.why, ret = (nm, ctl), 1, 0, 1
        elif name == 'cast_end':
            self.calls.append((name, a0))
            if self.active: self.active, self.status, self.why = None, 2 if a0 else 0, a0
        elif name == 'cast_active': ret = int(self.active is not None)
        elif name == 'cast_name':
            self.u.mem_write(self.name_buf, (self.active[0] if self.active else '').encode() + b'\0'); ret = self.name_buf
        elif name == 'cast_status': ret = self.status
        elif name == 'cast_why': ret = self.why
        u.reg_write(UC_MIPS_REG_V0, ret & 0xffffffff); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))

    def seen(self, *names): return [c for c in self.calls if c[0] in names]

    def last(self, call, name, k=2):
        v = [c[k] for c in self.calls if c[0] == call and c[1] == self.widgets[name]]
        return v[-1] if v else None

    def tick(self):
        """The page's 200 ms timer fires."""
        cb = [c[1] for c in self.calls if c[0] == 'timer_add' and c[2] == 200] or [getattr(self, 'tick_cb', 0)]
        assert cb[-1], 'no 200 ms timer'
        self.tick_cb = cb[-1]
        self.calls = []
        self.call(cb[-1], a0=0, count=6000000)

    def checks(self): return [self.last('widget_set_visible', f'pod_check{i}') for i in range(9)]
    def rows(self): return [self.last('widget_set_visible', f'pod_row{i}') for i in range(1, 9)]
    def labels(self): return [self.last('widget_set_text_utf8', f'pod_label{i}') for i in range(1, 9)]
    def note(self): return (self.last('widget_set_visible', 'pod_note0'), self.last('widget_set_text_utf8', 'pod_note0_t'))
    def again(self): return self.last('widget_set_visible', 'pod_row9')


def asset():
    return awtk_ui.parse(open(UI, 'rb').read())


def page(net=1, devs=(), cd=0, active=None):
    """The page opened from its Network Services row; the widgets are the asset's, each row's hairline its own."""
    m = CM(net=net, devs=devs, cd=cd)
    m.active = active
    if active: m.status = 1
    for w in asset().walk():
        if w.name and w.name != 'pod_hair': Machine.widget(m, w.name)
    for i in range(10): m.lookups[(m.widgets[f'pod_row{i}'], 'pod_hair')] = m.alloc(0x80)
    m.hairs = [m.lookups[(m.widgets[f'pod_row{i}'], 'pod_hair')] for i in range(10)]
    row = m.alloc(12)
    m.setword(row, m.cstr('pod_row4')); m.setword(row + 4, pod_pages.ACT_CAST); m.setword(row + 8, pod_pages.CAST_PAGE_INDEX)
    m.call(PSYMS['on_row'], a0=row, count=8000000)
    return m


def page_tests(ctx):
    """The page's rows, the Network Services row that opens it, the texts and the asset's names."""
    expect, P = ctx.expect, pod_pages
    CP, NP = P.CAST_PAGE, P.NETSERVICE_PAGE
    expect((CP.key, CP.title, CP.kind) == ('m1plus_cast', 'Play On', 'cards') and P.PAGES[P.CAST_PAGE_INDEX] is CP and P.PAGE_ORDER[-1] == 'm1plus_cast', 'the page: m1plus_cast, titled Play On, the last of PAGE_ORDER')
    expect([(r.label, r.action, r.arg) for r in CP.rows] == [('This Player', P.ACT_CASTSET, 0)] + [('', P.ACT_CASTSET, i) for i in range(1, 9)] + [('Search Again', P.ACT_CASTSEARCH, 0)],
           'This Player, eight renderer rows (arg 1 .. 8), Search Again')
    expect([P.row_kind(r) for r in CP.rows] == ['check'] * 9 + ['plain'], 'nine check rows and a plain Search Again')
    notes = [x for x in CP.layout if isinstance(x, P.Note)]
    expect(len(notes) == 1 and CP.layout.index(notes[0]) == 9 and notes[0].text == 'Searching…', 'one status note between the card and Search Again')
    expect([getattr(x, 'start_hidden', False) for x in CP.layout] == [False] + [True] * 10, 'only This Player shows in the asset')
    expect((P.ACT_CAST, P.ACT_CASTSET, P.ACT_CASTSEARCH) == (194, 195, 196) and P.ACT_CAST in P.VALUE_ACTIONS and P.ACT_CASTSET in P.CHECK_ACTIONS and P.VALUE_INIT[P.ACT_CAST] == 'This Player', 'the action ids; Play On is a value row')
    r = NP.rows[-1]
    expect((r.label, r.action, r.arg) == ('Play On', P.ACT_CAST, P.CAST_PAGE_INDEX) and P.row_kind(r) == 'value' and NP.layout[-2] is P.GAP, 'Network Services: Play On in a card of its own, last')
    import pod_i18n, mod_icons
    keys = ('Play On', 'This Player', 'Searching…', 'No speakers found', 'Wi-Fi is off', 'Stopped: lost %s', 'Search Again')
    expect(all(all(pod_i18n.TEXT[k][loc] for loc in pod_i18n.LOCALES) for k in keys) and len(pod_i18n.LOCALES) == 13, 'every text has a translation in all 13 languages')
    expect(all(pod_i18n.TEXT['Stopped: lost %s'][loc].count('%s') == 1 for loc in pod_i18n.LOCALES), 'the lost line keeps its %s in every language')
    expect(mod_icons.CARD_GLYPHS['Play On'] == 'monitor-speaker', 'the Play On row\'s glyph')
    names = [w.name for w in asset().walk() if w.name]
    want = [f'pod_row{i}' for i in range(10)] + [f'pod_check{i}' for i in range(9)] + [f'pod_label{i}' for i in range(10)] + ['pod_note0', 'pod_note0_t']
    expect(all(n in names for n in want) and not any(n.startswith('pod_check') and n not in want for n in names), 'the widget names: pod_row0 .. 9, pod_check0 .. 8, pod_note0')
    hid = {w.name for w in asset().walk() if w.get('visible') == 'false'}
    expect(all(f'pod_row{i}' in hid for i in range(1, 10)) and 'pod_note0' in hid and 'pod_row0' not in hid, 'the renderer rows, the note and Search Again are hidden in the asset')


def run_tests(ctx):
    """Opening searches, the results become rows, a tap casts, This Player stops, Search Again, Wi-Fi off, the page leaving."""
    expect = ctx.expect
    m = page()
    expect(m.seen('cd_start') == [('cd_start',)] and m.checks()[0] == 1 and m.rows() == [0] * 8, f'open with Wi-Fi: a search starts, This Player checked, no renderer rows ({m.checks()}, {m.rows()})')
    expect(m.note() == (1, m.tr('Searching…')) and m.again() == 0, f'the note says Searching…, no Search Again ({m.note()}, {m.again()})')
    expect(any(c[0] == 'timer_add' and c[2] == 200 for c in m.calls), 'a 200 ms timer')
    m.devs, m.cd = [ROOM, KITCHEN], 2
    m.tick()
    expect(m.rows()[:2] == [1, 1] and m.rows()[2:] == [0] * 6 and m.labels()[:2] == [U('Living Room'), U('Kitchen')], f'the search done: two renderer rows ({m.rows()}, {m.labels()})')
    expect(m.checks()[:3] == [1, 0, 0] and m.note()[0] == 0 and m.again() == 1, f'This Player still checked, the note hidden, Search Again shown ({m.checks()}, {m.note()})')
    expect(m.last('widget_set_visible', 'pod_row1') == 1 and [c for c in m.calls if c[0] == 'widget_set_sensitive' and c[1] == m.widgets['pod_row1']][-1][2] == 1, 'a shown renderer row takes the tap')
    hv = [[c[2] for c in m.calls if c[0] == 'widget_set_visible' and c[1] == h] for h in m.hairs[:3]]
    expect([v[-1] if v else None for v in hv] == [1, 1, 0], f'the hairlines: under This Player and Living Room, not under the last row ({hv})')
    m.calls = []; m.click('pod_row2')
    expect(m.seen('cast_begin') == [('cast_begin', 'Kitchen', KITCHEN[1])], f'a tap on Kitchen: cast_begin with that renderer ({m.seen("cast_begin")})')
    expect(m.checks()[:3] == [0, 0, 1], f'the check moves to Kitchen ({m.checks()})')
    m.calls = []; m.click('pod_row2')
    expect(not m.seen('cast_begin', 'cast_end'), 'Kitchen again: nothing')
    m.calls = []; m.click('pod_row1')
    expect(m.seen('cast_begin') == [('cast_begin', 'Living Room', ROOM[1])] and m.checks()[:3] == [0, 1, 0], 'another renderer: cast_begin with it, the check follows')
    m.calls = []; m.click('pod_row0')
    expect(m.seen('cast_end') == [('cast_end', 0)] and m.checks()[:3] == [1, 0, 0], 'This Player: cast_end(0), the check back on This Player')
    m.calls = []; m.click('pod_row0')
    expect(not m.seen('cast_end', 'cast_begin'), 'This Player while not casting: nothing')
    # Search Again
    m.calls = []; m.click('pod_row9')
    expect(m.seen('cd_start') == [('cd_start',)] and m.note() == (1, m.tr('Searching…')) and m.again() == 0, f'Search Again: a new search, Searching…, the row hidden ({m.note()})')
    m.devs, m.cd = [], 2
    m.tick()
    expect(m.rows() == [0] * 8 and m.note() == (1, m.tr('No speakers found')) and m.again() == 1, f'nothing found: No speakers found ({m.note()})')
    # a refused cast leaves the check
    m = page(devs=[ROOM], cd=0)
    m.cd = 2; m.tick(); m.refuse = True
    m.calls = []; m.click('pod_row1')
    expect(m.seen('cast_begin') and m.active is None and m.checks()[:2] == [1, 0], 'cast_begin refused: This Player stays checked')
    # the renderer being cast to stays a row when a later search does not find it; the lost line
    m = page(active=KITCHEN[:2])
    expect(m.checks()[0] == 0, 'casting when the page opens: This Player not checked')
    m2 = page()
    m2.devs, m2.cd = [KITCHEN], 2; m2.tick()
    m2.calls = []; m2.click('pod_row1')
    expect(m2.active == KITCHEN[:2], 'casting to Kitchen')
    m2.devs = [ROOM]
    m2.calls = []; m2.click('pod_row9'); m2.cd = 2; m2.tick()
    expect(m2.labels()[:2] == [U('Kitchen'), U('Living Room')] and m2.checks()[:3] == [0, 1, 0] and m2.rows()[:3] == [1, 1, 0], f'the renderer cast to stays the first row while casting ({m2.labels()}, {m2.checks()})')
    m2.active, m2.status, m2.why = None, 2, 2
    m2.tick()
    expect(m2.note() == (1, m2.tr('Stopped: lost %s').replace('%s', 'Kitchen')) and m2.checks()[0] == 1 and m2.labels()[0] == U('Living Room'), f'the renderer failed: Stopped: lost Kitchen, This Player checked ({m2.note()})')
    # Wi-Fi off
    m = page(net=0)
    expect(not m.seen('cd_start') and m.note() == (1, m.tr('Wi-Fi is off')) and m.again() == 0 and m.rows() == [0] * 8 and m.checks()[0] == 1, f'Wi-Fi off: no search, Wi-Fi is off, no Search Again ({m.note()}, {m.again()})')
    m.tick()
    expect(not m.seen('cd_start'), 'the timer starts no search while Wi-Fi is off')
    # leaving: the search is cancelled; back in front it runs again
    m = page()
    m.calls = []; m.fire(O['EVT_WINDOW_TO_BG'])
    expect(m.seen('cd_cancel') == [('cd_cancel',)] and m.seen('timer_remove'), 'to the background: the search cancelled, the timer removed')
    m.calls = []; m.fire(O['EVT_WINDOW_TO_FG'])
    expect(not m.seen('cd_start') and any(c[0] == 'timer_add' and c[2] == 200 for c in m.calls), 'back in front while the cancelled search ends: the timer again, no start yet')
    m.cd = 0; m.tick()
    expect(m.seen('cd_start') == [('cd_start',)], 'the old search ended: the next tick starts a new one')
    m.cd = 2; m.devs = [ROOM]; m.tick()
    m.calls = []; m.fire(O['EVT_WINDOW_TO_BG'])
    expect(m.seen('cd_cancel'), 'to the background when done: cancelled too (the results dropped)')
    m.calls = []; m.fire(O['EVT_WINDOW_TO_FG'])
    expect(not m.seen('cd_start'), 'back in front after a finished search: no new one')
    m.calls = []
    fn, arg = m.bound[(m.window, O['EVT_DESTROY'])]
    m.call(fn, a0=arg, count=4000000)
    expect(m.seen('cd_cancel') and m.seen('timer_remove'), 'the window destroyed: the search cancelled, the timer removed')


def netservice_tests(ctx):
    """The Network Services row's value: This Player, or the renderer being cast to."""
    expect, P = ctx.expect, pod_pages
    for active, want in ((None, 'This Player'), (KITCHEN[:2], 'Kitchen')):
        m = CM()
        m.active = active
        m.widgets.update({n: 0x30000000 + 0x100 * i for i, n in enumerate(['btn_return', 'btn_backtoplayer'] + [f'{k}{i}' for k in ('pod_row', 'pod_label', 'pod_value', 'pod_check', 'pod_switch') for i in range(5)])})
        r = m.alloc(12)
        m.setword(r, m.cstr('pod_row0')); m.setword(r + 4, P.ACT_PAGE); m.setword(r + 8, P.NETSERVICE_PAGE_INDEX)
        m.call(PSYMS['on_row'], a0=r, count=8000000)
        expect(m.last('widget_set_text_utf8', 'pod_value4') == (m.tr(want) if active is None else U(want)), f'casting {active}: the row says {want} ({m.last("widget_set_text_utf8", "pod_value4")})')
        expect(not m.seen('cd_start', 'cast_begin', 'cast_end'), 'the Network Services page starts nothing')


SECTIONS = [page_tests, run_tests, netservice_tests]
