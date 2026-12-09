"""The listening log's sittings (patch/listens.c): an album's running time (the durations table, the average for a track it does not know, the length the player reports),
the heard rule (half the running time, a play counting at most its length), a sitting's life (one per album, 30 minutes after the last second heard, the least
recently heard of LG_SITTINGS goes first), what is never a sitting (podcast, radio, DLNA, a stream, a Subsonic track) and what it costs (one album query and one
durations read per sitting, nothing on lg_track, nothing under the kill switch). The compiled payload runs under Unicorn, through scrobble_note as the poll calls it."""
import os
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

scrobble, podcasts, durations = sibling('scrobble'), sibling('podcasts'), sibling('durations')
L = cdefs.defines(os.path.join(ROOT, 'patch', 'listens.h'))
KILL = '/mnt/mmc/m1plus-off'
SIZE = 20_000_000
WALL_NOW = 1796256000   # 2026-12-03 00:00 UTC
WALL = scrobble.WALL


class LM(podcasts.PM):
    """The Podcasts machine (what scrobble_note calls) plus the outside world nc_applies asks: the Subsonic track of a record (sb_track: REC_ID -> id), a stream
    playing, a station playing; dur_acquire recorded when it runs."""
    def __init__(self):
        super().__init__()
        self.sb_track, self.streaming, self.radio, self.dur_rows, self.log = {}, 0, 0, [], []
        for n in ('sba_rec_track', 'sbs_playing_stream', 'rd_running'): self.handlers[PSYMS[n]] = n
        self.watch[PSYMS['dur_acquire']] = 'dur_acquire'

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address)
        if name not in ('sba_rec_track', 'sbs_playing_stream', 'rd_running'): return super()._hook(u, address, size, _)
        a0 = u.reg_read(UC_MIPS_REG_A0)
        if name == 'sba_rec_track': ret = self.cstr(self.sb_track.get(a0 - (1 << 32) if a0 >= 1 << 31 else a0, ''))
        else: ret = self.streaming if name == 'sbs_playing_stream' else self.radio
        self.calls.append((name,))
        u.reg_write(UC_MIPS_REG_V0, ret & 0xffffffff); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))


def machine():
    m = scrobble.machine(LM, on=False)
    m.clock = 10_000_000
    return m


RID = [100]


def album(m, name, secs, known=None, artist='Artist', folder=None):
    """The album's song rows (track i: /mnt/mmc/<folder>/<i+1>.flac, folder Music/<name> unless given, secs[i] seconds long); `known` the indexes in the durations table (all when None)."""
    rows = []
    for i, s in enumerate(secs):
        p = f'/mnt/mmc/{folder or "Music/" + name}/{i + 1:02d}.flac'
        RID[0] += 1
        r = m.record(album=name, artist=artist, path=p, title=f'{name} {i + 1}', name=p.rsplit('/', 1)[1], rid=RID[0])
        m.setword(r + O['REC_TRACK'], i + 1)
        m.files[p] = SIZE + RID[0]
        if known is None or i in known: m.dur_rows.append((p, SIZE + RID[0], s))
        rows.append(r)
    m.album_songs[name] = rows
    m.fs[durations.DUR] = durations.table(m.dur_rows)
    m.files[durations.DUR] = len(m.fs[durations.DUR])   # (its size through the shared stdio mocks, as the durations test has it)
    return rows


def note(m, r, pos, ln, dt):
    """One poll (scrobble_note) dt ms after the last, the player at pos of ln seconds; its calls kept in m.log."""
    scrobble.note(m, r, pos, ln, dt)
    m.log += m.calls


def listen(m, r, ln, start=0, end=None, step=10, reported=None):
    """Track r played from start to end seconds (its end when None), a poll every `step` seconds; the player reports `reported` as its length (ln when None)."""
    end = ln if end is None else end
    rep = ln if reported is None else reported
    m.play([r], 0)
    note(m, r, start, rep, 1000)
    p = start
    while p < end:
        q = min(p + step, end)
        note(m, r, q, rep, (q - p) * 1000)
        p = q


def events(m): return m.word(PSYMS['lg_events'])


def queries(m, name=None): return [c for c in m.log if c[0] == 'getMusicByAlbum' and (name is None or c[1] == name)]


def acquires(m): return [c for c in m.log if c[0] == 'dur_acquire']


def lg(m, name, a0=0, a1=0):
    r = m.call(PSYMS[name], a0=a0, a1=a1, count=4000000)
    m.log += m.calls
    return r


def direct(m, r, heard, ln=0):
    """A play of r straight through the entry points: lg_track, lg_heard(heard), lg_poll(r, ln)."""
    lg(m, 'lg_track', r, 0)
    if heard: lg(m, 'lg_heard', heard)
    lg(m, 'lg_poll', r, ln)


def rule_tests(ctx):
    """Half the album's running time heard is heard: 1500 s of 10 x 300 s, in any order; a play counts at most its length (repeat one, a seek back)."""
    expect = ctx.expect
    expect((L['LG_SITTINGS'], L['LG_SITTING_MS'], L['LG_TRACKS'], L['LG_FIELD']) == (4, 1800000, 64, 256),
           'four sittings, 30 minutes, 64 lengths learnt per sitting, 256 bytes of a field')
    m = machine(); a = album(m, 'A', [300] * 10)
    for r in a[:4]: listen(m, r, 300)
    listen(m, a[4], 300, end=299)
    expect(events(m) == 0, f'1499 s of 3000: not heard ({events(m)})')
    note(m, a[4], 300, 300, 1000)
    expect(events(m) == 1, f'1500 s: heard, at that poll ({events(m)})')
    for r in a[5:]: listen(m, r, 300)
    expect(events(m) == 1, 'once per sitting: the rest of the album adds no event')
    m = machine(); a = album(m, 'A', [300] * 10)
    for i in (9, 2, 5, 7):
        listen(m, a[i], 300)
    expect(events(m) == 0, 'four tracks out of order: 1200 s, not yet')
    listen(m, a[0], 300)
    expect(events(m) == 1, 'a fifth, out of order: heard')
    # repeat one: each play of the track counts at most its 300 s
    m = machine(); a = album(m, 'A', [300] * 10)
    listen(m, a[3], 300)
    for _ in range(3):
        note(m, a[3], 0, 300, 1000); p = 0
        while p < 300: p += 10; note(m, a[3], p, 300, 10000)
    expect(events(m) == 0, f'one track four times (1200 s): not yet ({events(m)})')
    note(m, a[3], 0, 300, 1000); p = 0
    while p < 300: p += 10; note(m, a[3], p, 300, 10000)
    expect(events(m) == 1, f'the fifth play of it (repeat one): heard ({events(m)})')
    # a seek back above the slack is not a new play: the play stays capped at its length
    m = machine(); a = album(m, 'A', [300] * 10)
    for r in a[:3]: listen(m, r, 300)
    listen(m, a[3], 300, end=290)
    for _ in range(2):
        note(m, a[3], 10, 300, 1000); p = 10
        while p < 290: p += 10; note(m, a[3], p, 300, 10000)
    raw = scrobble.lg_heard_total(m)
    expect(raw >= 1500 and events(m) == 0, f'track 4 sought back twice: {raw} s heard by the poll, the play counts 300 of them (900 + 300 < 1500): not heard')
    for r in a[4:6]: listen(m, r, 300)
    expect(events(m) == 1, 'two more tracks (1800 s counted): heard')
    # the Scrobbling switch flipped mid-track: a new play from the next look, the seconds of the track counted once
    m = machine(); a = album(m, 'A', [300] * 10)
    for r in a[:4]: listen(m, r, 300)
    listen(m, a[4], 300, end=150)
    m.call(PSYMS['scrobble_toggle'], count=3000000)
    p = 150
    while p < 300: p += 1; note(m, a[4], p, 300, 1000)
    expect(events(m) == 0, f'switched mid-track: 150 s, then 149 (the look after the switch is a first look), 1499 s, not counted twice ({events(m)})')
    listen(m, a[5], 300, end=1)
    expect(events(m) == 1, f'1500 s: heard ({events(m)})')


def unknown_tests(ctx):
    """A track the durations table does not know counts the album's average; the length the player reports replaces it for that track; nothing known, never heard."""
    expect = ctx.expect
    m = machine(); a = album(m, 'A', [200] * 10, known=range(4))
    for r in a[:4]: direct(m, r, 200)
    direct(m, a[0], 199)
    expect(events(m) == 0, f'4 x 200 s known, 6 unknown at the average (running 2000 s): 999 s is not heard ({events(m)})')
    direct(m, a[1], 1)
    expect(events(m) == 1, f'1000 s is ({events(m)})')
    m = machine(); a = album(m, 'A', [200] * 10, known=())
    for r in a: direct(m, r, 200)
    direct(m, a[0], 5000)
    expect(events(m) == 0 and len(queries(m)) == 1, 'no length known and none reported: never heard (and one query)')
    # a length reported for an unknown track: running 800 + 400 + 5 x 240 (the average of the known and the learnt) = 2400 s
    m = machine(); a = album(m, 'A', [200] * 10, known=range(4))
    direct(m, a[4], 400, 400)
    for r in a[:3]: direct(m, r, 200)
    direct(m, a[3], 199)
    expect(events(m) == 0, f'track 5 reported 400 s (learnt): 1199 s of 2400 is not heard ({events(m)})')
    direct(m, a[2], 1)
    expect(events(m) == 1, f'1200 s is ({events(m)})')
    # through the poll: an unknown track's length as the player reports it, and its play capped at it
    m = machine(); a = album(m, 'A', [200] * 10, known=range(4))
    for r in a[:4]: listen(m, r, 200)
    listen(m, a[4], 200, end=199)
    expect(events(m) == 0, f'four known tracks and 199 s of an unknown one the player says is 200 s (running 2000): not heard ({events(m)})')
    note(m, a[4], 200, 200, 1000)
    expect(events(m) == 1, '1000 s: heard')
    expect(m.fs[durations.DUR] == durations.table(m.dur_rows), 'the reported lengths stay in RAM: the durations file is not written')


def sitting_tests(ctx):
    """One sitting per album: a replay adds no event, a detour of 5 minutes keeps it; 31 minutes with nothing of it heard and it is a new sitting; a fifth album
    drops the least recently heard."""
    expect = ctx.expect
    m = machine(); a = album(m, 'A', [300] * 10)
    for r in a[:5]: listen(m, r, 300)
    for r in a: listen(m, r, 300)
    expect(events(m) == 1 and len(queries(m, 'A')) == 1, f'heard, then the whole album again at once: one sitting, one event ({events(m)}, {queries(m)})')
    # a detour
    m = machine(); a = album(m, 'A', [300] * 10); b = album(m, 'B', [300] * 10)
    for r in a[:3]: listen(m, r, 300)
    listen(m, b[0], 300)
    for r in a[3:5]: listen(m, r, 300)
    expect(events(m) == 1 and len(queries(m, 'A')) == 1, f'900 s of A, 5 minutes of B, 600 s of A: one sitting of A, heard ({events(m)}, {queries(m)})')
    # 31 minutes with nothing of A heard
    m = machine(); a = album(m, 'A', [300] * 10)
    for r in a[:5]: listen(m, r, 300)
    scrobble.tick(m, 31 * 60 * 1000)
    for r in a[:4]: listen(m, r, 300)
    expect(events(m) == 1 and len(queries(m, 'A')) == 2, f'31 minutes later: a new sitting (a second query), not heard yet at 1200 s ({events(m)}, {queries(m)})')
    listen(m, a[4], 300)
    expect(events(m) == 2, f'1500 s of the new sitting: a second event ({events(m)})')
    m = machine(); a = album(m, 'A', [300] * 10)
    for r in a[:4]: listen(m, r, 300)
    scrobble.tick(m, 29 * 60 * 1000)
    listen(m, a[4], 300)
    expect(events(m) == 1 and len(queries(m, 'A')) == 1, f'29 minutes: the same sitting, heard ({events(m)}, {queries(m)})')
    # a pause of 31 minutes inside a track: the seconds after it start a new sitting
    m = machine(); a = album(m, 'A', [300] * 10)
    for r in a[:4]: listen(m, r, 300)
    listen(m, a[4], 300, end=100)
    note(m, a[4], 101, 300, 31 * 60 * 1000)
    p = 101
    while p < 300: p += 10; note(m, a[4], min(p, 300), 300, 10000)
    expect(events(m) == 0 and len(queries(m, 'A')) == 2, f'a pause of 31 minutes mid-track: a new sitting with the rest of it, nothing heard ({events(m)}, {queries(m)})')
    # the fifth album
    m = machine(); al = {n: album(m, n, [300] * 10) for n in 'ABCDE'}
    for n in 'ABCDE': listen(m, al[n][0], 300, end=20)
    expect(len(queries(m)) == 5, 'five albums, five sittings started')
    listen(m, al['D'][1], 300, end=20); listen(m, al['E'][1], 300, end=20)
    expect(len(queries(m)) == 5, 'D and E are still sittings')
    listen(m, al['A'][1], 300, end=20)
    expect(queries(m, 'A') == [('getMusicByAlbum', 'A')] * 2, 'A, heard least recently, went first: a new sitting')
    listen(m, al['C'][1], 300, end=20)
    expect(len(queries(m, 'C')) == 1 and len(queries(m, 'B')) == 1, 'B went for A; C is still there')
    listen(m, al['B'][1], 300, end=20)
    expect(len(queries(m, 'B')) == 2, 'B again: a new sitting')
    # a sitting's last second a few ms past the poll's clock (lg_track dates the play's seconds lg.now + pend s): no wrap, the sitting lives on and is heard
    m = machine(); a = album(m, 'A', [300, 300])
    direct(m, a[0], 0, 300)
    lg(m, 'lg_heard', 250)
    m.clock += 249_990   # (the poll 10 ms short of the seconds counted)
    direct(m, a[1], 0, 300)
    lg(m, 'lg_heard', 60); m.clock += 60_000
    direct(m, a[0], 0, 300)
    rows = [l.split('\t') for l in logged(m).split('\n') if '\tH\t' in l]
    expect(events(m) == 1 and len(queries(m, 'A')) == 1 and [r[3] for r in rows] == ['A'], f'last heard 10 ms ahead of the poll: the same sitting, heard, its H line written ({events(m)}, {queries(m)}, {rows})')
    # the least recently heard goes first, not one whose last second is just ahead of the clock
    m = machine(); al = {n: album(m, n, [300, 300]) for n in 'ABCDE'}
    for n in 'ABCD': direct(m, al[n][0], 0, 300); m.clock += 1000
    lg(m, 'lg_heard', 5); m.clock += 3990   # (D's 5 s dated 10 ms past the next poll)
    direct(m, al['E'][0], 0, 300)
    direct(m, al['D'][1], 0, 300)
    expect(len(queries(m, 'D')) == 1 and len(queries(m, 'E')) == 1, f'E took A\'s slot; D, just heard, is still a sitting ({queries(m)})')


def ignore_tests(ctx):
    """A podcast, a station, DLNA, a stream, a Subsonic track: no sitting, no query, no event."""
    expect = ctx.expect

    def run(what, setup, path=None):
        m = machine(); a = album(m, 'A', [300] * 10)
        r = a[0]
        if path: r = m.record(album='A', artist='Artist', path=path, title='Ep', name=path.rsplit('/', 1)[1])
        setup(m, r)
        for _ in range(6): listen(m, r, 300)
        expect(not queries(m) and not acquires(m) and events(m) == 0, f'{what}: no sitting, no query ({queries(m)}, {acquires(m)}, {events(m)})')
        return m
    run('a podcast episode', lambda m, r: None, path='/mnt/mmc/podcasts/Show/ep1.mp3')
    run('a station playing', lambda m, r: setattr(m, 'radio', 1))
    run('DLNA', lambda m, r: m.setword(pod.DATA['DMR_SERVERFLAG'][0], 1))
    run('a stream playing', lambda m, r: setattr(m, 'streaming', 1))
    run('a Subsonic track', lambda m, r: m.sb_track.__setitem__(m.word(r + O['REC_ID']), 'tr-1'))
    run('a track with no album', lambda m, r: m.setword(r + O['REC_ALBUM'], m.cstr('')))
    run('a URL', lambda m, r: None, path='http://example/stream.mp3')


def cost_tests(ctx):
    """One album query and one durations read per sitting, the tmp deque cleared after it; lg_track makes no call; the kill switch, no call."""
    expect = ctx.expect
    m = machine(); a = album(m, 'A', [300] * 10)
    tmp = pod.DATA['PDEQ_TOOLS_TMP'][0]
    m.play([a[0]], 0); note(m, a[0], 0, 300, 1000)
    expect(queries(m) == [('getMusicByAlbum', 'A')] and len(acquires(m)) == 1, f'the first poll of the album: one query, one read of the durations ({queries(m)}, {acquires(m)})')
    expect([c for c in m.log if c[:2] == ('open', durations.DUR)] == [('open', durations.DUR, 0)], f'the durations table read once ({[c for c in m.log if c[0] == "open"]})')
    expect(('deque_clear', m.word(tmp)) in m.log and not m.deques.get(m.word(tmp)), 'the query\'s rows are cleared from the tmp deque after it, as na_end does')
    names = [c[0] for c in m.log]
    expect(names.index('getMusicByAlbum') < names.index('dur_acquire') < names.index('deque_clear'), f'query, read, clear, in that order ({names})')
    m.log = []
    listen(m, a[0], 300, start=10)
    for r in a[1:]: listen(m, r, 300)
    expect(not queries(m) and not acquires(m), f'every later poll of the album: no query, no read ({queries(m)}, {acquires(m)})')
    # paused for an hour: the sitting ends with no new query; the first second heard after it starts one
    m = machine(); a = album(m, 'A', [300] * 10)
    listen(m, a[0], 300, end=50)
    m.log = []
    for _ in range(360): note(m, a[0], 50, 300, 10000)
    expect(not queries(m) and not acquires(m), f'an hour paused, a look every 10 s: no query ({queries(m)})')
    note(m, a[0], 51, 300, 1000)
    expect(len(queries(m)) == 1, 'played again: a new sitting, one query')
    # lg_track: no call of any kind, in any state
    ran = []
    hook = m.u.hook_add(UC_HOOK_CODE, lambda u, addr, size, _: ran.append(struct.unpack('<I', u.mem_read(addr, 4))[0]), begin=0, end=0xffffffff)
    try:
        for r, ln in ((a[0], 0), (a[1], 300), (0, 0)):
            lg(m, 'lg_heard', 7); del ran[:]
            lg(m, 'lg_track', r, ln)
            jumps = [w for w in ran if (w >> 26) == 3 or ((w >> 26) == 0 and (w & 0x3f) == 9)]
            expect(not jumps and not m.calls, f'lg_track({ln}) makes no call ({len(jumps)} jal / jalr, {m.calls})')
    finally:
        m.u.hook_del(hook)
    # the kill switch
    m = machine(); a = album(m, 'A', [300] * 10)
    m.present.add(KILL)
    for r in a[:6]: listen(m, r, 300)
    expect(not queries(m) and not acquires(m) and events(m) == 0 and not any(c[0] in ('get_playtimeandlength', 'fopen', 'open') for c in m.log),
           f'the kill switch: no query, no read, no event ({[c[0] for c in m.log][:12]})')
    m.present.discard(KILL)
    listen(m, a[6], 300)
    expect(len(queries(m)) == 1, 'off again: the next poll starts the sitting')


def key_tests(ctx):
    """lg_key: FNV-1a of the title with ASCII capitals folded, never 0."""
    expect = ctx.expect
    m = machine()
    for t in ('Kind of Blue', 'KIND OF BLUE', 'Été', ''):
        want = fnv_fold(t) or 1
        got = m.call(PSYMS['lg_key'], a0=m.cstr(t))
        expect(got == want, f'lg_key({t!r}) = {got:#x}, want {want:#x}')


LOG = '/mnt/mmc/.m1plus/listens.log'
HEADER = '#M1PLUS-LISTENS/1\n'
O_APPEND = 8


def logged(m): return m.fs.get(LOG, b'').decode('utf-8')


def heard_once(m, name='async', folder='Music/坂本龍一/Async', artist='Ryuichi Sakamoto', secs=(300, 300)):
    """A new album of two tracks, its first played through: the heard event fires at the last poll."""
    a = album(m, name, list(secs), artist=artist, folder=folder)
    listen(m, a[0], secs[0])
    return a


def log_tests(ctx):
    """The first heard event on an empty card makes the log with its header and #SINCE; a second appends one line; each write is one open (append), write, fsync, close;
    no card drops the event; the kill switch reads and writes nothing; lg_log_open makes the header alone."""
    expect = ctx.expect
    expect(L['LG_PENDING'] == 4, 'four lines wait for a clock')
    m = machine(); heard_once(m)
    now = m.wall
    expect(logged(m) == f'{HEADER}#SINCE\t{now}\n{now}\tH\tMusic/坂本龍一/Async\tasync\tRyuichi Sakamoto\n', f'the first event: header, #SINCE, the line ({logged(m)!r})')
    mine = [c for c in m.log if c[0] != 'lseek' and len(c) > 1 and c[1] == LOG]
    expect([c[0] for c in mine] == ['open', 'write', 'fsync', 'close'] and mine[0][2] & O_APPEND, f'one open (O_APPEND), one write, fsync, close ({mine})')
    expect(len([c for c in mine if c[0] == 'write']) == 1, 'header and line in one write')
    m.log = []
    b = album(m, 'B', [300, 300], artist='Bee')
    listen(m, b[0], 300)
    expect(logged(m).count('\n') == 4 and logged(m).endswith(f'{m.wall}\tH\tMusic/B\tB\tBee\n') and logged(m).count('#SINCE') == 1,
           f'a second event: one line appended, no second header ({logged(m)!r})')
    mine = [c for c in m.log if c[0] != 'lseek' and len(c) > 1 and c[1] == LOG]
    w = next((i for i, c in enumerate(mine) if c[0] == 'open' and c[2] & O_APPEND), len(mine))
    expect([c[0] for c in mine[w:]] == ['open', 'write', 'fsync', 'close'] and all(c[0] in ('read', 'close') or (c[0] == 'open' and not c[2] & 3) for c in mine[:w]),
           f'again one open, write, fsync, close; before it only the read of B\'s sitting start (Love\'s check) ({[c[0] for c in mine]})')
    # events() counts the heard events whether or not a line is written
    expect(events(m) == 2, 'two events')
    # no card: the event is dropped, not kept
    m = machine(); m.card_mounted = False; heard_once(m)
    expect(LOG not in m.fs and not [c for c in m.log if c[0] in ('open', 'write') and len(c) > 1 and c[1] == LOG] and events(m) == 1, 'no card: nothing written')
    m.card_mounted = True
    note(m, m.album_songs['async'][0], 300, 300, 1000)
    expect(LOG not in m.fs, 'the card back: the dropped event is not written later')
    # the kill switch
    m = machine(); m.present.add(KILL); heard_once(m)
    expect(LOG not in m.fs and not any(c[0] in ('open', 'write', 'fopen') for c in m.log), 'the kill switch: nothing read or written')
    expect(m.call(PSYMS['lg_log_open'], count=400000) == 0 and LOG not in m.fs, 'lg_log_open under the kill switch: 0, nothing made')
    # lg_log_open
    m = machine()
    expect(m.call(PSYMS['lg_log_open'], count=400000) == 1 and logged(m) == f'{HEADER}#SINCE\t{m.wall}\n', f'lg_log_open: the header and #SINCE ({logged(m)!r})')
    m.calls = []; m.wall += 500
    expect(m.call(PSYMS['lg_log_open'], count=400000) == 1 and logged(m) == f'{HEADER}#SINCE\t{m.wall - 500}\n' and not [c for c in m.calls if c[0] == 'write'], 'the log is there: 1, nothing written')
    m = machine(); m.card_mounted = False
    expect(m.call(PSYMS['lg_log_open'], count=400000) == 0 and LOG not in m.fs, 'lg_log_open with no card: 0')
    m = machine(); m.wall = 100
    expect(m.call(PSYMS['lg_log_open'], count=400000) == 0 and LOG not in m.fs, 'lg_log_open with the clock unset: 0, nothing made')
    m = machine(); m.fail.add(('write', LOG)); heard_once(m)
    expect(events(m) == 1, 'a failed write does not stop the poll')


def clock_tests(ctx):
    """A clock never set (before SC_CLOCK_MIN): the line waits in RAM and is dated by the time it has waited once the clock is set; power-off first, no line; four wait,
    the fifth drops the oldest."""
    expect = ctx.expect
    m = machine(); m.wall = 100
    a = heard_once(m)
    expect(events(m) == 1 and LOG not in m.fs, 'wall clock 1970 + 100 s: the event waits, nothing written (no header either)')
    m.clock += 600_000; m.wall = WALL_NOW
    note(m, a[0], 300, 300, 0)
    expect(logged(m) == f'{HEADER}#SINCE\t{WALL_NOW}\n{WALL_NOW - 600}\tH\tMusic/坂本龍一/Async\tasync\tRyuichi Sakamoto\n', f'the clock set 600 s later: dated now - 600 ({logged(m)!r})')
    m.log = []; note(m, a[0], 300, 300, 1000)
    expect(not [c for c in m.log if len(c) > 1 and c[1] == LOG], 'written once')
    # power off before the clock is set: the machine is gone, the waiting line with it
    m = machine(); m.wall = 100; heard_once(m)
    fresh = machine(); b = album(fresh, 'async', [300, 300]); fresh.wall = WALL_NOW
    note(fresh, b[0], 0, 300, 1000)
    expect(LOG not in fresh.fs, 'power-off before the clock was set: no line')
    # two waiting; four, then a fifth drops the oldest
    m = machine(); m.wall = 100
    names = 'ABCDE'
    al = {n: album(m, n, [300, 300], artist=n) for n in names}
    for n in names[:2]: listen(m, al[n][0], 300)
    expect(events(m) == 2 and LOG not in m.fs, 'a second event with the clock unset: both wait')
    m.clock += 100_000; m.wall = WALL_NOW
    note(m, al['B'][0], 300, 300, 0)
    expect([l.split('\t')[3] for l in logged(m).split('\n') if '\tH\t' in l] == ['A', 'B'], f'both written, oldest first ({logged(m)!r})')
    ts = [int(l.split('\t')[0]) for l in logged(m).split('\n') if '\tH\t' in l]
    expect(ts[1] - ts[0] == 301 and ts[1] == WALL_NOW - 100, f'each dated by its own wait (B heard 301 s of play after A: its first look and 300 s) ({ts})')
    m = machine(); m.wall = 100
    al = {n: album(m, n, [300, 300], artist=n) for n in names}
    for n in names: listen(m, al[n][0], 300)
    m.clock += 10_000; m.wall = WALL_NOW
    note(m, al['E'][0], 300, 300, 0)
    got = [l.split('\t')[3] for l in logged(m).split('\n') if '\tH\t' in l]
    expect(got == ['B', 'C', 'D', 'E'], f'five waiting: the oldest dropped, four written ({got})')
    # the card gone when the clock is set: they are dropped
    m = machine(); m.wall = 100; a = heard_once(m)
    m.clock += 10_000; m.wall = WALL_NOW; m.card_mounted = False
    note(m, a[0], 300, 300, 0)
    m.card_mounted = True; note(m, a[0], 300, 300, 1000)
    expect(LOG not in m.fs, 'the card out when the clock came: the line is dropped')


def field_tests(ctx):
    """A tab, CR or LF in a field is a space; a field is cut at LG_FIELD - 1 bytes on a UTF-8 boundary; CJK passes whole."""
    expect = ctx.expect
    m = machine(); heard_once(m, name='A\tB\nC\rD', folder='Music/x\ty', artist='Q\tR')
    rows = [l.split('\t') for l in logged(m).split('\n') if '\tH\t' in l]
    expect(rows == [[str(m.wall), 'H', 'Music/x y', 'A B C D', 'Q R']], f'tabs, CR and LF become spaces ({rows})')
    m = machine(); heard_once(m, artist='あ' * 100)
    row = [l for l in logged(m).split('\n') if '\tH\t' in l][0].split('\t')
    want = 'あ' * 85
    expect(row[4] == want and len(row[4].encode()) == 255 and len(row) == 5, f'a 300-byte artist: 255 bytes, whole characters ({len(row[4].encode())} bytes, {len(row)} fields)')
    m = machine(); heard_once(m, artist='a' * 300)
    row = [l for l in logged(m).split('\n') if '\tH\t' in l][0].split('\t')
    expect(len(row[4]) == L['LG_FIELD'] - 1, f'ASCII: cut at LG_FIELD - 1 bytes ({len(row[4])})')
    m = machine(); heard_once(m, name='Kind Of Blue', folder='Music/' + 'ア' * 100)
    row = [l for l in logged(m).split('\n') if '\tH\t' in l][0].split('\t')
    expect(row[3] == 'Kind Of Blue' and row[2].encode()[-3:] == 'ア'.encode() and len(row[2].encode()) <= 255, f'the album as the library has it (case kept), a long CJK folder cut whole ({row[2][-3:]!r}, {len(row[2].encode())})')


ONPU = '/mnt/mmc/.m1plus/listens-onpu'
T = 1790000000   # the snapshot's mtime (2026-09-21)
SINCE = 1780000000
KOB = 'Music/x\tKind of Blue\tMiles Davis\t1700000000\t1750000000\t3\t\n'


def files(m, log=None, onpu=None, mtimes=(T, T)):
    """The card's two files: their texts in m.fs and their mtimes in m.mtime (None: no file)."""
    m.mtime = {}
    for p, data, mt in ((LOG, log, mtimes[0]), (ONPU, onpu, mtimes[1])):
        m.fs.pop(p, None)
        if data is None: continue
        b = data.encode() if isinstance(data, str) else data
        m.fs[p] = b; m.mtime[p] = mt


def mlog(*lines, since=SINCE): return f'{HEADER}#SINCE\t{since}\n' + ''.join(lines)


def view(m):
    n = m.call(PSYMS['lg_view'], count=400000000)
    m.log += m.calls
    return n


def found(m, title):
    """lg_find(title) as a dict (None: NULL)."""
    p = m.call(PSYMS['lg_find'], a0=m.cstr(title), count=4000000)
    if not p: return None
    key, first, last, times, mark_t = (m.word(p + 4 * i) for i in range(5))
    mark = bytes(m.u.mem_read(p + 20, 1))[0]
    return dict(key=key, first=first, last=last, times=times, mark_t=mark_t, mark=chr(mark) if mark else '')


def opens(m, calls=None): return [c for c in (m.calls if calls is None else calls) if c[0] == 'open' and c[1] in (LOG, ONPU)]


def view_tests(ctx):
    """lg_view: both files into one table by album title (ASCII case aside); Onpu's count plus the M1 H lines after the snapshot's mtime (all of them without one); the latest mark
    by time (Onpu's dated by the snapshot's mtime); malformed lines skipped; a second view with both files' size and mtime unchanged opens nothing; the kill switch or no card: 0,
    nothing opened; a log past LG_READ_MAX: its newest LG_READ_MAX bytes, #SINCE still read."""
    expect = ctx.expect
    expect((L['LG_READ_MAX'], L['LG_TABLE_MAX']) == (1048576, 4096), '1 MiB read per file, 4096 albums in the view')
    m = machine(); m.call(PSYMS['lg_acquire'])
    files(m, mlog(f'{T - 10}\tH\tMusic/x\tKind Of Blue\tMiles Davis\n', f'{T + 10}\tH\tMusic/x\tKind Of Blue\tMiles Davis\n'), '#ONPU-LISTENS/1\n' + KOB)
    expect(view(m) == 1, 'one album')
    r = found(m, 'kind of blue')
    expect(r is not None and r['times'] == 4 and r['last'] == T + 10 and r['first'] == 1700000000 and r['mark'] == '' and r['key'] == fnv_fold('kind of blue'),
           f'Onpu\'s 3 and the one H line after its snapshot: 4 times, last the later line, first Onpu\'s ({r})')
    expect(m.call(PSYMS['lg_since']) == SINCE, '#SINCE')
    expect(found(m, 'Blue Train') is None, 'an album in neither file: NULL')
    files(m, mlog(f'{T - 10}\tH\tMusic/x\tKind Of Blue\tMiles Davis\n', f'{T + 10}\tH\tMusic/x\tKind Of Blue\tMiles Davis\n', f'{T + 20}\tU\tMusic/x\tKind Of Blue\tMiles Davis\n'),
          '#ONPU-LISTENS/1\n' + KOB.replace('\t3\t\n', '\t3\tH\n'))
    view(m); r = found(m, 'Kind of Blue')
    expect(r['mark'] == 'U' and r['mark_t'] == T + 20 and r['times'] == 4, f'an M1 U line after Onpu\'s H mark: unheard, at its time ({r})')
    files(m, mlog(f'{T - 10}\tU\tMusic/x\tKind Of Blue\tMiles Davis\n'), '#ONPU-LISTENS/1\n' + KOB.replace('\t3\t\n', '\t3\tH\n'))
    view(m); r = found(m, 'Kind of Blue')
    expect(r['mark'] == 'H' and r['mark_t'] == T, f'Onpu\'s mark, dated by its snapshot, wins over an earlier U line ({r})')
    files(m, mlog(f'{T + 5}\tM\tMusic/y\tBlue Train\tJohn Coltrane\n'))
    view(m); r = found(m, 'Blue Train')
    expect(r is not None and r['mark'] == 'H' and r['times'] == 0 and r['mark_t'] == T + 5, f'an M line alone: marked heard, never heard ({r})')
    # no snapshot: every H line counts
    files(m, mlog(f'{T - 10}\tH\tMusic/x\tKind Of Blue\tMiles Davis\n', f'{T + 10}\tH\tMusic/x\tKind Of Blue\tMiles Davis\n'))
    view(m); r = found(m, 'Kind of Blue')
    expect(r['times'] == 2 and r['first'] == T - 10 and r['last'] == T + 10, f'no snapshot: both H lines ({r})')
    # malformed lines are skipped
    bad = ['x\tH\tMusic/x\tKind of Blue\tA\n', f'{T}\tQ\tMusic/x\tKind of Blue\tA\n', f'{T}\tH\tMusic/x\n', '\n', f'{T}\tH\tMusic/x\t\tA\n', f'{T}H\tMusic/x\tKind of Blue\tA\n',
           f'{T}\tHH\tMusic/x\tKind of Blue\tA\n']
    files(m, mlog(*bad, f'{T + 30}\tH\tMusic/x\tKind of Blue\tA\n', f'{T + 40}\tH\tMusic/x\tKind of Blue'),
          '#ONPU-LISTENS/1\nMusic/x\tKind of Blue\tA\tz\t1\t1\t\nMusic/x\tKind of Blue\n\nMusic/z\tSo What\tA\t1\t2\t5\tH\n')
    n = view(m); r = found(m, 'Kind of Blue'); s = found(m, 'So What')
    expect(n == 2 and r is not None and r['times'] == 1 and r['last'] == T + 30 and s is not None and s['times'] == 5 and s['mark'] == 'H',
           f'malformed lines skipped, a last line without its newline dropped; the good lines read ({n}, {r}, {s})')
    files(m, mlog('4294967296\tH\tMusic/x\tKind of Blue\tA\n', f'{T + 10}\tH\tMusic/x\tKind of Blue\tA\n'),
          '#ONPU-LISTENS/1\nMusic/x\tKind of Blue\tA\t1\t2\t4294967297\t\nMusic/z\tSo What\tA\t1\t2\t4294967295\t\n')
    view(m); r = found(m, 'Kind of Blue'); s = found(m, 'So What')
    expect(r is not None and r['times'] == 1 and r['first'] == T + 10 and s is not None and s['times'] == 0xFFFFFFFF,
           f'a number past 32 bits is malformed, not wrapped (the line skipped); 4294967295 itself is read ({r}, {s})')
    # no memory for the parse: nothing kept, and the next view tries again though neither file moved
    files(m, mlog(f'{T + 10}\tH\tMusic/x\tKind of Blue\tA\n'))
    m.calloc_fail = True
    expect(view(m) == 0 and found(m, 'Kind of Blue') is None, 'no memory: an empty view')
    m.calloc_fail = False
    expect(view(m) == 1 and opens(m) and found(m, 'Kind of Blue')['times'] == 1, f'memory again, nothing moved: read again ({opens(m)})')
    files(m, mlog(f'{T + 10}\tH\tMusic/x\tKind of Blue\tA\n'), 'NOT-ONPU\n' + KOB)
    view(m); r = found(m, 'Kind of Blue')
    expect(r['times'] == 1, f'a snapshot without its header is not read ({r})')
    files(m, f'#SOMETHING\n{T + 10}\tH\tMusic/x\tKind of Blue\tA\n')
    expect(view(m) == 0 and m.call(PSYMS['lg_since']) == 0, 'a log without its header is not read: no albums, #SINCE 0')
    # unchanged: nothing opened
    files(m, mlog(f'{T + 10}\tH\tMusic/x\tKind of Blue\tA\n'), '#ONPU-LISTENS/1\n' + KOB)
    view(m)
    expect(view(m) == 1 and not opens(m) and found(m, 'Kind of Blue')['times'] == 4, f'a second view, both files unchanged: nothing opened ({opens(m)})')
    m.mtime[ONPU] += 1
    expect(view(m) == 1 and opens(m), 'the snapshot\'s mtime moved: read again')
    m.fs[LOG] += f'{T + 20}\tH\tMusic/x\tKind of Blue\tA\n'.encode()
    view(m)
    expect(opens(m) and found(m, 'Kind of Blue')['times'] == 5, 'the log grew: read again')
    files(m, mlog(f'{T + 10}\tH\tMusic/x\tKind of Blue\tA\n'))
    view(m)
    expect(opens(m) and found(m, 'Kind of Blue')['times'] == 1, 'the snapshot gone: read again')
    # the kill switch, no card
    m.present.add(KILL)
    expect(view(m) == 0 and not opens(m) and found(m, 'Kind of Blue') is None, f'the kill switch: 0 albums, nothing opened ({opens(m)})')
    m.present.discard(KILL); m.card_mounted = False
    expect(view(m) == 0 and not opens(m) and found(m, 'Kind of Blue') is None, 'no card: 0, nothing opened')
    m.card_mounted = True
    expect(view(m) == 1, 'the card back: read again')
    m.call(PSYMS['lg_release'])
    expect(found(m, 'Kind of Blue') is None, 'the last release frees the view')
    # lg_find keys the title as the log writes it: a tab, CR or LF a space; cut at LG_FIELD - 1 bytes on a character boundary
    m = machine(); m.call(PSYMS['lg_acquire'])
    long = 'x' + 'あ' * 100   # 301 bytes: the log keeps 'x' and 84 characters (253 bytes)
    files(m, mlog(f'{T}\tH\tMusic/x\tA B C D\tA\n', f'{T}\tH\tMusic/y\tx{"あ" * 84}\tA\n'))
    view(m)
    r, s = found(m, 'A\tB\rC\nD'), found(m, long)
    expect(r is not None and r['times'] == 1, f'a title with a tab, CR and LF finds its H line ({r})')
    expect(s is not None and s['times'] == 1, f'a 301-byte CJK title finds its H line, cut whole at 253 bytes ({s})')
    m.call(PSYMS['lg_release'])
    # a 2 MiB log: its newest 1 MiB
    m = machine(); m.call(PSYMS['lg_acquire'])
    head = mlog().encode()
    old = f'{T}\tH\tMusic/o\tOldest\tA\n'.encode() * 2000
    mid = f'{T}\tH\tMusic/m\tMiddle\tA\n'.encode()
    new = f'{T}\tH\tMusic/n\tNewest\tA\n'.encode()
    fill = (2 * L['LG_READ_MAX'] - len(head) - len(old) - 600 * len(new)) // len(mid) + 1
    data = head + old + mid * fill + new * 600
    files(m, data)
    n = view(m)
    tail = data[-L['LG_READ_MAX']:]
    tail = tail[tail.index(b'\n') + 1:] if data[-L['LG_READ_MAX'] - 1:-L['LG_READ_MAX']] != b'\n' else tail
    want_mid = tail.count(mid)
    rm, rn = found(m, 'Middle'), found(m, 'Newest')
    expect(len(data) >= 2 * L['LG_READ_MAX'] and n == 2 and found(m, 'Oldest') is None and rn and rn['times'] == 600 and rm and rm['times'] == want_mid,
           f'a {len(data):,}-byte log: only its newest 1 MiB read (Newest {rn and rn["times"]}, Middle {rm and rm["times"]} of {want_mid}, {n} albums)')
    expect(m.call(PSYMS['lg_since']) == SINCE, '#SINCE still read from its head')
    m.call(PSYMS['lg_release'])


SEEN = '/mnt/mmc/.m1plus/seen'
FAV = '/mnt/data/m1plus/favourite-albums'
DAY = 86400


def love_card(m, seen_at=None, onpu=None, fav=None):
    """A card whose log began ten days ago and whose seen record has 'async' (first seen two days after #SINCE unless seen_at); Onpu's snapshot and the favourites
    list as given."""
    since = m.wall - 10 * DAY
    files(m, mlog(since=since), onpu, mtimes=(T, m.wall - DAY))
    m.fs[SEEN] = f'{since + 2 * DAY if seen_at is None else seen_at}\tasync\n'.encode()
    if fav is not None: m.fs[FAV] = fav
    return since


def love_machine(**card):
    m = machine()
    m.watch[PSYMS['favalbums_toggle']] = 'favalbums_toggle'
    love_card(m, **card)
    return m


def tkey(m, r): return m.call(PSYMS['mb_track_key'], a0=r, count=400000)


def love(m, r):
    """love_state for track r (0: no track) with its calls in m.calls."""
    return m.call(PSYMS['love_state'], a0=tkey(m, r) if r else 0, count=400000)


def tap(m):
    r = m.call(PSYMS['love_tap'], count=40000000)
    m.log += m.calls
    return r


def toggles(m): return [c for c in m.log if c[0] == 'favalbums_toggle']


def love_tests(ctx):
    """Love: an album heard for the first time (unheard until its sitting, no heard record, not a favourite) is offered at the heard event, through the next track to
    play, gone at a third; a tap adds it once (album, album artist), the filled heart for LOVE_DONE_MS, then nothing; never offered for a favourite, an album heard before
    or one seen at #SINCE; the kill switch: no offer, no toggle; love_state makes no call."""
    expect = ctx.expect
    NONE, OFFER, DONE = L['LOVE_NONE'], L['LOVE_OFFER'], L['LOVE_DONE']
    expect((NONE, OFFER, DONE, L['LOVE_DONE_MS']) == (0, 1, 2, 1500), 'LOVE_NONE 0, LOVE_OFFER 1, LOVE_DONE 2, the filled heart 1500 ms')
    m = love_machine()
    a = heard_once(m)
    expect(events(m) == 1, 'heard')
    expect(love(m, a[0]) == OFFER and not m.calls, f'unheard, heard for the first time: the offer, and love_state makes no call ({m.calls})')
    expect(len([c for c in m.log if c[0] == 'open' and c[1] == SEEN]) == 1, 'seen read once, at the sitting\'s start')
    expect(love(m, 0) == NONE and love(m, a[0]) == OFFER, 'no track current: nothing shown, the offer kept')
    expect(love(m, a[1]) == NONE and love(m, a[0]) == OFFER, 'asked with a track that has not played: not shown, nothing advanced')
    listen(m, a[1], 300, end=20)
    expect(love(m, a[1]) == OFFER and love(m, a[0]) == OFFER and love(m, a[1]) == OFFER, 'the next track plays: still offered (and the heard one asked again)')
    b = album(m, 'B', [300, 300]); listen(m, b[0], 300, end=20)
    expect(love(m, b[0]) == NONE and love(m, a[0]) == NONE and love(m, a[1]) == NONE, 'a third track plays: gone, for good')
    expect(tap(m) == 0 and not toggles(m) and FAV not in m.fs, 'a tap after it: nothing')
    # through the poll: the next track plays, then a third
    m = love_machine(); a = heard_once(m)
    listen(m, a[1], 300)
    expect(love(m, a[1]) == OFFER, 'the next track playing: offered')
    b = album(m, 'B', [300, 300]); listen(m, b[0], 300, end=20)
    expect(love(m, b[0]) == NONE, 'the track after it: gone')
    # the tap
    m = love_machine(); a = heard_once(m)
    m.log = []
    expect(tap(m) == 1, 'a tap: added')
    expect(len(toggles(m)) == 1 and m.fs.get(FAV) == b'async\tRyuichi Sakamoto\n', f'favalbums_toggle once, with the album and its album artist ({toggles(m)}, {m.fs.get(FAV)})')
    expect(love(m, a[0]) == DONE and love(m, a[1]) == DONE, 'the filled heart')
    m.clock += 1499
    expect(love(m, a[0]) == DONE, '1499 ms: still the filled heart')
    expect(tap(m) == 0 and len(toggles(m)) == 1, 'a second tap on the filled heart: no call')
    m.clock += 1
    expect(love(m, a[0]) == NONE and love(m, a[1]) == NONE, '1500 ms: gone')
    m.clock += 1
    expect(tap(m) == 0 and len(toggles(m)) == 1 and m.fs.get(FAV) == b'async\tRyuichi Sakamoto\n', 'a tap after: no call, still a favourite')
    # the album artist is the library's first row's, not the playing track's
    m = love_machine()
    a = album(m, 'async', [300, 300], artist='Ryuichi Sakamoto', folder='Music/坂本龍一/Async')
    m.setword(a[1] + O['REC_ARTIST'], m.cstr('Guest'))
    listen(m, a[1], 300)
    expect(love(m, a[1]) == OFFER and tap(m) == 1 and m.fs.get(FAV) == b'async\tRyuichi Sakamoto\n', f'the second track (by a guest) heard: the album artist added ({m.fs.get(FAV)})')
    # a favourite by the time of the tap: not toggled off
    m = love_machine(); a = heard_once(m)
    m.fs[FAV] = b'Async\tSomeone\n'
    expect(tap(m) == 0 and not toggles(m) and m.fs[FAV] == b'Async\tSomeone\n' and love(m, a[0]) == NONE, 'a favourite since the offer: the tap does nothing, the offer goes')
    # a new heard event replaces the offer
    m = love_machine(); a = heard_once(m)
    m.fs[SEEN] += f'{m.wall - DAY}\tB\n'.encode()
    b = album(m, 'B', [300, 300], artist='Bee'); listen(m, b[0], 300)
    expect(love(m, b[0]) == OFFER and tap(m) == 1 and m.fs.get(FAV) == b'B\tBee\n', f'a second album heard for the first time: its offer replaces the first ({m.fs.get(FAV)})')
    # never offered
    for what, card in (('already a favourite', dict(fav=b'ASYNC\tRyuichi Sakamoto\n')),
                       ('heard before (Onpu\'s row)', dict(onpu='#ONPU-LISTENS/1\nMusic/a\tasync\tA\t1700000000\t1700000000\t1\t\n')),
                       ('seen at #SINCE', dict(seen_at=0))):
        m = machine(); m.watch[PSYMS['favalbums_toggle']] = 'favalbums_toggle'
        since = love_card(m, **card)
        if card.get('seen_at') == 0: m.fs[SEEN] = f'{since}\tasync\n'.encode()
        a = heard_once(m)
        expect(events(m) == 1 and love(m, a[0]) == NONE and tap(m) == 0 and not toggles(m), f'{what}: heard, no offer, a tap does nothing')
    # heard before, then marked unheard: Unheard lists it again, but this is not its first hearing
    m = love_machine(onpu='#ONPU-LISTENS/1\nMusic/a\tasync\tA\t1700000000\t1700000000\t1\tU\n')
    m.call(PSYMS['lg_acquire'])
    expect(m.call(PSYMS['uh_is'], a0=m.cstr('async'), count=400000000) == 1, 'marked unheard after it was heard: unheard')
    m.call(PSYMS['lg_release'])
    a = heard_once(m)
    expect(events(m) == 1 and love(m, a[0]) == NONE, 'heard before: no offer, though it is unheard again')
    # an album heard in an earlier sitting is not offered again in the next
    m = love_machine(); a = heard_once(m)
    scrobble.tick(m, 31 * 60 * 1000)
    b = album(m, 'B', [300, 300]); listen(m, b[0], 300, end=20)
    listen(m, a[0], 300)
    expect(events(m) == 2 and love(m, a[0]) == NONE, f'heard again 31 minutes later: a second event, no offer ({events(m)})')
    # the kill switch
    m = love_machine(); a = album(m, 'async', [300, 300], artist='Ryuichi Sakamoto', folder='Music/坂本龍一/Async')
    listen(m, a[0], 300, end=290)
    m.present.add(KILL)
    note(m, a[0], 300, 300, 10000)
    expect(events(m) == 0 and love(m, a[0]) == NONE, 'the kill switch on before the heard moment: no offer')
    m = love_machine(); a = heard_once(m)
    m.present.add(KILL); m.log = []
    expect(tap(m) == 0 and not toggles(m) and FAV not in m.fs, 'the kill switch on at the tap: nothing added')
    m = love_machine(); a = heard_once(m)
    m.present.add(KILL)
    expect(love(m, a[0]) == OFFER and not m.calls, 'an offer made before the kill switch went on: love_state still says so, RAM only (the pill\'s tick hides it)')
    m.log = []
    expect(tap(m) == 0 and not toggles(m) and FAV not in m.fs, 'and its tap adds nothing')
    # the lifetime follows the plays the poll binds, lit or dark, not the times the pill is asked
    m = love_machine(); a = heard_once(m)
    b = album(m, 'B', [300] * 4)
    for r in b[:3]: listen(m, r, 300, end=20)
    expect(love(m, b[2]) == NONE and love(m, a[0]) == NONE, 'heard with the screen dark, three more tracks played unasked: no offer on waking')
    m = love_machine(); a = heard_once(m)
    b = album(m, 'B', [300] * 4); listen(m, b[0], 300, end=20)
    expect(love(m, b[0]) == OFFER, 'one more track played unasked: offered, on it')
    m = love_machine(); a = heard_once(m)
    b = album(m, 'B', [300] * 4); listen(m, b[0], 300, end=20); listen(m, b[1], 300, end=20)
    expect(love(m, b[1]) == NONE and love(m, b[0]) == NONE, 'two more played unasked: gone')
    # heard by the last seconds of a track, counted at the poll that finds the next one playing: the heard track is k0, the new one k1
    for what, y in (('the next track', None), ('a loose file with no album next (never a sitting)', '/mnt/mmc/Music/loose.flac')):
        m = love_machine()
        a = album(m, 'async', [300, 300], artist='Ryuichi Sakamoto', folder='Music/坂本龍一/Async')
        b = album(m, 'B', [300] * 3)
        listen(m, a[0], 300, end=290)
        ev = events(m)
        nxt = m.record(album='', artist='Loose', path=y, title='Loose', name='loose.flac') if y else b[0]
        m.play([nxt], 0); note(m, nxt, 0, 300, 10000)
        expect(ev == 0 and events(m) == 1, f'{what}: heard at the poll that binds it ({ev}, {events(m)})')
        expect(love(m, nxt) == OFFER and love(m, a[0]) == OFFER, f'{what}: offered on it and on the heard track')
        listen(m, b[1], 300, end=20)
        expect(love(m, b[1]) == NONE and love(m, nxt) == NONE and love(m, a[0]) == NONE, f'{what}, then another: gone')


SECTIONS = [key_tests, rule_tests, unknown_tests, sitting_tests, ignore_tests, cost_tests, log_tests, clock_tests, field_tests, view_tests, love_tests]
