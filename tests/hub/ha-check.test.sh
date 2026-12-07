#!/usr/bin/env bash
# tests/hub/ha-check.sh against a fake hub: ssh-exec.sh -> fixtures/stub/ssh -> fixtures/ha-check-responder.sh, which
# runs ha-check.sh's REAL hub commands under /bin/sh with fixtures/ha-check-stub first on PATH: a fake `ss` (prints
# $HC_SS) and a fake `snap` (runs the laptop's python3 on the REAL script from stdin against a loopback HTTP server).
# Canaries (a broker login, a camera login, a LAN address) must appear in no output and no evidence file.
# HC_SCRIPT overrides the script under test (ha-check.mutate.sh).
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; fail=0; T=$(mktemp -d); SRV=""
# shellcheck disable=SC2317  # runs from the EXIT trap
cleanup() { [ -n "$SRV" ] && kill "$SRV" 2>/dev/null; rm -rf "$T"; }
trap cleanup EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
has()   { grep -qF -- "$2" "$3"; check "$1" 0 $?; }
hasnt() { grep -qF -- "$2" "$3"; check "$1" 1 $?; }
HC="${HC_SCRIPT:-tests/hub/ha-check.sh}"; FX=$PWD/tests/hub/fixtures

# --- the HTTP server (loopback, random port; stopped by PID) ---
mkdir -p "$T/www"
PORT=$(python3 -I -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
python3 -I -m http.server "$PORT" --bind 127.0.0.1 --directory "$T/www" > "$T/srv.log" 2>&1 & SRV=$!
for _ in $(seq 1 50); do (exec 3<>"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null && break; sleep 0.1; done

MQ_OFF='{"enabled": false, "host": "", "port": 1883, "topic_prefix": "frigate", "client_id": "frigate"}'
MQ_ON='{"enabled": true, "host": "127.0.0.1", "port": 1883, "topic_prefix": "frigate", "client_id": "frigate", "user": "QZHAUSERCANARY", "password": "**saved**"}'
mq() { python3 -I -c 'import json, sys; d = json.loads(sys.argv[1]); exec(sys.argv[2]); print(json.dumps(d))' "$MQ_ON" "$1"; }
PLACE='{"cam1": [], "cam2": []}'
LEAK='{"cam9": "rtsp://admin:QZCAMCANARY@192.0.2.9/x"}'
GS_OK='{"cam1": {"producers": [{"url": "exec:/snap/frigate/x2/bin/ezviz-source cam1 {output}#killsignal=15#killtimeout=5"}]}, "cam2": {"producers": [{"format_name": "rtsp", "source": "exec:/snap/frigate/x2/bin/ezviz-source cam2 rtsp://127.0.0.1:8554/0a1b2c3d4e5f60718293a4b5c6d7e8f9", "bytes_recv": 123}]}}'

# mk CASE MQTT GO2RTC-STREAMS CAM2-LIVE-STREAM CAM2-FPS GO2RTC-API-STREAMS: Frigate's /config and /stats, go2rtc's
# /api/streams for one case, under $T/www/CASE/{f,g}.
mk() {
  local d="$T/www/$1"; mkdir -p "$d/f" "$d/g/api"
  cat > "$d/f/config" <<EOF
{"mqtt": $2,
 "go2rtc": {"streams": $3},
 "cameras": {"cam1": {"live": {"streams": {"cam1": "cam1"}}},
             "cam2": {"live": {"streams": {"main": "$4"}}},
             "bad;name": {"live": {"streams": {}}}}}
EOF
  printf '{"cameras": {"cam1": {"camera_fps": 5.1}, "cam2": {"camera_fps": %s}}}\n' "$5" > "$d/f/stats"
  printf '%s\n' "$6" > "$d/g/api/streams"
}
printf '%s\n' 'LISTEN 0 511 127.0.0.1:5000 0.0.0.0:*' 'LISTEN 0 128 127.0.0.1:5001 0.0.0.0:*' \
  'LISTEN 0 4096 127.0.0.1:1984 0.0.0.0:*' 'LISTEN 0 4096 127.0.0.1:8554 0.0.0.0:*' \
  'LISTEN 0 4096 127.0.0.1:8555 0.0.0.0:*' 'LISTEN 0 511 0.0.0.0:8971 0.0.0.0:*' 'LISTEN 0 511 [::]:8971 [::]:*' \
  'LISTEN 0 128 127.0.0.1:1883 0.0.0.0:*' 'LISTEN 0 128 192.0.2.77:8123 0.0.0.0:*' 'LISTEN 0 128 [::1]:5001 [::]:*' > "$T/ss.ok"
sed 's/127\.0\.0\.1:8554/0.0.0.0:8554/' "$T/ss.ok" > "$T/ss.8554any"
sed 's/127\.0\.0\.1:5000/[::]:5000/' "$T/ss.ok" > "$T/ss.5000any"
sed 's/127\.0\.0\.1:1883/192.0.2.77:1883/' "$T/ss.ok" > "$T/ss.1883lan"
{ cat "$T/ss.ok"; echo 'LISTEN 0 128 0.0.0.0:5001 0.0.0.0:*'; } > "$T/ss.5001both"
grep -v ':1984 ' "$T/ss.ok" > "$T/ss.no1984"
: > "$T/ss.empty"

# run CASE STAGE SS-FILE [ARGS...]: rc in $rc; stdout+stderr in $T/out.CASE; evidence in $T/ev.CASE
run() {
  local c=$1 s=$2 ssf=$3; shift 3; mkdir -p "$T/st.$c"
  env HC_SS="$ssf" HC_FURL="http://127.0.0.1:$PORT/$c/f" HC_GURL="http://127.0.0.1:$PORT/$c/g" \
    STUB_ST="$T/st.$c" STUB_RESPONDER="$FX/ha-check-responder.sh" M7C_SSH="$FX/stub/ssh" \
    M7C_HUB_SOCK=/run/test/m7c.sock M7C_HUB_TARGET=hub-test M7C_HUB_TIMEOUT=60 \
    bash "$HC" --stage "$s" --out "$T/ev.$c" "$@" > "$T/out.$c" 2>&1; rc=$?
}
R() { echo "$T/ev.$1/results.txt"; }

# --- gate stage ---
mk g_ok "$MQ_OFF" "$LEAK" cam2 5.0 "$GS_OK"
run g_ok gate "$T/ss.ok"; check "gate: all good -> 0" 0 "$rc"
has "gate: 5000 loopback PASS" "PASS listen 5000 loopback only" "$(R g_ok)"
has "gate: 8554 loopback PASS" "PASS listen 8554 loopback only" "$(R g_ok)"
has "gate: 1883 loopback PASS" "PASS listen 1883 loopback only" "$(R g_ok)"
has "gate: 8971 is INFO with both families" "INFO listen 8971 any" "$(R g_ok)"
has "gate: mqtt off PASS" "PASS mqtt off" "$(R g_ok)"
has "gate: cam2 go2rtc stream PASS" "PASS camera cam2: go2rtc serves a stream named cam2" "$(R g_ok)"
has "gate: placeholder state is INFO" "INFO camera cam1: in Frigate's go2rtc.streams=0" "$(R g_ok)"
has "gate: odd camera name counted, not shown" "INFO 1 camera(s) with a name outside" "$(R g_ok)"
hasnt "gate: odd camera name never printed" "bad;name" "$T/out.g_ok"
has "gate: facts file holds the accepted lines" "mqtt.enabled=0" "$T/ev.g_ok/facts.txt"
printf '%s\n' 'ss -ltnH' 'snap run --shell frigate.frigate -c '"'"'"$SNAP/usr/bin/python3.11" -I -'"'" > "$T/cmds.expect"
cmp -s "$T/cmds.expect" "$T/st.g_ok/cmds"; check "gate: exactly the two read-only hub commands, in order" 0 $?

run g_8554 gate "$T/ss.8554any"; check "gate: 8554 on any address -> 1" 1 "$rc"
has "gate: 8554 FAIL names G5" "FAIL listen 8554 is 'any', want loopback only: G5" "$(R g_8554)"
run g_5000 gate "$T/ss.5000any"; check "gate: 5000 on [::] -> 1" 1 "$rc"
has "gate: 5000 FAIL" "FAIL listen 5000 is 'any'" "$(R g_5000)"
run g_1883 gate "$T/ss.1883lan"; check "gate: 1883 on a LAN address -> 1" 1 "$rc"
has "gate: 1883 FAIL names the class only" "FAIL listen 1883 is 'other'" "$(R g_1883)"
run g_5001 gate "$T/ss.5001both"; check "gate: 5001 on loopback AND any -> 1" 1 "$rc"
has "gate: 5001 FAIL lists both classes" "FAIL listen 5001 is 'loopback any'" "$(R g_5001)"
run g_1984 gate "$T/ss.no1984"; check "gate: no 1984 listener -> 1" 1 "$rc"
has "gate: 1984 FAIL none" "FAIL listen 1984 is 'none'" "$(R g_1984)"
run g_ss gate "$T/ss.empty"; check "gate: ss gives nothing -> 1" 1 "$rc"
has "gate: ss failure is a FAIL" "FAIL listeners: ss -ltnH gave nothing" "$(R g_ss)"

mk g_mq "$MQ_ON" '{}' cam2 5.0 "$GS_OK"
run g_mq gate "$T/ss.ok"; check "gate: mqtt already on -> 1" 1 "$rc"
has "gate: mqtt-on FAIL" "FAIL mqtt is already on before F1" "$(R g_mq)"
mk g_fps "$MQ_OFF" '{}' cam2 0 "$GS_OK"
run g_fps gate "$T/ss.ok"; check "gate: cam2 camera_fps 0 -> 1" 1 "$rc"
has "gate: fps FAIL" "FAIL camera cam2: camera_fps 0.00, want > 0" "$(R g_fps)"
mk g_g2 "$MQ_OFF" '{}' cam2 5.0 '{"cam1": {}}'
run g_g2 gate "$T/ss.ok"; check "gate: go2rtc lacks cam2 -> 1" 1 "$rc"
has "gate: go2rtc FAIL" "FAIL camera cam2: go2rtc serves no stream named cam2" "$(R g_g2)"
mk g_help "$MQ_OFF" '{}' cam2 5.0 '{"cam1": {"producers": [{"url": "exec:/snap/frigate/x2/bin/ezviz-source cam1 {output}"}]}, "cam2": {"producers": [{"url": "rtsp://u:QZCAMCANARY@192.0.2.9/x"}]}}'
run g_help gate "$T/ss.ok"; check "gate: cam2's go2rtc stream is not the helper -> 1" 1 "$rc"
has "gate: helper FAIL (plan rev 2, SF3)" "FAIL camera cam2: go2rtc's stream cam2 is not the ezviz-source helper" "$(R g_help)"
has "gate: helper PASS for cam1 (url form)" "PASS camera cam1: go2rtc's stream cam1 is the ezviz-source helper" "$(R g_help)"
has "gate: helper PASS for cam2 (source form)" "PASS camera cam2: go2rtc's stream cam2 is the ezviz-source helper" "$(R g_ok)"
mk g_exec "$MQ_OFF" '{}' cam2 5.0 '{"cam1": {"producers": [{"url": "exec:/snap/frigate/x2/bin/ezviz-source cam1 {output}"}]}, "cam2": {"producers": [{"url": "exec:/snap/frigate/x2/usr/lib/ffmpeg/8.0/bin/ffmpeg -re -i /x.mp4 -c copy -f rtsp {output}"}]}}'
run g_exec gate "$T/ss.ok"; check "gate: cam2's stream is another exec source -> 1" 1 "$rc"
has "gate: other exec is not the helper (plan rev 2, SF3)" "FAIL camera cam2: go2rtc's stream cam2 is not the ezviz-source helper" "$(R g_exec)"
mk g_swap "$MQ_OFF" '{}' cam2 5.0 '{"cam1": {"producers": [{"url": "exec:/snap/frigate/x2/bin/ezviz-source cam1 {output}"}]}, "cam2": {"producers": [{"url": "exec:/snap/frigate/x2/bin/ezviz-source cam1 {output}"}]}}'
run g_swap gate "$T/ss.ok"; check "gate: cam2's stream runs cam1's helper -> 1" 1 "$rc"
has "gate: another camera's helper is not this camera's (A2 R2)" "FAIL camera cam2: go2rtc's stream cam2 is not the ezviz-source helper" "$(R g_swap)"
mk g_live "$MQ_OFF" '{}' cam2_main 5.0 "$GS_OK"
run g_live gate "$T/ss.ok"; check "gate: cam2's first live stream is not cam2 -> 1" 1 "$rc"
has "gate: live FAIL" "FAIL camera cam2: first live stream is not 'cam2'" "$(R g_live)"
cp -r "$T/www/g_ok" "$T/www/g_cam3"
run g_cam3 gate "$T/ss.ok" --cams cam1,cam2,cam3; check "gate: expected cam3 missing -> 1" 1 "$rc"
has "gate: missing camera FAIL" "FAIL camera cam3: not in Frigate's config" "$(R g_cam3)"
run g_none gate "$T/ss.ok"; check "gate: Frigate and go2rtc unreachable -> 1" 1 "$rc"
has "gate: config unreadable FAIL" "FAIL frigate /config not readable" "$(R g_none)"
has "gate: go2rtc unreadable FAIL" "FAIL go2rtc /api/streams not readable" "$(R g_none)"
has "gate: stats unreadable FAIL (plan rev 2, N1)" "FAIL frigate /stats not readable" "$(R g_none)"
has "gate: [::1] counts as loopback (plan rev 2, N1)" "PASS listen 5001 loopback only" "$(R g_ok)"
cp -r "$T/www/g_ok" "$T/www/g_extra"
HC_EXTRA='leak=rtsp://u:QZEXTRACANARY@192.0.2.5/x' run g_extra gate "$T/ss.ok"; check "gate: unexpected hub line -> 1" 1 "$rc"
has "gate: unexpected line is a FAIL" "FAIL hub output: 1 line(s) of an unexpected shape dropped unread" "$(R g_extra)"

# --- after stage ---
mk a_ok "$MQ_ON" "$PLACE" cam2 5.0 "$GS_OK"
run a_ok after "$T/ss.ok"; check "after: all good -> 0" 0 "$rc"
has "after: placeholder PASS" "PASS camera cam2: a key of Frigate's go2rtc.streams" "$(R a_ok)"
has "after: mqtt host PASS" "PASS mqtt host 127.0.0.1" "$(R a_ok)"
mk a_place "$MQ_ON" '{"cam1": []}' cam2 5.0 "$GS_OK"
run a_place after "$T/ss.ok"; check "after: cam2 placeholder missing -> 1" 1 "$rc"
has "after: placeholder FAIL" "FAIL camera cam2: not a key of Frigate's go2rtc.streams" "$(R a_place)"
for t in "host:d['host'] = '192.0.2.88':FAIL mqtt host is not 127.0.0.1" \
         "pw:del d['password']:FAIL mqtt password not set" \
         "user:del d['user']:FAIL mqtt user not set" \
         "port:d['port'] = 1884:FAIL mqtt port is not 1883" \
         "prefix:d['topic_prefix'] = 'frig':FAIL mqtt topic_prefix is not frigate" \
         "cid:d['client_id'] = 'frigate2':FAIL mqtt client_id is not frigate" \
         "off:d['enabled'] = False:FAIL mqtt is not on"; do
  n=${t%%:*}; rest=${t#*:}; code=${rest%%:*}; want=${rest#*:}
  mk "a_$n" "$(mq "$code")" "$PLACE" cam2 5.0 "$GS_OK"
  run "a_$n" after "$T/ss.ok"; check "after: $n wrong -> 1" 1 "$rc"
  has "after: $n FAIL" "$want" "$(R "a_$n")"
done

# --- usage, master gone ---
bash "$HC" > /dev/null 2>&1; check "no --stage -> 2" 2 $?
bash "$HC" --stage later > /dev/null 2>&1; check "unknown stage -> 2" 2 $?
bash "$HC" --stage gate --cams cam-1 > /dev/null 2>&1; check "bad --cams -> 2" 2 $?
mkdir -p "$T/st.gone"; : > "$T/st.gone/gone"
run gone gate "$T/ss.ok"; check "master gone -> 3" 3 "$rc"
has "master gone is loud" "the ssh master is gone" "$T/out.gone"
cp -r "$T/www/g_ok" "$T/www/die"
mkdir -p "$T/st.die"; echo 1 > "$T/st.die/die-after"
run die gate "$T/ss.ok"; check "master dies after ss -> 3" 3 "$rc"
has "master dies after ss is loud" "the ssh master is gone" "$T/out.die"

# --- no canary anywhere it could leak ---
for c in QZHAUSERCANARY QZCAMCANARY QZEXTRACANARY 192.0.2.; do
  grep -rqF -- "$c" "$T"/ev.* "$T"/out.*; check "canary $c in no output or evidence" 1 $?
done

[ "$fail" = 0 ] && echo "ha-check.test: all ok"
exit "$fail"
