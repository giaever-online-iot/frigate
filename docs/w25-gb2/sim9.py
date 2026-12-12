"""Spec rev 9: the start rule against the built AudioTrack (c21b3db) and the prototypes (proto.py = D23 only,
proto9.py = D23 + start window). argv: the repo's spike/ezviz path.
Scenarios (180 s unless named; video every 40 ms, audio every 64 ms, arrival jitter +-8 ms, seeded):
  alate:L  the audio due before T0+L is held and arrives as an in-order burst at T0+L (A6's RV8_FIRST_LATE model)
  vlate:L  the same for the video
  stall    all media held 0.5 s from 10.045 s of every 20 s (GB2's hold)
  gap      no audio from 20 to 22 s
lip-sync = written PTS - the frame's true capture instant (ms): median and largest |.| over 5-50 s."""
import random, statistics, sys
sys.path.insert(0, sys.argv[1]); sys.path.insert(0, ".")
from ezviz_source import audio as A
from shapes import SHAPES
import proto, proto9
BUILT = A.AudioTrack
SH = dict(SHAPES)

def run(f, track, scen, mode, seconds=60, jit=0.008, seed=7):
    rnd = random.Random(seed)
    clock = {"t": 0.0}
    tr = track(rate=16000, channels=1, clock=mode, now=lambda: clock["t"])
    V0, T0 = 123456789, 0.9
    kind, _, arg = scen.partition(":")
    L = float(arg) if arg else 0.0
    if kind == "jit": jit = L
    def hold(c, a, stream):
        if kind == "alate" and stream == 1 and c < T0 + L: a = max(a, T0 + L)
        if kind == "vlate" and stream == 0 and c < T0 + L: a = max(a, T0 + L)
        if kind == "stall":
            s = (c - T0) % 20.0
            if 10.045 <= s < 10.545: a = max(a, c - s + 10.545)
        return a
    ev, prev = [], {0: 0.0, 1: 0.0}
    for i in range(int(seconds / 0.040)):
        c = T0 + i * 0.040; a = hold(c, c + rnd.uniform(0, jit), 0); a = max(a, prev[0] + 1e-4); prev[0] = a
        ev.append((a, 0, i))
    for k in range(int(seconds / 0.064)):
        c = T0 + 0.03 + k * 0.064
        if kind == "gap" and 20 <= c < 22: continue
        if kind == "lost" and k == 300: continue
        a = hold(c, c + rnd.uniform(0, jit), 1); a = max(a, prev[1] + 1e-4); prev[1] = a
        ev.append((a, 1, k))
    out, started = [], False
    for t, knd, x in sorted(ev):
        clock["t"] = t
        if knd == 0:
            pts = 90000 + 3600 * x
            if not started:
                tr.start((16000, 1), pts); started = True
            out += [(p, "s", None) for fr, p in tr.on_video(pts, (V0 + 3600 * x) % 2**32, False)]
        else:
            out += [(p, "r", x) for fr, p in tr.on_audio(b"\x00" * 512, f(x))]
    pts_all = [p for p, _, _ in out]
    mono = all(b > a for a, b in zip(pts_all, pts_all[1:]))
    real = [(p, x) for p, kk, x in out if kk == "r"]
    err = [((p - (90000 + (0.03 + 0.064 * x) * 90000)) / 90, x) for p, x in real]
    win = [e for e, x in err if 5 <= 0.064 * x < 50]
    c = tr.counters()
    first_real = 0.03 + 0.064 * real[0][1] if real else None
    extra = "" if "anchor_ms" not in c else f" one={c['one']} r=[{c['rmin']},{c['rmax']}] windows={c['windows']} anchor_ms={c['anchor_ms']}"
    return (f"lip med={statistics.median(win):6.1f} max|.|={max(abs(e) for e in win):6.1f} ms  first_real@{first_real:5.2f}s "
            f"rebases={c['rebases']} drops={dict((k, v) for k, v in c['drops'].items() if v)} mono={mono}{extra}")

tracks = {"built": BUILT, "D23": None, "win1-audio": proto9.install(1.0, "audio"),
          "win0.5-two": proto9.install(0.5, "two"), "win1-two": proto9.install(1.0, "two"), "win2-two": proto9.install(2.0, "two")}
def d23_track():
    A.AudioClock = proto.FrameClock
    return BUILT
scens = sys.argv[2].split(",") if len(sys.argv) > 2 else ["none", "alate:0.142", "alate:0.255", "vlate:0.255", "jit:0.040", "stall", "gap", "lost"]
for scen in scens:
    for shape in ("1024", "tick10"):
        for mode in ("arrival", "shared"):
            if mode == "shared" and shape == "tick10": continue
            for name, tk in tracks.items():
                orig = A.AudioClock
                if name == "D23": tk = d23_track()
                try:
                    r = run(SH[shape], tk, scen, mode)
                finally:
                    A.AudioClock = orig
                print(f"{scen:12s} {shape:6s} {mode:7s} {name:10s} {r}")
