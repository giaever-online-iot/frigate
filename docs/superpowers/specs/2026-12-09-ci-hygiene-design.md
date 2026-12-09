# W-31 Design Spec — CI hygiene: the Launchpad secret off the run script, and shellcheck for the hub fixtures

**Date:** 2026-12-09
**Status:** rev 2, for review. Rev 1 (`b847360`) plus the controller's Q1 ruling: notes on F-a and F-b in §6, each marked *(rev 2)*. No D-item changed.
**Class:** bounded. Only `.github/**` changes, plus a fixture under `tests/hub/fixtures/` if shellcheck 0.11 flags one. No `snap/**` change, so the snap built from this branch is the same as main's.
**Branch:** `spec/w31-ci-hygiene`, off `origin/main` at `c4abe30` (W-29 merged).
**The maintainer's word:** W-29 Q4, 2026-12-09: «Yes, one item for both». The two parts are W-29 F1 (the secret) and W-15 F1 (the glob).

## 1. Problem

**1a. A secret is expanded into a run script.** `.github/workflows/pr-build-snap.yml`, step "Configure Launchpad credentials", line 51:

```yaml
printf '%s\n' "${{ secrets.LAUNCHPAD_CREDENTIALS }}" > ~/.local/share/snapcraft/launchpad-credentials
```

GitHub evaluates `${{ }}` expressions in `run:` and substitutes the values into a temporary shell script before the shell runs it ([script injections](https://docs.github.com/en/actions/concepts/security/script-injections): "the `run` command executes within a temporary shell script on the runner. Before the shell script is run, the expressions inside `${{ }}` are evaluated and then substituted with the resulting values"). So the credential is written as source text into a script file on the runner, and the shell parses it: a `"`, `` ` `` or `$(` in the value would be run as shell syntax. The file is written by the builtin `printf`, so today the value is not in any process's argument list. But nothing stops a later edit from handing it to an external command, which GitHub warns against: "Avoid passing secrets between processes from the command line … Command-line processes may be visible to other users (using the `ps` command)" ([using secrets](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/use-secrets)). GitHub recommends the intermediate environment variable instead: its value "is stored in memory and used as a variable, and doesn't interact with the script generation process" ([secure use](https://docs.github.com/en/actions/reference/security/secure-use)).

Log masking does not make this safe. GitHub's redaction "largely relies on finding an exact match for the specific secret value", and it warns that structured values reduce "the probability the secrets will be properly redacted" ([secure use](https://docs.github.com/en/actions/reference/security/secure-use)). The Launchpad credential is a multi-line, key/value file. This design does not rely on masking at all.

**1b. The hub fixture scripts are not linted in CI.** `lint-test.yml`'s shellcheck targets are `spike/bin/* snap/hooks/* tests/*.sh tests/hub/*.sh tests/ezviz/*.sh`. The glob `tests/hub/*.sh` does not reach `tests/hub/fixtures/*.sh`: eight responder scripts, among them W-15's `ha-check-responder.sh`. They are linted only on the laptop.

## 2. Survey (every `secrets.` use, `origin/main` at `c4abe30`)

| File | Line | Where the expression sits | Verdict |
|---|---|---|---|
| `pr-build-snap.yml` | 51 | inside `run:` | **the defect (1a)** |
| `pr-build-snap.yml` | 120 | step `env:` `SNAPCRAFT_STORE_CREDENTIALS` | fine |
| `lp-sweep.yml` | 40 | step `env:` `LAUNCHPAD_CREDENTIALS` | fine; this step is the pattern D1 copies |
| `promote-beta.yml` | 34 | job `env:` | fine |
| `release-on-merge.yml` | 41 | job `env:` | fine |
| `block-fork-prs.yml` | 23 | `with: github-token:` of `actions/github-script` | fine (an action input, not script text) |

The brief named "build-and-release" and "cleanup". No workflow file has those names. `build-and-release` is the job id inside `pr-build-snap.yml`, and the cleanup is `lp-sweep.yml`'s step. Both are covered above. `.github/actions/` does not exist, so there are no composite actions to check.

`tests/hub/fixtures/` holds eight `*.sh` files. With shellcheck 0.9.0 (the laptop's), `shellcheck --severity=warning -x tests/hub/fixtures/*.sh` exits 0 with no findings.

## 3. Decisions

**D1. The secret reaches the file through a step `env:` variable, and the file is written under `umask 077`.** The step becomes:

```yaml
- name: Configure Launchpad credentials
  env:
    LAUNCHPAD_CREDENTIALS: ${{ secrets.LAUNCHPAD_CREDENTIALS }}
  run: |
    set -euo pipefail
    umask 077
    mkdir -p ~/.local/share/snapcraft
    # Trailing newline matters (see the git history of this line): `%s\n`.
    printf '%s\n' "$LAUNCHPAD_CREDENTIALS" > ~/.local/share/snapcraft/launchpad-credentials
```

*Reason:* this is GitHub's documented pattern (§1a), and it is what `lp-sweep.yml` already does, so the repo has one way to do it. The value then never becomes script text and is never parsed by the shell. `umask 077` makes the file (and any directory `mkdir -p` creates) owner-only. The path does not change: snapcraft reads `~/.local/share/snapcraft/launchpad-credentials`, and so does `remote-build.sh:293`, which passes it to `lp-cleanup.py`. `printf` stays a builtin with `%s\n`. The newline fix from #191 is kept.

**D2. A new step, "Remove Launchpad credentials", runs right after the build step with `if: ${{ always() }}` and runs `rm -f ~/.local/share/snapcraft/launchpad-credentials`.** *Reason:* `lp-sweep.yml` removes its file in the same step. Here the file must outlive its step, because the build step that reads it is a separate step. No later step needs the Launchpad credential: the log dump reads snapcraft's logs, and the upload uses `SNAPCRAFT_STORE_CREDENTIALS`. So the file lives only for the build. `always()` makes the removal run when the build fails or is cancelled too. This is defence in depth: the design does not depend on how long the runner VM lives. The step is placed between "Remote-build all archs" and "Dump snapcraft log", which keeps `artifact-step.test.sh` A1 (upload after `release`, before the sticky comment) unchanged.

**D3. Only `pr-build-snap.yml` changes for the secret; the other four workflows stay as they are.** *Reason:* the survey (§2) finds no other expression in `run:` or in script text. Changing correct files would only add review load.

**D4. A static test, `.github/scripts/w31-workflows.test.sh` (bash and yq, the same shape as `w29-workflows.test.sh`), keeps the defect from coming back.** It takes an optional workflows directory (default `../workflows`), reads each file on stdin (a strictly confined yq cannot open `/tmp`), and checks these rules:

- **S1 (every `*.yml`/`*.yaml` in the directory):** every string value that holds a `${{` followed anywhere later by `secrets` (case-insensitive: `secrets.X`, `secrets['X']`, `toJSON(secrets)`, any spacing) sits at an **allowed position**. The allowed positions are: a value directly under an `env:` map (workflow, job or step), a value directly under a step's `with:` map whose key is not `script`, and a value under `jobs.<id>.secrets` (reusable-workflow calls). Every other position fails, and the test names the file and the yq path: `run`, `with.script`, `name`, `if`, a `shell` and so on.
- **S2 (vacuity):** the directory holds at least one workflow file, every file parses, and the count of allowed secret uses equals 6 (§2's five fine uses plus D1's new `env:`). A seventh use fails the test until the count is raised, so a new secret use is a deliberate edit.
- **P1:** the step named "Configure Launchpad credentials" has `env.LAUNCHPAD_CREDENTIALS` equal to `${{ secrets.LAUNCHPAD_CREDENTIALS }}`. Its run holds `umask 077` on a line before the `printf '%s\n' "$LAUNCHPAD_CREDENTIALS" >` line.
- **P2:** exactly one step runs `rm -f ~/.local/share/snapcraft/launchpad-credentials`. Its `if` is `${{ always() }}`, and it comes after the step with `id: build`.
- **L1:** `lint-test.yml`'s shellcheck targets include `tests/hub/fixtures/*.sh` (D6).
- **L2:** `lint-test.yml`'s `pull_request.paths` include `.github/workflows/**` (D7).

*Reason for an allowlist by position:* a blocklist of `run:` alone would miss `github-script`'s `script:`, which has the same substitution problem in JavaScript. An allowlist fails closed on any new place. The match is on `${{ … secrets` and not on the exact `secrets.NAME` form, so the index and function forms are caught too. Its one false-positive case fails safe: a run that holds an unrelated `${{ }}` and also the word "secrets" in the same string. No current run does (`grep secrets` finds only §2's six lines). The test runs in CI with no new wiring: lint-test's "Run .github/scripts unit tests" step runs every `.github/scripts/*.test.sh`, and the no-exclusion shellcheck step lints it.

**D5. A mutation script, `.github/scripts/w31-workflows.mutate.sh`, proves the test bites.** It follows `lp-cleanup.mutate.sh`: each mutant copies `.github/workflows/` to a temp directory, applies one `perl` substitution, reports `NOT APPLIED` if the copy is unchanged, then runs the test on the copy and needs it red. It exits 0 only if every mutant is killed. It is not a `*.test.sh`, so it runs by hand and its output is the build evidence.

| Mutant | Change | Rule that must go red |
|---|---|---|
| M1 | **the original defect**: the D1 `printf` takes `"${{ secrets.LAUNCHPAD_CREDENTIALS }}"` again (the `env:` stays) | S1 |
| M2 | M1 without spaces, `${{secrets.LAUNCHPAD_CREDENTIALS}}` | S1 |
| M3 | M1 in index form, `${{ secrets['LAUNCHPAD_CREDENTIALS'] }}` | S1 |
| M4 | a run in **`release-on-merge.yml`** gets `${{ secrets.SNAPCRAFT_STORE_CREDENTIALS }}` appended to `V="${{ steps.meta.outputs.version }}"` | S1 (proves that every file is scanned, not only the PR build) |
| M5 | the sticky comment's `with.script` gets `const t = '${{ secrets.GITHUB_TOKEN }}';` | S1 (proves `script` is not allowed) |
| M6 | `umask 077` removed from the credentials step | P1 |
| M7 | the removal step's `if: ${{ always() }}` removed | P2 |
| M8 | `tests/hub/fixtures/*.sh` removed from the shellcheck targets | L1 |
| M9 | `.github/workflows/**` removed from lint-test's paths | L2 |
| M10 | the test run on an empty directory | S2 |

**D6. The shellcheck targets gain `tests/hub/fixtures/*.sh`, in the existing first invocation.** The line becomes `targets=(spike/bin/* snap/hooks/* tests/*.sh tests/hub/*.sh tests/hub/fixtures/*.sh tests/ezviz/*.sh)`. *Reason:* this is the change the item asks for. The fixtures are test scripts like their neighbours in `tests/hub/*.sh`, so they get the same flags. That invocation's `-e SC2148,SC2034,SC2164` exclusions then cover the fixtures too, but under 0.9 the fixtures need none of them (§2). The install step also prints `shellcheck --version`, and the shellcheck step prints its expanded `targets` (one `printf` line) before it runs, so the CI log shows which version checked which files.

**D7. lint-test's `pull_request.paths` gains `.github/workflows/**`.** The two existing entries `.github/workflows/pr-build-snap.yml` and `.github/workflows/lp-sweep.yml` stay. *Reason:* today a PR that changes only `release-on-merge.yml`, `promote-beta.yml` or `block-fork-prs.yml` does not run lint-test, so it would not run D4's check. That would leave the gap open for exactly the files S1 must guard. The two explicit entries stay because `artifact-step.test.sh` A8 and `w29-workflows.test.sh` W7 match them literally. Removing them would mean rewriting other wishes' tests for no gain.

**D8. Fixture warnings: fix them at the source. Exclude only with a line-level `# shellcheck disable=SCxxxx` that names a reason, and never with a new invocation-wide `-e`.** *Reason:* the fixtures are this repo's own small scripts, and 0.9 finds nothing in them, so any 0.11 finding is expected to be small. A fix keeps the fixture honest. A widened `-e` would also silence the code in every other target of that invocation. A line-level disable is allowed only where the flagged construct is the fixture's purpose (for example, a responder that must emit a literal `$`). The reason goes on the directive's line.

**D9. CI on the PR is the binding shellcheck 0.11 check; a laptop pass is not evidence.** The laptop has shellcheck 0.9.0. The CI runner is ubuntu-26.04 with shellcheck 0.11 (D6's `--version` line will show it). Findings that only 0.11 reports are caught by lint-test on this branch's PR, which D7 and the existing `tests/**` filter both trigger. Before pushing, the implementer *may* pre-check with 0.11 (an ubuntu 26.04 container's `apt` shellcheck, or upstream's v0.11.0 static release unpacked in the scratchpad). A pre-check pass is reported as a pre-check, never as the result.

**D10. The wider unlinted shell files are out of scope and are recorded as a follow-up.** CI's shellcheck also does not reach `tests/hub/lockdown/*.sh` (10 files), `tests/arm64-vm/**/*.sh`, `tests/lib/*.sh`, or the stubs under `tests/hub/fixtures/*-stub/` and `stub/` (extensionless sh/bash scripts, plus `lockdown-stub/bin/hub-fw-shield.sh` and `lockdown-stub/exec/ssh-exec.sh`, which `fixtures/*.sh` does not reach). *Reason:* the item names the hub fixture scripts only. With 0.9, `tests/hub/lockdown/*.sh`, `tests/arm64-vm` and the shell stubs show no findings. `tests/lib/harness-arch.sh:4` shows one, SC2034 (`HOST_ARCH` appears unused). One stub, `power-stub/journalctl`, is Python, so a blanket stub glob would fail with SC1071. Widening the glob is easy but has its own decisions, so it goes to the controller as a follow-up (§6), not into this branch.

## 4. Behaviour after the change

- The Launchpad credential reaches the runner as an environment variable of one step. It is written to the same file path as before, owner-only, and is removed right after the build, whatever the outcome.
- No workflow in `.github/workflows/` holds a secret expression anywhere but `env:`, a non-script `with:` input or `jobs.<id>.secrets`. A PR that adds one fails lint-test, and any workflow change runs lint-test.
- CI shellchecks the eight hub fixture scripts with the same flags as `tests/hub/*.sh`.
- The PR build's behaviour is otherwise unchanged. The `.github/**` change triggers a full PR build, which is the end-to-end proof that snapcraft still authenticates (S4).

## 5. Acceptance steps (all agent steps; none needs the maintainer)

- **S1** — Agent: on the branch, `bash .github/scripts/w31-workflows.test.sh` exits 0, and every rule (S1, S2, P1, P2, L1, L2) prints `ok`. On `origin/main` (`c4abe30`), the same test fails S1 on `pr-build-snap.yml` at the configure step's `run`, and fails P1, P2, L1 and L2.
- **S2** — Agent: `bash .github/scripts/w31-workflows.mutate.sh` prints `killed` for M1–M10 and `All mutants killed.`, exit 0.
- **S3** — Agent: the existing suites still pass on the branch: every `.github/scripts/*.test.sh` (`artifact-step`, `w29-workflows` and the rest), and `shellcheck --severity=warning -x .github/scripts/*.sh` with no exclusions.
- **S4** — Agent: on the branch's PR, the `PR Build Snap` run's "Configure Launchpad credentials" step succeeds. Its log shows `$LAUNCHPAD_CREDENTIALS`, not a value. The remote build gets past Launchpad authentication: the build step reaches Launchpad builds, and an auth failure would show at `remote-build` start. "Remove Launchpad credentials" runs and succeeds.
- **S5** — Agent: on the branch's PR, the `Lint & test` run is green on ubuntu-26.04. Its log shows shellcheck 0.11.x from the `--version` line, `tests/hub/fixtures/*.sh` among the targets the shellcheck step expanded (D6's `targets` line), and the w31 test's `ok` lines.

## 6. Follow-ups (not in this wish)

*(rev 2)* The controller ruled on Q1: F-a and F-b stay out of this wish and become follow-ups on the item. Chim takes follow-ups only from the build stage on, so they are recorded then, with the facts below.

- **F-a:** widen CI shellcheck to `tests/hub/lockdown/*.sh`, `tests/arm64-vm/**/*.sh`, `tests/lib/*.sh` and the shell stubs, the latter selected by shebang. Fix `tests/lib/harness-arch.sh:4` SC2034 (D10). *(rev 2) Note: the survey numbers are in D10; shellcheck 0.11 has not been run on any of these files.*
- **F-b:** `pr-build-snap.yml`'s "Dump snapcraft log" step folds up to 50 KB of snapcraft's log into a **public PR comment** through `github-script`. Log masking applies to the Actions log, not to text that a step posts as a comment. If a snapcraft log ever held credential material, it would be published. Not observed, and not verified either way. Worth a look: grep a real failed-build log for the credential's key names, without printing values. *(rev 2) Note: checked 2026-12-09 on the two posted comments that hold a log (PRs 7 and 8). Neither holds a token, an OAuth key or an Authorization header. "credential" appears only on the line naming the credentials file's path. But each names the Launchpad account 4 times (in `~<owner>/+git/snapcraft-frigate-<id>` paths) and shows runner paths. GitHub documents redaction for workflow logs and job outputs only. The comment body is read from a file and posted through the API, so treat it as unmasked.*
- **F-c:** several `run:` lines expand non-secret step outputs and event fields inline (`${{ steps.meta.outputs.archs }}`, `${{ github.event.pull_request.number }}`, and `release-on-merge.yml`'s `V=`/`PR=`). Their values come from this repo's own `snapcraft.yaml` or are numbers, so this is not an injection path today. The same env-variable pattern would remove the class entirely.

## 7. NOT PROVEN (and what would prove it)

- That shellcheck 0.11 passes the eight fixtures: only 0.9 was run. S5 proves it.
- That snapcraft's remote build accepts the file written from the env variable: the bytes should be the same as the inline form, apart from shell interpretation of characters in the value, which the inline form did and the env form does not. S4 proves it.
