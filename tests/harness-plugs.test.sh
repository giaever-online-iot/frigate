#!/usr/bin/env bash
# W-38 D8 (F2): every harness line that connects (or lists for connecting) mount-observe also connects system-observe,
# on the same line or the next one; comment lines and print-only lines (info/echo/printf/pass/fail) are ignored. And
# system-observe is still in apps.frigate.plugs, so this test dies with the plug.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1; fail=0
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
for f in tests/arm64-vm/battery.sh tests/arm64-vm/fixtures/stub/bin/snap tests/spike-smoke.sh tests/m9-rehearsal.sh; do
  res=$(awk '{ l[NR] = $0 } END { n = 0; bad = ""
    for (i = 1; i <= NR; i++) {
      if (l[i] ~ /^[[:space:]]*#/ || l[i] ~ /^[[:space:]]*(info|echo|printf|pass|fail)[[:space:]]/) continue
      if (l[i] !~ /mount-observe/) continue
      n++
      if (l[i] !~ /system-observe/ && l[i + 1] !~ /:system-observe/) bad = bad " " i }
    print n "|" bad }' "$f")
  check "$f: connects mount-observe somewhere" 1 "$([ "${res%%|*}" -gt 0 ] && echo 1 || echo 0)"
  check "$f: every mount-observe connect has system-observe" "" "${res#*|}"
done
plugs=$(awk '/^apps:/ { a = 1; next } a && /^[^[:space:]]/ { a = 0 } a && /^  frigate:/ { f = 1; next }
  f && /^  [^[:space:]]/ { f = 0 } f && /^[[:space:]]+plugs:/ { print; exit }' snap/snapcraft.yaml)
check "apps.frigate.plugs has system-observe" 1 "$(printf '%s\n' "$plugs" | grep -c 'system-observe')"
[ "$fail" = 0 ] && echo "harness-plugs.test: all ok" || echo "harness-plugs.test: FAILURES"
exit "$fail"
