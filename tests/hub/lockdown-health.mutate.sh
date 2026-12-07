#!/usr/bin/env bash
# lockdown-health.mutate.sh: mutation check for lockdown-health.test.sh (W-18). Exit 0 iff every mutant is killed.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT; bad=0; S=tests/hub/lockdown/hub-health.sh
HH="$S" bash tests/hub/lockdown-health.test.sh > "$M/out" 2>&1 || { echo "BASELINE RED: fix the suite first"; exit 1; }
mutate() { cp "$S" "$M/h.sh"; perl -0pi -e "$2" "$M/h.sh"
  if cmp -s "$S" "$M/h.sh"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if HH="$M/h.sh" bash tests/hub/lockdown-health.test.sh > "$M/out" 2>&1; then echo "SURVIVED    - $1"; bad=1
  else echo "killed      - $1 ($(grep -c '^FAIL' "$M/out") checks red)"; fi; }
mutate "M28 undervoltage ignored"          's/\[ "\$\{uv:-0\}" -gt 0 \] && stop="\$stop undervoltage"/:/'
mutate "M51 unreadable journal ignored (S8)" 's/jr=no; stop="\$stop journal-unreadable"/jr=no/'
mutate "M52 volatile journal ignored (S8)" 's/then stop="\$stop volatile-journal[^"]*"; fi/then :; fi/'
mutate "M53 hung disk not an error (S8)"   's/\|blocked for more than \[0-9\]\+ seconds//'
exit "$bad"
