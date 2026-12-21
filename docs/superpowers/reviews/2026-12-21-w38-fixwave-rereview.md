# W-38 fix wave: scoped re-review of 7138d1e..18f86b1

Reviewer: slot 7, 2026-12-21; not the author. It follows the branch review of 7138d1e
(`2026-12-21-w38-branch-review.md`, same branch). Work tree `.worktrees/w38-rrv`, detached at 18f86b1.

## Verdict

- **Branch at 18f86b1: approve.** Nothing must be fixed before the merge.
- **Spec wording change (18f86b1): re-approved.** It records what the reviewed code does and changes no decision (§3).
- One follow-up is worth doing soon: the CI step for the helper tests has 80 s left of its 30-minute limit (§5, f1).

## 1. Scope

`git diff --name-status 7138d1e 18f86b1`: the spec, `test_analyse_w38.py`, `test_annexb.py`, `test_camera_w38.py`,
`test_fakecam.py`, `ezviz-ledger.test.sh`; all modified, 81 lines added, 6 removed. The diff over `spike/`, `snap/`,
`docs/w38/`, `tests/hub/ezviz-ledger.sh` and `tests/ezviz/fakecam.py` is empty: no production, tool or fake-camera code.

## 2. Mutants

Each is one exact-once text change on 18f86b1. I ran only the named test, restored the file and ran the test again.
"Killed" means that test failed by assertion, and every restored run was green. The tree was clean afterwards.

| earlier survivor | changes tried | killed by |
|---|---|---|
| R-irap-noBLA | 19-21 only; without 18; without 21 | `test_last_irap_marks_every_irap_type_and_no_neighbour` |
| R-dr-noshort | `short` not counted | `test_a_short_fu_is_one_dr` |
| R-sk-1000 | limit 1000; limit 1002 | `test_sk_step_1001_counts_and_1002_is_a_renumbering` |
| R-sk-back-moves | a step back moves the last number | `test_a_step_back_keeps_the_last_number` |
| R-sk-held | held PT 96 not counted | `test_sk_counts_pt_96_while_held` |
| R-sk-anypt | every payload type counted | `test_sk_ignores_gaps_in_the_audio` |
| R-where-anylink | any exception link read | `test_a_link_that_is_not_the_librarys_gives_no_word` |
| L-kg-gt | `>` 20000 | ledger check "a bool and a seventh key are bad…" |
| L-bool-ok | `isinstance(…, int)` | the same check |
| L-extra-key | extra keys allowed | the same check |
| E7-share | at least 1/2; more than 1/2; 3/5; more than 2/3; 3/4 | `test_the_share_is_two_thirds` |
| E7-sk-ge | `>` 1 a minute; limit 0.9 | `test_one_skipped_packet_a_minute_is_a_packet_gap` |
| F8, fake camera | each of `--cra` without `--gop-s`, `--skip-pkt` with `--real-shape`, N < 2, and `--gop-s` with `--real-shape` accepted | `test_w38_argument_refusals` |

**All 12 earlier survivors and the three F8 refusals are killed: 24 of 24 changes. None is left.**

I also tried four changes that nobody had listed. All four survive, all on correct code, and all are nits (§5, n1-n3).

**E7 share.** Spec rev 5 (8c081e1) §3, lines 145-146: "the row that holds for at least 2/3 of its starved sessions.
Undecided when no row reaches 2/3". The code has `E7_SHARE = 2 / 3` with `>=`. The earlier review's table had the
rule and the mutant the wrong way round, and slot 6's correction is right. The new test fails for the weaker and the
stricter variants alike. The floating-point comparison agrees with exact 2/3 for every count up to 1,999.

## 3. The spec change, for re-approval

The spec at 7138d1e is byte-identical to the approved rev 5. I ran `policy._wasted`, `_flap_end` and `decide` over
every end event in each phase, followed by a short live session, to see which ends raise `u`:

| end | counts in `u` | starts a flap wait itself |
|---|---|---|
| `unknown_end` before video (P2) | yes | no |
| `start_timeout` before video (P2) | yes | no |
| `stop` after video | no | no |
| `unknown_end` after video | no | no |
| `auth_fail`, any phase | no, and it latches | no |

- **n1 (§5.4, D6): approved.** The new text says exactly this. Rev 5 contradicted itself: its definition ("a failed
  start = P1 or P2 with a rung end") counted these starts, while a later sentence said an `unknown_end` never counts.
  The approved plan's code and `docs/w38/replay.py`, which produced the spec's figures, already used the definition.
  So the rule, the constants, the figures and the approved behaviour are all unchanged.
- **A `stop` before video** would count if a ledger held one, but the helper never writes it: `SIG_EV` gives
  `net_fail` in P1, `start_timeout` in P2 and `stop` only in P3. The spec's "after video" is therefore accurate.
- **n2 (§5.6): approved.** "Two other docs name him in these places" matches the two files listed, and all five cited
  lines do name him. It is not a full count; F7 has that.

**Re-approval: yes.** The spec branch still holds rev 5; the new wording reaches main with the merge.

## 4. Suites, lint, privacy, CI

Under `flock -w 3600 /tmp/claude-1000/chim-suites.lock`, 21:39:56-22:12:34Z, at 18f86b1:

```
mutants, then git status clean
ezviz-ledger.test.sh   rc=0 ok=56 FAIL=0
test_fakecam           rc=0 Ran 26 tests in 75.303s    OK
tests/ezviz unit       rc=0 Ran 714 tests in 1853.604s OK, none skipped
```

- Shellcheck 0.11.0 with CI's flags on `tests/hub/ezviz-ledger.test.sh`: rc 0.
- Privacy grep over the 81 added lines: 0 for his names, private IPv4, MAC addresses, `/home/`, e-mail addresses,
  serial-like tokens and the laptop's 44 saved network names (counted, never printed).
- **CI, PR #26 at 18f86b1:** `lint-test` passed in 36m39s, including the helper suite (714 tests in 1719 s) and the
  ledger test. It skips `serve-ezviz`, `serve-ezviz-audio`, `restart-gate`, `make-clips` and `serve`, which need a
  local snap file. `build-and-release` was still pending at 22:12Z.
- **Not re-run by me:** `serve-ezviz`, `serve-ezviz-audio`, arm64-vm, m9-packaging, harness-plugs and the other hub
  suites. They were green at 7138d1e in the branch review, and no file they test has changed.

## 5. Findings (none blocks the merge)

- **f1, follow-up: CI's helper-test step is about to hit its limit.** `lint-test.yml:121` sets `timeout-minutes: 30`.
  The step took 1,408 s on the W-37 branch, 1,628 s at 7138d1e and **1,720 s of 1,800 s** at 18f86b1. The same suite
  took 1,854 s on this laptop. A slightly slower runner turns the check red with no fault in the code, on main as well
  after the merge. Raise the limit (45 minutes, say) or split the step. This is a workflow edit, outside this wave.
- **n1, nit:** the IRAP test's name says "no neighbour", but it checks only types 1 and 9 outside the range. Widening
  the range to 10-21 or 16-23 survives. Those extra types are reserved in HEVC.
- **n2, nit:** the ledger's `kg` lower edge is not pinned: `>= 19999` survives, because both 19999 records in the new
  fixture are the bad ones and are never summed.
- **n3, nit:** the keyframe control's own 2/3 (fed sessions) is not pinned: changing only that use to 1/2 survives all
  of `test_analyse_w38`. It shares the `E7_SHARE` constant, whose value is pinned.
- **n4, nit:** the docstring of `policy._wasted` still says "stop, unknown_end and auth_fail never are", the wording
  the spec just dropped. `replay.py:48` has the same sentence. Fix them the next time those files are touched.
