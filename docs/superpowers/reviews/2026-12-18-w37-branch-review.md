# W-37 whole-branch review (2026-12-18)

Reviewer: W-37 slot 8 (reviewer/build). I did not build this. I judged the code and re-ran the tests and mutants
myself, in a throwaway detached tree (`.worktrees/w37-brv`), one at a time under the suite lock.

- Branch: `origin/feat/w37-camera-drops` at `6de4fffddbe9448be004f2e34c29d7ed1b3d81e3`. origin/main `a4c83ef` is an
  ancestor.
- Range: `git diff 0e2d07c 6de4fff`: T1 `0dd5ddd` … T7 `e3a9de4`, fix wave `196572b` + `6de4fff`. 19 files,
  +514/-33.
- Against: spec rev 2b `docs/superpowers/specs/2026-12-13-w37-camera-drops-design.md` (D1-D15, §5, §8, §9), plan
  `61a63d1`, plan review `895427a` (P-R1, P-R2).

Names here are cam1 (the terrace camera) and cam2 (the porch camera) only.

## Verdict

**approve_with_changes.** Nothing blocks the merge. Every D that the build owns is implemented as the spec says, and
nothing goes beyond it. The tests fail when the code is broken: 11 of my 12 mutants are killed, as are P-R1's and
P-R2's. One test gap (B-R1) and two small notes are left. None of them needs a code change before the merge.

## 1. Per decision

| D | where | verdict |
|---|---|---|
| D1 out_idle at 15 s after the first IDR | `main.py:118-121`, `constants.py:32` | ok: `first_idr_at is not None and now - last_write >= OUT_IDLE_S`, in the once-a-second block, after the keepalive check and before no_video (§5.1) |
| D2 bytes, not video; NO_VIDEO_S stays 20 | `output.py:203` (`_write`, after each accepted chunk) | ok: one place, under both `write_au` and `_write_frames` (audio). `NO_VIDEO_S = 20` unchanged |
| D3 `session_end` why `out_idle` | `main.py:120` | ok |
| D4, D8 ladder and ceiling unchanged | `policy.py` not in the range | ok |
| D5 why on net_fail/session_end/protocol_fail, ka, eof; none on auth_fail/stop/start_timeout | `main.py:116, 125, 140-145` | ok. auth_fail: no why (test). stop/start_timeout: `_why` unchanged, W-27's tests green |
| D6 system-observe on the frigate app only | `snapcraft.yaml:146` | ok in the yaml. **Not pinned** for the other apps (B-R1) |
| D7 manual connect, README, no store request | README, snap description, probe V5 | ok. The fix wave added the snap description's connect line (consistent with the README; not an unasked change) |
| D9 built on main a4c83ef | merge-base | ok |
| D10 nothing new for cam2 | no such change | ok |
| D11 cause() never raises; the call site guards too | `camera.py:236-246`, `main.py:141-145` | ok: `except Exception` inside, and a second one at the call site. BaseException (a SIGTERM's Terminating) passes through on purpose (test) |
| D12 the displayed chain, not `_chain` | `camera._shown` | ok: `__cause__`, else `__context__` unless `__suppress_context__`; a `seen` set ends cycles. `_chain` unchanged for `classify` |
| D13 a P1 SIGTERM keeps run()'s net_fail cause | `_why` unchanged; `_term` gives `net_fail` in P1 | ok (test: `net_fail ECONNREFUSED` after a SIGTERM) |
| D14 new tests in new files; only the two moved tests edit old files | `test_helper_w37.py` new; `test_camera.py` (allowed by §8); w27 and s1 the moved ones | ok. `test_output.py`, `test_fakecam.py` and `test_helper_w25.py` are untouched |
| D15 wording | docs | not in the code range; F3 holds the leftover wording |

**The checks the brief named.**
- **out_idle cannot fire before the first IDR.** The guard is `first_idr_at is not None`. `_first_idr` is set only
  after the IDR's `_write` returns, and that `_write` has set `last_write`, so `now - None` cannot happen. The unit
  test runs 30 s in P2 with `first_idr_at=None` and `last_write=0.0`, so a missing guard fires (mutant T2a, killed).
- **out_idle cannot fire while audio bytes flow.** `write_audio` → `_write_frames` → `_write` sets `last_write`. In
  process, a stand-in that moves `last_write` on each body ends `no_video` at 20.0 s, not `out_idle`. In the real
  process, AudioOnGuard (real ffmpeg, tone audio, `--no-video-after-s 8`) ends `no_video` and prints no `out_idle`.
  The video-only mutant (T2c) fails both.
- **No session_end without a why.** Every `raise _SessionEnd` in `run()` sets one first: `ka`, `out_idle`,
  `no_video`, `eof`. `classify` → `session_end` always reaches the cause block. The `camera is None` branch gives
  only net_fail or protocol_fail. A SIGTERM never gives `session_end` (`SIG_EV`). grep: no other `session_end`
  writer in `ezviz_source`.
- **The call site never loses the end record.** A raising `camera.cause` gives `other`, in process (mock) and in the
  real helper (`raise_cause` hook): the end record, then a logout, and no `Traceback` on stderr.
- **Privacy.** The why values are a closed set (`fin rst tmo dev other ka eof out_idle no_video stall`) plus
  `errno.errorcode` names. No message text, address or serial can reach the ledger or stderr. The S1 matrix now
  checks the `fin`, `tmo`, `ECONNREFUSED`, `out_idle` and audio-on `no_video` rows for host and port.

## 2. Findings

**B-R1 (test gap, small; for the next touch of the packaging test or a follow-up): D6's "frigate app only" is not
pinned.** `tests/m9-packaging.test.sh:140` pins the frigate app's exact plug list, and nothing else checks the other
apps. My mutant T7b adds `system-observe` to `validate-config`'s plugs (`snapcraft.yaml:152`), and
m9-packaging stays green (exit 0). A one-line check would close it: `system-observe` appears in exactly one
app's `plugs:` line, the frigate one. It does not block the merge. The yaml is right today, and the review read
it.

**B-n1 (F4, judged): a follow-up, not a fix now.** Confirmed in process: `PyEzvizError ← OSError(9999) ←
TimeoutError` gives `other`, not `tmo`. So does `PyEzvizError ← DeviceException ← OSError(9999)` (not `dev`). The
reason is that `errno.errorcode[n]` raises `KeyError`, which leaves the whole walk. D11's text ("an errno with no
name gives `other`") is met, and the spec's own test (`OSError(9999)` alone gives `other`) would pass with
`errorcode.get()` too. Reach is near zero:
- Linux kernel errnos all have names.
- The one common unnamed family, `socket.gaierror`'s negative EAI codes, cannot occur: `camfile.py:73` accepts only
  an IPv4 host, so there is no DNS lookup.

The fix (`errorcode.get(e.errno)`, and an unnamed link counts as not recognized) needs one test and a one-line
spec note. It belongs in the follow-up spike that reads (B)'s whys, not in this merge.

**B-n2 (the rig's G, known M4): `tod` compares go2rtc's log time of day with the ledger's.** A gap that crosses
local midnight gives a wrong `dt`. That is cosmetic, because the rig runs one 17 s gap that starts 25 s into the run.
The builder's final review recorded it already. No change.

**F2 and F3 stand as written.** F2: no VM or smoke harness connects system-observe. F3: wording in the findings doc
and spec §1. Neither is in this range.

## 3. Evidence (this session, tree `.worktrees/w37-brv` at `6de4fff`, Python 3.12.3 venv)

**Unit tests the range touches**, under the lock:
`python -m unittest test_helper_w37 test_helper_w27 test_helper_s1 test_camera test_output` → `Ran 92 tests in
431.377s`, `OK`.

**My mutants, one at a time, tree restored after each** (`git status --porcelain` empty at the end):

| # | task | mutant | test run | result |
|---|---|---|---|---|
| X2 | T2 | P-R1's: `>= OUT_IDLE_S` → `>` | OutIdle | **killed**: `16.0 != 15.0` |
| X7 | T3 | P-R2's: `_shown` without its `seen` check | CauseTests | **killed in 5.0 s, no hang**: "cause() did not end on a cyclic chain" (whole run 5.8 s) |
| T2a | T2 | the `first_idr_at is not None` guard → `True` | OutIdle | **killed**: `15.0 != 30.0` (fires in P2) |
| T2b | T2 | no `eof` why on the iterator's end | WhyInProcess | **killed**: why `None` |
| T2c | T2 | `last_write` set by video only (moved from `_write` to `write_au`) | OutputLastWrite + AudioOnGuard (real process) | **killed**: `3.0 != 7.5`; `(75, 'out_idle') != (75, 'no_video')` |
| T3a | T3 | `tmo` for any TimeoutError (the errno check dropped) | CauseTests | **killed**: `'tmo' != 'ETIMEDOUT'` |
| T3b | T3 | `_shown` never follows `__context__` | CauseTests | **killed**: `'other' != 'rst'` (unsuppressed context) |
| T3c | T3 | the shallowest recognized link wins (`return w`) | CauseTests | **killed**: 3 failures, `'dev' != 'tmo'` |
| T4a | T4 | no why on `protocol_fail` | WhyInProcess | **killed**: `('protocol_fail', None)` |
| T4b | T4 | the call site's own `except` removed | WhyInProcess | **killed**: ERROR (RuntimeError leaves run()) |
| T7a | T7 | probe.sh's V5 loop without system-observe | probe.test.sh | **killed**: "system-observe unconnected: exit 1 [want 1 got 0]" |
| T7b | T7 | system-observe also on `validate-config` | m9-packaging.test.sh | **survived** (exit 0): B-R1 |

**The go2rtc rig and the shell tests** (each under the lock):

- `tests/ezviz/serve-ezviz.test.sh` (go2rtc 1.9.14 from the snap file): **115 ok, 0 FAIL, all 114 checks ran**,
  in 386 s of scenarios. 6m passed this time.
  - **G** (a 17 s gap, audio off): "session_end why out_idle within 2 s of go2rtc's i/o timeout
    [why=out_idle end-timeout=0.5 s]". Exactly one i/o timeout and one more login (logins 1 → 2). Ledger: `attempt
    login_ok published session_end attempt login_ok published`. Bytes flowed again (`bytes_recv 4861552 →
    5578503`) at +69.6 s after the end, inside the 90 s limit.
  - **Gm** (`OUT_IDLE_S = 20`, the package diff is that line only): "G's out_idle verdict is FAIL; the §3 path,
    output_end why stall [ledger: attempt login_ok published output_end]".
- `tests/m9-packaging.test.sh`: exit 0, 66 ok, 0 FAIL ("S2: frigate app plugs: D24 added none; W-37 added
  system-observe (D6)").
- `tests/hub/probe.test.sh`: exit 0, 61 ok, 0 FAIL. This includes f2b, "system-observe unconnected: exit 1".
- `tests/hub/ezviz-ledger.test.sh`: exit 0, 50 ok, 0 FAIL ("a cause why counts: net_fail+EHOSTUNREACH and
  session_end+tmo (W-37)").

**Canary** over the 514 added lines of `git diff 0e2d07c 6de4fff`: IPv4 other than 127.0.0.1 0, MAC 0, 16+ hex 0,
serial-shaped 0, secret words 0, his name 0.

## 4. Acceptance S1-S6 (the evidence I re-ran or read)

- **S1** holds. OutIdle 5/5. The moved W-27 test 3 asserts `out_idle` at 14.5-17 s. The S1 matrix row is
  `out_idle`, with a `no_video` row that has audio on. §8's three (A) mutants (threshold, before the IDR, video
  only) are X2/Gm, T2a and T2c, all killed.
- **S2** holds. CauseTests 9/9, plus 4 SessionTests against the fake camera (fin, tmo, ECONNREFUSED, a silent
  login is tmo), EndCause 5/5 in the real helper (fin, rst, tmo, a raising cause, D13). ka and eof come from
  WhyInProcess. stop carries no why (W-27's tests are green and `_why` is unchanged). §8's (B) mutants: shallowest
  (T3c), the call site (T4a, T4b), context handling (T3b). The builder also killed the suppressed-context and
  no-own-catch mutants (B3, B4).
- **S3** holds: G passes with out_idle at +0.5 s, one more login and bytes again at +69.6 s, and Gm takes the
  output_end stall path.
- **S4** (this branch's part) holds: AudioOnGuard is green, and its mutant (T2c) is killed. W-25 rev 13's S2fv19 is
  owed by rev 13 (§8), and the controller records it on W-25.
- **S5** holds: m9-packaging passes with the new plug list, and probe.test passes with the V5 line that names
  system-observe. My T7a mutant is killed. My T7b mutant survives: D6's "frigate app only" is not pinned (B-R1).
- **S6**: I did not re-run the whole `tests/ezviz` unit suite (the builder's 635 OK on `e3a9de4`), nor
  `serve-ezviz-audio.test.sh`. After `e3a9de4`, the fix wave touches only the snap description, the README and one
  comment in `signals.py` (`git diff e3a9de4 6de4fff`). The suites I did re-run are listed above.

## 5. Scoped re-review of the B-R1 fix wave, 57e2aea (slot 10, 2026-12-18)

**Verdict: approve.** B-R1 is closed. D6's "frigate app only" is now pinned. One nit (n1) is left; it does not block.

**Scope.** `git diff --stat 6de4fff 57e2aea` shows one commit and one file: `tests/m9-packaging.test.sh | 8 ++++++++`.
Nothing else changed. The new check, `apps_plugging system-observe`, reads the `apps:` section, splits each app's
`plugs: [...]` line on commas and prints every app that lists the plug. The check passes only if that output is
exactly `frigate`.

**Evidence** (detached tree `.worktrees/w37-rrv2` at `57e2aea`, every run under the suite lock; each mutant is one
`sed` on `snap/snapcraft.yaml`, restored with `git checkout`, and `git status` was clean at the end):

| run | change | m9-packaging | result |
|---|---|---|---|
| base | none | exit 0, 67 ok, 0 FAIL | green (66 ok before plus the new check) |
| T7b | system-observe also on `validate-config` (l.152) | exit 1, the new check FAILs | **killed** (it survived in §3) |
| T7c | also on `logrotate` (l.185, the last app with plugs) | exit 1, the new check FAILs | killed |
| T7d | also on `go2rtc` (l.91, the first app), placed first in the list | exit 1, the new check FAILs | killed |
| T7e | removed from frigate | exit 1, the D24 exact-list check and the new check FAIL | killed |
| T7f | moved from frigate to `validate-config` | exit 1, both checks FAIL | killed |
| T7g | `validate-config`'s plugs rewritten as a YAML block list (`- system-observe`) | exit 0 | survives (n1) |

shellcheck 0.11.0 at CI's level (`--severity=warning -x -e SC2148,SC2034,SC2164`) on the file: exit 0, no output.

**n1 (nit, no change needed now).** `apps_plugging` reads only the flow form, `plugs: [a, b]`. A block-list
`plugs:` would hide the plug from it (T7g). Every app in `snapcraft.yaml` uses the flow form today, so the check
holds for the file as it stands. If an app ever moves to a block list, the check should parse that form too.
A top-level `system-observe:` declaration does not widen the plug. snapd binds a declared plug to all apps only
when no app lists it, and frigate lists it.
