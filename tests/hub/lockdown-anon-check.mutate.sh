#!/usr/bin/env bash
# lockdown-anon-check.mutate.sh: mutation check for lockdown-anon-check.test.sh (W-18). Exit 0 iff every mutant is killed.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT; bad=0; S=tests/hub/lockdown/mqtt-anon-check.sh
cp "$S" "$M/a.sh"; AC="$M/a.sh" bash tests/hub/lockdown-anon-check.test.sh > "$M/out" 2>&1 || { echo "BASELINE RED: the suite fails on the unmutated copy; fix it first"; exit 1; }
mutate() { cp "$S" "$M/a.sh"; perl -0pi -e "$2" "$M/a.sh"
  if cmp -s "$S" "$M/a.sh"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if AC="$M/a.sh" bash tests/hub/lockdown-anon-check.test.sh > "$M/out" 2>&1; then echo "SURVIVED    - $1"; bad=1
  else echo "killed      - $1 ($(grep -c '^FAIL' "$M/out") checks red)"; fi; }
mutate "M25 no positive control"            's/if ! grep -q "w18-auth-\$nonce" "\$tmp\/auth\.sub"; then/if false; then/'
mutate "M26 no anonymous publish"           's/^timeout 5 "\$CLI" pub -h "\$H" -p "\$P" -t "\$TOPIC" -m "w18-anon-\$nonce"[^\n]*\n//m'
mutate "M46 echo left on"                   's/^stty -echo < \/dev\/tty[^\n]*\n//m'
mutate "M47 no anonymous reader (N5)"       's/if grep -q "w18-auth-\$nonce" "\$tmp\/anon\.sub"; then/if false; then/'
mutate "M48 no wrong-password leg"          's/if grep -q "w18-wrongpw-\$nonce" "\$tmp\/auth\.sub" "\$tmp\/anon\.sub"; then/if false; then/'
mutate "M49 INT/TERM handler returns (R3)"  's/trap \x27exit 130\x27 INT; trap \x27exit 143\x27 TERM/trap \x27stty echo < \/dev\/tty 2>\/dev\/null\x27 INT TERM/'
mutate "M50 INCONCLUSIVE before FAIL-OPEN"  's/(if ! grep -q "w18-auth-\$nonce" "\$tmp\/auth\.sub"; then\n[^\n]*\nfi\n)//; s/(if grep -q "w18-anon-)/if ! grep -q "w18-auth-\$nonce" "\$tmp\/auth.sub"; then echo INCONCLUSIVE; exit 2; fi\n$1/'
mutate "M51 EOF at the prompt goes on"      's/ \|\| \{ echo "mqtt-anon-check: no password read[^\n]*\}//'
exit "$bad"
