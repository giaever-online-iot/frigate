"""As sim_track.py, plus network stalls: every 20 s the AUs of 0.5 s are held and then arrive together (TCP), so the
arrival of those AUs is late by up to 0.5 s. Prints the lip-sync error (written PTS - true capture instant) at the end."""
import random, statistics, sys
sys.path.insert(0, ".")
from collections import Counter
from ezviz_source import audio as A
from shapes import SHAPES
import proto
if "proto" in sys.argv: proto.install()
def run(name, f, mode, seconds=180, jit=0.008, seed=7, stall="nostall" not in sys.argv):
    rnd = random.Random(seed)
    clock = {"t": 0.0}
    tr = A.AudioTrack(rate=16000, channels=1, clock=mode, now=lambda: clock["t"])
    V0, T0 = 123456789, 0.9
    def arr(c):            # arrival of something captured at c: jitter, and held through a stall window
        a = c + rnd.uniform(-jit, jit)
        if stall:
            s = (c - T0) % 20.0
            if 10.0 <= s < 10.5: a = max(a, c - s + 10.5 + 0.001)
        return a
    ev = [(arr(T0 + i * 0.040), 0, i) for i in range(int(seconds / 0.040))]
    ev += [(arr(T0 + 0.03 + k * 0.064), 1, k) for k in range(int(seconds / 0.064))]
    out, started, vlast = [], False, -1
    for t, kind, x in sorted(ev):
        clock["t"] = t
        if kind == 0:
            if x <= vlast: continue
            vlast = x
            pts = 90000 + 3600 * x
            if not started:
                tr.start((16000, 1), pts); started = True
            out += [(p, "s", None) for fr, p in tr.on_video(pts, (V0 + 3600 * x) % 2**32, False)]
        else:
            out += [(p, "r", x) for fr, p in tr.on_audio(b"\x00" * 512, f(x))]
    pts = [p for p, _, _ in out]
    d = Counter(b - a for a, b in zip(pts, pts[1:]))
    real = [(p, x) for p, kk, x in out if kk == "r"]
    err = [(p - (90000 + (0.03 + 0.064 * x) * 90000)) / 90 for p, x in real]
    c = tr.counters()
    q = lambda lo: statistics.median([e for (p, x), e in zip(real, err) if lo <= 0.064 * x < lo + 5] or [float("nan")])
    return (f"{name:6s} {mode:7s} real={c['frames']:4d} silent={c['silent']:3d} drops={c['drops']} rebases={c['rebases']:4d} "
            f"exact={d.get(5760,0)}/{len(pts)-1} gaps>1fr={sum(n for s,n in d.items() if s>5760)} "
            f"lipsync_ms med@0-5s={q(0):.0f} @85-90s={q(85):.0f} @170-175s={q(170):.0f} max={max(err):.0f}")
for name in ("1024", "tick10", "alt40", "pair", "90k"):
    for mode in ("shared", "arrival"):
        print(run(name, SHAPES[name], mode))
