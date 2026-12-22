# W-38: who ends the camera sessions, end-record fields to prove it, and a flap ladder instead of the flat ceiling (design)

Status: rev 5, 2026-12-21. Class: **spike**, turning into a **bounded** build: three small end-record fields, one policy
rule, one ledger-tool line, and four small leftovers. The change log is §12.

Basis:
- The findings, `docs/w38-findings.md`, on this branch. Every number here comes from there. `docs/w38/analyse.py`
  re-derives the ledger and journal counts from copies of the two ledgers and a journal extract, and
  `docs/w38/replay.py` the flap-ladder and ceiling figures (labels [A]-[K] and [R0]-[R5]).
- The independent review of rev 1 (slot 2, `docs/superpowers/reviews/2026-12-21-w38-spec-review.md` at 2db50eb on
  its own branch): approve with changes R1-R8, all taken in rev 2 (§12).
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
  - Their lengths run from 17 s to 3.9 h (median 14 min, mean 37 min), with no fixed period (E5).
  - No `ka`, `fin`, `eof` or `output_end` end appeared.
- **cam2 fails while starting.**
  - 10 starts failed before publishing: 9 `rst` and 1 `tmo`. Of the 9 resets, 8 came after all eleven start
    connections, in the keyframe read or the first media read.
  - Its streaming sessions last: median 50 min, longest 9.5 h.
- **E1.** After 22 of cam1's 28 streaming ends, W-34's logout could not even connect a new TCP socket within 1.5 s
  (`tmo`, not sent); for cam2 it was 6 of 9. About 60 s later cam1's next login worked at once (18 of 18, median
  0.88 s). The camera was unreachable for about a minute; E1 does not say why.
- **E2 (not the hub).** The other camera kept streaming over the same hub link through every drop where that could
  be checked: 19 of 19 for cam1's drops, 9 of 9 for cam2's. This rules out the hub and the shared path, not our
  protocol.
- **E3.** Over each connection's life, cam1's live socket received 1.5-1.6 % of its segments out of order, against
  cam2's 0.05-0.06 % (two reads, 21 minutes apart): packet loss on the path from cam1. In one 30 s window between
  reads the order flipped, so only sums over whole sessions compare.
- **E4.** cam2's failed starts were slow before our protocol said anything. The TCP handshake took 38-4,813 ms
  (published starts: median 8 ms), the login 1.3-19.3 s, and the plan's ten steps 3.5-52 s (published: 0.18 s).
- **E7 (a second problem, not about who ends a session).** In 9 of cam1's 20 live sessions that the journal covers
  with a window of 30 s or more, Frigate's watchdog found nothing to decode for 20 s, at least once a minute on
  average, while our session was up. That happened in none of cam2's 3. Our own `no_video` and `out_idle` watchdogs
  stayed quiet, so access units kept flowing; what Frigate lacked was a keyframe to start from. Three explanations
  fit, with different owners, and none is decided: the camera drops frames; its keyframe interval is long at those
  times (then ours to fix: ask for keyframes again); or our reassembler drops a keyframe on an RTP sequence gap.
- **E8.** cam1's drop rate falls as a session ages: 4.55 per streaming hour in the first 5 minutes, 1.87 at 5-30
  minutes, 0.75 at 30-120 minutes and 0.61 after that. By clock it is highest in the evening (1.93 per streaming hour
  at 16-24Z, 0.95 at 06-16Z).
- **The ceiling.** After cam1's 26 measurable drops, 18 were dark for 67-77 s each. The other 8 hit the 3-an-hour
  ceiling and were dark for 261-3,407 s each: 92 % of the dark after drops.

## 3. The verdict, and what would change it

**Verdict (D1): not our protocol; something on the camera's side ends the sessions. Not yet decided between the
camera's Wi-Fi hop and the camera itself.**
- **cam1's streaming drops.**
  - The camera stops taking even a new connection when the stream dies (E1).
  - Its socket loses packets (E3).
  - Drops come in bursts by the clock and hit young sessions most (E8), which a fault that builds up in our long
    session would not do.
  - A fault in our protocol would show as a camera that closes or resets the session while it still answers, as
    `ka` ends, or as a fixed session length. In 28 drops there was one such end (12-20 17:02:46Z: `rst`, logout `ok`
    in 24 ms), no `ka` and no fixed length.
- **cam2's failed starts.** The trigger is on the camera's side: the TCP handshake is slow before our first byte
  (E4). Whether our start copes with a slow camera as well as the app's is **open**: on x5, all 5 cam2 starts that
  came about 60 s after a drop failed (findings §9).
- **The hub** is not the cause (E2).
- **Not decided:**
  - whether the hop or the camera stalls first (the hub cannot see the camera's Wi-Fi);
  - whether a camera that stalls on its own would stall less under the app's short views. E8 points against our long
    sessions wearing it down, but over 28 drops;
  - the app's own behaviour at a drop (not measured; Q2.a1: no capture now).

**The rule that settles it on the next read (D1, D14, S18).** It is applied per camera to its streaming drops, over at
least one evening and at most a week from the deploy, using the new fields `at` and `net` (§5.1, §5.2), the logout record and
the [I] table of `docs/w38/analyse.py`. A **streaming drop** is a published session that ended with a camera-side end
(T-END rung). It has three outcomes, and a fourth for a thin read:

| outcome | it holds when | what follows |
|---|---|---|
| **ours: protocol** | any one of: (a) at least half the streaming drops end `fin`, `rst` or `dev` **and** their logout was answered (`ok` or `nak`, sent): the camera was up and closed us; (b) any `ka` end; (c) at least half the streaming sessions end within ±10 % of one length | a design wish for the step the record names: the keepalive (`ka`), the length (a counter), or the close (`net.ts` 7 or 8 with `at` = `media.read`) |
| **ours: session age** | none of "ours: protocol" holds, and drops rise with session age: the rate over 120 minutes of age is at least twice the rate under 30 minutes, each with at least 2 streaming hours behind it | a design wish for a planned reconnect before the age where the rate rises |
| **the link** | none of the above holds, **and** all of: (a) at least 60 % of the streaming drops are followed by a logout `tmo` that was never sent; (b) the camera's summed `net.ooo` / summed `net.si` over its ended sessions is at least 3 times the other camera's | no session change. The terrace camera's Wi-Fi is his, outside this work (W-37 scope); the flap ladder (§5.4) limits the cost |
| **camera side, cause open** (undecided) | none of the above holds: the camera goes unreachable or stalls, but its loss rate is not clearly above the other camera's, or the signs disagree | **comes back to him as a question** (Q2.a1), with this read as the reason: first the cloud-view check (§11), which needs no capture, then the app capture |
| **too few drops** | fewer than 10 streaming drops in the week | no outcome; the counts are reported, and the read repeats over the next week. It does not reopen the capture question |

- **`at` on streaming drops is a data-quality check, not evidence.** The library raises every P3 read failure at one
  place (`session.py:1443`), so `at` is `media.read` on every streaming drop that carries a library error, whatever
  the cause. S18 checks that it is there. `at` tells causes apart only for cam2's starts.
- **Frigate dark while our session is up (E7)** is a separate question with its own rule, below. It does not change
  the outcome for the drops.
- **cam2's starts** (at least 6 failed starts in the read; otherwise "too few"):
  - **trigger camera side** when at least 2/3 of the failed starts had a login TCP handshake slower than the slowest
    published start of the same camera in the same read;
  - **ours to look at** when at least 2/3 of them handshook within that range **and** they share one `at` value;
  - otherwise undecided, read again. In both cases, whether our start copes with a slow camera as well as the app's
    stays open until a later wish tries a different start (§11).

**The E7 rule: why Frigate starves while a session is up.** Per camera, over the same read. A **starved session** is
a published session that [J] rates (a window of 30 s or more) at one Frigate watchdog line a minute or more; the
others are **fed**. Rates are per minute from `published` to the end. The AU rate is `vid.au` per second.

- **Record quality first.** The camera's fed sessions must show `vid.sk` under 0.1 a minute (median). If they do not,
  the camera numbers its RTP packets in a way the per-type count does not fit (§5.2a), and the "packet gaps" row
  cannot be read: the outcome is **undecided**, with that as the reason.
- **The control for keyframes.** The fed sessions' `vid.kg` must be 20,000 ms or less in at least 2/3 of them. If it is
  not, long keyframe gaps do not starve this camera's readers (Frigate starts from something `kg` does not see), and
  the "long keyframe gaps" row cannot be read: a starved session that reaches it is **undecided**.
  - `kg` is a maximum over the whole session, so one rare gap in a long, healthy session counts as much as a steady
    pattern, and this control may fail on long fed sessions (n14). If the first read shows that, the controller
    reports it and a later revision replaces `kg` here with a count of IRAP gaps over 20 s an hour; nothing is
    built for it now.
- **A session's clock band** is the band (00-06Z, 06-16Z, 16-24Z, as E8) that holds most of its time from
  `published` to the end (n13). The 3.3 h fed cam1 session of 12-20 from 13:38Z, for one, falls in 06-16Z (about
  2 h 20 min of it before 16:00Z).

Each starved session gets the first row that holds, in this order:

| # | outcome | it holds when | what follows |
|---|---|---|---|
| 1 | **packet gaps** | `vid.sk` is 1 a minute or more | the camera's side or the link, like the drops: packets never reached us. No fix is designed now; a later wish may keep what a gapped keyframe still holds |
| 2 | **long keyframe gaps: a keyframe request is the fix to try** | not 1; `vid.kg` is over 20,000 ms | a design wish: ask the camera for a keyframe again when none has come for a while (the library's I-frame request, today sent once at start), or hold the last keyframe for a restarting reader. It helps whatever withheld the keyframe |
| 3 | **fewer frames from the camera** | not 1 or 2; the AU rate is under 80 % of the median of the fed sessions in the same clock band (as defined above) | the camera's side: it sends fewer pictures than it does when Frigate is fed at that time of day. With fewer than 3 fed sessions in the band the session is **undecided** |
| 4 | **downstream** | none of the above | a design wish to look at go2rtc and Frigate's reader, not the camera |

- The camera's outcome is the row that holds for at least 2/3 of its starved sessions. **Undecided** when no row
  reaches 2/3, or a control fails; **too few** with fewer than 3 starved sessions. Either way the read repeats;
  neither comes back to him.
- **Why this order.** Row 1 is a direct count of packets that never arrived, and a lost keyframe packet also makes
  `kg` long, so it goes first. Row 2 comes before the frame rate because a camera that lowers its frame rate at night
  can sit under a daytime median with no loss at all, and a long keyframe gap is what actually starves a restarting
  reader; its follow-up is worth trying whatever the frame rate (R12). Row 3 compares a camera only with itself at the
  same time of day. Row 4 is what is left when every count at our end is normal.
- **Each row can be reached.** Row 1: a camera that skips packets. Row 2: no skipped packets, a keyframe every 30 s.
  Row 3: no skipped packets, keyframes within 20 s, half the evening's usual frames. Row 4: all three normal. The
  E7 tests in §7 build one case of each.
- Today's data cannot apply this rule: `vid` does not exist yet.

**On today's data:**
- cam1 meets "the link" on everything we can count today: 79 % of the streaming drops had a logout `tmo` unsent; no
  `ka`; 1 of 28 `rst` with an answered logout; lengths spread over three orders of magnitude; the rate falls with
  age (4.55 to 0.61 per hour); out-of-order 26-30 times cam2's over each connection's life.
- The gap: the out-of-order count comes from snapshots, not from sums over ended sessions. That is what `net` adds.
- cam2's starts meet "trigger camera side": 10 of 11 failed handshakes were slower than its slowest published one
  (154 ms).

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
  - **Session length.** Ours runs for hours; the app's runs for minutes while someone watches. Short views meet
    drops less often, not never: at cam1's evening rate of 1.93 drops per streaming hour, a 10-minute view meets one
    about a quarter of the time. What the app shows at a drop (a freeze, a quiet reconnect, an error) is not
    measured.
  - **The read timeout.** Ours is 10 s; the app's is not known.
  - **What a stall costs.** With us: a session end, a 60 s rung, a login and, under the ceiling, up to an hour dark.
- **The cloud route shares the camera's hop.** The cloud stream leaves the camera over the same Wi-Fi as ours. If
  the drops come from that hop or from the camera, a cloud view held through an evening burst freezes too. That is a
  check he can make with the app alone (§11).
- **Why no protocol change (D2).** None of the end causes points at the plan, the keepalives or the timeout:
  - no `ka`, and one camera-side close in 28;
  - the camera unreachable right after the drop;
  - no fixed length, and young sessions drop most.

  A longer read timeout (say 14 s) would ride out only silences between 10 and 14 s, because go2rtc drops the
  publish after 15 s with nothing to read (W-37 §2). The logout shows the camera unreachable at that moment anyway.
  So we change nothing in the session until the S18 read says otherwise.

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
  | a P1 `net_fail` (no library message: the login connect failed) | `login` |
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
  `media.first`), which decides whether cam2's resets are about the I-frame request (§11). On streaming drops it is
  always `media.read` (one raise site), so there it only checks the record is whole (§3).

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
  - It returns `None` when the option fails, the buffer is shorter than 228 bytes, or the socket object is closed
    (`fileno()` is -1). A socket in TCP state 7 after an RST still answers TCP_INFO, and the record wants that value.
    Each value is clamped to 0..2^32-1. It never raises.
  - Compare cameras only over sums: `ooo` and `si` summed over a camera's ended sessions. A 30 s window can flip the
    order (findings E3).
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

### 5.2a `vid`: what the helper wrote, per session (R9)

- **Why.** E7 shows Frigate starving while our session is up, and three explanations with different owners fit. The
  helper already sees each RTP packet, each access unit and each keyframe, so five counters at the end tell them
  apart (§3's E7 rule). `net` cannot: it sees bytes, not pictures.
- **The counters.** `au`, `idr` and `kg` are kept in `main.Helper.run`'s packet loop; `sk` and `dr` on the session's
  `annexb.Reassembler`, which is new for each media session (`main.py:100`), read at the end:

  | key | what | how |
  |---|---|---|
  | `au` | access units handed to the output | +1 per `write_au` call (before the first IDR the output drops them, as today) |
  | `idr` | IDR access units handed to the output | +1 per `write_au` with `idr` true (types 19 and 20, the publish point, C16) |
  | `kg` | the longest gap between random-access points, ms | the monotonic time between successive `write_au` calls of an IRAP access unit (any VCL NAL of types 16-21: BLA, IDR or CRA, which a decoder can start from), and at the end the open gap from the last one to the end; 0 before the first |
  | `sk` | RTP packets missing on the video route | in `push_ts`, for every packet `_rtp_of` parsed, right after `_track` and before the parameter-carrier check (R13), the last sequence number is recorded per payload type; the step from the previous one, mod 2^16, is added only for a packet on the video route or on PT 96 while it is held. A step of 1 adds 0; a step of 2 to 1,001 adds step − 1; a step of 0 or of 32,768 or more (a repeat or a step back) adds 0 and keeps the last; a step of 1,002 to 32,767 (a renumbering) adds 0 and moves the last |
  | `dr` | NALs the reassembler threw away whole although no packet was missing | +1 in `Reassembler._no` for `fu_cap`, `plausible` and `short` only; never for `fu_gap` (a missing packet, which `sk` counts), `fu_part`, `held`, `param`, `route`, `frame`, `rtp`, `direct` or `evidence` (states of a healthy stream, `annexb.py:166-171`) |

  - `AccessUnits` marks IRAP beside `idr`, so `kg` sees the keyframes Frigate can start from even if the camera
    sends its periodic ones as CRA (R12); `idr` and the publish point are unchanged.
  - `sk` counts every lost packet wherever it sat in a NAL: a lost first, middle or last fragment, or a lost
    single-packet NAL. The `fu_gap` state cannot: it fires once per fragment after a gap and never for a lost last
    fragment or a single-packet NAL (R11). The number is taken before the parameter-carrier check because a carrier
    on the video payload type returns there (`annexb.py:258-262`): taken after it, every healthy carrier numbered in
    the video sequence would leave a step of 2 and count as lost (R13). The count assumes the camera numbers each
    payload type on its own; S18's record-quality control checks that. A body lost at the `frame` or `rtp` stage has
    no sequence number yet, so if it carried video it shows in `sk` as a missing packet; on the hub that should be
    rare, and the same control catches a steady rate.
  - `dr` is counted in `_no` itself, so a drop inside a batch of held bodies flushed at once counts too. Each of its
    reasons ends one NAL once (`fu_cap` clears the active NAL; `plausible` and `short` are per NAL), so it counts
    NALs, not packets.

  - Integers, clamped to 0..2^32-1. Counting never raises into the session: the counters are plain additions on
    values the loop already holds.
- **The record.** `end()` writes `r["vid"]` with exactly these five keys on every end record whose session reached
  the media socket, the same rule as `net` (§5.2), whatever the event.
- **The read.** `docs/w38/analyse.py` gains a section [L] that applies §3's E7 rule per camera: it joins each
  published session's `vid` with [J]'s watchdog count, checks the two controls, files each starved session by the
  rule's order and prints the outcome with its counts. Its rule is a function the tests call on hand-written
  session lists (§7), so the read is a script, as every other count in this spike (D16).
- **Privacy.** Five integers under fixed keys (`au`, `idr`, `kg`, `sk`, `dr`); no payload byte, address or message.
  The S1 privacy matrix covers it.

### 5.3 The ledger tool reads both

`tests/hub/ezviz-ledger.sh` prints one more line per camera, after its existing line, so that W-25 rev 13's rewrite
of the `aud` part of the first line does not collide:

`ledger <cam> causes: at_since=<ev+why@at>:<n>,… net_since=n:<k>,ooo_pm:<p>,lr_ge9s:<m>,ts:<state>:<n>,…
vid_since=n:<k>,kg_ge20s:<m>,sk:<sum>,dr:<sum>`

- `at_since` counts the end records since `--since` that carry an `at`, as `ev+why@at`, or `ev@at` when there is no
  why.
- `net_since` summarizes the end records since `--since` that carry a valid `net`:
  - `n` is how many there are;
  - `ooo_pm` is the summed `ooo` × 1000 / the summed `si`, as an integer;
  - `lr_ge9s` counts those with `lr` ≥ 9,000;
  - `ts` counts them by state.
- `vid_since` summarizes the end records since `--since` that carry a valid `vid`: how many, how many with `kg` ≥
  20,000, and the sums of `sk` and `dr`.
- A `net` or `vid` that is not a dict of exactly its integer keys counts as `bad:<n>` in its field. With none, the
  field is `-`.
- The line holds counts only, and the exit code is unchanged.

### 5.4 The flap ladder (F1)

**What it replaces.**
- Today, any published session resets the ladder (W-33 D3b), so a drop after video always waits 60 s.
- That is right for a camera that streams for a while and drops now and then. On 12-12, though, cam1 ran 1-4 minute
  sessions at up to 20 logins an hour, and his rollback set the ceiling to 3 an hour.
- That ceiling then held cam1 dark for up to 54 minutes in one stretch (12-20, 17:02:46-17:57:10Z), and for 57
  minutes after a drop with a failed start in between (19:19:54Z). It caused 92 % of cam1's dark after drops in this
  window.

**Rev 1's rule, and why it changed (R1).** Rev 1 counted short live sessions in a row and let one session of 300 s or
more end the run. A camera that alternated a 5-minute session with a quick drop never climbed the ladder: the
replay gives 17-20 logins an hour for such patterns at the code's default ceiling ([R4], [R5]: `300-1`, `305-1-1`,
`1-1-300`), against the 9 an hour rev 1 claimed.

**The rule (D6, rev 2).**
- A **short live session** is a session that published and whose end is a camera-side end (T-END rung: `_effect` is
  `rung`), less than `FLAP_SHORT_S` = **300 s** after its `published` record.
- A **wasted login** is a short live session or a failed start (P1 or P2 with a rung end).
- **Only after a short live session**, the next attempt waits `FLAP_S[u - 1]` from that session's end, where
  `FLAP_S` = **(60, 120, 300, 600)**, repeating its last value, and `u` is the number of wasted logins whose
  `attempt` lies in the hour (`WINDOW_S`) up to that end, the session itself included.
  - Counted in the ledger tail after the last `unlatch`, as the ladder counts.
  - A long session does **not** reset `u`; only time does. That is the R1 fix.
  - After a failed start, `stop` or `unknown_end` nothing changes: the main ladder, E13's spacing and E17's fixed 60 s
    apply as today. After video, a `stop` and an `unknown_end` are never wasted logins (a SIGTERM or a dead helper is
    not the camera flapping), nor is an `auth_fail` at any point; before video, an `unknown_end` or a `start_timeout`
    is a failed start and counts in `u`.
- `policy.decide` takes `next_allowed = max(now, spacing, cap, wait_end, flap_end)`. Everything else is unchanged:
  - the ladder and D3b on it;
  - the 60 s spacing between video logins (W-33 D4);
  - the ceiling (W-33 D6, D7);
  - the latch: **an `auth_fail` still latches at once** (W-33 D1);
  - E13: a `stop` after video keeps its spacing-only wait;
  - E17's fixed 60 s.
- New constants in `constants.py`, after `LADDER_RESET_IDLE_S`: `FLAP_SHORT_S = 300` and `FLAP_S = (60, 120, 300,
  600)`, each commented "W-38 D6".
- **One existing test moves.** `test_D3b_a_published_session_resets_the_ladder_to_60` has three `net_fail` logins,
  then a session with 10 s of video that drops. Today it waits 60 s; under D6 it is the fourth wasted login in the
  hour and waits 600 s (from `T0 + 1340` to `T0 + 1880`). D3b still resets the main ladder; the flap ladder is what a
  10-second session no longer clears. All 46 other tests in `test_policy.py` and `test_policy_w34.py` keep their
  values: I ran them with the rule patched in as the replay's wrapper.

**What "up" means here.** The replay's "up %" is session time, from `published` to the end, not frames that Frigate
decoded. During E7's spells Frigate may be dark while a session counts as up, so the real gain is smaller than the
figures read.

**What it does, in numbers.** `docs/w38/replay.py` replays drop patterns against the repo's own `policy.decide`, with
D6 as a wrapper (the build moves it inside `decide`). Every attempt goes 5 s after the first allowed moment, a start
takes 7 s, and in the drop-time model the camera is unreachable for 30 s after a drop:

| pattern | ceiling 3, no flap ladder (the hub today) | ceiling 60, no flap ladder (the code default) | rev 2 flap ladder, ceiling 12 |
|---|---|---|---|
| cam1's 12 drops, 12-20 13:38-23:03Z ([R1]) | up 73.7 %, at most 3 an hour, longest dark 3,223 s (measured: 69.2 %) | up 96.7 %, at most 4, 380 s | up 96.6 %, at most 3, 380 s |
| a drop every 1-4 min for 3.5 h, like 12-12, seeds 1-5 ([R2]) | up 5.0-7.4 %, at most 3 | up 31-50 %, **at most 21-25** | up 7.4-13.3 %, at most 8 |
| a drop every 10 min for 24 h ([R3]) | up 33.6 %, at most 3, longest dark 2,742 s | up 88.0 %, at most 7, 72 s | up 88.0 %, at most 7, 72 s |
| a drop every 30 min for 24 h ([R3]) | up 96.0 %, at most 3 | the same | the same |
| 5-min sessions alternating with a 1 s drop (`300-1`, [R4]) | at most 3 | at most 17 | at most 10 |
| the worst of 16,104 repeating patterns of 1-4 sessions ([R5]) | 3 | 50 (1 s sessions) | **12** (`N-300`: a failed login, then 5 min of video) |

- **The bound.** Over every repeating pattern of one to four sessions drawn from a failed login (N), a failed start
  (F) and 1, 44, 150, 299, 300, 305, 400, 600 and 900 s of video, the rev 2 rule allows at most **12 logins in any
  hour** at the code's default ceiling of 60 ([R5]). Rev 1 allowed 20, and no flap ladder allows 50. Why 12: a login
  that gives 300 s of video costs at least 367 s (video, start and the 60 s rung), so those alone stay under 10 an
  hour, and wasted logins pay a wait that grows with their count in the hour.
- **The worst pattern has no short session in it.** `N-300` (a failed login, then 5 minutes of video, repeating) is
  the main ladder at work; today's code allows it too. The flap ladder adds nothing above it.
- **It never holds a camera dark for an hour as today's 3 does.** Its longest wait is 600 s, or the main ladder's
  900 s after failed starts, plus the ceiling if a burst fills the hour.
- **Rejected alternatives:**
  - the plain short-session ladder (a short live session climbing 60/300/900, threshold 600 s): up only 24.6 % on
    the 10-minute pattern, worse than today's 33.6 %;
  - rev 1's run that a long session resets (R1);
  - counting wasted logins and triggering after failed starts too: the same bound of 12, but it also moves
    `test_E6_published_resets_the_ladder`, and it changes the failed-start path, which works today;
  - counting only short live sessions: no test moves, but the worst pattern reaches 14 an hour (`N-1-N-300`), because
    failed logins in between escape the count.

### 5.4a The ceiling on the hub (D7, his choice)

The code's default stays 60 (W-33 D6). The hub runs 3 by his rollback (`snap set frigate ezviz.logins-per-hour=3`,
`limits.json`). The flap ladder ships with the build whatever he picks. The ceiling is his setting and a hub change,
so the deploy ask puts this choice to him, numbered, with the risk:

| ceiling, with the flap ladder | cam1 12-20 up ([R1]) | 10-min drops: up, longest dark ([R3]) | 12-12-like spell: most an hour ([R2]) | worst pattern: most an hour ([R5]) |
|---|---|---|---|---|
| 1. **12 (recommended)** | 96.6 % | 88.0 %, 72 s | 8 | 12 |
| 2. 6 | 96.6 % | 74.6 %, 942 s | 6 | 6 |
| 3. 3: what the hub runs today, and what stays if he says nothing | 96.6 % | 33.3 %, 2,742 s | 3 | 3 |
| 4. 60: the code's default | 96.6 % | 88.0 %, 72 s | 8 | 12 |

- **The risk the ceiling guards against.** On 12-12 the camera went `net_fail` after runs at 20 logins an hour (F1).
  Nobody knows whether the login rate caused that or the link did. 12 an hour is a step back toward that rate; with
  the flap ladder, the 12-12 pattern itself stays at 8.
- **Why 12 is recommended.** It never binds in the replays except at the worst patterns, where it equals the rule's
  own bound. So it costs nothing on the patterns seen, and it caps anything the replays did not try.
- **Why not 6.** It costs a camera that drops every 10 minutes 13 points of video and up to 16 minutes dark.
- **Why keeping 3 is still a gain, in one model.** With the flap ladder, the 12-20 evening goes from 73.7 % to 96.6 %
  even at 3, because the waits during the 16:55-17:02Z burst save the hour's logins for later. That holds in the
  drop-time model, which assumes D1's reading: drops are camera-side events at wall-clock times, so waiting through
  a burst costs no sessions. In the session-length model the flap ladder at 3 changes nothing ([R4]: 3 an hour in
  every row). The steady patterns lose in both.
- **"Up" is session time** in every column, not decoded frames (§5.4).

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
  line or list that connects `mount-observe` must also connect `system-observe`. It ignores comment lines and text
  that only prints (`spike-smoke.sh:511, 643, 2529` mention the plug in comments; `battery.sh:177, 179` in info
  text). It also checks that `system-observe`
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
- **Two other docs** name him in these places
  (`docs/superpowers/plans/2026-12-10-w34-start-timeouts.md:171, 3092, 3096, 3137`,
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
- The `login` row: in the helper, a P1 `net_fail` (the fake camera's port closed, so the login connect fails) writes
  `at` `login`; a P2 end never does.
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
  catch; `at` written on a `stop`; `login` written on a P2 end (n12).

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

**`vid` (§5.2a):**
- In `test_annexb.py`, on `Reassembler` and `AccessUnits` directly, with hand-built RTP packets:
  - a healthy stream with fragmented keyframes, parameter carriers numbered inside the video sequence on PT 96, and
    PT-104 audio between them: `sk` 0, `dr` 0;
  - one fragmented NAL of five packets with its 2nd fragment left out: `sk` 1 (not 3, the fragments after the gap),
    `dr` 0;
  - the same NAL with its last fragment left out, then the next NAL: `sk` 1;
  - a single-packet NAL left out between two others: `sk` 1;
  - a step back (a repeated sequence number) adds 0; a jump of 5,000 adds 0 and the next packet in order adds 0;
    the wrap from 65,535 to 0 adds 0;
  - one NAL that fails `_plausible`: `dr` 1; one FU past `FU_MAX_BYTES` with its later fragments: `dr` 1, not one
    per fragment;
  - `AccessUnits` marks an access unit with a CRA (21) as IRAP and not IDR, and one with an IDR as both.
- In the helper with the fake camera:
  - a stream with a keyframe every 2 s for 30 s: `idr` 15 ± 1, `au` equals the access units the fake camera sent
    from its first keyframe, `kg` 2,000 ± 300, `sk` 0 and `dr` 0;
  - a new option `--gop-s S` (the fixture encodes keyint = S × fps, as the existing one does with keyint 50): with
    S = 25 and 60 s, `kg` ≥ 24,000;
  - the open gap counts: a session that ends 25 s after its last keyframe has `kg` ≥ 24,000 though every earlier gap
    was 2 s;
  - an open-GOP fixture whose later keyframes are CRA (checked when the fixture is built: NAL type 21 present, one
    IDR): `idr` 1 and `kg` 2,000 ± 300;
  - a new option `--skip-pkt WHERE:N`, WHERE one of `first-cont`, `mid`, `last` or `single`: it leaves out that packet
    of every Nth NAL of that kind; `sk` equals the packets left out, and `dr` is 0;
  - a P2 end before the media step has no `vid`; a P3 `stop` has it. The record's `vid` has exactly the five integer
    keys.
- The S1 privacy matrix adds a `vid` end.
- The E7 rule (§3), in `tests/ezviz/test_analyse_w38.py` on [L]'s rule function with hand-written session lists:
  one case per row (packet gaps, long keyframe gaps, fewer frames, downstream), a night session at half the daytime frame rate with `kg` 30,000 filed as
  "long keyframe gaps", the two controls failing (fed `sk` median ≥ 0.1 a minute; fed `kg` over 20 s in 2 of 3),
  undecided at a 1/2 split and too few at 2 starved sessions.
- **Mutants:** `kg` without the open gap at the end; `kg` over IDR only (the CRA case); `idr` counting every AU;
  `vid` written on a P1 end; `dr` counting `fu_part` (the healthy case); `dr` counting `fu_gap` (the `--skip-pkt mid`
  case); `sk` counted per `fu_gap` drop instead of per missing sequence number (the five-packet case and
  `--skip-pkt last`); the E7 rule testing the frame rate before `kg` (the night case); the frame-rate median taken
  over all fed sessions instead of the same band; `sk`'s sequence number recorded after the parameter-carrier check
  (the healthy case, R13).

**The flap ladder (§5.4), in `test_policy_w38.py`:**
- One short live session (44 s after `published`) after a long one waits 60 s from its end. The 2nd, 3rd and 4th
  wasted logins in the hour wait 120, 300 and 600 s after a short live session, and the 5th also 600 s.
- **The R1 case.** Sessions of 300 s alternating with 1 s sessions: the waits after the 1 s sessions climb 60, 120,
  300, 600 though a 300 s session lies between each pair, and the pattern stays at most 10 attempts in any hour at
  ceiling 60. Likewise `305-1-1` (at most 10) and `N-300` (at most 12), as in `replay.py`'s [R4] and [R5].
- Boundary: 299.9 s is short and 300.0 s is not.
- Failed starts count toward `u` but never trigger a flap wait: after a failed start the main ladder alone decides,
  so `test_E6_published_resets_the_ladder` keeps 3069.
- An attempt 3,600.0 s before the short session's end is out of the count; 3,599.9 s is in.
- A `stop` 11 s after `published` neither counts nor waits: E13's 60 s spacing only. A `stop` loop at ceiling 60
  stays at one a minute, as W-33 §4 has it. An `unknown_end` keeps E17's fixed 60 s.
- An `unlatch` cuts the count (the tail rule).
- An `auth_fail` after four short live sessions latches at once.
- The 12-12-like spell (`replay.spell(seed)` for seeds 1-5, a drop every 60-240 s for 3.5 h) gives at most 8
  attempts in any hour at ceiling 60.
- **Mutants:** `FLAP_SHORT_S` = 600; a long session resetting `u` (rev 1's rule: the R1 case must fail); a failed
  start not counted (the `N-300`/`N-1-N-300` case must fail); a failed start triggering a flap wait (E6 must fail);
  `FLAP_S[u]` instead of `FLAP_S[u-1]`; `stop` counted as wasted; the window measured from `now` instead of the
  session's end; the count over `every` instead of the tail after `unlatch`.
- **The build re-checks "only one test moves" itself** (n11): with the rule in `decide` and before editing any
  existing test, it runs `tests/ezviz/test_policy.py` and `tests/ezviz/test_policy_w34.py` and records that exactly
  one fails, `test_D3b…`, with `1800001880.0 != 1800001340.0`. Then it moves that one.
- **The one existing test that moves.** `test_D3b_a_published_session_resets_the_ladder_to_60` moves from
  `T0 + 1340` to `T0 + 1880` (§5.4), renamed to say what it now pins: D3b resets the main ladder, and the flap count
  still sees the three failed logins. All other existing policy tests keep their values (§5.4).

**The ledger tool (§5.3):**
- Fixture lines:
  - a `session_end` with `why` `rst` and `at` `keyframe.read`;
  - a `session_end` with `why` `tmo`, `at` `media.read` and a `net`;
  - an end with a bad `net`;
  - two ends with a `vid`, one with `kg` 25,000 and `sk` 3, and one with a bad `vid`.
- The test checks `at_since=session_end+rst@keyframe.read:1`, `ooo_pm`, `lr_ge9s`, `bad:1` in each field,
  `kg_ge20s:1`, `sk:3`, and that the first line is unchanged.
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

Numbered as on the card: S10-S18 since rev 2 (the card's S1-S9 held rev 1's text and were removed), and S19
for the video counter (rev 3).

- **S10** Agent: the `at` tests in `tests/ezviz/test_camera_w38.py` and the helper and fake-camera cases pass, and
  each `at` mutant in §7 is killed.
- **S11** Agent: the `net` tests pass on the runner (`ss` present), including the `ss` comparison, the FIN (8) and RST
  (7) states and the helper cases, and each `net` mutant in §7 is killed.
- **S12** Agent: the S1 privacy matrix in `test_helper_s1.py`, with the new `at`, `net` and `vid` ends, finds neither
  the fake camera's host nor its port in stderr or the ledger.
- **S13** Agent: the flap-ladder tests in `tests/ezviz/test_policy_w38.py` pass, and each flap mutant in §7 is killed.
  The R1 case (`300-1`) gives at most 10 attempts in any hour at ceiling 60, `N-300` at most 12, and the 12-12-like
  spell at most 8; `test_D3b…` moves from `T0 + 1340` to `T0 + 1880` and is the only existing policy test that moves.
- **S14** Agent: `tests/hub/ezviz-ledger.test.sh` passes with the new `at`, `net` and `vid` fixture lines; the first
  line of each camera is byte-identical to main's for the old fixtures; the mutant is killed.
- **S15** Agent: `tests/harness-plugs.test.sh` and `tests/arm64-vm/battery.test.sh` pass, and the harness mutant is
  killed. The F4 tests pass, and the `errorcode[...]` mutant is killed.
- **S16** Agent: the F3 edits are in place, and the canary grep finds 0 hits in `docs/w37-findings.md`, the W-37 spec,
  this spec and `docs/w38-findings.md`.
- **S17** Agent: the whole suites are green on the branch through the runner (`tests/ezviz`, `serve-ezviz.test.sh`,
  `serve-ezviz-audio.test.sh`, `tests/hub/*.test.sh`, `tests/m9-packaging.test.sh`, `tests/arm64-vm/*.test.sh`), and
  shellcheck 0.11 is clean on the changed shell files.
- **S18** Agent (the controller, on the hub, after the deploy and his go; the read covers the first evening with at
  least 10 streaming drops on cam1, or one week, whichever comes first):
  - **Record quality.** With `tests/hub/ezviz-ledger.sh --since <deploy>` and `docs/w38/analyse.py`: every streaming
    drop that carries a library error has `at` (expected `media.read`), and every end past the media socket has a
    valid `net`.
  - **The verdict.** Apply §3's rule to cam1's streaming drops and to cam2's starts. Report each camera's outcome as
    **ours: protocol**, **ours: session age**, **the link**, **camera side, cause open** or **too few drops**, with
    the count behind each condition. Only "camera side, cause open" brings the question back to him (the cloud-view
    check, then the app capture; Q2.a1).
  - cam2's pre-publish `rst` ends, split by `at` (`keyframe.read` against `media.first`).
  - **E7.** Every end past the media socket has a valid `vid`. Check the two controls first (fed sessions' `sk`
    median under 0.1 a minute; fed `kg` of 20 s or less in at least 2/3), then apply §3's E7 rule in its order with
    `analyse.py` [J] and `vid`, and report the outcome (packet gaps, long keyframe gaps, fewer frames from the
    camera, downstream, undecided or too few) with the counts behind it.
  - **The dark.** For each streaming drop, the time to the next `published`, counted in three groups:
    - **no failed start in between and not held by the ceiling:** none is longer than 15 minutes (the flap ladder's
      600 s plus a start);
    - **failed starts in between** (the main ladder's 60/300/900 s): counted apart, with their number;
    - **held by the ceiling:** counted apart, with the ceiling in effect.
  - The most attempts in any hour stays within the ceiling in effect.

- **S19** Agent: the `vid` tests in §7 pass: the reassembler cases (a lost first, middle or last fragment or a lost
  single-packet NAL each give `sk` 1; a healthy stream with audio and parameter packets gives `sk` 0 and `dr` 0), the
  fake camera's `--gop-s`, open-GOP (CRA) and `--skip-pkt` cases, the open gap, P2 without `vid`, P3 `stop` with it,
  and the E7 rule's cases (one per row, the night case, both controls); each `vid` and E7-rule mutant in §7 is
  killed.

No step needs his eyes, ears, voice or fingerprint. His go is needed for the deploy and for the ceiling (D7), which
are not acceptance steps.

## 9. Decisions record

- **D1. The verdict: not our protocol; something on the camera's side ends the sessions, hop or camera undecided.
  A fixed rule with three outcomes (§3) decides it on the next read.**
  *Why:*
  - For cam1's streaming drops: a new connection also fails right after them (E1, 22 of 28); its socket loses
    packets (E3, 26-30 times cam2's over each connection's life); and young sessions drop most, in evening bursts
    (E8).
  - E7 (Frigate starving while a session is up) is not a reason here: it is not about who ends a session, and where
    its frames went is open (D17).
  - A fault in our protocol would show as the camera closing a session while it still answers (once in 28), as `ka`
    ends (none), or as a fixed session length (none).
  - E2 rules out the hub and the shared path, not our protocol, and is cited only for that.
  - For cam2's starts, the trigger is camera-side (E4, 10 of 11 handshakes slower than any published one). Whether
    our start copes with a slow camera as well as the app's is left open (findings §9, R4).
  - "Not the link" is not "ours": a camera that stalls on its own and one that stalls under our long session look
    the same in `net`. So the rule has an undecided outcome, and only that outcome brings the question back to him.
    The session-age row is the one test of "our long session wears the camera down" that the data offers (R2).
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
  *Why:* the controller's S18 read needs them in counts. A separate line keeps W-25 rev 13's rewrite of the first
  line conflict-free (§6).
- **D6. The flap ladder, rev 2: only after a short live session (a camera-side end within 300 s of `published`), wait
  60, 120, 300 or 600 s by the number of wasted logins (short live sessions and failed starts) in the hour up to it.
  A long session does not reset the count. Everything else in the policy is unchanged, the auth latch included.**
  *Why:*
  - The flat ceiling caused 92 % of cam1's dark after drops (up to 54 minutes in one stretch, 57 with a failed start).
  - Without it, a 12-12-like spell runs 21-25 logins an hour ([R2]).
  - Rev 1 let one long session reset its run, so mixed patterns still ran 17-20 an hour (R1). Counting by the hour
    instead holds every pattern of 1-4 sessions searched to 12 an hour at the code's default ceiling, and the
    12-12-like spell to 8 ([R2], [R5]).
  - It leaves a camera that streams 10 minutes or more between drops as it is today (88.0 % up on the 10-minute
    pattern), and recovers the real 12-20 evening from 73.7 % to 96.6 % (§5.4).
  - Counting failed starts but not triggering after them is the variant that bounds the rate (12, not 14) and moves
    only one existing test, whose old value is the case the ladder exists for: three failed logins, then 10 s of
    video (§5.4).
  - `stop` and `unknown_end` after video are left out, so a go2rtc restart keeps W-23 S2's no-gap rule (E13), and a
    dead helper keeps E17's fixed 60 s.
  - The auth latch stays because it is the one danger everyone agrees on (W-33 D1).
- **D7. The hub's ceiling is his choice, put to him in the deploy ask as a numbered list: 12 (recommended), 6, 3
  (today's, kept if he says nothing), 60 (the code default), each with its figures (§5.4a).**
  *Why:*
  - With the flap ladder, 12 never binds in the replays except where it equals the rule's own bound, so it costs
    nothing on the patterns seen and caps what they did not try.
  - 6 costs a camera that drops every 10 minutes 13 points of video; 3 holds it dark for up to 46 minutes.
  - The risk is named: on 12-12 the camera went `net_fail` after runs at 20 an hour, cause unknown, and 12 is a step
    back toward that rate.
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
- **D14. The thresholds in §3 and §5.4, and where each comes from.**
  *Why, one by one:*
  - **At least 10 streaming drops.** Below 10, one drop moves a share by more than 10 points, so the 50 % and 60 %
    lines would flip on a single drop. cam1 gave 15 drops in one evening (16-24Z, E8), so 10 is about one evening.
  - **At least 60 % of drops with the logout unsent.** A protocol fault leaves the camera up: then the logout is
    answered within milliseconds (cam1's one `rst`: `ok` in 24 ms; cam2's start resets: 6 of 9 answered within
    11-82 ms and one in 1.05 s). So a protocol fault gives an unsent share near zero. Today's 79 % is the opposite
    case. 60 % asks for a clear majority and leaves room for a mix.
  - **At least half the drops closed with an answered logout.** The same line from the other side: most drops would
    then be the camera, still up, ending our session. Today: 1 of 28.
  - **±10 % of one length, in half the sessions.** A keepalive index or counter fault ends sessions at one length,
    give or take the start's seconds (the keepalive list would run out at 6 h). 10 % of cam1's median session is
    84 s, far above start jitter. Half, so that a few coincidences do not count.
  - **3 times the other camera's out-of-order rate, over sums.** Today's ratio is 26-30 times over each
    connection's life, but a 30 s window can flip it (E3). Both cameras share the hub and the access point, so
    their summed rates differ only by their own hops. 3 times is well clear of noise and well under today's ratio.
  - **Session age: twice the rate past 120 minutes than under 30, with 2 streaming hours in each.** Today the rate
    falls the other way, about fourfold from under 30 minutes (2.53 an hour) to past 120 (0.61), so a doubling upward
    is a real change, not noise. 2 streaming hours in each, so that neither rate rests on minutes of exposure: today
    the two have 7.9 h and 3.3 h.
  - **cam2: 2/3 of at least 6 failed starts, slower than its own slowest published start in the same read.** cam1's
    published starts handshook in up to 3,763 ms, so a fixed 150 ms would mix cameras and days (R4). Its own
    published maximum in the same read is the fair line. 2/3 asks for a clear majority; 6 starts so that one start
    moves the share by 17 points at most.
  - **`FLAP_SHORT_S` = 300.** 600 was rejected (24.6 % up on the 10-minute pattern, against 33.6 % today), because a
    camera that drops every 10 minutes then counts as flapping. 300 s is under such a camera's sessions (about
    520 s) and over the 1-4 minute sessions of 12-12.
  - **`FLAP_S` = 60, 120, 300, 600.** 60 s is the main ladder's first rung and W-33's spacing, so the first short
    session costs nothing new. The steps then roughly double. The last is 600 s, under the main ladder's 900 s: a
    camera that streams between flaps is tried again within 10 minutes. With these steps the 12-12-like spell runs at
    8 an hour ([R2]).
- **D15. The next step if the read is undecided is the cloud-view check, then the app capture; a thin read is "too
  few drops", not undecided.**
  *Why:*
  - The cloud stream leaves the camera over the same Wi-Fi hop as ours. A cloud view held through an evening burst
    tests "camera side" with nothing but the EZVIZ app, while the app capture needs a capture app or his router's
    packet capture (R3).
  - Q2.a1 ruled out the capture now; it did not rule out asking for the cloud check when the read is undecided.
  - A week with fewer than 10 drops does not show anything either way. Calling it undecided would ask him for work
    that a second week can do for free (R5).
- **D16. The flap and ceiling figures come from a committed replay, `docs/w38/replay.py`, and the findings' counts
  from `docs/w38/analyse.py`.**
  *Why:* D6 and D7 rest on these figures, and an independent model got the same order but other absolute numbers
  (R7). Committed scripts, run the same way, let anyone re-derive every table. They read ledger copies only and print
  counts.
- **D17. Record `vid`, five counters of what the helper wrote, on every end past the media socket, and read E7 with
  its own rule (§3).**
  *Why:*
  - In 9 of 20 cam1 sessions Frigate had nothing to decode while our session was up (E7). Three explanations fit:
    the camera drops frames, a long keyframe interval (ours to fix), or our reassembler losing keyframes on packet
    gaps. They have different owners, and the hub's records cannot tell them apart today (R9).
  - The helper already sees every RTP packet, access unit and keyframe, so the counters cost a few additions and
    five integers on the end record, with the same privacy argument as `net`.
  - `sk` counts missing sequence numbers, not the reassembler's `fu_gap` state: that state fires once per fragment
    after a gap and never for a lost last fragment or a single-packet NAL, so its count would not equal the packets
    lost (R11). `dr` counts only the reasons that throw a whole NAL away with no packet
    missing, so a healthy stream gives 0 and a nonzero `dr` points at our parser, not the camera.
  - `kg` is measured between IRAP access units, not IDR only, because Frigate can start from a CRA; counting IDR
    only would report long gaps for a camera whose periodic keyframes are CRA while Frigate is fed (R12). The
    fed-session control in §3 catches any other start point `kg` does not see.
  - 20 s is the line for a long keyframe gap because Frigate's watchdog restarts its reader after 20 s with nothing
    to decode: a gap longer than that starves every restarted reader.
  - The rule's order (R12): missing packets first, since they also make `kg` long; then `kg`, since a camera's
    night frame rate can sit under a daytime median with no loss, and a long keyframe gap is what starves a
    restarting reader; then the frame rate; downstream last.
  - 80 % of the same camera's fed-session AU rate in the same clock band is the line for "fewer frames": one picture
    in five missing is enough to break reference chains, and comparing a camera only with itself at the same time of
    day removes its own and its night frame rate from the question.
  - 1 skipped packet a minute is the line for "packet gaps": a keyframe spans many packets and loses itself to any
    one of them, so one a minute can cost a keyframe a minute, while a fed session should show close to none (the
    control: under 0.1 a minute).
  - The outcome is named "long keyframe gaps: a keyframe request is the fix to try", not "ours", because the counter
    shows the gap, not who caused it: a camera that withholds keyframes looks the same. The request helps either way.
  - 2/3 of at least 3 starved sessions, as for cam2's starts (D14), so one session cannot decide it.
  - It is read apart from the drops because it answers a different question: whether the picture reaches Frigate,
    not who ends the session.

## 10. What the build does not change

- The ledger's existing keys and their writers.
- `classify()`, `cause()`'s other rules, and the watchdogs (`out_idle`, `no_video`, `ka`, `eof`, `stall`).
- The ladder, D3b, the spacing, the ceiling code and its default, the latch.
- go2rtc, Frigate, the snap's plugs, and the hub's settings. The ceiling is his (D7).

## 11. Out of scope, and the next steps

**If S18's read is "camera side, cause open"**, the question comes back to him in this order (D15), with that read as
the reason:
1. **The cloud-view check.** On an evening when the terrace camera is dropping, he holds the EZVIZ app's cloud view
   (not the LAN view) of it open for 20-30 minutes and notes when the picture freezes. We give him our drop times
   for the same span from the ledger.
   - It needs only the app, no capture.
   - It shows whether the drops are in the camera or its hop (the cloud view freezes at our drop times) or in what
     only we do (the cloud view stays smooth while we drop).
2. **The app capture** (Q2.a1: not now).
   - Method: he holds the app's LAN view of the terrace camera for 30+ minutes while his phone, or his router's
     packet capture, records the app's traffic.
   - It shows the app's keepalive cadence and addends past 30 s, its read timeout, and whether it reconnects
     silently through a drop.

**Other outcomes:**
- **"Ours: protocol" or "ours: session age":** a design wish for the named cause: the keepalive, the length, the
  close, or a planned reconnect before the age where drops rise.
- **"The link":** improving the terrace camera's Wi-Fi is his, not ours (no camera or Wi-Fi changes, W-37 scope).
- **If S18 puts cam2's resets at `keyframe.read`:** a later wish can try a non-fatal keyframe step. The plan is ours
  to build (`camera.build_plan`), so it could drop the I-frame request and wait for the camera's own next IDR. That
  costs up to one GOP at each start, and it is also the test of whether our start copes with a slow camera as well
  as the app's (§3). Not now: `at` must show it first.

**Out of scope:**
- **An alert when a camera latches or stays unreachable** (the separate wish W-37 §11 named).
- **The four other docs that name him** (§5.6): a follow-up for the controller.
- **RST on the porch camera "soon after a drop"** (D12): read again after S18.

## 12. Change log

**rev 5 (2026-12-21):** the diff check of rev 4's R13, n13 and n14 (slot 2, report at 2ecb230).
- R13: `sk` records each packet's sequence number right after `_track`, before the parameter-carrier check, so a
  carrier on the video payload type no longer leaves a step of 2; the step counts only on the video route or PT 96
  while held. A body lost at the `frame` or `rtp` stage shows in `sk`, caught by S18's control (§5.2a). §7's healthy
  case numbers its carriers inside the video sequence, with a mutant that moves the recording back after the check.
- n13: a session's clock band is the one holding most of its time (§3). n14: `kg` is a session maximum; if the fed
  control fails on long healthy sessions at the first read, a later revision uses IRAP gaps over 20 s an hour (§3).

**rev 4 (2026-12-21):** the re-review of rev 3's R11, R12 and n12 (slot 2, report at 69177db).
- R11: `vid.fg` is replaced by `sk`, RTP sequence numbers missing on the video route, per payload type, which sees a
  lost first, middle or last fragment and a lost single-packet NAL alike. `dr` counts only `fu_cap`, `plausible` and
  `short`, the reasons that throw a NAL away with no packet missing, so a healthy stream gives 0 (§5.2a, D17). S18
  checks that the fed sessions' `sk` is near 0 before the "packet gaps" row is read. Tests and mutants in §7 now build
  each lost-packet position and a healthy stream with audio and parameter packets; S19 says so.
- R12: §3's E7 rule tests in order: packet gaps, then the keyframe gap, then the frame rate against fed sessions in
  the same clock band, then downstream. `kg` is measured between IRAP access units (CRA included); a fed-session
  control (`kg` ≤ 20 s) guards the row. The row is named "long keyframe gaps: a keyframe request is the fix to try".
  Each row is reachable, and §7 builds one case of each plus the night case (D17).
- n12: §7 has the `login` row's case (a P1 connect failure gives `at` `login`) and its mutant.

**rev 3 (2026-12-21):** the re-review's R9, R10 and nits n9-n11 (slot 2, the same report at 84f0e86).
- R9: E7 says only what the data shows: Frigate starving in 9 of 20 cam1 sessions with a window of 30 s or more,
  our own watchdogs quiet, three explanations, none decided (§2, findings E7). E7 is out of D1's reasons. A new
  end-record field `vid` (§5.2a, D17), its own rule in §3, its tests and mutants (§7, S19), the ledger tool's
  `vid_since` (§5.3, S14) and the E7 read in S18. "Up" is session time, not decoded frames (§5.4, §5.4a).
- R10: the acceptance steps are numbered as on the card, S10-S18, plus S19 (§8).
- n9: "keeping 3 is a gain" holds in the drop-time model only (§5.4a). n10: [J] rates a session only over a window
  of 30 s or more (9 of 20, not 10 of 23). n11: the build re-checks that only `test_D3b…` moves (§7).

**rev 2 (2026-12-21):** the review's R1-R8 (slot 2, `docs/superpowers/reviews/2026-12-21-w38-spec-review.md` at
2db50eb).
- R1: the flap ladder counts wasted logins in the hour and a long session no longer resets it (§5.4, D6); the bound
  is 12 an hour over 16,104 patterns, 8 in the 12-12-like spell; one existing test moves (`test_D3b…`); §7 and S13
  pin the mixed patterns.
- R2: §3's rule has three outcomes plus "too few drops" (ours: protocol or session age; the link; camera side, cause
  open); `at` on streaming drops is a record check only; the session-age row (findings E8); E2 is "not the hub" (D1).
- R3: §4 and findings §5 say what a short view meets (median against mean, about a quarter in the evening) and that
  the app's behaviour at a drop is unmeasured; the cloud-view check is the step before the capture (§11, D15).
- R4: cam2's verdict says the trigger is camera-side and our tolerance is open; its threshold is the same camera's
  slowest published start in the same read (§3, D14).
- R5: S18's dark bound covers drops with no failed start and no ceiling hold; the others are counted apart; a thin
  week is "too few drops" (§3, S18, D15).
- R6: D14 gives every threshold its reason.
- R7: the replay is committed as `docs/w38/replay.py` (D16); D7 is a numbered choice with each ceiling's figures and
  the risk (§5.4a).
- R8: n1 (54 against 57 minutes), n2 (0.88 s), n3 (the `login` row), n4 (a closed socket object), n5 (600 s or the
  main ladder's 900 s), n6 (comment lines), n7 (sums, not windows), n8 (the 18:08Z drop, findings E7).
- New evidence: Frigate's watchdog during live sessions (findings E7, `analyse.py` [J]) and the drop rate by session
  age and clock (E8, [I]).

**rev 1 (2026-12-21):** first version, from the findings at a00bbc8.
