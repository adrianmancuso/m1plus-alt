/* Play On's pure string helpers (declared in patch/cast.h).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE). No libc, no allocation: every read stops at the NUL, every write at its size.
 */
#include "offsets.inc"
#include "cast.h"

#define CX_AVT "urn:schemas-upnp-org:service:AVTransport:1"

typedef struct {
    char *o;
    unsigned size, n;
    int ovf;
} cx_buf_t;

static void cx_put(cx_buf_t *b, char c) {
    if (b->n + 1 < b->size)
        b->o[b->n] = c;
    else
        b->ovf = 1;
    ++b->n;
}

static void cx_cat(cx_buf_t *b, const char *s) {
    while (*s) cx_put(b, *s++);
}

/* s escaped (what cx_escape does) */
static void cx_cat_esc(cx_buf_t *b, const char *s) {
    for (; *s; ++s) {
        const char *r = 0;
        switch (*s) {
        case '&':
            r = "&amp;";
            break;
        case '<':
            r = "&lt;";
            break;
        case '>':
            r = "&gt;";
            break;
        case '"':
            r = "&quot;";
            break;
        case '\'':
            r = "&apos;";
            break;
        }
        if (r)
            cx_cat(b, r);
        else
            cx_put(b, *s);
    }
}

/* NUL-terminate; the length, or -1 when something did not fit (the buffer is then "" if it has a byte) */
static int cx_end(cx_buf_t *b) {
    if (b->size) b->o[b->ovf ? 0 : b->n] = 0;
    return b->ovf ? -1 : (int)b->n;
}

static unsigned cx_len(const char *s) {
    const char *p = s;
    while (*p) ++p;
    return (unsigned)(p - s);
}

static int cx_lower(int c) { return c >= 'A' && c <= 'Z' ? c + 32 : c; }

/* 1 when s starts with p, ignoring case */
static int cx_starts_i(const char *s, const char *p) {
    for (; *p; ++s, ++p)
        if (cx_lower((unsigned char)*s) != cx_lower((unsigned char)*p)) return 0;
    return 1;
}

static int cx_starts(const char *s, const char *p) {
    for (; *p; ++s, ++p)
        if (*s != *p) return 0;
    return 1;
}

static const char *cx_find(const char *s, const char *p) {
    for (; *s; ++s)
        if (cx_starts(s, p)) return s;
    return 0;
}

static int cx_space(int c) { return c == ' ' || c == '\t' || c == '\r' || c == '\n'; }

/* ---- SSDP ---- */

int cx_ssdp_location(const char *resp, char *out, unsigned size) {
    const char *p = resp;
    unsigned n = 0;
    if (!size) return 0;
    out[0] = 0;
    if (!(cx_starts_i(p, "NOTIFY ") || (cx_starts_i(p, "HTTP/1.") && p[8] == ' ' && cx_starts(p + 9, "200")))) return 0;
    for (;;) {
        while (*p && *p != '\n') ++p; /* the next line */
        if (!*p) return 0;
        ++p;
        if (!cx_starts_i(p, "location:")) continue;
        p += 9;
        while (*p == ' ' || *p == '\t') ++p;
        for (; *p && *p != '\r' && *p != '\n'; ++p) {
            if (n + 1 >= size) return out[0] = 0;
            out[n++] = *p;
        }
        while (n && (out[n - 1] == ' ' || out[n - 1] == '\t')) --n;
        out[n] = 0;
        return n ? 1 : 0;
    }
}

/* ---- XML text ---- */

int cx_escape(const char *in, char *out, unsigned size) {
    cx_buf_t b = {out, size, 0, 0};
    cx_cat_esc(&b, in);
    return cx_end(&b);
}

static int cx_utf8(char *o, unsigned cp) {
    if (cp < 0x80) {
        o[0] = (char)cp;
        return 1;
    }
    if (cp < 0x800) {
        o[0] = (char)(0xc0 | cp >> 6);
        o[1] = (char)(0x80 | (cp & 63));
        return 2;
    }
    if (cp < 0x10000) {
        o[0] = (char)(0xe0 | cp >> 12);
        o[1] = (char)(0x80 | (cp >> 6 & 63));
        o[2] = (char)(0x80 | (cp & 63));
        return 3;
    }
    o[0] = (char)(0xf0 | cp >> 18);
    o[1] = (char)(0x80 | (cp >> 12 & 63));
    o[2] = (char)(0x80 | (cp >> 6 & 63));
    o[3] = (char)(0x80 | (cp & 63));
    return 4;
}

static int cx_hexd(int c) {
    return c >= '0' && c <= '9'   ? c - '0'
           : c >= 'a' && c <= 'f' ? c - 'a' + 10
           : c >= 'A' && c <= 'F' ? c - 'A' + 10
                                  : -1;
}

/* The entity at s (starting with '&'): its code point and length, 0 when it is none. */
static unsigned cx_entity(const char *s, unsigned *len) {
    static const struct {
        const char *n;
        char c;
    } t[] = {{"&amp;", '&'}, {"&lt;", '<'}, {"&gt;", '>'}, {"&quot;", '"'}, {"&apos;", '\''}};
    unsigned i, v = 0, k;
    int hex = 0;
    for (i = 0; i < 5; ++i)
        if (cx_starts(s, t[i].n)) {
            *len = cx_len(t[i].n);
            return (unsigned char)t[i].c;
        }
    if (s[1] != '#') return 0;
    k = 2;
    if (s[k] == 'x' || s[k] == 'X') hex = 1, ++k;
    for (i = k; s[i] && s[i] != ';'; ++i) {
        int d = hex ? cx_hexd(s[i]) : (s[i] >= '0' && s[i] <= '9' ? s[i] - '0' : -1);
        if (d < 0 || i - k > 7) return 0;
        v = v * (hex ? 16 : 10) + (unsigned)d;
    }
    if (s[i] != ';' || i == k || !v || v > 0x10ffff) return 0;
    *len = i + 1;
    return v;
}

int cx_unescape(char *s) {
    char *w = s, *r = s;
    while (*r) {
        unsigned len, cp = *r == '&' ? cx_entity(r, &len) : 0;
        if (cp) {
            w += cx_utf8(w, cp);
            r += len;
        } else
            *w++ = *r++;
    }
    *w = 0;
    return (int)(w - s);
}

/* The text of the first element of that name (any prefix) in xml: its start and length; 0 when absent. */
static const char *cx_elem(const char *xml, const char *tag, unsigned *len) {
    unsigned tl = cx_len(tag);
    const char *p = xml;
    while ((p = cx_find(p, "<"))) {
        const char *q = ++p, *e;
        if (*q == '/' || *q == '?' || *q == '!') continue;
        for (e = q; *e && *e != '>' && *e != ' ' && *e != '/' && *e != '\t' && *e != '\r' && *e != '\n'; ++e)
            if (*e == ':') q = e + 1; /* a namespace prefix */
        if (!cx_starts(q, tag) || q + tl != e) continue;
        while (*e && *e != '>') ++e;
        if (!*e) return 0;
        if (e[-1] == '/') {
            *len = 0;
            return e;
        } /* <tag/> */
        ++e;
        {
            const char *c = cx_find(e, "</");
            if (!c) return 0;
            *len = (unsigned)(c - e);
            return e;
        }
    }
    return 0;
}

int cx_value(const char *xml, const char *tag, char *out, unsigned size) {
    unsigned len, i;
    const char *t;
    if (!size) return 0;
    out[0] = 0;
    t = cx_elem(xml, tag, &len);
    if (!t || len + 1 > size) return 0;
    for (i = 0; i < len; ++i) out[i] = t[i];
    out[len] = 0;
    cx_unescape(out);
    return 1;
}

/* ---- description ---- */

/* The scheme://host:port of url into o (the whole url when it has no path); returns the length. */
static unsigned cx_origin(const char *url, char *o, unsigned size) {
    unsigned i = 0, slashes = 0;
    for (; url[i] && size && i + 1 < size; ++i) {
        if (url[i] == '/' && ++slashes == 3) break;
        o[i] = url[i];
    }
    if (size) o[i] = 0;
    return i;
}

int cx_desc_parse(const char *xml, const char *loc, struct cast_dev *d) {
    char base[160], ctl[160];
    const char *p = xml, *svc, *end, *t;
    unsigned len, i;
    cx_buf_t b;
    d->name[0] = d->control[0] = d->loc[0] = 0;
    t = cx_elem(xml, "friendlyName", &len);
    if (!t || !len || len + 1 > sizeof d->name) return 0;
    for (i = 0; i < len; ++i) d->name[i] = t[i];
    d->name[len] = 0;
    cx_unescape(d->name);
    ctl[0] = 0;
    while ((svc = cx_find(p, "<service>"))) { /* the service block whose type is AVTransport:1 */
        end = cx_find(svc, "</service>");
        if (!end) break;
        p = end;
        {
            char blk[1024], type[96];
            unsigned bl = (unsigned)(end - svc);
            if (bl >= sizeof blk) continue;
            for (i = 0; i < bl; ++i) blk[i] = svc[i];
            blk[bl] = 0;
            if (cx_value(blk, "serviceType", type, sizeof type) && cx_starts(type, CX_AVT) &&
                !type[sizeof CX_AVT - 1] && cx_value(blk, "controlURL", ctl, sizeof ctl))
                break;
            ctl[0] = 0;
        }
    }
    if (!ctl[0] || cx_len(loc) + 1 > sizeof d->loc) {
        d->name[0] = 0;
        return 0;
    }
    for (i = 0; (d->loc[i] = loc[i]); ++i) {
    }
    b.o = d->control, b.size = sizeof d->control, b.n = 0, b.ovf = 0;
    if (cx_starts_i(ctl, "http://") || cx_starts_i(ctl, "https://"))
        cx_cat(&b, ctl);
    else {
        char origin[160];
        const char *u = loc;
        if (cx_value(xml, "URLBase", base, sizeof base) && base[0]) u = base;
        cx_origin(u, origin, sizeof origin);
        cx_cat(&b, origin);
        if (ctl[0] != '/') cx_put(&b, '/');
        cx_cat(&b, ctl);
    }
    if (cx_end(&b) < 0) {
        d->name[0] = d->control[0] = 0;
        return 0;
    }
    return 1;
}

/* ---- DIDL-Lite and SOAP ---- */

int cx_didl(char *out, unsigned size, const char *title, const char *artist, const char *album, const char *url,
            const char *mime) {
    cx_buf_t b = {out, size, 0, 0};
    cx_cat(&b, "<DIDL-Lite xmlns=\"urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/\" "
               "xmlns:dc=\"http://purl.org/dc/elements/1.1/\" xmlns:upnp=\"urn:schemas-upnp-org:metadata-1-0/upnp/\">"
               "<item id=\"1\" parentID=\"0\" restricted=\"1\"><dc:title>");
    cx_cat_esc(&b, title ? title : "");
    cx_cat(&b, "</dc:title>");
    if (artist && *artist) {
        cx_cat(&b, "<upnp:artist>");
        cx_cat_esc(&b, artist);
        cx_cat(&b, "</upnp:artist>");
    }
    if (album && *album) {
        cx_cat(&b, "<upnp:album>");
        cx_cat_esc(&b, album);
        cx_cat(&b, "</upnp:album>");
    }
    cx_cat(&b, "<upnp:class>object.item.audioItem.musicTrack</upnp:class><res protocolInfo=\"http-get:*:");
    cx_cat_esc(&b, mime);
    cx_cat(&b, ":*\">");
    cx_cat_esc(&b, url);
    cx_cat(&b, "</res></item></DIDL-Lite>");
    return cx_end(&b);
}

int cx_soap(char *out, unsigned size, const char *action, const char *args) {
    cx_buf_t b = {out, size, 0, 0};
    cx_cat(
        &b,
        "<?xml version=\"1.0\" encoding=\"utf-8\"?><s:Envelope xmlns:s=\"http://schemas.xmlsoap.org/soap/envelope/\" "
        "s:encodingStyle=\"http://schemas.xmlsoap.org/soap/encoding/\">"
        "<s:Body><u:");
    cx_cat(&b, action);
    cx_cat(&b, " xmlns:u=\"urn:schemas-upnp-org:service:AVTransport:1\"><InstanceID>0</InstanceID>");
    cx_cat(&b, args);
    cx_cat(&b, "</u:");
    cx_cat(&b, action);
    cx_cat(&b, "></s:Body></s:Envelope>");
    return cx_end(&b);
}

/* ---- times, ranges, types ---- */

static int cx_digit(int c) { return c >= '0' && c <= '9'; }

/* digits at *p into *v (at most 9); 1 when there was at least one */
static int cx_num(const char **p, int *v) {
    unsigned n = 0;
    *v = 0;
    while (cx_digit(**p)) {
        if (++n > 9) return 0;
        *v = *v * 10 + (**p - '0');
        ++*p;
    }
    return n > 0;
}

int cx_hms(const char *s) {
    int h, m, sec;
    if (!s || !cx_num(&s, &h) || *s++ != ':' || !cx_num(&s, &m) || *s++ != ':' || !cx_num(&s, &sec)) return -1;
    if (*s == '.') {
        ++s;
        while (cx_digit(*s)) ++s;
    }
    if (*s || m > 59 || sec > 59) return -1;
    return h * 3600 + m * 60 + sec;
}

void cx_fmt_hms(int sec, char out[16]) {
    char t[12];
    unsigned n = 0, i = 0, h, m, v;
    if (sec < 0) sec = 0;
    h = (unsigned)sec / 3600, m = (unsigned)sec / 60 % 60, v = (unsigned)sec % 60;
    if (h > 99999) h = 99999;
    do t[n++] = (char)('0' + h % 10), h /= 10;
    while (h);
    while (n) out[i++] = t[--n];
    out[i++] = ':', out[i++] = (char)('0' + m / 10), out[i++] = (char)('0' + m % 10);
    out[i++] = ':', out[i++] = (char)('0' + v / 10), out[i++] = (char)('0' + v % 10);
    out[i] = 0;
}

/* digits at *p into *v, saturating; 1 when there was at least one */
static int cx_num64(const char **p, long long *v) {
    int any = 0;
    *v = 0;
    while (cx_digit(**p)) {
        any = 1;
        if (*v < 0x0ccccccccccccccLL) *v = *v * 10 + (**p - '0');
        ++*p;
    }
    return any;
}

int cx_range(const char *value, long long size, long long *from, long long *to) {
    long long a = 0, z = 0;
    int ha, hz;
    const char *p = value;
    if (!p || !cx_starts_i(p, "bytes=")) return 0;
    p += 6;
    while (cx_space(*p)) ++p;
    ha = cx_num64(&p, &a);
    if (*p++ != '-') return 0;
    hz = cx_num64(&p, &z);
    while (cx_space(*p)) ++p;
    if (*p && *p != ',') return 0;
    if (!ha && !hz) return 0;
    if (!ha) { /* the last z bytes */
        if (z <= 0 || size <= 0) return -1;
        if (z > size) z = size;
        *from = size - z, *to = size - 1;
        return 1;
    }
    if (hz && z < a) return 0; /* not a range */
    if (a >= size) return -1;
    if (!hz || z >= size) z = size - 1;
    *from = a, *to = z;
    return 1;
}

const char *cx_mime(const char *path) {
    static const struct {
        const char *ext, *type;
    } t[] = {{"mp3", "audio/mpeg"},  {"flac", "audio/flac"}, {"m4a", "audio/mp4"},
             {"aac", "audio/aac"},   {"wav", "audio/wav"},   {"aif", "audio/aiff"},
             {"aiff", "audio/aiff"}, {"ogg", "audio/ogg"},   {"opus", "audio/ogg"}};
    const char *dot = 0, *p;
    unsigned i;
    for (p = path; *p; ++p) {
        if (*p == '/')
            dot = 0;
        else if (*p == '.')
            dot = p;
    }
    if (!dot) return 0;
    for (i = 0; i < sizeof t / sizeof t[0]; ++i) {
        const char *e = t[i].ext, *q = dot + 1;
        while (*e && cx_lower((unsigned char)*q) == *e) ++e, ++q;
        if (!*e && !*q) return t[i].type;
    }
    return 0;
}
