# W-38: who ends the camera sessions, two end-record fields to prove it, and a flap ladder instead of the flat ceiling (design)

Status: rev 1, 2026-12-21. Class: **spike**, turning into a **bounded** build: two small helper fields, one policy
rule, one ledger-tool line, and four small leftovers. The change log is §12.

Basis:
- The findings, `docs/w38-findings.md`, on this branch. Every number here comes from there, and the script
  `docs/w38/analyse.py` re-derives the ledger counts from copies of the two ledgers.
- The card:
  - his words on 12-17, «You need to solve the issue with the camera that you keep loosing connection with.»;
  - decision 1 (Q1.a1), «Yes, start it now»;
  - the controller's brief (r11);
  - the controller's ruling Q2.a1: no app capture now. The verdict must say what the new fields have to show to rule
    our session handling in or out. If they leave it undecided, the capture comes back to him as a question.
- W-37's spec (`docs/superpowers/specs/2026-12-13-w37-camera-drops-design.md`): §11 names this spike, and its
  follow-ups F1-F5 are on this card.
- W-33's spec (`docs/superpowers/specs/2026-12-09-hub-login-limits-design.md`): the ladder, D3b and the ceiling.

Base: origin/main 72019c7 (W-37 merged and deployed as hub snap x5). Versions: library pyEzvizApi 2.0.0 (the hub's
copy hashes the same as the wheel), go2rtc 1.9.14.

Names here are cam1 (the terrace camera, a C3W) and cam2 (the porch camera, a CV310) only. No address, serial,
login, network name or MAC appears in this file.

## 1. Problem

He asked us to solve the drops. His point (12-17): both cameras stream fine through the EZVIZ cloud and the app's
LAN view on port 8000, so the suspect is our own session route, not the Wi-Fi. W-37 shortened each drop and wrote
down why each session ends; it did not stop the drops. This spike reads two days of those causes and compares our
session with the app's.

## 2. What the hub shows (the findings, in short)

The window is 12-18 23:10Z to 12-20 23:03Z. It leaves out each camera's long outage: cam2's router block, and cam1's
17-hour unreachable spell, whose cause is unknown.

- **cam1 loses sessions while streaming.**
  - 28 ended streaming sessions: 14 `tmo`, 12 `out_idle`, 1 `rst`, 1 `protocol_fail`.
  - Their lengths run from 17 s to 3.9 h (median 14 min), with no fixed period.
  - No `ka`, `fin`, `eof` or `output_end` end appeared.
- **cam2 fails while starting.**
  - 10 starts failed before publishing: 9 `rst` and 1 `tmo`. Of the 9 resets, 8 came after all eleven start
    connections, in the keyframe read or the first media read.
  - Its streaming sessions last: median 50 min, longest 9.5 h.
- **E1.** After 22 of cam1's 28 streaming ends, W-34's logout could not even connect a new TCP socket within 1.5 s
  (`tmo`, not sent); for cam2 it was 6 of 9. About 60 s later cam1's next login worked at once (18 of 18, median
  0.94 s).
- **E2.** The other camera kept streaming over the same hub link through every drop where that could be checked: 19
  of 19 for cam1's drops, 9 of 9 for cam2's.
- **E3.** cam1's live socket receives 1.53 % of its segments out of order, against cam2's 0.05 %: packet loss on the
  path from cam1.
- **E4.** cam2's failed starts were slow before our protocol said anything. The TCP handshake took 38-4,813 ms
  (published starts: median 8 ms), the login 1.3-19.3 s, and the plan's ten steps 3.5-52 s (published: 0.18 s).
- **The ceiling.** After cam1's 26 measurable drops, 18 were dark for 67-77 s each. The other 8 hit the 3-an-hour
  ceiling and were dark for 261-3,407 s each: 92 % of the dark after drops.

## 3. The verdict, and what would change it

**Verdict (D1): not ours, on the evidence so far.**
- cam1's streaming drops come from the camera's side of the link, most likely a lossy hop: the camera stops taking
  connections when the stream dies (E1), the hub link stays up (E2), and its socket loses packets (E3).
- cam2's failed starts come from the camera being slow or refusing while it starts (E4).
- **Not proven:**
  - E3 is one snapshot of one healthy session.
  - The hub cannot tell a weak link from a camera that stalls.
  - The app's own behaviour on a long session is not measured (Q2.a1: not now).

**The rule that settles it on the next read (D1, S9).** It applies to one camera's streaming drops over a read of
at least one evening with **at least 10 streaming drops**, using the two new fields (§5.1, §5.2) and the existing
logout record.

| | ours is **ruled out** when all of these hold | ours is **ruled in** when any of these holds |
|---|---|---|
| who closed the session | at least 60 % of the streaming drops are followed by a logout `tmo` that was never sent (the camera took no new connection) | at least half of the streaming drops end `fin`, `rst` or `dev` **and** their logout is answered (`ok` or `nak`, sent): the camera was up and closed us |
| our keepalives | no `ka` end | any `ka` end |
| session length | no length shared by half the drops | at least half the streaming sessions end within ±10 % of one length (a counter or index fault) |
| where it broke | `at` is `media.read` on every streaming drop that carries a library error | — |
| the link | the camera's out-of-order rate over its ended sessions (`net.ooo` / `net.si`) is at least 3 times the other camera's | the camera's out-of-order rate is no higher than the other camera's **while** the drops go on |

- **Neither set holds:** the read is **undecided**. The app capture (§11) comes back to him as a question, with that
  read as the reason (Q2.a1).
- **cam2's starts:**
  - Camera side when at least 2/3 of its failed starts had a login TCP connect over 150 ms (the slowest published
    start in this read took 154 ms).
  - Ours to look at when at least 2/3 of them connected within 150 ms **and** they share one `at` value.

On today's data, cam1 meets the "ruled out" column: 79 % logout `tmo` unsent, no `ka`, lengths spread over three
orders of magnitude, out-of-order 30 times cam2's from one snapshot. The only gaps are `at`, which does not exist
yet, and a per-session out-of-order count. cam2's starts meet "camera side": 10 of 11 connects took over 150 ms.

## 4. Our session against the app's

- **The start sequence is the app's.**
  - The library's built-in plan says it "mirrors the EZVIZ Android app's HCNetSDK LAN preview sequence observed
    against the Husky camera" (library `streaming/local/session.py:397-409`).
  - The plan is a login, then five capability probes, a 0x111050 control, play-login, the media socket, keepalives
    and an I-frame request, each step on its own connection.
  - We use it unchanged except for the length of the keepalive list (`camera.build_plan`, W-23 P5).
- **What differs:**
  - **Keepalives.** The app's capture had 6 keepalives; we send 4,320, every 5 s, with the same addend pattern.
    W-23's gate GA ran 63-minute sessions on both cameras with 0 keepalive failures, and no `ka` end has appeared.
  - **Session length.** Ours runs for hours; the app's runs for minutes while someone watches. A stall that ends our
    session shows in the app as a short freeze and a quiet reconnect.
  - **The read timeout.** Ours is 10 s; the app's is not known.
  - **What a stall costs.** With us: a session end, a 60 s rung, a login and, under the ceiling, up to an hour dark.
- **Why no protocol change (D2).** None of the end causes points at the plan, the keepalives or the timeout:
  - no `ka`, no `fin`;
  - the camera unreachable right after the drop;
  - no fixed length.

  A longer read timeout (say 14 s) would ride out only silences between 10 and 14 s, because go2rtc drops the
  publish after 15 s with nothing to read (W-37 §2). The logout shows the camera unreachable at that moment anyway.
  So we change nothing in the session until the S9 read says otherwise.

## 5. Design

### 5.1 `at`: where the library error was raised

- **The function.** `camera.where(exc) -> str | None` walks the exception chain as `cause()` does (Python's display
  rule, W-37 D12). It looks only at the text of each `PyEzvizError` link. It returns the first value it can read from
  a **closed set**, so it never copies text from the message:

  | the library's message (2.0.0) | `at` |
  |---|---|
  | `… step N '<name>' … send failed` (the connect is inside the send) | `<name>.send` |
  | `… step N '<name>' … response R failed` | `<name>.read` |
  | `… step N 'media' … first media read failed` | `media.first` |
  | `… step N 'media' … media drain failed` | `media.drain` |
  | `… media packet read failed` (the P3 read loop, `session.py:1443`) | `media.read` |
  | anything else | `other` |

  - `<name>` must be one of the plan's ten step names: `control-0` … `control-5`, `control-111050`, `play-login`,
    `media`, `keyframe`. A name outside that list gives `other`.
  - The messages and step names come from `session.py:607-621`, `:1046-1082`, `:1203`, `:1250` and `:1443`.
- **It never raises (as `cause()`, W-37 D11).** Any exception inside it gives `other`. The call site guards it again.
- **Where it is set.**
  - `main.Helper.run`'s `except Exception` branch sets `self.at = camera.where(e)` next to `self.why`, for
    `session_end` and `protocol_fail` once logged in. For a P1 `net_fail` it sets `at = "login"`.
  - It is not set on `auth_fail`, on the watchdog ends (`out_idle`, `no_video`, `ka`, `eof`, `output_end`), or on a
    SIGTERM's `start_timeout` or `stop`. Those carry their own why or none.
  - `end()` writes `r["at"]` only on the end it was set for, by the same event check `_why` uses (W-27 D5).
- **What it adds over `st`.** `st` shows that a start ended after the eleventh connection with no packet. It cannot
  say whether the keyframe socket or the media socket was reset. `at` says so in one word (`keyframe.read` or
  `media.first`), which decides whether cam2's resets are about the I-frame request (§11).

### 5.2 `net`: the media socket's TCP counters at the end

- **The function.** `camera.tcp_counters(sock) -> dict | None` reads `getsockopt(IPPROTO_TCP, TCP_INFO, 256)` and
  returns six integers from Linux's `struct tcp_info` (`include/uapi/linux/tcp.h`):

  | key | field | offset | why |
  |---|---|---|---|
  | `ts` | `tcpi_state` (u8) | 0 | 1 = established, 7 = closed (an RST), 8 = close-wait (the camera sent a FIN) |
  | `lr` | `tcpi_last_data_recv`, ms | 52 | how long the socket had been silent at the end: a `tmo` near 10,000, an `out_idle` trickle small |
  | `rtt` | `tcpi_rtt` / 1000, ms | 68 | the round trip at the end |
  | `rtx` | `tcpi_total_retrans` | 100 | our own resends (keepalives) on this socket |
  | `si` | `tcpi_segs_in` | 140 | segments received on this socket |
  | `ooo` | `tcpi_rcv_ooopack` | 224 | segments that arrived out of order (Linux 5.4 and later; the hub runs 7.0) |

  - The offsets were checked on the laptop against `ss -tin` for a local socket: `bytes_received`, `segs_in`,
    `data_segs_in`, `rtt` and `snd_wnd` all matched (findings §4 E3 uses the same counters on the hub).
  - It returns `None` when the option fails, the buffer is shorter than 228 bytes, or the socket is closed. Each
    value is clamped to 0..2^32-1. It never raises.
- **Which socket.**
  - `CameraSession._factory` keeps each socket it returns, in call order (W-34 D2 numbering). The media socket is
    call 10, the plan's ninth step `media`. If a call 12 exists (the library's one lazy reconnect, which only the
    media client makes after the plan), that socket is used instead.
  - Control sockets are closed by the library after their step (`session.py:1312`), so they are never read.
- **When.**
  - `CameraSession.__exit__` samples once, before `self._stream.close()`, and keeps the result in `self.net`. A
    second `__exit__` (it is idempotent, R2-N2) does not overwrite a sampled value.
  - Every way out of a session passes `__exit__`: the `with` block, `__enter__`'s own failure path, and `finish()` →
    `_close()`. So `net` is ready before `end()` writes the record.
- **The record.** `end()` writes `r["net"] = self.sess.net` on every end record whose session reached the media
  socket (P2 after call 10, and P3), whatever the event. A `stop` or `start_timeout` gets it too, because it is a
  fact about the socket, not a cause.
- **Privacy.** Six integers under fixed keys. No address, port, serial or message is read or written; the code never
  calls `getsockname` or `getpeername` on that socket. The S1 privacy matrix covers the new keys (§7).

### 5.3 The ledger tool reads both

`tests/hub/ezviz-ledger.sh` prints one more line per camera, after its existing line, so that W-25 rev 13's rewrite
of the `aud` part of the first line does not collide:

`ledger <cam> causes: at_since=<ev+why@at>:<n>,… net_since=n:<k>,ooo_pm:<p>,lr_ge9s:<m>,ts:<state>:<n>,…`

- `at_since` counts the end records since `--since` that carry an `at`, as `ev+why@at`, or `ev@at` when there is no
  why.
- `net_since` summarizes the end records since `--since` that carry a valid `net`:
  - `n` is how many there are;
  - `ooo_pm` is the summed `ooo` × 1000 / the summed `si`, as an integer;
  - `lr_ge9s` counts those with `lr` ≥ 9,000;
  - `ts` counts them by state.
- A `net` that is not a dict of exactly the six integer keys counts as `bad:<n>`. With none, the field is `-`.
- The line holds counts only, and the exit code is unchanged.

### 5.4 The flap ladder (F1)

**What it replaces.**
- Today, any published session resets the ladder (W-33 D3b), so a drop after video always waits 60 s.
- That is right for a camera that streams for a while and drops now and then. On 12-12, though, cam1 ran 1-4 minute
  sessions at up to 20 logins an hour, and his rollback set the ceiling to 3 an hour.
- That ceiling then held cam1 dark for up to 57 minutes (12-20, 17:02-17:57Z), and it caused 92 % of cam1's dark
  after drops in this window.

**The rule (D6).**
- A **short live session** is a session that published and whose end is a camera-side end (T-END *rung*: the
  `_effect` is `rung`), less than `FLAP_SHORT_S` = **300 s** after its `published` record.
- After a short live session, the next attempt waits `FLAP_S[f - 1]`, where `FLAP_S` = **(60, 120, 300, 600)** and
  repeats its last value. The wait is measured from that session's end.
- `f` counts the short live sessions in a row, newest first, within the ledger tail after the last `unlatch`:
  - A session that did not publish is **skipped**: it neither adds to `f` nor ends the run. Its own ladder rung still
    applies.
  - So is a session that ended `stop` or `unknown_end`: a SIGTERM or a dead helper is not the camera flapping.
  - A published session that lasted 300 s or more **ends the run**. The session after it starts again at `f` = 1.
  - So does a gap of `LADDER_RESET_IDLE_S` (3,600 s) or more between two attempts, the same idle reset as the
    ladder.
- `policy.decide` takes `next_allowed = max(now, spacing, cap, wait_end, flap_end)`. Everything else is unchanged:
  - the ladder and D3b;
  - the 60 s spacing between video logins (W-33 D4);
  - the ceiling (W-33 D6, D7);
  - the latch: **an `auth_fail` still latches at once** (W-33 D1);
  - E13: a `stop` after video keeps its spacing-only wait;
  - E17's fixed 60 s.
- New constants in `constants.py`, after `LADDER_RESET_IDLE_S`: `FLAP_SHORT_S = 300` and `FLAP_S = (60, 120, 300,
  600)`, each commented "W-38 D6".

**What it does, in numbers.** I replayed four drop patterns against the repo's own `policy.decide`, in a scratch
script with the rule added as a wrapper. Every attempt goes at the first allowed moment plus 5 s, a start takes 7 s,
and the camera is unreachable for 30 s after a drop:

| drops | today: ceiling 3 | ceiling 60, no flap ladder | flap ladder, ceiling 12 |
|---|---|---|---|
| cam1's 12 observed drops, 12-20 13:38-23:20Z | up 74.5 %, 13 attempts, at most 3 an hour | up 96.8 %, 13, at most 4 | up 96.7 %, 12, at most 3 |
| a drop every 1-4 min for 3.5 h (like 12-12) | up 6.4 %, 12, at most 3 | up 40.0 %, 74, **at most 24** | up 8.5 %, 22, at most 9 |
| a drop every 10 min for 24 h | up 33.6 %, 72, at most 3 | up 88.0 %, 145, at most 7 | up 88.0 %, 145, at most 7 |
| a drop every 30 min for 24 h | up 96.0 %, 49, at most 3 | the same | the same |

- **What the table shows.** The flap ladder keeps a 12-12-like spell to at most 9 logins an hour, where the ceiling
  alone at 60 allowed 24. It never holds a camera dark for an hour as today's 3 did: its longest wait is 600 s, plus
  the ceiling if 12 attempts fall in one hour. A camera that drops every 10 minutes or less often loses nothing
  against a ceiling of 60.
- **Rejected alternative: the plain short-session ladder.** A short live session climbing the existing ladder (60,
  300, 900) with a 600 s threshold was up only **24.6 %** on the 10-minute pattern, worse than today's 33.6 %. A
  9.9-minute session counted as short, so the camera climbed to the 900 s rung. Hence the shorter threshold and the
  gentler steps.
- **Flat ceilings.** A flat 6 gave 74.9 % on the 10-minute pattern; a flat 12 allowed 12 logins an hour in the
  spell. Both still hold dark when a burst fills the hour (D6).

**The ceiling on the hub (D7, his call).**
- The code's default stays 60 (W-33 D6). The hub runs 3 by his rollback (`snap set frigate ezviz.logins-per-hour=3`,
  `limits.json`).
- This design **recommends 12** with the flap ladder. The flap and main ladders alone stay under it, except a pattern
  that alternates a short live session with a failed start (about 11 an hour). So 12 is a seatbelt that seldom binds.
- Setting it is a hub change: it needs his own go, named in the deploy ask, exactly as the W-37 plug did (W-37 D7).
  Until he says so, the hub keeps 3, and the flap ladder still shortens what the ceiling allows.

### 5.5 F2: the VM and smoke harnesses connect system-observe

W-37 added the `system-observe` plug to the frigate app, and the hub connects it by hand. Three harnesses still
connect only the older list, so no laptop or VM run boots Frigate with the plug connected:
- **`tests/arm64-vm/battery.sh`.** The plug lists at `:173`, `:177`, `:179`, `:181` and `:184` gain
  `system-observe`, and `:190`'s pass line says "5 plugs connected".
- **The VM's stub.** `tests/arm64-vm/fixtures/stub/bin/snap:27` gains it too. `tests/arm64-vm/battery.test.sh:40,60`
  expect "5 plugs".
- **`tests/spike-smoke.sh:513` and `:644`.** Each gains `snap connect $SNAP_NAME:system-observe 2>/dev/null || true`
  next to its `mount-observe` line, with the same one-line comment style.
- **`tests/m9-rehearsal.sh:89`.** It gains `snap connect "$S:system-observe" 2>/dev/null || true`.
- **A new structural test, `tests/harness-plugs.test.sh`.** In each of the three harness files (and the stub), every
  line or list that connects `mount-observe` must also connect `system-observe`. It also checks that `system-observe`
  is still in `apps.frigate.plugs` in `snap/snapcraft.yaml`, so the test dies with the plug.

### 5.6 F3: wording fixes

- **`docs/w37-findings.md:15`.** The person's name in "which camera … means" becomes "the operator". The repo is
  public; no person's name belongs in it.
- **`docs/w37-findings.md:62-63`.** The sentence that begins "If they prove it, the real fix is cam1's Wi-Fi" (it
  also names him) goes, because it concluded a fix against the W-37 ruling S-R1. In its place: "Which side ends the
  sessions is W-38's question (`docs/w38-findings.md`)."
- **The W-37 spec, §1 lines 68-69.** "(D15's wording predates these facts; this section's reading is the current
  one, and D15 is unchanged as the brief requires.)" becomes "(D15 was reworded in rev 2b to match this reading;
  W-38 reads the causes.)" That was the reviewer's n6.
- **The W-37 spec, D11.** One dated note: "W-38 D10 (2026-12-21): an errno with no name no longer stops the walk; the
  link is skipped, and `other` comes only when no link is recognized."
- **Four other docs** name him (`docs/superpowers/plans/2026-12-10-w34-start-timeouts.md:171, 3092, 3096, 3137`,
  `docs/superpowers/plans/2026-12-11-hub-camera-audio-rev9.md:2643`). They are outside this card's scope and are
  recorded as a follow-up for the controller, not edited here.

### 5.7 F4: `cause()` skips an unnamed errno

- **The change.** `camera._why_of` changes `errno.errorcode[e.errno]` to `errno.errorcode.get(e.errno)`. An OSError
  whose errno has no name then gives `None` for that link, and the walk goes on to deeper links.
- **Today.** The `KeyError` leaves the loop, and `cause()`'s own catch returns `other` for the whole chain. So
  `PyEzvizError ← OSError(9999) ← TimeoutError` gives `other` today, and `tmo` after.
- **What stays.** A chain whose only recognized-looking link is the unnamed errno still gives `other`; the existing
  test at `tests/ezviz/test_camera.py:135` keeps passing. An unhashable errno still raises `TypeError` inside
  `.get()`, which `cause()`'s catch turns into `other` (D11 unchanged).

### 5.8 Item 6 and F5: explained, no change

- **Item 6.** The porch camera made no login on 12-18 from 12:32Z to 23:01Z because it held **one session for
  37,721 s**: published at 12:32:17Z, `session_end` at 23:00:51Z (findings §7). Nothing to fix.
- **F5.** The terrace camera's 17 hours of `net_fail+EHOSTUNREACH` (53 attempts, ARP unanswered) began with a
  streaming `tmo`, the same shape as the porch camera's router block.
  - The hub stayed associated and its gateway probe stayed `ok`. So the camera left the network: off Wi-Fi, a
    changed address, or a block.
  - Which of those is for his router's log (card Q4). The helper's behaviour was bounded: about one attempt every
    15 minutes, no latch.
  - No code change (D11). An alert when a camera stays unreachable belongs to the separate latch and health-alert
    wish that W-37 §11 named.

## 6. Order with W-25 rev 13

W-25 rev 13 is still paused on `feat/w25-rev13` (d6e23c2). Against its base a4c83ef, it touches four files this
design also touches:

| file | rev 13 | this design | overlap |
|---|---|---|---|
| `constants.py` | lines after `NO_VIDEO_S`, and the `AUDIO_*` block | `FLAP_*` after `LADDER_RESET_IDLE_S` | none |
| `main.py` | `END_KEYS`/`AUD_KEYS` at the top, `_audio_end`, `_aud` | `run()`'s except branch and `end()`'s record | none |
| `tests/hub/ezviz-ledger.sh` | the `aud` part of the camera line | a new second line (§5.3) | adjacent |
| `tests/hub/ezviz-ledger.test.sh` | its `aud` cases | new fixture lines for `at` and `net` | adjacent |

- `camera.py`, `policy.py`, `test_camera.py`, `test_policy*.py` and the harnesses are not in rev 13.
- **Build on main now (D13).** Rev 13 takes this in when it merges main, as it does W-37.

## 7. Tests (written first, TDD) and the mutants that must die

New tests go in new files, `tests/ezviz/test_camera_w38.py` and `tests/ezviz/test_policy_w38.py`, plus fixture lines
in `tests/hub/ezviz-ledger.test.sh`. Existing tests are edited only where §5 moves an expected value.

**`at` (§5.1):**
- One case per row of the table, built as the library builds it: `PyEzvizError(f"HCNetSDK command-port step 10
  'keyframe' frame 1 command 0x90100 response 1 failed: …") from ConnectionResetError()` gives `keyframe.read`.
  Likewise `control-0.read`, `media.first`, `media.drain` and `media.read`, and `play-login.send` for a connect
  failure.
- An unknown step name (`'nope'`) gives `other`, and so does a message with an address-like tail. The output is
  always in the closed set (a property test over random tails).
- A chain whose top is not a `PyEzvizError` but has one beneath it: the walk finds it.
- `where()` never raises: a link whose `__str__` raises gives `other`.
- In the helper, a raising `camera.where` stub still writes the end record with `at` `other`.
- End to end with the fake camera:
  - `close_after_s` gives `session_end+fin@media.read`, and the RST case `session_end+rst@media.read`.
  - `stall_after_s` gives `session_end+tmo@media.read`.
  - A new fake-camera option, `--reset-step NAME` (RST on that step's socket instead of answering), gives
    `session_end+rst@keyframe.read` for `keyframe` and `@control-3.read` for `control-3`.
- **Mutants:** the raw step text copied into `at`; `media.first` mapped as `media.read`; `where()` without its own
  catch; `at` written on a `stop`.

**`net` (§5.2):**
- `tcp_counters` on a local connected socket pair after 1 MB has been sent: `si` and `rtt` equal what `ss -tin`
  prints for that socket (skipped if `ss` is missing), `ts` is 1, and `lr` is under 1,000.
- After the peer closes, `ts` is 8. After an RST (`SO_LINGER` 0 on the peer), `ts` is 7.
- On a closed socket, or with `getsockopt` raising, it returns `None`.
- In the helper with the fake camera:
  - a `stall_after_s 3` end has `net.lr` ≥ 9,000 and `net.ts` 1;
  - a `close_after_s` end has `ts` 8;
  - a P2 end before the media step has no `net`;
  - a P3 `stop` has `net`.
  - The record's `net` has exactly the six integer keys.
- The S1 privacy matrix (`test_helper_s1.py`) adds `at` and `net` ends. Its check that stderr and the ledger hold
  neither the camera's host nor its port covers them.
- **Mutants:** `ooo` read at offset 228; `lr` read at offset 48; sampling after `close()` (always `None`); the
  socket chosen as call 11 (keyframe) instead of 10.

**The flap ladder (§5.4), in `test_policy_w38.py`:**
- One short live session (44 s after `published`) after a long one waits 60 s from its end. Then 2 in a row wait
  120, 3 wait 300, 4 wait 600, and 5 also wait 600.
- A published session of 300 s or more between them restarts the count: the short one after it waits 60.
- Boundary: 299.9 s is short and 300.0 s is not.
- Failed starts between short live sessions neither add nor reset. When their own rung is longer, it wins: the
  maximum of both.
- A `stop` 11 s after `published` neither counts nor waits: E13's 60 s spacing only. A `stop` loop at ceiling 60
  stays at one a minute, as W-33 §4 has it.
- A 3,600 s gap between attempts restarts the count.
- An `unlatch` cuts the count (the tail rule).
- An `auth_fail` after four short live sessions latches at once.
- The 12-12-like pattern (drops every 1-4 min for 3.5 h, seed fixed in the test) gives at most 9 attempts in any
  hour at ceiling 60.
- **Mutants:** `FLAP_SHORT_S` = 600; a failed start ending the run; no idle reset; `FLAP_S[f]` instead of
  `FLAP_S[f-1]`; `stop` counted as short; the count over `every` instead of the tail after `unlatch`.
- **Existing tests whose expected value moves.** The plan lists every test whose ledger holds two or more short live
  sessions in a row, ending in a camera-side end. Each such wait moves from 60 s to D6's value. Each move is named in
  the plan, with its reason.
  - The known unaffected ones are `test_E13_stop_after_published_has_no_wait_but_spacing`,
    `test_E14_session_end_after_published_is_rung` and `test_D3b_a_published_session_resets_the_ladder_to_60`
    (one short live session: 60 s either way), plus `test_fourth_attempt_in_60_min_refused` (stops).

**The ledger tool (§5.3):**
- Fixture lines:
  - a `session_end` with `why` `rst` and `at` `keyframe.read`;
  - a `session_end` with `why` `tmo`, `at` `media.read` and a `net`;
  - an end with a bad `net`.
- The test checks `at_since=session_end+rst@keyframe.read:1`, `ooo_pm`, `lr_ge9s`, `bad:1`, and that the first line
  is unchanged.
- **Mutant:** `ooo_pm` computed over all records instead of those since `--since`.

**F2:**
- `tests/harness-plugs.test.sh` passes. Its mutant, `system-observe` removed from any one harness, fails.
- `battery.test.sh` expects "5 plugs".

**F4:**
- `PyEzvizError ← OSError(9999) ← TimeoutError()` gives `tmo`.
- `PyEzvizError ← TimeoutError() ← OSError(9999)` gives `tmo` (the unnamed deepest link is skipped).
- The existing single `OSError(9999)` case still gives `other`.
- **Mutant:** `errorcode[...]` restored.

**Docs:** the canary grep (`192.168`, MAC patterns, his names, the network name) finds 0 hits in every changed doc.

## 8. Acceptance steps

- **S1** Agent: the `at` tests in `tests/ezviz/test_camera_w38.py` and the helper and fake-camera cases pass, and
  each `at` mutant in §7 is killed.
- **S2** Agent: the `net` tests pass on the runner (`ss` present), including the `ss` comparison, the FIN (8) and RST
  (7) states and the helper cases, and each `net` mutant in §7 is killed.
- **S3** Agent: the S1 privacy matrix in `test_helper_s1.py`, with the new `at` and `net` ends, finds neither the
  fake camera's host nor its port in stderr or the ledger.
- **S4** Agent: the flap-ladder tests in `tests/ezviz/test_policy_w38.py` pass, and each flap mutant in §7 is killed.
  Every moved existing test is listed in the plan with its old and new value; the 12-12-like case gives at most 9
  attempts in any hour.
- **S5** Agent: `tests/hub/ezviz-ledger.test.sh` passes with the new fixture lines; the first line of each camera is
  byte-identical to main's for the old fixtures; the mutant is killed.
- **S6** Agent: `tests/harness-plugs.test.sh` and `tests/arm64-vm/battery.test.sh` pass, and the harness mutant is
  killed. The F4 tests pass, and the `errorcode[...]` mutant is killed.
- **S7** Agent: the F3 edits are in place, and the canary grep finds 0 hits in `docs/w37-findings.md`, the W-37 spec,
  this spec and `docs/w38-findings.md`.
- **S8** Agent: the whole suites are green on the branch through the runner (`tests/ezviz`, `serve-ezviz.test.sh`,
  `serve-ezviz-audio.test.sh`, `tests/hub/*.test.sh`, `tests/m9-packaging.test.sh`, `tests/arm64-vm/*.test.sh`), and
  shellcheck 0.11 is clean on the changed shell files.
- **S9** Agent (the controller, on the hub, after the deploy and his go; then after the first evening with at least
  10 streaming drops on cam1, or a week, whichever comes first):
  - With `tests/hub/ezviz-ledger.sh --since <deploy>` and `docs/w38/analyse.py`, every streaming end that carries a
    library error has an `at`, and every end past the media socket has a valid `net`.
  - Apply §3's rule to cam1's streaming drops and to cam2's starts, and report each verdict as **ruled out**, **ruled
    in** or **undecided**, with the counts behind each cell. Undecided brings back the app-capture question (Q2.a1).
  - cam2's pre-publish `rst` ends, split by `at` (`keyframe.read` against `media.first`).
  - The dark after each streaming drop: with the ceiling in effect at 12 or more (D7), no drop is dark longer than 15
    minutes while the camera answers (no `net_fail` in between); at a lower ceiling, the drops the ceiling held are
    counted apart. The most attempts in any hour stays within the ceiling in effect.

No step needs his eyes, ears, voice or fingerprint. His go is needed for the deploy and for the ceiling (D7), which
are not acceptance steps.

## 9. Decisions record

- **D1. The verdict: not ours on the evidence so far. A fixed rule (§3) decides it on the next read.**
  *Why:*
  - For cam1's streaming drops, a new connection also fails right after them (E1, 22 of 28), the hub link carries
    the other camera through them (E2, 19 of 19), and cam1's socket loses packets (E3, 30 times cam2's).
  - For cam2's starts, the TCP handshake is slow before our first byte (E4, 10 of 11 over 150 ms).
  - A fault in our session would show as the camera closing a session while it still accepts connections, as `ka`
    ends, or as a fixed session length. None appears.
  - A written rule turns "not proven" into a check the controller can run, as Q2.a1 asks.
- **D2. No change to the session protocol, the plan, the keepalives or the read timeout.**
  *Why:*
  - Nothing in the end causes points at them (§4).
  - A longer timeout would ride out only silences of 10-14 s, because go2rtc drops the publish at 15 s, and the
    camera is unreachable at the end anyway (E1).
  - Changing the protocol without a target would cost test effort and logins and prove nothing.
- **D3. Record `at`, the library step where the error was raised, as a closed-set word on `session_end`,
  `protocol_fail` and P1 `net_fail` ends.**
  *Why:*
  - `st` cannot tell a reset keyframe socket from a reset media socket, and 8 of cam2's 9 start resets sit exactly
    there.
  - Parsing the library's message into a closed set keeps the record free of message text, addresses and serials.
  - It never raises, for the same reasons as `cause()` (W-37 D11).
- **D4. Record `net`, six TCP_INFO integers of the media socket, on every end past the media socket.**
  *Why:*
  - E3 rests on one `ss` snapshot. Per-session counters at every end show whether the drops come with packet loss
    (`ooo`/`si`), how long the socket had been silent (`lr`), and whether the camera reset it, closed it, or neither
    (`ts`).
  - Those are the facts §3's rule needs.
  - Fixed offsets in a stable Linux uapi struct, checked against `ss` (§5.2), and integers only.
- **D5. The ledger tool prints `at` and `net` on a second line per camera.**
  *Why:* the controller's S9 read needs them in counts. A separate line keeps W-25 rev 13's rewrite of the first
  line conflict-free (§6).
- **D6. The flap ladder: after a short live session (a camera-side end within 300 s of `published`), wait 60, 120,
  300, then 600 s for each one in a row. Everything else in the policy is unchanged, the auth latch included.**
  *Why:*
  - The flat ceiling caused 92 % of cam1's dark after drops (up to 57 minutes at once).
  - Without it, a 12-12-like spell ran 20-24 logins an hour.
  - The flap ladder bounds that spell to about 9 an hour by pacing the short sessions themselves.
  - It leaves a camera that streams 10 minutes or more between drops as it is today (88 % up on the 10-minute
    pattern, 96.7 % on the real evening, §5.4).
  - The plain short-session ladder (60/300/900 after < 600 s) was rejected: it did worse than today on 10-minute
    drops.
  - `stop` and `unknown_end` are left out, so a go2rtc restart keeps W-23 S2's no-gap rule (E13), and a dead helper
    keeps E17's fixed 60 s.
  - The auth latch stays because it is the one danger everyone agrees on (W-33 D1).
- **D7. Recommend a hub ceiling of 12 with the flap ladder. Setting it is his call, named in the deploy ask.**
  *Why:*
  - The flap and main ladders alone stay under 12 an hour, except a rare alternating pattern (about 11), so 12 is a
    seatbelt that seldom binds.
  - 3 holds dark for an hour.
  - The ceiling is his setting (W-33 D7) and a hub change, which needs his own go (as W-37 D7).
- **D8. Connect system-observe in the VM, smoke and rehearsal harnesses; add a structural test.**
  *Why:*
  - W-37's plug is otherwise first exercised on the hub, never in a laptop or VM boot (W-37 F2).
  - The structural test ties the harness lists to the snap's plug list, so the next plug cannot be forgotten the
    same way.
- **D9. Wording fixes in W-37's findings and spec; other docs that name him are a follow-up.**
  *Why:*
  - The repo is public.
  - W-37's findings concluded a fix against the S-R1 ruling.
  - The W-37 spec's §1 note contradicts its own rev 2b.
  - The other docs are outside this card (the brief's F3 names only W-37's).
- **D10. `cause()` skips an errno with no name instead of giving up.**
  *Why:* a deeper recognized link (`tmo` under an odd wrapper) is then not lost. `.get()` is the smallest change, and
  W-37 D11's never-raises property is kept by the same catch.
- **D11. Item 6 and F5 need no code. F5's cause is for his router's log (Q4).**
  *Why:*
  - Item 6 was one 10.5-hour session (findings §7).
  - F5's shape matches the router block exactly. The hub stayed associated, and the helper stayed bounded: about 4
    attempts an hour, no latch.
  - An unreachable-camera alert belongs to the separate alert wish (W-37 §11).
- **D12. No change for cam2's poor starts about 60 s after a drop.**
  *Why:*
  - 0 of 5 on x5, and 35 % over the whole ledger, against 62 % at 5-15 minutes: suggestive, but small and not
    monotonic (findings §9).
  - `at` and `net` show whether the camera still holds the dead session.
  - A per-camera first rung would cost cam1, whose 60 s restarts publish 77 times out of 79.
- **D13. Build on main now (72019c7, or main when the build starts).**
  *Why:* rev 13 is paused. The overlap is four files with no shared hunk (§6), and he asked for the camera first.

## 10. What the build does not change

- The ledger's existing keys and their writers.
- `classify()`, `cause()`'s other rules, and the watchdogs (`out_idle`, `no_video`, `ka`, `eof`, `stall`).
- The ladder, D3b, the spacing, the ceiling code and its default, the latch.
- go2rtc, Frigate, the snap's plugs, and the hub's settings. The ceiling is his (D7).

## 11. Out of scope, and the next steps

- **The app capture** (Q2.a1: not now).
  - Method: he holds the app's LAN view of the terrace camera for 30+ minutes while his phone, or his router's packet
    capture, records the app's traffic.
  - It shows the app's keepalive cadence and addends past 30 s, its read timeout, and whether it reconnects silently
    through a drop.
  - It comes back to him as a question only if S9's read is **undecided**, with that read as the reason.
- **If S9 rules cam2's resets to `keyframe.read`:** a later wish can try a non-fatal keyframe step. The plan is ours
  to build (`camera.build_plan`), so it could drop the I-frame request and wait for the camera's own next IDR. That
  costs up to one GOP at each start. Not now: `at` must show it first.
- **If S9 rules cam1's drops to the link:** improving the terrace camera's Wi-Fi is his, not ours (no camera or Wi-Fi
  changes, W-37 scope).
- **An alert when a camera latches or stays unreachable** (the separate wish W-37 §11 named).
- **The four other docs that name him** (§5.6): a follow-up for the controller.
- **RST on the porch camera "soon after a drop"** (D12): read again after S9.

## 12. Change log

**rev 1 (2026-12-21):** first version, from the findings at a00bbc8.
