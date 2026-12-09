"""Play On's UPnP string helpers (patch/castxml.c, patch/cast.h): SSDP replies, the device description, escaping, DIDL-Lite, SOAP envelopes, response values, H:MM:SS, HTTP Range and the MIME map."""
import struct
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

DESC = '''<?xml version="1.0"?>
<root xmlns="urn:schemas-upnp-org:device-1-0"><specVersion><major>1</major><minor>0</minor></specVersion>
<device><deviceType>urn:schemas-upnp-org:device:MediaRenderer:1</deviceType><friendlyName>Living &amp; Room &quot;WiiM&quot;</friendlyName>
<serviceList>
<service><serviceType>urn:schemas-upnp-org:service:RenderingControl:1</serviceType><serviceId>urn:upnp-org:serviceId:RenderingControl</serviceId><controlURL>/upnp/control/rendercontrol1</controlURL></service>
<service><serviceType>urn:schemas-upnp-org:service:AVTransport:1</serviceType><serviceId>urn:upnp-org:serviceId:AVTransport</serviceId><SCPDURL>/description/rendertransport1.xml</SCPDURL><controlURL>/upnp/control/rendertransport1</controlURL><eventSubURL>/upnp/event/rendertransport1</eventSubURL></service>
</serviceList></device></root>'''
LOC = 'http://192.168.1.171:49152/description.xml'
CTRL = 'http://192.168.1.171:49152/upnp/control/rendertransport1'
RCTRL = 'http://192.168.1.171:49152/upnp/control/rendercontrol1'
DIDL = ('<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/">'
        '<item id="1" parentID="0" restricted="1"><dc:title>%s</dc:title>%s%s<upnp:class>object.item.audioItem.musicTrack</upnp:class>'
        '<res protocolInfo="http-get:*:%s:*">%s</res></item></DIDL-Lite>')


class CX:
    def __init__(self):
        self.m = Machine()

    def fn(self, name, *a, buf=0):
        return self.m.call(PSYMS[name], a0=a[0] if a else 0, a1=a[1] if len(a) > 1 else 0, a2=a[2] if len(a) > 2 else 0, a3=a[3] if len(a) > 3 else 0, count=1 << 24)

    def rd(self, a): return self.m.read_cstr(a).encode('latin-1').decode('utf-8', 'replace')   # (read_cstr gives the bytes as code points)

    def sgn(self, v): return v - (1 << 32) if v >= 1 << 31 else v

    def out(self, name, *args, size=1024):
        """Call name(out, size, ...)-style or (..., out, size): args holds ints/str/None, 'OUT' is the buffer, 'SIZE' its size. -> (result, buffer text)."""
        m = self.m
        buf = m.alloc(size + 16); m.u.mem_write(buf, b'\xAA' * (size + 16))
        a = [buf if x == 'OUT' else size if x == 'SIZE' else (m.cstr(x) if isinstance(x, str) else (x or 0)) for x in args]
        for i, v in enumerate(a[4:]): m.setword(STACK + 16 + 4 * i, v)   # o32: arguments 4.. are on the stack after the 16-byte register save area
        r = self.sgn(m.call(PSYMS[name], a0=a[0], a1=a[1], a2=a[2] if len(a) > 2 else 0, a3=a[3] if len(a) > 3 else 0, count=1 << 24))
        guard = bytes(m.u.mem_read(buf + size, 16))
        return r, self.rd(buf), guard == b'\xAA' * 16


def run(ctx):
    expect = ctx.expect
    c = CX(); m = c.m

    # SSDP
    resp = 'HTTP/1.1 200 OK\r\nCACHE-CONTROL: max-age=1800\r\nlocation:   http://192.168.1.171:49152/description.xml  \r\nST: urn:schemas-upnp-org:device:MediaRenderer:1\r\n\r\n'
    r, s, ok = c.out('cx_ssdp_location', resp, 'OUT', 'SIZE', size=200)
    expect(r == 1 and s == LOC and ok, f'SSDP 200 reply: LOCATION trimmed, header name case-insensitive ({r} {s!r})')
    r, s, ok = c.out('cx_ssdp_location', 'NOTIFY * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nLOCATION: http://10.0.0.2:80/d.xml\r\n\r\n', 'OUT', 'SIZE', size=200)
    expect(r == 1 and s == 'http://10.0.0.2:80/d.xml', 'SSDP NOTIFY with LOCATION')
    r, s, ok = c.out('cx_ssdp_location', 'HTTP/1.1 404 Not Found\r\nLOCATION: http://x/\r\n\r\n', 'OUT', 'SIZE', size=200)
    expect(r == 0, 'SSDP: a non-200 reply is none')
    r, s, ok = c.out('cx_ssdp_location', 'HTTP/1.1 200 OK\r\nST: x\r\n\r\n', 'OUT', 'SIZE', size=200)
    expect(r == 0, 'SSDP: no LOCATION is none')
    r, s, ok = c.out('cx_ssdp_location', resp, 'OUT', 10, size=200)
    expect(r == 0 and ok, 'SSDP: a LOCATION that does not fit is none')

    # description
    d = m.alloc(600); m.u.mem_write(d, b'\xAA' * 600)
    xml, loc = m.cstr(DESC), m.cstr(LOC)
    r = c.sgn(m.call(PSYMS['cx_desc_parse'], a0=xml, a1=loc, a2=d, count=1 << 24))
    name, ctl, lc = (c.rd(d + o) for o in (0, 64, 224))
    expect(r == 1 and name == 'Living & Room "WiiM"', f'description: friendlyName unescaped ({r} {name!r})')
    expect(ctl == CTRL, f'description: relative controlURL is made absolute from LOCATION ({ctl!r})')
    expect(lc == LOC, f'description: the LOCATION is kept ({lc!r})')
    vc = c.rd(d + 384)
    expect(vc == RCTRL, f'description: the RenderingControl:1 controlURL made absolute as well ({vc!r})')

    def parse(x, l=LOC):
        d = m.alloc(600); m.u.mem_write(d, b'\xAA' * 600)
        r = c.sgn(m.call(PSYMS['cx_desc_parse'], a0=m.cstr(x), a1=m.cstr(l), a2=d, count=1 << 24))
        parse.volume = c.rd(d + 384)
        return r, c.rd(d + 64)
    svc = lambda u: ('<root><device><friendlyName>X</friendlyName><serviceList><service><serviceType>urn:schemas-upnp-org:service:AVTransport:1</serviceType><controlURL>%s</controlURL></service></serviceList></device></root>' % u)
    expect(parse(svc('http://1.2.3.4:5/ctl')) == (1, 'http://1.2.3.4:5/ctl'), 'description: an absolute controlURL is kept')
    expect(parse(svc('ctl'))[1] == 'http://192.168.1.171:49152/ctl', 'description: a controlURL without / gets one')
    expect(parse.volume == '', f'description: no RenderingControl service: no volume URL ({parse.volume!r})')
    r, u = parse('<root><URLBase>http://9.9.9.9:8080/</URLBase>' + svc('/c')[6:])
    expect(u == 'http://9.9.9.9:8080/c', f'description: URLBase wins over LOCATION ({u!r})')
    expect(parse('<root><device><friendlyName>X</friendlyName></device></root>')[0] == 0, 'description: no AVTransport service is not found')
    expect(parse('<root><device><serviceList><service><serviceType>urn:schemas-upnp-org:service:AVTransport:1</serviceType><controlURL>/c</controlURL></service></serviceList></device></root>')[0] == 0, 'description: no friendlyName is not found')
    r, u = parse('<root><device><friendlyName>X</friendlyName><serviceList><service><serviceType>urn:schemas-upnp-org:service:RenderingControl:1</serviceType><controlURL>/rc</controlURL></service></serviceList></device></root>')
    expect(r == 0, 'description: a controlURL of another service is not taken')

    # escape / unescape
    r, s, ok = c.out('cx_escape', 'a&b<c>d"e\'f ünï 日本', 'OUT', 'SIZE', size=200)
    expect(s == 'a&amp;b&lt;c&gt;d&quot;e&apos;f ünï 日本' and r == len(s.encode()) and ok, f'escape: the five characters, UTF-8 untouched ({s!r} {r})')
    r, s, ok = c.out('cx_escape', 'a&b&c', 'OUT', 8, size=200)
    expect(r == -1 and ok, 'escape: overflow is -1 inside the size')
    r, s, ok = c.out('cx_escape', 'abc', 'OUT', 4, size=200)
    expect(r == 3 and s == 'abc', 'escape: an exact fit works')

    def unesc(t):
        a = m.cstr(t); n = c.sgn(m.call(PSYMS['cx_unescape'], a0=a, count=1 << 24)); return c.rd(a), n
    expect(unesc('&amp;&lt;&gt;&quot;&apos;')[0] == '&<>"\'', 'unescape: the five entities')
    expect(unesc('A&#66;&#x43;&#233;&#26085;')[0] == 'ABCé日', 'unescape: numeric references to UTF-8')
    expect(unesc('&bogus; &amp')[0] == '&bogus; &amp', 'unescape: unknown or unterminated entities stay')
    expect(unesc('&amp;lt;')[0] == '&lt;', 'unescape: one level only')

    # DIDL
    r, s, ok = c.out('cx_didl', 'OUT', 'SIZE', 'T & <U>', 'A "x"', 'B', 'http://1.2.3.4:8090/m1/ab12cd34/1.flac', 'audio/flac', size=2000)
    want = DIDL % ('T &amp; &lt;U&gt;', '<upnp:artist>A &quot;x&quot;</upnp:artist>', '<upnp:album>B</upnp:album>', 'audio/flac', 'http://1.2.3.4:8090/m1/ab12cd34/1.flac')
    expect(s == want and r == len(want), f'didl: exact text ({s!r})')
    r, s, ok = c.out('cx_didl', 'OUT', 'SIZE', 'T', '', '', 'http://u', 'audio/mpeg', size=2000)
    expect(s == DIDL % ('T', '', '', 'audio/mpeg', 'http://u'), 'didl: empty artist and album are omitted')
    r, s, ok = c.out('cx_didl', 'OUT', 100, 'T', 'A', 'B', 'http://u', 'audio/mpeg', size=2000)
    expect(r == -1 and ok, 'didl: overflow is -1')

    # SOAP
    r, s, ok = c.out('cx_soap', 'OUT', 'SIZE', 0, 'Play', '<Speed>1</Speed>', size=1000)
    want = ('<?xml version="1.0" encoding="utf-8"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
            '<s:Body><u:Play xmlns:u="urn:schemas-upnp-org:service:AVTransport:1"><InstanceID>0</InstanceID><Speed>1</Speed></u:Play></s:Body></s:Envelope>')
    expect(s == want and r == len(want), 'soap: exact envelope')
    r, s, ok = c.out('cx_soap', 'OUT', 'SIZE', 1, 'SetVolume', '<Channel>Master</Channel><DesiredVolume>7</DesiredVolume>', size=1000)
    want = ('<?xml version="1.0" encoding="utf-8"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
            '<s:Body><u:SetVolume xmlns:u="urn:schemas-upnp-org:service:RenderingControl:1"><InstanceID>0</InstanceID><Channel>Master</Channel><DesiredVolume>7</DesiredVolume></u:SetVolume></s:Body></s:Envelope>')
    expect(s == want and r == len(want), f'soap: a RenderingControl:1 envelope ({s!r})')
    r, s, ok = c.out('cx_soap', 'OUT', 50, 0, 'Play', '', size=1000)
    expect(r == -1 and ok, 'soap: overflow is -1')

    # values
    pos = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body><u:GetPositionInfoResponse xmlns:u="urn:schemas-upnp-org:service:AVTransport:1">'
           '<Track>1</Track><TrackDuration>0:03:07</TrackDuration><TrackURI>http://1.2.3.4:8090/m1/ab/1.mp3?a=1&amp;b=2</TrackURI><RelTime>0:01:02</RelTime></u:GetPositionInfoResponse></s:Body></s:Envelope>')
    for tag, want in (('RelTime', '0:01:02'), ('TrackDuration', '0:03:07'), ('TrackURI', 'http://1.2.3.4:8090/m1/ab/1.mp3?a=1&b=2'), ('Track', '1')):
        r, s, ok = c.out('cx_value', pos, tag, 'OUT', 'SIZE', size=200)
        expect(r == 1 and s == want, f'value {tag}: {s!r}')
    r, s, ok = c.out('cx_value', pos, 'CurrentTransportState', 'OUT', 'SIZE', size=200)
    expect(r == 0, 'value: missing tag is 0')
    r, s, ok = c.out('cx_value', '<a:State>PLAYING</a:State>', 'State', 'OUT', 'SIZE', size=200)
    expect(r == 1 and s == 'PLAYING', 'value: any namespace prefix')
    r, s, ok = c.out('cx_value', '<TrackURI>' + 'x' * 50 + '</TrackURI>', 'TrackURI', 'OUT', 10, size=200)
    expect(r == 0 and ok, 'value: a value that does not fit is 0 inside the size')
    r, s, ok = c.out('cx_value', '<Track>1</Track>', 'Trac', 'OUT', 'SIZE', size=200)
    expect(r == 0, 'value: a tag must match whole')

    # H:MM:SS
    def hms(t): return c.sgn(c.fn('cx_hms', m.cstr(t)))
    expect(hms('0:03:07') == 187 and hms('1:00:00') == 3600 and hms('00:01:02.500') == 62 and hms('0:00:00') == 0, 'hms: values')
    expect(hms('NOT_IMPLEMENTED') == -1 and hms('') == -1 and hms('1:2') == -1 and hms('a:bb:cc') == -1 and hms('0:61:00') == -1, 'hms: invalid is -1')
    b = m.alloc(16)
    for sec, want in ((187, '0:03:07'), (0, '0:00:00'), (3661, '1:01:01'), (36000, '10:00:00')):
        c.fn('cx_fmt_hms', sec, b); expect(m.read_cstr(b) == want, f'fmt_hms {sec}: {m.read_cstr(b)!r}')

    # Range
    def rng(v, size):
        o = m.alloc(16)   # o32: the 64-bit size sits in a2:a3 (a1 is skipped for the alignment), from and to are the first two stack words
        m.setword(STACK + 16, o); m.setword(STACK + 20, o + 8)
        r = c.sgn(m.call(PSYMS['cx_range'], a0=m.cstr(v) if v is not None else 0, a2=size & 0xffffffff, a3=size >> 32, count=1 << 24))
        return r, struct.unpack('<q', bytes(m.u.mem_read(o, 8)))[0], struct.unpack('<q', bytes(m.u.mem_read(o + 8, 8)))[0]
    expect(rng(None, 1000)[0] == 0 and rng('', 1000)[0] == 0, 'range: none is 0')
    expect(rng('bytes=0-', 1000) == (1, 0, 999), 'range: bytes=0-')
    expect(rng('bytes=100-', 1000) == (1, 100, 999), 'range: bytes=N-')
    expect(rng('bytes=100-199', 1000) == (1, 100, 199), 'range: bytes=N-M')
    expect(rng('bytes=900-5000', 1000) == (1, 900, 999), 'range: M clamped')
    expect(rng('bytes=-500', 1000) == (1, 500, 999), 'range: bytes=-N')
    expect(rng('bytes=-5000', 1000) == (1, 0, 999), 'range: a suffix longer than the file is the whole file')
    expect(rng('bytes=1000-', 1000)[0] == -1 and rng('bytes=2000-3000', 1000)[0] == -1, 'range: beyond the end is -1 (416)')
    expect(rng('bytes=-0', 1000)[0] == -1, 'range: empty suffix is -1')
    expect(rng('bytes=0-9,20-29', 1000) == (1, 0, 9), 'range: multi-range takes the first')
    expect(rng('BYTES=5-6', 1000) == (1, 5, 6), 'range: unit case-insensitive')
    expect(rng('bytes=5-2', 1000)[0] == 0 and rng('items=1-2', 1000)[0] == 0 and rng('bytes=x-', 1000)[0] == 0, 'range: malformed is ignored (0)')
    big = 5 << 30
    expect(rng('bytes=4294967296-', big) == (1, 1 << 32, big - 1), 'range: 64-bit offsets')

    # MIME
    def mime(p):
        r = c.fn('cx_mime', m.cstr(p)); return m.read_cstr(r) if r else None
    for p, want in (('/mnt/a/x.mp3', 'audio/mpeg'), ('/mnt/a/X.FLAC', 'audio/flac'), ('a.m4a', 'audio/mp4'), ('a.aac', 'audio/aac'), ('a.wav', 'audio/wav'), ('a.aif', 'audio/aiff'),
                    ('a.AIFF', 'audio/aiff'), ('a.ogg', 'audio/ogg'), ('a.opus', 'audio/ogg'), ('/mnt/a/x.dsf', None), ('x.dff', None), ('x.ape', None), ('x.wma', None), ('/mnt.mp3/x', None), ('noext', None), ('.mp3x', None)):
        expect(mime(p) == want, f'mime {p}: {mime(p)!r}')
