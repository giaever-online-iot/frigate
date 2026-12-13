# W-37 spec review: rev 1 (out_idle, end cause, system-observe)

Reviewer: slot 2 (independent of the spec's author), 2026-12-13.
Spec: `docs/superpowers/specs/2026-12-13-w37-camera-drops-design.md` rev 1, 27f56df on `spec/w37-cam1-drops`.
Findings: `docs/w37-findings.md` 6d1c84f. Base: main a4c83ef. W-25 rev 13: `feat/w25-rev13` adaf3b8.
The card: Q1 «Keep RTSP off and fix our connection»; Q3 «I haven't seen any disconnects or broken streams».

This file names cam1 (terrace) and cam2 (porch) only: no address, serial, login or stream path.

@@VERDICT@@

## 1. How it was checked

- Code read at a4c83ef: `main.py` (run, end, _why, main), `output.py` (Output, _write, published_due, child_argv),
  `camera.py` (packets, _chain, classify), `gate.py` (admit, busy), `policy.py` (decide, ladder), `constants.py`;
  the helper tests that pin `why` (`test_helper_s1.py`, `test_helper_w25.py`, `test_helper_w27.py`,
  `test_policy.py`); `tests/hub/ezviz-ledger.sh` and its test; `tests/hub/probe.sh` V5;
  `tests/m9-packaging.test.sh` S2.
- W-25 rev 13: `git diff a4c83ef feat/w25-rev13` on the helper, the fake camera and the ledger tool; rev 13's
  `audio.py` (on_audio, _place) for what reaches ffmpeg during a picture gap.
- snapd 2.78's system-observe policy: the generated AppArmor and seccomp profiles of a snap on this laptop that
  plugs it (`/var/lib/snapd/apparmor/profiles/snap.canonical-livepatch.canonical-livepatchd`, its
  `.src` seccomp file).
- Frigate 0.18.2's `frigate/util/services.py` `get_cpu_stats()`, from the m7c evidence's unpacked snap.
- The hub's ledgers as the controller pulled them for W-33 S6 (controller scratchpad `s6/ledgers.out`), read for
  counts only. Nothing from them is copied here beyond counts and durations.
- The laptop proof (§2), re-run by me in a detached throwaway tree, `.worktrees/w37-rvproto` at a4c83ef, removed
  afterwards. Under `flock -w 3600 /tmp/claude-1000/chim-suites.lock`, one run at a time, `/snap/bin` on PATH,
  TMPDIR in my scratchpad.

@@PROOF@@

## 3. Findings

Required changes are C1-C6. Nits are n1-n6. Each finding says what I checked.

### C1. D1 retires `no_video` with audio off, and existing tests break. The spec does not say so (D1, D2, §8)

- With audio off, nothing reaches ffmpeg except video. So any stretch with no video is also a stretch with no byte
  written, and `out_idle` (15 s) always fires before `no_video` (20 s). With audio off, `no_video` becomes
  unreachable. It stays reachable only with audio on, where audio keeps `last_write` fresh.
- Three existing tests drive exactly that case (`--no-video-after-s 8`, audio off) and assert `no_video` with a gap of
  at least 19 s:
  - `tests/ezviz/test_helper_w27.py:98-108` (`test_no_video_in_p3_ends_session_end_no_video`, W-27 §5 test 3);
  - the S1 matrix in `tests/ezviz/test_helper_s1.py:103-107` (`runs[("session_end", "no_video")]`);
  - `tests/ezviz/test_policy.py:270` only uses the string, so it is unaffected.
- @@C1PROOF@@
- **Change:** say in D1/D2 that, with audio off, `out_idle` replaces `no_video`. List the tests that move in §8:
  - W-27 test 3 becomes an `out_idle` test at 15-17 s;
  - the S1 matrix gets an `out_idle` row;
  - a `no_video` row stays, but with audio on (as `test_helper_w25.py:62` already does).
  S8 should also expect `session_end+no_video` to vanish from cam1's and cam2's counts while audio is off.

### C2. D4's "no added login cost" is too strong: the ceiling counts attempts, and an earlier attempt can land while the camera is still gone

- The W-33 ceiling and the 60 s spacing count `attempt` records, not logins (`policy.py:113-116`). An attempt that
  ends `net_fail` uses a slot of the 3 per hour just as a login does.
- D1 moves the next attempt from about 160-250 s after the gap to about 75 s after it (§3, and my run in §2). It is
  then more likely to land while the camera is still off the Wi-Fi.
- The hub's own ledger shows how long cam1 stays gone once it drops (`s6/ledgers.out`, 12-09 02:34Z to 12-13
  15:47Z, counts only):
  - cam1 has 15 `net_fail` ends. In 10 of them, the attempt came 61-68 s after a plain `session_end`, and in 1 more
    65 s after an `unknown_end`. So the camera was still off the network one rung later.
  - In 3 more, the attempt came 301-311 s after an earlier `net_fail`: still gone after the 300 s rung.
  - A `net_fail` after a published session also climbs the ladder: the next rung is 300 s, then 900 s
    (`LADDER_S = (60, 300, 900)`). Today's lingering helper writes nothing during the linger (`busy` exits write no
    record, `gate.py:66-69`), so it spends no attempt.
  - On the other side, after each of cam1's 37 `output_end stall` ends, the next attempt (61-119 s later) logged in
    37 of 37 times. So the late attempt that today's linger produces found the camera back every time.
- So the earlier end can cost an attempt (and a 300 s rung) that today's linger would not. This happens when a
  15-20 s video gap is the start of a longer drop. How often that happens is unknown: the hub never had `out_idle`.
- It does not change the direction of the design. The 20 `output_end stall` ends are a known cost. This case is a
  possible one, and the ladder bounds it.
- **Change:** restate D4 as a trade. Name the case (a gap that turns into a drop), and its cost: one attempt and a
  300 s rung instead of 60 s. Add to S8: count the `out_idle` ends whose next attempt is a `net_fail`, and compare
  the dark after those with the dark after the others.

### C3. D5: `camera.cause()` must never raise, and the spec must say so

- `cause()` runs inside `run()`'s `except Exception` branch (spec §5.2). An exception raised there leaves `run()`.
  `main()` catches only `gate.Refused` and `signals.Terminating` (`main.py:277-300`), so it then leaves the helper:
  - no end record (the next decision closes the session with a synthetic `unknown_end`, D21);
  - no logout (W-34 D9);
  - ffmpeg left to pdeathsig;
  - and Python's default hook prints the whole exception chain to stderr, messages included, into go2rtc's log.
    Today the helper prints only the class name, on purpose (`main.py:129-130`). A traceback is the one way a
    library message could reach the journal.
- A plausible way to raise: `errno.errorcode[n]` for an errno that has no name (`KeyError`).
- **Change:** D5 says `cause()` never raises. Any error inside it gives `other`, and an errno with no name gives
  `other` too (or `E<n>`, but pick one). Add the test: a chain with `OSError(9999, …)` gives `other`, and a `cause`
  that raises internally still gives an end record with why `other`.

### C4. D6 and §6: Frigate publishes part of what the plug lets it read

- §6 calls the extras "read-only views of the system". That is true of the grants, but not of what Frigate does with
  them. `get_cpu_stats()` (`frigate/util/services.py:106-168`, byte-identical to upstream v0.18.2 per findings §8):
  - walks every process;
  - keeps each one whose command line contains `ffmpeg`, `go2rtc`, `frigate.` or `python3`;
  - and stores its full command line, cleaned only of RTSP `user:pass`, in the stats.
  Frigate serves those stats on `/api/stats` and sends them to the MQTT `stats` topic.
- Today the denials keep that list to the snap's own processes. With the plug, any host process that matches gets
  in too, for example any `python3` service on the hub, with its arguments.
- The findings' "upstream's Docker image can do anyway" does not hold. A container sees only its own PID namespace
  unless it is run with `pid: host`. The snap with system-observe sees the whole host.
- **Change:** §6 names this exposure, and D6 accepts it (or not) explicitly. S7 adds one read after the connect:
  the number of pids in `/api/stats` and their process names, against the snap's own (names only, no command lines
  copied anywhere).
- Also, for completeness: §6's table leaves out these read grants:
  - `@{PROC}/*/exe`, `fdinfo/*`, `auxv`, `wchan`, `smaps_rollup`, `oom_score`, `autogroup`;
  - `attr/{,apparmor/}current` (every process's AppArmor label);
  - the host's `os-release` via hostfs;
  - the cgroup CPU files and `protected_*` sysctls;
  - D-Bus `Introspect` on hostname1, and `ListActivatableNames`.
  All of them are read-only. The spec's claim "no write, no `ptrace (trace)`, no other process's memory or
  environment" holds: there is no `/proc/*/mem`, `environ`, `maps` or `fd/` grant, and the seccomp part keeps
  `ptrace` commented out (`#@deny ptrace`).

### C5. D7 and S7: the connect is a hub change on his go, the order of the steps, and the hub's own policy

- §5.3 and D7 say "the controller connects it once by hand at deploy". S7 says "after his deploy go". Neither says
  that the connect is itself a hub change that needs his go. A deploy go can cover it only if the go names it.
- **Change:**
  - D7 and S7 say: `snap connect frigate:system-observe` on the hub needs his go, given for it by name (it can be
    the same message as the deploy go).
  - Fix the order: deploy, then connect, then the hub probe. The probe's V5 fails until the plug is connected,
    because §5.3 adds system-observe to `probe.sh:83`.
  - The findings say that it was not verified that the hub's snapd builds the same policy. The spec dropped that
    caveat. S7 should first read the hub's generated profile for `snap.frigate.frigate` and see
    `ptrace (read),` and `@{PROC}/*/{,task/*/}cmdline r,` before counting.

### C6. S7's "falls from about 92 %" is measured against classes nobody has split yet

- The 754,323 audit lines (R1) were counted as a whole. Neither the findings nor the controller's read split them by
  profile, operation and requested mask in the spell window. Findings §8's class split (ptrace 9,164 + cmdline
  2,041) comes from the m7c pull, not from this window.
- If part of the flood comes from another profile or another operation (for example psutil's `open_files()` on
  `fd/`, which the plug does not grant), S7's expectation will not be met, and nobody will know why.
- **Change:** S7's hour before the connect counts the DENIED lines by `profile`, `operation` and
  `requested_mask`/`denied_mask`, and it judges each class the plug covers on its own.

### Nits

- **n1 (§4, option 2 for A).** "ffmpeg's interleaver holds audio back for at most 10 s (its default
  `max_interleave_delta`)" is wrong for this helper. The audio argv sets `-max_interleave_delta 500000` (0.5 s,
  `output.py:48`). The conclusion stands, and is stronger: ffmpeg flushes audio within 0.5 s during a picture gap.
- **n2 (D5, the deepest link).** `_chain` follows `__cause__ or __context__` and ignores `__suppress_context__`.
  "Deepest wins" can therefore pick an unrelated exception that the library handled earlier (a `__context__`).
  Keep §8's three fake-camera e2e cases (fin, rst, tmo) as the guard against the library's real chains. Consider
  preferring `__cause__` links.
- **n3 (D5, SIGTERM).** A SIGTERM in P1 after `run()` has classified `net_fail` becomes the E4 `net_fail`
  (`SIG_EV["P1"]`), and `_why("net_fail")` would still attach run()'s errno. Say whether a SIGTERM's net_fail
  (and start_timeout) keeps the cause why, as `stop` does not.
- **n4 (D1, the tick).** The check runs only when a packet arrives (`main.py:103-119`). With a sparse trickle, the end
  lags by up to the trickle's interval, which is under the 10 s socket timeout. S3's "within 2 s" holds for the fake
  camera's 25 per second PT-104 frames. S8 should expect more spread on the hub.
- **n5 (D1, P2).** "In P2 after the first IDR" cannot happen: P2 ends `PUBLISH_HOLD_S` = 5 s after the first IDR,
  on the next packet, while ffmpeg runs (`output.published_due`). So `out_idle` is in practice a P3 end. Say so, so
  that no test is written for a P2 `out_idle`.
- **n6 (D5, the tools).** `tests/hub/ezviz-ledger.sh:91` counts `ev+why` for any string why, at a4c83ef and on
  rev 13 alike, so it reads the new whys unchanged. That claim is not pinned. Add one fixture line each for
  `net_fail+EHOSTUNREACH` and `session_end+tmo` to `ezviz-ledger.test.sh`. Also put the new why-bearing ends
  through `test_helper_s1.py`'s privacy matrix, which already checks stderr and the ledger for the host and port.
  That is the natural test for "no address in a why".

## 4. The brief's seven checks, answered

1. **§3's proof.** Re-run; see §2. @@P1@@
2. **Can out_idle end a healthy session?** @@P2@@
3. **D4.** Yes, it can cost an attempt that today's linger would not; see C2.
4. **D5.**
   - `cause()` is the helper's own code in `camera.py`, beside `classify`.
   - Its values are a closed set plus errno names: no address, serial or message.
   - It must never raise (C3).
   - `ezviz-ledger.sh` reads the new whys unchanged, but this is unpinned (n6).
5. **D6/D7.**
   - The grants are as §6 says, plus the omitted read-only rows (C4).
   - Frigate publishes some of what it reads (C4).
   - The connect needs his go by name (C5).
6. **D9.**
   - Building after rev 13 is right. Rev 13 changes `constants.py`; it adds `VIDEO_STEP_MAX_S` on the line after
     `NO_VIDEO_S`, which is where `OUT_IDLE_S` would go: an adjacent-line conflict if they were built in parallel.
     It also changes `main.py` (`_audio_end`, `_aud`, not `run()`) and `output.py` (the argv and the clock step,
     not `_write`).
   - D9 leaves out two more shared files:
     - `tests/ezviz/fakecam.py`: rev 13 adds `video_loss`, `audio_lag` and the poll and fine shapes, and §8 adds
       `--video-gap` to the same constructor and the same argument parser.
     - `tests/hub/ezviz-ledger.sh` and its test: rev 13 rewrites the `aud` part of both.
   - Name all five files in D9.
7. **Scope.**
   - Nothing in the spec changes a camera, RTSP (Q1), the W-33 ceiling or ladder (D8), or W-34's code (§7 only
     reads it).
   - D1 changes when attempts happen under the unchanged ladder (C2). That is within scope, but it is a behaviour
     change the controller should know about.
