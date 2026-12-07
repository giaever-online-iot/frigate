#!/usr/bin/env bash
# lockdown-conf-check.mutate.sh: mutation check for lockdown-conf-check.test.sh (W-18). Exit 0 iff every mutant is killed.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT; bad=0; S=tests/hub/lockdown/nanomq-conf-check.sh
cp "$S" "$M/c.sh"; CC="$M/c.sh" bash tests/hub/lockdown-conf-check.test.sh > "$M/out" 2>&1 || { echo "BASELINE RED: the suite fails on the unmutated copy; fix it first"; exit 1; }
mutate() { cp "$S" "$M/c.sh"; perl -0pi -e "$2" "$M/c.sh"
  if cmp -s "$S" "$M/c.sh"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if CC="$M/c.sh" bash tests/hub/lockdown-conf-check.test.sh > "$M/out" 2>&1; then echo "SURVIVED    - $1"; bad=1
  else echo "killed      - $1 ($(grep -c '^FAIL' "$M/out") checks red)"; fi; }
mutate "M23 a commented include counts"   's/  \/\^\[\[:space:\]\]\*#\/ \{ next \}\n//'
mutate "M24 an empty list passes"         's/if \[ "\$\{n:-0\}" -lt 1 \]; then/if false; then/'
mutate "M44 stock entries pass"           's/elif \[ "\$\{other:-0\}" -gt 0 \]; then/elif false; then/'
mutate "M45 the final deny is not needed" 's/if \[ "\$last" = .\{"permit": "deny"\}. \]; then/if true; then/'
mutate "M55 allow_anonymous not checked"  's/\[ "\$\(fact .auth\\\.allow_anonymous.\)" = false \]/true/'
mutate "M56 no_match not checked"         's/\[ "\$\(fact .auth\\\.no_match.\)" = deny \]/true/'
exit "$bad"
