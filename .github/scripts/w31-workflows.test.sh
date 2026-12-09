#!/usr/bin/env bash
# Static test of the W-31 workflow rules. No network: it parses the workflows with yq.
# Rules (spec docs/superpowers/specs/2026-12-09-ci-hygiene-design.md, D4):
#   S1a no string holding `${{ … secrets`, or `${{ … github.token` / github['token'] (GITHUB_TOKEN,
#       spec rev 7), or the whole github context inside one expression: toJSON(github), github.*,
#       github[<non-literal>] (it holds the token, spec rev 8) (case-insensitive, across newlines,
#       after explode(.)),
#       sits outside an allowed position: env.K, jobs.J.env.K, jobs.J.steps.N.env.K,
#       jobs.J.steps.N.with.K (K not script/args/entrypoint), jobs.J.secrets.K
#   S1b the same for `${{ … env.NAME` / env['NAME'], NAME a secret-bearing env key; the names
#       are collected to a fixed point (a value that refers to a collected name counts too)
#   S2  the directory holds workflow files, each parses, and the allowed secret uses total 6
#   P1  pr-build-snap.yml: the credentials step takes the secret through env, under umask 077
#   P2  pr-build-snap.yml: one always() step after `id: build` removes the file and checks it is gone
#   L1  lint-test.yml's shellcheck targets include tests/hub/fixtures/*.sh
#   L2  lint-test.yml's pull_request paths include .github/workflows/**
# Out of reach by design: a value a run exports through $GITHUB_ENV, and composite actions
# (.github/actions/ does not exist).
# Usage: w31-workflows.test.sh [workflows-dir]   (default: ../workflows)
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WFDIR="${1:-$HERE/../workflows}"
fail=0
check() { # desc expected actual
  if [ "$2" = "$3" ]; then printf 'ok   - %s\n' "$1"
  else printf 'FAIL - %s\n       expected: [%s]\n       actual:   [%s]\n' "$1" "$2" "$3"; fail=1; fi
}
command -v yq >/dev/null 2>&1 || { echo "FAIL - yq is not on PATH"; exit 1; }
# On stdin: a strictly confined yq (the snap) cannot open files under /tmp. Patterns go in through
# strenv(PAT), so no yq string-literal escaping applies to them (`\b` there is not a word boundary).
yp() { PAT="$1" yq "$2" - <"$3"; }

ENVPOS='(length == 2 and .[0] == "env") or (length == 4 and .[0] == "jobs" and .[2] == "env") or (length == 6 and .[0] == "jobs" and .[2] == "steps" and .[4] == "env")'
WITHPOS='(length == 6 and .[0] == "jobs" and .[2] == "steps" and .[4] == "with" and ((.[5] | downcase) as $k | ["script", "args", "entrypoint"] | any_c(. == $k) | not))'
ALLOWED="($ENVPOS) or $WITHPOS or (length == 4 and .[0] == \"jobs\" and .[2] == \"secrets\")"
SECRETS_RE="(?is)\\\$\\{\\{(.*(secrets|github\\s*(\\.\\s*token|\\[\\s*['\"]token['\"]\\s*\\])([^A-Za-z0-9_-]|\$))|(([^}]|\\}[^}])*[^A-Za-z0-9_.-])?github\\s*(\\.\\s*\\*|[^.\\[\\sA-Za-z0-9_-]|\\[\\s*[^'\"\\s]|\$))"

# hits PATTERN FILE -> one line per matching string: "true|<path>" (allowed) or "false|<path>".
# (Not `select(…) | "x" // "y"`: in yq a literal after an empty pipe still yields itself.)
hits() {
  yp "$1" "explode(.) | .. | select(tag == \"!!str\" and test(strenv(PAT))) | path | (($ALLOWED) | tostring) + \"|\" + (map(tostring) | join(\".\"))" "$2"
}
# envnames PATTERN FILE -> the env keys (at an env position) whose value matches PATTERN
envnames() {
  yp "$1" "explode(.) | .. | select(tag == \"!!str\" and test(strenv(PAT))) | path | select($ENVPOS) | .[-1]" "$2" | sort -u
}
# env_re NAMES... -> the S1b pattern for these names, each quoted as a regex literal. It also matches
# any other use of the whole env context: `env` followed by neither `.` nor a quoted literal index,
# such as toJSON(env) or env[format(…)] (spec rev 5). The caller uses it only in a file that holds
# at least one secret-bearing name. `([^}]|\}[^}])*` keeps the match inside one ${{ }} expression
# (newlines included), so a shell `env` command after an unrelated expression is not a hit. The run-up
# from `${{` to `env` may be empty, so `${{env.NAME}}` with no space is caught; when it is not empty
# it ends in a character that is not a name character, `.` or `-`, so `github.env` and
# `inputs.my-env` are not hits (spec rev 7).
env_re() {
  local alt ctx
  alt="$(printf '%s\n' "$@" | sed -e '/^$/d' -e 's/[][\\.*^$(){}+?|\/-]/\\&/g' | paste -sd'|')"
  # after `env`: `.*` (an object filter); anything but `.`, `[`, a space or a name character;
  # or `[` then no quote; or the end
  ctx="\\.\\s*\\*|[^.\\[\\sA-Za-z0-9_-]|\\[\\s*[^'\"\\s]|\$"
  printf '%s' "(?is)\\\$\\{\\{(([^}]|\\}[^}])*[^A-Za-z0-9_.-])?env\\s*(\\.\\s*($alt)([^A-Za-z0-9_-]|\$)|\\[\\s*['\"]($alt)['\"]\\s*\\]|$ctx)"
}

shopt -s nullglob
files=("$WFDIR"/*.yml "$WFDIR"/*.yaml)
s1a=""; s1b=""; allowed=0; unparsed=""; yqerr=""
for f in "${files[@]}"; do
  b="$(basename "$f")"
  if ! yq 'true' - <"$f" >/dev/null 2>&1; then unparsed+="$b "; continue; fi
  # Every yq call is checked: an error must never read as "no match".
  out="$(hits "$SECRETS_RE" "$f")" || { yqerr+="$b:hits "; continue; }
  while IFS='|' read -r kind p; do
    [ -n "$kind" ] || continue
    if [ "$kind" = true ]; then allowed=$((allowed + 1)); else s1a+="$b:$p "; fi
  done <<<"$out"
  # S1b: secret-bearing env names, to a fixed point
  names="$(envnames "$SECRETS_RE" "$f")" || { yqerr+="$b:envnames "; continue; }
  while [ -n "$names" ]; do
    # shellcheck disable=SC2086  # one name per word, by design
    step="$(envnames "$(env_re $names)" "$f")" || { yqerr+="$b:fixpoint "; break; }
    more="$(printf '%s\n' "$names" "$step" | sed '/^$/d' | sort -u)"
    [ "$more" = "$names" ] && break
    names="$more"
  done
  if [ -n "$names" ]; then
    # shellcheck disable=SC2086
    out="$(hits "$(env_re $names)" "$f")" || { yqerr+="$b:s1b "; continue; }
    while IFS='|' read -r kind p; do
      [ "$kind" = false ] && s1b+="$b:$p "
    done <<<"$out"
  fi
done
check "S0 every yq query ran" "" "${yqerr% }"
check "S1a no secrets expression outside env, with (not script/args/entrypoint), jobs.secrets" "" "${s1a% }"
check "S1b no secret-bearing env reference outside those positions" "" "${s1b% }"
check "S2 workflow files present" "yes" "$([ "${#files[@]}" -gt 0 ] && echo yes || echo no)"
check "S2 every workflow file parses" "" "${unparsed% }"
check "S2 allowed secret uses" "6" "$allowed"

PR="$WFDIR/pr-build-snap.yml"
[ -f "$PR" ] || { echo "FAIL - no workflow file at $PR"; exit 1; }
yf() { yq "$1" - <"$2"; }
# shellcheck disable=SC2088  # the path as the workflow text spells it, compared, never expanded
CREDS='~/.local/share/snapcraft/launchpad-credentials'
cfg='.jobs."build-and-release".steps[] | select(.name == "Configure Launchpad credentials")'
cfg_run="$(yf "$cfg | .run" "$PR")"
lineno() { printf '%s\n' "$cfg_run" | grep -nxF -- "$1" | head -n1 | cut -d: -f1; }
umask_ln="$(lineno 'umask 077')"
printf_ln="$(lineno "printf '%s\\n' \"\$LAUNCHPAD_CREDENTIALS\" > $CREDS")"
check "P1 the credentials step takes the secret through env" '${{ secrets.LAUNCHPAD_CREDENTIALS }}' "$(yf "$cfg | .env.LAUNCHPAD_CREDENTIALS" "$PR")"
check "P1 umask 077 comes before the printf from \$LAUNCHPAD_CREDENTIALS" "yes" \
  "$([ -n "$umask_ln" ] && [ -n "$printf_ln" ] && [ "$umask_ln" -lt "$printf_ln" ] && echo yes || echo no)"
RM="f=$CREDS; rm -f \"\$f\"; test ! -e \"\$f\""
steps='.jobs."build-and-release".steps'
rm_idx="$(F="$RM" yq "$steps | to_entries | map(select((.value.run // \"\") == strenv(F))) | map(.key) | join(\",\")" - <"$PR")"
build_idx="$(yf "$steps | to_entries | map(select(.value.id == \"build\")) | map(.key) | join(\",\")" "$PR")"
check "P2 exactly one step removes the file and checks it is gone" "1" \
  "$(yf "[${steps}[] | select((.run // \"\") | (test(\"launchpad-credentials\") and test(\"rm -f\")))] | length" "$PR")"
check "P2 that step's run is exactly the removal" "yes" "$([[ "$rm_idx" =~ ^[0-9]+$ ]] && echo yes || echo no)"
check "P2 it runs if: \${{ always() }}" '${{ always() }}' "$([[ "$rm_idx" =~ ^[0-9]+$ ]] && yf "${steps}[$rm_idx].if" "$PR")"
check "P2 it comes after the step with id: build" "yes" \
  "$([[ "$rm_idx" =~ ^[0-9]+$ ]] && [[ "$build_idx" =~ ^[0-9]+$ ]] && [ "$rm_idx" -gt "$build_idx" ] && echo yes || echo no)"

LINT="$WFDIR/lint-test.yml"
[ -f "$LINT" ] || { echo "FAIL - no workflow file at $LINT"; exit 1; }
targets="$(yp '(?m)^ *targets=\(' '.jobs[].steps[] | select((.run // "") | test(strenv(PAT))) | .run' "$LINT" | sed -n 's/^ *targets=(\(.*\)) *$/\1/p')"
check "L1 the shellcheck targets include tests/hub/fixtures/*.sh" "1" "$(printf '%s\n' "$targets" | tr ' ' '\n' | grep -cxF 'tests/hub/fixtures/*.sh')"
check "L2 lint-test runs on any workflow change" "1" "$(yf '.on.pull_request.paths[]' "$LINT" | grep -cxF '.github/workflows/**')"

[ "$fail" -eq 0 ] && echo "All w31-workflows tests passed." || echo "Some w31-workflows tests FAILED."
exit "$fail"
