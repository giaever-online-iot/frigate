# W-34: start timings on the ledger, a 60 s start budget, and a clean logout (design)

Status: rev 1, 2026-12-10. Class: **bounded**.

Basis:
- The findings: `docs/w34-start-timeout-findings.md` (aa680ba).
- His pick on the card (decision 1): options 1 and 3, «Record step timings and allow 60 seconds per start. Also add a
  clean logout.»

Base: main f9d19b2, with W-33 (login limits) merged. Its ledger, policy, limits and generator code is what this
changes. Library: pyEzvizApi 2.0.0 (pinned in `spike/ezviz/requirements.txt`). go2rtc: 1.9.14. Names in this
document are cam1 and cam2 only.

## 1. Problem

The findings show three things:
- **The camera, not the request, decides whether a start delivers.** cam2's login took ≤ 1.5 s in 11 starts, and
  all 11 published. It took ≥ 2.5 s in 18 starts, and only 4 of those published.
- **Some slow starts are alive but late.** Late publishes came 8.8-11.1 s after `login_ok`, and go2rtc's fixed 30 s
  ends the others.
- **Nothing records where a start spends its time.** The library's logging is silenced (W-23 N8), ffmpeg's stderr goes
  to `/dev/null`, and go2rtc prints no helper stderr when its own start timeout fires.

Separately, the helper never logs out. The library's `close()` only shuts the sockets
(`streaming/local/session.py:993-1003`), so every session leaves a login on the camera until the camera expires it.

This wish does three things and nothing else:
- **(A)** It records each start's timeline on the end record.
- **(B)** It gives a start 60 s instead of 30 s.
- **(C)** It sends one clean logout when a logged-in session ends.

## 2. What happens today, from exec to publish (the timeline that A records)

| # | Point | Where | Observable in our code |
|---|---|---|---|
| 0 | `attempt` written | `gate.admit` (`main.py:179`) | yes: the time base |
| 1 | pyEzvizApi imported | `main.py:60` | yes |
| 2 | RSA-1024 key generated | `CameraSession.__enter__` → `prepare_startup()` (`camera.py:314`; library `session.py:1498-1501`) | yes |
| 3 | login socket connected | our `socket_factory`, call 1 (`camera.py:298-310`) | yes: connect start and its duration |
| 4 | login exchange + plan render | library `session.py:1536-1560` | as the gap 3 → 5 |
| 5 | plan step k connected, k = 0..9 (`control-0`…`control-5`, `control-111050`, `play-login`, `media`, `keyframe`) | factory calls 2..11; call 2 also fires `login_ok` (`camera.py:304-307`) | yes: each call's start and its connect duration |
| 6 | step k's send and response read | library `_run_socket_step` (`session.py:1019-1083`) | as the gap: call k+1's start − (call k's start + connect) |
| 7 | first media packet | `CameraSession.packets()` first yield | yes |
| 8 | first IDR handed to ffmpeg | `Output.write_au` sets `_first_idr` (`output.py:130-131`) | yes |
| 9 | ffmpeg's push is up (go2rtc's wait ends) | ffmpeg writes its RTSP header, then its first packet | **only with D5** |
| 10 | `published` | first IDR + 5 s (`output.py:133-139`) | yes: already a record |

## 3. Design

### A. The start timeline: one new key, `st`, on the helper's end record

- **The record.** The end record `end()` writes (`main.py:121-138`) gains one key, `"st"`, a JSON object. Every
  key in it is optional; an absent key means "not reached". The marks are integers: milliseconds since the
  session's `attempt`, on the monotonic clock.

  | key | meaning | value |
  |---|---|---|
  | `imp` | pyEzvizApi import finished | ms |
  | `rsa` | RSA key generation took | ms (a duration) |
  | `c` | factory calls in order: call 1 is the login socket, calls 2-11 are plan steps 0-9 | list of `[start_ms, connect_ms]`, at most 12 pairs; `connect_ms` is −1 if the connect raised |
  | `pk` | first media packet | ms |
  | `idr` | first IDR written to ffmpeg | ms |
  | `out` | ffmpeg's first progress block with `frame=` above 0 (D5) | ms |
  | `fx` | ffmpeg was seen exited before the end | ms |

  Example (a normal start):
  `"st":{"imp":180,"rsa":240,"c":[[430,6],[960,5],[1010,4],…],"pk":1890,"idr":1920,"out":2510}`.

- **The bounds.**
  - Every value is clamped to 0-600000, so a pair stays short.
  - Factory calls after the 12th are dropped (the keepalive thread's lazy reconnects).
  - The serialized `st` is at most **384 bytes**. A test fills every key at the clamp and checks the bound.

- **No host, serial, login, IP or key**, by construction:
  - The object holds only the fixed keys above and integers.
  - It is built from monotonic times alone. Nothing in it comes from a socket address or a library value.
  - A test walks every value written in the fake-camera runs and checks the key set and the types. A grep over every
    ledger line and every stderr line of those runs finds no part of the fake camera's serial, host, port or code.

### B. 60 s start budget

- `STARTTIMEOUT_S = 60` is set in both places a test already keeps equal (`constants.py:20` and
  `go2rtc-config-gen.py:107`, `test_go2rtc_config_gen.py:268-275`). The generator's existing branch
  (`go2rtc-config-gen.py:523-524`) then appends `#starttimeout=60` to each helper's exec line.
- The re-arm client timeout follows from its formula, `2 × STARTTIMEOUT_S + 15 = 135 s` (`rearm.py:58`).

### C. Clean logout

- **Who sends it.** After a session that **logged in** (phase P2 or P3 at its end) has written its end record, the
  helper sends **one** `0x10100` logout frame on a **new** command-port connection.
- **How it is built.** With the library's own template and client, exactly as the library's SD session does it
  (`streaming/local/sd_session.py:41-46`): `HcNetSdkCommandPortControlTemplate(0x10100, b"").to_frame(session_id,
  auth_seed, key=challenge, local_ip)`, then `send_command_frame`, then one `read_tcp_frame(max_frame_bytes=4096)`.
  The camera's answer is accepted when `header.field_8 == 1`.
- **What it records.** The outcome goes on one small record after the end record:
  `{"t":…, "ev":"logout", "dur":<s>, "res":"ok"|"nak"|"err"|"tmo"|"skip"}`.

## 4. Decisions

- **D1. The timeline goes on the end record as `st`, not in `why` and not in new records.**
  - *Why:* the end record exists for every session the helper ends itself, failures included, and a failure is what
    we need to read. `why` is a class word that `tests/hub/ezviz-ledger.sh:85` folds into its `ends=` counter
    (`output_end+stall`); timings there would explode that counter. Separate per-step records would mean 15 more
    fsyncs per start on the hub's SD card, and more lines for the 7-day trim.
  - *Readers:* `policy._split` reads only `ev` and `t` (`policy.py:24-38`); `ezviz-ledger.sh` reads `ev`, `t` and
    `why`; `ledger._valid` checks only `t` and `ev` (`ledger.py:55-58`). All three ignore an unknown key, and a test
    pins each one: a record with `st` gives the same decision, the same `ends=` line and the same validity as the
    same record without it.
  - *Synthetic ends* (D21, written by the next helper) carry no `st`: that helper never saw the session.

- **D2. What is timed, and how.** These are the marks of §3 A. All of them are taken in code we own, without
  patching the library:
  - `imp` around the import in `run()`.
  - `rsa` around `prepare_startup()` in `CameraSession.__enter__`.
  - `c` in our `socket_factory`, which the library already calls once per socket, in plan order. Each call appends
    `[start, connect]` under a lock; `list.append` from the keepalive thread is also safe.
  - `pk` at the first yield of `packets()`.
  - `idr` from the moment `Output.write_au` writes the first IDR.
  - `out` and `fx` from D5.

  The per-step send/read time is not measured separately: it is the gap to the next call (§2 row 6). That needs no
  library hook, and the gap is the quantity the findings could not see.
  - *Why:* the findings' main gap is "which step stalls". `c` answers it for every step, and `pk`, `idr` and `out`
    split the rest: no media, media but no IDR, or IDR but no push (H4). `rsa` splits the hub-side H3 out of the
    login delay.

- **D3. Building `st` can never cost the end record.** The object is assembled before the critical section, in a
  `try` that leaves `st` out on any exception. Inside the section it is only a dict lookup. Under SIGTERM the
  section's time grows by microseconds.
  - *Why:* the end record is the evidence (W-23 D22, T-END), and a diagnostic must not be able to lose it.
  - *Mutation:* a builder that raises → the test that injects a bad mark still finds the end record, without `st`.

- **D4. The size bound is 384 bytes, values are clamped at 600000 ms, and there are at most 12 `c` pairs.**
  - *Why:* a ledger line must stay one short line. 7 days of 4 starts an hour (W-33 §4's worst case) is about 680
    lines. At about 300 bytes more each that is about 200 KB, which is acceptable. A camera that takes over 10
    minutes to start has hit go2rtc's 60 s budget long before, so the clamp loses nothing.

- **D5. ffmpeg's push time (`out`) comes from `-progress pipe:1 -nostats` on the helper's ffmpeg.** A daemon reader
  thread drains the pipe to EOF. It notes the first block whose `frame=` is above 0, and it never raises: every
  exception ends the loop quietly, but it keeps reading until EOF so the pipe never fills. `fx` is taken when
  `poll()` first sees ffmpeg exited. The options go into `child_argv` before the output options.
  - *Why:* go2rtc's wait ends when ffmpeg's RTSP request reaches it (`exec.go` `handleRTSP`; findings §1). ffmpeg sends
    it in its header write, before its first packet. So "first progress block with `frame=` above 0" is the first point
    after the push that the helper can see without go2rtc's API or reading another process's `/proc`. Strict
    confinement may deny reading `/proc`.
  - *Gate (plan Task 0, laptop):* with the snap's ffmpeg 8 and go2rtc 1.9.14 on loopback, a fake-camera start
    shows `out` no earlier than, and within 1.0 s after, go2rtc's debug `[exec] run rtsp launch=` line, in 3 of 3
    runs. W-23 D22 left `-progress` for `-c copy` **[UNVERIFIED]**; this gate verifies it.
    - If the gate fails, the plan drops `out` and keeps `fx`. It does not invent another mark. The controller is
      told, and the spec is changed before the build goes on.
  - *Why a thread and not a poll in the packet loop:* the loop does not run while the camera is silent, which is
    exactly the case to record. An undrained pipe would block ffmpeg and turn into a W-27 output stall.

- **D6. `STARTTIMEOUT_S` becomes 60; the generator writes `#starttimeout=60`; the re-arm client timeout becomes
  135 s.**
  - *Why:*
    - His pick.
    - The findings' late publishes (8.8-11.1 s after a 2.6-5.7 s login) show starts that are slow but alive.
      `session_end`s at 16-30 s show that reads time out inside the plan, but a start that is still moving at 30 s
      had no chance under go2rtc's default.
    - go2rtc 1.9.14 honours `#starttimeout` (W-23 spec §4.2: `exec.go` L74-82, L111-116, L199-206 **[VERIFIED:
      v1.9.14]**). The generator already has the branch, and `rearm.py` already derives from the constant.
  - *Provenance:* `test_runtime.py::test_constants_match_findings` today ties STARTTIMEOUT_S to W-23's `chosen:`
    line (`docs/w23-findings.md:386`, `starttimeout=30`). That line is gate GA's history and stays as written. The
    test keeps the other three constants on it, and pins `STARTTIMEOUT_S == 60` with "W-34 D6" on its line. A
    one-line note under the `chosen:` line says that W-34 D6 superseded starttimeout.
  - *Mutation:* the generator constant back to 30 → `test_starttimeout_constant_matches_helper` fails. The exec
    line without `#starttimeout=60` → a generator test fails. The re-arm timeout pinned at 75 → `test_rearm` fails
    at 135.

- **D7. What a dead start costs now, checked against W-33.** A start that never publishes ends at 60 s instead of
  30 s, as `start_timeout`: a P2 end, so a rung (`policy.py:56-58`, W-33 D2/D3).
  - *The pace:* the ladder waits are counted from the end, and the 60 s spacing from the earlier login (W-33 D4).
    So a camera that logs in and never delivers attempts at 0, 120, 480, 1440, 2400 and 3360 s: **6 in the first
    hour**. W-33 §4 counts the same 6 for its model, where the start ends at +35 s: 0, 95, 430, 1365, 2300 and
    3235 s. It then attempts every 960 s, about **3.75 an hour, 92 in 24 h** (0, 120, 480, then 1440 + 960k). W-33's
    model gives every 935 s and 94 in 24 h. So the 60 s budget does not add logins; it slightly lowers them.
    *Checked:* main f9d19b2's `policy.decide`, at the default ceiling, driven for 24 h with a start that ends at
    +35 s and at +60 s, gives exactly these first-hour times and 94 and 92 attempts.
  - *The darkness:* each dead start holds its slot 30 s longer. The camera is dark either way, so a viewer sees no
    difference.
  - *The ceiling and spacing* (W-33 D4, D6) are untouched: video logins are still ≥ 60 s apart and ≤ the ceiling an
    hour. The ladder's resets (D3b, idle 60 min) are untouched.
  - *The re-arm:* one request in flight; its 135 s timeout bounds a GET that hangs over one 60 s start plus its
    retry (W-23 D19's formula).
  - *Who else waits on a start:* a consumer's own timeouts (Frigate's ffmpeg) retry as they do today. The producer is
    started by go2rtc's preload, not by the consumer.
  - *Test:* a policy test with a never-publishing camera at 60 s starts checks the 6 attempt times above and 92
    attempts in 24 h. Mutation: a rung counted from the attempt instead of the end changes the times.

- **D8. The logout is the library's own frame, `0x10100`, sent on a new connection with the session's
  `session_id`, `auth_seed`, `challenge` and local IP. It is never a login.**
  - *Why the library's frame:* `hcnetsdk/api.py:1170`'s `hcnetsdk_logout_v30_request` is only the native SDK's
    argument shape (`HcNetSdkLogoutRequest.to_native_args_hint`, `protocol_types/sdk_requests.py:257-272`). It has no
    wire form, and the library's only wire logout is the SD session's `0x10100` frame
    (`sd_session.py:33-46`). It is acknowledged by `field_8 == 1`, and the library makes it a condition of normal
    completion ("normal completion requires an acknowledged logout", `sd_session.py:1-5`). Using the same template
    and client keeps the frame's shape the library's, not ours.
  - *Where the values come from:* our `CameraSession` captures two things in memory only and never writes them
    anywhere: the login session's three values (`self._stream.login_session`, which the factory already reads at
    call 2, `camera.py:304`), and the local IP of the login socket (the factory's call-1 socket, `getsockname()[0]`).
  - *Never a login:* the logout path holds no password, calls no `login()`, and sends nothing but the one frame.
    - *Test:* the fake camera counts login exchanges and logouts. One session → `logins_ok == 1`, `logouts == 1`.
    - *Mutations:* a logout path that logs in again → `logins_ok == 2` fails; no logout sent → `logouts == 0`
      fails.

- **D9. When it is sent.** One logout per logged-in session, after the end record, for every end in P2 and P3:
  - `start_timeout`, `stop` (a SIGTERM, go2rtc's start timeout or a restart included), `session_end` (any `why`),
    `output_end`, `protocol_fail`, and an `unknown_end` the helper writes itself.
  - Not in P1 (`auth_fail`, `net_fail`): there is no session to end.
  - Not for a session another helper classed by a synthetic record: that process is gone, and its session values
    were never stored.
  - Never retried; at most one per session.
  - *Why after the record:* the record is the evidence and goes first (W-23 D17, R2-N3's order: camera sockets, then
    the record, then ffmpeg). The logout comes between the record and ffmpeg's close.
  - *Why on every logged-in end:* the findings' H2 is that unlogged sessions pile up on the camera. A partial logout
    would leave that question open.

- **D10. The logout is bounded in time, so go2rtc's `killtimeout=5` still holds.**
  - *The bound:* `LOGOUT_S = 1.5` covers the connect, the send and the one read, each with a socket deadline of the
    time left. When a SIGTERM's `alarm(ALARM_S = 4)` is armed, the logout's budget is
    `min(LOGOUT_S, alarm_remaining − 1.5)`. The 1.5 s keeps room for its own record and for ffmpeg's kill and reap.
    If the budget is under 0.25 s, the frame is not sent and the record says `res:"skip"`.
  - *What follows:* ffmpeg's close wait is recomputed after the logout from the time still left, by today's rule
    (`main.py:143-144`).
  - *Worst case after a SIGTERM:*
    - the library's close, whose keepalive join is ≤ 2.0 s (`session.py:1001-1003`);
    - the end record;
    - a budgeted logout, so its 1.5 s margin is left;
    - the logout record;
    - ffmpeg's kill;
    - `os._exit`.

    This all happens inside the 4 s alarm, and the alarm itself is inside go2rtc's 5 s.
  - *Test:* SIGTERM in P2 and in P3, with the fake camera silent on the logout. Over 20 runs, the helper's exit
    comes ≤ 4.5 s after the SIGTERM, with `res` either `tmo` or `skip`, and the end record is present in every run.
    *Mutation:* no budget (a 10 s read) → the alarm kills the helper and the end record and logout record order
    breaks: the logout record is missing in at least one run, and the exit-time check fails.

- **D11. Failures of the logout are recorded and harmless.** The results:

  | result | when |
  |---|---|
  | `ok` | `field_8 == 1` |
  | `nak` | any other `field_8` (only the class word is stored, not the code) |
  | `err` | the connect is refused or reset, any `OSError`, or a library `PyEzvizError` |
  | `tmo` | the deadline passed |
  | `skip` | no budget |

  - The record is written in its own `try`. A ledger I/O error there is swallowed, because the end record already
    stands.
  - A dead socket or camera only costs the bound.
  - *Why:* a logout the camera does not take is no worse than today's behaviour (no logout at all). Recording it
    tells us whether the camera honours `0x10100` on this live-view session, which is the real-camera check's
    question (§7).
  - *Readers:* `policy._split` ignores `logout` (it is neither `attempt`, `login_ok`, `published` nor an end). The
    D21 open-session test is unchanged, because the session's end is already set. W-33's ceiling and spacing count
    only `attempt`. The trim keeps or drops it by its `t`, like any record. A policy test pins all of this.

- **D12. `ezviz-ledger.sh` learns two things.**
  - `last=` skips `logout` records, so it still shows the session's end.
  - A new field, `logouts_since=ok:n,nak:n,err:n,tmo:n,skip:n` (or `-`), counts logouts since the window start.

  It does not print `st`. The agent reads `st` from the ledger with a short `python3 -I` filter that prints only the
  `st` keys of end records. That filter goes in the plan, read-only, through go-core's master.
  - *Why:* the tool's line is what the controller and the acceptance steps read, and a logout record must not hide
    the end. `st` is for diagnosis, read on demand. Printing it on every line would make the line unreadable.

- **D13. W-25 lands first; W-34 adapts to it and never duplicates K2.**
  - *Order:* W-25 (branch `feat/w25-camera-audio`, local) is in its build (Tasks 12c-14). W-34 is at its spec. W-34's
    build starts from main after W-25 merges. If W-25 is not on main by then, W-34 builds on main, and whichever
    merges second adapts its own code to main's shape (the standing rule).
  - *Where the two meet* (W-25's files were read read-only):
    - **`output.py`.** W-25 rewrites `child_argv` (adds `ANALYZE = ["-analyzeduration","500000"]`,
      `MUXDELAY = ["-muxdelay","0"]` and the audio inputs) and `Output.__init__`. W-34 adds only:
      - its `PROGRESS = ["-progress","pipe:1","-nostats"]` list, placed before the output options;
      - `stdout=PIPE` (W-25 keeps `DEVNULL`), with the D5 reader thread;
      - the `idr` and `fx` marks.

      **K2 is W-25's.** W-34 adds no `-analyzeduration` and no `-muxdelay`; if W-25 were withdrawn, W-34 would not
      bring K2 with it. K1 (W-25 D19) is a test-side window and does not touch W-34.
    - **`main.py`.** W-25's `_append(ev, **extra)` and its end line (`gate.say(... + self._audio_end())`) stay. W-34
      adds `st` inside `end()`'s record, and the logout and its record between the record and ffmpeg's close. That is
      the same block W-25 edited, so the logout goes after W-25's `gate.say` line.
    - **`constants.py`.** Both append; W-34 also changes `STARTTIMEOUT_S`.
    - **`go2rtc-config-gen.py`.** W-25 inserts `" audio"` before `#killsignal`. W-34 changes only `STARTTIMEOUT_S`, so
      the line becomes `…{output}[ audio]#killsignal=15#killtimeout=5#starttimeout=60`.
    - **`ezviz-ledger.sh` and its test.** W-25 appends `audio_last=` and `audio_since=`; W-34 appends
      `logouts_since=` after them and changes `last=`.
    - **`ledger.py`'s docstring.** W-25 lists `audio`; W-34 adds `st` and `logout`.
  - *Why:* W-25 is further along and its gate results stand. Adapting the later code keeps every review valid.

- **D14. Tests without a camera.**
  - *Fake camera* (`tests/ezviz/fakecam.py`):
    - answers `0x10100` from a known session with `field_8 = 1` and drops the session;
    - counts `logouts`;
    - new knobs: `--logout-nak`, `--logout-silent` (hold the connection) and `--logout-close` (close at once);
    - `--slow-steps-s S` sleeps S before each control reply, which makes a slow-but-alive start.
  - *Fake ffmpeg* (`fakeffmpeg.py`): `FAKEFF_PROGRESS_AFTER_S`, `progress=continue` blocks on stdout with
    `frame=0`, then `frame=1+` after the given time.
  - *Unit tests:*
    - the `st` builder: keys, clamp, 12-pair cap, 384-byte bound, and a missing mark left out;
    - the readers ignore `st` and `logout` (D1, D11);
    - the logout budget arithmetic (D10);
    - the logout result classes (D11);
    - the constant, the generator line and the re-arm timeout (D6);
    - the D7 pace.
  - *Fake-camera runs* (laptop, the helper in its snap-like layout as in W-23's S14/S15):
    - a normal start writes `st` with 12 `c` pairs, `pk`, `idr` and `out`, plus one `logout` `ok` at the stop;
    - `--slow-steps-s 3.5` gives `c` gaps of about 3.5 s and a publish between 30 and 60 s, which go2rtc 1.9.14
      accepts with `#starttimeout=60`;
    - `--no-media` ends at 60 s as `start_timeout`, with `c` complete and no `pk`, then a logout;
    - P1 ends (`--reject`, `--silent-before-challenge`) send no logout and write no logout record;
    - every logout mode of D11;
    - D10's SIGTERM-timing runs.
  - *Mutation tests* (each must turn its test red, recorded in the commit body):
    1. drop the `c` append → `st.c` missing;
    2. drop the clamp → the size test fails;
    3. `st` written through `why` → the `ends=` line changes;
    4. `STARTTIMEOUT_S = 30` in the generator → the text-equality test fails;
    5. no `#starttimeout` → the exec-line test fails;
    6. no logout → `logouts == 0`;
    7. logout via `login()` → `logins_ok == 2`;
    8. unbounded logout → the D10 timing test fails;
    9. a logout in P1 → the `--reject` run counts a logout connection.

  The suite runs under `flock -w 3600 /tmp/claude-1000/chim-suites.lock`.

- **D15. One real-camera check, on his go, with at most 2 logins per camera.** It is listed as S7 below, and it runs
  only after the deploy (his go, as with W-33 D14). For each camera:
  - **Login 1** is the natural start after the deploy. It publishes.
  - **One controlled stop:** stop and start of that one stream through go2rtc's API, on his go. It ends login 1 as
    `stop`. That writes `st` and a `logout` record.
  - **Login 2** is the start that follows. It must publish normally, which shows that the logout did no harm.

  Read-only checks then confirm, for each camera:
  - login 1's end record has `st` with 12 `c` pairs, `pk`, `idr` and `out` (or `fx` absent);
  - its `logout` record is `res:"ok"`;
  - login 2 published;
  - the ledger shows no other login.

  - *If `res` is not `ok`:* the check is reported as data and is not retried. The logout stays harmless (D11), and
    the result answers H2's premise.
  - *Why:* the timings and the logout's acceptance can only be proven on a real camera. Two logins per camera is the
    least that shows both an end and a clean next start.

- **D16. Rollback.** Reverting W-34's code leaves `st` and `logout` lines in the ledger. Every reader in the old code
  ignores them (D1, D11), so no migration is needed. The start budget returns with the constant.

## 5. Out of scope

- Why the camera gets slow.
- Any retry inside a start.
- A change to the plan's steps or to the library.
- W-25's K2.
- Talk sessions (W-26).
- Printing `st` in any tool.

## 6. Files

- `spike/ezviz/ezviz_source/main.py`: the marks, `st`, the logout and its record.
- `camera.py`: the factory marks, the RSA mark, the captured session values, and `logout()`.
- `output.py`: `PROGRESS`, the reader, and the `idr`/`fx` marks.
- `constants.py`: `STARTTIMEOUT_S`, `LOGOUT_S`, and the `st` bounds.
- `ledger.py`: docstring only.
- `spike/bin/go2rtc-config-gen.py`: `STARTTIMEOUT_S`.
- `tests/hub/ezviz-ledger.sh` and its test.
- `tests/ezviz/fakecam.py`, `fakeffmpeg.py`, and new or extended tests.
- `docs/w23-findings.md`: one note line.
- This spec.

## 7. Acceptance steps (for the card)

- **S1. Agent:** the whole repo suite is green on the laptop under the suite lock, and CI's shellcheck set is clean.
  Report the counts.
- **S2. Agent:** each of the nine D14 mutations turns its test red, and the restored code turns it green.
  Report the evidence in the commit bodies.
- **S3. Agent:** D5's gate, on the laptop. With the snap's ffmpeg 8 and go2rtc 1.9.14, `out` comes 0-1.0 s after
  go2rtc's `launch` line in 3 of 3 runs, or the fallback is recorded and the controller told.
- **S4. Agent:** fake camera with `--slow-steps-s 3.5` and go2rtc 1.9.14 with `#starttimeout=60`: the start
  publishes between 30 and 60 s. The same run against `#starttimeout=30` ends as `start_timeout`.
- **S5. Agent:** SIGTERM timing (D10). 20 runs each in P2 and P3, with the logout silent. The exit comes ≤ 4.5 s
  after SIGTERM, and the end record is present in all 40 runs.
- **S6. Agent:** privacy. Grep every ledger and stderr line from S3-S5 for the fake camera's serial, host, port and
  code: 0 hits. `st` holds only D1's keys and integers.
- **S7. Agent, on his go:** D15's real-camera check, at most 2 logins per camera. Report each camera's `st`, the
  `logout` result, and the next start's publish.
- **S8. Him:** after the deploy, both cameras show live video in Home Assistant. *(yours: his eyes)*
