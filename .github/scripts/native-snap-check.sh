#!/usr/bin/env bash
# native-snap-check.sh - validate a natively built snap before it becomes an artifact (W-35 D8).
# Usage: native-snap-check.sh <snap> <arch> <version>
#   MIN_BYTES (env, default 500000000): the smallest size accepted.
# Exit 0 and print "ok <snap> bytes=<n> sha256=<hex>" iff the file is a complete squashfs whose
# meta/snap.yaml has name frigate, version <version>, architectures exactly [<arch>] and
# confinement strict, and it is at least MIN_BYTES long. Otherwise print one
# "::error::native-snap-check: <reason>" line and exit 1.
set -euo pipefail
fail() { echo "::error::native-snap-check: $*"; exit 1; }
[ "$#" -eq 3 ] || fail "usage: native-snap-check.sh <snap> <arch> <version>"
snap="$1" arch="$2" version="$3"
min="${MIN_BYTES:-500000000}"
[[ "$min" =~ ^[0-9]+$ ]] || fail "MIN_BYTES is not a number: $min"
[ -f "$snap" ] || fail "no such file: $snap"
# The same completeness test as remote-build.sh's snap_ok: unsquashfs reads every inode.
unsquashfs -l "$snap" >/dev/null 2>&1 || fail "$snap is not a complete squashfs"
meta="$(unsquashfs -cat "$snap" meta/snap.yaml 2>/dev/null)" || fail "$snap has no meta/snap.yaml"
# Top-level scalar: the key at column 0, surrounding quotes removed.
top() { printf '%s\n' "$meta" | sed -n "s/^$1: *['\"]\{0,1\}\([^'\"]*\)['\"]\{0,1\} *\$/\1/p" | head -n 1; }
# The block list right after `architectures:` (lines "- x"), and the flow form [a, b].
archs="$(printf '%s\n' "$meta" | awk '
  /^architectures:/ { inb = 1; v = $0; sub(/^architectures:[ ]*/, "", v)
                      if (v != "") { gsub(/[][ ]/, "", v); gsub(/,/, " ", v); print v; exit } next }
  inb && /^- / { sub(/^- /, ""); out = out (out == "" ? "" : " ") $0; next }
  inb { exit }
  END { if (out != "") print out }')"
[ "$(top name)" = frigate ] || fail "name is '$(top name)', not frigate"
[ "$(top version)" = "$version" ] || fail "version is '$(top version)', not $version"
[ "$archs" = "$arch" ] || fail "architectures are '$archs', not exactly $arch"
[ "$(top confinement)" = strict ] || fail "confinement is '$(top confinement)', not strict"
bytes="$(stat -c %s "$snap")"
[ "$bytes" -ge "$min" ] || fail "$snap is $bytes bytes, smaller than $min"
echo "ok $snap bytes=$bytes sha256=$(sha256sum "$snap" | cut -d' ' -f1)"
