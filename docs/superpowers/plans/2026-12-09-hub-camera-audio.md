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

**Spec:** `docs/superpowers/specs/2026-12-09-hub-camera-audio-design.md`, revision 4 (f113a58), approved by him on
2026-12-09. Read it with this plan; every D-number and S-number below is the spec's.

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
- Switch off: the exec line, the ffmpeg argv and the PMT are byte for byte today's (spec §5.4, S3(e)).
- Switch on: every session announces the audio PID in the one pinned format `AUDIO_RATE`/`AUDIO_CHANNELS`
  (expected 16000/1); `audio=on` or `audio=silent`; `audio=absent` does not exist (D5′).
- The encode is pinned: `-c:a aac -b:a <AUDIO_BITRATE> -ar <AUDIO_RATE> -ac <AUDIO_CHANNELS>` (D13′).
- `NO_VIDEO_S` and every W-27 watchdog count video only (§5.5).
- No audio payload byte is ever written to a file, a log or a ledger, in the helper or in GB (D11).
- The ledger's records do not change (§5.6).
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
One attempt per camera per go; at the first `auth_fail` stop; a retry needs a new go (m1).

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
- [ ] **Step 2: Read the cap and the ledger first (A3 I2; rev 3, n1).** On the laptop, over the existing ssh master,
  read the deployed helper's cap, `CAP` (W-33 may raise it from today's 3 to 10, so it is read, never assumed):
  `M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> bash tests/hub/ssh-exec.sh exec "grep -E '^CAP_ATTEMPTS = [0-9]+$'
  /snap/frigate/current/opt/ezviz-py/lib/python3.12/site-packages/ezviz_source/constants.py"`,
  then the ledger:
  `M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> bash tests/hub/ezviz-ledger.sh --since $(( $(date +%s) - 3600 ))`.
  Go on only with exit 0, no `latched`, and, per camera, **`CAP − attempts in the hour ≥ 1`** (GB adds 1 ledger
  login per camera: the helper's at the start; the probe's is in the laptop's probe state) *(rev 3, n1)*. Otherwise
  stop; nothing was touched; report it on the item.
- [ ] **Step 3: One stop:** `sudo snap stop frigate.go2rtc` on the hub (the W-23 make-config ezviz step's procedure).
- [ ] **Step 4: cam1:** `PROBE_AUDIO=1 bash tests/ezviz/probe-run.sh cam1 3 extend`. Check the pass list (spec §7):
  `bad.shape == 0`, `desc43.len >= 10`, one rate/ch, `steps.other` only as counted re-bases, `decode.errors == 0`,
  `decode.s` within 1 % of the session, `desc43_before_idr == 1`. A line with `end=auth_fail`, or any miss: do not
  probe cam2; go to Step 6.
- [ ] **Step 5: cam2, only if cam1 passed:** `PROBE_AUDIO=1 bash tests/ezviz/probe-run.sh cam2 3 extend`, the same
  pass list.
- [ ] **Step 6: One start:** `sudo snap start frigate.go2rtc`, in every case, also after a miss in Step 4 or 5. Then
  read the ledger again as in Step 2 and see one new `attempt` and `login_ok` per camera. Any miss in Step 4 or 5:
  STOP, write it in `docs/w25-findings.md`, report it on the item; the spec comes back to review.
- [ ] **Step 7: Record** both output lines (they hold no address or id; check with the canary grep) in
  `docs/w25-findings.md` under "GB", with the `chosen:` values and the `idr` interval (A3 m14); commit
  `docs: W-25 gate GB on both cameras (counters only)`.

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
  fail; the shared anchor one frame late → `test_shared_anchor_uses_the_library_arithmetic` fails (S2 catches either
  end to end in Task 11).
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
same as the synthetic source in Task 1.

**Interfaces:** Consumes Tasks 1-10. The private package copy for (d) changes exactly three constants by `sed`
(`CAP_ATTEMPTS = 100`, `SPACING_S = 1`, `LADDER_S = (1, 1, 1)`), so N ≥ 3 helper restarts fit the login budget; the
test asserts that the diff against `spike/ezviz/ezviz_source/constants.py` is exactly those three lines (as
serve-ezviz asserts its private copies).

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
    `tests/ezviz/fakeffmpeg.py`'s stdin capture) equals `mpegts.PMT`.
- [ ] **Step 2: Run it** (this task starts after Task 10):
  `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/ezviz/serve-ezviz-audio.test.sh`. Expected: every
  check `ok`, the count line `ok`.
- [ ] **Step 3: Mutants** (private copies, `sed`, as serve-ezviz's 6m/9m/11m): `-max_interleave_delta 0.5s` in
  `output.py` → S1 FAIL (no producer); `on_video` returning `[]` (no silence) → S3(b) FAIL; the anchor `+ 5760` → S2
  FAIL; for S3(d): Task 1's wall-clock option removed from `INPUTS["generic"]` → `restart-gate: FAIL`; the fake with
  `--desc43-sessions 1,1,1,1,1` (no silent session) → `restart-gate: FAIL P0` (A3 I1: exec mode's order check);
  `--starts-ledger` pointed at an empty file → exit 2, INVALID (A3 I1).
- [ ] **Step 4: If S3(d) fails here although Task 1 passed:** STOP. Record the runs in `docs/w25-findings.md` and
  report on the item; the spec goes back to review. Mitigation 1 failed on the synthetic source (R6), so the plan
  does not retry it here. Also record one data run, not asserted: the same gate with the switch **off** and
  `--input restream` (today's cameras, R6's 0 of 3 on the synthetic source), for the follow-up on today's setup.
- [ ] **Step 5: Commit** — `test(ezviz): W-25 end to end S1-S3 and gate S3(d) on the real helper`.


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

---

### Task 14: Branch close-out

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
- [ ] **Step 4:** re-run Tasks 6, 8, 10, 11 (S1, S2, S3 including the gate S3(d)).
- [ ] **Step 5: Commit** — `feat(ezviz): audio constants from gate GB (W-25 S4)`.

---

## Hub steps **«his go»** (after Task 14's review and his merge; the deploy itself is his)

Each step is its own go. None runs before S3(d) passed (Task 11) and GB passed (Task 4).

- **H1 (S6, before the switch).** After his deploy of the merged snap: both cameras `published audio=off`, fps as
  before, 1 `login_ok` each. Then the encode bound: `/snap/frigate/current/usr/lib/ffmpeg/8.0/bin/ffmpeg -f lavfi -i
  sine=r=16000:d=60 -c:a aac -b:a <AUDIO_BITRATE> -f null -` under `/usr/bin/time -f '%U %S'`; report (user + sys) / 60 s
  as the per-camera fraction of one core (m4, n2).
- **H2 (S6, D10 order).** One Frigate restart, after a backup of `config.yml`, applies all of these together:
  - on both cameras, `output_args.record: preset-record-generic-audio-copy`;
  - on both cameras, the input's `input_args: preset-rtsp-generic` (Task 1's gate mitigation, D14). A3 m1: this is
    Frigate's stock default input preset; of its options, `-use_wallclock_as_timestamps 1` is the one the gate needs
    (R6's mutant without it fails as today's restream input does);
  - `record.continuous.days: 0` and `record.motion.days: 1` (Q5 option 1).

  Then check that detect runs at 5 fps on both cameras and that segments land. Then `sudo snap set frigate ezviz.cam1.audio=on ezviz.cam2.audio=on` (the real names).
  **Before the go2rtc restart (A3 m13; rev 3, n1):** read the deployed helper's cap `CAP` as in Task 4 Step 2
  (`M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> bash tests/hub/ssh-exec.sh exec "grep -E '^CAP_ATTEMPTS = [0-9]+$' /snap/frigate/current/opt/ezviz-py/lib/python3.12/site-packages/ezviz_source/constants.py"`), then the ledger,
  `M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> bash tests/hub/ezviz-ledger.sh --since $(( $(date +%s) - 3600 ))`:
  exit 0, no `latched`, and, per camera, `CAP − attempts in the last hour ≥ 1` (H1's deploy logged in too; the
  restart adds 1). Otherwise wait until the oldest attempt leaves the hour. Then one go2rtc
  restart: `published audio=on aac/<rate>/<ch>`, exactly 1 `login_ok` per camera, fps unchanged, detect running.
- **H3 (S7).** S3(d)'s "a segment at least every 12 s" reads, on the hub, `10 + <the camera's IDR interval>` s
  (A3 m14; GB's `idr.max_s`, written by Task 15). A new segment of each camera: ffprobe stream counts only (one AAC); a 10-minute window with no motion
  and no review item leaves no segment in storage.
- **H4 (S8, S9 «his ears»).** He listens in Frigate's live view and in HA. Before S9 the agent records HA's `go2rtc:`
  configuration, the integration's WebRTC option and the path (a), (b) or (c).
- **H5 (S10).** The 24-hour soak with sound on: W-23 S8's bounds (except 24/7 coverage), `skew_ms` within ±200 ms,
  the CPU table against the W-23 soak.
- **Rollback** is spec §15, in its order; undoing H2 also puts each camera's `input_args` back to
  `preset-rtsp-restream`.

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

