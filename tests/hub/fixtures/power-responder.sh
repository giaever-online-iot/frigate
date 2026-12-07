#!/usr/bin/env bash
# Fake hub for tests/hub/power-check.test.sh (the stub ssh's $STUB_RESPONDER). Every remote command is logged to
# $STUB_ST/cmds and then RUN FOR REAL under /bin/sh with fixtures/power-stub first on PATH (a fake journalctl that
# reads ONE journal ($PC_JOURNAL, JSON lines in journal order) and answers the forms power-check.sh sends; knobs (failure
# modes only): PC_KRC, PC_KRC_BOOT, PC_GARBLE, PC_LBFAIL (see its header). The test builds one journal per case.
# PC_RAW=<text>: answer <text> instead of running the command (a hub whose shell
# answer cannot be parsed).
set -u
st="${STUB_ST:?}"; fx=$(cd "$(dirname "$0")" && pwd)
eval "set -- $1"
[ "$1 $2 $3 $4" = "sudo -n sh -c" ] || { echo "responder: not a sudo -n sh -c call: $*" >&2; exit 99; }
printf '%s\n' "$5" >> "$st/cmds"
[ -n "${PC_RAW:-}" ] && { printf '%s\n' "$PC_RAW"; exit 0; }
PATH="$fx/power-stub:$PATH" exec sh -c "$5"
