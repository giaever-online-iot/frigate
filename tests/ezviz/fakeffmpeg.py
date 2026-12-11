"""Stand-in for ffmpeg (W-23 T10): drains stdin into /dev/null, dumps argv and env as JSON to $FAKEFF_DUMP.

Knobs (env, set by a generated wrapper script, see fixtures.fake_ffmpeg): FAKEFF_EXIT_AFTER_S, FAKEFF_IGNORE_TERM,
FAKEFF_LINGER (keep running after stdin EOF, so only pdeathsig/SIGTERM can end it), FAKEFF_STDIN (a file that keeps
what came in on stdin, instead of /dev/null; W-23 T21 reads the MPEG-TS back).
W-27 knobs: FAKEFF_PIPE_SZ (bytes; F_SETPIPE_SZ on stdin at start, loud exit 70 on failure; every read is at most
that), FAKEFF_READY (a file created once start-up, the pipe size included, is done), FAKEFF_STOP_READ_AFTER_S (that
long after the first byte read it stops reading and stays alive), FAKEFF_STOPPED (a file that gets time.time() when
it stops reading), FAKEFF_READ_CHUNK + FAKEFF_READ_EVERY_S (a slow reader: one os.read(0, chunk) per interval).
W-34 knobs: FAKEFF_PROGRESS_AFTER_S (a `-progress pipe:1` block on stdout every 0.5 s: frame=0 until that long after
start, then frame=1, 2, ...), FAKEFF_PROGRESS_FROM_INPUT (with it set, that time counts from the first stdin byte,
not from start: frame=0 until input has come), FAKEFF_PROGRESS_FLOOD (bytes of unparsable `frame=x` lines on stdout at
start) and FAKEFF_FLOODED (a file created once the flood is written).
"""
import fcntl
import json
import os
import select
import signal
import sys
import time

dump = os.environ.get("FAKEFF_DUMP")
if dump:
    with open(dump, "w") as f:
        json.dump({"argv": sys.argv, "env": dict(os.environ)}, f)
if os.environ.get("FAKEFF_IGNORE_TERM"):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
exit_after = os.environ.get("FAKEFF_EXIT_AFTER_S")
deadline = time.monotonic() + float(exit_after) if exit_after else None
eof = False
sink = open(os.environ.get("FAKEFF_STDIN") or os.devnull, "wb", buffering=0)
pipe_sz = int(os.environ.get("FAKEFF_PIPE_SZ") or 0)
if pipe_sz:
    try:
        fcntl.fcntl(0, 1031, pipe_sz)                      # F_SETPIPE_SZ
    except OSError as e:
        sys.stderr.write("fakeffmpeg: F_SETPIPE_SZ failed: %s\n" % e)
        sys.stderr.flush()
        sys.exit(70)
if os.environ.get("FAKEFF_READY"):
    open(os.environ["FAKEFF_READY"], "w").close()
flood = int(os.environ.get("FAKEFF_PROGRESS_FLOOD") or 0)
if flood:
    line = b"frame=x\n"
    os.write(1, line * (flood // len(line)))                   # blocks until the reader drains it
    if os.environ.get("FAKEFF_FLOODED"):
        open(os.environ["FAKEFF_FLOODED"], "w").close()
progress_after = os.environ.get("FAKEFF_PROGRESS_AFTER_S")
from_input = bool(os.environ.get("FAKEFF_PROGRESS_FROM_INPUT"))
t_start, next_block, frames = time.monotonic(), time.monotonic(), 0
stop_after = os.environ.get("FAKEFF_STOP_READ_AFTER_S")
read_every = float(os.environ.get("FAKEFF_READ_EVERY_S") or 0)
chunk = int(os.environ.get("FAKEFF_READ_CHUNK") or pipe_sz or 65536)
first_byte = None
stopped = False
last_read = None
while True:
    if progress_after is not None and time.monotonic() >= next_block:
        next_block += 0.5
        base = first_byte if from_input else t_start
        if base is not None and time.monotonic() - base >= float(progress_after):
            frames += 1
        try:
            os.write(1, b"frame=%d\nfps=0.00\nprogress=continue\n" % frames)
        except OSError:
            pass
    if deadline is not None and time.monotonic() >= deadline:
        sys.exit(0)
    if eof:
        if os.environ.get("FAKEFF_IGNORE_TERM") or os.environ.get("FAKEFF_LINGER"):
            time.sleep(0.1)
            continue
        sys.exit(0)
    if stop_after is not None and first_byte is not None and time.monotonic() - first_byte >= float(stop_after):
        if not stopped:
            stopped = True
            if os.environ.get("FAKEFF_STOPPED"):
                with open(os.environ["FAKEFF_STOPPED"], "w") as f:
                    f.write(repr(time.time()))
        time.sleep(0.1)
        continue
    if read_every and last_read is not None and time.monotonic() - last_read < read_every:
        time.sleep(0.05)
        continue
    r, _, _ = select.select([0], [], [], 0.1)
    if r:
        data = os.read(0, chunk)
        last_read = time.monotonic()
        if not data:
            eof = True
        else:
            if first_byte is None:
                first_byte = last_read
            sink.write(data)
