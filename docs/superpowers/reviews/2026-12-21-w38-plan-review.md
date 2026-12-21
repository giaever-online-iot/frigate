# W-38 plan review: `docs/superpowers/plans/2026-12-21-w38-camera-drops-2.md` at fdefa49

Reviewer: slot 2, 2026-12-21. The plan is judged against the approved spec, rev 5 (8c081e1). Dry-run in a scratch
tree `.worktrees/w38-plan-dry`, detached at fdefa49 and removed afterwards. Helper tests ran under the suites lock.
`$S` is the session scratchpad; it is not in the repo.

## Verdict: approve_with_changes (P-R1, P-R2, P-R3)

The plan covers the spec. It is TDD-shaped, and its riskiest code works as written:
- **Task 2 (reassembler `sk`/`dr`, R13):** 5/5 mutants die.
- **Task 3 (flap ladder):** 8/8 mutants die, the n11 check holds, and the replay figures reproduce exactly.
- **Tasks 1, 4, 5:** the unit tests pass, `ss` included, and 7/7 unit mutants die.
- **Task 9:** the E7 rule passes, and 2/2 mutants die.

Three steps fail as written: one test in Task 5, one in Task 6 (not dry-run by the author, as the plan says), and
the final canary grep in Task 12. Each is a small fix to the plan text. A diff check suffices afterwards.

## 1. Coverage

Every spec section that changes code or docs has a task:

| spec | task |
|---|---|
| §5.1 `at` | 4 |
| §5.2 `net` | 5 |
| §5.2a `vid` (`sk` before the parameter check: R13) | 2, 6 |
| §5.4 flap ladder + D3b move | 3 |
| §5.3 ledger line | 8 |
| §3/§5.2a [L] | 9 |
| F2 | 10 |
| F3 | 11 |
| F4 | 1 |

- **The steps.** S10-S17 and S19 each map to tasks (the plan's last table). S18 is the controller's.
- **Every spec §7 mutant has a killing test.**
  - `at`: raw, `media.first`, catch, stop, login.
  - `net`: ooo@228, lr@48, after close, call 11.
  - `vid`: open gap, IDR-only `kg`, `idr` every AU, P1 `vid`, `dr` with `fu_part`, `dr` with `fu_gap`, `sk` per
    `fu_gap`, R13.
  - E7: order, band.
  - flap: 8.
  - ledger: since.
  - F2: H-1. F4: F4-1.
- **D7** stays out of code (Task 12 Step 5 is the deploy ask only).
- **The build tree** is `.worktrees/w38-build` on `feat/w38-camera-drops-2` from origin/main (Task 0).

## 2. Dry-run evidence

### Task 2: reassembler, literal

```
W38Counters before the code: Ran 8 tests ... FAILED (errors=8)
  AttributeError: 'Reassembler' object has no attribute 'sk'  (7); 'AccessUnits' ... 'last_irap' (1)
after Step 3: test_annexb  Ran 42 tests ... OK
V-R13: FAILED (failures=1)   V-dr-part: FAILED (failures=2)   V-dr-gap: FAILED (failures=1)
V-sk-gap: FAILED (failures=4)   V-jump: FAILED (failures=1)
```

### Task 3: flap ladder, literal

```
before: Ran 15 tests  FAILED (failures=11, errors=1)
after Step 3: test_policy_w38 OK; test_policy + test_policy_w34: Ran 47 tests FAILED (failures=1)
  AssertionError: 1800001880.0 != 1800001340.0   (test_D3b..., n11 holds)
after the D3b move: test_policy test_policy_w34 test_policy_w38 OK
FL-600 F(2)  FL-reset F(3)  FL-nofail F(4)  FL-failtrig F (kills test_E6_published_resets_the_ladder too)
FL-u F(2)  FL-stop F(2)  FL-now F(1)  FL-every F(1)
replay, rule inside decide vs the rev-2 wrapper:
  (300,1) 10/10  (305,1,1) 10/10  (N,300) 12/12  (N,1,N,300) 11/11  spell seeds 1-5: 8 each
```

### Tasks 1, 4, 5: units, from the plan's code and text

```
test_camera_w38 test_camera test_annexb test_policy test_policy_w34 test_policy_w38: Ran 145 tests OK (none skipped)
F4-1 F  AT-raw F  AT-first F  AT-catch F(error)  N-ooo F  N-lr F  N-call11 F
```

### Tasks 4 and 5: helper with the fake camera, under the lock

These are the cases that need no new fake-camera option.

```
AtEnds: close fin@media.read ok, reset rst@media.read ok, stall tmo@media.read ok, P1 net_fail at login ok,
        raising where -> other ok, SIGTERM after a classified end -> stop without at ok
NetEnds: close ts 8 ok, P3 stop has net ok, stall: FAIL (P-R3)
```

The cases that need `--reset-step`, `--gop-s`, `--cra` or `--skip-pkt` were not run: those options are described in
the plan, not written out. I checked them by reading `fakecam.py` (below).

### Task 9: E7 rule, the plan's `e7_rule`, with a small `band` of mine

```
test_analyse_w38 OK; E7-order FAILED (failures=3); E7-band FAILED (failures=2)
```

## 3. Required changes

### P-R1: Task 6's `test_skipped_packets` cannot reach `n >= 3` for `first-cont`, `mid` or `last`

Task 6's synthetic GOP is `[VPS, SPS, PPS, IDR(19, 3000)]` then TRAIL(600). In `fakecam.py`, `rtp_payloads` cuts at
`MAX_RTP_PAYLOAD = 1400`:

```
IDR 3000 bytes -> 3 packets; first-cont index 1, mid index 1 , last index 2
IDR 7000 bytes -> 6 packets; first-cont index 1, mid index 3 , last index 5
IDRs in a 10 s session at gop 2 s: 5 -> every 3rd skipped: 1
single: 1 packet per TRAIL(600)
```

- **Count.** Only the IDR is fragmented. A 10 s session at `--gop-s 2` has 5 of them, so `:3` skips one packet, and
  `assertGreaterEqual(n, 3)` fails for three of the four positions.
- **Position.** With 3 fragments, `mid` (`len // 2`) is index 1, the same packet as `first-cont`. The case does not
  test a middle fragment.

Fix:
- make the synthetic keyframe `IDR(19, 7000)` (6 packets: 1, 3 and 5 are distinct);
- use `--skip-pkt <where>:2` with `--close-after-s 14` (7 IDRs, so 3 skipped);
- say that the count starts at 1, so the first IDR is never skipped and the session still publishes.

`single:3` is fine as it stands: every TRAIL is a single packet.

### P-R2: Task 5's `test_stall_has_a_silent_established_socket` stalls before `published`

`end_of(["--stall-after-s", "3"])` waits for `published`, but a stall 3 s into the stream comes before the publish
point. The helper ends first, so the test fails, though the record is right:

```
FAIL: test_stall_has_a_silent_established_socket
AssertionError: helper exited before "published": ledger=[attempt, login_ok,
  {'ev': 'session_end', 'why': 'tmo', 'at': 'media.read', ..., 'net': {'ts': 1, 'lr': 10008, 'rtt': 4, 'rtx': 0,
   'si': 79, 'ooo': 0}}, logout]
```

Fix: `--stall-after-s 8`, as `AtEnds.test_stall_is_tmo_at_media_read` (which passes), or `published=False`. The
N-after mutant is killed by this test, so it matters that it runs.

### P-R3: Task 12 Step 3's canary grep hits the plan itself

The branch carries this plan. Its own lines 118 and 1642 contain the literal `/home/`, so the step returns rc=0
where it expects rc=1. Run on the spec branch's diff with a dummy names pattern:

```
docs/superpowers/plans/2026-12-21-w38-camera-drops-2.md:118:  - `/home/`;
docs/superpowers/plans/2026-12-21-w38-camera-drops-2.md:1642:git diff origin/main --name-only | xargs grep ... /home/" ; echo "rc=$?"
rc=0
```

- **Fix:** use `/home/[[:alnum:]_]` (neither line matches it), and start the step with `: "${NAMES_RE:?}"`.
- **Why the guard.** With an empty `$NAMES_RE`, the pattern's leading empty alternative matches every line. The
  same guard belongs in Task 11 Step 1.

## 4. Nits (no re-review needed)

- **n1:** Task 3 Step 2 says the stop and unlatch cases fail before the code. They pass: 11 failures and 1 error,
  `test_stop_*` and `test_an_unlatch_cuts_the_count` OK. They pin behaviour that already holds, which is fine; fix
  the expectation.
- **n2:** `NetEnds(AtEnds)` and `VidEnds(AtEnds)` inherit every `AtEnds` test, so each of those helper runs happens
  three times. That is about 2× the module's time under the shared lock. Put `end_of` on a base class with no tests.
- **n3:** `test_a_25_s_gop` uses a 27 s session where spec §7 says 60 s. `kg >= 24000` holds either way; say so,
  or use 60.

## 5. Order and TDD shape

- **TDD shape.** Every task has a failing test first, the command to see it fail, the code (literal for Tasks 1-3, 8's
  test, 9's rule, 10, and 4-6's camera/main pieces; prose for the fake-camera options and the ledger's Python
  block), the pass command, a commit, and its mutants.
- **Placeholders.** None, apart from `$NAMES_RE`, which comes from the build brief by design.
- **Order.**
  - Task 2's counters come before 6.
  - Task 4's `--reset-step` comes before 5, 6 and 7, which use it.
  - Task 5's `reached_media` comes before 6.
  - The D3b move is in Task 3's own commit.
  - `battery.test.sh`'s "5 plugs" is in Task 10's own commit.
  - Every commit leaves the suites green.

  No task depends on a later one.

## 6. Privacy (the plan)

```
ipv4: 127.0.0.1 192.0.2.11 (loopback; RFC 5737 test address)   MAC 0   his names and the host prefix 0
serial-like 0   words: 2 lines, both the literal canary pattern "/home/" (see P-R3), no path
```

**No blocker.**

---

# Diff check of plan rev 2 (1436adf), 2026-12-21

Scope: `fdefa49..1436adf`, which touches the plan only (+68 / −24). Re-run in a scratch tree
`.worktrees/w38-plan-dry2`, detached at 1436adf and removed afterwards.

## Verdict: approve

## What I ran

### P-R3: Task 12 Step 3, literal

`NAMES_RE` was a dummy word, and `TMPDIR` the session scratchpad.

```
grep -c ... canary-plant.txt                                   -> 2
git diff --name-only --diff-filter=d -z origin/main | xargs -0 grep ... | wc -l   -> 0   (the 5 files on the branch)
NAMES_RE unset: bash: line 1: NAMES_RE: set it from the build brief   (the guard stops the step)
```

`/home/[[:alnum:]_]` no longer matches the plan's own mentions of the pattern. Task 11 Step 1 has the same guard.

### P-R1 and P-R2: helper tests, literal

I applied the plan's code for Tasks 2 and 5 and the `vid` pieces of Task 6. The fake camera's `--gop-s`, `--cra`
and `--skip-pkt` were written from Task 6's rev-2 text: a 7000-byte keyframe, NALs counted from 1, a skip on every
Nth, and `single` counting one-packet VCL NALs only. The test classes are the rev-2 blocks, run under the suites
lock.

```
units: test_annexb test_fakecam test_helper_w38.OpenGap   Ran 69 tests  OK
NetEnds.test_stall_has_a_silent_established_socket ... ok         (P-R2: --stall-after-s 8)
VidEnds.test_skipped_packets ... ok                               (P-R1: first-cont/mid/last :2 over 14 s, single :3)
VidEnds.test_healthy_2_s_gop ... ok
VidEnds.test_a_25_s_gop ... ok
VidEnds.test_cra_keyframes_count_for_kg_not_idr ... ok
VidEnds.test_p3_stop_has_net_and_vid ... ok
Ran 6 tests in 156.288s  OK
N-after (sample after self._stream.close()) vs the 8 s stall test:  KeyError: 'net'  FAILED (errors=1)
```

The author left N-after un-run; it now dies against the fixed test.

## The nits

- **n1 closed.** Task 3 Step 2 now expects `Ran 15 tests`, `FAILED (failures=11, errors=1)`, with the stop,
  unknown-end and unlatch cases passing. That matches my first dry run.
- **n2 closed.** `EndsCase` holds `end_of` and has no tests. `AtEnds`, `NetEnds` and `VidEnds` subclass it, so no
  helper run repeats. Subtests get their own tree (`sub=`).
- **n3 closed.** The comment on `test_a_25_s_gop` says why 27 s suffices.

## Nothing else in the diff

The rev-2 summary at the top states what the author re-ran and what they did not.

## Privacy (plan rev 2)

```
ipv4: 127.0.0.1 192.0.2.11   MAC 0   names 0   /home/<path> 0   serial-like 0
```

## Not run

`--reset-step` (Tasks 4, 5, 6 and 7) is unchanged since rev 1 and was not built here. The build's own runs and
S17 cover it.
