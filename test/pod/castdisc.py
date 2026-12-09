"""Play On's discovery (patch/castdisc.c, patch/cast.h) on the real compiled payload under Unicorn, against a scripted UDP socket and a scripted libcurl.

cd_search (the thread body): the UDP socket, IP_MULTICAST_TTL 2, the 5 s socket time-outs, the M-SEARCH sent twice to 239.255.255.250:1900, the replies read under selects of at most 1 s for
3 s on CLOCK_MONOTONIC, unique LOCATIONs, each description fetched once (connect 2 s, total 4 s, the body at most 32 KB, a truncated one still parsed), a description without AVTransport
dropped, results deduplicated by control URL and at most CD_MAX; cd_start / cd_state / cd_count / cd_get / cd_cancel around it (the page-owned thread recorded, not run; a cancel seen
within a select or a transfer). The socket machinery is test/pod/castsrv.py's, with datagrams added."""
import importlib.util, os, struct, sys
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


CS = sibling('castsrv')
UFD = 51
MSEARCH = (b'M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\nMX: 2\r\n'
           b'ST: urn:schemas-upnp-org:device:MediaRenderer:1\r\n\r\n')
DEV = 544   # struct cast_dev: name[64], control[160], loc[160], volume[160]
CONNECTTIMEOUT, TIMEOUT, FAILONERROR = 78, 13, 45


def reply(loc):
    return (f'HTTP/1.1 200 OK\r\nCACHE-CONTROL: max-age=1800\r\nEXT:\r\nLOCATION: {loc}\r\nSERVER: Linux UPnP/1.0\r\n'
            f'ST: urn:schemas-upnp-org:device:MediaRenderer:1\r\n\r\n').encode()


def desc(name, control, av=True, pad=0):
    svc = 'AVTransport' if av else 'RenderingControl'
    return (f'<?xml version="1.0"?><root xmlns="urn:schemas-upnp-org:device-1-0"><device><friendlyName>{name}</friendlyName>'
            f'<serviceList><service><serviceType>urn:schemas-upnp-org:service:{svc}:1</serviceType><controlURL>{control}</controlURL></service></serviceList>'
            f'{"<x>" + "p" * pad + "</x>" if pad else ""}</device></root>').encode()


class DM(CS.SM):
    """castsrv's scripted sockets plus one UDP socket (UFD): sendto recorded with its address, recvfrom from inbox, select on UFD readable while inbox has datagrams, else it
    times out and moves CLOCK_MONOTONIC on by its timeout (on_timeout runs first)."""
    def __init__(self):
        super().__init__()
        self.inbox, self.sent, self.mono, self.on_timeout = [], [], 100 * 10 ** 9, None
        self.sites, self.fetched = {}, []
        self.curl_site = self.site

    def site(self, url, o):
        self.fetched.append((url, o.get(CONNECTTIMEOUT), o.get(TIMEOUT), o.get(FAILONERROR)))
        return self.sites.get(url, {'rc': 7})   # CURLE_COULDNT_CONNECT

    def _hook(self, u, address, size, _):
        name = self.handlers.get(address, '')
        a0, a1, a2, a3, sp = u.reg_read_batch((UC_MIPS_REG_A0, UC_MIPS_REG_A1, UC_MIPS_REG_A2, UC_MIPS_REG_A3, UC_MIPS_REG_SP))
        stack = lambda i: self.word(sp + 16 + 4 * i)
        ret = None
        if name == 'socket' and a1 == 1:
            self.log.append(('socket', a0, a1, a2)); ret = -1 if 'udp' in self.fail_sock else UFD
        elif name == 'sendto':
            data, sa, alen = bytes(self.u.mem_read(a1, a2)), stack(0), stack(1)
            raw = bytes(self.u.mem_read(sa, 8)) if sa else b''
            self.sent.append((a0, data, a3, struct.unpack('<H', raw[:2])[0] if raw else None, raw[2:4], raw[4:8], alen))
            self.log.append(('sendto', a0)); ret = a2
        elif name == 'recvfrom':
            data = self.inbox.pop(0)[:a2] if self.inbox else b''
            self.u.mem_write(a1, data); self.log.append(('recvfrom', a0, a2)); ret = len(data)
        elif name == 'select' and self.sets(a1, a0) == [UFD]:
            tvp = stack(0)
            tv = (self.word(tvp), self.word(tvp + 4)) if tvp else None
            self.log.append(('select', a0, (UFD,), (), tv))
            if self.inbox:
                ret = 1
            else:
                if self.on_timeout: self.on_timeout()
                self.mono += (tv[0] * 10 ** 6 + tv[1]) * 1000 if tv else 10 ** 9
                ret = 0
        elif name == 'close' and a0 == UFD:
            self.log.append(('close', a0)); ret = 0
        elif name == 'clock_gettime' and a0 == 1:
            self.u.mem_write(a1, struct.pack('<ii', self.mono // 10 ** 9, self.mono % 10 ** 9)); ret = 0
        if ret is None: return super()._hook(u, address, size, _)
        u.reg_write(UC_MIPS_REG_V0, ret & 0xffffffff); u.reg_write(UC_MIPS_REG_PC, u.reg_read(UC_MIPS_REG_RA))

    def dev(self, i):
        out = self.alloc(DEV)
        r = self.f('cd_get', i, out)
        return r, self.read_cstr(out), self.read_cstr(out + 64), self.read_cstr(out + 224)

    def search(self):
        self.log, self.sent, self.fetched = [], [], []
        self.f('cd_search', count=1 << 28)


def run(ctx):
    expect = ctx.expect
    L1, L2, L3 = 'http://192.168.1.50:49152/description.xml', 'http://192.168.1.60:1400/xml/device_description.xml', 'http://192.168.1.70/d.xml'

    # ---- two replies with the same LOCATION and one other, a renderer without AVTransport, junk
    m = DM()
    m.inbox = [reply(L1), b'NOTIFY * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nNT: upnp:rootdevice\r\n\r\n', reply(L1), reply(L2), reply(L3), MSEARCH]
    m.sites = {L1: {'code': 200, 'body': desc('Living &amp; Room WiiM', '/upnp/control/rendertransport1')},
               L2: {'code': 200, 'body': desc('Kitchen', 'MediaRenderer/AVTransport/Control')},
               L3: {'code': 200, 'body': desc('Speaker', '/rc', av=False)}}
    m.search()
    L = m.log
    expect(L[0] == ('socket', 2, 1, 0), f'an AF_INET SOCK_DGRAM socket (MIPS: SOCK_DGRAM is 1): {L[0]}')
    expect(('setsockopt', UFD, 0, 33, (2,)) in L, 'IP_MULTICAST_TTL 2 (IPPROTO_IP 0, 33)')
    expect(('setsockopt', UFD, 0xffff, 0x1005, (5, 0)) in L and ('setsockopt', UFD, 0xffff, 0x1006, (5, 0)) in L, 'SO_SNDTIMEO and SO_RCVTIMEO of 5 s')
    expect(len(m.sent) == 2 and all(s[1] == MSEARCH for s in m.sent), f'the M-SEARCH sent twice, exactly ({[s[1][:20] for s in m.sent]})')
    expect(all(s[0] == UFD and s[3] == 2 and s[4] == b'\x07\x6c' and s[5] == bytes([239, 255, 255, 250]) and s[6] == 16 for s in m.sent),
           f'to 239.255.255.250:1900, the port in network order, a 16-byte sockaddr_in ({m.sent[0][3:]})')
    sel = [x for x in L if x[0] == 'select']
    expect(sel and all(x[4] is not None and 0 < x[4][0] * 1000000 + x[4][1] <= 1000000 for x in sel), f'every wait is a select of at most 1 s ({sel})')
    expect(m.mono == 103 * 10 ** 9, f'the replies are collected for 3 s on CLOCK_MONOTONIC ({(m.mono - 100 * 10 ** 9) / 1e9} s)')
    names = [x[0] for x in L]
    expect(('close', UFD) in L and m.fetched and names.index('close') < len(names), 'the socket closed')
    expect(not [x for x in L[names.index('close'):] if x[0] in ('select', 'recvfrom', 'sendto')], 'nothing read or sent after the close')
    expect([f[0] for f in m.fetched] == [L1, L2, L3], f'each LOCATION fetched once, in the order heard ({[f[0] for f in m.fetched]})')
    expect(all(f[1] == 2 and f[2] == 4 and f[3] == 1 for f in m.fetched), f'connect 2 s, total 4 s, an HTTP error fails ({m.fetched[0][1:]})')
    expect(m.f('cd_state') == 2 and m.f('cd_count') == 2, f'done: two renderers ({m.f("cd_state")}, {m.f("cd_count")})')
    expect(m.dev(0) == (1, 'Living & Room WiiM', 'http://192.168.1.50:49152/upnp/control/rendertransport1', L1), f'the first: name, control URL, location ({m.dev(0)})')
    expect(m.dev(1) == (1, 'Kitchen', 'http://192.168.1.60:1400/MediaRenderer/AVTransport/Control', L2), f'the second ({m.dev(1)})')
    expect(m.dev(2)[0] == 0 and m.dev(-1)[0] == 0, 'no third: the one without AVTransport dropped; cd_get out of range: 0')
    m.f('cd_cancel')
    expect(m.f('cd_state') == 0 and m.f('cd_count') == 0 and m.dev(0)[0] == 0, 'cd_cancel once done (the page closing): idle, nothing to read')

    # ---- two LOCATIONs with one control URL (a device announcing itself twice); a body over 32 KB still parsed; an unreachable one
    m = DM()
    L4 = 'http://192.168.1.50:49152/description2.xml'
    big = desc('Big', '/big/ctl', pad=60000)
    m.inbox = [reply(L1), reply(L4), reply('http://192.168.1.80/big.xml'), reply('http://192.168.1.90/gone.xml')]
    m.sites = {L1: {'code': 200, 'body': desc('WiiM', '/upnp/control/rendertransport1')}, L4: {'code': 200, 'body': desc('WiiM again', '/upnp/control/rendertransport1')},
               'http://192.168.1.80/big.xml': {'code': 200, 'body': big, 'chunk': 16384}}
    m.search()
    expect(len(m.fetched) == 4 and m.f('cd_count') == 2, f'four fetched, two results: one control URL is one renderer ({len(m.fetched)}, {m.f("cd_count")})')
    expect(m.dev(0)[1] == 'WiiM' and m.dev(1)[1:3] == ('Big', 'http://192.168.1.80/big/ctl'), f'the first of a control URL kept; the 60 KB description parsed from its first 32 KB ({m.dev(1)})')
    m2 = DM()
    m2.inbox = [reply('http://192.168.1.81/trunc.xml')]
    m2.sites = {'http://192.168.1.81/trunc.xml': {'code': 200, 'body': desc('Cut', '/c/ctl')[:-20] + b'x' * 40000}}
    m2.search()
    expect(m2.f('cd_count') == 1 and m2.dev(0)[1] == 'Cut', f'a truncated description that still has the name and the control URL: kept ({m2.dev(0)})')
    m2 = DM()
    m2.inbox = [reply('http://192.168.1.82/e.xml')]
    m2.sites = {'http://192.168.1.82/e.xml': {'code': 404, 'body': desc('Err', '/e/ctl'), 'rc': 22}}
    m2.search()
    expect(m2.f('cd_count') == 0 and m2.f('cd_state') == 2, 'an HTTP error: nothing kept')

    # ---- more than 16 LOCATIONs, more than CD_MAX renderers
    m = DM()
    locs = [f'http://192.168.1.{100 + i}/d.xml' for i in range(20)]
    m.inbox = [reply(x) for x in locs]
    m.sites = {x: {'code': 200, 'body': desc(f'R{i}', '/ctl')} for i, x in enumerate(locs)}
    m.search()
    expect([f[0] for f in m.fetched][:8] == locs[:8] and len(m.fetched) <= 16, f'at most 16 LOCATIONs kept ({len(m.fetched)})')
    expect(m.f('cd_count') == 8 and [m.dev(i)[1] for i in range(8)] == [f'R{i}' for i in range(8)], f'at most CD_MAX (8) renderers ({m.f("cd_count")})')

    # ---- no replies
    m = DM()
    m.search()
    expect(m.f('cd_state') == 2 and m.f('cd_count') == 0 and not m.fetched, 'no replies: done, none, nothing fetched')
    expect(len([x for x in m.log if x[0] == 'select']) == 3 and ('close', UFD) in m.log, f'three 1 s waits, the socket closed ({len([x for x in m.log if x[0] == "select"])})')
    m = DM(); m.fail_sock = {'udp'}
    m.search()
    expect(m.f('cd_state') == 2 and m.f('cd_count') == 0 and not m.sent, 'no socket: done with none')

    # ---- cancel during the wait: ends at that select, nothing fetched
    m = DM()
    m.inbox = [reply(L1)]
    m.sites = {L1: {'code': 200, 'body': desc('WiiM', '/ctl')}}
    m.on_timeout = lambda: m.nested(PSYMS['cd_cancel'])
    m.search()
    sel = [x for x in m.log if x[0] == 'select']
    expect(len(sel) == 2 and not m.fetched, f'cancelled during the wait: the next look ends it, no description fetched ({len(sel)} selects, {m.fetched})')
    expect(('close', UFD) in m.log and m.f('cd_state') == 0 and m.f('cd_count') == 0, 'the socket closed, idle again, no results')

    # ---- cancel during a description: the transfer aborted, no more fetched
    m = DM()
    m.inbox = [reply(L1), reply(L2)]
    m.sites = {L1: {'code': 200, 'body': desc('WiiM', '/ctl', pad=20000), 'chunk': 1000, 'xfer': lambda u, sent, total: sent >= 3000 and m.nested(PSYMS['cd_cancel'])},
               L2: {'code': 200, 'body': desc('Kitchen', '/ctl')}}
    m.search()
    expect([f[0] for f in m.fetched] == [L1] and ('curl_perform', L1, 42) in m.calls, f'cancelled mid-transfer: aborted by the callback, the next not fetched ({m.fetched}, {[c for c in m.calls if c[0] == "curl_perform"]})')
    expect(m.f('cd_state') == 0 and m.f('cd_count') == 0, 'idle, no results')

    # ---- cd_start: the page-owned thread
    m = DM()
    m.inbox = [reply(L2)]
    m.sites = {L2: {'code': 200, 'body': desc('Kitchen', '/ctl')}}
    m.log = []
    r = m.f('cd_start'); calls = list(m.calls)
    expect(r == 1 and m.f('cd_state') == 1, 'cd_start: started, searching')
    order = [c[0] for c in calls if c[0] in ('curl_global_init', 'pthread_detach')]
    expect(order == ['curl_global_init', 'pthread_detach'] and len(m.threads) == 1, f'net_init on the UI thread before the thread is made ({order})')
    expect(('pthread_detach', 0x1235) in calls, f'one thread, detached ({[c for c in calls if c[0] == "pthread_detach"]})')
    expect(m.f('cd_start') == 0 and len(m.threads) == 1, 'cd_start while searching: 0, no second thread')
    expect(m.f('cd_count') == 0 and m.dev(0)[0] == 0, 'nothing to read while searching')
    fn, arg = m.threads[0]
    m.call(fn, a0=arg, count=1 << 28)
    expect(m.f('cd_state') == 2 and m.f('cd_count') == 1 and m.dev(0)[1] == 'Kitchen', 'the thread ran: done, one renderer')
    expect(m.f('cd_start') == 1 and m.f('cd_state') == 1 and m.f('cd_count') == 0 and len(m.threads) == 2, 'cd_start when done: a new search, the old results gone')
    m.f('cd_cancel')
    expect(m.f('cd_state') == 1 and m.f('cd_start') == 0, 'cancelled before the thread ran: searching until the thread sees it')
    fn, arg = m.threads[1]
    m.log, m.fetched = [], []
    m.inbox = [reply(L2)]
    m.call(fn, a0=arg, count=1 << 28)
    expect(m.f('cd_state') == 0 and not m.fetched and not [x for x in m.log if x[0] == 'sendto'], f'the thread sees the cancel at once: idle, nothing sent or fetched ({m.log[:3]})')
    m = DM(); m.fail_sock = {'thread'}
    expect(m.f('cd_start') == 0 and m.f('cd_state') == 0, 'no thread: 0, idle')
