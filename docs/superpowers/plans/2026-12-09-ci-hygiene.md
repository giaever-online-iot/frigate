# W-31 CI hygiene Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Launchpad secret reaches its file through a step `env:` variable, never as script text. A static test plus 22 mutants keeps any secret out of script text in every workflow. CI shellchecks `tests/hub/fixtures/*.sh`.

**Architecture:** There is one bash+yq static test, `.github/scripts/w31-workflows.test.sh`, in the shape of `w29-workflows.test.sh`. It is picked up by lint-test's existing `.github/scripts/*.test.sh` loop. Next to it is a hand-run mutation script in the shape of `lp-cleanup.mutate.sh`. Two workflow edits (`pr-build-snap.yml`, `lint-test.yml`) make the test green. Each task adds its rules, its workflow change and its mutants together.

**Tech Stack:** bash, mikefarah yq v4 (laptop v4.49.2; the CI runner's preinstalled yq already runs `w29-workflows.test.sh`), perl (mutants), shellcheck (laptop 0.9.0, CI 0.11).

**Spec:** `docs/superpowers/specs/2026-12-09-ci-hygiene-design.md` rev 8 (`951dc6f`). The maintainer approved rev 4 (`172b19f`); rev 5 records the controller's ruling on the plan review's SF1 (W-31 A3), which widens S1b and adds M18; rev 6 takes A4 R1 (`env.*`, M19); rev 7 records the controller's ruling on W-31 Q2 after the final branch review (S1b's no-space `${{env.NAME}}`, `github.token` in S1a, M20–M21; see the Fix wave section after Task 4); rev 8 records the controller's ruling on W-31 A5 (the whole `github` context in S1a, `with.github-token` counts toward S2, M22). Read D1–D10 and §5 before starting.

## Global Constraints

- Build in its own worktree. From the main checkout: `git fetch -q origin && git worktree add -b feat/w31-ci-hygiene .worktrees/w31-build origin/main`. Work only in `.worktrees/w31-build`. The spec and plan stay on `spec/w31-ci-hygiene`. Bring them in with `git checkout spec/w31-ci-hygiene -- docs/superpowers/specs/2026-12-09-ci-hygiene-design.md docs/superpowers/plans/2026-12-09-ci-hygiene.md` as the first commit (Task 1 Step 0).
- Run heavy suites (the whole `.github/scripts/*.test.sh` loop, the mutation script) under `flock -w 3600 /tmp/claude-1000/chim-suites.lock`.
- The repo is public. No secret values, account names, addresses or tokens in any file, commit message, test fixture or report. The tests read workflow *text* only. Nothing here reads a secret.
- `.github/scripts/*.sh` is shellchecked with **no** `-e` exclusions (`shellcheck --severity=warning -x .github/scripts/*.sh`). A line-level `# shellcheck disable=SCxxxx  # reason` is allowed, as the existing scripts do.
- Every yq call reads the file on stdin (`yq '…' - <file`): a strictly confined yq cannot open `/tmp`. Regex patterns go in through `strenv(PAT)`, never as yq string literals: `\b` inside a yq string literal is not a word boundary.
- Two yq v4.49.2 traps were found in the dry run. Do not reintroduce them. (1) `(select(false) | "x") // "y"` yields `"x"`, because a literal after an empty pipe still yields itself; classify with `(COND) | tostring` instead. (2) yq has no `if … then … else`, and its lowercase function is `downcase`, not `ascii_downcase`.
- Pushing the branch and opening the PR need the controller's go (via the item). Do not merge. Do not touch `main`. The PR build mints Store revisions on `latest/edge/PR<N>` like every PR build; that is expected.
- Follow-ups F-a and F-b (spec §6) are recorded on the item with `wishlist_report followUp` once the stage is build. Each is under 500 characters; the texts are in the W-31 report of 13:26Z.

## Review Focus

1. **A yq error read as "no match".** If yq fails (bad expression, unparsable file), the rule must go red, never pass. The test's `S0 every yq query ran` and `S2 every workflow file parses` pin this. Task 1 Step 2 shows a failing case.
2. **A mutant killed by the wrong rule.** A parse error or an unrelated red must not count as a kill. `verdict` greps for the mutant's own `FAIL - <rule>` line and prints `WRONG RULE` otherwise. Task 4 Step 3 (meta) shows that M12–M14 and M17–M22 each fail to kill by their rule when the feature they guard is removed from the test.
3. **Glob expansion inside the test.** `tests/hub/fixtures/*.sh` read from lint-test's text must be compared as text, never word-split unquoted (the cwd would expand it). L1 uses `tr ' ' '\n'` on a quoted value.
4. **Fixture findings that only shellcheck 0.11 reports.** The laptop has 0.9. CI on the PR is binding (D9). Task 5 owns the fix-at-source loop (D8).
5. **The whole `env` context in S1b (spec rev 5).** `toJSON(env)`, `env[format(…)]` and `env.*` (rev 6) are caught, but a shell `env` command after an unrelated `${{ … }}` is not, because the S1b span stays inside one expression (`([^}]|\}[^}])*`). The dry run probed both, plus `env.TX`, `env.OTHER`, `env['OTHER']`, `with.path: ${{ env.SNAP_NAME }}`, `github.event_name` and `inputs.environment`, which all pass. M18 and M19 pin the first.
6. **Names with `-` or `.` in S1b.** They are quoted as regex literals, and the boundary after a name is `([^A-Za-z0-9_-]|$)`. The spec's prototype covered `VARIABLE-NAME`, `env.BX` and `env.VARIABLE` (spec D4 note). In this plan, M17 covers the chain.

## Acceptance map (spec §5)

| Step | Proven in |
|---|---|
| S1 (test green on the branch; on a main export the red set is exactly S1a S2 P1 P2 L1 L2) | Task 4 Steps 1–2 |
| S2 (mutation script: M1–M22 killed, exit 0) | Task 4 Step 3 |
| S3 (existing suites and no-exclusion shellcheck green) | Task 4 Step 4 |
| S4 (PR Build Snap: env-form credentials, snaps ≥ 1, removal green) | Task 5 Steps 3–4 |
| S5 (Lint & test green on ubuntu-26.04 with shellcheck 0.11, fixtures in the targets, w31 ok lines) | Task 5 Step 2 |

## Dry run (done while writing this plan)

Every block below was run on a `git archive origin/main .github tests` copy in the scratchpad (origin/main `05323ac`; `.github` and `tests/hub/fixtures` are unchanged since `c4abe30`), with yq v4.49.2 and shellcheck 0.9.0:
- On main, the test is red on exactly S1a (`pr-build-snap.yml:jobs.build-and-release.steps.2.run`), S2 (5 allowed uses), P1, P2, L1 and L2, rc 1.
- After Tasks 1–3, it is green. `artifact-step`, `w29-workflows` and every other `.github/scripts/*.test.sh` passed, under the lock. `shellcheck --severity=warning -x .github/scripts/*.sh` is clean, and so is the first invocation with the fixtures added.
- The mutation script killed M1–M19, each by its own rule. *(A3 round)* An `ONLY` that selects nothing exits 1 with `no mutant selected`. The meta-mutants (Task 4 Step 3) behaved as stated.
- The removal line's `~` expands in the assignment (checked with `echo` under a scratch `HOME`). `umask 077` gives 700 directories and a 600 file with a trailing newline.
- *(A3 round)* With the widened S1b (spec rev 5): main is still red on exactly `L1 L2 P1 P2 S1a S2`. Main with only D1 applied is red on only `L1 L2 P2`: S0–S2 and P1 are green. The finished branch is green with 14 `ok` lines. Probes flagged `toJSON(env)`, `toJSON( env )`, `${{ env }}`, `env[format(…)]`, a multi-line `format(…, env.T)` and `env['T']`. They passed `env.TX`, `env.OTHER`, `env['OTHER']`, `with.path: ${{ env.SNAP_NAME }}*.snap`, `github.event_name`, `inputs.environment`, and a shell `env | sort` after an unrelated `${{ … }}`. M1–M18 are all killed. The amended plan was replayed again from its own blocks, with the same files and outputs.
- *(A4 round)* `ctx` gains `\.\s*\*` as its first alternative, exactly as A4 prototyped, and M19 is added. Probes flag `join(env.*, ',')` and `toJSON(env . *)`. Everything on the A3/A4 still-pass list still passes (`env.TX`, `env.OTHER`, `env['OTHER']`, `with.path: ${{ env.SNAP_NAME }}*.snap`, `github.event_name`, `inputs.environment`, and the shell `env | sort`). Main is red on `L1 L2 P1 P2 S1a S2`, D1-only main on `L1 L2 P2`, and the branch is green with 14 ok. M1–M19 are all killed, and the M19 meta check gives WRONG RULE without the new alternative.
- **Not run:** shellcheck 0.11 (not on the laptop; CI decides, Task 5). The removal line's `rm -f` itself was not run locally, because a safety check refuses `rm` inside `bash -c` (S4 shows the step green in CI). The PR build (S4) and the PR lint run (S5) need the push.

---

### Task 1: S1a/S1b/S2 rules, and the Launchpad secret through env (D1, D3, D4, D5 part)

**Files:**
- Create: `.github/scripts/w31-workflows.test.sh`
- Create: `.github/scripts/w31-workflows.mutate.sh`
- Modify: `.github/workflows/pr-build-snap.yml:44-51` (step "Configure Launchpad credentials")

**Interfaces:**
- Produces: `w31-workflows.test.sh [workflows-dir]`, exit 0 iff green. Each check prints `ok   - <rule> …` or `FAIL - <rule> …`. Rule ids are the first word: `S0 S1a S1b S2`, then `P1 P2` (Task 2) and `L1 L2` (Task 3). The final line is `All w31-workflows tests passed.` or `Some w31-workflows tests FAILED.`. Helpers `check`, `yp`, `hits`, `envnames` and `env_re` are file-local. Tasks 2 and 3 insert their blocks **before** the final `[ "$fail" -eq 0 ] …` line.
- Produces: `w31-workflows.mutate.sh`, exit 0 iff every mutant is killed by its own rule. It runs `mutate "<Mn description>" <file> "<rule prefix>" '<perl -0 substitution>'`. Tasks 2 and 3 add `mutate` lines, kept in numeric order. `ONLY='M1 '` (the id and a space) runs one mutant. A selector that matches no mutant exits 1 with `no mutant selected (ONLY='…')`.

- [ ] **Step 0: Bring in the spec and plan**

```bash
cd .worktrees/w31-build
git checkout spec/w31-ci-hygiene -- docs/superpowers/specs/2026-12-09-ci-hygiene-design.md docs/superpowers/plans/2026-12-09-ci-hygiene.md
git commit -m "docs: W-31 spec (rev 6) and plan"
```

- [ ] **Step 1: Write the failing test** — `.github/scripts/w31-workflows.test.sh`, exactly:

```bash
#!/usr/bin/env bash
# Static test of the W-31 workflow rules. No network: it parses the workflows with yq.
# Rules (spec docs/superpowers/specs/2026-12-09-ci-hygiene-design.md, D4):
#   S1a no string holding `${{ … secrets` (case-insensitive, across newlines, after explode(.))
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
SECRETS_RE='(?is)\$\{\{.*secrets'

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
# (newlines included), so a shell `env` command after an unrelated expression is not a hit.
env_re() {
  local alt ctx
  alt="$(printf '%s\n' "$@" | sed -e '/^$/d' -e 's/[][\\.*^$(){}+?|\/-]/\\&/g' | paste -sd'|')"
  # after `env`: `.*` (an object filter); anything but `.`, `[`, a space or a name character;
  # or `[` then no quote; or the end
  ctx="\\.\\s*\\*|[^.\\[\\sA-Za-z0-9_-]|\\[\\s*[^'\"\\s]|\$"
  printf '%s' "(?is)\\\$\\{\\{([^}]|\\}[^}])*[^A-Za-z0-9_.]env\\s*(\\.\\s*($alt)([^A-Za-z0-9_-]|\$)|\\[\\s*['\"]($alt)['\"]\\s*\\]|$ctx)"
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

[ "$fail" -eq 0 ] && echo "All w31-workflows tests passed." || echo "Some w31-workflows tests FAILED."
exit "$fail"
```

- [ ] **Step 2: Run it and see it fail for the right reason**

Run: `chmod +x .github/scripts/w31-workflows.test.sh && bash .github/scripts/w31-workflows.test.sh; echo rc=$?`
Expected: `ok   - S0 every yq query ran`, then `FAIL - S1a …` with `actual:   [pr-build-snap.yml:jobs.build-and-release.steps.2.run]`, `ok   - S1b …`, `FAIL - S2 allowed secret uses` with `expected: [6]` and `actual: [5]`, and `rc=1`.
Then show that a yq error is red, not silent: `sed 's/downcase/ascii_downcase/' .github/scripts/w31-workflows.test.sh > /tmp/claude-1000/w31-broken.sh && bash /tmp/claude-1000/w31-broken.sh .github/workflows | grep '^FAIL - S0'; rm -f /tmp/claude-1000/w31-broken.sh`
Expected: `FAIL - S0 every yq query ran`.

- [ ] **Step 3: Minimal change: D1 in `pr-build-snap.yml`**

The step "Configure Launchpad credentials" becomes the following. Keep the three-line newline comment as it is; add only the two comment lines on top, `env:`, `umask 077`, and the new `printf` argument.

```yaml
      # W-31 D1: the secret reaches the file through env, never as script text (GitHub substitutes
      # ${{ }} into the generated script before the shell runs it), and the file is owner-only.
      - name: Configure Launchpad credentials
        env:
          LAUNCHPAD_CREDENTIALS: ${{ secrets.LAUNCHPAD_CREDENTIALS }}
        run: |
          set -euo pipefail
          umask 077
          mkdir -p ~/.local/share/snapcraft
          # Trailing newline matters: the pre-#191 working version used `echo` (which
          # appends one); `printf '%s'` dropped it and Launchpad auth/push then failed.
          # `%s\n` keeps printf's literal-safety AND restores the newline.
          printf '%s\n' "$LAUNCHPAD_CREDENTIALS" > ~/.local/share/snapcraft/launchpad-credentials
```

- [ ] **Step 4: Run it and see it pass**

Run: `bash .github/scripts/w31-workflows.test.sh; echo rc=$?`
Expected: six `ok` lines (S0, S1a, S1b, S2 ×3), `All w31-workflows tests passed.`, `rc=0`.
Run: `bash .github/scripts/artifact-step.test.sh | tail -1; bash .github/scripts/w29-workflows.test.sh | tail -1`
Expected: `All artifact-step tests passed.` and `All w29-workflows tests passed.`

- [ ] **Step 5: Write the mutation script** — `.github/scripts/w31-workflows.mutate.sh`, exactly. Task 2 adds M6, M7, M15 and M16; Task 3 adds M8 and M9.

```bash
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
if [[ "M10 " == "${ONLY:-}"* ]]; then
  ran=$((ran + 1))
  rm -rf "$M/empty"; mkdir "$M/empty"; rc=0; run_test "$M/empty" || rc=$?
  verdict "M10 an empty workflows directory" S2 "$rc"
fi
mutate "M11 the env back door: \${{ env.LAUNCHPAD_CREDENTIALS }}" $P S1b 's/'"$PF"'"\$LAUNCHPAD_CREDENTIALS"/'"$PF"'"\${{ env.LAUNCHPAD_CREDENTIALS }}"/'
mutate "M12 an alias of the secret as a run"                   $P S1a  's/(LAUNCHPAD_CREDENTIALS: )(\$\{\{ secrets\.LAUNCHPAD_CREDENTIALS \}\})/$1&lp $2/; s/(\n      - name: Resolve version \/ archs\n)/\n      - run: *lp$1/'
mutate "M13 a secret in a docker step's with.args"             $P S1a  's/(\n      - name: Resolve version \/ archs\n)/\n      - uses: docker:\/\/alpine\n        with:\n          args: \${{ secrets.LAUNCHPAD_CREDENTIALS }}$1/'
mutate "M14 M1 split across two lines"                         $P S1a  's/( *)'"$PF"'"\$LAUNCHPAD_CREDENTIALS"/$1'"$PF"'"\${{\n$1secrets.LAUNCHPAD_CREDENTIALS }}"/'
mutate "M17 a chained env: B from env.LAUNCHPAD_CREDENTIALS"   $P S1b  's/(LAUNCHPAD_CREDENTIALS: \$\{\{ secrets\.LAUNCHPAD_CREDENTIALS \}\}\n)/$1          B: \${{ env.LAUNCHPAD_CREDENTIALS }}\n/; s/'"$PF"'"\$LAUNCHPAD_CREDENTIALS"/'"$PF"'"\${{ env.B }}"/'
mutate "M18 the whole env context: \${{ toJSON(env) }}"          $P S1b  's/'"$PF"'"\$LAUNCHPAD_CREDENTIALS"/'"$PF"'"\${{ toJSON(env) }}"/'
mutate "M19 the env object filter: \${{ join(env.*, ',') }}"      $P S1b  's/'"$PF"'"\$LAUNCHPAD_CREDENTIALS"/'"$PF"'"\${{ join(env.*, \x27,\x27) }}"/'
[ "$ran" -gt 0 ] || { echo "no mutant selected (ONLY='${ONLY:-}')"; exit 1; }
[ "$bad" -eq 0 ] && echo "All mutants killed." || echo "Some mutants SURVIVED, hit the wrong rule, or did not apply."
exit "$bad"
```

- [ ] **Step 6: Run it: every mutant so far is killed by its own rule**

Run: `chmod +x .github/scripts/w31-workflows.mutate.sh && flock -w 3600 /tmp/claude-1000/chim-suites.lock bash .github/scripts/w31-workflows.mutate.sh; echo rc=$?`
Expected: `killed      - M1 … (FAIL - S1a)`, and the same for M2–M5, M12, M13 and M14 (S1a), M10 (S2), and M11, M17, M18 and M19 (S1b). Then `All mutants killed.`, `rc=0`. Any `SURVIVED`, `WRONG RULE` or `NOT APPLIED` is a failure.

- [ ] **Step 7: Shellcheck, then commit**

Run: `shellcheck --severity=warning -x .github/scripts/w31-workflows.test.sh .github/scripts/w31-workflows.mutate.sh; echo sc=$?`
Expected: no output, `sc=0`.

```bash
git add .github/scripts/w31-workflows.test.sh .github/scripts/w31-workflows.mutate.sh .github/workflows/pr-build-snap.yml
git commit -m "fix: W-31 D1 — Launchpad secret through step env under umask 077, never script text; secret-position static test (S1a/S1b/S2) and mutants"
```

### Task 2: P1/P2, and the removal step (D2)

**Files:**
- Modify: `.github/scripts/w31-workflows.test.sh` (insert the P block before the final `[ "$fail" -eq 0 ] …` line)
- Modify: `.github/scripts/w31-workflows.mutate.sh` (M6, M7, M15, M16, in numeric order)
- Modify: `.github/workflows/pr-build-snap.yml` (new step right after "Remote-build all archs")

**Interfaces:**
- Consumes: `check` from Task 1. The step name "Configure Launchpad credentials" and the job id `build-and-release` from Task 1 Step 3.
- Produces: the step "Remove Launchpad credentials", whose run is exactly `f=~/.local/share/snapcraft/launchpad-credentials; rm -f "$f"; test ! -e "$f"` with `if: ${{ always() }}`, at an index greater than that of `id: build`.

- [ ] **Step 1: Write the failing rules** — insert into the test:

```bash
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
```

- [ ] **Step 2: Run it and see P2 fail**

Run: `bash .github/scripts/w31-workflows.test.sh | grep -v '^ok'; echo rc=${PIPESTATUS[0]}`
Expected: `FAIL - P2 exactly one step …` (`actual: [0]`), `FAIL - P2 that step's run is exactly the removal`, `FAIL - P2 it runs if: ${{ always() }}`, `FAIL - P2 it comes after the step with id: build`, `rc=1`. Both P1 lines are `ok` (Task 1 already made them true).

- [ ] **Step 3: Minimal change: the removal step**, inserted right after the line `run: .github/scripts/remote-build.sh "${{ steps.meta.outputs.archs }}"`, before the "remote-build writes its detailed error" comment:

```yaml

      # W-31 D2: no later step needs the Launchpad credential (the upload uses the Store's), so the
      # file lives only for the build. always(), not !cancelled(): the removal must also run when the
      # run is cancelled, and rm/test cannot hang. `test ! -e` makes the step green only if it is gone.
      - name: Remove Launchpad credentials
        if: ${{ always() }}
        run: f=~/.local/share/snapcraft/launchpad-credentials; rm -f "$f"; test ! -e "$f"
```

- [ ] **Step 4: Run it and see it pass**

Run: `bash .github/scripts/w31-workflows.test.sh | tail -6; echo rc=${PIPESTATUS[0]}`
Expected: four `ok   - P2 …` lines, `All w31-workflows tests passed.`, `rc=0`. Then `bash .github/scripts/artifact-step.test.sh | tail -1` gives `All artifact-step tests passed.` A1 compares the release, artifact and sticky indexes only.

- [ ] **Step 5: Add the mutants** — into the mutation script, in numeric order (M6 and M7 after M5; M15 and M16 after M14):

```bash
mutate "M6 no umask 077 in the credentials step"               $P P1   's/\n *umask 077\n/\n/'
mutate "M7 the removal step without if: always()"              $P "P2 it runs if" 's/(- name: Remove Launchpad credentials\n) *if: \$\{\{ always\(\) \}\}\n/$1/'
mutate "M15 the removal step deleted"                          $P "P2 exactly one" 's/\n *- name: Remove Launchpad credentials\n *if: [^\n]*\n *run: [^\n]*\n/\n/'
mutate "M16 the removal step before the build step"            $P "P2 it comes after" 's/(\n *- name: Remove Launchpad credentials\n *if: [^\n]*\n *run: [^\n]*\n)//; s/(\n      - name: Remote-build all archs)/\n      - name: Remove Launchpad credentials\n        if: \${{ always() }}\n        run: f=~\/.local\/share\/snapcraft\/launchpad-credentials; rm -f "\$f"; test ! -e "\$f"\n$1/'
```

- [ ] **Step 6: Run the mutation script**

Run: `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash .github/scripts/w31-workflows.mutate.sh; echo rc=$?`
Expected: also `killed      - M6 … (FAIL - P1)`, `M7 … (FAIL - P2 it runs if)`, `M15 … (FAIL - P2 exactly one)`, `M16 … (FAIL - P2 it comes after)`. Then `All mutants killed.`, `rc=0`.

- [ ] **Step 7: Shellcheck and commit**

Run: `shellcheck --severity=warning -x .github/scripts/w31-workflows.test.sh .github/scripts/w31-workflows.mutate.sh; echo sc=$?` → `sc=0`.

```bash
git add .github/scripts/w31-workflows.test.sh .github/scripts/w31-workflows.mutate.sh .github/workflows/pr-build-snap.yml
git commit -m "fix: W-31 D2 — remove the Launchpad credentials file right after the build (always, self-checking); P1/P2 rules and mutants"
```

### Task 3: L1/L2, and lint-test runs shellcheck on the hub fixtures (D6, D7, D8)

**Files:**
- Modify: `.github/scripts/w31-workflows.test.sh` (insert the L block before the final line)
- Modify: `.github/scripts/w31-workflows.mutate.sh` (the `L=lint-test.yml` line, then M8 and M9, after M7)
- Modify: `.github/workflows/lint-test.yml` (paths, the install step, the first shellcheck step)

**Interfaces:**
- Consumes: `check` and `yf` (`yf` is defined in Task 2's block).
- Produces: in lint-test's log, the line `shellcheck targets: …` (spec D6) and shellcheck's `--version` banner. Task 5 reads both.

- [ ] **Step 1: Write the failing rules** — insert into the test:

```bash
LINT="$WFDIR/lint-test.yml"
[ -f "$LINT" ] || { echo "FAIL - no workflow file at $LINT"; exit 1; }
targets="$(yp '(?m)^ *targets=\(' '.jobs[].steps[] | select((.run // "") | test(strenv(PAT))) | .run' "$LINT" | sed -n 's/^ *targets=(\(.*\)) *$/\1/p')"
check "L1 the shellcheck targets include tests/hub/fixtures/*.sh" "1" "$(printf '%s\n' "$targets" | tr ' ' '\n' | grep -cxF 'tests/hub/fixtures/*.sh')"
check "L2 lint-test runs on any workflow change" "1" "$(yf '.on.pull_request.paths[]' "$LINT" | grep -cxF '.github/workflows/**')"
```

- [ ] **Step 2: Run it and see L1 and L2 fail**

Run: `bash .github/scripts/w31-workflows.test.sh | grep -v '^ok'; echo rc=${PIPESTATUS[0]}`
Expected: `FAIL - L1 …` (`actual: [0]`), `FAIL - L2 …` (`actual: [0]`), `rc=1`.

- [ ] **Step 3: Minimal change in `lint-test.yml`**, three edits:

```yaml
      # (in on.pull_request.paths, after the '.github/workflows/lp-sweep.yml' entry)
      # W-31 D7: w31-workflows.test.sh checks every workflow for secrets in script text, so any
      # workflow change runs it. The two entries above stay: A8 and W7 match them literally.
      - '.github/workflows/**'
```

```yaml
      - name: Install shellcheck
        run: sudo apt-get update && sudo apt-get install -y shellcheck && shellcheck --version
```

```bash
          # (replacing the targets=( … ) line of the first shellcheck step)
          # W-31 D6: the hub fixture scripts too (tests/hub/*.sh does not reach them).
          targets=(spike/bin/* snap/hooks/* tests/*.sh tests/hub/*.sh tests/hub/fixtures/*.sh tests/ezviz/*.sh)
          printf 'shellcheck targets: %s\n' "${targets[*]}"
```

- [ ] **Step 4: Run it and see it pass; lint the fixtures as CI will**

Run: `bash .github/scripts/w31-workflows.test.sh | tail -3; echo rc=${PIPESTATUS[0]}`
Expected: `ok   - L1 …`, `ok   - L2 …`, `All w31-workflows tests passed.`, `rc=0`.
Run: `bash .github/scripts/w29-workflows.test.sh | tail -1; bash .github/scripts/artifact-step.test.sh | tail -1` → both `All … tests passed.` (W7 and A8 still find their literal entries).
Run, from the worktree root, as CI's step does: `bash -c 'set -euo pipefail; shopt -s nullglob; targets=(spike/bin/* snap/hooks/* tests/*.sh tests/hub/*.sh tests/hub/fixtures/*.sh tests/ezviz/*.sh); shellcheck --severity=warning -x -e SC2148,SC2034,SC2164 "${targets[@]}"'; echo sc=$?`
Expected: `sc=0` with shellcheck 0.9.0. This is a laptop pre-check only; 0.11 is decided in Task 5 (D9).

- [ ] **Step 5: Add the mutants** after M7. `L` is defined here, not in Task 1, because shellcheck flags an unused variable (SC2034):

```bash
L=lint-test.yml
mutate "M8 the fixtures dropped from the shellcheck targets"   $L L1   's/ tests\/hub\/fixtures\/\*\.sh//'
mutate "M9 .github/workflows/** dropped from lint-test's paths" $L L2  's/\n *- \x27\.github\/workflows\/\*\*\x27//'
```

- [ ] **Step 6: Run the mutation script**

Run: `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash .github/scripts/w31-workflows.mutate.sh; echo rc=$?`
Expected: 19 `killed` lines, M8 `(FAIL - L1)` and M9 `(FAIL - L2)` among them, `All mutants killed.`, `rc=0`.

- [ ] **Step 7: Shellcheck and commit**

Run: `shellcheck --severity=warning -x .github/scripts/*.sh; echo sc=$?` → `sc=0`.

```bash
git add .github/scripts/w31-workflows.test.sh .github/scripts/w31-workflows.mutate.sh .github/workflows/lint-test.yml
git commit -m "ci: W-31 D6/D7 — shellcheck the hub fixtures, print version and targets, lint-test on any workflow change; L1/L2 rules and mutants"
```

### Task 4: Whole-branch verification (acceptance S1, S2, S3)

**Files:** none changed. This task only produces evidence, and every command's output goes in the report.

- [ ] **Step 1: S1, the branch is green.** `bash .github/scripts/w31-workflows.test.sh; echo rc=$?` → 14 `ok` lines (S0, S1a, S1b, S2 ×3, P1 ×2, P2 ×4, L1, L2), `All w31-workflows tests passed.`, `rc=0`.

- [ ] **Step 2: S1, main's red set is exact.**

```bash
d=$(mktemp -d) && git archive origin/main .github/workflows | tar -x -C "$d" && \
bash .github/scripts/w31-workflows.test.sh "$d/.github/workflows" | awk '/^FAIL - /{print $3}' | sort -u | paste -sd' '; echo "rc=${PIPESTATUS[0]}"; rm -rf "$d"
```
Expected: `L1 L2 P1 P2 S1a S2` and `rc=1`. (In the dry run it was the same set: S1a on `pr-build-snap.yml:jobs.build-and-release.steps.2.run`, and S2 with 5 uses.)

- [ ] **Step 3: S2, the mutants, and a meta check that the hard ones bite for the right reason.**

Run: `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash .github/scripts/w31-workflows.mutate.sh; echo rc=$?` → M1–M22 `killed`, `All mutants killed.`, `rc=0`. Also `ONLY='M10 ' bash .github/scripts/w31-workflows.mutate.sh` → only M10 `killed`, rc 0; `ONLY='M99 ' …` → `no mutant selected (ONLY='M99 ')`, rc 1.
Meta: weaken a scratch copy of the test and show that the guarded mutant stops being killed by its rule:

```bash
meta() { # label sed-expr mutant
  s=$(mktemp -d); cp -r .github "$s/"; sed -i "$2" "$s/.github/scripts/w31-workflows.test.sh"
  printf '%s: ' "$1"; ONLY="$3 " bash "$s/.github/scripts/w31-workflows.mutate.sh" | head -n1; rm -rf "$s"; }
meta "no explode"        's/explode(\.) | \.\. |/.. |/g'                                  M12
meta "no (?s)"           's/(?is)/(?i)/g'                                                M14
meta "no fixed point"    's/^  while \[ -n "\$names" \]; do$/  while false; do/'          M17
meta "with.args allowed" 's/\["script", "args", "entrypoint"\]/["script"]/'               M13
meta "no whole-env alternative" 's/|\$ctx)"$/)"/'                                         M18
meta "no env.* alternative"     's/ctx="\\\\\.\\\\s\*\\\\\*|/ctx="/'                              M19
meta "no-space span reverted"   's#((\[^}\]|\\\\}\[^}\])\*\[^A-Za-z0-9_\.-\])?env#([^}]|\\\\}[^}])*[^A-Za-z0-9_.]env#'  M20
meta "no github.token alternative" 's/\.\*(secrets|github.*\\\$))|((\[^}\]/.*secrets|(([^}]/'                M21
meta "no whole-github alternative" '/^SECRETS_RE=/{s/\\\\{\\\\{(\.\*(secrets/\\\\{\\\\{.*(secrets/;s/|((\[^}\]|.*"$/"/}'  M22
```
Expected (dry-run output): `no explode: SURVIVED    - M12 …`; `no (?s): WRONG RULE  - M14 … (wanted FAIL - S1a; got: FAIL - P1 …)`; `no fixed point: WRONG RULE  - M17 … (wanted FAIL - S1b; got: FAIL - P1 …)`; `with.args allowed: WRONG RULE  - M13 … (wanted FAIL - S1a; got: FAIL - S2 allowed secret uses)`; `no whole-env alternative: WRONG RULE  - M18 … (wanted FAIL - S1b; got: FAIL - P1 …)`; `no env.* alternative: WRONG RULE  - M19 … (wanted FAIL - S1b; got: FAIL - P1 …)`; *(Q2 fix wave)* `no-space span reverted: WRONG RULE  - M20 … (wanted FAIL - S1b; got: FAIL - P1 …)`; `no github.token alternative: SURVIVED    - M21 …`; *(A5 round)* `no whole-github alternative: WRONG RULE  - M22 … (wanted FAIL - S1a; got: FAIL - P1 …)`. Each one makes the mutation script exit non-zero. That is the point: without the feature, the intended rule no longer catches the mutant.

- [ ] **Step 4: S3, the existing suites and no-exclusion shellcheck.**

```bash
flock -w 3600 /tmp/claude-1000/chim-suites.lock bash -c 'for t in .github/scripts/*.test.sh; do echo "== $t"; bash "$t" > /tmp/claude-1000/w31-t.out 2>&1 || { echo "RED: $t"; tail -20 /tmp/claude-1000/w31-t.out; exit 1; }; tail -n1 /tmp/claude-1000/w31-t.out; done'; echo rc=$?
shellcheck --severity=warning -x .github/scripts/*.sh; echo sc=$?
```
Expected: rc=0 for each suite (arch-gate, artifact-step, release-arch, remote-build, retry, snapcraft-close, snap-release, w29-workflows, w31-workflows); the last line printed is the suite's own (`snap-release.test.sh` ends with an `ok   - live: …` line, not an `All … passed.` line). Then `rc=0`, `sc=0`.

- [ ] **Step 5: Report** the branch head and the outputs of Steps 1–4 on the item (`wishlist_report` note, with `commit` and `branch`). Record F-a and F-b as `followUp`s (Global Constraints). Ask the controller for the push.

### Fix wave (controller ruling W-31 Q2)

After the final branch review (Important 1: S1b missed `${{env.NAME}}` with no space; Minor 6: S1a did not cover `github.token`), the controller ruled the following. One commit on `feat/w31-ci-hygiene` (`6d3cef3`), changing only the two scripts; spec rev 7 (`86d1c4e`) records it. Main's red set and S2's count of 6 are unchanged: nothing on main uses `github.token` (`git grep -n 'github\.token\|github\[' origin/main -- .github` is empty).

The code, copied from the committed files:

```bash
# w31-workflows.test.sh: S1a also matches github.token / github['token'] (GITHUB_TOKEN)
SECRETS_RE="(?is)\\\$\\{\\{.*(secrets|github\\s*(\\.\\s*token|\\[\\s*['\"]token['\"]\\s*\\])([^A-Za-z0-9_-]|\$))"
# w31-workflows.test.sh, env_re: the run-up from ${{ to env may be empty; when not, it ends in neither a name character, `.` nor `-`
  printf '%s' "(?is)\\\$\\{\\{(([^}]|\\}[^}])*[^A-Za-z0-9_.-])?env\\s*(\\.\\s*($alt)([^A-Za-z0-9_-]|\$)|\\[\\s*['\"]($alt)['\"]\\s*\\]|$ctx)"
# w31-workflows.mutate.sh
mutate "M20 M11 without spaces: \${{env.LAUNCHPAD_CREDENTIALS}}" $P S1b 's/'"$PF"'"\$LAUNCHPAD_CREDENTIALS"/'"$PF"'"\${{env.LAUNCHPAD_CREDENTIALS}}"/'
mutate "M21 a run echoing \${{ github.token }}"                 $P S1a  's/(\n      - name: Resolve version \/ archs\n)/\n      - run: echo "\${{ github.token }}"$1/'
```

The TDD evidence (full outputs in the fix-wave report):
- **RED first:** with only M20 and M21 added, the mutation script gave `WRONG RULE  - M20 … (wanted FAIL - S1b; got: FAIL - P1 …)` and `SURVIVED    - M21 …`, M1–M19 killed, rc=1.
- **GREEN:** after the two test changes, the branch test gives 14 ok, rc=0; the mutation script kills M1–M21 each by its own rule (M20 by S1b, M21 by S1a), `All mutants killed.`, rc=0.
- **Probes** (a new step on a scratch copy): S1a on `${{github.token}}`, `${{ github['token'] }}` and `${{ GITHUB.TOKEN }}`; S1b on `${{env.LAUNCHPAD_CREDENTIALS}}`, `${{env['LAUNCHPAD_CREDENTIALS']}}`, `${{env}}` and `${{env.*}}`; still green (14 ok) with `${{ inputs.my-env }}`, `${{ github.event_name }}`, `${{ github.token_x }}`, `${{ env.SNAP_NAME }}`, `${{ inputs.environment }}`, and `echo "${{ github.event_name }}"; env | sort`.
- **Main** (`05323ac`): red on exactly `L1 L2 P1 P2 S1a S2`, rc=1, S2 actual 5.
- **Meta:** the six Task 4 Step 3 lines give their stated verdicts; the two new lines (above in Task 4 Step 3) give WRONG RULE for M20 (got P1, not S0) and SURVIVED for M21.
- **S3:** `shellcheck --severity=warning -x .github/scripts/*.sh` sc=0 on 0.9.0 (and on an upstream 0.11.0 binary, a pre-check only, D9); every `.github/scripts/*.test.sh` green under the lock, rc=0.

#### A5 round (controller ruling W-31 A5)

The re-review of the Q2 ruling (A5 R1) found that S1a missed the whole `github` context, which includes `github.token`. The controller ruled: S1a also catches `toJSON(github)`, `github.*` and `github[…]` with a non-literal index, using A5's tested prototype as written, plus mutant M22 and its meta line. One commit on `feat/w31-ci-hygiene` (`997c650`), changing only the two scripts; spec rev 8 (`951dc6f`) records it. N1: `with.github-token` is allowed by S1a but counts toward S2's pinned total of 6, so adding one means bumping S2's 6 on purpose. The A5 regex wraps the old pattern in an outer group, so the Q2 M21 meta sed (`s/\.\*(secrets|github.*"$/.*secrets"/`) now left an unbalanced `(` and the mutation script stopped on a regex compile error (`BASELINE RED`). The M21 meta line in Task 4 Step 3 was adapted to remove only the `github.token` alternative; its verdict is still `SURVIVED`.

The code, copied from the committed files:

```bash
# w31-workflows.test.sh: S1a also matches the whole github context inside one expression
SECRETS_RE="(?is)\\\$\\{\\{(.*(secrets|github\\s*(\\.\\s*token|\\[\\s*['\"]token['\"]\\s*\\])([^A-Za-z0-9_-]|\$))|(([^}]|\\}[^}])*[^A-Za-z0-9_.-])?github\\s*(\\.\\s*\\*|[^.\\[\\sA-Za-z0-9_-]|\\[\\s*[^'\"\\s]|\$))"
# w31-workflows.mutate.sh
mutate "M22 the whole github context: \${{ toJSON(github) }}" $P S1a 's/'"$PF"'"\$LAUNCHPAD_CREDENTIALS"/'"$PF"'"\${{ toJSON(github) }}"/'
```

Evidence (full outputs in the A5 round report): RED first, with only M22 added: `WRONG RULE  - M22 … (wanted FAIL - S1a; got: FAIL - P1 …)`, M1–M21 killed, rc=1. GREEN: branch test 14 ok, rc=0; M1–M22 each killed by its own rule (M22 by S1a), rc=0. Probes: S1a on `toJSON(github)`, `join(github.*, ',')`, `github[format('{0}', 'token')]`, `${{toJSON(github)}}`, `github.token`, `github['token']`; S1b (and S2, 7) on an env dump of `toJson(github)`; green on `github.token_x`, `github.event_name`, `github.env`, `github['event_name']`, `toJSON(github.event)`, `inputs.my-env` and a run with `.github/` paths; a `with.github-token` step is S1a ok and S2 red (7). Main (`05323ac`) red set unchanged, `L1 L2 P1 P2 S1a S2`, rc=1. All 9 meta lines give their stated verdicts. shellcheck sc=0 (0.9.0; 0.11.0 pre-check sc=0) and every `.github/scripts/*.test.sh` green, rc=0.

### Task 5: After the push: S5 (Lint & test) and S4 (PR Build Snap)

The push and the PR need the controller's go. This task starts when the PR exists. `$PR` below is its number.

**Files:** only a fixture under `tests/hub/fixtures/`, if shellcheck 0.11 flags one (Step 2).

- [ ] **Step 1: Find the two runs**

Run: `gh run list --branch feat/w31-ci-hygiene --json databaseId,workflowName,status,conclusion,headSha --limit 10`
Expected: one `Lint & test` run and one `PR Build Snap` run on the pushed head.

- [ ] **Step 2: S5, Lint & test.** When it completes:

```bash
id=$(gh run list --branch feat/w31-ci-hygiene --workflow "Lint & test" --json databaseId --jq '.[0].databaseId')
gh run view "$id" --json conclusion,jobs --jq '.conclusion, (.jobs[] | .name + " " + .conclusion)'
gh run view "$id" --log > /tmp/claude-1000/w31-lint.log
grep -m1 -A1 'ShellCheck - shell script analysis tool' /tmp/claude-1000/w31-lint.log     # → version: 0.11.x
grep -m1 'shellcheck targets:' /tmp/claude-1000/w31-lint.log | grep -o 'tests/hub/fixtures/[a-z-]*\.sh' | wc -l   # → 8
grep -cE 'ok   - (S0|S1a|S1b|S2|P1|P2|L1|L2) ' /tmp/claude-1000/w31-lint.log                 # → 14
grep -m1 'All w31-workflows tests passed.' /tmp/claude-1000/w31-lint.log
```
Expected: conclusion `success`, `version: 0.11.x`, 8 fixture files, 14 `ok` lines, and the passed line.
**If the shellcheck step is red on a fixture (0.11-only finding):** fix it at the source in that fixture (D8). Run the fixture's own suite (`bash tests/hub/<name>.test.sh`, the one that uses that responder) and see it pass. Commit as `fix: W-31 D8 — <fixture>: <SCxxxx> (shellcheck 0.11)`, and ask the controller for the next push. A line-level `# shellcheck disable=SCxxxx  # reason` only where the flagged construct is the fixture's purpose. Never a new `-e`.

- [ ] **Step 3: S4, PR Build Snap, step outcomes.** When it completes (up to about 6 h):

```bash
id=$(gh run list --branch feat/w31-ci-hygiene --workflow "PR Build Snap" --json databaseId --jq '.[0].databaseId')
gh run view "$id" --json conclusion,jobs --jq '.jobs[].steps[] | .name + " " + .conclusion'
```
Expected: `Configure Launchpad credentials success`, `Remote-build all archs (retry transient fetch failures) success`, `Remove Launchpad credentials success`, `Upload built archs to latest/edge/PR<N> success`. The upload step runs only `if: steps.build.outputs.snaps != '0'`, so its `success` (not `skipped`) is the marker for snaps ≥ 1, which needs an authenticated Launchpad session (spec S4). The removal step's `success` means the file is gone (`test ! -e`).

- [ ] **Step 4: S4, the credential stayed out of the script text.**

```bash
gh run view "$id" --log > /tmp/claude-1000/w31-build.log
grep -m1 -F "printf '%s\n' \"\$LAUNCHPAD_CREDENTIALS\" > ~/.local/share/snapcraft/launchpad-credentials" /tmp/claude-1000/w31-build.log && echo SCRIPT-TEXT-OK
grep -c 'secrets\.LAUNCHPAD_CREDENTIALS' /tmp/claude-1000/w31-build.log
rm -f /tmp/claude-1000/w31-build.log /tmp/claude-1000/w31-lint.log
```
Expected: `SCRIPT-TEXT-OK` (the step's echoed script shows the variable, not a value), and a count of `0`. Do not print any other part of the log into a report: it is a public repo's log, but the report stays to the markers.

- [ ] **Step 5: Report** S4 and S5 with the run ids, the step outcomes, and the grep results (`wishlist_report` note plus `run`). The acceptance marks follow the item's stage.
