# W-34 Hub Camera Start Timeouts Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A camera that logs in but starts slowly gets 60 s instead of 30 s to deliver video. Every session's end
record carries a small start timeline (`st`), which shows which step was slow. Every session that logged in sends
one clean, bounded logout after its end record, and records the result.

**Architecture:** A new stdlib module, `ezviz_source/timeline.py`, collects integer millisecond marks from the
attempt on: the import, RSA, the login hook, every socket-factory call, the first packet, the first IDR, ffmpeg's
first progress block and ffmpeg's exit. `main.end()` builds `st` before its critical section and writes it into the
end record. Then `camera.CameraSession.logout()` sends the library's own `0x10100` frame on one new connection,
within a budget that keeps go2rtc's `killtimeout=5`, and `main` writes a `logout` record. `STARTTIMEOUT_S` becomes
60 in both places that carry it. The generator then writes `#starttimeout=60`, and the re-arm timeout follows.

**Tech Stack:** Python 3.12 stdlib (the helper, the snap's `python3.12`); pyEzvizApi's HCNetSDK client (only in
`camera.py`, as today); bash (the go2rtc test and the hub tool); `unittest`; go2rtc 1.9.14 and ffmpeg 8 from the
snap file (laptop tests only).

**Spec:** `docs/superpowers/specs/2026-12-10-w34-start-timeouts-design.md`, revision 3 (`161df93`), approved by
him on 10 Dec. Read it with this plan: each task names the D-numbers it builds, and the spec gives the reasons.
**Source read at (rev 2, N1):** W-25's `feat/w25-camera-audio` at `3f3eb47` (PR #22, awaiting his merge; it
contains `origin/main` `146734b`). Every patch below was made against that commit and applied and run there, task by
task (§ Dry run). Line numbers are from that commit. Rev 1 was made against `9ee34ce` and also run on `d54772f`, and its
patches applied to `3f3eb47` unchanged (the plan review, A4).

## Revision log

**Rev 2 (11 Dec), from the plan review A4** (`docs/superpowers/reviews/2026-12-11-w34-plan-review.md`, `5a02f3b` on
`review/w34-spec`). The spec is not changed. Every patch is regenerated against W-25's `3f3eb47` and replayed there.
- **C1:** N3 is pinned. There is a `pause_login_ok` hook in `main.on_login_ok`, the test
  `test_call_2_starts_after_the_login_ok_hook`, and mutant N3 (the review's R5) in Task 3 step 5 and in the sweep.
- **C2:** the time base is pinned by `assertGreater(st["imp"], 0)`, with mutant R8 in Task 3 step 5 and in the sweep.
  The optional `published − attempt` check is left out, for the reason given in Task 3 step 1.
- **N1:** the header and the meeting-points table name `3f3eb47` and its line numbers. They gain the generator-comment
  row and the note on test-side exec lines without `#starttimeout`.
- **N2:** Task 3 step 5 names the assertion that kills spec mutation 3.
- **N3:** S15 reads `out` with ffmpeg's 0.5 s progress resolution.
- **N4:** Task 9's and Task 10's logs go under `${TMPDIR:-/tmp}`, not `/tmp/w34-*`.
- **N5:** S15's read filter keeps records at or after the deploy time (`SINCE`) and reads the last 2000 lines, not 40.
- **N6** (`Output` never closes its stdout pipe) is not taken. It is harmless in the helper (`os._exit`), and at most a
  `ResourceWarning` in the tests. Closing it is safe only after the drain thread has reached EOF, so it would add an
  ordering rule and a test for no behaviour change.
- **N7** needs no change: `.github/scripts` is not W-34's, and the review found it clean under shellcheck 0.11.

## Global Constraints

- **Base (D13):** W-25 lands on `main` first; W-34 is built on top of it. Task 0 stops if W-25 is not on
  `origin/main`.
- `STARTTIMEOUT_S = 60` in `spike/ezviz/ezviz_source/constants.py` and in `spike/bin/go2rtc-config-gen.py`. The
  exec line becomes `exec:<SNAP>/bin/ezviz-source <name> {output}[ audio]#killsignal=15#killtimeout=5#starttimeout=60`.
  The re-arm client timeout is `2 * STARTTIMEOUT_S + 15` = 135 s (D6).
- `docs/w23-findings.md:386`'s `chosen:` line stays as written, with `starttimeout=30`. One note line goes under
  it, and it must not begin with `chosen:` (D6, N7).
- `st` (D1-D4): only the keys `imp, rsa, hk, c, pk, idr, out, fx`, in that order, and only integers. `c` is a list
  of `[start_ms, connect_ms]` pairs, with `connect_ms` −1 when the connect raised. There are at most 12 pairs.
  Every value is clamped to 0..600000, and the serialized object is at most 384 bytes.
- The logout (D8-D11) is `HcNetSdkCommandPortControlTemplate(0x10100, b"")` with no addend, sent on one new
  `HcNetSdkCommandPortClient` connection.
  - It is never a login, and it is never retried.
  - Budget: `LOGOUT_S = 1.5`, or with the alarm armed `min(1.5, remaining − 1.5)`. Under 0.25 s it is `skip`.
  - Classes, in this order: `tmo`, `err`, `nak`, `ok`, `skip`.
  - Record: `{"t", "ev": "logout", "dur", "res", "sent", "a"}`, with `a` the session's `attempt` time.
  - It is written after the end record and before ffmpeg's close.
- ffmpeg (D5): `PROGRESS = ["-progress", "pipe:1", "-nostats"]`, right after `-i pipe:0`. W-34 adds no
  `-analyzeduration` and no `-muxdelay` of its own; K2 is W-25's.
- `tests/ezviz/frozen_d495a0c/` is not edited (its hash is pinned in `test_helper_w27.py:27-31`).
- Public repo: no host names, addresses, serials, names, logins or codes in code, tests, docs or commit messages.
  Use cam1 and cam2.
- Heavy suites run under `flock -w 3600 /tmp/claude-1000/chim-suites.lock`: the `tests/ezviz` discover,
  `serve-ezviz.test.sh`, `serve-ezviz-audio.test.sh`, the `test_helper_*` and `test_probe` files run as a group,
  and Task 7's timing battery.
- shellcheck 0.11 with CI's flags: `shellcheck --severity=warning -x -e SC2148,SC2034,SC2164 spike/bin/* snap/hooks/* tests/*.sh tests/hub/*.sh tests/hub/fixtures/*.sh tests/ezviz/*.sh`.
- **The build never touches the hub, a camera or a secret,** and it never pushes. The controller-only steps are
  fenced at the end of this plan.

## Review Focus

These are inputs the spec implies but its listed tests do not name. Each one has a test in the task named.
1. **An ffmpeg that never prints a progress block** (an older build, or a wrapper that eats stdout). `out` stays
   absent and nothing else changes. *(Task 4, `test_no_progress_no_out`.)*
2. **A flood of unparsable stdout from ffmpeg.** The reader stops parsing but keeps draining, so ffmpeg never
   blocks on a full pipe (that would be a W-27 output stall). *(Task 4, `test_unparsable_flood_is_drained`.)*
3. **A `logout` record that lands after the next session's `attempt`.** A `stop` has no ladder wait, so the next
   helper can start while the old one logs out. The decision, the phase and the counts must not change.
   *(Task 1, `test_logout_records_change_no_decision`.)*
4. **More factory calls than a normal start**: the keepalive thread can reconnect lazily, from another thread. `c`
   is capped at 12 and is thread-safe. *(Task 2, `test_at_most_12_calls`, `test_calls_from_two_threads`.)*
5. **A ledger written by W-34, read by the old code after a rollback** (D16). It parses, and it decides the same.
   *(Task 1, `test_frozen_w23_policy_reads_st_and_logout_as_absent`.)*

## A pre-existing bug the dry run found (a follow-up, not W-34's scope)

A SIGTERM that lands while the helper spawns ffmpeg is lost. `subprocess.Popen(..., preexec_fn=...)` runs
Python's at-fork handlers. If the signal handler raises `Terminating` inside `logging._releaseLock`, Python
prints `Exception ignored in: <function _releaseLock>` and drops it. The helper then runs on until alarm(4)
kills it with SIGALRM (rc −14), and no end record is written.

It was reproduced on W-25's `9ee34ce` **without any W-34 code**: one run in 14 hung, with that exact traceback, from a
SIGTERM sent right after `login_ok`. `origin/main` spawns ffmpeg the same way (`output.py:63-65`, called from
`main.py:45` after `login_ok`), so it is very likely there too. It was not run on main.

W-34 does not fix it. The spec does not cover it, and a fix touches the signal design (W-23 D17). For that
reason Task 7's P2 timing battery sends its SIGTERM after the media step has begun. It is reported to the
controller as a follow-up.

## Where W-34 meets W-25 (D13)

The build merges `origin/main` after W-25 has merged, so these are the places where a W-25 change made after
`3f3eb47`, or a conflict in the merge, can land. Resolve by adapting W-34's lines to W-25's shape. Never
restructure W-25's code.

| File | W-25 (at `3f3eb47`) | W-34 | Watch for |
|---|---|---|---|
| `spike/bin/go2rtc-config-gen.py` | exec literal gains `" audio"` before `#killsignal` (`:531`); a comment above it says to keep the literal exactly as it is, because W-27's check 11m seds it (`:529-530`) (rev 2, N1) | only `STARTTIMEOUT_S = 60   # W-34 D6` (`:107`); the literal is untouched, and Task 9's `starttimeout30` sed targets the constant | the `if STARTTIMEOUT_S != 30` branch (`:535-536`) must stay |
| `tests/test_go2rtc_config_gen.py` | the audio literal (`:112-117`); `test_audio_keeps_its_place_with_a_start_timeout` (8033450, mocks 60) | `exec_line()` and the audio literal gain `#starttimeout=60`; `test_starttimeout_is_60` | W-25's mocked-60 test keeps passing unchanged |
| `spike/ezviz/ezviz_source/constants.py` | appends the `AUDIO_*` constants | changes the `STARTTIMEOUT_S` line; appends `ST_*` and `LOGOUT_*` after `AUDIO_GAP_S` | an append conflict at the end of the file |
| `spike/ezviz/ezviz_source/output.py` | `ANALYZE`, `MUXDELAY`, the audio `child_argv`, `Output(audio=)` | `PROGRESS` after `"pipe:0"`, `stdout=PIPE` plus the reader, `exit_seen()` in place of `self._proc.poll() is not None` (3 places), `first_idr_at` | a new `poll()` call site W-25 adds later should become `exit_seen()` |
| `tests/ezviz/test_output.py` | exact argv tests (`:139-151`) and `SWITCH_ON` (`:285`); `AudioOutput` waits for the listener | insert `"-progress", "pipe:1", "-nostats"` after `"pipe:0"` | `[-7:-5]` slices count from the end and are unaffected |
| `spike/ezviz/ezviz_source/main.py` | `_append`, `on_login_ok`'s audio `Output`, `_audio_end()` on the `gate.say` line in `end()` | the marks, `_st()` inside `end()`'s retry loop, and `_logout()` in a `finally` around W-25's `gate.say` line (the line itself is unchanged, only indented) | the `gate.say` line's exact text |
| `spike/ezviz/ezviz_source/ledger.py` | docstring lists `audio` | docstring adds `st` and `logout` | docstring only |
| `tests/ezviz/fakecam.py` | audio knobs in `Server.__init__` and argparse | `logout_mode`, `slow_steps_s`; argparse moves into `parse_args()` | the `Server(...)` call in `main()` |
| `tests/ezviz/test_fakecam.py` | audio stats keys only with audio | `"logouts"` in the exact key list (`:81`) | |
| `tests/hub/ezviz-ledger.sh` + test | `audio_last=`, `audio_since=` | `last=` skips logouts; `logouts_since=` appended after `audio_since=` | the expected full lines in the test |
| `tests/ezviz/serve-ezviz-audio.test.sh` | S3(e) compares head's and origin/main's generator line (`:599`) | expects `#starttimeout=60`, compares without it | after W-34 merges, origin/main has it too, so the stripping is harmless |
| `tests/ezviz/k2_check.py` | builds its own exec line (`:241`), after its ceiling check | appends `#starttimeout=60` when `STARTTIMEOUT_S != 30` | |
| `tests/ezviz/fixtures.py`, `probe.py`, `test_helper_s1/s14/w27.py`, `test_probe.py` | — | logout-aware readers (Task 7) | new W-25 tests that read `recs[-1]` after a logged-in end |
| `tests/ezviz/restart_gate.py`, `serve-ezviz-audio.test.sh` `ON_LINE` (`:316`) | test-side exec lines (`--exec`, `ON_LINE`) | none (rev 2, N1) | these lines carry no `#starttimeout`, so go2rtc's default 30 s applies to them. Neither is compared with the generator, so neither needs W-34's suffix |

## Files

- **Create:** `spike/ezviz/ezviz_source/timeline.py`; `tests/ezviz/test_timeline.py`, `test_policy_w34.py`,
  `test_helper_w34.py`, `test_output_w34.py`, `test_logout.py`.
- **Modify (helper):** `main.py`, `camera.py`, `output.py`, `constants.py`, `signals.py` (one test hook),
  `ledger.py` (docstring), `rearm.py` (docstring).
- **Modify (other):** `spike/bin/go2rtc-config-gen.py`; `docs/w23-findings.md` (one note line);
  `tests/hub/ezviz-ledger.sh` and its test.
- **Modify (test helpers and tests):** `fakecam.py`, `fakeffmpeg.py`, `fixtures.py`, `probe.py`, `k2_check.py`,
  `serve-ezviz.test.sh`, `serve-ezviz-audio.test.sh`, `test_fakecam.py`, `test_output.py`, `test_helper_s1.py`,
  `test_helper_s14.py`, `test_helper_w27.py`, `test_probe.py`, `test_rearm.py`, `test_runtime.py`,
  `tests/test_go2rtc_config_gen.py`.

## Decision and acceptance map

| Spec | Built in | Proven by |
|---|---|---|
| D1 `st` on every end record, fixed keys | Tasks 2, 3 | `test_normal_start_writes_st_with_11_calls`, `test_rejected_login_st_has_one_call`, `stkeys` in Task 9 |
| D2 the marks | Tasks 2, 3, 4 | `test_timeline.py`, `test_helper_w34.py`; N3 by `test_call_2_starts_after_the_login_ok_hook`, the time base by `imp > 0` (rev 2, C1/C2); mutants N3, R8 |
| D3 `st` never costs the record | Task 3 | `test_a_raising_builder_keeps_the_end_record`, `test_a_bad_mark_gives_no_st`; mutant D3 |
| D4 bounds; parse time | Tasks 2, 8 | `test_clamp_out_of_range_values`, `test_worst_case_is_at_most_384_bytes`; Task 8 step 5 (≤ 0.5 s) |
| D5 `out` and `fx` | Task 4; gate in Task 9 | `test_output_w34.py`, `test_push_and_exit_marks`; W5a-c |
| D6 60 s, `#starttimeout=60`, 135 s | Task 1 | generator, runtime and re-arm tests; mutants 4, 5, D6c |
| D7 the pace | Task 1 | `PaceTest`; mutant D7 |
| D8 the frame | Task 6 | `test_ack_is_ok_on_one_new_connection_and_no_login`; mutant 7 |
| D9 when it is sent | Task 7 | `LogoutRuns`, including `test_stop_logs_out_when_go2rtc_is_gone`; mutants 6, 9, 10, D9g |
| D10 the bound | Task 7 | `Budget`, `LogoutTiming` (S13); mutant 8 |
| D11 the classes; readers | Tasks 1, 6, 7 | `test_logout.py`, `test_each_logout_mode_is_recorded`, `ReadersIgnoreTest` |
| D12 `ezviz-ledger.sh` | Task 8 | `ezviz-ledger.test.sh` case `lo`; mutant L |
| D13 base and meeting points | Task 0 | the table above |
| D14 fake camera, fake ffmpeg, runs | Tasks 4, 5, 7, 9 | `test_fakecam.py`, `LogoutRuns`, W8, W12 |
| D15 real-camera check | **fenced** (controller) | S15 |
| D16 rollback | Task 1 | `RollbackTest` |
| S9 (spec S1) suites and shellcheck | Task 10 | step 2 |
| S10 (spec S2) the ten mutants | Tasks 1-8, swept in Task 10 | step 3 |
| S11 (spec S3) D5 gate | Task 9 | W5a, W5b, W5c |
| S12 (spec S4) 4.5 s steps | Task 9 | W12, W12m |
| S13 (spec S5) SIGTERM timing | Task 7 | `LogoutTiming` |
| S14 (spec S6) privacy | Tasks 7, 9 | `LogoutTiming.run_one`, the `private` check in every W scenario |
| S15 (spec S7) real cameras | **fenced** | controller, on his go |
| S16 (spec S8) his eyes | **fenced** | Joachim *(yours)* |

## Conventions for every task

- Work in the build worktree from Task 0. The run blocks assume this preamble in the same shell:

<!-- run: preamble -->
```bash
PY=$(bash tests/ezviz/venv.sh)                  # one venv per checkout; it imports this checkout's ezviz_source
ez()  { local p=$1; shift; "$PY" -m unittest discover -s tests/ezviz -p "$p" "$@"; }
top() { local p=$1; shift; python3 -m unittest discover -s tests -p "$p" "$@"; }
LOCK="flock -w 3600 /tmp/claude-1000/chim-suites.lock"
# mutate FILE OLD NEW [OLD NEW ...] -- CMD...: exact replacements, each anchor found once; CMD must FAIL; the file
# is then restored byte for byte.
mutate() {
  local f=$1 r pairs=(); shift
  while [ "$1" != -- ]; do pairs+=("$1"); shift; done; shift
  cp -p "$f" "$f.w34orig" || return 2
  python3 -c 'import sys
p, ab = sys.argv[1], sys.argv[2:]; s = open(p).read()
for a, b in zip(ab[::2], ab[1::2]):
    assert s.count(a) == 1, ("anchor", a); s = s.replace(a, b)
open(p, "w").write(s)' "$f" "${pairs[@]}" || { mv "$f.w34orig" "$f"; return 2; }
  if "$@" > "${TMPDIR:-/tmp}/w34-mutant.log" 2>&1; then echo "MUTANT SURVIVED: $f"; r=1
  else echo "mutant killed: $(grep -m1 -E '^(FAIL|ERROR|AssertionError|FAILURES)' "${TMPDIR:-/tmp}/w34-mutant.log")"; r=0; fi
  mv "$f.w34orig" "$f"; return $r
}
```

- **Patches.** Each `diff` block is a `git apply`-able patch against the tree as the previous step leaves it. Save
  it to a file and run `git apply <file>`, or make the same edits by hand. After the merge in Task 0, a hunk whose
  context W-25 changed later must be applied by hand to W-25's new shape (§ Where W-34 meets W-25).
- **Commits.** One commit per task, with the message given. The body carries the task's red line, green line and
  mutant lines exactly as printed (spec D14: "the evidence goes in the commit bodies"). The trailer is the session's
  usual attribution line.
- **Order inside a task:** the test patch, then the red run, then the code patch, then the green run, then the
  mutants, then the commit. A mutant must print `mutant killed`; `MUTANT SURVIVED` stops the task.

---

### Task 0: Base, worktree and baseline (D13; the D5 gate's place)

**Files:** none changed.

- [ ] **Step 1: Stop unless W-25 is on `origin/main`.**

<!-- run: task0.gate -->
```bash
git fetch origin
git grep -q 'MUXDELAY = \["-muxdelay", "0"\]' origin/main -- spike/ezviz/ezviz_source/output.py \
  && git grep -q 'test_audio_keeps_its_place_with_a_start_timeout' origin/main -- tests/test_go2rtc_config_gen.py \
  && echo "W-25 is on origin/main" || echo "STOP: W-25 is not on origin/main"
```

  Expected: `W-25 is on origin/main`. If it prints `STOP`, do nothing else and tell the controller. W-34 is not
  built before W-25 (D13).

- [ ] **Step 2: Make the build worktree from the spec branch, and merge `origin/main` into it.** Run this from the main checkout.

```bash
git worktree add -b feat/w34-start-timeouts .worktrees/w34-build spec/w34-start-timeout
cd .worktrees/w34-build && git merge --no-edit origin/main
```

  Expected: the merge completes. The spec branch adds only `docs/superpowers/specs/…` and this plan, so it cannot
  conflict. Then compare W-25's merged shape with the `3f3eb47` lines this plan quotes:
  `git diff 3f3eb47 HEAD -- spike/ezviz/ezviz_source/{main,output,camera,constants}.py spike/bin/go2rtc-config-gen.py tests/ezviz/fakecam.py`.
  Every hunk it shows is a place where a patch below may need applying by hand.

- [ ] **Step 3: Run the preamble, then the baseline, under the lock.** Record the counts.

<!-- run: task0.baseline -->
```bash
$LOCK "$PY" -m unittest discover -s tests/ezviz -p 'test_*.py' 2>&1 | tail -3
python3 -m unittest discover -s tests -p 'test_*.py' 2>&1 | tail -3
```

  Expected: both end in `OK`. A red baseline is reported to the controller before any change.

- [ ] **Step 4: D5's gate.** The spec places this gate in Task 0. Its instrument is Task 9's W5a-c scenarios, which
  need Tasks 1-8, so the build runs it in Task 9. The plan's dry runs already ran it on W-25 + this plan:
  **passed, 3 of 3: `out − launch line` = 0.499, 0.499 and 0.500 s (launch= 1.416-1.467 s) on `d54772f`; 0.491-0.500 s in both earlier runs on `9ee34ce`** (§ Dry run). If W5a-c fail in the build, do **not** invent another mark. Drop `out`: remove
  the `progress_at` line from `main._st`, the `"out"` key from the Task 3/4 tests and from W5's shape check, and
  keep the reader and `fx`. Then tell the controller; the spec must change before the build goes on.

---

### Task 1: The 60 s start budget, its pace, and the readers (D6, D7, D11 readers, D16)

**Files:**
- Modify: `spike/bin/go2rtc-config-gen.py:107`, `spike/ezviz/ezviz_source/constants.py:7,20`, `spike/ezviz/ezviz_source/rearm.py:9`, `docs/w23-findings.md:386`
- Modify (tests): `tests/test_go2rtc_config_gen.py:107-117`, `tests/ezviz/test_rearm.py:167-168`, `tests/ezviz/test_runtime.py:41-55`, `tests/ezviz/serve-ezviz.test.sh:344`, `tests/ezviz/serve-ezviz-audio.test.sh:598-599`, `tests/ezviz/k2_check.py:235`
- Create: `tests/ezviz/test_policy_w34.py`

**Interfaces:** Produces `STARTTIMEOUT_S == 60` in both modules, which Tasks 9's go2rtc scenarios rely on.

- [ ] **Step 1: Write the tests.** `test_policy_w34.py` drives `policy.decide` for 24 h with a camera that logs in
  and never delivers. It also pins that `st` keys and `logout` records change no decision: under today's policy,
  under the frozen W-23 policy (D16), and in `ledger.parse`.

<!-- block: task1.test -->
```diff
diff --git a/tests/ezviz/k2_check.py b/tests/ezviz/k2_check.py
index 241351d..f7717e6 100644
--- a/tests/ezviz/k2_check.py
+++ b/tests/ezviz/k2_check.py
@@ -240,6 +240,8 @@ def main(argv=None) -> int:
         (work / "data" / "ezviz" / "cameras").symlink_to(Path(a.camdir).resolve())
         line = "exec:%s/bin/ezviz-source %s {output}%s#killsignal=15#killtimeout=5" % (
             snap, a.name, " audio" if a.switch == "on" else "")
+        if C.STARTTIMEOUT_S != 30:                       # W-34 D6: the generator's line has #starttimeout=60
+            line += "#starttimeout=%d" % C.STARTTIMEOUT_S
         (work / "g.yaml").write_text('log: {exec: debug}\napi: {listen: "127.0.0.1:API_PORT"}\n'
                                      'rtsp: {listen: "127.0.0.1:RTSP_PORT"}\nwebrtc: {listen: ""}\nsrtp: {listen: ""}\n'
                                      'streams:\n  %s: "%s"\n' % (a.name, line))
diff --git a/tests/ezviz/serve-ezviz-audio.test.sh b/tests/ezviz/serve-ezviz-audio.test.sh
index b63a581..93fe8c9 100644
--- a/tests/ezviz/serve-ezviz-audio.test.sh
+++ b/tests/ezviz/serve-ezviz-audio.test.sh
@@ -595,8 +595,10 @@ scen_S3e() {
   python3 -I "$E/gen-main.py" --rtsp-access=loopback --marker-dir="$E/mk.main" spike/config/go2rtc.yaml.in \
     "$E/config.yml" "$E/snap" "$E/gen.main.yaml" "$E/data/ezviz/cameras" > "$E/gen.main.log" 2>&1
   gh=$(python3 -I "$T/t.py" gen "$E/gen.head.yaml"); gm=$(python3 -I "$T/t.py" gen "$E/gen.main.yaml")
+  # W-34 D6 appends #starttimeout=60 on purpose: the two are compared without it, until W-34 is on origin/main too
   check "S3(e): the generator's line for the camera equals origin/main's [head: $gh; origin/main: $gm]" \
-    "1 exec:$E/snap/bin/ezviz-source cam1 {output}#killsignal=15#killtimeout=5|video" "$([ "$gh" = "$gm" ] && echo 1 || echo 0) $gh"
+    "1 exec:$E/snap/bin/ezviz-source cam1 {output}#killsignal=15#killtimeout=5#starttimeout=60|video" \
+    "$([ "${gh/'#starttimeout=60'/}" = "${gm/'#starttimeout=60'/}" ] && echo 1 || echo 0) $gh"
   # that line, run: the ffmpeg child's argv is child_argv(ff, url, "rtp")
   line=${gh%|*}; g2rcfg "$E" "$line" preload; start_g2r "$E"
   wait_until 60 published "$E"
diff --git a/tests/ezviz/serve-ezviz.test.sh b/tests/ezviz/serve-ezviz.test.sh
index 830a05c..a781ba4 100755
--- a/tests/ezviz/serve-ezviz.test.sh
+++ b/tests/ezviz/serve-ezviz.test.sh
@@ -341,7 +341,7 @@ scen_A() {
   c=$( { logs "$E"; cat "$E/data/go2rtc.yaml"; } | grep -c S2OPCANARY)
   # N7 (fix wave 1): the YAML is PARSED and the stream VALUE compared; a physical-line grep breaks when a long path makes the dumper wrap the scalar.
   y=$(python3 -I -c 'import sys, yaml; d = yaml.safe_load(open(sys.argv[1])); s = (d.get("streams") or d.get("go2rtc", {}).get("streams") or {}); print(1 if s.get("cam1") == sys.argv[2] else 0)' \
-        "$E/data/go2rtc.yaml" "exec:$E/snap/bin/ezviz-source cam1 {output}#killsignal=15#killtimeout=5")
+        "$E/data/go2rtc.yaml" "exec:$E/snap/bin/ezviz-source cam1 {output}#killsignal=15#killtimeout=5#starttimeout=60")
   h=$(helpers "$pg" cam1); lg=$(st "$E" $S logins_ok)
   check "5 (N7): operator cam1 in config.yml dropped with a redacted warning; 1 helper, 1 login [warnings=$w canary hits in logs+yaml=$c exec-only cam1=$y helpers=$h logins=$lg]" \
     "1 0 1 1 1" "$w $c $y $h $lg"
diff --git a/tests/ezviz/test_policy_w34.py b/tests/ezviz/test_policy_w34.py
new file mode 100644
index 0000000..3d9ea10
--- /dev/null
+++ b/tests/ezviz/test_policy_w34.py
@@ -0,0 +1,87 @@
+"""W-34 D7 (the pace of a dead start at 60 s) and D1/D11/D16 (the readers ignore `st` and `logout`). Pure functions."""
+import _path  # noqa: F401
+import json
+import unittest
+
+from ezviz_source import ledger, limits, policy
+
+ST = {"imp": 180, "rsa": 240, "hk": 35, "c": [[430, 6]] + [[995 + 15 * i, 4] for i in range(10)], "pk": 1890}
+
+
+def rec(t, ev, dur=None, **kw):
+    return dict({"t": t, "ev": ev, "dur": dur}, **kw)
+
+
+def dead_starts(start_s: float, hours: float = 24) -> list:
+    """Attempt times of a camera that logs in and never delivers: each start ends start_s after its attempt as
+    start_timeout (a P2 end, a rung); the next attempt is the earliest time policy.decide allows after that end."""
+    recs, t, times = [], 0.0, []
+    while t < hours * 3600:
+        times.append(t)
+        recs += [rec(t, "attempt"), rec(t + 1, "login_ok"), rec(t + start_s, "start_timeout", start_s)]
+        end = t + start_s
+        d = policy.decide(recs, end, latch_file=False, limits=limits.DEFAULT)
+        t = end if d.allow else d.next_allowed
+    return times
+
+
+class PaceTest(unittest.TestCase):                                         # D7
+    def test_60_s_starts(self):
+        times = dead_starts(60)
+        self.assertEqual([round(x) for x in times if x < 3600], [0, 120, 480, 1440, 2400, 3360])
+        self.assertEqual(len(times), 92)
+
+    def test_35_s_starts_as_w33_counted(self):                              # W-33 §4's model, for comparison
+        times = dead_starts(35)
+        self.assertEqual([round(x) for x in times if x < 3600], [0, 95, 430, 1365, 2300, 3235])
+        self.assertEqual(len(times), 94)
+
+
+class ReadersIgnoreTest(unittest.TestCase):                                # D1, D11, D16
+    def p3(self, a, **end_extra):
+        return [rec(a, "attempt"), rec(a + 2, "login_ok"), rec(a + 9, "published"),
+                rec(a + 70, "stop", 70.0, **end_extra)]
+
+    def test_st_changes_no_decision(self):
+        for recs_of in (lambda a, **k: self.p3(a, **k),
+                        lambda a, **k: [rec(a, "attempt"), rec(a + 2, "login_ok"),
+                                        rec(a + 60, "start_timeout", 60.0, **k)]):
+            plain, with_st = recs_of(1000.0), recs_of(1000.0, st=ST)
+            for now in (1061.0, 1100.0, 5000.0):
+                self.assertEqual(policy.decide(plain, now, latch_file=False, limits=limits.DEFAULT),
+                                 policy.decide(with_st, now, latch_file=False, limits=limits.DEFAULT))
+
+    def test_logout_records_change_no_decision(self):                      # D11, review N5
+        a = 1000.0
+        base = self.p3(a) + [rec(a + 60, "attempt")]                         # stop has no ladder wait: next at +60
+        late = self.p3(a) + [rec(a + 60, "attempt"), rec(a + 70.5, "logout", 0.4, res="tmo", sent=1, a=a)]
+        early = self.p3(a) + [rec(a + 70.5, "logout", 0.05, res="ok", sent=1, a=a), rec(a + 60.1, "attempt")]
+        for recs in (late, early):
+            for now in (a + 61, a + 200, a + 7200):
+                got = policy.decide(recs, now, latch_file=False, limits=limits.DEFAULT)
+                want = policy.decide(base, now, latch_file=False, limits=limits.DEFAULT)
+                self.assertEqual((got.allow, got.cls, got.attempts_in_window), (want.allow, want.cls, want.attempts_in_window))
+        self.assertEqual(policy.phase_of_open_session(late), "P1")          # the logout does not close the new session
+        self.assertIsNone(policy.phase_of_open_session(self.p3(a) + [rec(a + 70.5, "logout", 0.05, res="ok", sent=1, a=a)]))
+
+    def test_ledger_parses_st_and_logout(self):
+        recs = self.p3(1000.0, st=ST) + [rec(1070.5, "logout", 0.05, res="ok", sent=1, a=1000.0)]
+        data = b"".join((json.dumps(r, separators=(",", ":")) + "\n").encode() for r in recs)
+        self.assertEqual(ledger.parse(data), recs)
+
+
+class RollbackTest(unittest.TestCase):                                     # D16, review N9: as W-27 pinned it
+    def test_frozen_w23_policy_reads_st_and_logout_as_absent(self):
+        from frozen_d495a0c import policy as frozen
+        a = 1000.0
+        plain = [rec(a, "attempt"), rec(a + 2, "login_ok"), rec(a + 60, "start_timeout", 60.0),
+                 rec(a + 200, "attempt"), rec(a + 202, "login_ok"), rec(a + 209, "published"), rec(a + 270, "stop", 70.0)]
+        marked = [dict(r, st=ST) if r["ev"] in ("start_timeout", "stop") else r for r in plain]
+        marked = marked[:3] + [rec(a + 60.4, "logout", 0.3, res="tmo", sent=1, a=a)] + marked[3:] \
+            + [rec(a + 270.2, "logout", 0.05, res="ok", sent=1, a=a + 200)]
+        for now in (a + 100, a + 271, a + 400, a + 9000):
+            self.assertEqual(frozen.decide(plain, now, latch_file=False), frozen.decide(marked, now, latch_file=False))
+
+
+if __name__ == "__main__":
+    unittest.main()
diff --git a/tests/ezviz/test_rearm.py b/tests/ezviz/test_rearm.py
index 0962531..cc955ce 100644
--- a/tests/ezviz/test_rearm.py
+++ b/tests/ezviz/test_rearm.py
@@ -164,8 +164,8 @@ class TestRound(RearmBase):
             self.assertTrue(api.put("cam2"))
         self.assertEqual(len(f.puts()), 1)
 
-    def test_default_timeout_is_75(self):
-        self.assertEqual(Api().timeout, 75)
+    def test_default_timeout_is_135(self):                              # W-34 D6: 2 x 60 + 15
+        self.assertEqual(Api().timeout, 135)
 
     def test_put_rejects_bad_name(self):
         f = self.fake()
diff --git a/tests/ezviz/test_runtime.py b/tests/ezviz/test_runtime.py
index 0e13937..48b0d05 100644
--- a/tests/ezviz/test_runtime.py
+++ b/tests/ezviz/test_runtime.py
@@ -45,15 +45,23 @@ class TestRuntime(unittest.TestCase):
         got = re.findall(r"^chosen: form=(\w+) count=(\d+) starttimeout=(\d+) timestamps=(\w+)$", doc, re.M)
         self.assertEqual(len(got), 1, "exactly one chosen: line in docs/w23-findings.md")
         form, count, start, ts = got[0]
-        self.assertEqual((C.KEEPALIVE_FORM, C.KEEPALIVE_COUNT, C.STARTTIMEOUT_S, C.TIMESTAMP_MODE),
-                         (form, int(count), int(start), ts))
+        self.assertEqual((C.KEEPALIVE_FORM, C.KEEPALIVE_COUNT, C.TIMESTAMP_MODE), (form, int(count), ts))
+        self.assertEqual(int(start), 30)                               # gate GA's history, as written
         src = (_path.PKG / "ezviz_source/constants.py").read_text()
-        for name in ("KEEPALIVE_FORM", "KEEPALIVE_COUNT", "STARTTIMEOUT_S", "TIMESTAMP_MODE"):
+        for name in ("KEEPALIVE_FORM", "KEEPALIVE_COUNT", "TIMESTAMP_MODE"):   # W-34 D6: STARTTIMEOUT_S left both
             line = [ln for ln in src.splitlines() if ln.startswith(name + " = ")]
             self.assertEqual(len(line), 1, name)
             self.assertNotIn("PROVISIONAL", line[0], name)             # settled by gate GA (Task 21)
             self.assertIn("gate GA", line[0], name)
 
+    def test_starttimeout_is_w34s(self):                               # W-34 D6, review N7
+        self.assertEqual(C.STARTTIMEOUT_S, 60)
+        src = (_path.PKG / "ezviz_source/constants.py").read_text()
+        (line,) = [ln for ln in src.splitlines() if ln.startswith("STARTTIMEOUT_S = ")]
+        self.assertIn("W-34 D6", line)
+        doc = (_path.REPO / "docs/w23-findings.md").read_text()
+        self.assertIn("W-34 D6 superseded starttimeout", doc)          # the note under the chosen: line
+
     def test_paths_from_env(self):
         with mock.patch.dict(os.environ, {"SNAP": "/s", "SNAP_DATA": "/d", "SNAP_COMMON": "/c"}):
             self.assertEqual(str(paths.camera_dir()), "/d/ezviz/cameras")
diff --git a/tests/test_go2rtc_config_gen.py b/tests/test_go2rtc_config_gen.py
index c472af9..dfebb0a 100644
--- a/tests/test_go2rtc_config_gen.py
+++ b/tests/test_go2rtc_config_gen.py
@@ -104,8 +104,8 @@ def run_main5(baseline_text, config_text, cams, extra_files=(), extra_dirs=(), s
     return rc, data, err.getvalue()
 
 
-def exec_line(name):
-    return f"exec:{SNAP}/bin/ezviz-source {name} {{output}}#killsignal=15#killtimeout=5"
+def exec_line(name):                                                     # W-34 D6: #starttimeout=60
+    return f"exec:{SNAP}/bin/ezviz-source {name} {{output}}#killsignal=15#killtimeout=5#starttimeout=60"
 
 
 class TestEzvizAudio(unittest.TestCase):                                   # W-25 Task 12
@@ -113,7 +113,7 @@ class TestEzvizAudio(unittest.TestCase):                                   # W-2
         rc, out, _ = run_main5(BASELINE, None, ["cam1", "cam2"], opts=["--ezviz-audio=cam1"])
         self.assertEqual(rc, 0)
         self.assertEqual(out["streams"]["cam1"],
-                         f"exec:{SNAP}/bin/ezviz-source cam1 {{output}} audio#killsignal=15#killtimeout=5")
+                         f"exec:{SNAP}/bin/ezviz-source cam1 {{output}} audio#killsignal=15#killtimeout=5#starttimeout=60")
         self.assertEqual(out["streams"]["cam2"], exec_line("cam2"))           # byte for byte today's
         self.assertIn("/bin/ezviz-source cam1 ", out["streams"]["cam1"])      # ha-check's prefix still matches
 
@@ -305,6 +305,9 @@ class TestEzvizEmission(unittest.TestCase):
         self.assertEqual(g.group(1), h.group(1))
         self.assertEqual(int(g.group(1)), g2r.STARTTIMEOUT_S)
 
+    def test_starttimeout_is_60(self):                                    # W-34 D6
+        self.assertEqual(g2r.STARTTIMEOUT_S, 60)
+
 
 def run_rtsp(config_text, mode=None, extra=()):
     """g2r.main() with --rtsp-access (when mode is given) and --marker-dir in the temp dir.
```

- [ ] **Step 2: Run them and see the generator, re-arm and runtime tests fail.**

<!-- run: task1.red -->
```bash
top test_go2rtc_config_gen.py 2>&1 | tail -1
ez test_rearm.py 2>&1 | tail -1
ez test_runtime.py 2>&1 | tail -1
ez test_policy_w34.py 2>&1 | tail -1
```

  Expected: `FAILED (failures=6)`: five tests that build the exec line (`exec_line()` and the audio literal now carry `#starttimeout=60`) and `test_starttimeout_is_60`; then `FAILED (failures=1)` (`75 != 135`), `FAILED (failures=1)` (`30 != 60`) and `OK`. `test_policy_w34.py` passes at once. It pins W-33's pace and the readers as they
  are, which W-34 must not change; its mutant (step 5) shows it can fail.

- [ ] **Step 3: Set the constant in both places, plus the docstring and the findings note.**

<!-- block: task1.code -->
```diff
diff --git a/docs/w23-findings.md b/docs/w23-findings.md
index a3bfed7..72319d2 100644
--- a/docs/w23-findings.md
+++ b/docs/w23-findings.md
@@ -385,6 +385,9 @@ form `extend`, count 4320 (probe-run.sh's default), 19 Nov:
 
 chosen: form=extend count=4320 starttimeout=30 timestamps=rtp
 
+Note (2026-12-10): W-34 D6 superseded starttimeout: `STARTTIMEOUT_S` is 60 since W-34 (slow-but-alive starts,
+`docs/w34-start-timeout-findings.md`). The line above stays gate GA's record.
+
 **The "rtp" mode (`mpegts.py`, `output.py`).**
 - Each access unit goes to the ffmpeg child as MPEG-TS (`-f mpegts -i pipe:0`). Its PES PTS is the RTP timestamp of
   the picture's first VCL NAL, at 90 kHz. Video only (OD4); the audio PT 104 stays unused.
diff --git a/spike/bin/go2rtc-config-gen.py b/spike/bin/go2rtc-config-gen.py
index 5ba7ba1..ae9f592 100644
--- a/spike/bin/go2rtc-config-gen.py
+++ b/spike/bin/go2rtc-config-gen.py
@@ -104,7 +104,7 @@ FORCED_API_LISTEN = "127.0.0.1:1984"
 # go2rtc's #starttimeout for the helper streams (D8, D17). Must equal STARTTIMEOUT_S in
 # spike/ezviz/ezviz_source/constants.py: this script runs on the snap's python3.11 and
 # cannot import that package, so a test compares the two as text.
-STARTTIMEOUT_S = 30
+STARTTIMEOUT_S = 60   # W-34 D6
 
 CAMERA_FILE_RE = re.compile(r"[a-z0-9_]{1,32}\.conf")
 CAMERA_NAME_RE = re.compile(r"[a-z0-9_]{1,32}")
diff --git a/spike/ezviz/ezviz_source/constants.py b/spike/ezviz/ezviz_source/constants.py
index 2fd7681..c2d7794 100644
--- a/spike/ezviz/ezviz_source/constants.py
+++ b/spike/ezviz/ezviz_source/constants.py
@@ -4,6 +4,7 @@ KEEPALIVE_FORM, KEEPALIVE_COUNT, STARTTIMEOUT_S and TIMESTAMP_MODE are set by Ta
 63-minute sessions on both real cameras), by the plan's rules; docs/w23-findings.md section A has the lines and the
 `chosen:` line these must equal (test_constants_match_findings). One part stays an estimate: KEEPALIVE_COUNT's render
 cap assumes the hub is 4 x slower than the laptop at rendering the plan; S5 measures the hub's publish time.
+W-34 D6 later set STARTTIMEOUT_S to 60 (the chosen: line keeps gate GA's 30, with a note under it).
 """
 WINDOW_S = 3600
 SPACING_S = 60
@@ -17,7 +18,7 @@ SOCKET_TIMEOUT_S = 10.0
 PUBLISH_HOLD_S = 5.0
 FFMPEG_EXIT_GRACE_S = 1.0
 ALARM_S = 4
-STARTTIMEOUT_S = 30            # gate GA: worst first_irap_s + render_s 1.674 s <= 20 s (else 45)
+STARTTIMEOUT_S = 60            # W-34 D6: slow-but-alive starts (gate GA chose 30; w23-findings keeps that line)
 KEEPALIVE_FORM = "extend"      # gate GA: 3780 s on both cameras, keepalive_failed=0
 KEEPALIVE_COUNT = 4320         # gate GA: max(4320, ceil(3780.319 / 5) = 757); render 0.248 s x 4 = 0.99 s <= 3 s
 TIMESTAMP_MODE = "rtp"         # gate GA: rtp_ts_monotonic 1.0000 (>= 0.999), p99_dev <= 2 (<= 360) on every probe
diff --git a/spike/ezviz/ezviz_source/rearm.py b/spike/ezviz/ezviz_source/rearm.py
index e2dc855..80873c0 100644
--- a/spike/ezviz/ezviz_source/rearm.py
+++ b/spike/ezviz/ezviz_source/rearm.py
@@ -6,7 +6,7 @@ nothing here is a secret, but we still never log a response body, a query string
 validated camera name, or an exception message (class names only).
 
 One request in flight, ever: the round is sequential and the client timeout is
-2 * STARTTIMEOUT_S + 15 (75 s at 30 s). A failed GET skips the round: nothing is PUT.
+2 * STARTTIMEOUT_S + 15 (135 s at 60 s, W-34 D6). A failed GET skips the round: nothing is PUT.
 """
 import argparse
 import json
```

- [ ] **Step 4: Run them and see them pass.**

<!-- run: task1.green -->
```bash
top test_go2rtc_config_gen.py 2>&1 | tail -1
ez test_rearm.py 2>&1 | tail -1
ez test_runtime.py 2>&1 | tail -1
ez test_policy_w34.py 2>&1 | tail -1
```

  Expected: four `OK` lines. The three shell-side edits (`serve-ezviz.test.sh` check 5, `serve-ezviz-audio.test.sh`
  S3(e), `k2_check.py`) are proven by those suites in Task 10.

- [ ] **Step 5: The mutants (spec mutations 4 and 5; D6's re-arm; D7's pace).**

<!-- run: task1.mutants -->
```bash
mutate spike/bin/go2rtc-config-gen.py 'STARTTIMEOUT_S = 60   # W-34 D6' 'STARTTIMEOUT_S = 30   # W-34 D6' -- top test_go2rtc_config_gen.py
mutate spike/bin/go2rtc-config-gen.py '                    line += "#starttimeout=%d" % STARTTIMEOUT_S' '                    pass' -- top test_go2rtc_config_gen.py
mutate spike/ezviz/ezviz_source/rearm.py 'timeout: float = 2 * STARTTIMEOUT_S + 15' 'timeout: float = 75' -- ez test_rearm.py
mutate spike/ezviz/ezviz_source/policy.py 'eff, e = _effect(last), last["end"]["t"]' 'eff, e = _effect(last), last["a"]' -- ez test_policy_w34.py
```

  Expected: four `mutant killed` lines. The dry run's first failing tests were `test_audio_line_only_for_listed_cameras`
  (4), `test_audio_keeps_its_place_with_a_start_timeout` (5), `test_default_timeout_is_135` (D6c) and
  `PaceTest.test_35_s_starts_as_w33_counted` (D7).

- [ ] **Step 6: Commit.**

```bash
git add -A && git commit -m "feat(ezviz): a 60 s start budget, its pace pinned, readers that ignore st and logout (W-34 D6, D7, D16)"
```

---

### Task 2: The start timeline module (D1-D4)

**Files:**
- Create: `spike/ezviz/ezviz_source/timeline.py`, `tests/ezviz/test_timeline.py`
- Modify: `spike/ezviz/ezviz_source/constants.py` (append `ST_MAX_MS`, `ST_MAX_CALLS`, `ST_MAX_BYTES`)

**Interfaces:**
- Produces `timeline.Timeline(now=time.monotonic)` with:
  - `start()`;
  - `at(key, t)`: the first mark of a key wins; `None` and an unstarted timeline are ignored;
  - `mark(key)`;
  - `dur(key, seconds)`;
  - `call(start, connect_s_or_None)`;
  - `build() -> dict | None`.
- Also `timeline.KEYS` and `timeline.clamp(v) -> int`.

- [ ] **Step 1: Write the test.**

<!-- block: task2.test -->
```diff
diff --git a/tests/ezviz/test_timeline.py b/tests/ezviz/test_timeline.py
new file mode 100644
index 0000000..4949def
--- /dev/null
+++ b/tests/ezviz/test_timeline.py
@@ -0,0 +1,117 @@
+"""W-34 D1-D4: the start timeline (`st`) builder, without a camera."""
+import _path  # noqa: F401
+import json
+import threading
+import unittest
+
+from ezviz_source import constants as C
+from ezviz_source import timeline
+
+
+class Clock:
+    def __init__(self, t: float = 100.0):
+        self.t = t
+
+    def __call__(self) -> float:
+        return self.t
+
+
+class TimelineTest(unittest.TestCase):
+    def tl(self):
+        clk = Clock()
+        t = timeline.Timeline(now=clk)
+        t.start()
+        return t, clk
+
+    def test_marks_are_ms_since_the_attempt(self):                       # D2
+        t, clk = self.tl()
+        clk.t += 0.18
+        t.mark("imp")
+        t.dur("rsa", 0.2404)
+        t.at("pk", 101.89)
+        self.assertEqual(t.build(), {"imp": 180, "rsa": 240, "pk": 1890})
+
+    def test_first_mark_wins_and_unknown_time_is_ignored(self):
+        t, clk = self.tl()
+        t.at("idr", 101.0)
+        t.at("idr", 102.0)
+        t.at("out", None)
+        self.assertEqual(t.build(), {"idr": 1000})
+
+    def test_no_marks_before_start(self):
+        t = timeline.Timeline(now=Clock())
+        t.mark("imp")
+        t.call(100.0, 0.005)
+        self.assertIsNone(t.build())
+
+    def test_calls_in_order_with_a_failed_connect(self):                 # D2: connect_ms -1 when it raised
+        t, clk = self.tl()
+        t.call(100.430, 0.0061)
+        t.call(100.995, None)
+        self.assertEqual(t.build(), {"c": [[430, 6], [995, -1]]})
+
+    def test_key_order_is_fixed(self):
+        t, clk = self.tl()
+        t.at("fx", 105.0)
+        t.call(100.5, 0.001)
+        t.dur("hk", 0.035)
+        t.mark("imp")
+        self.assertEqual(list(t.build()), ["imp", "hk", "c", "fx"])
+
+    def test_clamp_out_of_range_values(self):                            # D4, review S7: above 600000 and below 0
+        t, clk = self.tl()
+        t.dur("rsa", 9999.0)                                             # 9 999 000 ms
+        t.dur("hk", -0.5)
+        t.at("pk", 99.0)                                                 # before the attempt: -1000 ms
+        t.at("idr", 100.0 + 700.0)                                       # 700 000 ms
+        t.call(100.0 + 900.0, 650.0)
+        t.call(50.0, -1.0)
+        st = t.build()
+        self.assertEqual((st["rsa"], st["hk"], st["pk"], st["idr"]), (C.ST_MAX_MS, 0, 0, C.ST_MAX_MS))
+        self.assertEqual(st["c"], [[C.ST_MAX_MS, C.ST_MAX_MS], [0, 0]])
+        self.assertEqual(C.ST_MAX_MS, 600000)
+
+    def test_at_most_12_calls(self):                                      # D4, R1: 11 + one lazy reconnect
+        t, clk = self.tl()
+        for i in range(15):
+            t.call(100.0 + i, 0.001)
+        self.assertEqual(len(t.build()["c"]), 12)
+        self.assertEqual(C.ST_MAX_CALLS, 12)
+
+    def test_worst_case_fits_384_bytes(self):                             # D4
+        t, clk = self.tl()
+        for k in ("imp", "pk", "idr", "out", "fx"):
+            t.at(k, 100.0 + 9999.0)
+        for k in ("rsa", "hk"):
+            t.dur(k, 9999.0)
+        for i in range(12):
+            t.call(100.0 + 9999.0, 9999.0)
+        n = len(json.dumps(t.build(), separators=(",", ":")))
+        print(f"evidence - st at the clamp, 12 pairs: {n} bytes", file=__import__("sys").stderr)
+        self.assertLessEqual(n, C.ST_MAX_BYTES)
+        self.assertEqual(C.ST_MAX_BYTES, 384)
+
+    def test_only_fixed_keys_and_integers(self):                          # D1 privacy, by construction
+        t, clk = self.tl()
+        for k in ("imp", "pk", "idr", "out", "fx"):
+            t.mark(k)
+        for k in ("rsa", "hk"):
+            t.dur(k, 0.01)
+        t.call(100.0, 0.001)
+        st = t.build()
+        self.assertLessEqual(set(st), set(timeline.KEYS))
+        flat = [v for k, v in st.items() if k != "c"] + [x for p in st["c"] for x in p]
+        self.assertTrue(all(type(v) is int for v in flat), st)
+
+    def test_calls_from_two_threads(self):                                # the keepalive thread may call the factory
+        t, clk = self.tl()
+        ths = [threading.Thread(target=lambda: [t.call(100.0, 0.001) for _ in range(50)]) for _ in range(4)]
+        for th in ths:
+            th.start()
+        for th in ths:
+            th.join()
+        self.assertEqual(len(t.build()["c"]), 12)
+
+
+if __name__ == "__main__":
+    unittest.main()
```

- [ ] **Step 2: Run it and see it fail.**

<!-- run: task2.red -->
```bash
ez test_timeline.py 2>&1 | grep -m1 -E "ImportError|cannot import"; ez test_timeline.py 2>&1 | tail -1
```

  Expected: `ImportError: Failed to import test module: test_timeline`, then `FAILED (errors=1)`.

- [ ] **Step 3: Write the module and the bounds.**

<!-- block: task2.code -->
```diff
diff --git a/spike/ezviz/ezviz_source/constants.py b/spike/ezviz/ezviz_source/constants.py
index c2d7794..ba3b0cc 100644
--- a/spike/ezviz/ezviz_source/constants.py
+++ b/spike/ezviz/ezviz_source/constants.py
@@ -34,3 +34,6 @@ AUDIO_CHANNELS = 1             # gate GB (Task 15)
 AUDIO_CLOCK = "arrival"        # gate GB (Task 15)
 AUDIO_BITRATE = 32000          # gate GB (Task 15)
 AUDIO_GAP_S = 1.0              # gate GB (Task 15)
+ST_MAX_MS = 600000             # W-34 D4: every st value is clamped to 0..600000 ms
+ST_MAX_CALLS = 12              # W-34 D4, R1: login + 10 plan steps + one lazy reconnect
+ST_MAX_BYTES = 384             # W-34 D4: the serialized st
diff --git a/spike/ezviz/ezviz_source/timeline.py b/spike/ezviz/ezviz_source/timeline.py
new file mode 100644
index 0000000..45c49da
--- /dev/null
+++ b/spike/ezviz/ezviz_source/timeline.py
@@ -0,0 +1,68 @@
+"""W-34 D1-D4: one session's start timeline, written as the end record's `st` key. Stdlib only.
+
+Marks are integer milliseconds since the session's `attempt`, on the monotonic clock; `rsa` and `hk` are durations in
+milliseconds. `c` lists the socket factory's calls in order as [start_ms, connect_ms] (connect_ms -1: the connect
+raised): call 1 is the login socket, calls 2-11 the plan's 10 steps, call 12 room for one lazy reconnect. Every value
+is clamped to 0..ST_MAX_MS, calls past ST_MAX_CALLS are dropped, and the serialized object is at most ST_MAX_BYTES
+(D4). Only the fixed KEYS and integers: no host, serial, login, IP or key, by construction (D1).
+"""
+import json
+import threading
+import time
+
+from . import constants as C
+
+KEYS = ("imp", "rsa", "hk", "c", "pk", "idr", "out", "fx")
+
+
+def clamp(v) -> int:
+    return max(0, min(C.ST_MAX_MS, int(round(v))))
+
+
+class Timeline:
+    def __init__(self, now=time.monotonic):
+        self._now = now
+        self.t0 = None
+        self._marks = {}
+        self._calls = []
+        self._lock = threading.Lock()         # the keepalive thread may reach the socket factory too
+
+    def start(self) -> None:
+        """The session's attempt: the time base (called inside gate.admit's critical section)."""
+        self.t0 = self._now()
+
+    def at(self, key: str, t) -> None:
+        """Mark `key` at monotonic time `t`; the first mark of a key wins, None and an unstarted timeline are ignored."""
+        if self.t0 is not None and t is not None and key not in self._marks:
+            self._marks[key] = (t - self.t0) * 1000.0
+
+    def mark(self, key: str) -> None:
+        self.at(key, self._now())
+
+    def dur(self, key: str, seconds: float) -> None:
+        if key not in self._marks:
+            self._marks[key] = seconds * 1000.0
+
+    def call(self, start: float, connect_s) -> None:
+        """One factory call: its monotonic start and its connect time in seconds, or None if the connect raised."""
+        if self.t0 is None:
+            return
+        with self._lock:
+            if len(self._calls) < C.ST_MAX_CALLS:
+                self._calls.append([clamp((start - self.t0) * 1000.0),
+                                    -1 if connect_s is None else clamp(connect_s * 1000.0)])
+
+    def build(self):
+        """The `st` object, or None when nothing was marked."""
+        with self._lock:
+            calls = [list(p) for p in self._calls]
+        st = {}
+        for k in KEYS:
+            if k == "c":
+                if calls:
+                    st["c"] = calls
+            elif k in self._marks:
+                st[k] = clamp(self._marks[k])
+        while st.get("c") and len(json.dumps(st, separators=(",", ":"))) > C.ST_MAX_BYTES:
+            st["c"].pop()                     # unreachable with the fixed keys (287 bytes at the clamp); a guard
+        return st or None
```

- [ ] **Step 4: Run it and see it pass.**

<!-- run: task2.green -->
```bash
ez test_timeline.py 2>&1 | grep evidence; ez test_timeline.py 2>&1 | tail -1
```

  Expected: `evidence - st at the clamp, 12 pairs: 287 bytes`, then `OK`.

- [ ] **Step 5: The mutant (spec mutation 2).**

<!-- run: task2.mutants -->
```bash
mutate spike/ezviz/ezviz_source/timeline.py '    return max(0, min(C.ST_MAX_MS, int(round(v))))' '    return int(round(v))' -- ez test_timeline.py
```

  Expected: `mutant killed` (`test_clamp_out_of_range_values`).

- [ ] **Step 6: Commit.**

```bash
git add -A && git commit -m "feat(ezviz): the start timeline, bounded to 12 calls, 600000 ms and 384 bytes (W-34 D1-D4)"
```

---

### Task 3: The helper marks the start and writes `st` (D1-D3)

**Files:**
- Modify: `spike/ezviz/ezviz_source/main.py` (`Helper.__init__`, `on_attempt`, `on_login_ok` (hook `pause_login_ok`, rev 2, C1), `run`, new `_st`, `end`), `camera.py` (`CameraSession.__init__`, `_factory`, `__enter__`, `packets`), `output.py` (`first_idr_at`), `signals.py` (hook `raise_st`)
- Create: `tests/ezviz/test_helper_w34.py`
- Modify (test): `tests/ezviz/test_helper_s1.py:228` (the stand-in session takes `timeline=`)

**Interfaces:**
- Consumes Task 2's `Timeline`.
- Produces:
  - `CameraSession(cam, *, plan, timeout, on_login_ok, timeline=None)`;
  - `Helper.tl`;
  - `Helper._st() -> dict | None`;
  - `Output.first_idr_at`, a property.

- [ ] **Step 1: Write the tests.** Two of them pin the timeline's frame, not only its keys:
  - *(rev 2, C1)* `test_call_2_starts_after_the_login_ok_hook` pins N3. A `pause_login_ok` hook sleeps 2 s inside
    `on_login_ok`. That pause must show in `hk` (≥ 2000 ms), and not in the gap between call 2's start and call 3's
    (< 1000 ms).
  - *(rev 2, C2)* `assertGreater(st["imp"], 0)` in `test_normal_start_writes_st_with_11_calls` pins the time base.
    Every mark counts from the attempt, and pyEzvizApi's import alone takes about 200 ms. The review's optional check,
    `published.t − attempt.t` against `idr`, is left out. A timeline restarted at the import shifts `idr` by only
    that same ~200 ms, which is inside the jitter such a window would need, so `imp > 0` is the sharper pin.

<!-- block: task3.test -->
```diff
diff --git a/tests/ezviz/test_helper_s1.py b/tests/ezviz/test_helper_s1.py
index 9f33f14..35beeba 100644
--- a/tests/ezviz/test_helper_s1.py
+++ b/tests/ezviz/test_helper_s1.py
@@ -229,7 +229,7 @@ class KeepaliveFailedEndsTheSession(unittest.TestCase):
     class Session:
         made = []
 
-        def __init__(self, cam, *, plan, timeout, on_login_ok):
+        def __init__(self, cam, *, plan, timeout, on_login_ok, timeline=None):     # W-34: the start timeline
             self.served, self.sampled, self.exited = 0, 0, False
             type(self).made.append(self)
 
diff --git a/tests/ezviz/test_helper_w34.py b/tests/ezviz/test_helper_w34.py
new file mode 100644
index 0000000..ee77f16
--- /dev/null
+++ b/tests/ezviz/test_helper_w34.py
@@ -0,0 +1,72 @@
+"""W-34: the start timeline on the end record (D1-D3) and the clean logout (D8-D11), with real helper runs."""
+import _path  # noqa: F401
+import sys
+import unittest
+
+from fixtures import Helper, HelperCase
+from ezviz_source import main
+
+ENDS = ("stop", "start_timeout", "session_end", "output_end", "net_fail", "auth_fail")
+
+
+class StOnEndRecord(HelperCase):
+    def end_of(self, h):
+        return next(r for r in h.new() if r["ev"] in ENDS)
+
+    def test_normal_start_writes_st_with_11_calls(self):                 # D1, D2, R1; mutations 1 and 3
+        h = Helper(self.tmp, "cam1", [])
+        h.wait_ev("published", 30)
+        h.term()
+        h.wait_exit(10)
+        end = self.end_of(h)
+        self.assertEqual((end["ev"], set(end)), ("stop", {"t", "ev", "dur", "st"}), end)   # st, never a why
+        st = end["st"]
+        self.assertEqual(len(st["c"]), 11, st)                           # the login + the plan's 10 steps
+        for k in ("imp", "rsa", "hk", "pk", "idr"):
+            self.assertIn(k, st)
+        self.assertGreater(st["imp"], 0, st)          # (rev 2, C2) the time base is the attempt: the import takes time
+        starts = [p[0] for p in st["c"]]
+        self.assertEqual(starts, sorted(starts))
+        self.assertTrue(all(p[1] >= 0 for p in st["c"]), st)
+        self.assertLess(st["imp"], starts[0])
+        self.assertLessEqual(starts[-1], st["pk"])
+        self.assertLessEqual(st["pk"], st["idr"])
+        print(f"evidence - normal start st: {st}", file=sys.stderr)
+
+    def test_call_2_starts_after_the_login_ok_hook(self):                # (rev 2, C1) D2, N3; mutant N3
+        h = Helper(self.tmp, "cam1", [], hooks="pause_login_ok")           # the hook sleeps 2 s before login_ok
+        h.wait_ev("published", 30)
+        h.term()
+        h.wait_exit(10)
+        st = self.end_of(h)["st"]
+        self.assertGreaterEqual(st["hk"], 2000, st)                       # the pause is the hook's duration...
+        self.assertLess(st["c"][2][0] - st["c"][1][0], 1000, st)          # ...and not in call 2's start
+
+    def test_a_raising_builder_keeps_the_end_record(self):              # D3 and its mutation
+        h = Helper(self.tmp, "cam1", [], hooks="raise_st")
+        h.wait_ev("published", 30)
+        h.term()
+        h.wait_exit(10)
+        self.assertEqual(h.rc, 0)
+        end = self.end_of(h)
+        self.assertEqual((end["ev"], set(end)), ("stop", {"t", "ev", "dur"}), end)
+
+    def test_rejected_login_st_has_one_call(self):                       # D1: every end the helper writes
+        h = Helper(self.tmp, "cam1", ["--reject"])
+        h.wait_exit(30)
+        end = self.end_of(h)
+        self.assertEqual(end["ev"], "auth_fail")
+        self.assertEqual(len(end["st"]["c"]), 1)
+        self.assertNotIn("pk", end["st"])
+
+
+class StBuilder(unittest.TestCase):
+    def test_a_bad_mark_gives_no_st(self):                                # D3: the record never depends on st
+        h = main.Helper("cam1", "rtsp://127.0.0.1:1/x")
+        h.tl.start()
+        h.tl._marks["pk"] = "not a number"
+        self.assertIsNone(h._st())
+
+
+if __name__ == "__main__":
+    unittest.main()
```

- [ ] **Step 2: Run them and see them fail.**

<!-- run: task3.red -->
```bash
ez test_helper_w34.py 2>&1 | grep -E '^(FAIL|ERROR):|Error:' | cut -c1-150; ez test_helper_w34.py 2>&1 | tail -1
```

  Expected: `AttributeError: 'Helper' object has no attribute 'tl'`, `KeyError: 'st'` twice (the rejected login and the `pause_login_ok` run), and `Tuples differ: ('stop', {…}) != ('stop', {…, 'st'})`; `FAILED (failures=1, errors=3)`.

- [ ] **Step 3: Add the marks.** The factory times each `create_connection`. Call 2's start is taken after the
  `login_ok` hook (N3). `on_login_ok` gets the inert test hook `pause_login_ok` before its ledger write (rev 2, C1). `st` is built inside `end()`'s retry loop, before the critical section, so a
  `Terminating` during the build is reclassified like any other.

<!-- block: task3.code -->
```diff
diff --git a/spike/ezviz/ezviz_source/camera.py b/spike/ezviz/ezviz_source/camera.py
index 686f32e..86ebb90 100644
--- a/spike/ezviz/ezviz_source/camera.py
+++ b/spike/ezviz/ezviz_source/camera.py
@@ -23,6 +23,7 @@ from pyezvizapi.streaming.local.session import (
     open_hcnetsdk_command_port_generated_multi_socket_stream,
 )
 
+from . import timeline as _timeline
 from .camfile import Camera
 
 LOGIN_FAILED = "HCNetSDK command-port login failed"     # hcnetsdk/discovery.py L436
@@ -78,9 +79,10 @@ class _HookFailed(BaseException):
 class CameraSession:
     """One login and one plan run against one camera. Not reusable."""
 
-    def __init__(self, cam: Camera, *, plan, timeout: float, on_login_ok: Callable[[], None]):
+    def __init__(self, cam: Camera, *, plan, timeout: float, on_login_ok: Callable[[], None], timeline=None):
         self.logged_in = False
         self._on_login_ok = on_login_ok
+        self._tl = timeline if timeline is not None else _timeline.Timeline()   # W-34 D2: rsa, hk, c, pk
         endpoint = HcNetSdkLanEndpoint(serial=cam.serial, host=cam.host, command_port=cam.port)
         self._stream = open_hcnetsdk_command_port_generated_multi_socket_stream(
             endpoint, plan, password=cam.login, username="admin", timeout=timeout, socket_factory=self._factory)
@@ -93,15 +95,26 @@ class CameraSession:
         # (client.connect() reconnects on demand); the hook is latched by logged_in, so that is harmless.
         if not self.logged_in and self._stream.login_session is not None:
             self.logged_in = True
+            h0 = time.monotonic()
             try:
                 self._on_login_ok()
             except Exception as e:  # noqa: BLE001 - carried past the library's step wrapping, re-raised as is
                 raise _HookFailed(e) from None
-        return socket.create_connection(address, timeout)
+            self._tl.dur("hk", time.monotonic() - h0)              # W-34 N3: call 2's start is after the hook
+        t0 = time.monotonic()
+        try:
+            sock = socket.create_connection(address, timeout)
+        except BaseException:
+            self._tl.call(t0, None)
+            raise
+        self._tl.call(t0, time.monotonic() - t0)                   # W-34 D2: [start, connect] per call
+        return sock
 
     def __enter__(self) -> "CameraSession":
         try:
+            t0 = time.monotonic()
             self._stream.prepare_startup()      # the RSA key, as iter_packets() would do (session.py L1593)
+            self._tl.dur("rsa", time.monotonic() - t0)
             self._stream.start()                # login + plan + first media (P1)
         except _HookFailed as h:
             hook_err = h.err
@@ -117,6 +130,7 @@ class CameraSession:
 
     def packets(self) -> Iterator[bytes]:
         for pkt in self._stream.iter_packets():
+            self._tl.mark("pk")                 # W-34 D2: the first media packet (later marks are ignored)
             yield pkt.body
 
     def keepalive_failed(self) -> bool:
diff --git a/spike/ezviz/ezviz_source/main.py b/spike/ezviz/ezviz_source/main.py
index 1cc4073..946b0ea 100644
--- a/spike/ezviz/ezviz_source/main.py
+++ b/spike/ezviz/ezviz_source/main.py
@@ -11,7 +11,7 @@ import signal
 import sys
 import time
 
-from . import aac, annexb, gate, ledger, output, paths, signals
+from . import aac, annexb, gate, ledger, output, paths, signals, timeline
 from . import constants as C
 from .audio import AudioTrack
 
@@ -30,6 +30,7 @@ class Helper:
         self.phase, self.attempt_t, self.lp = "P0", None, None
         self.cam, self.sess, self.out = None, None, None
         self.why = None                                   # (ev, why) a watchdog chose (W-27 D5)
+        self.tl = timeline.Timeline()                     # W-34 D2: the start timeline, time base = the attempt
 
     # --- records -----------------------------------------------------------------------------------------
     def _append(self, ev: str, *, dur=None, **extra) -> None:
@@ -38,8 +39,10 @@ class Helper:
 
     def on_attempt(self, t: float, lp) -> None:          # called by gate.admit inside its critical section
         self.phase, self.attempt_t, self.lp = "P1", t, lp
+        self.tl.start()
 
     def on_login_ok(self) -> None:                        # P2: the factory's 2nd call (plan P2)
+        signals.hook("pause_login_ok")                    # W-34 N3 test (rev 2, C1): a slow hook lands in st.hk
         with signals.critical():
             self._append("login_ok")
             self.phase = "P2"                             # SF2: before the section can raise
@@ -83,10 +86,11 @@ class Helper:
         camera = None
         try:
             from . import camera                          # pyezvizapi is imported only now (N5)
+            self.tl.mark("imp")
             camera.silence_library_logging()
             plan = camera.build_plan(C.KEEPALIVE_FORM, C.KEEPALIVE_COUNT)
             self.sess = camera.CameraSession(self.cam, plan=plan, timeout=C.SOCKET_TIMEOUT_S,
-                                             on_login_ok=self.on_login_ok)
+                                             on_login_ok=self.on_login_ok, timeline=self.tl)
             reasm, aus, last_ka = annexb.Reassembler(), annexb.AccessUnits(), 0.0
             last_au = time.monotonic()                        # W-27 D3: the last AU handed to write_au
             with self.sess:
@@ -149,6 +153,16 @@ class Helper:
         except Exception:                                    # noqa: BLE001
             return ""
 
+    def _st(self):
+        """W-34 D3: the end record's st, built before its critical section; None on any error (the record goes on)."""
+        try:
+            if self.out is not None:
+                self.tl.at("idr", self.out.first_idr_at)
+            signals.hook("raise_st")                         # W-34 D3 test
+            return self.tl.build()
+        except Exception:                                    # noqa: BLE001
+            return None
+
     def _close(self) -> None:
         """The camera session only (R2-N3): ffmpeg is closed by end(), after the record (D17 order)."""
         signals.hook("pause_close")                          # L1 test: widen the window for a 2nd SIGTERM
@@ -165,6 +179,7 @@ class Helper:
             while True:
                 try:
                     signals.hook("pause_end")                # R2-N9 test: a SIGTERM before the section
+                    st = self._st()                          # W-34 D3: inside the retry, before the section
                     with signals.critical():
                         signals.mark_ended()
                         t = time.time()
@@ -172,6 +187,8 @@ class Helper:
                             r = {"t": t, "ev": ev, "dur": round(t - self.attempt_t, 3)}
                             if self._why(ev) is not None:
                                 r["why"] = self._why(ev)
+                            if st:
+                                r["st"] = st                 # W-34 D1
                             L.append(r)
                             if ev == "auth_fail":            # E2: the latch, in the same section (P9)
                                 gate.write_latch(paths.state_dir(), self.name)
diff --git a/spike/ezviz/ezviz_source/output.py b/spike/ezviz/ezviz_source/output.py
index 058ad28..e9143b6 100644
--- a/spike/ezviz/ezviz_source/output.py
+++ b/spike/ezviz/ezviz_source/output.py
@@ -163,6 +163,11 @@ class Output:
             view = view[n:]
             deadline = time.monotonic() + OUTPUT_STALL_S       # progress restarts the clock (D2)
 
+    @property
+    def first_idr_at(self):
+        """W-34 D2: the monotonic time the first IDR was written to ffmpeg, or None."""
+        return self._first_idr
+
     def published_due(self) -> bool:
         if self._reported or self._first_idr is None:
             return False
diff --git a/spike/ezviz/ezviz_source/signals.py b/spike/ezviz/ezviz_source/signals.py
index 7a3a4fb..b6bd8f8 100644
--- a/spike/ezviz/ezviz_source/signals.py
+++ b/spike/ezviz/ezviz_source/signals.py
@@ -87,6 +87,8 @@ def hook(name: str) -> None:
         return
     if name == "enospc_append":
         raise OSError(errno.ENOSPC, "test hook")
+    if name == "raise_st":                              # W-34 D3: a builder that raises
+        raise RuntimeError("test hook")
     if name == "stall_close":
         time.sleep(60)
     elif name == "pause_close":
```

- [ ] **Step 4: Run them and see them pass.**

<!-- run: task3.green -->
```bash
ez test_helper_w34.py 2>&1 | tail -1
ez test_helper_s1.py -k KeepaliveFailed 2>&1 | tail -1
```

  Expected: `OK` twice. A normal start logs one line like
  `evidence - normal start st: {'imp': 228, 'rsa': 69, 'hk': 14, 'c': [[302, 1], [517, 0], …], 'pk': 524, 'idr': 564}`.

- [ ] **Step 5: The mutants (spec mutations 1 and 3; D3's; N3 and R8, rev 2).** Spec mutation 3 (`st` written
  through `why`) is killed by the key-set assertion `set(end) == {"t", "ev", "dur", "st"}` in
  `test_normal_start_writes_st_with_11_calls`, which is stronger than the `ends=` line spec D14 item 3 names
  (rev 2, N2).

<!-- run: task3.mutants -->
```bash
mutate spike/ezviz/ezviz_source/camera.py '        self._tl.call(t0, time.monotonic() - t0)                   # W-34 D2: [start, connect] per call' '        pass' -- ez test_helper_w34.py -k test_normal_start
mutate spike/ezviz/ezviz_source/main.py '                                r["st"] = st                 # W-34 D1' '                                r["why"] = str(st)' -- ez test_helper_w34.py -k test_normal_start
mutate spike/ezviz/ezviz_source/main.py '        except Exception:                                    # noqa: BLE001
            return None' '        finally:
            pass' -- ez test_helper_w34.py -k raising
mutate spike/ezviz/ezviz_source/camera.py '        t0 = time.monotonic()
        try:
            sock = socket.create_connection(address, timeout)' '        t0 = locals().get("h0", time.monotonic())
        try:
            sock = socket.create_connection(address, timeout)' -- ez test_helper_w34.py -k test_call_2_starts
mutate spike/ezviz/ezviz_source/main.py '            self.tl.mark("imp")' '            self.tl.start(); self.tl.mark("imp")' -- ez test_helper_w34.py -k test_normal_start
```

  Expected: five `mutant killed` lines. The last two are new in rev 2:
  - Mutant N3 (the review's R5): call 2's start is taken at the hook's start. The dry run printed
    `2013 not less than 1000`.
  - Mutant R8: the timeline restarts at the import. The dry run printed `0 not greater than 0`.
  Both survived rev 1's tests (A4 §5).

- [ ] **Step 6: Commit.**

```bash
git add -A && git commit -m "feat(ezviz): every end record carries the start timeline st (W-34 D1-D3)"
```

---

### Task 4: ffmpeg's push time and exit time (D5)

**Files:**
- Modify: `spike/ezviz/ezviz_source/output.py` (`PROGRESS`, `child_argv`, `Output.__init__`, new `_drain`, new `exit_seen`, three `poll()` checks), `main.py` (`_st` marks `out`, `fx`)
- Modify (tests): `tests/ezviz/fakeffmpeg.py` (knobs `FAKEFF_PROGRESS_AFTER_S`, `FAKEFF_PROGRESS_FLOOD`, `FAKEFF_FLOODED`), `tests/ezviz/test_output.py:139-151,285`, `tests/ezviz/test_helper_w34.py`
- Create: `tests/ezviz/test_output_w34.py`

**Interfaces:**
- Produces:
  - `output.PROGRESS`;
  - `Output.progress_at`: monotonic time, or `None`;
  - `Output.exit_seen()`: monotonic time, or `None`.

- [ ] **Step 1: Write the tests and the fake ffmpeg knobs.**

<!-- block: task4.test -->
```diff
diff --git a/tests/ezviz/fakeffmpeg.py b/tests/ezviz/fakeffmpeg.py
index c0a7778..8c4eac7 100644
--- a/tests/ezviz/fakeffmpeg.py
+++ b/tests/ezviz/fakeffmpeg.py
@@ -7,6 +7,9 @@ W-27 knobs: FAKEFF_PIPE_SZ (bytes; F_SETPIPE_SZ on stdin at start, loud exit 70
 that), FAKEFF_READY (a file created once start-up, the pipe size included, is done), FAKEFF_STOP_READ_AFTER_S (that
 long after the first byte read it stops reading and stays alive), FAKEFF_STOPPED (a file that gets time.time() when
 it stops reading), FAKEFF_READ_CHUNK + FAKEFF_READ_EVERY_S (a slow reader: one os.read(0, chunk) per interval).
+W-34 knobs: FAKEFF_PROGRESS_AFTER_S (a `-progress pipe:1` block on stdout every 0.5 s: frame=0 until that long after
+start, then frame=1, 2, ...), FAKEFF_PROGRESS_FLOOD (bytes of unparsable `frame=x` lines on stdout at start) and
+FAKEFF_FLOODED (a file created once the flood is written).
 """
 import fcntl
 import json
@@ -36,6 +39,14 @@ if pipe_sz:
         sys.exit(70)
 if os.environ.get("FAKEFF_READY"):
     open(os.environ["FAKEFF_READY"], "w").close()
+flood = int(os.environ.get("FAKEFF_PROGRESS_FLOOD") or 0)
+if flood:
+    line = b"frame=x\n"
+    os.write(1, line * (flood // len(line)))                   # blocks until the reader drains it
+    if os.environ.get("FAKEFF_FLOODED"):
+        open(os.environ["FAKEFF_FLOODED"], "w").close()
+progress_after = os.environ.get("FAKEFF_PROGRESS_AFTER_S")
+t_start, next_block, frames = time.monotonic(), time.monotonic(), 0
 stop_after = os.environ.get("FAKEFF_STOP_READ_AFTER_S")
 read_every = float(os.environ.get("FAKEFF_READ_EVERY_S") or 0)
 chunk = int(os.environ.get("FAKEFF_READ_CHUNK") or pipe_sz or 65536)
@@ -43,6 +54,14 @@ first_byte = None
 stopped = False
 last_read = None
 while True:
+    if progress_after is not None and time.monotonic() >= next_block:
+        next_block += 0.5
+        if time.monotonic() - t_start >= float(progress_after):
+            frames += 1
+        try:
+            os.write(1, b"frame=%d\nfps=0.00\nprogress=continue\n" % frames)
+        except OSError:
+            pass
     if deadline is not None and time.monotonic() >= deadline:
         sys.exit(0)
     if eof:
diff --git a/tests/ezviz/test_helper_w34.py b/tests/ezviz/test_helper_w34.py
index ee77f16..4371936 100644
--- a/tests/ezviz/test_helper_w34.py
+++ b/tests/ezviz/test_helper_w34.py
@@ -14,7 +14,7 @@ class StOnEndRecord(HelperCase):
         return next(r for r in h.new() if r["ev"] in ENDS)
 
     def test_normal_start_writes_st_with_11_calls(self):                 # D1, D2, R1; mutations 1 and 3
-        h = Helper(self.tmp, "cam1", [])
+        h = Helper(self.tmp, "cam1", [], ffmpeg_knobs={"progress_after_s": 0.3})
         h.wait_ev("published", 30)
         h.term()
         h.wait_exit(10)
@@ -22,8 +22,9 @@ class StOnEndRecord(HelperCase):
         self.assertEqual((end["ev"], set(end)), ("stop", {"t", "ev", "dur", "st"}), end)   # st, never a why
         st = end["st"]
         self.assertEqual(len(st["c"]), 11, st)                           # the login + the plan's 10 steps
-        for k in ("imp", "rsa", "hk", "pk", "idr"):
+        for k in ("imp", "rsa", "hk", "pk", "idr", "out"):
             self.assertIn(k, st)
+        self.assertNotIn("fx", st)
         self.assertGreater(st["imp"], 0, st)          # (rev 2, C2) the time base is the attempt: the import takes time
         starts = [p[0] for p in st["c"]]
         self.assertEqual(starts, sorted(starts))
@@ -42,6 +43,15 @@ class StOnEndRecord(HelperCase):
         self.assertGreaterEqual(st["hk"], 2000, st)                       # the pause is the hook's duration...
         self.assertLess(st["c"][2][0] - st["c"][1][0], 1000, st)          # ...and not in call 2's start
 
+    def test_push_and_exit_marks(self):                                    # D5: out, then fx on an ffmpeg exit
+        h = Helper(self.tmp, "cam1", [], ffmpeg_knobs={"progress_after_s": 0.3, "exit_after_s": 9})
+        h.wait_exit(40)
+        end = self.end_of(h)
+        self.assertEqual(end["ev"], "output_end")
+        st = end["st"]
+        self.assertLessEqual(st["idr"], st["out"])
+        self.assertLess(st["out"], st["fx"])
+
     def test_a_raising_builder_keeps_the_end_record(self):              # D3 and its mutation
         h = Helper(self.tmp, "cam1", [], hooks="raise_st")
         h.wait_ev("published", 30)
diff --git a/tests/ezviz/test_output.py b/tests/ezviz/test_output.py
index 83f0fa9..29e49b4 100644
--- a/tests/ezviz/test_output.py
+++ b/tests/ezviz/test_output.py
@@ -145,8 +145,8 @@ class OutputTest(unittest.TestCase):
     def test_argv_rtp(self):                                           # W-23 T21; rev 4: spec D16-D18, switch off
         self.assertEqual(output.child_argv("/f", "rtsp://127.0.0.1:8554/x", "rtp"),
                          ["/f", "-hide_banner", "-loglevel", "error", "-analyzeduration", "500000", "-f", "mpegts",
-                          "-i", "pipe:0", "-c", "copy", "-an", "-muxdelay", "0", "-f", "rtsp", "-rtsp_transport",
-                          "tcp", "rtsp://127.0.0.1:8554/x"])
+                          "-i", "pipe:0", "-progress", "pipe:1", "-nostats", "-c", "copy", "-an", "-muxdelay", "0",
+                          "-f", "rtsp", "-rtsp_transport", "tcp", "rtsp://127.0.0.1:8554/x"])   # W-34 D5: -progress
         with self.assertRaises(ValueError):
             output.child_argv("/f", "rtsp://127.0.0.1:8554/x", "pts")
 
@@ -283,7 +283,7 @@ class OutputTest(unittest.TestCase):
 IDR, TRAIL = b"\x00\x00\x00\x01\x26\x01\x80abc", b"\x00\x00\x00\x01\x02\x01\x80de"
 URL = "rtsp://127.0.0.1:8554/x"
 SWITCH_ON = ["/f", "-hide_banner", "-loglevel", "error", "-analyzeduration", "500000", "-f", "mpegts", "-i", "pipe:0",
-             "-map", "0:v", "-map", "0:a?", "-c:v", "copy", "-c:a", "aac", "-b:a", "32000", "-ar", "16000", "-ac",
+             "-progress", "pipe:1", "-nostats", "-map", "0:v", "-map", "0:a?", "-c:v", "copy", "-c:a", "aac", "-b:a", "32000", "-ar", "16000", "-ac",
              "1", "-max_interleave_delta", "500000", "-muxdelay", "0", "-f", "rtsp", "-rtsp_transport", "tcp", URL]
 
 
diff --git a/tests/ezviz/test_output_w34.py b/tests/ezviz/test_output_w34.py
new file mode 100644
index 0000000..c67ef3d
--- /dev/null
+++ b/tests/ezviz/test_output_w34.py
@@ -0,0 +1,73 @@
+"""W-34 D5: ffmpeg's push time (`out`) from `-progress pipe:1 -nostats`, and the exit time (`fx`)."""
+import _path  # noqa: F401
+import time
+import unittest
+from pathlib import Path
+
+import fixtures
+from ezviz_source import output
+
+URL = "rtsp://127.0.0.1:8554/x"
+
+
+def wait_for(pred, limit):
+    end = time.monotonic() + limit
+    while time.monotonic() < end:
+        if pred():
+            return True
+        time.sleep(0.02)
+    return pred()
+
+
+class ProgressTest(unittest.TestCase):
+    def setUp(self):
+        self.tmp = str(fixtures.tmpdir(self))
+        self.outs = []
+
+    def tearDown(self):
+        for o in self.outs:
+            o.close(wait=0.2)
+
+    def make(self, **knobs):
+        o = output.Output(fixtures.fake_ffmpeg(self.tmp, **knobs), URL)
+        self.outs.append(o)
+        return o
+
+    def test_progress_options_sit_after_the_input(self):                 # D5, review N8
+        self.assertEqual(output.PROGRESS, ["-progress", "pipe:1", "-nostats"])
+        for on in (False, True):
+            argv = output.child_argv("/f", URL, "rtp", audio=on)
+            i = argv.index("pipe:0")
+            self.assertEqual(argv[i + 1:i + 4], output.PROGRESS)
+            self.assertEqual(argv[argv.index("-i") - 1], "mpegts")        # probe.py's child_f stays the input format
+
+    def test_first_block_with_a_frame_marks_out(self):                   # D5
+        t0 = time.monotonic()
+        o = self.make(progress_after_s=0.6)
+        self.assertTrue(wait_for(lambda: o.progress_at is not None, 5.0))
+        self.assertGreaterEqual(o.progress_at - t0, 0.5)                  # the frame=0 blocks before it do not count
+
+    def test_no_progress_no_out(self):
+        o = self.make()
+        time.sleep(1.0)
+        self.assertIsNone(o.progress_at)
+
+    def test_unparsable_flood_is_drained(self):                           # D5: the pipe never fills, the reader never raises
+        flooded = Path(self.tmp) / "ff.flooded"
+        o = self.make(progress_flood=1 << 20, flooded=flooded, progress_after_s=0.2)
+        self.assertTrue(wait_for(flooded.exists, 10.0), "ffmpeg blocked on a full stdout pipe")
+        time.sleep(0.6)
+        self.assertIsNone(o.progress_at)                                  # parsing stopped at the first bad block
+        self.assertIsNone(o._proc.poll())
+
+    def test_exit_seen_marks_fx_once(self):                               # D5: fx when poll() first sees the exit
+        o = self.make(exit_after_s=0.3)
+        self.assertIsNone(o.exit_seen())
+        self.assertTrue(wait_for(lambda: o.exit_seen() is not None, 5.0))
+        first = o.exit_seen()
+        time.sleep(0.1)
+        self.assertEqual(o.exit_seen(), first)
+
+
+if __name__ == "__main__":
+    unittest.main()
```

- [ ] **Step 2: Run them and see them fail.**

<!-- run: task4.red -->
```bash
ez test_output_w34.py 2>&1 | grep -E '^(FAIL|ERROR):' | cut -c1-120; ez test_output_w34.py 2>&1 | tail -1
ez test_output.py -k test_argv 2>&1 | tail -1
```

  Expected: five `ERROR` lines in `test_output_w34.py` (no `PROGRESS`, `progress_at` or `exit_seen`); `FAILED (errors=5)`; then `FAILED (failures=2)` for the two exact-argv tests.

- [ ] **Step 3: Add `PROGRESS`, the reader thread and `exit_seen()`.**

<!-- block: task4.code -->
```diff
diff --git a/spike/ezviz/ezviz_source/main.py b/spike/ezviz/ezviz_source/main.py
index 946b0ea..4f41b94 100644
--- a/spike/ezviz/ezviz_source/main.py
+++ b/spike/ezviz/ezviz_source/main.py
@@ -158,6 +158,8 @@ class Helper:
         try:
             if self.out is not None:
                 self.tl.at("idr", self.out.first_idr_at)
+                self.tl.at("out", self.out.progress_at)
+                self.tl.at("fx", self.out.exit_seen())
             signals.hook("raise_st")                         # W-34 D3 test
             return self.tl.build()
         except Exception:                                    # noqa: BLE001
diff --git a/spike/ezviz/ezviz_source/output.py b/spike/ezviz/ezviz_source/output.py
index e9143b6..f138166 100644
--- a/spike/ezviz/ezviz_source/output.py
+++ b/spike/ezviz/ezviz_source/output.py
@@ -8,6 +8,7 @@ import os
 import select
 import signal
 import subprocess
+import threading
 import time
 
 from . import mpegts
@@ -28,6 +29,9 @@ class OutputStalled(FfmpegExited):
 ANALYZE = ["-analyzeduration", "500000"]
 # spec D17: one AAC frame per RTP packet (the default packs up to 0.7 s); both switch states (D18).
 MUXDELAY = ["-muxdelay", "0"]
+# W-34 D5: a progress block on stdout every 0.5 s, read by Output's reader thread for `out`; after the input, so the
+# argument before -i stays the input format (probe.py child_f, review N8).
+PROGRESS = ["-progress", "pipe:1", "-nostats"]
 
 
 def child_argv(ffmpeg: str, url: str, mode: str, audio: bool = False) -> list:
@@ -44,8 +48,8 @@ def child_argv(ffmpeg: str, url: str, mode: str, audio: bool = False) -> list:
                   "-max_interleave_delta", "500000"]       # integer µs: ffmpeg refuses "0.5s" (Invalid chars 's', exit 234: no header, no video; findings R5, spec 5.4)
     else:
         codecs = ["-c", "copy", "-an"]
-    return [ffmpeg, "-hide_banner", "-loglevel", "error", *ANALYZE, "-f", "mpegts", "-i", "pipe:0", *codecs,
-            *MUXDELAY, "-f", "rtsp", "-rtsp_transport", "tcp", url]
+    return [ffmpeg, "-hide_banner", "-loglevel", "error", *ANALYZE, "-f", "mpegts", "-i", "pipe:0", *PROGRESS,
+            *codecs, *MUXDELAY, "-f", "rtsp", "-rtsp_transport", "tcp", url]
 
 
 def child_env() -> dict:
@@ -77,23 +81,57 @@ class Output:
         self._first_idr = None
         self._idr_status = None                              # what AudioTrack.start() returned at the first IDR
         self._reported = False
+        self.progress_at = None                              # W-34 D5: first progress block with frame= above 0
+        self._exit_at = None                                 # W-34 D5: when poll() first saw ffmpeg gone
         argv = child_argv(ffmpeg, url, mode, audio is not None)   # an unsupported mode raises before any spawn
         self._clock, self._mux = ((mpegts.RtpClock(), mpegts.TsMuxer(audio=audio is not None)) if mode == "rtp"
                                   else (None, None))
         self._proc = subprocess.Popen(argv, stdin=subprocess.PIPE,
-                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
+                                      stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                       env=child_env(), preexec_fn=_make_pdeathsig(os.getpid()), close_fds=True, bufsize=0)
         self.pid = self._proc.pid
+        threading.Thread(target=self._drain, args=(self._proc.stdout.fileno(),), daemon=True).start()
         os.set_blocking(self._proc.stdin.fileno(), False)    # the helper's end only: _write polls with a deadline
         self._poll = select.poll()
         self._poll.register(self._proc.stdin.fileno(), select.POLLOUT)
 
+    def _drain(self, fd: int) -> None:
+        """W-34 D5: read ffmpeg's stdout to EOF, so the pipe never fills; note the first `frame=` above 0. Any parse
+        error ends the parsing, never the reading; nothing here raises."""
+        buf, parse = b"", True
+        try:
+            while True:
+                chunk = os.read(fd, 4096)
+                if not chunk:
+                    return
+                if not parse or self.progress_at is not None:
+                    continue
+                try:
+                    buf += chunk
+                    *lines, buf = buf.split(b"\n")
+                    for ln in lines:
+                        if ln.startswith(b"frame=") and int(ln[6:]) > 0:
+                            self.progress_at = self._now()
+                            break
+                    if len(buf) > 4096:
+                        raise ValueError("no line end")
+                except Exception:                                # noqa: BLE001
+                    parse = False
+        except Exception:                                        # noqa: BLE001
+            return
+
+    def exit_seen(self):
+        """W-34 D5 (`fx`): the monotonic time poll() first saw ffmpeg exited, or None while it runs."""
+        if self._exit_at is None and self._proc.poll() is not None:
+            self._exit_at = self._now()
+        return self._exit_at
+
     def write_au(self, au: bytes, is_idr: bool, ts=None) -> None:
         """`ts`: the access unit's RTP timestamp, required in "rtp" mode (the clock starts at the first IDR
         written)."""
         if self._mux is not None and ts is None:
             raise ValueError("TIMESTAMP_MODE rtp needs the access unit's RTP timestamp")
-        if self._proc.poll() is not None:
+        if self.exit_seen() is not None:
             raise FfmpegExited("ffmpeg exited with %s" % self._proc.returncode)
         first = self._first_idr is None
         if first and not is_idr:
@@ -121,7 +159,7 @@ class Output:
         """One raw AAC access unit. Nothing before the first IDR (and nothing without an audio track)."""
         if self._audio is None or self._first_idr is None:
             return
-        if self._proc.poll() is not None:
+        if self.exit_seen() is not None:
             raise FfmpegExited("ffmpeg exited with %s" % self._proc.returncode)
         self._write_frames(self._audio.on_audio(au, rtp_ts))
 
@@ -171,7 +209,7 @@ class Output:
     def published_due(self) -> bool:
         if self._reported or self._first_idr is None:
             return False
-        if self._now() - self._first_idr < PUBLISH_HOLD_S or self._proc.poll() is not None:
+        if self._now() - self._first_idr < PUBLISH_HOLD_S or self.exit_seen() is not None:
             return False
         self._reported = True
         return True
```

- [ ] **Step 4: Run them and see them pass, with the whole output suite.**

<!-- run: task4.green -->
```bash
ez test_output_w34.py 2>&1 | tail -1
ez test_output.py 2>&1 | tail -1
ez test_helper_w34.py 2>&1 | tail -1
```

  Expected: three `OK` lines (`test_output.py`: 28 tests, about 85 s).

- [ ] **Step 5: The mutant (D5: an undrained pipe).**

<!-- run: task4.mutants -->
```bash
mutate spike/ezviz/ezviz_source/output.py '        threading.Thread(target=self._drain, args=(self._proc.stdout.fileno(),), daemon=True).start()' '        pass' -- ez test_output_w34.py
```

  Expected: `mutant killed`.

- [ ] **Step 6: Commit.**

```bash
git add -A && git commit -m "feat(ezviz): ffmpeg's first progress block and its exit on the timeline (W-34 D5)"
```

---

### Task 5: The fake camera answers logouts and can be slow (D14)

**Files:** Modify `tests/ezviz/fakecam.py` (`CMD_LOGOUT`, `Server(logout_mode=, slow_steps_s=)`, the `logouts` counter, the logout branch, `parse_args()`); `tests/ezviz/test_fakecam.py`.

**Interfaces:**
- Produces:
  - `fakecam.Server(..., logout_mode="ack"|"nak"|"silent"|"close", slow_steps_s=0.0)`;
  - `fakecam.parse_args(argv)`;
  - the CLI flags `--logout-nak`, `--logout-silent`, `--logout-close` and `--slow-steps-s S`;
  - the stats key `logouts`.
- An acked logout drops the session (D14).

- [ ] **Step 1: Write the tests.**

<!-- block: task5.test -->
```diff
diff --git a/tests/ezviz/test_fakecam.py b/tests/ezviz/test_fakecam.py
index e1bc4fe..0e025fe 100644
--- a/tests/ezviz/test_fakecam.py
+++ b/tests/ezviz/test_fakecam.py
@@ -79,12 +79,29 @@ class FakeCamTests(unittest.TestCase):
                 list(st.iter_packets(max_packets=1))
         s = json.loads(stats.read_text())
         self.assertEqual(sorted(s), sorted(["connects", "logins_ok", "logins_rejected", "keepalives",
-                                            "media_sessions", "attempt_on_disk_at_accept", "no_video_at"]))
+                                            "media_sessions", "attempt_on_disk_at_accept", "no_video_at",
+                                            "logouts"]))                                  # W-34 D8
         self.assertEqual((s["logins_rejected"], s["connects"], s["logins_ok"]), (1, 1, 0))
         p.send_signal(signal.SIGTERM)
         out, err = p.communicate(timeout=5)
         self.assertEqual(p.returncode, 0, err)
 
+    def test_slow_steps_delay_each_bare_reply(self):                     # W-34 D14: --slow-steps-s
+        s = self.server(slow_steps_s=0.3)
+        t0 = time.monotonic()
+        with open_stream(s.port) as st:
+            list(st.iter_packets(max_packets=1))
+        took = time.monotonic() - t0
+        self.assertGreaterEqual(took, 8 * 0.3)                           # control-0..5, 111050, play-login
+        self.assertLess(took, 8 * 0.3 + 2.0)
+
+    def test_logout_cli_flags(self):                                      # W-34 D14: the shell scenarios' knobs
+        a = fakecam.parse_args(["--code", CODE, "--es", "x", "--logout-silent", "--slow-steps-s", "8"])
+        self.assertEqual((a.logout_mode, a.slow_steps_s), ("silent", 8.0))
+        self.assertEqual(fakecam.parse_args(["--code", CODE, "--es", "x"]).logout_mode, "ack")
+        for flag, mode in (("--logout-nak", "nak"), ("--logout-close", "close")):
+            self.assertEqual(fakecam.parse_args(["--code", CODE, "--es", "x", flag]).logout_mode, mode)
+
     def test_wrong_code_is_rejected(self):
         s = self.server()
         with self.assertRaisesRegex(PyEzvizError, "HCNetSDK command-port login failed"):
```

- [ ] **Step 2: Run them and see them fail.**

<!-- run: task5.red -->
```bash
ez test_fakecam.py 2>&1 | grep -E '^(FAIL|ERROR):' | cut -c1-120; ez test_fakecam.py 2>&1 | tail -1
```

  Expected: `test_logout_cli_flags` (no `parse_args`), `test_slow_steps_delay_each_bare_reply` (no `slow_steps_s`) and `test_reject_raises_login_failed` (no `logouts` key); `FAILED (failures=1, errors=2)`.

- [ ] **Step 3: Add the knobs.** The `0x10100` branch must come before the bare-header reply, or every old run would
  record `nak` (S6). The slow pause only delays the bare-header replies.

<!-- block: task5.code -->
```diff
diff --git a/tests/ezviz/fakecam.py b/tests/ezviz/fakecam.py
index 352f6a5..ac34e20 100644
--- a/tests/ezviz/fakecam.py
+++ b/tests/ezviz/fakecam.py
@@ -31,6 +31,7 @@ from Crypto.Util.asn1 import DerSequence
 LOGIN_FAMILY = 0x5A000000          # hcnetsdk/api.py L502
 CONTROL_FAMILY = 0x63000000        # hcnetsdk/constants.py L208 (1660944384)
 CMD_MEDIA, CMD_KEEPALIVE = 0x30000, 0x30006
+CMD_LOGOUT = 0x10100                             # W-34 D8: the library's LAN logout (sd_session.py)
 PREFIX_LEN, USER_LEN = 20, 48      # 8+4+8: authentication.py L334-339, api.py L504-506, wire_crypto.py L157-161
 SERIAL = b"TESTCAM-0001"           # made-up; R2 body[4:48] (discovery.py L441)
 SSRC = b"\x55\x66\x77\x88"
@@ -189,7 +190,7 @@ class Server:
                  stall_after_s=None, no_media: bool = False, ledger_at_accept=None, fps: float = 25.0,
                  desc_stream_type=None, real_shape: bool = False, no_video_after_s=None, audio=None,
                  audio_shared: bool = False, audio_gaps=(), no_desc43: bool = False, desc43_change_at=None,
-                 bad_aac_every: int = 0, desc43_sessions=()):
+                 bad_aac_every: int = 0, desc43_sessions=(), logout_mode: str = "ack", slow_steps_s: float = 0.0):
         self.code = code.encode()
         self.aus = access_units(split_nals(Path(es).read_bytes()))
         if not self.aus:
@@ -210,8 +211,10 @@ class Server:
         self.audio_shared, self.audio_gaps = audio_shared, [tuple(g) for g in audio_gaps]
         self.no_desc43, self.desc43_change_at, self.bad_aac_every = no_desc43, desc43_change_at, bad_aac_every
         self.desc43_sessions = list(desc43_sessions)  # W-25 Task 11: media session n sends the 0x43 iff entry n is 1
+        self.logout_mode = logout_mode                # W-34 D8/D11: ack (field_8 1), nak (field_8 0), silent, close
+        self.slow_steps_s = slow_steps_s              # W-34 D14: a pause before each bare control reply
         self._stats = {"connects": 0, "logins_ok": 0, "logins_rejected": 0, "keepalives": 0, "media_sessions": 0,
-                       "attempt_on_disk_at_accept": [], "no_video_at": None}
+                       "attempt_on_disk_at_accept": [], "no_video_at": None, "logouts": 0}
         if self.audio_aus:                            # only then, so the reject test's exact key list stays
             self._stats.update(audio_bodies=0, audio_after_no_video=0)
         self._lock = threading.Lock()
@@ -358,10 +361,23 @@ class Server:
                 known = body[4:8] in self._sessions
             if fields[0] != CONTROL_FAMILY or not known:
                 return
+            if fields[2] == CMD_LOGOUT:              # W-34 D8: counted on arrival, whatever the reply
+                self._event("logouts")
+                if self.logout_mode == "silent":
+                    return self._hold(sock)
+                if self.logout_mode == "close":
+                    return None
+                if self.logout_mode == "ack":
+                    with self._lock:
+                        self._sessions.discard(body[4:8])   # the camera forgets the session
+                sock.sendall(frame(field_8=1 if self.logout_mode == "ack" else 0))
+                return None
             if self.silent_after_login:
                 return self._hold(sock)
             if fields[2] == CMD_MEDIA:
                 return self._media(sock)
+            if self.slow_steps_s:
+                self._stop.wait(self.slow_steps_s)   # W-34 D14: a slow-but-alive camera
             sock.sendall(frame())                    # a bare 16-byte header
             fields, body = read_frame(sock)
 
@@ -488,7 +504,7 @@ def desc43_sessions(v: str) -> list:
     return out
 
 
-def main(argv=None) -> int:
+def parse_args(argv=None):
     ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
     ap.add_argument("--port", type=int, default=0)
     ap.add_argument("--code", required=True)
@@ -519,9 +535,20 @@ def main(argv=None) -> int:
                     help="with --audio: per media session, send the 0x43 (1) or not (0); past the list, its last value")
     ap.add_argument("--click-at", type=float,
                     help="informational: the test generated clip and tone with a click at S s (fixtures.make_av_click)")
+    lo = ap.add_mutually_exclusive_group()           # W-34 D8/D11: the reply to a logout frame
+    lo.add_argument("--logout-nak", dest="logout_mode", action="store_const", const="nak")
+    lo.add_argument("--logout-silent", dest="logout_mode", action="store_const", const="silent")
+    lo.add_argument("--logout-close", dest="logout_mode", action="store_const", const="close")
+    ap.set_defaults(logout_mode="ack")
+    ap.add_argument("--slow-steps-s", type=float, default=0.0, help="W-34 D14: a pause before each bare control reply")
     a = ap.parse_args(argv)
     if a.audio and not a.real_shape:                 # m7: the AAC body exists only in the real shape; say so, exit 2
         ap.error("--audio needs --real-shape")
+    return a
+
+
+def main(argv=None) -> int:
+    a = parse_args(argv)
     gaps = [tuple(float(x) for x in g.split(":")) for g in a.audio_gap]
     done = threading.Event()
     for sig in (signal.SIGTERM, signal.SIGINT):
@@ -532,7 +559,7 @@ def main(argv=None) -> int:
                  ledger_at_accept=a.ledger_at_accept, desc_stream_type=a.desc_stream_type, real_shape=a.real_shape,
                  no_video_after_s=a.no_video_after_s, audio=a.audio, audio_shared=a.audio_shared, audio_gaps=gaps,
                  no_desc43=a.no_desc43, desc43_change_at=a.desc43_change_at, bad_aac_every=a.bad_aac_every,
-                 desc43_sessions=a.desc43_sessions)
+                 desc43_sessions=a.desc43_sessions, logout_mode=a.logout_mode, slow_steps_s=a.slow_steps_s)
     if a.port_file:
         tmp = Path(a.port_file + ".tmp")
         tmp.write_text(f"{srv.port}\n")
```

- [ ] **Step 4: Run them and see them pass.**

<!-- run: task5.green -->
```bash
ez test_fakecam.py 2>&1 | tail -1
```

  Expected: `OK` (21 tests).

- [ ] **Step 5: Commit.**

```bash
git add -A && git commit -m "test(ezviz): the fake camera answers 0x10100 logouts and can be slow (W-34 D14)"
```

---

### Task 6: The bounded logout at the library boundary (D8, D11)

**Files:** Modify `spike/ezviz/ezviz_source/camera.py` (imports, `LOGOUT_CMD`, `logout_class`, `local_ip`, `_endpoint`, `login_captured`, `logout`); create `tests/ezviz/test_logout.py`.

**Interfaces:**
- Produces:
  - `camera.logout_class(exc) -> "tmo" | "err"`;
  - `CameraSession.local_ip`, read at factory call 1;
  - `CameraSession.login_captured() -> bool`;
  - `CameraSession.logout(budget_s) -> (res, sent)`, which never raises.

- [ ] **Step 1: Write the tests.**

<!-- block: task6.test -->
```diff
diff --git a/tests/ezviz/test_logout.py b/tests/ezviz/test_logout.py
new file mode 100644
index 0000000..57fb3dd
--- /dev/null
+++ b/tests/ezviz/test_logout.py
@@ -0,0 +1,88 @@
+"""W-34 D8, D11: the clean logout at the library boundary, against the in-process loopback fake camera."""
+import _path  # noqa: F401
+import shutil
+import tempfile
+import time
+import unittest
+from pathlib import Path
+
+import fakecam
+import fixtures
+from ezviz_source import camera
+from ezviz_source.camfile import Camera
+from pyezvizapi.exceptions import DeviceException, EzvizLocalSdkDeadlineExpired, PyEzvizError
+
+CODE = "QZFAKECODEA"
+
+
+class LogoutTest(unittest.TestCase):
+    def setUp(self):
+        self.tmp = Path(tempfile.mkdtemp())
+        self.addCleanup(shutil.rmtree, self.tmp, True)
+        self.es = self.tmp / "clip.h265"
+        self.es.write_bytes(fixtures.SYNTH_ES)
+
+    def server(self, **kw) -> "fakecam.Server":
+        s = fakecam.Server(code=CODE, es=self.es, port=0, **kw)
+        self.addCleanup(s.close)
+        return s
+
+    def ended(self, s) -> "camera.CameraSession":
+        """A session that logged in, ran the plan, read one packet and was closed, as the helper's end leaves it."""
+        cam = Camera("cam1", "127.0.0.1", s.port, "TESTCAM-0001", CODE)
+        cs = camera.CameraSession(cam, plan=camera.build_plan("extend", 6), timeout=5.0, on_login_ok=lambda: None)
+        self.addCleanup(cs.__exit__, None, None, None)
+        with cs:
+            next(iter(cs.packets()))
+        return cs
+
+    def test_ack_is_ok_on_one_new_connection_and_no_login(self):          # D8; mutation 7 (login again) -> 2
+        s = self.server()
+        cs = self.ended(s)
+        self.assertTrue(cs.login_captured())                             # survives close() (session.py L1482, L1491-1496)
+        self.assertEqual(cs.local_ip, "127.0.0.1")                       # read at factory call 1 (review S3)
+        self.assertEqual(cs.logout(1.5), ("ok", 1))
+        st = s.stats
+        self.assertEqual((st["logouts"], st["logins_ok"], st["connects"]), (1, 1, 12))   # 11 + the logout
+        self.assertEqual(cs.logout(1.5), ("err", 1))                     # D14: the ack dropped the session (no reply)
+
+    def test_nak(self):                                                   # D11: field_8 != 1
+        cs = self.ended(self.server(logout_mode="nak"))
+        self.assertEqual(cs.logout(1.5), ("nak", 1))
+
+    def test_silent_camera_is_tmo_within_the_budget(self):                # D10, D11; review S8: sent 1
+        s = self.server(logout_mode="silent")
+        cs = self.ended(s)
+        t0 = time.monotonic()
+        self.assertEqual(cs.logout(0.5), ("tmo", 1))
+        self.assertLess(time.monotonic() - t0, 1.0)
+        self.assertEqual(s.stats["logouts"], 1)
+
+    def test_closed_connection_is_err(self):                              # D11: the camera closes without a reply
+        cs = self.ended(self.server(logout_mode="close"))
+        self.assertEqual(cs.logout(1.5), ("err", 1))
+
+    def test_refused_connect_is_err_not_sent(self):                       # D11; review S8: sent 0
+        s = self.server()
+        cs = self.ended(s)
+        s.close()
+        self.assertEqual(cs.logout(1.5), ("err", 0))
+
+    def test_class_order(self):                                           # D11, review S2: tmo before err
+        self.assertTrue(issubclass(EzvizLocalSdkDeadlineExpired, DeviceException))
+        self.assertTrue(issubclass(TimeoutError, OSError))
+        for exc, want in ((EzvizLocalSdkDeadlineExpired("x"), "tmo"), (TimeoutError(), "tmo"),
+                          (ConnectionResetError(), "err"), (PyEzvizError("x"), "err"), (ValueError("x"), "err")):
+            self.assertEqual(camera.logout_class(exc), want, exc)
+
+    def test_rejected_login_captures_nothing(self):                       # D9: no session, no logout
+        s = self.server(reject=True)
+        cam = Camera("cam1", "127.0.0.1", s.port, "TESTCAM-0001", CODE)
+        cs = camera.CameraSession(cam, plan=camera.build_plan("extend", 6), timeout=5.0, on_login_ok=lambda: None)
+        with self.assertRaises(PyEzvizError):
+            cs.__enter__()
+        self.assertFalse(cs.login_captured())
+
+
+if __name__ == "__main__":
+    unittest.main()
```

- [ ] **Step 2: Run them and see them fail.**

<!-- run: task6.red -->
```bash
ez test_logout.py 2>&1 | grep -E '^(FAIL|ERROR):|Error:' | cut -c1-150; ez test_logout.py 2>&1 | tail -1
```

  Expected: seven errors: no `login_captured`, `logout` or `logout_class`; `FAILED (errors=7)`.

- [ ] **Step 3: Add the logout.** It uses the library's own template and client, mirroring
  `sd_session.py:41-46` `LanSdSession.logout`. Its only deviation is the budget, which is turned into the
  library's `deadline=`.

<!-- block: task6.code -->
```diff
diff --git a/spike/ezviz/ezviz_source/camera.py b/spike/ezviz/ezviz_source/camera.py
index 86ebb90..23e1bcc 100644
--- a/spike/ezviz/ezviz_source/camera.py
+++ b/spike/ezviz/ezviz_source/camera.py
@@ -15,7 +15,9 @@ import socket
 import time
 from typing import Callable, Iterator
 
-from pyezvizapi.exceptions import DeviceException, EzvizLocalSdkStreamClosed, PyEzvizError
+from pyezvizapi.exceptions import (DeviceException, EzvizLocalSdkDeadlineExpired, EzvizLocalSdkStreamClosed,
+                                   PyEzvizError)
+from pyezvizapi.streaming.local.hcnetsdk.api import HcNetSdkCommandPortClient
 from pyezvizapi.streaming.local.hcnetsdk.protocol_types.endpoints import HcNetSdkLanEndpoint
 from pyezvizapi.streaming.local.hcnetsdk.protocol_types.framing import HcNetSdkCommandPortControlTemplate
 from pyezvizapi.streaming.local.session import (
@@ -28,6 +30,7 @@ from .camfile import Camera
 
 LOGIN_FAILED = "HCNetSDK command-port login failed"     # hcnetsdk/discovery.py L436
 KEEPALIVE_CMD = 0x30006
+LOGOUT_CMD = 0x10100                                      # W-34 D8: sd_session.py LanSdSession.logout
 _BASE_DELTAS = (10, 16, 22, 28, 34, 40)                   # session.py L493
 
 
@@ -76,6 +79,13 @@ class _HookFailed(BaseException):
         self.err = err
 
 
+def logout_class(exc: BaseException) -> str:
+    """W-34 D11, review S2: a deadline is also a PyEzvizError and a timeout also an OSError, so tmo is tested first."""
+    if isinstance(exc, (EzvizLocalSdkDeadlineExpired, TimeoutError)):
+        return "tmo"
+    return "err"
+
+
 class CameraSession:
     """One login and one plan run against one camera. Not reusable."""
 
@@ -83,7 +93,8 @@ class CameraSession:
         self.logged_in = False
         self._on_login_ok = on_login_ok
         self._tl = timeline if timeline is not None else _timeline.Timeline()   # W-34 D2: rsa, hk, c, pk
-        endpoint = HcNetSdkLanEndpoint(serial=cam.serial, host=cam.host, command_port=cam.port)
+        self.local_ip = None                    # W-34 D8: the login socket's own address, in memory only
+        endpoint = self._endpoint = HcNetSdkLanEndpoint(serial=cam.serial, host=cam.host, command_port=cam.port)
         self._stream = open_hcnetsdk_command_port_generated_multi_socket_stream(
             endpoint, plan, password=cam.login, username="admin", timeout=timeout, socket_factory=self._factory)
 
@@ -108,8 +119,35 @@ class CameraSession:
             self._tl.call(t0, None)
             raise
         self._tl.call(t0, time.monotonic() - t0)                   # W-34 D2: [start, connect] per call
+        if self.local_ip is None:
+            self.local_ip = sock.getsockname()[0]                  # W-34 D8: call 1, the login socket
         return sock
 
+    def login_captured(self) -> bool:
+        """W-34 D9: a logout is owed iff the library holds a login session (it survives close())."""
+        return self._stream.login_session is not None
+
+    def logout(self, budget_s: float) -> tuple:
+        """W-34 D8-D11: the library's 0x10100 frame, no addend, on one new connection, within budget_s for the
+        connect, the send and the one read. Returns (res, sent): res in ok/nak/tmo/err, sent 1 once the send
+        returned. Never logs in, never retries, never raises."""
+        sent = 0
+        try:
+            deadline = time.monotonic() + budget_s
+            ls = self._stream.login_session
+            frame = HcNetSdkCommandPortControlTemplate(LOGOUT_CMD, b"").to_frame(
+                session_id=ls.session_id, auth_seed=ls.auth_seed, key=ls.challenge, local_ip=self.local_ip)
+            client = HcNetSdkCommandPortClient(self._endpoint, timeout=budget_s)
+            try:
+                client.send_command_frame(frame, deadline=deadline)
+                sent = 1
+                response = client.read_tcp_frame(max_frame_bytes=4096, deadline=deadline)
+            finally:
+                client.close()
+            return ("ok" if response.header.field_8 == 1 else "nak"), sent
+        except Exception as e:                                     # noqa: BLE001 - D11: recorded, harmless
+            return logout_class(e), sent
+
     def __enter__(self) -> "CameraSession":
         try:
             t0 = time.monotonic()
```

- [ ] **Step 4: Run them and see them pass.**

<!-- run: task6.green -->
```bash
ez test_logout.py 2>&1 | tail -1; ez test_camera.py 2>&1 | tail -1
```

  Expected: `OK` twice.

- [ ] **Step 5: The mutant (spec mutation 7: a logout that logs in again).**

<!-- run: task6.mutants -->
```bash
mutate spike/ezviz/ezviz_source/camera.py '            ls = self._stream.login_session
            frame =' '            st = self._stream
            lc = st._login_client()
            lc.connect()
            with lc:
                ls = lc.login(password=st.password, username=st.username, local_ip=self.local_ip, rsa_key=st.rsa_key)
            frame =' -- ez test_logout.py -k test_ack
```

  Expected: `mutant killed`. The dry run printed `(1, 2, 13) != (1, 1, 12)`: `logins_ok` became 2.

- [ ] **Step 6: Commit.**

```bash
git add -A && git commit -m "feat(ezviz): a bounded 0x10100 logout on one new connection, never a login (W-34 D8, D11)"
```

---

### Task 7: The helper logs out after the end record (D9, D10), and the test readers learn `logout`

**Files:**
- Modify: `spike/ezviz/ezviz_source/main.py` (`logout_budget`, `_logout`, the call in `end`), `camera.py` (hook `pause_call2`), `constants.py` (`LOGOUT_S`, `LOGOUT_RESERVE_S`, `LOGOUT_MIN_S`)
- Modify (tests and test readers):
  - `tests/ezviz/fixtures.py` (`evs(recs, logout=False)`, `plain(recs)`);
  - `tests/ezviz/probe.py` (`records=` skips logouts, `logout=` appended);
  - `tests/ezviz/serve-ezviz.test.sh`: `lq evs` and `lq lastev` skip logouts. Scenario 2 reads its `c0` connect count
    after the killed go2rtc's helper is gone, so the old session's logout is not counted as the restart's contact;
  - `tests/ezviz/test_helper_w34.py`;
  - `test_helper_s1.py:110`;
  - `test_helper_s14.py:151,184`;
  - `test_helper_w27.py:49,71,92`;
  - `test_probe.py:308-323`.

**Interfaces:**
- Consumes Task 6's `login_captured()` and `logout()`.
- Produces:
  - `main.logout_budget(rem) -> float | None`;
  - `fixtures.evs(recs, logout=False)`;
  - `fixtures.plain(recs)`.

- [ ] **Step 1: Write the tests and the reader changes.** Three test edits read the session's own last record, which
  is now followed by its logout. The spec (D14, S6) wanted these users unchanged through the `evs()` default, but
  `test_helper_s14.py:151` builds its list by hand, and `test_helper_s1.py:110` and `test_helper_w27.py:49,71,92`
  take `[-1]`. The dry run found that they break. Each gets the smallest change, a filter, and keeps pinning the
  same end classes.

<!-- block: task7.test -->
```diff
diff --git a/tests/ezviz/fixtures.py b/tests/ezviz/fixtures.py
index 0544707..4f9ffaa 100644
--- a/tests/ezviz/fixtures.py
+++ b/tests/ezviz/fixtures.py
@@ -318,8 +318,14 @@ def shift_ledger(tmp, seconds: float, name: str = "cam1") -> None:
     ledger_path(tmp, name).write_bytes(b"".join(_line(r) for r in recs))
 
 
-def evs(recs: list) -> list:
-    return [r["ev"] for r in recs]
+def evs(recs: list, logout: bool = False) -> list:
+    """The event list; W-34's `logout` records only when asked (W-34 spec D14, rev 2 S6)."""
+    return [r["ev"] for r in recs if logout or r["ev"] != "logout"]
+
+
+def plain(recs: list) -> list:
+    """The records without W-34's `logout` records, for tests that read the session's own last record."""
+    return [r for r in recs if r["ev"] != "logout"]
 
 
 def alive(pid):
diff --git a/tests/ezviz/probe.py b/tests/ezviz/probe.py
index f1cf6db..ee39d1e 100644
--- a/tests/ezviz/probe.py
+++ b/tests/ezviz/probe.py
@@ -8,7 +8,8 @@ with $SNAP a private tree whose usr/lib/ffmpeg/8.0/bin/ffmpeg is a consumer: `<f
 framemd5 (packets, 90 kHz PTS, and decoded frames), so it reads exactly what the helper's ffmpeg child would. After
 <minutes> the helper gets SIGTERM by PID (E13); a SIGTERM to the probe is passed on. <form> and <count> are not used
 (the helper's constants apply). One line: `probe-helper <name>: rc= records= published= published_s= frames=
-decode_errors= pts_step_mode_ms= pts_p99_dev_ms= child_f= stderr_lines= stderr_words=` (class words only).
+decode_errors= pts_step_mode_ms= pts_p99_dev_ms= child_f= stderr_lines= stderr_words= logout=` (class words only;
+records= leaves W-34's logout record out, logout= gives its res or -).
 
 One login to the camera named <name>, one CameraSession on build_plan(<form>, <count>), the access units into
 `ffmpeg -v error -f hevc -i pipe:0 -f framemd5 <tmp>/hashes` (hashes only, never an image; the hash dir is deleted),
@@ -441,7 +442,8 @@ def _run_helper(name, minutes, ffmpeg, work) -> int:
             p.kill()
             rc = p.wait()
     recs = read()[base:]
-    ev = [r["ev"] for r in recs]
+    ev = [r["ev"] for r in recs if r["ev"] != "logout"]               # W-34 D14: the session's own records
+    lo = next((r.get("res") for r in recs if r["ev"] == "logout"), None)
     t = {r["ev"]: r["t"] for r in recs}
     pub_s = f"{t['published'] - t['attempt']:.3f}" if "published" in t and "attempt" in t else "-"
     txt = (lambda f: f.read_text(errors="replace") if f.exists() else "")
@@ -453,7 +455,7 @@ def _run_helper(name, minutes, ffmpeg, work) -> int:
     print(f"probe-helper {name}: rc={rc} records={','.join(ev)} published={int('published' in ev)} published_s={pub_s} "
           f"frames={frames} decode_errors={derr} pts_step_mode_ms={mode:.3f} pts_p99_dev_ms={p99:.3f} "
           f"child_f={child_f if re.fullmatch(r'[a-z0-9]+', child_f) else '-'} stderr_lines={len(lines)} "
-          f"stderr_words={','.join(words)}", flush=True)
+          f"stderr_words={','.join(words)} logout={lo if isinstance(lo, str) and lo.isalpha() else '-'}", flush=True)
     return 0 if rc == 0 else 75
 
 
diff --git a/tests/ezviz/serve-ezviz.test.sh b/tests/ezviz/serve-ezviz.test.sh
index a781ba4..472e73b 100755
--- a/tests/ezviz/serve-ezviz.test.sh
+++ b/tests/ezviz/serve-ezviz.test.sh
@@ -86,9 +86,9 @@ def recs(p):
             pass
     return out
 cmd, path, args = sys.argv[1], sys.argv[2], sys.argv[3:]
-if cmd == "evs":            # evs LEDGER [SINCE]
+if cmd == "evs":            # evs LEDGER [SINCE]: W-34's logout records left out
     since = float(args[0]) if args else float("-inf")
-    print(" ".join(r["ev"] for r in recs(path) if r["t"] >= since))
+    print(" ".join(r["ev"] for r in recs(path) if r["t"] >= since and r["ev"] != "logout"))
 elif cmd == "count":        # count LEDGER EV [SINCE]
     since = float(args[1]) if len(args) > 1 else float("-inf")
     print(sum(1 for r in recs(path) if r["ev"] == args[0] and r["t"] >= since))
@@ -98,8 +98,8 @@ elif cmd == "why":          # why LEDGER EV SINCE: the why of the first EV at or
     print(next((r.get("why") or "" for r in recs(path) if r["ev"] == args[0] and r["t"] >= float(args[1])), ""))
 elif cmd == "last":         # last LEDGER EV: t of the last EV
     print(next((r["t"] for r in reversed(recs(path)) if r["ev"] == args[0]), ""))
-elif cmd == "lastev":
-    r = recs(path); print(r[-1]["ev"] if r else "")
+elif cmd == "lastev":       # W-34: the last record that is not a logout
+    r = [x for x in recs(path) if x["ev"] != "logout"]; print(r[-1]["ev"] if r else "")
 elif cmd == "n":
     print(len(recs(path)))
 elif cmd == "seed":         # seed LEDGER OFFSET...: finished P3 sessions (attempt, login_ok, published, stop)
@@ -347,11 +347,12 @@ scen_A() {
     "1 0 1 1 1" "$w $c $y $h $lg"
 
   # 2: kill -9 go2rtc, restart
-  a1=$(lq last "$L" attempt); l0=$(st "$E" $S logins_ok); c0=$(st "$E" $S connects)
+  a1=$(lq last "$L" attempt); l0=$(st "$E" $S logins_ok)
   gp=$(g2r_pid "$pg"); tk=$(now); kill -KILL "$gp"
   wait_until 10 no_helper "$pg" cam1
   sdt=$(sub "$(lq last "$L" stop)" "$tk")
   left=$(stop_group "$pg")
+  c0=$(st "$E" $S connects)    # W-34 D9: after the old helper is gone, so its logout is not counted as the restart's
   tr=$(now); pg=$(start_g2r "$E" 2 "http://127.0.0.1:$(cat "$E/pa")")
   pre=0; local end=$((SECONDS + 180))
   while [ "$SECONDS" -lt "$end" ]; do
diff --git a/tests/ezviz/test_helper_s1.py b/tests/ezviz/test_helper_s1.py
index 35beeba..25014b0 100644
--- a/tests/ezviz/test_helper_s1.py
+++ b/tests/ezviz/test_helper_s1.py
@@ -107,7 +107,7 @@ class HelperS1(HelperCase):
         runs[("session_end", "no_video")] = (h, env)
 
         for want, (h, environs) in runs.items():
-            ends = [r for r in h.ledger() if r["ev"] != "latch"]         # auth_fail is followed by its latch (E2)
+            ends = [r for r in h.ledger() if r["ev"] not in ("latch", "logout")]   # E2's latch; W-34's logout
             self.assertEqual((ends[-1]["ev"], ends[-1].get("why")), want, h.stderr)   # every class was driven
             if want[1]:
                 self.assertIn(f"ezviz-source cam1: {want[0]} {want[1]}\n", h.stderr)
diff --git a/tests/ezviz/test_helper_s14.py b/tests/ezviz/test_helper_s14.py
index 7166bdd..c6fbf32 100644
--- a/tests/ezviz/test_helper_s14.py
+++ b/tests/ezviz/test_helper_s14.py
@@ -148,7 +148,7 @@ class HelperS14(HelperCase):
         h.wait_half_written(10)
         h.term()
         h.wait_exit(10)
-        self.assertEqual([r["ev"] for r in h.ledger()], ["attempt", "login_ok", "session_end"])
+        self.assertEqual(evs(h.ledger()), ["attempt", "login_ok", "session_end"])   # W-34: not its logout
         self.assertEqual(h.rc, 75)
         self.assertNotIn("Traceback", h.stderr)
 
@@ -181,7 +181,7 @@ class HelperS14(HelperCase):
         recs = h.ledger()
         self.assertEqual(evs(recs), ["attempt", "login_ok", "published", "stop"])
         self.assertNoSyn(recs)
-        lag = recs[-1]["t"] - t_term
+        lag = fixtures.plain(recs)[-1]["t"] - t_term                     # W-34: the stop record, not its logout
         print(f"evidence - R2-N3 stop record {lag * 1000:.0f} ms after SIGTERM, exit {h.elapsed:.2f} s", file=sys.stderr)
         self.assertLess(lag, 1.0)
         end = time.monotonic() + 3
diff --git a/tests/ezviz/test_helper_w27.py b/tests/ezviz/test_helper_w27.py
index 3b14ce0..f2d3028 100644
--- a/tests/ezviz/test_helper_w27.py
+++ b/tests/ezviz/test_helper_w27.py
@@ -46,7 +46,7 @@ class HelperW27(HelperCase):
             self.fail(f"the d495a0c policy cannot read this ledger: {type(e).__name__}: {e}")
         # test 1
         self.assertEqual(h.rc, 75, h.stderr)
-        end = h.new()[-1]
+        end = fixtures.plain(h.new())[-1]                                   # W-34: not its logout
         self.assertEqual((end["ev"], end.get("why")), ("output_end", "stall"), h.new())
         stall_s = end["t"] - float(stopped.read_text())
         self.assertGreaterEqual(stall_s, 20.0)
@@ -68,7 +68,7 @@ class HelperW27(HelperCase):
         h.wait_exit(10)
         self.assertEqual(h.rc, 0, h.stderr)
         self.assertLess(h.elapsed, 5.0)
-        end = h.new()[-1]
+        end = fixtures.plain(h.new())[-1]                                   # W-34: not its logout
         self.assertEqual(end["ev"], "stop", h.new())
         self.assertNotIn("why", end)
         self.assertIn("ezviz-source cam1: stop\n", h.stderr)
@@ -89,7 +89,7 @@ class HelperW27(HelperCase):
         h.wait_exit(10)
         self.assertLess(h.elapsed, 5.0)
         self.assertEqual(h.rc, 0, h.stderr)
-        end = h.new()[-1]
+        end = fixtures.plain(h.new())[-1]                                   # W-34: not its logout
         self.assertEqual(end["ev"], "stop", h.new())
         self.assertNotIn("why", end)
         self.assertIn("ezviz-source cam1: stop\n", h.stderr)
diff --git a/tests/ezviz/test_helper_w34.py b/tests/ezviz/test_helper_w34.py
index 4371936..4f1dcf4 100644
--- a/tests/ezviz/test_helper_w34.py
+++ b/tests/ezviz/test_helper_w34.py
@@ -1,11 +1,16 @@
 """W-34: the start timeline on the end record (D1-D3) and the clean logout (D8-D11), with real helper runs."""
 import _path  # noqa: F401
+import os
+import subprocess
 import sys
+import time
 import unittest
 
-from fixtures import Helper, HelperCase
+import fixtures  # noqa: F401
+from fixtures import Helper, HelperCase, evs
 from ezviz_source import main
 
+
 ENDS = ("stop", "start_timeout", "session_end", "output_end", "net_fail", "auth_fail")
 
 
@@ -70,6 +75,158 @@ class StOnEndRecord(HelperCase):
         self.assertNotIn("pk", end["st"])
 
 
+def logout_of(recs):
+    return [r for r in recs if r["ev"] == "logout"]
+
+
+class LogoutRuns(HelperCase):                                               # D8, D9, D11 with the real helper
+    def test_stop_logs_out_once_after_the_end(self):                     # D9 order; mutations 6 and 10
+        h = Helper(self.tmp, "cam1", [])
+        h.wait_ev("published", 30)
+        h.term()
+        h.wait_exit(10)
+        recs = h.new()
+        self.assertEqual(evs(recs, logout=True)[-2:], ["stop", "logout"], recs)
+        (lo,) = logout_of(recs)
+        self.assertEqual((lo["res"], lo["sent"], lo["a"]), ("ok", 1, recs[0]["t"]))
+        self.assertEqual(set(lo), {"t", "ev", "dur", "res", "sent", "a"})
+        self.assertEqual((h.stats()["logouts"], h.stats()["logins_ok"]), (1, 1))
+        self.assertEqual(h.rc, 0)
+        self.assertEqual(evs(recs), ["attempt", "login_ok", "published", "stop"])   # the default leaves it out
+
+    def test_stop_logs_out_when_go2rtc_is_gone(self):                    # D9: a go2rtc unit restart (S15)
+        """go2rtc gone first: the helper's stderr pipe has no reader, so the end line's write fails (EPIPE).
+        The end record stands, and the logout still goes out after it (the dry run's W5 found it missing)."""
+        h = Helper(self.tmp, "cam1", [], start=False)
+        r, w = os.pipe()
+        h._out_path = h._err_path = self.tmp / "helper-gone.err"
+        h._err_path.write_bytes(b"")
+        h.t0 = time.monotonic()
+        h.proc = subprocess.Popen(h.argv, env=h.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=w,
+                                  start_new_session=True)
+        os.close(w)
+        h.pid = h.pgid = h.proc.pid
+        h.wait_ev("published", 30)
+        os.close(r)                                                      # go2rtc, the reader, is gone
+        h.term()
+        h.wait_exit(10)
+        recs = h.new()
+        self.assertEqual(evs(recs, logout=True)[-2:], ["stop", "logout"], recs)
+        self.assertEqual(logout_of(recs)[0]["res"], "ok")
+        self.assertEqual(h.stats()["logouts"], 1)
+
+    def test_p1_ends_send_no_logout(self):                                # D9; mutation 9
+        for args in (["--reject"], ["--silent-before-challenge"]):
+            with self.subTest(args=args):
+                h = Helper(self.tmp / args[0][2:], "cam1", args)
+                if args == ["--reject"]:
+                    h.wait_exit(30)
+                else:
+                    h.wait_stats(lambda s: s.get("connects", 0) >= 1, 30)
+                    h.term()
+                    h.wait_exit(10)
+                self.assertEqual(logout_of(h.new()), [], h.new())
+                self.assertEqual((h.stats()["logouts"], h.stats()["connects"]), (0, 1))
+
+    def test_p1_with_a_live_login_logs_out(self):                         # D9: SIGTERM between login() and call 2
+        h = Helper(self.tmp, "cam1", [], hooks="pause_call2")
+        h.wait_stats(lambda s: s.get("logins_ok") == 1, 30)
+        h.term()
+        h.wait_exit(10)
+        recs = h.new()
+        self.assertEqual(evs(recs, logout=True), ["attempt", "net_fail", "logout"], recs)
+        self.assertEqual(logout_of(recs)[0]["res"], "ok")
+        self.assertEqual(h.stats()["logouts"], 1)
+
+    def test_no_media_is_session_end_then_logout(self):                   # D14 --no-media
+        h = Helper(self.tmp, "cam1", ["--no-media"])
+        h.wait_exit(40)
+        recs = h.new()
+        self.assertEqual(evs(recs, logout=True)[-2:], ["session_end", "logout"], recs)
+        end = recs[-2]
+        self.assertEqual(len(end["st"]["c"]), 11)
+        self.assertNotIn("pk", end["st"])
+        self.assertGreaterEqual(end["dur"] - end["st"]["c"][-1][0] / 1000, 9.5)   # the 10 s media read
+
+    def test_slow_steps_term_in_p2_is_start_timeout_then_logout(self):    # D14 slow start, shortened (8 s -> 2 s)
+        h = Helper(self.tmp, "cam1", ["--slow-steps-s", "2"])
+        h.wait_ev("login_ok", 30)
+        time.sleep(5)
+        h.term()
+        h.wait_exit(10)
+        recs = h.new()
+        self.assertEqual(evs(recs, logout=True)[-2:], ["start_timeout", "logout"], recs)
+        st = recs[-2]["st"]
+        self.assertLess(len(st["c"]), 11)
+        self.assertNotIn("pk", st)
+        gaps = [b[0] - a[0] for a, b in zip(st["c"][1:], st["c"][2:])]
+        self.assertTrue(all(g >= 1900 for g in gaps), st)
+
+    def test_each_logout_mode_is_recorded(self):                          # D11 through the helper
+        for flag, res in (("--logout-nak", "nak"), ("--logout-close", "err")):
+            with self.subTest(flag=flag):
+                h = Helper(self.tmp / flag[2:], "cam1", [flag])
+                h.wait_ev("published", 30)
+                h.term()
+                h.wait_exit(10)
+                self.assertEqual(logout_of(h.new())[0]["res"], res)
+
+
+class LogoutTiming(HelperCase):                                            # D10, review S1: 20 runs in P2 and P3
+    RUNS = 20
+
+    def run_one(self, d, args, wait_ev):
+        h = Helper(d, "cam1", ["--logout-silent"] + args)
+        h.wait_ev(wait_ev, 30)
+        # P2: after the media step began, past ffmpeg's spawn. A SIGTERM inside the spawn's at-fork handler is lost
+        # (pre-existing on W-23/W-25, logged as a W-34 follow-up), and this battery measures the logout, not that.
+        h.wait_stats(lambda s: s.get("media_sessions") == 1, 30)
+        h.term()
+        h.wait_exit(10)
+        recs = h.new()
+        blob = h.ledger_path.read_bytes() + h.stderr.encode()             # S14 (card): no camera value anywhere
+        for v in (fixtures.SERIAL, fixtures.CODE, "127.0.0.1", f":{h.cam_port}"):
+            self.assertNotIn(v.encode(), blob, v)
+        ends = [r["ev"] for r in recs if r["ev"] in ("start_timeout", "stop")]
+        los = logout_of(recs)
+        return h.elapsed, h.rc, ends, [lo["res"] for lo in los]
+
+    def check(self, label, args, wait_ev, end_ev):
+        worst = 0.0
+        for i in range(self.RUNS):
+            el, rc, ends, res = self.run_one(self.tmp / f"{label}{i}", args, wait_ev)
+            worst = max(worst, el)
+            self.assertLessEqual(el, 4.5, (i, el))
+            self.assertEqual((rc, ends), (0, [end_ev]), (i, rc, ends, res))
+            self.assertEqual(len(res), 1, (i, res))
+            self.assertIn(res[0], ("tmo", "skip"), (i, res))
+        print(f"evidence - D10 {label}: {self.RUNS} runs, worst exit {worst:.2f} s after SIGTERM, rc 0, logout tmo/skip",
+              file=sys.stderr)
+
+    def test_p2_sigterm_with_a_silent_logout(self):
+        self.check("p2-", ["--no-media"], "login_ok", "start_timeout")
+
+    def test_p3_sigterm_with_a_silent_logout(self):
+        self.check("p3-", [], "published", "stop")
+
+
+class Budget(unittest.TestCase):                                           # D10 arithmetic
+    def test_logout_budget(self):
+        self.assertEqual(main.logout_budget(0.0), 1.5)                   # no alarm armed
+        self.assertEqual(main.logout_budget(4.0), 1.5)
+        self.assertAlmostEqual(main.logout_budget(2.5), 1.0)
+        self.assertAlmostEqual(main.logout_budget(1.75), 0.25)
+        self.assertIsNone(main.logout_budget(1.7))                       # under 0.25 s: skip
+        self.assertIsNone(main.logout_budget(0.5))
+
+
+class EvsDefault(unittest.TestCase):                                       # D14 (rev 2, S6)
+    def test_evs_leaves_logout_out_unless_asked(self):
+        recs = [{"ev": "attempt"}, {"ev": "stop"}, {"ev": "logout"}]
+        self.assertEqual(evs(recs), ["attempt", "stop"])
+        self.assertEqual(evs(recs, logout=True), ["attempt", "stop", "logout"])
+
+
 class StBuilder(unittest.TestCase):
     def test_a_bad_mark_gives_no_st(self):                                # D3: the record never depends on st
         h = main.Helper("cam1", "rtsp://127.0.0.1:1/x")
diff --git a/tests/ezviz/test_probe.py b/tests/ezviz/test_probe.py
index 65ec06d..5f44ee2 100644
--- a/tests/ezviz/test_probe.py
+++ b/tests/ezviz/test_probe.py
@@ -309,7 +309,7 @@ class Probe(ProbeCase):
         r"^probe-helper cam1: rc=(?P<rc>\d+) records=(?P<recs>[a-z_,]*) published=(?P<pub>[01]) "
         r"published_s=(?P<pub_s>[\d.]+|-) frames=(?P<frames>\d+) decode_errors=(?P<derr>\d+) "
         r"pts_step_mode_ms=(?P<mode>[\d.]+) pts_p99_dev_ms=(?P<dev>[\d.]+) child_f=(?P<cf>[a-z0-9]+|-) "
-        r"stderr_lines=(?P<sl>\d+) stderr_words=(?P<sw>[a-z_,]*)$")
+        r"stderr_lines=(?P<sl>\d+) stderr_words=(?P<sw>[a-z_,]*) logout=(?P<lo>[a-z]+|-)$")      # W-34 D14
 
     def test_helper_mode_runs_the_production_path(self):              # round 9: the real helper, rtp mode, E13
         ff = real_ffmpeg()
@@ -321,6 +321,7 @@ class Probe(ProbeCase):
         m = self.HELPER_LINE.match(lines[0])
         self.assertIsNotNone(m, lines[0])
         self.assertEqual((m["rc"], m["recs"], m["pub"], m["cf"]), ("0", "attempt,login_ok,published,stop", "1", "mpegts"))
+        self.assertEqual(m["lo"], "ok", p.stdout)                         # W-34: records= skips it; logout= says it
         self.assertTrue(5.0 <= float(m["pub_s"]) < 10.0, lines[0])         # first IDR + 5 s (D22)
         self.assertGreaterEqual(int(m["frames"]), 150, lines[0])           # 15 s at 25 fps, from the first IDR
         self.assertEqual((m["derr"], m["mode"], m["dev"]), ("0", "40.000", "0.000"), lines[0])
```

- [ ] **Step 2: Run them and see them fail.**

<!-- run: task7.red -->
```bash
ez test_helper_w34.py -k LogoutRuns -k Budget -k EvsDefault 2>&1 | grep -E '^(FAIL|ERROR):|Error:' | cut -c1-150
ez test_helper_w34.py -k LogoutRuns -k Budget -k EvsDefault 2>&1 | tail -1
```

  Expected: no `main.logout_budget`; no logout record after `stop`, `start_timeout`, `session_end`, the P1 live login or a go2rtc that is gone; `IndexError` in the two mode subtests; `FAILED (failures=5, errors=3)`. `test_p1_ends_send_no_logout` passes at once (nothing logs out yet). Mutant 9
  shows it can fail.

- [ ] **Step 3: Send the logout and write its record.** It comes after W-25's `gate.say` line and before ffmpeg's
  close. It is gated on the captured login, not on the phase (D9). It runs in a `finally` around that line, which
  stays as W-25 wrote it. When go2rtc itself is gone, as in a go2rtc unit restart (S15) or `kill -9`, the helper's
  stderr pipe has no reader. The line's write then raises `BrokenPipeError`, and a plain call after it would never
  run. The dry run's W5 scenarios found this: three of three stops had no logout record.
  `test_stop_logs_out_when_go2rtc_is_gone` pins it.

<!-- block: task7.code -->
```diff
diff --git a/spike/ezviz/ezviz_source/camera.py b/spike/ezviz/ezviz_source/camera.py
index 23e1bcc..2671f86 100644
--- a/spike/ezviz/ezviz_source/camera.py
+++ b/spike/ezviz/ezviz_source/camera.py
@@ -25,6 +25,7 @@ from pyezvizapi.streaming.local.session import (
     open_hcnetsdk_command_port_generated_multi_socket_stream,
 )
 
+from . import signals
 from . import timeline as _timeline
 from .camfile import Camera
 
@@ -105,6 +106,7 @@ class CameraSession:
         # pre-login connect. The keepalive thread can reach this factory lazily after a media-socket invalidation
         # (client.connect() reconnects on demand); the hook is latched by logged_in, so that is harmless.
         if not self.logged_in and self._stream.login_session is not None:
+            signals.hook("pause_call2")         # W-34 D9 test: a SIGTERM after login() returned, before call 2
             self.logged_in = True
             h0 = time.monotonic()
             try:
diff --git a/spike/ezviz/ezviz_source/constants.py b/spike/ezviz/ezviz_source/constants.py
index ba3b0cc..aabc240 100644
--- a/spike/ezviz/ezviz_source/constants.py
+++ b/spike/ezviz/ezviz_source/constants.py
@@ -37,3 +37,6 @@ AUDIO_GAP_S = 1.0              # gate GB (Task 15)
 ST_MAX_MS = 600000             # W-34 D4: every st value is clamped to 0..600000 ms
 ST_MAX_CALLS = 12              # W-34 D4, R1: login + 10 plan steps + one lazy reconnect
 ST_MAX_BYTES = 384             # W-34 D4: the serialized st
+LOGOUT_S = 1.5                 # W-34 D10: connect + send + one read of the logout
+LOGOUT_RESERVE_S = 1.5         # W-34 D10: kept from a running alarm for the record and ffmpeg's kill
+LOGOUT_MIN_S = 0.25            # W-34 D10: under this the frame is not sent (res skip)
diff --git a/spike/ezviz/ezviz_source/main.py b/spike/ezviz/ezviz_source/main.py
index 4f41b94..614ecde 100644
--- a/spike/ezviz/ezviz_source/main.py
+++ b/spike/ezviz/ezviz_source/main.py
@@ -18,6 +18,12 @@ from .audio import AudioTrack
 SIG_EV = {"P1": "net_fail", "P2": "start_timeout", "P3": "stop"}      # T-END E4, E7, E13
 
 
+def logout_budget(rem: float):
+    """W-34 D10: the logout's seconds, given the armed alarm's remaining time (0: none armed); None means skip."""
+    b = C.LOGOUT_S if rem == 0 else min(C.LOGOUT_S, rem - C.LOGOUT_RESERVE_S)
+    return b if b >= C.LOGOUT_MIN_S else None
+
+
 class _SessionEnd(Exception):
     pass
 
@@ -165,6 +171,21 @@ class Helper:
         except Exception:                                    # noqa: BLE001
             return None
 
+    def _logout(self) -> None:
+        """W-34 D8-D11: one bounded logout for a captured login, after the end record, and its own record."""
+        try:
+            if self.sess is None or not self.sess.login_captured():
+                return
+            budget = logout_budget(signal.getitimer(signal.ITIMER_REAL)[0])
+            t0 = time.monotonic()
+            res, sent = ("skip", 0) if budget is None else self.sess.logout(budget)
+            t = time.time()
+            with ledger.Ledger(self.lp) as L:
+                L.append({"t": t, "ev": "logout", "dur": round(time.monotonic() - t0, 3), "res": res, "sent": sent,
+                          "a": self.attempt_t})
+        except Exception:                                    # noqa: BLE001 - D11: the end record already stands
+            pass
+
     def _close(self) -> None:
         """The camera session only (R2-N3): ffmpeg is closed by end(), after the record (D17 order)."""
         signals.hook("pause_close")                          # L1 test: widen the window for a 2nd SIGTERM
@@ -198,7 +219,10 @@ class Helper:
                     break
                 except signals.Terminating:                  # R2-N9: raised at most once (L1), before the section
                     ev, code = self._term(ev, code)
-            gate.say(self.name, (f"{ev} {self._why(ev)}" if self._why(ev) else ev) + self._audio_end())
+            try:
+                gate.say(self.name, (f"{ev} {self._why(ev)}" if self._why(ev) else ev) + self._audio_end())
+            finally:                                         # W-34 D9: go2rtc gone (EPIPE on the line) logs out too
+                self._logout()                               # W-34 D9: after the record, before ffmpeg's close
             if self.out is not None:                         # R2-N3: ffmpeg after the record, inside the alarm budget
                 rem = signal.getitimer(signal.ITIMER_REAL)[0]    # alarm(4) and ITIMER_REAL share the timer
                 wait = 2.0 if rem == 0 else min(2.0, max(0.0, rem - 0.5))
```

- [ ] **Step 4: Run them and see them pass.** Then run the timing battery (S13) and the readers' files under the lock.

<!-- run: task7.green -->
```bash
ez test_helper_w34.py -k LogoutRuns -k Budget -k EvsDefault -k StOnEndRecord -k StBuilder 2>&1 | tail -1
$LOCK "$PY" -m unittest discover -s tests/ezviz -p test_helper_w34.py -k LogoutTiming 2>&1 | grep -E 'evidence|^OK|^FAILED'
$LOCK bash -c 'for f in test_helper_s1.py test_helper_s14.py test_helper_w27.py test_probe.py; do printf "%s " "$f"; "$0" -m unittest discover -s tests/ezviz -p "$f" 2>&1 | tail -1; done' "$PY"
```

  Expected: `OK`. Then two evidence lines, `D10 p2-: 20 runs, worst exit … s after SIGTERM, rc 0, logout tmo/skip`
  and the same for `p3-`, then `OK`. Then four lines that end in `OK`. The dry run's worst exits were
  1.57 s (P2) and 1.57 s (P3) on `d54772f`; 1.57 s and 1.60 s in the first run on `9ee34ce`.

- [ ] **Step 5: The mutants (spec mutations 6, 8, 9 and 10).**

<!-- run: task7.mutants -->
```bash
mutate spike/ezviz/ezviz_source/main.py "                self._logout()                               # W-34 D9: after the record, before ffmpeg's close" '                pass' -- ez test_helper_w34.py -k test_stop_logs_out_once
mutate spike/ezviz/ezviz_source/main.py '            if self.sess is None or not self.sess.login_captured():' '            if self.sess is None:' -- ez test_helper_w34.py -k test_p1_ends_send_no_logout
mutate spike/ezviz/ezviz_source/main.py "            try:
                gate.say(self.name, (f\"{ev} {self._why(ev)}\" if self._why(ev) else ev) + self._audio_end())
            finally:                                         # W-34 D9: go2rtc gone (EPIPE on the line) logs out too
                self._logout()                               # W-34 D9: after the record, before ffmpeg's close" \
  "            gate.say(self.name, (f\"{ev} {self._why(ev)}\" if self._why(ev) else ev) + self._audio_end())" \
  '                    signals.hook("pause_end")                # R2-N9 test: a SIGTERM before the section' \
  '                    self._logout()
                    signals.hook("pause_end")                # R2-N9 test: a SIGTERM before the section' \
  -- ez test_helper_w34.py -k test_stop_logs_out_once
mutate spike/ezviz/ezviz_source/main.py "            try:
                gate.say(self.name, (f\"{ev} {self._why(ev)}\" if self._why(ev) else ev) + self._audio_end())
            finally:                                         # W-34 D9: go2rtc gone (EPIPE on the line) logs out too
                self._logout()                               # W-34 D9: after the record, before ffmpeg's close" \
  "            gate.say(self.name, (f\"{ev} {self._why(ev)}\" if self._why(ev) else ev) + self._audio_end())
            self._logout()" \
  -- ez test_helper_w34.py -k test_stop_logs_out_when_go2rtc_is_gone
mutate spike/ezviz/ezviz_source/main.py '            res, sent = ("skip", 0) if budget is None else self.sess.logout(budget)' '            res, sent = self.sess.logout(10.0)' -- $LOCK "$PY" -m unittest discover -s tests/ezviz -p test_helper_w34.py -k test_p3_sigterm
```

  Expected: five `mutant killed` lines.
  - Mutation 6 (no logout): `['published', 'stop'] != ['stop', 'logout']`.
  - Mutation 9 (no captured-login gate): a logout record after `--reject` and after `--silent-before-challenge`.
  - Mutation 10 (the logout moved before the end record): `['logout', 'stop'] != ['stop', 'logout']`.
  - Mutation 8 (an unbounded logout): `(-14, ['stop']) != (0, ['stop'])`. The alarm kills the helper after the
    end record and before any logout record.
  - Mutant D9g (the logout as a plain call after the line, no `finally`): `['published', 'stop'] != ['stop', 'logout']`
    in `test_stop_logs_out_when_go2rtc_is_gone`.

- [ ] **Step 6: Commit.**

```bash
git add -A && git commit -m "feat(ezviz): one bounded logout after every logged-in end, recorded (W-34 D9, D10)"
```

---

### Task 8: `ezviz-ledger.sh` and the ledger docstring (D12, D4 measured)

**Files:** Modify `tests/hub/ezviz-ledger.sh`, `tests/hub/ezviz-ledger.test.sh`, `spike/ezviz/ezviz_source/ledger.py` (docstring).

**Interfaces:** The tool's line gains ` logouts_since=<res:n,…|->`, after `audio_since=`. It lists `res` values in
the order `ok, nak, err, tmo, skip`, then `other`, and shows only the non-zero ones. `last=` names the last record
that is not a `logout`.

- [ ] **Step 1: Write the test changes.** Every expected full line gains ` logouts_since=-`. The new case `lo` has
  logouts and an `st`.

<!-- block: task8.test -->
```diff
diff --git a/tests/hub/ezviz-ledger.test.sh b/tests/hub/ezviz-ledger.test.sh
index 3a06e63..a650e4c 100755
--- a/tests/hub/ezviz-ledger.test.sh
+++ b/tests/hub/ezviz-ledger.test.sh
@@ -16,8 +16,8 @@ run() {  # run NAME -- args; PRE seeds $T/$n/st/common/ezviz/state
 rc() { cat "$T/$1.rc"; }; O() { cat "$T/$1.out"; }; S='$T/$n/st/common/ezviz/state'; LJ='$T/$n/st/common/ezviz'
 PRE="{ L 0 attempt; L 2 login_ok; L 9 published; L 3000 stop; L 3010 attempt; L 3012 login_ok; L 3020 published; } > $S/cam1.ledger; { L 0 attempt; L 1 net_fail; L 100 attempt; L 102 login_ok; L 110 published; } > $S/cam2.ledger" run a -- --since $((E + 3005))
 check "two healthy ledgers: exit 0" 0 "$(rc a)"
-check "cam1 line" "ledger cam1: attempts=2 login_ok=2 published=2 ends=stop:1 open=P3 latched=0 max_attempts_any_60min=2 attempts_since=1 login_ok_since=1 last=published@2026-11-06T22:10:20Z audio_last=- audio_since=none:1" "$(O a | head -n 1)"
-check "cam2 line" "ledger cam2: attempts=2 login_ok=1 published=1 ends=net_fail:1 open=P3 latched=0 max_attempts_any_60min=2 attempts_since=0 login_ok_since=0 last=published@2026-11-06T21:21:50Z audio_last=- audio_since=-" "$(O a | grep '^ledger cam2:')"
+check "cam1 line" "ledger cam1: attempts=2 login_ok=2 published=2 ends=stop:1 open=P3 latched=0 max_attempts_any_60min=2 attempts_since=1 login_ok_since=1 last=published@2026-11-06T22:10:20Z audio_last=- audio_since=none:1 logouts_since=-" "$(O a | head -n 1)"
+check "cam2 line" "ledger cam2: attempts=2 login_ok=1 published=1 ends=net_fail:1 open=P3 latched=0 max_attempts_any_60min=2 attempts_since=0 login_ok_since=0 last=published@2026-11-06T21:21:50Z audio_last=- audio_since=- logouts_since=-" "$(O a | grep '^ledger cam2:')"
 check "the last line is the limits line (no file: the default ceiling)" "limits logins_per_hour=60 source=default" "$(O a | tail -n 1)"
 check "one remote command, and it reads limits.json" "1 1" "$(grep -c 'ezviz/limits.json' "$T/a/st/cmds") $(wc -l < "$T/a/st/cmds")"
 F4="{ L 0 attempt; L 1 net_fail; L 61 attempt; L 62 net_fail; L 400 attempt; L 401 net_fail; L 3599 attempt; } > $S/cam1.ledger"
@@ -55,8 +55,8 @@ recs() { O "$1" | awk -v c="$2:" '$1 == "ledger" && $2 == c { n = 0; last = ""
   print n, last }'; }
 PRE="{ L 0 attempt; L 2 login_ok; printf '{\"t\":'; } > $S/cam1.ledger; { L 0 attempt; L 2 login_ok; L 9 published; } > $S/cam2.ledger" run t --
 check "C5: torn cam1 and healthy cam2: exit 0" 0 "$(rc t)"
-check "C5: cam1 parsed with the torn line dropped" 1 "$(O t | grep -c '^ledger cam1: attempts=1 login_ok=1 published=0 .*last=login_ok@2026-11-06T21:20:02Z audio_last=- audio_since=-$')"
-check "C5: cam2 present and correct" "ledger cam2: attempts=1 login_ok=1 published=1 ends=- open=P3 latched=0 max_attempts_any_60min=1 attempts_since=1 login_ok_since=1 last=published@2026-11-06T21:20:09Z audio_last=- audio_since=none:1" "$(O t | grep '^ledger cam2:')"
+check "C5: cam1 parsed with the torn line dropped" 1 "$(O t | grep -c '^ledger cam1: attempts=1 login_ok=1 published=0 .*last=login_ok@2026-11-06T21:20:02Z audio_last=- audio_since=- logouts_since=-$')"
+check "C5: cam2 present and correct" "ledger cam2: attempts=1 login_ok=1 published=1 ends=- open=P3 latched=0 max_attempts_any_60min=1 attempts_since=1 login_ok_since=1 last=published@2026-11-06T21:20:09Z audio_last=- audio_since=none:1 logouts_since=-" "$(O t | grep '^ledger cam2:')"
 PRE="{ L 0 attempt; L 2 login_ok; L 9 published; L 70 stop; L 200 attempt; L 201 net_fail; } > $S/cam1.ledger" run lc --
 loc=$(python3 -I -B -c 'import sys; sys.path.insert(0, sys.argv[1]); from ezviz_source.ledger import parse
 r = parse(open(sys.argv[2], "rb").read()); print(len(r), r[-1]["ev"])' spike/ezviz "$T/lc/st/common/ezviz/state/cam1.ledger")
@@ -87,7 +87,15 @@ check "a non-string why counts as the plain class, no crash (Review Focus 5)" "0
 LA() { printf '{"t":%s,"ev":"published","dur":null,"audio":"%s"}\n' "$(( E + $1 ))" "$2"; }   # LA <offset s> <audio>
 PRE="{ L 0 attempt; L 2 login_ok; LA 9 off; L 3000 stop; L 3010 attempt; L 3012 login_ok; LA 3020 on; L 4000 stop; L 4100 attempt; L 4102 login_ok; LA 4110 silent; } > $S/cam1.ledger; { L 0 attempt; L 2 login_ok; L 9 published; } > $S/cam2.ledger" run au -- --since $((E + 3005))
 check "audio: exit 0" 0 "$(rc au)"
-check "audio: the last published says silent; since: on 1, silent 1 (the off one is older)" 1 "$(O au | grep -c '^ledger cam1: .* audio_last=silent audio_since=on:1,silent:1$')"
-check "audio: a record without the field (an older helper) reads as -" 1 "$(O au | grep -c '^ledger cam2: .* audio_last=- audio_since=-$')"
+check "audio: the last published says silent; since: on 1, silent 1 (the off one is older)" 1 "$(O au | grep -c '^ledger cam1: .* audio_last=silent audio_since=on:1,silent:1 logouts_since=-$')"
+check "audio: a record without the field (an older helper) reads as -" 1 "$(O au | grep -c '^ledger cam2: .* audio_last=- audio_since=- logouts_since=-$')"
+# W-34 D12: last= skips logout records; logouts_since= counts them by res; st is never printed
+LO() { printf '{"t":%s,"ev":"logout","dur":0.05,"res":"%s","sent":1,"a":%s}\n' "$(( E + $1 ))" "$2" "$(( E + $3 ))"; }   # LO <offset> <res> <attempt offset>
+LS() { printf '{"t":%s,"ev":"stop","dur":2991.0,"st":{"imp":180,"c":[[430,6]],"pk":1890}}\n' "$(( E + $1 ))"; }
+PRE="{ L 0 attempt; L 2 login_ok; L 9 published; LS 3000; LO 3001 ok 0; L 3060 attempt; L 3062 login_ok; L 3070 start_timeout; LO 3070 tmo 3060; L 3200 attempt; L 3202 login_ok; L 3210 published; L 3300 stop; LO 3301 nak 3200; } > $S/cam1.ledger; { L 0 attempt; L 2 login_ok; L 9 published; } > $S/cam2.ledger" run lo -- --since $((E + 3050))
+check "logout: exit 0" 0 "$(rc lo)"
+check "logout: last= is the session's end, not its logout; since: nak 1, tmo 1 (the ok one is older)" 1 "$(O lo | grep -c '^ledger cam1: attempts=3 login_ok=3 published=2 ends=start_timeout:1,stop:2 open=- .* last=stop@2026-11-06T22:15:00Z audio_last=- audio_since=none:1 logouts_since=nak:1,tmo:1$')"
+check "logout: st is not printed" 0 "$(O lo | grep -c 'imp\|pk')"
+check "logout: a ledger without logouts reads -" 1 "$(O lo | grep -c '^ledger cam2: .* logouts_since=-$')"
 [ "$fail" = 0 ] && echo "ezviz-ledger.test: all ok" || echo "ezviz-ledger.test: FAILURES"
 exit "$fail"
```

- [ ] **Step 2: Run it and see it fail.**

<!-- run: task8.red -->
```bash
bash tests/hub/ezviz-ledger.test.sh 2>&1 | grep -c '^FAIL'; bash tests/hub/ezviz-ledger.test.sh 2>&1 | tail -1
```

  Expected: `8` FAIL lines, then `ezviz-ledger.test: FAILURES`.

- [ ] **Step 3: Teach the tool.**

<!-- block: task8.code -->
```diff
diff --git a/spike/ezviz/ezviz_source/ledger.py b/spike/ezviz/ezviz_source/ledger.py
index 24fb95c..6a363ac 100644
--- a/spike/ezviz/ezviz_source/ledger.py
+++ b/spike/ezviz/ezviz_source/ledger.py
@@ -1,8 +1,9 @@
 """The per-camera ledger (spec §4.3, D18, D21; plan P8, SF12). Stdlib only.
 
 One JSON object per line: {"t": epoch, "ev": str, "dur": float|None} plus "syn": true on synthetic records,
-"why" on an end a watchdog chose (W-27 D5) and "audio" on "published" (W-25 D21). Every reader ignores a key it
-does not know.
+"why" on an end a watchdog chose (W-27 D5), "audio" on "published" (W-25 D21) and "st" on an end (W-34 D1, the
+start timeline). W-34 D11 adds "logout" records ({"res", "sent", "a"}), written after their session's end. Every
+reader ignores a key, and a record class, it does not know.
 A torn LAST line is skipped; any other bad line raises LedgerDamaged (P8). The ledger lock is flock on the
 ledger file itself (D18); because trim() replaces the file, a locker re-checks after flock that it holds the
 inode the path names now, and retries if not (SF12). trim() must be the last operation under a lock.
diff --git a/tests/hub/ezviz-ledger.sh b/tests/hub/ezviz-ledger.sh
index a925c0c..f2b2cee 100755
--- a/tests/hub/ezviz-ledger.sh
+++ b/tests/hub/ezviz-ledger.sh
@@ -13,6 +13,9 @@
 # already counts it as policy.decide will at the camera's next start (an open P2 is a rung, not a latch: W-33 D2).
 # The last line is `limits logins_per_hour=<n> source=file|default|invalid`: the ceiling in effect, parsed with the
 # repo's own ezviz_source.limits.parse (no file: the default 60; a file that is not valid: 3).
+# W-34 D12: last= is the last record that is not a `logout` (a logout follows its session's end); logouts_since=
+# counts the logout records since --since by res, in the order ok,nak,err,tmo,skip (other: any other value), or -.
+# The end records' `st` is never printed.
 # Usage: M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> tests/hub/ezviz-ledger.sh [--since <epoch>]
 # Exit: 0 ok; 1 a camera is latched, its ledger is damaged, a rolling 60 min holds more attempts than the hub's
 #       ceiling in effect (the `limits` line: limits.json, else the default 60), or the hub's answer is incomplete;
@@ -89,14 +92,18 @@ for name in order:
                       else "none" if "audio" not in r else "other")
     alast = aval(pubs[-1]) if pubs and "audio" in pubs[-1] else "-"
     asince = collections.Counter(aval(r) for r in pubs if r["t"] >= since)
-    last = "none"
-    if recs:
-        ts = datetime.datetime.fromtimestamp(recs[-1]["t"], datetime.timezone.utc)
-        last = recs[-1]["ev"] + "@" + ts.strftime("%Y-%m-%dT%H:%M:%SZ")
+    los = collections.Counter(r.get("res") if r.get("res") in ("ok", "nak", "err", "tmo", "skip") else "other"
+                              for r in recs if r["ev"] == "logout" and r["t"] >= since)
+    lsince = ",".join(f"{k}:{los[k]}" for k in ("ok", "nak", "err", "tmo", "skip", "other") if los[k]) or "-"
+    last, own = "none", [r for r in recs if r["ev"] != "logout"]
+    if own:
+        ts = datetime.datetime.fromtimestamp(own[-1]["t"], datetime.timezone.utc)
+        last = own[-1]["ev"] + "@" + ts.strftime("%Y-%m-%dT%H:%M:%SZ")
     print(f"ledger {name}: attempts={len(att)} login_ok={n('login_ok')} published={n('published')} "
           f"ends={','.join(f'{k}:{v}' for k, v in sorted(ends.items())) or '-'} open={op} latched={int(latched)} "
           f"max_attempts_any_60min={mx} attempts_since={n('attempt', since)} login_ok_since={n('login_ok', since)} last={last} "
-          f"audio_last={alast} audio_since={','.join(f'{k}:{v}' for k, v in sorted(asince.items())) or '-'}")
+          f"audio_last={alast} audio_since={','.join(f'{k}:{v}' for k, v in sorted(asince.items())) or '-'} "
+          f"logouts_since={lsince}")
     bad = bad or latched or mx > lim.logins_per_hour
 print(f"limits logins_per_hour={lim.logins_per_hour} source={lim.source}")
 sys.exit(1 if bad else 0)
```

- [ ] **Step 4: Run it and see it pass.**

<!-- run: task8.green -->
```bash
bash tests/hub/ezviz-ledger.test.sh 2>&1 | grep -c '^ok'; bash tests/hub/ezviz-ledger.test.sh 2>&1 | tail -1
```

  Expected: `44`, then `ezviz-ledger.test: all ok`.

- [ ] **Step 5: The mutant, and D4's measurement.**

<!-- run: task8.mutants -->
```bash
mutate tests/hub/ezviz-ledger.sh '    last, own = "none", [r for r in recs if r["ev"] != "logout"]' '    last, own = "none", recs' -- bash tests/hub/ezviz-ledger.test.sh
"$PY" -I - spike/ezviz <<'EOF'
"""W-34 D4: parse time of 7 days at 60 sessions an hour (10,080), without and with a typical st and a logout each."""
import json, sys, time
sys.path.insert(0, sys.argv[1])
from ezviz_source import ledger
ST = {"imp": 182, "rsa": 241, "hk": 35, "c": [[430, 6]] + [[995 + 15 * i, 4] for i in range(10)], "pk": 1890,
      "idr": 1932, "out": 2410}
def build(with_st):
    out, t = [], 1.79e9
    for _ in range(10080):
        for dt, ev, dur in ((0, "attempt", None), (2, "login_ok", None), (9, "published", None), (59, "stop", 59.0)):
            r = {"t": t + dt, "ev": ev, "dur": dur}
            if with_st and ev == "stop":
                r["st"] = ST
            out.append(json.dumps(r, separators=(",", ":")))
        if with_st:
            out.append(json.dumps({"t": t + 59.1, "ev": "logout", "dur": 0.05, "res": "ok", "sent": 1, "a": t},
                                  separators=(",", ":")))
        t += 60
    return ("\n".join(out) + "\n").encode()
print("typical st bytes:", len(json.dumps(ST, separators=(",", ":"))))
for w in (False, True):
    data = build(w)
    times = []
    for _ in range(5):
        t0 = time.perf_counter(); ledger.parse(data); times.append(time.perf_counter() - t0)
    print(f"{'with st + logout' if w else 'without st'}: {len(data) / 1e6:.2f} MB, parse best of 5 {min(times):.3f} s")
EOF
```

  Expected: `mutant killed`. Then `typical st bytes: 164` and two parse lines. The dry run gave
  `without st: 1.81 MB, parse best of 5 0.085-0.088 s` and `with st + logout: 4.34 MB, parse best of 5 0.148-0.210 s` in two runs. **If the "with" line exceeds 0.5 s, stop and tell the controller (spec D4).**

- [ ] **Step 6: Commit.**

```bash
git add -A && git commit -m "feat(hub): ezviz-ledger.sh shows the end, not its logout, and counts logouts (W-34 D12)"
```

---

### Task 9: go2rtc scenarios: D5's gate, 4.5 s and 8 s steps, privacy (S11, S12, S14, D14)

**Files:** Modify `tests/ezviz/serve-ezviz.test.sh`. It gets:
- the header note;
- `lq end|gaps|lo|outtod|stkeys|launch`;
- `start_fake` extra arguments;
- `mkenv`'s `starttimeout30` mutation and its diff check;
- `debug`, `private` and `first_end`;
- the scenarios `scen_W5`, `scen_W12` and `scen_W8`;
- the run block;
- `EXPECTED` from 69 to 103.

**Interfaces:** None for other tasks. The scenarios read the ledger through `lq`, and read go2rtc's log for the
debug line `[exec] run rtsp launch=<duration>` (go2rtc 1.9.14 `exec.go` L205-209). That line needs
`log: {exec: debug}`, which each W scenario appends to its own `config.yml`; the generator deep-merges it.

- [ ] **Step 1: Write the scenarios.** W12m is the live counterpart of mutant 4. Its private generator has
  `STARTTIMEOUT_S = 30`, and the same 4.5 s camera must then end as `start_timeout` at about 30 s.

<!-- block: task9.test -->
```diff
diff --git a/tests/ezviz/serve-ezviz.test.sh b/tests/ezviz/serve-ezviz.test.sh
index 472e73b..eda911b 100755
--- a/tests/ezviz/serve-ezviz.test.sh
+++ b/tests/ezviz/serve-ezviz.test.sh
@@ -21,6 +21,13 @@
 # Login budgets: each scenario has its own $SNAP_DATA/$SNAP_COMMON and its own fake camera; 6, 8b and 9 write a
 # ceiling-3 limits.json (W-33 D11) and seed the ledger with 3 finished (published, stop) sessions, so the ceiling
 # holds the camera in budget_wait at go2rtc's start.
+# W-34 (spec D5, D6, D14; card S11, S12, S14): W5a-c are D5's gate (st.out 0-1.0 s after go2rtc's debug
+# `[exec] run rtsp launch=` line, 3 of 3, plus the stop's st shape and its logout); W12 is a 4.5 s-per-step camera that
+# publishes between 30 and 60 s, and W12m the same against a private generator with STARTTIMEOUT_S = 30, which ends as
+# start_timeout; W8 is an 8 s-per-step camera that go2rtc ends at 60 s. Those scenarios add `log: {exec: debug}` to
+# their own config.yml (the generator deep-merges it). The record helpers skip W-34's `logout` records, which
+# follow a session's end; every W scenario greps its ledger and helper lines for the camera's serial, port, host
+# and code (S14).
 # Processes: every process runs in a session/process group this test created; cleanup kills those groups by PGID
 # and the last check asserts that no process naming the temp dir is left. Needs: the local amd64 frigate file and
 # its sha256, unsquashfs (else SKIP), python3 with PyYAML, curl, the W-23 venv (tests/ezviz/venv.sh).
@@ -86,9 +93,60 @@ def recs(p):
             pass
     return out
 cmd, path, args = sys.argv[1], sys.argv[2], sys.argv[3:]
+END = {"auth_fail", "net_fail", "session_end", "output_end", "stop", "start_timeout", "unknown_end", "protocol_fail"}
+def end_of(path, since):    # W-34: the first end record at or after SINCE, and its session's attempt time
+    rs = recs(path)
+    for i, r in enumerate(rs):
+        if r["ev"] in END and r["t"] >= since:
+            return r, next((x["t"] for x in reversed(rs[:i]) if x["ev"] == "attempt"), None)
+    return None, None
 if cmd == "evs":            # evs LEDGER [SINCE]: W-34's logout records left out
     since = float(args[0]) if args else float("-inf")
     print(" ".join(r["ev"] for r in recs(path) if r["t"] >= since and r["ev"] != "logout"))
+elif cmd == "end":          # end LEDGER SINCE: "ev dur npairs pk idr out fx" of the first end at or after SINCE
+    r, _ = end_of(path, float(args[0]))
+    st = (r or {}).get("st") or {}
+    print("-" if r is None else " ".join([r["ev"], "%.1f" % (r["dur"] or 0), str(len(st.get("c", [])))]
+                                       + [str(st.get(k, "-")) for k in ("pk", "idr", "out", "fx")]))
+elif cmd == "gaps":         # gaps LEDGER SINCE LO HI: "n_in n_short max" of the start gaps (s) between the plan's calls
+    r, _ = end_of(path, float(args[0]))   # 2..n of that end: how many lie in [LO, HI], how many under 0.5 s, the largest
+    lo_, hi_ = float(args[1]), float(args[2])
+    c = [p[0] for p in ((r or {}).get("st") or {}).get("c", [])][1:]
+    g = [(b - a) / 1000 for a, b in zip(c, c[1:])]
+    print("%d %d %.2f" % (sum(lo_ <= x <= hi_ for x in g), sum(x < 0.5 for x in g), max(g)) if g else "- - -")
+elif cmd == "lo":           # lo LEDGER SINCE: "res sent paired" of the first logout after that end (paired: a = attempt)
+    r, a = end_of(path, float(args[0]))
+    lo = next((x for x in recs(path) if r is not None and x["ev"] == "logout" and x["t"] >= r["t"]), None)
+    print("-" if lo is None else "%s %s %d" % (lo.get("res"), lo.get("sent"), int(lo.get("a") == a)))
+elif cmd == "outtod":       # outtod LEDGER SINCE: the local time of day (s) of attempt + st.out of that end
+    import datetime
+    r, a = end_of(path, float(args[0]))
+    out = ((r or {}).get("st") or {}).get("out")
+    if out is None or a is None:
+        print("")
+    else:
+        d = datetime.datetime.fromtimestamp(a + out / 1000)
+        print("%.3f" % (d.hour * 3600 + d.minute * 60 + d.second + d.microsecond / 1e6))
+elif cmd == "stkeys":       # stkeys LEDGER: 1 iff every st holds only D1's keys and integers ([int, int] pairs in c)
+    ok = True
+    for r in recs(path):
+        for k, v in (r.get("st") or {}).items():
+            ok = ok and k in ("imp", "rsa", "hk", "c", "pk", "idr", "out", "fx") and (
+                all(isinstance(p, list) and len(p) == 2 and all(type(x) is int for x in p) for p in v)
+                if k == "c" else type(v) is int)
+    print(int(ok))
+elif cmd == "launch":       # launch GLOG: "tod_s launch_s" of go2rtc's first `[exec] run rtsp launch=` debug line
+    import re
+    m = next((m for m in (re.search(r"^(\d\d):(\d\d):(\d\d)\.(\d{3}) .*\[exec\] run rtsp launch=(\S+)", ln)
+                          for ln in open(path, errors="replace")) if m), None)
+    if m is None:
+        print("- -")
+    else:
+        h, mi, s, ms, dur = m.groups()
+        g = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m(?!s))?(?:([\d.]+)(s|ms|µs|us))?", dur)
+        secs = 0.0 if g is None else (int(g.group(1) or 0) * 3600 + int(g.group(2) or 0) * 60
+                                      + float(g.group(3) or 0) * {"s": 1, "ms": 1e-3, "µs": 1e-6, "us": 1e-6}.get(g.group(4), 1))
+        print("%.3f %.3f" % (int(h) * 3600 + int(mi) * 60 + int(s) + int(ms) / 1000, secs))
 elif cmd == "count":        # count LEDGER EV [SINCE]
     since = float(args[1]) if len(args) > 1 else float("-inf")
     print(sum(1 for r in recs(path) if r["ev"] == args[0] and r["t"] >= since))
@@ -180,7 +238,8 @@ ceiling3() { mkdir -p "$1/common/ezviz" && chmod 700 "$1/common/ezviz"; printf '
 # mkenv ID MUTATION: a fake $SNAP, $SNAP_DATA and $SNAP_COMMON with private copies of the snap's scripts.
 #   MUTATION none | no_rearm (6m: go2rtc-run without the ezviz-rearm line) | no_api_override (9m: generator step 7
 #   cut) | no_killsignal (11m: the generator's exec line without #killsignal=15#killtimeout=5) | no_stall_deadline
-#   (12m: the helper runs a private copy of ezviz_source with W-27 D2's deadline check disabled)
+#   (12m: the helper runs a private copy of ezviz_source with W-27 D2's deadline check disabled) | starttimeout30
+#   (W12m: the generator's STARTTIMEOUT_S = 30, so the exec line has no #starttimeout and go2rtc waits 30 s)
 mkenv() {
   local E=$T/$1 mut=$2 s
   s=$E/snap
@@ -200,6 +259,7 @@ mkenv() {
     sed -i '/^    # --- 7\. force the API settings/,/^    # --- 5\. write/{/^    # --- 5\. write/!d}' "$s/bin/go2rtc-config-gen.py"
   fi
   if [ "$mut" = no_killsignal ]; then sed -i 's/ {output}#killsignal=15#killtimeout=5" % (/ {output}" % (/' "$s/bin/go2rtc-config-gen.py"; fi
+  if [ "$mut" = starttimeout30 ]; then sed -i 's/^STARTTIMEOUT_S = 60   # W-34 D6$/STARTTIMEOUT_S = 30/' "$s/bin/go2rtc-config-gen.py"; fi
   if [ "$mut" = no_stall_deadline ]; then
     # 12m: the deadline CHECK disabled (plan rev 2, B2), so poll() gets a negative timeout and waits forever, as the
     # hub's helper waited in its blocking write. The module name stays an argv word, so the helper's cmdline still
@@ -237,6 +297,9 @@ EOF
     local addl; addl=$(diff spike/bin/go2rtc-config-gen.py "$s/bin/go2rtc-config-gen.py" | grep '^>' | sed 's/^> //')
     check "$1: private generator = the real one with only #killsignal=15#killtimeout=5 cut from the exec line (11m)" \
       "1 1 1 1" "$hunks $add $(case "$del" in *'{output}#killsignal=15#killtimeout=5" % ('*) echo 1;; *) echo 0;; esac) $(case "$addl" in *'{output}" % ('*) echo 1;; *) echo 0;; esac)"
+  elif [ "$mut" = starttimeout30 ]; then
+    check "$1: private generator = the real one with only STARTTIMEOUT_S = 30 (W12m)" "1 1 1" \
+      "$hunks $add $(diff spike/bin/go2rtc-config-gen.py "$s/bin/go2rtc-config-gen.py" | grep -c '^> STARTTIMEOUT_S = 30$')"
   elif [ "$mut" = no_api_override ]; then
     check "$1: private generator = the real one minus step 7 (D20), one deleted hunk, nothing added (9m) [$(diff spike/bin/go2rtc-config-gen.py "$s/bin/go2rtc-config-gen.py" | grep -c '^<') lines cut]" \
       "1 0 1" "$hunks $add $(case "$del" in *"# --- 7. force the API settings"*) echo 1;; *) echo 0;; esac)"
@@ -250,11 +313,12 @@ EOF
   return 0
 }
 
-# start_fake ENV CAM: one fake camera on 127.0.0.1 (a random port; camfile accepts any port), and its camera file.
+# start_fake ENV CAM [ARGS...]: one fake camera on 127.0.0.1 (a random port; camfile accepts any port), and its camera
+# file; ARGS go to fakecam.py (W-34: --slow-steps-s).
 start_fake() {
-  local E=$1 cam=$2
+  local E=$1 cam=$2; shift 2
   spawn "$E/pg.fake.$cam" "$E/fake.$cam.err" "$PY" -I "$REPO/tests/ezviz/fakecam.py" --code "$CODE" --es "$CLIP" \
-    --stats "$E/fake.$cam.json" --port-file "$E/fake.$cam.port" --ledger-at-accept "$(ledger "$E" "$cam")" > /dev/null
+    --stats "$E/fake.$cam.json" --port-file "$E/fake.$cam.port" --ledger-at-accept "$(ledger "$E" "$cam")" "$@" > /dev/null
   wait_until 15 test -s "$E/fake.$cam.port"
   printf 'host=127.0.0.1\nport=%s\nserial=TESTCAM-0001\nlogin=%s\n' "$(cat "$E/fake.$cam.port")" "$CODE" \
     > "$E/data/ezviz/cameras/$cam.conf"
@@ -598,6 +662,87 @@ scen_10() {
   check "10: teardown, groups empty" "0 0 0" "$left $lf1 $lf2"
 }
 
+# ---------------------------------------------------------------- W-34: the start timeline, D5's gate, 60 s starts
+# debug ENV: go2rtc's exec module at debug, so its `[exec] run rtsp launch=` line is logged (exec.go L205-209)
+debug() { printf '  log:\n    exec: debug\n' >> "$1/data/config/config.yml"; }
+# private ENV LEDGER: S14, the helper's lines and the ledger hold no serial, camera host:port or code: prints the hits.
+# The fake camera listens on loopback, and so does go2rtc's own RTSP server, whose URL (the exec line's {output}) go2rtc
+# logs with an exec timeout; so the bare host is no marker here, and the camera's host:port is.
+private() {
+  { cat "$2"; grep -h 'ezviz-source cam1' "$1"/run.*.log "$1/data/go2rtc-logs/current" 2>/dev/null; } \
+    | grep -c -e TESTCAM-0001 -e "$CODE" -e ":$(cat "$1/fake.cam1.port")\b"
+}
+first_end() { [ "$(lq end "$1" "$2")" != - ]; }
+# has_lo LEDGER SINCE: the logout after that end is on the ledger (it follows the end record by milliseconds)
+has_lo() { [ "$(lq lo "$1" "$2")" != - ]; }
+
+# W5 ID: D5's gate on one fresh start (3 instances: 3 of 3), and the stop's st shape and its logout (D14, D8)
+scen_W5() {
+  local id=$1 E=$T/$1 L pg t0 gp lt ls ot d e lo left lf
+  mkenv "$id" none; debug "$E"; L=$(ledger "$E" cam1); start_fake "$E" cam1
+  t0=$(now); pg=$(start_g2r "$E" 1 "http://127.0.0.1:$(cat "$E/pa")")
+  wait_until 60 has_ev "$E" cam1 published; sleep 2
+  gp=$(g2r_pid "$pg"); kill -TERM "$gp"; wait_until 10 no_helper "$pg" cam1; wait_until 5 first_end "$L" "$t0"
+  wait_until 5 has_lo "$L" "$t0"
+  read -r lt ls < <(lq launch "$E/data/go2rtc-logs/current"); ot=$(lq outtod "$L" "$t0")
+  d=$(awk -v a="$ot" -v b="$lt" 'BEGIN { if (a == "" || b == "-") print "x"; else printf "%.3f", a - b }')
+  check "$id (S11, D5 gate): st.out comes 0-1.0 s after go2rtc's [exec] run rtsp launch= line [launch line at $lt (launch=$ls s), out at $ot, out - line = $d s]" \
+    "1 1" "$(ge "$d" 0) $(le "$d" 1.0)"
+  e=$(lq end "$L" "$t0"); lo=$(lq lo "$L" "$t0")
+  check "$id (D14, D8): the stop's st has 11 c pairs, pk, idr and out, no fx; then one logout ok, sent 1, paired by a [end: $e; logout: $lo]" \
+    "stop 11 1 1 1 - | ok 1 1 | 1" "$(set -- $e; echo "$1 $3 $([ "$4" != - ] && echo 1 || echo 0) $([ "$5" != - ] && echo 1 || echo 0) $([ "$6" != - ] && echo 1 || echo 0) $7") | $lo | $(lq count "$L" logout)"
+  check "$id (S14): no serial, camera port, host or code in its ledger or helper lines; st holds only D1's keys and integers [hits=$(private "$E" "$L")]" \
+    "0 1" "$(private "$E" "$L") $(lq stkeys "$L")"
+  left=$(stop_group "$pg"); lf=$(stop_group "$(cat "$E/pg.fake.cam1")")
+  check "$id: teardown, groups empty" "0 0" "$left $lf"
+}
+
+# W12 ID MUTATION: a camera with 4.5 s per control step (D14, card S12): with #starttimeout=60 (none) go2rtc's launch
+# line comes between 30 and 60 s and the session publishes; with STARTTIMEOUT_S = 30 (starttimeout30) go2rtc ends the
+# start at 30 s and the helper writes start_timeout, then its logout.
+scen_W12() {
+  local id=$1 mut=$2 E=$T/$1 L pg gp t0 lt ls e g to left lf
+  mkenv "$id" "$mut"; debug "$E"; L=$(ledger "$E" cam1); start_fake "$E" cam1 --slow-steps-s 4.5
+  t0=$(now); pg=$(start_g2r "$E" 1 "http://127.0.0.1:$(cat "$E/pa")")
+  if [ "$mut" = none ]; then
+    wait_until 75 has_ev "$E" cam1 published
+    read -r lt ls < <(lq launch "$E/data/go2rtc-logs/current"); to=$(glog "$E" | grep -c '\[exec\].*timeout')
+    check "$id (S12): 4.5 s per step, #starttimeout=60: go2rtc's launch= is 30-60 s, the session published, no exec timeout [launch=$ls s; published +$(sub "$(lq first "$L" published "$t0")" "$(lq first "$L" attempt "$t0")") s after the attempt; timeout lines=$to]" \
+      "1 1 1 0" "$(ge "$ls" 30) $(le "$ls" 60) $(has_ev "$E" cam1 published && echo 1 || echo 0) $to"
+    gp=$(g2r_pid "$pg"); kill -TERM "$gp"; wait_until 10 no_helper "$pg" cam1; wait_until 5 first_end "$L" "$t0"
+    g=$(lq gaps "$L" "$t0" 4.3 6.0)
+    # 8 of the 9 gaps between the plan's calls are the 4.5 s steps; one step answers with a body, not a bare header, so
+    # the fake does not slow it, and the next call follows at once (the dry run at 0.5 s: 8 x ~501 ms, then 1 ms)
+    check "$id (D14): the st call gaps show the 4.5 s steps [gaps in 4.3-6.0 s, gaps under 0.5 s, largest: $g; end: $(lq end "$L" "$t0")]" \
+      "8 1 1" "$(set -- $g; echo "$1 $2 $(le "$3" 6.0)")"
+  else
+    wait_until 75 first_end "$L" "$t0"; wait_until 5 has_lo "$L" "$t0"
+    e=$(lq end "$L" "$t0"); to=$(glog "$E" | grep -c '\[exec\].*timeout')
+    check "$id (S12): the same camera against #starttimeout 30 ends as start_timeout at about 30 s, then a logout [end: $e; logout: $(lq lo "$L" "$t0"); go2rtc exec timeout lines=$to]" \
+      "start_timeout 1 1 1" "$(set -- $e; echo "$1 $(ge "$2" 29) $(le "$2" 36)") $([ "$(lq lo "$L" "$t0")" != - ] && echo 1 || echo 0)"
+  fi
+  check "$id (S14): no serial, camera port, host or code in its ledger or helper lines; st holds only D1's keys and integers [hits=$(private "$E" "$L")]" \
+    "0 1" "$(private "$E" "$L") $(lq stkeys "$L")"
+  left=$(stop_group "$pg"); lf=$(stop_group "$(cat "$E/pg.fake.cam1")")
+  check "$id: teardown, groups empty" "0 0" "$left $lf"
+}
+
+# W8: a camera with 8 s per control step (D14, rev 3 S10): the 8 steps before the media step take >= 64 s, so go2rtc
+# ends the start at 60 s; the helper writes start_timeout with fewer than 11 c pairs and no pk, then its logout.
+scen_W8() {
+  local E=$T/W8 L pg t0 e lo left lf
+  mkenv W8 none; debug "$E"; L=$(ledger "$E" cam1); start_fake "$E" cam1 --slow-steps-s 8
+  t0=$(now); pg=$(start_g2r "$E" 1 "http://127.0.0.1:$(cat "$E/pa")")
+  wait_until 90 first_end "$L" "$t0"; wait_until 5 has_lo "$L" "$t0"
+  e=$(lq end "$L" "$t0"); lo=$(lq lo "$L" "$t0")
+  check "W8 (D14, D6): 8 s per step ends at 60 s as start_timeout, fewer than 11 c pairs, no pk; then a logout paired by a [end: $e; logout: $lo]" \
+    "start_timeout 1 1 1 - 1" "$(set -- $e; echo "$1 $(ge "$2" 59) $(le "$2" 66) $([ "$3" -lt 11 ] && echo 1 || echo 0) $4") $(set -- $lo; echo "${3:-0}")"
+  check "W8 (S14): no serial, camera port, host or code in its ledger or helper lines; st holds only D1's keys and integers [hits=$(private "$E" "$L")]" \
+    "0 1" "$(private "$E" "$L") $(lq stkeys "$L")"
+  left=$(stop_group "$pg"); lf=$(stop_group "$(cat "$E/pg.fake.cam1")")
+  check "W8: teardown, groups empty" "0 0" "$left $lf"
+}
+
 # ---------------------------------------------------------------- run: A beside the re-arm scenarios, then 10
 TS=$SECONDS
 scen_A > "$T/out.A" 2>&1 & PA_=$!
@@ -613,16 +758,26 @@ scen_12 12 none > "$T/out.12" 2>&1 & P12=$!
 scen_12 12m no_stall_deadline > "$T/out.12m" 2>&1 & P12M=$!
 wait "$PA_" "$P6" "$P6M" "$P8A" "$P8B" "$P9" "$P9M" "$P11" "$P11M" "$P12" "$P12M"
 scen_10 > "$T/out.10" 2>&1
-for s in A 6 6m 8a 8b 9 9m 11 11m 12 12m 10; do cat "$T/out.$s"; done
+# W-34: the start scenarios, after the others, so their timing (4.5 s and 8 s steps, 30/60 s budgets) runs unloaded
+scen_W5 W5a > "$T/out.W5a" 2>&1 & PW5A=$!
+scen_W5 W5b > "$T/out.W5b" 2>&1 & PW5B=$!
+scen_W5 W5c > "$T/out.W5c" 2>&1 & PW5C=$!
+scen_W12 W12 none > "$T/out.W12" 2>&1 & PW12=$!
+scen_W12 W12m starttimeout30 > "$T/out.W12m" 2>&1 & PW12M=$!
+scen_W8 > "$T/out.W8" 2>&1 & PW8=$!
+wait "$PW5A" "$PW5B" "$PW5C" "$PW12" "$PW12M" "$PW8"
+for s in A 6 6m 8a 8b 9 9m 11 11m 12 12m 10 W5a W5b W5c W12 W12m W8; do cat "$T/out.$s"; done
 
 # --- nothing of ours is left: no process names the temp dir (every go2rtc, helper, ffmpeg, fake and proxy does) ---
 for pg in $(cat "$T/pgs"); do kill -KILL -- "-$pg" 2>/dev/null; done; sleep 0.5
 check "cleanup: no process left that names the test's temp dir" 0 "$(pgrep -fc -- "$T")"
-# M1: every check must have run (a scenario that aborts early leaves its checks out). 69 checks before this one:
+# M1: every check must have run (a scenario that aborts early leaves its checks out). 103 checks before this one:
 # 3 setup, A 9, 6 4, 6m 5, 8a 4, 8b 4, 9 4, 9m 5, 11 4, 11m 5, 10 4, cleanup 1,
 # 12 9 (mkenv 2, precondition, no-early, fill, recovery, ladder wait, log volume, teardown), 12m 8 (mkenv 2,
 # package diff, precondition, no-early, verdict, wedge, teardown).
-EXPECTED=69
+# W-34 adds 34: W5a, W5b, W5c 6 each (mkenv 2, gate, shape, privacy, teardown), W12 6 (mkenv 2, launch, gaps,
+# privacy, teardown), W12m 5 (mkenv 2, start_timeout, privacy, teardown), W8 5 (mkenv 2, end, privacy, teardown).
+EXPECTED=103
 ran=$(($(grep -c '^ok' "$T/results") + $(grep -c '^FAIL' "$T/results")))
 check "check count: all $EXPECTED checks ran [ran=$ran]" "$EXPECTED" "$ran"
 oks=$(grep -c '^ok' "$T/results"); fails=$(grep -c '^FAIL' "$T/results")
```

- [ ] **Step 2: Run the suite under the lock and see it pass.**

<!-- run: task9.green -->
```bash
LOG=${TMPDIR:-/tmp}                               # (rev 2, N4) the laptop's /tmp is shared; set TMPDIR to your scratchpad
$LOCK bash tests/ezviz/serve-ezviz.test.sh > "$LOG/w34-serve.log" 2>&1; tail -3 "$LOG/w34-serve.log"
grep -E '^(ok|FAIL) +- W' "$LOG/w34-serve.log" | cut -c1-260
```

  Expected: `serve-ezviz.test: all ok`, with the check count `103` (plus the count check itself). Every W line is `ok`. The dry run's W
  lines are in § Dry run.

- [ ] **Step 3: Commit.**

```bash
git add -A && git commit -m "test(ezviz): go2rtc runs for D5's gate, 4.5 s and 8 s steps, and privacy (W-34 S11, S12, S14)"
```

---

### Task 10: The whole branch on the laptop (S9, S10, S13, S14)

**Files:** none changed.

- [ ] **Step 1: shellcheck 0.11 with CI's flags.**

<!-- run: task10.shellcheck -->
```bash
SC=${SC:-shellcheck}; $SC --version | sed -n 2p
$SC --severity=warning -x -e SC2148,SC2034,SC2164 spike/bin/* snap/hooks/* tests/*.sh tests/hub/*.sh tests/hub/fixtures/*.sh tests/ezviz/*.sh; echo "shellcheck rc=$?"
```

  Expected: `version: 0.11.0`, then `shellcheck rc=0`. On this laptop the 0.11 binary is
  `~/.cache/frigate-w23/shellcheck011/bin/shellcheck` (set `SC`). CI runs ubuntu-26.04's 0.11. Never put that
  `bin/` on `PATH`: it is a Python venv, and its `python3` has no PyYAML. The dry run did that once, and five
  suites then failed or skipped with `no PyYAML`. If a suite needs `shellcheck` on `PATH`, link the binary alone into
  an empty directory.

- [ ] **Step 2: S9, the whole repo suite as CI runs it, under the lock.**

<!-- run: task10.suites -->
```bash
$LOCK bash -c 'for t in tests/*.test.sh tests/*/*.test.sh; do printf "%-48s " "$t"; bash "$t" > "${TMPDIR:-/tmp}/w34-$(basename "$t").log" 2>&1; echo "rc=$? $(tail -1 "${TMPDIR:-/tmp}/w34-$(basename "$t").log" | cut -c1-90)"; done'
python3 -m unittest discover -s tests -p 'test_*.py' 2>&1 | tail -3
python3 -m unittest discover -s tests/arm64-vm -p 'test_*.py' 2>&1 | tail -3
$LOCK "$PY" -m unittest discover -s tests/ezviz -p 'test_*.py' -v > "${TMPDIR:-/tmp}/w34-ezviz.log" 2>&1; grep -v '^[[:space:]]*$' "${TMPDIR:-/tmp}/w34-ezviz.log" | tail -2
```

  Expected: every `rc=0`, and the three unittest summaries end in `OK`. The ezviz one's last two non-empty lines
  are `Ran N tests in Xs` and a plain `OK`, which is CI's rule: no skip.

- [ ] **Step 3: S10, the mutant sweep.** Re-run every Task's step 5 block on the finished branch. Each line must
  print `mutant killed`: the ten spec mutations (1-10), plus D3, D5, D6c, D7, D9g, L, N3 and R8 (rev 2, C1/C2). Put
  the 18 lines in the report.

- [ ] **Step 4: S14, privacy.** It is covered by the `private` checks of W5a-c, W12, W12m and W8 (Task 9), and by
  `LogoutTiming.run_one` (Task 7): 0 hits for the fake camera's serial, port, host and code, and `st` holds only
  D1's keys and integers. Quote those lines.

- [ ] **Step 5: Hand the branch to the controller.** Report the head, the counts from steps 1-4, the W5 gate
  numbers and the D10 worst exits. Then stop: everything below is the controller's.

---

## Controller-only steps (fenced: never by the build worker)

These steps publish the work or touch the hub or a camera. The build worker does none of them; the controller
does each one in turn, and the ones marked *his go* only after Joachim's own go to the controller.

1. **Push and PR.** Push `feat/w34-start-timeouts` and open the PR against `main`. Wait for CI green: lint-test,
   then the snap build.
2. **His merge.** Joachim merges. No one else merges to `main`.
3. **The hub deploy** — *his go.* As W-33 deployed. The new generator writes `#starttimeout=60` at go2rtc's next
   start.
4. **S15, the real-camera check (spec D15)** — *his go.* Both cameras together, with at most 2 logins per camera
   caused by the check. All reads are read-only, through go-core's master, and never through an SSH connection
   of the agent's own.
   1. Login 1 of each camera is its natural start after the deploy.
   2. Watch, read-only, until `tests/hub/ezviz-ledger.sh` shows `open=P3` for cam1 **and** cam2 at the same time.
      Until then, do not restart, and add no login of your own.
   3. Restart the go2rtc unit once (his go). Both helpers end as `stop`, and each writes `st` and a `logout`.
   4. Login 2 of each camera is its natural start after the restart. Both must publish.
   5. Read each camera's records with the filter below. It prints only the keys the check needs: never a host,
      serial, IP, login or code. It keeps the records at or after the deploy time `SINCE` (epoch seconds), so a long
      wait for `open=P3` cannot push login 1 out of the window (rev 2, N5).

      ```bash
      SINCE=<the deploy time, epoch s>; M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> tests/hub/ssh-exec.sh exec 'for n in cam1 cam2; do echo "== $n"; tail -n 2000 /var/snap/frigate/common/ezviz/state/$n.ledger; done' \
        | python3 -I -c '
      import json, sys
      since = float(sys.argv[1])
      for line in sys.stdin:
          if line.startswith("== "):
              print(line.strip()); continue
          try:
              r = json.loads(line)
          except ValueError:
              continue
          keep = {k: r[k] for k in ("t", "ev", "dur", "st", "res", "sent", "a") if k in r}
          if r.get("t", 0) >= since and r.get("ev") in ("attempt", "published", "stop", "start_timeout",
                                                         "session_end", "net_fail", "logout"):
              print(json.dumps(keep, separators=(",", ":")))' "$SINCE"
      ```

   6. Report for each camera:
      - login 1's `st`, with at least 11 `c` pairs and `pk`, `idr` and `out`. Read `out` with ffmpeg's 0.5 s progress
        period: the push happened within the 0.5 s before `out`, not at it (rev 2, N3);
      - the logout's `res` and `sent`, paired by `a`, next to that session's `dur`;
      - whether login 2 published;
      - the number of logins the check caused, which must be ≤ 2.

      A `res` that is not `ok` is data and is not retried.
5. **S16 — Joachim** *(yours: his eyes)*. After the deploy, both cameras show live video in Home Assistant.

## Dry run (this plan, on W-25's `3f3eb47`; rev 1's on `9ee34ce` and `d54772f`)

**Rev 2 replay, on W-25's `3f3eb47` (11 Dec).** The patches were regenerated against `3f3eb47`. The same script
replayed this file's blocks in a fresh detached tree at `3f3eb47`, held under `flock -w 3600
/tmp/claude-1000/chim-suites.lock`, with `/snap/bin` on `PATH` and the system `python3` first. Every block applied with
rc 0. Every red, green and mutant line came out as printed in the tasks:

| Task | Red | Green | Mutants killed |
|---|---|---|---|
| 1 | `failures=6`, `failures=1` ×2, `OK` | `OK` ×4 | 4 (4, 5, D6c, D7) |
| 2 | `errors=1` | `OK` | 1 (2) |
| 3 | `FAILED (failures=1, errors=3)` | `OK` ×2 | 5 (1, 3, D3, **N3**, **R8**) |
| 4 | `errors=5`, `failures=2` | `OK` ×3 (`test_output.py` 117 s) | 1 (D5) |
| 5 | `failures=1, errors=2` | `OK` | — |
| 6 | `errors=7` | `OK` ×2 | 1 (7) |
| 7 | `failures=5, errors=3` | `OK` | 5 (6, 9, 10, D9g, 8) |
| 8 | `8` FAIL lines | `44` ok | 1 (L) |

That is 18 of 18 mutants. The tree the blocks built is byte-equal to the reference tree, and no fake camera was left
running. C1 and C2 were first proven in the reference tree:
- the C1 test, red on rev 1's code: `AssertionError: 6 not greater than or equal to 2000` (`hk` 6 ms; no hook yet);
- green with the hook;
- mutant N3 (R5): `2013 not less than 1000`, with call 2's start taken at the hook's start (`hk` 2011);
- mutant R8: `0 not greater than 0`, with `imp` at 0 after a timeline restarted at the import.

The lock-held suites were not re-run for rev 2, because its only code change is one inert test hook. Rev 1's runs below
stand. The plan review's own S9 on `3f3eb47` + rev 1 was green: 556 ezviz tests, 116 in `tests/`, 53 shell suites, and
shellcheck 0.11 rc 0 (A4).

**Rev 1's dry run (on `9ee34ce` and `d54772f`), kept as it was:**

All of it ran on the laptop on 11 Dec. The trees were throwaway detached worktrees, never committed, and removed
afterwards. The baseline is W-25's `9ee34ce` with no W-34 code: the `tests/ezviz` discover gave
`Ran 502 tests in 1036.427s`, `OK`.

**1. Replay of this plan's own blocks, at `9ee34ce`.** A script extracted every `<!-- block -->` and `<!-- run -->`
from this file. For each task it applied the test block, ran the red block, applied the code block, then ran the green
and mutant blocks. Its Task 7 and Task 9 green steps ran without `$LOCK`, and pass 2 ran them under the lock. Every
patch applied with rc 0. The red results:

| Task | Red (before the code) | Green | Mutants |
|---|---|---|---|
| 1 | `FAILED (failures=6)`, `FAILED (failures=1)` ×2, `OK` | `OK` ×4 | 4 killed (4, 5, D6c, D7) |
| 2 | `ImportError` … `FAILED (errors=1)` | `OK`, 287 bytes | 1 killed (2) |
| 3 | `FAILED (failures=1, errors=2)` | `OK` ×2 | 3 killed (1, 3, D3) |
| 4 | `FAILED (errors=5)`, `FAILED (failures=2)` | `OK` ×3 | 1 killed (D5) |
| 5 | `FAILED (failures=1, errors=2)` | `OK` (21) | — |
| 6 | `FAILED (errors=7)` | `OK` ×2 | 1 killed (7) |
| 7 | `FAILED (failures=5, errors=3)` | `OK` | 5 killed (6, 9, 10, D9g, 8) |
| 8 | `8` FAIL lines | `44` ok, `all ok` | 1 killed (L); D4 0.148-0.210 s |
| 9 | (scenarios: pass 2) | | |

The tree the blocks built is byte-equal (`diff -r`) to the reference tree. No fake camera was left running.

**2. W-25's later head `d54772f` with all the blocks applied.** All 17 applied unchanged. These ran under the lock,
each suite on its own `flock`:

```
tests/ezviz/serve-ezviz.test.sh            rc=0  serve-ezviz.test: all ok   (check count: all 103 checks ran)
tests/ezviz/serve-ezviz-audio.test.sh      rc=0  serve-ezviz-audio.test: all ok
tests/ezviz/k2-check.test.sh               rc=0  ok - k2-check.test
tests/ezviz/restart-gate.test.sh           rc=0  ok - restart-gate.test: S3(d) synthetic, preset-rtsp-generic
LogoutTiming  evidence - D10 p2-: 20 runs, worst exit 1.57 s after SIGTERM, rc 0, logout tmo/skip
              evidence - D10 p3-: 20 runs, worst exit 1.57 s after SIGTERM, rc 0, logout tmo/skip   OK
test_helper_s1.py OK · test_helper_s14.py OK · test_helper_w27.py OK · test_probe.py OK
tests/ezviz discover: Ran 554 tests in 1285.203s, OK (no skip)
tests/ discover: Ran 116 tests, OK
shellcheck 0.11.0 --severity=warning -x -e SC2148,SC2034,SC2164 (CI's set): rc=0
```

The W lines from that serve-ezviz run:

```
W5a (S11, D5 gate): ... out - line = 0.499 s     W5a (D14, D8): end: stop 7.9 11 604 645 1866 -; logout: ok 1 1
W5b (S11, D5 gate): ... out - line = 0.499 s     W5b (D14, D8): end: stop 7.8 11 595 637 1858 -; logout: ok 1 1
W5c (S11, D5 gate): ... out - line = 0.500 s     W5c (D14, D8): end: stop 7.9 11 651 692 1915 -; logout: ok 1 1
W12 (S12): launch=41.221 s; published +46.1 s after the attempt; timeout lines=0
W12 (D14): gaps in 4.3-6.0 s, gaps under 0.5 s, largest: 8 1 4.50
W12m (S12): end: start_timeout 29.9 8 - - - -; logout: ok 1 1; go2rtc exec timeout lines=2
W8 (D14, D6): end: start_timeout 60.0 9 - - - -; logout: ok 1 1
S14 in W5a-c, W12, W12m, W8: hits=0, st keys and types ok
```

**3. The whole shell set at `9ee34ce`, from an earlier pass of these blocks.** This was before the Task 7 `finally` and
the Task 9 fixes below. Every `tests/*.test.sh` and `tests/*/*.test.sh` returned rc 0, except five suites hit by a
harness error of mine (§ Task 10 step 1, the PATH trap). Those five passed in a rerun: go2rtc-auth, make-config, serve,
the `tests/` discover with 116 tests, and serve-ezviz-audio. Also: `tests/arm64-vm` discover `OK`, and the `tests/ezviz`
discover `Ran 548 tests ... OK`.

**What the dry run changed in this plan:**
- **The logout when go2rtc itself is gone** (Task 7 step 3). In the first scenario run, all three W5 stops had no
  logout. The end line's stderr write raised `BrokenPipeError`, because go2rtc no longer read the pipe. It was fixed
  with a `finally`, then pinned by `test_stop_logs_out_when_go2rtc_is_gone` (red, then green) and by mutant D9g.
  S15's go2rtc restart depends on it.
- **serve-ezviz scenario 2** read `c0` before the kill, so the old session's logout counted as a contact by the
  restart (`pre=233`). It now reads `c0` after the old group is gone.
- **W12's gap check** had assumed every step is slowed. One step answers with a body and is not slowed, so the real
  shape is 8 gaps of 4.5 s and 1 short one, measured first at 0.5 s per step.
- **S14's markers.** go2rtc's own RTSP URL is on loopback too, and go2rtc logs it with an exec timeout, which gave 2
  hits in W12m and in W8. The camera's `host:port`, serial and code are the markers now.
- **The readers.** `test_helper_s1/s14/w27` read `[-1]` and need small filters (Task 7 step 1). The s1 stand-in session
  needs `timeline=None` (Task 3).
- **The lost SIGTERM during ffmpeg's spawn** is pre-existing (above). It goes to the controller as a follow-up.

