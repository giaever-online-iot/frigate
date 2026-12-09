# W-25 Spec: the hub cameras carry their sound too (live view and recordings)

**Classification: bounded.** One component changes: the W-23 helper (`spike/ezviz/ezviz_source`) gets a second
route for the audio payload, an audio clock and an audio track in the MPEG-TS it already writes. The go2rtc
generator and the configure hook get one per-camera switch. Frigate's per-camera recording arguments say whether
sound is recorded. There is no new service, no new port, no change to go2rtc's or Frigate's code, and no change to
the login budget, the locks or the ledger.

**Status:** draft for spec review, 2026-12-09. It builds on the W-23 design
(`docs/superpowers/specs/2026-11-16-hub-real-cameras-design.md`, "W-23 spec" below) and the W-27 stall design
(`docs/superpowers/specs/2026-12-06-hub-helper-stall-design.md`, "W-27 spec"). Their decisions stay as they are,
except W-23 D10 / OD4 (video only), which this spec replaces for the cameras that have the switch on (D9).

**Evidence tags.** [VERIFIED: source read] = read in the pinned source named next to it. [VERIFIED: run] = seen in a
run whose record is cited. [UNVERIFIED] = not proven; the gate or test that proves it is named. Library references
are pyEzvizApi **2.0.0** (the wheel the helper pins, `spike/ezviz/requirements.txt`), read from the installed wheel.
go2rtc references are **v1.9.14**, Frigate **v0.18.2**, Home Assistant core **2026.11.1**, the Frigate integration
**v5.15.6**, each read at that tag.

## 1. Why

His words (19 Nov, after the first real video from camera 1): «can we extend it to the audio and control packets?»
On 9 Dec both cameras play in Home Assistant through the Frigate integration, without sound, and he asked for this as
its own item. **His goal: sound in live view (Home Assistant and Frigate) and in recordings.**

**Success:** for a camera whose sound is switched on, Frigate's live view and Home Assistant's camera view play the
camera's sound in step with the picture, and recordings keep sound where he has chosen it. Nothing about the video
gets worse: the same logins, the same frame rate, the same recovery.

**Anti-goals** (a failure even if sound plays):
- sound that breaks or delays the video. Video is what detection and recording depend on, so the audio path must
  fail toward "video only", never toward "no video";
- recordings that capture conversations without his choice (privacy, D10, Q1);
- one more camera login, at any time, for the sound;
- camera ids, codes, addresses or names in the public repository.

**Non-goals:** two-way audio and the camera speaker (W-26). Frigate's audio detection (sound events such as speech
or barking): possible once sound flows, but a separate wish (§11). Anything carried by payload type 112: it holds
descriptors, not media (§2.2).

## 2. What exists today

### 2.1 The helper's pipeline (video only)

`ezviz-source <name> <rtsp output>` is go2rtc's `exec:` source for each camera (W-23 D2, D8). For each packet body the
library hands over (`camera.py`, `CameraSession.packets`), `annexb.Reassembler.push_ts` returns HEVC NAL units with
their RTP timestamp, `annexb.AccessUnits` groups them into access units, and `output.Output.write_au` muxes each one
into MPEG-TS (`mpegts.TsMuxer`, one HEVC PID `0x0100`, PTS = the camera's RTP clock through `RtpClock`) and writes it
into an ffmpeg child that pushes RTSP to go2rtc with `-f mpegts -i pipe:0 … -c copy -an -f rtsp` (`output.py`,
`child_argv`). Writing starts at the first IDR; "published" is first IDR + 5 s (W-23 D22). [VERIFIED: source read,
`origin/main` 05323ac]

Every non-video body is dropped at the route stage (`annexb.Reassembler.push_ts`, `drop = "route"`). On the real
camera those are exactly the PT 104 and PT 112 bodies (`docs/w23-findings.md` GA run 2: `drop` route 2942 = 2806 +
136). [VERIFIED: run, 19 Nov, counters only]

### 2.2 What the camera sends besides video

From the real 3-minute run (19 Nov, frozen 3a54aa1, `docs/w23-findings.md` §"GA run 2"; counters and header bytes
only, no media kept):
- **PT 104:** 2806 bodies in 180.2 s, **15.57 a second**. The first is 280 bytes and starts `00 10`. [VERIFIED: run]
- **PT 112:** 136 tiny bodies. The first two carry an empty payload and RTP header-extension TLVs `[0x40, 0x45, 0x41]`
  and `[0x42, 0x43]`. [VERIFIED: run]
- The 0x45 TLV announced only `{15: 0x24}` (HEVC on PT 15): **no 0x45 entry names PT 104.** [VERIFIED: run]

What that means, read against the library:
- **`00 10` is the RFC 3640 AU-headers-length field: 16 bits, one AU header.** The library's
  `_idmx_aac_access_unit` (`streaming/media/rtp.py:635-644`) accepts exactly this: the first two bytes equal 16, then
  one 16-bit AU header whose top 13 bits are the AU size and whose low 3 bits (the index) are 0, and the size must equal
  the rest of the payload. One AAC access unit per RTP packet. A 280-byte body fits: 276 bytes of AU, header `0x08A0`.
  [VERIFIED: source read; that the camera's every PT-104 packet has this shape is UNVERIFIED → gate GB]
- **15.57 packets a second is 16 000 / 1024 = 15.625**: AAC at 16 kHz, 1024 samples a frame
  (`IDMX_AAC_SAMPLES_PER_FRAME = 1024`, `rtp.py:28`). [UNVERIFIED: inference from the rate → GB]
- **TLV 0x43 is the library's AAC descriptor**: channels = (byte 4 & 1) + 1, sample rate = bytes 5-7 (22 bits)
  (`idmx_aac_descriptor`, `rtp.py:595-614`). The camera sends it in the second PT-112 packet. [VERIFIED: source read;
  the camera sends a 0x43 TLV: VERIFIED: run; its values: UNVERIFIED → GB]
- With no 0x45 route for audio, the library falls back to `DEFAULT_AAC_PAYLOAD_TYPES = {104}` (`rtp.py:26`;
  `codec_payload_types(..., fallback_payload_types=...)`, `local/payloads.py:180-192`). [VERIFIED: source read]
- PT 112 is `DEFAULT_METADATA_PAYLOAD_TYPES` (`rtp.py:27`): descriptors, no media. Nothing to carry. [VERIFIED: source
  read]
- W-15's orchestrator probe of the same cameras over RTSP (port 554, 2026-11-12) saw **H265 + AAC 16 kHz**
  (`2026-11-12-home-assistant-hookup-design.md` §2.7). A different route from the same camera, so it supports the
  inference without proving it for port 8000. [VERIFIED by orchestrator, relayed]

### 2.3 How the library handles that audio

- **On a clear local stream the library takes the audio as clear.** Its clear local paths pass
  `decrypt_audio=False` (`streaming/local/capture.py:461, 534, 725`); only its encrypted path, which has a media key,
  decrypts (`capture.py:185-191, 281-288`). [VERIFIED: source read] Our video is clear (the helper decrypts nothing and
  decodes with 0 errors, `docs/w23-findings.md` GA run 2), so the audio of the same session is expected clear too.
  [UNVERIFIED → GB: encrypted AAC would not decode]
- Clear AAC is accepted when the packet is on an AAC route, the 0x43 metadata is known, the AU framing above holds,
  and the ADTS frame fits 13 bits (`decrypt_idmx_aac_packets`, `rtp.py:680-770`, the `clear_routed_aac` branch).
  [VERIFIED: source read]
- It frames each AU as **ADTS with object type 2 (AAC-LC)**, the sample-rate index of the 0x43 rate and its channel
  count (`_aac_adts_header`, `rtp.py:658-677`; `IDMX_AAC_AUDIO_SPECIFIC_CONFIG_OBJECT_TYPE = 2`). The library takes
  LC as given; it does not read the object type from the stream. [VERIFIED: source read]
- Timestamps: steps of 1024 samples, with **±1 ms of jitter** allowed on local streams (`allow_timestamp_jitter=True`
  at `capture.py:462, 535`; `_aac_timestamp_delta_is_supported`, `rtp.py:773-781`). [VERIFIED: source read]
- **Audio and video clocks.** The library's default muxers start each track at zero on its own first frame
  ("Track origins are independently zero; no absolute RTCP alignment is inferred", `media/rtp_timing.py`
  `NativeRtpPsMuxer`). An opt-in "shared clock" mode treats the 16 kHz audio and the 90 kHz video timestamps as one
  epoch when `45·a − 8·v` (a 720 kHz grid) is within one second; the source calls this "observed native/TCP 90kHz
  video and 16kHz AAC" but "not authentication of a shared epoch" (`shared_rtp_clock_offsets`,
  `rtp_timing.py:142-166`). Whether our cameras share the epoch is [UNVERIFIED → GB].
- The library's own AV paths are batch paths: they collect packet lists and spawn their own ffmpeg
  (`_copy_idmx_audio_video_to_mpegts`, `local/session.py:3663`; `local/capture.py:450-540`). Not usable for a
  long-running stream (approach C, §4). [VERIFIED: source read]

### 2.4 go2rtc

- The helper's ffmpeg pushes RTSP to go2rtc; with an AAC track it announces MPEG4-GENERIC, which go2rtc parses as
  `CodecAAC` (`pkg/core/codec.go:266`, `"aac", "mpeg4-generic"`). [VERIFIED: source read; that the push is accepted
  with both tracks is UNVERIFIED → S1]
- **MSE (the mp4 consumer) carries AAC** (`pkg/mp4/consumer.go:44, 134`). **WebRTC does not**: its consumer offers
  Opus, PCMA, PCMU and PCM only (`pkg/webrtc/consumer.go:66`, `pkg/webrtc/helpers.go:87-123, 265-269`).
  [VERIFIED: source read]
- The preload consumer asks for video only (`preload: {<name>: "video"}`, re-arm `PUT …&video`, W-23 D2, D19). It
  only keeps the producer alive; other consumers still get every track. Nothing changes there. [VERIFIED: source read,
  W-23 spec D2/D19 citations]

### 2.5 Frigate 0.18.2

- **Recording keeps sound by default.** `RECORD_FFMPEG_OUTPUT_ARGS_DEFAULT = "preset-record-generic-audio-aac"`
  (`frigate/config/camera/ffmpeg.py:23`), which is `-c:v copy -c:a aac` (`frigate/ffmpeg_presets.py:456-471`).
  `preset-record-generic` has `-an` (`:441-455`); `preset-record-generic-audio-copy` copies the audio (`:472-485`).
  The hub's `config.yml` (written by `tests/hub/make-config.sh`, ezviz mode, then hand-edited for W-15 PD1) sets no
  record `output_args` [VERIFIED: source read of make-config.sh; the live hub file is UNVERIFIED]. **So the moment
  the helper sends sound, both cameras' recordings would get it, re-encoded**, unless the config says otherwise.
  This is why D10 orders the config change before the switch. [VERIFIED: source read]
- The restream input (`preset-rtsp-restream`) has no `-an` (`ffmpeg_presets.py:374-380`). The detect output is
  `-f rawvideo -pix_fmt yuv420p` to a pipe (`config/camera/ffmpeg.py:24-30`, `camera.py:271-280`); the rawvideo
  muxer has no audio codec, so ffmpeg maps no audio to it. [source VERIFIED; the ffmpeg mapping UNVERIFIED → S6]
- **Live view.** A camera is "restreamed" when its live stream name is a key of Frigate's `go2rtc.streams`
  (`web/src/hooks/use-camera-live-mode.ts:76-80`). The hub's config has an empty placeholder per camera for that
  (W-15 plan PD1). Frigate offers the speaker button when go2rtc's producer lists a media containing
  `"audio, recvonly"` (`web/src/utils/cameraUtil.ts:163-193`, `detectCameraAudioFeatures`). The UI prefers MSE, and the
  MSE player asks for `mp4a.40.2` (AAC-LC) (`MsePlayer.tsx:55`). A LAN browser reaches the hub's go2rtc through nginx
  with MSE (WebRTC listens on loopback, make-config.sh header). So **Frigate's live view needs no transcode for
  AAC**. [VERIFIED: source read; playing it is UNVERIFIED → S8]

### 2.6 Home Assistant

- The Frigate integration hands HA `rtsp://<frigate host>:8554/<stream>` (`custom_components/frigate/camera.py:251-257,
  259-291`). [VERIFIED: source read]
- **HA's own go2rtc already transcodes the sound for WebRTC**: for every camera it registers the RTSP source plus
  `ffmpeg:<camera>#audio=opus` (`homeassistant/components/go2rtc/__init__.py:452-462`). So HA's WebRTC player gets
  Opus made from our AAC, on HA's side, with nothing in our go2rtc. If HA has no go2rtc, it plays HLS, which carries
  AAC as is. [VERIFIED: source read; which of the two the hub's HA uses is UNVERIFIED (our HA snap's build files name no
  go2rtc) → S9]
- **So no `#audio=opus` and no second stream in our go2rtc** (D8). Its cost would land on the hub for nothing; HA
  already pays it once, and only while someone watches in HA.

### 2.7 Cost on the hub (estimates, measured in S10)

| Part | Extra work | Estimate [UNVERIFIED] |
|---|---|---|
| Helper (Python) | ~15.6 audio packets a second per camera beside ~60 video packets; a few header checks and one TS packet each | well under 1 % of a core |
| Helper's ffmpeg, go2rtc | copy and forward ~34 kbit/s | negligible |
| Frigate recording, sound kept, `audio-copy` (D10) | copy | negligible; ~0.37 GB a day per camera at ~34 kbit/s |
| Frigate recording with the default `audio-aac` | one AAC encoder per camera | ~1 % of a core per camera; bigger files |
| HA's Opus transcode | AAC decode + Opus encode, only while someone watches in HA | ~1-2 % of a core per viewed camera |

## 3. Goals, constraints

- **G1.** Live sound in Frigate (MSE) and HA (WebRTC through HA's Opus, or HLS) for each camera that has it on.
- **G2.** Recorded sound only where he chose it (Q1), per camera.
- **G3.** Video unchanged: no extra login, frame rate as before, the W-27 watchdogs and every T-END end as before.
- **C1.** Hub and cameras untouched until his go: a 24-hour stability run is on until 10 Dec 03:37 CET, and every
  camera login counts toward the helper's latch and the camera's lockout.
- **C2.** Public repository: test data only (synthetic tones, `cam1`/`cam2`), never real audio, ids or addresses.
- **C3.** Stdlib only in the helper, as today.

## 4. Approaches considered

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| **A** | **The helper adds an AAC track to the MPEG-TS it already writes** (a second PID), one ffmpeg, one RTSP push with two tracks | small change on top of reviewed code; one session, one login; audio and video share the ffmpeg child, so the audio must never stall it (D6, D7) | **recommended** |
| B | A second output for the sound (a second ffmpeg or a second go2rtc stream merged with the first) | go2rtc's `exec` gives one `{output}`; a second producer means a second helper and **a second login**, or a second pipe plus custom plumbing; go2rtc would then align two producers it cannot align | rejected: costs logins, no sync |
| C | Use the library's own AV remux (`_copy_idmx_audio_video_to_mpegts`, `NativeRtpPsMuxer`) | built for capture lists and its own ffmpeg; it would replace the reviewed W-23 reassembler and muxer | rejected |
| D | Stamp the sound by arrival (wall clock) in ffmpeg | the TS input carries the camera's PTS (TIMESTAMP_MODE "rtp", gate GA); one input cannot mix the two | rejected |

## 5. Design (approach A)

```
camera ──IDMX/RTP──▶ library ──bodies──▶ Reassembler (video, PT 96) ─▶ AccessUnits ─┐
                                    └──▶ AacRoute (PT 104 + TLV 0x43) ─▶ AudioClock ──┤
                                                                                     ▼
                                    TsMuxer: PAT/PMT [HEVC 0x0100 (+ ADTS 0x0101 when audio is on)]
                                                                                     ▼
                             ffmpeg -f mpegts -i pipe:0 -map 0:v -map 0:a? -c copy -f rtsp ─▶ go2rtc
```

### 5.1 The audio route

A new stdlib module (`aac.py`) reads the same bodies as `annexb` (it reuses `annexb`'s frame and RTP parsing, not a
copy of it). It accepts a body as audio only when all of these hold, following the library's clear-AAC rules (§2.3):
the RTP payload type is 104, or the payload type a 0x45 TLV names as AAC; a 0x43 TLV has given a supported sample rate
and 1 or 2 channels; the payload has the RFC 3640 shape (AU-headers-length 16, one AU, index 0, size equals the rest);
and the ADTS frame fits 13 bits. It frames the AU as ADTS (object type 2, the 0x43 rate and channels), exactly as
`_aac_adts_header` does. Anything else is counted by reason (`shape`, `nometa`, `size`) and dropped. A 0x43 that
changes after the first audio frame stops the audio for the rest of the session (the library raises "RTP audio profile
mutation after media began"), counted as `mutation`; the video goes on.

The library also checks a header extension with profile `0x4000` on audio packets (`_idmx_audio_extension_is_aac`,
`rtp.py:617-626`) but its clear path accepts packets without it once the 0x43 metadata is known. The helper does the
same; GB records whether the camera sends that extension, and the fake camera copies what GB finds.

### 5.2 The audio clock

Each audio frame gets a 90 kHz PTS. Between anchors, the audio PTS advances by its own RTP steps × 90000 / rate
(1024 samples at 16 kHz = 5760 ticks). A step is accepted when it is a whole number of frames within ±1 ms (the
library's local jitter rule) and at most `SOCKET_TIMEOUT_S` long; anything else re-bases with continuity, as
`RtpClock` does for video (counted as `audio_rebases`).

The **anchor** (where the audio track starts relative to the video) is chosen by the constant `AUDIO_CLOCK`, set by
gate GB the way `TIMESTAMP_MODE` was set by GA:
- `"shared"`: the camera's audio and video RTP timestamps share an epoch. The first audio frame's PTS is the video
  clock's value at that epoch, from `45·a − 8·v` against the most recent video picture (the library's
  `shared_rtp_clock_offsets` arithmetic). Lip-sync is then what the camera itself stamped.
- `"arrival"`: no shared epoch. The first audio frame's PTS is the PTS of the last access unit written plus the
  monotonic time since it was written. Lip-sync is then right to within the camera's send skew (a few tens of ms).

The audio re-anchors by the same rule after any video or audio re-base. The audio never gets a PTS earlier than the
last audio PTS written (a frame that would is dropped, counted as `late`).

### 5.3 The mux

`TsMuxer` gets a second elementary stream: PID `0x0101`, stream type `0x0F` (ADTS AAC), PES stream id `0xC0`, PTS
only, one ADTS frame per PES. The PCR stays on the video PID. The PMT lists the audio stream **only in a session where
audio is on** (D5). Audio PES are written in arrival order between access units, through the same non-blocking write
and the same `OUTPUT_STALL_S` deadline (W-27 D2). Audio frames before the first IDR are dropped, as video is.

### 5.4 The ffmpeg child

`child_argv` drops `-an` and maps `-map 0:v -map 0:a?` (the `?` keeps a video-only session valid). It caps
interleaving so a silent audio track cannot hold the video back: `-max_interleave_delta` at a value the plan's first
test picks (D7). Video-only sessions keep today's argument list except for the maps.

### 5.5 When a session has sound (fail toward video)

Audio is **on for a session** only if the camera's switch is on (D9) **and**, when the first IDR is written, the
0x43 metadata and at least one valid audio frame have been seen. Otherwise the session is video only, exactly as
today, and says so (`audio=absent`). The decision is made once, at the first IDR, because the PMT in front of that IDR
tells ffmpeg which tracks exist (D5). A camera that starts its sound late gets it at the next session; that costs no
login of its own.

During a session with sound, if no valid audio frame arrives for `AUDIO_GAP_S` (1 s) while video flows, the track is
kept alive as D7 says, and the gap is counted. The W-27 watchdogs look at video only: `NO_VIDEO_S` counts access
units, never audio frames, so sound cannot hide a video stall.

### 5.6 What the helper says

The `published` line names the session's sound: `published audio=on aac/16000/1`, `audio=off` (switch off) or
`audio=absent` (switch on, no usable sound by the first IDR). The end line adds counters when audio was on:
`frames`, `gaps`, `drops` by reason, `rebases`, and `skew_ms` (last audio PTS − last video PTS). No audio bytes, ever.
The ledger's records do not change (it is the login budget's record, W-23 D3).

### 5.7 The switch

`sudo snap set frigate ezviz.<name>.audio=on|off`; unset is off. The configure hook validates it (`on`, `off` or
unset; anything else fails the `snap set`) and prints that it takes effect at the next go2rtc start. `go2rtc-run`
reads the effective set and passes it to the generator, which writes the helper's exec line with one more argument
for a camera with sound on. The line keeps its prefix `exec:<SNAP>/bin/ezviz-source <name> ` (ha-check.sh matches
that prefix, `tests/hub/ha-check.sh:110`). `main` accepts that argument and nothing else new.

### 5.8 Frigate's config

For each camera, `cameras.<cam>.ffmpeg.output_args.record` is written explicitly:
`preset-record-generic` (no sound) or `preset-record-generic-audio-copy` (the camera's own AAC, not re-encoded). The
hub's `config.yml` gets this by hand on his go (a deploy step), and `tests/hub/make-config.sh` ezviz mode writes it too,
from a new `M7C_RECORD_AUDIO` list (default: none), so a later make-config run cannot silently turn recorded sound on
or off (the W-15 C6 lesson).

## 6. Decisions

- **D1. Carry the sound inside the helper's existing MPEG-TS (approach A).** *Why:* one session and one login per
  camera (W-23 D4), one clock domain, and the smallest change to reviewed code. B costs a login or two producers go2rtc
  cannot align; C replaces the reviewed reassembler; D cannot mix with the camera PTS (§4).
- **D2. Payload type 104 is AAC in RFC 3640 framing, made into ADTS exactly as the library does.** *Why:* the
  library is the only description of this protocol we have, and its clear local path already does this (§2.3); the
  real run's `00 10` and 15.6 a second fit it (§2.2). Stated as UNVERIFIED until GB passes.
- **D3. Sample rate and channels come from the 0x43 TLV at run time, never a constant.** *Why:* the library reads
  them there (`idmx_aac_descriptor`), the camera sends 0x43 (§2.2), and a hard-coded 16 kHz would make a firmware
  change silently wrong.
- **D4. `AUDIO_CLOCK` is "shared" or "arrival", chosen by gate GB from the real cameras.** *Why:* the library itself
  treats a shared epoch as an assertion to be proven, not a default (§2.3). Rule: "shared" if on both cameras
  `45·a − 8·v` at the first picture is within ±1 s and moves by at most 20 ms over the 3-minute run; "arrival"
  otherwise. Either way the audio advances by its own RTP steps (§5.2).
- **D5. A session's sound is decided once, at the first IDR; no usable sound by then means a video-only session.**
  *Why:* the PMT in front of the first IDR tells ffmpeg which tracks exist. An audio stream announced but never fed
  can leave ffmpeg without codec parameters and fail the RTSP push, taking the video with it [UNVERIFIED: ffmpeg
  behaviour → S3]. Deciding at the first IDR costs nothing: the first IDR came 0.63 s into the real session, by when
  about nine audio frames have arrived (§2.2).
- **D6. Audio never ends a session and never stalls the video.** Bad audio packets are counted and dropped; a 0x43
  change stops the audio for the session; audio writes share the stall deadline but no audio rule raises. *Why:* the
  first anti-goal; detection and recording need the video.
- **D7. A silent audio track must not delay the video: cap ffmpeg's interleaving, and keep the track fed during a
  gap only if the cap alone is not enough.** The plan's first task measures, with the fake camera, what happens to the
  video through go2rtc when the audio stops for 30 s mid-session: (a) with ffmpeg's default interleaving, (b) with
  `-max_interleave_delta` at 0.5 s. If (b) keeps the video's frame rate and adds no more than 0.5 s of delay, (b) is
  the design. If not, the helper writes a pinned silent AAC frame for the announced rate and channels every 1024
  samples of gap, from `AUDIO_GAP_S` until real audio returns. *Why:* ffmpeg's CLI buffers packets to interleave them,
  up to `max_interleave_delta` (10 s by default), so a dead audio track can hold every video packet back
  [UNVERIFIED: from ffmpeg's documented option, not run]. One flag is better than more helper code, if it is enough.
- **D8. No Opus transcode and no second stream in the snap's go2rtc.** *Why:* Frigate's live view uses MSE, which
  carries AAC (§2.5); HA's own go2rtc already adds `ffmpeg:<camera>#audio=opus` for its WebRTC player, or HA plays HLS
  with AAC (§2.6). A transcode in our go2rtc would cost hub CPU for no viewer. If a later viewer needs WebRTC straight
  from our go2rtc, an operator stream can add it without code.
- **D9. One switch per camera, `ezviz.<name>.audio`, default off; it takes effect at the next go2rtc start, which the
  owner does on purpose.** *Why:* default off makes the snap update itself change nothing (video only, as today), so
  the deploy and the privacy choice are separate steps. Per camera, because the choice may differ per camera (Q1). No
  automatic restart: a go2rtc restart costs one login per camera (W-23 §5), and the configure hook's restart logic for
  `rtsp.access` (W-16 D9) shows how much care an automatic one needs; a once-in-a-while switch does not justify it.
- **D10. Recorded sound is set per camera in Frigate's own config, explicitly, and before the camera's switch is
  turned on.** `preset-record-generic` for no sound, `preset-record-generic-audio-copy` for sound. *Why:* Frigate
  records sound by default (§2.5), so the order matters: config first, switch second. `audio-copy` keeps the camera's
  AAC as it is: no encoder per camera, smaller files than the default re-encode (§2.7). Live sound and recorded sound
  are then two separate, visible settings: the helper switch for live, Frigate's config for recordings. **Default pending his answer to Q3
  (§11): option 1, live sound on both cameras, recordings without sound on both.**
- **D11. The capture that proves D2-D4 (gate GB) keeps no sound.** It records header fields and counters only and
  decodes the frames to `null` to count errors; no payload byte is written anywhere. *Why:* the audio carries whatever
  is said near the camera; a test must not store it (C2, privacy).
- **D12. The fake camera gains an audio track made from a synthetic tone, in the shape GB finds.** It also emits a
  "click" in the audio at the same RTP instant as a white frame in the video, so a test can measure lip-sync. *Why:*
  W-23's fake camera found the PT-96 problem only after its shape followed the real camera (`--real-shape`,
  `docs/w23-findings.md`); the audio shape should follow GB the same way.

## 7. Gate GB: the audio capture (needs his go)

**What it proves:** D2 (RFC 3640 AAC on PT 104, clear, LC decodes), D3 (the 0x43 values), D4 (the clock mode), and whether
the audio packets carry the 0x4000 extension (§5.1).

**How:** the existing probe (`tests/ezviz/probe.py`, `probe-run.sh`) gains `PROBE_AUDIO=1`. It counts, for PT 104:
packets; the extension profile and TLV ids; the 0x43 rate and channels; AU-header shape good/bad by reason; AU size
min/median/max; RTP step histogram in samples; `45·a − 8·v` at the first picture and at the end. It frames the AUs as
ADTS and pipes them into `ffmpeg -f aac -i pipe:0 -f null -`, counting decode errors and the decoded duration. It
writes no payload byte and no address or id (D11). One output line, like GA's.

**Where and when:** after the stability run ends (10 Dec 03:37 CET), with `frigate.go2rtc` stopped on the hub (the
helper must not hold the camera while the probe logs in, as for W-23's make-config ezviz step), from the laptop, cam1
then cam2, 3 minutes each, then `frigate.go2rtc` started again. **Logins: 2 per camera** (the probe's and go2rtc's
restart), inside the 3-an-hour cap. Runs only on his go.

**Pass:** on both cameras every PT-104 packet has the RFC 3640 shape (bad = 0), 0x43 gives one rate and one channel
count, steps are 1024 samples (±1 ms) apart from any counted re-base, and ffmpeg decodes with 0 errors and a decoded
duration within 1 % of the session. **If it fails:** stop; the spec comes back to review with what GB found.

## 8. Tests (laptop; CI for the ones without a snap file)

- `aac.py`: the shapes of §5.1, each reject reason, ADTS bytes equal the library's `_aac_adts_header` for the same
  input (a differential test against the pinned wheel, as W-23 Task 9 did for video), the 0x43 mutation rule.
- The audio clock: steps, jitter, re-base continuity, both anchors, never backwards (§5.2).
- `TsMuxer`: PMT with and without audio, PID/stream type/PES id, CRCs, an ffprobe of the output shows HEVC + AAC
  with the right rate and channels.
- `Output`/`child_argv`: the new maps and the interleave cap; a video-only session's argv.
- Helper with the fake camera through go2rtc 1.9.14: S1-S5 below. Each test that matters is mutation-tested (break
  the rule, see the test fail).

## 9. Acceptance steps

| Step | Text | Who |
|---|---|---|
| S1 | Agent: on the laptop, the fake camera with audio through the built helper and go2rtc 1.9.14: go2rtc's producer for `cam1` lists a video and an `audio, recvonly` AAC media; a decoding consumer gets ≥ 250 video frames and ≥ 150 audio frames in 10 s with 0 decode errors; the fake camera saw exactly 1 login | agent |
| S2 | Agent: lip-sync on the fake camera: the audio click and the white frame land within 100 ms of each other in the consumer's output, in the `AUDIO_CLOCK` mode GB chose | agent |
| S3 | Agent: fail toward video on the fake camera: (a) switch on but no audio sent → `published audio=absent`, video as in W-23 S2; (b) audio stops for 30 s mid-session → video keeps ≥ 20 fps with no gap over 1 s at the consumer; (c) malformed PT-104 packets and a 0x43 change → counted, video unaffected; (d) switch off → the exec line, argv and PMT are exactly today's video-only ones | agent |
| S4 | Agent: GB passed on both real cameras (its output lines in the findings file, no payload) and `AUDIO_CLOCK` equals its `chosen:` line (a test compares them, as for TIMESTAMP_MODE) | agent |
| S5 | Agent: the configure hook accepts `on`/`off`/unset for `ezviz.<name>.audio` and refuses anything else; the generator writes the audio argument only for cameras with `on`, keeps the ha-check prefix, and changes nothing else | agent |
| S6 | Agent: on the hub, after the deploy and before any switch: both cameras `published audio=off`, camera fps as before, 1 login each; then (per Q1) the record `output_args` set, the switch turned on, go2rtc restarted on purpose: `published audio=on aac/<rate>/<ch>`, exactly 1 `login_ok` per camera for that restart, camera fps unchanged, Frigate's detect ffmpeg running | agent |
| S7 | Agent: recordings follow Q1: for a camera with recorded sound, an ffprobe of a new segment lists one AAC stream; for one without, it lists none (stream counts only, nothing played or kept) | agent |
| S8 | Him: in Frigate's live view of each camera with sound on, unmute: you hear the room, and it matches the picture (speak or clap in front of it: no more than about half a second apart) | his ears |
| S9 | Him: in Home Assistant, open each camera with sound on and unmute: you hear it. The agent notes whether HA played WebRTC (Opus through HA's go2rtc) or HLS | his ears |
| S10 | Agent: 24-hour soak with sound on: W-23 S8's video and login bounds hold; per camera `skew_ms` at the end lines stays within ±500 ms; CPU of the helper, go2rtc and Frigate's record ffmpeg measured against the W-23 soak numbers and reported (§2.7) | agent |

## 10. Risks

- **R1. The audio is not what the library says** (not LC, not RFC 3640 on every packet, another rate). GB finds it
  before any helper code reaches the hub; the spec comes back to review.
- **R2. ffmpeg's interleaving holds the video back** when the audio pauses. D7 measures it first and picks the cap or
  the silence fill; S3(b) proves it.
- **R3. Recorded conversations.** Recordings keep sound by default in Frigate (§2.5). D10's order (config before switch)
  and S7 guard it; the switch defaults off (D9).
- **R4. Lip-sync drifts** if the camera's audio and video clocks drift apart in "arrival" mode. S10 measures `skew_ms`
  over 24 h; if it drifts past ±500 ms, a periodic re-anchor is the follow-up.
- **R5. HA plays without sound** if HA's go2rtc lacks ffmpeg with Opus. S9 records which path HA took; HLS is the
  fallback HA picks itself.

## 11. Open question for him (asked on the item's Q&A as Q3)

**PENDING his answer to Q3. This spec is written with option 1 as the default; if he picks 2 or 3, only the
config values of D10, §5.8 and S6/S7 change, never the code.**

**Q1. Sound in recordings, per camera.** Recordings with sound capture conversations: his household's, visitors',
and anyone within the microphone's reach, possibly beyond the property. Live sound is heard only while someone watches
and unmutes; recorded sound is kept for the retention time.
1. **Live sound on both cameras; recordings without sound on both; turn recorded sound on later per camera if wanted
   (recommended).** Meets the live-view goal at once and keeps nothing said near the cameras until he decides it
   should be.
2. Live and recorded sound on both cameras.
3. Per camera: he names which cameras get live sound, and which of those also record it.

Whatever the answer, D9/D10 make it a config choice, not code: the build is the same.

## 12. Out of scope

Two-way audio and the speaker (W-26). Frigate audio detection and its HA entities (a later wish if wanted). An Opus
stream in our go2rtc (D8). Any change to the login budget, the ledger, the locks, the preload or its re-arm. The
library itself.

## 13. What I could not verify

- The codec facts of PT 104 on the real cameras (D2, D3), the clock relation (D4) and the 0x4000 extension: GB.
- ffmpeg's behaviour with an announced but unfed audio stream (D5) and with a pausing one (D7): S3 and the plan's
  first task.
- Which player the hub's HA uses (S9), and the CPU figures of §2.7 (S10).
- The hub's live `config.yml` (its record `output_args`): read on the hub at S6, with his go.
