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
mutate "M54 ext4 error alternative removed" 's/EXT4-fs error\|//'
mutate "M55 I/O error alternative removed"  's/\|I\/O error//'
mutate "M56 remount-ro alternative removed" 's/\|Remounting filesystem read-only//'
mutate "M57 mmc alternative removed"        's/\|mmc\(blk\)\?\[0-9\]\+[^'"'"']*//'
mutate "M58 mmc timed-out form dropped"     's/time\(d \)\?out/timeout/'
mutate "M59 mmc blk form dropped"           's/mmc\(blk\)\?\[0-9\]/mmc[0-9]/'
mutate "M60 case-sensitive disk scan"       's/grep -ciE (.EXT4)/grep -cE $1/'
mutate "M61 rpi_volt alarm ignored"         's/\[ "\$ta" = 1 \] && stop="\$stop undervoltage-alarm"/:/'
mutate "M62 writable not rw ignored"        's/\[ "\$wr" = rw \] \|\| stop="\$stop writable-not-rw"/:/'
mutate "M63 24h query failure ignored"      's/(uvq=.*)\|\| stop="\$stop journal-query-failed"/$1|| :/'
mutate "M64 scan query failure ignored"     's/(deq=.*)\|\| stop="\$stop journal-query-failed"/$1|| :/'
mutate "M65 v6 shield check removed"        's/if ip6tables -C INPUT -j HUB-BOOT[^\n]*\n/sh6=down\n/'
mutate "M66 v6 shield warning dropped"      's/(sh6=up); \[ "\$up" -ge 10 \] && warn="\$warn shield-still-up"/$1/'
exit "$bad"
