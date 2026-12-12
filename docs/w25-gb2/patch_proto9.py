"""Append proto9.py (the rev 9 start window, D23 and no-snap; scratch, never committed) to audio.py in this tree."""
import sys
src = open(sys.argv[1]).read()
p = "spike/ezviz/ezviz_source/audio.py"; s = open(p).read()
assert "PROTO9" not in s
s += "\n\n# ---- PROTO9 (scratch) ----\n" + src.split('"""', 2)[2] + """
_T9 = install(1.0, "two")
_c9 = _T9.counters
def _counters9(self):
    c = _c9(self)
    print("proto9-counters " + " ".join(f"{k}={v}" for k, v in c.items()), file=sys.stderr, flush=True)
    return c
_T9.counters = _counters9
AudioTrack = _T9
"""
open(p, "w").write(s)
