#!/usr/bin/env bash
# tests/hub/power-check.sh against a fake hub (ssh-exec.sh -> fixtures/stub/ssh -> fixtures/power-responder.sh).
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; fail=0; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
FX=$PWD/tests/hub/fixtures; E=1794000000
A=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa; B=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
LV="Linux version 6.8.0-1017-raspi (buildd@bos03-arm64-012) #18-Ubuntu SMP PREEMPT_DYNAMIC"
# jl FILE BOOT TR OFFSET MSG: one entry at E+OFFSET
jl() { python3 -I -c 'import json, sys; print(json.dumps({"t": float(sys.argv[2]), "boot": sys.argv[3], "tr": sys.argv[4], "msg": sys.argv[5]}))' x "$((E + $4))" "$2" "$3" "$5" >> "$1"; }
# base FILE: boot A running across the window start (a kernel entry before E: the reach-back), healthy
base() { : > "$1"; jl "$1" $A kernel -90000 "$LV"; jl "$1" $A kernel -10 "Freeing unused kernel memory: 1024K"
         jl "$1" $A kernel 600 "usb 1-1.3: new high-speed USB device number 4 using xhci_hcd"; jl "$1" $A journal 3600 "systemd[1]: Started x"; }
# newboot FILE: base + a new boot B with its own (synced) stamps after E
newboot() { base "$1"; jl "$1" $B kernel 4000 "$LV"; jl "$1" $B kernel 4010 "EXT4-fs (mmcblk0p2): re-mounted 3f2a."; jl "$1" $B journal 8000 "systemd[1]: Started y"; }
# W-27 F7 (spec §5 test 10): boot B's early lines carry a stale clock (dated E - 4 days), its later ones are synced
stale() { base "$1"; jl "$1" $B kernel -345600 "$LV"; jl "$1" $B kernel -345590 "EXT4-fs (mmcblk0p2): re-mounted 3f2a."
          jl "$1" $B journal 7200 "systemd-timesyncd[1]: Contacted time server"; jl "$1" $B journal 9000 "systemd[1]: Started y"; }
run() {  # run NAME [env...] -- args
  local n=$1; shift; local -a e=(); while [ "$1" != -- ]; do e+=("$1"); shift; done; shift
  mkdir -p "$T/$n/st"; : > "$T/$n/st/log"; : > "$T/$n/st/cmds"; [ -n "${PRE:-}" ] && eval "$PRE"
  env STUB_ST="$T/$n/st" STUB_RESPONDER="$FX/power-responder.sh" M7C_SSH="$FX/stub/ssh" M7C_HUB_SOCK=/run/test/m7c.sock \
    M7C_HUB_TARGET=hub-test PC_JOURNAL="$T/$n.j" "${e[@]}" timeout 30 bash tests/hub/power-check.sh "$@" > "$T/$n.out" 2>&1; echo $? > "$T/$n.rc"
}
rc() { cat "$T/$1.rc"; }; O() { cat "$T/$1.out"; }
PRE='base "$T/$n.j"' run p0 -- --since $E;            check "clean: exit 0" 0 "$(rc p0)"; check "clean: PASS last" "power-check: PASS" "$(O p0 | tail -n 1)"
check "clean: names the window and counts" "power-check: since 2026-11-06T21:20:00Z: undervoltage lines 0, boots 0 (allowed 0)" "$(O p0 | head -n 1)"
# The fake journalctl reads ONE journal (fixtures/power-stub/journalctl); jargs is its argv.
check "the reach-back proof reads the kernel stream (--until, newest first, one entry, with its boot ID)" 1 "$(grep -cx '_TRANSPORT=kernel --until @1794000000 -r -n 1 --no-pager -q -o export' "$T/p0/st/jargs")"
# W-27 SF1: was "reads the kernel transport across boots (no -k, no -b)"; D10 reads each boot with -b <id>, so this pins the D10 form
check "reads the kernel transport, boot by boot (no -k, no --dmesg; --list-boots asked; -b <id> used)" "0 1 1" "$(grep -cE 'journalctl (-k|--dmesg)' "$T/p0/st/cmds") $(grep -c -- '--list-boots' "$T/p0/st/jargs") $(grep -c -- '^_TRANSPORT=kernel -b '"$A"' --since @'"$E"' ' "$T/p0/st/jargs")"
PRE='base "$T/$n.j"; jl "$T/$n.j" $A kernel 700 "hwmon hwmon1: Undervoltage detected!"; jl "$T/$n.j" $A kernel 710 "hwmon hwmon1: Undervoltage detected!"' run p1 -- --since $E
check "undervoltage (any boot in the window): exit 1" 1 "$(rc p1)"; check "says 2" 1 "$(O p1 | grep -c 'undervoltage lines 2')"
PRE='base "$T/$n.j"' run p2 PC_KRC=1 -- --since $E;   check "journalctl fails: INCONCLUSIVE exit 4, never 0" 4 "$(rc p2)"
PRE='base "$T/$n.j"; sed -i "1d" "$T/$n.j"; sed -i "1d" "$T/$n.j"' run p3 -- --since $E; check "journal does not reach back: exit 4" 4 "$(rc p3)"
PRE='base "$T/$n.j"' run p4 PC_GARBLE=1 -- --since $E; check "unparsable answer: exit 4" 4 "$(rc p4)"
PRE='base "$T/$n.j"' run p4b PC_RAW="sudo: unable to resolve host" -- --since $E; check "the hub shell answers no counts: exit 4" 4 "$(rc p4b)"
PRE='newboot "$T/$n.j"' run p5 -- --since $E; check "an unplanned boot in the window: exit 1" 1 "$(rc p5)"
check "a new boot is read whole with -b <id>, never with --since" "1 0" "$(grep -c -- '^_TRANSPORT=kernel -b '"$B"' --no-pager -q -o cat$' "$T/p5/st/jargs") $(grep -c -- '-b '"$B"' --since' "$T/p5/st/jargs")"
PRE='newboot "$T/$n.j"' run p6 -- --since $E --allow-boots 1; check "a planned boot (S11): exit 0" 0 "$(rc p6)"
PRE='touch "$T/$n/st/gone"' run p7 -- --since $E; check "master gone: exit 3" 3 "$(rc p7)"
run p8 -- --since 12x;           check "bad --since: exit 2" 2 "$(rc p8)"; check "usage sends nothing" 0 "$(wc -l < "$T/p8/st/cmds")"
PRE='stale "$T/$n.j"' run sa -- --since $E
check "(a) a boot whose Linux-version line is stale-dated before --since counts: exit 1" 1 "$(rc sa)"
check "(a) says boots 1" 1 "$(O sa | grep -c 'undervoltage lines 0, boots 1 (allowed 0)')"
PRE='stale "$T/$n.j"' run sb -- --since $E --allow-boots 1
check "(a) the same boot, allowed: exit 0" 0 "$(rc sb)"
PRE='stale "$T/$n.j"; jl "$T/$n.j" '"$B"' kernel -345580 "hwmon hwmon1: Undervoltage detected!"' run sc -- --since $E --allow-boots 1
check "(b) a stale-dated undervoltage line in the new boot is counted: exit 1" 1 "$(rc sc)"
check "(b) says undervoltage lines 1" 1 "$(O sc | grep -c 'undervoltage lines 1, boots 1')"
PRE='base "$T/$n.j"' run pl PC_LBFAIL=1 -- --since $E
check "--list-boots fails: INCONCLUSIVE exit 4, never 0" 4 "$(rc pl)"
check "the reach-back reads _BOOT_ID with -o export" 1 "$(grep -c -- '--until @'"$E"' -r -n 1 --no-pager -q -o export' "$T/sa/st/jargs")"
PRE='jl "$T/$n.j" $A kernel -10 x; jl "$T/$n.j" $A kernel 700 "hwmon hwmon1: Undervoltage detected!"; jl "$T/$n.j" $B kernel 4000 "$LV"' run pb PC_LBHEAD=1 -- --since $E
check "--list-boots parses to no boot: INCONCLUSIVE exit 4, never 0" 4 "$(rc pb)"
PRE='newboot "$T/$n.j"' run pe PC_LASTEMPTY=$A -- --since $E
check "a listed boot with no last entry (another is live): INCONCLUSIVE exit 4, never 0" 4 "$(rc pe)"
# W-27 final review F1: B's restored clock lies after A's newest kernel line before --since but still before it, so
# the newest kernel entry at or before --since is B's (its stale undervoltage line): B would be taken as the start boot
# and read from --since only, dropping that line. A, listed first, is the first live boot: fail safe.
misid() { : > "$1"; jl "$1" $A kernel -90000 "$LV"; jl "$1" $A kernel -18000 "Freeing unused kernel memory: 1024K"
          jl "$1" $A journal 300 "systemd[1]: Started x"; jl "$1" $B kernel -600 "$LV"
          jl "$1" $B kernel -595 "hwmon hwmon1: Undervoltage detected!"; jl "$1" $B journal 4000 "systemd-timesyncd[1]: Contacted time server"; }
PRE='misid "$T/$n.j"' run pm -- --since $E --allow-boots 1
check "a new boot taken as the start boot (not the first live boot listed): INCONCLUSIVE exit 4, never 0" 4 "$(rc pm)"
# W-27 final review F3b: one boot's kernel read fails, every other query answers (each per-boot `|| krc=1`)
PRE='newboot "$T/$n.j"' run kb PC_KRC_BOOT=$B -- --since $E --allow-boots 1
check "the new boot's whole kernel read fails (only that query): INCONCLUSIVE exit 4, never 0" 4 "$(rc kb)"
PRE='base "$T/$n.j"' run ka PC_KRC_BOOT=$A -- --since $E
check "the start boot's kernel read from --since fails (only that query): INCONCLUSIVE exit 4, never 0" 4 "$(rc ka)"
[ "$fail" = 0 ] && echo "power-check.test: all ok" || echo "power-check.test: FAILURES"
exit "$fail"
