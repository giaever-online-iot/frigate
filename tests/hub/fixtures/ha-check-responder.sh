#!/usr/bin/env bash
# Fake hub for tests/hub/ha-check.test.sh (the stub ssh's $STUB_RESPONDER). $1 = "sudo -n sh -c '<cmd>'". The command
# runs FOR REAL under /bin/sh with fixtures/ha-check-stub first on PATH (ss, snap), so ha-check.sh's own hub commands
# are what is tested. Every <cmd> is appended to $STUB_ST/cmds. stdin passes through (the python script).
set -u
st="${STUB_ST:?}"; fx=$(cd "$(dirname "$0")" && pwd)
eval "set -- $1"
[ "$1 $2 $3 $4" = "sudo -n sh -c" ] || { echo "responder: not a sudo -n sh -c call: $*" >&2; exit 99; }
cmd=$5; printf '%s\n' "$cmd" >> "$st/cmds"
PATH="$fx/ha-check-stub:$PATH" exec sh -c "$cmd"
