# W-16 Design Spec: go2rtc RTSP restream on :8554 is reachable from the LAN without a login

**Status:** draft for review. The decisions marked *pending Q1/Q2* wait for the maintainer's answers on the W-16 card, where Q1 and Q2 are asked in corrected form as Q3 and Q4.
**Date:** 2026-11-12 (revision 2: 2026-11-19; revision 3: 2026-11-19)
**Branch:** `spec/go2rtc-rtsp-restream-exposure` (from `origin/main` at `a39bfb0`)
**Evidence base:** the go2rtc sources at tags `v1.9.13` (shipped at `a39bfb0` *(rev 3, nit 3)*, sha256-pinned in `snap/snapcraft.yaml:315-321`) and `v1.9.15` (latest tag), and master at `990f4de` (2026-11-05). The Frigate sources at `v0.17.2` (shipped at `a39bfb0`, `snap/snapcraft.yaml:418`), at `v0.18.0`, `v0.18.1` and `v0.18.2`, and on `dev` at `b2f5315` (2026-11-12). The Home Assistant Frigate integration (`blakeblackshear/frigate-hass-integration`, default branch at `8e32f2c`, 2026-11-05). This repository. Read-only loopback probes on the production host (2026-11-12).
*(rev 2, F2)* Re-checked against `origin/main` at `9000f91`. Main pins go2rtc **v1.9.14** for amd64 and arm64 (`snap/snapcraft.yaml:388-396`) and Frigate **v0.18.2** (`snap/snapcraft.yaml:3`), and arm64 is a release arch (`platforms:`, `:81-83`). The go2rtc files this spec relies on (`internal/rtsp/rtsp.go`, `pkg/creds/creds.go`, `pkg/creds/secrets.go`, `internal/app/config.go`, `internal/api/config.go`, `internal/streams/api.go`) were re-fetched at v1.9.13, v1.9.14 and v1.9.15. The auth, `${…}` and `/api/config` code is the same in all three. `rtsp.go` gains only two AAC backchannel codec lines from v1.9.14 on, and `secrets.go` in v1.9.15 adds a URL-userinfo scrub. **[VERIFIED: raw source fetched and diffed]**

**Revision 2 (2026-11-19).** The maintainer approved revision `c4ceedc`. An independent review then approved it with changes: six should-fix findings (F1–F6) and six nits (N1–N6). This revision folds those in and changes nothing else. Each change is marked *(rev 2, Fn)* or *(rev 2, Nn)*, except F6: the maintainer's name and pronouns are replaced with "the maintainer" throughout, without markers. The one design change is F1: the username is now written literally, and only the password goes through `${…}`. Repository facts were re-checked against `origin/main` at `9000f91` (F2). The branch itself has not been rebased, so line citations not marked rev 2 still point at `a39bfb0`, and the plan re-anchors them on main. Q1 and Q2 stay open.

**Revision 3 (2026-11-19).** A scoped re-review approved revision 2 (`c709794`) with changes. It found three new should-fix items (SF1–SF3) and nine nits, and this revision folds them in. Each change is marked *(rev 3, SFn)* or *(rev 3, nit n)*.
- **SF1:** the production path held only if Q1 is answered with option 1. A new §4a table gives each combination of Q1 and Q2 options, and Exit 3, R9, V3/V10, V12 and Appendix A step 8 now refer to it.
- **SF2:** the systemd start limit also refuses manual restarts, so the recovery command now runs `systemctl reset-failed` first.
- **SF3:** a whitespace-only password file is now treated as empty, and so is anything that is not a regular file.

Q1 and Q2 stay open.

**Revision 4 (2026-12-07).** The build's whole-branch review found that snapd runs the configure hook *after* the services start, so two binding decisions did not hold as written. This revision amends only D3 (the notice, here and in C1 step 3) and D9 (the restart rule). Each change is marked *(rev 4)*. Nothing else changes. The build rulings behind them (R22, R25–R27), with their reasons and their costs if wrong, are recorded in `docs/w16-findings.md`. (Q1 was answered with option 1 and Q2 closed as moot after revision 3; this revision does not touch the text that still calls them open.)

**Revision 5 (2026-12-08).** The independent branch review found two fail-open paths. This revision amends only D5/D6 (which credential file contents are usable) and D9 (which marker the restart rule trusts). Each change is marked *(rev 5)*. Nothing else changes. The build rulings behind them (R31 to R46), with their reasons and their costs if wrong, are recorded in `docs/w16-findings.md`.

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
1. The snap change passes V1 in CI, and the VM gate assertions V2–V11, V13 and V14 (§7) on `m8-gate` *(rev 3, nit 2: V12 is the production check, item 3)*.
2. It is released to `latest/edge`.
3. On the production host the nvr-safe gate passes, including the new read-only V12 assertion. *(rev 3, SF1)* The expected V12 result is the one §4a gives for the chosen Q1 and Q2 options: `401` (a login is in force), `loopback` (a refused connect), or, only under Q1 options 2 and 4 without an opt-in, a labelled `OPEN` result.
4. Until then, the production host can be closed without a snap change by using the operator-only runbook (Appendix A), if the maintainer chooses that (Q2).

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
- *(rev 2, F1)* **Every resolved value becomes a redaction target, as a substring.** `GetValue` calls `AddSecret` on any value it resolves (`creds.go:33-36`). The replacer then rewrites every occurrence of that value to `***`. It does this in go2rtc's log writer (`internal/app/log.go:94` at v1.9.14) and in the `/api/streams` responses (`internal/streams/api.go:14`, `:127`). A short or common value such as `frigate` would therefore mangle unrelated output, for example the baseline's `/snap/frigate/…` exec paths. An empty value is not registered (`secrets.go:12-14`), but it still resolves: an empty file in `$CREDENTIALS_DIRECTORY` counts as found (`creds.go:47`, where `os.ReadFile` returns a non-nil empty slice), so it resolves to `""`. An empty `rtsp.username` turns auth off entirely (`rtsp.go:73`). **[VERIFIED: source read at v1.9.14]**
- **go2rtc's `/api/config` returns the raw config file.** `internal/api/config.go:19-26`, on `127.0.0.1:1984`, has no auth in this snap. Any local process on the host can read the generated `go2rtc.yaml`, and with it every literal credential in it. **[VERIFIED: source read]** That is an existing exposure. This item does not add to it (D4), and recording it as a follow-up note is proposed (§9).

### E3. What breaks inside the snap when RTSP auth is on: nothing on loopback
- Frigate consumes the restream only as `rtsp://127.0.0.1:8554/<stream>`: the README example, `spike/config/frigate-config.yml:103`, and in Frigate itself only the web UI's camera wizard and editor (`web/src/components/settings/CameraWizardDialog.tsx:193`, `CameraEditForm.tsx:185,245`). No Python code in Frigate v0.17.2 dials `8554`. **[VERIFIED: grep of the v0.17.2 tree]** *(rev 2, F2)* The independent review found the same for v0.18.2. On main, the cited lines are `spike/config/frigate-config.yml:104` and `tests/spike-smoke.sh:716`; `spike/bin/vaapi-probe:7` is unchanged.
- The production host has 2 cameras with 4 ffmpeg inputs, **all 4** via `rtsp://127.0.0.1:8554/…`. The go2rtc section has no `rtsp` key, and `birdseye.restream` is `false`. **[VERIFIED: loopback `GET :5000/api/config`, counts and booleans only]**
- The probes and the smoke gate use loopback only: `spike/bin/vaapi-probe:7` and `tests/spike-smoke.sh:580-581` (ffprobe on `rtsp://127.0.0.1:8554/test`). **[VERIFIED: grep]**
- **Frigate does not inject credentials into input URLs.** The brief's premise that "Frigate is documented to inject credentials" does not hold. Frigate's only handling of `go2rtc.rtsp.username/password` is in upstream's Docker-only `create_config.py:84-92`, which runs `str.format(**FRIGATE_ENV_VARS)` on those two values. The snap's generator deliberately does no `FRIGATE_*` substitution (`go2rtc-config-gen.py:48-51`). Inputs need no credentials, because loopback is exempt (E2). **[VERIFIED: source read]**
- *(rev 3, nit 9)* **exec sources publish over loopback.** go2rtc rewrites an exec source's `{output}` to `rtsp://127.0.0.1:<rtsp port>/<hash>` (`internal/exec/exec.go:74-81` at v1.9.14). Their ANNOUNCE is therefore exempt in every mode. That covers the baseline `test`/`testclip` streams and W-23's hub helper. The hub's `rtsp.listen: "127.0.0.1:8554"` gives scope `loopback` (D7). With an empty listen there is no RTSP port, and exec sources fail with `exec: rtsp module disabled` (`exec.go:76-78`). **[VERIFIED: source read; the W-23 hub config per the re-review, the W-23 spec not read here]**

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
- **WebRTC path.** With the integration's "Enable WebRTC" option, HA posts the SDP offer to `<frigate url>/api/go2rtc/webrtc?src=<camera>` with Frigate auth headers (`camera.py:595-607`). The snap's nginx serves that location behind `auth_request` (`spike/config/nginx/nginx.conf.in:259-265`). This path needs neither `:8554` nor an RTSP credential. Media then flows over `:8555` WebRTC (DTLS-SRTP). **[VERIFIED: source read; not exercised with the maintainer's HA]** **But** `src=` is the *camera name*, not the go2rtc stream name. W-15's spec (`spec/home-assistant-hookup` at `b2bbbb5`, §2.4/D6) verified that on the production config no go2rtc stream carries a camera's name, so this option would not find the stream there unless alias streams named after the cameras are added. **[VERIFIED by W-15: read plus config probe; the failure itself UNVERIFIED]** HA features that consume `stream_source` (RTSP), such as HLS fallback, recording or casting, may still want RTSP. **[UNVERIFIED]**
- **W-15 owns the Home Assistant hookup.** Its D7 already specifies the RTSP URL template for the case where W-16 adds a login: `rtsp://<RTSP_USER>:<RTSP_PASSWORD>@<FRIGATE_HOST>:8554/{{ live.streams.values() | first }}`. That template reproduces the integration's own stream choice, which `{{ name }}` does not on this config. Its R6 records that removing LAN access to `:8554` breaks HA live view. It also found that these two cameras expose no RTSP/ONVIF backchannel (W-15 §2.7). So D1's backchannel point is generic and does not apply to the production cameras. **[VERIFIED: W-15 spec read]**
- Nothing was connected to `:8554` at probe time: 0 established peers, loopback or otherwise. **[VERIFIED: `ss -Htn state established '( sport = :8554 )'`, counts only]** Both cameras showed `camera_fps` 0 at probe time. **[VERIFIED: loopback `/api/stats`]** This is consistent with the open M8 finding that the cameras have been silent since 22 Oct, and is unrelated to this item.

### E6. The log-hygiene item (W-11) and how this one sits next to it
The W-11 spec (`spec/boot-order-and-log-hygiene` at `843ce35`, `docs/superpowers/specs/2026-11-11-boot-order-and-log-hygiene-design.md`):
- D9: adds a `sed` stage inside the process substitution on the **exec line** of `go2rtc-run`, scrubbing `://<userinfo>@` → `://***@`;
- D2/D6: adds a pre-exec network wait;
- D8: keeps go2rtc at v1.9.13.

This item touches **only pre-exec lines** of `go2rtc-run`: the credential bootstrap, an `export`, and the generator invocation. It never touches the exec/tee line, and it does not change go2rtc's version (*rev 2, F2:* main now pins v1.9.14). The two scrubs complement each other. W-11's sed catches URL userinfo, for example an HA-style URL in a warning. go2rtc's own `SecretWriter` catches the values it resolves through `${…}` (E2). Expect a textual merge on adjacent lines of `go2rtc-run`. Resolve it by adapting to whichever lands first. **[VERIFIED: W-11 spec read]**

### E7. The configure hook today
`snap/hooks/configure:13-38` validates `ports.https`, `tls.*`, `certsync.interval` and `detector`, and restarts **only** `frigate.nginx` and `frigate.certsync` on every `snap set`. go2rtc is not restarted today. **[VERIFIED: file read]**

### E8. Store posture and confinement
No new plug, slot or interface is needed:
- go2rtc already has `network` and `network-bind`;
- the new app reads only `$SNAP_COMMON`, which a strict snap owns.
- *(rev 2, F2)* arm64 is now a release arch on main. Nothing here is arch-specific: the bootstrap uses only the snap's own Python and shell tools on both arches.

**[VERIFIED: `snapcraft.yaml` apps/plugs read; AppArmor access to `$SNAP_COMMON` for the new app is UNVERIFIED until V11]** I know of no Store review policy about a snap's default LAN exposure. **[UNVERIFIED]** The posture argument is a quality one: the Store page will say "security cameras", and an anonymous LAN feed is the first thing a reviewer or user would flag.

### E9. The operator can already close it without a snap change
I ran the generator from this branch (system Python 3.12 / PyYAML 6.0.1 in a scratch directory; the snap uses Python 3.11) on three synthetic config.yml files:

| operator `go2rtc:` block | generated `rtsp.listen` | username set | password set | streams | `api.listen` | file mode |
|---|---|---|---|---|---|---|
| `rtsp: {username, password}` + one stream | `:8554` | true | true | operator's + `test`, `testclip` | `127.0.0.1:1984` | 600 |
| `rtsp: {listen: "127.0.0.1:8554"}` | `127.0.0.1:8554` | false | false | `test`, `testclip` | `127.0.0.1:1984` | 600 |
| none | `:8554` | false | false | `test`, `testclip` | `127.0.0.1:1984` | 600 |

**[VERIFIED: generator run, booleans printed]** *(rev 2, F2)* On main, `tests/test_go2rtc_config_gen.py` already exists. It calls `main()` with 4 positional arguments, and CI runs it. C5 extends it. Two catches:
- The generator runs only when **go2rtc** starts (`go2rtc-run:17-21`). Frigate's "Save & Restart" restarts Frigate, not go2rtc, so `sudo snap restart frigate.go2rtc` is required.
- Upstream's documented placeholder form `"{FRIGATE_GO2RTC_RTSP_PASSWORD}"` is **not substituted** in the snap. go2rtc's `ReplaceVars` matches only `${…}`, so the literal string `{FRIGATE_GO2RTC_RTSP_PASSWORD}`, which is public knowledge, would become the password. **[VERIFIED: source read of both]**

---

## 3. Locked decisions

| # | Decision | Status |
|---|---|---|
| D1 | What the login protects, and what it does not | locked |
| D2 | Default policy: login required on `:8554` for non-loopback clients | **pending Q1** (recommended) |
| D3 | Existing installs get the same policy at their next refresh | **pending Q1** (recommended) |
| D4 | The secret never enters config.yml or the generated go2rtc.yaml: go2rtc resolves the password's `${…}` from a credentials directory (rev 2, F1: password only) | locked |
| D5 | Credential: fixed username `frigate`, written literally (rev 2, F1), and a random 192-bit URL-safe password, generated by `go2rtc-run` when missing | locked |
| D6 | Fail closed: go2rtc does not start in `auth` mode without a readable, non-empty password file; recovery is an explicit restart (rev 2, F3) | locked |
| D7 | Operator precedence: operator credentials in config.yml win; the upstream `{FRIGATE_…}` placeholder form is detected and refused | locked |
| D8 | One snap option `rtsp.access` = `auth` \| `loopback` \| `open` | locked (default value per Q1) |
| D9 | The configure hook restarts go2rtc only when `rtsp.access` changed | locked |
| D10 | Surface the credential with `sudo frigate.rtsp-credentials`; rotation is a documented two-command step | locked |
| D11 | Home Assistant guidance is W-15's; W-16 adds only the template line and pointers | locked |
| D12 | Scope fence: go2rtc stays at main's pinned v1.9.14 (rev 2, F2); `:8555`, RTSPS and Frigate's `/api/config` redaction are not changed here | locked |
| D13 | Production host: the operator-only runbook (Appendix A) is available now, independent of the snap change | **pending Q2** |

### Decisions record

**D1. What the login protects, and what it does not.** go2rtc's RTSP login gates every non-loopback RTSP client and every method on its connection: viewing (DESCRIBE/PLAY), publishing into a stream (ANNOUNCE/RECORD), and backchannel audio towards the camera (E2). That is the reason to do it. It is more than privacy: an anonymous LAN client can today attach a producer to a camera's stream name, or talk through a two-way-audio camera. It is Basic auth over cleartext RTSP (E2), so it does **not** protect against someone who can sniff the LAN segment. The README must say so in one line, and must name `loopback` (D8) as the stronger choice when nothing on the LAN needs RTSP. Reason: an accurate claim beats a reassuring one. The maintainer's question was "are these on a secure connection", and the honest answer is "authenticated, not encrypted".

**D2. Default: login required (`rtsp.access=auth`). Pending Q1.** For a home NVR operator, the default should be safe without breaking the thing they most likely connect, Home Assistant. Rejected alternatives:
- `loopback` as default (option A): it closes the port entirely, but silently breaks HA's default RTSP live view and gives the operator no LAN path without a second step;
- `open` with documentation (option D): it leaves the anonymous ANNOUNCE/backchannel surface on every fresh install.

`auth` keeps the port and the upstream URL shape, and HA needs one template edit (W-15 D7). With `loopback`, HA's WebRTC fallback does not work on the production config without alias streams (E5). See §4 for the full comparison.

**D3. Existing installs get the policy at their next refresh. Pending Q1.** The generator regenerates `go2rtc.yaml` from the baseline on every go2rtc start (E1), so a new baseline reaches existing installs on refresh whether we want it to or not. The question is only whether we exempt them. The snap is not yet on `latest/beta`, so the installed base is edge users, today essentially the production host. Breaking anonymous RTSP consumers now costs one HA template edit on one host. Grandfathering would leave an exposure that has to be closed again at beta, with a migration marker to maintain. The new revision logs one line at go2rtc start: `go2rtc-run: RTSP login now required for LAN clients; see 'sudo frigate.rtsp-credentials'`. *(rev 2, F4)* It logs that line only when the effective listen scope (D7) is `lan` *(rev 3, nit 7: and the credential source is `snap`; a host on operator credentials, such as one that ran Appendix A, has nothing to change)*. A host whose RTSP is bound to loopback is not told about a LAN login it cannot use. The README states the change.

*(rev 4)* **The notice survives a kill.** "Created by this start" is not enough. At install and at the first refresh to this revision, snapd runs the configure hook after the services start, and a go2rtc restart the hook queues can stop `go2rtc-run` after it wrote the password but before it logged the line. The next start then finds a usable password and would never log it. So `go2rtc-run` creates `$SNAP_DATA/rtsp-d3.pending` just before it generates a new password, and after the generator it logs the line (same scope and source conditions) and removes the flag whenever the flag exists, whichever start that is. Reason: the line is the only place an owner learns why a LAN RTSP client now gets `401`; losing it on exactly the upgrade that causes the `401` defeats D3. Cost: a stop that lands between the log line and the flag's removal logs the line twice, which is harmless.

*(rev 2, F5)* **Mechanism if Q1 is answered with option 2 (login on new installs only).**
- A new `snap/hooks/install` runs `snapctl set rtsp.access=auth`. snapd runs that hook on a fresh install only, never on a refresh. Main has no install hook today.
- An **unset** key then means `open` in `go2rtc-run` and in the configure hook (D8, D9). An existing install therefore stays anonymous after the refresh.
- In that state, the D3 notice is replaced by `go2rtc-run: LAN RTSP is anonymous; run 'snap set frigate rtsp.access=auth'`. It is logged on every go2rtc start while the key is unset and the scope is `lan`.

Consequences:
- `snap unset frigate rtsp.access` on any install means `open`. The README must say so.
- Removing and reinstalling the snap gives `auth`.
- Cost at the beta promote: new installs are safe, but every edge install that has not opted in is still anonymous. Closing those needs a later revision that changes the unset default to `auth`. That is option 1's refresh break, deferred, possibly onto a larger installed base.
- An extra hook file, and the V10 variant in §7.

**[UNVERIFIED in this session: the install-hook-only-on-first-install behaviour is standard snapd semantics, not exercised here]**

**D4. Secret placement: go2rtc's credentials directory, placeholders everywhere else.**
- `go2rtc-run` exports `CREDENTIALS_DIRECTORY="$SNAP_COMMON/credentials"` before `exec go2rtc`.
- In `auth` mode, the generator writes `rtsp.username: frigate` as a literal *(rev 2, F1)* and `rtsp.password: "${GO2RTC_RTSP_PASSWORD}"`, double-quoted in the emitted YAML (see C2), into `go2rtc.yaml`.
- go2rtc resolves the password from the file of the same name at load (E2).
- *(rev 2, F1)* Only the password goes through `${…}`. go2rtc redacts every resolved value as a substring, in its logs and in `/api/streams` (E2). A resolved username `frigate` would turn every `frigate` in that output into `***`, including the snap's own paths. There is no username file. That also removes a failure mode: an empty username file would resolve to `""` and turn auth off.

Reasons:
1. The secret is never in config.yml, so Frigate's `/api/config` cannot leak it to the viewer role on 0.17.2–0.18.2 (E4).
2. It is never in `go2rtc.yaml`, so go2rtc's unauthenticated loopback `/api/config` cannot hand it to a local process (E2).
3. go2rtc registers the resolved password with its `SecretWriter`, so go2rtc's own log lines are redacted (E2). This complements W-11's sed (E6).
4. It uses an upstream go2rtc mechanism (`CREDENTIALS_DIRECTORY` is systemd's credential convention), with no patch to the pinned binary.

Rejected alternatives:
- generator substitution of `{FRIGATE_…}` (upstream `create_config.py` parity): the literal would land in `go2rtc.yaml`, and so be exposed by reason 2;
- storing the value in a snap option: it would sit in snapd state and in shell history (`snap set … password=…`), and `snap get` would print it.

`$SNAP_COMMON` (not `$SNAP_DATA`) is used so that the credential survives `snap revert` unchanged and HA keeps working across a revert-and-refresh. Directory mode `0700`, files `0600`, owner root.

**D5. The credential.**
- **Username:** the fixed `frigate`. It is not a secret. *(rev 2, F1)* It is written literally into `go2rtc.yaml` and is never resolved through `${…}` (D4). There is no username file. It satisfies Frigate's own redaction regex `[a-zA-Z0-9_-]+` (`frigate/const.py:86`) in case it ever appears in a URL that Frigate logs.
- **Password:** `secrets.token_urlsafe(24)` from the snap's Python 3.11. That is 32 characters of 192-bit entropy, in the alphabet `A–Z a–z 0–9 - _`. That alphabet goes into an RTSP URL and an HA template without percent-encoding (no `@ : / % #`).
- *(rev 3, SF3)* **Usable password file.** The file is usable only when all of these hold:
  - it is a regular file (`-f`; `-r` and `-s` are also true on a directory);
  - it is readable;
  - it contains at least one non-whitespace character. go2rtc trims the value (`creds.go:48`), so a file holding only whitespace resolves to `""`. `rtsp.go:73` gates auth on the username alone, and `Validate` then accepts `Basic base64("frigate:")` (`pkg/tcp/auth.go:88-103`, `:137-139`): a known credential.

  A missing, empty, whitespace-only, unreadable or non-regular file is unusable, and D5 and D6 treat all of these the same way. An implementation sketch, which never prints the value: `[ -f "$P" ] && [ -r "$P" ] && grep -q '[^[:space:]]' "$P"`. **[VERIFIED: source read at v1.9.14]** *(rev 5)* Amended by D5 rev 5 below: the sketch is the rev 3 test, and a usable file must also be one line of `[A-Za-z0-9_-]`, at least 16 characters (`rtsp_pw_usable` in `spike/bin/lib-rtsp.sh`). The cases are no longer treated the same way: only a missing file or a blank regular file is (re)generated; any other file that fails the rule is never written over, and D6 refuses.

  *(rev 5)* **Usable also means YAML- and URL-safe.** go2rtc substitutes `${NAME}` into its YAML text before parsing it, and a file holding a `"`, `\`, a newline or `: ` breaks the parse; go2rtc 1.9.14 then runs on its built-in defaults, with an anonymous API and anonymous RTSP on every interface. So a usable password file holds exactly one line (one optional trailing newline) of the token_urlsafe alphabet `[A-Za-z0-9_-]`, at least 16 characters. Only a missing or blank file is (re)generated; a non-blank file that fails the rule was written on purpose and is never overwritten: D6 refuses. Every other credential file that `go2rtc.yaml` references as `${NAME}` must be one line of the same alphabet, in every mode, or `go2rtc-run` refuses to start; the same holds for a go2rtc `env:` value a reference names. The generator writes every string that holds a `${…}` reference double-quoted, refuses a reference in a mapping key or a non-string `env:` key, and refuses any reference that would change the parsed structure once go2rtc substitutes it (it substitutes a token that breaks any unquoted scalar, parses, and compares with the config tree). *(rev 5)* What this gives: no value from go2rtc's `env:` section or from a credential file that `go2rtc-run` checked can break go2rtc's parse, and a reference name containing `/` is refused (R35). It does not cover snapd's process environment, which go2rtc also reads (R33; not operator input), go2rtc's `/api/restart`, which re-reads the files without `go2rtc-run`'s check (F4), or a file changed between the check and go2rtc's read.
- **When it is generated:** by `go2rtc-run` on start whenever the password file is missing or unusable *(rev 3, SF3)* *(rev 5: only when it is missing or a blank regular file; a non-blank file that fails the D5 rev 5 rule is not overwritten, and D6 refuses)*, under `umask 077`, written to a temp file and renamed. The value is never printed. This covers a fresh install and the first start after refresh (D3) in one code path. *(rev 3, SF3)* A path that exists but is not a regular file, such as a directory, is never written over (`mv -f` would move the temp file *into* a directory). D6 then refuses.

The generator (Python) does not read the files at all. It only writes placeholders, so it cannot leak the value even by accident.

**D6. Fail closed.** go2rtc leaves an unresolved `${NAME}` literally in place (E2). A missing file would therefore make the password the public string `${GO2RTC_RTSP_PASSWORD}`, and *(rev 2, F3)* an empty file would make it the empty string (E2). So, in `auth` mode, `go2rtc-run` checks after the bootstrap that the password file is usable (D5 *(rev 3, SF3)*: a regular, readable file with at least one non-whitespace character; *(rev 5)* and one line of `[A-Za-z0-9_-]`, at least 16 characters, per D5 rev 5) (*rev 2, F1:* there is no username file). If not, it logs `go2rtc-run: ERROR rtsp credentials unavailable; refusing to start` and exits non-zero before `exec`.

*(rev 2, F3)* snapd's `on-failure` restart does **not** recover from this. The snap declares no `restart-delay`, so the generated unit restarts after systemd's 100 ms default. It then hits the default start limit (5 starts in 10 s) and stays `failed`. That happens within seconds, as long as each failed start takes less than about 2 s, which an exit before `exec` does. **Recovery:** fix the cause, then run `sudo systemctl reset-failed snap.frigate.go2rtc.service && sudo snap restart frigate.go2rtc`. The README states this step.

*(rev 3, SF2)* Why `reset-failed` is needed:
- The start limit applies to every kind of start, manual ones included (`man systemd.unit`, `StartLimitIntervalSec=`). A bare `snap restart` inside the 10 s window opened by the failing burst is therefore refused ("start request repeated too quickly").
- `systemctl reset-failed` flushes the counter. On a unit that has not failed it is harmless.
- `snap restart` does not reset the counter itself. In snapd's source at tag 2.67, `Restart` is `Stop` followed by `systemctl start` (`systemd/systemd.go:1176-1184`), and none of `systemd/systemd.go`, `wrappers/services.go` or `overlord/servicestate/servicestate.go` contains `reset-failed`.

**[VERIFIED: man page on this laptop (systemd 255); snapd source read at tag 2.67. The installed snapd 2.77 source and the go2rtc unit on `m8-gate` are UNVERIFIED.]** **[VERIFIED: a snapd-generated `Restart=on-failure` unit on this laptop has no `RestartSec`/`StartLimit*` lines, and `systemctl show` resolves it to `RestartUSec=100ms`, `StartLimitBurst=5`, `StartLimitIntervalUSec=10s`. The go2rtc unit on `m8-gate` is UNVERIFIED; V2 exercises it.]** Rejected: a `restart-delay` long enough to stay under the start limit. It would slow every crash restart of the service that all camera inputs depend on. A fail-closed exit is a broken-host state that needs the operator anyway.

Frigate then shows its camera streams as down, which is loud, rather than serving a known password. Reason: an anonymous or known-password listener is worse than a visible outage. Rejected: falling back to `loopback` silently, because it hides a broken host behind a working-looking UI.

**D7. Operator precedence.** (Revised after the builder check: the first draft tested only the username. That would have kept upstream's documented shape, a literal username with `password: "{FRIGATE_GO2RTC_RTSP_PASSWORD}"`, and so served a public password.)
- **What counts as valid operator credentials.** Both `rtsp.username` and `rtsp.password` are non-empty strings, and **neither** matches `^\{FRIGATE_[A-Za-z0-9_]+\}$` (upstream's Docker placeholder form, which the snap does not substitute, E9). Anything else is invalid: only one of the two set, an empty value, a non-string, or the placeholder form in either field. *(rev 3, SF3)* "Non-empty" means non-empty after stripping whitespace, as for the password file (D5). A whitespace-only operator value is invalid, so the snap path never accepts an empty password. *(rev 3, nit 5)* A `${NAME:default}` reference with an **empty** default (go2rtc's default form, `creds.go:55,64-66`) is invalid too. It can resolve to `""`, and in the username that would turn auth off (`rtsp.go:73`).
- **`auth` mode.**
  - Valid operator credentials are kept exactly as written. This is upstream parity: the documented `go2rtc.rtsp` block keeps working. The generator logs `operator rtsp credentials in use`, with no values, and E4's `/api/config` exposure applies, which the README states.
  - Invalid operator credentials: the generator logs a WARN naming the offending key(s), never a value, and replaces **both** fields with the snap credential: the literal `frigate` plus the password placeholder *(rev 2, F1)*.
  - No operator credentials: the snap credential *(rev 2, F1)*.
- **`open` mode.**
  - Valid operator credentials are kept.
  - Invalid ones: the generator logs the same WARN and **removes** both fields, so the listener is anonymous, as `open` declares. Reason: a "login" with a public or empty password is false assurance, which is worse than an honestly open port. Injecting the snap credential would contradict the mode.
- **`loopback` mode.** The listen address is forced, and the credential fields are left as merged. They are moot, because loopback is exempt (E2).
- *(rev 2, N3)* **Operator `${…}` values.** An operator value that is itself a `${NAME}` reference passes the validity test, unless it is the snap's own `${GO2RTC_RTSP_PASSWORD}`. go2rtc may resolve it, from a file the operator put in the credentials directory or from the environment. If it does not resolve, go2rtc serves it literally (E2). The generator therefore logs a WARN naming the key, never a value, and keeps the value. *(rev 3, nit 5)* The same WARN covers the `${NAME:default}` form with a non-empty default. Rejected: refusing it, which would break an operator's own working credentials file.
- **The operator's `rtsp.listen`** is honoured in `auth` and `open`, and forced in `loopback`. *(rev 3, nit 4)* Two cases are documented, not recommended:
  - A single non-loopback address breaks Frigate's `rtsp://127.0.0.1:8554` inputs and every exec source, which publish to `127.0.0.1` (E3).
  - An empty listen turns the RTSP server off, with the same effect (E3).

  The README says so. The generator does not refuse either, because both are operator choices that upstream allows.
- **Credential source marker.** The generator writes the credential source it applied to `$SNAP_DATA/rtsp-credentials.source`: one word, `snap`, `operator` or `none`, mode 0600. `frigate.rtsp-credentials` (D10) reads it, so the command never has to parse config.yml. The configure hook's D9 comparison keeps using only `rtsp-access.applied`.
- *(rev 2, F4)* **Listen-scope marker.** Next to it, the generator writes `$SNAP_DATA/rtsp-listen.scope`, mode 0600. It holds one word for the **effective** `rtsp.listen`, after every merge and force:
  - `loopback` when the host part is in `127.0.0.0/8`, `localhost` or `::1`;
  - `off` when the value is empty (go2rtc then opens no RTSP listener, `rtsp.go:44-46`);
  - `lan` otherwise. That includes an all-interfaces bind and a single LAN interface.

  The D3 notice, D10 and V12 key on this scope, not on the mode. Reason: an operator `rtsp.listen` on loopback is honoured in `auth` mode, and the hub's config writes exactly that (`tests/hub/make-config.sh:21-25,61` at `9000f91`). Keyed on the mode, that host would be told to set up a LAN login on a port LAN clients cannot reach, and V12 would false-fail.

**D8. One snap option: `rtsp.access` = `auth` | `loopback` | `open`.**
- `auth` (default per Q1): D4–D7 apply.
- `loopback`: the generator forces `rtsp.listen: "127.0.0.1:8554"`, the way it already forces `api.listen`, and logs a redacted WARN if the operator's listen was overridden. No credential is needed. Frigate is unaffected (E3). HA live video over RTSP stops (W-15 R6). HA's WebRTC option works only with go2rtc streams named after the cameras (E5). *(rev 2, N4)* It binds IPv4 loopback only. A local client that connects to `::1`, for example an HA instance on the same host over IPv6, is refused and must use `127.0.0.1`.
- `open`: no snap credential is injected. This is upstream parity, an explicit opt-in to an anonymous LAN restream.

The configure hook rejects any other value: `fail "rtsp.access must be auth|loopback|open"`. An unset key means the Q1 default *(rev 2, F5)*:
- `auth` under option 1;
- `loopback` under option 3;
- `open` under option 4;
- under option 2, the install hook sets `auth` on fresh installs, and an unset key means `open` (D3).

The plan pins the same default in both readers. `go2rtc-run` reads the value with `cfg_get rtsp.access <default>` from `lib-wait.sh` *(rev 2, F2: main's existing reader, `spike/bin/lib-wait.sh:28` at `9000f91`, already sourced by five of the snap's scripts)*, and passes it to the generator as a fifth argument.

Reasons:
- one knob covers options A, B/C and D (§4), so an operator can pick their trade-off without editing YAML in Frigate's editor;
- policy that sits outside config.yml cannot be lost when the Frigate UI rewrites that file.

Rejected: separate boolean options. They allow contradictory combinations.

**D9. Restart go2rtc only when `rtsp.access` changed.**
- `go2rtc-run` records the mode it applied in `$SNAP_DATA/rtsp-access.applied` (one word).
- The configure hook compares the new effective value (empty means the Q1 default, D8 *(rev 3, nit 1)*) with that file. It runs `snapctl restart frigate.go2rtc` only when they differ, or when the file is missing *and* the go2rtc service is active. It keeps the existing nginx/certsync restart.

Reason: restarting go2rtc drops every camera feed for a few seconds, and an unrelated `snap set ports.https=…` must not cause that (E7). At install time the restart is skipped, as today's `|| true` pattern does.

*(rev 4)* **The starting stamp.** The last sentence above did not hold: snapd runs the configure hook after the services start, so at install and at the first refresh to this revision go2rtc is already active while `rtsp-access.applied` does not exist yet, and the rule as written restarted go2rtc once more. So `go2rtc-run` also writes the mode it read to `$SNAP_DATA/rtsp-access.starting`, on every start, right after it reads and validates the mode and before the credential steps (a fail-closed start writes it too). The hook compares the new effective value with `rtsp-access.applied` when that exists, otherwise with `rtsp-access.starting`; it restarts go2rtc only when they differ, or when neither file exists and the service is active. A value set in the same change as the install or refresh is not yet visible to the starting `go2rtc-run`, so its stamp differs and the one restart it then needs still happens. Reason: each go2rtc restart drops the feeds and restarts the preloaded camera producers, and on the hub that is one camera login per ezviz camera (two in the repository's hub configuration); the extra restart had no purpose. Residual cost: nothing orders the hook's read against `go2rtc-run`'s first lines. If the hook reads before the stamp exists, it falls back to the rule above and restarts once: one extra restart, two camera logins on the hub. That is the pre-rev-4 behaviour, and it is judged unlikely because the hook reaches this check only after its own reads, validation and the nginx/certsync request.

*(rev 5)* **The starting stamp wins.** `go2rtc-run` writes the stamp first and the applied marker last, so the stamp is always at least as new; when they differ, a start is in flight or died half-way, and the applied marker describes a process that no longer exists. Trusting it could leave go2rtc running `open` after the owner set `auth`. So when the stamp exists, the hook skips the restart only when the requested value, the stamp and the applied marker all agree; a missing applied marker counts as differing. Without a stamp the rule above holds. Cost, accepted: a hook that reads while a first start is between its stamp and its applied marker restarts once (two camera logins on the hub); a hook that reads before the stamp is written (tens of milliseconds) still sees the old state. *(rev 5)* That residual is fail-open in direction: after a back-to-back `snap set frigate rtsp.access=open` then `rtsp.access=auth`, if the second hook reads before the `open` start has written its stamp, it skips the restart and go2rtc keeps running `open` until its next restart. F5(1) on the card is the VM check for it.

*(rev 2, N6)* `rtsp-access.applied` is written before `exec` (C1 step 4). If go2rtc itself then fails, the file still names the mode, so setting the same value again does not restart it. The recovery is the documented `sudo snap restart frigate.go2rtc` (D6). The fail-closed exit (D6) happens before step 4, so it never writes the file.

**D10. Surfacing and rotation.**
- **The command.** A new app, `frigate.rtsp-credentials` (`bin/rtsp-credentials`, bash, no plugs). When `rtsp-credentials.source` is `snap`, it prints exactly 3 lines:
  - `username: frigate`;
  - `password: <value>`;
  - `ha-template: rtsp://frigate:<value>@<frigate-host>:8554/{{ live.streams.values() | first }}`, with `<frigate-host>` left as a literal placeholder. This is the W-15 D7 expression, so the two items give one answer.
- **Who can run it.** Run as non-root, the files are unreadable. It then prints `run with sudo` to stderr and exits 1, with nothing on stdout.
- **Other sources.** When the source is `operator`, it prints one line saying the operator's config.yml credentials are in use, and does not read config.yml. When the source is `none` (`open` mode, or `loopback`), it prints one line saying that no RTSP credential is in use. *(rev 2, F4)* In `loopback` mode, the scope line below is printed instead.
- *(rev 2, F4)* **Loopback scope.** It reads `rtsp-listen.scope` (D7) first. When the scope is `loopback`, it prints one line, `RTSP is bound to loopback; no LAN credential needed`, whatever the source. When the scope is `off`, it prints one line, `RTSP listener is off`. In both cases it exits 0. It prints the 3 credential lines only when the scope is `lan` and the source is `snap`.
- *(rev 3, nit 6)* **No markers.** If `rtsp-listen.scope` or `rtsp-credentials.source` is missing, go2rtc has not started on this revision. The command prints one line, `go2rtc has not started on this revision`, to stderr and exits 1.
- **Rotation** is documented, not a subcommand: `sudo rm /var/snap/frigate/common/credentials/GO2RTC_RTSP_PASSWORD && sudo snap restart frigate.go2rtc`. D5 regenerates the file on start. Reason: a `--rotate` subcommand would need to restart a service from an app context, which brings a second code path and a permission question (`snapctl restart` from an app, **[UNVERIFIED]**) for a rare action.

**D11. Home Assistant: W-15 owns the guidance, and W-16 points to it.** (Revised after the builder check found the parallel W-15 spec.) W-15 already specifies the HA hookup, including the RTSP URL template for the login case (E5). W-16 therefore does **not** write a README "Home Assistant" section. It adds to its "Network exposure" subsection (C6):
- one line saying that HA's Frigate integration needs the RTSP URL template with the credential once `rtsp.access=auth`;
- the template expression, identical to W-15 D7 and to D10's output;
- one line saying that `rtsp.access=loopback` stops HA's RTSP live view.

If W-15 lands a README HA section first, the W-16 build adapts its lines to sit under it instead of duplicating it. Reason: one item, one answer, and the maintainer's rule against restructuring another item's text at merge time.

Two-way audio is W-15's subject (its §6 verdict: not feasible with these cameras), not designed here.

**D12. Scope fence.**
- *(rev 2, F2)* go2rtc stays at main's pinned version, v1.9.14. The auth and credential code is identical in v1.9.13, v1.9.14 and v1.9.15 (E2), and a version bump is its own item.
- `:8555` (WebRTC) is unchanged. It carries media only after an authenticated signalling exchange through nginx.
- RTSPS is not added.
- Frigate's `/api/config` redaction gap is not patched. D4 avoids it for snap-managed credentials, and upstream `dev` fixes it (E4).

**D13. Production host now (pending Q2).** Appendix A closes the production host today with an operator-only `go2rtc.rtsp` block in config.yml. It needs no snap change, and the generator already passes the block through (E9). Its cost is E4: until the snap change replaces it, the viewer account can read that password through `/api/config`. Once the snap change ships, the maintainer can remove the block and use the snap credential (Appendix A, step 8). *(rev 2, F4)* If the step-7 loopback variant was used instead, its `listen` block must be removed too. Otherwise HA stays dark after the snap fix.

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

*(rev 2, F5)* Q1's option 2 (login on new installs only) is C for fresh installs and D for existing ones until their owners opt in. Its mechanism and its beta-promote cost are under D3.

### 4a. The production host under each answer *(rev 3, SF1)*

The production host is an existing install that tracks `latest/edge`. The merge reaches it at its next auto-refresh (R9). Q1 (the snap default, card Q3) and Q2 (what to do on the host now, card Q4) are independent, so every pair is listed. The columns are:
- **go2rtc after the refresh:** mode / scope / credential source (D7, D8);
- **HA live video:** HA's RTSP live view through the Frigate integration;
- **V12 expects:** the production check (§7);
- **Moving to the snap credential later:** Appendix A step 8.

Under Q1 options 2 and 4 the host keeps an unset key, which means `open`.

| Q1 | Q2 | go2rtc after the refresh | HA live video | V12 expects | Moving to the snap credential later |
|---|---|---|---|---|---|
| 1 login everywhere | 1 operator login now | `auth` / `lan` / `operator` | unchanged | `401` | remove the block; set HA's template from `sudo frigate.rtsp-credentials` |
| 1 | 2 loopback now | `auth` / `loopback` / `snap` | stays dark | `loopback` | remove the step-7 `listen` block; set HA's template |
| 1 | 3 nothing now | `auth` / `lan` / `snap` | `401` until HA's template is set | `401` | — |
| 2 new installs only | 1 | `open` / `lan` / `operator` (D7 keeps valid ones) | unchanged | `401` | `snap set frigate rtsp.access=auth` **first**, then remove the block |
| 2 | 2 | `open` / `loopback` / `none` | stays dark | `loopback` | `snap set frigate rtsp.access=auth`, then remove the `listen` block |
| 2 | 3 | `open` / `lan` / `none`, with the anonymous-LAN notice | unchanged, anonymous | `OPEN` (labelled, not a pass) | `snap set frigate rtsp.access=auth`; set HA's template |
| 3 loopback default | 1 | `loopback` / `loopback` / `none` (listen forced) | **goes dark at the refresh**, despite the operator login | `loopback` | `snap set frigate rtsp.access=auth` restores HA with the operator login; then remove the block for the snap credential |
| 3 | 2 | `loopback` / `loopback` / `none` | stays dark | `loopback` | `snap set frigate rtsp.access=auth`, then remove the `listen` block |
| 3 | 3 | `loopback` / `loopback` / `none` | **goes dark at the refresh** | `loopback` | `snap set frigate rtsp.access=auth`; set HA's template |
| 4 open default | 1 | `open` / `lan` / `operator` | unchanged | `401` | `snap set frigate rtsp.access=auth` **first**, then remove the block |
| 4 | 2 | `open` / `loopback` / `none` | stays dark | `loopback` | `snap set frigate rtsp.access=auth`, then remove the `listen` block |
| 4 | 3 | `open` / `lan` / `none` | unchanged, anonymous | `OPEN` (labelled, not a pass) | `snap set frigate rtsp.access=auth`; set HA's template |

Consequences that are easy to miss:
- Under Q1 option 3, the operator login from Q2 option 1 does **not** keep HA working through the refresh. The forced loopback listen wins (D8). The card's Q2 text says "with the login already in place that refresh changes nothing for HA", and that holds only if Q1 is not option 3.
- Under Q1 options 2 and 4, removing the Appendix A block **without** first running `snap set frigate rtsp.access=auth` silently re-opens anonymous LAN RTSP.
- `snap set frigate rtsp.access=…` restarts go2rtc when the mode changes (D9). Recordings then get a gap of a few seconds.

---

## 5. Components

**C1. `spike/bin/go2rtc-run`** (changed, pre-exec only; D4, D5, D6, D9). New order:
1. *(rev 2, F2)* `. "$SNAP/bin/lib-wait.sh"`, then `MODE=$(cfg_get rtsp.access <Q1 default>)` (D8). `cfg_get` already maps an unset key, or a failing `snapctl`, to the default.
2. If `MODE=auth`:
   - `install -d -m 0700 "$SNAP_COMMON/credentials"`;
   - if `GO2RTC_RTSP_PASSWORD` is missing or unusable (D5 *(rev 3, SF3)*; a non-regular path is left alone and D6 refuses; *(rev 5)* only a missing or blank file is written, and a non-blank file that fails the D5 rev 5 rule is left alone and D6 refuses), write a value from `"$SNAP/usr/bin/python3.11" -c 'import secrets;print(secrets.token_urlsafe(24))'` under `umask 077` to `GO2RTC_RTSP_PASSWORD.tmp`, then `mv -f` it into place. The value is never echoed. *(rev 2, F1)* There is no username file;
   - the D6 check, which on failure logs the ERROR line and runs `exit 1`. A failed write or `mv` in the step above must take the same ERROR path, rather than aborting silently under `set -e`, so that V2 sees the line.
3. The existing generator call, with `"$MODE"` as the fifth argument.
   - *(rev 2, F4)* After it, the D3 notice. It is logged only when the password file was created by this start, `rtsp-listen.scope` reads `lan`, and *(rev 3, nit 7)* `rtsp-credentials.source` reads `snap`. It moved here from step 2 because the scope is known only after the generator. *(rev 4)* "Created by this start" is replaced by the `rtsp-d3.pending` flag (D3, rev 4): logged when the flag exists, then the flag is removed.
   - *(rev 2, F5)* Under Q1 option 2, with the key unset and the scope `lan`, the anonymous-LAN notice (D3) instead, on every start.
4. `printf '%s\n' "$MODE" > "$SNAP_DATA/rtsp-access.applied"`.
5. `export CREDENTIALS_DIRECTORY="$SNAP_COMMON/credentials"`. It is exported in every mode: harmless when unused, and one code path.
6. The existing exec/tee line, **untouched**: W-11 owns it.

The header comment gains a paragraph on the credential model.

**C2. `spike/bin/go2rtc-config-gen.py`** (changed; D4, D7, D8). It accepts `argv[5]` ∈ {`auth`, `loopback`, `open`}. With 4 arguments it defaults to `auth`, so the old call shape keeps working during the merge. *(rev 2, F2)* Main's generator accepts exactly 4 positional arguments today (`go2rtc-config-gen.py:120` at `9000f91`), so this relaxes that check. Any other value gives exit 2 with a usage line. After the deep merge and the `api.listen` force:
- `loopback`: force `rtsp.listen = "127.0.0.1:8554"` (a constant `FORCED_RTSP_LOOPBACK_LISTEN`), with a redacted WARN if the operator's value differed.
- `auth` and `open`: apply D7's validity test to the pair and branch exactly as D7 says, including the N3 WARN *(rev 2, N3)*.
- All modes: write `rtsp-credentials.source` and *(rev 2, F4)* `rtsp-listen.scope`. Their directory is an optional sixth argument, defaulting to the output file's directory, so that the unit tests can point it at a temp directory.

The password placeholder must be emitted **double-quoted** (`password: "${GO2RTC_RTSP_PASSWORD}"`). *(rev 2, F1)* The username is the literal `frigate`. go2rtc substitutes on the raw bytes before parsing YAML (E2), so an unquoted substituted value could be re-typed by YAML, for example an all-digit token. A double-quoted string of the D5 alphabet has no escape characters. Implementation is left to the builder: a `yaml.SafeDumper` subclass with a representer for a small `QuotedStr` marker type, or a post-dump line rewrite. The unit test pins the emitted lines. The docstring's MODEL list and DIVERGENCES list are updated.

**C3. `snap/hooks/configure`** (changed; D8, D9). Add the validation:

```sh
R=$(snapctl get rtsp.access) || R=""
[ -z "$R" ] || [ "$R" = auth ] || [ "$R" = loopback ] || [ "$R" = open ] || fail "rtsp.access must be auth|loopback|open"
```

Then add the D9 conditional `snapctl restart frigate.go2rtc 2>/dev/null || true`, comparing `${R:-auth}` with `$SNAP_DATA/rtsp-access.applied`. *(rev 2, F5)* In place of `auth`, use the Q1 default (D8): `open` under option 2.

**C4. `spike/bin/rtsp-credentials`** (new) and an app entry `rtsp-credentials: command: bin/rtsp-credentials` with no plugs in `snap/snapcraft.yaml`. The behaviour is set by D10. It reads `$SNAP_DATA/rtsp-credentials.source` and *(rev 2, F4)* `rtsp-listen.scope` (D7), not `snapctl get`, because the markers report what go2rtc is actually running with, not what was last set. *(rev 2, N1)* The earlier second reason, that apps outside hooks may not call `snapctl get`, is dropped: main's daemons already call it (`lib-wait.sh:28`). The password file is written without a trailing newline. go2rtc trims whitespace anyway (`creds.go:48`, `strings.TrimSpace`).

**C5. `tests/test_go2rtc_config_gen.py`** *(rev 2, F2: it exists on main, so it is extended, not created; Python `unittest`, standard library plus PyYAML).* The new V1 cases join its `run_main` helper, which gains the optional mode and marker-directory arguments. Its existing 4-argument cases must stay green under the new `auth` default. CI's lint-test job already runs it (`python3 -m unittest discover -s tests`, `.github/workflows/lint-test.yml:68-76` at `9000f91`). It covers §7 V1.

**C6. Docs.**
- README: a "Network exposure" subsection listing ports, binds and auth for 8971, 8554 and 8555 and the loopback-only 1984/5000/5001; the `rtsp.access` row in the options table; the D1 caveat; the D3 change note; the D11 lines (template plus pointer, no separate HA section); rotation per D10; and *(rev 2, F3)* the recovery step for a fail-closed go2rtc (D6).
- `docs/superpowers/specs`: this file.

**C7. `tests/spike-smoke.sh`** (changed). Full gate: V3–V10, plus V14 *(rev 2, F1)*. nvr-safe: V12 only, read-only. *(rev 3, nit 2)* The full gate also runs V2, V11 (the scoped journal sweep) and V13. V1 runs in CI (C5).

**C8. `snap/hooks/install`** *(rev 2, F5; only if Q1 is answered with option 2)* (new): `snapctl set rtsp.access=auth`, nothing else (D3).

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
- **R9. The merge is the deploy.** `release-on-merge.yml` releases every merge to `main` to `latest/edge`, and the production host tracks `latest/edge` with snapd auto-refresh. So under Q1 option 1, HA's RTSP live view on the production host breaks at the host's next auto-refresh after the merge, without a separate deploy step. Mitigation: if Appendix A's operator credentials are already in place, the refresh changes nothing, because D7 keeps valid operator credentials and HA's template stays valid. Otherwise the plan's merge step tells the maintainer that the HA template edit (W-15 D7, with `sudo frigate.rtsp-credentials`) is due when the host refreshes. A `snap refresh --hold` is the maintainer's call. *(rev 3, SF1)* That mitigation holds for Q1 option 1. For every option, the plan's merge step quotes the §4a row that matches the answers given:
- Under option 3, HA goes dark at the refresh even with Appendix A's login, until `snap set frigate rtsp.access=auth`.
- Under options 2 and 4, nothing changes for HA, and the host stays as open or as closed as it is now.
- **R10. Merge order with W-11 and PR #6.** Both touch `go2rtc-run` (and W-11 touches `tests/spike-smoke.sh`). Per the maintainer's rule, the later branch adapts to main's shape, and never restructures the other item's lines. *(rev 2, F2)* M9 T11 (the exec/echo/expr filter, M9 D13) is the next editor of `go2rtc-config-gen.py` and `go2rtc.yaml.in`. Main sequences it **after** W-16 (`go2rtc-config-gen.py:52-58` docstring and `docs/m9-findings.md:221`, both at `9000f91`). W-16 lands first, and T11 adapts to its shape.

## 7. Verification plan

All gate assertions run on the `m8-gate` VM unless marked nvr-safe. *(rev 3, SF1)* So that the assertions do not depend on the Q1 default, the gate runs `snap set frigate rtsp.access=auth` explicitly before V2–V7, V9 and V14. V8 and V10 cover the other modes and the default. "Non-loopback address" means the VM's primary address, taken from `ip -4 route get` on the default route. The harness **asserts that this address is not in `127.0.0.0/8`** before using it. Reason: a loopback probe returns `200` with auth on (E2), so a harness that accidentally probes loopback would pass V3 against a broken build. Each item names what it catches, and how a wrong implementation could still pass.

- **V1. Generator unit tests (C5)**, with synthetic values only:
  - (a) no operator block, `auth` → *(rev 2, F1)* `username: frigate` as a literal and the password placeholder double-quoted (exact line match), and no `${GO2RTC_RTSP_USERNAME}` anywhere in the output;
  - (b) operator literal credentials, `auth` → kept as written;
  - (c1) operator literal username with password `{FRIGATE_GO2RTC_RTSP_PASSWORD}`, `auth` → both fields replaced by the snap credential (literal `frigate` plus the password placeholder), and the WARN names `rtsp.password` only;
  - (c2) the placeholder form in the username → the same result;
  - (c3) a username with an empty or missing password, `auth` → the snap credential;
  - (c4) the c1 input in `open` → both fields absent from the output, with a WARN;
  - (d) `loopback` with operator `rtsp.listen: ":8554"` → forced to `127.0.0.1:8554`;
  - (e) `open` with no operator credentials → no `rtsp.username`/`password` keys;
  - (f) a bad mode → exit 2;
  - (g) 4-argument call → behaves as `auth`;
  - (h) the output file is mode 600 and stderr never contains an operator credential value;
  - (i) `rtsp-credentials.source` reads `snap`/`operator`/`none` for the a/b/e cases;
  - (j) *(rev 2, F4)* `rtsp-listen.scope` reads `loopback` for `auth` with operator `rtsp.listen: "127.0.0.1:8554"` (the hub's shape), `lan` for `:8554` and for the baseline, `off` for an empty listen, and `loopback` in `loopback` mode;
  - (k) *(rev 2, N3)* operator `password: "${SOME_NAME}"` in `auth` → kept, and the WARN names `rtsp.password` with no value;
  - (l) *(rev 2, F2)* the existing 4-argument cases in the file pass unchanged;
  - (m) *(rev 3, SF3, nit 5)* in `auth`, an operator password of `"   "` → the snap credential, with a WARN; an operator username of `"${X:}"` (empty default) → the snap credential, with a WARN; `"${X:secret}"` → kept, with a WARN.

  *Catches* precedence, force and quoting bugs. *Mutations that must fail the suite:* test only the username in the validity check (the first-draft bug; c1 fails); swap the D7 precedence; drop the loopback force; emit the placeholder unquoted; delete the `{FRIGATE_` check; keep invalid credentials in `open` (c4 fails); *(rev 2)* route the username through `${…}` (a fails); derive the scope from the mode instead of the effective listen (j fails).
- **V2. Fail closed (D6).** With `auth` mode and the password file replaced by an empty file made immutable (`chattr +i`), so the bootstrap cannot rewrite it, expect:
  - `snap restart frigate.go2rtc`, then the unit in failed or auto-restart state (*rev 2, F3:* expected to settle in `failed` once the start limit is hit, D6);
  - the ERROR line in the journal;
  - no listener on `:8554`.

  *(rev 2, F3)* Then remove the immutable bit and run `sudo snap restart frigate.go2rtc` **explicitly**: the unit does not recover by itself (D6). *(rev 3, SF2)* Run D6's recovery command, `sudo systemctl reset-failed snap.frigate.go2rtc.service && sudo snap restart frigate.go2rtc`. A bare restart inside the start-limit window is refused, and V2 would false-FAIL. Assert recovery:
  - the unit is active;
  - the password file is usable (D5, tested with `grep -q`, never printed);
  - an anonymous non-loopback DESCRIBE returns `401`.

  *(rev 3, SF3)* **V2b and V2c** repeat V2 with the same expectations, using an immutable file that holds only a newline (V2b) and a directory in place of the file (V2c). The point of V2b: a `[ -s ]` check would pass a newline-only file, go2rtc would trim it to `""`, and the host would serve the known credential `frigate:` with an empty password.

  *Catches* a missing D6 check. *(rev 2, F3)* Without that check, the empty file would resolve to the empty string (E2), and go2rtc would start with the known credential `frigate:` and an empty password. A missing file would give the literal `${…}` instead. *How a wrong implementation could still pass:* a check for "file exists" only, without "non-empty", would let go2rtc start, which this empty-file case is built to expose. A check that passes here but breaks placeholder resolution in another way is caught by V4/V4b.
- **V3. Anonymous DESCRIBE on the non-loopback address → `401`.** Covers `test` and one camera-style stream (`testclip`). *Catches* auth not applied. *A wrong implementation that still passes:* one that probes loopback, which is prevented by the address assertion above.
- **V4. Authenticated DESCRIBE → `200`.** The Basic header is built as root from the literal username and the password file *(rev 2, F1)*, inside the harness, and never echoed. **V4b:** a DESCRIBE with the password set to the literal string `${GO2RTC_RTSP_PASSWORD}` → `401`. *Catches* go2rtc not resolving the placeholder, for example when `CREDENTIALS_DIRECTORY` is not exported: V3 would still pass, because any configured password challenges, but V4 fails and V4b passes. Together they also catch the literal-placeholder failure, where V4b would return `200`.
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
  - install the new artifact with `--dangerous` over it → the password file created (*rev 2, F1:* no username file), the D3 line logged once, anonymous → `401`;
  - restart go2rtc → the password file is unchanged (sha256 compared, not printed), and the D3 line is not logged again;
  - `snap revert` → anonymous `200` (documented R7); refresh forward → the same credential.

  *Catches* regeneration on every start, which would break HA after every restart, and a `$SNAP_DATA` placement, which a revert would roll back.

  *(rev 2, F5)* **Variant if Q1 is answered with option 2:**
  - a fresh install of the new artifact (after `snap remove`) → `snap get frigate rtsp.access` prints `auth`, and anonymous → `401`;
  - installed over the current `latest/edge` revision instead → the key is unset, anonymous → `200`, and the anonymous-LAN notice (D3) is logged;
  - `snap set frigate rtsp.access=auth` → anonymous → `401`.

  *Catches* an install hook that also runs on refresh, or an unset default that is not `open`.

  *(rev 3, SF1)* **The main V10 sequence assumes Q1 option 1.** Under the other options, the step "install the new artifact over it" expects:
  - option 3: no password file is created and no D3 line is logged. A TCP connect to the non-loopback address is refused. `snap set frigate rtsp.access=auth` then gives the option-1 results (password file, `401`).
  - option 4: no password file is created and no D3 line is logged. Anonymous → `200`. `snap set frigate rtsp.access=auth` then gives `401`.

  The restart, revert and refresh-forward steps run after that `snap set`, with the option-1 expectations.
- **V11. AppArmor.** Zero new `apparmor="DENIED"` lines for `snap.frigate.go2rtc` and `snap.frigate.rtsp-credentials` over the run (the existing journal sweep, scoped to these labels). *Catches* confinement surprises in `$SNAP_COMMON` access.
- **V12. nvr-safe (read-only, production).** *(rev 3, SF1)* V12 no longer applies only to `auth`. It reads the markers and branches, in this order:
  - **Any marker missing** (`rtsp-access.applied`, `rtsp-listen.scope` or `rtsp-credentials.source`): FAIL, labelled `pre-W-16`. This is the host after a `snap revert` to a pre-W-16 revision, or one whose go2rtc never started on this revision.
  - **The scope reads `loopback` or `off`** *(rev 2, F4)*: a TCP connect to the non-loopback address must be **refused**. That is a PASS, labelled `loopback`, in any mode. The hub's config binds RTSP to loopback, and a `401` cannot come from a port that is not listening.
  - **The scope reads `lan` and the source is `snap` or `operator`** (a login is in force, in any mode): an anonymous DESCRIBE on the host's non-loopback address for `test` → `401`.
  - **The scope reads `lan` and the source is `none`** (anonymous LAN RTSP): FAIL under Q1 options 1 and 3. Under options 2 and 4, the result is labelled `OPEN`: it is reported, it is not a pass, and it does not fail the gate. That anonymous state is the default the maintainer chose (§4a). The harness reads the shipped Q1 default from the same single constant the snap uses (the plan pins it).
  - Any other answer FAILs.

  Plus the existing loopback ffprobe and the nvr-safe checksum harmlessness proof, unchanged. *Catches* a production host that silently runs open, for example after a revert. It is read-only: one DESCRIBE, no credentials used, no state change.
- **V13. `frigate.rtsp-credentials`.** As non-root → exit 1 and the stdout byte count is 0. As root, with the snap credential → exactly 3 lines with the prefixes `username: `, `password: ` and `ha-template: rtsp://frigate:`, checked by pattern without printing the values. With operator credentials in config.yml → the one "operator credentials" line. *(rev 2, F4)* In `loopback` mode → the one line `RTSP is bound to loopback; no LAN credential needed`, because the scope check comes first (D10). The same line is expected in `auth` mode with an operator `rtsp.listen: "127.0.0.1:8554"`.
- **V14. go2rtc output is not mangled** *(rev 2, F1)*. In `auth` mode, after go2rtc starts and one loopback DESCRIBE of `test` starts its exec producer:
  - `curl -s 127.0.0.1:1984/api/streams` contains the substring `/snap/frigate/` (count ≥ 1). The baseline's exec paths carry it, because `__SNAP__` becomes `/snap/frigate/<rev>`.
  - Neither that body, nor `journalctl -u snap.frigate.go2rtc` since the start, nor `$SNAP_DATA/go2rtc-logs/current` contains `/snap/***/` (count 0).

  *Catches* a username routed through `${…}`, which turns every `frigate` substring into `***` (E2). *How a wrong implementation could still pass:* the log counts can pass vacuously if no line carries the path. The `/api/streams` positive count is the real assertion. **[UNVERIFIED: which `/api/streams` field carries the exec source; the plan checks it against a known-good build, and a mutation with the username through `${…}` must turn V14 red]**

## 8. Out of scope

- Encrypting the restream (RTSPS) or the LAN path.
- Two-way audio from Home Assistant through Frigate's go2rtc. The maintainer's question; it needs its own item. D1 notes that the backchannel is anonymous today.
- Whether both cameras need to be added in HA as well as in Frigate. The maintainer's other question; the answer belongs on the card, not in this spec.
- go2rtc version bump (D12, W-11 D8).
- Patching Frigate's `/api/config` redaction (E4; upstream `dev` has it; W-14 should re-check at its target version).
- The existing local exposure of go2rtc's unauthenticated loopback `/api/config` and the camera passwords in `go2rtc.yaml` (E2). Recorded as a follow-up note.
- `:8555` WebRTC listener changes.
- Rate limiting or lockout for RTSP auth failures.

## 9. Open questions for the maintainer (asked on the W-16 card, in corrected form as Q3 and Q4)

- **Q1.** The default policy for `:8554`, and whether existing installs get it at refresh (D2/D3). Recommended: login required everywhere, including existing installs at their next refresh.
- **Q2.** The production host now (D13). Recommended: apply Appendix A's login today, accepting that the one viewer account could read that password through Frigate's API until the snap change ships.

Calls I made that the maintainer may want to check:
- D4: credentials directory over generator substitution;
- D5: fixed username `frigate`, written literally (rev 2, F1);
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

*(rev 2, F2)* CI already runs the generator's unit tests (C5).

Proposed follow-up notes:
1. go2rtc's loopback `/api/config` exposes camera passwords to local processes. *(rev 2, N2)* It also accepts `POST` and `PATCH` (`internal/api/config.go:28-55`), which rewrite `go2rtc.yaml`. `POST /api/restart` then re-executes go2rtc on the rewritten file without going through `go2rtc-run` (`internal/api/api.go:264-279` at v1.9.14). So a local process could strip `rtsp.username`, and with it the LAN login, until the service's next real start regenerates the file. This is the same local-trust class as the read exposure, and it stays out of scope here.
2. *(rev 2, F2)* Frigate's `_redact_go2rtc_credentials` is absent at v0.18.2 too. That is now tracked as W-17 (`docs/m9-findings.md`, follow-up 4, at `9000f91`), not by W-14.

---

## Appendix A. Production host runbook: operator-only fix (no snap change)

For the host as it is today (snap revision on `latest/edge`). *(rev 2, F2)* That is go2rtc v1.9.13 or v1.9.14 with Frigate v0.17.2 or v0.18.2: the exposure and these steps are the same on both. **The maintainer runs every step.** The password is typed only into Frigate's config editor and into Home Assistant, never into a file in this repo, a chat or a ticket. `<PASSWORD>` and `<STREAM>` below are placeholders.

**0. Before you start: baseline and backup** (terminal on the host). *(rev 2, N5)* The commands assume `jq` is installed on the host; check with `command -v jq`.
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
case "$LAN" in ''|127.*) echo "no non-loopback address: do NOT continue with the steps below" ;; esac   # (rev 2, N5) the same guard as §7; (rev 3, nit 8) wording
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
*(rev 2, N5)* Recordings get a gap of a few seconds while go2rtc restarts, because every Frigate input reads through it.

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
Then `rtsp_describe "$LAN" <STREAM>` → `200` (back to before). When the W-16 snap revision is installed, removing the block switches the host to the snap-managed credential (`sudo frigate.rtsp-credentials`). Update HA's template with that password. *(rev 3, SF1)* That last sentence holds as written only if Q1 is answered with option 1. Under every other option, run `sudo snap set frigate rtsp.access=auth` **before** removing the block. Under options 2 and 4, removing it first silently re-opens anonymous LAN RTSP. Under option 3, `rtsp.access=auth` is what brings HA back at all. The §4a table gives the step for each pair of answers. *(rev 2, F4)* If you used the step-7 loopback variant, remove its `rtsp: listen:` block as well. While it stays, RTSP remains on loopback in every mode, HA stays dark, and `frigate.rtsp-credentials` reports `RTSP is bound to loopback`.
