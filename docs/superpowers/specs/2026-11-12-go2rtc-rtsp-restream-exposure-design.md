# W-16 Design Spec: go2rtc RTSP restream on :8554 is reachable from the LAN without a login

**Status:** draft for review. The decisions marked *pending Q1/Q2* wait for Joachim's answers on the W-16 card.
**Date:** 2026-11-12
**Branch:** `spec/go2rtc-rtsp-restream-exposure` (from `origin/main` at `a39bfb0`)
**Evidence base:** the go2rtc sources at tags `v1.9.13` (shipped, sha256-pinned in `snap/snapcraft.yaml:315-321`) and `v1.9.15` (latest tag), and master at `990f4de` (2026-11-05). The Frigate sources at `v0.17.2` (shipped, `snap/snapcraft.yaml:418`), at `v0.18.0`, `v0.18.1` and `v0.18.2`, and on `dev` at `b2f5315` (2026-11-12). The Home Assistant Frigate integration (`blakeblackshear/frigate-hass-integration`, default branch at `8e32f2c`, 2026-11-05). This repository. Read-only loopback probes on the production host (2026-11-12).

**Classification: bounded.** The change is confined to the go2rtc start path (`go2rtc-run` and `go2rtc-config-gen.py`), one snap option in the configure hook, and one small on-demand app. There is no new daemon, no new interface or plug, and no change to the four-daemon architecture or to config ownership (config.yml stays operator-owned). It is snap-affecting, so it goes through spec, plan, worktree, review and a Store revision. It is not a spike: every mechanism below is proven from source. What is still open is policy (Q1/Q2) and runtime verification.

Claim tags: **[VERIFIED: how]** means checked in this session by the stated means. **[UNVERIFIED]** means inferred, or not exercised at runtime.

---

## 1. Goal and exit

**Goal.** A Frigate snap install must not, by default, let an anonymous client on the LAN do any of these:
- watch the camera restreams on `:8554`;
- push a stream into one of them (RTSP `ANNOUNCE`);
- send audio to a camera through the restream's backchannel.

Frigate's own loopback consumers, the probes and the smoke gate must keep working unchanged. Home Assistant, on a separate machine, must still be able to get live video with a documented, one-time step.

**Exit.**
1. The snap change passes the VM gate assertions V1–V12 (§7) on `m8-gate`.
2. It is released to `latest/edge`.
3. On the production host the nvr-safe gate passes, including the new read-only V12 assertion: anonymous DESCRIBE on the host's own non-loopback address returns `401`.
4. Until then, the production host can be closed without a snap change by using the operator-only runbook (Appendix A), if Joachim chooses that (Q2).

---

## 2. Evidence

### E1. What the shipped config exposes today
- `spike/config/go2rtc.yaml.in:14-15` sets `rtsp: listen: ":8554"`, which is all interfaces, with no `username`/`password`. **[VERIFIED: file read]**
- `go2rtc-config-gen.py` deep-merges the operator's `config.yml` `go2rtc:` section over that baseline (`:121-146`). It forces only `api.listen` back to loopback (`:148-158`). `rtsp.*` and `webrtc.*` pass through untouched. **[VERIFIED: file read, plus the generator run on synthetic configs, see E9]**
- On the production host, listeners are on all interfaces for `:8554`/tcp, `:8555`/tcp and `:8971`/tcp, and on loopback only for `:1984`, `:5000` and `:5001`. **[VERIFIED: `ss -Htln`, addresses classified, none printed]**
- An anonymous loopback `DESCRIBE rtsp://127.0.0.1:8554/test` returns `RTSP/1.0 200 OK`. An unknown stream name returns `404`. **[VERIFIED: raw `/dev/tcp` probe in this session]** The orchestrator's earlier 200 on a camera stream was also a loopback probe. **E2 shows why a loopback probe cannot tell whether auth is on.**
- **Non-loopback re-test (orchestrator, 2026-11-12 ~23:05 CET):** a raw anonymous `DESCRIBE` sent from the production host to its **own LAN address** (so the TCP peer is not loopback, E2) for the `test` and `testclip` streams returned `RTSP/1.0 200 OK` for both, with no `WWW-Authenticate` header. This is the check the loopback probe above could not be: anonymous RTSP is open to non-loopback peers on the production host today. Camera streams could not be used for it, because both cameras refused RTSP (`:554`) from 21:18 CET and every camera stream answered `404`. **[VERIFIED: raw `/dev/tcp` probe, status lines only]**
- Fresh installs are therefore anonymous-on-LAN by default. Docker Frigate differs here: there the operator must publish `8554` explicitly (`-p`/`ports:`). A snap with `network-bind` listens on the host's interfaces directly, with no port-mapping step. **[VERIFIED for the snap: `snap/snapcraft.yaml:81-85` plugs `[network, network-bind]`; Docker behaviour per upstream compose docs, UNVERIFIED in this session]**

### E2. What go2rtc `rtsp.username`/`rtsp.password` do (v1.9.13, unchanged through v1.9.15 and master)
- **Loopback is exempt.** `internal/rtsp/rtsp.go:72-75`:
  ```go
  // skip check auth for localhost
  if conf.Mod.Username != "" && !conn.RemoteAddr().(*net.TCPAddr).IP.IsLoopback() {
      c.Auth(conf.Mod.Username, conf.Mod.Password)
  }
  ```
  Every client whose TCP peer address is not loopback is challenged. That includes a process on the host itself that connects to the host's own LAN address. `IsLoopback()` covers `127.0.0.0/8` and `::1`. **[VERIFIED: source read]** Frigate's docs say the same (`docs/docs/configuration/restream.md:35-45` at v0.17.2, and line 49 at v0.18.2: "This does not apply to localhost requests").
- **The challenge covers every method on the connection.** `pkg/rtsp/server.go:50-65` validates before the method switch, so OPTIONS, DESCRIBE, ANNOUNCE, SETUP, PLAY and RECORD are all gated. A request with no `Authorization` header gets `401` and the loop continues (the ffmpeg first-request case, `:59-63`). A wrong header gets `401` and the connection closes with `FailedAuth`. **[VERIFIED: source read]**
- **Basic only, compared in clear.** The server always answers `Www-Authenticate: Basic realm="go2rtc"` (`server.go:53`). `pkg/tcp/auth.go:88-104` `Validate` compares the incoming header string against `"Basic " + base64(user:pass)`. There is no Digest on the server side. The comparison is plain `==`, not constant-time. RTSP on `:8554` has no TLS listener. So the credential and the video both cross the LAN in clear: a login stops casual LAN viewers, not an on-path sniffer. **[VERIFIED: source read; `diff` of `internal/rtsp/rtsp.go`, `pkg/rtsp/server.go` and `pkg/tcp/auth.go` between v1.9.13, v1.9.15 and master shows only two added AAC backchannel codecs in rtsp.go]**
- **More than viewing is anonymous today.** An anonymous LAN client can:
  - DESCRIBE/PLAY any stream (`rtsp.go:164-226`);
  - ANNOUNCE a producer into any existing stream name (`rtsp.go:228-252`, `stream.AddProducer`);
  - request `?backchannel=1`, which adds a recvonly audio track to its consumer so audio flows towards the camera (`rtsp.go:189-203`).

  The source shows these paths exist. **[VERIFIED: source read]** Whether an ANNOUNCEd producer would be served to Frigate in place of a silent camera, and whether these cameras accept backchannel audio, has not been exercised. **[UNVERIFIED]**
- **Failed logins are logged without secrets.** `rtsp.go:257-258` logs `[rtsp] failed authentication` with `remote_addr` only. `app.Info["rtsp"]` exposes the module config with `json:"-"` on username/password (`rtsp.go:22-23,34`), so go2rtc's `/api` info never shows them. **[VERIFIED: source read]**
- **go2rtc substitutes `${VAR}` itself.** `internal/app/config.go:81-82` runs `creds.ReplaceVars` on every config file it loads. `pkg/creds/creds.go:39-53` resolves a name from the config's `env:` storage, then from the file `$CREDENTIALS_DIRECTORY/<name>`, then from the process environment. An unresolved `${NAME}` is left **literally** in place (`creds.go:77`). Resolved values are registered with `creds.AddSecret`, which redacts them from go2rtc's own log writer (`internal/app/log.go:92`). **[VERIFIED: source read]**
- **go2rtc's `/api/config` returns the raw config file.** `internal/api/config.go:19-26`, on `127.0.0.1:1984`, has no auth in this snap. Any local process on the host can read the generated `go2rtc.yaml`, and with it every literal credential in it. **[VERIFIED: source read]** That is an existing exposure. This item does not add to it (D4), and recording it as a follow-up note is proposed (§9).

### E3. What breaks inside the snap when RTSP auth is on: nothing on loopback
- Frigate consumes the restream only as `rtsp://127.0.0.1:8554/<stream>`: the README example, `spike/config/frigate-config.yml:103`, and in Frigate itself only the web UI's camera wizard and editor (`web/src/components/settings/CameraWizardDialog.tsx:193`, `CameraEditForm.tsx:185,245`). No Python code in Frigate v0.17.2 dials `8554`. **[VERIFIED: grep of the v0.17.2 tree]**
- The production host has 2 cameras with 4 ffmpeg inputs, **all 4** via `rtsp://127.0.0.1:8554/…`. The go2rtc section has no `rtsp` key, and `birdseye.restream` is `false`. **[VERIFIED: loopback `GET :5000/api/config`, counts and booleans only]**
- The probes and the smoke gate use loopback only: `spike/bin/vaapi-probe:7` and `tests/spike-smoke.sh:580-581` (ffprobe on `rtsp://127.0.0.1:8554/test`). **[VERIFIED: grep]**
- **Frigate does not inject credentials into input URLs.** The brief's premise that "Frigate is documented to inject credentials" does not hold. Frigate's only handling of `go2rtc.rtsp.username/password` is in upstream's Docker-only `create_config.py:84-92`, which runs `str.format(**FRIGATE_ENV_VARS)` on those two values. The snap's generator deliberately does no `FRIGATE_*` substitution (`go2rtc-config-gen.py:48-51`). Inputs need no credentials, because loopback is exempt (E2). **[VERIFIED: source read]**

### E4. Where an operator-set credential would leak (Frigate)
- **`GET /api/config` returns `go2rtc.rtsp.password` to any logged-in user, the viewer role included.** At v0.17.2, `frigate/api/app.py:115-160`:
  - the route is under `allow_any_authenticated()`;
  - it `model_dump`s the whole config;
  - it pops only `mqtt.password` and `proxy.auth_secret`, and runs only `go2rtc.streams` through `clean_camera_user_pass`.

  `RestreamConfig` is `extra="allow"` with no `EnvString` (`frigate/config/config.py:164-165`), so a literal `rtsp.password` in config.yml is returned verbatim. **[VERIFIED: source read; not exercised, because production has no `rtsp` key, see E3]**
- Upstream fixed this only on `dev`: `_redact_go2rtc_credentials` (`frigate/api/app.py:410,438` at `b2f5315`) redacts `rtsp`/`api`/`mqtt` username/password. It is **absent from v0.18.0, v0.18.1 and v0.18.2**. **[VERIFIED: grep count 0 on each tag's raw `app.py`, with the fetch confirmed by a positive control grep]** So W-14 (the 0.18 upgrade) does not fix it either.
- The production host has 2 Frigate users: 1 admin and 1 viewer. **[VERIFIED: loopback `GET :5000/api/users`, counts only]** A literal password in config.yml would therefore be readable by the viewer account.
- A **placeholder** (`${NAME}`) in a go2rtc setting is not a secret to Frigate: Frigate stores it as the literal string. So the leak disappears if the secret is resolved by go2rtc (E2) rather than written into config.yml (D4).
- `GET /config/raw` (the config editor) is admin-only (`app.py:221`). **[VERIFIED: source read]**
- The Home Assistant integration's diagnostics redact any key named `password` (`custom_components/frigate/diagnostics.py:13-18`). **[VERIFIED: source read]**

### E5. How Home Assistant gets live video
- **Default path.** The HA Frigate integration builds `rtsp://<frigate host>:8554/<go2rtc stream name>` with no credentials (`custom_components/frigate/camera.py:241-257`). The stream name comes from `live.streams` or the go2rtc streams (`:259-288`). With RTSP auth on, HA's stream gets `401` until the operator sets the **RTSP URL template** (an advanced-mode option). The template is rendered with the Frigate *camera* dict only, so `{{ name }}` is the camera name, not necessarily the go2rtc stream name. **[VERIFIED: source read]**
- **WebRTC path.** With the integration's "Enable WebRTC" option, HA posts the SDP offer to `<frigate url>/api/go2rtc/webrtc?src=<camera>` with Frigate auth headers (`camera.py:595-607`). The snap's nginx serves that location behind `auth_request` (`spike/config/nginx/nginx.conf.in:259-265`). This path needs neither `:8554` nor an RTSP credential. Media then flows over `:8555` WebRTC (DTLS-SRTP). **[VERIFIED: source read; not exercised with Joachim's HA]** **But** `src=` is the *camera name*, not the go2rtc stream name. W-15's spec (`spec/home-assistant-hookup` at `b2bbbb5`, §2.4/D6) verified that on the production config no go2rtc stream carries a camera's name, so this option would not find the stream there unless alias streams named after the cameras are added. **[VERIFIED by W-15: read plus config probe; the failure itself UNVERIFIED]** HA features that consume `stream_source` (RTSP), such as HLS fallback, recording or casting, may still want RTSP. **[UNVERIFIED]**
- **W-15 owns the Home Assistant hookup.** Its D7 already specifies the RTSP URL template for the case where W-16 adds a login: `rtsp://<RTSP_USER>:<RTSP_PASSWORD>@<FRIGATE_HOST>:8554/{{ live.streams.values() | first }}`. That template reproduces the integration's own stream choice, which `{{ name }}` does not on this config. Its R6 records that removing LAN access to `:8554` breaks HA live view. It also found that these two cameras expose no RTSP/ONVIF backchannel (W-15 §2.7). So D1's backchannel point is generic and does not apply to the production cameras. **[VERIFIED: W-15 spec read]**
- Nothing was connected to `:8554` at probe time: 0 established peers, loopback or otherwise. **[VERIFIED: `ss -Htn state established '( sport = :8554 )'`, counts only]** Both cameras showed `camera_fps` 0 at probe time. **[VERIFIED: loopback `/api/stats`]** This is consistent with the open M8 finding that the cameras have been silent since 22 Oct, and is unrelated to this item.

### E6. The log-hygiene item (W-11) and how this one sits next to it
The W-11 spec (`spec/boot-order-and-log-hygiene` at `843ce35`, `docs/superpowers/specs/2026-11-11-boot-order-and-log-hygiene-design.md`):
- D9: adds a `sed` stage inside the process substitution on the **exec line** of `go2rtc-run`, scrubbing `://<userinfo>@` → `://***@`;
- D2/D6: adds a pre-exec network wait;
- D8: keeps go2rtc at v1.9.13.

This item touches **only pre-exec lines** of `go2rtc-run`: the credential bootstrap, an `export`, and the generator invocation. It never touches the exec/tee line, and it keeps go2rtc at v1.9.13. The two scrubs complement each other. W-11's sed catches URL userinfo, for example an HA-style URL in a warning. go2rtc's own `SecretWriter` catches the values it resolves through `${…}` (E2). Expect a textual merge on adjacent lines of `go2rtc-run`. Resolve it by adapting to whichever lands first. **[VERIFIED: W-11 spec read]**

### E7. The configure hook today
`snap/hooks/configure:13-38` validates `ports.https`, `tls.*`, `certsync.interval` and `detector`, and restarts **only** `frigate.nginx` and `frigate.certsync` on every `snap set`. go2rtc is not restarted today. **[VERIFIED: file read]**

### E8. Store posture and confinement
No new plug, slot or interface is needed:
- go2rtc already has `network` and `network-bind`;
- the new app reads only `$SNAP_COMMON`, which a strict snap owns.

**[VERIFIED: `snapcraft.yaml` apps/plugs read; AppArmor access to `$SNAP_COMMON` for the new app is UNVERIFIED until V11]** I know of no Store review policy about a snap's default LAN exposure. **[UNVERIFIED]** The posture argument is a quality one: the Store page will say "security cameras", and an anonymous LAN feed is the first thing a reviewer or user would flag.

### E9. The operator can already close it without a snap change
I ran the generator from this branch (system Python 3.12 / PyYAML 6.0.1 in a scratch directory; the snap uses Python 3.11) on three synthetic config.yml files:

| operator `go2rtc:` block | generated `rtsp.listen` | username set | password set | streams | `api.listen` | file mode |
|---|---|---|---|---|---|---|
| `rtsp: {username, password}` + one stream | `:8554` | true | true | operator's + `test`, `testclip` | `127.0.0.1:1984` | 600 |
| `rtsp: {listen: "127.0.0.1:8554"}` | `127.0.0.1:8554` | false | false | `test`, `testclip` | `127.0.0.1:1984` | 600 |
| none | `:8554` | false | false | `test`, `testclip` | `127.0.0.1:1984` | 600 |

**[VERIFIED: generator run, booleans printed]** The repo has no unit tests for the generator; `tests/` holds only the smoke harness. C5 adds them. Two catches:
- The generator runs only when **go2rtc** starts (`go2rtc-run:17-21`). Frigate's "Save & Restart" restarts Frigate, not go2rtc, so `sudo snap restart frigate.go2rtc` is required.
- Upstream's documented placeholder form `"{FRIGATE_GO2RTC_RTSP_PASSWORD}"` is **not substituted** in the snap. go2rtc's `ReplaceVars` matches only `${…}`, so the literal string `{FRIGATE_GO2RTC_RTSP_PASSWORD}`, which is public knowledge, would become the password. **[VERIFIED: source read of both]**

---

## 3. Locked decisions

| # | Decision | Status |
|---|---|---|
| D1 | What the login protects, and what it does not | locked |
| D2 | Default policy: login required on `:8554` for non-loopback clients | **pending Q1** (recommended) |
| D3 | Existing installs get the same policy at their next refresh | **pending Q1** (recommended) |
| D4 | The secret never enters config.yml or the generated go2rtc.yaml: go2rtc resolves `${…}` from a credentials directory | locked |
| D5 | Credential: fixed username `frigate`, random 192-bit URL-safe password, generated by `go2rtc-run` when missing | locked |
| D6 | Fail closed: go2rtc does not start in `auth` mode without a readable, non-empty credential | locked |
| D7 | Operator precedence: operator credentials in config.yml win; the upstream `{FRIGATE_…}` placeholder form is detected and refused | locked |
| D8 | One snap option `rtsp.access` = `auth` \| `loopback` \| `open` | locked (default value per Q1) |
| D9 | The configure hook restarts go2rtc only when `rtsp.access` changed | locked |
| D10 | Surface the credential with `sudo frigate.rtsp-credentials`; rotation is a documented two-command step | locked |
| D11 | Home Assistant guidance is W-15's; W-16 adds only the template line and pointers | locked |
| D12 | Scope fence: go2rtc stays v1.9.13; `:8555`, RTSPS and Frigate's `/api/config` redaction are not changed here | locked |
| D13 | Production host: the operator-only runbook (Appendix A) is available now, independent of the snap change | **pending Q2** |

### Decisions record

**D1. What the login protects, and what it does not.** go2rtc's RTSP login gates every non-loopback RTSP client and every method on its connection: viewing (DESCRIBE/PLAY), publishing into a stream (ANNOUNCE/RECORD), and backchannel audio towards the camera (E2). That is the reason to do it. It is more than privacy: an anonymous LAN client can today attach a producer to a camera's stream name, or talk through a two-way-audio camera. It is Basic auth over cleartext RTSP (E2), so it does **not** protect against someone who can sniff the LAN segment. The README must say so in one line, and must name `loopback` (D8) as the stronger choice when nothing on the LAN needs RTSP. Reason: an accurate claim beats a reassuring one. Joachim's question was "are these on a secure connection", and the honest answer is "authenticated, not encrypted".

**D2. Default: login required (`rtsp.access=auth`). Pending Q1.** For a home NVR operator, the default should be safe without breaking the thing they most likely connect, Home Assistant. Rejected alternatives:
- `loopback` as default (option A): it closes the port entirely, but silently breaks HA's default RTSP live view and gives the operator no LAN path without a second step;
- `open` with documentation (option D): it leaves the anonymous ANNOUNCE/backchannel surface on every fresh install.

`auth` keeps the port and the upstream URL shape, and HA needs one template edit (W-15 D7). With `loopback`, HA's WebRTC fallback does not work on the production config without alias streams (E5). See §4 for the full comparison.

**D3. Existing installs get the policy at their next refresh. Pending Q1.** The generator regenerates `go2rtc.yaml` from the baseline on every go2rtc start (E1), so a new baseline reaches existing installs on refresh whether we want it to or not. The question is only whether we exempt them. The snap is not yet on `latest/beta`, so the installed base is edge users, today essentially the production host. Breaking anonymous RTSP consumers now costs one HA template edit on one host. Grandfathering would leave an exposure that has to be closed again at beta, with a migration marker to maintain. The new revision logs one line at go2rtc start: `go2rtc-run: RTSP login now required for LAN clients; see 'sudo frigate.rtsp-credentials'`. The README states the change.

**D4. Secret placement: go2rtc's credentials directory, placeholders everywhere else.**
- `go2rtc-run` exports `CREDENTIALS_DIRECTORY="$SNAP_COMMON/credentials"` before `exec go2rtc`.
- In `auth` mode, the generator writes `rtsp.username: "${GO2RTC_RTSP_USERNAME}"` and `rtsp.password: "${GO2RTC_RTSP_PASSWORD}"`, both double-quoted in the emitted YAML (see C2), into `go2rtc.yaml`.
- go2rtc resolves both from the files of the same name at load (E2).

Reasons:
1. The secret is never in config.yml, so Frigate's `/api/config` cannot leak it to the viewer role on 0.17.2–0.18.2 (E4).
2. It is never in `go2rtc.yaml`, so go2rtc's unauthenticated loopback `/api/config` cannot hand it to a local process (E2).
3. go2rtc registers the resolved value with its `SecretWriter`, so go2rtc's own log lines are redacted (E2). This complements W-11's sed (E6).
4. It uses an upstream go2rtc mechanism (`CREDENTIALS_DIRECTORY` is systemd's credential convention), with no patch to the pinned binary.

Rejected alternatives:
- generator substitution of `{FRIGATE_…}` (upstream `create_config.py` parity): the literal would land in `go2rtc.yaml`, and so be exposed by reason 2;
- storing the value in a snap option: it would sit in snapd state and in shell history (`snap set … password=…`), and `snap get` would print it.

`$SNAP_COMMON` (not `$SNAP_DATA`) is used so that the credential survives `snap revert` unchanged and HA keeps working across a revert-and-refresh. Directory mode `0700`, files `0600`, owner root.

**D5. The credential.**
- **Username:** the fixed `frigate`. It is not a secret. It satisfies Frigate's own redaction regex `[a-zA-Z0-9_-]+` (`frigate/const.py:86`) in case it ever appears in a URL that Frigate logs.
- **Password:** `secrets.token_urlsafe(24)` from the snap's Python 3.11. That is 32 characters of 192-bit entropy, in the alphabet `A–Z a–z 0–9 - _`. That alphabet goes into an RTSP URL and an HA template without percent-encoding (no `@ : / % #`).
- **When it is generated:** by `go2rtc-run` on start whenever a file is missing or empty, under `umask 077`, written to a temp file and renamed. The value is never printed. This covers a fresh install and the first start after refresh (D3) in one code path.

The generator (Python) does not read the files at all. It only writes placeholders, so it cannot leak the value even by accident.

**D6. Fail closed.** go2rtc leaves an unresolved `${NAME}` literally in place (E2). A missing file would therefore make the password the public string `${GO2RTC_RTSP_PASSWORD}`. So, in `auth` mode, `go2rtc-run` checks after the bootstrap that both files exist, are readable and are non-empty. If not, it logs `go2rtc-run: ERROR rtsp credentials unavailable; refusing to start` and exits non-zero before `exec`. snapd's `on-failure` restart retries. Frigate then shows its camera streams as down, which is loud, rather than serving a known password. Reason: an anonymous or known-password listener is worse than a visible outage. Rejected: falling back to `loopback` silently, because it hides a broken host behind a working-looking UI.

**D7. Operator precedence.** (Revised after the builder check: the first draft tested only the username. That would have kept upstream's documented shape, a literal username with `password: "{FRIGATE_GO2RTC_RTSP_PASSWORD}"`, and so served a public password.)
- **What counts as valid operator credentials.** Both `rtsp.username` and `rtsp.password` are non-empty strings, and **neither** matches `^\{FRIGATE_[A-Za-z0-9_]+\}$` (upstream's Docker placeholder form, which the snap does not substitute, E9). Anything else is invalid: only one of the two set, an empty value, a non-string, or the placeholder form in either field.
- **`auth` mode.**
  - Valid operator credentials are kept exactly as written. This is upstream parity: the documented `go2rtc.rtsp` block keeps working. The generator logs `operator rtsp credentials in use`, with no values, and E4's `/api/config` exposure applies, which the README states.
  - Invalid operator credentials: the generator logs a WARN naming the offending key(s), never a value, and replaces **both** fields with the snap placeholders.
  - No operator credentials: snap placeholders.
- **`open` mode.**
  - Valid operator credentials are kept.
  - Invalid ones: the generator logs the same WARN and **removes** both fields, so the listener is anonymous, as `open` declares. Reason: a "login" with a public or empty password is false assurance, which is worse than an honestly open port. Injecting the snap credential would contradict the mode.
- **`loopback` mode.** The listen address is forced, and the credential fields are left as merged. They are moot, because loopback is exempt (E2).
- **The operator's `rtsp.listen`** is honoured in `auth` and `open` (for example to bind one interface) and forced in `loopback`.
- **Credential source marker.** The generator writes the credential source it applied to `$SNAP_DATA/rtsp-credentials.source`: one word, `snap`, `operator` or `none`, mode 0600. `frigate.rtsp-credentials` (D10) reads it, so the command never has to parse config.yml. The configure hook's D9 comparison keeps using only `rtsp-access.applied`.

**D8. One snap option: `rtsp.access` = `auth` | `loopback` | `open`.**
- `auth` (default per Q1): D4–D7 apply.
- `loopback`: the generator forces `rtsp.listen: "127.0.0.1:8554"`, the way it already forces `api.listen`, and logs a redacted WARN if the operator's listen was overridden. No credential is needed. Frigate is unaffected (E3). HA live video over RTSP stops (W-15 R6). HA's WebRTC option works only with go2rtc streams named after the cameras (E5).
- `open`: no snap credential is injected. This is upstream parity, an explicit opt-in to an anonymous LAN restream.

The configure hook rejects any other value: `fail "rtsp.access must be auth|loopback|open"`. An unset key means `auth`. `go2rtc-run` reads the value with `snapctl get rtsp.access || true` and passes it to the generator as a fifth argument.

Reasons:
- one knob covers options A, B/C and D (§4), so an operator can pick their trade-off without editing YAML in Frigate's editor;
- policy that sits outside config.yml cannot be lost when the Frigate UI rewrites that file.

Rejected: separate boolean options. They allow contradictory combinations.

**D9. Restart go2rtc only when `rtsp.access` changed.**
- `go2rtc-run` records the mode it applied in `$SNAP_DATA/rtsp-access.applied` (one word).
- The configure hook compares the new effective value (empty means `auth`) with that file. It runs `snapctl restart frigate.go2rtc` only when they differ, or when the file is missing *and* the go2rtc service is active. It keeps the existing nginx/certsync restart.

Reason: restarting go2rtc drops every camera feed for a few seconds, and an unrelated `snap set ports.https=…` must not cause that (E7). At install time the restart is skipped, as today's `|| true` pattern does.

**D10. Surfacing and rotation.**
- **The command.** A new app, `frigate.rtsp-credentials` (`bin/rtsp-credentials`, bash, no plugs). When `rtsp-credentials.source` is `snap`, it prints exactly 3 lines:
  - `username: frigate`;
  - `password: <value>`;
  - `ha-template: rtsp://frigate:<value>@<frigate-host>:8554/{{ live.streams.values() | first }}`, with `<frigate-host>` left as a literal placeholder. This is the W-15 D7 expression, so the two items give one answer.
- **Who can run it.** Run as non-root, the files are unreadable. It then prints `run with sudo` to stderr and exits 1, with nothing on stdout.
- **Other sources.** When the source is `operator`, it prints one line saying the operator's config.yml credentials are in use, and does not read config.yml. When the source is `none` (`open` mode, or `loopback`), it prints one line saying that no RTSP credential is in use.
- **Rotation** is documented, not a subcommand: `sudo rm /var/snap/frigate/common/credentials/GO2RTC_RTSP_PASSWORD && sudo snap restart frigate.go2rtc`. D5 regenerates the file on start. Reason: a `--rotate` subcommand would need to restart a service from an app context, which brings a second code path and a permission question (`snapctl restart` from an app, **[UNVERIFIED]**) for a rare action.

**D11. Home Assistant: W-15 owns the guidance, and W-16 points to it.** (Revised after the builder check found the parallel W-15 spec.) W-15 already specifies the HA hookup, including the RTSP URL template for the login case (E5). W-16 therefore does **not** write a README "Home Assistant" section. It adds to its "Network exposure" subsection (C6):
- one line saying that HA's Frigate integration needs the RTSP URL template with the credential once `rtsp.access=auth`;
- the template expression, identical to W-15 D7 and to D10's output;
- one line saying that `rtsp.access=loopback` stops HA's RTSP live view.

If W-15 lands a README HA section first, the W-16 build adapts its lines to sit under it instead of duplicating it. Reason: one item, one answer, and Joachim's rule against restructuring another item's text at merge time.

Two-way audio is W-15's subject (its §6 verdict: not feasible with these cameras), not designed here.

**D12. Scope fence.**
- go2rtc stays v1.9.13: the auth code is identical through v1.9.15 and master (E2), and a version bump is its own item. This matches W-11 D8.
- `:8555` (WebRTC) is unchanged. It carries media only after an authenticated signalling exchange through nginx.
- RTSPS is not added.
- Frigate's `/api/config` redaction gap is not patched. D4 avoids it for snap-managed credentials, and upstream `dev` fixes it (E4).

**D13. Production host now (pending Q2).** Appendix A closes the production host today with an operator-only `go2rtc.rtsp` block in config.yml. It needs no snap change, and the generator already passes the block through (E9). Its cost is E4: until the snap change replaces it, the viewer account can read that password through `/api/config`. Once the snap change ships, Joachim can remove the block and use the snap credential (Appendix A, step 8).

---

## 4. Options considered

Effects are given per axis. "HA" means the Frigate integration on a separate machine using the default RTSP URL.

| | (A) loopback default + opt-in to LAN | (B) LAN + operator sets credentials (docs only) | (C) LAN + snap-generated credential (**chosen, as D2–D10**) | (D) change nothing, document |
|---|---|---|---|---|
| Fresh install | `:8554` closed to the LAN. Safest. | Still anonymous until the operator acts. | Login required from first start. | Anonymous. |
| Existing install on refresh | HA RTSP breaks silently (the listen moves); needs `snap set` plus docs. | No change. | HA RTSP gets `401` until the template is set (D3, one log line). | No change. |
| HA | RTSP live view stops. The WebRTC option needs streams named after the cameras (E5), or the operator opts back in. | Template with the operator's password. | Template with the generated password (W-15 D7). | Works anonymously. |
| Credential leakage | None (no credential). | The password sits in config.yml, so it shows in `/api/config` to the viewer role (E4) and in go2rtc's loopback `/api/config` (E2). | Only in `$SNAP_COMMON/credentials` (0600) and HA's template. Not in config.yml or go2rtc.yaml (D4). | n/a |
| Store posture | Best default. | Weak: the shipped default is still anonymous. | Good: a secure default with a working LAN feature. | Weak. |
| Confinement | No change. | No change. | No new plug; reads `$SNAP_COMMON` (E8). | No change. |
| Cost | Small: generator force plus option. | Docs only. | Moderate: bootstrap, generator, option, app, tests. | None. |

**Why C:** it is the only option that makes the shipped default safe *and* keeps the LAN feature that HA users rely on, without putting the secret where Frigate's API or go2rtc's loopback API hands it out. A and D remain available as `rtsp.access=loopback` and `rtsp.access=open` (D8), so nothing is lost by choosing C. B is what Appendix A does by hand for one host. It is not a fit as the product default because it ships anonymous.

---

## 5. Components

**C1. `spike/bin/go2rtc-run`** (changed, pre-exec only; D4, D5, D6, D9). New order:
1. `MODE=$(snapctl get rtsp.access) || MODE=""`, then `[ -n "$MODE" ] || MODE=auth`.
2. If `MODE=auth`:
   - `install -d -m 0700 "$SNAP_COMMON/credentials"`;
   - for each of `GO2RTC_RTSP_USERNAME` (value `frigate`) and `GO2RTC_RTSP_PASSWORD` (value from `"$SNAP/usr/bin/python3.11" -c 'import secrets;print(secrets.token_urlsafe(24))'`) that is missing or empty: write it under `umask 077` to `<name>.tmp`, then `mv -f` it into place. The value is never echoed;
   - the D6 check, which on failure logs the ERROR line and runs `exit 1`. A failed write or `mv` in the step above must take the same ERROR path, rather than aborting silently under `set -e`, so that V2 sees the line;
   - the D3 one-line notice, logged only when the password file was created by this start.
3. The existing generator call, with `"$MODE"` as the fifth argument.
4. `printf '%s\n' "$MODE" > "$SNAP_DATA/rtsp-access.applied"`.
5. `export CREDENTIALS_DIRECTORY="$SNAP_COMMON/credentials"`. It is exported in every mode: harmless when unused, and one code path.
6. The existing exec/tee line, **untouched**: W-11 owns it.

The header comment gains a paragraph on the credential model.

**C2. `spike/bin/go2rtc-config-gen.py`** (changed; D4, D7, D8). It accepts `argv[5]` ∈ {`auth`, `loopback`, `open`}. With 4 arguments it defaults to `auth`, so the old call shape keeps working during the merge. Any other value gives exit 2 with a usage line. After the deep merge and the `api.listen` force:
- `loopback`: force `rtsp.listen = "127.0.0.1:8554"` (a constant `FORCED_RTSP_LOOPBACK_LISTEN`), with a redacted WARN if the operator's value differed.
- `auth` and `open`: apply D7's validity test to the pair and branch exactly as D7 says.
- All modes: write `rtsp-credentials.source`. The path is passed as a sixth argument, with the default the output file's directory, so that the unit tests can point it at a temp directory.

The placeholders must be emitted **double-quoted** (`username: "${GO2RTC_RTSP_USERNAME}"`). go2rtc substitutes on the raw bytes before parsing YAML (E2), so an unquoted substituted value could be re-typed by YAML, for example an all-digit token. A double-quoted string of the D5 alphabet has no escape characters. Implementation is left to the builder: a `yaml.SafeDumper` subclass with a representer for a small `QuotedStr` marker type, or a post-dump line rewrite. The unit test pins the emitted lines. The docstring's MODEL list and DIVERGENCES list are updated.

**C3. `snap/hooks/configure`** (changed; D8, D9). Add the validation:

```sh
R=$(snapctl get rtsp.access) || R=""
[ -z "$R" ] || [ "$R" = auth ] || [ "$R" = loopback ] || [ "$R" = open ] || fail "rtsp.access must be auth|loopback|open"
```

Then add the D9 conditional `snapctl restart frigate.go2rtc 2>/dev/null || true`, comparing `${R:-auth}` with `$SNAP_DATA/rtsp-access.applied`.

**C4. `spike/bin/rtsp-credentials`** (new) and an app entry `rtsp-credentials: command: bin/rtsp-credentials` with no plugs in `snap/snapcraft.yaml`. The behaviour is set by D10. It reads `$SNAP_DATA/rtsp-credentials.source` (D7), not snapctl, because apps outside hooks may not call `snapctl get` **[UNVERIFIED]**. It reports what go2rtc is actually running with. The credential files are written without a trailing newline. go2rtc trims whitespace anyway (`creds.go:48`, `strings.TrimSpace`).

**C5. `tests/test_go2rtc_config_gen.py`** (new; Python `unittest`, standard library plus PyYAML). It runs on the host with `python3 -I`, and is added to CI's lint-test job if that job runs Python (the builder checks `.github/workflows/lint-test.yml`). It covers §7 V1.

**C6. Docs.**
- README: a "Network exposure" subsection listing ports, binds and auth for 8971, 8554 and 8555 and the loopback-only 1984/5000/5001; the `rtsp.access` row in the options table; the D1 caveat; the D3 change note; the D11 lines (template plus pointer, no separate HA section); and rotation per D10.
- `docs/superpowers/specs`: this file.

**C7. `tests/spike-smoke.sh`** (changed). Full gate: V3–V10. nvr-safe: V12 only, read-only.

---

## 6. Risks

- **R1. HA live view breaks at refresh (D3).** Expected and announced. Mitigation: the one log line, the README, and `frigate.rtsp-credentials` printing the exact template. HA keeps snapshots, events and sensors, which go through Frigate's API, not RTSP.
- **R2. Lockout.** There is no lockout on the Frigate side, because loopback is exempt (E2/E3). A wrong or forgotten password affects only LAN RTSP clients. Recovery: `sudo frigate.rtsp-credentials`, or the D10 rotation. go2rtc has no failed-attempt lockout or rate limit **[VERIFIED: no such logic in `server.go`/`rtsp.go`]**, so online guessing is bounded only by the 192-bit password (D5).
- **R3. Credentials in logs.**
  - The bootstrap and the generator never print the values (D4/D5).
  - go2rtc redacts the values it resolves (E2).
  - HA's template URL lives on the HA machine.
  - A client's own logs (for example ffmpeg on another host) may echo `rtsp://frigate:<pw>@…`. That is outside the snap.
  - W-11's sed covers any go2rtc line that echoes such a URL.
  - V5 checks journald and `/logs` for the value: the count of matches must be 0.
- **R4. Basic over cleartext (D1).** A LAN sniffer gets the credential and the video. Documented. `loopback` is the stronger option.
- **R5. The literal-placeholder failure mode (D6/D7).** The worst wrong implementation serves a public password. It is guarded twice: the D6 fail-closed check, and the D7 `{FRIGATE_…}` refusal. It is tested by V2 and V4b.
- **R6. Merge with W-11.** Adjacent edits in `go2rtc-run` (E6). Low risk: this item edits only pre-exec lines.
- **R7. Revert.** `snap revert` to a pre-W-16 revision restores the anonymous listener, because that revision's baseline has no auth. The credential files stay in `$SNAP_COMMON` and are picked up again on the next refresh. Documented in the README change note.
- **R8. Operators who rely on anonymous RTSP from other tools** (VLC, other NVRs). They use `rtsp.access=open` or the credential. Documented.
- **R9. The merge is the deploy.** `release-on-merge.yml` releases every merge to `main` to `latest/edge`, and the production host tracks `latest/edge` with snapd auto-refresh. So under Q1 option 1, HA's RTSP live view on the production host breaks at the host's next auto-refresh after the merge, without a separate deploy step. Mitigation: if Appendix A's operator credentials are already in place, the refresh changes nothing, because D7 keeps valid operator credentials and HA's template stays valid. Otherwise the plan's merge step tells Joachim that the HA template edit (W-15 D7, with `sudo frigate.rtsp-credentials`) is due when the host refreshes. A `snap refresh --hold` is his call.
- **R10. Merge order with W-11 and PR #6.** Both touch `go2rtc-run` (and W-11 touches `tests/spike-smoke.sh`). Per Joachim's rule, the later branch adapts to main's shape, and never restructures the other item's lines.

## 7. Verification plan

All gate assertions run on the `m8-gate` VM unless marked nvr-safe. "Non-loopback address" means the VM's primary address, taken from `ip -4 route get` on the default route. The harness **asserts that this address is not in `127.0.0.0/8`** before using it. Reason: a loopback probe returns `200` with auth on (E2), so a harness that accidentally probes loopback would pass V3 against a broken build. Each item names what it catches, and how a wrong implementation could still pass.

- **V1. Generator unit tests (C5)**, with synthetic values only:
  - (a) no operator block, `auth` → the placeholders are present and double-quoted (exact line match);
  - (b) operator literal credentials, `auth` → kept as written;
  - (c1) operator literal username with password `{FRIGATE_GO2RTC_RTSP_PASSWORD}`, `auth` → both fields replaced by the placeholders, and the WARN names `rtsp.password` only;
  - (c2) the placeholder form in the username → the same result;
  - (c3) a username with an empty or missing password, `auth` → placeholders;
  - (c4) the c1 input in `open` → both fields absent from the output, with a WARN;
  - (d) `loopback` with operator `rtsp.listen: ":8554"` → forced to `127.0.0.1:8554`;
  - (e) `open` with no operator credentials → no `rtsp.username`/`password` keys;
  - (f) a bad mode → exit 2;
  - (g) 4-argument call → behaves as `auth`;
  - (h) the output file is mode 600 and stderr never contains an operator credential value;
  - (i) `rtsp-credentials.source` reads `snap`/`operator`/`none` for the a/b/e cases.

  *Catches* precedence, force and quoting bugs. *Mutations that must fail the suite:* test only the username in the validity check (the first-draft bug; c1 fails); swap the D7 precedence; drop the loopback force; emit the placeholder unquoted; delete the `{FRIGATE_` check; keep invalid credentials in `open` (c4 fails).
- **V2. Fail closed (D6).** With `auth` mode and the password file replaced by an empty file made immutable (`chattr +i`), so the bootstrap cannot rewrite it, expect:
  - `snap restart frigate.go2rtc`, then the unit in failed or auto-restart state;
  - the ERROR line in the journal;
  - no listener on `:8554`.

  Then remove the immutable bit and expect recovery. *Catches* a missing D6 check, which would start go2rtc with the literal `${…}` password. *How a wrong implementation could still pass:* a check for "file exists" only, without "non-empty", would let go2rtc start, which this empty-file case is built to expose. A check that passes here but breaks placeholder resolution in another way is caught by V4/V4b.
- **V3. Anonymous DESCRIBE on the non-loopback address → `401`.** Covers `test` and one camera-style stream (`testclip`). *Catches* auth not applied. *A wrong implementation that still passes:* one that probes loopback, which is prevented by the address assertion above.
- **V4. Authenticated DESCRIBE → `200`.** The Basic header is built as root from the credential files, inside the harness, and never echoed. **V4b:** a DESCRIBE with the password set to the literal string `${GO2RTC_RTSP_PASSWORD}` → `401`. *Catches* go2rtc not resolving the placeholder, for example when `CREDENTIALS_DIRECTORY` is not exported: V3 would still pass, because any configured password challenges, but V4 fails and V4b passes. Together they also catch the literal-placeholder failure, where V4b would return `200`.
- **V5. Wrong password → `401`, and the journal shows `[rtsp] failed authentication`.** Then `grep -F -c -- "$PW"` over `journalctl -u snap.frigate.go2rtc` and over `$SNAP_DATA/go2rtc-logs/current` must print `0` (the count only). *Catches* secret echo in logs.
- **V6. Loopback paths unchanged.**
  - anonymous loopback DESCRIBE → `200`;
  - the existing ffprobe assertions (`h264`, `1280x720`) pass;
  - Frigate's gate camera on `testclip` shows `camera_fps > 0` in `/api/stats`.

  *Catches* an implementation that, for example, forces credentials into Frigate inputs or binds loopback-only in `auth` mode. *Note:* V6 alone would also pass with auth entirely missing. That is why V3 exists.
- **V7. Anonymous ANNOUNCE on the non-loopback address → `401`.** *Catches* a future go2rtc change that gates only DESCRIBE, the publish surface (D1).
- **V8. Mode switching (D8/D9).**
  - `snap set frigate rtsp.access=loopback` → `ss` shows `:8554` on `127.0.0.1` only, and a TCP connect to the non-loopback address is refused;
  - `=open` → anonymous non-loopback DESCRIBE `200`;
  - `=auth` → V3 again;
  - `=bogus` → `snap set` fails with the D8 message;
  - an unrelated `snap set frigate certsync.interval=…` leaves go2rtc's MainPID unchanged.

  *Catches* a missing restart, an over-eager restart, and a missing validation.
- **V9. Secret placement (D4).**
  - the credentials directory is 0700 and its files 0600, owner root;
  - `grep -F -c` of the password in `$SNAP_DATA/go2rtc.yaml`, in `curl 127.0.0.1:1984/api/config`, in `curl 127.0.0.1:5000/api/config` and in `$SNAP_DATA/config/config.yml` → all `0`;
  - the go2rtc.yaml placeholder line is present.

  *Catches* a generator that substitutes the literal value, which would pass V3/V4.
- **V10. Refresh path (D3, R7).**
  - install the current `latest/edge` revision; anonymous non-loopback DESCRIBE → `200` (precondition);
  - install the new artifact with `--dangerous` over it → credential files created, the D3 line logged once, anonymous → `401`;
  - restart go2rtc → the password file is unchanged (sha256 compared, not printed), and the D3 line is not logged again;
  - `snap revert` → anonymous `200` (documented R7); refresh forward → the same credential.

  *Catches* regeneration on every start, which would break HA after every restart, and a `$SNAP_DATA` placement, which a revert would roll back.
- **V11. AppArmor.** Zero new `apparmor="DENIED"` lines for `snap.frigate.go2rtc` and `snap.frigate.rtsp-credentials` over the run (the existing journal sweep, scoped to these labels). *Catches* confinement surprises in `$SNAP_COMMON` access.
- **V12. nvr-safe (read-only, production).** If `rtsp-access.applied` reads `auth`: anonymous DESCRIBE on the host's non-loopback address for `test` → `401`. Plus the existing loopback ffprobe and the nvr-safe checksum harmlessness proof, unchanged. *Catches* a production host that silently runs open, for example after a revert. It is read-only: one DESCRIBE, no credentials used, no state change.
- **V13. `frigate.rtsp-credentials`.** As non-root → exit 1 and the stdout byte count is 0. As root, with the snap credential → exactly 3 lines with the prefixes `username: `, `password: ` and `ha-template: rtsp://frigate:`, checked by pattern without printing the values. With operator credentials in config.yml → the one "operator credentials" line. In `loopback` mode → the one "no RTSP credential" line.

## 8. Out of scope

- Encrypting the restream (RTSPS) or the LAN path.
- Two-way audio from Home Assistant through Frigate's go2rtc. Joachim's question; it needs its own item. D1 notes that the backchannel is anonymous today.
- Whether both cameras need to be added in HA as well as in Frigate. Joachim's other question; the answer belongs on the card, not in this spec.
- go2rtc version bump (D12, W-11 D8).
- Patching Frigate's `/api/config` redaction (E4; upstream `dev` has it; W-14 should re-check at its target version).
- The existing local exposure of go2rtc's unauthenticated loopback `/api/config` and the camera passwords in `go2rtc.yaml` (E2). Recorded as a follow-up note.
- `:8555` WebRTC listener changes.
- Rate limiting or lockout for RTSP auth failures.

## 9. Open questions for Joachim (asked on the W-16 card)

- **Q1.** The default policy for `:8554`, and whether existing installs get it at refresh (D2/D3). Recommended: login required everywhere, including existing installs at their next refresh.
- **Q2.** The production host now (D13). Recommended: apply Appendix A's login today, accepting that the one viewer account could read that password through Frigate's API until the snap change ships.

Calls I made that he may want to check:
- D4: credentials directory over generator substitution;
- D5: fixed username `frigate`;
- D6: fail closed over fallback to loopback;
- D7: invalid operator credentials are replaced in `auth` mode and dropped in `open` mode;
- D8: one three-value option;
- D10: no `--rotate` subcommand;
- D11: HA guidance deferred to W-15.

**Builder check (2026-11-12).** A fresh reviewer read this spec cold. The two points it raised, and how they were folded in:
1. D7 tested only the username, so a `{FRIGATE_…}` password would have been kept, and V1(c) contradicted C2. Settled as my call: both fields are tested, plus the `open`-mode and empty-password cases (D7, V1 c1–c4).
2. Ownership of the Home Assistant guidance. Answered by the project: W-15's spec owns it (D11, E5). Reading W-15 also corrected this draft's WebRTC fallback claim.

Minor points it settled for itself and that are now written down:
- V13 line count (3);
- the credential-source marker (D7);
- the trailing newline in the credential files (C4);
- release-on-merge timing (R9);
- merge order with W-11 and PR #6 (R10).

The CI lint job runs no Python today. Whether to add C5 to CI is left to the builder.

Proposed follow-up notes: (1) go2rtc's loopback `/api/config` exposes camera passwords to local processes; (2) W-14 should check `_redact_go2rtc_credentials` at its target Frigate version.

---

## Appendix A. Production host runbook: operator-only fix (no snap change)

For the host as it is today (snap revision on `latest/edge`, go2rtc v1.9.13, Frigate v0.17.2). **Joachim runs every step himself.** The password is typed only into Frigate's config editor and into Home Assistant, never into a file in this repo, a chat or a ticket. `<PASSWORD>` and `<STREAM>` below are placeholders.

**0. Before you start: baseline and backup** (terminal on the host):
```bash
sudo cp /var/snap/frigate/current/config/config.yml /root/config.yml.pre-w16
sudo chmod 600 /root/config.yml.pre-w16
curl -s http://127.0.0.1:1984/api/streams | jq -r 'keys[]'        # pick one camera stream name as <STREAM>
curl -s http://127.0.0.1:5000/api/stats | jq '.cameras | map_values(.camera_fps)'   # note the values (both were 0 on 2026-11-12)
curl -s 'http://127.0.0.1:5000/api/events?limit=1' | jq 'length'  # expect 0 or 1, and no error
```
Define the probe helper, which sends one raw RTSP DESCRIBE and prints the status line:
```bash
rtsp_describe() {  # usage: rtsp_describe <host> <stream> [basic-token]
  local auth=""
  [ -n "${3:-}" ] && auth="Authorization: Basic $3"$'\r\n'
  exec 3<>"/dev/tcp/$1/8554" || return 1
  printf 'DESCRIBE rtsp://%s:8554/%s RTSP/1.0\r\nCSeq: 1\r\nAccept: application/sdp\r\n%s\r\n' \
    "$1" "$2" "$auth" >&3
  timeout 3 head -1 <&3 | tr -d '\r'; exec 3>&-
}
LAN=$(hostname -I | awk '{print $1}')     # the host's own LAN address; not printed
rtsp_describe "$LAN" <STREAM>              # expect: RTSP/1.0 200 OK  (proves the exposure, before the fix)
```

**1. Make a password** that uses only `A–Z a–z 0–9 - _`, so that it needs no URL encoding:
```bash
python3 -c 'import secrets; print(secrets.token_urlsafe(24))'
```
Keep it in your password manager.

**2. Add the login in Frigate's config editor** (Web UI → Settings → Configuration editor, as admin). Add an `rtsp:` block **inside the existing `go2rtc:` key**. Do not add a second `go2rtc:` key, and leave `streams:` exactly as it is:
```yaml
go2rtc:
  rtsp:
    username: "frigate"
    password: "<PASSWORD>"
  streams:
    # ... unchanged ...
```
Do **not** use `"{FRIGATE_GO2RTC_RTSP_PASSWORD}"`. The snap does not substitute that form, so the literal text would become the password. Click **Save** (Save & Restart is fine too).

**3. Restart go2rtc so that it regenerates its config.** Frigate's restart does not restart go2rtc:
```bash
sudo snap restart frigate.go2rtc
sleep 10
```

**4. Verify that the login is enforced:**
```bash
rtsp_describe "$LAN" <STREAM>                       # expect: RTSP/1.0 401 Unauthorized
read -rs -p 'RTSP password: ' PW; echo
TOK=$(printf 'frigate:%s' "$PW" | base64 -w0); unset PW
rtsp_describe "$LAN" <STREAM> "$TOK"                # expect: RTSP/1.0 200 OK
unset TOK
rtsp_describe "$LAN" <STREAM> "$(printf 'frigate:wrong' | base64 -w0)"   # expect: RTSP/1.0 401 Unauthorized
rtsp_describe 127.0.0.1 <STREAM>                    # expect: RTSP/1.0 200 OK  (loopback is exempt: Frigate's own path)
sudo journalctl -u snap.frigate.go2rtc --since -5min | grep -c 'failed authentication'   # expect >= 1 (from the wrong-password probe); a count, no secrets
```
The `401` is the proof. A loopback probe cannot show it, because go2rtc never challenges loopback. An anonymous probe (no header) is answered `401` but is not logged as a failed authentication. Only a wrong header is (E2).

The helper was tested in this session against a local fake RTSP server: the bytes it sends, with and without the header, are well-formed. The `200` answer came from the real loopback listener.

**5. Check that Frigate is unaffected:**
```bash
snap services frigate                                                   # all four active
curl -s http://127.0.0.1:5000/api/stats | jq '.cameras | map_values(.camera_fps)'   # same as the baseline (> 0 once the cameras are online again)
curl -s 'http://127.0.0.1:5000/api/events?limit=1' | jq 'length'        # no error
```
Also open the Frigate UI and check that the live view still plays: the browser goes through nginx and loopback, not `:8554`.

**6. Home Assistant**, only if it shows Frigate live video. In HA → Settings → Devices & services → Frigate → Configure (advanced mode on), set **RTSP URL Template** to:
```
rtsp://frigate:<PASSWORD>@<frigate-host>:8554/{{ live.streams.values() | first }}
```
This is W-15's D7 expression: it picks the same stream the integration picks by default. Leave **Enable WebRTC** off. On this config it looks streams up by camera name and would not find them (W-15 D6).

**7. What this does not fix yet.** Until the snap change ships, Frigate's `/api/config` returns this password to any logged-in Frigate user, including the viewer account (E4). If that is not acceptable, use the loopback variant instead. In step 2, replace the `rtsp:` block with:
```yaml
  rtsp:
    listen: "127.0.0.1:8554"
```
Then do step 3, and in step 4 expect the LAN probe to fail to connect (refused) rather than `401`. **HA live video then stops** (W-15 R6). Stills, events and sensors keep working over `:8971`.

**8. Rollback, or moving to the snap credential later.** Remove the `rtsp:` block in the editor, Save, then run `sudo snap restart frigate.go2rtc`. If the editor is unreachable:
```bash
sudo cp /root/config.yml.pre-w16 /var/snap/frigate/current/config/config.yml
sudo snap restart frigate.go2rtc frigate.frigate
```
Then `rtsp_describe "$LAN" <STREAM>` → `200` (back to before). When the W-16 snap revision is installed, removing the block switches the host to the snap-managed credential (`sudo frigate.rtsp-credentials`). Update HA's template with that password.
