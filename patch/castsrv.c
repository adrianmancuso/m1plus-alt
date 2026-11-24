/* Play On's media server (declared in patch/cast.h): the renderer fetches the track being cast from the player over HTTP/1.1.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * It exists only while casting: cs_start (UI thread) binds the socket and starts the listener; cs_stop bumps the generation, and the listener and every connection thread, which carry the
 * generation they were started with, see the change at their next wait (a select of 1 s) or block (16 KB) and close their own descriptors. Every TCP send passes MSG_NOSIGNAL (a client
 * that goes away would otherwise raise SIGPIPE and kill demo); accepted sockets get 5 s send and receive time-outs.
 *
 * Connections: at most CS_CONNS live. The listener alone checks the count and adds one before it starts a thread; a connection thread takes its one off as it ends (both atomic), so the
 * count is exact and the limit is never passed.
 *
 * The ring: cs_publish (one writer) clears the slot's serial, writes the path, then the serial; a reader takes the serial, copies the path and checks the serial again (a seqlock with one
 * writer), so a path being replaced is never served as the old serial's.
 *
 * Files are opened read-only and sized with lseek (32-bit: a file over 2 GB is refused, 500). Paths never appear in URLs: /m1/<token>/<serial>.<ext>, the token new per session.
 */
#include "offsets.inc"
#include "stock.h"
#include "cast.h"

#define CS_AF_INET 2
#define CS_SOCK_STREAM 2 /* MIPS */
#define CS_SOL_SOCKET 0xffff
#define CS_SO_REUSEADDR 0x0004
#define CS_SO_SNDTIMEO 0x1005
#define CS_SO_RCVTIMEO 0x1006
#define CS_MSG_NOSIGNAL 0x4000
#define CS_PORT0 8090
#define CS_PORTS 6 /* 8090 .. 8095 */
#define CS_RING 4
#define CS_PATH 512
#define CS_REQ 2048
#define CS_BLOCK 16384
#define CS_CONNS 4
#define CS_WAITS 5 /* 1 s each: the 5 s a request may take */
#define CS_STALL 1800 /* 1 s each: how long a renderer may stop reading (paused) before its stream is closed */
#define CS_GEN_MASK 0xfffffu /* the generation rides in a thread argument above the fd's 12 bits */

struct cs_sin {
    unsigned short family;
    unsigned char port[2], addr[4], zero[8];
};

#define CS_STATE __attribute__((section(".scratch")))

static struct {
    volatile int serial;
    char path[CS_PATH];
} cs_ring[CS_RING] CS_STATE;

static volatile unsigned cs_gen
    CS_STATE; /* bumped by cs_start and cs_stop; a thread runs while it is the one it was started with */
static volatile int cs_live CS_STATE; /* connection threads started and not ended */
static int cs_serial_n CS_STATE, cs_portn CS_STATE;
static unsigned cs_seq CS_STATE;
static char cs_tok[9] CS_STATE;
static char cs_ip
    [32] CS_STATE; /* the player's address, read by cs_start on the UI thread: the worker calls no stock function */

static int cs_alive(unsigned gen) { return (cs_gen & CS_GEN_MASK) == gen; }

/* ---- a bounded text buffer */
typedef struct {
    char *o;
    unsigned size, n;
} cs_buf_t;

static void cs_put(cs_buf_t *b, char c) {
    if (b->n + 1 < b->size) b->o[b->n] = c;
    ++b->n;
}

static void cs_cat(cs_buf_t *b, const char *s) {
    while (*s) cs_put(b, *s++);
}

static void cs_num(cs_buf_t *b, unsigned v) {
    char d[12];
    int i = 0;
    do d[i++] = (char)('0' + v % 10), v /= 10;
    while (v);
    while (i) cs_put(b, d[--i]);
}

static int cs_end(cs_buf_t *b) {
    if (!b->size) return -1;
    if (b->n + 1 > b->size) {
        b->o[0] = 0;
        return -1;
    }
    b->o[b->n] = 0;
    return (int)b->n;
}

/* ---- the session */
static void cs_new_token(void) {
    struct {
        int sec, nsec;
    } ts = {0, 0};
    unsigned h = 0x9e3779b9u * ++cs_seq;
    int i;
    clock_gettime(1, &ts);
    h ^= (unsigned)time(0);
    h *= 0x85ebca6bu;
    h ^= (unsigned)getpid() << 16 ^ (unsigned)ts.nsec ^ (unsigned)ts.sec * 31u ^ (unsigned)(unsigned long)&ts;
    h ^= h >> 16, h *= 0x85ebca6bu, h ^= h >> 13, h *= 0xc2b2ae35u, h ^= h >> 16;
    for (i = 0; i < 8; i++) cs_tok[i] = "0123456789abcdef"[h >> (28 - 4 * i) & 15];
    cs_tok[8] = 0;
}

int cs_port(void) { return cs_portn; }

const char *cs_token(void) { return cs_tok; }

int cs_publish(const char *path) {
    unsigned n = 0;
    int s;
    while (path[n])
        if (++n >= CS_PATH) return -1;
    s = ++cs_serial_n;
    if (s <= 0) s = cs_serial_n = 1;
    cs_ring[s & (CS_RING - 1)].serial = 0;
    __sync_synchronize();
    memcpy(cs_ring[s & (CS_RING - 1)].path, path, n + 1);
    __sync_synchronize();
    cs_ring[s & (CS_RING - 1)].serial = s;
    return s;
}

/* The path of serial into out (CS_PATH bytes): 1, or 0 when it is not one of the ring's (or was replaced while it was copied). */
static int cs_lookup(int s, char *out) {
    int i = s & (CS_RING - 1);
    if (s <= 0 || cs_ring[i].serial != s) return 0;
    __sync_synchronize();
    memcpy(out, cs_ring[i].path, CS_PATH);
    out[CS_PATH - 1] = 0;
    __sync_synchronize();
    return cs_ring[i].serial == s;
}

int cs_url(int serial, const char *path, char *out, unsigned size) {
    const char *ext = 0, *p;
    cs_buf_t b = {out, size, 0};
    if (!size) return -1;
    out[0] = 0;
    for (p = path; *p; p++) {
        if (*p == '.')
            ext = p + 1;
        else if (*p == '/')
            ext = 0;
    }
    if (!cs_ip[0] || !ext || !*ext || !cs_portn) return -1;
    cs_cat(&b, "http://");
    cs_cat(&b, cs_ip);
    cs_put(&b, ':');
    cs_num(&b, (unsigned)cs_portn);
    cs_cat(&b, "/m1/");
    cs_cat(&b, cs_tok);
    cs_put(&b, '/');
    cs_num(&b, (unsigned)serial);
    cs_put(&b, '.');
    for (p = ext; *p; p++) cs_put(&b, *p >= 'A' && *p <= 'Z' ? (char)(*p + 32) : *p);
    return cs_end(&b);
}

/* ---- one connection */

/* Up to n selects of 1 s on fd (readable, or writable with wr), each after a look at the stop: 1 ready, 0 stopped, timed out or failed. */
static int cs_wait(int fd, int wr, unsigned gen, int n) {
    unsigned set[32];
    int tv[2], i, r;
    for (i = 0; i < n; i++) {
        if (!cs_alive(gen)) return 0;
        memset(set, 0, sizeof set);
        set[fd >> 5] |= 1u << (fd & 31);
        tv[0] = 1, tv[1] = 0;
        r = wr ? select(fd + 1, 0, set, 0, tv) : select(fd + 1, set, 0, 0, tv);
        if (r > 0) return 1;
        if (r < 0) return 0;
    }
    return 0;
}

/* All of n bytes, MSG_NOSIGNAL always: 1, or 0 when the client went away, stalled or the server stopped. */
static int cs_send(int fd, const char *p, unsigned n, unsigned gen) {
    while (n) {
        int r;
        if (!cs_wait(fd, 1, gen, CS_STALL)) return 0;
        r = send(fd, p, n, CS_MSG_NOSIGNAL);
        if (r <= 0) return 0;
        p += r, n -= (unsigned)r;
    }
    return 1;
}

/* A response's header block (no body: Content-Length 0 unless len says otherwise). */
static int cs_head(int fd, unsigned gen, int code, const char *mime, unsigned len, int from, int to, unsigned size) {
    char h[384];
    cs_buf_t b = {h, sizeof h, 0};
    cs_cat(&b, "HTTP/1.1 ");
    cs_cat(&b, code == 200   ? "200 OK"
               : code == 206 ? "206 Partial Content"
               : code == 400 ? "400 Bad Request"
               : code == 404 ? "404 Not Found"
               : code == 405 ? "405 Method Not Allowed"
               : code == 416 ? "416 Range Not Satisfiable"
                             : "500 Internal Server Error");
    cs_cat(&b, "\r\n");
    if (mime) {
        cs_cat(&b, "Content-Type: ");
        cs_cat(&b, mime);
        cs_cat(&b, "\r\n");
    }
    cs_cat(&b, "Content-Length: ");
    cs_num(&b, len);
    cs_cat(&b, "\r\n");
    if (code == 206 || code == 416) {
        cs_cat(&b, "Content-Range: bytes ");
        if (code == 206) {
            cs_num(&b, (unsigned)from);
            cs_put(&b, '-');
            cs_num(&b, (unsigned)to);
        } else
            cs_put(&b, '*');
        cs_put(&b, '/');
        cs_num(&b, size);
        cs_cat(&b, "\r\n");
    }
    if (code == 200 || code == 206 || code == 416) cs_cat(&b, "Accept-Ranges: bytes\r\n");
    if (code == 405) cs_cat(&b, "Allow: GET, HEAD\r\n");
    cs_cat(&b, "Connection: close\r\n\r\n");
    if (cs_end(&b) < 0) return 0;
    return cs_send(fd, h, b.n, gen);
}

static int cs_lower(int c) { return c >= 'A' && c <= 'Z' ? c + 32 : c; }

/* The Range header's value (name case-insensitive, value trimmed) into out, "" without one. q is the request after its first line. */
static void cs_range_hdr(const char *q, char *out, unsigned size) {
    out[0] = 0;
    while (*q && *q != '\r' && *q != '\n') {
        const char *n = "range:", *p = q;
        while (*n && cs_lower(*p) == *n) p++, n++;
        if (!*n) {
            unsigned i = 0;
            while (*p == ' ' || *p == '\t') p++;
            while (*p && *p != '\r' && *p != '\n' && i + 1 < size) out[i++] = *p++;
            while (i && (out[i - 1] == ' ' || out[i - 1] == '\t')) i--;
            out[i] = 0;
            return;
        }
        while (*q && *q != '\n') q++;
        if (*q) q++;
    }
}

/* The serial of target "/m1/<token>/<serial>.<ext>" followed by a space, else 0. */
static int cs_target(const char *t) {
    int i, s = 0, d = 0;
    if (t[0] != '/' || t[1] != 'm' || t[2] != '1' || t[3] != '/') return 0;
    t += 4;
    for (i = 0; i < 8; i++)
        if (t[i] != cs_tok[i]) return 0;
    if (!cs_tok[0] || t[8] != '/') return 0;
    for (t += 9; *t >= '0' && *t <= '9'; t++, d++) {
        if (d >= 9) return 0;
        s = s * 10 + (*t - '0');
    }
    if (!d || *t++ != '.') return 0;
    for (d = 0; (*t >= 'a' && *t <= 'z') || (*t >= 'A' && *t <= 'Z') || (*t >= '0' && *t <= '9'); t++) d++;
    return d && *t == ' ' ? s : 0;
}

static void cs_conn(int fd, unsigned gen) {
    char req[CS_REQ + 1], path[CS_PATH], rng[128], blk[CS_BLOCK];
    const char *mime, *t;
    long long from = 0, to = 0;
    int n = 0, r, ff, head, rr;
    long size;
    for (;;) {
        int i;
        if (n >= CS_REQ) {
            cs_head(fd, gen, 400, 0, 0, 0, 0, 0);
            goto out;
        }
        if (!cs_wait(fd, 0, gen, CS_WAITS)) goto out;
        r = recv(fd, req + n, (unsigned)(CS_REQ - n), 0);
        if (r <= 0) goto out;
        n += r;
        req[n] = 0;
        for (i = n - r - 3 < 0 ? 0 : n - r - 3; i + 3 < n; i++)
            if (req[i] == '\r' && req[i + 1] == '\n' && req[i + 2] == '\r' && req[i + 3] == '\n') break;
        if (i + 3 < n) break;
    }
    for (t = req; *t && *t != ' ' && *t != '\r' && *t != '\n'; t++);
    if (*t != ' ' || t == req) {
        cs_head(fd, gen, 400, 0, 0, 0, 0, 0);
        goto out;
    }
    head = t - req == 4 && req[0] == 'H' && req[1] == 'E' && req[2] == 'A' && req[3] == 'D';
    if (!head && !(t - req == 3 && req[0] == 'G' && req[1] == 'E' && req[2] == 'T')) {
        cs_head(fd, gen, 405, 0, 0, 0, 0, 0);
        goto out;
    }
    if (!cs_lookup(cs_target(t + 1), path) || (ff = open(path, 0, 0)) < 0) {
        cs_head(fd, gen, 404, 0, 0, 0, 0, 0);
        goto out;
    }
    size = lseek(ff, 0, 2);
    if (size < 0 || lseek(ff, 0, 0) != 0) {
        cs_head(fd, gen, 500, 0, 0, 0, 0, 0);
        close(ff);
        goto out;
    }
    while (*t && *t != '\n') t++;
    cs_range_hdr(*t ? t + 1 : t, rng, sizeof rng);
    mime = cx_mime(path);
    if (!mime) mime = "application/octet-stream";
    rr = cx_range(rng[0] ? rng : 0, size, &from, &to);
    if (rr < 0) {
        cs_head(fd, gen, 416, 0, 0, 0, 0, (unsigned)size);
        close(ff);
        goto out;
    }
    if (rr == 0) from = 0, to = size - 1;
    if (cs_head(fd, gen, rr ? 206 : 200, mime, (unsigned)(to - from + 1), (int)from, (int)to, (unsigned)size) &&
        !head && to >= from && (!from || lseek(ff, (long)from, 0) == (long)from)) {
        unsigned left = (unsigned)(to - from + 1);
        while (left && cs_alive(gen)) {
            int k = read(ff, blk, left > CS_BLOCK ? CS_BLOCK : left);
            if (k <= 0 || !cs_send(fd, blk, (unsigned)k, gen)) break;
            left -= (unsigned)k;
        }
    }
    close(ff);
out:
    close(fd);
}

void cs_serve(int fd) {
    if (fd < 0) return;
    if (fd >= 1024 || !cs_portn) {
        close(fd);
        return;
    }
    cs_conn(fd, cs_gen & CS_GEN_MASK);
}

/* ---- the threads */
static void *cs_conn_main(void *arg) {
    unsigned v = (unsigned)(unsigned long)arg;
    cs_conn((int)(v & 0xfff), v >> 12);
    __sync_fetch_and_sub(&cs_live, 1);
    return (void *)0;
}

static void *cs_listener(void *arg) {
    unsigned v = (unsigned)(unsigned long)arg, gen = v >> 12, set[32];
    int lfd = (int)(v & 0xfff), tv[2], to[2], r, c;
    unsigned long th;
    while (cs_alive(gen)) {
        memset(set, 0, sizeof set);
        set[lfd >> 5] |= 1u << (lfd & 31);
        tv[0] = 1, tv[1] = 0;
        r = select(lfd + 1, set, 0, 0, tv);
        if (r <= 0) {
            if (r < 0) usleep(100000);
            continue;
        }
        c = accept(lfd, 0, 0);
        if (c < 0) continue;
        if (c >= 1024 || cs_live >= CS_CONNS || !cs_alive(gen)) {
            close(c);
            continue;
        }
        to[0] = 5, to[1] = 0;
        setsockopt(c, CS_SOL_SOCKET, CS_SO_SNDTIMEO, to, sizeof to);
        setsockopt(c, CS_SOL_SOCKET, CS_SO_RCVTIMEO, to, sizeof to);
        __sync_fetch_and_add(&cs_live, 1);
        th = 0;
        if (pthread_create(&th, (const void *)0, cs_conn_main, (void *)(unsigned long)(gen << 12 | (unsigned)c))) {
            __sync_fetch_and_sub(&cs_live, 1);
            close(c);
            continue;
        }
        pthread_detach(th);
    }
    close(lfd);
    return (void *)0;
}

int cs_start(void) {
    struct cs_sin a;
    int fd, one = 1, p, i;
    unsigned gen;
    unsigned long th = 0;
    if (cs_portn) return cs_portn;
    fd = socket(CS_AF_INET, CS_SOCK_STREAM, 0);
    if (fd < 0) return -1;
    if (fd >= 1024) {
        close(fd);
        return -1;
    }
    setsockopt(fd, CS_SOL_SOCKET, CS_SO_REUSEADDR, &one, sizeof one);
    for (p = CS_PORT0; p < CS_PORT0 + CS_PORTS; p++) {
        memset(&a, 0, sizeof a);
        a.family = CS_AF_INET;
        a.port[0] = (unsigned char)(p >> 8), a.port[1] = (unsigned char)p;
        if (bind(fd, &a, sizeof a) == 0) break;
    }
    if (p == CS_PORT0 + CS_PORTS || listen(fd, CS_CONNS)) {
        close(fd);
        return -1;
    }
    cs_new_token();
    memset(cs_ip, 0, sizeof cs_ip);
    networkGetIPAddr(0, cs_ip);
    cs_ip[sizeof cs_ip - 1] = 0;
    for (i = 0; i < CS_RING; i++) cs_ring[i].serial = 0;
    gen = ++cs_gen & CS_GEN_MASK;
    if (pthread_create(&th, (const void *)0, cs_listener, (void *)(unsigned long)(gen << 12 | (unsigned)fd))) {
        ++cs_gen;
        close(fd);
        return -1;
    }
    pthread_detach(th);
    cs_portn = p;
    return p;
}

void cs_stop(void) {
    if (!cs_portn) return;
    ++cs_gen;
    cs_portn = 0;
}
