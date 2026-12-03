/* DIAGNOSTIC, not for release: the list timing log (patch/scrolllog.c). */
#ifndef SCROLLLOG_H
#define SCROLLLOG_H
extern int sl_on;
void sl_down(void *w);
void sl_pointer(void *w, void *e, unsigned type);
void sl_rec(int kind, int a, int b, int c);
#endif
