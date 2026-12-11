"""The audio clock: one AAC frame's RTP timestamp to a 90 kHz PTS on the video's timeline (W-25 spec 5.2, D4). Stdlib only.

The shared anchor is pyEzvizApi 2.0.0's shared_rtp_clock_offsets (rtp_timing.py:142-168), rounding included; the library
raises when the two clocks are further apart than its bound, a session must not end for audio (D6), so that anchor
falls back to arrival time and is counted.
"""
import time
from collections import Counter

from . import constants as C
from .aac import SAMPLES_PER_FRAME, SILENT_AU, adts_header
from .constants import SOCKET_TIMEOUT_S

MODES = ("shared", "arrival")
TICKS = 90000                  # the PTS clock
# rtp_timing.py: the largest accepted offset is one second, in the 1/den-tick units of the offset (TICKS * den, which is
# 720000 at 16 kHz where den is 8)


def _gcd(a: int, b: int) -> int:
    while b:
        a, b = b, a % b
    return a


class AudioClock:
    def __init__(self, rate: int, mode: str):
        if mode not in MODES:
            raise ValueError(f"audio clock mode {mode!r} is not one of {MODES}")
        self.rate, self.mode = rate, mode
        g = _gcd(TICKS, rate)
        self._num, self._den = TICKS // g, rate // g      # 45 / 8 at 16 kHz
        self._bound = TICKS * self._den
        self.rebases = 0
        self.fallbacks = 0
        self.needs_anchor = True
        self._pts = None
        self._last = 0

    def anchor(self, video_pts: int, video_rtp: int, video_t: float, audio_rtp: int, now: float) -> None:
        base = None
        if self.mode == "shared":
            d = ((self._num * audio_rtp - self._den * video_rtp + 2**31) % 2**32) - 2**31
            if abs(d) > self._bound:
                self.fallbacks += 1
            else:
                h = self._den // 2
                base = video_pts + (max(d, 0) + h) // self._den - (max(-d, 0) + h) // self._den
        if base is None:
            base = video_pts + round((now - video_t) * TICKS)
        self._pts, self._last, self.needs_anchor = base, audio_rtp, False

    def pts(self, audio_rtp: int):
        if self._pts is None:
            return None
        step = (audio_rtp - self._last) % 2**32
        if step == 0:
            return self._pts
        jitter = self.rate // 1000
        r = step % SAMPLES_PER_FRAME
        if step >= SAMPLES_PER_FRAME - jitter and min(r, SAMPLES_PER_FRAME - r) <= jitter \
                and step <= SOCKET_TIMEOUT_S * self.rate:
            self._pts += round(step * TICKS / self.rate)
        else:
            self.rebases += 1
            self.needs_anchor = True
            self._pts += round(SAMPLES_PER_FRAME * TICKS / self.rate)
        self._last = audio_rtp
        return self._pts

    def shift(self, ticks: int) -> None:
        if self._pts is not None:
            self._pts += ticks


class AudioTrack:
    """The D5' session rule and the silence fill (W-25 spec 5.5): the audio track is always present from the first IDR,
    real when the camera's 0x43 matches (rate, channels), digital silence otherwise, and silence fills any gap, so the
    muxer's audio PID never stalls. Every method returns the frames to write as (adts_frame, pts)."""

    def __init__(self, rate=C.AUDIO_RATE, channels=C.AUDIO_CHANNELS, clock=C.AUDIO_CLOCK, gap_s=C.AUDIO_GAP_S,
                 now=time.monotonic):
        self._meta = (rate, channels)
        self._silent = adts_header(len(SILENT_AU[self._meta]), rate, channels) + SILENT_AU[self._meta]   # KeyError
        self._adts = lambda au: adts_header(len(au), rate, channels) + au
        self._frame = SAMPLES_PER_FRAME * TICKS // rate
        self._clock = AudioClock(rate, clock)
        self._gap_s, self._now = gap_s, now
        self.status = None
        self._started = False
        self._real = False                     # a real frame has been written this session
        self._mutated = False
        self._in_gap = False
        self._start_pts = None
        self._last_real_t = None
        self._video = None                     # (pts, rtp, t) of the latest access unit
        self._last_pts = None                  # the PTS of the last frame written, real or silent
        self._frames = self._silent_n = self._gaps = self._late_meta = self._snaps = 0
        self._drops = Counter()

    def start(self, meta, pts: int) -> str:
        self._start_pts = pts
        self._started = True
        self.status = "on" if meta == self._meta else "silent"
        return self.status

    def on_meta(self, meta) -> None:
        if meta is None or self._mutated:
            return
        if self.status == "silent" and meta == self._meta:
            self.status = "on"
            self._late_meta += 1
        elif self.status == "on" and meta != self._meta:
            self.status = "silent"                 # never write audio under a header that no longer matches (§5.5)
            if self._real:                         # real audio had begun: silent for the session
                self._mutated = True
                self._drops["mutation"] += 1

    def on_video(self, pts: int, rtp_ts: int, rebased: bool):
        now = self._now()
        self._video = (pts, rtp_ts, now)
        if rebased:
            self._clock.needs_anchor = True
        if not self._started:
            return []
        if not self._real:
            nxt = self._start_pts if self._last_pts is None else self._last_pts + self._frame
        else:
            if not self._in_gap and now - self._last_real_t > self._gap_s:
                self._in_gap = True
                self._gaps += 1
            if not self._in_gap:
                return []
            nxt = self._last_pts + self._frame
        out = []
        while nxt <= pts:
            out.append((self._silent, nxt))
            self._last_pts = nxt
            nxt += self._frame
        if out:
            self._silent_n += len(out)
            self._clock.needs_anchor = True
        return out

    def on_audio(self, au: bytes, rtp_ts: int):
        if self.status != "on":
            self._drops["nometa"] += 1
            return []
        if self._video is None:
            self._drops["nometa"] += 1             # R4: audio before any video: counted in the end line's nometa
            return []
        now = self._now()
        anchored = self._clock.needs_anchor
        if anchored:
            vpts, vrtp, vt = self._video
            self._clock.anchor(vpts, vrtp, vt, rtp_ts, now)
        pts = self._clock.pts(rtp_ts)
        if self._last_pts is not None and pts < self._last_pts + self._frame:
            if not anchored:
                self._drops["late"] += 1
                return []
            self._clock.shift(self._last_pts + self._frame - pts)
            pts = self._last_pts + self._frame
            self._snaps += 1
        self._real, self._in_gap = True, False
        self._last_real_t, self._last_pts = now, pts
        self._frames += 1
        return [(self._adts(au), pts)]

    def counters(self) -> dict:
        skew = 0
        if self._last_pts is not None and self._video is not None:
            skew = round((self._last_pts - self._video[0]) / 90)
        return {"frames": self._frames, "silent": self._silent_n, "gaps": self._gaps, "drops": dict(self._drops),
                "rebases": self._clock.rebases + self._snaps, "late_meta": self._late_meta, "skew_ms": skew}
