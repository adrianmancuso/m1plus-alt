/* groups.txt: the card's artist groups and aliases (patch/groups.h, docs/modules/artists.md "Sections").
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 *
 * The file is read with open/read/close into one heap block that the rules point into (the names as written, cut in place), held until the
 * file's size or mtime changes. Every name is keyed with m1_artist_key when it is read; the queries compare keys only.
 */
#include "offsets.inc"
#include "stock.h"
#include "common.h"
#include "groups.h"

#define GR_GROUP 1 /* "Group: member; member" */
#define GR_ALIAS 2 /* "Name = alias; alias" */

typedef struct {
    unsigned key; /* m1_artist_key of the rule's name */
    unsigned short kind, n;
    unsigned keys[GR_PER];
    const char *names[GR_PER];
} gr_rule;

static struct {
    int have; /* the rules are of the file with this size and mtime */
    unsigned size, mt, ns;
    char *text;
    gr_rule *r;
    int nr;
} gr __attribute__((section(".scratch")));

static void gr_drop(void) {
    free(gr.text);
    free(gr.r);
    memset(&gr, 0, sizeof gr);
}

static int gr_space(char c) { return c == ' ' || c == '\t'; }

/* [s, e) trimmed and cut in place (NUL at its end); NULL when nothing is left. */
static char *gr_trim(char *s, char *e) {
    while (s < e && gr_space(*s)) ++s;
    while (e > s && gr_space(e[-1])) --e;
    *e = 0;
    return e > s ? s : (char *)0;
}

/* One line (NUL-terminated, CRs gone) into a rule when it is one. */
static void gr_line(char *s) {
    char *e = s + strlen(s), *sep, *head, *p;
    gr_rule *r = gr.r + gr.nr;
    while (s < e && gr_space(*s)) ++s;
    if (s == e || *s == '#' || gr.nr >= GR_MAX_RULES) return;
    for (sep = s; *sep && *sep != ':' && *sep != '='; ++sep) {
    }
    if (!*sep) return; /* neither: not a rule */
    memset(r, 0, sizeof *r);
    r->kind = *sep == ':' ? GR_GROUP : GR_ALIAS;
    head = gr_trim(s, sep);
    if (!head || !(r->key = m1_artist_key(head))) return;
    for (p = sep + 1; p < e;) {
        char *q = p, *name;
        unsigned k, i;
        while (q < e && *q != ';') ++q;
        name = gr_trim(p, q);
        p = q + 1;
        if (!name || !(k = m1_artist_key(name)) || k == r->key || r->n >= GR_PER)
            continue; /* blank, itself, or past the cap */
        for (i = 0; i < r->n && r->keys[i] != k; ++i) {
        }
        if (i < r->n) continue; /* a repeat */
        r->keys[r->n] = k, r->names[r->n++] = name;
    }
    if (r->n) ++gr.nr;
}

int gr_load(void) {
    unsigned st[40], cap, lines = 1, i;
    int fd, got = 0, c;
    char *t;
    memset(st, 0, sizeof st);
    if (__xstat(3, GR_FILE, st) != 0) {
        gr_drop();
        return 0;
    }
    if (gr.have && gr.size == st[0x30 / 4] && gr.mt == st[0x40 / 4] && gr.ns == st[0x44 / 4]) return gr.nr;
    gr_drop();
    if (!st[0x30 / 4] || (fd = open(GR_FILE, O_RDONLY, 0)) < 0) {
        gr.have = !st[0x30 / 4], gr.size = 0, gr.mt = st[0x40 / 4],
        gr.ns = st[0x44 / 4]; /* empty: nothing to read until it changes */
        return 0;
    }
    cap = st[0x30 / 4] < GR_MAX_BYTES ? st[0x30 / 4] : GR_MAX_BYTES;
    gr.text = calloc(cap + 1, 1);
    while (gr.text && (unsigned)got < cap && (c = read(fd, gr.text + got, cap - (unsigned)got)) > 0) got += c;
    close(fd);
    if (!gr.text) return 0;
    for (i = 0; i < (unsigned)got; ++i)
        if (gr.text[i] == '\r')
            gr.text[i] =
                i + 1 < (unsigned)got && gr.text[i + 1] == '\n'
                    ? ' '
                    : '\n'; /* CRLF: a space, trimmed with the spaces around it; a bare CR (classic Mac) ends the line */
    if ((unsigned)got == GR_MAX_BYTES && st[0x30 / 4] > GR_MAX_BYTES)
        while (got && gr.text[got - 1] != '\n') --got; /* the first 64 KB, whole lines */
    gr.text[got] = 0;
    for (i = 0; i < (unsigned)got; ++i) lines += gr.text[i] == '\n';
    gr.r = calloc(lines < GR_MAX_RULES ? lines : GR_MAX_RULES, sizeof *gr.r);
    if (!gr.r) {
        gr_drop();
        return 0;
    }
    gr.have = 1, gr.size = st[0x30 / 4], gr.mt = st[0x40 / 4], gr.ns = st[0x44 / 4];
    t = gr.text;
    if ((unsigned char)t[0] == 0xef && (unsigned char)t[1] == 0xbb && (unsigned char)t[2] == 0xbf) t += 3;
    while (*t) {
        char *nl = t;
        while (*nl && *nl != '\n') ++nl;
        c = *nl;
        *nl = 0;
        gr_line(t);
        t = c ? nl + 1 : nl;
    }
    return gr.nr;
}

int gr_groups_of(unsigned key, unsigned *out, int max) {
    int i, j, n = 0;
    for (i = 0; key && i < gr.nr && n < max; ++i) {
        const gr_rule *r = gr.r + i;
        if (r->kind != GR_GROUP) continue;
        for (j = 0; j < r->n && r->keys[j] != key; ++j) {
        }
        if (j == r->n) continue;
        for (j = 0; j < n && out[j] != r->key; ++j) {
        }
        if (j == n) out[n++] = r->key;
    }
    return n;
}

int gr_aliases_of(unsigned key, unsigned *out, int max) {
    int i, j, k, n = 0;
    for (i = 0; key && i < gr.nr; ++i) {
        const gr_rule *r = gr.r + i;
        if (r->kind != GR_ALIAS) continue;
        for (j = 0; r->key != key && j < r->n && r->keys[j] != key; ++j) {
        }
        if (r->key != key && j == r->n) continue; /* the rule names key neither as its name nor as an alias */
        for (j = -1; j < r->n && n < max; ++j) { /* the rule's name, then its aliases; key itself left out */
            unsigned a = j < 0 ? r->key : r->keys[j];
            if (a == key) continue;
            for (k = 0; k < n && out[k] != a; ++k) {
            }
            if (k == n) out[n++] = a;
        }
    }
    return n;
}

int gr_members_of(unsigned key, const char **out, int max) {
    unsigned seen[GR_PER * 4];
    int i, j, k, n = 0;
    if (max > (int)(sizeof seen / sizeof *seen)) max = (int)(sizeof seen / sizeof *seen);
    for (i = 0; key && i < gr.nr; ++i) {
        const gr_rule *r = gr.r + i;
        if (r->kind != GR_GROUP || r->key != key) continue;
        for (j = 0; j < r->n && n < max; ++j) {
            for (k = 0; k < n && seen[k] != r->keys[j]; ++k) {
            }
            if (k == n) seen[n] = r->keys[j], out[n++] = r->names[j];
        }
    }
    return n;
}
