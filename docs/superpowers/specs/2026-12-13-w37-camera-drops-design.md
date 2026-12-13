# W-37: shorter dark time after a video gap, the end cause on the ledger, and no AppArmor flood (design)

Status: rev 1, 2026-12-13. Class: **bounded** (two small helper changes, one plug, and a coverage note).

Basis:
- The findings: `docs/w37-findings.md` (6d1c84f), on this branch.
- The card:
  - decision 1 (Q1) «Keep RTSP off and fix our connection»;
  - decision 3 (Q3) «I haven't seen any disconnects or broken streams»;
  - priority: next;
  - the controller's brief r21 (the four items below and the scope limits).
- The laptop proof in §3, run 2026-12-13 for this design.

Base: main a4c83ef (W-25 rev 9 and W-34 merged). Versions: library pyEzvizApi 2.0.0, go2rtc 1.9.14 (b5948cf), and
the snap's ffmpeg.

W-25 rev 13 is in build on `feat/w25-rev13` (adaf3b8). It changes `constants.py`, `main.py` and `output.py`, which
this design touches too, so the build waits for it (D9).

Names here are cam1 (the terrace camera) and cam2 (the porch camera) only. No address, serial, login or stream path
appears in this file.

## 1. Problem

He has not seen a disconnect or a broken stream himself (Q3). Still, the hub's records show both cameras dark more
often than they should be, and part of that is ours.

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
    controller's R1 read).
- **(D) cam2's 34 % publish rate.**
  - In 12-12 11:30Z to 12-13 15:47Z, 26 of cam2's 77 starts published.
  - §7 says what W-34, merged but not yet deployed, already does about it, and what is left.
  - Nothing new is designed for it here.

**Scope, fixed by him and the controller:**
- RTSP stays off (Q1).
- No camera or Wi-Fi changes; those are his.
- The W-33 ceiling stays at 3 logins an hour (his rollback).
- The W-33 ladder is not changed either (D8).

**Not ours to fix: the evening spells themselves.** cam1 drops off the network: its net_fail ends take 3.5-3.7 s,
which is the time Linux takes to give up on ARP. Meanwhile cam2, on the same hub link, keeps streaming (findings
§1-§3). That puts the fault on the camera's side.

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

## 3. The laptop proof (2026-12-13)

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

**Why the hub's gain is larger.**
- On the laptop, ffmpeg refilled the dead socket about 5 s after the gap.
- On the hub, the time from go2rtc's timeout to the stall is 68-150 s (median about 100 s). The camera's stream
  fills the buffers more slowly than the test clip.
- By then go2rtc has used its 20 quick tries. Its next try can come up to 60 s after the ladder opens.
- **On the hub, the fix should cut the dark after a 15-20 s gap from about 3-4 minutes to about 80 s.** That is an
  estimate from the hub's timings; S8 in §9 measures it.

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
   - With audio on (W-25), audio keeps ffmpeg's publish alive through a picture gap; ffmpeg's interleaver holds
     audio back for at most 10 s (its default `max_interleave_delta`).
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
   the two denied accesses, plus more that is all read-only (§6).
2. **Patch Frigate's three scan sites to look only at its own children.** Rejected for now.
   - The grants would be narrower.
   - But it diverges from upstream 0.18.2 in three places that we would then carry.
   - It is the fallback if the store refuses the plug (D7).
3. **Silence the denials.** Not possible: a strict snap cannot add `audit deny` rules (findings §8).

(B) and (D) each have one sensible shape; §5.2 and §7 give them.

## 5. Design

### 5.1 (A) The output-idle watchdog

- **New constant.** `constants.py` gets `OUT_IDLE_S = 15`, commented as go2rtc 1.9.14's read deadline for a
  publishing client (`pkg/rtsp/conn.go`, ModePassiveProducer). `NO_VIDEO_S` stays 20 and `VIDEO_STEP_MAX_S` is not
  touched (D2).
- **Tracking the last write.**
  - `output.Output` keeps `last_write`: the monotonic time at which ffmpeg's stdin last accepted a byte.
  - `_write` sets it after each accepted chunk, so video and audio bytes both count.
  - It is None until the first write.
- **The check.** `main.Helper.run` runs it in the existing once-a-second block, after the keepalive check and
  **before** the no_video check:
  - It applies once the first IDR has been written (`out.first_idr_at is not None`), so in P2 after the first IDR
    and in P3.
  - If `now - out.last_write >= OUT_IDLE_S`, it sets `self.why = ("session_end", "out_idle")` and ends the session
    through `_SessionEnd`.
- **The record and the wait.** The end is `session_end` with why `out_idle` (D3). The policy treats it like every
  other end after published: a 60 s ladder rung, then the next login (`policy._effect`, unchanged).
- **A fully silent camera is unchanged.** The block runs only while packets arrive. If the camera goes silent, the
  10 s socket timeout ends the session first, as today.

### 5.2 (B) The end cause on the ledger

- **A new function, `camera.cause(exc) -> str`.** It walks `_chain(exc)` and returns the value for the **deepest**
  link it recognizes:

  | deepest recognized link | why |
  |---|---|
  | `EzvizLocalSdkStreamClosed` (the camera closed: FIN) | `fin` |
  | `TimeoutError` without an errno (a socket silent for 10 s) | `tmo` |
  | `ConnectionResetError` (RST) | `rst` |
  | any other `OSError` with an errno | its `errno.errorcode` name, e.g. `EHOSTUNREACH`, `EPIPE` |
  | `DeviceException` with no OSError beneath it | `dev` |
  | nothing recognized | `other` |

  The values are a closed set plus errno names. None of them holds an address, serial, login or message text.
- **Where it is called.** In `main.Helper.run`'s `except Exception` branch, which sets
  `self.why = (cls, camera.cause(e))` for `cls` in `net_fail`, `session_end` and `protocol_fail`. It does not do
  this for `auth_fail` (D5).
  - `end()` already writes `why` when `self.why[0]` matches the end.
  - `gate.say` already prints `"<ev> <why>"` on stderr.
- **The two other `session_end` paths get a why too.**
  - Keepalive failure gets `ka`.
  - The end of the library's packet iterator gets `eof`.
  - With these, every `session_end` record carries a why.
- **Docs and tools.**
  - The docstring in `ledger.py` changes from "why on an end a watchdog chose (W-27 D5)" to "why on an end a
    watchdog chose, or the end's cause (W-37)".
  - `tests/hub/ezviz-ledger.sh` already counts `ev+why` for any string why (W-27 D8). Its `ends=` line will show
    entries like `session_end+tmo:…` and `net_fail+EHOSTUNREACH:…` with no change.
- **A SIGTERM still leaves no why.** A SIGTERM turns the end into `stop`, which carries no why: `_why` checks the
  event. W-27's two tests for this stay as they are.

### 5.3 (C) The system-observe plug

- **The plug.** In `snap/snapcraft.yaml`, `apps.frigate.plugs` gains `system-observe`. No other app gets it.
  - The denials all come from `snap.frigate.frigate` (findings §8).
  - In m7c's counts they came from the comms `frigate.recordi` and `python3.11`.
- **The README.** Its connect list gains `sudo snap connect frigate:system-observe`, with one line on why it is
  there.
- **The tests that pin the plug list.**
  - `tests/m9-packaging.test.sh:140` pins the frigate app's exact plug list ("no new plugs", D24). The pin moves to
    the new list, and the check's label says that W-37 added one.
  - `tests/hub/probe.sh:83` (V5, plugs connected) adds `system-observe`, and `tests/hub/probe.test.sh` adds its
    fixture line. The hub probe then fails if the plug is not connected.
- **Connecting on the hub.**
  - The hub runs a `--dangerous` install, so nothing connects the plug automatically. The base declaration has
    `deny-auto-connection: true` for system-observe (`snap debug get-base-declaration`, snapd 2.78).
  - The controller connects it once by hand at deploy (S7).
  - snapd is expected to keep a manual connection across later revisions while the plug exists. S7 checks this
    after the following deploy.
- **The store.** A store install would need a store auto-connect grant. That is a separate request to the store and
  is not made here (D7).

## 6. What system-observe grants beyond the need

snapd 2.78's policy for the plug, as read from a generated profile on this laptop:

| grant | needed? |
|---|---|
| `ptrace (read)` on any process | **yes**: psutil's `name()` and `cpu_percent()` (the denials) |
| `@{PROC}/*/{,task/*/}{cmdline,stat,statm,status,comm,io,…} r` | **yes**: cmdline is the other denial, and psutil reads the rest |
| `/proc/{cgroups,modules,stat,vmstat,diskstats,…} r`, and a few `/proc/sys/kernel/*` | no; read-only system counters |
| `/proc/kallsyms r` | no; it shows zero addresses without `capability syslog` (Ubuntu's default `kptr_restrict=1`), and the plug does not grant that capability |
| `/boot/config*`, `/proc/config.gz` r | no; read-only |
| `/sys/fs/{btrfs,ext4}/**`, ZFS kstat r | no; read-only |
| D-Bus `Get`/`GetAll` on hostname1 and on systemd1 units; `ListNames`, `GetMachineId`, `GetUnit`/`ListUnits` | no; read-only queries |

**Nothing here grants write access, `ptrace (trace)`, or another process's memory or environment.** The extras are
read-only views of the system. They go to an app that already runs as root inside its snap and is the snap's main
service. We accept them in return for the plug's small size (D6). If they are judged too much, option 2 for (C) in
§4 is the fallback.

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

- **Build after W-25 rev 13 merges** (D9). Rev 13 changes `constants.py`, `main.py` and `output.py`. This design
  adds to those same files: a constant, a few lines in `run()`'s except branch and once-a-second check, and one
  attribute in `Output._write`.
- **Unit tests for (A), written first (TDD), in `tests/ezviz`, with the fake ffmpeg:**
  - With no write for 15 s after the first IDR, the session ends `session_end` why `out_idle` between 15 and 17 s.
  - 14 s without a write does not end it.
  - Audio-only writes keep it alive.
  - Before the first IDR it never fires.
  - Mutants: the threshold at 20; the check running before the first IDR; `last_write` set by video writes only.
- **Unit and fake-camera tests for (B), written first (TDD), in `tests/ezviz`:**
  - `camera.cause` on chains built like the library's gives fin, rst, tmo, `EHOSTUNREACH`, `dev` and `other`.
  - The deepest link wins: `[PyEzvizError, DeviceException, TimeoutError]` gives `tmo`, not `dev`.
  - End to end with the fake camera, the three spike cases give `fin`, `rst` and `tmo` on the ledger. The cases are
    `close_after_s` (FIN), an RST close, and `stall_after_s`.
  - Keepalive failure gives `ka`, and the end of the iterator gives `eof`.
  - Mutants: the shallowest link wins; no why on `net_fail`.
- **A new laptop e2e scenario in `serve-ezviz.test.sh`:**
  - The fake camera gets a `--video-gap AT:LEN` option for the audio-off path. Rev 13's `--video-loss` exists only
    in its audio-on sender.
  - Run a 17 s gap. Expect one `i/o timeout`; the helper's end within 2 s of it, with why `out_idle`; exactly one
    more login; and bytes flowing again within 90 s of the end (the ladder's 60 s plus 30 s).
  - Its mutant (`OUT_IDLE_S` = 20) shows the `output_end stall` path of §3.
- **Rev 13's audio e2e case S2fv19** (a 19 s picture gap with audio) must stay green, with no `out_idle` end and no
  extra login.

## 9. Acceptance steps

- **S1** Agent: the unit tests for (A) pass, and each mutant from §8 is killed.
- **S2** Agent: the unit and fake-camera tests for (B) pass: fin, rst, tmo, an errno name, dev, other, ka, eof, and
  deepest-wins. `stop` carries no why. Each mutant is killed.
- **S3** Agent: the laptop e2e with a 17 s gap shows `session_end` why `out_idle` within 2 s of go2rtc's timeout, one
  more login, and bytes again within 90 s of the end. The mutant shows `output_end stall`.
- **S4** Agent: W-25 rev 13's `serve-ezviz-audio.test.sh` case S2fv19 is green on the build branch, with no
  `out_idle` end.
- **S5** Agent: `tests/m9-packaging.test.sh` passes with the new plug list, and `tests/hub/probe.test.sh` passes with
  the V5 line naming system-observe.
- **S6** Agent: the whole suites are green on the branch (`tests/ezviz`, `serve-ezviz.test.sh`,
  `serve-ezviz-audio.test.sh`, and the packaging and hub-probe tests), and the canary grep finds 0 hits in every
  changed doc.
- **S7** Agent (the controller, on the hub, after his deploy go):
  - Run `snap connect frigate:system-observe`; `snap connections frigate` shows it connected.
  - Count the journal lines with `apparmor="DENIED"` and `profile="snap.frigate.frigate"` for one hour before and
    one hour after. The ptrace and cmdline classes fall to 0 or near it, and the audit share of the journal falls
    from about 92 %.
  - Frigate's System page still shows its process stats.
  - After the next deploy, the connection is still there.
- **S8** Agent (the controller, on the hub, a week after the deploy or after the next evening spell):
  - Count ledger ends by `ev+why` for both cameras. Every `session_end` carries a why.
  - No `output_end stall` follows a go2rtc `i/o timeout` within 150 s.
  - For each `out_idle` end, measure the time from go2rtc's timeout to the next published. That is the hub's dark
    figure, to compare with §3's estimate.
  - Split cam2's pre-publish ends by why and by W-34's `st` step.

No step needs him: nothing here needs his eyes, ears, voice or fingerprint.

## 10. Decisions record

- **D1. End the session once no byte has reached ffmpeg for 15 s, after the first IDR.**
  *Why:*
  - go2rtc 1.9.14 drops a publisher after 15 s with nothing to read, and the old helper cannot publish again (§2).
  - From then on, keeping the camera session only adds dark: 107 s became 77 s on the laptop. On the hub, the
    estimate is 3-4 minutes down to about 80 s (§3).
  - The rule never ends a session that go2rtc would keep, because ffmpeg cannot send anything before we write it.
- **D2. Base the rule on bytes written, not on video, and keep NO_VIDEO_S at 20.**
  *Why:* with audio on, audio keeps the publish alive through a picture gap. A video-only rule at 15 s would:
  - cost logins for gaps that go2rtc survives;
  - fail rev 13's S2fv19;
  - move rev 13's `VIDEO_STEP_MAX_S = NO_VIDEO_S + 2` (§4, option 2 for (A)).
- **D3. Record it as `session_end` with why `out_idle`.**
  *Why:*
  - The cause is upstream: the camera sent no video. That is the same as `no_video`, so the end keeps the
    camera-side event.
  - The why names the watchdog that fired.
  - The policy already treats every end after published alike, so no policy change follows.
- **D4. No added login cost under the ceiling of 3 logins an hour.**
  *Why:*
  - Once go2rtc has dropped the publish, a new login is needed either way (§2). D1 only spends it sooner: both runs
    in §3 used one login per gap.
  - When the ceiling binds, the hour's three logins come earlier, and the viewing time they buy is the same.
  - Outside a spell, each gap is dark for about 2-3 minutes less.
- **D5. A why from the deepest exception in the chain, on `session_end`, `net_fail` and `protocol_fail`. Whys for
  keepalive failure (`ka`) and for the end of the iterator (`eof`). No why on `auth_fail` or `stop`.**
  *Why:*
  - The library wraps every read failure in the same top error. Only the root of the chain tells FIN, RST and
    silence apart (findings §6).
  - On net_fail, the errno turns finding 3's inference (the camera left Wi-Fi, so connect fails with EHOSTUNREACH)
    into a record.
  - protocol_fail comes from the same except branch, so including it costs nothing more.
  - auth_fail latches and needs nothing more.
  - `stop` keeps W-27's rule.
- **D6. Plug system-observe into the frigate app only, and accept its read-only extras.**
  *Why:*
  - It is the smallest change that removes the flood, which was about 92 % of the hub's journal in a spell window.
  - It grants exactly the two denied accesses, and its extras are read-only (§6).
  - Patching upstream Frigate in three places would cost more, and for longer.
- **D7. Connect it by hand on the hub; make no store auto-connect request now.**
  *Why:*
  - The hub's install is `--dangerous`, where only a manual connect works.
  - snapd is expected to keep that connection across revisions; S7 checks it.
  - A store grant matters only once the snap ships through the store. If the store refuses it then, option 2 for
    (C) in §4 is the fallback.
- **D8. The W-33 ladder and ceiling stay as they are.**
  *Why:*
  - The ceiling is his rollback, and the ladder is W-33's design.
  - After D1, the ladder's 60 s rung is most of the remaining dark (§3). Changing it is his call, on a W-33 item,
    not part of this fix.
- **D9. Build after W-25 rev 13 merges, on main as it is then.**
  *Why:*
  - Rev 13 changes the same three helper files. Building after it avoids a merge in the middle of the build.
  - S4 then runs rev 13's own S2fv19 against D2.
- **D10. Nothing new for cam2's start failures.**
  *Why:*
  - W-34's 60 s budget and its logout already address what is known (§7).
  - The rest, 32 read failures, needs W-34's `st` and D5's why from the hub before a design can choose between H1
    and H2.

## 11. Out of scope

- RTSP (Q1).
- Camera or Wi-Fi settings (his).
- The W-33 ceiling and ladder (D8).
- Patches to go2rtc (§4, option 3 for (A)).
- The hub's evening spells themselves (§1).
- A store auto-connect request (D7).
