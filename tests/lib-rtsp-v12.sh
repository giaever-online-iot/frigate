# W-16 V12 (spec §7; A6 SF4; plan Task 6, PD5, PD6): the read-only RTSP login verdict. Bash, sourced after
# tests/lib-rtsp-probe.sh. Used by tests/spike-smoke.sh, tests/w16-refresh.sh and the hub check (S5).
rtsp_v12_verdict() {
  local a=$1 s=$2 src=$3 cred=$4 app=$5 p=$6 missing=0
  if [ "$a" = - ] || [ "$s" = - ] || [ "$src" = - ]; then missing=1; fi
  if [ "$missing" = 1 ] && [ "$app" = 1 ]; then printf 'FAIL\trtsp V12: go2rtc never started (markers missing on a revision that ships rtsp-credentials)\n'; return 0; fi
  if [ "$missing" = 1 ] && [ "$cred" = 1 ]; then printf 'FAIL\trtsp V12: pre-W-16 after revert (markers missing, /var/snap/frigate/common/credentials present)\n'; return 0; fi
  if [ "$missing" = 1 ]; then printf 'SKIP\trtsp V12: PRE-W16 (installed revision predates W-16); anonymous LAN DESCRIBE answered %s\n' "$p"; return 0; fi
  if [ "$app" = 0 ]; then printf 'FAIL\trtsp V12: pre-W-16 after revert (stale markers on a revision without rtsp-credentials)\n'; return 0; fi
  case "$s/$src/$p/$a" in
    loopback/*/refused/*|off/*/refused/*) printf 'PASS\trtsp V12: loopback (scope %s, LAN connect refused)\n' "$s" ;;
    loopback/*|off/*) printf 'FAIL\trtsp V12: scope %s but the LAN address answered %s, want refused\n' "$s" "$p" ;;
    lan/snap/401/*|lan/operator/401/*) printf 'PASS\trtsp V12: 401 (scope lan, source %s)\n' "$src" ;;
    lan/snap/*|lan/operator/*) printf 'FAIL\trtsp V12: scope lan, source %s, anonymous LAN DESCRIBE answered %s, want 401\n' "$src" "$p" ;;
    lan/none/*/open) printf 'OPEN\trtsp V12: OPEN (rtsp.access=open set by the owner; LAN RTSP is anonymous, anonymous DESCRIBE answered %s)\n' "$p" ;;
    lan/none/*) printf 'FAIL\trtsp V12: anonymous LAN RTSP (scope lan, source none) with rtsp.access applied %s\n' "$a" ;;
    *) printf 'FAIL\trtsp V12: unexpected markers (applied %s, scope %s, source %s)\n' "$a" "$s" "$src" ;;
  esac
}
_w16_marker() { local v=-; if [ -r "$1" ]; then read -r v < "$1" || true; fi; printf '%s' "${v:--}"; }
rtsp_v12_gather() {
  local r=${W16_ROOT:-} port=${W16_RTSP_PORT:-8554} a s src cred=0 app=0 lan p
  a=$(_w16_marker "$r/var/snap/frigate/current/rtsp-access.applied")
  s=$(_w16_marker "$r/var/snap/frigate/current/rtsp-listen.scope")
  src=$(_w16_marker "$r/var/snap/frigate/current/rtsp-credentials.source")
  [ -d "$r/var/snap/frigate/common/credentials" ] && cred=1
  [ -e "$r/snap/frigate/current/bin/rtsp-credentials" ] && app=1
  # M1: no non-loopback IPv4 -> probe answer "noaddr"; rows 1-4 need no probe (a pre-W-16 host stays SKIP), and
  # rows 6/8 FAIL on it (a loopback probe cannot show a login).
  if lan=$(rtsp_lan_addr); then
    case "$s" in
      loopback|off) p=$(rtsp_req OPTIONS "$lan" "$port" /) ;;
      *)            p=$(rtsp_req DESCRIBE "$lan" "$port" /test) ;;
    esac
  else
    p=noaddr
  fi
  rtsp_v12_verdict "$a" "$s" "$src" "$cred" "$app" "$p"
}
