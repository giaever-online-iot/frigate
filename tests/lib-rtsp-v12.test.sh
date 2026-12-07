#!/usr/bin/env bash
# rtsp_v12_verdict's table (plan Task 6), and rtsp_v12_gather against a fake host tree + fake RTSP server.
# Run: bash tests/lib-rtsp-v12.test.sh
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
. tests/lib-rtsp-probe.sh; . tests/lib-rtsp-v12.sh
fail=0; T=$(mktemp -d); SRV=""; trap '[ -n "$SRV" ] && kill "$SRV" 2>/dev/null; rm -rf "${T:?}"' EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
v() { rtsp_v12_verdict "$@" | tr '\t' '|'; }
check "1 never started"        'FAIL|rtsp V12: go2rtc never started (markers missing on a revision that ships rtsp-credentials)' "$(v - - - 1 1 401)"
check "1 beats 2"              'FAIL|rtsp V12: go2rtc never started (markers missing on a revision that ships rtsp-credentials)' "$(v auth - snap 1 1 401)"
check "2 revert"               'FAIL|rtsp V12: pre-W-16 after revert (markers missing, /var/snap/frigate/common/credentials present)' "$(v - - - 1 0 200)"
check "3 PRE-W16"              'SKIP|rtsp V12: PRE-W16 (installed revision predates W-16); anonymous LAN DESCRIBE answered 200' "$(v - - - 0 0 200)"
check "3 PRE-W16 without a LAN address (M1)" 'SKIP|rtsp V12: PRE-W16 (installed revision predates W-16); anonymous LAN DESCRIBE answered noaddr' "$(v - - - 0 0 noaddr)"
check "7/8 lan snap without a LAN address -> FAIL" FAIL "$(v auth lan snap 1 1 noaddr | cut -d'|' -f1)"
for m in "- lan snap" "auth - snap" "auth lan -"; do
  # shellcheck disable=SC2086  # word-split on purpose
  check "3 any single missing marker ($m)" SKIP "$(v $m 0 0 200 | cut -d'|' -f1)"
done
check "4 stale markers"        'FAIL|rtsp V12: pre-W-16 after revert (stale markers on a revision without rtsp-credentials)' "$(v auth lan snap 1 0 200)"
check "5 loopback refused"     'PASS|rtsp V12: loopback (scope loopback, LAN connect refused)' "$(v auth loopback snap 1 1 refused)"
check "5 off refused"          'PASS|rtsp V12: loopback (scope off, LAN connect refused)' "$(v auth off none 1 1 refused)"
check "6 loopback but 401"     'FAIL|rtsp V12: scope loopback but the LAN address answered 401, want refused' "$(v auth loopback snap 1 1 401)"
check "7 lan snap 401"         'PASS|rtsp V12: 401 (scope lan, source snap)' "$(v auth lan snap 1 1 401)"
check "7 lan operator 401"     'PASS|rtsp V12: 401 (scope lan, source operator)' "$(v open lan operator 1 1 401)"
check "8 lan snap 200"         'FAIL|rtsp V12: scope lan, source snap, anonymous LAN DESCRIBE answered 200, want 401' "$(v auth lan snap 1 1 200)"
check "8 lan snap noanswer"    FAIL "$(v auth lan snap 1 1 noanswer | cut -d'|' -f1)"
check "9 explicit open (nit D)" 'OPEN|rtsp V12: OPEN (rtsp.access=open set by the owner; LAN RTSP is anonymous, anonymous DESCRIBE answered 200)' "$(v open lan none 1 1 200)"
check "10 none without open"   'FAIL|rtsp V12: anonymous LAN RTSP (scope lan, source none) with rtsp.access applied auth' "$(v auth lan none 1 1 200)"
check "11 unexpected"          'FAIL|rtsp V12: unexpected markers (applied auth, scope wan, source snap)' "$(v auth wan snap 1 1 401)"
# gather: a fake host tree and a fake server answering 401 on this machine's LAN address
if LAN=$(rtsp_lan_addr); then
  R=$T/root; mkdir -p "$R/var/snap/frigate/current" "$R/var/snap/frigate/common/credentials" "$R/snap/frigate/current/bin"
  : > "$R/snap/frigate/current/bin/rtsp-credentials"
  echo auth > "$R/var/snap/frigate/current/rtsp-access.applied"; echo lan > "$R/var/snap/frigate/current/rtsp-listen.scope"
  echo snap > "$R/var/snap/frigate/current/rtsp-credentials.source"
  python3 -I -c 'import socket,sys
s=socket.socket(); s.bind(("0.0.0.0",0)); s.listen(4); open(sys.argv[1],"w").write(str(s.getsockname()[1]))
while True:
    c,_=s.accept(); c.recv(4096); c.sendall(b"RTSP/1.0 401 Unauthorized\r\nCSeq: 1\r\n\r\n"); c.close()' "$T/port" &
  SRV=$!; for _ in $(seq 50); do [ -s "$T/port" ] && break; sleep 0.1; done
  check "gather: lan/snap + 401 -> PASS" 'PASS|rtsp V12: 401 (scope lan, source snap)' "$(W16_ROOT=$R W16_RTSP_PORT=$(cat "$T/port") rtsp_v12_gather | tr '\t' '|')"
  echo loopback > "$R/var/snap/frigate/current/rtsp-listen.scope"
  CLOSED=$(python3 -c 'import socket; s=socket.socket(); s.bind(("",0)); print(s.getsockname()[1])')
  check "gather: loopback + closed port -> PASS" 'PASS|rtsp V12: loopback (scope loopback, LAN connect refused)' "$(W16_ROOT=$R W16_RTSP_PORT=$CLOSED rtsp_v12_gather | tr '\t' '|')"
  rm -f "$R/var/snap/frigate/current/rtsp-listen.scope" "$R/snap/frigate/current/bin/rtsp-credentials"
  check "gather: missing marker, no app, cred dir -> revert FAIL" FAIL "$(W16_ROOT=$R W16_RTSP_PORT=$CLOSED rtsp_v12_gather | cut -f1)"
  rmdir "$R/var/snap/frigate/common/credentials"; mkdir -p "$T/ipnone"
  printf '#!/bin/sh\necho "1.1.1.1 dev lo src 127.0.0.1 uid 0"\n' > "$T/ipnone/ip"; chmod +x "$T/ipnone/ip"
  check "gather: pre-W-16 host without a LAN address -> SKIP (M1)" SKIP "$(PATH="$T/ipnone:$PATH" W16_ROOT=$R W16_RTSP_PORT=$CLOSED rtsp_v12_gather | cut -f1)"
else
  echo "SKIP - lib-rtsp-v12.test: gather cases need a non-loopback IPv4 address"
fi
exit "$fail"
