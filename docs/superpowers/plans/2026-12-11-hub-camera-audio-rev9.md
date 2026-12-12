# W-25 Hub camera audio, revision 9: build plan (plan revision 3)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** build spec revision 9's changes on top of the merged W-25 (c21b3db) and W-34: D23 (a non-whole step is one
frame while the residual stays within ±512 samples), D26 (a 1-s start window, drop-not-snap), D27's counters, D28's
`aud` on the end record, D24's 64 kbit/s, and the tools the repeat GB and K2 read (`probe.py`'s `d23`/`start`/`steps`,
`k2_check.py`'s `aud`, `ezviz-ledger.sh`'s `aud_since`, the fake camera's cam2 shape, hold and late first frame, the
S2 matrix).

**Architecture:** the helper's `audio.py` is the only runtime logic that changes: `AudioClock` gets `begin()`/`pos()`
(D23) in place of `anchor()`/`pts()`/`shift()`, and `AudioTrack` gets D26's window in place of the snap. `main.py`
carries the new counters to the end line and the end record. Everything else is test tooling and the laptop gate.

**Tech Stack:** Python 3.12 stdlib (the helper), unittest under the W-23 hash-locked venv (`tests/ezviz/venv.sh`),
bash, the snap's ffmpeg n8.1.1 and go2rtc 1.9.14 (laptop end-to-end), shellcheck 0.11 (CI's).

**Spec:** `docs/superpowers/specs/2026-12-09-hub-camera-audio-design.md`, **revision 9** (34452a8), re-approved with
changes r1-r4 (`review/w25-spec8` 2de4e02, "Rev 9 re-check", R9.4). Plan revision 1 (2c458f1) wrote r4 into the
spec's S4 row; plan revision 2 records the plan review's M4 (§5.2's floor wording) and M11 (§7's drift number) in the
spec's text, with no design change (see "Revision log"). The old plan,
`docs/superpowers/plans/2026-12-09-hub-camera-audio.md`, is built and merged (PR #22) and stays the record; its
H1-H5 text is the base of this plan's fenced hub section.

**Base:** `origin/main` after W-34 (PR #23, `feat/w34-start-timeouts`, head a58637e), which changes `main.py`, the
end records (`st`, the `logout` record) and `ezviz-ledger.sh`. W-34 is merged: `cf07e3a` (its tree is a58637e's).
Task 0 stops unless W-34 is on `origin/main` **and** none of this plan's files changed on `origin/main` since
a58637e. Every block below was applied and run, in order, on cf07e3a plus this branch (see "Dry run" at the end).

## Global Constraints

- The helper stays Python 3.12 stdlib; `python3.12 -I` in the snap.
- D11: no payload byte, address, serial or login in any line, record or test output. D28: `aud` holds integers only,
  exactly `skew_ms`, `anchor_ms`, `rebases`, `one`, `zero`, `windows`.
- `AUDIO_ANCHOR_S = 1.0` (D26), `AUDIO_ANCHOR_CHECK_S = 10.0` (D27's "window + 10 s"), `AUDIO_BITRATE = 64000` (D24),
  D23's bound `SAMPLES_PER_FRAME // 2` = 512 samples, D27's bound 40 ms.
- No change to the login budget, the locks, the ledger's existing records or W-34's code; fit W-25's change to
  W-34's shape (the meeting points below). Do not touch files outside the Files table.
- Laptop only. No hub, no camera, no secret, except the fenced section on his go.
- Suites run under `flock -w 3600 /tmp/claude-1000/chim-suites.lock` (the helpers' `LOCK`, the ledger test included),
  with `/snap/bin` on PATH and no venv ahead of the system `python3`. Never under nohup; reap your own PIDs. Scratch
  output goes to a `mktemp` file removed by a `trap`, never a fixed shared path.

## Review Focus

Inputs the spec implies but its S-rows do not name, each pinned by a test in the owning task:
1. **An RTP wrap inside a D23 one-frame step** (at 16 kHz the stamp wraps every 74.5 h, inside the 24-h soak's
   reach): one frame, no re-base. `test_a_one_frame_step_across_the_wrap` (Task 1).
2. **Audio that stops for over `AUDIO_GAP_S` while the window is still open** (before any commit): the window starts
   over at the next frame, and no gap is counted. `test_a_window_whose_audio_stops_starts_over` (Task 1).
3. **A switch-on session with no `aud`**: a lost SIGTERM (the item's F3), or an older helper. K2 calls it `unread`, not
   a pass (r2). The ledger prints `-`. `test_aud`, `test_aud_of` (Task 6); ledger case `ad` (Task 3).
4. **A malformed `aud`** (a string, a missing key, a non-integer): never a number from it, never a crash. The ledger
   counts it as `bad:<n>` (case `ad`'s three, mutants L4/L5); K2 calls it `unread` (`test_aud_of`, mutant K3)
   (Tasks 3, 6).
5. **A probe session whose first audio comes before any picture**: `d23` begins at the first frame after a picture, as
   the helper anchors (D25). `test_d23_begins_at_the_first_frame_after_a_picture` (Task 5).

## Files

| File | Task | Change |
|---|---|---|
| `spike/ezviz/ezviz_source/audio.py` | 1 | D23 `AudioClock.begin/pos`, D26 window in `AudioTrack`, D27 counters (whole new file below) |
| `spike/ezviz/ezviz_source/constants.py` | 1, 4 | `AUDIO_ANCHOR_S`, `AUDIO_ANCHOR_CHECK_S`; `AUDIO_BITRATE = 64000` |
| `tests/ezviz/test_audio.py` | 1 | D23/D26/D27 tests, r3's two rewrites and the negative test (whole new file below) |
| `tests/ezviz/test_output.py` | 1, 4 | three AudioOutput tests ported to D26; `SWITCH_ON` 64000 |
| `spike/ezviz/ezviz_source/main.py` | 2 | the end line's new fields; `_aud()`; `aud` on the end record |
| `tests/ezviz/test_helper_w25.py` | 2 | the end-line regex; `aud` on the record; `_aud` unit tests |
| `tests/hub/ezviz-ledger.sh`, `.test.sh` | 3 | `aud_since=` |
| `tests/ezviz/restart_gate.py`, `test_restart_gate.py`, `test_runtime.py` | 4 | `64k`; D24's constants test |
| `tests/ezviz/probe.py`, `test_probe.py` | 5 | `steps.top/min/max`, `d23` (with r1), `start` |
| `tests/ezviz/k2_check.py`, `test_k2_check.py` | 6 | `aud` read and judged (r2) |
| `tests/ezviz/fakecam.py`, `test_fakecam.py` | 7 | `--audio-steps {1024,tick10}`, `--audio-first-late`, `--hold` |
| `tests/ezviz/serve-ezviz-audio.test.sh` | 8 | S2 matrix, `W25_S2_T`, every-click verdict, `anchor_ms` check, S2m port |

## Meeting points with W-34's code

| Where | W-34 (a58637e) | W-25 revision 9 |
|---|---|---|
| `main.py` `end()` | `st = self._st()` inside the retry, before the critical section; `r["st"] = st` if truthy (D1, D3) | `aud = self._aud()` right after it, same contract (None on any error, the record goes on); `r["aud"] = aud` after `st`, only when not None (switch off: no key) |
| `main.py` end line | `gate.say(...)` wrapped in `try/finally: self._logout()` (D9) | only `_audio_end()`'s text changes; the line is still written before the logout |
| ledger record order | end record (`st`), then the `logout` record (D9) | `aud` rides on the end record; `logout` is not in `C.END_EVENTS`, so `k2_check.aud_of` and `ezviz-ledger.sh`'s `aud_since` never read it |
| `ezviz-ledger.sh` line | `logouts_since=` is the last field; `st` is never printed (D12) | `aud_since=` appended after `logouts_since=`; the 10 existing line assertions in the test move their `$` anchor past it; `st` still unprinted (W-34's case `lo` unchanged) |
| `constants.py` | `STARTTIMEOUT_S = 60` (D6) | `AUDIO_BITRATE` line and the two new lines; nothing of W-34's |
| `test_runtime.py` | `test_constants_match_findings` leaves `STARTTIMEOUT_S` out; `test_starttimeout_is_w34s` | `test_audio_constants_match_findings` added before `test_starttimeout_is_w34s` |
| `fakecam.py` | `logout_mode`, `slow_steps_s` (D8, D11, D14) | `audio_steps`, `audio_first_late`, `holds` appended after them, in `Server.__init__`, `parse_args` and `main` |
| `probe.py` | `_run_helper`: `records=` leaves the logout out, `logout=` (D14) | `AudioDiag` only |
| `k2_check.py` | the generator line gets `#starttimeout=60` (D6) | `aud_of`, `judge`'s `unread`/`anchor_ms`/`aud`, `fmt`'s `aud=`; the session's records come from the same `new()` (pinned by `Session`, review I1) |
| `serve-ezviz-audio.test.sh` | S3(e)'s generator compare strips `#starttimeout=60` | S2, the matrix waves, the S2m sed, `EXPECTED`; S3(e) untouched |
| `output.py`, `test_output.py` | `first_idr_at`, `progress_at`, `exit_seen` (D2) | `output.py` unchanged; `test_output.py`'s `track()`, three AudioOutput tests and `SWITCH_ON` |

## How the blocks run

Each code block is tagged with an HTML comment on the line before it (invisible when rendered):
`dry:Tn:file=PATH` is a file's whole new content, `dry:Tn:diff` a patch for `git apply`, `dry:Tn:red` a command that
must fail before the code, `dry:Tn:green` one that must pass after it, and `dry:Tn:mutants` the task's mutants (each
must turn its test red). The helpers below are sourced by every command block. Run them from the worktree's root.

<!-- dry:helpers -->
```bash
set -uo pipefail
export PATH=/snap/bin:/usr/bin:/bin                       # /snap/bin for yq and the snap; no venv on PATH
PY=$(bash tests/ezviz/venv.sh)                            # this checkout's own venv (prints its python)
LOCK=(flock -w 3600 /tmp/claude-1000/chim-suites.lock)
ut() { (cd tests/ezviz && "${LOCK[@]}" timeout 1800 "$PY" -m unittest "$@" 2>&1 | tail -n 4); }
# mut NAME FILE SED -- CMD...: apply one sed to FILE, run CMD, restore FILE. Fails if the sed changed nothing
# (the mutant would silently not mutate) or if CMD still passes (a survivor).
mut() {
  local name=$1 f=$2 expr=$3 bak; shift 4
  bak=$(mktemp); cp "$f" "$bak"; sed -i -e "$expr" "$f"
  if cmp -s "$f" "$bak"; then cp "$bak" "$f"; rm -f "$bak"; echo "mutant $name: SED DID NOT MATCH"; return 1; fi
  if "$@" > /dev/null 2>&1; then cp "$bak" "$f"; rm -f "$bak"; echo "mutant $name: SURVIVED"; return 1; fi
  cp "$bak" "$f"; rm -f "$bak"; echo "mutant $name: killed"
}
q() { (cd tests/ezviz && "${LOCK[@]}" timeout 1800 "$PY" -m unittest "$@"); }   # quiet form, for mut
```

---

### Task 0: The build worktree, after W-34

**Files:** none (a worktree and a branch).

- [ ] **Step 1: Stop unless W-34 is on `origin/main` and this plan's files are as W-34 left them** (review M10: not
  ancestry only). The files are the 18 this plan patches, plus `output.py` and `ledger.py`, the two meeting points it
  reads without patching. This is the builder's one networked step (`git fetch`).

<!-- dry:T0:green -->
```bash
git fetch -q origin main
F="spike/ezviz/ezviz_source/audio.py spike/ezviz/ezviz_source/constants.py spike/ezviz/ezviz_source/main.py
   spike/ezviz/ezviz_source/output.py spike/ezviz/ezviz_source/ledger.py tests/ezviz/test_audio.py
   tests/ezviz/test_output.py tests/ezviz/test_helper_w25.py tests/hub/ezviz-ledger.sh tests/hub/ezviz-ledger.test.sh
   tests/ezviz/restart_gate.py tests/ezviz/test_restart_gate.py tests/ezviz/test_runtime.py tests/ezviz/probe.py
   tests/ezviz/test_probe.py tests/ezviz/k2_check.py tests/ezviz/test_k2_check.py tests/ezviz/fakecam.py
   tests/ezviz/test_fakecam.py tests/ezviz/serve-ezviz-audio.test.sh"
# shellcheck disable=SC2086
if ! git merge-base --is-ancestor a58637e origin/main; then
  echo "STOP: W-34 (a58637e) is not on origin/main yet; the build waits for its merge"; exit 1
elif [ -n "$(git diff --stat a58637e origin/main -- $F)" ]; then
  echo "STOP: origin/main changed this plan's files after W-34's a58637e:"; git diff --stat a58637e origin/main -- $F; exit 1
fi
echo "W-34 is on origin/main ($(git rev-parse --short origin/main)) and this plan's 20 files are as at a58637e: go on"
```

Expected: `W-34 is on origin/main (…) and this plan's 20 files are as at a58637e: go on`. Anything else: stop, report
on the item with the printed file list, build nothing. The meeting points and the blocks were written against
a58637e's copies of exactly these files.

- [ ] **Step 2: The worktree, from this branch, with `origin/main` merged in.** From the main checkout:

```bash
git worktree add -b feat/w25-rev9 .worktrees/w25-rev9 spec/w25-gb-findings
cd .worktrees/w25-rev9 && git merge --no-edit origin/main
```

Expected: the merge is clean. This branch changes only `docs/` (the spec, `docs/w25-findings.md`, `docs/w25-gb2/`,
this plan, the reviews' reports are not on it), and W-34 changes none of those. A conflict means `main` moved somewhere unexpected: stop and report.

- [ ] **Step 3: Baseline.** The suites this plan changes pass before any change:
<!-- dry:T0:green -->
```bash
ut test_audio test_output test_helper_w25 test_k2_check test_fakecam test_runtime test_restart_gate test_probe
"${LOCK[@]}" bash tests/hub/ezviz-ledger.test.sh | tail -n 1
```

Expected: `OK` (the last line), then `ezviz-ledger.test: all ok`.

---

### Task 1: D23, D26 and D27 in `audio.py`

**Files:**
- Replace: `spike/ezviz/ezviz_source/audio.py` (whole file below)
- Modify: `spike/ezviz/ezviz_source/constants.py` (two lines after `AUDIO_GAP_S`)
- Replace: `tests/ezviz/test_audio.py` (whole file below)
- Modify: `tests/ezviz/test_output.py` (`track()` and three AudioOutput tests)

**Interfaces:**
- Produces `AudioClock(rate, mode)`:
  - `begin(audio_rtp)`;
  - `pos(audio_rtp) -> int | None`: ticks since `begin`; `None` before `begin`, while `needs_anchor`, and for a frame
    that re-bases;
  - `shared_base(video_pts, video_rtp, audio_rtp) -> int | None`;
  - attributes `rebases`, `fallbacks`, `one`, `zero`, `rmin`, `rmax`, `resid` (public: Task 5's probe reads it),
    `needs_anchor`, `mode`, `rate`.
  - `anchor()`, `pts()` and `shift()` are gone.
- Produces `AudioTrack(rate, channels, clock, gap_s, now=time.monotonic, anchor_s=C.AUDIO_ANCHOR_S,
  check_s=C.AUDIO_ANCHOR_CHECK_S)`:
  - `start`, `on_meta`, `on_video` and `on_audio` keep their signatures and return types (Output is unchanged);
  - `counters()` adds `one`, `zero`, `rmin`, `rmax`, `windows`, `anchor_ms` (int), and its `drops` adds `window` and
    `start`.

The algorithm, for the reviewer:
- **D23 (`pos`).** A whole step (within ±1 ms of a frame multiple, as revision 7) advances by its samples. Any other
  non-zero step advances by exactly one frame while `resid + step − 1024` stays within ±512. Anything else re-bases.
  A step of 0 keeps the position and counts `zero`.
- **D26 (`on_audio`).** The first real frame (and the first after a gap, a video re-base or a D23 re-base) begins the
  clock at position 0 and opens a window. Real frames inside `anchor_s` are dropped as `window` while the silence fill
  goes on. The first frame past it commits `base`: the shared epoch in `"shared"` mode, else
  `round(90000·(min_a − min_v))`, with `min_a` the least-late real frame (`now − pos/90000`) and `min_v` the
  least-late picture (`now − pts/90000`) since the window opened. A frame's PTS is `base + pos`. A PTS less than one
  frame after the last one written, real or silent, is dropped (`start` before the first real write after a commit,
  `late` after), never snapped (review M4: the code's floor, now the spec's words too).
- **D27 (`_check`).** In arrival mode, `anchor_ms` is the largest `|base − estimate|/90` over the window plus 10 s of
  check period. It is taken at each re-open and at `counters()`.

- [ ] **Step 1: Write the failing tests.** `test_audio.py` in full (r3: `:105` and `:120` become
  `test_step_of_1000_samples_is_one_frame` and `test_step_off_a_frame_by_more_than_a_millisecond_is_one_frame`; the
  negative test is `test_an_on_time_cam1_session_counts_nothing_absorbed`). Plan revision 2 adds: `session()` returns
  `fed`, and the handover test asserts frames + Σdrops = fed (review M3, R4's "no drop counted invisibly");
  `test_a_frame_less_than_one_frame_past_the_last_pts_is_dropped` (M4); `test_anchor_ms_reads_the_check_period_after_the_window`
  (M5, D27's 10 s, both edges):

<!-- dry:T1:file=tests/ezviz/test_audio.py -->
```python
# tests/ezviz/test_audio.py: the audio clock (spec 5.2, D23) and the audio track (5.5, D5', D26, D27)
import _path  # noqa: F401
import math
import random
import statistics
import unittest

from ezviz_source import aac, audio

FRAME = 5760                                           # 1024 samples at 16 kHz, in 90 kHz ticks
SILENT_ADTS = aac.adts_header(4, 16000, 1) + aac.SILENT_AU[(16000, 1)]
B = 0x3E8A11C0                                         # an audio epoch that is not the video's
V0 = 123456789                                         # the video's RTP epoch


class Clk:
    def __init__(self, t=100.0):
        self.t = t

    def __call__(self):
        return self.t


def make_track_clock(clock="arrival", anchor_s=1.0):
    clk = Clk()
    return audio.AudioTrack(16000, 1, clock, 1.0, now=clk, anchor_s=anchor_s), clk


# The candidate step shapes of findings GB2 a (docs/w25-gb2/shapes.py): k is the frame index.
SHAPES = {
    "1024": lambda k: (B + 1024 * k) % 2**32,
    "1024sh": lambda k: (round(16000 * V0 / 90000) + 480 + 1024 * k) % 2**32,   # cam1: the video's epoch, +30 ms
    "tick10": lambda k: (B + 160 * math.floor(6.4 * k + 1e-9)) % 2**32,       # cam2's stand-in: a 10-ms tick
    "pair": lambda k: (B + 2048 * (k // 2)) % 2**32,
    "90k": lambda k: (B + 5760 * k) % 2**32,
}


def session(shape="1024", mode="arrival", seconds=30, first_late=0.0, vlate=0.0, jitter=0.008, hold=False,
            lost=None, gap=None, seed=7, track=None):
    """A camera session through AudioTrack with an injected clock: a picture every 40 ms (capture T0 + 0.04 i, PTS
    90000 + 3600 i), an audio frame every 64 ms (capture T0 + 0.03 + 0.064 k), each arriving 0..jitter s after its
    capture, in order per stream (TCP). first_late / vlate: the audio / video due before T0 + late is held until then.
    hold: every stream held from 10.045 to 10.545 s of each 20 s. lost: an audio index the camera skips. gap: (from, to)
    seconds with no audio. Returns (lip-sync errors in ms by capture second, every PTS written, counters)."""
    rnd = random.Random(seed)
    clk = Clk(0.0)
    tr = track or audio.AudioTrack(16000, 1, mode, 1.0, now=clk)
    if track is not None:
        tr._now = clk
    t0, f = 0.9, SHAPES[shape]

    def held(c, a):
        if hold:
            s = (c - t0) % 20.0
            if 10.045 <= s < 10.545:
                a = max(a, c - s + 10.545)
        return a
    ev, prev = [], [0.0, 0.0]
    for i in range(int(seconds / 0.040)):
        c = t0 + 0.040 * i
        a = held(c, max(c + rnd.uniform(0, 0.002), t0 + vlate if c < t0 + vlate else 0.0))
        prev[0] = a = max(a, prev[0] + 1e-4)
        ev.append((a, 0, i))
    for k in range(int(seconds / 0.064)):
        c = t0 + 0.03 + 0.064 * k
        if k == lost or (gap and gap[0] <= c - t0 < gap[1]):
            continue
        a = held(c, max(c + rnd.uniform(0, jitter), t0 + first_late if c < t0 + first_late else 0.0))
        prev[1] = a = max(a, prev[1] + 1e-4)
        ev.append((a, 1, k))
    out, err, started, fed = [], {}, False, 0
    for t, kind, x in sorted(ev):
        clk.t = t
        if kind == 0:
            pts = 90000 + 3600 * x
            if not started:
                tr.start((16000, 1), pts)
                started = True
            out += [p for _, p in tr.on_video(pts, (V0 + 3600 * x) % 2**32, False)]
        elif started:
            fed += 1
            for _, p in tr.on_audio(b"\x01" * 9, f(x)):
                out.append(p)
                err[0.03 + 0.064 * x] = (p - 90000 - (0.03 + 0.064 * x) * 90000) / 90
    return err, out, {**tr.counters(), "fed": fed}       # fed: the audio frames the track was given


def lip(err, lo=5.0, hi=25.0):
    return statistics.median(e for t, e in err.items() if lo <= t < hi)


class Clock(unittest.TestCase):
    def _begun(self, rtp=0):
        c = audio.AudioClock(16000, "arrival")
        c.begin(rtp)
        return c

    def test_steps_of_one_frame(self):
        c = self._begun(5000)
        self.assertEqual([c.pos(5000 + k * 1024) for k in range(1, 3)], [FRAME, 2 * FRAME])

    def test_jitter_within_one_ms_is_a_step(self):
        c = self._begun()
        self.assertEqual(c.pos(1024 + 16), round(1040 * 90000 / 16000))
        self.assertEqual((c.rebases, c.one), (0, 0))

    def test_two_frames_missing_is_a_step(self):
        self.assertEqual(self._begun().pos(3 * 1024), 3 * FRAME)

    def test_jump_rebases(self):
        c = self._begun()
        self.assertIsNone(c.pos(0x7000_0000))
        self.assertEqual((c.rebases, c.needs_anchor), (1, True))
        self.assertIsNone(c.pos(0x7000_0000 + 1024))                  # nothing until begin() again
        c.begin(0x7000_0000)
        self.assertEqual((c.needs_anchor, c.pos(0x7000_0000 + 1024)), (False, FRAME))

    def test_wrap_is_a_step(self):
        self.assertEqual(self._begun(2**32 - 512).pos(512), FRAME)

    def test_a_repeated_timestamp_keeps_the_position_and_counts_zero(self):    # the track drops it as late; D27, I1
        c = self._begun()
        c.pos(1024)
        self.assertEqual((c.pos(1024), c.rebases, c.zero), (FRAME, 0, 1))

    def test_shared_base_uses_the_library_arithmetic(self):
        from pyezvizapi.streaming.media.rtp_timing import shared_rtp_clock_offsets
        for v, a in ((90000, 16000), (2**32 - 3600, 2**32 - 640), (5, 2**32 - 100), (180000, 32000 + 160), (0, 160)):
            c = audio.AudioClock(16000, "shared")
            vo, ao = shared_rtp_clock_offsets(v, a, 16000)
            self.assertEqual(c.shared_base(10**7, v, a), 10**7 + ao - vo, (v, a))

    def test_shared_out_of_bound_is_none_and_counted(self):
        c = audio.AudioClock(16000, "shared")
        self.assertEqual((c.shared_base(0, 0, 10**9), c.fallbacks), (None, 1))

    def test_bad_mode(self):
        with self.assertRaises(ValueError):
            audio.AudioClock(16000, "wall")

    def test_pos_before_begin_is_none(self):
        self.assertIsNone(audio.AudioClock(16000, "arrival").pos(0))

    # Task 5 review N1: one second in the 1/den units is TICKS * den, at every rate.
    def test_shared_bound_at_16k_accepts_the_bound_and_falls_back_one_past(self):
        c = audio.AudioClock(16000, "shared")                        # num 45, den 8: d = 45 * a - 8 * v
        self.assertEqual((c.shared_base(0, 0, 16000), c.fallbacks), (90000, 0))     # d == 720000
        self.assertEqual((c.shared_base(0, 28, 16005), c.fallbacks), (None, 1))     # d == 720001

    def test_shared_bound_scales_with_the_rate(self):
        c = audio.AudioClock(44100, "shared")                        # num 100, den 49: the bound is 90000 * 49
        self.assertEqual((c.shared_base(0, 0, 44100), c.fallbacks), (90000, 0))     # d == 4410000
        self.assertEqual((c.shared_base(0, 51, 44125), c.fallbacks), (None, 1))     # d == 4410001

    # Task 5 review N2, ported to D23 (rev 9 r3): each step rule on its own.
    def test_step_of_1000_samples_is_one_frame(self):                # was: rebases (D23 takes it, residual -24)
        c = self._begun()
        self.assertEqual(c.pos(1000), FRAME)
        self.assertEqual((c.rebases, c.needs_anchor, c.one, c.rmin, c.rmax), (0, False, 1, -24, 0))

    def test_step_under_the_lower_bound_rebases_even_when_near_a_frame_multiple(self):
        c = self._begun()                                            # 8: residual -1016, beyond half a frame
        self.assertIsNone(c.pos(8))
        self.assertEqual((c.rebases, c.one), (1, 0))

    def test_step_at_the_lower_bound_is_a_step(self):
        c = self._begun()
        self.assertEqual(c.pos(1008), round(1008 * 90000 / 16000))
        self.assertEqual((c.rebases, c.one), (0, 0))

    def test_step_off_a_frame_by_more_than_a_millisecond_is_one_frame(self):    # was: rebases (D23, residual +17)
        c = self._begun()
        self.assertEqual(c.pos(1024 + 17), FRAME)
        self.assertEqual((c.rebases, c.one, c.rmax), (0, 1, 17))

    def test_whole_frame_steps_at_the_cap_are_steps_and_above_it_rebase(self):
        from ezviz_source.constants import SOCKET_TIMEOUT_S
        cap = int(SOCKET_TIMEOUT_S * 16000)
        ok = cap // 1024 * 1024                                      # the largest whole-frame step at or under the cap
        c = self._begun()
        c.pos(ok)
        self.assertEqual(c.rebases, 0)
        c = self._begun()
        self.assertIsNone(c.pos(ok + 1024))
        self.assertEqual(c.rebases, 1)

    # D23
    def test_tick10_steps_are_one_frame_each_with_no_rebase(self):
        c = self._begun(SHAPES["tick10"](0))
        got = [c.pos(SHAPES["tick10"](k)) for k in range(1, 2001)]
        self.assertEqual({b - a for a, b in zip([0] + got, got)}, {FRAME})
        self.assertEqual((c.rebases, c.zero, c.one, c.rmin, c.rmax), (0, 0, 2000, -128, 0))   # 960 or 1120: never whole

    def test_a_one_frame_step_across_the_wrap(self):                 # plan rev 9 Review Focus 1: cam2 wraps in 74.5 h
        c = self._begun(2**32 - 480)
        self.assertEqual((c.pos(480), c.pos(480 + 1120)), (FRAME, 2 * FRAME))   # 960 across the wrap, then 1120
        self.assertEqual((c.rebases, c.one, c.rmin, c.rmax), (0, 2, -64, 32))

    def test_a_residual_past_half_a_frame_rebases(self):
        c = self._begun()
        for k in range(1, 6):                                       # +100 each: 100..500, then 600 > 512
            self.assertEqual(c.pos(1124 * k), k * FRAME)
        self.assertIsNone(c.pos(1124 * 6))
        self.assertEqual((c.rebases, c.one, c.rmax), (1, 5, 500))

    def test_a_lost_frame_on_a_tick10_shape_rebases(self):
        c = self._begun(SHAPES["tick10"](0))
        for k in range(1, 50):
            c.pos(SHAPES["tick10"](k))
        self.assertIsNone(c.pos(SHAPES["tick10"](51)))              # frame 50 lost: the residual passes 512
        self.assertEqual(c.rebases, 1)

    def test_cam1_shape_positions_are_the_revision_7_rule_frame_for_frame(self):   # D23 is reached only where it declined
        rnd = random.Random(3)
        ts, c = [B], self._begun(B)
        for _ in range(3000):
            ts.append((ts[-1] + 1024 * rnd.choice((1, 1, 1, 2)) + rnd.randint(-16, 16)) % 2**32)
        got = [c.pos(t) for t in ts[1:]]
        want, p = [], 0
        for a, b in zip(ts, ts[1:]):
            p += round(((b - a) % 2**32) * 90000 / 16000)
            want.append(p)
        self.assertEqual((got, c.one, c.rebases), (want, 0, 0))

    def test_a_90k_shape_still_rebases_on_every_frame(self):
        c = self._begun(SHAPES["90k"](0))
        for k in range(1, 20):
            self.assertIsNone(c.pos(SHAPES["90k"](k)))
            c.begin(SHAPES["90k"](k))
        self.assertEqual((c.rebases, c.one), (19, 0))

    def test_begin_resets_the_residual(self):
        c = self._begun()
        c.pos(1024 + 400)                                            # residual 400
        c.begin(10**6)
        self.assertEqual(c.pos(10**6 + 1024 + 400), FRAME)           # 400 again, not 800: no re-base
        self.assertEqual((c.rebases, c.rmax), (0, 400))


class Track(unittest.TestCase):
    def test_on_when_meta_matches_at_the_first_idr(self):
        t, _ = make_track_clock()
        self.assertEqual(t.start((16000, 1), 90000), "on")

    def test_unknown_format_has_no_silent_frame(self):
        with self.assertRaises(KeyError):
            audio.AudioTrack(8000, 1)

    def test_late_or_other_0x43_is_silent_same_track(self):     # Review Focus 1
        for meta in (None, (8000, 1), (16000, 2)):
            t, _ = make_track_clock()
            self.assertEqual(t.start(meta, 90000), "silent")
            self.assertEqual(t.on_video(pts=90000, rtp_ts=0, rebased=False), [(SILENT_ADTS, 90000)])
            self.assertEqual(t.on_audio(b"\x01" * 9, 0), [])
            self.assertEqual(t.counters()["drops"], {"nometa": 1})

    def test_audio_before_any_video_is_counted_as_nometa(self):    # R4: no drop is ever counted invisibly
        t, _ = make_track_clock()
        t.start((16000, 1), 0)
        self.assertEqual(t.on_audio(b"\x01", 0), [])
        self.assertEqual(t.counters()["drops"], {"nometa": 1})

    def test_late_matching_meta_turns_on(self):
        t, _ = make_track_clock()
        t.start(None, 0)
        t.on_meta((16000, 1))
        self.assertEqual((t.status, t.counters()["late_meta"]), ("on", 1))

    def test_mutation_after_real_audio_is_silent_for_the_session(self):
        t, clk = make_track_clock(anchor_s=0.0)                     # a zero window: the first frame is written
        t.start((16000, 1), 0); t.on_video(0, 0, False)
        self.assertEqual(t.on_audio(b"\x01", 0), [])                   # at the fill's PTS: dropped (start)
        clk.t += 0.064
        self.assertEqual(len(t.on_audio(b"\x01", 1024)), 1)
        t.on_meta((8000, 1)); t.on_meta((16000, 1))
        self.assertEqual((t.status, t.counters()["drops"]["mutation"]), ("silent", 1))

    def test_silence_from_the_first_idr_until_real_audio(self):   # A3 I4: the silent track starts at the IDR's PTS
        t, _ = make_track_clock()
        t.start((16000, 1), 90000)
        self.assertEqual([p for _, p in t.on_video(90000, 0, False)], [90000])
        self.assertEqual([p for _, p in t.on_video(113040, 2070, False)], [95760, 101520, 107280, 113040])
        self.assertEqual(t.on_video(116000, 2340, False), [])                  # never past the latest video PTS

    def test_long_gap_fills_without_backlog(self):              # Review Focus 2
        t, clk = make_track_clock()
        t.start((16000, 1), 0)
        for k in range(40):                                      # 2.5 s of video and audio: the window closes at 1 s
            clk.t = 100.0 + 0.064 * k
            v = round(0.064 * k * 90000)
            t.on_video(v, v, False)
            t.on_audio(b"\x01", 1024 * k)
        self.assertGreater(t.counters()["frames"], 0)
        widest, v = 0, round(0.064 * 39 * 90000)
        for k in range(1, 25 * 120 + 1):                         # 120 s of video, no audio
            clk.t += 0.04
            widest = max(widest, len(t.on_video(v + k * 3600, k * 3600, False)))
        self.assertLessEqual(widest, 17)                         # gap_s (1 s) worth of frames plus one: no backlog burst
        c = t.counters()
        self.assertAlmostEqual(c["silent"], 120 * 16000 / 1024, delta=40)
        self.assertEqual(c["gaps"], 1)
        self.assertLessEqual(abs(c["skew_ms"]), 64)

    def test_0x43_change_before_the_first_real_frame_goes_silent(self):      # review I1: no wrong-format audio
        t, _ = make_track_clock()
        t.start((16000, 1), 0); t.on_video(0, 0, False)
        t.on_meta((8000, 1))
        self.assertEqual(t.status, "silent")
        self.assertEqual(t.on_audio(b"\x01", 0), [])
        self.assertEqual(t.counters()["drops"], {"nometa": 1})
        t.on_meta((16000, 1))                                    # not session-final before real audio: matching turns it on
        self.assertEqual((t.status, t.counters()["late_meta"]), ("on", 1))

    def test_silent_to_on_to_other_before_real_audio_is_silent(self):
        t, _ = make_track_clock()
        t.start(None, 0); t.on_video(0, 0, False)
        t.on_meta((16000, 1)); t.on_meta((16000, 2))
        self.assertEqual(t.status, "silent")
        self.assertEqual(t.on_audio(b"\x01", 0), [])
        self.assertEqual(t.counters()["drops"], {"nometa": 1})

    def test_written_pts_strictly_increase_and_tile_through_every_handover(self):     # rev 5 I6, review m1; D26
        for kw in ({}, {"gap": (10.0, 12.5)}, {"first_late": 0.255}, {"hold": True}, {"lost": 150}):
            with self.subTest(**kw):
                _, out, c = session("tick10", seconds=30, **kw)
                self.assertTrue(all(b > a for a, b in zip(out, out[1:])))
                self.assertEqual(c["drops"].get("late", 0), 0)
                self.assertEqual(c["frames"] + sum(c["drops"].values()), c["fed"])   # R4: no frame lost uncounted

    def test_real_audio_resumes_after_a_gap_through_a_new_window(self):          # review m1, D26
        err, out, c = session("1024", seconds=30, gap=(10.0, 12.5))
        self.assertEqual((c["gaps"], c["windows"]), (1, 2))
        self.assertLess(abs(lip(err, 15, 25) - lip(err, 2, 9.9)), 2)
        self.assertEqual(set(t for t in err if 10.0 <= t < 13.5), set())          # the gap, then its 1-s window

    def test_a_video_rebase_opens_a_window(self):                 # Review Focus 4; D26
        t, clk = make_track_clock()
        t.start((16000, 1), 90000)
        for k in range(30):                                      # 1.9 s: the first window closes
            clk.t = 100.0 + 0.064 * k
            t.on_video(90000 + 5760 * k, 5760 * k, False)
            t.on_audio(b"\x01", 1024 * k)
        written = t.counters()["frames"]
        self.assertGreater(written, 0)
        clk.t += 0.064
        t.on_video(90000 + 5760 * 30, 0, True)                   # a video re-base
        self.assertEqual(t.on_audio(b"\x02", 1024 * 30), [])     # watched, not written
        self.assertEqual(t.counters()["drops"]["window"], 16 + 1)

    # D26: the start lateness (A6 C1) and the ratchet (D23)
    def test_a_late_first_frame_does_not_reach_the_session(self):
        for shape, mode in (("1024", "arrival"), ("tick10", "arrival"), ("1024sh", "shared"), ("1024sh", "arrival")):
            on_time = lip(session(shape, mode)[0])
            for late in (0.142, 0.255):
                with self.subTest(shape=shape, mode=mode, late=late):
                    err, out, c = session(shape, mode, first_late=late)
                    self.assertLess(abs(lip(err) - on_time), 2)
                    self.assertEqual((c["windows"], c["rebases"], c["zero"]), (1, 0, 0))

    def test_a_late_first_picture_does_not_move_the_sound(self):
        on_time = lip(session("1024")[0])
        self.assertLess(abs(lip(session("1024", vlate=0.255)[0]) - on_time), 2)

    def test_the_anchor_holds_under_40_ms_of_arrival_jitter(self):
        err, _, c = session("1024", jitter=0.040)
        self.assertLess(abs(lip(err)), 5)

    def test_a_hold_does_not_ratchet_the_sound(self):            # D23's ratchet test, on the D26 track
        err, _, c = session("tick10", seconds=40, hold=True)
        self.assertLess(abs(lip(err, 11, 19) - lip(err, 2, 9.9)), 1)
        self.assertLess(abs(lip(err, 31, 39) - lip(err, 2, 9.9)), 1)
        self.assertEqual(c["rebases"], 0)

    def test_an_on_time_cam1_session_counts_nothing_absorbed(self):   # rev 9 r3: the prototype's zero=1 slip
        err, out, c = session("1024")
        self.assertEqual((c["zero"], c["one"], c["rebases"], c["windows"], c["rmin"], c["rmax"]), (0, 0, 0, 1, 0, 0))
        self.assertEqual(c["drops"].get("late", 0), 0)
        self.assertLessEqual(c["anchor_ms"], 1)

    def test_tick10_counts_its_one_frame_steps(self):
        _, _, c = session("tick10")
        self.assertEqual((c["zero"], c["rebases"], c["rmin"], c["rmax"]), (0, 0, -128, 0))
        self.assertGreater(c["one"], 300)

    def test_the_pair_shape_drops_half_and_counts_zero(self):    # A6 I1
        _, _, c = session("pair")
        self.assertGreater(c["zero"], 200)
        self.assertGreater(c["drops"]["late"], 200)

    def test_the_window_watches_one_second_and_drops_behind_the_floor(self):
        t, clk = make_track_clock()
        t.start((16000, 1), 90000)
        wrote = []
        for k in range(20):
            clk.t = 100.0 + 0.064 * k
            v = 90000 + 5760 * k
            t.on_video(v, v, False)
            wrote += t.on_audio(b"\x01", 1024 * k)
        c = t.counters()
        self.assertEqual(c["drops"]["window"], 16)               # frames 0-15 arrive inside the first second
        self.assertEqual(c["windows"], 1)
        self.assertEqual(len(wrote) + c["drops"].get("start", 0), 4)
        self.assertGreaterEqual(wrote[0][1], 90000 + 5760 * 16)   # never at or behind the fill

    def test_a_frame_less_than_one_frame_past_the_last_pts_is_dropped(self):   # plan review M4: the floor is last + frame
        t, clk = make_track_clock()
        t.start((16000, 1), 90000)
        for k in range(20):
            clk.t = 100.0 + 0.064 * k
            t.on_video(90000 + 5760 * k, 5760 * k, False)
            t.on_audio(b"\x01", 1024 * k)
        last = t._last_pts
        clk.t += 0.064
        self.assertEqual(t.on_audio(b"\x02", 1024 * 19 + 1008), [])   # a whole step 16 samples short: last + 5670 ticks
        self.assertEqual(t.counters()["drops"].get("late"), 1)
        self.assertEqual(t._last_pts, last)

    def run_late_window(self, on_time_from):
        """Audio 50 ms late until frame on_time_from, then on time; pictures on time throughout."""
        t, clk = make_track_clock()
        t.start((16000, 1), 90000)
        for k in range(on_time_from + 20):
            clk.t = 100.0 + 0.064 * k
            t.on_video(90000 + 5760 * k, 5760 * k, False)
            clk.t += 0.05 if k < on_time_from else 0.0
            t.on_audio(b"\x01", 1024 * k)
        return t.counters()

    def test_anchor_ms_reads_the_check_period_after_the_window(self):   # plan review M5: D27's window + 10 s
        self.assertEqual(self.run_late_window(20)["anchor_ms"], 50)     # on time 0.2 s after the commit: counted
        self.assertEqual(self.run_late_window(180)["anchor_ms"], 0)     # on time only past the 10 s: not counted

    def test_a_window_whose_audio_stops_starts_over(self):
        t, clk = make_track_clock()
        t.start((16000, 1), 0)
        for k in range(5):                                       # 0.3 s of audio, then 2 s of video only
            clk.t = 100.0 + 0.064 * k
            t.on_video(5760 * k, 5760 * k, False)
            t.on_audio(b"\x01", 1024 * k)
        for k in range(5, 40):
            clk.t = 100.0 + 0.064 * k
            t.on_video(5760 * k, 5760 * k, False)
        clk.t += 0.064
        self.assertEqual(t.on_audio(b"\x02", 10**6), [])        # opens a new window, not a stale commit
        self.assertEqual((t.counters()["windows"], t.counters()["gaps"]), (0, 0))

    def test_anchor_ms_reports_a_late_anchor(self):
        t, clk = make_track_clock()
        t._estimate = lambda w: round(90000 * (w["min_a"] - w["min_v"]))
        err, _, c = session("1024", track=t)
        self.assertLessEqual(c["anchor_ms"], 1)
        t2, _ = make_track_clock()
        real = t2._estimate
        calls = []

        def late_once(w):
            calls.append(1)
            return real(w) + (4500 if len(calls) == 1 else 0)    # the committed anchor 50 ms late
        t2._estimate = late_once
        _, _, c2 = session("1024", track=t2)
        self.assertEqual(c2["anchor_ms"], 50)


if __name__ == "__main__":
    unittest.main()
```

and the three AudioOutput tests that wrote the first real frame at once (D26 drops it into the window, so `track()`
closes the window at the first frame and holds the clock still, and each test sends one frame more):

<!-- dry:T1:diff -->
```diff
diff --git a/tests/ezviz/test_output.py b/tests/ezviz/test_output.py
index 29e49b4..6037696 100644
--- a/tests/ezviz/test_output.py
+++ b/tests/ezviz/test_output.py
@@ -288,7 +288,9 @@ SWITCH_ON = ["/f", "-hide_banner", "-loglevel", "error", "-analyzeduration", "50
 
 
 def track():
-    return audio.AudioTrack(16000, 1, "arrival", 1.0)
+    """A track whose D26 window closes at the first real frame and whose clock stands still (rev 9): the anchor is then
+    the latest picture's PTS exactly, so a frame at the fill's PTS is dropped (`start`) and the next one is written."""
+    return audio.AudioTrack(16000, 1, "arrival", 1.0, now=lambda: 100.0, anchor_s=0.0)
 
 
 class AudioOutput(unittest.TestCase):
@@ -336,8 +338,9 @@ class AudioOutput(unittest.TestCase):
         ts = b"".join(got)
         self.assertEqual(pmt_entries(ts)[0], [(0x24, 0x0100), (0x0F, 0x0101)])
         self.assertEqual([e["pts"] for e in audio_pes(ts)[0]], [90000])      # silence from the IDR's PTS (A3 I4)
-        o.write_audio(b"\x01" * 9, 16000)
-        self.assertEqual([e["pts"] for e in audio_pes(b"".join(got))[0]], [90000, 95760])   # snapped (A3 m5)
+        o.write_audio(b"\x01" * 9, 16000)                                    # at the fill's PTS: dropped (D26)
+        o.write_audio(b"\x01" * 9, 17024)
+        self.assertEqual([e["pts"] for e in audio_pes(b"".join(got))[0]], [90000, 95760])   # never over the fill
         self.assertEqual(o.audio_status, "on")
 
     def test_silence_follows_each_au(self):                                  # no 0x43: audio=silent, same track
@@ -355,7 +358,8 @@ class AudioOutput(unittest.TestCase):
         o.write_au(IDR, True, 0)                                             # no 0x43 yet: silent
         self.assertEqual(o.audio_status, "silent")
         o.audio_meta((16000, 1))
-        o.write_audio(b"\x01" * 9, 16000)
+        o.write_audio(b"\x01" * 9, 16000)                                    # dropped at the fill's PTS (D26)
+        o.write_audio(b"\x01" * 9, 17024)
         self.assertEqual(o.audio_status, "on")
         pes = audio_pes(b"".join(got))[0]
         self.assertEqual([e["es"] for e in pes][1:], [aac.adts_header(9, 16000, 1) + b"\x01" * 9])   # one real PES
@@ -395,7 +399,8 @@ class AudioOutput(unittest.TestCase):
         def run():
             t0 = time.monotonic()
             try:
-                o.write_audio(bytes(8000), 1024)                              # one ~8.4 KB PES into a 4 KiB pipe
+                o.write_audio(bytes(8000), 1024)                              # dropped at the fill's PTS (D26)
+                o.write_audio(bytes(8000), 2048)                              # one ~8.4 KB PES into a 4 KiB pipe
                 res["ok"] = time.monotonic() - t0
             except BaseException as e:            # noqa: BLE001 - the test inspects it
                 res["exc"], res["t"] = e, time.monotonic() - t0
```

- [ ] **Step 2: Run them; they fail** (`AudioClock` has no `begin`, `AudioTrack` no `anchor_s`):

<!-- dry:T1:red -->
```bash
ut test_audio test_output.AudioOutput
```

Expected: `Ran 62 tests`, `FAILED (failures=10, errors=48)` (the dry run's count on cf07e3a).

- [ ] **Step 3: The constants and `audio.py`.**

<!-- dry:T1:diff -->
```diff
diff --git a/spike/ezviz/ezviz_source/constants.py b/spike/ezviz/ezviz_source/constants.py
index aabc240..7c147b0 100644
--- a/spike/ezviz/ezviz_source/constants.py
+++ b/spike/ezviz/ezviz_source/constants.py
@@ -34,6 +34,8 @@ AUDIO_CHANNELS = 1             # gate GB (Task 15)
 AUDIO_CLOCK = "arrival"        # gate GB (Task 15)
 AUDIO_BITRATE = 32000          # gate GB (Task 15)
 AUDIO_GAP_S = 1.0              # gate GB (Task 15)
+AUDIO_ANCHOR_S = 1.0           # W-25 D26: the start window, seconds of real frames watched before the anchor
+AUDIO_ANCHOR_CHECK_S = 10.0    # W-25 D27: anchor_ms compares the anchor with the window plus this many seconds
 ST_MAX_MS = 600000             # W-34 D4: every st value is clamped to 0..600000 ms
 ST_MAX_CALLS = 12              # W-34 D4, R1: login + 10 plan steps + one lazy reconnect
 ST_MAX_BYTES = 384             # W-34 D4: the serialized st
```

<!-- dry:T1:file=spike/ezviz/ezviz_source/audio.py -->
```python
"""The audio clock: one AAC frame's RTP timestamp to a 90 kHz PTS on the video's timeline (W-25 spec 5.2, D4, D23,
D26, D27). Stdlib only.

The shared anchor is pyEzvizApi 2.0.0's shared_rtp_clock_offsets (rtp_timing.py:142-168), rounding included; the library
raises when the two clocks are further apart than its bound, a session must not end for audio (D6), so that anchor
falls back to arrival time and is counted.
"""
import time
from collections import Counter

from . import constants as C
from .aac import SAMPLES_PER_FRAME, SILENT_AU, adts_header
from .constants import SOCKET_TIMEOUT_S

MODES = ("shared", "arrival")
TICKS = 90000                  # the PTS clock
# rtp_timing.py: the largest accepted offset is one second, in the 1/den-tick units of the offset (TICKS * den, which is
# 720000 at 16 kHz where den is 8)


def _gcd(a: int, b: int) -> int:
    while b:
        a, b = b, a % b
    return a


class AudioClock:
    """A frame's position on one anchor's timeline (spec 5.2, D23), in 90 kHz ticks since begin(). A whole-frame step
    (within +-1 ms, at most SOCKET_TIMEOUT_S) advances by itself; any other step counts as exactly one frame while the
    residual (the camera's timestamp minus the written position, in samples) stays within half a frame; anything else
    re-bases (needs_anchor). A step of 0 keeps the position and is counted (`zero`, D27)."""

    def __init__(self, rate: int, mode: str):
        if mode not in MODES:
            raise ValueError(f"audio clock mode {mode!r} is not one of {MODES}")
        self.rate, self.mode = rate, mode
        g = _gcd(TICKS, rate)
        self._num, self._den = TICKS // g, rate // g      # 45 / 8 at 16 kHz
        self._bound = TICKS * self._den
        self.rebases = self.fallbacks = self.one = self.zero = 0
        self.rmin = self.rmax = 0                         # the residual's range over the session (D27), samples
        self.needs_anchor = True
        self._pos = None
        self._last = 0
        self.resid = 0

    def shared_base(self, video_pts: int, video_rtp: int, audio_rtp: int):
        """The PTS of the frame stamped `audio_rtp` by the shared epoch (the library's arithmetic), or None, counted
        as a fallback, when the clocks are further apart than its bound."""
        d = ((self._num * audio_rtp - self._den * video_rtp + 2**31) % 2**32) - 2**31
        if abs(d) > self._bound:
            self.fallbacks += 1
            return None
        h = self._den // 2
        return video_pts + (max(d, 0) + h) // self._den - (max(-d, 0) + h) // self._den

    def begin(self, audio_rtp: int) -> None:
        """Position 0 at this frame; the residual starts at 0."""
        self._pos, self._last, self.resid, self.needs_anchor = 0, audio_rtp, 0, False

    def pos(self, audio_rtp: int):
        """The frame's position in ticks since begin(); None before begin() and for a frame that re-bases."""
        if self._pos is None or self.needs_anchor:
            return None
        step = (audio_rtp - self._last) % 2**32
        if step == 0:
            self.zero += 1
            return self._pos
        jitter = self.rate // 1000
        r = step % SAMPLES_PER_FRAME
        if step >= SAMPLES_PER_FRAME - jitter and min(r, SAMPLES_PER_FRAME - r) <= jitter \
                and step <= SOCKET_TIMEOUT_S * self.rate:
            self._pos += round(step * TICKS / self.rate)
        elif abs(self.resid + step - SAMPLES_PER_FRAME) <= SAMPLES_PER_FRAME // 2:     # D23
            self.resid += step - SAMPLES_PER_FRAME
            self.one += 1
            self.rmin, self.rmax = min(self.rmin, self.resid), max(self.rmax, self.resid)
            self._pos += SAMPLES_PER_FRAME * TICKS // self.rate
        else:
            self.rebases += 1
            self.needs_anchor = True
            return None
        self._last = audio_rtp
        return self._pos


class AudioTrack:
    """The D5' session rule and the silence fill (W-25 spec 5.5): the audio track is always present from the first IDR,
    real when the camera's 0x43 matches (rate, channels), digital silence otherwise, and silence fills any gap, so the
    muxer's audio PID never stalls. Every method returns the frames to write as (adts_frame, pts).

    D26: at every anchor point (the first real frame, after a gap, a video re-base or a clock re-base) a start window of
    `anchor_s` seconds of real frames is watched, not written (`window` drops), while the fill goes on; at its close the
    anchor is the least-late frame against the least-late picture of the window (arrival) or the shared epoch (shared).
    A real frame less than one frame after the last PTS written (real or silent) is dropped (`start` before the first
    real write after a close, `late` after), never shifted. Phases: fill (no window, or a window open), wait (closed, nothing real written yet),
    real."""

    def __init__(self, rate=C.AUDIO_RATE, channels=C.AUDIO_CHANNELS, clock=C.AUDIO_CLOCK, gap_s=C.AUDIO_GAP_S,
                 now=time.monotonic, anchor_s=C.AUDIO_ANCHOR_S, check_s=C.AUDIO_ANCHOR_CHECK_S):
        self._meta = (rate, channels)
        self._silent = adts_header(len(SILENT_AU[self._meta]), rate, channels) + SILENT_AU[self._meta]   # KeyError
        self._adts = lambda au: adts_header(len(au), rate, channels) + au
        self._frame = SAMPLES_PER_FRAME * TICKS // rate
        self._clock = AudioClock(rate, clock)
        self._gap_s, self._now, self._anchor_s, self._check_s = gap_s, now, anchor_s, check_s
        self.status = None
        self._started = False
        self._real = False                     # a real frame has been written this session
        self._mutated = False
        self._start_pts = None
        self._last_real_t = None
        self._video = None                     # (pts, rtp, t) of the latest access unit
        self._last_pts = None                  # the PTS of the last frame written, real or silent
        self._frames = self._silent_n = self._gaps = self._late_meta = self._windows = 0
        self._drops = Counter()
        self._phase = "fill"
        self._win = None                       # the open window, then its check period: t0, last, min_a, min_v
        self._base = None                      # the committed anchor: a frame's PTS is base + its position
        self._commit_t = None
        self._anchor_ms = 0.0

    def start(self, meta, pts: int) -> str:
        self._start_pts = pts
        self._started = True
        self.status = "on" if meta == self._meta else "silent"
        return self.status

    def on_meta(self, meta) -> None:
        if meta is None or self._mutated:
            return
        if self.status == "silent" and meta == self._meta:
            self.status = "on"
            self._late_meta += 1
        elif self.status == "on" and meta != self._meta:
            self.status = "silent"                 # never write audio under a header that no longer matches (§5.5)
            if self._real:                         # real audio had begun: silent for the session
                self._mutated = True
                self._drops["mutation"] += 1

    # --- D26 ------------------------------------------------------------------------------------------------------
    def _estimate(self, w) -> int:
        return round(TICKS * (w["min_a"] - w["min_v"]))

    def _check(self) -> None:
        """D27 anchor_ms: the committed anchor against the same estimate over its window and check period."""
        if self._base is not None and self._clock.mode == "arrival":
            self._anchor_ms = max(self._anchor_ms, abs(self._base - self._estimate(self._win)) / 90)

    def _reopen(self) -> None:
        self._check()
        self._phase, self._win, self._base = "fill", None, None

    def _measuring(self, now: float) -> bool:
        return self._win is not None and (self._phase == "fill" or now - self._commit_t <= self._check_s)

    def on_video(self, pts: int, rtp_ts: int, rebased: bool):
        now = self._now()
        self._video = (pts, rtp_ts, now)
        if self._measuring(now):
            self._win["min_v"] = min(self._win["min_v"], now - pts / TICKS)
        if rebased:
            self._reopen()
        if not self._started:
            return []
        if self._phase == "fill":
            if self._win is not None and now - self._win["last"] > self._gap_s:
                self._win = None                   # the window's audio stopped: the next frame opens a new one
        elif now - (self._commit_t if self._phase == "wait" else self._last_real_t) > self._gap_s:
            self._gaps += 1
            self._reopen()
        if self._phase != "fill":
            return []
        nxt = self._start_pts if self._last_pts is None else self._last_pts + self._frame
        out = []
        while nxt <= pts:
            out.append((self._silent, nxt))
            self._last_pts = nxt
            nxt += self._frame
        self._silent_n += len(out)
        return out

    def on_audio(self, au: bytes, rtp_ts: int):
        if self.status != "on":
            self._drops["nometa"] += 1
            return []
        if self._video is None:
            self._drops["nometa"] += 1             # R4: audio before any video: counted in the end line's nometa
            return []
        now = self._now()
        vpts, vrtp, vt = self._video
        if self._phase == "fill" and self._win is None:
            self._clock.begin(rtp_ts)
            self._win = {"t0": now, "last": now, "min_a": float("inf"), "min_v": vt - vpts / TICKS}
            pos = 0
        else:
            pos = self._clock.pos(rtp_ts)
            if pos is None:                        # D23 re-base: this frame opens a new window
                self._reopen()
                return self.on_audio(au, rtp_ts)
        if self._measuring(now):
            self._win["min_a"] = min(self._win["min_a"], now - pos / TICKS)
        if self._phase == "fill":
            self._win["last"] = now
            if now - self._win["t0"] < self._anchor_s:
                self._drops["window"] += 1
                return []
            base = None
            if self._clock.mode == "shared":
                b = self._clock.shared_base(vpts, vrtp, rtp_ts)
                base = None if b is None else b - pos
            self._base = self._estimate(self._win) if base is None else base
            self._phase, self._commit_t = "wait", now
            self._windows += 1
        pts = self._base + pos
        if self._last_pts is not None and pts < self._last_pts + self._frame:
            self._drops["start" if self._phase == "wait" else "late"] += 1
            return []
        self._phase, self._real = "real", True
        self._last_real_t, self._last_pts = now, pts
        self._frames += 1
        return [(self._adts(au), pts)]

    def counters(self) -> dict:
        self._check()
        skew = 0
        if self._last_pts is not None and self._video is not None:
            skew = round((self._last_pts - self._video[0]) / 90)
        c = self._clock
        return {"frames": self._frames, "silent": self._silent_n, "gaps": self._gaps, "drops": dict(self._drops),
                "rebases": c.rebases, "late_meta": self._late_meta, "skew_ms": skew, "one": c.one, "zero": c.zero,
                "rmin": c.rmin, "rmax": c.rmax, "windows": self._windows, "anchor_ms": round(self._anchor_ms)}
```

- [ ] **Step 4: Run them; they pass.**

<!-- dry:T1:green -->
```bash
ut test_audio test_output.AudioOutput
```

Expected: `Ran 62 tests`, `OK` (49 in `test_audio`, 13 in `AudioOutput`).

- [ ] **Step 5: Mutants.** Each must turn `test_audio` red:

<!-- dry:T1:mutants -->
```bash
A=spike/ezviz/ezviz_source/audio.py
mut M1-noD23 $A 's/        elif abs(self.resid + step - SAMPLES_PER_FRAME) <= SAMPLES_PER_FRAME \/\/ 2:     # D23/        elif False:     # D23/' -- q test_audio
mut M2-firstframe $A 's/            self._win\["min_a"\] = min(self._win\["min_a"\], now - pos \/ TICKS)/            self._win["min_a"] = min(self._win["min_a"], now - pos \/ TICKS) if self._win["min_a"] == float("inf") else self._win["min_a"]/' -- q test_audio
mut M3-snap $A 's/            self._drops\["start" if self._phase == "wait" else "late"\] += 1/            pts = self._last_pts + self._frame; self._base = pts - pos  # M3 snap\n        if False:/' -- q test_audio
mut M4-nowindow $A 's/            if now - self._win\["t0"\] < self._anchor_s:/            if False:/' -- q test_audio
mut M5-nozero $A 's/            self.zero += 1/            pass/' -- q test_audio
mut M6-anchorms0 $A 's/            self._anchor_ms = max(self._anchor_ms, abs(self._base - self._estimate(self._win)) \/ 90)/            pass/' -- q test_audio
mut M7-noresidreset $A 's/        self._pos, self._last, self.resid, self.needs_anchor = 0, audio_rtp, 0, False/        self._pos, self._last, self.needs_anchor = 0, audio_rtp, False/' -- q test_audio
mut M8-minv-latest $A 's/            self._win\["min_v"\] = min(self._win\["min_v"\], now - pts \/ TICKS)/            self._win["min_v"] = now - pts \/ TICKS/' -- q test_audio
mut M9-noreopen-on-rebase $A 's/        if rebased:/        if False:/' -- q test_audio
mut M10-bound-whole-frame $A 's/        elif abs(self.resid + step - SAMPLES_PER_FRAME) <= SAMPLES_PER_FRAME \/\/ 2:     # D23/        elif abs(self.resid + step - SAMPLES_PER_FRAME) <= SAMPLES_PER_FRAME:     # D23/' -- q test_audio
mut M11-rebase-frame-lost $A 's/                return self.on_audio(au, rtp_ts)/                return []/' -- q test_audio
mut M12-floor-at-last $A 's/        if self._last_pts is not None and pts < self._last_pts + self._frame:/        if self._last_pts is not None and pts <= self._last_pts:/' -- q test_audio
mut M13-no-check-period $A 's/        return self._win is not None and (self._phase == "fill" or now - self._commit_t <= self._check_s)/        return self._win is not None and self._phase == "fill"/' -- q test_audio
mut M14-check-period-endless $A 's/ or now - self._commit_t <= self._check_s)/ or True)/' -- q test_audio
```

Expected: fourteen `killed` lines. M2 anchors at the first frame (C1's inheritance), M3 snaps as revision 7 did, M7 is
r3's prototype-slip class, M8 takes the latest picture instead of the least late. M10 is spec §8's "the residual bound
widened to a whole frame" (review M6); M11-M14 are the review's E2, E3 and E8 (M3-M5) and E8's other edge.

- [ ] **Step 6: Commit.**

<!-- dry:T1:green -->
```bash
git add -A && git commit -qm "feat(ezviz): W-25 rev 9 D23, D26, D27 in the audio track" && git log --oneline -1
```

---

### Task 2: The end line and `aud` on the end record (D27, D28)

**Files:**
- Modify: `spike/ezviz/ezviz_source/main.py` (`_audio_end`, new `_aud`, `end()`)
- Modify: `tests/ezviz/test_helper_w25.py`

**Interfaces:**
- Consumes Task 1's `counters()` keys.
- Produces:
  - the end line ` audio frames=… silent=… gaps=… drops=shape:…,size:…,nometa:…,late:…,window:…,start:…,mutation:…
    rebases=… one=… zero=… resid=<rmin>..<rmax> windows=… anchor_ms=… skew_ms=… late_meta=… errors=…`.
    `shape` stays first and `mutation` last, so `serve-ezviz-audio.test.sh`'s S3(c) regexes hold.
  - `Helper._aud() -> dict | None`, and the end record key `aud` (switch on only).

- [ ] **Step 1: Write the failing tests.**

<!-- dry:T2:diff -->
```diff
diff --git a/tests/ezviz/test_helper_w25.py b/tests/ezviz/test_helper_w25.py
index 12738be..faf6671 100644
--- a/tests/ezviz/test_helper_w25.py
+++ b/tests/ezviz/test_helper_w25.py
@@ -37,6 +37,7 @@ class HelperW25(HelperCase):
         self.assertIn("ezviz-source cam1: published audio=off\n", h.stderr)
         self.assertEqual(pmt_entries(ts)[0], [(0x24, 0x0100)])
         self.assertNotIn(" audio frames=", h.stderr)                       # the end line is today's
+        self.assertEqual([r for r in h.new() if "aud" in r], [])           # spec D28: no aud with the switch off
         pub = [r for r in h.new() if r["ev"] == "published"]
         self.assertEqual([(sorted(r), r["audio"]) for r in pub], [(["audio", "dur", "ev", "t"], "off")])   # spec D21
 
@@ -48,7 +49,15 @@ class HelperW25(HelperCase):
         self.assertGreater(sum(1 for p in packets(ts) if p["pid"] == 0x0101 and p["pusi"]), 50)   # ~5 s of silence
         self.assertEqual([r["audio"] for r in h.new() if r["ev"] == "published"], ["silent"])
         self.assertRegex(h.stderr, r"ezviz-source cam1: stop audio frames=0 silent=[1-9][0-9]* gaps=0 "
-                                   r"drops=shape:[1-9][0-9]*,size:0,nometa:0,late:0,mutation:0 rebases=0 skew_ms=-?[0-9]+ late_meta=0 errors=0\n")
+                                   r"drops=shape:[1-9][0-9]*,size:0,nometa:0,late:0,window:0,start:0,mutation:0 rebases=0 "
+                                   r"one=0 zero=0 resid=0\.\.0 windows=0 anchor_ms=0 skew_ms=-?[0-9]+ late_meta=0 errors=0\n")
+        end = [r for r in h.new() if r["ev"] == "stop"]                     # spec D28: the end record carries aud
+        self.assertEqual(len(end), 1)
+        aud = end[0]["aud"]
+        self.assertEqual(sorted(aud), ["anchor_ms", "one", "rebases", "skew_ms", "windows", "zero"])
+        self.assertTrue(all(type(v) is int for v in aud.values()), aud)
+        self.assertEqual({k: aud[k] for k in ("anchor_ms", "one", "rebases", "windows", "zero")},
+                         {"anchor_ms": 0, "one": 0, "rebases": 0, "windows": 0, "zero": 0})
 
     def test_audio_only_still_ends_no_video(self):                         # Review Focus 3; A3 I3
         tone = self.tmp / "tone.aac"
@@ -108,6 +117,19 @@ class AudioStep(unittest.TestCase):
         self.assertEqual(ledger.read_path(self.h.lp)[-1],
                          {"t": mock.ANY, "ev": "published", "dur": None, "audio": "silent"})
 
+    def test_aud_is_the_end_lines_numbers(self):                          # spec D27, D28
+        self.h.out.write_au(IDR, True, 0)
+        self.h._audio_step(VALID, {})
+        aud = self.h._aud()
+        line = self.h._audio_end()
+        for k, v in aud.items():
+            self.assertIn(f" {k}={v} ", line + " ")
+        self.assertIsNone(main.Helper("cam1", URL, False)._aud())          # switch off: no aud
+
+    def test_aud_never_raises(self):
+        self.h.out.audio_counters = lambda: 1 / 0
+        self.assertIsNone(self.h._aud())
+
     def test_0x43_known_at_the_first_idr_publishes_on(self):
         self.h._audio_step(VALID, {})                                    # before any IDR: stored
         self.h.out.write_au(IDR, True, 0)
```

- [ ] **Step 2: Run them; they fail.**

<!-- dry:T2:red -->
```bash
ut test_helper_w25
```

Expected: `FAILED (failures=1, errors=2)` (`'Helper' object has no attribute '_aud'`; the old end line).

- [ ] **Step 3: The code.**

<!-- dry:T2:diff -->
```diff
diff --git a/spike/ezviz/ezviz_source/main.py b/spike/ezviz/ezviz_source/main.py
index 614ecde..ef31622 100644
--- a/spike/ezviz/ezviz_source/main.py
+++ b/spike/ezviz/ezviz_source/main.py
@@ -152,13 +152,26 @@ class Helper:
             if c is None:
                 return ""
             d = {k: self.route.drops[k] for k in ("shape", "size")}      # a Counter: absent is 0
-            d |= {k: c["drops"].get(k, 0) for k in ("nometa", "late", "mutation")}
-            return (" audio frames=%d silent=%d gaps=%d drops=%s rebases=%d skew_ms=%d late_meta=%d errors=%d"
+            d |= {k: c["drops"].get(k, 0) for k in ("nometa", "late", "window", "start", "mutation")}
+            return (" audio frames=%d silent=%d gaps=%d drops=%s rebases=%d one=%d zero=%d resid=%d..%d windows=%d"
+                    " anchor_ms=%d skew_ms=%d late_meta=%d errors=%d"
                     % (c["frames"], c["silent"], c["gaps"], ",".join(f"{k}:{v}" for k, v in d.items()),
-                       c["rebases"], c["skew_ms"], c["late_meta"], self.audio_errors))
+                       c["rebases"], c["one"], c["zero"], c["rmin"], c["rmax"], c["windows"], c["anchor_ms"],
+                       c["skew_ms"], c["late_meta"], self.audio_errors))
         except Exception:                                    # noqa: BLE001
             return ""
 
+    def _aud(self):
+        """W-25 D28: the end record's `aud`, the end line's audio numbers as integers; None with the switch off or on
+        any error (the record goes on without it)."""
+        try:
+            c = self.out.audio_counters() if self.out is not None else None
+            if c is None:
+                return None
+            return {k: int(c[k]) for k in ("skew_ms", "anchor_ms", "rebases", "one", "zero", "windows")}
+        except Exception:                                    # noqa: BLE001
+            return None
+
     def _st(self):
         """W-34 D3: the end record's st, built before its critical section; None on any error (the record goes on)."""
         try:
@@ -203,6 +216,7 @@ class Helper:
                 try:
                     signals.hook("pause_end")                # R2-N9 test: a SIGTERM before the section
                     st = self._st()                          # W-34 D3: inside the retry, before the section
+                    aud = self._aud()                        # W-25 D28: likewise
                     with signals.critical():
                         signals.mark_ended()
                         t = time.time()
@@ -212,6 +226,8 @@ class Helper:
                                 r["why"] = self._why(ev)
                             if st:
                                 r["st"] = st                 # W-34 D1
+                            if aud is not None:
+                                r["aud"] = aud               # W-25 D28
                             L.append(r)
                             if ev == "auth_fail":            # E2: the latch, in the same section (P9)
                                 gate.write_latch(paths.state_dir(), self.name)
```

- [ ] **Step 4: Run them; they pass.**

<!-- dry:T2:green -->
```bash
ut test_helper_w25
```

Expected: `Ran 12 tests`, `OK`.

- [ ] **Step 5: Mutants.**

<!-- dry:T2:mutants -->
```bash
M=spike/ezviz/ezviz_source/main.py
mut A1-noaud $M 's/                                r\["aud"\] = aud               # W-25 D28/                                pass/' -- q test_helper_w25
mut A2-aud-when-off $M '/def _aud/,/return {k/ s/                return None/                return {}/' -- q test_helper_w25
mut A3-noanchorms-on-line $M 's/ anchor_ms=%d skew_ms/ skew_ms/; s/c\["windows"\], c\["anchor_ms"\],/c["windows"],/' -- q test_helper_w25
```

Expected: three `killed`.

- [ ] **Step 6: Commit.**

<!-- dry:T2:green -->
```bash
git add -A && git commit -qm "feat(ezviz): W-25 rev 9 end line counters and aud on the end record (D27, D28)" && git log --oneline -1
```

---

### Task 3: `ezviz-ledger.sh`'s `aud_since` (D28)

**Files:**
- Modify: `tests/hub/ezviz-ledger.sh`, `tests/hub/ezviz-ledger.test.sh`

**Interfaces:**
- Produces the line's last field `aud_since=n:<valid>,anchor_ms_max:<n>,skew_ms:<min>..<max>,rebases:<sum>,one:<sum>,
  zero:<sum>,windows:<sum>[,bad:<n>]`, or `-`. It is read on end records since `--since`; the exit code is unchanged.

- [ ] **Step 1: Write the failing tests.** The ten existing line assertions gain ` aud_since=-` before their `$`; one
  new case `ad` covers an older session (left out), two valid ones, three malformed ones (a string, a dict with a key
  missing, a dict with `"zero":"0"`: `bad:3`, review I2) and a switch-off ledger (`-`).

<!-- dry:T3:diff -->
```diff
diff --git a/tests/hub/ezviz-ledger.test.sh b/tests/hub/ezviz-ledger.test.sh
index a1abde0..b98adcc 100755
--- a/tests/hub/ezviz-ledger.test.sh
+++ b/tests/hub/ezviz-ledger.test.sh
@@ -16,8 +16,8 @@ run() {  # run NAME -- args; PRE seeds $T/$n/st/common/ezviz/state
 rc() { cat "$T/$1.rc"; }; O() { cat "$T/$1.out"; }; S='$T/$n/st/common/ezviz/state'; LJ='$T/$n/st/common/ezviz'
 PRE="{ L 0 attempt; L 2 login_ok; L 9 published; L 3000 stop; L 3010 attempt; L 3012 login_ok; L 3020 published; } > $S/cam1.ledger; { L 0 attempt; L 1 net_fail; L 100 attempt; L 102 login_ok; L 110 published; } > $S/cam2.ledger" run a -- --since $((E + 3005))
 check "two healthy ledgers: exit 0" 0 "$(rc a)"
-check "cam1 line" "ledger cam1: attempts=2 login_ok=2 published=2 ends=stop:1 open=P3 latched=0 max_attempts_any_60min=2 attempts_since=1 login_ok_since=1 last=published@2026-11-06T22:10:20Z audio_last=- audio_since=none:1 logouts_since=-" "$(O a | head -n 1)"
-check "cam2 line" "ledger cam2: attempts=2 login_ok=1 published=1 ends=net_fail:1 open=P3 latched=0 max_attempts_any_60min=2 attempts_since=0 login_ok_since=0 last=published@2026-11-06T21:21:50Z audio_last=- audio_since=- logouts_since=-" "$(O a | grep '^ledger cam2:')"
+check "cam1 line" "ledger cam1: attempts=2 login_ok=2 published=2 ends=stop:1 open=P3 latched=0 max_attempts_any_60min=2 attempts_since=1 login_ok_since=1 last=published@2026-11-06T22:10:20Z audio_last=- audio_since=none:1 logouts_since=- aud_since=-" "$(O a | head -n 1)"
+check "cam2 line" "ledger cam2: attempts=2 login_ok=1 published=1 ends=net_fail:1 open=P3 latched=0 max_attempts_any_60min=2 attempts_since=0 login_ok_since=0 last=published@2026-11-06T21:21:50Z audio_last=- audio_since=- logouts_since=- aud_since=-" "$(O a | grep '^ledger cam2:')"
 check "the last line is the limits line (no file: the default ceiling)" "limits logins_per_hour=60 source=default" "$(O a | tail -n 1)"
 check "one remote command, and it reads limits.json" "1 1" "$(grep -c 'ezviz/limits.json' "$T/a/st/cmds") $(wc -l < "$T/a/st/cmds")"
 F4="{ L 0 attempt; L 1 net_fail; L 61 attempt; L 62 net_fail; L 400 attempt; L 401 net_fail; L 3599 attempt; } > $S/cam1.ledger"
@@ -55,8 +55,8 @@ recs() { O "$1" | awk -v c="$2:" '$1 == "ledger" && $2 == c { n = 0; last = ""
   print n, last }'; }
 PRE="{ L 0 attempt; L 2 login_ok; printf '{\"t\":'; } > $S/cam1.ledger; { L 0 attempt; L 2 login_ok; L 9 published; } > $S/cam2.ledger" run t --
 check "C5: torn cam1 and healthy cam2: exit 0" 0 "$(rc t)"
-check "C5: cam1 parsed with the torn line dropped" 1 "$(O t | grep -c '^ledger cam1: attempts=1 login_ok=1 published=0 .*last=login_ok@2026-11-06T21:20:02Z audio_last=- audio_since=- logouts_since=-$')"
-check "C5: cam2 present and correct" "ledger cam2: attempts=1 login_ok=1 published=1 ends=- open=P3 latched=0 max_attempts_any_60min=1 attempts_since=1 login_ok_since=1 last=published@2026-11-06T21:20:09Z audio_last=- audio_since=none:1 logouts_since=-" "$(O t | grep '^ledger cam2:')"
+check "C5: cam1 parsed with the torn line dropped" 1 "$(O t | grep -c '^ledger cam1: attempts=1 login_ok=1 published=0 .*last=login_ok@2026-11-06T21:20:02Z audio_last=- audio_since=- logouts_since=- aud_since=-$')"
+check "C5: cam2 present and correct" "ledger cam2: attempts=1 login_ok=1 published=1 ends=- open=P3 latched=0 max_attempts_any_60min=1 attempts_since=1 login_ok_since=1 last=published@2026-11-06T21:20:09Z audio_last=- audio_since=none:1 logouts_since=- aud_since=-" "$(O t | grep '^ledger cam2:')"
 PRE="{ L 0 attempt; L 2 login_ok; L 9 published; L 70 stop; L 200 attempt; L 201 net_fail; } > $S/cam1.ledger" run lc --
 loc=$(python3 -I -B -c 'import sys; sys.path.insert(0, sys.argv[1]); from ezviz_source.ledger import parse
 r = parse(open(sys.argv[2], "rb").read()); print(len(r), r[-1]["ev"])' spike/ezviz "$T/lc/st/common/ezviz/state/cam1.ledger")
@@ -87,18 +87,24 @@ check "a non-string why counts as the plain class, no crash (Review Focus 5)" "0
 LA() { printf '{"t":%s,"ev":"published","dur":null,"audio":"%s"}\n' "$(( E + $1 ))" "$2"; }   # LA <offset s> <audio>
 PRE="{ L 0 attempt; L 2 login_ok; LA 9 off; L 3000 stop; L 3010 attempt; L 3012 login_ok; LA 3020 on; L 4000 stop; L 4100 attempt; L 4102 login_ok; LA 4110 silent; } > $S/cam1.ledger; { L 0 attempt; L 2 login_ok; L 9 published; } > $S/cam2.ledger" run au -- --since $((E + 3005))
 check "audio: exit 0" 0 "$(rc au)"
-check "audio: the last published says silent; since: on 1, silent 1 (the off one is older)" 1 "$(O au | grep -c '^ledger cam1: .* audio_last=silent audio_since=on:1,silent:1 logouts_since=-$')"
-check "audio: a record without the field (an older helper) reads as -" 1 "$(O au | grep -c '^ledger cam2: .* audio_last=- audio_since=- logouts_since=-$')"
+check "audio: the last published says silent; since: on 1, silent 1 (the off one is older)" 1 "$(O au | grep -c '^ledger cam1: .* audio_last=silent audio_since=on:1,silent:1 logouts_since=- aud_since=-$')"
+check "audio: a record without the field (an older helper) reads as -" 1 "$(O au | grep -c '^ledger cam2: .* audio_last=- audio_since=- logouts_since=- aud_since=-$')"
 # W-34 D12: last= skips logout records; logouts_since= counts them by res; st is never printed
 LO() { printf '{"t":%s,"ev":"logout","dur":0.05,"res":"%s","sent":1,"a":%s}\n' "$(( E + $1 ))" "$2" "$(( E + $3 ))"; }   # LO <offset> <res> <attempt offset>
 LS() { printf '{"t":%s,"ev":"stop","dur":2991.0,"st":{"imp":180,"rsa":211,"hk":3,"c":[[430,6]],"pk":1890,"idr":1907,"out":2412,"fx":2990}}\n' "$(( E + $1 ))"; }
 PRE="{ L 0 attempt; L 2 login_ok; L 9 published; LS 3000; LO 3001 ok 0; L 3060 attempt; L 3062 login_ok; L 3070 start_timeout; LO 3070 tmo 3060; L 3200 attempt; L 3202 login_ok; L 3210 published; L 3300 stop; LO 3301 nak 3200; } > $S/cam1.ledger; { L 0 attempt; L 2 login_ok; L 9 published; } > $S/cam2.ledger" run lo -- --since $((E + 3050))
 check "logout: exit 0" 0 "$(rc lo)"
-check "logout: last= is the session's end, not its logout; since: nak 1, tmo 1 (the ok one is older)" 1 "$(O lo | grep -c '^ledger cam1: attempts=3 login_ok=3 published=2 ends=start_timeout:1,stop:2 open=- .* last=stop@2026-11-06T22:15:00Z audio_last=- audio_since=none:1 logouts_since=nak:1,tmo:1$')"
+check "logout: last= is the session's end, not its logout; since: nak 1, tmo 1 (the ok one is older)" 1 "$(O lo | grep -c '^ledger cam1: attempts=3 login_ok=3 published=2 ends=start_timeout:1,stop:2 open=- .* last=stop@2026-11-06T22:15:00Z audio_last=- audio_since=none:1 logouts_since=nak:1,tmo:1 aud_since=-$')"
 check "logout: st is not printed (no st key, no st value)" 0 "$(O lo | grep -cE '(^|[^a-z_])(st|imp|rsa|hk|c|pk|idr|out|fx)["'"'"']?[:=]|1890|2412')"
-check "logout: a ledger without logouts reads -" 1 "$(O lo | grep -c '^ledger cam2: .* logouts_since=-$')"
+check "logout: a ledger without logouts reads -" 1 "$(O lo | grep -c '^ledger cam2: .* logouts_since=- aud_since=-$')"
 PRE="{ L 0 attempt; L 2 login_ok; L 9 published; L 3000 stop; LO 3001 skip 0; L 3010 attempt; L 3012 login_ok; L 3020 published; L 3030 stop; LO 3031 zzz 3010; } > $S/cam1.ledger" run lk -- --since $E
 check "logout skip/other: exit 0" 0 "$(rc lk)"
-check "logout: skip has its own bucket, an unknown res is other" 1 "$(O lk | grep -c '^ledger cam1: .* last=stop@2026-11-06T22:10:30Z .* logouts_since=skip:1,other:1$')"
+check "logout: skip has its own bucket, an unknown res is other" 1 "$(O lk | grep -c '^ledger cam1: .* last=stop@2026-11-06T22:10:30Z .* logouts_since=skip:1,other:1 aud_since=-$')"
+# W-25 rev 9 (spec D28): the end records' aud, summed per camera since --since; never more than its six numbers
+LD() { printf '{"t":%s,"ev":"stop","dur":1.0,"aud":{"skew_ms":%s,"anchor_ms":%s,"rebases":%s,"one":%s,"zero":%s,"windows":%s}}\n' "$(( E + $1 ))" "$2" "$3" "$4" "$5" "$6" "$7"; }   # LD <offset> skew anchor rebases one zero windows
+PRE="{ L 0 attempt; L 2 login_ok; LA 9 on; LD 100 99 77 5 5 5 5; L 3010 attempt; L 3012 login_ok; LA 3020 on; LD 3100 -8 12 0 100 0 1; L 3200 attempt; L 3202 login_ok; LA 3210 on; LD 3300 40 3 1 200 0 2; L 3400 attempt; L 3402 login_ok; LA 3410 on; printf '{\"t\":%s,\"ev\":\"stop\",\"dur\":1.0,\"aud\":\"x\"}\n' \$(( E + 3500 )); printf '{\"t\":%s,\"ev\":\"stop\",\"dur\":1.0,\"aud\":{\"skew_ms\":1,\"anchor_ms\":1,\"rebases\":0,\"one\":0,\"zero\":0}}\n' \$(( E + 3510 )); printf '{\"t\":%s,\"ev\":\"stop\",\"dur\":1.0,\"aud\":{\"skew_ms\":1,\"anchor_ms\":1,\"rebases\":0,\"one\":0,\"zero\":\"0\",\"windows\":1}}\n' \$(( E + 3520 )); } > $S/cam1.ledger; { L 0 attempt; L 2 login_ok; LA 9 off; L 100 stop; } > $S/cam2.ledger" run ad -- --since $((E + 3005))
+check "aud: exit 0" 0 "$(rc ad)"
+check "aud: two sessions since, the older one left out; a string, a missing key and a string number each counted as bad, never summed" 1 "$(O ad | grep -c '^ledger cam1: .* aud_since=n:2,anchor_ms_max:12,skew_ms:-8..40,rebases:1,one:300,zero:0,windows:3,bad:3$')"
+check "aud: a switch-off ledger (no aud) reads -" 1 "$(O ad | grep -c '^ledger cam2: .* aud_since=-$')"
 [ "$fail" = 0 ] && echo "ezviz-ledger.test: all ok" || echo "ezviz-ledger.test: FAILURES"
 exit "$fail"
```

- [ ] **Step 2: Run it; it fails.**

<!-- dry:T3:red -->
```bash
"${LOCK[@]}" bash tests/hub/ezviz-ledger.test.sh | tail -n 3
```

Expected: `FAIL` lines, then `ezviz-ledger.test: FAILURES`.

- [ ] **Step 3: The code.**

<!-- dry:T3:diff -->
```diff
diff --git a/tests/hub/ezviz-ledger.sh b/tests/hub/ezviz-ledger.sh
index f2b2cee..e9e27ac 100755
--- a/tests/hub/ezviz-ledger.sh
+++ b/tests/hub/ezviz-ledger.sh
@@ -16,6 +16,9 @@
 # W-34 D12: last= is the last record that is not a `logout` (a logout follows its session's end); logouts_since=
 # counts the logout records since --since by res, in the order ok,nak,err,tmo,skip (other: any other value), or -.
 # The end records' `st` is never printed.
+# W-25 D28: aud_since= sums the end records' `aud` since --since: n (records with a valid aud: a dict of exactly
+# skew_ms, anchor_ms, rebases, one, zero, windows, each an int), anchor_ms_max, skew_ms <min>..<max>, and the summed
+# rebases, one, zero and windows; `,bad:<n>` for an aud that is not valid; - when there is none.
 # Usage: M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> tests/hub/ezviz-ledger.sh [--since <epoch>]
 # Exit: 0 ok; 1 a camera is latched, its ledger is damaged, a rolling 60 min holds more attempts than the hub's
 #       ceiling in effect (the `limits` line: limits.json, else the default 60), or the hub's answer is incomplete;
@@ -95,6 +98,17 @@ for name in order:
     los = collections.Counter(r.get("res") if r.get("res") in ("ok", "nak", "err", "tmo", "skip") else "other"
                               for r in recs if r["ev"] == "logout" and r["t"] >= since)
     lsince = ",".join(f"{k}:{los[k]}" for k in ("ok", "nak", "err", "tmo", "skip", "other") if los[k]) or "-"
+    AUD = ("skew_ms", "anchor_ms", "rebases", "one", "zero", "windows")
+    auds = [r["aud"] for r in recs if r["ev"] in C.END_EVENTS and "aud" in r and r["t"] >= since]
+    good = [a for a in auds if isinstance(a, dict) and sorted(a) == sorted(AUD)
+            and all(type(a[k]) is int for k in AUD)]
+    asum = "-"
+    if good:
+        asum = (f"n:{len(good)},anchor_ms_max:{max(a['anchor_ms'] for a in good)},"
+                f"skew_ms:{min(a['skew_ms'] for a in good)}..{max(a['skew_ms'] for a in good)},"
+                + ",".join(f"{k}:{sum(a[k] for a in good)}" for k in ("rebases", "one", "zero", "windows")))
+    if len(auds) > len(good):
+        asum = ("" if asum == "-" else asum + ",") + f"bad:{len(auds) - len(good)}"
     last, own = "none", [r for r in recs if r["ev"] != "logout"]
     if own:
         ts = datetime.datetime.fromtimestamp(own[-1]["t"], datetime.timezone.utc)
@@ -103,7 +117,7 @@ for name in order:
           f"ends={','.join(f'{k}:{v}' for k, v in sorted(ends.items())) or '-'} open={op} latched={int(latched)} "
           f"max_attempts_any_60min={mx} attempts_since={n('attempt', since)} login_ok_since={n('login_ok', since)} last={last} "
           f"audio_last={alast} audio_since={','.join(f'{k}:{v}' for k, v in sorted(asince.items())) or '-'} "
-          f"logouts_since={lsince}")
+          f"logouts_since={lsince} aud_since={asum}")
     bad = bad or latched or mx > lim.logins_per_hour
 print(f"limits logins_per_hour={lim.logins_per_hour} source={lim.source}")
 sys.exit(1 if bad else 0)
```

- [ ] **Step 4: Run it; it passes.**

<!-- dry:T3:green -->
```bash
"${LOCK[@]}" bash tests/hub/ezviz-ledger.test.sh | tail -n 1
```

Expected: `ezviz-ledger.test: all ok`.

- [ ] **Step 5: Mutants.**

<!-- dry:T3:mutants -->
```bash
L=tests/hub/ezviz-ledger.sh
mut L1-no-since $L 's/ and "aud" in r and r\["t"\] >= since\]/ and "aud" in r]/' -- "${LOCK[@]}" bash tests/hub/ezviz-ledger.test.sh
mut L2-no-bad $L 's/    if len(auds) > len(good):/    if False:/' -- "${LOCK[@]}" bash tests/hub/ezviz-ledger.test.sh
mut L3-min-anchor $L 's/max(a\[.anchor_ms.\] for a in good)/min(a["anchor_ms"] for a in good)/' -- "${LOCK[@]}" bash tests/hub/ezviz-ledger.test.sh
mut L4-no-int-check $L 's/            and all(type(a\[k\]) is int for k in AUD)\]/            and True]/' -- "${LOCK[@]}" bash tests/hub/ezviz-ledger.test.sh
mut L5-no-key-check $L 's/isinstance(a, dict) and sorted(a) == sorted(AUD)$/isinstance(a, dict) and True/' -- "${LOCK[@]}" bash tests/hub/ezviz-ledger.test.sh
```

Expected: five `killed`. L4 and L5 are the review's EL1 and EL2 (I2), which survived plan revision 1's case `ad`.

- [ ] **Step 6: Commit.**

<!-- dry:T3:green -->
```bash
git add -A && git commit -qm "feat(hub): W-25 rev 9 ezviz-ledger aud_since (D28)" && git log --oneline -1
```

---

### Task 4: 64 kbit/s (D24) and the audio constants test

**Files:**
- Modify: `spike/ezviz/ezviz_source/constants.py` (`AUDIO_BITRATE`), `tests/ezviz/restart_gate.py:71` (`64k`, A6)
- Modify: `tests/ezviz/test_output.py` (`SWITCH_ON`), `tests/ezviz/test_restart_gate.py`, `tests/ezviz/test_runtime.py`

**Interfaces:** `test_audio_constants_match_findings` reads the last `probe camN: … audio={…}` line of each camera in
`docs/w25-findings.md`. Today those are GB's first run; after the repeat, its lines. It then applies D4's rule
(`"shared"` only if both chose it) and the bitrate maximum (D24). After the repeat, the same test pins the constants
to the repeat's lines, with no code change.

- [ ] **Step 1: Write the failing tests.**

<!-- dry:T4:diff -->
```diff
diff --git a/tests/ezviz/test_output.py b/tests/ezviz/test_output.py
index 6037696..ae39f22 100644
--- a/tests/ezviz/test_output.py
+++ b/tests/ezviz/test_output.py
@@ -283,7 +283,7 @@ class OutputTest(unittest.TestCase):
 IDR, TRAIL = b"\x00\x00\x00\x01\x26\x01\x80abc", b"\x00\x00\x00\x01\x02\x01\x80de"
 URL = "rtsp://127.0.0.1:8554/x"
 SWITCH_ON = ["/f", "-hide_banner", "-loglevel", "error", "-analyzeduration", "500000", "-f", "mpegts", "-i", "pipe:0",
-             "-progress", "pipe:1", "-nostats", "-map", "0:v", "-map", "0:a?", "-c:v", "copy", "-c:a", "aac", "-b:a", "32000", "-ar", "16000", "-ac",
+             "-progress", "pipe:1", "-nostats", "-map", "0:v", "-map", "0:a?", "-c:v", "copy", "-c:a", "aac", "-b:a", "64000", "-ar", "16000", "-ac",
              "1", "-max_interleave_delta", "500000", "-muxdelay", "0", "-f", "rtsp", "-rtsp_transport", "tcp", URL]
 
 
diff --git a/tests/ezviz/test_restart_gate.py b/tests/ezviz/test_restart_gate.py
index ee5cb43..39c168e 100644
--- a/tests/ezviz/test_restart_gate.py
+++ b/tests/ezviz/test_restart_gate.py
@@ -196,6 +196,10 @@ class Commands(unittest.TestCase):
         self.assertIn("500000", rg.SWITCH_ON)
         self.assertNotIn("0.5s", rg.SWITCH_ON)
 
+    def test_switch_on_bitrate_follows_the_constant(self):                   # W-25 D24 (review A6): the synthetic argv
+        from ezviz_source import constants as C
+        self.assertEqual(rg.SWITCH_ON[rg.SWITCH_ON.index("-b:a") + 1], "%dk" % (C.AUDIO_BITRATE // 1000))
+
 
 class WaitListen(unittest.TestCase):
     """The gate waits for go2rtc's RTSP listen instead of a fixed second (W-25 Task 14: the S3dm wave)."""
diff --git a/tests/ezviz/test_runtime.py b/tests/ezviz/test_runtime.py
index 48b0d05..839c868 100644
--- a/tests/ezviz/test_runtime.py
+++ b/tests/ezviz/test_runtime.py
@@ -54,6 +54,21 @@ class TestRuntime(unittest.TestCase):
             self.assertNotIn("PROVISIONAL", line[0], name)             # settled by gate GA (Task 21)
             self.assertIn("gate GA", line[0], name)
 
+    def test_audio_constants_match_findings(self):
+        """W-25 D24 (plan rev 9 Task 4): the audio constants are the rules applied to the latest GB line of each camera
+        in docs/w25-findings.md: one AUDIO_RATE/AUDIO_CHANNELS pair from both, AUDIO_CLOCK "shared" only if both
+        chose it (D4), AUDIO_BITRATE the larger of the two (5.4)."""
+        import json
+        doc = (_path.REPO / "docs/w25-findings.md").read_text()
+        last = {}
+        for cam, js in re.findall(r"^probe (cam[12]): .* audio=(\{.*\})$", doc, re.M):
+            last[cam] = json.loads(js)["chosen"]
+        self.assertEqual(sorted(last), ["cam1", "cam2"], "a GB line for each camera")
+        ch = list(last.values())
+        self.assertEqual({(c["rate"], c["ch"]) for c in ch}, {(C.AUDIO_RATE, C.AUDIO_CHANNELS)})
+        self.assertEqual(C.AUDIO_CLOCK, "shared" if all(c["clock"] == "shared" for c in ch) else "arrival")
+        self.assertEqual(C.AUDIO_BITRATE, max(c["bitrate"] for c in ch))
+
     def test_starttimeout_is_w34s(self):                               # W-34 D6, review N7
         self.assertEqual(C.STARTTIMEOUT_S, 60)
         src = (_path.PKG / "ezviz_source/constants.py").read_text()
```

- [ ] **Step 2: Run them; they fail.**

<!-- dry:T4:red -->
```bash
ut test_runtime.TestRuntime.test_audio_constants_match_findings test_output.AudioOutput.test_argv_rtp_audio test_restart_gate
```

Expected: `Ran 37 tests`, `FAILED (failures=2)` (`32000 != 64000`, and the argv's `'32000'`). `test_switch_on_bitrate_follows_the_constant` stays green here (gate and constant both 32k); mutant B2 below is what turns it red.

- [ ] **Step 3: The code.**

<!-- dry:T4:diff -->
```diff
diff --git a/spike/ezviz/ezviz_source/constants.py b/spike/ezviz/ezviz_source/constants.py
index 7c147b0..1d17105 100644
--- a/spike/ezviz/ezviz_source/constants.py
+++ b/spike/ezviz/ezviz_source/constants.py
@@ -32,7 +32,7 @@ NO_VIDEO_S = 20                # W-27 D3: in P3, no access unit for this long wh
 AUDIO_RATE = 16000             # gate GB (Task 15)
 AUDIO_CHANNELS = 1             # gate GB (Task 15)
 AUDIO_CLOCK = "arrival"        # gate GB (Task 15)
-AUDIO_BITRATE = 32000          # gate GB (Task 15)
+AUDIO_BITRATE = 64000          # W-25 D24: the larger of the two GB lines (cam1 32000, cam2 64000)
 AUDIO_GAP_S = 1.0              # gate GB (Task 15)
 AUDIO_ANCHOR_S = 1.0           # W-25 D26: the start window, seconds of real frames watched before the anchor
 AUDIO_ANCHOR_CHECK_S = 10.0    # W-25 D27: anchor_ms compares the anchor with the window plus this many seconds
diff --git a/tests/ezviz/restart_gate.py b/tests/ezviz/restart_gate.py
index 4be8bc3..87c00aa 100644
--- a/tests/ezviz/restart_gate.py
+++ b/tests/ezviz/restart_gate.py
@@ -68,7 +68,7 @@ INPUTS = {   # frigate/ffmpeg_presets.py (v0.18.2) PRESETS_INPUT; -user_agent dr
 }
 RECORD_AUDIO_COPY = ["-f", "segment", "-segment_time", "10", "-segment_format", "mp4", "-reset_timestamps", "1",
                      "-strftime", "1", "-c", "copy"]          # preset-record-generic-audio-copy
-SWITCH_ON = ["-map", "0:v", "-map", "0:a?", "-c:v", "copy", "-c:a", "aac", "-b:a", "32k", "-ar", "16000", "-ac", "1",
+SWITCH_ON = ["-map", "0:v", "-map", "0:a?", "-c:v", "copy", "-c:a", "aac", "-b:a", "64k", "-ar", "16000", "-ac", "1",
              "-max_interleave_delta", "500000"]               # spec §5.4 (D7, D13')
 SNAP_FILE = Path(os.environ.get("M7C_AMD64_SNAP")
                  or Path.home() / ".cache/frigate-m7c-evidence/amd64/frigate_0.18.2_amd64.snap")
```

- [ ] **Step 4: Run them; they pass.**

<!-- dry:T4:green -->
```bash
ut test_runtime test_output.AudioOutput.test_argv_rtp_audio test_restart_gate
```

Expected: `OK`.

- [ ] **Step 5: Mutants.**

<!-- dry:T4:mutants -->
```bash
mut B1-bitrate-32k spike/ezviz/ezviz_source/constants.py 's/^AUDIO_BITRATE = 64000 /AUDIO_BITRATE = 32000 /' -- q test_runtime.TestRuntime.test_audio_constants_match_findings
mut B2-gate-32k tests/ezviz/restart_gate.py 's/"-b:a", "64k"/"-b:a", "32k"/' -- q test_restart_gate
mut B3-clock-shared spike/ezviz/ezviz_source/constants.py 's/^AUDIO_CLOCK = "arrival"/AUDIO_CLOCK = "shared"/' -- q test_runtime.TestRuntime.test_audio_constants_match_findings
```

Expected: three `killed`.

- [ ] **Step 6: Commit.**

<!-- dry:T4:green -->
```bash
git add -A && git commit -qm "feat(ezviz): W-25 rev 9 AUDIO_BITRATE 64000 and the audio constants test (D24)" && git log --oneline -1
```

---

### Task 5: The probe's `steps`, `d23` and `start` (D25, D26, r1)

**Files:**
- Modify: `tests/ezviz/probe.py` (`AudioDiag`, new module function `drift`)
- Modify: `tests/ezviz/test_probe.py` (imports `B`, `SHAPES` from `test_audio`)

**Interfaces:** `AudioDiag.result()` gains these fields:
- `steps.top`: the 8 most common signed step values as `[value, count]`; `steps.min` and `steps.max`.
- `d23`: `rebases`, `zero`, `one`, `rmin`, `rmax`, `resid_med` (the first and the last 10 s), `slope` (samples a
  second), `to512_h` (at most 999) and `round: {drops, holes}`.
  - The helper's own `AudioClock` runs in arrival mode. It begins at the first frame after a picture, and again after
    each re-base.
  - **r1:** the slope is a least-squares slope over all frames, pooled over the segments between re-bases (one
    intercept each). `round` is §13's rounding alternative over the same stamps: a step of 0 frames or fewer is a
    drop, 2 or more a hole.
- `start`: `first_ms` (skew720 `first − first_med` in ms), and `anchor_ms` and `windows` from the helper's own
  `AudioTrack`, run over the probe's arrival times.

The repeat's pass rules (D25, as re-checked) read `d23.rebases` 0, `d23.zero` 0, `d23.to512_h` ≥ 1 and
`start.anchor_ms` ≤ 40. `d23.round` and `slope` are what lets one repeat decide between D23 and rounding (r1).
**A note for the repeat's reader:** on a stamping tick, the rounding alternative flaps near a half-frame boundary. The
dry run's 300-ppm tick10 drift gave `round` drops 41 and holes 42 in 120 s, where D23 re-based once. Read `round`
together with `slope`, not alone.

- [ ] **Step 1: Write the failing tests.** Plan revision 2 adds: a 142-ms late first frame in the `start` test (review
  M6, cam2's GB value); `test_d23_equals_a_direct_run_of_the_helpers_clock` (M6, spec §8's "a direct run of
  AudioClock over the same timestamps"); a backward step in the `steps` test (M7: `steps.top`/`min` are signed);
  `test_drift_caps_the_hours_at_999` (M7).

<!-- dry:T5:diff -->
```diff
diff --git a/tests/ezviz/test_probe.py b/tests/ezviz/test_probe.py
index 5f44ee2..94b5d42 100644
--- a/tests/ezviz/test_probe.py
+++ b/tests/ezviz/test_probe.py
@@ -5,7 +5,9 @@ probe.py <state-dir> <camdir> <name> <minutes> <form> <count> <ffmpeg>; its ledg
 """
 import _path  # noqa: F401
 import json
+import math
 import os
+import random
 import re
 import shutil
 import socket
@@ -19,6 +21,7 @@ from pathlib import Path
 
 import fixtures
 from ezviz_source import limits, policy
+from test_audio import B, SHAPES
 from fixtures import CANARIES, CODE, LOOPBACK, SERIAL, SNAP_FILE, evs, rec, real_ffmpeg  # noqa: F401
 from fixtures import desc43, rfc3640, rtp_body, tlvs
 
@@ -597,7 +600,9 @@ class AudioDiagTest(unittest.TestCase):
         rows = [(0.1, 0), (0.164, 1024), (0.364, 2048), (0.374, 3072), (0.438, 4000), (0.502, 5040), (0.566, 6081)]
         self._feed(d, rows)
         r = d.result()
-        self.assertEqual(r["steps"], {"1024": 4, "other": 2, "jitter": 2})   # jitter is a subset of "1024"
+        self.assertEqual({k: r["steps"][k] for k in ("1024", "other", "jitter")},
+                         {"1024": 4, "other": 2, "jitter": 2})              # jitter is a subset of "1024"
+        self.assertEqual((r["steps"]["min"], r["steps"]["max"]), (928, 1041))   # rev 9: the signed values too
 
     def test_kbps_and_bitrate_from_the_unrounded_value(self):        # Task 3b M7: 32.04 kbit/s -> 40000, not 32000
         d = probe.AudioDiag(fixtures.real_ffmpeg())
@@ -619,6 +624,119 @@ class AudioDiagTest(unittest.TestCase):
         d.video(0.0, rtp_ts=0, idr=True)
         self.assertEqual(d.result()["desc43_before_idr"], 0)
 
+    # W-25 plan rev 9 Task 5 (spec D25, D26, r1): the step values, d23 and start
+    def _session(self, shape, seconds=60, first_late=0.0, seed=5, slow_until=0.0):
+        """A probe session on one of findings GB2's shapes: 0x43, then a picture every 40 ms (IDR every 2 s) and an audio
+        frame every 64 ms, each arriving 0-8 ms after its capture, the audio due before first_late held until then, and
+        the audio captured before slow_until 100 ms later still."""
+        rnd, d = random.Random(seed), probe.AudioDiag(fixtures.real_ffmpeg())
+        d.packet(0.0, rtp_body(112, 1, 0, b"", ext=tlvs(desc43(16000, 1))), reasm_desc={})
+        ev = [(0.01 + 0.04 * i + rnd.uniform(0, 0.002), 0, i) for i in range(int(seconds / 0.04))]
+        prev = 0.0
+        for k in range(int(seconds / 0.064)):
+            c = 0.04 + 0.064 * k
+            a = max(c + rnd.uniform(0, 0.008) + (0.1 if c < slow_until else 0.0), first_late if c < first_late else 0.0,
+                    prev + 1e-4)
+            prev = a
+            ev.append((a, 1, k))
+        for t, kind, x in sorted(ev):
+            if kind == 0:
+                d.video(t, rtp_ts=(7 + 3600 * x) % 2**32, idr=x % 50 == 0)
+            else:
+                d.packet(t, rtp_body(104, x + 2, SHAPES[shape](x), rfc3640(b"x" * 60)), reasm_desc={})
+        return d.result()
+
+    def test_steps_top_min_max_are_the_signed_step_values(self):
+        r = self._session("tick10")
+        self.assertEqual(sorted(v for v, _ in r["steps"]["top"]), [960, 1120])
+        self.assertEqual(sum(n for _, n in r["steps"]["top"]), r["pkts"] - 1)
+        self.assertEqual((r["steps"]["min"], r["steps"]["max"]), (960, 1120))
+        r = self._session("pair")
+        self.assertEqual((r["steps"]["min"], r["steps"]["max"]), (0, 2048))
+        self.assertEqual(self._session("1024")["steps"]["top"], [[1024, r["pkts"] - 1]])
+        SHAPES["back"] = lambda k: (B + 1024 * k - (2048 if k == 30 else 0)) % 2**32   # one stamp a frame behind
+        try:
+            r = self._session("back")
+        finally:
+            del SHAPES["back"]
+        self.assertEqual((r["steps"]["min"], r["steps"]["max"]), (-1024, 3072))    # plan review M7: signed, not 2**32-1024
+        self.assertIn([-1024, 1], r["steps"]["top"])
+
+    def test_d23_is_the_helpers_clock_over_the_session(self):
+        want = {"1024": (0, 0, 0, 0, 0, 0), "tick10": (0, 0, -128, 0, 0, 0)}
+        for shape, (rebases, zero, rmin, rmax, drops, holes) in want.items():
+            with self.subTest(shape=shape):
+                d23 = self._session(shape)["d23"]
+                self.assertEqual((d23["rebases"], d23["zero"], d23["rmin"], d23["rmax"],
+                                  d23["round"]["drops"], d23["round"]["holes"]),
+                                 (rebases, zero, rmin, rmax, drops, holes))
+                self.assertLess(abs(d23["slope"]), 0.05)               # samples per second
+                self.assertGreaterEqual(d23["to512_h"], 24)          # no drift worth a re-base
+        self.assertGreater(self._session("tick10")["d23"]["one"], 800)
+
+    def test_d23_equals_a_direct_run_of_the_helpers_clock(self):    # plan review M6 (spec 8): the same stamps, by hand
+        from ezviz_source import audio
+        for shape in ("tick10", "pair", "90k"):
+            with self.subTest(shape=shape):
+                c = audio.AudioClock(16000, "arrival")
+                c.begin(SHAPES[shape](0))                            # _session's first audio frame follows a picture
+                for k in range(1, int(60 / 0.064)):
+                    if c.pos(SHAPES[shape](k)) is None:
+                        c.begin(SHAPES[shape](k))
+                d23 = self._session(shape)["d23"]
+                self.assertEqual((d23["rebases"], d23["zero"], d23["one"], d23["rmin"], d23["rmax"]),
+                                 (c.rebases, c.zero, c.one, c.rmin, c.rmax))
+
+    def test_drift_caps_the_hours_at_999(self):                      # plan review M7
+        self.assertEqual(probe.drift([[(0.0, 0), (100.0, 0.001)]])[1], 999.0)    # 1e-5 samples/s: 14222 h, capped
+        self.assertEqual(probe.drift([[(0.0, 0), (100.0, 0)]]), (0.0, 999.0))      # flat
+        self.assertEqual(probe.drift([[(0.0, 0), (3600.0, 256)]])[1], 1.0)        # 256 samples an hour from 256: 1 h
+
+    def test_d23_begins_at_the_first_frame_after_a_picture(self):   # spec D25: anchored as the helper anchors
+        d = probe.AudioDiag(fixtures.real_ffmpeg())
+        d.packet(0.0, rtp_body(112, 1, 0, b"", ext=tlvs(desc43(16000, 1))), reasm_desc={})
+        for k in range(3):                                           # before any picture: two steps of 0, not counted
+            d.packet(0.01 + k * 0.001, rtp_body(104, k + 2, 5000, rfc3640(b"x" * 60)), reasm_desc={})
+        d.video(0.05, rtp_ts=0, idr=True)
+        for k in range(10):
+            d.packet(0.06 + k * 0.064, rtp_body(104, k + 5, 5000 + 1024 * k, rfc3640(b"x" * 60)), reasm_desc={})
+        d23 = d.result()["d23"]
+        self.assertEqual((d23["zero"], d23["rebases"], d23["one"]), (0, 0, 0))
+
+    def test_d25_fails_pair_and_90k(self):                           # A6 I1: pair has steps of 0; 90k re-bases
+        pair = self._session("pair")["d23"]
+        self.assertGreater(pair["zero"], 400)
+        self.assertEqual((pair["round"]["drops"] > 400, pair["round"]["holes"] > 400), (True, True))
+        self.assertGreater(self._session("90k")["d23"]["rebases"], 100)
+
+    def test_drift_is_a_least_squares_slope_with_the_rounding_alternative(self):   # r1
+        # stamps 300 ppm fast: the residual grows 0.3072 samples a frame (4.8 a second), so D23 re-bases once (at +-512)
+        # inside 120 s; the slope is pooled over the segments either side of it, and the rounding rule (spec 13) shows
+        # the same drift as a 2-frame step instead
+        SHAPES["drift"] = lambda k: (B + 160 * math.floor(6.4 * k * 1.0003 + 1e-9)) % 2**32
+        try:
+            d23 = self._session("drift", seconds=120)["d23"]
+        finally:
+            del SHAPES["drift"]
+        self.assertEqual(d23["rebases"], 1)
+        self.assertAlmostEqual(d23["slope"], 4.8, delta=0.3)       # samples per second, least squares
+        self.assertLess(d23["to512_h"], 1.0)                         # fails D25's 1-hour rule
+        self.assertGreater(d23["resid_med"][1], d23["resid_med"][0])
+        self.assertGreaterEqual(d23["round"]["holes"], 1)            # the rounding rule's evidence for the same drift
+
+    def test_start_gives_the_first_frames_lateness_and_the_windows_anchor(self):   # C1, D26
+        on = self._session("1024")["start"]
+        late = self._session("1024", first_late=0.04 + 0.255)["start"]   # the first frame (captured at 0.04) 255 ms late
+        late142 = self._session("1024", first_late=0.04 + 0.142)["start"]   # plan review M6: cam2's GB value too
+        self.assertLess(abs(on["first_ms"]), 15)
+        self.assertAlmostEqual(late["first_ms"], -255, delta=20)
+        self.assertAlmostEqual(late142["first_ms"], -142, delta=20)
+        for s in (on, late, late142):
+            self.assertLessEqual(s["anchor_ms"], 5)
+            self.assertEqual(s["windows"], 1)
+        slow = self._session("1024", slow_until=2.0)["start"]          # the window saw only audio 100 ms slow
+        self.assertAlmostEqual(slow["anchor_ms"], 100, delta=10)       # D27: the check period's estimate disagrees
+
     def test_close_is_idempotent_and_ends_the_decoder(self):         # Task 3b M8: AudioDiag.close() itself
         with tempfile.TemporaryDirectory() as tmp:
             fake = Path(tmp) / "ffmpeg"
```

- [ ] **Step 2: Run them; they fail.**

<!-- dry:T5:red -->
```bash
ut test_probe.AudioDiagTest
```

Expected: `Ran 16 tests`, `FAILED (errors=13)` (`KeyError: 'd23'`, `'top'`, `'start'`; the dry run's count on cf07e3a).

- [ ] **Step 3: The code.**

<!-- dry:T5:diff -->
```diff
diff --git a/tests/ezviz/probe.py b/tests/ezviz/probe.py
index ee39d1e..3fb6c2b 100644
--- a/tests/ezviz/probe.py
+++ b/tests/ezviz/probe.py
@@ -199,7 +199,14 @@ class AudioDiag:
     steps: "1024" counts every RTP step within +-(rate // 1000) samples of 1024, "other" every other step, and "jitter"
     is a SEPARATE count, a subset of "1024": those steps whose arrival gap was over half a frame off nominal. One late
     packet shows as two jitter counts (the long gap before it and the short one after it).
-    close() ends the decoder child and is idempotent; the caller runs it on every exit path, result() runs it too."""
+    close() ends the decoder child and is idempotent; the caller runs it on every exit path, result() runs it too.
+    W-25 rev 9 (spec D25, D26, review r1): steps.top/min/max are the signed step values; d23 runs the helper's own
+    AudioClock (arrival, begun at the first frame after a picture, begun again after each re-base) over the stamps:
+    rebases, zero, one, the residual's range, resid_med (first and last 10 s), slope (samples a second, least squares
+    pooled over the segments between re-bases), to512_h (hours until the last segment's fit reaches +-512, at most
+    999) and round, spec 13's rounding alternative over the same stamps (drops: a step of 0 frames or fewer; holes: 2 or
+    more). start gives first_ms (skew720 first - first_med, in ms) and the helper's own AudioTrack's D26 window run
+    over the arrival times: anchor_ms, windows."""
 
     def __init__(self, ffmpeg):
         from ezviz_source import aac, annexb, output
@@ -213,6 +220,16 @@ class AudioDiag:
         self.skew = []                                              # (t, skew720) per audio frame after a picture
         self.idr_ts = []
         self.proc, self.frames, self.errors, self._threads = None, 0, 0, []
+        from ezviz_source import audio, constants as C
+        self.signed = Counter()                                     # every step value, signed int32 (D25)
+        self.clock = None                                           # d23: the helper's AudioClock
+        self.seg = []                                               # d23: [(t, residual)] per segment between re-bases
+        self.rnd = None                                             # spec 13: (first stamp, unwrapped, last index)
+        self.rdrops = self.rholes = 0
+        self.now = 0.0
+        self.track = audio.AudioTrack(C.AUDIO_RATE, C.AUDIO_CHANNELS, "arrival", C.AUDIO_GAP_S, now=lambda: self.now)
+        self.audio = audio
+        self.v0 = None                                              # the first IDR's RTP stamp: the track's PTS 0
 
     @staticmethod
     def _desc_len(ext: bytes) -> int:
@@ -264,6 +281,18 @@ class AudioDiag:
             self.first["aac_s"] = t
         if self.last_ts is not None:
             step = (ts - self.last_ts) & 0xFFFFFFFF
+            sstep = step - (1 << 32) if step >= 1 << 31 else step
+            self.signed[sstep] += 1
+            if self.rnd is not None:                                # spec 13: round((stamp - first) / 1024)
+                first, run, last = self.rnd
+                run += sstep
+                idx = round(run / aac.SAMPLES_PER_FRAME)
+                if idx - last <= 0:
+                    self.rdrops += 1
+                else:
+                    self.rholes += idx - last >= 2
+                    last = idx
+                self.rnd = (first, run, last)
             rate = self.route.meta[0] if self.route.meta else 16000
             nominal = aac.SAMPLES_PER_FRAME
             if abs(step - nominal) <= rate // 1000:                 # spec 5.2: a step is 1024 within +-1 ms of samples
@@ -273,6 +302,21 @@ class AudioDiag:
             else:
                 self.steps["other"] += 1
         self.last_ts, self.last_t = ts, t
+        if self.v is not None:                                      # d23 from the first frame after a picture
+            if self.clock is None:
+                self.clock = self.audio.AudioClock(self.route.meta[0] if self.route.meta else 16000, "arrival")
+                self.clock.begin(ts)
+                self.seg.append([(t, 0)])
+                self.rnd = (ts, 0, 0)
+            elif self.clock.pos(ts) is None:
+                self.clock.begin(ts)
+                self.seg.append([(t, 0)])
+            else:
+                self.seg[-1].append((t, self.clock.resid))
+        if self.v0 is not None:                                     # D26's window, the helper's own track
+            self.now = t
+            self.track.on_meta(self.route.meta)
+            self.track.on_audio(au, ts)
         if self.v is not None:                                      # 45a - 8v in 720 kHz units, the library's wrap, then
             wrap = ((45 * ts - 8 * self.v[0] + 2 ** 31) % 2 ** 32) - 2 ** 31      # the arrival term (m3)
             self.skew.append((t, round(wrap - 720000 * (t - self.v[1]))))
@@ -286,11 +330,29 @@ class AudioDiag:
 
     def video(self, t: float, rtp_ts: int, idr: bool) -> None:
         self.v = (rtp_ts, t)
+        if idr and self.v0 is None:
+            self.v0 = rtp_ts
+            self.now = t
+            self.track.start(self.route.meta, 0)
+        if self.v0 is not None:
+            self.now = t
+            self.track.on_video((rtp_ts - self.v0) & 0xFFFFFFFF, rtp_ts, False)
         if idr:
             self.idr_ts.append(rtp_ts)
             if self.first["idr_s"] is None:
                 self.first["idr_s"] = t
 
+    def _d23(self) -> dict:
+        c, rows = self.clock, [x for s in self.seg for x in s]
+        if c is None:
+            return None
+        t0, t1 = rows[0][0], rows[-1][0]
+        med = lambda xs: round(statistics.median(xs)) if xs else None
+        slope, h = drift(self.seg)
+        return {"rebases": c.rebases, "zero": c.zero, "one": c.one, "rmin": c.rmin, "rmax": c.rmax,
+                "resid_med": [med([r for t, r in rows if t <= t0 + 10]), med([r for t, r in rows if t >= t1 - 10])],
+                "slope": slope, "to512_h": h, "round": {"drops": self.rdrops, "holes": self.rholes}}
+
     def close(self) -> None:
         proc, self.proc = self.proc, False                          # idempotent; later packets see no decoder
         if proc:
@@ -327,11 +389,17 @@ class AudioDiag:
         idr = [((b - a) & 0xFFFFFFFF) / 90000 for a, b in zip(self.idr_ts, self.idr_ts[1:])]
         f = self.first
         r3 = lambda x: None if x is None else round(x, 3)
+        tc = self.track.counters()
         return {"pkts": self.pkts, "ext4000": self.route.ext_4000,
                 "desc43": {"len": self.d43_len, "rate": rate, "ch": ch, "n": self.d43_n},
                 "bad": {"shape": self.route.drops["shape"], "size": self.route.drops["size"]},
                 "au": {"min": min(self.sizes, default=0), "med": med(self.sizes) or 0, "max": max(self.sizes, default=0)},
-                "steps": {"1024": self.steps["1024"], "other": self.steps["other"], "jitter": self.steps["jitter"]},
+                "steps": {"1024": self.steps["1024"], "other": self.steps["other"], "jitter": self.steps["jitter"],
+                          "top": [[v, n] for v, n in sorted(self.signed.items(), key=lambda x: (-x[1], x[0]))[:8]],
+                          "min": min(self.signed, default=None), "max": max(self.signed, default=None)},
+                "d23": self._d23(),
+                "start": {"first_ms": round((sk[0][1] - first_med) / 720, 1) if sk else None,
+                          "anchor_ms": tc["anchor_ms"], "windows": tc["windows"]},
                 "kbps": kbps,
                 "first": {"desc43_s": r3(f["desc43_s"]), "aac_s": r3(f["aac_s"]), "idr_s": r3(f["idr_s"])},
                 "desc43_before_idr": int(f["desc43_s"] is not None and f["idr_s"] is not None
@@ -346,6 +414,26 @@ class AudioDiag:
                            "bitrate": 1000 * min(64, max(32, math.ceil(kbps_raw / 8) * 8))}}
 
 
+def drift(segs: list):
+    """D25, review r1: the residual's slope in samples a second, least squares pooled over the segments (one intercept
+    each), and the hours until the last segment's fitted line reaches +-512 (at most 999; 999 when flat)."""
+    sxy = sxx = 0.0
+    for s in segs:
+        if len(s) < 2:
+            continue
+        mx, my = statistics.fmean(t for t, _ in s), statistics.fmean(r for _, r in s)
+        sxy += sum((t - mx) * (r - my) for t, r in s)
+        sxx += sum((t - mx) ** 2 for t, _ in s)
+    slope = sxy / sxx if sxx else 0.0
+    last = segs[-1] if segs else []
+    if not last or slope == 0:
+        return round(slope, 3), 999.0
+    mx, my = statistics.fmean(t for t, _ in last), statistics.fmean(r for _, r in last)
+    end = my + slope * (last[-1][0] - mx)
+    h = max(0.0, (512 - end) / slope if slope > 0 else (end + 512) / -slope) / 3600
+    return round(slope, 3), round(min(h, 999.0), 3)
+
+
 def ts_stats(tss: list):
     steps = [(b - a) & 0xFFFFFFFF for a, b in zip(tss, tss[1:])]
     if not steps:
```

- [ ] **Step 4: Run them; they pass.**

<!-- dry:T5:green -->
```bash
ut test_probe
```

Expected: `Ran 43 tests`, `OK` (about 5.5 min: the fake-camera runs).

- [ ] **Step 5: Mutants.**

<!-- dry:T5:mutants -->
```bash
P=tests/ezviz/probe.py
mut P1-no-rebegin $P '/            elif self.clock.pos(ts) is None:/{n;s/                self.clock.begin(ts)/                pass/}' -- q test_probe.AudioDiagTest
mut P2-unpooled $P 's/        slope, h = drift(self.seg)/        slope, h = drift([rows])/' -- q test_probe.AudioDiagTest
mut P3-holes-ge1 $P 's/self.rholes += idx - last >= 2/self.rholes += idx - last >= 1/' -- q test_probe.AudioDiagTest
mut P4-no-anchor $P 's/"anchor_ms": tc\["anchor_ms"\]/"anchor_ms": 0/' -- q test_probe.AudioDiagTest
mut P5-first-sign $P 's|round((sk\[0\]\[1\] - first_med) / 720, 1)|round((first_med - sk[0][1]) / 720, 1)|' -- q test_probe.AudioDiagTest
mut P6-d23-before-picture $P 's/        if self.v is not None:                                      # d23 from the first frame after a picture/        if True:/' -- q test_probe.AudioDiagTest
mut P7-resid-lastmed $P 's/med(\[r for t, r in rows if t >= t1 - 10\])/med([r for t, r in rows if t <= t0 + 10])/' -- q test_probe.AudioDiagTest
mut P8-unsigned-steps $P 's/            self.signed\[sstep\] += 1/            self.signed[step] += 1/' -- q test_probe.AudioDiagTest
mut P9-no-999-cap $P 's/    return round(slope, 3), round(min(h, 999.0), 3)/    return round(slope, 3), round(h, 3)/' -- q test_probe.AudioDiagTest
mut P10-one-plus-zero $P 's/"one": c.one, "rmin"/"one": c.one + c.zero, "rmin"/' -- q test_probe.AudioDiagTest.test_d23_equals_a_direct_run_of_the_helpers_clock
```

Expected: ten `killed`. P8 and P9 are the review's EP3 and EP2 (M7); P10 is caught by the direct-clock test alone.

- [ ] **Step 6: Commit.**

<!-- dry:T5:green -->
```bash
git add -A && git commit -qm "test(ezviz): W-25 rev 9 probe steps, d23 with the rounding alternative, start (D25, D26, r1)" && git log --oneline -1
```

---

### Task 6: `k2_check.py` reads `aud` (D27, D28, S4, r2)

**Files:**
- Modify: `tests/ezviz/k2_check.py`, `tests/ezviz/test_k2_check.py`

**Interfaces:**
- `aud_of(recs) -> dict | None`: the last end record's `aud`, only if it is D28's six integers.
- `judge` adds:
  - `unread` with the switch on and no valid `aud` (r2: not a pass; the go's one-retry login re-runs it, or S4 fails);
  - `anchor_ms` over `ANCHOR_MAX_MS = 40`;
  - `aud` with the switch off.
- `fmt` adds ` aud=anchor_ms:…,skew_ms:…,rebases:…,one:…,zero:…,windows:…` or ` aud=-` before the verdict.
- `session()`'s dict gains `"aud": aud_of(new())`: this session's records only. Review I1: the class `Session` runs the
  real `session()` against a real ledger file with `subprocess.Popen`, `os.killpg`, `medias`, `reference`,
  `frames_in_10s`, `time.sleep` and `time.monotonic` faked (no process started; `restart_gate.free_port()` still binds
  and closes two ephemeral localhost ports; under 0.1 s): this session's end
  record's `aud` is read and judged, and a session without its own end record is `unread`, not the older session's.

- [ ] **Step 1: Write the failing tests.**

<!-- dry:T6:diff -->
```diff
diff --git a/tests/ezviz/test_k2_check.py b/tests/ezviz/test_k2_check.py
index f74d5bd..35413dd 100644
--- a/tests/ezviz/test_k2_check.py
+++ b/tests/ezviz/test_k2_check.py
@@ -1,5 +1,7 @@
 """W-25 K2 check, the pure parts (plan Task 12b, spec §7.1). No go2rtc, no camera."""
 import _path  # noqa: F401
+import itertools
+import json
 import os
 import subprocess
 import sys
@@ -28,8 +30,11 @@ MEDIAS_ON = ["audio, recvonly, MPEG4-GENERIC/16000", "video, recvonly, H265"]
 REF = (1920, 1080, 25.0)
 
 
-def sess(log=ON_LOG, medias=MEDIAS_ON, published="on", frames10=250):
-    return {**k.input_streams(log), "medias": medias, "published": published, "frames10": frames10}
+AUD = {"skew_ms": -8, "anchor_ms": 3, "rebases": 0, "one": 0, "zero": 0, "windows": 1}
+
+
+def sess(log=ON_LOG, medias=MEDIAS_ON, published="on", frames10=250, aud=AUD):
+    return {**k.input_streams(log), "medias": medias, "published": published, "frames10": frames10, "aud": aud}
 
 
 class InputStreams(unittest.TestCase):
@@ -54,13 +59,33 @@ class InputStreams(unittest.TestCase):
 
 
 class Judge(unittest.TestCase):
+    def test_aud(self):                                      # W-25 rev 9: spec D27, D28, S4; review r2
+        self.assertEqual(k.judge(sess(aud={**AUD, "anchor_ms": 40}), "on", REF, ("on",)), [])
+        self.assertEqual(k.judge(sess(aud={**AUD, "anchor_ms": 41}), "on", REF, ("on",)), ["anchor_ms"])
+        self.assertEqual(k.judge(sess(aud=None), "on", REF, ("on",)), ["unread"])   # r2: no aud is not a pass
+        self.assertEqual(k.judge(sess(OFF_LOG, ["video, recvonly, H265"], "off"), "off", REF, ("off",)), ["aud"])
+
+    def test_aud_of(self):
+        end = {"t": 1.0, "ev": "stop", "dur": 9.0, "aud": AUD}
+        self.assertEqual(k.aud_of([{"t": 0.5, "ev": "published"}, end]), AUD)
+        self.assertIsNone(k.aud_of([{"t": 0.5, "ev": "published"}]))               # no end record (F3: rc -14)
+        self.assertIsNone(k.aud_of([{**end, "aud": {**AUD, "zero": "0"}}]))      # not integers: unread
+        self.assertIsNone(k.aud_of([{**end, "aud": {"anchor_ms": 3}}]))          # not the six keys
+        self.assertEqual(k.aud_of([end, {**end, "aud": {**AUD, "anchor_ms": 99}}, {"t": 2.0, "ev": "logout"}])["anchor_ms"],
+                         99)                                                  # the last end record's; a logout is none
+
+    def test_fmt_gives_the_aud_numbers(self):
+        line = k.fmt("cam1", 1, 5, "on", sess(), REF, [])
+        self.assertIn(" aud=anchor_ms:3,skew_ms:-8,rebases:0,one:0,zero:0,windows:1 ok", line)
+        self.assertIn(" aud=- ok", k.fmt("cam1", 1, 5, "off", sess(OFF_LOG, aud=None), REF, []))
+
     def test_a_good_session_on_and_off(self):
         self.assertEqual(k.judge(sess(), "on", REF, ("on",)), [])
-        self.assertEqual(k.judge(sess(OFF_LOG, ["video, recvonly, H265"], "off"), "off", REF, ("off",)), [])
+        self.assertEqual(k.judge(sess(OFF_LOG, ["video, recvonly, H265"], "off", aud=None), "off", REF, ("off",)), [])
 
     def test_each_failure_is_named(self):
         self.assertEqual(k.judge(sess(OFF_LOG), "on", REF, ("on",)), ["audio"])             # the probe missed it
-        self.assertEqual(k.judge(sess(), "off", REF, ("off",)), ["audio", "medias", "published"])
+        self.assertEqual(k.judge(sess(aud=None), "off", REF, ("off",)), ["audio", "medias", "published"])
         self.assertEqual(k.judge(sess(), "on", (1280, 720, 25.0), ("on",)), ["video"])
         self.assertEqual(k.judge(sess(), "on", (1920, 1080, 15.0), ("on",)), ["video"])
         self.assertEqual(k.judge(sess(ON_LOG + "Could not find codec parameters\n"), "on", REF, ("on",)), ["nocodec"])
@@ -77,6 +102,57 @@ class Frames(unittest.TestCase):
         self.assertEqual(k.frames_in_10s(""), 0)
 
 
+
+class FakeProc:                                  # Popen's stand-in: running until communicate()/wait(), then exited
+    pid = 0
+
+    def __init__(self, *a, **kw):
+        self.done = False
+
+    def poll(self):
+        return 0 if self.done else None
+
+    def communicate(self, timeout=None):
+        self.done = True
+        return b"", None
+
+    def wait(self, timeout=None):
+        self.done = True
+        return 0
+
+
+class Session(unittest.TestCase):
+    """Review I1 (plan rev 9 r2): session()'s own `aud` read, with the ledger a real file and no process started."""
+
+    def run_session(self, lines):
+        from unittest import mock
+        with tempfile.TemporaryDirectory() as d:
+            work, lp = Path(d), Path(d) / "ledger"
+            (work / "g.yaml").write_text("api: API_PORT rtsp: RTSP_PORT\n")
+            (work / "ff.1.log").write_text(ON_LOG)
+            now = k.time.time()
+            lp.write_text("".join(json.dumps({**r, "t": now + dt}) + "\n" for dt, r in lines))
+            with mock.patch.object(k.subprocess, "Popen", FakeProc), mock.patch.object(k.os, "killpg"), \
+                    mock.patch.object(k, "medias", return_value=MEDIAS_ON), \
+                    mock.patch.object(k, "reference", return_value=REF), \
+                    mock.patch.object(k, "frames_in_10s", return_value=250), \
+                    mock.patch.object(k.time, "sleep"), \
+                    mock.patch.object(k.time, "monotonic", side_effect=itertools.count(0, 10)):   # each wait: 10 s
+                return k.session({"g": "g", "ff": "ff", "fp": "fp"}, work, "cam1", lp, {})
+
+    def test_the_sessions_end_record_aud_is_read_and_judged(self):
+        old = dict(AUD, anchor_ms=99)
+        s, ref, evs = self.run_session([(-30, {"ev": "stop", "aud": old}),            # an older session's end
+                                        (1, {"ev": "published", "audio": "on"}), (2, {"ev": "stop", "aud": AUD})])
+        self.assertEqual(s["aud"], AUD)
+        self.assertEqual(evs, ["published", "stop"])
+        self.assertEqual(k.judge(s, "on", ref, ("on",)), [])
+
+    def test_a_session_without_its_own_end_record_is_unread_not_the_older_sessions(self):
+        s, ref, _ = self.run_session([(-30, {"ev": "stop", "aud": AUD}), (1, {"ev": "published", "audio": "on"})])
+        self.assertIsNone(s["aud"])
+        self.assertEqual(k.judge(s, "on", ref, ("on",)), ["unread"])
+
 CHILD = """
 import os, signal, sys
 import k2_check as k
```

- [ ] **Step 2: Run them; they fail.**

<!-- dry:T6:red -->
```bash
ut test_k2_check
```

Expected: `Ran 15 tests`, `FAILED (failures=2, errors=3)` (the dry run's count on cf07e3a).

- [ ] **Step 3: The code.**

<!-- dry:T6:diff -->
```diff
diff --git a/tests/ezviz/k2_check.py b/tests/ezviz/k2_check.py
index f7717e6..90cba2e 100644
--- a/tests/ezviz/k2_check.py
+++ b/tests/ezviz/k2_check.py
@@ -18,8 +18,12 @@ producer; once the session's
 the reference size and fps) are read; the consumer ends, go2rtc stops the helper (`stop`), go2rtc stops.
 One line per session, then a verdict line; no host, serial, login, path or payload byte (D11):
   k2-check <name> s<k>/<n> switch=<on|off> video=<WxH@fps|-> audio=<rate/layout|-> ref=<WxH@fps|-> nocodec=<0|1>
-    medias=<m|m> published=<on|silent|off|-> frames10=<N> ok|FAIL <reasons>
+    medias=<m|m> published=<on|silent|off|-> frames10=<N> aud=<anchor_ms:N,skew_ms:N,rebases:N,one:N,zero:N,windows:N|->
+    ok|FAIL <reasons>
   k2-check <name>: PASS|FAIL switch=<on|off> sessions=<n> ok=<k>
+W-25 rev 9 (spec D27, D28, S4): aud is the session's end record's `aud`. With the switch on, a missing or malformed aud
+is `unread` (review r2: not a pass; the go's one-retry login re-runs it, or S4 fails) and anchor_ms over 40 fails;
+with the switch off, an aud fails.
 Exit 0 PASS, 1 FAIL, 2 usage, wrong checkout or a low ceiling, 3 latched (no login tried), 77 auth_fail or a tool
 missing.
 """
@@ -88,6 +92,19 @@ def frames_in_10s(framecrc: str) -> int:
     return sum(1 for p in pts if pts[0] <= p < pts[0] + 10.0) if pts else 0
 
 
+AUD_KEYS = ("anchor_ms", "skew_ms", "rebases", "one", "zero", "windows")
+ANCHOR_MAX_MS = 40                 # W-25 D27's bound (presumes AUDIO_CLOCK "arrival"; review r4)
+
+
+def aud_of(recs: list):
+    """The aud of the session's last end record, or None (no end record, no aud, or not D28's six integers)."""
+    end = [r for r in recs if r["ev"] in C.END_EVENTS]
+    a = end[-1].get("aud") if end else None
+    if isinstance(a, dict) and sorted(a) == sorted(AUD_KEYS) and all(type(a[x]) is int for x in AUD_KEYS):
+        return a
+    return None
+
+
 def judge(s: dict, switch: str, ref, published_ok: tuple) -> list:
     """Spec 7.1's pass list for one session: the reasons it fails, in a fixed order (empty: ok)."""
     why = []
@@ -106,6 +123,12 @@ def judge(s: dict, switch: str, ref, published_ok: tuple) -> list:
         why.append("published")
     if ref is not None and s["frames10"] < 0.9 * ref[2] * 10:
         why.append("frames10")
+    if switch == "on" and s["aud"] is None:
+        why.append("unread")
+    elif switch == "on" and s["aud"]["anchor_ms"] > ANCHOR_MAX_MS:
+        why.append("anchor_ms")
+    elif switch == "off" and s["aud"] is not None:
+        why.append("aud")
     return why
 
 
@@ -188,7 +211,7 @@ def session(t: dict, work: Path, name: str, lp: Path, env: dict) -> tuple:
     for p in logs:
         p.unlink()
     s = {**input_streams(log), "medias": md, "published": (pub or {}).get("audio", "-"),
-         "frames10": frames_in_10s(out)}
+         "frames10": frames_in_10s(out), "aud": aud_of(new())}
     return s, ref, evs
 
 
@@ -196,9 +219,10 @@ def fmt(name, k, n, switch, s, ref, why) -> str:
     v = "%dx%d@%g" % s["video"] if s["video"] else "-"
     au = "%d/%s" % s["audio"] if s["audio"] else "-"
     r = "%dx%d@%g" % ref if ref else "-"
-    return ("k2-check %s s%d/%d switch=%s video=%s audio=%s ref=%s nocodec=%d medias=%s published=%s frames10=%d %s"
+    ad = ",".join("%s:%d" % (x, s["aud"][x]) for x in AUD_KEYS) if s["aud"] else "-"
+    return ("k2-check %s s%d/%d switch=%s video=%s audio=%s ref=%s nocodec=%d medias=%s published=%s frames10=%d aud=%s %s"
             % (name, k, n, switch, v, au, r, s["nocodec"], "|".join(s["medias"]) or "-", s["published"],
-               s["frames10"], "ok" if not why else "FAIL " + ",".join(why)))
+               s["frames10"], ad, "ok" if not why else "FAIL " + ",".join(why)))
 
 
 def main(argv=None) -> int:
```

- [ ] **Step 4: Run them; they pass.**

<!-- dry:T6:green -->
```bash
ut test_k2_check
```

Expected: `Ran 15 tests`, `OK`.

- [ ] **Step 5: Mutants.**

<!-- dry:T6:mutants -->
```bash
K=tests/ezviz/k2_check.py
mut K1-missing-passes $K 's/        why.append("unread")/        pass/' -- q test_k2_check
mut K2-bound-ge $K 's/s\["aud"\]\["anchor_ms"\] > ANCHOR_MAX_MS/s["aud"]["anchor_ms"] >= ANCHOR_MAX_MS/' -- q test_k2_check
mut K3-no-int-check $K 's/ and all(type(a\[x\]) is int for x in AUD_KEYS)//' -- q test_k2_check
mut K4-first-end $K 's/    a = end\[-1\].get("aud") if end else None/    a = end[0].get("aud") if end else None/' -- q test_k2_check
mut K5-session-no-aud $K 's/         "frames10": frames_in_10s(out), "aud": aud_of(new())}/         "frames10": frames_in_10s(out)}/' -- q test_k2_check.Session
mut K6-session-aud-empty $K 's/"aud": aud_of(new())}/"aud": aud_of([])}/' -- q test_k2_check.Session
mut K7-session-whole-ledger $K 's/"aud": aud_of(new())}/"aud": aud_of(records(lp))}/' -- q test_k2_check.Session
```

Expected: seven `killed`. K5-K7 are review I1's: the key dropped, `[]` passed, the whole ledger read.

- [ ] **Step 6: Commit.**

<!-- dry:T6:green -->
```bash
git add -A && git commit -qm "test(ezviz): W-25 rev 9 K2 reads aud; a missing aud is unread (D28, r2)" && git log --oneline -1
```

---

### Task 7: The fake camera's cam2 shape, hold and late first frame (S2)

**Files:**
- Modify: `tests/ezviz/fakecam.py`, `tests/ezviz/test_fakecam.py`

**Interfaces:** in `Server(...)`, the CLI and `main`:
- `audio_steps` / `--audio-steps {1024,tick10}`. `tick10` is `160·⌊64j/10⌋` samples from the epoch: findings
  GB2 a's stand-in, UNVERIFIED until the repeat's `steps.top`. (Plan revision 1's `90k` is dropped: no spec item,
  test or S2 run used it, review M8.)
- `audio_first_late` / `--audio-first-late S`: the audio due before `t0 + S` is held until then and sent in order.
- `holds` / `--hold AT:LEN` (repeatable): nothing, pictures or audio, goes out from `AT` for `LEN` s, then everything
  due, in order.

- [ ] **Step 1: Write the failing tests.** The fake camera's own start comes about 0.1 s after the client's open on
  the laptop, and later under load, so neither timing test bounds a time from the open from above: the hold test
  measures from the stream's first packet (plan revision 3, re-check N1), and the first-late test's "pictures are not
  held" check is the first picture's lead over the first audio packet (plan revision 3; the audio's own floor,
  `aud[0][0] >= 0.24`, is one-sided, so a late start only helps it).

<!-- dry:T7:diff -->
```diff
diff --git a/tests/ezviz/test_fakecam.py b/tests/ezviz/test_fakecam.py
index 0e025fe..2f58eae 100644
--- a/tests/ezviz/test_fakecam.py
+++ b/tests/ezviz/test_fakecam.py
@@ -198,6 +198,56 @@ class FakeCamAudio(unittest.TestCase):
         self.assertIn((16000, 1), rates)
         self.assertEqual(rates[-1], (8000, 1))
 
+    def timed(self, seconds, **kw):                                         # W-25 rev 9: (arrival, packet)
+        s = self.server(real_shape=True, audio=self.tone_file(), **kw)
+        out, end = [], time.monotonic() + seconds
+        with open_stream(s.port) as st:
+            t0 = time.monotonic()
+            for pkt in st.iter_packets(max_packets=100000):
+                out.append((time.monotonic() - t0, lib.parse_rtp_packet(pkt.body[4:], idmx=True)))
+                if time.monotonic() >= end:
+                    break
+        return out
+
+    def test_audio_steps_tick10_is_cam2s_stand_in(self):                   # spec S2 (rev 9), findings GB2 a
+        _, pkts = self.bodies(3, audio_steps="tick10")
+        ts = [p.timestamp for p in pkts if p.payload_type == 104]
+        steps = [(b - a) & 0xFFFFFFFF for a, b in zip(ts, ts[1:])]
+        self.assertEqual(set(steps), {960, 1120})
+        self.assertEqual(ts[0], fakecam.AUDIO_TS_BASE)
+        self.assertEqual(ts[5] - ts[0], 5 * 1024)                          # the 10-ms tick holds the frame count
+
+    def test_audio_first_late_holds_the_first_frames_then_sends_them_in_order(self):   # spec S2: 255 ms, 142 ms
+        got = self.timed(2, audio_first_late=0.255)
+        aud = [(t, p.timestamp) for t, p in got if p.payload_type == 104]
+        self.assertGreaterEqual(aud[0][0], 0.24)
+        self.assertEqual([ts for _, ts in aud], sorted(ts for _, ts in aud))
+        burst = [t for t, ts in aud if (ts - fakecam.AUDIO_TS_BASE) // 1024 < 4]   # due at 0, 64, 128, 192 ms
+        self.assertEqual(len(burst), 4)
+        self.assertLess(burst[-1] - burst[0], 0.03)                        # held, then sent together
+        pic0 = [t for t, p in got if p.payload_type == 96][0]             # pictures are not held: the first comes
+        self.assertGreater(aud[0][0] - pic0, 0.15)                         # well before the audio (hold 0.255 s)
+
+    def test_hold_stops_everything_then_sends_it_in_order(self):            # spec S2: cam2 with the 0.5-s hold
+        got = self.timed(3, holds=[(1.0, 0.5)])
+        gaps = [(b[0] - a[0], a[0]) for a, b in zip(got, got[1:])]
+        g, at = max(gaps)
+        self.assertGreater(g, 0.4)
+        self.assertAlmostEqual(at - got[0][0], 1.0, delta=0.1)              # from the first packet: the camera's start
+        aud = [p.timestamp for _, p in got if p.payload_type == 104]
+        self.assertEqual(aud, sorted(aud))
+
+    def test_rev9_options_reach_the_server(self):                          # the CLI, as serve-ezviz-audio's S2 uses it
+        from unittest import mock
+        got = {}
+        with mock.patch.object(fakecam, "Server", side_effect=lambda *a, **kw: got.update(kw) or (_ for _ in ()).throw(
+                SystemExit(9))):
+            with self.assertRaises(SystemExit):
+                fakecam.main(["--code", "x", "--es", "f", "--real-shape", "--audio", "a", "--audio-steps", "tick10",
+                              "--audio-first-late", "0.142", "--hold", "10.045:0.5", "--hold", "30:1"])
+        self.assertEqual((got["audio_steps"], got["audio_first_late"], got["holds"]),
+                         ("tick10", 0.142, [(10.045, 0.5), (30.0, 1.0)]))
+
     def test_audio_shared_uses_the_video_epoch(self):
         _, pkts = self.bodies(3, audio_shared=True)
         v = [p for p in pkts if p.payload_type == 96][0].timestamp
```

- [ ] **Step 2: Run them; they fail.**

<!-- dry:T7:red -->
```bash
ut test_fakecam.FakeCamAudio
```

Expected: `FAILED (errors=4)` (`unexpected keyword argument`).

- [ ] **Step 3: The code.**

<!-- dry:T7:diff -->
```diff
diff --git a/tests/ezviz/fakecam.py b/tests/ezviz/fakecam.py
index ac34e20..926b0ba 100644
--- a/tests/ezviz/fakecam.py
+++ b/tests/ezviz/fakecam.py
@@ -190,7 +190,8 @@ class Server:
                  stall_after_s=None, no_media: bool = False, ledger_at_accept=None, fps: float = 25.0,
                  desc_stream_type=None, real_shape: bool = False, no_video_after_s=None, audio=None,
                  audio_shared: bool = False, audio_gaps=(), no_desc43: bool = False, desc43_change_at=None,
-                 bad_aac_every: int = 0, desc43_sessions=(), logout_mode: str = "ack", slow_steps_s: float = 0.0):
+                 bad_aac_every: int = 0, desc43_sessions=(), logout_mode: str = "ack", slow_steps_s: float = 0.0,
+                 audio_steps: str = "1024", audio_first_late: float = 0.0, holds=()):
         self.code = code.encode()
         self.aus = access_units(split_nals(Path(es).read_bytes()))
         if not self.aus:
@@ -213,6 +214,11 @@ class Server:
         self.desc43_sessions = list(desc43_sessions)  # W-25 Task 11: media session n sends the 0x43 iff entry n is 1
         self.logout_mode = logout_mode                # W-34 D8/D11: ack (field_8 1), nak (field_8 0), silent, close
         self.slow_steps_s = slow_steps_s              # W-34 D14: a pause before each bare control reply
+        if audio_steps not in AUDIO_STEPS:
+            raise ValueError(audio_steps)
+        self.audio_steps = audio_steps                # W-25 rev 9 (spec S2): the audio RTP step shape
+        self.audio_first_late = audio_first_late      # the audio due before t0 + this is held until then, in order
+        self.holds = [tuple(h) for h in holds]        # (at, len): every event due in [at, at + len) is sent at at + len
         self._stats = {"connects": 0, "logins_ok": 0, "logins_rejected": 0, "keepalives": 0, "media_sessions": 0,
                        "attempt_on_disk_at_accept": [], "no_video_at": None, "logouts": 0}
         if self.audio_aus:                            # only then, so the reject test's exact key list stays
@@ -452,8 +458,12 @@ class Server:
                         self._stats["no_video_at"] = time.time()
                         self._write_stats_locked()
                 t_pic = float("inf") if gone else t0 + k / self.fps
-                t_aud = t0 + j * AAC_SAMPLES / AAC_RATE
-                self._stop.wait(max(0.0, min(t_pic, t_aud) - time.monotonic()))
+                t_aud = max(t0 + j * AAC_SAMPLES / AAC_RATE, t0 + self.audio_first_late)
+                due = min(t_pic, t_aud)
+                for a, n in self.holds:                                   # a TCP hold: nothing goes out, then all
+                    if a <= due - t0 < a + n:
+                        due = t0 + a + n
+                self._stop.wait(max(0.0, due - time.monotonic()))
                 if t_pic <= t_aud:
                     out, seq = self._real_shape_picture(k, seq, audio=True, send43=send43)
                     sock.sendall(out)
@@ -464,7 +474,7 @@ class Server:
                     sent += 1
                     body = rfc3640_body(self.audio_aus[j % len(self.audio_aus)],
                                         bad=bool(self.bad_aac_every) and sent % self.bad_aac_every == 0)
-                    ts = (0 if self.audio_shared else AUDIO_TS_BASE) + j * AAC_SAMPLES
+                    ts = ((0 if self.audio_shared else AUDIO_TS_BASE) + AUDIO_STEPS[self.audio_steps](j)) % 2**32
                     sock.sendall(media_frame(j, ts, True, body, pt=104))
                     with self._lock:
                         self._stats["audio_bodies"] += 1
@@ -496,6 +506,18 @@ class Server:
         return out, seq + len(pkts)
 
 
+AUDIO_STEPS = {                                    # W-25 rev 9: frame j's offset in samples from the audio epoch
+    "1024": lambda j: j * AAC_SAMPLES,                 # cam1 (GB)
+    "tick10": lambda j: 160 * ((64 * j) // 10),        # cam2: findings GB2 a stand-in, UNVERIFIED until the repeat
+}
+
+
+def hold(v: str) -> tuple:
+    """--hold AT:LEN."""
+    a, n = (float(x) for x in v.split(":"))
+    return a, n
+
+
 def desc43_sessions(v: str) -> list:
     """--desc43-sessions 1,0,1,1: one 0 or 1 per media session."""
     out = [int(x) for x in v.split(",")]
@@ -533,6 +555,12 @@ def parse_args(argv=None):
     ap.add_argument("--bad-aac-every", type=int, default=0, help="every Nth PT-104 body has AU-headers-length 32")
     ap.add_argument("--desc43-sessions", type=desc43_sessions, default=[], metavar="1,0,1",
                     help="with --audio: per media session, send the 0x43 (1) or not (0); past the list, its last value")
+    ap.add_argument("--audio-steps", choices=sorted(AUDIO_STEPS), default="1024",
+                    help="W-25 rev 9: the audio RTP step shape (tick10: cam2's 10-ms stamping tick)")
+    ap.add_argument("--audio-first-late", type=float, default=0.0, metavar="S",
+                    help="hold the audio due before S s after the media start, then send it in order")
+    ap.add_argument("--hold", type=hold, action="append", default=[], metavar="AT:LEN",
+                    help="send nothing (pictures or audio) from AT s for LEN s, then everything due, in order (repeatable)")
     ap.add_argument("--click-at", type=float,
                     help="informational: the test generated clip and tone with a click at S s (fixtures.make_av_click)")
     lo = ap.add_mutually_exclusive_group()           # W-34 D8/D11: the reply to a logout frame
@@ -559,7 +587,8 @@ def main(argv=None) -> int:
                  ledger_at_accept=a.ledger_at_accept, desc_stream_type=a.desc_stream_type, real_shape=a.real_shape,
                  no_video_after_s=a.no_video_after_s, audio=a.audio, audio_shared=a.audio_shared, audio_gaps=gaps,
                  no_desc43=a.no_desc43, desc43_change_at=a.desc43_change_at, bad_aac_every=a.bad_aac_every,
-                 desc43_sessions=a.desc43_sessions, logout_mode=a.logout_mode, slow_steps_s=a.slow_steps_s)
+                 desc43_sessions=a.desc43_sessions, logout_mode=a.logout_mode, slow_steps_s=a.slow_steps_s,
+                 audio_steps=a.audio_steps, audio_first_late=a.audio_first_late, holds=a.hold)
     if a.port_file:
         tmp = Path(a.port_file + ".tmp")
         tmp.write_text(f"{srv.port}\n")
```

- [ ] **Step 4: Run them; they pass.**

<!-- dry:T7:green -->
```bash
ut test_fakecam
```

Expected: `Ran 25 tests`, `OK`.

- [ ] **Step 5: Mutants.** (Holding only the audio is an equivalent mutant here: the sender is one sequential loop, so
  any hold blocks both streams. The hold's mutant is "no hold".)

<!-- dry:T7:mutants -->
```bash
F=tests/ezviz/fakecam.py; T=test_fakecam.FakeCamAudio
mut F1-no-first-late $F 's/t_aud = max(t0 + j \* AAC_SAMPLES \/ AAC_RATE, t0 + self.audio_first_late)/t_aud = t0 + j * AAC_SAMPLES \/ AAC_RATE/' -- q $T.test_audio_first_late_holds_the_first_frames_then_sends_them_in_order
mut F2-no-hold $F 's/                    if a <= due - t0 < a + n:/                    if False:/' -- q $T.test_hold_stops_everything_then_sends_it_in_order
mut F3-tick-1024 $F 's|    "tick10": lambda j: 160 \* ((64 \* j) // 10),|    "tick10": lambda j: j * AAC_SAMPLES,|' -- q $T.test_audio_steps_tick10_is_cam2s_stand_in
mut F4-cli-drop $F 's/audio_first_late=a.audio_first_late, holds=a.hold)/audio_first_late=a.audio_first_late)/' -- q $T.test_rev9_options_reach_the_server
mut F5-first-late-all-events $F 's/                due = min(t_pic, t_aud)$/                due = max(min(t_pic, t_aud), t0 + self.audio_first_late)/' -- q $T.test_audio_first_late_holds_the_first_frames_then_sends_them_in_order
mut F6-hold-late $F 's/                    if a <= due - t0 < a + n:/                    if a + 0.3 <= due - t0 < a + n + 0.3:/; s/                        due = t0 + a + n$/                        due = t0 + a + n + 0.3/' -- q $T.test_hold_stops_everything_then_sends_it_in_order
```

Expected: six `killed`. F6 keeps the 0.5-s gap but starts it 0.3 s late, so only the hold's timing check
(`at - got[0][0]`) catches it (`1.28 != 1.0 within 0.1 delta`).

- [ ] **Step 6: Commit.**

<!-- dry:T7:green -->
```bash
git add -A && git commit -qm "test(ezviz): W-25 rev 9 fake camera tick10, hold, late first audio (S2)" && git log --oneline -1
```

---

### Task 8: The S2 matrix and the S2m port (S2, D27, r3)

**Files:**
- Modify: `tests/ezviz/serve-ezviz-audio.test.sh`

**Interfaces:**
- `scen_S2 ID MUT [FAKE OPTIONS]`.
- `W25_S2_T` (default 24) is the fresh consumer's read: clicks at 4, 12 and 20 s, and every white frame's nearest
  click must be within 100 ms.
- A new check: the helper's end line gives `anchor_ms` ≤ 40.
- The matrix is two waves of three, after the first wave:
  - `S2c1l255` and `S2c1l142` (cam1's shape, the first frame 255 and 142 ms late);
  - `S2t` (tick10, on time);
  - `S2tl255` and `S2tl142` (tick10, late);
  - `S2th` (tick10 with `--hold 10.045:0.5`).
- S2m seds D26's one PTS line, `pts = self._base + pos`, to `+ 11520`. The package check proves the sed matched:
  an empty diff fails it (r3).
- `EXPECTED` goes from 55 to 74: S2 +1, the matrix 18.
- S2m's verdict label says what the sed now does: every real frame's PTS + 11520 (review M9).

- [ ] **Step 1: The red.** Today's S2m seds a line that Task 1 deleted (`self._real, self._in_gap = True, False`), so
  its package check fails. That is the r3 failure this task fixes, and the guard that would catch a silent one:

<!-- dry:T8:red -->
```bash
"${LOCK[@]}" env W25_ONLY="scen_S2 S2m anchor" timeout 900 bash tests/ezviz/serve-ezviz-audio.test.sh 2>&1 | grep -E '^(ok|FAIL)' | cut -c1-200
```

Expected: `FAIL - S2m: private helper package = the real one with only the anchor lines changed [] [want >         if anchored: self._clock.shift(11520); pts += 11520   # S2m| 0 got  0]`
(the empty `[]`: the old sed changed nothing), then S2m's verdict check FAILs too (+24 ms: nothing was mutated); exit
non-zero.

- [ ] **Step 2: The change.**

<!-- dry:T8:diff -->
```diff
diff --git a/tests/ezviz/serve-ezviz-audio.test.sh b/tests/ezviz/serve-ezviz-audio.test.sh
index 93fe8c9..f2e670b 100644
--- a/tests/ezviz/serve-ezviz-audio.test.sh
+++ b/tests/ezviz/serve-ezviz-audio.test.sh
@@ -18,7 +18,8 @@
 # whose constants.py differs in exactly two lines (SPACING_S 1, LADDER_S (1, 1, 1)) and whose state holds a ceiling-60
 # limits.json (W-33), so N >= 3 helper restarts fit the login budget; the test asserts that diff.
 # Mutants (plan Task 11 Step 3), each on a PRIVATE copy made with sed, each asserting the real check's verdict is FAIL:
-#   S1m -max_interleave_delta 0.5s (output.py); S2m the audio anchor + 11520 after the never-backwards floor (2 audio frames, audio.py); S3bm on_video returns []
+#   S1m -max_interleave_delta 0.5s (output.py); S2m every real frame's PTS + 11520 (2 audio frames: the D26 anchor's
+#   `pts = self._base + pos`, audio.py; W-25 rev 9, review r3: the package check proves the sed matched); S3bm on_video returns []
 #   (no silence, audio.py); S3dm1 the wall-clock option cut from restart_gate.INPUTS["generic"]; S3dm2 the fake with
 #   --desc43-sessions 1,1,1,1,1 (no silent session); S3dm3 --starts-ledger an empty file (exit 2, INVALID);
 #   S3bm2 a private copy with MUXDELAY = [] (K1's window still catches it); S3dm4 every helper RESTART 12 s slower
@@ -225,6 +226,25 @@ elif cmd == "rate":         # rate LOG WINDOW: "video audio errors_after errors_
             else:
                 after += 1
     print("%d %d %d %d %s %d" % (v, a, after, before, "%.3f" % first if first is not None else "99", key))
+elif cmd == "offsets":      # offsets V.txt A.txt: W-25 rev 9 (S2): every white frame's nearest click, "n maxabs_ms list"
+    def events(path, key, thr):
+        t, out = None, []
+        for ln in open(path, errors="replace"):
+            m = re.search(r"pts_time:([\d.]+)", ln)
+            if m:
+                t = float(m.group(1))
+            elif ln.startswith(key + "="):
+                try:
+                    v = float(ln.split("=", 1)[1])
+                except ValueError:
+                    continue
+                if v > thr and t is not None and (not out or t - out[-1] > 0.5):   # one event per 0.5 s
+                    out.append(t)
+        return out
+    w = events(args[0], "lavfi.signalstats.YAVG", 200)
+    c = events(args[1], "lavfi.astats.Overall.Peak_level", -6)
+    d = [round((min(c, key=lambda y: abs(y - x)) - x) * 1000) for x in w] if c else []
+    print("%d %s %s" % (len(d), max((abs(x) for x in d), default="none"), ",".join("%+d" % x for x in d) or "-"))
 elif cmd == "offset":       # offset V.txt A.txt: the first white frame, the first click, their distance in ms
     tv = first(args[0], "lavfi.signalstats.YAVG", 200)
     ta = first(args[1], "lavfi.astats.Overall.Peak_level", -6)
@@ -368,11 +388,11 @@ mkenv() {
             want='> SPACING_S = 1|> LADDER_S = (1, 1, 1)|> ANALYZE = []|' ;;
     interleave) sed -i 's/"-max_interleave_delta", "500000"/"-max_interleave_delta", "0.5s"/' "$P/output.py"
             want=$(grep -- '"-max_interleave_delta", "500000"' spike/ezviz/ezviz_source/output.py | sed 's/"500000"/"0.5s"/; s/^/> /; s/$/|/') ;;
-    # anchor (S2m): the audio anchor + 11520 ticks (2 audio frames) AFTER the never-backwards floor, so the whole session's
-    # audio moves by exactly 2 frames. An addition to the anchor itself (`base = ... + 11520`) was absorbed in part: with
-    # one silent frame written first, the unmutated anchor is snapped up to that frame's PTS + 1 frame (findings R9).
-    anchor) sed -i 's/^\(        self\._real, self\._in_gap = True, False\)$/        if anchored: self._clock.shift(11520); pts += 11520   # S2m\n\1/' "$P/audio.py"
-            want="> $(printf '%s' '        if anchored: self._clock.shift(11520); pts += 11520   # S2m')|" ;;
+    # anchor (S2m, W-25 rev 9 r3): every real frame's PTS + 11520 ticks (2 audio frames) at D26's one PTS line, so the
+    # whole session's audio moves by exactly 2 frames (rev 9 drops, never snaps: nothing absorbs it). If the sed stops
+    # matching, the diff is empty and the package check below fails: the mutant cannot silently stop mutating.
+    anchor) sed -i 's/^        pts = self\._base + pos$/        pts = self._base + pos + 11520   # S2m/' "$P/audio.py"
+            want="> $(printf '%s' '        pts = self._base + pos + 11520   # S2m')|" ;;
     nosilence) sed -i 's/^        if not self._started:$/        if True:                               # S3bm: on_video returns []/' "$P/audio.py"
             want="> $(grep -- '^        if not self._started:$' spike/ezviz/ezviz_source/audio.py | sed 's/if not self._started:/if True:                               # S3bm: on_video returns []/')|" ;;
   esac
@@ -473,13 +493,18 @@ scen_S1() {
 # stream, 3 s after `published`: past the helper ffmpeg's start-up burst (it writes its ~5 s mpegts probe backlog at
 # once, which wall-clock stamping squeezes into a fraction of a second); it records the first white frame and click
 # after its join (stream time 12 s) in its first segment.
+# W-25 rev 9 (spec S2, D26, D27): scen_S2 ID MUT [FAKE OPTIONS] runs the fake with the options given (the matrix:
+# --audio-steps tick10, --audio-first-late, --hold); the fresh consumer reads W25_S2_T s (default 24: clicks at 4, 12
+# and 20 s) and every white frame's nearest click must be within 100 ms, as many as the read holds; the helper's end
+# line must give anchor_ms <= 40 (D27's bound; AUDIO_CLOCK "arrival", review r4).
 scen_S2() {
-  local id=$1 mut=$2 E=$T/$1 fpg pg fc seg tv ta d ftv fta fd pred info segs
-  mkenv "$id" "$mut"; start_fake "$E" --es "$AVC" --real-shape --audio "$AVT" --click-at 4 "${SHARED[@]}"
+  local id=$1 mut=$2 E=$T/$1 fpg pg fc seg tv ta d ftv fta fd pred info segs n mx ds want an end
+  shift 2
+  mkenv "$id" "$mut"; start_fake "$E" --es "$AVC" --real-shape --audio "$AVT" --click-at 4 "${SHARED[@]}" "$@"
   # shellcheck disable=SC2059
   g2rcfg "$E" "$(printf "$ON_LINE" "$E/snap")"; start_g2r "$E"
   pg=$(spawn "$E/pg.c2" /dev/null "$E/s2.err" timeout 120 "$FF" -hide_banner -nostdin -v error -rtsp_transport tcp \
-    -i "$(url "$E")" -t 12 -vf "${VPAT}$E/v.txt" -af "${APAT}$E/a.txt" -f null -)
+    -i "$(url "$E")" -t "${W25_S2_T:-24}" -vf "${VPAT}$E/v.txt" -af "${APAT}$E/a.txt" -f null -)
   wait_until 60 published "$E"; sleep 3
   mkdir -p "$E/segs"; mapfile -d '' fc < <(t fcmd "$FF" "$(url "$E")" "$E/segs" "$REPO/tests/ezviz")
   fpg=$(spawn "$E/pg.fr" /dev/null "$E/fr.err" timeout 180 "${fc[@]}")
@@ -490,13 +515,19 @@ scen_S2() {
   seg=$(find "$E/segs" -name '*.mp4' | sort | head -1)
   timeout 120 "$FF" -hide_banner -nostdin -v error -i "$seg" -vf "${VPAT}$E/fv.txt" -af "${APAT}$E/fa.txt" -f null - 2> "$E/fseg.err"
   read -r tv ta d < <(t offset "$E/v.txt" "$E/a.txt"); read -r ftv fta fd < <(t offset "$E/fv.txt" "$E/fa.txt")
-  pred=$([ "$(absle "$d" 100)" = 1 ] && [ "$(absle "$fd" 100)" = 1 ] && echo 1 || echo 0)
-  info="fresh consumer: white frame $tv s, click $ta s, audio-video $d ms; Frigate-shaped (generic) recorded segment 1: white $ftv s, click $fta s, $fd ms; segments: $(echo "$segs" | wc -w); stderr lines fresh/frigate/segment analysis=$(grep -c . "$E/s2.err")/$(grep -c . "$E/fr.err")/$(grep -c . "$E/fseg.err"); AUDIO_CLOCK=$CLOCK"
+  read -r n mx ds < <(t offsets "$E/v.txt" "$E/a.txt")
+  want=$(( (${W25_S2_T:-24} - 1 - 4) / 8 + 1 ))                            # white frames at 4 + 8k s inside the read
+  pred=$([ "$n" -ge "$want" ] && [ "$(absle "$mx" 100)" = 1 ] && [ "$(absle "$fd" 100)" = 1 ] && echo 1 || echo 0)
+  wait_until 30 grep -q 'ezviz-source cam1: stop audio ' "$E/g.log"
+  end=$(grep -o 'ezviz-source cam1: stop audio .*' "$E/g.log" | head -1)
+  an=$(printf '%s\n' "$end" | sed -n 's/.* anchor_ms=\([0-9]*\) .*/\1/p')
+  info="fake options: ${*:-none}; fresh consumer: white frame $tv s, click $ta s, audio-video $d ms, every pair ($n of $want wanted): $ds ms; Frigate-shaped (generic) recorded segment 1: white $ftv s, click $fta s, $fd ms; segments: $(echo "$segs" | wc -w); stderr lines fresh/frigate/segment analysis=$(grep -c . "$E/s2.err")/$(grep -c . "$E/fr.err")/$(grep -c . "$E/fseg.err"); AUDIO_CLOCK=$CLOCK"
   echo "evidence - $id: $info"
   if [ "$mut" = none ]; then
-    check "S2: lip-sync: the first white frame and the first click within 100 ms at the fresh consumer and in the Frigate-shaped recording [$info]" 1 "$pred"
+    check "$id: lip-sync: every white frame and its click within 100 ms at the fresh consumer, the first in the Frigate-shaped recording [$info]" 1 "$pred"
+    check "$id: the helper's end line gives anchor_ms <= 40 (D27) [$end]" 1 "$([ -n "$an" ] && [ "$an" -le 40 ] && echo 1 || echo 0)"
   else
-    check "S2m: S2's own verdict is FAIL with the audio anchor + 11520 after the floor (2 audio frames) [$info]" 0 "$pred"
+    check "S2m: S2's own verdict is FAIL with every real frame's PTS + 11520 (2 audio frames, D26's base + pos line) [$info]" 0 "$pred"
   fi
   teardown "$E" "$id"
 }
@@ -727,6 +758,16 @@ wait "$p1" "$p2" "$p3" "$p4" "$p5" "$p6" "$p7"
 for s in S1 S1m S2 S2m S3a S3c S3e; do cat "$T/out.$s"; done
 check "S3(a): the producer medias equal S1's [S1: $(cat "$T/S1/medias" 2>/dev/null); S3(a): $(cat "$T/S3a/medias" 2>/dev/null)]" \
   1 "$([ -s "$T/S1/medias" ] && cmp -s "$T/S1/medias" "$T/S3a/medias" && echo 1 || echo 0)"
+# W-25 rev 9 (spec S2): the matrix, in two waves of three: cam1's shape and cam2's (tick10), the first audio frame 255 ms
+# (cam1's GB value) and 142 ms (cam2's) late, and cam2's with the 0.5-s hold (findings GB2 a: at 10.045 s)
+scen_S2 S2c1l255 none --audio-first-late 0.255 > "$T/out.S2c1l255" 2>&1 & p1=$!
+scen_S2 S2c1l142 none --audio-first-late 0.142 > "$T/out.S2c1l142" 2>&1 & p2=$!
+scen_S2 S2t none --audio-steps tick10 > "$T/out.S2t" 2>&1 & p3=$!
+wait "$p1" "$p2" "$p3"; cat "$T/out.S2c1l255" "$T/out.S2c1l142" "$T/out.S2t"
+scen_S2 S2tl255 none --audio-steps tick10 --audio-first-late 0.255 > "$T/out.S2tl255" 2>&1 & p1=$!
+scen_S2 S2tl142 none --audio-steps tick10 --audio-first-late 0.142 > "$T/out.S2tl142" 2>&1 & p2=$!
+scen_S2 S2th none --audio-steps tick10 --hold 10.045:0.5 > "$T/out.S2th" 2>&1 & p3=$!
+wait "$p1" "$p2" "$p3"; cat "$T/out.S2tl255" "$T/out.S2tl142" "$T/out.S2th"
 scen_S3b S3b none > "$T/out.S3b" 2>&1 & p1=$!
 scen_S3b S3bm nosilence > "$T/out.S3bm" 2>&1 & p2=$!
 scen_S3b S3bm2 nomuxdelay > "$T/out.S3bm2" 2>&1 & p3=$!
@@ -742,11 +783,11 @@ wait "$p1" "$p2" "$p3" "$p4" "$p5"; cat "$T/out.S3dm1" "$T/out.S3dm2" "$T/out.S3
 # --- nothing of ours is left: no process names the test's temp dir ---------------------------------------------------
 while read -r pg; do kill -KILL -- "-$pg" 2>/dev/null; done < "$T/pgs"; sleep 0.5
 check "cleanup: no process left that names the test's temp dir" 0 "$(pgrep -fc -- "$T")"
-# Every check must have run. Before this one: setup 3; K1 self-check 1; S1 3 (2 + teardown); S1m 4 (package, 2, teardown); S2 2;
-# S2m 3; S3a 2; S3c 2; S3e 5 (generator, argv, teardown, PMT, teardown); S3(a) medias 1; S3b 3 (2 + teardown);
+# Every check must have run. Before this one: setup 3; K1 self-check 1; S1 3 (2 + teardown); S1m 4 (package, 2, teardown); S2 3
+# (lip-sync, anchor_ms, teardown); S2m 3; the S2 matrix 6 x 3 (rev 9); S3a 2; S3c 2; S3e 5 (generator, argv, teardown, PMT, teardown); S3(a) medias 1; S3b 3 (2 + teardown);
 # S3bm 3 (package, verdict, teardown); S3bm2 3 (same); S3d 3 (package, gate, teardown); S3dm1 4 (package, restart_gate diff,
 # verdict, teardown); S3dm2 3; S3dm3 3; S3dm4 3 (package, verdict, teardown); S3dm5 3 (same); cleanup 1.
-EXPECTED=$((3 + 1 + 3 + 4 + 2 + 3 + 2 + 2 + 5 + 1 + 3 + 3 + 3 + 3 + 4 + 3 + 3 + 3 + 3 + 1))
+EXPECTED=$((3 + 1 + 3 + 4 + 3 + 3 + 18 + 2 + 2 + 5 + 1 + 3 + 3 + 3 + 3 + 4 + 3 + 3 + 3 + 3 + 1))
 ran=$(($(grep -c '^ok' "$T/results") + $(grep -c '^FAIL' "$T/results")))
 check "check count: all $EXPECTED checks ran [ran=$ran]" "$EXPECTED" "$ran"
 oks=$(grep -c '^ok' "$T/results"); fails=$(grep -c '^FAIL' "$T/results")
```

- [ ] **Step 3: Run S2, S2m and the hold case; they pass.**

<!-- dry:T8:green -->
```bash
o=$(mktemp); trap 'rm -f "$o"' EXIT
for s in "scen_S2 S2 none" "scen_S2 S2m anchor" "scen_S2 S2th none --audio-steps tick10 --hold 10.045:0.5"; do
  "${LOCK[@]}" env W25_ONLY="$s" timeout 900 bash tests/ezviz/serve-ezviz-audio.test.sh > "$o" 2>&1; rc=$?
  grep -E '^(ok|FAIL|evidence)' "$o" | grep -E 'S2|FAIL' | cut -c1-400; [ "$rc" = 0 ] || exit 1
done
```

Expected: `ok` for S2's three checks (every pair `+24,+24,+24` ms on the laptop, `anchor_ms=0`), S2m's three
(`+148` ms, the verdict FAIL as wanted), and S2th's three.

- [ ] **Step 4: Mutant** (the new check is live):

<!-- dry:T8:mutants -->
```bash
S=tests/ezviz/serve-ezviz-audio.test.sh
mut X1-anchor-bound $S 's/\[ "\$an" -le 40 \]/[ "$an" -le -1 ]/' -- env W25_ONLY="scen_S2 S2 none" timeout 900 "${LOCK[@]}" bash $S
```

Expected: `killed`. (S2m is the S2 verdict's own mutant, in the suite.)

- [ ] **Step 5: shellcheck 0.11 (CI's), then commit.**

<!-- dry:T8:green -->
```bash
SC=$HOME/.cache/frigate-w23/shellcheck011/bin/shellcheck; [ -x "$SC" ] || { echo "no shellcheck 0.11 at $SC; using $(shellcheck --version | sed -n 2p)"; SC=shellcheck; }
"$SC" --severity=warning -x -e SC2148,SC2034,SC2164 tests/ezviz/serve-ezviz-audio.test.sh tests/hub/ezviz-ledger.sh tests/hub/ezviz-ledger.test.sh && echo shellcheck-ok
git add -A && git commit -qm "test(ezviz): W-25 rev 9 S2 matrix, every-click verdict, anchor_ms check, S2m on D26's PTS line (S2, r3)" && git log --oneline -1
```

---

### Task 9: The whole branch

**Files:** none.

- [ ] **Step 1: The helper suite as CI runs it** (no skip: the last two lines are `Ran N tests in Xs` and `OK`):

<!-- dry:T9:green -->
```bash
o=$(mktemp)
(cd tests/ezviz && "${LOCK[@]}" timeout 3600 "$PY" -m unittest discover -s . -p 'test_*.py' > "$o" 2>&1); rc=$?
grep -v '^[[:space:]]*$' "$o" | tail -n 2; grep -c '^skipped\|skipped ' "$o"
[ "$rc" = 0 ] || { grep -E '^(FAIL|ERROR):' "$o"; echo "log kept: $o"; exit 1; }   # a red names its tests, keeps its log (n2)
rm -f "$o"
```

- [ ] **Step 2: The hub tool and the laptop end-to-end suite, whole.**

<!-- dry:T9:green -->
```bash
o=$(mktemp)
"${LOCK[@]}" bash tests/hub/ezviz-ledger.test.sh | tail -n 1
"${LOCK[@]}" timeout 3600 bash tests/ezviz/serve-ezviz-audio.test.sh > "$o" 2>&1; rc=$?
grep -E '^FAIL|check count|serve-ezviz-audio.test:' "$o" | cut -c1-300
[ "$rc" = 0 ] || { echo "log kept: $o"; exit 1; }                         # likewise (n2)
rm -f "$o"
```

Expected: `ezviz-ledger.test: all ok`; `check count: all 74 checks ran`, `… all ok`.

- [ ] **Step 3: Report** on the item: the commits, the numbers above, and each task's mutant lines. The branch
  review comes next (CLAUDE.md step 6); the fenced section below is not the builder's.

---

## Controller only, on his go (fenced: no builder runs any of this)

> Everything in this section is outward-facing or touches the hub or the cameras. Each step is the controller's,
> each needs Joachim's own direct go where marked, and a go relayed by another session is not his.

1. **Push and PR.** Push `feat/w25-rev9`, open the PR, let `lint-test` run (it must show the ezviz suite's plain `OK`).
2. **The repeat GB plus the K2 check, one window «his go»** (spec §7, D25; §7.1). It runs from this branch's build.
   Start only after the branch review and its fix wave, and before his merge, since S4 decides whether the build
   stands.
   - **His go names the window:** go2rtc on the hub stopped once for both cameras, about **25 minutes** of no live
     view, detection or recording, and **12 logins per camera (13 with one retry)**: the repeat's probe 1, K2's 10,
     the hub helper's 1 at the restart.
   - **One attempt per camera.** At any `login_fail` or AUTH answer the window stops (m1). If cam1's repeat fails a
     pass rule, not a login, cam2 still runs (A6 s1).
   - The laptop's suite lock is taken before go2rtc stops and held until it starts again (rev 6, I2).
   - The repeat: `PROBE_AUDIO=1`, 3 min per camera, cam1 then cam2. Pass, per camera (D25 as re-checked):
     `d23.rebases` 0, `d23.zero` 0, `d23.to512_h` ≥ 1, `start.anchor_ms` ≤ 40; `start.first_ms` and `d23.round`/`slope`
     recorded (r1).
   - On a pass: K2, 5 sessions switch-on then 5 switch-off per camera. Every switch-on session's `aud=` must be
     present (a missing one is `unread`: re-run inside the one retry, or S4 fails; r2) with `anchor_ms` ≤ 40
     (presuming `AUDIO_CLOCK = "arrival"`, r4).
   - Lines into `docs/w25-findings.md` with the canary grep (0). Then `test_audio_constants_match_findings` reads
     the repeat's lines, and the fake camera's `tick10` is checked against cam2's `steps.top`. If it differs, the fake
     gains cam2's real shape and S2's tick10 cases rerun.
   - The drift number judged is `d23.to512_h`, from the least-squares slope over all frames (r1); `resid_med` is
     recorded, not judged (spec §7 as amended from review M11).
   - A failed repeat on drift (`to512_h` < 1) sends the spec back with §13's rounding alternative (the `round`
     numbers are its evidence). A K2 failure drops K2 (D16) and does not send the spec back.
     «branch review I1, controller ruling» `k2-check <name>: FAIL` (exit bit 1) is the only K2 failure and
     drops K2, while a session's `aud_verdict=over|unread|unexpected` makes `k2-check <name> audio: FAIL` (exit
     bit 4; 5 is both), an S4 result that sends the spec back and keeps K2.
3. **His merge** of the PR (his own act).
4. **The hub install «his go»**, then **H1-H5** as in the old plan's "Hub steps" section, with these revision-9
   readings:
   - H2's ledger read also shows `aud_since=` with `zero:0` and `anchor_ms_max` ≤ 40;
   - H5's soak reads, per camera, `anchor_ms` ≤ 40 and `zero` 0 in every end record, and the summed `rebases` and
     `windows` per hour (S10 rev 9).

---

## Revision log

- **Plan revision 1** (2c458f1): approved with changes by the controller's plan review,
  `docs/superpowers/reviews/2026-12-11-w25-plan9-review.md` on `review/w25-plan9` at f702bf5 (its dry run on a58637e:
  all 54 blocks as printed, 35/35 mutants killed).
- **Plan revision 2** (this file). W-34 merged as cf07e3a in the meantime. Each finding, taken or declined:
  - **I1, taken.** `test_k2_check.Session` runs the real `session()` (Popen and the network faked, a real ledger
    file): the session's own end record's `aud` is read and judged; with no end record of its own it is `unread`,
    never an older session's. Mutants K5-K7 (key dropped, `[]`, whole ledger) are killed (Task 6). The laptop K2
    run against the fake camera was the other option; the unit test reaches the same line with no process started
    (only `free_port()`'s two ephemeral localhost binds), and runs in CI.
  - **I2, taken.** Case `ad` gains a dict with a key missing and one with `"zero":"0"`; `bad:3`. L4/L5 (the
    review's EL1/EL2) are killed (Task 3).
  - **M1, taken.** Every ledger-test run takes `"${LOCK[@]}"` (Tasks 0, 3, 9).
  - **M2, taken.** Tasks 8 and 9 write to a `mktemp` file removed by an EXIT `trap` (also on Task 8's `exit 1`).
  - **M3, taken.** `session()` returns `fed`; the handover test asserts frames + Σdrops = fed. M11 (E2) killed.
  - **M4, taken.** The code's floor stays (less than one frame after the last PTS written); `audio.py`'s docstring,
    this plan and spec §5.2 now say so; `test_a_frame_less_than_one_frame_past_the_last_pts_is_dropped`, M12 (E3)
    killed.
  - **M5, taken.** `test_anchor_ms_reads_the_check_period_after_the_window` (both edges of D27's 10 s); M13 (E8) and
    M14 killed by `test_audio` alone.
  - **M6, taken.** The 142-ms first frame in Task 5's `start` test; `test_d23_equals_a_direct_run_of_the_helpers_clock`
    (P10 killed by it alone); M10, spec §8's "bound widened to a whole frame" mutant, in Task 1's list.
  - **M7, taken.** A backward step pins `steps.min`/`top` as signed (P8, the review's EP3); `test_drift_caps_the_hours_at_999`
    (P9, EP2).
  - **M8, taken.** The fake camera's `90k` shape is dropped (no spec item, test or S2 run used it).
  - **M9, taken.** S2m's verdict label; Task 8 Step 1's expected line is the actual one; `k2_check.py`'s W-25
    paragraph moves after the verdict line's format.
  - **M10, taken.** Task 0's gate also stops when `origin/main` changed any of this plan's 18 files, or `output.py`
    or `ledger.py`, after a58637e.
  - **Found by this revision's own dry run, not the review:** Task 7's "pictures are not held" bound was 0.1 s, and
    the fake camera's first picture arrives about 0.1 s after the stream opens on the laptop (one of three reruns
    failed at 0.10008 s). The bound is 0.2 s now, still under the held audio's 0.24 s floor; F1 and F5 are still
    killed.
  - **M11, taken.** Fenced item 2 names `d23.to512_h` as the number judged and `resid_med` as recorded; spec §7 and
    §13 say the same, recorded as the review's finding (with M4, in spec §17's last paragraph).

- **Plan revision 3**, after the controller's re-check of revision 2 (the "Revision 2 re-check (2586436)" section
  of the same report, at 76d083f): approve_with_changes; I1, I2 and M1-M11 held, 48/48 mutants killed.
  - **N1, taken.** `test_hold_stops_everything_then_sends_it_in_order` measured the hold from the client's open and
    failed at 1.10 and 1.12 s (twice in three reruns), the same 0.1-s stream-start cause as revision 2's picture
    bound. It now measures from the first packet received (`at - got[0][0]`). New mutant F6 (the hold 0.3 s late,
    the same 0.5-s gap) is killed by that check alone; F2 (no hold) still by the gap check.
  - **n1, taken.** Task 6's I1 prose and this log say what `session()` does: no process started, but
    `free_port()`'s two ephemeral localhost binds.
  - **n2, taken, both ways.** Task 9 Step 1 prints the `FAIL:`/`ERROR:` lines before it exits red, so a red names its
    tests, and both Task 9 blocks keep their log on red (`log kept: <path>`) and remove it only when green, so a red
    also says why. The dry run below shows the need: a clean whole-suite run's one red named a W-34 test, and its
    assertion was gone with the log.
  - **Found by this revision's own dry run, not the re-check:** with N1 fixed, the clean whole-suite run (Task 9
    Step 1, its log kept by n2) failed the first-late test's picture bound instead, at
    `0.24583932402310893 not less than 0.2`: revision 2's 0.2-s widening had moved N1's cause, not removed it. That
    check is now relative, like N1's: the first picture must lead the first audio packet by more than 0.15 s (the
    hold is 0.255 s), so the stream's start cancels out. F5 (everything held) is killed by it (lead 0.001 s), and so
    is F1 (no hold) when the 0.24-s floor that kills F1 first is taken out (lead 0.0002 s).

---

## Dry run

Plan revision 2, run on 2026-12-11 by the plan's writer, on the laptop, in a detached throwaway tree
`.worktrees/w25-p9r2dr` at **cf07e3a** (W-34 merged; its tree is a58637e's), with `spec/w25-gb-findings` (a8ab22b, this
revision's first commit: docs only) merged in clean as ec8e2ce. The driver applied the tagged blocks in order (`file`
writes, `diff` applies, then each `red`, `green` and `mutants` run), under the suites lock, `/snap/bin` first on PATH,
no venv ahead of `python3`, Task 0's `git fetch` included.
- **The first pass** (copy sha256 `2abcb1ea…1c54b4`) ran Tasks 0-6 as wanted and stopped at Task 7's green:
  `test_audio_first_late_holds_the_first_frames_then_sends_them_in_order` failed its "pictures are not held" bound
  (`0.10008329799165949 not less than 0.1`). Rerun three times on the same tree: failed once, then `OK` twice. The bound
  is 0.2 s now (see "Revision log"); F1 and F5 were rerun against it and killed.
- **The second pass** (copy sha256 `d6e284a4…0b1853`; its only block that differs from the first is Task 7's test
  diff) restored Task 7's two files to the Task 6 commit and ran from Task 7 to the end. The driver's last line:
  `dry run: all blocks as wanted`.
- After the run, six prose "Expected" lines (Tasks 1, 5, 6) were set to the counts below. All 54 tagged blocks are
  byte-identical to the second pass's copy.

| Task | Red | Green | Mutants | Commit (dry tree) |
|---|---|---|---|---|
| 0 | — | gate: `W-34 is on origin/main (cf07e3a) and this plan's 20 files are as at a58637e: go on`; baseline `Ran 183 tests`, `OK`; `ezviz-ledger.test: all ok` | — | ec8e2ce (merge) |
| 1 | `Ran 62 tests`, `FAILED (failures=10, errors=48)` | `Ran 62 tests`, `OK` | M1-M14: 14 killed | 6594751 |
| 2 | `Ran 12 tests`, `FAILED (failures=1, errors=2)` | `Ran 12 tests`, `OK` | A1-A3: 3 killed | 43ca0ba |
| 3 | 2 `FAIL - aud: …` (the `bad:3` case among them), `ezviz-ledger.test: FAILURES` | `ezviz-ledger.test: all ok` | L1-L5: 5 killed | 3b6d770 |
| 4 | `Ran 37 tests`, `FAILED (failures=2)` | `Ran 46 tests`, `OK` | B1-B3: 3 killed | 1b5569b |
| 5 | `Ran 16 tests`, `FAILED (errors=13)` | full `test_probe`: `Ran 43 tests`, `OK` (325 s) | P1-P10: 10 killed | 77f1481 |
| 6 | `Ran 15 tests`, `FAILED (failures=2, errors=3)` | `Ran 15 tests`, `OK` (0.09 s) | K1-K7: 7 killed | 3a2fb45 |
| 7 | `Ran 17 tests`, `FAILED (errors=4)` | `Ran 25 tests`, `OK` | F1-F5: 5 killed | 14010c0 |
| 8 | the old suite on the new `audio.py`: `FAIL - S2m: private helper package … [] [want >         if anchored: self._clock.shift(11520); pts += 11520   # S2m\| 0 got  0]`, and S2m's verdict not FAIL (+24 ms) | S2 `+24,+24,+24` ms, end line `window:16,start:1 … rebases=0 one=0 zero=0 resid=0..0 windows=1 anchor_ms=0`; S2m `+148,+148,+148` ms, verdict FAIL as wanted, under the new label; S2th (tick10, hold 10.045:0.5) `+24,+24,+24` ms, `one=391 resid=-64..64 anchor_ms=0`; `shellcheck-ok` | X1: killed | b8d1db9 |
| 9 | — | whole ezviz unittest: `Ran 594 tests`, `OK` (1311 s), 0 skipped; `ezviz-ledger.test: all ok`; `serve-ezviz-audio.test`: `check count: all 74 checks ran`, `75 ok, 0 FAIL`, `all ok` | — | — |

Mutants: 48 of 48 killed (plan revision 1's 35 and revision 2's 13). What the dry run does not show: the hub, the
cameras, and Frigate on the hub (the fenced section); the fake camera's `tick10` shape stands in for cam2 until the
repeat GB's `steps.top` confirms or replaces it.

**Plan revision 3.** In the detached throwaway tree `.worktrees/w25-p9r3dr` at **cf07e3a**, with this branch's
revision 3 merged in. The 18 files were applied from the plan's tagged `file`/`diff` blocks, and the last copy's
sha256 is `36ec2e22…f86d6f`. Against revision 2 the changed blocks are Task 7's test diff (the hold test and the
first-late test's picture check), Task 7's mutants (F6 added) and Task 9's two green blocks (n2). All other
tagged blocks are byte-identical. Everything ran under the suites lock, with `/snap/bin` first on PATH and each
tree's own venv, by the plan's helpers.
- **N1's proof, on the final copy:** `test_fakecam` run whole ten times standalone: `Ran 25 tests`, `OK` in each of
  the ten (69.0-71.7 s). Task 7's mutants block: `F1-no-first-late` … `F6-hold-late`: six `killed`, rc 0. F6 fails
  the hold test's timing check alone, at `1.2797472460079007 != 1.0 within 0.1 delta`. Task 9 Step 1, clean:
  `Ran 594 tests in 1338.680s`, `OK`, 0 skipped, rc 0.
- **The suite's red names the test** (first copy, before the picture fix). With F6 applied, Task 9 Step 1 printed
  `FAILED (failures=1)` and `FAIL: test_hold_stops_everything_then_sends_it_in_order (…)` and exited 1.
- **n2's kept log.** With stub suites that fail, both Task 9 blocks printed their red lines and `log kept: <path>`
  and exited 1. The kept logs held the assertion text.
- **Two reds on the way, both in clean whole-suite runs.**
  - The first was `test_helper_w34.LogoutTiming.test_p2_sigterm_with_a_silent_logout`, a W-34 test this plan does
    not touch. Its reason went with the deleted log (n2's old form). Rerun standalone 5 times with the plan applied
    and 5 times on clean cf07e3a, it gave `OK` 10 of 10 (20 SIGTERMs each, worst exit 1.52-1.57 s on both trees).
    It is a W-34 intermittent, not reproduced.
  - The second was the first-late test's picture bound, at `0.24583932402310893 not less than 0.2` (see the
    revision log). The relative check replaced it, and it passed every run above.
- **Task 9 Step 2** (same block as the final copy) on the same tree: `ezviz-ledger.test: all ok`;
  `check count: all 74 checks ran`, `75 ok, 0 FAIL in 609 s of scenarios`, `all ok`, rc 0.

Mutants: 49 of 49 killed (revision 2's 48 and F6).
