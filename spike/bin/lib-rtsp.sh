# W-16: the RTSP login model, shared by bin/go2rtc-run, the configure hook and bin/rtsp-credentials.
# Sourced (POSIX sh). The generator's DEFAULT_RTSP_ACCESS, SNAP_RTSP_USERNAME and SNAP_RTSP_PASSWORD_NAME
# must equal these (tests/test_go2rtc_config_gen.py compares the text). Decision 1: the default is auth.
RTSP_ACCESS_DEFAULT=auth
RTSP_USER=frigate
RTSP_PW_NAME=GO2RTC_RTSP_PASSWORD
rtsp_cred_dir() { printf '%s' "$SNAP_COMMON/credentials"; }
# D5 (SF3): usable = a regular, readable file with at least one non-whitespace character.
rtsp_pw_usable() { [ -f "$1" ] && [ -r "$1" ] && grep -q '[^[:space:]]' "$1"; }
rtsp_access_valid() { case "$1" in auth|loopback|open) return 0 ;; *) return 1 ;; esac; }
