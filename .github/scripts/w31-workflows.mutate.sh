#!/usr/bin/env bash
# w31-workflows.mutate.sh - mutation check for w31-workflows.test.sh (W-31 D5). Each mutant breaks
# one rule in a copy of .github/workflows; the test must go red on that copy, and on the rule the
# mutant targets (a red elsewhere, such as a parse error, does not count). Not a *.test.sh: run by hand.
#   bash .github/scripts/w31-workflows.mutate.sh      # exit 0 iff every mutant is killed
#   ONLY='M1 ' bash .github/scripts/w31-workflows.mutate.sh   # one mutant: its id and a space
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WF="$HERE/../workflows"
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT
bad=0; ran=0
run_test() { bash "$HERE/w31-workflows.test.sh" "$1" >"$M/out" 2>&1; }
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

P=pr-build-snap.yml; R=release-on-merge.yml
PF='printf \x27%s\\n\x27 '   # printf '%s\n' as it appears in the workflow text
mutate "M1 the original defect: the secret inline in the run"  $P S1a  's/'"$PF"'"\$LAUNCHPAD_CREDENTIALS"/'"$PF"'"\${{ secrets.LAUNCHPAD_CREDENTIALS }}"/'
mutate "M2 M1 without spaces"                                  $P S1a  's/'"$PF"'"\$LAUNCHPAD_CREDENTIALS"/'"$PF"'"\${{secrets.LAUNCHPAD_CREDENTIALS}}"/'
mutate "M3 M1 in index form"                                   $P S1a  's/'"$PF"'"\$LAUNCHPAD_CREDENTIALS"/'"$PF"'"\${{ secrets[\x27LAUNCHPAD_CREDENTIALS\x27] }}"/'
mutate "M4 a secret in release-on-merge's run"                 $R S1a  's/V="\$\{\{ steps\.meta\.outputs\.version \}\}"/V="\${{ steps.meta.outputs.version }}\${{ secrets.SNAPCRAFT_STORE_CREDENTIALS }}"/'
mutate "M5 a secret in github-script's script"                 $P S1a  's/(const marker = )/const t = \x27\${{ secrets.GITHUB_TOKEN }}\x27; $1/'
mutate "M6 no umask 077 in the credentials step"               $P P1   's/\n *umask 077\n/\n/'
mutate "M7 the removal step without if: always()"              $P "P2 it runs if" 's/(- name: Remove Launchpad credentials\n) *if: \$\{\{ always\(\) \}\}\n/$1/'
L=lint-test.yml
mutate "M8 the fixtures dropped from the shellcheck targets"   $L L1   's/ tests\/hub\/fixtures\/\*\.sh//'
mutate "M9 .github/workflows/** dropped from lint-test's paths" $L L2  's/\n *- \x27\.github\/workflows\/\*\*\x27//'
if [[ "M10 " == "${ONLY:-}"* ]]; then
  ran=$((ran + 1))
  rm -rf "$M/empty"; mkdir "$M/empty"; rc=0; run_test "$M/empty" || rc=$?
  verdict "M10 an empty workflows directory" S2 "$rc"
fi
mutate "M11 the env back door: \${{ env.LAUNCHPAD_CREDENTIALS }}" $P S1b 's/'"$PF"'"\$LAUNCHPAD_CREDENTIALS"/'"$PF"'"\${{ env.LAUNCHPAD_CREDENTIALS }}"/'
mutate "M12 an alias of the secret as a run"                   $P S1a  's/(LAUNCHPAD_CREDENTIALS: )(\$\{\{ secrets\.LAUNCHPAD_CREDENTIALS \}\})/$1&lp $2/; s/(\n      - name: Resolve version \/ archs\n)/\n      - run: *lp$1/'
mutate "M13 a secret in a docker step's with.args"             $P S1a  's/(\n      - name: Resolve version \/ archs\n)/\n      - uses: docker:\/\/alpine\n        with:\n          args: \${{ secrets.LAUNCHPAD_CREDENTIALS }}$1/'
mutate "M14 M1 split across two lines"                         $P S1a  's/( *)'"$PF"'"\$LAUNCHPAD_CREDENTIALS"/$1'"$PF"'"\${{\n$1secrets.LAUNCHPAD_CREDENTIALS }}"/'
mutate "M15 the removal step deleted"                          $P "P2 exactly one" 's/\n *- name: Remove Launchpad credentials\n *if: [^\n]*\n *run: [^\n]*\n/\n/'
mutate "M16 the removal step before the build step"            $P "P2 it comes after" 's/(\n *- name: Remove Launchpad credentials\n *if: [^\n]*\n *run: [^\n]*\n)//; s/(\n      - name: Remote-build all archs)/\n      - name: Remove Launchpad credentials\n        if: \${{ always() }}\n        run: f=~\/.local\/share\/snapcraft\/launchpad-credentials; rm -f "\$f"; test ! -e "\$f"\n$1/'
mutate "M17 a chained env: B from env.LAUNCHPAD_CREDENTIALS"   $P S1b  's/(LAUNCHPAD_CREDENTIALS: \$\{\{ secrets\.LAUNCHPAD_CREDENTIALS \}\}\n)/$1          B: \${{ env.LAUNCHPAD_CREDENTIALS }}\n/; s/'"$PF"'"\$LAUNCHPAD_CREDENTIALS"/'"$PF"'"\${{ env.B }}"/'
mutate "M18 the whole env context: \${{ toJSON(env) }}"          $P S1b  's/'"$PF"'"\$LAUNCHPAD_CREDENTIALS"/'"$PF"'"\${{ toJSON(env) }}"/'
mutate "M19 the env object filter: \${{ join(env.*, ',') }}"      $P S1b  's/'"$PF"'"\$LAUNCHPAD_CREDENTIALS"/'"$PF"'"\${{ join(env.*, \x27,\x27) }}"/'
mutate "M20 M11 without spaces: \${{env.LAUNCHPAD_CREDENTIALS}}" $P S1b 's/'"$PF"'"\$LAUNCHPAD_CREDENTIALS"/'"$PF"'"\${{env.LAUNCHPAD_CREDENTIALS}}"/'
mutate "M21 a run echoing \${{ github.token }}"                 $P S1a  's/(\n      - name: Resolve version \/ archs\n)/\n      - run: echo "\${{ github.token }}"$1/'
mutate "M22 the whole github context: \${{ toJSON(github) }}" $P S1a 's/'"$PF"'"\$LAUNCHPAD_CREDENTIALS"/'"$PF"'"\${{ toJSON(github) }}"/'
[ "$ran" -gt 0 ] || { echo "no mutant selected (ONLY='${ONLY:-}')"; exit 1; }
[ "$bad" -eq 0 ] && echo "All mutants killed." || echo "Some mutants SURVIVED, hit the wrong rule, or did not apply."
exit "$bad"
