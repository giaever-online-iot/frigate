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

## What these runs do not show

The real cameras' audio (gate GB in the spec), the hub's CPU, Frigate's own record ffmpeg as a long-lived consumer
when the audio stops or the track set changes, and Home Assistant's player.
