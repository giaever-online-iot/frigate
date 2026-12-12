"""The audio clock: one AAC frame's RTP timestamp to a 90 kHz PTS on the video's timeline (W-25 spec 5.2, D4, D23,
D26, D27). Stdlib only.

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
    """A frame's position on one anchor's timeline (spec 5.2, D23), in 90 kHz ticks since begin(). A whole-frame step
    (within +-1 ms, at most SOCKET_TIMEOUT_S) advances by itself; any other step counts as exactly one frame while the
    residual (the camera's timestamp minus the written position, in samples) stays within half a frame; anything else
    re-bases (needs_anchor). A step of 0 keeps the position and is counted (`zero`, D27)."""

    def __init__(self, rate: int, mode: str):
        if mode not in MODES:
            raise ValueError(f"audio clock mode {mode!r} is not one of {MODES}")
        self.rate, self.mode = rate, mode
        g = _gcd(TICKS, rate)
        self._num, self._den = TICKS // g, rate // g      # 45 / 8 at 16 kHz
        self._bound = TICKS * self._den
        self.rebases = self.fallbacks = self.one = self.zero = 0
        self.rmin = self.rmax = 0                         # the residual's range over the session (D27), samples
        self.needs_anchor = True
        self._pos = None
        self._last = 0
        self.resid = 0

    def shared_base(self, video_pts: int, video_rtp: int, audio_rtp: int):
        """The PTS of the frame stamped `audio_rtp` by the shared epoch (the library's arithmetic), or None, counted
        as a fallback, when the clocks are further apart than its bound."""
        d = ((self._num * audio_rtp - self._den * video_rtp + 2**31) % 2**32) - 2**31
        if abs(d) > self._bound:
            self.fallbacks += 1
            return None
        h = self._den // 2
        return video_pts + (max(d, 0) + h) // self._den - (max(-d, 0) + h) // self._den

    def begin(self, audio_rtp: int) -> None:
        """Position 0 at this frame; the residual starts at 0."""
        self._pos, self._last, self.resid, self.needs_anchor = 0, audio_rtp, 0, False

    def pos(self, audio_rtp: int):
        """The frame's position in ticks since begin(); None before begin() and for a frame that re-bases."""
        if self._pos is None or self.needs_anchor:
            return None
        step = (audio_rtp - self._last) % 2**32
        if step == 0:
            self.zero += 1
            return self._pos
        jitter = self.rate // 1000
        r = step % SAMPLES_PER_FRAME
        if step >= SAMPLES_PER_FRAME - jitter and min(r, SAMPLES_PER_FRAME - r) <= jitter \
                and step <= SOCKET_TIMEOUT_S * self.rate:
            self._pos += round(step * TICKS / self.rate)
        elif abs(self.resid + step - SAMPLES_PER_FRAME) <= SAMPLES_PER_FRAME // 2:     # D23
            self.resid += step - SAMPLES_PER_FRAME
            self.one += 1
            self.rmin, self.rmax = min(self.rmin, self.resid), max(self.rmax, self.resid)
            self._pos += SAMPLES_PER_FRAME * TICKS // self.rate
        else:
            self.rebases += 1
            self.needs_anchor = True
            return None
        self._last = audio_rtp
        return self._pos


class AudioTrack:
    """The D5' session rule and the silence fill (W-25 spec 5.5): the audio track is always present from the first IDR,
    real when the camera's 0x43 matches (rate, channels), digital silence otherwise, and silence fills any gap, so the
    muxer's audio PID never stalls. Every method returns the frames to write as (adts_frame, pts).

    D26: at every anchor point (the first real frame, after a gap, a video re-base or a clock re-base) a start window of
    `anchor_s` seconds of real frames is watched, not written (`window` drops), while the fill goes on; at its close the
    anchor is the least-late frame against the least-late picture of the window (arrival) or the shared epoch (shared).
    A real frame less than one frame after the last PTS written (real or silent) is dropped (`start` before the first
    real write after a close, `late` after), never shifted. Phases: fill (no window, or a window open), wait (closed, nothing real written yet),
    real."""

    def __init__(self, rate=C.AUDIO_RATE, channels=C.AUDIO_CHANNELS, clock=C.AUDIO_CLOCK, gap_s=C.AUDIO_GAP_S,
                 now=time.monotonic, anchor_s=C.AUDIO_ANCHOR_S, check_s=C.AUDIO_ANCHOR_CHECK_S):
        self._meta = (rate, channels)
        self._silent = adts_header(len(SILENT_AU[self._meta]), rate, channels) + SILENT_AU[self._meta]   # KeyError
        self._adts = lambda au: adts_header(len(au), rate, channels) + au
        self._frame = SAMPLES_PER_FRAME * TICKS // rate
        self._clock = AudioClock(rate, clock)
        self._gap_s, self._now, self._anchor_s, self._check_s = gap_s, now, anchor_s, check_s
        self.status = None
        self._started = False
        self._real = False                     # a real frame has been written this session
        self._mutated = False
        self._start_pts = None
        self._last_real_t = None
        self._video = None                     # (pts, rtp, t) of the latest access unit
        self._last_pts = None                  # the PTS of the last frame written, real or silent
        self._frames = self._silent_n = self._gaps = self._late_meta = self._windows = 0
        self._drops = Counter()
        self._phase = "fill"
        self._win = None                       # the open window, then its check period: t0, last, min_a, min_v
        self._base = None                      # the committed anchor: a frame's PTS is base + its position
        self._commit_t = None
        self._anchor_ms = 0.0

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

    # --- D26 ------------------------------------------------------------------------------------------------------
    def _estimate(self, w) -> int:
        return round(TICKS * (w["min_a"] - w["min_v"]))

    def _check(self) -> None:
        """D27 anchor_ms: the committed anchor against the same estimate over its window and check period."""
        if self._base is not None and self._clock.mode == "arrival":
            self._anchor_ms = max(self._anchor_ms, abs(self._base - self._estimate(self._win)) / 90)

    def _reopen(self) -> None:
        self._check()
        self._phase, self._win, self._base = "fill", None, None

    def _measuring(self, now: float) -> bool:
        return self._win is not None and (self._phase == "fill" or now - self._commit_t <= self._check_s)

    def on_video(self, pts: int, rtp_ts: int, rebased: bool):
        now = self._now()
        self._video = (pts, rtp_ts, now)
        if self._measuring(now):
            self._win["min_v"] = min(self._win["min_v"], now - pts / TICKS)
        if rebased:
            self._reopen()
        if not self._started:
            return []
        if self._phase == "fill":
            if self._win is not None and now - self._win["last"] > self._gap_s:
                self._win = None                   # the window's audio stopped: the next frame opens a new one
        elif now - (self._commit_t if self._phase == "wait" else self._last_real_t) > self._gap_s:
            self._gaps += 1
            self._reopen()
        if self._phase != "fill":
            return []
        nxt = self._start_pts if self._last_pts is None else self._last_pts + self._frame
        out = []
        while nxt <= pts:
            out.append((self._silent, nxt))
            self._last_pts = nxt
            nxt += self._frame
        self._silent_n += len(out)
        return out

    def on_audio(self, au: bytes, rtp_ts: int):
        if self.status != "on":
            self._drops["nometa"] += 1
            return []
        if self._video is None:
            self._drops["nometa"] += 1             # R4: audio before any video: counted in the end line's nometa
            return []
        now = self._now()
        vpts, vrtp, vt = self._video
        if self._phase == "fill" and self._win is None:
            self._clock.begin(rtp_ts)
            self._win = {"t0": now, "last": now, "min_a": float("inf"), "min_v": vt - vpts / TICKS}
            pos = 0
        else:
            pos = self._clock.pos(rtp_ts)
            if pos is None:                        # D23 re-base: this frame opens a new window
                self._reopen()
                return self.on_audio(au, rtp_ts)
        if self._measuring(now):
            self._win["min_a"] = min(self._win["min_a"], now - pos / TICKS)
        if self._phase == "fill":
            self._win["last"] = now
            if now - self._win["t0"] < self._anchor_s:
                self._drops["window"] += 1
                return []
            base = None
            if self._clock.mode == "shared":
                b = self._clock.shared_base(vpts, vrtp, rtp_ts)
                base = None if b is None else b - pos
            self._base = self._estimate(self._win) if base is None else base
            self._phase, self._commit_t = "wait", now
            self._windows += 1
        pts = self._base + pos
        if self._last_pts is not None and pts < self._last_pts + self._frame:
            self._drops["start" if self._phase == "wait" else "late"] += 1
            return []
        self._phase, self._real = "real", True
        self._last_real_t, self._last_pts = now, pts
        self._frames += 1
        return [(self._adts(au), pts)]

    def counters(self) -> dict:
        self._check()
        skew = 0
        if self._last_pts is not None and self._video is not None:
            skew = round((self._last_pts - self._video[0]) / 90)
        c = self._clock
        return {"frames": self._frames, "silent": self._silent_n, "gaps": self._gaps, "drops": dict(self._drops),
                "rebases": c.rebases, "late_meta": self._late_meta, "skew_ms": skew, "one": c.one, "zero": c.zero,
                "rmin": c.rmin, "rmax": c.rmax, "windows": self._windows, "anchor_ms": round(self._anchor_ms)}
