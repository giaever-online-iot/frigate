#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
X=$(realpath "${AC:-tests/hub/lockdown/mqtt-anon-check.sh}"); STUBS=$PWD/tests/hub/fixtures/lockdown-stub/mqtt   # its own dir: the bin/ stubs fake sleep
PW=$(head -c 48 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 32)
k() { # NAME MODE [typed password]: one run on a real pty; rc in NAME.rc, the whole terminal transcript in NAME.out
  local n=$1 st=$T/$1; mkdir -p "$st"; echo "$2" > "$st/mode"; echo "hu:$PW" > "$st/users"
  { sleep 1; printf '%s\n' "${3:-$PW}"; sleep 3; } |
    script -qec "env PATH='$STUBS:$PATH' ST='$st' HUBFW_SETTLE=0.5 dash '$X' --user hu --topic homeassistant/w18-test; echo \"rc=\$?\"" /dev/null > "$T/$n.out" 2>&1
  sed -n 's/.*rc=\([0-9]*\).*/\1/p' "$T/$n.out" | tail -1 > "$T/$n.rc"; }
rc() { cat "$T/$1.rc"; }
lint "$X"
k K1 secure;         check "K1 secure: rc 0" 0 "$(rc K1)"; has "K1 PASS" '^PASS' "$T/K1.out"
k K2 open;           check "K2 open broker: rc 1" 1 "$(rc K2)"; has "K2 FAIL-OPEN anonymous" 'FAIL-OPEN: an anonymous publish' "$T/K2.out"
k K3 down;           check "K3 broker down: rc 2" 2 "$(rc K3)"; has "K3 INCONCLUSIVE" 'INCONCLUSIVE' "$T/K3.out"; hasnt "K3 never PASS" '^PASS' "$T/K3.out"
k K4 wrongpw-open;   check "K4 any password works: rc 1" 1 "$(rc K4)"; has "K4 FAIL-OPEN wrong password" 'FAIL-OPEN: a wrong-password' "$T/K4.out"
k K9 anon-read-open; check "K9 anonymous reader: rc 1" 1 "$(rc K9)"; has "K9 FAIL-OPEN anonymous subscriber" 'FAIL-OPEN: an anonymous subscriber' "$T/K9.out"
k K10 secure x9typo; check "K10 maintainer mistyped the password: rc 2, not PASS" 2 "$(rc K10)"
for n in K1 K2 K4 K9; do hasnt "$n password never in the transcript" "$PW" "$T/$n.out"; done
setsid -w env PATH="$STUBS:$PATH" ST="$T/K1" dash "$X" --user hu --topic x < /dev/null > "$T/K6.out" 2>&1; check "K6 no terminal: rc 2" 2 $?
has "K6 says why (not a silent dash exit)" "maintainer's own terminal" "$T/K6.out"
env PATH="$STUBS:$PATH" ST="$T/K1" dash "$X" --user hu --topic 'frigate/#' < /dev/null > /dev/null 2>&1; check "K11 wildcard topic: rc 2" 2 $?
has "K8 the anonymous publish carries no login" '^nanomq.cli pub user=ANON pwgiven=no$' "$T/K1/calls"
sleep 0.5; alive=0; for p in $(cat "$T"/K*/sub.pids 2>/dev/null); do kill -0 "$p" 2>/dev/null && alive=$((alive + 1)); done
check "K7 no subscriber left running" 0 "$alive"
exit "$fail"
