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

## Review Focus

1. **A camera whose 0x43 never arrives, or names 8000/1, with the switch on.** Expected: `published audio=silent`,
   the same PMT and the same go2rtc codec as `audio=on`, video as today. Pinned by Task 6
   `test_late_or_other_0x43_is_silent_same_track` and Task 11 S3(a).
2. **The audio stops for minutes while the video flows (a muted or failing microphone).** Expected: silence fill
   every 1024 samples up to the latest video PTS, no growth in the helper's memory, no video gap. Pinned by Task 6
   `test_long_gap_fills_without_backlog` and Task 11 S3(b).
3. **The video stops while audio packets keep coming.** Expected: `NO_VIDEO_S` still ends the session after 20 s
   (silence and audio never count as video). Pinned by Task 9 `test_audio_only_still_ends_no_video` (fake camera
   `--real-shape --no-video-after-s`: its PT-104 bodies keep coming after the video stops).
4. **A real audio frame whose stamp would land at or before the last audio PTS written** (a re-anchor after silence,
   an arrival-clock jitter). Expected: dropped and counted `late`, never written backwards. Pinned by Task 5
   `test_never_backwards`.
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
| `tests/hub/make-config.sh` | record args and retention (§5.8, Q5 option 1) | 13 |
| `docs/w25-findings.md` | the gate runs, GB's lines | 1, 14, 15 |

The test files follow the existing names: `tests/ezviz/test_aac.py`, `test_audio.py`, `test_mpegts.py`,
`test_output.py`, `test_helper_w25.py`, `test_fakecam.py`, `test_probe.py`, `tests/configure-ezviz.test.sh`,
`tests/hub/make-config.test.sh`.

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

**Decision (the plan's call, which D14 allows):** a camera whose sound switch is on gets
`input_args: preset-rtsp-generic` in Frigate's config, in place of `preset-rtsp-restream`. Task 13 writes it, and hub
step H2 applies it in the same single Frigate restart as the record args and the retention. Live view does not use
this input (go2rtc serves it directly), so this changes only Frigate's own record and detect ffmpeg. Mitigation 3 is
not needed; it is not proposed to him.

**Files:**
- Move: `docs/w25-gate/test_restart_gate.py` → `tests/ezviz/test_restart_gate.py` (the dry-run test, 11 tests)
- Move: `docs/w25-gate/restart_gate.py` → `tests/ezviz/restart_gate.py` (the dry-run harness)
- Create: `tests/ezviz/restart-gate.test.sh`
- Modify: `docs/w25-findings.md` (R6: the build worktree's own runs)

**Interfaces:**
- Produces: `restart_gate.py` with
  - CLI `--source synth|exec`, `--sessions av,s,v,...`, `--session-s N`, `--exec CMD` (with `{output}`, else it is
    appended), `--run-s S`, `--input restream|genpts|generic`, `--record full|video`, `--continuous`, `--keep`;
  - exit 0 on PASS, 1 on FAIL, 77 when the snap file or unsquashfs is missing;
  - one `restart-gate: ok|FAIL <check> (<why>)` line per check, then
    `restart-gate: PASS|FAIL source=… sessions=… input=… record=… continuous=… restarts=N`.
- Python API: `judge(w, starts, end_t, stderr, last_seg_streams, want_audio) -> list[(name, ok, why)]`,
  `frigate_cmd(ff, url, input, segdir) -> list`, `SWITCH_ON`, `INPUTS`.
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
Expected: `Ran 11 tests … OK`. The test is pure Python (`judge` on recorded data, the command shapes), so it runs in
CI with no skip.

- [ ] **Step 3: Mutants.** Each one must turn the named test red; then restore the harness with
  `git checkout tests/ezviz/restart_gate.py`. All five were dry-run on 2026-12-09 with these results.

| Mutant (`sed` on `tests/ezviz/restart_gate.py`) | Test that fails |
|---|---|
| P3 lower bound only (`if rate < 0.9 * DETECT_FPS:`) | `test_duplicate_flood_fails_p3` |
| P2 without the gap bound (`bool(seen)`) | `test_segment_gap_fails_p2`, `test_no_segment_near_the_end_fails_p2` |
| P1 blind (`errs = []`) | `test_muxer_error_fails_p1` |
| no restart guard (`lo, hi = lo, hi`) | `test_restart_dip_inside_the_guard_is_allowed` |
| P4 always true (`"audio" in last_seg_streams` → `True`) | `test_no_audio_in_last_segment_fails_p4` |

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
printf '%s\n' "$out" | grep -q '^restart-gate: PASS source=synth sessions=av,s,av,av input=generic ' \
  || { echo "FAIL - restart-gate.test: the gate did not pass (rc=$rc)"; exit 1; }
echo "ok - restart-gate.test: S3(d) synthetic, preset-rtsp-generic"
```

Run: `shellcheck tests/ezviz/restart-gate.test.sh` gives no output (0.11, as CI runs it).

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
    `drops: collections.Counter` with keys `shape`, `size`, `route`; `ext_4000: int` (bodies with the 0x4000
    extension profile, for GB).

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
        self.assertEqual(r.drops, {"shape": 1, "size": 1, "route": 1})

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
`route` if `pkt.pt not in aac_pts(desc)`, `shape` if `access_unit()` is None, `size` if `len(au) + 7 > ADTS_MAX`.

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
 "chosen":{"rate":R,"ch":C,"clock":"shared"|"arrival","bitrate":B}}
```

  `skew720` is `45·a − 8·v − 720000·(t_a − t_v)` with the library's wrap (`((x + 2**31) % 2**32) - 2**31`, then the
  arrival term in the same 720 kHz units), `a`/`v` the RTP timestamps of the latest audio frame and the latest video
  picture, `t_a`/`t_v` their monotonic arrival times (m3). `first_med`/`last_med` are the medians over the first and
  the last 10-second windows. `chosen.clock` is `"shared"` when `abs(first) <= 720000` and
  `abs(last_med - first_med) <= 14400` (20 ms × 720) **and** `rate == 16000` (the library's shared mode supports
  16 kHz only), else `"arrival"`. `chosen.bitrate` is `1000 * min(64, max(32, ceil(kbps / 8) * 8))` (spec §5.4: at least the camera's rate, at most 64 kbit/s).
  `decode`: the ADTS frames go to `<ffmpeg> -v error -f aac -i pipe:0 -f framecrc -` (CRCs to the probe's memory,
  never to disk, D11); `errors` = ffmpeg stderr lines, `frames` = framecrc lines, `s` = frames × 1024 / rate.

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

- [ ] **Step 5: Mutants:** the arrival term removed from `skew720` (m3) → a test with packets arriving 40 ms apart
  and a shared epoch expects `chosen.clock == "shared"` and fails; `framecrc` replaced by writing the ADTS to a file
  → `test_no_payload_reaches_disk` fails.

- [ ] **Step 6: Commit** — `test(ezviz): probe --audio, gate GB's counters (W-25 spec 7, D11, m1-m3)`.

---

### Task 4: Gate GB on the real cameras **«his go»** (spec §7, S4)

**Not before:** his go on the item, after the stability run (10 Dec 03:37 CET). n1: GB may run before S3(d).
One attempt per camera per go; at the first `auth_fail` stop; a retry needs a new go (m1).

- [ ] **Step 1: Ask on the item** (wishlist_report qa to joachim, one question): "Gate GB: a 3-minute counters-only
  capture of each camera's sound (no sound kept), from the laptop, with go2rtc stopped on the hub for its duration.
  2 logins per camera (the probe's and go2rtc's restart), inside the 3-an-hour cap; the laptop probe's login also
  counts toward the camera's own lockout. 1) Go now (recommended) 2) Later."
- [ ] **Step 2: On his go, cam1:** `sudo snap stop frigate.go2rtc` on the hub (the W-23 make-config ezviz step's
  procedure), then on the laptop
  `PROBE_AUDIO=1 bash tests/ezviz/probe-run.sh cam1 3 extend`. Then `sudo snap start frigate.go2rtc`.
- [ ] **Step 3: Check the pass list** (spec §7): `bad.shape == 0`, `desc43.len >= 10`, one rate/ch, `steps.other`
  only as counted re-bases, `decode.errors == 0`, `decode.s` within 1 % of the session, `desc43_before_idr == 1`.
  Any miss: STOP, write it in `docs/w25-findings.md`, report it on the item; the spec comes back to review.
- [ ] **Step 4: cam2**, the same, only if cam1 passed.
- [ ] **Step 5: Record** both output lines (they hold no address or id; check with the canary grep) in
  `docs/w25-findings.md` under "GB", with the `chosen:` values; commit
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
  - `pts(self, audio_rtp: int) -> int | None` — the frame's 90 kHz PTS. Before any anchor: `None`. A step
    `(audio_rtp - last) % 2**32` is accepted when it is a whole number of frames within `rate // 1000` samples
    (the library's `_aac_timestamp_delta_is_supported` with jitter) and at most `SOCKET_TIMEOUT_S * rate`;
    the PTS then advances by `round(step * 90000 / rate)`. Anything else: `rebases += 1`, the PTS advances by one
    frame (1024 samples) and `needs_anchor` becomes True (the caller re-anchors at the next frame).
  - attributes: `rebases`, `fallbacks`, `needs_anchor`.

- [ ] **Step 1: Write the failing tests**

```python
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
        self.assertEqual(c.pts(3 * 1024), 3 * 5760)

    def test_jump_rebases_with_continuity(self):
        c = audio.AudioClock(16000, "arrival"); c.anchor(0, 0, 0.0, 0, 0.0); c.pts(0)
        self.assertEqual(c.pts(0x7000_0000), 5760)
        self.assertEqual((c.rebases, c.needs_anchor), (1, True))

    def test_wrap_is_a_step(self):
        c = audio.AudioClock(16000, "arrival"); c.anchor(0, 0, 0.0, 2**32 - 512, 0.0); c.pts(2**32 - 512)
        self.assertEqual(c.pts(512), 5760)

    def test_arrival_anchor(self):
        c = audio.AudioClock(16000, "arrival")
        c.anchor(video_pts=1_000_000, video_rtp=123, video_t=50.0, audio_rtp=7, now=50.02)
        self.assertEqual(c.pts(7), 1_000_000 + 1800)

    def test_shared_anchor_uses_the_library_arithmetic(self):
        from pyezvizapi.streaming.media.rtp_timing import shared_rtp_clock_offsets
        for v, a in ((90000, 16000), (2**32 - 3600, 2**32 - 640), (5, 2**32 - 100), (180000, 32000 + 160)):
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
- [ ] **Step 5: Mutant:** the anchor off by one audio frame (`+ 5760`) → `test_arrival_anchor` and
  `test_shared_anchor_uses_the_library_arithmetic` fail (m5; S2 catches it end to end in Task 11).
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
  - `start(self, meta) -> str` — called at the first IDR; returns and keeps `status`: `"on"` when
    `meta == (rate, channels)`, else `"silent"`.
  - `on_meta(self, meta) -> None` — a later 0x43: `silent → on` when it matches (counted `late_meta`); an `on`
    track whose 0x43 changes after real audio began becomes `silent` for the session (`drops["mutation"] += 1`).
  - `on_video(self, pts: int, rtp_ts: int, rebased: bool) -> list[tuple[bytes, int]]` — after each access unit
    written: records the latest video (pts, rtp, now); returns the silence to write, as `(adts_frame, pts)`, every
    5760 × 16000/rate ticks from the last audio PTS up to `pts`, when (a) no real frame has come since `start`, or
    (b) the last real frame is older than `gap_s`; marks `needs_anchor` after a fill.
  - `on_audio(self, au: bytes, rtp_ts: int) -> list[tuple[bytes, int]]` — `[]` and `drops["nometa"] += 1` unless `status == "on"` (spec §5.1 `nometa`); anchors
    (on the first frame, after a re-base or a fill) against the latest video; `[(adts_header + au, pts)]`, or `[]`
    with `drops["late"] += 1` when `pts <= last_audio_pts`.
  - `counters(self) -> dict` — `frames`, `silent`, `gaps`, `drops` (dict), `rebases`, `late_meta`, `skew_ms`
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


class Track(unittest.TestCase):           # in test_audio.py; now is a settable clock
    def test_on_when_meta_matches_at_the_first_idr(self):
        t = make_track(); self.assertEqual(t.start((16000, 1)), "on")

    def test_late_or_other_0x43_is_silent_same_track(self):     # Review Focus 1
        for meta in (None, (8000, 1), (16000, 2)):
            t = make_track(); self.assertEqual(t.start(meta), "silent")
            out = t.on_video(pts=90000, rtp_ts=0, rebased=False)
            self.assertTrue(out and all(f.startswith(aac.adts_header(len(aac.SILENT_AU[(16000, 1)]), 16000, 1))
                                        for f, _ in out))
            self.assertEqual(t.on_audio(b"\x01" * 9, 0), [])

    def test_late_matching_meta_turns_on(self):
        t = make_track(); t.start(None); t.on_meta((16000, 1))
        self.assertEqual((t.status, t.counters()["late_meta"]), ("on", 1))

    def test_mutation_after_real_audio_is_silent_for_the_session(self):
        t = make_track(); t.start((16000, 1)); t.on_video(0, 0, False); t.on_audio(b"\x01", 0)
        t.on_meta((8000, 1)); t.on_meta((16000, 1))
        self.assertEqual((t.status, t.counters()["drops"]["mutation"]), ("silent", 1))

    def test_silence_from_the_first_idr_until_real_audio(self):
        t, clk = make_track_clock()
        t.start((16000, 1))
        out = t.on_video(pts=90000 + 4 * 5760, rtp_ts=0, rebased=False)      # 4 frames' worth of video, no audio
        self.assertEqual([p for _, p in out], [90000 + k * 5760 for k in range(1, 5)])  # never past the video PTS

    def test_long_gap_fills_without_backlog(self):              # Review Focus 2
        t, clk = make_track_clock(); t.start((16000, 1)); t.on_video(0, 0, False); t.on_audio(b"\x01", 0)
        for k in range(1, 25 * 120):                             # 120 s of video, no audio after the first frame
            clk.t += 0.04; t.on_video(k * 3600, k * 3600, False)
        c = t.counters()
        self.assertAlmostEqual(c["silent"], 120 * 16000 / 1024, delta=3)
        self.assertLessEqual(abs(c["skew_ms"]), 64)

    def test_never_backwards(self):                             # Review Focus 4
        t, clk = make_track_clock(); t.start((16000, 1)); t.on_video(90000, 0, False)
        a = t.on_audio(b"\x01", 1000)
        clk.t -= 0.5                                             # an arrival anchor that would land earlier
        t.on_video(90000, 0, True)                               # a video re-base: re-anchor
        self.assertEqual(t.on_audio(b"\x02", 99999), [])
        self.assertEqual(t.counters()["drops"]["late"], 1)
```

(`make_track()` / `make_track_clock()` are local helpers in `test_audio.py`: an `AudioTrack(16000, 1, "arrival", 1.0,
now=clk)` with a settable `clk.t`.)

- [ ] **Step 3: Run, see them fail.** **Step 4: Implement to pass.**
- [ ] **Step 5: Mutants:** the silence fill removed (return `[]` from `on_video`) → three tests fail (m5);
  the backwards guard removed → `test_never_backwards` fails (m5); `start()` returning `"on"` for any meta →
  `test_late_or_other_0x43_is_silent_same_track` fails.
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

- [ ] **Step 1: Failing tests** (`test_mpegts.py`, the test's own parser):
  - `test_pmt_without_audio_is_todays_bytes`: `TsMuxer().mux(IDR(100), 0, True)` contains `mpegts.PMT` exactly as on
    `origin/main` (`PMT == bytes.fromhex(<today's PMT hex, captured in Step 1>)`).
  - `test_pmt_with_audio_lists_both`: parse the PMT section: two entries `(0x24, 0x0100)`, `(0x0F, 0x0101)`, PCR PID
    0x0100, CRC valid (`crc32_mpeg2(section) == 0` over the whole section including its CRC).
  - `test_audio_pes`: `mux_audio(adts, 5760)` → PES on 0x0101, start code `00 00 01 C0`, PTS 5760, payload `== adts`,
    cc increments 0,1,2 over three calls.
  - `test_ffprobe_sees_hevc_and_aac`: a TS of `IDR`+3 audio frames (the pinned silent frame) written to a temp file,
    `ffprobe -show_entries stream=codec_name,sample_rate,channels` → `hevc` and `aac,16000,1`
    (`fixtures.real_ffmpeg()`'s ffprobe sibling; skip-free in CI: apt ffmpeg has ffprobe).
- [ ] **Step 2: See them fail. Step 3: Implement. Step 4: See them pass, and the whole `test_mpegts.py` and
  `test_output.py` unchanged.**
- [ ] **Step 5: Mutant:** `PMT_AV` used when `audio=False` → `test_pmt_without_audio_is_todays_bytes` fails (m5).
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
    track: `TsMuxer(audio=True)`; at the first IDR, `audio.start(self.meta)` (`self.meta` is set by `audio_meta()`);
    after each access unit, the frames of `audio.on_video(pts, ts, rebased)` are written through `mux_audio`.
  - `audio_meta(self, meta) -> None` — before the first IDR it only stores `meta`; after, it calls `audio.on_meta`.
  - `write_audio(self, au: bytes, rtp_ts: int) -> None` — nothing before the first IDR; else the frames of
    `audio.on_audio` through `mux_audio`.
  - `_write(self, data: bytes) -> None` — the existing non-blocking loop with the `OUTPUT_STALL_S` deadline, moved
    out of `write_au` and used by both.
  - `audio_status` property (`"off"` without a track, else the track's status after the first IDR).

- [ ] **Step 1: Failing tests:**
  - `test_argv_rtp` stays as it is (switch off, byte for byte). New `test_argv_rtp_audio` asserts the list above
    exactly; `test_argv_never_spells_interleave_in_seconds`: `"0.5s" not in argv`.
  - **`test_switch_on_argv_runs_on_real_ffmpeg`** (I1, m8): an ffmpeg RTSP listener as the receiver
    (`<ff> -rtsp_flags listen -i rtsp://127.0.0.1:<port>/x -c copy -f mpegts <tmp>/got.ts`), then
    `child_argv(ff, url, "rtp", audio=True)` with stdin from a two-track TS built by `TsMuxer(audio=True)` (the
    Task 7 test TS, 3 s: IDRs every 1 s of the `fixtures.make_es` clip plus the pinned silent frames); assert the
    pusher's exit code is 0 and ffprobe of `got.ts` shows `hevc` and `aac,16000,1`. Uses `fixtures.real_ffmpeg()`
    (the snap's n8.1.1 on the laptop, apt 8.0.1 in CI: the version split is noted in the test's docstring, m8).
  - `test_audio_written_after_first_idr_only`, `test_silence_follows_each_au` (with a fake track),
  - `test_audio_write_stall_raises_output_stalled` (Review Focus 5: a reader that stops; `write_audio` raises
    `OutputStalled` after `OUTPUT_STALL_S`, as `test_stalled_reader_raises_output_stalled_after_20s` does for video).
- [ ] **Step 2: See them fail. Step 3: Implement. Step 4: See them pass; the whole `test_output.py`.**
- [ ] **Step 5: Mutants:** `-max_interleave_delta 0.5s` → `test_switch_on_argv_runs_on_real_ffmpeg` fails (exit
  234; m5); the cap removed → `test_argv_rtp_audio` fails; the switch-off argv changed by one byte → `test_argv_rtp`
  fails; `-ar`/`-ac` removed → `test_argv_rtp_audio` fails (m5).
- [ ] **Step 6: Commit** — `feat(ezviz): switch-on ffmpeg argv and write_audio (W-25 spec 5.4, D7, D13')`.

---

### Task 9: `main.py`: the argument, the route, the lines (§5.6, §5.7)

**Files:** Modify `spike/ezviz/ezviz_source/main.py`; Test `tests/ezviz/test_helper_w25.py` (new, `HelperCase`).

**Interfaces:**
- `main(argv)`: `len(argv) == 3 and argv[2] == "audio"` turns the switch on; any other third argument, or more, is
  the usage error (exit 64), as today.
- `Helper(name, url, audio: bool = False)`; in `on_login_ok`, `Output(..., audio=AudioTrack() if audio else None)`.
- In `run()`, per body, after the video loop: `got = route.push(body, reasm.descriptors())`;
  `self.out.audio_meta(route.meta)` when it changed; `self.out.write_audio(*got)` when `got`.
  (Switch off: no `AacRoute` at all.)
- Lines: `gate.say(name, "published audio=on aac/16000/1")` / `"published audio=silent aac/16000/1"` /
  `"published audio=off"`; the end line, only with the switch on, appends
  ` audio frames=N silent=N gaps=N drops=shape:N,size:N,route:N,nometa:N,late:N,mutation:N rebases=N skew_ms=N`.

- [ ] **Step 1: Failing tests** (`test_helper_w25.py`, the fake camera with `--real-shape` until Task 10 adds
  `--audio`; a fake ffmpeg that records its argv and stdin, as the existing helper tests do):
  - `test_switch_off_argv_and_line_are_todays`: no third argument → the recorded argv equals
    `output.child_argv(ff, url, "rtp")`; stderr has `ezviz-source cam1: published audio=off`.
  - `test_switch_on_silent_with_the_old_fake_shape`: `audio` → `published audio=silent aac/16000/1` (the
    `--real-shape` fake's 0x43 is 6 bytes: no valid meta), and the recorded stdin's PMT lists PID 0x0101.
  - `test_bad_third_argument_is_usage`: `audio=on`, `AUDIO`, two extra → rc 64, no ledger write.
  - `test_audio_only_still_ends_no_video` (Review Focus 3): `--no-video-after-s 6` with the switch on → `session_end
    no_video` after `NO_VIDEO_S`, as `test_helper_w27.py` asserts it without audio.
- [ ] **Step 2: See them fail. Step 3: Implement. Step 4: See them pass, then the WHOLE helper suite** (the
  published line changed for every session: fix any exact-match assertion on `: published` that the run finds, and
  list the files changed in the commit body).
- [ ] **Step 5: Mutant:** `NO_VIDEO_S`'s clock reset by `write_audio` → `test_audio_only_still_ends_no_video` fails (m5).
- [ ] **Step 6: Commit** — `feat(ezviz): helper audio argument, route and lines (W-25 spec 5.6, 5.7)`.

---

### Task 10: The fake camera's audio (D12)

**Files:** Modify `tests/ezviz/fakecam.py`; Test `tests/ezviz/test_fakecam.py`.

**Interfaces** (new `Server` keywords and CLI flags; all default off, so every existing test is unchanged):
- `--audio FILE` (an ADTS file, 16 kHz mono AAC-LC): with `--real-shape`, the PT-104 body becomes RFC 3640 AAC
  (`b"\x00\x10" + (len(au) << 3).to_bytes(2, "big") + au`), one per 1024 samples, paced on the same monotonic clock
  as the video (frame k at `t0 + k * 1024 / 16000`), RTP ts `AUDIO_TS_BASE + k * 1024`; `REAL_DESC_B`'s 0x43 becomes
  `desc43(16000, 1)` (10 bytes, the shape GB finds; Task 15 adjusts it).
- `--audio-shared`: the audio RTP ts share the video's epoch (`a = round(v * 16000 / 90000)` for the same instant);
  default: an independent random base (`AUDIO_TS_BASE`), so both `AUDIO_CLOCK` modes are testable.
- `--audio-gap AT:LEN` (repeatable): no PT-104 body from AT s for LEN s.
- `--no-desc43`: no 0x43 at all. `--desc43-change-at S`: from S s the 0x43 names 8000/1.
- `--bad-aac-every N`: every Nth PT-104 body has AU-headers-length 32.
- `--click-at S`: the ES and the tone are generated by the test with a white frame and a click at S s
  (`fixtures.make_av_click(ffmpeg, tmp, click_s)` writes `clip.hevc` and `tone.aac`: video `testsrc2` with
  `drawbox=c=white:t=fill:enable='between(t,S,S+0.04)'`, audio `aevalsrc='if(between(t,S,S+0.01),0.9*sin(2*PI*1000*t),0)':s=16000`).

- [ ] **Step 1: Failing tests** (`test_fakecam.py`, through the library's own reader as the existing fake tests do):
  the library's `decrypt_idmx_aac_packets(packets, b"", decrypt_audio=False, allow_timestamp_jitter=True)` over 5 s of
  `--audio` bodies returns `sample_rate=16000, channels=1, frame_count≈78`; with `--no-desc43` it returns None;
  `--audio-gap 2:1` leaves a 1-s hole in the timestamps; `--bad-aac-every 10` makes 10 % of bodies fail
  `_idmx_aac_access_unit`.
- [ ] **Steps 2-4: fail, implement, pass.** **Step 5: Commit** — `test(ezviz): fake camera audio (W-25 D12)`.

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
  - **S3(c)**: `--bad-aac-every 10 --desc43-change-at 20` → the end line's `drops=shape:N` with N > 0 and
    `mutation:1`; video fps as S1.
  - **S3(d) — the GATE (D14), again, on the real helper**: `restart_gate.py --source exec --exec "<snap>/bin/ezviz-source
    cam1 {output} audio" --starts-ledger <ledger> --input generic --record full
    --run-s 150`, the fake with `--close-after-s 25 --desc43-sessions 1,0,1,1,1` (on → silent → on → on: N ≥ 3
    restarts) → `restart-gate: PASS`.
  - **S3(e)**: the switch off → `/proc/<ffmpeg pid>/cmdline` equals `child_argv(ff, url, "rtp")`, the generator's
    line for the camera equals `origin/main`'s, and the first PMT on the wire (a `-f mpegts` tap with
    `tests/ezviz/fakeffmpeg.py`'s stdin capture) equals `mpegts.PMT`.
- [ ] **Step 2: Run it** (this task starts after Task 10):
  `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/ezviz/serve-ezviz-audio.test.sh`. Expected: every
  check `ok`, the count line `ok`.
- [ ] **Step 3: Mutants** (private copies, `sed`, as serve-ezviz's 6m/9m/11m): `-max_interleave_delta 0.5s` in
  `output.py` → S1 FAIL (no producer); `on_video` returning `[]` (no silence) → S3(b) FAIL; the anchor `+ 5760` → S2
  FAIL; for S3(d): Task 1's wall-clock option removed from `INPUTS["generic"]` → `restart-gate: FAIL`.
- [ ] **Step 4: If S3(d) fails here although Task 1 passed:** STOP. Record the runs in `docs/w25-findings.md` and
  report on the item; the spec goes back to review. Mitigation 1 failed on the synthetic source (R6), so the plan
  does not retry it here. Also record one data run, not asserted: the same gate with the switch **off** and
  `--input restream` (today's cameras, R6's 0 of 3 on the synthetic source), for the follow-up on today's setup.
- [ ] **Step 5: Commit** — `test(ezviz): W-25 end to end S1-S3 and gate S3(d) on the real helper`.


---

### Task 12: The switch (§5.7, D9, S5)

**Files:**
- Create: `spike/ezviz/ezviz_source/audiokeys.py`
- Modify: `snap/hooks/configure` (after the unlatch call), `spike/bin/go2rtc-run` (the generator call),
  `spike/bin/go2rtc-config-gen.py` (`parse_args`, step 6)
- Test: `tests/configure-ezviz.test.sh`, `tests/ezviz/test_audiokeys.py`, the generator's tests in
  `tests/ezviz/serve-ezviz.test.sh` (private copies) and a new `tests/ezviz/test_config_gen_audio.py`

**Interfaces:**
- `audiokeys.check(cfg: dict) -> list[str]` — the problems: for each `name` matching `NAME_RE` with an `audio`
  sub-key whose value is not the string `"on"` or `"off"`: `"ezviz.<name>.audio must be on or off"`; a name that
  fails `NAME_RE` with an `audio` sub-key: `"ezviz.<name>.audio: not a camera name"`.
- `audiokeys.enabled(cfg: dict) -> list[str]` — sorted names with `audio == "on"`.
- `python3.12 -I -B -m ezviz_source.audiokeys check` (the hook): prints each problem as
  `configure: ezviz <problem>` and exits 1 (the hook's `fail`); with none, prints
  `configure: ezviz audio takes effect at the next go2rtc start (a restart, a refresh or a reboot)` when any
  `audio` key is set, and exits 0.
- `python3.12 -I -B -m ezviz_source.audiokeys enabled` (go2rtc-run): prints the comma-joined names, or nothing.
- `go2rtc-config-gen.py --ezviz-audio=<n1,n2>`: a repeated or malformed option is a usage error; in step 6,
  for a name in that set, the line is
  `"exec:%s/bin/ezviz-source %s {output} audio#killsignal=15#killtimeout=5"` (the ha-check prefix
  `"/bin/ezviz-source %s " % name` still matches); every other name's line is byte for byte today's.

- [ ] **Step 1: Failing tests:** configure-ezviz.test.sh: `CFG_EZVIZ='{"ezviz":{"cam1":{"audio":"on"}}}'` → rc 0 and
  the note; `"audio":"yes"` → rc 1 and the problem line; `"audio":true` → rc 1; unset → rc 0, no note. Generator:
  `--ezviz-audio=cam1` with cameras cam1, cam2 → cam1's line ends ` {output} audio#killsignal=15#killtimeout=5`, cam2's
  equals the `origin/main` generator's output for cam2 (run both generators on the same inputs and compare);
  `ha-check.sh`'s prefix test (`tests/hub/ha-check.test.sh`) still passes.
- [ ] **Steps 2-4: fail, implement, pass.**
- [ ] **Step 5: Mutant:** the generator writes ` audio` for every camera → the cam2 equality fails.
- [ ] **Step 6: Commit** — `feat: ezviz.<name>.audio switch, hook check and generator argument (W-25 spec 5.7, S5)`.

---

### Task 13: make-config: record args and retention (§5.8, D10, Q5 option 1)

**Files:** Modify `tests/hub/make-config.sh` (ezviz mode); Test `tests/hub/make-config.test.sh`.

- `M7C_RECORD_AUDIO` (space-separated camera names, default empty): in ezviz mode each listed camera gets
  `ffmpeg.output_args.record: preset-record-generic-audio-copy` **and** its input's
  `input_args: preset-rtsp-generic` (Task 1's gate mitigation). Every other camera gets `preset-record-generic` and
  keeps `preset-rtsp-restream`.
- `M7C_RETENTION=q5` (default unset = today's `RD` values): `record.continuous.days = 0`, `record.motion.days = 1`,
  alerts and detections as today. Any other value is a usage error.
- [ ] **Step 1: Failing tests** in make-config.test.sh (its yq-based assertions on the written config):
  - unset → both cameras `preset-record-generic` and `preset-rtsp-restream`, and `continuous.days` unchanged;
  - `M7C_RECORD_AUDIO="cam1"` → cam1 `audio-copy` + `preset-rtsp-generic`, and cam2 exactly as with the variable unset;
  - `M7C_RECORD_AUDIO="cam1 cam2" M7C_RETENTION=q5` → both `audio-copy` + `preset-rtsp-generic`,
    `continuous.days 0`, `motion.days 1`;
  - `M7C_RETENTION=x` → usage error, nothing written.
  - Mutant: the input preset left as `restream` for a listed camera → the cam1 assertion fails.
- [ ] **Steps 2-4: fail, implement, pass. Step 5: Commit** — `test(hub): make-config record audio, generic input and Q5
  retention (W-25 spec 5.8, D14)`.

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
  0x43 length from GB's `desc43.len`.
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
  - on both cameras, the input's `input_args: preset-rtsp-generic` (Task 1's gate mitigation, D14);
  - `record.continuous.days: 0` and `record.motion.days: 1` (Q5 option 1).

  Then check that detect runs at 5 fps on both cameras and that segments land. Then `sudo snap set frigate ezviz.cam1.audio=on ezviz.cam2.audio=on` (the real names), then one go2rtc
  restart: `published audio=on aac/<rate>/<ch>`, exactly 1 `login_ok` per camera, fps unchanged, detect running.
- **H3 (S7).** A new segment of each camera: ffprobe stream counts only (one AAC); a 10-minute window with no motion
  and no review item leaves no segment in storage.
- **H4 (S8, S9 «his ears»).** He listens in Frigate's live view and in HA. Before S9 the agent records HA's `go2rtc:`
  configuration, the integration's WebRTC option and the path (a), (b) or (c).
- **H5 (S10).** The 24-hour soak with sound on: W-23 S8's bounds (except 24/7 coverage), `skew_ms` within ±200 ms,
  the CPU table against the W-23 soak.
- **Rollback** is spec §15, in its order; undoing H2 also puts each camera's `input_args` back to
  `preset-rtsp-restream`.
