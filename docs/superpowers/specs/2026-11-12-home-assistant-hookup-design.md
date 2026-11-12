# Home Assistant hookup — Frigate entities over MQTT + HTTPS, no duplicate cameras, two-way audio verdict (W-15)

**Date:** 2026-11-12 · **Class:** spike (research spec + operator runbook; no snap code change, no build) · **Branch:** `spec/home-assistant-hookup`
**Status:** draft for Joachim's review. Nothing in the runbook is applied to production without his go.

Joachim's questions (2026-11-12): are the cameras on a secure connection; can these two cameras do two-way audio in Home Assistant 2026.11; must the cameras be added both in Home Assistant and in Frigate to use the Frigate integration, or will that produce duplicates?

Placeholders used throughout (the repo is public): `<FRIGATE_HOST>` (the laptop running the Frigate snap, as the hub reaches it on the LAN), `<BROKER_HOST>` (the MQTT broker on the hub), `<MQTT_USER>`/`<MQTT_PASSWORD>` (the broker account Frigate uses), `<HA_FRIGATE_USER>`/`<HA_FRIGATE_PASSWORD>` (the Frigate login Home Assistant uses), `<RTSP_USER>`/`<RTSP_PASSWORD>` (the go2rtc restream login, only if W-16 adds one), `<cam>` (a Frigate camera name), `<obj>` (a tracked object label).

Evidence tags: **[VERIFIED: how]** = checked in this session, how is stated; **[UNVERIFIED]** = not checked, reason given.

---

## 1. Goal and exit

**Goal.** Home Assistant (HA) on the hub shows both Frigate cameras and Frigate's detections as entities: a live camera, person occupancy, counts, the latest snapshot image and on/off switches. All of it comes in through the Frigate integration. Frigate gets MQTT, and HA talks to Frigate only over the authenticated HTTPS UI port. No camera is added to HA a second time. The spec also gives an honest, evidence-based verdict on two-way audio with these two EZVIZ cameras.

**Exit (for the runbook once Joachim says go).** Each check is visible from his phone:
1. In HA, MQTT "Listen to a topic" on `frigate/available` shows `online`.
2. HA › Devices shows one *Frigate* server device and exactly two Frigate camera devices.
3. `camera.<cam>` plays live in HA for both cameras.
4. Walking in front of a camera turns `binary_sensor.<cam>_<obj>_occupancy` on and updates `image.<cam>_<obj>`.
5. Turning a Frigate switch off and on in HA (for example `switch.<cam>_detect`) is reflected in Frigate's UI.

**Answers in one paragraph (details in §3–§6):**
- **Secure connection:** camera → Frigate is plain RTSP on the LAN, so it is not encrypted. Frigate → browser is HTTPS on :8971 with a login. The go2rtc restream on :8554 is plain RTSP with no login today, which is W-16's subject.
- **Duplicates:** **no, do not add the cameras to HA separately.** The Frigate integration creates its own camera entities and pulls video from Frigate's restream, not from the cameras. If you also add them (EZVIZ or generic camera), you get a second device and a second camera entity for each physical camera. HA does not merge them.
- **Two-way audio:** **not possible with these cameras by any local route we can find.** Neither camera advertises an RTSP/ONVIF back-channel, the ISAPI talk port is closed, and no open-source client speaks EZVIZ's own talk protocol. HA 2026.11's talk button is offered only to Matter and Reolink cameras, and the Frigate integration does not declare talk support.

## 2. Evidence

### 2.1 What runs today (production host, read-only loopback probes, 2026-11-12)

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
- **Live video source** (`camera.py:239-257, 259-290`): the integration gives HA the stream `rtsp://<host-of-url>:8554/<stream>`, where `<stream>` is the camera's **first `live.streams` value** if that value is a go2rtc stream. That is our case, verified for both cameras. If an **RTSP URL template** is set in Options, it is rendered with Jinja2 over the camera's config dict instead (`:240-252`). HA then pulls that RTSP itself (its built-in go2rtc/stream component), so **HA needs :8554 reachable from the hub.** Stills (`camera_image`) come over the authenticated API instead. [VERIFIED: read]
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

## 3. Locked decisions

- **D1 — HA reaches Frigate at `https://<FRIGATE_HOST>:8971` with a Frigate login and "Validate SSL" OFF.** *Reason:* it works today with zero snap changes, because the integration supports login and JWT refresh (§2.4). The traffic is encrypted (TLS 1.3) and Frigate's auth stays enforced. The cost is that, with validation off, a LAN attacker able to MITM the hub→laptop leg could capture the HA Frigate login. That is the same LAN trust level the cameras' plain RTSP already relies on, so it is accepted for now. A trusted cert (D2) removes it later without redoing anything else.
- **D2 — A trusted certificate is the upgrade path, not a prerequisite.** *Reason:* the snap already serves whatever `fullchain.pem`/`privkey.pem` sits in `$SNAP_DATA/letsencrypt/live/frigate/` and reloads nginx within about 60 s (certsync, M5 design; README "self-signed certificate" section). But HA has no custom-CA option, so a private CA does not help. Only a publicly trusted cert (Let's Encrypt via DNS-01, since :8971 is LAN-only) whose name matches `<FRIGATE_HOST>` would let D1 flip validation on. That needs a DNS name, DNS-01 automation and a root-owned deploy hook into the snap's data dir, which is a separate item.
- **D3 — Port :5000 is never opened to the LAN, and no reverse proxy is added.** *Reason:* :5000 is anonymous admin by design (Frigate trusts `X-Server-Port: 5000`), and the configure hook refuses `ports.https=5000` for exactly this reason (`snap/hooks/configure:14-21`). A proxy *to* :5000 would recreate that exposure. A proxy on the hub *to* :8971 still has the same self-signed leg, so it adds a component without removing D1's trade-off.
- **D4 — Enable MQTT in Frigate against the hub broker, with a dedicated broker account for Frigate, typed by Joachim in Frigate's config editor. Defaults `topic_prefix: frigate`, `client_id: frigate`.** *Reason:* the integration hard-depends on MQTT (§2.4) and the snap allows the outbound connection (§2.2). A dedicated account can be revoked without touching HA's own broker login. The defaults are unique while this is the only Frigate on the broker, and HA learns the prefix from Frigate automatically.
- **D5 — A dedicated Frigate user for HA, role `viewer`.** *Reason:* `/api/stats`, `/api/config`, events, reviews, recordings and live view need only an authenticated user or camera access (`frigate/api/app.py:85,115`; `media.py:629`), and HA's switches act over MQTT, not the API. Only the integration's *services* "retain event", "create/end event" and some exports need `admin` (`frigate/api/event.py:1001,1268,1740`). Viewer limits the damage if HA's stored password leaks: no config edits, no user management. If those services are wanted later, change the user's role to admin.
- **D6 — The integration's "Enable WebRTC" option stays OFF, and live video uses the default RTSP path.** *Reason:* the option looks up the go2rtc stream by *camera name*, and none of our go2rtc streams carries a camera name (§2.4). The RTSP path selects the right stream automatically.
- **D7 — RTSP URL template: empty while :8554 has no login, otherwise `rtsp://<RTSP_USER>:<RTSP_PASSWORD>@<FRIGATE_HOST>:8554/{{ live.streams.values() | first }}`.** *Reason:* with the template empty, the integration already builds `rtsp://<FRIGATE_HOST>:8554/<first live stream>`. If W-16 adds a restream login, only the userinfo needs adding. The Jinja expression reproduces the integration's own stream choice: checked against the real config shape for both cameras with jinja2 3.1.2 (`template_matches_integration_default=True` ×2). HA's bundled jinja2 version was not checked.
- **D8 — Integration options: notification proxy OFF, media browser ON.** *Reason:* the proxy serves event images and clips without HA authentication, forever by default (§2.4). It exists only so phone notifications can embed images. If Joachim later wants such notifications, turn it on with `notification_proxy_expire_after_seconds` set (for example 3600).
- **D9 — Frigate is the only HA path to these cameras.** *Reason:* the integration provides the camera entity, detections and switches, and pulls video from Frigate's restream, so the cameras serve one RTSP client instead of two. Adding EZVIZ or generic camera only duplicates devices (§2.6). An EZVIZ cloud integration is added only if Joachim wants the camera-side controls (Q3), and then its camera entities are disabled.
- **D10 — Two-way audio is declared not feasible for these two cameras, and no further engineering is planned.** *Reason:* see the §6 verdict table. Every working route needs a back-channel the cameras do not expose locally, and HA's talk button is not offered to Frigate cameras anyway.

## 4. Options considered (HA → Frigate URL/TLS)

| Option | What | Works today? | Trade-off | Verdict |
|---|---|---|---|---|
| (a) `:8971` + login, validate SSL off | integration's built-in login (§2.4) | yes, no snap change | encrypted, authenticated; no server-identity check on the LAN leg | **chosen (D1)** |
| (a′) `:8971` + login, validate SSL on, self-signed | — | **no**, chain untrusted and no custom-CA field | — | rejected |
| (b) trusted cert (Let's Encrypt DNS-01) + validate SSL on | operator drops cert into `$SNAP_DATA/letsencrypt/live/frigate/`; certsync reloads | yes once a cert exists | needs DNS name, DNS-01, a renewal deploy hook into a root-owned snap dir; HSTS means an expired cert hard-fails browsers (`docs/m5-findings.md:150-151`) | **later upgrade (D2)** |
| (b′) private CA | — | no, HA cannot be told to trust it via the integration | — | rejected |
| (c1) reverse proxy → `:5000` | — | — | exposes anonymous admin | **rejected (D3)** |
| (c2) reverse proxy on hub → `:8971` | — | yes | extra component; proxy→Frigate leg is still self-signed | rejected |
| (d) `http://<FRIGATE_HOST>:5000` (integration default) | — | no, :5000 is loopback-only by design | — | rejected |

**RTSP for both W-16 outcomes:**
- *:8554 stays open:* template empty. HA pulls `rtsp://<FRIGATE_HOST>:8554/<stream>` unauthenticated.
- *:8554 gets a go2rtc RTSP login:* set the D7 template. The credentials live in HA's config entry options, in plaintext, in HA's `.storage` (risk R2).
- *:8554 made loopback-only:* **HA live video breaks** (stills keep working over :8971). The only alternative is the WebRTC option, which needs a go2rtc stream named exactly like each camera (D6) and a working ICE path to :8555. That is a Frigate config change for W-16 to weigh, so it is flagged to W-16 and not decided here. [UNVERIFIED: an alias stream was not tested]

## 5. Operator runbook

Order matters: steps P → F → H. Every step is reversible (§5.5). Nothing here is run by an agent.

### 5.1 Pre-flight (read-only, phone browser on HA)

| # | Do | Pass when |
|---|---|---|
| P1 | HA › Settings › About: note the HA version | **≥ 2026.3.0** (integration minimum). On **≥ 2026.11** the store is *Settings › Marketplace*; before that, HACS |
| P2 | HA › Settings › Devices & services: is **MQTT** listed and not in error? | MQTT present and connected to the hub broker. If absent: *Add integration › MQTT*, broker `<BROKER_HOST>`, port 1883, HA's own broker login. Then re-check |
| P3 | On the broker, create an account for Frigate (`<MQTT_USER>`/`<MQTT_PASSWORD>`) with publish/subscribe on `frigate/#`. Skip if the broker allows anonymous clients, and then omit `user`/`password` in F2 | account exists. [UNVERIFIED: broker product and ACL syntax unknown to this spec] |
| P4 | HA › Settings › Devices & services: is an **EZVIZ** or **Generic camera** entry already present for these cameras? | Note it for H6 |
| P5 | Fix the value of `<FRIGATE_HOST>`: a **DHCP-reserved IP** for the laptop, or a LAN hostname the hub resolves. *(Builder check; my call.)* | the same value opens `https://<FRIGATE_HOST>:8971` on the phone. It feeds both the integration URL and, through it, the RTSP URL (§2.4), so a later address change silently breaks live view |
| P6 | Note W-16's outcome for :8554: open without login, login (have `<RTSP_USER>`/`<RTSP_PASSWORD>` ready), or loopback-only. If loopback-only, **stop and raise it**, because HA live video cannot work (§4, R6) | outcome known before H3 |
| P7 | Reachability from the laptop (Joachim at the laptop terminal): `nc -zv <BROKER_HOST> 1883` | `succeeded`. If it fails, F4 will fail silently (§2.3); fix the network first |

**Broker notes for P3** *(builder check)*. The hub's HA is the `home-assistant-snap` (HA OS's Mosquitto add-on does not apply), and the broker answering on 1883 is presumably the `nanomq` snap from the sibling repo. [UNVERIFIED: hub not inspected.] So P3 is done in the broker's own config at the hub, not from the phone. **If the broker uses ACLs,** HA's existing broker account also needs subscribe on `frigate/#` and publish on `frigate/+/+/set` (switches, numbers, camera on/off). Without that, H7 fails with no visible error.

### 5.2 Frigate side (laptop; Frigate UI `https://<FRIGATE_HOST>:8971`, admin login)

| # | Do | Verify (phone) |
|---|---|---|
| F1 | Frigate UI › Settings › Users › *Add user*: `<HA_FRIGATE_USER>`, strong `<HA_FRIGATE_PASSWORD>`, role **viewer** (D5). [UNVERIFIED: exact menu labels in 0.17 UI] | user listed with role viewer |
| F2 | Frigate UI › Config editor: **replace** the existing `mqtt:` block (today `enabled: False`) with the block below, then **Save & Restart** | UI comes back within about 1–2 min. The frigate app is `restart-condition: always` so the UI restart works (`snap/snapcraft.yaml` frigate app comment) |
| F3 | Frigate UI › System › Logs › Frigate: look for `Unable to connect to MQTT server` or `MQTT disconnected` | none present. **This alone does not prove a connection** (§2.3: an unreachable broker is silent) |
| F4 | **The real check:** HA › Settings › Devices & services › MQTT › *Configure* › *Listen to a topic* `frigate/available` › Start listening | a retained message `online` arrives immediately. Then also listen to `frigate/#` and see `frigate/<cam>/…/state` topics |

```yaml
mqtt:
  enabled: true
  host: <BROKER_HOST>
  port: 1883
  user: <MQTT_USER>          # omit both lines if the broker is anonymous
  password: <MQTT_PASSWORD>
  # topic_prefix: frigate    # default; change only if another Frigate uses this broker
  # client_id: frigate       # default; must be unique among the broker's clients
```

If F4 fails: an auth ERROR in F3 means fix P3/F2 credentials. Silence in F3 means a host/port/firewall problem between the laptop and `<BROKER_HOST>:1883`.

### 5.3 Home Assistant side (hub; phone browser on HA, admin)

| # | Do | Verify |
|---|---|---|
| H1 | Install **Frigate** (v5.15.6 or newer): Settings › Marketplace (HA ≥ 2026.11) or HACS › Integrations › search "Frigate" › Install. Restart HA if prompted. [UNVERIFIED: listing in the 2026.11 Marketplace catalogue, expected since it was in the HACS default list.] **If HA < 2026.11 and HACS is not installed, stop here.** Installing HACS on the snap is its own task (the snap's README points to a companion HACS snap), and this runbook does not cover it | "Frigate" appears under *Add integration* |
| H2 | Settings › Devices & services › *Add integration* › **Frigate**: URL `https://<FRIGATE_HOST>:8971`, **Validate SSL: off**, username `<HA_FRIGATE_USER>`, password `<HA_FRIGATE_PASSWORD>` (D1, D5) | the flow finishes without `cannot_connect`. A `cannot_connect` with validate SSL on is the expected failure of option (a′) |
| H3 | Frigate entry › *Configure* (options): **Enable WebRTC: off** (D6); **RTSP URL template:** empty, or the D7 template if W-16 added a restream login; **Notification proxy: off** (D8); media browser: on | options saved; the integration reloads |
| H4 | Settings › Devices: the Frigate server device plus **2** camera devices | exactly 2 camera devices from Frigate |
| H5 | Open `camera.<cam>` for each camera | live video plays on the phone. Then walk in front: `binary_sensor.<cam>_<obj>_occupancy` → on, `image.<cam>_<obj>` updates, `sensor.<cam>_<obj>_count` ≥ 1. **If the still picture updates but live video stays black, that is the codec, not the setup** (see H5 note): it is not a rollback trigger. Try another browser/device and record the result |
| H6 | If P4 found an EZVIZ entry: keep it only if its controls are wanted (Q3), and **disable its camera entities** (Settings › Entities › select › Disable). For *Generic camera* entries of these cameras, **disable** their entities too. Do not delete them, because deleting cannot be undone without their RTSP URL *(builder check; my call)* | only Frigate's `camera.` entities remain enabled for the two cameras |
| H7 | Toggle `switch.<cam>_detect` off, then on | Frigate UI shows detect toggled for that camera, which proves the MQTT command path |

**H5 note — the stream HA gets is H265 + AAC.** For both cameras, the first `live.streams` entry (the one HA pulls, §2.4) is a single direct camera source, with no `ffmpeg:` transcode, no `#video=h264` and no `#audio=opus`. [VERIFIED: loopback `/config` probe, counts only.] So HA receives the cameras' native H265 video and AAC audio. Whether a phone browser plays H265 in HA's player (WebRTC through HA's go2rtc, or HLS) depends on the browser and the hardware decoder. Expect **no live audio** over WebRTC, because WebRTC carries Opus and not AAC. [UNVERIFIED: HA's player behaviour was not exercised.] If H265 does not play, the remedy is a follow-up for Frigate's config: point HA at an H264 stream via the D7 template (a go2rtc `ffmpeg:…#video=h264#audio=opus` stream) or reorder `live.streams`. It is out of scope here.

### 5.4 Not to do
Do not use :5000. Do not enable "Enable WebRTC". Do not share HA *Download diagnostics* for the Frigate integration without redacting go2rtc stream URLs (R4). Do not add the cameras again through Generic camera.

### 5.5 Rollback (run in this order; any prefix leaves a consistent state)

Order matters *(builder check)*. RB2 must come before RB3, or Frigate republishes the retained topics on its next reconnect. RB2 must also come before RB5, or Frigate loops on auth errors.

| # | Undo |
|---|---|
| RB1 | HA › Devices & services › Frigate › ⋮ › *Delete*. Then Marketplace/HACS › Frigate › *Remove*. Restart HA. This removes all Frigate devices and entities |
| RB2 | Frigate Config editor: set `mqtt: enabled: false` (or restore the one-line block) › Save & Restart |
| RB3 | Clear retained topics on the broker: every `frigate/#` topic, **including retained snapshot JPEGs** `frigate/<cam>/<obj>/snapshot`. From the phone: HA › MQTT › *Configure* › listen to `frigate/#` to list them, then *Publish a packet* with an empty payload and **retain on**, one topic at a time. From the laptop: MQTT Explorer's "delete retained". [UNVERIFIED: whether HA's publish form exposes a retain toggle in the hub's HA version; if not, use the laptop route] |
| RB4 | Frigate UI › Users: delete `<HA_FRIGATE_USER>` |
| RB5 | Broker: delete `<MQTT_USER>` |
| RB6 | If an EZVIZ entry's camera entities were disabled in H6, re-enable them |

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

**One optional test for Joachim (harmless and reversible, not done by an agent):** open the EZVIZ phone app, open each camera's live view and press the talk/microphone button. If audio comes out of the camera, the hardware supports talk-back, but only through EZVIZ's cloud. That answers "can they talk at all". It does not change the HA verdict. If a future firmware adds ONVIF, the orchestrator can re-read go2rtc's producer media list on loopback and check for a `sendonly` audio track. That is the only signal that would reopen this.

## 7. Risks

- **R1 — Credentials in Frigate's `config.yml`.** The broker password is stored in plaintext in a `0600 root:root` file (§2.1). It is readable in the Config editor by Frigate admins and is stripped from `/api/config` (`frigate/api/app.py:122-123`). Accepted: it is the same posture as the camera RTSP credentials already in that file.
- **R2 — Credentials in HA.** The Frigate login (D5) and, in the login case, the RTSP restream login (D7) are stored in plaintext in HA's `.storage` config entries. The `viewer` role limits the first.
- **R3 — MQTT on 1883 is plaintext.** Broker credentials, detections and the retained **snapshot JPEGs** cross the LAN unencrypted. Frigate supports MQTT TLS (`tls_ca_certs` etc., §2.3) if the broker offers 8883. That is out of scope here, and the CA file would have to sit under a snap-readable path.
- **R4 — Camera passwords reach HA.** Frigate's `/api/config` exposes go2rtc stream sources with camera credentials to *any* authenticated user, including the `viewer` HA user (§2.1). The integration's diagnostics do not redact them (§2.4). This is an upstream Frigate behaviour and is reported here, not fixed. Do not share diagnostics. Consider an upstream issue.
- **R5 — Retained messages outlive Frigate.** `frigate/available` and the state topics stay `online`/stale on the broker until cleared. After an unclean stop, the last will (`offline`) covers availability, but snapshot JPEGs stay retained (RB3).
- **R6 — HA needs :8554 from the hub** for live video (§2.4). Any W-16 decision that removes LAN access to :8554 breaks HA live view (§4).
- **R7 — No certificate pinning.** With validate SSL off, HA would accept any certificate, including an attacker's (D1). The integration has no pinning option.
- **R8 — Self-signed cert expiry (365 d, no auto-renew).** It does not affect HA while validation is off. It would hard-fail under D2 if a trusted cert lapses.
- **R9 — Notification proxy** (if later enabled): unauthenticated access to event media, by event id, while not expired (D8).
- **R11 — H265 live view in HA** may not play on every phone browser, and live audio (AAC) likely does not carry over WebRTC (H5 note). Detections, images and switches are unaffected.
- **R10 — MQTT path never exercised in this snap** (§2.2). F3/F4 is the first runtime observation. An AppArmor denial is not expected, because `network` covers inet stream sockets, but it is unproven.

## 8. Out of scope

Changing the go2rtc restream (:8554) login or bind (that is **W-16**). Any snap code, plug or hook change. Building or deploying a snap. MQTT over TLS. A trusted certificate (D2 follow-up). Frigate zones, audio detection, phone notifications and automations in HA. The HA EZVIZ integration's setup itself. An upstream Frigate issue about R4. Any change on the hub other than the runbook's UI steps.

## 9. Notes on method

- Upstream sources were read at the pinned refs given in §2 (integration v5.15.6, HA core 2026.11.1, go2rtc v1.9.13 plus master `990f4de`, Frigate from the installed snap rev 5). They were cloned into a scratch directory, not into the repo.
- Probes against production were loopback-only and read-only: `GET 127.0.0.1:5001/{version,config}` with the admin headers (counts and booleans printed only), `ss -ltn`, and `stat` on config paths. One extra read-only loopback `GET 127.0.0.1:1984/api` printed go2rtc's version field. That is outside the brief's listed probes and is noted here for transparency; the same version is pinned in `snap/snapcraft.yaml:319`.
- No request went to HA, the broker, the hub or the cameras.

- **Builder check** (fresh subagent, cold read of the runbook) raised 7 points. All were folded in as the builder's own calls, none needed Joachim. Broker identity and ACLs: P3 notes. W-16 state: P6. H265 playback: H5 note, backed by a new probe. Marketplace/HACS: H1 stop condition. Generic camera entries: disable, not delete (H6). Rollback order: §5.5. `<FRIGATE_HOST>` stability: P5. The questions for Joachim (§10) did not change.

## 10. Open questions for Joachim (asked in the item's Q&A)

- **Q1** — Go ahead with D4 (MQTT on, a dedicated broker account for Frigate)?
- **Q2** — Accept D1 (:8971, validate SSL off) now, with D2 (trusted cert) as a later item?
- **Q3** — Frigate only (D9 default), or also the EZVIZ cloud integration for camera-side controls, with its camera entities disabled?
