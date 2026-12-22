#!/usr/bin/env bash
# W-23: read both cameras' ledgers on the hub (one read-only command through tests/hub/ssh-exec.sh) and print
# counts only. The ledgers hold no host, serial or login (spec §4.3); this prints event names, counts and times.
# The hub only fetches the bytes (R2-N6): per camera `== <cam>`, the ledger, one `echo` (so a torn last line can
# never run into the next header, C5), `== latchfile` when the latch file exists; then, in the same command,
# `== limits` and the hub's limits.json when that file exists (W-33 D10); `== end` last. The LAPTOP parses each
# camera's bytes with the repo's own ezviz_source.ledger.parse (spike/ezviz; stdlib only) and decides `latched`
# with policy.decide(records, now, latch_file=...), so the torn-line rule, auth_fail and the latch file
# (W-33 D2: no latch row) are the helper's own code, never a second parser here.
# ends=<class>:<n>,...: an end record that carries a string `why` counts as <ev>+<why> (output_end+stall:1,
# session_end+no_video:1) next to the plain classes (W-27 D8); a non-string why counts as the plain class.
# open=<P1|P2|P3|-> is the phase of a session with no end record yet (policy.phase_of_open_session); `latched`
# already counts it as policy.decide will at the camera's next start (an open P2 is a rung, not a latch: W-33 D2).
# The last line is `limits logins_per_hour=<n> source=file|default|invalid`: the ceiling in effect, parsed with the
# repo's own ezviz_source.limits.parse (no file: the default 60; a file that is not valid: 3).
# W-34 D12: last= is the last record that is not a `logout` (a logout follows its session's end); logouts_since=
# counts the logout records since --since by res, in the order ok,nak,err,tmo,skip (other: any other value), or -.
# The end records' `st` is never printed.
# W-25 D28: aud_since= sums the end records' `aud` since --since: n (records with a valid aud: a dict of exactly
# skew_ms, anchor_ms, rebases, one, zero, windows, each an int), anchor_ms_max, skew_ms <min>..<max>, and the summed
# rebases, one, zero and windows; `,bad:<n>` for an aud that is not valid; - when there is none.
# W-38 D5: a second line per camera, `ledger <cam> causes: at_since=… net_since=… vid_since=…`, over the end records
# since --since; integers and closed-set words only. at_since counts the string `at` as ev+why@at:n (ev@at:n without a
# string why); an end record with no `at` is simply not counted. net_since: n, ooo_pm (sum ooo x 1000 // sum si, 0
# when sum si is 0), lr_ge9s, ts:<state>:<n>; vid_since: n, kg_ge20s, sk and dr summed; each only over a net or vid of
# exactly its keys, every value an int, and `,bad:<n>` for a present one that is not; - when there is nothing.
# Usage: M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> tests/hub/ezviz-ledger.sh [--since <epoch>]
# Exit: 0 ok; 1 a camera is latched, its ledger is damaged, a rolling 60 min holds more attempts than the hub's
#       ceiling in effect (the `limits` line: limits.json, else the default 60), or the hub's answer is incomplete;
#       2 usage; 3 the master is gone.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); EXEC="$HERE/ssh-exec.sh"; PKG="$HERE/../../spike/ezviz"
usage() { echo "usage: ezviz-ledger.sh [--since <epoch>]" >&2; exit 2; }
SINCE=0
while [ $# -gt 0 ]; do
  case "$1" in --since) [ $# -ge 2 ] || usage; SINCE=$2; shift 2 ;; *) usage ;; esac
done
case "$SINCE" in ''|*[!0-9]*) usage ;; esac
[ -r "$PKG/ezviz_source/ledger.py" ] && [ -r "$PKG/ezviz_source/policy.py" ] \
  || { echo "ezviz-ledger: $PKG/ezviz_source is missing (run from a checkout)" >&2; exit 2; }
CL=/var/snap/frigate/common/ezviz/limits.json
ST=/var/snap/frigate/common/ezviz/state
TMP=$(mktemp -d) || exit 2; trap 'rm -rf "$TMP"' EXIT
# The hub's bytes go to a file, untouched (a shell variable would drop NUL bytes and trailing newlines); ssh's
# own stderr is kept apart so it can never be read as a ledger line.
"$EXEC" exec "for n in cam1 cam2; do echo \"== \$n\"; cat $ST/\$n.ledger 2>/dev/null; echo; [ -e $ST/\$n.latch ] && echo '== latchfile'; done; [ -e $CL ] && { echo '== limits'; cat $CL; echo; }; echo '== end'" \
  > "$TMP/out" 2> "$TMP/err" </dev/null; rc=$?
[ "$rc" = 3 ] && { echo "ezviz-ledger: MASTER GONE; nothing was read" >&2; exit 3; }
[ "$rc" = 0 ] || { echo "ezviz-ledger: the hub command failed (rc $rc)"; exit 1; }
# python3 -I (isolated: no PYTHONPATH, no user site, no script or current directory on sys.path) plus one explicit
# sys.path entry, the repo's spike/ezviz; -B writes no __pycache__ into the checkout.
read -r -d '' PY <<'EOF'
import collections, datetime, re, sys, time
sys.path.insert(0, sys.argv[1])
from ezviz_source import constants as C
from ezviz_source import limits
from ezviz_source.ledger import LedgerDamaged, parse
from ezviz_source.policy import decide, phase_of_open_session
since = float(sys.argv[2])
with open(sys.argv[3], "rb") as f:
    data = f.read()
# The answer must be exactly: "== cam1\n" BYTES "\n" ["== latchfile\n"] "== cam2\n" BYTES "\n" ["== latchfile\n"]
# ["== limits\n" BYTES "\n"] "== end\n".
# A ledger line that itself starts with "== cam..." breaks that shape and is reported as malformed, never parsed.
marks = list(re.finditer(rb"^== (cam1|cam2|latchfile|limits|end)\n", data, re.M))
tags = [m.group(1).decode() for m in marks]
bodies = [data[m.end():(marks[i + 1].start() if i + 1 < len(marks) else len(data))] for i, m in enumerate(marks)]
ok = (bool(marks) and marks[0].start() == 0 and re.fullmatch(r"cam1 (latchfile )?cam2 (latchfile )?(limits )?end", " ".join(tags)) is not None
      and all(b.endswith(b"\n") if t.startswith("cam") or t == "limits" else b == b"" for t, b in zip(tags, bodies)))
if not ok:
    print("ezviz-ledger: the hub's answer is incomplete or malformed; no counts")
    sys.exit(1)
cams, order = {}, []
for t, b in zip(tags, bodies):
    if t == "latchfile":
        cams[order[-1]]["latch"] = True
    elif t not in ("end", "limits"):
        cams[t] = {"bytes": b[:-1], "latch": False}         # strip exactly the one "\n" the remote echo added
        order.append(t)
# a limits body ends in exactly the one "\n" the remote echo added; the file's own bytes are limits.parse's to judge
lim = limits.parse(bodies[tags.index("limits")][:-1]) if "limits" in tags else limits.DEFAULT
now, bad = time.time(), 0
for name in order:
    c = cams[name]
    try:
        recs = parse(c["bytes"])          # the helper's own reader: a torn LAST line is skipped (spec 4.3)
    except LedgerDamaged:
        print(f"ledger {name}: damaged")
        bad = 1
        continue
    latched = decide(recs, now, latch_file=c["latch"], limits=lim).cls == "latched"   # auth_fail, latch file
    op = phase_of_open_session(recs) or "-"   # an open session is classed by T-END only at the next decision
    att = sorted(r["t"] for r in recs if r["ev"] == "attempt")
    mx = max((sum(1 for b in att if a <= b < a + 3600) for a in att), default=0)
    n = lambda ev, t0=float("-inf"): sum(1 for r in recs if r["ev"] == ev and r["t"] >= t0)
    ends = collections.Counter(r["ev"] + ("+" + r["why"] if isinstance(r.get("why"), str) else "")
                               for r in recs if r["ev"] in C.END_EVENTS)
    pubs = [r for r in recs if r["ev"] == "published"]
    aval = lambda r: (r.get("audio") if r.get("audio") in ("on", "silent", "off")
                      else "none" if "audio" not in r else "other")
    alast = aval(pubs[-1]) if pubs and "audio" in pubs[-1] else "-"
    asince = collections.Counter(aval(r) for r in pubs if r["t"] >= since)
    los = collections.Counter(r.get("res") if r.get("res") in ("ok", "nak", "err", "tmo", "skip") else "other"
                              for r in recs if r["ev"] == "logout" and r["t"] >= since)
    lsince = ",".join(f"{k}:{los[k]}" for k in ("ok", "nak", "err", "tmo", "skip", "other") if los[k]) or "-"
    AUD = ("skew_ms", "anchor_ms", "rebases", "one", "zero", "windows")
    auds = [r["aud"] for r in recs if r["ev"] in C.END_EVENTS and "aud" in r and r["t"] >= since]
    good = [a for a in auds if isinstance(a, dict) and sorted(a) == sorted(AUD)
            and all(type(a[k]) is int for k in AUD)]
    asum = "-"
    if good:
        asum = (f"n:{len(good)},anchor_ms_max:{max(a['anchor_ms'] for a in good)},"
                f"skew_ms:{min(a['skew_ms'] for a in good)}..{max(a['skew_ms'] for a in good)},"
                + ",".join(f"{k}:{sum(a[k] for a in good)}" for k in ("rebases", "one", "zero", "windows")))
    if len(auds) > len(good):
        asum = ("" if asum == "-" else asum + ",") + f"bad:{len(auds) - len(good)}"
    NET = ("ts", "lr", "rtt", "rtx", "si", "ooo")
    VID = ("au", "idr", "kg", "sk", "dr")
    valid = lambda d, keys: (isinstance(d, dict) and sorted(d) == sorted(keys)
                             and all(type(d[k]) is int for k in keys))
    ends_since = [r for r in recs if r["ev"] in C.END_EVENTS and r["t"] >= since]
    atc = collections.Counter(
        r["ev"] + ("+" + r["why"] if isinstance(r.get("why"), str) else "") + "@" + r["at"]
        for r in ends_since if isinstance(r.get("at"), str))
    atsum = ",".join(f"{k}:{atc[k]}" for k in sorted(atc)) or "-"
    nets = [r["net"] for r in ends_since if "net" in r]
    gnet = [x for x in nets if valid(x, NET)]
    nsum = "-"
    if gnet:
        tsc = collections.Counter(x["ts"] for x in gnet)
        si = sum(x["si"] for x in gnet)
        nsum = (f"n:{len(gnet)},ooo_pm:{sum(x['ooo'] for x in gnet) * 1000 // si if si else 0},"
                f"lr_ge9s:{sum(1 for x in gnet if x['lr'] >= 9000)},"
                + ",".join(f"ts:{k}:{tsc[k]}" for k in sorted(tsc)))
    if len(nets) > len(gnet):
        nsum = ("" if nsum == "-" else nsum + ",") + f"bad:{len(nets) - len(gnet)}"
    vids = [r["vid"] for r in ends_since if "vid" in r]
    gvid = [x for x in vids if valid(x, VID)]
    vsum = "-"
    if gvid:
        vsum = (f"n:{len(gvid)},kg_ge20s:{sum(1 for x in gvid if x['kg'] >= 20000)},"
                f"sk:{sum(x['sk'] for x in gvid)},dr:{sum(x['dr'] for x in gvid)}")
    if len(vids) > len(gvid):
        vsum = ("" if vsum == "-" else vsum + ",") + f"bad:{len(vids) - len(gvid)}"
    last, own = "none", [r for r in recs if r["ev"] != "logout"]
    if own:
        ts = datetime.datetime.fromtimestamp(own[-1]["t"], datetime.timezone.utc)
        last = own[-1]["ev"] + "@" + ts.strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"ledger {name}: attempts={len(att)} login_ok={n('login_ok')} published={n('published')} "
          f"ends={','.join(f'{k}:{v}' for k, v in sorted(ends.items())) or '-'} open={op} latched={int(latched)} "
          f"max_attempts_any_60min={mx} attempts_since={n('attempt', since)} login_ok_since={n('login_ok', since)} last={last} "
          f"audio_last={alast} audio_since={','.join(f'{k}:{v}' for k, v in sorted(asince.items())) or '-'} "
          f"logouts_since={lsince} aud_since={asum}")
    print(f"ledger {name} causes: at_since={atsum} net_since={nsum} vid_since={vsum}")
    bad = bad or latched or mx > lim.logins_per_hour
print(f"limits logins_per_hour={lim.logins_per_hour} source={lim.source}")
sys.exit(1 if bad else 0)
EOF
python3 -I -B -c "$PY" "$PKG" "$SINCE" "$TMP/out"
