"""W-38 spec §5.4 / D6 / D7: replay drop patterns against the login policy, with and without the flap ladder.

Usage (from the repo root; the cam1 ledger copied off the hub read-only into a scratch dir, never into the repo):
    python3 -I -B docs/w38/replay.py <cam1.ledger> <cam2.ledger>
It uses the repo's own `policy.decide` and `Limits` unchanged. Until the build lands, the flap ladder exists only here,
as a wrapper that takes the later of `decide`'s answer and the flap wait; the build puts the same rule inside `decide`
and pins it with tests (spec §7). Prints percentages, counts and seconds only.

Two models of the camera:
- drop times: the camera drops a live session at fixed wall times; an attempt less than OUTAGE_S after a drop fails
  `net_fail` (the camera does not answer, findings E1); otherwise the start takes START_S and the session lives until
  the next drop.
- session lengths: the camera is always reachable, and each session follows a repeating pattern of lengths: an integer
  is seconds of video after `published`, F a start that logs in and then fails (`session_end` in P2 after FAIL_S), N a
  login that does not connect (`net_fail` after NET_S).
Every attempt goes RETRY_S after the first moment the policy allows it.
"""
import bisect
import collections
import itertools
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "spike", "ezviz"))
sys.path.insert(0, HERE)
from ezviz_source import constants as C  # noqa: E402
from ezviz_source import policy  # noqa: E402
from ezviz_source.limits import Limits  # noqa: E402
import analyse as A  # noqa: E402

OUTAGE_S, START_S, RETRY_S, FAIL_S, NET_S = 30.0, 7.0, 5.0, 12.0, 3.5

# The flap ladder, rev 2 (spec D6): constants as the build adds them to constants.py.
FLAP_SHORT_S = 300.0
FLAP_S = (60.0, 120.0, 300.0, 600.0)


def short_live(s):
    """A short live session: it published, and a camera-side end (T-END rung) came less than FLAP_SHORT_S later."""
    return (s["end"] is not None and s["published"] is not None and policy._effect(s) == "rung"
            and s["end"]["t"] - s["published"] < FLAP_SHORT_S)


def wasted(s):
    """A login that gave less than FLAP_SHORT_S of video before a camera-side end: a short live session or a failed
    start (P1 or P2, T-END rung). `stop`, `unknown_end` and `auth_fail` are never wasted logins here."""
    return (s["end"] is not None and policy._effect(s) == "rung"
            and (s["published"] is None or s["end"]["t"] - s["published"] < FLAP_SHORT_S))


def flap_end_rev2(recs):
    """Rev 2 (spec D6): only after a short live session, wait FLAP_S[u-1] from its end, where u counts the wasted
    logins (short live sessions and failed starts) whose attempt lies in the WINDOW_S up to that end. A long session
    does not reset u; only time does. After a failed start the main ladder alone applies, as today."""
    cut = max((i for i, r in enumerate(recs) if r["ev"] == "unlatch"), default=-1)
    sess = policy._split(recs[cut + 1:])
    if not sess or not short_live(sess[-1]):
        return 0.0
    e = sess[-1]["end"]["t"]
    u = sum(1 for s in sess if wasted(s) and e - C.WINDOW_S < s["a"] <= e)
    return e + FLAP_S[min(u, len(FLAP_S)) - 1]


def flap_end_rev1(recs):
    """Rev 1 (the reviewed text): consecutive short live sessions; failed starts skipped; a long one resets the run."""
    cut = max((i for i, r in enumerate(recs) if r["ev"] == "unlatch"), default=-1)
    sess = policy._split(recs[cut + 1:])
    f, last_end, prev_a = 0, None, None
    for s in sess:
        if s["end"] is None:
            continue
        if prev_a is not None and s["a"] - prev_a >= C.LADDER_RESET_IDLE_S:
            f, last_end = 0, None
        prev_a = s["a"]
        if s["published"] is None or s["end"]["ev"] in ("stop", "unknown_end"):
            continue
        if policy._effect(s) == "rung" and s["end"]["t"] - s["published"] < FLAP_SHORT_S:
            f, last_end = f + 1, s["end"]["t"]
        else:
            f, last_end = 0, None
    return 0.0 if not f else last_end + FLAP_S[min(f, len(FLAP_S)) - 1]


def allowed_at(recs, t, ceiling, flap):
    d = policy.decide(recs, t, latch_file=False, limits=Limits(ceiling, "file"))
    na = max(d.next_allowed, flap(recs) if flap else 0.0)
    return na


class Run:
    def __init__(self):
        self.recs, self.att, self.up, self.dark_from, self.dark_max = [], [], 0.0, None, 0.0

    def attempt(self, t):
        self.recs.append({"t": t, "ev": "attempt"})
        self.att.append(t)

    def video(self, t0, t1):
        if self.dark_from is not None:
            self.dark_max = max(self.dark_max, t0 - self.dark_from)
        self.up += t1 - t0
        self.dark_from = t1

    def result(self, t0, t1):
        if self.dark_from is not None:
            self.dark_max = max(self.dark_max, t1 - self.dark_from)
        mx = max((sum(1 for b in self.att if a <= b < a + 3600) for a in self.att), default=0)
        return 100.0 * self.up / (t1 - t0), len(self.att), mx, self.dark_max


def by_drops(drops, t0, t1, ceiling, flap):
    ev, r, t = sorted(drops), Run(), t0
    r.dark_from = t0
    while t < t1:
        na = allowed_at(r.recs, t, ceiling, flap)
        if na > t:
            t = na + RETRY_S
            continue
        r.attempt(t)
        i = bisect.bisect_right(ev, t) - 1
        if i >= 0 and t - ev[i] < OUTAGE_S:
            t += NET_S
            r.recs.append({"t": t, "ev": "net_fail"})
            continue
        r.recs.append({"t": t + 1, "ev": "login_ok"})
        j = bisect.bisect_right(ev, t)
        nxt = ev[j] if j < len(ev) else t1
        if nxt < t + START_S:
            t = nxt
            r.recs.append({"t": t, "ev": "session_end"})
            continue
        r.recs.append({"t": t + START_S, "ev": "published"})
        end = min(nxt, t1)
        r.video(t + START_S, end)
        t = end
        r.recs.append({"t": t, "ev": "session_end"})
    return r.result(t0, t1)


def by_lengths(pattern, hours, ceiling, flap):
    r, t, t1, k = Run(), 0.0, hours * 3600.0, 0
    r.dark_from = 0.0
    while t < t1:
        na = allowed_at(r.recs, t, ceiling, flap)
        if na > t:
            t = na + RETRY_S
            continue
        r.attempt(t)
        p = pattern[k % len(pattern)]
        k += 1
        if p == "N":
            t += NET_S
            r.recs.append({"t": t, "ev": "net_fail"})
            continue
        r.recs.append({"t": t + 1, "ev": "login_ok"})
        if p == "F":
            t += FAIL_S
            r.recs.append({"t": t, "ev": "session_end"})
            continue
        r.recs.append({"t": t + START_S, "ev": "published"})
        r.video(t + START_S, t + START_S + p)
        t += START_S + p
        r.recs.append({"t": t, "ev": "session_end"})
    return r.result(0.0, t1)


def spell(seed):
    rnd, t, e = random.Random(seed), 0.0, []
    while t < 3.5 * 3600:
        t += rnd.uniform(60, 240)
        e.append(t)
    return e


VARIANTS = [("ceiling 3, no flap ladder (the hub today)", 3, None),
            ("ceiling 60, no flap ladder (the code default)", 60, None),
            ("rev 1 flap ladder, ceiling 12", 12, flap_end_rev1),
            ("rev 1 flap ladder, ceiling 60", 60, flap_end_rev1),
            ("rev 2 flap ladder, ceiling 3", 3, flap_end_rev2),
            ("rev 2 flap ladder, ceiling 6", 6, flap_end_rev2),
            ("rev 2 flap ladder, ceiling 12", 12, flap_end_rev2),
            ("rev 2 flap ladder, ceiling 60", 60, flap_end_rev2)]
NAMED = [(300, 1), (305, 1, 1), (299,), (300,), (300, "F"), (1,), ("F",), (44, "N")]
SEARCH = ["N", "F", 1, 44, 150, 299, 300, 305, 400, 600, 900]


def main(p1, p2):
    c1 = A.sessions(A.load(p1))
    # The window: cam1's return at 13:38Z to the copy's moment, read as the last record in either ledger (cam1 was
    # streaming then, in a session with no end record yet).
    a, b = A.T("2026-12-20T13:38:00Z"), max(r["t"] for r in A.load(p1) + A.load(p2))
    real = [s["end"]["t"] for s in c1 if s["end"] and a <= s["a"] < b and A.phase(s) == "P3"
            and not s["end"].get("syn") and policy._effect({**s, "end": s["end"]}) == "rung"]
    real += [s["a"] - 1 for s in c1 if s["end"] and a <= s["a"] < b and s["end"]["ev"] == "net_fail"]
    meas = sum(min(s["end"]["t"] if s["end"] else b, b) - s["published"] for s in c1
               if s["published"] and a <= s["published"] < b)
    print("[R0] cam1 12-20 13:38-%s: %d drops in the model; measured video up %.1f %% (published -> end, the open "
          "session counted to the window's end)" % (A.fmt(b)[6:], len(real), 100.0 * meas / (b - a)))
    print("[R1] cam1 12-20 (the same window), drop-time model: video up / attempts / most attempts in any hour / longest dark")
    for name, c, fl in VARIANTS:
        up, n, mx, dk = by_drops(real, a, b, c, fl)
        print("   %-48s up %5.1f %%  attempts %3d  max/h %2d  longest dark %5d s" % (name, up, n, mx, dk))
    print("[R2] 12-12-like spell (a drop every 60-240 s of wall time for 3.5 h), seeds 1-5: up range, max/h range")
    for name, c, fl in VARIANTS:
        rs = [by_drops(spell(sd), 0.0, 3.5 * 3600, c, fl) for sd in range(1, 6)]
        print("   %-48s up %4.1f-%4.1f %%  max/h %2d-%2d" % (name, min(x[0] for x in rs), max(x[0] for x in rs),
                                                           min(x[2] for x in rs), max(x[2] for x in rs)))
    print("[R3] regular drops for 24 h, drop-time model: up / max/h / longest dark")
    for m in (10, 30):
        ev = [i * m * 60.0 + 30 for i in range(int(24 * 60 / m))]
        for name, c, fl in VARIANTS:
            up, n, mx, dk = by_drops(ev, 0.0, 86400.0, c, fl)
            print("   every %2d min  %-48s up %5.1f %%  max/h %2d  longest dark %5d s" % (m, name, up, mx, dk))
    print("[R4] session-length patterns for 4 h (always reachable): max/h, up")
    for pat in NAMED:
        row = []
        for name, c, fl in VARIANTS:
            up, n, mx, dk = by_lengths(pat, 4, c, fl)
            row.append("%d (%.0f%%)" % (mx, up))
        print("   %-14s %s" % ("-".join(map(str, pat)), " | ".join(row)))
    print("   columns: " + " | ".join(v[0] for v in VARIANTS))
    print("[R5] worst case over every repeating pattern of 1-4 elements from %s, 4 h each: max/h and its pattern"
          % "-".join(map(str, SEARCH)))
    pats = [p for k in (1, 2, 3, 4) for p in itertools.product(SEARCH, repeat=k)]
    for name, c, fl in VARIANTS:
        if c in (3, 6) or (fl is flap_end_rev1 and c == 12):
            continue
        worst = collections.Counter()
        for pat in pats:
            worst[pat] = by_lengths(pat, 4, c, fl)[2]
        top = worst.most_common(1)[0]
        n_at = sum(1 for v in worst.values() if v == top[1])
        print("   %-48s worst %2d/h (%s; %d of %d patterns reach it)" % (name, top[1], "-".join(map(str, top[0])),
                                                                         n_at, len(pats)))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: replay.py <cam1.ledger> <cam2.ledger>")
    main(sys.argv[1], sys.argv[2])
