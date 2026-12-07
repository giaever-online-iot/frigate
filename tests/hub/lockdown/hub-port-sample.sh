#!/bin/sh
# hub-port-sample.sh: W-18 inventory (spec 7.1, D13). READ-ONLY on the hub: once a minute, `ss` through the
# EXISTING ssh master only (tests/hub/ssh-exec.sh; never a new connection, D14). Runs on the laptop.
# Usage: M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> sh tests/hub/lockdown/hub-port-sample.sh OUTFILE [MINUTES]
# OUTFILE holds LAN peer addresses: keep it in a scratch dir, never in a repo. Read it with hub-port-summary.sh.
set -u
usage() { echo "usage: $0 OUTFILE [MINUTES]" >&2; exit 2; }
[ $# -ge 1 ] && [ $# -le 2 ] || usage
out=$1; n=${2:-1440}
case "$n" in ''|*[!0-9]*) usage ;; esac
# R5: never append to a used file; a re-run would fill the coverage quota with old samples.
[ -s "$out" ] && { echo "hub-port-sample: $out already exists and is not empty; use a new OUTFILE" >&2; exit 2; }
EXEC=${HUBFW_HUB_EXEC:-tests/hub/ssh-exec.sh}; NAP=${HUBFW_SAMPLE_SLEEP:-60}
ports='22 443 1880 1883 3000 8083 8091 8123 8971 18555'
tmp=$(mktemp) || exit 1; trap 'rm -f "$tmp"' EXIT; trap 'exit 130' INT; trap 'exit 143' TERM
i=0
while [ "$i" -lt "$n" ]; do
  ts=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  M7C_HUB_TIMEOUT=50 "$EXEC" exec 'ss -Htn state established' > "$tmp" 2> /dev/null; rc=$?
  echo "$ts SAMPLE rc=$rc" >> "$out"            # heartbeat: one per sample; only rc=0 samples count as coverage
  if [ "$rc" = 0 ]; then
    awk -v ts="$ts" -v ports="$ports" '
      BEGIN { k = split(ports, p, " "); for (j = 1; j <= k; j++) want[p[j]] = 1 }
      { lp = $3; sub(/.*:/, "", lp); if (!(lp in want)) next
        lh = $3; sub(/:[0-9]+$/, "", lh); gsub(/[][]/, "", lh)
        rh = $4; sub(/:[0-9]+$/, "", rh); gsub(/[][]/, "", rh)
        if (rh ~ /^(127\.|::1$|::ffff:127\.)/) cls = "loopback"
        else if (rh == lh) cls = "self"
        else cls = "remote"
        print ts, lp, cls, rh }' "$tmp" >> "$out"
  fi
  i=$((i + 1)); if [ "$i" -lt "$n" ]; then sleep "$NAP"; fi
done
