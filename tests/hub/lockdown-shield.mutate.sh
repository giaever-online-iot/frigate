#!/usr/bin/env bash
# lockdown-shield.mutate.sh: mutation check for lockdown-shield.test.sh (W-18). Exit 0 iff every mutant is killed.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT
bad=0
cp tests/hub/lockdown/hub-fw-shield.sh "$M/hub-fw-shield.sh"; SHIELD="$M/hub-fw-shield.sh" bash tests/hub/lockdown-shield.test.sh > "$M/out" 2>&1 || { echo "BASELINE RED: the suite fails on the unmutated copy; fix it first"; exit 1; }
mutate() {
  cp tests/hub/lockdown/hub-fw-shield.sh "$M/hub-fw-shield.sh"
  perl -0pi -e "$2" "$M/hub-fw-shield.sh"
  if cmp -s tests/hub/lockdown/hub-fw-shield.sh "$M/hub-fw-shield.sh"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if SHIELD="$M/hub-fw-shield.sh" bash tests/hub/lockdown-shield.test.sh > "$M/out" 2>&1; then echo "SURVIVED    - $1"; bad=1
  else echo "killed      - $1 ($(grep -c '^FAIL' "$M/out") checks red)"; fi
}
mutate "M13 DROP before SSH"                 's/(  \$f -A "\$C" -p tcp --dport 22 -j ACCEPT\n)(  \$f -A "\$C" -j DROP\n)/$2$1/'
mutate "M14 jump before the chain"           's/(  \$f -A "\$C" -i lo -j ACCEPT\n)/  \$f -I INPUT 1 -j "\$C"\n$1/'
mutate "M16 lift flushes INPUT"              's/while \$f -D INPUT -j "\$C" 2>\/dev\/null; do :; done/\$f -F INPUT/'
mutate "M30 shield without SSH accept (S9)"  's/  \$f -A "\$C" -p tcp --dport 22 -j ACCEPT\n//'
mutate "M42 lift ignores a jump left (S2)"   's/      echo "hub-fw-shield: \$f jump could NOT be removed: shield still up" >&2; rc=1; continue/      continue/'
mutate "M43 a live jump counts as up (N6)"   's/(if \$f -C INPUT -j "\$C" 2>\/dev\/null) && \$f -S[^\n]*\n[^\n]*then return 0; fi[^\n]*/$1; then return 0; fi/'
exit "$bad"
