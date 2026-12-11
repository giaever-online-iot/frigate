"""Apply the prototype rule (scratch, never committed) to audio.py's AudioClock in this tree."""
p = "spike/ezviz/ezviz_source/audio.py"; s = open(p).read()
old = """        if step >= SAMPLES_PER_FRAME - jitter and min(r, SAMPLES_PER_FRAME - r) <= jitter \\
                and step <= SOCKET_TIMEOUT_S * self.rate:
            self._pts += round(step * TICKS / self.rate)
        else:"""
new = """        if step >= SAMPLES_PER_FRAME - jitter and min(r, SAMPLES_PER_FRAME - r) <= jitter \\
                and step <= SOCKET_TIMEOUT_S * self.rate:
            self._pts += round(step * TICKS / self.rate)
        elif abs(getattr(self, "_resid", 0) + step - SAMPLES_PER_FRAME) <= SAMPLES_PER_FRAME // 2:   # PROTO
            self._resid = getattr(self, "_resid", 0) + step - SAMPLES_PER_FRAME
            self._pts += SAMPLES_PER_FRAME * TICKS // self.rate
        else:"""
assert s.count(old) == 1; s = s.replace(old, new)
old2 = "        self._pts, self._last, self.needs_anchor = base, audio_rtp, False\n"
assert s.count(old2) == 1; s = s.replace(old2, old2 + "        self._resid = 0                                                                    # PROTO\n")
open(p, "w").write(s)
