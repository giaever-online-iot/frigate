#!/usr/bin/env bash
# opencv-artifact.sh - the snap ships no headless opencv and the contrib cv2 is wired up.
# Usage: tests/opencv-artifact.sh <snap-file|root-dir>
#   Root = the snap root (contains usr/lib/python3.11/site-packages). For a snap
#   file only site-packages/cv2 and site-packages/opencv_* are extracted.
#   Prints "ok   - <check>" or "FAIL - <check>: <detail>" per check, then
#   "opencv-artifact: PASS" or "opencv-artifact: FAIL (<n>)".
#   Exit 0 all ok, 1 any FAIL, 2 usage error or unreadable input (fails closed).
#   Env OPENCV_ARTIFACT_READELF (default readelf) names the readelf to call.
set -uo pipefail
export LC_ALL=C
[ $# -eq 1 ] || { sed -n '2,9p' "$0" >&2; exit 2; }
READELF=${OPENCV_ARTIFACT_READELF:-readelf}
T=$(mktemp -d); trap 'chmod -R u+rwX "$T" 2>/dev/null; rm -rf "$T"' EXIT
PY=usr/lib/python3.11/site-packages

if [ -d "$1" ]; then
  ROOT=$1
elif [ -f "$1" ]; then
  unsquashfs -n -d "$T/r" "$1" "$PY/cv2" "$PY/opencv_*" >/dev/null 2>&1 \
    || { echo "opencv-artifact: unsquashfs failed: $1" >&2; exit 2; }
  ROOT=$T/r
else
  echo "opencv-artifact: no such file or dir: $1" >&2; exit 2
fi
SP=$ROOT/$PY
[ -d "$SP" ] || { echo "opencv-artifact: no $PY under $1" >&2; exit 2; }

nfail=0
ok() { echo "ok   - $1"; }
bad() { echo "FAIL - $1: $2"; nfail=$((nfail+1)); }

# 1. no headless path (-e or -L: a dangling symlink still counts)
found=""
for p in "$SP"/opencv_python_headless*; do
  if [ -e "$p" ] || [ -L "$p" ]; then found="$found ${p##*/}"; fi
done
if [ -z "$found" ]; then ok "no headless path"; else bad "no headless path" "present:$found"; fi

# 2. exactly one contrib dist-info dir
di=0
for p in "$SP"/opencv_contrib_python-*.dist-info; do [ -d "$p" ] && di=$((di+1)); done
if [ "$di" -eq 1 ]; then ok "contrib dist-info"; else bad "contrib dist-info" "want 1 dir, found $di"; fi

# 3. contrib libs dir
if [ -d "$SP/opencv_contrib_python.libs" ]; then ok "contrib libs dir"; else bad "contrib libs dir" "missing $SP/opencv_contrib_python.libs"; fi

# 4. cv2/version.py says contrib, not headless
if grep -qx 'contrib = True' "$SP/cv2/version.py" 2>/dev/null && grep -qx 'headless = False' "$SP/cv2/version.py" 2>/dev/null
then ok "version.py contrib"; else bad "version.py contrib" "need 'contrib = True' and 'headless = False' in cv2/version.py"; fi

# 5+6. dynamic section of cv2.abi3.so
SO=$SP/cv2/cv2.abi3.so
[ -f "$SO" ] || { echo "opencv-artifact: missing $SO" >&2; exit 2; }
dyn=$("$READELF" -d "$SO" 2>/dev/null) || { echo "opencv-artifact: readelf failed on $SO" >&2; exit 2; }

want='$ORIGIN/../opencv_contrib_python.libs'
if printf '%s\n' "$dyn" | grep -E '\((RPATH|RUNPATH)\)' | sed -n 's/.*\[\(.*\)\].*/\1/p' | grep -qxF -- "$want"
then ok "rpath"; else bad "rpath" "no RPATH/RUNPATH exactly [$want]"; fi

needed=$(printf '%s\n' "$dyn" | grep '(NEEDED)' | sed -n 's/.*\[\(.*\)\].*/\1/p' | grep -E -- '-[0-9a-f]{8}(\.|$)')
if [ -z "$needed" ]; then
  bad "needed in contrib libs" "no hash-suffixed NEEDED"
else
  missing=""
  while IFS= read -r n; do
    [ -e "$SP/opencv_contrib_python.libs/$n" ] || missing="$missing $n"
  done <<< "$needed"
  if [ -z "$missing" ]; then
    ok "needed in contrib libs ($(printf '%s\n' "$needed" | wc -l))"
    while IFS= read -r n; do echo "       needed $n"; done <<< "$needed"
  else bad "needed in contrib libs" "not in opencv_contrib_python.libs:$missing"; fi
fi

if [ "$nfail" -eq 0 ]; then echo "opencv-artifact: PASS"; exit 0; fi
echo "opencv-artifact: FAIL ($nfail)"; exit 1
