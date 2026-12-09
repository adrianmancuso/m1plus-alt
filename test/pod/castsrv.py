"""Play On's media server (patch/castsrv.c, patch/cast.h) on the real compiled payload under Unicorn, against scripted sockets.

cs_start (the socket, SO_REUSEADDR, the bind from 8090 up to 8095, listen, the token, the listener thread recorded, not run), cs_publish / cs_url (the ring of 4 serials, the URL),
cs_serve on one scripted client (GET, HEAD, Range, 404, 405, 416, a client that goes away mid-file, a silent client, a stop mid-file), and the listener's body run once by hand
(accept, the 5 s socket time-outs, the limit of 4 connections, the stop). Every TCP send must carry MSG_NOSIGNAL (0x4000) and every wait must be at most 1 s."""
import re, struct
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

LFD = 50                 # the listening socket the scripted socket() returns
MSG_NOSIGNAL = 0x4000
PATH = '/mnt/sd/Music/A & B/01 Track.flac'
DATA = bytes((i * 7 + (i >> 8)) & 0xff for i in range(40000))   # > 2 x 16 KB: the body takes three reads


class Client:
    """One accepted connection: the request in chunks (recv), what the server sent; fail_at: send returns -1 once that many bytes went out; silent: never readable; stall: that many
    waits for writing time out once the body has begun (a paused renderer that stops reading)."""
    def __init__(self, req=b'', chunks=None, fail_at=None, silent=False, max_send=None, stall=0):
        self.chunks = list(chunks) if chunks is not None else [req]
        self.out, self.fail_at, self.silent, self.max_send, self.stall = bytearray(), fail_at, silent, max_send, stall
        self.failed = self.closed = False
        self.sends_after_fail = 0


class SM(Machine):
    """A base machine with scripted TCP sockets: socket / setsockopt / bind / listen / accept / select / recv / send / close on the socket fds; files are the harness's (m.fs)."""
    def __init__(self):
        super().__init__()
        self.ip = b'192.168.1.20'
        self.clients, self.pending, self.log = {}, [], []
        self.bind_fail, self.fail_sock, self.threads = set(), set(), []
        self.on_send = self.on_idle = None

    def sets(self, p, n):
        if not p: return []
        return [fd for fd in range(n) if self.word(p + 4 * (fd >> 5)) >> (fd & 31) & 1]

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address, '')
        a0, a1, a2, a3, sp = u.reg_read_batch((UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2, UC_MIPS_REG_A3, UC_MIPS_REG_SP))
        stack = lambda i: self.word(sp + 16 + 4 * i)
        ret = None
        if name == 'socket':
            self.log.append(('socket', a0, a1, a2)); ret = -1 if 'socket' in self.fail_sock else LFD
        elif name == 'setsockopt':
            val = bytes(self.u.mem_read(a3, stack(0)))
            self.log.append(('setsockopt', a0, a1, a2, struct.unpack('<%di' % (len(val) // 4), val))); ret = 0
        elif name == 'bind':
            raw = bytes(self.u.mem_read(a1, 8))
            fam, port, addr = struct.unpack('<H', raw[:2])[0], struct.unpack('>H', raw[2:4])[0], raw[4:8]
            self.log.append(('bind', a0, fam, port, addr, a2)); ret = -1 if port in self.bind_fail else 0
        elif name == 'listen':
            self.log.append(('listen', a0, a1)); ret = -1 if 'listen' in self.fail_sock else 0
        elif name == 'accept':
            self.log.append(('accept', a0, a1, a2))
            ret = self.pending.pop(0) if self.pending else -1
        elif name == 'select':
            rd, wr, tvp = self.sets(a1, a0), self.sets(a2, a0), stack(0)
            tv = (self.word(tvp), self.word(tvp + 4)) if tvp else None
            self.log.append(('select', a0, tuple(rd), tuple(wr), tv))
            ret = 0
            for fd in rd:
                if fd == LFD:
                    if self.pending: ret += 1
                    elif self.on_idle: self.on_idle()
                elif fd in self.clients and not self.clients[fd].silent: ret += 1
            for fd in wr:
                if fd in self.clients:
                    c = self.clients[fd]
                    if c.stall and len(c.out) > 1000: c.stall -= 1; wr = [x for x in wr if x != fd]
                    else: ret += 1
            if ret:   # select leaves only the ready descriptors set
                for p, fds in ((a1, rd), (a2, wr)):
                    if p: self.u.mem_write(p, bytes(128))
                    for fd in fds:
                        if (fd == LFD and self.pending) or (fd in self.clients and (fd in wr if p == a2 else not self.clients[fd].silent)):
                            w = self.word(p + 4 * (fd >> 5)); self.setword(p + 4 * (fd >> 5), w | 1 << (fd & 31))
        elif name == 'recv':
            c = self.clients[a0]
            data = c.chunks.pop(0)[:a2] if c.chunks else b''
            self.u.mem_write(a1, data); self.log.append(('recv', a0, a2, a3, len(data))); ret = len(data)
        elif name == 'send':
            c = self.clients[a0]
            data = bytes(self.u.mem_read(a1, a2))
            self.log.append(('send', a0, a2, a3))
            if c.failed: c.sends_after_fail += 1
            if c.max_send: data = data[:c.max_send]
            if c.fail_at is not None and len(c.out) + len(data) > c.fail_at:
                c.failed = True; ret = -1
            else:
                c.out += data; ret = len(data)
            if self.on_send: self.on_send()
        elif name == 'close' and (a0 == LFD or a0 in self.clients):
            self.log.append(('close', a0)); ret = 0
            if a0 in self.clients: self.clients[a0].closed = True
        elif name == 'pthread_create':
            self.threads.append((a2, a3)); self.log.append(('pthread_create', a2, a3))
            ret = 11 if 'thread' in self.fail_sock else 0
            if not ret: self.setword(a0, 0x1234 + len(self.threads))
        elif name == 'getpid':
            ret = 4242
        if ret is None: return super()._hook(u, address, size, _)
        u.reg_write(UC_MIPS_REG_V0, ret & 0xffffffff); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))

    def f(self, name, *args, count=1 << 26):
        a = list(args) + [0] * (4 - len(args))
        r = self.call(PSYMS[name], a0=a[0], a1=a[1], a2=a[2], a3=a[3], count=count)
        return r - (1 << 32) if r >= 1 << 31 else r

    def token(self): return self.read_cstr(self.f('cs_token'))

    def serve(self, fd, req=None, **kw):
        c = Client(req.encode('latin-1') if isinstance(req, str) else req, **kw)
        self.clients[fd] = c; self.log = []
        self.f('cs_serve', fd)
        return c


def parse(out):
    """-> (status, headers lower-cased, body)."""
    head, _, body = bytes(out).partition(b'\r\n\r\n')
    lines = head.decode('latin-1').split('\r\n')
    hdr = {}
    for ln in lines[1:]:
        k, _, v = ln.partition(':'); hdr[k.strip().lower()] = v.strip()
    return lines[0], hdr, body


def run(ctx):
    expect = ctx.expect

    # ---- cs_start: the listening socket and the token
    m = SM(); m.fs[PATH] = DATA
    m.log = []
    port = m.f('cs_start')
    L = m.log
    expect(port == 8090, f'cs_start returns the port it bound ({port})')
    expect(L[0] == ('socket', 2, 2, 0), f'an AF_INET SOCK_STREAM socket (MIPS: SOCK_STREAM is 2): {L[0]}')
    expect(('setsockopt', LFD, 0xffff, 4, (1,)) in L, 'SO_REUSEADDR (SOL_SOCKET 0xffff, 4 on MIPS) before the bind')
    b = [x for x in L if x[0] == 'bind']
    expect(len(b) == 1 and b[0][1:] == (LFD, 2, 8090, b'\0\0\0\0', 16), f'bound to 0.0.0.0:8090, the port in network order, a 16-byte sockaddr_in: {b}')
    expect(('listen', LFD, 4) in L, 'listen with a backlog of 4')
    names = [x[0] for x in L]
    expect(names.index('setsockopt') < names.index('bind') < names.index('listen') < names.index('pthread_create'), f'socket, option, bind, listen, then the thread: {names}')
    expect(len(m.threads) == 1 and ('pthread_detach', 0x1235) in m.calls, 'one listener thread, detached')
    expect(m.f('cs_port') == 8090, 'cs_port')
    tok = m.token()
    expect(re.fullmatch(r'[0-9a-f]{8}', tok) is not None, f'the token is 8 lower-case hex characters ({tok!r})')
    expect(m.f('cs_start') == 8090 and len(m.threads) == 1, 'cs_start while running: the same port, no second listener')
    m.f('cs_stop')
    expect(m.f('cs_port') == 0, 'cs_port is 0 once stopped')
    m.wall = 1700000777
    expect(m.f('cs_start') == 8090 and len(m.threads) == 2, 'started again after a stop: a new listener')
    expect(m.token() != tok, f'a new casting session has a new token ({m.token()} / {tok})')
    m.f('cs_stop')

    # bind falls back 8091 .. 8095
    m2 = SM(); m2.bind_fail = {8090}; m2.log = []
    expect(m2.f('cs_start') == 8091 and [x[3] for x in m2.log if x[0] == 'bind'] == [8090, 8091], f'8090 taken: 8091 ({[x for x in m2.log if x[0] == "bind"]})')
    m2.f('cs_stop')
    m3 = SM(); m3.bind_fail = set(range(8090, 8096)); m3.log = []
    r = m3.f('cs_start')
    expect(r == -1 and [x[3] for x in m3.log if x[0] == 'bind'] == list(range(8090, 8096)), f'every port taken: -1 after 8090 .. 8095 ({r})')
    expect(('close', LFD) in m3.log and not m3.threads and m3.f('cs_port') == 0, 'and the socket closed, no thread')
    m4 = SM(); m4.fail_sock = {'thread'}; m4.log = []
    expect(m4.f('cs_start') == -1 and ('close', LFD) in m4.log and m4.f('cs_port') == 0, 'no listener thread: -1, the socket closed')
    m5 = SM(); m5.fail_sock = {'socket'}; m5.log = []
    expect(m5.f('cs_start') == -1 and not [x for x in m5.log if x[0] == 'bind'], 'no socket: -1')

    # ---- cs_publish / cs_url
    m.log = []
    expect(m.f('cs_start') == 8090, 'started for the serving tests')
    tok = m.token()
    s1 = m.f('cs_publish', m.cstr(PATH))
    expect(s1 > 0, f'cs_publish returns a serial ({s1})')
    out = m.alloc(200)

    def url(serial, path, size=200):
        r = m.f('cs_url', serial, m.cstr(path), out, size)
        return r, m.read_cstr(out)
    r, u = url(s1, PATH)
    expect(u == f'http://192.168.1.20:8090/m1/{tok}/{s1}.flac' and r == len(u), f'cs_url: http://<ip>:<port>/m1/<token>/<serial>.<ext> ({r} {u!r})')
    expect(not any(c[0] == 'networkGetIPAddr' for c in m.calls), 'cs_url (the worker thread) calls no stock function: the address is the one cs_start read')
    expect(url(s1, '/mnt/sd/X.FLAC')[1].endswith(f'/{s1}.flac'), 'the extension in lower case; the path never appears in the URL')
    expect(url(s1, PATH, size=20)[0] == -1, 'a URL that does not fit: -1')
    m6 = SM(); m6.ip = b''
    expect(m6.f('cs_start') == 8090 and any(c[0] == 'networkGetIPAddr' and c[1] == 0 for c in m6.calls), 'cs_start (the UI thread) reads the address with networkGetIPAddr(0, ..)')
    o6 = m6.alloc(200)
    expect(m6.f('cs_url', 1, m6.cstr(PATH), o6, 200) == -1, 'no address at the start: cs_url -1')
    expect(url(s1, '/mnt/sd/noext')[0] == -1, 'no extension: -1')

    # ---- cs_serve: 200, the whole file
    def req(target, method='GET', extra=''):
        return f'{method} {target} HTTP/1.1\r\nHost: 192.168.1.20:8090\r\nUser-Agent: WiiM\r\n{extra}\r\n'
    T = lambda s: f'/m1/{tok}/{s}.flac'

    def sends_ok(fd): return all(x[3] & MSG_NOSIGNAL for x in m.log if x[0] == 'send' and x[1] == fd)

    c = m.serve(60, req(T(s1)))
    st, h, body = parse(c.out)
    expect(st == 'HTTP/1.1 200 OK', f'GET: 200 ({st!r})')
    expect(h.get('content-type') == 'audio/flac' and h.get('content-length') == '40000' and h.get('accept-ranges') == 'bytes' and h.get('connection') == 'close',
           f'200 headers: Content-Type from the MIME map, Content-Length, Accept-Ranges, Connection: close ({h})')
    expect('content-range' not in h, 'no Content-Range on 200')
    expect(body == DATA, f'the whole file as the body ({len(body)} bytes)')
    expect(sends_ok(60), 'every send passes MSG_NOSIGNAL')
    expect(c.closed and ('close', PATH) in m.calls, 'the file and the socket closed')
    expect(all(x[2] <= 16384 for x in m.log if x[0] == 'send'), 'the body goes out 16 KB at a time')
    sel = [x for x in m.log if x[0] == 'select']
    expect(sel and all(x[4] is not None and x[4][0] * 1000000 + x[4][1] <= 1000000 for x in sel), f'every wait is a select of at most 1 s: {sel[:3]}')

    # the request in pieces; partial sends
    c = m.serve(61, None, chunks=[b'GET ' + T(s1).encode(), b' HTTP/1.1\r\nHost: x\r\n', b'\r\n'], max_send=1000)
    st, h, body = parse(c.out)
    expect(st == 'HTTP/1.1 200 OK' and body == DATA, f'a request read in three pieces, sends that take part of the buffer ({st!r}, {len(body)})')

    # 206
    c = m.serve(62, req(T(s1), extra='rAnGe: bytes=10-19\r\n'))
    st, h, body = parse(c.out)
    expect(st == 'HTTP/1.1 206 Partial Content' and h.get('content-range') == 'bytes 10-19/40000' and h.get('content-length') == '10' and body == DATA[10:20],
           f'Range bytes=10-19 (header name in any case): 206 and the ten bytes ({st!r} {h} {body!r})')
    expect(h.get('content-type') == 'audio/flac' and h.get('accept-ranges') == 'bytes' and h.get('connection') == 'close' and sends_ok(62), '206 keeps the other headers')
    for rng, a, z in (('bytes=39990-', 39990, 39999), ('bytes=-5', 39995, 39999), ('bytes=20000-39999', 20000, 39999), ('bytes=0-', 0, 39999)):
        c = m.serve(63, req(T(s1), extra=f'Range: {rng}\r\n'))
        st, h, body = parse(c.out)
        expect(st.startswith('HTTP/1.1 206') and h.get('content-range') == f'bytes {a}-{z}/40000' and body == DATA[a:z + 1] and h.get('content-length') == str(z - a + 1),
               f'Range {rng}: bytes {a}-{z} ({h.get("content-range")} {len(body)})')

    # 416
    c = m.serve(64, req(T(s1), extra='Range: bytes=40000-\r\n'))
    st, h, body = parse(c.out)
    expect(st == 'HTTP/1.1 416 Range Not Satisfiable' and h.get('content-range') == 'bytes */40000' and h.get('content-length') == '0' and body == b'' and c.closed,
           f'beyond the end: 416, Content-Range bytes */size, no body ({st!r} {h})')
    expect(('close', PATH) in m.calls, '416: the file closed')

    # HEAD
    c = m.serve(65, req(T(s1), method='HEAD'))
    st, h, body = parse(c.out)
    expect(st == 'HTTP/1.1 200 OK' and h.get('content-length') == '40000' and body == b'' and not any(x == ('read', PATH) for x in m.calls),
           f'HEAD: the headers only, the file not read ({st!r} {len(body)})')
    c = m.serve(65, req(T(s1), method='HEAD', extra='Range: bytes=10-19\r\n'))
    st, h, body = parse(c.out)
    expect(st.startswith('HTTP/1.1 206') and h.get('content-range') == 'bytes 10-19/40000' and body == b'', 'HEAD with a Range: the 206 headers only')

    # 405, 404, 400
    c = m.serve(66, req(T(s1), method='POST'))
    st, h, _ = parse(c.out)
    expect(st == 'HTTP/1.1 405 Method Not Allowed' and h.get('allow') == 'GET, HEAD' and h.get('connection') == 'close' and c.closed and sends_ok(66), f'POST: 405 ({st!r} {h})')
    for t, why in ((f'/m1/00000000/{s1}.flac' if tok != '00000000' else f'/m1/11111111/{s1}.flac', 'a wrong token'), (f'/m1/{tok}/{s1 + 1}.flac', 'a serial not published'),
                   (f'/m1/{tok}/{s1}', 'no extension'), (f'/m1/{tok}/x.flac', 'no serial'), ('/', 'the root'), (f'/m1/{tok}/{s1}.flac/../../etc', 'a longer path'),
                   (f'/m1/{tok}x/{s1}.flac', 'a longer token'), (PATH.replace(' ', '%20'), 'a file path')):
        c = m.serve(67, req(t))
        st, h, body = parse(c.out)
        expect(st == 'HTTP/1.1 404 Not Found' and h.get('content-length') == '0' and c.closed and not any(x[0] == 'open' for x in m.calls), f'404 for {why} ({t}: {st!r})')
    c = m.serve(67, b'GARBAGE\r\n\r\n')
    expect(parse(c.out)[0] == 'HTTP/1.1 400 Bad Request' and c.closed, f'a request line without a target: 400 ({bytes(c.out[:40])!r})')
    c = m.serve(67, b'GET /' + b'a' * 3000 + b' HTTP/1.1\r\n\r\n', chunks=[b'GET /' + b'a' * 1000] * 4)
    expect(parse(c.out)[0].startswith('HTTP/1.1 4') and c.closed and sum(x[4] for x in m.log if x[0] == 'recv') <= 2048, f'a request over 2 KB: refused, at most 2 KB read ({bytes(c.out[:40])!r})')
    m.fs.pop('/mnt/sd/gone.mp3', None)
    sg = m.f('cs_publish', m.cstr('/mnt/sd/gone.mp3'))
    c = m.serve(67, req(f'/m1/{tok}/{sg}.mp3'))
    expect(parse(c.out)[0] == 'HTTP/1.1 404 Not Found' and c.closed, 'a published file that cannot be opened: 404')

    # the ring keeps the last four
    m.fs['/mnt/sd/b.mp3'] = b'B' * 100
    ser = [m.f('cs_publish', m.cstr('/mnt/sd/b.mp3')) for _ in range(4)]
    expect(ser == sorted(ser) and len(set(ser)) == 4 and ser[0] > sg, f'serials count up ({ser})')
    c = m.serve(68, req(T(s1)))
    expect(parse(c.out)[0] == 'HTTP/1.1 404 Not Found', 'an old serial beyond the ring of four: 404')
    for s in ser:
        c = m.serve(68, req(f'/m1/{tok}/{s}.mp3'))
        st, h, body = parse(c.out)
        expect(st == 'HTTP/1.1 200 OK' and h.get('content-type') == 'audio/mpeg' and body == b'B' * 100, f'serial {s} (one of the last four): 200 ({st!r})')
    c = m.serve(68, req(f'/m1/{tok}/{ser[-1]}.flac'))
    expect(parse(c.out)[1].get('content-type') == 'audio/mpeg', 'the type is the file\'s, whatever the URL\'s extension says')

    # ---- a client that goes away mid-file
    s2 = m.f('cs_publish', m.cstr(PATH))
    c = m.serve(69, req(f'/m1/{tok}/{s2}.flac'), fail_at=20000)
    expect(c.failed and c.sends_after_fail == 0, f'send fails (the client closed): nothing more is sent ({c.sends_after_fail})')
    expect(c.closed and ('close', PATH) in m.calls, 'the file and the socket closed')
    expect(sum(1 for x in m.calls if x == ('read', PATH)) <= 2, 'reading stops with the sending')
    expect(sends_ok(69), 'MSG_NOSIGNAL on every send, the failing one too')
    c = m.serve(69, req(f'/m1/{tok}/{s2}.flac'), fail_at=10)
    expect(c.failed and c.sends_after_fail == 0 and c.closed and ('close', PATH) in m.calls, 'gone during the headers: no body, both closed')

    # a paused renderer that stops reading for 30 s, then reads on: the stream is kept, not cut after 5 s
    s4 = m.f('cs_publish', m.cstr(PATH))
    c = m.serve(72, req(f'/m1/{tok}/{s4}.flac'), stall=30)
    st, h, body = parse(c.out)
    expect(c.stall == 0 and body == DATA and c.closed, f'a 30 s stall mid-body: waited out, the whole file sent ({len(body)}, {c.stall} waits left)')

    # a silent client: five 1 s waits, then the socket closed with no answer
    c = m.serve(70, None, silent=True)
    sel = [x for x in m.log if x[0] == 'select']
    expect(c.out == b'' and c.closed and len(sel) == 5 and all(x[4] == (1, 0) for x in sel), f'a silent client: 5 x 1 s, then closed ({len(sel)} {sel[:1]})')
    c = m.serve(70, None, chunks=[b'GET / HTTP/1.1\r\n'])
    expect(c.out == b'' and c.closed, 'a client that closes before the end of the headers: closed with no answer')

    # the server stopped mid-file: the transfer ends at the next block
    s3 = m.f('cs_publish', m.cstr(PATH))
    stopped = []

    def stop_once():
        if not stopped and len(m.clients[71].out) > 100:
            stopped.append(1); m.setword(PSYMS['cs_gen'], m.word(PSYMS['cs_gen']) + 1)
    m.on_send = stop_once
    c = m.serve(71, req(f'/m1/{tok}/{s3}.flac'))
    m.on_send = None
    expect(stopped and len(c.out) < 20000 and c.closed and ('close', PATH) in m.calls, f'stopped mid-file: the transfer ends at the next block, both closed ({len(c.out)})')
    m.f('cs_stop')

    # ---- the listener, run once by hand
    m = SM(); m.fs[PATH] = DATA; m.log = []
    expect(m.f('cs_start') == 8090, 'started for the listener test')
    fn, arg = m.threads[0]
    tok = m.token()
    s = m.f('cs_publish', m.cstr(PATH))
    m.threads, m.log = [], []
    m.pending = [80, 81, 82, 83, 84]
    for fd in m.pending: m.clients[fd] = Client(req(f'/m1/{tok}/{s}.flac').encode())
    idle = []

    def idle_stop():
        idle.append(1)
        if len(idle) == 2: m.setword(PSYMS['cs_gen'], m.word(PSYMS['cs_gen']) + 1)
    m.on_idle = idle_stop
    m.call(fn, a0=arg, count=1 << 26)
    L = m.log
    sel = [x for x in L if x[0] == 'select']
    expect(sel and all(x[2] == (LFD,) and x[4] == (1, 0) for x in sel), f'the listener waits on its socket 1 s at a time ({sel[:2]})')
    expect(len(m.threads) == 4, f'four connections at once: four threads ({len(m.threads)})')
    expect(('close', 84) in L and not any(x[0] == 'send' for x in L), 'the fifth is closed at once, unanswered')
    for fd in (80, 81, 82, 83):
        expect(('setsockopt', fd, 0xffff, 0x1005, (5, 0)) in L and ('setsockopt', fd, 0xffff, 0x1006, (5, 0)) in L, f'fd {fd}: SO_SNDTIMEO and SO_RCVTIMEO of 5 s')
    expect(sum(1 for c in m.calls if c[0] == 'pthread_detach') == 4, 'each connection thread detached')
    expect(L[-1] == ('close', LFD) and len(idle) == 2, f'stopped: the listener closes its socket and returns ({L[-1]})')
    expect(m.word(PSYMS['cs_live']) == 4, 'four connections live')
    cfn, carg = m.threads[0]
    m.log = []
    m.call(cfn, a0=carg, count=1 << 26)
    expect(m.word(PSYMS['cs_live']) == 3 and m.clients[80].closed, 'a connection thread ends: one slot freed')
    expect(m.clients[80].out == b'', 'a connection made before the stop serves nothing after it')
