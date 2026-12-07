#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
X=$(realpath "${HH:-tests/hub/lockdown/hub-health.sh}"); Q=tests/hub/lockdown/ssh-fresh-check.sh; STUBS=$PWD/tests/hub/fixtures/lockdown-stub
hub() { # NAME: a healthy hub (up 2 days, persistent journal with 3 boots, rw disk, rpi_volt alarm 0, ufw on, shield down)
  local H=$T/$1; mkdir -p "$H/st" "$H/sys/class/hwmon/hwmon0" "$H/proc" "$H/etc/ufw"; : > "$H/st/calls"
  echo "172800.00 1000.00" > "$H/proc/uptime"; echo rpi_volt > "$H/sys/class/hwmon/hwmon0/name"; echo 0 > "$H/sys/class/hwmon/hwmon0/in0_lcrit_alarm"
  echo "Nov 19 kernel: Booting Linux" > "$H/st/j.kb"; : > "$H/st/j.k24"; printf ' -2 a\n -1 b\n  0 c\n' > "$H/st/j.boots"
  echo "rw,relatime" > "$H/st/mnt.opts"; echo ENABLED=yes > "$H/etc/ufw/ufw.conf"; touch "$H/st/xt.nft.4"; }
run() { local H=$T/$1; env PATH="$STUBS/bin:$PATH" ST="$H/st" HUBFW_SYS="$H/sys" HUBFW_PROC="$H/proc" HUBFW_UFW_ETC="$H/etc" dash "$X" > "$T/$1.out" 2>&1; echo $? > "$T/$1.rc"; }
rc() { cat "$T/$1.rc"; }
lint "$X"; lint "$Q"
hub E1; run E1; check "E1 healthy: rc 0" 0 "$(rc E1)"; has "E1 OK" '^verdict OK$' "$T/E1.out"
hub E2; echo "kernel: hwmon hwmon0: Undervoltage detected!" > "$T/E2/st/j.k24"; run E2; check "E2 undervoltage: rc 1" 1 "$(rc E2)"; has "E2 STOP undervoltage" '^verdict STOP:.* undervoltage' "$T/E2.out"
hub E3; echo 1 > "$T/E3/sys/class/hwmon/hwmon0/in0_lcrit_alarm"; run E3; has "E3 alarm: STOP" '^verdict STOP:.*undervoltage-alarm' "$T/E3.out"
hub E4; echo "ro,relatime" > "$T/E4/st/mnt.opts"; run E4; has "E4 read-only: STOP" '^verdict STOP:.*writable-not-rw' "$T/E4.out"
hub E5; echo "EXT4-fs error (device mmcblk0p4): bad" >> "$T/E5/st/j.kb"; run E5; has "E5 fs error: STOP" '^verdict STOP:.*disk-errors' "$T/E5.out"
hub E6; echo "600.00 10.00" > "$T/E6/proc/uptime"; run E6; check "E6 booted 10 min ago: rc 0" 0 "$(rc E6)"; has "E6 WARN" '^verdict WARN:.*booted-10-min-ago' "$T/E6.out"
hub E7; rm -r "$T/E7/sys/class/hwmon/hwmon0"; run E7; has "E7 no rpi hwmon: n/a" '^throttle-alarm n/a$' "$T/E7.out"; check "E7 n/a is not a STOP" 0 "$(rc E7)"
check "E8 the gate never writes" 0 "$(grep -vE '^[[:space:]]*#' "$X" | grep -cE '(>[[:space:]]*[^&/ ]|> *"|\b(rm|touch|mv|tee)\b|sed -i)' || true)"
hub E9; touch "$T/E9/st/j.unreadable"; run E9; check "E9 journal unreadable: rc 1" 1 "$(rc E9)"; has "E9 STOP unreadable" '^verdict STOP:.*journal-unreadable' "$T/E9.out"
hub E10; echo "  0 c" > "$T/E10/st/j.boots"; echo "36000.00 1.00" > "$T/E10/proc/uptime"; run E10; has "E10 volatile journal, up 10 h: STOP" '^verdict STOP:.*volatile-journal' "$T/E10.out"
hub E11; echo "INFO: task jbd2/mmcblk0p4:123 blocked for more than 120 seconds." >> "$T/E11/st/j.kb"; run E11; has "E11 hung disk: STOP" '^verdict STOP:.*disk-errors' "$T/E11.out"
hub E12; touch "$T/E12/st/unit.failed"; echo '-A INPUT -j HUB-BOOT' > "$T/E12/st/xt.nft.4"; run E12
has "E12 failed bootcheck and shield up: WARN" '^verdict WARN:.*bootcheck-failed.*shield-still-up' "$T/E12.out"; has "E12 shield line" '^shield up$' "$T/E12.out"
hub E13; echo '-A INPUT -j HUB-BOOT' > "$T/E13/st/xt.nft.6"; run E13   # only the v6 shield is still up, after 2 days
has "E13 v6 shield up only: WARN" '^verdict WARN:.*shield-still-up' "$T/E13.out"; has "E13 v6 line" '^shield6 up$' "$T/E13.out"; has "E13 v4 line stays down" '^shield down$' "$T/E13.out"
hub E14; echo '-A INPUT -j HUB-BOOT' > "$T/E14/st/xt.nft.6"; echo "300.00 10.00" > "$T/E14/proc/uptime"; echo ENABLED=yes > "$T/E14/etc/ufw/ufw.conf"; run E14   # v6 shield up 5 min after boot: normal
has "E14 v6 shield up at 5 min: no shield warning" '^verdict WARN: booted-5-min-ago$' "$T/E14.out"; has "E14 v6 line up" '^shield6 up$' "$T/E14.out"
# R6: every disk-error alternative with a real kernel line; a benign mmc line must not STOP; a failed journal query is a STOP
n=0; while IFS= read -r line; do n=$((n+1)); hub "D$n"; echo "$line" >> "$T/D$n/st/j.kb"; run "D$n"
  check "D$n disk line STOPs: rc 1" 1 "$(rc "D$n")"; has "D$n disk-errors reason ($line)" '^verdict STOP:.*disk-errors' "$T/D$n.out"
done <<'LINES'
Buffer I/O error on dev mmcblk0p2, logical block 0, async page read
blk_update_request: I/O error, dev mmcblk0, sector 123
EXT4-fs (mmcblk0p2): Remounting filesystem read-only
mmc0: Timeout waiting for hardware interrupt.
mmcblk0: error -84 transferring data, sector 123, nr 8, cmd response 0x900, card status 0xc00
mmcblk0: timed out sending r/w cmd command, card status 0x400900
LINES
hub N1; echo "mmc0: new high speed SDHC card at address aaaa" >> "$T/N1/st/j.kb"; run N1
check "N1 benign mmc line: rc 0" 0 "$(rc N1)"; hasnt "N1 benign mmc line is no disk error" '^verdict.*disk-errors' "$T/N1.out"
hub F1; touch "$T/F1/st/j.fail.since"; run F1; check "F1 24h query fails: rc 1" 1 "$(rc F1)"; has "F1 STOP journal-query-failed" '^verdict STOP:.*journal-query-failed' "$T/F1.out"
hub F2; touch "$T/F2/st/j.fail.scan"; run F2; check "F2 this-boot scan fails: rc 1" 1 "$(rc F2)"; has "F2 STOP journal-query-failed" '^verdict STOP:.*journal-query-failed' "$T/F2.out"
mkdir -p "$T/Q/st"; : > "$T/Q/st/calls"; q() { echo "$1" > "$T/Q/st/ssh.out"; echo "$2" > "$T/Q/st/ssh.rc"; ST="$T/Q/st" HUBFW_SSH="$STUBS/ssh/ssh" dash "$Q" hub-test > "$T/Q.out" 2>&1; echo $?; }
check "Q2 exact token: PASS rc 0" 0 "$(q fresh-ssh-ok 0)"; check "Q2 other output: rc 1" 1 "$(q 'fresh-ssh-ok extra' 0)"; check "Q2 ssh fails: rc 1" 1 "$(q '' 255)"
has "Q1 never multiplexed" 'ControlMaster=no -o ControlPath=none' "$T/Q/st/calls"; has "Q1 never a password prompt" 'PasswordAuthentication=no' "$T/Q/st/calls"
dash "$Q" > /dev/null 2>&1; check "Q3 no target: rc 2" 2 $?
exit "$fail"
