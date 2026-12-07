#!/usr/bin/env bash
# W-15 (Home Assistant hookup): a READ-ONLY, one-shot check of the hub before and after the Frigate-side step F1.
# Plan: docs/superpowers/plans/2026-12-07-home-assistant-hookup.md (PD2); spec §5: G0, the listener half of G2, G5.
# It changes nothing on the hub. Two hub commands, both reads, through tests/hub/ssh-exec.sh (the operator's existing
# ssh master only; it never opens a connection):
#   1. `ss -ltnH`: the TCP listeners. Parsed here, in memory: per port only a class is kept (loopback, any, other or
#      none), never an address. The raw text is never written anywhere.
#   2. one python script on stdin through the snap's own python (`snap run --shell frigate.frigate`; the hub has no
#      curl, jq or python3): Frigate's /config and /stats on 127.0.0.1:5001 (Remote-User/Remote-Role admin headers)
#      and go2rtc's /api/streams on 127.0.0.1:1984. It prints fixed keys with booleans or numbers only, and camera
#      names only when they match ^[a-z0-9_]{1,32}$. A line of any other shape is dropped unread, counted, and FAILs.
# --stage gate (before F1; spec G0, G5, decision 4's "MQTT off until G2"): listeners 5000, 5001, 1984, 8554 and 1883
#   are loopback only; per expected camera (--cams, default cam1,cam2): Frigate has it, its first live stream is its
#   own name, go2rtc serves a stream of that name whose source is the ezviz-source helper, camera_fps > 0;
#   Frigate's mqtt.enabled is false.
# --stage after (after F1): the same, but MQTT on with host 127.0.0.1, port 1883, user and password set, topic_prefix
#   and client_id at their defaults, and each camera's name is a key of Frigate's own go2rtc.streams (plan PD1).
# Not checked here: that the broker refuses anonymous clients (W-18 V7) and that HA sees frigate/available = online
# (his phone, plan S7).
# Evidence: <out>/results.txt (PASS, FAIL and INFO lines) and <out>/facts.txt (the accepted key=value lines).
# Usage: M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> tests/hub/ha-check.sh --stage gate|after [--cams a,b] [--out DIR]
# Exit: 0 all PASS; 1 any FAIL; 2 usage; 3 the ssh master is gone (LOUD).
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); EXEC="$HERE/ssh-exec.sh"
usage() { echo "usage: ha-check.sh --stage gate|after [--cams cam1,cam2] [--out DIR]" >&2; exit 2; }
STAGE=""; CAMS="cam1,cam2"; OUT=""
while [ $# -gt 0 ]; do
  case "$1" in
    --stage) [ $# -ge 2 ] || usage; STAGE=$2; shift 2 ;;
    --cams) [ $# -ge 2 ] || usage; CAMS=$2; shift 2 ;;
    --out) [ $# -ge 2 ] || usage; OUT=$2; shift 2 ;;
    *) usage ;;
  esac
done
case "$STAGE" in gate|after) ;; *) usage ;; esac
[[ "$CAMS" =~ ^[a-z0-9_]{1,32}(,[a-z0-9_]{1,32})*$ ]] || usage
OUT="${OUT:-$HOME/.cache/frigate-w15-evidence/ha-check-$STAGE-$(date +%Y%m%dT%H%M%S)}"
mkdir -p "$OUT" || exit 2; RESULTS="$OUT/results.txt"; : > "$RESULTS"; : > "$OUT/facts.txt"
FAILS=0
pass() { echo "PASS $*" | tee -a "$RESULTS"; }
fail() { echo "FAIL $*" | tee -a "$RESULTS"; FAILS=$((FAILS + 1)); }
info() { echo "INFO $*" | tee -a "$RESULTS"; }
gone() { echo "ha-check: the ssh master is gone; nothing more checked (exit 3)" >&2; exit 3; }

# --- 1. listeners -----------------------------------------------------------------------------------------------
SS=$("$EXEC" exec 'ss -ltnH' < /dev/null); rc=$?
[ "$rc" = 3 ] && gone
# class PORT: the classes of every listener on PORT, space-separated in first-seen order, or "none".
class() {
  local p=$1 c="" a k
  while read -r _ _ _ a _; do
    [ -n "${a:-}" ] && [ "${a##*:}" = "$p" ] || continue
    case "${a%:*}" in
      127.*|'[::1]') k=loopback ;;
      0.0.0.0|'*'|'[::]') k=any ;;
      *) k=other ;;
    esac
    case " $c " in *" $k "*) ;; *) c="${c:+$c }$k" ;; esac
  done <<< "$SS"
  echo "${c:-none}"
}
why() {
  case "$1" in
    5000) echo "D3: anonymous admin, never on the LAN" ;;
    5001|1984) echo "internal API, loopback by design" ;;
    8554) echo "G5: the restream has no login (W-16), so it must not reach the LAN" ;;
    1883) echo "G2: W-18 binds the broker to 127.0.0.1:1883" ;;
  esac
}
if [ "$rc" != 0 ] || [ -z "$SS" ]; then
  fail "listeners: ss -ltnH gave nothing (rc $rc); no listener verdict"
else
  for p in 5000 5001 1984 8554 1883; do
    c=$(class "$p")
    if [ "$c" = loopback ]; then pass "listen $p loopback only"
    else fail "listen $p is '$c', want loopback only: $(why "$p")"; fi
  done
  for p in 8555 8971; do info "listen $p $(class "$p")"; done
fi

# --- 2. Frigate and go2rtc through the snap's python -----------------------------------------------------------
PY=$(mktemp); trap 'rm -f "$PY"' EXIT
cat > "$PY" <<'EOF'
import json, re, sys, urllib.request
fb = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5001"
gb = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:1984"
H = {"Remote-User": "admin", "Remote-Role": "admin"}
NAME = re.compile(r"^[a-z0-9_]{1,32}$")
def get(base, paths, headers):
    for p in paths:
        try:
            with urllib.request.urlopen(urllib.request.Request(base + p, headers=headers), timeout=20) as f:
                d = json.load(f)
        except Exception:
            continue
        if isinstance(d, dict):
            return d
    return None
def b(x):
    return "1" if x else "0"
def sub(d, k):
    v = d.get(k) if isinstance(d, dict) else None
    return v if isinstance(v, dict) else {}
def helper(stream, c):
    # go2rtc lists a producer as {"url": <source>} before it runs and as its connection (with "source") after.
    prods = stream.get("producers") if isinstance(stream, dict) else None
    for pr in prods if isinstance(prods, list) else []:
        for k in ("url", "source"):
            v = pr.get(k) if isinstance(pr, dict) else None
            if isinstance(v, str) and v.startswith("exec:") and ("/bin/ezviz-source %s " % c) in v:
                return True
    return False
cfg = get(fb, ("/config", "/api/config"), H)
print("cfg_ok=" + b(cfg is not None))
cams = []
if cfg is not None:
    m = sub(cfg, "mqtt")
    print("mqtt.enabled=" + b(m.get("enabled") is True))
    print("mqtt.host_loopback=" + b(m.get("host") == "127.0.0.1"))
    p = m.get("port")
    print("mqtt.port=" + (str(p) if isinstance(p, int) and not isinstance(p, bool) and 0 < p < 65536 else "bad"))
    print("mqtt.user_set=" + b(bool(m.get("user"))))
    print("mqtt.password_set=" + b(bool(m.get("password"))))
    print("mqtt.prefix_default=" + b(m.get("topic_prefix") == "frigate"))
    print("mqtt.client_id_default=" + b(m.get("client_id") == "frigate"))
    g2 = sub(sub(cfg, "go2rtc"), "streams")
    skipped = 0
    for c, d in sorted(sub(cfg, "cameras").items()):
        if not isinstance(c, str) or not NAME.match(c) or not isinstance(d, dict):
            skipped += 1
            continue
        cams.append(c)
        first = next(iter(sub(sub(d, "live"), "streams").values()), None)
        print("cam.%s.present=1" % c)
        print("cam.%s.live_first_is_name=%s" % (c, b(first == c)))
        print("cam.%s.in_frigate_go2rtc=%s" % (c, b(c in g2)))
    print("cams_skipped=%d" % skipped)
st = get(fb, ("/stats", "/api/stats"), H)
print("stats_ok=" + b(st is not None))
if st is not None:
    sc = sub(st, "cameras")
    for c in cams:
        v = sub(sc, c).get("camera_fps")
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and 0 <= v < 1000:
            print("cam.%s.camera_fps=%.2f" % (c, v))
gs = get(gb, ("/api/streams",), {})
print("g2_ok=" + b(gs is not None))
if gs is not None:
    for c in cams:
        print("g2.%s.stream=%s" % (c, b(c in gs)))
        print("g2.%s.helper=%s" % (c, b(helper(gs.get(c), c))))
EOF
# shellcheck disable=SC2016  # $SNAP expands in the snap's shell on the hub
RAW=$("$EXEC" exec 'snap run --shell frigate.frigate -c '"'"'"$SNAP/usr/bin/python3.11" -I -'"'" < "$PY"); rc=$?
[ "$rc" = 3 ] && gone
declare -A V; DROPPED=0
while IFS= read -r line; do
  if [[ "$line" =~ ^[a-z0-9_.]{1,80}=[A-Za-z0-9_.]{0,32}$ ]]; then V[${line%%=*}]=${line#*=}; echo "$line" >> "$OUT/facts.txt"
  elif [ -n "$line" ]; then DROPPED=$((DROPPED + 1)); fi
done <<< "$RAW"
[ "$DROPPED" = 0 ] || fail "hub output: $DROPPED line(s) of an unexpected shape dropped unread"
want() { if [ "${V[$1]:-}" = "$2" ]; then pass "$3"; else fail "$4 (got ${V[$1]:-missing})"; fi; }

[ "${V[cfg_ok]:-}" = 1 ] || fail "frigate /config not readable through the snap's python (rc $rc)"
[ "${V[stats_ok]:-}" = 1 ] || fail "frigate /stats not readable through the snap's python"
[ "${V[g2_ok]:-}" = 1 ] || fail "go2rtc /api/streams not readable through the snap's python"
if [ "${V[cfg_ok]:-}" = 1 ]; then
  if [ "$STAGE" = gate ]; then
    want mqtt.enabled 0 "mqtt off (decision 4: off until G2 holds)" "mqtt is already on before F1 (decision 4)"
  else
    want mqtt.enabled 1 "mqtt on" "mqtt is not on"
    want mqtt.host_loopback 1 "mqtt host 127.0.0.1" "mqtt host is not 127.0.0.1 (D4; the broker binds IPv4 loopback, so not localhost)"
    want mqtt.port 1883 "mqtt port 1883" "mqtt port is not 1883"
    want mqtt.user_set 1 "mqtt user set" "mqtt user not set (D4: Frigate's own broker login)"
    want mqtt.password_set 1 "mqtt password set" "mqtt password not set"
    want mqtt.prefix_default 1 "mqtt topic_prefix frigate" "mqtt topic_prefix is not frigate (W-18's ACL rows name frigate/#)"
    want mqtt.client_id_default 1 "mqtt client_id frigate" "mqtt client_id is not frigate"
  fi
  IFS=, read -r -a CL <<< "$CAMS"
  for c in "${CL[@]}"; do
    if [ "${V[cam.$c.present]:-0}" != 1 ]; then fail "camera $c: not in Frigate's config"; continue; fi
    want "cam.$c.live_first_is_name" 1 "camera $c: first live stream is its own name" \
      "camera $c: first live stream is not '$c' (G0: HA would pull a different stream)"
    want "g2.$c.stream" 1 "camera $c: go2rtc serves a stream named $c" "camera $c: go2rtc serves no stream named $c (W-23 D8)"
    want "g2.$c.helper" 1 "camera $c: go2rtc's stream $c is the ezviz-source helper" \
      "camera $c: go2rtc's stream $c is not the ezviz-source helper (changed on Frigate's Settings › go2rtc streams page? plan §4.4)"
    fps=${V[cam.$c.camera_fps]:-0}
    if awk -v f="$fps" 'BEGIN { exit !(f + 0 > 0) }'; then pass "camera $c: camera_fps $fps"
    else fail "camera $c: camera_fps $fps, want > 0 (G0: not detecting)"; fi
    if [ "$STAGE" = after ]; then
      want "cam.$c.in_frigate_go2rtc" 1 "camera $c: a key of Frigate's go2rtc.streams" \
        "camera $c: not a key of Frigate's go2rtc.streams (F1 placeholder missing: HA would show stills only)"
    else
      info "camera $c: in Frigate's go2rtc.streams=${V[cam.$c.in_frigate_go2rtc]:-?}"
    fi
  done
  [ "${V[cams_skipped]:-0}" = 0 ] || info "${V[cams_skipped]} camera(s) with a name outside ^[a-z0-9_]{1,32}\$ not shown"
fi
echo "ha-check: stage $STAGE, $FAILS FAIL; evidence in $OUT"
[ "$FAILS" = 0 ] || exit 1
exit 0
