"""The ffmpeg child and the publish point (W-23 P4, D22): scrubbed env, pdeathsig, first-IDR + 5 s.

TIMESTAMP_MODE (spec §4.4, set by Task 21 from gate GA): "rtp" muxes each access unit into MPEG-TS whose PTS is the
camera's RTP timestamp (mpegts.py: unwrapped, re-based on a jump) and ffmpeg reads `-f mpegts`; "wallclock" pipes raw
HEVC and lets ffmpeg stamp by arrival time."""
import ctypes
import os
import select
import signal
import subprocess
import threading
import time

from . import mpegts
from .audio import AudioTrack
from .constants import (AUDIO_BITRATE, AUDIO_CHANNELS, AUDIO_RATE, OUTPUT_STALL_S, PUBLISH_HOLD_S,
                        TIMESTAMP_MODE)


class FfmpegExited(Exception):
    pass


class OutputStalled(FfmpegExited):
    """ffmpeg is alive but has taken no byte for OUTPUT_STALL_S (W-27 D2)."""


# K2 (spec D16): ffmpeg probes 0.5 s of the TS, not 5 s, before it publishes. Dropping K2 is this line as [].
ANALYZE = ["-analyzeduration", "500000"]
# spec D17: one AAC frame per RTP packet (the default packs up to 0.7 s); both switch states (D18).
MUXDELAY = ["-muxdelay", "0"]
# W-34 D5: a progress block on stdout every 0.5 s, read by Output's reader thread for `out`; after the input, so the
# argument before -i stays the input format (probe.py child_f, review N8).
PROGRESS = ["-progress", "pipe:1", "-nostats"]


def child_argv(ffmpeg: str, url: str, mode: str, audio: bool = False) -> list:
    if audio and mode != "rtp":                            # W-25 §5.4: the switch-on argv is rtp mode only
        raise ValueError("audio needs the rtp timestamp mode, not %s" % mode)
    if mode == "wallclock":                                # not in use (gate GA chose rtp); unchanged
        return [ffmpeg, "-hide_banner", "-loglevel", "error", "-use_wallclock_as_timestamps", "1", "-f", "hevc",
                "-i", "pipe:0", "-c", "copy", "-an", "-f", "rtsp", "-rtsp_transport", "tcp", url]
    if mode != "rtp":
        raise ValueError("unsupported timestamp mode: %s" % mode)
    if audio:                                              # W-25 §5.4, D7, D13'
        codecs = ["-map", "0:v", "-map", "0:a?", "-c:v", "copy", "-c:a", "aac", "-b:a", str(AUDIO_BITRATE),
                  "-ar", str(AUDIO_RATE), "-ac", str(AUDIO_CHANNELS),
                  "-max_interleave_delta", "500000"]       # integer µs: ffmpeg refuses "0.5s" (Invalid chars 's', exit 234: no header, no video; findings R5, spec 5.4)
    else:
        codecs = ["-c", "copy", "-an"]
    return [ffmpeg, "-hide_banner", "-loglevel", "error", *ANALYZE, "-f", "mpegts", "-i", "pipe:0", *PROGRESS,
            *codecs, *MUXDELAY, "-f", "rtsp", "-rtsp_transport", "tcp", url]


def child_env() -> dict:
    return {"PATH": "/usr/bin:/bin", "LD_LIBRARY_PATH": os.environ.get("EZVIZ_CHILD_LD_LIBRARY_PATH", "")}


_libc = ctypes.CDLL(None, use_errno=True)  # loaded once, never dlopen after fork
_prctl = _libc.prctl


def _make_pdeathsig(ppid: int):
    def _pdeathsig() -> None:
        if _prctl(1, int(signal.SIGTERM), 0, 0, 0) != 0:  # PR_SET_PDEATHSIG
            os._exit(127)
        if os.getppid() != ppid:  # parent died before the prctl took effect
            os._exit(1)
    return _pdeathsig


class Output:
    """Owns the ffmpeg child. PR_SET_PDEATHSIG fires when the FORKING THREAD exits, so construct Output on the
    main thread (P2: the login_ok hook runs on the main thread before the keepalive thread starts)."""

    def __init__(self, ffmpeg: str, url: str, *, mode: str = TIMESTAMP_MODE, now=time.monotonic,
                 audio: "AudioTrack | None" = None):
        self._now = now
        self._audio = audio
        self.meta = None                                     # the camera's 0x43 (rate, channels), set by audio_meta
        self._first_idr = None
        self.last_write = None                               # W-37 D1: _now() at the last chunk ffmpeg accepted
        self._idr_status = None                              # what AudioTrack.start() returned at the first IDR
        self._reported = False
        self.progress_at = None                              # W-34 D5: first progress block with frame= above 0
        self._exit_at = None                                 # W-34 D5: when poll() first saw ffmpeg gone
        argv = child_argv(ffmpeg, url, mode, audio is not None)   # an unsupported mode raises before any spawn
        self._clock, self._mux = ((mpegts.RtpClock(), mpegts.TsMuxer(audio=audio is not None)) if mode == "rtp"
                                  else (None, None))
        self._proc = subprocess.Popen(argv, stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                      env=child_env(), preexec_fn=_make_pdeathsig(os.getpid()), close_fds=True, bufsize=0)
        self.pid = self._proc.pid
        threading.Thread(target=self._drain, args=(self._proc.stdout.fileno(),), daemon=True).start()
        os.set_blocking(self._proc.stdin.fileno(), False)    # the helper's end only: _write polls with a deadline
        self._poll = select.poll()
        self._poll.register(self._proc.stdin.fileno(), select.POLLOUT)

    def _drain(self, fd: int) -> None:
        """W-34 D5: read ffmpeg's stdout to EOF, so the pipe never fills; note the first `frame=` above 0. Any parse
        error ends the parsing, never the reading; nothing here raises."""
        buf, parse = b"", True
        try:
            while True:
                chunk = os.read(fd, 4096)
                if not chunk:
                    return
                if not parse or self.progress_at is not None:
                    continue
                try:
                    buf += chunk
                    *lines, buf = buf.split(b"\n")
                    for ln in lines:
                        if ln.startswith(b"frame=") and int(ln[6:]) > 0:
                            self.progress_at = self._now()
                            break
                    if len(buf) > 4096:
                        raise ValueError("no line end")
                except Exception:                                # noqa: BLE001
                    parse = False
        except Exception:                                        # noqa: BLE001
            return

    def exit_seen(self):
        """W-34 D5 (`fx`): the monotonic time poll() first saw ffmpeg exited, or None while it runs."""
        if self._exit_at is None and self._proc.poll() is not None:
            self._exit_at = self._now()
        return self._exit_at

    def write_au(self, au: bytes, is_idr: bool, ts=None) -> None:
        """`ts`: the access unit's RTP timestamp, required in "rtp" mode (the clock starts at the first IDR
        written)."""
        if self._mux is not None and ts is None:
            raise ValueError("TIMESTAMP_MODE rtp needs the access unit's RTP timestamp")
        if self.exit_seen() is not None:
            raise FfmpegExited("ffmpeg exited with %s" % self._proc.returncode)
        first = self._first_idr is None
        if first and not is_idr:
            return
        rebases = 0
        if self._mux is not None:
            rebases = self._clock.rebases
            pts = self._clock.pts(ts)
            au = self._mux.mux(au, pts, is_idr)
        self._write(au)
        if first:
            self._first_idr = self._now()
            if self._audio is not None:
                self._idr_status = self._audio.start(self.meta, pts)   # silence from this IDR's PTS (A3 I4)
        if self._audio is not None:
            self._write_frames(self._audio.on_video(pts, ts, self._clock.rebases != rebases))

    def audio_meta(self, meta) -> None:
        """The camera's 0x43 (rate, channels), or None. Before the first IDR it is only stored."""
        self.meta = meta
        if self._audio is not None and self._first_idr is not None:
            self._audio.on_meta(meta)

    def write_audio(self, au: bytes, rtp_ts: int) -> None:
        """One raw AAC access unit. Nothing before the first IDR (and nothing without an audio track)."""
        if self._audio is None or self._first_idr is None:
            return
        if self.exit_seen() is not None:
            raise FfmpegExited("ffmpeg exited with %s" % self._proc.returncode)
        self._write_frames(self._audio.on_audio(au, rtp_ts))

    @property
    def audio_status(self):
        """"off" without a track; with one, None until the first IDR is written, then "on" or "silent"."""
        return "off" if self._audio is None else self._audio.status

    @property
    def audio_status_at_idr(self):
        """The track's status at the first IDR (spec 5.5: audio=on is "0x43 known by the first IDR"): "off" without a
        track, None before the first IDR."""
        return "off" if self._audio is None else self._idr_status

    def audio_counters(self):
        """The track's counters (AudioTrack.counters), or None without a track."""
        return None if self._audio is None else self._audio.counters()

    def _write_frames(self, frames) -> None:
        for adts, pts in frames:
            self._write(self._mux.mux_audio(adts, pts))

    def _write(self, data: bytes) -> None:
        view = memoryview(data)
        deadline = time.monotonic() + OUTPUT_STALL_S
        while len(view):
            try:
                n = self._proc.stdin.write(view)
            except (BrokenPipeError, ValueError, OSError) as e:
                raise FfmpegExited("ffmpeg stdin closed") from e
            if n is None:                                      # O_NONBLOCK: the pipe is full (N2)
                left = deadline - time.monotonic()
                if left <= 0:                                  # D2 deadline
                    raise OutputStalled("no byte accepted for %d s" % OUTPUT_STALL_S)
                self._poll.poll(left * 1000)                   # a SIGTERM's Terminating still interrupts this (D17)
                continue
            if not n:
                raise FfmpegExited("ffmpeg stdin accepted no bytes")
            view = view[n:]
            self.last_write = self._now()
            deadline = time.monotonic() + OUTPUT_STALL_S       # progress restarts the clock (D2)

    @property
    def first_idr_at(self):
        """W-34 D2: the monotonic time the first IDR was written to ffmpeg, or None."""
        return self._first_idr

    def published_due(self) -> bool:
        if self._reported or self._first_idr is None:
            return False
        if self._now() - self._first_idr < PUBLISH_HOLD_S or self.exit_seen() is not None:
            return False
        self._reported = True
        return True

    def close(self, wait: float = 2.0) -> None:
        """Close stdin, SIGTERM, wait up to `wait` s, then SIGKILL and reap. Never raises; idempotent."""
        try:
            try:
                self._proc.stdin.close()
            except Exception:
                pass
            if self._proc.poll() is None:
                self._proc.terminate()
                try:
                    self._proc.wait(max(wait, 0.0))
                except subprocess.TimeoutExpired:
                    self._proc.kill()
                    self._proc.wait()
        except Exception:
            pass
