# W-25 Spec: the hub cameras carry their sound too (live view and recordings)

**Classification: bounded.** One component changes: the W-23 helper (`spike/ezviz/ezviz_source`) gets a second
route for the audio payload, an audio clock and an audio track in the MPEG-TS it already writes, and its ffmpeg child
re-encodes that track to AAC. The go2rtc generator and the configure hook get one per-camera switch. Frigate's
per-camera recording settings decide where sound is kept. There is no new service, no new port, no change to go2rtc's
or Frigate's code, and no change to the login budget or the locks. *(rev 5)* The ledger gets no new record; its
`published` record gains one field, `audio` (D21).

**Status:** for review, 2026-12-11, **revision 9**. Revision 4 (f113a58) was approved by him on 2026-12-09; revision
7 (15df5b7) was re-approved by the reviewer slot on 2026-12-10 and built (merged to `main` as c21b3db, PR #22). Not on
the hub. Revision 8 (38b10ce) was reviewed REVISE (slot 13, `docs/superpowers/reviews/2026-12-11-w25-spec8-review.md`
on `review/w25-spec8` at 51e51bc, "A6").

*(rev 9)* **Why revision 9.** A6 found a blocker that revision 8 missed, in GB's own lines (C1): each camera's
**first** audio frame of the session arrived late against the video, by about 255 ms on cam1 and 142 ms on cam2
(skew720 `first − first_med`: −183446 and −102339 units of 1/720000 s). The built helper anchors the audio on that
frame, in either clock mode, and keeps the offset for the whole session: S2 failed end to end at 190-351 ms with a late
first frame (A6 §2). Revision 8's lip-sync claims (§5.2, D24) held only for a fake camera that never sends one.
Revision 9:
- **D26, the start window.** No anchor is taken from one frame. After every anchor point the helper watches
  `AUDIO_ANCHOR_S` (1 s) of real frames, writes silence meanwhile, and anchors on the least-late audio frame against
  the least-late picture of that second. Frames that would land behind what is already written are dropped, never
  snapped forward. Prototyped on the built `AudioTrack` (findings GB2 d): a 142- or 255-ms late first frame leaves
  lip-sync where an on-time start leaves it, in both modes, end to end as well.
- **D27, the counters.** The end line counts D23's one-frame steps, steps of 0, the residual's range, the windows
  and the anchor's lateness (`anchor_ms`), so neither D23 nor D26 can hide what they absorb (A6 I3, C1 (4)).
- **D28, the end record.** A switch-on session's end record carries those counters, so the K2 check and S10 read
  them per session; the hub's go2rtc never shows the end line (§2.4), which also left revision 8's S10 `skew_ms`
  bound with nothing to read on the hub.
- **D25 amended.** The repeat GB passes only with 0 re-bases and 0 steps of 0 (A6 I1, I2), reports the residual's
  drift and the start lateness, and keeps its window rules (s1-s3).
- S2 runs on both cameras' shapes and with both late first frames (I4); n1, n2 and the findings' "jitter 0" reading
  are corrected.
Where revision 9 differs from A6's suggestions, §17 says so and why. Every changed passage is marked *(rev 9)*.

*(rev 8)* **Why revision 8.** Gate GB ran on both real cameras on his go (2026-12-11, `docs/w25-findings.md` "GB.").
cam1 passed every rule. cam2 failed one: its audio RTP timestamps do not step by 1024 per frame (1 step of 2798 within
±1 ms of 1024). By §7 the spec comes back to review, and the hub install waits. The laptop work on cam2's shape is
`docs/w25-findings.md` "GB2.":
- **What cam2's timestamps are.** Not a 90-kHz audio clock. cam2's skew720 medians moved 119 units (0.17 ms) in 3
  minutes. Replayed through the probe's own counters, a 90-kHz clock (5760 per frame) moves them by 5.6·10⁸ and an
  8-kHz clock by 6.0·10⁷. Each of the four shapes tried whose steps average exactly 1024 moved them by under 4·10⁴. So
  cam2's steps vary, and their mean is 1024 per frame. The individual step values are not recorded: the probe only
  counts `1024` or `other`.
- **What the built helper does with that.** It re-bases on every such step and re-anchors each frame by its arrival
  time: `rebases=346` for 347 frames, end to end. On loopback the sound is still continuous and in sync. But each
  frame's timestamp is then the running maximum of its arrival, so one network hold moves the sound late for the rest
  of the session: 34 ms before a 0.5-s hold, 466 ms after it, in a simulation of the helper's own `AudioTrack`.
- **What does not need two sets of constants.** The brief read GB as "the build's single set of constants cannot
  hold both cameras". That holds only for the step rule. D4's own rule chooses `"arrival"` when the cameras disagree.
  64 kbit/s satisfies the bitrate rule for both cameras. Both cameras send 16000/1, so the one silent frame serves
  both (D24).
Revision 8 changes the step rule (D23), sets one set of constants for both cameras by the existing rules (D24), and
rewrites GB's step rule and its repeat (D25, §7). It also adds findings R10 to Risk R8 (the item's F2) and lists what
is still unverified (§13). Every changed passage is marked *(rev 8)*.

*(rev 7)* **Why revision 7.** The same reviewer re-checked revision 6 and plan revision 5 (slot 7, 2026-12-10,
`docs/superpowers/reviews/2026-12-10-w25-rev6-rereview.md` on `review/w25-rev5` at 60d7e05): spec revision 6
(b78b22a) approve_with_changes, with three wording changes. Revision 7 takes exactly those, and the controller's
ruling on N4:
- **C1, the reviewer's own correction.** Revision 6 said an outage over 10 s ends Frigate's ffmpeg. That
  over-generalised one run: the 10-s read timeout ends a consumer whose **first** open finds no producer, but mid-run
  restart outages of 13 s did not end it. D15 says so; P3b's 10 s is D15's own measured choice, not Frigate's limit.
- **N1.** The handover exception of D19 and S3(b) is bounded by its shape, not by a count of 1: a second run logged
  4 lines there, one burst.
- **N4, the controller's ruling.** A restart is classified by its end event: a `stop` end is a restart, any other end
  is budget-delayed and judged on its own. D15's "well under 10 s" holds only for go2rtc-driven restarts.
- **n5.** §13's K2 cost is now partly measured.
Every changed passage is marked *(rev 7)*.

*(rev 6)* **Why revision 6.** A fresh reviewer (slot 7, the re-review of revision 5 and plan revision 4 at ce31bb8,
2026-12-10) ran the plan's code verbatim on the laptop. Verdicts: spec revision 5 (3164ddf) approve_with_changes;
plan revision 4 (0aae29d) revise. The run also gave the first S3(d) verdict with D15's bounds: PASS, P2's largest
gap 13.0 s, no stall over 3.0 s. Revision 6 takes the review's spec items and the controller's rulings on them:
- W-33 (the login limits) is now a precondition of §7.1's K2 check, which then costs about 25 minutes of go2rtc
  outage instead of about 3 h 15 min (I1, §7.1, D16).
- D19's "K1 brings the check to 0 in every run" did not hold in the review's run: 1 line at 40.3 s, where real
  audio hands over to the silence fill. D19 says so and names how the plan finds the cause (I6).
- No hub step before the K2 verdict is in (I8, D16).
- D15 gains two facts: the 8 s are the fake camera's laptop outage, not the hub's; and P3b's 10 s equal Frigate's
  10-s RTSP read timeout (m1, I3).
- D18 is accepted as written; §15 step 1 says the switch-off argv keeps K2 (m2).
- S3(d)'s pass also needs P0's `on -> silent -> on` and a P4 line, so D22 cannot let a lost ` audio` through (m3).
- D16's first-segment comparison measures the first segment's length, and its rule covers every outcome (I7).
Every changed passage is marked *(rev 6)*.

*(rev 5)* **Why revision 5.** The build ran gate S3(d) on the built helper against the fake camera, and it failed on
P2 and P3b in 2 of 2 runs (`docs/w25-findings.md` R7). The record output survived every restart, so R7's failure did
not show. What failed was the restart outage: each helper restart left 5.6-7.6 s with no stream, mostly the helper
ffmpeg's 5-s input probe, and today's video-only helper has the same outage. The build then measured four changes,
A-D, on the laptop (findings R8), and the wish's controller ruled on them. Revision 5 writes those rulings down:
S3(d)'s bounds come from the video-only baseline (D15); a 0.5-s input probe, K2, ships behind a real-camera check
(D16); the push packs one AAC frame per RTP packet (D17), with the switch-off argv settled in D18; the timestamp check
ignores a 2-s start-up window (D19); the interleave cap stays (D20); the ledger's `published` record carries the
audio status (D21); and the gate's harness expects no audio when the switch is off (D22). Every changed or new passage
is marked *(rev 5)*. A fresh reviewer re-approves this revision.

Revision 4 took the scoped re-review of `f53a8ee` (the
item's A2: `docs/superpowers/reviews/2026-12-09-w25-spec-rereview.md`, branch `review/w25-spec`, d731008,
approve_with_changes): n1-n5 exactly as A2 words them, each marked *(rev 4)*, and nothing else.

Revision 3 folded in the independent spec review of
`faaa26d` (the item's A1: `docs/superpowers/reviews/2026-12-09-w25-spec-review.md`, branch `review/w25-spec`, 1d95961): I1-I5 and
m1-m8, each marked "(rev 3, In/mn)". **A correction of mine (I1):** revision 2 wrote the interleave cap as
`-max_interleave_delta 0.5s`, a spelling ffmpeg refuses (the helper would have had no video). My own run R4 used
`500000` (microseconds); the spec now says that everywhere.

Revision 2 (01b941f, then c921b08 and faaa26d for the Q5 lines) folded in three things:
- his answer to Q3 (Q3.a1): «Live and recorded sound on both cameras, but only when there are movement/detection?»;
- the builder check, marked "(rev 2, Bn)";
- four laptop runs, `docs/w25-findings.md` R1-R4.

Two of the runs overturn revision-1 assumptions:
- ffmpeg cannot stream-copy the camera's AAC into the RTSP push (R1). This gives the new D13.
- A dead audio track holds the video back for 10 s (R4). D7 now rests on a measurement.

This spec builds on:
- the W-23 design (`docs/superpowers/specs/2026-11-16-hub-real-cameras-design.md`, "W-23 spec" below);
- the W-27 stall design (`docs/superpowers/specs/2026-12-06-hub-helper-stall-design.md`, "W-27 spec").

Their decisions stay as they are, except W-23 D10 / OD4 (video only). This spec replaces that decision for the
cameras that have the switch on (D9).

**Evidence tags.**
- [VERIFIED: source read]: read in the pinned source named next to it.
- [VERIFIED: run]: seen in a run whose record is cited.
- [UNVERIFIED]: not proven; the gate or test that proves it is named.

Pinned sources:
- pyEzvizApi **2.0.0**, the wheel the helper pins (`spike/ezviz/requirements.txt`), read from the installed wheel.
- go2rtc **v1.9.14**, Frigate **v0.18.2**, Home Assistant core **2026.11.1** and the Frigate integration **v5.15.6**,
  each read at that tag.

## 1. Why

His words:
- 19 Nov, after the first real video from camera 1: «can we extend it to the audio and control packets?»
- 9 Dec, with both cameras playing in Home Assistant through the Frigate integration but without sound: he asked for
  this as its own item.
- 9 Dec, his answer to Q3: «Live and recorded sound on both cameras, but only when there are movement/detection?»

**His goal:**
- live sound in Home Assistant and Frigate on both cameras, always;
- sound in recordings on both cameras, but only around movement or a detection.

**Success:**
- Frigate's live view and Home Assistant's camera view play each camera's sound in step with the picture.
- Recordings keep sound in the way §11 Q4 settles.
- Nothing about the video gets worse: the same logins, the same frame rate, the same recovery.

**Anti-goals** (each one is a failure even if sound plays):
- Sound that breaks or delays the video, for any consumer: Frigate's detect and record ffmpeg, go2rtc's live viewers
  and HA. Video is what detection and recording depend on, so the audio path must fail toward "video only", never
  toward "no video" (rev 2, B2).
- Recordings that keep conversations outside what he chose.
- One more camera login, at any time, for the sound.
- Camera ids, codes, addresses or names in the public repository.

**Non-goals:**
- Two-way audio and the camera speaker (W-26).
- Frigate's audio detection (sound events such as speech or barking). It becomes possible once sound flows, but it is
  a separate wish, and it would change what Frigate's motion retention keeps (§2.5).
- Anything carried by payload type 112: it holds descriptors, not media (§2.2).

## 2. What exists today

### 2.1 The helper's pipeline (video only)

`ezviz-source <name> <rtsp output>` is go2rtc's `exec:` source for each camera (W-23 D2, D8). For each packet body
the library hands over (`camera.py`, `CameraSession.packets`):
1. `annexb.Reassembler.push_ts` returns HEVC NAL units, each with its RTP timestamp.
2. `annexb.AccessUnits` groups them into access units.
3. `output.Output.write_au` muxes each access unit into MPEG-TS: `mpegts.TsMuxer`, one HEVC PID `0x0100`, with the
   PTS taken from the camera's RTP clock through `RtpClock`.
4. It writes the TS into an ffmpeg child, which pushes RTSP to go2rtc with
   `-f mpegts -i pipe:0 … -c copy -an -f rtsp` (`output.py`, `child_argv`).

Writing starts at the first IDR. "Published" is first IDR + 5 s (W-23 D22). The ffmpeg child is spawned at
`login_ok`, before any media (`main.py`, `on_login_ok`). [VERIFIED: source read, `origin/main` 05323ac]

Every non-video body is dropped at the route stage (`annexb.Reassembler.push_ts`, `drop = "route"`). On the real
camera those are exactly the PT 104 and PT 112 bodies: `drop` route 2942 = 2806 + 136 (`docs/w23-findings.md`, GA run
2). [VERIFIED: run, 19 Nov, counters only]

### 2.2 What the camera sends besides video

From the real 3-minute run (19 Nov, frozen 3a54aa1, `docs/w23-findings.md` §"GA run 2"; counters and header bytes
only, no media kept):
- **PT 104:** 2806 bodies in 180.2 s, **15.57 a second**. [VERIFIED: run] The first PT-104 body is 280 bytes and
  starts `00 10` [relayed: the item's card details, 19 Nov; no repository record holds this byte or size (rev 3,
  I5a)]. D2 therefore rests on the rate and on GB, not on this byte.
- **PT 112:** 136 bodies in the run. The session's first two bodies are PT 112, before any video (diagnostic run
  f78b183). Their payload is empty, and their RTP header extensions carry the TLVs `[0x40, 0x45, 0x41]` and
  `[0x42, 0x43]`. **No PT 104 body is among the first 20** (`docs/w23-findings.md` §"A1 and the diagnostic run",
  lines 461-463). [VERIFIED: run] (rev 3, m7)
- The 0x45 TLV announced only `{15: 0x24}`, HEVC on PT 15. **No 0x45 entry names PT 104.** [VERIFIED: run]

Read against the library, this means:
- **`00 10` is the RFC 3640 AU-headers-length field: 16 bits, so one AU header.** The library's
  `_idmx_aac_access_unit` (`streaming/media/rtp.py:635-644`) accepts exactly this shape:
  - the first two bytes equal 16;
  - then one 16-bit AU header: the top 13 bits are the AU size, the low 3 bits (the index) are 0;
  - the size equals the rest of the payload, so there is one AAC access unit per RTP packet.

  A 280-byte body fits: 276 bytes of AU, AU header `0x08A0`. [VERIFIED: source read; that every PT-104 packet from the
  camera has this shape is UNVERIFIED → gate GB]
- **15.57 packets a second matches 16 000 / 1024 = 15.625**: AAC at 16 kHz, 1024 samples a frame
  (`IDMX_AAC_SAMPLES_PER_FRAME = 1024`, `rtp.py:28`). [UNVERIFIED: inference from the rate → GB]
- **TLV 0x43 is the library's AAC descriptor**: channels = (byte 4 & 1) + 1, sample rate = bytes 5-7 (22 bits). It
  must be at least 10 bytes long (`idmx_aac_descriptor`, `rtp.py:595-614`). [VERIFIED: source read]
  - The camera sends a 0x43 TLV in its second body. [VERIFIED: run]
  - Its length and values are UNVERIFIED → GB.
  - The fake camera writes a 6-byte 0x43 (`tests/ezviz/fakecam.py`, `REAL_DESC_B`), which the library would ignore.
    GB records the real length so the fake can copy it (rev 2, B5).
- With no 0x45 route for audio, the library falls back to `DEFAULT_AAC_PAYLOAD_TYPES = {104}` (`rtp.py:26`;
  `codec_payload_types(..., fallback_payload_types=...)`, `local/payloads.py:180-192`). [VERIFIED: source read]
- PT 112 is `DEFAULT_METADATA_PAYLOAD_TYPES` (`rtp.py:27`): descriptors, no media. There is nothing to carry.
  [VERIFIED: source read]
- W-15's orchestrator probe of the same cameras saw **H265 + AAC 16 kHz** (`2026-11-12-home-assistant-hookup-design.md`
  §2.7). That probe used RTSP on port 554, a different route from the same camera. It supports the inference without
  proving it for port 8000. [VERIFIED by orchestrator, relayed]

### 2.3 How the library handles that audio

- **On a clear local stream the library takes the audio as clear.** Its clear local paths pass `decrypt_audio=False`
  (`streaming/local/capture.py:461, 534, 725`). Only its encrypted path, which has a media key, decrypts
  (`capture.py:185-191, 281-288`). [VERIFIED: source read]

  Our video is clear: the helper decrypts nothing and the video decodes with 0 errors (`docs/w23-findings.md` GA run
  2). So the audio of the same session is expected to be clear too. [UNVERIFIED → GB: encrypted AAC would not
  decode]
- Clear AAC is accepted when all of these hold (`decrypt_idmx_aac_packets`, `rtp.py:680-770`, the `clear_routed_aac`
  branch). [VERIFIED: source read]
  - the packet is on an AAC route;
  - the 0x43 metadata is known;
  - the AU framing above holds;
  - the ADTS frame fits in 13 bits.
- It frames each AU as **ADTS with object type 2 (AAC-LC)**, the sample-rate index of the 0x43 rate and the 0x43
  channel count (`_aac_adts_header`, `rtp.py:658-677`; `IDMX_AAC_AUDIO_SPECIFIC_CONFIG_OBJECT_TYPE = 2`). The library
  takes LC as given; it does not read the object type from the stream. [VERIFIED: source read]
- Timestamps: the library expects steps of 1024 samples and allows **±1 ms of jitter** on local streams
  (`allow_timestamp_jitter=True` at `capture.py:462, 535`; `_aac_timestamp_delta_is_supported`, `rtp.py:773-781`).
  [VERIFIED: source read]
- **Audio and video clocks.** [VERIFIED: source read, `media/rtp_timing.py`]
  - The library's default muxers start each track at zero on its own first frame: "Track origins are independently
    zero; no absolute RTCP alignment is inferred" (`NativeRtpPsMuxer`).
  - An opt-in "shared clock" mode treats the 16 kHz audio and the 90 kHz video timestamps as one epoch when
    `45·a − 8·v` (a 720 kHz grid) is within one second (`shared_rtp_clock_offsets`, `rtp_timing.py:142-166`).
  - The source calls this "observed native/TCP 90kHz video and 16kHz AAC", but "not authentication of a shared
    epoch".

  Whether our cameras share the epoch is [UNVERIFIED → GB].
- The library's own AV paths are batch paths: they collect packet lists and spawn their own ffmpeg
  (`_copy_idmx_audio_video_to_mpegts`, `local/session.py:3663`; `local/capture.py:450-540`). They are not usable for
  a long-running stream (approach C, §4). [VERIFIED: source read]

### 2.4 ffmpeg and go2rtc (laptop runs, `docs/w25-findings.md`)

- **ffmpeg cannot stream-copy ADTS AAC from MPEG-TS into an RTSP push.** It stops with "AAC with no global headers is
  currently not supported" and exit 183. `-bsf:a aac_adtstoasc` does not help, because the SDP is written before the
  filter has produced the AudioSpecificConfig. [VERIFIED: run, R1; ffmpeg n8.1.1, the snap's own build]
- **LATM (`-rtpflags latm`) pushes, but go2rtc does not hand it on.** The producer lists
  `audio, recvonly, MP4A-LATM/16000`, and a consumer through go2rtc gets the video only. [VERIFIED: run, R2]
- **Re-encoding the audio in the push works.** With `-c:v copy -c:a aac`, go2rtc lists
  `audio, recvonly, MPEG4-GENERIC/16000` (`pkg/core/codec.go:266` maps it to `CodecAAC`). A consumer through go2rtc
  sees `aac 16000 Hz 1 ch` and decodes it. The encode cost about 0.9 % of one laptop core in real time. The hub's
  arm64 cores are slower; the hub figure is UNVERIFIED → S10. [VERIFIED: run, R3]
- **A dead audio track holds the video back by ffmpeg's interleave limit.** The audio stopped 4 s into a 30 s push:
  - With the default limit (10 s), a consumer through go2rtc got **no video for about 10 s**, then 25 fps with that
    lag.
  - With `-max_interleave_delta 500000` (microseconds: 0.5 s), the video flowed at **25 fps throughout**. The
    option is an integer in microseconds: the spelling `0.5s` makes ffmpeg refuse to write the header, so the push
    never starts (the spec reviewer's run, rev 3, I1).

  [VERIFIED: run, R4] Every downstream ffmpeg that reads both tracks has the same default, so a pause in the audio
  could also stall it. That includes Frigate's record ffmpeg when it keeps sound. *(rev 4, n5)* For Frigate's ffmpeg this
  is now partly measured (the reviewer's runs below); what is still open is R7, decided by gate S3(d).
- **A long-lived consumer outlives helper sessions.** go2rtc's `Producer.reconnect`
  (`internal/streams/producer.go:176-235`) keeps the existing consumers when the exec source restarts, and rebinds each
  receiver to a track of the new session **by codec match**. A receiver with no matching media in the new session stays
  on its old, dead track. [VERIFIED: source read by the spec reviewer, rev 3, I2] On the hub that consumer is Frigate's
  **one ffmpeg per camera that writes both the record segments and the detect pipe** (`_get_ffmpeg_cmd`,
  `frigate/config/camera/camera.py:268-296`; make-config ezviz mode gives each camera one input with roles
  `detect, record`, `tests/hub/make-config.sh:133-138`).
- **Measured by the spec reviewer** (rev 3, I2; their harness: an `exec:` script playing three 25-second sessions in a
  row, and one Frigate-shaped ffmpeg with `preset-rtsp-restream` input, a `preset-record-generic-audio-copy` segment
  output and a `-r 5 … -f rawvideo` pipe, connected across all three). [VERIFIED: run, by the reviewer; scripts in the
  reviewer's scratchpad, not in the repository]
  - video, video, video (today): a segment about every 2 s throughout, no muxer error.
  - A/V, **video only**, A/V: no segment landed during the video-only session; after the 2→3 restart,
    `pts/dts pair unsupported`, `Error muxing a packet`, and the record output ended.
  - A/V, **silence-only audio**, A/V: segments kept landing during session 2; after the 2→3 restart, the same muxer
    error, and the record output ended.
  - The detect pipe kept counting in all three runs.

  So a constant track set removes the hold, **but with audio the record output died at a helper restart in 2 of 2
  runs, and without audio in 0 of 1.** The harness restarts its timestamps at the same value each session; the real
  helper's clocks may behave differently. The cause is not isolated. This is R7, and gate S3(d) decides it (D14).
- *(rev 5)* **Gate S3(d) in the build** (`docs/w25-findings.md` R6-R8; laptop, loopback, the snap's ffmpeg n8.1.1 and
  go2rtc 1.9.14, the fake camera). [VERIFIED: run]
  - On a synthetic source, today's `preset-rtsp-restream` input fails the gate **with or without audio** (0 of 3 runs
    video only); `preset-rtsp-generic` (`-use_wallclock_as_timestamps 1`, D14 mitigation 2) passes it 7 of 7 with
    audio (R6). The plan uses that preset for switch-on cameras.
  - On the built helper with that preset, the record output survived all 5 restarts in 2 of 2 runs, `on` → `silent`
    → `on` among them, with no muxer error. The gate failed on its outage bounds instead: each restart is 5.6-7.6 s
    with no stream, so detect stalls 6.0-7.5 s and the segment holding the restart runs 15.0-16.5 s. **Today's
    video-only helper shows the same numbers** (findings R8 A: 2 runs, 10 restarts, outage 5.77-7.59 s). Most of the
    outage is the helper ffmpeg's input probe: it publishes about 6 s after its start (`launch` 5.8-6.3 s), and with
    `-analyzeduration 500000` (K2) 1.2-1.9 s.
  - ffmpeg's RTP muxer packs AAC into one packet for up to its default mux delay, 0.7 s. A consumer that stamps by
    arrival (`preset-rtsp-generic`) then gets the audio in bursts of up to 11 frames: the click in a recording came
    632 ms after its picture, and the record ffmpeg logged 649 `Non-monotonic DTS` lines in 80 s. `-muxdelay 0` packs
    one frame per packet: 28-32 ms, and 22 lines, all at the session start (findings R8 B).
  - The start-up lines come from the probe's backlog: after the probe, ffmpeg sends 35-55 video and 17-64 audio packets
    within 0.3 s. A consumer that starts after the publish sees none (findings R8 C).
  - With the switch on, detection is unharmed: 5.00 fps, no stall over 1 s, no frame dropped or duplicated, either
    switch state; about 25 % of detect frames sample a neighbouring source frame (±40 ms) because arrival jitters to
    a p95 of 65 ms. The interleave cap does not change that (findings R8 D).
  - go2rtc 1.9.14 writes an exec child's stderr to its log only at `log: exec: debug`. The hub logs at info, so the
    helper's `published audio=…` line never reaches the hub's log (findings R8). [VERIFIED: run]
- **MSE (go2rtc's mp4 consumer) carries AAC** (`pkg/mp4/consumer.go:44, 134`). **WebRTC does not**: its MIME map
  has H264, H265, VP8, VP9, AV1, PCMU, PCMA, Opus and G722, and no AAC (`pkg/webrtc/helpers.go:255-275`) (rev 3, m7).
  [VERIFIED: source read]
- The preload consumer asks for video only (`preload: {<name>: "video"}`, re-arm `PUT …&video`, W-23 D2, D19). It
  only keeps the producer alive; other consumers still get every track. Nothing changes there. [VERIFIED: source read,
  W-23 spec D2/D19 citations]

### 2.5 Frigate 0.18.2

**Recording keeps sound by default.** [VERIFIED: source read]
- The default record arguments are `RECORD_FFMPEG_OUTPUT_ARGS_DEFAULT = "preset-record-generic-audio-aac"`
  (`frigate/config/camera/ffmpeg.py:23`), which is `-c:v copy -c:a aac` (`frigate/ffmpeg_presets.py:456-471`).
- `preset-record-generic` has `-an` (`:441-455`). `preset-record-generic-audio-copy` copies the audio (`:472-485`).
- The hub's `config.yml` was written by `tests/hub/make-config.sh` (ezviz mode), then hand-edited for W-15 PD1. It
  sets no record `output_args`. [VERIFIED: source read of make-config.sh; the live hub file is UNVERIFIED]
- **So the moment the helper sends sound, both cameras' recordings would get it**, unless the config says otherwise.
  That is why D10 orders the config change before the switch.

**How Frigate keeps recordings, and why sound cannot follow motion inside one recording stream.**
[VERIFIED: source read, `frigate/record/maintainer.py`, `frigate/record/cleanup.py`,
`frigate/config/camera/ffmpeg.py`]
- One ffmpeg record output per camera writes 10-second segments into the cache, every track included.
- For each segment the maintainer **keeps the whole file or drops it**:
  - If `record.continuous.days > 0`, the mode is "all" and every segment is kept. Otherwise, if
    `record.motion.days > 0`, the mode is "motion" and a segment is kept when its `motion_count > 0` or its
    `average_dBFS != 0` (`should_discard_segment`, `maintainer.py:63-82`; the mode choice at `:411-434`).
  - A segment that overlaps an alert or detection, with its pre/post capture, is kept by that review item's retain
    mode (`:437-472`).
  - Everything else is dropped (`:474-497`).
- A kept segment is copied to storage with `ffmpeg -i <cache> -c copy -movflags +faststart` (`move_segment`,
  `:611-660`): **every track, as recorded**. There is no per-segment audio option.
- Cleanup removes a segment past `continuous.days` when it has no motion, and every segment past `motion.days`
  (`cleanup.py:128-139`).
- A camera has **exactly one record input and must have a detect input**: "Each input role may only be used once." and
  "The detect role is required." (`config/camera/ffmpeg.py:139-146`).
- **So, within Frigate, the sound is in all of a camera's recordings or in none.** Getting sound "only around
  movement" means either keeping only the segments around movement (§11 Q4 option 1), or a second path outside one
  recording stream (Q4 option 4).
- `average_dBFS` is fed only by Frigate's audio detector (`maintainer.py:583-599`), which is off on the hub. If audio
  detection is ever turned on, "motion" mode also keeps any segment with sound in it. That is a non-goal here, but it
  matters for privacy later.

**Other Frigate facts.**
- The restream input (`preset-rtsp-restream`) has no `-an` (`ffmpeg_presets.py:374-380`). [VERIFIED: source read]
- The detect output is `-f rawvideo -pix_fmt yuv420p` to a pipe (`config/camera/ffmpeg.py:24-30`,
  `camera.py:271-280`). [VERIFIED: source read] The rawvideo muxer has no audio codec, so ffmpeg maps no audio to it.
  [UNVERIFIED → S6]
- **Live view.** [VERIFIED: source read; playing it is UNVERIFIED → S8]
  - A camera is "restreamed" when its live stream name is a key of Frigate's `go2rtc.streams`
    (`web/src/hooks/use-camera-live-mode.ts:76-80`). The hub's config has an empty placeholder per camera for that
    (W-15 plan PD1).
  - Frigate offers the speaker button when go2rtc's producer lists a media containing `"audio, recvonly"`
    (`web/src/utils/cameraUtil.ts:163-193`, `detectCameraAudioFeatures`).
  - The UI prefers MSE, and the MSE player asks for `mp4a.40.2`, AAC-LC (`MsePlayer.tsx:55`).
  - A LAN browser reaches the hub's go2rtc through nginx with MSE, because WebRTC listens on loopback
    (make-config.sh header).
  - So **Frigate's live view needs no transcode for AAC**.

### 2.6 Home Assistant

- The Frigate integration hands HA `rtsp://<frigate host>:8554/<stream>`
  (`custom_components/frigate/camera.py:251-257, 259-291`). [VERIFIED: source read]
- **HA's player takes one of three paths** (rev 3, I3). [VERIFIED: source read, HA core 2026.11.1 and the
  integration v5.15.6]
  - **(a) No HA go2rtc, so HLS. This is the HA snap's default.** HA's go2rtc integration starts its own go2rtc only in
    a container (`is_docker_env()`), or uses one named by `go2rtc: url:` in HA's configuration. Otherwise it removes
    its entries and returns (`homeassistant/components/go2rtc/__init__.py:128-156`). HA then plays HLS through
    `stream`, which passes AAC as is (`homeassistant/components/stream/const.py:19`, `AUDIO_CODECS = {"aac",
    "mp3"}`). Sound needs nothing from us.
  - **(b) HA's go2rtc configured by `go2rtc: url:`.** For every camera HA registers the RTSP source plus
    `ffmpeg:<camera>#audio=opus` in **that** go2rtc (`__init__.py:446-462`). If the URL points at a go2rtc of HA's
    own, the Opus transcode runs there. **If it points at the hub's go2rtc (ours), HA writes those streams into our
    go2rtc**, and the transcode runs in our go2rtc on the hub while HA views.
  - **(c) The Frigate integration's WebRTC option** (`CONF_ENABLE_WEBRTC`, `custom_components/frigate/camera.py:86-88,
    592-607`) proxies HA's offer to Frigate's `/api/go2rtc/webrtc`, which is our go2rtc. Our go2rtc cannot send AAC
    over WebRTC (§2.4), so **HA plays without sound** on that path.

  Which path the hub's HA takes is UNVERIFIED: our HA snap's build files name no go2rtc, which points to (a). S9's
  agent part records HA's `go2rtc:` configuration (present or absent, and its target) and the integration's WebRTC
  option before his check.
- **So there is no `#audio=opus` and no second stream written by the snap into our go2rtc** (D8). On path (a) no
  transcode is needed; on path (b) HA pays it where its go2rtc runs. Path (c) needs the option off, or an operator
  `#audio=opus` stream (R5).

### 2.7 Cost on the hub

| Part | Extra work | Figure |
|---|---|---|
| Helper (Python) | about 15.6 audio packets a second per camera, beside about 60 video packets; a few header checks and one TS packet each | well under 1 % of a core [UNVERIFIED → S10] |
| Helper's ffmpeg: AAC decode + encode (D13) | 16 kHz mono, about 32-48 kbit/s | 0.9 % of one laptop core [VERIFIED: run, R3]; hub estimate 2-5 % of one core per camera [UNVERIFIED → S10] |
| go2rtc | forwards about 40 kbit/s | negligible |
| Frigate recording with sound, `audio-copy` (D10) | copy; no second encode | negligible CPU; about 0.4 GB a day per camera if every segment were kept |
| HA's Opus transcode, §2.6 path (b) only | AAC decode + Opus encode, only while someone watches in HA; on our hub only if HA's `go2rtc: url:` points at our go2rtc (rev 3, I3) | about 1-2 % of a core per viewed camera [UNVERIFIED → S10] |

## 3. Goals, constraints

- **G1.** Live sound in Frigate (MSE) and HA (HLS by default, or WebRTC through HA's own go2rtc and its Opus; §2.6,
  rev 3) on both cameras.
- **G2.** Recorded sound per §11 Q4, on both cameras.
- **G3.** Video unchanged: no extra login, the frame rate as before, the W-27 watchdogs and every T-END end as
  before.
- **C1.** The hub and the cameras stay untouched until his go. A 24-hour stability run is on until 10 Dec 03:37 CET,
  and every camera login counts toward the helper's latch and the camera's lockout.
- **C2.** Public repository: test data only (synthetic tones, `cam1`/`cam2`), never real audio, ids or addresses.
- **C3.** Stdlib only in the helper, as today.

## 4. Approaches considered

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| **A** | **The helper adds an AAC track to the MPEG-TS it already writes** (a second PID); its ffmpeg re-encodes that track (D13); one RTSP push with two tracks | a small change on top of reviewed code; one session, one login. Audio and video share the ffmpeg child, so the audio must never stall it (D5′, D7) | **recommended** |
| A' | As A, but keep the camera's own AAC by feeding ffmpeg a container that carries the AudioSpecificConfig (Matroska, or FLV on a second pipe) instead of ADTS in TS | saves the encode (§2.7); but it rewrites the reviewed TS muxer, or adds a second pipe with its own stall handling | held back: only if S10 shows the encode costs too much |
| B | A second output for the sound (a second ffmpeg, or a second go2rtc stream merged with the first) | go2rtc's `exec` gives one `{output}`. A second producer means a second helper and **a second login**, or a second pipe plus custom plumbing. go2rtc would then have to align two producers, which it cannot do | rejected: costs logins, no sync |
| C | Use the library's own AV remux (`_copy_idmx_audio_video_to_mpegts`, `NativeRtpPsMuxer`) | built for capture lists and its own ffmpeg; it would replace the reviewed W-23 reassembler and muxer | rejected |
| D | Stamp the sound by arrival (wall clock) in ffmpeg | the TS input carries the camera's PTS (TIMESTAMP_MODE "rtp", gate GA); one input cannot mix the two | rejected |

## 5. Design (approach A)

```
camera ──IDMX/RTP──▶ library ──bodies──▶ Reassembler (video, PT 96) ─▶ AccessUnits ─┐
                                    └──▶ AacRoute (PT 104 + TLV 0x43) ─▶ AudioClock ──┤ (+ silence in gaps)
                                                                                     ▼
                                    TsMuxer: PAT/PMT [HEVC 0x0100 (+ ADTS 0x0101 in every switch-on session)]
                                                                                     ▼
  ffmpeg -analyzeduration 500000 -f mpegts -i pipe:0 -map 0:v -map 0:a? -c:v copy -c:a aac -b:a <R> -ar 16000 -ac 1
         -max_interleave_delta 500000 -muxdelay 0 -f rtsp ─▶ go2rtc          (rev 3, I1, I2; rev 5, D16, D17)
```

### 5.1 The audio route

A new stdlib module, `aac.py`, reads the same bodies as `annexb`. It reuses `annexb`'s frame and RTP parsing rather
than copying it.

It accepts a body as audio only when all of these hold. The rules follow the library's clear-AAC path (§2.3):
- the RTP payload type is 104, or the payload type a 0x45 TLV names as AAC;
- a 0x43 TLV of at least 10 bytes has given exactly the pinned `AUDIO_RATE` and `AUDIO_CHANNELS` (§5.5, rev 3);
- the payload has the RFC 3640 shape: AU-headers-length 16, one AU, index 0, the size equal to the rest;
- the ADTS frame fits in 13 bits.

It frames the AU as ADTS (object type 2, the 0x43 rate and channels), exactly as `_aac_adts_header` does. Anything
else is counted by reason (`shape`, `nometa`, `size`) and dropped.

A 0x43 that changes after the first audio frame stops the real audio for the rest of the session, counted as
`mutation`. The library raises "RTP audio profile mutation after media began" in that case. The track stays fed with
silence (§5.5), and the video goes on.

The library also checks a header extension with profile `0x4000` on audio packets (`_idmx_audio_extension_is_aac`,
`rtp.py:617-626`). Its clear path still accepts packets without that extension once the 0x43 metadata is known, and
the helper does the same. GB records whether the camera sends the extension, and the fake camera copies what GB finds.

### 5.2 The audio clock

Each audio frame gets a 90 kHz PTS. Between anchors, the audio PTS advances by its own RTP steps × 90000 / rate: 1024
samples at 16 kHz are 5760 ticks.
- A step is accepted when it is a whole number of frames within ±1 ms (the library's local jitter rule) and at most
  `SOCKET_TIMEOUT_S` long.
- *(rev 8, D23)* A step that is **not** a whole number of frames within ±1 ms is accepted as **exactly one frame**
  (5760 ticks) while the **residual** stays within half a frame (512 samples at 16 kHz, 32 ms). The residual is the
  camera's timestamp minus ~~the frames counted since the anchor~~ *(rev 9, A6 n1: the written position since the
  anchor)*, both in samples: each such step adds `step − 1024` to it. An anchor sets it to 0. A whole-frame step
  leaves it as it is (it advances the position by the step itself).
- *(rev 9, D27)* A step of 0 (two frames on one timestamp) returns the same position, so `AudioTrack` drops the second
  frame as `late`, as before; it is now also counted as `zero`, and the repeat GB fails on any (D25).
- Anything else re-bases with continuity, as `RtpClock` does for video. Each re-base is counted as `audio_rebases`.

The **anchor** is where the audio track starts relative to the video. The constant `AUDIO_CLOCK` chooses it; gate GB
sets that constant, the way gate GA set `TIMESTAMP_MODE`:
- **`"shared"`**: the camera's audio and video RTP timestamps share an epoch. The first audio frame's PTS is the video
  clock's value at that epoch, computed from `45·a − 8·v` against the most recent video picture (the library's
  `shared_rtp_clock_offsets` arithmetic). Lip-sync is then whatever the camera itself stamped.
- **`"arrival"`**: no shared epoch. The first audio frame's PTS is the PTS of the last access unit written plus the
  monotonic time since it was written. ~~Lip-sync is then right to within the camera's send skew, a few tens of ms.~~
  *(rev 9, C1)* That holds only when the frame it anchors on arrived on time. GB's first frames did not (255 ms on
  cam1, 142 ms on cam2), and the built helper keeps that lateness for the session, in this mode and in `"shared"` (an
  earlier, correct shared anchor is snapped forward to the silence already written). D26 replaces the one-frame
  anchor:
- *(rev 9, D26)* **The start window.** At every anchor point (the session's first real frame, and after a gap, a
  video re-base or an audio re-base), the helper does not anchor at once. For `AUDIO_ANCHOR_S` (1 s) of real frames it
  counts each frame's position since the window's first frame by the step rules above, drops the frame (counted
  `window`) and keeps writing silence up to the latest video PTS, as before the first real frame. When the window
  closes, the anchor is:
  - `"arrival"`: `base = 90000 × (min over the window's frames of (t_a − pos/90000) − min over its pictures of
    (t_v − vpts/90000))`, where `t_a`, `t_v` are monotonic arrival times, `pos` the frame's position in ticks and
    `vpts` the picture's PTS: the least-late audio frame against the least-late picture of the same second;
  - `"shared"`: the shared formula above on the frame that closes the window, minus its position (its fallback is the
    arrival base).
  The frame's PTS is then `base + pos`. The silence fill stops at the close. A real frame whose PTS would be ~~at or
  before the last PTS written~~ less than one frame after the last PTS written, real or silent *(plan review M4,
  recorded: the floor is the last PTS + one frame, as the code has it)*, is **dropped** (`start` before the first
  real frame after the close, `late` after), never snapped forward. Silence written ahead of the real audio is at most the video-audio arrival difference, so a
  frame or two are dropped at a close (findings GB2 d).
- *(rev 8, D24)* One mode for both cameras, by D4's rule: cam1's epoch is shared and cam2's is not (skew720 about
  1.05·10⁹, about 1458 s), so `AUDIO_CLOCK` is `"arrival"`. That is the constant the build already has.

The audio re-anchors by the same rule after any video or audio re-base, and after a silence fill (§5.5). The audio
never gets a PTS less than one frame after the last PTS written *(plan review M4)*: a frame that would is dropped
and counted as `late`.
*(rev 9, D26)* Re-anchoring opens a start window as above; the built shift of a freshly anchored frame onto the
written floor (a "snap", counted in `rebases`) is gone.

### 5.3 The mux

`TsMuxer` gets a second elementary stream:
- PID `0x0101`, stream type `0x0F` (ADTS AAC), PES stream id `0xC0`;
- PTS only, one ADTS frame per PES;
- the PCR stays on the video PID.

The PMT lists the audio stream **in every session of a camera whose switch is on, and in none of a camera whose
switch is off** (D5′, rev 3, I2). Audio PES are written in PTS order
between access units, through the same non-blocking write and the same `OUTPUT_STALL_S` deadline (W-27 D2). Audio
frames before the first IDR are dropped, as video is.

### 5.4 The ffmpeg child

- **Switch on:** `-map 0:v -map 0:a? -c:v copy -c:a aac -b:a <AUDIO_BITRATE> -ar <AUDIO_RATE> -ac <AUDIO_CHANNELS>
  -max_interleave_delta 500000` replaces `-c copy -an` (D13′, D7).
  - `-max_interleave_delta` is an integer in **microseconds**; 500000 is 0.5 s. Revision 2 wrote `0.5s`, which
    ffmpeg refuses: no header, no push, no video (`docs/w25-findings.md` R5, rev 3, I1).
  - `-ar`/`-ac` pin the output to the pair GB finds (expected 16000 and 1), so the codec go2rtc sees is the same in
    every session (D13′).
  - The `?` is kept so that a TS that somehow lacks the audio PID still gives video (the first anti-goal). With D5′
    every switch-on session announces audio, so the `?` should never fire.

  This argv is used for **every** session of a camera whose switch is on, because the child is spawned at
  `login_ok`, before any media (rev 2, B4). The plan picks `AUDIO_BITRATE` from GB's measured camera bitrate, at
  least that and at most 64 kbit/s. *(rev 8, D24)* One value for both cameras: the larger of the two `chosen`
  bitrates, **64000** (cam1 32000, cam2 64000). It satisfies the rule for both.
- **Switch off:** ~~the argv is byte for byte today's~~ *(rev 5, D18)* the argv is today's, `-c copy -an`, plus the
  two options below and nothing else. The exec line and the PMT stay byte for byte today's (rev 2, B4).
- *(rev 5)* **Both switch states** get two more options:
  - **`-analyzeduration 500000`** on the input, before `-f mpegts` (K2, D16): ffmpeg probes 0.5 s of the TS instead
    of 5 s before it publishes. It is one line in `output.py` (`ANALYZE`), so dropping K2 is a one-line revert.
  - **`-muxdelay 0`** on the output, right before `-f rtsp` (D17): one AAC frame per RTP packet.

  The full switch-on argv is then `-hide_banner -loglevel error -analyzeduration 500000 -f mpegts -i pipe:0 -map 0:v
  -map 0:a? -c:v copy -c:a aac -b:a <AUDIO_BITRATE> -ar <AUDIO_RATE> -ac <AUDIO_CHANNELS> -max_interleave_delta 500000
  -muxdelay 0 -f rtsp -rtsp_transport tcp <url>`, and the switch-off argv `-hide_banner -loglevel error
  -analyzeduration 500000 -f mpegts -i pipe:0 -c copy -an -muxdelay 0 -f rtsp -rtsp_transport tcp <url>`. The
  `"wallclock"` timestamp mode, which gate GA did not choose and no camera uses, keeps its argv unchanged.

### 5.5 When a session has sound, and keeping the track fed

**Every session of a camera whose switch is on announces the audio PID** in the PMT written in front of the first
IDR, always in the one format `AUDIO_RATE`/`AUDIO_CHANNELS` (constants that GB sets, expected 16000 and 1). The track
set of a switch-on camera therefore never changes between sessions (D5′, rev 3, I2). What a session puts on that
track depends on 0x43:
- **`audio=on`**: 0x43 is known by the first IDR and names exactly `AUDIO_RATE`/`AUDIO_CHANNELS`. The camera sends
  0x43 in its first two bodies, before any video (§2.2), so this is the expected case (rev 2, B1). Real frames, with
  silence until the first one and in every gap.
- **`audio=silent`**: 0x43 is not known by the first IDR, or names another rate or channel count. The session
  carries only the pinned silent frames. *(My call, rev 3:)* if a matching 0x43 arrives later in the same session,
  real audio starts then: the format is the same, so the track set and the codec do not change. The end line counts
  it.
- A 0x43 that changes after real audio began gives silence for the rest of the session (§5.1, `mutation`).

So the format of the track a consumer sees is fixed by the switch and GB, never by the camera's packets of the day;
a camera whose 0x43 changes after a firmware update gives silence and a counted reason, not wrong audio and not a
new track set.

**Silence.** From the first IDR until the first real audio frame, and whenever no valid audio frame has arrived for
`AUDIO_GAP_S` (1 s) while video flows:
- the helper writes a **pinned silent AAC frame** every 1024 samples, up to the latest video PTS;
- the frames are stamped on the audio clock;
- when real audio returns, it re-anchors (§5.2); *(rev 9, D26)* through a start window, so the silence runs about
  1 s past the return.

So the audio track never stops while a switch-on session runs, for any consumer downstream (rev 2, B2;
§2.4 R4). The silent frame is generated once with ffmpeg (`anullsrc` encoded AAC-LC) for the pinned
`AUDIO_RATE`/`AUDIO_CHANNELS` and kept as bytes; a test decodes it as silence. Only that one pair is needed now
(rev 3).

**What a constant track set does not settle.** go2rtc keeps a long-lived consumer across helper sessions (§2.4), and
the spec reviewer measured Frigate's record output dying at a helper restart with audio on (2 of 2 runs), but not
without audio (0 of 1). That is R7. Gate S3(d) decides it before any hub step (D14). *(rev 5)* With
`preset-rtsp-generic` as the camera's Frigate input, the built helper's restarts left the record output alive in
2 of 2 runs (5 restarts each, `on` → `silent` → `on` among them); the outage each restart costs is D15's and D16's
subject (§2.4).

The W-27 watchdogs look at video only. `NO_VIDEO_S` counts access units, never audio frames or silence, so sound
cannot hide a video stall.

### 5.6 What the helper says

- The `published` line names the session's sound:
  - `published audio=on aac/16000/1`;
  - `audio=silent aac/16000/1` when the switch is on but 0x43 is late or names another pair (§5.5);
  - `audio=off` when the switch is off, and only then (rev 3, I2: `audio=absent` is gone).
- The end line adds counters when audio was on: `frames`, `silent`, `gaps`, `drops` by reason, `rebases`, and
  `skew_ms` (the last audio PTS minus the last video PTS). *(rev 9, D27)* Also: `one` (D23's one-frame steps),
  `zero` (steps of 0), `resid=<min>..<max>` (the residual's range, samples), `windows` (start windows closed) and
  `anchor_ms` (§6 D27); `drops` gains the reasons `window` and `start`, and `rebases` counts the audio clock's
  re-bases only (no snaps are left to count).
- *(rev 9, D28)* The **end record** of a switch-on session in the ledger carries the same numbers in one field,
  `aud`: `{"skew_ms":…,"anchor_ms":…,"rebases":…,"one":…,"zero":…,"windows":…}`, integers only.
- No audio bytes, ever.
- ~~The ledger's records do not change: the ledger is the login budget's record (W-23 D3).~~ *(rev 5, D21)* The
  ledger gets no new record, and the records the login budget counts keep their fields. The `published` record gains
  one field, **`audio`**, with the same value as the `published` line: `"on"`, `"silent"` or `"off"`, the status at
  the first IDR as §5.5 defines it. Example: `{"t":1765370000.1,"ev":"published","dur":null,"audio":"on"}`. Its other
  fields stay as they are. The hub's go2rtc logs at info and never shows the helper's stderr (§2.4), so this field is
  the hub's evidence for `audio=on|silent|off`; there is no debug logging on the hub.
  - **Who reads the ledger** (grep of the repository, 2026-12-10): the helper's own `ledger.parse` (it checks `t` and
    `ev` only), `policy.decide` and `_split` (`ev`, `t`), `gate` (`ev`, `t`), `check` (through `parse` and `policy`),
    `unlatch` (appends its own record), `tests/hub/ezviz-ledger.sh` (the hub's read-only reader, also used by the
    W-23 soak: `ev`, `t` and the end records' `why`), `probe-run.sh --status` (`ev`, `t`), `restart_gate.ledger_starts`
    (`ev == "attempt"`, `t`), and the test helpers of `serve-ezviz.test.sh`, `serve-ezviz-audio.test.sh` and
    `fixtures.py` (event lists). None compares whole records, and every one ignores a key it does not know; W-27's
    `why` on end records is the precedent. `trim` rewrites each kept record with all its keys. An older helper (a snap
    revert) writes `published` without the field, and every reader above still reads it.
  - `tests/hub/ezviz-ledger.sh` prints the field: the last `published` record's `audio` per camera, and the count of
    each value since `--since` (D21). S6 and S10 read their evidence there.

### 5.7 The switch

- `sudo snap set frigate ezviz.<name>.audio=on|off`; unset means off.
- The configure hook validates it: `on`, `off` or unset. Anything else fails the `snap set`. The hook prints that the
  change takes effect at the next go2rtc start: a restart by the owner, a snap refresh or a reboot (D9, rev 3, I4).
- `go2rtc-run` reads the effective set and passes it to the generator. The generator writes the helper's exec line
  with one more argument for each camera with sound on.
- The line keeps its prefix `exec:<SNAP>/bin/ezviz-source <name> ` (ha-check.sh matches that prefix,
  `tests/hub/ha-check.sh:110`).
- `main` accepts that argument and nothing else new.

### 5.8 Frigate's config (per his answer, §11 Q4)

For each camera, `cameras.<cam>.ffmpeg.output_args.record` is written explicitly:
- `preset-record-generic` for no sound;
- `preset-record-generic-audio-copy` for sound. This keeps the AAC the helper's ffmpeg made, with no second encode.

The retention settings are set to what Q4 decides.

The record `output_args` and the retention change go into the hub's `config.yml` **together, in one Frigate
restart**, before any audio switch is turned on (S6, rev 3, I5b). The retention change is one-way for what it drops
(§15). The hub's `config.yml` gets this by hand, on his go, as a deploy step. `tests/hub/make-config.sh` ezviz mode writes
it too, from a new `M7C_RECORD_AUDIO` list (default: none) and the Q4 retention values. A later make-config run then
cannot silently change recorded sound or retention (the W-15 C6 lesson).

## 6. Decisions

- **D1. Carry the sound inside the helper's existing MPEG-TS (approach A).**
  *Why:* one session and one login per camera (W-23 D4), one clock domain, and the smallest change to reviewed code.
  B costs a login, or two producers that go2rtc cannot align. C replaces the reviewed reassembler. D cannot mix with
  the camera PTS (§4).
- **D2. Payload type 104 is AAC in RFC 3640 framing, made into ADTS exactly as the library does.**
  *Why:* the library is the only description of this protocol we have, and its clear local path already does this
  (§2.3). The real run's 15.6 packets a second fit it (§2.2). The first-packet `00 10` fits it too, but that byte is
  relayed, not recorded (rev 3, I5a), so D2 rests on the rate and on GB. This stays UNVERIFIED until GB passes.
- **D3. ADTS headers come from 0x43 at run time; the pinned pair only decides real audio or silence** *(rev 4, n3;
  was: "Sample rate and channels come from the 0x43 TLV at run time, never from a constant.")*
  *Why:* the library reads them there (`idmx_aac_descriptor`), and the camera sends 0x43 (§2.2). A hard-coded 16 kHz
  would turn silently wrong after a firmware change.
  *(rev 3, I2:)* the ADTS headers are still built from 0x43. The constants `AUDIO_RATE`/`AUDIO_CHANNELS` (set by GB)
  only decide whether the session carries real audio or silence (D5′), so a changed 0x43 gives counted silence, never
  mislabelled audio and never a new track set.
- **D4. `AUDIO_CLOCK` is "shared" or "arrival", chosen by gate GB from the real cameras.**
  *Why:* the library itself treats a shared epoch as an assertion to be proven, not a default (§2.3).
  - Rule: "shared" if, on both cameras, `45·a − 8·v` at the first picture is within ±1 s and moves by at most 20 ms
    over the 3-minute run; "arrival" otherwise.
  - *(rev 3, m3:)* each sample is corrected for arrival: `45·a − 8·v − 720000·(t_a − t_v)`, with `t_a`/`t_v` the
    monotonic arrival times of the two packets, and "moves" compares the medians of the first and last 10-second
    windows. Without that, two packets arriving up to one video frame apart (40 ms) would vary by more than 20 ms on
    their own.
  - Either way, the audio advances by its own RTP steps (§5.2). *(rev 8: and by D23's one-frame rule where a step is
    not a whole number of frames.)*
  - *(rev 8, GB)* The rule's outcome: cam1 shared (skew720 first −180543, medians 2903 → −5979), cam2 not (about
    1.05·10⁹), so `"arrival"` for both (D24).
- **D5′. Every session of a switch-on camera announces the audio PID, in the one pinned format, and keeps the track
  fed: real frames when 0x43 matches the pinned pair (`audio=on`), the pinned silent frames otherwise
  (`audio=silent`), and silence in every gap** (rev 2, B1, B2; *rev 3, I2*, replacing D5 "announce when 0x43 is
  known by the first IDR").
  *Why (rev 3):*
  - go2rtc keeps a long-lived consumer across helper sessions and rebinds its receivers by codec (§2.4). Under D5, a
    session without audio, or with another rate, left Frigate's single detect+record ffmpeg on a dead audio track:
    the reviewer measured no segment at all during such a session. A constant track set removes that hold.
  *Why (rev 2, still holding):*
  - 0x43 arrives before any video (§2.2), while the first audio frame may not arrive before the first IDR. Requiring a
    frame (revision 1) would have made sound a coin flip per session.
  - An announced track that is not fed holds every two-track consumer back by its interleave limit (R4, 10 s by
    default), and Frigate's record ffmpeg is such a consumer.
  - A track that is always fed keeps the track set and the timing steady for every consumer, including the
    long-lived ones that stay connected across helper sessions.
- **D6. Audio never ends a session and never stalls the video.** Bad audio packets are counted and dropped. A 0x43
  change stops the real audio, and silence continues. Audio writes share the stall deadline, but no audio rule raises.
  *Why:* the first anti-goal: detection and recording need the video.
- **D7. The helper's ffmpeg caps interleaving at 0.5 s** (`-max_interleave_delta 500000`; the option is an integer
  in microseconds, rev 3, I1).
  *Why:* R4 measured that the cap keeps the video at 25 fps through a dead audio track, where the default held it back
  for 10 s.
  - With D5′'s silence the track should never be dead. The cap covers the cases where silence cannot help: the window
    before ffmpeg has the first audio packet, and a helper stall on the audio side.
  - Revision 1 left the choice between the cap and silence open; R4 and B2 decide on both.
  - *(rev 3, I1:)* revision 2 spelled it `0.5s`, which ffmpeg refuses, so the switch-on helper would have had no
    video at all (`docs/w25-findings.md` R5). A §8 test now runs the real snap ffmpeg with the exact argv.
  - *(rev 5, D20:)* the cap stays at 500000. Findings R8 D ran 500000, 100000 and 1 µs: detection was the same in
    all three (5.00 fps, the same share of neighbouring source frames); only the < 5 ms video clumps changed.
- **D8. No Opus transcode and no second stream in the snap's go2rtc.**
  *Why:*
  - Frigate's live view uses MSE, which carries AAC (§2.5).
  - HA's snap default is path (a), HLS, which carries AAC as is (§2.6, rev 3, I3).
  - A transcode in our go2rtc would cost hub CPU for no viewer. If a later viewer needs WebRTC straight from our
    go2rtc, an operator stream can add it without code.
  - *(rev 3, I3)* Two paths break "nothing in our go2rtc", and the spec names them rather than designing for them:
    - path (b), HA's `go2rtc: url:` pointing at **our** go2rtc: HA then writes `ffmpeg:<camera>#audio=opus`
      streams into our go2rtc itself, and the transcode runs on the hub while HA views. The snap does not stop
      that; S9 records whether it is so.
    - path (c), the Frigate integration's WebRTC option: HA's player asks our go2rtc for WebRTC, which has no AAC,
      so HA plays without sound. **It is off on the hub today** (the controller checked, 2026-12-09 18:24 local).
      If it is ever turned on, R5's fallback applies.
- **D9. One switch per camera, `ezviz.<name>.audio`, default off. It takes effect at the next go2rtc start. His
  answer turns it on for both cameras at the deploy (S6).** *(rev 3, I4:)* "the next go2rtc start" is not only a
  restart the owner does on purpose: a snap refresh, a reboot or the configure hook's own restarts (W-16) start go2rtc
  too. **What makes that safe is D10's order** (Frigate's record config first, the switch second), not the timing of
  the start.
  *Why:*
  - Default off makes the snap update itself change nothing (video only, as today), so the code deploy and the sound
    going live are separate steps, with D10's order between them. *(rev 5, D18:)* "Nothing" now means nothing in the
    exec line, the PMT or the sound: the update does change the switch-off ffmpeg argv by two options, K2 and
    `-muxdelay 0`, and only after GB's K2 check passed on both cameras (D16).
  - Per camera, because a later choice may differ per camera.
  - No restart triggered by the switch itself: a go2rtc restart costs one login per camera (W-23 §5), and the
    configure hook's restart logic for `rtsp.access` (W-16 D9) shows how much care an automatic restart needs. A
    once-in-a-while switch does not justify that.
- **D10. Recorded sound is set per camera in Frigate's own config, explicitly, before the camera's switch is turned
  on.** `preset-record-generic` means no sound; `preset-record-generic-audio-copy` means sound. *Why:*
  - Frigate records sound by default (§2.5), so the order matters: config first, switch second.
  - `audio-copy` keeps the helper's AAC as it is: no second encoder per camera, and smaller files than the default
    re-encode (§2.7).
  - Live sound and recorded sound are then two separate, visible settings: the helper switch for live, Frigate's
    config for recordings.

  **His answer (Q3.a1): sound in recordings on both cameras, only around movement or a detection.** Within Frigate
  that means "all of a camera's kept segments have sound" together with a retention rule that keeps only
  movement/detection segments (§2.5). The remaining choice, what to keep, was Q4 (§11), raised with him as the item's
  Q5. **His answer (Q5, decision 5): «Only around movement and detections, with sound» = Q4 option 1:
  `record.continuous.days: 0`, `record.motion.days: 1`, alerts and detections as today, `audio-copy` on both cameras.**
- **D11. The capture that proves D2-D4 (gate GB) keeps no sound.** It records header fields and counters only, and
  decodes the frames to `null` to count errors. No payload byte is written anywhere.
  *Why:* the audio carries whatever is said near the camera, and a test must not store it (C2, privacy).
- **D12. The fake camera gains an audio track made from a synthetic tone, in the shape GB finds**, including the
  0x43 length (rev 2, B5). It also emits a "click" in the audio at the same RTP instant as a white frame in the
  video, so a test can measure lip-sync.
  *Why:* W-23's fake camera found the PT-96 problem only after its shape followed the real camera (`--real-shape`,
  `docs/w23-findings.md`). The audio shape should follow GB the same way.
- **D13. The helper's ffmpeg re-encodes the audio to AAC (`-c:a aac`); the video stays a copy** (rev 2, B3).
  *Why:*
  - ffmpeg refuses to stream-copy ADTS AAC into RTSP, with or without `aac_adtstoasc` (R1).
  - LATM pushes, but go2rtc drops it for consumers (R2).
  - Re-encoding works end to end through go2rtc (R3), at about 0.9 % of a laptop core.
  - Keeping the camera's own bits (approach A') would mean rewriting the reviewed TS muxer or adding a second pipe.
    That is held back unless the hub measurement (S10) shows the encode too costly.
  - A side effect: the AAC that leaves the helper is always ffmpeg's own LC with a proper AudioSpecificConfig,
    whatever the camera's exact flavour.
  - *(rev 5, D17:)* the RTP muxer packs that AAC one frame per packet (`-muxdelay 0`); by default it packed up to
    0.7 s, which a consumer stamping by arrival turns into late, bunched audio.
- **D13′. The encode's output is pinned: `-ar <AUDIO_RATE> -ac <AUDIO_CHANNELS>`, expected `-ar 16000 -ac 1`, the pair
  GB finds** (rev 3, I2).
  *Why:* go2rtc rebinds a long-lived consumer to the new session's track by codec, and a different rate or channel
  count is a different codec to it (§2.4). Pinned, the codec go2rtc sees is the same in every switch-on session.
  `docs/w25-findings.md` R5 ran the pinned argv: the consumer saw `aac,16000,1`.
- **D14. Gate S3(d): Frigate's exact detect+record command survives helper restarts with audio on, before any hub
  step** (rev 3, I2, R7).
  *Why:* the reviewer measured the record output of a Frigate-shaped ffmpeg dying (`pts/dts pair unsupported`, `Error
  muxing a packet`) at a helper restart with audio on, in 2 of 2 runs, and not without audio (0 of 1). In Frigate that
  means no new segments until its watchdog restarts that ffmpeg after `record_stale_threshold`, `max(120, 2 ×
  segment_time + 30)` s (`frigate/video/ffmpeg.py:176, 456-486`) [VERIFIED: source read]. On the hub that ffmpeg also
  feeds detect, so each helper restart would cost up to two minutes of recordings and a detection restart. That is the
  first anti-goal, measured.
  - The cause is not isolated. The reviewer's harness restarts its timestamps at the same value every session; the
    real helper's clocks may differ.
  - **The plan investigates these mitigations, each measured against S3(d), in this order:**
    1. audio PTS that continue across sessions (the helper keeps no state across sessions today, so this needs a
       small carried offset or a rule that derives the start from the video PTS);
    2. Frigate input args for these cameras: `-fflags +genpts`, or `-use_wallclock_as_timestamps 1`;
    3. recording the helper's video-only output (go2rtc's RTSP server takes a `?video` query that selects only the
       video media, `internal/rtsp/rtsp.go:31, 176-190` [VERIFIED: source read]) while live keeps the sound. **This drops recorded sound, which he asked for (Q3.a1, Q5), so it may only be proposed to him,
       never chosen in the plan.**
  - **If none passes, the spec comes back to review** with the measurements. No hub step runs before S3(d) passes.
  - *(rev 4, n1)* Gate GB, a measurement on his go, may run before S3(d); D14's "hub step" means the deploy, S6
    onward. (S3 needs GB's results: the fake camera's audio shape, `AUDIO_RATE`/`AUDIO_CHANNELS` and `AUDIO_CLOCK`.)
  - *(rev 5)* **Where it stands.** The plan took mitigation 2 in its wall-clock form: a switch-on camera's Frigate
    input is `preset-rtsp-generic` (findings R6: 7 of 7 on the synthetic source; today's restream input fails even
    video only). On the built helper the record output survived every restart, and the gate failed only on its
    outage bounds (findings R7), which the video-only helper misses too (findings R8 A). The bounds are now D15's.
    S3(d) has not yet passed with them [UNVERIFIED → plan Task 11]: findings R7's and R8's numbers lie inside them,
    but no gate run has used them. "No hub step before S3(d) passes" stands.
- *(rev 5)* **D15. S3(d)'s outage bounds come from today's video-only helper: P3b, no detect stall over 10 s; P2, a
  segment at least every 20 s (10 s segment + the keyframe interval + 8 s for one restart's outage: 20 s at the fake
  camera's 2-s keyframe interval). They hold whether or not K2 ships.**
  *Why:*
  - Revision 4's bounds, 5 s and 12 s, were set on a synthetic source that restarts at once (findings R6). A helper
    restart costs its start-up: the login, then the ffmpeg input probe.
  - Today's video-only helper through the same gate (findings R8 A: `--input generic`, 2 runs, 10 restarts): outage
    5.77-7.59 s, detect stalls 6.0-7.5 s, max segment gap 16.5 and 15.0 s; P1 and P3 pass. The old bounds fail
    today's video, so they cannot be what the audio helper must meet.
  - Margin: 10 s over the 7.5 s measured; 20 s over the 16.5 s measured. Neither bound comes near R7's failure, the
    120-s record watchdog (D14).
  - With K2 the measured numbers would allow 5 s and 14 s (findings R8 A). The bounds are not tightened to that, so
    dropping K2 (D16) changes no bound.
  - On the hub, P2 reads `10 + the camera's IDR interval + 8` s (GB's `idr.max_s`; plan H3).
  - *(rev 6, m1)* `idr.max_s`, not the median: the segment muxer cuts only at the first keyframe after 10 s, and the
    helper starts each session at an IDR, so a gap is at most 10 s + the longest IDR interval + one outage.
  - *(rev 6, m1)* **The 8 s are the fake camera's outage on the laptop** (amd64, a loopback login, the fake's
    instant IDR). On the hub (arm64, a real login, a real camera's first IDR) the outage is not measured
    [UNVERIFIED for the hub]. The hub's ledger already holds it: the W-23 soak's sessions, from each end record to
    the next `published` record. H3 takes the hub's outage from there and uses the larger of it and 8 s.
  - *(rev 6, m1)* Two hub cases the bound does not cover, and H3 reads apart: a restart the budget delays (the 60-s
    spacing, the ladder) is longer by design, and its gap is judged against the delay the ledger shows
    *(rev 7, N4: H3 tells the two apart by the session's end event, not by a time cutoff. A session that ended with
    `stop` (go2rtc stopped the helper) is a restart. Any other end (`session_end`, `net_fail`, `output_end`, …) is
    budget-delayed and judged on its own: W-33's ladder makes the next login after such an end wait `LADDER_S[0]`,
    60 s, by design)*; and with Q5
    option 1 (`continuous.days: 0`) segments without motion never reach storage, so H3 reads Frigate's segment
    cache (`FRIGATE_CACHE_DIR`, `/tmp/cache` in the snap's private tmp; docs/m2-findings.md), not storage.
  - *(rev 6, I3)* ~~**P3b's 10 s is also Frigate's own limit.**~~ `preset-rtsp-generic` and `preset-rtsp-restream` both
    give the input `-timeout 10000000`: ~~an outage over 10 s makes Frigate's ffmpeg fail its read, exit, and be
    restarted by Frigate's watchdog.~~ *(rev 7, C1)* the 10-s read timeout ends a consumer whose first open finds no
    producer; mid-run restart outages of 13 s did not end it (1 run, the fake camera; go2rtc keeps the consumer's
    session: in the re-check's slow-restart run the Frigate-shaped consumer survived four outages of 13.0-13.5 s and
    read 3.34-3.69 fps between them to the end of the run). P3b's 10 s is D15's own measured choice, not Frigate's
    limit. The review's run of the 12-s probe mutant showed the first-open case: the Frigate-shaped consumer
    timed out at its first start (`Connection timed out`, `Error opening input`), and the gate said INVALID. So the
    hub's real outage must stay well under 10 s, with or without K2 *(rev 7, N4: this holds only for go2rtc-driven
    restarts, a session that ended with `stop`. The laptop gate's restarts are camera-side ends with `LADDER_S`
    patched to (1, 1, 1); on the hub such a restart waits 60 s by W-33's design, and H3 judges it on its own)*, and
    the slow-restart mutant (§8) slows only restarts, never the first start.
- *(rev 5)* **D16. K2: the helper ffmpeg's input gets `-analyzeduration 500000`, in both switch states (D18), behind
  a real-camera check. Gate GB adds the K2 check (§7): per camera at least 10 helper sessions with the argv that
  ships, with the switch on and off, each against §7's pass list; S10 repeats the check on the hub. Any failure drops
  K2: `ANALYZE` in `output.py` becomes `[]`, one line, and D15's bounds stay.**
  *Why:*
  - Findings R8 A, K2 with `-muxdelay 0`, switch on, 4 gate runs: restart outage 1.15-2.63 s against 5.77-7.59 s;
    P3b passes 4 of 4 (no stall over 5 s); the helper's launch 1.15-1.91 s against 5.8-6.3 s. The crushed audio at a
    session start falls from about 4 s to 0.8 s (findings R8 C).
  - On the fake camera, 23 sessions found `hevc 1920x1080 25 fps` and, switch on, `aac (LC) 16000 Hz mono` every
    time, including audio 1 or 3 s late and a first IDR 1 s late; no "could not find codec parameters" line in any.
    The helper writes nothing before the first IDR and silence from it, so late camera audio cannot reach the probe.
  - What the fake cannot show is Risk R8 (§10): a slow or late first IDR, parameter sets missing from the first IDR,
    the real cameras' audio timing, a short probe that misses a stream or reads a wrong frame rate. Hence a check on
    both real cameras before the deploy, and again in the soak.
  - **The 13.0-s first segment.** With K2, 3 of 4 gate runs failed revision 4's P2 on the first segment, 13.0 s
    long, with no restart in it; gaps that hold a restart were at most 11.5 s; the video-only baseline's first gap
    was 11.0-12.0 s (findings R8 A). Not explained; inside D15's 20 s. The plan explains it before the final review:
    the same first-segment measurement on the video-only baseline without K2. If the baseline shows it too, it is a
    Frigate start-up effect, not K2's.
  - *(rev 6, I7)* **How the first segment is measured and judged.** The quantity is the first segment's **length**:
    the time the second segment file appears minus the time the first one appears (`segs.txt` line 2 − line 1 in the
    gate's kept work directory), not the first file's appearance. Three sets of 6 runs each, the same day: video
    only without K2, video only with K2, switch on with K2. The rule counts the runs per set with a first segment
    over 12.0 s, and all 18 lengths are reported in every outcome:
    - (a) the set without K2 shows it as often as the K2 sets (within one run of 6): a Frigate-shaped start-up
      effect; K2 stays;
    - (b) a K2 set shows it clearly more often than the set without K2 (two or more runs of 6 more, e.g. 1/6 against
      6/6): it is K2's effect, even if the baseline shows it too. K2 stays inside D15's 20 s, and the effect goes to
      the K2 check (§7.1) as a named risk, reported to the controller before the final review;
    - (c) only the switch-on K2 set shows it: audio's with K2; as (b);
    - (d) no set shows it in 18 runs: recorded as not reproduced; K2 stays; unexplained.
  - *(rev 6, I1)* **W-33 first.** The K2 check runs against W-33's login limits, so W-33 is merged to `main`, and
    `main` into this branch, before the check's tool is final and before GB (§7.1).
  - *(rev 6, I8)* **No hub step before the K2 verdict is in:** K2 passed on all four runs (2 cameras × switch on and
    off), or K2 was dropped in the build. If his go for GB defers the K2 check, the deploy waits for it.
- *(rev 5)* **D17. The push packs one AAC frame per RTP packet: `-muxdelay 0`, right before `-f rtsp`.**
  *Why:* findings R8 B, at the Frigate-shaped consumer (`preset-rtsp-generic`):
  - S2's lip-sync in the recording: 632 and 632 ms before, 28 and 32 ms after (25-27 ms in later runs);
  - S3(b)'s A3 m5 count: 649 lines before, 22 after, all at the session start;
  - audio bursts: 11 frames every 0.72 s before, 1 frame every 64-80 ms after;
  - the fresh go2rtc consumer is unchanged (60 ms), and so is video only (D18).
  `-max_delay 0` does the same on n8.1.1; the runs used `-muxdelay`.
- *(rev 5)* **D18. Both options go into both switch states. The switch-off argv is today's plus
  `-analyzeduration 500000` and `-muxdelay 0`, nothing else; the switch-off exec line and PMT stay byte for byte
  today's.** The controller's ruling did not say whether "switch off is byte for byte today's" holds for the argv;
  this is my decision, and it is open for the reviewer.
  *Why:*
  - `-muxdelay 0` changes nothing measurable for video only. Findings R8 B, switch off, both argvs: the fresh
    consumer 1500 frames at 25.00 fps, max gap 0.040 s, 0 stderr lines, either way; the Frigate-shaped recording
    25.00 fps, inter-frame median 40.0 ms, p95 40.5 ms, max 72.9 ms (today) and 74.4 ms (with it), 0.0 % of frames
    under 5 ms apart; the same 12 stderr lines. Findings R8 D's switch-off detect runs had it too: 5.00 fps, every
    detect frame exactly every 5th source frame.
  - K2 shortens the video-only restart as well: the 5.77-7.59 s outage of the baseline is the same probe, and the
    switch-off K2 sessions on the fake launched in 1.40-1.73 s.
  - The ruled K2 check runs "switch on and off" with the K2 argv. Its switch-off sessions test what ships only if
    the switch-off argv carries K2.
  - One input part and one output tail for both states: the switch adds only the audio options, and dropping K2 is
    one line for both.
  - **Cost:** §5.4's and B4's "switch off is byte for byte today's" no longer holds for the argv. The snap update
    changes the video-only helper's ffmpeg argv (D9), after GB's K2 check passed. **S3(e)** checks the exec line and
    the PMT byte for byte, and the argv against the pinned switch-off list (today's plus the two options in their
    places). Rollback step 1 (§15) returns to that argv; W-23's argv comes back only with a snap revert.
  - **The other way, for the reviewer:** keep the switch-off argv byte for byte today's. Then S3(e) and rollback
    step 1 stay as revision 4 wrote them, video-only cameras keep the 5.8-7.6 s outage (D15's bounds accept it), and
    the K2 check's switch-off sessions test an argv without K2.
- *(rev 5)* **D19. K1: S3(b)'s A3 m5 timestamp check ignores each consumer's 2-s start-up window: a `Non-monotonic
  DTS` line whose DTS (its `previous:` value) is under 2 s of its stream, and the segment muxer's one-time
  `Timestamps are unset in a packet for stream 0` line.**
  *Why:* findings R8 C.
  - The start-up lines come from the probe's backlog: 35-55 video and 17-64 audio packets reach the consumer within
    0.3 s. They are not the silence fill (4, 8, 7 lines with no audio gap) and not AAC before the first IDR (there is
    none). A consumer that joins after the publish sees none.
  - K1 brings the check to 0 in every run: 8 go2rtc runs, 3 direct runs, 12 detect runs. A 1-s window leaves 8 and 4
    lines in two runs: too short. *(rev 6, I6: this did not hold in the re-review's run; see the exception below.)*
  - K3 (drop audio for 1 s after the first IDR) leaves 31-48 lines and puts a fresh consumer's audio 0.7-1.0 s early:
    rejected.
  - The unset line appears whenever a consumer catches the first IDR, **with the switch off too**, so without K1 the
    check could not pass even for today's video.
  - Lines after the window still count: without `-muxdelay 0` there are hundreds across the whole run (D17), and the
    check fails on them.
  - *(rev 6, I6)* **The measured exception.** In the re-review's S3(b) run with K1 and `-muxdelay 0` (1 of 1 run),
    the Frigate-shaped consumer logged one line after the window: `[aost#0:1/copy] Non-monotonic DTS; previous:
    644782, current: 644780`. That is 40.3 s into the audio stream, where the fake's second audio gap starts and real
    audio hands over to the silence fill, and a 2-tick (0.125 ms) backward step. The fresh consumer had 0 lines. It
    is the case A3 m5's check was written to catch. Its cause is not known.
  - *(rev 6, I6)* **What follows.** The plan finds the cause at that handover: the fill's first PTS against the end
    of the last real frame, in the helper's own TS, then at each step downstream. If the cause is in the helper, it
    is fixed with a failing test first, and S3(b) wants 0 lines again. Only if the cause is outside the helper
    (for example the consumer's wall-clock time stamps) may S3(b) tolerate it, and only that line at that handover,
    with the reason written in the plan. Until then S3(b) accepts ~~at most 1 such line~~, at the Frigate-shaped consumer,
    ~~within the handover's window, as a backward step of at most one AAC frame~~ *(rev 7, N1)* the handover's
    shape: every such line within the 39-43 s window, on the audio stream, each a step back of at most one AAC frame,
    and in total at most the fill's first burst, 16 lines (16 frames at 16 kHz: `HANDOVER_MAX=16`); any other line
    fails as before.
  - *(rev 7, N1)* **Why a shape and not a count.** In the re-check's second S3(b) run (K1 and `-muxdelay 0`, tapped),
    the Frigate-shaped consumer logged 4 lines at 40.3 s, each a step back of at most 4 ticks, three of them with
    the same `current:` value: packets stamped at one wall-clock instant, the fill's first second arriving at once
    (§5.5). Handover lines so far with `generic`: 1, 0 and 4 in 3 runs; with `restream`, 0 in 1 run. A count of 1
    failed this known-benign run; the shape still fails any other regression. The test's evidence line prints every
    handover line, not the last 3.
- *(rev 5)* **D20. No change to the interleave cap or to the video path for detection.**
  *Why:* findings R8 D, Frigate-shaped detect output (`-r 5`), 3 runs per configuration, about 55 s judged each:
  - detect 5.00 fps with the switch on and off (minimum 5-s window 4.8), no stall over 1 s, no dropped or duplicated
    frame;
  - with the switch on, about 25 % of detect frames sample a neighbouring source frame (±40 ms), because arrival
    jitters to a p95 of 65 ms instead of 40 ms;
  - `-max_interleave_delta` 500000, 100000 and 1 change the < 5 ms clumps (37 % to 0 %), but not that jitter nor
    the detect pattern.
  Not measured on Frigate's own detector (§13).
- *(rev 5)* **D21. The sound status of each session is recorded in the ledger's `published` record, field `audio`:
  `"on"`, `"silent"` or `"off"`, the status at the first IDR (§5.5, the `published` line's value).
  `tests/hub/ezviz-ledger.sh` prints it. No debug logging on the hub.**
  *Why:*
  - go2rtc 1.9.14 logs an exec child's stderr only at `exec: debug`, and the hub logs at info (findings R8), so the
    `published audio=…` line never reaches the hub's log. Debug logging would put every helper stderr line of every
    session into the hub's journal; the controller ruled it out.
  - The ledger already holds one `published` record per session, on the hub, and `ezviz-ledger.sh` reads it
    read-only. The field carries the line's value, so the two cannot disagree.
  - Every reader named in §5.6 reads `t`, `ev` and `why` only and ignores keys it does not know (W-27's `why` is the
    precedent), so the added field breaks none of them; an older helper's record without it still reads.
  - `ezviz-ledger.sh` gains two fields at the end of its line, `audio_last=` (the last `published` record's `audio`,
    `-` without one) and `audio_since=` (the count of each value since `--since`), because the hub steps and the
    W-23 soak already read their evidence there.
- *(rev 5)* **D22. Gate S3(d)'s harness wants audio only when the helper says so: in exec mode, a run whose
  `published` lines all say `audio=off` is judged without P0's order part and without P4.**
  *Why:* findings R8 A, the video-only baseline: the exec mode always wanted audio, so P0's order and P4 failed by
  construction, and the baseline that D15 and D16's first-segment comparison rest on could not get a verdict. A run
  with no `published` line at all, or with any `on` or `silent` line, still wants audio, as before: a missing line
  must never turn the audio checks off.
  *(rev 6, m3)* D22 makes a switch-on run whose ` audio` argument was lost (every `published` line `off`) pass
  without the audio checks. So S3(d)'s switch-on check wants, besides `PASS`, P0's line naming `on -> silent -> on`
  and an `ok` P4 line; the run's played states are read from the ledger's `audio` field (D21) as well as from
  go2rtc's log, and the two must agree.

- *(rev 8)* **D23. A step that is not a whole number of frames counts as exactly one frame, while the camera's
  timestamps stay within half a frame (512 samples, 32 ms) of the frames counted since the anchor. Whole-frame steps
  are taken as before, and anything else re-bases as before (§5.2). The change is one branch in `AudioClock.pts` and
  its residual; there is no new constant to set from a gate (the half frame is `SAMPLES_PER_FRAME // 2`).**
  *Why* (`docs/w25-findings.md` GB2):
  - **cam2's steps vary around exactly 1024.** GB: 2797 of 2798 steps outside ±1 ms of 1024, with skew720's medians
    moving only 119 units in 3 minutes. Replayed through the probe's own `AudioDiag`, a 90-kHz audio clock moves them
    5.6·10⁸, an 8-kHz clock 6.0·10⁷, and the four shapes tried with a mean step of exactly 1024 under 4·10⁴
    (GB2 a). Each AU is one AAC-LC frame of 1024 samples (one AU per packet, D2; 2798 decoded frames for 2799
    packets, 179.07 s decoded in a 180.14-s session), so the frame count is the audio's true length. cam2's
    timestamps only say when each frame was stamped.
  - **The built rule turns that into arrival time, and arrival ratchets.** Every cam2 step re-bases and re-anchors by
    arrival. The end line said `rebases=346` for 347 frames in an S2 run with cam2's shape (GB2 c). Behind the
    never-backwards floor, each frame's timestamp is then the running maximum of its arrival. That is harmless on
    loopback: S1 and S2 passed with cam2's shape in both modes. But one 0.5-s hold of the stream delays the sound by
    about 0.5 s for the rest of the session. A later hold moves it again only if it is longer: 34 ms → 466 ms after
    the first hold, and still 466 ms after eight more, in the simulation (GB2 b). End to end (GB2 c, 2 runs): the
    click 517 ms after its picture at a fresh consumer and 550 ms in the recording, both after the hold. Real arrival
    is irregular: in GB, 729 of cam1's 2804 frames arrived more than half a frame (32 ms) off their nominal spacing
    (its `jitter` count). Under the ratchet, the sound's delay becomes the worst lateness seen so far in the session
    [the hub's worst case over an hour: UNVERIFIED, §13].
  - **The new branch keeps the camera's own spacing.** With it, cam2-like shapes re-base once per session (the
    anchor), and a hold no longer moves the sound: 34 ms before and after in the simulation (GB2 b); end to end
    60 ms and 30 ms after the hold, with 1 re-base per session, as cam1's shape gives (60 ms, 24-27 ms; GB2 c).
    cam1's shape takes the old branch on every step, and the new branch is reached only where the old one
    declines, so cam1's PTS are the same as before, frame for frame, by construction (§8 tests it).
  - **Shapes that are not cam2's still fail loudly.** A 90-kHz clock, or two frames that share one timestamp, still
    re-base or drop as before. A repeat GB (D25) would show them, and the spec would come back.
  - **Why half a frame.** Below half a frame, the frame a timestamp belongs to is unambiguous. A lost frame (+1024)
    always re-bases, and the residual can carry at most 32 ms of lip-sync error. A 10-ms stamping tick, the reading
    GB2 a finds most likely, leaves a residual of at most 160 samples. Its size is a property of the AAC frame, not
    of a camera, so no gate sets it.
- *(rev 8)* **D24. One set of audio constants for both cameras, from the rules as written:
  `AUDIO_RATE`/`AUDIO_CHANNELS` 16000/1, `AUDIO_CLOCK` `"arrival"`, `AUDIO_BITRATE` 64000, and one silent frame
  (16000/1). No per-camera audio parameter.**
  *Why:*
  - Both GB lines give 16000/1, and the silent frame is keyed by that pair only, so it holds for both.
  - D4's rule is "shared if, on both cameras, … ; arrival otherwise". cam2's epoch is not shared, so the rule gives
    `"arrival"`. That is the constant the build already has, and S2 passed with it (60 ms at the fresh consumer, 28 ms
    in the recording, GB2 c). *(rev 9, C1)* ~~S2 passed~~ That run had no late first frame. With GB's late first frames
    the built anchor fails S2 in both modes (A6 §2: 190-351 ms), so the lip-sync half of this reason rests on D26, not
    on the mode. The mode itself still follows D4's rule: `"shared"` does not save cam1 from C1 either (A6's table). `"shared"` would gain nothing on cam2 either: its skew is beyond the library's 1-s
    bound, so every anchor falls back to arrival, and the end line does not count fallbacks.
  - The bitrate rule is "at least the camera's, at most 64 kbit/s". 64000 meets it for both cameras (32000 and
    64000). Cost: cam1's sound in recordings is 4 kB/s larger than at 32 kbit/s. S6 measures the encode at the
    bitrate that ships.
  - Per-camera values would add a generator argument per camera, a configure-hook key or a table, and a test matrix,
    for differences the rules already settle.
  - The IDR intervals differ (cam1 4 s, cam2 2 s). They are already per camera where they matter: H3 reads P2's
    bound as `10 + idr.max_s + 8` s per camera (D15), 22 s for cam1 and 20 s for cam2. The fake camera's 2 s stays.
  - Task 15's `test_constants_match_findings` therefore no longer asserts that the two `chosen` lines agree. It
    applies D4's rule and the bitrate maximum over both lines and asserts that the constants equal the result.
- *(rev 8)* **D25. GB's step rule becomes D23's. The probe reports the step values and D23's verdict. A repeat GB,
  probe only, on both cameras, decides it.**
  *Why:*
  - The old rule ("steps are 1024 ±1 ms") was the build's step rule. With D23 the gate must test D23's rule, or it
    passes a camera the helper mishandles, or fails one it handles.
  - The probe today counts `1024` or `other`, so cam2's step values are lost. It gains (`PROBE_AUDIO=1`):
    `steps.top`, the 8 most common step values with their counts, signed (int32); `steps.min` and `steps.max`; and
    `d23`, the run of the **helper's own** `AudioClock` (arrival mode, anchored at the first frame after a picture,
    as the helper anchors) over the session's timestamps: its `rebases` and the residual's `min` and `max`. The probe
    still writes no payload byte, address or id (D11).
  - The repeat is one probe session per camera, as GB was: 3 minutes each, one attempt per camera, go2rtc stopped
    once for both (GB took 6.5 min), 2 logins per camera (the probe's and go2rtc's restart). cam2 for D23's evidence
    and the fake camera's shape. cam1 so that both lines carry the fields the pass rule and Task 15 read, and to show
    that D23 changes nothing there.
  - It needs his new go, naming the outage and the logins, and it is one attempt per camera (§7, m1).
  - *(rev 9, A6 I1, I2, C1)* **What the repeat must decide, and the fields for it.** `d23` also counts steps of 0
    (`zero`), D23's one-frame steps (`one`), and the residual's median over the first and the last 10 s
    (`resid_med`), so its drift can be extrapolated to ±512. A new `start` object gives the start lateness two ways:
    `first_ms`, skew720 `first − first_med` in ms (what the built helper would have inherited; GB gave −254.8 and
    −142.1), and `anchor_ms`, the helper's own D26 window run over the probe's arrival times (§7). Without them a second
    go and outage would buy a line that cannot decide cam2 (A6 s2).
  - **Sequencing with W-34.** W-34 is being built on top of `main` now. Its branch changes `tests/ezviz/probe.py`,
    `tests/ezviz/fakecam.py` and `spike/ezviz/ezviz_source/constants.py`, which D24 and D25 also change. It does not
    change `audio.py` or `test_audio.py`, which D23 does. The revision-8 build therefore starts from `main` after
    W-34 has merged, or merges `main` in before it touches those three files, and fits its change to W-34's shape.
    Revision 8 itself changes only this spec and `docs/w25-findings.md`.
    *(rev 9)* D27 and D28 add `main.py` (the end line and the end record), `tests/hub/ezviz-ledger.sh`,
    `tests/ezviz/k2_check.py` and `serve-ezviz-audio.test.sh` (S2's runs) to that list; W-34 changes each of them.
    The same rule holds: the build starts after W-34 has merged. Revision 9 itself changes this spec,
    `docs/w25-findings.md` and the evidence under `docs/w25-gb2/`.

- *(rev 9)* **D26. The audio is anchored on the least-late frame of a 1-s start window, never on one frame, and a
  frame behind the written floor is dropped, never snapped (§5.2). New constant `AUDIO_ANCHOR_S = 1.0`, set by this
  decision, not by a gate.**
  *Why* (A6 C1; `docs/w25-findings.md` GB2 d):
  - **The first frame is late on both real cameras.** At any frame, the shared anchor minus the arrival anchor is
    exactly skew720 / 720000 s (A6 §2, checked against `probe.py`'s skew720 and `audio.py`'s two anchors). GB's
    `first − first_med` is −183446 on cam1 (−254.8 ms) and −102339 on cam2 (−142.1 ms): the first frame came that much
    later, relative to the video, than the camera's stamps and the next 10 s say. One session per camera; whether every
    session starts so is unknown (§13), so the rule must not depend on it.
  - **The built rule inherits it in both modes.** The silence fill has already reached the latest video PTS when the
    first real frame comes. An arrival anchor is late by the frame's lateness; a correct shared anchor is shifted
    forward onto the fill. After that the audio advances by its own steps, so the offset stays. Simulated with the
    built `AudioTrack` (GB2 d), a first frame 142/255 ms late moves lip-sync from 34 ms to 111/226 ms, the same in
    both modes, with and without D23; A6's own simulation gives 162/290 ms with its arrival model. End to end A6 saw
    S2 fail at 190-351 ms.
  - **A window over a second removes it.** In the same simulation the window gives lip-sync of −0.1 ms with a first
    frame on time, 142 ms or 255 ms late, with a late first picture, with a 0.5-s hold, after a 2-s audio gap and after
    a lost frame, on cam1's shape and cam2's stand-in, in both modes; the output PTS stay strictly increasing. End to
    end (GB2 d), S2 passed in all 9 runs with the prototype on the built helper: cam1's shape and cam2's
    stand-in, on time, with the first audio 142 and 255 ms late (A6's `RV8_FIRST_LATE`), and cam2's with the 0.5-s
    hold. In arrival mode 7 of the 8 runs gave **+24 ms** at the fresh consumer (clicks at 4, 12 and 20 s), the eighth
    −16 ms (its consumer's first white frame was at 3.72 s), and −32 to −40 ms in the recording, where A6 saw +190/+320 and +226/+349 ms with the built anchor. Shared mode with cam1 255 ms late:
    +60 / +24 ms. S1, S3(a), S3(c) and S3(e) passed too; `anchor_ms` was 0 in every session.
  - **Why both minima, not the audio's alone.** A6's direction anchored each frame against the latest picture. That
    carries the latest picture's own lateness: with 40 ms of arrival jitter it came out 19.9 ms off, against 0.4 ms for
    the least-late frame against the least-late picture (GB2 d). The arrival mode already assumes the two streams
    travel alike; the minima only remove the queueing on each.
  - **Why 1 s.** 0.5, 1 and 2 s gave the same result in the simulation. cam1's GB line had 729 of 2804 frames (26 %)
    more than half a frame off their spacing; a second holds about 16 frames and 25 pictures, so the window almost
    surely sees an on-time one of each. The cost is about 1 s of silence after a session's start and after each gap,
    where today it is 0: a live view's first second has no sound. How often a gap over 1 s comes on the hub is S10's to count
    (`windows` − 1 per session).
  - **Why drop instead of snap.** The snap is what turned a late anchor into a lasting offset. Dropping a frame or two
    at the close costs 64-128 ms of sound once, and keeps the timeline the camera's.
  - **Alternatives not taken.** A per-session median instead of the minimum: queueing only ever adds delay, so the
    minimum is the estimate of the undelayed path. A running re-estimate during the session: that is a drift
    correction (R4, the item's F1 m3), a separate change that S10's numbers would have to justify first.
- *(rev 9)* **D27. The end line counts what D23 and D26 absorb: `one`, `zero`, `resid`, `windows` and
  `anchor_ms`, and the drop reasons `window` and `start` (§5.6).**
  *Why:* D23 turns a non-whole step on cam1 (a camera glitch of under half a frame, which used to be a counted re-base)
  into a silent one-frame step (A6 I3), and D26 turns a late start into dropped frames. Neither may be invisible.
  `anchor_ms` is the per-session measure that A6 C1 (4) asks for: the largest, over the session's windows, of
  |the anchor taken − the same estimate over that window plus the first 10 s after it| in ms. 10 s, because that is
  skew720's `first_med` span and a K2 consumer reads 20 s. Bound: **40 ms**. With the window's anchor the fake
  camera's pipeline put the click between −40 ms (recording) and +24 ms (fresh) of its picture (GB2 d), so an anchor
  40 ms off keeps both consumers within 80 ms, under S2's 100 ms with 20 ms to spare. In shared mode `anchor_ms` is
  not computed (0): the shared anchor does not come from arrival.
- *(rev 9)* **D28. A switch-on session's end record in the ledger carries the end line's audio numbers as one field,
  `aud` (§5.6). `tests/hub/ezviz-ledger.sh` prints, per camera since `--since`, the largest `anchor_ms`, the
  `skew_ms` range and the summed `rebases`, `one` and `zero`.**
  *Why:* the hub's go2rtc logs at info and never shows the helper's end line (§2.4), and the K2 check's go2rtc writes
  its log to `/dev/null`. So revision 8's S10 bound on `skew_ms` had nothing to read on the hub, and neither the K2
  sessions nor S10 could read `anchor_ms`. The ledger is what both already read (D21), every reader ignores a key it
  does not know (§5.6), and W-27's `why` and D21's `audio` are the precedents. Integers only: no audio byte, address
  or id (D11). The records the login budget counts keep their fields.

## 7. Gate GB: the audio capture (needs his go)

**What it proves:**
- D2: RFC 3640 AAC on PT 104, clear, LC that decodes;
- D3: the 0x43 values and its length;
- D4: the clock mode;
- whether the audio packets carry the 0x4000 extension (§5.1);
- the camera's audio bitrate (§5.4);
- the order of arrival: when the first 0x43, the first valid PT-104 frame and the first IDR come, relative to each
  other (rev 2, B1).

**How:** the existing probe (`tests/ezviz/probe.py`, `probe-run.sh`) gains `PROBE_AUDIO=1`. For PT 104 it counts:
- packets;
- the extension profile and the TLV ids, and the 0x43 TLV's length, rate and channels;
- the AU-header shape, good or bad by reason;
- the AU size: min, median and max;
- an RTP step histogram in samples; *(rev 8, D25: the 8 most common step values with their counts, signed, plus the
  smallest and largest step, and `d23`, the helper's own `AudioClock` run over the timestamps: its re-bases and the
  residual's range)*; *(rev 9, D25: `d23` adds `zero`, `one` and `resid_med` (first and last 10 s))*;
- `45·a − 8·v` at the first picture and at the end;
- *(rev 9, D25, D26)* `start`: `first_ms`, skew720 `first − first_med` in ms, and `anchor_ms`, the helper's own D26
  window (the same code, imported as the probe imports `AudioClock`) run over the probe's arrival times from the first
  frame after a picture;
- the arrival times named above.

It frames the AUs as ADTS and pipes them into `ffmpeg -f aac -i pipe:0 -f null -`, counting decode errors and the
decoded duration. It writes no payload byte, and no address or id (D11). It prints one output line, as GA did.

**Where and when:**
- After the stability run ends (10 Dec 03:37 CET).
- With `frigate.go2rtc` stopped on the hub, so the helper does not hold the camera while the probe logs in (as for
  W-23's make-config ezviz step).
- From the laptop: cam1, then cam2, 3 minutes each. Then `frigate.go2rtc` is started again.
- **Logins: 2 per camera**, the probe's and go2rtc's restart, ~~inside the 3-an-hour cap~~ *(rev 9, A6 n2: the
  hub's go2rtc login inside W-33's ceiling, 60 an hour (`limits logins_per_hour=60 source=file` in GB's aftermath);
  the laptop probe's login is outside the hub's ledger, see m1)*.
- It runs only on his go.
- *(rev 3, m1:)* **one attempt per camera per go.** At the first `login_fail` or any AUTH answer the probe stops, and a
  retry needs a new go (the W-20 T10 AUTH_FAIL slip is the precedent). The laptop probe's login is outside the hub's
  ledger, but it still counts toward the camera's own lockout; the go names that.

**Pass:** on both cameras:
- every PT-104 packet has the RFC 3640 shape (bad = 0);
- 0x43 is at least 10 bytes and gives one rate and one channel count; that pair becomes `AUDIO_RATE`/
  `AUDIO_CHANNELS`, and the silent frame is pinned for it;
- *(rev 3, m2:)* 0x43 arrives before the first IDR on both cameras; the line says how often in the session. With D5′
  a miss costs silence, not video, but the count says how often `audio=silent` should be expected;
- ~~steps are 1024 samples (±1 ms), apart from any counted re-base;~~ *(rev 8, D25)* the camera's timestamps meet
  D23's rule: the helper's own `AudioClock`, run by the probe over the session's timestamps, re-bases ~~at most 3 times~~
  *(rev 9, A6 I2)* **0 times** in the 3 minutes (the first anchor is not a re-base), and the residual stays within ±512
  samples; *(rev 9, A6 I1)* `zero` is 0; *(rev 9, I2)* the residual's drift, ~~`resid_med` last − first over the run,~~
  *(plan review M11, recorded: the least-squares slope over all frames of re-check r1, `d23.slope`; the number judged
  is `d23.to512_h`; `resid_med` is recorded, not judged)* extrapolated linearly, takes at least 1 hour to reach ±512
  (a flat residual passes). Why 1 hour: D23 re-bases at
  ±512, and under D26 each re-base costs about 1 s of silence; more often than hourly would be heard. A residual that
  drifts means the camera's stamping clock and its sample clock disagree, and the stamps, not the frame count, then
  hold the sync; the spec then comes back with the rounding alternative of §13;
- *(rev 9, D26)* `start.anchor_ms` ≤ 40 (D27's bound). `start.first_ms` is recorded, not judged: it is what the built
  rule would have inherited, and the findings compare it with GB's;
- ffmpeg decodes with 0 errors, and the decoded duration is within 1 % of the session.

**If it fails:** stop. The spec comes back to review with what GB found.

*(rev 8)* **GB's first run and the repeat (D25).** The first run (2026-12-11) passed every rule on cam1. On cam2 it
passed every rule but the old step rule, which revision 8 replaces. Its lines do not carry `steps.top` or `d23`, so
neither camera has passed D25's rule yet. **The repeat**, on his new go: the probe with `PROBE_AUDIO=1` and the
fields of D25, built from the revision-8 plan, cam1 then cam2, 3 minutes each, **one attempt per camera**, go2rtc
stopped once for both (about 7 minutes) and the suite lock held throughout. **2 logins per camera.** Its lines go
into the findings, with the same canary grep as GB's. The repeat's other rules are the ones above. What the first run
showed for them (shape, 0x43, decode, the order of arrival) is not taken on trust: the repeat must show them again.

*(rev 9, A6 s1)* If cam1's repeat fails a pass rule (not a login), cam2 still runs in the same window: the data is
the point of the window, and nothing on cam2 depends on cam1's verdict. At any `login_fail` or AUTH answer the window
stops, as m1 says. *(rev 9, A6 s2)* The repeat runs from the revision-9 build, so its line carries the fields the
amended rules read. *(rev 9, A6 s3)* The K2 sessions that follow are the cheapest place to measure the start lateness
again (the 5 switch-on sessions per camera, no extra login, §7.1; `anchor_ms` exists only with sound on), which is one more reason for one go for both.

**After a passing repeat**, the K2 check (§7.1) runs in the **same** go2rtc stop, as §7.1 says, if his go covers it.
His go then names the whole window: about 25 minutes of no live view, detection or recording on both cameras, and
12 logins per camera (13 with one retry), as for GB's first go (the item's decision 7). If his go covers only the
repeat, the K2 check needs its own window and go later, and the deploy waits for it (D16, I8).
**Recommended:** one go for both, so both cameras have one outage. The plan builds D23, the probe fields and the
fake camera's cam2 shape (with the stand-in values of findings GB2, marked UNVERIFIED) **before** the window. A
failed repeat stops the window before the K2 check, as on 2026-12-11.

### 7.1 The K2 check (rev 5, D16)

**What it proves:** that ffmpeg's 0.5-s input probe reads each real camera's stream right, in every session, with
the argv that ships (Risk R8).

*(rev 8)* **The existing tool judges both cameras, unchanged.** `tests/ezviz/k2_check.py` (c21b3db) judges a session
by:
- the `Input #0` streams against `AUDIO_RATE`/`AUDIO_CHANNELS` (16000/1 on both cameras);
- go2rtc's medias;
- the `published` record (`strict` on both cameras: both GB lines have `desc43_before_idr` 1);
- a per-session ffprobe reference for size and frame rate;
- the frames a fresh consumer decodes in 10 s.
None of these reads the audio clock, the bitrate or the IDR interval, so neither camera needs anything of its own.
cam2's 2-s IDR interval and cam1's 4-s one are both at most the consumer's 10-s window.
The tool runs "this checkout's `ezviz_source`, unchanged", so it must run from the **revision-8 build**: D23 changes
the helper, and D24 changes the argv's `-b:a` to 64000. That is why it follows the repeat (§7), not the first run.
*(rev 9)* ~~unchanged~~ It runs from the **revision-9 build** (D26-D28 change the helper too), and it gains one read:
for a switch-on session, the `aud` field of the session's end record (D28; the session's records are already read
through `new()`), printed on the session line as `anchor_ms=<n> rebases=<n> one=<n> zero=<n> windows=<n>`. This
needs no login and no log of go2rtc's. Its verdict on the start option (the list below) does not change; the
`anchor_ms` bound is judged under S4 (§9), so a start lateness does not drop K2, and K2 does not hide one.

**How:** on the laptop, in the same go2rtc stop as GB's probe, after it.
- The helper is the build's package, unchanged, run by the snap's `bin/ezviz-source` wrapper under the snap's go2rtc
  1.9.14 on 127.0.0.1, with the generator's exec line for the switch state. Its ffmpeg is the snap's n8.1.1 behind a
  small wrapper that turns the helper's `-loglevel error` into `-loglevel info` and keeps that stderr in a log: the
  "diagnostic copy" of findings R8 A. Every other argument reaches ffmpeg unchanged, so the sessions run exactly the
  argv that ships. Production keeps `-loglevel error` to `/dev/null`.
- ~~Its state is the laptop probe's state directory, so the helper's own gate and budget (`CAP_ATTEMPTS`, the spacing,
  the ladder and the latch, all as built) decide when each session may log in, and GB's probe login counts toward it.
  Nothing about the budget changes for the check.~~
- *(rev 6, I1)* **Precondition: W-33.** W-33 (the hub login limits, PR #20) is merged to `main`, and `main` is merged
  into this branch, before the check's tool is final and before GB. W-33 replaces `CAP_ATTEMPTS` with a ceiling read
  from `$SNAP_COMMON/ezviz/limits.json` (60 logins an hour when the file is absent), keeps the 60-s spacing, resets
  the ladder after any published session, and drops the latch row; `policy.decide` takes the ceiling as an argument.
  Without the merge the check would run at today's 3 logins an hour.
- *(rev 6, I1)* Its state is the laptop probe's state directory, so the helper's own gate and budget as merged (W-33's
  ceiling from that directory's `limits.json`, absent there: 60; the spacing; the ladder; the auth_fail latch) decide
  when each session may log in, and GB's probe login counts toward it. The check sets no ceiling of its own.
- *(rev 6, I2)* The laptop's suite lock is taken once, before go2rtc is stopped on the hub, and held until it is
  started again, so no other suite on the laptop can lengthen the outage.
- **Per camera: at least 10 sessions, 5 with the switch on, then 5 with it off** *(my split: the ruling says "≥ 10,
  switch on and off"; the audio risks need `on`, the video risks show in both)*. Each session is started by a consumer
  and ends when the consumers leave (the helper's `stop`).
- The ffmpeg log, the medias and the counts stay in memory or in a temporary directory that is removed; the output is
  one line per session and no payload byte, address, serial or login (D11).

**Pass, in every session of both cameras:**
- the helper ffmpeg's `Input #0` lists `Video: hevc` at the size and frame rate of the reference, an ffprobe through
  go2rtc in the same session with ffmpeg's default 5-s probe *(GB's probe records no picture size, so the reference
  is the default probe of the same stream; the frame rate must also be the same in all sessions of the camera)*;
- with the switch on, `Input #0` lists `Audio: aac (LC), <AUDIO_RATE> Hz, mono` (stereo if GB's pair is 2 channels);
  with it off, no audio stream;
- no `Could not find codec parameters`, `unspecified size` or `unspecified sample` line;
- go2rtc's producer medias are exactly `video, recvonly, H265`, plus `audio, recvonly, MPEG4-GENERIC/<AUDIO_RATE>`
  with the switch on;
- the session's `published` record says `audio=off` with the switch off, and `audio=on` with it on (`audio=silent`
  only for a camera whose GB line had `desc43_before_idr` 0);
- a fresh consumer decodes at least 0.9 × the reference fps × 10 frames in the 10 s after its first frame.

**Logins and time.** ~~10 helper logins per camera, on top of GB's 1, all from the laptop, all inside the built
budget. At `CAP_ATTEMPTS` 3 the last one is allowed about 3 hours after the first (3 an hour); at 10 about 1 hour.~~
*(rev 6, I1)* 10 helper logins per camera, on top of GB's 1, all from the laptop, inside W-33's ceiling (60 an hour).
A K2 session takes about 25-30 s, so the 60-s spacing paces it: 10 sessions per camera in about 10-11 minutes, both
cameras in parallel. With GB's two 3-minute probes and the stop, start and ledger reads, go2rtc on the hub is stopped
for **about 25 minutes**. Logins per camera at the camera: 12 (GB's 1, the check's 10, the hub helper's 1 at the
start), 13 if that last one is retried. go2rtc on the hub stays stopped all that time: no live view, detection or
recording on either camera. His go names the time and the logins.

**If any session fails:** K2 is dropped (D16): one line, then the build's laptop gate runs again; D15's bounds stay.
The run goes into the findings with its session lines. GB's own verdict is separate: a K2 failure does not send the
spec back.

## 8. Tests (laptop; CI for the ones without a snap file)

- **`aac.py`:**
  - the shapes of §5.1 and each reject reason;
  - the ADTS bytes equal the library's `_aac_adts_header` for the same input. This is a differential test against
    the pinned wheel, as W-23 Task 9 did for video;
  - the 0x43 mutation rule.
- **The audio clock:** steps, jitter, re-base continuity, both anchors, never backwards, the re-anchor after a silence
  fill (§5.2).
  - *(rev 8, D23)* the one-frame branch: for cam2's stand-in shape (findings GB2: a 10-ms stamping tick, steps 960
    and 1120), every PTS step is exactly 5760 and there are 0 re-bases after the anchor. A residual that passes
    ±512 re-bases. A lost frame (+1024 on such a shape) re-bases. cam1's shape gives the same PTS as the
    revision-7 rule, frame for frame. A 90-kHz shape (5760 per frame) still re-bases on every frame.
  - *(rev 8, D23)* **the ratchet test:** `AudioTrack` with an injected clock, cam2's stand-in shape, and a 0.5-s hold
    after which the held frames arrive together. The lip-sync error after the hold equals the error before it
    (within 1 ms). Under the revision-7 rule it grows by about the hold (findings GB2 b).
  - *(rev 9, D27)* a step of 0 counts `zero` and the frame is dropped as `late`; the `pair` shape (A6 I1) gives
    `zero` = half its frames and fails D25's rule; a sub-512 glitch on cam1's shape counts one `one`.
- *(rev 9, D26)* **The start window** (`AudioTrack`, injected clock; the shapes `1024` and cam2's stand-in, both
  modes):
  - **the start-lateness test:** the first frame held 142 ms and 255 ms (the frames behind it in order, as TCP
    delivers), and the first picture held 255 ms: the lip-sync error over 5-50 s equals the on-time start's within
    2 ms. Under the revision-8 rule it grows by about the hold (findings GB2 d);
  - no real frame is written in the window, silence covers it, and the PTS written are strictly increasing through
    the close; frames behind the floor at the close are dropped as `start`, never shifted;
  - a window opens again after a gap, a video re-base and a D23 re-base, and `windows` counts them;
  - with 40 ms of arrival jitter the anchor is within 5 ms of the exact one;
  - `anchor_ms` is 0 for an on-time start and reports a deliberately late anchor (the mutant below) within 1 ms.
- *(rev 9, D28)* **The end record's `aud`:** present with the switch on, absent with it off, integers only, the same
  values as the end line; `ezviz-ledger.sh` prints its per-camera summary and reads an older record without it.
- *(rev 8, D25)* **The probe's new fields:** `steps.top`, `steps.min`/`max` and `d23` for the shapes of findings GB2
  a, fed through `AudioDiag` as `test_probe.py` does today. `d23.rebases` equals a direct run of `AudioClock` over
  the same timestamps. *(rev 9)* `d23.zero`, `one` and `resid_med`, and `start.first_ms`/`anchor_ms` for a first
  frame held 0, 142 and 255 ms; `pair` fails the pass rule, `tick10` and `1024` pass it.
- *(rev 8, D24)* **`test_constants_match_findings`:** D4's rule and the bitrate maximum over both GB lines equal the
  constants.
- **The silence:** the pinned frame decodes as silence; the fill starts at the first IDR and at `AUDIO_GAP_S`, stops
  at real audio, and never writes past the latest video PTS (§5.5).
- **The session decision (D5′):** `audio=on` for a matching 0x43 by the first IDR; `audio=silent` for a late or a
  different 0x43; the PMT is the same in both; a late matching 0x43 starts real audio.
- **`TsMuxer`:**
  - the PMT of a switch-on session always lists the audio PID, and that of a switch-off session never does;
  - the PID, stream type and PES id;
  - the CRCs;
  - an ffprobe of the output shows HEVC + AAC with the right rate and channels.
- **`Output`/`child_argv`:**
  - switch off: ~~byte for byte today's argv~~ *(rev 5, D18)* byte for byte the pinned list: today's plus
    `-analyzeduration 500000` before `-f mpegts` and `-muxdelay 0` before `-f rtsp`;
  - switch on: the maps, the encode, the `-ar`/`-ac` pin and the cap, *(rev 5)* and the same two options in the same
    places;
  - *(rev 5)* K2 is one line: both argvs take their input option from `ANALYZE` (D16).
- *(rev 5)* **The ledger's `published` record:** its keys are exactly `t`, `ev`, `dur`, `audio`, and `audio` equals
  the `published` line's status, `off`, `silent` and `on` each in a session that shows it, `silent` also when 0x43
  came after the first IDR (D21). `ezviz-ledger.sh` prints `audio_last=` and `audio_since=`; an older record without
  the field reads as `-`/`none`.
- *(rev 5)* **The gate's harness:** P2's bound is `SEGMENT_S + keyint + 8` s and P3b's 10 s (D15); in exec mode a
  run whose `published` lines all say `off` wants no audio, and a run with none still does (D22).
- *(rev 5)* **K1:** S3(b)'s timestamp count drops exactly the lines of D19's window; a self-check feeds it a few
  synthetic lines.
- *(rev 3, I1, m8)* **The switch-on argv runs.** The test builds a two-track TS (HEVC + ADTS AAC at the pinned pair),
  runs **the snap's own ffmpeg binary** (as `serve-ezviz.test.sh` does, not the runner's apt ffmpeg 8.0.1) with
  exactly the argv `child_argv` returns, pushing to a loopback go2rtc 1.9.14, and fails on a non-zero exit or when an
  ffprobe through go2rtc does not show `hevc` and `aac,<rate>,<ch>`. A byte-equality test alone would have pinned
  revision 2's `0.5s` in place. The pinned silent frame's decode test also runs with the snap's binary.
- **The helper with the fake camera through go2rtc 1.9.14:** S1-S3 below.
- Each test that matters is mutation-tested: break the rule and see the test fail. *(rev 3, m5)* The mutants, each
  of which must turn a test red:
  - the silence fill removed;
  - the interleave cap removed, or spelled `0.5s`;
  - the switch-off argv changed by one byte;
  - one ADTS header bit flipped (the differential test);
  - the anchor off by ~~one audio frame~~ *(rev 7a, controller ruling on S2m)* two audio frames, applied after the
    never-backwards floor so the whole session's audio moves by exactly that much (S2; one frame lands inside S2's
    100-ms bound, and the unit tests catch one frame; findings R9);
  - the backwards-PTS guard removed;
  - `NO_VIDEO_S` counting audio frames;
  - the PMT announcing audio with the switch off, or not announcing it in an `audio=silent` session;
  - the `-ar`/`-ac` pin removed;
  - *(rev 5)* `-muxdelay 0` removed (S3(b)'s count, with K1, must fail on the lines after the window);
  - *(rev 5)* ~~a 12-s input probe in place of K2 (`-analyzeduration 12000000`): every restart's outage passes 10 s, so
    S3(d) must fail on P3b and P2 (D15's bounds still catch a slow restart);~~ *(rev 6, I3)* a slow **restart**: a
    private helper copy that waits 12 s after `login_ok` when its ledger already holds a `published` record, so
    the first start is as fast as before and every restart's outage passes 10 s. S3(d) must FAIL, with P3b failed;
    P2 is information only, since a restart just after a segment starts leaves a gap of only the outage, about 13 s.
    (A 12-s input probe also slows the first start, and the Frigate-shaped consumer's 10-s read timeout then ends
    the run as INVALID: D15);
  - *(rev 6, m3)* a switch-on S3(d) run whose ` audio` argument is lost must fail S3(d)'s check (D22);
  - *(rev 5)* P3b's bound raised to 20 s, or P2's outage term dropped or raised to 12 s (the harness's unit tests);
  - *(rev 5)* the `published` record without `audio`, or with the current status instead of the status at the first
    IDR;
  - *(rev 5)* the harness wanting no audio when no `published` line was read (D22).
  - *(rev 8, D23)* the one-frame branch removed (cam2's shape and the ratchet test go red); the residual bound
    widened to a whole frame (the lost-frame test goes red); the residual not reset at an anchor.
  - *(rev 8, D24)* the test asserting that the two `chosen` lines agree, which GB's real lines fail.
  - *(rev 9, D26)* the window's anchor taken from the window's **first** frame (the start-lateness test and S2 with a
    late first frame go red); the snap restored in place of the drop; the window shortened to one frame. The S2m
    anchor mutant (two frames late) moves into the new anchor path, where it must still fail S2.
  - *(rev 9, D27)* `zero` not counted (the `pair` test goes red); `anchor_ms` always 0.

## 9. Acceptance steps

| Step | Text | Who |
|---|---|---|
| S1 | Agent: on the laptop, the fake camera with audio runs through the built helper and go2rtc 1.9.14. go2rtc's producer for `cam1` lists a video media and an `audio, recvonly` MPEG4-GENERIC media. A decoding consumer gets ≥ 250 video frames and ≥ 140 audio frames in 10 s (rev 3, m6), with 0 decode errors. The fake camera saw exactly 1 login | agent |
| S2 | Agent: lip-sync on the fake camera. The audio click and the white frame land within 100 ms of each other in the consumer's output, in the `AUDIO_CLOCK` mode ~~GB chose~~ *(rev 9, A6 I4: the build's, D24)*. *(rev 5)* Measured at two consumers: a fresh go2rtc consumer, and a recorded segment of the Frigate-shaped command with `preset-rtsp-generic`; with `-muxdelay 0` the second measured 25-32 ms (D17). *(rev 9, A6 I4, C1 (3))* **On both cameras' shapes and with both late first frames:** the fake camera gains committed options for cam2's step shape (the stand-in of findings GB2, later the repeat's `steps.top`), the 0.5-s hold, and a late first audio frame (the audio due before `t0 + late` held and sent in order); S2 reads 24 s (clicks at 4, 12 and 20 s) and runs cam1's shape and cam2's, each on time, with the first frame 255 ms (cam1's GB value) and 142 ms (cam2's) late, and cam2's with the hold; each run within 100 ms at both consumers, and the helper's end line `anchor_ms` ≤ 40 (D27) | agent |
| S3 | Agent: fail toward video on the fake camera, measured at **two consumers**: a fresh go2rtc consumer, and **Frigate's exact command shape**, one ffmpeg with the ~~`preset-rtsp-restream`~~ *(rev 5: `preset-rtsp-generic`, the input D14's mitigation gives a switch-on camera; findings R6)* input, a `preset-record-generic-audio-copy` segment output and `-r <fps> -f rawvideo` to a pipe, in the order `_get_ffmpeg_cmd` builds them, connected through every helper restart (rev 2, B2; rev 3, I2). (a) Switch on, but no 0x43 is sent: `published audio=silent`, the PMT and the codec go2rtc lists are the same as in an `audio=on` session, video as in W-23 S2. (b) Switch on, 0x43 sent, no audio frames for the first 20 s, then audio stops for 30 s mid-session: both consumers keep ≥ 20 fps with no video gap over 1 s, and the segments are complete; *(rev 5)* neither consumer logs a timestamp warning outside D19's 2-s start-up window *(rev 6, I6: except, until the plan has
found its cause, at most 1 backward step of at most one AAC frame at the Frigate-shaped consumer where real audio
hands over to the silence fill; D19)* *(rev 7, N1: ~~at most 1 backward step~~ the handover's shape instead: every
such line in the 39-43 s window, on the audio stream, each a step back of at most one AAC frame, at most 16 in all,
the fill's first burst; D19)*. (c) Malformed PT-104 packets and a 0x43 change are counted, and the video is unaffected. **(d) GATE (D14), before any hub step: the record output and the detect pipe of the Frigate-shaped ffmpeg survive N ≥ 3 helper restarts with audio on, including `on`→`silent`→`on`, with no muxer error, a segment at least every ~~12 s~~ *(rev 5, D15)* 20 s (10 s + the 2-s keyframe interval + 8 s for a restart's outage), no detect stall over *(rev 5, D15)* 10 s, and the detect pipe at ≥ 0.9 × its fps between restarts *(rev 6, m3: with the switch on, the verdict also names
`on -> silent -> on` in P0 and has an `ok` P4 line, D22)*. If it fails, the plan's D14 mitigations are tried; if none passes, the spec comes back to review.** (e) Switch off: the exec line and the PMT are exactly today's video-only ones, ~~and the argv~~ *(rev 5, D18)* and the argv is the pinned switch-off list, today's plus `-analyzeduration 500000` and `-muxdelay 0` in their places | agent |
| S4 | Agent: GB passed on both real cameras. Its output lines are in the findings file, with no payload. ~~`AUDIO_CLOCK` equals its `chosen:` line, and the fake camera's audio shape matches it~~ *(rev 8, D24, D25: the repeat GB passed D25's step rule on both cameras *(rev 9: with 0 re-bases, `zero` 0, the residual's drift at least 1 hour to ±512, and `start.anchor_ms` ≤ 40)*; `AUDIO_CLOCK` and `AUDIO_BITRATE` equal D4's rule and the bitrate maximum over both lines; the fake camera has both cameras' step shapes, cam2's from the repeat's `steps.top`)*; tests compare them, as for TIMESTAMP_MODE. *(rev 5, D16)* The K2 check (§7.1) ran on both cameras: at least 10 sessions each, switch on and off, every session passing §7.1's list, the session lines in the findings; or K2 was dropped and the laptop gate ran again without it. *(rev 9, D27, D28)* Every switch-on K2 session's `anchor_ms` (its end record's `aud`) is ≤ 40, and the session lines give the spread per camera; a session over 40 fails S4 (the switch stays off, D9) and the spec comes back, without dropping K2 *(rev 9 re-check r4, r2: the bound presumes `AUDIO_CLOCK = "arrival"` (D24); in `"shared"` mode `anchor_ms` is 0 by definition (D27) and the bound says nothing. A switch-on K2 session whose end record has no `aud` is unread, not a pass: it is re-run inside the go's one-retry login, or S4 fails)* | agent |
| S5 | Agent: the configure hook accepts `on`, `off` or unset for `ezviz.<name>.audio` and refuses anything else. The generator writes the audio argument only for cameras with `on`, keeps the ha-check prefix, and changes nothing else | agent |
| S6 | Agent: on the hub, after the deploy and before any switch: both cameras show `published audio=off` *(rev 5, D21: read in the ledger's `published` record through `ezviz-ledger.sh`, `audio_last=off`; the hub's go2rtc log does not carry the line)*, camera fps as before, 1 login each. *(rev 3, m4)* A 60-second `ffmpeg -f lavfi -i sine=r=16000:d=60 -c:a aac -b:a <AUDIO_BITRATE> -f null -` under `time` on the hub, with the snap's ffmpeg, bounds the encode cost the same day, at no camera login; (user + sys) / 60 s is reported as the per-camera fraction of one core *(rev 4, n2)*. Then, in this order: the record `output_args` **and** the retention set per Q4, **in one Frigate restart** (D10, rev 3, I5b); the switch turned on for both cameras; go2rtc restarted on purpose. After that: `published audio=on aac/<rate>/<ch>` *(rev 5: the ledger's `published` record says `audio` `on`, `ezviz-ledger.sh` `audio_last=on`)*; exactly 1 `login_ok` per camera for that restart; camera fps unchanged; Frigate's detect ffmpeg running | agent |
| S7 | Agent: recordings follow Q4. A new segment of each camera lists one AAC stream in an ffprobe (stream counts only; nothing played or kept). The kept segments follow the Q4 retention: for option 1, a 10-minute window with no motion and no review item leaves no segment in storage | agent |
| S8 | Him: in Frigate's live view of each camera, unmute. You hear the room, and it matches the picture. Clap in front of it: you should not notice the sound coming before or after the picture (S2 holds the fake camera to 100 ms; rev 3, m6) | his ears |
| S9 | Him: in Home Assistant, open each camera and unmute. You hear it. *(rev 3, I3)* Before his check, the agent records HA's `go2rtc:` configuration (present or absent, and its target: HA's own or our go2rtc) and the Frigate integration's WebRTC option (off on the hub on 2026-12-09), and which of §2.6's paths (a), (b) or (c) that gives | his ears |
| S10 | Agent: a 24-hour soak with sound on. W-23 S8's video and login bounds hold, except the recordings-coverage bound when Q4 drops 24/7 video. Per camera, `skew_ms` in the end lines stays within ±200 ms (rev 3, m6). *(rev 9, D28: read in the end records' `aud` through `ezviz-ledger.sh`, since the hub's go2rtc never shows the end line; and per session `anchor_ms` ≤ 40, `zero` 0, and the sessions' summed `rebases` and `windows` reported per hour, A6 C1 (5))* The CPU of the helper, its ffmpeg, go2rtc and Frigate's record ffmpeg is measured against the W-23 soak numbers and reported (§2.7). *(rev 5, D16)* **The K2 check again, on the hub:** every helper session of the soak, at least 10 per camera with the switch on (with go2rtc restarts on purpose, inside the deployed cap and named in his go, only if the soak's own sessions fall short), each with: its `published` record `audio=on` (D21); go2rtc's producer medias exactly H265 + MPEG4-GENERIC/<AUDIO_RATE>; an ffprobe through the hub's go2rtc showing hevc at the camera's size and fps and `aac` at `<AUDIO_RATE>`/`<AUDIO_CHANNELS>`; Frigate's `camera_fps` for the camera at least 0.9 × its fps (§7.1's decode bound, read from Frigate's own count instead of a second HEVC decode on the hub). The hub's helper ffmpeg keeps logging at error to `/dev/null`, so the hub part cannot see a "could not find codec parameters" line; the consumer-side checks stand in for it. The switch-off sessions on the hub are S6's, one per camera, checked the same way without audio. Any failure: K2 is dropped in a new build (D16) | agent |

## 10. Risks

- **R1. The audio is not what the library says**: not LC, not RFC 3640 on every packet, another rate, or encrypted.
  GB finds it before any helper code reaches the hub, and the spec comes back to review.
- **R2. A consumer's interleaving holds the video back.** D5′ keeps the track fed and the track set constant, D7
  caps the helper's own ffmpeg, and S3 measures both a fresh consumer and Frigate's exact command shape.
- **R3. Recorded conversations.** Frigate records sound by default (§2.5). D10's order (config before switch) and S7
  guard it, and the switch defaults off (D9). If Frigate's audio detection is ever turned on, "motion" retention also
  keeps segments that only have sound (§2.5). That needs its own decision then.
- **R4. Lip-sync drifts** if the camera's audio and video clocks drift apart in "arrival" mode. S10 measures
  `skew_ms` over 24 h. If it drifts past ±200 ms, a periodic re-anchor is the follow-up.
  *(rev 8)* GB's 3-minute skew medians moved 12 ms on cam1 and 0.2 ms on cam2. With D23, cam2's sound follows the
  frame count as cam1's does, so both drift only by the audio clock's own rate. Without D23, cam2 would also ratchet
  with arrival (D23's *Why*), which S10's `skew_ms` would show as a delay that only grows.
  *(rev 9)* If cam2's stamping clock and its sample clock disagree, D23's residual drifts and re-bases at ±512; each
  re-base then opens a D26 window (about 1 s of silence) and re-anchors, which acts as a periodic re-anchor at a 32-ms
  error. The repeat GB bounds how often (D25: at least 1 hour to ±512); S10 counts `rebases` and `windows` per hour.
- *(rev 9)* **R4b. The start lateness is larger, or more varied, on some sessions than the window can see** (C1).
  D26 anchors on the least-late frame of 1 s; a camera that sends everything late for longer than that, or whose
  audio is late against its video by a fixed amount, is not corrected (a fixed offset is the camera's own and no
  arrival rule can see it). `anchor_ms` (D27) bounds what the window can measure, in GB's repeat, in every K2 session
  and in S10; S8 (his ears) is the check for a fixed offset.
- **R5. HA plays without sound** on §2.6 path (c), the Frigate integration's WebRTC option (off on the hub today), or
  on path (b) if that go2rtc lacks ffmpeg with Opus. *(rev 3, I3)* Fallback: turn the integration's WebRTC option off
  (HA then plays HLS with AAC), or add an operator stream with `#audio=opus` in our go2rtc for that camera and accept
  its CPU while HA views. S9 records which path HA took; HLS is the
  fallback HA picks itself.
- **R6. The encode costs more on the hub than estimated.** S6 bounds it the same day (m4), S10 measures it, and
  approach A' is the fallback.
- **R7. Frigate's record output dies at a helper restart with audio on** (rev 3, I2). Measured by the spec reviewer in
  2 of 2 runs with audio, 0 of 1 without (§2.4). In Frigate, no segments until the watchdog restarts that ffmpeg after
  about 120 s, and on the hub that also restarts detection (D14). Gate S3(d) decides it before any hub step; the plan
  tries D14's mitigations against it; if none passes, the spec comes back to review. *(rev 5)* With
  `preset-rtsp-generic` the built helper's record output survived 5 of 5 restarts in 2 of 2 runs (findings R7);
  S3(d) with D15's bounds is still to run (D14).
- *(rev 5)* **R8. K2's short probe misreads a real camera** (D16; risks named in findings R8 A, none of them
  showable on the fake camera):
  - a slow or late first IDR after the login, or parameter sets that are not on the first IDR: 0.5 s of probing ends
    before the video's parameters are known ("could not find codec parameters", no video, or a wrong size);
  - the real cameras' audio timing: unknown until GB; the helper's silence from the first IDR makes late camera audio
    harmless on the fake;
  - a stream missing from what the probe saw: `-map 0:a?` then drops an audio stream that 0.5 s missed, which
    changes the track set (D5′) for that session;
  - wrong parameters from a short probe, such as the frame rate of a camera that varies it (night mode).
  - *(rev 8, the item's F2, findings R10)* a longer first record segment. On the fake camera, K2 makes the first
    segment longer than 12.0 s more often: 0 of 6 runs without K2, 2 of 6 with K2 video only, 5 of 6 with K2 and
    sound (median 13.0 s, longest 13.5 s). All are inside D15's 20 s. The K2 check's findings entry names it, and S10
    reads the hub's first segments after each restart.

  §7.1 checks each of these on both cameras before the deploy, S10 again in the soak; any failure drops K2 with one
  line, and D15's bounds already accept the slower start without it.

## 11. Open questions

**Q3 (answered, Q3.a1):** «Live and recorded sound on both cameras, but only when there are movement/detection?»
Live sound: both cameras, no condition. Recorded sound: both cameras, around movement or a detection. That leads to
Q4.

**Q4 (raised with him as the item's Q5; ANSWERED: option 1, «Only around movement and detections, with sound»): what
should recordings keep, now that sound goes into them?** Frigate writes each
camera's recording as one stream of 10-second segments and keeps or drops whole segments. It copies every kept
segment with all its tracks, and allows one recording input per camera (§2.5, from source). So **sound cannot be kept
only around movement while 24/7 video stays as it is today** (the hub keeps continuous video for 1 day), not without
something new outside Frigate's recorder. Options:

1. **Recordings only around movement and detections, all with sound (recommended).**
   - Settings: `record.continuous.days: 0`, `record.motion.days: 1`, alerts and detections as today, and
     `audio-copy` on both cameras.
   - This is exactly "sound only when there is movement", with Frigate's own rules and no code.
   - Cost: the quiet 24/7 video goes. Frigate's "motion" is any pixel change it sees (light, rain, trees), so more
     gets kept than "a person moved", but nothing from a still scene.
2. **Recordings only around detections (a person or another tracked object), all with sound.**
   - Settings: `continuous.days: 0`, `motion.days: 0`, alerts and detections as today, with their pre- and
     post-capture.
   - Strictest for privacy and smallest on disk.
   - Cost: no 24/7 video, and nothing for motion without a detection.
3. **Keep 24/7 video for 1 day, with sound in all of it.**
   - Settings: today's retention plus `audio-copy`.
   - No code.
   - Cost: it does not meet "only when movement": a whole day of sound is kept.
4. **24/7 video without sound, plus sound only around movement: a new "audio scrubber" outside Frigate.**
   - It would be its own wish: a snap timer that reads Frigate's database, finds segments with no motion and no
     overlapping review item, and rewrites them without the audio track (`ffmpeg -c copy -an`, an atomic rename).
   - Cost on the Pi:
     - about 1-2 % of one core on average [UNVERIFIED estimate];
     - **twice the disk writes** for the quiet hours: about 2-3 GB a day per camera rewritten at the cameras' video
       bitrate [UNVERIFIED estimate];
     - the sound of quiet periods still sits on disk for a few minutes before it is scrubbed;
     - it depends on Frigate's database layout, so a Frigate upgrade can break it.
   - A second Frigate camera per physical camera (sound-only, recorded around motion) is not an option: Frigate
     requires a detect input per camera, which means a second full HEVC decode per camera on the Pi, the hub's
     largest single CPU cost.

Whatever he picks is configuration for options 1-3 (D10, §5.8). Option 4 adds a wish; the helper is the same in
every case.

## 12. Out of scope

Two-way audio and the speaker (W-26). Frigate audio detection and its HA entities: a later wish if wanted, with R3's
note. An Opus stream in our go2rtc (D8). Any change to the login budget, the ledger, the locks, the preload or its
re-arm *(rev 5: the ledger gets no new record; its `published` record gains the `audio` field, D21)*. The library
itself. The audio scrubber of Q4 option 4: its own wish if he picks it. *(rev 5)* Today's video-only restart outage
for cameras whose Frigate input stays `preset-rtsp-restream`: that input fails S3(d) even video only (findings R6,
R7's data run), and it is the follow-up the plan's Task 11 data run is kept for.

## 13. What I could not verify

- The codec facts of PT 104 on the real cameras (D2, D3), the clock relation (D4), the 0x43 length and the 0x4000
  extension. These need GB.
- How Frigate's record ffmpeg behaves, as a long-lived consumer, across helper restarts with audio on (R7, S3(d))
  *(rev 4, n4)*. This needs S3.
- Which player the hub's HA uses (S9), and the CPU figures of §2.7 on the hub (S10).
- The hub's live `config.yml`, including its record `output_args` and retention. This is read on the hub at S6, with
  his go.
- *(rev 3)* Why the record output dies at a helper restart with audio on (R7), and whether any D14 mitigation stops
  it. This needs S3(d), in the plan.
- *(rev 3)* The first PT-104 body's `00 10` and 280 bytes: relayed from the card, not recorded (I5a). GB records it.
- *(rev 5)* Whether K2's 0.5-s probe reads the real cameras right (Risk R8). This needs §7.1, then S10.
- *(rev 5)* Why the first segment ran 13.0 s in 3 of 4 gate runs with K2 (D16). The plan measures the video-only
  baseline without K2 before the final review. *(rev 6: its length, three sets of 6, D16's rule.)*
- *(rev 6, I1)* W-33's merge into this branch; the K2 check's cost of about 25 minutes is the reviewer's reading of
  W-33's code, not a run. *(rev 7, n5: now partly measured. On the reviewer's merged copy, 3 sessions took 2 min 28 s
  at `SPACING_S` 60 (fake camera, instant login), so 10 sessions take about 9-10 min per camera. GB's part and the
  hub are not measured.)*
- *(rev 5)* Whether S3(d) passes with D15's bounds: the measured numbers lie inside them, but no gate run has used
  them yet (plan Task 11). *(rev 6: the re-review's one run passed, P2 13.0 s, largest stall 3.0 s; the build's own
  run is still to come.)*
- *(rev 6, I6)* The cause of the 2-tick backward step at the real-to-silence handover, and whether it repeats (1 run).
  *(rev 7, N1: it repeats, as a burst: 1, 0 and 4 lines in 3 `generic` runs, 0 in 1 `restream` run; the cause is
  still the plan's Task 13 Part C.)*
- *(rev 6, m1)* The helper's restart outage on the hub, with and without K2 (D15's 8 s are the laptop's).
- *(rev 5)* Where the 65-ms arrival jitter with the switch on comes from, and what it does to Frigate's own motion
  detection (D20: measured on a Frigate-shaped detect pipe, not on Frigate).
- *(rev 5)* Every rev 5 number is from loopback runs with the fake camera on the laptop's amd64 build; none is from
  the hub or a real camera.
- *(rev 8)* **cam2's individual step values.** The mean of 1024 per frame is shown (findings GB2 a). The 10-ms
  stamping tick (steps 960 and 1120) is the most likely reading, not a measurement. It is the only shape tried that
  gives 0 steps within ±1 ms of 1024. cam2's video steps also had p99_dev 0, against cam1's 2, as a coarse tick
  would give. GB's single exact-1024 step is not explained by it. A shape in which two frames share a timestamp
  also fits the skew, less well (GB2 a), and D23 does not take it. The repeat GB (D25) records the values.
- *(rev 8)* **How late arrival gets on the hub.** The ratchet (D23) is shown with a simulated hold and a fake camera
  that holds its stream for 0.5 s on loopback. How often, and for how long, real arrival is late over an hour on the
  hub is not measured. GB's `jitter` count shows only that cam1's arrival was more than 32 ms off on 26 % of frames
  in 3 minutes.
- *(rev 8)* D24's 64 kbit/s on cam1: S2 and the K2 check run at it on the laptop, and S6 measures the hub's encode
  at it. Whether a listener hears a difference from 32 kbit/s is not checked, and is not a requirement.
- *(rev 9)* **Whether every session starts late, and by how much.** GB's 255 ms (cam1) and 142 ms (cam2) are one
  session each; for cam2 the 142 ms is the lateness of the probe's first frame, which the helper would have dropped
  (it came 1 ms before the first IDR), so it approximates the helper's anchor frame [UNVERIFIED for that frame]. The
  repeat's `start.first_ms` and `anchor_ms` (1 session per camera) and the 5 switch-on K2 sessions' `anchor_ms` per
  camera measure it: 6 sessions per camera before the deploy, then every session of S10.
- *(rev 9)* **D26 on real arrival.** The window is shown in simulation and end to end on the fake camera with the
  late first frames modelled as A6's `RV8_FIRST_LATE` (a burst at `t0 + late`). How the real cameras deliver their
  first second is not known beyond GB's two numbers.
- *(rev 9)* **The rounding alternative to D23, if the residual drifts.** PTS = the anchor + 5760 × round((stamp −
  first stamp) / 1024): the stamps hold the sync, and a drift shows as an occasional step of 0 frames (a drop) or
  2 frames (a 64-ms hole). Not prototyped; only if the repeat's ~~`resid_med`~~ `d23.to512_h` *(plan review M11)* shows
  a drift under 1 hour to ±512.

## 14. Builder check (rev 2)

*(rev 3: D5 below is now D5′, which goes further: every switch-on session announces audio; see §16.)*

A fresh reviewer read revision 1 cold (2026-12-09) and asked five things. All are settled here without him:
- **B1.** Would audio be "seen by the first IDR"? Not reliably: no PT-104 body was among the first 20 (§2.2). D5 now
  decides on 0x43 alone and fills with silence until the first frame. GB records the arrival order.
- **B2.** Does "fail toward video" cover long-lived consumers such as Frigate's record ffmpeg? Yes (§1 anti-goals).
  D5 keeps the track fed, and S3 measures a long-lived segment consumer across helper restarts.
- **B3.** Can ffmpeg stream-copy the ADTS track into RTSP? No: proven by run R1. D13 re-encodes; approach A' is held
  back.
- **B4.** Is the switch-off argv exactly today's? Yes (§5.4). Every switch-on session uses the new argv, because the
  child starts before the audio decision. *(rev 5: no longer for the argv; D18 adds K2 and `-muxdelay 0` to the
  switch-off argv. The exec line and the PMT still are today's.)*
- **B5.** The fake camera's 6-byte 0x43 would be ignored by the library. GB records the real length, and the fake
  copies it (D12).

## 15. Rollback (rev 3, I4)

In this order. Each step stands on its own; stop at the step that gives what is wanted.

1. **Live sound off:** `sudo snap set frigate ezviz.<name>.audio=off` per camera, then a go2rtc restart on purpose
   (`sudo snap restart frigate.go2rtc`): **1 login per camera**. The helper's ~~argv and~~ PMT and exec line are then
   byte for byte the video-only ones, *(rev 5, D18)* and its argv is the switch-off list: today's plus K2 and
   `-muxdelay 0` (§5.4, S3(e)). *(rev 6, m2)* This step keeps K2. If K2 is the suspect, step 5 (K2 off) or step 4 (a
   snap revert) is the path.
2. **Recorded sound off:** `cameras.<cam>.ffmpeg.output_args.record: preset-record-generic` in Frigate's `config.yml`,
   then a Frigate restart. New segments have no sound. Segments already kept with sound stay until retention removes
   them, or until they are deleted by hand.
3. **Retention back:** `record.continuous.days` as before (1 on the hub), `record.motion.days` as before, in the same
   Frigate restart as step 2 if both are wanted. **One-way:** the quiet footage that Q4 option 1 already dropped does
   not come back; 24/7 video starts again from the restart.
4. **Code:** `sudo snap revert frigate` is safe with the key set: the older configure hook and generator ignore
   `ezviz.<name>.audio` (the hook only runs `unlatch` on `ezviz.*`, and `unlatch.run` ignores other sub-keys; spec
   review finding 3). It costs the go2rtc restart a revert brings: 1 login per camera. *(rev 5)* The older helper
   ignores the `audio` field in the ledger's `published` records (D21), and its own records simply lack it.
5. *(rev 5, D16)* **K2 off, keeping everything else:** `ANALYZE = []` in `spike/ezviz/ezviz_source/output.py` (one
   line; `test_argv_rtp`, `test_argv_rtp_audio` and `test_k2_is_one_line` change with it), the laptop gate S3(d) run
   again with D15's bounds unchanged, then a new build and his deploy: the go2rtc restart the refresh brings costs 1
   login per camera. Helper restarts then take about 6 s again, which D15 accepts. This is the step for a K2 failure
   found after the deploy (S10); before the deploy, §7.1's failure drops K2 in the build itself.

## 16. Spec review of faaa26d and what revision 3 did (rev 3)

Review: `docs/superpowers/reviews/2026-12-09-w25-spec-review.md` on branch `review/w25-spec` (1d95961), the item's
A1. Verdict: revise. Revision 3 takes all of it:

- **I1** (the interleave option spelled `0.5s`): `500000` everywhere; the §8 argv run test with the snap's binary; D7
  notes the slip. Reproduced on the laptop: `docs/w25-findings.md` R5.
- **I2** (a session without audio leaves Frigate on a dead track; the record output dies at a restart with audio):
  D5′ (a constant track set, `audio=silent`), D13′ (`-ar`/`-ac` pinned), `audio=absent` gone, R7, D14 with gate
  S3(d) on Frigate's exact detect+record command, the plan's mitigation order, and back to review if none passes.
  Frigate's watchdog threshold read from source (`frigate/video/ffmpeg.py:176`).
- **I3** (HA's paths): §2.6 rewritten with (a) HLS as the snap's default, (b) and (c); D8 names (b) and (c); S9
  records the configuration; R5 gives the fallback. The controller's check that the integration's WebRTC option is
  off on the hub is recorded.
- **I4** (no rollback): §15; D9's wording on what starts go2rtc.
- **I5** (a [VERIFIED: run] fact without a record): the first-packet byte and size are tagged relayed, and D2 rests
  on the rate and GB; S6 applies the retention change in the same Frigate restart as the record args.
- **Minor, taken:** m1 (GB: one attempt per camera per go, stop at the first AUTH answer, lockout named), m2 (GB
  counts 0x43-before-IDR), m3 (arrival-corrected D4 rule), m4 (a hub encode measurement at S6), m5 (named mutants),
  m6 (S1 ≥ 140 frames; S8 and S10 tightened to the 100-200 ms that lip-sync needs), m7 (§2.2 wording, the WebRTC
  MIME-map citation with G722), m8 (the argv and silent-frame tests use the snap's ffmpeg).
- **Minor, skipped:** none.

## 17. Spec review of 38b10ce (A6) and what revision 9 did (rev 9)

Review: `docs/superpowers/reviews/2026-12-11-w25-spec8-review.md` on `review/w25-spec8` (51e51bc), slot 13. Verdict:
REVISE. Each finding was checked against its source before it was taken:
- **C1 (blocker), taken.** The identity shared − arrival = skew720 / 720000 s follows from `probe.py`'s skew720
  (`45·ts − 8·v` wrapped, minus `720000·(t − t_v)`) and `audio.py`'s two anchors (`vpts + d/8`, `vpts + (now −
  t_v)·90000`); the two values are GB's lines (findings "GB."). The inheritance was reproduced with the built
  `AudioTrack` (GB2 d: 111/226 ms in my arrival model, A6's 162/290 ms in its own). Revision 9: D26 (constraint 2),
  S2's late-first-frame runs with a committed fake-camera option (3), `start` in the repeat and `anchor_ms` in every
  switch-on K2 session through D28 (4), S10 through D28 (5), and §5.2, D24's *Why*, R4b and §13 (1).
  - **Where revision 9 differs:** constraint 2's direction anchors each frame against the **latest** picture. D26
    takes the least-late picture of the window as well: the latest picture's own lateness otherwise enters the
    anchor (19.9 ms against 0.4 ms with 40 ms of jitter, GB2 d). Constraint 4 asked for the K2 sessions to report the
    lateness; K2's go2rtc writes its log to `/dev/null`, so they report it through the end record (D28), not the end
    line. Constraint 4's "10 sessions per camera" is 5 with sound on, since `anchor_ms` needs sound.
- **I1, taken.** `AudioClock.pts` returns the same position for a step of 0 (`audio.py`), and `AudioTrack` drops the
  frame as `late`. `zero` is counted (D27) and must be 0 in the repeat (§7); a §8 test fails `pair`.
- **I2, taken.** 0 re-bases in the repeat, and the residual's drift extrapolated to ±512 must take at least 1 hour
  (§7 gives the reason). With D26 a re-base no longer ratchets: it opens a window, so its cost is about 1 s of
  silence, not a lasting offset; that sets the 1-hour bound.
- **I3, taken.** D27's counters on the end line, and D28 to read them on the hub.
- **I4, taken.** S2's row (§9).
- **n1, taken** (§5.2: the residual is against the written position). **n2, taken** (§7: W-33's ceiling).
- **s1-s3, taken** (§7). s1: cam2 still runs after a failed cam1 repeat, unless a login fails.
- **The findings' "jitter 0" reading**, corrected in `docs/w25-findings.md` "GB." (A6 §1).
- **Found while doing this, not in A6:** revision 8's S10 `skew_ms` bound had nothing to read on the hub (the end line
  never reaches the hub's log, §2.4); D28 gives it the end record.
- **What the build changes on top of A6's list** (§3 of A6, which stays right for D23 and D24): `audio.py` D26 and
  D27; `constants.py` `AUDIO_ANCHOR_S`; `main.py` the end line and `aud` (D28); `ledger`'s readers unchanged (they
  ignore the key); `ezviz-ledger.sh` the summary; `k2_check.py` the `aud` read; `probe.py` `start` and the `d23`
  additions; `fakecam.py` the late-first-frame option; `serve-ezviz-audio.test.sh` S2's runs; `test_audio.py` the
  tests of §8.

**Plan review of 2c458f1** (the controller's, `docs/superpowers/reviews/2026-12-11-w25-plan9-review.md` on
`review/w25-plan9` at f702bf5): two of its findings were spec text, recorded here with no design change.
- **M4.** §5.2's floor read "at or before the last PTS written"; the code, revision 7's and revision 9's, drops a
  frame less than one frame after it. The text now says what the code does, and a §8 test pins it.
- **M11.** §7's drift rule read "`resid_med` last − first, extrapolated"; re-check r1 made the judged number the
  least-squares slope over all frames (`d23.to512_h`). §7 and §13 now name `to512_h`; `resid_med` stays a recorded
  field.
