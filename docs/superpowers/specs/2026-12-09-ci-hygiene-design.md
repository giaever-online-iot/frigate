# W-31 Design Spec — CI hygiene: the Launchpad secret off the run script, and shellcheck for the hub fixtures

**Date:** 2026-12-09
**Status:** rev 7, for re-review. Rev 1 (`b847360`); rev 2 (`39c7b8c`) added the controller's Q1 ruling as notes on F-a and F-b in §6, marked *(rev 2)*.
**Revision 3:** takes every finding of the review of rev 2 (W-31 A1, verdict revise), each change marked *(rev 3)*. SF1–SF4 tighten D4's S1: the `env` context, `explode(.)`, `with.args`/`with.entrypoint` refused, matching across newlines. D5 gains mutants M11–M16. N1–N8 sharpen acceptance S1/S4, D2's removal step and its `always()`, D4's scope and exact path shapes, F-b and §7. No other decision changed.
**Revision 4:** takes the re-check of rev 3 (W-31 A2, approve_with_changes), each change marked *(rev 4)*. R1: S1b collects secret-bearing env names to a fixed point, and mutant M17 tests it. R2: the collected names go into S1b's pattern as quoted regex literals. The A2 observation: one clause in D4's scope says that a value exported through `$GITHUB_ENV` is out of reach of any static check. Nothing else changed.
**Revision 5:** records the controller's ruling on the plan review's SF1 (W-31 A3, option a), each change marked *(rev 5)*. S1b now also fails any other use of the whole `env` context, such as `toJSON(env)` or `env[format(…)]`, in a file that holds a secret-bearing env name (D4). New mutant M18 (D5). Acceptance S2 now covers M1–M18. Nothing else changed.
**Revision 6:** takes the re-check of rev 5 (W-31 A4 R1), each change marked *(rev 6)*. S1b also catches `env.*`, the object filter (D4). New mutant M19 (D5). Acceptance S2 now covers M1–M19. Nothing else changed.
**Revision 7:** records the controller's ruling on W-31 Q2 (after the final branch review), each change marked *(rev 7)*. S1b's span from `${{` to `env` may be empty, so `${{env.NAME}}` with no space is caught, and `env` must not follow a name character, `.` or `-` (D4). S1a also treats `github.token` / `github['token']` (GITHUB_TOKEN) like `secrets` (D4). New mutants M20–M21 (D5). Acceptance S2 now covers M1–M21. Nothing else changed.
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

**D2. A new step, "Remove Launchpad credentials", runs right after the build step with `if: ${{ always() }}` and runs `f=~/.local/share/snapcraft/launchpad-credentials; rm -f "$f"; test ! -e "$f"`.** *(rev 3, N4)* The `test ! -e` makes the step check its own result: it is green only if the file is gone, not merely if `rm -f` returned 0. *Reason:* `lp-sweep.yml` removes its file in the same step. Here the file must outlive its step, because the build step that reads it is a separate step. No later step needs the Launchpad credential: the log dump reads snapcraft's logs, and the upload uses `SNAPCRAFT_STORE_CREDENTIALS`. So the file lives only for the build. `always()` makes the removal run when the build fails or is cancelled too. *(rev 3, N5)* GitHub's docs recommend `if: ${{ !cancelled() }}` over `always()` for "regardless of success or failure" steps. That alternative is wrong here on purpose: the removal must also run when the run is cancelled, and `rm -f` plus `test` cannot hang, which is the risk the recommendation guards against. Do not "fix" it to `!cancelled()`. This is defence in depth: the design does not depend on how long the runner VM lives. The step is placed between "Remote-build all archs" and "Dump snapcraft log", which keeps `artifact-step.test.sh` A1 (upload after `release`, before the sticky comment) unchanged.

**D3. Only `pr-build-snap.yml` changes for the secret; the other four workflows stay as they are.** *Reason:* the survey (§2) finds no other expression in `run:` or in script text. Changing correct files would only add review load.

**D4. A static test, `.github/scripts/w31-workflows.test.sh` (bash and yq, the same shape as `w29-workflows.test.sh`), keeps the defect from coming back.** It takes an optional workflows directory (default `../workflows`), reads each file on stdin (a strictly confined yq cannot open `/tmp`), and checks these rules:

- **S1 (every `*.yml`/`*.yaml` in the directory):** the test scans each file **after `explode(.)`** *(rev 3, SF2)*, so a YAML alias (`- run: *tok`, where `tok` anchors a secret-bearing `env:` value) is seen at the place it is used, not only where it is anchored. GitHub Actions supports anchors and aliases. Then:
  - **S1a, secrets:** every string value that holds a `${{` followed anywhere later by `secrets` sits at an **allowed position**. The match is case-insensitive and crosses newlines: the regex carries `(?is)` *(rev 3, SF4)*, because Go's `.` does not match `\n` without `s`. It catches `secrets.X`, `secrets['X']`, `toJSON(secrets)`, any spacing, and an expression split over two lines. *(rev 7)* `github.token` and `github['token']` (any spacing, any case) are GITHUB_TOKEN, the same credential as `secrets.GITHUB_TOKEN`, so S1a treats them like `secrets`: the regex's `secrets` becomes `(secrets|github\s*(\.\s*token|\[\s*['"]token['"]\s*\])([^A-Za-z0-9_-]|$))`, whose name boundary keeps `github.token_x` out, and an `env:` key whose value holds it is secret-bearing for S1b.
  - **S1b, the `env` context** *(rev 3, SF1)*: first the test collects the names of every `env:` key (at an allowed `env` position below) whose value holds a secret expression. *(rev 4, R1)* It collects them to a fixed point: a name also counts if its value holds an `env` reference (the form below) to a name already collected, and the collection repeats until a pass adds nothing new. So a chain like job `env: A: ${{ secrets.X }}`, step `env: B: ${{ env.A }}`, `run: echo "${{ env.B }}"` is caught: B is collected on the second pass. *(rev 4, R2)* The collected names go into the pattern as quoted regex literals, with every regex metacharacter escaped, including `-` and `.`. GitHub's docs show names like `env.VARIABLE-NAME`, so names are not limited to `[A-Za-z0-9_]`, and the boundary after a name is `([^A-Za-z0-9_-]|$)`. Then every string that holds `${{` followed later by `env.NAME` or `env['NAME']`/`env["NAME"]` for one of those names must also sit at an allowed position. This is case-insensitive, crosses newlines, and only a name boundary may follow the name. It closes the back door `printf '%s\n' "${{ env.LAUNCHPAD_CREDENTIALS }}"`, which puts the value into the generated script without any `secrets` text. GitHub documents that the `env` context is interpolated into any step key except `id` and `uses`. The names are collected per file, across jobs, which fails safe. Today the only `${{ env.` use is `with.path: ${{ env.SNAP_NAME }}*.snap`, and `SNAP_NAME` holds no secret, so S1b causes no false positive.
    *(rev 5, A3 SF1, the controller's ruling)* In a file that holds at least one secret-bearing env name, S1b also matches **any other use of the whole `env` context** inside an expression: `env` followed by neither `.` nor a quoted literal index, or followed by `.*` (an object filter) *(rev 6)*. Examples are `toJSON(env)`, `toJSON( env )`, `${{ env }}` and `env[format('{0}', 'T')]`. GitHub's `env` context holds the job's and step's env values, so `toJSON(env)` writes every secret-bearing value into the generated script. It is the `env` counterpart of `toJSON(secrets)`, which S1a already catches. The added alternative after `env\s*` is `[^.\[\sA-Za-z0-9_-]|\[\s*[^'"\s]|$`, preceded by `\.\s*\*|` *(rev 6)*: GitHub's `*` syntax on an object makes `env.*` every env value, the same leak as `toJSON(env)`. For S1b the span from `${{` to `env` is `([^}]|\}[^}])*` instead of `.*`, so the match stays inside one expression (newlines included). Without that, a shell `env | sort` after an unrelated `${{ … }}` in the same run would be a hit. *(rev 7)* The span may be empty, and when it is not it ends in a character that is not a name character, `.` or `-` (`\$\{\{(([^}]|\}[^}])*[^A-Za-z0-9_.-])?env`), so `${{env.NAME}}` with no space is caught while `github.env` and `inputs.my-env` are not hits. These still pass: `env.TX`, `env.OTHER`, `env['OTHER']` (names not collected), `with.path: ${{ env.SNAP_NAME }}*.snap`, `github.event_name` and `inputs.environment`. No workflow uses the whole `env` context today (`grep -rn 'toJSON(env)\|env\[' .github/workflows` is empty), so this is a regression guard.
  - **Allowed positions, as exact yq path shapes** *(rev 3, N7)*: `env.K`, `jobs.J.env.K`, `jobs.J.steps.N.env.K`, `jobs.J.steps.N.with.K` where K is not `script`, `args` or `entrypoint` *(rev 3, SF3)*, and `jobs.J.secrets.K` (reusable-workflow calls). The test checks the path's length and every fixed segment, not just the parent key's name. So `jobs.J.container.env.K`, `jobs.J.services.S.env.K` and any deeper `env` fail closed; they can be allowed by a later, deliberate edit. Every other position fails, and the test names the file and the path: `run`, `with.script`, `with.args`, `name`, `if`, `shell` and so on.
  - *Why `args` and `entrypoint`* *(rev 3, SF3)*: for a Docker step (`uses: docker://…` or a Docker action), GitHub passes `with.args` and `with.entrypoint` to the container's `ENTRYPOINT`, which puts them on a command line. The item says "never on a command line". No current workflow uses either key, so no count changes.
  - *Implementation note (from the spec's prototype, yq v4.49.2):* inside a yq string literal `\b` is not a regex word boundary. Write the name boundary as `([^A-Za-z0-9_-]|$)` instead (*(rev 4, R2)*: `-` added, because names may contain it). *(rev 4)* Better still: build the pattern in bash and pass it with `PAT=… yq '… test(strenv(PAT))'`. Then no yq string-literal escaping applies. A rev 4 prototype built this way, on a scratch chain `A` → `B` → `VARIABLE-NAME`, collected all three in 4 passes (the 4th added nothing). It flagged runs using `${{ env.B }}` and `${{ env['VARIABLE-NAME'] }}`, and did not flag `${{ env.BX }}` or `${{ env.VARIABLE }}`. With that boundary, the prototype on a scratch workflow flagged the aliased run, the two-line run, `env.T`, `ENV['TOP']`, `with.args` and `jobs.a.container.env.C`. It passed `with.github-token`, the step `env.OK` and `${{ env.SNAP_NAME }}`.
- **S2 (vacuity):** the directory holds at least one workflow file, every file parses, and the count of allowed secret uses equals 6 (§2's five fine uses plus D1's new `env:`). A seventh use fails the test until the count is raised, so a new secret use is a deliberate edit.
- **P1:** the step named "Configure Launchpad credentials" has `env.LAUNCHPAD_CREDENTIALS` equal to `${{ secrets.LAUNCHPAD_CREDENTIALS }}`. Its run holds `umask 077` on a line before the `printf '%s\n' "$LAUNCHPAD_CREDENTIALS" >` line.
- **P2:** exactly one step's run removes the credentials file and then checks that it is gone: `rm -f "$f"` followed by `test ! -e "$f"` *(rev 3, N4)*, with `f` the credentials path. Its `if` is `${{ always() }}`, and its index is greater than that of the step with `id: build`.
- **L1:** `lint-test.yml`'s shellcheck targets include `tests/hub/fixtures/*.sh` (D6).
- **L2:** `lint-test.yml`'s `pull_request.paths` include `.github/workflows/**` (D7).

*Reason for an allowlist by position:* a blocklist of `run:` alone would miss `github-script`'s `script:`, which has the same substitution problem in JavaScript. An allowlist fails closed on any new place. The match is on `${{ … secrets` and not on the exact `secrets.NAME` form, so the index and function forms are caught too. Its one false-positive case fails safe: a run that holds an unrelated `${{ }}` and also the word "secrets" in the same string. No current run does (`grep secrets` finds only §2's six lines). *Scope* *(rev 3, N6)*: only `.github/workflows/` is scanned. `.github/actions/` does not exist. If a composite action is added later, a secret can reach it only as an input, because the `secrets` context "is not available for composite actions" (GitHub contexts reference). So the risk there would take the form `${{ inputs.* }}` in a composite `run`, which S1's match cannot see; such an action would need its own rule. *(rev 4)* A value a run exports through `$GITHUB_ENV` reaches later steps' `env` context at run time, with no `env:` key in the file. No static check can see that, so it is out of reach of this test by design. The test runs in CI with no new wiring: lint-test's "Run .github/scripts unit tests" step runs every `.github/scripts/*.test.sh`, and the no-exclusion shellcheck step lints it.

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
| M11 *(rev 3, SF1)* | the D1 `printf` takes `"${{ env.LAUNCHPAD_CREDENTIALS }}"` (the env back door) | S1b |
| M12 *(rev 3, SF2)* | the configure step's env value gets an anchor (`&lp`), and a new step `- run: *lp` is added | S1a (only with `explode`) |
| M13 *(rev 3, SF3)* | a new step `uses: docker://alpine` with `with.args: ${{ secrets.LAUNCHPAD_CREDENTIALS }}` | S1a |
| M14 *(rev 3, SF4)* | M1 split across two lines: `"${{` at the end of one line, `secrets.LAUNCHPAD_CREDENTIALS }}"` on the next | S1a (only with `(?is)`) |
| M15 *(rev 3, N8)* | the removal step deleted | P2 (exactly one) |
| M16 *(rev 3, N8)* | the removal step moved to before the step with `id: build` | P2 (after build) |
| M17 *(rev 4, R1)* | the configure step's `env:` gains `B: ${{ env.LAUNCHPAD_CREDENTIALS }}`, and its `printf` takes `"${{ env.B }}"` | S1b (only with the fixed point) |
| M18 *(rev 5)* | the D1 `printf` takes `"${{ toJSON(env) }}"` | S1b (only with the whole-`env` alternative) |
| M19 *(rev 6)* | the D1 `printf` takes `"${{ join(env.*, ',') }}"` | S1b (only with the `.*` alternative) |
| M20 *(rev 7)* | M11 without spaces: the D1 `printf` takes `"${{env.LAUNCHPAD_CREDENTIALS}}"` | S1b (only with the optional span) |
| M21 *(rev 7)* | a new step whose run is `echo "${{ github.token }}"` | S1a (only with the `github.token` alternative) |

**D6. The shellcheck targets gain `tests/hub/fixtures/*.sh`, in the existing first invocation.** The line becomes `targets=(spike/bin/* snap/hooks/* tests/*.sh tests/hub/*.sh tests/hub/fixtures/*.sh tests/ezviz/*.sh)`. *Reason:* this is the change the item asks for. The fixtures are test scripts like their neighbours in `tests/hub/*.sh`, so they get the same flags. That invocation's `-e SC2148,SC2034,SC2164` exclusions then cover the fixtures too, but under 0.9 the fixtures need none of them (§2). The install step also prints `shellcheck --version`, and the shellcheck step prints its expanded `targets` (one `printf` line) before it runs, so the CI log shows which version checked which files.

**D7. lint-test's `pull_request.paths` gains `.github/workflows/**`.** The two existing entries `.github/workflows/pr-build-snap.yml` and `.github/workflows/lp-sweep.yml` stay. *Reason:* today a PR that changes only `release-on-merge.yml`, `promote-beta.yml` or `block-fork-prs.yml` does not run lint-test, so it would not run D4's check. That would leave the gap open for exactly the files S1 must guard. The two explicit entries stay because `artifact-step.test.sh` A8 and `w29-workflows.test.sh` W7 match them literally. Removing them would mean rewriting other wishes' tests for no gain.

**D8. Fixture warnings: fix them at the source. Exclude only with a line-level `# shellcheck disable=SCxxxx` that names a reason, and never with a new invocation-wide `-e`.** *Reason:* the fixtures are this repo's own small scripts, and 0.9 finds nothing in them, so any 0.11 finding is expected to be small. A fix keeps the fixture honest. A widened `-e` would also silence the code in every other target of that invocation. A line-level disable is allowed only where the flagged construct is the fixture's purpose (for example, a responder that must emit a literal `$`). The reason goes on the directive's line.

**D9. CI on the PR is the binding shellcheck 0.11 check; a laptop pass is not evidence.** The laptop has shellcheck 0.9.0. The CI runner is ubuntu-26.04 with shellcheck 0.11 (D6's `--version` line will show it). Findings that only 0.11 reports are caught by lint-test on this branch's PR, which D7 and the existing `tests/**` filter both trigger. Before pushing, the implementer *may* pre-check with 0.11 (an ubuntu 26.04 container's `apt` shellcheck, or upstream's v0.11.0 static release unpacked in the scratchpad). A pre-check pass is reported as a pre-check, never as the result.

**D10. The wider unlinted shell files are out of scope and are recorded as a follow-up.** CI's shellcheck also does not reach `tests/hub/lockdown/*.sh` (10 files), `tests/arm64-vm/**/*.sh`, `tests/lib/*.sh`, or the stubs under `tests/hub/fixtures/*-stub/` and `stub/` (extensionless sh/bash scripts, plus `lockdown-stub/bin/hub-fw-shield.sh` and `lockdown-stub/exec/ssh-exec.sh`, which `fixtures/*.sh` does not reach). *Reason:* the item names the hub fixture scripts only. With 0.9, `tests/hub/lockdown/*.sh`, `tests/arm64-vm` and the shell stubs show no findings. `tests/lib/harness-arch.sh:4` shows one, SC2034 (`HOST_ARCH` appears unused). One stub, `power-stub/journalctl`, is Python, so a blanket stub glob would fail with SC1071. Widening the glob is easy but has its own decisions, so it goes to the controller as a follow-up (§6), not into this branch.

## 4. Behaviour after the change

- The Launchpad credential reaches the runner as an environment variable of one step. It is written to the same file path as before, owner-only, and is removed right after the build, whatever the outcome.
- No workflow in `.github/workflows/` holds a secret expression, or an `env` reference to a secret-bearing variable, anywhere but `env:`, a `with:` input other than `script`/`args`/`entrypoint`, or `jobs.<id>.secrets` *(rev 3)*. A PR that adds one fails lint-test, and any workflow change runs lint-test.
- CI shellchecks the eight hub fixture scripts with the same flags as `tests/hub/*.sh`.
- The PR build's behaviour is otherwise unchanged. The `.github/**` change triggers a full PR build, which is the end-to-end proof that snapcraft still authenticates (S4).

## 5. Acceptance steps (all agent steps; none needs the maintainer)

- **S1** — Agent: on the branch, `bash .github/scripts/w31-workflows.test.sh` exits 0, and every rule (S1a, S1b, S2, P1, P2, L1, L2) prints `ok`. *(rev 3, N1)* Then run the branch's test against main: `git archive origin/main .github/workflows | tar -x -C "$d"`, then `bash .github/scripts/w31-workflows.test.sh "$d/.github/workflows"`. It exits non-zero, and the red set is exactly S1a (on `pr-build-snap.yml`, the configure step's `run`), S2 (main has 5 allowed uses, not 6), P1, P2, L1 and L2.
- **S2** — Agent: `bash .github/scripts/w31-workflows.mutate.sh` prints `killed` for M1–M21 *(rev 7)* and `All mutants killed.`, exit 0.
- **S3** — Agent: the existing suites still pass on the branch: every `.github/scripts/*.test.sh` (`artifact-step`, `w29-workflows` and the rest), and `shellcheck --severity=warning -x .github/scripts/*.sh` with no exclusions.
- **S4** — Agent: on the branch's PR, the `PR Build Snap` run's "Configure Launchpad credentials" step succeeds. Its log shows `$LAUNCHPAD_CREDENTIALS`, not a value. The remote build gets past Launchpad authentication. *(rev 3, N4)* The concrete marker is `steps.build.outputs.snaps` ≥ 1: at least one snap was built on Launchpad and fetched, which needs an authenticated session. "Remove Launchpad credentials" runs and is green, which with its `test ! -e` means the file is gone.
- **S5** — Agent: on the branch's PR, the `Lint & test` run is green on ubuntu-26.04. Its log shows shellcheck 0.11.x from the `--version` line, `tests/hub/fixtures/*.sh` among the targets the shellcheck step expanded (D6's `targets` line), and the w31 test's `ok` lines.

## 6. Follow-ups (not in this wish)

*(rev 2)* The controller ruled on Q1: F-a and F-b stay out of this wish and become follow-ups on the item. Chim takes follow-ups only from the build stage on, so they are recorded then, with the facts below.

- **F-a:** widen CI shellcheck to `tests/hub/lockdown/*.sh`, `tests/arm64-vm/**/*.sh`, `tests/lib/*.sh` and the shell stubs, the latter selected by shebang. Fix `tests/lib/harness-arch.sh:4` SC2034 (D10). *(rev 2) Note: the survey numbers are in D10; shellcheck 0.11 has not been run on any of these files.*
- **F-b:** `pr-build-snap.yml`'s "Dump snapcraft log" step folds up to 50 KB of snapcraft's log into a **public PR comment** through `github-script`. Log masking applies to the Actions log, not to text that a step posts as a comment. If a snapcraft log ever held credential material, it would be published. *(rev 2) Note: checked 2026-12-09 on the two posted comments that hold a log (PRs 7 and 8). Neither holds a token, an OAuth key or an Authorization header. "credential" appears only on the line naming the credentials file's path. But each names the Launchpad account 4 times (in `~<owner>/+git/snapcraft-frigate-<id>` paths) and shows runner paths. GitHub documents redaction for workflow logs and job outputs only. The comment body is read from a file and posted through the API, so treat it as unmasked.*
- **F-c:** several `run:` lines expand non-secret step outputs and event fields inline (`${{ steps.meta.outputs.archs }}`, `${{ github.event.pull_request.number }}`, and `release-on-merge.yml`'s `V=`/`PR=`). Their values come from this repo's own `snapcraft.yaml` or are numbers, so this is not an injection path today. The same env-variable pattern would remove the class entirely.

## 7. NOT PROVEN (and what would prove it)

- That shellcheck 0.11 passes the eight fixtures: only 0.9 was run. S5 proves it.
- That snapcraft's remote build accepts the file written from the env variable: the bytes should be the same as the inline form, apart from shell interpretation of characters in the value, which the inline form did and the env form does not. S4 proves it for the PR build. *(rev 3, N3)* The env-form bytes have already authenticated once: `lp-sweep.yml` run 48221239925 (main, workflow_dispatch, 2026-12-09 03:29Z, conclusion success; this spec re-checked those facts with `gh run view`) wrote the same secret with the same `printf '%s\n' "$LAUNCHPAD_CREDENTIALS"` under `umask 077`. `lp-cleanup.py` then loaded it against production Launchpad and listed the recipes. According to the reviewer, that log's env block shows the name with the value masked (`***`).
- *(rev 3)* That GitHub accepts a `${{ }}` expression that spans two lines (M14's form). The `(?is)` flag costs nothing either way.
