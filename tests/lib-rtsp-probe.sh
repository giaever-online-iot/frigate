# W-16: raw RTSP probes for the test suites and the smoke harness (bash, sourced). Never prints a token, and never
# puts one on a child's argv: the request is built by an exported function inside `timeout`, from the environment.
_rtsp_req_child() {
  local hdr="" extra="" code=""
  exec 3<>"/dev/tcp/$RTSP_H/$RTSP_P" 2>/dev/null || exit 3
  [ -n "${RTSP_TOKEN:-}" ] && hdr="Authorization: Basic $RTSP_TOKEN"$'\r\n'
  [ "$RTSP_M" = ANNOUNCE ] && extra=$'Content-Type: application/sdp\r\nContent-Length: 0\r\n'
  printf '%s rtsp://%s:%s%s RTSP/1.0\r\nCSeq: 1\r\n%s%s\r\n' "$RTSP_M" "$RTSP_H" "$RTSP_P" "$RTSP_PATH" "$hdr" "$extra" >&3
  IFS=' ' read -r _ code _ <&3 || [ -n "$code" ] || exit 4
  printf '%s' "$code"
}
# rtsp_req METHOD HOST PORT PATH [TOKEN] -> status code (3 digits) | refused | noanswer
rtsp_req() {
  local out rc
  out=$(export -f _rtsp_req_child
        RTSP_M=$1 RTSP_H=$2 RTSP_P=$3 RTSP_PATH=$4 RTSP_TOKEN=${5:-} timeout 5 bash -c _rtsp_req_child 2>/dev/null)
  rc=$?
  case $rc in
    0) case "$out" in [0-9][0-9][0-9]) printf '%s' "$out" ;; *) printf noanswer ;; esac ;;  # R23: a status is 3 digits
    3) printf refused ;;
    *) printf noanswer ;;
  esac
}
# rtsp_token_file USER FILE -> base64 "USER:<password>"; the password goes through builtins and a pipe only.
rtsp_token_file() { local pw=""; read -r pw < "$2" || [ -n "$pw" ]; pw=${pw%$'\r'}; printf '%s:%s' "$1" "$pw" | base64 -w0; }
# rtsp_lan_addr -> this host's non-loopback IPv4 source address (default route); rc 1 when there is none.
rtsp_lan_addr() {
  local a; a=$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -1)
  case "$a" in ''|127.*) return 1 ;; esac
  printf '%s' "$a"
}
# rtsp_settle SNAP_NAME SECS [OLDPID]: poll once a second, at most SECS times, until SNAP_NAME's go2rtc service is active
# and something listens on :8554; rc 0 then, rc 1 on timeout. With OLDPID (a restart the caller just asked for), the unit's
# MainPID must first be non-zero and differ from OLDPID, so the old listener is never mistaken for the new one.
# Needs snapd and systemd (the smoke harness and tests/w16-refresh.sh, as root). Output is drained, never `grep -q`.
rtsp_settle() {
  local snap=$1 secs=$2 old=${3:-} i pid
  for ((i = 0; i < secs; i++)); do
    if [ -n "$old" ]; then
      pid=$(systemctl show -p MainPID --value "snap.$snap.go2rtc.service" 2>/dev/null)
      if [ -z "$pid" ] || [ "$pid" = 0 ] || [ "$pid" = "$old" ]; then sleep 1; continue; fi
    fi
    if snap services "$snap.go2rtc" 2>/dev/null | grep ' active' >/dev/null \
       && ss -tln 2>/dev/null | grep ':8554 ' >/dev/null; then
      return 0
    fi
    sleep 1
  done
  return 1
}
# rtsp_retry CMD...: run CMD (an rtsp_req call) up to 3 times, 5 s apart while it answers 404 or noanswer (go2rtc's exec
# producer may still be starting); prints the last answer. Any other answer (401, 200, refused) is final at once.
rtsp_retry() {
  local i r=""
  for i in 1 2 3; do
    r=$("$@")
    case "$r" in 404|noanswer) [ "$i" -lt 3 ] && sleep 5 ;; *) break ;; esac
  done
  printf '%s' "$r"
}
