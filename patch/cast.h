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
    char volume[160]; /* the RenderingControl:1 controlURL as an absolute URL, "" when it has none */
};

/* 1 when resp is an HTTP 200 SSDP reply or a NOTIFY with a LOCATION header (name case-insensitive, value trimmed): the value into out; else 0 (also when it does not fit). */
int cx_ssdp_location(const char *resp, char *out, unsigned size);

/* 1 when xml (a device description fetched from loc) has a friendlyName and the AVTransport:1 service's controlURL. The controlURL is made absolute: one that already is stays, a relative one
 * is joined to URLBase's origin (else loc's scheme://host:port), a missing leading '/' gets one. Else 0. RenderingControl:1's controlURL goes into volume the same way ("" without one). */
int cx_desc_parse(const char *xml, const char *loc, struct cast_dev *d);

/* & < > " ' to &amp; &lt; &gt; &quot; &apos; (other bytes, UTF-8 included, pass untouched): the length, -1 when it does not fit. */
int cx_escape(const char *in, char *out, unsigned size);

/* The reverse, in place, for those five and &#NN; / &#xHH; (to UTF-8; one level only): the new length. */
int cx_unescape(char *s);

/* The DIDL-Lite item for one track (title, artist and album XML-escaped once; an empty or NULL artist or album leaves its element out): the length, -1 when it does not fit.
 * The caller escapes the whole text again for the SOAP argument. */
int cx_didl(char *out, unsigned size, const char *title, const char *artist, const char *album, const char *url,
            const char *mime);

/* The SOAP envelope for action of AVTransport:1 (rc 0) or RenderingControl:1 (rc 1) with InstanceID 0 then args (raw XML, may be empty): the length, -1 when it does not fit. */
int cx_soap(char *out, unsigned size, int rc, const char *action, const char *args);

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

/* Play On's media server (patch/castsrv.c): the renderer fetches the track being cast from the player over HTTP. It runs only while casting (docs/modules/safety.md): a listener thread and
 * at most 4 connection threads, every wait a select of at most 1 s that rechecks the stop. URLs are http://<ip>:<port>/m1/<token>/<serial>.<ext>; anything else is 404. */

/* UI thread: the listening socket (SO_REUSEADDR, 0.0.0.0, the first free port of 8090 .. 8095, listen 4), a new token, the ring emptied, the listener thread started: the port, -1 on
 * failure (nothing left open). While running it returns the port again and changes nothing. */
int cs_start(void);

/* Stops the server: the listener and the connections end at their next wait or block and close their own descriptors. */
void cs_stop(void);

/* The bound port, 0 when stopped; the session's token (8 lower-case hex characters). */
int cs_port(void);
const char *cs_token(void);

/* Registers path (at most 511 bytes) under the next serial (a ring of the last 4): the serial (> 0), -1 when the path is too long. One writer (the UI or the engine's worker). */
int cs_publish(const char *path);

/* The media URL of serial (the extension is path's, in lower case) with the address cs_start read (networkGetIPAddr on the UI thread): the length, -1 when there is no address or extension or it does not fit. */
int cs_url(int serial, const char *path, char *out, unsigned size);

/* One connection (a connection thread's body; public for the test): the request (at most 2 KB, five 1 s waits), GET or HEAD of a registered URL, 200 / 206 / 416 by Range, the body in
 * 16 KB blocks until done, a failed send or the stop; the file and fd closed. */
void cs_serve(int fd);

/* Play On's discovery (patch/castdisc.c): the renderers on the network. A page-owned thread (only while the Play On page searches): an SSDP M-SEARCH for MediaRenderer:1, replies for 3 s,
 * then each description; every wait a select of at most 1 s that rechecks the cancel. */
#define CD_MAX 8

/* UI thread: net_init, then the search thread: 1 started; 0 while a search (or a cancelled one not yet ended) runs, or when the thread could not be made. The old results are dropped. */
int cd_start(void);

/* 0 idle, 1 searching, 2 done (the results may be read). */
int cd_state(void);

/* The renderers found (0 unless done); renderer i into out: 1, or 0 when not done or out of range. */
int cd_count(void);
int cd_get(int i, struct cast_dev *out);

/* The page closing: the thread ends at its next wait (at most 1 s) or transfer callback and sets idle; done results are dropped at once. */
void cd_cancel(void);

/* The search on the calling thread (the thread's body; public for the test): the M-SEARCH sent twice to 239.255.255.250:1900 (TTL 2), up to 16 unique LOCATIONs in 3 s, each
 * description (connect 2 s, total 4 s, at most 32 KB, a cut one still parsed) through cx_desc_parse, at most CD_MAX renderers, one per control URL; then done (or idle when cancelled). */
void cd_search(void);

/* Play On's engine (patch/cast.c): mirror mode. Local playback runs on muted; a 500 ms UI timer snapshots track, status and position, and a worker thread mirrors them to the
 * renderer's AVTransport (SetAVTransportURI, Play, Pause, Stop, Seek, SetNextAVTransportURI; GetPositionInfo every 2 s), the files coming from the media server. A track that is not
 * castable (not under /mnt/, a CUE track, DSD or an unknown type) plays locally, unmuted; the renderer is stopped once. */

/* UI thread: Wi-Fi up, the media server and the worker started, the timer added, local playback muted: 1; 0 with nothing left running. Ends a running session first. */
int cast_begin(const struct cast_dev *d);

/* UI thread: why 0 the user (a farewell Stop), 1 Wi-Fi lost, 2 the renderer failed (3 SOAP failures in a row). Unmutes, stops the server and the timer; the worker ends at its next
 * wait or transfer callback. */
void cast_end(int why);

/* 1 while casting. */
int cast_active(void);

/* The renderer's friendly name (empty when not casting). */
const char *cast_name(void);

/* 0 off, 1 casting, 2 ended by an error; cast_why: the last end's why. */
int cast_status(void);
int cast_why(void);

/* The UI timer's body and one worker round (public for the test). */
void ce_tick(void);
void ce_step(void);
