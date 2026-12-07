#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'chmod -R u+w "$T"; rm -rf "$T"' EXIT
G=${GUARD:-tests/hub/lockdown/ufw-guard.sh}; STUBS=$PWD/tests/hub/fixtures/lockdown-stub/bin
new_hub() { local H=$T/$1; mkdir -p "$H/st" "$H/fw" "$H/etc/ufw" "$H/proc"; chmod 700 "$H/fw"
  printf 'ENABLED=%s\nLOGLEVEL=low\n' "${2:-no}" > "$H/etc/ufw/ufw.conf"
  cp tests/hub/fixtures/lockdown/before.rules tests/hub/fixtures/lockdown/before6.rules "$H/etc/ufw/"
  printf '*filter\n-A ufw-user-input -p tcp --dport 22 -j ACCEPT\nCOMMIT\n' > "$H/etc/ufw/user.rules"
  printf '*filter\n-A ufw6-user-input -p tcp --dport 22 -j ACCEPT\nCOMMIT\n' > "$H/etc/ufw/user6.rules"
  mkdir -p "$H/etc/default" "$H/proc/sys/kernel/random"
  printf 'IPV6=yes\nDEFAULT_INPUT_POLICY="DROP"\nDEFAULT_OUTPUT_POLICY="ACCEPT"\nDEFAULT_FORWARD_POLICY="ACCEPT"\nMANAGE_BUILTINS=no\n' > "$H/etc/default/ufw"
  echo "100.00 50.00" > "$H/proc/uptime"; echo boot-1 > "$H/proc/sys/kernel/random/boot_id"   # the change is armed at tick 10000 (CLK_TCK 100)
  printf 'cpu 0\nbtime %s\n' "$(( $(date +%s) - 100 ))" > "$H/proc/stat"                    # booted 100 s ago: tick 20000 is 100 s from now
  proc "$H/proc" 1 0 systemd 1; proc "$H/proc" 900 1 sshd-session 5000; proc "$H/proc" 950 900 bash 5001; proc "$H/proc" 990 950 sudo 5002
  proc "$H/proc" 700 1 sshd-session 20000; proc "$H/proc" 790 700 sudo 20001        # a second connection, opened AFTER the change
  [ "${2:-no}" = yes ] && ST=$H/st HUBFW_UFW_ETC=$H/etc "$STUBS/ufw" --force enable > /dev/null
  : > "$H/st/calls"; }   # every case starts with an empty call log (setup calls are not the code under test)
genv() { local H=$T/$1; echo PATH="$STUBS:$PATH" ST="$H/st" HUBFW_DIR="$H/fw" HUBFW_UFW="$STUBS/ufw" HUBFW_UFW_ETC="$H/etc" HUBFW_PROC="$H/proc" \
  HUBFW_PID="${PID:-990}" HUBFW_SELF="$(realpath "$G")" HUBFW_SHIELD="$STUBS/hub-fw-shield.sh"; }
# (the mutation script copies the guard to "$M/ufw-guard.sh", so the basename, and every 'ufw-guard\.sh revert$' check, still hold)
g()    { local n=$1; shift; env $(genv "$n") timeout 30 dash "$G" "$@" > "$T/$n.out" 2> "$T/$n.err"; echo $? > "$T/$n.rc"; }
fire() { env $(genv "$1") sh -c "$(cat "$T/$1/st/timer.cmd")" > "$T/$1.fire" 2>&1; }
rc()   { cat "$T/$1.rc"; }; S() { echo "$T/$1/st"; }
uactive() { [ -e "$(S "$1")/ufw.enabled" ] && echo active || echo inactive; }
timer()   { [ -e "$(S "$1")/timer.active" ] && echo yes || echo no; }
pol()  { grep -E "^-P $3 " "$(S "$1")/xt.legacy.$2" | awk '{print $3}'; }  # NAME FAM CHAIN

lint "$G"
# L1 enable from inactive: arm first, then enable; marker and timer present
new_hub L1; g L1 enable
check "L1 enable: rc 0" 0 "$(rc L1)"; has "L1 says ENABLED" '^ENABLED\.' "$T/L1.out"
check "L1 ufw active" active "$(uactive L1)"; check "L1 timer active" yes "$(timer L1)"
has "L1 timer runs revert" 'ufw-guard\.sh revert$' "$(S L1)/timer.cmd"
before "L1 timer armed before ufw enable" "$(S L1)/calls" '^systemd-run ' '^ufw --force enable'
check "L1 marker present" yes "$([ -e "$T/L1/fw/armed" ] && echo yes)"
# L2 no confirm: the timer fires and reverts (the brief's lock-out safeguard; M1 must turn this red)
fire L1
check "L2 after fire: ufw inactive" inactive "$(uactive L1)"
check "L2 legacy INPUT v4 ACCEPT" ACCEPT "$(pol L1 4 INPUT)"; check "L2 legacy INPUT v6 ACCEPT" ACCEPT "$(pol L1 6 INPUT)"
check "L2 marker removed" no "$([ -e "$T/L1/fw/armed" ] && echo yes || echo no)"; has "L2 says reverted" '^reverted:' "$T/L1.fire"
# L3 confirm from a fresh connection stops the timer, ufw stays
new_hub L3; g L3 enable; PID=790 g L3 confirm
check "L3 confirm: rc 0" 0 "$(rc L3)"; check "L3 ufw stays active" active "$(uactive L3)"; check "L3 timer stopped" no "$(timer L3)"
check "L3 marker removed" no "$([ -e "$T/L3/fw/armed" ] && echo yes || echo no)"
# L4 no timer => no enable
new_hub L4; touch "$(S L4)/systemd-run.fails"; g L4 enable
check "L4 rc 1" 1 "$(rc L4)"; has "L4 says NOT enabling" 'NOT enabling' "$T/L4.err"; hasnt "L4 never enabled" '^ufw --force enable' "$(S L4)/calls"
# L5 enable while active; L7/L8 arm
new_hub L5 yes; g L5 enable; check "L5 enable on active: rc 1" 1 "$(rc L5)"
new_hub L7 yes; g L7 arm; check "L7 arm on active: rc 0" 0 "$(rc L7)"; has "L7 ARMED" '^ARMED\.' "$T/L7.out"; hasnt "L7 no enable" '^ufw --force enable' "$(S L7)/calls"
new_hub L8; g L8 arm; check "L8 arm on inactive: rc 1" 1 "$(rc L8)"
# L6 base rules did not load => immediate revert
new_hub L6; touch "$(S L6)/ufw.no-base"; g L6 enable
check "L6 rc 1" 1 "$(rc L6)"; has "L6 reverting now" 'reverting now' "$T/L6.err"; check "L6 ufw inactive" inactive "$(uactive L6)"; check "L6 timer stopped" no "$(timer L6)"
# L9 confirm without a timer: two distinct messages
new_hub L9a yes; PID=790 g L9a confirm; check "L9a rc 1" 1 "$(rc L9a)"; has "L9a never armed" 'ufw is ACTIVE' "$T/L9a.err"
new_hub L9b; PID=790 g L9b confirm; check "L9b rc 1" 1 "$(rc L9b)"; has "L9b already reverted" 'ufw is DISABLED' "$T/L9b.err"
# L10 confirm refuses when base rules are missing; timer keeps running
new_hub L10; g L10 enable; sed -i '/ESTABLISHED/d' "$(S L10)/xt.legacy.4"; PID=790 g L10 confirm
check "L10 rc 1" 1 "$(rc L10)"; check "L10 timer still active" yes "$(timer L10)"
# L11 revert with a failing ufw disable: ENABLED=no by hand, policies open, marker kept, rc 1
new_hub L11 yes; g L11 arm; touch "$(S L11)/ufw.disable-fails"; g L11 revert
check "L11 rc 1" 1 "$(rc L11)"; has "L11 ENABLED=no on disk" '^ENABLED=no$' "$T/L11/etc/ufw/ufw.conf"
check "L11 INPUT v4 ACCEPT" ACCEPT "$(pol L11 4 INPUT)"; check "L11 marker kept" yes "$([ -e "$T/L11/fw/armed" ] && echo yes)"
# L12 D16: FORWARD follows Docker's legacy chains
new_hub L12a yes; echo '-N DOCKER' >> "$(S L12a)/xt.legacy.4"; g L12a revert; check "L12a docker legacy v4 => FORWARD DROP" DROP "$(pol L12a 4 FORWARD)"
new_hub L12b yes; g L12b revert; check "L12b no docker legacy => FORWARD ACCEPT" ACCEPT "$(pol L12b 4 FORWARD)"
# L13 the revert fires between confirm's checks and its stop
new_hub L13; g L13 enable; touch "$(S L13)/fire-on-stop"; PID=790 g L13 confirm
check "L13 rc 1" 1 "$(rc L13)"; has "L13 says fired while confirming" 'fired while confirming' "$T/L13.err"
# --- Amendment 1 (D8): checked, durable writes ---
# H1 a disk that takes no writes refuses the change (skipped as root: chmod does not bind root)
if [ "$(id -u)" != 0 ]; then
  new_hub H1 yes; chmod 500 "$T/H1/fw"; g H1 arm
  check "H1 read-only dir: arm rc 1" 1 "$(rc H1)"; has "H1 says disk" 'not taking writes' "$T/H1.err"; hasnt "H1 no timer started" '^systemd-run ' "$(S H1)/calls"
  new_hub H1e; chmod 500 "$T/H1e/fw"; g H1e enable; hasnt "H1e read-only dir: never enables" '^ufw --force enable' "$(S H1e)/calls"
  new_hub H1c yes; mkdir -p "$T/H1c/fw/backup"; chmod 500 "$T/H1c/fw"; g H1c arm   # the backups can be written, the marker cannot
  check "H1c marker write fails: arm rc 1" 1 "$(rc H1c)"; hasnt "H1c no timer without the marker" '^systemd-run ' "$(S H1c)/calls"
fi
# H2 the marker is on disk and synced before the timer is armed (M7 must turn this red)
new_hub H2; g H2 enable
before "H2 a sync with the marker present, before systemd-run" "$(S H2)/calls" '^sync .*marker=yes' '^systemd-run '
has "H2 systemd-run saw the marker" '^systemd-run .*marker=yes' "$(S H2)/calls"
# H3 marker content
has "H3 marker names the arming connection" '^conn=900:5000$' "$T/H2/fw/armed"; has "H3 marker has armed-at" '^armed-at=20[0-9-]+T' "$T/H2/fw/armed"
has "H3 marker has the boot id" '^boot-id=boot-1$' "$T/H2/fw/armed"; has "H3 marker has the tick of the change" '^armed-ticks=10000$' "$T/H2/fw/armed"
# --- Amendment 1 (D8): confirm enforces a fresh connection ---
PID=990 g H2 confirm; check "H4 same connection: rc 1" 1 "$(rc H2)"; has "H4 says opened before the change" 'opened before the change' "$T/H2.err"
proc "$T/H2/proc" 991 900 bash 6000; PID=991 g H2 confirm; check "H4b multiplexed channel: rc 1" 1 "$(rc H2)"
check "H4 timer still active" yes "$(timer H2)"
proc "$T/H2/proc" 500 1 login 400; PID=500 g H2 confirm; check "H6 no ssh ancestor: rc 1" 1 "$(rc H2)"; has "H6 says not from SSH" 'not from an SSH connection' "$T/H2.err"
proc "$T/H2/proc" 900 1 sshd-session 99999; PID=990 g H2 confirm; check "H9 reused pid, new start time: rc 0" 0 "$(rc H2)"
new_hub H8; g H8 enable; proc "$T/H8/proc" 600 1 sshd 20500; proc "$T/H8/proc" 690 600 sudo 20501; PID=690 g H8 confirm
check "H8 old-style sshd ancestor: rc 0" 0 "$(rc H8)"
# --- Amendment 1 (D8): confirm checks what the next boot loads ---
new_hub H10; g H10 enable; printf '*filter\n-A ufw-user-input -p tcp\n' > "$T/H10/etc/ufw/user.rules"; PID=790 g H10 confirm
check "H10 truncated user.rules: rc 1" 1 "$(rc H10)"; has "H10 says persisted" 'persisted rules incomplete' "$T/H10.err"; check "H10 timer still active" yes "$(timer H10)"
new_hub H11; g H11 enable; sed -i 's/^ENABLED=.*/ENABLED=no/' "$T/H11/etc/ufw/ufw.conf"; PID=790 g H11 confirm
check "H11 ENABLED not yes on disk: rc 1" 1 "$(rc H11)"
new_hub H12; g H12 enable; : > "$(S H12)/calls"; PID=790 g H12 confirm
before "H12 confirm syncs before stopping the timer" "$(S H12)/calls" '^sync' '^systemctl stop hub-ufw-revert\.timer'
check "H12 a sync after the timer stop (marker removal made durable)" 1 "$(awk '/^systemctl stop hub-ufw-revert\.timer/{s=1} s&&/^sync/{print 1; exit}' "$(S H12)/calls")"
# S3 revert opens legacy INPUT before it calls `ufw disable` (a ufw stuck in disk I/O must not keep SSH closed)
new_hub X3 yes; g X3 revert; before "X3 INPUT ACCEPT before ufw disable" "$(S X3)/calls" '^iptables-legacy -P INPUT ACCEPT' '^ufw disable'
# S4 enable writes the SSH allow into before*.rules first, and refuses without it
new_hub X4; g X4 enable; check "X4 enable rc 0" 0 "$(rc X4)"
has "X4 v4 SSH allow written by enable" '^-A ufw-before-input -p tcp --dport 22 -j ACCEPT$' "$T/X4/etc/ufw/before.rules"
has "X4 v6 SSH allow written by enable" '^-A ufw6-before-input -p tcp --dport 22 -j ACCEPT$' "$T/X4/etc/ufw/before6.rules"
new_hub X4b; sed -i '/RELATED,ESTABLISHED/d' "$T/X4b/etc/ufw/before6.rules"; g X4b enable
check "X4b no anchor: rc 1" 1 "$(rc X4b)"; has "X4b says NOT enabling" 'NOT enabling' "$T/X4b.err"; hasnt "X4b never enabled" '^ufw --force enable' "$(S X4b)/calls"
# S5 confirm wants a connection opened after the change, and a marker that says when that was
new_hub X5; g X5 enable; proc "$T/X5/proc" 800 1 sshd-session 8000; proc "$T/X5/proc" 890 800 sudo 8001
PID=890 g X5 confirm; check "X5a another connection, but opened before the change: rc 1" 1 "$(rc X5)"
: > "$T/X5/fw/armed"; PID=790 g X5 confirm; check "X5b empty marker: rc 1" 1 "$(rc X5)"; has "X5b says when" 'does not say when' "$T/X5.err"
printf 'conn=900:5000\nboot-id=boot-1\narmed-ticks=x\n' > "$T/X5/fw/armed"; PID=790 g X5 confirm; check "X5c garbage ticks: rc 1" 1 "$(rc X5)"
check "X5 timer still active" yes "$(timer X5)"
# S7 confirm checks default/ufw too
new_hub X7; g X7 enable; sed -i '/^DEFAULT_FORWARD_POLICY/d' "$T/X7/etc/default/ufw"; PID=790 g X7 confirm
check "X7 default/ufw incomplete: rc 1" 1 "$(rc X7)"; has "X7 says persisted" 'persisted rules incomplete' "$T/X7.err"
# S5 (wall clock): a connection opened after arm but before the last edit of the firewall files proves nothing
new_hub X8; g X8 enable; touch -d "@$(( $(date +%s) + 500 ))" "$T/X8/etc/ufw/user.rules"; PID=790 g X8 confirm
check "X8 connection older than the last edit: rc 1" 1 "$(rc X8)"; has "X8 says older than the last firewall change" 'older than the last firewall change' "$T/X8.err"
# S7: default/ufw without IPV6
new_hub X7b; g X7b enable; sed -i '/^IPV6=/d' "$T/X7b/etc/default/ufw"; PID=790 g X7b confirm; check "X7b default/ufw without IPV6: rc 1" 1 "$(rc X7b)"
# hygiene: the guard never restores or flushes tables, never touches Docker
for n in L1 L3 L6 L11 L12a H2; do hasnt "$n never iptables-restore / flush-all / nat / DOCKER write" '(restore|flush-all| -t nat| -[ADINFX] DOCKER)' "$(S $n)/calls"; done
exit "$fail"
