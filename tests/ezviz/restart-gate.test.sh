#!/usr/bin/env bash
# W-25 gate S3(d) (spec D14, plan Task 1): Frigate's one detect+record ffmpeg across source restarts, audio on, with
# the plan's mitigation (preset-rtsp-generic). Laptop only: the local amd64 snap file (else SKIP). Run it under
# flock -w 3600 /tmp/claude-1000/chim-suites.lock.
cd "$(dirname "$0")/../.." || exit 1
skip() { echo "SKIP - restart-gate.test: $*"; exit 0; }
SNAP_FILE=${M7C_AMD64_SNAP:-$HOME/.cache/frigate-m7c-evidence/amd64/frigate_0.18.2_amd64.snap}
[ -f "$SNAP_FILE" ] || skip "no local amd64 snap file"
command -v unsquashfs >/dev/null || skip "no unsquashfs"
out=$(python3 -I tests/ezviz/restart_gate.py --source synth --sessions av,s,av,av --input generic 2>&1); rc=$?
printf '%s\n' "$out"
[ "$rc" = 77 ] && skip "restart_gate.py: tool missing"
[ "$rc" = 2 ] && { echo "FAIL - restart-gate.test: INVALID run (the source never started), not a measurement"; exit 1; }
printf '%s\n' "$out" | grep -Eq '^restart-gate: PASS source=synth sessions=av,s,av,av input=generic .* restarts=[3-9]$' \
  || { echo "FAIL - restart-gate.test: the gate did not pass with >= 3 restarts (rc=$rc)"; exit 1; }
echo "ok - restart-gate.test: S3(d) synthetic, preset-rtsp-generic"
