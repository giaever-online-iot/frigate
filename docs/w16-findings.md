# W-16 verification battery (Task 10)

Measured at head `8183486` (branch `feat/w16-rtsp-login`; code is identical to `c5e7929`, `8183486` adds only the spec revision 4 text). Date: 2026-12-07. Everything ran on the maintainer's laptop under the shared suite lock. This is local evidence, not CI.

Tools: shellcheck 0.9.0 (local, `shellcheck --version`), shellcheck 0.11.0 (scratch venv, `shellcheck-py==0.11.0.1`, as CI runs it, ruling R24), Python 3.12.3, snapcraft 9.2.2. go2rtc pin (`snap/snapcraft.yaml`, v1.9.14): amd64 sha256 `32d616af226bd731678ffde328b94cfb94e30339bfefc469cfb76323144615a6`, arm64 `359fabade8a7a51e81a55fe6df6b0ef81764a5e1d63179577534eaaa71904b50`.

## Step 1: every CI suite

Command (as CI runs them; the suite loop without `set -e`, each suite with its own rc):

```
shellcheck --severity=warning -x -e SC2148,SC2034,SC2164 spike/bin/* snap/hooks/* tests/*.sh tests/hub/*.sh tests/ezviz/*.sh
for t in tests/*.test.sh tests/*/*.test.sh; do echo "== $t"; bash "$t"; done
python3 -m unittest discover -s tests -p "test_*.py"
python3 -m unittest discover -s tests/arm64-vm -p "test_*.py"
```

Result: 51 of 52 steps rc 0; one red, `tests/hub/serve.test.sh` (a pre-existing flake, see below). ok/FAIL counts per suite:

| suite | rc | ok | FAIL | SKIP |
|---|---|---|---|---|
| shellcheck 0.9.0 (local) | 0 | | | |
| tests/configure-ezviz.test.sh | 0 | 13 | 0 | 0 |
| tests/configure-rtsp.test.sh | 0 | 22 | 0 | 0 |
| tests/disk-guard.test.sh | 0 | 49 | 0 | 0 |
| tests/elf-census.test.sh | 0 | 7 | 0 | 0 |
| tests/frigate-db-quiesce.test.sh | 0 | 31 | 0 | 0 |
| tests/frigate-db-restore.test.sh | 0 | 20 | 0 | 0 |
| tests/go2rtc-auth.test.sh | 0 | 21 | 0 | 0 |
| tests/go2rtc-run.test.sh | 0 | 80 | 0 | 0 |
| tests/lib-go2rtc-logs.test.sh | 0 | 12 | 0 | 0 |
| tests/lib-rtsp-probe.test.sh | 0 | 16 | 0 | 0 |
| tests/lib-rtsp-settle.test.sh | 0 | 22 | 0 | 0 |
| tests/lib-rtsp-v12.test.sh | 0 | 24 | 0 | 0 (one `ok` line is named "-> SKIP (M1)": a verdict under test, not a skipped check) |
| tests/m7c-arch.test.sh | 0 | 142 | 0 | 0 |
| tests/m9-packaging.test.sh | 0 | 66 | 0 | 0 |
| tests/nginx-sources.test.sh | 0 | 16 | 0 | 0 |
| tests/pre-refresh.test.sh | 0 | 15 | 0 | 0 |
| tests/rtsp-credentials.test.sh | 0 | 34 | 0 | 0 |
| tests/snap-census.test.sh | 0 | 15 | 0 | 0 |
| tests/soak-sweep.test.sh | 0 | 58 | 0 | 0 |
| tests/w16-refresh.test.sh | 0 | 17 | 0 | 0 |
| tests/w23-packaging.test.sh | 0 | 25 | 0 | 0 |
| tests/wheel-census.test.sh | 0 | 9 | 0 | 0 |
| tests/arm64-vm/battery.test.sh | 0 | 36 | 0 | 0 |
| tests/arm64-vm/lib-checks.test.sh | 0 | 14 | 0 | 0 |
| tests/arm64-vm/vm.test.sh | 0 | 17 | 0 | 0 |
| tests/ezviz/probe-run.test.sh | 0 | 80 | 0 | 0 |
| tests/ezviz/serve-ezviz.test.sh | 0 | 53 | 0 | 0 |
| tests/hub/coverage.test.sh | 0 | 18 | 0 | 0 |
| tests/hub/ezviz-ledger.test.sh | 0 | 26 | 0 | 0 |
| tests/hub/ha-check.test.sh | 0 | 79 | 0 | 0 |
| tests/hub/lockdown-anon-check.test.sh | 0 | 46 | 0 | 0 |
| tests/hub/lockdown-conf-check.test.sh | 0 | 26 | 0 | 0 |
| tests/hub/lockdown-fallback.test.sh | 0 | 147 | 0 | 0 |
| tests/hub/lockdown-guard.test.sh | 0 | 157 | 0 | 0 |
| tests/hub/lockdown-health.test.sh | 0 | 51 | 0 | 0 |
| tests/hub/lockdown-inventory.test.sh | 0 | 39 | 0 | 0 |
| tests/hub/lockdown-mqtt-auth.test.sh | 0 | 46 | 0 | 0 |
| tests/hub/lockdown-runbook.test.sh | 0 | 47 | 0 | 0 |
| tests/hub/lockdown-shield.test.sh | 0 | 65 | 0 | 0 |
| tests/hub/make-clips.test.sh | 0 | 44 | 0 | 0 |
| tests/hub/make-config.test.sh | 0 | 233 | 0 | 0 |
| tests/hub/observe.test.sh | 0 | 122 | 0 | 0 |
| tests/hub/power-check.test.sh | 0 | 16 | 0 | 0 |
| tests/hub/probe.test.sh | 0 | 59 | 0 | 0 |
| **tests/hub/serve.test.sh** | **1** | 22 | **2** | 0 |
| tests/hub/ssh-exec.test.sh | 0 | 43 | 0 | 0 |
| tests/hub/watch.test.sh | 0 | 98 | 0 | 0 |
| tests/lib/harness-arch.test.sh | 0 | 15 | 0 | 0 |
| tests/lib/nginx-settle.test.sh | 0 | 12 | 0 | 0 |
| unittest tests/ (`test_*.py`) | 0 | Ran 49 tests, OK | | |
| unittest tests/arm64-vm | 0 | Ran 10 tests, OK | | |

(ok counts are `^ok` lines in the log; suites that print their own total, such as serve-ezviz, agree.)

### shellcheck 0.11 (CI's version, ruling R24)

`shellcheck --version` printed `version: 0.11.0`; the CI shellcheck command above: **rc 0**, no output.

### `CI=true bash tests/go2rtc-auth.test.sh`

rc 0, 21 ok, 0 SKIP (no SKIP line in the output).

### serve-ezviz (acceptance S3)

Separate run on the laptop under the lock: `serve-ezviz.test: 53 ok, 0 FAIL in 197 s of scenarios`, rc 0. The Step 1 loop's own run also gave 53 ok, 0 FAIL, not skipped.

## Pre-existing flake: tests/hub/serve.test.sh (ruling R29)

The fake-camera decode check intermittently reports one camera with fewer than 225 frames and HEVC decode errors ("Could not find ref with POC N", "Error constructing the frame RPS"). It is not caused by W-16.

- Battery run 1 (head `c5e7929`): cam1 `206 frames in 10s, 90 error lines`; FAIL `cam1: decoded at least 225 frames ... [want 1 got 0]` and `cam1: 0 decode error lines [want 0 got 90]`; cam2 and cam2_sub clean; rc 1.
- Battery run 2 (head `8183486`): cam2 `212 frames in 10s, 78 error lines`, the same two FAILs on cam2; cam1 and cam2_sub clean; rc 1 (a different camera, same signature).
- Re-runs of the suite alone on `8183486`, two: both rc 0, 24 ok, 0 FAIL, every camera 250 frames (cam2_sub 150), 0 error lines.
- The controller's comparison (R29): 3 runs on this branch, all green (cam1 250 frames, 0 errors); 3 runs on `origin/main` `95ea3b8` in a separate worktree, run 3 RED with the same signature on cam2 (209 frames, 84 "Could not find ref with POC" errors).

Conclusion: the flake reproduces on main without W-16 code. Likely cause (not investigated): ffmpeg 8.1.1 starting the decode mid-GOP of the looped H.265 clip. Not fixed here.

## Step 2: mutation run

`bash tests/w16.mutate.sh` under the lock: rc 0, **51 killed, 0 SURVIVED, 0 NOT APPLIED**. Mutants (all `killed`):

G1 validity tests the username only; G2 placeholder unquoted; G3 loopback force dropped; G4 FRIGATE placeholder accepted; G5 invalid kept in open; G6 username through ${}; G7 scope from the mode; G8 snap credential beats valid operator; G9 whitespace password valid; G10 empty-default reference valid; G11 default mode open; G12 default marker dir not the output dir (all by gen);
R1 -s instead of the non-whitespace test; R2 no D6 check; R3 regenerate on every start; R4 credentials dir only in auth (SF4); R5 notice ignores the scope; R6 CREDENTIALS_DIRECTORY not exported; R7 applied written before the D6 check; R8 bad mode accepted; R9 directory overwritten; R10 D3 pending flag ignored; R11 starting stamp not written (all by go2rtc-run);
P1 probe drops the token; P2 loopback accepted as LAN address; P3 refused reported as noanswer (by lib-rtsp-probe);
E-G6 username through ${} (V14); E-G12 no snap password written (by go2rtc-auth);
H1 restart on every set; H2 never restart on change; H3 no validation; H4 unset compared as open; H5 no first-start restart; H6 hook ignores the starting stamp (by configure-rtsp);
C1 loopback scope not recognised; C2 non-root allowed; C3 missing markers exit 0; C4 CR kept (by rtsp-credentials);
V1 SF4: PRE-W16 is a hard FAIL; V2 revert not caught; V3 never-started not caught; V4 loopback scope accepts 401; V5 lan accepts 200; V6 any anonymous LAN is OPEN; V7 stale markers accepted (by lib-rtsp-v12);
ST1 settle: OLDPID guard dropped; ST2 settle: active match loosened; ST3 settle: port anchor dropped; ST4 settle: MainPID 0 accepted; ST5 retry: retries a 401; ST6 retry: one try only (by lib-rtsp-settle).

The E-G6 mutant is reported as killed by go2rtc-auth (V14's mutation proof). The mutate script prints only the verdict line per mutant, so the suite's E7 FAIL lines are not in the log; they were not reproduced separately.

## Step 3: local build (ruling R20): NOT RUN

`snapcraft pack` (snapcraft 9.2.2, default LXD backend), once, under the lock, rc 1. First lines, verbatim:

```
Could not connect to API using pylxd. Falling back to command.
LXD requires additional permissions.
Recommended resolution: Ensure that the user is in the 'lxd' group.
```

No workaround attempted (no destructive mode, sudo or other backend). No .snap produced and no pre-W-16 snap fetched. The real build is Launchpad at the push.

## Not run

- Steps 4, 5, 6 (VM gate, refresh and nvr-safe): the gate VM is unreachable. `lxc info m8-gate` printed `Error: LXD unix socket "/var/snap/lxd/common/lxd/unix.socket" not accessible: permission denied`. They need a W-16 `.snap` (Step 3 failed) and a pre-W-16 `.snap`.
- CI itself: not run (nothing pushed).
- The hub was not touched (acceptance S5, S6, S7 pending).

Commands to run later (from the plan's Task 10, verbatim):

Step 4, full gate in the VM: check the VM first: `lxc info m8-gate` (if it is gone, stop: report blocked with what you saw). Follow the gate-VM lessons: `lxc start m8-gate`; `lxc exec m8-gate -- snap wait system seed.loaded`; `snap list frigate` shows nothing; no `/var/tmp/frigate-operator-config.stash`. Copy the tree and the W-16 `.snap` in, then `sudo tests/spike-smoke.sh` (full gate), all under the lock. Expected: `SPIKE SMOKE: ALL PASS`; every `w16:` and `rtsp V12:` line PASS; `== denials: N total, 0 unexpected ==`. Record the PASS/FAIL/SKIP counts against the last recorded full-gate baseline (`docs/m9-findings.md`) and every `w16:` line.

Step 5, refresh script in the VM: `snap remove --purge frigate`, then `sudo tests/w16-refresh.sh --old <frigate-pre-w16.snap> --new <W-16 .snap>` under the lock. Expected: exit 0. The line to expect is `PASS: w16-refresh: 4 revert: V12 reports pre-W-16 after revert (SF4 branch 2)` (R1: Task 8's own line governs). Stage 2 "D3 line logged once" is worth watching over a few runs.

Step 6, nvr-safe in the VM (the W-16 install left by Step 5): `sudo tests/spike-smoke.sh --nvr-safe`. Expected: `PASS: w16: rtsp V12: 401 (scope lan, source snap)` (R2), and the three harmlessness checks PASS.

Pre-W-16 snap for Step 5, in this order: (a) `snap download frigate --channel=latest/edge --basename=frigate-pre-w16` into a new `mktemp -d` (needs a Store login if the snap is private); (b) else the newest pre-W-16 evidence `.snap` on the laptop named in `docs/m9-findings.md`; (c) else `snapcraft pack` of `origin/main` in a separate scratch worktree under `.worktrees/`, under the lock. Record which, its revision or commit, and its sha256.

## Spec revision 4 (D3, D9)

The spec was first left unedited in this build (R28). Spec revision 4 (commit `8183486`, docs only) amends D3 and D9 to match the code:

- D3 (rulings R22, R27): the notice that a password was created survives a kill through a persistent `$SNAP_DATA/rtsp-d3.pending` flag (created before the password is generated, consumed after the generator), not an in-process variable. The notice is never lost; a kill exactly between the echo and the flag's removal prints it twice.
- D9 (rulings R25, R26): `go2rtc-run` writes `$SNAP_DATA/rtsp-access.starting` (the mode it read) on every start. The configure hook compares the requested mode with the applied marker, else with the starting stamp, and restarts go2rtc only on a difference, or when neither exists and go2rtc is active. This removes the redundant restart at install and first refresh. Residual race: if the hook reads before go2rtc-run has written the stamp, it falls back to the conservative restart (one extra restart).

## Fix wave 2 (branch review A9: revise)

The independent branch review of `5d233f24` asked for a fix wave: I1 (a stale applied marker skipped a needed restart), I2 (a credential file could break go2rtc's YAML, and go2rtc then runs on its defaults: an anonymous API and RTSP on every interface), m6 (the password generator was stubbed out of its test), and m1, m3, m4 recorded as follow-ups. Rulings R31 to R47 below record each decision. Commits, on top of `5d233f24`:

- I1: `04ca9a9`, `f99814a`.
- I2: `a2a2c82`, `a6ae075`, `156c197`, `e59ca36`, `7bfde15`, `43756a8`, `c34c8a0`. Six fix rounds; the sixth went past the five-round review cap under R46, because each refused shape had made the real go2rtc 1.9.14 run on its defaults. Four scoped re-reviews followed the first review; the last was clean (a 24000-tree fuzz found no accepted config that fails to parse or changes shape under substitution).
- m6: `b0384bb`.

## Battery on the fix-wave head (2026-12-08)

The full battery ran in CI form at `20678b882903101ee2d6e24a3943179e0041e60f` (fix wave 2 plus spec revision 5) under `flock -w 3600 /tmp/claude-1000/chim-suites.lock`. The first attempt timed out on the lock, because other sessions held it; that was not a test result. origin/main had not moved (`d9e9872`, already merged), so no new merge was needed.

- Every `.github/scripts/*.test.sh`, `tests/*.test.sh` and `tests/*/*.test.sh` gave rc 0. No log has a line that starts with `not ok` or `FAIL`. The words FAIL and SKIP that do appear are inside `ok` lines' test names (for example "predicate FAIL"). The one such SKIP is in a name too: lib-rtsp-v12's "pre-W-16 host without a LAN address -> SKIP (M1)". `tests/hub/serve.test.sh` was green on its first run, so the R29 flake did not recur.
- `python3 -m unittest discover -s tests`: Ran 62 tests, OK. `tests/arm64-vm`: Ran 10 tests, OK.
- ezviz helper suite (`PY=$(bash tests/ezviz/venv.sh)`, then discover in `tests/ezviz`): Ran 303 tests, OK.
- shellcheck 0.11.0 (`uvx --from shellcheck-py==0.11.0.1`), both of CI's commands: rc 0 and rc 0.
- `CI=true bash tests/go2rtc-auth.test.sh`: rc 0, 66 ok, 0 SKIP. E12 runs the real go2rtc-run and go2rtc 1.9.14 in `unshare -rn`.
- `tests/w16.mutate.sh`: rc 0, 85 killed, 0 SURVIVED, 0 NOT APPLIED. That is 51 before the fix wave, plus H7 to H9 (I1), the I2 and R36 to R46 mutants, and X7, X7b and X7c (m6).
- serve-ezviz: 70 ok, 0 FAIL.

| suite | rc | ok |
|---|---|---|
| .github/scripts/arch-gate.test.sh | 0 | 10 |
| .github/scripts/artifact-step.test.sh | 0 | 20 |
| .github/scripts/release-arch.test.sh | 0 | 28 |
| .github/scripts/remote-build.test.sh | 0 | 81 |
| .github/scripts/retry.test.sh | 0 | 8 |
| .github/scripts/snapcraft-close.test.sh | 0 | 8 |
| .github/scripts/snap-release.test.sh | 0 | 42 |
| tests/configure-ezviz.test.sh | 0 | 13 |
| tests/configure-rtsp.test.sh | 0 | 29 |
| tests/disk-guard.test.sh | 0 | 49 |
| tests/elf-census.test.sh | 0 | 7 |
| tests/frigate-db-quiesce.test.sh | 0 | 31 |
| tests/frigate-db-restore.test.sh | 0 | 20 |
| tests/go2rtc-auth.test.sh | 0 | 66 |
| tests/go2rtc-run.test.sh | 0 | 209 |
| tests/lib-go2rtc-logs.test.sh | 0 | 12 |
| tests/lib-rtsp-probe.test.sh | 0 | 16 |
| tests/lib-rtsp-settle.test.sh | 0 | 22 |
| tests/lib-rtsp-v12.test.sh | 0 | 24 |
| tests/m7c-arch.test.sh | 0 | 142 |
| tests/m9-packaging.test.sh | 0 | 66 |
| tests/nginx-sources.test.sh | 0 | 16 |
| tests/pre-refresh.test.sh | 0 | 15 |
| tests/rtsp-credentials.test.sh | 0 | 47 |
| tests/snap-census.test.sh | 0 | 15 |
| tests/soak-sweep.test.sh | 0 | 58 |
| tests/w16-refresh.test.sh | 0 | 17 |
| tests/w23-packaging.test.sh | 0 | 25 |
| tests/wheel-census.test.sh | 0 | 9 |
| tests/arm64-vm/battery.test.sh | 0 | 36 |
| tests/arm64-vm/lib-checks.test.sh | 0 | 14 |
| tests/arm64-vm/vm.test.sh | 0 | 17 |
| tests/ezviz/probe-run.test.sh | 0 | 80 |
| tests/ezviz/serve-ezviz.test.sh | 0 | 70 |
| tests/hub/coverage.test.sh | 0 | 22 |
| tests/hub/ezviz-ledger.test.sh | 0 | 28 |
| tests/hub/ha-check.test.sh | 0 | 79 |
| tests/hub/lockdown-anon-check.test.sh | 0 | 46 |
| tests/hub/lockdown-conf-check.test.sh | 0 | 26 |
| tests/hub/lockdown-fallback.test.sh | 0 | 147 |
| tests/hub/lockdown-guard.test.sh | 0 | 157 |
| tests/hub/lockdown-health.test.sh | 0 | 51 |
| tests/hub/lockdown-inventory.test.sh | 0 | 39 |
| tests/hub/lockdown-mqtt-auth.test.sh | 0 | 46 |
| tests/hub/lockdown-runbook.test.sh | 0 | 47 |
| tests/hub/lockdown-shield.test.sh | 0 | 65 |
| tests/hub/make-clips.test.sh | 0 | 44 |
| tests/hub/make-config.test.sh | 0 | 233 |
| tests/hub/observe.test.sh | 0 | 122 |
| tests/hub/power-check.test.sh | 0 | 29 |
| tests/hub/probe.test.sh | 0 | 59 |
| tests/hub/serve.test.sh | 0 | 24 |
| tests/hub/ssh-exec.test.sh | 0 | 43 |
| tests/hub/watch.test.sh | 0 | 98 |
| tests/lib/harness-arch.test.sh | 0 | 15 |
| tests/lib/nginx-settle.test.sh | 0 | 12 |
| CI=true tests/go2rtc-auth.test.sh | 0 | 66 |

## Follow-ups (none fixed here)

- go2rtc's unauthenticated loopback `/api/config` returns the raw `go2rtc.yaml` and accepts POST/PATCH plus restart from any local process; camera passwords in it are an existing local exposure (spec E2).
- Frigate 0.18.2 lacks `_redact_go2rtc_credentials` (tracked as W-17).
- `tests/hub/ha-check.sh:66` says "the restream has no login (W-16)"; stale after W-16, for W-15's owner.
- Whether the hook's `snapctl services` branch and the starting-stamp skip fired on install and first refresh: watch in the VM run (w16-refresh stage 2 "D3 line logged once", over a few runs).
- The configure hook comment at lines 50-51 (pre-existing) says services are not started at install, contradicting lines 56-57.
- A mode revert after a fail-closed start can leave go2rtc down until `reset-failed` plus a restart (pre-existing; the README covers recovery).
- `tests/hub/serve.test.sh` decode flake (above): worth a retry-or-warmup in that test, separately.
- Deferred minors (one line each): T1 blank lines, stale `.tmp` on failure, rc 1 after config write; T2 stale scope/source markers not cleared pre-generator, `.tmp`-as-directory corner, test eval quoting; T3 freeport x3 race, noanswer paths thin, non-RTSP reply code, GO2RTC_BIN not checked up front; T4 bogus-mode case does not assert no nginx restart, synthetic `snapctl services` stub format, long header line, test function named R; T5 `read -r` trims and reads the first line only, template not URL-encoded (token_urlsafe is safe), empty-marker coverage, stub id path; T6 non-root unreadable markers misdiagnosed, gather tests thin, verdict coverage gaps; T7 V14 log counts lack a positive control, V11 finding line over-claims, nginx/certsync start-limit in check 12 unmeasured, V13 non-root leg VM-only, V15 does not assert the password was regenerated; T8 M3 usability judged by the snap's own `rtsp_pw_usable`, M5 no cleanup trap (by design), the guard mutants not in w16.mutate.sh (R17); T9 the sudo-command check is not pinned to the code block, redundant sed in dchk; final review: the comment at go2rtc-run:37-38 gives an example kill dated before R25.
- **m1** (follow-up, no code change): go2rtc's own `/api/restart` re-reads go2rtc.yaml without go2rtc-run, so D6 and the reference checks do not run on that path. go2rtc-run only ever replaces the files atomically and the checks ran on the text it wrote, so the gap needs an operator who changes a credential file and then restarts go2rtc through its API; no small go2rtc-run change closes it (the F3 class: go2rtc's API is the trust boundary). Recorded as a card follow-up.
- **m3** (follow-up, no code change): the VM stage does not test two `snap set` calls back to back, and no test asserts that a skipped restart was skipped on a real install. Recorded as a card follow-up.
- **m4** (follow-up, no code change): an invalid `rtsp.access` value left from before W-16 makes the configure hook fail, so the refresh rolls back; that is fail-safe. Recorded as a card follow-up.
- **O-2** (fix wave 2, deferred minor): a `${NAME: #c}` default that starts with a space can land at the start of a folded line, where YAML strips the space; it changes content only (never the structure or the listen addresses), and values from `env:` or credential files hold no spaces. An `env:` written as a sequence was not checked against go2rtc.

## Rulings (decisions record)

Each ruling is the controller's, with its reason and cost if wrong.

- **R1**: Task 10 Step 5 matches on the substring "V12 reports pre-W-16 after revert"; Task 8's own line (`PASS: w16-refresh: 4 revert: V12 reports pre-W-16 after revert (SF4 branch 2)`) governs — plan text disagrees with itself, Task 8 is the producer — cost if wrong: a cosmetic expectation string.
- **R2**: Task 7 keeps the `w16: ` prefix on V12 (plan: "every label starts w16:"); Task 10 Step 6 / S4 evidence quotes the real line `PASS: w16: rtsp V12: 401 (scope lan, source snap)`, which contains S4's string after the prefix; flagged for the controller at hand-off — cost if wrong: one sed on a label.
- **R3**: set the executable bit on spike/bin/rtsp-credentials (T5) and tests/w16-refresh.sh (T8); T8's hermetic test asserts `[ -x tests/w16-refresh.sh ]` — plan runs it as `sudo tests/w16-refresh.sh` — cost: none.
- **R4**: test_h_no_secret_on_stderr also asserts the exit code (T1) — a test that passes before the change and checks no rc is weak — cost: none.
- **R5**: add a test that the default marker dir is dirname(output) and a mutant for it (scanner's `marker_dir = "."` survived); mutant total becomes 42 — cost: one more mutant.
- **R6**: T8 guard test appends to the calls file and asserts no install/remove/revert/set over all guards — plan's truncation checks only the last guard — cost: none.
- **R7**: the go2rtc settle/retry helpers live once, in tests/lib-rtsp-probe.sh (added in T7: `rtsp_settle SNAP SECS [OLDPID]`, `rtsp_retry CMD...`); T8 consumes them instead of its own `settle`/`anon` — plan writes the loops twice (60 s vs 90 s) — cost if wrong: a shared helper with no hermetic test (both callers are VM-only anyway).
- **R8**: no change to the e2e fetch: the laptop is online; if the fetch fails, run with GO2RTC_BIN pointing at a binary whose sha256 equals the snapcraft pin — cost: none.
- **R9**: T2's serve-ezviz `cp` edit uses `spike/bin/` prefixes as the existing line does — plan text is prose — cost: none.
- **R10**: T5 red evidence records which cases fail before the script exists (three guard cases pass pre-change); not "every case" — cost: none.
- **R11**: rtsp_settle takes an optional old MainPID and waits until it changes before accepting a listener (scanner: settle may read the old listener after a mode change) — cost: low; VM-only.
- **R12**: Task 7's w16_inject and checks 1-14 and Task 9's README checks are prose in the plan; the implementer writes them, the reviewer checks against the prose — cost: normal review risk.
- **R13**: V15's "no D3 notice" check is vacuous (D3 fires only on NEW_PW=1); remove $PWF before V15's restart so a new password is generated and the check really tests loopback-scope suppression, plus a positive control (D3 seen after V2 recovery's regeneration) — spec D3 keys the notice on scope lan + source snap; a check that cannot fail proves nothing — cost: one extra password regeneration in the gate.
- **R14**: add a W16_ACTIVE-gated EXIT-trap repair (chattr -i; dir/unusable $PWF removed; snap unset rtsp.access certsync.interval; reset-failed + restart go2rtc; literal-path temp files removed) — plan's chattr-only trap can leave the gate VM's go2rtc unable to start after an abort — cost: more trap code, nvr-safe never sets the flag.
- **R15** (Minor 3 taken): V15 uses w16_lo_only (Go's dual-stack ':8554' shows as '*:8554') — cost: none.
- **R16** (Minor 8 taken): commit the hermetic settle/retry stub test as a tests/*.test.sh suite and add its mutants to tests/w16.mutate.sh — shared library code used by two VM harnesses gets CI coverage — cost: a few more mutants.
- **R17**: T8's 9 ad-hoc guard mutants are not added to tests/w16.mutate.sh (plan has none for T8; each guard-breaking mutant runs to a 30 s timeout, ~4 min per mutate run) — cost if wrong: guard regressions caught only by the 17-check hermetic test.
- **R18**: stage 4 compares the full V12 line incl. the parenthesis (SF4 branch 2 `markers missing, ... credentials present`), so it cannot pass on row 4 (stale markers) — plan says T8 proves branch 2 on a real install — cost: none.
- **R19** (M1, M2 taken): journal checks use a cursor (--show-cursor / --after-cursor) instead of second-granular --since; nit C check uses `snap get -d` and asserts no rtsp key, falsifiable — cost: none.
- **R20**: Task 10 Step 3 (local snapcraft pack) is attempted once; snapcraft's default backend is LXD and this user cannot reach the LXD socket, so if it fails it is recorded NOT RUN with the error; the real build is Launchpad at the Task 11 push (controller's go). Steps 4-6 (VM) NOT RUN — cost if wrong: no local artifact sha at hand-off.
- **R21**: the whole-branch review + its one fix wave run BEFORE Task 10's battery, so the heavy battery (CI loop + mutate) runs once on the final head; origin/main (95ea3b8) is already merged and unchanged at fetch — cost: none (plan T11 re-runs T10 Steps 1-2 after a merge anyway).
- **R22**: D3 survives a kill via a persistent `$SNAP_DATA/rtsp-d3.pending` flag (created before generating the password, consumed after the generator) instead of the in-process NEW_PW; no hook-side polling; the redundant go2rtc restart at install/first refresh stays and is reported to the controller as a spec D9 deviation — cost if wrong: one extra go2rtc restart (a few seconds) at install/first refresh.
- **R23** (Minors taken in the fix wave): rtsp_req prints `noanswer` unless the reply token is exactly three digits; go2rtc-auth's download gets --max-time 120; w16-refresh stage 5 asserts no D3 after the forward revert — cost: none.
- **R24**: shellcheck 0.11 from a scratch venv (shellcheck-py 0.11.0.1) is used for every lint run from here on, as CI-version evidence (not CI itself) — cost: none.
- **R25** (controller Q6 on the card): go2rtc-run writes `$SNAP_DATA/rtsp-access.starting` (the mode it read) on every start; the configure hook compares the requested mode with applied, else with starting, and restarts only on a difference, or when neither exists and go2rtc is active — removes the redundant restart at install/first refresh (spec D9 restored) and the extra camera logins on the hub; tests (configure-rtsp a-d, go2rtc-run stamp) + mutants H6, R11 — cost if wrong: a stale `starting` stamp from a crashed start could suppress one needed restart if the mode changed while go2rtc was down and then up (next start re-reads the mode anyway).
- **R26**: the residual race (hook reads before go2rtc-run's first lines write the starting stamp) falls back to the old conservative restart; accepted — the stamp is written within milliseconds of go2rtc-run's start while the hook runs after start-snap-services, and the fallback is the pre-fix behaviour — cost if wrong: one extra go2rtc restart (2 ezviz logins on a 2-camera ezviz hub) in the rare case.
- **R27**: a kill exactly between the D3 echo and the flag's rm prints D3 twice; accepted (never losing it is the spec's promise) — cost: a duplicate log line.
- **R28**: the spec (D3 "only when created by this start", D9 names only the applied marker) is NOT edited in this build (it is approved; a change needs re-approval); instead docs/w16-findings.md records R22/R25-R27 with reasons, and the hand-off asks the controller whether to amend the spec (rev 4) — cost if wrong: the spec and code disagree on D3/D9 wording until amended.
- **R29**: tests/hub/serve.test.sh's red is a pre-existing flake, not W-16: 3 runs on this branch all green (cam1 250 frames, 0 errors) and 3 runs on origin/main 95ea3b8 in a separate worktree, run 3 RED with the same signature on cam2 (209 frames, 84 hevc "Could not find ref with POC" errors); the battery runs then hit it on cam1 and on cam2, and two solo re-runs were green — cost if wrong: a real intermittent regression would be waved through; the main-branch repro makes that unlikely.
- **R30**: the merge of origin/main d9e9872 (W-27) at bc8a01f gets no second whole-branch review: it had no conflicts; the only file both sides touched, tests/ezviz/serve-ezviz.test.sh, merged automatically (this branch adds lib-rtsp.sh to one cp line); the full battery on the merge head is green, serve-ezviz now 70 ok (W-27 added asserts; S3's "53 ok" predates W-27), the ezviz helper suite 303 OK and 51/51 mutants — cost if wrong: a semantic clash between W-27 and W-16 in serve-ezviz goes unreviewed until the branch review; the green 70-assert run makes that unlikely.
- **R31** (fix wave 2, branch review I1/I2/m6; the controller's rulings, recorded here with their reasons):
  - **R31-I1**: when `rtsp-access.starting` exists, the configure hook skips the go2rtc restart only if requested == starting == applied; a missing applied counts as differing; without a stamp the pre-rev-5 rule holds. Reason: go2rtc-run writes starting first and applied last, so when they differ the applied marker describes a process that no longer exists, and trusting it left go2rtc `open` after the owner set `auth` (A9 I1). Cost if wrong: at most one extra restart (two camera logins on the hub), only when the hook reads between a start's stamp and its applied marker; accepted, an open restream is not. It also re-introduces that one restart at install when the hook reads inside that window, which R25 had removed.
  - **R31-I2a**: one content rule for every credential file go2rtc substitutes: a regular readable file with exactly one line (one optional trailing newline; no CR, no NUL) of `[A-Za-z0-9_-]`; the snap password at least 16 characters, others at least 1. Reason: go2rtc substitutes `${NAME}` into its YAML text before parsing, and a broken YAML makes it run on its built-in defaults (an anonymous API and RTSP on every interface; A9 I2, reproduced with the real go2rtc 1.9.14). Cost if wrong: an operator cannot use `${NAME}` for a value with other characters (it refuses to start, naming the file); the value can still go into config.yml directly.
  - **R31-I2b**: only a missing or blank password file is (re)generated; a non-blank file that fails the rule is never overwritten and D6 refuses. Reason: the owner wrote it on purpose. Cost if wrong: an owner must remove a bad file by hand (the README says so).
  - **R31-I2c**: go2rtc-run checks every `${NAME}`/`${NAME:default}` in go2rtc.yaml whose `$CRED_DIR/NAME` exists, in every mode. Reason: a broken YAML is worst in `open`/`loopback`, where nothing else stops go2rtc. Cost if wrong: none found.
  - **R31-I2d**: an operator `rtsp.username`/`rtsp.password` holding a `${…}` reference is emitted double-quoted (generalised by R34).
- **R32** (fix wave 2, review I-1): the reference scan joins go2rtc.yaml's lines first, because the generator's YAML dump folds a long `${NAME:default}` over two lines and go2rtc still resolves it; the line scan missed it, and real go2rtc then ran on its defaults. Cost if wrong: none; the join only adds matches.
- **R33** (review I-2): a go2rtc `env:` value referenced as `${NAME}` must be a string of one line of `[A-Za-z0-9_-]`, or the generator refuses (the value is never printed) and go2rtc never starts. Reason: go2rtc substitutes its own `env:` values the same way, and with R34's quoting a `"` in one breaks the YAML. Unreferenced env values and snapd's process environment are out of scope (not operator input). Cost if wrong: an unquoted numeric env value (`CAM_PW: 1234`) is refused as not a string; the owner must quote it.
- **R34** (review m-1): the generator emits every string value containing `${` double-quoted, anywhere in the tree. Reason: a whole-value plain-scalar reference whose file holds `-` broke the YAML (real go2rtc used its defaults); inside double quotes the R31 alphabet is always safe. Values without `${` keep their style. Cost if wrong: none found; serve-ezviz (70 ok) and the generator tests stay green.
- **R35** (review m-2): go2rtc-run refuses a reference whose name contains `/`. Reason: go2rtc's `filepath.Join` resolves `${nodir/../NAME}` to NAME, which escaped the `-e` check. Cost if wrong: no legitimate name has a `/`.
- **R36** (review m-3): tests and mutants for every survivor the reviewer listed: two references, a directory at `$CRED_DIR/NAME` (refuses; go2rtc would substitute ""), the name cut at the first `:`, a leading `:`. Cost if wrong: none.
- **R37** (review m-4): the README's "will not start" paragraph names the refusal lines. Cost if wrong: none.
- **R38**: the real-go2rtc check E12 runs go2rtc-run inside `unshare -rn` when the host allows it, else in the host namespace (a CI runner is ephemeral), and says which way it ran. Reason: a red E12, or any mutant run of it, starts go2rtc on its defaults; on the laptop that briefly exposed an anonymous go2rtc on the LAN. Proven: a mutant's go2rtc listened on *:1984/*:8554/*:8555 only inside its own namespace, with 0 listeners on the host. Cost if wrong: on a runner without unprivileged user namespaces, E12's red path still exposes go2rtc on that runner for up to 10 s.
- **R39** (scoped re-review n-1): R33 finds the referenced `env:` names in the dumped YAML text with go2rtc's own regex, lines joined, not by walking the parsed config. Reason: go2rtc matches the text, so a reference formed across a key and its value (with `env: {…: p"w}`) escaped the parsed walk and real go2rtc ran on its defaults. Cost if wrong: none; the text scan finds a superset.
- **R40** (re-review n-2): a test for a reference inside a key, and mutants for both R39 and R40, each killed by its own test only. Cost if wrong: none.
- **R41** (round 3 concern): a reference that crosses a YAML scalar boundary (a key `cam${CAM_PW` whose value ends in `}`) breaks the YAML for any value, valid ones included; real go2rtc 1.9.14 then ran on its defaults with a valid `env:` value. The brief's rule that go2rtc never starts on its defaults binds, so the generator replaces every reference in the dumped text with one safe token, parses it, and requires the result to equal the config tree with the same replacement; otherwise it refuses and go2rtc never starts. With R31/R33 every substituted value is one line of `[A-Za-z0-9_-]`, so each substitution keeps the structure. Cost if wrong: an odd but legal operator config with a literal `${` spanning two scalars is refused (fail-closed).
- **R42** (round 4; superseded by R43): R34's quoting extended to mapping keys that hold `${`. Reason: plain keys such as `${NOPE:*a}`, `${NOPE:[a}`, `${NOPE:}` and `${X} b` (with X set to `-`) made real go2rtc 1.9.14 run on its defaults. With keys quoted, a crossing key no longer reaches R33 as a name, so the mutant "R33 walks the parsed config" is dropped; R41 refuses that shape whatever R33 does. Cost if wrong: none found; keys keep their meaning, only their quoting changes.
- **R43** (re-review 2, I-A, M-1, M-3): the generator refuses any `${` in a mapping key or a set member, and R42's key quoting is removed. Reason: a substituted key can collide with a key the generator forces (`"${X}": {}` with X=`api`; go2rtc's yaml.v3 keeps the first, the operator's, and real go2rtc ran on its defaults) or exceed yaml.v3's 1024-character key limit (also defaults). Cost if wrong: an operator who names a stream with `${…}` must rename it.
- **R44** (re-review 2, I-B): the generator refuses an `env:` key that is not a string (it names the key, never the value). Reason: go2rtc reads env keys as strings, so `env: {123: 'p"w'}` referenced as `${123}` escaped R33 and real go2rtc ran on its defaults. Cost if wrong: an operator must quote a numeric env key.
- **R45** (re-review 2, M-2): the R39 mutant "R33 walks the parsed config" is restored, with a test that kills it (env key `a\\b`). Cost: none.
- **R46** (re-review 3, O-1; past the five-round cap): `!!omap`/`!!pairs` load as tuples, which the quoting skipped, so `${NOPE:[a}` inside one was written unquoted and real go2rtc 1.9.14 ran on its defaults. The generator now quotes inside tuples, and R41's replacement token carries YAML-special characters that are harmless in a quoted scalar but break or reshape a plain one, so R41 refuses any unquoted reference whatever node it sits in. Reason: the controller's rule that go2rtc never starts on its defaults outranks the review cap; the generic guard ends the chase node type by node type. Cost if wrong: an odd legal config with an unquoted reference is refused (fail-closed).
- **R47** (fix wave 2, m6): the go2rtc-run test's python stub runs the password snippet go2rtc-run itself passes (`exec python3 -I -c "$3"`, the host python, stdlib `secrets` only), so the test exercises the real generator: 32 bytes, no trailing newline, `[A-Za-z0-9_-]` only, passes `rtsp_pw_usable`, and two generations differ. Mutants X7 (`token_urlsafe(4)`), X7b (`print`, a trailing newline) and X7c (a constant) are each killed. Cost if wrong: the test needs a host `python3` (CI has one; without it the run goes red, never green).

## Re-run after merging main (W-27)

Main gained W-27 (PR #16: tests/ezviz/*, serve-ezviz.test.sh, tests/hub/{power-check,coverage,ezviz-ledger}*). It was merged into the branch with no conflicts; the merge head is `bc8a01f2d7640fd6cbc0c4bc7ebda871a47d8be6`. The battery was re-run there under the same lock, same commands, 2026-12-07 (the 8183486 results above are kept). Not re-run: snapcraft pack and the `lxc` check (they cannot have changed).

- Step 1 loop (no stop on the first red): every step rc 0, no FAIL, no SKIP; local shellcheck 0.9.0 rc 0; unittest tests/ Ran 49 tests OK (no new module was discovered by `discover -s tests`); unittest tests/arm64-vm Ran 10 tests OK. `tests/hub/serve.test.sh` was green this time (cam1 250, cam2 250, cam2_sub 150 frames, 0 error lines), so the R29 flake did not recur and no solo re-run was needed.
- ezviz helper suite, as CI runs it (`PY=$(bash tests/ezviz/venv.sh); "$PY" -m unittest discover -s tests/ezviz -p 'test_*.py'`; `tests/ezviz` is not a package, so the discover above does not reach it): Ran 303 tests OK, rc 0, on bc8a01f.
- shellcheck 0.11.0 (scratch venv, CI's command): rc 0.
- `CI=true bash tests/go2rtc-auth.test.sh`: rc 0, 21 ok, 0 SKIP.
- serve-ezviz (separate run, W-27 changed it): `serve-ezviz.test: 70 ok, 0 FAIL in 326 s of scenarios`, rc 0 (was 53 ok at 8183486). The loop's own run also gave 70 ok.
- Mutants (`tests/w16.mutate.sh`): rc 0, 51 killed, 0 SURVIVED, 0 NOT APPLIED.
- Changed counts against the 8183486 table: tests/ezviz/serve-ezviz 53 to 70, tests/hub/ezviz-ledger 26 to 28, tests/hub/coverage 18 to 22, tests/hub/power-check 16 to 29; full table below.

| suite | rc | ok | FAIL | SKIP |
|---|---|---|---|---|
| tests/configure-ezviz.test.sh | 0 | 13 | 0 | 0 |
| tests/configure-rtsp.test.sh | 0 | 22 | 0 | 0 |
| tests/disk-guard.test.sh | 0 | 49 | 0 | 0 |
| tests/elf-census.test.sh | 0 | 7 | 0 | 0 |
| tests/frigate-db-quiesce.test.sh | 0 | 31 | 0 | 0 |
| tests/frigate-db-restore.test.sh | 0 | 20 | 0 | 0 |
| tests/go2rtc-auth.test.sh | 0 | 21 | 0 | 0 |
| tests/go2rtc-run.test.sh | 0 | 80 | 0 | 0 |
| tests/lib-go2rtc-logs.test.sh | 0 | 12 | 0 | 0 |
| tests/lib-rtsp-probe.test.sh | 0 | 16 | 0 | 0 |
| tests/lib-rtsp-settle.test.sh | 0 | 22 | 0 | 0 |
| tests/lib-rtsp-v12.test.sh | 0 | 24 | 0 | 0 |
| tests/m7c-arch.test.sh | 0 | 142 | 0 | 0 |
| tests/m9-packaging.test.sh | 0 | 66 | 0 | 0 |
| tests/nginx-sources.test.sh | 0 | 16 | 0 | 0 |
| tests/pre-refresh.test.sh | 0 | 15 | 0 | 0 |
| tests/rtsp-credentials.test.sh | 0 | 34 | 0 | 0 |
| tests/snap-census.test.sh | 0 | 15 | 0 | 0 |
| tests/soak-sweep.test.sh | 0 | 58 | 0 | 0 |
| tests/w16-refresh.test.sh | 0 | 17 | 0 | 0 |
| tests/w23-packaging.test.sh | 0 | 25 | 0 | 0 |
| tests/wheel-census.test.sh | 0 | 9 | 0 | 0 |
| tests/arm64-vm/battery.test.sh | 0 | 36 | 0 | 0 |
| tests/arm64-vm/lib-checks.test.sh | 0 | 14 | 0 | 0 |
| tests/arm64-vm/vm.test.sh | 0 | 17 | 0 | 0 |
| tests/ezviz/probe-run.test.sh | 0 | 80 | 0 | 0 |
| tests/ezviz/serve-ezviz.test.sh | 0 | 70 | 0 | 0 |
| tests/hub/coverage.test.sh | 0 | 22 | 0 | 0 |
| tests/hub/ezviz-ledger.test.sh | 0 | 28 | 0 | 0 |
| tests/hub/ha-check.test.sh | 0 | 79 | 0 | 0 |
| tests/hub/lockdown-anon-check.test.sh | 0 | 46 | 0 | 0 |
| tests/hub/lockdown-conf-check.test.sh | 0 | 26 | 0 | 0 |
| tests/hub/lockdown-fallback.test.sh | 0 | 147 | 0 | 0 |
| tests/hub/lockdown-guard.test.sh | 0 | 157 | 0 | 0 |
| tests/hub/lockdown-health.test.sh | 0 | 51 | 0 | 0 |
| tests/hub/lockdown-inventory.test.sh | 0 | 39 | 0 | 0 |
| tests/hub/lockdown-mqtt-auth.test.sh | 0 | 46 | 0 | 0 |
| tests/hub/lockdown-runbook.test.sh | 0 | 47 | 0 | 0 |
| tests/hub/lockdown-shield.test.sh | 0 | 65 | 0 | 0 |
| tests/hub/make-clips.test.sh | 0 | 44 | 0 | 0 |
| tests/hub/make-config.test.sh | 0 | 233 | 0 | 0 |
| tests/hub/observe.test.sh | 0 | 122 | 0 | 0 |
| tests/hub/power-check.test.sh | 0 | 29 | 0 | 0 |
| tests/hub/probe.test.sh | 0 | 59 | 0 | 0 |
| tests/hub/serve.test.sh | 0 | 24 | 0 | 0 |
| tests/hub/ssh-exec.test.sh | 0 | 43 | 0 | 0 |
| tests/hub/watch.test.sh | 0 | 98 | 0 | 0 |
| tests/lib/harness-arch.test.sh | 0 | 15 | 0 | 0 |
| tests/lib/nginx-settle.test.sh | 0 | 12 | 0 | 0 |
