#!/bin/sh
# hub-port-summary.sh: W-18 inventory summary with a validity gate (spec 7.1, D13). Runs on the laptop.
# Usage: sh tests/hub/lockdown/hub-port-summary.sh [--redact] OUTFILE EXPECTED_SAMPLES
# A dead master or a hub reboot gives rc!=0 heartbeats; below 95% coverage it says INVALID and prints NO peer table:
# an empty sample is never "no peers". --redact prints peer#N instead of addresses (for posting on a card).
set -u
red=no; [ "${1:-}" = --redact ] && { red=yes; shift; }
[ $# -eq 2 ] || { echo "usage: $0 [--redact] OUTFILE EXPECTED_SAMPLES" >&2; exit 2; }
case "$2" in ''|0|*[!0-9]*) echo "usage: EXPECTED_SAMPLES must be a positive whole number" >&2; exit 2 ;; esac
[ -r "$1" ] || { echo "hub-port-summary: cannot read $1" >&2; exit 2; }
awk -v want="$2" -v red="$red" -v ports='22 443 1880 1883 3000 8083 8091 8123 8971 18555' '
  $2 == "SAMPLE" { tot++; if ($3 == "rc=0") { ok++; run = 0 } else { run++; if (run > gap) gap = run } next }
  $3 == "remote" { key = $2 " " $4; c[key]++; seen[$2] = 1; if (!($4 in id)) id[$4] = ++nid }
  END {
    miss = want - tot; if (miss > gap) gap = miss
    pct = int(ok * 100 / want)
    printf "coverage %d/%d (%d%%)\nlongest gap %d samples\n", ok, want, pct, gap
    if (tot > want) { print "INVALID: more samples than expected: stale or reused file"; exit 1 }
    if (ok * 100 < 95 * want) { print "INVALID: coverage below 95%: no conclusion about peers"; exit 1 }
    for (k in c) { split(k, a, " "); peer = (red == "yes") ? "peer#" id[a[2]] : a[2]; printf "%d %s %s\n", c[k], a[1], peer | "sort -k1,1nr -k2,2n" }
    close("sort -k1,1nr -k2,2n")
    n = split(ports, p, " "); for (j = 1; j <= n; j++) if (!(p[j] in seen)) print "port " p[j] " NONE SEEN"
  }' "$1"
