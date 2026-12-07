#!/usr/bin/env bash
# bin/rtsp-credentials against stub $SNAP/$SNAP_DATA/$SNAP_COMMON trees (W-16 D10), plus the app's snapcraft block.
# Run: bash tests/rtsp-credentials.test.sh
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
fail=0; T=$(mktemp -d); trap 'rm -rf "${T:?}"' EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
mkdir -p "$T/snap/bin" "$T/idbin"; cp spike/bin/lib-rtsp.sh "$T/snap/bin/"
printf '#!/bin/sh\n[ "$1" = -u ] && { echo "${STUB_UID:-0}"; exit 0; }\nexec /usr/bin/id "$@"\n' > "$T/idbin/id"; chmod +x "$T/idbin/id"
# case_ NAME SCOPE SOURCE PW [UID]: markers ("-" = no file), password file content ("-" = none, "DIR" = a directory)
case_() {
  local n=$1 d=$T/$1; mkdir -p "$d/data" "$d/common/credentials"
  [ "$2" = - ] || echo "$2" > "$d/data/rtsp-listen.scope"; [ "$3" = - ] || echo "$3" > "$d/data/rtsp-credentials.source"
  case "$4" in -) ;; DIR) mkdir "$d/common/credentials/GO2RTC_RTSP_PASSWORD" ;; *) printf '%b' "$4" > "$d/common/credentials/GO2RTC_RTSP_PASSWORD" ;; esac
  PATH="$T/idbin:$PATH" SNAP=$T/snap SNAP_DATA=$d/data SNAP_COMMON=$d/common STUB_UID=${5:-0} bash spike/bin/rtsp-credentials > "$d/out" 2> "$d/err"; echo $? > "$d/rc"
}
O() { cat "$T/$1/out"; }; E() { cat "$T/$1/err"; }; RC() { cat "$T/$1/rc"; }
case_ nonroot lan snap 'QZPW' 1000
check "non-root: rc 1" 1 "$(RC nonroot)"; check "non-root: stdout empty" 0 "$(wc -c < "$T/nonroot/out")"; check "non-root: says sudo" "run with sudo" "$(E nonroot)"
case_ nomark - snap 'QZPW'; check "no scope marker: rc 1" 1 "$(RC nomark)"; check "no marker: message" "go2rtc has not started on this revision" "$(E nomark)"
case_ nosrc lan - 'QZPW';   check "no source marker: rc 1" 1 "$(RC nosrc)"
case_ loop loopback snap 'QZPW'; check "loopback line" "RTSP is bound to loopback; no LAN credential needed" "$(O loop)"; check "loopback: rc 0" 0 "$(RC loop)"
case_ loopop loopback operator -; check "loopback wins over operator (scope first)" "RTSP is bound to loopback; no LAN credential needed" "$(O loopop)"
case_ off off none -;       check "off line" "RTSP listener is off" "$(O off)"
case_ op lan operator -;    check "operator line" "RTSP login: the operator's credentials in config.yml (go2rtc.rtsp) are in use" "$(O op)"
case_ none lan none -;      check "none line" "no RTSP credential is in use; LAN clients connect without a login (rtsp.access=open)" "$(O none)"
case_ snap lan snap 'QZPWTOKEN0123456789\n'
check "snap: 3 lines" 3 "$(O snap | wc -l)"
check "snap: line 1" "username: frigate" "$(O snap | sed -n 1p)"
check "snap: line 2" "password: QZPWTOKEN0123456789" "$(O snap | sed -n 2p)"
check "snap: line 3" 'ha-template: rtsp://frigate:QZPWTOKEN0123456789@<frigate-host>:8554/{{ live.streams.values() | first }}' "$(O snap | sed -n 3p)"
case_ nonl lan snap 'QZPWTOKEN0123456789'; check "no trailing newline: value" "password: QZPWTOKEN0123456789" "$(O nonl | sed -n 2p)"
# R31-I2a/b: a non-blank file go2rtc-run would refuse (here CRLF, a quote): nothing printed, and the owner is told to
# remove it, not that a restart fixes it.
INV="the RTSP password file is not one line of A-Z a-z 0-9 - _ (16 or more); remove it and restart go2rtc to generate a new one"
case_ crlf lan snap 'QZPWTOKEN0123456789\r\n'; check "CRLF file: rc 1" 1 "$(RC crlf)"; check "CRLF file: stdout empty" 0 "$(wc -c < "$T/crlf/out")"
check "CRLF file: message" "$INV" "$(E crlf)"
case_ quote lan snap 'QZPW"TOKEN0123456789'; check "quote: rc 1" 1 "$(RC quote)"; check "quote: stdout empty" 0 "$(wc -c < "$T/quote/out")"
check "quote: message" "$INV" "$(E quote)"
case_ short lan snap 'QZPWTOKEN012345'; check "15 characters: rc 1" 1 "$(RC short)"; check "15 characters: message" "$INV" "$(E short)"
case_ nopw lan snap -; check "missing file: rc 1" 1 "$(RC nopw)"; check "missing file: message" "the RTSP password file is missing or unusable; restart go2rtc" "$(E nopw)"
case_ dir lan snap DIR;    check "directory: rc 1" 1 "$(RC dir)"; check "directory: message" "the RTSP password file is missing or unusable; restart go2rtc" "$(E dir)"
case_ blank lan snap '  \n'; check "whitespace-only: rc 1" 1 "$(RC blank)"
check "whitespace-only: message (a restart regenerates it)" "the RTSP password file is missing or unusable; restart go2rtc" "$(E blank)"
case_ odd lan bogus -;     check "unexpected source: rc 1" 1 "$(RC odd)"; check "unexpected: message" "unexpected marker value; restart go2rtc" "$(E odd)"
case_ odd2 wan snap 'QZPW'; check "unexpected scope: rc 1" 1 "$(RC odd2)"
# Packaging (same block helper as tests/w23-packaging.test.sh)
Y=snap/snapcraft.yaml
blk() { awk -v k="  $2:" -v s="$1:" '$0==s{on=1;next} on&&/^[a-z]/{on=0} on&&$0==k{f=1;print;next} f&&/^  [^ ]/{f=0} f{print}' "$Y"; }  # as w23-packaging.test.sh:10
b=$(blk apps rtsp-credentials)
check "app: command" 1 "$(printf '%s\n' "$b" | grep -cx '    command: bin/rtsp-credentials')"
check "app: no plugs/daemon/extensions" 0 "$(printf '%s\n' "$b" | grep -cE 'plugs|daemon|extensions')"
check "script executable" yes "$([ -x spike/bin/rtsp-credentials ] && echo yes || echo no)"
# Docs (W-16 T9, fixed strings; R12)
R=README.md
dchk() { check "README: $1" 1 "$(grep -cF -- "$2" "$R" | sed 's/^[1-9][0-9]*$/1/')"; }
dchk "rtsp.access options row" '| `rtsp.access` |'
dchk "Network exposure heading" '## Network exposure'
dchk "show-credentials command" 'sudo frigate.rtsp-credentials'
dchk "reset-failed recovery line" 'sudo systemctl reset-failed snap.frigate.go2rtc.service && sudo snap restart frigate.go2rtc'
dchk "new-password line" 'sudo rm /var/snap/frigate/common/credentials/GO2RTC_RTSP_PASSWORD && sudo snap restart frigate.go2rtc'
dchk "valid credential file line (R31-I2a)" 'one line of letters, digits, `-` and `_`; the snap'"'"'s own password at least 16 characters; anything else makes go2rtc refuse to start'
dchk "refusal lines named (R37)" '`go2rtc-run: ERROR credential file NAME is not one line …` or `go2rtc-run: ERROR credential reference NAME is not a plain name …`'
dchk "env refusal named (R37)" '`go2rtc-config-gen: ERROR go2rtc env NAME …`'
dchk "HA template" '{{ live.streams.values() | first }}'
check "README: no 'programs on this machine never do' overclaim" 0 "$(grep -cF -- 'programs on this machine never do' "$R")"
exit "$fail"
