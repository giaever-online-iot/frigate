# W-29 CI remote build: fetch the built snaps ourselves, bounded, and clean up Launchpad — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `remote-build.sh` stops snapcraft at `Fetching build artifacts...` once it has the artifact URLs, fetches every built arch itself (parallel curl, stall limit, retries from byte 0, validated), keeps the whole step inside a budget that leaves room for the uploads, and deletes each attempt's Launchpad recipe and repository. A manual sweep workflow lists, and on request deletes, the old leftovers.

**Architecture:** snapcraft runs under `setsid timeout` in its own process group, and its output streams through a FIFO into a read loop in the main shell. At the `Fetching` line the loop takes the build path from snapcraft's log file (or the console) and reads the URLs from Launchpad's anonymous API with curl and jq. It then stops the group (TERM, grace, KILL, wait until gone), fetches into the script's temp dir and moves each validated file into `./`. A Python helper (`lp-cleanup.py`, run with snapcraft's own Python and launchpadlib) deletes an attempt's objects by their exact identity (`attempt`) or sweeps old ones (`sweep`). It prints only fixed lines.

**Tech Stack:** bash 5 with stub-driven tests and perl mutants (the house style of `remote-build.test.sh` and `remote-build.mutate.sh`); curl, jq, `setsid`, `flock` and `timeout` from the runner image; Python 3.12 for the helper (snapcraft's `/snap/snapcraft/current/bin/python`, launchpadlib 2.3.0) and Python 3.12 or 3.14 for its unittest (the runner's `python3` is 3.14); GitHub Actions YAML checked with yq.

**Spec:** `docs/superpowers/specs/2026-12-08-arm64-download-stall-design.md`, rev 4 at `614b488`, approved by the maintainer («Approve the spec»). D-numbers, case numbers (§8 cases 1–27) and S-numbers below are the spec's. Read the spec beside this plan; where the plan settles something the spec leaves to it (§8 "Notes for the plan"), it says so.

**Where the build happens.** Not in this spec worktree. Task 0 makes a NEW worktree `.worktrees/w29-build` on a new branch `fix/w29-download-stall` off `origin/main` and brings in this branch's spec and plan commits. Every task below runs there. The spec worktree `.worktrees/w29-spec` stays as it is.

## Global Constraints

- Public repo: no secrets, no Launchpad owner or project names, no addresses. In code, tests and docs the owner is `owner` or `ci-owner` (fakes) or `<owner>` (prose). Real runs read the owner only from Launchpad at runtime and never print it.
- Anonymous Launchpad reads only from the laptop. No credentialed Launchpad call is ever made from the laptop. The tests never reach the network: `curl`, `snapcraft` and `SNAPCRAFT_PYTHON` are stubs in every test run, and `HOME` points at the test's work dir.
- Nothing is written into the project dir at runtime except validated snaps moved into place (W-24 D5a): fetches, FIFOs, helper stderr and launchpadlib's cache all go under `${TMPDIR:-/tmp}`.
- No line the script or helper prints carries a token, credential, URL, owner name, `repr`, request or response body (D19). The only Launchpad names printed are `snapcraft-frigate-<32 hex>` build names.
- shellcheck 0.11, two runs. The brief's flags on every changed `.sh` file: `uvx --from shellcheck-py==0.11.0.1 shellcheck --severity=warning -x -e SC2148,SC2034,SC2164 <files>`. CI's stricter form for `.github/scripts/*.sh`, which has **no exclusions** (`lint-test.yml`, step "shellcheck — .github/scripts"): `uvx --from shellcheck-py==0.11.0.1 shellcheck --severity=warning -x .github/scripts/*.sh`. Both must be clean.
- Heavy runs go under `flock -w 3600 /tmp/claude-1000/chim-suites.lock`. That means anything over about 60 s: the full `remote-build.test.sh`, which uses real waits of a few seconds, and both mutate scripts.
- Python runs set `PYTHONDONTWRITEBYTECODE=1`, and the tests set `sys.dont_write_bytecode = True`.
- No `snap/**` change (D13) and no version bump.
- Exit 0 always from `remote-build.sh` (W-24 D8). The cleanup never changes `snaps=`, the exit code, the rebuild decision or the uploads (D17).
- Defaults pinned by the spec: `FETCH_STALL_RATE=10240`, `FETCH_STALL_SECS=300`, `FETCH_ATTEMPTS=3`, `STOP_GRACE=10`, `TIMEOUT_GRACE=60` (`timeout -s TERM -k 30 <left + TIMEOUT_GRACE>`), `CLEANUP_TIMEOUT=60` (`timeout -s TERM -k 5 <CLEANUP_TIMEOUT>`), `SNAPCRAFT_PYTHON=/snap/snapcraft/current/bin/python`, default `BUILD_BUDGET = 21600 − 1200 − 2400 × <number of requested archs>` (D6a).
- Mutants are never committed. Each mutate script copies the file it mutates into a temp dir and refuses a mutant that changes nothing (`NOT APPLIED` counts as a failure).
- **Mutant anchors.** Every new mutant below is a perl substitution anchored on code text or on a marker comment (`# N3`, `# C4`, `# H5`, …) that the implementation step writes. Keep those markers verbatim. After each implementation step, the step "M-pattern uniqueness" checks that each old mutant M1–M22 still matches the line it means and nothing earlier in the file. A perl `s///` without `/g` edits the first match, and the new functions are defined before the attempt loop.

## Review Focus

1. **Launchpad answers `/builds` with something that is not the JSON collection** (an HTML error page with status 200, or an empty body): jq fails. That must be a fallback with a warning, never a crash or an attempt with no snapcraft download. Test: Task 3 check "not JSON: fallback warning" (`STUB_API_BODY=html`). A related bound has no test: `stop_group` waits at most 30 s after KILL and then refuses to move anything into `./` (`return 1`). No stub can survive KILL, so the reviewer reads that branch instead of a test proving it.
2. **Many archs make D6a's default ≤ 0** (9 or more archs): snapcraft reads `--launchpad-timeout=0` as "no timeout". The default is floored at 1 s, so no call gets less than 1. Test: Task 1 check "9 archs: no call gets a timeout below 1".
3. **Launchpad lists the build but `getFileUrls` has no `.snap`** (a build log only): that arch has no URL. If no arch has one, the attempt falls back. Test: Task 3 check "no .snap URL: fallback warning".
4. **snapcraft's console line is cut mid-line** (no trailing newline at EOF): the read loop still logs and parses it (`|| [ -n "$line" ]`). Test: Task 2 check "last line without newline is kept in the log".
5. **A helper answer outside the fixed vocabulary** (a crash that prints a traceback or a body): the script prints only its own fixed warning, never the helper's text. Test: Task 8 case 23 (`STUB_HELPER=fail` prints `SECRET-TOKEN`).

## File map

| File | Change | Tasks |
|---|---|---|
| `.github/scripts/remote-build.sh` | D6a default budget and new knobs; streaming with `setsid timeout` and a FIFO; path and URL resolution; stop; parallel fetch; placement; cleanup call | 1, 2, 3, 4, 5, 8 |
| `.github/scripts/remote-build.test.sh` | flock'd fake clock; `snap/snapcraft.yaml`; stubs `snapcraft-lp`, `curl`, `mv`, `snapcraft-python`; cases 1–27 | 1, 2, 3, 4, 5, 8 |
| `.github/scripts/remote-build.mutate.sh` | M11a, M12, M15 and M19 re-expressed; N1–N20 and C1–C8 added | 1, 2, 3, 4, 5, 8 |
| `.github/scripts/lp-cleanup.py` | new: `attempt` and `sweep` | 6, 7 |
| `tests/test_lp_cleanup.py` | new: the helper's unit tests, with a fake Launchpad | 6, 7 |
| `.github/scripts/lp-cleanup.mutate.sh` | new: H1–H12 | 6, 7 |
| `.github/workflows/lp-sweep.yml` | new: manual sweep, dry run by default | 9 |
| `.github/scripts/w29-workflows.test.sh` | new: static checks of the sweep workflow, the lint-test paths, and D9 | 9 |
| `.github/workflows/lint-test.yml` | path filter: `.github/workflows/lp-sweep.yml` | 9 |
| `.github/workflows/pr-build-snap.yml` | comment on the build step only (budget formula, fetch, cleanup); no behaviour change | 9 |

## Decisions → tasks

| Decision | What the plan does | Task |
|---|---|---|
| D1 finding, D8 rejected, D10 superseded | no code | — |
| D2 the script fetches | `on_fetching` → `resolve_urls` → `stop_group` → `fetch_missing` | 4 |
| D3 stop only with URLs, else fall back | `on_fetching` fallback warning; stop only after `resolve_urls` succeeds | 3 (fallback), 4 (stop) |
| D3a process group, grace, KILL, gone before `mv` | `setsid`; `stop_group`; `place` only after `stop_group` returns 0 | 2 (group), 4 |
| D4 path from the log, else the console; anonymous API; API calls bounded | `build_path`, `api_get`, `resolve_urls` | 3 |
| D5 parallel curl, stall limit, validated, byte 0, name checked | `fetch_arch`, `fetch_missing`, `place` | 4, 5 |
| D6 fetch and snapcraft inside the budget | `timeout -s TERM -k 30 <left+TIMEOUT_GRACE>`; fetch `--max-time <left>` | 2, 5 |
| D6a default budget formula | `DEFAULT_BUDGET` | 1 |
| D7 classification after a stop or `timeout` | rc normalisation; the non-75 path | 5 |
| D9 no `timeout-minutes` (a non-change) | `w29-workflows.test.sh` W8 pins that `pr-build-snap.yml` has none | 9 |
| D11 tests, red first, mutants | every task; the whole suite in Task 10 | all |
| D12 the follow-on build is this PR, labelled at creation | `gh pr create --label snap-artifact` | 11 |
| D13 no `snap/**` change | Task 10 check: `git diff --stat origin/main -- snap/` is empty | 10 |
| D14 snapcraft's identity and order | `attempt()`: `getByName(owner=me)`, `getByPath(full path)`, recipe then repository | 6 |
| D15 which attempts; safety checks; nothing while a build runs | the script's cleanup condition (8); the helper's checks (6) | 6, 8 |
| D16 the helper, its Python, the login, cache and temp outside `./` | `lp-cleanup.py`, `login()`, `--cache-dir`; the script's call | 6, 8 |
| D17 never decides; `timeout -k 5 60`; three line forms | `cleanup_attempt` | 8 |
| D18 sweep: dry run by default, multi-pass, collect then delete | `sweep()` (7); `lp-sweep.yml` (9); the dry run (12); the delete run is **not** a task | 7, 9, 12 |
| D19 no secret in a log | `build_path` never prints the line (3); fixed helper lines (6); `set +x` and the stderr temp file (8); the secret through `env` in the sweep (9) | 3, 6, 8, 9 |

## Acceptance steps → tasks

| Step | Made provable by | Where it is checked |
|---|---|---|
| S1 the suite is red on main's script and green on the branch | Tasks 1–5 and 8 (cases 1–27) | Task 10, on the laptop |
| S2 every mutant killed (M1–M22 re-expressed or as they are, N1–N20, C1–C8, and H1–H12 in the helper's script) | Tasks 1–8 | Task 10, on the laptop |
| S3 the PR's lint-test is green | Task 10 replays it on the laptop | **live**: the PR's lint-test run (Task 11 waits for it) |
| S4 attempt 1 fetches both archs itself, with no rebuild, and ends before the budget + 150 s | cases 1, 2, 9, 11 | **live only**, the PR's pr-build-snap run: the controller |
| S5 both archs uploaded; artifact; arm64 size, sha256 and `unsquashfs -l` | case 1 (both placed; the upload step is unchanged) | **live only**: the controller |
| S6 no token in the job log | cases 10, 23, 26 | **live only**: the controller |
| S7 a cleanup line per attempt, then 404 for both objects | cases 20, 21; helper tests (Task 6) | **live only**: the controller |
| S8 the sweep: record the non-matching links, dry run, then the delete with his go | helper sweep tests (Task 7); workflow test (Task 9) | after the maintainer's merge: Task 12 does steps 1–2 only; step 3 (the delete) needs his go and is not a plan task; step 4 follows it |

## Mutants → tasks

`remote-build.mutate.sh` (run against `remote-build.test.sh`):

| Mutant | Breaks | Task | Killed by |
|---|---|---|---|
| M11a (re-expressed) | drop the `BUILD_BUDGET` validation | 1 | input guard checks |
| N20 | default budget 18000 for two archs (I3) | 1 | case 19 |
| M12 (re-expressed) | `$LOG` not truncated per attempt | 2 | cutthenfail |
| M15 (re-expressed) | stderr not read (`2>&1` dropped) | 2 | cut, every state-line check |
| M19 (re-expressed) | exit code lost (`rc=0`) | 2 | timeout and early75 checks |
| M8 (unchanged text; still applies) | drop `--launchpad-timeout` | 2 | field-5 checks |
| N12 | drop the `timeout` wrapper | 2 | case 9b |
| N11 | print the matched push-URL line | 3 | case 10 |
| N18 | the oldest of two successful builds | 3 | case 16 |
| N19 | API calls with a fixed 60 s | 3 | case 18 |
| N10 | fetch failed builds too | 3 | case 5 (Task 3 check, and again in Task 5) |
| N1 | never stop snapcraft | 4 | cases 1, 13 |
| N2 | stop before the URLs are resolved | 4 | case 6b |
| N3 | serial fetch | 4 | case 11 |
| N4 | drop `--speed-limit`/`--speed-time` | 4 | case 1 |
| N8 | download into the project dir | 4 | case 1 |
| N9 | add `-C -` | 4 | case 1 |
| N14 | no wait before `mv`: fetch and move before the stop (I1) | 4 | cases 1, 13 |
| N15 | TERM only, no KILL | 4 | case 13 |
| N16 | signal the PID instead of the group | 4 | case 13 |
| N5 | `--max-time` the whole budget | 5 | case 9a |
| N6 | one fetch try more than `FETCH_ATTEMPTS` | 5 | case 3 |
| N7 | skip `snap_ok` on a fetched file | 5 | case 4 |
| N17 | skip the file-name check (m4) | 5 | case 17 |
| N13 | first `Succeeded` line after a stop | 5 | the same edit as M13, so it is **not added twice**. Task 5 shows that M13 also turns case 3 red. |
| C1 | clean up before the group is gone | 8 | case 20 |
| C2 | clean up before the last fetch try | 8 | case 20 |
| C3 | clean up exit-75 attempts (and attempts that never reached `Fetching`) | 8 | case 22 |
| C4 | a cleanup failure changes the exit code or `snaps=` | 8 | case 23 |
| C5 | drop the cleanup `timeout` | 8 | case 24 |
| C6 | clean up only the last attempt | 8 | case 21 |
| C7 | drop `set +x` around the helper (beyond the spec's list) | 8 | case 26 |
| C8 | launchpadlib's cache in `./` (beyond the spec's list) | 8 | case 27 |

`lp-cleanup.mutate.sh` (run against `tests/test_lp_cleanup.py`):

| Mutant | Breaks | Task |
|---|---|---|
| H1 | drop the owner check | 6 |
| H2 | drop the project check | 6 |
| H3 | the name pattern loosened to a prefix | 6 |
| H4 | drop the build-state check | 6 |
| H5 | repository before recipe | 6 |
| H8 | print the exception text | 6 |
| H12 | read the project from a `project_link` field | 6 |
| H6 | the sweep deletes without `--delete` | 7 |
| H7 | sweep minimum age 0 | 7 |
| H9 | delete while paging | 7 |
| H10 | no deduplication | 7 |
| H11 | a single listing pass | 7 |

Re-expressed old mutants (spec §8 note m1): M12, M15 and M19 match the old `| tee "$LOG"` call line, so they are rewritten against the new code with the same intent. M8 still applies as written, because Task 2 keeps the line break before `--launchpad-timeout="$left"`. Task 10 shows it applied. M11a is re-expressed too, which the spec did not list: its text `int_or_default BUILD_BUDGET 18000 1` disappears with D6a.

---

## Shared commands *(plan rev 2)*

Shell functions and exports do not survive from one Bash call to the next, nor into a fresh subagent. So Task 0 Step 2 writes them once into an env file **outside the tree**, `/tmp/claude-1000/w29-env.sh`, and every command block in this plan, and every `Run:` line, starts by sourcing it:

```bash
. /tmp/claude-1000/w29-env.sh
```

A `Run:` line that names a function (`Run: SUITE`, `Then MUTATE`) means one Bash call, from the build worktree's root, that sources the file first. The `Run:` lines below write the `. /tmp/claude-1000/w29-env.sh;` prefix out. The file holds:

```bash
export TMPDIR=/tmp/claude-1000/w29-build-tmp   # outside the project; the tests' mktemp lands here
export PATH=/snap/bin:$PATH                     # yq lives only there (artifact-step.test.sh)
mkdir -p "${TMPDIR:?}"
SUITE()   { flock -w 3600 /tmp/claude-1000/chim-suites.lock bash .github/scripts/remote-build.test.sh > "${TMPDIR:?}/suite.out" 2>&1; grep -E '^(FAIL|All|Some)' "${TMPDIR:?}/suite.out"; }
MUTATE()  { flock -w 3600 /tmp/claude-1000/chim-suites.lock bash .github/scripts/remote-build.mutate.sh; }   # about 30 min
HELPER()  { PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_lp_cleanup.py' -v; }
HMUTATE() { flock -w 3600 /tmp/claude-1000/chim-suites.lock bash .github/scripts/lp-cleanup.mutate.sh; }
LINT()    { uvx --from shellcheck-py==0.11.0.1 shellcheck --severity=warning -x -e SC2148,SC2034,SC2164 .github/scripts/*.sh &&
            uvx --from shellcheck-py==0.11.0.1 shellcheck --severity=warning -x .github/scripts/*.sh; }
```

Every path this plan builds from `TMPDIR` is spelled `${TMPDIR:?}`, so a shell that missed the env file stops with an error instead of writing to `/`.

**M-pattern uniqueness** (run after every implementation step that touches `remote-build.sh`). Each old mutant must still hit the line it means. This prints how often each anchor text occurs, and each must be exactly 1:

```bash
for p in 'tail -n1 | tr -d' 'if [ "$left" -lt 1 ]; then' 'build_for="$rebuild"' \
         'if [ "$rc" -eq 75 ]; then' 'rebuild="$(rebuild_archs "$LOG")"' '--build-for="$build_for" \'; do
  printf '%-40s %s\n' "$p" "$(grep -cF -- "$p" .github/scripts/remote-build.sh)"
done
printf '%-40s %s\n' 'prune_corrupt (whole line, M4)' "$(grep -cx '    prune_corrupt' .github/scripts/remote-build.sh)"
```

Expected: `tail -n1 | tr -d` gives 2 (rebuild_archs, then timeout_archs; M13 edits the first). `if [ "$rc" -eq 75 ]; then` gives 2 (the diagnostic, then the rebuild choice; M17's pattern includes the next line `rebuild=`, so it is unique). Every other line gives 1. The whole-line `prune_corrupt` count must be 1, the attempt loop's own call: the new call in `on_fetching` carries a trailing comment, so it never matches M4's `^    prune_corrupt$`.

---

### Task 0: The build worktree

**Files:** none changed.

- [ ] **Step 1: Make the worktree from the main checkout**

```bash
cd "$(git rev-parse --path-format=absolute --git-common-dir)/.."   # the main checkout, from any of its worktrees
git fetch origin
git worktree add -b fix/w29-download-stall .worktrees/w29-build origin/main
cd .worktrees/w29-build
git merge --ff-only spec/w29-download-stall || git cherry-pick origin/main..spec/w29-download-stall
git log --oneline -8
```

Expected: the spec commits (`fd9070d`, `7a04a9c`, `95268b7`, `614b488`) and the plan commit sit on top of `origin/main`. The fast-forward works while `origin/main` is still `a5b18d4`. If main has moved, the cherry-pick brings in the same commits.

- [ ] **Step 2: Baseline, everything green before any change**

First write the env file of "Shared commands" *(plan rev 2)*: `cat > /tmp/claude-1000/w29-env.sh <<'EOF'`, then the second block of that section verbatim, then `EOF`. It lives outside the tree and holds no secret. Then:

```bash
. /tmp/claude-1000/w29-env.sh
SUITE; MUTATE; LINT
bash .github/scripts/artifact-step.test.sh | tail -1
```

Expected: `All remote-build tests passed.`, `All mutants killed.` (22), no shellcheck output, and artifact-step's own all-pass line. Record the suite's wall time: later tasks add real waits.

---
### Task 1: D6a default budget, the new knobs, and the harness groundwork

**Files:**
- Modify: `.github/scripts/remote-build.sh` (lines 41–66: header Env block, `int_or_default` calls, `WANT` parse moved up)
- Modify: `.github/scripts/remote-build.test.sh` (`setup`, the `date` stub, `run`, the input-guard loop at lines 337–345; new checks)
- Modify: `.github/scripts/remote-build.mutate.sh` (M11a; N20; an `ONLY=` filter)

**Interfaces:**
- Produces: the variables `DEFAULT_BUDGET`, `FETCH_ATTEMPTS`, `FETCH_STALL_RATE`, `FETCH_STALL_SECS`, `STOP_GRACE`, `TIMEOUT_GRACE` and `CLEANUP_TIMEOUT`, all validated integers. In the tests: `clock_add <s>` inside the snapcraft stub; `run` always exports `STUB_WORK`, `SNAPCRAFT_PYTHON=$work/bin/snapcraft-python` and `HOME=$work/home`; the project's recipe moves to `$work/proj/snap/snapcraft.yaml`; `ONLY=<name prefix> bash remote-build.mutate.sh` runs only the matching mutants.

- [ ] **Step 1: Harness groundwork (no behaviour checked yet)**

In `setup()`:
- `mkdir -p "$bin" "$work/proj/.git" "$work/proj/snap" "$work/home"`;
- write `name: frigate` to `$work/proj/snap/snapcraft.yaml` instead of `$work/proj/snapcraft.yaml`. The snapcraft stub's stray filter (`! -name snapcraft.yaml`) matches by base name, so it still passes.

Replace the `date` stub with the locked one (spec §8 m3: two curl stubs will advance the clock at once):

```bash
  cat > "$bin/date" <<EOF
#!/usr/bin/env bash
# stub: \`date +%s\` reads the fake clock (then ticks it) under a lock, because parallel fetch
# stubs advance it too; anything else is the real date
if [ "\${1:-}" = "+%s" ]; then
  exec 9>"$work/clock.lock"; flock 9
  c="\$(cat "$work/clock")"; echo "\$c"; echo \$(( c + \${STUB_DATE_TICK:-0} )) > "$work/clock"
else exec /bin/date "\$@"; fi
EOF
```

In the snapcraft stub, add right after the `n=…` line:

```bash
clock_add() { ( flock 9; echo \$(( \$(cat "$work/clock") + \$1 )) > "$work/clock" ) 9>"$work/clock.lock"; }
```

and replace its three `echo \$(( \$(cat "$work/clock") + X )) > "$work/clock"` lines with `clock_add X` (`to`, `cost`, `cost`).

`run()` becomes:

```bash
run() { # $1 = work, $2 = archs, then env assignments -> stdout+stderr of the script
  local work="$1" archs="$2"; shift 2
  ( cd "$work/proj" && env PATH="$work/bin:$PATH" MAX_ATTEMPTS=3 RETRY_DELAY=0 TMPDIR="$work" \
      STUB_WORK="$work" SNAPCRAFT_PYTHON="$work/bin/snapcraft-python" HOME="$work/home" \
      "$@" timeout 120 bash "$RB" "$archs" ) 2>&1
}
```

`SNAPCRAFT_PYTHON` and `HOME` point into the work dir **from this task on**, so no test run can ever reach snapcraft's real Python or a real credentials file.

Run SUITE. Expected: `All remote-build tests passed.` (the groundwork changes no behaviour).

- [ ] **Step 2: Write the failing checks (case 19, case 12, Review Focus 2, the updated input guard)**

In the existing `for bad in 0 -100 5h` loop, change both `18000`s to `15600` (two archs, D6a):

```bash
  check "BUILD_BUDGET=$bad: warns"               "1"       "$(warned "$out" "BUILD_BUDGET='$bad' is not an integer >= 1; using 15600")"
  check "BUILD_BUDGET=$bad: call 1 gets 15600"   "15600"   "$(field "$work" 1 5)"
```

Add before the `GITHUB_OUTPUT` block:

```bash
# --- D6a (case 19): with no BUILD_BUDGET, the default leaves 2400 s per arch for its upload
#     and 1200 s for the rest of the job: 21600 - 1200 - 2400 x archs ---
for spec in "amd64:18000" "amd64,arm64:15600" "amd64,arm64,armhf:13200"; do
  work="$(setup cut)"
  out="$(run "$work" "${spec%%:*}")"
  check "D6a: ${spec%%:*} gets --launchpad-timeout=${spec##*:}" "${spec##*:}" "$(field "$work" 1 5)"
  rm -rf "$work"
done
# --- Review Focus 2: 9 archs would make the formula negative; never a timeout below 1 ---
work="$(setup cut)"
out="$(run "$work" a1,a2,a3,a4,a5,a6,a7,a8,a9)"
check "D6a: 9 archs: no call gets a timeout below 1" "yes" "$( [ "$(min_timeout "$work")" -ge 1 ] 2>/dev/null && echo yes || echo "no ($(min_timeout "$work"))" )"
rm -rf "$work"

# --- case 12: the new knobs are validated like the old ones ---
for kv in FETCH_ATTEMPTS=x:3:1 FETCH_STALL_RATE=0:10240:1 FETCH_STALL_SECS=-1:300:1 \
          STOP_GRACE=x:10:0 TIMEOUT_GRACE=1m:60:0 CLEANUP_TIMEOUT=0:60:1; do
  IFS=: read -r assign def min <<< "$kv"
  work="$(setup cut)"
  out="$(run "$work" amd64,arm64 "$assign")"
  check "${assign}: warns and uses ${def}" "1" "$(warned "$out" "${assign%%=*}='${assign#*=}' is not an integer >= ${min}; using ${def}")"
  check "${assign}: still completes"       "snaps=2" "$(snaps_line "$out")"
  rm -rf "$work"
done
```

- [ ] **Step 3: Run it red**

Run: `. /tmp/claude-1000/w29-env.sh; SUITE`. Expected FAIL lines: `BUILD_BUDGET=0: warns` (and `-100`, `5h`) with actual `0`; `call 1 gets 15600` with actual `18000`; `D6a: amd64,arm64 gets --launchpad-timeout=15600` (actual `18000`); `D6a: amd64,arm64,armhf …13200`; each `FETCH_ATTEMPTS=x: warns and uses 3` … `CLEANUP_TIMEOUT=0: warns and uses 60` with actual `0`. `D6a: amd64 … 18000` and the 9-arch check pass already.

- [ ] **Step 4: Implement in `remote-build.sh`**

Move `IFS=',' read -ra WANT <<< "$ARCHS"` and `want="${#WANT[@]}"` up, to just after `ARCHS=…`. Replace the three `int_or_default` lines with:

```bash
# D6a: the default budget leaves room for the uploads after this step: GitHub's 21600 s job
# limit, minus 1200 s (setup, this step's overshoot, cleanup, the steps after, margin), minus
# 2400 s per arch uploaded (the slowest upload seen took 38 min). At least 1 s.
DEFAULT_BUDGET=$((21600 - 1200 - 2400 * want))   # D6a
[ "$DEFAULT_BUDGET" -ge 1 ] || DEFAULT_BUDGET=1
int_or_default MAX_ATTEMPTS 3 1
int_or_default RETRY_DELAY 15 0
int_or_default BUILD_BUDGET "$DEFAULT_BUDGET" 1
int_or_default FETCH_ATTEMPTS 3 1
int_or_default FETCH_STALL_RATE 10240 1
int_or_default FETCH_STALL_SECS 300 1
int_or_default STOP_GRACE 10 0
int_or_default TIMEOUT_GRACE 60 0
int_or_default CLEANUP_TIMEOUT 60 1
```

Update the header's `Env:` block to name each variable, its default and its unit, with `BUILD_BUDGET`'s default given as the D6a formula (15600 s for two archs).

- [ ] **Step 5: Run it green**

Run: `. /tmp/claude-1000/w29-env.sh; SUITE`, then M-pattern uniqueness. Expected: `All remote-build tests passed.`; the counts as stated there.

- [ ] **Step 6: Mutants**

In `remote-build.mutate.sh`, add as the first line of `mutate()`:

```bash
  case "$1" in "${ONLY:-}"*) ;; *) return ;; esac   # ONLY=<prefix> runs only matching mutants
```

Re-express M11a and add N20, right after M11b:

```bash
mutate "M11a drop the input validation"  's/^int_or_default BUILD_BUDGET "\$DEFAULT_BUDGET" 1$/BUILD_BUDGET="\$\{BUILD_BUDGET:-\$DEFAULT_BUDGET\}"/m'
mutate "N20 default budget 18000 for two archs" 's/^DEFAULT_BUDGET=\$\(\(21600 - 1200 - 2400 \* want\)\)   # D6a$/DEFAULT_BUDGET=18000   # D6a/m'
```

Run: `. /tmp/claude-1000/w29-env.sh; ONLY=M11a bash .github/scripts/remote-build.mutate.sh; ONLY=N20 bash .github/scripts/remote-build.mutate.sh`. Expected: `killed - M11a …` and `killed - N20 …`. N20 must turn `D6a: amd64,arm64 gets --launchpad-timeout=15600` red; check with `grep FAIL` on a manual run if the count looks low. Then run MUTATE. Expected: `All mutants killed.`

- [ ] **Step 7: Lint and commit**

```bash
. /tmp/claude-1000/w29-env.sh   # plan rev 2: the shared functions, TMPDIR and PATH
LINT
git add .github/scripts/remote-build.sh .github/scripts/remote-build.test.sh .github/scripts/remote-build.mutate.sh
git commit -m "feat: D6a default budget 21600-1200-2400xarchs, validated fetch/stop/cleanup knobs; locked fake clock (W-29 T1)"
```

---
### Task 2: snapcraft in its own process group, under `timeout`, read live through a FIFO (D6, D3a's group)

The spec leaves the streaming mechanism to the plan (§8). **Choice: a FIFO in the script's temp dir.** snapcraft writes into it from the background (`setsid timeout … >"$FIFO" 2>&1 &`). A `while read` loop in the **main shell** (`done < "$FIFO"`, never a pipeline, so the variables it sets survive) echoes each line, appends it to `$LOG`, and will call `on_fetching` (Task 3). The exit code comes from `wait "$sc_pid"`. The other options were weighed and dropped. `coproc` allows only one coprocess and its fds are awkward to hand to `wait`. Process substitution has an exit status that `wait` can only reach through `$!` in bash ≥ 5.1, and it would hide `$!`'s group id.

**Files:**
- Modify: `.github/scripts/remote-build.sh` (temp dir, FIFO, `nap`, the attempt's snapcraft call)
- Modify: `.github/scripts/remote-build.test.sh` (new stubs `stub-lib.sh`, `snapcraft-lp`; mode `lp`; case 9b; Review Focus 4)
- Modify: `.github/scripts/remote-build.mutate.sh` (M12, M15 and M19 re-expressed; N12)

**Interfaces:**
- Consumes: `TIMEOUT_GRACE` (Task 1).
- Produces: `TMPD` (the script's temp dir, `${TMPDIR:-/tmp}/remote-build-tmp.XXXXXX`, removed at exit), `FIFO="$TMPD/out"`, `nap <seconds>`, `budget_left` (prints `BUILD_BUDGET − (now − start)`), `sc_pid` (snapcraft's process-group id in the current attempt), and the per-attempt flags `fetching=0`, `stopped=0` and `path=""`, which the read loop and `on_fetching` share. In the tests: mode `lp` with the knobs listed in the stub's header; `$W/stopped`, `$W/selfend`, `$W/writes`, `$W/sc.pid`, `$W/lp/<name>.builds`; `seq_next` and `clock_add` in `stub-lib.sh`.

- [ ] **Step 1: The stubs**

In `setup()`, after the `sleep` stub, write `stub-lib.sh` and `snapcraft-lp` (quoted heredocs: they read `STUB_WORK` at run time, so nothing needs escaping):

```bash
  cat > "$bin/stub-lib.sh" <<'EOF'
# sourced by the W-29 stubs; STUB_WORK is the test's work dir (run() exports it)
W="$STUB_WORK"
seq_next()  { ( flock 9; s=$(( $(cat "$W/seq" 2>/dev/null || echo 0) + 1 )); echo "$s" > "$W/seq"; echo "$s" ) 9>"$W/seq.lock"; }
clock_add() { ( flock 9; echo $(( $(cat "$W/clock") + $1 )) > "$W/clock" ) 9>"$W/clock.lock"; }
EOF
  cat > "$bin/snapcraft-lp" <<'EOF'
#!/usr/bin/env bash
# snapcraft stub, mode lp (W-29). Args: n id build-for launchpad-timeout. As far as
# remote-build.sh can see, it does what snapcraft 9.2.2 and 9.3.0 do:
# - prints "Logging execution to '<file>'"; the file holds the push URL's debug line, whose netloc
#   is a git token (SECRET-TOKEN), if STUB_PATH_IN has "log";
# - prints git's "To https://git.launchpad.net/~owner/project/+git/<name>" ("to") and Launchpad's
#   merge-proposal hint ("mp") on stderr. STUB_PATH_IN defaults to log,to,mp; "none" prints no path;
# - writes this attempt's Launchpad builds for the curl stub to $W/lp/<name>.builds, as lines
#   "arch|state|datebuilt|k". STUB_STOPPED_ARCH makes one arch fail to build; STUB_DUP_BUILD adds
#   an older second successful build of that arch, listed last;
# - prints the state lines, then "Fetching build artifacts...", then "downloads": every 0.1 s it
#   re-opens (truncates) each built ./frigate_0.18.2_<arch>.snap, as snapcraft's "wb" open does,
#   and logs "<seq>|write|<file>" in $W/writes. It does this for STUB_DL_SECS real seconds
#   (default 8). On TERM it logs "TERM n=<n>" in $W/stopped and exits 143, unless
#   STUB_IGNORE_TERM is set;
# - if the download ran to its end ($W/selfend), it leaves whole files. STUB_CUT_FIRST=1 (the
#   default) cuts the first built arch on call 1 only, "all" cuts it on every call, 0 never.
#   A cut is today's ChunkedEncodingError and exit 1.
# STUB_EXIT75: exits 75 after the push ("Timed out waiting for build."). STUB_FAIL_BEFORE_FETCH:
# an error after the push, before Fetching, exit 1. STUB_NO_EOL: the last console line has no newline.
. "$STUB_WORK/bin/stub-lib.sh"
n="$1"; id="$2"; bf="$3"; to="$4"; cost="${STUB_COST:-60}"
name="snapcraft-frigate-$id"; echo "$$" > "$W/sc.pid"
mkdir -p "$W/sclog" "$W/lp"
in=",${STUB_PATH_IN:-log,to,mp},"
log="$W/sclog/$n.log"; : > "$log"
case "$in" in *,log,*) printf "2026-12-08 10:00:00.000 Using https url for public repository: ParseResult(scheme='https', netloc='user:SECRET-TOKEN@git.launchpad.net', path='/~owner/project/+git/%s', params='', query='', fragment='')\n" "$name" >> "$log" ;; esac
echo "Logging execution to '$log'"
case "$in" in *,to,*) echo "To https://git.launchpad.net/~owner/project/+git/$name" >&2 ;; esac
case "$in" in *,mp,*) echo "remote:       https://code.launchpad.net/~owner/project/+git/$name/+ref/main/+register-merge" >&2 ;; esac
IFS=',' read -ra req <<< "$bf"
if [ -n "${STUB_FAIL_BEFORE_FETCH:-}" ]; then echo "Craft error: the build request failed" >&2; exit 1; fi
if [ -n "${STUB_EXIT75:-}" ]; then clock_add "$cost"; echo "Building: ${bf//,/, }" >&2; echo "Timed out waiting for build."; exit 75; fi
if [ -n "$to" ] && [ "$to" -gt 0 ] && [ "$cost" -gt "$to" ]; then
  clock_add "$to"; echo "Building: ${bf//,/, }" >&2; echo "Timed out waiting for build."; exit 75
fi
clock_add "$cost"
: > "$W/lp/$name.builds"; ok=(); i=0
for a in "${req[@]}"; do
  k=$(( n * 10 + i )); i=$((i + 1))
  if [ "$a" = "${STUB_STOPPED_ARCH:-}" ]; then echo "$a|Failed to build||$k" >> "$W/lp/$name.builds"; continue; fi
  echo "$a|Successfully built|2026-12-08T1${n}:00:00+00:00|$k" >> "$W/lp/$name.builds"; ok+=("$a")
done
[ -n "${STUB_DUP_BUILD:-}" ] && echo "$STUB_DUP_BUILD|Successfully built|2026-12-08T0${n}:00:00+00:00|$(( n * 10 + 9 ))" >> "$W/lp/$name.builds"
okl="$(IFS=,; echo "${ok[*]}")"
if [ -n "${STUB_STOPPED_ARCH:-}" ]; then
  echo "Stopped: $STUB_STOPPED_ARCH; Succeeded: ${okl//,/, }" >&2
else
  [ "${#req[@]}" -gt 1 ] && echo "Building: ${req[0]}; Succeeded: $(IFS=,; echo "${req[*]:1}" | sed 's/,/, /g')" >&2
  echo "Succeeded: ${okl//,/, }" >&2
fi
trap 'echo "TERM n=$n" >> "$W/stopped"; [ -n "${STUB_IGNORE_TERM:-}" ] || exit 143' TERM
echo "Fetching build artifacts..." >&2
for ((t = 0; t < ${STUB_DL_SECS:-8} * 10; t++)); do
  for a in "${ok[@]}"; do f="frigate_0.18.2_${a}.snap"; printf 'PARTIAL CORRUPT' > "$f"; echo "$(seq_next)|write|$f" >> "$W/writes"; done
  /bin/sleep 0.1 & wait $!
done
echo "n=$n" >> "$W/selfend"
for a in "${ok[@]}"; do printf 'OK' > "frigate_0.18.2_${a}.snap"; done
cut="${STUB_CUT_FIRST:-1}"; rc=0
if [ "${#ok[@]}" -gt 0 ] && { [ "$cut" = all ] || { [ "$cut" = 1 ] && [ "$n" -eq 1 ]; }; }; then
  printf 'CORRUPT' > "frigate_0.18.2_${ok[0]}.snap"
  echo "snapcraft internal error: ChunkedEncodingError(ProtocolError('Connection broken: IncompleteRead(102400 bytes read, 978464768 more expected)'))" >&2
  rc=1
fi
[ -n "${STUB_NO_EOL:-}" ] && printf 'stub-last-line'
exit "$rc"
EOF
```

`chmod +x "$bin/snapcraft-lp"`. In the main snapcraft stub, right after the `--recover` branch, add:

```bash
if [ "$mode" = lp ]; then exec "$work/bin/snapcraft-lp" "\$n" "\$id" "\$bf" "\$to"; fi
```

Document mode `lp` in the comment block above `setup()` with one line: "mode=lp: the W-29 stub, see bin/snapcraft-lp's header".

- [ ] **Step 2: Write the failing checks**

Add beside the other helpers. A TERM to the group also reaches `timeout`, and GNU `timeout` forwards it to its child and its group, so the stub can log the same TERM twice:

```bash
stopped_by() { sort -u "$1/stopped" 2>/dev/null | tr '\n' ' ' | sed 's/ $//'; }   # work -> "TERM n=1" etc., once each
```

```bash
# --- D6 (case 9b): a download that never ends is ended by timeout at the budget + grace,
#     inside snapcraft's process group (the stub's sleep children go with it) ---
work="$(setup lp)"
t0=$SECONDS
out="$(run "$work" amd64 BUILD_BUDGET=3 STUB_COST=2 TIMEOUT_GRACE=1 STUB_PATH_IN=none STUB_DL_SECS=30)"
took=$((SECONDS - t0))
check "9b: snapcraft got TERM from timeout"        "TERM n=1" "$(stopped_by "$work")"
check "9b: its download did not run to its end"    "absent"   "$( [ -e "$work/selfend" ] && echo present || echo absent )"
check "9b: the step ended by budget + grace + 10 s" "yes"     "$( [ "$took" -le 14 ] && echo yes || echo "no (${took}s)" )"
check "9b: nothing valid, tolerated"               "snaps=0"  "$(snaps_line "$out")"
check "9b: no rebuild (the budget is used)"        "1"        "$(calls "$work")"
check "9b: no temp files left behind"              "0"        "$(find "$work" -maxdepth 1 -name 'remote-build-*' | wc -l | tr -d ' ')"
rm -rf "$work"

# --- Review Focus 4: a last console line without a newline is read and logged as a line ---
work="$(setup lp)"
out="$(run "$work" amd64 STUB_DL_SECS=0 STUB_CUT_FIRST=0 STUB_NO_EOL=1 STUB_PATH_IN=none)"
check "no-EOL: the last line is kept as its own line" "1" "$(printf '%s\n' "$out" | grep -cx 'stub-last-line')"
rm -rf "$work"
```

- [ ] **Step 3: Run it red**

Run: `. /tmp/claude-1000/w29-env.sh; SUITE`. Expected FAILs: `9b: snapcraft got TERM from timeout` (actual empty), `9b: its download did not run to its end` (present), `9b: the step ended …` (no, about 30 s), and `no-EOL …` (actual 0: `tee` glues `::endgroup::` onto the unterminated line).

- [ ] **Step 4: Implement**

After the `LOG=…` line (keep that line exactly: M10 matches it):

```bash
# Everything else the script writes lives here, never in ./ (W-24 D5a): the FIFO, fetches (D5),
# API answers (D4), the helper's stderr and cache (D16).
TMPD="$(mktemp -d "${TMPDIR:-/tmp}/remote-build-tmp.XXXXXX")"   # N8
rm -f "$MARK"
trap 'rm -f "$MARK" "$LOG"; rm -rf "${TMPD:?}"' EXIT
FIFO="$TMPD/out"; mkfifo "$FIFO" "$TMPD/nap"
exec {NAP_FD}<>"$TMPD/nap"   # a FIFO no one writes: read -t on it is a sleep without `sleep`
nap() { read -r -t "$1" -u "$NAP_FD" _ || :; }
budget_left() { echo $((BUILD_BUDGET - ($(date +%s) - start))); }
```

(The old `rm -f "$MARK"` and `trap` lines move here; M9 still matches `^rm -f "$MARK"\n`.) `nap` does not use `sleep`, because the tests' `sleep` stub records each call, and `RETRY_DELAY=x` checks that file.

Replace the attempt's `rc=0` and the `snapcraft … | tee "$LOG" || rc=…` lines with:

```bash
    : > "$LOG"   # M12: each attempt is parsed on its own
    fetching=0; stopped=0; path=""
    # D6, D3a: snapcraft and its timeout in a process group of their own. setsid, run in a child
    # that leads no group, makes that child the group's leader, so $! is the group's id. The
    # timeout ends even snapcraft's own (fallback) download by left + TIMEOUT_GRACE, KILL 30 s on.
    setsid timeout -s TERM -k 30 "$((left + TIMEOUT_GRACE))" \
        snapcraft remote-build -v --launchpad-accept-public-upload --build-for="$build_for" \
        --launchpad-timeout="$left" >"$FIFO" 2>&1 &
    sc_pid=$!
    # Read in this shell, not in a pipeline: on_fetching's variables must outlive the loop.
    while IFS= read -r line || [ -n "$line" ]; do
        printf '%s\n' "$line"
        printf '%s\n' "$line" >> "$LOG"
    done < "$FIFO"
    wait "$sc_pid"; rc=$?
```

Keep the three-line layout of the call, with `--launchpad-timeout="$left"` starting its own line after ` \`: M8 and M1 match it as they are.

- [ ] **Step 5: Run it green**

Run: `. /tmp/claude-1000/w29-env.sh; SUITE`, then M-pattern uniqueness. Expected: all pass, including every old case (the old modes print no path; they stream through the FIFO as before).

- [ ] **Step 6: Mutants**

Replace M12, M15 and M19 with these, keeping their names, and add N12:

```bash
mutate "M12 \$LOG not truncated per attempt" 's/^    : > "\$LOG"   # M12[^\n]*\n//m'
mutate "M15 drop 2>&1 (stderr unread)"  's/--launchpad-timeout="\$left" >"\$FIFO" 2>&1 &/--launchpad-timeout="\$left" >"\$FIFO" \&/'
mutate "M19 exit code not kept"         's/wait "\$sc_pid"; rc=\$\?/wait "\$sc_pid"; rc=0/'
mutate "N12 drop the timeout wrapper"   's/setsid timeout -s TERM -k 30 "\$\(\(left \+ TIMEOUT_GRACE\)\)" \\\n\s*snapcraft/setsid snapcraft/'
```

Run: `. /tmp/claude-1000/w29-env.sh; for m in M8 M12 M15 M19 N12; do ONLY=$m bash .github/scripts/remote-build.mutate.sh; done`. Expected: each `killed`, none `NOT APPLIED`. N12 must turn the `9b:` checks red; the stub's 30 s bound keeps that run finite. Then MUTATE: `All mutants killed.`

- [ ] **Step 7: Lint and commit**

```bash
. /tmp/claude-1000/w29-env.sh   # plan rev 2: the shared functions, TMPDIR and PATH
LINT
git add .github/scripts/remote-build.sh .github/scripts/remote-build.test.sh .github/scripts/remote-build.mutate.sh
git commit -m "feat: snapcraft in its own process group under timeout, output read live through a FIFO (W-29 T2, D6)"
```

---
### Task 3: Find the build's path and the artifact URLs; fall back when they cannot be found (D4, D3, D19)

**Files:**
- Modify: `.github/scripts/remote-build.sh` (`snap_name`, `LP_API`, `build_path`, `api_get`, `resolve_urls`, `on_fetching`, and its call in the read loop)
- Modify: `.github/scripts/remote-build.test.sh` (the `curl` stub; helpers `curl_n`, `curl_f`, `no_token`; cases 6, 7, 10, 15, 16, 18; the API side of case 5; Review Focus 1 and 3)
- Modify: `.github/scripts/remote-build.mutate.sh` (N10, N11, N18, N19)

**Interfaces:**
- Consumes: `TMPD`, `budget_left`, `build_for`, the loop's `fetching`, `path` (Task 2).
- Produces:
  - `snap_name`, the `name:` of `snap/snapcraft.yaml` (`[a-z0-9-]{1,40}`), or empty;
  - `build_path <console-log>`, which prints `~<owner>/<project>/+git/snapcraft-<…>` or nothing;
  - `api_get <url> <file>`, which returns 0 or 1 with `resolve_why` set;
  - `resolve_urls <path>`, which writes `$TMPD/url.<arch>` (one `.snap` URL) for each arch of `build_for` that has a `Successfully built` build, and returns 0 if at least one was written, else 1 with `resolve_why` set;
  - `on_fetching`, which sets `path`, and on success prints `artifact URLs resolved for: <archs in build_for order>`, or prints the warning `::warning::could not resolve the artifact URLs (<why>); snapcraft fetches them`.

  The `<why>` texts are fixed: `no build path in snapcraft's output`, `no name: in snap/snapcraft.yaml`, `curl or jq is missing`, `the budget is used up`, `the Launchpad API did not answer`, `the Launchpad API's answer was not the expected JSON`, `Launchpad lists no built artifact for this attempt`.
- In the tests: the `curl` stub with the knobs in its header; `$W/curl.log`, `$W/curl.active`, `$W/r5`, `$W/fetch.<arch>.n`.

URLs are resolved for **every arch in this attempt's `build_for`**, whatever files are in `./` at that moment. At `Fetching`, snapcraft is already opening those files with `"wb"`, so their existence means nothing. Task 4 decides what to fetch only after snapcraft is stopped and `prune_corrupt` has run.

- [ ] **Step 1: The curl stub and the helpers**

In `setup()`, write `$bin/curl` (`chmod +x`):

```bash
  cat > "$bin/curl" <<'EOF'
#!/usr/bin/env bash
# curl stub (W-29): Launchpad's anonymous API and its librarian, offline. Each call is logged in
# $W/curl.log as "<seq>|<kind>|<url>|<max-time>|<speed-limit>|<speed-time>|<resume>|<out>"
# (kind: builds, files, fetch). Fetch tries also log "<seq>|start|<arch>" and "<seq>|end|<arch>",
# and $W/curl.active counts the tries running.
# A "+" in a query value must be sent as %2B (spec R5): a bare one fails the call (exit 3) and is
# logged in $W/r5.
# Knobs:
# - STUB_API_COST: fake seconds per API call (default 0). STUB_API_DELAY: real seconds.
# - STUB_API_FAIL=builds|files: that call exits 22. STUB_API_BODY=html: a 200 that is not JSON.
# - STUB_FILES_NOSNAP=1: getFileUrls lists only a build log.
# - STUB_FILENAME_<arch>: the file name in that arch's .snap URL.
# - STUB_FETCH_<arch>: the outcome of each fetch try, consumed in order over the whole run, the
#   last one repeating. ok | cut (part written, exit 18) | stall (exit 28) | corrupt (exit 0, bad
#   content). Default ok.
# - STUB_FETCH_COST: fake seconds per fetch try (default 0). STUB_FETCH_REAL: real seconds per try.
# The files it writes go to curl's -o target (or stdout).
. "$STUB_WORK/bin/stub-lib.sh"
out=""; mt=""; sl=""; st=""; resume=0; url=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o|--output) out="$2"; shift ;;
    --max-time) mt="$2"; shift ;;
    --speed-limit) sl="$2"; shift ;;
    --speed-time) st="$2"; shift ;;
    -C|--continue-at) resume=1; shift ;;
    -*) ;;
    *) url="$1" ;;
  esac
  shift
done
emit() { if [ -n "$out" ]; then cat > "$out"; else cat; fi; }
case "$url" in *\?*+*) echo "$url" >> "$W/r5"; exit 3 ;; esac
case "$url" in
  */builds) kind=builds ;;
  *\?ws.op=getFileUrls) kind=files ;;
  */+files/*) kind=fetch ;;
  *) echo "curl stub: unexpected URL" >&2; exit 6 ;;
esac
echo "$(seq_next)|$kind|$url|$mt|$sl|$st|$resume|$out" >> "$W/curl.log"
if [ "$kind" != fetch ]; then
  clock_add "${STUB_API_COST:-0}"
  [ -n "${STUB_API_DELAY:-}" ] && /bin/sleep "$STUB_API_DELAY"
  [ "${STUB_API_FAIL:-}" = "$kind" ] && { echo "curl: (22) The requested URL returned error: 503" >&2; exit 22; }
  [ "${STUB_API_BODY:-}" = html ] && { echo '<html>Launchpad is down</html>' | emit; exit 0; }
fi
case "$kind" in
  builds)
    name="$(basename "$(dirname "$url")")"; base="${url%/builds}"
    while IFS='|' read -r a s d k; do
      jq -cn --arg a "$a" --arg s "$s" --arg d "$d" --arg l "$base/+build/$k" \
        '{arch_tag: $a, buildstate: $s, datebuilt: (if $d == "" then null else $d end), self_link: $l}'
    done < "$W/lp/$name.builds" | jq -cs '{total_size: length, start: 0, entries: .}' | emit ;;
  files)
    b="${url%\?ws.op=getFileUrls}"; k="${b##*/+build/}"; name="$(basename "$(dirname "$(dirname "$b")")")"
    a="$(awk -F'|' -v k="$k" '$4 == k {print $1}' "$W/lp/$name.builds")"
    fn_var="STUB_FILENAME_$a"; fn="${!fn_var:-frigate_0.18.2_${a}.snap}"
    web="https://launchpad.net/~owner/project/+snap/$name/+build/$k/+files"
    if [ -n "${STUB_FILES_NOSNAP:-}" ]; then jq -cn --arg l "$web/buildlog_snap_ubuntu_${a}.txt.gz" '[$l]' | emit
    else jq -cn --arg l "$web/buildlog_snap_ubuntu_${a}.txt.gz" --arg u "$web/$fn" '[$l, $u]' | emit; fi ;;
  fetch)
    k="${url##*/+build/}"; k="${k%%/*}"; name="${url%/+build/*}"; name="${name##*/}"
    a="$(awk -F'|' -v k="$k" '$4 == k {print $1}' "$W/lp/$name.builds")"
    ( flock 9; echo $(( $(cat "$W/curl.active" 2>/dev/null || echo 0) + 1 )) > "$W/curl.active" ) 9>"$W/curl.active.lock"
    echo "$(seq_next)|start|$a" >> "$W/curl.log"
    plan_var="STUB_FETCH_$a"; IFS=',' read -ra outcomes <<< "${!plan_var:-ok}"
    try=$(( $(cat "$W/fetch.$a.n" 2>/dev/null || echo 0) + 1 )); echo "$try" > "$W/fetch.$a.n"
    o="${outcomes[$(( try <= ${#outcomes[@]} ? try - 1 : ${#outcomes[@]} - 1 ))]}"
    /bin/sleep "${STUB_FETCH_REAL:-0}"
    clock_add "${STUB_FETCH_COST:-0}"
    case "$o" in
      ok)      printf 'FETCHED %s' "$a" | emit; rc=0 ;;
      corrupt) printf 'CORRUPT body' | emit; rc=0 ;;
      cut)     printf 'PARTIAL CORRUPT' | emit; echo "curl: (18) end of response with 977 bytes missing" >&2; rc=18 ;;
      stall)   printf 'PARTIAL CORRUPT' | emit; echo "curl: (28) Operation too slow" >&2; rc=28 ;;
    esac
    echo "$(seq_next)|end|$a" >> "$W/curl.log"
    ( flock 9; echo $(( $(cat "$W/curl.active") - 1 )) > "$W/curl.active" ) 9>"$W/curl.active.lock"
    exit "$rc" ;;
esac
EOF
```

Add beside the other helpers:

```bash
log_n()    { local n; n="$(grep -c -- "$2" "$1/curl.log" 2>/dev/null)"; echo "${n:-0}"; }       # work, pattern: 0 when there is no curl.log
curl_n()   { log_n "$1" "^[0-9]*|$2|"; }                                                          # work, kind
curl_f()   { grep "^[0-9]*|$2|" "$1/curl.log" 2>/dev/null | sed -n "${3}p" | cut -d'|' -f"$4"; } # work, kind, nth, field
no_token() { printf '%s\n' "$1" | grep -c SECRET-TOKEN; }                                          # output
token_files() { grep -rl SECRET-TOKEN "$1" 2>/dev/null | grep -v -e '/sclog/' -e '/bin/' | wc -l | tr -d ' '; }   # work: not the stubs' own source (bin/) or the stub's log (sclog/)
```

*(plan rev 2)* `token_files` skips `$work/bin/`: the `snapcraft-lp` stub's source holds the literal token (and from Task 8 so does `snapcraft-python`'s), so counting it would keep "no file has the token" red on every script. It still counts a copy anywhere else: in the script's temp dir, `./` or `$work/home`. `log_n` is the guarded count every `curl.log` check uses: a raw `grep -c` on a missing file prints nothing, not `0`. `curl_n` goes through it too; its first form printed `0` twice when the file existed with no match.

- [ ] **Step 2: Write the failing checks**

```bash
# --- D4 (cases 6a, 15): the path comes from the log file, else from either console line; the API
#     calls are bounded by min(60, budget left) (D4.3); nothing printed or stored holds the token
#     (case 10); no bare "+" in a query (R5) ---
for src in log to mp to,mp; do
  work="$(setup lp)"
  out="$(run "$work" amd64,arm64 STUB_PATH_IN="$src" STUB_DL_SECS=0 STUB_CUT_FIRST=0)"
  check "path from $src: /builds of this attempt's recipe" \
    "https://api.launchpad.net/devel/~owner/project/+snap/snapcraft-frigate-$(field "$work" 1 2)/builds" "$(curl_f "$work" builds 1 3)"
  check "path from $src: both archs resolved"         "1" "$(printf '%s\n' "$out" | grep -cx 'artifact URLs resolved for: amd64 arm64')"
  check "path from $src: API --max-time 60"           "60 60" "$(curl_f "$work" builds 1 4) $(curl_f "$work" files 1 4)"
  check "path from $src: no output line has the token" "0" "$(no_token "$out")"
  check "path from $src: no file has the token"       "0" "$(token_files "$work")"
  check "path from $src: no bare + in a query (R5)"   "absent" "$( [ -e "$work/r5" ] && echo present || echo absent )"
  rm -rf "$work"
done

# --- D3 (case 6b): no path anywhere: a warning, no API call, snapcraft downloads as today ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_PATH_IN=none STUB_DL_SECS=0)"
check "no path: warns, snapcraft fetches" "1" "$(warned "$out" "could not resolve the artifact URLs (no build path in snapcraft's output); snapcraft fetches them")"
check "no path: no API call"              "0" "$(curl_n "$work" builds)"
check "no path: today's result"           "snaps=2 2" "$(snaps_line "$out") $(calls "$work")"
rm -rf "$work"

# --- D4.3 (case 7): /builds fails 3 times: a warning and the fallback ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_API_FAIL=builds STUB_DL_SECS=0 STUB_CUT_FIRST=0)"
check "API error: 3 tries"     "3" "$(curl_n "$work" builds)"
check "API error: warns"       "1" "$(warned "$out" "could not resolve the artifact URLs (the Launchpad API did not answer); snapcraft fetches them")"
rm -rf "$work"

# --- Review Focus 1: a 200 that is not JSON is a fallback, not a crash ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_API_BODY=html STUB_DL_SECS=0 STUB_CUT_FIRST=0)"
check "not JSON: fallback warning" "1" "$(warned "$out" "could not resolve the artifact URLs (the Launchpad API's answer was not the expected JSON); snapcraft fetches them")"
check "not JSON: still completes"  "snaps=2" "$(snaps_line "$out")"
rm -rf "$work"

# --- Review Focus 3: getFileUrls lists no .snap: nothing to fetch, fallback ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_FILES_NOSNAP=1 STUB_DL_SECS=0 STUB_CUT_FIRST=0)"
check "no .snap URL: fallback warning" "1" "$(warned "$out" "could not resolve the artifact URLs (Launchpad lists no built artifact for this attempt); snapcraft fetches them")"
rm -rf "$work"

# --- D4.2 (case 16): two successful builds of arm64: the newer datebuilt is used ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_DUP_BUILD=arm64 STUB_DL_SECS=0 STUB_CUT_FIRST=0)"
check "two builds: the newer one's files" "1 0" "$(log_n "$work" '/+build/11?ws.op=getFileUrls') $(log_n "$work" '/+build/19?ws.op=getFileUrls')"   # plan rev 2: log_n
rm -rf "$work"

# --- D4.2 (case 5, API side): a build that failed is never resolved ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_STOPPED_ARCH=amd64 STUB_DL_SECS=0 STUB_CUT_FIRST=0)"
check "Stopped amd64: only arm64 resolved" "1" "$(printf '%s\n' "$out" | grep -cx 'artifact URLs resolved for: arm64')"
check "Stopped amd64: no getFileUrls for it" "0" "$(log_n "$work" '/+build/10?ws.op=getFileUrls')"   # plan rev 2: log_n
rm -rf "$work"

# --- D4.3 (case 18): 30 s of budget left: the API calls get --max-time 30; 0 left: none ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 BUILD_BUDGET=1000 STUB_COST=970 STUB_DL_SECS=0 STUB_CUT_FIRST=0)"
check "30 s left: API --max-time 30" "30 30" "$(curl_f "$work" builds 1 4) $(curl_f "$work" files 1 4)"
rm -rf "$work"
work="$(setup lp)"
out="$(run "$work" amd64,arm64 BUILD_BUDGET=1000 STUB_COST=1000 STUB_DL_SECS=0 STUB_CUT_FIRST=0)"
check "0 s left: no API call"  "0" "$(curl_n "$work" builds)"
check "0 s left: says why"     "1" "$(warned "$out" "could not resolve the artifact URLs (the budget is used up); snapcraft fetches them")"
rm -rf "$work"
```

- [ ] **Step 3: Run it red**

Run: `. /tmp/claude-1000/w29-env.sh; SUITE`. Expected FAILs, because the script has no `on_fetching` yet: every `path from …: /builds …` (actual empty), `… both archs resolved` (0), `… API --max-time 60`, `no path: warns`, `API error: 3 tries` (0), `API error: warns`, `not JSON: fallback warning`, `no .snap URL: fallback warning`, `two builds: …` (`0 0`), both `Stopped amd64: …` checks except "no getFileUrls" (which passes vacuously), `30 s left: …` and `0 s left: says why`. The token, file and R5 checks pass already (nothing is called). *(plan rev 2)* These actuals hold because every `curl.log` count goes through `log_n`: before this task no `curl.log` exists, and `log_n` reads that as `0`. The file check passes because `token_files` skips the stubs in `bin/` and the stub's log in `sclog/`.

- [ ] **Step 4: Implement**

After the `int_or_default` block:

```bash
# The snap's name: the artifacts are <name>_<version>_<arch>.snap (D5), the build ids
# snapcraft-<name>-<32 hex> (D15).
snap_name="$(sed -n 's/^name:[[:space:]]*\([a-z0-9-]\{1,40\}\)[[:space:]]*$/\1/p' snap/snapcraft.yaml 2>/dev/null | head -n1)"
LP_API=https://api.launchpad.net/devel
```

After `timeout_archs`:

```bash
# D4.1: this attempt's build path, ~<owner>/<project>/+git/snapcraft-<...>. It comes from the log
# file snapcraft names on the console (its "Using https url for public repository:" debug line),
# else from git's "To https://git.launchpad.net/..." line or Launchpad's merge-proposal hint.
# Only the path is printed. The matched line is never printed, logged or stored, because its
# netloc holds a git access token (D19), and the pattern cannot match ":" or "@".
BUILD_PATH_RE='~[A-Za-z0-9.+_-]+/[A-Za-z0-9.+_-]+/\+git/snapcraft-[A-Za-z0-9.+_-]+'
build_path() {
    local f p=""
    f="$(sed -n "s/.*Logging execution to '\([^']*\)'.*/\1/p" "$1" | tail -n1)"
    if [ -n "$f" ] && [ -f "$f" ]; then
        p="$(grep -F 'Using https url for public repository:' "$f" | grep -oE "path='/${BUILD_PATH_RE}'" | tail -n1)"   # N11
        p="${p#path=\'/}"; p="${p%\'}"
    fi
    [ -n "$p" ] || p="$(grep -oE "(To https://git\.launchpad\.net/|https://code\.launchpad\.net/)${BUILD_PATH_RE}" "$1" \
        | tail -n1 | sed -E 's#^(To https://git\.launchpad\.net/|https://code\.launchpad\.net/)##')"
    printf '%s' "$p"
}

# D4.3: GET $1 into the file $2: at most 3 tries, each with --max-time min(60, budget left),
# none with less than 1 s left. curl's own messages go to a temp file, not the job log.
api_get() {
    local k left
    for k in 1 2 3; do
        left="$(budget_left)"
        [ "$left" -ge 1 ] || { resolve_why="the budget is used up"; return 1; }
        curl --fail --silent --show-error --max-time "$(( left < 60 ? left : 60 ))" -o "$2" "$1" 2>>"$TMPD/curl.err" && return 0   # N19
    done
    resolve_why="the Launchpad API did not answer"
    return 1
}

# D4.2: for each arch of this attempt, the newest "Successfully built" build of its recipe
# (~<owner>/<project>/+snap/<build-name>: the git path with +git -> +snap), and that build's .snap
# URL, written to $TMPD/url.<arch>. Returns 1 with resolve_why set if no URL was found.
resolve_urls() {
    local a self n=0 req
    IFS=',' read -ra req <<< "$build_for"
    rm -f "$TMPD"/url.*
    api_get "${LP_API}/${1/+git/+snap}/builds" "$TMPD/builds.json" || return 1
    jq -e '.entries | type == "array"' "$TMPD/builds.json" >/dev/null 2>&1 \
        || { resolve_why="the Launchpad API's answer was not the expected JSON"; return 1; }
    for a in "${req[@]}"; do
        self="$(jq -r --arg a "$a" '[.entries[] | select(.arch_tag == $a and .buildstate == "Successfully built")] | sort_by(.datebuilt // "") | last | .self_link // empty' "$TMPD/builds.json")"   # N10 N18
        [ -n "$self" ] || continue
        api_get "${self}?ws.op=getFileUrls" "$TMPD/files.json" || return 1
        jq -r 'if type == "array" then [.[] | strings | select(endswith(".snap"))] | first // empty else empty end' \
            "$TMPD/files.json" > "$TMPD/url.$a" 2>/dev/null
        if [ -s "$TMPD/url.$a" ]; then n=$((n + 1)); else rm -f "$TMPD/url.$a"; fi
    done
    [ "$n" -gt 0 ] || { resolve_why="Launchpad lists no built artifact for this attempt"; return 1; }
}

resolved_archs() { local a out=() req; IFS=',' read -ra req <<< "$build_for"; for a in "${req[@]}"; do [ -s "$TMPD/url.$a" ] && out+=("$a"); done; echo "${out[*]}"; }

# D2/D3: at "Fetching build artifacts..." find the artifact URLs. Only with URLs in hand is
# snapcraft stopped and the fetch done here (Task 4). Otherwise snapcraft downloads as before,
# bounded by D6.
on_fetching() {
    local why=""
    path="$(build_path "$LOG")"
    if [ -z "$path" ]; then why="no build path in snapcraft's output"
    elif [ -z "$snap_name" ]; then why="no name: in snap/snapcraft.yaml"
    elif ! command -v curl >/dev/null 2>&1 || ! command -v jq >/dev/null 2>&1; then why="curl or jq is missing"
    elif ! resolve_urls "$path"; then why="$resolve_why"
    fi
    if [ -n "$why" ]; then
        echo "::warning::could not resolve the artifact URLs (${why}); snapcraft fetches them"
        return 0
    fi
    echo "artifact URLs resolved for: $(resolved_archs)"
}
```

In the read loop, after the two `printf` lines:

```bash
        if [ "$fetching" -eq 0 ] && [[ "$line" == *"Fetching build artifacts..."* ]]; then
            fetching=1
            on_fetching </dev/null   # nothing in it may read snapcraft's output from our stdin
        fi
```

- [ ] **Step 5: Run it green**

Run: `. /tmp/claude-1000/w29-env.sh; SUITE`, then M-pattern uniqueness. Expected: all pass. `build_path`'s `tail -n1` lines carry no `| tr -d`, so M13 still edits `rebuild_archs`.

- [ ] **Step 6: Mutants**

```bash
mutate "N10 fetch failed builds too"       's/ and \.buildstate == "Successfully built"//'
mutate "N11 print the matched push-URL line" "s/grep -F 'Using https url for public repository:' \"\\\$f\" \\|/grep -F 'Using https url for public repository:' \"\\\$f\" | tee \\/dev\\/stderr |/"
mutate "N18 the oldest of two builds"      's/\| sort_by\(\.datebuilt \/\/ ""\) \| last \|/| sort_by(.datebuilt \/\/ "") | first |/'
mutate "N19 API calls with a fixed 60 s"   's/--max-time "\$\(\( left < 60 \? left : 60 \)\)"/--max-time 60/'
```

(N11's substitution is in double quotes because it contains single quotes. After applying it, `diff` the copy against the original once by hand to see that only that line changed.)

Run: `. /tmp/claude-1000/w29-env.sh; for m in N10 N11 N18 N19; do ONLY=$m bash .github/scripts/remote-build.mutate.sh; done`. Expected: each `killed`. N10 turns `Stopped amd64: …` red, N11 the `no output line has the token` checks, N18 `two builds`, and N19 `30 s left`. Then MUTATE: `All mutants killed.`

- [ ] **Step 7: Lint and commit**

```bash
. /tmp/claude-1000/w29-env.sh   # plan rev 2: the shared functions, TMPDIR and PATH
LINT
git add .github/scripts/remote-build.sh .github/scripts/remote-build.test.sh .github/scripts/remote-build.mutate.sh
git commit -m "feat: resolve the artifact URLs from snapcraft's build path via Launchpad's anonymous API; fall back with a warning (W-29 T3, D3/D4/D19)"
```

---
### Task 4: Stop snapcraft's group once the URLs are in hand; fetch in parallel; move into place only after it is gone (D2, D3, D3a, D5)

**Files:**
- Modify: `.github/scripts/remote-build.sh` (`stop_group`, `fetch_arch` with one try for now, `fetch_missing`, `place` with no name check for now, the end of `on_fetching`)
- Modify: `.github/scripts/remote-build.test.sh` (the `mv` stub; `written_after_mv`; cases 1, 8, 11, 13, 14; "not stopped" in case 6b)
- Modify: `.github/scripts/remote-build.mutate.sh` (N1, N2, N3, N4, N8, N9, N14, N15, N16)

**Interfaces:**
- Consumes: `resolve_urls` and `$TMPD/url.<arch>` (Task 3); `sc_pid`, `stopped`, `nap`, `budget_left` (Task 2).
- Produces:
  - `stop_group <pgid>`: returns 0 once the group is gone, or 1 if it outlived KILL by 30 s;
  - `fetch_arch <arch> <url> <dest>`: returns 0 iff a fetched file is at `<dest>` (Task 5 gives it retries and validation);
  - `fetch_missing`: fetches each arch of `build_for` that has a URL and is not in `./` after the stop and the prune;
  - `place <arch> <url>`: moves `$TMPD/fetch.<arch>` to `./<file name>` (Task 5 checks the name);
  - the line `fetch <arch> try <k>/<n>: ok in <s>s (<bytes> bytes)`, or `… failed: curl exit <c>`.

- [ ] **Step 1: The mv stub and its helper**

```bash
  cat > "$bin/mv" <<'EOF'
#!/usr/bin/env bash
# mv stub (W-29): moves, then logs "<seq>|mv|<target's base name>" in $W/writes, so a test can see
# whether snapcraft's stub wrote to a file after the script moved it into place.
. "$STUB_WORK/bin/stub-lib.sh"
/bin/mv "$@" || exit
for last; do :; done
echo "$(seq_next)|mv|$(basename "$last")" >> "$W/writes"
EOF
```

(`chmod +x`.) Helpers:

```bash
written_after_mv() { # work -> number of stub writes to a file after the script's mv of that file
  [ -f "$1/writes" ] || { echo 0; return; }
  awk -F'|' '$2 == "mv" {mv[$3] = $1 + 0} $2 == "write" {s[NR] = $1 + 0; f[NR] = $3}
             END {n = 0; for (i in s) if ((f[i] in mv) && s[i] > mv[f[i]]) n++; print n}' "$1/writes"
}
content() { cat "$1/proj/frigate_0.18.2_$2.snap" 2>/dev/null; }   # work, arch
```

- [ ] **Step 2: Write the failing checks**

Add to the case-6b block (Task 3): `check "no path: snapcraft not stopped" "absent" "$( [ -e "$work/stopped" ] && echo present || echo absent )"`. Then:

```bash
# --- D2/D3/D3a/D5 (case 1): both built; snapcraft is stopped at Fetching; both archs fetched by
#     curl into the temp dir with the stall limit and the budget left, then moved into place ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64)"
check "case 1: 1 snapcraft call"                    "1"        "$(calls "$work")"
check "case 1: snapcraft stopped by TERM"           "TERM n=1" "$(stopped_by "$work")"
check "case 1: its download did not end by itself"  "absent"   "$( [ -e "$work/selfend" ] && echo present || echo absent )"
check "case 1: amd64 fetched"  "1" "$(printf '%s\n' "$out" | grep -c '^fetch amd64 try 1/3: ok in [0-9]*s ([0-9]* bytes)$')"
check "case 1: arm64 fetched"  "1" "$(printf '%s\n' "$out" | grep -c '^fetch arm64 try 1/3: ok in [0-9]*s ([0-9]* bytes)$')"
check "case 1: the files are the fetched ones"      "FETCHED amd64|FETCHED arm64" "$(content "$work" amd64)|$(content "$work" arm64)"
check "case 1: no stub write after the mv"          "0"        "$(written_after_mv "$work")"
check "case 1: 2 valid snaps, no rebuild"           "snaps=2 0" "$(snaps_line "$out") $(printf '%s\n' "$out" | grep -c 'not rebuilding\|new remote build')"
check "case 1: stall limit 10240 B/s for 300 s"     "10240 300 10240 300" "$(curl_f "$work" fetch 1 5) $(curl_f "$work" fetch 1 6) $(curl_f "$work" fetch 2 5) $(curl_f "$work" fetch 2 6)"
check "case 1: --max-time is the budget left"       "15540 15540" "$(curl_f "$work" fetch 1 4) $(curl_f "$work" fetch 2 4)"
check "case 1: no resume (-C)"                      "0 0"      "$(curl_f "$work" fetch 1 7) $(curl_f "$work" fetch 2 7)"
check "case 1: fetched into the script's temp dir"  "2" "$(grep '^[0-9]*|fetch|' "$work/curl.log" | cut -d'|' -f8 | grep -cE "^$work/remote-build-tmp\.[^/]+/fetch\.(amd64|arm64)$")"
check "case 1: no stray file at any call"           "0"        "$(strays "$work")"
check "case 1: no temp files left behind"           "0"        "$(find "$work" -maxdepth 1 -name 'remote-build-*' | wc -l | tr -d ' ')"
check "case 1: no output line has the token"        "0"        "$(no_token "$out")"
rm -rf "$work"

# --- case 8: snapcraft fetched everything before the stop: nothing signalled, nothing re-fetched ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_DL_SECS=0 STUB_CUT_FIRST=0 STUB_API_DELAY=0.5)"
check "case 8: snapcraft not signalled" "absent"    "$( [ -e "$work/stopped" ] && echo present || echo absent )"
check "case 8: nothing fetched"         "0"         "$(grep -c '|start|' "$work/curl.log")"
check "case 8: 2 valid snaps, 1 call"   "snaps=2 1" "$(snaps_line "$out") $(calls "$work")"
rm -rf "$work"

# --- case 14: snapcraft exits by itself with amd64 cut, after the URLs were resolved: the script
#     fetches only amd64, with no rebuild ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_DL_SECS=0 STUB_CUT_FIRST=1 STUB_API_DELAY=0.5)"
check "case 14: only amd64 fetched"      "1 0"       "$(grep -c '|start|amd64$' "$work/curl.log") $(grep -c '|start|arm64$' "$work/curl.log")"
check "case 14: amd64 is the fetched one" "FETCHED amd64" "$(content "$work" amd64)"
check "case 14: 2 valid snaps, 1 call"   "snaps=2 1" "$(snaps_line "$out") $(calls "$work")"
rm -rf "$work"

# --- D5 (case 11): the fetches run in parallel ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_FETCH_REAL=1)"
check "case 11: the second fetch starts before the first ends" "start start" \
  "$(grep -E '^[0-9]+\|(start|end)\|' "$work/curl.log" | sort -t'|' -k1,1n | head -2 | cut -d'|' -f2 | tr '\n' ' ' | sed 's/ $//')"
rm -rf "$work"

# --- D3a (case 13): a snapcraft that ignores TERM is KILLed after STOP_GRACE, and nothing is
#     moved into ./ before its whole group is gone ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_IGNORE_TERM=1 STOP_GRACE=1)"
check "case 13: it got TERM (and ignored it)"   "TERM n=1" "$(stopped_by "$work")"
check "case 13: KILLed, not run to its end"     "absent"   "$( [ -e "$work/selfend" ] && echo present || echo absent )"
check "case 13: the files are the fetched ones" "FETCHED amd64|FETCHED arm64" "$(content "$work" amd64)|$(content "$work" arm64)"
check "case 13: no stub write after the mv"     "0"        "$(written_after_mv "$work")"
check "case 13: 2 valid snaps"                  "snaps=2"  "$(snaps_line "$out")"
rm -rf "$work"
```

- [ ] **Step 3: Run it red**

Run: `. /tmp/claude-1000/w29-env.sh; SUITE`. Expected FAILs, because the script resolves but never stops or fetches: every `case 1:` check except `no stray`, `no temp files` and `no token` (snapcraft runs its 8 s download, cuts amd64 and is rebuilt); `case 8: nothing fetched` passes but `case 14: only amd64 fetched` fails (`0 0`); `case 11` (empty); `case 13: …` (the stub runs to its end). `no path: snapcraft not stopped` passes.

- [ ] **Step 4: Implement**

After `on_fetching`'s helpers, add:

```bash
# D3a: stop snapcraft's process group by its id (from setsid), never anything matched by name: TERM;
# up to STOP_GRACE s for the group to empty; KILL; then wait until no process of it is left (at
# most 30 s). 0 iff the group is gone. Only then may a fetched file be moved into ./, because
# snapcraft opens every ./<name>_<arch>.snap with "wb" and would truncate it.
stop_group() {
    local target="-$1" i   # N16 the group, not one PID
    kill -TERM -- "$target" 2>/dev/null || return 0
    for ((i = 0; i < STOP_GRACE * 10; i++)); do
        kill -0 -- "$target" 2>/dev/null || return 0
        nap 0.1
    done
    kill -KILL -- "$target" 2>/dev/null   # N15 KILL after the grace
    for ((i = 0; i < 300; i++)); do
        kill -0 -- "$target" 2>/dev/null || return 0
        nap 0.1
    done
    echo "::warning::snapcraft's process group outlived KILL by 30 s; nothing fetched is moved into place"
    return 1
}

# D5: fetch arch $1 from URL $2 into $3 (in the temp dir). Task 5 adds the tries and validation.
fetch_arch() {
    local a="$1" url="$2" dest="$3" k=1 c t0 left
    left="$(budget_left)"
    t0="$(date +%s)"
    curl --fail --location --silent --show-error --speed-limit "$FETCH_STALL_RATE" --speed-time "$FETCH_STALL_SECS" \
        --max-time "$left" -o "$dest" "$url" 2>>"$TMPD/curl.err"   # N4 N5 N9
    c=$?
    if [ "$c" -eq 0 ]; then
        echo "fetch ${a} try ${k}/${FETCH_ATTEMPTS}: ok in $(( $(date +%s) - t0 ))s ($(wc -c < "$dest" | tr -d ' ') bytes)"
        return 0
    fi
    echo "fetch ${a} try ${k}/${FETCH_ATTEMPTS}: failed: curl exit ${c}"
    rm -f "$dest"
    return 1
}

# D5: one curl per arch still missing after the stop (and the prune), all at once; then each
# fetched file goes into ./. snapcraft's group is gone by now (D3a).
fetch_missing() {
    local a pids=() req
    IFS=',' read -ra req <<< "$build_for"
    for a in "${req[@]}"; do
        have_arch "$a" && continue
        [ -s "$TMPD/url.$a" ] || continue
        fetch_arch "$a" "$(cat "$TMPD/url.$a")" "$TMPD/fetch.$a" &   # N3 parallel
        pids+=("$!")
    done
    [ "${#pids[@]}" -eq 0 ] || wait "${pids[@]}"
    for a in "${req[@]}"; do
        if [ -s "$TMPD/fetch.$a" ]; then place "$a" "$(cat "$TMPD/url.$a")"; fi
    done
}

# Move the fetched file for arch $1 (URL $2) into ./ under the URL's file name. Task 5 checks the name.
place() {
    local name="${2##*/}"
    rm -f "./$name"
    mv "$TMPD/fetch.$1" "./$name"
}
```

At the end of `on_fetching`, after the `artifact URLs resolved for:` line:

```bash
    stopped=1
    if ! stop_group "$sc_pid"; then return 0; fi   # N1: the group must be gone before any mv (D3a)
    prune_corrupt   # D3a: drop what the stopped snapcraft left half-written
    fetch_missing
```

`stopped=1` is set before the stop: D7 treats the attempt as stopped even when snapcraft had already exited on its own.

- [ ] **Step 5: Run it green**

Run: `. /tmp/claude-1000/w29-env.sh; SUITE`, then M-pattern uniqueness. Expected: all pass (the new `prune_corrupt` call carries a comment, so M4 still edits the loop's own call). The `cut`-mode cases of W-24 are unchanged, because their stub prints no path.

- [ ] **Step 6: Mutants**

```bash
mutate "N1 never stop snapcraft"          's/    if ! stop_group "\$sc_pid"; then return 0; fi   # N1[^\n]*/    :   # N1/'
mutate "N2 stop before the URLs are resolved" 's/(on_fetching\(\) \{\n)/$1    stop_group "\$sc_pid"\n/'
mutate "N3 serial fetch"                  's/(fetch_arch "\$a" "\$\(cat "\$TMPD\/url\.\$a"\)" "\$TMPD\/fetch\.\$a") &   # N3/$1   # N3/'
mutate "N4 no stall limit"                's/ --speed-limit "\$FETCH_STALL_RATE" --speed-time "\$FETCH_STALL_SECS"//'
mutate "N8 download into the project dir" 's/TMPD="\$\(mktemp -d "\$\{TMPDIR:-\/tmp\}\/remote-build-tmp\.XXXXXX"\)"   # N8/TMPD="\$(mktemp -d ".\/remote-build-tmp.XXXXXX")"   # N8/'
mutate "N9 resume with -C -"              's/-o "\$dest" "\$url"/-C - -o "\$dest" "\$url"/'
mutate "N14 fetch and mv before the stop" 's/    if ! stop_group "\$sc_pid"; then return 0; fi   # N1[^\n]*\n    prune_corrupt   # D3a[^\n]*\n    fetch_missing\n/    fetch_missing\n    stop_group "\$sc_pid"\n/'
mutate "N15 TERM only, no KILL"           's/\n    kill -KILL -- "\$target" 2>\/dev\/null   # N15[^\n]*//'
mutate "N16 signal the PID, not the group" 's/local target="-\$1" i   # N16/local target="\$1" i   # N16/'
```

Run: `. /tmp/claude-1000/w29-env.sh; for m in N1 N2 N3 N4 N8 N9 N14 N15 N16; do ONLY=$m bash .github/scripts/remote-build.mutate.sh; done`. Expected: each `killed`. The checks that kill each one:
- N1: case 1's `stopped` and `files are the fetched ones`.
- N2: `no path: snapcraft not stopped`.
- N3: case 11.
- N4: case 1's stall limit.
- N8: case 1's `temp dir`.
- N9: case 1's `no resume`.
- N14: case 1's `files` and `no stub write after the mv`.
- N15: case 13's `KILLed, not run to its end`.
- N16: case 13's `no stub write after the mv` and `files`. The orphaned stub keeps writing; it ends by itself after 8 s.

Then MUTATE: `All mutants killed.`

- [ ] **Step 7: Lint and commit**

```bash
. /tmp/claude-1000/w29-env.sh   # plan rev 2: the shared functions, TMPDIR and PATH
LINT
git add .github/scripts/remote-build.sh .github/scripts/remote-build.test.sh .github/scripts/remote-build.mutate.sh
git commit -m "feat: stop snapcraft's process group once the URLs are in hand, fetch every arch in parallel, move into place only after the group is gone (W-29 T4, D2/D3/D3a/D5)"
```

---
### Task 5: Fetch tries, validation, the file-name check, the budget on each try, and the classification (D5, D6, D7)

**Files:**
- Modify: `.github/scripts/remote-build.sh` (`fetch_arch` with its tries; `place` with its name check)
- Modify: `.github/scripts/remote-build.test.sh` (cases 2, 3, 4, 5, 9a, 17)
- Modify: `.github/scripts/remote-build.mutate.sh` (N5, N6, N7, N17)

**Interfaces:**
- Consumes: `fetch_arch`, `place`, `fetch_missing` (Task 4); `snap_ok`, `snap_name`, `budget_left`.
- Produces: the final `fetch_arch <arch> <url> <dest>`, which returns 0 iff a valid snap is at `<dest>`. New lines: `fetch <arch> try <k>/<n>: failed: not a valid snap`, `fetch <arch> try <k>/<n>: not started, the budget is used up`, and `::warning::fetch <arch>: the artifact's file name is not <snap>_<version>_<arch>.snap; not used`.

**D7 needs no new code.** After the script's stop, `wait` returns 143 (TERM) or 137 (KILL); after `timeout`'s deadline it returns 124 or 137. None of these is 75, so such an attempt takes the existing non-75 path: `prune_corrupt`, then `rebuild_archs` from the last `Succeeded:` line. snapcraft's own exit 75 can only happen before `Fetching`, when nothing is stopped. Case 3 proves the path. The spec's mutant "first `Succeeded` line after a stop" is M13's edit (`tail -n1` → `head -n1` in `rebuild_archs`), so it is not added a second time; Step 6 shows that M13 turns case 3 red.

- [ ] **Step 1: Write the failing checks**

```bash
# --- D5 (case 2): a cut on try 1 is re-fetched on try 2, from byte 0, with no rebuild ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_FETCH_amd64=cut,ok)"
check "case 2: try 1 cut"                 "1" "$(printf '%s\n' "$out" | grep -cx 'fetch amd64 try 1/3: failed: curl exit 18')"
check "case 2: try 2 ok"                  "1" "$(printf '%s\n' "$out" | grep -c '^fetch amd64 try 2/3: ok in ')"
check "case 2: 1 snapcraft call, 2 valid" "1 snaps=2" "$(calls "$work") $(snaps_line "$out")"
check "case 2: amd64 is the fetched one"  "FETCHED amd64" "$(content "$work" amd64)"
check "case 2: no try resumes (-C)"       "0" "$(grep '^[0-9]*|fetch|' "$work/curl.log" | cut -d'|' -f7 | grep -c 1)"
rm -rf "$work"

# --- D5/D7 (case 3): a stall on every try: 3 tries, then a new build of amd64 only (non-75 path,
#     the LAST Succeeded line), inside the budget ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 BUILD_BUDGET=18000 STUB_FETCH_amd64=stall,stall,stall,ok)"
check "case 3: 3 tries in attempt 1"          "3" "$(printf '%s\n' "$out" | grep -c '^fetch amd64 try [123]/3: failed: curl exit 28$')"
check "case 3: then a new build of amd64 only" "2 amd64" "$(calls "$work") $(field "$work" 2 3)"
check "case 3: call 2 has a new build id"     "differ" "$( [ "$(field "$work" 1 2)" != "$(field "$work" 2 2)" ] && echo differ || echo same )"
check "case 3: call 2 gets the budget left"   "17940" "$(field "$work" 2 5)"
check "case 3: 2 valid snaps"                 "snaps=2" "$(snaps_line "$out")"
rm -rf "$work"

# --- D5 (case 4): a body curl accepts but snap_ok refuses is never moved into place; re-fetched ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_FETCH_amd64=corrupt,ok)"
check "case 4: try 1 refused"             "1" "$(printf '%s\n' "$out" | grep -cx 'fetch amd64 try 1/3: failed: not a valid snap')"
check "case 4: amd64 is the second fetch" "FETCHED amd64" "$(content "$work" amd64)"
check "case 4: 1 snapcraft call, 2 valid" "1 snaps=2" "$(calls "$work") $(snaps_line "$out")"
rm -rf "$work"

# --- D4/D7 (case 5): amd64 Stopped on Launchpad, arm64 built: only arm64 fetched, amd64 never
#     rebuilt, exit 0 ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_STOPPED_ARCH=amd64)"
rc=$?
check "case 5: only arm64 fetched"        "0 1" "$(grep -c '|start|amd64$' "$work/curl.log") $(grep -c '|start|arm64$' "$work/curl.log")"
check "case 5: amd64 not rebuilt, exit 0" "1 0" "$(calls "$work") $rc"
check "case 5: 1 valid snap"              "snaps=1" "$(snaps_line "$out")"
check "case 5: says why"                  "1" "$(warned "$out" 'not rebuilding amd64: Launchpad did not report it Succeeded in attempt 1')"
rm -rf "$work"

# --- D6 (case 9a): each try's --max-time is the budget left; at 0 left no try starts ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 BUILD_BUDGET=1000 STUB_COST=900)"
check "case 9a: --max-time is the 100 s left" "100 100" "$(curl_f "$work" fetch 1 4) $(curl_f "$work" fetch 2 4)"
rm -rf "$work"
work="$(setup lp)"
# plan rev 2: amd64 alone. With two archs, arm64's parallel try also charges STUB_FETCH_COST and
# could use up the budget before amd64's try 1 starts.
out="$(run "$work" amd64 BUILD_BUDGET=1000 STUB_COST=900 STUB_FETCH_COST=200 STUB_FETCH_amd64=cut,ok)"
check "case 9a: no try with the budget used up" "1" "$(printf '%s\n' "$out" | grep -cx 'fetch amd64 try 2/3: not started, the budget is used up')"
check "case 9a: one amd64 try, no rebuild"      "1 1" "$(log_n "$work" '|start|amd64$') $(calls "$work")"
check "case 9a: the cut try is not kept"        "snaps=0" "$(snaps_line "$out")"
rm -rf "$work"

# --- D5 m4 (case 17): a file name from the network that is not <snap>_<version>_<arch>.snap is
#     refused; nothing is written outside the temp dir and ./frigate_*.snap ---
for bad in '..%2Fx.snap' 'frigate_1_arm64.snap'; do
  work="$(setup lp)"
  out="$(run "$work" amd64,arm64 STUB_FILENAME_amd64="$bad")"
  check "case 17 ($bad): refused with a warning" "yes" "$( [ "$(warned "$out" "fetch amd64: the artifact's file name is not <snap>_<version>_amd64.snap; not used")" -ge 1 ] && echo yes || echo no )"
  check "case 17 ($bad): nothing outside ./"     "absent" "$( [ -e "$work/x.snap" ] && echo present || echo absent )"
  check "case 17 ($bad): ./ holds only arm64"    "frigate_0.18.2_arm64.snap" "$(find "$work/proj" -path "$work/proj/.git" -prune -o -type f ! -name snapcraft.yaml -print | sed "s|^$work/proj/||" | sort | tr '\n' ' ' | sed 's/ $//')"
  check "case 17 ($bad): 1 valid snap"           "snaps=1" "$(snaps_line "$out")"
  rm -rf "$work"
done
```

- [ ] **Step 2: Run it red**

Run: `. /tmp/claude-1000/w29-env.sh; SUITE`. Expected FAILs, because Task 4's `fetch_arch` makes one try and does not validate, and `place` does not check:
- `case 2: try 2 ok` (0) and `1 snapcraft call, 2 valid` (`2 snaps=2`);
- `case 3: 3 tries in attempt 1` (1);
- `case 4: try 1 refused` (0) and `1 snapcraft call` (2);
- `case 9a: no try with the budget used up` (0);
- every `case 17` check except `nothing outside ./`, which passes for both names here: the undecoded first name lands as `./..%2Fx.snap`, inside `./`, and trips the stub's stray check.

Case 5 and the first case-9a check pass already. They stay as guards against N10 and N5.

- [ ] **Step 3: Implement**

Replace `fetch_arch` and `place`:

```bash
# D5: up to FETCH_ATTEMPTS tries, each from byte 0 (the librarian ignores ranges), each after
# RETRY_DELAY, bounded by the budget left and by the stall limit, and none with less than 1 s left.
# A try counts only if curl exits 0 and the file is a complete squashfs. 0 iff a valid snap is at $3.
fetch_arch() {
    local a="$1" url="$2" dest="$3" k c t0 left
    for ((k = 1; k <= FETCH_ATTEMPTS; k++)); do   # N6
        if [ "$k" -gt 1 ]; then sleep "$RETRY_DELAY"; fi
        left="$(budget_left)"
        [ "$left" -ge 1 ] || { echo "fetch ${a} try ${k}/${FETCH_ATTEMPTS}: not started, the budget is used up"; break; }
        t0="$(date +%s)"
        curl --fail --location --silent --show-error --speed-limit "$FETCH_STALL_RATE" --speed-time "$FETCH_STALL_SECS" \
            --max-time "$left" -o "$dest" "$url" 2>>"$TMPD/curl.err"   # N4 N5 N9
        c=$?
        if [ "$c" -eq 0 ] && snap_ok "$dest"; then   # N7
            echo "fetch ${a} try ${k}/${FETCH_ATTEMPTS}: ok in $(( $(date +%s) - t0 ))s ($(wc -c < "$dest" | tr -d ' ') bytes)"
            return 0
        fi
        if [ "$c" -eq 0 ]; then echo "fetch ${a} try ${k}/${FETCH_ATTEMPTS}: failed: not a valid snap"
        else echo "fetch ${a} try ${k}/${FETCH_ATTEMPTS}: failed: curl exit ${c}"; fi
        rm -f "$dest"
    done
    return 1
}

# D5 (m4): the file name is network data that becomes a path in ./. Take the URL's last segment,
# URL-decode it as snapcraft does, and use it only if it is <snap>_<version>_<arch>.snap for the
# arch fetched, with no "/". Otherwise the arch counts as not fetched.
place() {
    local a="$1" seg name
    seg="${2##*/}"
    name="$(printf '%b' "${seg//%/\\x}")"
    if [[ "$name" == */* ]] || ! [[ "$name" =~ ^${snap_name}_[A-Za-z0-9.+~_-]+_${a}\.snap$ ]]; then   # N17
        echo "::warning::fetch ${a}: the artifact's file name is not <snap>_<version>_${a}.snap; not used"
        rm -f "$TMPD/fetch.$a"
        return 1
    fi
    rm -f "./$name"
    mv "$TMPD/fetch.$a" "./$name"
}
```

The budget test is written `[ "$left" -ge 1 ] || …`, not `if [ "$left" -lt 1 ]; then`: that text belongs to M11b's attempt guard, and a function defined earlier in the file would take M11b's edit.

- [ ] **Step 4: Run it green**

Run: `. /tmp/claude-1000/w29-env.sh; SUITE`, then M-pattern uniqueness. Expected: all pass.

- [ ] **Step 5: Mutants**

```bash
mutate "N5 --max-time the whole budget"    's/--max-time "\$left" -o "\$dest"/--max-time "\$BUILD_BUDGET" -o "\$dest"/'
mutate "N6 one fetch try too many"         's/k <= FETCH_ATTEMPTS; k\+\+/k <= FETCH_ATTEMPTS + 1; k++/'
mutate "N7 skip snap_ok on a fetch"        's/if \[ "\$c" -eq 0 \] && snap_ok "\$dest"; then   # N7/if [ "\$c" -eq 0 ]; then   # N7/'
mutate "N17 skip the file-name check"      's/^    if [^\n]*   # N17$/    if false; then   # N17/m'
```

Run: `. /tmp/claude-1000/w29-env.sh; for m in N5 N6 N7 N17; do ONLY=$m bash .github/scripts/remote-build.mutate.sh; done`. Expected: each `killed`. N5 is killed by case 9a's `--max-time is the 100 s left`, N6 by `case 3: 3 tries`, N7 by `case 4: try 1 refused`, and N17 by case 17's `nothing outside ./` and `./ holds only arm64`.

- [ ] **Step 6: Show that M13 covers the "first Succeeded after a stop" mutant**

Run a copy of the script with M13's edit against the suite and keep its FAIL lines:

```bash
. /tmp/claude-1000/w29-env.sh   # plan rev 2: the shared functions, TMPDIR and PATH
cp .github/scripts/remote-build.sh "${TMPDIR:?}/m13.sh"
perl -0pi -e 's/tail -n1 \| tr -d/head -n1 | tr -d/' "${TMPDIR:?}/m13.sh"
RB="${TMPDIR:?}/m13.sh" bash .github/scripts/remote-build.test.sh | grep '^FAIL - case 3'
```

Expected: `FAIL - case 3: then a new build of amd64 only` (the first state line, `Building: amd64; Succeeded: arm64`, does not list amd64). Then MUTATE: `All mutants killed.`

- [ ] **Step 6b: Lint and commit**

```bash
. /tmp/claude-1000/w29-env.sh   # plan rev 2: the shared functions, TMPDIR and PATH
LINT
git add .github/scripts/remote-build.sh .github/scripts/remote-build.test.sh .github/scripts/remote-build.mutate.sh
git commit -m "feat: fetch tries from byte 0 inside the budget, validated by unsquashfs, file name checked before it becomes a path (W-29 T5, D5/D6/D7)"
```

---
### Task 6: `lp-cleanup.py attempt`: delete one attempt's recipe and repository by exact identity (D14, D15, D16, D19)

**Files:**
- Create: `.github/scripts/lp-cleanup.py`
- Create: `tests/test_lp_cleanup.py`
- Create: `.github/scripts/lp-cleanup.mutate.sh`

**Interfaces:**
- Produces, in the module:
  - `FINAL` (frozenset of the six final build states);
  - `name_re(snap) -> re.Pattern`;
  - `link_parts(link, kind) -> (owner, project, name) | None`, where kind is `"snap"` or `"git"`;
  - `status_of(exc) -> int | None` and `error_line(exc) -> str`;
  - `not_found(fn, *a, **kw)`: the call's value, or `None` on a 404;
  - `busy_state(recipe) -> str | None`;
  - `identity_refusal(me, owner, project, name, snap) -> "owner" | "project" | "name" | None`;
  - `recipe_refusal(recipe, me, project, name) -> "project" | "link" | None`;
  - `attempt(lp, path, snap) -> str`;
  - `login(credentials, cache_dir) -> Launchpad`;
  - `main(argv=None, login=login, now=None, out=print) -> int`.
- `attempt` prints exactly one line from a fixed vocabulary: `deleted`, `gone`, `busy <state>`, `refused owner|project|name|link`, `error http <nnn>` or `error <ExceptionClass>`. A missing launchpadlib prints `nolib` and exits 3. Task 8's script maps these lines to D17's log lines. Task 7 adds `sweep` to the same module.
- CLI: `lp-cleanup.py attempt --path <~o/p/+git/n> --snap-name <s> --credentials <file> --cache-dir <dir>`. `--cache-dir` carries out D16's R3: launchpadlib's cache goes into the script's temp dir.

- [ ] **Step 1: Write the failing tests**

`tests/test_lp_cleanup.py`. The fake carries only the fields the real API has: a recipe has **no `project_link`**, so reading one raises `AttributeError` (spec R2).

```python
"""Unit tests for .github/scripts/lp-cleanup.py (W-29 D14-D19). No network, no launchpadlib:
a fake Launchpad with only the fields the real API has. LP_CLEANUP=<path> tests a mutated copy."""
import datetime
import importlib.util
import os
import sys
import unittest
from types import SimpleNamespace

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.environ.get("LP_CLEANUP") or os.path.join(HERE, "..", ".github", "scripts", "lp-cleanup.py")
_spec = importlib.util.spec_from_file_location("lp_cleanup", PATH)
lpc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lpc)

API = "https://api.launchpad.net/devel"
ME = "ci-owner"
PROJ = f"{ME}-craft-remote-build"
HEX = "0123456789abcdef0123456789abcdef"
NAME = f"snapcraft-frigate-{HEX}"
PATH_OK = f"~{ME}/{PROJ}/+git/{NAME}"
NOW = datetime.datetime(2026, 12, 8, 12, 0, tzinfo=datetime.timezone.utc)
OLD = NOW - datetime.timedelta(hours=48)
YOUNG = NOW - datetime.timedelta(hours=2)
FINAL_STATES = ["Successfully built", "Failed to build"]
BUSY_STATES = ["Currently building", "Needs building", "Uploading build", "Gathering build output", "Cancelling build"]


class FakeHTTPError(Exception):
    """Like lazr.restfulclient's HTTPError: .response.status and a body in .content."""
    def __init__(self, status, body="SECRET-BODY"):
        super().__init__(f"HTTP Error {status}: {body}")
        self.response = SimpleNamespace(status=status)
        self.content = body


class Obj:
    """A recipe ("snap") or a git repository ("git"), with the real API's fields only."""
    def __init__(self, lp, kind, name, owner=ME, project=PROJ, created=OLD, builds=FINAL_STATES,
                 repo_link=None, fail=None, sticky=False):
        self._lp, self._kind, self._fail, self._sticky = lp, kind, fail, sticky
        self.self_link = f"{API}/~{owner}/{project}/+{kind}/{name}"
        self.name, self.date_created, self.owner_link = name, created, f"{API}/~{owner}"
        if kind == "snap":
            self.git_repository_link = repo_link or f"{API}/~{owner}/{project}/+git/{name}"
            self.git_repository_url, self.git_ref_link, self.git_path = None, None, "refs/heads/main"
            self.builds = [SimpleNamespace(buildstate=s) for s in builds]

    def lp_delete(self):
        self._lp.calls.append(("delete", self._kind, self.name))
        if self._fail:
            raise FakeHTTPError(self._fail)
        if not self._sticky:
            self._lp.store(self._kind).remove(self)


class FakeLP:
    """Paged listings read one page at a time from the live store (a delete while paging shifts
    the pages still to come, as offsets do); each page read is recorded as ("page", kind, pass, i)."""
    def __init__(self, page_size=2):
        self.me = SimpleNamespace(name=ME, self_link=f"{API}/~{ME}")
        self.calls, self.recipes, self.repos = [], [], []
        self.page_size, self.passes = page_size, {}
        self.repeat, self.hidden_in_pass = set(), {}
        self.get_error = None
        self.snaps = SimpleNamespace(getByName=self._get_recipe, findByOwner=lambda owner: self._paged("snap"))
        self.git_repositories = SimpleNamespace(getByPath=self._get_repo, getRepositories=lambda target: self._paged("git"))
        self.projects = {PROJ: SimpleNamespace(name=PROJ, self_link=f"{API}/{PROJ}")}

    def store(self, kind):
        return self.recipes if kind == "snap" else self.repos

    def recipe(self, name=NAME, **kw):
        o = Obj(self, "snap", name, **kw); self.recipes.append(o); return o

    def repo(self, name=NAME, **kw):
        o = Obj(self, "git", name, **kw); self.repos.append(o); return o

    def _get_recipe(self, owner, name):
        if self.get_error:
            raise self.get_error
        for r in self.recipes:
            if r.name == name and r.owner_link == owner.self_link:
                return r
        raise FakeHTTPError(404)

    def _get_repo(self, path):
        for g in self.repos:
            if g.self_link == f"{API}/{path}":
                return g
        return None

    def load(self, link):
        for o in self.recipes + self.repos:
            if o.self_link == link:
                return o
        raise FakeHTTPError(404)

    def _paged(self, kind):
        p = self.passes[kind] = self.passes.get(kind, 0) + 1
        hidden = self.hidden_in_pass.get((kind, p), set())
        def gen():
            i = 0
            while True:
                items = [o for o in self.store(kind) if o.name not in hidden]
                page = items[i * self.page_size:(i + 1) * self.page_size]
                if not page:
                    return
                self.calls.append(("page", kind, p, i))
                yield from page
                if i == 1:
                    yield from [o for o in items if o.name in self.repeat]   # listed a second time
                i += 1
        return gen()

    def deletes(self):
        return [c[1:] for c in self.calls if c[0] == "delete"]


def run_main(argv, lp=None, login_error=None):
    lines = []
    def login(credentials, cache_dir):
        if login_error:
            raise login_error
        return lp
    rc = lpc.main(argv, login=login, now=NOW, out=lines.append)
    return rc, lines


def attempt_argv(path=PATH_OK, snap="frigate"):
    return ["attempt", "--path", path, "--snap-name", snap, "--credentials", "/nonexistent/creds", "--cache-dir", "/nonexistent/cache"]


class Attempt(unittest.TestCase):
    def test_deletes_recipe_then_repository(self):
        lp = FakeLP(); lp.recipe(); lp.repo()
        self.assertEqual(lpc.attempt(lp, PATH_OK, "frigate"), "deleted")
        self.assertEqual(lp.deletes(), [("snap", NAME), ("git", NAME)])

    def test_refusals_delete_nothing(self):
        other_hex = f"snapcraft-other-{HEX}"
        cases = {
            f"~someone/someone-craft-remote-build/+git/{NAME}": "refused owner",
            f"~{ME}/elsewhere/+git/{NAME}": "refused project",
            f"~{ME}/{PROJ}/+git/{NAME}0": "refused name",
            f"~{ME}/{PROJ}/+git/{NAME}-extra": "refused name",
            f"~{ME}/{PROJ}/+git/snapcraft-frigate-0123": "refused name",
            f"~{ME}/{PROJ}/+git/{other_hex}": "refused name",
        }
        for path, want in cases.items():
            with self.subTest(path=path):
                lp = FakeLP(); lp.recipe(); lp.repo()
                self.assertEqual(lpc.attempt(lp, path, "frigate"), want)
                self.assertEqual(lp.deletes(), [])

    def test_refuses_a_recipe_linked_to_another_repository(self):
        lp = FakeLP(); lp.recipe(repo_link=f"{API}/~{ME}/{PROJ}/+git/snapcraft-frigate-{'f' * 32}"); lp.repo()
        self.assertEqual(lpc.attempt(lp, PATH_OK, "frigate"), "refused link")
        self.assertEqual(lp.deletes(), [])

    def test_refuses_a_recipe_whose_self_link_names_another_project(self):
        lp = FakeLP(); lp.recipe(project="elsewhere", repo_link=f"{API}/~{ME}/{PROJ}/+git/{NAME}"); lp.repo()
        self.assertEqual(lpc.attempt(lp, PATH_OK, "frigate"), "refused project")
        self.assertEqual(lp.deletes(), [])

    def test_nothing_deleted_while_a_build_is_not_final(self):
        for state in BUSY_STATES:
            with self.subTest(state=state):
                lp = FakeLP(); lp.recipe(builds=["Successfully built", state]); lp.repo()
                self.assertEqual(lpc.attempt(lp, PATH_OK, "frigate"), f"busy {state}")
                self.assertEqual(lp.deletes(), [])

    def test_already_gone(self):
        lp = FakeLP()
        self.assertEqual(lpc.attempt(lp, PATH_OK, "frigate"), "gone")

    def test_recipe_gone_repository_left_is_deleted(self):
        lp = FakeLP(); lp.repo()
        self.assertEqual(lpc.attempt(lp, PATH_OK, "frigate"), "deleted")
        self.assertEqual(lp.deletes(), [("git", NAME)])

    def test_http_error_prints_its_status_and_no_body(self):
        lp = FakeLP(); lp.recipe(); lp.repo(); lp.get_error = FakeHTTPError(500)
        rc, lines = run_main(attempt_argv(), lp)
        self.assertEqual((rc, lines), (0, ["error http 500"]))

    def test_other_error_prints_its_class_only(self):
        lp = FakeLP(); lp.recipe(); lp.repo(); lp.get_error = ValueError("SECRET-BODY")
        rc, lines = run_main(attempt_argv(), lp)
        self.assertEqual((rc, lines), (0, ["error ValueError"]))

    def test_no_launchpadlib(self):
        rc, lines = run_main(attempt_argv(), login_error=ImportError("No module named 'launchpadlib'"))
        self.assertEqual((rc, lines), (3, ["nolib"]))

    def test_login_failure_prints_a_fixed_line(self):
        rc, lines = run_main(attempt_argv(), login_error=FakeHTTPError(401, "SECRET-BODY"))
        self.assertEqual((rc, lines), (0, ["error http 401"]))

    def test_main_prints_one_line_and_never_the_owner(self):
        lp = FakeLP(); lp.recipe(); lp.repo()
        rc, lines = run_main(attempt_argv(), lp)
        self.assertEqual((rc, lines), (0, ["deleted"]))
        self.assertFalse(any(ME in line for line in lines))


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run it red**

Run: `. /tmp/claude-1000/w29-env.sh; HELPER`. Expected: `FileNotFoundError` from `exec_module` (the module does not exist), so every test errors.

- [ ] **Step 3: Implement `.github/scripts/lp-cleanup.py`**

The checks, the order and the output are the decisions here. They are given in full, with the marker comments the mutants anchor on:

```python
#!/usr/bin/env python3
"""lp-cleanup.py - delete snapcraft remote-build leftovers on Launchpad (W-29 D14-D19).

Run it with snapcraft's own Python, which has launchpadlib:
  "$SNAPCRAFT_PYTHON" -I lp-cleanup.py attempt --path ~<o>/<o>-craft-remote-build/+git/snapcraft-<snap>-<32 hex> \\
      --snap-name <snap> --credentials <file> --cache-dir <dir>
  "$SNAPCRAFT_PYTHON" -I lp-cleanup.py sweep --snap-name <snap> --min-age-hours 24 \\
      --credentials <file> --cache-dir <dir> [--delete]
It identifies the objects as snapcraft does: the recipe by snaps.getByName(owner=me, name), the
repository by git_repositories.getByPath(full path). It deletes the recipe first, as snapcraft's
cleanup() does. It prints only fixed lines: never a URL, an owner name, a repr, a request or a
body (D19). attempt prints one of: deleted | gone | busy <state> | refused <owner|project|name|link>
| error http <nnn> | error <ExceptionClass>. Exit 0, or 3 ("nolib") without launchpadlib.
"""
import argparse
import datetime
import re
import sys

FINAL = frozenset({"Successfully built", "Failed to build", "Failed to upload", "Chroot problem",
                   "Build for superseded Source", "Cancelled build"})   # craft-application BuildState.is_stopped
SEG = r"[A-Za-z0-9.+_-]+"
PATH_RE = re.compile(rf"^~({SEG})/({SEG})/\+git/({SEG})$")
LINK_RE = re.compile(rf"/~({SEG})/({SEG})/\+(snap|git)/({SEG})$")


def name_re(snap):
    return re.compile(rf"^snapcraft-{re.escape(snap)}-[0-9a-f]{{32}}$")   # H3


def link_parts(link, kind):
    m = LINK_RE.search(link or "")
    return (m.group(1), m.group(2), m.group(4)) if m and m.group(3) == kind else None


def status_of(exc):
    return getattr(getattr(exc, "response", None), "status", None)


def error_line(exc):
    st = status_of(exc)
    return f"error http {st}" if isinstance(st, int) else f"error {type(exc).__name__}"   # H8


def not_found(fn, *a, **kw):
    try:
        return fn(*a, **kw)
    except Exception as e:
        if status_of(e) == 404:
            return None
        raise


def busy_state(recipe):
    for b in recipe.builds:
        if b.buildstate not in FINAL:   # H4
            return b.buildstate
    return None


def identity_refusal(me, owner, project, name, snap):
    if owner != me:   # H1
        return "owner"
    if project != f"{me}-craft-remote-build":   # H2
        return "project"
    if not name_re(snap).match(name):
        return "name"
    return None


def recipe_refusal(recipe, me, project, name):
    # A recipe has no project_link: its project is read from its self_link and cross-checked
    # with its git_repository_link (spec D15, R2).
    if link_parts(recipe.self_link, "snap") != (me, project, name):   # H12
        return "project"
    if link_parts(recipe.git_repository_link, "git") != (me, project, name):
        return "link"
    return None


def attempt(lp, path, snap):
    m = PATH_RE.match(path)
    if not m:
        return "refused name"
    owner, project, name = m.groups()
    me = lp.me.name
    why = identity_refusal(me, owner, project, name, snap)
    if why:
        return f"refused {why}"
    try:
        recipe = not_found(lp.snaps.getByName, owner=lp.me, name=name)
        repo = not_found(lp.git_repositories.getByPath, path=path)
        if recipe is None and repo is None:
            return "gone"
        if recipe is not None:
            why = recipe_refusal(recipe, me, project, name)
            if why:
                return f"refused {why}"
            if repo is not None and recipe.git_repository_link != repo.self_link:
                return "refused link"
            state = busy_state(recipe)
            if state:
                return f"busy {state}"
        deleted = 0
        for obj in (recipe, repo):   # H5 the recipe first: it refers to the repository
            if obj is not None:
                not_found(obj.lp_delete)   # a 404 here: someone deleted it meanwhile
                deleted += 1
        return "deleted" if deleted else "gone"
    except Exception as e:
        return error_line(e)


def login(credentials, cache_dir):
    # Never login_with: that falls back to a browser flow on bad credentials (D16).
    from launchpadlib.credentials import Credentials
    from launchpadlib.launchpad import Launchpad
    return Launchpad(Credentials.load_from_path(credentials), None, None, service_root="production",
                     cache=cache_dir, timeout=30, version="devel")


def parse(argv):
    p = argparse.ArgumentParser(prog="lp-cleanup.py")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("attempt")
    a.add_argument("--path", required=True)
    for q in (a,):
        q.add_argument("--snap-name", required=True)
        q.add_argument("--credentials", required=True)
        q.add_argument("--cache-dir", required=True)
    return p.parse_args(argv)


def main(argv=None, login=login, now=None, out=print):
    args = parse(argv)
    try:
        lp = login(args.credentials, args.cache_dir)
    except ImportError:
        out("nolib")
        return 3
    except Exception as e:
        out(error_line(e))
        return 0 if args.cmd == "attempt" else 1
    if args.cmd == "attempt":
        out(attempt(lp, args.path, args.snap_name))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
```

`login` passes the cache dir it is given and never writes to `./` or `~/.launchpadlib`. Task 7 widens `parse` (the `for q in (a,)` loop becomes `(a, s)`) and fills in `sweep`.

- [ ] **Step 4: Run it green**

Run: `. /tmp/claude-1000/w29-env.sh; HELPER`. Expected: `OK`, 12 tests and their subtests.

Then check, without any network, that the real login uses signatures that exist in snapcraft's Python:

```bash
/snap/snapcraft/current/bin/python -I -c 'import inspect, launchpadlib.launchpad as l, launchpadlib.credentials as c; print(inspect.signature(l.Launchpad.__init__)); print(c.Credentials.load_from_path)'
```

Expected: a signature with `credentials, authorization_engine, credential_store, service_root=…, cache=None, timeout=None, …, version=…`, and a bound classmethod `load_from_path`. That was seen on 2026-12-08 with launchpadlib 2.3.0. **Never call `login()` from the laptop**: it would make a credentialed call.

- [ ] **Step 5: The helper's mutate script**

`.github/scripts/lp-cleanup.mutate.sh`:

```bash
#!/usr/bin/env bash
# lp-cleanup.mutate.sh - mutation check for tests/test_lp_cleanup.py (W-29). Each mutant breaks one
# decision of lp-cleanup.py; the tests must go red on every one. Not a *.test.sh: run by hand.
#   bash .github/scripts/lp-cleanup.mutate.sh      # exit 0 iff every mutant is killed
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT
bad=0
mutate() { # name, perl substitution applied to a copy of lp-cleanup.py
  case "$1" in "${ONLY:-}"*) ;; *) return ;; esac
  cp "$HERE/lp-cleanup.py" "$M/lp-cleanup.py"
  perl -0pi -e "$2" "$M/lp-cleanup.py"
  if cmp -s "$HERE/lp-cleanup.py" "$M/lp-cleanup.py"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if (cd "$ROOT" && LP_CLEANUP="$M/lp-cleanup.py" PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_lp_cleanup.py') > "$M/out" 2>&1; then
    echo "SURVIVED    - $1"; bad=1
  else
    echo "killed      - $1 ($(grep -cE '^(FAIL|ERROR):' "$M/out") tests red)"
  fi
}
mutate "H1 drop the owner check"          's/    if owner != me:   # H1/    if False:   # H1/'
mutate "H2 drop the project check"        's/    if project != f"\{me\}-craft-remote-build":   # H2/    if False:   # H2/'
mutate "H3 name pattern only a prefix"    's/-\[0-9a-f\]\{\{32\}\}\$"\)   # H3/-")   # H3/'
mutate "H4 drop the build-state check"    's/        if b\.buildstate not in FINAL:   # H4/        if False:   # H4/'
mutate "H5 repository before recipe"      's/for obj in \(recipe, repo\):   # H5/for obj in (repo, recipe):   # H5/'
mutate "H8 print the exception text"      's/^    return f"error http \{st\}"[^\n]*   # H8$/    return f"error {exc}"   # H8/m'
mutate "H12 project from project_link"    's/    if link_parts\(recipe\.self_link, "snap"\) != \(me, project, name\):   # H12/    if recipe.project_link.rsplit("\/", 1)[-1] != project:   # H12/'
[ "$bad" -eq 0 ] && echo "All mutants killed." || echo "Some mutants SURVIVED or did not apply."
exit "$bad"
```

Run: `. /tmp/claude-1000/w29-env.sh; HMUTATE`. Expected: `killed` for H1 to H12, except H6, H7 and H9 to H11, which Task 7 adds. The killers are:
- H1: the `~someone` subtest.
- H2: `elsewhere`.
- H3: `{NAME}0` and `-extra`.
- H4: the busy states.
- H5: `deletes_recipe_then_repository`.
- H8: the two error tests.
- H12: every test that gets past the identity checks, which then answers `error AttributeError`.

Then `All mutants killed.`

- [ ] **Step 6: Lint and commit**

```bash
. /tmp/claude-1000/w29-env.sh   # plan rev 2: the shared functions, TMPDIR and PATH
LINT
python3 -I -c 'import ast, sys; ast.parse(open(sys.argv[1]).read())' .github/scripts/lp-cleanup.py
find .github/scripts tests -name '__pycache__' -prune -print
git add .github/scripts/lp-cleanup.py tests/test_lp_cleanup.py .github/scripts/lp-cleanup.mutate.sh
git commit -m "feat: lp-cleanup.py attempt: delete one remote-build attempt's recipe then repository, by snapcraft's own identity, refusing anything else (W-29 T6, D14-D16/D19)"
```

(The `ast` parse checks the syntax without writing a `.pyc`. The `find` may list `tests/__pycache__`, which is gitignored, but must list nothing under `.github/scripts`.)

---
### Task 7: `lp-cleanup.py sweep`: list the old leftovers by deduplicated multi-pass listing; delete only with `--delete`, collect first (D18, D15, D19)

**Files:**
- Modify: `.github/scripts/lp-cleanup.py` (`MAX_PASSES`, `MAX_ROUNDS`, `listing_pass`, `collect`, `fmt_date`, `delete_one`, `sweep`; `parse` and `main` for `sweep`)
- Modify: `tests/test_lp_cleanup.py` (class `Sweep`)
- Modify: `.github/scripts/lp-cleanup.mutate.sh` (H6, H7, H9, H10, H11)

**Interfaces:**
- Consumes: `name_re`, `link_parts`, `recipe_refusal`, `busy_state`, `not_found`, `error_line` (Task 6).
- Produces:
  - `collect(listing, select) -> list`: the union of up to 5 full passes, deduplicated by `self_link`, stopping after a pass that adds nothing;
  - `delete_one(lp, obj, kind, ok, out) -> bool`;
  - `sweep(lp, snap, min_age_hours, delete, now, out) -> int`;
  - CLI: `lp-cleanup.py sweep --snap-name <s> --min-age-hours <h ≥ 1> --credentials <f> --cache-dir <d> [--delete]`.
- Output lines, fixed forms:
  - `candidate recipe <name> created <YYYY-MM-DDTHH:MMZ> builds <state,state|none>`;
  - `candidate repository <name> created <…>`;
  - `totals: <r> recipes, <g> repositories (dry run, nothing deleted|deleting)`;
  - `deleted <recipe|repository> <name>` and `gone <kind> <name>`;
  - `::warning::<kind> <name>: <error line>`;
  - `::warning::skipped <kind> <name>: it changed since it was listed`;
  - `::warning::kept repository <name>: its recipe was not deleted`;
  - `still present: <r> recipes, <g> repositories`;
  - `final pass: nothing left to delete`;
  - `left after 5 rounds: <r> recipes, <g> repositories` *(plan rev 2)*: printed once when the fifth round has deleted, so the run's own log says what remains.

  Names are printed only after they matched `^snapcraft-<snap>-[0-9a-f]{32}$`. Owners, links and bodies are never printed.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_lp_cleanup.py`, before the `if __name__` line:

```python
N = {c: f"snapcraft-frigate-{c * 32}" for c in "abcdef0123456789"}


def sweep_argv(delete=False, hours="24"):
    return (["sweep", "--snap-name", "frigate", "--min-age-hours", hours, "--credentials", "/nonexistent/creds",
             "--cache-dir", "/nonexistent/cache"] + (["--delete"] if delete else []))


def candidates(lines):
    return [l.split(" created")[0] for l in lines if l.startswith("candidate ")]


class Sweep(unittest.TestCase):
    def test_dry_run_lists_only_old_final_own_frigate_objects_and_deletes_nothing(self):
        lp = FakeLP()
        lp.recipe(N["a"]); lp.repo(N["a"])                                        # the one candidate pair
        lp.recipe(N["b"], created=YOUNG); lp.repo(N["b"], created=YOUNG)          # younger than 24 h
        lp.recipe(f"snapcraft-other-{HEX}"); lp.repo(f"snapcraft-other-{HEX}")    # another snap's
        lp.recipe(N["c"], project="elsewhere")                                    # another project's
        lp.recipe(N["d"], builds=["Currently building"]); lp.repo(N["d"])         # busy: it and its repository stay
        lp.repo(N["e"], owner="someone", project="someone-craft-remote-build")    # someone else's
        rc, lines = run_main(sweep_argv(), lp)
        self.assertEqual(rc, 0)
        self.assertEqual(lp.deletes(), [])
        self.assertEqual(candidates(lines), [f"candidate recipe {N['a']}", f"candidate repository {N['a']}"])
        self.assertIn("totals: 1 recipes, 1 repositories (dry run, nothing deleted)", lines)
        self.assertFalse(any(ME in l or "someone" in l or API in l for l in lines))

    def test_delete_recipes_first_then_repositories_and_go_on_after_a_failure(self):
        lp = FakeLP()
        lp.recipe(N["a"], fail=500); lp.repo(N["a"])
        lp.recipe(N["b"]); lp.repo(N["b"])
        lp.recipe(N["c"]); lp.repo(N["c"])
        rc, lines = run_main(sweep_argv(delete=True), lp)
        self.assertEqual(rc, 0)
        self.assertEqual(lp.deletes()[:5], [("snap", N["a"]), ("snap", N["b"]), ("snap", N["c"]),
                                            ("git", N["b"]), ("git", N["c"])])
        self.assertNotIn(("git", N["a"]), lp.deletes())          # its recipe is still there
        self.assertIn(f"::warning::recipe {N['a']}: error http 500", lines)
        self.assertEqual(lp.deletes().count(("snap", N["a"])), 5)  # one try per round, at most 5 rounds

    def test_an_entry_listed_twice_is_one_candidate(self):
        lp = FakeLP()
        for c in "abc":
            lp.recipe(N[c]); lp.repo(N[c])
        lp.repeat = {N["a"]}
        rc, lines = run_main(sweep_argv(), lp)
        self.assertEqual(candidates(lines).count(f"candidate recipe {N['a']}"), 1)
        self.assertEqual(candidates(lines).count(f"candidate repository {N['a']}"), 1)

    def test_an_entry_missing_from_the_first_pass_is_still_listed(self):
        lp = FakeLP()
        for c in "abc":
            lp.recipe(N[c]); lp.repo(N[c])
        lp.hidden_in_pass = {("snap", 1): {N["b"]}, ("git", 1): {N["b"]}}
        rc, lines = run_main(sweep_argv(), lp)
        self.assertIn(f"candidate recipe {N['b']}", candidates(lines))
        self.assertIn(f"candidate repository {N['b']}", candidates(lines))

    def test_no_delete_happens_while_a_listing_pass_is_paging(self):
        lp = FakeLP()
        for c in "abcde":
            lp.recipe(N[c]); lp.repo(N[c])
        run_main(sweep_argv(delete=True), lp)
        for kind in ("snap", "git"):
            for p in {c[2] for c in lp.calls if c[0] == "page" and c[1] == kind}:
                idx = [i for i, c in enumerate(lp.calls) if c[:3] == ("page", kind, p)]
                between = lp.calls[idx[0]:idx[-1] + 1]
                self.assertFalse(any(c[0] == "delete" for c in between), (kind, p))
        self.assertEqual(sorted(n for k, n in lp.deletes() if k == "snap"), sorted(N[c] for c in "abcde"))

    def test_passes_stop_after_one_that_adds_nothing_and_never_exceed_five(self):
        lp = FakeLP(); lp.recipe(N["a"])
        lpc.collect(lambda: lp.snaps.findByOwner(owner=lp.me), lambda r: True)
        self.assertEqual(lp.passes["snap"], 2)
        lp2 = FakeLP(); names = [N[c] for c in "0123456789"]
        for n in names:
            lp2.recipe(n)
        lp2.hidden_in_pass = {("snap", k): set(names[k:]) for k in range(1, 11)}   # pass k shows k entries
        found = lpc.collect(lambda: lp2.snaps.findByOwner(owner=lp2.me), lambda r: True)
        self.assertEqual((lp2.passes["snap"], len(found)), (5, 5))

    def test_an_object_still_present_after_its_delete_is_deleted_again_at_most_five_rounds(self):
        lp = FakeLP(); lp.recipe(N["a"], sticky=True); lp.repo(N["a"])
        rc, lines = run_main(sweep_argv(delete=True), lp)
        self.assertIn("still present: 1 recipes, 0 repositories", lines)
        self.assertEqual(lp.deletes().count(("snap", N["a"])), 5)
        self.assertEqual(lines[-1], "left after 5 rounds: 1 recipes, 0 repositories")   # plan rev 2

    def test_a_delete_run_that_empties_everything_says_so(self):
        lp = FakeLP(); lp.recipe(N["a"]); lp.repo(N["a"])
        rc, lines = run_main(sweep_argv(delete=True), lp)
        self.assertEqual(lp.deletes(), [("snap", N["a"]), ("git", N["a"])])
        self.assertEqual(lines[-1], "final pass: nothing left to delete")

    def test_min_age_below_one_hour_is_refused(self):
        lp = FakeLP(); lp.recipe(N["a"], created=YOUNG)
        rc, lines = run_main(sweep_argv(delete=True, hours="0"), lp)
        self.assertEqual((rc, lp.deletes()), (2, []))
```

- [ ] **Step 2: Run it red**

Run: `. /tmp/claude-1000/w29-env.sh; HELPER`. Expected: every `Sweep` test errors or fails. `parse` knows no `sweep` (argparse exits 2: `SystemExit: 2` shows as an error), and `lpc.collect` is undefined (`AttributeError`). The `Attempt` tests still pass.

- [ ] **Step 3: Implement**

Add to `lp-cleanup.py`, after `attempt`:

```python
MAX_PASSES = 5
MAX_ROUNDS = 5


def listing_pass(listing):
    return list(listing())   # every page of a pass is read before anything is deleted (D18 R1)


def collect(listing, select):
    """The union of up to MAX_PASSES full listing passes, deduplicated by self_link. It stops
    after a pass that adds nothing: Launchpad's paged listings repeat entries and can miss one."""
    seen, found = set(), []
    for _ in range(MAX_PASSES):   # H11
        new = 0
        for e in listing_pass(listing):
            if e.self_link in seen or not select(e):   # H10
                continue
            seen.add(e.self_link)
            found.append(e)
            new += 1
        if new == 0:
            break
    return found


def fmt_date(d):
    return d.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def delete_one(lp, obj, kind, ok, out):
    """Re-read obj just before its delete, re-check it with ok, delete it; one fixed line."""
    try:
        if kind == "recipe":
            cur = not_found(lp.load, obj.self_link)
        else:
            o, p, n = link_parts(obj.self_link, "git")
            cur = not_found(lp.git_repositories.getByPath, path=f"~{o}/{p}/+git/{n}")
        if cur is None:
            out(f"gone {kind} {obj.name}")
            return True
        if not ok(cur):
            out(f"::warning::skipped {kind} {obj.name}: it changed since it was listed")
            return False
        cur.lp_delete()
        out(f"deleted {kind} {obj.name}")
        return True
    except Exception as e:
        out(f"::warning::{kind} {obj.name}: {error_line(e)}")
        return False


def sweep(lp, snap, min_age_hours, delete, now, out):
    me = lp.me.name
    project = f"{me}-craft-remote-build"
    rx = name_re(snap)
    min_age = datetime.timedelta(hours=min_age_hours)   # H7

    def old(e):
        return now - e.date_created > min_age

    def recipe_ok(r):
        return (bool(rx.match(r.name)) and old(r) and recipe_refusal(r, me, project, r.name) is None
                and busy_state(r) is None)

    def repo_ok(g):
        return bool(rx.match(g.name)) and old(g) and link_parts(g.self_link, "git") == (me, project, g.name)

    def list_recipes():
        return lp.snaps.findByOwner(owner=lp.me)

    def list_repos():
        return lp.git_repositories.getRepositories(target=lp.projects[project])

    def plan():
        everything = collect(list_recipes, lambda r: True)
        recipes = [r for r in everything if recipe_ok(r)]
        planned = {r.self_link for r in recipes}
        kept = {r.git_repository_link for r in everything if r.self_link not in planned}
        return recipes, [g for g in collect(list_repos, repo_ok) if g.self_link not in kept]

    for rnd in range(1, MAX_ROUNDS + 1):
        recipes, repos = plan()
        if rnd == 1:
            for r in recipes:
                states = ",".join(sorted({b.buildstate for b in r.builds})) or "none"
                out(f"candidate recipe {r.name} created {fmt_date(r.date_created)} builds {states}")
            for g in repos:
                out(f"candidate repository {g.name} created {fmt_date(g.date_created)}")
            out(f"totals: {len(recipes)} recipes, {len(repos)} repositories "
                f"({'deleting' if delete else 'dry run, nothing deleted'})")
        elif recipes or repos:
            out(f"still present: {len(recipes)} recipes, {len(repos)} repositories")
        else:
            out("final pass: nothing left to delete")
        if not delete or not (recipes or repos):   # H6
            break
        failed = set()
        for r in recipes:   # H9
            if not delete_one(lp, r, "recipe", recipe_ok, out):
                failed.add(r.git_repository_link)
        for g in repos:
            if g.self_link in failed:
                out(f"::warning::kept repository {g.name}: its recipe was not deleted")
                continue
            delete_one(lp, g, "repository", repo_ok, out)
    else:   # plan rev 2: the fifth round deleted; list once more so the log says what is left
        recipes, repos = plan()
        out(f"left after {MAX_ROUNDS} rounds: {len(recipes)} recipes, {len(repos)} repositories")
    return 0
```

In `parse`, add the `sweep` subparser (`--min-age-hours`, `type=int`, default 24; `--delete`, `action="store_true"`) and make the shared-options loop `for q in (a, s):`. In `main`, replace the final `return 1` with:

```python
    if args.min_age_hours < 1:
        out("::error::--min-age-hours must be at least 1")
        return 2
    try:
        return sweep(lp, args.snap_name, args.min_age_hours, args.delete,
                     now or datetime.datetime.now(datetime.timezone.utc), out)
    except Exception as e:
        out(f"::error::sweep stopped: {error_line(e)}")
        return 1
```

`delete_one` uses `lp.load(self_link)` for a recipe, as snapcraft's own models do. It uses `getByPath` for a repository, which is the spec's re-check (D18).

- [ ] **Step 4: Run it green**

Run: `. /tmp/claude-1000/w29-env.sh; HELPER`. Expected: `OK` (21 tests).

- [ ] **Step 5: Mutants**

Append to `lp-cleanup.mutate.sh`, before its summary line:

```bash
mutate "H6 sweep deletes without --delete" 's/if not delete or not \(recipes or repos\):   # H6/if not (recipes or repos):   # H6/'
mutate "H7 sweep minimum age 0"            's/min_age = datetime\.timedelta\(hours=min_age_hours\)   # H7/min_age = datetime.timedelta(hours=0)   # H7/'
mutate "H9 delete while paging"            's/for r in recipes:   # H9/for r in (x for x in list_recipes() if recipe_ok(x)):   # H9/'
mutate "H10 no deduplication"              's/if e\.self_link in seen or not select\(e\):   # H10/if not select(e):   # H10/'
mutate "H11 a single listing pass"         's/for _ in range\(MAX_PASSES\):   # H11/for _ in range(1):   # H11/'
```

Run: `. /tmp/claude-1000/w29-env.sh; HMUTATE`. Expected: H1 to H12 all `killed`, then `All mutants killed.` The new ones are killed by:
- H6: the dry run's `deletes == []`;
- H7: the dry run's candidate list (the young pair joins it);
- H9: `no_delete_happens_while_a_listing_pass_is_paging`;
- H10: `an_entry_listed_twice_is_one_candidate`;
- H11: `missing_from_the_first_pass` and `never_exceed_five`.

- [ ] **Step 6: Lint and commit**

```bash
. /tmp/claude-1000/w29-env.sh   # plan rev 2: the shared functions, TMPDIR and PATH
LINT
git add .github/scripts/lp-cleanup.py tests/test_lp_cleanup.py .github/scripts/lp-cleanup.mutate.sh
git commit -m "feat: lp-cleanup.py sweep: old frigate remote-build leftovers by deduplicated multi-pass listing, collect then delete, dry run unless --delete (W-29 T7, D18)"
```

---
### Task 8: Clean up each attempt that reached `Fetching`: through the helper, bounded, never deciding the build (D15, D16, D17, D19)

**Files:**
- Modify: `.github/scripts/remote-build.sh` (`HERE`, `SNAPCRAFT_PYTHON`, `cleanup_attempt`, its call after each attempt; header comment)
- Modify: `.github/scripts/remote-build.test.sh` (the `snapcraft-python` stub; `hcalls`, `hcall`, `runx`; cases 20–27)
- Modify: `.github/scripts/remote-build.mutate.sh` (C1–C8)

**Interfaces:**
- Consumes: the helper's CLI and its one-line vocabulary (Task 6); `path`, `fetching` (Tasks 2–3); `snap_name`, `TMPD`, `CLEANUP_TIMEOUT`.
- Produces: `cleanup_attempt <attempt> <path>`, which prints exactly one of the D17 lines and returns the helper's exit status. The call site ignores that status (`|| :`). The lines are:
  - `cleanup attempt <n>: deleted recipe and repository <build-name>`;
  - `cleanup attempt <n>: nothing to delete (already gone)`;
  - `::warning::cleanup attempt <n>: <reason>; left for the sweep`, where `<reason>` is one of `a build is <state>`, `refused (<owner|project|name|link> check)`, `error http <nnn>`, `error <ExceptionClass>`, `timed out after <s>s`, or `unexpected helper result (exit <rc>)`;
  - `::warning::Launchpad cleanup skipped: no snapcraft Python with launchpadlib`.

  The helper's own text is never echoed. A line is printed only if it matches the fixed patterns above.

- [ ] **Step 1: The stub interpreter and the helpers**

```bash
  cat > "$bin/snapcraft-python" <<'EOF'
#!/usr/bin/env bash
# SNAPCRAFT_PYTHON stub (W-29): never contacts Launchpad. Each call appends
# "<seq>|<argv>|alive=<snapcraft stub still running 0/1>|active=<fetch tries running>|tmptoken=<0/1>"
# to $W/helper.calls, and writes a file into the --cache-dir it is given (case 27).
# STUB_HELPER: ok (default, prints "deleted") | already-gone ("gone") | busy ("busy Currently
# building") | fail (exit 1; a body holding SECRET-TOKEN on stdout and stderr) | hang (ignores TERM,
# runs about 20 s) | nolib (prints "nolib", exit 3).
. "$STUB_WORK/bin/stub-lib.sh"
alive=0; p="$(cat "$W/sc.pid" 2>/dev/null)"; [ -n "$p" ] && kill -0 "$p" 2>/dev/null && alive=1
active="$(cat "$W/curl.active" 2>/dev/null || echo 0)"
cache=""; prev=""; for x in "$@"; do [ "$prev" = --cache-dir ] && cache="$x"; prev="$x"; done
tok=0; [ -n "$cache" ] && grep -rqs SECRET-TOKEN "$(dirname "$cache")" && tok=1
echo "$(seq_next)|$*|alive=$alive|active=$active|tmptoken=$tok" >> "$W/helper.calls"
echo "$EPOCHSECONDS" >> "$W/helper.t0"   # plan rev 2: real start time (date is the fake clock), case 24
[ -n "$cache" ] && mkdir -p "$cache" && echo cached > "$cache/stub-cache-file"
case "${STUB_HELPER:-ok}" in
  ok) echo deleted ;;
  already-gone) echo gone ;;
  busy) echo "busy Currently building" ;;
  fail) echo '{"error": "SECRET-TOKEN in a response body"}'; echo 'Traceback: SECRET-TOKEN' >&2; exit 1 ;;
  hang) trap '' TERM; for i in $(seq 1 200); do /bin/sleep 0.1; done; echo hang >> "$W/helper.selfend"; echo deleted ;;
  nolib) echo nolib; exit 3 ;;
esac
EOF
```

(`chmod +x`.) Helpers, beside `run`:

```bash
hcalls() { [ -f "$1/helper.calls" ] && wc -l < "$1/helper.calls" | tr -d ' ' || echo 0; }   # work
hcall()  { sed -n "${2}p" "$1/helper.calls" 2>/dev/null; }                                # work, nth
runx() { # run() under bash -x (case 26)
  local work="$1" archs="$2"; shift 2
  ( cd "$work/proj" && env PATH="$work/bin:$PATH" MAX_ATTEMPTS=3 RETRY_DELAY=0 TMPDIR="$work" \
      STUB_WORK="$work" SNAPCRAFT_PYTHON="$work/bin/snapcraft-python" HOME="$work/home" \
      "$@" timeout 120 bash -x "$RB" "$archs" ) 2>&1
}
proj_files() { find "$1/proj" -path "$1/proj/.git" -prune -o -type f ! -name snapcraft.yaml -print | sed "s|^$1/proj/||" | sort | tr '\n' ' ' | sed 's/ $//'; }
```

The checks match the helper's path with `[^ ]*/lp-cleanup\.py`, never with the test's own dir. Under `RB=<mutant>` the script's `HERE` is the mutate script's temp dir, and a check that tied it to the test dir would "kill" every mutant.

- [ ] **Step 2: Write the failing checks**

```bash
# --- D15/D16/D19 (cases 20, 27): an attempt the script stopped is cleaned up once, with its exact
#     path, after snapcraft's group is gone and after the last fetch try; the cache and the
#     helper's stderr stay in the temp dir ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64)"
id="$(field "$work" 1 2)"
check "case 20: the helper is called once" "1" "$(hcalls "$work")"
check "case 20: with this attempt's exact identity" "1" "$(hcall "$work" 1 | grep -cE "^[0-9]+\|-I [^ ]*/lp-cleanup\.py attempt --path ~owner/project/\+git/snapcraft-frigate-$id --snap-name frigate --credentials $work/home/\.local/share/snapcraft/launchpad-credentials --cache-dir $work/remote-build-tmp\.[^/ ]+/lpcache\|")"
check "case 20: snapcraft's group gone, no fetch running" "alive=0 active=0" "$(hcall "$work" 1 | grep -oE 'alive=[01]|active=[0-9]+' | tr '\n' ' ' | sed 's/ $//')"
check "case 20: after the last fetch try ended" "yes" "$( [ "$(hcall "$work" 1 | cut -d'|' -f1)" -gt "$(grep -E '^[0-9]+\|end\|' "$work/curl.log" | cut -d'|' -f1 | sort -n | tail -1)" ] && echo yes || echo no )"
check "case 20: says it deleted them" "1" "$(printf '%s\n' "$out" | grep -cx "cleanup attempt 1: deleted recipe and repository snapcraft-frigate-$id")"
check "case 10: no token in the temp dir at cleanup time" "tmptoken=0" "$(hcall "$work" 1 | grep -oE 'tmptoken=[01]')"
check "case 27: ./ holds only the snaps"   "frigate_0.18.2_amd64.snap frigate_0.18.2_arm64.snap" "$(proj_files "$work")"
check "case 27: the temp dir is removed"   "0" "$(find "$work" -maxdepth 1 -name 'remote-build-*' | wc -l | tr -d ' ')"
rm -rf "$work"

# --- case 21: a rebuild: each attempt is cleaned up with its own build name, never one twice ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_FETCH_amd64=stall,stall,stall,ok)"
check "case 21: one cleanup per attempt"       "2" "$(hcalls "$work")"
check "case 21: attempt 1's name, then 2's"    "snapcraft-frigate-$(field "$work" 1 2) snapcraft-frigate-$(field "$work" 2 2)" \
  "$(grep -oE 'snapcraft-frigate-[0-9a-f]{32}' "$work/helper.calls" | tr '\n' ' ' | sed 's/ $//')"
check "case 21: both lines in the log"         "2" "$(printf '%s\n' "$out" | grep -c '^cleanup attempt [12]: deleted recipe and repository snapcraft-frigate-')"
rm -rf "$work"

# --- D15 (case 22): not cleaned up: an exit-75 attempt, an attempt whose path was never found,
#     an attempt that failed before Fetching (their builds may still run: left for the sweep) ---
for knob in STUB_EXIT75=1 STUB_PATH_IN=none STUB_FAIL_BEFORE_FETCH=1; do
  work="$(setup lp)"
  out="$(run "$work" amd64,arm64 "$knob" STUB_DL_SECS=0)"
  check "case 22 ($knob): no cleanup" "0" "$(hcalls "$work")"
  rm -rf "$work"
done

# --- D17/D19 (case 23): a failing helper: one fixed warning; snaps=, the exit code and the snaps
#     in place are unchanged; its text (with SECRET-TOKEN) is never printed ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_HELPER=fail)"
rc=$?
check "case 23: one fixed warning"           "1" "$(warned "$out" 'cleanup attempt 1: unexpected helper result (exit 1); left for the sweep')"
check "case 23: snaps= and exit 0 unchanged" "snaps=2 0" "$(snaps_line "$out") $rc"
check "case 23: the snaps stay in place"     "FETCHED amd64|FETCHED arm64" "$(content "$work" amd64)|$(content "$work" arm64)"
check "case 23: no output line has the token" "0" "$(no_token "$out")"
rm -rf "$work"
# --- D17: the other answers map to their fixed lines ---
for pair in "already-gone|cleanup attempt 1: nothing to delete (already gone)" \
            "busy|::warning::cleanup attempt 1: a build is Currently building; left for the sweep" \
            "nolib|::warning::Launchpad cleanup skipped: no snapcraft Python with launchpadlib"; do
  work="$(setup lp)"
  out="$(run "$work" amd64,arm64 STUB_HELPER="${pair%%|*}")"
  check "D17 (${pair%%|*}): its line" "1" "$(printf '%s\n' "$out" | grep -cxF -- "${pair#*|}")"
  rm -rf "$work"
done

# --- D17 (case 24): a helper that hangs and ignores TERM is ended by its timeout; the run goes on ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_HELPER=hang CLEANUP_TIMEOUT=2)"
t1=$EPOCHSECONDS
# plan rev 2: time the cleanup span only, from the helper's own start to the run's end. Both fetches
# are done by then, so only the script's last lines follow the cleanup. The hang stub runs about
# 20 s unless it is killed at 2 + 5 s.
span=$(( t1 - $(head -n1 "$work/helper.t0" 2>/dev/null || echo "$t1") ))
check "case 24: ended, not run to its end"   "absent" "$( [ -e "$work/helper.selfend" ] && echo present || echo absent )"
check "case 24: says it timed out"           "1" "$(warned "$out" 'cleanup attempt 1: timed out after 2s; left for the sweep')"
check "case 24: helper started"              "1" "$(hcalls "$work")"
check "case 24: cleanup within 2 + 5 s (+3 s slack)" "yes" "$( [ "$span" -le 10 ] && echo yes || echo "no (${span}s)" )"
check "case 24: the run goes on"             "snaps=2" "$(snaps_line "$out")"
rm -rf "$work"

# --- D16 (case 25): no snapcraft Python: one warning, no call, the run goes on ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 SNAPCRAFT_PYTHON="$work/no-such-python")"
check "case 25: one warning"     "1" "$(warned "$out" 'Launchpad cleanup skipped: no snapcraft Python with launchpadlib')"
check "case 25: no helper call"  "0" "$(hcalls "$work")"
check "case 25: the run goes on" "snaps=2" "$(snaps_line "$out")"
rm -rf "$work"

# --- D19 (case 26): under bash -x, neither the credentials' content nor the helper's command
#     appears in any line ---
work="$(setup lp)"
mkdir -p "$work/home/.local/share/snapcraft"
echo 'SECRET-CRED' > "$work/home/.local/share/snapcraft/launchpad-credentials"
out="$(runx "$work" amd64,arm64)"
check "case 26: the helper was called"        "1" "$(hcalls "$work")"
check "case 26: the credentials' content in no line" "0" "$(printf '%s\n' "$out" | grep -c SECRET-CRED)"
check "case 26: no xtrace line shows the helper's command" "0" "$(printf '%s\n' "$out" | grep -E '^\++ ' | grep -c 'lp-cleanup\.py')"
rm -rf "$work"
```

- [ ] **Step 3: Run it red**

Run: `. /tmp/claude-1000/w29-env.sh; SUITE`. Expected FAILs, because there is no cleanup yet: every `case 20` check that needs a helper call (`called once`, `identity`, `group gone`, `after the last fetch`, `says it deleted`, `tmptoken`); the `case 21` checks; `case 23: one fixed warning`; the three `D17 (…)` lines; `case 24: says it timed out` and *(plan rev 2)* `case 24: helper started`; `case 25: one warning`; `case 26: the helper was called`. These pass already and stay as guards: case 22, `case 23` other than its warning, `case 24: ended` and `run goes on`, `case 24: cleanup within …` (vacuously: no `helper.t0`, so the span is 0; plan rev 2), `case 25: no helper call`, the `case 26` content and xtrace checks (vacuously), and case 27.

- [ ] **Step 4: Implement**

Near the top, after `ARCHS=…`:

```bash
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
```

After the `int_or_default` block:

```bash
# D16: snapcraft's own Python, which has launchpadlib (the runner's apt Python has not).
SNAPCRAFT_PYTHON="${SNAPCRAFT_PYTHON:-/snap/snapcraft/current/bin/python}"
```

After `place`:

```bash
# D15-D17, D19: delete this attempt's Launchpad recipe and repository with lp-cleanup.py. It never
# decides the build: its result only adds one line, and the caller ignores its status. It takes at
# most CLEANUP_TIMEOUT + 5 s. Only the helper reads the credentials file. Its stderr goes to a temp
# file that is never printed, its cache to the temp dir, and xtrace is off around the call. Its
# answer is printed only through the fixed lines below, never echoed.
cleanup_attempt() { # $1 attempt, $2 build path
    local xt=0
    case "$-" in *x*) xt=1 ;; esac
    set +x   # C7 D19
    local name="${2##*/}" helper="$HERE/lp-cleanup.py" res rc line
    local creds="$HOME/.local/share/snapcraft/launchpad-credentials"
    if ! [ -x "$SNAPCRAFT_PYTHON" ]; then
        echo "::warning::Launchpad cleanup skipped: no snapcraft Python with launchpadlib"
        [ "$xt" -eq 0 ] || set -x
        return 0
    fi
    res="$(timeout -s TERM -k 5 "$CLEANUP_TIMEOUT" "$SNAPCRAFT_PYTHON" -I "$helper" attempt --path "$2" \
        --snap-name "$snap_name" --credentials "$creds" --cache-dir "$TMPD/lpcache" 2>>"$TMPD/cleanup.err")"   # C5 C8
    rc=$?
    res="${res%%$'\n'*}"
    if [ "$rc" -eq 124 ] || [ "$rc" -eq 137 ]; then line="::warning::cleanup attempt ${1}: timed out after ${CLEANUP_TIMEOUT}s; left for the sweep"
    elif [ "$rc" -eq 3 ] && [ "$res" = nolib ]; then line="::warning::Launchpad cleanup skipped: no snapcraft Python with launchpadlib"
    elif [ "$rc" -ne 0 ]; then line="::warning::cleanup attempt ${1}: unexpected helper result (exit ${rc}); left for the sweep"
    elif [ "$res" = deleted ]; then line="cleanup attempt ${1}: deleted recipe and repository ${name}"
    elif [ "$res" = gone ]; then line="cleanup attempt ${1}: nothing to delete (already gone)"
    elif [[ "$res" =~ ^busy\ ([A-Za-z\ ]{1,40})$ ]]; then line="::warning::cleanup attempt ${1}: a build is ${BASH_REMATCH[1]}; left for the sweep"
    elif [[ "$res" =~ ^refused\ (owner|project|name|link)$ ]]; then line="::warning::cleanup attempt ${1}: refused (${BASH_REMATCH[1]} check); left for the sweep"
    elif [[ "$res" =~ ^error\ (http\ [0-9]{3}|[A-Za-z_][A-Za-z0-9_]{0,60})$ ]]; then line="::warning::cleanup attempt ${1}: ${res}; left for the sweep"
    else line="::warning::cleanup attempt ${1}: unexpected helper result (exit ${rc}); left for the sweep"
    fi
    echo "$line"
    [ "$xt" -eq 0 ] || set -x
    return "$rc"
}
```

`local name=… helper=…` comes after `set +x`, so no xtrace line carries the helper's path (case 26).

In the attempt loop, right after `took=$((t1 - t0)); used=$((t1 - start))`:

```bash
    # D15: clean up an attempt that reached Fetching with its build path known. Its builds were
    # final there (snapcraft's monitor returns only then), its fetch tries are over (on_fetching
    # returned) and snapcraft is gone (wait). An exit 75 or an early error never gets here: its
    # builds may still run, so it is left for the sweep (D18). Not counted in `took` (D17).
    if [ "$fetching" -eq 1 ] && [ -n "$path" ]; then   # D15
        cleanup_attempt "$attempt" "$path" || :   # C4 D17: never decides the build
    fi
```

Extend the header comment with a short paragraph on the fetch (D2–D5) and the cleanup (D15–D17), naming `SNAPCRAFT_PYTHON` and `CLEANUP_TIMEOUT` in the `Env:` block.

- [ ] **Step 5: Run it green**

Run: `. /tmp/claude-1000/w29-env.sh; SUITE`, then M-pattern uniqueness. Expected: `All remote-build tests passed.`

- [ ] **Step 6: Mutants**

```bash
mutate "C1 clean up before the group is gone" 's/(    if ! stop_group "\$sc_pid"; then return 0; fi   # N1)/    cleanup_attempt "\$attempt" "\$path"\n$1/'
mutate "C2 clean up before the last fetch"   's/(\n    fetch_missing\n)/\n    cleanup_attempt "\$attempt" "\$path"$1/'
mutate "C3 clean up exit-75 attempts too"    's/if \[ "\$fetching" -eq 1 \] && \[ -n "\$path" \]; then   # D15/path="\$\{path:-\$(build_path "\$LOG")\}"; if [ -n "\$path" ]; then   # D15/'
mutate "C4 a cleanup failure decides"        's/\|\| :   # C4/|| exit 1   # C4/'
mutate "C5 drop the cleanup timeout"         's/timeout -s TERM -k 5 "\$CLEANUP_TIMEOUT" "\$SNAPCRAFT_PYTHON"/"\$SNAPCRAFT_PYTHON"/'
mutate "C6 clean up only the last attempt"   's/\n    if \[ "\$fetching" -eq 1 \] && \[ -n "\$path" \]; then   # D15\n        cleanup_attempt [^\n]*\n    fi//; s/\ndone\n/\ndone\n[ "\$fetching" -eq 1 ] \&\& [ -n "\$path" ] \&\& cleanup_attempt "\$attempt" "\$path"\n/'
mutate "C7 drop set +x around the helper"    's/    set \+x   # C7 D19/    :   # C7 D19/'
mutate "C8 launchpadlib cache in ./"         's/--cache-dir "\$TMPD\/lpcache"/--cache-dir ".\/.lpcache"/'
```

C6's second substitution anchors on `\ndone\n` at column 0. That is the attempt loop's own end: every function's `done` is indented. Check it with `grep -n '^done$' .github/scripts/remote-build.sh`, which must print exactly one line.

Run: `. /tmp/claude-1000/w29-env.sh; for m in C1 C2 C3 C4 C5 C6 C7 C8; do ONLY=$m bash .github/scripts/remote-build.mutate.sh; done`. Expected: each `killed`. The killers:
- C1: `case 20: called once` and `group gone`;
- C2: `case 20: called once` and `after the last fetch try`;
- C3: `case 22 (STUB_EXIT75=1)` and `(STUB_FAIL_BEFORE_FETCH=1)`;
- C4: `case 23: snaps= and exit 0`;
- C5: `case 24: ended` and `cleanup within` (the helper's own 20 s);
- C6: `case 21: one cleanup per attempt`;
- C7: `case 26: no xtrace line …`;
- C8: `case 27: ./ holds only the snaps`.

Then MUTATE: `All mutants killed.`

- [ ] **Step 7: Lint and commit**

```bash
. /tmp/claude-1000/w29-env.sh   # plan rev 2: the shared functions, TMPDIR and PATH
LINT
git add .github/scripts/remote-build.sh .github/scripts/remote-build.test.sh .github/scripts/remote-build.mutate.sh
git commit -m "feat: clean up each attempt that reached Fetching with lp-cleanup.py, bounded, never deciding the build, nothing secret in the log (W-29 T8, D15-D17/D19)"
```

---
### Task 9: The sweep workflow, its static test, the lint path, and D9 pinned (D18, D19, D9)

**Files:**
- Create: `.github/workflows/lp-sweep.yml`
- Create: `.github/scripts/w29-workflows.test.sh`
- Modify: `.github/workflows/lint-test.yml` (one path filter)
- Modify: `.github/workflows/pr-build-snap.yml` (the comment above the "Remote-build all archs" step only)

**Interfaces:**
- Consumes: `lp-cleanup.py sweep` (Task 7); the repo secret `LAUNCHPAD_CREDENTIALS` (already used by pr-build-snap).
- Produces: the manual workflow "Launchpad sweep", input `delete` (boolean, default false). Task 12 dispatches it.

- [ ] **Step 1: Write the failing test**

`.github/scripts/w29-workflows.test.sh` (it runs in lint-test with the other `*.test.sh`):

```bash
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
[ "$fail" -eq 0 ] && echo "All w29-workflows tests passed." || echo "Some w29-workflows tests FAILED."
exit "$fail"
```

- [ ] **Step 2: Run it red**

Run: `. /tmp/claude-1000/w29-env.sh; PATH=/snap/bin:$PATH bash .github/scripts/w29-workflows.test.sh; echo "exit $?"`. Expected: `FAIL - no workflow file at …/lp-sweep.yml`, `exit 1`.

- [ ] **Step 3: Implement**

`.github/workflows/lp-sweep.yml`:

```yaml
name: Launchpad sweep (remote-build leftovers)

# W-29 D18. Lists, and with `delete` deletes, the snapcraft remote-build recipes and git
# repositories named snapcraft-frigate-<32 hex> that the CI's Launchpad account left behind: older
# than 24 h, every build final, its own project only. The same exact-identity checks as each PR
# build's per-attempt cleanup (lp-cleanup.py). Manual only, and a dry run unless `delete` is set.
# The first run with `delete` needs the maintainer's go.
on:
  workflow_dispatch:
    inputs:
      delete:
        description: 'Delete the listed objects (default: dry run, list only)'
        type: boolean
        default: false

permissions:
  contents: read

concurrency:
  group: lp-sweep
  cancel-in-progress: false

jobs:
  sweep:
    runs-on: ubuntu-latest
    timeout-minutes: 30
    steps:
      - name: Checkout
        uses: actions/checkout@v7

      - name: Install snapcraft (its Python has launchpadlib)
        run: sudo snap install snapcraft --classic

      # The credentials go to a file only the helper reads (never echoed, never on a command line),
      # and the file is removed in this step. The helper prints fixed lines only; its stderr goes
      # to a file that is never printed (D19).
      - name: Sweep
        env:
          LAUNCHPAD_CREDENTIALS: ${{ secrets.LAUNCHPAD_CREDENTIALS }}
          DELETE: ${{ inputs.delete }}
        run: |
          set -euo pipefail
          umask 077
          creds="$RUNNER_TEMP/lp-credentials"
          printf '%s\n' "$LAUNCHPAD_CREDENTIALS" > "$creds"
          args=(sweep --snap-name frigate --min-age-hours 24 --credentials "$creds" --cache-dir "$RUNNER_TEMP/lp-cache")
          if [ "$DELETE" = true ]; then args+=(--delete); fi
          rc=0
          /snap/snapcraft/current/bin/python -I .github/scripts/lp-cleanup.py "${args[@]}" 2>"$RUNNER_TEMP/lp-cleanup.err" || rc=$?
          rm -f "$creds"
          exit "$rc"
```

`lint-test.yml`: under `on.pull_request.paths`, after `'.github/workflows/pr-build-snap.yml'`, add `- '.github/workflows/lp-sweep.yml'` with the comment `# W-29: .github/scripts/w29-workflows.test.sh pins the sweep workflow.`

`pr-build-snap.yml`: replace the comment block above `- name: Remote-build all archs (retry transient fetch failures)` with:

```yaml
      # Builds every arch on Launchpad and fetches the snaps (W-29). At snapcraft's "Fetching build
      # artifacts..." the script reads the artifact URLs from Launchpad's anonymous API, stops
      # snapcraft (its two-file download loses a file, W-29 §3), and fetches each arch itself:
      # parallel curl, a stall limit, up to 3 tries from byte 0, each file validated before it
      # is moved into ./. Without the URLs, snapcraft downloads as before. An arch Launchpad built
      # but no try delivered gets a NEW build (never --recover). Everything runs inside
      # BUILD_BUDGET = 21600 - 1200 - 2400 x archs s (15600 for two), which leaves room for the
      # uploads below inside the 6 h job limit. Each attempt that reached the download has its
      # Launchpad recipe and repository deleted (lp-cleanup.py, snapcraft's own Python, the
      # credentials file above); that never decides the build. A Launchpad build failure (Stopped)
      # is not rebuilt; it stays tolerated. Writes steps.build.outputs.snaps=<valid-count>. See
      # remote-build.test.sh.
```

- [ ] **Step 4: Run it green, with the neighbouring workflow tests**

Run: `. /tmp/claude-1000/w29-env.sh; PATH=/snap/bin:$PATH bash .github/scripts/w29-workflows.test.sh && PATH=/snap/bin:$PATH bash .github/scripts/artifact-step.test.sh | tail -1`. Expected: `All w29-workflows tests passed.` and the artifact-step all-pass line. artifact-step's A6 scans every workflow for upload-artifact and local actions, and the new file has neither.

Then show W8 and W5 have teeth on scratch copies, outside the project dir:

```bash
. /tmp/claude-1000/w29-env.sh   # plan rev 2: the shared functions, TMPDIR and PATH
S="${TMPDIR:?}/w29-wf"; mkdir -p "$S" && cp .github/workflows/*.yml "$S/"
perl -0pi -e 's/(    runs-on: ubuntu-latest\n)/$1    timeout-minutes: 350\n/' "$S/pr-build-snap.yml"
PATH=/snap/bin:$PATH bash .github/scripts/w29-workflows.test.sh "$S" | grep '^FAIL'
cp .github/workflows/pr-build-snap.yml "$S/"
perl -0pi -e 's/printf .%s\\n. "\$LAUNCHPAD_CREDENTIALS"/printf "%s\\n" "\${{ secrets.LAUNCHPAD_CREDENTIALS }}"/' "$S/lp-sweep.yml"
PATH=/snap/bin:$PATH bash .github/scripts/w29-workflows.test.sh "$S" | grep '^FAIL'
```

Expected: first `FAIL - W8 D9: no timeout-minutes on the job`; then `FAIL - W5 no secrets expression in a run`. (`"$S"` is a scratch dir under `$TMPDIR`. *(plan rev 2)* `S` does not survive into the next Bash call, so remove it by its literal path, as its own command: `rm -rf /tmp/claude-1000/w29-build-tmp/w29-wf`.)

- [ ] **Step 5: Lint and commit**

```bash
. /tmp/claude-1000/w29-env.sh   # plan rev 2: the shared functions, TMPDIR and PATH
LINT
git add .github/workflows/lp-sweep.yml .github/scripts/w29-workflows.test.sh .github/workflows/lint-test.yml .github/workflows/pr-build-snap.yml
git commit -m "feat: manual Launchpad sweep workflow (dry run unless delete), its static test, lint path; D9 pinned (W-29 T9, D18/D19/D9)"
```

---

### Task 10: Whole-branch verification (S1, S2, the laptop's replay of S3, D13, the public-repo rules)

**Files:** none changed, unless a check fails. A failure goes back to the task that owns the code, as a fix commit there.

- [ ] **Step 1: S1, red on main's script**

```bash
. /tmp/claude-1000/w29-env.sh   # plan rev 2: the shared functions, TMPDIR and PATH
git show origin/main:.github/scripts/remote-build.sh > "${TMPDIR:?}/rb-main.sh"
flock -w 3600 /tmp/claude-1000/chim-suites.lock env RB="${TMPDIR:?}/rb-main.sh" bash .github/scripts/remote-build.test.sh > "${TMPDIR:?}/s1-main.out" 2>&1; echo "exit $?"
grep -c '^FAIL' "${TMPDIR:?}/s1-main.out"
grep '^FAIL - ' "${TMPDIR:?}/s1-main.out" | sed -E 's/^FAIL - ([^:]+):.*/\1/' | sort | uniq -c
```

Expected: `exit 1`. FAILs include every group of spec §8's "Red first": `case 1` (1 snapcraft call, stopped, both fetched, snaps=2), `case 2` (re-fetched, no rebuild), `case 9a`/`9b` and `case 1`'s stall-limit and `--max-time` checks (curl's flags), and `D6a` (the budget). They also include `case 20`, `case 21` and `case 23` (the cleanup, spec "Red first" rev 3).

**A correction to spec §8's list.** "No output line contains `SECRET-TOKEN`" cannot be red on main: main never reads snapcraft's log file, so it never prints the token. Its case-10 checks pass there vacuously. Case 10 has teeth on the branch through N11 (Task 3), which prints the matched line and is killed. Record this in the report.

- [ ] **Step 2: S1, green on the branch**

Run: `. /tmp/claude-1000/w29-env.sh; SUITE`, then `grep -c '^ok' "${TMPDIR:?}/suite.out"`. Expected: `All remote-build tests passed.`; record the count of `ok` lines and the wall time.

- [ ] **Step 3: S2, every mutant killed**

Run: `. /tmp/claude-1000/w29-env.sh; MUTATE; HMUTATE`. Expected: `All mutants killed.` twice. `remote-build.mutate.sh` lists 49 `killed` lines: M1–M22 (M8 as it was; M11a, M12, M15 and M19 re-expressed), N1–N12 and N14–N20 (N13 is M13's edit, Task 5 Step 6), and C1–C8. `lp-cleanup.mutate.sh` lists 12 (H1–H12). None says `NOT APPLIED` or `SURVIVED`. Paste both outputs in the report.

- [ ] **Step 4: Replay lint-test's parts that this branch touches**

```bash
. /tmp/claude-1000/w29-env.sh   # plan rev 2: the shared functions, TMPDIR and PATH
LINT
PATH=/snap/bin:$PATH; for t in .github/scripts/*.test.sh; do echo "== $t"; flock -w 3600 /tmp/claude-1000/chim-suites.lock bash "$t" > "${TMPDIR:?}/t.out" 2>&1 || { tail -20 "${TMPDIR:?}/t.out"; echo "RED: $t"; }; tail -1 "${TMPDIR:?}/t.out"; done
HELPER
uv run --no-project --python 3.14 python -m unittest discover -s tests -p 'test_lp_cleanup.py' 2>&1 | tail -3
```

Expected: no shellcheck output; every `.github/scripts/*.test.sh` ends with its all-pass line and no `RED:`; `HELPER` ends `OK` on the laptop's Python 3.12. The `uv` line runs the same tests on Python 3.14, the runner's `python3`, if `uv` can fetch it; if it cannot, say so. Either way the PR's lint-test (S3) is the authoritative 3.14 run. The laptop's coreutils `timeout` is GNU 9.4. The runner's (ubuntu-26.04, maybe uutils) is first exercised by lint-test (spec §12).

- [ ] **Step 5: D13 and the public-repo rules**

```bash
. /tmp/claude-1000/w29-env.sh   # plan rev 2: the shared functions, TMPDIR and PATH
git diff --stat origin/main -- snap/                         # D13: must print nothing
git status --porcelain                                       # the suites wrote nothing into the tree: must print nothing
LP_OWNER="$(gh run view 47921161300 --log 2>/dev/null | grep -oE 'code\.launchpad\.net/~[A-Za-z0-9.+_-]+' | head -n1 | cut -d'~' -f2)"
[ -n "$LP_OWNER" ] && git diff origin/main..HEAD | grep -ciF -- "$LP_OWNER"   # must print 0; never echo $LP_OWNER
git diff origin/main..HEAD | grep -cE 'oauth_token|oauth_signature|access_secret|consumer_secret'   # must print 0
unset LP_OWNER
```

Expected: empty, empty, `0`, `0`. If `LP_OWNER` came back empty (log expired), say so and grep the diff by eye for any `~<name>` that is not `~owner`, `~ci-owner`, `~someone` or `~<owner>`.

- [ ] **Step 6: Hand over for the whole-branch review**

The controller runs the whole-branch review (the maintainer's step 6: review, one fix wave, a scoped re-review) between this task and Task 11. Report the branch head, the S1 and S2 outputs, and the correction of Step 1 to the card with `wishlist_report`. Do not start Task 11 before the review is through.

---

### Task 11: The pull request: off main, labelled `snap-artifact` at creation (D12; S3 live)

**Files:** none changed (a merge commit if main moved).

- [ ] **Step 1: Bring main in, so the PR shows what will land**

```bash
git fetch origin
git merge --no-edit origin/main
```

If it conflicts, adapt this branch's code to main's shape; never restructure main's code, and touch no file outside this branch's scope. If main moved, rerun SUITE, HELPER, LINT and the workflow tests, and expect the same results as Task 10.

- [ ] **Step 2: Push the branch and open the PR with the label in the same call**

`pull_request` runs read the labels at event time, and `labeled` is not a trigger of pr-build-snap. So the label must be set in the `gh pr create` call itself, never added afterwards.

```bash
. /tmp/claude-1000/w29-env.sh   # plan rev 2: the shared functions, TMPDIR and PATH
git push -u origin fix/w29-download-stall
cat > "${TMPDIR:?}/pr-body.md" <<'EOF'
W-29: CI's remote build fetches the built snaps itself, inside a budget, and cleans up Launchpad.

Why: snapcraft's two-file download opens both connections, then reads them one after the other;
the unread one is dropped by the server, so every two-arch build lost an arch after waiting up to
2 h (spec §3). Upgrading snapcraft does not help (the same code in 9.3.0).

What changes (CI only; no snap/** change, so this PR builds main's snap):
- remote-build.sh stops snapcraft at "Fetching build artifacts..." once Launchpad's anonymous API
  has given the artifact URLs, fetches every arch in parallel (stall limit, 3 tries from byte 0,
  unsquashfs-validated, file name checked) and moves each into place only after snapcraft's process
  group is gone. Without the URLs it falls back to snapcraft's own download, now bounded by timeout.
- The default BUILD_BUDGET is 21600 - 1200 - 2400 x archs (15600 s for two), so the uploads fit.
- Each attempt that reached the download has its Launchpad recipe and repository deleted
  (lp-cleanup.py, snapcraft's own Python and launchpadlib), bounded, never deciding the build.
- A manual "Launchpad sweep" workflow lists old leftovers; it deletes only with `delete: true`.

Spec: docs/superpowers/specs/2026-12-08-arm64-download-stall-design.md
Plan: docs/superpowers/plans/2026-12-08-arm64-download-stall.md
Tests: remote-build.test.sh (cases 1-27), tests/test_lp_cleanup.py, w29-workflows.test.sh;
mutants: remote-build.mutate.sh (49 killed), lp-cleanup.mutate.sh (12 killed).

This PR's own pr-build-snap run is the live proof (spec S4-S7), and its arm64 artifact is the
hub's sideload. Labelled snap-artifact at creation for that reason.
EOF
gh pr create --base main --head fix/w29-download-stall --label snap-artifact \
  --title "W-29: fetch the built snaps ourselves, bounded; clean up Launchpad" --body-file "${TMPDIR:?}/pr-body.md"
```

Check the PR text before sending: no owner name, no address, no token. The body above has none.

- [ ] **Step 3: Check that the label was there at creation and that both workflows started**

```bash
PR=$(gh pr view fix/w29-download-stall --json number -q .number); echo "PR #$PR"
gh pr view "$PR" --json labels -q '.labels[].name'                      # must list snap-artifact
gh run list --branch fix/w29-download-stall --limit 5 --json workflowName,event,status,databaseId
```

Expected: `snap-artifact`; one `pull_request` run each of "Lint & test" and "PR Build Snap".

- [ ] **Step 4: S3, wait for lint-test**

```bash
LT=$(gh run list --branch fix/w29-download-stall --workflow lint-test.yml --limit 1 --json databaseId -q '.[0].databaseId')
gh run watch "$LT" --exit-status; echo "lint-test exit $?"
```

Expected: `lint-test exit 0`. If it is red, read the failing step's log (`gh run view "$LT" --log-failed`), fix it on the branch in the owning task's file, push, and report what it was. The runner's `timeout` (spec §12) is the likeliest new thing.

- [ ] **Step 5: Hand the live checks to the controller**

Report with `wishlist_report` on W-29: the PR number, the head SHA, S3's run id and result, and that the pr-build-snap run (S4–S7) is under way. **S4–S8 are the controller's.** Do not merge (the maintainer merges) and do not touch the hub.

---

### Task 12 (after the maintainer's merge only): S8 steps 1 and 2, the record and the sweep's dry run

Not part of the build branch. It runs only after the maintainer has merged the PR, because `workflow_dispatch` runs only from the default branch, where `lp-sweep.yml` then exists. **The delete run (S8 step 3) is not a task of this plan.** It needs the maintainer's go on the card after he has seen the list.

- [ ] **Step 1: S8.1, record the non-matching objects before anything is deleted (anonymous reads only)**

Run from a scratch dir outside the project. The owner name stays in a variable and in the scratch files and is never committed:

```bash
. /tmp/claude-1000/w29-env.sh   # plan rev 2: the shared functions, TMPDIR and PATH
S="${TMPDIR:?}/w29-s8"; mkdir -p "$S"
LP_OWNER="$(gh run view 47921161300 --log 2>/dev/null | grep -oE 'code\.launchpad\.net/~[A-Za-z0-9.+_-]+' | head -n1 | cut -d'~' -f2)"
[ -n "$LP_OWNER" ] || { echo "owner not found in the kept logs"; exit 1; }   # plan rev 2: never list ~/ ; never echo the value
API=https://api.launchpad.net/devel
list_all() { # $1 first page -> "self_link<TAB>name" per entry, every page, one request a second
  local u="$1"
  while [ -n "$u" ]; do
    curl --fail --silent --show-error --max-time 60 -o "$S/page.json" "$u" || return 1
    jq -r '.entries[] | [.self_link, .name] | @tsv' "$S/page.json"
    u="$(jq -r '.next_collection_link // empty' "$S/page.json")"
    sleep 1
  done
}
for kind in recipes repos; do
  case $kind in
    recipes) first="$API/+snaps?ws.op=findByOwner&owner=$API/~$LP_OWNER" ;;
    repos)   first="$API/+git?ws.op=getRepositories&target=$API/$LP_OWNER-craft-remote-build" ;;
  esac
  : > "$S/$kind.all"
  for pass in 1 2 3 4 5; do
    before=$(sort -u "$S/$kind.all" | wc -l)
    list_all "$first" >> "$S/$kind.all" || { echo "listing $kind failed on pass $pass"; break; }
    after=$(sort -u "$S/$kind.all" | wc -l)
    echo "$kind pass $pass: $after unique"
    [ "$pass" -gt 1 ] && [ "$after" -eq "$before" ] && break
  done
  sort -u "$S/$kind.all" | awk -F'\t' '$2 !~ /^snapcraft-frigate-[0-9a-f]{32}$/ {print $1}' > "$S/$kind.nonmatching"
  wc -l < "$S/$kind.nonmatching"
done
```

No query value here holds a `+` (R5: one would be sent as `%2B`); `+snaps` and `+git` are in the path. *(plan rev 2)* If the owner is not in the kept logs, the block stops with `owner not found in the kept logs`; put that on the card instead of counts. Expected: about 77–78 non-matching recipes and about 111 repositories (spec D18, 2026-12-08). Attach both `.nonmatching` files to the card with `wishlist_file`, one link per line, private to the card. The card's text names no owner.

- [ ] **Step 2: S8.2, the dry run**

```bash
. /tmp/claude-1000/w29-env.sh   # plan rev 2: the shared functions, TMPDIR and PATH
S="${TMPDIR:?}/w29-s8"   # plan rev 2: a new Bash call; Step 1 made it
gh workflow run lp-sweep.yml --ref main -f delete=false
sleep 10; RUN=$(gh run list --workflow lp-sweep.yml --limit 1 --json databaseId -q '.[0].databaseId')
gh run watch "$RUN" --exit-status; echo "sweep dry run exit $?"
gh run view "$RUN" --log > "$S/sweep-dry.log"
grep -E 'candidate |totals:' "$S/sweep-dry.log" | sed -E 's/^.*Z (candidate|totals)/\1/' > "$S/sweep-dry.list"
grep -c '^candidate recipe ' "$S/sweep-dry.list"; grep -c '^candidate repository ' "$S/sweep-dry.list"
grep '^candidate' "$S/sweep-dry.list" | grep -vcE '^candidate (recipe|repository) snapcraft-frigate-[0-9a-f]{32} created '   # must be 0
```

Check that no candidate is younger than 24 h: each `created` date is older than the run's start time minus 24 h. Check that every name matches the pattern (the last line prints 0). For R4, each candidate's build name is looked up in the pr-build-snap job logs still kept (`gh run view <id> --log | grep -oE 'snapcraft-frigate-[0-9a-f]{32}'` over `gh run list --workflow pr-build-snap.yml --limit 50`). A name not found is marked "not seen in a kept CI log (possibly a manual remote-build, R4)". That is a pointer for the maintainer, not a verdict.

Put the list on the card (`wishlist_file`, plus a `wishlist_report` note with the counts and the R4 pointers) and **stop**. S8 step 3 (`delete: true`) waits for the maintainer's go on the card. S8 step 4 (the after-checks) follows that run and is not part of this plan either.

---
