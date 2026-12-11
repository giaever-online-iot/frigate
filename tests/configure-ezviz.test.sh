#!/usr/bin/env bash
# Hermetic test of the W-23 additions to snap/hooks/configure: disk-floor-gib validation and the ezviz unlatch.
# Stub snapctl on PATH; $SNAP/opt/ezviz-py is a throwaway venv (no pip, no wheels) whose .pth points at spike/ezviz,
# so the hook's `python3.12 -I -B -m ezviz_source.unlatch` runs the real module. Run: bash tests/configure-ezviz.test.sh
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
REPO=$PWD; FAILS=0; SB=$(mktemp -d); trap 'rm -rf "$SB"' EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; FAILS=$((FAILS+1)); fi; }
python3 -m venv --without-pip "$SB/venv" >/dev/null || { echo "SKIP - configure-ezviz.test: python3 -m venv unavailable"; exit 0; }
[ -x "$SB/venv/bin/python3.12" ] || ln -s "$(readlink -f "$SB/venv/bin/python3")" "$SB/venv/bin/python3.12"
"$SB/venv/bin/python3" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])' | { read -r sp; echo "$REPO/spike/ezviz" > "$sp/ezviz_source.pth"; }
mkdir -p "$SB/bin"
cat > "$SB/bin/snapctl" <<'EOF'
#!/bin/sh
echo "$*" >> "$CFG_LOG"
case "$*" in
  "get -d ezviz") printf '%s\n' "${CFG_EZVIZ:-{\}}" ;;
  "get disk-floor-gib") [ -n "${CFG_FLOOR:-}" ] && echo "$CFG_FLOOR"; exit 0 ;;
  "get ports.https") [ -n "${CFG_PORTS:-}" ] && echo "$CFG_PORTS"; exit 0 ;;
  "get ezviz.logins-per-hour") [ -n "${CFG_LPH:-}" ] && echo "$CFG_LPH"; exit 0 ;;
  get\ *) exit 0 ;;
esac
EOF
chmod +x "$SB/bin/snapctl"
run() {  # run NAME [env...]: one hook run with a fresh $SNAP/$SNAP_COMMON
  local n=$1; shift; local c="$SB/$n"; mkdir -p "$c/snap/opt" "$c/common/ezviz/state" "$c/data"
  mkdir -p "$c/snap/bin"; cp "$REPO/spike/bin/lib-rtsp.sh" "$c/snap/bin/"
  ln -s "$SB/venv" "$c/snap/opt/ezviz-py"; : > "$c/log"; [ -n "${PRE:-}" ] && eval "$PRE"
  env PATH="$SB/bin:$PATH" SNAP="$c/snap" SNAP_COMMON="$c/common" SNAP_DATA="$c/data" CFG_LOG="$c/log" "$@" \
    sh snap/hooks/configure > "$c/out" 2>&1; echo $? > "$c/rc"
}
rc() { cat "$SB/$1/rc"; }; out() { cat "$SB/$1/out"; }
run f1 CFG_FLOOR=abc;   check "disk-floor-gib=abc: exit 1" 1 "$(rc f1)"; check "says integer 1-10000" 1 "$(out f1 | grep -c 'disk-floor-gib must be an integer 1-10000')"
run f2 CFG_FLOOR=0;     check "disk-floor-gib=0: exit 1" 1 "$(rc f2)"
run f3 CFG_FLOOR=10001; check "disk-floor-gib=10001: exit 1" 1 "$(rc f3)"
run f4 CFG_FLOOR=20;    check "disk-floor-gib=20: exit 0" 0 "$(rc f4)"
run f5;                 check "unset: exit 0" 0 "$(rc f5)"
# shellcheck disable=SC2016  # expanded by eval inside run()
PRE_AUTH_LATCH='printf "{\"t\":1,\"ev\":\"attempt\",\"dur\":null}\n{\"t\":2,\"ev\":\"auth_fail\",\"dur\":null}\n{\"t\":2,\"ev\":\"latch\",\"dur\":null}\n" > "$c/common/ezviz/state/cam1.ledger"; : > "$c/common/ezviz/state/cam1.latch"'
PRE="$PRE_AUTH_LATCH" \
  run u1 CFG_EZVIZ='{"ezviz":{"cam1":{"unlatch":1794000000}}}'
check "unlatch: exit 0" 0 "$(rc u1)"; check "unlatch: says so" "configure: ezviz cam1 unlatched" "$(out u1)"
check "unlatch: latch file gone" 0 "$(find "$SB/u1/common/ezviz/state" -name cam1.latch | wc -l)"
check "unlatch: record appended" unlatch "$(tail -n 1 "$SB/u1/common/ezviz/state/cam1.ledger" | sed 's/.*"ev":"\([a-z_]*\)".*/\1/')"
check "unlatch: nginx and certsync still restarted" 1 "$(grep -c '^restart frigate.nginx frigate.certsync$' "$SB/u1/log")"
PRE='rm -rf "$c/common/ezviz"' run u2 CFG_EZVIZ='{"ezviz":{"cam1":{"unlatch":5}}}'
check "no state dir: exit 0, silent" "0 " "$(rc u2) $(out u2)"
# W-25 Task 12; A3 m6: the check runs BEFORE unlatch.
# shellcheck disable=SC2016  # expanded by eval inside run(), as the u1 case's PRE
LATCH='printf "{\"t\":1,\"ev\":\"attempt\",\"dur\":null}\n{\"t\":2,\"ev\":\"auth_fail\",\"dur\":null}\n{\"t\":2,\"ev\":\"latch\",\"dur\":null}\n" > "$c/common/ezviz/state/cam1.ledger"; : > "$c/common/ezviz/state/cam1.latch"'
PRE=$LATCH run a1 CFG_EZVIZ='{"ezviz":{"cam1":{"unlatch":1794000000,"audio":"yes"}}}'
check "audio=yes: exit 1" 1 "$(rc a1)"
check "audio=yes: names the key" 1 "$(out a1 | grep -c '^configure: ezviz.cam1.audio must be on or off$')"
check "audio=yes: nothing applied, the latch is still there (m6)" 1 "$(find "$SB/a1/common/ezviz/state" -name cam1.latch | wc -l)"
check "audio=yes: no unlatch record (m6)" latch "$(tail -n 1 "$SB/a1/common/ezviz/state/cam1.ledger" | sed 's/.*"ev":"\([a-z_]*\)".*/\1/')"
run a2 CFG_EZVIZ='{"ezviz":{"cam1":{"audio":"on"}}}'
check "audio=on: exit 0" 0 "$(rc a2)"
check "audio=on: the note" "configure: ezviz audio takes effect at the next go2rtc start (a restart, a refresh or a reboot)" "$(out a2)"
run a3 CFG_EZVIZ='{"ezviz":{"cam1":{"audio":true}}}'; check "audio=true: exit 1" 1 "$(rc a3)"
run a4 CFG_EZVIZ='{"ezviz":{"cam1":{"unlatch":5}}}'; check "no audio key: exit 0, no note" 0 "$(out a4 | grep -c 'audio takes effect')"
run p1 CFG_PORTS=5000; check "existing checks unaffected: ports.https=5000 still refused" 1 "$(rc p1)"
for v in 0 61 -1 1.5 010 abc 99999999999999999999; do   # S2 and Review Focus 5
  n=r$(printf '%s' "$v" | tr -c 'a-z0-9' '_'); run "$n" CFG_LPH="$v"
  check "logins-per-hour=$v: exit 1" 1 "$(rc "$n")"
  check "logins-per-hour=$v: says 1-60" 1 "$(out "$n" | grep -c '^configure: ezviz.logins-per-hour must be an integer 1-60$')"
  check "logins-per-hour=$v: no limits.json" 0 "$(find "$SB/$n/common" -name limits.json | wc -l)"
done
for v in 1 60; do run "a$v" CFG_LPH="$v"
  check "logins-per-hour=$v: exit 0" 0 "$(rc "a$v")"
  check "logins-per-hour=$v: file" "{\"logins_per_hour\": $v}" "$(cat "$SB/a$v/common/ezviz/limits.json")"
  check "logins-per-hour=$v: mode 600" 600 "$(stat -c %a "$SB/a$v/common/ezviz/limits.json")"
done
run un;  check "unset: writes 60" '{"logins_per_hour": 60}' "$(cat "$SB/un/common/ezviz/limits.json")"
# shellcheck disable=SC2016  # expanded by eval inside run()
PRE='mkdir -p "$c/common/ezviz"; printf "{\"logins_per_hour\": 5}\n" > "$c/common/ezviz/limits.json"' run unset-after-set
check "unset after a set: back to 60 (Review Focus 2)" '{"logins_per_hour": 60}' "$(cat "$SB/unset-after-set/common/ezviz/limits.json")"
# shellcheck disable=SC2016  # expanded by eval inside run()
PRE='rm -rf "$c/common/ezviz"' run nd CFG_LPH=7
check "no ezviz dir: created 700, file 600, value 7" "700 600 7" "$(stat -c %a "$SB/nd/common/ezviz") $(stat -c %a "$SB/nd/common/ezviz/limits.json") $(sed 's/[^0-9]//g' "$SB/nd/common/ezviz/limits.json")"
# D8 (A2 F6): written AFTER the unlatch: a failing unlatch (a damaged ledger, a new value) leaves no new file
# shellcheck disable=SC2016  # expanded by eval inside run()
PRE='printf "garbage\n{\"t\":1,\"ev\":\"attempt\",\"dur\":null}\n" > "$c/common/ezviz/state/cam1.ledger"' \
  run ord CFG_LPH=5 CFG_EZVIZ='{"ezviz":{"cam1":{"unlatch":1794000002}}}'
check "unlatch fails -> hook fails, limits.json not written" "1 0" "$(rc ord) $(find "$SB/ord/common" -name limits.json | wc -l)"
# D7: the hyphenated key in `get -d ezviz` is not a camera (Review Focus 4)
PRE="$PRE_AUTH_LATCH" run u3 CFG_LPH=5 CFG_EZVIZ='{"ezviz":{"logins-per-hour":5,"cam1":{"unlatch":1794000003}}}'
check "u3: only cam1 is acted on" "configure: ezviz cam1 unlatched" "$(out u3)"
# D9: this key never restarts go2rtc (stamps equal: the restart logic has nothing to do); control: a differing stamp restarts
# shellcheck disable=SC2016  # expanded by eval inside run()
PRE='printf "auth\n" > "$c/data/rtsp-access.starting"; printf "auth\n" > "$c/data/rtsp-access.applied"' run g1 CFG_LPH=5
check "no go2rtc restart for logins-per-hour" 0 "$(grep -c 'restart frigate.go2rtc' "$SB/g1/log")"
# shellcheck disable=SC2016  # expanded by eval inside run()
PRE='printf "auth\n" > "$c/data/rtsp-access.starting"; printf "open\n" > "$c/data/rtsp-access.applied"' run g2 CFG_LPH=5
check "control: a differing applied stamp does restart go2rtc" 1 "$(grep -c '^restart frigate.go2rtc' "$SB/g2/log")"
[ "$FAILS" = 0 ] && echo "configure-ezviz.test: all ok" || echo "configure-ezviz.test: FAILURES"
exit "$FAILS"
