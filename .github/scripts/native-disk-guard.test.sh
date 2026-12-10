#!/usr/bin/env bash
# Hermetic test of native-disk-guard.sh (W-35 D6, rev 2 R2). A stub df on PATH reports FAKE_AVAIL.
#   D1 7999999999 bytes: below the 8 GB floor -> ::error::, exit 1
#   D2 8000000000: the floor itself -> ::warning::, exit 0     D3 15999999999 -> ::warning::, exit 0
#   D4 16000000000 -> plain line, exit 0                       D5 an unreadable figure -> ::error::, exit 1
#   D6 FLOOR_GB/NEED_GB from env are used                      D7 no argument -> ::error::, exit 1
#   D8 df is asked about the given path, in bytes
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
G="$HERE/native-disk-guard.sh"
fail=0
check() { # desc expected actual
  if [ "$2" = "$3" ]; then printf 'ok   - %s\n' "$1"
  else printf 'FAIL - %s\n       expected: [%s]\n       actual:   [%s]\n' "$1" "$2" "$3"; fail=1; fi
}
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
mkdir "$T/bin"
printf '%s\n' '#!/usr/bin/env bash' 'printf "%s\n" "$*" >"$DF_ARGS"' 'printf "  Avail\n%s\n" "$FAKE_AVAIL"' >"$T/bin/df"
chmod +x "$T/bin/df"
# g AVAIL [args...] -> "<first line of output>|rc=<rc>"
g() { local a="$1"; shift; local o rc=0
  o="$(PATH="$T/bin:$PATH" DF_ARGS="$T/df.args" FAKE_AVAIL="$a" bash "$G" "$@" 2>&1)" || rc=$?
  printf '%s|rc=%s' "$(head -n 1 <<<"$o")" "$rc"; }
check "D1 below the floor" "::error::disk guard: 7999999999 bytes free on /p, below the 8 GB floor|rc=1" "$(g 7999999999 /p)"
check "D2 at the floor" "::warning::disk guard: 8000000000 bytes free on /p, below 16 GB; building anyway, the sampler records the minimum|rc=0" "$(g 8000000000 /p)"
check "D3 just below the need" "::warning::disk guard: 15999999999 bytes free on /p, below 16 GB; building anyway, the sampler records the minimum|rc=0" "$(g 15999999999 /p)"
check "D4 at the need" "disk guard: 16000000000 bytes free on /p|rc=0" "$(g 16000000000 /p)"
check "D5 an unreadable figure" "::error::disk guard: cannot read the free space of /p|rc=1" "$(g 'n/a' /p)"
check "D6 env thresholds" "::error::disk guard: 15999999999 bytes free on /p, below the 16 GB floor|rc=1" "$(FLOOR_GB=16 NEED_GB=20 g 15999999999 /p)"
check "D7 no argument" "::error::disk guard: usage: native-disk-guard.sh <path>|rc=1" "$(g 1 )"
g 20000000000 /var/pool >/dev/null
check "D8 df asked in bytes about the path" "-B1 --output=avail /var/pool" "$(cat "$T/df.args")"
[ "$fail" -eq 0 ] && echo "All native-disk-guard tests passed." || echo "Some native-disk-guard tests FAILED."
exit "$fail"
