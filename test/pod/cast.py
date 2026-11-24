"""Play On's engine (patch/cast.c, patch/cast.h) on the real compiled payload under Unicorn: the UI tick (ce_tick) and one worker round (ce_step) called by hand, against a play queue
of stock records, a scripted renderer (libcurl's curl_site: each SOAP call recorded with its SOAPACTION, Content-Type and body) and castsrv's scripted sockets for the media server.

cast_begin (the server, the 500 ms timer, the worker thread recorded, mute on a castable track), the mirror rules (SetAVTransportURI with the DIDL escaped twice then Play; Pause / Play
/ Stop on the local status; Seek on a jump; SetNextAVTransportURI only once the renderer's TrackURI is the current URL; a natural advance adopted, a late renderer waited for 8 s then
forced; a skip; an uncastable track Stop once and unmuted), the standby hold, the ends (3 failed calls, Wi-Fi lost, the user: the worker's farewell Stop) and the thread's lifetime."""
import importlib.util, os, re, sys, html
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

HERE = os.path.dirname(os.path.abspath(__file__))


def sibling(name):
    mod = sys.modules.get(f'podtest_{name}')
    if mod is None:
        spec = importlib.util.spec_from_file_location(f'podtest_{name}', os.path.join(HERE, name + '.py'))
        mod = importlib.util.module_from_spec(spec)
        sys.modules[f'podtest_{name}'] = mod
        spec.loader.exec_module(mod)
    return mod


DS = sibling('castdisc')
CONTROL = 'http://192.168.1.50:49152/upnp/control/rendertransport1'
HTTPHEADER, POSTFIELDS, CONNECTTIMEOUT, TIMEOUT, FAILONERROR = 10023, 10015, 78, 13, 45
DACOFF = pod.DATA['DACOFF_TIME'][0]
SVC = 'urn:schemas-upnp-org:service:AVTransport:1'
RCONTROL = 'http://192.168.1.50:49152/upnp/control/rendercontrol1'
RSVC = 'urn:schemas-upnp-org:service:RenderingControl:1'
VOL = pod.DATA['G_VOLUME'][0]


def ok(action, inner='', svc=SVC):
    return {'code': 200, 'body': (f'<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>'
                                  f'<u:{action}Response xmlns:u="{svc}">{inner}</u:{action}Response></s:Body></s:Envelope>').encode()}


class CM(DS.DM):
    """castdisc's machine (sockets, CLOCK_MONOTONIC in mono, curl_site) with the renderer at CONTROL: soap holds (action, headers, body) of every call; track_uri is what
    GetPositionInfo answers; fail makes every call an HTTP 500; mute records mclSetMute; on_usleep runs when the worker sleeps."""
    def __init__(self):
        super().__init__()
        self.net, self.mode, self.play_status, self.pt = 1, 0, 2, (0, 200, 1)
        self.soap, self.mutes, self.track_uri, self.fail, self.on_soap, self.on_usleep, self.sleeps, self.fail_worker = [], [], '', False, None, None, 0, False
        self.fail_only, self.usleeps = set(), []
        self.wiim_vol, self.soap_urls = 30, []

    def site(self, url, o):
        if url not in (CONTROL, RCONTROL): return {'rc': 7}
        hdrs, p = [], o.get(HTTPHEADER, 0)
        while p:
            hdrs.append(self.read_cstr(self.word(p))); p = self.word(p + 4)
        body = o.get('post', b'').decode()
        m = re.search(r'#(\w+)"', hdrs[0]) if hdrs else None
        action = m.group(1) if m else '?'
        self.soap.append((action, hdrs, body, o.get(CONNECTTIMEOUT), o.get(TIMEOUT), o.get(FAILONERROR)))
        self.soap_urls.append(url)
        if self.on_soap: self.on_soap(action)
        if self.fail or action in self.fail_only: return {'code': 500, 'rc': 22, 'body': b'<s:Envelope/>'}
        if url == RCONTROL:
            if action == 'GetVolume': return ok(action, f'<CurrentVolume>{self.wiim_vol}</CurrentVolume>', RSVC)
            if action == 'SetVolume': self.wiim_vol = int(arg(body, 'DesiredVolume')); return ok(action, '', RSVC)
            return {'code': 500, 'rc': 22, 'body': b'<s:Envelope/>'}
        if action == 'GetPositionInfo':
            return ok(action, f'<Track>1</Track><TrackDuration>0:03:20</TrackDuration><TrackURI>{html.escape(self.track_uri)}</TrackURI><RelTime>0:00:10</RelTime>')
        return ok(action)

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address, '')
        if name == 'mclSetMute':
            self.mutes.append(u.reg_read(UC_MIPS_REG_A0))
            u.reg_write(UC_MIPS_REG_V0, 0); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA)); return
        if name == 'pthread_create' and self.fail_worker and self.threads:   # the listener's thread is made, the worker's is refused
            self.threads.append((u.reg_read(UC_MIPS_REG_A2), 0))
            u.reg_write(UC_MIPS_REG_V0, 11); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA)); return
        if name == 'usleep':
            self.sleeps += 1
            self.usleeps.append(u.reg_read(UC_MIPS_REG_A0))
            if self.on_usleep: self.on_usleep()
            u.reg_write(UC_MIPS_REG_V0, 0); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA)); return
        return super()._hook(u, address, size, _)

    def actions(self): return [s[0] for s in self.soap]

    @property
    def workers(self):
        """The engine's threads: cs_start's listener (always the first thread, made before the worker) left out."""
        return [t for t in self.threads if t[0] != self.threads[0][0]]

    def moves(self, dt=0.5):
        """cycle() without the periodic GetPositionInfo."""
        return [a for a in self.cycle(dt) if a != 'GetPositionInfo']

    def tick(self, dt=0.5):
        self.mono += int(dt * 10 ** 9)
        self.f('ce_tick')
        return list(self.calls)

    def step(self, dt=0.25):
        self.mono += int(dt * 10 ** 9)
        self.soap = []
        self.f('ce_step', count=1 << 28)
        return self.actions()

    def cycle(self, dt=0.5):
        """A tick then a worker round right after it."""
        self.tick(dt)
        return self.step(0)

    def dev(self, name='Living Room WiiM', control=CONTROL, volume=RCONTROL):
        d = self.alloc(DS.DEV); self.u.mem_write(d, bytes(DS.DEV))
        self.u.mem_write(d, name.encode() + b'\0'); self.u.mem_write(d + 64, control.encode() + b'\0'); self.u.mem_write(d + 384, volume.encode() + b'\0')
        return d

    def begin(self, **kw):
        self.log = []
        return self.f('cast_begin', self.dev(**kw), count=1 << 26)

    def cue(self, rec, start):
        self.setword(rec + O['REC_CUE_START'], start); return rec


def arg(body, tag):
    m = re.search(rf'<{tag}>(.*?)</{tag}>', body, re.S)
    return html.unescape(m.group(1)) if m else None


def run(ctx):
    expect = ctx.expect

    m = CM()
    A = m.record(path='/mnt/mmc/Music/A & B/01 Tom.flac', title='Tom & "Jerry" <1>', artist='Ann & Bo', album="Al's <Best>", name='01 Tom.flac')
    B = m.record(path='/mnt/mmc/Music/b.mp3', title='', artist='Bee', album='Hive', name='b.mp3')
    E = m.record(path='/mnt/mmc/Music/e.M4A', title='Eee', name='e.M4A')
    C = m.record(path='/mnt/mmc/Music/c.dsf', title='Dsd', name='c.dsf')
    D = m.cue(m.record(path='/mnt/mmc/Music/d.flac', title='Cue two', name='d.flac'), 30000)
    m.play([A, B, E, C, D], 0)

    # ---- cast_begin: the server, the timer, the worker thread, mute on a castable track
    r = m.begin()
    calls = list(m.calls)
    expect(r == 1, f'cast_begin: 1 ({r})')
    expect(m.f('cs_port') == 8090, 'the media server runs')
    t = [c for c in calls if c[0] == 'timer_add']
    expect(len(t) == 1 and t[0][2] == 500, f'the engine timer: 500 ms ({t})')
    timer_fn = t[0][1] if t else 0
    expect(len(m.workers) == 1 and ('pthread_detach', 0x1236) in calls, f'one worker thread (after the listener), detached ({m.threads})')
    expect(m.mutes == [1], f'a castable track: local playback muted ({m.mutes})')
    expect(m.f('cast_active') == 1 and m.f('cast_status') == 1 and m.read_cstr(m.f('cast_name')) == 'Living Room WiiM', 'active, status 1, the renderer\'s name')

    # ---- the first round: SetAVTransportURI with the DIDL escaped twice, then Play
    acts = m.step()
    expect(acts == ['SetAVTransportURI', 'Play'], f'the track sent, then Play ({acts})')
    s = m.soap[0]
    expect(s[1] == [f'SOAPACTION: "{SVC}#SetAVTransportURI"', 'Content-Type: text/xml; charset="utf-8"', 'Expect:'], f'the SOAP headers ({s[1]})')
    expect(s[3:] == (2, 5, 1), f'connect 2 s, total 5 s, an HTTP error fails ({s[3:]})')
    tok = m.token()
    url0 = f'http://192.168.1.20:8090/m1/{tok}/1.flac'
    expect(arg(s[2], 'CurrentURI') == url0, f'CurrentURI: the media URL ({arg(s[2], "CurrentURI")})')
    expect('<InstanceID>0</InstanceID>' in s[2] and f'<u:SetAVTransportURI xmlns:u="{SVC}">' in s[2], 'the envelope: InstanceID 0, AVTransport:1')
    meta = arg(s[2], 'CurrentURIMetaData') or ''
    expect('<dc:title>Tom &amp; &quot;Jerry&quot; &lt;1&gt;</dc:title>' in meta and '<upnp:artist>Ann &amp; Bo</upnp:artist>' in meta
           and '<upnp:album>Al&apos;s &lt;Best&gt;</upnp:album>' in meta, f'the DIDL: fields escaped once inside it ({meta[:400]})')
    expect('&lt;dc:title&gt;Tom &amp;amp; &amp;quot;Jerry' in s[2], 'and the whole DIDL escaped again in the envelope')
    expect(f'<res protocolInfo="http-get:*:audio/flac:*">{url0}</res>' in meta, f'the res: MIME and URL ({meta[-200:]})')
    expect('<Speed>1</Speed>' in m.soap[1][2] and m.soap[1][1][0].endswith('#Play"'), 'Play with Speed 1')
    expect(m.step() == [], 'nothing changed: no call')

    # ---- local pause / resume
    m.play_status = 3
    expect(m.moves() == ['Pause'], 'local pause: Pause')
    expect(m.moves() == [], 'still paused: nothing')
    m.play_status = 2
    expect(m.moves() == ['Play'], 'local resume: Play')

    # ---- seek: a jump of the local position
    m.pt = (1, 200, 1)
    expect(m.moves(1.0) == [], 'the position moving with the clock: no Seek')
    m.pt = (100, 200, 1)
    acts = m.moves(0.5)
    expect(acts == ['Seek'], f'a jump to 100 s: Seek ({acts})')
    expect(acts and arg(m.soap[0][2], 'Unit') == 'REL_TIME' and arg(m.soap[0][2], 'Target') == '0:01:40', f'REL_TIME 0:01:40 ({m.soap[0][2] if m.soap else ""})')
    m.pt = (101, 200, 1)
    expect(m.moves(1.0) == [], 'then on with the clock: nothing')

    # ---- the next track: published only once TrackURI is the current URL
    m.track_uri = 'http://192.168.1.99/other.mp3'
    m.pt = (103, 200, 1)
    acts = m.cycle(2.0)
    expect(acts == ['GetPositionInfo'], f'every 2 s GetPositionInfo; the renderer is elsewhere: no SetNext ({acts})')
    expect(m.cycle(0.5) == [], 'not again before 2 s')
    m.track_uri = url0
    m.pt = (105, 200, 1)
    acts = m.cycle(1.5)
    expect(acts == ['GetPositionInfo', 'SetNextAVTransportURI'], f'TrackURI is the current URL: SetNext ({acts})')
    url1 = f'http://192.168.1.20:8090/m1/{tok}/2.mp3'
    nb = m.soap[-1][2] if m.soap else ''
    expect(arg(nb, 'NextURI') == url1, f'NextURI: the next record\'s URL ({arg(nb, "NextURI")})')
    expect('<dc:title>b</dc:title>' in (arg(nb, 'NextURIMetaData') or '') and 'audio/mpeg' in (arg(nb, 'NextURIMetaData') or ''),
           f'an empty title: the file name without its extension; audio/mpeg ({arg(nb, "NextURIMetaData")})')
    m.pt = (107, 200, 1)
    expect(m.cycle(2.0) == ['GetPositionInfo'], 'sent once')
    m.pt = (199, 200, 1)
    m.cycle(92.0)   # on with the clock to the last second of the track

    # ---- the natural advance to the queued next: adopted, no SetAVTransportURI
    m.play_pos, m.pt, m.track_uri = 1, (0, 180, 1), url1
    acts = m.cycle(1.0)
    expect(acts == ['GetPositionInfo'], f'the renderer already on the next: adopted ({acts})')
    expect(m.mutes[-1] == 1, 'still muted')
    m.pt = (2, 180, 1)
    acts = m.cycle(2.0)
    url2 = f'http://192.168.1.20:8090/m1/{tok}/3.m4a'
    expect(acts == ['GetPositionInfo', 'SetNextAVTransportURI'] and arg(m.soap[-1][2], 'NextURI') == url2, f'the following one queued (lower-case extension) ({acts})')

    # ---- a late renderer: waited for, at most 8 s, then forced
    m.pt = (179, 180, 1)
    m.cycle(177.0)
    m.play_pos, m.pt = 2, (0, 100, 1)
    acts = m.cycle(1.0)
    expect(acts == ['GetPositionInfo'], f'local is on the queued next, the renderer not yet: wait ({acts})')
    m.pt = (4, 100, 1)
    expect(m.cycle(4.0) == ['GetPositionInfo'], 'still waiting at 4 s')
    m.pt = (9, 100, 1)
    acts = m.cycle(5.0)
    expect(acts[:3] == ['GetPositionInfo', 'SetAVTransportURI', 'Play'], f'after 8 s: forced ({acts})')
    expect(len(m.soap) > 1 and arg(m.soap[1][2], 'CurrentURI') == url2, 'with the URL already published')
    expect(acts[3:] == ['Seek'] or m.cycle(0.5) == ['Seek'], 'and seeked to the local position')

    # ---- an uncastable track (DSD): Stop once, unmuted; a CUE track: nothing more; a castable one: on again
    m.play_pos, m.pt = 3, (0, 100, 1)
    n = len(m.mutes)
    acts = m.cycle(1.0)
    expect(acts == ['Stop'] and m.mutes[n:] == [0], f'a DSD track: Stop, unmuted ({acts}, {m.mutes[n:]})')
    expect(m.cycle() == [] and m.mutes[n:] == [0], 'Stop once, unmuted once')
    m.play_pos = 4
    expect(m.cycle() == [] and m.mutes[n:] == [0], 'a CUE track: nothing')
    m.play_pos, m.pt = 0, (0, 200, 1)
    acts = m.cycle(1.0)
    expect(acts == ['SetAVTransportURI', 'Play'] and m.mutes[-1] == 1, f'castable again: sent, muted ({acts})')
    expect(arg(m.soap[0][2], 'CurrentURI') == f'http://192.168.1.20:8090/m1/{tok}/4.flac', 'a new serial')

    # ---- a user skip (not the queued next)
    m.play_pos, m.pt = 2, (0, 100, 1)
    acts = m.cycle(1.0)
    expect(acts == ['SetAVTransportURI', 'Play'], f'a skip: SetAVTransportURI ({acts})')

    # ---- the standby hold: while playing only
    m.setword(DACOFF, 30)
    calls = m.tick()
    expect(('reset_poweroptions_timer', 1, 1, 0) in calls and m.word(DACOFF) == 0, 'playing: standby held, the DAC timer zeroed')
    m.play_status = 3; m.setword(DACOFF, 30)
    calls = m.tick()
    expect(not [c for c in calls if c[0] == 'reset_poweroptions_timer'] and m.word(DACOFF) == 30, 'paused: the player may sleep')
    m.play_status = 2

    # ---- the timer's own call: repeats while casting
    rr = m.call(timer_fn, count=1 << 26) if timer_fn else None
    expect(rr == O['RET_REPEAT'] and m.f('cast_active') == 1, f'the timer callback: RET_REPEAT while casting ({rr})')

    # ---- failing calls end casting (why 2) once they have failed for 4 s: a renderer busy in a transition (UPnP 701) is not lost
    m.fail = True
    m.play_pos, m.pt = 1, (0, 100, 1)
    m.tick()
    for _ in range(3): m.step()
    m.tick()
    expect(m.f('cast_active') == 1, 'three failures within a second: still casting')
    for _ in range(4): m.step(1.0)
    expect(m.f('cast_active') == 1, 'the worker only reports; the tick ends it')
    n = len(m.mutes)
    calls = m.tick()
    expect(m.f('cast_active') == 0 and m.f('cast_status') == 2 and m.f('cast_why') == 2, 'three failures: ended, status 2, why 2')
    expect(m.mutes[n:] == [0] and m.f('cs_port') == 0, f'unmuted, the server stopped ({m.mutes[n:]})')
    expect(('timer_remove', 0x777) in calls, 'the timer removed')
    expect(m.step() == [], 'the worker does nothing more')

    # ---- the thread body: a stopped session's worker ends at once; the user's end sends Stop as it leaves
    fn, targ = m.workers[0]
    m.soap = []
    m.call(fn, a0=targ, count=1 << 28)
    expect(m.actions() == [], 'ended by failures: no farewell call')

    m = CM()
    A = m.record(path='/mnt/mmc/Music/a.flac', title='A')
    m.play([A], 0)
    expect(m.begin() == 1, 'begin')
    expect(m.step() == ['SetAVTransportURI', 'Play'], 'sent')
    fn, targ = m.workers[0]
    m.soap = []
    m.on_usleep = lambda: m.sleeps >= 2 and m.nested(PSYMS['cast_end'], 0)
    m.call(fn, a0=targ, count=1 << 28)
    expect(m.usleeps == [250000, 250000], f'rounds 250 ms apart ({m.usleeps})')
    expect(m.sleeps == 2 and m.actions() == ['Stop'], f'the worker loops round + 250 ms sleep until the user\'s end, then sends Stop once and leaves ({m.sleeps}, {m.actions()})')
    expect(m.f('cast_status') == 0 and m.f('cast_active') == 0 and m.mutes[-1] == 0 and m.f('cs_port') == 0, 'the user\'s end: off, unmuted, the server stopped')

    # ---- a failed round: the worker waits 1 s before trying again
    m = CM()
    A = m.record(path='/mnt/mmc/Music/a.flac', title='A')
    m.play([A], 0)
    m.begin()
    m.fail = True
    fn, targ = m.workers[0]
    m.on_usleep = lambda: m.sleeps >= 2 and m.nested(PSYMS['cast_end'], 0)
    m.call(fn, a0=targ, count=1 << 28)
    expect(m.usleeps == [1000000, 1000000], f'a failed call: 1 s to the next round ({m.usleeps})')

    # ---- a user Next onto the queued next in mid-track: sent at once, not waited for
    m = CM()
    A = m.record(path='/mnt/mmc/Music/a.flac', title='A')
    B = m.record(path='/mnt/mmc/Music/b.flac', title='B')
    m.play([A, B], 0)
    m.begin()
    m.step()
    tok = m.token()
    m.track_uri = f'http://192.168.1.20:8090/m1/{tok}/1.flac'
    m.pt = (2, 200, 1)
    expect(m.cycle(2.0) == ['GetPositionInfo', 'SetNextAVTransportURI'], 'B queued as Next')
    m.pt = (30, 200, 1)
    m.cycle(28.0)
    m.play_pos, m.pt = 1, (0, 180, 1)
    acts = m.cycle(0.5)
    expect(acts[:2] == ['SetAVTransportURI', 'Play'] and arg(m.soap[0][2], 'CurrentURI') == f'http://192.168.1.20:8090/m1/{tok}/2.flac',
           f'Next at 0:30 of 3:20: B sent at once with its URL ({acts})')

    # ---- a Seek that fails is sent again
    m = CM()
    A = m.record(path='/mnt/mmc/Music/a.flac', title='A')
    m.play([A], 0)
    m.begin()
    expect(m.step() == ['SetAVTransportURI', 'Play'], 'sent')
    m.fail_only = {'Seek'}
    m.pt = (91, 200, 1)
    expect(m.cycle(0.5) == ['Seek'], 'a jump: Seek (it fails)')
    m.fail_only = set()
    m.pt = (92, 200, 1)
    acts = m.cycle(1.0)
    expect(acts == ['Seek'] and arg(m.soap[0][2], 'Target') == '0:01:32', f'the next round: Seek again, to the position now ({acts})')

    # ---- begun while paused: the track is loaded, not paused or sought (a stopped renderer rejects both), then Play and Seek on resume
    m = CM()
    A = m.record(path='/mnt/mmc/Music/a.flac', title='A')
    m.play([A], 0)
    m.play_status, m.pt = 3, (60, 200, 1)
    m.fail_only = {'Pause', 'Seek'}
    m.begin()
    acts = m.step()
    expect(acts == ['SetAVTransportURI'], f'paused at begin: the track only ({acts})')
    acts = sum((m.moves(0.5) for _ in range(12)), [])
    expect(acts == [] and m.f('cast_active') == 1, f'still paused for 6 s: no Pause or Seek, casting goes on ({acts}, active {m.f("cast_active")})')
    m.fail_only = set()
    m.play_status = 2
    acts = m.moves(0.5) + m.moves(0.5)
    expect(acts == ['Play', 'Seek'] and arg(m.soap[-1][2], 'Target') == '0:01:00', f'resumed: Play, then Seek to the local position ({acts})')

    # ---- volume: the player's buttons step the renderer's own volume by as much (RenderingControl), from wherever it is
    m = CM()
    A = m.record(path='/mnt/mmc/Music/a.flac', title='A')
    C = m.record(path='/mnt/mmc/Music/c.dsf', title='C')
    m.play([A, C], 0)
    m.setword(VOL, 40); m.wiim_vol = 25
    m.begin()
    expect(m.step() == ['SetAVTransportURI', 'Play'] and m.wiim_vol == 25, f'begin: the renderer\'s volume left alone ({m.wiim_vol})')
    expect(m.moves() == [], 'no change: no volume call')
    m.setword(VOL, 43)
    acts = m.moves()
    expect(acts == ['GetVolume', 'SetVolume'] and m.wiim_vol == 28, f'+3 on the player: the renderer 25 -> 28 ({acts}, {m.wiim_vol})')
    sv = m.soap[-1] if m.soap else ('', [''], '')
    expect(sv[1][0] == f'SOAPACTION: "{RSVC}#SetVolume"' and m.soap_urls[-1] == RCONTROL and f'<u:SetVolume xmlns:u="{RSVC}">' in sv[2]
           and arg(sv[2], 'Channel') == 'Master' and arg(sv[2], 'InstanceID') == '0', f'SetVolume: RenderingControl:1 at its control URL, Master ({sv[1][:1]})')
    m.wiim_vol = 50   # changed in the renderer's own app
    m.setword(VOL, 41)
    m.moves()
    expect(m.wiim_vol == 48, f'-2 from the app\'s 50: 48 ({m.wiim_vol})')
    m.wiim_vol = 98; m.setword(VOL, 46); m.moves()
    expect(m.wiim_vol == 100, f'clamped at 100 ({m.wiim_vol})')
    m.wiim_vol = 2; m.setword(VOL, 30); m.moves()
    expect(m.wiim_vol == 0, f'clamped at 0 ({m.wiim_vol})')
    m.fail_only = {'GetVolume'}
    acts = []
    for v in range(31, 43):
        m.setword(VOL, v); acts += m.moves()
    expect(acts.count('GetVolume') == 12 and 'SetVolume' not in acts and m.f('cast_active') == 1, f'volume calls failing for 6 s: not counted, casting goes on ({acts[:4]}, active {m.f("cast_active")})')
    m.fail_only = set()
    expect(m.moves() == [] and m.wiim_vol == 0, 'a failed step is dropped, not replayed')
    m.play_pos = 1
    m.cycle(0.5)
    m.setword(VOL, 50)
    expect('GetVolume' not in m.moves(), 'an uncastable track (playing here): the buttons are the player\'s own')
    m.play_pos = 0
    m.cycle(0.5)
    expect('GetVolume' not in m.moves(), 'castable again: that change is not sent later')

    m = CM()
    A = m.record(path='/mnt/mmc/Music/a.flac', title='A')
    m.play([A], 0)
    m.setword(VOL, 40)
    m.begin(volume='')
    m.step()
    m.setword(VOL, 45)
    expect(m.moves() == [], 'a renderer without RenderingControl: no volume calls')

    # ---- a stop during a SOAP call: aborted, not counted
    m = CM()
    A = m.record(path='/mnt/mmc/Music/a.flac', title='A')
    m.play([A], 0)
    m.begin()
    m.sites = {}
    m.on_soap = lambda a: m.nested(PSYMS['cast_end'], 0)
    m.soap = []
    m.f('ce_step', count=1 << 28)
    expect(('curl_perform', CONTROL, 42) in m.calls and m.actions() == ['SetAVTransportURI'], f'cast_end mid-call: the transfer aborted, nothing more sent ({m.actions()})')

    # ---- deferred worker: begin again before the old worker left
    m = CM()
    A = m.record(path='/mnt/mmc/Music/a.flac', title='A')
    m.play([A], 0)
    m.begin()
    m.f('cast_end', 0)
    expect(m.begin() == 1 and len(m.workers) == 1, 'begin while the old worker still runs: 1, no second thread yet')
    fn, targ = m.workers[0]
    m.call(fn, a0=targ, count=1 << 28)
    m.tick()
    expect(len(m.workers) == 2, f'the old worker gone: the tick starts the new one ({len(m.workers)})')
    expect(m.step() == ['SetAVTransportURI', 'Play'], 'and it casts')

    # ---- Wi-Fi lost: ends with why 1
    m.net = 0
    n = len(m.mutes)
    m.tick()
    expect(m.f('cast_active') == 0 and m.f('cast_status') == 2 and m.f('cast_why') == 1 and m.mutes[n:] == [0] and m.f('cs_port') == 0,
           'Wi-Fi lost: ended, why 1, unmuted, the server stopped')
    expect(m.begin() == 0 and m.f('cast_active') == 0, 'no Wi-Fi: cast_begin fails')

    # ---- an uncastable track at the start: unmuted, nothing sent (the renderer's own music is left alone)
    m = CM()
    C = m.record(path='/mnt/mmc/Music/c.dsf', title='C')
    m.play([C], 0)
    expect(m.begin() == 1 and m.mutes == [], 'begin on a DSD track: casting, not muted')
    expect(m.step() == [], 'nothing sent')

    # ---- repeat one: no SetNext; the track starting again is sent again
    m = CM()
    A = m.record(path='/mnt/mmc/Music/a.flac', title='A')
    B = m.record(path='/mnt/mmc/Music/b.flac', title='B')
    m.play([A, B], 0)
    m.mode = 1
    m.begin()
    m.step()
    tok = m.token()
    m.track_uri = f'http://192.168.1.20:8090/m1/{tok}/1.flac'
    m.pt = (2, 200, 1)
    expect(m.cycle(2.0) == ['GetPositionInfo'], 'repeat one: no SetNext')
    m.pt = (198, 200, 1)
    m.cycle(0.5)
    m.pt = (0, 200, 1)
    acts = m.cycle(0.5)
    expect(acts == ['SetAVTransportURI', 'Play'], f'the same track again from the start: sent again ({acts})')

    # ---- repeat all on the last track: the first is next
    m = CM()
    A = m.record(path='/mnt/mmc/Music/a.flac', title='A')
    B = m.record(path='/mnt/mmc/Music/b.ogg', title='B')
    m.play([A, B], 1)
    m.mode = 3
    m.begin()
    m.step()
    tok = m.token()
    m.track_uri = f'http://192.168.1.20:8090/m1/{tok}/1.ogg'
    acts = m.cycle(2.0)
    expect(acts == ['GetPositionInfo', 'SetNextAVTransportURI'] and arg(m.soap[-1][2], 'NextURI') == f'http://192.168.1.20:8090/m1/{tok}/2.flac',
           f'repeat all: the first track is next ({acts})')

    # ---- a failed thread: begin fails, nothing left running
    m = CM(); m.fail_worker = True
    A = m.record(path='/mnt/mmc/Music/a.flac', title='A')
    m.play([A], 0)
    expect(m.begin() == 0, 'no worker thread: cast_begin 0')
    calls = list(m.calls)
    expect(('timer_remove', 0x777) in calls and m.f('cast_active') == 0 and m.f('cs_port') == 0 and m.mutes in ([], [0]), 'the timer removed, the server stopped, not muted')

    # ---- the timer's own end: ended inside the callback, it returns RET_OK and is not removed by hand
    m = CM()
    A = m.record(path='/mnt/mmc/Music/a.flac', title='A')
    m.play([A], 0)
    m.begin()
    fn = [c for c in m.calls if c[0] == 'timer_add'][0][1]
    m.net = 0
    rr = m.call(fn, count=1 << 26)
    expect(rr == O['RET_OK'] and ('timer_remove', 0x777) not in m.calls and m.f('cast_why') == 1, f'Wi-Fi lost in the timer: RET_OK, no timer_remove ({rr})')
