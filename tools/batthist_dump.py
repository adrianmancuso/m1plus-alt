"""Read the Battery History card copy (/mnt/mmc/m1plus-battery-history.bin, docs/modules/batthist.md "Card copy") and print it as CSV.

Usage: uv run python -I tools/batthist_dump.py /Volumes/CARD/m1plus-battery-history.bin

The file is the history file's bytes (patch/batthist.c bh_pack): a 52 byte header, then the 96 buckets of struct bh_bucket in slot order (slot = number % 96).
Times are the player's wall clock in UTC; buckets marked as gaps (no data) are left out of the CSV.
"""
import struct
import sys
import time

MAGIC, VERSION, HDR, SECS, F_CHG, F_GAP, NONE = b'BHS1', 4, 52, 900, 1, 2, 0xff
RUN = ('unplug_at', 'unplug_lvl', 'sc_play', 'sc_on', 'sc_total', 'sc_d_on', 'sc_d_play', 'sc_d_idle', 'since_on')
FIELDS = ('level', 'flags', 'on', 'play', 'cov', 'd_on', 'd_play', 'd_idle')


def parse(data):
    """The file as a dict: head, the run's fields (RUN) and buckets, oldest first, each a dict of FIELDS plus start (wall seconds)."""
    if len(data) < HDR or data[:4] != MAGIC: raise ValueError('not a Battery History file')
    version, count, head = struct.unpack_from('<HHI', data, 4)
    if version != VERSION or len(data) != HDR + 8 * count: raise ValueError(f'version {version}, {len(data)} bytes: not the expected layout')
    out = dict(zip(RUN, struct.unpack_from('<9I', data, 12)), head=head, buckets=[])
    for i in range(count):
        n = head - count + 1 + i
        b = dict(zip(FIELDS, data[HDR + 8 * (n % count):HDR + 8 * (n % count) + 8]))
        b['start'] = n * SECS
        out['buckets'].append(b)
    return out


def stamp(t): return time.strftime('%Y-%m-%d %H:%M', time.gmtime(t))


def csv_rows(f):
    """A header and one row per bucket with data: its start, the level, charging, seconds screen on / playing with the screen off / known, and the percent fallen per kind."""
    rows = ['start,level,charging,screen_on_s,playing_s,known_s,drop_screen_on,drop_playing,drop_idle']
    for b in f['buckets']:
        if b['flags'] & F_GAP: continue
        level = '' if b['level'] == NONE else b['level']
        rows.append(f"{stamp(b['start'])},{level},{1 if b['flags'] & F_CHG else 0},{b['on'] * 8},{b['play'] * 8},{b['cov'] * 8},{b['d_on']},{b['d_play']},{b['d_idle']}")
    return rows


def main(argv):
    if len(argv) != 2: sys.exit(__doc__)
    with open(argv[1], 'rb') as fh: f = parse(fh.read())
    if f['unplug_at']:
        print(f"# run since {stamp(f['unplug_at'])} UTC at {f['unplug_lvl']}% ({'recording began on battery' if f['since_on'] else 'unplugged'}): "
              f"{f['sc_total']} s on battery, {f['sc_on']} s screen on, {f['sc_play']} s playing with the screen off; "
              f"fell {f['sc_d_on']}% screen on, {f['sc_d_play']}% playing, {f['sc_d_idle']}% idle")
    print('\n'.join(csv_rows(f)))


if __name__ == '__main__': main(sys.argv)
