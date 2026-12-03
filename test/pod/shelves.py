"""Shelves (patch/shelves.c): the reader of Onpu's shelf files in /mnt/mmc/Music (which files are shelves, their names, entries resolved to library albums,
grouping, merging and dropping, what a read costs, the lazy cover keys, the kill switch, the data's lifetime). The compiled payload runs under Unicorn."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

DIR = '/mnt/mmc/Music'
KILL = '/mnt/mmc/m1plus-off'


def fn(m, name, *args, count=40000000):
    r = m.call(PSYMS[name], a0=args[0] if args else 0, a1=args[1] if len(args) > 1 else 0, count=count)
    return r - (1 << 32) if r >= 1 << 31 and name in ('sh_read', 'sh_find', 'sh_has') else r


def text(m, a): return bytes(m.u.mem_read(a, 1024)).split(b'\0')[0].decode() if a else None


def shelf(name='Shelf', entries=(), sid='S1', nl='\n', bom=False, playlist=True):
    """Onpu's file: #EXTM3U, #PLAYLIST, #ONPU-SHELF, then #EXTINF and a path per entry."""
    lines = ['#EXTM3U'] + ([f'#PLAYLIST:{name}'] if playlist else []) + [f'#ONPU-SHELF:{sid}']
    for e in entries: lines += ['#EXTINF:200,Artist - Title', e]
    return (b'\xef\xbb\xbf' if bom else b'') + (nl.join(lines) + nl).encode()


def machine(files, songs=(), dirs=()):
    """A card: files {name: bytes} in DIR (listed in that order, regular files, each with a stat entry), folders `dirs` listed among them, and the library's song rows
    [(path, album)]."""
    m = Machine()
    m.db = {DIR: [1000, 0, 0]}
    m.listing[DIR] = [(n, 8) for n in files] + [(d, 4) for d in dirs]
    for n, data in files.items():
        m.fs[f'{DIR}/{n}'] = data; m.db[f'{DIR}/{n}'] = [500, 0, len(data)]
    m.class_lists[O['CLASS_ALL_SONGS']] = [m.record(album=a, path=p, rid=i + 1) for i, (p, a) in enumerate(songs)]
    return m


def names(m): return [text(m, fn(m, 'sh_name', i)) for i in range(fn(m, 'sh_count'))]


def titles(m, i=0): return [text(m, fn(m, 'sh_title', i, a)) for a in range(fn(m, 'sh_albums', i))]


def library_reads(m): return sum(1 for c in m.calls if c[:2] == ('loadLocalClassList', O['CLASS_ALL_SONGS']))


def shelf_opens(m): return [c[1] for c in m.calls if c[0] == 'open' and c[1].lower().endswith('.m3u8')]


def scan_tests(ctx):
    """1. Which files are shelves: *.m3u8 in the folder (any case), not ._ files, folders, plain playlists, files over 256 KB or with the mark past the first 4 KB; at most 64."""
    expect = ctx.expect
    m = machine({'a.m3u8': shelf('a'), 'B.M3U8': shelf('B'), '._a.m3u8': shelf('dot'), 'plain.m3u8': b'#EXTM3U\n#PLAYLIST:plain\nx/1.flac\n',
                 'big.m3u8': shelf('big'), 'notes.txt': shelf('notes')}, dirs=('Sub', 'Dir.m3u8'))
    m.db[f'{DIR}/big.m3u8'][2] = 262145
    m.listing[f'{DIR}/Sub'] = [('deep.m3u8', 8)]; m.fs[f'{DIR}/Sub/deep.m3u8'] = shelf('deep'); m.db[f'{DIR}/Sub/deep.m3u8'] = [500, 0, 50]
    m.db[f'{DIR}/Dir.m3u8'] = [500, 0, 0]
    fn(m, 'sh_acquire')
    n = fn(m, 'sh_read')
    opened = shelf_opens(m)
    expect(n == 2 and names(m) == ['a', 'B'], f'two shelves, in name order, ASCII case aside ({n}, {names(m)})')
    expect(f'{DIR}/big.m3u8' not in opened and f'{DIR}/._a.m3u8' not in opened and not any('Sub' in p or 'Dir' in p for p in opened),
           f'a file over 256 KB, a ._ file and folders are not read ({opened})')
    expect(fn(m, 'sh_find', m.cstr('B')) == 1 and fn(m, 'sh_find', m.cstr('b')) == -1 and fn(m, 'sh_find', m.cstr('plain')) == -1, 'sh_find: the exact name')
    expect(fn(m, 'sh_name', 2) and text(m, fn(m, 'sh_name', 2)) == '' and fn(m, 'sh_albums', 5) == 0 and fn(m, 'sh_missing', 5) == 0 and text(m, fn(m, 'sh_title', 0, 0)) == ''
           and fn(m, 'sh_key', 0, 0) == 0 and fn(m, 'sh_has', 9, m.cstr('x')) == -1, 'out of range: "", 0, -1')
    fn(m, 'sh_release')

    m = machine({'.hack.m3u8': shelf('hack'), '._Rainy.m3u8': shelf('Rainy')})
    fn(m, 'sh_acquire')
    n = fn(m, 'sh_read')
    expect(n == 1 and names(m) == ['hack'] and f'{DIR}/._Rainy.m3u8' not in shelf_opens(m), f'a leading-dot shelf is listed, an AppleDouble ._ file is not ({n}, {names(m)})')
    fn(m, 'sh_release')

    m = machine({f's{i:02d}.m3u8': shelf(f'Shelf {i:02d}') for i in range(65)})
    fn(m, 'sh_acquire')
    n = fn(m, 'sh_read')
    expect(n == 64 and fn(m, 'sh_count') == 64 and names(m) == [f'Shelf {i:02d}' for i in range(64)], f'65 shelves: the first 64 are kept ({n})')
    fn(m, 'sh_release')

    late = b'#EXTM3U\n#PLAYLIST:Late\n#' + b'x' * 4100 + b'\n#ONPU-SHELF:S1\nA/1.flac\n'
    edge = b'#EXTM3U\n#' + b'x' * 4074 + b'\n#ONPU-SHELF:S1\n'   # the mark ends at byte 4096
    m = machine({'late.m3u8': late, 'edge.m3u8': edge})
    fn(m, 'sh_acquire')
    expect(fn(m, 'sh_read') == 1 and names(m) == ['edge'], f'the mark after the first 4096 bytes: not a shelf; one that ends at byte 4096 is ({names(m)})')
    fn(m, 'sh_release')

    m = machine({})
    del m.listing[DIR]
    fn(m, 'sh_acquire')
    expect(fn(m, 'sh_read') == 0 and fn(m, 'sh_count') == 0, 'no Music folder: no shelves')
    fn(m, 'sh_release')


def name_tests(ctx):
    """2. A shelf's name: its #PLAYLIST line (CR LF lines too), else the file name without its extension; a BOM is skipped."""
    expect = ctx.expect
    m = machine({'r.m3u8': shelf('Rainy Sunday', nl='\r\n'), 'Late night.m3u8': shelf(playlist=False), 'bom.m3u8': shelf('With BOM', bom=True),
                 'blank.m3u8': shelf('  ')})
    fn(m, 'sh_acquire')
    fn(m, 'sh_read')
    expect(names(m) == ['blank', 'Late night', 'Rainy Sunday', 'With BOM'], f'names: #PLAYLIST, the file name, after a BOM, a blank #PLAYLIST ({names(m)})')
    fn(m, 'sh_release')


def resolve_tests(ctx):
    """3. Entries resolved against the folder: relative paths, .. and ., absolute paths; the album title is the song row's own spelling; an entry with no row is missing."""
    expect = ctx.expect
    entries = ['坂本龍一/Async/01.flac', '../Music/Nick Drake/Pink Moon/01.flac', './Blue/01.flac', '/mnt/mmc/Other/Odd/01.flac', '../../../../../Root/01.flac',
               'Gone/01.flac', 'Long/' + 'x' * 1020 + '/01.flac']
    songs = [(f'{DIR}/坂本龍一/Async/01.flac', 'async'), (f'{DIR}/Nick Drake/Pink Moon/01.flac', 'Pink Moon'), (f'{DIR}/Blue/01.flac', 'Blue'),
             ('/mnt/mmc/Other/Odd/01.flac', 'Odd'), ('/Root/01.flac', 'Root'), (f'{DIR}/Long/' + 'x' * 1020 + '/01.flac', 'Long')]
    m = machine({'r.m3u8': shelf('R', entries)}, songs)
    fn(m, 'sh_acquire')
    fn(m, 'sh_read')
    expect(titles(m) == ['async', 'Pink Moon', 'Blue', 'Odd', 'Root'], f'titles as the song rows spell them ({titles(m)})')
    expect(fn(m, 'sh_missing', 0) == 2, f'the entry with no song row and the one over 1023 bytes are missing ({fn(m, "sh_missing", 0)})')
    fn(m, 'sh_release')


def group_tests(ctx):
    """4. Groups: consecutive entries of one folder are one album; consecutive groups of one title merge; the first entry found names the group; an empty album is missing."""
    expect = ctx.expect
    entries = ['A/1.flac', 'A/2.flac', 'A/3.flac', 'B/1.flac', 'B/2.flac', 'X/CD1/1.flac', 'X/CD2/1.flac', 'C/1.flac', 'C/2.flac', 'E/1.flac']
    songs = [(f'{DIR}/A/{i}.flac', 'Alpha') for i in (1, 2, 3)] + [(f'{DIR}/B/{i}.flac', 'Beta') for i in (1, 2)] + \
            [(f'{DIR}/X/CD1/1.flac', 'Big Album'), (f'{DIR}/X/CD2/1.flac', 'big album'), (f'{DIR}/C/2.flac', 'Gamma'), (f'{DIR}/E/1.flac', '')]
    m = machine({'g.m3u8': shelf('G', entries)}, songs)
    fn(m, 'sh_acquire')
    fn(m, 'sh_read')
    expect(titles(m) == ['Alpha', 'Beta', 'Big Album', 'Gamma'], f'A, B, the two discs as one, C by its second file ({titles(m)})')
    expect(fn(m, 'sh_missing', 0) == 1, f'the album with an empty title is missing ({fn(m, "sh_missing", 0)})')
    fn(m, 'sh_release')

    entries = [f'F{i}/1.flac' for i in range(514)]
    m = machine({'f.m3u8': shelf('F', entries)}, [(f'{DIR}/F{i}/1.flac', f'Album {i}') for i in range(514)])
    fn(m, 'sh_acquire')
    fn(m, 'sh_read', count=400000000)
    expect(fn(m, 'sh_albums', 0) == 512 and fn(m, 'sh_missing', 0) == 2 and text(m, fn(m, 'sh_title', 0, 511)) == 'Album 511',
           f'512 albums kept, the rest missing ({fn(m, "sh_albums", 0)}, {fn(m, "sh_missing", 0)})')
    fn(m, 'sh_release')


def dedupe_tests(ctx):
    """5. An album again later on the shelf shows once, at its first place, and is not missing; sh_has finds it without case."""
    expect = ctx.expect
    m = machine({'d.m3u8': shelf('D', ['A/1.flac', 'B/1.flac', 'A2/1.flac'])}, [(f'{DIR}/A/1.flac', 'A'), (f'{DIR}/B/1.flac', 'B'), (f'{DIR}/A2/1.flac', 'A')])
    fn(m, 'sh_acquire')
    fn(m, 'sh_read')
    expect(fn(m, 'sh_albums', 0) == 2 and titles(m) == ['A', 'B'] and fn(m, 'sh_missing', 0) == 0, f'A, B, A: two albums, none missing ({titles(m)})')
    expect(fn(m, 'sh_has', 0, m.cstr('a')) == 0 and fn(m, 'sh_has', 0, m.cstr('B')) == 1 and fn(m, 'sh_has', 0, m.cstr('C')) == -1, 'sh_has: the position, ASCII case aside')
    fn(m, 'sh_release')


def cost_tests(ctx):
    """6. One library read per re-parse; a read with nothing changed opens no shelf; a changed size re-parses once."""
    expect = ctx.expect
    songs = [(f'{DIR}/{c}/1.flac', c) for c in 'ABC']
    m = machine({f'{c}.m3u8': shelf(c, [f'{c}/1.flac']) for c in 'ABC'}, songs)
    fn(m, 'sh_acquire')
    g0 = fn(m, 'sh_gen')
    n = fn(m, 'sh_read')
    expect(n == 3 and library_reads(m) == 1 and fn(m, 'sh_gen') != g0, f'three shelves: one library read ({n}, {library_reads(m)})')
    g1 = fn(m, 'sh_gen')
    n = fn(m, 'sh_read')
    expect(n == 3 and library_reads(m) == 0 and not shelf_opens(m) and fn(m, 'sh_gen') == g1, f'nothing changed: no library read, no shelf opened ({shelf_opens(m)})')
    m.db[f'{DIR}/B.m3u8'][2] += 1
    n = fn(m, 'sh_read')
    expect(n == 3 and library_reads(m) == 1 and len(shelf_opens(m)) == 3 and fn(m, 'sh_gen') == g1 + 1, f'a size changed: re-parsed once ({library_reads(m)})')
    n = fn(m, 'sh_read')
    expect(library_reads(m) == 0 and fn(m, 'sh_gen') == g1 + 1, 'then nothing again')
    m.db[f'{DIR}/A.m3u8'][0] += 1
    fn(m, 'sh_read')
    expect(library_reads(m) == 1, 'a file\'s mtime changed: re-parsed')
    m.db[DIR][0] += 1
    fn(m, 'sh_read')
    expect(library_reads(m) == 1, 'the folder\'s mtime changed: re-parsed')
    fn(m, 'sh_release')

    m = machine({'e.m3u8': shelf('Empty')})
    fn(m, 'sh_acquire')
    expect(fn(m, 'sh_read') == 1 and library_reads(m) == 0, 'a shelf with no entries: no library read')
    fn(m, 'sh_release')


def key_tests(ctx):
    """7. sh_key: cc_album_rep_key of the title, asked once."""
    expect = ctx.expect
    m = machine({'k.m3u8': shelf('K', ['A/1.flac'])}, [(f'{DIR}/A/1.flac', 'Async')])
    m.class_lists[O['CLASS_ALBUMS']] = [m.record(album='Async', artist='Ryuichi Sakamoto', path=f'{DIR}/A/1.flac', rid=1)]
    fn(m, 'sh_acquire')
    fn(m, 'sh_read')
    def asked(m): return [c[2] for c in m.calls if c[0] == 'toolsQueryDbTable']
    k = fn(m, 'sh_key', 0, 0)
    q = asked(m)
    expect(k == album_key('Ryuichi Sakamoto', 'Async') and q == [f"{pod.ALBUM_HEAD} where album='Async' COLLATE NOCASE{pod.ALBUM_GROUP}"], f'the album record\'s key, one query ({q})')
    k2 = fn(m, 'sh_key', 0, 0)
    expect(k2 == k and not asked(m), 'the second ask: kept, no query')
    fn(m, 'sh_release')


def off_tests(ctx):
    """8. The kill switch: nothing is read."""
    expect = ctx.expect
    m = machine({'a.m3u8': shelf('a', ['A/1.flac'])}, [(f'{DIR}/A/1.flac', 'A')])
    m.present.add(KILL)
    fn(m, 'sh_acquire')
    n = fn(m, 'sh_read')
    expect(n == 0 and not any(c[0] in ('opendir', 'open', '__xstat') for c in m.calls) and library_reads(m) == 0 and fn(m, 'sh_count') == 0, f'off: no shelves, nothing read ({m.calls})')
    m.present.discard(KILL)
    expect(fn(m, 'sh_read') == 1, 'on again: read')
    gen = fn(m, 'sh_gen')
    m.present.add(KILL)
    expect(fn(m, 'sh_read') == 0 and fn(m, 'sh_count') == 0, 'off after a read: none')
    expect(fn(m, 'sh_gen') != gen, 'off after a read: gen moved (pages rebuild)')
    gen = fn(m, 'sh_gen')
    expect(fn(m, 'sh_read') == 0 and fn(m, 'sh_gen') == gen, 'off again: gen stays')
    fn(m, 'sh_release')


def release_tests(ctx):
    """9. The last release frees the data and forgets the signature: the next read re-parses."""
    expect = ctx.expect
    m = machine({'a.m3u8': shelf('a', ['A/1.flac'])}, [(f'{DIR}/A/1.flac', 'A')])
    fn(m, 'sh_acquire'); fn(m, 'sh_acquire')
    fn(m, 'sh_read'); fn(m, 'sh_release')
    expect(fn(m, 'sh_count') == 1, 'one page still holds it')
    fn(m, 'sh_release')
    expect(fn(m, 'sh_count') == 0, 'the last release frees it')
    fn(m, 'sh_acquire')
    n = fn(m, 'sh_read')
    expect(n == 1 and library_reads(m) == 1, f'and the next read re-parses ({library_reads(m)})')
    fn(m, 'sh_release')


SECTIONS = [scan_tests, name_tests, resolve_tests, group_tests, dedupe_tests, cost_tests, key_tests, off_tests, release_tests]
