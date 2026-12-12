"""Replay cam2-candidate timestamp shapes through the probe's real AudioDiag (tests/ezviz/probe.py at the w25-gb tree).
argv: repo. 2800 AUs at 64 ms, arrival jitter +-8 ms (seeded), video every 40 ms (RTP 3600), an IDR every 2 s."""
import importlib.util, json, random, sys, tempfile
repo = sys.argv[1]
sys.path.insert(0, repo + "/tests/ezviz"); sys.path.insert(0, ".")
import fixtures
from fixtures import desc43, rfc3640, rtp_body, tlvs
from shapes import SHAPES
spec = importlib.util.spec_from_file_location("p", repo + "/tests/ezviz/probe.py"); probe = importlib.util.module_from_spec(spec); spec.loader.exec_module(probe)
ff = fixtures.real_ffmpeg()
with tempfile.TemporaryDirectory() as tmp:
    tone = fixtures.aac_tone(ff, tmp, seconds=12)
V0 = 123456789
for name, f in SHAPES.items():
    rnd = random.Random(7)
    d = probe.AudioDiag(ff)
    d.packet(0.0, rtp_body(112, 1, 0, b"", ext=tlvs(desc43(16000, 1))), reasm_desc={})
    ev = [(0.9 + i * 0.040, 0, i) for i in range(int(180 / 0.040))]
    ev += [(0.93 + k * 0.064 + rnd.uniform(-0.008, 0.008), 1, k) for k in range(2800)]
    for t, kind, x in sorted(ev):
        if kind == 0:
            d.video(t, rtp_ts=(V0 + 3600 * x) % 2**32, idr=x % 50 == 0)
        else:
            d.packet(t, rtp_body(104, (x + 2) % 65536, f(x), rfc3640(tone[x % len(tone)])), reasm_desc={})
    r = d.result()
    print(f"{name:7s} steps={json.dumps(r['steps'])} skew720={json.dumps(r['skew720'])} clock={r['chosen']['clock']} decode_err={r['decode']['errors']}")
