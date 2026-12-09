#!/usr/bin/env bash
# Hermetic test of W-16's snap/hooks/configure additions: rtsp.access validation and the D9 go2rtc restart.
# Stub snapctl on PATH; the ezviz unlatch's python3.12 is a no-op stub. Run: bash tests/configure-rtsp.test.sh
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
FAILS=0; SB=$(mktemp -d); trap 'rm -rf "${SB:?}"' EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; FAILS=$((FAILS+1)); fi; }
mkdir -p "$SB/bin"
cat > "$SB/bin/snapctl" <<'EOF'
#!/bin/sh
echo "$*" >> "$CFG_LOG"
case "$*" in
  "get rtsp.access") [ -n "${CFG_ACCESS+x}" ] && printf '%s\n' "$CFG_ACCESS"; exit 0 ;;
  "get ports.https") [ -n "${CFG_PORTS:-}" ] && echo "$CFG_PORTS"; exit 0 ;;
  "services frigate.go2rtc") printf 'Service  Startup  Current  Notes\nfrigate.go2rtc  enabled  %s  -\n' "${CFG_G2R_STATE:-inactive}" ;;
  get\ *) exit 0 ;;
esac
EOF
chmod +x "$SB/bin/snapctl"
run() {  # run NAME [VAR=value...]; APPLIED=<word> / STARTING=<word> (caller env) pre-seed $SNAP_DATA/rtsp-access.{applied,starting}
  local n=$1; shift; local c=$SB/$n
  mkdir -p "$c/snap/bin" "$c/snap/opt/ezviz-py/bin" "$c/data" "$c/common"
  cp spike/bin/lib-rtsp.sh "$c/snap/bin/"
  printf '#!/bin/sh\nexit 0\n' > "$c/snap/opt/ezviz-py/bin/python3.12"; chmod +x "$c/snap/opt/ezviz-py/bin/python3.12"
  [ -n "${APPLIED:-}" ] && printf '%s\n' "$APPLIED" > "$c/data/rtsp-access.applied"
  [ -n "${STARTING:-}" ] && printf '%s\n' "$STARTING" > "$c/data/rtsp-access.starting"
  : > "$c/log"
  env PATH="$SB/bin:$PATH" SNAP="$c/snap" SNAP_DATA="$c/data" SNAP_COMMON="$c/common" CFG_LOG="$c/log" "$@" \
    sh snap/hooks/configure > "$c/out" 2>&1; echo $? > "$c/rc"
}
rc() { cat "$SB/$1/rc"; }
R() { grep -c '^restart frigate.go2rtc$' "$SB/$1/log"; }
NG() { grep -c '^restart frigate.nginx frigate.certsync$' "$SB/$1/log"; }
MSG='^configure: rtsp.access must be auth|loopback|open$'
run bogus CFG_ACCESS=bogus
check "bogus: rc 1" 1 "$(rc bogus)"; check "bogus: message" 1 "$(grep -c "$MSG" "$SB/bogus/out")"; check "bogus: no go2rtc restart" 0 "$(R bogus)"
run upper CFG_ACCESS=AUTH;   check "AUTH refused (Review Focus 5)" 1 "$(rc upper)"
run space "CFG_ACCESS= auth"; check "' auth' refused (Review Focus 5)" 1 "$(rc space)"
APPLIED=auth run same CFG_ACCESS=auth
check "same: rc 0" 0 "$(rc same)"; check "same: no go2rtc restart" 0 "$(R same)"; check "same: nginx+certsync restart kept" 1 "$(NG same)"
APPLIED=auth run unset;            check "unset = auth (nit 1): no restart" 0 "$(R unset)"; check "unset: rc 0" 0 "$(rc unset)"
APPLIED=auth run change CFG_ACCESS=loopback; check "auth -> loopback: one restart" 1 "$(R change)"
APPLIED=open run unsetopen;        check "open -> unset (auth): one restart" 1 "$(R unsetopen)"
run firstactive CFG_G2R_STATE=active; check "never applied, go2rtc active: one restart" 1 "$(R firstactive)"
run install;                       check "never applied, go2rtc inactive (install): no restart" 0 "$(R install)"; check "install: rc 0" 0 "$(rc install)"
# W-16 fix wave 2 (I1): the starting stamp is always at least as new as applied (go2rtc-run writes starting first, applied
# last), so starting != applied means a start is in flight or died: restart. Skip only when requested == starting == applied.
STARTING=auth run startsame CFG_G2R_STATE=active;              check "no applied, starting = requested (unset): one restart (start in flight or died)" 1 "$(R startsame)"
STARTING=auth run startsameset CFG_ACCESS=auth CFG_G2R_STATE=active; check "no applied, starting = set mode: one restart (start in flight or died)" 1 "$(R startsameset)"
STARTING=auth run startdiff CFG_ACCESS=loopback CFG_G2R_STATE=active; check "no applied, started with another mode: one restart" 1 "$(R startdiff)"
STARTING=open run startdiffunset CFG_G2R_STATE=active;        check "no applied, started open, unset (auth): one restart" 1 "$(R startdiffunset)"
STARTING=open run startopenset CFG_ACCESS=auth CFG_G2R_STATE=active; check "no applied, started open, set auth: one restart" 1 "$(R startopenset)"
APPLIED=auth STARTING=loopback run appwins CFG_G2R_STATE=active; check "applied = requested but starting differs (start in flight): one restart" 1 "$(R appwins)"
APPLIED=loopback STARTING=auth run appwins2 CFG_G2R_STATE=active; check "applied != requested, starting = requested: one restart" 1 "$(R appwins2)"
APPLIED=auth STARTING=open run inflightset CFG_ACCESS=auth CFG_G2R_STATE=active; check "I1: open start in flight, operator sets auth: one restart" 1 "$(R inflightset)"
APPLIED=auth STARTING=open run inflightunset CFG_G2R_STATE=active; check "I1: open start in flight, operator unsets (auth): one restart" 1 "$(R inflightunset)"
APPLIED=auth STARTING=auth run settled CFG_ACCESS=auth CFG_G2R_STATE=active; check "requested = starting = applied: no restart" 0 "$(R settled)"
APPLIED=auth STARTING=auth run settledunset CFG_G2R_STATE=active; check "requested (unset) = starting = applied: no restart" 0 "$(R settledunset)"
APPLIED=auth STARTING=auth run chgloop CFG_ACCESS=loopback CFG_G2R_STATE=active; check "settled auth, operator sets loopback: one restart" 1 "$(R chgloop)"
APPLIED=auth STARTING=auth run chgopen CFG_ACCESS=open CFG_G2R_STATE=active; check "settled auth, operator sets open: one restart" 1 "$(R chgopen)"
run ports CFG_PORTS=5000;          check "existing checks unaffected: ports.https=5000 refused" 1 "$(rc ports)"
[ "$FAILS" = 0 ] && echo "configure-rtsp.test: all ok" || echo "configure-rtsp.test: FAILURES"
exit "$FAILS"
