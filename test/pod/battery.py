"""Battery Percentage (patch/battery.c, docs/modules/battery.md "The percentage"): the one hook at show_sysbar_face's call of get_battery_capacity (0x5450f8), run against the
mocked stock function; the Settings switch; the hidden label in the status bar and both pull-down bars and the layout it makes."""
import os, struct
import paths
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)
import cdefs

DEFS = cdefs.defines(os.path.join(ROOT, 'patch', 'battery.h'), strings=True)
FILE, GAUGE, KILL = DEFS['BP_FILE'], DEFS['BP_GAUGE'], '/mnt/mmc/m1plus-off'
LABEL, LABEL_DD, LABEL_LK = DEFS['BP_LABEL'], DEFS['BP_LABEL_DD'], DEFS['BP_LABEL_LK']
STOCK_CAP = 40


class BM(Machine):
    COUNT = True   # the instruction count (icount) the cost tests read


def machine(setting=b'1\n', gauge=b'87\n', labels=True, cap=STOCK_CAP, w=32, lock=False):
    """A machine with the status bar's label and the pull-down's twin (width w at +8, a parent at +0x44: the right group, itself in a container with the battery outline and fill),
    with lock=True the lock screen's label too (its parent the time block, the gauge beside it), the setting file, the gauge file and stock's capacity. m.surf[name]: the handles."""
    m = BM()
    m.mem_geometry = True
    m.stock_cap = cap
    m.surf = {}
    if setting is not None: m.fs[FILE] = setting
    if gauge is not None: m.fs[GAUGE] = gauge
    if labels:
        for name in (LABEL, LABEL_DD) + ((LABEL_LK,) if lock else ()):
            cont = m.alloc(0x80)
            group = cont if name == LABEL_LK else m.alloc(0x80)   # the lock screen's label is a child of the time block itself
            if group != cont: m.setword(group + DEFS['BP_W_PARENT'], cont)
            h = m.widget(name); m.setword(h + DEFS['BP_W_W'], 32 if name == LABEL_LK else w); m.setword(h + DEFS['BP_W_H'], 16 if name == LABEL_LK else 30); m.setword(h + DEFS['BP_W_PARENT'], group)
            img, pg = m.alloc(0x80), m.alloc(0x80)
            m.lookups[(cont, DEFS['BP_IMG'])], m.lookups[(cont, DEFS['BP_PGBAR'])] = img, pg
            m.surf[name] = {'lab': h, 'group': group, 'cont': cont, 'img': img, 'pg': pg}
    for k in ('POWER_EXT', 'POWER_USBSTATE', 'POWER_FLAG', 'USBDAC_CHARGEFLAG'): m.setword(pod.DATA[k][0], 0)   # on battery (the demo's data starts with its own values)
    bar = m.alloc(0x80); m.setword(pod.DATA['SYSTEM_BAR'][0], bar)
    return m


def tick(m):
    return m.call(PSYMS['bp_capacity'], count=200000)


def power(m): return m.s32(pod.DATA['POWER_CAPACITY'][0])


def texts(m): return [(c[1], c[2]) for c in m.calls if c[0] == 'widget_set_text_utf8']


def vis_calls(m): return [(c[1], c[2]) for c in m.calls if c[0] == 'widget_set_visible']


def run(ctx):
    expect = ctx.expect
    stock_demo = stock_demo_bytes()
    built = built_demo_bytes()
    w = lambda b, a: struct.unpack_from('<I', b, pod.fileoff(b, a))[0]
    P = pod_pages

    # 1. The hook: one call-site word, everything around it stock's.
    site = pod.BATTERY_SITE
    expect(site == 0x5450f8 and w(stock_demo, site) == 0x0320f809 and w(built, site) >> 26 == 3 and (w(built, site) & 0x3ffffff) << 2 == PSYMS['bp_capacity'],
           'the build replaced stock\'s `jalr t9` (get_battery_capacity) at 0x5450f8 by `jal bp_capacity`')
    expect(all(w(stock_demo, a) == old and (a == site or w(built, a) == old) for a, old, _ in pod.BATTERY_PINS),
           'every pinned word (show_sysbar_face, get_battery_capacity, the widget_t fields) is stock\'s in the stock demo and unchanged in the build, but the site')
    expect(w(built, 0x5450fc) == 0 and w(built, 0x5450f0) == 0x8fbc0010 and w(built, 0x545104) == 0x8fbc0010, 'the delay slot is still a nop and $gp is still reloaded from the stack after the call')
    expect(MANIFEST['hook_battery'] == {'addr': site, 'target': PSYMS['bp_capacity']}, 'the manifest records the hook')
    expect(pod.DATA['POWER_CAPACITY'][0] == 0xa059ec and pod.FUNCTIONS['get_battery_capacity'][2] == 0x4e6dd8, 'power_capacity and get_battery_capacity are the pinned addresses')
    expect(DEFS['BP_W_W'] == 8 and DEFS['BP_W_H'] == 0xc and DEFS['BP_W_PARENT'] == 0x44 and DEFS['BP_FILE'] == '/mnt/data/m1plus/battery-percentage'
           and DEFS['BP_GAUGE'] == '/sys/class/power_supply/battery/capacity', 'the widget_t offsets and the two files')

    # 2. Off (the default): stock's value, no label touched, no gauge read.
    for setting in (None, b'0\n', b'x', b''):
        m = machine(setting=setting)
        v = tick(m)
        expect(v == STOCK_CAP and power(m) == STOCK_CAP and texts(m) == [] and vis_calls(m) == []
               and ('open', GAUGE, 0) not in m.calls and not any(c[0] == 'widget_lookup' for c in m.calls),
               f'setting {setting!r}: stock\'s capacity ({STOCK_CAP}) returned and left in power_capacity, no label touched, no lookup, the gauge not read')
    m = machine(setting=None); tick(m); m.calls = []; tick(m)
    expect(m.names() == ['get_battery_capacity', 'access'] and m.icount < 400, f'off, steady state: stock\'s function and the kill switch test only ({m.names()}, {m.icount} instructions)')

    # 3. On with a valid gauge: the real percentage, in power_capacity and the return value; the label shows "N%".
    for text, pct in ((b'87\n', 87), (b'87', 87), (b'0\n', 0), (b'5\n', 5), (b'6\n', 6), (b'10\n', 10), (b'99\n', 99), (b'100\n', 100), (b'007\n', 7)):
        m = machine(gauge=text)
        v = tick(m)
        want = f'{pct}%'
        stored = 0 if pct <= DEFS['BP_LOW'] else pct   # on battery, at most BP_LOW: 0, stock's red bar_lowpower
        expect(v == stored and power(m) == stored and [t for _, t in texts(m)] == [want, want] and all(a for _, a in vis_calls(m)) and len(vis_calls(m)) == 2,
               f'on, gauge {text!r}: {stored} returned and stored, "{want}" shown in the bar\'s label and the pull-down\'s ({texts(m)})')
    m = machine(gauge=b'87\n'); tick(m)
    expect(('open', GAUGE, 0) in m.calls and ('access', KILL) in m.calls and m.calls.index(('access', KILL)) > m.calls.index(('get_battery_capacity',)),
           'stock\'s function runs first, then the kill switch is tested, then the gauge read')
    # the label fits its text: the widths the build measured, the group asked to lay out again when the width changed
    import pod_ui
    w2, w3, w4 = pod_ui.pct_widths(os.path.join(WORK, 'rootfs', pod_ui.PCT_FONT))
    built = cdefs.defines(os.path.join(BUILD, 'stock.h'), ['BP_W2', 'BP_W3', 'BP_W4'])   # written by the build (pod.py)
    expect([built['BP_W2'], built['BP_W3'], built['BP_W4']] == [w2, w3, w4], f'the payload\'s widths are the build\'s measure ({w2}, {w3}, {w4})')
    for text, want in ((b'5\n', w2), (b'87\n', w3), (b'100\n', w4)):
        m = machine(gauge=text, w=0)
        tick(m)
        lab = m.widgets[LABEL]
        rs = [c for c in m.calls if c[0] == 'widget_resize' and c[1] == lab]
        expect(rs == [('widget_resize', lab, want, 30)] and ('widget_set_need_relayout_children', m.surf[LABEL]['group']) in m.calls and m.word(lab + 8) == want,
               f'gauge {text!r}: the label is resized to {want} px (its height kept) and its parent relaid out')
        m.calls = []; tick(m)
        expect(not any(c[0] in ('widget_resize', 'widget_set_need_relayout_children') for c in m.calls), 'an unchanged width asks for no resize and no layout')
    # charging: stock's animation (a +10 counter in power_capacity) is replaced by the gauge's value on every tick, the picture logic is not touched
    m = machine(gauge=b'63\n', cap=70); tick(m)
    expect(power(m) == 63, 'charging (stock leaves its animation value): the real percentage is stored')
    # low battery: 5% or less on battery, or stock's own bucket 0, is stored as 0 (red); a charging picture keeps the real value
    ext, usb, flag, dac = (pod.DATA[k][0] for k in ('POWER_EXT', 'POWER_USBSTATE', 'POWER_FLAG', 'USBDAC_CHARGEFLAG'))
    for text, cap, want in ((b'6\n', 40, 6), (b'5\n', 40, 0), (b'1\n', 40, 0), (b'30\n', 0, 0), (b'30\n', 40, 30)):
        m = machine(gauge=text, cap=cap); v = tick(m)
        expect(v == want and power(m) == want, f'on battery, gauge {text!r}, stock bucket {cap}: {want} stored ({power(m)})')
    for text, cap, want in ((b'3\n', 40, 3), (b'1\n', 0, 1), (b'30\n', 0, 30)):
        m = machine(gauge=text, cap=cap); m.setword(ext, 1)   # external power, USB state not 2: stock draws the charging picture
        v = tick(m)
        expect(v == want and power(m) == want, f'charging (stock draws bar_charge), gauge {text!r}, stock bucket {cap}: the real value {want} stored ({power(m)})')
    m = machine(gauge=b'3\n'); m.setword(ext, 1); m.setword(usb, 2); m.u.mem_write(flag, b'\x01')
    expect(tick(m) == 0 and power(m) == 0, 'external power but stock\'s test falls through to the low / normal picture: 3% is stored as 0')
    m = machine(gauge=b'3\n'); m.setword(ext, 1); m.setword(usb, 2); m.u.mem_write(flag, b'\x01'); m.setword(dac, 1)
    expect(tick(m) == 3 and power(m) == 3, 'external power with the DAC charge flag set: the charging picture, the real value')

    # 4. On, but no valid gauge: stock's value; the label hidden (and not shown before: nothing to hide)
    for text in (None, b'', b'\n', b'abc', b'101\n', b'-5\n', b'+5\n', b'12x\n', b'1234\n', b' 50\n', b'5 0\n', b'50\n50\n', b'1.5\n', b'0x10\n'):
        m = machine(gauge=text)
        v = tick(m)
        expect(v == STOCK_CAP and power(m) == STOCK_CAP and texts(m) == [] and vis_calls(m) == [], f'on, gauge {text!r}: stock\'s capacity, no label shown')
    m = machine(gauge=b'87\n'); tick(m)
    m.fs[GAUGE] = b'garbage'; m.calls = []
    v = tick(m)
    expect(v == STOCK_CAP and power(m) == STOCK_CAP and sorted(vis_calls(m)) == sorted([(m.widgets[LABEL], 0), (m.widgets[LABEL_DD], 0)])
           and sorted((c[1], c[2]) for c in m.calls if c[0] == 'widget_set_sensitive') == sorted([(m.widgets[LABEL], 0), (m.widgets[LABEL_DD], 0)]),
           'the gauge goes bad after a good reading: stock\'s value again and both labels hidden (visible and sensitive off)')
    m.calls = []; tick(m)
    expect(not any(c[0] == 'widget_lookup' for c in m.calls), 'and once hidden nothing is looked up again')
    # kill switch
    m = machine(gauge=b'87\n'); tick(m)
    m.present.add(KILL); m.calls = []
    v = tick(m)
    expect(v == STOCK_CAP and power(m) == STOCK_CAP and len(vis_calls(m)) == 2 and not any(a for _, a in vis_calls(m)) and ('open', GAUGE, 0) not in m.calls,
           '/mnt/mmc/m1plus-off: stock\'s value, the labels hidden, the gauge not read')
    m = machine(gauge=b'87\n'); m.present.add(KILL)
    expect(tick(m) == STOCK_CAP and vis_calls(m) == [] and ('open', FILE, 0) not in m.calls, 'the kill switch from the start: stock, nothing touched, the setting not even read')
    # no label widgets (an asset from another build): the value is still the real one, nothing else happens
    m = machine(gauge=b'87\n', labels=False)
    expect(tick(m) == 87 and power(m) == 87 and texts(m) == [], 'no label in the window tree: the percentage still fills the battery, nothing is shown')
    m = machine(gauge=b'87\n'); m.setword(pod.DATA['SYSTEM_BAR'][0], 0)
    expect(tick(m) == 87 and [t for _, t in texts(m)] == ['87%'], 'no status bar window: the pull-down\'s label is still set')
    # the setting is cached: a file edited behind the payload's back is read after a restart, a switch tap applies at once
    m = machine(setting=b'1\n', gauge=b'87\n'); tick(m)
    m.fs[FILE] = b'0\n'; m.calls = []
    expect(tick(m) == 87 and ('open', FILE, 0) not in m.calls, 'the setting is read once, at the first tick')

    # 4b. The lock screen's label (pod_pct_lk): the same tick sets it, in its fixed box; bp_lock sets it at the page's init
    keep = m   # section 5 goes on with the machine above

    def lock_machine(**kw):
        m = machine(lock=True, **kw)
        return m, m.surf[LABEL_LK]['lab']
    for text in (b'5\n', b'87\n', b'100\n'):
        m, lk = lock_machine(gauge=text); tick(m)
        expect((lk, text.decode().strip() + '%') in texts(m) and (lk, 1) in vis_calls(m) and not any(c[0] == 'widget_resize' and c[1] == lk for c in m.calls)
               and ('widget_set_need_relayout_children', m.surf[LABEL_LK]['group']) not in m.calls and m.word(lk + 8) == 32,
               f'gauge {text!r}: the tick shows the number in the lock screen\'s label too, its box untouched')
    m, lk = lock_machine(gauge=b'87\n'); tick(m)
    m.fs[GAUGE] = b'garbage'; m.calls = []; tick(m)
    expect((lk, 0) in vis_calls(m) and ('widget_set_sensitive', lk, 0) in [c[:3] for c in m.calls], 'the gauge goes bad: the lock screen\'s label is hidden with the others')
    win = 0x33000000
    m, lk = lock_machine(gauge=b'42\n'); m.call(PSYMS['bp_lock'], a0=win, count=200000)
    expect(texts(m) == [(lk, '42%')] and vis_calls(m) == [(lk, 1)] and ('widget_lookup', LABEL_LK) in m.calls and not any(c[0] == 'widget_resize' for c in m.calls)
           and power(m) != 42, 'bp_lock (the lock screen\'s init): the gauge\'s number in the page\'s label at once; power_capacity is the tick\'s business')
    m.fs[GAUGE] = b'garbage'; m.calls = []; tick(m)
    expect((lk, 0) in vis_calls(m), 'a label bp_lock showed is hidden by the next tick when the gauge is bad')
    for kw, why in ((dict(setting=b'0\n'), 'the setting off'), (dict(setting=None), 'no setting file'), (dict(gauge=b'x'), 'a bad gauge'), (dict(gauge=None), 'no gauge')):
        m, lk = lock_machine(**kw); m.call(PSYMS['bp_lock'], a0=win, count=200000)
        expect(texts(m) == [] and vis_calls(m) == [] and not any(c[0] == 'widget_lookup' for c in m.calls), f'bp_lock with {why}: nothing looked up, the label stays hidden as the asset has it')
    m = machine(gauge=b'42\n'); m.call(PSYMS['bp_lock'], a0=win, count=200000)
    expect(texts(m) == [] and vis_calls(m) == [], 'bp_lock without the label in the page: nothing shown')
    m = keep

    # 5. The setting: Off, Beside Icon or Number Only (the file's "1" is Beside Icon, as the on state of the old switch)
    expect(m.call(PSYMS['battpct_setting'], count=2000000) == 0, 'battpct_setting reads the file: 0 now')
    for saved, mode in ((None, 0), (b'1\n', 1), (b'1', 1), (b'2\n', 2), (b'2', 2), (b'0\n', 0), (b'3\n', 0), (b'', 0), (b'x', 0), (b'1x', 0), (b'11', 0), (b'\n1', 0), (b'22', 0)):
        m = machine(setting=saved)
        expect(m.call(PSYMS['battpct_setting'], count=2000000) == mode, f'saved {saved!r}: the setting reads {mode}')
    m = machine(setting=None, gauge=b'87\n')
    expect(m.call(PSYMS['battpct_set'], 1, count=4000000) == 1 and m.fs[FILE] == b'1\n' and FILE + '.tmp' not in m.fs and ('rename', FILE + '.tmp', FILE) in m.calls and ('fsync', '/mnt/data/m1plus') in m.calls,
           'Beside Icon writes "1" atomically (a temp file, fsync, rename)')
    expect(tick(m) == 87 and [t for _, t in texts(m)] == ['87%', '87%'], 'the next tick shows the percentage at once (the cache follows the picker)')
    expect(m.call(PSYMS['battpct_set'], 2, count=4000000) == 2 and m.fs[FILE] == b'2\n', 'Number Only writes "2"')
    expect(m.call(PSYMS['battpct_set'], 0, count=4000000) == 0 and m.fs[FILE] == b'0\n', 'and Off "0"')
    m.calls = []
    expect(tick(m) == STOCK_CAP and len(vis_calls(m)) == 2 and not any(a for _, a in vis_calls(m)), 'the next tick is stock\'s again and hides the labels')
    for bad in (3, -1):
        expect(m.call(PSYMS['battpct_set'], bad, count=4000000) == 0xffffffff and m.fs[FILE] == b'0\n', f'a choice outside 0 .. 2 ({bad}): -1, nothing written')
    m = machine(setting=b'1\n', gauge=b'87\n'); m.fail.add(('write', FILE + '.tmp'))
    expect(m.call(PSYMS['battpct_set'], 0, count=4000000) == 0xffffffff and m.fs[FILE] == b'1\n' and FILE + '.tmp' not in m.fs and tick(m) == 87,
           'a failed save: -1, the file and the behaviour are unchanged')

    # 6. The row: Settings > Battery > Battery Percentage (a value row opening its picker; Off by default)
    H, BP = P.BATTERY_PAGE, P.BATTPCT_PAGE
    lay = lambda pg: [type(x).__name__ + (':' + x.label if isinstance(x, P.Row) else ':' + x.text if hasattr(x, 'text') else '') for x in pg.layout]
    layout = lay(H)
    bp_i = next(i for i, r in enumerate(H.rows) if r.action == P.ACT_BATTPCT)
    expect(H.rows[bp_i].label == 'Percentage' and H.rows[bp_i].arg == P.BATTPCT_PAGE_INDEX and P.ACT_BATTPCT == 36 and P.ACT_BATTPCT not in P.SWITCH_ACTIONS
           and P.ACT_BATTPCT in P.VALUE_ACTIONS and P.VALUE_INIT[P.ACT_BATTPCT] == 'Off' and P.row_kind(H.rows[bp_i]) != 'switch'
           and layout == ['Row:Percentage', 'Note:The exact charge beside the battery icon', 'Row:Charge Limit', 'Note:Applies while the player is on', 'Row:Battery History'] and bp_i == 0,
           f'the Battery page lists the Battery Percentage value row and its note, then Charge Limit and the Battery History row (its page: test/pod/batthist.py) ({layout})')
    expect([(r.label, r.action, r.arg) for r in BP.rows] == [('Off', P.ACT_BATTPCTSET, 0), ('Beside Icon', P.ACT_BATTPCTSET, 1), ('Number Only', P.ACT_BATTPCTSET, 2)]
           and lay(BP)[-1] == 'Note:Number Only: green while charging, red when low' and BP.title == 'Battery Percentage' and BP.key == 'm1plus_battpct' and P.PAGES[P.BATTPCT_PAGE_INDEX] is BP
           and P.PAGE_ORDER[-2] == 'm1plus_battpct' and P.BATTPCT_VALUES == ('Off', 'Beside Icon', 'Number Only') and P.ACT_BATTPCTSET == 193 and P.ACT_BATTPCTSET in P.CHECK_ACTIONS,
           f'the picker: Off, Beside Icon, Number Only and a note on the colours, next to last in PAGE_ORDER (Play On follows) ({lay(BP)})')
    ids = [v for k, v in vars(P).items() if k.startswith('ACT_')]
    expect(len(set(ids)) == len(ids), 'the action ids are distinct')
    rows_b = PSYMS[f'pod_rows_{P.BATTERY_PAGE_INDEX}']

    def open_picker(data=None):
        m = Machine()
        m.widgets = {n: 0x30000000 + 0x100 * i for i, n in enumerate(['btn_return', 'btn_backtoplayer'] + [f'pod_row{i}' for i in range(3)] + [f'pod_check{i}' for i in range(3)])}
        if data is not None: m.fs[FILE] = data
        m.call(PSYMS['on_row'], a0=rows_b + 12 * bp_i, count=3000000)
        return m

    def checks(m):
        out = []
        for i in range(3):
            v = [c[2] for c in m.calls if c[0] == 'widget_set_visible' and c[1] == m.widgets[f'pod_check{i}']]
            out.append(v[-1] if v else None)
        return out

    m = open_picker()
    expect(('window_open', BP.key) in m.calls and checks(m) == [1, 0, 0] and FILE not in m.fs, 'the row opens the picker, the check is on Off with no file, and reading writes nothing')
    expect([checks(open_picker(d)) for d in (b'1\n', b'2\n', b'7', b'')] == [[0, 1, 0], [0, 0, 1], [1, 0, 0], [1, 0, 0]], 'a saved Beside Icon or Number Only has the check; an invalid file is Off')
    m.click('pod_row2')
    expect(m.fs.get(FILE) == b'2\n' and ('rename', FILE + '.tmp', FILE) in m.calls and checks(m) == [0, 0, 1], 'Number Only: the file is written atomically and the check follows')
    m.click('pod_row1')
    expect(m.fs.get(FILE) == b'1\n' and checks(m) == [0, 1, 0], 'Beside Icon')
    m.click('pod_row0')
    expect(m.fs.get(FILE) == b'0\n' and checks(m) == [1, 0, 0], 'Off')
    m.fail.add(('write', FILE + '.tmp')); m.calls = []
    m.click('pod_row2')
    expect(m.fs.get(FILE) == b'0\n' and not any(c[0] == 'widget_set_visible' for c in m.calls), 'a save that fails changes neither the file nor the check')
    m = None
    expect(not any(r.action == P.ACT_BATTPCT for r in P.HOMESET_PAGE.rows) and 'Hdr:Status Bar' not in lay(P.HOMESET_PAGE) and lay(P.HOMESET_PAGE)[-2:] == ['Row:Regenerate Daily Mix', 'Note:A new mix the next time Home opens'],
           'the Home Screen page has no Status Bar header or Battery Percentage row; Regenerate Daily Mix stays last')
    S = P.SETTINGS_PAGE
    hs_i = next(i for i, r in enumerate(S.rows) if r.action == P.ACT_PAGE and r.arg == P.BATTERY_PAGE_INDEX)
    rows_s = PSYMS[f'pod_rows_{P.SETTINGS_PAGE_INDEX}']; on_row = PSYMS['on_row']

    def open_battery(saved=None):
        m = Machine()
        m.widgets = {n: 0x30000000 + 0x100 * i for i, n in enumerate(['btn_return', 'btn_backtoplayer'] + [f'pod_row{i}' for i in range(len(S.rows))] + [f'pod_value{bp_i}'])}
        if saved is not None: m.fs[FILE] = saved
        m.call(on_row, a0=rows_s + 12 * hs_i, count=3000000)
        return m

    for data, want in ((None, 'Off'), (b'1\n', 'Beside Icon'), (b'2\n', 'Number Only'), (b'0\n', 'Off'), (b'', 'Off')):
        m = open_battery(data)
        got = [c[2] for c in m.calls if c[0] == 'widget_set_text_utf8' and c[1] == m.widgets[f'pod_value{bp_i}']]
        expect(('window_open', H.key) in m.calls and got == [want] and (data is not None or FILE not in m.fs), f'saved {data!r}: the row shows {want} ({got}), nothing written')
    for loc in pod_i18n.LOCALES:
        expect(all(pod_i18n.TEXT[k][pod_i18n.table_for(loc)] for k in ('Battery Percentage', 'Percentage', 'The exact charge beside the battery icon', 'Beside Icon', 'Number Only', 'Number Only: green while charging, red when low')),
               f'the row, its note, the picker\'s choices and note have a text in {loc}')

    # 7. The assets: the hidden label in the system bar and in the pull-down
    import awtk_ui, statusbar
    from awtk_text import Ttf, StbText
    font = Ttf(os.path.join(WORK, 'rootfs', pod_ui.PCT_FONT))
    stock_bar = awtk_ui.parse(open(os.path.join(paths.find_stock(paths.ZIP), 'rootfs', 'release/assets/default/raw/ui/system_bar.bin'), 'rb').read())
    bar = awtk_ui.parse(open(os.path.join(WORK, 'rootfs', 'release/assets/default/raw/ui/system_bar.bin'), 'rb').read())
    bars = [('system_bar', bar, LABEL)]
    dd = awtk_ui.parse(open(os.path.join(WORK, 'rootfs', 'release/assets/default/raw/ui/dialog/dropdown_dialog.bin'), 'rb').read())
    bars.append(('pull-down', dd.find('view_sysbar'), LABEL_DD))
    for what, root, name in bars:
        group, lab = root.find('view_bar_right'), root.find(name)
        kids = [c.name for c in group.children]
        expect(lab is not None and lab.type == 'label' and lab.get('visible') == 'false' and lab.get('sensitive') == 'false' and group.children.index(lab) == (len(kids) - (2 if kids[-1] == 'pod_shot' else 1))
               and [k for k in kids[:4] if k != 'pod_sync'] == ['img_btclass', 'img_synclink', 'img_wifi'] and kids[1] == 'pod_sync' and sum(c.name == name for c in root.walk()) == 1,
               f'{what}: {name} is one hidden, insensitive label in the right group, after the stock icons and before the camera ({kids})')
        sty = {st: (lab.get(f'style:{st}:text_color'), lab.get(f'style:{st}:font_size'), lab.get(f'style:{st}:text_align_h'), lab.get(f'style:{st}:text_align_v')) for st in statusbar.STATES}
        expect(all(v == ('#FFFFFF', str(statusbar.PCT_PX), 'right', 'middle') for v in sty.values()) and lab.w == w3 and lab.h == 0, f'{what}: white {statusbar.PCT_PX} px text, right-aligned, vertically centred, {w3} px wide in every state')
    expect({n.name for n in stock_bar.walk()} == {n.name for n in bar.walk()} - {LABEL, 'pod_shot', 'pod_lo', 'pod_sync', 'pod_eq'}, 'no stock widget is renamed or removed (the label and the camera are the only additions)')
    expect(font.width('100%', statusbar.PCT_PX) > 0 and w4 == StbText(font, statusbar.PCT_PX).layout('100%')[1] and w2 < w3 < w4, 'the widths are StbText\'s measure of "100%" and the shorter forms')
    # layout: the group is right-aligned from its right edge (4 px before the outline); with the label the icons move left by its width + 4. Every icon's ink must stay clear of the clock.
    from PIL import Image
    group, clock = bar.find('view_bar_right'), bar.find('bar_dclock')
    clock_px = int(clock.get('style:normal:font_size'))
    clock_end = max(clock.x + (clock.w + StbText(font, clock_px).layout(t)[1]) // 2 for t in ('12:59', '12:59 PM', '10:59 AM', '12:59 AM'))
    imgs = {'img_btclass': 'bar_bt', 'img_synclink': 'bar_synclink', 'img_wifi': 'bar_wifi0', 'pod_shot': 'pod_bar_shot'}
    ink_left = {n: Image.open(os.path.join(WORK, 'rootfs/release/assets/default/raw/images/xx', f'{f}.png')).convert('RGBA').getchannel('A').getbbox()[0] for n, f in imgs.items()}
    sizes = {c.name: c.w for c in group.children}
    edge = group.x + group.w
    expect(edge + 4 == bar.find('img_battery').x, 'the group ends 4 px before the battery outline')

    def spans(visible):
        out, e = {}, edge
        for n in reversed([c.name for c in group.children]):
            if n in visible: out[n] = (e - sizes[n], e); e -= sizes[n] + 4
        return out

    for label_w in (w2, w3, w4):
        sizes[LABEL] = label_w
        s = spans(['img_btclass', 'img_synclink', 'img_wifi', LABEL])
        expect(s[LABEL] == (edge - label_w, edge), f'the {label_w} px label sits against the right end of the group, 4 px before the outline')
        gaps = {n: s[n][0] + ink_left[n] for n in s if n != LABEL}
        expect(all(g >= clock_end + 3 for g in gaps.values()), f'{label_w} px label, Bluetooth, SyncLink and Wi-Fi all lit: every icon\'s ink starts at least 3 px clear of the 12 h and 24 h clock ({gaps}, clock ends {clock_end})')
    sizes[LABEL] = w4
    s = spans(['img_btclass', 'img_wifi', LABEL, 'pod_shot'])
    expect(s['pod_shot'] == (edge - 16, edge) and all(s[n][0] + ink_left[n] >= clock_end + 3 for n in ('img_btclass', 'img_wifi')),
           'with the Screenshot camera too (against the outline), Bluetooth and Wi-Fi lit, the ink is still at least 3 px clear of the clock')

    # 8. The lock screen: the status bar's gauge (pictures, size, fill, right edge, the fill under the picture) and the hidden label left of it, clear of the date
    from awtk_text import awtk_width, worst_case_text
    lock = awtk_ui.parse(open(os.path.join(WORK, 'rootfs', 'release/assets/default/raw/ui/screensaver_page.bin'), 'rb').read())
    view, limg, lpg, lab, date = (lock.find(n) for n in ('view_timeinfo', 'img_battery', 'pgbar_battery', LABEL_LK, 'dclock_date'))
    simg, spg = bar.find('img_battery'), bar.find('pgbar_battery')
    xx = os.path.join(WORK, 'rootfs/release/assets/default/raw/images/xx')
    same = all(open(os.path.join(xx, a + '.png'), 'rb').read() == open(os.path.join(xx, b + '.png'), 'rb').read()
               for a, b in (('screens_battery', 'bar_power'), ('screens_charge', 'bar_charge'), ('screens_lowbattery', 'bar_lowpower')))
    expect(same and (limg.w, limg.h, lpg.w, lpg.h) == (simg.w, simg.h, spg.w, spg.h) and (lpg.x - limg.x, lpg.y - limg.y) == (spg.x - simg.x, spg.y - simg.y)
           and limg.x + limg.w == simg.x + simg.w, 'the lock screen\'s gauge is the status bar\'s: the same three pictures, size, fill box and right edge')
    kids = [c.name for c in view.children]
    expect(kids.index('pgbar_battery') < kids.index('img_battery') and [c.name for c in bar.walk() if c.name in ('pgbar_battery', 'img_battery')] == ['pgbar_battery', 'img_battery'],
           'the fill is drawn under the picture on both (the charging bolt stays whole)')
    sty = {st: (lab.get(f'style:{st}:text_color'), lab.get(f'style:{st}:font_size'), lab.get(f'style:{st}:text_align_h'), lab.get(f'style:{st}:text_align_v')) for st in statusbar.STATES}
    expect(lab is not None and lab.type == 'label' and lab in view.children and lab.get('visible') == 'false' and lab.get('sensitive') == 'false' and sum(c.name == LABEL_LK for c in lock.walk()) == 1
           and all(v == ('#FFFFFF', str(statusbar.PCT_PX), 'right', 'middle') for v in sty.values()), f'{LABEL_LK} is one hidden, insensitive label of the time block, the status bar label\'s text style')
    expect(lab.w == w4 and lab.x + lab.w + 4 == limg.x and 2 * lab.y + lab.h == 2 * limg.y + limg.h, f'its {w4} px box (the widest text, so the payload never resizes it) ends 4 px before the outline and is centred on it')
    date_px = int(date.get('style:normal:font_size'))
    date_w = awtk_width(font, worst_case_text(date.get('format'), font), date_px)
    expect(date.x + (date.w + date_w) // 2 + 4 <= lab.x, f'the widest date ({date_w} px, centred) ends at least 4 px before the label ({lab.x})')

    # 9. The backlight hooks: screen_action's two `jalr toolSetBackLight` (0x4e71cc on, 0x4e71fc off) become `jal bp_light_on` / `jal bp_light_off`
    stock_demo, built = stock_demo_bytes(), built_demo_bytes()
    word = lambda b, a: struct.unpack_from('<I', b, pod.fileoff(b, a))[0]
    for s_, name in ((pod.LIGHT_ON_SITE, 'bp_light_on'), (pod.LIGHT_OFF_SITE, 'bp_light_off')):
        expect(word(stock_demo, s_) == 0x0320f809 and word(built, s_) >> 26 == 3 and (word(built, s_) & 0x3ffffff) << 2 == PSYMS[name],
               f'the build replaced screen_action\'s `jalr t9` (toolSetBackLight) at {s_:#x} by `jal {name}`')
    expect((pod.LIGHT_ON_SITE, pod.LIGHT_OFF_SITE) == (0x4e71cc, 0x4e71fc) and all(word(stock_demo, a) == old and (a in (pod.LIGHT_ON_SITE, pod.LIGHT_OFF_SITE) or word(built, a) == old) for a, old, _ in pod.BACKLIGHT_PINS)
           and word(built, 0x4e71d0) == 0x24840001 and word(built, 0x4e7200) == 0, 'every pinned word of screen_action is stock\'s in the stock demo and unchanged in the build, but the two sites (delay slots intact)')
    expect(MANIFEST['hook_light_on'] == {'addr': pod.LIGHT_ON_SITE, 'target': PSYMS['bp_light_on']} and MANIFEST['hook_light_off'] == {'addr': pod.LIGHT_OFF_SITE, 'target': PSYMS['bp_light_off']}, 'the manifest records both hooks')

    def lm(kill=False):
        mm = machine(); mm.wm = mm.alloc(0x80)
        mm.handlers[pod.FUNCTIONS['window_manager_check_and_layout'][2]] = 'window_manager_check_and_layout'   # trapped and recorded here (the harness runs it for real)
        if kill: mm.present.add(KILL)
        return mm

    PAINT = ['access', 'show_sysbar_face', 'widget_invalidate_force', 'window_manager_check_and_layout', 'window_manager_paint', 'toolSetBackLight']
    m = lm(); m.call(PSYMS['bp_light_on'], 7, count=200000)
    expect(m.names() == ['toolSetBackLight'] and ('toolSetBackLight', 7) in m.calls, f'on without a prior off (lit already): only toolSetBackLight ({m.names()})')
    m.call(PSYMS['bp_light_off'], 0, count=200000)
    expect(m.names() == ['toolSetBackLight'] and ('toolSetBackLight', 0) in m.calls, f'off: only toolSetBackLight ({m.names()})')
    m.call(PSYMS['bp_light_on'], 5, count=200000)
    expect(m.names() == PAINT and ('toolSetBackLight', 5) in m.calls and ('show_sysbar_face', 0) in m.calls and ('widget_invalidate_force', m.wm) in m.calls and ('window_manager_check_and_layout', m.wm) in m.calls and ('window_manager_paint', m.wm) in m.calls,
           f'off then on: the bar refresh and the paint, then toolSetBackLight with the same argument ({m.names()})')
    m.call(PSYMS['bp_light_on'], 5, count=200000)
    expect(m.names() == ['toolSetBackLight'], f'a second on paints nothing ({m.names()})')
    m = lm(kill=True); m.call(PSYMS['bp_light_off'], 0, count=200000); m.call(PSYMS['bp_light_on'], 5, count=200000)
    expect(m.names() == ['access', 'toolSetBackLight'] and ('toolSetBackLight', 5) in m.calls, f'with the kill switch present no paint ({m.names()})')

    # 10. The status bar clock until the time is set (docs/modules/battery.md "The clock"): the same tick hides bar_dclock (visible and sensitive off) while the
    #     wall clock is before 2022 or after 2050 (stock's Set Date range), shows it again once set, and then never looks again; the pull-down's copy follows at its init
    CLOCK = DEFS['BP_CLOCK']
    SET_MIN, SET_END = 1640995200, 2556144000   # 2022-01-01 00:00 UTC, 2051-01-01 00:00 UTC

    def clock_machine(wall, **kw):
        mm = machine(**kw); mm.wall = wall; ck = mm.widget(CLOCK)
        return mm, ck

    def clock_calls(mm, ck): return [c[:3] for c in mm.calls if c[0] in ('widget_set_visible', 'widget_set_sensitive') and c[1] == ck]

    expect(CLOCK == 'bar_dclock' and (DEFS['BP_CLOCK_MIN'], DEFS['BP_CLOCK_END']) == (SET_MIN, SET_END), 'the stock clock widget and the range (2022 .. 2050)')
    for what, root in (('system_bar', bar), ('pull-down', dd.find('view_sysbar'))):
        ck = root.find(CLOCK)
        expect(ck is not None and ck.type == 'digit_clock' and ck.get('visible') in (None, 'true') and sum(c.name == CLOCK for c in root.walk()) == 1, f'{what}: one {CLOCK}, a digit_clock, visible in the asset')
    for wall in (1800000000, SET_MIN, SET_END - 1):
        m, ck = clock_machine(wall); tick(m)
        expect(clock_calls(m, ck) == [] and ('widget_lookup', CLOCK) not in m.calls, f'wall {wall}: a set clock, nothing looked up or touched')
        m.wall = 0; m.calls = []; tick(m)
        expect(clock_calls(m, ck) == [] and ('widget_lookup', CLOCK) not in m.calls, f'wall {wall}: once seen set, never checked again')
    for wall in (0, 946684800, SET_MIN - 1, SET_END, 0xffffffff):
        m, ck = clock_machine(wall); tick(m)
        expect(clock_calls(m, ck) == [('widget_set_visible', ck, 0), ('widget_set_sensitive', ck, 0)] and ('widget_lookup', CLOCK) in m.calls,
               f'wall {wall}: the time is not set, the status bar clock is hidden and insensitive ({clock_calls(m, ck)})')
    m, ck = clock_machine(0, setting=None); tick(m); m.calls = []; tick(m)
    expect(m.names() == ['get_battery_capacity', 'access'] and m.icount < 400, f'unset, steady state: hidden once, then only the wall clock read ({m.names()}, {m.icount} instructions)')
    m.wall = SET_MIN; m.calls = []; tick(m)
    expect(clock_calls(m, ck) == [('widget_set_visible', ck, 1), ('widget_set_sensitive', ck, 1)], f'the time is set: the next tick shows the clock again ({clock_calls(m, ck)})')
    m.wall = 0; m.calls = []; tick(m)
    expect(clock_calls(m, ck) == [] and m.names() == ['get_battery_capacity', 'access'], 'and then it is never hidden again')
    # the kill switch: stock (the clock shown, nothing checked)
    m, ck = clock_machine(0); m.present.add(KILL); tick(m)
    expect(clock_calls(m, ck) == [] and ('widget_lookup', CLOCK) not in m.calls, 'the kill switch from the start: the clock is stock\'s, untouched')
    m, ck = clock_machine(0); tick(m); m.present.add(KILL); m.calls = []; tick(m)
    expect(clock_calls(m, ck) == [('widget_set_visible', ck, 1), ('widget_set_sensitive', ck, 1)], 'the kill switch after a hide: the clock is shown again')
    m.present.discard(KILL); m.calls = []; tick(m)
    expect(clock_calls(m, ck) == [('widget_set_visible', ck, 0), ('widget_set_sensitive', ck, 0)], 'the kill switch removed: hidden again')
    # no status bar window yet: nothing, and the next tick with one hides the clock
    m, ck = clock_machine(0); bar_w = m.word(pod.DATA['SYSTEM_BAR'][0]); m.setword(pod.DATA['SYSTEM_BAR'][0], 0); tick(m)
    expect(clock_calls(m, ck) == [], 'no status bar window: nothing hidden')
    m.setword(pod.DATA['SYSTEM_BAR'][0], bar_w); m.calls = []; tick(m)
    expect(clock_calls(m, ck) == [('widget_set_visible', ck, 0), ('widget_set_sensitive', ck, 0)], 'and the next tick with it hides the clock')
    # the pull-down's own bar: its clock hidden at its init while the status bar's is
    dlg = 0x34000000
    m, ck = clock_machine(0, setting=None); dd_ck = m.alloc(0x80); m.lookups[(dlg, CLOCK)] = dd_ck; tick(m); m.calls = []
    m.call(PSYMS['bp_pulldown'], a0=dlg, count=200000)
    expect(clock_calls(m, dd_ck) == [('widget_set_visible', dd_ck, 0), ('widget_set_sensitive', dd_ck, 0)], f'bp_pulldown with the time not set: the pull-down\'s clock is hidden ({m.calls})')
    m.wall = SET_MIN; tick(m); m.calls = []
    m.call(PSYMS['bp_pulldown'], a0=dlg, count=200000)
    expect(clock_calls(m, dd_ck) == [] and ('widget_lookup', CLOCK) not in m.calls, 'and with the time set: untouched (stock\'s asset shows it)')
    # 11. Number Only (the setting's "2"): the outline and fill hidden (and insensitive) in the status bar, the pull-down's bar and on the lock screen, the number moved where the icon was;
    # charging and low shown by the number's colour (stock's own tests: power_ext and the others, pmucharge_status 0xa059e8 at 0x5452e4 .. 0x5452f0). Widgets change only when the look does.
    expect(all(any(a == addr and old == word for a, old, _ in pod.BATTERY_PINS) for addr, word in (
        (0x545140, 0x8f82a9e0), (0x545150, 0x8f82a9e0), (0x5452e4, 0x8f82a9e0), (0x5452e8, 0x8c430000), (0x5452ec, 0x24020002), (0x5452f0, 0x1462001a), (0x54535c, 0x8f85a708), (0x545360, 0x24a54790)))
           and pod.DATA['PMUCHARGE_STATUS'][0] == 0xa059e8, 'stock\'s charging test is pinned: pmucharge_status (0xa059e8) == 2 draws the full battery, anything else bar_charge')
    GREEN, RED, WHITE = DEFS['BP_GREEN'], DEFS['BP_RED'], DEFS['BP_WHITE']
    expect((GREEN, RED, WHITE) == (0xff59c734, 0xff4814ff, 0xffffffff), 'the colours as color_t words (r, g, b, a): #34C759, #FF1448 and the asset\'s white')
    gx, gy, dx, lkx, lky = DEFS['BP_GROUP_X'], DEFS['BP_GROUP_Y'], DEFS['BP_ICONLESS_DX'], DEFS['BP_LK_X'], DEFS['BP_LK_Y']
    for what, root in (('system_bar', bar), ('pull-down', dd.find('view_sysbar'))):
        g, im, pg = root.find('view_bar_right'), root.find(DEFS['BP_IMG']), root.find(DEFS['BP_PGBAR'])
        expect((g.x, g.y) == (gx, gy) and g.x + dx + g.w == im.x + im.w == 310 and im.type == 'image' and pg.type == 'progress_bar'
               and all(n.get(k) is None for n in (im, pg) for k in ('visible', 'sensitive')) and im in root.children and pg in root.children and g in root.children,
               f'{what}: the right group at ({gx}, {gy}) ends at the outline\'s right edge (310) moved {dx} px right; the outline and fill are its siblings, visible and sensitive in the asset')
    expect((lab.x, lab.y) == (lkx, lky) and lab.x + dx + lab.w == limg.x + limg.w == 310 and all(n.get(k) is None for n in (limg, lpg) for k in ('visible', 'sensitive')),
           f'the lock screen: {LABEL_LK} at ({lkx}, {lky}) ends at the outline\'s right edge moved {dx} px; the outline and fill are visible and sensitive in the asset')
    STATES = [f'{st}:text_color' for st in statusbar.STATES]
    ext, usb, flag, dac, pmu = (pod.DATA[k][0] for k in ('POWER_EXT', 'POWER_USBSTATE', 'POWER_FLAG', 'USBDAC_CHARGEFLAG', 'PMUCHARGE_STATUS'))
    SURF = (LABEL, LABEL_DD, LABEL_LK)

    def nm(setting=b'2\n', **kw):
        m = machine(setting=setting, lock=True, **kw); m.setword(pmu, 1)
        return m

    def charging(m, status=1): m.setword(ext, 1); m.setword(usb, 0); m.setword(pmu, status)

    def on_battery(m): m.setword(ext, 0); m.setword(pmu, 1)

    def iconless(m, name):
        s = m.surf[name]
        return all(m.props.get((h, 'visible')) == 0 and m.props.get((h, 'sensitive')) == 0 for h in (s['img'], s['pg']))

    def stock_icons(m, name):
        s = m.surf[name]
        return all(m.props.get((h, 'visible')) == 1 and m.props.get((h, 'sensitive')) == 1 for h in (s['img'], s['pg']))

    def place(m, name):
        s = m.surf[name]; h = s['lab'] if name == LABEL_LK else s['group']
        return [c[2:] for c in m.calls if c[0] == 'widget_move' and c[1] == h]

    def colours(m, name):
        return {k: v for h, k, v in getattr(m, 'styled', []) if h == m.surf[name]['lab']}

    def touched(m):
        hs = {m.surf[n][k] for n in SURF for k in ('img', 'pg', 'group')}   # (the labels themselves are shown every tick, as with Beside Icon)
        return [c for c in m.calls if c[0] in ('widget_set_sensitive', 'widget_move') or (c[0] == 'widget_set_visible' and c[1] in hs)] + list(getattr(m, 'styled', []))

    want_place = {LABEL: [(gx + dx, gy)], LABEL_DD: [(gx + dx, gy)], LABEL_LK: [(lkx + dx, lky)]}
    m = nm(); tick(m)
    expect(all(iconless(m, n) and place(m, n) == want_place[n] for n in SURF) and [t for _, t in texts(m)] == ['87%'] * 3 and getattr(m, 'styled', []) == [],
           f'Number Only on battery: the outline and fill hidden and insensitive in all three, the group (the lock screen\'s label) moved {dx} px right, the number in the normal colour (untouched)')
    m.calls = []; tick(m)
    expect(touched(m) == [] and [t for _, t in texts(m)] == ['87%'] * 3, f'the next tick changes nothing but the texts ({touched(m)})')
    charging(m); m.calls = []; tick(m)
    expect(all(colours(m, n) == dict.fromkeys(STATES, GREEN) for n in SURF) and not any(c[0] in ('widget_move', 'widget_set_sensitive') for c in m.calls),
           'charging (external power, pmucharge_status not 2): the number turns green in every state, nothing else changes')
    m.styled = []; m.calls = []; tick(m)
    expect(touched(m) == [], 'still charging: nothing set again')
    charging(m, 2); m.calls = []; tick(m)
    expect(all(colours(m, n) == dict.fromkeys(STATES, WHITE) for n in SURF), 'full (pmucharge_status 2, stock\'s full battery picture): the normal colour again')
    on_battery(m); m.fs[GAUGE] = b'3\n'; m.styled = []; tick(m)
    expect(all(colours(m, n) == dict.fromkeys(STATES, RED) for n in SURF) and power(m) == 0, 'low on battery (stock\'s bar_lowpower): red')
    charging(m); m.styled = []; tick(m)
    expect(all(colours(m, n) == dict.fromkeys(STATES, GREEN) for n in SURF), 'charging at 3 %: green (stock draws bar_charge)')
    m = nm(gauge=b'3\n'); m.setword(ext, 1); m.setword(usb, 2); m.u.mem_write(flag, b'\x01'); m.setword(pmu, 1); tick(m)
    expect(all(colours(m, n) == dict.fromkeys(STATES, RED) for n in SURF), 'external power but stock\'s test falls through to the low / normal picture: red, as stock')
    m = nm(gauge=b'30\n', cap=0); tick(m)
    expect(all(colours(m, n) == dict.fromkeys(STATES, RED) for n in SURF), 'stock\'s own bucket 0 on battery: red')
    # Light (and a riso scheme by day): the bar's and the pull-down's colour dimmed as the album page's label (AB_LABEL_DIM); the lock screen keeps its colours
    dim = lambda w: 0xff000000 | sum(((w >> s & 255) * O['AB_LABEL_DIM'] // 100) << s for s in (0, 8, 16))
    for c, setup in ((GREEN, charging), (RED, None)):
        m = nm(gauge=b'87\n' if setup else b'2\n'); m.fs['/mnt/data/m1plus/appearance-background'] = b'2\n'
        if setup: setup(m)
        tick(m)
        expect(colours(m, LABEL) == colours(m, LABEL_DD) == dict.fromkeys(STATES, dim(c)) and colours(m, LABEL_LK) == dict.fromkeys(STATES, c),
               f'Light: {c:#x} at {O["AB_LABEL_DIM"]} % in the bar and the pull-down ({dim(c):#x}), as it is on the lock screen')
    m = nm(); m.fs['/mnt/data/m1plus/appearance-background'] = b'2\n'; tick(m)
    expect(getattr(m, 'styled', []) == [], 'Light, the normal colour: untouched (the palette flips the asset\'s white)')
    # Beside Icon: the stock icons, positions and colour whatever the charge
    for setup in (charging, None):
        m = nm(setting=b'1\n', gauge=b'3\n')
        if setup: setup(m)
        tick(m)
        expect(touched(m) == [] and [t for _, t in texts(m)] == ['3%'] * 3, 'Beside Icon (charging or low): nothing but the labels is touched')
    # restore: the picker, the kill switch, an unreadable gauge
    for why, act in (('Beside Icon picked', lambda m: m.call(PSYMS['battpct_set'], 1, count=4000000)), ('Off picked', lambda m: m.call(PSYMS['battpct_set'], 0, count=4000000)),
                     ('the kill switch', lambda m: m.present.add(KILL)), ('an unreadable gauge', lambda m: m.fs.__setitem__(GAUGE, b'x'))):
        m = nm(); charging(m); tick(m)
        act(m); m.calls = []; m.styled = []; tick(m)
        stock_place = {LABEL: [(gx, gy)], LABEL_DD: [(gx, gy)], LABEL_LK: [(lkx, lky)]}
        expect(all(stock_icons(m, n) and place(m, n) == stock_place[n] and colours(m, n) == dict.fromkeys(STATES, WHITE) for n in SURF),
               f'{why}: the outline and fill shown and sensitive again, the stock places, the normal colour, in all three')
        m.calls = []; m.styled = []; tick(m)
        expect(touched(m) == [], f'{why}: the tick after changes nothing ({touched(m)})')
    m = nm(); tick(m); m.call(PSYMS['battpct_set'], 2, count=4000000); m.calls = []; tick(m)
    expect(touched(m) == [], 'Number Only picked again while shown: nothing changes')
    m = nm(setting=b'1\n'); tick(m); m.call(PSYMS['battpct_set'], 2, count=4000000); m.calls = []; tick(m)
    expect(all(iconless(m, n) and place(m, n) == want_place[n] for n in SURF), 'Number Only picked from Beside Icon: the next tick hides the icons')
    # the pages' inits: a new pull-down or lock screen (its widgets stock's) gets the look at once, also when its label reuses the old address
    for fn, name in (('bp_pulldown', LABEL_DD), ('bp_lock', LABEL_LK)):
        m = nm(); charging(m); tick(m)
        m.calls = []; m.styled = []; m.props.clear()
        m.call(PSYMS[fn], a0=0x33000000, count=400000)
        expect(iconless(m, name) and place(m, name) == want_place[name] and colours(m, name) == dict.fromkeys(STATES, GREEN) and all(not colours(m, n) for n in SURF if n != name),
               f'{fn} (the page opened again, the same addresses): its outline and fill hidden, its number moved and green at once')
        m = nm(); on_battery(m); m.setword(pod.DATA['POWER_CAPACITY'][0], 0); m.call(PSYMS[fn], a0=0x33000000, count=400000)
        expect(iconless(m, name) and place(m, name) == want_place[name] and getattr(m, 'styled', []) == [],
               f'{fn} before any tick (power_capacity still 0, not a reading): the look at once, the number in the normal colour, not red')
        m2 = nm(gauge=b'3\n'); on_battery(m2); tick(m2); m2.calls = []; m2.styled = []
        m2.call(PSYMS[fn], a0=0x33000000, count=400000)
        expect(colours(m2, name) == dict.fromkeys(STATES, RED), f'{fn} after a tick stored a low reading (3%): red at once')
        m.calls = []; tick(m)
        expect(not any(c[0] in ('widget_move', 'widget_set_sensitive') and c[1] in (m.surf[name]['group'], m.surf[name]['lab'], m.surf[name]['img'], m.surf[name]['pg']) for c in m.calls),
               f'{fn}: the tick after leaves that page alone')
        for kw in (dict(setting=b'1\n'), dict(setting=b'0\n'), dict(gauge=b'x')):
            m = nm(**kw); m.call(PSYMS[fn], a0=0x33000000, count=400000)
            expect(touched(m) == [], f'{fn} with {kw}: nothing touched')
    # a missing outline (another asset): the rest still applies
    m = nm(); del m.lookups[(m.surf[LABEL]['cont'], DEFS['BP_IMG'])]; tick(m)
    s = m.surf[LABEL]
    expect(m.props.get((s['pg'], 'visible')) == 0 and place(m, LABEL) == want_place[LABEL], 'no outline in the bar: the fill hidden, the group moved')
    m = nm(); tick(m)
    expect(m.icount < 20000, f'Number Only, a tick: {m.icount} instructions')
