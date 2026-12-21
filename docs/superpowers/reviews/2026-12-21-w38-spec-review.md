# W-38 spec review (slot 2): spec rev 1 fc5cb11, findings a00bbc8

Reviewer: W-38 slot 2, independent; I did not write the spec or the findings. Date 2026-12-21 (UTC 12-20 23:48 to
12-21 00:40). Tree: `.worktrees/w38-spec-review` at `origin/spec/w38-camera-drops-2` (fc5cb11), report branch
`review/w38-spec`.

Reviewed: `docs/superpowers/specs/2026-12-21-w38-camera-drops-2-design.md` (rev 1), `docs/w38-findings.md` and
`docs/w38/analyse.py`, against the card (his words, details 1-6, F1-F5, Q2.a1, Q4), the code on main 72019c7 and the
hub, read-only.

## Verdict: approve_with_changes

Every ledger number in the findings that I checked reproduces exactly, from my own count (not `analyse.py`) over my
own copy of the two ledgers. The spot checks against the journal also hold. The W-37 leftovers (F2, F3, F4) and the
explanations for item 6 and F5 are correct. The direction of the design is right: no protocol change yet, two cheap
end-record fields, and a replacement for the flat ceiling.

Two binding parts are not yet right:
- **The flap ladder (D6/D7) does not do what the spec says.** A spell that mixes 5-minute sessions with quick drops
  still reaches 18-20 logins an hour at the code's default ceiling (R1).
- **The §3 rule cannot rule our handling in for the one hypothesis that his point raises.** That hypothesis is a
  camera that stalls under our hours-long session. The rule treats "not the link" as "ours" (R2).

Both are bounded text-and-test changes. R1 to R7 must land before the spec goes to him, followed by a scoped
re-review of the diff. R8 is a list of nits.

## Changes required

- **R1 (D6, D7, §5.4, §7, S4): the flap run resets on one long session, so the stated bounds are false.**
  - Today's rule: a published session of 300 s or more ends the run, and the next short session starts again at
    f = 1 (60 s).
  - The consequence: a camera that alternates a 300 s session with a quick drop never climbs the flap ladder. My
    model, using the repo's `policy.decide` plus D6 as written (§B3), gives these maxima in any hour:

    | sessions (s) | ceiling 60, today | flap, ceiling 60 | flap, ceiling 12 |
    |---|---|---|---|
    | 300, 1 alternating | 18 | **18** | 12 |
    | 305, 1, 1 | 22 | **20** | 12 |
    | 299 every time | 10 | 6 | 6 |

  - That contradicts §5.4 and D7 ("the flap and main ladders alone stay under 12 an hour, except … about 11"). It
    also contradicts D6 ("bounds that spell to about 9 an hour"), which holds only for a spell where every session
    is short.
  - Fix, either:
    - (a) let a long session lower `f` by one instead of resetting it (or reset only after, say, 900 s or two long
      sessions in a row), and pin the mixed pattern with a test and a mutant; or
    - (b) keep the rule and correct D6, D7 and §5.4: in mixed spells the ceiling is the only bound, 12 then binds,
      and with `limits.json` absent (default 60) nothing holds the rate near 9.
  - Either way, §7 gains the mixed-pattern case ("at most N in any hour at ceiling C") and S4 names it.
- **R2 (§3, D1): the rule needs three outcomes. Two of its rows discriminate nothing.**
  - **"Not the link" is not "ours".** The right column rules ours in when the camera's out-of-order rate is no
    higher than the other camera's. A camera that stalls or reboots on its own (firmware, night mode, heat) would
    give the same, and so would a camera that stalls because of our hours-long session. That last case is exactly
    what his point implies: the app works because it never holds a session for hours. The `net` fields cannot tell
    a stall caused by our session from one caused by the camera alone. Both look like `ts` 1, `lr` ≥ 9,000 and an
    unsent logout.
    - Make the outcomes **link** (high out-of-order rate), **ours: protocol** (FIN/RST from a camera that still
      answers, `ka`, a fixed length), and **camera-side, cause open**.
    - Only the last brings back the capture question (Q2.a1), or the cheaper test in R3.
  - **The `at` row in the cam1 rule is a tautology.** Every P3 read failure is raised at `session.py:1443` ("media
    packet read failed"), so `at` = `media.read` on every streaming drop, whatever the cause. Keep it as an S9
    data-quality check, not as evidence. `at` discriminates only for cam2's starts (keyframe against media).
  - **Add the discriminator the data already offers: hazard by session age against wall-clock clustering.** A fault
    that builds up over a session makes drops likelier as a session ages. Outside causes come in bursts by the clock.
    On today's data (§B4):
    - cam1's drop rate is 1.75 per streaming hour at 16-24Z, against 0.64 at 06-16Z, under an identical session
      pattern.
    - Sessions only 41-44 s old drop inside the bursts (16:55, 16:57, 17:01, 17:02Z on 12-20).
    - The lengths' coefficient of variation is 1.58: burstier than memoryless, not rising with age.

    This is the one existing signal against "our long session wears the camera down". Put it in the findings, in D1's
    reasons, and in §3 as a row: ruled in when the drop rate rises with session age; against when drops cluster by
    clock time across fresh sessions.
  - **E2 is cited as evidence for "not ours".** It shows the hub's link and the shared path were up. It says nothing
    about our protocol against the camera. Move it to "not the hub" in D1's reasons.
  - Give each threshold its reason (60 %, at least 10 drops, ±10 %, 3×, 2/3, 150 ms). See R6.
- **R3 (§1, §4, findings §5): the answer to his point is weaker than written. Say so, and add the prediction he can
  check.**
  - "Neither meets a drop that comes every 14 minutes on average" is wrong twice:
    - 14 min (841 s) is the **median** of the ended sessions; the mean is 2,200 s.
    - With drops at 1.75 per streaming hour in the evening, a 10-minute app view meets one about a quarter of the
      time.
  - "A viewer … sees a short freeze and a quiet reconnect" is an assumption; the app's behaviour is unmeasured.
  - The missing point: **the cloud stream rides the same camera Wi-Fi hop.** If D1's lossy-hop reading is right, a
    cloud view held through an evening burst freezes too. If the cloud view stays smooth through one of our evening
    drops, the hop reading is in trouble. That check costs him no capture app. Name it in §11 as the step before the
    capture, to offer him only if S9 is undecided (Q2.a1 settled "no capture now", not this).
- **R4 (§3 cam2 row, D1): cam2's verdict claims more than E4 shows.**
  - E4 shows the trigger is camera-side: the handshake is slow before our first byte.
  - It does not show that the app's sequence would survive the same slowness where ours fails. Findings §9 is a case
    where our own timing (the 60 s rung right after a drop) meets a camera still busy: 0 of 5 starts published on x5.
  - Reword it: "trigger camera-side; whether our start tolerates a slow camera as well as the app's is open".
  - The fixed 150 ms threshold sits under that read's own published maximum (154 ms). cam1's published starts
    handshook in up to 3,763 ms, so a slow handshake does not by itself fail a start. Use the same camera's published
    maximum (or p90) in the same read.
- **R5 (S9): the dark bound fails by design, and "fewer than 10 drops" has no outcome.**
  - S9 says no drop is dark longer than 15 minutes while the camera answers (no `net_fail` between), at a ceiling of
    12 or more. But failed starts that the camera answers (`rst`) climb the main ladder: 60, 300, then 900 s. Three
    of them pass 15 minutes with no `net_fail`, as on cam2 12-19 11:49Z (3 failed starts, 3,728 s dark). Under R1,
    ceiling-held drops at 12 can also pass 15 minutes.
  - Fix: scope the bound to drops with no failed start between, and count the others apart by cause (rung or
    ceiling).
  - A week with fewer than 10 streaming drops should report "too few drops" with the counts, not "undecided": only
    undecided reopens the capture question.
- **R6 (§9): the binding thresholds have no recorded reason.**
  - §3's numbers decide S9's verdict, but no D-entry says where they come from: 60 % unsent logouts (today 79 %;
    what would a protocol fault give?), at least 10 drops, ±10 % length, 3× out-of-order, 2/3, 150 ms.
  - Add one D-entry, or a reason per threshold. Likewise for `FLAP_SHORT_S` = 300 against the rejected 600 (given)
    and the steps 60/120/300/600 (only "gentler").
- **R7 (§5.4, D6, D7, findings §6): commit the replay.**
  - The flap and ceiling numbers his D7 choice rests on come from a "scratch script, not committed". So does the
    go2rtc-against-end matching in findings §2.
  - Commit the replay as `docs/w38/replay.py`, run by the same form as `analyse.py`, so the table can be re-derived.
  - My independent model agrees on the relative result: the flap ladder at ceiling 12 is about level with ceiling 60
    without it on 12-20, and a 12-12-like spell is held to 8-9 an hour. It differs on today's absolute figure:
    85.6 % up against the spec's 74.5 %, with 70.1 % measured from the ledger (§B3). The models differ, which is
    why the script belongs in the repo.
  - While there, turn D7 into a real choice for him: a numbered list of ceilings, each with the flap ladder:
    - 3: what the hub runs today, and what stays if he says nothing;
    - 6;
    - 12: recommended;
    - 60: the code default.
    - For each: up % on 12-20, the most logins an hour in the 12-12-like and mixed (R1) spells, and the longest dark.
    - Name the risk the ceiling guards against: on 12-12, the camera went `net_fail` after runs at 20 an hour (F1).
      Nobody knows whether that was the login rate or the link, and 12 an hour is a step back toward that rate.

## Nits (R8)

- n1. §5.4 line 203 and D6 say "up to 57 minutes (12-20, 17:02-17:57Z)". 17:02:46-17:57:10Z is 54 min (3,264 s).
  The 57 min (3,407 s) is the 19:19:54Z drop, with a failed start before the ceiling.
- n2. Findings §4 and spec §2 E1: "18 of 18, median 0.94 s". 0.94 s is the median of all 32 published cam1 starts;
  the 18 starts within 90 s of a drop have a median of 0.88 s (§B2).
- n3. §5.1: `at = "login"` for a P1 `net_fail` is not in the closed-set table; add the row.
- n4. §5.2: "returns `None` when … the socket is closed". Say "the socket object is closed (fileno -1)": a socket in
  state 7 (CLOSE after an RST) still answers TCP_INFO, as my check shows (§B5), and the spec wants that value.
- n5. §5.4: "its longest wait is 600 s, plus the ceiling". Failed starts in between still climb the main ladder to
  900 s; say "600 s, or the main ladder's 900 s after failed starts, plus the ceiling".
- n6. §5.5: the structural test must ignore comment lines. `spike-smoke.sh:511, 643, 2529` mention mount-observe in
  comments, and `battery.sh:177, 179` in info text only.
- n7. Findings E3: my own two snapshots, 21 min later, keep the cumulative ratio: cam1 1.59 %, cam2 0.061 % (26×).
  But in the 30 s between them, cam2's rate (70 of 2,917, 2.4 %) was above cam1's (108 of 5,636, 1.9 %). Short
  windows are bursty, which supports summed per-session counters (D4). Say that §3's 3× is over summed
  `ooo`/`si`, as written, and never over a window.
- n8. Evidence the findings hold but do not use: on 12-20 18:08:10Z cam1's `tmo` was followed by a `net_fail
  EHOSTUNREACH` at +69 s. The camera did not answer ARP a minute after a streaming drop, which is the F5 shape in
  short. Frigate's watchdog had logged "No frames received from cam1 in 20 seconds" at 18:07:47Z, with HEVC "Could
  not find ref with POC" errors: partial, undecodable video before our 10 s silence. Both support D1 for that drop.
  They are one case, so n = 1.

## Check 1: the findings' numbers, re-derived

### B1. The copies

The master was alive: `ssh -S $M7C_HUB_SOCK -O check x` → `Master running (pid=3888986)`. Every hub read went through
`bash tests/hub/ssh-exec.sh exec '…'`, read-only. Copies are in my scratchpad (`$S/hub`), never in the repo:

```
$ bash tests/hub/ssh-exec.sh exec 'sha256sum /var/snap/frigate/common/ezviz/state/cam?.ledger | sed "s@ .*/@ @"'
b3d7c4f5eee6758c479c594707e94e9d2d94cbcaa51649e9ffb97ea85f5143b0 cam1.ledger
606a3c2cca0aa6437d05f35f9c0ff037859bcd869f967b91bf4f9a6cebb0d1c8 cam2.ledger
$ sha256sum $S/hub/*.ledger    → the same two hashes
$ wc -l   → 822 cam1.ledger, 751 cam2.ledger  (the findings' 822 and 751)
$ snap list frigate | tail -1 → frigate  0.18.2  x5  -  -  held
```

The library: the hub's `pyezvizapi/streaming/local/session.py` and `…/hcnetsdk/requests.py` hash `12abfc9e11cf…` and
`48fe289e65fc…`, the same as the 2.0.0 wheel copy I read the line references from.

### B2. My own count (`$S/rv/count.py`, independent of `analyse.py`)

It splits sessions by `attempt`, joins logouts by their `a` field (the attempt time) rather than by position, uses the
window 12-18 23:10Z to the last record, and leaves out cam1 12-19 19:39Z-12-20 13:38Z and cam2 12-19 12:53Z-12-20
13:28Z. Output, abridged to the counts:

```
=== cam1: sessions 35, published 32
 streaming ends: unknown_end(syn) 3, session_end+tmo 14, protocol_fail+other 1, session_end+out_idle 12, session_end+rst 1, open 1
 pre-publish ends: start_timeout 1, session_end+rst 1        P1 ends: net_fail+EHOSTUNREACH 1
 streaming ended (non-syn) n=28 len min 17 median 841 max 14180 under300 9
  lens [17, 41, 44, 96, 118, 144, 183, 228, 247, 313, 364, 539, 633, 641, 1042, 1126, 1372, 1588, 1660, 1714, 1901,
        1977, 2422, 3376, 6826, 7030, 11775, 14180]
 logout after streaming end: tmo/(tmo,0) 10, tmo/(nak,1) 2, tmo/(ok,1) 2, out_idle/(tmo,0) 11, out_idle/(nak,1) 1,
                             rst/(ok,1) 1, protocol_fail/(tmo,0) 1      → tmo/unsent 22 of 28
 other camera at streaming ends: other live 19, other not live 3, other excluded 6
  published starts n=28 (with st): connect ms median 9.0 max 3763; login s all 32: median 0.94 max 5.08
=== cam2: sessions 24, published 12
 streaming ends: unknown_end(syn) 2, session_end+tmo 7, session_end+out_idle 1, protocol_fail+other 1, open 1
 pre-publish ends: session_end+rst 9, start_timeout 1, unknown_end(syn) 1, session_end+tmo 1
 streaming ended (non-syn) n=9 len min 18 median 3024 max 34346 under300 1
 logout after streaming end: tmo/unsent 6 of 9 (plus one tmo/sent, two nak/sent)
 other camera at streaming ends: other live 9
  published starts n=9 (with st): connect ms median 8 max 154; plan ms median 184 max 715; login s median 0.95 max 1.56
  failed starts n=11: connect ms [38, 157, 277, 968, 1215, 1582, 1771, 2282, 2340, 2432, 4813]
                      plan ms [3468, 7542, 12358, 12589, 15075, 18381, 23527, 25650, 32634, 52014]
                      login s [1.33, 2.0, 2.79, 2.99, 3.75, 4.9, 6.1, 7.21, 9.27, 13.37, 19.3]
 pre-publish st shape: (rst, 11 calls, no pk) 8; (rst, 11, pk+idr) 1; (tmo, 2 calls) 1; (start_timeout, 11, no pk) 1
 logouts after pre-publish rst: ok/sent 6 (11, 11, 21, 61, 82 ms and 1,051 ms), tmo/unsent 3
```

`$S/rv/count2.py`, dark after each streaming drop (end to next `published`), cam1:

```
  ladder: n 18 sum 1262 min 67 max 77 med 70
  ceiling?: n 6 sum 8771 (261, 264, 1279, 1282, 2421, 3264)
  fails+: n 2 sum 6372 (2965, 3407)                   all dark sum 16405  → ceiling share 15143/16405 = 92.3 %
  within 90s of a streaming end: {'pub': 18} login median 0.88
cam2: fails+ n 5 (157, 482, 410, 146 and 3728); ceiling? n 2 (200, 2839); within 90 s: {'fail': 5}
cam1 ends 13:39-21:58 (12-20): 13 → tmo 7, rst 2, net_fail+EHOSTUNREACH 1, out_idle 3   (all from 16:55Z)
item 6: 12:32:10 attempt, 12:32:11 login_ok, 12:32:17 published, 23:00:51 session_end 37721.026;
        23:01:52 attempt → 23:02:21 published → 23:02:22 stop 29.94; 23:02:53 → 23:03:23 start_timeout;
        23:05:03 → 23:05:33 start_timeout; 12-19 00:01:58 attempt → 00:02:05 published
F5 cam1: net_fail 53, all EHOSTUNREACH, dur median 3.53 (1.9-4.0), gap median 965 s;
         19:34:00 attempt ended session_end+tmo (19:38:16), 13:38:51 attempt published
F5 cam2: net_fail 73, all EHOSTUNREACH, dur median 3.54, gap median 905 s
```

What matches the findings and the spec:
- the 28 streaming ends and their split;
- the lengths (all 28 values identical) and the median of 841 s;
- 22 of 28 unsent logouts, with the [C] table row by row;
- E2 19 of 19, and 9 of 9;
- every E4 value;
- the cam2 table;
- the [G] dark table and the 92 % ceiling share;
- the cam2 dark values;
- the S8 correction (13 ended sessions);
- item 6, including `budget_wait +3085s`: 00:01:52 − 23:10:27 = 3,085 s;
- F5's 53 and 73 attempts and their cadence.

The only miss is nit n2 (0.94 s against 0.88 s).

### B2b. Journal spot checks (read-only, addresses stripped)

```
go2rtc 18:08:08.879Z i/o timeout  ↔ ledger cam1 18:08:10.492 session_end tmo  (1.6 s after; findings: "the tenth tmo … 1.6 s")
go2rtc 19:14:56.849Z i/o timeout  ↔ ledger cam1 19:14:57.388 session_end out_idle (0.54 s; findings: 0.1-1.5 s before our end)
go2rtc 17:02:46.687Z EOF          ↔ ledger cam1 17:02:46.660 session_end rst, logout ok/sent in 24 ms
wpa_supplicant CTRL-EVENT-DISCONNECTED since the deploy: 2 (04:38:49 and 04:40:21 local = 03:38-03:40Z, 12-20)
```

The 17:02:46Z drop is the one cam1 end where the camera was up and reset us; the logout came back `ok`. That is the
ruled-in signature, once in 28. The ceiling then held it dark for 54 min.

### B3. The flap ladder, modelled independently (`$S/rv/sim.py`, `$S/rv/sim2.py`)

- The model uses the repo's `policy.decide` and `Limits`, plus D6 written from the spec text: a failed start, a
  `stop` and an `unknown_end` are skipped; a published session of 300 s or more ends the run; an idle gap of
  3,600 s resets it; the cut is at `unlatch`.
- Drops are camera-side events at fixed wall times. An attempt within 30 s of a drop fails `net_fail`; a start takes
  7 s; an attempt goes 5 s after the first allowed moment.

```
12-20 13:38-23:20Z, cam1's 12 observed drops: today ceil 3  up 85.6%  attempts 13 max/h 3   (longest dark 3223 s)
                                              ceil 60       up 97.5%  13  max/h 4           (72 s)
                                              flap ceil 3   up 94.5%  12  max/h 3           (1072 s)
                                              flap ceil 12  up 97.4%  12  max/h 4           (132 s)
measured cam1 up 12-20 13:38-23:20Z: 70.1%
12-12-like (drop every 60-240 s of wall time for 3.5 h), seeds 1-5, max per hour:
   ceil 3: 3 | ceil 60: 22-26 | ceil 12: 12 | flap ceil 60: 8-9 | flap ceil 12: 8-9   (up: 5-7 % | 45-59 % | 26-34 % | 10-13 %)
length patterns, max logins/h:  (300,1): ceil60 18, flap60 18, flap12 12   (305,1,1): 22, 20, 12
                                (300,): 10, 10, 10                          (299,): 10, 6, 6
```

What this shows:
- **Lockout protection holds.** `auth_fail` still latches (D6 leaves `policy.decide`'s latch alone), and the rolling
  ceiling stays a hard cap in the code (`cap = attempts[-n] + 3600`).
- **12-12 under the flap ladder** is held to 8-9 an hour at any ceiling of 12 or more.
- **12-20's 54 minutes dark** become about 2 minutes at ceiling 12, and about 18 minutes even at ceiling 3.
- **Mixed patterns escape the flap ladder (R1).**

### B4. Drop rate by hour of day (`$S/rv/count3.py`, cam1, x5 window)

```
  00-06Z: 6 drops over 5.5 streaming h = 1.09/h
  06-16Z: 7 drops over 11.0 streaming h = 0.64/h
  16-24Z: 15 drops over 8.6 streaming h = 1.75/h
lengths: mean 2200 median 841 (an exponential would give median 1525); CV 1.58 (exponential 1.0)
```

### B5. TCP_INFO offsets and states (laptop, a local socket pair)

```
len 256 ts 1 lr 0 rtt_us 49 rtx 0 si 22 ooo 0 data_segs_in 21 bytes_recv 1000000
ss: rtt:0.049/0.024 bytes_received:1000000 segs_in:22 data_segs_in:21 lastrcv:5
after peer FIN ts 8
after peer RST ts 7
```

The offsets (52, 68, 100, 140, 224) and the states (1, 7, 8) are right. On the hub, the two live helper sockets
(addresses stripped), 30 s apart at 23:50Z:

```
cam1 segs_in:1554120 rcv_ooopack:24649 retrans:0/30 dsack_dups:28 minrtt:2.444  → 24757 of 1559756 at +30 s
cam2 segs_in:274717  rcv_ooopack:167                       minrtt:2.254  → 237 of 277634 at +30 s
```

## Check 2: verdict D1

- **cam1.** The unsent logout means the TCP connect did not finish within 1.5 s: `camera.logout` sets `sent = 1`
  only after `send_command_frame`, which connects inside it (library `hcnetsdk/api.py:4271-4297`). A small frame on
  a connected socket does not block. An ARP failure takes 1.9-4.0 s (F5), so it also shows as `tmo` within 1.5 s.
  E1 therefore shows the camera unreachable for about a minute after 79 % of drops. It does not show why (R2).
- **cam2.** Trigger camera-side; tolerance open (R4).
- **Can the rule come out either way?** For protocol faults, yes: FIN/RST with an answered logout, `ka`, a fixed
  length. For "our long session makes the camera stall", no (R2).
- **His point.** Partly answered (R3).

## Check 3: the flap ladder and the ceiling

The lockout protection is kept. The 12-12 and 12-20 models are in §B3. Mixed spells break the stated bound (R1). D7
is framed as his call and placed in the deploy ask, which is right. But it gives him one recommendation, not a
choice with its trade-offs (R7).

## Check 4: F2, F3, F4, item 6, F5

- **F2.**
  - Every cited line exists as described: `battery.sh:173, 177, 179, 181, 184`, the pass line at `:190` ("4 plugs
    connected"), the stub at `stub/bin/snap:27`, `battery.test.sh:40, 60` ("PASS: V5 install: 4 plugs connected"),
    `spike-smoke.sh:513, 644` and `m9-rehearsal.sh:89`.
  - `system-observe` is in `apps.frigate.plugs`, `snap/snapcraft.yaml:146`.
  - See n6 on comment lines.
- **F3.** `docs/w37-findings.md:15` and `:62-63` say what the card says. The W-37 spec's `:68-69` note and D11 at
  `:558` are the targets named.
- **F4.** `camera._why_of` at `:230` is `errno.errorcode[e.errno]`, and `cause()` keeps the deepest recognized link.
  With `.get`, both new chains give `tmo`. The existing `test_an_unnamed_errno_is_other` (`test_camera.py:134-135`)
  and `test_a_non_int_errno_is_other` still give `other` (a str errno is hashable, so `.get` returns `None`). The
  spec is correct.
- **Item 6.** Correct (§B2): one 10.5 h session, then three starts that filled the hour, then the ceiling wait.
- **F5.** The counts are correct. "Left the network (off Wi-Fi, address, or block)" is the right limit of what the
  hub can say. The hub's Wi-Fi reassociated once, 03:38-03:40Z on 12-20, inside the spell, as the findings say.

## Check 5: acceptance S1-S9

- S1, S2 and S4 to S6 each name the tests and the mutants that must die. The mutants are meaningful: offsets 228/48,
  sampling after close, call 11 against 10, `FLAP_S[f]`, a failed start ending the run, the idle reset, the `stop`
  count, `every` against the tail.
- S4 must gain the mixed-pattern case (R1).
- S3 has no mutant of its own; the `at` raw-text mutant under S1 covers the text path. Acceptable.
- S7 is a grep, with no code and no mutant. Acceptable.
- S9 is well formed: who reads, when, which tools, the verdict words. But see R5 for the dark bound and the too-few
  case.
- The tag "no step is his" is right.

## Check 6: privacy (the repo is public)

```
$ F="docs/superpowers/specs/2026-12-21-w38-camera-drops-2-design.md docs/w38-findings.md docs/w38/analyse.py"
ipv4 (\b([0-9]{1,3}\.){3}[0-9]{1,3}\b): 0 hits      MAC: 0 hits      his names (5 spellings): 0 hits
serial-like ([A-Z][A-Z0-9]{8,9} with a digit, errno names aside): 0 hits
unifi|ssid|wlan|ezviz_key|password|login=: 0 hits      /home/, scratchpad/, .ssh, socket names: 0 hits
hub hostname, hub user: 0 hits
```

I could not read the network name from the hub (neither `iwgetid` nor `iw` printed one), so I could not grep for it
literally. I read all three files in full and none names a network. **No blocker.**

This report holds no address, serial, login, socket path, network name or person's name. The hub target and socket
appear only as `$M7C_HUB_TARGET` and `$M7C_HUB_SOCK`, and the scratchpad only as `$S`.

## Check 7: the decisions record

D1 to D13 each carry a why. What is missing is the reason for each §3 threshold, and for the flap steps beyond
"gentler" (R6). D6's and D7's whys rest on an uncommitted replay (R7), and D6/D7 state a bound that does not hold (R1).

## Appendix: the reviewer's scripts

They live in my scratchpad (`$S/rv/`), not in the repo: `count.py` (B2), `count2.py` (B2, the dark and item 6 and F5
reads), `count3.py` (B4), `sim.py` and `sim2.py` (B3). They read only the two ledger copies and the repo's `policy`
and `limits`, and print counts and times only. Run as `python3 -I $S/rv/count.py $S/hub/cam1.ledger
$S/hub/cam2.ledger`. The flap rule in `sim.py`:

```python
def flap_end(recs):
    cut = max((i for i, r in enumerate(recs) if r['ev'] == 'unlatch'), default=-1)
    ss = policy._split(recs[cut+1:])
    f, last_end, prev_a = 0, None, None
    for s in ss:
        if s['end'] is None: continue
        if prev_a is not None and s['a'] - prev_a >= 3600: f, last_end = 0, None
        prev_a = s['a']
        if s['published'] is None: continue                       # failed start: skipped
        if s['end']['ev'] in ('stop', 'unknown_end'): continue     # skipped
        if policy._effect(s) == 'rung' and s['end']['t'] - s['published'] < 300:
            f += 1; last_end = s['end']['t']
        else:
            f, last_end = 0, None                                  # a long published session ends the run
    return 0.0 if not f else last_end + (60, 120, 300, 600)[min(f, 4) - 1]
```
