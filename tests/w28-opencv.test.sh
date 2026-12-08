#!/usr/bin/env bash
# W-28 static assertions (hermetic: reads snap/snapcraft.yaml and spike/wheels-src only; no network, no git).
# Run: bash tests/w28-opencv.test.sh   (exit 0 = all ok)
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
FAILS=0
t() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then echo "ok   - $n"; else echo "FAIL - $n"; FAILS=$((FAILS+1)); fi; }
Y=${W28_YAML:-snap/snapcraft.yaml}
REQ=${W28_REQ:-spike/wheels-src/requirements-core.txt}
# The block of one top-level app / part: from "  <name>:" to the next 2-space key or section.
blk() { awk -v k="  $2:" -v s="$1:" '$0==s{on=1;next} on&&/^[a-z]/{on=0} on&&$0==k{f=1;print;next} f&&/^  [^ ]/{f=0} f{print}' "$Y"; }
part() { blk parts "$1"; }

# T1: exactly one "    prime:" line in spike-wheels.
t1() { [ "$(part spike-wheels | grep -cx '    prime:')" = 1 ]; }
# T2: the list items directly under it (comments stripped, trailing spaces trimmed), in order.
t2() {
  local got want
  got=$(part spike-wheels | awk '$0=="    prime:"{f=1;next} f&&/^      - /{sub(/^      - /,"");sub(/[ \t]+#.*$/,"");sub(/[ \t]+$/,"");print;next} f{f=0}')
  want=$'-usr/lib/python3.11/site-packages/opencv_python_headless.libs\n-usr/lib/python3.11/site-packages/opencv_python_headless-*.dist-info'
  [ "$got" = "$want" ]
}
# T3: no "    stage:" filter in spike-wheels (stage-packages: must not count).
t3() { ! part spike-wheels | grep -qx '    stage:'; }
# T4: nothing in the file pip-uninstalls opencv (comments excluded).
RE='^[^#]*pip[^#]*uninstall[^#]*opencv'
t4() { ! grep -qE "$RE" "$Y"; }
t5() { grep -qxF 'opencv-python-headless == 4.11.0.*' "$REQ" && grep -qxF 'opencv-contrib-python == 4.11.0.*' "$REQ"; }
t6() { ! grep -qE "$RE" <<<'env -i PATH=/usr/bin:/bin "$D/bin/python3.12" -I -m pip uninstall -y pip'; }
t7() { ! grep -qE "$RE" <<<'      # W-28: never pip uninstall opencv-python-headless (its RECORD claims contrib'"'"'s cv2/)' \
    && grep -qE "$RE" <<<'      "$CRAFT_STAGE/usr/bin/python3.11" -m pip uninstall -y opencv-python-headless'; }

t "prime key" t1
t "prime entries" t2
t "no stage filter (P1)" t3
t "no opencv uninstall (P1, D4)" t4
t "requirements mirror (D3)" t5
t "T4 regex is opencv-specific" t6
t "T4 regex skips comments" t7
echo "---"
if [ "$FAILS" -eq 0 ]; then echo "all ok"; exit 0; fi
echo "$FAILS FAIL"; exit 1
