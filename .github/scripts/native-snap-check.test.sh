#!/usr/bin/env bash
# Hermetic test of native-snap-check.sh (W-35 D8, D13(b)). Real squashfs fixtures from mksquashfs,
# no stubs: the point is the real meta/snap.yaml read. Needs mksquashfs/unsquashfs (squashfs-tools,
# a dependency of snapd on the runners); a missing tool is a FAIL, never a skip.
#   C1  a good snap: exit 0, "ok <file> bytes=<n> sha256=<hex>", the sha256 is the file's
#   C2  the wrong arch                     C3  two archs where one is wanted
#   C4  the wrong version                  C5  the wrong name
#   C6  devmode                            C7  a truncated file
#   C8  smaller than the default MIN_BYTES C9  no such file
#   C10 a quoted version is read           C11 a later "- arm64" list (not architectures) is ignored
#   C12 the flow form [arm64] is read      C13 wrong argument count
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CHK="$HERE/native-snap-check.sh"
fail=0
check() { # desc expected actual
  if [ "$2" = "$3" ]; then printf 'ok   - %s\n' "$1"
  else printf 'FAIL - %s\n       expected: [%s]\n       actual:   [%s]\n' "$1" "$2" "$3"; fail=1; fi
}
for t in mksquashfs unsquashfs sha256sum; do
  command -v "$t" >/dev/null 2>&1 || { echo "FAIL - $t is not on PATH"; exit 1; }
done
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
# mk NAME YAML-LINES... -> $T/NAME.snap holding meta/snap.yaml with those lines
mk() {
  local n="$1"; shift
  mkdir -p "$T/$n/meta"; printf '%s\n' "$@" >"$T/$n/meta/snap.yaml"
  # Incompressible, so the image is far larger than squashfs's 4 KiB padding and C7's cut lands inside it.
  head -c 65536 /dev/urandom >"$T/$n/payload"
  mksquashfs "$T/$n" "$T/$n.snap" -noappend -quiet -all-root >/dev/null
}
good=("name: frigate" "version: 0.18.2" "architectures:" "- arm64" "confinement: strict" "grade: stable")
mk good "${good[@]}"
mk amd64 "name: frigate" "version: 0.18.2" "architectures:" "- amd64" "confinement: strict"
mk two "name: frigate" "version: 0.18.2" "architectures:" "- amd64" "- arm64" "confinement: strict"
mk oldver "name: frigate" "version: 0.18.1" "architectures:" "- arm64" "confinement: strict"
mk other "name: frigatex" "version: 0.18.2" "architectures:" "- arm64" "confinement: strict"
mk devmode "name: frigate" "version: 0.18.2" "architectures:" "- arm64" "confinement: devmode"
mk quoted "name: frigate" "version: '0.18.2'" "architectures:" "- arm64" "confinement: strict"
mk later "name: frigate" "version: 0.18.2" "architectures:" "- amd64" "apps:" "  x:" "    plugs:" "- arm64" "confinement: strict"
mk flow "name: frigate" "version: 0.18.2" "architectures: [arm64]" "confinement: strict"
size="$(stat -c %s "$T/good.snap")"
head -c "$((size / 2))" "$T/good.snap" >"$T/cut.snap"

run() { MIN_BYTES="${MB-1}" bash "$CHK" "$@" 2>&1; echo "rc=$?"; }
out="$(run "$T/good.snap" arm64 0.18.2)"
check "C1 a good snap passes" "ok $T/good.snap bytes=$size sha256=$(sha256sum "$T/good.snap" | cut -d' ' -f1)
rc=0" "$out"
reason() { run "$@" | sed -n 's/^::error::native-snap-check: //p;s/^rc=//p' | paste -sd'|'; }
check "C2 the wrong arch"        "architectures are 'amd64', not exactly arm64|1" "$(reason "$T/amd64.snap" arm64 0.18.2)"
check "C3 two archs"             "architectures are 'amd64 arm64', not exactly arm64|1" "$(reason "$T/two.snap" arm64 0.18.2)"
check "C4 the wrong version"     "version is '0.18.1', not 0.18.2|1" "$(reason "$T/oldver.snap" arm64 0.18.2)"
check "C5 the wrong name"        "name is 'frigatex', not frigate|1" "$(reason "$T/other.snap" arm64 0.18.2)"
check "C6 devmode"               "confinement is 'devmode', not strict|1" "$(reason "$T/devmode.snap" arm64 0.18.2)"
check "C7 a truncated file"      "$T/cut.snap is not a complete squashfs|1" "$(reason "$T/cut.snap" arm64 0.18.2)"
check "C8 below the default MIN_BYTES" "$T/good.snap is $size bytes, smaller than 500000000|1" "$(MB='' reason "$T/good.snap" arm64 0.18.2)"
check "C9 no such file"          "no such file: $T/none.snap|1" "$(reason "$T/none.snap" arm64 0.18.2)"
check "C10 a quoted version"     "0" "$(run "$T/quoted.snap" arm64 0.18.2 | sed -n 's/^rc=//p')"
check "C11 a later list is not architectures" "architectures are 'amd64', not exactly arm64|1" "$(reason "$T/later.snap" arm64 0.18.2)"
check "C12 the flow form"        "0" "$(run "$T/flow.snap" arm64 0.18.2 | sed -n 's/^rc=//p')"
check "C13 wrong argument count" "usage: native-snap-check.sh <snap> <arch> <version>|1" "$(reason "$T/good.snap" arm64)"
[ "$fail" -eq 0 ] && echo "All native-snap-check tests passed." || echo "Some native-snap-check tests FAILED."
exit "$fail"
