# W-25 Hub camera audio Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the W-23 helper carries each hub camera's AAC sound into go2rtc, so Frigate's live view, Home Assistant and
Frigate's recordings (around movement and detections, his Q5 answer) have sound, with the video unchanged.

**Architecture:** approach A of the spec. The helper routes the PT-104 bodies through a new stdlib `aac.py` into
an `AudioTrack` (the D5′ session rule, the audio clock, silence fill). `TsMuxer` writes the frames on a second PID of
the MPEG-TS it already writes. The ffmpeg child re-encodes that track to pinned AAC (`-ar`/`-ac`) and caps
interleaving at 500000 µs. A per-camera `snap set` switch reaches the helper as one extra exec argument. Frigate's
record args and retention are configuration.

**Tech Stack:** Python 3.12 stdlib (the helper; the snap's `python3.12 -I`), pyEzvizApi 2.0.0 (tests only:
differential tests against the pinned wheel), the snap's ffmpeg n8.1.1 and go2rtc 1.9.14 (laptop tests), bash
(hook, go2rtc-run, make-config, e2e tests), unittest.

**Spec:** `docs/superpowers/specs/2026-12-09-hub-camera-audio-design.md`, *(rev 6)* revision 7 (69c3ac3, this
commit's parent; revision 6 was b78b22a, revision 5 3164ddf), for a scoped re-check by the same reviewer; revision 4 (f113a58) was approved by him on 2026-12-09. Read it
with this plan; every D-number and S-number below is the spec's. "Findings R*n*" is `docs/w25-findings.md`'s own
numbering; "Risk R8" is the spec's §10.

**Revision 6 (2026-12-10):** the re-check of revision 5 (slot 7, `docs/superpowers/reviews/2026-12-10-w25-rev6-rereview.md`
on `review/w25-rev5` at 60d7e05: plan 9179794 approve_with_changes) and the controller's ruling on N4; spec
revision 7 carries the spec side. It takes exactly the re-check's items; each change is marked *(rev 6)*, and the
fix log's last entry maps them:
- **C1:** Task 11 Step 8 no longer expects the consumer to die at a slow restart; H3 no longer says an outage over
  10 s trips Frigate's `-timeout`.
- **N1, n3:** the handover allowance is a shape (the 39-43 s window, the audio stream, each step back at most one
  AAC frame, `HANDOVER_MAX=16`), and the evidence line prints every line (Task 11 Steps 7, 9, 10; Task 13 Part C).
- **N2:** Task 13 Part C Step 3's second arm is the one-option cut (S3dm1's private `restart_gate.py` without
  `-use_wallclock_as_timestamps 1`), 6 + 6 runs.
- **N3:** Task 12c Step 3's done-check is scoped to W-25's files, and the test's header gets the new wording.
- **N4 (ruling):** H3 classifies a restart by its end event: `stop` is a restart, any other end budget-delayed.
- **N5:** `k2_check.py` checks its checkout with `probe.child_import_error(sys.executable)`.
- **n1, n2, n6:** K1's four numbers are checked; Task 12b Step 4's shellcheck expectation; H3 reads segment starts
  from the cache names. **n4:** accepted as is (S3dm4's sleep stays before `h = Helper(...)`).

**Revision 5 (2026-12-10):** the re-review of revision 4 (slot 7, ce31bb8: spec revision 5 approve_with_changes,
plan 0aae29d **revise**) and the controller's rulings on it; spec revision 6 carries the spec side. The reviewer ran
the plan's code verbatim. 12a, Task 13 Part B and D15's code were sound and green, and S3(d) PASSED with D15's
bounds. But four steps failed as written (I3, I4, I5, I6), Task 14's rule measured the wrong quantity (I7), and the
K2 check was costed and coded against the budget W-33 removes (I1). Each change is marked *(rev 5)*; the fix log's
last entry maps every item.
- **W-33 first (I1).** New **Task 12c** merges `origin/main` in once W-33 is there, and adapts W-25's code to it.
  Task 12b is written in W-33's shape. Task 4 costs about 25 minutes of go2rtc outage, not 3 h 15 min, with the same
  12 logins per camera (13 with a retry).
- **Build order from here:** Task 12a → Task 11 Steps 6-11 → Task 12c (when W-33 is on main) → Task 12b → Task 13
  (Parts A, B, C) → Task 14. Task 4 (his go) needs 12a, 12c and 12b. Task 15 follows Task 4 as before.
- **One lock hold for Task 4 (I2):** taken before go2rtc stops on the hub, released after it starts; the K2 tool takes
  no lock.
- **Task 11:** S3dm4 slows only restarts (I3); the P3b test no longer asserts P3 (I4); the P3b edge case is its own
  test (m8); S3(b) allows the measured handover line, at most 1, until Task 13 Part C settles it (I6); a `W25_ONLY`
  knob runs one scenario.
- **I6's timing, reconciled.** The review asks for I6 "before Step 10"; the ruling puts the cause-finding into Task
  13. This plan takes the first of the brief's two ways: Task 11 Step 10 expects K1's count 0 everywhere except at
  most 1 line at the named handover (the Frigate-shaped consumer's audio, 39-43 s, a step back of at most one AAC
  frame), and Task 13 **Part C** finds the cause and sets that allowance to 0, or keeps it with the reason when the
  cause is outside the helper. *Why this way:* Step 10 is where the gate S3(d) gets its verdict on the argv that
  ships, and nothing about the handover changes that verdict, so it should not wait. Finding the cause is helper
  audio work with its own TDD (a unit test in `test_audio.py`, possibly a fix in `audio.py`), a different kind of
  change from Task 11's test files, and the ruling places it in Task 13. The allowance is narrow (one line, one
  place, one frame), so any other timestamp regression still fails Step 10.
- **12a (I5, m7):** the K2 slice follows `len(ANALYZE)`, so dropping K2 is the one line plus the list edits;
  Step 2's predicted failures corrected.
- **12b (I1, I2, m4-m6):** `decide(..., limits=…)`, a ceiling check, no lock, records by time, the consumer's group
  stopped, and `k2-check.test.sh` as code.
- **Task 13 Part B (m3):** the played states also come from the ledger's `audio` field and must agree with go2rtc's
  log; S3(d)'s check wants P0's `on -> silent -> on` and an `ok` P4 line; a new mutant S3dm5 (no ` audio`).
- **Task 14 Step 0 (I7):** the first segment's length (`segs.txt` line 2 − line 1), three sets of 6 runs the same
  day, `--run-s 40`, a named runner, a total rule with branch (d), all 18 numbers reported.
- **Hub steps (I8, m1):** none before Task 4 Step 5c's K2 verdict; H2 and H5 read W-33's `limits` line; H3 takes the
  hub's restart outage from the ledger, judges budget-delayed restarts apart, and reads Frigate's segment cache.

**Revision 4 (2026-12-10):** spec revision 5's deltas, after gate S3(d) failed on the built helper (findings R7)
and the controller ruled on findings R8's A-D. Each change is marked *(rev 4)*; the list, ruling by ruling, is the
fix log's last entry.
- **New Task 12a** (before Task 13) carries the helper code the rulings change: the argv (`-analyzeduration 500000`
  as the one line `ANALYZE`, `-muxdelay 0`; spec D16-D18), the ledger's `audio` field (D21) and its reader
  `ezviz-ledger.sh`. **New Task 12b** builds the K2 check's tool for Task 4 (spec §7.1). *Why a new task, not Task
  13:* Task 13 is make-config (bash, the hub's Frigate config). The argv and the ledger are helper code with Python
  tests in `test_output.py` and `test_helper_w25.py`, the K2 tool is laptop test tooling; one subagent and one review
  per task keeps each review on one kind of change. The restart_gate switch-off fix (D22) goes into **Task 13 as its
  Part B**, as the controller placed it.
- **Task 11** gets the new bounds (D15) and K1 (D19); it is partly built, and the steps that remain are new Steps
  6-11. **Task 4** gets the K2 check; **Task 14** the 13.0-s first-segment step; **H1, H2, H3, H5** the ledger
  evidence, the hub P2 bound and the soak's K2 repeat.
- ~~**Order from here:** Task 12a, then Task 11's remaining steps (the gate must run on the argv that ships), Task 12b,
  Task 13 (both parts), then Task 14. Task 4 (his go) needs Tasks 12a and 12b; Task 15 follows Task 4 as before.~~
  *(rev 5: superseded by revision 5's order above.)*

**Revision 3 (2026-12-09):** A4's n1 and n2 (the plan re-check of rev 2), marked *(rev 3, n1/n2)*; see the fix log's
last paragraph.

**Revision 2 (2026-12-09):** the fix wave on the plan review A3 (slot 3, approve_with_changes on 32c879e): I1-I5 and
m1-m14, each change marked `(A3 In)` / `(A3 mn)` in place; the list is the **Fix log (A3)** at the end.

## Global Constraints

- No camera id, serial, code, IP address or camera name in any file; test data is `cam1`/`cam2`, synthetic tones, the
  fixtures' canaries (C2).
- The helper stays stdlib only (C3); pyEzvizApi is imported only by tests and by `camera.py` as today.
- The hub and the cameras are not touched by any task except the ones marked **«his go»**; those run only after his
  go on the item, one attempt per camera per go (spec §7, m1).
- Every laptop run of the snap's ffmpeg or go2rtc, and every e2e test, runs under
  `flock -w 3600 /tmp/claude-1000/chim-suites.lock`.
- `-max_interleave_delta 500000` (an integer in µs). Never `0.5s` (spec I1, `docs/w25-findings.md` R5).
- ~~Switch off: the exec line, the ffmpeg argv and the PMT are byte for byte today's (spec §5.4, S3(e)).~~
  *(rev 4, spec D18)* Switch off: the exec line and the PMT are byte for byte today's; the ffmpeg argv is today's plus
  `-analyzeduration 500000` before `-f mpegts` and `-muxdelay 0` before `-f rtsp`, nothing else (spec §5.4, S3(e)).
- *(rev 4, spec D16, D17)* Both argvs (`"rtp"` mode): the input option comes from the one line
  `ANALYZE = ["-analyzeduration", "500000"]` in `output.py`, so dropping K2 is a one-line change; `-muxdelay 0` sits
  right before `-f rtsp`.
- *(rev 4, spec D15)* Gate S3(d): P2 a segment at least every `SEGMENT_S + keyint + RESTART_OUTAGE_S` s (10 + 2 + 8 =
  20 s at the fake's keyframe interval), P3b no detect stall over 10 s. These bounds do not change if K2 is dropped.
- *(rev 4)* No task changes `CAP_ATTEMPTS` or any other login limit (another wish does). The K2 check runs inside the
  budget as built. *(rev 5, review I1)* That budget is W-33's: Task 12c merges `origin/main` in once W-33 (PR #20) is
  there, before Task 12b and Task 4. No W-25 task writes a login limit for the helper; the e2e test's private
  environments write their own `limits.json` (Task 12c), as W-33's `serve-ezviz.test.sh` does.
- Switch on: every session announces the audio PID in the one pinned format `AUDIO_RATE`/`AUDIO_CHANNELS`
  (expected 16000/1); `audio=on` or `audio=silent`; `audio=absent` does not exist (D5′).
- The encode is pinned: `-c:a aac -b:a <AUDIO_BITRATE> -ar <AUDIO_RATE> -ac <AUDIO_CHANNELS>` (D13′).
- `NO_VIDEO_S` and every W-27 watchdog count video only (§5.5).
- No audio payload byte is ever written to a file, a log or a ledger, in the helper or in GB (D11).
- ~~The ledger's records do not change (§5.6).~~ *(rev 4, spec D21)* The ledger gets no new record; the `published`
  record gains `audio` (`on`/`silent`/`off`, the status at the first IDR); no other record or field changes (§5.6).
  No debug logging on the hub.
- Gate S3(d) (D14) passes before any hub step. If no mitigation passes it, the work stops and the spec goes back to
  review. The mitigation is D14's 2b (Task 1): a switch-on camera's Frigate input is `preset-rtsp-generic`
  (wall-clock timestamps); a switch-off camera keeps `preset-rtsp-restream`.
- The CI ezviz suite allows no skipped test (`.github/workflows/lint-test.yml` "No silent skip"): a unittest that needs
  go2rtc or the snap file does not go in `tests/ezviz/test_*.py`; it goes in a `*.test.sh` that SKIPs at shell level,
  as `serve-ezviz.test.sh` does. A unittest may use `fixtures.real_ffmpeg()` (CI has apt ffmpeg 8.0.1; m8: note the
  version split, the laptop runs the snap's n8.1.1).
- Do not push, do not merge, do not deploy.
- **Order against W-26 (A3 m9):** W-25 merges first; W-26 (two-way audio, spec rev 3 41c0d59, its D14) rebases on it.
  W-26 extends the same generator step 6, configure hook and `policy.decide`. The pyEzvizApi **2.0.0** pin stays for
  video and for W-25's differential tests, which call private 2.0.0 functions; W-26 adds 2.9.1 in its own venv.

## Review Focus

1. **A camera whose 0x43 never arrives, or names 8000/1, with the switch on.** Expected: `published audio=silent`,
   the same PMT and the same go2rtc codec as `audio=on`, video as today. Pinned by Task 6
   `test_late_or_other_0x43_is_silent_same_track` and Task 11 S3(a).
2. **The audio stops for minutes while the video flows (a muted or failing microphone).** Expected: silence fill
   every 1024 samples up to the latest video PTS, no growth in the helper's memory, no video gap. Pinned by Task 6
   `test_long_gap_fills_without_backlog` and Task 11 S3(b).
3. **The video stops while audio packets keep coming.** Expected: `NO_VIDEO_S` still ends the session after 20 s
   (silence and audio never count as video). Pinned by Task 10 `test_audio_only_still_ends_no_video` (fake camera
   `--real-shape --audio --no-video-after-s`: its valid AAC bodies keep coming after the video stops and reach
   `write_audio`; moved from Task 9 by A3 I3, whose mutant could not fail there).
4. **A real audio frame whose stamp would land at or before the last audio PTS written** (a re-anchor after silence,
   an arrival-clock jitter), or within one frame after it (A3 m5). Expected: a fresh anchor snaps forward to
   the last PTS plus one frame; otherwise dropped and counted `late`; never written backwards or overlapping. Pinned
   by Task 6 `test_never_backwards` and `test_first_real_frame_after_silence_snaps_forward`.
5. **The ffmpeg child dies or stalls while only audio is being written.** Expected: the same `output_end` /
   `OutputStalled` path as for video (audio writes share `_write` and its `OUTPUT_STALL_S` deadline). Pinned by Task 8
   `test_audio_write_stall_raises_output_stalled`.

## Files

| File | Responsibility | Task |
|---|---|---|
| `tests/ezviz/restart_gate.py`, `tests/ezviz/restart-gate.test.sh` | gate S3(d): Frigate's one detect+record ffmpeg across helper restarts | 1, 11 |
| `spike/ezviz/ezviz_source/aac.py` | PT-104 route: 0x43, RFC 3640 AU, ADTS, the pinned silent frame | 2, 4 |
| `tests/ezviz/probe.py`, `tests/ezviz/probe-run.sh` | `--audio` (`PROBE_AUDIO=1`): gate GB's counters | 3 |
| `spike/ezviz/ezviz_source/audio.py` | `AudioClock` (§5.2) and `AudioTrack` (D5′, §5.5) | 5, 6 |
| `spike/ezviz/ezviz_source/constants.py` | `AUDIO_RATE`, `AUDIO_CHANNELS`, `AUDIO_CLOCK`, `AUDIO_BITRATE`, `AUDIO_GAP_S` | 5, 15 |
| `spike/ezviz/ezviz_source/mpegts.py` | the audio PID in the PMT, `mux_audio` | 7 |
| `spike/ezviz/ezviz_source/output.py` | the switch-on argv, `write_audio`, the shared `_write` | 8 |
| `spike/ezviz/ezviz_source/main.py` | the `audio` argument, the route, the published and end lines | 9 |
| `tests/ezviz/fakecam.py` | `--audio`: RFC 3640 AAC on PT 104, a 10-byte 0x43, gaps, faults, the click | 10 |
| `tests/ezviz/serve-ezviz-audio.test.sh` | S1, S2, S3 (a)-(e) end to end on the laptop | 11 |
| `spike/ezviz/ezviz_source/audiokeys.py`, `snap/hooks/configure`, `spike/bin/go2rtc-run`, `spike/bin/go2rtc-config-gen.py` | the switch (§5.7), S5 | 12 |
| `tests/hub/make-config.sh`, `tests/hub/lib-cameras.sh` | record args and retention from the private env file (§5.8, Q5 option 1, A3 m8) | 13 |
| `docs/w25-findings.md` | the gate runs, GB's lines | 1, 14, 15 |
| *(rev 4)* `spike/ezviz/ezviz_source/output.py`, `main.py`, `ledger.py` (docstring); `tests/hub/ezviz-ledger.sh` | `ANALYZE` and `-muxdelay 0` in both argvs; the `published` record's `audio`; `audio_last=`/`audio_since=` | 12a |
| *(rev 4)* `tests/ezviz/k2_check.py`, `tests/ezviz/k2-check.sh` (+ `test_k2_check.py`, `k2-check.test.sh`) | the K2 check on one real camera (spec §7.1) | 12b, 4 |
| *(rev 5)* the merge of `origin/main` with W-33; `serve-ezviz-audio.test.sh`'s `mkenv` budget | W-33's login ceiling in W-25's tests and tools | 12c |
| *(rev 5)* `tests/ezviz/test_audio.py` (and `audio.py` only if the cause is there) | the real-to-silence handover (review I6) | 13C |
| *(rev 4)* `tests/ezviz/restart_gate.py` | D15's bounds (Task 11), D22's switch-off rule (Task 13 Part B) | 11, 13 |

The test files follow the existing names: `tests/ezviz/test_aac.py`, `test_audio.py`, `test_mpegts.py`,
`test_output.py`, `test_helper_w25.py`, `test_fakecam.py`, `test_probe.py`, `test_audiokeys.py`,
`tests/configure-ezviz.test.sh`, `tests/go2rtc-run.test.sh`, `tests/test_go2rtc_config_gen.py`,
`tests/hub/make-config.test.sh` (A3 m2: every one of them is written out as code in its task).

**How tests run** (from the build worktree's root):

```bash
PY=$(bash tests/ezviz/venv.sh)
"$PY" -m unittest discover -s tests/ezviz -p 'test_aac.py' -v              # one file
"$PY" -m unittest discover -s tests/ezviz -p 'test_aac.py' -k descriptor -v   # one test by name part
"$PY" -m unittest discover -s tests/ezviz -p 'test_*.py'                   # the whole helper suite (Task end)
flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/ezviz/restart-gate.test.sh
```

---

### Task 0: The build worktree

- [ ] **Step 1: Create it from the spec branch** (the spec and this plan travel with the build)

```bash
cd <repo>                       # the main checkout
git fetch origin
git worktree add -b feat/w25-camera-audio .worktrees/w25-build spec/w25-camera-audio
cd .worktrees/w25-build
git log --oneline -1            # expect the plan's commit
```

- [ ] **Step 2: The baseline is green before any change**

Run: `PY=$(bash tests/ezviz/venv.sh) && "$PY" -m unittest discover -s tests/ezviz -p 'test_*.py'`
Expected: `OK` (no skip). Record the test count; every later task ends with this count plus its own tests.

---

### Task 1: The restart gate, S3(d) — HARD GATE (spec D14, R7)

**This task gates the rest.** Run on the laptop before any other task, as the spec asks (D14: "before any hub step";
the brief: "early, as a hard gate"). If Step 6 does not pass, STOP: Tasks 2-15 and every hub step do not start, the
runs go into `docs/w25-findings.md`, and the spec goes back to review.

**What the dry run already found** (`docs/w25-findings.md` R6, 2026-12-09, synthetic source, under the suite lock):
D14's mitigation 2 in its wall-clock form passes, the others fail.

| Mitigation (D14 order) | Runs | PASS |
|---|---|---|
| none: `preset-rtsp-restream`, today's input preset (audio on) | 3 | 0 |
| none: `preset-rtsp-restream`, **video only (today's cameras)** | 3 | 0 |
| 1: source PTS continue across sessions | 2 | 0 |
| 2a: `-fflags +genpts` | 1 | 0 |
| **2b: `preset-rtsp-generic` (`-use_wallclock_as_timestamps 1`)** | **7** | **7** |
| 3: record via `?video` (his decision only; it drops recorded sound) | 1 | 0 |

The plan review (A3) re-ran it with the same tool: generic with audio PASS 3 of 3 (4 restarts each), the mutant without
`-use_wallclock_as_timestamps 1` FAIL as R6 says, today's restream input video-only FAIL, and generic **video only**
FAIL on P2 alone (max segment gap 13.0 s against 12 s). That last run is why P2's bound now follows the keyframe
interval (m14, below), and why the generic preset is not widened to switch-off cameras without its own measurement.

**Decision (the plan's call, which D14 allows):** a camera whose sound switch is on gets
`input_args: preset-rtsp-generic` in Frigate's config, in place of `preset-rtsp-restream`. Task 13 writes it, and hub
step H2 applies it in the same single Frigate restart as the record args and the retention. Live view does not use
this input (go2rtc serves it directly), so this changes only Frigate's own record and detect ffmpeg. Mitigation 3 is
not needed; it is not proposed to him.

**What the gate judges (A3 I1, m12, m14).** Over one run of `--sessions` sessions:
- **P0** at least 3 restarts of the source, and, when audio is on, the sessions played contain `on` → `silent` → `on`
  in that order (synth: from `--sessions`; exec: the helper's `published audio=…` lines in go2rtc's log, Task 11).
- **P1** no muxer error in the consumer's stderr.
- **P2** a new segment at least every `SEGMENT_S + --keyint-s` seconds, and one within that bound of the end. A
  segment starts only at a keyframe, so the widest normal gap is `segment_time` (10 s) plus the source's keyframe
  interval. The synthetic source is libx265 `keyint=50` at 25 fps: **2 s, bound 12 s**. Task 11's fake-camera clip is
  `make_es` with keyint 50 at 25 fps: also 2 s. The real cameras' IDR interval is not known yet: GB records it (Task 3
  `idr_s`), and the hub reading of S3(d)'s "a segment at least every 12 s" is `10 + <camera IDR interval>` s (Task 15
  writes the number into `docs/w25-findings.md`; H3 uses it).
- **P3** detect at 0.9 to 1.5 × its fps over each stretch between restarts, with `RESTART_GUARD_S` (4 s) cut off on
  each side of a restart. **The guard leaves 8 s of each 20-s synthetic session unjudged by P3**; P3b covers it.
- **P3b** no detect stall over `STALL_MAX_S` (5 s) anywhere after the first 6 s, guard windows included.
- *(rev 4, spec D15)* Task 11 Step 6 changes P2 to `SEGMENT_S + --keyint-s + RESTART_OUTAGE_S` (8 s) and P3b's
  `STALL_MAX_S` to 10 s, and its tests with them; Task 13 Part B makes exec mode want no audio when every `published`
  line says `off` (D22). The numbers in this task are revision 3's, as built and run.
- **P4** with audio on, the last complete segment has an audio stream.
- **INVALID** (exit 2) when the source never started or the consumer never got a frame: a setup failure, reported as
  neither PASS nor FAIL (A3's run 4: `restarts at ()`).

**Files:**
- Move: `docs/w25-gate/test_restart_gate.py` → `tests/ezviz/test_restart_gate.py` (the dry-run test, 19 tests; A3 I1)
- Move: `docs/w25-gate/restart_gate.py` → `tests/ezviz/restart_gate.py` (the dry-run harness)
- Create: `tests/ezviz/restart-gate.test.sh`
- Modify: `docs/w25-findings.md` (R6: the build worktree's own runs)

**Interfaces:**
- Produces: `restart_gate.py` with
  - CLI `--source synth|exec`, `--sessions av,s,v,...`, `--session-s N`, `--exec CMD` (with `{output}`, else it is
    appended), `--run-s S`, `--input restream|genpts|generic`, `--record full|video`, `--continuous`, `--keep`,
    `--keyint-s S` (default 2.0; A3 m14);
  - exit 0 on PASS, 1 on FAIL, **2 on INVALID** (A3 I1), 77 when the snap file or unsquashfs is missing;
  - one `restart-gate: ok|FAIL <check> (<why>)` line per check (P0, P1, P2, P3, P3b, P4), then
    `restart-gate: PASS|FAIL source=… sessions=… input=… record=… continuous=… restarts=N`; an invalid run prints
    `restart-gate: INVALID …` instead.
- Python API: `judge(w, starts, end_t, stderr, last_seg_streams, want_audio, played=(), keyint_s=KEYINT_S) ->
  list[(name, ok, why)]`, `valid(starts, w) -> bool`, `published_states(go2rtc_log) -> list[str]`,
  `has_on_silent_on(played) -> bool`, `frigate_cmd(ff, url, input, segdir) -> list`, `SWITCH_ON`, `INPUTS`,
  `MIN_RESTARTS = 3`, `STALL_MAX_S = 5.0`, `KEYINT_S = 2.0`, `SEGMENT_S = 10.0`.
- Task 11 calls it with `--source exec`.

- [ ] **Step 1: Move the test in first, and see it fail**

```bash
git mv docs/w25-gate/test_restart_gate.py tests/ezviz/test_restart_gate.py
"$PY" -m unittest discover -s tests/ezviz -p 'test_restart_gate.py' -v
```
Expected: ERROR, `ModuleNotFoundError: No module named 'restart_gate'`.

- [ ] **Step 2: Move the harness in, and see the test pass**

```bash
git mv docs/w25-gate/restart_gate.py tests/ezviz/restart_gate.py && rmdir docs/w25-gate
"$PY" -m unittest discover -s tests/ezviz -p 'test_restart_gate.py' -v
```
Expected: `Ran 19 tests … OK`. The test is pure Python (`judge` on recorded data, the command shapes), so it runs in
CI with no skip.

- [ ] **Step 3: Mutants.** Each one must turn the named test red; then restore the harness with
  `git checkout tests/ezviz/restart_gate.py`. All ten were dry-run on 2026-12-09 after the A3 fix (A3 I1, m12, m14),
  each caught; the unmutated harness and the restored one gave `OK`.

| Mutant (`sed` on `tests/ezviz/restart_gate.py`) | Test that fails |
|---|---|
| P0 removed: `s/restarts >= MIN_RESTARTS and order_ok,/True,/` (A3 I1) | `test_fewer_than_three_restarts_fails_p0`, `test_zero_restarts_fails_p0`, `test_no_silent_session_fails_p0` |
| P0 order removed: `order_ok = True` (A3 I1) | `test_no_silent_session_fails_p0` |
| INVALID never: `valid()` returns `True` (A3 I1) | `test_a_run_that_never_started_is_invalid` |
| P1 blind (`errs = []`) | `test_muxer_error_fails_p1` |
| P2 without the gap bound (`bool(seen)`) | `test_segment_gap_fails_p2`, `test_no_segment_near_the_end_fails_p2`, `test_p2_bound_follows_the_keyframe_interval` |
| P2 bound ignores `--keyint-s`: `gap_max = SEGMENT_S + KEYINT_S` (A3 m14) | `test_p2_bound_follows_the_keyframe_interval` |
| P3 lower bound only (`if rate < 0.9 * DETECT_FPS:`) | `test_duplicate_flood_fails_p3` |
| no restart guard (`lo, hi = lo, hi`) | `test_restart_dip_inside_the_guard_is_allowed`, `test_long_stall_inside_the_guard_fails_p3b` |
| P3b removed: its check always `True` (A3 m12) | `test_long_stall_inside_the_guard_fails_p3b` |
| P4 always true (`"audio" in last_seg_streams` → `True`) | `test_no_audio_in_last_segment_fails_p4` |

The new tests, verbatim from `docs/w25-gate/test_restart_gate.py` (A3 I1, m12, m14); `steady()` makes frames
every 0.5 s at 5 fps with optional dark gaps, `W` is what `judge()` reads from a `Watch`:

```python
SEGS = {"cam1@%02d.mp4" % k: 2.0 + 10 * k for k in range(10)}
STARTS = [0.0, 19.8, 39.6, 59.4, 79.2]
PLAYED = ["on", "silent", "on", "on", "on"]                              # --sessions av,s,av,av (+ the last repeated)
AV = "video\naudio\n"


def run(frames=None, segs=SEGS, starts=STARTS, err="", streams=AV, audio=True, played=PLAYED, keyint=2.0):
    return verdict(rg.judge(W(steady() if frames is None else frames, segs), starts, 95.0, err, streams, audio,
                            played, keyint))


def verdict(res):
    return {name.split()[0]: ok for name, ok, _ in res if not name.startswith("info")}


class Judge(unittest.TestCase):   # (excerpt: the tests A3 added)
    def test_fewer_than_three_restarts_fails_p0(self):                    # A3 I1
        self.assertFalse(run(starts=STARTS[:3], played=PLAYED[:3])["P0"])   # 2 restarts

    def test_zero_restarts_fails_p0(self):                                 # A3 I1: one session, no restart
        self.assertFalse(run(starts=[0.0], played=["on"])["P0"])

    def test_no_silent_session_fails_p0(self):                             # A3 I1: on -> silent -> on is required
        self.assertFalse(run(played=["on"] * 5)["P0"])
        self.assertFalse(run(played=["silent", "on", "on", "on", "on"])["P0"])

    def test_order_is_not_asked_without_audio(self):
        self.assertTrue(run(audio=False, played=["off"] * 5, streams="video\n")["P0"])

    def test_a_run_that_never_started_is_invalid(self):                    # A3 I1: not FAIL, not PASS
        self.assertFalse(rg.valid([], W(steady(), SEGS)))
        self.assertFalse(rg.valid(STARTS, W([], {})))
        self.assertFalse(rg.valid(STARTS, W([(0.5, 0), (1.0, 0)], {})))
        self.assertTrue(rg.valid(STARTS, W(steady(), SEGS)))

    def test_published_states_in_order(self):                              # exec mode's P0 source
        log = ("12:00:01 ezviz-source cam1: published audio=on aac/16000/1\n"
               "12:00:30 ezviz-source cam1: published audio=silent aac/16000/1\n"
               "12:01:00 ezviz-source cam1: published audio=on aac/16000/1\n")
        self.assertEqual(rg.published_states(log), ["on", "silent", "on"])

    def test_p2_bound_follows_the_keyframe_interval(self):                 # A3 m14: 10 s + the keyframe interval
        segs = dict(SEGS)
        segs["cam1@09.mp4"] = segs["cam1@08.mp4"] + 13.0                      # one 13-s gap
        self.assertFalse(run(segs=segs, keyint=2.0)["P2"])
        self.assertTrue(run(segs=segs, keyint=4.0)["P2"])

    def test_long_stall_inside_the_guard_fails_p3b(self):                  # A3 m12
        v = run(frames=steady(gaps=[(38.0, 6.5)]))                              # 6.5 s dark around the 39.6-s restart
        self.assertTrue(v["P3"])
        self.assertFalse(v["P3b"])
```

- [ ] **Step 4: Write the wrapper `tests/ezviz/restart-gate.test.sh`**

```bash
#!/usr/bin/env bash
# W-25 gate S3(d) (spec D14, plan Task 1): Frigate's one detect+record ffmpeg across source restarts, audio on, with
# the plan's mitigation (preset-rtsp-generic). Laptop only: the local amd64 snap file (else SKIP). Run it under
# flock -w 3600 /tmp/claude-1000/chim-suites.lock.
cd "$(dirname "$0")/../.." || exit 1
skip() { echo "SKIP - restart-gate.test: $*"; exit 0; }
SNAP_FILE=${M7C_AMD64_SNAP:-$HOME/.cache/frigate-m7c-evidence/amd64/frigate_0.18.2_amd64.snap}
[ -f "$SNAP_FILE" ] || skip "no local amd64 snap file"
command -v unsquashfs >/dev/null || skip "no unsquashfs"
out=$(python3 -I tests/ezviz/restart_gate.py --source synth --sessions av,s,av,av --input generic 2>&1); rc=$?
printf '%s\n' "$out"
[ "$rc" = 77 ] && skip "restart_gate.py: tool missing"
[ "$rc" = 2 ] && { echo "FAIL - restart-gate.test: INVALID run (the source never started), not a measurement"; exit 1; }
printf '%s\n' "$out" | grep -Eq '^restart-gate: PASS source=synth sessions=av,s,av,av input=generic .* restarts=[3-9]$' \
  || { echo "FAIL - restart-gate.test: the gate did not pass with >= 3 restarts (rc=$rc)"; exit 1; }
echo "ok - restart-gate.test: S3(d) synthetic, preset-rtsp-generic"
```

The wrapper requires `restarts=[3-9]` and treats exit 2 (INVALID) as a failure of the run, not a PASS (A3 I1).
Run: `shellcheck tests/ezviz/restart-gate.test.sh` gives no output (0.11, as CI runs it).
Dry runs after the A3 fix (2026-12-09, under the lock, twice, the second from the committed `docs/w25-gate` files):
`PASS source=synth sessions=av,s,av,av input=generic record=full continuous=0 restarts=4`, P0 sessions
on,silent,on,on,on, P2 max gap 11.0 s ≤ 12, P3 4.94-5.16 fps, P3b no stall, then `ok - restart-gate.test`, rc 0.

- [ ] **Step 5: See the wrapper fail on a mutant.** Mutant: in `restart_gate.py`, `INPUTS["generic"]` without
  `"-use_wallclock_as_timestamps", "1"`. Run:
  `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/ezviz/restart-gate.test.sh`.
  Expected: `FAIL - restart-gate.test` (dry run 2026-12-09: FAIL, P1 `pts/dts pair unsupported`, P2 75 s, P3 a
  flood of 4439 fps; the unmutated wrapper printed `ok - restart-gate.test`). If this mutant passes, wall-clock stamping is not what fixes the gate: STOP
  and report it, because the decision above rests on it. Then restore the harness.

- [ ] **Step 6: THE GATE.** In the build worktree, under the lock, run the wrapper three times. Then make one control
  run of today's input preset, which is recorded and not asserted (it fails at random):

```bash
for k in 1 2 3; do flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/ezviz/restart-gate.test.sh; done
flock -w 3600 /tmp/claude-1000/chim-suites.lock python3 -I tests/ezviz/restart_gate.py --sessions v,v,v,v --input restream
```
Expected: three `ok - restart-gate.test` lines. Anything else: **STOP. The plan ends here, and the spec goes back to
review** with the runs. Append the four verdict lines to R6 in `docs/w25-findings.md`.

- [ ] **Step 7: Commit**

```bash
git add tests/ezviz/restart_gate.py tests/ezviz/test_restart_gate.py tests/ezviz/restart-gate.test.sh docs/w25-findings.md
git commit -m "test(ezviz): gate S3(d) restart harness; preset-rtsp-generic passes 3/3 (W-25 D14, R6)"
```


---

### Task 2: `aac.py`: the PT-104 route (D2, D3, §5.1)

**Files:**
- Create: `spike/ezviz/ezviz_source/aac.py`
- Modify: `tests/ezviz/fixtures.py`:
  - `rtp_body` gains `ext: bytes = b""`: it adds the 4-byte extension header plus the TLVs, and sets the X bit;
  - new helpers `desc43(rate, channels, length=10) -> bytes` (one 0x43 TLV),
    `tlvs(*items) -> bytes` (the TLVs padded to 4 bytes: an extension body),
    `rfc3640(au) -> bytes` (`b"\x00\x10" + (len(au) << 3).to_bytes(2, "big") + au`).
- Test: `tests/ezviz/test_aac.py`

**Interfaces:**
- Consumes: `annexb._frame_of(body)`, `annexb._rtp_of(frame)` (the reassembler's own frame and RTP parsing, §5.1
  "reuses annexb's parsing"); `Reassembler.descriptors() -> dict[pt, stream_type]`.
- Produces:
  - `SAMPLE_RATES: tuple` = the library's `IDMX_AAC_SAMPLE_RATES` (96000 … 7350, 13 entries, same order)
  - `AAC_STREAM_TYPE = 0x0F`, `DEFAULT_AAC_PT = 104`, `SAMPLES_PER_FRAME = 1024`, `ADTS_MAX = 0x1FFF`
  - `descriptor(ext: bytes) -> tuple[int, int] | None` — the first valid 0x43 TLV in an extension body
  - `access_unit(payload: bytes) -> bytes | None` — RFC 3640, the library's `_idmx_aac_access_unit` rule
  - `adts_header(n: int, rate: int, channels: int) -> bytes` — 7 bytes; `ValueError` past `ADTS_MAX` or an unknown rate
  - `aac_pts(desc: dict) -> frozenset[int]` — the PTs a 0x45 names `0x0F`, else `{104}` minus every assigned PT
    (`rtp_codec_payload_types` with the fallback)
  - `class AacRoute`: `push(body: bytes, desc: dict) -> tuple[bytes, int] | None` returns `(raw_au, rtp_ts)` for a
    valid AAC body; `meta: tuple[int, int] | None` (the latest valid 0x43 seen on ANY payload type);
    `drops: collections.Counter` with keys `shape`, `size` (A3 m4: no `route` key: a body on a payload type that is
    not AAC, every video body included, is passed over without a count; spec §5.1 names `shape`, `nometa`, `size`);
    `ext_4000: int` (bodies with the 0x4000 extension profile, for GB).

- [ ] **Step 1: Write the failing tests**

```python
# tests/ezviz/test_aac.py
import _path  # noqa: F401
import random
import unittest

from fixtures import desc43, rfc3640, rtp_body, tlvs
from ezviz_source import aac
from pyezvizapi.streaming.media import rtp as lib


def libpkt(ext: bytes = b"", payload: bytes = b"", profile=0xBEDE):
    return lib.RtpPacket(payload=payload, payload_type=104, sequence=1, timestamp=0, ssrc=0x55667788, marker=False,
                         extension_profile=profile if ext else None, extension_data=ext)


class Descriptor(unittest.TestCase):
    def test_reads_rate_and_channels(self):
        self.assertEqual(aac.descriptor(tlvs(desc43(16000, 1))), (16000, 1))
        self.assertEqual(aac.descriptor(tlvs(desc43(48000, 2))), (48000, 2))

    def test_needs_ten_bytes(self):                       # the fake camera's old 6-byte 0x43 (spec B5)
        self.assertIsNone(aac.descriptor(tlvs(desc43(16000, 1, length=6))))

    def test_unknown_rate_is_none(self):
        self.assertIsNone(aac.descriptor(tlvs(desc43(15999, 1))))

    def test_matches_the_library(self):
        rng = random.Random(25)
        cases = [tlvs(desc43(r, c, length=n)) for r in aac.SAMPLE_RATES + (15999, 0) for c in (1, 2)
                 for n in (6, 10, 12)]
        cases += [tlvs(bytes([0x42, 14]) + bytes(14), desc43(8000, 2)), bytes(rng.randrange(256) for _ in range(40))]
        for ext in cases:
            self.assertEqual(aac.descriptor(ext), lib.idmx_aac_descriptor([libpkt(ext)]), ext.hex())


class AccessUnit(unittest.TestCase):
    def test_one_au(self):
        au = bytes(range(256)) + bytes(20)                # 276 bytes: AU header 0x08A0 (spec §2.2)
        self.assertEqual(rfc3640(au)[2:4], b"\x08\xa0")
        self.assertEqual(aac.access_unit(rfc3640(au)), au)

    def test_matches_the_library(self):
        au = bytes(100)
        for p in (rfc3640(au), b"\x00\x20" + rfc3640(au)[2:], rfc3640(au)[:3] + b"\x21" + au,
                  rfc3640(au)[:-1], b"\x00\x10", b"", rfc3640(b"")):
            self.assertEqual(aac.access_unit(p), lib._idmx_aac_access_unit(p), p[:6].hex())


class Adts(unittest.TestCase):
    def test_matches_the_library(self):
        for n, rate, ch in ((276, 16000, 1), (1, 8000, 2), (8184, 48000, 1), (0, 7350, 1)):
            self.assertEqual(aac.adts_header(n, rate, ch), lib._aac_adts_header(n, rate, ch))

    def test_limits(self):
        with self.assertRaises(ValueError):
            aac.adts_header(8185, 16000, 1)               # 8185 + 7 > 0x1FFF
        with self.assertRaises(ValueError):
            aac.adts_header(10, 15999, 1)


class Route(unittest.TestCase):
    def test_pt104_after_meta(self):
        r = aac.AacRoute()
        self.assertIsNone(r.push(rtp_body(112, 1, 0, b"", ext=tlvs(desc43(16000, 1))), {15: 0x24}))
        self.assertEqual(r.meta, (16000, 1))
        self.assertEqual(r.push(rtp_body(104, 2, 5000, rfc3640(b"\x21" * 9)), {15: 0x24}), (b"\x21" * 9, 5000))

    def test_meta_is_not_needed_to_route(self):           # the track decides on/silent (D5'); the route only frames
        r = aac.AacRoute()
        self.assertEqual(r.push(rtp_body(104, 2, 1024, rfc3640(b"\x01")), {}), (b"\x01", 1024))
        self.assertIsNone(r.meta)

    def test_rejects_are_counted(self):
        r = aac.AacRoute()
        r.push(rtp_body(104, 1, 0, b"\xd5" * 160), {})                     # the old fake's G.711-like body
        r.push(rtp_body(104, 2, 0, rfc3640(bytes(8185))), {})               # ADTS frame too large
        r.push(rtp_body(96, 3, 0, rfc3640(b"\x01")), {})                     # not an AAC payload type
        self.assertEqual(r.drops, {"shape": 1, "size": 1})                   # A3 m4: no route count

    def test_video_bodies_are_not_counted(self):          # A3 m4: about 60 video bodies a second must not swell drops
        r = aac.AacRoute()
        for k in range(100):
            self.assertIsNone(r.push(rtp_body(96, k, k * 3600, b"\x40\x01" + bytes(50)), {96: 0x24}))
        self.assertEqual(r.drops, {})

    def test_descriptor_routes(self):
        self.assertEqual(aac.aac_pts({}), frozenset({104}))
        self.assertEqual(aac.aac_pts({15: 0x24}), frozenset({104}))
        self.assertEqual(aac.aac_pts({15: 0x24, 97: 0x0F}), frozenset({97}))
        self.assertEqual(aac.aac_pts({104: 0x24}), frozenset())             # 104 assigned to video: no AAC route
```

- [ ] **Step 2: Run them and see them fail**

Run: `"$PY" -m unittest discover -s tests/ezviz -p 'test_aac.py' -v`
Expected: ERROR, `ImportError: cannot import name 'desc43' from 'fixtures'` (then, once the fixture exists,
`No module named 'ezviz_source.aac'`).

- [ ] **Step 3: Implement**

`fixtures.desc43(rate, channels, length=10)` returns `bytes([0x43, length]) + value`, where `value` has `length`
bytes, `value[2] = channels - 1`, `value[3] = (rate >> 14) & 0xFF`, `value[4] = (rate >> 6) & 0xFF`,
`value[5] = (rate & 0x3F) << 2` (the library reads `data[offset+4..7]`, `rtp.py:604-608`), the rest zero (a value
shorter than 6 bytes is zero-padded to `length`). `rtp_body(..., ext=b"")` puts `b"\xbe\xde" + (len(ext)//4).to_bytes(2,
"big") + ext` after the SSRC and sets bit 0x10 of byte 0 when `ext` is not empty.

`aac.py`: the functions follow the library line for line (cited in each docstring: `rtp.py:595-614`, `:635-644`,
`:658-677`, `:547-562`). `AacRoute.push` uses `annexb._frame_of` and `annexb._rtp_of`; it reads `descriptor(pkt.ext)`
on every body that has an extension (any PT) and keeps the latest valid one in `meta`; it counts `ext_4000` when
`pkt.has_ext` and the extension's profile is 0x4000 (expose the profile from `_parse_rtp`: add a `profile` slot to
`annexb._Rtp`, default `None`, set from `data[off:off+2]`; Task 2 must keep `test_annexb.py` green); then
`None` with no count if `pkt.pt not in aac_pts(desc)` (A3 m4), `shape` if `access_unit()` is None, `size` if
`len(au) + 7 > ADTS_MAX`.

- [ ] **Step 4: Run them and see them pass**

Run: `"$PY" -m unittest discover -s tests/ezviz -p 'test_aac.py' -v` → OK.
Run: `"$PY" -m unittest discover -s tests/ezviz -p 'test_annexb.py'` → OK (the `profile` slot changed nothing).

- [ ] **Step 5: Mutants (each must turn a test red, then restore)**

| Mutant | Test that fails |
|---|---|
| `descriptor_length >= 10` → `>= 6` | `test_needs_ten_bytes` |
| ADTS byte 2 `profile << 6` with profile 2 instead of 1 (an ADTS header bit flipped, m5) | `Adts.test_matches_the_library` |
| `access_unit` accepts a non-zero index | `AccessUnit.test_matches_the_library` |

Record each as `mutant <name>: FAIL <test>` in the task's commit message body.

- [ ] **Step 6: Commit**

```bash
git add spike/ezviz/ezviz_source/aac.py spike/ezviz/ezviz_source/annexb.py tests/ezviz/fixtures.py tests/ezviz/test_aac.py
git commit -m "feat(ezviz): aac.py, the PT-104 route (W-25 D2, D3, spec 5.1), differential against pyEzvizApi 2.0.0"
```

---

### Task 3: Gate GB's tooling: `probe.py --audio` (spec §7, D11, m1, m2, m3)

**Files:**
- Modify: `tests/ezviz/probe.py` (a flag `--audio`, a class `AudioDiag`), `tests/ezviz/probe-run.sh`
  (`PROBE_AUDIO=1` adds `--audio`, as `PROBE_DIAG=1` adds `--diag`)
- Test: `tests/ezviz/test_probe.py`, `tests/ezviz/probe-run.test.sh`

**Interfaces:**
- Consumes: `aac.AacRoute`, `aac.adts_header`, `aac.SAMPLES_PER_FRAME`, `annexb._frame_of/_rtp_of`,
  `Reassembler.descriptors()`.
- Produces: one more field on probe's one output line, ` audio=` + compact JSON (no spaces), only with `--audio`:

```json
{"pkts":N,"ext4000":N,"desc43":{"len":L,"rate":R,"ch":C,"n":N},"bad":{"shape":N,"size":N},
 "au":{"min":N,"med":N,"max":N},"steps":{"1024":N,"other":N,"jitter":N},"kbps":F,
 "first":{"desc43_s":F,"aac_s":F,"idr_s":F},"desc43_before_idr":0|1,
 "skew720":{"first":D,"last":D,"first_med":D,"last_med":D},"decode":{"errors":N,"s":F,"frames":N},
 "idr":{"n":N,"med_s":F,"max_s":F},
 "chosen":{"rate":R,"ch":C,"clock":"shared"|"arrival","bitrate":B}}
```

  `idr` (A3 m14): the intervals between consecutive IDR pictures on the camera's own clock (`Δ rtp_ts / 90000`), their
  count, median and maximum. It is the camera's keyframe interval, which sets P2's bound on the hub (Task 1).

  `skew720` is `45·a − 8·v − 720000·(t_a − t_v)` with the library's wrap (`((x + 2**31) % 2**32) - 2**31`, then the
  arrival term in the same 720 kHz units), `a`/`v` the RTP timestamps of the latest audio frame and the latest video
  picture, `t_a`/`t_v` their monotonic arrival times (m3). `first_med`/`last_med` are the medians over the first and
  the last 10-second windows. `chosen.clock` is `"shared"` when `abs(first) <= 720000` and
  `abs(last_med - first_med) <= 14400` (20 ms × 720) **and** `rate == 16000` (the library's shared mode supports
  16 kHz only), else `"arrival"`. `chosen.bitrate` is `1000 * min(64, max(32, ceil(kbps / 8) * 8))` (spec §5.4: at least the camera's rate, at most 64 kbit/s).
  `decode`: the ADTS frames go to `<ffmpeg> -v error -f aac -i pipe:0 -f framecrc -` (CRCs to the probe's memory,
  never to disk, D11); `errors` = ffmpeg stderr lines, `frames` = framecrc lines, `s` = frames × 1024 / rate.
  **Which ffmpeg (A3 m10):** the one `probe-run.sh` already hands `probe.py` as its last argument, `$FF`: the snap's
  n8.1.1, unsquashed from the local amd64 snap file (`$M7C_AMD64_SNAP`) into the run's private temp dir, or
  `$PROBE_FFMPEG` when set. The laptop has no ffmpeg on PATH, and none is looked for there. With `PROBE_AUDIO=1`,
  `probe-run.sh` prints one line before the login: `probe-run: audio decode with <snap|PROBE_FFMPEG>: <first line of
  "$FF" -hide_banner -version>` (empty when the binary prints none, as the test's `/bin/true`).

- [ ] **Step 1: Write the failing tests** in `test_probe.py`. They feed `AudioDiag` directly with bodies built by
  `fixtures.rtp_body`, because the fake camera's audio comes only in Task 10. Task 10 adds one end-to-end case.

```python
class AudioDiagTest(unittest.TestCase):
    def test_counts_and_chosen_line(self):
        ff = fixtures.real_ffmpeg()
        d = probe.AudioDiag(ff)
        with tempfile.TemporaryDirectory() as tmp:
            tone = fixtures.aac_tone(ff, tmp, seconds=12)               # list of raw AUs, 16 kHz mono (Task 3 fixture)
        d.packet(0.00, rtp_body(112, 1, 0, b"", ext=tlvs(desc43(16000, 1))), reasm_desc={})
        d.video(0.05, rtp_ts=90000, idr=True)                          # first IDR after the first 0x43
        for k, au in enumerate(tone):
            t = 0.06 + k * 0.064
            d.packet(t, rtp_body(104, k, 16000 + k * 1024, rfc3640(au)), reasm_desc={})
            d.video(t, rtp_ts=90000 + int(k * 0.064 * 90000), idr=False)
        r = d.result()
        self.assertEqual(r["pkts"], len(tone))
        self.assertEqual(r["desc43"], {"len": 10, "rate": 16000, "ch": 1, "n": 1})
        self.assertEqual(r["bad"], {"shape": 0, "size": 0})
        self.assertEqual(r["steps"]["other"], 0)
        self.assertEqual(r["desc43_before_idr"], 1)
        self.assertEqual(r["decode"]["errors"], 0)
        self.assertAlmostEqual(r["decode"]["s"], len(tone) * 0.064, delta=0.07)
        self.assertEqual(r["chosen"]["rate"], 16000)
        self.assertIn(r["chosen"]["clock"], ("shared", "arrival"))

    def test_no_payload_reaches_disk(self):                          # D11: no audio byte in any file
        canary = b"QZPAYLOADCANARY" * 4
        cwd, old = os.getcwd(), tempfile.tempdir
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            tempfile.tempdir = tmp
            try:
                d = probe.AudioDiag(fixtures.real_ffmpeg())
                d.packet(0.0, rtp_body(112, 1, 0, b"", ext=tlvs(desc43(16000, 1))), reasm_desc={})
                d.video(0.01, rtp_ts=0, idr=True)
                for k in range(20):
                    d.packet(0.02 + k * 0.064, rtp_body(104, k + 2, k * 1024, rfc3640(canary)), reasm_desc={})
                d.result()
            finally:
                os.chdir(cwd)
                tempfile.tempdir = old
            hits = [f for f in Path(tmp).rglob("*") if f.is_file() and canary[:15] in f.read_bytes()]
        self.assertEqual(hits, [])

    def test_bad_shape_counted(self):
        d = probe.AudioDiag(fixtures.real_ffmpeg())
        for k in range(3):                                           # the old fake's G.711-like body
            d.packet(k * 0.02, rtp_body(104, k, k * 160, b"\xd5" * 160), reasm_desc={})
        r = d.result()
        self.assertEqual((r["bad"]["shape"], r["decode"]["frames"]), (3, 0))

    def test_shared_clock_when_audio_and_video_share_an_epoch(self):  # A3 m3 (Step 5's mutant), m14 (idr)
        # Both streams on one epoch: audio frame j at 0.064 j s (RTP 1024 j), video every 40 ms for 10 s, then every
        # 200 ms (a night-mode frame-rate drop), an IDR every 2 s. With the arrival term skew720 is 0 throughout; without
        # it the medians are 11520 and 69120 (worked on 2026-12-09), so the m3 mutant chooses "arrival".
        ff = fixtures.real_ffmpeg()
        d = probe.AudioDiag(ff)
        with tempfile.TemporaryDirectory() as tmp:
            tone = fixtures.aac_tone(ff, tmp, seconds=20)
        d.packet(0.0, rtp_body(112, 1, 0, b"", ext=tlvs(desc43(16000, 1))), reasm_desc={})
        ev, t = [], 0.0
        while t < 20.0 - 1e-9:
            ev.append((round(t, 6), 0, round(t * 90000)))
            t += 0.040 if t < 10.0 - 1e-9 else 0.200
        ev += [(round(j * 0.064, 6), 1, j) for j in range(min(len(tone), 312))]
        for t, kind, x in sorted(ev):
            if kind == 0:
                d.video(t, rtp_ts=x, idr=x % 180000 == 0)
            else:
                d.packet(t, rtp_body(104, x + 2, x * 1024, rfc3640(tone[x])), reasm_desc={})
        r = d.result()
        self.assertEqual(r["skew720"]["first_med"], 0)
        self.assertEqual(r["skew720"]["last_med"], 0)
        self.assertEqual(r["chosen"]["clock"], "shared")
        self.assertEqual((r["idr"]["n"], r["idr"]["med_s"], r["idr"]["max_s"]), (9, 2.0, 2.0))
```

`probe-run.test.sh` gets one case (A3 m10), in its own style:

```bash
# W-25 A3 m10: PROBE_AUDIO=1 puts --audio first in the probe's argv and names the decoding ffmpeg before the login
run a1 PROBE_AUDIO=1 -- cam1 3 extend
check "audio: --audio first in argv" "--audio" "$(sed -n 1p "$T/a1/out/argv.cam1")"
check "audio: names the decoding ffmpeg" 1 "$(grep -c '^probe-run: audio decode with PROBE_FFMPEG: ' "$T/a1.out")"
run a2 PROBE_AUDIO=1 -- both 3 extend
check "audio: both is refused (one camera per run, m1)" 2 "$(rc a2)"; check "audio: refused before any probe" 0 "$(find "$T/a2/out" -name 'argv.*' | wc -l)"
```

`fixtures.aac_tone(ffmpeg, tmp, seconds)` is a new fixture: `ffmpeg -f lavfi -i sine=f=440:r=16000:d=<s> -c:a aac
-b:a 32k -ac 1 -f adts <tmp>/tone.aac`, split into ADTS frames, the 7-byte headers stripped, returned as a list.

- [ ] **Step 2: Run, see them fail** — `AttributeError: module 'probe' has no attribute 'AudioDiag'`.

- [ ] **Step 3: Implement** `AudioDiag(ffmpeg)`: `packet(t, body, reasm_desc)`, `video(t, rtp_ts, idr)`,
  `result() -> dict`, closing its ffmpeg. In `_run`, with `--audio`, call `packet` after `reasm.push(body)` with
  `reasm.descriptors()`, and `video` for each video picture (the same `tss` condition), and append the JSON.
  The m1 rule is in `probe-run.sh`: with `PROBE_AUDIO=1`, `both` is refused (one camera per run, one attempt), and a
  probe line with `end=auth_fail` makes `probe-run.sh` exit 77 without touching the second camera.

- [ ] **Step 4: Run, see them pass**; then the whole `test_probe.py` and `bash tests/ezviz/probe-run.test.sh`.

- [ ] **Step 5: Mutants:** the arrival term removed from `skew720` (m3) →
  `test_shared_clock_when_audio_and_video_share_an_epoch` fails (A3 m3: the test is now in Step 1); the interval taken
  over every picture instead of only the IDRs → the same test fails on `idr` (A3 m14); `framecrc` replaced by writing the ADTS to a file
  → `test_no_payload_reaches_disk` fails.

- [ ] **Step 6: Commit** — `test(ezviz): probe --audio, gate GB's counters (W-25 spec 7, D11, m1-m3)`.

---

### Task 4: Gate GB on the real cameras **«his go»** (spec §7, S4)

**Not before:** his go on the item, after the stability run (10 Dec 03:37 CET). n1: GB may run before S3(d).
One attempt per camera per go; at the first `auth_fail` stop; a retry needs a new go (m1). *(rev 4)* The K2 check
(spec §7.1, D16) runs in the same go2rtc stop, after GB's probes, so this task waits for Tasks 12a (the argv that
ships) and 12b (the tool). *(rev 5, review I1)* **And for Task 12c:** W-33 is merged to `origin/main` and `origin/main`
into this branch, so the check runs under W-33's ceiling (60 logins an hour) and not today's 3.

*(rev 5, review I1: the cost under W-33.)* 10 helper logins per camera from the laptop (5 switch on, 5 off), on top
of GB's probe login, inside W-33's ceiling: the laptop probe's state has no `limits.json`, so 60 an hour (Step 2
checks it). A K2 session takes about 25-30 s, so the 60-s spacing paces it: 10 sessions per camera in about 10-11
minutes, both cameras in parallel. With GB's two 3-minute probes and the stop, start and ledger reads, **go2rtc on the
hub is stopped for about 25 minutes**. Logins per camera at the camera: 12 (GB's 1, the check's 10, the hub helper's
1 at the start), 13 if that one is retried. The rev-4 paragraph below is the pre-W-33 cost, kept as the record.

~~*(rev 4)* **The K2 check's cost.**~~ 10 helper logins per camera from the laptop (5 switch on, 5 off), on top of GB's
probe login, paced by the budget as built: the tool runs this checkout's package with the laptop probe's state
directory, so `CAP_ATTEMPTS`, the 60-s spacing, the ladder and the latch apply unchanged, and GB's probe login counts
in the same hour. Read the cap the tool will use: `grep -E '^CAP_ATTEMPTS = [0-9]+$'
spike/ezviz/ezviz_source/constants.py`. With 11 attempts per camera the last one comes about `⌊10 / CAP⌋` hours after
the first: **about 3 h at CAP 3, about 1 h at CAP 10**, both cameras in parallel. go2rtc on the hub stays stopped for
all of it.

**One go2rtc stop for both cameras (A3 I2).** The 32c879e draft stopped and started go2rtc once per camera. Each start
logs in both helpers (preload), so that cost each camera 3 logins at the camera. Spec §7 does it with one stop: cam1,
then cam2, then one start. Logins per camera at the camera: the probe's 1 (from the laptop; it lands in the laptop's
probe state, not the hub ledger) and the helper's 1 when go2rtc starts again (in the hub ledger), so **2**; **3** only
if that helper login has to be retried.

- [ ] **Step 1: Ask on the item** (wishlist_report qa to joachim, one question): "Gate GB: a 3-minute counters-only
  capture of each camera's sound (no sound is kept), from the laptop. go2rtc is stopped on the hub once for both
  cameras, so **live view, detection and recording stop on both cameras for about 7-8 minutes**. It costs **2 logins
  per camera at the camera** (the laptop probe's, and the helper's when go2rtc starts again; 3 if that one has to be
  retried), inside the helper's hourly cap (today 3) *(rev 3, n1)*. The laptop probe's login also counts toward the
  camera's own lockout. 1) Go now (recommended) 2) Later."
  *(rev 4)* The question becomes: "Gate GB and the K2 check, from the laptop. GB: a 3-minute counters-only capture of
  each camera's sound (no sound is kept). The K2 check: 10 short helper sessions per camera with the new ffmpeg
  start-up option (5 with sound on, 5 off), to prove its 0.5-s probe reads the real cameras right; if any session
  fails, the option is dropped and nothing else changes. go2rtc is stopped on the hub once for both, so **live view,
  detection and recording stop on both cameras for about <T>** (<T> = about 3 h 15 min at the build's cap of <CAP>
  logins an hour; about 1 h 15 min at 10). It costs **12 logins per camera at the camera**: GB's 1 and the K2
  check's 10 from the laptop, paced by the helper's own budget, and the hub helper's 1 when go2rtc starts again (13
  if that one has to be retried). Every laptop login also counts toward the camera's own lockout. 1) Go now
  (recommended) 2) GB only now; the K2 check later, with its own stop (one more hub login per camera) 3) Later."
  With answer 2, Steps 5b-5c run later under their own go, with their own stop and start (Steps 3 and 6).
  *(rev 5, review I1, I8)* The question becomes: "Gate GB and the K2 check, from the laptop. GB: a 3-minute
  counters-only capture of each camera's sound (no sound is kept). The K2 check: 10 short helper sessions per camera
  with the new ffmpeg start-up option (5 with sound on, 5 off), to prove its 0.5-s probe reads the real cameras right;
  if any session fails, the option is dropped and nothing else changes. go2rtc is stopped on the hub once for both,
  so **live view, detection and recording stop on both cameras for about 25 minutes**. It costs **12 logins per
  camera at the camera**: GB's 1 and the K2 check's 10 from the laptop, and the hub helper's 1 when go2rtc starts
  again (13 if that one has to be retried), inside the helper's hourly ceiling of 60 (W-33). Every laptop login also
  counts toward the camera's own lockout. The deploy waits for the K2 check's verdict. 1) Go now (recommended) 2) GB
  only now; the K2 check later, with its own stop of about 15 minutes and one more hub login per camera 3) Later." 
- [ ] *(rev 5, review I1)* **Step 2 after Task 12c: read the ceiling, not a cap.** W-33 deleted `CAP_ATTEMPTS`, so
  the rev-3 `grep` below finds nothing; it is replaced by:
  `M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> bash tests/hub/ezviz-ledger.sh --since $(( $(date +%s) - 3600 ))`.
  Go on only with exit 0, no `latched=1`, a last line `limits logins_per_hour=<L> source=<file|default>` (not
  `invalid`), and, per camera, `L − attempts_since ≥ 1`. On the laptop: `bash tests/ezviz/probe-run.sh --status`
  shows `latched=0` for both cameras, and `$M7C_ENV_DIR/w23-probe-state/ezviz/limits.json` is absent (ceiling 60) or
  holds 12 or more (the K2 tool refuses under 12 before any login). Otherwise stop; nothing was touched.
- [ ] ~~**Step 2: Read the cap and the ledger first (A3 I2; rev 3, n1).**~~ *(rev 5: the pre-W-33 form, kept as the
  record.)* On the laptop, over the existing ssh master,
  read the deployed helper's cap, `CAP` (W-33 may raise it from today's 3 to 10, so it is read, never assumed):
  `M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> bash tests/hub/ssh-exec.sh exec "grep -E '^CAP_ATTEMPTS = [0-9]+$'
  /snap/frigate/current/opt/ezviz-py/lib/python3.12/site-packages/ezviz_source/constants.py"`,
  then the ledger:
  `M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> bash tests/hub/ezviz-ledger.sh --since $(( $(date +%s) - 3600 ))`.
  Go on only with exit 0, no `latched`, and, per camera, **`CAP − attempts in the hour ≥ 1`** (GB adds 1 ledger
  login per camera: the helper's at the start; the probe's is in the laptop's probe state) *(rev 3, n1)*. Otherwise
  stop; nothing was touched; report it on the item.
- [ ] **Step 2b (rev 5, review I2): take the suite lock once, before the stop.** The agent's shell calls do not keep
  a lock between them, so a holder process keeps it until Step 6 releases it:

```bash
L=/tmp/claude-1000/chim-suites.lock; H=/tmp/claude-1000/w25-gb-hold
rm -f "$H.held" "$H.release" "$H.pid"
setsid flock -w 600 "$L" sh -c 'touch "$1.held"; while [ ! -e "$1.release" ]; do sleep 2; done' _ "$H" \
  > /dev/null 2>&1 < /dev/null & echo $! > "$H.pid"
for _ in $(seq 310); do [ -e "$H.held" ] && break; sleep 2; done
[ -e "$H.held" ] && echo "lock held" || echo "lock NOT held: stop, nothing touched"
```

  At most 10 minutes of waiting for another suite, before anything on the hub is touched. If the lock is not held,
  `touch "$H.release"` (a holder that gets the lock later ends at once; one that never does gives up after 600 s)
  and report; nothing was touched. Releasing is always the file, never a kill: `flock` hands its lock fd to the `sh`
  it runs, so killing `flock`'s PID alone would leave the lock held. While it is held, every
  laptop command of Steps 3-6 runs without its own `flock` (GB's `probe-run.sh`, the K2 tool).
- [ ] **Step 3: One stop:** `sudo snap stop frigate.go2rtc` on the hub (the W-23 make-config ezviz step's procedure).
- [ ] **Step 4: cam1:** `PROBE_AUDIO=1 bash tests/ezviz/probe-run.sh cam1 3 extend`. Check the pass list (spec §7):
  `bad.shape == 0`, `desc43.len >= 10`, one rate/ch, `steps.other` only as counted re-bases, `decode.errors == 0`,
  `decode.s` within 1 % of the session, `desc43_before_idr == 1`. A line with `end=auth_fail`, or any miss: do not
  probe cam2; go to Step 6.
- [ ] **Step 5: cam2, only if cam1 passed:** `PROBE_AUDIO=1 bash tests/ezviz/probe-run.sh cam2 3 extend`, the same
  pass list.
- [ ] **Step 5b (rev 4, spec §7.1): the K2 check, only if GB passed on both cameras.** go2rtc on the hub is still
  stopped. Both cameras in parallel, each switch-on first. ~~The tool takes the suite lock
  (`/tmp/claude-1000/chim-suites.lock`, `flock -w 3600`) **per session**, around the part that runs the snap's go2rtc
  and ffmpeg, and never while it waits for the budget, so a 3-hour check does not hold the lock for 3 hours:~~
  *(rev 5, review I2)* The suite lock is Step 2b's hold; the tool takes none, so no other suite can run in between and
  lengthen the outage. Each run prints its ceiling first (`ceiling logins_per_hour=60 source=default`):

```bash
SIL1=<cam1's GB line's desc43_before_idr, 0 or 1>      # 0: audio=silent is allowed for that camera (spec §7.1)
SIL2=<cam2's GB line's desc43_before_idr, 0 or 1>
k2() { bash tests/ezviz/k2-check.sh "$1" on 5 "$2" && bash tests/ezviz/k2-check.sh "$1" off 5 "$2"; }
k2 cam1 "$([ "$SIL1" = 0 ] && echo silent-ok || echo strict)" > /tmp/claude-1000/k2.cam1.out 2>&1 &
k2 cam2 "$([ "$SIL2" = 0 ] && echo silent-ok || echo strict)" > /tmp/claude-1000/k2.cam2.out 2>&1 &
wait
```
  Each run prints one `k2-check <cam> s<k>/5 switch=<on|off> … ok|FAIL …` line per session and a last
  `k2-check <cam>: PASS|FAIL switch=<on|off> sessions=5 ok=<k>` line; exit 0 only on PASS, 77 on an `auth_fail` (stop
  at once, as m1), 3 when the camera is latched (no login is tried). The tool waits for the budget itself
  (`policy.decide`), so no attempt is ever refused at the camera's door. A `FAIL` in the switch-on run skips that
  camera's switch-off run (`&&`): the verdict is already K2's drop.
- [ ] **Step 5c (rev 4): the K2 verdict.** PASS on all four runs (2 cameras × on/off, 20 sessions): K2 stays.
  Anything else: **drop K2** after Step 6: in `spike/ezviz/ezviz_source/output.py`, `ANALYZE = []`; in
  `tests/ezviz/test_output.py`, the two `"-analyzeduration", "500000"` pairs out of `test_argv_rtp` and `SWITCH_ON`,
  and `test_k2_is_one_line`'s first assert becomes `self.assertEqual(output.ANALYZE, [])` *(rev 5, review I5: its
  slice follows `len(output.ANALYZE)` since Task 12a, so its loop holds for `[]` too; the review's run of the rev-4
  drop went red on `['-loglevel', 'error'] != []`)*; run `test_output.py` and `test_helper_w25.py`, then Task
  11's whole script under the lock (D15's bounds unchanged: findings R7's switch-on runs without K2 measured 16.0 s
  and 7.5 s, inside them); commit `fix(ezviz): drop K2, the real cameras failed its check (W-25 spec D16)`. Write
  the session lines (they hold no address, serial, login or payload: canary grep) into `docs/w25-findings.md` under
  "GB: the K2 check" in either case.
- [ ] **Step 6: One start:** `sudo snap start frigate.go2rtc`, in every case, also after a miss in Step 4 or 5
  *(rev 4: and after Step 5b, whatever its verdict; if Step 5b must be cut short, stop the tool with SIGTERM by its
  PID, which ends the open session with `stop`, then start go2rtc)*. *(rev 5, review I2)* After the start, release
  Step 2b's hold: `touch "$H.release"`, and check that the holder's PID has exited. Then
  read the ledger again as in Step 2 and see one new `attempt` and `login_ok` per camera. Any miss in Step 4 or 5:
  STOP, write it in `docs/w25-findings.md`, report it on the item; the spec comes back to review.
- [ ] **Step 7: Record** both output lines (they hold no address or id; check with the canary grep) in
  `docs/w25-findings.md` under "GB", with the `chosen:` values and the `idr` interval (A3 m14); commit
  `docs: W-25 gate GB on both cameras (counters only)`. *(rev 4)* The K2 check's session lines and its verdict go
  under "GB: the K2 check" in the same commit (the K2 drop, if any, is Step 5c's own commit).

Tasks 5-13 do not wait for GB: they build on the expected 16000/1 and `"arrival"`; Task 15 sets the constants from
GB and re-runs what depends on them.

---

### Task 5: `AudioClock` (§5.2, D4)

**Files:**
- Create: `spike/ezviz/ezviz_source/audio.py`
- Modify: `spike/ezviz/ezviz_source/constants.py`
- Test: `tests/ezviz/test_audio.py`

**Interfaces:**
- Produces in `constants.py` (each with a comment `# gate GB (Task 15)`): `AUDIO_RATE = 16000`, `AUDIO_CHANNELS = 1`,
  `AUDIO_CLOCK = "arrival"`, `AUDIO_BITRATE = 32000`, and `AUDIO_GAP_S = 1.0` (spec §5.5).
- Produces in `audio.py`:
  - `class AudioClock(rate: int, mode: str)`; `mode` in `("shared", "arrival")`, else `ValueError`.
  - `anchor(self, video_pts: int, video_rtp: int, video_t: float, audio_rtp: int, now: float) -> None` — sets
    the next frame's PTS: `"arrival"`: `video_pts + round((now - video_t) * 90000)`; `"shared"`:
    `video_pts + (max(d, 0) + 4) // 8 - (max(-d, 0) + 4) // 8` with
    `d = ((45 * audio_rtp - 8 * video_rtp + 2**31) % 2**32) - 2**31` (the library's `shared_rtp_clock_offsets`,
    `rtp_timing.py:142-168`, its rounding exactly: both of its offsets are 90 kHz ticks; dry-run: `(0, 160)` →
    `(0, 900)`, `(5, 2**32 - 100)` → `(568, 0)`); when `abs(d) > 720000`, that anchor falls back to
    `"arrival"` and `fallbacks += 1` *(plan's call: the library raises; a session must not end for audio, D6)*.
  - `pts(self, audio_rtp: int) -> int | None` — the frame's 90 kHz PTS. Before any anchor: `None`. The anchored
    frame itself and a repeated timestamp (step 0) return the current PTS unchanged, with no re-base (the track then
    drops the repeat as `late`; A3 I4 dry run). A step `(audio_rtp - last) % 2**32` is accepted when it is a whole number of frames within `rate // 1000` samples
    (the library's `_aac_timestamp_delta_is_supported` with jitter) and at most `SOCKET_TIMEOUT_S * rate`;
    the PTS then advances by `round(step * 90000 / rate)`. Anything else: `rebases += 1`, the PTS advances by one
    frame (1024 samples) and `needs_anchor` becomes True (the caller re-anchors at the next frame).
  - `shift(self, ticks: int) -> None` — moves the current PTS forward (the track's m5 snap, Task 6).
  - attributes: `rebases`, `fallbacks`, `needs_anchor`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/ezviz/test_audio.py (head; dry-run on a prototype of audio.py, 2026-12-09: 17 tests with Task 6, OK)
import _path  # noqa: F401
import unittest

from ezviz_source import aac, audio

FRAME = 5760                                           # 1024 samples at 16 kHz, in 90 kHz ticks


class Clk:
    def __init__(self, t=100.0):
        self.t = t

    def __call__(self):
        return self.t


def make_track_clock(clock="arrival"):
    clk = Clk()
    return audio.AudioTrack(16000, 1, clock, 1.0, now=clk), clk


class Clock(unittest.TestCase):
    def test_steps_of_one_frame(self):
        c = audio.AudioClock(16000, "arrival")
        c.anchor(video_pts=900000, video_rtp=0, video_t=10.0, audio_rtp=5000, now=10.0)
        self.assertEqual([c.pts(5000 + k * 1024) for k in range(3)], [900000, 905760, 911520])

    def test_jitter_within_one_ms_is_a_step(self):
        c = audio.AudioClock(16000, "arrival")
        c.anchor(900000, 0, 10.0, 0, 10.0)
        c.pts(0)
        self.assertEqual(c.pts(1024 + 16), 900000 + round(1040 * 90000 / 16000))
        self.assertEqual(c.rebases, 0)

    def test_two_frames_missing_is_a_step(self):
        c = audio.AudioClock(16000, "arrival"); c.anchor(0, 0, 0.0, 0, 0.0); c.pts(0)
        self.assertEqual(c.pts(3 * 1024), 3 * FRAME)

    def test_jump_rebases_with_continuity(self):
        c = audio.AudioClock(16000, "arrival"); c.anchor(0, 0, 0.0, 0, 0.0); c.pts(0)
        self.assertEqual(c.pts(0x7000_0000), FRAME)
        self.assertEqual((c.rebases, c.needs_anchor), (1, True))

    def test_wrap_is_a_step(self):
        c = audio.AudioClock(16000, "arrival"); c.anchor(0, 0, 0.0, 2**32 - 512, 0.0); c.pts(2**32 - 512)
        self.assertEqual(c.pts(512), FRAME)

    def test_a_repeated_timestamp_keeps_the_pts(self):           # the track drops it as late
        c = audio.AudioClock(16000, "arrival"); c.anchor(0, 0, 0.0, 0, 0.0); c.pts(0); c.pts(1024)
        self.assertEqual((c.pts(1024), c.rebases), (FRAME, 0))

    def test_arrival_anchor(self):
        c = audio.AudioClock(16000, "arrival")
        c.anchor(video_pts=1_000_000, video_rtp=123, video_t=50.0, audio_rtp=7, now=50.02)
        self.assertEqual(c.pts(7), 1_000_000 + 1800)

    def test_shared_anchor_uses_the_library_arithmetic(self):
        from pyezvizapi.streaming.media.rtp_timing import shared_rtp_clock_offsets
        for v, a in ((90000, 16000), (2**32 - 3600, 2**32 - 640), (5, 2**32 - 100), (180000, 32000 + 160), (0, 160)):
            c = audio.AudioClock(16000, "shared")
            c.anchor(video_pts=10**7, video_rtp=v, video_t=0.0, audio_rtp=a, now=99.0)
            vo, ao = shared_rtp_clock_offsets(v, a, 16000)
            self.assertEqual(c.pts(a), 10**7 + ao - vo, (v, a))

    def test_shared_out_of_bound_falls_back(self):
        c = audio.AudioClock(16000, "shared")
        c.anchor(video_pts=0, video_rtp=0, video_t=1.0, audio_rtp=10**9, now=1.5)
        self.assertEqual((c.pts(10**9), c.fallbacks), (45000, 1))
```

- [ ] **Step 2: Run, see them fail** — `No module named 'ezviz_source.audio'`.
- [ ] **Step 3: Implement** the class to those signatures; the constants.
- [ ] **Step 4: Run, see them pass.**
- [ ] **Step 5: Mutants** (dry-run 2026-12-09 on the prototype, each caught): the arrival anchor one frame late
  (`+ 5760` on the `"arrival"` base) → `test_arrival_anchor`, `test_steps_of_one_frame` and six more `Clock` tests
  fail; the shared anchor one frame late → `test_shared_anchor_uses_the_library_arithmetic` fails ~~(S2 catches either
  end to end in Task 11)~~ *(rev 6a, c2: these unit tests catch a one-frame anchor error; S2 does not, since one frame
  lands inside its 100-ms bound; findings R9, spec §8)*.
- [ ] **Step 6: Commit** — `feat(ezviz): AudioClock (W-25 spec 5.2, D4)`.

---

### Task 6: `AudioTrack`: the D5′ session rule and silence (§5.5)

**Files:**
- Modify: `spike/ezviz/ezviz_source/audio.py`, `spike/ezviz/ezviz_source/aac.py` (`SILENT_AU`)
- Test: `tests/ezviz/test_audio.py`, `tests/ezviz/test_aac.py`

**Interfaces:**
- Consumes: `AudioClock`, `aac.adts_header`, `constants.AUDIO_RATE/AUDIO_CHANNELS/AUDIO_CLOCK/AUDIO_GAP_S`.
- Produces:
  - `aac.SILENT_AU: dict[tuple[int, int], bytes]` — `{(16000, 1): bytes.fromhex("01182007")}`, the raw AU (no
    ADTS header) of one AAC-LC frame of digital silence at 16 kHz mono (generation and pin below).
  - `class AudioTrack(rate=C.AUDIO_RATE, channels=C.AUDIO_CHANNELS, clock=C.AUDIO_CLOCK, gap_s=C.AUDIO_GAP_S,
    now=time.monotonic)`; `KeyError` at construction when `(rate, channels)` has no `SILENT_AU`.
  - `start(self, meta, pts: int) -> str` — called at the first IDR with **that IDR's PTS** (A3 I4: the silent
    track starts there); returns and keeps `status`: `"on"` when `meta == (rate, channels)`, else `"silent"`.
  - `on_meta(self, meta) -> None` — a later 0x43: `silent → on` when it matches (counted `late_meta`); an `on`
    track whose 0x43 changes after real audio began becomes `silent` for the session (`drops["mutation"] += 1`).
  - `on_video(self, pts: int, rtp_ts: int, rebased: bool) -> list[tuple[bytes, int]]` — after each access unit
    written: records the latest video (pts, rtp, now); returns the silence to write, as `(adts_frame, pts)`, one frame (`1024 × 90000 / rate` ticks; 5760 at
    16 kHz) apart, **up to and including `pts`**, when (a) no real frame has come since `start` (the first silent
    frame is at `start`'s PTS, A3 I4), or (b) the last real frame is older than `gap_s` (the fill then continues one
    frame after the last audio PTS, and `gaps += 1` once per gap); marks `needs_anchor` after a fill.
  - `on_audio(self, au: bytes, rtp_ts: int) -> list[tuple[bytes, int]]` — `[]` and `drops["nometa"] += 1` unless `status == "on"` (spec §5.1 `nometa`); anchors
    (on the first frame, after a re-base or a fill) against the latest video; `[(adts_header + au, pts)]`.
    **A3 m5:** a frame whose PTS is `< last_audio_pts + one frame` would overlap the last frame written (real or
    silent). Right after a re-anchor the anchor is snapped forward to `last_audio_pts + one frame` with
    `clock.shift()` (counted in `rebases`); otherwise the frame is dropped, `[]`, `drops["late"] += 1`.
  - `counters(self) -> dict` — `frames`, `silent`, `gaps`, `drops` (dict), `rebases` (the clock's plus the m5
    snaps), `late_meta`, `skew_ms`
    (`(last_audio_pts - last_video_pts) / 90`, rounded).

- [ ] **Step 1: Generate and pin the silent frame** (under the lock, the snap's ffmpeg via `fixtures.real_ffmpeg()`):

```bash
FF=<the snap's ffmpeg>
"$FF" -v error -f lavfi -i anullsrc=r=16000:cl=mono -t 2 -c:a aac -b:a 32k -f adts /tmp/claude-1000/.../silence.aac
python3 - <<'EOF'      # print the 10th ADTS frame's AU (past the encoder's priming frames) as hex
d = open("/tmp/claude-1000/.../silence.aac", "rb").read(); o = 0; frames = []
while o < len(d):
    n = ((d[o+3] & 3) << 11) | (d[o+4] << 3) | (d[o+5] >> 5); frames.append(d[o+7:o+n]); o += n
print(frames[10].hex())
EOF
```

Put the hex in `SILENT_AU`. Dry run, 2026-12-09, snap ffmpeg n8.1.1: 33 frames of 4 or 21 bytes; every frame from the
4th on is the same 4 bytes, `01182007`. 50 of them, behind `adts_header(4, 16000, 1)` (equal to the library's
`_aac_adts_header(4, 16000, 1)`), decode to 51200 samples, all 0. If the build's ffmpeg gives other bytes, use them:
the decode test below is what pins the frame. The laptop has no ffmpeg on PATH, so CI's apt ffmpeg 8.0.1 decoding it
is not dry-run (m8).

- [ ] **Step 2: Write the failing tests**

```python
class Silent(unittest.TestCase):          # in test_aac.py
    def test_pinned_frame_decodes_as_silence(self):
        ff = fixtures.real_ffmpeg()
        au = aac.SILENT_AU[(16000, 1)]
        adts = (aac.adts_header(len(au), 16000, 1) + au) * 50
        p = subprocess.run([ff, "-v", "error", "-f", "aac", "-i", "pipe:0", "-f", "s16le", "-ac", "1", "-"],
                           input=adts, capture_output=True, timeout=30)
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        self.assertEqual(len(p.stdout), 50 * 1024 * 2)
        self.assertEqual(max(abs(int.from_bytes(p.stdout[i:i + 2], "little", signed=True))
                             for i in range(0, len(p.stdout), 2)), 0)


# test_audio.py, module level, added in this task (aac.SILENT_AU exists from Step 3 on):
SILENT_ADTS = aac.adts_header(4, 16000, 1) + aac.SILENT_AU[(16000, 1)]


class Track(unittest.TestCase):           # in test_audio.py (A3 I4, m5: verbatim from the dry run)
    def test_on_when_meta_matches_at_the_first_idr(self):
        t, _ = make_track_clock()
        self.assertEqual(t.start((16000, 1), 90000), "on")

    def test_late_or_other_0x43_is_silent_same_track(self):     # Review Focus 1
        for meta in (None, (8000, 1), (16000, 2)):
            t, _ = make_track_clock()
            self.assertEqual(t.start(meta, 90000), "silent")
            self.assertEqual(t.on_video(pts=90000, rtp_ts=0, rebased=False), [(SILENT_ADTS, 90000)])
            self.assertEqual(t.on_audio(b"\x01" * 9, 0), [])
            self.assertEqual(t.counters()["drops"], {"nometa": 1})

    def test_late_matching_meta_turns_on(self):
        t, _ = make_track_clock()
        t.start(None, 0)
        t.on_meta((16000, 1))
        self.assertEqual((t.status, t.counters()["late_meta"]), ("on", 1))

    def test_mutation_after_real_audio_is_silent_for_the_session(self):
        t, _ = make_track_clock()
        t.start((16000, 1), 0); t.on_video(0, 0, False); t.on_audio(b"\x01", 0)
        t.on_meta((8000, 1)); t.on_meta((16000, 1))
        self.assertEqual((t.status, t.counters()["drops"]["mutation"]), ("silent", 1))

    def test_silence_from_the_first_idr_until_real_audio(self):   # A3 I4: the silent track starts at the IDR's PTS
        t, _ = make_track_clock()
        t.start((16000, 1), 90000)
        self.assertEqual([p for _, p in t.on_video(90000, 0, False)], [90000])
        self.assertEqual([p for _, p in t.on_video(113040, 2070, False)], [95760, 101520, 107280, 113040])
        self.assertEqual(t.on_video(116000, 2340, False), [])                  # never past the latest video PTS

    def test_first_real_frame_after_silence_snaps_forward(self):   # A3 m5: no overlap with the last silent frame
        t, clk = make_track_clock()
        t.start((16000, 1), 90000)
        t.on_video(90000, 0, False)                                            # silent frame at 90000
        self.assertEqual(t.on_audio(b"\x01", 1000), [(aac.adts_header(1, 16000, 1) + b"\x01", 90000 + FRAME)])
        clk.t += 0.064
        self.assertEqual([p for _, p in t.on_audio(b"\x02", 2024)], [90000 + 2 * FRAME])
        self.assertEqual(t.counters()["rebases"], 1)

    def test_long_gap_fills_without_backlog(self):              # Review Focus 2
        t, clk = make_track_clock()
        t.start((16000, 1), 0); t.on_video(0, 0, False); t.on_audio(b"\x01", 0)
        for k in range(1, 25 * 120 + 1):                         # 120 s of video, no audio after the first frame
            clk.t += 0.04
            t.on_video(k * 3600, k * 3600, False)
        c = t.counters()
        self.assertAlmostEqual(c["silent"], 120 * 16000 / 1024, delta=20)
        self.assertEqual(c["gaps"], 1)
        self.assertLessEqual(abs(c["skew_ms"]), 64)

    def test_never_backwards(self):                             # Review Focus 4
        t, clk = make_track_clock()
        t.start((16000, 1), 90000); t.on_video(90000, 0, False)
        first = t.on_audio(b"\x01", 1000)
        self.assertEqual(t.on_audio(b"\x02", 1000), [])          # the same timestamp again: late, dropped
        clk.t -= 0.5                                             # an arrival anchor that would land 0.5 s earlier
        t.on_video(90000, 0, True)                               # a video re-base: the audio re-anchors
        again = t.on_audio(b"\x03", 99999)
        self.assertGreater(again[0][1], first[0][1])
        self.assertEqual(t.counters()["drops"]["late"], 1)
```

(`Clk`, `make_track_clock()` and `FRAME` are the helpers at the head of `test_audio.py`, Task 5.)

- [ ] **Step 3: Run, see them fail.** **Step 4: Implement to pass.**
- [ ] **Step 5: Mutants** (dry-run 2026-12-09 on the prototype, `t56-mutants.sh` in the scratchpad; each caught,
  baseline and restored `Ran 17 tests … OK`):

| Mutant | Tests that fail |
|---|---|
| no silence fill (`on_video`'s loop never runs) | `test_late_or_other_0x43_is_silent_same_track`, `test_silence_from_the_first_idr_until_real_audio`, `test_long_gap_fills_without_backlog`, `test_first_real_frame_after_silence_snaps_forward` |
| no backwards guard | `test_never_backwards`, `test_first_real_frame_after_silence_snaps_forward` |
| the 32c879e guard (`pts <= last`, no snap) (A3 m5) | `test_never_backwards`, `test_first_real_frame_after_silence_snaps_forward` |
| `start()` returns `"on"` for any meta | `test_late_or_other_0x43_is_silent_same_track`, `test_late_matching_meta_turns_on` |
| the silent track starts one frame after the IDR (A3 I4) | `test_late_or_other_0x43_is_silent_same_track`, `test_silence_from_the_first_idr_until_real_audio`, `test_first_real_frame_after_silence_snaps_forward` |
- [ ] **Step 6: Commit** — `feat(ezviz): AudioTrack, D5' session rule and silence fill (W-25 spec 5.5)`.

---

### Task 7: `TsMuxer`: the audio PID (§5.3)

**Files:** Modify `spike/ezviz/ezviz_source/mpegts.py`; Test `tests/ezviz/test_mpegts.py`.

**Interfaces:**
- Produces: `AUDIO_PID = 0x0101`, `STREAM_TYPE_ADTS = 0x0F`, `PMT_AV` (the PMT with HEVC on 0x0100 then ADTS on
  0x0101, PCR on 0x0100), `TsMuxer(audio: bool = False)` (the PMT written in front of every IDR is `PMT_AV` when
  `audio`, else today's `PMT`, byte for byte), `TsMuxer.mux_audio(self, adts: bytes, pts: int) -> bytes` (one PES,
  stream id 0xC0, PTS only, `PES_packet_length` set when it fits 16 bits, stuffing in the last TS packet's adaptation
  field, continuity counter per PID; no PCR).

- [ ] **Step 1: Failing tests** (A3 m2: as code; dry-run 2026-12-09 on a prototype of the muxer, `Ran 4 tests … OK`,
  the PMT mutant caught). First the fixture (A3 I5): the laptop has no ffprobe on PATH and `real_ffmpeg()` unsquashes
  only `ffmpeg`, so `fixtures.py` gets its sibling (CI: apt's `/usr/bin/ffprobe`):

```python
# tests/ezviz/fixtures.py (A3 I5)
def real_ffprobe() -> str:
    """$W23_REAL_FFPROBE, else the snap's ffprobe (n8.1.1) unsquashed from the local amd64 snap file, else PATH, else
    skip (W-25 A3 I5: the laptop has no ffprobe on PATH; CI has apt's /usr/bin/ffprobe)."""
    if "fp" in _TOOLS and not os.access(_TOOLS["fp"], os.X_OK): del _TOOLS["fp"]
    if "fp" in _TOOLS:
        return _TOOLS["fp"]
    env = os.environ.get("W23_REAL_FFPROBE")
    if env and os.access(env, os.X_OK):
        _TOOLS["fp"] = env
    elif SNAP_FILE.is_file() and shutil.which("unsquashfs"):
        d = tempfile.mkdtemp(prefix="w25-ffprobe-")
        atexit.register(shutil.rmtree, d, True)
        subprocess.run(["unsquashfs", "-q", "-n", "-d", d + "/r", str(SNAP_FILE), "usr/lib/ffmpeg/8.0/bin/ffprobe"],
                       capture_output=True, timeout=600)
        fp = d + "/r/usr/lib/ffmpeg/8.0/bin/ffprobe"
        if os.access(fp, os.X_OK):
            _TOOLS["fp"] = fp
    if "fp" not in _TOOLS and shutil.which("ffprobe"):
        _TOOLS["fp"] = shutil.which("ffprobe")
    if "fp" not in _TOOLS:
        raise unittest.SkipTest("no real ffprobe: set W23_REAL_FFPROBE, provide the amd64 snap file, or install ffmpeg")
    return _TOOLS["fp"]
```

Then in `tests/ezviz/test_mpegts.py` (its own `packets()`/`section()` parsers; `IDR` from the same file):

```python
# the file already imports subprocess, fixtures, mpegts and TsMuxer; IDR, packets and section are its own

SILENT = bytes.fromhex("fff16040017ffc") + bytes.fromhex("01182007")    # adts_header(4, 16000, 1) + the silent AU
PMT_TODAY = bytes.fromhex("02b0120001c10000e100f00024e100f0002f006ee7")  # mpegts.PMT on origin/main 05323ac


def pmt_entries(ts: bytes):
    for p in packets(ts):
        if p["pid"] == mpegts.PMT_PID and p["pusi"]:
            sec = section(p)
            self_crc_ok = mpegts.crc32_mpeg2(sec) == 0
            pcr_pid = ((sec[8] & 0x1F) << 8) | sec[9]
            pil = ((sec[10] & 0x0F) << 8) | sec[11]
            body, out = sec[12 + pil:-4], []
            while body:
                out.append((body[0], ((body[1] & 0x1F) << 8) | body[2]))
                body = body[5 + (((body[3] & 0x0F) << 8) | body[4]):]
            return out, pcr_pid, self_crc_ok
    raise AssertionError("no PMT")


def audio_pes(ts: bytes):
    out, cur, ccs = [], None, []
    for p in packets(ts):
        if p["pid"] != mpegts.AUDIO_PID:
            continue
        ccs.append(p["cc"])
        if p["pusi"]:
            cur = bytearray(p["payload"])
            out.append(cur)
        else:
            cur += p["payload"]
    res = []
    for d in map(bytes, out):
        assert d[:4] == b"\x00\x00\x01\xC0", d[:4]
        assert int.from_bytes(d[4:6], "big") == len(d) - 6                 # PES_packet_length is set
        assert d[7] & 0xC0 == 0x80                                          # PTS only
        b = d[9:14]
        res.append({"pts": ((b[0] >> 1) & 7) << 30 | b[1] << 22 | (b[2] >> 1) << 15 | b[3] << 7 | b[4] >> 1,
                    "es": d[9 + d[8]:]})
    return res, ccs


class AudioPid(unittest.TestCase):
    def test_pmt_without_audio_is_todays_bytes(self):
        ts = TsMuxer().mux(IDR(100), 0, True)
        self.assertIn(PMT_TODAY, ts)
        self.assertEqual(pmt_entries(ts)[0], [(0x24, 0x0100)])

    def test_pmt_with_audio_lists_both(self):
        entries, pcr_pid, crc_ok = pmt_entries(TsMuxer(audio=True).mux(IDR(100), 0, True))
        self.assertEqual(entries, [(0x24, 0x0100), (0x0F, 0x0101)])
        self.assertEqual((pcr_pid, crc_ok), (0x0100, True))

    def test_audio_pes(self):
        m = TsMuxer(audio=True)
        ts = m.mux_audio(SILENT, 5760) + m.mux_audio(SILENT, 11520) + m.mux_audio(bytes(400), 17280)
        pes, ccs = audio_pes(ts)
        self.assertEqual([e["pts"] for e in pes], [5760, 11520, 17280])
        self.assertEqual([e["es"] for e in pes], [SILENT, SILENT, bytes(400)])
        self.assertEqual(ccs, [0, 1, 2, 3, 4])                              # 400 + 14 bytes of PES: three packets
        self.assertFalse(any(p["af"][:1] and p["af"][0] & 0x10 for p in packets(ts)))   # no PCR flag on audio

    def test_ffprobe_sees_hevc_and_aac(self):
        fp = fixtures.real_ffprobe()
        tmp = fixtures.tmpdir(self)
        es = (tmp / "clip.hevc")
        fixtures.make_es(fixtures.real_ffmpeg(), es, 2)
        aus = [a for a in es.read_bytes().split(b"\x00\x00\x00\x01") if a]
        m, out = TsMuxer(audio=True), bytearray()
        for k, a in enumerate(aus):
            out += m.mux(b"\x00\x00\x00\x01" + a, 90000 + k * 3600, k == 0)
            out += m.mux_audio(SILENT, 90000 + k * 3600)
        (tmp / "av.ts").write_bytes(bytes(out))
        p = subprocess.run([fp, "-v", "error", "-show_entries", "stream=codec_name,sample_rate,channels", "-of",
                            "csv=p=0", str(tmp / "av.ts")], capture_output=True, text=True, timeout=60)
        self.assertEqual(sorted(set(p.stdout.split())), ["aac,16000,1", "hevc"])   # ffprobe lists program streams too
```

- [ ] **Step 2: See them fail. Step 3: Implement. Step 4: See them pass, and the whole `test_mpegts.py` and
  `test_output.py` unchanged.**
- [ ] **Step 5: Mutant:** `PMT_AV` used when `audio=False` → `test_pmt_without_audio_is_todays_bytes` fails (m5;
  dry-run: caught).
- [ ] **Step 6: Commit** — `feat(ezviz): TsMuxer audio PID 0x0101 (W-25 spec 5.3)`.

---

### Task 8: `Output`: the switch-on argv, `write_audio` (§5.4, D7, D13′, I1)

**Files:** Modify `spike/ezviz/ezviz_source/output.py`; Test `tests/ezviz/test_output.py`.

**Interfaces:**
- Produces:
  - `child_argv(ffmpeg, url, mode, audio: bool = False) -> list` — `audio=False`: today's list, unchanged. `audio=True`
    (mode `"rtp"` only; `"wallclock"` with audio raises `ValueError`): `[ffmpeg, "-hide_banner", "-loglevel", "error",
    "-f", "mpegts", "-i", "pipe:0", "-map", "0:v", "-map", "0:a?", "-c:v", "copy", "-c:a", "aac", "-b:a",
    str(C.AUDIO_BITRATE), "-ar", str(C.AUDIO_RATE), "-ac", str(C.AUDIO_CHANNELS), "-max_interleave_delta", "500000",
    "-f", "rtsp", "-rtsp_transport", "tcp", url]`.
  - `Output(ffmpeg, url, *, mode=TIMESTAMP_MODE, now=time.monotonic, audio: AudioTrack | None = None)` — with a
    track: `TsMuxer(audio=True)`; at the first IDR, `audio.start(self.meta, pts)` with that IDR's PTS (A3 I4;
    `self.meta` is set by `audio_meta()`);
    after each access unit, the frames of `audio.on_video(pts, ts, rebased)` are written through `mux_audio`.
  - `audio_meta(self, meta) -> None` — before the first IDR it only stores `meta`; after, it calls `audio.on_meta`.
  - `write_audio(self, au: bytes, rtp_ts: int) -> None` — nothing before the first IDR; else the frames of
    `audio.on_audio` through `mux_audio`.
  - `_write(self, data: bytes) -> None` — the existing non-blocking loop with the `OUTPUT_STALL_S` deadline, moved
    out of `write_au` and used by both.
  - `audio_status` property (`"off"` without a track, else the track's status after the first IDR).

- [ ] **Step 1: Failing tests** (A3 m2: as code). `test_argv_rtp` stays as it is (switch off, byte for byte). New,
  in `tests/ezviz/test_output.py`, which imports `audio_pes` and `pmt_entries` from `test_mpegts` (Task 7) and
  `fakecam`, `socket`, `subprocess`. Dry-run 2026-12-09 against a prototype of Tasks 5-8 under the suite lock:
  `Ran 23 tests … OK` (with the existing `OutputTest` tests), the stall test included; the `0.5s` mutant failed the
  three argv tests. **A3 m11:** the real-ffmpeg run pushes to an **ffmpeg RTSP listener**, not to go2rtc as spec §8
  words it: CI has no go2rtc. Task 11 S1 runs the same argv through go2rtc 1.9.14, with the `0.5s` mutant. The
  listener needs `-listen_timeout 30`: without it ffmpeg n8.1.1 refuses its own default (`Value -1000.000000 for
  parameter 'listen_timeout' out of range`, exit 222), the pusher gets `Connection refused` and exits 145 (dry run).

```python
IDR, TRAIL = b"\x00\x00\x00\x01\x26\x01\x80abc", b"\x00\x00\x00\x01\x02\x01\x80de"
URL = "rtsp://127.0.0.1:8554/x"
SWITCH_ON = ["/f", "-hide_banner", "-loglevel", "error", "-f", "mpegts", "-i", "pipe:0", "-map", "0:v", "-map",
             "0:a?", "-c:v", "copy", "-c:a", "aac", "-b:a", "32000", "-ar", "16000", "-ac", "1",
             "-max_interleave_delta", "500000", "-f", "rtsp", "-rtsp_transport", "tcp", URL]


def track():
    return audio.AudioTrack(16000, 1, "arrival", 1.0)


class AudioOutput(OutputTest):
    def test_argv_rtp_audio(self):                                          # spec 5.4, D7, D13'
        self.assertEqual(output.child_argv("/f", URL, "rtp", audio=True), SWITCH_ON)

    def test_argv_never_spells_interleave_in_seconds(self):                 # spec I1, findings R5
        self.assertNotIn("0.5s", output.child_argv("/f", URL, "rtp", audio=True))

    def test_audio_needs_rtp_mode(self):
        with self.assertRaises(ValueError):
            output.child_argv("/f", URL, "wallclock", audio=True)

    def test_switch_off_is_todays_stream(self):                             # spec 5.4, S3(e)
        o = self.make(mode="rtp")
        got = self.capture(o)
        o.audio_meta((16000, 1))
        o.write_au(IDR, True, 0)
        o.write_audio(b"\x01" * 9, 0)
        ts = b"".join(got)
        self.assertIn(mpegts.PMT, ts)
        self.assertEqual(audio_pes(ts)[0], [])
        self.assertEqual(o.audio_status, "off")

    def test_audio_written_after_first_idr_only(self):
        o = self.make(mode="rtp", audio=track())
        got = self.capture(o)
        o.audio_meta((16000, 1))
        o.write_audio(b"\x01" * 9, 0)                                        # before the first IDR: nothing
        self.assertEqual(got, [])
        o.write_au(IDR, True, 90000)
        ts = b"".join(got)
        self.assertEqual(pmt_entries(ts)[0], [(0x24, 0x0100), (0x0F, 0x0101)])
        self.assertEqual([e["pts"] for e in audio_pes(ts)[0]], [90000])      # silence from the IDR's PTS (A3 I4)
        o.write_audio(b"\x01" * 9, 16000)
        self.assertEqual([e["pts"] for e in audio_pes(b"".join(got))[0]], [90000, 95760])   # snapped (A3 m5)
        self.assertEqual(o.audio_status, "on")

    def test_silence_follows_each_au(self):                                  # no 0x43: audio=silent, same track
        o = self.make(mode="rtp", audio=track())
        got = self.capture(o)
        o.write_au(IDR, True, 0)
        for k in range(1, 26):
            o.write_au(TRAIL, False, k * 3600)
        self.assertEqual([e["pts"] for e in audio_pes(b"".join(got))[0]], [k * 5760 for k in range(16)])
        self.assertEqual(o.audio_status, "silent")

    def test_audio_write_stall_raises_output_stalled(self):                  # Review Focus 5
        ready = Path(self.tmp) / "ff.ready"
        o = self.make(fixtures.fake_ffmpeg(self.tmp, pipe_sz=4096, ready=ready, stop_read_after_s=0), mode="rtp",
                      audio=track())
        end = time.monotonic() + 10
        while not ready.exists():
            self.assertLess(time.monotonic(), end, "the fake ffmpeg never became ready")
            time.sleep(0.02)
        o.audio_meta((16000, 1))
        o.write_au(IDR, True, 0)
        res = {}

        def run():
            t0 = time.monotonic()
            try:
                o.write_audio(bytes(8000), 1024)                              # one ~8.4 KB PES into a 4 KiB pipe
                res["ok"] = time.monotonic() - t0
            except BaseException as e:            # noqa: BLE001 - the test inspects it
                res["exc"], res["t"] = e, time.monotonic() - t0
        th = threading.Thread(target=run, daemon=True)
        th.start()
        th.join(40)
        self.assertIsInstance(res.get("exc"), output.OutputStalled, res)
        self.assertGreaterEqual(res["t"], 19.5)
        self.assertLessEqual(res["t"], 23.0)

    def test_switch_on_argv_runs_on_real_ffmpeg(self):
        """The exact switch-on argv pushes to an ffmpeg RTSP listener (A3 m11: CI has no go2rtc; Task 11 S1 runs the
        argv through go2rtc 1.9.14, with the 0.5s mutant). Laptop: the snap's n8.1.1; CI: apt 8.0.1 (m8)."""
        ff, fp, tmp = fixtures.real_ffmpeg(), fixtures.real_ffprobe(), Path(self.tmp)
        clip = fixtures.make_es(ff, tmp / "clip.hevc", 4)
        aus = fakecam.access_units(fakecam.split_nals(clip.read_bytes()))
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        url = "rtsp://127.0.0.1:%d/x" % port
        rx = subprocess.Popen([ff, "-hide_banner", "-loglevel", "error", "-rtsp_flags", "listen", "-listen_timeout", "30", "-i", url, "-c",
                               "copy", "-f", "mpegts", "-y", str(tmp / "got.ts")],
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self.addCleanup(lambda: rx.poll() is None and rx.kill())
        time.sleep(1.0)
        o = output.Output(ff, url, mode="rtp", audio=track())
        self.outs.append(o)
        o.audio_meta((16000, 1))
        for k, a in enumerate(aus):
            o.write_au(b"".join(b"\x00\x00\x00\x01" + n for n in a), any((n[0] >> 1) & 0x3F in (19, 20) for n in a),
                       90000 + k * 3600)
            time.sleep(0.04)
        o._proc.stdin.close()                                                 # EOF: ffmpeg flushes and exits by itself
        self.assertEqual(o._proc.wait(20), 0)
        rx.wait(20)
        p = subprocess.run([fp, "-v", "error", "-show_entries", "stream=codec_name,sample_rate,channels", "-of",
                            "csv=p=0", str(tmp / "got.ts")], capture_output=True, text=True, timeout=60)
        self.assertEqual(sorted(set(p.stdout.split())), ["aac,16000,1", "hevc"], rx.stderr.read())
```

- [ ] **Step 2: See them fail. Step 3: Implement. Step 4: See them pass; the whole `test_output.py`.**
- [ ] **Step 5: Mutants:** `-max_interleave_delta 0.5s` → `test_switch_on_argv_runs_on_real_ffmpeg`,
  `test_argv_rtp_audio` and `test_argv_never_spells_interleave_in_seconds` fail (dry-run 2026-12-09: all three); the cap removed → `test_argv_rtp_audio` fails; the switch-off argv changed by one byte → `test_argv_rtp`
  fails; `-ar`/`-ac` removed → `test_argv_rtp_audio` fails (m5).
- [ ] **Step 6: Commit** — `feat(ezviz): switch-on ffmpeg argv and write_audio (W-25 spec 5.4, D7, D13')`.

*(rev 4)* Built as above. Task 12a changes this task's pinned lists: `test_argv_rtp` (the switch-off list) and
`SWITCH_ON` gain `-analyzeduration 500000` and `-muxdelay 0` (spec D16-D18), and two tests are added there. The
mutants of Step 5 still hold against the new lists; `test_switch_on_argv_runs_on_real_ffmpeg` then runs the new argv.

---

### Task 9: `main.py`: the argument, the route, the lines (§5.6, §5.7)

**Files:** Modify `spike/ezviz/ezviz_source/main.py`, `tests/ezviz/fixtures.py` (`Helper(..., extra_args=())`: appended
to the helper's argv after the URL); Test `tests/ezviz/test_helper_w25.py` (new, `HelperCase`).

**Interfaces:**
- `main(argv)`: `len(argv) == 3 and argv[2] == "audio"` turns the switch on; any other third argument, or more, is
  the usage error (exit 64), as today; the usage line becomes
  `ezviz-source: usage: ezviz-source <name> <rtsp://127.0.0.1:...> [audio]`.
- `Helper(name, url, audio: bool = False)`; in `on_login_ok`, `Output(..., audio=AudioTrack() if audio else None)`.
- In `run()`, per body, after the video loop: `got = route.push(body, reasm.descriptors())`;
  `self.out.audio_meta(route.meta)` when it changed; `self.out.write_audio(*got)` when `got`.
  (Switch off: no `AacRoute` at all.)
- Lines: `gate.say(name, "published audio=on aac/16000/1")` / `"published audio=silent aac/16000/1"` /
  `"published audio=off"`; the end line, only with the switch on, appends
  ` audio frames=N silent=N gaps=N drops=shape:N,size:N,nometa:N,late:N,mutation:N rebases=N skew_ms=N`.

- [ ] **Step 1: Failing tests** (A3 m2: as code). The fake camera runs `--real-shape` (its 0x43 is 6 bytes, so no valid
  meta, and its PT-104 body is the old 160-byte `0xd5` one), and a fake ffmpeg records its argv and stdin, as
  `test_helper_s15.py` does. `test_audio_only_still_ends_no_video` moves to Task 10 (A3 I3): it needs the fake's
  valid AAC bodies.

```python
"""W-25 helper: the audio argument, the published and end lines (plan Task 9)."""
import _path  # noqa: F401
import json
import re

from fixtures import Helper, HelperCase
from ezviz_source import output
from test_mpegts import packets, pmt_entries


def wire(sink):
    data = sink.read_bytes()
    return data[:len(data) // 188 * 188]                          # the last packet may be cut at the stop


class HelperW25(HelperCase):
    def run_cam(self, fake_args, extra_args=()):
        sink, dump = self.tmp / "ffmpeg.stdin", self.tmp / "ffmpeg.json"
        h = Helper(self.tmp, "cam1", fake_args, ffmpeg_knobs={"stdin": sink, "dump": dump}, extra_args=extra_args)
        h.wait_ev("published", 30)
        h.term()
        h.wait_exit(10)
        argv = json.loads(dump.read_text())["argv"]
        return h, argv[argv.index("-hide_banner"):], wire(sink)

    def test_switch_off_argv_and_line_are_todays(self):                    # spec 5.4, S3(e)
        h, argv, ts = self.run_cam([])
        self.assertEqual(argv, output.child_argv("ff", h.url, "rtp")[1:])
        self.assertIn("ezviz-source cam1: published audio=off\n", h.stderr)
        self.assertEqual(pmt_entries(ts)[0], [(0x24, 0x0100)])
        self.assertNotIn(" audio frames=", h.stderr)                       # the end line is today's

    def test_switch_on_silent_with_the_old_fake_shape(self):               # D5': no valid 0x43 -> silent, same track
        h, argv, ts = self.run_cam(["--real-shape"], ["audio"])
        self.assertEqual(argv, output.child_argv("ff", h.url, "rtp", audio=True)[1:])
        self.assertIn("ezviz-source cam1: published audio=silent aac/16000/1\n", h.stderr)
        self.assertEqual(pmt_entries(ts)[0], [(0x24, 0x0100), (0x0F, 0x0101)])
        self.assertGreater(sum(1 for p in packets(ts) if p["pid"] == 0x0101 and p["pusi"]), 50)   # ~5 s of silence
        self.assertRegex(h.stderr, r"ezviz-source cam1: stop audio frames=0 silent=[1-9][0-9]* gaps=0 "
                                   r"drops=shape:[1-9][0-9]*,size:0,nometa:0,late:0,mutation:0 rebases=0 skew_ms=-?[0-9]+\n")

    def test_bad_third_argument_is_usage(self):
        for extra in (["audio=on"], ["AUDIO"], ["audio", "x"]):
            with self.subTest(extra=extra):
                h = Helper(self.tmp / "-".join(extra), "cam1", None, extra_args=extra)
                h.wait_exit(10)
                self.assertEqual(h.rc, 64, h.stderr)
                self.assertEqual(h.new(), [])                               # no ledger write
                self.assertIn("ezviz-source: usage: ezviz-source <name> <rtsp://127.0.0.1:...> [audio]\n", h.stderr)
```

  `pmt_entries` and `packets` come from `test_mpegts.py` (Task 7). Not dry-run: the helper's `main.py` change is
  this task's code. (The end-line regex assumes `AacRoute` counts the old 160-byte body as `shape`, Task 2.)
- [ ] **Step 2: See them fail. Step 3: Implement. Step 4: See them pass, then the WHOLE helper suite** (the
  published line changed for every session: fix any exact-match assertion on `: published` that the run finds, and
  list the files changed in the commit body).
- [ ] **Step 5: Mutants:** the third argument ignored (the switch never on) → `test_switch_on_silent_with_the_old_fake_shape`
  fails; `argv[2].lower() == "audio"` → `test_bad_third_argument_is_usage` fails (`AUDIO`). The `NO_VIDEO_S` mutant
  moves with its test to Task 10 (A3 I3).
- [ ] **Step 6: Commit** — `feat(ezviz): helper audio argument, route and lines (W-25 spec 5.6, 5.7)`.

*(rev 4)* Built as above. Task 12a adds the `published` record's `audio` field (spec D21): it adds asserts to
`test_switch_off_argv_and_line_are_todays`, `test_switch_on_silent_with_the_old_fake_shape` and
`test_audio_only_still_ends_no_video`, and one in-process test to `AudioStep`. The argv asserts here compare with
`child_argv(...)` itself, so they need no change for the new argv.

---

### Task 10: The fake camera's audio (D12)

**Files:** Modify `tests/ezviz/fakecam.py`; Test `tests/ezviz/test_fakecam.py`, `tests/ezviz/test_helper_w25.py`
(`test_audio_only_still_ends_no_video`, moved here from Task 9: A3 I3).

**Interfaces** (new `Server` keywords and CLI flags; all default off, so every existing test is unchanged):
- `--audio FILE` (an ADTS file, 16 kHz mono AAC-LC): with `--real-shape`, the PT-104 body becomes RFC 3640 AAC
  (`b"\x00\x10" + (len(au) << 3).to_bytes(2, "big") + au`), one per 1024 samples, paced on the same monotonic clock
  as the video (frame k at `t0 + k * 1024 / 16000`), RTP ts `AUDIO_TS_BASE + k * 1024`. **The fake loops its AU
  list: frame k sends `aus[k % len(aus)]`** (so a 10-s tone feeds a session of any length, as the video clip loops)
  *(rev 3, n2)*; `REAL_DESC_B`'s 0x43 becomes
  `desc43(16000, 1)` (10 bytes, the shape GB finds; Task 15 adjusts it).
- `Server` keywords (the CLI flags' names with `_`): `audio: Path | None`, `audio_shared: bool`,
  `audio_gaps: list[tuple[float, float]]`, `no_desc43: bool`, `desc43_change_at: float | None`, `bad_aac_every: int`
  (0 = off); `real_shape` and `no_video_after_s` exist today.
- `--audio-shared`: the audio RTP ts share the video's epoch (`a = round(v * 16000 / 90000)` for the same instant);
  default: an independent random base (`AUDIO_TS_BASE`), so both `AUDIO_CLOCK` modes are testable.
- `--audio-gap AT:LEN` (repeatable): no PT-104 body from AT s for LEN s.
- `--no-desc43`: no 0x43 at all. `--desc43-change-at S`: from S s the 0x43 names 8000/1.
- **`--no-video-after-s S` with `--audio` (A3 I3):** after S s the fake stops the video but keeps sending the **valid
  RFC 3640 AAC bodies** on PT 104, on the same pacing and RTP clock, and the 0x43 it already sent stays known (the
  helper's route needs nothing new). Without `--audio` the branch is today's (the 160-byte `0xd5` body). With
  `--audio` the stats gain `audio_bodies` and `audio_after_no_video` (only then, so `test_reject_raises_login_failed`'s
  exact key list stays as it is).
- `--bad-aac-every N`: every Nth PT-104 body has AU-headers-length 32.
- `--click-at S`: the ES and the tone are generated by the test with a white frame and a click at S s
  (`fixtures.make_av_click(ffmpeg, tmp, click_s)` writes `clip.hevc` and `tone.aac`: video `testsrc2` with
  `drawbox=c=white:t=fill:enable='between(t,S,S+0.04)'`, audio `aevalsrc='if(between(t,S,S+0.01),0.9*sin(2*PI*1000*t),0)':s=16000`).

- [ ] **Step 1: Failing tests** (A3 m2: as code). In `test_fakecam.py`, through the library's own reader, as the
  existing fake tests do; `self.tone` is `fixtures.aac_tone`'s output written as ADTS (Task 3's fixture, 10 s):

```python
from pyezvizapi.streaming.media import rtp as lib


class FakeCamAudio(unittest.TestCase):
    setUp, server = FakeCamTests.setUp, FakeCamTests.server               # not a subclass: no test runs twice

    def bodies(self, seconds, **kw):
        s = self.server(real_shape=True, audio=self.tone_file(), **kw)
        out, end = [], time.monotonic() + seconds
        with open_stream(s.port) as st:
            for pkt in st.iter_packets(max_packets=100000):
                out.append(lib.parse_rtp_packet(pkt.body, idmx=True))
                if time.monotonic() >= end:
                    break
        return s, out

    def tone_file(self):
        ff = fixtures.real_ffmpeg()
        f = self.tmp / "tone.aac"
        subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "sine=f=440:r=16000:d=10", "-c:a", "aac", "-b:a", "32k",
                        "-ac", "1", "-f", "adts", "-y", str(f)], check=True, timeout=60)
        return f

    def aac(self, pkts):
        return lib.decrypt_idmx_aac_packets(pkts, b"", decrypt_audio=False, allow_timestamp_jitter=True,
                                            require_contiguous=False)

    def test_audio_is_rfc3640_with_a_ten_byte_0x43(self):
        _, pkts = self.bodies(5)
        a = self.aac(pkts)
        self.assertEqual((a.sample_rate, a.channels), (16000, 1))
        self.assertAlmostEqual(a.frame_count, 5 * 16000 / 1024, delta=4)
        self.assertEqual(lib.idmx_aac_descriptor(pkts), (16000, 1))

    def test_no_desc43_gives_no_stream(self):
        _, pkts = self.bodies(3, no_desc43=True)
        self.assertIsNone(lib.idmx_aac_descriptor(pkts))
        self.assertIsNone(self.aac(pkts))

    def test_audio_gap_leaves_a_hole(self):
        _, pkts = self.bodies(5, audio_gaps=[(2.0, 1.0)])
        ts = [p.timestamp for p in pkts if p.payload_type == 104]
        self.assertIn(max((b - a) & 0xFFFFFFFF for a, b in zip(ts, ts[1:])) // 1024, (15, 16, 17))   # 1 s = 15.6 frames

    def test_bad_aac_every_tenth(self):
        _, pkts = self.bodies(5, bad_aac_every=10)
        aud = [p for p in pkts if p.payload_type == 104]
        bad = sum(1 for p in aud if lib._idmx_aac_access_unit(p.payload) is None)
        self.assertAlmostEqual(bad, len(aud) / 10, delta=1)

    def test_no_video_keeps_valid_aac(self):                                # A3 I3
        s, pkts = self.bodies(6, no_video_after_s=2)
        late = [p for p in pkts if p.payload_type == 104][-20:]
        self.assertTrue(all(lib._idmx_aac_access_unit(p.payload) is not None for p in late))
        self.assertGreater(s.stats["audio_after_no_video"], 40)
```

  And in `test_helper_w25.py` (A3 I3, Review Focus 3; the W-27 test `test_no_video_in_p3_ends_session_end_no_video`
  is the model; the file gains `import subprocess` and `import fixtures`):

```python
    def test_audio_only_still_ends_no_video(self):                         # Review Focus 3; A3 I3
        tone = self.tmp / "tone.aac"
        subprocess.run([fixtures.real_ffmpeg(), "-v", "error", "-f", "lavfi", "-i", "sine=f=440:r=16000:d=10",
                        "-c:a", "aac", "-b:a", "32k", "-ac", "1", "-f", "adts", "-y", str(tone)], check=True, timeout=60)
        h = Helper(self.tmp, "cam1", ["--real-shape", "--audio", str(tone), "--no-video-after-s", "8"],
                   extra_args=["audio"])
        h.wait_ev("published", 30)
        end = h.wait_ev("session_end", 40)
        h.wait_exit(10)
        self.assertEqual((h.rc, end.get("why")), (75, "no_video"), h.new())
        gap = end["t"] - h.stats()["no_video_at"]
        self.assertGreaterEqual(gap, 19.0, f"gap {gap:.2f} s")
        self.assertLessEqual(gap, 24.0, f"gap {gap:.2f} s")
        self.assertIn("ezviz-source cam1: published audio=on aac/16000/1\n", h.stderr)
        self.assertGreater(h.stats()["audio_after_no_video"], 200)          # the AAC kept coming for ~20 s
        m = re.search(r"session_end no_video audio frames=([0-9]+) ", h.stderr)
        self.assertGreater(int(m.group(1)), 200)                            # and the helper wrote it: write_audio ran
```

  Not dry-run (the fake's `--audio` is this task's code).
- [ ] **Steps 2-4: fail, implement, pass.**
- [ ] **Step 5: Mutant (A3 I3):** `write_audio` also resets the no-video clock (`last_au = time.monotonic()` after
  `self.out.write_audio(*got)` in `main.py`) → `test_audio_only_still_ends_no_video` fails (no `session_end` within
  40 s). It can fail now because the fake's no-video bodies are valid AAC and reach `write_audio`; with the old
  `0xd5` body they were dropped as `shape` and the mutant changed nothing (A3 I3).
- [ ] **Step 6: Commit** — `test(ezviz): fake camera audio (W-25 D12)`.

---

### Task 11: End to end on the laptop: S1, S2, S3 (a)-(e), and the gate S3(d) on the real helper

*(rev 4)* **Where this task stands.** Steps 1-4 ran once, and Step 4's STOP fired: S3(d) failed on P2 and P3b in 2 of
2 runs (findings R7), S3(b)'s A3 m5 check and S2's Frigate-shaped half failed on the audio bursts. Built so far:
87b8373 (Task 10's review carries), adca871 (`restart_gate.py --source exec`, `fakecam.py --desc43-sessions`, the
click fixture without its priming frame), b34498f (`tests/ezviz/serve-ezviz-audio.test.sh`, committed with an
**EXPECTED TO FAIL** header), 641b73d (findings R7), 9ed1357 (findings R8). The controller's rulings are spec
revision 5. **What remains is Steps 6-11 below**, and they start **after Task 12a** (the argv with `-muxdelay 0` and
K2 is what the gate must pass with). Steps 1-5 stay as the record of what was built.

**Files:**
- Create: `tests/ezviz/serve-ezviz-audio.test.sh` (modelled on `serve-ezviz.test.sh`: the snap's go2rtc 1.9.14 and
  ffmpeg n8.1.1 unsquashed from the local amd64 file, the real `ezviz-source` wrapper on the W-23 venv, the fake
  camera on 127.0.0.1; SKIP without the snap file; every process in a group the test created, killed by PGID; the
  last check counts the checks that ran)
- Modify: `tests/ezviz/restart_gate.py` (`--source exec`: `--exec` is the exec line's command **with** `{output}` in
  it, e.g. `<snap>/bin/ezviz-source cam1 {output} audio`; `--starts-ledger PATH` reads the restart times from the
  ledger's `attempt` records)
- Modify: `tests/ezviz/fakecam.py` (`--desc43-sessions 1,0,1,1`: per media session, send the 0x43 or not)

**The clip's keyframe interval (A3 m14):** the fake camera serves `fixtures.make_es`, as `serve-ezviz.test.sh` does:
libx265 `keyint=50` at 25 fps, an IDR every **2 s**. So every gate run here passes `--keyint-s 2` (P2 bound 12 s), the
same as the synthetic source in Task 1. *(rev 4, spec D15: from Step 6 on, the bound is 10 + 2 + 8 = **20 s**, and
P3b's 10 s.)*

**Interfaces:** Consumes Tasks 1-10. The private package copy for (d) changes exactly three constants by `sed`
(`CAP_ATTEMPTS = 100`, `SPACING_S = 1`, `LADDER_S = (1, 1, 1)`), so N ≥ 3 helper restarts fit the login budget; the
test asserts that the diff against `spike/ezviz/ezviz_source/constants.py` is exactly those three lines (as
serve-ezviz asserts its private copies). *(rev 5: after Task 12c, two constants and a ceiling-60 `limits.json`.)*

- [ ] **Step 1: Write the test's checks** (each a `check "<S-step clause>" <want> <got>` line):
  - **S1**: fake `--real-shape --audio tone.aac`, the switch on. go2rtc's `/api/streams?src=cam1` producer medias
    contain `video, recvonly, H265` and `audio, recvonly, MPEG4-GENERIC/16000`; a consumer
    `ffmpeg -rtsp_transport tcp -i rtsp://127.0.0.1:<port>/cam1 -t 10 -map 0:v -map 0:a -f framecrc -` counts ≥ 250
    video and ≥ 140 audio frames, stderr empty; the fake's `logins_ok == 1`.
  - **S2**: `--click-at 4` (and `--audio-shared` when `AUDIO_CLOCK == "shared"`). Measured at two consumers: a
    fresh go2rtc consumer, and a recorded segment of the Frigate-shaped command with `--input generic` (wall-clock
    stamping must not break lip-sync in the recording, R6 "not shown"). Each consumer runs
    `-vf signalstats,metadata=print:key=lavfi.signalstats.YAVG:file=v.txt` and
    `-af asetnsamples=n=160,astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.Peak_level:file=a.txt`;
    the first video frame with YAVG > 200 and the first 10-ms audio block with Peak_level > -6 dB are within 100 ms.
  - **S3(a)**: `--no-desc43` → stderr `published audio=silent aac/16000/1`; the producer medias equal S1's.
  - **S3(b)**: `--audio-gap 0:20 --audio-gap 40:30`, 80 s: a fresh consumer and the Frigate-shaped one
    (`restart_gate.frigate_cmd(ff, url, "generic", segdir)`) both keep ≥ 20 fps, no video gap over 1 s, the segments complete (ffprobe).
    **A3 m5:** both consumers run with `-loglevel warning`, and their stderr has no line matching
    `non monotonically|Non-monotonic|backward|timestamp|Queue input` (overlapping AAC frames after a fill would show
    here: the helper's own ffmpeg child writes to DEVNULL):
    `check "S3(b): no timestamp warning at either consumer (A3 m5)" 0 "$(grep -Eic 'non monotonically|non-monotonic|backward|timestamp|queue input' "$E/s3b.fresh.err" "$E/s3b.frigate.err" | awk -F: '{s+=$NF} END {print s+0}')"`.
    *(rev 4, spec D19: Step 7 replaces this count by K1's, which leaves out each consumer's 2-s start-up window.)*
  - **S3(c)**: `--bad-aac-every 10 --desc43-change-at 20` → the end line's `drops=shape:N` with N > 0 and
    `mutation:1`; video fps as S1.
  - **S3(d) — the GATE (D14), again, on the real helper**: `restart_gate.py --source exec --exec "<snap>/bin/ezviz-source
    cam1 {output} audio" --starts-ledger <ledger> --input generic --record full --keyint-s 2
    --run-s 150`, the fake with `--close-after-s 25 --desc43-sessions 1,0,1,1,1` (on → silent → on → on: N ≥ 3
    restarts) → `restart-gate: PASS … restarts=[3-9]`, exit 0. **A3 I1:** P0 here asserts ≥ 3 restarts from the
    ledger's `attempt` records and the order `on`, `silent`, `on` among the helper's `published audio=…` lines in the
    go2rtc log the harness keeps; exit 2 (INVALID: the source never started, or the ledger path read nothing) is a
    failure of the check, never a pass.
  - **S3(e)**: the switch off → `/proc/<ffmpeg pid>/cmdline` equals `child_argv(ff, url, "rtp")`, the generator's
    line for the camera equals `origin/main`'s, and the first PMT on the wire (a `-f mpegts` tap with
    `tests/ezviz/fakeffmpeg.py`'s stdin capture) equals `mpegts.PMT`. *(rev 4, spec D18: `child_argv(ff, url,
    "rtp")` is now the pinned switch-off list, today's plus K2 and `-muxdelay 0`; `test_argv_rtp` pins its bytes.)*
- [ ] **Step 2: Run it** (this task starts after Task 10):
  `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/ezviz/serve-ezviz-audio.test.sh`. Expected: every
  check `ok`, the count line `ok`.
- [ ] **Step 3: Mutants** (private copies, `sed`, as serve-ezviz's 6m/9m/11m): `-max_interleave_delta 0.5s` in
  `output.py` → S1 FAIL (no producer); `on_video` returning `[]` (no silence) → S3(b) FAIL; the anchor ~~`+ 5760`~~
  *(rev 6a, c1)* off by two audio frames (`+ 11520`), added after the never-backwards floor → S2
  FAIL; for S3(d): Task 1's wall-clock option removed from `INPUTS["generic"]` → `restart-gate: FAIL`; the fake with
  `--desc43-sessions 1,1,1,1,1` (no silent session) → `restart-gate: FAIL P0` (A3 I1: exec mode's order check);
  `--starts-ledger` pointed at an empty file → exit 2, INVALID (A3 I1).
- [ ] **Step 4: If S3(d) fails here although Task 1 passed:** STOP. Record the runs in `docs/w25-findings.md` and
  report on the item; the spec goes back to review. Mitigation 1 failed on the synthetic source (R6), so the plan
  does not retry it here. Also record one data run, not asserted: the same gate with the switch **off** and
  `--input restream` (today's cameras, R6's 0 of 3 on the synthetic source), for the follow-up on today's setup.
- [ ] **Step 5: Commit** — `test(ezviz): W-25 end to end S1-S3 and gate S3(d) on the real helper`.

  *(rev 4)* Done as b34498f with the EXPECTED TO FAIL header, after Step 4's STOP.

- [ ] **Step 6 (rev 4, spec D15): the gate's bounds, test first.** In `tests/ezviz/test_restart_gate.py`, replace
  `test_p2_bound_follows_the_keyframe_interval` and `test_long_stall_inside_the_guard_fails_p3b`, and add two tests
  (`run`, `steady`, `SEGS`, `STARTS` are the file's own; `STARTS` restarts at 19.8, 39.6, 59.4 and 79.2 s, the run ends
  at 95 s):

```python
    def test_p2_bound_follows_the_keyframe_interval(self):                 # A3 m14; rev 4: + one restart's outage (D15)
        segs = {"cam1@%02d.mp4" % k: 2.0 + 10 * k + (11.0 if k >= 5 else 0.0) for k in range(9)}   # one 21-s gap
        self.assertFalse(run(segs=segs, keyint=2.0)["P2"])                    # bound 10 + 2 + 8 = 20 s
        self.assertTrue(run(segs=segs, keyint=4.0)["P2"])                     # bound 10 + 4 + 8 = 22 s

    def test_p2_allows_one_restart_outage(self):                           # rev 4, D15: findings R8 A's 16.5-s gap
        segs = {"cam1@%02d.mp4" % k: 2.0 + 10 * k + (6.5 if k >= 5 else 0.0) for k in range(9)}
        self.assertTrue(run(segs=segs, keyint=2.0)["P2"])

    def test_long_stall_inside_the_guard_fails_p3b(self):                  # A3 m12; rev 4: over 10 s (D15)
        v = run(frames=steady(gaps=[(36.0, 11.0)]))                             # 11 s dark around the 39.6-s restart
        self.assertFalse(v["P3b"])          # rev 5, review I4: no P3 assert; no 11-s stall fits an 8-s guard

    def test_p3b_allows_the_measured_restart_stall(self):                  # rev 4, D15: findings R8 A's 6.0-7.5 s
        self.assertTrue(run(frames=steady(gaps=[(38.0, 7.5)]))["P3b"])
        self.assertTrue(run(frames=steady(gaps=[(36.0, 9.0)]))["P3b"])        # rev 5, m8: measures 9.5 s

    def test_p3b_stall_of_exactly_the_bound_passes(self):                  # rev 5, review m8: the edge, on purpose
        self.assertTrue(run(frames=steady(gaps=[(36.0, 9.5)]))["P3b"])        # measures exactly 10.0 s on the 0.5-s grid
```

  *(rev 5, review I4)* The rev-4 test asserted `P3` true with an 11-s stall at 36 s; the guard leaves [43.6, 55.4] s
  judged, which holds 3.4 s of the stall, so P3 is False (`44-55 s 3.82 fps`) before and after the code. No 11-s stall
  fits inside an 8-s guard. The module docstring's P3b sentence gains: "With a 10-s bound, P3b no longer fails on a
  stall wholly inside the guard; it is the backstop wherever P3 averages a stall away." 

  Run `"$PY" -m unittest discover -s tests/ezviz -p 'test_restart_gate.py' -v`: expected FAIL in three tests:
  `test_p2_bound_follows_the_keyframe_interval` (at keyint 4 the old bound is 14 s, so the 21-s gap fails where it
  must pass), `test_p2_allows_one_restart_outage` (16.5 > 12) and `test_p3b_allows_the_measured_restart_stall`
  (7.5 > 5). `test_long_stall_inside_the_guard_fails_p3b` passes before and after; its mutant below is what shows the
  new bound still catches an 11-s stall. *(rev 5)* `test_p3b_stall_of_exactly_the_bound_passes` fails before too
  (10.0 > 5): four expected failures. Then in `tests/ezviz/restart_gate.py`:

```python
STALL_MAX_S = 10.0                 # spec D15: the video-only helper's restart stalls were 6.0-7.5 s (findings R8 A)
RESTART_OUTAGE_S = 8.0             # spec D15: one helper restart's outage, 5.77-7.59 s measured (findings R8 A)
```

  and in `judge()`, `gap_max = SEGMENT_S + keyint_s + RESTART_OUTAGE_S`. In the module docstring, P2 reads "a new
  segment at least every SEGMENT_S + --keyint-s + RESTART_OUTAGE_S seconds (10 + 2 + 8 = 20 s at a 2-s keyframe
  interval: a segment starts only at a keyframe, and one helper restart costs up to 8 s; spec D15)" and P3b "no
  detect stall over STALL_MAX_S (10 s)". Run again: `OK`, and the whole file. Mutants (each must turn the named test
  red; restore with `git checkout tests/ezviz/restart_gate.py`):

| Mutant | Test that fails |
|---|---|
| `STALL_MAX_S = 5.0` (revision 3's bound) | `test_p3b_allows_the_measured_restart_stall` |
| `STALL_MAX_S = 20.0` | `test_long_stall_inside_the_guard_fails_p3b` |
| `gap_max = SEGMENT_S + keyint_s` (the outage term dropped) | `test_p2_allows_one_restart_outage` |
| `RESTART_OUTAGE_S = 12.0` | `test_p2_bound_follows_the_keyframe_interval` (21 s passes at 24) |
| `gap_max = SEGMENT_S + KEYINT_S + RESTART_OUTAGE_S` (`--keyint-s` ignored) | `test_p2_bound_follows_the_keyframe_interval` (keyint 4) |
| *(rev 5, m8)* `x[1] >= STALL_MAX_S` in P3b | `test_p3b_stall_of_exactly_the_bound_passes` |

  Then `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/ezviz/restart-gate.test.sh` (Task 1's synthetic
  wrapper, unchanged): `ok - restart-gate.test` (its runs measured 11.0 s and no stall over 5 s, inside the new bounds).

- [ ] **Step 7 (rev 4, spec D19): K1 in S3(b)'s A3 m5 count.** In `serve-ezviz-audio.test.sh`'s `t.py` (the
  helper script the test writes to `$T/t.py`), a new subcommand `k1 <ffprobe> <stderr file> <time-base source>`,
  wired as its other subcommands are:

```python
# K1 (spec D19): the A3 m5 count without each consumer's 2-s start-up window
K1_WARN = re.compile(r"non monotonically|non-monotonic|backward|timestamp|queue input", re.I)
K1_NM = re.compile(r"\[([av])ost#0:(\d+)/[^\]]*\] Non-monotonic DTS; previous: (-?\d+), current: (-?\d+);")   # file #0
K1_HANDOVER = (39.0, 43.0)       # rev 5, spec D19 (rev 6): the fake's real-to-silence handover (--audio-gap 40:30)
K1_FRAME = Fraction(1024, 16000)  # rev 5: one AAC frame at the fake's 16 kHz, in seconds
K1_UNSET = "Timestamps are unset in a packet"


def time_bases(fp, src):
    """{output stream index: time base}: from an .mp4 segment by ffprobe, else from a framecrc file's `#tb` lines."""
    if not os.path.exists(src):
        return {}
    if src.endswith(".mp4"):
        out = subprocess.run([fp, "-v", "error", "-show_entries", "stream=index,time_base", "-of", "csv=p=0", src],
                             capture_output=True, text=True, timeout=60).stdout
        return {int(i): Fraction(tb) for i, tb in (ln.split(",") for ln in out.split())}
    tbs = {}
    for ln in open(src, errors="replace"):
        m = re.match(r"#tb (\d+): (\d+)/(\d+)", ln)
        if m:
            tbs[int(m.group(1))] = Fraction(int(m.group(2)), int(m.group(3)))
    return tbs


def k1(fp, err, src):
    """A3 m5's lines in <err>, less K1's window: a Non-monotonic DTS line whose `previous:` DTS is under 2 s of its
    stream, and the first `Timestamps are unset` line. Only output file #0 is excused (both consumers record there:
    the fresh consumer's framecrc, the Frigate-shaped one's segments; its detect output is #1, whose time bases the
    segment does not give). A stream whose time base is unknown is excused nothing.
    rev 5 (spec D19, rev 6; review I6): returns "n h". h counts the lines of the measured exception, an audio line
    whose `previous:` lies in K1_HANDOVER and whose step back is at most one AAC frame; n counts every other line."""
    tbs, n, h, unset_seen = time_bases(fp, src), 0, 0, False
    for ln in open(err, errors="replace"):
        if not K1_WARN.search(ln):
            continue
        m = K1_NM.search(ln)
        if m and int(m.group(2)) in tbs:
            tb, prev, cur = tbs[int(m.group(2))], int(m.group(3)), int(m.group(4))
            if prev * tb < 2:
                continue
            if m.group(1) == "a" and K1_HANDOVER[0] <= prev * tb <= K1_HANDOVER[1] and 0 < (prev - cur) * tb <= K1_FRAME:
                h += 1
                continue
        if K1_UNSET in ln and not unset_seen:
            unset_seen = True
            continue
        n += 1
    return "%d %d" % (n, h)
```

  (`from fractions import Fraction`, `os`, `re`, `subprocess` at the top of `t.py`.) A self-check, written before
  the scenario waves and counted in `EXPECTED` (+1):

```bash
printf '%s\n' '[aost#0:1/copy] Non-monotonic DTS; previous: 1026, current: 1000; changing to 1027.' \
  '[aost#0:1/copy] Non-monotonic DTS; previous: 40000, current: 39000; changing to 40001.' \
  '[segment @ 0x1] Timestamps are unset in a packet for stream 0.' \
  '[segment @ 0x1] Timestamps are unset in a packet for stream 0.' \
  '[aost#0:1/copy] Non-monotonic DTS; previous: 644782, current: 644780; changing to 644783.' \
  '[aost#0:1/copy] Non-monotonic DTS; previous: 645000, current: 640000; changing to 645001.' > "$T/k1.err"
printf '#tb 0: 1/90000\n#tb 1: 1/16000\n' > "$T/k1.fc"
check "K1 self-check (spec D19; rev 5, I6): 6 lines; 1026 and the first unset line excused; 644782->644780 (40.3 s, 2 ticks) is the handover; 3 count" \
  "3 1" "$(t k1 "$FP" "$T/k1.err" "$T/k1.fc")"
```

  *(rev 5, review I6)* The fifth line is the re-review's measured line (40.3 s, 2 ticks back); the sixth is in the
  same window but steps back 0.31 s, more than a frame, so it counts. At the top of the test, next to the other
  settings:

```bash
# rev 5, spec D19 (rev 7), review I6, re-check N1: the handover's shape at the Frigate-shaped consumer's real-to-silence
# handover: every line on the audio stream, in 39-43 s, each at most one AAC frame back (t.py k1), and at most this many
# in all: the fill's first burst, 16 frames at 16 kHz. Task 13 Part C sets 0, or keeps 16 with the reason written here.
HANDOVER_MAX=16
```

  *(rev 6, re-check N1)* ~~`HANDOVER_MAX=1`~~: the re-check's second S3(b) run logged 4 lines at 40.3 s, one burst
  (three with the same `current:`), and a count of 1 failed it. The window, the stream and the one-frame step stay
  in `t.py k1` as written above; the self-check's `3 1` is unchanged.

  In `scen_S3b`, the count becomes K1's, the raw count stays as evidence, and a mutant's check names its own id:

```bash
  wr=$(grep -Eic 'non monotonically|non-monotonic|backward|timestamp|queue input' "$E/s3b.fresh.err" "$E/s3b.frigate.err" | awk -F: '{s+=$NF} END {print s+0}')
  read -r fn fh <<< "$(t k1 "$FP" "$E/s3b.fresh.err" "$E/s3b.fresh.fc")"           # rev 5: "n h" (I6)
  read -r gn gh <<< "$(t k1 "$FP" "$E/s3b.frigate.err" "$(find "$E/segs" -name '*.mp4' | sort | head -n 1)")"
  k1ok=1; for x in "$fn" "$fh" "$gn" "$gh"; do [[ "$x" =~ ^[0-9]+$ ]] || k1ok=0; done   # rev 6 (n1): a crashed `t k1` fails closed
  if [ "$k1ok" = 1 ]; then wn=$((fn + fh + gn)); wh=$gh; else wn=k1_error; wh=k1_error; fi   # the allowance is the Frigate-shaped consumer's only
  echo "evidence - $id: K1 lines: fresh $fn+$fh, frigate $gn, at the handover $wh; $(grep -h 'Non-monotonic DTS' "$E/s3b.frigate.err" | grep -o 'previous: [0-9]*, current: [0-9]*' | tr '\n' ';')"   # rev 6 (n3): every line, no tail
  # ... info gains "; timestamp warnings $wn after K1's window, $wh at the handover ($wr raw)"
    check "S3(b): no timestamp warning after K1's 2-s window at either consumer; at the Frigate-shaped consumer's real-to-silence handover only the burst's shape (audio, 39-43 s, each at most one AAC frame back, at most $HANDOVER_MAX) (A3 m5, spec D19 rev 7) [$wr raw; handover $wh]" \
      "0 1" "$wn $([ "$k1ok" = 1 ] && [ "$wh" -le "$HANDOVER_MAX" ] && echo 1 || echo 0)"
  # else branch:
    check "$id: S3(b)'s own verdict (with K1's A3 m5 count) is FAIL with the $mut mutant [$info]" 0 "$(if [ "$k1ok" != 1 ]; then echo k1_error; elif [ "$pred" = 1 ] && [ "$wn" = 0 ] && [ "$wh" -le "$HANDOVER_MAX" ]; then echo 1; else echo 0; fi)"
```

  *(rev 6, re-check n1)* `read` leaves `fn`/`fh` (or `gn`/`gh`) empty if `t k1` crashes, and `$((…))` reads empty
  as 0, so the fresh side failed open. `k1ok` checks that all four are numbers; when one is not, both checks get
  `k1_error` and fail. *(rev 6, re-check n3)* The evidence line prints every `Non-monotonic DTS` line of the
  Frigate-shaped consumer (`tail -n 3` hid one of the re-check's four handover lines).

  The K1 mutant that shows the window still catches a break: **S3bm2**, a private copy without `-muxdelay 0`.
  `mkenv` gains the case
  `nomuxdelay) sed -i 's/^MUXDELAY = \["-muxdelay", "0"\]$/MUXDELAY = []/' "$P/output.py"; want='> MUXDELAY = []|' ;;`,
  run as `scen_S3b S3bm2 nomuxdelay` in the S3(b) wave. Expected FAIL: without `-muxdelay 0` the Frigate-shaped consumer logged 649 lines across the whole run, DTS up
  to 1243037 (findings R8 B), far past the window. `EXPECTED` +3 (package, verdict, teardown).

- [ ] **Step 8 (rev 4, spec D15; rev 5, review I3): the bounds end to end.** `scen_S3d`'s gate check stays
  (`restart-gate: PASS source=exec … restarts=[3-9]`, exit 0); the bounds come from Step 6. The mutant that shows they
  still catch a slow restart: **S3dm4**. *(rev 5, review I3)* ~~a 12-s input probe in place of K2~~: the review ran it,
  INVALID in 2 of 2 runs. A 12-s probe also slows the **first** start (`launch=12.86 s`), and the Frigate-shaped
  consumer's `-timeout 10000000` gave up first (`Connection timed out`, `Error opening input`), so the gate saw no
  frame. The rev-5 S3dm4 slows only restarts: a private `main.py` sleeps 12 s before the gate when its ledger already
  holds a `published` record, so the first start is as fast as the real helper's. The rev-4 case below is struck;
  the rev-5 one follows it.

~~`mkenv` gains a case:~~

```bash
    budget+slowstart) sed -i -e 's/^CAP_ATTEMPTS = 3$/CAP_ATTEMPTS = 100/' -e 's/^SPACING_S = 60$/SPACING_S = 1/' \
              -e 's/^LADDER_S = (60, 300, 900)$/LADDER_S = (1, 1, 1)/' "$P/constants.py"
            sed -i 's/^ANALYZE = \["-analyzeduration", "500000"\]$/ANALYZE = ["-analyzeduration", "12000000", "-probesize", "100000000"]/' "$P/output.py"
            want='> CAP_ATTEMPTS = 100|> SPACING_S = 1|> LADDER_S = (1, 1, 1)|> ANALYZE = ["-analyzeduration", "12000000", "-probesize", "100000000"]|' ;;
```

  ~~`scen_S3d` takes `mode=slowstart` …~~ *(rev 5)* The case that replaces it, and the helper it uses, next to
  `mkenv`:

```bash
# slowrestart P (rev 5, review I3): a private main.py that sleeps 12 s before the gate when its ledger already holds
# a published record, so every RESTART is slow and the first start is not (a slow first start trips the Frigate-shaped
# consumer's 10-s -timeout and makes the run INVALID, spec D15). One added line, before `h = Helper(...)`.
SLOW='    lp0 = paths.state_dir() / (argv[0] + ".ledger"); time.sleep(12 if lp0.exists() and any(r["ev"] == "published" for r in ledger.read_path(lp0)) else 0)   # S3dm4 (rev 5, I3)'
slowrestart() {
  "$PY" -I -c 'import sys
p, line = sys.argv[1], sys.argv[2]
s = open(p).read()
a = "    h = Helper(argv[0], argv[1], len(argv) == 3)\n"
assert s.count(a) == 1, "anchor"
open(p, "w").write(s.replace(a, line + "\n" + a))' "$1/main.py" "$SLOW"
}
```

```bash
    budget+slowrestart) sed -i -e 's/^CAP_ATTEMPTS = 3$/CAP_ATTEMPTS = 100/' -e 's/^SPACING_S = 60$/SPACING_S = 1/' \
              -e 's/^LADDER_S = (60, 300, 900)$/LADDER_S = (1, 1, 1)/' "$P/constants.py"
            slowrestart "$P"
            want="> CAP_ATTEMPTS = 100|> SPACING_S = 1|> LADDER_S = (1, 1, 1)|> $SLOW|" ;;
```

  (`main.py` already imports `time`, `paths` and `ledger`. The added line has no removed partner, so `mkenv` also
  prints its `info - … unequal diff` line; that is expected. Task 12c changes the first `sed` line.)
  `scen_S3d` takes `mode=slowrestart` with `mkenv "$id" budget+slowrestart` (every other mode keeps `budget`), and
  checks P3b and the verdict; P2 is information only, because a restart just after a segment starts leaves a gap of
  only about the outage, 13-14 s, under 20 (review I3):

```bash
    slowrestart)
      check "S3dm4 (spec D15; rev 5 I3): every restart 12 s slower, the first start not -> restart-gate: FAIL with P3b failed, exit 1 [rc=$rc; P2 (information): $(printf '%s\n' "$out" | grep -E ' P2 ' | cut -c1-110); $(printf '%s\n' "$out" | grep -E ' P3b ' | cut -c1-110)]" \
        "1 1 1" "$(printf '%s\n' "$out" | grep -c '^restart-gate: FAIL P3b ') $(printf '%s\n' "$out" | grep -c '^restart-gate: FAIL source=exec') $rc" ;;
```

  run as `scen_S3d S3dm4 slowrestart` in the S3(d) mutant wave; `EXPECTED` +3. Expected (not dry-run): each restart
  leaves about 12 s + the launch (1.5 s with K2) without a stream, so P3b fails. ~~The Frigate-shaped consumer may also
  die of its 10-s read timeout at the first slow restart (spec D15's side fact); then the stall runs to the end of
  the run and the verdict is FAIL all the same.~~ *(rev 6, re-check C1: struck; in the re-check's run the consumer
  survived four 13.0-13.5-s outages, and nothing depends on it; spec D15 rev 7.)* If this mutant passes, or the run
  is INVALID, STOP and report.

- [ ] **Step 9: Un-mark the header.** Once Step 10's run is all `ok`, replace the EXPECTED TO FAIL block of
  `serve-ezviz-audio.test.sh` with: "S3(d)'s bounds are spec D15's (a segment at least every 20 s, no detect stall
  over 10 s: one helper restart, measured on the video-only helper, findings R8 A); S3(b)'s timestamp count leaves
  out each consumer's 2-s start-up window (K1, spec D19); the push packs one AAC frame per RTP packet (`-muxdelay 0`,
  spec D17)." Add `S3bm2` (`MUXDELAY = []`) and `S3dm4` ~~(a 12-s probe)~~ *(rev 5: every restart 12 s slower)* to
  the header's mutant list. *(rev 5)* The header also says: ~~"S3(b) allows at most HANDOVER_MAX (1) K1 line at the
  Frigate-shaped consumer's real-to-silence handover, the re-review's measured line, until plan Task 13 Part C has
  found its cause (spec D19)."~~ *(rev 6, re-check N1)* "S3(b) allows, at the Frigate-shaped consumer's
  real-to-silence handover only, the burst's shape: K1 lines on the audio stream in 39-43 s, each a step back of at
  most one AAC frame, at most HANDOVER_MAX (16, the fill's first burst) in all, until plan Task 13 Part C has found
  its cause (spec D19)." Update the check-count comment and `EXPECTED` (+1 K1 self-check, +3 S3bm2, +3 S3dm4 =
  +7). shellcheck 0.11, default and CI flags: no output.
  *(rev 5)* **A knob to run one scenario** (Task 13 Part C and Task 14 Step 0 use it), right before the waves:

```bash
# W25_ONLY='<scen_ function> <args>' (rev 5): the setup, then only that one call; no waves, no count line. Exit 0 when
# none of its checks failed. W25_KEEP=<dir>: copy the scenario's work dir ($T/<id>) there first (fake camera files
# hold only the fixture's canary code).
if [ -n "${W25_ONLY:-}" ]; then
  read -r -a only <<< "$W25_ONLY"
  case "${only[0]}" in scen_*) ;; *) echo "W25_ONLY must name a scen_ function" >&2; exit 2 ;; esac
  "${only[@]}"
  if [ -n "${W25_KEEP:-}" ]; then mkdir -p "$W25_KEEP" && cp -r "$T/${only[1]}" "$W25_KEEP/"; fi
  ! grep -q '^FAIL' "$T/results"
  exit
fi
```

  Check it once: `W25_ONLY='scen_S3d S3dm3 emptyledger' flock -w 3600 /tmp/claude-1000/chim-suites.lock bash
  tests/ezviz/serve-ezviz-audio.test.sh` prints S3dm3's checks only, all `ok`, exit 0, and no `check count` line.

- [ ] **Step 10: Run it** (after Task 12a): `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash
  tests/ezviz/serve-ezviz-audio.test.sh`. Expected: every check `ok`, the count line `ok`: S1, S2 at both consumers
  within 100 ms (findings R8 B: 60 ms fresh, 25-32 ms Frigate-shaped), S3(a)-(c), S3(b)'s K1 count 0 *(rev 5,
  review I6: outside the handover; at the handover ~~at most `HANDOVER_MAX` = 1~~ *(rev 6, re-check N1)* only the
  burst's shape (audio, 39-43 s, each at most one AAC frame back, at most `HANDOVER_MAX` = 16), and the
  `evidence - S3b: K1 lines` line, every line of it, is copied into the findings whatever it shows, for Task 13
  Part C)*, the gate
  S3(d) `PASS`, S3(e), and every mutant's verdict FAIL: S1m, S2m (now a discriminating mutant, since S2 itself
  passes; *(rev 6a, controller ruling)* the anchor + 11520, 2 audio frames, after the never-backwards floor, spec §8,
  findings R9), S3bm, S3bm2, S3dm1-S3dm4. **If S3(d) fails with D15's bounds: STOP**, record the runs in
  `docs/w25-findings.md`, report on the item; the spec goes back to review. Record the verdict lines in
  `docs/w25-findings.md` as a new section "R9. Gate S3(d) with spec revision 5" (the run's `evidence -` lines and
  the gate's lines, as R7 did). *(rev 5)* **If S3(b) has a K1 line anywhere but the handover, ~~or more than 1
  there~~** *(rev 6, re-check N1)* **or a handover line outside the shape (not audio, outside 39-43 s, a step back of
  more than one AAC frame), or more than `HANDOVER_MAX` (16) there: STOP**, record it and report: that is not the
  measured exception (spec D19).

- [ ] **Step 11: Commit** — `git add tests/ezviz/restart_gate.py tests/ezviz/test_restart_gate.py
  tests/ezviz/serve-ezviz-audio.test.sh docs/w25-findings.md` and `git commit -m "test(ezviz): W-25 end to end passes
  with spec rev 5: S3(d) bounds from the video-only baseline, K1 (D15, D19)"`.


---

### Task 12: The switch (§5.7, D9, S5)

**Files:**
- Create: `spike/ezviz/ezviz_source/audiokeys.py`
- Modify: `snap/hooks/configure` (**before** the unlatch call: A3 m6), `spike/bin/go2rtc-run` (the generator call),
  `spike/bin/go2rtc-config-gen.py` (`parse_args`, step 6)
- Test: `tests/ezviz/test_audiokeys.py` (new), `tests/configure-ezviz.test.sh`, `tests/go2rtc-run.test.sh`,
  `tests/test_go2rtc_config_gen.py` (its `run_main5` gains `opts=()`, put after `argv[0]`)

**Interfaces:**
- `audiokeys.check(cfg: dict) -> list[str]` — `cfg` is `snapctl get -d ezviz`'s `ezviz` object. The problems: for
  each `name` matching `NAME_RE` with an `audio` sub-key whose value is not the string `"on"` or `"off"`:
  `"ezviz.<name>.audio must be on or off"`; a name that fails `NAME_RE` with an `audio` sub-key:
  `"ezviz.<name>.audio: not a camera name"`.
- `audiokeys.enabled(cfg: dict) -> list[str]` — sorted names (matching `NAME_RE`) with `audio == "on"`.
- `python3.12 -I -B -m ezviz_source.audiokeys check` (the hook): prints each problem as `configure: <problem>` and
  exits 1; with none, prints `configure: ezviz audio takes effect at the next go2rtc start (a restart, a refresh or a
  reboot)` when any `audio` key is set, and exits 0.
- `python3.12 -I -B -m ezviz_source.audiokeys enabled` (go2rtc-run): prints the comma-joined names, or nothing; exits 1
  when `snapctl` fails or its answer is not JSON (unlike `unlatch`, which reads that as `{}`), so go2rtc-run can say so.
- The hook (A3 m6): `"$SNAP/opt/ezviz-py/bin/python3.12" -I -B -m ezviz_source.audiokeys check || fail "ezviz audio
  settings refused"` goes **after the `rtsp.access` check and before the unlatch call**, so a `snap set` that the check
  refuses has applied nothing (the unlatch's latch removal and ledger record included).
- go2rtc-run (A3 m7, fail toward video), before the generator call:

```bash
# W-25 §5.7: the cameras whose sound switch is on. Any failure (snapctl, python, a malformed answer) fails toward video:
# one line, no option, go2rtc still starts (A3 m7).
EZA=$("$SNAP/opt/ezviz-py/bin/python3.12" -I -B -m ezviz_source.audiokeys enabled 2>/dev/null) \
  && [[ "$EZA" =~ ^([a-z0-9_]{1,32}(,[a-z0-9_]{1,32})*)?$ ]] \
  || { echo "go2rtc-run: ezviz audio switch unreadable; every ezviz camera starts video only"; EZA=""; }
EZA_OPT=(); [ -n "$EZA" ] && EZA_OPT=(--ezviz-audio="$EZA")
```

  and the generator call gets `${EZA_OPT[@]+"${EZA_OPT[@]}"}` after `--marker-dir=…`: with every switch off its argv
  is byte for byte today's.
- `go2rtc-config-gen.py --ezviz-audio=<n1,n2>`: a repeated option, an empty element or a name failing `NAME_RE` is a
  usage error (exit 2, `ERROR usage`); `--ezviz-audio=` (empty) is no camera. In step 6, for a name in that set, the
  line is `"exec:%s/bin/ezviz-source %s {output} audio#killsignal=15#killtimeout=5"` (the ha-check prefix
  `"/bin/ezviz-source %s " % name` still matches); every other name's line is byte for byte today's.

- [ ] **Step 1: Failing tests** (A3 m2: as code; not dry-run: the code is this task's).

```python
# tests/ezviz/test_audiokeys.py
"""W-25 the per-camera sound switch ezviz.<name>.audio (plan Task 12, spec 5.7)."""
import _path  # noqa: F401
import unittest

from ezviz_source import audiokeys


class Check(unittest.TestCase):
    def test_on_and_off_are_fine(self):
        self.assertEqual(audiokeys.check({"cam1": {"audio": "on"}, "cam2": {"audio": "off", "unlatch": 5}}), [])

    def test_other_values_are_refused(self):
        for v in ("yes", "ON", "", True, 1, None, {"x": 1}):
            with self.subTest(v=v):
                self.assertEqual(audiokeys.check({"cam1": {"audio": v}}), ["ezviz.cam1.audio must be on or off"])

    def test_a_bad_name_is_refused(self):
        self.assertEqual(audiokeys.check({"Cam-1": {"audio": "on"}}), ["ezviz.Cam-1.audio: not a camera name"])

    def test_no_audio_key_is_no_problem(self):
        self.assertEqual(audiokeys.check({"cam1": {"unlatch": 5}, "cam2": "x"}), [])


class Enabled(unittest.TestCase):
    def test_sorted_names_that_are_on(self):
        cfg = {"cam2": {"audio": "on"}, "cam1": {"audio": "on"}, "cam3": {"audio": "off"}, "Bad-1": {"audio": "on"}}
        self.assertEqual(audiokeys.enabled(cfg), ["cam1", "cam2"])
```

```bash
# tests/configure-ezviz.test.sh, after the u2 case. W-25 Task 12; A3 m6: the check runs BEFORE unlatch.
# shellcheck disable=SC2016  # expanded by eval inside run(), as the u1 case's PRE
LATCH='printf "{\"t\":1,\"ev\":\"attempt\",\"dur\":null}\n{\"t\":2,\"ev\":\"auth_fail\",\"dur\":null}\n{\"t\":2,\"ev\":\"latch\",\"dur\":null}\n" > "$c/common/ezviz/state/cam1.ledger"; : > "$c/common/ezviz/state/cam1.latch"'
PRE=$LATCH run a1 CFG_EZVIZ='{"ezviz":{"cam1":{"unlatch":1794000000,"audio":"yes"}}}'
check "audio=yes: exit 1" 1 "$(rc a1)"
check "audio=yes: names the key" 1 "$(out a1 | grep -c '^configure: ezviz.cam1.audio must be on or off$')"
check "audio=yes: nothing applied, the latch is still there (m6)" 1 "$(find "$SB/a1/common/ezviz/state" -name cam1.latch | wc -l)"
check "audio=yes: no unlatch record (m6)" latch "$(tail -n 1 "$SB/a1/common/ezviz/state/cam1.ledger" | sed 's/.*"ev":"\([a-z_]*\)".*/\1/')"
run a2 CFG_EZVIZ='{"ezviz":{"cam1":{"audio":"on"}}}'
check "audio=on: exit 0" 0 "$(rc a2)"
check "audio=on: the note" "configure: ezviz audio takes effect at the next go2rtc start (a restart, a refresh or a reboot)" "$(out a2)"
run a3 CFG_EZVIZ='{"ezviz":{"cam1":{"audio":true}}}'; check "audio=true: exit 1" 1 "$(rc a3)"
run a4 CFG_EZVIZ='{"ezviz":{"cam1":{"unlatch":5}}}'; check "no audio key: exit 0, no note" 0 "$(out a4 | grep -c 'audio takes effect')"
```

```bash
# tests/go2rtc-run.test.sh, in the stub setup (so every earlier case runs with the switch off, as today):
mkdir -p "$S/opt/ezviz-py/bin"
cat > "$S/opt/ezviz-py/bin/python3.12" <<'STUB'
#!/bin/sh
[ -n "${STUB_AUDIO_FAIL:-}" ] && { echo "Traceback (most recent call last):" >&2; exit 1; }
printf '%s' "${STUB_AUDIO:-}"
STUB
chmod +x "$S/opt/ezviz-py/bin/python3.12"
# ... and after the m2 case. W-25 Task 12; A3 m7: fail toward video.
runcase w1 STUB_AUDIO=cam1
check "audio on: 3 options + 5 args" 9 "$(sed -n 1p "$D/gen.argv")"
check "audio on: the option after --marker-dir" "--ezviz-audio=cam1" "$(sed -n 5p "$D/gen.argv")"
runcase w2 STUB_AUDIO_FAIL=1
check "audiokeys fails: go2rtc-run still exits 0 (A3 m7)" 0 "$(RC w2)"
check "audiokeys fails: go2rtc started" 1 "$(grep -c '^GO2RTC-LINE$' "$T/w2.out")"
check "audiokeys fails: one line" 1 "$(grep -c '^go2rtc-run: ezviz audio switch unreadable; every ezviz camera starts video only$' "$T/w2.out")"
check "audiokeys fails: no option, today's argv" 8 "$(sed -n 1p "$D/gen.argv")"
check "audiokeys fails: its stderr is not in the log" 0 "$(grep -c Traceback "$T/w2.out")"
runcase w3 STUB_AUDIO='cam1;x'
check "a malformed answer: video only, one line" 1 "$(grep -c '^go2rtc-run: ezviz audio switch unreadable' "$T/w3.out")"
```

```python
# tests/test_go2rtc_config_gen.py: run_main5(..., opts=()) puts opts right after argv[0].
class TestEzvizAudio(unittest.TestCase):                                   # W-25 Task 12
    def test_audio_line_only_for_listed_cameras(self):
        rc, out, _ = run_main5(BASELINE, None, ["cam1", "cam2"], opts=["--ezviz-audio=cam1"])
        self.assertEqual(rc, 0)
        self.assertEqual(out["streams"]["cam1"],
                         f"exec:{SNAP}/bin/ezviz-source cam1 {{output}} audio#killsignal=15#killtimeout=5")
        self.assertEqual(out["streams"]["cam2"], exec_line("cam2"))           # byte for byte today's
        self.assertIn("/bin/ezviz-source cam1 ", out["streams"]["cam1"])      # ha-check's prefix still matches

    def test_without_cameras_on_every_line_is_todays(self):
        _, a, _ = run_main5(BASELINE, None, ["cam1", "cam2"])
        _, b, _ = run_main5(BASELINE, None, ["cam1", "cam2"], opts=["--ezviz-audio="])
        self.assertEqual(a, b)

    def test_bad_audio_option_is_usage(self):
        for opts in (["--ezviz-audio=cam1", "--ezviz-audio=cam2"], ["--ezviz-audio=Cam 1"], ["--ezviz-audio=cam1,,cam2"]):
            with self.subTest(opts=opts):
                rc, _, err = run_main5(BASELINE, None, ["cam1"], opts=opts)
                self.assertEqual(rc, 2)
                self.assertIn("ERROR usage", err)
```

  `tests/hub/ha-check.test.sh` runs unchanged and must stay green (its prefix test).
- [ ] **Steps 2-4: fail, implement, pass.**
- [ ] **Step 5: Mutants:** the generator writes ` audio` for every camera → `test_audio_line_only_for_listed_cameras`
  fails (cam2); the hook's check moved after the unlatch call → "nothing applied, the latch is still there (m6)" fails;
  go2rtc-run's fallback replaced by `|| exit 1` → "audiokeys fails: go2rtc started" fails (m7).
- [ ] **Step 6: Commit** — `feat: ezviz.<name>.audio switch, hook check and generator argument (W-25 spec 5.7, S5)`.

---

### Task 12a (rev 4): the argv (K2, `-muxdelay 0`) and the ledger's `audio` field (spec D16-D18, D21)

**Files:**
- Modify: `spike/ezviz/ezviz_source/output.py` (`ANALYZE`, `MUXDELAY`, `child_argv`), `spike/ezviz/ezviz_source/main.py`
  (`_append`, `_published`), `spike/ezviz/ezviz_source/ledger.py` (the docstring only), `tests/hub/ezviz-ledger.sh`
- Test: `tests/ezviz/test_output.py`, `tests/ezviz/test_helper_w25.py`, `tests/hub/ezviz-ledger.test.sh`

**Interfaces:**
- `output.ANALYZE = ["-analyzeduration", "500000"]` and `output.MUXDELAY = ["-muxdelay", "0"]`, each **alone on its
  line**, its comment on the line above (so that dropping K2 is exactly `ANALYZE = []`, and the private-copy mutants
  of Task 11 match the whole line).
- `child_argv(ffmpeg, url, mode, audio=False)`: in mode `"rtp"`, `[ffmpeg, "-hide_banner", "-loglevel", "error",
  *ANALYZE, "-f", "mpegts", "-i", "pipe:0", <codecs>, *MUXDELAY, "-f", "rtsp", "-rtsp_transport", "tcp", url]` with
  `<codecs>` = `"-c", "copy", "-an"` (switch off) or the switch-on list of Task 8 up to `"-max_interleave_delta",
  "500000"`. Mode `"wallclock"` is byte for byte as before (not in use; spec §5.4). `audio=True` with a mode other
  than `"rtp"` still raises `ValueError("audio needs the rtp timestamp mode, not …")` first.
- The `published` record: `{"t": …, "ev": "published", "dur": null, "audio": "on"|"silent"|"off"}`, the value of
  `self.out.audio_status_at_idr`, the same one `_published_text` prints.
- `ezviz-ledger.sh`'s line ends with ` audio_last=<on|silent|off|other|-> audio_since=<v:N,…|->`: the `audio` of the
  camera's last `published` record (`-` when there is none or it has no field), and the count of each value among
  `published` records since `--since` (`none` for a record without the field, `other` for a value that is not one of
  the three). Everything before it is unchanged.

- [ ] **Step 1: Failing tests.** In `tests/ezviz/test_output.py`, `test_argv_rtp` and `SWITCH_ON` change, and two
  tests are new (in `AudioOutput`):

```python
    def test_argv_rtp(self):                                           # W-23 T21; rev 4: spec D16-D18, switch off
        self.assertEqual(output.child_argv("/f", "rtsp://127.0.0.1:8554/x", "rtp"),
                         ["/f", "-hide_banner", "-loglevel", "error", "-analyzeduration", "500000", "-f", "mpegts",
                          "-i", "pipe:0", "-c", "copy", "-an", "-muxdelay", "0", "-f", "rtsp", "-rtsp_transport",
                          "tcp", "rtsp://127.0.0.1:8554/x"])
        with self.assertRaises(ValueError):
            output.child_argv("/f", "rtsp://127.0.0.1:8554/x", "pts")

SWITCH_ON = ["/f", "-hide_banner", "-loglevel", "error", "-analyzeduration", "500000", "-f", "mpegts", "-i", "pipe:0",
             "-map", "0:v", "-map", "0:a?", "-c:v", "copy", "-c:a", "aac", "-b:a", "32000", "-ar", "16000", "-ac",
             "1", "-max_interleave_delta", "500000", "-muxdelay", "0", "-f", "rtsp", "-rtsp_transport", "tcp", URL]

    def test_k2_is_one_line(self):                                          # spec D16: dropping K2 is ANALYZE = []
        self.assertEqual(output.ANALYZE, ["-analyzeduration", "500000"])
        for on in (False, True):
            argv = output.child_argv("/f", URL, "rtp", audio=on)
            i = argv.index("mpegts") - 1                                     # the "-f" of the input
            self.assertEqual(argv[i - len(output.ANALYZE):i], output.ANALYZE)   # rev 5, review I5: holds for []

    def test_muxdelay_zero_right_before_the_rtsp_output(self):             # spec D17, D18: both switch states
        for on in (False, True):
            self.assertEqual(output.child_argv("/f", URL, "rtp", audio=on)[-7:-5], ["-muxdelay", "0"])
```

  `test_argv_wallclock` stays as it is (the wallclock argv does not change). In `tests/ezviz/test_helper_w25.py`
  (`from unittest import mock`, `from pathlib import Path`, `from ezviz_source import ledger` added):

```python
    # in test_switch_off_argv_and_line_are_todays, after the existing asserts:
        pub = [r for r in h.new() if r["ev"] == "published"]
        self.assertEqual([(sorted(r), r["audio"]) for r in pub], [(["audio", "dur", "ev", "t"], "off")])   # spec D21
    # in test_switch_on_silent_with_the_old_fake_shape:
        self.assertEqual([r["audio"] for r in h.new() if r["ev"] == "published"], ["silent"])
    # in test_audio_only_still_ends_no_video:
        self.assertEqual([r["audio"] for r in h.new() if r["ev"] == "published"], ["on"])

    # AudioStep, new:
    def test_published_record_is_the_status_at_the_first_idr(self):       # spec D21: the published line's own value
        self.h.lp = Path(fixtures.tmpdir(self)) / "cam1.ledger"
        self.h.out.write_au(IDR, True, 0)
        self.h._audio_step(VALID, {})                                    # 0x43 after the IDR: on now, silent at the IDR
        self.h._published()
        self.assertEqual(ledger.read_path(self.h.lp)[-1],
                         {"t": mock.ANY, "ev": "published", "dur": None, "audio": "silent"})
```

  In `tests/hub/ezviz-ledger.test.sh`, every exact-line check gets the two new fields at its end: "cam1 line" ends
  `last=published@2026-11-06T22:10:20Z audio_last=- audio_since=none:1`, "cam2 line" `… audio_last=- audio_since=-`,
  "C5: cam2 present and correct" `… audio_last=- audio_since=none:1`, and the "C5: cam1" pattern ends
  `last=login_ok@2026-11-06T21:20:02Z audio_last=- audio_since=-$`. A new case before the summary line:

```bash
# W-25 rev 4 (spec D21): the published record's audio field
LA() { printf '{"t":%s,"ev":"published","dur":null,"audio":"%s"}\n' "$(( E + $1 ))" "$2"; }   # LA <offset s> <audio>
PRE="{ L 0 attempt; L 2 login_ok; LA 9 off; L 3000 stop; L 3010 attempt; L 3012 login_ok; LA 3020 on; L 4000 stop; L 4100 attempt; L 4102 login_ok; LA 4110 silent; } > $S/cam1.ledger; { L 0 attempt; L 2 login_ok; L 9 published; } > $S/cam2.ledger" run au -- --since $((E + 3005))
check "audio: exit 0" 0 "$(rc au)"
check "audio: the last published says silent; since: on 1, silent 1 (the off one is older)" 1 "$(O au | grep -c '^ledger cam1: .* audio_last=silent audio_since=on:1,silent:1$')"
check "audio: a record without the field (an older helper) reads as -" 1 "$(O au | grep -c '^ledger cam2: .* audio_last=- audio_since=-$')"
```

- [ ] **Step 2: Run them, see them fail:** `"$PY" -m unittest discover -s tests/ezviz -p 'test_output.py' -v`
  (`test_argv_rtp`, `test_argv_rtp_audio`, `test_k2_is_one_line` with `AttributeError: … 'ANALYZE'`,
  `test_muxdelay_zero_right_before_the_rtsp_output`), `-p 'test_helper_w25.py'` (~~`KeyError: 'audio'` in four
  tests~~ *(rev 5, review m7: measured 3 ERROR with `KeyError: 'audio'` and 1 FAIL, the in-process test, on its
  `assertEqual`)*), `bash tests/hub/ezviz-ledger.test.sh` (the changed lines and the new case; the review measured 6
  FAIL).

- [ ] **Step 3: Implement.** `output.py`:

```python
# K2 (spec D16): ffmpeg probes 0.5 s of the TS, not 5 s, before it publishes. Dropping K2 is this line as [].
ANALYZE = ["-analyzeduration", "500000"]
# spec D17: one AAC frame per RTP packet (the default packs up to 0.7 s); both switch states (D18).
MUXDELAY = ["-muxdelay", "0"]


def child_argv(ffmpeg: str, url: str, mode: str, audio: bool = False) -> list:
    if audio and mode != "rtp":                            # W-25 §5.4: the switch-on argv is rtp mode only
        raise ValueError("audio needs the rtp timestamp mode, not %s" % mode)
    if mode == "wallclock":                                # not in use (gate GA chose rtp); unchanged
        return [ffmpeg, "-hide_banner", "-loglevel", "error", "-use_wallclock_as_timestamps", "1", "-f", "hevc",
                "-i", "pipe:0", "-c", "copy", "-an", "-f", "rtsp", "-rtsp_transport", "tcp", url]
    if mode != "rtp":
        raise ValueError("unsupported timestamp mode: %s" % mode)
    if audio:                                              # W-25 §5.4, D7, D13'
        codecs = ["-map", "0:v", "-map", "0:a?", "-c:v", "copy", "-c:a", "aac", "-b:a", str(AUDIO_BITRATE),
                  "-ar", str(AUDIO_RATE), "-ac", str(AUDIO_CHANNELS),
                  "-max_interleave_delta", "500000"]       # integer µs: ffmpeg refuses "0.5s" (findings R5, spec 5.4)
    else:
        codecs = ["-c", "copy", "-an"]
    return [ffmpeg, "-hide_banner", "-loglevel", "error", *ANALYZE, "-f", "mpegts", "-i", "pipe:0", *codecs,
            *MUXDELAY, "-f", "rtsp", "-rtsp_transport", "tcp", url]
```

  `main.py`:

```python
    def _append(self, ev: str, *, dur=None, **extra) -> None:
        with ledger.Ledger(self.lp) as L:
            L.append({"t": time.time(), "ev": ev, "dur": dur, **extra})

    def _published(self) -> None:
        st = self.out.audio_status_at_idr                 # spec D21: the same value as the published line
        with signals.critical():
            self._append("published", audio=st)
            self.phase = "P3"                             # SF2
        gate.say(self.name, self._published_text())
```

  `ledger.py`'s docstring, first paragraph: `One JSON object per line: {"t": epoch, "ev": str, "dur": float|None}
  plus "syn": true on synthetic records, "why" on an end a watchdog chose (W-27 D5) and "audio" on "published"
  (W-25 D21). Every reader ignores a key it does not know.` In `tests/hub/ezviz-ledger.sh`, inside the per-camera
  loop:

```python
    pubs = [r for r in recs if r["ev"] == "published"]
    aval = lambda r: (r.get("audio") if r.get("audio") in ("on", "silent", "off")
                      else "none" if "audio" not in r else "other")
    alast = aval(pubs[-1]) if pubs and "audio" in pubs[-1] else "-"
    asince = collections.Counter(aval(r) for r in pubs if r["t"] >= since)
```

  and the `print` gains, after `last={last}`:
  `f" audio_last={alast} audio_since={','.join(f'{k}:{v}' for k, v in sorted(asince.items())) or '-'}"`.

- [ ] **Step 4: Run them, see them pass**; then the WHOLE helper suite (`"$PY" -m unittest discover -s tests/ezviz
  -p 'test_*.py'`, under the lock, since `test_switch_on_argv_runs_on_real_ffmpeg` now runs the new argv on the real
  ffmpeg), `bash tests/hub/ezviz-ledger.test.sh`, `bash tests/ezviz/probe-run.test.sh` (its `--status` reads the
  ledger), and shellcheck 0.11 on `tests/hub/ezviz-ledger.sh` and its test. Any other exact-match assertion on a
  `published` record or on `ezviz-ledger.sh`'s line that the runs find is fixed and listed in the commit body.

- [ ] **Step 5: Mutants** (each must turn the named test red, then restore):

| Mutant | Test that fails |
|---|---|
| `ANALYZE = []` | `test_argv_rtp`, `test_argv_rtp_audio`, `test_k2_is_one_line` |
| `*MUXDELAY` only in the switch-on branch | `test_argv_rtp`, `test_muxdelay_zero_right_before_the_rtsp_output` |
| `*MUXDELAY` after `"-f", "rtsp"` | `test_muxdelay_zero_right_before_the_rtsp_output`, `test_argv_rtp_audio` |
| `self._append("published")` (no field) | the three `HelperW25` asserts, `test_published_record_is_the_status_at_the_first_idr` |
| `st = self.out.audio_status` (the current status, not the one at the first IDR) | `test_published_record_is_the_status_at_the_first_idr` |
| `alast` from `pubs[0]` | "audio: the last published says silent" |

- [ ] **Step 6: Commit** — `feat(ezviz): K2 and -muxdelay 0 in the push argv, the published record's audio field
  (W-25 spec D16-D18, D21)`.

  *(rev 5)* `ezviz-ledger.sh` and its test are edited again by W-33 (its `limits` line). Task 12c merges the two;
  W-25's fields stay at the end of each `ledger <cam>:` line.

---

### Task 12c (rev 5): origin/main merged in after W-33 (spec §7.1, D16; review I1)

*Its letter is later than 12b's, but it runs **before** Task 12b: 12b was named in revision 4.* Its own subagent and
its own review.

**Not before:** W-33 (PR #20, `feat/w33-login-limits`) is merged to `origin/main`. Today it waits on its snap build
on Launchpad. Task 11 Steps 6-11 run before this task, on the pre-W-33 budget; Tasks 12b, 13, 14 and Task 4 run
after it.

**Why (review I1).** The K2 check runs the branch's own helper package. Without W-33 that package has
`CAP_ATTEMPTS = 3`, so 11 logins per camera take about 3 h and the hub's go2rtc stays stopped for about 3 h 15 min.
Under W-33, with no `limits.json` in the laptop probe's state, the ceiling is 60 logins an hour and the 60-s spacing
paces the sessions: about 25 minutes of outage for the same 12 logins per camera (13 with a retry). W-33 also changes
the APIs this branch uses: `policy.decide(..., latch_file, limits)`, `CAP_ATTEMPTS` deleted, and a last `limits
logins_per_hour=<n> source=<file|default|invalid>` line from `tests/hub/ezviz-ledger.sh`.

**Rule (his working rule):** adapt W-25's code to main's shape. Never restructure W-33's code to fit W-25's, and touch
no file outside W-25's scope only to make it fit.

**Files:** the merge; then `tests/ezviz/serve-ezviz-audio.test.sh` (`mkenv`), and whatever the merge's conflicts name
in `tests/hub/ezviz-ledger.sh`, `tests/hub/ezviz-ledger.test.sh`, `spike/ezviz/ezviz_source/main.py`,
`spike/ezviz/ezviz_source/ledger.py`.

- [ ] **Step 1: Check that W-33 is on main.**

```bash
git fetch origin
git show origin/main:spike/ezviz/ezviz_source/limits.py > /dev/null \
  && ! git show origin/main:spike/ezviz/ezviz_source/constants.py | grep -q '^CAP_ATTEMPTS' \
  && echo "W-33 on main" || echo "W-33 NOT on main: stop"
```

  If it is not there: stop, report on the item; Task 12b and Task 4 wait.

- [ ] **Step 2: Merge.** `git merge --no-ff origin/main -m "Merge origin/main (W-33 login limits) into
  feat/w25-camera-audio"`. Resolve each conflict in W-33's favour, then put W-25's lines back on top:
  - `tests/hub/ezviz-ledger.sh`: W-33's printer stays whole (the `== limits` part of the remote command and of the
    parse, `limits.parse`, `bad = bad or latched or mx > lim.logins_per_hour`, the last `limits …` line). W-25 adds
    only its `pubs`/`aval`/`alast`/`asince` lines and the two fields at the end of each `ledger <cam>:` line.
  - `tests/hub/ezviz-ledger.test.sh`: W-33's cases stay. Every exact `ledger <cam>:` check gets W-25's two fields at
    its end, W-33's included. For example, W-33's "cam2 line" check, which greps `^ledger cam2:`, ends in `last=
    published@2026-11-06T21:21:50Z audio_last=- audio_since=-`. W-25's `au` case stays; it greps by `^ledger camN:`,
    so the `limits` line after it does not matter.
  - `spike/ezviz/ezviz_source/main.py`, `ledger.py`: both sides' lines kept (W-33's `gate.say` ceiling and its
    docstring change; W-25's `_append(**extra)`, `_published` and the `audio` sentence).
  - Any other conflict: adapt W-25's side, and name the file and the change in the merge commit's body.

- [ ] **Step 3: Adapt what merges cleanly but breaks.** Run
  `git grep -nE 'CAP_ATTEMPTS|decide\(' -- spike tests ':!docs'` and fix each W-25 hit:
  - `tests/ezviz/serve-ezviz-audio.test.sh`'s `mkenv`: `budget` (and Task 11's `budget+slowrestart`, Task 14's
    `budget+noK2`, if built by then) sed `^CAP_ATTEMPTS = 3$`, a line W-33 deleted, so their `want` check fails.
    They keep only the `SPACING_S`/`LADDER_S` lines and write a ceiling-60 `limits.json` instead, after W-33's own
    `ceiling3` in `serve-ezviz.test.sh`:

```bash
# limits60 E: the W-33 ceiling at its top, 60 logins an hour, as limits.json under $SNAP_COMMON/ezviz (W-33 D7)
limits60() { mkdir -p "$1/common/ezviz" && chmod 700 "$1/common/ezviz"; printf '{"logins_per_hour": 60}\n' > "$1/common/ezviz/limits.json"; chmod 600 "$1/common/ezviz/limits.json"; }
```

```bash
    budget) sed -i -e 's/^SPACING_S = 60$/SPACING_S = 1/' -e 's/^LADDER_S = (60, 300, 900)$/LADDER_S = (1, 1, 1)/' "$P/constants.py"
            limits60 "$E"
            want="> SPACING_S = 1|> LADDER_S = (1, 1, 1)|" ;;
    budget+slowrestart) sed -i -e 's/^SPACING_S = 60$/SPACING_S = 1/' -e 's/^LADDER_S = (60, 300, 900)$/LADDER_S = (1, 1, 1)/' "$P/constants.py"
            limits60 "$E"
            slowrestart "$P"
            want="> SPACING_S = 1|> LADDER_S = (1, 1, 1)|> $SLOW|" ;;
```

    (`slowrestart` and `SLOW` are Task 11 Step 8's.) The `mkenv` comment names the new form: "budget (S3(d): constants.py
    SPACING_S 1, LADDER_S (1, 1, 1), and a ceiling-60 limits.json, W-33)". Task 11's interface text about "exactly
    three constants" now reads "two constants and a `limits.json`". *(rev 6, re-check N3)* So does the header comment
    at `serve-ezviz-audio.test.sh:18`: ~~"whose constants.py differs in exactly three lines (CAP_ATTEMPTS 100,
    SPACING_S 1, LADDER_S (1, 1, 1))"~~ → "whose constants.py differs in exactly two lines (SPACING_S 1, LADDER_S
    (1, 1, 1)) and whose state holds a ceiling-60 limits.json (W-33)".
  - Any test helper of W-25's that calls `policy.decide` passes `limits=` as W-33's own tests do. Task 12b's code is
    already written that way.
  - ~~`git grep -n CAP_ATTEMPTS -- spike tests` prints nothing afterwards.~~ *(rev 6, re-check N3)* The done-check
    is scoped to W-25's files: `git grep -n CAP_ATTEMPTS -- spike tests ':!tests/ezviz/frozen_d495a0c'
    ':!tests/ezviz/test_runtime.py'` prints nothing afterwards. W-33's frozen copy (`frozen_d495a0c/constants.py`,
    `policy.py`, imported by `test_helper_w27.py`) and `test_runtime.py` (which asserts the name is gone from the
    live package) keep `CAP_ATTEMPTS` by design; they are W-33's files and are not edited (this task's own rule).
- [ ] **Step 4: Run, all green, under the lock:** the whole helper suite (`"$PY" -m unittest discover -s tests/ezviz
  -p 'test_*.py'`), `tests/hub/ezviz-ledger.test.sh`, `tests/ezviz/probe-run.test.sh`, `tests/configure-ezviz.test.sh`,
  `tests/ezviz/serve-ezviz.test.sh` (W-33 changed it), `tests/ezviz/restart-gate.test.sh`, the whole
  `tests/ezviz/serve-ezviz-audio.test.sh` (S3(d) must PASS again on the merged code), and shellcheck 0.11 on every
  shell file the merge or Step 3 touched. A red run that is W-33's own on main as well (run it on `origin/main` to
  tell) is reported, not fixed here.
- [ ] **Step 5: Commit** the adaptations apart from the merge: `test(ezviz): W-25 e2e budget via limits.json after
  W-33 (plan Task 12c)`. Push nothing.

---

### Task 12b (rev 4; rev 5): the K2 check's tool (spec §7.1, D16)

*(rev 5)* **Runs after Task 12c** (W-33 merged in), so its code is written in W-33's shape: the budget is
`policy.decide(..., limits=limits.load(<state>/ezviz/limits.json))` (review I1). The tool no longer takes the suite
lock: Task 4 holds it once, from before go2rtc stops on the hub until it starts again (I2). A session's records are
found by time, not by index (m4); a SIGTERM also stops the consumer's group (m5); `k2-check.test.sh` is given as code
(m6). The review's dry run of the rev-4 code against the fake camera passed as Step 4 predicts (3 + 3 sessions, the
mutant FAIL, no canary in the output).

**Files:**
- Create: `tests/ezviz/k2_check.py`, `tests/ezviz/k2-check.sh`
- Test: `tests/ezviz/test_k2_check.py` (pure, CI-safe), `tests/ezviz/k2-check.test.sh` (stubs only)

**Interfaces:**
- `k2-check.sh <cam1|cam2> <on|off> <sessions> <strict|silent-ok>`: as `probe-run.sh`, it reads the cameras with
  `read_cameras` (`tests/hub/lib-cameras.sh`, the private `M7C_ENV_DIR`), writes the camera files into a `mktemp -d`
  directory (0700, files 0600, an EXIT trap removes it), and runs `"$PY" -I -B tests/ezviz/k2_check.py <state>
  <camdir> <cam> <on|off> <sessions> <strict|silent-ok>` with `<state>` = `$M7C_ENV_DIR/w23-probe-state` (the laptop
  probe's: GB's login and every K2 login share one budget) and `PY` from `venv.sh` (or `K2_PYTHON`). A TERM, INT or
  HUP is passed on to the tool (which ends its open session with `stop`). Usage errors exit 2 before any camera file
  is written.
- `k2_check.py` (its docstring is spec §7.1): `input_streams(log) -> {"video": (w, h, fps)|None, "audio": (rate,
  "mono"|"stereo")|None, "nocodec": 0|1}`, `frames_in_10s(framecrc) -> int`, `judge(s, switch, ref, published_ok) ->
  list[str]` (the reasons, in the order video, audio, nocodec, medias, published, frames10; empty = ok),
  `reference(ffprobe, url)`, `medias(api, name)`, `wait_budget(ledger_path, latch_path, lim)` *(rev 5)*, `main(argv)`.
  Exit 0 PASS, 1 FAIL, 2 wrong checkout or usage *(rev 5: or a login ceiling under `K2_MIN_CEILING` = 12)*, 3 latched
  (no login tried), 77 `auth_fail` or a tool missing.
- *(rev 5)* The tool takes no lock. It must run inside Task 4's hold of `/tmp/claude-1000/chim-suites.lock`
  (Task 4 Step 2b); its Step 4 dry run runs under `flock -w 3600` around each command.

- [ ] **Step 1: Failing tests** — `tests/ezviz/test_k2_check.py`:

```python
"""W-25 K2 check, the pure parts (plan Task 12b, spec §7.1). No go2rtc, no camera."""
import _path  # noqa: F401
import unittest

import k2_check as k

ON_LOG = """k2-argv -hide_banner -loglevel info -analyzeduration 500000 -f mpegts -i pipe:0 -map 0:v -map 0:a? -c:v copy
Input #0, mpegts, from 'pipe:0':
  Duration: N/A, start: 1.400000, bitrate: N/A
  Program 1
  Stream #0:0[0x100]: Video: hevc (Main) ([36][0][0][0] / 0x0024), yuv420p(tv), 1920x1080, 25 fps, 25 tbr, 90k tbn
  Stream #0:1[0x101]: Audio: aac (LC) ([15][0][0][0] / 0x000F), 16000 Hz, mono, fltp, 1 kb/s
Stream mapping:
  Stream #0:0 -> #0:0 (copy)
  Stream #0:1 -> #0:1 (aac (native) -> aac (native))
Output #0, rtsp, to 'rtsp://127.0.0.1:1/cam1':
  Stream #0:0: Video: hevc (Main), yuv420p(tv), 1920x1080, q=2-31, 25 fps, 25 tbr, 90k tbn
  Stream #0:1: Audio: aac (LC), 16000 Hz, mono, fltp, 32 kb/s
"""
OFF_LOG = ON_LOG.replace(
    "  Stream #0:1[0x101]: Audio: aac (LC) ([15][0][0][0] / 0x000F), 16000 Hz, mono, fltp, 1 kb/s\n", "")
MEDIAS_ON = ["audio, recvonly, MPEG4-GENERIC/16000", "video, recvonly, H265"]
REF = (1920, 1080, 25.0)


def sess(log=ON_LOG, medias=MEDIAS_ON, published="on", frames10=250):
    return {**k.input_streams(log), "medias": medias, "published": published, "frames10": frames10}


class InputStreams(unittest.TestCase):
    def test_switch_on_input(self):
        self.assertEqual(k.input_streams(ON_LOG), {"video": (1920, 1080, 25.0), "audio": (16000, "mono"), "nocodec": 0})

    def test_the_output_section_is_not_read(self):                        # OFF_LOG's output still lists audio
        self.assertIsNone(k.input_streams(OFF_LOG)["audio"])

    def test_codec_parameter_line(self):
        log = ON_LOG + "[mpegts @ 0x1] Could not find codec parameters for stream 1 (Audio: aac)\n"
        self.assertEqual(k.input_streams(log)["nocodec"], 1)


class Judge(unittest.TestCase):
    def test_a_good_session_on_and_off(self):
        self.assertEqual(k.judge(sess(), "on", REF, ("on",)), [])
        self.assertEqual(k.judge(sess(OFF_LOG, ["video, recvonly, H265"], "off"), "off", REF, ("off",)), [])

    def test_each_failure_is_named(self):
        self.assertEqual(k.judge(sess(OFF_LOG), "on", REF, ("on",)), ["audio"])             # the probe missed it
        self.assertEqual(k.judge(sess(), "off", REF, ("off",)), ["audio", "medias", "published"])
        self.assertEqual(k.judge(sess(), "on", (1280, 720, 25.0), ("on",)), ["video"])
        self.assertEqual(k.judge(sess(), "on", (1920, 1080, 15.0), ("on",)), ["video"])
        self.assertEqual(k.judge(sess(ON_LOG + "Could not find codec parameters\n"), "on", REF, ("on",)), ["nocodec"])
        self.assertEqual(k.judge(sess(published="silent"), "on", REF, ("on",)), ["published"])
        self.assertEqual(k.judge(sess(published="silent"), "on", REF, ("on", "silent")), [])
        self.assertEqual(k.judge(sess(frames10=224), "on", REF, ("on",)), ["frames10"])      # < 0.9 x 25 x 10
        self.assertEqual(k.judge(sess(), "on", None, ("on",)), ["no reference"])


class Frames(unittest.TestCase):
    def test_frames_in_the_10_s_after_the_first(self):
        fc = "#tb 0: 1/25\n" + "".join("0, %d, %d, 1, 3110400, 0x0\n" % (i, i) for i in range(30, 430))
        self.assertEqual(k.frames_in_10s(fc), 250)
        self.assertEqual(k.frames_in_10s(""), 0)
```

  *(rev 5, m6)* `tests/ezviz/k2-check.test.sh`, modelled on `probe-run.test.sh` (its synthetic env dir with TEST-NET
  addresses and canary codes, the tree copy, a stub tool):

```bash
#!/usr/bin/env bash
# tests/ezviz/k2-check.sh with SYNTHETIC inputs only (W-25 plan Task 12b): a synthetic env dir (TEST-NET addresses,
# made-up ids, canary codes, as probe-run.test.sh's) and a STUB k2_check.py that records its argv and the camera files
# it was given. No go2rtc, no ffmpeg, no camera; the real M7C_ENV_DIR and key file are never read.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; fail=0; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
# probe-run.test.sh's synthetic values, taken from it so both tests share them: CA CB NC (canary codes), IP1 IP2
# (TEST-NET addresses), ID1 ID2 (made-up serials) and the CANARIES array
eval "$(grep -E '^(CA=|CANARIES=)' tests/ezviz/probe-run.test.sh)"
[ -n "${CA:-}" ] && [ "${#CANARIES[@]}" -ge 7 ] || { echo "FAIL - k2-check.test: probe-run.test.sh's values not found"; exit 1; }

TREE=$T/tree; mkdir -p "$TREE/tests/ezviz" "$TREE/tests/hub"
cp tests/ezviz/k2-check.sh "$TREE/tests/ezviz/"; cp tests/hub/lib-cameras.sh "$TREE/tests/hub/"
cat > "$TREE/tests/ezviz/k2_check.py" <<'STUB_END'
import os, signal, stat, sys, time
out = os.environ["STUB_OUT"]
open(out + "/argv", "w").write("\n".join(sys.argv[1:]) + "\n")
camdir = sys.argv[2]
open(out + "/camdir", "w").write(camdir + "\n")
with open(out + "/files", "w") as f:
    f.write("dir %o\n" % stat.S_IMODE(os.stat(camdir).st_mode))
    for name in sorted(os.listdir(camdir)):
        f.write("file %s %o\n" % (name, stat.S_IMODE(os.stat(camdir + "/" + name).st_mode)))
        f.write(open(camdir + "/" + name).read())
def term(*_):
    open(out + "/term", "w").write("TERM\n")
    sys.exit(143)
signal.signal(signal.SIGTERM, term)
open(out + "/pid", "w").write(str(os.getpid()))
time.sleep(float(os.environ.get("STUB_SLEEP", "0.2")))
print("k2-check %s: PASS switch=%s sessions=%s ok=%s" % (sys.argv[3], sys.argv[4], sys.argv[5], sys.argv[5]))
sys.exit(int(os.environ.get("STUB_RC", "0")))
STUB_END
printf 'command -v python3\n' > "$TREE/tests/ezviz/venv.sh"
K2=$TREE/tests/ezviz/k2-check.sh

mkenv() {  # synthetic env dir: pairs + env 0600, a CRLF key file (probe-run.test.sh's)
  local d=$1; mkdir -p "$d"
  printf '%s %s\r\n%s %s\r\n' "$ID1" "$IP1" "$ID2" "$IP2" > "$d/cameras.pairs"
  printf 'M7C_KEYFILE=%s\n' "$d/keys.yaml" > "$d/env"
  printf 'new:\r\n  common: %s\r\noriginal QR Code keys:\r\n  %s: %s\r\n  %s: %s\r\n' "$NC" "$ID1" "$CA" "$ID2" "$CB" > "$d/keys.yaml"
  chmod 600 "$d/cameras.pairs" "$d/env" "$d/keys.yaml"
}
envs() {  # envs NAME: the environment every run gets, one VAR=value per line
  printf '%s\n' TMPDIR="$T/$1/tmp" XDG_RUNTIME_DIR="$T/$1/tmp" STUB_OUT="$T/$1/out" M7C_ENV_DIR="$T/$1/envd" K2_PYTHON=python3
}
run() {  # run NAME [env...] -- args
  local n=$1; shift; local -a e=() base=(); while [ "$1" != -- ]; do e+=("$1"); shift; done; shift
  mkdir -p "$T/$n/out" "$T/$n/tmp"; [ -d "$T/$n/envd" ] || mkenv "$T/$n/envd"
  mapfile -t base < <(envs "$n")
  env "${base[@]}" "${e[@]}" timeout 60 bash "$K2" "$@" > "$T/$n.out" 2> "$T/$n.err"; echo $? > "$T/$n.rc"
}
rc() { cat "$T/$1.rc"; }
started() { [ -e "$T/$1/out/argv" ] && echo 1 || echo 0; }
noleak() {  # noleak NAME: no canary or TEST-NET mark in the script's output or the tool's argv
  local n=$1 c f
  for c in "${CANARIES[@]}"; do
    for f in "$T/$n.out" "$T/$n.err" "$T/$n/out/argv"; do
      [ -e "$f" ] || continue
      if grep -aqF -- "$c" "$f"; then check "$n: no '$c' in ${f##*/}" absent present; return; fi
    done
  done
  check "$n: no canary, host or serial in the output or the tool's argv" 0 0
}

# --- usage: refused before any camera file is written ---
for u in "u1 both on 5 strict" "u2 cam1 maybe 5 strict" "u3 cam1 on 0 strict" "u4 cam1 on 100 strict" \
         "u5 cam1 on 5 loose" "u6 cam1 on 5"; do
  read -r -a a <<< "$u"
  run "${a[0]}" -- "${a[@]:1}"
  check "usage ${a[*]:1}: exit 2, the tool never started, no camera file" "2 0 0" \
    "$(rc "${a[0]}") $(started "${a[0]}") $(find "$T/${a[0]}/tmp" -name '*.conf' | wc -l)"
done

# --- one run: the tool's arguments, the camera files, cleanup ---
run k1 -- cam1 on 5 silent-ok
check "k1: exit 0 (the tool's)" 0 "$(rc k1)"
check "k1: the tool gets state, cam, switch, sessions, mode" "$T/k1/envd/w23-probe-state|cam1|on|5|silent-ok" \
  "$(sed -n '1p;3,6p' "$T/k1/out/argv" | paste -sd'|')"
check "k1: camera dir 0700, files 0600" "dir 700 file cam1.conf 600 file cam2.conf 600" \
  "$(grep -E '^(dir|file)' "$T/k1/out/files" | paste -sd' ')"
check "k1: cam1.conf holds cam1's host and code" "host=$IP1 login=$CA" \
  "$(sed -n '/^file cam1.conf/,/^file cam2.conf/p' "$T/k1/out/files" | grep -E '^(host|login)=' | paste -sd' ')"
check "k1: the camera dir is gone after the run" 0 "$(find "$(cat "$T/k1/out/camdir")" 2>/dev/null | wc -l)"
check "k1: the state dir is 0700" 700 "$(stat -c %a "$T/k1/envd/w23-probe-state")"
noleak k1
run r1 STUB_RC=1 -- cam2 off 5 strict
check "r1: the tool's exit code passes through" 1 "$(rc r1)"

# --- TERM: passed on to the tool; the camera dir is still removed ---
mkdir -p "$T/tm/out" "$T/tm/tmp"; mkenv "$T/tm/envd"; mapfile -t base < <(envs tm)
env "${base[@]}" STUB_SLEEP=30 bash "$K2" cam1 on 5 strict > "$T/tm.out" 2>&1 & sp=$!
for _ in $(seq 100); do [ -s "$T/tm/out/pid" ] && break; sleep 0.1; done
kill -TERM "$sp"; wait "$sp"; echo $? > "$T/tm.rc"
check "TERM: the tool got it, the script exits 143, the camera dir is gone" "TERM 143 0" \
  "$(cat "$T/tm/out/term" 2>/dev/null) $(rc tm) $(find "$(cat "$T/tm/out/camdir")" 2>/dev/null | wc -l)"

[ "$fail" = 0 ] && echo "ok - k2-check.test" || echo "FAIL - k2-check.test"
[ "$fail" = 0 ]
```

  (`k2-check.sh`'s `read_cameras` reads the synthetic env dir exactly as `probe-run.sh`'s does; the expected
  `host=`/`login=` lines are the camera-file format both scripts write.)

- [ ] **Step 2: Run them, see them fail** — `No module named 'k2_check'`; `k2-check.test.sh`: `cp` fails on the
  missing `k2-check.sh` and every check FAILs.

- [ ] **Step 3: Implement.** `tests/ezviz/k2-check.sh`, after `probe-run.sh`'s pattern:

```bash
#!/usr/bin/env bash
set +x +o xtrace   # first: no trace of any value, even under `bash -x` or an inherited SHELLOPTS
# W-25 K2 check (spec 7.1, D16; plan Task 4 Step 5b) from the maintainer's laptop. TEST TOOLING: never in the snap.
#   k2-check.sh <cam1|cam2> <on|off> <sessions> <strict|silent-ok>     <sessions> REAL camera logins
# Inputs are make-config's (M7C_ENV_DIR), read by read_cameras; the camera files live in a mktemp -d directory (0700,
# files 0600) removed by an EXIT trap. State: $M7C_ENV_DIR/w23-probe-state, the laptop probe's, so the helper's own
# budget counts GB's probe login and every K2 login. Knob for tests: K2_PYTHON.
# The suite lock is the caller's: Task 4 holds it from before go2rtc stops on the hub until it starts (rev 5, I2).
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
say() { :; }
die() { echo "k2-check: error E$1: $2" >&2; exit "$1"; }
[ $# -eq 4 ] || die 2 "usage: k2-check.sh <cam1|cam2> <on|off> <sessions> <strict|silent-ok>"
case "$1" in cam1|cam2) ;; *) die 2 "one camera per run: cam1 or cam2" ;; esac
case "$2" in on|off) ;; *) die 2 "the switch is on or off" ;; esac
[[ "$3" =~ ^[1-9][0-9]?$ ]] || die 2 "sessions: 1-99"
case "$4" in strict|silent-ok) ;; *) die 2 "the last argument is strict or silent-ok" ;; esac
ENVD="${M7C_ENV_DIR:-$HOME/.local/state/m7c-hub}"; STATE="$ENVD/w23-probe-state"
IDS=(); IPS=(); PW=()
# shellcheck source=tests/hub/lib-cameras.sh
. "$HERE/../hub/lib-cameras.sh"
read_cameras
umask 077
TMPD=$(mktemp -d -p "${XDG_RUNTIME_DIR:-/tmp}") || die 2 "no temp directory"
trap 'rm -rf "$TMPD"' EXIT
CAMD="$TMPD/cams"; mkdir "$CAMD"; chmod 700 "$CAMD"
for i in 0 1; do
  printf 'host=%s\nport=8000\nserial=%s\nlogin=%s\n' "${IPS[$i]}" "${IDS[$i]}" "${PW[$i]}" > "$CAMD/cam$((i + 1)).conf"
  chmod 600 "$CAMD/cam$((i + 1)).conf"
done
mkdir -p "$STATE"; chmod 700 "$STATE"
export W23_VENV="${W23_VENV:-$HOME/.cache/frigate-w23/venv-probe}"
if [ -n "${K2_PYTHON:-}" ]; then PY=$K2_PYTHON; else PY=$(bash "$HERE/venv.sh") || die 2 "the venv could not be built"; fi
"$PY" -I -B "$HERE/k2_check.py" "$STATE" "$CAMD" "$1" "$2" "$3" "$4" & pid=$!
trap 'kill -TERM "$pid" 2>/dev/null; wait "$pid"; exit 143' TERM INT HUP
wait "$pid"
```

  `tests/ezviz/k2_check.py` (the docstring is spec §7.1's "How" and "Pass", and the line format below):

```python
"""W-25 K2 check (spec 7.1, D16; plan Task 12b, run by Task 4 Step 5b). TEST TOOLING: never in the snap.

    k2_check.py <state-dir> <camdir> <name> <on|off> <sessions> <strict|silent-ok>

<sessions> helper sessions on ONE camera, each a real login, with the argv that ships: this checkout's ezviz_source,
unchanged, run by spike/bin/ezviz-source from a private $SNAP under the snap's go2rtc 1.9.14 on 127.0.0.1, with the
generator's line `exec:<snap>/bin/ezviz-source <name> {output}[ audio]#killsignal=15#killtimeout=5`, no preload.
$SNAP/usr/lib/ffmpeg/8.0/bin/ffmpeg is a wrapper (findings R8 A's "diagnostic copy"): it turns the helper's
`-loglevel error` into `-loglevel info`, appends ffmpeg's stderr to <work>/ff.<helper pid>.log, and runs the snap's
ffmpeg n8.1.1 with every other argument unchanged. SNAP_COMMON = <state-dir> (the helper's own gate, ledger, budget
and latch, as built); SNAP_DATA = <work>/data, whose ezviz/cameras links to <camdir>.
Needs W-33 (plan Task 12c): the budget is policy.decide's with the ceiling limits.load reads from
<state-dir>/ezviz/limits.json (absent: 60 an hour); under K2_MIN_CEILING the tool refuses before any login.
The tool takes no lock: run it inside Task 4's hold of /tmp/claude-1000/chim-suites.lock (rev 5, I2).
Per session: wait until policy.decide allows an attempt; then go2rtc starts; a decoding consumer starts the
producer; once the session's
`published` record is in the ledger, go2rtc's producer medias and an ffprobe through go2rtc (the default 5-s probe:
the reference size and fps) are read; the consumer ends, go2rtc stops the helper (`stop`), go2rtc stops.
One line per session, then a verdict line; no host, serial, login, path or payload byte (D11):
  k2-check <name> s<k>/<n> switch=<on|off> video=<WxH@fps|-> audio=<rate/layout|-> ref=<WxH@fps|-> nocodec=<0|1>
    medias=<m|m> published=<on|silent|off|-> frames10=<N> ok|FAIL <reasons>
  k2-check <name>: PASS|FAIL switch=<on|off> sessions=<n> ok=<k>
Exit 0 PASS, 1 FAIL, 2 usage, wrong checkout or a low ceiling, 3 latched (no login tried), 77 auth_fail or a tool
missing.
"""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "spike" / "ezviz"))
sys.path.insert(0, str(HERE))                    # -I leaves the script's own directory off sys.path
from ezviz_source import constants as C, ledger, limits, policy  # noqa: E402  (limits: W-33)
import restart_gate                                       # noqa: E402  tools(), free_port()
import probe                                              # noqa: E402  child_import_error() (rev 6, re-check N5)

K2_MIN_CEILING = 12               # rev 5: GB's probe login + 10 K2 sessions + 1 retry inside one hour (spec 7.1)
LAYOUT = {1: "mono", 2: "stereo"}
VIDEO = re.compile(r"Stream #0:\d+\S*: Video: hevc\b.*?, (\d+)x(\d+)\b.*?, ([\d.]+) fps")
AUDIO = re.compile(r"Stream #0:\d+\S*: Audio: aac \(LC\).*?, (\d+) Hz, (mono|stereo)")
NOCODEC = re.compile(r"could not find codec parameters|unspecified size|unspecified sample", re.I)
WRAPPER = '''#!/usr/bin/python3 -I
import os, sys
a = sys.argv[1:]
a[a.index("-loglevel") + 1] = "info"                  # the helper's -loglevel error; nothing else changes
fd = os.open("%(work)s/ff.%%d.log" %% os.getppid(), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
os.write(fd, ("k2-argv " + " ".join(a) + "\\n").encode())
os.dup2(fd, 2)
os.execv("%(ff)s", ["%(ff)s"] + a)
'''


def input_streams(log: str) -> dict:
    """The helper ffmpeg's `Input #0` streams (until `Output #0` or `Stream mapping`), and any codec-parameter line."""
    sect, on = [], False
    for ln in log.splitlines():
        if ln.startswith("Input #0"):
            on = True
        elif ln.startswith(("Output #0", "Stream mapping")):
            on = False
        elif on:
            sect.append(ln)
    v = next((m for m in map(VIDEO.search, sect) if m), None)
    a = next((m for m in map(AUDIO.search, sect) if m), None)
    return {"video": (int(v[1]), int(v[2]), float(v[3])) if v else None,
            "audio": (int(a[1]), a[2]) if a else None,
            "nocodec": int(bool(NOCODEC.search(log)))}


def frames_in_10s(framecrc: str) -> int:
    """Decoded frames in the 10 s after the consumer's first one (framecrc: `#tb 0: a/b`, then `0, dts, pts, …`)."""
    tb, pts = None, []
    for ln in framecrc.splitlines():
        m = re.match(r"#tb 0: (\d+)/(\d+)", ln)
        if m:
            tb = int(m[1]) / int(m[2])
        elif tb and ln.startswith("0,"):
            pts.append(int(ln.split(",")[2]) * tb)
    return sum(1 for p in pts if pts[0] <= p < pts[0] + 10.0) if pts else 0


def judge(s: dict, switch: str, ref, published_ok: tuple) -> list:
    """Spec 7.1's pass list for one session: the reasons it fails, in a fixed order (empty: ok)."""
    why = []
    if ref is None:
        why.append("no reference")
    elif s["video"] is None or s["video"][:2] != ref[:2] or abs(s["video"][2] - ref[2]) > 0.01 * ref[2]:
        why.append("video")
    if s["audio"] != ((C.AUDIO_RATE, LAYOUT[C.AUDIO_CHANNELS]) if switch == "on" else None):
        why.append("audio")
    if s["nocodec"]:
        why.append("nocodec")
    want = ["video, recvonly, H265"] + (["audio, recvonly, MPEG4-GENERIC/%d" % C.AUDIO_RATE] if switch == "on" else [])
    if sorted(s["medias"]) != sorted(want):
        why.append("medias")
    if s["published"] not in published_ok:
        why.append("published")
    if ref is not None and s["frames10"] < 0.9 * ref[2] * 10:
        why.append("frames10")
    return why


def reference(fp: str, url: str):
    """(w, h, fps) of the video through go2rtc with ffprobe's default probe, or None."""
    out = subprocess.run([fp, "-v", "error", "-rtsp_transport", "tcp", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate", "-of", "csv=p=0", url],
                         capture_output=True, text=True, timeout=60).stdout.strip()
    m = re.fullmatch(r"(\d+),(\d+),(\d+)/(\d+)", out)
    return (int(m[1]), int(m[2]), int(m[3]) / int(m[4])) if m else None


def medias(api: int, name: str) -> list:
    """go2rtc's producer medias for <name> (as serve-ezviz-audio.test.sh's `t medias` reads them)."""
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with op.open("http://127.0.0.1:%d/api/streams?src=%s" % (api, name), timeout=5) as r:
        j = json.load(r)
    return sorted(m for p in (j.get("producers") or []) for m in (p.get("medias") or []))


def records(lp: Path) -> list:
    return ledger.read_path(lp) if lp.exists() else []


def wait_budget(lp: Path, latch: Path, lim) -> None:
    """Sleep until the helper's own policy allows an attempt, so no login is refused at the camera's door."""
    while True:
        d = policy.decide(records(lp), time.time(), latch_file=latch.exists(), limits=lim)   # W-33's signature
        if d.cls == "latched":
            print("k2-check: the camera is latched; no login tried", flush=True)
            sys.exit(3)
        if d.allow:
            return
        time.sleep(max(1.0, min(60.0, d.next_allowed - time.time() + 1.0)))


def session(t: dict, work: Path, name: str, lp: Path, env: dict) -> tuple:
    api, rtsp = restart_gate.free_port(), restart_gate.free_port()
    cfg = (work / "g.yaml").read_text().replace("API_PORT", str(api)).replace("RTSP_PORT", str(rtsp))
    (work / "g.run.yaml").write_text(cfg)
    url = "rtsp://127.0.0.1:%d/%s" % (rtsp, name)
    t0 = time.time() - 1.0                  # rev 5, m4: this session's records by time (gate.admit may trim the file)
    new = lambda: [r for r in records(lp) if r["t"] >= t0]   # noqa: E731
    g = cons = None
    try:
        g = subprocess.Popen([t["g"], "-config", str(work / "g.run.yaml")], env=env, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        time.sleep(1.0)
        cons = subprocess.Popen([t["ff"], "-v", "error", "-rtsp_transport", "tcp", "-i", url, "-map", "0:v:0", "-t",
                                 "20", "-f", "framecrc", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                start_new_session=True)
        pub, end = None, time.monotonic() + 60
        while pub is None and time.monotonic() < end and cons.poll() is None:
            pub = next((r for r in new() if r["ev"] == "published"), None)
            time.sleep(0.5)
        md = medias(api, name) if pub else []
        ref = reference(t["fp"], url) if pub else None
        try:
            out = cons.communicate(timeout=60)[0].decode(errors="replace")
        except subprocess.TimeoutExpired:
            os.killpg(cons.pid, signal.SIGKILL)
            out = cons.communicate()[0].decode(errors="replace")
        end = time.monotonic() + 30                        # no consumer left: go2rtc stops the helper (stop)
        while time.monotonic() < end and not any(r["ev"] in C.END_EVENTS for r in new()):
            time.sleep(0.5)
    finally:                                               # rev 5, m5: the consumer's group too (SIGTERM mid-session)
        for p in (cons, g):
            if p is not None and p.poll() is None:
                os.killpg(p.pid, signal.SIGTERM)
        for p in (cons, g):
            if p is not None:
                try:
                    p.wait(15)
                except subprocess.TimeoutExpired:
                    os.killpg(p.pid, signal.SIGKILL)
                    p.wait()
    evs = [r["ev"] for r in new()]
    logs = sorted(work.glob("ff.*.log"), key=lambda p: p.stat().st_mtime)
    log = logs[-1].read_text(errors="replace") if logs else ""
    for p in logs:
        p.unlink()
    s = {**input_streams(log), "medias": md, "published": (pub or {}).get("audio", "-"),
         "frames10": frames_in_10s(out)}
    return s, ref, evs


def fmt(name, k, n, switch, s, ref, why) -> str:
    v = "%dx%d@%g" % s["video"] if s["video"] else "-"
    au = "%d/%s" % s["audio"] if s["audio"] else "-"
    r = "%dx%d@%g" % ref if ref else "-"
    return ("k2-check %s s%d/%d switch=%s video=%s audio=%s ref=%s nocodec=%d medias=%s published=%s frames10=%d %s"
            % (name, k, n, switch, v, au, r, s["nocodec"], "|".join(s["medias"]) or "-", s["published"],
               s["frames10"], "ok" if not why else "FAIL " + ",".join(why)))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("state")
    ap.add_argument("camdir")
    ap.add_argument("name", choices=("cam1", "cam2"))
    ap.add_argument("switch", choices=("on", "off"))
    ap.add_argument("sessions", type=int, choices=range(1, 100))
    ap.add_argument("mode", choices=("strict", "silent-ok"))
    a = ap.parse_args(argv)
    if probe.child_import_error(sys.executable):                    # the helper must be THIS checkout's (probe.py S3)
        print("k2-check: wrong_checkout", flush=True)                # rev 6 (re-check N5): through test_checkout's guard
        return 2
    ok_pub = ("off",) if a.switch == "off" else (("on", "silent") if a.mode == "silent-ok" else ("on",))
    work = Path(tempfile.mkdtemp(prefix="k2-"))
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))          # finally: go2rtc's group, the work dir
    try:
        t = restart_gate.tools(work)                                  # 77 without the snap file or unsquashfs
        snap = work / "snap"
        (snap / "bin").mkdir(parents=True)
        shutil.copy(HERE.parents[1] / "spike" / "bin" / "ezviz-source", snap / "bin")
        (snap / "opt").mkdir()
        (snap / "opt" / "ezviz-py").symlink_to(Path(sys.executable).parents[1])   # the venv checked above
        ffd = snap / "usr" / "lib" / "ffmpeg" / "8.0" / "bin"
        ffd.mkdir(parents=True)
        (ffd / "ffmpeg").write_text(WRAPPER % {"work": work, "ff": t["ff"]})
        (ffd / "ffmpeg").chmod(0o755)
        (work / "data" / "ezviz").mkdir(parents=True)
        (work / "data" / "ezviz" / "cameras").symlink_to(Path(a.camdir).resolve())
        line = "exec:%s/bin/ezviz-source %s {output}%s#killsignal=15#killtimeout=5" % (
            snap, a.name, " audio" if a.switch == "on" else "")
        (work / "g.yaml").write_text('log: {exec: debug}\napi: {listen: "127.0.0.1:API_PORT"}\n'
                                     'rtsp: {listen: "127.0.0.1:RTSP_PORT"}\nwebrtc: {listen: ""}\nsrtp: {listen: ""}\n'
                                     'streams:\n  %s: "%s"\n' % (a.name, line))
        lp = Path(a.state) / "ezviz" / "state" / ("%s.ledger" % a.name)
        lim = limits.load(Path(a.state) / "ezviz" / "limits.json")      # rev 5, I1: W-33's ceiling for this state
        print("k2-check %s: ceiling logins_per_hour=%d source=%s" % (a.name, lim.logins_per_hour, lim.source),
              flush=True)
        if lim.source == "invalid" or lim.logins_per_hour < K2_MIN_CEILING:
            print("k2-check %s: the ceiling is under %d; no login tried" % (a.name, K2_MIN_CEILING), flush=True)
            return 2
        env = dict(os.environ, SNAP=str(snap), SNAP_DATA=str(work / "data"), SNAP_COMMON=str(Path(a.state).resolve()))
        fps, oks = set(), 0
        for k in range(1, a.sessions + 1):
            wait_budget(lp, lp.with_suffix(".latch"), lim)
            s, ref, evs = session(t, work, a.name, lp, env)               # rev 5, I2: no lock here
            if "auth_fail" in evs:
                print("k2-check %s s%d/%d: auth_fail; stopped (one attempt per go)" % (a.name, k, a.sessions), flush=True)
                return 77
            why = judge(s, a.switch, ref, ok_pub)
            if s["video"]:
                fps.add(s["video"][2])
            oks += not why
            print(fmt(a.name, k, a.sessions, a.switch, s, ref, why), flush=True)
        ok = oks == a.sessions and len(fps) == 1                    # one frame rate in every session (spec 7.1)
        print("k2-check %s: %s switch=%s sessions=%d ok=%d%s" % (a.name, "PASS" if ok else "FAIL", a.switch,
              a.sessions, oks, "" if len(fps) <= 1 else " fps differs between sessions"), flush=True)
        return 0 if ok else 1
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: Run them, see them pass:** `test_k2_check.py` (6 tests in 3 classes), `bash
  tests/ezviz/k2-check.test.sh`, shellcheck 0.11 on both shell files. *(rev 6, re-check N5)* Also
  `test_checkout.py` (its `test_every_isolated_child_goes_through_the_guard` refuses a module that runs
  `sys.executable, "-I"` itself, which is why `main()` calls `probe.child_import_error`). *(rev 6, re-check n2)*
  shellcheck: with CI's flags (`--severity=warning -x -e SC2148,SC2034,SC2164`), no output on either file; with
  default flags, `k2-check.sh` may show only info-level notes. It already carries the `# shellcheck
  source=tests/hub/lib-cameras.sh` directive (Step 3), and shellcheck 0.11 without `-x` still prints SC1091 (info)
  for it, as it does for `probe-run.sh`, which carries the same directive (measured 2026-12-10). Any warning or error
  at default flags fails the step. Then **a dry run against the fake camera** (no
  real camera; *(rev 5)* each command under `flock -w 3600 /tmp/claude-1000/chim-suites.lock`, since the tool takes
  no lock): a fresh temp state dir, a camera dir with one
  `cam1.conf` for `fakecam.py --code QZFAKECODEA --real-shape --es <clip> --audio <tone.adts>` on 127.0.0.1 (the
  clip and tone as `serve-ezviz-audio.test.sh` makes them, the file as its `start_fake` writes it), then `"$PY" -I tests/ezviz/k2_check.py <state> <camdir> cam1
  on 3 strict` and, in a second fresh state dir, `… off 3 strict`. Expected: three `ok` lines and `PASS` each (the
  budget spaces the sessions 60 s apart: about 3 minutes per run), `video=1920x1080@25`, with the switch on
  `audio=16000/mono`, `published=on`; and no `QZFAKECODEA`, `TESTCAM` or port number in the output. Record the lines
  in the commit body. *(rev 5)* Each run's first line is `k2-check cam1: ceiling logins_per_hour=60 source=default`
  (no `limits.json` in a fresh state dir). One more run with a state dir whose `ezviz/limits.json` is
  `{"logins_per_hour": 3}`: `the ceiling is under 12; no login tried`, exit 2, and the fake counts no login.

- [ ] **Step 5: Mutants:** *(rev 5)* the ceiling check removed → the `{"logins_per_hour": 3}` run tries a login
  (the fake counts 1, and the tool waits for the budget); `new()` keeping every record (`t0 = 0.0`) → the dry run's
  second session finds the first session's `published` record at once and reads medias and the reference before its
  own producer is up (its line FAILs or shows `published` before the helper's; record which). Then as in rev 4:
  the `Output #0` stop removed from `input_streams` → `test_the_output_section_is_not_read`;
  the audio check removed from `judge` → `test_each_failure_is_named`; `0.9` → `0.5` → `test_each_failure_is_named`
  (frames10); `published_ok` ignored → `test_each_failure_is_named`. End to end, once: a private copy of
  `k2_check.py` whose exec line never gets ` audio`, run with `on 1 strict` against the fake → its line `FAIL
  audio,medias,published` and the verdict `FAIL`, exit 1.

- [ ] **Step 6: Commit** — `test(ezviz): the K2 check, ffmpeg's input probe on a real camera (W-25 spec 7.1, D16)`.

---

### Task 13: make-config: record args and retention (§5.8, D10, Q5 option 1)

**Files:** Modify `tests/hub/make-config.sh` (ezviz mode, the self-check at `make-config.sh:175-177`),
`tests/hub/lib-cameras.sh` (reads the two new env-file lines); Test `tests/hub/make-config.test.sh`.

- **Where the values come from (A3 m8).** Both are lines in the private env file `$M7C_ENV_DIR/env`, read as
  `M7C_KEYFILE` is (`sed -n 's/^M7C_RECORD_AUDIO=//p' "$ENVF" | tail -n 1`, CR and one pair of quotes stripped). The
  shell's `M7C_RECORD_AUDIO`/`M7C_RETENTION` are **not read**. So a later run with a fresh shell cannot put retention
  back to `RD` or remove recorded sound by accident (spec §5.8, W-15 C6): the file is the one place, next to the
  cameras it names.
- `M7C_RECORD_AUDIO=<names>` (space-separated, each `cam1` or `cam2`, default empty; anything else is exit 2): in ezviz
  mode each listed camera gets `ffmpeg.output_args.record: preset-record-generic-audio-copy` **and** its input's
  `input_args: preset-rtsp-generic` (Task 1's gate mitigation). Every other camera's block is today's, byte for byte
  (no `output_args` key, `preset-rtsp-restream`).
- **The preset (A3 m1).** `preset-rtsp-generic` is Frigate 0.18.2's stock default input preset. It is the whole preset
  (it also adds `+discardcorrupt` and `-avoid_negative_ts make_zero`), but what makes the gate pass is its
  `-use_wallclock_as_timestamps 1`: R6's mutant (the generic preset without that option) fails the gate exactly as
  today's restream input does.
- `M7C_RETENTION=q5` (default empty = today's `RD` values; anything else is exit 2): `record.continuous.days = 0`,
  `record.motion.days = 1`, alerts and detections as today (`RD`).
- **The self-check (A3 m8).** The built-config check compares `continuous.days` with `CD` (`0` under `q5`, else
  `RD`) and, under `q5`, `motion.days` with `1`; the ezviz inputs check also asserts each camera's `input_args`
  (`preset-rtsp-generic` for a listed camera, `preset-rtsp-restream` otherwise). The `built:` line adds
  `, record audio: <names or none>, retention <q5|days>`.

- [ ] **Step 1: Failing tests** (A3 m2: as code; not dry-run), in `make-config.test.sh` after the e5 case:

```bash
# W-25 Task 13 (spec 5.8, D10, D14 2b); A3 m8: both values come from the private env file, never from the shell.
W25IN='[.cameras.cam1.ffmpeg.output_args.record, .cameras.cam1.ffmpeg.inputs[0].input_args, .cameras.cam2.ffmpeg.output_args.record, .cameras.cam2.ffmpeg.inputs[0].input_args] | map(tostring) | join(" ")'
run w0 M7C_SOURCE=ezviz --
check "w25 unset: no record args, restream on both (today)" "null preset-rtsp-restream null preset-rtsp-restream" "$(y w0 "$W25IN")"
check "w25 unset: continuous.days 1, no motion key" "1 null" "$(y w0 '[.record.continuous.days, .record.motion.days] | map(tostring) | join(" ")')"
PRE='printf "M7C_RECORD_AUDIO=cam1\n" >> "$T/$n/envd/env"' run w1 M7C_SOURCE=ezviz --
check "w25 cam1: exit 0" 0 "$(rc w1)"
check "w25 cam1: audio-copy + generic on cam1, cam2 as today" "preset-record-generic-audio-copy preset-rtsp-generic null preset-rtsp-restream" "$(y w1 "$W25IN")"
check "w25 cam1: cam2's block is byte for byte the unset one" "$(y w0 '.cameras.cam2' | sha256sum)" "$(y w1 '.cameras.cam2' | sha256sum)"
PRE='printf "M7C_RECORD_AUDIO=\"cam1 cam2\"\r\nM7C_RETENTION=q5\r\n" >> "$T/$n/envd/env"' run w2 M7C_SOURCE=ezviz --
check "w25 both + q5: exit 0" 0 "$(rc w2)"
check "w25 both: audio-copy + generic on both" "preset-record-generic-audio-copy preset-rtsp-generic preset-record-generic-audio-copy preset-rtsp-generic" "$(y w2 "$W25IN")"
check "w25 q5: continuous 0, motion 1, alerts and detections 1" "0 1 1 1" "$(y w2 '[.record.continuous.days, .record.motion.days, .record.alerts.retain.days, .record.detections.retain.days] | map(tostring) | join(" ")')"
has   "w25 q5: the built line says so" "record audio: cam1 cam2, retention q5" "$(O w2)"
run w3 M7C_SOURCE=ezviz M7C_RECORD_AUDIO=cam1 M7C_RETENTION=q5 --
check "w25 m8: the shell's variables are not read" "$(y w0 '.cameras, .record' | sha256sum)" "$(y w3 '.cameras, .record' | sha256sum)"
PRE='printf "M7C_RETENTION=x\n" >> "$T/$n/envd/env"' run w4 M7C_SOURCE=ezviz --
check "w25 retention x: exit 2" 2 "$(rc w4)"; hasnt "w25 retention x: nothing written" "m7c-new" "$T/w4/st/cmds"
PRE='printf "M7C_RECORD_AUDIO=cam3\n" >> "$T/$n/envd/env"' run w5 M7C_SOURCE=ezviz --
check "w25 unknown camera: exit 2" 2 "$(rc w5)"; hasnt "w25 unknown camera: nothing written" "m7c-new" "$T/w5/st/cmds"
```

- [ ] **Steps 2-4: fail, implement, pass;** then the whole `make-config.test.sh` (the e1-e5 cases unchanged) and
  shellcheck 0.11.
- [ ] **Step 5: Mutants:** the input preset left as `restream` for a listed camera → "w25 cam1: audio-copy + generic…"
  fails; `M7C_RETENTION` read from the shell as well (`${M7C_RETENTION:-$(sed …)}`) → "w25 m8: the shell's variables
  are not read" fails; the self-check's `CD` replaced by `RD` → w2 exits 5 (the built config failed its own check).
- [ ] **Step 6: Commit** — `test(hub): make-config record audio, generic input and Q5 retention (W-25 spec 5.8, D14)`.

#### Task 13 Part B (rev 4, spec D22): the gate's exec mode with the switch off

**Files:** Modify `tests/ezviz/restart_gate.py` (`main`'s `want_audio`, moved into a pure function); Test
`tests/ezviz/test_restart_gate.py`. One subagent with Part A or after it; its own commit and review.

**Why (findings R8 A).** The video-only baseline runs `--source exec` with the switch off. `main()` sets `want_audio`
for every exec run (`a.source == "exec"`), so such a run is judged on P0's `on -> silent -> on` order and on P4 (one
AAC stream in the last segment), and FAILS on both for a source that, by design, has no audio. R8 A's baseline read
P2 and P3b by hand for this reason. Rule (D22): in exec mode, a run whose published lines **all** say `off` (at least
one) wants no audio; a run with **no** published line, or with any `on` or `silent`, still wants audio (so a run
whose log was lost cannot pass for a video-only one).

- [ ] **Step 1: Failing test**, in `test_restart_gate.py`:

```python
class WantAudio(unittest.TestCase):                                         # rev 4, spec D22
    def test_exec_with_the_switch_off_wants_no_audio(self):
        self.assertFalse(rg.wants_audio("full", "exec", (), ["off", "off", "off", "off"]))

    def test_exec_without_a_published_line_still_wants_audio(self):        # a lost log is not a video-only run
        self.assertTrue(rg.wants_audio("full", "exec", (), []))

    def test_exec_with_any_audio_session_wants_audio(self):
        self.assertTrue(rg.wants_audio("full", "exec", (), ["off", "on", "off"]))
        self.assertTrue(rg.wants_audio("full", "exec", (), ["silent"]))

    def test_synth_and_record_video_as_before(self):
        self.assertTrue(rg.wants_audio("full", "synth", ("v", "av"), []))
        self.assertFalse(rg.wants_audio("full", "synth", ("v",), []))
        self.assertFalse(rg.wants_audio("video", "exec", (), ["on"]))

    def test_switch_off_run_passes_without_p0_order_and_p4(self):          # judge() as main() now calls it
        v = run(audio=rg.wants_audio("full", "exec", (), ["off"] * 5), played=["off"] * 5, streams="video\n")
        self.assertTrue(v["P0"])
        self.assertNotIn("P4", v)
```

  (`run` returns the verdict by item; an item `judge()` does not assess is absent, as
  `test_p4_only_when_audio_is_expected` reads it.) Run it: `AttributeError: … 'wants_audio'`.

- [ ] **Step 2: Implement** in `restart_gate.py`:

```python
def wants_audio(record: str, source: str, kinds, played) -> bool:
    """Whether the run is judged on P0's on -> silent -> on order and P4 (spec D22): never with --record video; in
    exec mode unless every published line (at least one) says off; in synth mode when a session has audio."""
    if record != "full":
        return False
    if source == "exec":
        return not (played and all(s == "off" for s in played))
    return any(k in ("av", "s") for k in kinds)
```

  and in `main()` the `want_audio = …` line moves below the `played = …` lines as
  `want_audio = wants_audio(a.record, a.source, kinds, played)`. The module docstring's exec-mode paragraph gains:
  "With the switch off (every published line `audio=off`) the run wants no audio: P0 asks for restarts only, P4 is not
  assessed (spec D22)."

- [ ] **Step 3: Pass**, then the whole `test_restart_gate.py` and `restart-gate.test.sh` under the lock.
- [ ] **Step 4: Mutants:** `return True` for exec (today's rule) → `test_exec_with_the_switch_off_wants_no_audio` and
  `test_switch_off_run_passes_without_p0_order_and_p4`; `return not all(s == "off" for s in played)` (an empty list
  wants no audio) → `test_exec_without_a_published_line_still_wants_audio`; `any(s == "off" …)` →
  `test_exec_with_any_audio_session_wants_audio`.
- [ ] **Step 5: Commit** — `fix(ezviz): the restart gate judges a switch-off exec run without audio (W-25 spec D22)`.

- [ ] **Step 6 (rev 5, review m3; spec D21, D22 rev 6): a lost ` audio` must not pass S3(d).** D22 lets a switch-on
  run whose ` audio` argument was lost (every `published` line `off`) pass without P0's order and P4. Two changes
  close that. First, the played states also come from the ledger's `audio` field and must agree with go2rtc's log.
  Second, S3(d)'s own check wants P0's `on -> silent -> on` and an `ok` P4 line.
  Failing tests first, in `test_restart_gate.py`:

```python
class Played(unittest.TestCase):                                            # rev 5, review m3; spec D21, D22
    def test_ledger_played_reads_the_audio_field(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d)
        (d / "cam1.ledger").write_text(
            '{"t": 1, "ev": "attempt", "dur": null}\n'
            '{"t": 2, "ev": "published", "dur": null, "audio": "on"}\n'
            '{"t": 3, "ev": "published", "dur": null}\n'                       # an older helper: skipped
            '{"t": 4, "ev": "published", "dur": null, "audio": "silent"}\n'
            '{"t": 5, "ev": "published", "dur": null, "audio": "off"')        # a torn last line is not a record
        self.assertEqual(rg.ledger_played(d / "cam1.ledger"), ["on", "silent"])
        self.assertEqual(rg.ledger_played(d / "none.ledger"), [])

    def test_played_states_must_agree(self):
        self.assertEqual(rg.played_states(["on", "silent"], ["on", "silent"]), ["on", "silent"])
        self.assertEqual(rg.played_states([], ["off", "off"]), ["off", "off"])      # no debug log: the ledger
        self.assertEqual(rg.played_states(["on"], []), ["on"])
        self.assertIsNone(rg.played_states(["off", "off"], ["on", "on"]))           # they disagree: INVALID
```

  In `restart_gate.py`:

```python
def ledger_played(path) -> list:
    """exec mode (spec D21): the `audio` of each `published` record in the helper's ledger, in order. Only
    newline-terminated lines are records; a record without the field (an older helper) is skipped."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return []
    out = []
    for line in data.split(b"\n")[:-1]:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("ev") == "published" and r.get("audio") in ("on", "silent", "off"):
            out.append(r["audio"])
    return out


def played_states(log_states: list, ledger_states: list):
    """exec mode (spec D21, D22; review m3): the sessions' audio states from go2rtc's log and from the ledger. Either
    alone when the other is empty; None when both have states and they differ (the run is INVALID)."""
    if log_states and ledger_states and log_states != ledger_states:
        return None
    return log_states or ledger_states
```

  and in `main()`, the exec branch:

```python
        else:
            played = played_states(published_states((work / "go2rtc.log").read_text(errors="replace")),
                                   ledger_played(Path(a.starts_ledger)))
            if played is None:
                print("restart-gate: INVALID source=exec: the ledger's published audio and go2rtc's log disagree")
                return 2
```

  In `serve-ezviz-audio.test.sh`'s `scen_S3d`, the exec line's ` audio` becomes a variable (`arg=" audio"; [ "$mode"
  = noaudioarg ] && arg=""`, used as `--exec "$E/snap/bin/ezviz-source cam1 {output}$arg"`), and the predicate,
  computed once before the `case`, counts three lines:

```bash
  pred=$(( $(printf '%s\n' "$out" | grep -Ec '^restart-gate: PASS source=exec .* restarts=[3-9]$') \
         + $(printf '%s\n' "$out" | grep -c '^restart-gate: ok   P0 >= 3 restarts, on -> silent -> on ') \
         + $(printf '%s\n' "$out" | grep -c '^restart-gate: ok   P4 ') ))
  case "$mode" in
    gate)
      check "S3(d) GATE (D14): restart_gate --source exec on the real helper: PASS ... restarts=[3-9], P0 names on -> silent -> on, P4 ok (rev 5, m3), exit 0 [rc=$rc; $(printf '%s\n' "$out" | tail -1)]" \
        "3 0" "$pred $rc" ;;
    noaudioarg)
      check "S3dm5 (rev 5, review m3): the exec line without ' audio' -> restart_gate may PASS by D22, but S3(d)'s own check does not [rc=$rc; $(printf '%s\n' "$out" | tail -1)]" \
        0 "$([ "$pred" = 3 ] && echo 1 || echo 0)" ;;
```

  run as `scen_S3d S3dm5 noaudioarg` in the S3(d) mutant wave; `EXPECTED` +3 (package, verdict, teardown).
  Run: `test_restart_gate.py` OK; then `W25_ONLY='scen_S3d S3d gate'` and `W25_ONLY='scen_S3d S3dm5 noaudioarg'` under
  the lock, both all `ok`. Mutants: `played_states` returning `log_states` always →
  `test_played_states_must_agree`; the predicate back to the PASS line only (want `1 0`, revision 4's) → S3dm5's
  check FAILs (restart_gate's PASS alone satisfies it). Commit: `fix(ezviz): S3(d) wants the audio items and a
  ledger that agrees (W-25 review m3, spec D21, D22)`.

#### Task 13 Part C (rev 5, review I6; spec D19 rev 6): the real-to-silence handover

**Files:** Test `tests/ezviz/test_audio.py`; `tests/ezviz/serve-ezviz-audio.test.sh` (`HANDOVER_MAX`, a `tap`
helper, a ~~`W25_FCMD_INPUT`~~ *(rev 6, re-check N2)* `W25_FCMD_NOWALL` knob); Modify `spike/ezviz/ezviz_source/audio.py` **only if** the cause is there;
`docs/w25-findings.md`. One subagent after Part B; its own commit and review.

**The line (review I6, 1 of 1 run):** at the Frigate-shaped consumer, `[aost#0:1/copy] Non-monotonic DTS; previous:
644782, current: 644780`, at 40.3 s, where the fake's second audio gap (`--audio-gap 40:30`) starts and the helper
hands over from real audio to the silence fill; a 2-tick (0.125 ms) step back. The fresh consumer had 0. Task 11
Step 10 allows ~~at most 1 such line (`HANDOVER_MAX=1`)~~ *(rev 6, re-check N1)* the burst's shape (audio, 39-43 s,
each at most one AAC frame back, at most `HANDOVER_MAX=16`); this part finds the cause and sets it to 0, or keeps it
with the reason. *(rev 6, re-check N1)* The re-check's second run logged 4 lines there (one burst); with `generic`
the counts so far are 1, 0 and 4 in 3 runs, with `restream` 0 in 1.

**What "our code" is here:** the helper (`AudioTrack`'s PTS, `TsMuxer`'s TS) and the helper's ffmpeg with the argv
the spec pins (the encode, `-muxdelay 0`). Outside our code: go2rtc's relay and the consumer's own time stamping
(`preset-rtsp-generic`'s `-use_wallclock_as_timestamps 1`, Frigate's preset).

- [ ] **Step 1: Pin the handover in `AudioTrack`, test first.** In `test_audio.py`, class `Track`:

```python
    def test_fill_after_real_audio_starts_one_frame_after_the_last_real_frame(self):   # rev 5, review I6
        t, clk = make_track_clock()
        t.start((16000, 1), 0); t.on_video(0, 0, False)
        reals = []
        for k in range(10):                                      # 10 real frames, one every 64 ms
            reals += [p for _, p in t.on_audio(b"\x01", 1024 * k)]
            clk.t += 0.064
            v = round(clk.t * 90000)
            self.assertEqual(t.on_video(v, v, False), [])        # real audio flowing: no fill
        fill = []
        for k in range(1, 51):                                   # 2 s of video, no audio: the gap opens after 1 s
            clk.t += 0.04
            v = round(clk.t * 90000)
            fill += [p for _, p in t.on_video(v, v, False)]
        self.assertEqual(fill[0], reals[-1] + FRAME)             # the handover: no overlap, no hole
        self.assertEqual({b - a for a, b in zip(fill, fill[1:])}, {FRAME})
        self.assertEqual({b - a for a, b in zip(reals, reals[1:])}, {FRAME})
```

  Run it. **If it fails**, the cause is in `AudioTrack`: this is the failing test; fix `audio.py` minimally, run
  the whole helper suite, then go to Step 4 with "the cause was ours". **If it passes** (the arithmetic is exact by
  construction, `_frame` = 5760), keep it as the pin and go on.

- [ ] **Step 2: The helper's own TS at the handover.** A `tap` helper in `serve-ezviz-audio.test.sh` puts `tee`
  between the helper and its ffmpeg child, so the helper's TS lands in a file:

```bash
# tap E (rev 5, Task 13 Part C): the helper's ffmpeg child reads its stdin through tee; the TS goes to $E/helper.ts
tap() {
  local b=$1/snap/usr/lib/ffmpeg/8.0/bin
  rm -f "$b/ffmpeg"
  printf '#!/bin/sh\ntee -a %s | exec %s "$@"\n' "$1/helper.ts" "$FF" > "$b/ffmpeg"; chmod 755 "$b/ffmpeg"
}
```

  `scen_S3b` calls it after `mkenv` only on request: `[ "${W25_TAP:-}" = 1 ] && tap "$E"` (default unset: no
  change). Run
  `W25_TAP=1 W25_ONLY='scen_S3b S3b none' W25_KEEP=/tmp/claude-1000/w25-handover flock -w 3600
  /tmp/claude-1000/chim-suites.lock bash tests/ezviz/serve-ezviz-audio.test.sh` three times (a fresh `W25_KEEP`
  dir each). Per run, the audio PTS of the helper's TS and the steps that are not exactly one frame:

```bash
"$FP" -v error -select_streams a:0 -show_entries packet=pts -of csv=p=0 <keep>/S3b/helper.ts \
  | awk 'NR > 1 && $1 - p != 5760 {printf "%.3f s step %d\n", p / 90000, $1 - p} {p = $1}'
```

  Expected: forward steps only (the snap at the first real frame after 20 s, the re-anchor after 70 s); **none** at
  the real-to-silence handover near 41 s. A step back, or a step under 5760, near the handover: the cause is ours
  (`AudioTrack` or `TsMuxer`). Write a unit test that reproduces the measured numbers (failing), fix, Step 4.

- [ ] **Step 3: The push stream, then the consumer.**
  - The fresh consumer's framecrc (stream 1, `#tb 1: 1/16000`, kept in `<keep>/S3b/s3b.fresh.fc`): the DTS steps in
    39-43 s must be exactly 1024. A shorter step there is the helper's ffmpeg (its encode or its RTP packing, the
    argv the spec pins): our code, but not the helper's Python. **STOP** and report the numbers to the controller:
    the fix changes the pinned argv, which is a spec decision.
  - If the push is clean: the Frigate-shaped consumer with and without wall-clock time stamps. ~~A knob in `t.py`'s
    `fcmd`: `restart_gate.frigate_cmd(ff, url, os.environ.get("W25_FCMD_INPUT", "generic"), segdir)` (default
    `generic`: no change; `restream` drops the wall-clock option). Run `scen_S3b S3b none` three times with
    `W25_FCMD_INPUT=restream` and three more with the default~~ *(rev 6, re-check N2: `restream` differs from
    `generic` in four options, so it cannot isolate the wall clock)*. The second arm is the one-option cut: S3dm1's
    private `restart_gate.py`, the real one with only `-use_wallclock_as_timestamps 1` cut from `INPUTS["generic"]`.
    A knob in `scen_S3b`, around its `fcmd` call (default unset: no change; add `d` to `scen_S3b`'s `local` line):

```bash
  local fdir=$REPO/tests/ezviz
  if [ "${W25_FCMD_NOWALL:-}" = 1 ]; then   # rev 6 (re-check N2): S3dm1's one-option cut, for Task 13 Part C
    mkdir -p "$E/rg"; cp "$REPO/tests/ezviz/restart_gate.py" "$E/rg/restart_gate.py"
    sed -i 's/, "-use_wallclock_as_timestamps", "1"\],$/],/' "$E/rg/restart_gate.py"
    d=$(diff "$REPO/tests/ezviz/restart_gate.py" "$E/rg/restart_gate.py")
    check "$id: private restart_gate.py = the real one with only -use_wallclock_as_timestamps 1 cut from INPUTS[\"generic\"] (W25_FCMD_NOWALL) [$(printf '%s' "$d" | grep '^>' | tr -s ' ')]" \
      "1 1 1" "$(printf '%s\n' "$d" | grep -c '^>') $(printf '%s\n' "$d" | grep -c '^<.*"-use_wallclock_as_timestamps", "1"\],$') $(printf '%s\n' "$d" | grep -c '^>.*"-timeout", "10000000"\],$')"
    fdir=$E/rg
  fi
  mkdir -p "$E/segs"; mapfile -d '' fc < <(t fcmd "$FF" "$(url "$E")" "$E/segs" "$fdir")
```

    (`fcmd` puts its 4th argument first on `sys.path`, and `restart_gate.py` imports only the standard library, so
    the private copy is the one imported; the `sed` and the diff check are `scen_S3d`'s `nowallclock` lines.) Run
    `scen_S3b S3b none` six times with `W25_FCMD_NOWALL=1` and six times with the default, alternating, each through
    `W25_ONLY` under the lock (about 1.5 min each), and count the handover lines (`evidence - S3b: K1 lines … at the
    handover <h>`) of all 12 runs.

- [ ] **Step 4: The verdict, written into the test's `HANDOVER_MAX` comment and the findings ("R11. The
  real-to-silence handover").**
  - **The cause was ours** (Step 1 or 2): fixed with its failing test first. Set `HANDOVER_MAX=0`, then run the whole
    `serve-ezviz-audio.test.sh` under the lock: S3(b) `ok` with 0 lines.
  - **Outside our code:** the helper's TS and the push are clean, and the line shows only with `generic` (wall clock)
    and never with ~~`restream` across the 3 + 3 runs~~ *(rev 6, re-check N2)* the one-option cut across the 6 + 6
    runs. Keep `HANDOVER_MAX=16` *(rev 6, re-check N1; was 1)*; the comment says why: "the helper's TS
    and the pushed stream step exactly one frame here; the consumer's wall-clock stamps (Frigate's
    `preset-rtsp-generic`, chosen by D14 2b) make the step back. The silence fill writes the gap's first second at
    once when the gap opens (spec §5.5), so its frames arrive together, which wall-clock stamping cannot spread."
  - **Not reproduced** in the ~~6~~ *(rev 6)* 12 runs, or the line also shows with ~~`restream`~~ *(rev 6, N2)* the
    one-option cut while the helper's TS and the push are clean: no cause is named. Report the runs to the
    controller; `HANDOVER_MAX` stays ~~1~~ *(rev 6, N1)* 16 until he rules (the
    ruling allows a tolerance only for a cause outside our code).
  - Commit: `test(ezviz): the real-to-silence handover, cause and allowance (W-25 review I6, spec D19)`; any fix to
    `audio.py` is its own commit before it, `fix(ezviz): …`.

---

### Task 14: Branch close-out

- [ ] **Step 0 (rev 4, spec D16; rev 5, review I7): the 13.0-s first segment, explained before the final review.**
  *(rev 5)* The rev-4 step measured the first segment file's **appearance** (`segs.txt` line 1, 2.0 s in the
  review's run), so no set could ever exceed 12.0 s and its rule landed in no branch. R8's 13.0 s is the first
  segment's **length**: line 2 minus line 1 (the review's gate run: `2.0 15.0 25.0 …`, so 13.0). This step replaces
  it.

  **The runner.** A scenario in `serve-ezviz-audio.test.sh`, called only through Task 11's `W25_ONLY` knob, and a
  `mkenv` case without K2 (after Task 12c's `budget` form):

```bash
    budget+noK2) sed -i -e 's/^SPACING_S = 60$/SPACING_S = 1/' -e 's/^LADDER_S = (60, 300, 900)$/LADDER_S = (1, 1, 1)/' "$P/constants.py"
            limits60 "$E"
            sed -i 's/^ANALYZE = \["-analyzeduration", "500000"\]$/ANALYZE = []/' "$P/output.py"
            want='> SPACING_S = 1|> LADDER_S = (1, 1, 1)|> ANALYZE = []|' ;;
```

```bash
# scen_first ID MUT SWITCH (plan Task 14 Step 0; only through W25_ONLY): one gate-shaped run of 40 s against the fake,
# and the first segment's LENGTH (segs.txt line 2 - line 1) as an evidence line. MUT: budget (K2) | budget+noK2.
scen_first() {
  local id=$1 mut=$2 sw=$3 E=$T/$1 arg="" len rc
  mkenv "$id" "$mut"
  [ "$sw" = on ] && arg=" audio"
  start_fake "$E" --es "$CLIP" --real-shape --audio "$TONE" --close-after-s 25 --desc43-sessions 1,0,1,1,1
  mkdir -p "$E/tmp"
  # shellcheck disable=SC2016  # $0 and $@ belong to the inner sh
  spawn "$E/pg.gate" "$E/gate.out" "$E/gate.err" sh -c '"$@"; echo "$?" > "$0"' "$E/gate.rc" \
    env TMPDIR="$E/tmp" SNAP="$E/snap" SNAP_DATA="$E/data" SNAP_COMMON="$E/common" "$PY" -I "$REPO/tests/ezviz/restart_gate.py" \
    --source exec --exec "$E/snap/bin/ezviz-source cam1 {output}$arg" --starts-ledger "$(ledger "$E")" --input generic \
    --record full --keyint-s 2 --run-s 40 --keep > /dev/null
  wait_gone "$(cat "$E/pg.gate")" 200
  len=$(awk 'NR == 1 {a = $1} NR == 2 {printf "%.1f", $1 - a}' "$E"/tmp/w25-gate-*/segs.txt 2>/dev/null)
  echo "evidence - first-segment $id mut=$mut switch=$sw length=${len:--}"
  check "$id: two segments seen, so the first one's length is measured" 1 "$([ -n "$len" ] && echo 1 || echo 0)"
  local lf; lf=$(stop_group "$(cat "$E/pg.fake")")
  check "$id: teardown, groups empty" "0 0" "$lf $(pgrep -fc -- "$E/tmp")"
}
```

  The gate's own verdict does not matter here (40 s hold one restart at most); only `segs.txt`'s first two lines.
  `--run-s 40` is enough: only the first two segments count (review I7).

  **The runs: three sets of 6, all the same day, interleaved,** on the laptop, each under the lock:

```bash
K=/tmp/claude-1000/w25-first; mkdir -p "$K"; : > "$K/lengths.txt"
for k in 1 2 3 4 5 6; do
  for c in "F1n$k budget+noK2 off" "F2k$k budget off" "F3a$k budget on"; do
    W25_ONLY="scen_first $c" flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/ezviz/serve-ezviz-audio.test.sh \
      | grep '^evidence - first-segment' >> "$K/lengths.txt"
  done
done
```

  Set 1 (`F1n`): video only, no K2. Set 2 (`F2k`): video only, K2. Set 3 (`F3a`): sound on, K2: six new runs,
  always, not R8's four (review I7). Per set, `n` = the runs whose first segment is **over 12.0 s**.

  **The rule, total, written down before the runs** (spec D16 rev 6). All 18 lengths are reported in every branch.
  - **(d)** `n1 = n2 = n3 = 0`: not reproduced in 18 runs. Recorded; K2 stays; unexplained.
  - **(b)** `n2 − n1 ≥ 2`: K2 makes it clearly more frequent (for example 1/6 → 6/6), so it is **K2's effect**, even if
    the baseline shows it too. K2 stays inside D15's 20 s. The effect goes to the K2 check as a named risk: Task 4
    Step 5c's findings entry names it, and spec Risk R8's list gains it at the next spec revision. Reported to the
    controller before the final review.
  - **(c)** not (b), and `n3 − n1 ≥ 2`: sound with K2 makes it more frequent; as (b).
  - **(a)** otherwise: every K2 set is within one run of 6 of the baseline, and at least one run shows it. It is a
    Frigate-shaped start-up effect (its probe, the first keyframe, the first 10-s segment); K2 stays.

  This step changes no bound and no argv. Record the 18 lengths, each set's `n`, min, median and max, and the branch
  in `docs/w25-findings.md` under "R10. The first segment"; commit the scenario and the findings together:
  `test(ezviz): the first segment's length with and without K2 (W-25 spec D16, review I7)`.

- [ ] **Step 1:** the whole helper suite, every `tests/*.test.sh` and `tests/*/*.test.sh` touched, shellcheck 0.11
  as CI runs it (`.github/workflows/lint-test.yml` targets), and `restart-gate.test.sh` under the lock. All green.
- [ ] **Step 2:** `git merge origin/main` into the branch; resolve by adapting this branch's code to main's shape;
  re-run Step 1.
- [ ] **Step 3:** report on the item (ref, commit, the run outputs); a fresh reviewer does the whole-branch review;
  one fix wave; a scoped re-review. Do not push without the controller's word; never merge.

---

### Task 15: GB's values into the constants (after Task 4)

**Files:** Modify `constants.py`, `aac.SILENT_AU` (if GB's pair is not 16000/1), `fakecam.py` (the 0x43 shape, the
shared/independent epoch), `tests/ezviz/test_audio.py` (`test_constants_match_findings`).

- [ ] **Step 1: Failing test** `test_constants_match_findings`: parse the `chosen:` JSON of both GB lines in
  `docs/w25-findings.md`; assert they agree with each other, and `AUDIO_RATE`, `AUDIO_CHANNELS`, `AUDIO_CLOCK`,
  `AUDIO_BITRATE` equal them (W-23's TIMESTAMP_MODE test is the model).
- [ ] **Step 2: See it fail** if GB differs from the defaults (if GB found 16000/1/arrival/32, it passes at once:
  record that, and the step is done).
- [ ] **Step 3:** set the constants; regenerate the silent frame for a new pair (Task 6 Step 1); the fake camera's
  0x43 length from GB's `desc43.len`. Write each camera's IDR interval (GB's `idr.med_s`/`idr.max_s`) into
  `docs/w25-findings.md` with the hub reading of P2's bound, `10 + idr.max_s` s (A3 m14): H3 checks against it.
  *(rev 4, spec D15: the hub reading is `10 + idr.max_s + 8` s, one helper restart's outage included.)*
- [ ] **Step 4:** re-run Tasks 6, 8, 10, 11 (S1, S2, S3 including the gate S3(d)).
- [ ] **Step 5: Commit** — `feat(ezviz): audio constants from gate GB (W-25 S4)`.

---

## Hub steps **«his go»** (after Task 14's review and his merge; the deploy itself is his)

Each step is its own go. None runs before S3(d) passed (Task 11) and GB passed (Task 4) *(rev 5, review I8: and
Task 4 Step 5c's K2 verdict is in: K2 PASS on all four runs, or K2 dropped in the build. With his answer 2 in Task 4
Step 1, the deploy waits for the deferred K2 check)*.

- **H1 (S6, before the switch).** After his deploy of the merged snap: both cameras `published audio=off`, fps as
  before, 1 `login_ok` each. *(rev 4, spec D21: the evidence is the ledger, not a debug log:
  `M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> bash tests/hub/ezviz-ledger.sh --since <the deploy's epoch>` ends
  each camera's line with `audio_last=off audio_since=off:1`; no go2rtc debug logging is turned on on the hub.)* Then the encode bound: `/snap/frigate/current/usr/lib/ffmpeg/8.0/bin/ffmpeg -f lavfi -i
  sine=r=16000:d=60 -c:a aac -b:a <AUDIO_BITRATE> -f null -` under `/usr/bin/time -f '%U %S'`; report (user + sys) / 60 s
  as the per-camera fraction of one core (m4, n2).
- **H2 (S6, D10 order).** One Frigate restart, after a backup of `config.yml`, applies all of these together:
  - on both cameras, `output_args.record: preset-record-generic-audio-copy`;
  - on both cameras, the input's `input_args: preset-rtsp-generic` (Task 1's gate mitigation, D14). A3 m1: this is
    Frigate's stock default input preset; of its options, `-use_wallclock_as_timestamps 1` is the one the gate needs
    (R6's mutant without it fails as today's restream input does);
  - `record.continuous.days: 0` and `record.motion.days: 1` (Q5 option 1).

  Then check that detect runs at 5 fps on both cameras and that segments land. Then `sudo snap set frigate ezviz.cam1.audio=on ezviz.cam2.audio=on` (the real names).
  *(rev 5, review I1)* **Before the go2rtc restart:** the deployed helper has W-33's ceiling, so read the `limits`
  line, as in Task 4 Step 2 (rev 5): `ezviz-ledger.sh --since $(( $(date +%s) - 3600 ))` → exit 0, no `latched=1`,
  `limits logins_per_hour=<L> source=<file|default>`, and per camera `L − attempts_since ≥ 1`. The rev-3 text below
  is the pre-W-33 form, kept as the record.
  ~~**Before the go2rtc restart (A3 m13; rev 3, n1):**~~ read the deployed helper's cap `CAP` as in Task 4 Step 2
  (`M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> bash tests/hub/ssh-exec.sh exec "grep -E '^CAP_ATTEMPTS = [0-9]+$' /snap/frigate/current/opt/ezviz-py/lib/python3.12/site-packages/ezviz_source/constants.py"`), then the ledger,
  `M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> bash tests/hub/ezviz-ledger.sh --since $(( $(date +%s) - 3600 ))`:
  exit 0, no `latched`, and, per camera, `CAP − attempts in the last hour ≥ 1` (H1's deploy logged in too; the
  restart adds 1). Otherwise wait until the oldest attempt leaves the hour. Then one go2rtc
  restart: `published audio=on aac/<rate>/<ch>`, exactly 1 `login_ok` per camera, fps unchanged, detect running.
  *(rev 4, spec D21: read from `ezviz-ledger.sh --since <the restart's epoch>`: `audio_last=on audio_since=on:1` and
  `login_ok_since=1` per camera. `silent` there means the camera's 0x43 came after the first IDR: report it, it is
  not a pass.)*
- **H3 (S7).** S3(d)'s "a segment at least every 12 s" reads, on the hub, `10 + <the camera's IDR interval>` s
  (A3 m14; GB's `idr.max_s`, written by Task 15). *(rev 4, spec D15: `10 + idr.max_s + 8` s; the 8 s apply only to a
  gap that holds a helper restart, but H3 reads the one bound for every gap, as the gate does.)* A new segment of each camera: ffprobe stream counts only (one AAC); a 10-minute window with no motion
  and no review item leaves no segment in storage.
  *(rev 5, review m1; spec D15 rev 6)* Three readings change:
  - **The hub's outage, not the laptop's 8 s.** From the hub's ledgers (read-only; ledgers hold no host, serial or
    login), per camera: for every `published` record ~~whose session's `attempt` came within 120 s of the previous
    end record (a restart, not a budget wait)~~ *(rev 6, re-check N4, the controller's ruling: classified by the
    previous session's end event. A `stop` end (go2rtc stopped the helper) is a **restart**; any other end
    (`session_end`, `net_fail`, `output_end`, …) is **budget-delayed**, because W-33's ladder makes the next login
    after it wait `LADDER_S[0]`, 60 s, by design; a 120-s cutoff counted those waits as outages)*, the time from that
    end to the `published`. Two sets: the W-23 soak's sessions (no K2) and the sessions since the deploy (K2). The
    command:

```bash
for c in cam1 cam2; do
  M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> bash tests/hub/ssh-exec.sh exec "cat /var/snap/frigate/common/ezviz/state/$c.ledger" \
    | PYTHONPATH=spike/ezviz python3 -P -B -c '
import statistics, sys
from ezviz_source import constants as C
from ezviz_source.ledger import parse
cam, since = sys.argv[1], float(sys.argv[2])
recs, out, end, end_ev, att = parse(sys.stdin.buffer.read()), {}, None, None, None
for r in recs:
    if r["ev"] in C.END_EVENTS:
        end, end_ev = r["t"], r["ev"]
    elif r["ev"] == "attempt":
        att = r["t"]
    elif r["ev"] == "published" and end is not None and att is not None and att >= end:
        kind = "restart" if end_ev == "stop" else "delayed:" + end_ev     # rev 6 (re-check N4): by the end event
        out.setdefault((kind, "since" if r["t"] >= since else "before"), []).append(r["t"] - end)
for (kind, k), v in sorted(out.items()):
    print("outage %s %s %s: n=%d median=%.1f max=%.1f" % (cam, kind, k, len(v), statistics.median(v), max(v)))
' "$c" <the deploy epoch>
done
```

    The hub's P2 bound is `10 + idr.max_s + max(8, the larger max)` s *(rev 6, N4: the larger `restart` max)*; P3b's
    10 s stays, and a `restart` outage over 10 s on the hub is reported as a finding at once ~~(it trips Frigate's own
    `-timeout`, spec D15)~~ *(rev 6, re-check C1: D15's bound, not Frigate's limit; spec D15 rev 7)*.
  - **A restart the budget delays** (~~the spacing, the ladder: its `attempt` more than 120 s after the end~~
    *(rev 6, N4)* any `delayed:<end event>` line: an end other than `stop`) is judged apart: its gap against
    `10 + idr.max_s + that restart's own end-to-`published` time`.
  - **Segments under Q5 option 1** (`continuous.days: 0`): a segment without motion never reaches storage, so the
    gaps are read in Frigate's segment cache: every 5 s for 10 minutes, ~~`ls --full-time`~~ *(rev 6, re-check n6)*
    `ls` of `/tmp/snap-private-tmp/snap.frigate/tmp/cache` on the hub (`FRIGATE_CACHE_DIR=/tmp/cache` in the snap's
    private tmp; docs/m2-findings.md; the path is confirmed on the hub before the first reading), each camera's
    `.mp4` files ~~by the time each is first seen~~ *(rev 6, re-check n6)* by the start time in each name: Frigate
    names a cache segment `<camera>@<start>.mp4` with `CACHE_SEGMENT_FORMAT` `%Y%m%d%H%M%S%z` (Frigate 0.18.2
    `frigate/const.py`, `config/camera/camera.py`; `record/maintainer.py` parses it back), so the gaps come from the
    names, to the second, with no sampling race; the 5-s listing only has to see each name once before Frigate moves
    or drops it.
- **H4 (S8, S9 «his ears»).** He listens in Frigate's live view and in HA. Before S9 the agent records HA's `go2rtc:`
  configuration, the integration's WebRTC option and the path (a), (b) or (c).
- **H5 (S10).** The 24-hour soak with sound on: W-23 S8's bounds (except 24/7 coverage), `skew_ms` within ±200 ms,
  the CPU table against the W-23 soak.
  - *(rev 4, spec D16, S10): the K2 check repeated on the hub.* Each helper session in the soak runs the K2 argv with
    the switch on. Per camera, at least 10 sessions must be judged; the soak's own sessions (each go2rtc restart or
    camera-side end starts one) count, and only if fewer than 10 happen, top-up go2rtc restarts are added, each
    inside the deployed ~~cap read as in H2 (`CAP − attempts in the hour ≥ 1`)~~ *(rev 5)* ceiling read as in H2 (the
    `limits` line, `L − attempts_since ≥ 1`), named with their count in the go for H5. Per
    session, read on the hub through `tests/hub/ssh-exec.sh` (no ffmpeg log is read there; the helper's ffmpeg logs
    at `error`):
    - the ledger: a new `published` record with `audio=on` (`ezviz-ledger.sh --since <session start>`);
    - go2rtc's producer medias: `curl -s 'http://127.0.0.1:1984/api/streams?src=<cam>'` → exactly `H265` and
      `MPEG4-GENERIC/<AUDIO_RATE>`;
    - ffprobe through go2rtc: `/snap/frigate/current/usr/lib/ffmpeg/8.0/bin/ffprobe -v error -rtsp_transport tcp
      -show_entries stream=codec_name,width,height,r_frame_rate,sample_rate,channels -of csv=p=0
      rtsp://127.0.0.1:8554/<cam>` → hevc at the size and fps ~~GB recorded~~ *(rev 5: the laptop K2 check's `ref=`
      recorded; GB records no size)* for the camera, and aac at
      `<AUDIO_RATE>`/`<AUDIO_CHANNELS>`;
    - Frigate's `camera_fps` for the camera (`http://127.0.0.1:5001/api/stats`, the internal port with the
      `Remote-User`/`Remote-Role` headers, as `tests/hub/ha-check.sh` reads it) at least 0.9 × the camera's **detect**
      fps (5) within 30 s of `published`. Spec S10 says "0.9 × its fps"; Frigate's `camera_fps` counts the frames of
      the detect ffmpeg, whose output runs at `detect.fps`, so the camera's own fps (GB's) could never be reached. The
      plan reads it as the detect fps; the reviewer may rule otherwise.
    One failed session ends the K2 check: K2 is dropped (Task 4 Step 5c's change, a new build, his deploy), the bounds
    stay. Switch-off sessions on the hub are S6's (H1), not part of this count. The per-session rows go into the soak
    report.
- **Rollback** is spec §15, in its order; undoing H2 also puts each camera's `input_args` back to
  `preset-rtsp-restream`. *(rev 4: spec §15 step 5, "K2 off", is a code change (`ANALYZE = []`) and a new build, not a
  hub setting.)*

---

## Fix log (A3)

The plan review A3 (W-25 slot 3, 2026-12-09, approve_with_changes on 32c879e). Every item below is marked in place.
Dry runs were on the laptop under `flock -w 3600 /tmp/claude-1000/chim-suites.lock`, with the snap's ffmpeg n8.1.1
and go2rtc 1.9.14 on loopback, against scratch prototypes on a copy of `origin/main` 05323ac; no hub, no camera.

| Item | Change | Where | Evidence |
|---|---|---|---|
| I1 | `judge()` asserts P0: at least 3 restarts and, with audio, `on` → `silent` → `on` in session order (synth: `--sessions`; exec: the helper's `published audio=` lines in go2rtc's log). A run whose source never started is INVALID, exit 2. The wrapper treats exit 2 as a failure and requires `restarts=[3-9]` | Task 1 (harness, test, wrapper, mutant table), Task 11 S3(d) and Step 3 | 19 tests OK; P0-removed mutant fails 3 tests incl. `test_zero_restarts_fails_p0`; 10 of 10 mutants caught; synthetic gate `PASS … restarts=4`, `ok - restart-gate.test`, rc 0 |
| I2 | GB is one `snap stop frigate.go2rtc`, cam1, cam2 only if cam1 passed, one `snap start`; the ledger read first (at most 1 attempt per camera in the hour); the question says live view, detection and recording stop on both cameras for about 7-8 minutes, and 2 logins per camera at the camera (3 only if the helper's login after the start is retried) | Task 4 | (procedure; no hub touched) |
| I3 | `test_audio_only_still_ends_no_video` moves to Task 10; the fake's no-video mode sends valid RFC 3640 bodies with `--audio`, the 0x43 stays known; the `NO_VIDEO_S` mutant goes with it and can now fail | Tasks 9, 10; Review Focus 3 | (fake code is Task 10's; not dry-run) |
| I4 | `AudioTrack.start(meta, pts)`: the silent track starts at the first IDR's PTS; the fill reaches up to and including the video PTS; the tests rewritten as A3 asks (`on_video(90000)` → `[90000]`, then `on_video(113040)` → `[95760 … 113040]`) | Tasks 5, 6, 8 | prototype: 17 tests OK; 6 mutants caught (table in Task 6 Step 5) |
| I5 | `fixtures.real_ffprobe()`: `$W23_REAL_FFPROBE`, else the snap's ffprobe n8.1.1 unsquashed from the local amd64 snap file, else PATH (CI: apt), else skip; used by Tasks 7 and 8 | Task 7 Step 1 | Task 7: 4 tests OK on the laptop; Task 8's real-ffmpeg test OK |
| m1 | Task 13 and H2 say that `preset-rtsp-generic` is Frigate's stock default input, and that its wall-clock option is what the gate needs (R6's mutant). The card's S3 text is the controller's: the proposed wording is in the report | Task 13, H2 | — |
| m2 | Tasks 7, 8, 9, 10, 12 and 13 give their tests as code | those tasks | Tasks 7, 8 dry-run (4 and 23 tests OK); 9, 10, 12, 13 written against `origin/main`'s files, not run (their code is the build's) |
| m3 | `test_shared_clock_when_audio_and_video_share_an_epoch` is written in Task 3 Step 1 | Task 3 | worked numbers: skew720 medians 0/0 with the arrival term, 11520/69120 without it (the mutant chooses `arrival`) |
| m4 | no `route` count: a non-AAC body (every video body) is passed over; the end line has `shape`, `size`, `nometa`, `late`, `mutation` | Task 2, Task 9 | — |
| m5 | a frame with `pts < last + one frame` snaps forward after a re-anchor, else is dropped `late`; S3(b) asserts no timestamp warning at either consumer | Task 6, Task 11 | prototype: the 32c879e guard as a mutant fails 2 tests |
| m6 | the hook runs the audio check before the unlatch call; a test proves a refused `snap set` leaves the latch and the ledger untouched | Task 12 | — |
| m7 | go2rtc-run fails toward video when `audiokeys enabled` fails: no option, one line, go2rtc starts; tested | Task 12 | — |
| m8 | `M7C_RECORD_AUDIO`/`M7C_RETENTION` come only from the private env file; the self-check compares `continuous.days` with `CD` and checks `motion.days` and `input_args` | Task 13 | — |
| m9 | one line: W-25 merges first, W-26 rebases, the 2.0.0 pin stays | Global Constraints | — |
| m10 | `AudioDiag` decodes with `probe-run.sh`'s `$FF` (the snap's n8.1.1, unsquashed), and `probe-run.sh` names it in one line before the login | Task 3 | — |
| m11 | Task 8 says its real-ffmpeg run pushes to an ffmpeg listener, not go2rtc; Task 11 S1 covers go2rtc | Task 8 | the listener needs `-listen_timeout 30` (n8.1.1: exit 222 without it) |
| m12 | the 4-s guard is stated (8 s of each 20-s synthetic session unjudged by P3); P3b: no detect stall over 5 s anywhere after 6 s | Task 1 | `test_long_stall_inside_the_guard_fails_p3b`; P3b-removed mutant caught |
| m13 | H2 reads the ledger before its go2rtc restart (at most 2 attempts per camera in the hour) | H2 | — |
| m14 | P2's bound is `SEGMENT_S + --keyint-s`: synthetic and fake clip 2 s (12 s); GB records the cameras' IDR interval (`idr` in the JSON); H3 reads the hub bound as `10 + idr.max_s` | Tasks 1, 3, 4, 11, 15, H3 | `test_p2_bound_follows_the_keyframe_interval`; its mutant caught |

Not changed, as the controller asked: the note on today's restream input (Task 11 Step 4's data run) stays as it
was; A3's "raised beyond the plan" item is the controller's.

**Rev 3 (A4, the plan re-check of 72e5583, approve_with_changes):** n1 — Task 4 Steps 1-2 and H2 read the deployed
helper's `CAP_ATTEMPTS` on the hub and go on only when `CAP − attempts in the hour ≥ 1`; the question says "inside
the helper's hourly cap (today 3)" (W-33 may raise the cap to 10). n2 — Task 10's `--audio` interface states that the
fake loops its AU list (`aus[k % len(aus)]`), so `test_audio_only_still_ends_no_video`'s 10-s tone feeds its ~21-s
session. Each marked *(rev 3, n1/n2)*; nothing else changed.

**Rev 4 (spec revision 5, the controller's rulings after gate S3(d) failed on the built helper, findings R7/R8).**
Every change is marked *(rev 4)* in place. Where each ruling landed:

| Ruling | Change | Where |
|---|---|---|
| 1. S3(d) bounds from the video-only baseline (spec D15) | P2 a segment at least every `SEGMENT_S + keyint + RESTART_OUTAGE_S` (20 s), P3b no stall over 10 s, with or without K2; tests, mutants, and a slow-start mutant (S3dm4) that must still fail | Global Constraints; Task 1 note; Task 11 Steps 6, 8, 10; Task 15 Step 3 and H3 (hub: `10 + idr.max_s + 8`) |
| 2. K2 ships behind a real-camera check (D16) | `ANALYZE = ["-analyzeduration", "500000"]`, one line; the K2 check's tool; GB's K2 sessions (≥ 10 per camera, 5 on then 5 off), the verdict and the drop rule; the hub repeat; the 13.0-s first segment explained with a baseline without K2 | Task 12a; Task 12b; Task 4 Steps 1, 5b, 5c, 6, 7; H5; Task 14 Step 0; Rollback note |
| 3. `-muxdelay 0` before `-f rtsp` (D17), and the switch-off question (D18) | `MUXDELAY = ["-muxdelay", "0"]` in both switch states; `test_argv_rtp` pins the new switch-off bytes; S3(e) checks the argv against that list; S3bm2 (no `-muxdelay`) must fail S3(b) | Global Constraints; Task 12a; Task 11 Step 1 (S3(e) note) and Step 7 |
| 4. K1 (D19) | S3(b)'s A3 m5 count leaves out each consumer's 2-s window (DTS under 2 s, the first `Timestamps are unset` line); a self-check; the raw count stays as evidence | Task 11 Step 7 |
| 5. D: no change (D20) | nothing changes: the interleave cap and the video path stay | — |
| 6. Ledger `audio` field (D21) | the `published` record gains `audio` (status at the first IDR); `ezviz-ledger.sh` prints `audio_last=` and `audio_since=`; S6/S10 read it; no hub debug logging | Global Constraints; Files; Task 12a; H1, H2, H5 |
| 7. restart_gate exec mode with the switch off (D22) | `wants_audio()`: every published line `off` (at least one) → no P0 order, no P4; no published line still wants audio | Task 13 Part B |

New tasks 12a and 12b instead of more steps in Task 13: their files and test kinds differ from make-config's, and
the build's rule is one subagent and one review per task. Order: 12a → Task 11 Steps 6-11 → 12b → 13 (A, B) → 14;
Task 4 needs 12a and 12b; Task 15 after Task 4. `CAP_ATTEMPTS` and the login limits are not touched (another wish
changes them); Task 4 and H5 read the cap where it is.

**Rev 5 (the re-review of revision 4: slot 7, ce31bb8; spec 3164ddf approve_with_changes, plan 0aae29d revise; the
controller's rulings on it).** Spec revision 6 (b78b22a) carries the spec side. Every change is marked *(rev 5)* in
place.

| Item | Ruling | Change | Where |
|---|---|---|---|
| I1 | W-33 is a precondition; merge main in after W-33 lands, before 12b is final and before Task 4; ~25 min, logins unchanged | New Task 12c (the merge, its adaptations: `mkenv` budget via `limits60`, `ezviz-ledger.sh` and its test on top of W-33's printer, `decide(..., limits=)`, no `CAP_ATTEMPTS` left); 12b written in W-33's shape with a ceiling check (`K2_MIN_CEILING` 12); Task 4's "Not before", cost, question (about 25 min, 12 logins, 13 with a retry), Step 2 reading the `limits` line; H2 and H5 the same | Rev 5 note; Global Constraints; Files; Task 12c; Task 12b; Task 4 (Not before, cost, Steps 1, 2); H2; H5 |
| I2 | the lock once, before Step 3's stop, held to Step 6 | Task 4 Step 2b's holder (`flock -w 600`, released by a file in Step 6); the K2 tool takes no lock; 12b's dry run under `flock` per command | Task 4 Steps 2b, 5b, 6; Task 12b |
| I3 | as the review writes it | S3dm4 slows only restarts (`slowrestart`: 12 s before the gate when the ledger holds a `published` record); FAIL and P3b FAIL asserted, P2 information only; D15's side fact (Frigate's 10-s `-timeout`) | Task 11 Step 8; Task 12c (`budget+slowrestart` after W-33); spec D15, §8 |
| I4 | as the review writes it | `test_long_stall_inside_the_guard_fails_p3b` without its P3 assert; the docstring's backstop sentence | Task 11 Step 6 |
| I5 | as the review writes it | `argv[i - len(output.ANALYZE):i]`; Step 5c's drop is `ANALYZE = []`, the two list edits and the one assert | Task 12a Step 1; Task 4 Step 5c |
| I6 | Task 13 finds the cause at the handover; fix TDD if ours; tolerance only if outside, with the reason; D19 corrected; Step 10 gets a rule | `t.py k1` returns `n h` (the handover exception: audio, 39-43 s, at most one AAC frame back); `HANDOVER_MAX=1`; S3(b)'s check and evidence line; Step 10's expectation and STOP rule; Task 13 Part C (unit pin, TS tap, push and consumer readings, verdict: 0 or the reason) | Rev 5 note (timing); Task 11 Steps 7, 9, 10; Task 13 Part C; spec D19, S3(b) |
| I7 | all five fixes; 18 numbers in every branch; K2 far more frequent → K2's effect, a named risk | The length (`segs.txt` line 2 − line 1); `scen_first` and `budget+noK2` through `W25_ONLY`; three interleaved sets of 6 the same day, set 3 always new; `--run-s 40`; branches (a)-(d), total | Task 14 Step 0; spec D16 |
| I8 | as the review writes it | No hub step before Task 4 Step 5c's verdict (K2 PASS on four runs, or dropped); the go question says the deploy waits | Hub steps preamble; Task 4 Step 1; spec D16 |
| m1 | H3 takes the hub's outage from the ledger; the 8 s unverified for the hub; budget-delayed restarts; the segment cache | H3's three readings with the ledger command; spec D15 | H3; Task 15 note unchanged; spec D15, §13 |
| m2 | as the review writes it | (spec only) §15 step 1 keeps K2; step 5 or a revert if K2 is the suspect | spec §15 |
| m3 | as the review writes it | `ledger_played`, `played_states` (INVALID when they disagree); S3(d)'s predicate wants P0's order and an `ok` P4; mutant S3dm5 (`noaudioarg`) | Task 13 Part B Step 6; spec D22, §8, S3(d) |
| m4 | as the review writes it | a session's records by `t` (`new()`), not by index | Task 12b `session()` |
| m5 | as the review writes it | `finally` stops the consumer's group too | Task 12b `session()` |
| m6 | as the review writes it | `k2-check.test.sh` as code (usage refusals, arguments, file modes, cleanup, exit code, TERM) | Task 12b Step 1 |
| m7 | as the review writes it | Step 2's prediction: 3 ERROR + 1 FAIL in `test_helper_w25.py`, 6 FAIL in `ezviz-ledger.test.sh` | Task 12a Step 2 |
| m8 | as the review writes it | (36.0, 9.0) in the measured-stall test; the exact-bound case (36.0, 9.5 → 10.0 s) is its own test, with a `>=` mutant | Task 11 Step 6 |

Not changed: Task 12a's code, Task 13 Part B's Steps 1-5, D15's code and D18 (the review found them sound; D18
accepted). Nothing here touches `CAP_ATTEMPTS` or any login limit in the helper's code; Task 12c only merges W-33's.

**Rev 6 (the re-check of revision 5: slot 7, `docs/superpowers/reviews/2026-12-10-w25-rev6-rereview.md` on
`review/w25-rev5` at 60d7e05; spec b78b22a and plan 9179794 both approve_with_changes; the controller's ruling on
N4).** Spec revision 7 (69c3ac3) carries the spec side. Every change is marked *(rev 6)* in place; nothing else
changed.

| Item | Ruling | Change | Where |
|---|---|---|---|
| C1 | as the re-check writes it | Step 8's "may also die … at the first slow restart" struck; H3's "(it trips Frigate's own `-timeout`)" struck, since it cites the sentence C1 corrects | Task 11 Step 8; H3; spec D15 |
| N1 | bound the handover by its shape | `HANDOVER_MAX=16` (the fill's first burst, 16 frames at 16 kHz), with the 39-43 s window, the audio stream and the one-frame step already in `t.py k1`; S3(b)'s check text; Step 9's header sentence; Step 10's expectation and STOP rule; Part C's numbers and verdict | Task 11 Steps 7, 9, 10; Task 13 Part C; spec D19, S3(b) |
| N2 | the one-option cut, 6 + 6 | `W25_FCMD_NOWALL`: S3dm1's private `restart_gate.py` as `fcmd`'s import directory, with S3dm1's diff check; `W25_FCMD_INPUT`/`restream` struck; 6 + 6 runs; the verdict's branches read the cut | Task 13 Part C (Files, Steps 3, 4) |
| N3 | scope the done-check to W-25's files | `git grep` excludes `tests/ezviz/frozen_d495a0c` and `tests/ezviz/test_runtime.py` (W-33's, not edited); the header at `serve-ezviz-audio.test.sh:18` gets the two-constants-and-`limits.json` wording | Task 12c Step 3 |
| N4 | classify by end event | H3's ledger reader: `stop` → `restart`, any other end → `delayed:<event>`, judged apart; P2's bound from the `restart` max; spec D15: "well under 10 s" only for go2rtc-driven restarts | H3; spec D15 |
| N5 | `probe.child_import_error` | `k2_check.main()` checks its checkout with `probe.child_import_error(sys.executable)` (`import probe`); Step 4 runs `test_checkout.py` too | Task 12b Steps 3, 4 |
| n1 | as written | `k1ok`: all four K1 numbers must be numbers, else both checks get `k1_error` | Task 11 Step 7 |
| n2 | as written, with one correction | The plan's `k2-check.sh` already carries `# shellcheck source=tests/hub/lib-cameras.sh` (Task 12b Step 3). shellcheck 0.11 without `-x` prints SC1091 (info) for it anyway, as for `probe-run.sh`, which carries the same directive (measured 2026-12-10). So Step 4 states the expectation: CI flags, no output; default flags, info only | Task 12b Step 4 |
| n3 | as written | the evidence line prints every `Non-monotonic DTS` line (no `tail -n 3`) | Task 11 Step 7 |
| n4 | accepted as is | S3dm4's sleep stays before `h = Helper(...)` | — |
| n5 | as written | (spec only) §13's K2 cost partly measured: 3 sessions in 2 min 28 s at 60-s spacing, about 9-10 min per camera | spec §13 |
| n6 | as written | H3 takes each cache segment's start from its name (`<camera>@%Y%m%d%H%M%S%z.mp4`, Frigate 0.18.2), not from when the listing first sees it | H3 |
