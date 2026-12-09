#!/usr/bin/env bash
# W-16 V10 + SF4 at runtime, in the gate VM only: pre-W-16 install -> W-16 refresh -> restart -> revert -> forward.
# Usage: sudo tests/w16-refresh.sh --old <pre-W-16 .snap> --new <W-16 .snap>   (frigate must not be installed: nit C)
# Prints PASS:/FAIL: lines; exit 0 iff no FAIL. It installs and leaves a W-16 frigate behind (removal is printed).
# Never prints the password: the file is compared by sha256 kept in variables.
# shellcheck source-path=SCRIPTDIR
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd) || exit 1
. "$HERE/lib-rtsp-probe.sh"; . "$HERE/lib-rtsp-v12.sh"
die() { echo "w16-refresh: $1" >&2; exit 2; }
USAGE="usage: --old <snap> --new <snap>"
OLD=""; NEW=""
while [ $# -gt 0 ]; do
  case "$1" in
    --old) [ $# -ge 2 ] || die "$USAGE"; OLD=$2; shift 2 ;;
    --new) [ $# -ge 2 ] || die "$USAGE"; NEW=$2; shift 2 ;;
    *) die "$USAGE" ;;
  esac
done
[ -n "$OLD" ] && [ -n "$NEW" ] || die "$USAGE"
[ -f "$OLD" ] && [ -f "$NEW" ] || die "no such file: $OLD or $NEW"
[ "${W16_EUID:-$EUID}" -eq 0 ] || die "run as root"
snap list frigate > /dev/null 2>&1 && die "frigate is installed: run 'snap remove --purge frigate' first (nit C: rtsp.access must start unset)"
FAIL=0; pass_() { echo "PASS: w16-refresh: $1"; }; fail_() { echo "FAIL: w16-refresh: $1"; FAIL=1; }
want() { if [ "$2" = "$3" ]; then pass_ "$1"; else fail_ "$1 [want $2 got $3]"; fi; }
# act STAGE CMD...: a snap state change; if it fails, every later stage would test the wrong install: stop here.
act() { local st=$1; shift; "$@" > /dev/null || { fail_ "$st: '$*' failed; stopping (remove with 'snap remove --purge frigate')"; exit 1; }; }
PWF=/var/snap/frigate/common/credentials/GO2RTC_RTSP_PASSWORD
pid() { systemctl show -p MainPID --value snap.frigate.go2rtc.service 2>/dev/null; }
# settle STAGE [OLDPID]: tests/lib-rtsp-probe.sh's rtsp_settle (R7); OLDPID = go2rtc's MainPID before the stage's restart.
settle() { rtsp_settle frigate 90 "${2:-}" || fail_ "$1: go2rtc did not settle (active, :8554, new MainPID) within 90 s"; }
anon() { rtsp_retry rtsp_req DESCRIBE "$LAN" 8554 /test; }
v12() { rtsp_v12_gather | cut -f1,2 | tr '\t' ' '; }
# cur: the whole journal's tail cursor (the unit-filtered form prints none while the unit has no entries).
# d3 CURSOR: D3 lines in go2rtc's journal after CURSOR; a missing cursor or a journalctl error is reported, never 0.
cur() { journalctl -n0 --show-cursor 2>/dev/null | sed -n 's/^-- cursor: //p'; }
d3() {
  local out; [ -n "$1" ] || { printf 'no-journal-cursor'; return; }
  out=$(journalctl -q -u snap.frigate.go2rtc --after-cursor "$1" 2>/dev/null) || { printf 'journalctl-failed'; return; }
  printf '%s\n' "$out" | grep -c "go2rtc-run: RTSP login now required for LAN clients"
}
# nitc: "unset" iff frigate's whole config (snap get -d) has no rtsp key; a failing snap get is reported, never "unset".
nitc() { local j; j=$(snap get -d frigate 2>/dev/null) || { printf 'snap-get-failed'; return; }; case "$j" in *'"rtsp"'*) printf set ;; *) printf unset ;; esac; }
# SF4 branch 2, the full line (tests/lib-rtsp-v12.sh); row 4's stale-markers line shares the text up to the "(".
V12_BRANCH2="FAIL rtsp V12: pre-W-16 after revert (markers missing, /var/snap/frigate/common/credentials present)"
sha() { sha256sum "$PWF" 2>/dev/null | cut -d' ' -f1; }   # kept in variables, never printed
LAN=$(rtsp_lan_addr) || die "no non-loopback IPv4 address"

act "1 old revision" snap install --dangerous "$OLD"; settle "1 old revision"
want "1 old revision: V12 is PRE-W16 (SF4 branch 3)" SKIP "$(v12 | cut -d' ' -f1)"
want "1 old revision: anonymous LAN DESCRIBE (precondition: open)" 200 "$(anon)"

C=$(cur); P=$(pid); act "2 refresh" snap install --dangerous "$NEW"; settle "2 refresh" "$P"
NEW_REV=$(snap list frigate | awk 'NR==2{print $3}')
want "2 refresh: rtsp.access still unset (nit C)" unset "$(nitc)"
want "2 refresh: password file usable" yes "$(. /snap/frigate/current/bin/lib-rtsp.sh; rtsp_pw_usable "$PWF" && echo yes || echo no)"
want "2 refresh: D3 line logged once" 1 "$(d3 "$C")"
want "2 refresh: anonymous LAN DESCRIBE" 401 "$(anon)"
want "2 refresh: V12" "PASS rtsp V12: 401 (scope lan, source snap)" "$(v12)"
S1=$(sha)

C=$(cur); P=$(pid); act "3 restart" snap restart frigate.go2rtc; settle "3 restart" "$P"
want "3 restart: password unchanged" same "$([ -n "$S1" ] && [ "$(sha)" = "$S1" ] && echo same || echo changed)"
want "3 restart: no second D3 line" 0 "$(d3 "$C")"

P=$(pid); act "4 revert" snap revert frigate; settle "4 revert" "$P"
want "4 revert: anonymous LAN DESCRIBE (R7)" 200 "$(anon)"
want "4 revert: V12 reports pre-W-16 after revert (SF4 branch 2)" "$V12_BRANCH2" "$(v12)"

C=$(cur); P=$(pid); act "5 forward" snap revert frigate --revision="$NEW_REV"; settle "5 forward" "$P"
want "5 forward: same password" same "$([ -n "$S1" ] && [ "$(sha)" = "$S1" ] && echo same || echo changed)"
want "5 forward: no D3 line (the password was kept)" 0 "$(d3 "$C")"
want "5 forward: anonymous LAN DESCRIBE" 401 "$(anon)"
want "5 forward: V12" "PASS rtsp V12: 401 (scope lan, source snap)" "$(v12)"
echo "done: remove with 'snap remove --purge frigate'"
exit "$FAIL"
