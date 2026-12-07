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
# R3 (controller ruling): INT/TERM must END the script (130/143), never go on and read (and echo) the next typed line, and leave no subscriber behind
SECRET=visibleSecret$PW
sigk() { # NAME INT|TERM prompt|settle: the signal arrives at the password prompt, or while the subscribers wait out the settle
  local n=$1 how=$2 when=$3 st=$T/$1 topic=homeassistant/w18-sig-$1 run cmd; mkdir -p "$st"; echo secure > "$st/mode"; echo "hu:$PW" > "$st/users"
  run="env PATH='$STUBS:$PATH' ST='$st' HUBFW_SETTLE=4 dash '$X' --user hu --topic $topic"
  if [ "$how" = INT ]; then cmd="trap : INT; $run; echo \"rc=\$?\""; else cmd="$run & p=\$!; sleep $([ "$when" = prompt ] && echo 1.5 || echo 2); kill -TERM \$p; wait \$p; echo \"rc=\$?\""; fi
  { sleep 1; if [ "$when" = settle ]; then printf '%s\n' "$PW"; sleep 0.5; fi; if [ "$how" = INT ]; then printf '\003\n'; fi; sleep 1; printf '%s\n' "$SECRET"; sleep 3; } |
    script -qec "$cmd" /dev/null > "$T/$n.out" 2>&1
  sed -n 's/.*rc=\([0-9]*\).*/\1/p' "$T/$n.out" | tail -1 > "$T/$n.rc"
  sleep 0.5; stray=$(pgrep -fc "nanomq.cli sub .*$topic"); stray=${stray:-0}
  check "$n rc $([ "$how" = INT ] && echo 130 || echo 143) at the $when" "$([ "$how" = INT ] && echo 130 || echo 143)" "$(rc "$n")"
  if [ "$when" = prompt ]; then hasnt "$n secret never shown" "$SECRET" "$T/$n.out"; fi   # at the settle echo is legitimately back on and dash defers the trap until its foreground sleep ends
  hasnt "$n never PASS after the signal" '^PASS' "$T/$n.out"
  check "$n no subscriber left running" 0 "$stray"; }
sigk R1 INT prompt
sigk R2 TERM prompt
sigk R3 INT settle
sigk R4 TERM settle
# R4: FAIL-OPEN outranks INCONCLUSIVE (a leak with the logged-in control missing is rc 1, never 2); EOF or no stty is rc 2 and nothing is published
k K12 anon-pub-open; check "K12 anonymous publish, no control: rc 1 not 2" 1 "$(rc K12)"; has "K12 FAIL-OPEN anonymous" 'FAIL-OPEN: an anonymous publish' "$T/K12.out"
k K13 wrongpw-leak;  check "K13 wrong-password leak, no control: rc 1 not 2" 1 "$(rc K13)"; has "K13 FAIL-OPEN wrong password" 'FAIL-OPEN: a wrong-password' "$T/K13.out"
eofk() { local n=$1 st=$T/$1 path=$2; mkdir -p "$st"; echo secure > "$st/mode"; echo "hu:$PW" > "$st/users"
  { sleep 1; printf '\004'; sleep 2; } |
    script -qec "env PATH='$path' ST='$st' HUBFW_SETTLE=0.5 dash '$X' --user hu --topic homeassistant/w18-test; echo \"rc=\$?\"" /dev/null > "$T/$n.out" 2>&1
  sed -n 's/.*rc=\([0-9]*\).*/\1/p' "$T/$n.out" | tail -1 > "$T/$n.rc"; }
eofk K14 "$STUBS:$PATH"; check "K14 EOF at the password prompt: rc 2" 2 "$(rc K14)"; check "K14 no client started" 0 "$(cat "$T/K14/calls" 2>/dev/null | wc -l)"; hasnt "K14 never PASS" '^PASS' "$T/K14.out"
eofk K15 "$PWD/tests/hub/fixtures/lockdown-stub/nostty:$STUBS:$PATH"; check "K15 stty -echo fails: rc 2" 2 "$(rc K15)"; check "K15 no client started" 0 "$(cat "$T/K15/calls" 2>/dev/null | wc -l)"
exit "$fail"
