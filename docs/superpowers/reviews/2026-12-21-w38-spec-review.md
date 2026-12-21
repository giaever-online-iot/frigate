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

---

# Re-review of spec rev 2 (f5443d8), 2026-12-21

Scope: the diff `fc5cb11..f5443d8`, which touches the spec, the findings, `analyse.py` and the new `docs/w38/replay.py`,
plus whatever that diff touches. Tree: `origin/spec/w38-camera-drops-2` at f5443d8. Ledger copies: the same two as
above (cam1 b3d7c4f5…, cam2 606a3c2c…). Two new read-only journal reads, through the master only, kept as counts in
`$S/hub`:
- every "No frames received from camN in 20 seconds" line since the deploy, as a time and a camera name (cam1 4,362,
  cam2 4,693);
- every `ffmpeg.camN.* ERROR : [hevc` line, as a time and a camera name (cam1 44,498, cam2 9,680).

## Verdict: approve_with_changes (R9, R10, plus nits)

R1 to R7 are closed. The flap ladder's new bound of 12 logins an hour holds in the committed replay, and in my own
model with other timings and random sequences. One new finding goes further than its evidence: E7's "lost at the
camera" (R9). Fix its wording before the spec goes to him. The card also carries two sets of acceptance steps (R10).
Neither change touches the design's code paths, so a quick look at the diff is enough, not another full review.

## 1. R1-R7: closed, with the evidence

| R | status | evidence |
|---|---|---|
| R1 flap bound | **closed** | §5.4: `u` now counts wasted logins in the hour, and only time resets it. replay [R5]: worst 12/h over 16,104 patterns (rev 1: 20); my model agrees (below). §7 and S4/S13 pin `300-1` ≤ 10, `N-300` ≤ 12 and the 12-12 spell ≤ 8, with a mutant "a long session resetting `u`" |
| R2 three outcomes | **closed** | §3: ours: protocol / ours: session age / the link / camera side, cause open, plus too few drops (< 10). Each has a measurable condition on `at`/`net`/logout/[I] and a "what follows". `at` on streaming drops is now a record check only; E2 is "not the hub"; the session-age row exists (D14 gives its threshold) |
| R3 his point | **closed** | findings §5 and spec §4: median 14 min against mean 37 min; a 10-min evening view meets a drop about 0.27 of the time; the app's behaviour at a drop is unmeasured; the cloud view shares the hop, and that check comes before the capture (§11, D15) |
| R4 cam2 | **closed** | §3: "trigger camera side; our tolerance open"; the threshold is the same camera's slowest published start in the same read, with at least 6 failed starts |
| R5 S9 | **closed** | S9/S18 split the dark into three groups (no failed start and no ceiling hold ≤ 15 min; failed starts apart; ceiling apart); "too few drops" has its own outcome and does not reopen the capture question |
| R6 reasons | **closed** | D14 gives each threshold its reason (10 drops, 60 %, half, ±10 %, 3×, 2× with 2 h of exposure, cam2's 2/3 of ≥ 6, `FLAP_SHORT_S`, `FLAP_S`) |
| R7 replay + choice | **closed** | `docs/w38/replay.py` is committed (D16); §5.4a puts 12 (recommended) / 6 / 3 (today, kept if he says nothing) / 60 to him as a numbered choice, with up %, longest dark, the 12-12 rate, the worst rate and the 12-12 risk stated |
| R8 nits | **closed** | n1-n8 are all in (0.88 s, 54/57 min, the `login` row, `fileno`, 600/900, comment lines, sums only, the 18:08 case) |

## 2. R1 in depth: does 12 an hour hold?

**The committed replay, run by me** (`python3 -I -B docs/w38/replay.py $S/hub/cam1.ledger $S/hub/cam2.ledger`, 4 min
17 s):

```
[R0] cam1 12-20 13:38-23:03:35Z: 12 drops in the model; measured video up 69.2 %
[R1] ceiling 3, no flap ladder (the hub today)  up 73.7 %  max/h 3  longest dark 3223 s
     ceiling 60, no flap ladder                 up 96.7 %  max/h 4  longest dark  380 s
     rev 2 flap ladder, ceiling 3 / 6 / 12 / 60 up 96.6 %  max/h 3  longest dark  380 s
[R2] 12-12-like, seeds 1-5: ceiling 60 no flap max/h 21-25; rev 2 ceiling 12 and 60 max/h 8-8; ceiling 6 6; ceiling 3 3
[R3] every 10 min: rev 2 ceiling 12 up 88.0 % max/h 7 dark 72 s; ceiling 6 74.6 %, 942 s; ceiling 3 33.3 %, 2742 s
[R4] 300-1: today@60 17 | rev 2@60 10      305-1-1: 21 | 10      44-N: 18 | 9      1: 50 | 9
[R5] ceiling 60, no flap ladder: worst 50/h (1)   rev 1 @60: worst 20/h (1-1-300)
     rev 2 @12: worst 12/h (N-300; 57 of 16104)   rev 2 @60: worst 12/h (N-300; 57 of 16104)
```

Every figure in §5.4's table and §5.4a reproduces.

**My own model** (`$S/rv/sim3.py`, rev 2 written again from the §5.4 text, not from `replay.py`): the repo's
`policy.decide`, plus a wait of `FLAP_S[u-1]` from the end of a short live session when it is the last session, with
`u` counting wasted logins whose attempt lies in the hour up to that end, in the tail after `unlatch`. The most
attempts in any hour is taken over a sliding 3,600 s window, so hour boundaries are covered.

```
2954 repeating patterns of 1-3 from N F 0.5 1 30 120 240 290 299 300 301 320 360 450, ceiling 60, 3 h each:
  timing start 7 / retry 5 / net 3.5 / fail 12 s: worst 12 (N-300, N-301, N-320)
  timing start 1 / retry 0.1 / net 0.2 / fail 1 s: worst 12 (the same)
  timing start 2 / retry 0.5 / net 1.5 / fail 3 s: worst 12 (the same)
40,000 random 60-element sequences from N F 1 44 150 250 299 300 305 400 900, fast timing, 4 h each: worst 12
```

What I conclude:
- **12 is the bound** for anything built from these elements, at any of the three timings. Its worst case, `N-300`,
  is the main ladder's own (a failed login is the second rung, 300 s), not the flap ladder's.
- **auth_fail still latches.** D6 adds `flap_end` only to `next_allowed`. `allow = not latched and …` and the latch
  write stay as they are, and §7 keeps "an `auth_fail` after four short live sessions latches at once".
- **Two edges the models do not cover, neither a hole:**
  - An `unlatch` clears `u` and the main ladder (the tail rule). The ceiling still counts every attempt, but at the
    default 60 an hour that straddles the unlatch could see the pre-latch logins plus a fresh 12. This needs an
    `auth_fail` and his own unlatch in between, so it is his action, bounded by the ceiling.
  - A helper or snap restart writes `stop` or `unknown_end`. Neither is a wasted login, and neither triggers the flap
    wait: E13's 60 s spacing and E17's fixed 60 s apply, as today. A `stop` loop is still bounded only by the ceiling
    (W-33 §4, unchanged).
- **The moved test is right.** `test_D3b_a_published_session_resets_the_ladder_to_60`
  (`tests/ezviz/test_policy.py:146-149`) has three `net_fail` logins at 0, 61 and 362, then a session published at
  1270 that ends at 1280. Attempts at 0, 61, 362 and 1263 all lie in the hour up to 1280, so `u` = 4, and the wait is
  600 s: 1280 + 600 = **T0 + 1880**, as §5.4 says. `test_E6_published_resets_the_ladder` keeps 3069, because a failed
  start never triggers the flap wait.

## 3. R2 in depth

The rule now has three outcomes plus "too few drops". Each outcome is a count on the new fields or the existing
records, and each says what follows:
- **ours: protocol** → a design wish for the named step (`ka`, the length, or the close via `net.ts` 7/8);
- **ours: session age** → a planned reconnect;
- **the link** → nothing of ours; his Wi-Fi;
- **camera side, cause open** → the cloud-view check, then the capture;
- **too few drops** → repeat the read.

The "ours: session age" row is the one that can catch "our long session wears the camera down", which is his point.
It can come out either way: today the rate falls with age, and it would need to double upward.

## 4. The ceiling as his choice (D7, §5.4a)

It is fair, with one caveat:
- The four options are numbered. The default when he says nothing (3) is named, and each row gives up %, longest
  dark, the 12-12 rate and the worst rate. The risk (12-12's `net_fail` after 20 logins an hour, cause unknown) is
  stated, and so is the reason 12 is recommended over 60 when every column is equal: it caps what the replays did
  not try.
- The caveat (n9): "keeping 3 is still a gain, 73.7 % → 96.6 %" holds in the drop-time model only. That model assumes
  D1's reading, that drops are camera-side events at wall-clock times, so waiting through a burst costs no
  sessions. In the session-length model, the flap ladder at 3 changes nothing ([R4]: 3 in every row). Say that in
  §5.4a's "why keeping 3" line.

## 5. The new findings E7 and E8, re-derived

### E8 holds

Recomputed from my ledger copies (`$S/rv/e7e8.py`). For each bucket: drops, streaming hours, rate per streaming hour.

```
cam1, ended sessions only (no synthetic): 0-5 min 9 / 1.9 h = 4.75 | 5-30 min 11 / 5.5 h = 2.01 |
                                          30-120 min 6 / 6.5 h = 0.92 | >120 min 2 / 3.2 h = 0.62
```

The findings' table (4.55 / 1.87 / 0.75 / 0.61 over 2.0 / 5.9 / 8.0 / 3.3 h) also counts the open 20:59Z session's
exposure, about 2.1 h, which is the right handling of a session still running. Adding it gives exactly their hours.
Either way the rate falls about sevenfold with age. The clock table (1.48 / 0.95 / 1.93) also excludes the synthetic
ends' unknown exposure; my rev-1 §B4 included it (1.09 / 0.64 / 1.75). The evening peak is the same in both.

### E7: the counts hold. The conclusion "lost at the camera" does not follow yet (R9)

Recomputed from my journal timestamps against my ledger sessions: watchdog lines from `published + 30 s` to the end,
leaving out sessions across the 12-19 01:28-09:41Z journal gap and those with a synthetic end:

```
cam1: 23 sessions the journal covers; 20 with a window of 30 s or more; 9 of those at >= 1 a minute
  (1.05, 1.40, 2.21, 2.74, 2.43, 2.51, 2.08, 2.72, 2.39 a minute: 12-19 10:58Z, 18:23Z, 19:34Z; 12-20 16:58Z,
   17:57Z, 18:02Z, 18:57Z, 19:16Z, 20:44Z); 12-20 13:38Z (3.3 h) 0.01 a minute
cam2: 5 covered, 3 countable, 0 lines in each (the 9.5 h session included); cam2's [hevc] lines inside its sessions: 0
```

- **Count.** 9 of 20 against the findings' "10 of 23, 1.05-4.22 a minute". The difference is `analyse.py` [J]
  rating a 14 s window (the 44 s session at 16:56Z): one line in 14 s is "4.22 a minute", above the watchdog's own
  maximum of 3 a minute. Use a minimum window, for example 30 s, and say 9 of 20 (n10). The finding stands either
  way: about half of cam1's sessions, none of cam2's.
- **Shape.** Inside those sessions the watchdog fires every 20-24 s, back to back:
  - 12-20 18:02-18:08Z: gaps 24, 21, 24, 20, 21, 37, 20, …
  - 18:57-19:14Z: gaps 23, 21, 41, 20, 44, …
  - 20:44-20:54Z: gaps 24, 20, 21, 20, 33, …

  Frigate restarts its reader each time, and the new reader decodes nothing within 20 s.
- **cam1's decoder errors since the deploy.** "Skipping invalid undecodable NALU" 15,106, "Error constructing the
  frame RPS" 14,699, "Could not find ref with POC" 14,693: one set per picture whose reference pictures the decoder
  never had.
- **What our own helper saw.** In those same sessions our `no_video` watchdog (20 s with no access unit while packets
  arrive, W-27 D3) and our `out_idle` (15 s with no output, W-37 D1) did **not** fire for minutes. Access units kept
  coming from the camera, through our helper and go2rtc, to Frigate. What Frigate's reader lacked was a picture it
  could start decoding from: a keyframe, or one whose references had arrived.

So E7 shows that **Frigate had no decodable start point within 20 s, repeatedly, during about half of cam1's
sessions**. It does not show where the keyframes went. Three explanations fit the counts, and they lead to
different owners:
1. **The camera dropped frames before sending** (the findings' reading): a camera behind a congested uplink drops
   pictures, and with them the keyframes or their references.
2. **The camera's keyframe interval is long at those times.** Many cameras' "smart" or H.265+ codecs stretch the
   keyframe interval in static, dark scenes, which would also fit the evening clustering. Then a reader that restarts
   mid-GOP waits longer than 20 s for the next keyframe, and every restart repeats it. The data is fine; the join
   point is not. The fix would be **ours**: send the library's I-frame request again, or have go2rtc or the helper
   hold the last GOP. Today our I-frame request goes only once, at the start (the plan's last step).
3. **A keyframe is lost in our own path.** `annexb.Reassembler` drops a whole NAL on an RTP sequence gap or a
   timestamp change (`annexb.py:302`). A keyframe is the largest NAL, made of the most fragments, so a camera that
   skips RTP packets loses keyframes first, in our helper as in any receiver. This is camera-side loss (1) that our
   design then makes total, and it is also something we could detect.

**What it means for the verdict.** D1 rests on E1 (the camera unreachable after 79 % of drops), E3 (out-of-order),
E8 (no wear with age), and one camera-side close in 28. Those carry "not our protocol" without E7. E7 is about a
different symptom: Frigate dark while our session is **up**. It matters a lot for him:
- The "video up" figures in §5.4/§5.4a and S9 count session time, so about half of cam1's sessions are counted up
  while Frigate shows nothing. The real gain of the flap ladder is smaller than "96.6 % up" reads.
- If explanation 2 holds, part of what he sees as "the camera keeps losing connection" is ours to fix, and cheaply.

**R9 (required before it goes to him):**
- (a) In findings E7, spec §2 E7, D1's reasons and §3's cam1 bullet, replace "so the missing frames were lost before
  TCP: at the camera" with the three explanations above and "not yet decided". Take E7 out of the reasons for D1 (it
  is not about who ends a session), and keep E1, E3 and E8 there.
- (b) State in §5.4/§5.4a that "up %" is session time, not frames Frigate decoded. During E7 spells Frigate may be
  dark while a session counts as up.
- (c) Recommended, and cheap enough to ride in this build: add a third end-record field next to `net`, built from
  counters the helper already has: AUs written, keyframes (IDR) written, the longest gap between keyframes in
  seconds, and NALs dropped on a sequence gap (`Reassembler.drop`). Integers under fixed keys, the same privacy
  argument as `net`. It decides E7 on the next read:
  - sequence-gap drops rising with Frigate's watchdog → explanations 1 and 3 (camera-side loss);
  - no gaps, but a longest keyframe gap over 20 s → explanation 2 (ours: re-request keyframes);
  - regular keyframes and no gaps while Frigate starves → downstream (go2rtc or Frigate).

  If the controller would rather keep the build as is, record (c) as a follow-up and give the S9 read a row for
  E7's three explanations as "open".

## 6. Acceptance steps S10-S18 and the moved test (R10)

- **Measurable, with mutants.** The spec's §8 S1-S9 (rev 2) are measurable and name their mutants:
  - S4: the R1 case, `N-300`, the 12-12 spell, and the D3b move as the only moved test;
  - §7's new mutants: a long session resetting `u`; a failed start not counted; a failed start triggering a wait (E6
    must fail); the window measured from `now`.

  The D3b arithmetic is checked in §2 above.
- **R10 (card hygiene, for the controller).** The card now carries **S1-S9 (rev 1's text) and S10-S18 (rev 2's)**,
  while the spec numbers rev 2's as S1-S9. Remove the stale S1-S9 from the card, or renumber, so that every step is
  checked once and the spec's numbers match the card's. As it stands, S9 (rev 1) still carries the old 15-minute
  dark bound that R5 fixed.

## 7. Privacy (every changed file)

```
$ F="docs/superpowers/specs/2026-12-21-w38-camera-drops-2-design.md docs/w38-findings.md docs/w38/analyse.py docs/w38/replay.py"
ipv4: 0   MAC (colon or dash form): 0   his names (5 spellings) and the operator's host prefix: 0
serial-like ([A-Z][A-Z0-9]{8,9} with a digit, errno names aside): 0
unifi|ssid|wlan|ezviz_key|password|/home/|scratchpad/|.ssh/|cm/: 0   the hub's hostname: 0 in each file
```

**No blocker.** This section holds no address, socket, network name or name either.

## Nits (rev 2)

- n9. §5.4a "Why keeping 3 is still a gain": the 96.6 % at a ceiling of 3 holds in the drop-time model only (§4
  above).
- n10. E7: use a minimum window, for example 30 s, in [J], and give the count as 9 of 20. 4.22 a minute is above the
  watchdog's own maximum of 3 a minute.
- n11. §5.4 says "All 46 other tests … I ran them with the rule patched in". Keep that run's command in the plan, so
  S4/S13's "only test that moves" is re-checked by the build and not taken from the spec.

---

# Re-review of spec rev 3 (ecbfa87), 2026-12-21

Scope: the diff `f5443d8..ecbfa87`, which touches the spec, the findings and `analyse.py`. Checked: R9, R10, n9-n11,
the new `vid` field and §3's E7 rule, and the card's steps S10-S19.

## Verdict: approve_with_changes (R11, R12)

R9 and R10 are closed, the nits are applied, and D1 stands without E7. The new `vid` field is the right instrument,
but two of its five counters are defined on the wrong events of the reassembler. As written, S19's own tests would
fail (`fg` and `dr` would not be 0 on a healthy fake camera, and `fg` would not equal the NALs left out) (R11). The
E7 rule checks the frame rate before the keyframe gap, so a long keyframe gap at night could be filed as the
camera's (R12). Both are text changes to §5.2a, §3 and §7. A diff check is enough after them.

## 1. R9: closed, and D1 holds without E7

- **E7's counts, re-derived.** My rev-2 recount (§5 of the rev-2 re-review, `$S/rv/e7e8.py` against my journal
  timestamps and ledger copies) gives exactly what findings E7 now says:
  - cam1: 23 sessions covered, 20 with a window of 30 s or more, and **9 of 20** at one or more watchdog lines a
    minute, at 1.05-2.74 a minute. My list of sessions is the same as the findings' list: 12-19 10:58, 18:23 and
    19:34Z; 12-20 16:58, 17:57, 18:02, 18:57, 19:16 and 20:44Z.
  - cam2: 5 covered, 3 countable, **0 of 3**.
  - `analyse.py` [J] now rates a session only over a window of 30 s or more.
- **E7's wording.** It now says what the data shows: Frigate starved while our watchdogs stayed quiet, three
  explanations, none decided (findings E7, spec §2). It is out of D1's reasons, and D1 says why.
- **D1 without E7.** It stands. "Not our protocol" rests on:
  - E1: the camera unreachable after 22 of 28 drops, where a protocol fault leaves it answering within milliseconds;
  - E8: the drop rate falls about sevenfold with session age, against wear;
  - the protocol signatures (1 camera-side close in 28, no `ka`, no fixed length).

  E3 adds the link reading. "Hop or camera" stays undecided, as D1 says. E7 never bore on who ends a session.

## 2. The `vid` field and the E7 rule

### R11 (required): `fg` and `dr` count the reassembler's per-packet states, not lost NALs

`annexb.Reassembler.push_ts` sets `drop` on **every** push that yields no NAL, and its own docstring
(`annexb.py:166-171`) names states that are not losses: `fu_part` (a fragment held for more), `held`, `param` (a
parameter carrier, skipped routinely) and `route` (a packet on a non-HEVC payload type, the audio for one). So:
- **`dr`** = "+1 per `push_ts` whose `drop` is not None" counts every middle fragment of every healthy fragmented
  NAL, plus every audio and parameter packet. On a healthy stream it is large. §7's first `vid` case ("`fg` and `dr`
  are 0") fails whenever the fake camera fragments a keyframe, which `--skip-fu-every` assumes it does.
- **`fg`** = "+1 per `push_ts` whose `drop` is `fu_gap`" counts **every fragment after the gap**, not the NAL.
  After the first missing fragment, `_active` becomes `None` (`annexb.py:301-303`). Each later continuation of the
  same NAL then fails `_continues` (`act is None`) and returns `fu_gap` again. §7's "`fg` then equals the NALs left
  out" fails for any NAL with two or more fragments after the gap. D17's line of "1 a minute" also changes meaning
  with the NAL's size.
- **Blind spots of `fu_gap`.** A lost **last** fragment is never seen: the next NAL's start fragment overwrites
  `_active` (`annexb.py:305-306`) with no drop reason. Neither is a lost single-packet NAL, which is not an FU at
  all. So `fg` undercounts camera-side packet loss whenever the lost packet is not a middle or first-continuation
  fragment.

Fix, in §5.2a and §7:
- **`fg`:** count the RTP sequence numbers skipped on the HEVC route (the missing packets), from `pkt.seq`
  continuity per payload type. This sees every lost packet, whatever its place in a NAL. If the build keeps a
  NAL-level count instead, count each lost NAL once: a `fu_gap` while `_active` was set, plus a start fragment
  that finds an unfinished `_active`.
- **`dr`:** count only the loss reasons (`fu_gap` as above, `fu_cap`, `plausible`, `short`), never `fu_part`,
  `held`, `param`, `route`, `frame`, `rtp`, `direct` or `evidence`. Or drop `dr`: the rule does not use it.
- **S18 record quality:** before the rule is applied, the camera's fed sessions should show `fg` near 0. If they do
  not, the camera numbers its RTP packets in a way the per-type count does not fit, and the "packet gaps" row cannot
  be read yet.
- **Mutants:** `dr` counting `fu_part`, killed by the healthy case; `fg` per fragment instead of per lost packet or
  NAL, killed by `--skip-fu-every` with a NAL of three or more fragments after the gap; a lost last fragment not
  counted, killed by a new fake-camera case.

### R12 (required): the E7 rule's order sends long keyframe gaps at night to "the camera"

As written, "long keyframe gaps" needs the AU rate at 80 % or more of the fed sessions' median, and "fewer frames
from the camera" takes any starved session under 80 %.
- E7's starved sessions are mostly evening ones (6 of 9 on 12-20 16:58-20:44Z), and the fed ones include the
  daytime.
- Many cameras lower their frame rate in low light (night mode), so a starved evening session can sit under 80 %
  of a daytime median with no loss at all. If its `kg` is also over 20 s, which is what actually starves a
  restarting reader, the rule files it as "fewer frames: the camera's side". That routes it away from the one
  outcome we can fix.

Fix:
- **Test `kg` first.** `kg` over 20 s gives "long keyframe gaps" whatever the AU rate, and its follow-up (ask for a
  keyframe again) helps whatever the cause. "Fewer frames" then applies only when `kg` is 20 s or less.
- **Compare like with like.** Take the AU-rate median from fed sessions in the same clock band (for example
  16-24Z), or state the fps the camera runs at night as a known.
- **Count keyframes as IRAP.** `AccessUnits` marks only IDR (NAL types 19 and 20, `annexb.py:334-335, 373`). If
  cam1 sends its periodic keyframes as CRA (21), `vid.idr` and `kg` would show "long keyframe gaps" while Frigate,
  which can start at a CRA, is fed. Either count IRAP (types 16-21) for `kg`, or require the fed sessions' `kg` to be
  20 s or less as the control before "long keyframe gaps" can be read.
- **Name the outcome by what it shows.** "Long keyframe gaps (ours to fix)" claims a cause the counter does not
  see. A camera that drops its keyframes under congestion without RTP gaps looks the same. Call it "long keyframe
  gaps: a keyframe request is the fix to try", which is true either way.

**Everything else in the rule is measurable:**
- packet gaps: `fg` a minute;
- fewer frames: the AU rate against a median;
- downstream: all three normal;
- undecided at 2/3, and too few with fewer than 3 starved sessions.

Each outcome says what follows. Once R11 and R12 are in, S19's tests and mutants are enough: the open-gap mutant,
`idr` counting every AU, and `vid` on a P1 end are the right ones.

## 3. R10: the card matches the spec

The card holds S10-S19, and the stale S1-S9 are removed (by the controller, 00:33Z). S12, S14 and S18 now carry
§8's wording with `vid` and the E7 read, and S19 matches §8. One small gap (n12): the card's S10 says "and the P1
`net_fail` login row", but §7's `at` tests have no case for the `login` row of §5.1's table. Add it to §7 (a P1
connect failure gives `at` `login`), and give it a mutant (`login` written on a P2 end).

## 4. n9-n11 and "up %": applied

- n9: "keeping 3 is a gain" now says it holds in the drop-time model only.
- n10: [J]'s window of 30 s; 9 of 20.
- n11: the build re-runs the policy suites before moving `test_D3b`, and expects exactly one failure,
  `1800001880.0 != 1800001340.0`.
- "Up" is session time, not decoded frames, in §5.4 and §5.4a.

## 5. Privacy (changed files: the spec, the findings, `analyse.py`)

```
ipv4 0 / 0 / 0    MAC 0 / 0 / 0    his names and the operator's host prefix 0 / 0 / 0
serial-like 0     unifi|ssid|wlan|ezviz_key|password|/home/|scratchpad/|.ssh/|localhost 0 / 0 / 0
```

**No blocker.**

---

# Diff check of spec rev 4 (98467a9), 2026-12-21

Scope: `ecbfa87..98467a9`, which touches only the spec (+133 / −47). I checked R11, R12, n12, the card's S18 and
S19, and privacy.

## Verdict: approve_with_changes (R13, one line)

R12 and n12 are closed. R11 is closed in substance: `sk` counts missing sequence numbers, `dr` counts only real
losses, and the tests build each lost-packet position. One placement in `sk`'s definition would make it count
healthy parameter packets as lost (R13). It is a one-line text fix, and a diff check suffices after it.

## R11: closed, except R13

- **`sk` per missing sequence number.** It sees a lost first, middle or last fragment and a lost single-packet NAL.
  The step rules are sound:
  - a repeat or a step back adds 0;
  - a renumbering moves the last number seen;
  - the wrap is plain mod 2^16.
  A reordered late packet counts once as missing, which cannot happen over one TCP stream.
- **`dr`.** Only `fu_cap`, `plausible` and `short`, counted in `_no`. After a `fu_cap`, the NAL's later fragments
  fall to `fu_gap` (`_active` is None), which `dr` does not count. So it is one per NAL, as stated, and the test pins
  it ("`dr` 1, not one per fragment").
- **Tests and mutants.**
  - the five-packet case (`sk` 1, not 3);
  - `--skip-pkt first-cont|mid|last|single`;
  - the healthy stream with audio and parameter carriers;
  - mutants for `dr` counting `fu_part` or `fu_gap`, and for `sk` counted per `fu_gap`.
  These kill the faults I named.

### R13 (required): `sk` "after the route check" misses parameter carriers on the video payload type

In `push_ts`, the parameter-carrier check comes before the route check (`annexb.py:258-262`). A body starting
`00 01` or `00 02` returns `_no("param")` before `_is_hevc_route` is ever asked. The repo's own test sends such a
carrier on PT 96, the video type, inside the video sequence (`test_annexb.py:244`, seq 2). If the camera numbers
its carriers in the video sequence, `sk` updated "after the route check" never sees their numbers. The next video
packet then shows a step of 2, so every healthy parameter carrier adds 1 to `sk`.

- **What it would do.** The S18 control (fed `sk` under 0.1 a minute) would then fail on every read whose camera
  resends parameter sets often, so the "packet gaps" row would read undecided. Or, if the rate fell just under the
  control, `sk` would be inflated by our own skipping and could push a starved session into row 1, "the camera's
  side".
- **Fix (§5.2a's `sk` row):** record the last sequence number per payload type for every packet `_rtp_of` parsed,
  right after `_track`, before the parameter check. Add the step to `sk` only for packets on the video route (or on
  PT 96 while it is held).
- **§7:** in the healthy-stream case, a parameter carrier numbered inside the video sequence gives `sk` 0. Add the
  mutant: `sk` updated after the parameter check.
- **Note.** `frame` and `rtp` failures happen before any sequence number is known, so a body lost there would count
  in `sk` if it carried video. On the hub these should be rare, and the fed-session control catches a steady rate.
  One sentence in §5.2a saying so is enough.

## R12: closed

- **The order.** Packet gaps, then `kg`, then the frame rate, then downstream. The night case (half the frame rate,
  `kg` 30,000, filed as "long keyframe gaps") and its mutant pin it.
- **`kg` over IRAP (16-21).** `idr` and the publish point are unchanged. The CRA fixture and the "IDR only" mutant
  pin it.
- **The two controls** (fed `sk` median under 0.1 a minute; fed `kg` of 20 s or less in 2/3 of the fed sessions)
  are stated in §3 and S18. Each turns the read undecided rather than wrong.
- **The clock band** is the same camera's fed sessions in the same band, with fewer than 3 of them giving
  undecided.
- **The renamed row** says what the counter shows. Each row has a reachable case in §7.
- **The rule as a function in `analyse.py` [L]**, tested on hand-written lists, is right (D16).

Two nits, no change needed before the plan:
- **n13:** a session that spans two clock bands has no band defined. Say which: the band holding most of its time,
  or that of its `published`. The 3.3 h fed cam1 session of 12-20 13:38Z spans 06-16Z and 16-24Z.
- **n14:** `kg` is a maximum over the whole session, so one rare gap in a 9 h fed session counts as much as a steady
  pattern. The fed-`kg` control may then fail on long, healthy sessions. If the first read shows that, a count of
  IRAP gaps over 20 s an hour would be the steadier figure. Not needed now; noted for the S18 read.

## n12: closed

§7 has the `login` row (a P1 `net_fail`, the port closed, writes `at` `login`; a P2 end never does) and its mutant.

## The card

S18 and S19 match §8:
- S18: the two controls first, then the rule in order.
- S19: the reassembler cases, `--gop-s`, open-GOP (CRA), `--skip-pkt`, the open gap, P2/P3, and the E7-rule
  cases with both controls.

S10 and S12 also match. Once R13 is in, S19's "a healthy stream with audio and parameter packets gives `sk` 0" pins
it, provided the carrier is numbered inside the video sequence. R13's §7 line says so.

## Privacy (the spec)

ipv4 0, MAC 0, his names and the operator's host prefix 0, serial-like 0, network/key/path words 0. **No blocker.**

---

# Diff check of spec rev 5 (8c081e1), 2026-12-21

Scope: `98467a9..8c081e1`, which touches only the spec (+28 / −7).

## Verdict: approve

- **R13: closed.**
  - §5.2a's `sk` row now records each parsed packet's sequence number per payload type right after `_track`,
    before the parameter-carrier check. The step counts only on the video route, or on PT 96 while held.
  - A healthy carrier numbered inside the video sequence therefore leaves a step of 1, not 2. I checked this
    against `annexb.py:255-262` (`_track`, then `param`, then the route).
  - The `frame`/`rtp` sentence is in.
  - §7's healthy case now numbers its carriers inside the video sequence on PT 96, and the mutant moves the
    recording back after the check. That case kills it.
- **n13: closed.** A session's clock band is the band holding most of its time. Check: 13:38Z + 3.3 h gives
  2 h 22 min before 16:00Z and 56 min after, so 06-16Z, as stated.
- **n14: closed as a note.** §3 says the fed-`kg` control may fail on long sessions, and that the controller
  reports it at the first read. Nothing is built now, which is the right call for a statistic not yet seen to
  misbehave.
- **Card.** §8 is unchanged in this diff, and the card's S19 still matches it word for word in substance. The
  carrier-numbering detail lives in §7's case, which S19 points to.
- **Privacy** (the spec): ipv4 0, MAC 0, names and host prefix 0, serial-like 0, network/key/path words 0.

Nothing open from slot 2's rounds: R1-R13 and n1-n14 are all closed or recorded as notes.
