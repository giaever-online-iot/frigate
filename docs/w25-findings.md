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
`preset-rtsp-generic`; today's restream input, video only, fails again (now 4 of 4).**

## What these runs do not show

The real cameras' audio (gate GB in the spec), the hub's CPU, Frigate's own record ffmpeg as a long-lived consumer
when the audio stops or the track set changes, and Home Assistant's player.
