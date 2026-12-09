#!/usr/bin/env bash
# Static test of the W-29 workflow changes. No network: it parses the workflows with yq.
# Rules:
#   W1  lp-sweep.yml runs only on workflow_dispatch: a delete on the CI's Launchpad account is a
#       person's act, never a PR's or a schedule's (D18)
#   W2  its input `delete` is a boolean that defaults to false: a dry run unless asked
#   W3  permissions: contents read, nothing else
#   W4  exactly one step runs lp-cleanup.py: snapcraft's own Python, `sweep --snap-name frigate
#       --min-age-hours 24`, and --delete only when DELETE (= inputs.delete) is true
#   W5  the Launchpad credentials reach that step only through its env, and no run script in the
#       file holds a ${{ secrets.* }} expression (D19)
#   W6  the helper's stderr goes to a file; the credentials file is removed in the same step
#   W7  lint-test.yml's path filters include lp-sweep.yml, so a PR that changes only it runs this
#   W8  D9: pr-build-snap.yml has no timeout-minutes, on its job or any step. A step limit would
#       fail the build step, and the uploads' implicit success() would then skip even the archs
#       that arrived whole
#   W9  pr-build-snap.yml never runs lp-cleanup.py itself (D18: no sweep inside a PR build)
#   W10 the sweep job runs only from main: `if: github.ref == 'refs/heads/main'` (D18: by hand, from main)
# Usage: w29-workflows.test.sh [workflows-dir]   (default: ../workflows)
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WFDIR="${1:-$HERE/../workflows}"
SW="$WFDIR/lp-sweep.yml"; PR="$WFDIR/pr-build-snap.yml"; LINT="$WFDIR/lint-test.yml"
fail=0
check() { # desc expected actual
  if [ "$2" = "$3" ]; then printf 'ok   - %s\n' "$1"
  else printf 'FAIL - %s\n       expected: [%s]\n       actual:   [%s]\n' "$1" "$2" "$3"; fail=1; fi
}
command -v yq >/dev/null 2>&1 || { echo "FAIL - yq is not on PATH"; exit 1; }
for f in "$SW" "$PR" "$LINT"; do [ -f "$f" ] || { echo "FAIL - no workflow file at $f"; exit 1; }; done
# On stdin: a strictly confined yq (the snap) cannot open files under /tmp.
yf() { yq "$1" - <"$2"; }
step='.jobs[].steps[] | select((.run // "") | test("lp-cleanup\\.py"))'
run="$(yf "$step | .run" "$SW")"
has() { printf '%s\n' "$run" | grep -cF -- "$1"; }

check "W1 only workflow_dispatch"              "workflow_dispatch" "$(yf '.on | keys | join(",")' "$SW")"
check "W2 input delete is a boolean"           "boolean" "$(yf '.on.workflow_dispatch.inputs.delete.type' "$SW")"
check "W2 input delete defaults to false"      "false"   "$(yf '.on.workflow_dispatch.inputs.delete.default' "$SW")"
check "W3 permissions: contents read only"     "contents=read" "$(yf '.permissions | to_entries | map(.key + "=" + .value) | join(",")' "$SW")"
check "W4 one step runs the helper"            "1" "$(yf "[$step] | length" "$SW")"
check "W4 with snapcraft's Python"             "1" "$(has '/snap/snapcraft/current/bin/python -I .github/scripts/lp-cleanup.py "${args[@]}"')"
check "W4 sweep, frigate, 24 h"                "1" "$(has 'args=(sweep --snap-name frigate --min-age-hours 24 --credentials "$creds" --cache-dir "$RUNNER_TEMP/lp-cache")')"
check "W4 --delete only when DELETE is true"   "1 1" "$(has 'if [ "$DELETE" = true ]; then args+=(--delete); fi') $(printf '%s\n' "$run" | grep -o -- '--delete' | wc -l | tr -d ' ')"
check "W4 DELETE is inputs.delete"             '${{ inputs.delete }}' "$(yf "$step | .env.DELETE" "$SW")"
check "W5 the secret only through env"         '${{ secrets.LAUNCHPAD_CREDENTIALS }}' "$(yf "$step | .env.LAUNCHPAD_CREDENTIALS" "$SW")"
check "W5 no secrets expression in a run"      "0" "$(yf '[.jobs[].steps[].run // "" | select(test("secrets\\."))] | length' "$SW")"
check "W6 stderr to a file, credentials removed" "1 1" "$(has '2>"$RUNNER_TEMP/lp-cleanup.err"') $(has 'rm -f "$creds"')"
check "W7 lint-test watches lp-sweep.yml"      "1" "$(yf '.on.pull_request.paths[]' "$LINT" | grep -cxF '.github/workflows/lp-sweep.yml')"
check "W8 D9: no timeout-minutes on the job"   "0" "$(yf '[.jobs[] | select(has("timeout-minutes"))] | length' "$PR")"
check "W8 D9: no timeout-minutes on a step"    "0" "$(yf '[.jobs[].steps[] | select(has("timeout-minutes"))] | length' "$PR")"
check "W9 the PR build never runs the helper"  "0" "$(yf '[.jobs[].steps[].run // "" | select(test("lp-cleanup\\.py"))] | length' "$PR")"
check "W10 the sweep job runs only from main"  "github.ref == 'refs/heads/main'" "$(yf '.jobs.sweep.if' "$SW")"
[ "$fail" -eq 0 ] && echo "All w29-workflows tests passed." || echo "Some w29-workflows tests FAILED."
exit "$fail"
