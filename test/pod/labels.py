"""Record labels (patch/labels.c): the tag reader over synthetic FLAC, Ogg Vorbis, Opus, MP3 (ID3v2.2-2.4), M4A, WAV and AIFF files (the label and the name sets of
ARTISTS / ALBUMARTISTS, their limits), and the table file (format, lookup, merge, a changed size, labels and sets shared and dropped, prune, corrupt files, the
older format, clear). The compiled payload runs under Unicorn."""
import struct
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

LBF, LBT = '/mnt/mmc/.m1plus/labels', '/mnt/mmc/.m1plus/labels.tmp'
MAGIC = 0x334c314d   # "M1L3"
OLD_MAGIC = 0x324c314d   # "M1L2": the table before name sets
LB_MAX, LB_NAMES = 128, 384
ADD = 8 + LB_MAX + LB_NAMES   # lb_add_t
SIDE, NAME, SPLIT = '\x1e', '\x1f', '\x1d'


def key(path): return fnv(O['FNV_SEED'], path) or 1


def fn(m, name, *args, count=40000000):
    return m.call(PSYMS[name], a0=args[0] if args else 0, a1=args[1] if len(args) > 1 else 0, a2=args[2] if len(args) > 2 else 0, a3=args[3] if len(args) > 3 else 0, count=count)


# ---- synthetic files ---------------------------------------------------------------------------------------------------------------------
def vorbis(*fields, vendor=b'reference libFLAC 1.4.3'):
    body = b''.join(struct.pack('<I', len(f)) + f for f in (x.encode() if isinstance(x, str) else x for x in fields))
    return struct.pack('<I', len(vendor)) + vendor + struct.pack('<I', len(fields)) + body


def flac(*fields, picture=0, comment=True):
    def block(t, data, last=False): return bytes([t | (0x80 if last else 0)]) + len(data).to_bytes(3, 'big') + data
    out = b'fLaC' + block(0, b'\0' * 34, last=not picture and not comment)
    if picture: out += block(6, b'\xaa' * picture, last=not comment)
    if comment: out += block(4, vorbis(*fields), last=True)
    return out + b'\xff\xf8' + b'\0' * 64   # (a frame)


def ogg_pages(packets, per_page=255):
    """Pages carrying packets, at most per_page segments in a page (a packet longer than that crosses pages)."""
    segs = []
    for p in packets:
        n = len(p)
        segs += [(p[i:i + 255], 255) for i in range(0, n - n % 255, 255)] + [(p[n - n % 255:], n % 255)]
    out, seq = b'', 0
    for i in range(0, len(segs), per_page):
        chunk = segs[i:i + per_page]
        out += b'OggS' + bytes([0, 2 if seq == 0 else 0]) + b'\0' * 8 + struct.pack('<III', 1234, seq, 0) + bytes([len(chunk)]) + bytes(l for _, l in chunk) + b''.join(d for d, _ in chunk)
        seq += 1
    return out


def ogg_vorbis(*fields, per_page=255, pad=0):
    return ogg_pages([b'\x01vorbis' + b'\0' * 23, b'\x03vorbis' + vorbis(*fields, vendor=b'Xiph' + b'v' * pad) + b'\x01', b'\x05vorbis' + b'\0' * 40], per_page)


def opus(*fields):
    return ogg_pages([b'OpusHead' + b'\0' * 11, b'OpusTags' + vorbis(*fields, vendor=b'libopus')])


def syncsafe(n): return bytes([(n >> 21) & 0x7f, (n >> 14) & 0x7f, (n >> 7) & 0x7f, n & 0x7f])


def text(enc, s):
    if enc == 0: return s.encode('latin-1') + b'\0'
    if enc == 1: return b'\xff\xfe' + s.encode('utf-16-le') + b'\0\0'
    if enc == 2: return s.encode('utf-16-be') + b'\0\0'
    return s.encode() + b'\0'


def frame(ver, fid, data, flags=0):
    if ver == 2: return fid.encode() + len(data).to_bytes(3, 'big') + data
    return fid.encode() + (syncsafe(len(data)) if ver == 4 else struct.pack('>I', len(data))) + struct.pack('>H', flags) + data


def tpub(ver, s, enc=0): return frame(ver, 'TPB' if ver == 2 else 'TPUB', bytes([enc]) + text(enc, s)[:-1 if enc in (0, 3) else -2])


def txxx(ver, desc, s, enc=0): return frame(ver, 'TXX' if ver == 2 else 'TXXX', bytes([enc]) + text(enc, desc) + text(enc, s))


def box(t, body): return struct.pack('>I', 8 + len(body)) + t.encode('latin-1') + body


def freeform(name, value, ty=1, mean='com.apple.iTunes'):
    """An iTunes ---- item: mean, name, data (type ty: 1 UTF-8, 2 UTF-16BE)."""
    v = value.encode('utf-16-be') if ty == 2 else value.encode()
    return box('----', box('mean', b'\0' * 4 + mean.encode()) + box('name', b'\0' * 4 + name.encode()) + box('data', struct.pack('>II', ty, 0) + v))


def m4a(*items, mdat=b'\0' * 64, moov_last=False, fullbox=True, cover=0, udta=True):
    """An M4A: ftyp, mdat, moov/udta/meta/ilst with items (and a cover of `cover` bytes), moov after mdat when moov_last."""
    ilst = (box('covr', box('data', struct.pack('>II', 13, 0) + b'\xaa' * cover)) if cover else b'') + box('\xa9nam', box('data', struct.pack('>II', 1, 0) + b'Song')) + b''.join(items)
    meta = box('meta', (b'\0' * 4 if fullbox else b'') + box('hdlr', b'\0' * 8 + b'mdirappl' + b'\0' * 9) + box('ilst', ilst))
    moov = box('moov', box('mvhd', b'\0' * 100) + (box('udta', meta) if udta else meta))
    head, data = box('ftyp', b'M4A \0\0\0\0M4A mp42isom'), box('mdat', mdat)
    return head + (data + moov if moov_last else moov + data)


def id3(ver, *frames, padding=64, after=b'\xff\xfb\x90\x00' + b'\0' * 400):
    body = b''.join(frames) + b'\0' * padding
    return b'ID3' + bytes([ver, 0, 0]) + syncsafe(len(body)) + body + after


def chunk(t, body, le):
    return t.encode('latin-1') + struct.pack('<I' if le else '>I', len(body)) + body + (b'\0' if len(body) & 1 else b'')


def wav(*chunks, riff=b'RIFF', form=b'WAVE'):
    body = form + b''.join(chunks)
    return riff + struct.pack('<I', len(body)) + body


def aiff(*chunks, form=b'AIFF'):
    body = form + b''.join(chunks)
    return b'FORM' + struct.pack('>I', len(body)) + body


def utf8(m, a): return bytes(m.u.mem_read(a, 512)).split(b'\0')[0].decode() if a else None


def probe(m, path, names=None):
    """(the label's length, the label) of lb_probe; names: also the name set, read into a buffer of that many bytes (0: none asked for)."""
    out = m.alloc(LB_MAX)
    m.u.mem_write(out, b'\xee' * LB_MAX)
    nb = m.alloc(LB_NAMES) if names else 0
    if nb: m.u.mem_write(nb, b'\xee' * LB_NAMES)
    m.setword(STACK + 16, names or 0)
    n = fn(m, 'lb_probe', m.cstr(path), out, LB_MAX, nb)
    return (n, utf8(m, out)) if names is None else (n, utf8(m, out), utf8(m, nb))


# ---- the table file -------------------------------------------------------------------------------------------------------------------------
HDR = 28


def parse(data, sets=False):
    """{key: (size, label)} of a table file ({key: (size, label, name set)} with sets), or None when it is not valid (the payload's own checks)."""
    if len(data) < HDR: return None
    magic, n, nl, pb, ns, sb, check = struct.unpack_from('<7I', data)
    if magic != MAGIC or len(data) != HDR + 16 * n + pb + sb or check != fnv_plain(data[HDR:]): return None
    ents = [struct.unpack_from('<4I', data, HDR + 16 * i) for i in range(n)]
    names = data[HDR + 16 * n:HDR + 16 * n + pb].split(b'\0')[:-1]
    setl = data[HDR + 16 * n + pb:].split(b'\0')[:-1]
    if len(names) != nl or len(setl) != ns or any(ents[i][0] >= ents[i + 1][0] for i in range(n - 1)) or any(e[2] > nl or e[3] > ns for e in ents): return None
    if len(set(e[2] for e in ents if e[2])) != nl or len(set(e[3] for e in ents if e[3])) != ns or len(set(setl)) != ns: return None   # every string in a pool is named, once
    return {k: (s, names[l - 1].decode() if l else '') + ((setl[t - 1].decode() if t else '',) if sets else ()) for k, s, l, t in ents}


def table(rows, names, magic=MAGIC, check=None, sort=True, sets=()):
    """The file's bytes for [(path, size, label index[, set index])], the label pool's names and the set pool's strings."""
    ents = [(key(r[0]), r[1], r[2], r[3] if len(r) > 3 else 0) for r in rows]
    if sort: ents.sort()
    pool = b''.join(n.encode() + b'\0' for n in names)
    spool = b''.join(n.encode() + b'\0' for n in sets)
    body = b''.join(struct.pack('<4I', *e) for e in ents) + pool + spool
    return struct.pack('<7I', magic, len(ents), len(names), len(pool), len(sets), len(spool), fnv_plain(body) if check is None else check) + body


def merge(m, rows, count=40000000):
    """lb_merge of [(path, size, label[, name set])]."""
    a = m.malloc(ADD * len(rows) + 4)
    m.u.mem_write(a, b''.join(struct.pack('<II', key(r[0]), r[1]) + r[2].encode().ljust(LB_MAX, b'\0') + (r[3] if len(r) > 3 else '').encode().ljust(LB_NAMES, b'\0') for r in rows))
    r = fn(m, 'lb_merge', a, len(rows), count=count)
    return r - (1 << 32) if r >= 1 << 31 else r


def lookup(m, path, size):
    p = fn(m, 'lb_file', m.cstr(path), size)
    return utf8(m, p)


def names(m):
    return sorted(utf8(m, fn(m, 'lb_name', i)) for i in range(fn(m, 'lb_count')))


# ---------------------------------------------------------------------------------------------------------------------------------------------
def label_cases():
    """The reader's label cases: {what: (the file's bytes, its label)}."""
    return {
        'FLAC LABEL': (flac('TITLE=One', 'LABEL=Warp Records', 'ARTIST=Aphex Twin'), 'Warp Records'),
        'FLAC lower-case key': (flac('label=Ninja Tune'), 'Ninja Tune'),
        'FLAC ORGANIZATION': (flac('ORGANIZATION=Blue Note'), 'Blue Note'),
        'FLAC PUBLISHER': (flac('PUBLISHER=Sub Pop'), 'Sub Pop'),
        'FLAC LABEL beats ORGANIZATION and PUBLISHER, in any order': (flac('PUBLISHER=P', 'LABEL=L', 'ORGANIZATION=O'), 'L'),
        'FLAC ORGANIZATION beats PUBLISHER': (flac('PUBLISHER=P', 'ORGANIZATION=O'), 'O'),
        'FLAC an empty LABEL falls back': (flac('LABEL=  ', 'PUBLISHER=P'), 'P'),
        'FLAC the first of two LABELs': (flac('LABEL=First', 'LABEL=Second'), 'First'),
        'FLAC trimmed, controls as spaces': (flac('LABEL=  ECM\tRecords \n'), 'ECM Records'),
        'FLAC UTF-8 kept': (flac('LABEL=Éditions Mego'), 'Éditions Mego'),
        'FLAC the comment after a 300 KB picture': (flac('LABEL=4AD', picture=300000), '4AD'),
        'FLAC no LABEL': (flac('TITLE=x', 'ARTIST=y'), ''),
        'FLAC no comment block': (flac(comment=False), ''),
        'FLAC a field without =': (flac('LABEL', 'LABELX=no', 'LABEL=yes'), 'yes'),
        'Ogg Vorbis': (ogg_vorbis('LABEL=Domino'), 'Domino'),
        'Ogg Vorbis, the comment across three pages': (ogg_vorbis('ARTIST=a', 'LABEL=Rough Trade', per_page=2, pad=700), 'Rough Trade'),
        'Opus': (opus('ORGANIZATION=XL Recordings'), 'XL Recordings'),
        'ID3v2.3 TPUB': (id3(3, frame(3, 'TIT2', b'\0Song'), tpub(3, 'Factory')), 'Factory'),
        'ID3v2.3 TPUB after a 200 KB APIC': (id3(3, frame(3, 'APIC', b'\0image/jpeg\0\3\0' + b'\xaa' * 200000), tpub(3, 'Mute')), 'Mute'),
        'ID3v2.4 TXXX:LABEL beats TPUB': (id3(4, tpub(4, 'Publisher'), txxx(4, 'LABEL', 'Label')), 'Label'),
        'ID3v2.4 TXXX:label, any case': (id3(4, txxx(4, 'label', 'Hyperdub', enc=3)), 'Hyperdub'),
        'ID3v2.4 another TXXX is not the label': (id3(4, txxx(4, 'CATALOGNUMBER', 'WARP123'), tpub(4, 'Warp')), 'Warp'),
        'ID3v2.3 Latin-1 to UTF-8': (id3(3, tpub(3, 'Société', enc=0)), 'Société'),
        'ID3v2.3 UTF-16 with a BOM': (id3(3, tpub(3, 'Ünder 𝄞', enc=1)), 'Ünder 𝄞'),
        'ID3v2.4 UTF-16BE': (id3(4, tpub(4, 'Big Ender', enc=2)), 'Big Ender'),
        'ID3v2.4 UTF-8': (id3(4, tpub(4, 'ディスク', enc=3)), 'ディスク'),
        'ID3v2.4 the first of several values': (id3(4, frame(4, 'TPUB', b'\3One\0Two')), 'One'),
        'ID3v2.4 a compressed frame is not read': (id3(4, frame(4, 'TPUB', b'\0Squeezed', flags=0x0008)), ''),
        'ID3v2.2 TPB': (id3(2, frame(2, 'TT2', b'\0Song'), tpub(2, 'Rephlex')), 'Rephlex'),
        'ID3v2.2 TXX:LABEL': (id3(2, tpub(2, 'P'), txxx(2, 'LABEL', 'L')), 'L'),
        'MP3 no label': (id3(3, frame(3, 'TIT2', b'\0Song')), ''),
        'FLAC behind an ID3 tag': (id3(3, frame(3, 'TIT2', b'\0x'), after=flac('LABEL=Planet Mu')), 'Planet Mu'),
        'ID3 label wins over the FLAC behind it': (id3(3, tpub(3, 'Outer'), after=flac('LABEL=Inner')), 'Outer'),
        'M4A LABEL': (m4a(freeform('LABEL', 'INA-GRM')), 'INA-GRM'),
        'M4A label, any case': (m4a(freeform('label', 'Warp')), 'Warp'),
        'M4A LABEL beats ORGANIZATION and PUBLISHER': (m4a(freeform('PUBLISHER', 'P'), freeform('LABEL', 'L'), freeform('ORGANIZATION', 'O')), 'L'),
        'M4A PUBLISHER': (m4a(freeform('PUBLISHER', 'Sub Pop')), 'Sub Pop'),
        'M4A moov after a large mdat': (m4a(freeform('LABEL', 'Kompakt'), mdat=b'\0' * 400000, moov_last=True), 'Kompakt'),
        'M4A after a 300 KB cover': (m4a(freeform('LABEL', 'Editions Mego'), cover=300000), 'Editions Mego'),
        'M4A UTF-16 data': (m4a(freeform('LABEL', 'スペクトル', ty=2)), 'スペクトル'),
        'M4A UTF-8 kept': (m4a(freeform('LABEL', 'Éditions')), 'Éditions'),
        'M4A QuickTime meta (no version)': (m4a(freeform('LABEL', 'QT'), fullbox=False), 'QT'),
        'M4A meta directly in moov': (m4a(freeform('LABEL', 'Direct'), udta=False), 'Direct'),
        'M4A another freeform is not the label': (m4a(freeform('CATALOGNUMBER', 'X1'), freeform('iTunNORM', 'y')), ''),
        'M4A a binary data item is not taken': (m4a(freeform('LABEL', 'bin', ty=0x15)), ''),
        'M4A no label': (m4a(), ''),
        'WAV id3 chunk after the audio': (wav(chunk('fmt ', b'\0' * 16, 1), chunk('data', b'\0' * 1001, 1), chunk('id3 ', id3(3, tpub(3, 'Warp'), after=b''), 1)), 'Warp'),
        'WAV ID3 chunk before the audio': (wav(chunk('ID3 ', id3(4, txxx(4, 'LABEL', 'Kranky'), after=b''), 1), chunk('data', b'\0' * 64, 1)), 'Kranky'),
        'WAV LIST and odd chunks are skipped': (wav(chunk('LIST', b'INFOx', 1), chunk('data', b'\0' * 3, 1), chunk('id3 ', id3(3, tpub(3, 'Mego'), after=b''), 1)), 'Mego'),
        'WAV no id3 chunk': (wav(chunk('fmt ', b'\0' * 16, 1), chunk('data', b'\0' * 64, 1)), ''),
        'WAV an id3 chunk without a tag': (wav(chunk('id3 ', b'\0' * 32, 1)), ''),
        'RF64 is not read': (wav(chunk('id3 ', id3(3, tpub(3, 'X'), after=b''), 1), riff=b'RF64'), ''),
        'RIFF that is not WAVE': (wav(chunk('id3 ', id3(3, tpub(3, 'X'), after=b''), 1), form=b'AVI '), ''),
        'AIFF ID3 chunk after SSND': (aiff(chunk('COMM', b'\0' * 18, 0), chunk('SSND', b'\0' * 2001, 0), chunk('ID3 ', id3(4, tpub(4, 'Raster'), after=b''), 0)), 'Raster'),
        'AIFC': (aiff(chunk('FVER', b'\0' * 4, 0), chunk('ID3 ', id3(3, txxx(3, 'LABEL', 'Touch'), after=b''), 0), form=b'AIFC'), 'Touch'),
        'AIFF no ID3 chunk': (aiff(chunk('COMM', b'\0' * 18, 0), chunk('SSND', b'\0' * 64, 0)), ''),
        'a bare RIFF': (b'RIFF' + b'\0' * 100, ''),
        'an empty file': (b'', ''),
        'garbage': (b'\xff' * 50, ''),
    }


def probe_tests(ctx):
    """1. The reader: each format's label field, which field wins, text encodings, trimming and cutting, files without one, bounded reads."""
    expect = ctx.expect
    m = Machine()
    cases = label_cases()
    for what, (data, want) in cases.items():
        path = '/mnt/mmc/Music/' + str(abs(hash(what))) + '.x'
        m.fs[path] = data
        n, got = probe(m, path)
        expect(got == want and n == len(want.encode()), f'{what}: {want!r} (got {got!r}, {n})')
    expect(probe(m, '/mnt/mmc/none.flac') == (0, ''), 'a missing file has none')

    # the comment is cut to LB_MAX - 1 bytes at a character boundary
    long = 'é' * 100   # 200 bytes
    m.fs['/l.flac'] = flac('LABEL=' + long)
    n, got = probe(m, '/l.flac')
    expect(n == 126 and got == 'é' * 63, f'a 200 byte label is cut to 126 bytes, not through a character ({n})')
    m.fs['/l2.flac'] = flac('LABEL=' + 'a' * 127 + 'é')
    expect(probe(m, '/l2.flac') == (127, 'a' * 127), 'cut before a character that does not fit whole')

    # truncated and lying sizes never read past what is there
    good = flac('LABEL=Kranky')
    for cut in (4, 8, 40, 46, 60, len(good) - 70):
        m.fs['/t.flac'] = good[:cut]
        n, got = probe(m, '/t.flac')
        expect(got in ('', 'Kranky'[:max(0, n)]) and n <= 6, f'a FLAC cut at {cut} bytes reads safely ({got!r})')
    m.fs['/v.flac'] = b'fLaC' + bytes([0x84]) + (1000).to_bytes(3, 'big') + struct.pack('<I', 0xfffffff0) + b'x' * 20
    expect(probe(m, '/v.flac') == (0, ''), 'a vendor length past the block is refused')
    m.fs['/c.flac'] = b'fLaC' + bytes([0x84]) + (30).to_bytes(3, 'big') + struct.pack('<II', 0, 1000) + struct.pack('<I', 0xffffff00) + b'LABEL=Cut'
    n, got = probe(m, '/c.flac')
    expect(got == 'Cut', f'a field longer than the block is read to the block\'s end ({got!r})')
    m.fs['/i.mp3'] = b'ID3\4\0\0' + syncsafe(1 << 27) + b'TPUB' + syncsafe(1000) + b'\0\0' + b'\0' + b'A' * 10
    expect(probe(m, '/i.mp3')[1] == '', 'an ID3 tag that claims more than the file: the frame cut short is not taken')

    good = m4a(freeform('LABEL', 'Raster'), moov_last=True)   # the moov (and its label) at the end, so every cut is through it
    for cut in (8, 30, 60, len(good) // 2, len(good) - 4):
        m.fs['/t.m4a'] = good[:cut]
        n, got = probe(m, '/t.m4a')
        expect(got == '', f'an M4A cut at {cut} bytes reads safely, without the label ({got!r})')
    lie = bytearray(good); i = lie.index(b'ilst') - 4; lie[i:i + 4] = struct.pack('>I', 0xfffffff0)
    m.fs['/l.m4a'] = bytes(lie)
    expect(probe(m, '/l.m4a') == (0, ''), 'an M4A box that claims more than its parent is refused')
    m.fs['/z.m4a'] = box('ftyp', b'M4A ') + struct.pack('>I', 0) + b'free' + b'\0' * 32
    expect(probe(m, '/z.m4a') == (0, ''), 'an M4A whose last box runs to the end, no moov')
    m.fs['/w.m4a'] = box('ftyp', b'M4A ') + struct.pack('>I', 1) + b'mdat' + struct.pack('>II', 1, 16) + b'\0' * 16 + box('moov', b'')
    expect(probe(m, '/w.m4a') == (0, ''), 'an mdat past 4 GB stops the walk')

    good = aiff(chunk('COMM', b'\0' * 18, 0), chunk('SSND', b'\0' * 200, 0), chunk('ID3 ', id3(3, tpub(3, 'Kompakt'), padding=0, after=b''), 0))
    for cut in (8, 12, 20, 40, len(good) - 30, len(good) - 4):
        m.fs['/t.aiff'] = good[:cut]
        n, got = probe(m, '/t.aiff')
        expect(got == '', f'an AIFF cut at {cut} bytes reads safely, without the label ({got!r})')
    m.fs['/h.wav'] = b'RIFF\0\0\0\0WAVE' + b'data' + struct.pack('<I', 0xfffffff0) + b'\0' * 40 + chunk('id3 ', id3(3, tpub(3, 'X'), after=b''), 1)
    expect(probe(m, '/h.wav') == (0, ''), 'a WAV chunk that claims nearly 4 GB stops the walk')

    # bounded: the picture in front of the comment is skipped by seeking, not read
    m = Machine()
    m.fs['/p.flac'] = flac('LABEL=Thrill Jockey', picture=5_000_000)
    probe(m, '/p.flac')
    seeks = [c for c in m.calls if c[0] == 'lseek' and c[1] == '/p.flac']
    expect(len([c for c in m.calls if c[0] == 'read']) <= 12 and any(c[2] > 5_000_000 for c in seeks), 'a 5 MB picture is seeked over, a handful of reads')
    expect(not [c for c in m.calls if c[0] == 'open' and c[1] == '/p.flac' and c[2] & 3], 'the file is opened read-only')
    m.calls.clear()
    m.fs['/p.aiff'] = aiff(chunk('COMM', b'\0' * 18, 0), chunk('SSND', b'\0' * 5_000_000, 0), chunk('ID3 ', id3(3, tpub(3, 'Kranky'), after=b''), 0))
    expect(probe(m, '/p.aiff') == (6, 'Kranky'), 'the AIFF label after 5 MB of audio')
    expect(len([c for c in m.calls if c[0] == 'read']) <= 12, '5 MB of AIFF audio is seeked over, a handful of reads')
    expect(len([c for c in m.calls if c[0] == 'open']) == len([c for c in m.calls if c[0] == 'close']), 'every open is closed')


def table_tests(ctx):
    """2. The table: merge, lookup by path and size, shared labels, persistence, prune, corrupt files, clear."""
    expect = ctx.expect
    m = Machine()
    fn(m, 'lb_acquire')
    r = merge(m, [('/a.flac', 10, 'Warp'), ('/b.flac', 20, ''), ('/c.flac', 30, 'WARP'), ('/d.flac', 40, 'Ninja Tune')])
    expect(r == 0 and ('rename', LBT, LBF) in m.calls and ('fsync', LBT) in m.calls and LBT not in m.fs, 'a merge writes the file through the tmp file, synced and renamed')
    expect(lookup(m, '/a.flac', 10) == 'Warp' and lookup(m, '/c.flac', 30) == 'Warp', 'one label in any case is one label, the first spelling kept')
    expect(lookup(m, '/b.flac', 20) == '', 'a file read without a label is known to have none ("")')
    expect(lookup(m, '/a.flac', 11) is None and lookup(m, '/z.flac', 1) is None and lookup(m, '', 1) is None, 'a changed size, an unknown path, an empty path: not read yet')
    expect(names(m) == ['Ninja Tune', 'Warp'], f'two distinct labels ({names(m)})')
    t = parse(m.fs[LBF])
    expect(t == {key('/a.flac'): (10, 'Warp'), key('/b.flac'): (20, ''), key('/c.flac'): (30, 'Warp'), key('/d.flac'): (40, 'Ninja Tune')}, f'the file holds the entries ({t})')

    # a re-read replaces the entry; a label no entry names leaves the pool
    merge(m, [('/d.flac', 41, 'Warp'), ('/e.flac', 5, 'Kranky'), ('/e.flac', 6, 'Kranky 2')])
    expect(lookup(m, '/d.flac', 41) == 'Warp' and lookup(m, '/d.flac', 40) is None, 'the new size and label replace the old')
    expect(lookup(m, '/e.flac', 6) == 'Kranky 2', 'the last of two entries for one file wins')
    expect(names(m) == ['Kranky 2', 'Warp'] and parse(m.fs[LBF]) is not None, f'labels nobody names are dropped from memory and the file ({names(m)})')
    fn(m, 'lb_release')

    # read back by the next acquire
    fn(m, 'lb_acquire')
    expect(lookup(m, '/a.flac', 10) == 'Warp' and lookup(m, '/e.flac', 6) == 'Kranky 2' and lookup(m, '/b.flac', 20) == '', 'the next acquire reads the table back')
    expect(names(m) == ['Kranky 2', 'Warp'], 'with its labels')

    # a pass drops the files nobody named, and their labels
    fn(m, 'lb_pass_begin')
    for p in ('/a.flac', '/b.flac', '/new.flac'): fn(m, 'lb_pass_seen', m.cstr(p))
    gone = fn(m, 'lb_pass_end')
    expect(gone == 3 and names(m) == ['Warp'] and lookup(m, '/e.flac', 6) is None, f'three files not named are dropped, Kranky 2 with them ({gone})')
    expect(parse(m.fs[LBF]) == {key('/a.flac'): (10, 'Warp'), key('/b.flac'): (20, '')}, 'and the file written')
    fn(m, 'lb_pass_begin'); gone = fn(m, 'lb_pass_end')
    expect(gone == 0 and lookup(m, '/a.flac', 10) == 'Warp', 'a pass that named nothing drops nothing (a library that did not load)')

    # clear
    fn(m, 'lb_clear')
    expect(LBF not in m.fs and lookup(m, '/a.flac', 10) is None and fn(m, 'lb_count') == 0, 'clear deletes the file and empties the table')
    fn(m, 'lb_release')

    # lookups by bisection
    m = Machine().count()
    paths = [f'/mnt/mmc/lib/{i:04d}.flac' for i in range(2000)]
    labels = [f'Label {i % 37}' for i in range(2000)]
    fn(m, 'lb_acquire')
    merge(m, list(zip(paths, range(1000, 3000), labels)))
    expect(all(lookup(m, p, 1000 + i) == labels[i] for i, p in enumerate(paths)), '2000 entries all found')
    expect(fn(m, 'lb_count') == 37, '37 labels')
    before = m.icount; lookup(m, paths[1234], 2234)
    expect(m.icount - before < 2000, f'a lookup is a bisection ({m.icount} instructions)')
    fn(m, 'lb_release')

    # corrupt files are ignored and replaced by the next merge
    rows, pool = [('/a.flac', 10, 1), ('/b.flac', 20, 2)], ['A', 'B']
    bad = {
        'wrong magic': table(rows, pool, magic=1),
        'the M1LB table from before WAV and AIFF were read': table(rows, pool, magic=0x424c314d),
        'wrong checksum': table(rows, pool, check=1),
        'unsorted': table(sorted(rows, key=lambda r: -key(r[0])), pool, sort=False),
        'a label index past the pool': table([('/a.flac', 10, 3)], pool),
        'a pool short of its count': table(rows, pool)[:-2],
        'an empty name in the pool': table([('/a.flac', 10, 1)], ['']),
        'a name twice in the pool': table(rows, ['A', 'A']),
        'a name twice in the pool, case aside': table(rows, ['Warp', 'WARP']),
        'garbage': b'\xff' * 64,
    }
    for what, data in bad.items():
        m = Machine(); m.fs[LBF] = data
        fn(m, 'lb_acquire')
        expect(lookup(m, '/a.flac', 10) is None and fn(m, 'lb_count') == 0, f'{what}: ignored')
        merge(m, [('/z.flac', 1, 'Z')])
        expect(parse(m.fs[LBF]) == {key('/z.flac'): (1, 'Z')}, f'{what}: the next merge writes a valid file')
        fn(m, 'lb_release')
    m = Machine(); m.fs[LBF] = table(rows, pool)
    fn(m, 'lb_acquire')
    expect(lookup(m, '/a.flac', 10) == 'A' and lookup(m, '/b.flac', 20) == 'B', 'a valid file written by the test reads')
    fn(m, 'lb_release')
    # many distinct names: the duplicate check is not quadratic (a pairwise check of 4000 names is ~8M compares)
    many = [f'Label {i:04d}' for i in range(4000)]
    m = Machine().count(); m.fs[LBF] = table([('/a.flac', 10, 4000)], many)
    before = m.icount; fn(m, 'lb_acquire', count=400000000); cost = m.icount - before
    expect(lookup(m, '/a.flac', 10) == 'Label 3999' and fn(m, 'lb_count') == 4000 and cost < 3000000, f'4000 distinct names read, the check linear ({cost} instructions)')
    fn(m, 'lb_release')

    # the card out: nothing read, nothing written
    m = Machine(); m.card_mounted = False; m.fs[LBF] = table(rows, pool)
    fn(m, 'lb_acquire')
    expect(lookup(m, '/a.flac', 10) is None, 'no card: no table')
    r = merge(m, [('/z.flac', 1, 'Z')])
    expect(r == -1 and parse(m.fs[LBF]) == {key('/a.flac'): (10, 'A'), key('/b.flac'): (20, 'B')}, 'no card: the merge writes nothing (-1)')
    fn(m, 'lb_release')

    # a song record
    m = Machine(); m.fs['/mnt/mmc/x.flac'] = b'\0' * 777
    fn(m, 'lb_acquire'); merge(m, [('/mnt/mmc/x.flac', 777, 'Erased Tapes')])
    rec = m.record(path='/mnt/mmc/x.flac'); sz = m.alloc(4)
    p = fn(m, 'lb_song', rec, sz)
    expect(p and utf8(m, p) == 'Erased Tapes' and m.word(sz) == 777, 'a record\'s label by its file\'s size')
    m.fs['/mnt/mmc/x.flac'] = b'\0' * 778
    expect(fn(m, 'lb_song', rec, sz) == 0 and m.word(sz) == 778, 'a retagged file (a new size) is not read yet, with the size to read it with')
    fn(m, 'lb_release')


# ---- name sets ----------------------------------------------------------------------------------------------------------------------------
FORMATS = ('FLAC', 'Ogg Vorbis', 'Opus', 'MP3 v2.3', 'MP3 v2.4', 'WAV', 'AIFF', 'M4A')
SINGLE = ('ALBUMARTIST',)   # a single value written to ID3 as TPE2 and to MP4 as aART


def tagged(fmt, *tags):
    """A file of fmt with tags: (key, [values]) a multi-value tag (Vorbis fields, one ID3 TXXX of NUL-separated values, one MP4 ---- item of several
    data boxes), (key, value) a single value (ALBUMARTIST: ID3 TPE2, MP4 aART)."""
    if fmt in ('FLAC', 'Ogg Vorbis', 'Opus'):
        fields = [f'{k}={v}' for k, vs in tags for v in (vs if isinstance(vs, list) else [vs])]
        return {'FLAC': flac, 'Ogg Vorbis': ogg_vorbis, 'Opus': opus}[fmt](*fields)
    if fmt == 'M4A':
        def item(k, vs):
            if not isinstance(vs, list) and k in SINGLE: return box('aART', box('data', struct.pack('>II', 1, 0) + vs.encode()))
            datas = b''.join(box('data', struct.pack('>II', 1, 0) + v.encode()) for v in (vs if isinstance(vs, list) else [vs]))
            return box('----', box('mean', b'\0' * 4 + b'com.apple.iTunes') + box('name', b'\0' * 4 + k.encode()) + datas)
        return m4a(*(item(k, vs) for k, vs in tags))
    ver = 3 if fmt in ('MP3 v2.3', 'AIFF') else 4
    def fr(k, vs):
        if not isinstance(vs, list) and k in SINGLE: return frame(ver, 'TPE2', b'\3' + vs.encode())
        return frame(ver, 'TXXX', b'\3' + k.encode() + b'\0' + b'\0'.join(v.encode() for v in (vs if isinstance(vs, list) else [vs])))
    frames = [frame(ver, 'TIT2', b'\0Song')] + [fr(k, vs) for k, vs in tags]
    if fmt == 'WAV': return wav(chunk('fmt ', b'\0' * 16, 1), chunk('data', b'\0' * 101, 1), chunk('id3 ', id3(ver, *frames, after=b''), 1))
    if fmt == 'AIFF': return aiff(chunk('COMM', b'\0' * 18, 0), chunk('SSND', b'\0' * 201, 0), chunk('ID3 ', id3(ver, *frames, after=b''), 0))
    return id3(ver, *frames)


def io(m): return tuple(sum(1 for c in m.calls if c[0] == k) for k in ('open', 'read', 'lseek'))


def names_probe_tests(ctx):
    """3. The name sets: ARTISTS, ALBUMARTISTS / ALBUM ARTISTS and the single-value album artist tags in every format, multi-value encodings, the
    split mark, precedence; the label unchanged and the file's reads the same with or without the names."""
    expect = ctx.expect
    m = Machine()
    cases = [
        ('two ARTISTS values', [('ARTISTS', ['A', 'B'])], '', 'A' + NAME + 'B' + SIDE),
        ('ALBUMARTISTS and album artists', [('AlbumArtists', ['X']), ('album artists', ['Y', 'X'])], '', SIDE + 'X' + NAME + 'Y'),
        ('one comma-joined ALBUMARTISTS: split later', [('ALBUMARTISTS', 'Graham Lambkin, Jason Lescalleet')], '', SIDE + SPLIT + 'Graham Lambkin, Jason Lescalleet'),
        ('the single album artist alone: split later', [('ALBUMARTIST', 'The Shadow Ring')], '', SIDE + SPLIT + 'The Shadow Ring'),
        ('ALBUMARTISTS beats ALBUMARTIST before it', [('ALBUMARTIST', 'Z'), ('ALBUMARTISTS', ['P', 'Q'])], '', SIDE + 'P' + NAME + 'Q'),
        ('ALBUMARTISTS beats ALBUMARTIST after it', [('ALBUMARTISTS', ['P', 'Q']), ('ALBUMARTIST', 'Z')], '', SIDE + 'P' + NAME + 'Q'),
        ('both sides and the label', [('ARTISTS', ['A', 'B']), ('LABEL', 'Kye'), ('ALBUMARTISTS', ['A'])], 'Kye', 'A' + NAME + 'B' + SIDE + SPLIT + 'A'),
        ('a repeated value once', [('ARTISTS', ['A', 'A', 'B'])], '', 'A' + NAME + 'B' + SIDE),
        ('UTF-8 names', [('ARTISTS', ['Éliane Radigue', '灰野敬二'])], '', 'Éliane Radigue' + NAME + '灰野敬二' + SIDE),
        ('ARTIST is not ARTISTS', [('ARTIST', 'Solo'), ('ALBUMARTISTSX', ['n'])], '', ''),
        ('no name tags', [('TITLE', 'x')], '', ''),
    ]
    for fmt in FORMATS:
        for what, tags, label, want in cases:
            path = f'/mnt/mmc/Music/n{abs(hash((fmt, what)))}.x'
            m.fs[path] = tagged(fmt, *tags)
            n, got_label, got = probe(m, path, LB_NAMES)
            expect(got == want and got_label == label and n == len(label.encode()), f'{fmt}, {what}: {want!r} (got {got!r}, label {got_label!r})')

    def v4(*frames): return id3(4, frame(4, 'TIT2', b'\0Song'), *frames)
    ff = {
        'TXXX:ARTISTS UTF-16, a BOM per value and a trailing NUL': (v4(frame(4, 'TXXX', b'\1' + text(1, 'ARTISTS') + text(1, 'Ünder') + text(1, 'B 𝄞') + b'\0\0')), 'Ünder' + NAME + 'B 𝄞' + SIDE),
        'TXXX:ARTISTS UTF-16BE': (v4(frame(4, 'TXXX', b'\2' + text(2, 'ARTISTS') + text(2, 'A') + text(2, 'B'))), 'A' + NAME + 'B' + SIDE),
        'TXXX:ARTISTS UTF-8, a trailing NUL': (v4(frame(4, 'TXXX', b'\3ARTISTS\0A\0B\0')), 'A' + NAME + 'B' + SIDE),
        'TXXX:ARTISTS Latin-1': (v4(frame(4, 'TXXX', b'\0ARTISTS\0Soci\xe9t\xe9\0B')), 'Société' + NAME + 'B' + SIDE),
        'TXXX:ALBUM ARTISTS UTF-16 desc': (v4(frame(4, 'TXXX', b'\1' + text(1, 'ALBUM ARTISTS') + text(1, 'X') + text(1, 'Y'))), SIDE + 'X' + NAME + 'Y'),
        'TXXX:ALBUMARTIST single': (v4(frame(4, 'TXXX', b'\3ALBUMARTIST\0Solo')), SIDE + SPLIT + 'Solo'),
        'TPE2 UTF-16': (v4(frame(4, 'TPE2', b'\1' + text(1, 'Kye'))), SIDE + SPLIT + 'Kye'),
        'TPE2: the first value': (v4(frame(4, 'TPE2', b'\3One\0Two')), SIDE + SPLIT + 'One'),
        'v2.2 TP2 and TXX': (id3(2, frame(2, 'TP2', b'\0Solo'), frame(2, 'TXX', b'\0ARTISTS\0A\0B')), 'A' + NAME + 'B' + SIDE + SPLIT + 'Solo'),
        'a v2.4 unsynchronised frame is skipped': (v4(frame(4, 'TXXX', b'\3ARTISTS\0A\0B', flags=0x0002)), ''),
        'a v2.4 grouped frame is skipped': (v4(frame(4, 'TXXX', b'\3ARTISTS\0A\0B', flags=0x0040)), ''),
        'a v2.4 compressed TPE2 is skipped': (v4(frame(4, 'TPE2', b'\3Solo', flags=0x0008)), ''),
        'a v2.3 compressed frame is skipped': (id3(3, frame(3, 'TXXX', b'\3ARTISTS\0A\0B', flags=0x0080)), ''),
        'names after the TXXX:LABEL': (v4(txxx(4, 'LABEL', 'L'), frame(4, 'TXXX', b'\3ARTISTS\0A\0B')), 'A' + NAME + 'B' + SIDE),
        'names after a 200 KB APIC': (v4(frame(4, 'APIC', b'\0image/jpeg\0\3\0' + b'\xaa' * 200000), frame(4, 'TXXX', b'\3ARTISTS\0A\0B')), 'A' + NAME + 'B' + SIDE),
        'M4A UTF-16 data': (m4a(box('----', box('mean', b'\0' * 4 + b'com.apple.iTunes') + box('name', b'\0' * 4 + b'ARTISTS') + box('data', struct.pack('>II', 2, 0) + 'スペクトル'.encode('utf-16-be')) + box('data', struct.pack('>II', 1, 0) + b'B'))), 'スペクトル' + NAME + 'B' + SIDE),
        'M4A a binary data box is not a name': (m4a(box('----', box('mean', b'\0' * 4 + b'com.apple.iTunes') + box('name', b'\0' * 4 + b'ARTISTS') + box('data', struct.pack('>II', 0x15, 0) + b'\1'))), ''),
        'M4A names after a 300 KB cover': (m4a(freeform('ARTISTS', 'A'), cover=300000), SPLIT + 'A' + SIDE),
        'FLAC names after a 300 KB picture': (flac('ARTISTS=A', 'ARTISTS=B', picture=300000), 'A' + NAME + 'B' + SIDE),
        'an empty file': (b'', ''),
    }
    for what, (data, want) in ff.items():
        m.fs['/f.x'] = data
        got = probe(m, '/f.x', LB_NAMES)[2]
        expect(got == want, f'{what}: {want!r} (got {got!r})')
    expect(probe(m, '/mnt/mmc/none.flac', LB_NAMES) == (0, '', ''), 'a missing file: no names')

    # the label is as the label-only probe reads it, and the file's opens, reads and seeks are the same with the names asked for or not
    same = io_same = True
    for what, (data, want) in list(label_cases().items()) + [(f'{fmt} names', (tagged(fmt, ('ARTISTS', ['A', 'B']), ('ALBUMARTIST', 'C'), ('LABEL', 'L')), 'L')) for fmt in FORMATS]:
        m.fs['/s.x'] = data
        a = probe(m, '/s.x'); ca = io(m)
        b = probe(m, '/s.x', LB_NAMES); cb = io(m)
        if a != (len(want.encode()), want) or b[:2] != a: same = False; print('  label', what, a, b)
        if ca != cb: io_same = False; print('  io', what, ca, cb)
    expect(same, 'every label case reads the same label with the names asked for')
    expect(io_same, 'and the same opens, reads and seeks')

    # an ID3 tag's small frames cost one read together (the frames were read one by one)
    m.fs['/w.mp3'] = id3(4, *[frame(4, f'T{c}XX' if c == 'X' else f'TIT{c}', b'\3' + bytes([48 + c % 10]) * 30) for c in range(2, 10)], frame(4, 'TXXX', b'\3ARTISTS\0A\0B'), tpub(4, 'Warp'), frame(4, 'TPE2', b'\3C'))
    r = probe(m, '/w.mp3', LB_NAMES)
    expect(r == (4, 'Warp', 'A' + NAME + 'B' + SIDE + SPLIT + 'C') and io(m)[1] <= 2, f'a tag of 11 frames: two reads ({io(m)}, {r})')
    m.fs['/w.m4a'] = m4a(freeform('ARTISTS', 'A'), freeform('LABEL', 'Warp'), box('aART', box('data', struct.pack('>II', 1, 0) + b'C')), cover=300000)
    r = probe(m, '/w.m4a', LB_NAMES)
    expect(r == (4, 'Warp', SPLIT + 'A' + SIDE + SPLIT + 'C') and io(m)[1] <= 11, f'an M4A item list after its cover: a read per box to the list, one for the list ({io(m)}, {r})')


def names_limit_tests(ctx):
    """4. The limits: past LB_PER values, a name over LB_NAME bytes or a side past the set's room, the side is empty (never a cut name); controls
    are spaces; a set too long for both sides keeps the shorter."""
    expect = ctx.expect
    m = Machine()
    a127, e127 = 'a' * 127, 'é' * 63 + 'a'
    cases = {
        '8 values kept': ([('ARTISTS', [f'N{i}' for i in range(8)])], NAME.join(f'N{i}' for i in range(8)) + SIDE),
        '9 values: the side is empty': ([('ARTISTS', [f'N{i}' for i in range(9)]), ('ALBUMARTISTS', ['X', 'Y'])], SIDE + 'X' + NAME + 'Y'),
        'a 127 byte name kept whole': ([('ARTISTS', [a127, 'B'])], a127 + NAME + 'B' + SIDE),
        'a 127 byte UTF-8 name kept whole': ([('ARTISTS', [e127, 'B'])], e127 + NAME + 'B' + SIDE),
        'a 128 byte name: the side is empty': ([('ARTISTS', ['a' * 128, 'B']), ('ALBUMARTISTS', ['X', 'Y'])], SIDE + 'X' + NAME + 'Y'),
        'a 128 byte UTF-8 name: not cut, the side is empty': ([('ARTISTS', ['é' * 64])], ''),
        'a 128 byte single album artist: none': ([('ALBUMARTIST', 'b' * 128), ('ARTISTS', ['A', 'B'])], 'A' + NAME + 'B' + SIDE),
        'a side past the set: empty': ([('ARTISTS', ['n' * 70] * 1 + [str(i) * 70 for i in range(1, 6)]), ('ALBUMARTISTS', ['X', 'Y'])], SIDE + 'X' + NAME + 'Y'),
        'both sides at 383 bytes kept': ([('ARTISTS', [a127, 'b' * 127]), ('ALBUMARTISTS', ['c' * 63, 'd' * 63])], a127 + NAME + 'b' * 127 + SIDE + 'c' * 63 + NAME + 'd' * 63),
        'both sides past the set: the longer dropped': ([('ARTISTS', ['a' * 120, 'b' * 120]), ('ALBUMARTISTS', ['c' * 80, 'd' * 80])], SIDE + 'c' * 80 + NAME + 'd' * 80),
        'controls as spaces, never a separator': ([('ARTISTS', ['A\tB', 'C\x1fD', 'E\x1eF\x1dG'])], 'A B' + NAME + 'C D' + NAME + 'E F G' + SIDE),
        'trimmed, empty values skipped': ([('ARTISTS', ['', '  ', ' A '])], SPLIT + 'A' + SIDE),
    }
    for fmt in ('FLAC', 'MP3 v2.4', 'M4A'):
        for what, (tags, want) in cases.items():
            m.fs['/n.x'] = tagged(fmt, *tags)
            got = probe(m, '/n.x', LB_NAMES)[2]
            expect(got == want, f'{fmt}, {what}: {want!r} (got {got!r})')
    m.fs['/u.mp3'] = id3(4, frame(4, 'TXXX', b'\1' + text(1, 'ARTISTS') + text(1, 'é' * 200) + text(1, 'B')), frame(4, 'TXXX', b'\0ALBUMARTISTS\0' + b'\xe9' * 64 + b'\0X'))
    expect(probe(m, '/u.mp3', LB_NAMES)[2] == '', 'UTF-16 and Latin-1 names over 127 UTF-8 bytes are not cut: the sides are empty')
    # a field the 64 KB read cuts gives no name (what is there could be half a character)
    m.fs['/c.flac'] = flac('ARTISTS=Lead', 'COMMENT=' + 'x' * 65450, 'ARTISTS=' + 'é' * 50)
    expect(probe(m, '/c.flac', LB_NAMES)[2] == SPLIT + 'Lead' + SIDE, 'a field cut by LB_READ is not a name')
    # a small buffer: what does not fit is dropped whole
    m.fs['/s.flac'] = flac('ARTISTS=Alpha', 'ARTISTS=Beta', 'ALBUMARTISTS=Gamma')
    expect(probe(m, '/s.flac', 14)[2] == SIDE + SPLIT + 'Gamma', 'a buffer too small for both sides keeps the shorter')
    expect(probe(m, '/s.flac', 5)[2] == '', 'a buffer too small for either: none')


def old_table(rows, names):
    """An "M1L2" table (before name sets): a 20 byte header and {key, size, label} entries."""
    ents = sorted((key(p), s, l) for p, s, l in rows)
    pool = b''.join(n.encode() + b'\0' for n in names)
    body = b''.join(struct.pack('<III', *e) for e in ents) + pool
    return struct.pack('<5I', OLD_MAGIC, len(ents), len(names), len(pool), fnv_plain(body)) + body


def set_of(m, path): return utf8(m, fn(m, 'lb_names', m.cstr(path)))


def names_table_tests(ctx):
    """5. The table's set pool: merge and lookup, read back, sets shared and pruned, an M1L2 table rebuilt, corrupt pools, the set limit."""
    expect = ctx.expect
    S1, S2, S3 = 'A' + NAME + 'B' + SIDE + SPLIT + 'A', SIDE + SPLIT + 'Solo', 'Ü' + SIDE
    m = Machine()
    expect(fn(m, 'lb_current') == 0, 'no table: not current')
    fn(m, 'lb_acquire')
    r = merge(m, [('/a.flac', 10, 'Warp', S1), ('/b.flac', 20, '', S2), ('/c.flac', 30, 'Warp', S1), ('/d.flac', 40, 'Mego', '')])
    expect(r == 0 and fn(m, 'lb_current') == 1, 'a merge writes a current table')
    expect((set_of(m, '/a.flac'), set_of(m, '/b.flac'), set_of(m, '/c.flac'), set_of(m, '/d.flac'), set_of(m, '/z.flac')) == (S1, S2, S1, None, None),
           'each file\'s set; none for a file without one or without an entry')
    expect(lookup(m, '/a.flac', 10) == 'Warp' and lookup(m, '/b.flac', 20) == '' and lookup(m, '/d.flac', 40) == 'Mego', 'the labels as before')
    t = parse(m.fs[LBF], sets=True)
    expect(t == {key('/a.flac'): (10, 'Warp', S1), key('/b.flac'): (20, '', S2), key('/c.flac'): (30, 'Warp', S1), key('/d.flac'): (40, 'Mego', '')}, f'the file holds them ({t})')
    expect(struct.unpack_from('<7I', m.fs[LBF])[4] == 2, 'one set shared by two files is stored once')
    fn(m, 'lb_release'); fn(m, 'lb_acquire')
    expect((set_of(m, '/a.flac'), set_of(m, '/b.flac'), set_of(m, '/d.flac')) == (S1, S2, None), 'read back by the next acquire')

    # a set no entry names leaves the pool; after the read the hash still finds the sets
    merge(m, [('/a.flac', 11, 'Warp', S3), ('/c.flac', 31, 'Warp', S2)])
    t = parse(m.fs[LBF], sets=True)
    expect(t is not None and set(v[2] for v in t.values()) == {S2, S3, ''} and struct.unpack_from('<7I', m.fs[LBF])[4] == 2, f'the unused set is dropped ({t})')
    merge(m, [('/e.flac', 5, '', S3)])
    expect(struct.unpack_from('<7I', m.fs[LBF])[4] == 2 and set_of(m, '/e.flac') == S3, 'a set already there is found again after the prune')
    fn(m, 'lb_pass_begin'); fn(m, 'lb_pass_seen', m.cstr('/b.flac')); fn(m, 'lb_pass_end')
    expect(parse(m.fs[LBF], sets=True) == {key('/b.flac'): (20, '', S2)}, 'a pass drops the files nobody named, and their sets')
    expect(fn(m, 'lb_ready') == 1, 'held with entries: ready')
    fn(m, 'lb_release')
    expect(fn(m, 'lb_ready') == 0, 'released: not ready')
    m2 = Machine(); fn(m2, 'lb_acquire')
    expect(fn(m2, 'lb_ready') == 0, 'held, no table on the card: not ready (a NULL lookup says nothing)')

    # an album side as shown (lb_album_join): a cut never ends inside a separator or a character
    out = m.malloc(64)
    join = lambda side, size: utf8(m, fn(m, 'lb_album_join', m.cstr(side), out, size))
    three = 'Anna' + NAME + 'Ben' + NAME + 'Cara'
    got = [join(three, s) for s in (64, 17, 16, 8, 7, 6, 5)]
    expect(got == ['Anna, Ben & Cara', 'Anna, Ben & Cara', 'Anna, Ben & Car', 'Anna, B', 'Anna', 'Anna', 'Anna'] and fn(m, 'lb_album_len', m.cstr(three)) == 16,
           f'cut at sizes 64 .. 5: whole separators, a name cut, a separator with nothing after it dropped ({got})')
    got = [join('ÜÜ', 4), join('Ab' + NAME + 'ÜÜ', 8)]
    expect(got == ['Ü', 'Ab & Ü'], f'a cut inside a two-byte character drops it ({got})')

    # an M1L2 table is ignored and rebuilt
    m = Machine(); m.fs[LBF] = old_table([('/a.flac', 10, 1)], ['A'])
    expect(fn(m, 'lb_current') == 0, 'an M1L2 table is not current (the Home pass reads the library again)')
    fn(m, 'lb_acquire')
    expect(lookup(m, '/a.flac', 10) is None and fn(m, 'lb_count') == 0, 'an M1L2 table is not read')
    merge(m, [('/a.flac', 10, 'A', S1)])
    expect(parse(m.fs[LBF], sets=True) == {key('/a.flac'): (10, 'A', S1)} and fn(m, 'lb_current') == 1, 'the next merge writes an M1L3 table')
    fn(m, 'lb_release')

    # corrupt set pools
    rows = [('/a.flac', 10, 1, 1), ('/b.flac', 20, 0, 2)]
    good = table(rows, ['A'], sets=[S1, S2])
    flip = bytearray(good); flip[-3] ^= 1
    bad = {
        'a set pool byte changed': bytes(flip),
        'a set index past the pool': table([('/a.flac', 10, 1, 3)], ['A'], sets=[S1, S2]),
        'a set twice in the pool': table(rows, ['A'], sets=[S1, S1]),
        'an empty set in the pool': table([('/a.flac', 10, 1, 1)], ['A'], sets=['']),
        'a set pool short of its count': table(rows, ['A'], sets=[S1, S2])[:-len(S2.encode()) - 1],
        'a set pool longer than it says': good + b'x',
    }
    for what, data in bad.items():
        m = Machine(); m.fs[LBF] = data
        fn(m, 'lb_acquire')
        expect(lookup(m, '/a.flac', 10) is None and set_of(m, '/a.flac') is None, f'{what}: ignored')
        fn(m, 'lb_release')
    m = Machine(); m.fs[LBF] = good
    fn(m, 'lb_acquire')
    expect((lookup(m, '/a.flac', 10), set_of(m, '/a.flac'), set_of(m, '/b.flac')) == ('A', S1, S2), 'a valid file written by the test reads')
    fn(m, 'lb_release')

    # past LB_MAX_SETS distinct sets a new one is none; the label is kept and the file is valid
    m = Machine()
    fn(m, 'lb_acquire')
    n = 16385
    rows = [(f'/s/{i:05d}.flac', i + 1, 'L', f'A{i}' + SIDE) for i in range(n)]
    ok = all(merge(m, rows[j:j + 2048], count=2_000_000_000) == 0 for j in range(0, n, 2048))
    t = parse(m.fs[LBF], sets=True)
    expect(ok and t is not None and struct.unpack_from('<7I', m.fs[LBF])[4] == 16384 and len(t) == n, 'the table holds 16384 sets and every entry')
    expect(set_of(m, rows[-1][0]) is None and lookup(m, rows[-1][0], n) == 'L' and set_of(m, rows[0][0]) == 'A0' + SIDE and set_of(m, rows[-2][0]) == f'A{n - 2}' + SIDE,
           'the 16385th set is none, its label kept')
    fn(m, 'lb_release'); fn(m, 'lb_acquire')
    expect(set_of(m, rows[16383][0]) == 'A16383' + SIDE and set_of(m, rows[-1][0]) is None, 'and the full table reads back (its sum checks)')
    expect(t and t[key(rows[-1][0])] == (n, 'L', ''), 'the 16385th entry is stored as read with no set (not read again until its size changes)')
    fn(m, 'lb_release')

    # past LB_SET_POOL (1 MB) bytes a new set is none, stored empty with its label; a set that still fits is kept; the file is valid and reads back
    m = Machine()
    fn(m, 'lb_acquire')
    big = lambda i: f'{i:05d}' + 'a' * 122 + NAME + 'b' * 127 + NAME + 'c' * 126 + SIDE   # 383 bytes, 384 with its NUL
    full = (1 << 20) // 384   # 2730 fit, 256 bytes left
    rows = [(f'/p/{i:05d}.flac', i + 1, 'P', big(i)) for i in range(full + 1)] + [('/p/small.flac', 7, 'P', 'S' * 200 + SIDE)]
    ok = all(merge(m, rows[j:min(j + 1024, full)], count=2_000_000_000) == 0 for j in range(0, full, 1024))   # (the over-limit set and the small one then, alone)
    ok = ok and merge(m, rows[full:full + 1], count=2_000_000_000) == 0 and merge(m, rows[full + 1:], count=2_000_000_000) == 0
    t = parse(m.fs[LBF], sets=True)
    hdr = struct.unpack_from('<7I', m.fs[LBF])
    expect(ok and t is not None and len(t) == len(rows) and hdr[4] == full + 1 and hdr[5] == full * 384 + 202, f'the pool full: {full} large sets and the small one, every entry (sets {hdr[4]}, {hdr[5]} bytes)')
    over = rows[full]
    expect(t and t[key(over[0])] == (over[1], 'P', '') and set_of(m, over[0]) is None and lookup(m, over[0], over[1]) == 'P',
           'the set past the pool is stored empty, its label kept (not read again until its size changes)')
    expect(set_of(m, '/p/small.flac') == 'S' * 200 + SIDE and set_of(m, rows[full - 1][0]) == big(full - 1), 'a set that still fits is kept, the last large one too')
    fn(m, 'lb_release'); fn(m, 'lb_acquire')
    expect(set_of(m, rows[0][0]) == big(0) and set_of(m, over[0]) is None and set_of(m, '/p/small.flac') == 'S' * 200 + SIDE, 'and the full pool reads back (its sum checks)')
    fn(m, 'lb_release')


def kept_tests(ctx):
    """6. The table kept after the last release: taken back while the file's state (size, mtime) is the same and nothing changed it in memory; never seen while nobody holds it."""
    expect = ctx.expect
    rows, pool = [('/a.flac', 10, 1), ('/b.flac', 20, 2)], ['A', 'B']
    def st(m, mtime, data=None):
        m.db = dict(m.db); m.db[LBF] = [mtime, 0, len(m.fs[LBF] if data is None else data)]
    def opened(m): return len([c for c in m.calls if c[0] == 'open' and c[1] == LBF])
    m = Machine(); m.fs[LBF] = table(rows, pool); st(m, 5)
    fn(m, 'lb_acquire')
    expect(opened(m) == 1 and lookup(m, '/a.flac', 10) == 'A', 'the first acquire reads the file')
    fn(m, 'lb_release')
    expect(lookup(m, '/a.flac', 10) is None and fn(m, 'lb_count') == 0 and fn(m, 'lb_names', m.cstr('/a.flac')) == 0, 'released: the kept table is not seen')
    fn(m, 'lb_acquire')
    expect(opened(m) == 0 and lookup(m, '/a.flac', 10) == 'A' and lookup(m, '/b.flac', 20) == 'B' and names(m) == ['A', 'B'], 'acquired again, the file the same: taken back, not read')
    fn(m, 'lb_release')
    # the file written elsewhere (a new state): read again
    m.fs[LBF] = table([('/a.flac', 10, 1)], ['C']); st(m, 6)
    fn(m, 'lb_acquire')
    expect(opened(m) == 1 and lookup(m, '/a.flac', 10) == 'C' and lookup(m, '/b.flac', 20) is None, 'a new mtime: read again')
    fn(m, 'lb_release')
    m.fs[LBF] = table([('/a.flac', 10, 1), ('/b.flac', 20, 1)], ['D']); st(m, 6)
    fn(m, 'lb_acquire')
    expect(opened(m) == 1 and lookup(m, '/b.flac', 20) == 'D', 'a new size in the same second: read again')
    fn(m, 'lb_release')
    # a merge: the table kept is the one written
    fn(m, 'lb_acquire'); merge(m, [('/c.flac', 30, 'E')]); fn(m, 'lb_release')
    fn(m, 'lb_acquire')
    expect(lookup(m, '/c.flac', 30) == 'E' and lookup(m, '/b.flac', 20) == 'D', 'after a merge the next acquire has the merged entries')
    fn(m, 'lb_release')
    # a clear: nothing kept
    fn(m, 'lb_clear')
    m.fs[LBF] = table(rows, pool); st(m, 6, m.fs[LBF])
    fn(m, 'lb_acquire')
    expect(opened(m) == 1 and lookup(m, '/a.flac', 10) == 'A', 'after a clear the next acquire reads the file')
    fn(m, 'lb_release')
    # a pass that dropped entries: the kept table is not the file's
    v = fn(m, 'lb_version')
    fn(m, 'lb_acquire'); fn(m, 'lb_pass_begin'); fn(m, 'lb_pass_seen', m.cstr('/a.flac')); fn(m, 'lb_pass_end'); fn(m, 'lb_release')
    expect(fn(m, 'lb_version') != v, 'a pass that dropped entries changes the version')
    fn(m, 'lb_acquire')
    expect(lookup(m, '/b.flac', 20) is None and lookup(m, '/a.flac', 10) == 'A', 'and the next acquire has what the pass left')
    fn(m, 'lb_release')
    # no state (no card, or the file does not stat): read each time
    m = Machine(); m.fs[LBF] = table(rows, pool)
    fn(m, 'lb_acquire'); fn(m, 'lb_release'); fn(m, 'lb_acquire')
    expect(opened(m) == 1 and lookup(m, '/a.flac', 10) == 'A', 'a file that does not stat: read each time')
    fn(m, 'lb_release')
    # the kept table is capped (LB_KEEP_MAX, 512 KiB of file: about 27k tracks): a file at the cap is kept, a larger one is read each time and nothing stays resident
    for n, want in ((32000, 0), (33000, 1)):
        data = table([(f'/a{i}.flac', 10, 1) for i in range(n)], pool)
        m = Machine(); m.fs[LBF] = data; st(m, 5)
        fn(m, 'lb_acquire', count=400000000); fn(m, 'lb_release'); fn(m, 'lb_acquire', count=400000000)
        expect((len(data) <= 512 << 10) == (want == 0) and opened(m) == want and lookup(m, '/a7.flac', 10) == 'A',
               f'a file of {len(data)} bytes: the second acquire opens it {want} time(s) ({opened(m)})')
        fn(m, 'lb_release')
    # nested holds: kept only at the last release
    m = Machine(); m.fs[LBF] = table(rows, pool); st(m, 5)
    fn(m, 'lb_acquire'); fn(m, 'lb_acquire'); fn(m, 'lb_release')
    expect(lookup(m, '/a.flac', 10) == 'A', 'still held: the table is seen')
    fn(m, 'lb_release')
    expect(lookup(m, '/a.flac', 10) is None, 'the last release: not seen')


SECTIONS = [probe_tests, table_tests, names_probe_tests, names_limit_tests, names_table_tests, kept_tests]
