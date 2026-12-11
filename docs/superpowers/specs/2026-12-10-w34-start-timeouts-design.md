# W-34: start timings on the ledger, a 60 s start budget, and a clean logout (design)

Status: rev 3, 2026-12-10. Class: **bounded**.

Basis:
- The findings: `docs/w34-start-timeout-findings.md` (aa680ba; its line citations are corrected in rev 2, see §8).
- His pick on the card (decision 1): options 1 and 3, «Record step timings and allow 60 seconds per start. Also add a
  clean logout.»

Base: main f9d19b2 with W-33 (login limits) merged; its ledger, policy, limits and generator code is what this
changes. Library: pyEzvizApi 2.0.0 (pinned in `spike/ezviz/requirements.txt`). go2rtc: 1.9.14 (b5948cf). Names in
this document are cam1 and cam2 only.

Revision 2 is the fix wave for the spec review of rev 1 (card W-34 A2, `review/w34-spec` c709a2e, verdict revise).
Each change is marked *(rev 2, Rn/Sn/Nn)*, and §8 logs every finding and what was done with it. Revision 3 takes
the re-check's small text fixes (card W-34 A3, `review/w34-spec` edfd100, verdict approve_with_changes), marked
*(rev 3, …)*.

## 1. Problem

The findings show that **the camera, not the request, decides whether a start delivers.** cam2's login took ≤ 1.5 s
in 11 starts, and all 11 published. It took ≥ 2.5 s in 18 starts, and only 4 of those published. Some slow starts
are alive but late (published 8.8-11.1 s after `login_ok`), and go2rtc's fixed 30 s ends the others.

**Nothing records where a start spends its time.** The library's logging is silenced (W-23 N8), ffmpeg's stderr goes
to `/dev/null`, and go2rtc prints no helper stderr when its own start timeout fires.

Separately, **the helper never logs out.** The library's `close()` only shuts the sockets
(`streaming/local/session.py:993-1003`), so every session leaves a login on the camera until the camera expires it.

This wish does three things and nothing else:
- **(A)** It records each start's timeline on the end record.
- **(B)** It gives a start 60 s instead of 30 s.
- **(C)** It sends one clean logout when a session that logged in ends.

## 2. What happens today, from exec to publish (the timeline that A records)

Line numbers are on main f9d19b2 *(rev 2, N2: the rev 1 numbers for `camera.py`, `output.py` and `ledger.py` were
off; they had been read from concatenated listings)*.

| # | Point | Where | Observable in our code |
|---|---|---|---|
| 0 | `attempt` written | `gate.admit` (`main.py:179`) | yes: the time base |
| 1 | pyEzvizApi imported | `main.py:60` | yes |
| 2 | RSA-1024 key generated | `CameraSession.__enter__` → `prepare_startup()` (`camera.py:104`; library `session.py:1498-1501`) | yes |
| 3 | login socket connected | our `socket_factory`, call 1 (`camera.py:88-100`; the library passes our factory to the login client, `session.py:1503-1514`) | yes: connect start and duration; the local IP is read here *(rev 2, S3)* |
| 4 | login exchange; `login_session` set; plan rendered | library `session.py:1536-1560` (`login_session` at `:1545`, before the render) | as the gap 3 → 5 |
| 5 | plan step k connected, k = 0..9 (`control-0`…`control-5`, `control-111050`, `play-login`, `media`, `keyframe`) | factory calls 2..11. Call 2 first runs the `login_ok` hook: a ledger fsync and the ffmpeg spawn (`camera.py:94-98`, `main.py:39-47`) | yes: each call's start and connect duration |
| 6 | step k's send and response read | library `_run_socket_step` (`session.py:1019-1083`) | as the gap: call k+1's start − (call k's start + connect) |
| 7 | first media packet | `CameraSession.packets()` first yield (`camera.py:120`) *(rev 3, N11)* | yes |
| 8 | first IDR handed to ffmpeg | `Output.write_au` sets `_first_idr` (`output.py:100-101`) | yes |
| 9 | ffmpeg's push is up (go2rtc's wait ends) | ffmpeg writes its RTSP header, then its first packet | **only with D5** |
| 10 | `published` | first IDR + 5 s (`output.py:103-109`) | yes: already a record |

**A normal start makes 11 factory calls:** call 1 for the login socket, then calls 2-11 for the 10 plan steps
*(rev 2, R1)*. `tests/ezviz/test_fakecam.py:55-61` and `test_camera.py:133` pin `connects == 11`. More calls appear
only when the keepalive thread reconnects lazily during a long session.

## 3. Design

### A. The start timeline: one new key, `st`, on the helper's end record

- **The record.** The end record `end()` writes (`main.py:121-138`) gains one key, `"st"`, a JSON object. Every
  key in it is optional; an absent key means "not reached". The marks are integers: milliseconds since the
  session's `attempt`, on the monotonic clock.

  | key | meaning | value |
  |---|---|---|
  | `imp` | pyEzvizApi import finished | ms |
  | `rsa` | RSA key generation took | ms (a duration) |
  | `hk` | the `login_ok` hook took (the ledger fsync and the ffmpeg spawn, at call 2) *(rev 2, N3)* | ms (a duration) |
  | `c` | factory calls in order: call 1 is the login socket, calls 2-11 are plan steps 0-9, and call 12 is room for one lazy reconnect *(rev 2, R1)* | list of `[start_ms, connect_ms]`, at most 12 pairs; `connect_ms` is −1 if the connect raised. Call 2's `start_ms` is taken **after** the hook returns *(rev 2, N3)* |
  | `pk` | first media packet | ms |
  | `idr` | first IDR written to ffmpeg | ms |
  | `out` | ffmpeg's first progress block with `frame=` above 0 (D5) | ms |
  | `fx` | ffmpeg was seen exited before the end | ms |

  Example (a normal start, 11 pairs):
  `"st":{"imp":180,"rsa":240,"hk":35,"c":[[430,6],[995,5],[1010,4],…],"pk":1890,"idr":1920,"out":2510}`.

- **The bounds.**
  - Every value is clamped to the range 0-600000.
  - Factory calls after the 12th are dropped.
  - The serialized `st` is at most **384 bytes**. Measured with compact separators: every key at the clamp with 12
    pairs is 287 bytes, and a typical 11-pair start is about 165 bytes.

- **No host, serial, login, IP or key**, by construction. The object holds only the fixed keys above and integers,
  built from monotonic times alone. A test walks every value written in the fake-camera runs and checks the key
  set and the types. A grep over every ledger line and every stderr line of those runs finds no part of the fake
  camera's serial, host, port or code.

### B. 60 s start budget

- `STARTTIMEOUT_S = 60` is set in both places a test already keeps equal (`constants.py:20` and
  `go2rtc-config-gen.py:107`; the test is `test_go2rtc_config_gen.py:268-275`).
- The generator's existing branch (`go2rtc-config-gen.py:523-524`) then appends `#starttimeout=60` to each helper's
  exec line.
- The re-arm client timeout follows its formula: `2 × STARTTIMEOUT_S + 15 = 135 s` (`rearm.py:58`).

### C. Clean logout

- **Who sends it.** At the end of every session whose **login session was captured**, after the end record, the
  helper sends **one** `0x10100` logout frame on a **new** command-port connection *(rev 2, S3: the gate is the
  captured login, not the phase)*.
- **How it is built.** With the library's own template and client, exactly as the library's SD session does it
  (`streaming/local/sd_session.py:33-47`):
  - the frame: `HcNetSdkCommandPortControlTemplate(0x10100, b"").to_frame(session_id, auth_seed, key=challenge,
    local_ip)`;
  - the client: an `HcNetSdkCommandPortClient` built with the **default** socket factory *(rev 2, N4)*;
  - then `send_command_frame(deadline=…)` and one `read_tcp_frame(max_frame_bytes=4096, deadline=…)`.

  The camera's answer is accepted when `header.field_8 == 1`.
- **What it records.** The outcome goes on one small record after the end record:
  `{"t":…,"ev":"logout","dur":<s>,"res":"ok"|"nak"|"err"|"tmo"|"skip","sent":0|1,"a":<the session's attempt t>}`
  *(rev 2, S8: `sent`; N5: `a`)*.

## 4. Decisions

- **D1. The timeline goes on the end record as `st`, not in `why` and not in new records.**
  - *Why:* the end record exists for every session the helper ends itself, failures included, and a failure is what
    we need to read. `why` is a class word that `tests/hub/ezviz-ledger.sh:85-86` folds into its `ends=` counter
    (`output_end+stall`); timings there would explode that counter. Separate per-step records would mean 15 more
    fsyncs per start on the hub's SD card, and more lines for the trim.
  - *Readers:* `policy._split` reads only `ev` and `t` (`policy.py:24-38`); `ezviz-ledger.sh` reads `ev`, `t` and
    `why`; `ledger._valid` checks only `t` and `ev` (`ledger.py:25-28`). All three ignore an unknown key, and a test
    pins each one: a record with `st` gives the same decision, the same `ends=` line and the same validity as the
    same record without it.
  - *Synthetic ends* (D21, written by the next helper) carry no `st`: that helper never saw the session.

- **D2. What is timed, and how.** These are the marks of §3 A. All of them are taken in code we own, without
  patching the library:
  - `imp` around the import in `run()`.
  - `rsa` around `prepare_startup()` in `CameraSession.__enter__`.
  - `hk` around the `login_ok` hook at call 2.
  - `c` in our `socket_factory`, which the library already calls once per socket, in plan order. Each call appends
    `[start, connect]` under a lock; the keepalive thread can call the factory too. Call 2's `start` is taken after
    the hook *(rev 2, N3)*, so the `control-0` gap does not absorb the fsync and the spawn.
  - `pk` at the first yield of `packets()`.
  - `idr` from `Output.write_au`'s first IDR.
  - `out` and `fx` from D5.

  The per-step send/read time is the gap to the next call (§2 row 6). That needs no library hook, and the gap is
  the quantity the findings could not see.
  - *Why:* the findings' main gap is "which step stalls". `c` answers it for every step. `pk`, `idr` and `out` split
    the rest: no media, media but no IDR, or IDR but no push (H4). `rsa` splits the hub-side H3 out of the login
    delay.

- **D3. Building `st` can never cost the end record.** The object is assembled before the critical section, in a
  `try` that leaves `st` out on any exception. Inside the section it is only a dict lookup. Under SIGTERM the
  section's time grows by microseconds.
  - *Why:* the end record is the evidence (W-23 D22, T-END). A diagnostic must not be able to lose it.
  - *Mutation:* a builder that raises → the test that injects a bad mark still finds the end record, without `st`.

- **D4. The size bound is 384 bytes, values are clamped at 600000 ms, and there are at most 12 `c` pairs**
  *(rev 2, S5: the worst case is restated, measured and accepted)*.
  - *The worst case is not W-33's never-delivering camera.* It is a video loop that publishes and is stopped every
    minute, held to 60 sessions an hour by the spacing (W-33 spec `2026-12-09-hub-login-limits-design.md:134`, D6 at `:219`). The 7-day trim then keeps
    10,080 sessions.
  - *Measured on the laptop* with main's `ledger.parse`, on a synthetic ledger of 10,080 sessions
    (attempt, login_ok, published, stop):
    - without `st`: 1.81 MB, parsed in 0.085 s;
    - with every `st` at the clamp (275 bytes: rev 1's keys, before `hk`) and a `logout` record each: 5.46 MB, parsed in 0.186 s.

    A typical `st` (about 165 bytes) gives about 4 MB. The hub was not measured, because nothing runs there (reads
    only). If the hub's CPU is 5-8× slower (an estimate, not measured), that is about 1-1.5 s per parse.
  - *Accepted, because:*
    - only that runaway loop reaches it, and W-33 already counts the loop as a fault (18.3 % video up, `:134`);
    - the parse sits inside the start, which now has 60 s;
    - `check.py` and `ezviz-ledger.sh` are on-demand tools;
    - the trim bounds it.

    `st` is not dropped from published sessions, because their timings are the baseline the failures are read
    against (findings §2).
  - *The plan* repeats the measurement with the typical `st` and records it. If the laptop number exceeds 0.5 s at
    10,080 sessions, the plan stops and the controller decides.
  - *Why the clamp:* a camera that takes over 10 minutes to start has hit the 60 s budget long before, so the clamp
    loses nothing.

- **D5. ffmpeg's push time (`out`) comes from `-progress pipe:1 -nostats` on the helper's ffmpeg.**
  - *Where the options go:* after `-i pipe:0` and before `-c copy` *(rev 2, N8: `probe.py:287` reads the argument
    before `-i` as the input format, so that slot stays as it is)*.
  - *The reader:* a daemon thread drains the pipe to EOF. It notes the first block whose `frame=` is above 0, and it
    never raises: any exception ends its parsing, but it keeps reading until EOF, so the pipe never fills.
  - *`fx`* is taken when `poll()` first sees that ffmpeg has exited.
  - *Why:* go2rtc's wait ends when ffmpeg's RTSP request reaches it (`internal/exec/exec.go` L40-49, the `launch`
    debug line at L205-209, v1.9.14). ffmpeg sends that request in its header write, before its first packet.
    So "first progress block with `frame=` above 0" is the first point after the push that the helper can see
    without go2rtc's API, and without reading another process's `/proc`, which strict confinement may deny.
  - *Gate (plan Task 0, laptop):* with the snap's ffmpeg 8 and go2rtc 1.9.14 on loopback, a fake-camera start must
    show `out` no earlier than, and within 1.0 s after, go2rtc's debug `[exec] run rtsp launch=` line, in 3 of 3
    runs. W-23 D22 left `-progress` for `-c copy` **[UNVERIFIED]**. If the gate fails, the plan drops `out` and
    keeps `fx`, invents no other mark, tells the controller, and the spec is changed before the build goes on.
  - *Why a thread and not a poll in the packet loop:* the loop does not run while the camera is silent, which is
    exactly the case to record. An undrained pipe would block ffmpeg and turn into a W-27 output stall.

- **D6. `STARTTIMEOUT_S` becomes 60; the generator writes `#starttimeout=60`; the re-arm client timeout becomes
  135 s.**
  - *Why:*
    - His pick.
    - The late publishes show starts that are slow but alive.
    - go2rtc 1.9.14 honours `#starttimeout`: the default is 30 s; on a timeout it calls `cmd.Close()`, then sends the
      kill signal, and `killtimeout` is the wait (`exec.go` L95-116, L196-203; checked again by the review).
    - The generator already has the branch, and `rearm.py` already derives from the constant.
  - *Provenance:* `test_runtime.py::test_constants_match_findings` (`:40-55`) ties STARTTIMEOUT_S to W-23's
    `chosen:` line (`docs/w23-findings.md:386`, `starttimeout=30`). That line is gate GA's history and stays as
    written.
    - The test keeps the other three constants on the `chosen:` line and on the "gate GA" loop (`:51-55`).
      **STARTTIMEOUT_S leaves both**, and the test pins `STARTTIMEOUT_S == 60` with "W-34 D6" on its line
      *(rev 2, N7)*.
    - One note line goes under the `chosen:` line, saying that W-34 D6 superseded starttimeout. It must not begin
      with `chosen:`, because the test requires exactly one such line *(rev 2, N7)*.
  - *Mutations:*
    - the generator constant back to 30 → `test_starttimeout_constant_matches_helper` fails;
    - the exec line without `#starttimeout=60` → a generator test fails;
    - the re-arm timeout pinned at 75 → `test_rearm.py:168` fails at 135.

- **D7. What a dead start costs now, checked against W-33.** A start that never publishes ends at 60 s instead of
  30 s, as `start_timeout`: a P2 end, so a rung (`policy.py:56-58`, W-33 D2/D3).
  - *The pace:* the ladder waits are counted from the end, and the 60 s spacing from the earlier login (W-33 D4).
    - A camera that logs in and never delivers attempts at 0, 120, 480, 1440, 2400 and 3360 s: **6 in the first
      hour**. W-33 §4 counts the same 6 for its model, where the start ends at +35 s: 0, 95, 430, 1365, 2300 and
      3235 s.
    - It then attempts every 960 s, about **3.75 an hour, 92 in 24 h** (0, 120, 480, then 1440 + 960k). W-33's
      model gives every 935 s and 94 in 24 h.
    - So the 60 s budget does not add logins; it slightly lowers them.
    - *Checked:* main f9d19b2's `policy.decide`, at the default ceiling, driven for 24 h with a start that ends at
      +35 s and at +60 s. It gives exactly these first-hour times, and 94 and 92 attempts. The reviewer re-ran it
      with the same result.
  - *The darkness:* each dead start holds its slot 30 s longer. The camera is dark either way, so a viewer sees no
    difference.
  - *Unchanged:* the ceiling and the spacing (W-33 D4, D6), and the ladder's resets (D3b, idle 60 min).
  - *The re-arm:* one request in flight. Its 135 s timeout bounds a GET that hangs over one 60 s start plus its retry
    (W-23 D19's formula).
  - *Who else waits on a start:* consumers' own timeouts (Frigate's ffmpeg) retry as they do today. The producer is
    started by go2rtc's preload.
  - *Test:* a policy test with a never-publishing camera at 60 s starts checks the 6 attempt times above, and 92
    attempts in 24 h. *Mutation:* a rung counted from the attempt instead of the end changes the times.

- **D8. The logout is the library's own frame, `0x10100`, with no addend, sent on a new connection with the
  session's `session_id`, `auth_seed`, `challenge` and local IP. It is never a login.**
  - *Why the library's frame:*
    - `hcnetsdk/api.py:1170-1172`'s `hcnetsdk_logout_v30_request` is only the native SDK's argument shape
      (`HcNetSdkLogoutRequest.to_native_args_hint`, `protocol_types/sdk_requests.py:257-272`). It has no wire form.
    - The library's only wire logout is the SD session's `0x10100` frame (`sd_session.py:33-47`). It is acknowledged
      by `field_8 == 1`, and the library makes it a condition of normal completion ("normal completion requires an
      acknowledged logout", `sd_session.py:1-5`).
    - Using the same template and client keeps the frame's shape the library's, not ours.
  - *The addend* *(rev 2, S4)*. The template is built with neither `addend` nor `addend_delta`, exactly as
    `sd_session.py:33-39` builds it. `to_frame` then passes `addend=None` (`framing.py:398-411`), and the auth word
    uses the session word itself (`wire_crypto.py:153`). The live-view plan sends growing deltas: 0, 2, 4 and 5 on
    its steps (`session.py:415-500`), then keepalives from 10 in steps of 6 (`session.py:488-494`), which the helper's
    rendered plan extends to 4320 keepalives (W-23 `chosen: form=extend count=4320`).
    - *Why delta 0:* it is the library's only logout shape. A delta of our own would be invented.
    - *The risk:* a camera that expects the next delta after an hour of keepalives may refuse the frame. Then `res`
      is `nak`. D15 reports the session's length next to `res`, so a `nak` after a long session reads as "stale
      addend?", not as harm. The logout is harmless either way (D11).
  - *Where the values come from* *(rev 2, S3)*. All of them stay in memory only and are never written anywhere.
    - The three session values are read at the end from the outer stream's `login_session`, which `close()` does
      not drop (`session.py:1482`, `:1491-1496`).
    - The local IP is read at factory **call 1**, right after `create_connection` returns. That is the login socket,
      and the library closes it (`session.py:1543-1552`) before call 2.
  - *Never a login:* the logout path holds no password, calls no `login()`, and sends nothing but the one frame.
    - *Test:* the fake camera counts login exchanges and logouts. One session gives `logins_ok == 1` and
      `logouts == 1`.
    - *Mutations:* a logout path that logs in again → `logins_ok == 2` fails; no logout → `logouts == 0` fails.

- **D9. When it is sent: one logout for every session whose login session was captured, after the end record**
  *(rev 2, S3, N1)*.
  - *That covers:*
    - every P2 and P3 end: `start_timeout`, `stop` (a SIGTERM, go2rtc's start timeout, a restart), `session_end`
      (any `why`), `output_end` and `protocol_fail`;
    - **a P1 end with a live login**. A SIGTERM between `login()` returning (`session.py:1545`) and factory call 2
      ends as `net_fail` (E4), but the camera holds a login, so it is logged out too. The ledger classes stay as
      they are.
  - *Not sent:*
    - when no login session exists: `auth_fail`, a `net_fail` before the login returned, or a rejected login (which
      sets no session, so mutation 9 stays red);
    - for a session another helper classed by a synthetic record: that process is gone, and its values were never
      stored.

    `unknown_end` is not in the list: the helper never writes one; it is only synthetic (`policy.py:61, 72`).
    *(rev 2, N1)*
  - *Never retried:* at most one per session.
  - *Why after the record:* the record is the evidence and goes first (W-23 D17, R2-N3's order: camera sockets, then
    the record, then ffmpeg). The logout comes between the record and ffmpeg's close.
  - *Why the captured login and not the phase:* the findings' H2 is that unlogged sessions pile up on the camera. A
    login left without a logout because of a phase boundary would leave that question open.
  - *Order test* *(rev 2, N10):* every logged-in fake-camera end gives `[…, <end>, "logout"]`. *Mutation:* the
    logout and its record moved before the end record → the order test fails.

- **D10. The logout is bounded in time, so go2rtc's `killtimeout=5` still holds.**
  - *The bound:* `LOGOUT_S = 1.5` covers the connect, the send and the one read. The library client takes a
    `deadline=` on each of them (`hcnetsdk/api.py:4173-4178`, `:4254-4290`, `:4300-4306`).
    - When a SIGTERM's `alarm(ALARM_S = 4)` is armed, the budget is `min(LOGOUT_S, alarm_remaining − 1.5)`. The
      1.5 s keeps room for the logout record and for ffmpeg's kill and reap.
    - If the budget is under 0.25 s, the frame is not sent, and the record says `res:"skip"`.
    - ffmpeg's close wait is then recomputed from the time still left, by today's rule (`main.py:143-144`).
  - *Worst case after a SIGTERM:*
    1. the library's close, whose keepalive join is ≤ 2.0 s (`session.py:1001-1003`);
    2. the end record;
    3. the budgeted logout;
    4. the logout record;
    5. ffmpeg's kill;
    6. `os._exit`.

    All of it is inside the 4 s alarm, and the alarm is inside go2rtc's 5 s.
  - *Test* *(rev 2, S1)*: SIGTERM in P2 and in P3 with the fake camera silent on the logout, 20 runs each. Every
    run must show all of these:
    - the exit ≤ 4.5 s after the SIGTERM;
    - **exit status 0** (`EXIT_STOP`), not death by SIGALRM;
    - the end record present;
    - **a `logout` record present**, with `res` `tmo` or `skip`.

    *Mutation:* no budget (a 10 s read). The alarm then kills the helper at about 4.0 s, after the end record but
    before any logout record. So the exit-status and logout-record checks fail. The exit time alone would not fail,
    and the end record is still present.

- **D11. Failures of the logout are recorded and harmless.**
  - *The classes, in this order* *(rev 2, S2: a deadline is also a `PyEzvizError` and a timeout is also an
    `OSError`)*:
    1. `tmo`: `EzvizLocalSdkDeadlineExpired` (a `DeviceException`, so a `PyEzvizError`, `exceptions.py:84-90`), or
       a `TimeoutError` (an `OSError`);
    2. `err`: any other `OSError` (refused, reset) or `PyEzvizError`;
    3. `nak`: a reply with `field_8 != 1` (only the class word is stored, not the code);
    4. `ok`: `field_8 == 1`;
    5. `skip`: no budget (D10).

    There is one unit test per class.
  - *`sent`* *(rev 2, S8)*: 1 once `send_command_frame` has returned, else 0. In a slow spell (logins of
    2.5-17.4 s, findings §2), a 1.5 s logout will often be `tmo`. `sent:1` then says the camera got the whole frame
    and may still act on it, and `sent:0` says it did not. That is the difference H2 needs. It is still an integer.
  - *`a`* *(rev 2, N5)*: the session's `attempt` time. A `stop` end has ladder effect "none" (`policy.py:59-60`),
    so a new helper can be admitted while the old one is still logging out. The flock orders the writes, so the old
    `logout` record can land after the new session's `attempt`. Readers pair a logout with its session by `a`, never
    by adjacency.
  - *Writing it:* the record is written in its own `try`. A ledger I/O error there is swallowed, because the end
    record already stands. A dead socket or camera costs only the bound.
  - *Why harmless:* a logout the camera does not take is no worse than today's behaviour (no logout at all), and the
    record answers whether the camera honours `0x10100` on this live-view session.
  - *Readers:* `policy._split` ignores `logout`: it is neither `attempt`, `login_ok`, `published` nor an end, and an
    ended session ignores later rows. The D21 open-session check is unchanged. W-33's ceiling and spacing count only
    `attempt`. The trim keeps or drops the record by its `t`. A policy test pins all of this, including a `logout`
    that lands after the next `attempt`.

- **D12. `ezviz-ledger.sh` learns two things.**
  - `last=` skips `logout` records, so it still shows the session's end.
  - A new field, `logouts_since=ok:n,nak:n,err:n,tmo:n,skip:n` (or `-`), counts logouts since the window start.

  It does not print `st`. The agent reads `st` (and each logout's `res`, `sent` and `a`) with a short
  `python3 -I` filter that prints only those keys of end and logout records. The plan specifies the filter, run
  read-only through go-core's master.
  - *Why:* the tool's line is what the controller and the acceptance steps read, and a logout record must not hide
    the end. `st` is for diagnosis, read on demand.

- **D13. W-25 lands first; W-34 adapts to it and never duplicates K2.**
  - *Order:* W-25 (branch `feat/w25-camera-audio`, local) is in its build (Tasks 12c-14); W-34 is at its spec.
    W-34's build starts from main after W-25 merges. If W-25 is not on main by then, W-34 builds on main, and
    whichever merges second adapts its own code to main's shape.
  - *Where the two meet* (W-25's tree was read read-only at f163f2e; the review confirmed the list):
    - **`output.py`.** W-25 rewrites `child_argv` (adds `ANALYZE = ["-analyzeduration","500000"]`,
      `MUXDELAY = ["-muxdelay","0"]` and the audio inputs) and `Output.__init__`. W-34 adds only:
      - its `PROGRESS = ["-progress","pipe:1","-nostats"]` list, placed after the input (D5);
      - `stdout=PIPE` (W-25 keeps `DEVNULL`), with D5's reader;
      - the `idr` and `fx` marks.

      **K2 is W-25's.** W-34 adds no `-analyzeduration` and no `-muxdelay`; if W-25 were withdrawn, W-34 would not
      bring K2 with it. K1 (W-25 D19) is a test-side window and does not touch W-34.
    - **`main.py`.** W-25's `_append(ev, **extra)` and its end line (`gate.say(... + self._audio_end())`) stay. W-34
      adds `st` inside `end()`'s record, and the logout and its record between the record and ffmpeg's close. That is
      the same block W-25 edited; the logout goes after W-25's `gate.say` line.
    - **`constants.py`.** Both append; W-34 also changes `STARTTIMEOUT_S`.
    - **`go2rtc-config-gen.py`.** W-25 inserts `" audio"` before `#killsignal`. W-34 changes only `STARTTIMEOUT_S`, so
      the line becomes `…{output}[ audio]#killsignal=15#killtimeout=5#starttimeout=60`.
    - **`ezviz-ledger.sh` and its test.** W-25 appends `audio_last=` and `audio_since=`; W-34 appends
      `logouts_since=` after them and changes `last=`.
    - **`ledger.py`'s docstring.** W-25 lists `audio`; W-34 adds `st` and `logout`.
  - *S4's timing with K2 on main:* see D14's `--slow-steps-s 4.5` *(rev 2, N6)*.
  - *Why:* W-25 is further along and its gate results stand. Adapting the later code keeps every review valid.

- **D14. Tests without a camera.**
  - *The fake camera* (`tests/ezviz/fakecam.py`):
    - It answers `0x10100` from a known session with `field_8 = 1` and drops the session, and it counts `logouts`.
    - New knobs: `--logout-nak`, `--logout-silent` (hold the connection) and `--logout-close` (close at once).
    - New knob `--slow-steps-s S`: it sleeps S before each control reply, which makes a slow-but-alive start.
    - Today it answers any control frame from a known session with a bare header, `field_8 = 0` (`fakecam.py:313-325`).
      The `0x10100` branch must come before that, or every old run would record `nak` *(rev 2, S6)*.
  - *The fake ffmpeg* (`fakeffmpeg.py`): `FAKEFF_PROGRESS_AFTER_S` writes `progress=continue` blocks on stdout, with
    `frame=0` first and `frame=1` and up after the given time.
  - *Unit tests:*
    - the `st` builder: the keys, the clamp, the 12-pair cap, the 384-byte bound, and a missing mark left out. The
      clamp test **feeds values above 600000 and below 0** and checks the clamped values *(rev 2, S7)*;
    - the readers ignore `st` and `logout` (D1, D11);
    - the logout budget arithmetic (D10);
    - each logout class in D11's order (D11);
    - the constant, the generator line and the re-arm timeout (D6);
    - the D7 pace;
    - the rollback (D16).
  - *Fake-camera runs* (laptop, the helper in its snap-like layout as in W-23's S14/S15):
    - A normal start writes `st` with **11** `c` pairs *(rev 2, R1)*, `pk`, `idr` and `out`, then one `logout`
      with `ok` and `sent:1` at the stop.
    - `--slow-steps-s 4.5` gives `c` gaps of about 4.5 s and a push about 40 s in *(rev 2, N6: 3.5 s left only about
      2 s above 30 s once K2's 0.5 s probe is on main)*. The observable is go2rtc's `[exec] run rtsp launch=` line,
      not the helper's `published`.
    - **`--slow-steps-s 8`** ends at 60 s as `start_timeout`: the 8 steps before `media` alone take ≥ 64 s, each
      reply under the 10 s socket timeout. The record has fewer than 11 `c` pairs and no `pk`, and a `logout` record follows
      *(rev 3, S10)*.
    - `--no-media` ends as `session_end` about 10 s after the media step, with 11 `c` pairs and no `pk`, then a
      logout. The library's first media read times out after the 10 s socket timeout (`SOCKET_TIMEOUT_S`) and raises
      `PyEzvizError("… media packet read failed")` (`session.py:1435-1444`), which is W-23's E8 (stall > 10 s →
      `session_end`, W-23 spec `:243`). go2rtc's 60 s timer never fires in this run *(rev 3, S10: rev 1 and 2 said it
      ends at 60 s as `start_timeout`, which cannot happen)*.
    - P1 ends (`--reject`, `--silent-before-challenge`) send no logout and write no logout record.
    - Every logout mode of D11.
    - D10's SIGTERM timing runs.
    - D9's order runs.
  - *Existing tests that pin the event list* *(rev 2, S6)*. A `logout` record now follows every logged-in end in
    real-helper runs.
    - **Decision:** the shared `tests/ezviz/fixtures.py:232` `evs()` leaves `logout` out by default. It gains
      `evs(recs, logout=True)` for the new tests, which assert the logout explicitly (D9's order test, D11).
    - *Why:* the old assertions keep pinning exactly what they were written to pin, the end classes, without
      ~25 edits to reviewed tests. The logout is pinned once, explicitly, where it is the subject.
    - The users this covers, unchanged in text:
      - `test_helper_s14.py` (`:69, :80, :96, :107, :116, :131, :142, :162, :168, :182, :210, :222`);
      - `test_helper_s15.py` (`:52, :95, :107, :139, :156, :179, :186, :193`);
      - `test_helper_w27.py:121`;
      - `test_probe.py` (`:119, :197, :328, :344, :355, :400, :408`).
    - The same rule goes into the shell-side readers of real runs:
      - `tests/ezviz/serve-ezviz.test.sh`'s record helpers (`:91` event list, `:100` last of a class, `:102` last
        record) skip `logout`;
      - `tests/ezviz/probe.py:281-290`'s `records=` list skips it, and its line gains `logout=<res>|-`, with
        `test_probe.py:308`'s regex extended.
    - *Not affected*, checked:
      - `test_helper_s1.py` (P1 ends with no session: `:48, :58, :66`);
      - `test_gate.py:191, :241`, `test_ledger.py`, `test_unlatch.py` and `tests/hub/ezviz-ledger.test.sh:62`: they
        read seeded or gate-only ledgers, with no helper end.
  - *Mutation tests.* Each must turn its test red; the evidence goes in the commit bodies.
    1. drop the `c` append → `st.c` missing;
    2. drop the clamp → the out-of-range clamp test fails *(rev 2, S7)*;
    3. `st` written through `why` → the `ends=` line changes;
    4. `STARTTIMEOUT_S = 30` in the generator → the text-equality test fails;
    5. no `#starttimeout` → the exec-line test fails;
    6. no logout → `logouts == 0`;
    7. a logout via `login()` → `logins_ok == 2`;
    8. an unbounded logout → D10's exit-status and logout-record checks fail *(rev 2, S1)*;
    9. a logout without a captured login → the `--reject` run counts a logout connection;
    10. the logout before the end record → D9's order test fails *(rev 2, N10)*.

  The suite runs under `flock -w 3600 /tmp/claude-1000/chim-suites.lock`.

- **D15. One real-camera check, on his go, with at most 2 logins per camera that the check causes**
  *(rev 2, R2)*. It runs after the deploy, which is itself his go (as for W-33 D14).
  - **The mechanism:** a restart of the go2rtc unit, on his go. go2rtc's API offers no per-stream stop:
    - `DELETE /api/preload` only removes the preload consumer (`internal/streams/preload.go:52-63`, v1.9.14);
    - `stopProducers` keeps a producer while any of its tracks has a sender (`stream.go:97-112`), and Frigate and
      Home Assistant consume the stream;
    - `PUT` and `DELETE /api/streams` rewrite go2rtc's config file (`api.go:49-62, 100-104`), which here is the
      snap's generated file;
    - `rearm.py` would PUT a dropped preload back on its next round.

    A unit restart is what W-23 already specifies and tests: "a clean go2rtc restart after a long session gives
    exactly 1 new login per camera, with no 60 s gap" (W-23 spec `2026-11-16-hub-real-cameras-design.md:450`, S2).
    The laptop suite checks it (`serve-ezviz.test.sh:391`, check "7 (E13)"), and W-23's run recorded "exactly 1 new
    login" (`docs/w23-findings.md:38`). A SIGTERM in P3 ends the helper as `stop` (W-23 E13,
    `2026-11-16-hub-real-cameras-design.md:248`; `serve-ezviz.test.sh:384`, check "4").
  - **The sequence, for both cameras together** *(rev 3, S9: one unit restart ends both helpers at once, so a
    per-camera gate would let the restart cut the other camera's start short; that `start_timeout` is a rung, and
    the ladder's next login would be one the check caused)*:
    1. Login 1 of each camera is its natural start after the deploy.
    2. The controlled restart happens only when **both** cameras are in P3 at the same moment: `ezviz-ledger.sh`
       shows `open=P3` for cam1 and for cam2 (read-only, through go-core's master). The restart ends both login 1
       sessions as `stop`, and each end writes `st` and a `logout` record.
    3. Until both are in P3, the restart is not done. The check waits for natural publishes, and the agent adds no
       login of its own. A camera that ends and logs in again by its own ladder while the check waits is not counted
       as the check's: its newest published session becomes its login 1.
    4. Login 2 of each camera is its natural start after the restart. W-33 D4 measures the spacing from the earlier
       login, so there is no gap. Both must publish, which shows that the logout did no harm.
  - **Read-only checks afterwards, for each camera:**
    - login 1's end record has `st` with **at least 11** `c` pairs, the first 11 being the login and the 10 steps,
      plus `pk`, `idr` and `out` (or `fx` absent) *(rev 2, R1)*;
    - its `logout` record (paired by `a`) gives `res` and `sent`, **reported next to the ended session's length**
      *(rev 2, S4)*;
    - login 2 published;
    - **the check itself caused at most 2 logins per camera** *(rev 2, R2: the ladder may log in by itself after an
      unrelated failure, which the agent does not control, so "no other login" is not a condition)*.
  - *If `res` is not `ok`:* it is reported as data and not retried. The logout stays harmless (D11), and the result
    answers H2's premise.
  - *Why:* the timings and the logout's acceptance can only be proven on a real camera. Two logins per camera is the
    least that shows both an end and a clean next start.

- **D16. Rollback.** Reverting W-34's code leaves `st` keys and `logout` lines in the ledger. Every reader in the old
  code ignores them, so no migration is needed. The start budget returns with the constant.
  - *Pinned* *(rev 2, N9)* as W-27 did, with the frozen W-23 policy (`tests/ezviz/test_helper_w27.py:10-12`,
    `tests/ezviz/frozen_d495a0c/`): a ledger with `st` keys and `logout` records parses, and decides the same under
    the frozen code as it does without them.

## 5. Out of scope

- Why the camera gets slow.
- Any retry inside a start.
- A change to the plan's steps or to the library.
- W-25's K2.
- Talk sessions (W-26).
- Printing `st` in any tool.
- A delta of our own on the logout frame (D8).

## 6. Files

- **Helper code** (`spike/ezviz/ezviz_source/`):
  - `main.py`: the marks, `st`, the logout and its record.
  - `camera.py`: the factory marks, the hook mark, the RSA mark, the call-1 local IP, the captured session values,
    and `logout()`.
  - `output.py`: `PROGRESS`, the reader, and the `idr` and `fx` marks.
  - `constants.py`: `STARTTIMEOUT_S`, `LOGOUT_S`, and the `st` bounds.
  - `ledger.py`: the docstring only.
- **Generator:** `spike/bin/go2rtc-config-gen.py` (`STARTTIMEOUT_S`).
- **Tools:** `tests/hub/ezviz-ledger.sh` and its test (D12).
- **Test helpers:**
  - `tests/ezviz/fakecam.py` and `fakeffmpeg.py` (D14);
  - `tests/ezviz/fixtures.py`: the `evs()` default *(rev 2, S6)*;
  - `tests/ezviz/serve-ezviz.test.sh`'s record helpers *(rev 2, S6)*;
  - `tests/ezviz/probe.py`'s `records=` and its `logout=` field, with `test_probe.py:308` *(rev 2, S6)*.
- **Changed and new tests:**
  - `tests/ezviz/test_runtime.py` (D6, N7);
  - `test_rearm.py:168` (135);
  - `tests/test_go2rtc_config_gen.py` (the exec line);
  - new tests for D2-D4, D7-D11 and D16.
- **Docs:** `docs/w23-findings.md` (one note line, N7), and this spec.

## 7. Acceptance steps (for the card)

On the card these are S9-S16, in the same order: spec S1 = card S9, …, spec S8 = card S16. The card's S1-S8 were rev
1's texts and were removed *(rev 3, N12)*. Each step below gives its card number.

- **S1 (card S9). Agent:** the whole repo suite is green on the laptop under the suite lock, and CI's shellcheck set is clean.
  Report the counts.
- **S2 (card S10). Agent:** each of the **ten** D14 mutations turns its test red, and the restored code turns it green. Report
  the evidence in the commit bodies.
- **S3 (card S11). Agent:** D5's gate, on the laptop. With the snap's ffmpeg 8 and go2rtc 1.9.14, `st.out` comes 0-1.0 s after
  go2rtc's `launch` line in 3 of 3 runs, or the fallback is recorded and the controller told.
- **S4 (card S12). Agent:** fake camera with **`--slow-steps-s 4.5`** and go2rtc 1.9.14 with `#starttimeout=60`: go2rtc's
  `[exec] run rtsp launch=` line comes between 30 and 60 s. The same run against `#starttimeout=30` ends as
  `start_timeout` *(rev 2, N6)*.
- **S5 (card S13). Agent:** SIGTERM timing (D10). 20 runs each in P2 and P3, with the logout silent. In every run: the exit
  comes ≤ 4.5 s after the SIGTERM with **status 0**, the end record is present, and a **`logout` record (`tmo` or
  `skip`)** is present *(rev 2, S1)*.
- **S6 (card S14). Agent:** privacy. Grep every ledger and stderr line from spec S3-S5 (card S11-S13) *(rev 3,
  N12)* for the fake camera's serial, host, port and
  code: 0 hits. `st` holds only D1's keys and integers.
- **S7 (card S15). Agent, on his go:** D15's real-camera check through a go2rtc unit restart, causing at most 2 logins per
  camera, with the restart only after **both** cameras' login 1 published (both `open=P3` at once) *(rev 3, S9)*.
  Report for each camera: `st` (at least 11 `c` pairs), the
  logout's `res` and `sent` next to the session's length, and whether login 2 published *(rev 2, R1, R2, S4)*.
- **S8 (card S16). Him:** after the deploy, both cameras show live video in Home Assistant. *(yours: his eyes)*

## 8. Revision log

**Rev 2** (the review of rev 1, c709a2e). Every cited source was re-checked before a change was taken.

| Finding | Re-checked | Change |
|---|---|---|
| R1: 11 factory calls, not 12 | ✔ the plan has 10 steps (`session.py:397-503`), plus the login socket; §2's own table already counted 11 | §2 note, §3 A `c` row and example, D14's normal run, D15 and S7 read "at least 11, the first 11 = login + 10 steps"; the 12th slot is room for a lazy reconnect |
| R2: no proven per-stream stop | ✔ `preload.go:52-63`, `stream.go:97-112` (v1.9.14, b5948cf) | D15 uses a go2rtc unit restart on his go (W-23's tested E13 path); restart only after login 1 published; "the check caused at most 2 logins per camera" replaces "no other login"; S7 rewritten |
| S1: mutant 8 cannot fail on exit time | ✔ `signals.py:35-36` (alarm 4, SIG_DFL); the end record precedes the logout | D10's test and S5 add exit status 0 and a present `logout` record; the mutation text is corrected |
| S2: overlapping classes | ✔ `exceptions.py:84-90`; `TimeoutError` is an `OSError` | D11 orders the classes (`tmo` first) and adds a test per class |
| S3: a live login before call 2; local IP at call 1 | ✔ `session.py:1545` (set before the render), `:1543-1552` (the login socket is closed before call 2), `:1482`, `:1491-1496` (survives `close()`) | The logout is gated on the captured login session, not the phase (D9, §3 C); the local IP is read at call 1 (D8) |
| S4: the addend | ✔ `framing.py:398-411` (no addend → `addend=None`), `wire_crypto.py:153` (the session word) | D8 states delta 0, the library's shape, with the risk; D15 and S7 report the session length next to `res` |
| S5: wrong worst case for the size | ✔ W-33 spec `2026-12-09-hub-login-limits-design.md:134`, `:219` | D4 restated with 10,080 sessions per 7 days, measured (1.81 → 5.46 MB, 0.085 → 0.186 s parse on the laptop), accepted with reasons and a plan stop rule at 0.5 s |
| S6: tests that pin "the end is last" | ✔ listed by grep; `fakecam.py:313-325` answers `field_8 = 0` | D14: `evs()` leaves `logout` out by default, and the same rule applies to the serve-ezviz and probe readers. The affected and unaffected files are named, and the fake camera's `0x10100` branch comes first. `ezviz-ledger.test.sh:62` was listed by the review but reads a seeded ledger, so it is not affected |
| S7: the clamp mutant | ✔ | D14: the clamp test feeds values out of range |
| S8: `tmo` hides whether the frame was sent | ✔ | `sent:0/1` on the logout record (§3 C, D11) |
| N1: `unknown_end` is synthetic only | ✔ `policy.py:61, 72`; no writer in the helper | Dropped from D9 |
| N2: line references | ✔ and more: rev 1's `camera.py` citations were also off (taken from concatenated listings) | §2 and D1 corrected. The findings doc's citations for `camera.py` and `output.py` are corrected in the same commit (`camera.py:104`, `:94-100`, `:88`; `output.py:78-80`, `:103-109`, `:63-65`) |
| N3: call 2 absorbs the hook | ✔ `camera.py:94-98` | `hk` mark; call 2's `start` after the hook |
| N4: logout client factory | ✔ | Default socket factory; no `c` mark, no hook (§3 C) |
| N5: a logout after the next attempt | ✔ `policy.py:59-60` | `a` on the logout record; pairing by `a` (D11, D15) |
| N6: S4's thin margin | ✔ about 31.5 s before the first packet at 3.5 s | `--slow-steps-s 4.5`; the observable is go2rtc's `launch` line |
| N7: the `chosen:` and "gate GA" rules | ✔ `test_runtime.py:44-55` | D6: STARTTIMEOUT_S leaves both checks, and the note line must not start with `chosen:` |
| N8: `probe.py:287` | ✔ | D5: the options go after the input |
| N9: rollback pin | ✔ `test_helper_w27.py:10-12` | D16 pinned with the frozen W-23 policy |
| N10: order mutation | ✔ | D9's order test and mutation 10 |

**Rev 3** (the re-check of rev 2, edfd100). Each claim was re-checked in its source first.

| Finding | Re-checked | Change |
|---|---|---|
| S9: one unit restart ends both helpers, but D15's sequence was per camera | ✔ the restart SIGTERMs the whole unit, so both helpers end at once | D15's sequence is now for both cameras together: restart only when both show `open=P3` at once; no added login while waiting; a camera's own ladder login while waiting is not the check's. Card S15's text says "both cameras' login 1 published" |
| S10: `--no-media` cannot end at 60 s as `start_timeout` | ✔ `session.py:1435-1444` (a failed media read raises `PyEzvizError`), `read_first_media` defaults to True (`session.py:725, 830`), `classify` returns `session_end` (`camera.py:154`), W-23 E8 (spec `:243`) | D14: the 60 s `start_timeout` run uses `--slow-steps-s 8` (8 steps before `media` ≥ 64 s, each reply under 10 s); `--no-media` expects `session_end` about 10 s after the media step, 11 `c` pairs, no `pk`, then a logout |
| N11: §2 row 7 cites the `def` | ✔ `camera.py:118` is `def packets`, the yield is `:120` | §2 row 7 cites `:120` |
| N12: privacy step numbering | ✔ the card's steps are S9-S16 after the controller removed S1-S8 | §7 gives each step's card number; S6 (card S14) names spec S3-S5 = card S11-S13 |
