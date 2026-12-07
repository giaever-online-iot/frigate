# W-27 Hub helper stall recovery + three hub-tool fixes — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The camera helper ends a session whose output or video has stalled, through its normal end path, so go2rtc's next re-dial recovers the camera within minutes; `coverage.sh`, `power-check.sh` and the tests' `real_ffmpeg()` give right answers on the inputs that broke them.

**Architecture:** Two watchdogs in the helper (a no-progress deadline on the write into ffmpeg's stdin, an access-unit deadline in P3), each ending the session as an existing T-END class plus a `why` field; nothing else in the budget, latch or ledger format changes. The three tool fixes are local to their scripts and their fakes.

**Tech Stack:** Python 3.12 (helper, its venv from the hash lock), bash test harnesses, go2rtc 1.9.14 and ffmpeg 8.1.1 from the local amd64 snap file (end-to-end only).

**Spec:** `docs/superpowers/specs/2026-12-06-hub-helper-stall-design.md` (approved at ff019e1). Section and decision numbers (§5 test N, D1-D12) below are the spec's.

**Revision 2** (after the plan review A3 of 842eabf): B1 the fake's pipe shrink is done before any write and fails loudly; B2 no mutant passes a huge timeout to `poll()` (the "no deadline" mutants disable the deadline check instead); B3 every `sed` mutant is in address form on a marker comment; S1 a SIGTERM after the stall is classified; S2 Task 9 measures the fill and derives its waits; S3 every mutant proves it applied; nits N1-N5. Each change is marked "(plan rev 2, Bn/Sn/Nn)".

## Global Constraints

- `OUTPUT_STALL_S = 20` and `NO_VIDEO_S = 20` in `spike/ezviz/ezviz_source/constants.py`; no environment switch (D6).
- Ledger: a stall is `{"ev": "output_end", "why": "stall"}`, video starvation `{"ev": "session_end", "why": "no_video"}`; no new end class; `END_EVENTS` and `policy.py` unchanged (D5).
- The helper's end line is `ezviz-source <name>: output_end stall` / `ezviz-source <name>: session_end no_video` (D7).
- No go2rtc change, no ffmpeg argv change (D1, D2).
- No secrets, camera addresses, camera codes, names or hostnames in the repo (public). Fixture markers only (`fixtures.CANARIES`, `QZFAKECODEA`, `TESTCAM-0001`).
- Every new assertion has a named mutant and a command that shows it red (D12). A mutant is applied to the working tree, run, observed red, and reverted with `git checkout -- <file>` before the next step; mutants are never committed.
- (plan rev 2, S3) **Stage before mutating.** Mutant steps come before their task's commit, so first `git add` the task's files (the commit step's list): then `git diff -- <file>` shows the mutant alone, and `git checkout -- <file>` restores the staged implementation, not the last commit (in rev 1 it would have erased the uncommitted implementation).
- (plan rev 2, S3) **A mutant must prove it applied before its result is read.** Apply every mutant as `<command> && ! git diff --quiet -- <file> || { echo "MUTANT NOT APPLIED"; exit 1; }` and report `git diff -U0 -- <file>` (exactly the named line(s) changed) beside the red output. A mutant that changes nothing is a STOP, never a "survivor". The `sed` mutants below are in address form, anchored on a marker comment the implementation step writes (`# D2 deadline`, `(N2)`, `# W-27 D2 stall`, `# W-27 D3`, `# W-27 D10: a new boot, whole`), so they do not depend on indentation; keep those markers verbatim.
- (plan rev 2, B2) No mutant puts a huge number into a timeout: `select.poll().poll(ms)` raises `OverflowError` above INT_MAX ms (about 24.8 days; measured: 10**12 ms raises, 3.6e6 ms and a negative timeout block). The "no deadline" mutants disable the deadline check, so `poll()` gets a negative timeout and blocks forever, as the pre-W-27 blocking write did.
- Work only in `<repo>/.worktrees/w27-build` (Task 0). Never in the spec worktree or the main checkout.
- Environment for every command below (Task 0 Step 3 defines it): `W23_VENV=$HOME/.cache/frigate-w23/venv-w27-build`, `PATH=/snap/bin:$PATH` (yq lives only there), `PY=$(bash tests/ezviz/venv.sh)`. Heavy suites (anything over ~60 s, anything that unsquashes the snap file or starts go2rtc) run under `flock -w 3600 /tmp/claude-1000/chim-suites.lock`.

## Review Focus

1. **SIGTERM while the helper waits in `poll()` for a full pipe** (go2rtc stops the stream during a stall), **or after the stall was classified but before its record** (plan rev 2, S1): the end must be the phase's SIGTERM record (`stop` in P3) with no `why`, within the 5 s kill budget. Tests: Task 5 `test_sigterm_during_a_stall_is_stop_without_why` and `test_sigterm_after_the_stall_is_classified_is_stop_without_why`.
2. **ffmpeg dies while the helper waits in `poll()`**: that is `output_end` without `why` (an exit, not a stall), seen at once, not after 20 s. Test: Task 4 `test_reader_exit_during_wait_is_ffmpeg_exited_not_stall`.
3. **The no-video watchdog must not fire early**: the end comes no sooner than 19 s after the last video. Test: Task 6 asserts the lower bound.
4. **`journalctl --list-boots` fails on the hub** (an older systemd, a permission): INCONCLUSIVE exit 4, never a PASS with 0 boots. Test: Task 3 case `pl`.
5. **A hand-edited ledger whose `why` is not a string**: `ezviz-ledger.sh` must count it as the plain class, not crash. Test: Task 8 case `w2`.

## File map

| File | Change | Task |
|---|---|---|
| `tests/ezviz/fixtures.py` | `real_ffmpeg()` moved here (atexit cleanup, re-check) | 1 |
| `tests/ezviz/test_probe.py`, `tests/ezviz/test_mpegts.py` | import `real_ffmpeg` from `fixtures` | 1 |
| `tests/ezviz/test_fixtures_ffmpeg.py` | new: spec §5 test 11 | 1 |
| `tests/hub/coverage.sh`, `tests/hub/coverage.test.sh` | stdin hand-over; 24 h case | 2 |
| `tests/hub/power-check.sh`, `tests/hub/power-check.test.sh`, `tests/hub/fixtures/power-stub/journalctl`, `tests/hub/fixtures/power-responder.sh` | boot-ID rule; one-journal fake | 3 |
| `spike/ezviz/ezviz_source/constants.py`, `spike/ezviz/ezviz_source/output.py` | constants; `OutputStalled`, non-blocking write with deadline | 4 |
| `tests/ezviz/fakeffmpeg.py`, `tests/ezviz/test_output.py` | knobs `pipe_sz`, `ready`, `stop_read_after_s`, `stopped`, `read_chunk`, `read_every_s`; unit tests | 4 |
| `spike/ezviz/ezviz_source/main.py` | `why`, the stall end, the no-video end | 5, 6 |
| `tests/ezviz/frozen_d495a0c/{__init__,policy,constants}.py` | new: frozen pre-change policy (SF2) | 5 |
| `tests/ezviz/test_helper_w27.py` | new: spec §5 tests 1, 2, 3, 5 | 5, 6 |
| `tests/ezviz/fakecam.py` | knob `--no-video-after-s` | 6 |
| `tests/ezviz/test_policy.py`, `tests/ezviz/test_helper_s1.py` | spec §5 tests 4, 6 | 7 |
| `tests/hub/ezviz-ledger.sh`, `tests/hub/ezviz-ledger.test.sh` | `<ev>+<why>` counts | 8 |
| `tests/ezviz/serve-ezviz.test.sh` | scenarios 12 / 12m (spec §5 test 7 / mutant 7m) | 9 |

## Acceptance steps → tasks (all Agent steps; none is «yours»)

| Step | Tasks | Tag |
|---|---|---|
| S1 output watchdog (§5 tests 1-2) | 4, 5 | Agent |
| S2 input watchdog (§5 test 3) | 6 | Agent |
| S3 budget, rollback, canary (§5 tests 4-6) | 5, 7 | Agent |
| S4 laptop end-to-end (§5 test 7, mutant 7m) | 9 | Agent |
| S5 ezviz-ledger.sh (§5 test 8) | 8 | Agent |
| S6 coverage.sh (§5 test 9) | 2 | Agent |
| S7 power-check.sh (§5 test 10) | 3 | Agent |
| S8 real_ffmpeg (§5 test 11) | 1 | Agent |
| S9 CI + whole laptop suite | 10 | Agent |

---

### Task 0: Build worktree, environment, baseline

**Files:** none changed.

- [ ] **Step 1: Make the build worktree from origin/main with the spec branch merged in**

```bash
cd "$(git rev-parse --path-format=absolute --git-common-dir)/.."     # the main checkout's root (plan rev 2, N5)
git fetch origin
git worktree add -b feat/w27-helper-stall .worktrees/w27-build origin/main
cd .worktrees/w27-build
git merge --no-ff spec/w27-helper-stall -m "Merge spec/w27-helper-stall (W-27 spec + plan) into feat/w27-helper-stall"
git log --oneline -3
```
Expected: the merge commit on top; `docs/superpowers/specs/2026-12-06-hub-helper-stall-design.md` and this plan present; `.gitignore` has `/.worktrees/`.

- [ ] **Step 2: Confirm the merge base is the one the frozen fixture names**

Run: `git merge-base HEAD origin/main && git diff --stat d495a0c HEAD -- spike/`
Expected: `origin/main`'s head; if it is not d495a0c, `git diff d495a0c origin/main -- spike/ezviz/ezviz_source/policy.py spike/ezviz/ezviz_source/constants.py` must be empty, else STOP and report (Task 5's frozen copy would name the wrong code).

- [ ] **Step 3: The environment, in every shell of this build**

```bash
export W23_VENV=$HOME/.cache/frigate-w23/venv-w27-build
export PATH=/snap/bin:$PATH
PY=$(bash tests/ezviz/venv.sh); echo "$PY"
command -v yq
```
Expected: a python path under `venv-w27-build`; `/snap/bin/yq`.

- [ ] **Step 4: Baseline: the ezviz suite with the snap file present (shows F12) and its wall time (N6)**

```bash
time flock -w 3600 /tmp/claude-1000/chim-suites.lock "$PY" -m unittest discover -s tests/ezviz -p 'test_*.py' 2>&1 | tail -n 4
```
Expected: `FAILED (errors=16)` or close to it (the F12 bug, spec §5 test 11), and the real time. Record both in the task report; the time is the N6 baseline (CI step limit `timeout-minutes: 30`, `.github/workflows/lint-test.yml` L112). If the laptop baseline is above 20 minutes, STOP and report: the about 4-4.5 minutes this plan adds (Task 4 ~55 s, `test_helper_w27` ~150 s, Task 7's two canary runs ~65 s) would leave under 5 minutes of headroom (plan rev 2, N1).

---

### Task 1: F12 — `real_ffmpeg()` survives another module's cleanup (S8, spec D11, §5 test 11)

**Files:**
- Modify: `tests/ezviz/fixtures.py` (add `SNAP_FILE`, `_TOOLS`, `real_ffmpeg`)
- Modify: `tests/ezviz/test_probe.py:24-66` (remove its copy; `from fixtures import real_ffmpeg, SNAP_FILE`)
- Modify: `tests/ezviz/test_mpegts.py:185` (`from fixtures import real_ffmpeg`)
- Create: `tests/ezviz/test_fixtures_ffmpeg.py`

**Interfaces:**
- Produces: `fixtures.real_ffmpeg() -> str` (same contract as today's `test_probe.real_ffmpeg`: `$W23_REAL_FFMPEG`, else the snap's ffmpeg unsquashed from `$M7C_AMD64_SNAP` or the default snap file, else PATH, else `unittest.SkipTest`); `fixtures.SNAP_FILE: Path`.

- [ ] **Step 1: Write the failing test** `tests/ezviz/test_fixtures_ffmpeg.py`

```python
"""W-27 D11 / spec §5 test 11: the unsquashed ffmpeg outlives another module's cleanup, extracted exactly once."""
import _path  # noqa: F401
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

import fixtures

HERE = Path(__file__).resolve().parent
CHILD = r"""
import json, os, sys, unittest
sys.path.insert(0, sys.argv[1])
import fixtures
a = fixtures.real_ffmpeg()
unittest.case.doModuleCleanups()          # another test module finishing
b = fixtures.real_ffmpeg()
print(json.dumps({"a": a, "b": b, "x": os.access(b, os.X_OK)}))
"""
UNSQUASHFS = """#!/bin/sh
# stub: unsquashfs -q -n -d <dir> <file> <path>; counts its calls, makes an executable stand-in ffmpeg
echo call >> "$STUB_COUNT"
while [ "$1" != -d ]; do shift; done; d=$2
mkdir -p "$d/usr/lib/ffmpeg/8.0/bin"
printf '#!/bin/sh\\necho "ffmpeg version stub"\\n' > "$d/usr/lib/ffmpeg/8.0/bin/ffmpeg"
chmod 755 "$d/usr/lib/ffmpeg/8.0/bin/ffmpeg"
"""


class RealFfmpegCache(unittest.TestCase):
    def test_one_extraction_survives_module_cleanup(self):
        tmp = fixtures.tmpdir(self)
        (tmp / "bin").mkdir()
        stub = tmp / "bin" / "unsquashfs"
        stub.write_text(UNSQUASHFS)
        stub.chmod(0o755)
        snap = tmp / "stand-in.snap"
        snap.write_bytes(b"not a squashfs")
        count = tmp / "count"
        env = {k: v for k, v in os.environ.items() if k != "W23_REAL_FFMPEG"}
        env.update(PATH=f"{tmp / 'bin'}:/usr/bin:/bin", M7C_AMD64_SNAP=str(snap), STUB_COUNT=str(count))
        p = subprocess.run([sys.executable, "-I", "-c", CHILD, str(HERE)], env=env, capture_output=True, text=True,
                           timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        got = json.loads(p.stdout.strip().splitlines()[-1])
        self.assertTrue(got["x"], got)                                   # still executable after the cleanup
        self.assertEqual(got["a"], got["b"])                             # the same path both times
        self.assertEqual(count.read_text().count("call"), 1)             # exactly one extraction (SF1)
```

- [ ] **Step 2: Run it and see it fail**

Run: `"$PY" -m unittest discover -s tests/ezviz -p 'test_fixtures_ffmpeg.py' -v`
Expected: ERROR, `AttributeError: module 'fixtures' has no attribute 'real_ffmpeg'` (the spec's expected first failure on origin/main: the function is not in `fixtures`).

- [ ] **Step 3: Move `real_ffmpeg()` into `fixtures.py`**

`SNAP_FILE` is read at call time from `M7C_AMD64_SNAP` (default `~/.cache/frigate-m7c-evidence/amd64/frigate_0.18.2_amd64.snap`). The unsquash directory comes from `tempfile.mkdtemp(prefix="w23-probe-ff-")` and is removed by `atexit.register(shutil.rmtree, d, True)` — never `unittest.addModuleCleanup`. On every call, a cached path that is no longer executable (`os.access(path, os.X_OK)` false) is dropped from `_TOOLS` and the lookup runs again. The rest (order `W23_REAL_FFMPEG` → snap file → PATH → `SkipTest`, the `-version` line on stderr) is today's `test_probe.real_ffmpeg` (`test_probe.py:46-66`), moved verbatim. `test_probe.py` keeps `SNAP_FILE` only through the import.

- [ ] **Step 4: Run the test and the two users**

Run: `"$PY" -m unittest discover -s tests/ezviz -p 'test_fixtures_ffmpeg.py' -v`
Expected: `OK`.
Run (heavy, real snap file): `flock -w 3600 /tmp/claude-1000/chim-suites.lock "$PY" -m unittest discover -s tests/ezviz -p 'test_*.py' 2>&1 | tail -n 3`
Expected: no errors from `test_probe` (the 16 of Task 0 Step 4 are gone); `OK`.

- [ ] **Step 5: Mutants (each red, then `git checkout -- tests/ezviz/fixtures.py`)**

1. *`addModuleCleanup` back:* `sed -i 's/atexit.register(shutil.rmtree, d, True)/unittest.addModuleCleanup(shutil.rmtree, d, True)/' tests/ezviz/fixtures.py` (the implementation writes that call on one line). Run Step 4's first command. Expected FAIL: `AssertionError: 2 != 1` (the re-check re-extracts).
2. *…and the re-check removed:* additionally `sed -i '/# D11 re-check$/d' tests/ezviz/fixtures.py` (the implementation writes the re-check as ONE line ending in `# D11 re-check`, first in `real_ffmpeg`: `if "ffmpeg" in _TOOLS and not os.access(_TOOLS["ffmpeg"], os.X_OK): del _TOOLS["ffmpeg"]   # D11 re-check`). Expected FAIL: `got["x"]` false (a deleted path).

- [ ] **Step 6: Commit**

```bash
git add tests/ezviz/fixtures.py tests/ezviz/test_probe.py tests/ezviz/test_mpegts.py tests/ezviz/test_fixtures_ffmpeg.py
git commit -m "fix(tests): real_ffmpeg extracted once per process, outside module cleanup (W-27 F12, D11)"
```

---

### Task 2: F6 — `coverage.sh` hands the list over on stdin (S6, D9, §5 test 9)

**Files:**
- Modify: `tests/hub/coverage.sh:42-71`
- Modify: `tests/hub/coverage.test.sh` (one case before the final verdict line)

- [ ] **Step 1: Write the failing case** (append before the test's final `[ "$fail" = 0 ]` line)

```bash
# W-27 F6 (spec §5 test 9): a 24 h window of 10 s segments for both cameras (> 128 KiB, MAX_ARG_STRLEN)
big() { python3 -I -c 'import sys; e = int(sys.argv[1]); print(",".join("[%d,%d]" % (e + i, e + i + 10) for i in range(0, 86400, 10)))' "$E"; }
# the answer goes to the fixture file through PRE: an ANS this big would itself overflow the env of run's `env` exec
PRE='ans "$(big)" "$(big)" > "$T/$n/st/answer"' run h -- --since $E
check "24 h of 10 s segments (answer $(wc -c < "$T/h/st/answer") bytes > 131072): exit 0" 0 "$(rc h)"
check "24 h list is above MAX_ARG_STRLEN (131072 bytes), so the case cannot quietly shrink (plan rev 2, N2)" 1 "$([ "$(wc -c < "$T/h/st/answer")" -gt 131072 ] && echo 1 || echo 0)"
check "24 h list: cam1 100.00 %" "coverage cam1: 100.00 %" "$(O h | head -n 1)"
check "24 h list: no argv/env overflow" 0 "$(O h | grep -c 'Argument list too long')"
```

- [ ] **Step 2: Run it and see it fail**

Run: `bash tests/hub/coverage.test.sh | tail -n 5`
Expected: `FAIL - 24 h of 10 s segments ... [want 0 got 126]` (or 1) and the overflow check FAIL with `Argument list too long`.

- [ ] **Step 3: Implement**

In the laptop-side Python (`PY`), read `sys.stdin.read().splitlines()` instead of `os.environ["OUT"].splitlines()`; replace the last line with `printf '%s\n' "$out" | python3 -I -c "$PY" "$SINCE" "$END"`. Nothing else changes.

- [ ] **Step 4: Run it and see it pass**

Run: `bash tests/hub/coverage.test.sh | tail -n 2`
Expected: `coverage.test: all ok` (or the file's own all-ok line) and exit 0.

- [ ] **Step 5: Mutant** — the old hand-over: `git show origin/main:tests/hub/coverage.sh > tests/hub/coverage.sh`; run Step 4. Expected: the three hand-over checks FAIL (`Argument list too long`); the size check stays ok (it checks the fixture, not the tool). `git checkout -- tests/hub/coverage.sh`.

- [ ] **Step 6: Commit**

```bash
git add tests/hub/coverage.sh tests/hub/coverage.test.sh
git commit -m "fix(hub): coverage.sh reads the recordings list on stdin, not a >128 KiB env var (W-27 F6, D9)"
```

---

### Task 3: F7 — `power-check.sh` counts boots by boot ID (S7, D10, §5 test 10)

**Files:**
- Modify: `tests/hub/power-check.sh:2-10` (header: the rule and the known limit), `:26-28` (REMOTE)
- Rewrite: `tests/hub/fixtures/power-stub/journalctl` (one-journal fake, Python)
- Modify: `tests/hub/fixtures/power-responder.sh` (header only: the knobs)
- Modify: `tests/hub/power-check.test.sh` (cases from journal fixtures)

**Interfaces:**
- The fake reads `$PC_JOURNAL`: JSON lines `{"t": <epoch float>, "boot": "<32 hex>", "tr": "kernel"|"journal", "msg": "<text>"}` in **journal order** (the order boots happened, whatever their stamps). Knobs kept as failure modes, not data: `PC_KRC=1` (every kernel query fails, rc 1), `PC_GARBLE=1` (binary garbage, `-n 1` not honoured), `PC_LBFAIL=1` (`--list-boots` fails, rc 1). `PC_RAW` stays in the responder.

- [ ] **Step 1: Rewrite the fake journalctl as a one-journal model** (`tests/hub/fixtures/power-stub/journalctl`, executable)

```python
#!/usr/bin/env python3
"""Fake journalctl for power-check.test.sh: ONE journal ($PC_JOURNAL, JSON lines in journal order: t, boot, tr, msg),
from which it answers every form the old and the new power-check.sh send (W-27 SF4). argv goes to $STUB_ST/jargs.
Filters: _TRANSPORT=kernel, -b ID, --since @E / --until @E (on the stamp t), -r, -n N; outputs -o cat | short-unix |
export; --list-boots (systemd 255's table: a header, then IDX BOOT-ID FIRST LAST per boot, oldest first).
Failure knobs: PC_KRC=1 kernel queries fail; PC_GARBLE=1 garbage; PC_LBFAIL=1 --list-boots fails."""
import json, os, sys, time
a = sys.argv[1:]
open(os.environ["STUB_ST"] + "/jargs", "a").write(" ".join(a) + "\n")
E = [json.loads(l) for l in open(os.environ["PC_JOURNAL"]) if l.strip()] if os.environ.get("PC_JOURNAL") else []
def fmt(t): return time.strftime("%a %Y-%m-%d %H:%M:%S UTC", time.gmtime(t))
if "--list-boots" in a:
    if os.environ.get("PC_LBFAIL") == "1":
        sys.stderr.write("Failed to determine boots: Permission denied\n"); sys.exit(1)
    order = list(dict.fromkeys(e["boot"] for e in E))
    print("IDX BOOT ID                          FIRST ENTRY                 LAST ENTRY")
    for i, b in enumerate(order):
        ts = [e["t"] for e in E if e["boot"] == b]
        print("%3d %s %s %s" % (i - len(order) + 1, b, fmt(min(ts)), fmt(max(ts))))
    sys.exit(0)
sel, out, rev, n, i = E, "short", False, None, 0
while i < len(a):
    x = a[i]
    if x == "_TRANSPORT=kernel": sel = [e for e in sel if e["tr"] == "kernel"]
    elif x == "-b": sel = [e for e in sel if e["boot"] == a[i + 1]]; i += 1
    elif x == "--since": sel = [e for e in sel if e["t"] >= float(a[i + 1].lstrip("@"))]; i += 1
    elif x == "--until": sel = [e for e in sel if e["t"] <= float(a[i + 1].lstrip("@"))]; i += 1
    elif x == "-r": rev = True
    elif x == "-n": n = int(a[i + 1]); i += 1
    elif x == "-o": out = a[i + 1]; i += 1
    elif x in ("--no-pager", "-q"): pass
    else: sys.exit(0)                                   # an unexpected form answers nothing (rc 0), as before
    i += 1
if "_TRANSPORT=kernel" in a and os.environ.get("PC_KRC") == "1":
    sys.stderr.write("Failed to open journal: Permission denied\n"); sys.exit(1)
if os.environ.get("PC_GARBLE") == "1":
    sys.stdout.write("\377\376\000\033[2J\001" if out == "cat" else "1793990000.1 hub kernel: a\n1793990001.1 hub kernel: b\n"); sys.exit(0)
sel = sorted(sel, key=lambda e: e["t"], reverse=rev)    # journalctl interleaves by the realtime stamp
for e in sel[:n] if n is not None else sel:
    if out == "cat": print(e["msg"])
    elif out == "short-unix": print("%.6f hub kernel: %s" % (e["t"], e["msg"]))
    elif out == "export":
        print("__REALTIME_TIMESTAMP=%d\n_BOOT_ID=%s\n_TRANSPORT=%s\nMESSAGE=%s\n" % (e["t"] * 1e6, e["boot"], e["tr"], e["msg"]))
```

- [ ] **Step 2: Rewrite `power-check.test.sh`'s cases on journal fixtures, and add the new ones**

A helper writes one journal per case; the existing cases keep their names, expectations and exit codes (spec §5 test 10 c):

```bash
A=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa; B=bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb
LV="Linux version 6.8.0-1017-raspi (buildd@bos03-arm64-012) #18-Ubuntu SMP PREEMPT_DYNAMIC"
# jl FILE BOOT TR OFFSET MSG: one entry at E+OFFSET
jl() { python3 -I -c 'import json, sys; print(json.dumps({"t": float(sys.argv[2]), "boot": sys.argv[3], "tr": sys.argv[4], "msg": sys.argv[5]}))' x "$((E + $4))" "$2" "$3" "$5" >> "$1"; }
# base FILE: boot A running across the window start (a kernel entry before E: the reach-back), healthy
base() { : > "$1"; jl "$1" $A kernel -90000 "$LV"; jl "$1" $A kernel -10 "Freeing unused kernel memory: 1024K"
         jl "$1" $A kernel 600 "usb 1-1.3: new high-speed USB device number 4 using xhci_hcd"; jl "$1" $A journal 3600 "systemd[1]: Started x"; }
```
`run` gains `PC_JOURNAL="$T/$n.j"` and each case builds `$T/$n.j` in its `PRE`. Case mapping: `p0` base; `p1` base + 2 `hwmon hwmon1: Undervoltage detected!` kernel lines in A after E; `p2` base + `PC_KRC=1`; `p3` a journal whose first entry is after E (no reach-back); `p4` base + `PC_GARBLE=1`; `p4b` `PC_RAW=...`; `p5` base + a new boot B with its own stamps after E (`Linux version` at E+4000, entries to E+8000); `p6` = p5 with `--allow-boots 1`; `p7` master gone; `p8` bad `--since`. New cases:

```bash
# W-27 F7 (spec §5 test 10): boot B's early lines carry a stale clock (dated E - 4 days), its later ones are synced
stale() { base "$1"; jl "$1" $B kernel -345600 "$LV"; jl "$1" $B kernel -345590 "EXT4-fs (mmcblk0p2): re-mounted 3f2a."
          jl "$1" $B journal 7200 "systemd-timesyncd[1]: Contacted time server"; jl "$1" $B journal 9000 "systemd[1]: Started y"; }
PRE='stale "$T/$n.j"' run sa -- --since $E
check "(a) a boot whose Linux-version line is stale-dated before --since counts: exit 1" 1 "$(rc sa)"
check "(a) says boots 1" 1 "$(O sa | grep -c 'undervoltage lines 0, boots 1 (allowed 0)')"
PRE='stale "$T/$n.j"' run sb -- --since $E --allow-boots 1
check "(a) the same boot, allowed: exit 0" 0 "$(rc sb)"
PRE='stale "$T/$n.j"; jl "$T/$n.j" '"$B"' kernel -345580 "hwmon hwmon1: Undervoltage detected!"' run sc -- --since $E --allow-boots 1
check "(b) a stale-dated undervoltage line in the new boot is counted: exit 1" 1 "$(rc sc)"
check "(b) says undervoltage lines 1" 1 "$(O sc | grep -c 'undervoltage lines 1, boots 1')"
PRE='base "$T/$n.j"' run pl PC_LBFAIL=1 -- --since $E
check "--list-boots fails: INCONCLUSIVE exit 4, never 0" 4 "$(rc pl)"
check "the reach-back reads _BOOT_ID with -o export" 1 "$(grep -c -- '--until @'"$E"' -r -n 1 --no-pager -q -o export' "$T/sa/st/jargs")"
```
(The `run` signature keeps `run NAME [env...] -- args`.) The existing p0 assertion on the exact reach-back argv changes from `-o short-unix` to the new form above; that is the only expectation that changes, and it is a query-form change, not a result change.

- [ ] **Step 3: Run it and see the new cases fail, for the real reason**

Run: `bash tests/hub/power-check.test.sh | grep -E '^(FAIL|ok)' | grep -E '\((a|b)\)|list-boots|export'`
Expected: `(a)` FAIL with `[want 1 got 0]` (main filters the stale `Linux version` line out and prints `boots 0` PASS), `(b)` FAIL, `pl` FAIL (main never calls `--list-boots`: exit 0), the export check FAIL. Every pre-existing case `ok` except the reach-back argv check (expected, it names the new form).

- [ ] **Step 4: Implement the D10 rule** — REMOTE becomes (one `sh` command on the hub; journalctl, awk, grep, sed only):

```sh
REMOTE='S='"$SINCE"'; krc=0
k0=$(journalctl _TRANSPORT=kernel --until @$S -r -n 1 --no-pager -q -o export 2>/dev/null) || krc=1
c=$(printf "%s\n" "$k0" | grep -c "^__REALTIME_TIMESTAMP=")
b0=$(printf "%s\n" "$k0" | sed -n "s/^_BOOT_ID=//p" | head -n 1)
lb=$(journalctl --list-boots --no-pager -q 2>/dev/null) || krc=1
boots=0; uv=0
for id in $(printf "%s\n" "$lb" | awk "length(\$2) == 32 && \$2 ~ /^[0-9a-f]+\$/ { print \$2 }"); do
  last=$(journalctl -b "$id" -r -n 1 --no-pager -q -o short-unix 2>/dev/null | awk "NR == 1 { print int(\$1) }")
  [ -n "$last" ] && [ "$last" -ge "$S" ] || continue
  if [ "$id" = "$b0" ]; then k=$(journalctl _TRANSPORT=kernel -b "$id" --since @$S --no-pager -q -o cat 2>/dev/null) || krc=1
  else boots=$((boots + 1)); k=$(journalctl _TRANSPORT=kernel -b "$id" --no-pager -q -o cat 2>/dev/null) || krc=1  # W-27 D10: a new boot, whole
  fi
  uv=$((uv + $(printf "%s\n" "$k" | grep -c "Undervoltage detected")))
done
printf "krc=%s\ncover=%s\nuv=%s\nboots=%s\n" "$krc" "$c" "$uv" "$boots"'
```
The laptop side (parsing, verdict, exit codes, output line) is unchanged. The header (lines 2-10) states the rule and the known limit: "a boot that never synced its clock before it died has only stale stamps and can fall outside the window".

- [ ] **Step 5: Run it and see it pass**

Run: `bash tests/hub/power-check.test.sh | tail -n 1; shellcheck tests/hub/power-check.sh`
Expected: `power-check.test: all ok`; shellcheck clean (SC2016 is already disabled on the REMOTE line).

- [ ] **Step 6: Mutants (red, then `git checkout -- tests/hub/power-check.sh`)**

1. *Count "Linux version" lines again* (the old tool): `git show origin/main:tests/hub/power-check.sh > tests/hub/power-check.sh`. Expected: `(a)` and `(b)` FAIL.
2. *New boots read with `--since` too:* `sed -i '/# W-27 D10: a new boot, whole$/s/-b "$id" --no-pager/-b "$id" --since @$S --no-pager/' tests/hub/power-check.sh` (plan rev 2, B3: rev 1's `s|…|` form failed, `|` is in the pattern; this form was run on Step 4's REMOTE text and changes exactly that line). Expected: `(b)` FAIL (undervoltage lines 0).
3. *No "minus the start boot":* `sed -i 's/^  if \[ "$id" = "$b0" \]; then/  if false; then/' tests/hub/power-check.sh`. Expected: `p0` FAIL (boots 1).

- [ ] **Step 7: Commit**

```bash
git add tests/hub/power-check.sh tests/hub/power-check.test.sh tests/hub/fixtures/power-stub/journalctl tests/hub/fixtures/power-responder.sh
git commit -m "fix(hub): power-check counts boots by boot ID and last entry, reads new boots whole (W-27 F7, D10)"
```

---

### Task 4: The output watchdog in `Output.write_au` (S1, D2, D6)

**Files:**
- Modify: `spike/ezviz/ezviz_source/constants.py` (two constants)
- Modify: `spike/ezviz/ezviz_source/output.py:10-12, 52-86`
- Modify: `tests/ezviz/fakeffmpeg.py` (knobs)
- Modify: `tests/ezviz/test_output.py` (three tests)

**Interfaces:**
- Produces: `constants.OUTPUT_STALL_S = 20`, `constants.NO_VIDEO_S = 20`; `output.OutputStalled(FfmpegExited)`; `Output.write_au` raises `OutputStalled` when no byte has entered the pipe for `OUTPUT_STALL_S` s, `FfmpegExited` (not `OutputStalled`) when ffmpeg exits.
- fakeffmpeg knobs (env `FAKEFF_*`, via `fixtures.fake_ffmpeg(tmp, **knobs)`): `pipe_sz` (bytes; `fcntl(0, F_SETPIPE_SZ=1031, n)` at start; **on failure one stderr line `fakeffmpeg: F_SETPIPE_SZ failed: <error>` and exit 70, never silent**; every read is then at most `pipe_sz` bytes), `ready` (a file it creates once its start-up, the pipe size included, is done), `stop_read_after_s` (seconds after the first byte read; then it stops reading and stays alive), `stopped` (a file it writes `time.time()` into when it stops reading), `read_chunk` + `read_every_s` (a slow reader: one `os.read(0, read_chunk)` every `read_every_s`). (plan rev 2, B1)
- Why the ready file (plan rev 2, B1, reproduced by the reviewer): `F_SETPIPE_SZ` to 4096 fails with `EBUSY` while the pipe holds more than one page. A test that writes before the fake has started fills the default 64 KiB pipe first, the shrink fails, the fake's first read drains everything, and nothing stalls. So a test that uses `pipe_sz` waits for `ready` before its first write. The helper-level tests (Tasks 5-7) do not shrink the pipe at all: the default 64 KiB pipe fills in about 1.5 s at the fake camera's rate (`SYNTH_ES` at 25 fps, an IDR of about 3.1 KB and a P-frame of 0.6 KB in turn: about 46 KB/s), well inside their 5 s margins.

- [ ] **Step 1: Add the fake ffmpeg knobs** (test tooling; no product code yet). In `fakeffmpeg.py`, before the loop: apply `pipe_sz` (the loud failure above), then create `ready`; in the loop, after the existing exit-after and EOF checks (so those still act): once `stop_read_after_s` has passed since the first byte, write `stopped` once and `time.sleep(0.1)` from then on; with `read_every_s`, skip reading until that long after the last read; `os.read(0, chunk)` with `chunk` = `read_chunk`, else `pipe_sz`, else 65536. The header docstring lists the new knobs.

- [ ] **Step 2: Write the failing tests** (in `test_output.py`, class `OutputTest`)

```python
    def _slow_fake(self, **knobs):                                           # plan rev 2, B1
        ready = Path(self.tmp) / "ff.ready"
        o = self.make(fixtures.fake_ffmpeg(self.tmp, pipe_sz=4096, ready=ready, **knobs), mode="wallclock")
        end = time.monotonic() + 10
        while not ready.exists():                                            # no write before the pipe is 4 KiB
            self.assertIsNone(o._proc.poll(), "the fake ffmpeg exited before ready (F_SETPIPE_SZ failed?)")
            self.assertLess(time.monotonic(), end, "the fake ffmpeg never became ready")
            time.sleep(0.02)
        return o

    def _write_in_thread(self, o, data):
        res = {}

        def run():
            t0 = time.monotonic()
            try:
                o.write_au(data, True)
                res["ok"] = time.monotonic() - t0
            except BaseException as e:            # noqa: BLE001 - the test inspects it
                res["exc"], res["t"] = e, time.monotonic() - t0
        th = threading.Thread(target=run, daemon=True)
        th.start()
        return th, res

    def test_stalled_reader_raises_output_stalled_after_20s(self):          # W-27 D2
        self.assertEqual(C.OUTPUT_STALL_S, 20)
        o = self._slow_fake(stop_read_after_s=0)
        th, res = self._write_in_thread(o, b"\x00\x00\x00\x01\x26" + b"\x5a" * 65536)
        th.join(40)
        self.assertIn("exc", res, "write_au still blocked after 40 s")
        self.assertIsInstance(res["exc"], output.OutputStalled)
        self.assertIsInstance(res["exc"], output.FfmpegExited)
        self.assertGreaterEqual(res["t"], 19.5)
        self.assertLessEqual(res["t"], 23.0)

    def test_slow_reader_is_not_a_stall(self):                                # W-27 D2: progress restarts the clock
        o = self._slow_fake(read_chunk=4096, read_every_s=2)
        th, res = self._write_in_thread(o, b"\x00\x00\x00\x01\x26" + b"\x5a" * (64 * 1024))   # ~32 s at 2 KiB/s
        th.join(60)
        self.assertNotIn("exc", res, res.get("exc"))
        self.assertIn("ok", res, "write_au still blocked after 60 s")
        self.assertGreater(res["ok"], 25.0)

    def test_reader_exit_during_wait_is_ffmpeg_exited_not_stall(self):       # Review Focus 2
        o = self._slow_fake(stop_read_after_s=0, exit_after_s=3)
        th, res = self._write_in_thread(o, b"\x00\x00\x00\x01\x26" + b"\x5a" * 65536)
        th.join(15)
        self.assertIn("exc", res)
        self.assertIs(type(res["exc"]), output.FfmpegExited)
        self.assertLess(res["t"], 8.0)
```
(Imports added: `import threading`, `from ezviz_source import constants as C`.) `test_short_writes_are_completed` stays as it is and must keep passing (its `Half.write` never returns `None`).

- [ ] **Step 3: Run them and see them fail**

Run: `"$PY" -m unittest discover -s tests/ezviz -p 'test_output.py' -v 2>&1 | grep -E '\.\.\. |Error:|^(OK|FAILED)'`
Expected (plan rev 2, N4; the evidence run is in this revision's report): `test_stalled_reader_raises_output_stalled_after_20s ... ERROR` with `AttributeError: module 'ezviz_source.constants' has no attribute 'OUTPUT_STALL_S'`. The other two PASS before the implementation, by design: the old blocking write also finishes for a slow reader (about 32 s) and also raises `FfmpegExited` when the reader exits. They guard the implementation against two wrong designs, and their red runs are Step 6's mutants 2 and 4. All the older `test_output` tests pass.

- [ ] **Step 4: Implement**

`constants.py`: `OUTPUT_STALL_S = 20   # W-27 D2: no byte into ffmpeg's stdin for this long ends the session` and `NO_VIDEO_S = 20   # W-27 D3: in P3, no access unit for this long while packets arrive ends it`.

`output.py`: `class OutputStalled(FfmpegExited)`. In `Output.__init__`, after the Popen: `os.set_blocking(self._proc.stdin.fileno(), False)` and a `select.poll()` registered for `POLLOUT` on that fd. The write loop in `write_au` (an algorithm the tests do not pin down, so here in full; N2: a raw `FileIO.write` returns `None` when the pipe is full):

```python
        view = memoryview(au)
        deadline = time.monotonic() + OUTPUT_STALL_S
        while len(view):
            try:
                n = self._proc.stdin.write(view)
            except (BrokenPipeError, ValueError, OSError) as e:
                raise FfmpegExited("ffmpeg stdin closed") from e
            if n is None:                                      # O_NONBLOCK: the pipe is full (N2)
                left = deadline - time.monotonic()
                if left <= 0:                                  # D2 deadline
                    raise OutputStalled("no byte accepted for %d s" % OUTPUT_STALL_S)
                self._poll.poll(left * 1000)                   # a SIGTERM's Terminating still interrupts this (D17)
                continue
            if not n:
                raise FfmpegExited("ffmpeg stdin accepted no bytes")
            view = view[n:]
            deadline = time.monotonic() + OUTPUT_STALL_S       # progress restarts the clock (D2)
```
The deadline uses `time.monotonic` directly, not the injected `now` (the publish clock), so the existing fake-clock tests are unaffected. The trailing comments `# D2 deadline`, `(N2)` and `progress restarts the clock (D2)` are the mutants' anchors (Global Constraints, S3): keep them on those lines.

- [ ] **Step 5: Run them and see them pass**

Run: `"$PY" -m unittest discover -s tests/ezviz -p 'test_output.py' -v 2>&1 | tail -n 3`
Expected: `OK` (about 75 s).

- [ ] **Step 6: Mutants (red, then `git checkout -- spike/ezviz/ezviz_source/`)**

Each is applied in the S3 form (`<sed> && ! git diff --quiet -- spike/ezviz/ezviz_source/output.py || { echo "MUTANT NOT APPLIED"; exit 1; }`); each changes exactly one line. The expected reds below are the ones measured in this revision's evidence run.

1. *No deadline* (plan rev 2, B2: the check disabled, so `poll()` gets a negative timeout and blocks, never a huge `OUTPUT_STALL_S` that `poll()` rejects with `OverflowError`): `sed -i '/# D2 deadline$/s/if left <= 0:/if False:/' spike/ezviz/ezviz_source/output.py`. Expected: `test_stalled_reader...` FAIL `write_au still blocked after 40 s`; `test_reader_exit...` still ok (an exit still wakes `poll()`).
2. *Per access unit, not per byte:* `sed -i '/progress restarts the clock (D2)/d' spike/ezviz/ezviz_source/output.py`. Expected: `test_slow_reader_is_not_a_stall` FAIL (`OutputStalled` after about 20 s, not `ok` after more than 25 s).
3. *N2 trap:* `sed -i '/(N2)$/s/if n is None:/if n is None and False:/' spike/ezviz/ezviz_source/output.py`. Expected: `test_stalled_reader...` FAIL (`FfmpegExited('ffmpeg stdin accepted no bytes') is not an instance of OutputStalled`) and `test_slow_reader...` FAIL (the same exception after 0.00006 s).
4. *An exit read as a stall* (Review Focus 2; plan rev 2, N4): `sed -i 's/raise FfmpegExited("ffmpeg stdin closed") from e/raise OutputStalled("ffmpeg stdin closed") from e/' spike/ezviz/ezviz_source/output.py`. Expected: `test_reader_exit_during_wait_is_ffmpeg_exited_not_stall` FAIL (`OutputStalled is not FfmpegExited`).

- [ ] **Step 7: Commit**

```bash
git add spike/ezviz/ezviz_source/constants.py spike/ezviz/ezviz_source/output.py tests/ezviz/fakeffmpeg.py tests/ezviz/test_output.py
git commit -m "feat(ezviz): a 20 s no-progress deadline on the write into ffmpeg (W-27 D2, OutputStalled)"
```

---

### Task 5: The stall ends the session: `why`, the record, rollback safety (S1, S3; D4, D5, D7; §5 tests 1, 5)

**Files:**
- Modify: `spike/ezviz/ezviz_source/main.py` (`Helper.__init__`, `run`, `end`)
- Create: `tests/ezviz/frozen_d495a0c/__init__.py`, `policy.py`, `constants.py`
- Create: `tests/ezviz/test_helper_w27.py`

**Interfaces:**
- Consumes: `output.OutputStalled` (Task 4); fakeffmpeg knobs `stop_read_after_s`, `stopped` (Task 4; no `pipe_sz` at helper level, plan rev 2 B1); the existing test hook `stall_close` (`signals.hook`, `main.py` `_close()`: a 60 s sleep before the camera close).
- Produces: `Helper.why: tuple | None` — `(ev, why)` set by a watchdog; `Helper._why(ev) -> str | None` — the watchdog's `why` only when `ev` is the watchdog's `ev`; `end()` adds `"why": why` to the end record and prints `ezviz-source <name>: <ev> <why>` **only when the final `ev` equals the watchdog's `ev`** (a SIGTERM that turns the end into `stop` drops it). Task 6 sets `("session_end", "no_video")` the same way.

- [ ] **Step 1: The frozen pre-change policy (SF2a)**

```bash
mkdir -p tests/ezviz/frozen_d495a0c
git show d495a0c:spike/ezviz/ezviz_source/policy.py > tests/ezviz/frozen_d495a0c/policy.py
git show d495a0c:spike/ezviz/ezviz_source/constants.py > tests/ezviz/frozen_d495a0c/constants.py
sha256sum tests/ezviz/frozen_d495a0c/*.py
```
Expected: `e0afa1857602a931676eee59426cbc0edde651024d4252ed620e964a8335341c  .../policy.py` and `f96cc0454cdb307e4b63b1cd4c2b6f521cac64e912895559d71ea0f00f0c0ef0  .../constants.py`. `__init__.py` holds one docstring: `"""Frozen copy of spike/ezviz/ezviz_source/{policy,constants}.py at d495a0c (origin/main with W-23 merged; byte-identical to the W-23 build branch 2552166 for spike/ezviz/) for the W-27 rollback test (spec D5, SF2). policy.py sha256 e0afa185...335341c, constants.py sha256 f96cc045...00f0c0ef0. Never edit."""` (full hashes).

- [ ] **Step 2: Write the failing tests** `tests/ezviz/test_helper_w27.py`

```python
"""W-27: the helper's stall and no-video ends (spec §5 tests 1, 2, 3, 5; D2-D5, D7)."""
import _path  # noqa: F401
import hashlib
import time
import unittest
from pathlib import Path

import fixtures
from fixtures import Helper, HelperCase, evs, rec
from frozen_d495a0c import policy as frozen_policy

FROZEN = Path(__file__).resolve().parent / "frozen_d495a0c"


def later_session(t):
    return [rec(t, "attempt"), rec(t + 2, "login_ok"), rec(t + 9, "published"), rec(t + 100, "stop", 91.0)]


def wchan(pid):
    try:
        return Path(f"/proc/{pid}/wchan").read_text()
    except OSError:
        return ""


class FrozenFixture(unittest.TestCase):
    def test_frozen_copy_is_d495a0c(self):
        self.assertEqual(hashlib.sha256((FROZEN / "policy.py").read_bytes()).hexdigest(),
                         "e0afa1857602a931676eee59426cbc0edde651024d4252ed620e964a8335341c")
        self.assertEqual(hashlib.sha256((FROZEN / "constants.py").read_bytes()).hexdigest(),
                         "f96cc0454cdb307e4b63b1cd4c2b6f521cac64e912895559d71ea0f00f0c0ef0")


class HelperW27(HelperCase):
    def test_output_stall_ends_the_session(self):                             # §5 tests 1 and 5
        stopped = self.tmp / "ff.stopped"
        h = Helper(self.tmp, "cam1", [], ffmpeg_knobs={"stop_read_after_s": 3, "stopped": stopped})   # rev 2, B1
        h.wait_ev("login_ok", 30)
        ff = h.ffmpeg_pid()
        h.wait_exit(45)
        # test 5 first (SF2b): the REAL end record, as a middle session, read by the pre-change policy
        recs = h.ledger() + later_session(time.time() + 10)
        try:
            frozen_policy.decide(recs, time.time() + 7200, latch_file=False)
        except Exception as e:                                               # noqa: BLE001
            self.fail(f"the d495a0c policy cannot read this ledger: {type(e).__name__}: {e}")
        # test 1
        self.assertEqual(h.rc, 75, h.stderr)
        end = h.new()[-1]
        self.assertEqual((end["ev"], end.get("why")), ("output_end", "stall"), h.new())
        stall_s = end["t"] - float(stopped.read_text())
        self.assertGreaterEqual(stall_s, 20.0)
        self.assertLessEqual(stall_s, 25.0)
        self.assertIn("ezviz-source cam1: output_end stall\n", h.stderr)
        self.assertFalse(fixtures.alive(ff), "ffmpeg not reaped")
        fixtures.shift_ledger(self.tmp, 2 * 3600)                             # the budget allows the next run
        nxt = Helper(self.tmp, "cam1", [], share_fake=h)
        nxt.wait_ev("attempt", 15)                                            # admitted: the session lock was free
        self.assertNotIn("busy", nxt.stderr)

    def test_sigterm_during_a_stall_is_stop_without_why(self):               # Review Focus 1: SIGTERM in poll()
        stopped = self.tmp / "ff.stopped"
        h = Helper(self.tmp, "cam1", [], ffmpeg_knobs={"stop_read_after_s": 7, "stopped": stopped})
        h.wait_ev("published", 30)
        h._until(stopped.exists, 30, "the fake ffmpeg stopped reading")
        time.sleep(5)                                    # the 64 KiB pipe is full after ~1.5 s; the stall is ~20 s away
        h.term()
        h.wait_exit(10)
        self.assertLess(h.elapsed, 5.0)
        end = h.new()[-1]
        self.assertEqual(end["ev"], "stop", h.new())
        self.assertNotIn("why", end)
        self.assertIn("ezviz-source cam1: stop\n", h.stderr)

    def test_sigterm_after_the_stall_is_classified_is_stop_without_why(self):   # plan rev 2, S1
        # The SIGTERM lands AFTER run() classified the stall (self.why is set) and before the record: in finish()'s
        # _close(), held there by the stall_close hook (a 60 s sleep; wchan hrtimer_nanosleep, measured on this laptop).
        stopped = self.tmp / "ff.stopped"
        h = Helper(self.tmp, "cam1", [], hooks="stall_close", ffmpeg_knobs={"stop_read_after_s": 7, "stopped": stopped})
        h.wait_ev("published", 30)
        h._until(stopped.exists, 30, "the fake ffmpeg stopped reading")
        t_stop = float(stopped.read_text())
        time.sleep(max(0.0, t_stop + 19 - time.time()))                      # until then the helper is in poll()
        h._until(lambda: wchan(h.proc.pid) == "hrtimer_nanosleep", 15, "the helper in the stall_close sleep")
        self.assertEqual([r["ev"] for r in h.new()][-1], "published")         # no end record yet
        h.term()
        h.wait_exit(10)
        self.assertLess(h.elapsed, 5.0)
        self.assertEqual(h.rc, 0, h.stderr)
        end = h.new()[-1]
        self.assertEqual(end["ev"], "stop", h.new())
        self.assertNotIn("why", end)
        self.assertIn("ezviz-source cam1: stop\n", h.stderr)
        self.assertNotIn("stall", h.stderr)
```
`fixtures.alive(pid) -> bool` is `test_output.alive` (`test_output.py:16-22`, a zombie counts as gone) moved into `fixtures.py`; `test_output.py` imports it from there. `stop_read_after_s: 7` in the SIGTERM tests puts the block after `published` (first IDR + 5 s), so the end is P3's `stop`. `h._until(pred, timeout, what)` is the existing `Helper` wait (`fixtures.py`); `h.proc` is the helper's `Popen`. The stall in `test_output_stall_ends_the_session` (stop after 3 s) lands in P2, which is fine: D4 counts it as one row step and the next helper is still admitted after `shift_ledger`.

- [ ] **Step 3: Run and see them fail**

Run: `flock -w 3600 /tmp/claude-1000/chim-suites.lock "$PY" -m unittest discover -s tests/ezviz -p 'test_helper_w27.py' -v 2>&1 | tail -n 15`
Expected: `test_frozen_copy_is_d495a0c` ok; `test_output_stall_ends_the_session` FAIL: `("output_end", None) != ("output_end", "stall")` (Task 4's `OutputStalled` reaches the old `FfmpegExited` branch: `output_end` after the 1 s grace, no `why`). Both SIGTERM tests pass already (nothing writes a `why` yet); their red runs are mutant 3.

- [ ] **Step 4: Implement in `main.py`**

- `Helper.__init__`: `self.why = None   # (ev, why) a watchdog chose (W-27 D5)`.
- `run()`: a new clause **before** `except output.FfmpegExited:` (its base class); no 1 s grace (ffmpeg did not exit):
```python
        except output.OutputStalled:                         # W-27 D2: before its base class FfmpegExited
            self.why = ("output_end", "stall")
            return "output_end", C.EXIT_TEMP                 # W-27 D2 stall
```
- A method (its one condition is mutant 3's anchor):
```python
    def _why(self, ev: str):
        """W-27 D5: the watchdog's why, only on the end it chose (a SIGTERM's stop carries none)."""
        return self.why[1] if self.why is not None and self.why[0] == ev else None
```
- `end()`: inside the critical section the record is built as `r = {"t": t, "ev": ev, "dur": round(t - self.attempt_t, 3)}`, plus `r["why"] = self._why(ev)` when that is not `None`; after the section, `gate.say(self.name, f"{ev} {self._why(ev)}" if self._why(ev) else ev)` (that exact line is Task 7's mutant anchor).

- [ ] **Step 5: Run and see them pass; the older helper tests still pass**

Run: `flock -w 3600 /tmp/claude-1000/chim-suites.lock "$PY" -m unittest discover -s tests/ezviz -p 'test_helper_*.py' -v 2>&1 | tail -n 3`
Expected: `OK`.

- [ ] **Step 6: Mutants (red, then `git checkout -- spike/ezviz/ezviz_source/`)**

Each in the S3 form on `spike/ezviz/ezviz_source/main.py` (or `output.py` for 4); each `sed` was run on this plan's implementation text and changes exactly one line, which still parses (plan rev 2, B3/S3).

1. *A new class instead of `why` (spec §5 test 5's mutant):* `sed -i '/# W-27 D2 stall$/s/"output_end"/"output_stall"/' spike/ezviz/ezviz_source/main.py`. Expected: `test_output_stall_ends_the_session` FAIL at its FIRST assertion: "the d495a0c policy cannot read this ledger: TypeError".
2. *No `why`:* `sed -i 's/self.why = ("output_end", "stall")/pass/' spike/ezviz/ezviz_source/main.py`. Expected: FAIL `("output_end", None) != ("output_end", "stall")`.
3. *`why` kept on a SIGTERM end:* `sed -i 's/ and self.why\[0\] == ev else None/ else None/' spike/ezviz/ezviz_source/main.py`. Expected: `test_sigterm_after_the_stall_is_classified_is_stop_without_why` FAIL (`why` in the `stop` record) (plan rev 2, S1: in rev 1 only the poll-time SIGTERM test existed, and there `self.why` is still `None`, so this mutant survived). `test_sigterm_during_a_stall...` stays ok, as it should.
4. *Deadline gone* (Task 4 mutant 1, `sed -i '/# D2 deadline$/s/if left <= 0:/if False:/' spike/ezviz/ezviz_source/output.py`) also turns `test_output_stall_ends_the_session` red: `helper still running after 45s`, not an `OverflowError` end (plan rev 2, B2). `test_sigterm_after_the_stall_is_classified...` fails too (`no the helper in the stall_close sleep within 15s`), since no stall is ever classified.

- [ ] **Step 7: Commit**

```bash
git add spike/ezviz/ezviz_source/main.py tests/ezviz/frozen_d495a0c tests/ezviz/test_helper_w27.py tests/ezviz/fixtures.py tests/ezviz/test_output.py
git commit -m "feat(ezviz): an output stall ends the session as output_end why=stall; frozen d495a0c policy reads it (W-27 D4, D5)"
```

---

### Task 6: The input watchdog: no video in P3 (S2, D3; §5 test 3) and the slow consumer at helper level (S1; §5 test 2)

**Files:**
- Modify: `tests/ezviz/fakecam.py` (`Server(no_video_after_s=None)`, `--no-video-after-s`, stats key `no_video_at`)
- Modify: `spike/ezviz/ezviz_source/main.py` (`run()` loop)
- Modify: `tests/ezviz/test_helper_w27.py` (two tests)

**Interfaces:**
- fakecam: `--no-video-after-s N`: from N s after the media session starts, `_send_media` sends only the audio-like PT-104 frame (`media_frame(k, k * 320, True, b"\xd5" * 160, pt=104)`) at `fps`, and records `"no_video_at": time.time()` once in its stats (`_stats` gains `"no_video_at": None`).

- [ ] **Step 1: Add the fakecam knob** (test tooling).

- [ ] **Step 2: Write the failing tests** (in `HelperW27`)

```python
    def test_no_video_in_p3_ends_session_end_no_video(self):                 # §5 test 3, D3
        h = Helper(self.tmp, "cam1", ["--no-video-after-s", "8"])
        h.wait_ev("published", 30)
        end = h.wait_ev("session_end", 40)
        h.wait_exit(10)
        self.assertEqual(h.rc, 75, h.stderr)
        self.assertEqual(end.get("why"), "no_video", h.new())
        gap = end["t"] - h.stats()["no_video_at"]
        self.assertGreaterEqual(gap, 19.0)                                     # Review Focus 3: never early
        self.assertLessEqual(gap, 24.0)
        self.assertIn("ezviz-source cam1: session_end no_video\n", h.stderr)

    def test_slow_consumer_with_big_idr_is_not_a_stall(self):               # §5 test 2, SF3
        big = fixtures._annexb(fixtures.hevc_nal(32, 24), fixtures.hevc_nal(33, 40), fixtures.hevc_nal(34, 12),
                               fixtures.hevc_nal(19, 140 * 1024), fixtures.hevc_nal(1, 600))
        (self.tmp / "clip.h265").write_bytes(big)                             # Helper keeps an existing clip
        import fakecam
        idr = [a for a in fakecam.access_units(fakecam.split_nals(big)) if any((n[0] >> 1) & 0x3F == 19 for n in a)]
        self.assertGreaterEqual(min(sum(len(n) for n in a) for a in idr), 128 * 1024)   # asserted before the run
        h = Helper(self.tmp, "cam1", [], ffmpeg_knobs={"read_chunk": 4096, "read_every_s": 2})
        h.wait_ev("login_ok", 30)
        time.sleep(45)
        self.assertIsNone(h.poll(), h.stderr)
        self.assertNotIn("output_end", evs(h.new()))
```

- [ ] **Step 3: Run and see them fail**

Run: `flock -w 3600 /tmp/claude-1000/chim-suites.lock "$PY" -m unittest discover -s tests/ezviz -p 'test_helper_w27.py' -k no_video -k slow_consumer -v 2>&1 | tail -n 8`
Expected: `test_no_video...` FAIL "no "session_end" within 40s"; `test_slow_consumer...` passes (Task 4 already restarts the clock on progress) — its red run is mutant 2 below.

- [ ] **Step 4: Implement in `run()`**

Before the loop: `last_au = time.monotonic()`. After each `self.out.write_au(...)`: `last_au = time.monotonic()`. In the once-a-second block (beside the keepalive check), with `now` already taken:
```python
                        if self.phase == "P3" and now - last_au >= C.NO_VIDEO_S:      # W-27 D3
                            self.why = ("session_end", "no_video")
                            raise _SessionEnd()
```

- [ ] **Step 5: Run and see them pass**

Run: the Step 3 command. Expected: both ok.

- [ ] **Step 6: Mutants (red, then `git checkout -- spike/ezviz/ezviz_source/`)**

Each in the S3 form; each `sed` changes exactly one line (run on this plan's implementation text, plan rev 2).

1. *No input watchdog:* `sed -i '/# W-27 D3$/s/if self.phase == "P3" and/if False and/' spike/ezviz/ezviz_source/main.py` (the logic, not the constant: rev 1's `NO_VIDEO_S = 10**9` also worked, since that value is only compared, but the address form matches the other mutants). Expected: `test_no_video...` FAIL (no `session_end` within 40 s).
2. *Per-AU output deadline* (Task 4 mutant 2, `sed -i '/progress restarts the clock (D2)/d' spike/ezviz/ezviz_source/output.py`). Expected: `test_slow_consumer...` FAIL (`output_end` after ~20 s).
3. *Watchdog without its `why`:* `sed -i 's/self.why = ("session_end", "no_video")/pass/' spike/ezviz/ezviz_source/main.py`. Expected: `test_no_video...` FAIL (`None != "no_video"`).

- [ ] **Step 7: Commit**

```bash
git add tests/ezviz/fakecam.py spike/ezviz/ezviz_source/main.py tests/ezviz/test_helper_w27.py
git commit -m "feat(ezviz): 20 s without an access unit in P3 ends the session as session_end why=no_video (W-27 D3)"
```

---

### Task 7: Budget with `why` records, and the canary test (S3; §5 tests 4, 6)

**Files:**
- Modify: `tests/ezviz/test_policy.py` (class `TestWhy`)
- Modify: `tests/ezviz/test_helper_s1.py:71-112` (two more runs)

- [ ] **Step 1: Write the policy tests** (they pass at once: `policy.py` is unchanged by design, D5(a); their red run is the mutant)

```python
class TestWhy(unittest.TestCase):
    """W-27 D4, D5: a why field changes nothing in T-END; spec §5 test 4."""
    def strip(self, recs):
        return [{k: v for k, v in r.items() if k != "why"} for r in recs]

    def test_p3_stall_is_one_rung_and_resets_the_row(self):
        recs = P2(0, "start_timeout") + P2(4000, "start_timeout") + P3(8000, "output_end", 600)
        recs[-1]["why"] = "stall"
        d = at(recs, 8601)
        self.assertEqual((d.cls, d.next_allowed, d.synthetic), ("budget_wait", T0 + 8600 + 60, None))   # rung 1
        self.assertNotEqual(at(recs + P2(9000, "start_timeout"), 20000).cls, "latched")    # row 1 after E6
        self.assertEqual(d, at(self.strip(recs), 8601))

    def test_p2_stall_adds_one_to_the_row(self):
        recs = P2(0, "start_timeout") + P2(100, "start_timeout") + P2(1000, "output_end")
        recs[-1]["why"] = "stall"
        self.assertEqual(at(recs, 9000).cls, "latched")
        self.assertEqual(at(recs, 9000), at(self.strip(recs), 9000))

    def test_three_stalls_in_an_hour_hold_the_cap_as_before(self):
        recs = P3(0, "output_end", 600) + P3(1000, "session_end", 1600) + P3(2000, "output_end", 2600)
        for r, w in ((recs[3], "stall"), (recs[7], "no_video"), (recs[11], "stall")):
            r["why"] = w
        d = at(recs, 2700)
        self.assertEqual((d.cls, d.attempts_in_window), ("budget_wait", 3))
        self.assertEqual(d, at(self.strip(recs), 2700))
```

- [ ] **Step 2: Mutant first, to see the tests bite** — *`why` read as a separate class* (spec §5 test 4's mutant; it is applied where a class is read, `policy._split`, because `_effect` only sees ends that `_split` accepted):
`sed -i 's/^        ev = r\["ev"\]$/        ev = r["ev"] + ("+" + r["why"] if r.get("why") else "")/' spike/ezviz/ezviz_source/policy.py`
Run: `"$PY" -m unittest discover -s tests/ezviz -p 'test_policy.py' -k TestWhy -v`
Expected: all three red. Measured on ff019e1 with these exact records: unmutated `budget_wait 8660, synthetic None`, equal to the stripped ledger; mutated `next_allowed 8661` with a synthetic `unknown_end` (the stall session stays open), and the ledger with a later session raises `TypeError` in `decide` (an open P3 before another attempt). `git checkout -- spike/ezviz/ezviz_source/policy.py`; run again: `OK`.

- [ ] **Step 3: Extend the canary test** (`test_no_marker_leaks_anywhere`): two more runs before the loop, keyed by `(ev, why)`; the loop compares `(ends[-1], last.get("why"))` and additionally asserts the run's stderr has exactly the fixed-form line:

```python
        h = Helper(self.tmp / "stall", "cam1", [], ffmpeg_knobs={"stop_read_after_s": 3})    # rev 2, B1: default pipe
        h.wait_ev("login_ok", 30)
        env = [Path(f"/proc/{h.ffmpeg_pid()}/environ").read_bytes()]
        h.wait_exit(45)
        runs[("output_end", "stall")] = (h, env)
        h = Helper(self.tmp / "novideo", "cam1", ["--no-video-after-s", "8"])
        h.wait_ev("published", 30)
        env = [Path(f"/proc/{h.ffmpeg_pid()}/environ").read_bytes()]
        h.wait_exit(45)
        runs[("session_end", "no_video")] = (h, env)
```
The older runs' keys become `(class, None)`. Inside the loop: `self.assertEqual((ends[-1], h.ledger()[-1].get("why")), want, h.stderr)` and, for runs with a `why`, `self.assertIn(f"ezviz-source cam1: {want[0]} {want[1]}\n", h.stderr)`.

- [ ] **Step 4: Run it**

Run: `flock -w 3600 /tmp/claude-1000/chim-suites.lock "$PY" -m unittest discover -s tests/ezviz -p 'test_helper_s1.py' -k marker -v 2>&1 | tail -n 3`
Expected: `OK` (about 80 s).

- [ ] **Step 5: Mutant** — *the host in the stall line* (S3 form): `sed -i 's/f"{ev} {self._why(ev)}" if self._why(ev) else ev)/f"{ev} {self._why(ev)} {self.cam.host}" if self._why(ev) else ev)/' spike/ezviz/ezviz_source/main.py` (one line changed, still parses; run on Task 5's implementation text). Expected: FAIL `('output_end', 'stall'): 127.0.0.1 in stderr`. `git checkout -- spike/ezviz/ezviz_source/main.py`.

- [ ] **Step 6: Commit**

```bash
git add tests/ezviz/test_policy.py tests/ezviz/test_helper_s1.py
git commit -m "test(ezviz): why records keep T-END treatment; canary test covers the stall and no-video ends (W-27 §5 tests 4, 6)"
```

---

### Task 8: `ezviz-ledger.sh` counts stalls (S5, D8; §5 test 8)

**Files:**
- Modify: `tests/hub/ezviz-ledger.sh:74` (the `ends` counter)
- Modify: `tests/hub/ezviz-ledger.test.sh`

- [ ] **Step 1: Write the failing cases** (before the final verdict)

```bash
LW() { printf '{"t":%s,"ev":"%s","dur":null,"why":%s}\n' "$(( E + $1 ))" "$2" "$3"; }   # LW <offset> <ev> <why json>
PRE="{ L 0 attempt; L 2 login_ok; L 9 published; LW 3000 output_end '\"stall\"'; L 3100 attempt; L 3102 login_ok; L 3110 published; } > $S/cam1.ledger" run w1 --
check "a stall is counted as output_end+stall" 1 "$(O w1 | grep -c 'ends=output_end+stall:1 ')"
PRE="{ L 0 attempt; L 2 login_ok; L 9 published; LW 3000 session_end 7; } > $S/cam1.ledger" run w2 --
check "a non-string why counts as the plain class, no crash (Review Focus 5)" "0 1" "$(rc w2) $(O w2 | grep -c 'ends=session_end:1 ')"
```

- [ ] **Step 2: Run and see `w1` fail** — `bash tests/hub/ezviz-ledger.test.sh | grep -E 'output_end\+stall|non-string'`. Expected: `w1` FAIL (`ends=output_end:1`), `w2` ok.

- [ ] **Step 3: Implement** — the counter key becomes `r["ev"] + ("+" + r["why"] if isinstance(r.get("why"), str) else "")`; the header comment names the form.

- [ ] **Step 4: Run** — `bash tests/hub/ezviz-ledger.test.sh | tail -n 1`. Expected: all ok.

- [ ] **Step 5: Mutants** (S3 form on `tests/hub/ezviz-ledger.sh`; `git checkout -- tests/hub/ezviz-ledger.sh` after each)
1. *`why` dropped:* `git show origin/main:tests/hub/ezviz-ledger.sh > tests/hub/ezviz-ledger.sh`. Expected: `w1` FAIL.
2. *Any truthy `why` taken as text* (plan rev 2, N3; Review Focus 5): `sed -i 's/if isinstance(r.get("why"), str) else/if r.get("why") else/' tests/hub/ezviz-ledger.sh`. Expected: `w2` FAIL (`str + int` raises `TypeError` in the laptop-side Python; exit not 0, no `ends=session_end:1`); `w1` ok.

- [ ] **Step 6: Commit**

```bash
git add tests/hub/ezviz-ledger.sh tests/hub/ezviz-ledger.test.sh
git commit -m "feat(hub): ezviz-ledger counts ends with a why as <ev>+<why> (W-27 D8)"
```

---

### Task 9: The wedge reproduced and recovered with the snap's go2rtc 1.9.14 (S4; §5 test 7, mutant 7m; N7)

**Files:**
- Modify: `tests/ezviz/serve-ezviz.test.sh` (`lq` gains `why` and `wchan`-free helpers; `mkenv` gains mutation `no_stall_deadline`; new `scen_12`; run section; `EXPECTED`)

In this file the scenario is **12** / **12m** (check 7 already exists there); its check texts say "W-27 test 7" / "W-27 mutant 7m".

- [ ] **Step 1: Helpers.** `lq.py` gains `why LEDGER EV SINCE` (the `why` of the first EV at or after SINCE, or empty). Shell helpers:

```bash
brecv() { curl -s --noproxy '*' -m 5 "http://127.0.0.1:$(cat "$1/pa")/api/streams?src=$2" \
  | python3 -I -c 'import json, sys; d = json.load(sys.stdin); print(sum(p.get("bytes_recv", 0) for p in d.get("producers") or []))' 2>/dev/null || echo 0; }
iot() { logs "$1" | grep -c 'i/o timeout'; }
iot_seen() { [ "$(iot "$1")" -ge 1 ]; }
wchan() { cat "/proc/$1/wchan" 2>/dev/null; echo; }
# plan rev 2, S2: a helper that waits on a full pipe shows poll_schedule_timeout* (the fix's poll(), and the 12m
# mutant's poll() without a deadline) or anon_pipe_write/pipe_write (the pre-W-27 blocking write) -- measured on this
# laptop (Linux 7.0, Python 3.12.3): poll() -> poll_schedule_timeout.constprop.0, write() -> anon_pipe_write.
blocked() { case "$(wchan "$1")" in poll_schedule_timeout*|anon_pipe_write|pipe_write) return 0;; *) return 1;; esac; }
```

- [ ] **Step 2: `mkenv` mutation `no_stall_deadline`** (12m only): a private package copy with one changed line (plan rev 2, B2: the deadline CHECK disabled, so the helper waits in `poll()` forever as the hub's helper waited in its write; rev 1's `OUTPUT_STALL_S = 10**9` made `poll()` raise `OverflowError`, the helper ended with an exception class and the wedge was never reproduced), run by a private `opt/ezviz-py/bin/python3.12` instead of the venv symlink:

```bash
  if [ "$mut" = no_stall_deadline ]; then
    rm -f "$s/opt/ezviz-py"; mkdir -p "$s/opt/ezviz-py/bin" "$E/pkg"
    cp -r spike/ezviz/ezviz_source "$E/pkg/"
    sed -i '/# D2 deadline$/s/if left <= 0:/if False:/' "$E/pkg/ezviz_source/output.py"
    cat > "$s/opt/ezviz-py/bin/python3.12" <<EOF
#!/bin/sh
# 12m only: the venv's python with the private (mutated) package first on sys.path; any other call is the venv's
[ "\$1 \$2 \$3 \$4" = "-I -B -m ezviz_source.main" ] || exec "$VENV/bin/python3.12" "\$@"
shift 4
exec "$VENV/bin/python3.12" -I -B -c 'import sys, runpy; sys.path.insert(0, sys.argv.pop(1)); runpy.run_module("ezviz_source.main", run_name="__main__", alter_sys=True)' "$E/pkg" "\$@"
EOF
    chmod 755 "$s/opt/ezviz-py/bin/python3.12"
    check "$1: private helper package = the real one with only the D2 deadline check disabled (12m)" "2 1" \
      "$(diff -r spike/ezviz/ezviz_source "$E/pkg/ezviz_source" | grep -c '^[<>]') $(diff -r spike/ezviz/ezviz_source "$E/pkg/ezviz_source" | grep -c '^> *if False: *# D2 deadline$')"
  fi
```
(`-I` keeps the venv's `.pth`, so the real package is on `sys.path` too; the inserted path comes first and wins.)

- [ ] **Step 3: `scen_12`**

```bash
# ---------------------------------------------------------------- 12 / 12m: W-27 test 7 / mutant 7m, the hub wedge
# Waits (plan rev 2, S2), derived: after SIGCONT, ffmpeg refills the TCP buffers go2rtc no longer reads (FILL, checked
# <= FILL_MAX below), then the helper's pipe fills, then 20 s to the stall, then the ladder's 60 s rung, then go2rtc's
# re-dial (every 10 s, every 60 s once its retry count is >= 20: <= 70 s), then login + first IDR + 5 s (~10 s):
# 60 + 20 + 60 + 70 + 10 = 220 s, so RECOVER_S = 240. 12m watches the same 240 s, so "no recovery" is judged over a
# window in which the fixed helper does recover.
FILL_MAX=60; RECOVER_S=240
scen_12() {
  local id=$1 mut=$2 E=$T/$1 L pg hp fp ts tc tst n0 n1 l0 l1 nstop iotn why pub evs2 b1 b2 info pred wc fill
  mkenv "$id" "$mut"; L=$(ledger "$E" cam1); start_fake "$E" cam1
  pg=$(start_g2r "$E" 1 "http://127.0.0.1:$(cat "$E/pa")")
  wait_until 60 has_ev "$E" cam1 published; wait_until 10 listed "$E" cam1; sleep 2
  hp=$(pgrep -g "$pg" -f 'ezviz_source[.]main cam1 ' | head -n 1); fp=$(pgrep -P "$hp" -x ffmpeg | head -n 1)
  n0=$(logs "$E" | wc -l); l0=$(st "$E" cam1 logins_ok); ts=$(now)
  kill -STOP "$fp"; sleep 16; nstop=$(lq count "$L" output_end "$ts"); kill -CONT "$fp"; tc=$(now)
  wait_until 20 iot_seen "$E"; iotn=$(iot "$E")
  check "$id: precondition: go2rtc logged the producer i/o timeout for cam1 (its 15 s passive read deadline) [lines=$iotn]" 1 "$([ "$iotn" -ge 1 ] && echo 1 || echo 0)"
  check "$id: no output_end while ffmpeg was stopped (no premature stall, N7) [output_end since SIGSTOP=$nstop]" 0 "$nstop"
  if [ "$mut" = none ]; then
    wait_until "$RECOVER_S" has_ev "$E" cam1 published "$tc"
    sleep 2; b1=$(brecv "$E" cam1); sleep 5; b2=$(brecv "$E" cam1)
    why=$(lq why "$L" output_end "$ts"); evs2=$(lq evs "$L" "$ts"); l1=$(st "$E" cam1 logins_ok); n1=$(logs "$E" | wc -l)
    tst=$(lq first "$L" output_end "$ts"); pub=$(sub "$(lq first "$L" published "$tc")" "$ts")
    fill=$(sub "$(sub "${tst:-0}" 20)" "$tc")      # the last byte into the pipe = the stall record - OUTPUT_STALL_S
    info="why=$why ledger since SIGSTOP: $evs2; logins $l0 -> $l1; bytes_recv $b1 -> $b2; published +$pub s after SIGSTOP; buffers+pipe full +$fill s after SIGCONT"
    check "12: the clip refills go2rtc's unread buffers within FILL_MAX=$FILL_MAX s of SIGCONT, as RECOVER_S assumes (S2) [fill=$fill s]" 1 "$([ -n "$tst" ] && le "$fill" "$FILL_MAX")"
    pred=$([ "$why" = stall ] && [ "$evs2" = "output_end attempt login_ok published" ] && [ "$l1" = $((l0 + 1)) ] && [ "${b2:-0}" -gt "${b1:-0}" ] && echo 1 || echo 0)
    check "12 (W-27 test 7): the stall ends output_end why=stall, then exactly one more login and a new published, bytes flow again [$info]" 1 "$pred"
    check "12: at most one new go2rtc log line at its default level [$((n1 - n0)): $(logs "$E" | tail -n +$((n0 + 1)) | cut -c1-160 | tr '\n' '|')]" 1 "$([ $((n1 - n0)) -le 1 ] && echo 1 || echo 0)"
    echo "evidence - 12: $info"
  else
    sleep "$RECOVER_S"
    b1=$(brecv "$E" cam1); sleep 10; b2=$(brecv "$E" cam1); wc=$(wchan "$hp")
    why=$(lq why "$L" output_end "$ts"); evs2=$(lq evs "$L" "$ts"); l1=$(st "$E" cam1 logins_ok)
    info="why=$why ledger since SIGSTOP: '${evs2}'; logins $l0 -> $l1; bytes_recv $b1 -> $b2; helper wchan=$wc"
    pred=$([ "$why" = stall ] && [ "$evs2" = "output_end attempt login_ok published" ] && [ "$l1" = $((l0 + 1)) ] && [ "${b2:-0}" -gt "${b1:-0}" ] && echo 1 || echo 0)
    check "12m (W-27 mutant 7m): check 12's verdict is FAIL without the D2 deadline [$info]" 0 "$pred"
    check "12m: the hub wedge on the laptop: helper blocked on its full pipe (poll or pipe write), bytes_recv frozen, ledger silent for $RECOVER_S s" "1 1 1" \
      "$(blocked "$hp" && echo 1 || echo 0) $([ "$b1" = "$b2" ] && echo 1 || echo 0) $([ -z "$evs2" ] && echo 1 || echo 0)"
    echo "evidence - 12m: $info"
  fi
  local left lf; left=$(stop_group "$pg"); lf=$(stop_group "$(cat "$E/pg.fake.cam1")")
  check "$id: teardown, groups empty" "0 0" "$left $lf"
}
```
`has_ev` already takes a SINCE argument (`has_ev E CAM EV SINCE`).

- [ ] **Step 4: Run section and count.** Start `scen_12 12 none > "$T/out.12" 2>&1 & P12=$!` and `scen_12 12m no_stall_deadline > "$T/out.12m" 2>&1 & P12M=$!` beside the others, add both to the `wait` and to the `for s in ...` output loop, and set `EXPECTED=68` with the comment extended: `12 8 (mkenv 2, precondition, no-early, fill, recovery, log volume, teardown), 12m 8 (mkenv 2, package diff, precondition, no-early, verdict, wedge, teardown)` (plan rev 2, S2: rev 1 had 67, without the fill check).

- [ ] **Step 5: Run it** (heavy: snap file, go2rtc, ~7 min: 12m alone is about 60 + 16 + 240 + 10 s, in parallel with the others)

Run: `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/ezviz/serve-ezviz.test.sh 2>&1 | tee /tmp/claude-1000/w27-serve.log | grep -E '^(ok|FAIL) +- 12|evidence - 12|serve-ezviz.test:'`
Expected: every `12` and `12m` check `ok`; `serve-ezviz.test: all ok`; the evidence line shows `published` within 240 s of SIGCONT, `logins l0 -> l0+1`, and the measured `fill`. **If the log-volume check fails** because go2rtc or the re-arm logs a line this plan did not foresee: STOP and report the lines; do not loosen the check.
**The fill rule (plan rev 2, S2; spec §5 test 7: "the plan measures it and picks a noisier clip if `testsrc2` is too compressible").** The fill check is the measurement. Estimate before the run: `make_es`'s 1080p25 `testsrc2` clip measured 2,709,747 bytes per 4 s, about 5.4 Mbit/s (675 KB/s); go2rtc's receive buffer only grows while it reads (this laptop: `tcp_rmem` max 32 MB, `tcp_wmem` max 4 MB, but the buffer reached during a few seconds of streaming is far below that), so a fill of seconds to a few tens of seconds is expected. If the check fails (fill > 60 s): STOP, report the number, and switch the clip to a noisier one in `serve-ezviz.test.sh` only (`make_es` with `-vf noise=alls=40:allf=t` measured about 153 Mbit/s), then re-run; do not raise `FILL_MAX` or `RECOVER_S` without re-deriving them in the comment above `scen_12`.
The 12m checks are this task's mutant run: they are the spec's mutant 7m, applied inside the test (the D2 deadline removed in a private copy), and their `ok` means check 12's verdict is FAIL under the mutant and the hub wedge was reproduced.

- [ ] **Step 6: Commit**

```bash
git add tests/ezviz/serve-ezviz.test.sh
git commit -m "test(ezviz): the hub wedge reproduced with go2rtc 1.9.14 (12m) and recovered by the stall deadline (12) (W-27 test 7)"
```

---

### Task 10: Whole-branch run (S9; N6)

- [ ] **Step 1: The whole laptop suite on the branch head**

```bash
flock -w 3600 /tmp/claude-1000/chim-suites.lock bash -c '
  set -o pipefail
  for t in tests/*.test.sh tests/*/*.test.sh; do echo "== $t"; bash "$t" || exit 1; done
  python3 -m unittest discover -s tests -p "test_*.py"
  time "$0" -m unittest discover -s tests/ezviz -p "test_*.py" 2>&1 | tail -n 3' "$PY" 2>&1 | tee /tmp/claude-1000/w27-full.log | tail -n 8
```
Expected: every `*.test.sh` all ok (`serve-ezviz.test.sh` included, with the snap file present), both discovers `OK`, and the ezviz time. Report the ezviz time against Task 0's baseline (N6): the added time must leave at least 5 minutes under the CI step's 30-minute limit.

- [ ] **Step 2: Shellcheck and lint as CI does** — `shellcheck tests/hub/*.sh tests/ezviz/*.sh` clean.

- [ ] **Step 3: Hand the branch to the controller for the push.** Report on the item: the branch head, Step 1's numbers. The controller pushes `feat/w27-helper-stall` and opens the PR; the implementer does not push.

- [ ] **Step 4: CI** — once the controller has pushed: `gh run list --branch feat/w27-helper-stall -L 1` and `gh run view <id> --log | grep -E 'ezviz helper tests|Ran [0-9]+ tests|^OK$'`. Expected: the run green; the ezviz step `OK` with no skip, and its duration under 25 minutes (N6).

---

## Self-review notes

- Spec coverage: D1 (nothing to build), D2 Task 4, D3 Task 6, D4 Tasks 5-7, D5 Tasks 5, 7, D6 Task 4, D7 Tasks 5-7 (lines asserted), D8 Task 8, D9 Task 2, D10 Task 3, D11 Task 1, D12 every task's mutant step. §5 tests 1-11 → Tasks 5, 6, 6, 7, 5, 7, 9, 8, 2, 3, 1.
- One spec wording point, not a design change: §5 test 4 names its mutant "`why` read as a separate class in `_effect`". In `_effect` that mutant would be equivalent (any non-stop P3 end is a rung, any P2 end a rung), so it would survive; the plan applies the same reading in `_split`, where a class is read and where the mutant bites (Task 7 Step 2).
- Plan rev 2 (review A3 of 842eabf): every rev 2 change is marked "(plan rev 2, …)" in place. Measured for this revision: the `F_SETPIPE_SZ` race (B1) and its fix, `poll()`'s timeout limits (B2), every `sed` mutant's applied diff (B3/S3), the wchan names (S2), on the laptop; the measured runs are in the item's report for this revision.
