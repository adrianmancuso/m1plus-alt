"""The seen record and the Unheard list (patch/unheard.c, docs/modules/unheard.md): the first update on a card (the log made, every album stamped with #SINCE, nothing unheard),
a later album appended with the time now, the rule (heard, marked heard, marked unheard after the last time heard), the order (waiting longest first, then the title), a clock that is
not set, nothing written when nothing is new, what an update costs (one album-list query, one append) and the kill switch. The compiled payload runs under Unicorn through the
listening tests' machine."""
import os
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

listens = sibling('listens')
U = cdefs.defines(os.path.join(ROOT, 'patch', 'unheard.h'), strings=True)
SEEN = '/mnt/mmc/.m1plus/seen'
LOG, HEADER, KILL = listens.LOG, listens.HEADER, listens.KILL
T0 = listens.scrobble.WALL
ID = [5000]
DAY = 3 * 86400   # past the grace window (UH_GRACE_S)


def machine(titles=()):
    m = listens.machine()
    m.wall = T0
    library(m, titles)
    return m


def library(m, titles):
    """The album list the stock query returns: one record per title."""
    rows = []
    for t in titles:
        ID[0] += 1
        rows.append(m.record(album=t, artist='Artist', path=f'/mnt/mmc/Music/{t}/1.flac', rid=ID[0]))
    m.class_lists[O['CLASS_ALBUMS']] = rows


def run(m, name, a0=0, a1=0, a2=0):
    r = m.call(PSYMS[name], a0=a0, a1=a1, a2=a2, count=400000000)
    m.log = getattr(m, 'log', []) + m.calls
    return r


def update(m): m.calls = []; return run(m, 'uh_update')


def seen(m): return m.fs.get(SEEN, b'').decode('utf-8')


def unheard(m, hold=True, size=64):
    """uh_list as the page calls it: [(title, key)] in order; the page holds the view."""
    keys, titles = m.alloc(4 * size), m.alloc(4 * size)
    if hold: run(m, 'lg_acquire')
    n = run(m, 'uh_list', keys, titles, size)
    out = [(m.read_cstr(m.word(titles + 4 * i)), m.word(keys + 4 * i)) for i in range(n)]
    if hold: run(m, 'lg_release')
    return out


def names(m): return [t for t, _ in unheard(m)]


def queries(m): return [c for c in m.calls if c[0] == 'toolsQueryDbTable']


def seen_writes(m): return [c for c in m.calls if c[0] == 'write' and c[1] == SEEN]


def card_touched(m): return [c for c in m.calls if c[0] in ('open', '__xstat', 'toolsQueryDbTable', 'mkdir') and (c[0] == 'toolsQueryDbTable' or c[1].startswith('/mnt/mmc/.m1plus'))]


def hear(m, title, t, kind='H'):
    """A line of the listening log appended (the log must exist)."""
    m.fs[LOG] = m.fs[LOG] + f'{t}\t{kind}\tMusic/{title}\t{title}\tArtist\n'.encode()
    m.mtime[LOG] = m.mtime.get(LOG, 0) + 1


def seen_tests(ctx):
    """First update: the log with #SINCE, seen with every album at #SINCE, nothing unheard; a later album is appended with the time now and listed; nothing new: no write."""
    expect = ctx.expect
    expect(U['UH_MAX'] == 8192, 'seen: 8192 titles kept')
    m = machine(['Alpha', 'Beta', 'Gamma'])
    expect(update(m) == 1, 'the first update on a library of three albums: done')
    expect(m.fs.get(LOG, b'').decode() == f'{HEADER}#SINCE\t{T0}\n', f'the log made with its #SINCE ({m.fs.get(LOG)!r})')
    expect(seen(m) == ''.join(f'{T0}\t{t}\n' for t in ('Alpha', 'Beta', 'Gamma')), f'seen holds the three at #SINCE ({seen(m)!r})')
    expect(len(queries(m)) == 1 and queries(m)[0][1:] == ('/mnt/data/database.db', pod.ALBUM_SQL, 0x4e93c8, 0), f'one album-list query, as na_end asks it ({queries(m)})')
    expect(len(seen_writes(m)) == 1 and [c[0] for c in m.calls if c[1:2] == (SEEN,) and c[0] in ('open', 'write', 'fsync', 'close')] == ['open', 'write', 'fsync', 'close'],
           'one append: open, write, fsync, close')
    expect(names(m) == [], 'nothing unheard: the library was there before the log')
    m.wall = T0 + DAY + 500
    expect(update(m) == 1 and not seen_writes(m) and seen(m).count('\n') == 3 and len(queries(m)) == 1, 'nothing new: no write, one query')
    library(m, ['Alpha', 'Beta', 'Gamma', 'Delta'])
    m.wall = T0 + DAY + 1000
    expect(update(m) == 1 and seen(m).endswith(f'{T0 + DAY + 1000}\tDelta\n') and seen(m).count('\n') == 4 and len(seen_writes(m)) == 1 and seen_writes(m)[0][2] == f'{T0 + DAY + 1000}\tDelta\n'.encode(),
           f'a fourth album: appended, the time now, alone ({seen(m)!r})')
    expect(names(m) == ['Delta'], f'and listed ({names(m)})')
    expect(unheard(m)[0][1] == fnv_fold('delta'), 'its key is lg_key (the ASCII-lowercased title)')
    # the log is not made again nor its #SINCE changed
    expect(m.fs[LOG].decode() == f'{HEADER}#SINCE\t{T0}\n', 'the log unchanged')
    # an existing log: its #SINCE stamps the first update, not now
    m = machine(['Alpha']); m.fs[LOG] = f'{HEADER}#SINCE\t{T0 - 9000}\n'.encode(); m.mtime = {LOG: 5}
    m.wall = T0 + 77
    update(m)
    expect(seen(m) == f'{T0 - 9000}\tAlpha\n', f'the first update stamps #SINCE of the log that was there ({seen(m)!r})')
    # a partial last line (power went mid-write) is not joined; the album list's rows that are not albums are skipped
    m = machine(['Alpha']); update(m)
    m.fs[SEEN] += b'1800000009\tBr'
    library(m, ['Alpha', 'Brave', ''])
    m.class_lists[O['CLASS_ALBUMS']] += [m.all_songs('Artist')]
    m.wall = T0 + DAY + 2000
    update(m)
    expect(seen(m) == f'{T0}\tAlpha\n1800000009\tBr\n{T0 + DAY + 2000}\tBrave\n', f'a cut last line gets its newline before the next ({seen(m)!r})')
    # titles as the log keeps them: tabs and newlines are spaces, cut at 255 bytes whole
    m = machine(['A\tB\nC', 'é' * 200]); update(m)
    lines = seen(m).split('\n')
    expect(lines[0] == f'{T0}\tA B C' and lines[1].split('\t')[1] == 'é' * 127 and lines[2] == '', f'a title as the log keeps it ({lines!r})')
    run(m, 'lg_acquire'); library(m, ['A\tB\nC', 'é' * 200, 'New\tOne']); m.wall = T0 + DAY + 10; update(m)
    expect(names(m) == ['New One'] and run(m, 'uh_is', m.cstr('New\tOne')) == 1 and run(m, 'uh_is', m.cstr('A B C')) == 0, f'uh_is normalises the title ({names(m)})')
    run(m, 'lg_release')


def rule_tests(ctx):
    """Unheard: first seen after #SINCE and never heard, or marked unheard after the last time heard; heard, marked heard or seen at #SINCE: not; waiting longest first, then title."""
    expect = ctx.expect
    m = machine(['Old']); update(m)
    library(m, ['Old', 'Delta', 'Echo', 'bravo', 'Alpha']); m.wall = T0 + DAY + 1000
    update(m)
    got = names(m)
    expect(got == ['Alpha', 'bravo', 'Delta', 'Echo'], f'four albums seen together: by title, ASCII case aside ({got})')
    library(m, ['Old', 'Delta', 'Echo', 'bravo', 'Alpha', 'Zulu', 'Yankee']); m.wall = T0 + DAY + 2000
    update(m)
    got = names(m)
    expect(got == ['Alpha', 'bravo', 'Delta', 'Echo', 'Yankee', 'Zulu'], f'two later albums come after the older: waiting longest first ({got})')
    expect(run(m, 'uh_is', m.cstr('Old')) == 0 and run(m, 'uh_is', m.cstr('echo')) == 1 and run(m, 'uh_is', m.cstr('Nothing')) == 0, 'uh_is: at #SINCE no, a waiting one yes (case aside), an unknown title no')
    hear(m, 'Echo', T0 + DAY + 2100)
    got = names(m)
    expect('Echo' not in got and len(got) == 5, f'heard: gone ({got})')
    expect(run(m, 'uh_is', m.cstr('Echo')) == 0, 'uh_is: heard, no')
    hear(m, 'Echo', T0 + DAY + 2200, 'U')
    got = names(m)
    expect(got[-1] == 'Zulu' and 'Echo' in got and got.index('Echo') == 3, f'marked unheard after the last time heard: back, at the time it first waited ({got})')
    hear(m, 'Delta', T0 + DAY + 2300, 'M')
    expect('Delta' not in names(m), 'marked heard: not unheard though never heard')
    hear(m, 'Delta', T0 + DAY + 2400, 'U')
    expect('Delta' in names(m), 'marked unheard after: unheard again')
    hear(m, 'Delta', T0 + DAY + 2500)
    expect('Delta' not in names(m), 'heard after the mark: gone')
    # a title in seen that the log marks only before it was seen: still unheard (M before: nothing; U earlier than the last heard: not)
    m = machine(['Old']); update(m)
    library(m, ['Old', 'Fresh']); m.wall = T0 + DAY + 50; update(m)
    hear(m, 'Fresh', T0 + DAY + 60); hear(m, 'Fresh', T0 + DAY + 55, 'U')
    expect(names(m) == [], 'an U line older than the last heard does not bring it back')
    # entries of seen at or before #SINCE are never unheard, whatever the log has
    m = machine(['Old']); update(m); m.fs[SEEN] += f'{T0 - 5}\tAncient\n{T0}\tAtSince\n'.encode()
    expect(names(m) == [] and run(m, 'uh_is', m.cstr('Ancient')) == 0, 'seen at or before #SINCE: not unheard')
    # a title twice in seen: the earliest line (the first in the file) is its time
    m.fs[SEEN] += f'{T0 + DAY + 900}\tOld\n'.encode()
    expect(names(m) == [], f'a title twice in seen keeps its first line (at #SINCE: not unheard) ({names(m)})')
    # max limits the list
    library(m, ['Old', 'One', 'Two']); m.wall = T0 + DAY + 3000; update(m)
    keys, titles = m.alloc(16), m.alloc(16)
    run(m, 'lg_acquire'); n = run(m, 'uh_list', keys, titles, 1); run(m, 'lg_release')
    expect(n == 1, 'max 1: one')


def clock_tests(ctx):
    """An unset clock: nothing appended, 0, and seen as it was."""
    expect = ctx.expect
    m = machine(['Alpha']); update(m)
    before = seen(m)
    library(m, ['Alpha', 'Beta']); m.wall = 100
    expect(update(m) == 0 and seen(m) == before and not seen_writes(m), 'the clock not set: 0, nothing appended')
    m.wall = T0 + DAY + 30
    expect(update(m) == 1 and seen(m).endswith(f'{T0 + DAY + 30}\tBeta\n'), 'the clock set: appended')
    m = machine(['Alpha']); m.wall = 100
    expect(update(m) == 0 and LOG not in m.fs and SEEN not in m.fs, 'the clock not set on a new card: no log, no seen')
    m = machine(['Alpha']); m.fs[LOG] = b'#SOMETHING\n'; m.mtime = {LOG: 1}
    expect(update(m) == 0 and SEEN not in m.fs, 'a log without its header (no #SINCE): 0, nothing appended')


def cost_tests(ctx):
    """One album-list query per update (none from uh_list / uh_is), nothing read under the kill switch or with no card, the cap on seen, the album list failing."""
    expect = ctx.expect
    m = machine(['A', 'B']); update(m)
    unheard(m); run(m, 'lg_acquire'); run(m, 'uh_is', m.cstr('A')); run(m, 'lg_release')
    expect(not queries(m), 'uh_list and uh_is ask the database nothing')
    m = machine(['Alpha']); m.present.add(KILL)
    m.calls = []
    r = (run(m, 'uh_update'), len(unheard(m, hold=False)), run(m, 'uh_is', m.cstr('Alpha')))
    expect(r == (0, 0, 0) and not card_touched(m) and not m.fs.get(SEEN) and not m.fs.get(LOG), f'the kill switch: 0, 0, 0, nothing read or written ({r}, {card_touched(m)})')
    m = machine(['Alpha']); m.card_mounted = False
    m.calls = []
    r = (run(m, 'uh_update'), len(unheard(m, hold=False)), run(m, 'uh_is', m.cstr('Alpha')))
    expect(r == (0, 0, 0) and not card_touched(m), f'no card: 0, 0, 0, nothing read ({r}, {card_touched(m)})')
    m = machine(['Alpha']); m.album_query_fails = True
    expect(update(m) == 0 and SEEN not in m.fs, 'the album list failing: 0, nothing appended')
    m = machine(['Alpha']); m.fail.add(('open', SEEN)); update(m)
    expect(update(m) == 0, 'seen that cannot be written: 0')
    # a full seen: UH_MAX lines, none appended; still listed
    m = machine(['Alpha']); update(m)
    m.fs[SEEN] = ''.join(f'{T0 + 1 + i}\tT{i:05d}\n' for i in range(U['UH_MAX'])).encode()
    library(m, ['Alpha', 'Brand New']); m.wall = T0 + DAY + 99999
    expect(update(m) == 1 and not seen_writes(m) and seen(m).count('\n') == U['UH_MAX'], 'UH_MAX titles in seen: none appended')
    got = unheard(m, size=U['UH_MAX'] + 4)
    expect(len(got) == U['UH_MAX'] and got[0][0] == 'T00000' and got[-1][0] == f'T{U["UH_MAX"] - 1:05d}', f'all of them listed, oldest first ({len(got)})')
    # the pool of titles: a second uh_list replaces it, uh_free frees it
    m = machine(['A']); update(m); library(m, ['A', 'B']); m.wall = T0 + DAY + 5; update(m)
    keys, titles = m.alloc(16), m.alloc(16)
    run(m, 'lg_acquire'); n = run(m, 'uh_list', keys, titles, 4); pool = m.word(titles); run(m, 'lg_release')
    expect(n == 1 and pool, 'one title listed, in a pool')
    m.calls = []; run(m, 'uh_free')
    expect([c for c in m.calls if c[0] == 'free'] == [('free', pool)], f'uh_free frees the pool uh_list gave ({[c for c in m.calls if c[0] == "free"]})')
    m.calls = []; run(m, 'uh_free')
    expect(not [c for c in m.calls if c[0] == 'free'], 'a second uh_free does nothing')


def grace_tests(ctx):
    """An album found in the first UH_GRACE_S after #SINCE is stamped #SINCE (a library still being scanned, or the card's first update seeing the old card's albums): not unheard;
    one found later is stamped now."""
    expect = ctx.expect
    expect(U['UH_GRACE_S'] == 86400, 'a day of grace')
    m = machine(['Alpha']); update(m)
    library(m, ['Alpha', 'Beta']); m.wall = T0 + 3600
    update(m)
    expect(seen(m).endswith(f'{T0}\tBeta\n') and names(m) == [], f'an hour after #SINCE: stamped #SINCE, not listed ({seen(m)!r}, {names(m)})')
    library(m, ['Alpha', 'Beta', 'Gamma']); m.wall = T0 + 86399
    update(m)
    expect(seen(m).endswith(f'{T0}\tGamma\n') and names(m) == [], 'the last second of the window: still #SINCE')
    library(m, ['Alpha', 'Beta', 'Gamma', 'Delta']); m.wall = T0 + 2 * DAY
    update(m)
    expect(seen(m).endswith(f'{T0 + 2 * DAY}\tDelta\n') and names(m) == ['Delta'], f'two days after: stamped now, listed ({seen(m)!r}, {names(m)})')


SECTIONS = [seen_tests, rule_tests, clock_tests, grace_tests, cost_tests]
