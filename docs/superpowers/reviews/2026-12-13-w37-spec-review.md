# W-37 spec review: rev 1 (out_idle, end cause, system-observe)

Reviewers: slot 2 drafted findings C1-C6 and n1-n6 on 2026-12-13, then paused. Slot 3 finished the review on
2026-12-17: it checked each draft finding again, ran the laptop gap proof, and added C7-C9 for the facts that came
in after the pause. Neither slot wrote the spec.
Spec: `docs/superpowers/specs/2026-12-13-w37-camera-drops-design.md` rev 1, 27f56df on `spec/w37-cam1-drops`.
Findings: `docs/w37-findings.md` 6d1c84f. Base: main a4c83ef. W-25 rev 13: `feat/w25-rev13`, paused at d6e23c2.
The card: Q1 «Keep RTSP off and fix our connection»; Q3 «I haven't seen any disconnects or broken streams»; and
his words on 12-17, «You need to solve the issue with the camera that you keep loosing connection with.»

This file names cam1 (terrace) and cam2 (porch) only: no address, serial, login or stream path.

**Verdict: approve_with_changes.** The three fixes are sound and small, and the gap proof in §2 confirms (A) on
the laptop. But the spec answers the question it was given on 12-13, "shorten the dark time". His word on 12-17 is about
the drops themselves. Rev 1 does not make cam1 drop less often, and it must say so plainly, together with what would
(C7). C1-C9 are required. None of them changes the three fixes. They change the claims, the tests the spec names,
the order of the build, and the acceptance steps.

## 1. How it was checked

- Code read at a4c83ef: `main.py` (run, _term, _why, main), `output.py` (Output, _write, published_due,
  child_argv), `camera.py` (_chain, classify, LOGIN_FAILED), `policy.py` (_effect, decide), `constants.py`,
  `gate.py`; the helper tests that pin `why` (`test_helper_s1.py`, `test_helper_w25.py`, `test_helper_w27.py`);
  `tests/hub/ezviz-ledger.sh`; `tests/hub/probe.sh` V5; `tests/m9-packaging.test.sh` S2.
- pyezvizapi 2.0.0 (the test venv), `streaming/local/hcnetsdk/discovery.py:436`: where the error that
  `classify` turns into `auth_fail` is raised.
- W-25 rev 13: `git diff a4c83ef d6e23c2` on the helper, the fake camera and the ledger tool.
- Frigate 0.18.2's `frigate/util/services.py` `get_cpu_stats()`, from the unpacked source (byte-identical to
  upstream per findings §8).
- snapd 2.78's system-observe policy, as slot 2 read it from a generated profile on this laptop.
- The hub's ledgers as the controller pulled them for W-33 S6 (12-09 02:34Z to 12-13 15:47Z, controller
  scratchpad), recounted by slot 3 for counts and durations only. The R2 watch output, also in the controller's
  scratchpad. The controller's 12-17 hub reads, as the brief gives them. Nothing from them is copied here beyond
  counts and durations.
- The laptop proof (§2), run by slot 3 in a detached throwaway tree at a4c83ef, removed afterwards, under
  `flock -w 3600 /tmp/claude-1000/chim-suites.lock`, one run at a time, `/snap/bin` on PATH, TMPDIR in the
  scratchpad.

## 2. The laptop proof (brief check 1)

Run by slot 3 on 2026-12-17, 21:02-21:14 CET, in the throwaway tree at a4c83ef:
- The rig is slot 2's copy of `serve-ezviz.test.sh`'s harness with one scenario. It uses go2rtc 1.9.14 (b5948cf) and
  ffmpeg from the local amd64 snap file. go2rtc's `exec` and `streams` logs are at debug.
- The fake camera has one scratch option: on media session 1 it sends only PT-104 frames, no video, for 17 s,
  starting 25 s in. Audio is off.
- go2rtc's `bytes_recv` for the stream and the number of live helpers are sampled every 0.86 s, from +28.5 s
  (after the gap's start).
- Then the same rig with D1 applied by script: `OUT_IDLE_S = 15`, `Output.last_write` set after each accepted chunk
  in `_write`, and the check in `run()`'s once-a-second block before the no_video check, after the first IDR.
- Times are seconds after the session's `attempt` record. The rig script exits 1 from its cleanup in both runs,
  with no FAIL line; the numbers come from the ledger, go2rtc's log and the samples.

| | main a4c83ef | main + D1 |
|---|---|---|
| the gap starts (the fake camera's own record) | +25.9 | +25.7 |
| go2rtc `i/o timeout` on the publisher | +40.9 | +40.6 |
| the helper's end | +66.1, `output_end` why `stall` | +41.0, `session_end` why `out_idle` (15.4 s into the gap, 0.4 s after go2rtc's timeout) |
| new helpers refused `busy` meanwhile | 10 | 1 |
| next `attempt` | +131.9 | +101.7 (the 60 s rung, then go2rtc's next try) |
| bytes into go2rtc again (between two samples) | +133.0 to +133.8 | +102.8 to +103.7 |
| **dark**, from the gap's start to bytes again | **about 108 s** | **about 78 s** |
| logins for the gap | 1 | 1 |

This confirms the spec's §3 (107 s and 77 s) within a second, and finding 7's mechanism: go2rtc drops the publish
at 15 s, the old helper lingers until the stall watchdog, and every go2rtc retry in between is refused `busy`. With D1
the helper ends 0.4 s after go2rtc's timeout, so S3's "within 2 s" holds on the fake camera.

## 3. Findings

Required changes are C1-C9. Nits are n1-n8. Each finding says what was checked.

### C1. D1 retires `no_video` with audio off, and existing tests break. The spec does not say so (D1, D2, §8)

- With audio off, nothing reaches ffmpeg except video. So any stretch with no video is also a stretch with no byte
  written, and `out_idle` (15 s) always fires before `no_video` (20 s). With audio off, `no_video` becomes
  unreachable. It stays reachable only with audio on, where audio keeps `last_write` fresh.
- Two existing tests drive exactly that case (`--no-video-after-s 8`, audio off) and assert `no_video` with a gap
  of at least 19 s:
  - `tests/ezviz/test_helper_w27.py:98-108` (`test_no_video_in_p3_ends_session_end_no_video`, W-27 §5 test 3);
  - the S1 matrix in `tests/ezviz/test_helper_s1.py:103-107` (`runs[("session_end", "no_video")]`).
  `tests/ezviz/test_policy.py:270` only uses the string, so it is unaffected.
- **Proof (slot 3, same D1 tree as §2, under the suites lock):**
  - control, main as is: `test_no_video_in_p3_ends_session_end_no_video` passes;
  - with D1: it fails, `AssertionError: 'out_idle' != 'no_video'`;
  - with D1: the S1 matrix `test_no_marker_leaks_anywhere` fails,
    `('session_end', 'out_idle') != ('session_end', 'no_video')`;
  - with D1: `test_helper_w25.py`'s `test_audio_only_still_ends_no_video` (a picture gap with audio on) passes. It
    still ends `no_video` at 19-24 s, with no `out_idle`: audio keeps `last_write` fresh, as D2 says.
- **Change:** say in D1/D2 that, with audio off, `out_idle` replaces `no_video`. List the tests that move in §8:
  - W-27 test 3 becomes an `out_idle` test at 15-17 s;
  - the S1 matrix gets an `out_idle` row;
  - a `no_video` row stays, but with audio on (as `test_helper_w25.py:62` already does).
  S8 should also expect `session_end+no_video` to vanish from cam1's and cam2's counts while audio is off.

### C2. D4's "no added login cost" is too strong: the ceiling counts attempts, and an earlier attempt can land while the camera is still gone

- The W-33 ceiling and the 60 s spacing count `attempt` records, not logins (`policy.py`, `decide`: `window` and
  `spacing` are built from attempts). An attempt that ends `net_fail` uses a slot of the 3 per hour just as a
  login does.
- D1 moves the next attempt from about 160-250 s after the gap (hub estimate) to about 75 s after it (§3, and §2
  here). It is then more likely to land while the camera is still off the Wi-Fi.
- The hub's own ledger shows how long cam1 stays gone once it drops (12-09 02:34Z to 12-13 15:47Z, counts only,
  recounted by slot 3):
  - cam1 has 15 `net_fail` ends. In 10 of them, the attempt came 61-68 s after a plain `session_end`; in 1, 65 s
    after an `unknown_end`; in 1, 61 s after a `start_timeout`. So the camera was still off the network one rung
    later.
  - In the other 3, the attempt came 301-311 s after an earlier `net_fail`: still gone after the 300 s rung.
  - A `net_fail` after a published session climbs the ladder: `_effect` makes it a rung, so the next wait is 300 s,
    then 900 s (`LADDER_S = (60, 300, 900)`). Today's lingering helper writes nothing during the linger (`busy`
    exits write no record), so it spends no attempt.
  - On the other side, after each of cam1's 37 `output_end stall` ends, the next attempt (12-119 s later) logged in,
    37 of 37 times. So the late attempt that today's linger produces found the camera back every time.
- So the earlier end can cost an attempt, and a 300 s rung, that today's linger would not. This happens when a
  15-20 s video gap is the start of a longer drop. How often is unknown: the hub never had `out_idle`.
- It does not change the direction of the design. The `output_end stall` ends are a known cost; this case is a
  possible one, and the ladder bounds it.
- **Change:** restate D4 as a trade. Name the case (a gap that turns into a drop) and its cost: one attempt and a
  300 s rung instead of 60 s. Add to S8: count the `out_idle` ends whose next attempt is a `net_fail`, and compare
  the dark after those with the dark after the others.

### C3. D5: `camera.cause()` must never raise, and the spec must say so

- `cause()` runs inside `run()`'s `except Exception` branch (spec §5.2). An exception raised there leaves `run()`.
  `main()` catches only `gate.Refused` and `signals.Terminating` around `h.run()`, so it then leaves the helper:
  - no end record (the next decision closes the session with a synthetic `unknown_end`, D21);
  - no logout (W-34 D9);
  - ffmpeg left to pdeathsig;
  - and Python's default hook prints the whole exception chain to stderr, messages included, into go2rtc's log.
    Today the helper prints only the class name, on purpose. A traceback is the one way a library message could
    reach the journal.
- A plausible way to raise: `errno.errorcode[n]` for an errno that has no name (`KeyError`).
- **Change:** D5 says `cause()` never raises. Any error inside it gives `other`, and an errno with no name gives
  `other` too (or `E<n>`, but pick one). Add the tests: a chain with `OSError(9999, …)` gives `other`, and a `cause`
  that raises internally still gives an end record with why `other`.

### C4. D6 and §6: Frigate publishes part of what the plug lets it read

- §6 calls the extras "read-only views of the system". That is true of the grants, but not of what Frigate does with
  them. `get_cpu_stats()` (`frigate/util/services.py:106-168`, checked by slot 3):
  - walks every process;
  - keeps each one whose command line contains `ffmpeg`, `go2rtc`, `frigate.` or `python3`;
  - and stores its full command line, cleaned only of RTSP `user:pass` (`clean_camera_user_pass`), in the stats.
  Frigate serves those stats on `/api/stats` and sends them to the MQTT `stats` topic.
- Today the denials keep that list to the snap's own processes. With the plug, any host process that matches gets
  in too, for example any `python3` service on the hub, with its arguments.
- The findings' "upstream's Docker image can do anyway" does not hold. A container sees only its own PID namespace
  unless it is run with `pid: host`. The snap with system-observe sees the whole host.
- **Change:** §6 names this exposure, and D6 accepts it (or not) explicitly. S7 adds one read after the connect:
  the number of pids in `/api/stats` and their process names, against the snap's own (names only, no command lines
  copied anywhere).
- Also, for completeness: §6's table leaves out these read grants (slot 2's read of the laptop profile):
  - `@{PROC}/*/exe`, `fdinfo/*`, `auxv`, `wchan`, `smaps_rollup`, `oom_score`, `autogroup`;
  - `attr/{,apparmor/}current` (every process's AppArmor label);
  - the host's `os-release` via hostfs;
  - the cgroup CPU files and `protected_*` sysctls;
  - D-Bus `Introspect` on hostname1, and `ListActivatableNames`.
  All of them are read-only. The spec's claim "no write, no `ptrace (trace)`, no other process's memory or
  environment" holds: there is no `/proc/*/mem`, `environ`, `maps` or `fd/` grant.

### C5. D7 and S7: the connect is a hub change; name the go that covers it, fix the order, check the hub's policy

- §5.3 and D7 say "the controller connects it once by hand at deploy". S7 says "after his deploy go". The card
  holds a bare «go» from him (12-13 17:13Z), given before this review. The spec does not say what that go covers.
- **Change:**
  - D7 and S7 say that `snap connect frigate:system-observe` on the hub is a hub change, and cite the go that names
    it. The deploy needs his own go anyway; the simplest is that the deploy ask names the connect too.
  - Fix the order: deploy, then connect, then the hub probe. The probe's V5 fails until the plug is connected,
    because §5.3 adds system-observe to `probe.sh` V5.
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

### C7. His aim is the drops. Rev 1 does not make cam1 drop less; the spec must say so, and say what would

**What rev 1 changes, by count.** In the findings' window (12-12 11:30Z to 12-13 15:47Z) cam1 made 116 attempts.
Its losses were 65 plain `session_end`, 20 `output_end stall`, 6 `no_video` and 13 `net_fail` (findings table).
- (A) acts on the 20 stalls and the 6 no_video: it ends them sooner, so each is dark for less time. It does not
  prevent any of them. The camera still sent no video for 15 s or more.
- (B) records why the 65 plain `session_end` and the `net_fail` happened. It prevents none of them.
- (C) touches the journal only.
- So rev 1 shortens the dark after some drops, and makes the next spell explainable. It does not make cam1 lose its
  stream less often. Nothing in rev 1 can: every one of those ends starts at the camera's side of the connection.

**Is the cause cam1's Wi-Fi?** The evidence points that way, but does not prove it:
- For: cam1's signal is -74 dBm, cam2's -49 dBm. The spells come in the evenings, and cam2 held steady through them
  on the same hub, go2rtc and helper. The hub's own Wi-Fi link logged no drop in the 12-12 spell (R1). cam1's
  `net_fail` ends take 3.5-3.7 s, which is Linux giving up on ARP: the camera is not on the network. And 10 of the
  15 `net_fail` ends came one 60 s rung after a plain `session_end` (C2): the camera ended the session and was
  still gone a minute later.
- Not settled: R2 (the 12-13 watch) recorded 16 lines before the hub connection dropped, so it says nothing. R3,
  cam1's client history in his UniFi controller (signal, retries, disconnects in the spell hours), was never asked
  of him. The plain `session_end` ends carry no cause until (B) ships. The 12-17 facts (one session ended after
  84 s, then one ended 13.7 s after `login_ok` without publishing; 47 of 47 logins worked on 12-16) fit a weak link
  that works at connect time and fails under a sustained video stream. They do not tell it apart from a camera that
  closes sessions itself.

**Under the 3-an-hour ceiling, the ceiling is most of the dark in a spell.** Two drops cost the 60 s rungs. After the
third attempt in an hour, the next one waits for the window. In a spell with a drop every few minutes, three logins
share the hour: about 20 minutes dark per drop on average. (A) saves about 2 minutes on a stall. The lever for the
dark in a spell is W-33's ceiling and ladder (the card's F1: "a short-session ladder, not a flat ceiling"), which D8 rightly leaves to him.

**Change:**
- §1 says plainly:
  - Rev 1 shortens the dark after a 15-20 s video gap, and records why each session ends. It does not make cam1 drop
    less often.
  - The drops start on cam1's side. The evidence points to its weak Wi-Fi in the evenings (the list above), which
    no change on the hub can fix.
  - What would fix it is a stronger signal at the terrace camera, which is his: an access point or mesh node nearer
    the camera, or moving the camera or its access point. A cable would also do it, if the camera has a network
    port (not checked here).
  - Under the 3-an-hour ceiling, most of a spell's dark is the ceiling's wait, not the stall. That lever is W-33's
    (F1), and his.
- Add the proof, so this does not stay an inference:
  - The controller asks him R3 now (his UniFi app: cam1's signal and disconnects in the evening hours). It costs no
    build and settles the Wi-Fi question before the next spell.
  - S8 splits cam1's ends in the first spell after the deploy by D5's why. `tmo`, `EHOSTUNREACH` and `net_fail`
    (the camera went silent or left the network) confirm the Wi-Fi reading. `fin` or `rst` from a camera that
    still answers would point at the camera itself, and then a software follow-up is worth a design.
- D10's scope note and §11 then read: "the drops themselves: his network (R3); W-37 makes each one cheaper and
  visible."

### C8. The one-auth_fail latch cost cam2 about 28 h. Name it in §11 as a separate wish; do not add it to W-37

- What `auth_fail` is: `classify` returns it when the library raises "HCNetSDK command-port login failed". The
  library raises that when the camera's second login reply holds an empty session id
  (`hcnetsdk/discovery.py:436`). The camera answered, but the helper cannot tell a wrong code from a camera that
  refuses for another reason. `camera.py:205` says so itself: "a wrong code and a lockout read the same".
- cam2's `auth_fail` on 12-13 took 15.3 s. A normal login takes 0.94 s (median of 195, findings §3). On 12-15 the
  unlatch, with the same code, logged in at once and published 12 s later. So that refusal came from a slow or busy
  camera, not from a wrong code.
- The latch did what W-23 and W-33 built it for: no second login, so the account cannot be locked out. Its cost
  was about 28 h of dark with nothing telling him.
- Why not in W-37: both remedies change the lockout protection, which is his trade to make, and policy and latch
  code that W-37 does not touch. The remedies are a delayed single retry before latching (for example one more
  login after 30 minutes, latching for good on a second refusal) and a visible alert when a camera latches. Adding
  either here would hold up three small fixes behind a new decision.
- **Change:** §11 names it with these numbers, as a separate wish for the controller to file (the latch's cost, the
  two remedies, his decision on the lockout risk).

### C9. D9 should not stand: build on main now, and move S4's audio guard to where it can run

- D9 ties the build to W-25 rev 13's merge. Rev 13 is paused at d6e23c2 with its fix wave unfinished, so D9 now
  holds W-37 for an unknown time. He asked for the camera first.
- The overlap is small (`git diff a4c83ef d6e23c2`, checked by slot 3):
  - `constants.py`: rev 13 adds `VIDEO_STEP_MAX_S` on the line after `NO_VIDEO_S`, where `OUT_IDLE_S` would go. An
    adjacent-line conflict.
  - `main.py`: rev 13 changes `_audio_end` and `_aud`. W-37 changes `run()`: no shared hunk.
  - `output.py`: rev 13 changes the argv and the clock step. W-37 changes `__init__` and `_write`: no shared hunk.
  - `tests/ezviz/fakecam.py`: both add a constructor argument and a parser option.
  - `tests/hub/ezviz-ledger.test.sh`: rev 13 rewrites its `aud` part. W-37 adds fixture lines (n6).
- D2's audio-on claim can be tested on main: W-25 rev 9's audio path is merged, and
  `test_helper_w25.py:62` (`test_audio_only_still_ends_no_video`) already drives a picture gap with audio on. §2
  shows what it does with D1 applied.
- What only rev 13 can test is S2fv19, with rev 13's own audio placement. Rev 13 also adds a rule that drops audio
  that comes too late against its pictures (`AUDIO_LATE_S`, D38). Whether that starves `last_write` during a
  picture gap is rev 13's to show.
- **Change:** D9 becomes "build on main now". S4 becomes:
  - on W-37's branch: `test_helper_w25.py`'s audio-on picture-gap case stays `no_video` at 19-24 s, with no
    `out_idle` end;
  - as a check owed by W-25 rev 13 when it takes main in: S2fv19 stays green with no `out_idle` end and no extra
    login. The controller records it on W-25's item.
  - Name all five shared files in D9's reason, so rev 13's worker knows what to expect.

### Nits

- **n1 (§4, option 2 for A).** "ffmpeg's interleaver holds audio back for at most 10 s (its default
  `max_interleave_delta`)" is wrong for this helper. The audio argv sets `-max_interleave_delta 500000` (0.5 s,
  `output.py:48`). The conclusion stands, and is stronger: ffmpeg flushes audio within 0.5 s during a picture gap.
- **n2 (D5, the deepest link).** `_chain` follows `__cause__ or __context__` and ignores `__suppress_context__`.
  "Deepest wins" can therefore pick an unrelated exception that the library handled earlier (a `__context__`).
  Keep §8's three fake-camera e2e cases (fin, rst, tmo) as the guard against the library's real chains. Consider
  preferring `__cause__` links.
- **n3 (D5, SIGTERM).** A SIGTERM in P1 after `run()` has classified `net_fail` becomes the E4 `net_fail`
  (`SIG_EV["P1"]`, `_term`), and `_why("net_fail")` would still attach run()'s errno. Say whether a SIGTERM's
  net_fail (and start_timeout) keeps the cause why, as `stop` does not.
- **n4 (D1, the tick).** The check runs only when a packet arrives (`main.py`, the once-a-second block inside the
  packet loop). With a sparse trickle, the end lags by up to the trickle's interval, which is under the 10 s socket
  timeout. S3's "within 2 s" holds for the fake camera's 25 per second PT-104 frames. S8 should expect more spread
  on the hub.
- **n5 (D1, P2).** "In P2 after the first IDR" cannot happen in practice: P2 ends `PUBLISH_HOLD_S` = 5 s after the
  first IDR, on the next packet, while ffmpeg runs (`output.published_due`). So `out_idle` is a P3 end. Say so, so
  that no test is written for a P2 `out_idle`.
- **n6 (D5, the tools).** `tests/hub/ezviz-ledger.sh` counts `ev+why` for any string why, at a4c83ef and on rev 13
  alike, so it reads the new whys unchanged. That claim is not pinned. Add one fixture line each for
  `net_fail+EHOSTUNREACH` and `session_end+tmo` to `ezviz-ledger.test.sh`. Also put the new why-bearing ends
  through `test_helper_s1.py`'s privacy matrix, which already checks stderr and the ledger for the host and port.
- **n7 (out of scope, a note).** Frigate crash-looped for about 41 h after the Coral vanished at a hub reset on
  12-16 (3,129 restarts), and nothing told him. That is not a camera drop and does not belong in W-37. It is worth a
  separate wish for a health alert, alongside C8's latch alert: both are "the hub went dark and he did not know".
  The AppArmor fix (C) helps there too: a journal that is 92 % denials rotates out the lines that would explain such
  a crash.
- **n8 (S8, the hub's dark figure).** S8 measures the dark after each `out_idle` end and compares it with §3's
  estimate, but gives no bound. Give one: from go2rtc's `i/o timeout` to the next `published`, about 80 s by §3, and
  at most the 60 s rung, one go2rtc retry of up to 60 s and one start (about 150 s), unless the ceiling's own wait
  falls in between.

## 4. The brief's checks, answered

1. **§3's proof.** Re-run; see §2. Confirmed: about 108 s dark on main, about 78 s with D1, one login each. D1's end
   came 0.4 s after go2rtc's timeout.
2. **Can out_idle end a healthy session?** No, in practice. go2rtc's 15 s deadline counts from the last byte ffmpeg
   sent, and ffmpeg sends nothing before the helper writes it, so `out_idle` fires at or a little before go2rtc's
   own timeout. With audio on, audio keeps `last_write` fresh, so a picture gap alone does not fire it (C9's S4
   guard, §2's audio-on run). The edge is a gap of almost exactly 15 s, where ffmpeg's last send trails the
   helper's last write by a fraction of a second. That edge is too narrow to matter.
3. **D4.** It can cost an attempt that today's linger would not; see C2.
4. **D5.** `cause()` is the helper's own code beside `classify`. Its values are a closed set plus errno names: no
   address, serial or message. It must never raise (C3). `ezviz-ledger.sh` reads the new whys unchanged, but this is
   unpinned (n6).
5. **D6/D7.** The grants are as §6 says, plus the omitted read-only rows. Frigate publishes some of what it reads
   (C4). The connect is a hub change that needs his go by name (C5).
6. **D9.** It should not stand; see C9.
7. **Scope.** Nothing in the spec changes a camera, RTSP (Q1), the W-33 ceiling or ladder (D8), or W-34's code (§7
   only reads it). D1 changes when attempts happen under the unchanged ladder (C2): within scope, but a behaviour
   change the controller should know about.
8. **His aim (new fact 1).** Rev 1 shortens the dark; it does not reduce the drops. The evidence points to cam1's
   Wi-Fi but does not prove it. See C7.
9. **The latch (new fact 3).** A separate wish, named in §11; see C8.
10. **The Coral (new fact 4).** A note; see n7.

## 5. Rev 2 re-check (slot 3, 2026-12-17)

Spec rev 2: 9c63009 on `spec/w37-cam1-drops` (cf69621, then 9c63009, which corrects only D7's account of the 12-13
«go»). Scope: `git diff 27f56df 9c63009`, checked against C1-C9 and n1-n8, and whatever rev 2 adds. No proof was
re-run: rev 2 adds no claim that rests on a number this review did not measure.

**Verdict on rev 2: approve.**

| item | settled in rev 2 | check |
|---|---|---|
| C1 | §5.1 "with audio off, out_idle replaces no_video"; D1/D2; §8 moves W-27 test 3 and the S1 row, adds an audio-on `no_video` row; S1 asserts it; S8 expects `session_end+no_video` gone | yes, as asked |
| C2 | D4 is now a trade: one attempt and a 300 s rung when a gap becomes a drop, with the 37/37 and 10-of-15 counts; S8 counts `out_idle` ends followed by `net_fail` | yes |
| C3 | D11: `cause()` never raises, with a catch inside and a guard at the call site; an unnamed errno gives `other` (the closed set kept, with a reason); §8/S2 test an unnamed errno, an internal error and a raising stub (end record, logout, no traceback), each with a mutant | yes, more than asked |
| C4 | §6 names `get_cpu_stats()`'s publishing of host command lines on `/api/stats` and MQTT, and corrects the Docker comparison; the omitted grant rows added; D6 accepts it, and S7 names any host process to him for a plug-or-fallback choice | yes |
| C5 | §5.3, D7, S7: the connect is a hub change needing his go by name; the deploy ask names it; order deploy, connect, probe; the hub's generated profile is read | yes (see n9 for S7's bullet order) |
| C6 | S7 counts DENIED by profile, operation and mask before and after; each covered class judged alone; any class left is named | yes |
| C7 | §1 opens with "W-37 does not make cam1 drop less often"; the evidence for and its gaps; the fix is his (signal at the terrace camera; a cable if there is a port, not checked); the ceiling's wait is most of a spell's dark (F1, his); S8 splits the first spell by why; D15; §11 | yes |
| C8 | §11 names the latch's cost (28 h, 15.3 s against 0.94 s, then the same code worked) and the two remedies as a separate wish, with the reason it is not W-37 | yes |
| C9 | D9 "build on main now", with the five shared files in §8 and D9; S4 is the audio-on guard on this branch with its mutant; S2fv19 owed by rev 13 and recorded on W-25's item; D14 puts new tests in new files | yes |
| n1-n8 | n1 §4/D2 (0.5 s); n2 D12 (Python's display rule, with a suppressed-context test and mutant); n3 D13 (the P1 `net_fail` keeps the cause, one test); n4 §5.1/S8; n5 §5.1; n6 §5.2/S6/§8 (fixture lines, privacy matrix rows); n7 §11; n8 S8's bound | all taken |

**What rev 2 adds, checked:**
- D12's claim that the library chains explicitly holds in pyEzvizApi 2.0.0. `streaming/local/session.py:1442-1444`
  raises `PyEzvizError(...) from err`, and `hcnetsdk/requests.py:2358-2361` raises `DeviceException(...) from err`
  over the `TimeoutError`. `EzvizLocalSdkStreamClosed` subclasses `DeviceException` (`exceptions.py:92`), so the
  table's order (fin checked before dev) is needed and right.
- D13: `_term` maps every non-auth P1 end to `net_fail`, and `_why` checks the event, so the P1 case keeps run()'s
  cause, and P2 and P3 SIGTERM ends carry none, as stated. The "P1 `protocol_fail`" aside describes a case that
  cannot occur: before login, `classify` returns only `auth_fail` or `net_fail`, and a failed import in P1 gives
  `net_fail` with no cause. It is harmless.
- D14: `git diff --stat a4c83ef d6e23c2 -- tests/ezviz` touches neither `test_camera.py`, `test_helper_s1.py`,
  `test_helper_w27.py` nor `serve-ezviz.test.sh`. So W-37's edits there, and its new `test_helper_w37.py`, do not
  meet rev 13.
- §5.2's list of `session_end` whys (`out_idle`, `no_video`, `ka`, `eof`, a cause) matches the three
  `_SessionEnd` raise sites in `run()` at a4c83ef plus the except branch.
- The canary grep finds nothing in rev 2 (slot 4's claim; this file's own grep is 0).

**n9 (nit, S7's order).** S7's second bullet reads the hub's generated profile "once connected", but the connect is
the third bullet. Put the profile read after `snap connect` and before the probe and the counts, so that the step
list is the order the controller runs.
