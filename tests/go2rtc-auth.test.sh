#!/usr/bin/env bash
# W-16 PD4: the REAL generator + the REAL pinned go2rtc v1.9.14, probed on loopback and on this machine's own
# non-loopback address. No snap and no ffmpeg: a correct login on an unknown stream answers 404 (auth passed), an
# anonymous non-loopback request 401. go2rtc comes from GO2RTC_BIN, or is fetched once by the URL and sha256 pinned in
# snap/snapcraft.yaml into ${XDG_CACHE_HOME:-~/.cache}/frigate-tests/. It SKIPs (exit 0) offline or off amd64, unless
# CI=true or W16_E2E_REQUIRED=1, which turn a SKIP into a FAIL. GEN overrides the generator (tests/w16.mutate.sh).
# Run: bash tests/go2rtc-auth.test.sh
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
. tests/lib-rtsp-probe.sh
fail=0; T=$(mktemp -d); PIDS=(); PID=""
cleanup() { local p; for p in "${PIDS[@]}"; do kill "$p" 2>/dev/null; done; rm -rf "${T:?}"; }
trap cleanup EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
atleast() { if [ "$3" -ge "$2" ] 2>/dev/null; then echo "ok   - $1"; else echo "FAIL - $1 [want >= $2 got $3]"; fail=1; fi; }
skip() { if [ "${CI:-}" = true ] || [ "${W16_E2E_REQUIRED:-}" = 1 ]; then echo "FAIL - $1"; exit 1; fi; echo "SKIP - go2rtc-auth.test: $1"; exit 0; }
GEN=${GEN:-$PWD/spike/bin/go2rtc-config-gen.py}
if [ -n "${GO2RTC_BIN:-}" ]; then G2R=$GO2RTC_BIN; else
  [ "$(uname -m)" = x86_64 ] || skip "not amd64"
  URL=$(grep -oE 'https://github.com/AlexxIT/go2rtc/releases/download/v[0-9.]+/go2rtc_linux_amd64' snap/snapcraft.yaml | head -1)
  SHA=$(grep -A1 -F "$URL" snap/snapcraft.yaml | grep -oE '[0-9a-f]{64}' | head -1)
  [ -n "$URL" ] && [ -n "$SHA" ] || { echo "FAIL - the go2rtc pin was not found in snap/snapcraft.yaml"; exit 1; }
  CACHE=${XDG_CACHE_HOME:-$HOME/.cache}/frigate-tests; G2R=$CACHE/go2rtc-$SHA
  if ! printf '%s  %s\n' "$SHA" "$G2R" | sha256sum -c - > /dev/null 2>&1; then
    { mkdir -p "$CACHE" && curl -fsSL --connect-timeout 20 --max-time 120 -o "$T/g2r.dl" "$URL" \
      && printf '%s  %s\n' "$SHA" "$T/g2r.dl" | sha256sum -c - > /dev/null 2>&1 \
      && chmod 755 "$T/g2r.dl" && mv -f "$T/g2r.dl" "$G2R"; } || skip "go2rtc v1.9.14 unavailable (offline?)"
  fi
fi
LAN=$(rtsp_lan_addr) || skip "no non-loopback IPv4 address"
freeport() { python3 -c 'import socket; s=socket.socket(); s.bind(("",0)); print(s.getsockname()[1])'; }
# start NAME MODE LISTEN [CREDS]: generate (LISTEN may contain RP, the free RTSP port) and run go2rtc; sets RP, AP, PID.
# CREDS=0 starts go2rtc without CREDENTIALS_DIRECTORY.
start() {
  local n=$1 mode=$2 listen=$3 creds=${4:-1} d=$T/$1 wp i
  mkdir -p "$d/creds" "$d/snap/frigate/x1"; chmod 700 "$d/creds"
  RP=$(freeport); AP=$(freeport); wp=$(freeport)
  printf 'go2rtc:\n  rtsp:\n    listen: "%s"\n  webrtc:\n    listen: "127.0.0.1:%s"\n    candidates: []\n  srtp:\n    listen: ""\n' \
    "${listen//RP/$RP}" "$wp" > "$d/config.yml"
  python3 -I "$GEN" --rtsp-access="$mode" --marker-dir="$d" spike/config/go2rtc.yaml.in "$d/config.yml" \
    "$d/snap/frigate/x1" "$d/go2rtc.yaml" 2> "$d/gen.err" || { echo "FAIL - $n: generator failed"; fail=1; return 1; }
  sed -i "s/127\.0\.0\.1:1984/127.0.0.1:$AP/" "$d/go2rtc.yaml"   # test-only: the API on a free loopback port
  python3 -c 'import secrets,sys; sys.stdout.write(secrets.token_urlsafe(24))' > "$d/creds/GO2RTC_RTSP_PASSWORD"
  printf frigate > "$d/creds/GO2RTC_RTSP_USERNAME"   # unused by a correct generator; lets mutant E-G6 mangle output (V14)
  if [ "$creds" = 1 ]; then CREDENTIALS_DIRECTORY=$d/creds "$G2R" -config "$d/go2rtc.yaml" > "$d/log" 2>&1 &
  else env -u CREDENTIALS_DIRECTORY -u GO2RTC_RTSP_PASSWORD "$G2R" -config "$d/go2rtc.yaml" > "$d/log" 2>&1 &
  fi
  PID=$!; PIDS+=("$PID")
  for i in $(seq 50); do ss -tln | grep -q ":$RP " && return 0; sleep 0.2; done
  echo "FAIL - $n: go2rtc did not listen on its RTSP port"; fail=1; return 1
}
stop() { kill "$PID" 2>/dev/null; wait "$PID" 2>/dev/null; }
b64() { printf '%s' "$1" | base64 -w0; }
# shellcheck disable=SC2016  # the literal ${GO2RTC_RTSP_PASSWORD} is the point
LITERAL='frigate:${GO2RTC_RTSP_PASSWORD}'
if start auth auth ":RP"; then
  PWF=$T/auth/creds/GO2RTC_RTSP_PASSWORD; LOG=$T/auth/log
  check "E1 (V3) anonymous LAN DESCRIBE -> 401" 401 "$(rtsp_req DESCRIBE "$LAN" "$RP" /test)"
  check "E2 (V7) anonymous LAN ANNOUNCE -> 401" 401 "$(rtsp_req ANNOUNCE "$LAN" "$RP" /test)"
  check "E3 (V4) right login, unknown stream -> 404 (auth passed)" 404 "$(rtsp_req DESCRIBE "$LAN" "$RP" /qznosuch "$(rtsp_token_file frigate "$PWF")")"
  check "E4 (V4b) literal placeholder password -> 401" 401 "$(rtsp_req DESCRIBE "$LAN" "$RP" /qznosuch "$(b64 "$LITERAL")")"
  check "E5 (V5) wrong password -> 401" 401 "$(rtsp_req DESCRIBE "$LAN" "$RP" /qznosuch "$(b64 frigate:QZWRONG)")"
  sleep 0.5
  atleast "E5 (V5) failed authentication logged" 1 "$(grep -c 'failed authentication' "$LOG")"
  check "E5 (V5) password never in go2rtc's log" 0 "$(grep -F -c -f "$PWF" "$LOG")"
  check "E6 loopback anonymous, unknown stream -> 404 (exempt)" 404 "$(rtsp_req DESCRIBE 127.0.0.1 "$RP" /qznosuch)"
  STREAMS=$(curl -s --max-time 5 "http://127.0.0.1:$AP/api/streams")
  atleast "E7 (V14) /api/streams names the exec path /snap/frigate/" 1 "$(printf '%s' "$STREAMS" | grep -oF '/snap/frigate/' | wc -l)"
  check "E7 (V14) /api/streams not mangled" 0 "$(printf '%s' "$STREAMS" | grep -oF '/snap/***/' | wc -l)"
  check "E7 (V14) go2rtc's log not mangled" 0 "$(grep -oF '/snap/***/' "$LOG" | wc -l)"
  CONF=$(curl -s --max-time 5 "http://127.0.0.1:$AP/api/config")
  check "E8 (V9) /api/config has the placeholder line (positive control)" 1 "$(printf '%s\n' "$CONF" | grep -cxF '  password: "${GO2RTC_RTSP_PASSWORD}"')"
  check "E8 (V9) password not in /api/config" 0 "$(printf '%s\n' "$CONF" | grep -F -c -f "$PWF")"
  check "E8 (V9) password not in go2rtc.yaml" 0 "$(grep -F -c -f "$PWF" "$T/auth/go2rtc.yaml")"
  stop
fi
if start nocreds auth ":RP" 0; then
  check "E9 without CREDENTIALS_DIRECTORY the real password fails" 401 "$(rtsp_req DESCRIBE "$LAN" "$RP" /qznosuch "$(rtsp_token_file frigate "$T/nocreds/creds/GO2RTC_RTSP_PASSWORD")")"
  check "E9 ... and the public placeholder string logs in (why the export matters)" 404 "$(rtsp_req DESCRIBE "$LAN" "$RP" /qznosuch "$(b64 "$LITERAL")")"
  stop
fi
if start open open ":RP"; then
  check "E10 open: anonymous LAN, unknown stream -> 404" 404 "$(rtsp_req DESCRIBE "$LAN" "$RP" /qznosuch)"
  stop
fi
if start hub auth "127.0.0.1:RP"; then   # W-15: Home Assistant on the hub reads the restream over loopback
  check "E11 hub shape: loopback anonymous -> 404 (no login for HA on the same host)" 404 "$(rtsp_req DESCRIBE 127.0.0.1 "$RP" /qznosuch)"
  check "E11 hub shape: the LAN address is refused" refused "$(rtsp_req OPTIONS "$LAN" "$RP" /)"
  check "E11 hub shape: scope marker" loopback "$(cat "$T/hub/rtsp-listen.scope")"
  check "E11 hub shape: source marker" snap "$(cat "$T/hub/rtsp-credentials.source")"
  stop
fi
# E12 (R31-I2): the REAL go2rtc-run, the real generator (host python3) and the real go2rtc in a stub $SNAP tree. A
# credential file go2rtc would substitute into broken YAML must stop go2rtc-run before go2rtc runs (go2rtc starts on
# its defaults then: an anonymous API on *:1984 and RTSP on *:8554). runreal NAME MODE PWCONTENT|- [OPPWCONTENT [fold|cross]]
# OPPWCONTENT: config.yml references ${OPPW} as the rtsp password, or with "fold" inside a stream long enough for the
# generator's dump to fold the reference over two lines (R32). "cross" (R41): a stream value's ${CAM_PW is closed by the }
# of the next stream's value, with a valid env: value; go2rtc's substitution would swallow the YAML between them.
# "key" (R43): a top-level key "${X}" with env X: api; substituted, it is a second api: section before the forced one,
# go2rtc's parser keeps the first, and go2rtc listens on its default *:1984. "omap" (R46): a ${NOPE:[a} reference inside
# an !!omap entry, legal input; written double-quoted, go2rtc must start on the generated config, without a YAML warning.
# R38: a run where go2rtc does start (a mutant, or a regression) would put its defaults, an anonymous API and RTSP, on
# every interface; so E12 runs go2rtc-run in a private network namespace (loopback only) whenever this host allows it.
# A host without unprivileged user namespaces (an ephemeral CI runner, say) runs it in the host namespace.
if unshare -rn true 2>/dev/null; then
  NS=(unshare -rn sh -c 'ip link set lo up 2>/dev/null; exec "$@"' sh)   # exec keeps one PID: kill "$p" stops go2rtc
  echo "ok   - E12 isolation: go2rtc-run runs in a private network namespace (unshare -rn)"
else
  NS=(); echo "info - E12 isolation: unshare -rn is not available; go2rtc-run runs in the host network namespace"
fi
runreal() {
  local r=$T/$1/run p i; local s=$r/snap
  mkdir -p "$s/bin" "$s/config" "$s/usr/bin" "$s/usr/local/go2rtc/bin" "$r/data/config" "$r/common/credentials" "$r/path"
  cp spike/bin/go2rtc-run spike/bin/lib-wait.sh spike/bin/lib-rtsp.sh "$s/bin/"; cp "$GEN" "$s/bin/go2rtc-config-gen.py"
  cp spike/config/go2rtc.yaml.in "$s/config/"; ln -s "$G2R" "$s/usr/local/go2rtc/bin/go2rtc"
  printf '#!/bin/sh\nexec python3 "$@"\n' > "$s/usr/bin/python3.11"; printf '#!/bin/sh\nexit 0\n' > "$s/bin/ezviz-rearm"
  printf '#!/bin/sh\n[ "$*" = "get rtsp.access" ] && echo %s\nexit 0\n' "$2" > "$r/path/snapctl"
  chmod 755 "$s/bin/go2rtc-run" "$s/usr/bin/python3.11" "$s/bin/ezviz-rearm" "$r/path/snapctl"
  printf 'go2rtc:\n  rtsp:\n    listen: "127.0.0.1:%s"\n%s\n  webrtc:\n    listen: "127.0.0.1:%s"\n    candidates: []\n' "$(freeport)" \
    "$(if [ "${5:-}" = fold ]; then printf '  streams:\n    cam1: "exec:ffmpeg -hide_banner -rtsp_transport tcp -i rtsp://admin:%s@192.0.2.10:554/ch1 -c copy -f rtsp {output}"\n' '${OPPW:no password set}'
       elif [ "${5:-}" = cross ]; then printf '  env:\n    CAM_PW: goodPw1\n  streams:\n    cam1: "rtsp://u:%s@192.0.2.1/s"\n    cam2: "rtsp://192.0.2.2/s}"\n' '${CAM_PW'
       elif [ "${5:-}" = omap ]; then printf '  foo: !!omap [ {k: "%s"} ]\n' '${NOPE:[a}'
       elif [ "${5:-}" = key ]; then printf '  env:\n    X: api\n  "%s": {}\n' '${X}'
       elif [ -n "${4:-}" ]; then printf '    username: op\n    password: "%s"\n' '${OPPW}'; fi)" "$(freeport)" > "$r/data/config/config.yml"
  [ "$3" = - ] || printf '%s' "$3" > "$r/common/credentials/GO2RTC_RTSP_PASSWORD"
  [ -z "${4:-}" ] || printf '%s' "$4" > "$r/common/credentials/OPPW"
  PATH="$r/path:$PATH" SNAP=$s SNAP_DATA=$r/data SNAP_COMMON=$r/common "${NS[@]}" bash "$s/bin/go2rtc-run" > "$r/out" 2>&1 &
  p=$!; PIDS+=("$p")
  for i in $(seq 50); do kill -0 "$p" 2>/dev/null || break; sleep 0.2; done
  ALIVE=$(kill -0 "$p" 2>/dev/null && echo yes || echo no); NG2R=$(pgrep -fc "$s/usr/local/go2rtc/bin/go2rtc")
  kill "$p" 2>/dev/null; wait "$p"; RRC=$?
  YAMLW=$(grep -c 'yaml:' "$r/data/go2rtc-logs/current" 2>/dev/null); APIL=$(grep -c 'api.*listen.*127\.0\.0\.1:1984' "$r/data/go2rtc-logs/current" 2>/dev/null)
  GLOG=$([ -s "$r/data/go2rtc-logs/current" ] && echo non-empty || echo absent-or-empty); ROUT=$r/out
}
runreal pwq auth 'ab"cdefghijklmnopq'
check "E12 password with a quote: go2rtc-run exited" no "$ALIVE"; check "E12 password with a quote: rc 1" 1 "$RRC"
check "E12 password with a quote: the D6 line" 1 "$(grep -cx 'go2rtc-run: ERROR rtsp credentials unavailable; refusing to start' "$ROUT")"
check "E12 password with a quote: no go2rtc process" 0 "$NG2R"; check "E12 password with a quote: no go2rtc log" absent-or-empty "$GLOG"
runreal opq open - 'bad"x'
check "E12 open, \${OPPW} file with a quote: go2rtc-run exited" no "$ALIVE"; check "E12 open, \${OPPW} with a quote: rc 1" 1 "$RRC"
check "E12 open, \${OPPW} with a quote: the R31-I2c line" 1 "$(grep -cx 'go2rtc-run: ERROR credential file OPPW is not one line of A-Z a-z 0-9 - _; refusing to start' "$ROUT")"
check "E12 open, \${OPPW} with a quote: no go2rtc process" 0 "$NG2R"; check "E12 open, \${OPPW} with a quote: no go2rtc log" absent-or-empty "$GLOG"
runreal fold auth - 'bad"x' fold
check "E12 auth, \${OPPW:…} folded by the generator: the reference spans two lines in go2rtc.yaml" 1 "$(grep -c '${OPPW:no password\\$' "$T/fold/run/data/go2rtc.yaml")"
check "E12 auth, folded \${OPPW:…} with a quote: go2rtc-run exited" no "$ALIVE"; check "E12 auth, folded \${OPPW:…}: rc 1" 1 "$RRC"
check "E12 auth, folded \${OPPW:…}: the R31-I2c line" 1 "$(grep -cx 'go2rtc-run: ERROR credential file OPPW is not one line of A-Z a-z 0-9 - _; refusing to start' "$ROUT")"
check "E12 auth, folded \${OPPW:…}: no go2rtc process" 0 "$NG2R"; check "E12 auth, folded \${OPPW:…}: no go2rtc log" absent-or-empty "$GLOG"
for m in auth open; do
  runreal "cross$m" "$m" - '' cross
  check "E12 $m, a \${CAM_PW reference from one value into the next (valid env value): go2rtc-run exited" no "$ALIVE"; check "E12 $m, crossing reference: rc 1" 1 "$RRC"
  check "E12 $m, crossing reference: the R41 line" 1 "$(grep -cx 'go2rtc-config-gen: ERROR a ${...} reference crosses a YAML scalar boundary; refusing' "$ROUT")"
  check "E12 $m, crossing reference: no go2rtc.yaml written" no "$([ -e "$T/cross$m/run/data/go2rtc.yaml" ] && echo yes || echo no)"
  check "E12 $m, crossing reference: no go2rtc process" 0 "$NG2R"; check "E12 $m, crossing reference: no go2rtc log" absent-or-empty "$GLOG"
  runreal "key$m" "$m" - '' key
  check "E12 $m, a top-level key \${X} with env X: api: go2rtc-run exited" no "$ALIVE"; check "E12 $m, reference key: rc 1" 1 "$RRC"
  check "E12 $m, reference key: the R43 line" 1 "$(grep -cx 'go2rtc-config-gen: ERROR a ${...} reference in a mapping key; refusing' "$ROUT")"
  check "E12 $m, reference key: no go2rtc.yaml written" no "$([ -e "$T/key$m/run/data/go2rtc.yaml" ] && echo yes || echo no)"
  check "E12 $m, reference key: no go2rtc process" 0 "$NG2R"; check "E12 $m, reference key: no go2rtc log" absent-or-empty "$GLOG"
done
# R46: a legal reference in an !!omap entry. go2rtc does start here, so this case runs only in the private namespace.
if [ "${#NS[@]}" -gt 0 ]; then
  runreal omap loopback - '' omap
  check "E12 loopback, \${NOPE:[a} in an !!omap entry: written double-quoted" 1 "$(grep -cx '  - "${NOPE:\[a}"' "$T/omap/run/data/go2rtc.yaml")"
  check "E12 loopback, !!omap reference: go2rtc-run still running after 10 s (go2rtc started)" yes "$ALIVE"
  check "E12 loopback, !!omap reference: no YAML warning in go2rtc's log" 0 "$YAMLW"
  atleast "E12 loopback, !!omap reference: the API listens on 127.0.0.1:1984, not on the default" 1 "$APIL"
else
  echo "info - E12 !!omap reference: not run (it starts go2rtc; unshare -rn is not available)"
fi
exit "$fail"
