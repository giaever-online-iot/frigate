#!/usr/bin/env bash
# lockdown-mqtt-auth.mutate.sh: mutation check for lockdown-mqtt-auth.test.sh (W-18). Exit 0 iff every mutant is killed.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
M="$(mktemp -d)"; trap 'chmod -R u+w "$M"; rm -rf "$M"' EXIT; bad=0; S=tests/hub/lockdown/mqtt-auth.sh
cp "$S" "$M/m.sh"; MQ="$M/m.sh" bash tests/hub/lockdown-mqtt-auth.test.sh > "$M/out" 2>&1 || { echo "BASELINE RED: the suite fails on the unmutated copy; fix it first"; exit 1; }
mutate() { cp "$S" "$M/m.sh"; perl -0pi -e "$2" "$M/m.sh"
  if cmp -s "$S" "$M/m.sh"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if MQ="$M/m.sh" bash tests/hub/lockdown-mqtt-auth.test.sh > "$M/out" 2>&1; then echo "SURVIVED    - $1"; bad=1
  else echo "killed      - $1 ($(grep -c '^FAIL' "$M/out") checks red)"; fi; }
mutate "M20 echo left on"                 's/  stty -echo < \/dev\/tty \|\|[^\n]*\n//'
mutate "M21 the last account removable"   's/\[ "\$n" -ge 1 \] \|\| \{/true || {/'
mutate "M22 no final deny"                's/      printf .\\t\{"permit": "deny"\}\\n.\n//'
mutate "M54 stock entries kept by pwd-set" 's/    if entries \| grep -vqE "\$ENTRY"; then/    if false; then/'
mutate "M55 written in place"             's/tmp=\$\(mktemp "\$NDIR\/\.\$\{1##\*\/\}\.XXXXXX"\) \|\| return 1/tmp=$1/'
mutate "M56 INT/TERM trap does not exit" 's/trap .exit 130. INT; trap .exit 143. TERM/trap "stty echo < \/dev\/tty" INT TERM/'
exit "$bad"
