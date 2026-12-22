"""W-38 findings: every count in docs/w38-findings.md, from copies of the two hub ledgers. Stdlib + the repo's policy.

Usage (from the repo root, ledgers copied off the hub read-only into a scratch dir, never into the repo):
    python3 -I -B docs/w38/analyse.py <cam1.ledger> <cam2.ledger> [<journal extract>]
With the journal extract (`journalctl -o short-iso-precise`, read-only, kept in the scratch dir), it also prints [J]:
Frigate's "No frames received" watchdog lines inside each published session, and [K]: go2rtc's producer warnings
near each streaming end, and [L]: the E7 rule (W-38 spec §3) on the end records' `vid` and [J]'s watchdog.
Prints counts and times only: event names, whys, start-step names, seconds. No host, serial or login is in a ledger
(W-23 spec §4.3), and none is printed. The W-34 `st` timeline is used only to name the start step a session ended in.
"""
import collections
import datetime as dt
import json
import bisect
import os
import re
import statistics as stt
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "spike", "ezviz"))
from ezviz_source import policy  # noqa: E402
from ezviz_source.limits import Limits  # noqa: E402

UTC = dt.timezone.utc
ENDS = {"auth_fail", "net_fail", "session_end", "output_end", "stop", "start_timeout", "unknown_end", "protocol_fail"}
# W-34 D2: factory call 1 is the login socket, calls 2-11 the plan's 10 steps (library session.py:397-503).
STEPS = ["login", "control-0", "control-1", "control-2", "control-3", "control-4", "control-5",
         "control-111050", "play-login", "media", "keyframe", "lazy-reconnect"]


def T(s):
    return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC).timestamp()


def fmt(t):
    return dt.datetime.fromtimestamp(t, UTC).strftime("%m-%d %H:%M:%SZ")


DEPLOY = T("2026-12-18T23:10:00Z")
EXCL = {"cam1": [(T("2026-12-19T19:39:00Z"), T("2026-12-20T13:38:00Z"))],    # cause unknown (F5)
        "cam2": [(T("2026-12-19T12:53:00Z"), T("2026-12-20T13:28:00Z"))]}    # blocked in the router by mistake


def load(path):
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


def sessions(recs):
    out, cur = [], None
    for r in recs:
        ev = r["ev"]
        if ev == "attempt":
            cur = {"a": r["t"], "login_ok": None, "published": None, "end": None, "logout": None}
            out.append(cur)
        elif cur is None:
            continue
        elif ev == "logout":
            cur["logout"] = r
        elif cur["end"] is None:
            if ev == "login_ok" and cur["login_ok"] is None:
                cur["login_ok"] = r["t"]
            elif ev == "published" and cur["published"] is None:
                cur["published"] = r["t"]
            elif ev in ENDS:
                cur["end"] = r
    return out


def phase(s):
    return "P1" if s["login_ok"] is None else ("P2" if s["published"] is None else "P3")


def key(s):
    e = s["end"]
    if e is None:
        return "open"
    return e["ev"] + ("+" + e["why"] if isinstance(e.get("why"), str) else "") + (" (synthetic)" if e.get("syn") else "")


def step(st):
    """The start step a pre-publish session ended in (W-34 st): a step name only."""
    if not st:
        return "no st"
    c = st.get("c") or []
    if not c:
        return "before the login connect"
    k = len(c) - 1
    name = STEPS[k] if k < len(STEPS) else "call %d" % (k + 1)
    if c[-1][1] == -1:
        return name + " connect"
    if "pk" in st:
        return "after the first IDR" if "idr" in st else "after the first packet"
    if k == 0:
        return "login exchange"
    if name == "keyframe":
        return "keyframe read or first media read"
    return name + " read"


def inwin(cam, t, now):
    return DEPLOY <= t < now and not any(a <= t < b for a, b in EXCL[cam])


def live(ss, t):
    return any(s["published"] and s["published"] <= t - 5 and (s["end"] is None or s["end"]["t"] >= t + 5) for s in ss)


def main(p1, p2):
    led = {"cam1": load(p1), "cam2": load(p2)}
    now = max(r["t"] for r in led["cam1"] + led["cam2"]) + 1
    ses = {c: sessions(r) for c, r in led.items()}
    print("window: %s to %s (last ledger record), excluding cam1 %s..%s and cam2 %s..%s" % (
        fmt(DEPLOY), fmt(now - 1), fmt(EXCL["cam1"][0][0]), fmt(EXCL["cam1"][0][1]),
        fmt(EXCL["cam2"][0][0]), fmt(EXCL["cam2"][0][1])))
    for cam in ("cam1", "cam2"):
        other = ses["cam2" if cam == "cam1" else "cam1"]
        ss = [s for s in ses[cam] if inwin(cam, s["a"], now)]
        print("\n== %s: %d sessions, %d published" % (cam, len(ss), sum(1 for s in ss if s["published"])))
        print("[A] ends by phase and ev+why:")
        for (p, k), n in sorted(collections.Counter((phase(s), key(s)) for s in ss).items()):
            print("    %s %-32s %d" % (p, k, n))
        print("[B] pre-publish ends by start step:")
        for (k, st), n in sorted(collections.Counter((key(s), step(s["end"].get("st"))) for s in ss
                                                     if s["end"] and phase(s) != "P3").items()):
            print("    %-32s %-36s %d" % (k, st, n))
        print("[C] the logout after each end (res/sent), by phase and end:")
        for (p, k, r), n in sorted(collections.Counter(
                (phase(s), key(s), "%s/%s" % (s["logout"]["res"], "sent" if s["logout"]["sent"] else "unsent"))
                for s in ss if s["logout"]).items()):
            print("    %s %-32s %-12s %d" % (p, k, r, n))
        lens = sorted(round(s["end"]["t"] - s["published"]) for s in ss if s["published"] and s["end"]
                      and not s["end"].get("syn"))
        print("[D] published sessions that ended (not synthetic): n %d, length s median %d, min %d, max %d, under 300 s %d"
              % (len(lens), stt.median(lens), lens[0], lens[-1], sum(1 for x in lens if x < 300)))
        print("    lengths s: %s" % lens)
        lg_p = [s["login_ok"] - s["a"] for s in ss if s["published"]]
        lg_f = [s["login_ok"] - s["a"] for s in ss if s["login_ok"] and not s["published"] and s["end"]
                and not s["end"].get("syn")]
        cp = [s["end"]["st"]["c"][0][1] for s in ss if s["published"] and s["end"] and (s["end"].get("st") or {}).get("c")]
        cf = [s["end"]["st"]["c"][0][1] for s in ss if not s["published"] and s["login_ok"] and s["end"]
              and (s["end"].get("st") or {}).get("c")]
        sp = [s["end"]["st"]["c"][-1][0] - s["end"]["st"]["c"][1][0] for s in ss if s["published"] and s["end"]
              and len((s["end"].get("st") or {}).get("c") or []) >= 11]
        sf = [s["end"]["st"]["c"][-1][0] - s["end"]["st"]["c"][1][0] for s in ss if not s["published"] and s["end"]
              and len((s["end"].get("st") or {}).get("c") or []) >= 11]
        print("[E] attempt->login_ok s: published starts median %.2f max %.2f (n %d); failed starts %s"
              % (stt.median(lg_p), max(lg_p), len(lg_p), [round(x, 1) for x in sorted(lg_f)]))
        print("    login TCP connect ms: published starts median %s max %s; failed starts %s"
              % (stt.median(cp) if cp else "-", max(cp) if cp else "-", sorted(cf)))
        print("    plan steps (call 2 start -> call 11 start) ms: published starts median %s max %s; failed starts %s"
              % (stt.median(sp) if sp else "-", max(sp) if sp else "-", sorted(sf)))
        xs = collections.Counter()
        for s in ss:
            e = s["end"]
            if not e or e.get("syn") or phase(s) != "P3":
                continue
            o = "cam2" if cam == "cam1" else "cam1"
            if not inwin(o, e["t"], now):
                xs[(key(s), "other camera in its excluded window")] += 1
            else:
                xs[(key(s), "other camera streaming" if live(other, e["t"]) else "other camera not streaming")] += 1
        print("[F] live-session ends against the other camera at that moment:")
        for (k, o), n in sorted(xs.items()):
            print("    %-32s %-40s %d" % (k, o, n))
        # [G] the dark after each live-session drop: what held the next attempt (the repo's policy.decide).
        print("[G] dark after each live-session drop (end -> next published), what held the next attempt:")
        acc = collections.defaultdict(list)
        allss = ses[cam]
        for i, s in enumerate(allss):
            e = s["end"]
            if not e or e.get("syn") or phase(s) != "P3" or not inwin(cam, s["a"], now):
                continue
            nxt = next((x for x in allss[i + 1:] if x["published"]), None)
            if nxt is None or not inwin(cam, nxt["a"], now) or any(
                    a <= t <= b for a, b in EXCL[cam] for t in (e["t"], nxt["a"])) or any(
                    a > e["t"] and a < nxt["a"] for a, _ in EXCL[cam]):
                continue
            between = allss[i + 1:allss.index(nxt)]
            if any(x["end"] and x["end"].get("syn") for x in between + [nxt]):
                continue
            upto = [r for r in led[cam] if r["t"] <= e["t"] + 0.01]
            w3 = policy.decide(upto, e["t"] + 0.01, latch_file=False, limits=Limits(3, "file")).next_allowed - e["t"]
            w60 = policy.decide(upto, e["t"] + 0.01, latch_file=False, limits=Limits(60, "file")).next_allowed - e["t"]
            dark = nxt["published"] - e["t"]
            held = "ceiling" if (w3 > w60 + 1 or dark > 600) and not between else (
                "failed start(s) between" if between else "ladder only")
            if between and dark > 600:
                held = "failed start(s) between, then the ceiling"
            acc[held].append(dark)
            print("    %s %-26s dark %6.0f s  wait@3 %5.0f  wait@60 %3.0f  %s" % (fmt(e["t"]), key(s), dark, w3, w60, held))
        for h, v in sorted(acc.items()):
            print("    total %-42s n %2d  dark s sum %6.0f  median %5.0f  min %5.0f  max %5.0f"
                  % (h, len(v), sum(v), stt.median(v), min(v), max(v)))
        # [H] start outcome by time since the camera's last live session ended (whole ledger, excluded windows out).
        B = [(0, 90), (90, 150), (150, 300), (300, 900), (900, 1e12)]
        for label, lo in (("x5 window", DEPLOY), ("whole ledger", 0)):
            tab = collections.defaultdict(lambda: [0, 0])
            last = None
            for s in ses[cam]:
                if not (lo <= s["a"] < now) or any(a <= s["a"] < b for a, b in EXCL[cam]):
                    last = None
                    continue
                if s["end"] and s["end"].get("syn"):
                    last = None
                    continue
                if last is not None and (s["end"] is None or s["end"]["ev"] != "net_fail"):
                    b = next(f"{a}-{'' if z > 1e11 else int(z)} s" for a, z in B if a <= s["a"] - last < z)
                    tab[b][0 if s["published"] else 1] += 1
                if s["end"] and s["published"]:
                    last = s["end"]["t"]
            print("[H] %s: attempts (net_fail aside) by time since the last live session ended, [published, failed]: %s"
                  % (label, {k: tab[k] for k in sorted(tab, key=lambda k: int(k.split("-")[0]))}))

    hazard(ses, now)


AGE = [(0, 300), (300, 1800), (1800, 7200), (7200, 1e12)]
CLOCK = [(0, 6), (6, 16), (16, 24)]


def _spread(t0, t1, cuts):
    """Seconds of [t0, t1) in each bucket [a, b) of `cuts`, measured from 0 (age) or as UTC hours (clock)."""
    return [max(0.0, min(t1, b) - max(t0, a)) for a, b in cuts]


def hazard(ses, now):
    """[I] Streaming drops per streaming hour, by session age and by UTC clock hour (W-38 spec R2, D1).
    A drop: a published session ended by a camera-side end (T-END rung); `stop` ends and still-open sessions count as
    exposure only; sessions with a synthetic end are left out (their real end time is unknown)."""
    for cam in ("cam1", "cam2"):
        age_x, age_d = [0.0] * len(AGE), [0] * len(AGE)
        clk_x, clk_d = [0.0] * len(CLOCK), [0] * len(CLOCK)
        lens = []
        for s in ses[cam]:
            if not s["published"] or not inwin(cam, s["a"], now):
                continue
            e = s["end"]
            if e is not None and e.get("syn"):
                continue
            t1 = e["t"] if e is not None else now
            drop = e is not None and policy._effect({**s, "end": e}) == "rung"
            age = t1 - s["published"]
            for i, x in enumerate(_spread(0.0, age, AGE)):
                age_x[i] += x
            if drop:
                age_d[next(i for i, (a, b) in enumerate(AGE) if a <= age < b)] += 1
                lens.append(age)
            t = s["published"]
            while t < t1:                                   # walk the session day by day for the clock split
                day = t - (t % 86400)
                seg_end = min(t1, day + 86400)
                for i, (a, b) in enumerate(CLOCK):
                    clk_x[i] += max(0.0, min(seg_end, day + b * 3600) - max(t, day + a * 3600))
                t = seg_end
            if drop:
                h = dt.datetime.fromtimestamp(t1, UTC).hour
                clk_d[next(i for i, (a, b) in enumerate(CLOCK) if a <= h < b)] += 1
        fa = ["%s %d drops / %.1f h = %.2f/h" % ("%d-%s min" % (a // 60, "" if b > 1e11 else b // 60), d, x / 3600,
                                                  d / (x / 3600) if x else 0) for (a, b), d, x in zip(AGE, age_d, age_x)]
        fc = ["%02d-%02dZ %d drops / %.1f h = %.2f/h" % (a, b, d, x / 3600, d / (x / 3600) if x else 0)
              for (a, b), d, x in zip(CLOCK, clk_d, clk_x)]
        cv = stt.pstdev(lens) / stt.mean(lens) if len(lens) > 1 else 0
        print("\n[I] %s drop rate by session age: %s" % (cam, "; ".join(fa)))
        print("[I] %s drop rate by UTC clock: %s" % (cam, "; ".join(fc)))
        print("[I] %s drop lengths: n %d, mean %d s, median %d s, coefficient of variation %.2f (memoryless: 1.0)"
              % (cam, len(lens), stt.mean(lens) if lens else 0, stt.median(lens) if lens else 0, cv))


JGAP = (T("2026-12-19T01:28:00Z"), T("2026-12-19T09:41:00Z"))    # no journal lines (findings §1)


def frigate_rows(p1, p2, pj):
    """{cam: [(session, rate | None, seconds)]}: the rows [J] prints (see frigate_no_frames), from 30 s after
    `published` to the end, the rate None when that window is under 30 s."""
    jt = {"cam1": [], "cam2": []}
    pat = re.compile(r"(\S+) \S+ frigate\.frigate\[\d+\]: .*No frames received from (cam[12]) in")
    with open(pj, errors="replace") as f:
        for line in f:
            m = pat.match(line)
            if m:
                jt[m.group(2)].append(dt.datetime.fromisoformat(m.group(1)).timestamp())
    first = min(min(v) for v in jt.values() if v)
    led = {"cam1": load(p1), "cam2": load(p2)}
    now = max(r["t"] for r in led["cam1"] + led["cam2"]) + 1
    out = {}
    for cam in ("cam1", "cam2"):
        jt[cam].sort()
        rows = []
        for s in sessions(led[cam]):
            if not s["published"] or not inwin(cam, s["a"], now):
                continue
            e = s["end"]["t"] if s["end"] else now
            if s["published"] < first or (JGAP[0] < e and s["published"] < JGAP[1]):
                continue
            lo, hi = s["published"] + 30, e
            rate = None
            if hi - lo >= 30:                               # at least 30 s, so one line cannot read as > 3 a minute
                rate = (bisect.bisect_left(jt[cam], hi) - bisect.bisect_left(jt[cam], lo)) / ((hi - lo) / 60)
            rows.append((s, rate, e - s["published"]))
        out[cam] = rows
    return out


def frigate_no_frames(p1, p2, pj):
    """[J] Frigate's watchdog ("No frames received from <cam> in 20 seconds") per minute inside each published
    session, from 30 s after `published` to its end, rated only when that window is 30 s or more. Sessions before the
    extract or across its gap are left out."""
    for cam, rows in frigate_rows(p1, p2, pj).items():
        print("\n[J] %s: published sessions the journal covers %d, %d with a window of 30 s or more; with the watchdog"
              " >= 1 a minute: %d" % (cam, len(rows), sum(1 for r in rows if r[1] is not None),
                                      sum(1 for r in rows if r[1] is not None and r[1] >= 1.0)))
        for s, rate, ln in rows:
            print("    %s  %6d s  per min %s  %s" % (fmt(s["published"]), ln, "-" if rate is None else "%.2f" % rate,
                                                   key(s)))


E7_KG_MS = 20000
E7_SK_PM = 1.0
E7_FED_SK_PM = 0.1
E7_RATE = 0.8
E7_SHARE = 2 / 3
E7_MIN = 3
VID_KEYS = {"au", "idr", "kg", "sk", "dr"}


def band(pub, end):
    """Index into CLOCK of the band holding most seconds of [pub, end) (UTC hours); a tie goes to the earlier band."""
    secs = [0.0] * len(CLOCK)
    t = pub
    while t < end:                                          # day by day, so a session across midnight wraps
        day = t - (t % 86400)
        seg_end = min(end, day + 86400)
        for i, (a, b) in enumerate(CLOCK):
            secs[i] += max(0.0, min(seg_end, day + b * 3600) - max(t, day + a * 3600))
        t = seg_end
    return max(range(len(secs)), key=lambda i: secs[i])


def e7_rule(rows):
    """W-38 spec §3's E7 rule on rows {starved, mins, au, kg, sk, band}; the order of the checks is the decision."""
    fed, starved = [r for r in rows if not r["starved"]], [r for r in rows if r["starved"]]

    def pm(r, k):
        return r[k] / r["mins"] if r["mins"] > 0 else 0.0
    if len(starved) < E7_MIN:
        return {"outcome": "too few", "files": {}, "reason": f"{len(starved)} starved"}
    if not fed or stt.median(pm(r, "sk") for r in fed) >= E7_FED_SK_PM:
        return {"outcome": "undecided", "files": {}, "reason": "fed sessions' sk median not under 0.1 a minute"}
    kg_ok = sum(1 for r in fed if r["kg"] <= E7_KG_MS) >= E7_SHARE * len(fed)
    files = collections.Counter()
    for r in starved:
        if pm(r, "sk") >= E7_SK_PM:
            files["packet gaps"] += 1
        elif r["kg"] > E7_KG_MS:
            files["long keyframe gaps" if kg_ok else "undecided"] += 1
        else:
            same = [f["au"] / (f["mins"] * 60) for f in fed if f["band"] == r["band"] and f["mins"] > 0]
            if len(same) < E7_MIN:
                files["undecided"] += 1
            elif r["au"] / (r["mins"] * 60) < E7_RATE * stt.median(same):
                files["fewer frames"] += 1
            else:
                files["downstream"] += 1
    top, n = files.most_common(1)[0]
    ok = top != "undecided" and n >= E7_SHARE * len(starved)
    return {"outcome": top if ok else "undecided", "files": dict(files), "reason": f"{n} of {len(starved)} starved"}


def vid_row(s, rate):
    """One e7_rule row from a [J] row (session, watchdog rate), or None when the rate is missing or the end record has
    no valid `vid` (a dict of exactly its five keys, each an int, not a bool)."""
    e = s["end"]
    v = e.get("vid") if e else None
    if (rate is None or not isinstance(v, dict) or set(v) != VID_KEYS
            or any(type(x) is not int for x in v.values())):
        return None
    return {"starved": rate >= 1.0, "mins": (e["t"] - s["published"]) / 60, "au": v["au"], "kg": v["kg"],
            "sk": v["sk"], "band": band(s["published"], e["t"])}


def e7_read(p1, p2, pj):
    """[L] The E7 rule per camera: [J]'s rows whose end record has a valid `vid`.
    Starved: Frigate's watchdog at 1 a minute or more; fed: under 1. Prints counts and words only."""
    for cam, jrows in frigate_rows(p1, p2, pj).items():
        rows = [r for r in (vid_row(s, rate) for s, rate, _ in jrows) if r is not None]
        res = e7_rule(rows)
        print("\n[L] %s: %s (%s)" % (cam, res["outcome"], res["reason"]))
        print("    sessions with vid %d, starved %d; filed: %s" % (
            len(rows), sum(1 for r in rows if r["starved"]),
            ", ".join("%s %d" % kv for kv in sorted(res["files"].items())) or "none"))


def go2rtc_against_ends(p1, p2, pj):
    """[K] go2rtc's producer warnings (`i/o timeout`, `EOF`) within 30 s of each streaming end (findings §2).
    Prints only the kind of warning and its offset in seconds; the lines' URLs and addresses are not printed."""
    ev = []
    with open(pj, errors="replace") as f:
        for line in f:
            if "frigate.go2rtc" not in line or "producer.go" not in line:
                continue
            m = re.search(r"ezviz-source (cam[12])", line)
            kind = "i/o timeout" if "i/o timeout" in line else ("EOF" if "error=EOF" in line else "other")
            ev.append((dt.datetime.fromisoformat(line.split()[0]).timestamp(), m.group(1) if m else "?", kind))
    led = {"cam1": load(p1), "cam2": load(p2)}
    now = max(r["t"] for r in led["cam1"] + led["cam2"]) + 1
    first = min(t for t, _, _ in ev)
    for cam in ("cam1", "cam2"):
        print("\n[K] %s streaming ends against go2rtc producer warnings within 30 s (offset s, + is after our end):" % cam)
        for s in sessions(led[cam]):
            e = s["end"]
            if (e is None or e.get("syn") or phase(s) != "P3" or not inwin(cam, s["a"], now) or e["t"] < first
                    or JGAP[0] <= e["t"] < JGAP[1]):
                continue
            near = [(round(t - e["t"], 1), k) for t, c, k in ev if c == cam and -30 <= t - e["t"] <= 30]
            print("    %s %-22s %s" % (fmt(e["t"]), key(s), near))


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        sys.exit("usage: analyse.py <cam1.ledger> <cam2.ledger> [<journal extract>]")
    main(sys.argv[1], sys.argv[2])
    if len(sys.argv) == 4:
        frigate_no_frames(sys.argv[1], sys.argv[2], sys.argv[3])
        go2rtc_against_ends(sys.argv[1], sys.argv[2], sys.argv[3])
        e7_read(sys.argv[1], sys.argv[2], sys.argv[3])
