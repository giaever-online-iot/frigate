# W-25 Spec: the hub cameras carry their sound too (live view and recordings)

**Classification: bounded.** One component changes: the W-23 helper (`spike/ezviz/ezviz_source`) gets a second
route for the audio payload, an audio clock and an audio track in the MPEG-TS it already writes, and its ffmpeg child
re-encodes that track to AAC. The go2rtc generator and the configure hook get one per-camera switch. Frigate's
per-camera recording settings decide where sound is kept. There is no new service, no new port, no change to go2rtc's
or Frigate's code, and no change to the login budget, the locks or the ledger.

**Status:** for his approval, 2026-12-09, **revision 4**. Revision 4 takes the scoped re-review of `f53a8ee` (the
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
  ffmpeg -f mpegts -i pipe:0 -map 0:v -map 0:a? -c:v copy -c:a aac -b:a <R> -ar 16000 -ac 1
         -max_interleave_delta 500000 -f rtsp ─▶ go2rtc                                    (rev 3, I1, I2)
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
- Anything else re-bases with continuity, as `RtpClock` does for video. Each re-base is counted as `audio_rebases`.

The **anchor** is where the audio track starts relative to the video. The constant `AUDIO_CLOCK` chooses it; gate GB
sets that constant, the way gate GA set `TIMESTAMP_MODE`:
- **`"shared"`**: the camera's audio and video RTP timestamps share an epoch. The first audio frame's PTS is the video
  clock's value at that epoch, computed from `45·a − 8·v` against the most recent video picture (the library's
  `shared_rtp_clock_offsets` arithmetic). Lip-sync is then whatever the camera itself stamped.
- **`"arrival"`**: no shared epoch. The first audio frame's PTS is the PTS of the last access unit written plus the
  monotonic time since it was written. Lip-sync is then right to within the camera's send skew, a few tens of ms.

The audio re-anchors by the same rule after any video or audio re-base, and after a silence fill (§5.5). The audio
never gets a PTS at or before the last audio PTS written: a frame that would is dropped and counted as `late`.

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
  least that and at most 64 kbit/s.
- **Switch off:** the argv is **byte for byte today's**, `-c copy -an` (rev 2, B4).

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
- when real audio returns, it re-anchors (§5.2).

So the audio track never stops while a switch-on session runs, for any consumer downstream (rev 2, B2;
§2.4 R4). The silent frame is generated once with ffmpeg (`anullsrc` encoded AAC-LC) for the pinned
`AUDIO_RATE`/`AUDIO_CHANNELS` and kept as bytes; a test decodes it as silence. Only that one pair is needed now
(rev 3).

**What a constant track set does not settle.** go2rtc keeps a long-lived consumer across helper sessions (§2.4), and
the spec reviewer measured Frigate's record output dying at a helper restart with audio on (2 of 2 runs), but not
without audio (0 of 1). That is R7. Gate S3(d) decides it before any hub step (D14).

The W-27 watchdogs look at video only. `NO_VIDEO_S` counts access units, never audio frames or silence, so sound
cannot hide a video stall.

### 5.6 What the helper says

- The `published` line names the session's sound:
  - `published audio=on aac/16000/1`;
  - `audio=silent aac/16000/1` when the switch is on but 0x43 is late or names another pair (§5.5);
  - `audio=off` when the switch is off, and only then (rev 3, I2: `audio=absent` is gone).
- The end line adds counters when audio was on: `frames`, `silent`, `gaps`, `drops` by reason, `rebases`, and
  `skew_ms` (the last audio PTS minus the last video PTS).
- No audio bytes, ever.
- The ledger's records do not change: the ledger is the login budget's record (W-23 D3).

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
  - Either way, the audio advances by its own RTP steps (§5.2).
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
    going live are separate steps, with D10's order between them.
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
- an RTP step histogram in samples;
- `45·a − 8·v` at the first picture and at the end;
- the arrival times named above.

It frames the AUs as ADTS and pipes them into `ffmpeg -f aac -i pipe:0 -f null -`, counting decode errors and the
decoded duration. It writes no payload byte, and no address or id (D11). It prints one output line, as GA did.

**Where and when:**
- After the stability run ends (10 Dec 03:37 CET).
- With `frigate.go2rtc` stopped on the hub, so the helper does not hold the camera while the probe logs in (as for
  W-23's make-config ezviz step).
- From the laptop: cam1, then cam2, 3 minutes each. Then `frigate.go2rtc` is started again.
- **Logins: 2 per camera**, the probe's and go2rtc's restart, inside the 3-an-hour cap.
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
- steps are 1024 samples (±1 ms), apart from any counted re-base;
- ffmpeg decodes with 0 errors, and the decoded duration is within 1 % of the session.

**If it fails:** stop. The spec comes back to review with what GB found.

## 8. Tests (laptop; CI for the ones without a snap file)

- **`aac.py`:**
  - the shapes of §5.1 and each reject reason;
  - the ADTS bytes equal the library's `_aac_adts_header` for the same input. This is a differential test against
    the pinned wheel, as W-23 Task 9 did for video;
  - the 0x43 mutation rule.
- **The audio clock:** steps, jitter, re-base continuity, both anchors, never backwards, the re-anchor after a silence
  fill (§5.2).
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
  - switch off: byte for byte today's argv;
  - switch on: the maps, the encode, the `-ar`/`-ac` pin and the cap.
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
  - the anchor off by one audio frame (S2);
  - the backwards-PTS guard removed;
  - `NO_VIDEO_S` counting audio frames;
  - the PMT announcing audio with the switch off, or not announcing it in an `audio=silent` session;
  - the `-ar`/`-ac` pin removed.

## 9. Acceptance steps

| Step | Text | Who |
|---|---|---|
| S1 | Agent: on the laptop, the fake camera with audio runs through the built helper and go2rtc 1.9.14. go2rtc's producer for `cam1` lists a video media and an `audio, recvonly` MPEG4-GENERIC media. A decoding consumer gets ≥ 250 video frames and ≥ 140 audio frames in 10 s (rev 3, m6), with 0 decode errors. The fake camera saw exactly 1 login | agent |
| S2 | Agent: lip-sync on the fake camera. The audio click and the white frame land within 100 ms of each other in the consumer's output, in the `AUDIO_CLOCK` mode GB chose | agent |
| S3 | Agent: fail toward video on the fake camera, measured at **two consumers**: a fresh go2rtc consumer, and **Frigate's exact command shape**, one ffmpeg with the `preset-rtsp-restream` input, a `preset-record-generic-audio-copy` segment output and `-r <fps> -f rawvideo` to a pipe, in the order `_get_ffmpeg_cmd` builds them, connected through every helper restart (rev 2, B2; rev 3, I2). (a) Switch on, but no 0x43 is sent: `published audio=silent`, the PMT and the codec go2rtc lists are the same as in an `audio=on` session, video as in W-23 S2. (b) Switch on, 0x43 sent, no audio frames for the first 20 s, then audio stops for 30 s mid-session: both consumers keep ≥ 20 fps with no video gap over 1 s, and the segments are complete. (c) Malformed PT-104 packets and a 0x43 change are counted, and the video is unaffected. **(d) GATE (D14), before any hub step: the record output and the detect pipe of the Frigate-shaped ffmpeg survive N ≥ 3 helper restarts with audio on, including `on`→`silent`→`on`, with no muxer error, a segment at least every 12 s, and the detect pipe at ≥ 0.9 × its fps between restarts. If it fails, the plan's D14 mitigations are tried; if none passes, the spec comes back to review.** (e) Switch off: the exec line, the argv and the PMT are exactly today's video-only ones | agent |
| S4 | Agent: GB passed on both real cameras. Its output lines are in the findings file, with no payload. `AUDIO_CLOCK` equals its `chosen:` line, and the fake camera's audio shape matches it; tests compare them, as for TIMESTAMP_MODE | agent |
| S5 | Agent: the configure hook accepts `on`, `off` or unset for `ezviz.<name>.audio` and refuses anything else. The generator writes the audio argument only for cameras with `on`, keeps the ha-check prefix, and changes nothing else | agent |
| S6 | Agent: on the hub, after the deploy and before any switch: both cameras show `published audio=off`, camera fps as before, 1 login each. *(rev 3, m4)* A 60-second `ffmpeg -f lavfi -i sine=r=16000:d=60 -c:a aac -b:a <AUDIO_BITRATE> -f null -` under `time` on the hub, with the snap's ffmpeg, bounds the encode cost the same day, at no camera login; (user + sys) / 60 s is reported as the per-camera fraction of one core *(rev 4, n2)*. Then, in this order: the record `output_args` **and** the retention set per Q4, **in one Frigate restart** (D10, rev 3, I5b); the switch turned on for both cameras; go2rtc restarted on purpose. After that: `published audio=on aac/<rate>/<ch>`; exactly 1 `login_ok` per camera for that restart; camera fps unchanged; Frigate's detect ffmpeg running | agent |
| S7 | Agent: recordings follow Q4. A new segment of each camera lists one AAC stream in an ffprobe (stream counts only; nothing played or kept). The kept segments follow the Q4 retention: for option 1, a 10-minute window with no motion and no review item leaves no segment in storage | agent |
| S8 | Him: in Frigate's live view of each camera, unmute. You hear the room, and it matches the picture. Clap in front of it: you should not notice the sound coming before or after the picture (S2 holds the fake camera to 100 ms; rev 3, m6) | his ears |
| S9 | Him: in Home Assistant, open each camera and unmute. You hear it. *(rev 3, I3)* Before his check, the agent records HA's `go2rtc:` configuration (present or absent, and its target: HA's own or our go2rtc) and the Frigate integration's WebRTC option (off on the hub on 2026-12-09), and which of §2.6's paths (a), (b) or (c) that gives | his ears |
| S10 | Agent: a 24-hour soak with sound on. W-23 S8's video and login bounds hold, except the recordings-coverage bound when Q4 drops 24/7 video. Per camera, `skew_ms` in the end lines stays within ±200 ms (rev 3, m6). The CPU of the helper, its ffmpeg, go2rtc and Frigate's record ffmpeg is measured against the W-23 soak numbers and reported (§2.7) | agent |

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
  tries D14's mitigations against it; if none passes, the spec comes back to review.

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
re-arm. The library itself. The audio scrubber of Q4 option 4: its own wish if he picks it.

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
  child starts before the audio decision.
- **B5.** The fake camera's 6-byte 0x43 would be ignored by the library. GB records the real length, and the fake
  copies it (D12).

## 15. Rollback (rev 3, I4)

In this order. Each step stands on its own; stop at the step that gives what is wanted.

1. **Live sound off:** `sudo snap set frigate ezviz.<name>.audio=off` per camera, then a go2rtc restart on purpose
   (`sudo snap restart frigate.go2rtc`): **1 login per camera**. The helper's argv and PMT are then byte for byte the
   video-only ones (§5.4, S3(e)).
2. **Recorded sound off:** `cameras.<cam>.ffmpeg.output_args.record: preset-record-generic` in Frigate's `config.yml`,
   then a Frigate restart. New segments have no sound. Segments already kept with sound stay until retention removes
   them, or until they are deleted by hand.
3. **Retention back:** `record.continuous.days` as before (1 on the hub), `record.motion.days` as before, in the same
   Frigate restart as step 2 if both are wanted. **One-way:** the quiet footage that Q4 option 1 already dropped does
   not come back; 24/7 video starts again from the restart.
4. **Code:** `sudo snap revert frigate` is safe with the key set: the older configure hook and generator ignore
   `ezviz.<name>.audio` (the hook only runs `unlatch` on `ezviz.*`, and `unlatch.run` ignores other sub-keys; spec
   review finding 3). It costs the go2rtc restart a revert brings: 1 login per camera.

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
