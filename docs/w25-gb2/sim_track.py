"""Drive the built helper's AudioTrack (spike/ezviz/ezviz_source/audio.py, unchanged) with cam2-candidate timestamps,
in each AUDIO_CLOCK mode. 180 s; video every 40 ms (PTS = 90 kHz RTP-mode), audio AU every 64 ms with arrival jitter
+-8 ms (seeded); the AU's true capture instant gives its ideal PTS. Reports what the helper writes."""
import random, statistics, sys
sys.path.insert(0, ".")
from collections import Counter
from ezviz_source import audio as A
from shapes import SHAPES
mods = sys.argv[1:] or []
def run(name, f, mode, seconds=180, jit=0.008, seed=7):
    rnd = random.Random(seed)
    clock = {"t": 0.0}
    tr = A.AudioTrack(rate=16000, channels=1, clock=mode, now=lambda: clock["t"])
    V0, T0 = 123456789, 0.9
    ev = [(T0 + i * 0.040, 0, i) for i in range(int(seconds / 0.040))]
    ev += [(T0 + 0.03 + k * 0.064 + rnd.uniform(-jit, jit), 1, k) for k in range(int(seconds / 0.064))]
    out = []          # (pts, kind, k)
    started = False
    for t, kind, x in sorted(ev):
        clock["t"] = t
        if kind == 0:
            pts = 90000 + 3600 * x
            if not started:
                tr.start((16000, 1), pts); started = True
            for fr, p in tr.on_video(pts, (V0 + 3600 * x) % 2**32, False):
                out.append((p, "s", None))
        else:
            for fr, p in tr.on_audio(b"\x00" * 512, f(x)):
                out.append((p, "r", x))
    pts = [p for p, _, _ in out]
    d = Counter(b - a for a, b in zip(pts, pts[1:]))
    exact = d.get(5760, 0)
    real = [(p, x) for p, kk, x in out if kk == "r"]
    err = [(p - (90000 + (0.03 + 0.064 * x) * 90000)) / 90 for p, x in real]   # ms vs the true capture instant
    c = tr.counters()
    gaps = sum(n for s, n in d.items() if s > 5760)
    span = (pts[-1] - pts[0]) / 90000 if pts else 0
    return (f"{name:7s} {mode:7s} real={c['frames']:5d} silent={c['silent']:4d} drops={c['drops']} rebases={c['rebases']:5d} "
            f"fallbacks={tr._clock.fallbacks:5d} steps==5760:{exact}/{len(pts)-1} gaps>5760:{gaps} max_step_ms={max(d)/90:.1f} "
            f"lipsync_ms(med/p99abs)={statistics.median(err):.1f}/{sorted(abs(e) for e in err)[int(.99*len(err))]:.1f} "
            f"timeline_s={span:.2f} skew_ms={c['skew_ms']}")
for name in ("1024", "tick10", "alt40", "pair", "90k"):
    for mode in ("shared", "arrival"):
        print(run(name, SHAPES[name], mode))
