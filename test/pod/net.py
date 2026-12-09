"""One HTTP request (patch/net.c, docs/modules/network.md): a POST body (net_req_t post / post_len) becomes CURLOPT_POSTFIELDS and CURLOPT_POSTFIELDSIZE; a request without one sets neither.

net_perform runs in Unicorn against a scripted libcurl (harness Machine.curl_perform); the request record is laid out as patch/net.h declares it (o32: 4-byte pointers, longs and
ints, the 64-bit length 8-aligned)."""
from harness import *   # noqa: F401,F403  (test/patch.py initialises the harness before loading a module)

POSTFIELDS, POSTFIELDSIZE = 10015, 60
REQ = 120   # bytes for the record (it is smaller)
URL, FLAGS, POST, POST_LEN = 0, 80, 84, 88   # offsets in net_req_t


def request(m, url, post=None):
    r = m.alloc(REQ); m.u.mem_write(r, bytes(REQ))
    m.setword(r + URL, m.cstr(url))
    if post is not None: m.setword(r + POST, m.cstr(post.decode())); m.setword(r + POST_LEN, len(post))
    seen = {}
    m.curl_site = lambda u, o: (seen.update(o), {'code': 200, 'body': b''})[1]
    m.call(PSYMS['net_perform'], a0=r, count=200000)
    return seen


def run(ctx):
    expect = ctx.expect
    m = Machine()
    o = request(m, 'http://192.168.1.171:49152/upnp/control/rendertransport1', b'<x/>')
    expect(POSTFIELDS in o and o['post'] == b'<x/>' and o.get(POSTFIELDSIZE) == 4, f'a post body is the POST fields and their size ({o.get(POSTFIELDSIZE)})')
    o = request(m, 'http://example.com/feed')
    expect(POSTFIELDS not in o and POSTFIELDSIZE not in o, 'a request without a body sets no POST fields')
