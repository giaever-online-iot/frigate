"""Spec rev 9 prototype (scratch, NOT the build's code): D23's frame-count clock plus the start window (D26) and the
no-snap rule, on top of the built AudioTrack (c21b3db).

- Every anchor (the session's first, after a gap, after a clock re-base, after a video re-base) opens a WINDOW of
  WIN_S seconds. Real frames in it are counted (their D23 position `rel` since the window's first frame) and dropped
  (`window`); the silence fill goes on. At the window's end the base is
    arrival: round(90000 * (min_k(t_a,k - rel_k/90000) - min_j(t_v,j - vpts_j/90000)))   (EST="two": the least-late
             audio frame against the least-late picture, both over the window), or the reviewer's direction
             EST="audio": min_k(vpts_latest + (t_a,k - t_v,latest)*90000 - rel_k);
    shared:  the built shared formula on the frame that closes the window, minus its rel (its fallback is arrival's).
- After the commit the fill stops; a real frame at or behind the last PTS written is DROPPED (`start` before the first
  real write, `late` after), never snapped forward.
- Counters: one (D23 one-frame steps), zero (steps of 0), rmin/rmax (the residual, samples), windows, anchor_ms (the
  largest |committed base - the same estimator over the window plus the first CHECK_S seconds after the commit|, ms).
"""
import sys

if __name__.endswith(".audio"):
    A = sys.modules[__name__]                     # appended into audio.py by patch_proto9.py
else:
    from ezviz_source import audio as A
F = A.SAMPLES_PER_FRAME
TICKS = A.TICKS
_BuiltTrack = A.AudioTrack


class FrameClock(A.AudioClock):
    """D23 on a window-relative position: start(rtp) sets rel 0; pts(rtp) returns rel or sets needs_anchor."""

    def start(self, audio_rtp):
        self._pts, self._last, self.needs_anchor, self._resid = 0, audio_rtp, False, 0
        for k in ("one", "rmin", "rmax", "zero"):
            setattr(self, k, getattr(self, k, 0))

    def pts(self, audio_rtp):
        step = (audio_rtp - self._last) % 2**32
        if step == 0:
            self.zero += 1
            return self._pts
        jitter = self.rate // 1000
        r = step % F
        if step >= F - jitter and min(r, F - r) <= jitter and step <= A.SOCKET_TIMEOUT_S * self.rate:
            self._pts += round(step * TICKS / self.rate)
        elif abs(self._resid + step - F) <= F // 2:
            self._resid += step - F
            self.one += 1
            self.rmin, self.rmax = min(self.rmin, self._resid), max(self.rmax, self._resid)
            self._pts += F * TICKS // self.rate
        else:
            self.rebases += 1
            self.needs_anchor = True
        self._last = audio_rtp
        return self._pts


class WindowTrack(_BuiltTrack):
    WIN_S, EST, CHECK_S = 1.0, "two", 10.0

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._fc = FrameClock(self._meta[0], self._clock.mode)
        self._fc.start(0)
        self._phase = "fill"            # fill: no window yet or window open | wait: committed, no real write yet | real
        self._win = None                # the open window, then the check period after the commit
        self._base = None
        self._commit_t = None
        self.windows = 0
        self.anchor_ms = 0.0

    def _est(self, w):
        if self.EST == "audio":
            return None if w["min_e"] == float("inf") else round(w["min_e"])
        if w["min_a"] == float("inf") or w["min_v"] == float("inf"):
            return None
        return round(TICKS * (w["min_a"] - w["min_v"]))

    def _check(self):
        if self._win is not None and self._base is not None and self._clock.mode == "arrival":
            best = self._est(self._win)
            if best is not None:
                self.anchor_ms = max(self.anchor_ms, abs(self._base - best) / 90)

    def _reopen(self):
        self._check()
        self._phase, self._win, self._base = "fill", None, None

    def _fill_to(self, pts):
        nxt = self._start_pts if self._last_pts is None else self._last_pts + self._frame
        out = []
        while nxt <= pts:
            out.append((self._silent, nxt))
            self._last_pts = nxt
            nxt += self._frame
        self._silent_n += len(out)
        return out

    def _in_check(self, now):
        return self._phase == "fill" or now - self._commit_t <= self.CHECK_S

    def on_video(self, pts, rtp_ts, rebased):
        now = self._now()
        self._video = (pts, rtp_ts, now)
        if self._win is not None and self._in_check(now):
            self._win["min_v"] = min(self._win["min_v"], now - pts / TICKS)
        if rebased:
            self._reopen()
        if not self._started:
            return []
        if self._phase != "fill":
            last = self._commit_t if self._phase == "wait" else self._last_real_t
            if now - last > self._gap_s:
                self._gaps += 1
                self._reopen()
        return self._fill_to(pts) if self._phase == "fill" else []

    def on_audio(self, au, rtp_ts):
        if self.status != "on" or self._video is None:
            self._drops["nometa"] += 1
            return []
        now = self._now()
        vpts, vrtp, vt = self._video
        if self._phase == "fill" and self._win is None:
            self._fc.start(rtp_ts)
            self.windows += 1
            self._win = {"t0": now, "min_a": float("inf"), "min_v": vt - vpts / TICKS, "min_e": float("inf")}
            rel = 0                                       # the window's first frame: position 0, no step to count
        else:
            rel = self._fc.pts(rtp_ts)
        if self._fc.needs_anchor:
            self._reopen()
            return self.on_audio(au, rtp_ts)
        w = self._win
        if self._in_check(now):
            w["min_a"] = min(w["min_a"], now - rel / TICKS)
            w["min_e"] = min(w["min_e"], vpts + (now - vt) * TICKS - rel)
        if self._phase == "fill":
            if now - w["t0"] < self.WIN_S:
                self._drops["window"] += 1
                return []
            base = None
            if self._clock.mode == "shared":
                fb = self._clock.fallbacks
                self._clock.anchor(vpts, vrtp, vt, rtp_ts, now)   # the built shared formula for this frame ...
                if self._clock.fallbacks == fb:
                    base = self._clock._pts - rel                  # ... back to rel 0
            self._base = self._est(w) if base is None else base
            self._phase, self._commit_t = "wait", now
        pts = self._base + rel
        if self._last_pts is not None and pts < self._last_pts + self._frame:
            self._drops["start" if self._phase == "wait" else "late"] += 1
            return []
        self._phase, self._real, self._in_gap = "real", True, False
        self._last_real_t, self._last_pts = now, pts
        self._frames += 1
        return [(self._adts(au), pts)]

    def counters(self):
        self._check()
        c = super().counters()
        c["rebases"] = self._fc.rebases
        c |= {"one": self._fc.one, "zero": self._fc.zero, "rmin": self._fc.rmin, "rmax": self._fc.rmax,
              "windows": self.windows, "anchor_ms": round(self.anchor_ms)}
        return c


def install(win_s=1.0, est="two"):
    class T(WindowTrack):
        WIN_S, EST = win_s, est
    A.AudioTrack = T
    return T
