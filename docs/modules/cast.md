# Play On

**Sources:** `patch/cast.c` (engine), `patch/castsrv.c` (media server), `patch/castdisc.c`
(discovery), `patch/castxml.c` (pure string helpers), `patch/castpage.c` (page), `patch/cast.h`;
actions `ACT_CAST`, `ACT_CASTSET`, `ACT_CASTSEARCH` in `patch/m1plus.c`; `CAST_PAGE` in
`tools/pod_pages.py`. **Tests:** `test/pod/cast.py`, `castsrv.py`, `castdisc.py`, `castxml.py`,
`castpage.py`.

Casts the player's music to a UPnP/DLNA MediaRenderer (for example a WiiM). **Mirror mode:** stock
keeps playing the track locally, muted, and the renderer plays the same file, fetched over HTTP
from a small server on the player. Queue, position, pause and seek stay the player's own; the
renderer follows. Casting is session state only: nothing is saved, and nothing runs at boot.

## Page

Settings > Network Services > Play On (`m1plus_cast`; the row's value is the renderer's name, else
"This Player"). One card:

| Row | Behavior |
|---|---|
| This Player | checked when not casting; a tap ends casting |
| Speakers | one row per renderer found (at most `CD_MAX` 8), checked for the cast target; a tap starts casting to it. The target stays listed when a later search misses it |
| Note | "Wi-Fi is off", "Searching…", "Stopped: lost NAME", "No speakers found" |
| Search Again | shown with Wi-Fi up and no search running |

The search starts when the page opens with Wi-Fi up, and again from Search Again. It is cancelled
when the page leaves the front and resumed on return; a 200 ms page timer refreshes the rows.

## Mirroring

- **Castable track:** a local file under `/mnt/`, no CUE start or end, a path of at most 511 bytes
  and an extension in the MIME map (`cx_mime`, case-insensitive): `.mp3 audio/mpeg`, `.flac
  audio/flac`, `.m4a audio/mp4`, `.aac audio/aac`, `.wav audio/wav`, `.aif` / `.aiff audio/aiff`,
  `.ogg` / `.opus audio/ogg`. CUE tracks, streams (radio, Subsonic), DSD, `.ape`, `.wma`, other
  types and files over 2 GB (the server's `lseek` is 32-bit; they get 500) are not castable.
- **Fallback:** on an uncastable track the engine unmutes (local playback is audible), sends the
  renderer one Stop and waits. The next castable track mutes again and casts it. The renderer is
  not stopped at begin, so its own music is left alone.
- **Tracks:** the worker sends `SetAVTransportURI` with DIDL-Lite metadata (title, artist, album
  from the queue record; a missing title falls back to the file name), then `Play` (Speed 1).
- **Pause, resume, stop** follow the local status as `Pause`, `Play`, `Stop`. A track sent while
  paused (casting begun, or a skip, while paused) is left stopped, since a stopped renderer rejects
  `Pause` and `Seek`; `Play` starts it and the seek rule then moves it to the local position.
- **Seek:** a drift of more than 3 s between the local position and the renderer's is corrected
  with `Seek` (`REL_TIME`, `H:MM:SS`); a failed Seek is sent again next round. A backward jump to under 3 s on the same track (repeat-one,
  Previous) re-sends the track.
- **Gapless:** every 2 s `GetPositionInfo` is read. Only when its `TrackURI` equals the current
  track's URL (the renderer has reached it, so it cannot skip) and the next track is castable is
  `SetNextAVTransportURI` sent, once. When local playback reaches that next track at the end of the
  one before (last seen within 5 s of its end), the renderer is already on it or is given up to 8 s
  to adopt it before the URL is resent. A skip to it in mid-track is sent at once.
  The next track follows the play mode: order is position + 1, repeat-all wraps, repeat-one and
  random have none.
- **Volume:** each change of the player's volume moves the renderer's by the same step: `GetVolume`
  then `SetVolume` (RenderingControl:1, Channel Master), clamped to 0..100. The renderer's level is
  left as it is at the start, and a change made in its own app is kept. Only while the track is
  castable; a renderer without RenderingControl:1 is left alone. Volume calls do not count toward
  the failures, and a failed step is dropped.
- **Mute** follows the 500 ms tick (`mclSetMute(1)`); the engine unmutes only what it muted.

## Media server

Runs only while casting. `cs_start` listens on `0.0.0.0` at the first free port of 8090 to 8095.
URLs are `http://<player ip>:<port>/m1/<token>/<serial>.<ext>`: the token is 8 hex characters per
casting session, the serial counts the tracks sent, and the server keeps the last 4
(serial to path). Paths never appear in URLs; anything else is 404.

- GET and HEAD (HEAD sends headers only); other methods 405. `Range`: `bytes=N-`, `N-M`, `-N`
  gives 206 with `Content-Range`, past the end 416, none 200 with the full `Content-Length`
  (`Accept-Ranges: bytes`, `Connection: close`). A multi-range takes its first.
- The listener accepts at most 4 live connections (extra ones close at once), each on a detached
  thread; the request is at most 2 KB and five 1 s waits; the body goes in 16 KB blocks. A
  renderer that stops reading (paused) keeps its stream for up to 30 minutes.
- The URL's address is read once by `cs_start` on the UI thread; worker threads call no stock
  function.
- Every `send` passes `MSG_NOSIGNAL` (a SIGPIPE would kill the player), sockets have 5 s send and
  receive time-outs, every wait is a `select` of at most 1 s that rechecks the stop. A client that
  disconnects leaves no open file or socket. A generation counter, not a flag, stops threads, so
  a quick stop and start cannot revive an old one.

## Discovery

`cd_start` (page-owned thread) sends the SSDP `M-SEARCH` twice to `239.255.255.250:1900`
(`ST: urn:schemas-upnp-org:device:MediaRenderer:1`, `MX: 2`, TTL 2) and collects replies for 3 s
(at most 16 distinct `LOCATION`s). Each description is fetched (connect 2 s, total 4 s, first
32 KB) and kept when it has a `friendlyName` and an `AVTransport:1` service; its `controlURL`
(and `RenderingControl:1`'s, when present) is made absolute (against `URLBase`, else the
`LOCATION`'s origin). Results are unique by
control URL. Cancel ends the thread within 1 s or at the next transfer callback.

## SOAP

One `net_perform` POST per action ([network](network.md)): `SOAPACTION`
`"urn:schemas-upnp-org:service:AVTransport:1#<Action>"` (RenderingControl:1 for the volume), `Content-Type: text/xml;
charset="utf-8"`, `Expect:` empty, InstanceID 0, connect 2 s, total 5 s, HTTP errors fail. Title,
artist and album are escaped once inside the DIDL and the whole DIDL again inside the envelope.
Actions: `SetAVTransportURI`, `SetNextAVTransportURI`, `Play`, `Pause`, `Stop`, `Seek`,
`GetPositionInfo`; `GetVolume`, `SetVolume`.

## Standby

While casting and the local status is playing, each tick calls `reset_poweroptions_timer(1, 1, 0)`
and zeroes `DACOFF_TIME` when it is above 0 (as the radio's tick). Paused or stopped may sleep.

## Ending

Casting ends when This Player is chosen, Wi-Fi is lost (`networkGetConnectStatus() <= 0`), or
SOAP calls keep failing: at least 3 in a row over at least 4 s, so a renderer busy changing track
(UPnP 701) is not lost. After a failed call the worker waits 1 s; success resets the count; a
renderer reporting STOPPED does not end casting. Ending always unmutes (`mclSetMute(0)`) and stops the server and timer; a user end also
sends a farewell Stop (total 3 s, not counted as a failure). The page then shows "Stopped: lost
NAME" for the two error ends.

## Lifetimes

- The discovery thread exists only while the Play On page searches.
- The 500 ms engine timer (UI thread), the worker thread (a 250 ms loop) and the media server
  (listener plus at most 4 connection threads) exist only while casting; the second timer
  exception beside the radio's ([safety](safety.md)). All end at their next wait (at most about
  1 to 2 s) and close their own descriptors. At most one worker exists; a new session started
  while the old worker exits has its worker spawned by a later tick.
- No stock hook is added and no paint or main-loop scope. Stock functions are called through the
  pins in `tools/pod.py` with libc slots `listen`, `accept`, `setsockopt`, `sendto` and `recvfrom`
  added to `LIBC` ([payload](payload.md)).

## Limits

- The volume follows steps only: at 0 or Max Volume the player's buttons do nothing, so the
  renderer cannot be moved further from the player.
- Muting follows the 500 ms tick, so up to 0.5 s of local audio can be heard at the start.
- A renderer that rejects a command counts toward the failures; one that refuses a track's format
  ends casting.
- One renderer at a time; no stream or CUE casting; no setting is saved.
