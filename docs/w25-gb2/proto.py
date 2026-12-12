"""Prototype of the proposed rule (NOT the build's code), a superset of audio.py's AudioClock.pts: a step that is a
whole number of frames within +-1 ms is taken as today; a step that is NOT is taken as exactly one frame (5760 ticks)
while the camera's timestamps stay within half a frame (TOL samples) of the frames counted since the anchor (the
residual); anything else re-bases as today."""
from ezviz_source import audio as A
from ezviz_source.aac import SAMPLES_PER_FRAME as F
TOL = F // 2
class FrameClock(A.AudioClock):
    def anchor(self, *a, **k):
        super().anchor(*a, **k)
        self._resid = 0
    def pts(self, audio_rtp):
        if self._pts is None:
            return None
        step = (audio_rtp - self._last) % 2**32
        if step == 0:
            return self._pts
        jitter = self.rate // 1000
        r = step % F
        if step >= F - jitter and min(r, F - r) <= jitter and step <= A.SOCKET_TIMEOUT_S * self.rate:
            self._pts += round(step * A.TICKS / self.rate)          # today's branch, unchanged
        elif abs(self._resid + step - F) <= TOL:
            self._resid += step - F                                  # the new branch: one frame, residual kept
            self._pts += F * A.TICKS // self.rate
        else:
            self.rebases += 1
            self.needs_anchor = True
            self._pts += round(F * A.TICKS / self.rate)
        self._last = audio_rtp
        return self._pts
def install():
    A.AudioClock = FrameClock
