#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
X=${SHIELD:-tests/hub/lockdown/hub-fw-shield.sh}; STUBS=$PWD/tests/hub/fixtures/lockdown-stub/bin
sh_run() { local n=$1; shift; mkdir -p "$T/$n"; [ -e "$T/$n/xt.nft.4" ] || printf -- '-P INPUT ACCEPT\n-A INPUT -i docker0 -j DOCKER-PRE\n' | tee "$T/$n/xt.nft.4" > "$T/$n/xt.nft.6"
  env PATH="$STUBS:$PATH" ST="$T/$n" timeout 30 dash "$X" "$@" > "$T/$n.out" 2> "$T/$n.err"; echo $? > "$T/$n.rc"; }
chain() { grep -E "^-A $3 " "$T/$1/xt.nft.$2"; }   # NAME FAM CHAIN
lint "$X"
# S1 exact chain, both families, DROP last, jump first in INPUT (D18's list, in order)
sh_run S1 shield; check "S1 rc 0" 0 "$(cat "$T/S1.rc")"
check "S1 v4 chain" "$(printf '%s\n' '-A HUB-BOOT -i lo -j ACCEPT' '-A HUB-BOOT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT' \
  '-A HUB-BOOT -p udp --sport 67 --dport 68 -j ACCEPT' '-A HUB-BOOT -p tcp --dport 22 -j ACCEPT' '-A HUB-BOOT -j DROP')" "$(chain S1 4 HUB-BOOT)"
check "S1 v6 chain" "$(printf '%s\n' '-A HUB-BOOT -i lo -j ACCEPT' '-A HUB-BOOT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT' \
  '-A HUB-BOOT -p ipv6-icmp -j ACCEPT' '-A HUB-BOOT -s fe80::/10 -p udp --sport 547 --dport 546 -j ACCEPT' '-A HUB-BOOT -p tcp --dport 22 -j ACCEPT' '-A HUB-BOOT -j DROP')" "$(chain S1 6 HUB-BOOT)"
for f in 4 6; do check "S1 v$f jump is INPUT rule 1" '-A INPUT -j HUB-BOOT' "$(grep -m1 '^-A INPUT ' "$T/S1/xt.nft.$f")"; done
# S2 a write failure at ANY point never leaves a jump to a chain that drops before allowing SSH.
# A full shield is 17 mutating calls (v4: -N -F 5x-A -I; v6: -N -F 6x-A -I): fail after k = 0..16 must exit 1, k = 17 must succeed.
for k in $(seq 0 17); do n=S2_$k; mkdir -p "$T/$n"; echo "$k" > "$T/$n/xt.fail-after"; sh_run "$n" shield
  for f in 4 6; do live_ok "S2 fail after $k" "$T/$n/xt.nft.$f" HUB-BOOT; done
  if [ "$k" -lt 17 ]; then check "S2 fail after $k: rc 1" 1 "$(cat "$T/$n.rc")"; else check "S2 no failure: rc 0" 0 "$(cat "$T/$n.rc")"; fi; done
# S3 the jump is inserted only after the DROP is in place
before "S3 v4 DROP appended before the jump" "$T/S1/calls" '^iptables -w -A HUB-BOOT -j DROP' '^iptables -w -I INPUT 1 -j HUB-BOOT'
# S4 idempotent
sh_run S1 shield; for f in 4 6; do check "S4 v$f one jump after two runs" 1 "$(grep -cx -- '-A INPUT -j HUB-BOOT' "$T/S1/xt.nft.$f")"; done
sh_run S1 status; has "S4 status up" '^shield v4: up$' "$T/S1.out"
# S5 lift removes only ours; idempotent
sh_run S1 lift; check "S5 lift rc 0" 0 "$(cat "$T/S1.rc")"
for f in 4 6; do check "S5 v$f no HUB-BOOT left" 0 "$(grep -c HUB-BOOT "$T/S1/xt.nft.$f")"; has "S5 v$f other INPUT rule kept" '^-A INPUT -i docker0 -j DOCKER-PRE$' "$T/S1/xt.nft.$f"; done
sh_run S1 lift; check "S5 second lift rc 0" 0 "$(cat "$T/S1.rc")"
# S6 never anything else
hasnt "S6 no policy, no INPUT flush, no table switch, no Docker, no restore" '( -P | -F INPUT| -t | DOCKER|restore)' "$T/S1/calls"
# the units (spec 7.8)
for l in '^DefaultDependencies=no$' '^Before=network-pre\.target shutdown\.target$' '^Wants=network-pre\.target$' '^ExecStart=/bin/sh /root/hub-fw/hub-fw-shield\.sh shield$' '^RemainAfterExit=yes$' '^TimeoutStartSec=30s$'; do
  has "U shield unit: $l" "$l" tests/hub/lockdown/hub-fw-shield.service; done
for l in '^After=snap\.ufw\.srv\.service hub-fw-shield\.service$' '^ExecStart=/bin/sh /root/hub-fw/ufw-guard\.sh bootcheck$' '^Type=oneshot$' '^TimeoutStartSec=300s$' '^WantedBy=multi-user\.target$'; do
  has "U lift unit: $l" "$l" tests/hub/lockdown/hub-fw-lift.service; done
# S2 (fix wave 1) lift must report failure while the shield stays up
sh_run X2 shield; echo 0 > "$T/X2/xt.fail-after"; rm -f "$T/X2/xt.count"; sh_run X2 lift
check "X2 lift that cannot remove the jump: rc 1" 1 "$(cat "$T/X2.rc")"; check "X2 jump really still there" 1 "$(grep -cx -- '-A INPUT -j HUB-BOOT' "$T/X2/xt.nft.4")"
has "X2 says the jump could not be removed" 'could NOT be removed' "$T/X2.err"
sh_run X2 status; has "X2 status still up" '^shield v4: up$' "$T/X2.out"
# N6: a live jump to a chain that lost its rules is not "already up": rebuild it, keep one jump
sh_run X3 shield; sed -i '/^-A HUB-BOOT /d' "$T/X3/xt.nft.4"; sh_run X3 shield
check "X3 rebuilt chain behind a live jump" "$(printf '%s\n' '-A HUB-BOOT -i lo -j ACCEPT' '-A HUB-BOOT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT' \
  '-A HUB-BOOT -p udp --sport 67 --dport 68 -j ACCEPT' '-A HUB-BOOT -p tcp --dport 22 -j ACCEPT' '-A HUB-BOOT -j DROP')" "$(chain X3 4 HUB-BOOT)"
check "X3 still one jump" 1 "$(grep -cx -- '-A INPUT -j HUB-BOOT' "$T/X3/xt.nft.4")"; has "X3 DROP last" '^-A HUB-BOOT -j DROP$' "$T/X3/xt.nft.4"
exit "$fail"
