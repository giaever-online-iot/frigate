#!/usr/bin/env bash
# w35-workflows.mutate.sh - mutation check for w35-workflows.test.sh and artifact-step.test.sh's
# A6/A10 (W-35 D13(c)). Each mutant breaks one rule in a copy of .github/workflows; the tests must go
# red on that copy, on the rule the mutant targets (a red elsewhere does not count).
# Not a *.test.sh: run by hand.
#   bash .github/scripts/w35-workflows.mutate.sh          # exit 0 iff every mutant is killed
#   ONLY='M3 ' bash .github/scripts/w35-workflows.mutate.sh   # one mutant: its id and a space
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WF="$HERE/../workflows"
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT
bad=0; ran=0
run_test() { # dir -> both suites' output in $M/out; non-zero if either is red
  local rc=0
  bash "$HERE/w35-workflows.test.sh" "$1" >"$M/out" 2>&1 || rc=1
  bash "$HERE/artifact-step.test.sh" "$1/pr-build-snap.yml" >>"$M/out" 2>&1 || rc=1
  return "$rc"
}
verdict() { # name rule rc
  if [ "$3" -eq 0 ]; then echo "SURVIVED    - $1"; bad=1
  elif grep -q "^FAIL - $2" "$M/out"; then echo "killed      - $1 (FAIL - $2)"
  else echo "WRONG RULE  - $1 (wanted FAIL - $2; got: $(grep '^FAIL' "$M/out" | head -n1))"; bad=1; fi
}
mutate() { # name file rule perl-substitution
  case "$1" in "${ONLY:-}"*) ;; *) return ;; esac
  ran=$((ran + 1))
  rm -rf "$M/wf"; cp -r "$WF" "$M/wf"
  perl -0pi -e "$4" "$M/wf/$2"
  if cmp -s "$WF/$2" "$M/wf/$2"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  rc=0; run_test "$M/wf" || rc=$?
  verdict "$1" "$3" "$rc"
}
# The unmutated tree must be green, or every "kill" below means nothing.
if ! run_test "$WF"; then echo "BASELINE RED - fix the tree first:"; cat "$M/out"; exit 1; fi

N=native-build.yml
mutate "M1 the guard step dropped"                     $N "N7 the first step is the guard" 's/\n      # D5: fatal, first.*?(\n      - name: Checkout)/$1/s'
mutate "M2 the guard compares the input with itself"   $N "G2"  's/\[ "\$GITHUB_SHA" = "\$WANT_SHA" \]/[ "\$WANT_SHA" = "\$WANT_SHA" ]/'
mutate "M3 a pull_request trigger"                     $N "N1 only workflow_dispatch"  's/\non:\n/\non:\n  pull_request:\n/'
mutate "M4 a secret in the pack step"                  $N "N5 no secrets."  's/(          ARCH: \$\{\{ inputs\.arch \}\}\n        run: \|\n          set -euo pipefail\n          start=)/          TOKEN: \${{ secrets.FOO }}\n$1/'
mutate "M5 contents: write"                            $N "N4 job permissions"  's/contents: read/contents: write/'
mutate "M6 the snap kept 2 days"                       $N "A10 upload-snap keeps 1 day"  's/retention-days: 1\n/retention-days: 2\n/'
mutate "M7 a third upload in native-build"             $N "A6"  's/(\n      - name: Job summary\n)/\n      - uses: actions\/upload-artifact\@v7\n        with: {name: x, path: x}\n$1/'
mutate "M8 a new upload in another workflow"           promote-beta.yml "A6"  's/(\n    steps:\n)/$1      - uses: actions\/Upload-Artifact\@v7\n        with: {name: x, path: x}\n/'
mutate "M9 the log upload keeps the snap"              $N "A10 upload-logs keeps the collected"  's/snapcraft-logs\/\*\.log\n/snapcraft-logs\/*.snap\n/'
mutate "M10 ubuntu-latest for amd64"                   $N "N3 runs-on"  's/\|\| \x27ubuntu-26\.04\x27 \}\}/|| \x27ubuntu-latest\x27 }}/'
mutate "M11 no step limit on pack"                     $N "N13 pack timeout 270"  's/\n        timeout-minutes: 270\n/\n/'
mutate "M12 failure() instead of always() for the logs" $N "N15 upload-logs"  's/(id: upload-logs\n        if: \$\{\{ )always\(\)/$1failure()/'
mutate "M13 the egress check removed"                  $N "E2"  's/(\n          if \[ "\$\(sudo iptables -S FORWARD).*?\n          fi\n/\n          echo "LXD egress: ok"\n/s'
mutate "M14 an input inline in a run"                  $N "N6"  's/sg lxd -c "snapcraft pack --use-lxd --platform \$ARCH"/sg lxd -c "snapcraft pack --use-lxd --platform \${{ inputs.arch }}"/'
mutate "M15 checkout persists its credentials"         $N "N8 checkout"  's/persist-credentials: false/persist-credentials: true/'
mutate "M16 destructive mode"                          $N "N9 no --destructive-mode"  's/--use-lxd --platform/--use-lxd --destructive-mode --platform/'
mutate "M17 the attestation dropped"                   $N "N10"  's/\n      # D11, rev 2 S4: SLSA.*?subject-path: [^\n]*\n/\n/s'
mutate "M18 the guard accepts any arch"                $N "G7"  's/\n            \*\) echo "::error::guard: arch must be arm64 or amd64"; exit 1 ;;//'
mutate "M19 the check accepts two snaps"               $N "K2"  's/\[ "\$\{#snaps\[@\]\}" -eq 1 \] \|\|/[ "\${#snaps[@]}" -ge 1 ] ||/'
mutate "M20 the HEAD re-check dropped"                 $N "H4"  's/\n          \[ "\$head" = "\$WANT_SHA" \] \|\| [^\n]*//'
mutate "M21 the disk guard overridden"                 $N "N17 no threshold override"  's/(\n        id: diskguard\n        env:\n)/$1          FLOOR_GB: 1\n/'
mutate "M22 the concurrency cancels"                   $N "N13 concurrency"  's/cancel-in-progress: false/cancel-in-progress: true/'
mutate "M24 snapcraft from another channel"            $N "N9 snapcraft 9.x/stable"  's/snapcraft --classic --channel=9\.x\/stable/snapcraft --classic --channel=latest\/stable/g'
mutate "M25 a second job escapes the build job's rules" $N "N4 exactly one job"  's/(\njobs:\n)/$1  other:\n    runs-on: ubuntu-26.04\n    steps:\n      - run: echo hi\n/'
mutate "M26 the guard made non-fatal"                  $N "N18 no step"  's/(\n        id: guard\n)/$1        continue-on-error: true\n/'
mutate "M27 the guard skipped by if: false"            $N "N18 no step"  's/(\n        id: guard\n)/$1        if: false\n/'
mutate "M28 the HEAD re-check made non-fatal"          $N "N18 no step"  's/(\n        id: head\n)/$1        continue-on-error: true\n/'
mutate "M29 the snap check made non-fatal"             $N "N18 no step"  's/(\n        id: check\n)/$1        continue-on-error: true\n/'
mutate "M30 the whole job made non-fatal"              $N "N18 the job"  's/(\n    timeout-minutes: 300\n)/$1    continue-on-error: true\n/'
mutate "M31 upload-snap runs always()"                 $N "N18 no step"  's/(\n        id: upload-snap\n)/$1        if: \${{ always() }}\n/'
mutate "M32 the summary prints the raw sha input"      $N "J3"  's/\| source \| \$src /| source | `\$WANT_SHA` /'
mutate "M33 the summary needs a samples file"          $N "J1"  's/if \[ -s "\$RUNNER_TEMP\/disk-samples" \]; then (min_free=[^\n]*?); fi/$1/'
L=lint-test.yml
mutate "M23 lint-test no longer watches native-build"  $L "N14"  's/\n *# W-35 D13[^\n]*\n *- \x27\.github\/workflows\/native-build\.yml\x27//; s/\n *- \x27\.github\/workflows\/\*\*\x27//'
[ "$ran" -gt 0 ] || { echo "no mutant selected (ONLY='${ONLY:-}')"; exit 1; }
[ "$bad" -eq 0 ] && echo "All mutants killed." || echo "Some mutants SURVIVED, hit the wrong rule, or did not apply."
exit "$bad"
