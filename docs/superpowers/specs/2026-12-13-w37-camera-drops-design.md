# W-37: shorter dark time after a video gap, the end cause on the ledger, and no AppArmor flood (design)

Status: rev 2b, 2026-12-18 (rev 2a e5b8959, rev 2 9c63009, rev 1 27f56df). Class: **bounded** (two small helper
changes, one plug, and a coverage note). The change log is §12.

Basis:
- The findings: `docs/w37-findings.md` (6d1c84f), on this branch.
- The card:
  - decision 1 (Q1) «Keep RTSP off and fix our connection»;
  - decision 3 (Q3) «I haven't seen any disconnects or broken streams»;
  - his words on 12-17, «You need to solve the issue with the camera that you keep loosing connection with.»;
  - priority: now;
  - the controller's brief r21 (the four items below and the scope limits) and its rev 2 brief (r32).
- The spec review of rev 1: `docs/superpowers/reviews/2026-12-13-w37-spec-review.md` (b46dcdf, on
  `review/w37-spec`), approve_with_changes, C1-C9 and n1-n8. Its laptop rerun of §3 confirmed the numbers within a
  second.
- The laptop proof in §3, run 2026-12-13 for this design.

Base: origin/main a4c83ef (W-25 rev 9 and W-34 merged), which is still origin/main on 2026-12-17. Versions: library
pyEzvizApi 2.0.0, go2rtc 1.9.14 (b5948cf), and the snap's ffmpeg.

W-25 rev 13 is paused on `feat/w25-rev13` (d6e23c2, its fix wave unfinished). It shares five files with this design.
This design builds on main now, and rev 13 takes it in when it merges main (D9).

Names here are cam1 (the terrace camera) and cam2 (the porch camera) only. No address, serial, login or stream path
appears in this file.

## 1. Problem

**What W-37 does, and what it does not do.** His word on 12-17 is about the drops themselves. W-37 does **not** yet
make the cameras drop less often. It shortens the dark after one kind of drop (a 15-20 s video gap), and it records
why each session ends, so the next drop can be explained. The rest of this section says where the evidence now
points, and what comes after W-37.

- **What the hub records.** In the findings' window (12-12 11:30Z to 12-13 15:47Z) cam1 made 116 attempts. Its
  losses were 65 plain `session_end`, 20 `output_end stall`, 6 `no_video` and 13 `net_fail`. (A) below ends the
  stalls and the no_video sessions sooner; it prevents none of them, because no video reached the helper for 15 s or
  more. (B) records why the plain `session_end` and the `net_fail` ends happened; it prevents none of them either.
- **The cameras stay on the Wi-Fi while our sessions break.** His UniFi controller (R3, read by the controller on
  12-17):
  - cam1 (the terrace camera) is on 2.4 GHz channel 6 at -76 to -82 dBm, weaker than the -74 dBm this spec cited
    before. In the 24 h to 12-17 21:20Z it had only 3 Wi-Fi disconnects, and exactly 3 of its 28 session ends that
    day coincide with them. The other 25 ends (14 video gaps of 15-20 s or more, 11 plain `session_end`) came while
    the camera stayed connected, and that day had 0 `net_fail`.
  - cam2 (the porch camera) is on the same outdoor access point and channel at -49 to -51 dBm, with only 2 Wi-Fi
    disconnects in 30 days (12-12 17:43Z and 12-13 16:19Z, each back within about 2 minutes), and connected without
    a break since 12-15 02:59Z. Yet only about a third of its attempts publish, every day (attempts / published:
    12-13 71/20, 12-15 51/15, 12-16 43/17, 12-17 35/14). Its ends are mostly `session_end` before published,
    `start_timeout` and `protocol_fail`. Its 20 `net_fail` ends between 12-15 17:45Z and 12-16 01:01Z (about every
    15 minutes) came while UniFi shows it connected; the hub itself reset at about 01:13Z on 12-16, so those may be
    the hub's side (not proven). W-34's start-timeout fix (merged, not deployed) covers part of cam2's start
    failures (§7).
  - So Wi-Fi association loss explains few drops on either camera, and a weak signal alone does not explain the
    pattern: the strong-signal porch camera also fails to start or loses sessions while connected.
- **The cameras themselves stream fine by other routes.** He showed the EZVIZ app's own LAN live view over port 8000
  playing the porch camera fine (12-13, «It works perfectly over `:8000`»), and both cameras stream to the EZVIZ
  cloud. His point (12-17): «if that was the cause, they would struggle to stream through the Ezviz cloud as well.
  And possibly even worse, since there's way more edges on its route.»
- **So the evidence now points at our own route: how the helper, and the library under it, holds a LAN session,
  compared with the app.** Not the Wi-Fi, and not the cameras. This is not yet proven. The hub's own facts are
  consistent with it: the hub's Wi-Fi link logged no drop in the 12-12 spell (the controller's R1 read); the 12-13
  watch (R2) stopped early and says nothing; and the 12-17 facts (one session ended after 84 s, one 13.7 s after
  `login_ok` without publishing; 47 of 47 logins worked on 12-16) show logins that work and sessions that do not
  last.
- **How this gets proven.** (B)'s why on every end is the first proof. S8 splits both cameras' ends by it after the
  deploy: `fin` or `rst` (the camera closed or reset our session), `tmo` (it went silent on our session),
  `EHOSTUNREACH` and the other `net_fail` errnos (it was not reachable), `ka` and `eof`. A follow-up spike then
  compares our session handling with the app's, once (B) has a day of data (§11). (D15 was reworded in rev 2b to match this reading; W-38
  reads the causes.)
- **Under the ceiling of 3 logins an hour, most of a spell's dark is the ceiling's wait, not the stall.** Two drops
  cost the 60 s rungs. After the third attempt in an hour, the next one waits for the window. In a spell with a drop
  every few minutes, three logins share the hour: about 20 minutes dark per drop on average. (A) saves about 2
  minutes on a stall. The lever for a spell's dark is W-33's ceiling and ladder (the card's F1, "a short-session
  ladder, not a flat ceiling"), which is his (D8).

**The four problems W-37 does take on.** He has not seen a disconnect or a broken stream himself (Q3). Still, the
hub's records show both cameras dark more often than they should be, and part of that is ours.

- **(A) A video gap of 15-20 s costs minutes of dark.**
  - go2rtc drops ffmpeg's publish after 15 s with no data. The helper's no_video watchdog waits 20 s, so for a gap
    between 15 and 20 s it never fires.
  - The helper keeps a live camera session and keeps feeding an ffmpeg that nobody reads. Only when the pipe fills
    does the 20 s stall watchdog end it.
  - On the hub, 19 of cam1's 20 `output_end stall` ends (and 3 of cam2's 4) came 68-150 s after such a go2rtc
    `i/o timeout` (findings §7).
  - §3 reproduces it on the laptop.
- **(B) No record of who ended a session.** A camera that closes the connection (FIN), resets it (RST) or goes
  silent leaves the same plain `session_end` (findings §6, reproduced on the fake camera). So the next evening
  spell cannot tell us more than the last one did.
- **(C) The AppArmor flood.**
  - Frigate's psutil scans read every process on the hub. Every process outside the snap is denied, and every
    denial is logged.
  - In 12-12 17:40-22:30Z, 754,323 of the journal's 819,792 lines (92 %) were audit lines (findings §8, the
    controller's R1 read). Those lines were counted as a whole, not split by profile or class (S7 splits them).
- **(D) cam2's 34 % publish rate.**
  - In 12-12 11:30Z to 12-13 15:47Z, 26 of cam2's 77 starts published.
  - §7 says what W-34, merged but not yet deployed, already does about it, and what is left.
  - Nothing new is designed for it here.

**Scope, fixed by him and the controller:**
- RTSP stays off (Q1).
- No camera or Wi-Fi changes; those are his.
- The W-33 ceiling stays at 3 logins an hour (his rollback).
- The W-33 ladder is not changed either (D8).
- The latch's cost and a hub-health alert are separate wishes (§11).

## 2. How a video gap turns into minutes of dark today (go2rtc 1.9.14 source)

1. **The helper writes no access unit (AU) to ffmpeg.** The camera still sends something: keepalive answers, audio,
   or a trickle. So the helper's 10 s camera socket timeout does not fire (findings §5: "a trickle, not a clean
   stop").
2. **ffmpeg writes nothing to go2rtc, and go2rtc gives up after 15 s.** Its read deadline on a publishing client
   ends `Handle()` (`pkg/rtsp/conn.go:121-127`, `:141-148`). The stream's worker logs `WRN … i/o timeout` and starts
   `reconnect` (`internal/streams/producer.go:160-171`).
3. **go2rtc does not close the old connection.** `p.conn.Stop()` runs only once a new producer is up
   (`producer.go:237-238`). ffmpeg's socket stays open, and nothing reads it.
4. **go2rtc keeps starting new helpers, and each one exits `busy`.** It runs the exec source again every 1 s, then
   every 5 s, then every 10 s, and every 60 s once 20 tries are used (`producer.go:186-203`). Each new helper finds
   the session lock held and exits `busy` (`gate.py:66-69`), with no ledger record and no login.
5. **The gap ends, but the stream is still dark.** The helper writes again, and ffmpeg writes into the dead socket
   until the kernel buffers fill. Then ffmpeg blocks, the helper's pipe fills, and after `OUTPUT_STALL_S` = 20 s the
   helper ends with `output_end stall`.
6. **The gate waits 60 s, then go2rtc's next try starts a new session.** The 60 s is the ladder's first rung after a
   published session ends (`policy.py:86-108`).

**A new login is unavoidable once step 2 has happened.** go2rtc accepts a publish on the exec path only while a new
exec run is waiting for it (`internal/exec/exec.go:170-213`, the `waiters` map). So the old helper cannot publish
again.

**Our share of the dark is steps 3-5:** the old session stays alive although its publish is already gone.

## 3. The laptop proof (2026-12-13; rerun by the review on 2026-12-17)

**The rig.**
- The `serve-ezviz.test.sh` harness, run under the suites lock, with the snap file's go2rtc 1.9.14 and ffmpeg.
- One scratch addition to the fake camera: on media session 1 it sends only PT-104 frames (no video) for 17 s,
  starting 25 s in.
- go2rtc's `exec` and `streams` logs at debug. Audio off.
- `go2rtc bytes_recv` sampled about once a second.
- Throwaway and uncommitted.

| | main a4c83ef as is | main with the helper ending at 15 s (NO_VIDEO_S = 15; the same as D1 with audio off) |
|---|---|---|
| go2rtc `i/o timeout` (seconds after the attempt) | +40.6 s | +40.5 s |
| the helper's end | +65.8 s, `output_end` why `stall` | +41.0 s, `session_end` why `no_video` |
| new helpers refused `busy` meanwhile | 10 | 1 |
| next `attempt` (ladder 60 s + go2rtc's next try) | +131.7 s | +101.3 s |
| bytes into go2rtc again | +134.0 s | +103.5 s |
| **dark** (from the last bytes before to the first bytes after) | **107 s** | **77 s** |
| logins for the gap | 1 | 1 |

The review reran it on 2026-12-17 with D1 itself applied (not NO_VIDEO_S = 15): about 108 s dark on main and about
78 s with D1, one login each. D1's end, `session_end` why `out_idle`, came 0.4 s after go2rtc's timeout (review §2).

**Why the hub's gain is larger.**
- On the laptop, ffmpeg refilled the dead socket about 5 s after the gap.
- On the hub, the time from go2rtc's timeout to the stall is 68-150 s (median about 100 s). The camera's stream
  fills the buffers more slowly than the test clip.
- By then go2rtc has used its 20 quick tries. Its next try can come up to 60 s after the ladder opens.
- **On the hub, the fix should cut the dark after a 15-20 s gap from about 3-4 minutes to about 80 s.** That is an
  estimate from the hub's timings; S8 in §9 measures it against a bound (n8).

**What remains after the fix** is the ladder's 60 s rung and one start. The ladder belongs to W-33 and is his to
change (D8).

## 4. Approaches considered

### For (A), the stall

1. **End the session when nothing has reached ffmpeg for 15 s (chosen).**
   - go2rtc's 15 s deadline is fixed in 1.9.14 and counts from the last byte ffmpeg sent.
   - ffmpeg cannot send anything before the helper writes it. So "no byte written to ffmpeg for 15 s" means go2rtc
     has dropped the publish, or is about to.
   - The helper's existing once-a-second tick checks it.
   - This is the brief's "notice that ffmpeg has lost its publish", without asking go2rtc anything.
2. **Lower NO_VIDEO_S from 20 to 15.** Rejected.
   - With audio off this is the same as option 1: the right-hand column in §3.
   - With audio on (W-25), audio keeps ffmpeg's publish alive through a picture gap. The helper's audio argv sets
     `-max_interleave_delta 500000` (`output.py:48`), so ffmpeg flushes audio within 0.5 s during a picture gap.
   - A video-only 15 s rule would end sessions that go2rtc would keep, each one a wasted login.
   - It would fail W-25 rev 13's S2fv19 case, a 19 s picture gap with audio that is expected to survive.
   - It would also move rev 13's `VIDEO_STEP_MAX_S`, which is defined as `NO_VIDEO_S + 2` (rev 13 D35).
3. **Raise go2rtc's deadline instead, with `?timeout=` on the publish URL.** Rejected.
   - go2rtc reads that query only for an ANNOUNCE to a named stream.
   - The exec path is an md5 name, so the handler returns before it reads the query (`internal/rtsp/rtsp.go:230-245`).
   - Not available without patching go2rtc.
4. **Have the refused `busy` helper tell the running one.** Rejected.
   - go2rtc starts a second helper only once it has given up on the first, so the second helper's `busy` is a
     direct signal.
   - But it fires at the same moment as option 1, and it needs a new cross-process file with its own races.
5. **Watch ffmpeg's socket**, for example its TCP send queue in `/proc`. Rejected.
   - It is Linux-specific and needs ffmpeg's socket inode.
   - It sees the loss only once the buffers fill, so it is no faster than today.

### For (C), the flood

1. **Plug `system-observe` into the frigate app (chosen).** This is the smallest change. Its policy grants exactly
   the two denied accesses, plus more that is all read-only (§6). Frigate publishes part of what it then reads (§6).
2. **Patch Frigate's three scan sites to look only at its own children.** Rejected for now.
   - The grants would be narrower, and nothing of the host would reach Frigate's stats.
   - But it diverges from upstream 0.18.2 in three places that we would then carry.
   - It is the fallback if the store refuses the plug (D7), or if S7 shows host processes in the stats that he does
     not want there (D6).
3. **Silence the denials.** Not possible: a strict snap cannot add `audit deny` rules (findings §8).

(B) and (D) each have one sensible shape; §5.2 and §7 give them.

## 5. Design

### 5.1 (A) The output-idle watchdog

- **New constant.** `constants.py` gets `OUT_IDLE_S = 15`, commented as go2rtc 1.9.14's read deadline for a
  publishing client (`pkg/rtsp/conn.go`, ModePassiveProducer). `NO_VIDEO_S` stays 20 (D2).
- **Tracking the last write.**
  - `output.Output` keeps `last_write`: the monotonic time at which ffmpeg's stdin last accepted a byte.
  - `_write` sets it after each accepted chunk, so video and audio bytes both count.
  - It is None until the first write.
- **The check.** `main.Helper.run` runs it in the existing once-a-second block, after the keepalive check and
  **before** the no_video check:
  - It applies once the first IDR has been written (`out.first_idr_at is not None`).
  - If `now - out.last_write >= OUT_IDLE_S`, it sets `self.why = ("session_end", "out_idle")` and ends the session
    through `_SessionEnd`.
- **It is a P3 end in practice.** P2 ends `PUBLISH_HOLD_S` = 5 s after the first IDR, on the next packet, while
  ffmpeg runs (`output.published_due`). So no test is written for a P2 `out_idle`.
- **With audio off, `out_idle` replaces `no_video`.** With audio off, nothing reaches ffmpeg except video, so every
  stretch with no video is a stretch with no byte written, and `out_idle` (15 s) fires before `no_video` (20 s).
  `no_video` stays reachable only with audio on, where audio keeps `last_write` fresh (D2). The review showed both on
  the laptop (review C1).
- **The tick.** The block runs only when a packet arrives. With a sparse trickle, the end lags by up to the
  trickle's interval, which is under the 10 s socket timeout. The fake camera's 25 per second frames give an end
  within 2 s of go2rtc's timeout (S3); the hub will show more spread (S8).
- **The record and the wait.** The end is `session_end` with why `out_idle` (D3). The policy treats it like every
  other end after published: a 60 s ladder rung, then the next attempt (`policy._effect`, unchanged). What that can
  cost when the gap is the start of a longer drop is in D4.
- **A fully silent camera is unchanged.** If the camera goes silent, the 10 s socket timeout ends the session first,
  as today.

### 5.2 (B) The end cause on the ledger

- **A new function, `camera.cause(exc) -> str`.** It walks the exception chain as Python displays it (D12): from
  each exception to its `__cause__`, or, when there is none, to its `__context__` unless `__suppress_context__` is
  set. It returns the value for the **deepest** link it recognizes. Within one link, the checks run in this order:

  | deepest recognized link | why |
  |---|---|
  | `EzvizLocalSdkStreamClosed` (the camera closed: FIN; a subclass of `DeviceException`, so checked first) | `fin` |
  | `ConnectionResetError` (RST) | `rst` |
  | `TimeoutError` without an errno (a socket silent for 10 s) | `tmo` |
  | any other `OSError` with an errno that `errno.errorcode` names | that name, e.g. `EHOSTUNREACH`, `EPIPE` |
  | `DeviceException` with nothing recognized beneath it | `dev` |
  | nothing recognized, an errno with no name, or any error inside `cause()` | `other` |

  The values are a closed set plus errno names. None of them holds an address, serial, login or message text.
- **`cause()` never raises (D11).** Its whole body runs in a `try`, and any exception inside it gives `other`. The
  call site in `run()` guards it once more: if calling `camera.cause` raises, the why is `other`. Either way the end
  record is written, the logout runs, and no traceback reaches stderr.
- **Why the walk follows Python's display rule, not `_chain` (D12).** `_chain` (shared with `classify`, unchanged)
  follows `__context__` even when the library suppressed it, so "deepest wins" could pick an exception the library
  had handled earlier. pyEzvizApi 2.0.0's media read path chains explicitly: `PyEzvizError("… media packet read
  failed") from err` (`streaming/local/session.py:1442-1444`), and `DeviceException(…) from err` over the
  `TimeoutError` (`hcnetsdk/requests.py:2358-2361`). So the display rule reaches the roots that matter; the three
  fake-camera e2e cases (§8) guard that against the library's real chains.
- **Where it is called.** In `main.Helper.run`'s `except Exception` branch, after `classify`, which sets
  `self.why = (cls, cause)` for `cls` in `net_fail`, `session_end` and `protocol_fail`. It does not do this for
  `auth_fail` (D5), nor when the camera module failed to import (no camera contact, so there is no cause to read).
  - `end()` already writes `why` when `self.why[0]` matches the end.
  - `gate.say` already prints `"<ev> <why>"` on stderr.
- **The two other `session_end` paths get a why too.**
  - Keepalive failure gets `ka`.
  - The end of the library's packet iterator gets `eof`.
  - With these, every `session_end` record carries a why: `out_idle`, `no_video` (audio on), `ka`, `eof`, or a
    cause.
- **A SIGTERM.** A SIGTERM in P3 turns the end into `stop`, and in P2 into `start_timeout`; neither carries a why,
  because `_why` checks the event (W-27's rule, its two tests unchanged). A SIGTERM in P1 that lands after `run()`
  has classified `net_fail` gives the E4 `net_fail` (`SIG_EV["P1"]`, `_term`); that record keeps run()'s cause, since
  it is the same event and the cause is a fact about the failed connect (D13).
- **Docs and tools.**
  - The docstring in `ledger.py` changes from "why on an end a watchdog chose (W-27 D5)" to "why on an end a
    watchdog chose, or the end's cause (W-37)".
  - `tests/hub/ezviz-ledger.sh` already counts `ev+why` for any string why (W-27 D8), at a4c83ef and on rev 13
    alike. `tests/hub/ezviz-ledger.test.sh` pins that with one fixture line each for `net_fail+EHOSTUNREACH` and
    `session_end+tmo`.

### 5.3 (C) The system-observe plug

- **The plug.** In `snap/snapcraft.yaml`, `apps.frigate.plugs` gains `system-observe`. No other app gets it.
  - The denials all come from `snap.frigate.frigate` (findings §8).
  - In m7c's counts they came from the comms `frigate.recordi` and `python3.11`.
- **The README.** Its connect list gains `sudo snap connect frigate:system-observe`, with one line on why it is
  there and one on what Frigate then shows of the host (§6).
- **The tests that pin the plug list.**
  - `tests/m9-packaging.test.sh:140` pins the frigate app's exact plug list ("no new plugs", D24). The pin moves to
    the new list, and the check's label says that W-37 added one.
  - `tests/hub/probe.sh:83` (V5, plugs connected) adds `system-observe`, and `tests/hub/probe.test.sh` adds its
    fixture line. The hub probe then fails if the plug is not connected.
- **Connecting on the hub is a hub change (D7).**
  - The hub runs a `--dangerous` install, so nothing connects the plug automatically. The base declaration has
    `deny-auto-connection: true` for system-observe (`snap debug get-base-declaration`, snapd 2.78).
  - The connect needs his own go by name. The card holds a bare «go» (12-13 17:13Z), given on the controller's
    summary of rev 1; the card does not show what that summary named. The deploy needs his own go anyway, so the
    controller's deploy ask names the connect too, which settles it either way.
  - The order on the hub: deploy, then connect, then the hub probe. The probe's V5 fails until the plug is
    connected.
  - snapd is expected to keep a manual connection across later revisions while the plug exists. S7 checks this
    after the following deploy.
- **The store.** A store install would need a store auto-connect grant. That is a separate request to the store and
  is not made here (D7).

## 6. What system-observe grants beyond the need, and what Frigate does with it

**The grants.** snapd 2.78's policy for the plug, as read from a generated profile on this laptop (the hub's snapd
is not yet checked to build the same; S7 reads it first):

| grant | needed? |
|---|---|
| `ptrace (read)` on any process | **yes**: psutil's `name()` and `cpu_percent()` (the denials) |
| `@{PROC}/*/{,task/*/}{cmdline,stat,statm,status,comm,io,…} r` | **yes**: cmdline is the other denial, and psutil reads the rest |
| `@{PROC}/*/{exe,fdinfo/*,auxv,wchan,smaps_rollup,oom_score,autogroup}` r | no; per-process read-only views |
| `@{PROC}/*/attr/{,apparmor/}current` r | no; every process's AppArmor label |
| `/proc/{cgroups,modules,stat,vmstat,diskstats,…} r`, a few `/proc/sys/kernel/*`, the `protected_*` sysctls | no; read-only system counters |
| the cgroup CPU files | no; read-only |
| `/proc/kallsyms r` | no; it shows zero addresses without `capability syslog` (Ubuntu's default `kptr_restrict=1`), and the plug does not grant that capability |
| `/boot/config*`, `/proc/config.gz` r; the host's `os-release` via hostfs | no; read-only |
| `/sys/fs/{btrfs,ext4}/**`, ZFS kstat r | no; read-only |
| D-Bus `Get`/`GetAll`/`Introspect` on hostname1; `Get`/`GetAll` on systemd1 units; `ListNames`, `ListActivatableNames`, `GetMachineId`, `GetUnit`/`ListUnits` | no; read-only queries |

**Nothing here grants write access, `ptrace (trace)`, or another process's memory or environment:** there is no
`/proc/*/mem`, `environ`, `maps` or `fd/` grant.

**What Frigate publishes of it.** The grants are read-only, but Frigate does not keep everything it reads to itself.
`get_cpu_stats()` (Frigate 0.18.2 `frigate/util/services.py:106-168`):
- walks every process;
- keeps each one whose command line contains `ffmpeg`, `go2rtc`, `frigate.` or `python3`;
- stores its full command line, cleaned only of RTSP `user:pass`, in the stats.

Frigate serves those stats on `/api/stats` and sends them to the MQTT `stats` topic. Today the denials keep that list
to the snap's own processes. With the plug, any host process that matches gets in too, for example a `python3`
service on the hub, with its arguments. (Upstream's Docker image does not see host processes unless it runs with
`pid: host`; the snap with system-observe sees the whole host.)

**D6 accepts this, with a check.** S7 reads, after the connect, the number of pids in `/api/stats` and their process
names against the snap's own (names only; no command line is copied anywhere). If a host process outside the snap
shows up, the controller tells him which, and he chooses: keep the plug, or the fallback (option 2 for (C) in §4).

## 7. (D) cam2's publish rate: what W-34 already covers

The window is 12-12 11:30Z to 12-13 15:47Z, on the hub's revision x4, which predates W-34. cam2 made 77 starts and
26 published (34 %). The 51 failures:

| end | n | duration | login delay | what W-34 (merged in a4c83ef) does |
|---|---|---|---|---|
| `start_timeout` | 16 | 29.9 s (the 30 s budget) | median 6.0 s; 14 of 16 at 2.5 s or more | **Covers part.** The 60 s budget saves those that would publish between 30 and 60 s. How many is unknown; W-34's `st` timeline will show it. |
| `session_end` before published | 32 | 13.2-29.0 s | median 5.0 s; 29 of 32 at 2.5 s or more | **The budget does not cover these.** They are 10 s read timeouts inside the start plan (W-34 findings H1). W-34's logout helps only if the camera's login limit is the cause (H2). |
| `net_fail` | 3 | 10.4-19.2 s | — | Nothing. |

Five of the 26 starts that published had a slow login. They published up to 16.7 s after `login_ok`.

**So W-34 reaches at most 16 of the 51 failures directly**, plus whatever its logout does for H2.

**What is left needs data before design:** the 32 read failures and the 3 net_fails. After the deploy, two records
will give that data:
- W-34's `st` shows which start step stalls.
- This design's (B) why on those 32 ends separates the hypotheses. `tmo` means the camera is silent (H1); `fin` or
  `rst` means the camera refuses (H2).

**Nothing more is designed for cam2 here** (D10).

## 8. Order with W-25 rev 13, and tests

- **Build on main now** (D9), on origin/main a4c83ef or whatever origin/main is when the build starts. The files
  this design shares with W-25 rev 13 (`git diff a4c83ef d6e23c2`, checked by the review):
  - `spike/ezviz/ezviz_source/constants.py`: rev 13 adds `VIDEO_STEP_MAX_S` on the line after `NO_VIDEO_S`, where
    `OUT_IDLE_S` goes. An adjacent-line conflict.
  - `spike/ezviz/ezviz_source/main.py`: rev 13 changes `_audio_end` and `_aud`; W-37 changes `run()`. No shared hunk.
  - `spike/ezviz/ezviz_source/output.py`: rev 13 changes the argv and the clock step; W-37 changes `__init__` and
    `_write`. No shared hunk.
  - `tests/ezviz/fakecam.py`: both add a constructor argument and a parser option.
  - `tests/hub/ezviz-ledger.test.sh`: rev 13 rewrites its `aud` part; W-37 adds two fixture lines.
- **W-37's new tests go in new files** (D14): `tests/ezviz/test_helper_w37.py` for the helper and fake-camera cases,
  and new cases in `tests/ezviz/test_camera.py` for `cause()` (rev 13 does not change it). Not in `test_output.py`,
  `test_fakecam.py` or `test_helper_w25.py`, which rev 13 rewrites. The only existing tests W-37 edits are the two
  that move (below), in `test_helper_w27.py` and `test_helper_s1.py`, which rev 13 does not change.
- **The tests that move (C1).** With audio off, `out_idle` replaces `no_video`:
  - `tests/ezviz/test_helper_w27.py:98` (`test_no_video_in_p3_ends_session_end_no_video`, W-27 §5 test 3,
    `--no-video-after-s 8`, audio off) becomes an `out_idle` test: `session_end` why `out_idle`, 15-17 s after the
    last video.
  - The S1 privacy matrix in `tests/ezviz/test_helper_s1.py:103-107` (`runs[("session_end", "no_video")]`) changes
    that row to `("session_end", "out_idle")`, and gains a `no_video` row with audio on (as
    `test_helper_w25.py:62` already drives it), plus rows for the new why-bearing ends: `session_end+fin`,
    `session_end+tmo` and `net_fail+<errno>`. The matrix already checks stderr and the ledger for the host and
    port.
  - `tests/ezviz/test_policy.py:270` only uses the string `no_video` and is unaffected.
- **Unit tests for (A), written first (TDD), with the fake ffmpeg:**
  - With no write for 15 s after the first IDR, the session ends `session_end` why `out_idle` between 15 and 17 s.
  - 14 s without a write does not end it.
  - Audio-only writes keep it alive.
  - Before the first IDR it never fires.
  - Mutants: the threshold at 20; the check running before the first IDR; `last_write` set by video writes only.
- **The audio-on guard on this branch (S4).** In `test_helper_w37.py`: the same picture gap with audio on as
  `test_helper_w25.py:62` still ends `no_video` at 19-24 s, with no `out_idle` end. Its mutant, `last_write` set by
  video writes only, ends it `out_idle`.
- **Unit and fake-camera tests for (B), written first (TDD):**
  - `camera.cause` on chains built like the library's gives fin, rst, tmo, `EHOSTUNREACH`, `dev` and `other`.
  - The deepest link wins: `PyEzvizError from DeviceException from TimeoutError` gives `tmo`, not `dev`.
  - A suppressed `__context__` is not followed: `PyEzvizError(...) from None` raised while handling a
    `ConnectionResetError` gives `other`, not `rst`.
  - `cause()` never raises: a chain with `OSError(9999, …)` gives `other`; a chain whose walk raises inside
    `cause()` gives `other`; and in the helper, a `camera.cause` stub that raises still gives an end record with why
    `other`, a logout, and no traceback on stderr.
  - End to end with the fake camera, the three spike cases give `fin`, `rst` and `tmo` on the ledger. The cases are
    `close_after_s` (FIN), an RST close, and `stall_after_s`.
  - Keepalive failure gives `ka`, and the end of the iterator gives `eof`.
  - A SIGTERM in P3 still gives `stop` with no why (W-27's tests, unchanged); one new test pins D13's P1 case.
  - Mutants: the shallowest link wins; no why on `net_fail`; the walk following a suppressed context; `cause()`
    without its own catch.
- **A new laptop e2e scenario in `serve-ezviz.test.sh`:**
  - The fake camera gets a `--video-gap AT:LEN` option for the audio-off path. Rev 13's `--video-loss` exists only
    in its audio-on sender.
  - Run a 17 s gap. Expect one `i/o timeout`; the helper's end within 2 s of it, with why `out_idle`; exactly one
    more login; and bytes flowing again within 90 s of the end (the ladder's 60 s plus 30 s).
  - Its mutant (`OUT_IDLE_S` = 20) shows the `output_end stall` path of §3.
- **Owed by W-25 rev 13 when it takes main in:** its `serve-ezviz-audio.test.sh` case S2fv19 (a 19 s picture gap
  with audio) stays green, with no `out_idle` end and no extra login. Rev 13 also adds a rule that drops audio that
  comes too late against its pictures (`AUDIO_LATE_S`, rev 13 D38); whether that starves `last_write` during a
  picture gap is rev 13's to show. The controller records this check on W-25's item.

## 9. Acceptance steps

- **S1** Agent: the unit tests for (A) pass, and each mutant from §8 is killed. The two moved tests (W-27 test 3 and
  the S1 matrix row) assert `out_idle` with audio off.
- **S2** Agent: the unit and fake-camera tests for (B) pass: fin, rst, tmo, an errno name, dev, other, ka, eof,
  deepest-wins, no suppressed context, `cause()` never raises (an unnamed errno, an error inside it, a raising stub
  in the helper), and D13's P1 SIGTERM. `stop` carries no why. Each mutant is killed.
- **S3** Agent: the laptop e2e with a 17 s gap shows `session_end` why `out_idle` within 2 s of go2rtc's timeout, one
  more login, and bytes again within 90 s of the end. The mutant shows `output_end stall`.
- **S4** Agent: on W-37's branch, the audio-on picture-gap case in `test_helper_w37.py` still ends `no_video` at
  19-24 s with no `out_idle` end, and its mutant is killed. (W-25 rev 13's S2fv19 check is owed by rev 13 when it
  takes main in, §8; the controller records it on W-25's item.)
- **S5** Agent: `tests/m9-packaging.test.sh` passes with the new plug list, and `tests/hub/probe.test.sh` passes with
  the V5 line naming system-observe.
- **S6** Agent: the whole suites are green on the branch (`tests/ezviz`, `serve-ezviz.test.sh`,
  `serve-ezviz-audio.test.sh`, `tests/hub/ezviz-ledger.test.sh` with its two new fixture lines, and the packaging
  and hub-probe tests), and the canary grep finds 0 hits in every changed doc.
- **S7** Agent (the controller, on the hub, after his go that names both the deploy and the connect):
  - Before the deploy, one hour of the journal's `apparmor="DENIED"` lines, counted by `profile`, `operation` and
    `requested_mask`/`denied_mask`, and the audit share of all lines in that hour.
  - Deploy. Then read the hub's generated profile for `snap.frigate.frigate` once connected and see `ptrace (read),`
    and `@{PROC}/*/{,task/*/}cmdline r,` in it.
  - Run `snap connect frigate:system-observe`; `snap connections frigate` shows it connected. Then run the hub
    probe; V5 passes.
  - One hour after, the same counts. Each class the plug covers (`ptrace` read, `cmdline` read) falls to 0 or near
    it, judged on its own; any class left is named with its count, not folded into a share.
  - `/api/stats`: the number of pids and their process names, against the snap's own (names only, no command lines
    copied). Any host process outside the snap is named to him (D6).
  - Frigate's System page still shows its process stats.
  - After the next deploy, the connection is still there.
- **S8** Agent (the controller, on the hub, after the first evening spell after the deploy, or a week after it):
  - Count ledger ends by `ev+why` for both cameras. Every `session_end` carries a why. With audio off,
    `session_end+no_video` no longer appears.
  - No `output_end stall` follows a go2rtc `i/o timeout` within 150 s.
  - For each `out_idle` end, the dark from go2rtc's `i/o timeout` to the next `published`. Expected about 80 s, and
    at most about 150 s (the 60 s rung, one go2rtc retry of up to 60 s and one start), unless the ceiling's own
    wait falls in between; such ends are counted apart. The end's lag after go2rtc's timeout may spread more than on
    the fake camera (the tick, §5.1).
  - Count the `out_idle` ends whose next attempt is a `net_fail`, and compare their dark with the others' (D4).
  - Split cam1's ends in that spell by why: `tmo`, `EHOSTUNREACH` and other `net_fail` errnos against `fin` and
    `rst` (§1, D15).
  - Split cam2's pre-publish ends by why and by W-34's `st` step.

No step needs him: nothing here needs his eyes, ears, voice or fingerprint. S7 needs his go, which is not an
acceptance step.

## 10. Decisions record

- **D1. End the session once no byte has reached ffmpeg for 15 s, after the first IDR.**
  *Why:*
  - go2rtc 1.9.14 drops a publisher after 15 s with nothing to read, and the old helper cannot publish again (§2).
  - From then on, keeping the camera session only adds dark: about 108 s became about 78 s on the laptop with D1
    itself (§3). On the hub, the estimate is 3-4 minutes down to about 80 s.
  - The rule never ends a session that go2rtc would keep, because ffmpeg cannot send anything before we write it.
  - (rev 2) With audio off it replaces `no_video`, which then cannot fire first (§5.1); two existing tests move (§8).
- **D2. Base the rule on bytes written, not on video, and keep NO_VIDEO_S at 20.**
  *Why:* with audio on, audio keeps the publish alive through a picture gap (ffmpeg flushes it within 0.5 s, n1). A
  video-only rule at 15 s would:
  - cost logins for gaps that go2rtc survives;
  - fail rev 13's S2fv19;
  - move rev 13's `VIDEO_STEP_MAX_S = NO_VIDEO_S + 2` (§4, option 2 for (A)).
  (rev 2) So `no_video` stays the picture-gap end with audio on, and `out_idle` is the end with audio off. The review
  showed both on the laptop.
- **D3. Record it as `session_end` with why `out_idle`.**
  *Why:*
  - The cause is upstream: the camera sent no video. That is the same as `no_video`, so the end keeps the
    camera-side event.
  - The why names the watchdog that fired.
  - The policy already treats every end after published alike, so no policy change follows.
- **D4. (rev 2) An earlier end is a trade under the unchanged ladder, not a free gain.**
  *Why:*
  - The ceiling and the 60 s spacing count `attempt` records, not logins (`policy.decide`). An attempt that ends
    `net_fail` uses a slot of the 3 an hour just as a login does.
  - D1 moves the next attempt from about 160-250 s after the gap (hub estimate) to about 75 s after it. When a
    15-20 s gap is the start of a longer drop, that attempt can land while the camera is still gone. It then costs an
    attempt, and climbs the ladder to a 300 s rung instead of 60 s (`LADDER_S = (60, 300, 900)`). Today's linger
    writes no record while it lasts, so it spends no attempt: after each of cam1's 37 `output_end stall` ends, the
    next attempt logged in, 37 of 37 times. But 10 of cam1's 15 `net_fail` ends came one 60 s rung after a plain
    `session_end`, so cam1 does stay gone that long after some ends.
  - The trade is taken: each 15-20 s gap that is only a gap is dark for 2-3 minutes less; the gap that turns into a
    drop may cost one attempt and a longer rung. How often each happens is unknown, since the hub never had
    `out_idle`. S8 counts the `out_idle` ends whose next attempt is a `net_fail` and compares their dark with the
    others'.
- **D5. A why from the deepest recognized exception in the chain, on `session_end`, `net_fail` and
  `protocol_fail`. Whys for keepalive failure (`ka`) and for the end of the iterator (`eof`). No why on `auth_fail`,
  `stop` or `start_timeout`.**
  *Why:*
  - The library wraps every read failure in the same top error. Only the root of the chain tells FIN, RST and
    silence apart (findings §6).
  - On net_fail, the errno turns finding 3's inference (the camera left Wi-Fi, so connect fails with EHOSTUNREACH)
    into a record, and S8's split shows which side ended each session.
  - protocol_fail comes from the same except branch, so including it costs nothing more.
  - auth_fail latches and needs nothing more.
  - `stop` and `start_timeout` keep W-27's rule: a SIGTERM's end carries no why (D13 is the one exception).
- **D6. Plug system-observe into the frigate app only; accept its read-only extras, and Frigate's publishing of
  matching host processes, with S7's check.**
  *Why:*
  - It is the smallest change that removes the flood, which was about 92 % of the hub's journal in a spell window.
  - It grants exactly the two denied accesses, and its extras are read-only (§6).
  - (rev 2) Frigate then puts matching host processes, with their command lines, into `/api/stats` and MQTT `stats`
    (§6). On the hub that list is expected to be short; S7 names it, and if a host process outside the snap shows
    up, he chooses between the plug and the fallback (option 2 for (C)). Patching upstream Frigate in three places
    would cost more, and for longer, so it is the fallback, not the first choice.
- **D7. Connect it by hand on the hub, as a hub change with his go by name; make no store auto-connect request now.**
  *Why:*
  - The hub's install is `--dangerous`, where only a manual connect works.
  - (rev 2) A connect changes the hub, which needs his own go. The card's bare «go» of 12-13 does not show what it
    covered, so the deploy ask names the connect too.
  - (rev 2) The order is deploy, connect, probe, because the probe's V5 fails until the plug is connected (§5.3).
  - snapd is expected to keep that connection across revisions; S7 checks it.
  - A store grant matters only once the snap ships through the store. If the store refuses it then, option 2 for
    (C) in §4 is the fallback.
- **D8. The W-33 ladder and ceiling stay as they are.**
  *Why:*
  - The ceiling is his rollback, and the ladder is W-33's design.
  - After D1, the ladder's 60 s rung is most of the remaining dark after a gap (§3), and under the ceiling the
    ceiling's wait is most of a spell's dark (§1). Changing either is his call, on a W-33 item (F1), not part of
    this fix.
- **D9. (rev 2) Build on main now: origin/main a4c83ef, or origin/main as it is when the build starts.**
  *Why:*
  - W-25 rev 13 is paused (d6e23c2) with its fix wave unfinished. Waiting for it would hold W-37 for an unknown
    time, and he asked for the camera first.
  - The overlap is small and known: `constants.py` (an adjacent line), `main.py` and `output.py` (no shared hunk),
    `tests/ezviz/fakecam.py` (both add an argument and an option), and `tests/hub/ezviz-ledger.test.sh` (rev 13's
    `aud` part, W-37's two fixture lines). Rev 13's worker takes W-37 in with main and knows what to expect (§8).
  - D2's audio-on claim is tested on this branch (S4); only S2fv19 needs rev 13, so it is owed by rev 13 (§8).
- **D10. Nothing new for cam2's start failures.**
  *Why:*
  - W-34's 60 s budget and its logout already address what is known (§7).
  - The rest, 32 read failures, needs W-34's `st` and D5's why from the hub before a design can choose between H1
    and H2.
- **D11. (new) `cause()` never raises; an errno with no name gives `other`; the call site guards it too.**
  *Why:*
  - `cause()` runs inside `run()`'s `except Exception` branch. An exception there would leave `run()`, and `main()`
    catches only `gate.Refused` and `signals.Terminating` around it: no end record (the next decision writes a
    synthetic `unknown_end`, D21), no logout (W-34 D9), ffmpeg left to pdeathsig, and Python's default hook would
    print the whole chain, messages included, into go2rtc's log. Today the helper prints only the class name, on
    purpose; a traceback is the one way a library message could reach the journal.
  - `errno.errorcode[n]` raises `KeyError` for an unnamed errno. `other` keeps the set closed (a raw `E<n>` would
    open it for no gain; the class word `other` is enough to ask for more).
  - Two guards (inside and at the call site) because the call site also covers a future edit of `cause()`.
- W-38 D10 (2026-12-21): an errno with no name no longer stops the walk; the link is skipped, and `other` comes only when no link is recognized.
- **D12. (new) `cause()` walks the chain as Python displays it, not with `_chain`.**
  *Why:* `_chain` follows `__context__` even when the library suppressed it (`from None`), so "deepest wins" could
  pick an exception the library had handled. The library's media read path chains with explicit `from err`
  (§5.2), so the display rule reaches the roots that matter. `_chain` stays as it is for `classify`.
- **D13. (new) A SIGTERM's `net_fail` in P1 keeps the cause that run() classified.**
  *Why:* `_term` maps any non-auth end in P1 to `net_fail`. When run() had classified `net_fail` itself, that is
  the same event, and the cause is a fact about the failed connect, not about the SIGTERM. (A P1 `protocol_fail`
  turned into `net_fail` gets no why: `_why` checks the event.) In P2 and P3 the SIGTERM's event
  (`start_timeout`, `stop`) differs from run()'s, so `_why` gives none, as W-27 wants. One test pins the P1 case.
- **D14. (new) W-37's new tests go in new files; only the two moved tests edit existing ones.**
  *Why:* rev 13 rewrites `test_output.py`, `test_fakecam.py` and `test_helper_w25.py`. New files keep the merge
  with rev 13 to the five files of D9.
- **D15. (new; rev 2b wording) W-37 makes each drop cheaper and visible; it does not stop the drops, whose cause is
  not yet proven.**
  *Why:* §1's reading: the evidence points at our own session route (how the helper, and the library under it,
  holds a LAN session), not at the Wi-Fi or the cameras; that is not proven. W-37's part is to stop our own share of
  the dark (A), and to record the cause (B), so that S8 shows which side ended each session. The follow-up is a spike
  after (B) has a day of data on the hub, comparing our session handling with the app's (§11).

## 11. Out of scope

- **The drops themselves.** W-37 makes each one cheaper and visible. The evidence in §1 now points at our own
  session route, not the Wi-Fi or the cameras (not proven).
- **A follow-up spike, a separate step after (B) has a day of data on the hub:** compare how the helper and
  pyEzvizApi hold a LAN session (login, the plan's sockets, keepalives, reads) with how the EZVIZ app holds its
  port-8000 live view, using (B)'s whys to pick where to look. Not in W-37; the controller files it.
- RTSP (Q1).
- Camera or Wi-Fi settings (his).
- The W-33 ceiling and ladder (D8, F1).
- Patches to go2rtc (§4, option 3 for (A)).
- A store auto-connect request (D7).
- **The latch's cost, a separate wish for the controller to file.** cam2's one `auth_fail` on 12-13 latched it, and
  it stayed dark about 28 h with nothing telling him. That refusal took 15.3 s, against a 0.94 s median login (of
  195), and the unlatch on 12-15, with the same code, logged in at once and published 12 s later: a slow or busy
  camera, not a wrong code. The helper cannot tell the two apart (`camera.py:205`: "a wrong code and a lockout read
  the same"). Two remedies, both changing the lockout protection, which is his trade: a delayed single retry before
  latching for good (for example one more login after 30 minutes, latching on a second refusal), and a visible
  alert when a camera latches. They change policy and latch code that W-37 does not touch.
- **A hub-health alert, a note for the same separate wish.** Frigate crash-looped for about 41 h after the Coral
  vanished at a hub reset on 12-16 (3,129 restarts), and nothing told him. It is not a camera drop. With the latch
  alert, both are "the hub went dark and he did not know". (C) helps a little: a journal that is 92 % denials
  rotates out the lines that would explain such a crash.

## 12. Change log

**rev 2b (2026-12-18), wording only (plan review S-R1):** D15 now says W-37 makes each drop cheaper and visible
and does not stop the drops, whose cause is not yet proven, with §1's reading as its why and §11's follow-up spike;
D5's clause says S8's split shows which side ended each session. No D's effect on any task changed.

**rev 2a (2026-12-17), facts and reading only, no D changed:** §1 takes his UniFi reads (R3) for both cameras
(cam1 -76 to -82 dBm, 3 disconnects and 3 of 28 ends coinciding in the 24 h to 12-17 21:20Z; cam2 -49 to -51 dBm, 2
disconnects in 30 days, about a third of attempts publish every day while connected), his app LAN view and cloud
point, and now says the evidence points at our own session route, not the Wi-Fi or the cameras (not proven); §11
names the follow-up spike that compares our session handling with the app's after (B) has a day of data.

**rev 2 (2026-12-17), from the review of rev 1 (b46dcdf):**
- C1: §5.1 and D1/D2 say `out_idle` replaces `no_video` with audio off; §8 moves W-27 test 3 and the S1 matrix row,
  adds an audio-on `no_video` row; S8 expects `session_end+no_video` to vanish.
- C2: D4 restated as a trade (an earlier attempt can land in a drop: one attempt and a 300 s rung); S8 counts it.
- C3: D11 — `cause()` never raises, an unnamed errno gives `other`, the call site guards it; §8 and S2 test it.
- C4: §6 names what Frigate publishes of host processes and the omitted read-only grants; D6 accepts it with S7's
  `/api/stats` read and his choice if a host process shows up.
- C5: D7, §5.3 and S7: the connect is a hub change needing his go by name (the card does not show what the 12-13
  «go» covered, so the deploy ask names it); order deploy, connect, probe; S7 reads the hub's generated profile
  first.
- C6: S7 counts DENIED lines by profile, operation and mask before and after, and judges each covered class alone.
- C7: §1 says plainly W-37 shortens the dark and records causes but does not make cam1 drop less; the evidence and
  its gaps; the fix is his (signal at the terrace camera; a cable if it has a port, not checked); the ceiling's
  wait is most of a spell's dark; S8 splits the first spell by why; D15.
- C8: §11 names the latch's 28 h cost and the two remedies as a separate wish; not in W-37.
- C9: D9 is "build on main now", naming the five shared files; S4 tests the audio-on guard on this branch; S2fv19 is
  owed by rev 13; D14 keeps W-37's new tests in new files.
- n1: §4 option 2 and D2 use the helper's `-max_interleave_delta 500000` (0.5 s), not ffmpeg's 10 s default.
- n2: D12 — `cause()` follows Python's display rule (no suppressed context); a test pins it; the three fake-camera
  e2e cases stay as the guard.
- n3: D13 — a SIGTERM's P1 `net_fail` keeps run()'s cause; `start_timeout` and `stop` carry none; one test.
- n4: §5.1 and S8 say the end can lag by the trickle's interval on the hub.
- n5: §5.1 says `out_idle` is a P3 end in practice; no P2 test.
- n6: §5.2 and S6: two fixture lines in `ezviz-ledger.test.sh`; the new whys go through the S1 privacy matrix (§8).
- n7: §11 notes the Frigate crash-loop alert, with the latch alert, as a separate wish.
- n8: S8 bounds the hub's dark after `out_idle`: about 80 s, at most about 150 s unless the ceiling's wait falls in
  between.
