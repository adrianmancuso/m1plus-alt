/* The listening log: stubs for now. The three entry points record their arguments in RAM only (patch/listens.h).
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#include "listens.h"

struct {
    void *track; /* the last play's track record, and its length */
    unsigned len;
    unsigned plays; /* plays begun */
    unsigned total; /* seconds heard, all plays */
    unsigned polls;
} lg __attribute__((used, section(".scratch")));

unsigned lg_total __attribute__((used, section(".scratch"))); /* (the test reads it) */

void lg_track(void *t, unsigned len) {
    lg.track = t, lg.len = len;
    ++lg.plays;
}

void lg_heard(unsigned s) {
    lg.total += s;
    lg_total = lg.total;
}

void lg_poll(void *t) {
    (void)t;
    ++lg.polls;
}
