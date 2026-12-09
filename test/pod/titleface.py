"""The bold face (patch/titleface.c): lyrics.ttf is the committed Inter Bold subset with default.ttf's vertical metrics; tf_latin is exactly its cmap;
title_face sets a label's font by its text and installs the coverage gamma on the bold face (patch/textgamma.c, test/pod/textgamma.py covers the wrapper)."""
import io, os
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)
import mod_font

BOLD_FILE = os.path.join(ROOT, 'assets', 'fonts', 'Inter-Bold-m1plus.ttf')
FM, KILL = 0x24000000, '/mnt/mmc/m1plus-off'
KEYS = ('style:normal:font_name', 'style:disable:font_name', 'style:focused:font_name')


def bold_cps():
    """The code points the bold face may draw: the Inter Bold subset's cmap, less the combining marks and U+200B (patch/titleface.c tf_bold)."""
    from fontTools.ttLib import TTFont
    return {c for c in TTFont(BOLD_FILE).getBestCmap() if not 0x2B0 <= c <= 0x36F and c != 0x200B}


BOLD_CPS = bold_cps()


def asset_tests(ctx):
    expect = ctx.expect
    from fontTools.ttLib import TTFont
    raw = os.path.join(WORK, 'rootfs', 'release/assets/default/raw')
    bold = open(os.path.join(raw, 'fonts', 'lyrics.ttf'), 'rb').read()
    dflt = open(os.path.join(raw, 'fonts', 'default.ttf'), 'rb').read()
    a, b = TTFont(io.BytesIO(bold)), TTFont(io.BytesIO(dflt))
    vm = lambda f: (f['head'].unitsPerEm, f['hhea'].ascent, f['hhea'].descent, f['hhea'].lineGap)
    expect(vm(a) == vm(b) and vm(a)[0] == 256, f'lyrics.ttf has default.ttf\'s unitsPerEm and ascender / descender / lineGap {vm(a)}: a size is the same px, the baseline the same')
    expect(set(a.getBestCmap()) >= BOLD_CPS and all(a['hmtx'][a.getBestCmap()[c]][0] > 0 or 0x483 <= c <= 0x489 for c in BOLD_CPS),
           f'it has every code point the payload sends to it ({len(BOLD_CPS)}) with an advance (but the Cyrillic combining marks)')
    expect(bold == mod_font.lyric_face(open(BOLD_FILE, 'rb').read(), dflt, mod_font.LYRIC_TRACKING) and mod_font.LYRIC_TRACKING == 16,
           'and is the committed Inter Bold subset (assets/fonts/Inter-Bold-m1plus.ttf), tracked 16 units, nothing else (tools/mod_font.py lyric_face)')
    expect(len(bold) < 200000 and a['name'].getDebugName(1) == 'Inter', f'{len(bold)} bytes (the rootfs has ~983 KB to spare; fwtool enforces it), the name table is Inter\'s (OFL in assets/fonts/)')


def latin_tests(ctx):
    expect = ctx.expect
    mm = Machine()
    buf = mm.alloc(0x4000)

    def latin_c(s):
        mm.u.mem_write(buf, (s.encode('utf-8', 'surrogatepass') if isinstance(s, str) else s) + b'\0')
        return mm.call(PSYMS['tf_latin'], a0=buf, count=8000000)
    every = ''.join(chr(c) for c in sorted(BOLD_CPS))
    expect(latin_c(every) == 1 and latin_c('') == 1, f'a text of all {len(BOLD_CPS)} code points of the bold face is Latin, and so is an empty one')
    edges = sorted({c + d for c in BOLD_CPS for d in (-1, 0, 1) if c - 1 not in BOLD_CPS or c + 1 not in BOLD_CPS} | set(range(0x20, 0x3000, 5)) | set(range(0x3000, 0xD800, 97)) | set(range(0xE000, 0x10000, 97)))
    bad = [c for c in edges if 0 <= c < 0x110000 and not 0xD800 <= c < 0xE000 and latin_c(chr(c)) != (c in BOLD_CPS)]
    expect(not bad, f'tf_latin equals the bold file\'s cmap at every range boundary and on a stride over the BMP ({len(edges)} code points checked; wrong: {[hex(c) for c in bad[:8]]})')
    cases = [('Hello, world', 1), ('Héllo — “quoted” … Привет Ελληνικά ₹ €5', 1), ('Hello 世界', 0), ('ひらがな', 0), ('조용히', 0), ('♪ music', 0), ('日本語', 0),
             ('smile \U0001F600'.encode(), 0), (b'caf\xc3', 0), (b'\xc0\x80', 0), (b'a\x80b', 0), (b'\xe0\x80\x80', 0), (b'\xf8\x88\x80\x80\x80', 0), (b'\xe4\xb8', 0), ('Ａ', 0)]
    got = [latin_c(s) for s, _ in cases]
    expect(got == [w for _, w in cases], f'a text of Latin, Greek and Cyrillic is the bold face\'s; CJK, kana, Hangul, symbols, emoji and malformed UTF-8 are not ({got})')


def face_machine(fm=True):
    """A machine with the bold font object as font_stb_create leaves it (match, get_glyph, mono flag) and a label."""
    m = Machine()
    if fm:
        f = m.malloc(0xd4); m.u.mem_write(f, bytes(0xd4))
        m.setword(f + O['FONT_MATCH'], O['STB_MATCH']); m.setword(f + O['FONT_GET_GLYPH'], O['STB_GET_GLYPH'])
        m.u.mem_write(f + O['FONT_MONO'], bytes([0]))
        m.fm, m.font = FM, f
    m.label = m.alloc(0x80)
    return m


def set_face(m, text):
    t = m.alloc(len(text.encode()) + 1); m.u.mem_write(t, text.encode() + b'\0')
    m.call(PSYMS['title_face'], a0=m.label, a1=t, count=2000000)
    return [m.props.get((m.label, k)) for k in KEYS]


def face_tests(ctx):
    expect = ctx.expect
    TG, STB = PSYMS['tg_get_glyph'], O['STB_GET_GLYPH']
    m = face_machine()
    expect(set_face(m, 'Hello') == ['lyrics'] * 3, 'a Latin text: the label\'s font is the bold face in its three states')
    expect(('font_manager_get_font', FM, 'lyrics', 0) in m.calls and m.word(m.font + O['FONT_GET_GLYPH']) == TG and ('font_manager_shrink_cache', FM, 0) in m.calls,
           'the bold face is asked for, tg_get_glyph is in its get_glyph slot and the glyph cache is emptied')
    m.calls = []
    expect(set_face(m, 'Привет') == ['lyrics'] * 3 and not any(c[0] == 'font_manager_shrink_cache' for c in m.calls), 'a second bold text: the wrapper stays, the cache is not emptied again')
    m.calls = []
    expect(set_face(m, '日本語') == ['default'] * 3 and not any(c[0] == 'font_manager_get_font' for c in m.calls), 'a CJK text: the default font, the bold face is not asked for')
    m = face_machine(); m.present.add(KILL)
    expect(set_face(m, 'Hello') == ['lyrics'] * 3 and m.word(m.font + O['FONT_GET_GLYPH']) == STB, 'the kill switch: the stock slot stays')
    m = face_machine(fm=False)
    expect(set_face(m, 'Hello') == ['lyrics'] * 3 and not any(c[0] == 'font_manager_get_font' for c in m.calls), 'no font manager: no font is asked for, the face is still set')


SECTIONS = [asset_tests, latin_tests, face_tests]
