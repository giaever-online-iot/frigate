#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
X=tests/hub/lockdown/hub-fw.sh; STUBS=$PWD/tests/hub/fixtures/lockdown-stub/bin
# a filled copy (TEST-NET only); FW=<copy> lets the mutation script swap it
sed -e "s#'<LAN_CIDR_1> <LAN_CIDR_2>'#'192.0.2.0/24 198.51.100.0/24'#" -e "s#DISC4='<LAN_CIDR_1>'#DISC4='192.0.2.0/24'#" "${FW:-$X}" > "$T/hub-fw.sh"
S() { echo "$T/$1/st"; }; rc() { cat "$T/$1.rc"; }
prep() { mkdir -p "$(S "$1")" "$T/$1/fw"; : > "$(S "$1")/calls"; printf -- '-P INPUT ACCEPT\n-A INPUT -i docker0 -j DOCKER-PRE\n' | tee "$(S "$1")/xt.nft.4" > "$(S "$1")/xt.nft.6"
  if [ "${2:-fresh}" = reapply ]; then run "$1" "$T/hub-fw.sh" apply; : > "$(S "$1")/calls"; rm -f "$(S "$1")/xt.count"; fi; }
run() { local n=$1 f=$2; shift 2; [ -d "$(S "$n")" ] || prep "$n"
  env PATH="$STUBS:$PATH" ST="$(S "$n")" HUBFW_DIR="$T/$n/fw" HUBFW_SELF="$f" timeout 30 dash "$f" "$@" > "$T/$n.out" 2> "$T/$n.err"; echo $? > "$T/$n.rc"; }
lint "$X"
# F0 the repo file as-is refuses: placeholders unfilled
run F0 "$X" apply; check "F0 rc 2" 2 "$(rc F0)"; has "F0 says fill" 'fill the placeholders' "$T/F0.err"; hasnt "F0 nothing built" 'HUB-INPUT' "$(S F0)/calls"
# F1 apply: timer first, exact chains (goldens), jump at INPUT 1
run F1 "$T/hub-fw.sh" apply; check "F1 rc 0" 0 "$(rc F1)"
before "F1 timer armed before the first rule" "$(S F1)/calls" '^systemd-run ' '^iptables -w -A HUB-INPUT'
check "F1 v4 HUB-INPUT exactly as spec 7.2" "$(cat tests/hub/fixtures/lockdown/hub-input.v4.golden)" "$(grep '^-A HUB-INPUT ' "$(S F1)/xt.nft.4")"
check "F1 v6 HUB-INPUT exactly as spec 7.2" "$(cat tests/hub/fixtures/lockdown/hub-input.v6.golden)" "$(grep '^-A HUB-INPUT ' "$(S F1)/xt.nft.6")"
hasnt "F1 v6 chain has no 8971 rule (Q3: IPv4 home networks only)" '^-A HUB-INPUT .*8971' "$(S F1)/xt.nft.6"
for f in 4 6; do check "F1 v$f jump is INPUT rule 1" '-A INPUT -j HUB-INPUT' "$(grep -m1 '^-A INPUT ' "$(S F1)/xt.nft.$f")"; done
# F2 a write failure at any call, on a first apply and on a re-apply over the live chain: a live jump never drops before SSH
# F2 bound: the mutating-call count of a clean apply (fresh and over a live chain), not a literal; the last k is a run where nothing fails
prep F2c fresh; run F2c "$T/hub-fw.sh" apply; prep F2d reapply; rm -f "$(S F2d)/xt.count"; run F2d "$T/hub-fw.sh" apply
K=$(cat "$(S F2c)/xt.count"); K2=$(cat "$(S F2d)/xt.count"); [ "$K2" -gt "$K" ] && K=$K2
F2MAX=$K
for k in $(seq 0 "$F2MAX"); do for mode in fresh reapply; do n=F2_${mode}_$k; prep "$n" "$mode"; echo "$k" > "$(S "$n")/xt.fail-after"
  run "$n" "$T/hub-fw.sh" apply; for f in 4 6; do live_ok "F2 $mode fail after $k" "$(S "$n")/xt.nft.$f" HUB-INPUT; done; done; done
# F2 bound, read from the runs the loop actually made: at its last k nothing failed (both modes rc 0), and one k earlier the last call of the longer mode did
check "F2 bound is not stale: the loop's last k ($F2MAX) is a clean apply in both modes" "0 0" "$(rc "F2_fresh_$F2MAX" 2>&1) $(rc "F2_reapply_$F2MAX" 2>&1)"
j=$((F2MAX - 1)); a=$(cat "$T/F2_fresh_$j.rc" 2>/dev/null); b=$(cat "$T/F2_reapply_$j.rc" 2>/dev/null)
check "F2 bound is tight: at k=$j both modes ran and one still fails its last call" ok "$(case "$a/$b" in [0-9]*/[0-9]*) { [ "$a" != 0 ] || [ "$b" != 0 ]; } && echo ok || echo 'both rc 0';; *) echo "no run at k=$j";; esac)"
# F3 no timer, no build
prep F3; touch "$(S F3)/systemd-run.fails"; run F3 "$T/hub-fw.sh" apply
check "F3 rc 1" 1 "$(rc F3)"; has "F3 says NOT applying" 'NOT applying' "$T/F3.err"
for f in 4 6; do check "F3 v$f nothing built" 0 "$(grep -c HUB-INPUT "$(S F3)/xt.nft.$f")"; done
# F3b the timer starts, then is gone after the 1 s pause (second is-active check): NOT applying, nothing built
prep F3b; touch "$(S F3b)/sleep.kills-timer"; run F3b "$T/hub-fw.sh" apply
check "F3b rc 1" 1 "$(rc F3b)"; has "F3b says NOT applying" 'NOT applying' "$T/F3b.err"
for f in 4 6; do check "F3b v$f nothing built" 0 "$(grep -c HUB-INPUT "$(S F3b)/xt.nft.$f")"; done
# F4 off removes only ours
run F1 "$T/hub-fw.sh" off; check "F4 off rc 0" 0 "$(rc F1)"
for f in 4 6; do check "F4 v$f no HUB-INPUT" 0 "$(grep -c HUB-INPUT "$(S F1)/xt.nft.$f")"; has "F4 v$f Docker's INPUT rule kept" '^-A INPUT -i docker0 -j DOCKER-PRE$' "$(S F1)/xt.nft.$f"; done
# F5 confirm guards
prep F5; run F5 "$T/hub-fw.sh" confirm; check "F5a no timer: rc 1" 1 "$(rc F5)"; has "F5a says no timer" 'NO revert timer active' "$T/F5.err"
run F5 "$T/hub-fw.sh" apply; sed -i '/^-A INPUT -j HUB-INPUT$/d' "$(S F5)/xt.nft.6"; run F5 "$T/hub-fw.sh" confirm; check "F5b jump missing: rc 1" 1 "$(rc F5)"
prep F5c; run F5c "$T/hub-fw.sh" apply; run F5c "$T/hub-fw.sh" confirm; check "F5c ok: rc 0" 0 "$(rc F5c)"; has "F5c confirmed" '^confirmed' "$T/F5c.out"
# F6 boot: build then arm with the marker; no timer without it
prep F6; touch "$T/F6/fw/armed"; run F6 "$T/hub-fw.sh" boot; before "F6 boot builds before arming" "$(S F6)/calls" '^iptables -w -A HUB-INPUT' '^systemd-run '
prep F6b; run F6b "$T/hub-fw.sh" boot; hasnt "F6b no marker: no timer" '^systemd-run ' "$(S F6b)/calls"
# F7 never touches anything else
for n in F1 F5c F6; do hasnt "F7 $n: no policy, INPUT flush, other table, FORWARD, Docker or restore" '( -P | -F INPUT| -t |FORWARD| -[ADINFX] DOCKER|restore)' "$(S $n)/calls"; done
# F8 the spec carries the exact code: the repo script is byte-identical to spec 7.2's block (the repo file, never the FW copy a mutant swaps in)
awk '/^### 7\.2 /{s=1} /^### 7\.3 /{s=0} s&&/^```/{if(b)exit; b=1; next} s&&b' docs/superpowers/specs/2026-11-13-hub-lockdown-design.md > "$T/spec-7.2.sh"
check "F8 spec 7.2 block extracted (not empty)" ok "$([ -s "$T/spec-7.2.sh" ] && echo ok)"
check "F8 tests/hub/lockdown/hub-fw.sh is byte-identical to spec 7.2" "" "$(diff "$T/spec-7.2.sh" "$X" 2>&1)"
for l in '^DefaultDependencies=no$' '^Before=network-pre\.target shutdown\.target$' '^ExecStart=/bin/sh /root/hub-fw/hub-fw\.sh boot$' '^TimeoutStartSec=30s$'; do has "unit: $l" "$l" tests/hub/lockdown/hub-firewall.service; done
exit "$fail"
