#!/usr/bin/env bash
# rtsp_settle and rtsp_retry (tests/lib-rtsp-probe.sh) against stub systemctl, snap and ss on PATH, with `sleep` replaced
# by a counting function: hermetic, no root, systemd, snapd or network. Run: bash tests/lib-rtsp-settle.test.sh
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
. tests/lib-rtsp-probe.sh
fail=0; T=$(mktemp -d)
trap 'rm -rf "${T:?}"' EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
SLEEPS=0; sleep() { SLEEPS=$((SLEEPS + 1)); echo x >> "$T/polls"; }
mkdir "$T/bin"
# systemctl prints line N of $T/pids on poll N (the last line sticks); snap services reports $T/state; ss prints $T/ss.
cat > "$T/bin/systemctl" <<'S'
#!/bin/bash
n=$(( $(wc -l < "$STUB/polls") + 1 )); l=$(wc -l < "$STUB/pids"); [ "$n" -gt "$l" ] && n=$l
sed -n "${n}p" "$STUB/pids"
S
cat > "$T/bin/snap" <<'S'
#!/bin/bash
echo "Service         Startup  Current  Notes"; echo "frigate.go2rtc  enabled  $(cat "$STUB/state")  -"
S
printf '#!/bin/bash\ncat "$STUB/ss"\n' > "$T/bin/ss"
chmod +x "$T/bin/systemctl" "$T/bin/snap" "$T/bin/ss"
export STUB=$T PATH="$T/bin:$PATH"
pids() { : > "$T/polls"; SLEEPS=0; printf '%s\n' "$@" > "$T/pids"; }
LAN='LISTEN 0      4096         0.0.0.0:8554       0.0.0.0:*'
echo active > "$T/state"; echo "$LAN" > "$T/ss"
pids 100; rtsp_settle frigate 5; check "settle: active + :8554, no OLDPID -> rc 0" 0 $?
check "settle: ... without a sleep" 0 "$SLEEPS"
pids 100; rtsp_settle frigate 5 100; check "settle: MainPID stays OLDPID -> rc 1" 1 $?
check "settle: ... after SECS polls" 5 "$SLEEPS"
pids 100 100 0 200; rtsp_settle frigate 10 100; check "settle: MainPID 100,100,0,200 vs OLDPID 100 -> rc 0" 0 $?
check "settle: ... after 3 waits" 3 "$SLEEPS"
pids 0 0 300; rtsp_settle frigate 6 0; check "settle: OLDPID 0 (failed unit) waits for a non-zero MainPID -> rc 0" 0 $?
check "settle: ... after 2 waits" 2 "$SLEEPS"
echo inactive > "$T/state"; pids 200; rtsp_settle frigate 4; check "settle: inactive -> rc 1" 1 $?
echo active > "$T/state"
echo 'LISTEN 0 4096 127.0.0.1:1984 0.0.0.0:*' > "$T/ss"; pids 200; rtsp_settle frigate 4; check "settle: no :8554 listener -> rc 1" 1 $?
echo 'LISTEN 0 4096 127.0.0.1:85540 0.0.0.0:*' > "$T/ss"; pids 200; rtsp_settle frigate 4; check "settle: :85540 is not :8554 -> rc 1" 1 $?
echo 'LISTEN 0 4096 127.0.0.1:8554 0.0.0.0:*' > "$T/ss"; pids 200; rtsp_settle frigate 4; check "settle: loopback :8554 counts -> rc 0" 0 $?
# rtsp_retry: answers() queues one answer per call of `nxt`; $T/n counts the calls.
nxt() { local n; n=$(cat "$T/n"); echo $((n + 1)) > "$T/n"; sed -n "$((n + 1))p" "$T/answers"; }
answers() { echo 0 > "$T/n"; printf '%s\n' "$@" > "$T/answers"; SLEEPS=0; }
answers 404 404 200; check "retry: 404,404,200 -> 200" 200 "$(rtsp_retry nxt)"; check "retry: ... 3 tries" 3 "$(cat "$T/n")"
answers noanswer noanswer noanswer; check "retry: noanswer x3 -> noanswer" noanswer "$(rtsp_retry nxt)"
check "retry: ... 3 tries" 3 "$(cat "$T/n")"
answers 404 404 404; rtsp_retry nxt > /dev/null; check "retry: sleeps between tries only (2 for 3)" 2 "$SLEEPS"
answers 401 200; check "retry: 401 is final at once" 401 "$(rtsp_retry nxt)"; check "retry: ... 1 try" 1 "$(cat "$T/n")"
answers refused 200; check "retry: refused is final at once" refused "$(rtsp_retry nxt)"
answers 404 200; check "retry: 404,200 -> 200" 200 "$(rtsp_retry nxt)"
two() { printf '%s|%s' "$1" "$2"; }
check "retry: passes its arguments intact" "a b|c" "$(rtsp_retry two 'a b' c)"
exit "$fail"
