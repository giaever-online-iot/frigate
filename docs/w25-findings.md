# W-25 findings: laptop runs for the hub camera audio spec

All runs on the laptop, 2026-12-09, on loopback only. No hub, no camera, no network host. Tools: the snap's own
ffmpeg (`usr/lib/ffmpeg/8.0/bin/ffmpeg`, unsquashed from the local amd64 snap, `ffmpeg version
n8.1.1-9-g58d4114d36-20260602`) and the go2rtc binary the tests use (`go2rtc version 1.9.14 (b5948cf) linux/amd64`).
CPU: Intel Core Ultra 7 165U, 14 threads.

## Input

A synthetic MPEG-TS like the one the helper writes, plus an AAC track: `testsrc2` 640x360 25 fps encoded HEVC (libx265,
GOP 50) and a 440 Hz sine at 16 kHz mono encoded AAC-LC 32 kbit/s, muxed by ffmpeg as MPEG-TS (AAC as ADTS, stream
type 0x0F). ffprobe: `hevc Main` and `aac LC 16000 Hz 1 ch`.

go2rtc config: `api 127.0.0.1:19840`, `rtsp 127.0.0.1:18554`, webrtc off, one empty stream `x` that accepts a push.

## R1. ADTS AAC cannot be stream-copied into the RTSP push

```
ffmpeg -re -f mpegts -i in.ts -map 0:v -map 0:a -c copy -f rtsp -rtsp_transport tcp rtsp://127.0.0.1:18554/x
[rtsp] AAC with no global headers is currently not supported.
[out#0/rtsp] Could not write header (incorrect codec parameters ?): Invalid data found when processing input
exit 183
```

The same with `-bsf:a aac_adtstoasc`: the same two lines, exit 183. ffmpeg writes the RTSP SDP before the
bitstream filter has produced the AudioSpecificConfig.

## R2. LATM pushes, but go2rtc does not hand it on

```
ffmpeg ... -c copy -rtpflags latm -f rtsp ...         (ran until the timeout: the push works)
go2rtc /api/streams?src=x producer medias: ['video, recvonly, H265', 'audio, recvonly, MP4A-LATM/16000']
ffprobe rtsp://127.0.0.1:18554/x (a consumer through go2rtc): stream|codec_name=hevc   (no audio stream)
```

## R3. Re-encoding the audio in the push works

```
ffmpeg -re -f mpegts -i in.ts -map 0:v -map 0:a -c:v copy -c:a aac -b:a 32k -f rtsp -rtsp_transport tcp rtsp://127.0.0.1:18554/x
go2rtc producer medias: ['video, recvonly, H265', 'audio, recvonly, MPEG4-GENERIC/16000']
ffprobe through go2rtc: stream|codec_name=hevc / stream|codec_name=aac|sample_rate=16000|channels=1
ffmpeg -i rtsp://127.0.0.1:18554/x -t 4 -map 0:a -f null -   -> exit 0 ("audio decode through go2rtc: ok")
push process: user 0.19 s, sys 0.03 s over 15.02 s wall (video copy + audio re-encode)
```

CPU of the audio re-encode alone, 20 s of 16 kHz mono, as fast as possible: `user 0.17 s, sys 0.01 s` (copy-only video
for comparison: `user 0.01 s`). So about 0.9 % of one laptop core in real time. The hub's arm64 cores are slower; the
hub figure is not measured.

## R4. A dead audio track holds the video back by ffmpeg's interleave limit

Input `gap.ts`: 30 s of video, audio only for the first 3.904 s. Push with the R3 command (re-encode), consumer
`ffmpeg -rtsp_transport tcp -i rtsp://127.0.0.1:18554/x -map 0:v -c copy -f null - -progress <file>` started 2 s after
the push, run for 22 s. Cumulative video frames at the consumer, one `-progress` sample every 0.5 s:

```
default interleaving:
0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 10 23 35 48 60 73 85 98 110 123 135 148 160 173 185 198 210 223 235 248 260 273
-max_interleave_delta 500000 (0.5 s):
0 0 12 25 37 50 62 75 87 100 112 125 137 150 162 175 187 200 212 225 237 250 262 275 287 300 312 325 337 350 362 375 387 400 412 425 437 450 462 475 487 500 512
```

With the default (10 s) the consumer got no video for about 10 s after the audio ended, then 25 fps with that lag.
With the cap at 0.5 s the video flowed at 25 fps (12.5 frames a sample) throughout. The capped push logged one
warning: `Packets poorly interleaved, failed to avoid negative timestamp -768 in stream 1`.

## R5. The exact switch-on argv, and the interleave option's unit (rev 3, after the spec review's I1)

Same `in.ts` (HEVC + ADTS AAC 16 kHz mono), same go2rtc and snap ffmpeg, under the suite lock
(`flock -w 3600 /tmp/claude-1000/chim-suites.lock`). The push is the spec's switch-on argv with the encode pinned:

```
ffmpeg -hide_banner -loglevel error -re -f mpegts -i in.ts -map 0:v -map 0:a? -c:v copy -c:a aac -b:a 32k \
  -ar 16000 -ac 1 -max_interleave_delta <v> -f rtsp -rtsp_transport tcp rtsp://127.0.0.1:18554/x
```

run for 6 s (`timeout 6`), with an ffprobe through go2rtc 2.5 s in:

```
<v> = 0.5s:    push exit 234
  [rtsp] [Eval] Invalid chars 's' at the end of expression '0.5s'
  [rtsp] Unable to parse "max_interleave_delta" option value "0.5s"
  [rtsp] Error setting option max_interleave_delta to value 0.5s.
  [out#0/rtsp] Could not write header (incorrect codec parameters ?): Invalid argument
  consumer: method DESCRIBE failed: 404 (Not Found)
<v> = 500000:  push exit 124 (ended by the 6 s timeout; it was still pushing)
  consumer: hevc / aac,16000,1
```

`-max_interleave_delta` is an integer in microseconds. Revision 2 of the spec wrote `0.5s`, which ffmpeg refuses:
a switch-on helper with that argv would publish nothing. R4 ran `500000`, which is the right spelling.

## R6. Gate S3(d) on the laptop: the restart gate, synthetic source (plan Task 1, spec D14)

Tool: `docs/w25-gate/restart_gate.py` (plan Task 1 moves it to `tests/ezviz/`). The snap's go2rtc 1.9.14 and ffmpeg
n8.1.1, loopback only, under `flock -w 3600 /tmp/claude-1000/chim-suites.lock`. go2rtc runs an `exec:` source that
plays one 20-second session per start with the spec's switch-on argv (§5.4); go2rtc restarts it for its consumer, as
it restarts ezviz-source. The consumer is Frigate 0.18.2's one detect+record command (`_get_ffmpeg_cmd` order: the
input preset, `-i rtsp://127.0.0.1:<port>/cam1`, the `preset-record-generic-audio-copy` segment output, then
`-r 5 -vf fps=5,scale=320:180 -f rawvideo pipe:`). Each session replays the same file, so the source's timestamps
start at the same value in every session, as the reviewer's harness did. Sessions: `av` HEVC + AAC tone, `s` HEVC + AAC
silence (`audio=silent`), `v` HEVC only (today). Checks: P1 no muxer error; P2 a segment at least every 12 s and
within 12 s of the end; P3 detect at 0.9-1.5 x 5 fps over each stretch between restarts (4 s cut off at each end);
P4 the last complete segment has audio.

The first round (5 runs) had a harness bug: the source stopped after its last session, so its P2/P3 were not valid. It
is left out below, except for its P1 lines (muxer errors are real wherever they occur). Every run below has 2 to 4
restarts.

| Frigate input preset | Sessions | Mitigation | Runs | PASS | What failed |
|---|---|---|---|---|---|
| `preset-rtsp-restream` (today) | v,v,v,v | none (today, video only) | 3 | 0 | 3/3 `pts/dts pair unsupported`, record dead for 75 s; detect stalled for 32-52 s, or flooded (6497 fps: ffmpeg duplicating frames over a timestamp jump) |
| `preset-rtsp-restream` | av,s,av,av / av,av,av,av | none | 2 | 0 | muxer error and record dead (1); detect stalled 35 s (1) |
| `preset-rtsp-restream` + `-fflags +genpts` | av,s,av,av | 2a | 1 (round 1) | 0 | P1: `pts/dts pair unsupported` |
| `preset-rtsp-restream` | av,s,av,av | 1: source PTS continue across sessions (`-itsoffset`) | 2 | 0 | muxer error, record dead (1); 17 s segment gap, detect stalled (1) |
| `preset-rtsp-restream`, record via `?video` | av,s,av,av | 3 | 1 | 0 | muxer error, record dead, detect stalled 32 s |
| **`preset-rtsp-generic`** (`-use_wallclock_as_timestamps 1`, `+genpts+discardcorrupt`, `-avoid_negative_ts make_zero`) | **av,s,av,av** | **2b** | **4** | **4** | none: max segment gap 11.0 s, detect 4.94-5.09 fps in every stretch, audio in the segments |
| `preset-rtsp-generic` | v,v,v,v | 2b, video only | 1 | 0 | only P2: one segment gap of 13.0 s (> 12); no muxer error, detect 4.96-5.00 fps |

After the table, P3 gained its upper bound (1.5 x fps; before it, a duplicate flood such as 6497 fps counted as a
pass, though each such run had already failed on P1 or P2). Rerun with that harness, which is the one committed:
`preset-rtsp-generic`, av,s,av,av: PASS (4 restarts); `preset-rtsp-generic`, av,s,av,av,av,av: PASS (6 restarts, max
segment gap 11.0 s, detect 4.87-5.09 fps); `preset-rtsp-restream`, av,s,av,av: FAIL (P1 `pts/dts pair unsupported`,
P2 75 s, P3 a flood of 1892-2246 fps). Through the wrapper `restart-gate.test.sh`: PASS; and with only
`-use_wallclock_as_timestamps 1` taken out of the generic preset (the wrapper's mutant): FAIL (P1 `pts/dts pair
unsupported`, P2 75 s, P3 a flood of 4439 fps). So the wall-clock option is what fixes it, not `+genpts`,
`+discardcorrupt` or `-avoid_negative_ts make_zero`. **`preset-rtsp-generic` with audio: 7 of 7 runs pass.**

Verdict lines are in the scratch logs `gate-matrix-2.log`, `-3.log`, `-4.log` and `gate-wrapper.log` (not in the repository).

What this shows:
- **Mitigation 2b (`preset-rtsp-generic` as the camera's input preset) passes S3(d) on the synthetic source: 7 of 7
  runs.** Mitigations 1, 2a and 3 fail. The plan uses 2b (D14 lets the plan pick it). The real helper must pass the
  same gate again (plan Task 11).
- **Today's video-only setup fails the same gate: 3 of 3 runs.** So R7 is not caused by the audio. A restart of the
  source breaks Frigate's record output (and can stall or flood detect) with `preset-rtsp-restream` with or without
  sound. Sound makes no difference that 5 runs can show.
- *Hypothesis, not isolated:* each session's ffmpeg starts a new RTSP push with new RTP timestamp bases, so a consumer
  that keeps the RTP timestamps (`preset-rtsp-restream`) sees them jump at each restart, back (the muxer error) or
  forward (the duplicate flood, or a stall). Mitigation 1 changes only the source's PTS and does not help, which fits.
  Wall-clock stamping removes the jumps.
- Not shown: whether the real helper on the hub shows the same failure today (the W-23 soak logs were not read for
  it), what wall-clock stamping does to lip-sync inside recorded segments (plan Task 11 measures S2 at the
  Frigate-shaped consumer too), and the hub's CPU with this preset.

**Build worktree runs (plan Task 1 Step 6, 2026-12-09, feat/w25-camera-audio, under the suite lock, snap ffmpeg n8.1.1
and go2rtc 1.9.14 from the local amd64 file).** The harness and its test moved to `tests/ezviz/` (19 tests OK; all ten
mutants of Step 3 caught). The wrapper `tests/ezviz/restart-gate.test.sh` three times, then one control run of today's
input preset (recorded, not asserted):

```
restart-gate: PASS source=synth sessions=av,s,av,av input=generic record=full continuous=0 restarts=4   (P2 max gap 11.0 s, P3 4.94-5.09 fps)
restart-gate: PASS source=synth sessions=av,s,av,av input=generic record=full continuous=0 restarts=4   (P2 max gap 11.0 s, P3 4.87-5.09 fps)
restart-gate: PASS source=synth sessions=av,s,av,av input=generic record=full continuous=0 restarts=4   (P2 max gap 11.0 s, P3 4.95-5.15 fps)
restart-gate: FAIL source=synth sessions=v,v,v,v input=restream record=full continuous=0 restarts=3     (control: P1 pts/dts pair unsupported, P2 75 s, P3 flood, P3b 22.5 s stall)
```

The wrapper's mutant (the generic preset without `-use_wallclock_as_timestamps 1`) gave `FAIL` (P1 `pts/dts pair
unsupported`, P2 55 s, P3 a flood of 3510 fps), rc 1. **The gate holds in the build worktree: 3 of 3 PASS with
`preset-rtsp-generic`; today's restream input, video only, fails again (3 earlier (R6) plus this one).**

## R7. Gate S3(d) on the built helper: FAIL on P2 and P3b (plan Task 11, Step 4)

(This section's number is this file's own; the spec's risk R7 is "the record output dies at a helper restart".)

**Setup (2026-12-10, feat/w25-camera-audio at 87b8373 plus the uncommitted Task 11 harness, laptop, under the suite
lock).** Snap ffmpeg n8.1.1 and go2rtc 1.9.14 unsquashed from the local amd64 snap file (sha256 6c908822…098e). The
helper is a private copy of `spike/ezviz/ezviz_source` with exactly three constants changed (`CAP_ATTEMPTS = 100`,
`SPACING_S = 1`, `LADDER_S = (1, 1, 1)`; the test diffs the copy and finds only those three lines), run through the
snap's `bin/ezviz-source` wrapper with `SNAP`, `SNAP_DATA` and `SNAP_COMMON` in a temporary directory. The fake camera
on 127.0.0.1 (`fakecam.py --real-shape --audio <10-s tone> --close-after-s 25 --desc43-sessions 1,0,1,1,1`) ends each
media session after 25 s and sends no 0x43 in the second, so the helper plays `on`, `silent`, `on`, `on`, … The gate:

```
restart_gate.py --source exec --exec "<snap>/bin/ezviz-source cam1 {output} audio" --starts-ledger <ledger> \
  --input generic --record full --keyint-s 2 --run-s 150
```

(go2rtc's exec line gets `#killsignal=15#killtimeout=5`; the gate's go2rtc runs with `log: {exec: debug}`, the only
level at which go2rtc 1.9.14 logs an exec child's stderr, so P0 can read the helper's `published audio=` lines.)

**Two runs, the same verdict (one after S3(b) in the same lock hold, one alone):**

```
restart-gate: ok   P0 >= 3 restarts, on -> silent -> on (5 restarts, sessions on,silent,on,on,on,on)
restart-gate: ok   P1 no muxer error (0 lines)
restart-gate: FAIL P2 a segment every <= 12 s (15 segments, max gap 16.0 s)
restart-gate: ok   P3 detect 0.9-1.5 x 5 fps between restarts (6-23 s 4.82 fps; 31-50 s 6.55 fps; 58-77 s 6.44 fps; 85-102 s 6.45 fps; 110-128 s 6.17 fps; 136-150 s 6.69 fps)
restart-gate: ok   P4 the last complete segment has audio (streams: video audio)
restart-gate: FAIL P3b no detect stall over 5 s (80 s for 7.5 s, 53 s for 7.0 s, 26 s for 7.0 s, 1 s for 6.5 s, 107 s for 6.0 s, 133 s for 5.5 s)
restart-gate: ok   info restarts at (0.2, 27.0, 53.8, 80.5, 106.5, 132.2)
restart-gate: FAIL source=exec sessions=- input=generic record=full continuous=0 restarts=5      (exit 1)
```

The first run: the same lines, max segment gap 16.0 s, stalls 6.0-7.5 s, P3 4.91-6.57 fps, restarts at (0.1, 26.9,
53.7, 80.7, 106.8, 132.5). Both ledgers: six `attempt login_ok published` sessions, five `session_end`, one `stop`.
Segment start times in the second run (s): 6.5 17.5 33.5 38.5 48.5 60.0 67.0 77.0 87.0 98.0 112.6 117.6 127.6 138.1
147.1; the two gaps over 12 s (16.0 and 14.6 s) each hold a restart.

**What the failing checks measure here (measured):** every restart is an outage of about 6-7 s on the wire. In the
second run's go2rtc log, `session_end` to the next `published`: 6.85, 6.76, 7.12, 5.79 and 5.64 s; the helper's
`launch` (exec start to publish) is 5.79-6.13 s in all six sessions, and three of the five restarts first spend
go2rtc's 1-s retry on a helper start that ends at once with `budget_wait next allowed +0s`. Detect stalls for that
long (P3b), and the segment that holds the outage lasts 10 s plus the outage (P2). The first stall (1 s for 6.5 s) is
the first launch.

**What does not fail (measured):** no muxer error (P1), the detect rate between restarts (P3), audio in the last
segment (P4), and a new segment after every restart: the record output survived all five restarts in both runs, with
`on` -> `silent` -> `on` among them. The Frigate-shaped ffmpeg's stderr had 760 lines in the second run: 724
`[aost#0:1/copy] Non-monotonic DTS; previous: N, current: N; changing to N` (the audio copy into the segments; P1's
pattern does not match it) and 3 x 9 HEVC join lines (`Could not find ref with POC`, at session starts).

*Reading, not isolated:* the restart outage is the helper's start-up (login, then about 5 s until its ffmpeg's push is
up), and today's video-only helper has it too (the data run below stalls 7.0 and 6.0 s at its restarts). The bound of
12 s per segment and 5 s per stall was set on the synthetic source (R6), which restarts at once. No D14 mitigation was
tried: Task 11 stops here (plan Step 4).

**Data run (Step 4): switch off, `--input restream`** (today's exec line `exec:<snap>/bin/ezviz-source cam1 {output}`,
today's Frigate input preset), same budget copy, fake `--close-after-s 25`:

```
restart-gate: FAIL P0 >= 3 restarts, on -> silent -> on (2 restarts, sessions off,off,off)
restart-gate: ok   P1 no muxer error (0 lines)
restart-gate: FAIL P2 a segment every <= 12 s (4 segments, max gap 117.0 s)
restart-gate: FAIL P3 detect 0.9-1.5 x 5 fps between restarts (31-50 s 1081.11 fps; 58-150 s 1146.55 fps)
restart-gate: FAIL P4 the last complete segment has audio (streams: video)
restart-gate: FAIL P3b no detect stall over 5 s (26 s for 7.0 s, 1 s for 6.0 s)
restart-gate: ok   info restarts at (0.1, 27.0, 53.8)
restart-gate: FAIL source=exec sessions=- input=restream record=full continuous=0 restarts=2      (exit 1)
```

Helper `published audio=off` three times, launch 5.96-6.08 s; segments stop at 33 s and detect floods from the first
restart on (the restream failure of R6, now with the built helper). The third session (published at 60 s) never
ended before the run's end at 150 s; not looked into.

**Two more measurements from the same build runs (S2 and S3(b) of Task 11), recorded because they bear on the
recordings with sound:**

- *Measured:* in the Frigate-shaped consumer's recorded segment, the audio packets come in bursts of 11 every
  0.70 s, each burst stamped within 0.5 ms (`ffprobe -show_entries packet=pts_time`: 0.135000-0.135563,
  0.854938-0.855563, 1.535250-1.535875, …). With `-use_wallclock_as_timestamps 1` (preset-rtsp-generic) a burst gets
  the arrival time of its RTP packet, so the audio in a recording is late by up to the burst's length. The lip-sync
  check S2 at that consumer measured 81 ms in one run and 632 ms in another. The same bursts are the Non-monotonic
  DTS lines above, and S3(b)'s A3 m5 check counted 659 of them at the Frigate-shaped consumer (0 at the fresh one).
  *Hypothesis, not isolated:* ffmpeg's RTP muxer packs AAC frames into one RTP packet up to its default mux delay of
  0.7 s (11 x 64 ms), in the helper's push.
- *Measured:* at the fresh go2rtc consumer, S2's click came 120 ms after its white frame. 64 ms of it was the
  fixture's (the ADTS file's first frame is the encoder's 1024-sample priming); with that frame stripped the click
  decodes at 4.000 s in the file (4.060 s before, in 10-ms blocks). *Reading:* the rest, about 56 ms, is the helper's start: silence from the first IDR,
  then the first real frame snapped on. A later run measured 380 ms because that consumer missed the first 0.32 s of
  video (its first decoded frame was the clip's second IDR): 380 - 320 = 60 ms. *Hypothesis, not checked:* go2rtc
  sends its consumers no RTCP sender report, so ffmpeg bases each stream on its own first packet and a consumer that
  misses the start of one stream measures a shifted pair.

## R8. Spec-change note (Task 11, 2026-12-10)

Proposals for the spec review, from laptop runs against the fake camera (snap ffmpeg n8.1.1, go2rtc 1.9.14, under the
suite lock, private helper copies, nothing in the helper changed in the repo). R7 has the gate's first runs; every
other command and number is in the build's Task 11 report (sections Diagnostic B, C, D and "Gate numbers").

**A. Gate S3(d), P2 and P3b.**

- *The video-only baseline (today's helper and argv), `--input generic`, 2 runs, 10 restarts:*
  - each restart is 5.77-7.59 s with no stream (go2rtc's log, `session_end` to the next `launch=`);
  - detect stalls 6.0-7.5 s;
  - max segment gap 16.5 and 15.0 s;
  - P1 and P3 pass. P0's order and P4 do not apply without audio.
- *K2* (`-analyzeduration 500000` on the helper ffmpeg's input, with `-muxdelay 0`), switch on, 4 runs:
  - restart outage 1.15-2.63 s;
  - P3b passes 4/4: no stall over 5 s;
  - P2 passes 1/4. The 3 failures are all 13.0 s and all on the first segment, with no restart in that gap. Gaps that
    hold a restart are at most 11.5 s.
- *Proposal, by the decision rule.* K2 does not pass at today's bounds, so: loosen the bounds from the baseline, with
  margin.
  - **P3b: no stall over 10 s** (measured up to 7.5 s).
  - **P2: a segment at least every 20 s** (10 s segment + 2 s keyint + 8 s outage; measured up to 16.5 s).
  - Neither bound comes near R7's failure (Frigate's 120-s record watchdog).
- *What K2 still gains:*
  - restarts about 4.5 s shorter;
  - no detect stall over 5 s;
  - the crushed audio at a session start (see C) falls from about 4 s to 0.8 s.
  - With K2 the bounds could be P3b 5 s and P2 14 s.
- *K2's detection on the fake.* 23 sessions found video (hevc 1920x1080 25 fps) and, with the switch on, audio (aac LC
  16000 mono) every time. That includes audio starting 1 or 3 s late and a first IDR 1 s late. go2rtc's medias and the
  published line were as expected each time.
  - Late camera audio cannot reach the probe: the helper writes silence from the first IDR. A late IDR only delays the
    probe's start.
- *K2 risks the fake cannot show:*
  - a slow or late first IDR, or parameter sets not on the first IDR;
  - camera audio timing, unknown until GB;
  - a stream missing from go2rtc's view: `-map 0:a?` drops an audio stream that 0.5 s of probing missed, which changes
    the track set (D5′);
  - wrong parameters from a short probe, such as the fps of a variable-rate camera.
- *Proposed real-camera acceptance step for K2.* Belongs in gate GB (Task 4, the real-camera probe), with a repeat in
  the hub soak; the controller decides.
  - What to run: per camera, ≥ 10 helper sessions with the K2 argv, with the switch on and off, and the helper
    ffmpeg's input logged at info (a diagnostic copy: production logs at error to /dev/null).
  - Pass, in every session: ffmpeg's input lists HEVC at the camera's GB-measured size and fps, and (switch on)
    `aac (LC), 16000 Hz, mono`; no "could not find codec parameters"; go2rtc's producer medias are H265
    (+ MPEG4-GENERIC/16000); `published audio=` is as GB expects; a fresh consumer decodes ≥ 0.9 × fps for 10 s.
  - Any failure: drop K2 and keep the loosened bounds.

**B. The switch-on argv gains `-muxdelay 0` (before `-f rtsp`).** It packs one AAC frame per RTP packet; today's
default packs up to 0.7 s.
- At the Frigate-shaped (generic) consumer: S2 lip-sync 632 / 632 ms before, 28 / 32 ms after (25-27 ms in later
  runs).
- S3(b) A3 m5 count: 649 before, 22 after (all at the session start).
- Audio bursts: 11 frames every 0.72 s before, 1 frame every 64-80 ms after.
- The fresh consumer is unchanged (60 ms), and video only is unchanged.
- `-max_delay 0` does the same on this build.

**C. The start-up DTS lines and the A3 m5 check.**
- *Cause:* the helper ffmpeg's input probe. It publishes about 6 s after its start and then sends its backlog at once:
  35-55 video and 17-64 audio packets reach the consumer in 0.3 s. A consumer that joins after the start sees none
  (0/3).
- *Not the cause:* the silence fill (no audio gap: 4, 8, 7 lines), and AAC before the first IDR (there is none).
- go2rtc amplifies the lines: 1-4 without it, against 19 with it in the same wave.
- Candidates (DTS lines per run):
  - `-muxdelay 0` alone: 2-42;
  - K1, ignore the first 2 s: 0 in every run (a 1-s window leaves 8 and 4 in two runs);
  - K2: 0-5;
  - K3, drop audio for 1 s after the IDR: 31-48. K3 also puts a fresh consumer's audio 0.7-1.0 s early: rejected.
- **Proposal: K1. The A3 m5 check ignores the first 2 s of each consumer's session.** That covers Non-monotonic DTS
  lines with audio DTS under 2 s, plus the segment muxer's one-time `Timestamps are unset in a packet for stream 0`.
  That line appears whenever the consumer catches the first IDR, **with the switch off too**, so the check as written
  cannot pass even for today's video-only stream.

**D. Video arrival with the switch on: no harm to detection.** Frigate-shaped detect output (`-r 5`), 3 runs per
config, about 55 s each:
- detect 5.00 fps on and off (minimum 5-s window 4.8);
- no stall over 1 s;
- no dropped or duplicated frame (each detect frame mapped to its source frame).
- What the switch changes: about 25 % of detect frames take a neighbouring source frame (±40 ms; on 73.6 % exactly
  every 5th source frame, off 100 %), because arrival jitters to a p95 of 65 ms instead of 40 ms.
- `-max_interleave_delta` 500000, 100000 and 1 change the < 5 ms clumps (37 % to 0 %) but not the jitter or the
  detect pattern. **No interleave change.**

**go2rtc 1.9.14 and the helper's stderr.** go2rtc writes an exec child's stderr to its log only at `log: exec: debug`.
The production config logs at info, so the hub's go2rtc log carries no `published audio=` line, and the ledger's
`published` record has no audio field.
- For S3(d): P0 reads the session order from those lines, so the harness runs go2rtc at exec debug. That is a test
  setting, not production's.
- For H-step evidence of `audio=on|silent|off`: either raise go2rtc's exec log to debug for the H-step, or have the
  ledger's `published` record carry the audio status (a code change). The spec should name which.

## R9. Gate S3(d) with spec revision 5 (plan Task 11, Steps 6-10)

**Setup (2026-12-10, feat/w25-camera-audio at 0ea5dfa, Task 12a's argv with K2 and `-muxdelay 0`, plus the Task 11
Steps 6-9 edits; laptop, under the suite lock).** The gate's bounds are spec D15's (`STALL_MAX_S = 10`,
`RESTART_OUTAGE_S = 8`, P2 bound 10 + 2 + 8 = 20 s); S3(b)'s timestamp count is K1's (`t.py k1`, `HANDOVER_MAX=16`).
`test_restart_gate.py`: 4 expected failures before the code, all 24 tests green after, all six bound mutants red on
the test the plan names. `restart-gate.test.sh` (synthetic source): `ok - restart-gate.test` (max segment gap 11.0 s,
P3b none).

**Whole suite, one run:** `serve-ezviz-audio.test: 52 ok, 1 FAIL in 547 s of scenarios`; `check count: all 52 checks
ran [ran=52]`. Every check is `ok` except **S2m** (below). Neither of Step 10's STOP rules fired.

**S3(b) K1 lines (the evidence line, in full):**

```
S3b: K1 lines: fresh 0+0, frigate 0, at the handover 0; previous: 1026, current: 1024;
S3b: fresh: 1950 video frames, 25.00 fps, max gap 0.040 s; Frigate-shaped: 8 complete segments judged, ffprobe-clean 8, min fps 24.88, max gap 0.547 s; timestamp warnings 0 after K1's window, 0 at the handover (2 raw); helper end: ezviz-source cam1: stop audio frames=518 silent=781 gaps=1 drops=shape:0,size:0,nometa:0,late:0,mutation:0 rebases=1 skew_ms=16 late_meta=0 errors=0
```

K1 lines at both consumers: 0 after the 2-s window, 0 at the handover; the raw count is 2. The raw count is the
number of lines in the two consumers' stderr (fresh and Frigate-shaped) that match any of `non monotonically`,
`non-monotonic`, `backward`, `timestamp` or `queue input` (the `wr` count in `serve-ezviz-audio.test.sh`). One of the
two is the `Non-monotonic DTS` line printed above (`previous: 1026, current: 1024`, 0.064 s into the audio stream at
16 kHz). The other is a second line of that same pattern set in one of the two consumers' logs; its text and its
consumer are not known, because that run's log was not kept, and a rerun of S3(b) alone logged 0 raw lines. K1
excused both in the full run. The re-check's burst at 40.3 s did not occur in this run; `HANDOVER_MAX` stays 16 for Task
13 Part C.

**The gate S3(d) on the real helper (PASS, exit 0):**

```
restart-gate: ok   P0 >= 3 restarts, on -> silent -> on (5 restarts, sessions on,silent,on,on,on,on)
restart-gate: ok   P1 no muxer error (0 lines)
restart-gate: ok   P2 a segment every <= 20 s (15 segments, max gap 13.0 s)
restart-gate: ok   P3 detect 0.9-1.5 x 5 fps between restarts (6-23 s 5.03 fps; 31-49 s 5.00 fps; 57-76 s 4.97 fps; 84-102 s 5.00 fps; 110-127 s 5.00 fps; 135-150 s 5.00 fps)
restart-gate: ok   P4 the last complete segment has audio (streams: video audio)
restart-gate: ok   P3b no detect stall over 10 s (none)
restart-gate: ok   info detect stalls > 1 s (1 s for 3.0 s, 79 s for 2.5 s, 53 s for 2.5 s, 26 s for 2.5 s)
restart-gate: ok   info restarts at (0.2, 26.9, 53.5, 80.1, 105.7, 131.4)
restart-gate: PASS source=exec sessions=- input=generic record=full continuous=0 restarts=5
published lines in go2rtc's log: on silent on on on on 
ledger: attempt login_ok published session_end attempt login_ok published session_end attempt login_ok published session_end attempt login_ok published session_end attempt login_ok published session_end attempt login_ok published stop
```

**S3dm4 (every restart 12 s slower, the first start not): FAIL on P3b, exit 1, as the plan expects:**

```
restart-gate: ok   P0 >= 3 restarts, on -> silent -> on (3 restarts, sessions on,silent,on,on)
restart-gate: ok   P1 no muxer error (0 lines)
restart-gate: FAIL P2 a segment every <= 20 s (14 segments, max gap 22.0 s)
restart-gate: FAIL P3 detect 0.9-1.5 x 5 fps between restarts (6-34 s 3.63 fps; 42-72 s 3.72 fps; 80-109 s 3.66 fps; 117-150 s 3.31 fps)
restart-gate: ok   P4 the last complete segment has audio (streams: video audio)
restart-gate: FAIL P3b no detect stall over 10 s (26 s for 13.5 s, 64 s for 13.5 s, 102 s for 13.0 s, 139 s for 10.5 s)
restart-gate: ok   info detect stalls > 1 s (26 s for 13.5 s, 64 s for 13.5 s, 102 s for 13.0 s, 139 s for 10.5 s)
restart-gate: ok   info restarts at (0.1, 37.9, 75.5, 113.2)
restart-gate: FAIL source=exec sessions=- input=generic record=full continuous=0 restarts=3
published lines in go2rtc's log: on silent on on 
ledger: attempt login_ok published session_end attempt login_ok published session_end attempt login_ok published session_end attempt login_ok published session_end
```

P2 failed here too (max gap 22.0 s); the plan treats it as information. The run was valid: first start as fast as the
real helper's, the consumer got frames, 3 restarts.

**Mutants (all in the same run):** S1m, S3bm, S3bm2 (MUXDELAY = [], 629 K1 lines after the window), S3dm1, S3dm2,
S3dm3 (INVALID, exit 2), S3dm4: verdict FAIL as wanted. **S2m with `+ 5760` passed S2's check (red); with `+ 11520` it is caught, below.**

**S2m (the audio anchor).** The first S2m was `base = ... + 5760` in `AudioClock.anchor` (64 ms nominal). It **passed
S2's check** in the full run and in a rerun alone (fresh 84 ms, Frigate-shaped 73 and 69 ms, against S2's 60 and 27-32
ms), so its check was red. A first fix round measured the helper's own output and found the shift partial; this round
found where it goes.

*Method.* A scratch `tee` shim in front of the snap's ffmpeg captured the helper's MPEG-TS (the bytes it writes to its
child's stdin); three `W25_ONLY` S2 runs per case under the lock. The helper's PTS were read with ffprobe (the TS files
were deleted afterwards; only numbers are recorded). The PTS-level offset is the first real audio frame's PTS minus the
first video PTS (the fake's audio frame 0 and clip frame 0 start together), which puts the click (4 s, audio frame 62.5)
on the white frame (video packet 100, PTS 360000) at 5760 x 62.5 + first real PTS - 360000. The decoded offsets are
the test's own (`t offset`; the TS one at 10-ms blocks).

| Anchor | Run | Helper PTS (first real audio, ticks) | Helper PTS offset (ms) | Helper TS decoded (ms) | Fresh (ms) | Frigate-shaped (ms) | `rebases` |
|---|---|---|---|---|---|---|---|
| none | 1 | 5760 | 64.0 | 0 | 60 | 24 | 1 |
| none | 2 | 5760 | 64.0 | 0 | 60 | 25 | 1 |
| none | 3 | 5760 | 64.0 | 0 | 60 | 30 | 1 |
| + 5760 | 1 | 7890 | 87.7 | 24 | 84 | 71 | 0 |
| + 5760 | 2 | 7893 | 87.7 | 24 | 84 | 65 | 0 |
| + 5760 | 3 | 7869 | 87.4 | 23 | 83 | 70 | 0 |
| + 11520 | 1 | 13652 | 151.7 | 88 | 148 | 148 | 0 |
| + 11520 | 2 | 13637 | 151.5 | 88 | 147 | 146 | 0 |
| + 11520 | 3 | 13640 | 151.6 | 88 | 148 | 149 | 0 |

*Which cause.* Not variance: the spread is 0.0-0.3 ms at the helper's PTS and at most 1 ms at the fresh consumer (the
Frigate-shaped consumer scatters 24-30 ms with no mutant). It is a **real loss in the helper**. Every run writes one
silent frame first (`silent=1`, PTS 0), so the first real frame may not sit below PTS 5760 (`on_audio`'s
never-backwards floor, `pts < last_pts + frame` -> `shift`). The arrival anchor itself comes out at about 2110-2130 ticks
(23.5-23.7 ms), under that floor, so the unmutated session is snapped up to 5760 (`rebases=1`, which counts the snap).
Adding 5760 or 11520 to the anchor moves the natural 2110-2130 to 7870-7893 or 13637-13652, above the floor (no snap, `rebases=0`),
so the mutant gained only about 2130 ticks (+ 5760: +24 ms) and 7890 ticks (+ 11520: +88 ms) over the unmutated 5760: nominal
minus the 3630 ticks (40 ms) the floor had already added. The step between the two mutants is the full 5760 ticks.
go2rtc and the consumers re-align nothing: the fresh consumer reads the helper's decoded offset plus a constant 60 ms.

*The mutant, changed.* S2m now adds 11520 ticks **after** the floor, in `on_audio`, when the clock was just anchored
(`if anchored: self._clock.shift(11520); pts += 11520`, one added line before `self._real, self._in_gap = ...`): the
whole session's audio, and every re-anchor, moves by exactly 2 frames from where the unmutated helper puts it.
`audio.py`, the bound and the S2 check are unchanged.
- `W25_ONLY='scen_S2 S2m anchor'`: `ok - S2m: S2's own verdict is FAIL with the audio anchor + 11520 after the floor (2
  audio frames)`; fresh 188 ms (60 + 128, the full 2 frames), Frigate-shaped 228 ms (one run; its baseline scatters).
  The diff check lists the one added line; the `unequal diff` info line is expected for an added line.
- `W25_ONLY='scen_S2 S2 none'`: `ok` (fresh 60 ms, Frigate-shaped 24 ms).
- Consequence for S2: it measures the helper's offset at the consumers with a constant 60 ms (fresh) added, so the
  100-ms bound leaves 40 ms of helper error at the fresh consumer.

## R10. The first segment (plan Task 14 Step 0, spec D16 rev 6, review I7)

**What is measured.** The first record segment's **length**: `segs.txt` line 2 minus line 1, from one gate-shaped run of
40 s (`restart_gate.py --source exec --input generic --record full --keyint-s 2 --run-s 40`) against the fake camera
(`--real-shape --audio`, `--close-after-s 25`, `--desc43-sessions 1,0,1,1,1`), through `W25_ONLY='scen_first <id> <mut>
<switch>'`. Three sets of six, interleaved F1n, F2k, F3a for k = 1..6, one run each at a time under the suite lock, all on
2026-12-10 / 11 on the laptop, `feat/w25-camera-audio` at ed20796 plus the runner. `n` counts the runs whose first
segment is over 12.0 s. The rule (a)-(d) was written in the plan before the first run; no bound and no argv changed.
- Set 1 (`F1n`, `budget+noK2`): video only, K2 off (`ANALYZE = []` in a private copy of `output.py`).
- Set 2 (`F2k`, `budget`): video only, K2.
- Set 3 (`F3a`, `budget` with ` audio`): sound on, K2.

| Run | 1 | 2 | 3 | 4 | 5 | 6 | n (> 12.0 s) | min | median | max |
|---|---|---|---|---|---|---|---|---|---|---|
| F1n (video, no K2) | 11.0 | 11.0 | 11.0 | 11.0 | 11.0 | 10.5 | n1 = 0 | 10.5 | 11.0 | 11.0 |
| F2k (video, K2) | 10.5 | 13.0 | 10.5 | 10.5 | 11.0 | 12.5 | n2 = 2 | 10.5 | 10.75 | 13.0 |
| F3a (sound, K2) | 13.0 | 13.5 | 11.0 | 13.0 | 13.0 | 13.5 | n3 = 5 | 11.0 | 13.0 | 13.5 |

All 18 runs: both checks `ok` (two segments seen; teardown with no group left).

**Branch (b).** `n2 - n1 = 2 >= 2`: K2 makes a first segment over 12 s clearly more frequent (0/6 without K2, 2/6 with
it), so it is **K2's effect**. K2 stays inside D15's 20 s (the longest, 13.5 s, is in set 3). Branch (c) also holds
(`n3 - n1 = 5`), and the sound-on set is the worst: 5 of 6 over 12.0 s, median 13.0 s. The effect is a named risk for
the K2 check (Task 4 Step 5c's findings entry) and goes into spec Risk R8's list at the next spec revision; it is
reported to the controller before the final review.

## R11. The real-to-silence handover (plan Task 13 Part C, review I6, spec D19)

**The line.** At the Frigate-shaped consumer (`restart_gate.frigate_cmd`, input `generic`), S3(b) sometimes logs
`[aost#0:1/copy] Non-monotonic DTS` lines at about 40.3 s, where the fake's second audio gap (`--audio-gap 40:30`)
starts and the helper hands over from real audio to the silence fill: steps back of 2-5 ticks at 16 kHz, in a burst.
The fresh consumer never logs them.

**Setup (2026-12-10, feat/w25-camera-audio at 470869b plus this part's test edits; laptop, each run alone through
`W25_ONLY='scen_S3b S3b none'` under the suite lock; `audio.py`, `output.py` and the pinned argv unchanged).**

*Step 1, `AudioTrack`.* `test_fill_after_real_audio_starts_one_frame_after_the_last_real_frame` (10 real frames, then 2 s
of video without audio): the first fill frame is the last real frame + 5760, every step 5760. It passes on the real
code (the arithmetic is exact: `nxt = last_pts + frame`) and fails on a scratch copy whose fill starts 2 ticks early,
so it is kept as the pin.

*Step 2, the helper's own TS.* `W25_TAP=1` tees the helper's MPEG-TS (its ffmpeg child's stdin) into a file; three runs.
The helper's audio PTS steps that are not exactly 5760:

| Run | Steps that are not 5760 | Handover lines (Frigate-shaped) |
|---|---|---|
| 1 | 19.904 s +7905 | 0 |
| 2 | 19.904 s +7871; 69.911 s +5769 | 3 |
| 3 | 19.904 s +7869; 69.911 s +5771 | 0 |

Forward steps only: the snap at the first real frame after the 0-20 s gap and the re-anchor after the 40-70 s gap.
None near the handover, also in run 2, the run with lines. In all three runs the last real frame has PTS 39.895 s and
the next 16 audio frames (PTS 39.959-40.919 s, steps of exactly 5760) lie together in the TS, right after the video
packet of 40.920 s: the fill's first second, written at once when the gap opens (spec §5.5, `AUDIO_GAP_S` 1 s).
The TS files were deleted after reading; only numbers are recorded.

*Step 3, the push.* The fresh consumer's framecrc (stream 1, `#tb 1: 1/16000`): in 39-43 s, 62 of 62 DTS steps are
exactly 1024 in each of the 15 runs. The only steps that are not 1024 in the whole stream are forward ones at the
same two places (19.968 s +1398..1405 in every run; 69.975 s +1025..1030 in 4 runs). The pushed stream (the helper's ffmpeg with the pinned argv, then
go2rtc's relay) is clean at the handover.

*Step 3, the consumer: one option.* `W25_FCMD_NOWALL=1` gives the Frigate-shaped consumer a private
`restart_gate.py` that is the real one with only `-use_wallclock_as_timestamps 1` cut from `INPUTS["generic"]` (the
test asserts that diff, as S3dm1 does). Twelve runs, alternating:

| Run | Arm | Handover lines (K1 h) | Other K1 lines (fresh n+h, frigate n) | Raw lines | Frigate-shaped segments, max gap | Fresh 1024 steps in 39-43 s |
|---|---|---|---|---|---|---|
| 4 | cut | 0 | 0+0, 0 | 0 | 8, 0.040 s | 62/62 |
| 5 | generic | 6 | 0+0, 0 | 7 | 7, 0.505 s | 62/62 |
| 6 | cut | 0 | 0+0, 0 | 0 | 8, 0.040 s | 62/62 |
| 7 | generic | 0 | 0+0, 0 | 4 | 8, 0.546 s | 62/62 |
| 8 | cut | 0 | 0+0, 0 | 0 | 8, 0.040 s | 62/62 |
| 9 | generic | 4 | 0+0, 0 | 5 | 7, 0.505 s | 62/62 |
| 10 | cut | 0 | 0+0, 0 | 0 | 8, 0.040 s | 62/62 |
| 11 | generic | 0 | 0+0, 0 | 2 | 8, 0.504 s | 62/62 |
| 12 | cut | 0 | 0+0, 0 | 1 | 8, 0.040 s | 62/62 |
| 13 | generic | 0 | 0+0, 0 | 1 | 8, 0.545 s | 62/62 |
| 14 | cut | 0 | 0+0, 0 | 1 | 8, 0.040 s | 62/62 |
| 15 | generic | 6 | 0+0, 0 | 7 | 7, 0.546 s | 62/62 |

Every run: S3(b)'s checks `ok`, 0 FAIL. The raw lines that are not handover lines are K1's start-up window (the
segment muxer's first `Timestamps are unset` line, and `previous: 1026, current: 1024` style lines in the first
0.07 s at the generic consumer). The handover lines, in full: run 5 `644762->644760, 644763->644760, 644764->644760,
644765->644761, 644766->644763, 644767->644763`; run 9 `644754->644752, 644755->644752, 644756->644754,
644757->644754`; run 15 `644771->644769, 644772->644769, 644773->644769, 644774->644769, 644788->644786,
644789->644786`; Step 2 run 2 `644736->644734, 644737->644734, 644738->644735` (at most 5 ticks back, 0.3 ms).

**Verdict: outside our code.** The helper's TS and the pushed stream step exactly one frame here; the consumer's
wall-clock stamps (Frigate's `preset-rtsp-generic`, chosen by D14 2b) make the step back. The silence fill writes
the gap's first second at once when the gap opens (spec §5.5), so its frames arrive together, which wall-clock
stamping cannot spread. With wall-clock stamps the lines showed in 4 of 9 runs (3, 6, 4, 6 lines; the 9 are the 3 tapped runs of Step 2 plus the 6 generic runs of the table); with only that
option cut, in 0 of 6. `HANDOVER_MAX` stays 16 (the burst is 16 frames); the test's comment carries the reason.
The cut arm's Frigate-shaped video is also steadier (max segment gap 0.040 s against 0.50-0.55 s), the same
wall-clock effect on video.

## GB. Gate GB on the real cameras (plan Task 4, spec §7), 2026-12-11

On his go (W-25 Q7). The laptop's suite lock was held from 13:06:43Z. go2rtc on the hub was stopped once for both
cameras, from 13:06:52Z to 13:13:21Z (6.5 min). The probe ran from main `c21b3db` with `PROBE_AUDIO=1`, 3 minutes
per camera, cam1 then cam2. Each output line is the probe's only line. Neither holds an address, serial, login or
payload (canary grep: 0).

```
probe cam1: end=stop login_ok=1 published=1 session_s=180.205 first_irap_s=0.865 render_s=0.225 keepalive_sent=35 keepalive_failed=0 frames=4486 decode_errors=0 rtp_ts_monotonic=1.0000 rtp_ts_step_mode=3600 rtp_ts_step_p99_dev=2 pts_seen=[96, 104, 112] audio={"pkts":2805,"ext4000":0,"desc43":{"len":10,"rate":16000,"ch":1,"n":45},"bad":{"shape":0,"size":0},"au":{"min":160,"med":247,"max":401},"steps":{"1024":2804,"other":0,"jitter":729},"kbps":31.1,"first":{"desc43_s":0.549,"aac_s":0.863,"idr_s":0.551},"desc43_before_idr":1,"skew720":{"first":-180543,"last":-3056,"first_med":2903,"last_med":-5979},"decode":{"errors":0,"s":179.52,"frames":2805},"idr":{"n":44,"med_s":4.0,"max_s":4.0},"chosen":{"rate":16000,"ch":1,"clock":"shared","bitrate":32000}}
probe cam2: end=stop login_ok=1 published=1 session_s=180.140 first_irap_s=1.154 render_s=0.265 keepalive_sent=35 keepalive_failed=0 frames=4477 decode_errors=0 rtp_ts_monotonic=1.0000 rtp_ts_step_mode=3600 rtp_ts_step_p99_dev=0 pts_seen=[96, 104, 112] audio={"pkts":2799,"ext4000":0,"desc43":{"len":10,"rate":16000,"ch":1,"n":90},"bad":{"shape":0,"size":0},"au":{"min":512,"med":512,"max":512},"steps":{"1024":1,"other":2797,"jitter":0},"kbps":64.0,"first":{"desc43_s":0.928,"aac_s":0.928,"idr_s":0.929},"desc43_before_idr":1,"skew720":{"first":1049452979,"last":1049552758,"first_med":1049555318,"last_med":1049555437},"decode":{"errors":0,"s":179.072,"frames":2798},"idr":{"n":89,"med_s":2.0,"max_s":2.0},"chosen":{"rate":16000,"ch":1,"clock":"arrival","bitrate":64000}}
```

**Verdict: cam1 passes; cam2 fails the step rule, so GB fails.** The start check (§7.1) was not run.

| | cam1 | cam2 |
|---|---|---|
| PT-104 packets | 2805 | 2799 |
| bad shape / size | 0 / 0 | 0 / 0 |
| 0x43 | len 10, 16000 Hz, 1 ch | len 10, 16000 Hz, 1 ch |
| 0x43 before the first IDR | yes (0.549 s vs 0.551 s) | yes (0.928 s vs 0.929 s) |
| AU size min/med/max | 160 / 247 / 401 (VBR) | 512 / 512 / 512 (CBR) |
| bitrate | 31.1 kbps | 64.0 kbps |
| RTP step 1024 / other | 2804 / 0 | **1 / 2797**, jitter 0 |
| skew720 first / last | -180543 / -3056 | 1049452979 / 1049552758 |
| decode errors, decoded s / session s | 0, 179.52 / 180.205 | 0, 179.072 / 180.140 |
| IDR interval med / max | 4.0 s / 4.0 s | 2.0 s / 2.0 s |
| `chosen` | 16000/1, clock **shared**, 32000 | 16000/1, clock **arrival**, 64000 |

What it shows:
- The sound itself is good on both cameras: RFC 3640 shape every time, no extension, 0 decode errors, and the
  decoded time within 1 % of the session (0.4 % and 0.6 %). The 0x43 always comes before the first IDR, so
  `audio=silent` should not be expected at start on either camera.
- cam2's audio RTP timestamps do not step by 1024 samples per AU. ~~Their steps are constant (jitter 0), but they are
  not 1024,~~ *(corrected 2026-12-11, spec rev 9: `jitter` is a subset of the `1024` steps (probe.py, `AudioDiag`), so with
  2797 `other` steps it is 0 by construction and says nothing about constancy; GB2 a shows the mean step is 1024)* They are
  not 1024 each, and their base is far from the video's (skew720 about 1.05e9). The probe's histogram counts only `1024`
  or `other`, so the actual step size is not recorded. A 90 kHz audio clock (5760 per AU) would fit, but that is
  unverified. *(GB2 a rules it out.)*
- The two cameras disagree on `AUDIO_CLOCK` (shared vs arrival), `AUDIO_BITRATE` (32000 vs 64000) and the IDR
  interval (4 s vs 2 s). Task 15's `test_constants_match_findings` asserts that the two lines agree, so the build's
  single set of constants cannot hold both cameras.

Per spec §7 ("If it fails: stop. The spec comes back to review with what GB found"), the hub install waits for a spec
revision. After the start, both cameras published (13:13:29Z, 13:13:30Z) with 1 `login_ok` each, latched 0, and
`limits logins_per_hour=60 source=file`.

## GB2. What the helper does with cam2's timestamps (laptop, 2026-12-11; spec rev 8, D23-D25)

Laptop only: no hub, no camera, no secret. The code is `main` at c21b3db (the build), unchanged, except in the
scratch tree `.worktrees/w25-cam2`, which carries only the patches named below and is not committed. The scripts are
in `docs/w25-gb2/` (they name this session's scratch paths; `e2e.sh` takes `shape:clock:rule[:stall]` arguments). The
venv's Python is 3.12.3 and the snap's ffmpeg is n8.1.1 (`fixtures.real_ffmpeg()`).

### GB2 a. Which step shapes give cam2's GB line (the probe's own counters)

`replay_probe.py` feeds the probe's `AudioDiag` (tests/ezviz/probe.py, unchanged) with 2800 AUs at 64 ms (arrival
±8 ms, seeded), video every 40 ms (RTP +3600) and an IDR every 2 s. Only the audio RTP timestamps differ between the
shapes (`shapes.py`):

| shape | steps `1024` / `other` | skew720 last_med − first_med | `chosen.clock` |
|---|---|---|---|
| `1024`: +1024 per frame (cam1's shape) | 2799 / 0 | −394 | arrival (epoch not shared) |
| `tick10`: stamped by a 10-ms tick, steps 960 and 1120 | 0 / 2799 | −991 | arrival |
| `alt40`: 1024 and 1064 alternating | 0 / 2799 | −470 | arrival |
| `pair`: two frames per timestamp, steps 0 and 2048 | 0 / 2799 | −34 947 | arrival |
| `90k`: +5760 per frame (a 90-kHz audio clock) | 0 / 2799 | **+563 270 557** | arrival |
| `8k`: +512 per frame | 0 / 2799 | **−60 900 323** | arrival |
| **cam2, GB** | **1 / 2797** | **+119** | arrival |
| cam1, GB | 2804 / 0 | −8 882 | shared |

A clock other than 16 kHz moves skew720 by `45·step − 46080` per frame, so a 90-kHz or 8-kHz clock is ruled out.
cam2's mean step is 1024 per frame, and its individual steps are almost never within ±16 samples of 1024.
`tick10` is the only shape tried with 0 such steps. cam2's video steps had `p99_dev` 0 (cam1 2), which a coarse
stamping tick would also give. Both readings are UNVERIFIED: the probe does not record step values.

### GB2 b. The built `AudioTrack` on those shapes (simulation)

`sim_track.py` and `sim_stall.py` drive `ezviz_source.audio.AudioTrack` from c21b3db with an injected clock: 180 s,
video every 40 ms, audio every 64 ms with ±8 ms arrival jitter. "lip-sync" is the written PTS minus the frame's
true capture instant. The 34-ms base is the leading silent frame (the first real frame is floored one frame after
it). `sim_stall.py` also holds all media for 0.5 s every 20 s (from 10 s), after which the held media arrive together.
`proto.py` is the D23 prototype, a superset of `AudioClock.pts`.

Without holds (both modes give the same numbers on every shape):

| shape | built: real / silent / drops / rebases | PTS steps == 5760 | lip-sync |
|---|---|---|---|
| 1024 | 2812 / 1 / – / 1 | 2812 of 2812 | 34 ms throughout |
| tick10, alt40, 90k | 2812 / 1 / – / **2812** | 2812 of 2812 | 34 ms throughout |
| pair | **1406** / 1 / **late:1406** / 1 | 1 of 1406 | 34 ms |

With the holds (both modes the same again; median lip-sync at 0-5 s / 85-90 s / 170-175 s):

| shape | built rule | D23 prototype |
|---|---|---|
| 1024 | 1 rebase; 34 / 34 / 34 ms | 1 rebase; 34 / 34 / 34 ms (identical) |
| tick10 | 2809 rebases; **34 / 466 / 466 ms** | 1 rebase; 34 / 34 / 34 ms |
| alt40 | 2809 rebases; **34 / 466 / 466 ms** | 1 rebase; 34 / 34 / 34 ms |
| pair | half dropped late; 34 / 34 / 34 ms | the same (D23 does not take it) |
| 90k | 2809 rebases; 34 / 466 / 466 ms | the same (D23 does not take it) |

What it shows: on a cam2-like shape the built rule re-bases on every frame. Behind the never-backwards floor, each
frame is then stamped at the running maximum of its arrival. The sound stays continuous, but one 0.5-s hold delays it
for the rest of the session. D23 removes that and leaves cam1's shape unchanged.

### GB2 c. End to end: the built helper, go2rtc 1.9.14 and the snap's ffmpeg, with cam2's timing

`e2e.sh` runs `serve-ezviz-audio.test.sh`'s S1 and S2 scenarios (`W25_ONLY`), unchanged except as named here, in
the scratch tree `.worktrees/w25-cam2` (detached at c21b3db), one run at a time under the suite lock. Scratch
patches (`fakecam-cam2.diff`; none committed):
- `W25_CAM2_TS=tick10|90k`: the fake's audio timestamps follow that shape from an epoch that is not the video's.
  cam1's shape is the fake as built.
- `W25_CAM2_STALL=1`: the fake holds all its media from 10.045 s to 10.545 s of each 20 s, then sends the held
  media in order. The first held event is an audio frame (10.048 s), so the audio's latest picture is 0.5 s old when
  it arrives. If a picture comes first, the arrival anchor lands near the truth instead. Real holds can fall either
  way.
- `W25_S2_T=24`: S2's fresh consumer reads 24 s instead of 12, so it sees the clicks at 4, 12 and 20 s. `clicks.py`
  pairs every white frame with its nearest click in the consumers' metadata files.
- The `proto` rule: `patch_proto.py`, D23's branch in `audio.py`.
- `AUDIO_CLOCK` set by `sed` per run; the shared runs also pass `--audio-shared`, which the cam2 shapes override.

S1 passed in all 11 runs: video 250-251 frames, audio 143-156 frames in 10 s, 0 decoder errors once synced, and 1
login. S2 (audio minus video, at the fresh consumer for the clicks at 4 / 12 / 20 s, and in the Frigate-shaped
recording at 12 / 20 s):

| shape, clock, rule, hold | S2 | fresh 4 / 12 / 20 s | recording 12 / 20 s | end line: frames, rebases, skew_ms |
|---|---|---|---|---|
| tick10, arrival, built, no hold | ok | 60 / – / – (12-s run) | 28 / 28 | 347, **346**, 9 |
| tick10, shared, built, no hold | ok | 60 / 60 / 60 | 32 / 32 | 391, **390**, 24 |
| 90k, arrival, built, no hold | ok | 60 / 60 / 61 | 32 / 32 | 390, 389, 41 |
| 90k, shared, built, no hold | **FAIL** | 60 / **892 / 892** | **584** | 390, 388, 832 |
| cam1 (1024), arrival, built, hold | ok | 60 / 60 / 60 | 24 / 24 | 390, 1, 40 |
| **tick10, arrival, built, hold** | **FAIL** | 60 / **517 / 517** | **550 / 550** | 387, **386**, **465** |
| tick10, arrival, built, hold (second run) | **FAIL** | 60 / **517 / 517** | **550 / 551** | 388, **387**, **448** |
| **tick10, arrival, D23, hold** | ok | 60 / 60 / 60 | 30 / 30 | 394, **1**, 16 |
| tick10, arrival, D23, no hold | ok | 60 / 60 / 60 | 31 / 31 | 391, 1, 64 |
| cam1 (1024), arrival, D23, hold | ok | 60 / 60 / 60 | 27 / 27 | 391, 1, 64 |

What it shows:
- **Built, cam2's timing, no hold:** the sound plays, in sync, in both modes, but every frame re-bases.
- **Built, one 0.5-s hold:** the sound is 0.5 s late from the hold to the end of the session, at both consumers.
  The recording consumer stamps by wall clock and still shows it. The likely reason, not traced: the mux writes
  audio PES in PTS order between access units (spec §5.3), so a late PTS is also a late write. cam1's shape with the
  same hold stays at 60 / 24 ms.
- **D23:** cam2's timing with the hold gives the same numbers as cam1's shape: 60 / 60 / 60 and 30 / 30 ms, against
  60 / 60 / 60 and 24-27 ms. It re-bases once per session, and cam1's shape still passes.
- **90k in shared mode** fails even without a hold. Its `45·a − 8·v` sweeps through the library's ±1-s bound from
  time to time, and an anchor that lands there takes a wrong "shared" epoch. GB2 a rules this shape out for cam2,
  and D24 keeps `arrival`.


### GB2 d. The start lateness (spec rev 9, C1, D26-D27), laptop, 2026-12-11

Review A6 (`review/w25-spec8` 51e51bc) found it in GB's lines: skew720 `first − first_med` is −183446 on cam1
(−254.8 ms) and −102339 on cam2 (−142.1 ms), so each camera's first audio frame of the session arrived that much late
against the video. The built helper anchors on that frame. Prototype of the fix: `docs/w25-gb2/proto9.py` (D23 plus a
1-s start window anchored on the least-late frame against the least-late picture, and a drop instead of the snap).

**Simulation** (`sim9.py`, output `sim9.out`; system python3 3.12 `-I`, the built `ezviz_source` of this branch, the
same helper as c21b3db). Median lip-sync error over 5-50 s, written PTS minus the frame's true capture time, arrival
jitter 0-8 ms (40 ms in `jit`):

| scenario | built (and built + D23) | D26 window 1 s (both minima) | window, A6's latest-picture form |
|---|---|---|---|
| on time, `1024` and `tick10`, both modes | 34.0 ms | −0.1 ms | −4.6 ms |
| first audio 142 ms late | **111.4 ms** | −0.1 ms | −4.0 ms |
| first audio 255 ms late | **226.0 ms** | −0.1 ms | −4.0 ms |
| first picture 255 ms late | 34.0 ms | −0.1 ms | −4.0 ms |
| 40 ms arrival jitter | 34.0 ms (`tick10` built 38.9) | −0.4 ms | **−19.9 ms** |
| 0.5-s hold every 20 s | 34.0 ms | −0.1 ms | −4.6 ms |
| 2-s audio gap at 20 s | 34.0 ms | +0.1 ms (2 windows) | −6.5 ms |
| one lost frame (`tick10`: 1 re-base) | ≤ 34.0 ms | −0.0 ms (2 windows) | −5.6 ms |

The output PTS were strictly increasing in every run. The 0.5- and 2-s windows gave the same numbers as 1 s, within 0.1 ms. A6's own
model of the late first frame gives 162/290 ms for the built rule (its `rv_first.py`); the two models differ in their
arrival spread, and both show the inheritance.

**End to end** (`e2e9.sh`, output `run9.out` and `run9b.out`): `serve-ezviz-audio.test.sh` scenarios via `W25_ONLY`
in a detached throwaway tree `.worktrees/w25-rv9` at 38b10ce, with A6's `rv8-run.diff` minus its `audio.py` hunks
(the fake's cam2 shape, hold and late first audio, `W25_S2_T=24`, `AUDIO_BITRATE = 64000`) and `proto9.py` appended to
`audio.py` (`patch_proto9.py`). Under the suite lock 16:12:23-16:19:43 and 16:22:18-16:23:43 +01:00, one run at a
time. Every scenario passed:

| shape, clock, first audio late, hold | S2 fresh 4 / 12 / 20 s | S2 recording | prototype's counters |
|---|---|---|---|
| cam1, arrival, 0 | +24 / +24 / +24 | −32 | window 16, start 1, rebases 0, anchor_ms 0 |
| tick10, arrival, 0 | +24 / +24 / +24 | −33 | one 389, resid −64..64, rebases 0 |
| cam1, arrival, 255 ms | +24 / +24 / +24 | −39 (rerun −40) | window 20, anchor_ms 0 |
| cam1, shared, 255 ms | +60 / +60 / +60 | +24 | window 20 |
| tick10, arrival, 142 ms | −16 / −16 / −16 (white at 3.72 s; rerun +24) | −32 (rerun −32) | one 392-397, resid −128..0 |
| tick10, arrival, 255 ms | +24 / +24 / +24 | −40 | window 20, start 1 |
| tick10, arrival, 0, 0.5-s hold | +24 / +24 / +24 | −32 | rebases 0 |

A6's same runs with the built anchor: +320 / +349 ms (cam1, 255 ms, arrival), +320 / +351 ms (shared), +190 / +226 ms
(tick10, 142 ms), all FAIL. S1 (cam1 and tick10: 250 video / 155 and 150 audio frames in 10 s, 1 login), S3(a),
S3(c) and S3(e) passed with the prototype. The first run's counters showed `zero=1` in every session: the prototype
counted the window's first frame against itself (a step of 0 by construction). Fixed in `proto9.py` (the first
frame's position is set, not stepped); the two reruns (`run9b.out`) show `zero=0` and the same lip-sync, and
`sim9.out` is unchanged by the fix.

What it shows:
- With the window, a late first frame no longer reaches the session: lip-sync is the on-time number in both modes.
- The pipeline's own offset with the window's anchor is +24 ms fresh and −32 to −40 ms in the recording (it was +60 /
  +25-32 ms with the built anchor, which carried the floor's snap). That sets D27's 40-ms bound.
- Not shown: the S2m mutant and the other mutants against the new code path (the build's), and anything on real
  arrival beyond GB's two numbers.

## What these runs do not show

The real cameras' audio (gate GB in the spec), the hub's CPU, Frigate's own record ffmpeg as a long-lived consumer
when the audio stops or the track set changes, and Home Assistant's player.
