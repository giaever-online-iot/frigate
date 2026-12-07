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
# rtsp_req METHOD HOST PORT PATH [TOKEN] -> status code | refused | noanswer
rtsp_req() {
  local out rc
  out=$(export -f _rtsp_req_child
        RTSP_M=$1 RTSP_H=$2 RTSP_P=$3 RTSP_PATH=$4 RTSP_TOKEN=${5:-} timeout 5 bash -c _rtsp_req_child 2>/dev/null)
  rc=$?
  case $rc in
    0) printf '%s' "${out:-noanswer}" ;;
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
