"""The audio clock: one AAC frame's RTP timestamp to a 90 kHz PTS on the video's timeline (W-25 spec 5.2, D4). Stdlib only.

The shared anchor is pyEzvizApi 2.0.0's shared_rtp_clock_offsets (rtp_timing.py:142-168), rounding included; the library
raises when the two clocks are further apart than its bound, a session must not end for audio (D6), so that anchor
falls back to arrival time and is counted.
"""
from .aac import SAMPLES_PER_FRAME
from .constants import SOCKET_TIMEOUT_S

MODES = ("shared", "arrival")
TICKS = 90000                  # the PTS clock
SHARED_BOUND = 720000          # rtp_timing.py: the largest accepted offset, in the library's units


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
        self.rebases = 0
        self.fallbacks = 0
        self.needs_anchor = True
        self._pts = None
        self._last = 0

    def anchor(self, video_pts: int, video_rtp: int, video_t: float, audio_rtp: int, now: float) -> None:
        base = None
        if self.mode == "shared":
            d = ((self._num * audio_rtp - self._den * video_rtp + 2**31) % 2**32) - 2**31
            if abs(d) > SHARED_BOUND:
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
