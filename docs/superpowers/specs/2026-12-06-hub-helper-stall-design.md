# W-27 Spec: the camera helper recovers a stalled stream, plus three hub-tool fixes

**Classification: bounded.** Four separate defects, each with a laptop test. No new component, no change to go2rtc,
Frigate or the snap's layout. One helper change (F5) and three test-tool fixes (F6, F7, F12).

**Revision 2** (2026-12-06): the independent review's SF1-SF5 and N1-N7 folded in, each marked "(rev 2, SFn/Nn)";
none rejected.
**Revision 3** (2026-12-06): the re-check's R1 folded in (D3's accepted consequence and D4: only the first, P3, end
has no latch effect; later P2 ends latch after three), marked "(rev 3, R1)".

**Status:** draft for spec review, 2026-12-06. Builds on the W-23 design
(`docs/superpowers/specs/2026-11-16-hub-real-cameras-design.md`, called "W-23 spec" below): its login budget (D4),
locks (D18), ledger and the end-record table T-END (§4.3) stay as they are, except where a decision here says otherwise.

## 1. Why

In the W-23 24-hour soak (2026-11-23) cam1 delivered nothing from 13:11Z to at least 20:08Z, about 7 hours, and
nothing anywhere said so. Its recordings covered 69.89 % of the day (cam2: 99.45 %). The maintainer picked this first
(2026-12-06): fix the stall and three tool bugs as one wish, laptop-only, so they are ready when the hub is
back. The hub proof of the stall fix rides on W-23 S8 (the 24-hour soak) later; no hub step is in this spec.

**Success:** a stalled camera stream recovers by itself within minutes, with at most one extra login per stall and
never more than the W-23 budget allows, and the ledger says what happened. The three tools give right answers on the
inputs that broke them.

**Anti-goals:** a recovery that turns into a login storm (the cameras lock out after repeated failed logins); a
recovery that floods the journal; a second budget or a second parser of the ledger.

## 2. What happened to cam1 (F5), from the evidence and the source

Evidence (`~/.cache/frigate-m7c-evidence/hub/w23-cam1-wedge-20261123/summary.txt`, read-only, addresses masked):
- cam1's helper published at 04:57:34Z and wrote nothing after that;
- go2rtc logged one line after 05:00Z, at 13:11:03Z: producer cam1 `read tcp 127.0.0.1:8554->127.0.0.1:58610: i/o timeout`;
- at 20:07Z the helper (running since 04:57Z) slept in `anon_pipe_write`, its ffmpeg child in `futex_do_wait`;
- the push socket ffmpeg → go2rtc :8554 had 1.7 MB in ffmpeg's Send-Q and 2.0 MB in go2rtc's Recv-Q: go2rtc had
  stopped reading it; go2rtc's `bytes_recv` for cam1 did not move;
- Frigate logged "Unable to read frames / Connection timed out / Restarting ffmpeg" about 2670 times an hour.

The source explains every line of that. References are go2rtc **v1.9.14, commit b5948cf** (the binary pinned in
`snap/snapcraft.yaml:437-443` reports `go2rtc version 1.9.14 (b5948cf)`, `docs/w23-findings.md:19`):

1. **How the push arrives.** The exec source with `{output}` runs the helper and waits for its RTSP publish
   (`internal/exec/exec.go` L170-213). The RTSP server hands the publishing connection to that waiter and returns at
   once (`internal/exec/exec.go` L40-56; `internal/rtsp/rtsp.go` L271-275): from then on nobody but the stream's
   producer worker reads the socket, and the server never closes it. `prod.OnClose = cmd.Close` (L211) ties the
   helper's life to the connection's `Close()`.
2. **Why go2rtc stopped reading.** The worker calls `conn.Start()` → `Handle()`, which reads the socket with a read
   deadline of **15 s** for a passive producer (`pkg/rtsp/conn.go` L121-127, L141-148). If ffmpeg sends nothing for
   15 s, `Handle()` returns the `i/o timeout`, `Start()` returns it (`pkg/rtsp/producer.go` L53-91), and the worker
   logs it once at warn level (`internal/streams/producer.go` L160-171). That is the 13:11:03Z line. Nothing reads
   the socket after that, so its buffers fill: the 2 MB Recv-Q.
3. **Why go2rtc kept the old producer.** `reconnect()` first builds a NEW producer with `GetProducer(p.url)`, and
   stops the old connection only after the new one succeeded: "stop previous connection after moving tracks (fix
   ghost exec/ffmpeg)" (`internal/streams/producer.go` L187, L237-238). The old connection's `Close()`, and with it
   the old helper's SIGTERM (`#killsignal=15`, `exec.go` L95-105, `pkg/shell/command.go` L56-59), comes only then.
4. **Why the new producer never came.** `GetProducer` starts a second helper for cam1. The first helper still holds
   the session lock, so the second one exits 75 `busy` at once, before touching the ledger (W-23 spec §4.1, D18;
   `spike/ezviz/ezviz_source/gate.py` L68-72). go2rtc sees the command exit before the publish (`exec.go` L204-206)
   and retries after 1 s ×5, 5 s ×5, 10 s ×10, then every 60 s, forever (`internal/streams/producer.go` L187-203).
   Both of those log at **debug** only (L185, L189; the helper's stderr also only at debug, `exec.go` L237-247), so
   the journal stayed quiet and the ledger stayed silent: busy refusals write nothing (T-END E1).
5. **Why the first helper never ended.** After the camera kept sending, ffmpeg wrote into the unread socket until it
   was full and then blocked; the helper's write into ffmpeg's stdin pipe blocked behind it
   (`spike/ezviz/ezviz_source/output.py` L63-83: a plain blocking `write`, no deadline). Blocked there, the helper
   never reaches its keepalive check or its 10 s socket timeout (`main.py` L66-77), never writes an end record, and
   never releases the session lock.

**The result is a deadlock between two correct-looking rules:** go2rtc keeps the old producer until a new one works,
and the helper's session lock (rightly) refuses a second session while the old one is alive. Neither side has a
timer that breaks it. Nothing in go2rtc's configuration changes step 3: `starttimeout`, `killsignal`, `killtimeout`
act only on start and on `Close()`, and the passive producer's `?timeout=` (`internal/rtsp/rtsp.go` L243-246) only
moves the 15 s of step 2. Upstream has not changed this: go2rtc master (commit 0762f76, 2026-12-06, after v1.10.0)
has the same order and now marks it `// TODO: fix reconnect logic`.

**Not known:** why ffmpeg sent nothing for 15 s at 13:11:03Z. Candidates: the camera sent packets that held no video
(the helper's 10 s socket timeout only fires on total silence), a slow ffmpeg, or go2rtc itself pausing. The fix
below does not depend on which (D3).

## 3. Approaches considered for F5

| | A. Helper watchdogs (chosen) | B. ffmpeg write timeout | C. go2rtc change |
|---|---|---|---|
| What | The helper ends its own session when its output stops moving (a write deadline) or its input stops carrying video (an access-unit deadline), through the normal end path | `-timeout <µs>` on ffmpeg's RTSP output, so a blocked socket write fails, ffmpeg exits, and the helper ends as `output_end` | Patch go2rtc to stop the old producer before re-dialling, or wait for upstream |
| Covers | Every output wedge (socket unread, ffmpeg itself stuck) and video starvation | Only an unread socket; not a stuck ffmpeg, not starvation | Only step 3; a helper that holds a dead session is still possible |
| Cost | ~40 lines in the helper, two constants, one ledger field | One argv change, but its effect on ffmpeg 8.1.1's RTSP muxer over TCP is unverified | A Go build part or a fork; the pinned, checksummed upstream binary goes |
| Budget | Ends through T-END, so the gate decides the next login | Same, via `output_end` | Same |

B is a reasonable second layer but adds nothing A does not cover, and its behaviour is a claim about ffmpeg
internals we would have to prove; it is left out (D2). C is out of our hands and out of scope (D1).

**D. Exec pipe mode (rejected; rev 2, N5).** The helper could write MPEG-TS to its stdout and let go2rtc read the
pipe (`exec:` without `{output}`, `internal/exec/exec.go` L131-168), dropping ffmpeg. It is a change of the W-23
design, it keeps go2rtc's reconnect order (`internal/streams/producer.go` L187, L237-238), and the helper would still
need the same write deadline on its stdout. It fixes nothing A does not, at a much larger cost.

## 4. Decisions

**D1. No go2rtc change; the fix lives in the helper.** *Reason:* no go2rtc setting breaks the deadlock (§2, step 3),
upstream still has the same reconnect order, and we ship the pinned upstream binary by checksum
(`snap/snapcraft.yaml:437-443`). Independently of go2rtc, a helper that is not delivering must not keep the camera's
only session and its lock: that is ours to guarantee.

**D2. Output watchdog: a write deadline in `Output.write_au`.** The helper's end of ffmpeg's stdin pipe is set
non-blocking; each write that would block waits in `poll()` for POLLOUT. When no byte has gone into the pipe for
`OUTPUT_STALL_S = 20` s, `write_au` raises `OutputStalled` (a subclass of `FfmpegExited`). The deadline restarts on
every partial write (a slow consumer is not a stall). No new thread. *Reasons:* the main thread is exactly where the
wedge happened, so a deadline there is the narrowest fix; `poll()` keeps SIGTERM handling as it is (the handler's
`Terminating` still interrupts the wait, W-23 D17); 20 s is above go2rtc's own 15 s tolerance for a silent push
(a pause go2rtc survives must not end our session) and far below the hours lost. O_NONBLOCK is set on the helper's
pipe end only, a separate open file description from ffmpeg's stdin, so ffmpeg is unaffected. ffmpeg's own
`-timeout` (approach B) is not added. *Implementation note (rev 2, N2):* `stdin` is a raw `FileIO` (`bufsize=0`);
with O_NONBLOCK its `write` returns `None` when it would block, which today's `if not n: raise FfmpegExited(...)`
(`output.py` L78-80) would class as an ffmpeg exit at once. The write uses `os.write` on the fd (it raises
`BlockingIOError`) or handles `None` explicitly; test 2 catches the trap.

**D3. Input watchdog: an access-unit deadline in P3.** In the session loop (`main.py`), once published (P3), if no
access unit has been handed to `write_au` for `NO_VIDEO_S = 20` s while packets still arrive, the session ends as
`session_end`. *Reasons:* the 10 s socket timeout only catches total silence; a camera that keeps the socket busy
with non-video packets would otherwise hold the session and the lock without delivering, which ends the same way as
cam1 (go2rtc gives up after 15 s, the helper never leaves). P2 needs no such check: go2rtc's `starttimeout` (30 s)
already SIGTERMs a helper that never publishes (T-END E7). 20 s matches D2 and stays above the 10 s socket timeout,
so total silence is still classed by the existing path first.
*Accepted consequence (rev 2, SF5):* a camera that legitimately keeps the socket busy without video (for example a
privacy or lens-cover mode, if the firmware has one) today holds one session forever, with 0 logins and a dead stream.
With D3 it ends instead: the **first** end is a P3 `session_end` `no_video`, which has no latch effect. *(rev 3, R1)*
If the camera still sends no video at the next logins, the helper never writes a first IDR and never publishes, so
go2rtc's `starttimeout` SIGTERMs it and those sessions end in P2 (`start_timeout`, T-END E7, latch row +1, ladder
300 s then 900 s). Three in a row latch the camera, about 20-25 minutes after the first end, as W-23 already does for
a camera that logs in without delivering video (K3); the latch is visible in the ledger and needs `unlatch`
(checked: `policy.decide` on [a P3 `session_end`+`why`, then 3 × `attempt`, `login_ok`, `start_timeout`] gives
`latched`). That is inside the W-23 budget
and is the intended behaviour: a stream that delivers nothing must be visible in the ledger rather than silent.

**D4. Recovery is the normal end of a session: one end record, then exit.** On either watchdog the helper writes its
end record, closes the camera session and ffmpeg, and exits 75, exactly as for any other `output_end` or
`session_end` (`main.py` L78-82, L108-134). It never logs in again itself. *Reason:* the next login then goes
through the gate like every other one, so the stall recovery inherits the whole W-23 budget unchanged: the 60 s
spacing, at most 3 attempts in any 3600 s, and the ladder 60 s → 300 s → 900 s. A P3 end does not add to the latch
row (T-END E14/E15), so a stall end in P3 can never latch a camera (a camera that keeps failing to deliver after
the re-login can, through its P2 ends: D3's accepted consequence, rev 3, R1); a stall in P2 adds one, like any other P2 end (E9), which
is the conservative side W-23 chose (K3). A camera that stalls in every session is held to at most 3 logins an hour.
Once the helper is gone, go2rtc's next re-dial (at most 60 s later, §2 step 4) gets a helper that is admitted when
the ladder allows, publishes, and only then does go2rtc stop the old connection.

**D5. The ledger records a stall as the existing class plus a `why` field, not as a new end class.** An output stall
is `{"ev": "output_end", "why": "stall", ...}` (T-END E9/E15); video starvation is
`{"ev": "session_end", "why": "no_video", ...}` (E8/E14). `why` is optional; every other record is unchanged.
*Reasons:* (a) the T-END treatment is exactly that of the existing class, so `policy.decide` needs no change;
(b) **rollback safety:** a new class name would break a reverted snap. The current `policy._split` ignores an
unknown `ev`, so a session ended by it stays open; once a later `attempt` follows, the decision's ladder loop reads
`s["end"]["t"]` and `s["end"]["ev"]` of that open middle session (`policy.py` L93-101, L53) and raises `TypeError` (checked: `policy.decide` on such a ledger raises `TypeError: 'NoneType' object is not subscriptable`; with a `why` field instead it returns `ok`),
which the gate turns into a refusal (`main.py` L166-171): the camera would be refused on every start until the
record ages out (7 days). Extra keys are already accepted by every reader (`ledger.py` L25-28). (c) The soak still
sees stalls apart from ffmpeg crashes, through `why`.

**D6. Constants live with the others.** `OUTPUT_STALL_S = 20` and `NO_VIDEO_S = 20` go into
`ezviz_source/constants.py`, not into the environment. *Reason:* the W-23 rule that shipped code has no test switches
(C15); the tests run the real 20 s deadlines (each such test costs about 25 s). Tests 1-3 add about 2 minutes to
the ezviz CI step, whose limit is `timeout-minutes: 30` (`.github/workflows/lint-test.yml` L112); the plan measures
the step's current run time and keeps the headroom (rev 2, N6).

**D7. Logging stays as quiet as it is.** The helper's end line gains the reason: `ezviz-source <name>: output_end
stall` / `session_end no_video` (fixed form, W-23 spec §4.5). go2rtc logs the helper's stderr at debug only, so at
the default level a stall costs the journal go2rtc's one existing warn line, nothing new. *Reason:* the hub stall diagnosis named a
journal flood. The fix also cuts the largest flood we have: Frigate's ~2670 restart lines
an hour for a dead camera now last minutes instead of hours.

**D8. `tests/hub/ezviz-ledger.sh` counts stalls.** Its `ends=` field counts a record with a `why` as `<ev>+<why>`
(for example `output_end+stall:1`) next to the plain classes, still through the helper's own parser. *Reason:* W-23
S8 is where the hub proof of F5 lands; the soak's numbers must show how many stalls there were and that each
recovered.

**D9. F6: `coverage.sh` hands the recordings list to Python on stdin.** `printf '%s' "$out" | python3 -I -c "$PY"`
with the script reading `sys.stdin`, instead of `OUT=$out` in the environment. *Reason:* Linux caps one argument or
environment string at 128 KiB (`MAX_ARG_STRLEN`); a 24-hour window of 10-second segments for two cameras is several
times that. stdin has no such cap and keeps the script a single command. A temp file would work too but adds a
cleanup path.

**D10. F7: `power-check.sh` counts boots by boot ID, not by "Linux version" lines.** The hub has no RTC, so a boot's
early kernel lines carry the stale clock it started with; the 2026-11-23 21:17:48Z reboot (a kernel refresh) dated its early lines
2026-11-19 12:02:30Z, before the window, so its "Linux version" line was not counted. New rule, all on the hub in one command, journalctl and sh only (the hub has
no python3):
- the boot running at the window start is the `_BOOT_ID` of the newest kernel entry at or before `--since` (the
  entry the reach-back proof already reads; read with `-o export`);
- the boots in the window are the boots listed by `journalctl --list-boots` whose **last** entry
  (`journalctl -b <id> -r -n 1 -o short-unix`) is at or after `--since`; a boot that synced its clock has a correct
  last entry even when its first lines are stale. (`--list-boots` prints each boot's last entry too; the per-boot
  query is used anyway because its `short-unix` epoch does not depend on the list's column format across systemd
  versions; rev 2, N4);
- `boots` = that count, minus one when the start boot is among them;
- undervoltage lines: the start boot's kernel lines since `--since`, plus **all** kernel lines of every other boot in
  the window (so a stale-dated undervoltage line in a new boot is counted too).
*Reasons:* boot IDs and last entries do not depend on the early clock. A misidentified start boot (a new boot's
stale line happens to be the newest entry before `--since`) still yields the right count, and at worst counts some
of the old boot's lines before the window, which can only turn PASS into FAIL. **Known limit:** a boot that never
synced its clock before it died has only stale stamps and can fall outside the window; the tool says so in its
header. The output line and the exit codes stay as they are.

**D11. F12: the snap's ffmpeg for the tests is extracted once per test process, outside module cleanup.** `real_ffmpeg()`
moves from `test_probe.py` to `fixtures.py`; it unsquashes into a directory that is removed by `atexit`, not by
`unittest.addModuleCleanup`, and it re-checks that the cached path is still executable before returning it
(re-extracting if not). `test_probe.py` and `test_mpegts.py` import it from `fixtures`. *Reason:* `addModuleCleanup`
registers on whichever test module runs first; `test_mpegts` runs before `test_probe` in discovery order, removes the
directory when it finishes, and `test_probe` then uses a deleted path (16 errors on the laptop whenever the local amd64
snap file exists). CI never unsquashes: with no snap file, `real_ffmpeg()` falls back to the PATH ffmpeg
(`test_probe.py` L63-64), so no temp dir is made and the bug is hidden there (rev 2, N1).

**D12. Every new assertion is mutation-tested, and the mutant that kills it is named in the plan.** *Reason:* the
maintainer's standing rule; a passing test is not evidence until it fails against the broken code.

## 5. Tests (all on the laptop; CI runs the ones that need no snap file)

**F5, unit level (`tests/ezviz`, CI):**
1. *Output stall.* A helper against the fake camera, with a fake ffmpeg that stops reading its stdin after it has
   seen the first IDR plus a few seconds, and stays alive (a new `fakeffmpeg.py` knob). The fake ffmpeg shrinks its
   stdin pipe to one page with `F_SETPIPE_SZ` first, so the pipe is full within a frame of the last read and the
   stall clock starts there (rev 2, N3). Expect: the ledger ends
   `{"ev": "output_end", "why": "stall"}` 20-25 s after the last read; exit 75; the fake ffmpeg reaped; the session
   lock free (a second helper is admitted or refused only by the budget, never `busy`). **Mutant:** the poll deadline
   removed (a plain blocking write again): the helper is still alive at the test's 40 s limit and the test fails.
2. *A slow consumer is not a stall.* The fake ffmpeg reads one 4 KiB chunk every 2 s for 45 s. The fake camera
   serves a clip whose IDR access units are at least 128 KiB each, and the test asserts that size before it starts
   (rev 2, SF3), so one IDR needs well over 20 s at 2 KiB/s even after the pipe has absorbed its share. Expect: no end
   record. **Mutant:** the deadline counted per access unit instead of per byte of progress: the first IDR exceeds
   20 s and the test fails.
3. *Video starvation.* A new fake-camera knob sends, after N s, only non-video packets (the real-shape audio-like
   PT-104 frames) at 25 per second. Expect: `{"ev": "session_end", "why": "no_video"}` about 20 s later; exit 75.
   **Mutant:** the access-unit check removed: the helper is still alive at the limit.
4. *Budget.* `policy.decide` on ledgers holding `why` records: a P3 `output_end+stall` is one rung and leaves the
   latch row alone; a P2 one adds one; three stall sessions in an hour leave the cap where it was.
   **Mutant:** `why` read as a separate class in `_effect`: the test fails.
5. *Rollback safety (D5).* A frozen copy of the pre-change `policy.py` and its `constants.py`, taken from commit
   d495a0c (the base of this branch: origin/main with W-23 merged, the helper code the hub candidates are built
   from; the plan swaps in the last released snap's commit if that differs) and vendored as a test fixture with its source commit and sha256 in a header
   line (rev 2, SF2a: CI checks out at depth 1, a skip is red there, and after the merge `origin/main` is the new
   code). The ledger it decides on comes from the **real end path**: the ledger test 1 produced (the helper's own
   `end()` record), followed by a later finished session, so the stall is a middle session. Expect: the frozen policy
   returns a decision without raising. **Mutant:** the helper writes the stall as a new class `output_stall`: the
   ledger test 1 produced now holds it, the frozen policy raises `TypeError`, and the test fails (rev 2, SF2b).
6. *Logging.* The canary test of W-23 spec §4.5 runs the two new ends too: only fixed-form lines, no markers.

**F5, end to end with the snap's own go2rtc 1.9.14 and ffmpeg (`tests/ezviz/serve-ezviz.test.sh`, laptop):**
7. *The wedge, reproduced and recovered.* cam1 published through the real go2rtc. The test stops the helper's ffmpeg
   with SIGSTOP for 16 s (longer than go2rtc's 15 s passive read deadline), then SIGCONT. Preconditions asserted:
   go2rtc logs the producer `i/o timeout` for cam1. Then expect: `output_end` `why: stall` in the ledger; then
   `attempt`, `login_ok`, `published` once the ladder allows (60 s after the end); cam1's `bytes_recv` grows again;
   exactly one more login at the fake camera; no `output_end` while ffmpeg is stopped (no premature stall; rev 2,
   N7); no ledger record between the stall and the new attempt; at most one new line in go2rtc's log at its default
   level. The clip's bit rate must fill the loopback socket buffers within
   about a minute; the plan measures it and picks a noisier clip if `testsrc2` is too compressible.
   **Mutant 7m** (the private `$SNAP` copy with D2's deadline removed, as checks 6m/9m/11m do): the wedge of §2
   appears on the laptop — the helper in `anon_pipe_write` (from `/proc/<pid>/wchan`), go2rtc's cam1 `bytes_recv`
   frozen, and no ledger record for 180 s — and check 7's verdict is FAIL. This is also the laptop proof of §2.

**F5 tool:** 8. `tests/hub/ezviz-ledger.test.sh`: a ledger with stall records prints `output_end+stall:1`.
**Mutant:** the `why` dropped from the count.

**F6:** 9. `tests/hub/coverage.test.sh`: a 24-hour answer of 10-second segments for both cameras (well over 128 KiB)
gives `coverage cam1: 100.00 %`, exit 0. **Mutant:** the old `OUT=$out` hand-over: "Argument list too long", the test
fails.

**F7:** 10. `tests/hub/power-check.test.sh` with a fake journalctl that models **one journal** (rev 2, SF4): a single
entry list per test case (realtime stamp, boot ID, transport, message), from which it answers every form the tool
sends, old and new (`--since`/`--until` filtered on the stamp, `--list-boots`, `-b <id> -r -n 1`, `-o export`).
Origin/main then fails case (a) for the real reason: its `--since` filter drops the stale-dated "Linux version" line
and it prints `boots 0`, PASS. Cases: (a) a new boot whose "Linux version" line is dated before `--since` and whose last entry
is after it counts as 1 boot (exit 1, or 0 with `--allow-boots 1`); (b) a stale-dated undervoltage line in that boot
is counted; (c) the existing cases keep their results. **Mutant:** count "Linux version" lines again: (a) fails.

**F12:** 11. A test runs, in a child Python, `fixtures.real_ffmpeg()` against a stub `unsquashfs` that counts its
calls and a stand-in snap file, then `unittest.case.doModuleCleanups()` (another module finishing), then
`real_ffmpeg()` again. Expect: an executable path, the **same** path both times, and **exactly one** extraction
(rev 2, SF1: without the count, D11's re-check would re-extract and hide the mutant). **Mutants:** `addModuleCleanup`
back (the second call re-extracts: 2 calls, the test fails); the re-check removed together with it (a deleted path
is returned: the test fails). On origin/main the test fails with `ImportError` (`real_ffmpeg` is not in `fixtures`);
the plan records that as its expected first failure. And `tests/ezviz` as a whole, on the laptop
with the local amd64 snap file present: 0 errors (today 16).

## 6. Acceptance steps

- **S1 Agent:** output watchdog (§5 tests 1-2) passes; its two mutants fail it.
- **S2 Agent:** input watchdog (§5 test 3) passes; its mutant fails it.
- **S3 Agent:** budget and rollback safety (§5 tests 4-6) pass; their mutants fail them.
- **S4 Agent:** the laptop end-to-end stall with the snap's go2rtc 1.9.14 (§5 test 7) recovers with one extra login
  and at most one new go2rtc log line; mutant 7m reproduces the hub wedge and fails the check.
- **S5 Agent:** `ezviz-ledger.sh` counts stall ends (§5 test 8); its mutant fails it.
- **S6 Agent:** `coverage.sh` on a 24-hour list (§5 test 9); its mutant fails it.
- **S7 Agent:** `power-check.sh` counts a stale-dated boot and its undervoltage lines (§5 test 10); its mutant fails it.
- **S8 Agent:** `real_ffmpeg` survives another module's cleanup with exactly one extraction (§5 test 11); `tests/ezviz` with the snap file
  present has 0 errors.
- **S9 Agent:** the branch's CI run is green, and the whole laptop suite (`tests/ezviz`, `tests/hub/*.test.sh`,
  `serve-ezviz.test.sh`) passes on the branch head.

No step needs the maintainer's eyes or hands. The hub proof of F5 is W-23 S8 (a 24-hour soak with 0 silent stalls; any
stall shows as `output_end+stall` or `session_end+no_video` followed by a `published`).

## 7. Out of scope

- go2rtc's reconnect order (D1); a report upstream may be worth filing, but not by this wish.
- Why ffmpeg was silent for 15 s at 13:11:03Z (§2, "Not known"); the hub soak may show it through `why`.
- The W-23 known risk of a wall clock behind at boot for the login budget (`docs/w23-findings.md` "A clock behind at
  boot"); D10 fixes only the power check's boot count.
- `policy.decide`'s crash on an open middle session (D5 b) as such: it is only reachable through an unknown class or
  a hand-edited ledger, both of which this spec avoids; hardening it is a separate change.
- Any hub step.

## 8. What I could not verify

- That the 13:11:03Z silence came from the camera side rather than ffmpeg or go2rtc (§2).
- The hub's journalctl output forms for D10 (`--list-boots`, `-o export`); the hub runs an Ubuntu raspi 6.8 kernel
  (the fixture's "Linux version" line), so systemd 255 is likely but was not read. The plan's fake journalctl follows
  systemd's documented forms, and the first S8 run on the hub shows whether the real answer parses (the tool exits 4,
  INCONCLUSIVE, never 0, when it does not).
- ffmpeg 8.1.1's `-timeout` on an RTSP output (approach B), which this spec does not use.
