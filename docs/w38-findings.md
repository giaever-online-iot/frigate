# W-38 findings: who ends the camera sessions, and what the login ceiling costs

Spike, 2026-12-20/21. Read-only: the hub's two camera ledgers, its journal, its `netprobe` output files and two
`ss` snapshots, read through the operator's existing SSH master with `tests/hub/ssh-exec.sh`. Nothing was written,
restarted or connected on the hub, and no camera was contacted. Copies of the ledgers and journal extracts are in my
session scratchpad, not in the repo.

Names here are cam1 (the terrace camera, a C3W) and cam2 (the porch camera, a CV310) only. No address, serial, login,
network name or MAC appears in this file. Times are UTC. The library is pyEzvizApi 2.0.0: the hub's copy of
`streaming/local/session.py` and `hcnetsdk/requests.py` hashes the same as the 2.0.0 wheel (sha256 `12abfc9e…` and
`48fe289e…`). The hub runs snap revision x5 (main 72019c7, W-37), go2rtc 1.9.14, and the login ceiling is 3 an hour
(`limits.json` = `{"logins_per_hour": 3}`).

## Short answer

**On this evidence the drops are not caused by our session protocol. Something on the camera's side ends them: its
Wi-Fi hop, or the camera itself.** Which of those two is not decided, and neither is whether our hours-long sessions
make the camera more likely to stall. The two cameras fail in two different ways.

- **cam1 (terrace) loses sessions that are already streaming.** Since the W-37 deploy there have been 28 such ends:
  14 `tmo` (the media socket went silent for 10 s), 12 `out_idle` (no video for 15 s), 1 `rst` and 1 `protocol_fail`.
  These facts point away from our protocol:
  - In 22 of those 28 ends, a **brand-new TCP connection** to the camera, opened 0-1 s after the end for the logout,
    did not even connect within 1.5 s (E1). A fault in our protocol would make the camera close or reset our session.
    It would not stop the camera accepting a new connection.
  - cam1's live socket receives **about 26-30 times more out-of-order packets** than cam2's, over each connection's
    life (1.5 % against 0.05-0.06 % of segments, E3). That is packet loss on the path from the camera.
  - The streaming sessions end after anything from 17 s to 3.9 h (median 14 min), with no fixed period (E5). A
    keepalive or counter fault would give a fixed length.
  - Young sessions drop most: 4.6 drops per streaming hour in a session's first 5 minutes, 0.6 after 2 hours (E8).
    A camera worn down by a long session would drop more as the session ages, not less.

  The hub itself is not the cause either: the porch camera **kept streaming** through every cam1 drop where it was
  live at the time, over the same hub link (19 of 19, E2).

  The signature fits a lossy Wi-Fi hop at the camera, or a camera that stalls when its uplink is poor. That would agree with the camera's weak signal in his router's readings (-76 to -82 dBm on 12-17). The hub
  cannot tell those two apart. Not proven.
- **cam2 (porch) fails while starting, not while streaming.** It lost 10 starts before publishing: 9 `rst` and 1
  `tmo`, and 8 of the 9 resets came at the last start step (E4). In each failed start the camera was slow before we
  sent any byte of the protocol:
  - The TCP handshake took 38-4,813 ms, against a median of 8 ms (max 154 ms) for starts that published.
  - The login took 1.3-19.3 s, against a median of 0.95 s.
  - The plan's ten steps took 3.5-52 s, against a median of 0.18 s.

  So the trigger is on the camera's side: it was busy or its link was struggling, and our protocol cannot slow a TCP
  handshake. Whether our start copes with a slow camera as well as the app's does is open: a lead in §9 shows our
  60 s restart meeting a camera that is still busy. Once a cam2 session is up it lasts: median 50 min, longest 9.5 h.
- **A second problem, apart from the drops: Frigate often has nothing to decode while a cam1 session is up.** In 9
  of 20 of cam1's sessions that the journal covers (and none of cam2's), Frigate's watchdog found no usable video at
  least once a minute while our session ran (E7). Where those frames went is not decided: the camera dropping them,
  a long keyframe interval (then the fix would be ours), or our reassembler losing keyframes on a packet gap. The
  spec adds a video counter that tells them apart.
- **The biggest share of the dark is ours: the 3-logins-an-hour ceiling.** After cam1's 26 measurable drops, 18 were
  dark for 67-77 s each (1,262 s in all). The other 8 hit the ceiling and were dark for 261-3,407 s each (15,143 s in
  all, 92 % of the dark after drops). That is F1 (§6).

So W-38 designs no change to the session protocol. The design is new end-record fields that turn this inference
into a record on the next spell, and a replacement for the flat ceiling (the spec,
`docs/superpowers/specs/2026-12-21-w38-camera-drops-2-design.md`).

## 1. Data and windows

- **The ledgers.** I copied both ledgers with
  `bash tests/hub/ssh-exec.sh exec 'cat /var/snap/frigate/common/ezviz/state/<cam>.ledger'` to the scratchpad on
  2026-12-20 at 23:22Z: cam1 has 822 records (12-13 20:20Z to 12-20 20:59Z), cam2 has 751 (12-15 00:59Z to 12-20
  23:03Z).
- **The window.** It runs from the deploy, 12-18 23:10Z, to the last record, 12-20 23:03Z. Two outages are left out,
  each for its own camera:
  - cam2, 12-19 12:53Z to 12-20 13:28Z: he had blocked it in his router by mistake (W-37 Q8).
  - cam1, 12-19 19:39Z to 12-20 13:38Z: cause unknown (§8).
- **The analysis script.** Every count in §2-§6 comes from one run of `python3 -I -B docs/w38/analyse.py <cam1.ledger>
  <cam2.ledger>`, committed with this file. It reads the ledgers and uses the repo's own `policy.decide`. Its labels
  are quoted as [A]-[K] ([J] and [K] need the journal extract as a third argument). The login-policy replay in §6 is `python3 -I -B docs/w38/replay.py <cam1.ledger>
  <cam2.ledger>`, also committed; its labels are quoted as [R0]-[R5].
- **The journal.** One read: `journalctl -o short-iso-precise --since "2026-12-18 12:00:00 UTC"`, with the AppArmor,
  audit, Home Assistant, Z-Wave and Frigate ffmpeg lines dropped, leaving 110,694 lines. It holds **no lines between
  12-19 01:28Z and 09:41Z**. The hub's previous boot stopped writing at 01:28Z, and the current boot began at 09:41Z.
  The ledgers have no gap there.
- **The live sockets.** Two `ss -tinpO "( dport = :8000 )"` snapshots, 30 s apart, at 23:29Z.

**A correction to the S8 read.** The controller's S8 read of 12-20 13:39-21:58Z said "cam1 12 sessions" with ends
tmo 7, out_idle 3, rst 2, EHOSTUNREACH 1. Those ends add up to 13, and the ledger has 13 ended sessions in that span,
plus the one still open since 20:59Z. The end counts are right; the session count is one short.

## 2. cam1 (terrace) ends

From [A], [B] and [D], over 35 sessions, 32 of which published:

| phase | end | n |
|---|---|---|
| streaming (P3) | `session_end+tmo` | 14 |
| streaming | `session_end+out_idle` | 12 |
| streaming | `session_end+rst` | 1 |
| streaming | `protocol_fail+other` | 1 |
| streaming | `unknown_end` (synthetic; a hub net drop at 01:28Z and the hub's reboot at 09:41Z on 12-19) | 3 |
| streaming | open (live since 20:59Z) | 1 |
| starting (P2) | `session_end+rst`, after the first IDR | 1 |
| starting | `start_timeout`, after the first IDR (the hub's reboot morning) | 1 |
| login (P1) | `net_fail+EHOSTUNREACH` at the login connect (12-20 18:09Z) | 1 |

- The 28 streaming sessions that ended lasted 17 s to 14,180 s, with a median of 841 s. 9 of them lasted under 300 s.
- No `ka` end appeared: our keepalives were never refused. No `eof` end appeared, and no `output_end stall`.
- **go2rtc against our end** (the journal, where it exists):
  - On all 11 `out_idle` ends that the journal covers, go2rtc's `i/o timeout` came 0.1-1.5 s **before** our end.
    W-37 D1 works as designed.
  - On 9 of the 10 `tmo` ends that the journal covers, go2rtc's `EOF` came 1.0-1.6 s **after** our end. That is our
    1.5 s logout, then ffmpeg's close.
  - The tenth `tmo` end (12-20 18:08Z) came 1.6 s after go2rtc's `i/o timeout`.
  - Method: each streaming end matched against go2rtc's `producer.go` warnings for that camera within ±30 s, in the
    journal extract: [K], `analyse.py` with the extract as a third argument (the journal itself is not in the repo).

## 3. cam2 (porch) ends

From [A], [B] and [D], over 24 sessions, 12 of which published:

| phase | end | start step (W-34 `st`) | n |
|---|---|---|---|
| starting (P2) | `session_end+rst` | keyframe read or first media read | 8 |
| starting | `session_end+rst` | after the first IDR | 1 |
| starting | `session_end+tmo` | control-0 read | 1 |
| starting | `start_timeout` | keyframe read or first media read | 1 |
| starting | `unknown_end` (synthetic, the reboot) | no `st` | 1 |
| streaming (P3) | `session_end+tmo` | | 7 |
| streaming | `session_end+out_idle` | | 1 |
| streaming | `protocol_fail+other` | | 1 |
| streaming | `unknown_end` (synthetic) | | 2 |
| streaming | open (live since 23:03Z) | | 1 |

- "Keyframe read or first media read" means all 11 factory calls were made (the login and the plan's ten steps), but
  no media packet arrived.
  - The library's keyframe step sends an I-frame request on its own new connection and reads one answer. After it,
    `start()` reads the first media frame on the media socket (library `session.py:1254-1337`).
  - The ledger cannot tell those two reads apart. The spec's `at` field does (§5.1 there).
- The 9 streaming sessions that ended lasted 18 s to 34,346 s, with a median of 3,024 s. Only 1 lasted under 300 s.

## 4. Who ended it: the evidence

**E1. After a streaming drop, a brand-new connection to the camera fails too (cam1 22 of 28, cam2 6 of 9).**

- **What the logout does.** W-34's logout opens a new TCP connection to the camera's command port right after the
  end record. It allows 1.5 s for the connect, the send and one read.
- **What `tmo/unsent` means.** The send never completed, so the connect did not complete within 1.5 s. A small frame
  on a connected socket does not block.

From [C]:

| after a streaming end | `tmo/unsent` | `nak/sent` (the camera answered: session unknown) | `ok/sent` |
|---|---|---|---|
| cam1 `tmo` (14) | 10 | 2 | 2 |
| cam1 `out_idle` (12) | 11 | 1 | 0 |
| cam1 `rst`, `protocol_fail` (2) | 1 | 0 | 1 |
| cam2 `tmo`, `out_idle`, `protocol_fail` (9) | 6 (and one `tmo/sent`) | 2 | 0 |

Then about 60 s later the next login usually works at once. cam1's 18 attempts that came within 90 s of a streaming
drop all published, with a median login of 0.88 s (all 32 published cam1 starts: 0.94 s; [E], [H]). So the camera
stops accepting connections at the moment the stream dies, and is back within a minute. This shows that the camera
was unreachable; it does not show why.

- **Compare cam2's starts that the camera reset.** After 6 of its 9 pre-publish `rst` ends, the logout connected
  and was answered `ok`: five within 11-82 ms, one in 1.05 s ([C], and the per-session read in my notes). There the camera was up and
  actively refused a session. After cam1's streaming drops it was not even taking connections.
- **What a fault of ours would look like.** A keepalive the camera rejected, a counter it disliked, or a request it
  refused would end our session with a FIN or an RST from a camera that still accepts new connections. The logout
  would then come back `ok` or `nak` within milliseconds.

**E2. Not the hub: its link carried the other camera through every drop where it could be checked.** This rules out
the hub and the path the two cameras share. It says nothing about our protocol against one camera.

- From [F], whenever cam1's session ended, I looked at whether cam2 was streaming at that moment (published 5 s
  before and still live 5 s after). It was, for 19 of 19 ends; that excludes cam2's own outage window and the 3 ends
  that came while cam2 was itself dark between attempts.
- The same holds the other way: cam1 was streaming at all 9 of cam2's streaming ends.
- The hub's own Wi-Fi logged no disconnect in the window outside the excluded night. Its only `wpa_supplicant`
  disconnects were 12-20 03:37-03:40Z.
- The hub's once-a-minute `netprobe` timer (about one sample every 65 s) wrote no onset file in the window. Its onsets
  on 12-20 at 02:21Z and 03:25-03:37Z fall in the excluded night.

**E3. cam1's live socket loses packets on the way in.** These are the two `ss -tin` snapshots at 23:29Z. Both live
sessions read through our helper's sockets, and the values are counters since each connection started:

| | cam1 (session since 20:59Z) | cam2 (session since 23:03Z) |
|---|---|---|
| segments in | 1,321,865 | 151,672 |
| `rcv_ooopack` (segments that arrived out of order) | 20,253 (1.53 %) | 78 (0.05 %) |
| our retransmits (`bytes_retrans`, `retrans`) | 896 bytes, 28 of 1,807 data segments | 0 |
| `dsack_dups` | 26 | 0 |
| RTT, min RTT | 34-36 ms, 3.3 ms | 27-33 ms, 2.4 ms |
| bytes in over 30 s | 6.57 MB (about 1.75 Mbit/s) | 1.82 MB (about 0.49 Mbit/s) |

- **What an out-of-order count means.** On one TCP connection over one LAN hop, a segment arrives out of order when
  one before it was lost and is resent. cam1's rate is 30 times cam2's in this read.
- **Our side of the same link.** Our own sends to cam1 (keepalives) were also resent, 28 of 1,807, against none to
  cam2.
- **A second read.** The spec's reviewer took two more snapshots 21 minutes later. The ratio over each
  connection's life held: cam1 1.59 %, cam2 0.061 % (26 times). But in the 30 s between those two snapshots, cam2's
  rate (70 of 2,917 segments, 2.4 %) was above cam1's (108 of 5,636, 1.9 %). Short windows are bursty, so only sums
  over whole sessions compare the two cameras; the spec's rule uses sums of its `net` field and never a window.
- **Its limits.** These are snapshots of healthy sessions, not of a drop. The spec's `net` field records the counts
  on every end.

**E4. cam2's failed starts are slow before our protocol says anything.** From [E]:

| | starts that published (n 12) | failed starts (n 11) |
|---|---|---|
| login TCP connect (handshake only) | median 8 ms, max 154 ms | 38, 157, 277, 968, 1,215, 1,582, 1,771, 2,282, 2,340, 2,432, 4,813 ms |
| attempt to `login_ok` | median 0.96 s, max 1.56 s | 1.3-19.3 s, median 4.9 s |
| the plan's ten steps (call 2 to call 11) | median 184 ms, max 715 ms | 3.5-52.0 s |

The handshake is the camera's kernel answering a SYN. Nothing we send comes before it. W-34's findings (12-10) saw
the same: a slow login predicts a failed start, in runs of minutes.

**E5. No fixed session length.**
- cam1's 28 streaming sessions that ended lasted 17, 41, 44, 96, 118, 144, 183, 228, 247, 313, 364, 539, 633, 641,
  1,042, 1,126, 1,372, 1,588, 1,660, 1,714, 1,901, 1,977, 2,422, 3,376, 6,826, 7,030, 11,775 and 14,180 s ([D]).
- Our keepalive plan sends a fixed sequence every 5 s, 4,320 frames long, which would last 6 h (`constants.py`,
  gate GA). A fault tied to a keepalive's index or counter would end sessions at one length; these spread over three
  orders of magnitude.

**E6. Both cameras on the same evening.** On 12-19, cam2 ended `out_idle` at 05:57:56Z and cam1 `out_idle` at
05:59:35Z. That is the one pair of drops within two minutes of each other. It could be the access point both cameras
share; one pair is not enough to say.

**E7. Frigate often had nothing to decode during cam1's live sessions, and never during cam2's. Where the frames
went is not decided.**
- **What I counted.** Frigate's watchdog logs "No frames received from <camera> in 20 seconds" and restarts its
  ffmpeg reader. It goes on doing so every 20 s while a camera stays dark. For each published session that the
  journal covers, [J] counts those lines from 30 s after `published` to the session's end, and rates a session only
  when that window is 30 s or more (`analyse.py` with the journal extract as a third argument). The journal has no
  lines for 12-19 01:28-09:41Z, so the sessions that overlap that gap are left out.
- **cam1.** 23 published sessions are covered, 20 of them with a window of 30 s or more. In 9 of those 20 the
  watchdog fired at least once a minute, on average, while our session was up: 1.05-2.74 a minute, where 3 a minute
  means no usable frame at all. They are 12-19 10:58Z, 18:23Z and 19:34Z, and 12-20 16:58Z, 17:57Z, 18:02Z, 18:57Z,
  19:16Z and 20:44Z. By contrast, the 12-20 13:38Z session, 3.3 h long, had 0.01 a minute.
- **cam2.** 5 sessions are covered, 3 of them with a window of 30 s or more, the 9.5 h one among them: none had a
  watchdog line.
- **Both cameras send HEVC.** Frigate's ffmpeg logs `[hevc @ …]` decoder lines under both cameras' names on x5 (one
  read of the journal since the deploy, counted by camera and by hour). cam2's all fall in the hours when it was
  blocked or between sessions, none during its 9.5 h session. cam1's peak on 12-20 16-22Z, during its live sessions.
  The spec's reviewer counted, for cam1 since the deploy, about 15,000 each of "Skipping invalid undecodable NALU",
  "Error constructing the frame RPS" and "Could not find ref with POC": pictures whose references the decoder never
  had.
- **What our helper saw meanwhile.** In those sessions our own `no_video` watchdog (20 s without an access unit,
  W-27 D3) and `out_idle` (15 s without output, W-37 D1) stayed quiet for minutes. So access units kept coming from
  the camera, through the helper and go2rtc, to Frigate. What Frigate's reader lacked was a picture to start
  decoding from: a keyframe, or one whose references had arrived.
- **Three explanations fit, and they have different owners. Not decided:**
  1. **The camera drops frames before sending them**, keyframes or their references among them, behind a congested
     uplink. That is the camera's side.
  2. **The camera's keyframe interval is long at those times.** Some H.265 codecs stretch it in static, dark scenes,
     which would also fit the evening clustering. A reader that restarts mid-GOP then waits more than 20 s for the
     next keyframe, and every restart repeats that. The fix would be **ours**: ask for keyframes again, or hold the
     last GOP. Today our I-frame request goes only once, as the start plan's last step.
  3. **A keyframe is lost in our own path.** The helper's reassembler drops a whole NAL on an RTP sequence gap or a
     timestamp change (`annexb.py:301-303`). A keyframe is the largest NAL, so a camera that skips RTP packets loses
     keyframes first. That is camera-side loss (1) made total by our design, and something we could detect.
- **What it is not evidence for.** E7 is about Frigate being dark while our session is up, not about who ends a
  session. The spec keeps it out of the verdict's reasons and adds an end-record video counter (its `vid` field)
  that tells the three explanations apart on the next read.
- **One case in detail (n = 1).** 12-20 18:08:10Z: a streaming `tmo`, then at 18:09:19Z a `net_fail+EHOSTUNREACH`.
  So a minute after a streaming drop the camera did not even answer ARP, which is F5's shape in short. The reviewer
  found HEVC "Could not find ref with POC" errors in Frigate's ffmpeg lines just before it. My journal extract
  dropped those lines, so I count only the watchdog.
- **What "video up" means elsewhere here.** The up figures in §6 and the spec's replay count session time from
  `published` to the end, not frames that Frigate decoded. During E7's spells Frigate may be dark while a session
  counts as up.

**E8. Young sessions drop most, and drops cluster in the evening.** From [I], over the published sessions in the
window (the 3 with a synthetic end left out, because their real end time is not known):

| session age | 0-5 min | 5-30 min | 30-120 min | over 120 min |
|---|---|---|---|---|
| cam1 drops / streaming hours | 9 / 2.0 h | 11 / 5.9 h | 6 / 8.0 h | 2 / 3.3 h |
| cam1 drops per streaming hour | 4.55 | 1.87 | 0.75 | 0.61 |
| cam2 drops per streaming hour | 1.49 (1 drop) | 0.78 (2) | 1.06 (5) | 0.13 (1) |

| UTC clock | 00-06Z | 06-16Z | 16-24Z |
|---|---|---|---|
| cam1 drops per streaming hour | 1.48 (6 drops / 4.1 h) | 0.95 (7 / 7.4 h) | 1.93 (15 / 7.8 h) |

- **What it means.** A fault that builds up over a session would make drops likelier as a session ages. cam1's rate
  falls instead, about sevenfold from the first 5 minutes to past 2 hours. Bursts explain that: in a bad spell, fresh
  sessions drop within minutes (12-20 16:57, 17:01 and 17:02Z: sessions 44, 183 and 17 s old, right after the 3.3 h
  session ended at 16:55Z).
- **The lengths.** Mean 2,199 s, median 841 s, coefficient of variation 1.58. Drops that came at random with no
  memory would give 1.0. Bursty, and not rising with age.
- **Its limits.** 28 drops. The spec's rule (its §3) reads this table again over the next week.

## 5. Our session against the app's

**What is the same.**
- The library's built-in plan says it "mirrors the EZVIZ Android app's HCNetSDK LAN preview sequence observed against
  the Husky camera" (library `session.py:397-409`). The sequence is a login, five capability probes, a 0x111050
  control, play-login, the media socket, keepalives, and an I-frame request.
- We use that plan unchanged. We change only its keepalive list (`camera.build_plan`, P5).
- Each step opens a new TCP connection, as the app's capture showed. The library closes each control socket after
  its step (`session.py:1312`) and keeps only the media socket.

**What differs, and whether the end causes point at it:**

| | the app (per the library's capture) | our helper | do the ends point at it? |
|---|---|---|---|
| keepalives | 6 on the media socket, every 5 s, addends +10..+40 | 4,320, every 5 s, addends +10, +16, … (W-23 gate GA: 63-min sessions on both cameras, 0 keepalive failures) | no: no `ka` end, and no fixed session length (E5) |
| read timeout | not known | 10 s (`SOCKET_TIMEOUT_S`) | partly: a `tmo` is a 10 s silence, but the logout shows the camera unreachable at that moment (E1), and go2rtc drops the publish after 15 s anyway (W-37 §2) |
| session length | minutes, while someone watches | hours, all day | in what it shows: a viewer meets fewer drops; what the app does at a drop is not measured. Whether our long sessions cause drops: E8 says no so far (young sessions drop most) |
| logins | one per view | one per session | no: logins work (0.94 s median over cam1's 32 published starts) |
| what a stall costs | a frozen picture for a few seconds | a session end, a 60 s rung, a new login (and with the ceiling, up to an hour) | this is the dark cost, and it is ours (§6) |

**On his point about the cloud and the app view.** He said both cameras stream fine through the EZVIZ cloud and the
app's LAN view. That is only partly answered here.
- **How often a view meets a drop.** cam1's ended sessions have a median of 14 minutes, but a mean of 37 minutes
  (2,199 s). In the evening it drops 1.93 times per streaming hour (E8), so a 10-minute view then meets a drop
  about a quarter of the time (1 - e^-0.32 = 0.27); in the daytime, at 0.95 an hour, about one in seven. Short views do meet
  drops, just less often than an all-day session.
- **What a viewer sees at a drop is not known.** Whether the app shows a freeze, reconnects quietly or shows an error
  was not measured.
- **The check that costs him no capture.** The cloud stream leaves the camera over the same Wi-Fi hop as ours. If
  the drops come from that hop or from the camera (E1, E3), a cloud view held through an evening burst freezes
  too. If the cloud view stays smooth while our session drops, the reading here is in trouble. The spec offers him
  that check if its next read is undecided, before the app capture.
- I could not measure the cloud route or the app's view from the hub. A capture of the app's traffic would show its
  keepalives and timeouts past 30 s. That needs his phone; the controller ruled it out for now (Q2.a1, §10).

## 6. What the ceiling costs (F1: cam1's dark time under 3 an hour)

[G] lists every streaming drop in the window whose next published session can be measured: 26 drops on cam1, 7 on
cam2. For each one, it gives the dark time from the end to the next `published`. It also says what held the next
attempt back, using the repo's own `policy.decide` at a ceiling of 3 and at 60.

| cam1 | drops | dark each | dark in all |
|---|---|---|---|
| held by the ladder's 60 s rung only | 18 | 67-77 s (median 70 s) | 1,262 s |
| held by the ceiling | 6 | 261, 264, 1,279, 1,282, 2,421, 3,264 s | 8,771 s |
| a failed start in between, then the ceiling | 2 | 2,965, 3,407 s | 6,372 s |

- **The ceiling's share.** The ceiling held 8 of 26 drops, and those 8 were 92 % of the dark (15,143 of 16,405 s).
  The longest was the 54 minutes from 12-20 17:02:46Z to 17:57:10Z. At a ceiling of 60, `policy.decide` gives a
  60 s wait after every one of these drops ([G]'s `wait@60` column).
- **cam2.** Its dark after drops is mostly failed restarts. Four drops had failed starts in between and were dark
  146-482 s; one of those then hit the ceiling and was dark 3,728 s. Two more were held by the ceiling alone: 200 s
  and 2,839 s.
- **A replay of the same evening.** `docs/w38/replay.py` replays cam1's 12 observed drops of 12-20, 13:38Z to
  23:03:35Z (the copy's last record), against the repo's own `policy.decide` ([R1]).
  - At today's ceiling of 3 it gives video up 73.7 %. The ledger itself measures 69.2 % over the same window ([R0]).
    The model is about 4.5 points kind, because it has a fixed 7 s start and no failed starts.
  - At a ceiling of 60 it gives 96.7 %, with 13 attempts and at most 4 in any hour.
  - Drops that would have come during the dark are not in the data, so any gain is an upper bound.
  - The spec's §5.4 and D7 use the same script for the flap ladder and each ceiling. The spec's reviewer modelled
    this independently and got the same order but different absolute figures, which is why the script is now in the
    repo.

## 7. Item 6: the porch camera made no login 12-18 12:32Z to 23:01Z

It needed none. cam2's attempt at 12:32:10Z published at 12:32:17Z. That session then streamed for 37,721 s
(10.5 h), until a `session_end` at 23:00:51Z on revision x4, which did not record whys yet. The ledger:
`12:32:10 attempt`, `12:32:11 login_ok`, `12:32:17 published`, `23:00:51 session_end dur 37721.026`.

- **After that session ended.** Three starts at 23:01:52Z, 23:02:53Z and 23:05:03Z filled the hour's 3 logins.
  - The first published at 29.9 s and was stopped at once: go2rtc's own 30 s start timeout (its journal:
    `[exec] timeout` for cam2 at 23:02:22Z; x4 predates W-34's 60 s).
  - The other two ended `start_timeout` at 29.9 s.
- **On x5.** go2rtc's journal shows `budget_wait next allowed +3085s` for cam2 at the deploy (23:10:27Z). Its first
  try on x5 was at 00:01:58Z, and it published at 00:02:05Z.
- **The hub's off-LAN spell.** 02:43-02:49Z, before the gap; it is not related.

## 8. F5: the terrace camera's 17 hours of EHOSTUNREACH

The spell runs from 12-19 19:39Z to 12-20 13:38Z.
- **How it began and ended.** It began right after a streaming session ended `tmo` (attempt 19:34:00Z, end 19:38:16Z).
  It ended with a login at 13:38:51Z that published.
- **In between.** 53 attempts, all `net_fail+EHOSTUNREACH`, 1.9-4.0 s each (median 3.5 s): the hub's ARP request for
  the camera's fixed address went unanswered. Attempts came every 15 min (median 965 s): the ladder's 900 s rung
  under the ceiling.
- **The porch camera's outage had the same shape.** A `tmo`, then 73 attempts of `net_fail+EHOSTUNREACH` at a median
  of 3.5 s, 12-19 12:53Z to 12-20 13:28Z. That one was a client block in his router.
- **What the hub saw.** Its own Wi-Fi stayed associated, except a 3-minute reassociation at 03:37-03:40Z on 12-20.
  Its `netprobe` gateway check stayed `ok` (onsets at 02:21Z and 03:25Z on 12-20 were internet-side: gateway `ok`,
  internet `FAIL`). It saw nothing else of the camera.
- **What it could be.** The camera left the network (off Wi-Fi, a changed address, or blocked) and came back 10
  minutes after the porch camera was unblocked. The hub cannot say which. His router's event log for the terrace
  camera at those two times would; that is a question on the item (§10).

## 9. A lead, not a finding: cam2's starts soon after a drop

From [H], cam2's start outcomes ([published, failed]) by the time since its last streaming session ended:

| | 0-90 s | 90-150 s | 150-300 s | 300-900 s | 900 s and more |
|---|---|---|---|---|---|
| cam2, x5 window | 0, 5 | 2, 2 | 1, 0 | 2, 1 | 2, 0 |
| cam2, whole ledger (from 12-15) | 15, 28 | 6, 3 | 3, 4 | 16, 10 | 26, 34 |
| cam1, whole ledger (from 12-13) | 77, 2 | 25, 0 | 4, 0 | 17, 0 | 22, 1 |

- **What it suggests.** On x5, every cam2 start about 60 s after a streaming drop failed (5 of 5). Over the whole
  ledger, 35 % of those starts published, against 62 % at 5-15 minutes. That could mean the camera still holds the
  dead session for a minute or two.
- **Why it is only a lead.** The 900 s-and-more bucket is also poor (43 %), the x5 sample is 5, and two of those five
  followed a logout the camera answered `nak` (it had already dropped the session). cam1 shows no such effect.
- **What the spec does with it.** Its `at` and `net` fields will show it or rule it out over a week. It designs no
  change for it (spec D12).

## 10. What I could not check, and the methods that need him

- **The app's own traffic** (keepalive cadence and addends past 30 s, its read timeout, whether it reconnects
  silently).
  - What it needs: a capture on his phone while the app holds a LAN view for 30+ minutes.
  - What it would show: whether the app does anything on a long session that we do not.
  - Value: low, given E1, E3 and E8. Asked on the item; the controller ruled it out for now (Q2.a1).
- **The router's event log for cam1** at 12-19 19:39Z and 12-20 13:38Z (F5), and its Wi-Fi disconnect times on 12-20
  16:55-21:00Z.
  - What it needs: his router's controller.
  - What it would show: whether cam1's drops line up with association losses. On 12-17, only 3 of 28 ends did.
  - Asked on the item.
- **Whether the out-of-order rate rises before each drop.** One snapshot cannot show it. The spec records `net` on
  every end; nothing more is needed from him.
- **A cloud view held through an evening burst** (§5): a check he can make with the EZVIZ app alone, no capture. The
  spec keeps it as the next step, offered only if its next read is undecided.
- **The journal's missing night** (12-19 01:28Z-09:41Z). The ledger's records for those hours stand on their own.
  The journal stopped because the previous boot stopped writing, cause not checked: the journal is at 3.9 GB of a
  4 GB limit, and W-37's flood fix reduced the rate but did not shrink the old files.
