# W-15 Home Assistant hookup — Implementation Plan (Frigate on the hub)

**Revision 2 (2026-12-07):** fix wave for the plan review at `2be7a36` (W-15 attachment A1, approve with changes): all six should-fixes SF1–SF6 and the five nits N1–N5 folded in, each marked *(plan rev 2, SFn/Nn)*. The spec (`87f418c`) is unchanged; no fix needed a spec change.

**Revision 3 (2026-12-07):** build-time fix for the re-check at `d277fa5` (W-15 attachment A2): R1, OQ1(a)'s fallback restore named `config.yml.pre-h4` (make-config's H4 template, no real cameras); it now restores a pre-F1 copy kept by the new step F0. HUB-1's row also names the helper check. The build took A2's R2 and R3 in Task 1's suite (a `g_swap` case and mutant M27, so 27 mutants; the real go2rtc `source` form in `GS_OK`). Each change is marked *(plan rev 3, R1)* or *(plan rev 3, R2)*. The spec is unchanged. The final branch review added the F0 `kept-same`/`kept-DIFFERS` rule, the removal command and the restore check, and three suite checks with mutants M28–M30 (30 in all).

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to carry out the LAPTOP tasks task by task. Steps use checkbox (`- [ ]`) syntax for tracking. **HUB steps are not for subagents:** each one needs the maintainer's direct go at that moment (§4).

**Goal:** Home Assistant (HA) on the hub shows both Frigate cameras and Frigate's detections through the Frigate integration only: live video, occupancy, counts, the latest snapshot and the on/off switches. No camera is added twice. MQTT runs on loopback with Frigate's own broker login.

**Architecture:** the approved spec's runbook (gates G0–G5, Frigate side F, HA side H, rollback RB), brought up to date with what changed since 13 Nov (§1). Two small LAPTOP tasks make the hub checks machine-readable and pin one generator behaviour the runbook relies on. Everything else is HUB runbook, run on his go.

**Tech stack:** bash (the `tests/hub/*.sh` conventions: `ssh-exec.sh` over an existing SSH master, a stub `ssh` plus a responder in tests, a `*.mutate.sh` beside the suite), the snap's own python 3.11 on the hub for HTTP reads, python `unittest` for the go2rtc config generator.

**Spec:** `docs/superpowers/specs/2026-11-12-home-assistant-hookup-design.md` at `87f418caeecb` (branch `spec/home-assistant-hookup`), approved by the maintainer on 2026-12-06. Card decisions 1–5; decision 5 (his answer to Q7): write the plan now, for Frigate on the hub as the approved spec says.

**Class:** spike. **Placeholders** as in the spec: `<HUB_HOST>`, `<HUB_SSH>`, `<MQTT_USER_FRIGATE>`, `<MQTT_PASSWORD_FRIGATE>`, `<MQTT_USER_HA>`, `<cam>`, `<obj>`. Loopback addresses appear literally. No address, hostname, login, camera detail or personal name appears in this file.

---

## 1. What changed since the spec (13 Nov), and how this plan handles each

Evidence tags as in the spec. Upstream sources were re-read for this plan at pinned refs in a scratch directory (not in the repo): HA Frigate integration **v5.16.0** (tag commit `b62b56aba237820fbfe4a7a0d8cdc9964872dd8c`, 2026-11-30, now the latest release; the spec read v5.15.6), Frigate **v0.18.2** (tag commit `cfa08c56b23d23280c3d0a218e5a43182c97445b`; the snap's `version: '0.18.2'`, `snap/snapcraft.yaml:3` on `origin/main`), go2rtc **v1.9.14** (`b5948cfb25404cc5cb37b166ecaa2dca20b11d4b`; the snap pins it, `snap/snapcraft.yaml:437,442`). The hub was not contacted.

| # | Change | Effect on the spec | Handled by |
|---|---|---|---|
| C1 | Frigate runs on the hub as the arm64 snap from W-23 (revision `x2`, a CI build of main). It is held and **stopped**. Its start waits on the hub orchestrator's (go-core) decision on its W-17 and on W-27 (helper stall fix, in build). | Spec G1 ("W-7 done") is replaced: the gate is now "the hub's Frigate is running both cameras under W-23's start rule". Nothing in this plan starts or stops Frigate. | G1′ (§4.1); S3 |
| C2 | The cameras come in through the `ezviz-source` helper (W-23 D2, D8), not RTSP from the camera. The go2rtc generator adds one stream per camera, **named after the camera** (`cam1`, `cam2`), from the snap-owned camera files, **not from `config.yml`**; `config.yml` has no `go2rtc.streams` for them (W-23 §6.3; `tests/hub/make-config.sh` header, ezviz mode). | **HA would get no live video.** Frigate's `/api/config` only knows the streams in `config.yml`. Frigate 0.18.2 sets each camera's `live.streams` to `{<cam>: <cam>}` when none is set (`frigate/config/config.py:992-994`) and does not stop on a live stream name it cannot find (`verify_valid_live_stream_names` *returns* the error and the caller ignores it, `:264-276`, `:1001`). The integration's `_get_stream_name` then finds `<cam>` neither in Frigate's `go2rtc.streams` nor as a fallback, returns `None`, and the camera entity gets `is_streaming = False` and no `STREAM` feature (v5.16.0 `camera.py:237-238, 271-301, 382-386`): stills only. **The spec's G0 fallback (set the RTSP URL template) does not work:** the template is only read when `is_streaming` is already true (`camera.py:253-264`). The spec's other G0 remedy, "fix the config", does work: a placeholder entry per camera in `config.yml`'s `go2rtc.streams` (decision PD1). | PD1, PD3; Task 1 checks it, Task 2 pins the generator side; F1 adds it |
| C3 | W-23's helper passes **no audio** (`-an`, W-23 D10). | Spec H5 note: "no live audio" is now certain, not likely. H265 video playback in HA's player is still the open point (exit 3 rule unchanged). | §4.3 H5 |
| C4 | Camera logins live in snap-owned camera files, not in `config.yml` (W-23 §6.1, §6.3). Frigate 0.18.2 also masks credentials in `go2rtc.streams` in `/api/config` (`frigate/api/app.py:362-377`) and replaces a saved MQTT password with a sentinel (`:305-306`; `frigate/util/config.py:47-57`). | Spec R4 (diagnostics leak camera passwords) no longer applies to these cameras on the hub. The rule "do not share HA diagnostics unredacted" stays: the file still names hosts and paths. | §4.4 |
| C5 | HA viewing is one more consumer of go2rtc's existing producer. | It costs **no camera login** and nothing from W-23's login budget (W-23 D2: one login per stream start, shared by all consumers; the stream is preloaded). Frigate's "Save & Restart" restarts Frigate only; go2rtc and the helpers keep running. | F1 note |
| C6 | `tests/hub/make-config.sh` (W-23's reviewed writer of the hub's `config.yml`) rebuilds the file from `config.yml.pre-h4` on every run with `mqtt:` / `  enabled: false` *(plan rev 2, SF1)* and no `go2rtc.streams` for the cameras. | **Any later make-config run silently undoes F1** (MQTT off, password and placeholders gone). A clean Frigate stop sends no last will, so HA would keep a stale retained `online`. | PD5: F1 after W-23's last planned make-config run; Task 1's `--stage after` detects the drift; open question OQ2 |
| C7 | The hub has the Canonical `ufw` snap, with two allows for 8971 from the two home networks (W-23 F4, his instruction 2026-11-22). | Spec D12 ("once W-18 opens 8971") already holds: the Frigate-side steps can use `https://<HUB_HOST>:8971`; the SSH tunnel stays the fallback. Spec D1's remark that Ubuntu Core has no ufw is out of date, but D1 does not depend on it: :5000 is bound to `127.0.0.1` by the snap (`spike/config/nginx/listen.conf.in:9` on `origin/main`) and refused as `ports.https` by the configure hook. | §4.2 F1; OQ3 |
| C8 | W-18 (hub lockdown: ufw firewall plus NanoMQ logins) is being built (`feat/w18-hub-lockdown`). | G2 is unchanged: W-18's broker part applied and verified (anonymous refused, V7) before F1. W-18's ACL rows (W-18 spec §7.4) were written against v5.15.6; this plan re-grepped every `async_publish` in v5.16.0: `frigate/<cam>/<switch>/set`, `…/motion_contour_area/set`, `…/motion_threshold/set`, `…/enabled/set`, `…/motion/set`, `…/ptz` and `frigate/profile/set` (`switch.py:139-141`, `number.py:84-86, 177-179`, `camera.py:243-251`, `select.py:63`). All are covered by W-18's rows. | G2 (§4.1); S12 |
| C9 | W-16 (go2rtc restream login default) is still open. go2rtc's RTSP listener is on loopback: make-config writes `rtsp.listen: 127.0.0.1:8554` and `webrtc.listen: 127.0.0.1:8555` by default (`make-config.sh`, `M7C_GO2RTC_RTSP_LISTEN`, `M7C_GO2RTC_WEBRTC_LISTEN`). | G5 passes on the bind alone; W-16 is not a prerequisite. Spec D7 (go2rtc asks loopback clients for no login) re-verified at v1.9.14: `internal/rtsp/rtsp.go:72-75`. | Task 1 checks the bind; S3 |
| C10 | WebRTC listens on `127.0.0.1:8555` only (C9), while the hub's go2rtc stream *is* named after the camera (C2). | Spec D6 ("Enable WebRTC" off) stands, for a new reason: the option would now find the stream by camera name, but its media would be offered on loopback, which a phone cannot reach. HA's own player streams through HA's built-in go2rtc instead (spec §2.8). | H3 |
| C11 | Integration v5.16.0 adds an `auth_mode` field (`login` default, `basic`, `bearer`, `config_flow.py:86-100`). | With the URL `http://127.0.0.1:5000`, leave `auth_mode` at its default and username and password empty: the client logs in only when both are set (`api.py:509`). Minimum HA version is unchanged (2026.3.0, `hacs.json`). | H2 |
| C12 | Frigate is 0.18.2, not 0.17.2. | MQTT behaviour as in spec §2.3, line numbers moved: auth errors `frigate/comms/mqtt.py:212-222`, "MQTT connected" at DEBUG `:228`, "MQTT disconnected" `:242`, last will `:252`. | F2; S12 |

## 2. Plan decisions

Binding for this plan; each gives its reason. They refine the spec; none overrides a spec decision.

- **PD1. F1 also adds one placeholder per camera to `config.yml`: `go2rtc: streams: {cam1: [], cam2: []}`.** *Reason:* C2. It makes each camera's name a key of Frigate's own `go2rtc.streams`, so the integration finds the stream and builds `rtsp://127.0.0.1:8554/<cam>` with the template empty (spec D7 holds). It changes nothing in what go2rtc serves: the generator replaces an operator stream that has a snap-owned camera's name with the helper's exec line and logs one redacted warning naming only the stream (`spike/bin/go2rtc-config-gen.py`, step 6, on `origin/main`; Task 2 pins it for the `[]` value). An empty list has no source, so Frigate's restricted-source check on config saves has nothing to reject (`frigate/util/services.py:1055-1085`), and Frigate's model accepts any `go2rtc` keys (`RestreamConfig`, `extra="allow"`, `config.py:243-244`). It is the spec's own G0 remedy ("fix the config"), so no spec change is needed. Its cost: one extra WARNING line in go2rtc's log at each go2rtc start.
- **PD2. A read-only checker, `tests/hub/ha-check.sh`, turns G0, the listener half of G2 and G5, and the Frigate-side result of F1 into agent checks with evidence.** *Reason:* the spec leaves these to the maintainer reading UI pages. The hub has no `curl`, `jq` or `python3` (`tests/hub/observe.sh` header), so the checker uses the snap's python exactly as `observe.sh` does, through `ssh-exec.sh` (no new connection), and prints only booleans, numbers and validated camera names. His phone is then needed only for what only HA shows.
- **PD3. The RTSP URL template stays empty; the spec's G0 template fallback is not used.** *Reason:* C2: v5.16.0 reads the template only when it already found a stream.
- **PD4. The integration version is whatever the Marketplace installs, v5.16.0 or newer.** *Reason:* v5.16.0 is the version re-read for this plan (§1). If H1 shows a newer major version, stop at H1 and report it: the entity and topic lists may have changed.
- **PD5. F1 runs after W-23's last planned make-config run.** After any later make-config run, `ha-check.sh --stage after` is run, and F1 is repeated when it fails. *Reason:* C6. A make-config change to carry these settings itself is outside this plan (OQ2).
- **PD6. Every HUB step needs the maintainer's direct go at that moment.** Read-only checks are run by the orchestrator through the hub orchestrator's (go-core) shared SSH master. Changes are made by the maintainer, from his phone or a card. Every password is typed by him only: never in the repo, this plan, a log or a chat.
- **PD7. The LAPTOP tasks are built on `feat/w15-ha-hookup` from `origin/main`, in `.worktrees/w15-build`.** *Reason:* `tests/hub/ssh-exec.sh`, the stub `ssh` and `go2rtc-config-gen.py`'s step 6 exist on `origin/main` only (the spec branch is older). The checker runs from that branch's reviewed head; it needs no merge or deploy to be used.

## 3. LAPTOP tasks

### File structure

| File | Task | Role |
|---|---|---|
| `tests/hub/ha-check.sh` | 1 | the read-only checker (create) |
| `tests/hub/ha-check.test.sh` | 1 | its suite against a fake hub (create; CI runs every `tests/*/*.test.sh`) |
| `tests/hub/ha-check.mutate.sh` | 1 | its mutation check (create; run by hand and by reviewers, like `lockdown-guard.mutate.sh`) |
| `tests/hub/fixtures/ha-check-responder.sh` | 1 | the fake hub's command runner (create) |
| `tests/hub/fixtures/ha-check-stub/ss`, `…/snap` | 1 | fake `ss` and `snap` (create) |
| `tests/test_go2rtc_config_gen.py` | 2 | two tests added to `TestEzvizEmission` (modify) |

**Dry run while planning (2026-12-07).** The code blocks of Tasks 1 and 2 were extracted from this file into a scratch copy of `origin/main` at `a7ba54b38801a2e8d9c10df87a8b609c9ec20d6f` (not a worktree, nothing committed) and run on the laptop: `ha-check.test.sh` red first without the script (`FAIL - gate: all good -> 0 [want 0 got 127]`), then 67 `ok` and `ha-check.test: all ok`; `ha-check.mutate.sh` 21 of 21 killed, exit 0; shellcheck **0.9.0** (the laptop's; CI has 0.11, not run) with the CI flags: no output; `test_go2rtc_config_gen.py` 25 tests OK; Task 2's mutant turned `test_operator_empty_placeholder_replaced` and `test_operator_cam1_dropped_redacted` red and was restored. The implementer still runs every step: the dry run shows the plan's code works, it is not the build's evidence.

**Dry run of revision 2 (2026-12-07)** *(plan rev 2)*. Same method, a fresh `mktemp -d` scratch copy of `origin/main` at `a7ba54b`, run under the suites lock: `ha-check.test.sh` 75 `ok`, `ha-check.test: all ok`; `ha-check.mutate.sh` 26 of 26 killed, exit 0 (a first run had M25 surviving; the `g_exec` case, another `exec:` source on cam2, was added for it); shellcheck 0.9.0 with the CI flags: no output; `test_go2rtc_config_gen.py` OK; Task 2's first mutant turned `test_operator_empty_placeholder_replaced` (and `test_operator_cam1_dropped_redacted`) red, the second turned `test_empty_placeholder_without_camera_file_stays_inert` red; both restored.

### Task 0: worktree

- [ ] **Step 1: create the build worktree** (from the main checkout; `.worktrees/` is already ignored)

```bash
cd <the main checkout>
git fetch origin
git worktree add -b feat/w15-ha-hookup .worktrees/w15-build origin/main
```

Expected: `Preparing worktree (new branch 'feat/w15-ha-hookup')`. All later commands run in `.worktrees/w15-build`.

- [ ] **Step 2: baseline.** `bash tests/hub/observe.test.sh | tail -3` and `python3 -m unittest discover -s tests -p 'test_go2rtc_config_gen.py' 2>&1 | tail -3`. Expected: no `FAIL -` line, and `OK`. If either is red on `origin/main`, stop and report: this plan does not fix other items' tests.

### Task 1: `tests/hub/ha-check.sh`, the read-only checker

**Files:** create the five Task 1 files above.

- [ ] **Step 1: write the fake hub.**

`tests/hub/fixtures/ha-check-responder.sh`:

```bash
#!/usr/bin/env bash
# Fake hub for tests/hub/ha-check.test.sh (the stub ssh's $STUB_RESPONDER). $1 = "sudo -n sh -c '<cmd>'". The command
# runs FOR REAL under /bin/sh with fixtures/ha-check-stub first on PATH (ss, snap), so ha-check.sh's own hub commands
# are what is tested. Every <cmd> is appended to $STUB_ST/cmds. stdin passes through (the python script).
set -u
st="${STUB_ST:?}"; fx=$(cd "$(dirname "$0")" && pwd)
eval "set -- $1"
[ "$1 $2 $3 $4" = "sudo -n sh -c" ] || { echo "responder: not a sudo -n sh -c call: $*" >&2; exit 99; }
cmd=$5; printf '%s\n' "$cmd" >> "$st/cmds"
PATH="$fx/ha-check-stub:$PATH" exec sh -c "$cmd"
```

`tests/hub/fixtures/ha-check-stub/ss`:

```sh
#!/bin/sh
# Fake ss for ha-check.test.sh: `ss -ltnH` prints the file $HC_SS; an empty or missing file models a failing ss.
[ "$*" = "-ltnH" ] || { echo "fake ss: unexpected: $*" >&2; exit 97; }
[ -s "${HC_SS:-}" ] || exit 1
cat "$HC_SS"
```

`tests/hub/fixtures/ha-check-stub/snap`:

```sh
#!/bin/sh
# Fake snap for ha-check.test.sh: `snap run --shell frigate.frigate -c '"$SNAP/usr/bin/python3.11" -I -'` runs the
# laptop's python3 on the script from stdin against the test's server ($HC_FURL for Frigate, $HC_GURL for go2rtc).
# $HC_EXTRA, if set, is one more line after the script's output (a hub answering something unexpected).
if [ "$1 $2 $3 $4" = "run --shell frigate.frigate -c" ]; then
  case "$5" in *'python3.11" -I -'*) python3 -I - "$HC_FURL" "$HC_GURL"; rc=$?
    [ -z "${HC_EXTRA:-}" ] || printf '%s\n' "$HC_EXTRA"; exit "$rc" ;; esac
fi
echo "fake snap: unexpected: $*" >&2; exit 97
```

Then `chmod +x tests/hub/fixtures/ha-check-responder.sh tests/hub/fixtures/ha-check-stub/ss tests/hub/fixtures/ha-check-stub/snap`.

- [ ] **Step 2: write the failing suite.** `tests/hub/ha-check.test.sh`:

```bash
#!/usr/bin/env bash
# tests/hub/ha-check.sh against a fake hub: ssh-exec.sh -> fixtures/stub/ssh -> fixtures/ha-check-responder.sh, which
# runs ha-check.sh's REAL hub commands under /bin/sh with fixtures/ha-check-stub first on PATH: a fake `ss` (prints
# $HC_SS) and a fake `snap` (runs the laptop's python3 on the REAL script from stdin against a loopback HTTP server).
# Canaries (a broker login, a camera login, a LAN address) must appear in no output and no evidence file.
# HC_SCRIPT overrides the script under test (ha-check.mutate.sh).
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; fail=0; T=$(mktemp -d); SRV=""
# shellcheck disable=SC2317  # runs from the EXIT trap
cleanup() { [ -n "$SRV" ] && kill "$SRV" 2>/dev/null; rm -rf "$T"; }
trap cleanup EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
has()   { grep -qF -- "$2" "$3"; check "$1" 0 $?; }
hasnt() { grep -qF -- "$2" "$3"; check "$1" 1 $?; }
HC="${HC_SCRIPT:-tests/hub/ha-check.sh}"; FX=$PWD/tests/hub/fixtures

# --- the HTTP server (loopback, random port; stopped by PID) ---
mkdir -p "$T/www"
PORT=$(python3 -I -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])')
python3 -I -m http.server "$PORT" --bind 127.0.0.1 --directory "$T/www" > "$T/srv.log" 2>&1 & SRV=$!
for _ in $(seq 1 50); do (exec 3<>"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null && break; sleep 0.1; done

MQ_OFF='{"enabled": false, "host": "", "port": 1883, "topic_prefix": "frigate", "client_id": "frigate"}'
MQ_ON='{"enabled": true, "host": "127.0.0.1", "port": 1883, "topic_prefix": "frigate", "client_id": "frigate", "user": "QZHAUSERCANARY", "password": "**saved**"}'
mq() { python3 -I -c 'import json, sys; d = json.loads(sys.argv[1]); exec(sys.argv[2]); print(json.dumps(d))' "$MQ_ON" "$1"; }
PLACE='{"cam1": [], "cam2": []}'
LEAK='{"cam9": "rtsp://admin:QZCAMCANARY@192.0.2.9/x"}'
GS_OK='{"cam1": {"producers": [{"url": "exec:/snap/frigate/x2/bin/ezviz-source cam1 {output}#killsignal=15#killtimeout=5"}]}, "cam2": {"producers": [{"format_name": "rtsp", "source": "exec:/snap/frigate/x2/bin/ezviz-source cam2 {output}#killsignal=15#killtimeout=5", "bytes_recv": 123}]}}'

# mk CASE MQTT GO2RTC-STREAMS CAM2-LIVE-STREAM CAM2-FPS GO2RTC-API-STREAMS: Frigate's /config and /stats, go2rtc's
# /api/streams for one case, under $T/www/CASE/{f,g}.
mk() {
  local d="$T/www/$1"; mkdir -p "$d/f" "$d/g/api"
  cat > "$d/f/config" <<EOF
{"mqtt": $2,
 "go2rtc": {"streams": $3},
 "cameras": {"cam1": {"live": {"streams": {"cam1": "cam1"}}},
             "cam2": {"live": {"streams": {"main": "$4"}}},
             "bad;name": {"live": {"streams": {}}}}}
EOF
  printf '{"cameras": {"cam1": {"camera_fps": 5.1}, "cam2": {"camera_fps": %s}}}\n' "$5" > "$d/f/stats"
  printf '%s\n' "$6" > "$d/g/api/streams"
}
printf '%s\n' 'LISTEN 0 511 127.0.0.1:5000 0.0.0.0:*' 'LISTEN 0 128 127.0.0.1:5001 0.0.0.0:*' \
  'LISTEN 0 4096 127.0.0.1:1984 0.0.0.0:*' 'LISTEN 0 4096 127.0.0.1:8554 0.0.0.0:*' \
  'LISTEN 0 4096 127.0.0.1:8555 0.0.0.0:*' 'LISTEN 0 511 0.0.0.0:8971 0.0.0.0:*' 'LISTEN 0 511 [::]:8971 [::]:*' \
  'LISTEN 0 128 127.0.0.1:1883 0.0.0.0:*' 'LISTEN 0 128 192.0.2.77:8123 0.0.0.0:*' 'LISTEN 0 128 [::1]:5001 [::]:*' > "$T/ss.ok"
sed 's/127\.0\.0\.1:8554/0.0.0.0:8554/' "$T/ss.ok" > "$T/ss.8554any"
sed 's/127\.0\.0\.1:5000/[::]:5000/' "$T/ss.ok" > "$T/ss.5000any"
sed 's/127\.0\.0\.1:1883/192.0.2.77:1883/' "$T/ss.ok" > "$T/ss.1883lan"
{ cat "$T/ss.ok"; echo 'LISTEN 0 128 0.0.0.0:5001 0.0.0.0:*'; } > "$T/ss.5001both"
grep -v ':1984 ' "$T/ss.ok" > "$T/ss.no1984"
: > "$T/ss.empty"

# run CASE STAGE SS-FILE [ARGS...]: rc in $rc; stdout+stderr in $T/out.CASE; evidence in $T/ev.CASE
run() {
  local c=$1 s=$2 ssf=$3; shift 3; mkdir -p "$T/st.$c"
  env HC_SS="$ssf" HC_FURL="http://127.0.0.1:$PORT/$c/f" HC_GURL="http://127.0.0.1:$PORT/$c/g" \
    STUB_ST="$T/st.$c" STUB_RESPONDER="$FX/ha-check-responder.sh" M7C_SSH="$FX/stub/ssh" \
    M7C_HUB_SOCK=/run/test/m7c.sock M7C_HUB_TARGET=hub-test M7C_HUB_TIMEOUT=60 \
    bash "$HC" --stage "$s" --out "$T/ev.$c" "$@" > "$T/out.$c" 2>&1; rc=$?
}
R() { echo "$T/ev.$1/results.txt"; }

# --- gate stage ---
mk g_ok "$MQ_OFF" "$LEAK" cam2 5.0 "$GS_OK"
run g_ok gate "$T/ss.ok"; check "gate: all good -> 0" 0 "$rc"
has "gate: 5000 loopback PASS" "PASS listen 5000 loopback only" "$(R g_ok)"
has "gate: 8554 loopback PASS" "PASS listen 8554 loopback only" "$(R g_ok)"
has "gate: 1883 loopback PASS" "PASS listen 1883 loopback only" "$(R g_ok)"
has "gate: 8971 is INFO with both families" "INFO listen 8971 any" "$(R g_ok)"
has "gate: mqtt off PASS" "PASS mqtt off" "$(R g_ok)"
has "gate: cam2 go2rtc stream PASS" "PASS camera cam2: go2rtc serves a stream named cam2" "$(R g_ok)"
has "gate: placeholder state is INFO" "INFO camera cam1: in Frigate's go2rtc.streams=0" "$(R g_ok)"
has "gate: odd camera name counted, not shown" "INFO 1 camera(s) with a name outside" "$(R g_ok)"
hasnt "gate: odd camera name never printed" "bad;name" "$T/out.g_ok"
has "gate: facts file holds the accepted lines" "mqtt.enabled=0" "$T/ev.g_ok/facts.txt"
has "gate: two hub commands were run" "snap run --shell frigate.frigate" "$T/st.g_ok/cmds"

run g_8554 gate "$T/ss.8554any"; check "gate: 8554 on any address -> 1" 1 "$rc"
has "gate: 8554 FAIL names G5" "FAIL listen 8554 is 'any', want loopback only: G5" "$(R g_8554)"
run g_5000 gate "$T/ss.5000any"; check "gate: 5000 on [::] -> 1" 1 "$rc"
has "gate: 5000 FAIL" "FAIL listen 5000 is 'any'" "$(R g_5000)"
run g_1883 gate "$T/ss.1883lan"; check "gate: 1883 on a LAN address -> 1" 1 "$rc"
has "gate: 1883 FAIL names the class only" "FAIL listen 1883 is 'other'" "$(R g_1883)"
run g_5001 gate "$T/ss.5001both"; check "gate: 5001 on loopback AND any -> 1" 1 "$rc"
has "gate: 5001 FAIL lists both classes" "FAIL listen 5001 is 'loopback any'" "$(R g_5001)"
run g_1984 gate "$T/ss.no1984"; check "gate: no 1984 listener -> 1" 1 "$rc"
has "gate: 1984 FAIL none" "FAIL listen 1984 is 'none'" "$(R g_1984)"
run g_ss gate "$T/ss.empty"; check "gate: ss gives nothing -> 1" 1 "$rc"
has "gate: ss failure is a FAIL" "FAIL listeners: ss -ltnH gave nothing" "$(R g_ss)"

mk g_mq "$MQ_ON" '{}' cam2 5.0 "$GS_OK"
run g_mq gate "$T/ss.ok"; check "gate: mqtt already on -> 1" 1 "$rc"
has "gate: mqtt-on FAIL" "FAIL mqtt is already on before F1" "$(R g_mq)"
mk g_fps "$MQ_OFF" '{}' cam2 0 "$GS_OK"
run g_fps gate "$T/ss.ok"; check "gate: cam2 camera_fps 0 -> 1" 1 "$rc"
has "gate: fps FAIL" "FAIL camera cam2: camera_fps 0.00, want > 0" "$(R g_fps)"
mk g_g2 "$MQ_OFF" '{}' cam2 5.0 '{"cam1": {}}'
run g_g2 gate "$T/ss.ok"; check "gate: go2rtc lacks cam2 -> 1" 1 "$rc"
has "gate: go2rtc FAIL" "FAIL camera cam2: go2rtc serves no stream named cam2" "$(R g_g2)"
mk g_help "$MQ_OFF" '{}' cam2 5.0 '{"cam1": {"producers": [{"url": "exec:/snap/frigate/x2/bin/ezviz-source cam1 {output}"}]}, "cam2": {"producers": [{"url": "rtsp://u:QZCAMCANARY@192.0.2.9/x"}]}}'
run g_help gate "$T/ss.ok"; check "gate: cam2's go2rtc stream is not the helper -> 1" 1 "$rc"
has "gate: helper FAIL (plan rev 2, SF3)" "FAIL camera cam2: go2rtc's stream cam2 is not the ezviz-source helper" "$(R g_help)"
has "gate: helper PASS for cam1 (url form)" "PASS camera cam1: go2rtc's stream cam1 is the ezviz-source helper" "$(R g_help)"
has "gate: helper PASS for cam2 (source form)" "PASS camera cam2: go2rtc's stream cam2 is the ezviz-source helper" "$(R g_ok)"
mk g_exec "$MQ_OFF" '{}' cam2 5.0 '{"cam1": {"producers": [{"url": "exec:/snap/frigate/x2/bin/ezviz-source cam1 {output}"}]}, "cam2": {"producers": [{"url": "exec:/snap/frigate/x2/usr/lib/ffmpeg/8.0/bin/ffmpeg -re -i /x.mp4 -c copy -f rtsp {output}"}]}}'
run g_exec gate "$T/ss.ok"; check "gate: cam2's stream is another exec source -> 1" 1 "$rc"
has "gate: other exec is not the helper (plan rev 2, SF3)" "FAIL camera cam2: go2rtc's stream cam2 is not the ezviz-source helper" "$(R g_exec)"
mk g_live "$MQ_OFF" '{}' cam2_main 5.0 "$GS_OK"
run g_live gate "$T/ss.ok"; check "gate: cam2's first live stream is not cam2 -> 1" 1 "$rc"
has "gate: live FAIL" "FAIL camera cam2: first live stream is not 'cam2'" "$(R g_live)"
cp -r "$T/www/g_ok" "$T/www/g_cam3"
run g_cam3 gate "$T/ss.ok" --cams cam1,cam2,cam3; check "gate: expected cam3 missing -> 1" 1 "$rc"
has "gate: missing camera FAIL" "FAIL camera cam3: not in Frigate's config" "$(R g_cam3)"
run g_none gate "$T/ss.ok"; check "gate: Frigate and go2rtc unreachable -> 1" 1 "$rc"
has "gate: config unreadable FAIL" "FAIL frigate /config not readable" "$(R g_none)"
has "gate: go2rtc unreadable FAIL" "FAIL go2rtc /api/streams not readable" "$(R g_none)"
has "gate: stats unreadable FAIL (plan rev 2, N1)" "FAIL frigate /stats not readable" "$(R g_none)"
has "gate: [::1] counts as loopback (plan rev 2, N1)" "PASS listen 5001 loopback only" "$(R g_ok)"
cp -r "$T/www/g_ok" "$T/www/g_extra"
HC_EXTRA='leak=rtsp://u:QZEXTRACANARY@192.0.2.5/x' run g_extra gate "$T/ss.ok"; check "gate: unexpected hub line -> 1" 1 "$rc"
has "gate: unexpected line is a FAIL" "FAIL hub output: 1 line(s) of an unexpected shape dropped unread" "$(R g_extra)"

# --- after stage ---
mk a_ok "$MQ_ON" "$PLACE" cam2 5.0 "$GS_OK"
run a_ok after "$T/ss.ok"; check "after: all good -> 0" 0 "$rc"
has "after: placeholder PASS" "PASS camera cam2: a key of Frigate's go2rtc.streams" "$(R a_ok)"
has "after: mqtt host PASS" "PASS mqtt host 127.0.0.1" "$(R a_ok)"
mk a_place "$MQ_ON" '{"cam1": []}' cam2 5.0 "$GS_OK"
run a_place after "$T/ss.ok"; check "after: cam2 placeholder missing -> 1" 1 "$rc"
has "after: placeholder FAIL" "FAIL camera cam2: not a key of Frigate's go2rtc.streams" "$(R a_place)"
for t in "host:d['host'] = 'localhost':FAIL mqtt host is not 127.0.0.1" \
         "pw:del d['password']:FAIL mqtt password not set" \
         "user:del d['user']:FAIL mqtt user not set" \
         "port:d['port'] = 1884:FAIL mqtt port is not 1883" \
         "prefix:d['topic_prefix'] = 'frig':FAIL mqtt topic_prefix is not frigate" \
         "cid:d['client_id'] = 'frigate2':FAIL mqtt client_id is not frigate" \
         "off:d['enabled'] = False:FAIL mqtt is not on"; do
  n=${t%%:*}; rest=${t#*:}; code=${rest%%:*}; want=${rest#*:}
  mk "a_$n" "$(mq "$code")" "$PLACE" cam2 5.0 "$GS_OK"
  run "a_$n" after "$T/ss.ok"; check "after: $n wrong -> 1" 1 "$rc"
  has "after: $n FAIL" "$want" "$(R "a_$n")"
done

# --- usage, master gone ---
bash "$HC" > /dev/null 2>&1; check "no --stage -> 2" 2 $?
bash "$HC" --stage later > /dev/null 2>&1; check "unknown stage -> 2" 2 $?
bash "$HC" --stage gate --cams cam-1 > /dev/null 2>&1; check "bad --cams -> 2" 2 $?
mkdir -p "$T/st.gone"; : > "$T/st.gone/gone"
run gone gate "$T/ss.ok"; check "master gone -> 3" 3 "$rc"
has "master gone is loud" "the ssh master is gone" "$T/out.gone"

# --- no canary anywhere it could leak ---
for c in QZHAUSERCANARY QZCAMCANARY QZEXTRACANARY 192.0.2.; do
  grep -rqF -- "$c" "$T"/ev.* "$T"/out.*; check "canary $c in no output or evidence" 1 $?
done

[ "$fail" = 0 ] && echo "ha-check.test: all ok"
exit "$fail"
```

- [ ] **Step 3: run it and watch it fail.**

Run: `bash tests/hub/ha-check.test.sh 2>&1 | tail -5`
Expected: red, with `FAIL - gate: all good -> 0 [want 0 got 127]` (the script does not exist yet) and a non-zero exit.

- [ ] **Step 4: write the checker.** `tests/hub/ha-check.sh`:

```bash
#!/usr/bin/env bash
# W-15 (Home Assistant hookup): a READ-ONLY, one-shot check of the hub before and after the Frigate-side step F1.
# Plan: docs/superpowers/plans/2026-12-07-home-assistant-hookup.md (PD2); spec §5: G0, the listener half of G2, G5.
# It changes nothing on the hub. Two hub commands, both reads, through tests/hub/ssh-exec.sh (the operator's existing
# ssh master only; it never opens a connection):
#   1. `ss -ltnH`: the TCP listeners. Parsed here, in memory: per port only a class is kept (loopback, any, other or
#      none), never an address. The raw text is never written anywhere.
#   2. one python script on stdin through the snap's own python (`snap run --shell frigate.frigate`; the hub has no
#      curl, jq or python3): Frigate's /config and /stats on 127.0.0.1:5001 (Remote-User/Remote-Role admin headers)
#      and go2rtc's /api/streams on 127.0.0.1:1984. It prints fixed keys with booleans or numbers only, and camera
#      names only when they match ^[a-z0-9_]{1,32}$. A line of any other shape is dropped unread, counted, and FAILs.
# --stage gate (before F1; spec G0, G5, decision 4's "MQTT off until G2"): listeners 5000, 5001, 1984, 8554 and 1883
#   are loopback only; per expected camera (--cams, default cam1,cam2): Frigate has it, its first live stream is its
#   own name, go2rtc serves a stream of that name whose source is the ezviz-source helper, camera_fps > 0;
#   Frigate's mqtt.enabled is false.
# --stage after (after F1): the same, but MQTT on with host 127.0.0.1, port 1883, user and password set, topic_prefix
#   and client_id at their defaults, and each camera's name is a key of Frigate's own go2rtc.streams (plan PD1).
# Not checked here: that the broker refuses anonymous clients (W-18 V7) and that HA sees frigate/available = online
# (his phone, plan S7).
# Evidence: <out>/results.txt (PASS, FAIL and INFO lines) and <out>/facts.txt (the accepted key=value lines).
# Usage: M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> tests/hub/ha-check.sh --stage gate|after [--cams a,b] [--out DIR]
# Exit: 0 all PASS; 1 any FAIL; 2 usage; 3 the ssh master is gone (LOUD).
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); EXEC="$HERE/ssh-exec.sh"
usage() { echo "usage: ha-check.sh --stage gate|after [--cams cam1,cam2] [--out DIR]" >&2; exit 2; }
STAGE=""; CAMS="cam1,cam2"; OUT=""
while [ $# -gt 0 ]; do
  case "$1" in
    --stage) [ $# -ge 2 ] || usage; STAGE=$2; shift 2 ;;
    --cams) [ $# -ge 2 ] || usage; CAMS=$2; shift 2 ;;
    --out) [ $# -ge 2 ] || usage; OUT=$2; shift 2 ;;
    *) usage ;;
  esac
done
case "$STAGE" in gate|after) ;; *) usage ;; esac
[[ "$CAMS" =~ ^[a-z0-9_]{1,32}(,[a-z0-9_]{1,32})*$ ]] || usage
OUT="${OUT:-$HOME/.cache/frigate-w15-evidence/ha-check-$STAGE-$(date +%Y%m%dT%H%M%S)}"
mkdir -p "$OUT" || exit 2; RESULTS="$OUT/results.txt"; : > "$RESULTS"; : > "$OUT/facts.txt"
FAILS=0
pass() { echo "PASS $*" | tee -a "$RESULTS"; }
fail() { echo "FAIL $*" | tee -a "$RESULTS"; FAILS=$((FAILS + 1)); }
info() { echo "INFO $*" | tee -a "$RESULTS"; }
gone() { echo "ha-check: the ssh master is gone; nothing more checked (exit 3)" >&2; exit 3; }

# --- 1. listeners -----------------------------------------------------------------------------------------------
SS=$("$EXEC" exec 'ss -ltnH' < /dev/null); rc=$?
[ "$rc" = 3 ] && gone
# class PORT: the classes of every listener on PORT, space-separated in first-seen order, or "none".
class() {
  local p=$1 c="" a k
  while read -r _ _ _ a _; do
    [ -n "${a:-}" ] && [ "${a##*:}" = "$p" ] || continue
    case "${a%:*}" in
      127.*|'[::1]') k=loopback ;;
      0.0.0.0|'*'|'[::]') k=any ;;
      *) k=other ;;
    esac
    case " $c " in *" $k "*) ;; *) c="${c:+$c }$k" ;; esac
  done <<< "$SS"
  echo "${c:-none}"
}
why() {
  case "$1" in
    5000) echo "D3: anonymous admin, never on the LAN" ;;
    5001|1984) echo "internal API, loopback by design" ;;
    8554) echo "G5: the restream has no login (W-16), so it must not reach the LAN" ;;
    1883) echo "G2: W-18 binds the broker to 127.0.0.1:1883" ;;
  esac
}
if [ "$rc" != 0 ] || [ -z "$SS" ]; then
  fail "listeners: ss -ltnH gave nothing (rc $rc); no listener verdict"
else
  for p in 5000 5001 1984 8554 1883; do
    c=$(class "$p")
    if [ "$c" = loopback ]; then pass "listen $p loopback only"
    else fail "listen $p is '$c', want loopback only: $(why "$p")"; fi
  done
  for p in 8555 8971; do info "listen $p $(class "$p")"; done
fi

# --- 2. Frigate and go2rtc through the snap's python -----------------------------------------------------------
PY=$(mktemp); trap 'rm -f "$PY"' EXIT
cat > "$PY" <<'EOF'
import json, re, sys, urllib.request
fb = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5001"
gb = sys.argv[2] if len(sys.argv) > 2 else "http://127.0.0.1:1984"
H = {"Remote-User": "admin", "Remote-Role": "admin"}
NAME = re.compile(r"^[a-z0-9_]{1,32}$")
def get(base, paths, headers):
    for p in paths:
        try:
            with urllib.request.urlopen(urllib.request.Request(base + p, headers=headers), timeout=20) as f:
                d = json.load(f)
        except Exception:
            continue
        if isinstance(d, dict):
            return d
    return None
def b(x):
    return "1" if x else "0"
def sub(d, k):
    v = d.get(k) if isinstance(d, dict) else None
    return v if isinstance(v, dict) else {}
def helper(stream, c):
    # go2rtc lists a producer as {"url": <source>} before it runs and as its connection (with "source") after.
    prods = stream.get("producers") if isinstance(stream, dict) else None
    for pr in prods if isinstance(prods, list) else []:
        for k in ("url", "source"):
            v = pr.get(k) if isinstance(pr, dict) else None
            if isinstance(v, str) and v.startswith("exec:") and ("/bin/ezviz-source %s " % c) in v:
                return True
    return False
cfg = get(fb, ("/config", "/api/config"), H)
print("cfg_ok=" + b(cfg is not None))
cams = []
if cfg is not None:
    m = sub(cfg, "mqtt")
    print("mqtt.enabled=" + b(m.get("enabled") is True))
    print("mqtt.host_loopback=" + b(m.get("host") == "127.0.0.1"))
    p = m.get("port")
    print("mqtt.port=" + (str(p) if isinstance(p, int) and not isinstance(p, bool) and 0 < p < 65536 else "bad"))
    print("mqtt.user_set=" + b(bool(m.get("user"))))
    print("mqtt.password_set=" + b(bool(m.get("password"))))
    print("mqtt.prefix_default=" + b(m.get("topic_prefix") == "frigate"))
    print("mqtt.client_id_default=" + b(m.get("client_id") == "frigate"))
    g2 = sub(sub(cfg, "go2rtc"), "streams")
    skipped = 0
    for c, d in sorted(sub(cfg, "cameras").items()):
        if not isinstance(c, str) or not NAME.match(c) or not isinstance(d, dict):
            skipped += 1
            continue
        cams.append(c)
        first = next(iter(sub(sub(d, "live"), "streams").values()), None)
        print("cam.%s.present=1" % c)
        print("cam.%s.live_first_is_name=%s" % (c, b(first == c)))
        print("cam.%s.in_frigate_go2rtc=%s" % (c, b(c in g2)))
    print("cams_skipped=%d" % skipped)
st = get(fb, ("/stats", "/api/stats"), H)
print("stats_ok=" + b(st is not None))
if st is not None:
    sc = sub(st, "cameras")
    for c in cams:
        v = sub(sc, c).get("camera_fps")
        if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and 0 <= v < 1000:
            print("cam.%s.camera_fps=%.2f" % (c, v))
gs = get(gb, ("/api/streams",), {})
print("g2_ok=" + b(gs is not None))
if gs is not None:
    for c in cams:
        print("g2.%s.stream=%s" % (c, b(c in gs)))
        print("g2.%s.helper=%s" % (c, b(helper(gs.get(c), c))))
EOF
# shellcheck disable=SC2016  # $SNAP expands in the snap's shell on the hub
RAW=$("$EXEC" exec 'snap run --shell frigate.frigate -c '"'"'"$SNAP/usr/bin/python3.11" -I -'"'" < "$PY"); rc=$?
[ "$rc" = 3 ] && gone
declare -A V; DROPPED=0
while IFS= read -r line; do
  if [[ "$line" =~ ^[a-z0-9_.]{1,80}=[A-Za-z0-9_.]{0,32}$ ]]; then V[${line%%=*}]=${line#*=}; echo "$line" >> "$OUT/facts.txt"
  elif [ -n "$line" ]; then DROPPED=$((DROPPED + 1)); fi
done <<< "$RAW"
[ "$DROPPED" = 0 ] || fail "hub output: $DROPPED line(s) of an unexpected shape dropped unread"
want() { if [ "${V[$1]:-}" = "$2" ]; then pass "$3"; else fail "$4 (got ${V[$1]:-missing})"; fi; }

[ "${V[cfg_ok]:-}" = 1 ] || fail "frigate /config not readable through the snap's python (rc $rc)"
[ "${V[stats_ok]:-}" = 1 ] || fail "frigate /stats not readable through the snap's python"
[ "${V[g2_ok]:-}" = 1 ] || fail "go2rtc /api/streams not readable through the snap's python"
if [ "${V[cfg_ok]:-}" = 1 ]; then
  if [ "$STAGE" = gate ]; then
    want mqtt.enabled 0 "mqtt off (decision 4: off until G2 holds)" "mqtt is already on before F1 (decision 4)"
  else
    want mqtt.enabled 1 "mqtt on" "mqtt is not on"
    want mqtt.host_loopback 1 "mqtt host 127.0.0.1" "mqtt host is not 127.0.0.1 (D4; the broker binds IPv4 loopback, so not localhost)"
    want mqtt.port 1883 "mqtt port 1883" "mqtt port is not 1883"
    want mqtt.user_set 1 "mqtt user set" "mqtt user not set (D4: Frigate's own broker login)"
    want mqtt.password_set 1 "mqtt password set" "mqtt password not set"
    want mqtt.prefix_default 1 "mqtt topic_prefix frigate" "mqtt topic_prefix is not frigate (W-18's ACL rows name frigate/#)"
    want mqtt.client_id_default 1 "mqtt client_id frigate" "mqtt client_id is not frigate"
  fi
  IFS=, read -r -a CL <<< "$CAMS"
  for c in "${CL[@]}"; do
    if [ "${V[cam.$c.present]:-0}" != 1 ]; then fail "camera $c: not in Frigate's config"; continue; fi
    want "cam.$c.live_first_is_name" 1 "camera $c: first live stream is its own name" \
      "camera $c: first live stream is not '$c' (G0: HA would pull a different stream)"
    want "g2.$c.stream" 1 "camera $c: go2rtc serves a stream named $c" "camera $c: go2rtc serves no stream named $c (W-23 D8)"
    want "g2.$c.helper" 1 "camera $c: go2rtc's stream $c is the ezviz-source helper" \
      "camera $c: go2rtc's stream $c is not the ezviz-source helper (changed on Frigate's Settings › go2rtc streams page? plan §4.4)"
    fps=${V[cam.$c.camera_fps]:-0}
    if awk -v f="$fps" 'BEGIN { exit !(f + 0 > 0) }'; then pass "camera $c: camera_fps $fps"
    else fail "camera $c: camera_fps $fps, want > 0 (G0: not detecting)"; fi
    if [ "$STAGE" = after ]; then
      want "cam.$c.in_frigate_go2rtc" 1 "camera $c: a key of Frigate's go2rtc.streams" \
        "camera $c: not a key of Frigate's go2rtc.streams (F1 placeholder missing: HA would show stills only)"
    else
      info "camera $c: in Frigate's go2rtc.streams=${V[cam.$c.in_frigate_go2rtc]:-?}"
    fi
  done
  [ "${V[cams_skipped]:-0}" = 0 ] || info "${V[cams_skipped]} camera(s) with a name outside ^[a-z0-9_]{1,32}\$ not shown"
fi
echo "ha-check: stage $STAGE, $FAILS FAIL; evidence in $OUT"
[ "$FAILS" = 0 ] || exit 1
exit 0
```

`chmod +x tests/hub/ha-check.sh`.

- [ ] **Step 5: run the suite and watch it pass.**

Run: `bash tests/hub/ha-check.test.sh 2>&1 | tail -3`
Expected: `ha-check.test: all ok`, exit 0, no `FAIL -` line. If a check is red, fix the script, not the check, unless the check contradicts PD2 or the spec; say which in the commit message.

- [ ] **Step 6: lint as CI does.** `shellcheck --severity=warning -x -e SC2148,SC2034,SC2164 tests/hub/ha-check.sh tests/hub/ha-check.test.sh tests/hub/ha-check.mutate.sh tests/hub/fixtures/ha-check-responder.sh` (the mutate script exists after Step 7; run this again then). Expected: no output.

- [ ] **Step 7: write the mutation check.** `tests/hub/ha-check.mutate.sh`:

```bash
#!/usr/bin/env bash
# ha-check.mutate.sh: mutation check for ha-check.test.sh (W-15). Each mutant breaks one decision of
# tests/hub/ha-check.sh; the suite must go red on every one. Not a *.test.sh: run by hand and by reviewers.
#   bash tests/hub/ha-check.mutate.sh      # exit 0 iff every mutant is killed
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT
bad=0
cp tests/hub/ssh-exec.sh "$M/ssh-exec.sh"   # ha-check.sh runs $HERE/ssh-exec.sh
cp tests/hub/ha-check.sh "$M/ha-check.sh"
HC_SCRIPT="$M/ha-check.sh" bash tests/hub/ha-check.test.sh > "$M/out" 2>&1 || { echo "BASELINE RED: the suite fails on the unmutated copy; fix it first"; exit 1; }
mutate() { # NAME PERL-SUBSTITUTION, applied to a fresh copy of ha-check.sh
  cp tests/hub/ha-check.sh "$M/ha-check.sh"
  perl -0pi -e "$2" "$M/ha-check.sh"
  if cmp -s tests/hub/ha-check.sh "$M/ha-check.sh"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if HC_SCRIPT="$M/ha-check.sh" bash tests/hub/ha-check.test.sh > "$M/out" 2>&1; then echo "SURVIVED    - $1"; bad=1
  else echo "killed      - $1 ($(grep -c '^FAIL' "$M/out") checks red)"; fi
}
mutate "M1 any-address counted as loopback"     's/0\.0\.0\.0\|\x27\*\x27\|\x27\[::\]\x27\) k=any/0.0.0.0|\x27*\x27|\x27[::]\x27) k=loopback/'
mutate "M2 a LAN address counted as loopback"   's/\*\) k=other/*) k=loopback/'
mutate "M3 8554 not required on loopback"       's/for p in 5000 5001 1984 8554 1883; do/for p in 5000 5001 1984 1883; do/'
mutate "M4 1883 not required on loopback"       's/for p in 5000 5001 1984 8554 1883; do/for p in 5000 5001 1984 8554; do/'
mutate "M5 mixed classes accepted"              's/if \[ "\$c" = loopback \]; then/if [[ "\$c" == loopback* ]]; then/'
mutate "M6 ss failure not a FAIL"               's/fail "listeners: ss -ltnH gave nothing/info "listeners: ss -ltnH gave nothing/'
mutate "M7 gate accepts MQTT on"                's/    want mqtt\.enabled 0 /    : want mqtt.enabled 0 /'
mutate "M8 after skips the host check"          's/    want mqtt\.host_loopback 1 /    : want mqtt.host_loopback 1 /'
mutate "M9 after skips the password check"      's/    want mqtt\.password_set 1 /    : want mqtt.password_set 1 /'
mutate "M10 after skips the user check"         's/    want mqtt\.user_set 1 /    : want mqtt.user_set 1 /'
mutate "M11 after skips the port check"         's/    want mqtt\.port 1883 /    : want mqtt.port 1883 /'
mutate "M12 after skips the placeholder check"  's/      want "cam\.\$c\.in_frigate_go2rtc" 1 /      : want "cam.\$c.in_frigate_go2rtc" 1 /'
mutate "M13 live-stream name not checked"       's/    want "cam\.\$c\.live_first_is_name" 1 /    : want "cam.\$c.live_first_is_name" 1 /'
mutate "M14 go2rtc stream not checked"          's/    want "g2\.\$c\.stream" 1 /    : want "g2.\$c.stream" 1 /'
mutate "M15 camera_fps 0 accepted"              's/exit !\(f \+ 0 > 0\)/exit !(f + 0 >= 0)/'
mutate "M16 a missing camera is only INFO"      's/fail "camera \$c: not in Frigate\x27s config"/info "camera \$c: not in Frigate\x27s config"/'
mutate "M17 shape filter off"                   's/=\[A-Za-z0-9_\.\]\{0,32\}\$ \]\]/=.*\$ ]]/'
mutate "M18 dropped lines not a FAIL"           's/\[ "\$DROPPED" = 0 \] \|\| fail/[ "\$DROPPED" = 0 ] || info/'
mutate "M19 master gone not exit 3"             's/nothing more checked \(exit 3\)" >&2; exit 3; \}/nothing more checked (exit 3)" >&2; exit 1; }/'
mutate "M20 python prints the broker user"      's/print\("mqtt\.user_set=" \+ b\(bool\(m\.get\("user"\)\)\)\)/print("mqtt.user_set=" + str(m.get("user")))/'
mutate "M21 config unreadable not a FAIL"       's/\[ "\$\{V\[cfg_ok\]:-\}" = 1 \] \|\| fail/[ "\${V[cfg_ok]:-}" = 1 ] || info/'
mutate "M22 [::1] not counted as loopback"      's/127\.\*\|\x27\[::1\]\x27\) k=loopback/127.*) k=loopback/'
mutate "M23 stats unreadable not a FAIL"        's/\[ "\$\{V\[stats_ok\]:-\}" = 1 \] \|\| fail/[ "\${V[stats_ok]:-}" = 1 ] || info/'
mutate "M24 helper source not checked"         's/    want "g2\.\$c\.helper" 1 /    : want "g2.\$c.helper" 1 /'
mutate "M25 python: any exec counts as helper" 's/v\.startswith\("exec:"\) and \("\/bin\/ezviz-source %s " % c\) in v/v.startswith("exec:")/'
mutate "M26 python: only the url form read"    's/for k in \("url", "source"\):/for k in ("url",):/'
exit "$bad"
```

`\x27` is a single quote inside the single-quoted perl program.

- [ ] **Step 8: run the mutants.**

Run: `bash tests/hub/ha-check.mutate.sh`
Expected: 30 lines *(plan rev 3, final review)* `killed      - M…`, no `SURVIVED` and no `NOT APPLIED`, exit 0. A `NOT APPLIED` means the pattern no longer matches the script's text: fix the pattern to the text, never weaken the script. A `SURVIVED` means a check is missing in the suite: add the check, re-run Steps 5 and 8.

- [ ] **Step 9: commit.**

```bash
git add tests/hub/ha-check.sh tests/hub/ha-check.test.sh tests/hub/ha-check.mutate.sh \
        tests/hub/fixtures/ha-check-responder.sh tests/hub/fixtures/ha-check-stub/ss tests/hub/fixtures/ha-check-stub/snap
git commit -m "test(hub): ha-check.sh, read-only W-15 gate/after checker (listeners, MQTT block, stream placeholders), suite + 26 mutants (W-15 T1)"
```

### Task 2: pin the generator behaviour PD1 relies on

**Files:** modify `tests/test_go2rtc_config_gen.py` (class `TestEzvizEmission`, after `test_operator_cam1_sub_kept`).

These are **characterization tests**: they pin behaviour that already exists on `origin/main`, so they pass on their first run. Their proof of strength is Step 3's two mutants (one per test), not a first red run. Say so in the commit.

- [ ] **Step 1: add the tests.**

```python
    def test_operator_empty_placeholder_replaced(self):  # W-15 plan PD1
        # config.yml carries cam1: [] / cam2: [] so that Frigate's /api/config names the streams for HA's
        # integration; go2rtc must still serve the helper for each, never an empty stream.
        cfg = 'go2rtc:\n  streams:\n    cam1: []\n    cam2: []\n'
        rc, out, err = run_main5(BASELINE, cfg, ["cam1", "cam2"])
        self.assertEqual(rc, 0)
        self.assertEqual(out["streams"]["cam1"], exec_line("cam1"))
        self.assertEqual(out["streams"]["cam2"], exec_line("cam2"))
        self.assertEqual(out["preload"], {"cam1": "video", "cam2": "video"})
        self.assertIn("WARNING operator go2rtc stream cam1 replaced by the snap-owned ezviz camera", err)
        self.assertIn("WARNING operator go2rtc stream cam2 replaced by the snap-owned ezviz camera", err)

    def test_empty_placeholder_without_camera_file_stays_inert(self):  # W-15 plan PD1, rollback side
        # Without a camera file (e.g. after a rollback to the stand-in) the placeholder is an empty stream:
        # no source, nothing started, no preload.
        cfg = 'go2rtc:\n  streams:\n    cam1: []\n'
        rc, out, err = run_main5(BASELINE, cfg, [])
        self.assertEqual(rc, 0)
        self.assertEqual(out["streams"]["cam1"], [])
        self.assertNotIn("cam1", out.get("preload") or {})
        self.assertNotIn("replaced", err)
```

- [ ] **Step 2: run them.**

Run: `python3 -m unittest discover -s tests -p 'test_go2rtc_config_gen.py' -v 2>&1 | grep -E 'placeholder|^OK|FAIL|ERROR'`
Expected: both new tests `... ok`, then `OK`. If `test_empty_placeholder_without_camera_file_stays_inert` fails because the generator drops or rewrites `[]`, stop and report the actual output: PD1's rollback note depends on it, and the plan needs a correction, not a code change.

- [ ] **Step 3: mutant (by hand, restored at once).**

```bash
ORIG=$(mktemp); cp spike/bin/go2rtc-config-gen.py "$ORIG"
sed -i 's/^\(                    \)del streams\[name\]$/\1continue/' spike/bin/go2rtc-config-gen.py
git diff --stat spike/bin/go2rtc-config-gen.py        # expect: 1 file changed, 1 insertion(+), 1 deletion(-)
python3 -m unittest discover -s tests -p 'test_go2rtc_config_gen.py' 2>&1 | grep -E '^(FAIL|ERROR):'
git checkout -- spike/bin/go2rtc-config-gen.py
cmp spike/bin/go2rtc-config-gen.py "$ORIG" && echo restored; rm -f "$ORIG"
```

Then the second mutant *(plan rev 2, N2)*, for `test_empty_placeholder_without_camera_file_stays_inert` (the operator merge must keep `[]` as it is):

```bash
ORIG=$(mktemp); cp spike/bin/go2rtc-config-gen.py "$ORIG"
sed -i 's/^\(            \)out\[k\] = v$/\1out[k] = v if v != [] else None/' spike/bin/go2rtc-config-gen.py
git diff --stat spike/bin/go2rtc-config-gen.py        # expect: 1 file changed, 1 insertion(+), 1 deletion(-)
python3 -m unittest discover -s tests -p 'test_go2rtc_config_gen.py' 2>&1 | grep -E '^(FAIL|ERROR):'
git checkout -- spike/bin/go2rtc-config-gen.py
cmp spike/bin/go2rtc-config-gen.py "$ORIG" && echo restored; rm -f "$ORIG"
```

Expected for the first mutant: the diff shows one changed line; the grep lists `FAIL: test_operator_empty_placeholder_replaced` (with `continue`, the operator's `[]` survives and no helper line is written) and also the existing `test_operator_cam1_dropped_redacted`; then `restored`. Expected for the second: the grep lists `FAIL: test_empty_placeholder_without_camera_file_stays_inert`, then `restored`. If a mutant turns no test red, the test does not guard PD1: strengthen it and repeat.

- [ ] **Step 4: commit.**

```bash
git add tests/test_go2rtc_config_gen.py
git commit -m "test(go2rtc-config): pin that an empty operator placeholder (cam1: []) is replaced by the ezviz helper, and stays inert without a camera file; characterization, mutant-checked (W-15 T2)"
```

### Task 3: branch checks, push, review

- [ ] **Step 1:** run the whole local set the CI runs for these files: `bash tests/hub/ha-check.test.sh`, `bash tests/hub/ssh-exec.test.sh`, `python3 -m unittest discover -s tests -p 'test_go2rtc_config_gen.py'`, and Task 1 Step 6's shellcheck. Expected: all green. Record the commands and their last lines for the report.
- [ ] **Step 2:** `git push -u origin feat/w15-ha-hookup`. No workflow on `origin/main` triggers on `push` *(plan rev 2, SF2)* (`lint-test.yml` runs on `pull_request` to main and `workflow_dispatch`), so start it by hand: `gh workflow run lint-test.yml --ref feat/w15-ha-hookup`, then `gh run list --workflow lint-test.yml --branch feat/w15-ha-hookup -L 1` and `gh run watch <run id> --exit-status`. (A draft PR would also start it, but it starts `pr-build-snap` too; do not open one for this.) CI runs on `ubuntu-26.04`; its shellcheck is 0.11. Expected: green. A red CI run is reported with its log lines, not re-run blindly.
- [ ] **Step 3:** report the branch head to the controller (`wishlist_report` with `commit` and `branch`) for the branch review. No merge by the worker.

## 4. HUB runbook (each step: the maintainer's direct go)

Order: G1′ → G2 → HUB-1 (G0, G5) → G3/G4 → F0 → F1 → HUB-2 → F3 → H1–H7 → HUB-3. Every step is reversible (§4.5). Read-only steps: the orchestrator runs them through the hub orchestrator's shared SSH master, after his go, with the reviewed `feat/w15-ha-hookup` head checked out on the laptop:

```bash
M7C_HUB_SOCK=<socket of the shared master> M7C_HUB_TARGET=<HUB_SSH> tests/hub/ha-check.sh --stage gate
```

(socket and target come from the environment only, never from the repo or the card.)

### 4.1 Gates (all before F1)

| # | Gate | How it is shown |
|---|---|---|
| G1′ | **The hub's Frigate runs both cameras under W-23's start rule** (W-23 §9.3), after the hub orchestrator's W-17 decision and W-27 deployed. This plan does not start it. | W-23's own acceptance; then HUB-1 |
| G2 | **W-18's broker part applied and verified**, with W-18's V7 (anonymous refused) re-run on the day of F1, not only taken from W-18's card *(plan rev 2, N3)*: anonymous refused (W-18 V7), `<MQTT_USER_FRIGATE>` and `<MQTT_USER_HA>` with the ACL rows of W-18 §7.4, listener `127.0.0.1:1883`. Unchanged from the spec. Until it holds, MQTT stays off in Frigate. | W-18's V-checks on its card; HUB-1 checks the listener half |
| HUB-1 | **Read-only (G0 and G5):** `ha-check.sh --stage gate` | exit 0: 5000/5001/1984/8554/1883 loopback only; both cameras detecting (camera_fps > 0), each served by a go2rtc stream of its own name whose source is that camera's own ezviz-source helper (plan rev 2, SF3; plan rev 3, R2), each with its own name as first live stream; MQTT still off. A FAIL stops the runbook here. |
| G3 | **HA's MQTT integration** against `127.0.0.1:1883` with `<MQTT_USER_HA>` (W-18 B7). Note whether this step added it (RB6). Then listen to `homeassistant/#` for about 10 s: nothing retained is expected; anything that appears is reported before going on. | his phone |
| G4 | HA › Settings › About: version ≥ 2026.3.0, and ≥ 2026.11 for *Settings › Marketplace*. Otherwise stop (HACS is out of scope). | his phone |

### 4.2 Frigate side (`https://<HUB_HOST>:8971`, Frigate admin login; or the SSH tunnel of spec D12)

**F0 (his go; one hub write, root only)** *(plan rev 3, R1)*. Keep the pre-F1 config, so a bad F1 save can be undone exactly. Through the shared master:

`tests/hub/ssh-exec.sh exec 'umask 077 && C=/var/snap/frigate/current/config && if [ -e $C/config.yml.pre-w15 ]; then if cmp -s $C/config.yml $C/config.yml.pre-w15; then echo kept-same; else echo kept-DIFFERS; fi; else cp -p $C/config.yml $C/config.yml.pre-w15 && echo created; fi && stat -c "%U %a" $C/config.yml.pre-w15'` → `created` or `kept-same`, then `root 600`.

It is a copy of the working config (both real cameras, W-23's ezviz setup), not make-config's `config.yml.pre-h4`, which is the H4 template with the stand-in camera. An existing `config.yml.pre-w15` (from an earlier F1 attempt) is never overwritten silently. `kept-DIFFERS` means `config.yml` changed since that copy (for example a make-config run, PD5): stop and ask him which state is the known-good one before F1; HUB-1 has just shown the current file is a valid pre-F1 state (MQTT off), so the usual answer is to refresh the copy, on his go: `tests/hub/ssh-exec.sh exec 'cp -p /var/snap/frigate/current/config/config.yml /var/snap/frigate/current/config/config.yml.pre-w15'`. The copy stays on the hub (root 0600) and is removed on his go after S11 passes: `tests/hub/ssh-exec.sh exec 'rm -f /var/snap/frigate/current/config/config.yml.pre-w15'`. *(plan rev 3, final review)*

**F1 (the maintainer types).** Frigate UI › Config editor. Two edits in one save:

1. Replace the **two** lines `mqtt:` and `  enabled: false` (make-config writes the block form, as `tests/hub/make-config.sh` renders it from the template; replacing only `mqtt:` would leave a duplicate `enabled` key, which Frigate's save refuses) *(plan rev 2, SF1)* with:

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

2. Inside the existing `go2rtc:` block (it holds `rtsp:` and `webrtc:` `listen` lines; keep them), add:

```yaml
  streams:          # PD1: names only, for HA's integration. go2rtc serves each camera's helper under this name.
    cam1: []
    cam2: []
```

Then **Save & Restart**. Frigate restarts; go2rtc and the helpers do not (C5), so no camera login happens. The UI comes back within about 1–2 min.

**What the placeholders also change (PD1)** *(plan rev 2, SF3)*. Frigate's own UI treats a camera as restreamed when its live stream name is a key of `go2rtc.streams` (`web/src/hooks/use-camera-live-mode.ts:78-87` at v0.18.2). After F1, Frigate's live view at :8971 switches from jsmpeg to MSE on the helper's stream (WebRTC would offer loopback-only media and fail for LAN browsers; after three MSE errors the player falls back to jsmpeg, `MsePlayer.tsx:845-848`). Whether a browser plays H265 in MSE is not known for his devices: record what he sees as a `followUp`. This also makes the spec's H5 diagnosis step 1 true (Frigate's UI then plays through the same go2rtc stream as HA). RB2 reverts it. F1 and RB2 are done **only in the raw Config editor**: its save writes `config.yml` and does not call go2rtc (§4.4).

**HUB-2 (read-only, his go):** `ha-check.sh --stage after` → exit 0 (MQTT block as D4, both placeholders present, listeners and cameras unchanged). Then the F2 log check, read-only, also through the shared master (no new connection) *(plan rev 2, N4)*: `tests/hub/ssh-exec.sh exec 'journalctl -u snap.frigate.frigate.service --since "<F1 time>" --no-pager | grep -cE "Unable to connect to MQTT server|MQTT disconnected"'` → `0` (`ssh-exec.sh` already runs the command as root). As the spec says, 0 alone does not prove a connection (an unreachable broker is silent).

**F3 (his phone, the real proof):** HA › Settings › Devices & services › MQTT › Configure › Listen to a topic `frigate/available` → a retained `online` at once; then `frigate/#` shows `frigate/<cam>/…` topics.

### 4.3 Home Assistant side (his phone, HA admin)

| # | Do | Verify |
|---|---|---|
| H1 | Settings › Marketplace › "Frigate" › Install (v5.16.0 or newer, PD4). Restart HA if asked. | "Frigate" under *Add integration*; installed version noted for the report |
| H2 | *Add integration* › Frigate: URL `http://127.0.0.1:5000`; username and password **empty**; auth mode left at its default; Validate SSL irrelevant for `http://` (C11) | no `cannot_connect` |
| H3 | Frigate entry › Configure: **Enable WebRTC off** (D6, C10); **RTSP URL template empty** (D7, PD3); **Notification proxy off** (D8); media browser on | saved, integration reloads |
| H4 | Settings › Devices | one Frigate server device and exactly **2** Frigate camera devices |
| H5 | Open `camera.<cam>` for each | live video plays (**video only**, C3). Walk in front: `binary_sensor.<cam>_<obj>_occupancy` on, `image.<cam>_<obj>` updates, `sensor.<cam>_<obj>_count` ≥ 1. Black live with working stills: the spec's H5 diagnosis and exit-3 rule apply unchanged (a `404` on `rtsp://127.0.0.1:8554/<cam>` now also points at a missing placeholder: re-run HUB-2) |
| H6 | Add no EZVIZ or Generic camera (decision 2, D9). Disable (not delete) any that exist for these cameras | only Frigate's `camera.` entities enabled for them |
| H7 | `switch.<cam>_detect` off, then on, while listening to `frigate/<cam>/detect/state` | `OFF`, then `ON` |
| H8 | *Optional*, spec H8 (ingress panel probe), unchanged and not part of acceptance | — |

**HUB-3 (read-only, his go), after H7:** through the shared master, `tests/hub/ssh-exec.sh exec 'journalctl -u "snap.nanomq.*" --since "<F1 time>" --no-pager | grep -c "acl deny"'` → `0` *(plan rev 2, SF4, N4)* (scoped to since F1: W-18's own V-checks write `acl deny` lines on purpose, and a last-N-lines window may not reach back to H7); and the HUB-2 journal count again → `0`. Only counts are recorded, never log lines (they can carry client addresses).

### 4.4 Not to do

As spec §5.4, plus: **never edit or delete `cam1`/`cam2` on Frigate's Settings › go2rtc streams page** *(plan rev 2, SF3)*. That page also calls the running go2rtc (`PUT`/`DELETE go2rtc/streams/<name>`, `web/src/pages/Settings.tsx:1017-1053` → `frigate/api/camera.py:150-231`), which replaces or removes the helper's stream until go2rtc restarts, so Frigate loses that camera. **How it is caught:** `ha-check.sh` (both stages) FAILs a camera whose go2rtc stream is no longer the `ezviz-source` helper (`g2.<cam>.helper`, read from go2rtc's own `/api/streams`, where a producer shows its source as `url` before it runs and as `source` once connected: go2rtc v1.9.14 `internal/streams/producer.go:134-140`, `internal/exec/exec.go:269-270`); in Frigate the camera's FPS drops to 0 within minutes. **Recovery (his go):** `sudo snap restart frigate.go2rtc` at the hub. The generator rebuilds go2rtc's config from `config.yml` and the camera files, so the helper streams come back; it costs one camera login per camera, inside W-23's budget (W-23 D4). Then `ha-check.sh --stage after`. [UNVERIFIED: the page's effect on go2rtc was read in source by the plan review, not exercised.] Do not run `tests/hub/make-config.sh` after F1 without re-running HUB-2 and, if it fails, F1 (PD5, C6). Do not share HA's *Download diagnostics* for the Frigate integration unredacted (C4: no camera passwords there on the hub any more, but hosts and paths).

### 4.5 Rollback (in this order)

| # | Undo |
|---|---|
| RB1 | As spec: delete the Frigate integration entry, remove it in the Marketplace, restart HA; remove an H8 panel if present |
| RB2 | Frigate Config editor: replace the whole `mqtt:` block with the two lines `mqtt:` / `  enabled: false` *(plan rev 2, SF1)*, and delete the `streams:` placeholder lines (they are harmless if left: Task 2), Save & Restart. *(plan rev 2, SF6)* (The make-config route is not a rollback for this item: in ezviz mode it needs `frigate.frigate` and `frigate.go2rtc` stopped, reads the private key file, rewrites both camera files, runs `frigate.ezviz-check` per camera, and drops every other Config-editor change. Use it only when W-23 itself calls for a make-config run; it then also undoes F1, and RB3 still applies.) |
| RB3 | As spec: clear retained `frigate/#` (broker restart first, the temporary ACL row second). Needed after RB2 in either form: a clean stop sends no last will, so a stale `online` stays retained |
| RB4 | Broker accounts: W-18's rollback |
| RB5 | Re-enable EZVIZ or Generic camera entities disabled in H6 |
| RB6 | Remove HA's MQTT integration only if G3 added it for this item and nothing else uses it |

## 5. Acceptance steps

| Step | Text | Tag |
|---|---|---|
| S1 | Agent: on the build branch, `bash tests/hub/ha-check.test.sh` ends `ha-check.test: all ok` and `bash tests/hub/ha-check.mutate.sh` kills all 30 mutants *(plan rev 3, final review)*; CI `lint-test` is green on the branch head. | agent |
| S2 | Agent: `python3 -m unittest discover -s tests -p 'test_go2rtc_config_gen.py'` is OK with Task 2's two tests, and Task 2's two mutants turn `test_operator_empty_placeholder_replaced` and `test_empty_placeholder_without_camera_file_stays_inert` red, one each *(plan rev 2, N2)*. | agent |
| S3 | Agent (HUB, read-only, his go): `ha-check.sh --stage gate` exits 0 on the hub (G0, G5, 1883 loopback, MQTT off); W-18's V7 (anonymous refused) re-run the same day and passed *(plan rev 2, N3)*. | agent |
| S4 | Him: in HA, MQTT is set up with HA's own broker login and shows no error; listening to `homeassistant/#` for 10 s shows nothing retained; HA's version is at least 2026.11. | yours (his phone and HA admin screen) |
| S5 | Agent (HUB, read-only, his go): after his F1, `ha-check.sh --stage after` exits 0, and the Frigate journal count of MQTT errors since F1 is 0. | agent |
| S6 | Him: HA's MQTT "Listen to a topic" on `frigate/available` shows a retained `online`. | yours (his phone) |
| S7 | Him: HA › Devices shows one Frigate server device and exactly two Frigate camera devices, and no second device for either camera; and Frigate integration › Configure shows Notification proxy off, Enable WebRTC off and the RTSP URL template empty (D6, D7, D8) *(plan rev 2, SF5)*. | yours (his eyes on HA) |
| S8 | Him: `camera.<cam>` plays live video for both cameras on at least one of his devices (spec exit-3 rule, codec caveat recorded if it applies). | yours (his eyes) |
| S9 | Him: walking in front of a camera turns its occupancy sensor on and updates its snapshot image in HA. | yours (his presence and eyes) |
| S10 | Him: turning `switch.<cam>_detect` off and on in HA shows `OFF` then `ON` on `frigate/<cam>/detect/state`. | yours (his phone) |
| S11 | Agent (HUB, read-only, his go): after S10, the broker log has 0 `acl deny` lines and the Frigate journal 0 MQTT error lines since F1 (counts only). | agent |

`followUp` before the last step passes: anything seen during the run (for example a codec caveat, the go2rtc WARNING line per start, a make-config re-run that undid F1).

## 6. Open questions for the controller (not for the maintainer unless the controller says so)

- **OQ1 — hub facts this plan could not check (no hub access while planning).** (a) Has Frigate 0.18.2's Config editor been used on the hub's snap, and does Save & Restart come back there (the bench did, the hub has not been observed)? HUB-2 shows it. Frigate validates before it writes, so a refused save leaves `config.yml` as it was; a save that writes but does not come back is recovered by RB2 through the tunnel, or, failing that, on his go, by restoring F0's copy *(plan rev 3, R1)*: `tests/hub/ssh-exec.sh exec 'cp -p /var/snap/frigate/current/config/config.yml.pre-w15 /var/snap/frigate/current/config/config.yml && cmp /var/snap/frigate/current/config/config.yml.pre-w15 /var/snap/frigate/current/config/config.yml && echo restored'` → `restored`, then `sudo snap restart frigate.frigate` at the hub, then HUB-1 (`--stage gate`) must exit 0. Never `config.yml.pre-h4`: it is make-config's H4 template (the stand-in camera, no real cameras), so restoring it would drop both cameras and W-23's ezviz setup. Only if F0's copy is missing: W-23's ezviz `tests/hub/make-config.sh` route, with the costs RB2 lists (frigate and go2rtc stopped, a rebuild, camera logins against W-23 D4), on his go. (b) Is HA's MQTT integration present today (G3)? (c) HA's version (G4). (d) Do the two 8971 ufw allows cover the network his phone is on when he does F1 (else the SSH tunnel)? None blocks the build; each is shown by its runbook step.
- **OQ2 — make-config and F1 (C6).** Recommended: a small follow-up item for W-23's tool, so that make-config (i) writes the two placeholders itself in ezviz mode (its self-check currently asserts no `cam1`/`cam2` under `go2rtc.streams`, which would change), and (ii) refuses to overwrite a hub `config.yml` whose MQTT is on unless told to, so that a retention change cannot silently cut HA off. Until then, PD5's rule covers it. Not in this plan, because it changes W-23's reviewed tool and its self-check.
- **OQ3 — W-18 and the 8971 allows.** W-18's rule set (spec §7.5 G) adds 8971 rows "only once Frigate runs on the hub"; the hub already has two such allows from W-23 F4. W-18's apply should keep them (or replace them with its own rows), so F1's path through 8971 stays open. Worth a line to W-18's builder.
- **OQ4 — spec errata to record (no decision changes).** Spec G0's "or set H3's RTSP template" remedy does not work with the integration (C2, PD3); spec D6's reason is replaced by C10; spec R4 no longer applies to these cameras on the hub (C4); spec G1 now reads G1′ (C1). If the controller wants the spec to carry these, it is a spec-change re-approval, separate from this plan.
- **OQ5 — the ingress-panel snap change (spec D11)** *(plan rev 2, N5)*. The spec leaves it as a follow-up "for the orchestrator to file": the snap serves its UI only at `/`, so an HA sidebar panel for Frigate renders broken until the snap gains upstream's `X-Ingress-Path` support. Not in this plan; listed so it is not lost.
