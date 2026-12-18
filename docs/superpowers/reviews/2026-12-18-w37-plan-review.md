# W-37 review: spec rev 2a re-approval and plan review (2026-12-18)

Reviewer: W-37 slot 6 (reviewer/plan).

- Spec: `docs/superpowers/specs/2026-12-13-w37-camera-drops-design.md`, rev 2a `e5b8959` against his approved rev 2
  `9c63009`, on `spec/w37-cam1-drops`.
- Plan: `docs/superpowers/plans/2026-12-17-w37-camera-drops.md` at `61a63d1`, same branch, base origin/main `a4c83ef`.

Names here are cam1 (the terrace camera) and cam2 (the porch camera) only.

## Verdicts

| document | verdict |
|---|---|
| spec rev 2a `e5b8959` | **approve_with_changes**: one change, S-R1 (D15's and D5's wording still blame his network) |
| plan `61a63d1` | **approve_with_changes**: two small test changes (P-R1, P-R2); nothing blocks the build |

## 1. Spec rev 2a (TASK 1)

Scope: `git diff 9c63009 e5b8959`, one file, three hunks: §1 (lines 27-78), §11 and §12. §10 (D1-D15) has no
hunk; its text is byte-for-byte the approved one.

**What checks out.**
- **No D changed.** Confirmed by the hunk list above. §1's new parenthesis says D15's wording predates the facts.
- **The facts match the implementer's report** (slot 5, rev 69): cam1 -76 to -82 dBm, 3 Wi-Fi disconnects, 3 of 28
  ends coinciding with one, 0 `net_fail` that day; cam2 -49 to -51 dBm on the same access point and channel, 2
  disconnects in 30 days, its 20 `net_fail` ends while connected, about a third of attempts publish (12-13 71/20,
  12-15 51/15, 12-16 43/17, 12-17 35/14). The R1 numbers (hub link, no drop in the 12-12 spell) match decision 2's
  answer. The card's own details still carry the older reading («Most likely the terrace camera's weak Wi-Fi»);
  that is the controller's text, not the spec's.
- **Counts only.** Canary grep over the spec at `e5b8959`: IPv4 0, MAC 0, 16+ hex 0, serial-shaped 0, secret words
  0, his name 0.
- **§1 blames neither the Wi-Fi nor the cameras as proven.** It says the evidence points at our own session route,
  "not yet proven", and names (B)'s why as the first proof. His app and cloud point is quoted as his.
- **§11's follow-up spike** is out of W-37 and filed by the controller; it changes no build step.

**S-R1 (required): D15 and one clause of D5 still say the drops are his network's.**
- D15's title: "The drops themselves are his network's; W-37 makes each one cheaper and visible." Its why: "every
  one of cam1's lost sessions ends at the camera's side, and the evidence points to its -74 dBm Wi-Fi … No hub change
  can raise that signal."
- D5's second bullet: "S8's split proves or refutes §1's Wi-Fi reading." §1 no longer has a Wi-Fi reading.
- D15 also makes the software follow-up conditional ("If S8 shows `fin` or `rst` … a software follow-up is worth a
  design"), while §11 now files a follow-up spike unconditionally, after a day of (B)'s data. A spike is not a
  design, so they do not strictly clash, but a reader gets two different triggers.
- The brief asks for two things that cannot both hold while D15 reads this way: change no D, and blame nothing. A
  decisions record that names his network as the cause of the drops is the binding text a later reader trusts over
  §1's parenthesis.
- The change I ask for is wording only, with no effect on any task: D15 becomes "W-37 makes each drop cheaper and
  visible; it does not stop the drops, whose cause is not yet proven" with §1's reading as its why, and the
  follow-up as §11 has it; D5's clause becomes "S8's split shows which side ended each session". S8's bullet
  "(§1, D15)" can stay. This records the controller's ruling (the brief's), so per Chim's rule the reviewer slot
  re-approves it; I can do that on the same branch at once.
- Nit: the header still says "Status: rev 2"; it could say rev 2a.

## 2. The plan (TASK 2)

### 2.1 Coverage

Every D and every S maps to a task or to an explicit "no code" line, and I agree with each mapping:

| spec | plan |
|---|---|
| D1, D3 | Task 2 (`OutIdle`, the `out_idle` check) |
| D2 | Task 1 (`last_write` in `_write`, so audio bytes count), Task 2 `AudioOnGuard` |
| D4, D8, D10, D15 | no code (ladder, ceiling and policy untouched; S8 counts D4) |
| D5 | Tasks 3, 4 (`cause`, the call site, `ka`, `eof`; no why on `auth_fail`, pinned) |
| D6, D7 | Task 7 (the plug, README, packaging and probe pins); S7 for the hub |
| D9, D14 | Global Constraints and the file map (new tests in new files; only the two moved tests edit old files) |
| D11 | Task 3 (inner `try`), Task 4 (call-site `try`, the `raise_cause` hook, in process and in a real helper) |
| D12 | Task 3 (`_shown`, `test_a_suppressed_context_is_not_followed`) |
| D13 | Task 4 (`test_sigterm_in_p1_keeps_the_net_fail_cause`) |
| S1-S6 | Tasks 2-8, as the plan's table says |
| S7, S8 | the controller on the hub, not build tasks (correct: both need the deploy) |

Every `session_end` path in `run()` carries a why after Task 4 (I grepped every `_SessionEnd()` raise on the
dry-run tree: `ka`, `out_idle`, `no_video`, `eof`, and the classified branch). That is what S8's "every
`session_end` carries a why" needs.

### 2.2 File paths and anchors on a4c83ef

All exist and say what the plan says they say: `output.py` (`self._first_idr = None`, `view = view[n:]`),
`constants.py` (`NO_VIDEO_S` line), `main.py` (the once-a-second block, the iterator-end raise, the
`except Exception` branch's last two lines), `camera.py` (`classify` then `_chain`), `signals.py:90` (the
`raise_st` line), `ledger.py:3-6`, `test_helper_w27.py:98-108`, `test_helper_s1.py:103-107` and its stderr line
113, `fakecam.py` (`stall_after_s`, `_send_media`, `hold`, `parse_args`, `main`), `snapcraft.yaml:143`,
`m9-packaging.test.sh:140`, `probe.sh:84-89`, `probe.test.sh:29,63`, `probe-responder.sh:34`, `README.md:38-55`.
The fixtures the tests use (`fake_ffmpeg`, `tmpdir`, `real_ffmpeg`, `Helper(..., hooks=, extra_args=)`,
`plain`, `evs`, `closed_port`, `SessionTests.server/session/fail_of`, `silent_before_challenge`) exist.

### 2.3 Dry run (this review)

A throwaway detached tree `.worktrees/w37-planrv` at `61a63d1` (code = a4c83ef). Every code block was extracted
from the plan by a script, not retyped. Process runs under `flock -w 3600 /tmp/claude-1000/chim-suites.lock`.

Every red step went red and every green step went green, as the plan says:

| task | step | plan expects | seen |
|---|---|---|---|
| 1 | red | 2 errors, `AttributeError … last_write` | 2 errors, that error |
| 1 | green | 2 OK | `Ran 2`, OK |
| 2 | red (`OutIdle`) | `test_15_s…` and `test_sparse…` FAIL; 3 pass | exactly those 2 FAIL (why `no_video`); 3 ok |
| 2 | green (`OutIdle`) | 5 OK | `Ran 7` with Task 1's, OK |
| 2 | process (lock) | `AudioOnGuard`, moved W-27 test 3, S1 matrix: 3 OK | `Ran 3 tests in 148.8s`, OK |
| 2 | red-check of the move (lock) | moved W-27 test fails `'no_video' != 'out_idle'` without the check | that exact failure |
| 3 | red (`CauseTests`) | every new test `AttributeError … cause` | 9 tests, 17 errors (subtests), that error |
| 3 | green (lock) | `CauseTests` + `SessionTests` OK | `Ran 22 tests`, OK (9 + 13, the 4 new library-chain cases included) |
| 4 | red (`WhyInProcess`) | `ka`, `eof`, `classified…`, `raising…` FAIL; `auth_fail` passes | exactly that (6 failures with subtests) |
| 4 | green | 5 OK | `Ran 21` across the W-37 in-process classes and `CauseTests`, OK |
| 4 | red (`EndCause`, lock) | `rst` FAILs "fake camera did not start: usage: …"; 4 pass | exactly that |
| 4 | green (lock) | `EndCause` 5 OK; S1 matrix with the new rows OK | `Ran 6 tests in 149.9s`, OK |

Not applied: the `ledger.py` docstring (text only). Not run: Tasks 5-8 (n5).

### 2.4 Mutants

The plan claims 10 of 10. I re-ran seven of its own (A1, A2, B1, B2, B3, B4, B5) and added six of mine.

| id | whose | mutation | result |
|---|---|---|---|
| A1 | plan | `OUT_IDLE_S = 20` | killed: `test_15_s…`, `test_sparse…` FAIL |
| A2 | plan | no first-IDR guard | killed: `test_never_before_the_first_idr` FAIL |
| B1 | plan | shallowest link wins | killed: `deepest_link_wins`, `each_value (tmo)`, `cyclic_chain` FAIL |
| B3 | plan | `__cause__ or __context__` (suppressed context followed) | killed: `test_a_suppressed_context_is_not_followed` FAIL |
| B4 | plan | `cause()` without its `try` | killed: unnamed errno, non-int errno, error-in-walk ERROR |
| B5 | plan | call site without its `try` (real helper, lock) | killed: the end record is missing, rc 1, last record `published` (exactly D11's fear) |
| X1 | mine | `TimeoutError` check without `errno is None` | killed: `each_value (ETIMEDOUT)` FAIL |
| X6 | mine | the walk prefers `__context__` over `__cause__` | killed: suppressed-context test FAIL |
| X7 | mine | the walk without its `seen` set | killed **only by hanging** (60 s timeout hit) — P-R2 |
| X11 | mine | `out_idle` measured from the last video AU, not the last byte | killed: `test_writes_keep_it_alive_until_no_video` FAIL |
| X12 | mine | `cause()` catches `BaseException` | killed: `test_cause_does_not_swallow_a_base_exception` FAIL |
| B2 | plan | no why on `net_fail` (real helper, lock; checked on D13's test) | killed: D13's SIGTERM test FAIL `('net_fail', None)` |
| X2 | mine | `>=` → `>` in the `out_idle` check | **survives** — P-R1 |

The plan's 10/10 claim holds for the seven of its mutants I re-ran. Of my six, five are killed (one only by a hang),
and one survives at a harmless boundary.

### 2.5 Findings on the plan

**P-R1 (required, small): pin the 15 s boundary exactly.** My mutant X2 (`>=` → `>` in the `out_idle` check)
survives: with the fake clock the end moves from 15.0 s to 16.0 s, inside `test_15_s_without_a_write_ends_out_idle`'s
`15.0 <= t <= 16.0`. The clock is deterministic, so the test can say `assertEqual(t, 15.0)`. Within the spec's
15-17 s window the mutant is harmless on the hub; the point is that the test names the rule D1 states (">= 15 s").

**P-R2 (required, small): a hang guard on `test_a_cyclic_chain_ends`.** My mutant X7 (the walk without its `seen`
set) is killed only by hanging: unittest has no timeout, so a regression there stalls the whole ezviz suite (CI
included) instead of failing it. Run `camera.cause(a)` in a daemon thread with `join(5)` and assert it finished, or
guard with `signal.alarm`.

**Notes (no change needed):**
- n1. The `OUT_IDLE_S` comment in Task 2 sits one column left of its neighbours' (`OUT_IDLE_S = 15` plus 15
  spaces, the others 16). Cosmetic; Gm's `sed` anchors on `OUT_IDLE_S = 15 ` and works either way.
- n2. The VM and smoke harnesses (`tests/arm64-vm/battery.sh:173-181`, `tests/spike-smoke.sh:513,644`,
  `tests/m9-rehearsal.sh:89`) connect the old plug list and never `system-observe`. So no laptop or VM run shows
  Frigate booting and serving stats with the plug connected; the hub (S7) is the first. The implementer flagged
  battery.sh too. Out of the spec's named files, so a follow-up, not a plan change.
- n3. For S7: on this laptop's snapd, the generated profiles of snaps with `system-observe` connected end with
  `deny ptrace (trace), deny capability sys_ptrace,`. Explicit denies are not audited, so the recording process's
  `capable sys_ptrace` denials (spike-smoke's M3 arm) are likely silenced too, not only the `ptrace` and `cmdline`
  classes. S7 counts every class on its own, so nothing changes; the controller may simply expect that class to
  fall as well. Not verified on the hub's snapd.
- n4. `test_14_s_without_a_write_does_not_end` and `test_never_before_the_first_idr` pass before the change by
  design (they pin what must not change); the plan says so. A2 shows the second one does bite.
- n5. Task 5 (the go2rtc rig) and Tasks 6-7 I read but did not re-run; the implementer's dry run reports them
  (T5 111/4 red → 115/0 green, 114 checks; T6 green at once, L1 kills it; T7 4 FAIL → green). Their anchors exist
  (§2.2).

## 3. What I did not check

- The hub (not touched, per the brief).
- Task 5's go2rtc rig, Task 6 and Task 7, and the whole suites (Task 8): read, not re-run.
- The UniFi numbers against his screenshots: I checked them against the implementer's report and the card only.

## 4. Spec rev 2b re-check (`0e2d07c`)

Scope: `git diff e5b8959 0e2d07c -- docs/superpowers/specs/`, one file, 13+/8-, four hunks: the header, D5's clause,
D15, and a §12 line. The plan's blob is the same at `61a63d1` and `0e2d07c` (`c4690f9b`).

**Verdict: approve.** S-R1 is settled.
- **D15** now reads "W-37 makes each drop cheaper and visible; it does not stop the drops, whose cause is not yet
  proven". Its why is §1's reading (our own session route, not the Wi-Fi or the cameras, not proven), and its
  follow-up is §11's spike after a day of (B)'s data. Nothing in it names his network or the cameras as the cause.
- **D5's clause** now says "S8's split shows which side ended each session". The bullet still names finding 3's
  inference (the camera left Wi-Fi, so connect fails with `EHOSTUNREACH`), but as the inference the errno record
  tests, not as a finding. That is accurate.
- **No task changes.** D15 is "no code" in the plan's map. D5's tasks (3, 4) depend on what the why records, not on
  this clause. §11's spike is outside W-37.
- **The header** says rev 2b and names the rev 2a, 2 and 1 commits. **§12** has the rev 2b line.
- **Canary** over the spec at `0e2d07c`: IPv4 0, MAC 0, 16+ hex 0, serial-shaped 0, secret words 0, his name 0.

**n6 (no re-check needed; fix at the next spec touch):** §1 (lines 68-69) still says "(D15's wording predates these
facts; this section's reading is the current one, and D15 is unchanged as the brief requires.)". Since rev 2b that is
no longer true, and §12 says the opposite. It is a leftover sentence; deleting it changes nothing else.

**The plan review stands** (`61a63d1`, same blob at `0e2d07c`): approve_with_changes. The build is folding in P-R1 and
P-R2.
