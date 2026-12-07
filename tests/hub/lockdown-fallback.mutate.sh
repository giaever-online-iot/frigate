#!/usr/bin/env bash
# lockdown-fallback.mutate.sh: mutation check for lockdown-fallback.test.sh (W-18). Exit 0 iff every mutant is killed.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT; bad=0; S=tests/hub/lockdown/hub-fw.sh
cp "$S" "$M/f.sh"; FW="$M/f.sh" bash tests/hub/lockdown-fallback.test.sh > "$M/out" 2>&1 || { echo "BASELINE RED: the suite fails on the unmutated copy; fix it first"; exit 1; }
mutate() { cp "$S" "$M/f.sh"; perl -0pi -e "$2" "$M/f.sh"
  if cmp -s "$S" "$M/f.sh"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if FW="$M/f.sh" bash tests/hub/lockdown-fallback.test.sh > "$M/out" 2>&1; then echo "SURVIVED    - $1"; bad=1
  else echo "killed      - $1 ($(grep -c '^FAIL' "$M/out") checks red)"; fi; }
mutate "M17 a DROP before the SSH accept" 's/(  for p in \$TCP_ANY;)/  \$f -A "\$C" -j DROP\n$1/'
mutate "M18 build before arm (N2)"        's/(    arm \|\| \{[^\n]*\n)((?:[^\n]*\n){2})(    build v4; build v6\n)/$3$1$2/'
mutate "M19 off flushes INPUT"            's/while \$f -D INPUT -j "\$C" 2>\/dev\/null; do :; done/\$f -F INPUT/'
exit "$bad"
