#!/usr/bin/env bash
# tests/w16-refresh.sh's guards, with a stub `snap` on PATH that records every call (no real snap is ever touched).
# The calls file is appended to across every guard case and checked once at the end (R6): no guard may reach an
# install/remove/revert/set/refresh. Each run is bounded by `timeout`, so a broken guard fails fast instead of polling.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
REPO=$PWD
fail=0; T=$(mktemp -d); trap 'rm -rf "${T:?}"' EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
mkdir -p "$T/bin"; : > "$T/a.snap"; : > "$T/b.snap"; : > "$T/calls"
printf '#!/bin/sh\necho "$*" >> "%s/calls"\n[ "$1 $2" = "list frigate" ] && [ -n "${STUB_INSTALLED:-}" ] && exit 0\n[ "$1" = list ] && exit 1\nexit 0\n' "$T" > "$T/bin/snap"
chmod +x "$T/bin/snap"
# run [VAR=val...]: run the script with ARGS from $DIR (default the repo root); prints its exit status.
run() { (cd "${DIR:-$REPO}" && env PATH="$T/bin:$PATH" "$@" timeout 30 bash "$REPO/tests/w16-refresh.sh" "${ARGS[@]}" > "$T/out" 2>&1); echo $?; }
check "script is executable (R3)" 0 "$(if [ -x tests/w16-refresh.sh ]; then echo 0; else echo 1; fi)"
ARGS=();                                   check "no args: exit 2" 2 "$(run W16_EUID=0)"
ARGS=(--old "$T/a.snap");                  check "--old without --new: exit 2" 2 "$(run W16_EUID=0)"
check "--old without --new: usage message" 1 "$(grep -c '^w16-refresh: usage: --old <snap> --new <snap>$' "$T/out")"
ARGS=(--new "$T/b.snap" --old);            check "--old without a value: exit 2 (no endless loop)" 2 "$(run W16_EUID=0)"
check "--old without a value: usage message" 1 "$(grep -c '^w16-refresh: usage: --old <snap> --new <snap>$' "$T/out")"
ARGS=(--old "$T/a.snap" --new "$T/b.snap" --bogus); check "unknown argument: exit 2" 2 "$(run W16_EUID=0)"
ARGS=(--old "$T/a.snap" --new "$T/missing.snap"); check "missing file: exit 2" 2 "$(run W16_EUID=0)"
check "missing file: message" 1 "$(grep -c '^w16-refresh: no such file: ' "$T/out")"
ARGS=(--old "$T/a.snap" --new "$T/b.snap"); check "not root: exit 2" 2 "$(run W16_EUID=1000)"; check "not root: message" 1 "$(grep -c '^w16-refresh: run as root$' "$T/out")"
check "installed: exit 2" 2 "$(run W16_EUID=0 STUB_INSTALLED=1)"
check "installed: message (nit C)" 1 "$(grep -cF "frigate is installed: run 'snap remove --purge frigate' first (nit C: rtsp.access must start unset)" "$T/out")"
# Relative .snap paths are the caller's (the script must not resolve them against the repository root).
ARGS=(--old a.snap --new b.snap); check "relative paths from the caller's dir: reach the installed guard" 2 "$(DIR=$T run W16_EUID=0 STUB_INSTALLED=1)"
check "relative paths from the caller's dir: nit C message, not 'no such file'" 1 "$(grep -cF "frigate is installed: run 'snap remove --purge frigate' first" "$T/out")"
check "the stub snap was reached (installed guard asked it)" 1 "$([ "$(grep -c '^list frigate' "$T/calls")" -ge 1 ] && echo 1 || echo 0)"
check "no install/remove/revert/set/refresh/restart called by any guard (all cases)" 0 "$(grep -cE '^(install|remove|revert|set|unset|refresh|restart)' "$T/calls")"
exit "$fail"
