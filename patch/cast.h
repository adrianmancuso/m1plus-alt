/* Play On (patch/castxml.c): the pure string helpers for casting to a UPnP renderer: SSDP replies, the device description, XML escaping, DIDL-Lite, SOAP envelopes, SOAP response
 * values, H:MM:SS, HTTP Range and the MIME map. No globals, no libc: every output is NUL-terminated and bounded by its size; -1 (or 0 where noted) means it did not fit or did not match.
 * test/pod/castxml.py calls these.
 *
 * Copyright (c) 2026 Xin. MIT licence (see LICENSE).
 */
#pragma once

struct cast_dev {
    char name[64]; /* friendlyName, XML-unescaped */
    char control[160]; /* the AVTransport:1 controlURL as an absolute URL */
    char loc[160]; /* the SSDP LOCATION the description came from */
};

/* 1 when resp is an HTTP 200 SSDP reply or a NOTIFY with a LOCATION header (name case-insensitive, value trimmed): the value into out; else 0 (also when it does not fit). */
int cx_ssdp_location(const char *resp, char *out, unsigned size);

/* 1 when xml (a device description fetched from loc) has a friendlyName and the AVTransport:1 service's controlURL. The controlURL is made absolute: one that already is stays, a relative one
 * is joined to URLBase's origin (else loc's scheme://host:port), a missing leading '/' gets one. Else 0. */
int cx_desc_parse(const char *xml, const char *loc, struct cast_dev *d);

/* & < > " ' to &amp; &lt; &gt; &quot; &apos; (other bytes, UTF-8 included, pass untouched): the length, -1 when it does not fit. */
int cx_escape(const char *in, char *out, unsigned size);

/* The reverse, in place, for those five and &#NN; / &#xHH; (to UTF-8; one level only): the new length. */
int cx_unescape(char *s);

/* The DIDL-Lite item for one track (title, artist and album XML-escaped once; an empty or NULL artist or album leaves its element out): the length, -1 when it does not fit.
 * The caller escapes the whole text again for the SOAP argument. */
int cx_didl(char *out, unsigned size, const char *title, const char *artist, const char *album, const char *url, const char *mime);

/* The AVTransport:1 SOAP envelope for action with InstanceID 0 then args (raw XML, may be empty): the length, -1 when it does not fit. */
int cx_soap(char *out, unsigned size, const char *action, const char *args);

/* The unescaped text of the first <tag> or <prefix:tag> element: 1 found (out filled), 0 absent or too long. */
int cx_value(const char *xml, const char *tag, char *out, unsigned size);

/* "H:MM:SS" or "H:MM:SS.mmm" to seconds; -1 for anything else (NOT_IMPLEMENTED included). cx_fmt_hms writes "H:MM:SS". */
int cx_hms(const char *s);
void cx_fmt_hms(int sec, char out[16]);

/* A Range header value (NULL: none) against a file of size bytes: 0 no usable range (send the whole file), 1 satisfiable (inclusive from..to; bytes=N-, N-M, -N; a multi-range is its first),
 * -1 unsatisfiable (416). */
int cx_range(const char *value, long long size, long long *from, long long *to);

/* The MIME type for a path's extension (case-insensitive), NULL when the file is not castable. */
const char *cx_mime(const char *path);
