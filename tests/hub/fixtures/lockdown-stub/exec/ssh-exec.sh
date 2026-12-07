#!/bin/sh
# Fake tests/hub/ssh-exec.sh for lockdown-inventory.test.sh. $ST/script: one "rc:fixture-file" line per call, in order.
n=$(( $(cat "$ST/n" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$ST/n"; echo "exec $*" >> "$ST/calls"
line=$(sed -n "${n}p" "$ST/script"); rc=${line%%:*}; f=${line#*:}
[ -n "$f" ] && [ "$rc" = 0 ] && cat "$f"; exit "${rc:-3}"
