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
mutate "M57 apply: second timer check removed"  's/    sleep 1\n    systemctl is-active[^\n]*\n/    sleep 1\n/'
mutate "M58 apply: second timer check does not stop" 's/(systemctl is-active --quiet hub-fw-revert\.timer \|\| \{ echo "hub-fw: revert timer did not start: NOT applying" >&2); exit 1; \}/$1; }/'
mutate "M59 confirm: timer check removed"       's/(confirm\(\) \{\n)  systemctl is-active[^\n]*\n[^\n]*\n/$1/'
mutate "M60 confirm: per-family jump check removed" 's/  for f in v4 v6; do \$f -C INPUT -j "\$C" \|\|\n[^\n]*; done\n//'
mutate "M61 boot: marker gate removed"          's/if \[ -e "\$DIR\/armed" \]; then (arm \|\| echo "hub-fw: arming failed at boot" >&2); fi/$1/'
mutate "M62 build: -I INPUT 1 becomes -A INPUT" 's/-I INPUT 1 -j/-A INPUT -j/'
mutate "M67 build: TCP_LAN4 loop removed"       's/    for n in \$nets; do for p in \$TCP_LAN4;[^\n]*\n//'
mutate "M68 build: TCP_LAN4 loop moved out of the v4 branch (v6 gets 8971)" 's/(    for n in \$nets; do for p in \$TCP_LAN4;[^\n]*\n)(    for n in \$nets; do \$f -A "\$C" -s "\$n" -p icmp)/$2/; s/(  if \[ "\$f" = v4 \]; then\n    for n in \$nets; do \$f -A "\$C" -s "\$n" -p icmp)/  for n in \$nets; do for p in \$TCP_LAN4; do \$f -A "\$C" -s "\$n" -p tcp --dport "\$p" -j ACCEPT; done; done\n$1/'
exit "$bad"
