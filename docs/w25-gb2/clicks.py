"""clicks.py V.txt A.txt: every white frame (YAVG > 200) and every click (peak > -6 dB) in an ffmpeg metadata=print
file, grouped (events within 0.5 s are one), and each white frame's nearest click: "white_s click_s offset_ms"."""
import re, sys
def events(path, key, thr):
    t, out = None, []
    for ln in open(path):
        m = re.search(r"pts_time:([\d.]+)", ln)
        if m: t = float(m.group(1)); continue
        if ln.startswith(key + "="):
            v = ln.split("=", 1)[1].strip()
            try: v = float(v)
            except ValueError: continue
            if v > thr and (not out or t - out[-1] > 0.5): out.append(t)
    return out
w = events(sys.argv[1], "lavfi.signalstats.YAVG", 200); c = events(sys.argv[2], "lavfi.astats.Overall.Peak_level", -6)
for x in w:
    y = min(c, key=lambda y: abs(y - x)) if c else None
    print("white %.3f click %s offset %s" % (x, "-" if y is None else "%.3f" % y, "-" if y is None else "%+.0f ms" % ((y - x) * 1000)))
