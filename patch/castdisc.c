/* Play On's discovery (declared in patch/cast.h): the renderers on the network, by SSDP and their device descriptions.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * The thread is page-owned: cd_start (UI thread, the Play On page searching) calls net_init and starts it; cd_cancel (the page closing) bumps the generation, and the thread, which carries
 * the generation it was started with, sees the change before every select (at most 1 s), before every description and in the transfer callback, then ends. It sends the M-SEARCH twice to
 * 239.255.255.250:1900 from a UDP socket (multicast TTL 2, 5 s socket time-outs), reads replies for 3 s on CLOCK_MONOTONIC, keeps up to CD_LOCS unique LOCATIONs, closes the socket, then
 * fetches each description (connect 2 s, total 4 s, at most CD_BODY bytes: a longer one is cut and still parsed) and keeps the AVTransport renderers, one per control URL, at most CD_MAX.
 *
 * Results: the table is written by the thread only while the state is 1; it then sets 2 after a barrier, and the UI reads only in state 2. A cancelled thread sets 0 as it ends, so
 * cd_start refuses (0) until then and two threads never share the table. All state is in .scratch; the body buffer is the thread's alone.
 */
#include "offsets.inc"
#include "stock.h"
#include "cast.h"
#include "net.h"

#define CD_AF_INET 2
#define CD_SOCK_DGRAM 1 /* MIPS */
#define CD_SOL_SOCKET 0xffff
#define CD_SO_SNDTIMEO 0x1005
#define CD_SO_RCVTIMEO 0x1006
#define CD_IPPROTO_IP 0
#define CD_IP_MULTICAST_TTL 33
#define CD_WINDOW_S 3
#define CD_LOCS 16
#define CD_BODY 32768
#define CD_DGRAM 1536

struct cd_sin {
    unsigned short family;
    unsigned char port[2], addr[4], zero[8];
};

#define CD_STATE __attribute__((section(".scratch")))

static volatile unsigned cd_gen
    CD_STATE; /* bumped by cd_start and cd_cancel; the thread runs while it is the one it was started with */
static volatile int cd_st CD_STATE; /* 0 idle, 1 searching, 2 done */
static int cd_n CD_STATE;
static struct cast_dev cd_res[CD_MAX] CD_STATE;
static char cd_loc[CD_LOCS][sizeof cd_res[0].loc] CD_STATE;
static char cd_body[CD_BODY] CD_STATE;
static unsigned cd_len CD_STATE;

static const char cd_msearch[] =
    "M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: 2\r\n"
    "ST: urn:schemas-upnp-org:device:MediaRenderer:1\r\n\r\n";

static int cd_alive(unsigned gen) { return cd_gen == gen; }

static int cd_same(const char *a, const char *b) {
    while (*a && *a == *b) a++, b++;
    return *a == *b;
}

/* CLOCK_MONOTONIC in milliseconds (it wraps; only differences are used) into ms: 1, or 0 when the clock fails. */
static int cd_ms(unsigned *ms) {
    struct {
        int sec, nsec;
    } ts = {0, 0};
    if (clock_gettime(1, &ts)) return 0;
    *ms = (unsigned)ts.sec * 1000u + (unsigned)ts.nsec / 1000000u;
    return 1;
}

/* ---- the M-SEARCH and the replies: the number of unique LOCATIONs in cd_loc */
static int cd_listen(unsigned gen) {
    struct cd_sin a;
    char buf[CD_DGRAM], loc[sizeof cd_loc[0]];
    unsigned set[32];
    int fd, ttl = 2, to[2] = {5, 0}, tv[2], nloc = 0, i, r, polls, left, clock;
    unsigned start = 0, now = 0;
    if (!cd_alive(gen)) return 0;
    fd = socket(CD_AF_INET, CD_SOCK_DGRAM, 0);
    if (fd < 0) return 0;
    if (fd >= 1024) {
        close(fd);
        return 0;
    }
    setsockopt(fd, CD_IPPROTO_IP, CD_IP_MULTICAST_TTL, &ttl, sizeof ttl);
    setsockopt(fd, CD_SOL_SOCKET, CD_SO_SNDTIMEO, to, sizeof to);
    setsockopt(fd, CD_SOL_SOCKET, CD_SO_RCVTIMEO, to, sizeof to);
    memset(&a, 0, sizeof a);
    a.family = CD_AF_INET;
    a.port[0] = 1900 >> 8, a.port[1] = 1900 & 0xff;
    a.addr[0] = 239, a.addr[1] = 255, a.addr[2] = 255, a.addr[3] = 250;
    for (i = 0; i < 2; i++) sendto(fd, cd_msearch, sizeof cd_msearch - 1, 0, &a, sizeof a);
    clock = cd_ms(&start);
    /* the window: 3 s on the clock; without a clock, three 1 s waits. At most 256 looks either way (a flood of replies cannot hold the thread). */
    for (polls = 0, left = CD_WINDOW_S * 1000; polls < 256 && left > 0 && cd_alive(gen); polls++) {
        memset(set, 0, sizeof set);
        set[fd >> 5] |= 1u << (fd & 31);
        tv[0] = left >= 1000 ? 1 : 0, tv[1] = left >= 1000 ? 0 : left * 1000;
        r = select(fd + 1, set, 0, 0, tv);
        if (r < 0) break;
        if (r > 0) {
            r = recvfrom(fd, buf, sizeof buf - 1, 0, 0, 0);
            if (r > 0) {
                buf[r] = 0;
                if (nloc < CD_LOCS && cx_ssdp_location(buf, loc, sizeof loc)) {
                    for (i = 0; i < nloc && !cd_same(cd_loc[i], loc); i++);
                    if (i == nloc) memcpy(cd_loc[nloc++], loc, sizeof loc);
                }
            }
        }
        if (clock && cd_ms(&now))
            left = CD_WINDOW_S * 1000 - (int)(now - start);
        else
            clock = 0, left -= r > 0 ? 0 : 1000;
    }
    close(fd);
    return nloc;
}

/* ---- the descriptions */
static unsigned cd_write(char *data, unsigned size, unsigned nmemb, void *user) {
    unsigned n = size * nmemb, room = CD_BODY - 1 - cd_len;
    if (!room) return 0; /* full: the transfer ends here, what came is parsed */
    memcpy(cd_body + cd_len, data, n < room ? n : room);
    cd_len += n < room ? n : room;
    return n <= room ? n : 0;
}

static int cd_xfer(void *user, long long dltotal, long long dlnow, long long ultotal, long long ulnow) {
    return !cd_alive((unsigned)(unsigned long)user);
}

static void cd_describe(const char *loc, unsigned gen) {
    net_req_t q;
    struct cast_dev d;
    int i;
    memset(&q, 0, sizeof q);
    q.url = loc;
    q.write = cd_write;
    q.xfer = cd_xfer;
    q.xdata = (void *)(unsigned long)gen;
    q.connect_s = 2, q.total_s = 4;
    q.flags = NET_FAIL;
    cd_len = 0;
    net_perform(&q);
    cd_body[cd_len] = 0;
    if (!cd_len || q.http >= 400 || !cd_alive(gen)) return;
    memset(&d, 0, sizeof d);
    if (!cx_desc_parse(cd_body, loc, &d)) return;
    for (i = 0; i < cd_n; i++)
        if (cd_same(cd_res[i].control, d.control)) return;
    memcpy(&cd_res[cd_n++], &d, sizeof d);
}

static void cd_run(unsigned gen) {
    int nloc = cd_listen(gen), i;
    for (i = 0; i < nloc && cd_n < CD_MAX && cd_alive(gen); i++) cd_describe(cd_loc[i], gen);
    __sync_synchronize();
    cd_st = cd_alive(gen) ? 2 : 0;
}

static void *cd_main(void *arg) {
    cd_run((unsigned)(unsigned long)arg);
    return (void *)0;
}

void cd_search(void) {
    cd_n = 0;
    cd_st = 1;
    cd_run(cd_gen);
}

int cd_start(void) {
    unsigned long th = 0;
    unsigned gen;
    if (cd_st == 1) return 0;
    net_init();
    cd_n = 0;
    cd_st = 1;
    gen = ++cd_gen;
    if (pthread_create(&th, (const void *)0, cd_main, (void *)(unsigned long)gen)) {
        ++cd_gen;
        cd_st = 0;
        return 0;
    }
    pthread_detach(th);
    return 1;
}

void cd_cancel(void) {
    ++cd_gen;
    if (cd_st == 2) cd_st = 0;
}

int cd_state(void) { return cd_st; }

int cd_count(void) { return cd_st == 2 ? cd_n : 0; }

int cd_get(int i, struct cast_dev *out) {
    if (cd_st != 2 || i < 0 || i >= cd_n) return 0;
    memcpy(out, &cd_res[i], sizeof *out);
    return 1;
}
