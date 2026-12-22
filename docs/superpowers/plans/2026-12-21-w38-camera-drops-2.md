# W-38 camera drops, part 2: `at`, `net`, `vid`, the flap ladder and W-37's leftovers — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Record on each session's end record where the library error was raised (`at`), the media socket's TCP
counters (`net`) and what the helper wrote (`vid`), so the next evening's read can tell who ends the sessions and why
Frigate starves. Replace the flat "one published session resets everything" behaviour with the flap ladder. Close
W-37's four leftovers.

**Architecture:**
- `camera.where()` maps a library message to a closed-set word. `camera.tcp_counters()` reads six `TCP_INFO`
  integers, and `CameraSession` samples them on the media socket before it closes.
- The reassembler counts missing RTP sequence numbers (`sk`) and whole NALs thrown away (`dr`). `AccessUnits` marks
  IRAP. A small `vid.Counters` keeps `au`/`idr`/`kg`.
- `main.Helper.end()` writes the three fields, beside `st` and `aud`.
- `policy.decide` gains one more term, `_flap_end`, in its `max(...)`.
- The ledger tool prints a second line per camera, and `analyse.py` gains [L], the E7 rule.
- Harness plug lines, wording fixes and `errorcode.get()` complete the scope.

**Tech Stack:**
- Python 3.12 (the laptop venv `tests/ezviz/venv.sh`; the snap runs 3.11) and pyEzvizApi 2.0.0.
- The loopback fake camera `tests/ezviz/fakecam.py`.
- bash, plus shellcheck 0.11.

**Spec:** `docs/superpowers/specs/2026-12-21-w38-camera-drops-2-design.md`, rev 5, 8c081e1. It was approved by
him on 12-21 and by the reviewer (report 4cca297 on `review/w38-spec`). Read §5, §7, §8 and §10 before Task 1, and
§3's E7 rule before Task 9.

**Every task runs on Claude Code (W-489 Q6.a1).** Reason: a ```chim-oc-step``` manifest takes commands only with a
`cwd` under `apps/` or `packages/` (Chim's `packages/contract/src/oc-step.ts`), and this repo has neither. Each task
also needs the hash-locked venv, the fake camera on loopback, and the suites lock on the laptop. So no task carries
a step block; each says "Runs on: Claude".

**Dry run (this plan, 2026-12-21, a scratch tree at 8c081e1, removed afterwards).** Where the plan's risk sits:
- **The flap rule inside `decide`** (Task 3's `_flap_end`, written as below):
  - `test_policy` + `test_policy_w34`: `Ran 47 tests`, exactly one failure,
    `test_D3b_a_published_session_resets_the_ladder_to_60`, `AssertionError: 1800001880.0 != 1800001340.0` (n11).
  - Against `docs/w38/replay.py`'s own wrapper (flap `None` with the rule in `decide`, against `flap_end_rev2` with it
    outside), identical on every case: spell seeds 1-5 at most 8 an hour; `300-1` 10; `305-1-1` 10; `N-300` 12;
    `N-1-N-300` 11.
  - The full [R5] search with the rule in `decide`: worst 12 an hour at `('N', 300)`.
- **`sk`/`dr` in the reassembler** (Task 2's `_count_seq`, recorded right after `_track`):
  - healthy stream with a parameter carrier numbered in the video sequence and PT-104 audio: `sk 0, dr 0`;
  - 2nd of 5 fragments lost: `1, 0`;
  - last fragment lost: `1`;
  - a lost single-packet NAL: `1`;
  - a repeat, a jump of 5,000, the next packet and the wrap: `0`;
  - an implausible NAL: `dr 1`;
  - an FU past a 600-byte cap with its later fragments: `dr 1`;
  - `test_annexb` stays OK.
  - The R13 mutant (recording moved after the parameter check) gives the healthy case `sk 1`, so it is killed.
- **The plan's own tests, second scratch tree** (this plan's code blocks extracted as written, the plan's code
  applied):
  - Task 1's F4 tests: 2 FAIL (`'other' != 'tmo'`) before, OK after.
  - Task 2's `W38Counters` and the old `test_annexb`: OK.
  - Task 3's `test_policy_w38`: OK. The n11 check holds (one failure, the D3b line). After the move, all three
    policy modules are OK.
    - Two expectations first computed by hand were wrong: the failed-start and synthetic-P1 cases. There the main
      ladder's second rung (300 s) is the wait, and the flap term adds nothing (checked with `_flap_end` patched to
      0). They are corrected, and the failed-start case gained three short sessions, so FL-failtrig dies.
  - Task 6's in-process `OpenGap`: OK (`kg` 24000); V-open gives `2000 != 24000`.
  - Task 9's `test_analyse_w38`: OK.
  - Task 10's `harness-plugs.test.sh`: before the edits it flags exactly the predicted lines; after them it passes,
    and so does `battery.test.sh` (rc 0). Shellcheck 0.11 is clean.
  - Mutants killed: Task 1 by its test; Task 2 5/5; Task 3 8/8; Task 6 V-open; Task 9 2/2; Task 10 H-1.
  - **Not dry-run:** the fake camera's new options (`--reset-step`, `--gop-s`, `--cra`, `--skip-pkt`) and the
    end-to-end helper tests of Tasks 4-7. They need the fake camera built first; their numbers come from the spec's
    §7 and are checked when each task runs.
- **`TCP_INFO` on loopback:**
  - after 1 MB, `si` 22 = `ss`'s `segs_in:22`, and `rtt` 87 µs = `ss`'s `rtt:0.087`;
  - after the peer's close, `ts` 8;
  - after an `SO_LINGER 0` close, `ts` 7.

**Rev 2 (after the plan review, approve_with_changes):** P-R1, P-R2, P-R3 and nits n1-n3. These were re-run in a
scratch tree at rev 1 with the plan's Tasks 2, 5 and 6 code and the fake camera's new `--gop-s`, `--cra` and
`--skip-pkt` written as Task 6 describes them, under the suites lock. The tree was removed afterwards.
- **P-R2:** the stall at 8 s ends `session_end tmo` after the publish, with `net` `ts 1`, `lr` 10011.
- **P-R1:**
  - first-cont, mid and last at `:2` over 14 s each skip 3 packets, and `vid` shows `sk 3, dr 0` (and `kg` 4000:
    two keyframes in a row lost their middle);
  - single at `:3` skips 114, `sk 114`.
- **The other `vid` cases:**
  - healthy 2 s GOP: `au 749` of 750 sent, `idr 15`, `kg 2001`;
  - 25 s GOP at 27 s: `kg 25000`;
  - CRA: `idr 1`, `kg 2000`.
  - The module: `Ran 6 tests … OK`.
- **P-R3:** Task 12's canary step, run as written with a dummy names pattern, prints `2` for the planted file and `0`
  for the branch diff. With no names pattern it stops at the guard.
- **Not re-run:** the sample-after-close mutant against the 8 s stall test. The suites lock was busy; the reviewer
  showed that test kills it.

## Global Constraints

- **Where to build.** Base: origin/main 72019c7, or origin/main as it is when the build starts (D13). Build in
  `.worktrees/w38-build` on a new branch `feat/w38-camera-drops-2` from origin/main, never in the main checkout:
  `git worktree add -b feat/w38-camera-drops-2 .worktrees/w38-build origin/main`, from the main checkout.
- **What the spec branch adds.** It carries `docs/w38-findings.md`, `docs/w38/analyse.py` and `docs/w38/replay.py`
  (and this plan). Task 0 brings them in with `git checkout origin/spec/w38-camera-drops-2 -- <paths>`.
- **The closed sets:**
  - `at`: `<step>.send`, `<step>.read` for the ten step names; `media.first`, `media.drain`, `media.read`, `login`,
    `other`.
  - Step names: `control-0` … `control-5`, `control-111050`, `play-login`, `media`, `keyframe` (§5.1).
  - `net` keys: exactly `ts lr rtt rtx si ooo`.
  - `vid` keys: exactly `au idr kg sk dr`.
  - Every value is an `int` clamped to 0..2^32-1 (§5.2, §5.2a).
- **Which end gets which field.**
  - `at` goes only on the end it was set for (`session_end`, `protocol_fail`, a P1 `net_fail`). It never goes on
    `auth_fail`, `stop`, `start_timeout`, `output_end`, or a watchdog end (`out_idle`, `no_video`, `ka`, `eof`) (§5.1).
  - `net` and `vid` go on every end record whose session reached the media socket (factory call 10), whatever the
    event, `stop` included (§5.2, §5.2a).
- **`camera.where()` returns `str`, always a closed-set word.** It gives `other` when nothing matches. The spec's
  `str | None` is narrowed: no caller needs `None`.
- **Flap constants.** `FLAP_SHORT_S = 300`, `FLAP_S = (60, 120, 300, 600)` in `constants.py`, right after
  `LADDER_RESET_IDLE_S`, each commented `W-38 D6`. Nothing else in the policy changes (§10). The code's default
  ceiling stays 60. The hub's ceiling is his choice in the deploy ask (D7) and is not a code change.
- **Existing tests edited:**
  - `test_policy.py`: only `test_D3b…` moves, after the n11 check.
  - `test_helper_s1.py`'s matrix gains rows.
  - `test_annexb.py` gains one class.
  - `tests/hub/ezviz-ledger.test.sh` gains fixtures.
  - `tests/arm64-vm/battery.test.sh` expects "5 plugs".
  
  Nothing else in `tests/` changes its expectations.
- **The files W-25 rev 13 also touches** (`constants.py`, `main.py`, `ezviz-ledger.sh`, `ezviz-ledger.test.sh`; spec
  §6): keep W-38's hunks apart from the `AUDIO_*` block, `END_KEYS`/`AUD_KEYS`, `_audio_end`/`_aud` and the `aud`
  part of the camera line.
- **Locks and paths.** Suites, rigs and any test that starts a helper, a fake camera or ffmpeg run only under
  `flock -w 3600 /tmp/claude-1000/chim-suites.lock`, one at a time. Put `/snap/bin` on PATH (yq). Set `TMPDIR` to
  the session scratchpad. The CI-equivalent shellcheck is
  `~/.cache/frigate-w23/shellcheck011/bin/shellcheck --severity=warning -x -e SC2148,SC2034,SC2164`.
- **The canary grep before each commit.** Over the changed files:
  - IPv4 addresses (`[0-9]{1,3}(\.[0-9]{1,3}){3}`, with loopback `127.0.0.1`, the RFC 5737 `192.0.2.*` test markers
    and version strings judged by eye);
  - MAC patterns;
  - `/home/` followed by a path character (`/home/[[:alnum:]_]`);
  - the names pattern `$NAMES_RE` the controller's build brief gives. The repo is public, so the plan does not spell
    his names or the network name.
  
  It must find 0 hits.
- **S17's "runner" for this repo** is the laptop under the suites lock (as W-37's whole-suite step), plus GitHub's
  `lint-test` on the pushed branch. Skipped tests count as failures there.

## Review Focus

1. **A camera that renumbers its RTP sequence mid-session** (an encoder restart, a new stream). `sk` must not jump by
   thousands. Expected: a step of 1,002-32,767 adds 0 and moves the last number. A repeat or a step back adds 0 and
   keeps it. Pinned by Task 2's `test_sk_ignores_repeats_jumps_and_the_wrap`.
2. **A SIGTERM after `run()` classified a `session_end`.** The end becomes `stop` (E13). Expected: the `stop` record
   carries no `at` (it was set for `session_end`), but keeps `net` and `vid` (facts about the socket). Pinned by
   Task 4's `test_a_sigterm_after_a_classified_end_writes_no_at` and Task 6's `test_p3_stop_has_net_and_vid`.
3. **`TCP_INFO` on a socket the library already closed** (the keyframe socket after its step, or after `close()`).
   Expected: `None`, never an exception out of `__exit__`; a second `__exit__` keeps the first sample. Pinned by
   Task 5's `test_closed_socket_gives_none`, `test_second_exit_keeps_the_first_sample` and its call-11 mutant.
4. **Ledgers from the older helper, or hand-edited ones with odd types.** Expected: the causes line prints `-` for
   a field with no record and `bad:<n>` for a malformed one; the first line and the exit code are unchanged. Pinned
   by Task 8's checks on the old fixtures and the `bad` fixture.
5. **The flap ladder after a dead helper** (D21: the next decision classes the open session with a synthetic end).
   Expected:
   - an open P3 becomes `unknown_end` (E17's fixed 60 s): not a wasted login, and no flap wait;
   - an open P1 becomes a synthetic `net_fail`: it counts as wasted but triggers nothing.
   
   Pinned by Task 3's `test_synthetic_ends`.

---

## File map

| file | change | task |
|---|---|---|
| `spike/ezviz/ezviz_source/camera.py` | `_why_of` `.get()`; `where()`; `tcp_counters()`; `CameraSession` keeps sockets, `net`, `media_socket()`, `reached_media()` | 1, 4, 5 |
| `spike/ezviz/ezviz_source/annexb.py` | `Reassembler.sk`, `.dr`, `_count_seq`; `AccessUnits.last_irap` | 2 |
| `spike/ezviz/ezviz_source/constants.py` | `FLAP_SHORT_S`, `FLAP_S` | 3 |
| `spike/ezviz/ezviz_source/policy.py` | `_wasted`, `_flap_end`, one more term in `decide` | 3 |
| `spike/ezviz/ezviz_source/main.py` | `self.at`, `_at()`; `_net()`; `self.vid`, `self.reasm`, `_vid()`; three keys in `end()` | 4, 5, 6 |
| `spike/ezviz/ezviz_source/vid.py` (new) | `Counters` | 6 |
| `tests/ezviz/fakecam.py` | `--reset-step`, `--gop-s`, `--cra`, `--skip-pkt` | 4, 6 |
| `tests/ezviz/test_camera_w38.py` (new) | F4, `where()`, `tcp_counters()` | 1, 4, 5 |
| `tests/ezviz/test_annexb.py` | class `W38Counters` | 2 |
| `tests/ezviz/test_policy_w38.py` (new); `tests/ezviz/test_policy.py` | the flap ladder; the D3b move | 3 |
| `tests/ezviz/test_helper_w38.py` (new) | `at`, `net`, `vid` in the helper | 4, 5, 6 |
| `tests/ezviz/test_helper_s1.py` | the S1 matrix rows | 7 |
| `tests/hub/ezviz-ledger.sh`, `tests/hub/ezviz-ledger.test.sh` | the causes line and its fixtures | 8 |
| `docs/w38/analyse.py`; `tests/ezviz/test_analyse_w38.py` (new) | [L] and its rule; its tests | 9 |
| `tests/arm64-vm/battery.sh`, `tests/arm64-vm/fixtures/stub/bin/snap`, `tests/arm64-vm/battery.test.sh`, `tests/spike-smoke.sh`, `tests/m9-rehearsal.sh`; `tests/harness-plugs.test.sh` (new) | F2 | 10 |
| `docs/w37-findings.md`, `docs/superpowers/specs/2026-12-13-w37-camera-drops-design.md` | F3 | 11 |

Commands run from the build worktree root unless they `cd`. `PY` is `$(bash tests/ezviz/venv.sh)`.
- A unit test runs as `(cd tests/ezviz && "$PY" -m unittest <module>[.<Class>[.<test>]] -v)`.
- A helper or fake-camera test runs the same way under the lock:
  `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash -c '...'`.

**Mutants.** Each task kills its spec §7 mutants after its commit:
1. Apply the one edit.
2. Run the named test and see it FAIL.
3. Restore with `git checkout -- <file>`.
4. Confirm `git status --short` is clean.

Record each mutant as `id: test → FAIL` in `.superpowers/sdd/w38-build/mutants.md`; the folder is untracked and
local. A mutant that survives stops the task: report it, do not weaken the test.

---

### Task 0: The build tree

**Runs on:** Claude (see the header).

- [ ] **Step 1: Make the tree, bring the spike's committed scripts in, and check the base**

```bash
git worktree add -b feat/w38-camera-drops-2 .worktrees/w38-build origin/main     # from the main checkout
cd .worktrees/w38-build
git fetch origin spec/w38-camera-drops-2
git checkout origin/spec/w38-camera-drops-2 -- docs/w38-findings.md docs/w38/analyse.py docs/w38/replay.py \
  docs/superpowers/specs/2026-12-21-w38-camera-drops-2-design.md docs/superpowers/plans/2026-12-21-w38-camera-drops-2.md
git commit -m "docs(w38): findings, spec rev 5, plan and the spike's scripts (W-38)"
PY=$(bash tests/ezviz/venv.sh); (cd tests/ezviz && "$PY" -m unittest test_policy test_policy_w34 test_camera test_annexb)
```

Expected: `OK` on the last line. If origin/main has moved past 72019c7, read `git log 72019c7..origin/main --stat`
for the files in the file map and note any shared hunk before Task 1.

---

### Task 1: F4 — `cause()` skips an unnamed errno (§5.7, D10)

**Runs on:** Claude.

**Files:**
- Modify: `spike/ezviz/ezviz_source/camera.py` (`_why_of`, the `errno.errorcode[...]` line)
- Create: `tests/ezviz/test_camera_w38.py`

**Interfaces:**
- Produces: `camera._why_of(e)` returns `errno.errorcode.get(e.errno)` for an `OSError` with an errno: `None` for an
  unnamed one, so `cause()` walks on.

- [ ] **Step 1: Write the failing tests.** Create `tests/ezviz/test_camera_w38.py`:

```python
"""W-38: F4 (§5.7), where() (§5.1) and tcp_counters() (§5.2)."""
import _path  # noqa: F401
import unittest

from ezviz_source import camera
from pyezvizapi.exceptions import PyEzvizError


def chain(*links):
    """links[0] is the top; each next one is the previous one's __cause__."""
    for a, b in zip(links, links[1:]):
        a.__cause__ = b
    return links[0]


class UnnamedErrno(unittest.TestCase):                                    # F4, D10
    def test_unnamed_errno_above_a_timeout_is_tmo(self):
        self.assertEqual(camera.cause(chain(PyEzvizError("x"), OSError(9999, "?"), TimeoutError())), "tmo")

    def test_unnamed_errno_below_a_timeout_is_skipped(self):
        self.assertEqual(camera.cause(chain(PyEzvizError("x"), TimeoutError(), OSError(9999, "?"))), "tmo")

    def test_a_lone_unnamed_errno_is_still_other(self):                   # test_camera.py:135 keeps passing too
        self.assertEqual(camera.cause(chain(PyEzvizError("x"), OSError(9999, "?"))), "other")
```

- [ ] **Step 2: Run it and see it fail**

Run: `(cd tests/ezviz && "$PY" -m unittest test_camera_w38 -v)`
Expected: 2 FAIL (`'other' != 'tmo'`); the lone case passes.

- [ ] **Step 3: Change `errno.errorcode[e.errno]` to `errno.errorcode.get(e.errno)` in `_why_of`.** Update its
  trailing comment: "an unnamed one gives None: the walk goes on (W-38 D10)". Nothing else changes; a `TypeError`
  from an unhashable errno still reaches `cause()`'s catch.

- [ ] **Step 4: Run it and see it pass**

Run: `(cd tests/ezviz && "$PY" -m unittest test_camera_w38 test_camera -v)`
Expected: OK.

- [ ] **Step 5: Commit**, then the mutant.

```bash
git add spike/ezviz/ezviz_source/camera.py tests/ezviz/test_camera_w38.py
git commit -m "fix(ezviz): cause() skips an unnamed errno instead of giving up (W-38 D10, F4)"
```

| id | edit | killed by |
|---|---|---|
| F4-1 | `errorcode.get(e.errno)` → `errorcode[e.errno]` | `test_unnamed_errno_above_a_timeout_is_tmo` |

---

### Task 2: `sk`, `dr` and IRAP in the reassembler (§5.2a, D17)

**Runs on:** Claude.

**Files:**
- Modify: `spike/ezviz/ezviz_source/annexb.py` (`Reassembler.__init__`, `_no`, `push_ts`, a new `_count_seq`;
  `AccessUnits.__init__`, `push_ts`, `flush_ts`)
- Modify: `tests/ezviz/test_annexb.py` (a new class at the end)

**Interfaces:**
- Produces:
  - `Reassembler.sk: int`: RTP packets missing on the video route.
  - `Reassembler.dr: int`: NALs thrown away whole with no packet missing.
  - Both start at 0 for each new `Reassembler`, which `main.run()` makes once per media session.
  - `AccessUnits.last_irap: bool`: whether the access unit the last `push_ts`/`flush_ts` returned holds a VCL NAL of
    type 16-21. It is `False` before any. The returned tuples are unchanged.

- [ ] **Step 1: Write the failing tests.** Append to `tests/ezviz/test_annexb.py`:

```python
class W38Counters(unittest.TestCase):
    """W-38 §5.2a: sk counts missing sequence numbers on the video route (recorded before the parameter check, R13);
    dr counts NALs thrown away whole with no packet missing (fu_cap, plausible, short only)."""

    @staticmethod
    def feed(r, pkts):
        for pt, seq, ts, payload, marker in pkts:
            r.push_ts(rtp_body(pt, seq, ts, payload, marker=marker))
        return r.sk, r.dr

    @staticmethod
    def idr_fus(seq0, ts, skip=None):
        """One IDR in five FU packets from seq0; `skip` leaves out that fragment's packet (its number is used)."""
        frags = fu(hevc_nal(19, 5000), 1001)
        assert len(frags) == 5
        return [(96, seq0 + i, ts, f, i == 4) for i, f in enumerate(frags) if i != skip], seq0 + 5

    def test_healthy_stream_with_carriers_and_audio_counts_nothing(self):
        r, pk, seq = Reassembler(), [], 1
        for n in (VPS, SPS, PPS):
            pk.append((96, seq, 0, n, False)); seq += 1
        pk.append((96, seq, 0, b"\x00\x01" + hevc_nal(1, 20)[2:], False)); seq += 1   # a carrier in the video sequence
        pk.append((104, 7, 0, b"\xd5" * 20, True))
        g, seq = self.idr_fus(seq, 3600); pk += g
        pk.append((104, 8, 0, b"\xd5" * 20, True))
        pk.append((96, seq, 7200, hevc_nal(1, 600), True))
        self.assertEqual(self.feed(r, pk), (0, 0))

    def test_a_lost_middle_fragment_is_one_packet(self):                  # not 3 (the fragments after the gap)
        g, seq = self.idr_fus(2, 3600, skip=1)
        self.assertEqual(self.feed(Reassembler(), [(96, 1, 0, VPS, False)] + g + [(96, seq, 7200, hevc_nal(1, 600), True)]),
                         (1, 0))

    def test_a_lost_last_fragment_is_one_packet(self):
        g, seq = self.idr_fus(2, 3600, skip=4)
        self.assertEqual(self.feed(Reassembler(), [(96, 1, 0, VPS, False)] + g + [(96, seq, 7200, hevc_nal(1, 600), True)])[0],
                         1)

    def test_a_lost_single_packet_nal_is_one_packet(self):
        self.assertEqual(self.feed(Reassembler(), [(96, 1, 0, VPS, False), (96, 3, 0, PPS, False)])[0], 1)

    def test_sk_ignores_repeats_jumps_and_the_wrap(self):                 # Review Focus 1
        pk = [(96, 1, 0, VPS, False), (96, 1, 0, VPS, False), (96, 5001, 0, PPS, False), (96, 5002, 0, SPS, False),
              (96, 65535, 0, VPS, False), (96, 0, 0, VPS, False)]
        self.assertEqual(self.feed(Reassembler(), pk)[0], 0)

    def test_an_implausible_nal_is_one_dr(self):
        pk = [(96, 1, 0, VPS, False), (96, 2, 0, bytes([49 << 1, 1, 0xC0 | 41]) + b"\x5a" * 8, True)]
        self.assertEqual(self.feed(Reassembler(), pk), (0, 1))

    def test_an_fu_past_the_cap_is_one_dr_not_one_per_fragment(self):
        g, _ = self.idr_fus(2, 3600)
        with unittest.mock.patch.object(annexb, "FU_MAX_BYTES", 600):
            self.assertEqual(self.feed(Reassembler(), [(96, 1, 0, VPS, False)] + g), (0, 1))

    def test_last_irap_marks_cra_and_idr_not_trail(self):
        aus = AccessUnits()
        got = []
        for nal in (VPS, hevc_nal(21, 40), VPS, hevc_nal(19, 40), hevc_nal(1, 40), VPS):
            for au, idr, _ in aus.push_ts(nal, 0):
                got.append((idr, aus.last_irap))
        self.assertEqual(got, [(False, True), (True, True), (False, False)])
```

(`unittest.mock` is imported by `_path`; add `import unittest.mock` next to `import unittest` if the linter wants it.)

- [ ] **Step 2: Run them and see them fail**

Run: `(cd tests/ezviz && "$PY" -m unittest test_annexb.W38Counters -v)`
Expected: ERROR `AttributeError: 'Reassembler' object has no attribute 'sk'` (and `last_irap`).

- [ ] **Step 3: Implement in `annexb.py`:**
  - In `Reassembler.__init__`: `self.sk = 0`, `self.dr = 0`, `self._seq = {}` (payload type to the last sequence number),
    each commented `W-38 D17`.
  - In `_no`: `self.dr += 1` when `reason in ("fu_cap", "plausible", "short")`.
  - In `push_ts`: call `self._count_seq(pkt)` on the line right after `self._track(pkt, media)`, before the
    parameter-carrier check (R13).
  - `_count_seq` is the spec's step rule; write it as:

```python
    def _count_seq(self, pkt) -> None:
        """W-38 §5.2a sk: per payload type, the step from the last sequence number, mod 2^16. 1 adds 0; 2..1001 add
        step-1 on the video route (or PT 96 while held); 0 or >= 32768 (repeat, step back) add 0 and keep the last;
        1002..32767 (renumbering) add 0 and move it."""
        last = self._seq.get(pkt.pt)
        if last is not None:
            step = (pkt.seq - last) & 0xFFFF
            if step == 0 or step >= 0x8000:
                return
            video = self._is_hevc_route(pkt.pt) or (pkt.pt == DEFAULT_PT and self._promotable(*self._routes()))
            if 2 <= step <= 1001 and video:
                self.sk += step - 1
        self._seq[pkt.pt] = pkt.seq
```

  - `AccessUnits`: keep `self._irap` beside `self._idr`, set in `push_ts` as `self._irap or 16 <= t <= 21` for a VCL
    NAL, and cleared wherever `_idr` is cleared (the overflow reset and `flush_ts`). `flush_ts` sets
    `self.last_irap = self._irap` for the access unit it returns. `__init__` sets `self.last_irap = False`. Update the
    class docstring: `last_irap` (W-38 R12) and `is_idr` side by side.

- [ ] **Step 4: Run them and see them pass**

Run: `(cd tests/ezviz && "$PY" -m unittest test_annexb -v)`
Expected: OK. The old `DropReasonTests` stay as they are: `drop` is untouched.

- [ ] **Step 5: Commit**, then the mutants.

```bash
git add spike/ezviz/ezviz_source/annexb.py tests/ezviz/test_annexb.py
git commit -m "feat(ezviz): reassembler counts missing packets (sk) and whole-NAL drops (dr); AccessUnits marks IRAP (W-38 D17)"
```

| id | edit | killed by |
|---|---|---|
| V-R13 | move `self._count_seq(pkt)` to just after the `param` return | `test_healthy_stream_with_carriers_and_audio_counts_nothing` |
| V-dr-part | `("fu_cap", "plausible", "short")` → add `"fu_part"` | the healthy case, `test_a_lost_middle_fragment_is_one_packet` |
| V-dr-gap | add `"fu_gap"` to the tuple | `test_a_lost_middle_fragment_is_one_packet`, `test_an_fu_past_the_cap_is_one_dr_not_one_per_fragment` |
| V-sk-gap | count `self.sk += 1` in `_no` for `fu_gap` instead of calling `_count_seq` | the three lost-packet tests, the cap test |
| V-jump | `2 <= step <= 1001` → `2 <= step < 0x8000` | `test_sk_ignores_repeats_jumps_and_the_wrap` |

---

### Task 3: The flap ladder (§5.4, D6)

**Runs on:** Claude.

**Files:**
- Modify: `spike/ezviz/ezviz_source/constants.py` (after `LADDER_RESET_IDLE_S`)
- Modify: `spike/ezviz/ezviz_source/policy.py` (two new functions before `decide`; `decide`'s `next_allowed`)
- Create: `tests/ezviz/test_policy_w38.py`
- Modify: `tests/ezviz/test_policy.py` (`test_D3b…` only, Step 5)

**Interfaces:**
- Consumes: `policy._split`, `policy._effect` (unchanged).
- Produces:
  - `policy._wasted(s: dict) -> bool`.
  - `policy._flap_end(sess: list) -> float`: 0.0, or the end of the flap wait. `sess` is `decide`'s tail sessions
    after the last `unlatch`, the synthetic end (D21) included.
  - `decide`'s `next_allowed = max(now, spacing, cap, wait_end, _flap_end(sess))`.

- [ ] **Step 1: Write the failing tests.** Create `tests/ezviz/test_policy_w38.py`:

```python
"""W-38 D6: the flap ladder. Pure functions; replay.py is the spec's committed replay (D16)."""
import _path  # noqa: F401
import importlib.util
import unittest

from ezviz_source import constants as C
from test_policy import P1, P2, P3, R, T0, at

_spec = importlib.util.spec_from_file_location("w38_replay", _path.REPO / "docs" / "w38" / "replay.py")
replay = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(replay)


def short(t, video):
    """A session attempted at t, published at t+9, dropped (session_end) `video` s later."""
    return P3(t, "session_end", 9 + video)


class FlapLadder(unittest.TestCase):
    def test_constants(self):
        self.assertEqual((C.FLAP_SHORT_S, C.FLAP_S), (300, (60, 120, 300, 600)))

    def test_one_short_after_a_long_waits_60(self):
        recs = P3(0, "session_end", 9 + 3600) + short(3700, 44)
        self.assertEqual(at(recs, 3754).next_allowed, T0 + 3753 + 60)

    def test_short_sessions_climb_60_120_300_600_600(self):
        recs, t, waits = [], 0.0, []
        for _ in range(5):
            recs += short(t, 44)
            end = t + 53
            na = at(recs, end).next_allowed - T0
            waits.append(na - end)
            t = na
        self.assertEqual(waits, [60, 120, 300, 600, 600])

    def test_R1_a_long_session_between_does_not_reset_the_count(self):
        recs, t, waits = [], 0.0, []
        for _ in range(4):
            recs += P3(t, "session_end", 9 + 300)                          # 300 s: not short
            t = at(recs, t + 309).next_allowed - T0
            recs += short(t, 1)
            end = t + 10
            t = at(recs, end).next_allowed - T0
            waits.append(t - end)
        self.assertEqual(waits, [60, 120, 300, 600])

    def test_boundary_299_9_is_short_300_is_not(self):                   # the P1 makes it the 2nd wasted login
        self.assertEqual(at(P1(0) + P3(61, "session_end", 9 + 299.9), 400).next_allowed, T0 + 61 + 308.9 + 120)
        self.assertEqual(at(P1(0) + P3(61, "session_end", 9 + 300.0), 400).next_allowed, T0 + 61 + 309.0 + 60)

    def test_window_3600_0_before_the_end_is_out_3599_9_in(self):         # measured from the end, not from now
        self.assertEqual(at(P1(0) + P3(3500, "session_end", 100.0), 3630).next_allowed, T0 + 3600.0 + 60)
        self.assertEqual(at(P1(0) + P3(3500, "session_end", 99.9), 3629.9).next_allowed, T0 + 3599.9 + 120)

    def test_failed_starts_count_but_never_trigger(self):                 # the main ladder alone after them
        recs = short(0, 44) + short(200, 44) + short(600, 44) + P2(1300, "start_timeout")
        self.assertEqual(at(recs, 1310).next_allowed, T0 + 1309 + 300)    # main ladder's 2nd rung; a 4th flap: 600

    def test_stop_neither_counts_nor_waits(self):                         # E13
        recs = P3(0, "stop", 20)
        self.assertEqual(at(recs, 21).next_allowed, T0 + 60)
        self.assertEqual(at(recs + short(60, 31), 100).next_allowed, T0 + 100 + 60)

    def test_a_stop_loop_stays_at_one_a_minute(self):
        recs = []
        for i in range(10):
            recs += P3(i * 60, "stop", 20)
            self.assertEqual(at(recs, i * 60 + 21).next_allowed, T0 + i * 60 + 60)

    def test_unknown_end_keeps_the_fixed_60(self):                        # E17
        self.assertEqual(at(P3(0, "unknown_end", 20), 21).next_allowed, T0 + 80)

    def test_synthetic_ends(self):                                        # Review Focus 5 (D21)
        d = at([R(0, "attempt"), R(2, "login_ok"), R(9, "published")], 100)       # open P3 -> unknown_end at 100
        self.assertEqual((d.synthetic["ev"], d.next_allowed), ("unknown_end", T0 + 160))
        d = at(short(0, 44) + [R(200, "attempt")], 300)                            # open P1 -> net_fail: no flap
        self.assertEqual((d.synthetic["ev"], d.next_allowed), ("net_fail", T0 + 600))   # the main ladder's 2nd rung

    def test_an_unlatch_cuts_the_count(self):
        recs = short(0, 44) + short(200, 44) + short(600, 44) + [R(1300, "unlatch")] + short(1400, 44)
        self.assertEqual(at(recs, 1454).next_allowed, T0 + 1453 + 60)

    def test_auth_fail_after_four_shorts_latches_at_once(self):
        recs = short(0, 44) + short(200, 44) + short(600, 44) + short(1300, 44) + [R(2000, "attempt"), R(2001, "auth_fail")]
        d = at(recs, 2002)
        self.assertEqual((d.allow, d.cls, d.latch_now), (False, "latched", True))


class Bounds(unittest.TestCase):                                          # [R2], [R4], [R5], S13
    def test_patterns_at_ceiling_60(self):
        for pat, most in (((300, 1), 10), ((305, 1, 1), 10), (("N", 300), 12)):
            with self.subTest(pat=pat):
                self.assertLessEqual(replay.by_lengths(pat, 6, 60, None)[2], most)

    def test_the_12_12_like_spell_at_ceiling_60(self):
        for seed in range(1, 6):
            with self.subTest(seed=seed):
                self.assertLessEqual(replay.by_drops(replay.spell(seed), 0.0, 3.5 * 3600, 60, None)[2], 8)
```

- [ ] **Step 2: Run it and see it fail**

Run: `(cd tests/ezviz && "$PY" -m unittest test_policy_w38 -v)`
Expected:
- `Ran 15 tests`, `FAILED (failures=11, errors=1)`.
- `test_constants` ERROR (no `FLAP_SHORT_S`).
- The climb, R1, boundary and window cases FAIL, and so do `Bounds`, for example `17 not less than or equal to 10`
  for `(300, 1)`.
- The stop, unknown-end and unlatch cases already pass: they pin behaviour the main ladder has today, which the flap
  term must keep.

- [ ] **Step 3: Implement**
  - `constants.py`: `FLAP_SHORT_S = 300` and `FLAP_S = (60, 120, 300, 600)`, each commented `# W-38 D6: …`.
  - `policy.py`: add `_wasted` and `_flap_end`, and add `_flap_end(sess)` to `next_allowed`'s `max(...)`. Write them
    as the spec's rule, which `replay.flap_end_rev2` already runs:

```python
def _wasted(s: dict) -> bool:
    """W-38 D6: a login that gave less than FLAP_SHORT_S of video before a camera-side end (T-END rung): a short live
    session or a failed start. stop, unknown_end and auth_fail never are."""
    return (s["end"] is not None and _effect(s) == "rung"
            and (s["published"] is None or s["end"]["t"] - s["published"] < C.FLAP_SHORT_S))


def _flap_end(sess: list) -> float:
    """W-38 D6: only after a short live session, FLAP_S[u-1] from its end (repeating the last), u = the wasted logins
    whose attempt lies in the WINDOW_S up to that end, the session itself included. A long session does not reset u."""
    if not sess or sess[-1]["published"] is None or not _wasted(sess[-1]):
        return 0.0
    e = sess[-1]["end"]["t"]
    u = sum(1 for s in sess if _wasted(s) and e - C.WINDOW_S < s["a"] <= e)
    return e + C.FLAP_S[min(u, len(C.FLAP_S)) - 1]
```

  Add one line to the module docstring: "W-38 D6: the flap ladder waits after a short live session (`_flap_end`)."

- [ ] **Step 4: Run them, the n11 check, and see exactly one old test move**

Run: `(cd tests/ezviz && "$PY" -m unittest test_policy_w38 -v && "$PY" -m unittest test_policy test_policy_w34 2>&1 | tail -6)`

Expected:
- `test_policy_w38`: OK.
- The old suites: `Ran 47 tests`, `FAILED (failures=1)`, the one being
  `test_D3b_a_published_session_resets_the_ladder_to_60` with `AssertionError: 1800001880.0 != 1800001340.0`.
- Paste those lines into the task's report (n11).
- Any other failure stops the task.

- [ ] **Step 5: Move `test_D3b…` (its only edit).** Rename it
  `test_D3b_resets_the_main_ladder_and_the_flap_count_still_sees_the_three_failed_logins`. Keep its records. Assert
  `T0 + 1880`, with the comment `# D3b: main ladder back to 60; W-38 D6: the 4th wasted login in the hour waits 600 s`.

Run: `(cd tests/ezviz && "$PY" -m unittest test_policy test_policy_w34 test_policy_w38)`
Expected: OK.

- [ ] **Step 6: Commit**, then the mutants.

```bash
git add spike/ezviz/ezviz_source/constants.py spike/ezviz/ezviz_source/policy.py tests/ezviz/test_policy_w38.py tests/ezviz/test_policy.py
git commit -m "feat(ezviz): the flap ladder waits 60/120/300/600 s after a short live session (W-38 D6)"
```

| id | edit | killed by |
|---|---|---|
| FL-600 | `FLAP_SHORT_S = 300` → `600` | `test_constants`, `test_boundary_299_9_is_short_300_is_not`, `test_R1_…` |
| FL-reset | in `_flap_end`, count only sessions after the last non-wasted published one (rev 1) | `test_R1_a_long_session_between_does_not_reset_the_count`, `test_patterns_at_ceiling_60` |
| FL-nofail | `_wasted` requires `s["published"] is not None` | `test_boundary_…`, `test_window_…`, `test_the_12_12_like_spell_at_ceiling_60`, the moved `test_D3b_…` |
| FL-failtrig | drop `sess[-1]["published"] is None or` from the guard | `test_E6_published_resets_the_ladder` (3069), `test_failed_starts_count_but_never_trigger` |
| FL-u | `FLAP_S[min(u, len(C.FLAP_S)) - 1]` → `FLAP_S[min(u, len(C.FLAP_S) - 1)]` | `test_one_short_after_a_long_waits_60`, `test_short_sessions_climb_…` and five more |
| FL-stop | `_effect(s) == "rung"` → `_effect(s) in ("rung", "none")` | `test_stop_neither_counts_nor_waits`, `test_a_stop_loop_stays_at_one_a_minute`, E13 and six ceiling tests |
| FL-now | `_flap_end(sess, now)`, window `now - C.WINDOW_S < s["a"] <= now` | `test_window_3600_0_before_the_end_is_out_3599_9_in` |
| FL-every | call `_flap_end(every)` instead of `_flap_end(sess)` | `test_an_unlatch_cuts_the_count` |

---

### Task 4: `at` (§5.1, D3)

**Runs on:** Claude.

**Files:**
- Modify: `spike/ezviz/ezviz_source/camera.py` (`STEP_NAMES`, `where()`, after `cause()`)
- Modify: `spike/ezviz/ezviz_source/main.py` (`Helper.__init__`, `run()`'s `except Exception` branch, `_at()`,
  `end()`)
- Modify: `tests/ezviz/fakecam.py` (`--reset-step NAME`)
- Modify: `tests/ezviz/test_camera_w38.py`
- Create: `tests/ezviz/test_helper_w38.py`

**Interfaces:**
- Produces:
  - `camera.STEP_NAMES: tuple` (the ten names, in plan order).
  - `camera.where(exc: BaseException) -> str`: a closed-set word; never raises.
  - `main.Helper.at: tuple | None`, as `(ev, word)`, set beside `why`.
  - `main.Helper._at(ev) -> str | None`: the word only on the end it was set for, like `_why`.
  - fakecam `--reset-step NAME`: on the Nth control-family connection after a login, where `STEP_NAMES[N-1] == NAME`,
    reset the connection (`SO_LINGER` 0, close) after reading its first frame, without answering. A logout is not
    counted.

- [ ] **Step 1: Write the failing tests.** Append to `tests/ezviz/test_camera_w38.py`:

```python
import random
import string

PRE = "HCNetSDK command-port "
AT_SET = ({f"{n}.{k}" for n in camera.STEP_NAMES for k in ("send", "read")}
          | {"media.first", "media.drain", "media.read", "login", "other"})


def lib(msg, under=None):
    e = PyEzvizError(PRE + msg)
    e.__cause__ = under if under is not None else ConnectionResetError()
    return e


class Where(unittest.TestCase):                                           # §5.1, D3
    def test_each_row(self):
        cases = {
            "step 10 'keyframe' frame 1 command 0x90100 response 1 failed: x": "keyframe.read",
            "step 1 'control-0' frame 1 command 0x111020 response 1 failed: x": "control-0.read",
            "step 8 'play-login' frame 1 command 0x30003 send failed: x": "play-login.send",
            "step 9 'media' first media read failed: x": "media.first",
            "step 9 'media' media drain failed: x": "media.drain",
            "media packet read failed: x": "media.read",
        }
        for msg, want in cases.items():
            with self.subTest(want=want):
                self.assertEqual(camera.where(lib(msg)), want)

    def test_unknown_or_address_like_step_names_are_other(self):
        for name in ("nope", "192.0.2.11:8000", "media.read"):
            self.assertEqual(camera.where(lib(f"step 3 '{name}' frame 1 command 0x1 send failed: x")), "other")

    def test_random_tails_stay_in_the_closed_set(self):
        rnd = random.Random(38)
        for _ in range(500):
            tail = "".join(rnd.choice(string.printable) for _ in range(rnd.randint(0, 60)))
            head = rnd.choice(["step 10 'keyframe' ", "step 2 '", "media packet read", "", "step 9 'media' first "])
            self.assertIn(camera.where(lib(head + tail)), AT_SET, head + tail)

    def test_the_walk_finds_a_library_link_beneath(self):
        top = RuntimeError("wrapper")
        top.__cause__ = lib("step 9 'media' media drain failed: x")
        self.assertEqual(camera.where(top), "media.drain")

    def test_never_raises(self):
        class Bad(PyEzvizError):
            def __str__(self):
                raise RuntimeError("no")
        self.assertEqual(camera.where(Bad()), "other")
```

Create `tests/ezviz/test_helper_w38.py`:

```python
"""W-38: at (§5.1), net (§5.2) and vid (§5.2a) on the helper's end records."""
import _path  # noqa: F401
import unittest

import fixtures
from fixtures import Helper, HelperCase


def ends(h):
    return [r for r in fixtures.plain(h.new()) if r["ev"] not in ("latch",)]


class EndsCase(HelperCase):
    """The shared runner, with no tests of its own: AtEnds, NetEnds and VidEnds subclass it, not each other, so no
    helper run happens twice (plan review n2). `sub` gives a run its own tree, for subtests."""

    def end_of(self, fake_args, published=True, sub=None, **kw):
        h = Helper(self.tmp / sub if sub else self.tmp, "cam1", fake_args, **kw)
        if published:
            h.wait_ev("published", 30)
        h.wait_exit(45)
        return h, ends(h)[-1]


class AtEnds(EndsCase):

    def test_close_is_fin_at_media_read(self):
        h, end = self.end_of(["--close-after-s", "8"])
        self.assertEqual((end["ev"], end.get("why"), end.get("at")), ("session_end", "fin", "media.read"), h.new())

    def test_reset_is_rst_at_media_read(self):
        h, end = self.end_of(["--rst-after-s", "8"])
        self.assertEqual((end["ev"], end.get("why"), end.get("at")), ("session_end", "rst", "media.read"), h.new())

    def test_stall_is_tmo_at_media_read(self):
        h, end = self.end_of(["--stall-after-s", "8"])
        self.assertEqual((end["ev"], end.get("why"), end.get("at")), ("session_end", "tmo", "media.read"), h.new())

    def test_reset_steps(self):                                           # cam2's question: keyframe or media
        for step in ("keyframe", "control-3"):
            with self.subTest(step=step):
                h, end = self.end_of(["--reset-step", step], published=False, sub=step)
                self.assertEqual((end["ev"], end.get("why"), end.get("at")), ("session_end", "rst", f"{step}.read"),
                                 h.new())

    def test_a_p1_net_fail_is_at_login(self):                             # n12: the login row
        h, end = self.end_of(None, published=False)
        self.assertEqual((end["ev"], end.get("at")), ("net_fail", "login"), h.new())

    def test_a_raising_where_still_writes_the_end_with_other(self):
        h, end = self.end_of(["--close-after-s", "8"], hooks="raise_where")
        self.assertEqual((end["ev"], end.get("at")), ("session_end", "other"), h.new())
        self.assertNotIn("Traceback", h.stderr)

    def test_a_sigterm_after_a_classified_end_writes_no_at(self):          # Review Focus 2
        h = Helper(self.tmp, "cam1", ["--close-after-s", "8"], hooks="pause_close")
        h.wait_ev("published", 30)                       # P3: a SIGTERM in finish() makes it stop (E13), not start_timeout
        h.wait_stderr("exception", 40)                   # run() classified session_end; _close() pauses 1 s (as test_helper_s14)
        h.term()
        h.wait_exit(10)
        end = ends(h)[-1]
        self.assertEqual(end["ev"], "stop", h.new())
        self.assertNotIn("at", end)
```

- [ ] **Step 2: Run them and see them fail**

Run: `(cd tests/ezviz && "$PY" -m unittest test_camera_w38.Where -v)`, then under the lock
`(cd tests/ezviz && "$PY" -m unittest test_helper_w38.AtEnds -v)`.

Expected:
- `Where`: ERROR, `module 'ezviz_source.camera' has no attribute 'where'`.
- `AtEnds`:
  - FAIL with `None != 'media.read'` and the like;
  - `--reset-step` makes the fake exit at once, so the test fails to start the camera;
  - the sigterm case may pass already.

- [ ] **Step 3: Implement**
  - `camera.py`:
    - `STEP_NAMES = ("control-0", "control-1", "control-2", "control-3", "control-4", "control-5", "control-111050",
      "play-login", "media", "keyframe")`, with a comment citing `session.py` 440-503.
    - `where()` walks `_shown(exc)` top first. For each `PyEzvizError` link it reads `str(e)` and returns the first
      word it can make. Otherwise it returns `other`. The whole body is in `try/except Exception: return "other"`.
      The parse is two anchored patterns:

```python
_AT_STEP = re.compile(r"HCNetSDK command-port step \d+ '([^']*)'(?: frame \d+)?(?: command 0x[0-9a-f]+)? "
                      r"(send failed|response \d+ failed|first media read failed|media drain failed):")
_AT_READ = "HCNetSDK command-port media packet read failed:"
# send failed -> <name>.send; response N failed -> <name>.read; first media read failed -> media.first (name media);
# media drain failed -> media.drain (name media); a name outside STEP_NAMES -> no word from this link.
```

  - `main.py`:
    - `self.at = None` in `__init__`, commented `W-38 D3: (ev, word) beside why`.
    - In `run()`'s `if cls in ("net_fail", "session_end", "protocol_fail"):` block, after the `why` try, add a second
      guarded try:

      ```python
      try:
          signals.hook("raise_where")
          self.at = (cls, "login" if cls == "net_fail" else camera.where(e))
      except Exception:
          self.at = (cls, "other")
      ```

      `classify` gives `net_fail` only before login, so `login` is P1 only.
    - `_at(ev)` mirrors `_why(ev)`.
    - In `end()`, after the `why` lines: `if self._at(ev) is not None: r["at"] = self._at(ev)`, commented `W-38 D3`.
  - `signals.py`: add `raise_where` to the test hooks, beside `raise_cause` (W-37 D11's pattern).
  - `fakecam.py`:
    - `PLAN_STEPS` as `camera.STEP_NAMES` (a copy; fakecam is self-contained).
    - `--reset-step` with `choices=PLAN_STEPS`.
    - `Server(..., reset_step=None)`, and `self._steps = {}` keyed by session id.
    - In `_control`, on a connection's first frame for a known session that is not a logout, count it. When the
      count's step name is `reset_step`, set `SO_LINGER (1, 0)` and `return` (`_conn` closes the socket: an RST).

- [ ] **Step 4: Run them and see them pass**

Run: `(cd tests/ezviz && "$PY" -m unittest test_camera_w38 -v)`, then under the lock
`(cd tests/ezviz && "$PY" -m unittest test_helper_w38.AtEnds test_helper_w37 test_fakecam -v)`.
Expected: OK.

- [ ] **Step 5: Commit**, then the mutants.

```bash
git add spike/ezviz/ezviz_source/camera.py spike/ezviz/ezviz_source/main.py spike/ezviz/ezviz_source/signals.py \
  tests/ezviz/fakecam.py tests/ezviz/test_camera_w38.py tests/ezviz/test_helper_w38.py
git commit -m "feat(ezviz): end records name the library step that failed (at) (W-38 D3)"
```

| id | edit | killed by |
|---|---|---|
| AT-raw | return the captured name text without the `STEP_NAMES` check | `test_unknown_or_address_like_step_names_are_other` |
| AT-first | map `first media read failed` to `media.read` | `test_each_row` |
| AT-catch | remove `where()`'s own `try/except` | `test_never_raises` |
| AT-stop | `end()` writes `self.at[1]` whatever the event | `test_a_sigterm_after_a_classified_end_writes_no_at` |
| AT-login | `"login" if cls == "net_fail"` → `"login" if self.phase in ("P1", "P2")` | `test_reset_steps` |

---

### Task 5: `net` (§5.2, D4)

**Runs on:** Claude.

**Files:**
- Modify: `spike/ezviz/ezviz_source/camera.py` (`tcp_counters()`; `CameraSession.__init__`, `_factory`,
  `__exit__`, new `media_socket()`, `reached_media()`)
- Modify: `spike/ezviz/ezviz_source/main.py` (`_net()`; `end()`)
- Modify: `tests/ezviz/test_camera_w38.py`, `tests/ezviz/test_helper_w38.py`

**Interfaces:**
- Produces:
  - `camera.TCP_FIELDS = (("ts", 0, "B"), ("lr", 52, "I"), ("rtt", 68, "I"), ("rtx", 100, "I"), ("si", 140, "I"),
    ("ooo", 224, "I"))`.
  - `camera.tcp_counters(sock) -> dict | None`: `None` when `fileno()` is -1, `getsockopt` raises, or the buffer is
    under 228 bytes. `rtt` is `tcpi_rtt // 1000` (µs to ms). Every value is clamped to 0..2^32-1. It never raises.
  - `CameraSession`:
    - `self._calls: dict[int, socket]` (factory call number, from 1, counted on every call; successful sockets only);
    - `media_socket()` gives call 12's socket if there is one, else call 10's, else `None`;
    - `reached_media() -> bool` says whether call 10's socket exists;
    - `self.net = None`, set once in `__exit__` before `self._stream.close()`.
  - `main.Helper._net() -> dict | None`: `self.sess.net` when it is a dict; never raises.

- [ ] **Step 1: Write the failing tests.** Append to `tests/ezviz/test_camera_w38.py`:

```python
import re
import shutil
import socket
import struct
import subprocess
from unittest import mock


class FakeSock:
    def __init__(self, buf=None, fd=3, exc=None):
        self.buf, self.fd, self.exc = buf, fd, exc

    def fileno(self):
        return self.fd

    def getsockopt(self, *a):
        if self.exc:
            raise self.exc
        return self.buf


class TcpCounters(unittest.TestCase):                                     # §5.2, D4
    def test_offsets(self):
        b = bytearray(256)
        b[0] = 8
        for off, v in ((52, 9500), (68, 31000), (100, 4), (140, 2200), (224, 33), (228, 77), (48, 66)):
            struct.pack_into("<I", b, off, v)
        self.assertEqual(camera.tcp_counters(FakeSock(bytes(b))),
                         {"ts": 8, "lr": 9500, "rtt": 31, "rtx": 4, "si": 2200, "ooo": 33})

    def test_closed_socket_gives_none(self):                              # Review Focus 3
        self.assertIsNone(camera.tcp_counters(FakeSock(bytes(256), fd=-1)))
        self.assertIsNone(camera.tcp_counters(FakeSock(exc=OSError(9, "bad fd"))))
        self.assertIsNone(camera.tcp_counters(FakeSock(bytes(200))))

    def pair(self):
        ls = socket.socket(); ls.bind(("127.0.0.1", 0)); ls.listen(1)
        c = socket.create_connection(ls.getsockname()); a, _ = ls.accept(); ls.close()
        self.addCleanup(c.close); self.addCleanup(a.close)
        return c, a

    def test_live_socket_matches_ss(self):
        c, a = self.pair()
        a.sendall(b"x" * 1_000_000)
        got = 0
        while got < 1_000_000:
            got += len(c.recv(65536))
        net = camera.tcp_counters(c)
        self.assertEqual((net["ts"], sorted(net)), (1, ["lr", "ooo", "rtt", "rtx", "si", "ts"]))
        self.assertLess(net["lr"], 1000)
        if shutil.which("ss") is None:
            self.skipTest("no ss")                                       # CI has iproute2: a skip fails there
        out = subprocess.run(["ss", "-tinH", "sport", "=", f":{c.getsockname()[1]}"], capture_output=True, text=True).stdout
        self.assertEqual(net["si"], int(re.search(r"segs_in:(\d+)", out).group(1)))
        self.assertLess(abs(net["rtt"] - float(re.search(r"\brtt:([\d.]+)", out).group(1))), 1.0)

    def test_fin_is_8_and_rst_is_7(self):
        c, a = self.pair()
        a.close()
        time.sleep(0.2)
        self.assertEqual(camera.tcp_counters(c)["ts"], 8)
        c2, a2 = self.pair()
        a2.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0)); a2.close()
        time.sleep(0.2)
        try:
            c2.recv(1)
        except ConnectionResetError:
            pass
        self.assertEqual(camera.tcp_counters(c2)["ts"], 7)


class SessionNet(unittest.TestCase):
    def session(self):
        s = camera.CameraSession.__new__(camera.CameraSession)           # no library objects: the bookkeeping only
        s._calls, s.net, s._stream = {}, None, mock.Mock()
        return s

    def test_media_socket_is_call_12_else_10(self):
        s = self.session()
        s._calls = {1: "login", 10: "media", 11: "keyframe"}
        self.assertEqual((s.media_socket(), s.reached_media()), ("media", True))
        s._calls[12] = "lazy"
        self.assertEqual(s.media_socket(), "lazy")
        s._calls = {1: "login", 9: "play"}
        self.assertEqual((s.media_socket(), s.reached_media()), (None, False))

    def test_second_exit_keeps_the_first_sample(self):                    # Review Focus 3
        s = self.session()
        s._calls = {10: "media"}
        with mock.patch.object(camera, "tcp_counters", side_effect=[{"ts": 1}, {"ts": 7}]):
            s.__exit__(None, None, None)
            s.__exit__(None, None, None)
        self.assertEqual(s.net, {"ts": 1})
```

(Add `import time` to the imports.) Append to `tests/ezviz/test_helper_w38.py`:

```python
NET_KEYS = ["lr", "ooo", "rtt", "rtx", "si", "ts"]


class NetEnds(EndsCase):
    def test_stall_has_a_silent_established_socket(self):
        h, end = self.end_of(["--stall-after-s", "8"])         # after the publish (5 s after the first IDR)
        self.assertEqual((sorted(end["net"]), end["net"]["ts"]), (NET_KEYS, 1), h.new())
        self.assertGreaterEqual(end["net"]["lr"], 9000)
        self.assertTrue(all(type(v) is int for v in end["net"].values()))

    def test_close_has_close_wait(self):
        h, end = self.end_of(["--close-after-s", "8"])
        self.assertEqual(end["net"]["ts"], 8, h.new())

    def test_p2_end_before_media_has_no_net(self):
        h, end = self.end_of(["--reset-step", "control-3"], published=False)
        self.assertNotIn("net", end)

    def test_p3_stop_has_net(self):
        h = Helper(self.tmp, "cam1", [])
        h.wait_ev("published", 30)
        h.term()
        h.wait_exit(10)
        end = ends(h)[-1]
        self.assertEqual((end["ev"], sorted(end.get("net", {}))), ("stop", NET_KEYS), h.new())
```

- [ ] **Step 2: Run them and see them fail**

Run: `(cd tests/ezviz && "$PY" -m unittest test_camera_w38.TcpCounters test_camera_w38.SessionNet -v)`, then
under the lock `(cd tests/ezviz && "$PY" -m unittest test_helper_w38.NetEnds -v)`.

Expected: ERROR `no attribute 'tcp_counters'` / `'media_socket'`, and `KeyError: 'net'`.

- [ ] **Step 3: Implement**
  - `camera.py`:
    - `tcp_counters` reads `sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, 256)` and unpacks `TCP_FIELDS`
      little-endian. It does all of this inside `try/except Exception: return None`.
    - `_factory` numbers every call (`self._n += 1` first, so a failed connect still takes its number, as W-34's
      timeline does) and stores the returned socket in `self._calls[n]`.
    - `__init__` sets `self._n = 0`, `self._calls = {}`, `self.net = None`.
    - In `__exit__`, inside its `try` and before `self._stream.close()`:
      `if self.net is None and self.media_socket() is not None: self.net = tcp_counters(self.media_socket())`.
    - The code never calls `getsockname`/`getpeername` on that socket.
  - `main.py`: `_net()` returns `self.sess.net if self.sess is not None and isinstance(self.sess.net, dict) else
    None` inside `try/except Exception: return None`. `end()` computes `net = self._net()` beside `st`/`aud`, and
    writes `if net is not None: r["net"] = net` (W-38 D4).

- [ ] **Step 4: Run them and see them pass**

Run: `(cd tests/ezviz && "$PY" -m unittest test_camera_w38 test_camera -v)`, then under the lock
`(cd tests/ezviz && "$PY" -m unittest test_helper_w38 test_helper_w37 test_helper_w34 -v)`.
Expected: OK, 0 skipped.

- [ ] **Step 5: Commit**, then the mutants.

```bash
git add spike/ezviz/ezviz_source/camera.py spike/ezviz/ezviz_source/main.py tests/ezviz/test_camera_w38.py tests/ezviz/test_helper_w38.py
git commit -m "feat(ezviz): end records carry the media socket's TCP counters (net) (W-38 D4)"
```

| id | edit | killed by |
|---|---|---|
| N-ooo | `("ooo", 224, "I")` → `228` | `test_offsets` |
| N-lr | `("lr", 52, "I")` → `48` | `test_offsets` |
| N-after | sample after `self._stream.close()` | `test_stall_has_a_silent_established_socket` (no `net`) |
| N-call11 | `media_socket()` returns call 11 | `test_media_socket_is_call_12_else_10`, `test_p3_stop_has_net` |

---

### Task 6: `vid` (§5.2a, D17)

**Runs on:** Claude.

**Files:**
- Create: `spike/ezviz/ezviz_source/vid.py`
- Modify: `spike/ezviz/ezviz_source/main.py` (`Helper.__init__`, `run()`'s packet loop, `_vid()`, `end()`)
- Modify: `tests/ezviz/fakecam.py` (`--gop-s S`, `--cra`, `--skip-pkt WHERE:N`; stats `aus_sent`, `pkts_skipped`)
- Modify: `tests/ezviz/test_helper_w38.py`

**Interfaces:**
- Consumes: `Reassembler.sk`, `.dr`, `AccessUnits.last_irap` (Task 2); `CameraSession.reached_media()` (Task 5).
- Produces:
  - `vid.KEYS = ("au", "idr", "kg", "sk", "dr")`.
  - `vid.Counters()` with:
    - `wrote(idr: bool, irap: bool, t: float) -> None`: one `write_au` call at monotonic `t`;
    - `record(reasm, t: float) -> dict`: the five clamped ints, `kg` including the open gap from the last IRAP write
      to `t`, 0 before the first. `reasm` may be `None`, which gives `sk`/`dr` 0.
  - `main.Helper.vid` and `main.Helper.reasm` (this session's reassembler).
  - `main.Helper._vid() -> dict | None`: `None` unless `self.sess.reached_media()`; never raises.
  - fakecam:
    - `--gop-s S` (non-`--real-shape` path only): the clip is replaced by synthetic access units. The first is
      `[VPS, SPS, PPS, IDR(19, 7000)]`, then `round(S × fps) − 1` of `[TRAIL(1, 600)]`, repeating. At
      `MAX_RTP_PAYLOAD` 1400 the keyframe is 6 packets, so the three fragment positions below are distinct.
    - `--cra`: every GOP after the first starts with `CRA(21, 7000)` instead of an IDR.
    - `--skip-pkt WHERE:N`, WHERE in `first-cont`, `mid`, `last`, `single`:
      - It counts the NALs of that kind from 1 and leaves out one packet of the Nth, 2Nth, … NAL, keeping that
        packet's sequence number used. So the first is never skipped, and a session still publishes.
      - The kind: `first-cont`, `mid` and `last` count NALs sent in more than one packet, and skip index 1,
        `len // 2` and `len - 1`. `single` counts VCL NALs (type < 32) sent in one packet; the parameter sets are
        left alone.
      - Each skip adds 1 to `pkts_skipped`.
    - Stats `aus_sent` (with `--gop-s`) and `pkts_skipped` (with `--skip-pkt`) exist only with their option, so the
      exact-key test in `test_fakecam.py` keeps passing.

- [ ] **Step 1: Write the failing tests.** Append to `tests/ezviz/test_helper_w38.py`:

```python
from unittest import mock

from ezviz_source import annexb, camera, main
from fixtures import hevc_nal, rtp_body
from test_helper_w37 import URL, Clock

VID_KEYS = ["au", "dr", "idr", "kg", "sk"]


class VidEnds(EndsCase):
    def vid_of(self, args, sub=None):
        h, end = self.end_of(args, sub=sub)
        self.assertEqual(sorted(end.get("vid", {})), VID_KEYS, h.new())
        self.assertTrue(all(type(v) is int for v in end["vid"].values()))
        return h, end["vid"]

    def test_healthy_2_s_gop(self):
        h, v = self.vid_of(["--gop-s", "2", "--close-after-s", "30"])
        sent = h.stats()["aus_sent"]
        self.assertIn(v["au"], range(sent - 2, sent + 1))      # AccessUnits returns an AU one picture late; one in flight
        self.assertLessEqual(abs(v["idr"] - 15), 1)
        self.assertLessEqual(abs(v["kg"] - 2000), 300)
        self.assertEqual((v["sk"], v["dr"]), (0, 0))

    def test_a_25_s_gop(self):                    # spec §7 says a 60 s session; 27 s already holds one whole 25 s gap
        h, v = self.vid_of(["--gop-s", "25", "--close-after-s", "27"])
        self.assertGreaterEqual(v["kg"], 24000)

    def test_cra_keyframes_count_for_kg_not_idr(self):
        h, v = self.vid_of(["--gop-s", "2", "--cra", "--close-after-s", "12"])
        self.assertEqual(v["idr"], 1)
        self.assertLessEqual(abs(v["kg"] - 2000), 300)

    def test_skipped_packets(self):
        # The keyframe is 7000 bytes: 6 packets, so first-cont, mid and last are indexes 1, 3 and 5. 14 s at a 2 s GOP
        # sends 7 keyframes; :2 skips in the 2nd, 4th and 6th (the 1st never: the session still publishes). Every
        # TRAIL is one packet, so single:3 skips about a hundred.
        for where, every in (("first-cont", 2), ("mid", 2), ("last", 2), ("single", 3)):
            with self.subTest(where=where):
                h, v = self.vid_of(["--gop-s", "2", "--skip-pkt", f"{where}:{every}", "--close-after-s", "14"], sub=where)
                n = h.stats()["pkts_skipped"]
                self.assertGreaterEqual(n, 3)
                self.assertIn(v["sk"], (n - 1, n))                   # the last skip can be after the helper's last read
                self.assertEqual(v["dr"], 0)

    def test_p2_end_before_media_and_p1_end_have_no_vid(self):
        h, end = self.end_of(["--reset-step", "control-3"], published=False)
        self.assertNotIn("vid", end)
        h, end = self.end_of(None, published=False)
        self.assertNotIn("vid", end)

    def test_p3_stop_has_net_and_vid(self):                              # Review Focus 2
        h = Helper(self.tmp, "cam1", [])
        h.wait_ev("published", 30)
        h.term()
        h.wait_exit(10)
        end = ends(h)[-1]
        self.assertEqual((end["ev"], sorted(end.get("vid", {}))), ("stop", VID_KEYS), h.new())


class OpenGap(unittest.TestCase):
    """kg counts the open gap at the end: IDR every 2 s to 10 s, then TRAIL only to 35 s, on a fake clock."""

    def test_open_gap(self):
        clock = Clock()
        steps, seq = [], 1
        for t in range(0, 36):
            nals = [hevc_nal(32, 24), hevc_nal(19, 300)] if t <= 10 and t % 2 == 0 else [hevc_nal(1, 300)]
            for n in nals:
                steps.append((float(t), rtp_body(96, seq, t * 90000, n, marker=True)))
                seq += 1

        class Sess:
            def __init__(self, *a, **k): pass
            def __enter__(self): return self
            def __exit__(self, *e): pass
            def keepalive_failed(self): return False
            def reached_media(self): return True
            def packets(self):
                for t, body in steps:
                    clock.t = t
                    yield body

        class Out:
            first_idr_at, last_write = 0.0, 0.0
            def write_au(self, *a): self.last_write = clock.t
            def published_due(self): return False

        h = main.Helper("cam1", URL)
        h.phase, h.out = "P3", Out()
        with mock.patch.object(camera, "CameraSession", Sess), mock.patch.object(camera, "build_plan", return_value=object()), \
                mock.patch.object(main, "time", clock):
            h.run()
            v = h._vid()
        self.assertEqual(v["kg"], 24000)          # the IDR of 10 s is written at 11 s (one picture late); end at 35 s

    def test_a_raising_record_gives_none(self):
        h = main.Helper("cam1", URL)
        h.sess = mock.Mock(reached_media=lambda: True)
        with mock.patch.object(h.vid, "record", side_effect=RuntimeError("x")):
            self.assertIsNone(h._vid())
```

- [ ] **Step 2: Run them and see them fail**

Run under the lock: `(cd tests/ezviz && "$PY" -m unittest test_helper_w38.VidEnds test_helper_w38.OpenGap -v)`
Expected:
- fakecam exits on the unknown `--gop-s`, so `VidEnds` ERRORs at start;
- `OpenGap` ERRORs with `no attribute '_vid'`.

- [ ] **Step 3: Implement**
  - `vid.py`: stdlib only, a module docstring citing spec §5.2a. `Counters` keeps `au`, `idr`, `_kg` (s) and
    `_last` (the last IRAP write time or `None`). `wrote` adds to `au`, adds to `idr` when `idr` is true, and on
    `irap` takes `_kg = max(_kg, t - _last)` when `_last` is set, then `_last = t`. `record` gives
    `kg = round(1000 × max(_kg, t - _last if _last is not None else 0))`. Every value goes through
    `max(0, min(int(x), 2**32 - 1))`.
  - `main.py`:
    - `self.vid = vid.Counters()` and `self.reasm = None` in `__init__`, both `W-38 D17`.
    - In `run()`, keep `self.reasm = reasm` beside `reasm, aus, ...`.
    - After `self.out.write_au(au, idr, au_ts)`, set `last_au = time.monotonic()` and then call
      `self.vid.wrote(idr, aus.last_irap, last_au)`.
    - `_vid()`: `try: return self.vid.record(self.reasm, time.monotonic()) if self.sess is not None and
      self.sess.reached_media() else None` / `except Exception: return None`.
    - `end()` computes `vid = self._vid()` beside `net`, and writes `if vid is not None: r["vid"] = vid`.
  - `fakecam.py`:
    - The three options, and the `Server` arguments `gop_s=None, cra=False, skip_pkt=None`.
    - A self-contained `_nal(t, size)` shaped like `fixtures.hevc_nal`.
    - With `gop_s`, `self.aus` is the first GOP and `self.aus_later` the repeating one (CRA with `--cra`). The
      non-real-shape loop takes `au = self.aus[k] if k < len(self.aus) else self.aus_later[(k - len(self.aus)) %
      len(self.aus_later)]`.
    - `--gop-s` with `--real-shape` is a usage error.
    - With `skip_pkt`, the payload list is built per NAL. The skipped payload's sequence number is still consumed
      (`seq` advances by the NAL's full packet count), and `pkts_skipped` is incremented under the lock.

- [ ] **Step 4: Run them and see them pass**

Run under the lock: `(cd tests/ezviz && "$PY" -m unittest test_helper_w38 test_fakecam test_helper_w37 test_helper_w27 -v)`
Expected: OK.

- [ ] **Step 5: Commit**, then the mutants.

```bash
git add spike/ezviz/ezviz_source/vid.py spike/ezviz/ezviz_source/main.py tests/ezviz/fakecam.py tests/ezviz/test_helper_w38.py
git commit -m "feat(ezviz): end records carry what the helper wrote (vid: au, idr, kg, sk, dr) (W-38 D17)"
```

| id | edit | killed by |
|---|---|---|
| V-open | `record` uses `_kg` only (no open gap) | `test_open_gap` |
| V-idr-kg | `wrote(idr, idr, t)` in `main.run()` (kg over IDR only) | `test_cra_keyframes_count_for_kg_not_idr` |
| V-idr-all | `idr += 1` on every call | `test_healthy_2_s_gop` |
| V-p1 | `_vid()` without the `reached_media()` check | `test_p2_end_before_media_and_p1_end_have_no_vid` |

The `dr`/`sk` mutants are Task 2's; `test_skipped_packets` also kills V-dr-gap and V-sk-gap here. Re-run those two
once and record them.

---

### Task 7: The S1 privacy matrix (S12)

**Runs on:** Claude.

**Files:**
- Modify: `tests/ezviz/test_helper_s1.py` (`test_no_marker_leaks_anywhere`)

- [ ] **Step 1: Extend the test.** In `test_no_marker_leaks_anywhere`:
  - Add one run before the loop. Its key `("session_end", "rst")` is new, and every key in `runs` is
    `(ev, why)`, so none collide:

```python
        h = Helper(self.tmp / "kreset", "cam1", ["--reset-step", "keyframe"])
        h.wait_exit(45)
        runs[("session_end", "rst")] = (h, [])
```

  - In the loop, after the existing marker checks:

```python
            port = str(h.cam_port)

            def strings(x):
                if isinstance(x, dict):
                    return [s for v in x.values() for s in strings(v)]
                return [x] if isinstance(x, str) else []
            for rec in h.ledger():                                       # W-38 S12: at, net, vid carry no address
                self.assertFalse([s for s in strings(rec) if LOOPBACK in s or port in s], f"{want}: host/port in {rec}")
                for key, keys in (("net", ["lr", "ooo", "rtt", "rtx", "si", "ts"]), ("vid", ["au", "dr", "idr", "kg", "sk"])):
                    if key in rec:
                        self.assertEqual(sorted(rec[key]), keys, f"{want}: {key}")
                        self.assertTrue(all(type(v) is int for v in rec[key].values()), f"{want}: {key}")
            if want in (("session_end", "fin"), ("session_end", "tmo"), ("session_end", "rst")):
                self.assertIn("at", ends[-1], f"{want}: no at")          # the matrix really drives the new fields
            if want in (("session_end", "fin"), ("session_end", "tmo"), ("stop", None)):
                self.assertIn("net", ends[-1], f"{want}: no net")
                self.assertIn("vid", ends[-1], f"{want}: no vid")
```

  Integers cannot carry an address, so strings are checked for the host and the port, and `net`/`vid` for their
  exact int schema.

- [ ] **Step 2: Run it and see it pass, then see it bite.** Tasks 4-6 already made the fields, so this step adds
  coverage, not code.

Run under the lock: `(cd tests/ezviz && "$PY" -m unittest test_helper_s1.HelperS1.test_no_marker_leaks_anywhere -v)`
Expected: OK.

Mutants (restore each with `git checkout -- spike/ezviz/ezviz_source/main.py`):

| id | edit in `main.py` | expected |
|---|---|---|
| S1-str | in `end()`, write `r["at"] = f"{self._at(ev)}@{self.cam.host}"` | FAIL on the first run with an `at` (`127.0.0.1 in ledger`) |
| S1-key | `_net()` returns `dict(self.sess.net, pe=1)` | FAIL `('session_end', 'fin'): net` |

- [ ] **Step 3: Commit**

```bash
git add tests/ezviz/test_helper_s1.py
git commit -m "test(ezviz): the S1 privacy matrix covers at, net and vid ends (W-38 S12)"
```

---

### Task 8: The ledger tool's causes line (§5.3, D5)

**Runs on:** Claude.

**Files:**
- Modify: `tests/hub/ezviz-ledger.sh` (the header comment; the Python block after the camera's `print`)
- Modify: `tests/hub/ezviz-ledger.test.sh` (new fixtures before the final summary line)

**Interfaces:**
- Produces: per camera, right after its first line, one line:
  `ledger <cam> causes: at_since=<k:n,…|-> net_since=<…|-> vid_since=<…|->`.
  - `at_since` counts the end records since `--since` with a string `at`, as `ev+why@at:n` (`ev@at:n` without a
    string why), sorted.
  - `net_since` is `n:<k>,ooo_pm:<sum ooo × 1000 // sum si, 0 when sum si is 0>,lr_ge9s:<m>,ts:<state>:<n>…` over
    the valid ones (exactly the six keys, each an `int`), with the states sorted numerically, then `,bad:<n>`.
  - `vid_since` is `n:<k>,kg_ge20s:<m>,sk:<sum>,dr:<sum>`, then `,bad:<n>`.
  - A field with nothing is `-`. The exit code and every other line are unchanged.

- [ ] **Step 1: Write the failing test.** Append to `tests/hub/ezviz-ledger.test.sh`, before the summary line:

```bash
# W-38 §5.3: the causes line (at, net, vid since --since); the first line and the exit code are unchanged
LC() { printf '{"t":%s,"ev":"%s","dur":1.0,"why":"%s"%s}\n' "$(( E + $1 ))" "$2" "$3" "$4"; }   # LC <off> <ev> <why> <,extra json>
NET1=',"at":"media.read","net":{"ts":1,"lr":10000,"rtt":3,"rtx":0,"si":2000,"ooo":30},"vid":{"au":100,"idr":5,"kg":25000,"sk":3,"dr":0}'
NET0=',"net":{"ts":1,"lr":5,"rtt":3,"rtx":0,"si":1000,"ooo":900}'
PRE="{ L 0 attempt; L 2 login_ok; L 9 published; LC 500 session_end fin '$NET0'; L 1000 attempt; L 1002 login_ok; LC 1010 session_end rst ',\"at\":\"keyframe.read\"'; L 2000 attempt; L 2002 login_ok; L 2009 published; LC 2900 session_end tmo '$NET1'; L 3000 attempt; L 3002 login_ok; L 3009 published; printf '{\"t\":%s,\"ev\":\"stop\",\"dur\":1.0,\"net\":\"x\",\"vid\":{\"au\":1}}\n' \$(( E + 3100 )); } > $S/cam1.ledger; { L 0 attempt; L 2 login_ok; L 9 published; } > $S/cam2.ledger" run cz -- --since $((E + 1000))
check "causes: exit 0" 0 "$(rc cz)"
check "causes: cam1's line, the older net left out, a bad net and a bad vid counted" \
  "ledger cam1 causes: at_since=session_end+rst@keyframe.read:1,session_end+tmo@media.read:1 net_since=n:1,ooo_pm:15,lr_ge9s:1,ts:1:1,bad:1 vid_since=n:1,kg_ge20s:1,sk:3,dr:0,bad:1" \
  "$(O cz | grep '^ledger cam1 causes:')"
check "causes: right after the camera's first line" "ledger cam1 causes:" "$(O cz | sed -n 2p | cut -d' ' -f1-3)"
check "causes: a ledger without the fields reads -" "ledger cam2 causes: at_since=- net_since=- vid_since=-" "$(O cz | grep '^ledger cam2 causes:')"
check "causes: the old fixtures' first lines are unchanged (a)" 1 "$(O a | sed -n 1p | grep -c '^ledger cam1: attempts=2 ')"
```

- [ ] **Step 2: Run it and see it fail**

Run: `bash tests/hub/ezviz-ledger.test.sh | grep -E 'FAIL|all ok|FAILURES'`
Expected: `FAIL - causes: cam1's line …`, `FAIL - causes: right after …`, then `ezviz-ledger.test: FAILURES`.

- [ ] **Step 3: Implement the line in the Python block.** Add it right after the existing `print(f"ledger {name}: …")`
  as described in Interfaces, with:
  - `NET = ("ts", "lr", "rtt", "rtx", "si", "ooo")` and `VID = ("au", "idr", "kg", "sk", "dr")`;
  - one `valid(d, keys)` helper written like the `aud` check (`isinstance(d, dict) and sorted(d) == sorted(keys) and
    all(type(d[k]) is int for k in keys)`);
  - only end records (`r["ev"] in C.END_EVENTS`) with `r["t"] >= since`.
  
  Extend the header comment with a `W-38 D5:` paragraph naming the three fields and saying "integers and closed-set
  words only".

- [ ] **Step 4: Run it and see it pass**

Run: `bash tests/hub/ezviz-ledger.test.sh | tail -1 && ~/.cache/frigate-w23/shellcheck011/bin/shellcheck --severity=warning -x -e SC2148,SC2034,SC2164 tests/hub/ezviz-ledger.sh tests/hub/ezviz-ledger.test.sh`
Expected: `ezviz-ledger.test: all ok`, and no shellcheck output.

- [ ] **Step 5: Commit**, then the mutant.

```bash
git add tests/hub/ezviz-ledger.sh tests/hub/ezviz-ledger.test.sh
git commit -m "feat(hub): ezviz-ledger prints at, net and vid since --since on a second line per camera (W-38 D5)"
```

| id | edit | killed by |
|---|---|---|
| L-since | compute `ooo_pm` over every end record's `net`, not only those since `--since` | the cam1 causes check (`ooo_pm:310`) |

---

### Task 9: `analyse.py` [L], the E7 rule (§3, §5.2a)

**Runs on:** Claude.

**Files:**
- Modify: `docs/w38/analyse.py`:
  - split `frigate_no_frames` into `frigate_rows()` (the rows) and the printing it does today;
  - add `band`, `e7_rule`, `e7_read`;
  - add `[L]` to the usage text and the `__main__` block.
- Create: `tests/ezviz/test_analyse_w38.py`

**Interfaces:**
- Produces:
  - `E7_KG_MS = 20000`, `E7_SK_PM = 1.0`, `E7_FED_SK_PM = 0.1`, `E7_RATE = 0.8`, `E7_SHARE = 2 / 3`, `E7_MIN = 3`.
  - `band(pub: float, end: float) -> int`: the index into `CLOCK` holding most seconds of `[pub, end)` (UTC hours,
    days wrapping). A tie goes to the earlier band.
  - `frigate_rows(p1, p2, pj) -> dict`: `{cam: [(session, rate | None, seconds)]}`, exactly the rows [J] prints today.
    [J]'s printed output does not change.
  - `e7_rule(rows: list) -> dict` with `{"outcome": str, "files": dict, "reason": str}`. Each row is
    `{"starved": bool, "mins": float, "au": int, "kg": int, "sk": int, "band": int}`.
  - The outcomes: `packet gaps`, `long keyframe gaps`, `fewer frames`, `downstream`, `undecided`, `too few`.
  - `e7_read(p1, p2, pj)`: prints `[L] <cam>: <outcome> (<reason>)` and the per-session files. Its rows are [J]'s
    rows whose end record has a valid `vid`. Starved means a rate of 1 a minute or more; fed means a rate under 1.

- [ ] **Step 1: Write the failing tests.** Create `tests/ezviz/test_analyse_w38.py`:

```python
"""W-38 §3: the E7 rule as analyse.py [L] applies it, on hand-written session lists."""
import _path
import importlib.util
import unittest

_spec = importlib.util.spec_from_file_location("w38_analyse", _path.REPO / "docs" / "w38" / "analyse.py")
an = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(an)


def row(starved, fps=25.0, kg=2000, sk=0, band=2, mins=60.0):
    return {"starved": starved, "mins": mins, "au": int(fps * mins * 60), "kg": kg, "sk": sk, "band": band}


FED = [row(False) for _ in range(3)]


class E7Rule(unittest.TestCase):
    def out(self, rows):
        return an.e7_rule(rows)["outcome"]

    def test_one_case_per_row(self):
        self.assertEqual(self.out(FED + [row(True, sk=120)] * 3), "packet gaps")
        self.assertEqual(self.out(FED + [row(True, kg=30000)] * 3), "long keyframe gaps")
        self.assertEqual(self.out(FED + [row(True, fps=10)] * 3), "fewer frames")
        self.assertEqual(self.out(FED + [row(True)] * 3), "downstream")

    def test_night_case_is_a_keyframe_gap_not_fewer_frames(self):          # R12: kg before the frame rate
        fed = [row(False, band=0) for _ in range(3)]
        self.assertEqual(self.out(fed + [row(True, fps=12.5, kg=30000, band=0)] * 3), "long keyframe gaps")

    def test_frame_rate_compares_within_the_band(self):
        fed = [row(False, fps=12.5, band=0) for _ in range(3)] + [row(False, band=1) for _ in range(3)]
        self.assertEqual(self.out(fed + [row(True, fps=12.5, band=0)] * 3), "downstream")

    def test_too_few_fed_in_the_band_is_undecided(self):
        self.assertEqual(self.out(FED + [row(True, fps=10, band=0)] * 3), "undecided")

    def test_controls(self):
        noisy = [row(False, sk=12) for _ in range(3)]                      # 0.2 a minute
        self.assertEqual(self.out(noisy + [row(True, sk=120)] * 3), "undecided")
        long_fed = [row(False, kg=30000), row(False, kg=30000), row(False)]
        self.assertEqual(self.out(long_fed + [row(True, kg=30000)] * 3), "undecided")

    def test_split_and_too_few(self):
        self.assertEqual(self.out(FED + [row(True, sk=120)] * 2 + [row(True)] * 2), "undecided")
        self.assertEqual(self.out(FED + [row(True, sk=120)] * 2), "too few")

    def test_band_holds_most_of_the_time(self):                          # n13: 12-20 13:38Z for 3.3 h
        pub = an.T("2026-12-20T13:38:00Z")
        self.assertEqual(an.band(pub, pub + 3.3 * 3600), 1)
        self.assertEqual(an.band(an.T("2026-12-20T23:00:00Z"), an.T("2026-12-21T03:00:00Z")), 0)
```

- [ ] **Step 2: Run it and see it fail**

Run: `(cd tests/ezviz && "$PY" -m unittest test_analyse_w38 -v)`
Expected: ERROR `module 'w38_analyse' has no attribute 'e7_rule'`.

- [ ] **Step 3: Implement.** `e7_rule` applies §3 in its order. The order is the decision, so write it as:

```python
def e7_rule(rows):
    fed, starved = [r for r in rows if not r["starved"]], [r for r in rows if r["starved"]]
    pm = lambda r, k: r[k] / r["mins"] if r["mins"] > 0 else 0.0
    if len(starved) < E7_MIN:
        return {"outcome": "too few", "files": {}, "reason": f"{len(starved)} starved"}
    if not fed or stt.median(pm(r, "sk") for r in fed) >= E7_FED_SK_PM:
        return {"outcome": "undecided", "files": {}, "reason": "fed sessions' sk median not under 0.1 a minute"}
    kg_ok = sum(1 for r in fed if r["kg"] <= E7_KG_MS) >= E7_SHARE * len(fed)
    files = collections.Counter()
    for r in starved:
        if pm(r, "sk") >= E7_SK_PM:
            files["packet gaps"] += 1
        elif r["kg"] > E7_KG_MS:
            files["long keyframe gaps" if kg_ok else "undecided"] += 1
        else:
            same = [f["au"] / (f["mins"] * 60) for f in fed if f["band"] == r["band"] and f["mins"] > 0]
            if len(same) < E7_MIN:
                files["undecided"] += 1
            elif r["au"] / (r["mins"] * 60) < E7_RATE * stt.median(same):
                files["fewer frames"] += 1
            else:
                files["downstream"] += 1
    top, n = files.most_common(1)[0]
    ok = top != "undecided" and n >= E7_SHARE * len(starved)
    return {"outcome": top if ok else "undecided", "files": dict(files), "reason": f"{n} of {len(starved)} starved"}
```

  - `e7_read` builds the rows from `frigate_rows` and each end record's `vid`. Valid means exactly `vid`'s five keys,
    each an `int`. `mins` is `(end − published) / 60`, and `band(published, end)`.
  - The `__main__` block calls `e7_read` after `frigate_no_frames` when a journal is given.
  - [L] prints counts and words only, like [J].

- [ ] **Step 4: Run it and check [J] did not change**

Run:
```bash
(cd tests/ezviz && "$PY" -m unittest test_analyse_w38 -v)
python3 -I -B docs/w38/analyse.py "$S1" "$S2" "$SJ" > /tmp/claude-1000/<session>/after.out   # copies in the scratchpad
```
Expected:
- OK.
- If the spike's ledger and journal copies are at hand (scratchpad only, never the repo): `diff` of the [A]-[K]
  part against the spec branch's script output is empty, and [L] prints `too few` or `undecided` for both cameras
  (no `vid` yet).
- If no copies are at hand, say so in the report.

- [ ] **Step 5: Commit**, then the mutants.

```bash
git add docs/w38/analyse.py tests/ezviz/test_analyse_w38.py
git commit -m "feat(w38): analyse.py [L] applies the E7 rule to vid and Frigate's watchdog (W-38 §3, D17)"
```

| id | edit | killed by |
|---|---|---|
| E7-order | delete the `elif r["kg"] > E7_KG_MS` branch, so the frame rate decides first | `test_night_case_is_a_keyframe_gap_not_fewer_frames`, `test_one_case_per_row`, `test_controls` |
| E7-band | `same` over every fed session, not the same band | `test_frame_rate_compares_within_the_band`, `test_too_few_fed_in_the_band_is_undecided` |

---

### Task 10: F2 — the harnesses connect `system-observe` (§5.5, D8)

**Runs on:** Claude.

**Files:**
- Modify:
  - `tests/arm64-vm/battery.sh` (173, 177, 179, 181 and 184 gain `system-observe`; 190's pass line says
    "5 plugs connected");
  - `tests/arm64-vm/fixtures/stub/bin/snap:27`;
  - `tests/arm64-vm/battery.test.sh:40,60` ("5 plugs");
  - `tests/spike-smoke.sh` (after 513 and 644);
  - `tests/m9-rehearsal.sh` (after 89).
- Create: `tests/harness-plugs.test.sh`

- [ ] **Step 1: Write the failing test.** Create `tests/harness-plugs.test.sh` (executable):

```bash
#!/usr/bin/env bash
# W-38 D8 (F2): every harness line that connects (or lists for connecting) mount-observe also connects system-observe,
# on the same line or the next one; comment lines and print-only lines (info/echo/printf/pass/fail) are ignored. And
# system-observe is still in apps.frigate.plugs, so this test dies with the plug.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1; fail=0
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
for f in tests/arm64-vm/battery.sh tests/arm64-vm/fixtures/stub/bin/snap tests/spike-smoke.sh tests/m9-rehearsal.sh; do
  res=$(awk '{ l[NR] = $0 } END { n = 0; bad = ""
    for (i = 1; i <= NR; i++) {
      if (l[i] ~ /^[[:space:]]*#/ || l[i] ~ /^[[:space:]]*(info|echo|printf|pass|fail)[[:space:]]/) continue
      if (l[i] !~ /mount-observe/) continue
      n++
      if (l[i] !~ /system-observe/ && l[i + 1] !~ /:system-observe/) bad = bad " " i }
    print n "|" bad }' "$f")
  check "$f: connects mount-observe somewhere" 1 "$([ "${res%%|*}" -gt 0 ] && echo 1 || echo 0)"
  check "$f: every mount-observe connect has system-observe" "" "${res#*|}"
done
plugs=$(awk '/^apps:/ { a = 1; next } a && /^[^[:space:]]/ { a = 0 } a && /^  frigate:/ { f = 1; next }
  f && /^  [^[:space:]]/ { f = 0 } f && /^[[:space:]]+plugs:/ { print; exit }' snap/snapcraft.yaml)
check "apps.frigate.plugs has system-observe" 1 "$(printf '%s\n' "$plugs" | grep -c 'system-observe')"
[ "$fail" = 0 ] && echo "harness-plugs.test: all ok" || echo "harness-plugs.test: FAILURES"
exit "$fail"
```

- [ ] **Step 2: Run it and see it fail**

Run: `bash tests/harness-plugs.test.sh | grep -E '^FAIL|test:'`
Expected: `FAIL - <file>: every mount-observe connect has system-observe [want  got  <lines>]` for each of the four
files (`battery.sh` lines 173 181 184; stub 27; `spike-smoke.sh` 513 644; `m9-rehearsal.sh` 89), then
`harness-plugs.test: FAILURES`.

- [ ] **Step 3: Edit the harnesses.**
  - The four plug lists in `battery.sh` and the stub become
    `raw-usb hardware-observe mount-observe shm-private system-observe`. Change the two info lines (177, 179) the
    same way.
  - `battery.sh:190`: `4 plugs connected` → `5 plugs connected`. `battery.test.sh:40,60`: the same.
  - `spike-smoke.sh`, right after 513 and right after 644:
    `snap connect $SNAP_NAME:system-observe 2>/dev/null || true`, with the indentation of the line above. The
    structural test reads only the next line, so no line goes between the two connects. The reason goes in the
    comment above the pair instead:
    - at 511-512, add the line `# system-observe: W-37 D6 (psutil's ptrace(read)); not auto-connected for
      --dangerous installs either.` after 512;
    - at 643, the comment becomes `# mount-observe, system-observe (W-37 D6): connect idempotently (not
      auto-connected for --dangerous installs)`.
  - `m9-rehearsal.sh`, after 89: `  snap connect "$S:system-observe" 2>/dev/null || true`.

- [ ] **Step 4: Run them and see them pass**

Run: `bash tests/harness-plugs.test.sh | tail -1 && bash tests/arm64-vm/battery.test.sh | tail -1 && ~/.cache/frigate-w23/shellcheck011/bin/shellcheck --severity=warning -x -e SC2148,SC2034,SC2164 tests/harness-plugs.test.sh tests/arm64-vm/battery.sh tests/arm64-vm/battery.test.sh tests/spike-smoke.sh tests/m9-rehearsal.sh tests/arm64-vm/fixtures/stub/bin/snap`
Expected: `harness-plugs.test: all ok`; `battery.test.sh` exits 0 with no `FAIL -` line (it prints no summary
line); no shellcheck output.

- [ ] **Step 5: Commit**, then the mutant.

```bash
git add tests/harness-plugs.test.sh tests/arm64-vm/battery.sh tests/arm64-vm/fixtures/stub/bin/snap tests/arm64-vm/battery.test.sh tests/spike-smoke.sh tests/m9-rehearsal.sh
git commit -m "test: the VM, smoke and rehearsal harnesses connect system-observe; a structural test pins it (W-38 D8, F2)"
```

| id | edit | killed by |
|---|---|---|
| H-1 | delete `tests/m9-rehearsal.sh`'s new `system-observe` line | `harness-plugs.test.sh` |

---

### Task 11: F3 — wording fixes (§5.6, D9) and the canary check (S16)

**Runs on:** Claude.

**Files:**
- Modify: `docs/w37-findings.md` (lines 15 and 62-63)
- Modify: `docs/superpowers/specs/2026-12-13-w37-camera-drops-design.md` (§1 lines 68-69; the end of D11)

- [ ] **Step 1: Show the hits before the change**

Run: `: "${NAMES_RE:?set it from the build brief}"; grep -n -i -E "$NAMES_RE|192\.168\.[0-9]+\.[0-9]+|([0-9a-f]{2}:){5}[0-9a-f]{2}" docs/w37-findings.md docs/superpowers/specs/2026-12-13-w37-camera-drops-design.md docs/superpowers/specs/2026-12-21-w38-camera-drops-2-design.md docs/w38-findings.md`

Expected: two hits, `docs/w37-findings.md:15` and `:63`. `$NAMES_RE` is the names pattern from the build brief. The
guard stops the step when it is empty, since an empty first alternative would match every line. The
address pattern needs a full address, so the spec's own `192.168` in its canary note is not a hit.

- [ ] **Step 2: Edit:**
  - `docs/w37-findings.md:15`: the person's name in "The controller should confirm which camera … means." becomes
    "the operator".
  - `docs/w37-findings.md:62-63`: delete the sentence that begins "If they prove it, the real fix is cam1's Wi-Fi".
    Put in its place: "Which side ends the sessions is W-38's question (`docs/w38-findings.md`)."
  - The W-37 spec, §1 lines 68-69: "(D15's wording predates these facts; this section's reading is the current one,
    and D15 is unchanged as the brief requires.)" becomes "(D15 was reworded in rev 2b to match this reading; W-38
    reads the causes.)".
  - The W-37 spec, D11: append the dated note "- W-38 D10 (2026-12-21): an errno with no name no longer stops the
    walk; the link is skipped, and `other` comes only when no link is recognized."

- [ ] **Step 3: Run Step 1's grep again**
Expected: no output (S16).

- [ ] **Step 4: Commit**

```bash
git add docs/w37-findings.md docs/superpowers/specs/2026-12-13-w37-camera-drops-design.md
git commit -m "docs(w37): wording fixes — no person's name, no fix concluded against S-R1, D15 and D11 notes (W-38 D9, F3)"
```

Record the four other docs that name him (spec §5.6) as a follow-up for the controller in the task report. They are
not edited here.

---

### Task 12: Whole suites, shellcheck and the hand-off (S17)

**Runs on:** Claude.

- [ ] **Step 1: The whole suites, under the lock, one at a time**

```bash
flock -w 3600 /tmp/claude-1000/chim-suites.lock bash -c '
  PY=$(bash tests/ezviz/venv.sh) && "$PY" -m unittest discover -s tests/ezviz -p "test_*.py" 2>&1 | tail -4
  bash tests/ezviz/serve-ezviz.test.sh 2>&1 | tail -2
  bash tests/ezviz/serve-ezviz-audio.test.sh 2>&1 | tail -2
  for t in tests/hub/*.test.sh tests/m9-packaging.test.sh tests/arm64-vm/*.test.sh tests/harness-plugs.test.sh; do
    echo "== $t"; bash "$t" 2>&1 | tail -1; done'
```

Expected:
- The unit suite: `Ran N tests`, then `OK` with no `skipped`.
- The two rigs: all ok.
- Every `.test.sh`: its all-ok line.

Paste the lines into the report. A red stops here. `vm.test.sh`'s "down killed the recorded pid" is a known load
race: rerun it once and say so.

- [ ] **Step 2: shellcheck 0.11 on the changed shell files**

Run: `~/.cache/frigate-w23/shellcheck011/bin/shellcheck --severity=warning -x -e SC2148,SC2034,SC2164 $(git diff --name-only origin/main -- '*.sh' tests/arm64-vm/fixtures/stub/bin/snap)`
Expected: no output.

- [ ] **Step 3: The canary grep over the whole branch diff** (the Global Constraints patterns), then push:

```bash
: "${NAMES_RE:?set it from the build brief}"          # an empty first alternative would match every line
CANARY="$NAMES_RE|192\.168\.[0-9]+\.[0-9]+|([0-9a-f]{2}:){5}[0-9a-f]{2}|/home/[[:alnum:]_]"
printf 'a 192.%s.7.9 b\nc /ho%s/someone d\n' 168 me > "$TMPDIR/canary-plant.txt"
grep -c -i -E "$CANARY" "$TMPDIR/canary-plant.txt"                                               # 2: it still bites
git diff --name-only --diff-filter=d -z origin/main | xargs -0 grep -n -i -E "$CANARY" | wc -l   # 0: no hits
git push -u origin feat/w38-camera-drops-2
```

Expected:
- `2`, then `0`.
- `/home/[[:alnum:]_]` needs a path character after the slash, so the plan's own mentions of the bare pattern
  (Global Constraints, this step) are not hits. `--diff-filter=d` keeps deleted files out of grep's arguments.
- The push succeeds, and GitHub's `lint-test` goes green on the branch.

- [ ] **Step 4: The mutant ledger.** `.superpowers/sdd/w38-build/mutants.md` lists every mutant of Tasks 1-10 as
  `killed by <test>`. Report the count (33 with Task 7's two). Report each acceptance step S10-S17 and S19 with its evidence lines. S18 is
  the controller's, after the deploy and his go.

- [ ] **Step 5: The deploy ask's ceiling line (D7).** It is not code. The report gives the controller the spec §5.4a
  table for the deploy ask:
  - 1. 12, recommended;
  - 2. 6;
  - 3. 3, what the hub runs and what stays if he says nothing;
  - 4. 60.

  It also gives the command he would approve: `snap set frigate ezviz.logins-per-hour=<n>`.

---

## Acceptance steps, and the tasks that meet them

| step | what | task |
|---|---|---|
| S10 | `at` tests and mutants (AT-raw, AT-first, AT-catch, AT-stop, AT-login) | 4 |
| S11 | `net` tests incl. `ss`, FIN 8, RST 7, helper cases; mutants N-ooo, N-lr, N-after, N-call11 | 5 |
| S12 | S1 matrix with `at`, `net`, `vid` ends; no host or port | 7 |
| S13 | flap tests, 8 mutants, the bounds, and only `test_D3b…` moves (n11) | 3 |
| S14 | the ledger tool's causes line; the first lines unchanged; L-since | 8 |
| S15 | harness-plugs + battery "5 plugs", H-1; F4 tests and F4-1 | 10, 1 |
| S16 | F3 edits; the canary grep 0 hits over the four docs | 11 |
| S17 | whole suites green, shellcheck clean | 12 |
| S18 | the controller's read on the hub after the deploy and his go | — |
| S19 | `vid` tests (reassembler, `--gop-s`, `--cra`, `--skip-pkt`, open gap, P2/P3) and the E7 rule's cases; mutants V-*, E7-* | 2, 6, 9 |
