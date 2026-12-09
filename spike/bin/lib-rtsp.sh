# W-16: the RTSP login model, shared by bin/go2rtc-run, the configure hook and bin/rtsp-credentials.
# Sourced (POSIX sh). The generator's DEFAULT_RTSP_ACCESS, SNAP_RTSP_USERNAME and SNAP_RTSP_PASSWORD_NAME
# must equal these (tests/test_go2rtc_config_gen.py compares the text). Decision 1: the default is auth.
RTSP_ACCESS_DEFAULT=auth
RTSP_USER=frigate
RTSP_PW_NAME=GO2RTC_RTSP_PASSWORD
rtsp_cred_dir() { printf '%s' "$SNAP_COMMON/credentials"; }
# R31-I2a: rtsp_cred_ok FILE MINLEN: a regular, readable file holding exactly one line (one optional trailing newline,
# no CR, no NUL: -a reads it as text) of MINLEN or more [A-Za-z0-9_-]. go2rtc substitutes ${NAME} into its YAML text
# before parsing it, and a broken YAML makes it run on its defaults (an anonymous API and RTSP on every interface).
rtsp_cred_ok() { [ -f "$1" ] && [ -r "$1" ] && [ "$(grep -ac '' "$1")" = 1 ] && LC_ALL=C grep -Eaqx "[A-Za-z0-9_-]{$2,}" "$1"; }
# D5 (R31-I2a): the snap password is usable iff rtsp_cred_ok with 16 or more characters (96 bits; token_urlsafe(24) gives
# 32): it is substituted into go2rtc's YAML text and sent inside an RTSP URL, so only URL- and YAML-safe characters.
rtsp_pw_usable() { rtsp_cred_ok "$1" 16; }
# D5 (R31-I2b): the regeneration trigger: no non-whitespace character (callers check -f first). A non-blank file that is
# not usable was written on purpose and is never regenerated; go2rtc-run refuses to start (D6).
rtsp_pw_blank() { ! grep -q '[^[:space:]]' "$1"; }
rtsp_access_valid() { case "$1" in auth|loopback|open) return 0 ;; *) return 1 ;; esac; }
