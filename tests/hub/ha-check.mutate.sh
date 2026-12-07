#!/usr/bin/env bash
# ha-check.mutate.sh: mutation check for ha-check.test.sh (W-15). Each mutant breaks one decision of
# tests/hub/ha-check.sh; the suite must go red on every one. Not a *.test.sh: run by hand and by reviewers.
#   bash tests/hub/ha-check.mutate.sh      # exit 0 iff every mutant is killed
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT
bad=0
cp tests/hub/ssh-exec.sh "$M/ssh-exec.sh"   # ha-check.sh runs $HERE/ssh-exec.sh
cp tests/hub/ha-check.sh "$M/ha-check.sh"
HC_SCRIPT="$M/ha-check.sh" bash tests/hub/ha-check.test.sh > "$M/out" 2>&1 || { echo "BASELINE RED: the suite fails on the unmutated copy; fix it first"; exit 1; }
mutate() { # NAME PERL-SUBSTITUTION, applied to a fresh copy of ha-check.sh
  cp tests/hub/ha-check.sh "$M/ha-check.sh"
  perl -0pi -e "$2" "$M/ha-check.sh"
  if cmp -s tests/hub/ha-check.sh "$M/ha-check.sh"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if HC_SCRIPT="$M/ha-check.sh" bash tests/hub/ha-check.test.sh > "$M/out" 2>&1; then echo "SURVIVED    - $1"; bad=1
  else echo "killed      - $1 ($(grep -c '^FAIL' "$M/out") checks red)"; fi
}
mutate "M1 any-address counted as loopback"     's/0\.0\.0\.0\|\x27\*\x27\|\x27\[::\]\x27\) k=any/0.0.0.0|\x27*\x27|\x27[::]\x27) k=loopback/'
mutate "M2 a LAN address counted as loopback"   's/\*\) k=other/*) k=loopback/'
mutate "M3 8554 not required on loopback"       's/for p in 5000 5001 1984 8554 1883; do/for p in 5000 5001 1984 1883; do/'
mutate "M4 1883 not required on loopback"       's/for p in 5000 5001 1984 8554 1883; do/for p in 5000 5001 1984 8554; do/'
mutate "M5 mixed classes accepted"              's/if \[ "\$c" = loopback \]; then/if [[ "\$c" == loopback* ]]; then/'
mutate "M6 ss failure not a FAIL"               's/fail "listeners: ss -ltnH gave nothing/info "listeners: ss -ltnH gave nothing/'
mutate "M7 gate accepts MQTT on"                's/    want mqtt\.enabled 0 /    : want mqtt.enabled 0 /'
mutate "M8 after skips the host check"          's/    want mqtt\.host_loopback 1 /    : want mqtt.host_loopback 1 /'
mutate "M9 after skips the password check"      's/    want mqtt\.password_set 1 /    : want mqtt.password_set 1 /'
mutate "M10 after skips the user check"         's/    want mqtt\.user_set 1 /    : want mqtt.user_set 1 /'
mutate "M11 after skips the port check"         's/    want mqtt\.port 1883 /    : want mqtt.port 1883 /'
mutate "M12 after skips the placeholder check"  's/      want "cam\.\$c\.in_frigate_go2rtc" 1 /      : want "cam.\$c.in_frigate_go2rtc" 1 /'
mutate "M13 live-stream name not checked"       's/    want "cam\.\$c\.live_first_is_name" 1 /    : want "cam.\$c.live_first_is_name" 1 /'
mutate "M14 go2rtc stream not checked"          's/    want "g2\.\$c\.stream" 1 /    : want "g2.\$c.stream" 1 /'
mutate "M15 camera_fps 0 accepted"              's/exit !\(f \+ 0 > 0\)/exit !(f + 0 >= 0)/'
mutate "M16 a missing camera is only INFO"      's/fail "camera \$c: not in Frigate\x27s config"/info "camera \$c: not in Frigate\x27s config"/'
mutate "M17 shape filter off"                   's/=\[A-Za-z0-9_\.\]\{0,32\}\$ \]\]/=.*\$ ]]/'
mutate "M18 dropped lines not a FAIL"           's/\[ "\$DROPPED" = 0 \] \|\| fail/[ "\$DROPPED" = 0 ] || info/'
mutate "M19 master gone not exit 3"             's/nothing more checked \(exit 3\)" >&2; exit 3; \}/nothing more checked (exit 3)" >&2; exit 1; }/'
mutate "M20 python prints the broker user"      's/print\("mqtt\.user_set=" \+ b\(bool\(m\.get\("user"\)\)\)\)/print("mqtt.user_set=" + str(m.get("user")))/'
mutate "M21 config unreadable not a FAIL"       's/\[ "\$\{V\[cfg_ok\]:-\}" = 1 \] \|\| fail/[ "\${V[cfg_ok]:-}" = 1 ] || info/'
mutate "M22 [::1] not counted as loopback"      's/127\.\*\|\x27\[::1\]\x27\) k=loopback/127.*) k=loopback/'
mutate "M23 stats unreadable not a FAIL"        's/\[ "\$\{V\[stats_ok\]:-\}" = 1 \] \|\| fail/[ "\${V[stats_ok]:-}" = 1 ] || info/'
mutate "M24 helper source not checked"         's/    want "g2\.\$c\.helper" 1 /    : want "g2.\$c.helper" 1 /'
mutate "M25 python: any exec counts as helper" 's/v\.startswith\("exec:"\) and \("\/bin\/ezviz-source %s " % c\) in v/v.startswith("exec:")/'
mutate "M26 python: only the url form read"    's/for k in \("url", "source"\):/for k in ("url",):/'
mutate "M27 python: any camera's helper counts" 's/\("\/bin\/ezviz-source %s " % c\) in v/"\/bin\/ezviz-source " in v/'
mutate "M28 master gone during the python read not exit 3" 's/(RAW=\$\([^\n]*\n)\[ "\$rc" = 3 \] && gone\n/$1/'
mutate "M29 a third (write) hub command" 's/(# --- 2\. Frigate and go2rtc)/"\$EXEC" exec \x27: > \/dev\/null\x27 < \/dev\/null > \/dev\/null\n$1/'
mutate "M30 python prints the raw mqtt host" 's/print\("mqtt\.host_loopback=" \+ b\(m\.get\("host"\) == "127\.0\.0\.1"\)\)/print("mqtt.host_loopback=" + b(m.get("host") == "127.0.0.1")); print("mqtt.host=" + str(m.get("host")))/'
exit "$bad"
