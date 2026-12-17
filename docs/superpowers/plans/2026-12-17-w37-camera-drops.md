# W-37 camera drops: out_idle, the end cause, system-observe — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** End a published session once nothing has reached ffmpeg for 15 s (`out_idle`), record why every
`session_end`, `net_fail` and `protocol_fail` ended (`fin`, `rst`, `tmo`, an errno name, `dev`, `other`, `ka`, `eof`),
and plug `system-observe` into the frigate app so the AppArmor flood stops.

**Architecture:** `output.Output` keeps `last_write`; `main.Helper.run`'s once-a-second tick ends the session on it
(D1-D3). `camera.cause()` walks the exception chain as Python displays it and names the deepest link it knows (D5,
D11, D12); `run()` stores it as the end's `why`, which `end()` and `gate.say` already write. One plug line in
`snapcraft.yaml`, with its README, packaging and hub-probe pins (D6, D7).

**Tech Stack:** Python 3.12 (laptop venv `tests/ezviz/venv.sh`; the snap runs 3.11), pyEzvizApi 2.0.0, go2rtc 1.9.14
and the snap's ffmpeg (the `serve-ezviz.test.sh` rig), bash + shellcheck 0.11, snapcraft.yaml.

**Spec:** `docs/superpowers/specs/2026-12-13-w37-camera-drops-design.md` (rev 2, 9c63009, approved; rev 2a, the commit
before this plan, changes only §1's facts and reading, §11 and the change log — no D changed). Read §5, §8, §9 and §10 before Task 1.

**Dry run (this plan, 2026-12-17, detached tree at a4c83ef):** every red step went red and every green step green, as written below.
T1 2/2; T2 OutIdle 5 + AudioOnGuard + the moved W-27 test + the S1 matrix (red 2 FAIL, green OK); T3 CauseTests 9 and
`test_camera` 27 OK; T4 WhyInProcess 6 red → green, EndCause 5 (1 red: the RST fake) → green, the S1 matrix rows (red,
then OK); T5 `serve-ezviz.test.sh` red 111 ok / 4 FAIL, green 115 ok / 0 FAIL, 114 checks (G: end 0.5 s after go2rtc's
i/o timeout, bytes again 69.3 s after the end; Gm ends `output_end` why `stall`); T6 green at once, mutant L1 FAILs it;
T7 red 4 FAIL → green. Whole suites: ezviz unit 635 tests OK, 0 skipped (1489 s); `serve-ezviz-audio.test.sh` 75 ok,
74 checks; `ezviz-ledger.test.sh`, `probe.test.sh` all ok; `m9-packaging.test.sh` exit 0; shellcheck 0.11 clean.
Mutants: 10 of 10 killed (A1-A3, B1-B5 by their named tests; L1; Gm by the rig). Canary over the added lines: 0 hits.

## Global Constraints

- Base: origin/main a4c83ef, or origin/main as it is when the build starts (D9). Build in
  `.worktrees/w37-build` on a new branch `feat/w37-camera-drops`; never in the main checkout.
- `OUT_IDLE_S = 15`; `NO_VIDEO_S` stays `20`; `OUTPUT_STALL_S`, `LADDER_S`, the ceiling and the policy are unchanged
  (D2, D8).
- The end of `out_idle` is `session_end` with why `out_idle` (D3). Every other new why goes on `session_end`,
  `net_fail` or `protocol_fail` only; never on `auth_fail`, `stop` or `start_timeout` (D5), except D13's P1 SIGTERM
  `net_fail`, which keeps run()'s cause.
- The why values are the closed set `fin rst tmo dev other ka eof out_idle no_video stall` plus errno names from
  `errno.errorcode`. No address, serial, login or message text in any why, ledger record or stderr line (§5.2).
- `cause()` never raises; the call site guards it once more (D11). It walks `__cause__`, else `__context__` unless
  `__suppress_context__` (D12); `_chain` and `classify` stay as they are.
- W-37's new tests go in new files: `tests/ezviz/test_helper_w37.py`, and new cases in `tests/ezviz/test_camera.py`.
  The only existing tests edited are the two that move (C1): `test_helper_w27.py`'s test 3 and the S1 matrix in
  `test_helper_s1.py` (D14). Not `test_output.py`, `test_fakecam.py` or `test_helper_w25.py`.
- The five files shared with W-25 rev 13 (D9; `git diff a4c83ef d6e23c2`): `spike/ezviz/ezviz_source/constants.py`
  (an adjacent line), `spike/ezviz/ezviz_source/main.py` and `spike/ezviz/ezviz_source/output.py` (no shared hunk),
  `tests/ezviz/fakecam.py` (both add an argument and an option), `tests/hub/ezviz-ledger.test.sh` (rev 13's `aud`
  part; W-37's two fixture lines). Keep W-37's hunks in those files small and apart from rev 13's.
- `apps.frigate.plugs` gains `system-observe`; no other app does (D6). No store request (D7).
- Suites and rigs only under `flock -w 3600 /tmp/claude-1000/chim-suites.lock`, one at a time; `/snap/bin` on PATH
  (yq, shellcheck 0.11); `TMPDIR` in the session scratchpad. The canary grep (IPv4, MAC, long hex, serial-shaped,
  secrets) finds 0 hits in every changed file before each commit.

## Review Focus

1. **A trickle that never ticks the watchdog.** `out_idle` is checked only when a packet arrives (§5.1). A camera
   that sends one packet every 9 s keeps the 10 s socket timeout away and ends 15-24 s after the last write, not at
   15 s. Expected: the session still ends `out_idle`, late by under one trickle interval. Pinned by Task 2's
   `test_sparse_packets_end_late_but_out_idle`.
2. **A SIGTERM that lands while `cause()` runs.** `signals.Terminating` is a `BaseException`; `cause()` and its call
   site catch `Exception` only, so the SIGTERM still decides the end (E4/E7/E13). Expected: the phase's SIGTERM end,
   never a swallowed signal. Pinned by Task 3's `test_cause_does_not_swallow_a_base_exception`.
3. **A chain that loops.** A library that sets `a.__cause__ = b` and `b.__context__ = a` must not hang the end.
   Expected: `cause()` returns a value from the links before the loop. Pinned by Task 3's `test_a_cyclic_chain_ends`.
4. **An errno that is not an int** (a library that raises `OSError("text", "text")`). Expected: `other`, never a
   `KeyError` or a `TypeError` out of `cause()`. Pinned by Task 3's `test_a_non_int_errno_is_other`.
5. **Audio on and a picture gap.** With audio on, audio bytes keep `last_write` fresh, so the gap ends `no_video` at
   19-24 s and never `out_idle` (D2, S4). Pinned by Task 2's `test_audio_on_picture_gap_still_ends_no_video`.

---

## File map

| file | change | task |
|---|---|---|
| `spike/ezviz/ezviz_source/output.py` | `last_write` in `__init__` and `_write` | 1 |
| `spike/ezviz/ezviz_source/constants.py` | `OUT_IDLE_S = 15` | 2 |
| `spike/ezviz/ezviz_source/main.py` | the `out_idle` check; `ka`, `eof`; the cause call site | 2, 4 |
| `spike/ezviz/ezviz_source/camera.py` | `cause()` | 3 |
| `spike/ezviz/ezviz_source/signals.py` | the `raise_cause` test hook | 4 |
| `spike/ezviz/ezviz_source/ledger.py` | docstring only | 4 |
| `tests/ezviz/test_helper_w37.py` (new) | W-37's helper tests | 1, 2, 4 |
| `tests/ezviz/test_camera.py` | `CauseTests`, and library-chain cases in `SessionTests` | 3 |
| `tests/ezviz/test_helper_w27.py` | test 3 moves to `out_idle` (C1) | 2 |
| `tests/ezviz/test_helper_s1.py` | the S1 matrix rows (C1, n6) | 2, 4 |
| `tests/ezviz/fakecam.py` | `--rst-after-s`, `--video-gap AT:LEN` | 4, 5 |
| `tests/ezviz/serve-ezviz.test.sh` | scenario G and its mutant Gm | 5 |
| `tests/hub/ezviz-ledger.test.sh` | two fixture lines | 6 |
| `snap/snapcraft.yaml`, `README.md` | the plug and its connect line | 7 |
| `tests/m9-packaging.test.sh`, `tests/hub/probe.sh`, `tests/hub/probe.test.sh`, `tests/hub/fixtures/probe-responder.sh` | the plug pins | 7 |

Commands below run from the build worktree root unless they `cd`. `PY` is `$(bash tests/ezviz/venv.sh)`. A helper
test runs as `(cd tests/ezviz && "$PY" -m unittest <module>.<Class>.<test> -v)`; every run that starts a helper, a
fake camera or go2rtc holds the suites lock:
`flock -w 3600 /tmp/claude-1000/chim-suites.lock <command>`.

---

### Task 1: `Output.last_write` (D1, D2)

**Files:**
- Modify: `spike/ezviz/ezviz_source/output.py` (`Output.__init__`, `Output._write`)
- Create: `tests/ezviz/test_helper_w37.py`

**Interfaces:**
- Produces: `Output.last_write` — `float | None`: `self._now()` at the last chunk ffmpeg's stdin accepted, video or
  audio; `None` until the first accepted chunk. Task 2 reads it.

- [ ] **Step 1: Write the failing test.** Create `tests/ezviz/test_helper_w37.py`:

```python
"""W-37: the out_idle watchdog (spec §5.1, D1-D3) and the end cause on the ledger (§5.2, D5, D11-D13)."""
import _path  # noqa: F401
import unittest

import fixtures
from ezviz_source import output

URL = "rtsp://127.0.0.1:8554/cam1"
IDR = b"\x00\x00\x00\x01\x26\x01\x80abc"           # NAL type 19 (IDR_W_RADL)
P_SLICE = b"\x00\x00\x00\x01\x02\x01\xd0abc"        # NAL type 1


class OutputLastWrite(unittest.TestCase):
    """D2: every byte ffmpeg's stdin accepts counts, video or audio."""

    def setUp(self):
        self.clock = [0.0]
        self.out = output.Output(fixtures.fake_ffmpeg(str(fixtures.tmpdir(self))), URL, mode="rtp",
                                 now=lambda: self.clock[0])
        self.addCleanup(self.out.close, 0.2)

    def test_none_until_the_first_write(self):
        self.assertIsNone(self.out.last_write)
        self.out.write_au(P_SLICE, False, 0)                 # before the first IDR nothing is written
        self.assertIsNone(self.out.last_write)

    def test_every_accepted_write_moves_it(self):
        self.clock[0] = 3.0
        self.out.write_au(IDR, True, 0)
        self.assertEqual(self.out.last_write, 3.0)
        self.clock[0] = 7.5
        self.out._write(b"\x47" + bytes(187))                # any chunk: write_audio's frames go through here too
        self.assertEqual(self.out.last_write, 7.5)


if __name__ == "__main__":
    unittest.main()
```

- [ ] **Step 2: Run it, see it fail.**
  Run: `(cd tests/ezviz && "$PY" -m unittest test_helper_w37.OutputLastWrite -v)`
  Expected: 2 errors, `AttributeError: 'Output' object has no attribute 'last_write'`.

- [ ] **Step 3: Implement.** In `Output.__init__`, next to `self._first_idr = None`:
  `self.last_write = None                               # W-37 D1: _now() at the last chunk ffmpeg accepted`.
  In `_write`, inside the loop right after `view = view[n:]`: `self.last_write = self._now()`. Nothing else.

- [ ] **Step 4: Run it, see it pass.** Same command. Expected: `Ran 2 tests`, `OK`.

- [ ] **Step 5: Commit.**

```bash
git add spike/ezviz/ezviz_source/output.py tests/ezviz/test_helper_w37.py
git commit -m "feat(ezviz): Output.last_write, the time ffmpeg last took a byte (W-37 D1, D2)"
```

---

### Task 2: the `out_idle` watchdog and the tests that move (D1-D4, S1, S4; C1)

**Files:**
- Modify: `spike/ezviz/ezviz_source/constants.py` (after `NO_VIDEO_S`)
- Modify: `spike/ezviz/ezviz_source/main.py` (`Helper.run`, the once-a-second block)
- Modify: `tests/ezviz/test_helper_w37.py` (classes `OutIdle`, `AudioOnGuard`)
- Modify: `tests/ezviz/test_helper_w27.py:98-108` (W-27 test 3 → `out_idle`)
- Modify: `tests/ezviz/test_helper_s1.py:103-107` (the S1 matrix `no_video` row → `out_idle`; an audio-on `no_video` row)

**Interfaces:**
- Consumes: `Output.last_write` (Task 1), `Output.first_idr_at` (W-34).
- Produces: `C.OUT_IDLE_S = 15`; `run()` ends with `self.why = ("session_end", "out_idle")` and returns
  `("session_end", C.EXIT_TEMP)`. The stand-ins `Clock`, `StandIn`, `Out` and `run_stand_in(...)` in
  `test_helper_w37.py`, which Task 4 reuses.

- [ ] **Step 1: Write the failing in-process tests.** Append to `test_helper_w37.py` (imports at the top of the
  file: `import time`, `from unittest import mock`, `from ezviz_source import camera, main`,
  `from ezviz_source import constants as C`):

```python
class Clock:
    """A fake monotonic clock for main.run(); replaces main's `time` module (monotonic and time)."""

    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        return self.t

    @staticmethod
    def time():
        return time.time()


class StandIn:
    """A camera session that yields one empty body (no NAL) per `dt` of fake time, `n` times, then raises `exc` or
    ends (the iterator's end)."""
    clock, n, dt, on_body, ka_failed, exc = None, 0, 0.5, None, False, None

    def __init__(self, cam, *, plan, timeout, on_login_ok, timeline=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def packets(self):
        for _ in range(self.n):
            self.clock.t += self.dt
            if self.on_body is not None:
                self.on_body(self.clock.t)
            yield b""
        if self.exc is not None:
            raise self.exc

    def keepalive_failed(self):
        return self.ka_failed


class Out:
    def __init__(self, first_idr_at=0.0, last_write=0.0):
        self.first_idr_at, self.last_write = first_idr_at, last_write

    def write_au(self, *a):
        raise AssertionError("no access unit expected")

    def published_due(self):
        return False


def run_stand_in(phase, out, n, *, dt=0.5, on_body=None, ka_failed=False, exc=None):
    """main.Helper.run() in process, against StandIn on a fake clock: (helper, run()'s result, the clock's end)."""
    clock = Clock()
    sess = type("S", (StandIn,), {"clock": clock, "n": n, "dt": dt, "ka_failed": ka_failed, "exc": exc,
                                  "on_body": staticmethod(on_body) if on_body else None})
    h = main.Helper("cam1", URL)
    h.phase, h.out = phase, out
    with mock.patch.object(camera, "CameraSession", sess), \
            mock.patch.object(camera, "build_plan", return_value=object()), \
            mock.patch.object(main, "time", clock):
        got = h.run()
    return h, got, clock.t


class OutIdle(unittest.TestCase):
    """§8 (A): with no write for 15 s after the first IDR the session ends session_end why out_idle."""

    def test_15_s_without_a_write_ends_out_idle(self):
        h, got, t = run_stand_in("P3", Out(), 100)
        self.assertEqual((got, h.why), (("session_end", C.EXIT_TEMP), ("session_end", "out_idle")))
        self.assertGreaterEqual(t, 15.0)
        self.assertLessEqual(t, 16.0)                      # the tick: once a second

    def test_14_s_without_a_write_does_not_end(self):
        h, got, t = run_stand_in("P3", Out(), 28)          # the bodies run out at 14 s
        self.assertEqual(t, 14.0)
        self.assertNotEqual(h.why, ("session_end", "out_idle"))

    def test_writes_keep_it_alive_until_no_video(self):     # audio bytes only: no AU, but last_write moves
        out = Out()
        h, got, t = run_stand_in("P3", out, 100, on_body=lambda now: setattr(out, "last_write", now))
        self.assertEqual(h.why, ("session_end", "no_video"))
        self.assertEqual(t, 20.0)

    def test_never_before_the_first_idr(self):
        h, got, t = run_stand_in("P2", Out(first_idr_at=None, last_write=0.0), 60)   # 30 s in P2
        self.assertEqual(t, 30.0)
        self.assertNotEqual(h.why, ("session_end", "out_idle"))

    def test_sparse_packets_end_late_but_out_idle(self):    # Review Focus 1: one body every 9 s
        h, got, t = run_stand_in("P3", Out(), 10, dt=9.0)
        self.assertEqual(h.why, ("session_end", "out_idle"))
        self.assertEqual(t, 18.0)                           # the first tick at or after 15 s
```

- [ ] **Step 2: Run them, see them fail.**
  Run: `(cd tests/ezviz && "$PY" -m unittest test_helper_w37.OutIdle -v)`
  Expected: `test_15_s…` and `test_sparse…` FAIL (why is `no_video` at 20.0 / None); the other three pass already
  (they pin what must not change).

- [ ] **Step 3: Implement.**
  - `constants.py`, on the line after `NO_VIDEO_S`:
    `OUT_IDLE_S = 15               # W-37 D1: go2rtc 1.9.14's read deadline for a publisher (pkg/rtsp/conn.go)`
  - `main.py`, in the once-a-second block, after the `keepalive_failed()` check and before the `no_video` check:

```python
                        if (self.out.first_idr_at is not None
                                and now - self.out.last_write >= C.OUT_IDLE_S):    # W-37 D1: nothing reached ffmpeg
                            self.why = ("session_end", "out_idle")
                            raise _SessionEnd()
```

- [ ] **Step 4: Run them, see them pass.** Same command. Expected: `Ran 5 tests`, `OK`.

- [ ] **Step 5: Write the process tests: the audio-on guard (S4), and the two tests that move (C1).**
  - Append to `test_helper_w37.py` (imports: `import subprocess`, `from fixtures import Helper, HelperCase`):

```python
class AudioOnGuard(HelperCase):
    def test_audio_on_picture_gap_still_ends_no_video(self):     # S4, D2: audio keeps last_write fresh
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
        self.assertNotIn("out_idle", h.stderr)
        self.assertEqual([r.get("why") for r in h.new() if r["ev"] == "session_end"], ["no_video"])
```

  - `test_helper_w27.py`: replace `test_no_video_in_p3_ends_session_end_no_video` (lines 98-108) with:

```python
    def test_no_video_in_p3_with_audio_off_ends_out_idle(self):  # §5 test 3, moved by W-37 C1 (D1: out_idle first)
        h = Helper(self.tmp, "cam1", ["--no-video-after-s", "8"])
        h.wait_ev("published", 30)
        end = h.wait_ev("session_end", 40)
        h.wait_exit(10)
        self.assertEqual(h.rc, 75, h.stderr)
        self.assertEqual(end.get("why"), "out_idle", h.new())
        gap = end["t"] - h.stats()["no_video_at"]           # the last AU is written one frame before no_video_at
        self.assertGreaterEqual(gap, 14.5, f"gap {gap:.2f} s")
        self.assertLessEqual(gap, 17.0, f"gap {gap:.2f} s")
        self.assertIn("ezviz-source cam1: session_end out_idle\n", h.stderr)
```

  - `test_helper_s1.py`, `test_no_marker_leaks_anywhere`: the `novideo` run's key becomes
    `runs[("session_end", "out_idle")]`, and after it add the audio-on run (`import subprocess` is already there):

```python
        tone = self.tmp / "tone.aac"
        subprocess.run([fixtures.real_ffmpeg(), "-v", "error", "-f", "lavfi", "-i", "sine=f=440:r=16000:d=10",
                        "-c:a", "aac", "-b:a", "32k", "-ac", "1", "-f", "adts", "-y", str(tone)], check=True, timeout=60)
        h = Helper(self.tmp / "novideo_a", "cam1", ["--real-shape", "--audio", str(tone), "--no-video-after-s", "8"],
                   extra_args=["audio"])
        h.wait_ev("published", 30)
        env = [Path(f"/proc/{h.ffmpeg_pid()}/environ").read_bytes()]
        h.wait_exit(45)
        runs[("session_end", "no_video")] = (h, env)
```

  The loop's stderr check `f"ezviz-source cam1: {want[0]} {want[1]}\n"` must match the audio-on line, which
  continues with ` audio frames=…`: change that one assertion to
  `self.assertRegex(h.stderr, rf"ezviz-source cam1: {want[0]} {want[1]}( audio [^\n]*)?\n")`.

- [ ] **Step 6: Run them.** Under the lock:
  `(cd tests/ezviz && "$PY" -m unittest test_helper_w37.AudioOnGuard test_helper_w27.HelperW27.test_no_video_in_p3_with_audio_off_ends_out_idle test_helper_s1.HelperS1.test_no_marker_leaks_anywhere -v)`
  Expected: `Ran 3 tests`, `OK`. (Red check for the move: on the Task 1 commit the moved W-27 test fails with
  `'no_video' != 'out_idle'` and the S1 matrix fails on its `out_idle` row; the dry run below saw both.)

- [ ] **Step 7: Commit.**

```bash
git add spike/ezviz/ezviz_source/constants.py spike/ezviz/ezviz_source/main.py tests/ezviz/test_helper_w37.py \
  tests/ezviz/test_helper_w27.py tests/ezviz/test_helper_s1.py
git commit -m "feat(ezviz): out_idle — end a published session 15 s after ffmpeg's last byte; W-27 test 3 and the S1 row move (W-37 D1-D3, C1)"
```

---

### Task 3: `camera.cause()` (D5, D11, D12)

**Files:**
- Modify: `spike/ezviz/ezviz_source/camera.py` (a new function after `classify`; `import errno`)
- Modify: `tests/ezviz/test_camera.py` (new class `CauseTests`; four new methods in `SessionTests`)

**Interfaces:**
- Produces: `camera.cause(exc: BaseException) -> str`: one of `fin`, `rst`, `tmo`, `dev`, `other`, or an
  `errno.errorcode` name. Never raises an `Exception` (a `BaseException` such as `signals.Terminating` passes).

- [ ] **Step 1: Write the failing tests.** In `test_camera.py`: add `import errno` and extend the library import to
  `from pyezvizapi.exceptions import (DeviceException, EzvizLocalSdkDeadlineExpired, EzvizLocalSdkStreamClosed,
  PyEzvizError)`. Add:

```python
def chained(*excs):
    """excs[0] from excs[1] from ... (explicit __cause__, as the library's `raise ... from err`)."""
    for outer, inner in zip(excs, excs[1:]):
        outer.__cause__ = inner
    return excs[0]


def caught(fn):
    try:
        fn()
    except BaseException as e:  # noqa: BLE001
        return e
    raise AssertionError("nothing raised")


class CauseTests(unittest.TestCase):
    """W-37 §5.2: the deepest recognized link of the chain Python would display."""

    def test_each_value(self):
        cases = {
            "fin": chained(PyEzvizError("media read failed"), EzvizLocalSdkStreamClosed("closed")),
            "rst": chained(PyEzvizError("media read failed"), ConnectionResetError(errno.ECONNRESET, "reset")),
            "tmo": chained(PyEzvizError("m"), DeviceException("offline"), TimeoutError("timed out")),
            "EHOSTUNREACH": chained(PyEzvizError("s"), OSError(errno.EHOSTUNREACH, "no route")),
            "ECONNREFUSED": ConnectionRefusedError(errno.ECONNREFUSED, "refused"),
            "ETIMEDOUT": TimeoutError(errno.ETIMEDOUT, "connect timed out"),     # an errno: not the silent-socket tmo
            "dev": chained(PyEzvizError("s"), DeviceException("d")),
            "other": PyEzvizError("interleaved frame length is invalid"),
        }
        for want, exc in cases.items():
            with self.subTest(want=want):
                self.assertEqual(camera.cause(exc), want)
        self.assertEqual(camera.cause(EzvizLocalSdkDeadlineExpired("late")), "dev")
        self.assertEqual(camera.cause(ValueError("x")), "other")

    def test_the_deepest_link_wins(self):
        self.assertEqual(camera.cause(chained(PyEzvizError("m"), DeviceException("d"), TimeoutError("t"))), "tmo")
        self.assertEqual(camera.cause(chained(EzvizLocalSdkStreamClosed("c"), ConnectionResetError(104, "r"))), "rst")

    def test_an_unsuppressed_context_is_followed(self):
        def f():
            try:
                raise ConnectionResetError(errno.ECONNRESET, "reset")
            except OSError:
                raise PyEzvizError("wrapped")                  # implicit __context__
        self.assertEqual(camera.cause(caught(f)), "rst")

    def test_a_suppressed_context_is_not_followed(self):      # D12
        def f():
            try:
                raise ConnectionResetError(errno.ECONNRESET, "reset")
            except OSError:
                raise PyEzvizError("handled") from None
        self.assertEqual(camera.cause(caught(f)), "other")

    def test_an_unnamed_errno_is_other(self):                  # D11
        self.assertEqual(camera.cause(chained(PyEzvizError("s"), OSError(9999, "odd"))), "other")

    def test_a_non_int_errno_is_other(self):                   # Review Focus 4
        self.assertEqual(camera.cause(chained(PyEzvizError("s"), OSError("text", "text"))), "other")

    def test_an_error_inside_the_walk_is_other(self):          # D11
        class Evil(PyEzvizError):
            @property
            def __cause__(self):
                raise RuntimeError("walk")
        self.assertEqual(camera.cause(Evil("e")), "other")

    def test_a_cyclic_chain_ends(self):                        # Review Focus 3
        a, b = DeviceException("d"), TimeoutError("t")
        a.__cause__, b.__cause__ = b, a
        self.assertEqual(camera.cause(a), "tmo")

    def test_cause_does_not_swallow_a_base_exception(self):    # Review Focus 2: a SIGTERM's Terminating passes
        class Term(BaseException):
            pass

        class Raising(PyEzvizError):
            @property
            def __cause__(self):
                raise Term()
        with self.assertRaises(Term):
            camera.cause(Raising("e"))
```

  And in `SessionTests` (the library's real chains, against the in-process fake):

```python
    def test_cause_of_a_camera_close_is_fin(self):
        cs = self.session(self.server(close_after_s=2).port)
        self.assertEqual(camera.cause(self.fail_of(cs)), "fin")

    def test_cause_of_a_silent_camera_is_tmo(self):
        cs = self.session(self.server(stall_after_s=2).port, timeout=1.0)
        self.assertEqual(camera.cause(self.fail_of(cs)), "tmo")

    def test_cause_of_a_refused_connect_is_econnrefused(self):
        self.assertEqual(camera.cause(self.fail_of(self.session(closed_port()))), "ECONNREFUSED")

    def test_cause_of_a_silent_login_is_tmo(self):
        cs = self.session(self.server(silent_before_challenge=True).port, timeout=1.0)
        self.assertEqual(camera.cause(self.fail_of(cs)), "tmo")
```

- [ ] **Step 2: Run them, see them fail.**
  Run: `(cd tests/ezviz && "$PY" -m unittest test_camera.CauseTests test_camera.SessionTests -v)`
  Expected: every new test errors with `AttributeError: module 'ezviz_source.camera' has no attribute 'cause'`; the
  existing `SessionTests` pass.

- [ ] **Step 3: Implement `cause(exc: BaseException) -> str` in `camera.py`**, after `classify`, with `import errno`
  at the top. The algorithm (the spec's table and D11/D12 fix it):

```python
def _shown(exc: BaseException):
    """W-37 D12: the chain as Python displays it: __cause__, else __context__ unless suppressed; each link once."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        yield exc
        exc = exc.__cause__ if exc.__cause__ is not None else (None if exc.__suppress_context__ else exc.__context__)


def _why_of(e: BaseException):
    if isinstance(e, EzvizLocalSdkStreamClosed):       # FIN; a DeviceException subclass, so first
        return "fin"
    if isinstance(e, ConnectionResetError):            # RST
        return "rst"
    if isinstance(e, TimeoutError) and e.errno is None:
        return "tmo"                                   # a socket silent for its timeout
    if isinstance(e, OSError) and e.errno is not None:
        return errno.errorcode[e.errno]                # KeyError/TypeError for an unnamed one: other, below
    if isinstance(e, DeviceException):
        return "dev"
    return None


def cause(exc: BaseException) -> str:
    """W-37 §5.2: the deepest recognized link's why. Never raises an Exception (D11): anything inside gives other."""
    try:
        why = "other"
        for e in _shown(exc):
            w = _why_of(e)
            if w is not None:
                why = w
        return why
    except Exception:                                  # noqa: BLE001 - D11
        return "other"
```

- [ ] **Step 4: Run them, see them pass.** Same command. Expected: `OK`.

- [ ] **Step 5: Commit.**

```bash
git add spike/ezviz/ezviz_source/camera.py tests/ezviz/test_camera.py
git commit -m "feat(ezviz): camera.cause — the deepest recognized link of the displayed chain; never raises (W-37 D5, D11, D12)"
```

---

### Task 4: the why on the ledger: the call site, `ka`, `eof`, D13; the fake camera's RST (D5, D11, D13; S2)

**Files:**
- Modify: `spike/ezviz/ezviz_source/main.py` (`Helper.run`)
- Modify: `spike/ezviz/ezviz_source/signals.py` (`hook`: `raise_cause`)
- Modify: `spike/ezviz/ezviz_source/ledger.py` (docstring, line 4)
- Modify: `tests/ezviz/fakecam.py` (`--rst-after-s`)
- Modify: `tests/ezviz/test_helper_w37.py` (classes `WhyInProcess`, `EndCause`)
- Modify: `tests/ezviz/test_helper_s1.py` (S1 matrix rows: `net_fail` + errno, `session_end` + `fin`, + `tmo`)

**Interfaces:**
- Consumes: `camera.cause` (Task 3); `run_stand_in`, `Out` (Task 2).
- Produces: `run()` sets `self.why = (cls, cause)` for `cls` in `net_fail`, `session_end`, `protocol_fail` after
  `classify`; `("session_end", "ka")` on a keepalive failure; `("session_end", "eof")` at the iterator's end.
  `fakecam.Server(rst_after_s=…)` / `--rst-after-s S`: the media socket is reset (SO_LINGER 0) S seconds into
  media. Signals hook `raise_cause` raises `RuntimeError` (inert unless `EZVIZ_TEST_HOOKS` names it).

- [ ] **Step 1: Write the failing in-process tests.** Append to `test_helper_w37.py` (imports: `import errno`,
  `from pyezvizapi.exceptions import DeviceException, PyEzvizError`):

```python
class WhyInProcess(unittest.TestCase):
    """§5.2: run()'s why for each end it classifies, and for keepalive failure and the iterator's end."""

    def test_keepalive_failure_is_ka(self):
        h, got, _ = run_stand_in("P3", Out(), 10, ka_failed=True)
        self.assertEqual((got, h.why), (("session_end", C.EXIT_TEMP), ("session_end", "ka")))

    def test_the_iterator_end_is_eof(self):
        h, got, _ = run_stand_in("P3", Out(), 4)
        self.assertEqual((got, h.why), (("session_end", C.EXIT_TEMP), ("session_end", "eof")))

    def test_classified_ends_carry_the_cause(self):
        tmo = DeviceException("offline")
        tmo.__cause__ = TimeoutError("timed out")
        cases = [("P3", tmo, ("session_end", "tmo")),
                 ("P1", OSError(errno.EHOSTUNREACH, "no route"), ("net_fail", "EHOSTUNREACH")),
                 ("P3", PyEzvizError("interleaved frame length is invalid"), ("protocol_fail", "other"))]
        for phase, exc, want in cases:
            with self.subTest(want=want):
                h, got, _ = run_stand_in(phase, Out() if phase != "P1" else None, 0, exc=exc)
                self.assertEqual((got[0], h.why), (want[0], want))

    def test_auth_fail_carries_no_why(self):                     # D5
        h, got, _ = run_stand_in("P1", None, 0, exc=PyEzvizError(camera.LOGIN_FAILED))
        self.assertEqual((got, h.why), (("auth_fail", C.EXIT_AUTH), None))

    def test_a_raising_cause_gives_other(self):                  # D11, the call site's own guard
        with mock.patch.object(camera, "cause", side_effect=RuntimeError("boom")):
            h, got, _ = run_stand_in("P3", Out(), 0, exc=DeviceException("d"))
        self.assertEqual(h.why, ("session_end", "other"))
```

- [ ] **Step 2: Run them, see them fail.**
  Run: `(cd tests/ezviz && "$PY" -m unittest test_helper_w37.WhyInProcess -v)`
  Expected: `ka`, `eof`, `classified…` and `raising…` FAIL (`h.why` is None); `auth_fail` passes.

- [ ] **Step 3: Implement in `main.py` `run()`.**
  - Before `raise _SessionEnd()` under `if self.sess.keepalive_failed():` → `self.why = ("session_end", "ka")`.
  - Before the final `raise _SessionEnd()  # the packet iterator ended` → `self.why = ("session_end", "eof")`.
  - In `except Exception as e:`, replace the last two lines with:

```python
            cls = camera.classify(e, logged_in=self.phase != "P1")       # P3: E2/E3 before, E8/E10/E14/E16 after
            if cls in ("net_fail", "session_end", "protocol_fail"):      # W-37 D5: not auth_fail
                try:
                    signals.hook("raise_cause")                          # W-37 D11 test
                    self.why = (cls, camera.cause(e))
                except Exception:                                        # noqa: BLE001 - D11: the end is written anyway
                    self.why = (cls, "other")
            return cls, (C.EXIT_AUTH if cls == "auth_fail" else C.EXIT_TEMP)
```

  - `signals.py` `hook`: `if name in ("raise_st", "raise_cause"):` (the W-34 line), raising as it does.
  - `ledger.py` docstring, lines 3-6: `"why" on an end a watchdog chose (W-27 D5), or the end's cause (W-37),` and
    reflow the paragraph so no line passes 120 columns.

- [ ] **Step 4: Run them, see them pass.** Same command. Expected: `Ran 5 tests`, `OK`.

- [ ] **Step 5: Write the failing process tests (the fake camera's three spike cases, D11 in a real process, D13).**
  Append to `test_helper_w37.py` (import `fixtures.plain`, `fixtures.evs`):

```python
class EndCause(HelperCase):
    def end_of(self, fake_args, **kw):
        h = Helper(self.tmp, "cam1", fake_args, **kw)
        h.wait_ev("published", 30)
        h.wait_exit(45)
        return h, fixtures.plain(h.new())[-1]

    def test_a_camera_close_is_fin(self):
        h, end = self.end_of(["--close-after-s", "8"])
        self.assertEqual((h.rc, end["ev"], end.get("why")), (75, "session_end", "fin"), h.new())
        self.assertIn("ezviz-source cam1: session_end fin\n", h.stderr)

    def test_a_camera_reset_is_rst(self):
        h, end = self.end_of(["--rst-after-s", "8"])
        self.assertEqual((h.rc, end["ev"], end.get("why")), (75, "session_end", "rst"), h.new())
        self.assertIn("ezviz-source cam1: session_end rst\n", h.stderr)

    def test_a_silent_camera_is_tmo(self):
        h, end = self.end_of(["--stall-after-s", "8"])
        self.assertEqual((h.rc, end["ev"], end.get("why")), (75, "session_end", "tmo"), h.new())
        self.assertIn("ezviz-source cam1: session_end tmo\n", h.stderr)

    def test_a_raising_cause_still_writes_the_end_and_logs_out(self):     # D11 in the real process
        h, end = self.end_of(["--close-after-s", "8"], hooks="raise_cause")
        self.assertEqual((h.rc, end["ev"], end.get("why")), (75, "session_end", "other"), h.new())
        self.assertEqual(fixtures.evs(h.new(), logout=True)[-1], "logout")
        self.assertNotIn("Traceback", h.stderr)
        self.assertIn("ezviz-source cam1: session_end other\n", h.stderr)

    def test_sigterm_in_p1_keeps_the_net_fail_cause(self):                # D13
        h = Helper(self.tmp, "cam1", None, hooks="pause_close")             # a closed port: net_fail
        h.wait_stderr("exception", 30)            # run() classified net_fail; finish() pauses 1 s in _close()
        h.term()
        h.wait_exit(10)
        self.assertEqual(h.rc, 0, h.stderr)
        end = fixtures.plain(h.new())[-1]
        self.assertEqual((end["ev"], end.get("why")), ("net_fail", "ECONNREFUSED"), h.new())
        self.assertIn("ezviz-source cam1: net_fail ECONNREFUSED\n", h.stderr)
```

- [ ] **Step 6: Run them, see `rst` fail.** Under the lock:
  `(cd tests/ezviz && "$PY" -m unittest test_helper_w37.EndCause -v)`
  Expected: `test_a_camera_reset_is_rst` FAILs with `AssertionError: fake camera did not start: usage: fakecam.py …`
  (the fake camera exits 2 on the unknown option); the other four pass.

- [ ] **Step 7: Implement `--rst-after-s` in `fakecam.py`.** `import struct`. `Server.__init__` gains the keyword
  `rst_after_s=None` (after `stall_after_s`) and stores it; `parse_args` gains
  `ap.add_argument("--rst-after-s", type=float, help="W-37: reset the media socket (SO_LINGER 0) after S s")`, and
  `main()` passes `rst_after_s=a.rst_after_s`. In `_send_media`, after the `stall_after_s` check:

```python
                if self.rst_after_s is not None and elapsed >= self.rst_after_s:      # W-37: an RST, not a FIN
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                    sock.shutdown(socket.SHUT_RD)    # wakes _media's read; _conn's close() then sends the RST
                    return
```

- [ ] **Step 8: Run them, see them pass.** Same command. Expected: `Ran 5 tests`, `OK`.

- [ ] **Step 9: Move the S1 matrix rows (n6).** In `test_no_marker_leaks_anywhere`: the `net` run's key becomes
  `("net_fail", "ECONNREFUSED")`; the `send` run's key becomes `("session_end", "fin")`; and after it add:

```python
        h = Helper(self.tmp / "tmo", "cam1", ["--stall-after-s", "1"])
        h.wait_ev("login_ok", 30)
        env = [Path(f"/proc/{h.ffmpeg_pid()}/environ").read_bytes()]
        h.wait_exit(45)
        runs[("session_end", "tmo")] = (h, env)
```

  Run under the lock: `(cd tests/ezviz && "$PY" -m unittest test_helper_s1.HelperS1.test_no_marker_leaks_anywhere -v)`
  Expected: `OK` (on the Task 3 commit this test fails on its `("net_fail", None)` row: the why is now there).

- [ ] **Step 10: Commit.**

```bash
git add spike/ezviz/ezviz_source/main.py spike/ezviz/ezviz_source/signals.py spike/ezviz/ezviz_source/ledger.py \
  tests/ezviz/fakecam.py tests/ezviz/test_helper_w37.py tests/ezviz/test_helper_s1.py
git commit -m "feat(ezviz): the end cause on the ledger — fin/rst/tmo/errno/dev/other, ka, eof; the fake camera's RST (W-37 D5, D11, D13)"
```

---

### Task 5: the laptop e2e — a 17 s video gap through go2rtc (S3)

**Files:**
- Modify: `tests/ezviz/fakecam.py` (`--video-gap AT:LEN`)
- Modify: `tests/ezviz/serve-ezviz.test.sh` (header lines, `lq tod`, `mkenv` mutation `out_idle_20`, `scen_G`, the
  run list, `EXPECTED`)

**Interfaces:**
- Consumes: Task 2's `out_idle`; the rig's existing `mkenv`, `start_fake`, `start_g2r`, `glog`, `iot`, `brecv`,
  `lq`, `check`, `stop_group`.
- Produces: `fakecam.Server(video_gap=(at, len))` / `--video-gap AT:LEN`: on media session 1 only, from AT s for
  LEN s, only the PT-104 audio-like frame is sent (audio-off path, `_send_media`); then video again.

- [ ] **Step 1: Write the scenario (the failing test).** In `serve-ezviz.test.sh`:
  - Header: one line after the W-34 paragraph: `# W-37 (spec §8, S3): G is a 17 s video gap (--video-gap 25:17,
    audio off): session_end why out_idle within 2 s of go2rtc's i/o timeout, one more login, bytes again within 90 s;
    Gm runs a private package with OUT_IDLE_S = 20 and must take the §3 path (output_end why stall).`
  - `lq.py`, after the `why` command:

```python
elif cmd == "tod":          # tod LEDGER EV SINCE: the local time of day (s) of the first EV at or after SINCE (W-37)
    import datetime
    t = next((r["t"] for r in recs(path) if r["ev"] == args[0] and r["t"] >= float(args[1])), None)
    d = None if t is None else datetime.datetime.fromtimestamp(t)
    print("" if d is None else "%.3f" % (d.hour * 3600 + d.minute * 60 + d.second + d.microsecond / 1e6))
```

  - `mkenv`: the `no_stall_deadline` block also serves `out_idle_20`. Its condition becomes
    `if [ "$mut" = no_stall_deadline ] || [ "$mut" = out_idle_20 ]; then`; its `sed` line becomes

```bash
    if [ "$mut" = no_stall_deadline ]; then sed -i '/# D2 deadline$/s/if left <= 0:/if False:/' "$E/pkg/ezviz_source/output.py"
    else sed -i 's/^OUT_IDLE_S = 15 /OUT_IDLE_S = 20 /' "$E/pkg/ezviz_source/constants.py"; fi
```

    and its package check becomes one of two:

```bash
    if [ "$mut" = no_stall_deadline ]; then
      check "$1: private helper package = the real one with only the D2 deadline check disabled, no file added or removed (12m)" "2 1 0" \
        "$(diff -r spike/ezviz/ezviz_source "$E/pkg/ezviz_source" | grep -c '^[<>]') $(diff -r spike/ezviz/ezviz_source "$E/pkg/ezviz_source" | grep -c '^> *if False: *# D2 deadline$') $(diff -r spike/ezviz/ezviz_source "$E/pkg/ezviz_source" | grep -c '^Only in ')"
    else
      check "$1: private helper package = the real one with only OUT_IDLE_S = 20, no file added or removed (Gm)" "2 1 0" \
        "$(diff -r spike/ezviz/ezviz_source "$E/pkg/ezviz_source" | grep -c '^[<>]') $(diff -r spike/ezviz/ezviz_source "$E/pkg/ezviz_source" | grep -c '^> OUT_IDLE_S = 20 ') $(diff -r spike/ezviz/ezviz_source "$E/pkg/ezviz_source" | grep -c '^Only in ')"
    fi
```

  - A new scenario after `scen_12`:

```bash
# ---------------------------------------------------------------- W-37: a 17 s video gap, audio off (spec §3, §8, S3)
tod() { awk -F'[:.]' '{ printf "%.3f\n", $1 * 3600 + $2 * 60 + $3 + $4 / 1000 }'; }   # HH:MM:SS.mmm -> s of the day
scen_G() {
  local id=$1 mut=$2 E=$T/$1 L pg ts l0 l1 iotn ti te dt tend why evs2 b1 b2 tb pred info left lf
  mkenv "$id" "$mut"; L=$(ledger "$E" cam1); start_fake "$E" cam1 --video-gap 25:17
  ts=$(now); pg=$(start_g2r "$E" 1 "http://127.0.0.1:$(cat "$E/pa")")
  wait_until 60 has_ev "$E" cam1 published; l0=$(st "$E" cam1 logins_ok)
  if [ "$mut" = none ]; then
    wait_until 90 has_ev "$E" cam1 session_end "$ts"; wait_until 20 iot_seen "$E"
    tend=$(lq first "$L" session_end "$ts"); why=$(lq why "$L" session_end "$ts")
    ti=$(glog "$E" | grep -m1 'i/o timeout' | cut -c1-12 | tod); te=$(lq tod "$L" session_end "$ts"); dt=$(sub "$te" "$ti")
    check "G (W-37 S3): session_end why out_idle within 2 s of go2rtc's i/o timeout [why=$why end-timeout=$dt s]" \
      "out_idle 1" "$why $(awk -v d="$dt" 'BEGIN { print (d != "" && d >= -2 && d <= 2) ? 1 : 0 }')"
    wait_until 120 has_ev "$E" cam1 published "$tend"
    sleep 2; b1=$(brecv "$E" cam1); sleep 1; b2=$(brecv "$E" cam1); tb=$(now)
    l1=$(st "$E" cam1 logins_ok); iotn=$(iot "$E"); evs2=$(lq evs "$L" "$ts")
    info="ledger: $evs2; logins $l0 -> $l1; i/o timeouts=$iotn; bytes_recv $b1 -> $b2 at +$(sub "$tb" "$tend") s after the end"
    check "G: exactly one i/o timeout and exactly one more login [$info]" "1 1" "$iotn $((l1 - l0))"
    check "G: bytes flow again within 90 s of the end [$info]" 1 "$([ "${b2:-0}" -gt "${b1:-0}" ] && le "$(sub "$tb" "$tend")" 90 || echo 0)"
    echo "evidence - G: $info"
  else
    wait_until 240 has_ev "$E" cam1 output_end "$ts"
    why=$(lq why "$L" output_end "$ts"); evs2=$(lq evs "$L" "$ts")
    pred=$([ "$(lq why "$L" session_end "$ts")" = out_idle ] && echo 1 || echo 0)
    check "Gm (W-37 mutant, OUT_IDLE_S = 20): G's out_idle verdict is FAIL; the §3 path, output_end why stall [ledger: $evs2]" \
      "0 stall" "$pred $why"
  fi
  left=$(stop_group "$pg"); lf=$(stop_group "$(cat "$E/pg.fake.cam1")")
  check "$id: teardown, groups empty" "0 0" "$left $lf"
}
```

  - The run list: start `scen_G G none > "$T/out.G" 2>&1 & PG=$!` and `scen_G Gm out_idle_20 > "$T/out.Gm" 2>&1 &
    PGM=$!` in the first wave, add `"$PG" "$PGM"` to its `wait`, and `G Gm` to the `for s in …; do cat` list after `12m`.
  - `EXPECTED=103` becomes `EXPECTED=114`, with a comment line: `# W-37 adds 11: G 6 (mkenv 2, out_idle end, timeout
    and login, bytes, teardown), Gm 5 (mkenv 2, package diff, verdict, teardown).`

- [ ] **Step 2: Run it, see G fail.** Under the lock: `bash tests/ezviz/serve-ezviz.test.sh 2>&1 | tee "$TMPDIR/s3.red"`
  Expected: 4 FAIL — G's three checks and Gm's verdict (the fake camera exits 2 on `--video-gap`, so cam1 never
  publishes); the other 111 checks pass, `check count: all 114 checks ran`, the run ends `FAILURES`, rc 1.

- [ ] **Step 3: Implement `--video-gap` in `fakecam.py`.** `Server.__init__` gains `video_gap=None` (stored as
  `tuple(video_gap) if video_gap else None`); `parse_args`:
  `ap.add_argument("--video-gap", type=hold, metavar="AT:LEN", help="W-37: on media session 1, from AT s for LEN s only the PT-104 frame (audio off)")`
  (the `hold` parser already reads `AT:LEN`); `main()` passes `video_gap=a.video_gap`. In `_send_media`, before the
  `no_video_after_s` check:

```python
                g = self.video_gap
                if g is not None and n == 1 and g[0] <= elapsed < g[0] + g[1]:     # W-37: a gap, then video again
                    sock.sendall(media_frame(k, k * 320, True, b"\xd5" * 160, pt=104))   # audio-like only
                    k += 1
                    self._stop.wait(max(0.0, t0 + k / self.fps - time.monotonic()))
                    continue
```

- [ ] **Step 4: Run it, see it pass.** Same command. Expected: `serve-ezviz.test: 115 ok, 0 FAIL`, `all ok`, `check count: all
  114 checks ran`; G's evidence line shows the end within 2 s of the timeout and bytes within 90 s (dry run: 0.5 s and
  69.3 s); Gm's ledger ends `output_end`, why `stall`.

- [ ] **Step 5: shellcheck 0.11** (CI's version; `/snap/bin/shellcheck` is 0.9; on the laptop 0.11 is
  `~/.cache/frigate-w23/shellcheck011/bin/shellcheck`): `$SC --severity=warning -x -e SC2148,SC2034,SC2164
  tests/ezviz/serve-ezviz.test.sh`. Expected: no output, exit 0.

- [ ] **Step 6: Commit.**

```bash
git add tests/ezviz/fakecam.py tests/ezviz/serve-ezviz.test.sh
git commit -m "test(ezviz): laptop e2e — a 17 s video gap ends out_idle at go2rtc's timeout; mutant Gm takes the stall path (W-37 S3)"
```

---

### Task 6: the hub ledger tool counts the new whys (§5.2, S6)

**Files:**
- Modify: `tests/hub/ezviz-ledger.test.sh` (after the `w2` check, line 85)

- [ ] **Step 1: Write the test.** After the `w2` check:

```bash
# W-37 §5.2: a cause why counts as <ev>+<why> like a watchdog's (W-27 D8, unchanged in ezviz-ledger.sh)
PRE="{ L 0 attempt; LW 4 net_fail '\"EHOSTUNREACH\"'; L 100 attempt; L 102 login_ok; L 109 published; LW 900 session_end '\"tmo\"'; } > $S/cam1.ledger" run w3 --
check "a cause why counts: net_fail+EHOSTUNREACH and session_end+tmo (W-37)" "0 1" "$(rc w3) $(O w3 | grep -c 'ends=net_fail+EHOSTUNREACH:1,session_end+tmo:1 ')"
```

- [ ] **Step 2: Run it.** `bash tests/hub/ezviz-ledger.test.sh` → `ezviz-ledger.test: all ok`. It passes at once:
  `ezviz-ledger.sh` already counts any string why (W-27 D8); this test pins that for W-37's values. Its red proof is
  a mutant: drop `isinstance(r.get("why"), str)`'s branch in a scratch copy of `ezviz-ledger.sh`
  (`+ ("+" + r["why"] ...)` → `+ ""`), run the test against it, see this check FAIL; then discard the copy.

- [ ] **Step 3: Commit.**

```bash
git add tests/hub/ezviz-ledger.test.sh
git commit -m "test(hub): the ledger tool counts W-37's cause whys (net_fail+EHOSTUNREACH, session_end+tmo)"
```

---

### Task 7: the `system-observe` plug (D6, D7; S5)

**Files:**
- Modify: `snap/snapcraft.yaml:143` (`apps.frigate.plugs`, and the comment above it)
- Modify: `README.md:38-55` (the connect list and its bullets)
- Modify: `tests/m9-packaging.test.sh:140`
- Modify: `tests/hub/probe.sh:84-89`, `tests/hub/probe.test.sh:29,63`, `tests/hub/fixtures/probe-responder.sh:34`

- [ ] **Step 1: Move the pins (the failing tests).**
  - `tests/m9-packaging.test.sh:140` becomes:
    `t "S2: frigate app plugs: D24 added none; W-37 added system-observe (D6)" bash -c "app frigate | grep -qx '    plugs: \[network, network-bind, opengl, shm-private, mount-observe, raw-usb, hardware-observe, system-observe\]'"`
  - `tests/hub/probe.test.sh:29`: the PASS line reads
    `PASS: V5 plugs: raw-usb hardware-observe mount-observe shm-private system-observe connected`; after line 63 add:
    `run f2b P_UNCON=system-observe --` and
    `check "system-observe unconnected: exit 1" 1 "$(rc f2b)"; has "plug FAIL names system-observe" "FAIL: V5 plugs: not connected: system-observe" "$(RES f2b)"`.
  - `tests/hub/fixtures/probe-responder.sh:34`: `for p in hardware-observe mount-observe raw-usb shm-private system-observe; do`.

- [ ] **Step 2: Run them, see them fail.**
  `bash tests/m9-packaging.test.sh 2>&1 | grep -E 'plugs|FAIL'` → the plug check FAILs.
  `bash tests/hub/probe.test.sh 2>&1 | grep FAIL` → `plugs PASS`, `system-observe unconnected: exit 1` and `plug FAIL
  names system-observe` FAIL (probe.sh does not check it yet); `probe.test: FAILURES`.

- [ ] **Step 3: Implement.**
  - `snap/snapcraft.yaml:143`: `    plugs: [network, network-bind, opengl, shm-private, mount-observe, raw-usb, hardware-observe, system-observe]`,
    with two comment lines above it:
    `# W-37 D6: system-observe grants psutil's ptrace(read) and /proc/*/cmdline, ending the AppArmor DENIED flood` /
    `# (92 % of the hub's journal in a spell window). Manual connect (D7).`
  - `tests/hub/probe.sh:84`: `for p in raw-usb hardware-observe mount-observe shm-private system-observe; do`, and the
    PASS text at line 88 names it: `"V5 plugs: raw-usb hardware-observe mount-observe shm-private system-observe connected"`.
  - `README.md`: after `sudo snap connect frigate:mount-observe` add `sudo snap connect frigate:system-observe`, and a
    bullet after the `shm-private and mount-observe` one:
    `- \`system-observe\` — lets the \`frigate\` daemon read other processes' names and CPU use (psutil). Without it
      every stats scan is denied and logged, which floods the journal. With it, Frigate's System page and
      \`/api/stats\` also list host processes whose command line contains \`ffmpeg\`, \`go2rtc\`, \`frigate.\` or
      \`python3\`, with their arguments.`

- [ ] **Step 4: Run them, see them pass.** Both commands: no FAIL; `probe.test.sh` ends all ok;
  `m9-packaging.test.sh` exits 0. `$SC --severity=warning -x tests/hub/probe.sh tests/hub/probe.test.sh
  tests/hub/fixtures/probe-responder.sh tests/hub/ezviz-ledger.test.sh tests/m9-packaging.test.sh` (shellcheck 0.11,
  Task 5) → no output.

- [ ] **Step 5: Commit.**

```bash
git add snap/snapcraft.yaml README.md tests/m9-packaging.test.sh tests/hub/probe.sh tests/hub/probe.test.sh \
  tests/hub/fixtures/probe-responder.sh
git commit -m "feat(snap): plug system-observe into the frigate app — ends the AppArmor flood; README, packaging and probe pins (W-37 D6, D7)"
```

---

### Task 8: the whole suites, the mutants, the canary (S1-S6)

**Files:** none changed unless a step finds a fault.

- [ ] **Step 1: The ezviz unit suite.** Under the lock:
  `"$PY" -m unittest discover -s tests/ezviz -p 'test_*.py' -v 2>&1 | tail -n 3` → `Ran N tests`, `OK`, no skip.
- [ ] **Step 2: The rigs, one at a time, under the lock.** `bash tests/ezviz/serve-ezviz.test.sh` (all ok, 114),
  `bash tests/ezviz/serve-ezviz-audio.test.sh` (all ok), `bash tests/hub/ezviz-ledger.test.sh`,
  `bash tests/hub/probe.test.sh`, `bash tests/m9-packaging.test.sh` (each all ok / exit 0).
- [ ] **Step 3: The mutants (S1, S2), each in a scratch copy of the tree, each run must FAIL.** Apply one with `sed`,
  run its named tests, record FAIL, `git checkout -- .`:

| id | mutation (file: change) | tests that must fail |
|---|---|---|
| A1 | `constants.py`: `OUT_IDLE_S = 15` → `20` | `test_helper_w37.OutIdle`, `test_helper_w27…out_idle` (and Gm in S3) |
| A2 | `main.py`: drop `self.out.first_idr_at is not None and` | `OutIdle.test_never_before_the_first_idr` |
| A3 | `output.py`: `last_write` set in `write_au` after `self._write(au)`, not in `_write` | `OutputLastWrite.test_every_accepted_write_moves_it`, `AudioOnGuard` |
| B1 | `camera.py`: `return w` at the first recognized link (shallowest wins) | `CauseTests.test_the_deepest_link_wins`, `test_each_value` (tmo) |
| B2 | `main.py`: `("session_end", "protocol_fail")` (no why on net_fail) | `WhyInProcess.test_classified_ends_carry_the_cause`, `EndCause.test_sigterm_in_p1…`, the S1 matrix |
| B3 | `camera.py` `_shown`: always `exc.__cause__ or exc.__context__` | `CauseTests.test_a_suppressed_context_is_not_followed` |
| B4 | `camera.py` `cause`: no `try`/`except` | `CauseTests.test_an_unnamed_errno_is_other`, `…non_int…`, `…inside_the_walk…` |
| B5 | `main.py`: the call site without its `try`/`except` | `WhyInProcess.test_a_raising_cause_gives_other`, `EndCause.test_a_raising_cause…` |
| L1 | `tests/hub/ezviz-ledger.sh`: count `r["ev"]` without its why | `ezviz-ledger.test.sh` "a cause why counts…" (Task 6) |
| Gm | `OUT_IDLE_S = 20` in a private package (in the rig itself) | scenario Gm's verdict: the §3 path, not `out_idle` (Task 5) |

- [ ] **Step 4: The canary grep** over every changed file (`git diff --name-only origin/main...HEAD`): IPv4, MAC, 16+
  hex, serial-shaped tokens, secret words. Expected: 0 hits.
- [ ] **Step 5: Record** the counts (tests, checks, mutants killed) in the hand-off note; nothing to commit if no
  fault was found.

---

## Acceptance steps (the spec's §9) and where each is proven

| step | proven by |
|---|---|
| S1 | Task 2 (`OutIdle`, the moved W-27 test 3, the S1 matrix `out_idle` row), Task 8 mutants A1-A3 |
| S2 | Task 3 (`CauseTests`, the library chains), Task 4 (`WhyInProcess`, `EndCause`, the S1 matrix rows), Task 8 mutants B1-B5; `stop` carries no why: `test_helper_w27`'s two SIGTERM tests, unchanged |
| S3 | Task 5 (scenario G, mutant Gm) |
| S4 | Task 2 (`AudioOnGuard`), Task 8 mutant A3 |
| S5 | Task 7 |
| S6 | Task 8 steps 1, 2, 4 |
| S7 | the controller on the hub after his go (deploy, connect, probe; §5.3) — not a build task |
| S8 | the controller on the hub after the first evening spell — not a build task |

## Decisions and where each lands

D1 Task 2 · D2 Tasks 1, 2 (AudioOnGuard) · D3 Task 2 · D4 no code (the ladder is unchanged; S8 counts it) · D5 Tasks
3, 4 · D6 Task 7 · D7 Task 7 (README) and S7 (the controller) · D8 no code (`policy.py` untouched; the dry run diffs it)
· D9 Global Constraints (base, the five shared files) · D10 no code · D11 Tasks 3, 4 · D12 Task 3 · D13 Task 4
(`test_sigterm_in_p1_keeps_the_net_fail_cause`) · D14 Global Constraints, the file map · D15 no code.
