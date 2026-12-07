#!/usr/bin/env bash
# lockdown-inventory.mutate.sh: mutation check for lockdown-inventory.test.sh (W-18). Exit 0 iff every mutant is killed.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT; bad=0; S=tests/hub/lockdown/hub-port-summary.sh
SUM="$(realpath "$S")" bash tests/hub/lockdown-inventory.test.sh > "$M/out" 2>&1 || { echo "BASELINE RED: fix the suite first"; exit 1; }
mutate() { cp "$S" "$M/s.sh"; perl -0pi -e "$2" "$M/s.sh"
  if cmp -s "$S" "$M/s.sh"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if SUM="$M/s.sh" bash tests/hub/lockdown-inventory.test.sh > "$M/out" 2>&1; then echo "SURVIVED    - $1"; bad=1
  else echo "killed      - $1 ($(grep -c '^FAIL' "$M/out") checks red)"; fi; }
mutate "M27 no coverage gate"            's/if \(ok \* 100 < 95 \* want\)/if (0)/'
mutate "M49 missing samples not a gap"   's/miss = want - tot; if \(miss > gap\) gap = miss/miss = 0/'
mutate "M50 redact leaks the address"    's/peer = \(red == "yes"\) \? "peer#" id\[a\[2\]\] : a\[2\]/peer = a[2]/'
mutate "M51 no over-count check"         's/if \(tot > want\)/if (0)/'
mutate "M52 threshold 95 moved to 90"    's/95 \* want/90 * want/'
mutate "M53 threshold < moved to <="     's/ok \* 100 < 95/ok * 100 <= 95/'
# the sampler mutant runs the suite with SAMP set; every sampler run in the suite carries HUBFW_HUB_EXEC=<stub> itself
P=tests/hub/lockdown/hub-port-sample.sh
mutate_sa() { cp "$P" "$M/p.sh"; perl -0pi -e "$2" "$M/p.sh"
  if cmp -s "$P" "$M/p.sh"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if SAMP="$M/p.sh" bash tests/hub/lockdown-inventory.test.sh > "$M/out" 2>&1; then echo "SURVIVED    - $1"; bad=1
  else echo "killed      - $1 ($(grep -c '^FAIL' "$M/out") checks red)"; fi; }
mutate_sa "M54 sampler appends to a used OUTFILE" 's/\[ -s "\$out" \] && \{[^\n]*\n//'
exit "$bad"
