# Home Assistant hookup — Frigate on the hub next to Home Assistant, entities over loopback MQTT + HTTP, no duplicate cameras, two-way audio verdict (W-15)

**Date:** 2026-11-12, **revised 2026-11-13 (rev 2: the hub is Frigate's home)** · **Class:** spike (research spec + operator runbook; no snap code change, no build) · **Branch:** `spec/home-assistant-hookup`
**Status:** draft for the maintainer's review. Nothing in the runbook is applied to the hub without his go at that moment. Every hub step is his, and every password is typed by him only.

The maintainer's questions (2026-11-12): are the cameras on a secure connection; can these two cameras do two-way audio in Home Assistant 2026.11; must the cameras be added both in Home Assistant and in Frigate to use the Frigate integration, or will that produce duplicates?

**What changed in rev 2.** The maintainer said that the Frigate to change is the snap that will run on the hub next to Home Assistant, not the one on his laptop (2026-11-13 01:45), and that it is installed on the hub once the arm64 PR is green (03:38) [relayed by the orchestrator]. The laptop is only a test bench from here on. So Home Assistant (HA, host networking) reaches Frigate over **loopback**, MQTT goes to the hub's broker over **loopback**, and live video stays on **loopback**. Rev 1's HTTPS/:8971/self-signed-certificate decisions (old D1–D3, D5, D7) are superseded; §11 lists what changed and why. The maintainer's decision 1 (Frigate gets its own broker login) is D4, unchanged. Decision 4 (2026-11-13: lock the broker down first under W-18, then turn MQTT on with Frigate's own login) is also D4: it fixes the order, which G2 already enforces.

Placeholders used throughout (the repo is public, so no addresses, device names or secrets appear): `<HUB_HOST>` (the hub as the LAN reaches it), `<LAN_CIDR>` (the home LAN), `<HUB_SSH>` (the maintainer's SSH target for the hub), `<MQTT_USER_FRIGATE>`/`<MQTT_PASSWORD_FRIGATE>` (Frigate's broker account), `<MQTT_USER_HA>`/`<MQTT_PASSWORD_HA>` (HA's broker account). These broker names match W-18. `<FRIGATE_HOST>` appears only in rev-1 evidence and means the laptop test bench. `<cam>` is a Frigate camera name and `<obj>` a tracked object label. Loopback addresses (`127.0.0.1`) are not secrets and appear literally.

Evidence tags: **[VERIFIED: how]** = checked by this spec's author, how is stated; **[VERIFIED by orchestrator]** = checked read-only on the hub by the orchestrator and relayed; **[UNVERIFIED]** = not checked, reason given.

---

## 1. Goal and exit

**Goal.** The Frigate snap runs on the hub. HA on the same hub shows both Frigate cameras and Frigate's detections as entities: a live camera, person occupancy, counts, the latest snapshot image and on/off switches. All of it comes in through the Frigate integration, which talks to Frigate on loopback port 5000. Frigate uses the hub's NanoMQ broker on loopback with its own login. No camera is added to HA a second time. Of Frigate's ports, only :8971 (Frigate login, TLS) is meant for people on the LAN, once W-18 opens it (D2, D12). The spec also gives an honest, evidence-based verdict on two-way audio with these two EZVIZ cameras.

**Exit (for the runbook once the maintainer says go).** Each check is visible from his phone:
1. In HA, MQTT "Listen to a topic" on `frigate/available` shows `online`.
2. HA › Devices shows one *Frigate* server device and exactly two Frigate camera devices.
3. `camera.<cam>` plays live in HA for both cameras (codec caveat: H5 note).
4. Walking in front of a camera turns `binary_sensor.<cam>_<obj>_occupancy` on and updates `image.<cam>_<obj>`.
5. Turning a Frigate switch off and on in HA (for example `switch.<cam>_detect`) is reflected in Frigate's own state (`frigate/<cam>/detect/state` in the MQTT listen page).

**Answers in one paragraph (details in §2–§6):**
- **Secure connection:** camera → Frigate is plain RTSP on the LAN (the cameras offer nothing else), so that leg is not encrypted. Everything after it stays on the hub: HA ↔ Frigate, HA ↔ broker and Frigate ↔ broker are loopback, so it never crosses the network. Frigate's own web UI for people is :8971 (HTTPS, Frigate login), opened to the LAN by W-18's firewall (D12).
- **Duplicates:** **no, do not add the cameras to HA separately.** The Frigate integration creates its own camera entities and pulls video from Frigate's restream, not from the cameras. If you also add them (EZVIZ or generic camera), you get a second device and a second camera entity for each physical camera. HA does not merge them.
- **Two-way audio:** **not possible with these cameras by any local route we can find.** Neither camera advertises an RTSP/ONVIF back-channel, the ISAPI talk port is closed, and no open-source client speaks EZVIZ's own talk protocol. HA 2026.11's talk button is offered only to Matter and Reolink cameras, and the Frigate integration does not declare talk support. Moving Frigate to the hub does not change this.

## 2. Evidence

### 2.1 The laptop test bench as probed (read-only loopback probes, 2026-11-12)

| Fact | Evidence |
|---|---|
| Frigate `0.17.2-3d4dd3a`, snap rev 5, `latest/edge` | [VERIFIED: `GET 127.0.0.1:5001/version`; `snap list frigate`] |
| `mqtt.enabled: false`, host unset, `topic_prefix`/`client_id` at defaults (`frigate`/`frigate`) | [VERIFIED: `GET 127.0.0.1:5001/config`, booleans only] |
| 2 cameras, 4 go2rtc streams. Each camera has 2 `live.streams`, and **neither camera name is itself a go2rtc stream name** (live stream names differ from camera names) | [VERIFIED: same probe, booleans/counts only] |
| Per camera: `snapshots.enabled: false`, `record.enabled: true`, audio detection off, no ONVIF host, 0 zones, 1 tracked object label | [VERIFIED: same probe] |
| `auth.enabled: true`, `cookie_secure: true` | [VERIFIED: same probe] |
| Listeners: `127.0.0.1:5000`, `127.0.0.1:5001`, `127.0.0.1:1984`; `0.0.0.0:8971` (TLS UI); `*:8554` (RTSP restream); `*:8555` (WebRTC) | [VERIFIED: `ss -ltn`] |
| Operator config `$SNAP_DATA/config/config.yml` is `0600 root:root` | [VERIFIED: `stat`, metadata only] |
| go2rtc 1.9.13 | [VERIFIED: `snap/snapcraft.yaml:319` download URL; also go2rtc loopback `/api` version field — see §9 note] |
| **`/api/config` returns the go2rtc stream sources *with camera credentials in the URL* (4 of 4 entries) to any authenticated Frigate user** | [VERIFIED: same probe, count of `user:pass@` matches only, nothing printed]. Frigate redacts only `mqtt.password` and `proxy.auth_secret` (`frigate/api/app.py:115-126`) |

### 2.2 Snap confinement allows the outbound MQTT connection

- The `frigate` daemon has the `network` plug (`snap/snapcraft.yaml:131`). That plug is what grants outbound inet sockets. The snapd `mqtt` interface is only for hosting a broker, so it is not needed (`docs/snap-feasibility.md:73`). [VERIFIED: read]
- **No VM gate or field run has ever had MQTT enabled.** Every milestone spec lists MQTT/HomeAssistant as out of scope (M3–M8 specs). The shipped default is `mqtt: enabled: False` (`frigate/config/config.py:80-82`). So "the snap can reach the broker" is verified from the plug declaration but **not yet observed at runtime**. Runbook step F3 is that observation. [VERIFIED: `grep -rn mqtt docs/ tests/`]

### 2.3 Frigate's MQTT client (source read from the installed snap, `/snap/frigate/5/opt/frigate/frigate`)

- Config schema (`config/mqtt.py`): `enabled` (default **true** when the block exists), `host`, `port` 1883, `topic_prefix` `frigate`, `client_id` `frigate`, `stats_interval` 60, `user`/`password` (both or neither, validated), `tls_ca_certs`/`tls_client_cert`/`tls_client_key`/`tls_insecure`, `qos` 0. `host`/`user`/`password` are `EnvString`, so `{FRIGATE_…}` substitution from env vars or `/run/secrets` is possible (`config/env.py`), but the snap provides neither. Credentials are therefore typed into `config.yml`. [VERIFIED: read]
- **topic_prefix vs client_id** (`comms/mqtt.py:197-283`): `client_id` is the MQTT session identity on the broker. Two clients with the same id knock each other off in a reconnect loop. `topic_prefix` namespaces every topic (`<prefix>/available`, `<prefix>/<cam>/…`), and Frigate subscribes to `<prefix>/#`. The HA integration **reads `topic_prefix` from Frigate's `/api/config`** (`custom_components/frigate/__init__.py:372-375`, `camera.py:187-212`), so nothing is set on the HA side. Keep both defaults unless another Frigate already uses that broker. [VERIFIED: read]
- **Last will:** `<prefix>/available` = `offline`, qos 1, retained, is set before connecting (`comms/mqtt.py:205-210`). On connect Frigate publishes `online` retained plus retained state topics (`_set_initial_topics`, `comms/mqtt.py:43-143`). [VERIFIED: read]
- **What the logs show** (Frigate's own log lines; paho-mqtt 2.1.0 bundled, `usr/lib/python3.11/site-packages/paho_mqtt-2.1.0.dist-info`):
  - *Broker reachable, credentials good:* **no INFO line.** "MQTT connected" is DEBUG (`comms/mqtt.py:181`).
  - *Bad credentials / not authorised:* ERROR `Unable to connect to MQTT server: MQTT Bad username or password` (or `… Not authorized`) (`comms/mqtt.py:163-178`). That line is followed by ERROR `MQTT disconnected` (`:195`) and repeats on each paho reconnect (backoff 1→120 s, `paho/mqtt/client.py:815-816`). Upstream quirk: `_on_connect` sets `connected = True` even on a refused CONNACK (`:180`). It is harmless because the broker closes the socket.
  - *Broker unreachable (wrong host, port closed, firewall):* **silence.** `connect_async` + `loop_start` retries forever inside paho (`client.py:2276-2290`, `4522-4523`). paho's own "Connection failed, retrying" goes to paho's logger, which Frigate never enables, and Frigate sets no `on_connect_fail`.
  - **Consequence:** a clean Frigate log does **not** prove MQTT works. The proof is on the broker side: the retained `frigate/available` = `online`. [VERIFIED: read]
- **Stats:** `/api/stats` carries no MQTT status field. `stats_interval` only sets how often stats are published *to* MQTT (`stats/emitter.py:84`). [VERIFIED: read]
- **MQTT snapshots are independent of `snapshots.enabled`.** The JPEG on `<prefix>/<cam>/<obj>/snapshot` (retained) is gated by the per-camera `mqtt.enabled` (default true) (`track/object_processing.py:184-206`, `config/camera/mqtt.py:9`). So the HA `image.` entities work even though our cameras have `snapshots.enabled: false`. [VERIFIED: read]

### 2.4 The Home Assistant Frigate integration (`blakeblackshear/frigate-hass-integration` **v5.15.6**, released 2026-09-03, tag commit `3f1469c3b5c6d4d842426fc02186df6202d12928`; latest release per GitHub releases API on 2026-11-12)

- Install requirements: HA **≥ 2026.3.0** (`hacs.json`). Manifest `dependencies: [http, media_source, mqtt]`, so **HA's MQTT integration must already be set up** (`manifest.json`). [VERIFIED: read]
- **Config flow** (`config_flow.py:120-137`): fields `url` (default `http://ccab4aaf-frigate:5000`, the add-on hostname), `validate_ssl` (default **true**), optional `username`, `password`. The flow tests the connection with `GET /api/stats` (`:79-89`). [VERIFIED: read]
- **Login support for :8971 exists.** With username/password set, the client `POST`s `<url>/api/login`, takes `frigate_token` from `Set-Cookie`, decodes its `exp`, re-logs in when it expires, and sends `Authorization: Bearer <jwt>` (`api.py:410-471`). Frigate's default `session_length` is 86400 s (`frigate/config/auth.py:19-21`), so it logs in about once a day. [VERIFIED: read]
- **Self-signed cert:** every request is made with `ssl=self.validate_ssl` (`api.py:503`). With validate SSL **off**, aiohttp skips chain and hostname checks entirely. There is **no custom-CA or fingerprint-pinning option**. With it **on**, HA's normal trust store applies, and our default cert (`O=FRIGATE DEFAULT CERT, CN=*`, self-signed, `spike/bin/nginx-run:23,28`) fails. The server is TLS 1.3-only (`nginx-run:74`), which aiohttp/OpenSSL 3 supports. [VERIFIED: read; the TLS 1.3 handshake from HA itself is UNVERIFIED (no request to HA)]
- **Live video source** (`camera.py:239-257, 259-290`): the integration gives HA the stream `rtsp://<host-of-url>:8554/<stream>`, where `<stream>` is the camera's **first `live.streams` value** if that value is a go2rtc stream. That is our case, verified for both cameras. If an **RTSP URL template** is set in Options, it is rendered with Jinja2 over the camera's config dict instead (`:240-252`). HA then pulls that RTSP itself (its built-in go2rtc/stream component), so **HA needs :8554 reachable from where HA runs** (on the hub that is loopback, D7). Stills (`camera_image`) come over the authenticated API instead. [VERIFIED: read]
- **"Enable WebRTC" option** (`camera.py:592-607`) sends the SDP offer to `<url>/api/go2rtc/webrtc?src=<camera name>`, keyed on the **camera name, not the stream name**. On our config no go2rtc stream carries a camera's name, so this option would fail to find the stream. → keep it **off** (D6). [VERIFIED: read + config probe; the failure itself is UNVERIFIED (not exercised)]
- **Diagnostics redact only `password` and `path` keys** (`diagnostics.py:13`). Combined with §2.1 (the config carries credential-bearing go2rtc source URLs), an HA *Download diagnostics* file for this integration **would contain the camera RTSP passwords**. → never share it unredacted (risk R4). [VERIFIED: read; not exercised]
- **Notification proxy** (`views.py:313-424`) is on by default and serves event snapshot/clip/thumbnail paths to **unauthenticated** requests (`allow_unauthenticated=True`, `:378`). It never expires when `notification_proxy_expire_after_seconds` is 0, the default (`:400-407`). → turn it off unless phone notifications with images are wanted, otherwise set an expiry (D8). [VERIFIED: read]

### 2.5 Entities the integration creates (v5.15.6, for *our* config: 2 cameras, 1 tracked label each, no zones, audio off, no ONVIF/PTZ, no face/LPR/classification)

Device registry: one **Frigate server** device (identifier `(frigate, <entry_id>)`) and one device per camera (identifier `(frigate, <entry_id>:<cam>)`, linked `via_device` to the server). No `connections` (MAC) are declared (`__init__.py:102-127`). Entity names use `has_entity_name` (`__init__.py:709`), so entity_ids are `<domain>.<cam>_<name>`, with the camera entity being `camera.<cam>` (`camera.py:164-165`). Unique IDs are `<entry_id>:<type>:<name>` (`__init__.py:130-134`). [VERIFIED: read]

Per camera (× 2):

| Platform | Entities (name → entity_id) | Enabled by default | Source |
|---|---|---|---|
| camera | `<Cam>` → `camera.<cam>` | yes | `camera.py:90-106` |
| image | `<Obj>` → `image.<cam>_<obj>` (MQTT snapshot) | yes | `image.py:39-45, 114-118` |
| binary_sensor | `<Obj> occupancy`, `All occupancy`, `Motion` | yes | `binary_sensor.py:46-69, 137-138, 241` |
| sensor | `<Obj> count`, `All count`, `<Obj> active count`, `All active count`, `Review Status` | yes | `sensor.py:191-207, 788, 877, 1540` |
| sensor | camera/detection/process/skipped `fps` (as present in stats), `capture`/`detect`/`ffmpeg cpu usage` | **no** | `sensor.py:169-186, 588, 989` |
| switch | `Detect`, `Motion`, `Recordings`, `Snapshots`, `Review Alerts`, `Review Detections` | yes | `switch.py:41-66` |
| switch | `Improve Contrast`, `Object Descriptions`, `Review Descriptions` (Frigate ≥ 0.17) | **no** | `switch.py:48, 97-114` |
| number | `Contour area`, `Threshold` (motion) | **no** | `number.py:51-57` |

Server device: `Status`, `Uptime`, overall `… fps`, detector speed per detector, GPU load per GPU (all **disabled** by default, `sensor.py:146-167`), and an `update` entity (`update.py:33`). No birdseye camera, because `birdseye.restream` is false (`camera.py:103-106`).
Not created for us: audio switches/sensors (audio off), PTZ autotracker switch (no ONVIF), zone entities (0 zones), face/LPR/classification sensors (disabled features). [VERIFIED: read + config probe]
Total for us: about 19 enabled entities per camera plus the server's, about 45 enabled overall. [VERIFIED by count from the table; actual registry count UNVERIFIED, no HA access]

### 2.6 Same camera through another integration (HA core 2026.11.1, tag commit `d8a0dc698c8946b44e455d904000db563cfbf1ba`)

- **EZVIZ** (`homeassistant/components/ezviz`, `iot_class: cloud_polling`, `pyezvizapi==1.0.5.0`): it needs an EZVIZ cloud account. Its camera entity builds `rtsp://<user>:<pass>@<camera local ip>:<rtsp port>…` and **pulls straight from the camera** (`ezviz/camera.py:54, 181-188`). That is a second RTSP client on each camera, next to Frigate. Its devices are keyed by EZVIZ serial (EZVIZ domain identifiers). They never match Frigate's `(frigate, <entry_id>:<cam>)` and there is no shared `connections`, so HA creates **a second, separate device per physical camera, with a second camera entity**. Entity_ids cannot collide, because HA appends `_2` on a slug clash. You get duplication, not a conflict. [VERIFIED: read]
  What EZVIZ adds that Frigate cannot (model support varies): privacy/sleep/status-LED/IR/motion-tracking/tamper switches, alarm tone and sound mode selects, siren and alarm light, detection sensitivity, PTZ buttons, last-alarm sensors and image, the camera's own motion binary sensor, firmware update, battery (`ezviz/{switch,select,siren,light,number,button,sensor,binary_sensor,image,update}.py` entity keys). **It offers no talk/two-way audio entity** (0 hits for talk/two_way/microphone/backchannel/webrtc in `ezviz/*.py`). [VERIFIED: read; which of these the two models expose is UNVERIFIED]
- **Generic camera**: it would add a third camera entity on a raw RTSP URL with no controls. That is pure duplication. [VERIFIED by reasoning from §2.4; not exercised]

### 2.7 Two-way audio: what each layer needs

- **HA 2026.11 Labs "Two-way audio"** (`camera/manifest.json` `preview_features.two_way_audio`; `camera/entity.py:51-64, 525-536`): HA offers the talk button only when **(a)** the integration sets `CameraEntityCapabilities(two_way_audio=True)`, **(b)** the stream type is WebRTC, and **(c)** the Labs preview is enabled. In 2026.11.1 only **Reolink** (`reolink/camera.py:160-166`: RTSP protocol and camera reports `two_way_audio`) and **Matter** (`matter/camera.py:137-143`: speaker feature plus TwoWayTalkSupport half/full duplex) set (a). The release notes add that the browser needs **HTTPS to HA** for microphone access ([HA 2026.11 release notes](https://www.home-assistant.io/blog/2026/11/04/release-202611/)). **Frigate integration v5.15.6 never sets the capability** (0 hits for `two_way`/`camera_entity_capabilities` in `custom_components/frigate`). [VERIFIED: read]
- **go2rtc** (v1.9.13 README "Two-way audio", lines 224-240): the supported back-channel sources are RTSP with ONVIF Profile T back-channel, DVRIP, Tapo, Hikvision **ISAPI**, Roborock, Doorbird, Exec, Ring, Tuya, Xiaomi and browser-as-camera. ISAPI talk uses HTTP `/ISAPI/System/TwoWayAudio/channels` (`pkg/isapi/client.go:45`) and is configured as `isapi://user:pass@host:80/` (README:663-670). **There is no EZVIZ source**, in 1.9.13 or on master `990f4de` (2026-11-05). The only EZVIZ mention is "awful RTSP protocol implementation". [VERIFIED: read]
- **Cameras** (orchestrator-verified 2026-11-12, card W-15 details): both offer only receive media (H265 + AAC 16 kHz) with **no `sendonly` back-channel track** as seen by go2rtc. Ports 80/443/8080/8443 are closed, and RTSP 554 is open. Datasheets list a speaker and microphone. [VERIFIED by orchestrator; port 8000 status UNVERIFIED]
- **Custom cards** (WebRTC Camera card `media: video,audio,microphone`; Advanced Camera Card, formerly Frigate card, microphone with go2rtc WebRTC): both send the browser microphone **through go2rtc's back-channel**, so they need one of the go2rtc sources above. HTTPS is required for the mic. [UNVERIFIED: community/docs sources only — [AlexxIT/WebRTC](https://github.com/alexxit/webrtc), [go2rtc #1860](https://github.com/AlexxIT/go2rtc/issues/1860), [HA forum: Frigate + Tapo 2-way](https://community.home-assistant.io/t/solved-2-way-audio-with-frigate-tapo-cameras-c320ws/793219)]

### 2.8 The hub as Frigate's home (rev 2)

§2.1 describes the **laptop test bench** as probed on 2026-11-12. Its camera-level facts carry over to the hub only if the same `config.yml` is used there: two cameras, live stream names that differ from camera names, snapshots off, H265+AAC passthrough. [UNVERIFIED: the hub's Frigate config does not exist yet.]

| Fact | Evidence |
|---|---|
| The hub is aarch64 with 16 GB RAM and NVMe storage. No Frigate snap is installed there today. The Frigate snap is amd64-only until the arm64 port (W-7) | [VERIFIED by orchestrator, read-only on the hub] |
| HA runs from the home-assistant snap, in a Docker container with `--network=host`, so it shares the hub's loopback | [W-18 spec H6: relayed by the orchestrator; host networking also matches the HA project's design doc, decision 1] |
| Hub TCP listeners today: 22, 1880, 1883, 3000, 8083, 8091, 8123, 18555 on all interfaces; 18554 and 39000 on loopback. **None of Frigate's ports (1984, 5000, 5001, 8554, 8555, 8971) is taken** | [VERIFIED by orchestrator, `ss` without `-p`; W-18 H3] |
| HA's own built-in go2rtc uses API `:11984`, RTSP `127.0.0.1:18554` and WebRTC `:18555`, so it does not clash with Frigate's go2rtc (`1984`/`8554`/`8555`) | [VERIFIED: read HA core 2026.11.1 `homeassistant/components/go2rtc/const.py:7`, `server.py:39-56`] |
| Broker: NanoMQ 0.23.1, anonymous today. W-18's target is logins plus per-application ACLs (D10) and a listener bound to `127.0.0.1:1883` with websocket off (D11). The order W-18 sets is broker first, then firewall, then W-15 on the hub (D14) | [VERIFIED by orchestrator (broker config); W-18 spec at `c2dd94e` D10, D11, D14: read] |
| W-18's firewall keeps Frigate's 8971, 8554 and 8555 **closed to the LAN** until decided. HA reaches Frigate over loopback, so no LAN hole is needed | [W-18 spec §6, row "8971, 8554, 8555": read] |
| The snap's :5000 listener is **always** `127.0.0.1` only, and Frigate treats requests arriving on it as **anonymous admin** | [VERIFIED: read `spike/config/nginx/listen.conf.in:9` and `snap/hooks/configure:14-16`] |
| go2rtc never asks loopback clients for the RTSP login, even when a username is set: `if conf.Mod.Username != "" && !…IP.IsLoopback() { c.Auth(…) }` | [VERIFIED: read go2rtc v1.9.13 `internal/rtsp/rtsp.go:72-75`; same finding as W-16 E2] |
| W-16's single snap option `rtsp.access` = `auth` \| `loopback` \| `open` (W-16 D8) | [W-16 spec at `c4ceedc`: read] |
| **hass_ingress on the hub is 1.3.2** | [VERIFIED by the HA orchestrator, relayed] |
| hass_ingress 1.3.2 (tag commit `5343fab96f2c1c7a43cc3d0325254e81c26867d5`, 2026-08-11) has work modes `ingress`/`subapp`/`iframe`/`auth`/`hassio`/`custom`, panel options `url`, `require_admin`, `ui_mode`, `headers`, `rewrite`, and sends `X-Ingress-Path: /api/ingress/<name>` to the backend. It has **no TLS or certificate option**: 0 hits for ssl/tls/verify in `custom_components/ingress`. `tls_mode` first appears in 1.4.0 (2026-10-17) | [VERIFIED: read `README.md:122-163`, `custom_components/ingress/ingress.py:26,387`; `git grep` at tags 1.3.2 and 1.4.0] |
| **The snap cannot serve its UI under a sub-path today.** It builds the web UI with base `/` and dropped upstream's BASE_PATH machinery. Upstream Frigate v0.17.2 supports HA ingress through `X-Ingress-Path`: nginx `sub_filter`s rewrite `/BASE_PATH/` asset, locale and JS paths and inject `window.baseUrl`. Under `work_mode: ingress`, the snap's UI would ask for `/assets/…` at HA's root instead of under `/api/ingress/frigate/`, so the panel would show a broken or blank page | [VERIFIED: read `spike/config/nginx/nginx.conf.in:4` ("Dropped from upstream: tempio/base_path … BASE_PATH sub_filters"), `docs/m4-findings.md:113-118`, upstream `docker/main/rootfs/usr/local/nginx/conf/nginx.conf:341-357` and `templates/base_path.gotmpl` at v0.17.2]. The broken page itself is [UNVERIFIED: inferred, not exercised] |

## 3. Locked decisions (rev 2)

Numbers are stable across revisions. "(rev 2)" marks a decision whose content changed because Frigate moved to the hub. The rev-1 text is in git history at `7b65909`, and §11 lists what changed.

- **D1 (rev 2) — HA's Frigate integration uses `http://127.0.0.1:5000`: loopback, no Frigate login, no TLS.** This is the maintainer's decision 3 ("then we don't need a login at frigate and can use 5000 as well", 2026-11-13). *Reason:* HA shares the hub's loopback (host networking, §2.8), and the snap binds :5000 to `127.0.0.1` by construction, so nothing on the LAN can reach it, with or without a firewall. It is also the integration's own model: its default URL is a :5000 add-on address (`const.py:71`). Every integration feature, including the admin-only services, works on :5000. The maintainer's "install ufw" is not needed for this to be safe from the LAN. It also does not apply to the hub: Ubuntu Core has no `ufw` (no apt), and the hub's firewall is W-18's iptables plan. `ufw` is possible only on the laptop test bench, which is irrelevant here [orchestrator, relayed]. **Residual risk, stated plainly:** :5000 is an unauthenticated **admin** door. It exposes the config editor, including the camera credentials in `config.yml` (W-17), and `/api/config`, which hands out the go2rtc source URLs with passwords (§2.1, R4). Any process on the hub that can reach `127.0.0.1` can use it: HA and every custom component inside it, node-red, zwave-js-ui, other snaps, and any host-networked container or HA add-on. That door exists whatever HA uses (R12 compares this with rev 1's view-only login on :8971).
- **D2 (rev 2) — :8971 (Frigate login, TLS) is the path for *people* on the LAN and phones, never for HA. HA needs no trusted certificate.** *Reason:* no network leg is left between HA and Frigate (D1). People keep Frigate's own login and TLS, which is exactly what :8971 provides (orchestrator direction, 2026-11-13). The self-signed browser warning (rev-1 §2.4) still applies to people. A trusted certificate remains an optional later item for them (rev-1 D2 reasoning, git `7b65909`).
- **D3 — :5000 is never opened to the LAN, and no LAN reverse proxy is added in front of Frigate.** *Reason:* :5000 is anonymous admin by design, and the configure hook refuses `ports.https=5000` for exactly that reason (`snap/hooks/configure:14-21`). On the hub, W-18's firewall also keeps 8971/8554/8555 closed to the LAN by default (§2.8).
- **D4 — MQTT: `host: 127.0.0.1`, port 1883, Frigate's own broker account `<MQTT_USER_FRIGATE>`, defaults `topic_prefix: frigate` and `client_id: frigate`. Hard pre-step: W-18's broker part is applied and verified first.** *Reason:* this is the maintainer's decision 1 (Frigate's own login) and decision 4 (broker lockdown first, answer 1), and the integration hard-depends on MQTT (§2.4). The account is **Frigate's alone**: HA uses its own `<MQTT_USER_HA>` (G2), so either can be revoked without touching the other. **Until G2 holds, MQTT stays off in Frigate** (`mqtt.enabled: false`, the shipped default); F1 is the only step that turns it on. On today's anonymous broker a login protects nothing (§2.8), so W-18 must first make the broker refuse anonymous clients (W-18 V7) and give each application only its own topics (W-18 D10, §3.6). With the broker bound to loopback (W-18 D11), MQTT never leaves the hub.
- **D5 (rev 2) — No Frigate user for HA.** *Reason:* the :5000 path is anonymous admin (D1), so a Frigate login for HA would never be used. Rev 1's viewer user existed only for the :8971 path.
- **D6 — The integration's "Enable WebRTC" option stays OFF.** *Reason:* it looks up the go2rtc stream by *camera name*, and on our config no go2rtc stream carries a camera name (§2.4). HA streams through its own go2rtc anyway (§2.8).
- **D7 (rev 2) — RTSP URL template: empty, in every W-16 mode.** *Reason:* with the template empty, the integration builds `rtsp://<host of URL>:8554/<first live stream>`, which is `rtsp://127.0.0.1:8554/…` under D1 (`camera.py:239-257`). go2rtc never asks loopback clients for the login (§2.8). So `rtsp.access=auth`, `loopback` and `open` all work for HA without credentials, and no RTSP password is stored in HA. **W-16's `rtsp.access=loopback` is therefore fully compatible with HA on the hub.** It is the natural target, but that choice belongs to W-16.
- **D8 — Integration options: notification proxy OFF, media browser ON.** *Reason:* the proxy serves event snapshots, clips and thumbnails to **unauthenticated** requests, never expiring by default (§2.4). On the hub this matters more, because HA is reachable from the internet through the Cloudflare tunnel (W-18 H6/H7). If the maintainer later wants phone notifications with images, turn it on with `notification_proxy_expire_after_seconds` set (for example 3600).
- **D9 — Frigate is the only HA path to these cameras for now; EZVIZ is decided later.** *Reason:* the maintainer's decision 2 (answer 3). The integration provides the camera entity, detections and switches. Adding EZVIZ or a generic camera only duplicates devices (§2.6). If EZVIZ is added later for its camera-side controls, its camera entities are disabled.
- **D10 — Two-way audio is declared not feasible for these two cameras, and no further engineering is planned.** *Reason:* see the §6 verdict table. Moving Frigate to the hub changes none of its inputs.
- **D11 (new) — The HA sidebar panel for Frigate (hass_ingress) targets `http://127.0.0.1:5000` with `require_admin: true`. It needs a snap change first, so it is a follow-up item, not part of this runbook.** *Reason:* hass_ingress 1.3.2 has no TLS option, so :8971 (self-signed) is not usable from it (§2.8). :5000 is reachable on loopback, and the panel sits behind HA's own login. `require_admin: true` is mandatory, because :5000 is Frigate admin, and without it every HA user (and anyone with an HA account via the tunnel) would get Frigate admin. But the snap serves its UI only at `/` and dropped upstream's `X-Ingress-Path` support (§2.8), so the panel would render broken. The fix is a snap change: build the UI with upstream's `/BASE_PATH/` token and port the v0.17.2 `sub_filter` block to the :5000 server. That is a new item for the orchestrator to file, outside this spec (no code here). A one-minute reversible probe (H8) can confirm the broken page if the maintainer wants to see it.
- **D12 (new) — People reach Frigate's UI at `https://<HUB_HOST>:8971` once W-18's firewall opens 8971 to `<LAN_CIDR>`. Until then, and as the fallback, an SSH tunnel from the laptop: `ssh -L 8971:127.0.0.1:8971 <HUB_SSH>`, then `https://localhost:8971`.** *Reason:* D2 makes :8971 the people path. W-18 keeps 8971 closed until "decided when W-7 deploys" (W-18 §6), so opening it is a row in W-18's table, applied by W-18 and not by this runbook. The tunnel needs no firewall change and uses the maintainer's existing hardware-key SSH. That is how the runbook's Frigate-side steps (config editor) are done if 8971 is not yet open. Both paths ask for Frigate's own admin login.

## 4. Options considered (rev 2)

**How HA reaches Frigate (hub):**

| Option | Works? | Trade-off | Verdict |
|---|---|---|---|
| `http://127.0.0.1:5000`, no login | yes | none added: :5000 is on loopback regardless (R12) | **chosen (D1)** |
| `https://127.0.0.1:8971` + Frigate login, validate SSL off | yes | an HA-stored password and an ignored certificate, with no gain while :5000 exists locally | rejected |
| Through the LAN address | needs a firewall hole, which W-18 refuses by default | network leg for nothing | rejected |

**How people reach Frigate's UI (hub):**

| Option | Works today? | Trade-off | Verdict |
|---|---|---|---|
| `https://<HUB_HOST>:8971` from the LAN (Frigate login, TLS) | once W-18 opens 8971 to `<LAN_CIDR>` | self-signed browser warning; one more LAN port, behind Frigate's login | **chosen (D2, D12)** |
| SSH tunnel to loopback :8971 | yes | laptop only; needs the hardware key | **fallback (D12)** |
| HA sidebar panel (hass_ingress → :5000, `require_admin`) | **no**, needs the snap's ingress support | one login (HA's), works through the tunnel too; Frigate admin for every HA admin | **follow-up (D11)** |

**Rev-1 options for the laptop** (`:8971` + validate SSL off; a trusted Let's Encrypt cert; reverse proxies) are superseded. They only matter if Frigate ever runs on a different machine from HA again (git `7b65909`, §4).

## 5. Operator runbook (rev 2: the hub)

Order matters: gates G0–G5 → Frigate side F → HA side H. Every step on the hub is the maintainer's, or the orchestrator's with his go at that moment. Every password is typed by the maintainer only. Every step is reversible (§5.5).

### 5.1 Gates (all must hold before F1)

| # | Gate | Who / how verified |
|---|---|---|
| G0 | **The hub's Frigate has both cameras configured and detecting.** This comes from the maintainer's own config on the hub (the bench `config.yml` ported, with camera credentials handled per W-17), not from this runbook. In the Frigate UI (tunnel or :8971) both cameras show live video, and their camera FPS is above 0 (System metrics). In the Config editor, for **each** camera, the first value under `live: streams:` must also be the name of a stream under `go2rtc: streams:`, as on the bench (§2.1). If not, either fix the config or set H3's RTSP template explicitly to `rtsp://127.0.0.1:8554/<that camera's go2rtc stream>` (the template is one value for all cameras, so a per-camera mismatch must be fixed in the config). Also note whether the streams are H265 (H5 note) | The maintainer, Frigate UI *(rev-2 builder check)* |
| G1 | **W-7 done:** the arm64 Frigate snap is installed on the hub and its UI answers through the SSH tunnel (D12): `ssh -L 8971:127.0.0.1:8971 <HUB_SSH>`, then `https://localhost:8971` shows Frigate's login page | orchestrator installs on his go; the maintainer opens the page |
| G2 | **W-18 broker part applied and verified** (decision 4: until this holds, MQTT stays off in Frigate)**:** anonymous clients refused (W-18 V7, mandatory because of NanoMQ's fail-open trap, W-18 §3.5). Accounts `<MQTT_USER_FRIGATE>` (pubsub `frigate/#`) and `<MQTT_USER_HA>` exist. `<MQTT_USER_HA>` has subscribe on `frigate/#` and publish on **`frigate/+/+/set`** (switches, numbers, camera on/off, motion), **`frigate/+/set`** (`frigate/profile/set`, the profile select, `select.py:62`, created only if profiles are configured) and **`frigate/+/ptz`** (PTZ, `camera.py:469`, only with ONVIF; harmless to grant), plus HA's own `homeassistant/#`. Every publish the integration makes is in `camera.py:402-472`, `switch.py:140-141,209-221`, `number.py:85-86,141,178-179,234` and `select.py:62,118` [VERIFIED: grep of `async_publish` at v5.15.6]. NanoMQ denies quietly (WARN `acl deny` in the broker log only), so a missing pattern breaks a feature with no sign on the phone *(rev-2 builder check)*. Listener on `127.0.0.1:1883` (W-18 D11) | W-18's runbook and its V-checks |
| G3 | **HA's MQTT integration** is set up against `127.0.0.1:1883` with `<MQTT_USER_HA>`: HA › Settings › Devices & services › MQTT shows no error. It is probably absent today (card: no client was connected to the broker at 01:36), so this is usually *Add integration › MQTT*. **Note whether G3 added it**, because RB6 undoes it. MQTT discovery: leave HA's default (on). The Frigate integration does not use it, and W-18 found no other MQTT clients on the broker (W-18 H5). Right after setup, listen to `homeassistant/#` for about 10 s: no retained messages is expected, and any that appear would become unplanned HA devices, so stop and report them *(rev-2 builder check; my call)* | The maintainer, phone |
| G4 | HA › Settings › About: version **≥ 2026.3.0** (integration minimum, `hacs.json`). On ≥ 2026.11 the store is *Settings › Marketplace*; earlier versions need HACS, which is out of scope (stop) | The maintainer, phone |
| G5 | Frigate's ports on the hub are as designed. At the hub run `ss -ltn` (read-only): `127.0.0.1:5000`, `127.0.0.1:5001` and `127.0.0.1:1984` must be listed. **Anonymous :8554 must not be reachable from the LAN:** pass if `:8554` is bound to `127.0.0.1` (W-16 `rtsp.access=loopback`), or W-16's `auth` mode is applied, or W-18's firewall is active with 8554 closed (W-18's own V-checks). If none holds, **stop and raise it**: HA itself would work, but the restream would be open to the LAN without a login. :8555 (WebRTC) follows W-18's firewall row *(rev-2 builder check; my call)* | The maintainer at the hub, or the orchestrator with his go |

### 5.2 Frigate side (Frigate UI through the tunnel `https://localhost:8971`, or `https://<HUB_HOST>:8971` once W-18 opens it; admin login)

| # | Do | Verify |
|---|---|---|
| F1 | Frigate UI › Config editor: **replace** the `mqtt:` block (the shipped default is `enabled: False`) with the block below, typing `<MQTT_PASSWORD_FRIGATE>` yourself, then **Save & Restart** | UI comes back within about 1–2 min (the frigate app is `restart-condition: always`, `snap/snapcraft.yaml`) |
| F2 | Frigate UI › System › Logs › Frigate: look for `Unable to connect to MQTT server` or `MQTT disconnected` | none present. **This alone does not prove a connection** (§2.3: an unreachable broker is silent) |
| F3 | **The real check (phone):** HA › Settings › Devices & services › MQTT › *Configure* › *Listen to a topic* `frigate/available` › Start listening | a retained `online` arrives immediately. Then listen to `frigate/#` and see `frigate/<cam>/…/state` topics |

```yaml
mqtt:
  enabled: true
  host: 127.0.0.1
  port: 1883
  user: <MQTT_USER_FRIGATE>
  password: <MQTT_PASSWORD_FRIGATE>   # typed by the maintainer in the config editor only
  # topic_prefix: frigate             # default; HA reads it from Frigate
  # client_id: frigate                # default; unique on this broker
```

If F3 fails: an auth ERROR in F2 means the account, password or ACL is wrong (W-18 logs `acl deny` at WARN, W-18 §3.5). Silence in F2 means the broker is not listening on `127.0.0.1:1883` (G2).

### 5.3 Home Assistant side (phone browser on HA, admin)

| # | Do | Verify |
|---|---|---|
| H1 | Install **Frigate** (v5.15.6 or newer): Settings › Marketplace › search "Frigate" › Install. Restart HA if prompted. [UNVERIFIED: listing in the 2026.11 Marketplace catalogue, expected since it was in the HACS default list] | "Frigate" appears under *Add integration* |
| H2 | Settings › Devices & services › *Add integration* › **Frigate**: URL `http://127.0.0.1:5000`. Leave username and password **empty**. "Validate SSL" does not matter for `http://` (D1, D5) | the flow finishes without `cannot_connect` (it tests `GET /api/stats`, `config_flow.py:79-89`) |
| H3 | Frigate entry › *Configure* (options): **Enable WebRTC: off** (D6); **RTSP URL template: empty** (D7); **Notification proxy: off** (D8); media browser: on | options saved; the integration reloads |
| H4 | Settings › Devices: the Frigate server device plus **2** camera devices | exactly 2 camera devices from Frigate |
| H5 | Open `camera.<cam>` for each camera | live video plays on the phone. Then walk in front: `binary_sensor.<cam>_<obj>_occupancy` → on, `image.<cam>_<obj>` updates, `sensor.<cam>_<obj>_count` ≥ 1. **If the still picture updates but live video stays black, that is the codec, not the setup** (H5 note): not a rollback trigger. Try another browser or device and record the result |
| H6 | Per decision 2 (Frigate only for now; EZVIZ later), add no EZVIZ or Generic camera. If either already exists for these cameras, **disable** (do not delete) their camera entities: Settings › Entities › select › Disable | only Frigate's `camera.` entities are enabled for the two cameras |
| H7 | Toggle `switch.<cam>_detect` off, then on, and watch `frigate/<cam>/detect/state` in the MQTT listen page | the state follows (`OFF`, then `ON`), which proves the MQTT command path and HA's publish ACL |
| H8 | *Optional, expected to fail (D11):* add a hass_ingress panel `frigate` with `url: http://127.0.0.1:5000`, `require_admin: true`, `ui_mode: toolbar`, open it once, then **remove** it again | broken or blank page = the snap needs ingress support (follow-up). If it renders fully, report back: D11's premise was wrong |

**H5 diagnosis — codec or broken path?** *(rev-2 builder check)* Black live video with working stills can be (a) the codec, (b) a wrong stream URL (G0) or (c) RTSP bind/auth (G5). To tell them apart from the phone:
1. Open the same camera's live view in **Frigate's own UI** (:8971 or the tunnel). It plays through the same go2rtc stream. If it is also black, the problem is on Frigate's side (camera or config), not HA's.
2. HA › Settings › System › Logs, filtered on `stream` or `go2rtc`. An error naming `rtsp://127.0.0.1:8554/…` with `404`/not found means (b): fix G0. `401`/unauthorized means (c), which should not happen on loopback (D7), so report it. No stream error while the player stays black means (a), the codec. [UNVERIFIED: exact HA log wording]
3. **Exit 3 rule (my call):** exit 3 passes when live plays on at least one of the maintainer's devices. If Frigate's UI plays, HA's log shows no stream error and HA's player is black on every device, exit 3 passes **with the codec caveat** (R11) recorded, and the H264 follow-up is opened. Anything else fails exit 3.

**H5 note — the stream HA gets is H265 + AAC** (on the bench config, §2.1). For both cameras the first `live.streams` entry, which HA pulls (§2.4), is a single direct camera source with no `ffmpeg:` transcode, no `#video=h264` and no `#audio=opus` [VERIFIED on the bench: loopback `/config` probe, counts only]. Whether a phone browser plays H265 in HA's player (WebRTC through HA's go2rtc, or HLS) depends on the browser and the hardware decoder. Expect **no live audio** over WebRTC, which carries Opus and not AAC [UNVERIFIED: HA's player not exercised]. The remedy, if needed, is a follow-up in Frigate's config: an H264/Opus go2rtc stream first in `live.streams`.

### 5.4 Not to do
Do not open :5000 to anything, and do not add a reverse proxy in front of it (D3). Do not set `require_admin: false` on a Frigate ingress panel (D11, R13). Do not enable "Enable WebRTC" (D6). Do not share HA *Download diagnostics* for the Frigate integration without redacting go2rtc stream URLs (R4). Do not add the cameras again through Generic camera.

### 5.5 Rollback (run in this order)

RB2 must come before RB3, or Frigate republishes the retained topics on its next reconnect. W-18's own rollback for broker accounts comes after RB2, or Frigate loops on auth errors.

| # | Undo |
|---|---|
| RB1 | HA › Devices & services › Frigate › ⋮ › *Delete*. Then Marketplace › Frigate › *Remove*. Restart HA. This removes all Frigate devices and entities. Remove the H8 panel if it is still there |
| RB2 | Frigate Config editor (tunnel or :8971): set `mqtt: enabled: false` › Save & Restart |
| RB3 | Clear retained topics on the broker: every `frigate/#` topic, **including retained snapshot JPEGs** `frigate/<cam>/<obj>/snapshot` and `frigate/available`. A clean Frigate stop disconnects cleanly, so the broker does **not** send the last-will `offline`, and a stale retained `online` would stay. **(a) First try a broker restart** (the maintainer at the hub: `sudo snap restart nanomq`). W-18 notes retained messages are probably lost on restart unless persistence is configured (W-18 §3.5) [UNVERIFIED]. Then listen to `frigate/#` from HA: nothing is the pass. **(b) If anything remains:** The maintainer adds a temporary row to the broker's ACL file allowing `<MQTT_USER_HA>` publish on `frigate/#` (W-18 §3.5 format, broker restart to apply). From HA, publish an empty payload with **retain on** to each listed topic (MQTT page *Publish a packet*, or the `mqtt.publish` action with `retain: true`). Then remove the row and restart again. *(rev-2 builder check)* |
| RB4 | Broker accounts: W-18's rollback, not this runbook |
| RB5 | Re-enable any EZVIZ or Generic camera entities disabled in H6 |
| RB6 | If G3 added HA's MQTT integration only for this item: HA › Devices & services › MQTT › ⋮ › *Delete*. Keep it if anything else now uses it *(rev-2 builder check)* |

## 6. Two-way audio verdict

| Route | Verdict | Why (evidence) |
|---|---|---|
| RTSP/ONVIF Profile T back-channel via go2rtc (Frigate UI talk, Advanced Camera Card, WebRTC card) | **does not work** | both cameras advertise no `sendonly` track (§2.7). go2rtc's RTSP talk needs it |
| go2rtc `isapi://` (Hikvision ISAPI talk) | **does not work** | needs HTTP `/ISAPI/System/TwoWayAudio` on port 80 (§2.7), and ports 80/443/8080/8443 are closed |
| go2rtc `exec` back-channel | **not applicable** | it plays audio on the *server* (the laptop), not the camera (README:451-452) |
| EZVIZ/Hikvision device SDK (port 8000) | **does not work with any existing tool** | no open-source client in go2rtc (1.9.13 or master 2026-11-05) or HA. Port 8000 status is unknown, and even if it were open nothing could drive it without writing a new client. Not worth a test |
| EZVIZ cloud/app protocol | **works only in the EZVIZ app (presumed)**; does not work in HA | HA EZVIZ integration (`pyezvizapi` 1.0.5.0) has no talk entity (§2.6). go2rtc has no EZVIZ source |
| HA 2026.11 Labs talk button on Frigate's `camera.<cam>` | **does not work** | Frigate integration v5.15.6 does not declare `two_way_audio`, and only Reolink/Matter do (§2.7). It would also need a back-channel |
| HA 2026.11 Labs talk on an EZVIZ `camera.` entity | **does not work** | EZVIZ integration does not declare the capability (§2.6) |

**Bottom line:** with these two EZVIZ models, two-way audio is available in the EZVIZ app only, not in Frigate or HA. Getting talk-back in HA needs a camera with an ONVIF Profile T RTSP back-channel (works through Frigate/go2rtc and the custom cards), a Reolink on RTSP, or a Matter camera (works with HA's native talk button). It also needs HA opened over **HTTPS**.

**One optional test for the maintainer (harmless and reversible, not done by an agent):** open the EZVIZ phone app, open each camera's live view and press the talk/microphone button. If audio comes out of the camera, the hardware supports talk-back, but only through EZVIZ's cloud. That answers "can they talk at all". It does not change the HA verdict. If a future firmware adds ONVIF, the orchestrator can re-read go2rtc's producer media list on loopback and check for a `sendonly` audio track. That is the only signal that would reopen this.

## 7. Risks (rev 2)

- **R1 — Credentials in Frigate's `config.yml`.** The broker password `<MQTT_PASSWORD_FRIGATE>` is stored in plaintext in the operator config. That file was `0600 root:root` on the bench (§2.1) and is assumed the same on the hub [UNVERIFIED]. The Config editor shows it to Frigate admins, which includes anyone on :5000 (R12), and `/api/config` strips it (`frigate/api/app.py:122-123`). Accepted: it is the same posture as the camera credentials already in that file (W-17).
- **R2 (rev 2) — No Frigate credential is stored in HA** (D1, D5). HA's broker password is stored by HA's MQTT integration (W-18's concern).
- **R3 (rev 2) — MQTT is plaintext but stays on loopback** once W-18 binds the broker to `127.0.0.1:1883` (W-18 D11). **The broker is anonymous today** (§2.8): with MQTT on before W-18, anyone on the home network could read Frigate's retained snapshot pictures and switch detection and recording on or off, and the traffic would cross the LAN. That is why G2 is a gate and why MQTT stays off in Frigate until it holds (decision 4, D4).
- **R4 — Camera passwords reach HA.** Frigate's `/api/config` returns go2rtc stream sources with camera credentials (§2.1), and the integration's diagnostics do not redact them (§2.4). Do not share diagnostics. Upstream behaviour, reported and not fixed here.
- **R5 — Retained messages outlive Frigate** (RB3), including the snapshot JPEGs.
- **R6 (rev 2) — Resolved.** HA needs :8554 only on loopback, and go2rtc exempts loopback from the RTSP login (D7). W-16's `rtsp.access=loopback` does not break HA on the hub.
- **R7, R8 (rev 2) — Moot for HA.** There is no TLS between HA and Frigate, so certificate pinning and self-signed expiry do not apply. Both still apply to *people* on :8971 (rev-1 text, git `7b65909`).
- **R9 — Notification proxy** (if later enabled): unauthenticated access to event media by event id, now **from the internet** through the Cloudflare tunnel to HA (D8).
- **R10 — Two firsts on the hub.** MQTT has never been enabled in this snap (§2.2), and the arm64 build does not exist yet (W-7). F2/F3 are the first runtime observations.
- **R11 — H265 live view** may not play on every phone browser, and live audio (AAC) likely does not carry over WebRTC (H5 note). Detections, images and switches are unaffected.
- **R12 (new) — :5000 is an unauthenticated admin door on the hub's loopback.** *What it exposes:* everything a Frigate admin can do, including the config editor with camera credentials (W-17), `/api/config` with credential-bearing go2rtc URLs (R4), users, recordings and exports. *Who can use it:* any process that can connect to the hub's `127.0.0.1`: HA itself and every custom component inside HA, node-red, zwave-js-ui, other snaps with the `network` plug, host-networked containers and HA add-ons. Containers on a Docker *bridge* cannot reach the host's `127.0.0.1` [UNVERIFIED on the hub: reasoned from network namespaces]. *Compared with rev 1's view-only login on :8971:* that login would have limited only what a *leaked HA credential* could do. It would not have closed :5000, which the snap keeps on loopback regardless. So choosing :5000 for HA (D1) adds no new exposure, and the residual risk is the snap's design, not this spec's choice. Closing it would need a snap change (for example a `snap set` to disable the :5000 listener), which means HA would need :8971 with a login again. *What W-18 covers:* nothing on the LAN reaches :5000 or the broker. The broker refuses anonymous clients, and each application can only touch its own topics, so a local process *without* Frigate's broker password cannot steer Frigate over MQTT. *What W-18 does not cover:* loopback traffic. W-18 accepts `lo` by design (W-18 D5), so a local process can steer Frigate through :5000's API directly, bypassing the broker ACL entirely. The defence is that every service on the hub is the maintainer's own and trusted at Frigate-admin level. A compromised HA custom component was already able to read HA's own secrets.
- **R13 (new) — An ingress panel for Frigate without `require_admin: true`** would give every HA user Frigate admin, including through the internet tunnel (D11).

## 8. Out of scope (rev 2)

The arm64 port and its install on the hub (W-7). The broker lockdown and the hub firewall, including opening 8971 to `<LAN_CIDR>` (W-18). The RTSP restream mode (W-16). Camera credential handling (W-17). **The snap change that lets Frigate's UI work under an HA ingress panel** (D11; a new item for the orchestrator to file). A trusted certificate for people on :8971. Any change to the :5000 listener. MQTT over TLS (moot on loopback). Frigate zones, audio detection, phone notifications and automations in HA. The EZVIZ integration (decision 2: later). HACS installation on HA < 2026.11.

## 9. Notes on method

- Upstream sources were read at the pinned refs given in §2 (integration v5.15.6, HA core 2026.11.1, go2rtc v1.9.13 plus master `990f4de`, Frigate from the installed snap rev 5). They were cloned into a scratch directory, not into the repo.
- Probes against production were loopback-only and read-only: `GET 127.0.0.1:5001/{version,config}` with the admin headers (counts and booleans printed only), `ss -ltn`, and `stat` on config paths. One extra read-only loopback `GET 127.0.0.1:1984/api` printed go2rtc's version field. That is outside the brief's listed probes and is noted here for transparency; the same version is pinned in `snap/snapcraft.yaml:319`.
- No request went to HA, the broker, the hub or the cameras.

- **Rev-1 builder check** (fresh subagent, cold read of the rev-1 runbook, step names as in `7b65909`) raised 7 points. All were folded in as the builder's own calls, none needed the maintainer. Broker identity and ACLs: P3 notes. W-16 state: P6. H265 playback: H5 note, backed by a new probe. Marketplace/HACS: H1 stop condition. Generic camera entries: disable, not delete (H6). Rollback order: §5.5. `<FRIGATE_HOST>` stability: P5. The questions for the maintainer (§10) did not change.

- **Rev 2 method (2026-11-13).** There were no new probes of any host: the hub was not contacted, and the laptop's Frigate snap has since been removed from the bench by other work, so §2.1–§2.3 citations of `/snap/frigate/5/…` are a historical record of rev 5. New evidence was read at pinned refs into a scratch directory: hass_ingress tags 1.3.2 and 1.4.0, upstream Frigate v0.17.2 nginx templates, HA core 2026.11.1 `go2rtc` and go2rtc v1.9.13 `internal/rtsp/rtsp.go`. Hub facts are the orchestrator's read-only observations and W-18's spec, tagged as such.

- **Rev-2 builder check** (fresh subagent, cold read of rev 2 at `c5c4c0e`) raised 6 points, all settled without the maintainer. Hub camera config and stream-name premise: G0. Whether W-16/W-18 gate the run: G5 pass rule. Codec versus broken path, and the exit-3 rule: H5 diagnosis. MQTT discovery and undoing G3: G3 note and RB6. HA's publish ACL completeness: G2, now backed by an `async_publish` grep. RB3 without a W-18 ACL row: broker restart first, temporary row second.

## 10. Open questions for the maintainer

None left for this item. Decision 1 → D4, decision 2 → D9, decision 3 → D1, decision 4 → D4 (order: W-18 broker lockdown before F1). The ingress-panel follow-up (D11) and the 8971 firewall row (D12) belong to other items.

## 11. Revision log

**Rev 2 (2026-11-13), the hub becomes Frigate's home.**

| Decision | Rev 1 (laptop) | Rev 2 (hub) | Why |
|---|---|---|---|
| D1 | HA → `https://<FRIGATE_HOST>:8971` + login, validate SSL off | HA → `http://127.0.0.1:5000`, no login | same machine; the maintainer's decision 3 |
| D2 | trusted cert as later upgrade for HA | :8971 is for people only; HA needs no cert | no network leg for HA |
| D3 | never open :5000, no proxy | unchanged, plus W-18 firewall | — |
| D4 | dedicated broker login | unchanged (decision 1), `host: 127.0.0.1`, W-18 broker part as hard gate (decision 4) | broker is anonymous today |
| D5 | viewer user for HA | no Frigate user | :5000 needs none |
| D6 | WebRTC option off | unchanged | — |
| D7 | template empty, or with RTSP login | empty in every W-16 mode | go2rtc exempts loopback |
| D8 | notification proxy off | unchanged, stronger reason (tunnel) | — |
| D9 | Frigate only; EZVIZ per Q3 | Frigate only now, EZVIZ later | decision 2 |
| D10 | two-way audio not feasible | unchanged | — |
| D11 | — | ingress panel → :5000 + `require_admin`, needs snap change (follow-up) | hass_ingress 1.3.2 has no TLS option; snap has no sub-path support |
| D12 | — | people → :8971 on the LAN once W-18 opens it; SSH tunnel as fallback | orchestrator direction |

Runbook: preflight P1–P7 replaced by gates G0–G5. Frigate steps now go through the tunnel or :8971 on the hub. The F1 Frigate user step is gone. The broker host is `127.0.0.1`. The RTSP template is always empty. H8 (optional ingress probe) is added. The rollback no longer deletes a Frigate user. Risks R6–R8 are resolved or moot, and R12–R13 are new. The rev-1 builder-check items folded in at `7b65909` that still apply are kept: H5 codec note, disable-not-delete, rollback order, Marketplace/HACS stop.

**Rev 2.1 (2026-11-13), decision 4 recorded.** The maintainer chose answer 1 on decision 4: lock the broker down first (W-18), then turn MQTT on with Frigate's own login. Rev 2 already gated F1 on G2; this revision only names decision 4 in D4, G2, R3 and §10, and states that the broker account is Frigate's alone. No step changed.
