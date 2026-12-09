# W-16 go2rtc RTSP login by default: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a Frigate snap install no longer serves the go2rtc RTSP restream on `:8554` to anonymous LAN clients. go2rtc asks every non-loopback RTSP client for a login, with a random password the snap generates and keeps outside `config.yml`. `sudo frigate.rtsp-credentials` shows it, and `snap set frigate rtsp.access=auth|loopback|open` changes the policy.

**Architecture:** `bin/go2rtc-run` reads `rtsp.access` (default `auth`), creates the password file in `$SNAP_COMMON/credentials` when it is missing or unusable, refuses to start without a usable one, and calls the config generator with the mode. The generator writes `rtsp.username: frigate` and `rtsp.password: "${GO2RTC_RTSP_PASSWORD}"` into `go2rtc.yaml`; go2rtc resolves the placeholder from `$CREDENTIALS_DIRECTORY` itself, so the secret is never in `config.yml` or `go2rtc.yaml`. Loopback clients (Frigate's own inputs, Home Assistant on the same host) are never challenged by go2rtc. The configure hook validates the option and restarts go2rtc only when the mode changes. A new on-demand app prints the credential. The smoke harness gains the gate checks and a read-only production check (V12).

**Tech Stack:** bash and POSIX sh (snap wrappers, hooks, test harnesses), Python 3.11 + PyYAML (generator; tests run on the CI's Python), go2rtc v1.9.14 (pinned in `snap/snapcraft.yaml`), snapd/systemd, LXD gate VM.

**Spec:** `docs/superpowers/specs/2026-11-12-go2rtc-rtsp-restream-exposure-design.md` at `1941ee0` (revision 3, approved), on this branch by merge. Reviewer reports A4, A5, A6 on the W-16 card. **The maintainer's decision 1 (card Q5): option 1, login required on every install, existing ones at their next refresh.** Decision 2 (card Q4): closing `:8554` on the production host now is moot.

**Revision 2** folds one independent plan review (verdict: revise; 14 should-fix, 13 nits, all taken). The bash libraries and suites of Tasks 3–6 (`lib-rtsp-probe`, `lib-rtsp-v12`, `rtsp-credentials`, the hook additions) were prototyped from this text in a scratch tree: every suite green, and mutants P1–P3, H1–H5, C1–C4 and V1–V7 each applied and killed. `tests/configure-ezviz.test.sh` was shown to go red (8 FAIL) when the hook sources `lib-rtsp.sh` without Task 4's one-line adaptation, and green with it. Tasks 1, 2 and 3's e2e suite were not prototyped.

**Revision 3** folds the second plan review (A7 on the card, verdict approve_with_changes; its prototype diff A8). I1: the generator's RTSP policy moves from after step 7 to **step 6b, between step 6 and step 7**: placed after step 7, `tests/ezviz/serve-ezviz.test.sh` scenario 9m (whose `sed` cuts step 7 up to the write) deletes it and the run goes red; Task 2 gains a step that runs serve-ezviz on the laptop, and S3 names it. I2: Task 1 Step 3 carries the generator code (exact hunks, from A8 with the 6b placement and the docstring), and Task 2 Step 1 the test code that replaces rev 2's case table. M1: `rtsp_v12_gather` no longer hard-FAILs a pre-W-16 host without a non-loopback IPv4 address (probe answer `noaddr`, the verdict decides). M2: `tests/hub/make-config.test.sh` and `tests/hub/serve.test.sh` named as generator callers (U18; no change). M3: `rtsp-credentials` has no test seam; its root check is `id -u`, stubbed on PATH in the test. M4: `test_f` also asserts the new usage line, so it is red before the change. M5 (Task 7 wiring has no hermetic test) and M6 (local shellcheck is not CI's 0.11) are accepted and stated in Tasks 7 and 10. Checked from this text in scratch trees: Task 1 and Task 2 red then green, serve-ezviz on the laptop, the G and R mutants, and the M1/M3 changes (results in the hand-off report).

---

## 1. Updates since the spec (main `16e450d`, 2026-12-07) and how this plan handles each

The spec was written against `a39bfb0` and re-checked at `9000f91`. Every repository fact it cites was checked again on `origin/main` at `a7ba54b`, and again at `16e450d` (W-15, PR #13, merged since: its spec, plan, `tests/hub/ha-check*` and 22 test lines; no line under `snap/**` or `spike/**` moved, so every snap/spike citation below holds at both). None of the deltas changes a binding choice (D1–D13); U2 changes a call shape that D8/C2 describe, and is flagged for the controller in the hand-off report.

| # | What the spec says | What main has now | Effect on this plan |
|---|---|---|---|
| U1 | Evidence base `a39bfb0`/`9000f91` | `origin/main` `16e450d` (PR #5 and W-15's PR #13 merged). Frigate **0.18.2** (`snap/snapcraft.yaml:3`), arm64 a release arch (`:81-83`), go2rtc **v1.9.14** for both arches, sha256-pinned (`:437-444`). | Unchanged facts; citations below are re-anchored on `16e450d`. The E4 `/api/config` leak (no `_redact_go2rtc_credentials` at 0.18.2) still motivates D4. |
| U2 | C2/D8: the mode is the generator's **5th positional argument**; with 4 arguments it defaults to `auth`; the marker directory is an optional **6th** | The 5th positional argument is now W-23's **ezviz cameras dir** (`go2rtc-config-gen.py:20-22,164-171`; `go2rtc-run:17-22` passes it on every start). `test_main_argument_counts` pins 1, 4 and 7 argv items → exit 2. | **Call-shape adaptation, not a policy change:** the mode and the marker dir become named options, `--rtsp-access=<mode>` and `--marker-dir=<dir>`. Positional arguments stay 4 or 5. Without `--rtsp-access` the generator defaults to `auth` (the spec's 4-argument rule, kept). D8's binding parts (one option, read with `cfg_get`, passed to the generator) are unchanged. (PD2) |
| U3 | Generator line refs `:120`, `:121-146`, `:148-158` | The generator is 331 lines: operator merge `:218-219`, api.listen force `:221-231`, defaults `:233-268`, ezviz streams (step 6) `:270-294`, forced API keys (step 7, D20) `:296-310`, write `:312-323`. | The RTSP policy runs as **step 6b: after step 6, before step 7**. `tests/ezviz/serve-ezviz.test.sh` 9m cuts everything from `# --- 7.` up to `# --- 5. write` (`:190-191`); a policy after step 7 would be cut with it and the generator would exit 1 (plan review I1, proven red then green). |
| U4 | C5: extend `tests/test_go2rtc_config_gen.py` (4-argument `run_main`) | 257 lines; helpers `run_main` (4 args) and `run_main5` (cameras dir); `test_no_dir_arg_is_unchanged` compares `streams` and `api` against a frozen pre-W-23 generator (`tests/fixtures/go2rtc-config-gen.main-9000f91.py`, blob-hash pinned). | New `run_rtsp` helper; the frozen-fixture test stays green because it compares only `streams` and `api`. The fixture is never edited. |
| U5 | C1: `go2rtc-run` is the generator call plus the exec line | `go2rtc-run` is 37 lines: generator call `:17-22`, `/logs` tee setup `:33`, the W-23 `ezviz-rearm` background child `:36`, exec/tee line `:37`. `tests/go2rtc-run.test.sh` (W-23 T14) runs it against a stub `$SNAP` and pins "script + 5 args". | The bootstrap goes between `umask` and the generator call; `:33-37` are untouched. The existing test is extended; its "script + 5 args" check becomes "script + 5 args + 2 options" (an adaptation of W-23's assertion to the new shape, nothing else in it changes). |
| U6 | W-11 D9 adds a `sed` stage on the exec line | W-11 is **not on main**; the exec line has no `sed`. | Unchanged rule: this plan never edits `:33-37`. |
| U7 | E7: configure hook `:13-38`, restarts nginx and certsync | 47 lines: validations `:13-39` (W-23 added `disk-floor-gib` `:37-39`), the ezviz unlatch `:43` (snap's python3.12), restart `:47`. `tests/configure-ezviz.test.sh` stubs `snapctl` on PATH. | The `rtsp.access` validation goes after `:39`; the D9 restart after `:47`. A new hermetic suite follows the configure-ezviz pattern, with a stub python3.12 so the unlatch line is a no-op. The hook now sources `lib-rtsp.sh`, so `tests/configure-ezviz.test.sh`'s stub `$SNAP` must carry it (dash stops on a missing `.` file): a two-line harness adaptation in Task 4, nothing else in that file changes. |
| U8 | D8: `cfg_get` at `lib-wait.sh:28`, sourced by five scripts | Unchanged: `:28`; sourced by `validate-config`, `imports-probe`, `nginx-run`, `certsync-run`, `frigate-run`. Not by `go2rtc-run`. | `go2rtc-run` sources it (all functions, no side effects at source time). |
| U9 | E8/C4: new app, no plugs | W-23 added two apps (`ezviz-check`, `disk-guard`). The smoke app census pins **exactly 5 daemon apps** (`spike-smoke.sh:261-277`); `tests/w23-packaging.test.sh:23` pins the go2rtc app block. | `rtsp-credentials` is not a daemon, so the census stays 5; the go2rtc app block is untouched. A packaging check pins the new app block. |
| U10 | E3/V6: smoke loopback ffprobe at `:580-581`/`:716` | `spike-smoke.sh` is 2284 lines: loopback ffprobe `:714-718`, net checks `:1153-1163` (no `:8554` check today), PR#3 bridge block `:1724-1799`, AppArmor scan `:2057+` (already allowlists `comm="go2rtc-run".*capname="dac_override"`), nvr-safe harmlessness proof `:2272-2280`. The app census's `SKIP (version-skew):` rule (`:268-273`) is the house precedent for SF4. | V12 goes after the net checks (both modes); the full-gate W-16 block after the bridge block. |
| U11 | `tests/*.mutate.sh` pattern | `tests/hub/ha-check.mutate.sh` is on main (W-15): copy, perl-mutate, run the suite, report killed/SURVIVED/NOT APPLIED. | `tests/w16.mutate.sh` follows that shape, mutating a scratch copy of the tree. |
| U12 | CI runs `python3 -m unittest discover -s tests` (`lint-test.yml:68-76`) | Now `lint-test.yml:90-102`; it also runs every `tests/*.test.sh` and `tests/*/*.test.sh`. Shellcheck targets are `spike/bin/* snap/hooks/* tests/*.sh tests/hub/*.sh tests/ezviz/*.sh` (`:44`); **`tests/lib/*.sh` is not a target**. CI is ubuntu-26.04, Python 3.14, shellcheck 0.11. | New harness libraries go at `tests/lib-rtsp-*.sh` (beside `tests/lib-go2rtc-logs.sh`) so shellcheck covers them. Every new `tests/*.test.sh` runs in CI automatically. |
| U13 | E5/D11: Home Assistant on a separate machine | **W-15 is merged (PR #13):** Home Assistant runs **on the hub** and reads `rtsp://127.0.0.1:8554/<cam>` over loopback with the RTSP URL template **empty** (W-15 plan PD3). The hub's config binds `rtsp.listen: 127.0.0.1:8554` (`tests/hub/make-config.sh:21-25,68`); `tests/hub/ha-check.sh` asserts 8554 is loopback-only. The integration reads the template only once it has found a stream (W-15 plan C2). The hub is Ubuntu Core: no curl, jq or python3 (`ha-check.sh:8-9`). W-15's 22 test lines sit inside `TestEzvizEmission`; main's README has no Home Assistant section. | Under decision 1 the hub is `auth / loopback / snap`: no D3 notice, `frigate.rtsp-credentials` prints the loopback line, V12 expects `loopback`, HA unchanged. **The brief's requirement "loopback must keep working" is pinned three times:** V1(j) (generator, hub shape), E6/E11 in the real-go2rtc suite (Task 3), V15 in the gate VM (Task 7). The README's template line says it is for a Home Assistant that does not connect over `127.0.0.1`. W-16's tests append before `if __name__`, away from W-15's lines. The hub check (S5) is bash-only (Task 6's gather through `tests/hub/ssh-exec.sh`). **Follow-up for W-15's owner, not edited here:** `ha-check.sh:66` says "the restream has no login (W-16)", stale once W-16 ships. |
| U14 | D3/R9: the production host tracks `latest/edge` | The laptop's Frigate is gone; Frigate runs on the hub, bound to loopback, and the hub's firewall admits only 22 and 443 (decision 2). The hub runs a held `--dangerous` install (W-23). | Appendix A is not executed (decision 2). The merge step quotes §4a row "1 / 3" adapted to the hub's loopback bind: `auth / loopback / snap`, HA unchanged, V12 `loopback`. |
| U15 | §4a/D3/C8/V10: twelve answer pairs, an install hook for option 2 | Decision 1 = option 1. | **Built:** option 1 only. **Not built:** `snap/hooks/install` (C8), the option-2 anonymous-LAN notice, the V10 variants for options 2–4. `RTSP_ACCESS_DEFAULT=auth` is the single constant (PD1). |
| U16 | Main had no install hook | Still none (`snap/hooks/` = `configure`, `pre-refresh`). | Nothing to adapt (U15). |
| U17 | V2–V14 on `m8-gate` | From this session the LXD socket is not accessible, so the VM's existence was **not verified**. | Task 10 checks it first and stops (reports blocked) if it is gone. |
| U18 | (not in the spec) `tests/ezviz/serve-ezviz.test.sh:176-205` runs a private copy of `go2rtc-run` | It copies only `ezviz-source ezviz-rearm go2rtc-config-gen.py` into its stub `$SNAP` (`:181`) and `sed`-edits the generator call, anchored on the line `    "$SNAP_DATA/ezviz/cameras"` ending the command (`:188`). `tests/hub/serve.test.sh:51` calls the generator with 4 positional arguments; `tests/hub/make-config.test.sh:114,187,249` calls it three times with 4 and 5. | The generator options go **before** the positional arguments, so the cameras-dir line still ends the command and the `sed` anchor holds; the `cp` line gains `lib-wait.sh lib-rtsp.sh` (Task 2). `serve.test.sh`'s and `make-config.test.sh`'s calls get `auth`, which is harmless over loopback; both untouched (the plan review ran both green on the T1+T2 code: 24 ok, 233 ok). |
| U19 | Spec citations E3/E5/R10: `go2rtc-config-gen.py:48-51`, `:52-58`; `nginx.conf.in:259-265` | Moved only: `:57-60`, `:61-67` (the restricted-source bullet, "pending M9 T11 / W-16 (spec D13)", where D13 is **M9's** D13); the webrtc location now starts at `nginx.conf.in:265`. | No decision changes. R10's order holds: W-16 lands first, M9 T11 adapts. |

## 2. Plan decisions

- **PD1. One shipped default, one source.** `spike/bin/lib-rtsp.sh` holds `RTSP_ACCESS_DEFAULT=auth`, `RTSP_USER=frigate` and `RTSP_PW_NAME=GO2RTC_RTSP_PASSWORD`. `go2rtc-run`, the configure hook and `rtsp-credentials` source it. The generator's `DEFAULT_RTSP_ACCESS`, `SNAP_RTSP_USERNAME` and placeholder name must equal them (a unit test compares the text, as `test_starttimeout_constant_matches_helper` does). *Reason:* the spec's V12 rule asks for "the same single constant the snap uses". Under option 1, V12 keys on the applied-mode marker (`rtsp-access.applied`), which go2rtc-run writes from that constant, so V12 itself reads no constant (plan review nit 21).
- **PD2. Named generator options** (U2). *Reason:* the 5th positional slot is taken; named options cannot be confused with the cameras dir and keep `test_main_argument_counts` meaningful.
- **PD3. The credentials directory is created in every mode** (SF4, A6's fix). Its existence means "a W-16 revision ran here" and survives `snap revert`.
- **PD4. A real-go2rtc suite runs before any snap build** (`tests/go2rtc-auth.test.sh`, Task 3): the real generator plus the pinned go2rtc v1.9.14 binary on the laptop/CI, probed on loopback and on the machine's own non-loopback address. It proves V3, V4, V4b, V5, V7, V14 and the loopback exemption in seconds, and gives the mutation script a fast kill path. It needs no ffmpeg: a correct login on an unknown stream answers `404` (auth passed), an anonymous one `401`. *Reason:* the VM gate is slow and serialized; the auth behaviour is go2rtc's, not the snap's.
- **PD5. V12 is a pure function** (`rtsp_v12_verdict` in `tests/lib-rtsp-v12.sh`) fed by a few read-only facts that `rtsp_v12_gather` in the same library collects; `spike-smoke.sh`, `tests/w16-refresh.sh` and the hub check (S5) share that one gather. *Reason:* SF4's branch table is the riskiest logic on the production path; a pure function is unit- and mutation-testable without a host.
- **PD6. Nit D taken as a label:** under decision 1, scope `lan` with source `none` can only come from an explicit `rtsp.access=open`; V12 reports it as `OPEN` (not a pass, not failing) when the applied mode is `open`, and FAILs otherwise. *Reason:* D8 calls `open` an explicit owner opt-in; the gate must not fail a documented owner choice, and must still catch an anonymous LAN listener the owner did not choose.
- **PD7. An `rtsp` section that is not a mapping, or a missing or null `listen`, is normalised** to the go2rtc default `listen: ":8554"` with a WARN. *Reason:* go2rtc then listens on `:8554` on every address; the scope marker must say `lan`, not `off` (Review Focus 1).
- **PD8. Invalid `rtsp.access` at go2rtc start fails closed** with `go2rtc-run: ERROR rtsp.access is not auth|loopback|open; refusing to start`. *Reason:* a pre-W-16 revision accepted any value (no validation), so a refresh can meet one; the generator would exit 2 silently under `set -e`.

### SF4 and nits A–D (A6)

| Item | Taken in | How |
|---|---|---|
| **SF4** | PD3 (Task 2), Task 6, Task 7, Task 8 | A6's three branches, with A6's labels verbatim: markers missing **and** the installed revision has no `bin/rtsp-credentials` **and** `/var/snap/frigate/common/credentials` exists → **FAIL `pre-W-16 after revert`**; markers missing, no `bin/rtsp-credentials`, no credentials dir → a labelled **`PRE-W16`** result, reported but not failing, printed as `SKIP (version-skew):` (the app census's convention) with the anonymous DESCRIBE result for information; markers missing on a revision that **does** ship `bin/rtsp-credentials` → **FAIL `go2rtc never started`**. The credentials dir is created in every mode (PD3). Task 8's refresh script proves both the `PRE-W16` and the `pre-W-16 after revert` branches on a real install. **Added by the plan review (finding 10):** after a forward *refresh* to a non-W-16 build, snapd copies `$SNAP_DATA`, so all three markers are present but stale; V12 row 4 FAILs that as `pre-W-16 after revert (stale markers …)` instead of misreading them. **A6 governs:** the brief words SF4 as "FAIL only for a snap that ships the marker logic"; A6 also FAILs `pre-W-16 after revert`, where the running revision does not ship it. This plan follows A6 verbatim (noted for the controller). |
| **Nit A** (option-2 notice keyed on source) | — | Not applicable: decision 1 builds no option-2 notice (U15). The D3 notice (Task 2) is keyed on scope `lan` **and** source `snap`, as nit 7 already required. |
| **Nit B** (V2's leftover "restart explicitly" sentence) | Task 7 | V2/V2b/V2c recover with D6's command only: `systemctl reset-failed snap.frigate.go2rtc.service && snap restart frigate.go2rtc`. No bare restart anywhere in V2. |
| **Nit C** (V10 needs the key unset) | Task 8 | `tests/w16-refresh.sh` refuses to start while `frigate` is installed (the operator purges first), so `rtsp.access` is unset at its start; it asserts `snap get frigate rtsp.access` is empty after the refresh. |
| **Nit D** (explicit `open` under option 1) | PD6, Task 6 | Labelled `OPEN` when the applied mode is `open`; FAIL otherwise. |

## 3. Global constraints

- Option 1 only (decision 1). Unset `rtsp.access` means `auth` everywhere.
- Username: the literal `frigate`, never through `${…}`. Password: `secrets.token_urlsafe(24)` from `$SNAP/usr/bin/python3.11`, written without a trailing newline, in `$SNAP_COMMON/credentials/GO2RTC_RTSP_PASSWORD` (dir 0700, file 0600, root).
- Placeholder, emitted double-quoted, exact line: `  password: "${GO2RTC_RTSP_PASSWORD}"`.
- A usable password file: regular, readable, at least one non-whitespace character (`[ -f "$P" ] && [ -r "$P" ] && grep -q '[^[:space:]]' "$P"`).
- No secret value is ever printed by any snap code or harness: compare with `grep -F -c -f <file>`, never with the value on argv; print counts only.
- go2rtc stays v1.9.14. `:8555`, RTSPS and Frigate's `/api/config` redaction are out of scope (D12).
- Never edit `go2rtc-run:33-37` (the tee/exec lines; W-11 owns the exec line).
- Public repository: no names, addresses, hostnames or credentials in any file; test canaries are `QZ…` strings and RFC 5737 addresses (`192.0.2.0/24`).
- Shell hygiene: absolute paths in commands; a new `mktemp -d` per scratch tree; `rm` only literal paths or `"${VAR:?}"`; never `git stash`; stop processes by PID only.
- Exact log lines (pinned by tests):
  - `go2rtc-run: RTSP login now required for LAN clients; see 'sudo frigate.rtsp-credentials'`
  - `go2rtc-run: ERROR rtsp credentials unavailable; refusing to start`
  - `go2rtc-run: ERROR rtsp.access is not auth|loopback|open; refusing to start`
  - `configure: rtsp.access must be auth|loopback|open`
  - `go2rtc-config-gen: operator rtsp credentials in use`
  - `go2rtc-config-gen: WARNING operator go2rtc.rtsp credentials invalid (<keys>); using the snap credential`
  - `go2rtc-config-gen: WARNING operator go2rtc.rtsp credentials invalid (<keys>); removed (rtsp.access=open: LAN RTSP is anonymous)`
  - `go2rtc-config-gen: WARNING operator go2rtc.rtsp <keys> is a ${...} reference; go2rtc serves it literally if it does not resolve`
  - `go2rtc-config-gen: WARNING operator go2rtc.rtsp.listen override ignored; forcing loopback 127.0.0.1:8554 (rtsp.access=loopback)`
  - `go2rtc-config-gen: WARNING operator go2rtc.rtsp is not a mapping, or has no listen; using listen :8554`
  
  `<keys>` is `rtsp.username`, `rtsp.password` or `rtsp.username, rtsp.password`, in that order.

## 4. Review Focus

The five inputs the spec implies that are most likely to bite an owner, and the test that pins each:

1. **`go2rtc: rtsp:` left empty (null), set to a non-mapping, or with `listen: null`.** go2rtc then listens on `:8554` everywhere; the snap must still apply the login and report scope `lan` (PD7). → Task 1, `test_rtsp_section_not_mapping_or_null_listen`.
2. **A password file an owner wrote by hand with a trailing newline or CRLF** (`echo pw > file`). It is usable; it must not be regenerated, and `rtsp-credentials` must print it without `\r`. → Task 2 case `a5`, Task 5 case `crlf`, Task 3 `token file with CRLF`.
3. **IPv6 listens** (`[::]:8554` is LAN, `[::1]:8554` is loopback, `localhost:8554` is loopback). → Task 1, `test_scope_ipv6_and_names`.
4. **A `config.yml` that fails to parse** in `auth` mode: baseline only, the snap credential still applied, markers still written. → Task 1, `test_unparseable_config_still_auth`.
5. **`snap set frigate rtsp.access=AUTH` or `' auth'`** (case or space): refused by the hook, never reaches go2rtc. → Task 4, cases `case` and `space`.

---

## 5. File structure

| File | Change | Responsibility |
|---|---|---|
| `spike/bin/lib-rtsp.sh` | create | PD1 constants; `rtsp_cred_dir`, `rtsp_pw_usable`, `rtsp_access_valid` |
| `spike/bin/go2rtc-config-gen.py` | modify | options parse; D7/D8 RTSP policy; quoted placeholder; markers |
| `spike/bin/go2rtc-run` | modify `:15-22` | mode read; bootstrap; D6; generator options; D3 notice; applied marker; `CREDENTIALS_DIRECTORY` |
| `snap/hooks/configure` | modify | `rtsp.access` validation; D9 restart |
| `spike/bin/rtsp-credentials` | create | D10 output |
| `snap/snapcraft.yaml` | modify (apps) | `rtsp-credentials: command: bin/rtsp-credentials` |
| `tests/test_go2rtc_config_gen.py` | modify | V1 |
| `tests/go2rtc-run.test.sh` | modify | bootstrap/D3/D6/SF4 cases |
| `tests/ezviz/serve-ezviz.test.sh`, `tests/configure-ezviz.test.sh` | modify (one line each) | harness adaptations: their stub `$SNAP` carries the new libraries (U18, U7) |
| `tests/go2rtc-auth.test.sh` | create | PD4 real-go2rtc suite |
| `tests/configure-rtsp.test.sh` | create | hook validation and D9 |
| `tests/rtsp-credentials.test.sh` | create | D10 behaviour + packaging pin |
| `tests/lib-rtsp-probe.sh`, `tests/lib-rtsp-probe.test.sh` | create | raw RTSP request helper, LAN address |
| `tests/lib-rtsp-v12.sh`, `tests/lib-rtsp-v12.test.sh` | create | PD5 verdict and the shared read-only gather |
| `tests/spike-smoke.sh` | modify | V12 (both modes); full-gate W-16 block (V2–V9, V13–V15) |
| `tests/w16-refresh.sh`, `tests/w16-refresh.test.sh` | create | V10 + SF4 runtime proof (VM only); hermetic guard test |
| `tests/w16.mutate.sh` | create | mutation check over all W-16 suites |
| `README.md` | modify | "Network exposure", options row, notes |
| `docs/w16-findings.md` | create | gate evidence |

**Tasks that change `snap/**` or `spike/**`: Tasks 1, 2, 4 and 5 (four of twelve).** On a PR, `pr-build-snap.yml` builds amd64 + arm64 on Launchpad and uploads both to `latest/edge/PR<N>` on **every push whose diff touches `snap/**`, `spike/**` or `.github/**`**. The plan pushes once, at the end (Task 11), and only on the controller's go; every later fix push that touches those paths costs one more build and upload. Tests-only pushes run only `lint-test.yml`; a README-only push runs no workflow at all (`lint-test.yml:7-17` `paths:` exclude `README.md`).

## 6. Heavy runs (under the lock)

Run each of these as `flock -w 3600 /tmp/claude-1000/chim-suites.lock <command>`:
- the whole CI-equivalent loop (Task 10 step 1): it builds the ezviz venv;
- **every** `bash tests/w16.mutate.sh` run: Task 1 Step 5, Task 2 Step 5, Task 3 Step 7, Task 4 Step 5, Task 5 Step 5, Task 6 Step 5 and Task 10 Step 2 (41 mutants at the end; from Task 3 on each run starts the real-go2rtc suite, four go2rtc processes, once per mutant it reaches);
- `bash tests/ezviz/serve-ezviz.test.sh` (Task 2 Step 4): it extracts and runs the snap's go2rtc;
- `snapcraft pack` (Task 10 step 3);
- every VM run (Task 10 steps 4–5).

Single unit suites (`python3 -m unittest …`, one `bash tests/<x>.test.sh`) run without the lock.

---

## Task 0: build worktree

- [ ] **Step 1: Create it from this plan branch** (it carries the spec and this plan):

```bash
cd <repo>
git fetch origin
git worktree add -b feat/w16-rtsp-login .worktrees/w16-build plan/w16-rtsp-login
cd <repo>/.worktrees/w16-build
git log --oneline -1 origin/main   # record it in the task report
```

- [ ] **Step 2: Baseline the suites this plan touches** (all must be green before any change):

```bash
python3 -m unittest discover -s tests -p 'test_go2rtc_config_gen.py' 2>&1 | tail -3
bash tests/go2rtc-run.test.sh
bash tests/configure-ezviz.test.sh
bash tests/w23-packaging.test.sh
```

Expected: `OK`, and each script exits 0. If any is red on a clean tree, stop and report it.

---

## Task 1: generator RTSP policy and the shared constants

**Files:**
- Create: `spike/bin/lib-rtsp.sh`
- Modify: `spike/bin/go2rtc-config-gen.py` (docstring `:20-75`, constants after `:100`, `main()` `:164-171`, the new step 6b between `:294` and `:296`, the write `:312-323`)
- Test: `tests/test_go2rtc_config_gen.py` (new helper `run_rtsp`, new class `TestRtspPolicy`)
- Create: `tests/w16.mutate.sh` (generator mutants)

**Interfaces:**
- Produces, `lib-rtsp.sh` (POSIX sh, sourced; no output at source time):
  - `RTSP_ACCESS_DEFAULT=auth`, `RTSP_USER=frigate`, `RTSP_PW_NAME=GO2RTC_RTSP_PASSWORD`
  - `rtsp_cred_dir` → prints `$SNAP_COMMON/credentials`
  - `rtsp_pw_usable FILE` → 0 iff `[ -f ] && [ -r ] && grep -q '[^[:space:]]'`
  - `rtsp_access_valid VALUE` → 0 iff `auth|loopback|open` (exact, case-sensitive)
- Produces, generator CLI: `go2rtc-config-gen.py <baseline.in> <config.yml> <SNAP> <output.yaml> [<ezviz cameras dir>] [--rtsp-access=auth|loopback|open] [--marker-dir=<dir>]`. Options may appear anywhere, each at most once. Unknown option, repeated option, bad mode, or a positional count other than 4 or 5 → `ERROR usage: …` on stderr, exit 2. Default mode `auth`; default marker dir = `os.path.dirname(output)`.
- Produces, files in the marker dir (one word + `\n`, mode 0600, temp + `os.replace`): `rtsp-credentials.source` ∈ `snap|operator|none`, `rtsp-listen.scope` ∈ `loopback|off|lan`.
- Produces, Python (module-level, importable by tests):
  - constants `DEFAULT_RTSP_ACCESS = "auth"`, `RTSP_ACCESS_MODES = ("auth", "loopback", "open")`, `SNAP_RTSP_USERNAME = "frigate"`, `SNAP_RTSP_PASSWORD_NAME = "GO2RTC_RTSP_PASSWORD"`, `SNAP_RTSP_PASSWORD_REF = "${GO2RTC_RTSP_PASSWORD}"`, `FORCED_RTSP_LOOPBACK_LISTEN = "127.0.0.1:8554"`, `DEFAULT_RTSP_LISTEN = ":8554"`
  - `parse_args(argv: list) -> tuple | None` → `(positional: list, mode: str, marker_dir: str | None)`
  - `cred_problems(username, password) -> list` → offending keys, `[]` when valid or when both are unset
  - `ref_keys(username, password) -> list` → keys whose value is a valid `${…}` reference (the N3 WARN)
  - `listen_scope(listen) -> str`
  - `apply_rtsp_policy(cfg: dict, operator_rtsp, mode: str) -> str` → the source word; mutates `cfg["rtsp"]`. `operator_rtsp` is `operator_g2r.get("rtsp")` (the operator's own section, before the merge), used only to decide whether the operator set `listen` (the loopback WARN fires only then, never for the baseline's own `:8554`)
  - `class QuotedStr(str)` and a `yaml.SafeDumper` subclass `_Dumper` that emits `QuotedStr` with `style='"'`

Validity (D7, SF3, nit 5, N3), per field, when the key is present with a non-`None` value:
invalid if not a `str`; if `value.strip() == ""`; if it fullmatches `FRIGATE_PLACEHOLDER_RE = re.compile(r"\{FRIGATE_[A-Za-z0-9_]+\}")`; if it equals `SNAP_RTSP_PASSWORD_REF`; if it fullmatches `EMPTY_DEFAULT_REF_RE = re.compile(r"\$\{[^}:]+:\s*\}")` (empty default). A key that is absent or `None` is "unset". Both unset → no operator credentials (`cred_problems` returns `[]` and the caller sees `has_op == False`). Exactly one unset → the pair is invalid, and the unset key is the one named (a username with no password names `rtsp.password`). `cred_problems` loops `for key, value in (("rtsp.username", username), ("rtsp.password", password)):` (mutant G1 anchors on that line).

Policy as step 6b: after the merge and step 6, **before step 7** (D7, D8, PD7; I1):
- `cfg["rtsp"]` not a dict, or its `listen` missing/`None` → WARN (normalise line) and `listen = DEFAULT_RTSP_LISTEN` (keeping a dict's other keys).
- `loopback`: `rtsp["listen"] = FORCED_RTSP_LOOPBACK_LISTEN` (WARN only when the operator's own section set a `listen` that differs); leave credentials as merged; source `none`.
- `auth`: valid operator pair (`if not problems and has_op:`) → keep, log `operator rtsp credentials in use`, source `operator` (plus the N3 WARN for `ref_keys`); invalid → WARN naming keys, set both to the snap credential, source `snap`; none → snap credential, source `snap`.
- `open`: valid → keep, `operator`; invalid → WARN (open form), then `for key in ("username", "password"): rtsp.pop(key, None)  # D7 open: drop invalid`, `none`; none → `none`.
- The scope is computed once, after the mode's changes, as `scope = listen_scope(rtsp.get("listen"))`.
- Snap credential = `username: SNAP_RTSP_USERNAME` (plain str), `password: QuotedStr(SNAP_RTSP_PASSWORD_REF)`.
- Scope from the **effective** `listen`: `""` → `off`; host part (`rsplit(":", 1)[0]`, brackets stripped) `localhost`, or an IP with `ipaddress.ip_address(h).is_loopback` → `loopback`; anything else (empty host, `0.0.0.0`, `::`, a LAN IP, a non-str) → `lan`.
- The write uses `yaml.dump(cfg, f, Dumper=_Dumper, default_flow_style=False, sort_keys=True)`; markers are written after the config write succeeds.

- [ ] **Step 1: Write the failing tests.** Append to `tests/test_go2rtc_config_gen.py`, before `if __name__`:

```python
def run_rtsp(config_text, mode=None, extra=()):
    """g2r.main() with --rtsp-access (when mode is given) and --marker-dir in the temp dir.
    Returns (rc, data, text, stderr, source, scope, marker_modes); data/text None when no output was written."""
    with tempfile.TemporaryDirectory() as d:
        base = Path(d, "go2rtc.yaml.in"); base.write_text(BASELINE)
        cfg = Path(d, "config.yml")
        if config_text is not None:
            cfg.write_text(config_text)
        out = Path(d, "go2rtc.yaml"); mk = Path(d, "markers"); mk.mkdir()
        argv = ["go2rtc-config-gen.py", str(base), str(cfg), SNAP, str(out), f"--marker-dir={mk}"]
        if mode is not None:
            argv.append(f"--rtsp-access={mode}")
        argv += list(extra)
        err = io.StringIO()
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stderr(err):
            rc = g2r.main()
        text = out.read_text() if out.exists() else None
        rd = lambda n: Path(mk, n).read_text() if Path(mk, n).exists() else None
        modes = {n: oct(Path(mk, n).stat().st_mode & 0o777) for n in ("rtsp-credentials.source", "rtsp-listen.scope") if Path(mk, n).exists()}
        if out.exists():
            modes["go2rtc.yaml"] = oct(out.stat().st_mode & 0o777)   # spec V1(h): the output is 0600 too
        return (rc, yaml.safe_load(text) if text else None, text, err.getvalue(),
                rd("rtsp-credentials.source"), rd("rtsp-listen.scope"), modes)

PW_LINE = '  password: "${GO2RTC_RTSP_PASSWORD}"'
OP = 'go2rtc:\n  rtsp:\n    username: %s\n    password: %s\n'


class TestRtspPolicy(unittest.TestCase):
    def test_a_no_operator_auth(self):                       # V1(a)
        rc, d, t, err, src, scope, modes = run_rtsp(None, "auth")
        self.assertEqual(rc, 0)
        self.assertEqual(d["rtsp"]["username"], "frigate")
        self.assertIn(PW_LINE, t.splitlines())
        self.assertIn("  username: frigate", t.splitlines())
        self.assertNotIn("GO2RTC_RTSP_USERNAME", t)
        self.assertEqual((src, scope), ("snap\n", "lan\n"))
        self.assertEqual(modes, {"rtsp-credentials.source": "0o600", "rtsp-listen.scope": "0o600", "go2rtc.yaml": "0o600"})

    def test_b_operator_literal_kept(self):                  # V1(b), V1(i)
        rc, d, t, err, src, *_ = run_rtsp(OP % ("op", "QZOPPASS1"), "auth")
        self.assertEqual((d["rtsp"]["username"], d["rtsp"]["password"]), ("op", "QZOPPASS1"))
        self.assertEqual(src, "operator\n")
        self.assertIn("go2rtc-config-gen: operator rtsp credentials in use", err)
        self.assertNotIn("QZOPPASS1", err)

    def test_c1_frigate_placeholder_password(self):          # V1(c1)
        rc, d, t, err, src, *_ = run_rtsp(OP % ("op", '"{FRIGATE_GO2RTC_RTSP_PASSWORD}"'), "auth")
        self.assertEqual(d["rtsp"]["username"], "frigate")
        self.assertIn(PW_LINE, t.splitlines())
        self.assertIn("credentials invalid (rtsp.password); using the snap credential", err)
        self.assertEqual(src, "snap\n")

    def test_c2_frigate_placeholder_username(self):          # V1(c2)
        rc, d, t, err, src, *_ = run_rtsp(OP % ('"{FRIGATE_RTSP_USER}"', "QZOPPASS2"), "auth")
        self.assertEqual(d["rtsp"]["username"], "frigate")
        self.assertIn("credentials invalid (rtsp.username); using the snap credential", err)
        self.assertNotIn("QZOPPASS2", err)

    def test_c3_missing_or_empty_password(self):             # V1(c3)
        for cfg in ('go2rtc:\n  rtsp:\n    username: op\n', OP % ("op", '""')):
            rc, d, t, err, src, *_ = run_rtsp(cfg, "auth")
            self.assertEqual((d["rtsp"]["username"], src), ("frigate", "snap\n"), cfg)
            self.assertIn("(rtsp.password)", err)

    def test_c4_invalid_in_open_removed(self):               # V1(c4)
        rc, d, t, err, src, *_ = run_rtsp(OP % ("op", '"{FRIGATE_GO2RTC_RTSP_PASSWORD}"'), "open")
        self.assertNotIn("username", d["rtsp"]); self.assertNotIn("password", d["rtsp"])
        self.assertIn("removed (rtsp.access=open: LAN RTSP is anonymous)", err)
        self.assertEqual(src, "none\n")

    def test_d_loopback_forces_listen(self):                 # V1(d)
        rc, d, t, err, src, scope, _ = run_rtsp('go2rtc:\n  rtsp:\n    listen: ":8554"\n', "loopback")
        self.assertEqual(d["rtsp"]["listen"], "127.0.0.1:8554")
        self.assertIn("rtsp.listen override ignored; forcing loopback 127.0.0.1:8554", err)
        self.assertEqual((src, scope), ("none\n", "loopback\n"))
        err = run_rtsp(None, "loopback")[3]                   # no operator listen: nothing to warn about
        self.assertNotIn("rtsp.listen override", err)

    def test_e_open_no_operator(self):                       # V1(e)
        rc, d, t, err, src, *_ = run_rtsp(None, "open")
        self.assertNotIn("username", d["rtsp"]); self.assertNotIn("password", d["rtsp"])
        self.assertEqual(src, "none\n")

    def test_f_bad_mode_and_options(self):                   # V1(f), PD2
        for extra in (["--rtsp-access=AUTH"], ["--rtsp-access=bogus"], ["--nope=1"],
                      ["--rtsp-access=auth", "--rtsp-access=open"]):
            rc, d, t, err, *_ = run_rtsp(None, None, extra)
            self.assertEqual((rc, d), (2, None), extra)
            # red before the change (M4): main's usage line does not name the options
            self.assertIn("[--rtsp-access=auth|loopback|open] [--marker-dir=<dir>]", err, extra)

    def test_g_no_option_is_auth(self):                      # V1(g)
        rc, d, t, err, src, *_ = run_rtsp(None, None)
        self.assertEqual((rc, d["rtsp"]["username"], src), (0, "frigate", "snap\n"))
        rc, out, _ = run_main(BASELINE, None)               # the 4-argument shape, no options at all
        self.assertEqual(out["rtsp"]["username"], "frigate")

    def test_h_no_secret_on_stderr(self):                    # V1(h)
        for mode in ("auth", "open", "loopback"):
            for pw in ("QZOPPASS3", '"   "', '"${QZREF:QZDEFAULT}"'):
                err = run_rtsp(OP % ("QZOPUSER", pw), mode)[3]
                for canary in ("QZOPPASS3", "QZOPUSER", "QZREF", "QZDEFAULT"):
                    self.assertNotIn(canary, err, (mode, pw))

    def test_j_scope_from_effective_listen(self):            # V1(j), U13: the hub's shape
        hub = 'go2rtc:\n  rtsp:\n    listen: "127.0.0.1:8554"\n'
        rc, d, t, err, src, scope, _ = run_rtsp(hub, "auth")
        self.assertEqual((scope, src, d["rtsp"]["username"]), ("loopback\n", "snap\n", "frigate"))
        self.assertIn(PW_LINE, t.splitlines())
        for cfg, want in ((None, "lan\n"), ('go2rtc:\n  rtsp:\n    listen: ":8554"\n', "lan\n"),
                          ('go2rtc:\n  rtsp:\n    listen: ""\n', "off\n"),
                          ('go2rtc:\n  rtsp:\n    listen: "192.0.2.5:8554"\n', "lan\n")):
            self.assertEqual(run_rtsp(cfg, "auth")[5], want, cfg)
        self.assertEqual(run_rtsp(None, "loopback")[5], "loopback\n")

    def test_scope_ipv6_and_names(self):                     # Review Focus 3
        for listen, want in (("[::]:8554", "lan"), ("[::1]:8554", "loopback"), ("localhost:8554", "loopback"),
                             ("127.8.9.1:8554", "loopback"), ("0.0.0.0:8554", "lan")):
            self.assertEqual(g2r.listen_scope(listen), want, listen)
        self.assertEqual(g2r.listen_scope(""), "off")
        self.assertEqual(g2r.listen_scope(8554), "lan")

    def test_k_operator_ref_kept_with_warn(self):            # V1(k), N3
        rc, d, t, err, src, *_ = run_rtsp(OP % ("op", '"${SOME_NAME}"'), "auth")
        self.assertEqual((d["rtsp"]["password"], src), ("${SOME_NAME}", "operator\n"))
        self.assertIn("operator go2rtc.rtsp rtsp.password is a ${...} reference", err)
        self.assertNotIn("SOME_NAME", err)

    def test_m_whitespace_and_defaults(self):                # V1(m), SF3, nit 5
        rc, d, t, err, src, *_ = run_rtsp(OP % ("op", '"   "'), "auth")
        self.assertEqual((d["rtsp"]["username"], src), ("frigate", "snap\n"))
        rc, d, t, err, src, *_ = run_rtsp(OP % ('"${X:}"', "QZOPPASS4"), "auth")
        self.assertEqual((d["rtsp"]["username"], src), ("frigate", "snap\n"))
        self.assertIn("(rtsp.username)", err)
        rc, d, t, err, src, *_ = run_rtsp(OP % ('"${X:secret}"', "QZOPPASS5"), "auth")
        self.assertEqual((d["rtsp"]["username"], src), ("${X:secret}", "operator\n"))
        self.assertIn("rtsp.username is a ${...} reference", err)

    def test_snap_ref_in_operator_field_is_invalid(self):
        rc, d, t, err, src, *_ = run_rtsp(OP % ("op", '"${GO2RTC_RTSP_PASSWORD}"'), "auth")
        self.assertEqual((d["rtsp"]["username"], src), ("frigate", "snap\n"))

    def test_rtsp_section_not_mapping_or_null_listen(self):  # Review Focus 1, PD7
        for cfg in ("go2rtc:\n  rtsp:\n", "go2rtc:\n  rtsp: x\n", "go2rtc:\n  rtsp:\n    listen:\n"):
            rc, d, t, err, src, scope, _ = run_rtsp(cfg, "auth")
            self.assertEqual((rc, d["rtsp"]["listen"], scope, src), (0, ":8554", "lan\n", "snap\n"), cfg)
            self.assertIn("go2rtc.rtsp is not a mapping, or has no listen; using listen :8554", err)
        # loopback mode with a non-mapping section: operator_rtsp is the string "x"; no traceback (plan review nit 18)
        rc, d, t, err, src, scope, _ = run_rtsp("go2rtc:\n  rtsp: x\n", "loopback")
        self.assertEqual((rc, d["rtsp"]["listen"], scope), (0, "127.0.0.1:8554", "loopback\n"))

    def test_unparseable_config_still_auth(self):            # Review Focus 4
        rc, d, t, err, src, scope, _ = run_rtsp("go2rtc: [unclosed\n", "auth")
        self.assertEqual((rc, d["rtsp"]["username"], src, scope), (0, "frigate", "snap\n", "lan\n"))

    def test_constants_match_lib_rtsp(self):                 # PD1
        lib = (REPO / "spike/bin/lib-rtsp.sh").read_text()
        val = lambda k: re.search(r"^%s=(\S+)" % k, lib, re.M).group(1)
        self.assertEqual(val("RTSP_ACCESS_DEFAULT"), g2r.DEFAULT_RTSP_ACCESS)
        self.assertEqual(val("RTSP_USER"), g2r.SNAP_RTSP_USERNAME)
        self.assertEqual(val("RTSP_PW_NAME"), g2r.SNAP_RTSP_PASSWORD_NAME)
        self.assertEqual(g2r.SNAP_RTSP_PASSWORD_REF, "${%s}" % g2r.SNAP_RTSP_PASSWORD_NAME)
```

`test_main_argument_counts`, `test_no_dir_arg_is_unchanged` and every other existing test stay as they are (V1(l)).

- [ ] **Step 2: Run, see them fail**

Run: `python3 -m unittest discover -s tests -p 'test_go2rtc_config_gen.py' 2>&1 | tail -5`
Expected: `FAILED (failures=2, errors=16)`: errors because `run_rtsp` gets exit 2 for the unknown `--marker-dir` option, `AttributeError: … listen_scope` and `FileNotFoundError … lib-rtsp.sh`; `test_f` fails on the usage line. The pre-existing tests still pass.

- [ ] **Step 3: Implement.** Create `spike/bin/lib-rtsp.sh`:

```sh
# W-16: the RTSP login model, shared by bin/go2rtc-run, the configure hook and bin/rtsp-credentials.
# Sourced (POSIX sh). The generator's DEFAULT_RTSP_ACCESS, SNAP_RTSP_USERNAME and SNAP_RTSP_PASSWORD_NAME
# must equal these (tests/test_go2rtc_config_gen.py compares the text). Decision 1: the default is auth.
RTSP_ACCESS_DEFAULT=auth
RTSP_USER=frigate
RTSP_PW_NAME=GO2RTC_RTSP_PASSWORD
rtsp_cred_dir() { printf '%s' "$SNAP_COMMON/credentials"; }
# D5 (SF3): usable = a regular, readable file with at least one non-whitespace character.
rtsp_pw_usable() { [ -f "$1" ] && [ -r "$1" ] && grep -q '[^[:space:]]' "$1"; }
rtsp_access_valid() { case "$1" in auth|loopback|open) return 0 ;; *) return 1 ;; esac; }
```

Then the generator. Apply exactly these hunks (`git apply`, from the build worktree root; they are against main's `spike/bin/go2rtc-config-gen.py`). The block header for step 6b must not contain `# --- 7.` or `# --- 5.` (serve-ezviz's 9m `sed` anchors), and the mutant anchors of Step 5 are lines of this code:

```diff
diff --git a/spike/bin/go2rtc-config-gen.py b/spike/bin/go2rtc-config-gen.py
index c2c2a86..a465ddf 100644
--- a/spike/bin/go2rtc-config-gen.py
+++ b/spike/bin/go2rtc-config-gen.py
@@ -18,8 +18,10 @@ produced RTSP 404s — go2rtc had never heard of those streams. This generator r
 upstream parity: config.yml's `go2rtc:` section now flows through to go2rtc.
 
 Invoked by bin/go2rtc-run on EVERY start with:
-    python3.11 go2rtc-config-gen.py <baseline.in> <config.yml> <SNAP> <output.yaml> \
-        [<ezviz cameras dir>]
+    python3.11 go2rtc-config-gen.py --rtsp-access=<mode> --marker-dir=<dir> \
+        <baseline.in> <config.yml> <SNAP> <output.yaml> [<ezviz cameras dir>]
+(options may appear anywhere; without --rtsp-access the mode is auth, without --marker-dir
+the markers go beside the output).
 
 MODEL (mirrors create_config.py's layering; divergences flagged DIVERGENCE below):
   1. Start from the snap BASELINE (config/go2rtc.yaml.in: loopback api listen,
@@ -45,6 +47,12 @@ MODEL (mirrors create_config.py's layering; divergences flagged DIVERGENCE below
   7. API (D20), unconditional: api.local_auth=false and api.base_path="" are always set,
      and /api/preload is appended to an operator api.allow_paths list that lacks it.
      Each change of an operator value logs a warning naming the key, never the value.
+  6b. RTSP policy (W-16, D7/D8; runs before 7). auth: a valid operator rtsp username +
+     password pair is kept, anything else is replaced by username frigate and the quoted
+     placeholder "${GO2RTC_RTSP_PASSWORD}" (go2rtc resolves it from $CREDENTIALS_DIRECTORY).
+     loopback: listen forced to 127.0.0.1:8554. open: valid operator pair kept, invalid dropped.
+     After the write, rtsp-credentials.source (snap|operator|none) and rtsp-listen.scope
+     (loopback|off|lan) go to the marker dir, one word each.
 
 Output is written under umask 077 (operator stream URLs may carry credentials) and its
 contents are NEVER printed (config.yml embeds a camera secret on operator hosts).
@@ -74,6 +82,7 @@ DIVERGENCES from create_config.py (deliberate, documented):
     trips.
 """
 
+import ipaddress
 import os
 import re
 import stat
@@ -99,6 +108,146 @@ STARTTIMEOUT_S = 30
 
 CAMERA_FILE_RE = re.compile(r"[a-z0-9_]{1,32}\.conf")
 
+# W-16 (D7, D8; plan PD1): must equal spike/bin/lib-rtsp.sh (a test compares the text).
+DEFAULT_RTSP_ACCESS = "auth"
+RTSP_ACCESS_MODES = ("auth", "loopback", "open")
+SNAP_RTSP_USERNAME = "frigate"
+SNAP_RTSP_PASSWORD_NAME = "GO2RTC_RTSP_PASSWORD"
+SNAP_RTSP_PASSWORD_REF = "${GO2RTC_RTSP_PASSWORD}"
+FORCED_RTSP_LOOPBACK_LISTEN = "127.0.0.1:8554"
+DEFAULT_RTSP_LISTEN = ":8554"
+FRIGATE_PLACEHOLDER_RE = re.compile(r"\{FRIGATE_[A-Za-z0-9_]+\}")
+EMPTY_DEFAULT_REF_RE = re.compile(r"\$\{[^}:]+:\s*\}")
+REF_RE = re.compile(r"\$\{[^}]+\}")
+
+
+class QuotedStr(str):
+    """A str the dumper always emits double-quoted (the ${...} placeholder)."""
+
+
+class _Dumper(yaml.SafeDumper):
+    pass
+
+
+_Dumper.add_representer(
+    QuotedStr, lambda d, v: d.represent_scalar("tag:yaml.org,2002:str", str(v), style='"'))
+
+
+def parse_args(argv):
+    """(positional, mode, marker_dir) or None on a usage error."""
+    pos, mode, marker = [], None, None
+    for a in argv:
+        if a.startswith("--rtsp-access="):
+            if mode is not None:
+                return None
+            mode = a[len("--rtsp-access="):]
+            if mode not in RTSP_ACCESS_MODES:
+                return None
+        elif a.startswith("--marker-dir="):
+            if marker is not None:
+                return None
+            marker = a[len("--marker-dir="):]
+        elif a.startswith("--"):
+            return None
+        else:
+            pos.append(a)
+    if len(pos) not in (4, 5):
+        return None
+    return pos, (mode or DEFAULT_RTSP_ACCESS), marker
+
+
+def _invalid(value):
+    if not isinstance(value, str):
+        return True
+    if value.strip() == "":
+        return True
+    if FRIGATE_PLACEHOLDER_RE.fullmatch(value):
+        return True
+    if value == SNAP_RTSP_PASSWORD_REF:
+        return True
+    if EMPTY_DEFAULT_REF_RE.fullmatch(value):
+        return True
+    return False
+
+
+def cred_problems(username, password):
+    """Offending keys; [] when valid or when both are unset (D7, SF3, nit 5)."""
+    if username is None and password is None:
+        return []
+    problems = []
+    for key, value in (("rtsp.username", username), ("rtsp.password", password)):
+        if value is None or _invalid(value):
+            problems.append(key)
+    return problems
+
+
+def ref_keys(username, password):
+    return [k for k, v in (("rtsp.username", username), ("rtsp.password", password))
+            if isinstance(v, str) and not _invalid(v) and REF_RE.search(v)]
+
+
+def listen_scope(listen):
+    if not isinstance(listen, str):
+        return "lan"
+    if listen == "":
+        return "off"
+    host = listen.rsplit(":", 1)[0].strip("[]")
+    if host == "localhost":
+        return "loopback"
+    try:
+        if ipaddress.ip_address(host).is_loopback:
+            return "loopback"
+    except ValueError:
+        pass
+    return "lan"
+
+
+def apply_rtsp_policy(cfg, operator_rtsp, mode):
+    """D7/D8/PD7 on cfg["rtsp"]; returns the source word. Never logs a value."""
+    rtsp = cfg.get("rtsp")
+    if not isinstance(rtsp, dict) or rtsp.get("listen") is None:
+        log("WARNING operator go2rtc.rtsp is not a mapping, or has no listen; using listen "
+            + DEFAULT_RTSP_LISTEN)
+        rtsp = dict(rtsp) if isinstance(rtsp, dict) else {}
+        rtsp["listen"] = DEFAULT_RTSP_LISTEN
+    cfg["rtsp"] = rtsp
+    if mode == "loopback":
+        op_listen = operator_rtsp.get("listen") if isinstance(operator_rtsp, dict) else None
+        if op_listen is not None and op_listen != FORCED_RTSP_LOOPBACK_LISTEN:
+            log("WARNING operator go2rtc.rtsp.listen override ignored; forcing loopback "
+                + FORCED_RTSP_LOOPBACK_LISTEN + " (rtsp.access=loopback)")
+        rtsp["listen"] = FORCED_RTSP_LOOPBACK_LISTEN
+        return "none"
+    username, password = rtsp.get("username"), rtsp.get("password")
+    problems = cred_problems(username, password)
+    has_op = not (username is None and password is None)
+    if not problems and has_op:
+        log("operator rtsp credentials in use")
+        refs = ref_keys(username, password)
+        if refs:
+            log("WARNING operator go2rtc.rtsp %s is a ${...} reference; go2rtc serves it "
+                "literally if it does not resolve" % ", ".join(refs))
+        return "operator"
+    if mode == "open":
+        if problems:
+            log("WARNING operator go2rtc.rtsp credentials invalid (%s); removed "
+                "(rtsp.access=open: LAN RTSP is anonymous)" % ", ".join(problems))
+            for key in ("username", "password"): rtsp.pop(key, None)  # D7 open: drop invalid
+        return "none"
+    if problems:
+        log("WARNING operator go2rtc.rtsp credentials invalid (%s); using the snap credential"
+            % ", ".join(problems))
+    rtsp["username"] = SNAP_RTSP_USERNAME
+    rtsp["password"] = QuotedStr(SNAP_RTSP_PASSWORD_REF)
+    return "snap"
+
+
+def write_marker(path, word):
+    tmp = path + ".tmp"
+    with open(tmp, "w") as f:
+        f.write(word + "\n")
+    os.replace(tmp, path)
+
 
 def resolve_ffmpeg_path(path: str, binary: str, snap: str) -> str:
     """Resolve Frigate's top-level `ffmpeg.path` (alias or absolute dir) to a binary path.
@@ -162,13 +311,16 @@ def list_camera_names(cameras_dir: str) -> list:
 
 
 def main() -> int:
-    if len(sys.argv) not in (5, 6):
+    parsed = parse_args(sys.argv[1:])
+    if parsed is None:
         log("ERROR usage: go2rtc-config-gen.py <baseline.in> <config.yml> <SNAP> <output.yaml> "
-            "[<ezviz cameras dir>]")
+            "[<ezviz cameras dir>] [--rtsp-access=auth|loopback|open] [--marker-dir=<dir>]")
         return 2
-
-    baseline_path, config_path, snap, output_path = sys.argv[1:5]
-    cameras_dir = sys.argv[5] if len(sys.argv) == 6 else None
+    pos, mode, marker_dir = parsed
+    baseline_path, config_path, snap, output_path = pos[:4]
+    cameras_dir = pos[4] if len(pos) == 5 else None
+    if marker_dir is None:
+        marker_dir = os.path.dirname(output_path)
 
     # --- 1. baseline (template) --------------------------------------------------------
     # Missing baseline is an INTERNAL error (packaging bug) -> non-zero so go2rtc-run trips.
@@ -293,6 +445,12 @@ def main() -> int:
             cfg["streams"] = streams
             cfg["preload"] = preload
 
+    # --- 6b. RTSP policy (W-16, D7/D8). It runs BEFORE step 7 on purpose: the serve-ezviz 9m
+    # mutation cuts step 7 up to the write, and the policy must survive that cut. ------------
+    source = apply_rtsp_policy(cfg, operator_g2r.get("rtsp"), mode)
+    rtsp = cfg["rtsp"]
+    scope = listen_scope(rtsp.get("listen"))
+
     # --- 7. force the API settings the re-arm relies on (D20), unconditional -----------
     api = cfg["api"]
     if api.get("local_auth") not in (None, False):
@@ -316,11 +474,17 @@ def main() -> int:
         # truncated config on the next read.
         tmp = output_path + ".tmp"
         with open(tmp, "w") as f:
-            yaml.safe_dump(cfg, f, default_flow_style=False, sort_keys=True)
+            yaml.dump(cfg, f, Dumper=_Dumper, default_flow_style=False, sort_keys=True)
         os.replace(tmp, output_path)
     except OSError as e:
         log("ERROR cannot write %s: %s" % (output_path, e.__class__.__name__))
         return 1
+    try:
+        write_marker(os.path.join(marker_dir, "rtsp-credentials.source"), source)
+        write_marker(os.path.join(marker_dir, "rtsp-listen.scope"), scope)
+    except OSError as e:
+        log("ERROR cannot write rtsp markers: %s" % e.__class__.__name__)
+        return 1
 
     log("wrote %s (%d stream(s), api loopback-sealed)"
         % (output_path, len(cfg.get("streams") or {})))
```

- [ ] **Step 4: Run, see them pass**

Run: `python3 -m unittest discover -s tests -p 'test_go2rtc_config_gen.py' 2>&1 | tail -3`
Expected: `OK` (all old and new tests).

- [ ] **Step 5: Create `tests/w16.mutate.sh`** with the generator mutants (Tasks 2–6 insert theirs before the final `exit "$bad"`, and add their suite names to the baseline `for s in …` loop):

```bash
#!/usr/bin/env bash
# w16.mutate.sh: mutation check for the W-16 suites. Each mutant breaks one decision in a scratch copy of the
# tree; the named suites, run in that copy, must go red. Not a *.test.sh: run by hand, by the executor and by
# reviewers.   bash tests/w16.mutate.sh   # exit 0 iff every mutant is killed
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
REPO=$PWD; M=$(mktemp -d); trap 'rm -rf "${M:?}"' EXIT
export W16_E2E_REQUIRED=1   # the real-go2rtc suite must run, never SKIP, under mutation
PATHS=(spike/bin spike/config spike/ezviz snap tests)
mkdir -p "$M/base"; (cd "$REPO" && cp -a --parents "${PATHS[@]}" "$M/base/")
bad=0
suite() { # suite DIR NAME: run one suite in DIR, exit status of the suite
  case "$2" in
    gen)   (cd "$1" && python3 -m unittest discover -s tests -p 'test_go2rtc_config_gen.py') ;;
    *)     (cd "$1" && bash "tests/$2.test.sh") ;;
  esac
}
for s in gen; do suite "$M/base" "$s" > "$M/out" 2>&1 || { echo "BASELINE RED: $s"; cat "$M/out"; exit 1; }; done
mutate() { # NAME FILE PERL-SUBSTITUTION SUITE...
  local name=$1 file=$2 sub=$3; shift 3
  local W="$M/w"; rm -rf "${W:?}"; cp -a "$M/base" "$W"
  perl -0pi -e "$sub" "$W/$file"
  if cmp -s "$M/base/$file" "$W/$file"; then echo "NOT APPLIED - $name"; bad=1; return; fi
  local s; for s in "$@"; do
    if ! suite "$W" "$s" > "$M/out" 2>&1; then echo "killed      - $name (by $s)"; return; fi
  done
  echo "SURVIVED    - $name"; bad=1
}
G=spike/bin/go2rtc-config-gen.py
mutate "G1 validity tests the username only"   $G 's/for key, value in \(\("rtsp\.username", username\), \("rtsp\.password", password\)\)/for key, value in (("rtsp.username", username),)/' gen
mutate "G2 placeholder unquoted"               $G 's/QuotedStr\(SNAP_RTSP_PASSWORD_REF\)/SNAP_RTSP_PASSWORD_REF/' gen
mutate "G3 loopback force dropped"             $G 's/rtsp\["listen"\] = FORCED_RTSP_LOOPBACK_LISTEN/pass/' gen
mutate "G4 FRIGATE placeholder accepted"       $G 's/FRIGATE_PLACEHOLDER_RE\.fullmatch\(value\)/False/' gen
mutate "G5 invalid kept in open"               $G 's/for key in \("username", "password"\): rtsp\.pop\(key, None\)  # D7 open: drop invalid/pass  # D7 open: drop invalid/' gen
mutate "G6 username through \${}"              $G 's/rtsp\["username"\] = SNAP_RTSP_USERNAME/rtsp["username"] = QuotedStr("\${GO2RTC_RTSP_USERNAME}")/' gen
mutate "G7 scope from the mode"                $G 's/scope = listen_scope\(rtsp\.get\("listen"\)\)/scope = "loopback" if mode == "loopback" else "lan"/' gen
mutate "G8 snap credential beats valid operator" $G 's/(if not problems and has_op:)/if False:/' gen
mutate "G9 whitespace password valid"          $G 's/value\.strip\(\) == ""/value == ""/' gen
mutate "G10 empty-default reference valid"     $G 's/EMPTY_DEFAULT_REF_RE\.fullmatch\(value\)/False/' gen
mutate "G11 default mode open"                 $G 's/DEFAULT_RTSP_ACCESS = "auth"/DEFAULT_RTSP_ACCESS = "open"/' gen
exit "$bad"
```

The perl patterns name the implementation's exact lines (the Interfaces block pins each anchor line: G1's loop, G5's `# D7 open: drop invalid` line, G7's `scope =` line, G8's `if not problems and has_op:`). When the implementation must spell a line differently, adjust the **pattern**, never weaken the mutant's meaning, and keep `NOT APPLIED` at zero.

Run: `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/w16.mutate.sh`
Expected: 11 lines `killed`, exit 0. A `SURVIVED` line means a missing test: add it to Step 1's class, then re-run.

- [ ] **Step 6: Commit**

```bash
git add spike/bin/lib-rtsp.sh spike/bin/go2rtc-config-gen.py tests/test_go2rtc_config_gen.py tests/w16.mutate.sh
git commit -m "feat(go2rtc): RTSP login policy in the config generator — snap credential, D7 precedence, scope/source markers (W-16 T1)"
```

---

## Task 2: `go2rtc-run`: credential bootstrap, fail closed, markers

**Files:**
- Modify: `spike/bin/go2rtc-run:1-22` (header comment, then the block between `umask 077` and the generator call; `:23-37` untouched)
- Test: `tests/go2rtc-run.test.sh`
- Modify (harness adaptation, plan rev 2): `tests/ezviz/serve-ezviz.test.sh:181` — its private `go2rtc-run` now sources `lib-wait.sh` and `lib-rtsp.sh`, so its `cp` line copies them too. Nothing else in that file changes; its `sed` anchor (`:188`) still matches because the generator options go **before** the positional arguments and the cameras-dir line still ends the command (U18).
- Modify: `tests/w16.mutate.sh` (R-mutants)

**Interfaces:**
- Consumes: `lib-wait.sh` `cfg_get`; `lib-rtsp.sh` (Task 1); generator options (Task 1).
- Produces: `$SNAP_COMMON/credentials/` (0700, **every mode**, PD3), `GO2RTC_RTSP_PASSWORD` (0600, `auth` only), `$SNAP_DATA/rtsp-access.applied` (one word), `CREDENTIALS_DIRECTORY` in go2rtc's environment, the D3 and D6 lines.

- [ ] **Step 1: Write the failing tests.** Apply this change to `tests/go2rtc-run.test.sh` (`git apply`). It adds the libraries and a `snapctl` stub to the stub tree, makes the python3.11 stub answer the password call and write the markers, moves the argv checks to the options-first shape (U18), and adds the cases a1–a8 (bootstrap, restart, scope/source notice, hand-written CRLF file, empty/whitespace file, a directory in the way, a failing password call) and m1–m4 (loopback, open, a bad value, unset). R9 is killed by a7's "nothing moved into it" and "no pw call" checks.

```diff
diff --git a/tests/go2rtc-run.test.sh b/tests/go2rtc-run.test.sh
index 9593567..ad840d7 100644
--- a/tests/go2rtc-run.test.sh
+++ b/tests/go2rtc-run.test.sh
@@ -1,7 +1,7 @@
 #!/usr/bin/env bash
 # bin/go2rtc-run against a stub $SNAP tree (no real snap, no real go2rtc): the generator gets the
 # cameras dir as its 5th argument, ezviz-rearm starts before go2rtc, its output lands in the go2rtc
-# log, and go2rtc is exec'd (same PID as the script). W-23 T14 (D19).
+# log, and go2rtc is exec'd (same PID as the script). W-23 T14 (D19). W-16 T2: credential bootstrap.
 # Run: bash tests/go2rtc-run.test.sh   (exit 0 = all checks ok)
 set -uo pipefail
 cd "$(dirname "$0")/.." || exit 1
@@ -10,11 +10,25 @@ fail=0; T=$(mktemp -d)
 trap 'rm -rf "$T"' EXIT
 check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
 
-S=$T/snap; D=$T/data
-mkdir -p "$S/usr/bin" "$S/bin" "$S/config" "$S/usr/local/go2rtc/bin" "$D/config"
+S=$T/snap; D=$T/data; C=$T/common
+mkdir -p "$S/usr/bin" "$S/bin" "$S/config" "$S/usr/local/go2rtc/bin" "$D/config" "$C" "$T/path"
+cp spike/bin/lib-wait.sh spike/bin/lib-rtsp.sh "$S/bin/"
 cat > "$S/usr/bin/python3.11" <<'STUB'
 #!/bin/sh
+# -I -c: go2rtc-run's password call; log it, print a fixed 32-char token without a newline.
+if [ "$1" = "-I" ] && [ "$2" = "-c" ]; then
+  echo pw >> "$SNAP_DATA/pw.calls"; [ -n "${STUB_PW_FAIL:-}" ] && exit 1
+  printf '%s' QZSTUBTOKEN0123456789abcdefghijk; exit 0
+fi
 printf '%s\n' "$#" "$@" > "$SNAP_DATA/gen.argv"
+for a in "$@"; do case "$a" in --marker-dir=*) md=${a#--marker-dir=} ;; esac; done
+if [ -n "${md:-}" ]; then echo "${STUB_SCOPE:-lan}" > "$md/rtsp-listen.scope"; echo "${STUB_SOURCE:-snap}" > "$md/rtsp-credentials.source"; fi
+exit 0
+STUB
+cat > "$T/path/snapctl" <<'STUB'
+#!/bin/sh
+[ "$*" = "get rtsp.access" ] && [ -n "${STUB_ACCESS:-}" ] && printf '%s\n' "$STUB_ACCESS"
+exit 0
 STUB
 cat > "$S/bin/ezviz-rearm" <<'STUB'
 #!/bin/sh
@@ -24,23 +38,91 @@ STUB
 cat > "$S/usr/local/go2rtc/bin/go2rtc" <<'STUB'
 #!/bin/sh
 echo "$$" > "$SNAP_DATA/go2rtc.pid"
+printf '%s' "${CREDENTIALS_DIRECTORY:-unset}" > "$SNAP_DATA/g2r.credsdir"
 # rearm is a background child: give it up to 2 s to have run (never, if it is started after this exec)
 for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do [ -f "$SNAP_DATA/rearm.marker" ] && break; sleep 0.1; done
 if [ -f "$SNAP_DATA/rearm.marker" ]; then echo yes > "$SNAP_DATA/rearm-before-go2rtc"; fi
 echo "GO2RTC-LINE"
 STUB
-chmod +x "$S/usr/bin/python3.11" "$S/bin/ezviz-rearm" "$S/usr/local/go2rtc/bin/go2rtc"
+chmod +x "$S/usr/bin/python3.11" "$S/bin/ezviz-rearm" "$S/usr/local/go2rtc/bin/go2rtc" "$T/path/snapctl"
 : > "$S/bin/go2rtc-config-gen.py"
 
-SNAP=$S SNAP_DATA=$D bash -c 'echo "$$" > "$SNAP_DATA/script.pid"; exec "$0"' "$RUN" > "$T/out" 2>&1
+PATH="$T/path:$PATH" SNAP=$S SNAP_DATA=$D SNAP_COMMON=$C bash -c 'echo "$$" > "$SNAP_DATA/script.pid"; exec "$0"' "$RUN" > "$T/out" 2>&1
 check "go2rtc-run exits 0" 0 $?
 sleep 0.5  # the tee processes drain asynchronously
 
-check "generator got script + 5 args" 6 "$(sed -n 1p "$D/gen.argv")"
-check "generator 5th arg is the cameras dir" "$D/ezviz/cameras" "$(sed -n 7p "$D/gen.argv")"
-check "generator 4th arg unchanged" "$D/go2rtc.yaml" "$(sed -n 6p "$D/gen.argv")"
+check "generator got script + 2 options + 5 args" 8 "$(sed -n 1p "$D/gen.argv")"
+check "generator option 1" "--rtsp-access=auth" "$(sed -n 3p "$D/gen.argv")"
+check "generator option 2" "--marker-dir=$D" "$(sed -n 4p "$D/gen.argv")"
+check "generator 5th arg is the cameras dir" "$D/ezviz/cameras" "$(sed -n 9p "$D/gen.argv")"
+check "generator 4th arg unchanged" "$D/go2rtc.yaml" "$(sed -n 8p "$D/gen.argv")"
 check "ezviz-rearm started before go2rtc exec" yes "$(cat "$D/rearm-before-go2rtc" 2>/dev/null || echo no)"
 check "rearm output in go2rtc-logs/current" 1 "$(grep -c '^REARM-LINE$' "$D/go2rtc-logs/current")"
 check "go2rtc output in go2rtc-logs/current" 1 "$(grep -c '^GO2RTC-LINE$' "$D/go2rtc-logs/current")"
 check "go2rtc is exec'd (same PID as the script)" "$(cat "$D/script.pid")" "$(cat "$D/go2rtc.pid")"
+
+# runcase NAME [VAR=value...]: one run with fresh $SNAP_DATA/$SNAP_COMMON under $T/NAME, unless KEEP=<name> reuses
+# that case's dirs. PRE (eval'd) seeds state; $D and $C are set for it. rc in $T/NAME.rc, output in $T/NAME.out.
+runcase() {
+  local n=$1; shift; local base=$T/${KEEP:-$n}; D=$base/data; C=$base/common
+  mkdir -p "$D/config" "$C"; rm -f "$D/go2rtc.pid" "$D/gen.argv" "$D/rtsp-access.applied" "$D/pw.calls"
+  [ -n "${PRE:-}" ] && eval "$PRE"
+  env PATH="$T/path:$PATH" SNAP="$S" SNAP_DATA="$D" SNAP_COMMON="$C" "$@" bash "$RUN" > "$T/$n.out" 2>&1; echo $? > "$T/$n.rc"
+  sleep 0.3
+}
+PWF() { printf '%s' "$C/credentials/GO2RTC_RTSP_PASSWORD"; }
+D3='^go2rtc-run: RTSP login now required for LAN clients; see .sudo frigate.rtsp-credentials.$'
+D6='^go2rtc-run: ERROR rtsp credentials unavailable; refusing to start$'
+RC() { cat "$T/$1.rc"; }
+NPW() { if [ -f "$D/pw.calls" ]; then wc -l < "$D/pw.calls"; else echo 0; fi; }
+EX() { [ -e "$1" ] && echo yes || echo no; }
+
+runcase a1
+check "a1: rc 0" 0 "$(RC a1)"
+check "a1: cred dir 700" 700 "$(stat -c %a "$C/credentials")"
+check "a1: password file 600" 600 "$(stat -c %a "$(PWF)")"
+check "a1: 32 bytes" 32 "$(wc -c < "$(PWF)")"
+check "a1: content = stub token" QZSTUBTOKEN0123456789abcdefghijk "$(cat "$(PWF)")"
+check "a1: D3 once" 1 "$(grep -c "$D3" "$T/a1.out")"
+check "a1: applied auth" auth "$(cat "$D/rtsp-access.applied")"
+check "a1: CREDENTIALS_DIRECTORY" "$C/credentials" "$(cat "$D/g2r.credsdir")"
+check "a1: secret not in output" 0 "$(grep -F -c -f "$(PWF)" "$T/a1.out")"
+PRE='cp "$(PWF)" "$T/a1.pw"' KEEP=a1 runcase a2
+check "a2: password unchanged" same "$(cmp -s "$(PWF)" "$T/a1.pw" && echo same || echo changed)"
+check "a2: D3 count 0" 0 "$(grep -c "$D3" "$T/a2.out")"
+check "a2: no pw call" 0 "$(NPW)"
+runcase a3 STUB_SCOPE=loopback
+check "a3: file created" yes "$(EX "$(PWF)")"; check "a3: D3 count 0" 0 "$(grep -c "$D3" "$T/a3.out")"
+runcase a4 STUB_SOURCE=operator
+check "a4: D3 count 0" 0 "$(grep -c "$D3" "$T/a4.out")"
+for v in 'QZHAND\n' 'QZHAND\r\n'; do
+  PRE="mkdir -p \"\$C/credentials\"; printf '$v' > \"\$(PWF)\"; cp \"\$(PWF)\" \"\$T/a5.want\"" runcase a5
+  check "a5 ($v): content unchanged" same "$(cmp -s "$(PWF)" "$T/a5.want" && echo same || echo changed)"
+  check "a5 ($v): no pw call" 0 "$(NPW)"; check "a5 ($v): D3 count 0" 0 "$(grep -c "$D3" "$T/a5.out")"
+done
+for v in '' '  \n'; do
+  PRE="mkdir -p \"\$C/credentials\"; printf '$v' > \"\$(PWF)\"" runcase a6
+  check "a6 ('$v'): regenerated" QZSTUBTOKEN0123456789abcdefghijk "$(cat "$(PWF)")"; check "a6 ('$v'): rc 0" 0 "$(RC a6)"
+done
+PRE='mkdir -p "$(PWF)"' runcase a7
+check "a7: rc 1" 1 "$(RC a7)"; check "a7: D6" 1 "$(grep -c "$D6" "$T/a7.out")"
+check "a7: no go2rtc.pid" no "$(EX "$D/go2rtc.pid")"; check "a7: no applied (N6)" no "$(EX "$D/rtsp-access.applied")"
+check "a7: still a directory" yes "$([ -d "$(PWF)" ] && echo yes || echo no)"
+check "a7: nothing moved into it" 0 "$(ls -A "$(PWF)" | wc -l)"; check "a7: no pw call" 0 "$(NPW)"
+runcase a8 STUB_PW_FAIL=1
+check "a8: rc 1" 1 "$(RC a8)"; check "a8: D6" 1 "$(grep -c "$D6" "$T/a8.out")"
+check "a8: no go2rtc.pid" no "$(EX "$D/go2rtc.pid")"; check "a8: no tmp" no "$(EX "$(PWF).tmp")"
+runcase m1 STUB_ACCESS=loopback
+check "m1: rc 0" 0 "$(RC m1)"; check "m1: cred dir 700 (SF4)" 700 "$(stat -c %a "$C/credentials")"
+check "m1: no password file" no "$(EX "$(PWF)")"; check "m1: applied" loopback "$(cat "$D/rtsp-access.applied")"
+check "m1: gen option" "--rtsp-access=loopback" "$(sed -n 3p "$D/gen.argv")"
+runcase m2 STUB_ACCESS=open
+check "m2: rc 0" 0 "$(RC m2)"; check "m2: cred dir 700 (SF4)" 700 "$(stat -c %a "$C/credentials")"
+check "m2: no password file" no "$(EX "$(PWF)")"; check "m2: applied" open "$(cat "$D/rtsp-access.applied")"
+check "m2: gen option" "--rtsp-access=open" "$(sed -n 3p "$D/gen.argv")"
+runcase m3 STUB_ACCESS=bogus
+check "m3: rc 1" 1 "$(RC m3)"; check "m3: message" 1 "$(grep -cF 'go2rtc-run: ERROR rtsp.access is not auth|loopback|open; refusing to start' "$T/m3.out")"
+check "m3: no go2rtc.pid" no "$(EX "$D/go2rtc.pid")"; check "m3: no gen.argv" no "$(EX "$D/gen.argv")"
+runcase m4
+check "m4: gen option auth" "--rtsp-access=auth" "$(sed -n 3p "$D/gen.argv")"
 exit "$fail"
```

- [ ] **Step 2: Run, see it fail**

Run: `bash tests/go2rtc-run.test.sh`
Expected: exit 1, 34 FAIL lines, among them `FAIL - generator got script + 2 options + 5 args [want 8 got 6]`.

- [ ] **Step 3: Implement.** Replace `go2rtc-run:15-22` with the block below (the header comment gains one paragraph on the credential model, D4–D6), and add `lib-wait.sh lib-rtsp.sh` to `tests/ezviz/serve-ezviz.test.sh:181`'s `cp` line:

```bash
set -e
umask 077  # defence in depth; the generator also sets 077 before writing
. "$SNAP/bin/lib-wait.sh"
. "$SNAP/bin/lib-rtsp.sh"
MODE=$(cfg_get rtsp.access "$RTSP_ACCESS_DEFAULT")
rtsp_access_valid "$MODE" || { echo "go2rtc-run: ERROR rtsp.access is not auth|loopback|open; refusing to start" >&2; exit 1; }
CRED_DIR=$(rtsp_cred_dir); PW_FILE="$CRED_DIR/$RTSP_PW_NAME"
cred_fail() { rm -f "$PW_FILE.tmp"; echo "go2rtc-run: ERROR rtsp credentials unavailable; refusing to start" >&2; exit 1; }
# W-16 PD3 (A6 SF4): created in every mode; its existence marks "a W-16 revision ran here" and survives a revert.
{ mkdir -p "$CRED_DIR" && chmod 0700 "$CRED_DIR"; } || cred_fail
NEW_PW=0
if [ "$MODE" = auth ]; then
    # D5: (re)generate only when missing, or a regular file that is unusable; a non-regular path is left alone.
    if [ ! -e "$PW_FILE" ] || { [ -f "$PW_FILE" ] && ! rtsp_pw_usable "$PW_FILE"; }; then
        { "$SNAP/usr/bin/python3.11" -I -c 'import secrets,sys; sys.stdout.write(secrets.token_urlsafe(24))' > "$PW_FILE.tmp" \
            && mv -f "$PW_FILE.tmp" "$PW_FILE"; } || cred_fail
        NEW_PW=1
    fi
    rtsp_pw_usable "$PW_FILE" || cred_fail   # D6: fail closed
fi
"$SNAP/usr/bin/python3.11" "$SNAP/bin/go2rtc-config-gen.py" \
    --rtsp-access="$MODE" --marker-dir="$SNAP_DATA" \
    "$SNAP/config/go2rtc.yaml.in" \
    "$SNAP_DATA/config/config.yml" \
    "$SNAP" \
    "$SNAP_DATA/go2rtc.yaml" \
    "$SNAP_DATA/ezviz/cameras"
SCOPE=""; SOURCE=""
read -r SCOPE < "$SNAP_DATA/rtsp-listen.scope" || true
read -r SOURCE < "$SNAP_DATA/rtsp-credentials.source" || true
if [ "$NEW_PW" = 1 ] && [ "$SCOPE" = lan ] && [ "$SOURCE" = snap ]; then
    echo "go2rtc-run: RTSP login now required for LAN clients; see 'sudo frigate.rtsp-credentials'"
fi
printf '%s\n' "$MODE" > "$SNAP_DATA/rtsp-access.applied"
export CREDENTIALS_DIRECTORY="$CRED_DIR"
```

Confinement: the block uses only `mkdir chmod mv rm grep`, bash builtins and the snap's python3.11, the same tools the existing wrappers already run under go2rtc's profile; Task 10's AppArmor scan (V11) is the runtime proof.

- [ ] **Step 4: Run, see it pass**

Run: `bash tests/go2rtc-run.test.sh`
Expected: 61 lines `ok`, exit 0.

- [ ] **Step 4b: serve-ezviz on the laptop (I1).** CI SKIPs this suite (no evidence snap there), so it is run here, on the laptop, where `~/.cache/frigate-m7c-evidence/amd64/frigate_0.18.2_amd64.snap` exists:

Run: `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash <repo>/.worktrees/w16-build/tests/ezviz/serve-ezviz.test.sh`
Expected: `serve-ezviz.test: 53 ok, 0 FAIL`, including `ok   - 9m: … [api_refused=1 armed=0 attempts=0]`. A SKIP here is a stop (report it): the suite exists to catch exactly I1. A 9m FAIL with `go2rtc-logs/current: No such file` means the RTSP policy has moved after step 7.

- [ ] **Step 5: Mutants.** Append to `tests/w16.mutate.sh` (and add `go2rtc-run` to the baseline loop):

```bash
R=spike/bin/go2rtc-run
mutate "R1 -s instead of the non-whitespace test" spike/bin/lib-rtsp.sh 's/grep -q \x27\[\^\[:space:\]\]\x27 "\$1"/[ -s "\$1" ]/' go2rtc-run gen
mutate "R2 no D6 check"                $R 's/    rtsp_pw_usable "\$PW_FILE" \|\| cred_fail   # D6: fail closed\n//' go2rtc-run
mutate "R3 regenerate on every start"  $R 's/if \[ ! -e "\$PW_FILE" \] \|\| \{ \[ -f "\$PW_FILE" \] && ! rtsp_pw_usable "\$PW_FILE"; \}; then/if true; then/' go2rtc-run
mutate "R4 credentials dir only in auth (SF4)" $R 's/\{ mkdir -p "\$CRED_DIR" && chmod 0700 "\$CRED_DIR"; \} \|\| cred_fail\n/[ "\$MODE" != auth ] || { mkdir -p "\$CRED_DIR" \&\& chmod 0700 "\$CRED_DIR"; } || cred_fail\n/' go2rtc-run
mutate "R5 notice ignores the scope"   $R 's/ && \[ "\$SCOPE" = lan \]//' go2rtc-run
mutate "R6 CREDENTIALS_DIRECTORY not exported" $R 's/export CREDENTIALS_DIRECTORY="\$CRED_DIR"\n//' go2rtc-run
mutate "R7 applied written before the D6 check" $R 's/(NEW_PW=0\n)/$1printf \x27%s\\n\x27 "\$MODE" > "\$SNAP_DATA\/rtsp-access.applied"\n/' go2rtc-run
mutate "R8 bad mode accepted"          $R 's/rtsp_access_valid "\$MODE" \|\|/true ||/' go2rtc-run
mutate "R9 directory overwritten"      $R 's/\{ \[ -f "\$PW_FILE" \] && ! rtsp_pw_usable "\$PW_FILE"; \}/! rtsp_pw_usable "\$PW_FILE"/' go2rtc-run
```

R9 is killed by a7's "nothing moved into it" and "no `pw.calls`" checks (reproduced by the plan review: without them it survives).

Run: `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/w16.mutate.sh`
Expected: 20 `killed`, exit 0.

- [ ] **Step 6: Commit**

```bash
git add spike/bin/go2rtc-run tests/go2rtc-run.test.sh tests/ezviz/serve-ezviz.test.sh tests/w16.mutate.sh
git commit -m "feat(go2rtc): generate the RTSP password at start, fail closed, export CREDENTIALS_DIRECTORY (W-16 T2)"
```

---

## Task 3: RTSP probe library and the real-go2rtc suite (PD4)

**Files:**
- Create: `tests/lib-rtsp-probe.sh`, `tests/lib-rtsp-probe.test.sh`
- Create: `tests/go2rtc-auth.test.sh`
- Modify: `tests/w16.mutate.sh`

**Interfaces:**
- Produces, `tests/lib-rtsp-probe.sh` (bash, sourced):
  - `rtsp_req METHOD HOST PORT PATH [TOKEN]` → prints the status code (`401`, `200`, `404`, …), `refused` (connection refused) or `noanswer` (timeout, closed without a status line). One request, ≤ 5 s. `TOKEN` (a base64 Basic token) reaches the timed child **through its environment, never its argv** (nit 15).
  - `rtsp_token_file USER FILE` → prints `base64(USER:<first line of FILE, surrounding whitespace and a trailing \r removed>)`; the value never touches argv (`printf` is a builtin).
  - `rtsp_lan_addr` → the IPv4 source address of the default route, printed only when it is not in `127.0.0.0/8`; else exit 1.
- Consumed by Tasks 6, 7, 8.

- [ ] **Step 1: Write the failing probe test** `tests/lib-rtsp-probe.test.sh`:

```bash
#!/usr/bin/env bash
# tests/lib-rtsp-probe.sh against a fake one-request-per-connection RTSP server on loopback, and a stub `ip`.
# Run: bash tests/lib-rtsp-probe.test.sh
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
. tests/lib-rtsp-probe.sh
fail=0; T=$(mktemp -d); SRV=""
trap '[ -n "$SRV" ] && kill "$SRV" 2>/dev/null; rm -rf "${T:?}"' EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
# The server answers "RTSP/1.0 <status in $T/status> X" and appends each request to $T/req.
python3 -I - "$T" <<'PY' &
import socket, sys, pathlib
t = pathlib.Path(sys.argv[1]); s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen(8)
(t / "port").write_text(str(s.getsockname()[1]))
while True:
    c, _ = s.accept(); data = b""
    while b"\r\n\r\n" not in data:
        chunk = c.recv(4096)
        if not chunk: break
        data += chunk
    with open(t / "req", "ab") as f: f.write(data)
    c.sendall(b"RTSP/1.0 %s X\r\nCSeq: 1\r\n\r\n" % (t / "status").read_text().strip().encode()); c.close()
PY
SRV=$!
for _ in $(seq 50); do [ -s "$T/port" ] && break; sleep 0.1; done
P=$(cat "$T/port")
echo 401 > "$T/status"; : > "$T/req"
check "anonymous DESCRIBE -> status" 401 "$(rtsp_req DESCRIBE 127.0.0.1 "$P" /test)"
check "no token -> no Authorization header" 0 "$(grep -c '^Authorization:' "$T/req")"
check "request line" 1 "$(grep -c "^DESCRIBE rtsp://127.0.0.1:$P/test RTSP/1.0"$'\r'"\$" "$T/req")"
echo 200 > "$T/status"; : > "$T/req"
check "token DESCRIBE -> status" 200 "$(rtsp_req DESCRIBE 127.0.0.1 "$P" /test QZTOK)"
check "token -> Authorization: Basic" 1 "$(grep -c "^Authorization: Basic QZTOK"$'\r'"\$" "$T/req")"
: > "$T/req"; rtsp_req ANNOUNCE 127.0.0.1 "$P" /test > /dev/null
check "ANNOUNCE carries Content-Length: 0" 1 "$(grep -c "^Content-Length: 0"$'\r'"\$" "$T/req")"
CLOSED=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')
check "closed port -> refused" refused "$(rtsp_req OPTIONS 127.0.0.1 "$CLOSED" /)"
printf 'QZPW\r\n' > "$T/pw1"; printf 'QZPW' > "$T/pw2"
check "token file with CRLF" "$(printf 'frigate:QZPW' | base64 -w0)" "$(rtsp_token_file frigate "$T/pw1")"
check "token file without newline" "$(printf 'frigate:QZPW' | base64 -w0)" "$(rtsp_token_file frigate "$T/pw2")"
mkdir -p "$T/ip1" "$T/ip2"
printf '#!/bin/sh\necho "1.1.1.1 dev lo src 127.0.0.1 uid 0"\n' > "$T/ip1/ip"
printf '#!/bin/sh\necho "1.1.1.1 via 192.0.2.1 dev eth0 src 192.0.2.7 uid 1000"\n' > "$T/ip2/ip"
chmod +x "$T/ip1/ip" "$T/ip2/ip"
out=$(PATH="$T/ip1:$PATH" rtsp_lan_addr); rc=$?
check "loopback source -> rc 1" 1 "$rc"; check "loopback source -> nothing printed" "" "$out"
check "LAN source printed" 192.0.2.7 "$(PATH="$T/ip2:$PATH" rtsp_lan_addr)"
exit "$fail"
```

- [ ] **Step 2: Run, see it fail** → `bash tests/lib-rtsp-probe.test.sh`: `tests/lib-rtsp-probe.sh: No such file`, exit 1.

- [ ] **Step 3: Implement** `tests/lib-rtsp-probe.sh`:

```bash
# W-16: raw RTSP probes for the test suites and the smoke harness (bash, sourced). Never prints a token, and never
# puts one on a child's argv: the request is built by an exported function inside `timeout`, from the environment.
_rtsp_req_child() {
  local hdr="" extra="" code=""
  exec 3<>"/dev/tcp/$RTSP_H/$RTSP_P" 2>/dev/null || exit 3
  [ -n "${RTSP_TOKEN:-}" ] && hdr="Authorization: Basic $RTSP_TOKEN"$'\r\n'
  [ "$RTSP_M" = ANNOUNCE ] && extra=$'Content-Type: application/sdp\r\nContent-Length: 0\r\n'
  printf '%s rtsp://%s:%s%s RTSP/1.0\r\nCSeq: 1\r\n%s%s\r\n' "$RTSP_M" "$RTSP_H" "$RTSP_P" "$RTSP_PATH" "$hdr" "$extra" >&3
  IFS=' ' read -r _ code _ <&3 || [ -n "$code" ] || exit 4
  printf '%s' "$code"
}
# rtsp_req METHOD HOST PORT PATH [TOKEN] -> status code | refused | noanswer
rtsp_req() {
  local out rc
  out=$(export -f _rtsp_req_child
        RTSP_M=$1 RTSP_H=$2 RTSP_P=$3 RTSP_PATH=$4 RTSP_TOKEN=${5:-} timeout 5 bash -c _rtsp_req_child 2>/dev/null)
  rc=$?
  case $rc in
    0) printf '%s' "${out:-noanswer}" ;;
    3) printf refused ;;
    *) printf noanswer ;;
  esac
}
# rtsp_token_file USER FILE -> base64 "USER:<password>"; the password goes through builtins and a pipe only.
rtsp_token_file() { local pw=""; read -r pw < "$2" || [ -n "$pw" ]; pw=${pw%$'\r'}; printf '%s:%s' "$1" "$pw" | base64 -w0; }
# rtsp_lan_addr -> this host's non-loopback IPv4 source address (default route); rc 1 when there is none.
rtsp_lan_addr() {
  local a; a=$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -1)
  case "$a" in ''|127.*) return 1 ;; esac
  printf '%s' "$a"
}
```

- [ ] **Step 4: Run, see it pass** → `bash tests/lib-rtsp-probe.test.sh`: every line `ok`, exit 0.

- [ ] **Step 5: Write the e2e suite** `tests/go2rtc-auth.test.sh`:

```bash
#!/usr/bin/env bash
# W-16 PD4: the REAL generator + the REAL pinned go2rtc v1.9.14, probed on loopback and on this machine's own
# non-loopback address. No snap and no ffmpeg: a correct login on an unknown stream answers 404 (auth passed), an
# anonymous non-loopback request 401. go2rtc comes from GO2RTC_BIN, or is fetched once by the URL and sha256 pinned in
# snap/snapcraft.yaml into ${XDG_CACHE_HOME:-~/.cache}/frigate-tests/. It SKIPs (exit 0) offline or off amd64, unless
# CI=true or W16_E2E_REQUIRED=1, which turn a SKIP into a FAIL. GEN overrides the generator (tests/w16.mutate.sh).
# Run: bash tests/go2rtc-auth.test.sh
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
. tests/lib-rtsp-probe.sh
fail=0; T=$(mktemp -d); PIDS=(); PID=""
cleanup() { local p; for p in "${PIDS[@]}"; do kill "$p" 2>/dev/null; done; rm -rf "${T:?}"; }
trap cleanup EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
atleast() { if [ "$3" -ge "$2" ] 2>/dev/null; then echo "ok   - $1"; else echo "FAIL - $1 [want >= $2 got $3]"; fail=1; fi; }
skip() { if [ "${CI:-}" = true ] || [ "${W16_E2E_REQUIRED:-}" = 1 ]; then echo "FAIL - $1"; exit 1; fi; echo "SKIP - go2rtc-auth.test: $1"; exit 0; }
GEN=${GEN:-$PWD/spike/bin/go2rtc-config-gen.py}
if [ -n "${GO2RTC_BIN:-}" ]; then G2R=$GO2RTC_BIN; else
  [ "$(uname -m)" = x86_64 ] || skip "not amd64"
  URL=$(grep -oE 'https://github.com/AlexxIT/go2rtc/releases/download/v[0-9.]+/go2rtc_linux_amd64' snap/snapcraft.yaml | head -1)
  SHA=$(grep -A1 -F "$URL" snap/snapcraft.yaml | grep -oE '[0-9a-f]{64}' | head -1)
  [ -n "$URL" ] && [ -n "$SHA" ] || { echo "FAIL - the go2rtc pin was not found in snap/snapcraft.yaml"; exit 1; }
  CACHE=${XDG_CACHE_HOME:-$HOME/.cache}/frigate-tests; G2R=$CACHE/go2rtc-$SHA
  if ! printf '%s  %s\n' "$SHA" "$G2R" | sha256sum -c - > /dev/null 2>&1; then
    { mkdir -p "$CACHE" && curl -fsSL -o "$T/g2r.dl" "$URL" \
      && printf '%s  %s\n' "$SHA" "$T/g2r.dl" | sha256sum -c - > /dev/null 2>&1 \
      && chmod 755 "$T/g2r.dl" && mv -f "$T/g2r.dl" "$G2R"; } || skip "go2rtc v1.9.14 unavailable (offline?)"
  fi
fi
LAN=$(rtsp_lan_addr) || skip "no non-loopback IPv4 address"
freeport() { python3 -c 'import socket; s=socket.socket(); s.bind(("",0)); print(s.getsockname()[1])'; }
# start NAME MODE LISTEN [CREDS]: generate (LISTEN may contain RP, the free RTSP port) and run go2rtc; sets RP, AP, PID.
# CREDS=0 starts go2rtc without CREDENTIALS_DIRECTORY.
start() {
  local n=$1 mode=$2 listen=$3 creds=${4:-1} d=$T/$1 wp i
  mkdir -p "$d/creds" "$d/snap/frigate/x1"; chmod 700 "$d/creds"
  RP=$(freeport); AP=$(freeport); wp=$(freeport)
  printf 'go2rtc:\n  rtsp:\n    listen: "%s"\n  webrtc:\n    listen: "127.0.0.1:%s"\n    candidates: []\n  srtp:\n    listen: ""\n' \
    "${listen//RP/$RP}" "$wp" > "$d/config.yml"
  python3 -I "$GEN" --rtsp-access="$mode" --marker-dir="$d" spike/config/go2rtc.yaml.in "$d/config.yml" \
    "$d/snap/frigate/x1" "$d/go2rtc.yaml" 2> "$d/gen.err" || { echo "FAIL - $n: generator failed"; fail=1; return 1; }
  sed -i "s/127\.0\.0\.1:1984/127.0.0.1:$AP/" "$d/go2rtc.yaml"   # test-only: the API on a free loopback port
  python3 -c 'import secrets,sys; sys.stdout.write(secrets.token_urlsafe(24))' > "$d/creds/GO2RTC_RTSP_PASSWORD"
  printf frigate > "$d/creds/GO2RTC_RTSP_USERNAME"   # unused by a correct generator; lets mutant E-G6 mangle output (V14)
  if [ "$creds" = 1 ]; then CREDENTIALS_DIRECTORY=$d/creds "$G2R" -config "$d/go2rtc.yaml" > "$d/log" 2>&1 &
  else env -u CREDENTIALS_DIRECTORY -u GO2RTC_RTSP_PASSWORD "$G2R" -config "$d/go2rtc.yaml" > "$d/log" 2>&1 &
  fi
  PID=$!; PIDS+=("$PID")
  for i in $(seq 50); do ss -tln | grep -q ":$RP " && return 0; sleep 0.2; done
  echo "FAIL - $n: go2rtc did not listen on its RTSP port"; fail=1; return 1
}
stop() { kill "$PID" 2>/dev/null; wait "$PID" 2>/dev/null; }
b64() { printf '%s' "$1" | base64 -w0; }
# shellcheck disable=SC2016  # the literal ${GO2RTC_RTSP_PASSWORD} is the point
LITERAL='frigate:${GO2RTC_RTSP_PASSWORD}'
if start auth auth ":RP"; then
  PWF=$T/auth/creds/GO2RTC_RTSP_PASSWORD; LOG=$T/auth/log
  check "E1 (V3) anonymous LAN DESCRIBE -> 401" 401 "$(rtsp_req DESCRIBE "$LAN" "$RP" /test)"
  check "E2 (V7) anonymous LAN ANNOUNCE -> 401" 401 "$(rtsp_req ANNOUNCE "$LAN" "$RP" /test)"
  check "E3 (V4) right login, unknown stream -> 404 (auth passed)" 404 "$(rtsp_req DESCRIBE "$LAN" "$RP" /qznosuch "$(rtsp_token_file frigate "$PWF")")"
  check "E4 (V4b) literal placeholder password -> 401" 401 "$(rtsp_req DESCRIBE "$LAN" "$RP" /qznosuch "$(b64 "$LITERAL")")"
  check "E5 (V5) wrong password -> 401" 401 "$(rtsp_req DESCRIBE "$LAN" "$RP" /qznosuch "$(b64 frigate:QZWRONG)")"
  sleep 0.5
  atleast "E5 (V5) failed authentication logged" 1 "$(grep -c 'failed authentication' "$LOG")"
  check "E5 (V5) password never in go2rtc's log" 0 "$(grep -F -c -f "$PWF" "$LOG")"
  check "E6 loopback anonymous, unknown stream -> 404 (exempt)" 404 "$(rtsp_req DESCRIBE 127.0.0.1 "$RP" /qznosuch)"
  STREAMS=$(curl -s --max-time 5 "http://127.0.0.1:$AP/api/streams")
  atleast "E7 (V14) /api/streams names the exec path /snap/frigate/" 1 "$(printf '%s' "$STREAMS" | grep -oF '/snap/frigate/' | wc -l)"
  check "E7 (V14) /api/streams not mangled" 0 "$(printf '%s' "$STREAMS" | grep -oF '/snap/***/' | wc -l)"
  check "E7 (V14) go2rtc's log not mangled" 0 "$(grep -oF '/snap/***/' "$LOG" | wc -l)"
  CONF=$(curl -s --max-time 5 "http://127.0.0.1:$AP/api/config")
  check "E8 (V9) /api/config has the placeholder line (positive control)" 1 "$(printf '%s\n' "$CONF" | grep -cxF '  password: "${GO2RTC_RTSP_PASSWORD}"')"
  check "E8 (V9) password not in /api/config" 0 "$(printf '%s\n' "$CONF" | grep -F -c -f "$PWF")"
  check "E8 (V9) password not in go2rtc.yaml" 0 "$(grep -F -c -f "$PWF" "$T/auth/go2rtc.yaml")"
  stop
fi
if start nocreds auth ":RP" 0; then
  check "E9 without CREDENTIALS_DIRECTORY the real password fails" 401 "$(rtsp_req DESCRIBE "$LAN" "$RP" /qznosuch "$(rtsp_token_file frigate "$T/nocreds/creds/GO2RTC_RTSP_PASSWORD")")"
  check "E9 ... and the public placeholder string logs in (why the export matters)" 404 "$(rtsp_req DESCRIBE "$LAN" "$RP" /qznosuch "$(b64 "$LITERAL")")"
  stop
fi
if start open open ":RP"; then
  check "E10 open: anonymous LAN, unknown stream -> 404" 404 "$(rtsp_req DESCRIBE "$LAN" "$RP" /qznosuch)"
  stop
fi
if start hub auth "127.0.0.1:RP"; then   # W-15: Home Assistant on the hub reads the restream over loopback
  check "E11 hub shape: loopback anonymous -> 404 (no login for HA on the same host)" 404 "$(rtsp_req DESCRIBE 127.0.0.1 "$RP" /qznosuch)"
  check "E11 hub shape: the LAN address is refused" refused "$(rtsp_req OPTIONS "$LAN" "$RP" /)"
  check "E11 hub shape: scope marker" loopback "$(cat "$T/hub/rtsp-listen.scope")"
  check "E11 hub shape: source marker" snap "$(cat "$T/hub/rtsp-credentials.source")"
  stop
fi
exit "$fail"
```

E7 is the first run of the spec's **[UNVERIFIED]** V14 field: if the unmutated tree gives a `/snap/frigate/` count of 0, stop and report it (record the body's top-level keys, names only); do not weaken the check. E1 probes `/test`, a configured exec stream, deliberately: an implementation that skipped auth would start the producer and answer `404` or `noanswer`, never `401`.

- [ ] **Step 6: Run the e2e red, then green.** Red: copy the generator to a new `mktemp -d`, delete its snap-credential assignment lines there, and run `GEN=<that copy> bash tests/go2rtc-auth.test.sh`. Expected: exit 1 with `FAIL - E1 (V3) anonymous LAN DESCRIBE -> 401 [want 401 got 404]` (or `got noanswer`: without ffmpeg the exec producer cannot start). Green: `bash tests/go2rtc-auth.test.sh` → every line `ok`, exit 0, and no SKIP line on the laptop (if it SKIPs, fix the cause).

- [ ] **Step 7: Mutants.** Add `lib-rtsp-probe` and `go2rtc-auth` to the baseline loop and append:

```bash
P=tests/lib-rtsp-probe.sh
mutate "P1 probe drops the token"            $P 's/hdr="Authorization: Basic/hdr="X-Ignored: Basic/' lib-rtsp-probe
mutate "P2 loopback accepted as LAN address" $P 's/\x27\x27\|127\.\*\) return 1/\x27\x27) return 1/' lib-rtsp-probe
mutate "P3 refused reported as noanswer"     $P 's/3\) printf refused/3) printf noanswer/' lib-rtsp-probe
mutate "E-G6 username through \${} (V14)"    $G 's/rtsp\["username"\] = SNAP_RTSP_USERNAME/rtsp["username"] = QuotedStr("\${GO2RTC_RTSP_USERNAME}")/' go2rtc-auth
mutate "E-G12 no snap password written"      $G 's/rtsp\["password"\] = QuotedStr\(SNAP_RTSP_PASSWORD_REF\)/pass/' go2rtc-auth
```

E-G6 must be killed by **E7** (the username file resolves to `frigate`, go2rtc redacts every `frigate` substring, `/snap/frigate/` becomes `/snap/***/`): read the mutant run's output and record the E7 FAIL lines in the task report. That is the spec's V14 mutation requirement.

Run: `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/w16.mutate.sh`
Expected: 25 `killed`, exit 0.

- [ ] **Step 8: Commit**

```bash
git add tests/lib-rtsp-probe.sh tests/lib-rtsp-probe.test.sh tests/go2rtc-auth.test.sh tests/w16.mutate.sh
git commit -m "test(go2rtc): RTSP probe library and a real go2rtc v1.9.14 login suite — LAN 401, loopback exempt, no mangling (W-16 T3)"
```

---

## Task 4: configure hook: validation and the D9 restart

**Files:**
- Modify: `snap/hooks/configure` (after `:39`; after `:47`)
- Create: `tests/configure-rtsp.test.sh`
- Modify (harness adaptation, plan rev 2): `tests/configure-ezviz.test.sh:25` (`run()`) — its stub `$SNAP` gains `bin/lib-rtsp.sh`, because the hook now sources it and dash stops on a missing `.` file (rc 2). Nothing else in that file changes; its `snapctl` stub has no `services` arm, so the D9 branch stays silent there.
- Modify: `tests/w16.mutate.sh`

**Interfaces:**
- Consumes: `lib-rtsp.sh`; `$SNAP_DATA/rtsp-access.applied` (Task 2).

- [ ] **Step 1: Write the failing test** `tests/configure-rtsp.test.sh`:

```bash
#!/usr/bin/env bash
# Hermetic test of W-16's snap/hooks/configure additions: rtsp.access validation and the D9 go2rtc restart.
# Stub snapctl on PATH; the ezviz unlatch's python3.12 is a no-op stub. Run: bash tests/configure-rtsp.test.sh
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
FAILS=0; SB=$(mktemp -d); trap 'rm -rf "${SB:?}"' EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; FAILS=$((FAILS+1)); fi; }
mkdir -p "$SB/bin"
cat > "$SB/bin/snapctl" <<'EOF'
#!/bin/sh
echo "$*" >> "$CFG_LOG"
case "$*" in
  "get rtsp.access") [ -n "${CFG_ACCESS+x}" ] && printf '%s\n' "$CFG_ACCESS"; exit 0 ;;
  "get ports.https") [ -n "${CFG_PORTS:-}" ] && echo "$CFG_PORTS"; exit 0 ;;
  "services frigate.go2rtc") printf 'Service  Startup  Current  Notes\nfrigate.go2rtc  enabled  %s  -\n' "${CFG_G2R_STATE:-inactive}" ;;
  get\ *) exit 0 ;;
esac
EOF
chmod +x "$SB/bin/snapctl"
run() {  # run NAME [VAR=value...]; APPLIED=<word> (caller env) pre-seeds $SNAP_DATA/rtsp-access.applied
  local n=$1; shift; local c=$SB/$n
  mkdir -p "$c/snap/bin" "$c/snap/opt/ezviz-py/bin" "$c/data" "$c/common"
  cp spike/bin/lib-rtsp.sh "$c/snap/bin/"
  printf '#!/bin/sh\nexit 0\n' > "$c/snap/opt/ezviz-py/bin/python3.12"; chmod +x "$c/snap/opt/ezviz-py/bin/python3.12"
  [ -n "${APPLIED:-}" ] && printf '%s\n' "$APPLIED" > "$c/data/rtsp-access.applied"
  : > "$c/log"
  env PATH="$SB/bin:$PATH" SNAP="$c/snap" SNAP_DATA="$c/data" SNAP_COMMON="$c/common" CFG_LOG="$c/log" "$@" \
    sh snap/hooks/configure > "$c/out" 2>&1; echo $? > "$c/rc"
}
rc() { cat "$SB/$1/rc"; }
R() { grep -c '^restart frigate.go2rtc$' "$SB/$1/log"; }
NG() { grep -c '^restart frigate.nginx frigate.certsync$' "$SB/$1/log"; }
MSG='^configure: rtsp.access must be auth|loopback|open$'
run bogus CFG_ACCESS=bogus
check "bogus: rc 1" 1 "$(rc bogus)"; check "bogus: message" 1 "$(grep -c "$MSG" "$SB/bogus/out")"; check "bogus: no go2rtc restart" 0 "$(R bogus)"
run upper CFG_ACCESS=AUTH;   check "AUTH refused (Review Focus 5)" 1 "$(rc upper)"
run space "CFG_ACCESS= auth"; check "' auth' refused (Review Focus 5)" 1 "$(rc space)"
APPLIED=auth run same CFG_ACCESS=auth
check "same: rc 0" 0 "$(rc same)"; check "same: no go2rtc restart" 0 "$(R same)"; check "same: nginx+certsync restart kept" 1 "$(NG same)"
APPLIED=auth run unset;            check "unset = auth (nit 1): no restart" 0 "$(R unset)"; check "unset: rc 0" 0 "$(rc unset)"
APPLIED=auth run change CFG_ACCESS=loopback; check "auth -> loopback: one restart" 1 "$(R change)"
APPLIED=open run unsetopen;        check "open -> unset (auth): one restart" 1 "$(R unsetopen)"
run firstactive CFG_G2R_STATE=active; check "never applied, go2rtc active: one restart" 1 "$(R firstactive)"
run install;                       check "never applied, go2rtc inactive (install): no restart" 0 "$(R install)"; check "install: rc 0" 0 "$(rc install)"
run ports CFG_PORTS=5000;          check "existing checks unaffected: ports.https=5000 refused" 1 "$(rc ports)"
[ "$FAILS" = 0 ] && echo "configure-rtsp.test: all ok" || echo "configure-rtsp.test: FAILURES"
exit "$FAILS"
```

- [ ] **Step 2: Run, see it fail**

Run: `bash tests/configure-rtsp.test.sh`
Expected: exit non-zero; `bogus`, `AUTH`, `' auth'`, `auth -> loopback`, `open -> unset`, `never applied, go2rtc active` FAIL.

- [ ] **Step 3: Implement.** After `:39` (the disk-floor block):

```sh
# W-16 D8: rtsp.access = auth|loopback|open; unset means the shipped default (lib-rtsp.sh, decision 1: auth).
. "$SNAP/bin/lib-rtsp.sh"
R=$(snapctl get rtsp.access) || R=""
[ -z "$R" ] || rtsp_access_valid "$R" || fail "rtsp.access must be auth|loopback|open"
```

After `:47`:

```sh
# W-16 D9: restart go2rtc only when the effective rtsp.access differs from the mode it last applied (a restart drops
# every camera feed for a few seconds), or when it never recorded one but is running (first set after the refresh).
# On install/refresh this branch can race go2rtc's own first start and restart it once more: harmless (the password
# already exists, so no second D3 line).
A=""; if [ -r "$SNAP_DATA/rtsp-access.applied" ]; then read -r A < "$SNAP_DATA/rtsp-access.applied" || true; fi
if [ -n "$A" ]; then
    [ "${R:-$RTSP_ACCESS_DEFAULT}" = "$A" ] || snapctl restart frigate.go2rtc 2>/dev/null || true
elif snapctl services frigate.go2rtc 2>/dev/null | grep -q ' active'; then
    snapctl restart frigate.go2rtc 2>/dev/null || true
fi
```

The header comment's "restart … nginx and certsync" sentence gains "and go2rtc when rtsp.access changed (W-16 D9)". In `tests/configure-ezviz.test.sh`'s `run()`, after its `mkdir -p` line: `mkdir -p "$c/snap/bin"; cp "$REPO/spike/bin/lib-rtsp.sh" "$c/snap/bin/"`.

`snapctl services` inside a hook is **[UNVERIFIED]** here; V8 (Task 7) exercises the changed-mode branch on a real snap, and Task 10 Step 4 records whether the never-applied branch fired on install (journal: a second go2rtc start within seconds of the first).

- [ ] **Step 4: Run, see it pass**

Run: `bash tests/configure-rtsp.test.sh && bash tests/configure-ezviz.test.sh`
Expected: both exit 0.

- [ ] **Step 5: Mutants** (add `configure-rtsp` to the baseline loop):

```bash
H=snap/hooks/configure
mutate "H1 restart on every set"     $H 's/\[ "\$\{R:-\$RTSP_ACCESS_DEFAULT\}" = "\$A" \] \|\| snapctl/snapctl/' configure-rtsp
mutate "H2 never restart on change"  $H 's/\[ "\$\{R:-\$RTSP_ACCESS_DEFAULT\}" = "\$A" \] \|\| snapctl restart frigate\.go2rtc/: || true/' configure-rtsp
mutate "H3 no validation"            $H 's/\|\| rtsp_access_valid "\$R" \|\| fail/|| true || fail/' configure-rtsp
mutate "H4 unset compared as open"   $H 's/\$\{R:-\$RTSP_ACCESS_DEFAULT\}/\${R:-open}/' configure-rtsp
mutate "H5 no first-start restart"   $H 's/elif snapctl services/elif false \&\& snapctl services/' configure-rtsp
```

(H4's replacement escapes `$`: unescaped, perl reads `${R:-open}` as a dereference, refuses to compile and the mutant reports NOT APPLIED — found by the plan review.)

Run: `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/w16.mutate.sh` → 30 `killed`, exit 0.

- [ ] **Step 6: Commit**

```bash
git add snap/hooks/configure tests/configure-rtsp.test.sh tests/configure-ezviz.test.sh tests/w16.mutate.sh
git commit -m "feat(snap): rtsp.access option — validate, restart go2rtc only when the mode changes (W-16 T4)"
```

---

## Task 5: `frigate.rtsp-credentials`

**Files:**
- Create: `spike/bin/rtsp-credentials` (bash, mode 0755)
- Modify: `snap/snapcraft.yaml` (apps: after the `ezviz-check` block, `:186-188`)
- Create: `tests/rtsp-credentials.test.sh`
- Modify: `tests/w16.mutate.sh`

**Interfaces:**
- Consumes: `lib-rtsp.sh`; markers (Tasks 1, 2); the password file.
- Produces: the D10 output below (F4, nit 6). No test seam in shipped code (M3, W-23's C15 rule): the root check is `id -u`, and the test puts a stub `id` first on PATH.

| State | stdout | stderr | rc |
|---|---|---|---|
| non-root | — | `run with sudo` | 1 |
| either marker missing | — | `go2rtc has not started on this revision` | 1 |
| scope `loopback` | `RTSP is bound to loopback; no LAN credential needed` | — | 0 |
| scope `off` | `RTSP listener is off` | — | 0 |
| scope `lan`, source `operator` | `RTSP login: the operator's credentials in config.yml (go2rtc.rtsp) are in use` | — | 0 |
| scope `lan`, source `none` | `no RTSP credential is in use; LAN clients connect without a login (rtsp.access=open)` | — | 0 |
| scope `lan`, source `snap`, usable file | `username: frigate` / `password: <value>` / `ha-template: rtsp://frigate:<value>@<frigate-host>:8554/{{ live.streams.values() \| first }}` | — | 0 |
| scope `lan`, source `snap`, unusable file | — | `the RTSP password file is missing or unusable; restart go2rtc` | 1 |
| any other marker value | — | `unexpected marker value; restart go2rtc` | 1 |

- [ ] **Step 1: Write the failing test** `tests/rtsp-credentials.test.sh`:

```bash
#!/usr/bin/env bash
# bin/rtsp-credentials against stub $SNAP/$SNAP_DATA/$SNAP_COMMON trees (W-16 D10), plus the app's snapcraft block.
# Run: bash tests/rtsp-credentials.test.sh
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
fail=0; T=$(mktemp -d); trap 'rm -rf "${T:?}"' EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
mkdir -p "$T/snap/bin" "$T/idbin"; cp spike/bin/lib-rtsp.sh "$T/snap/bin/"
printf '#!/bin/sh\n[ "$1" = -u ] && { echo "${STUB_UID:-0}"; exit 0; }\nexec /usr/bin/id "$@"\n' > "$T/idbin/id"; chmod +x "$T/idbin/id"
# case_ NAME SCOPE SOURCE PW [UID]: markers ("-" = no file), password file content ("-" = none, "DIR" = a directory)
case_() {
  local n=$1 d=$T/$1; mkdir -p "$d/data" "$d/common/credentials"
  [ "$2" = - ] || echo "$2" > "$d/data/rtsp-listen.scope"; [ "$3" = - ] || echo "$3" > "$d/data/rtsp-credentials.source"
  case "$4" in -) ;; DIR) mkdir "$d/common/credentials/GO2RTC_RTSP_PASSWORD" ;; *) printf '%b' "$4" > "$d/common/credentials/GO2RTC_RTSP_PASSWORD" ;; esac
  PATH="$T/idbin:$PATH" SNAP=$T/snap SNAP_DATA=$d/data SNAP_COMMON=$d/common STUB_UID=${5:-0} bash spike/bin/rtsp-credentials > "$d/out" 2> "$d/err"; echo $? > "$d/rc"
}
O() { cat "$T/$1/out"; }; E() { cat "$T/$1/err"; }; RC() { cat "$T/$1/rc"; }
case_ nonroot lan snap 'QZPW' 1000
check "non-root: rc 1" 1 "$(RC nonroot)"; check "non-root: stdout empty" 0 "$(wc -c < "$T/nonroot/out")"; check "non-root: says sudo" "run with sudo" "$(E nonroot)"
case_ nomark - snap 'QZPW'; check "no scope marker: rc 1" 1 "$(RC nomark)"; check "no marker: message" "go2rtc has not started on this revision" "$(E nomark)"
case_ nosrc lan - 'QZPW';   check "no source marker: rc 1" 1 "$(RC nosrc)"
case_ loop loopback snap 'QZPW'; check "loopback line" "RTSP is bound to loopback; no LAN credential needed" "$(O loop)"; check "loopback: rc 0" 0 "$(RC loop)"
case_ loopop loopback operator -; check "loopback wins over operator (scope first)" "RTSP is bound to loopback; no LAN credential needed" "$(O loopop)"
case_ off off none -;       check "off line" "RTSP listener is off" "$(O off)"
case_ op lan operator -;    check "operator line" "RTSP login: the operator's credentials in config.yml (go2rtc.rtsp) are in use" "$(O op)"
case_ none lan none -;      check "none line" "no RTSP credential is in use; LAN clients connect without a login (rtsp.access=open)" "$(O none)"
case_ snap lan snap 'QZPWTOKEN'
check "snap: 3 lines" 3 "$(O snap | wc -l)"
check "snap: line 1" "username: frigate" "$(O snap | sed -n 1p)"
check "snap: line 2" "password: QZPWTOKEN" "$(O snap | sed -n 2p)"
check "snap: line 3" 'ha-template: rtsp://frigate:QZPWTOKEN@<frigate-host>:8554/{{ live.streams.values() | first }}' "$(O snap | sed -n 3p)"
case_ crlf lan snap 'QZPWCR\r\n'; check "CRLF file: no CR printed (Review Focus 2)" 0 "$(O crlf | grep -c $'\r')"; check "CRLF file: value" "password: QZPWCR" "$(O crlf | sed -n 2p)"
case_ dir lan snap DIR;    check "directory: rc 1" 1 "$(RC dir)"; check "directory: message" "the RTSP password file is missing or unusable; restart go2rtc" "$(E dir)"
case_ blank lan snap '  \n'; check "whitespace-only: rc 1" 1 "$(RC blank)"
case_ odd lan bogus -;     check "unexpected source: rc 1" 1 "$(RC odd)"; check "unexpected: message" "unexpected marker value; restart go2rtc" "$(E odd)"
case_ odd2 wan snap 'QZPW'; check "unexpected scope: rc 1" 1 "$(RC odd2)"
# Packaging (same block helper as tests/w23-packaging.test.sh)
Y=snap/snapcraft.yaml
blk() { awk -v k="  $2:" -v s="$1:" '$0==s{on=1;next} on&&/^[a-z]/{on=0} on&&$0==k{f=1;print;next} f&&/^  [^ ]/{f=0} f{print}' "$Y"; }  # as w23-packaging.test.sh:10
b=$(blk apps rtsp-credentials)
check "app: command" 1 "$(printf '%s\n' "$b" | grep -cx '    command: bin/rtsp-credentials')"
check "app: no plugs/daemon/extensions" 0 "$(printf '%s\n' "$b" | grep -cE 'plugs|daemon|extensions')"
check "script executable" yes "$([ -x spike/bin/rtsp-credentials ] && echo yes || echo no)"
exit "$fail"
```


- [ ] **Step 2: Run, see it fail** → `bash tests/rtsp-credentials.test.sh`: exit 1, every case FAIL.

- [ ] **Step 3: Implement** `spike/bin/rtsp-credentials`:

```bash
#!/bin/bash
# W-16 D10: print go2rtc's RTSP login, or why none is needed. Root only (the files are root 0600).
# It reads the markers go2rtc-run and the generator wrote at go2rtc's last start, not `snapctl get`: they say what go2rtc
# is actually running with.
set -u
. "$SNAP/bin/lib-rtsp.sh"
[ "$(id -u)" -eq 0 ] || { echo "run with sudo" >&2; exit 1; }
SCOPE_F=$SNAP_DATA/rtsp-listen.scope; SRC_F=$SNAP_DATA/rtsp-credentials.source
if [ ! -e "$SCOPE_F" ] || [ ! -e "$SRC_F" ]; then echo "go2rtc has not started on this revision" >&2; exit 1; fi
SCOPE=""; SOURCE=""; read -r SCOPE < "$SCOPE_F"; read -r SOURCE < "$SRC_F"
odd() { echo "unexpected marker value; restart go2rtc" >&2; exit 1; }
case "$SCOPE" in
  loopback) echo "RTSP is bound to loopback; no LAN credential needed"; exit 0 ;;
  off) echo "RTSP listener is off"; exit 0 ;;
  lan) ;;
  *) odd ;;
esac
case "$SOURCE" in
  operator) echo "RTSP login: the operator's credentials in config.yml (go2rtc.rtsp) are in use" ;;
  none) echo "no RTSP credential is in use; LAN clients connect without a login (rtsp.access=open)" ;;
  snap)
    PWF="$(rtsp_cred_dir)/$RTSP_PW_NAME"
    rtsp_pw_usable "$PWF" || { echo "the RTSP password file is missing or unusable; restart go2rtc" >&2; exit 1; }
    PW=""; read -r PW < "$PWF" || [ -n "$PW" ]
    PW=${PW%$'\r'}
    printf 'username: %s\npassword: %s\nha-template: rtsp://%s:%s@<frigate-host>:8554/{{ live.streams.values() | first }}\n' \
      "$RTSP_USER" "$PW" "$RTSP_USER" "$PW" ;;
  *) odd ;;
esac
```

and the app entry:

```yaml
  # W-16 D10: on-demand; prints the RTSP login (root only). Reads markers + $SNAP_COMMON only, so no plugs.
  rtsp-credentials:
    command: bin/rtsp-credentials
```

- [ ] **Step 4: Run, see it pass** → `bash tests/rtsp-credentials.test.sh && bash tests/w23-packaging.test.sh`: both exit 0.

- [ ] **Step 5: Mutants** (add `rtsp-credentials` to the baseline loop):

```bash
C=spike/bin/rtsp-credentials
mutate "C1 loopback scope not recognised" $C 's/  loopback\) echo "RTSP is bound/  loopbackX) echo "RTSP is bound/' rtsp-credentials
mutate "C2 non-root allowed"            $C 's/\[ "\$\(id -u\)" -eq 0 \] \|\|/true ||/' rtsp-credentials
mutate "C3 missing markers exit 0"      $C 's/go2rtc has not started on this revision" >&2; exit 1/go2rtc has not started on this revision" >&2; exit 0/' rtsp-credentials
mutate "C4 CR kept"                     $C 's/PW=\$\{PW%\$\x27\\r\x27\}/:/' rtsp-credentials
```

Run: `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/w16.mutate.sh` → 34 `killed`, exit 0.

- [ ] **Step 6: Commit**

```bash
git add spike/bin/rtsp-credentials snap/snapcraft.yaml tests/rtsp-credentials.test.sh tests/w16.mutate.sh
git commit -m "feat(snap): frigate.rtsp-credentials — print the RTSP login or why none is needed (W-16 T5)"
```

---

## Task 6: V12 verdict and gather (SF4, nit D)

**Files:**
- Create: `tests/lib-rtsp-v12.sh`, `tests/lib-rtsp-v12.test.sh`
- Modify: `tests/w16.mutate.sh`

**Interfaces:**
- Consumes: `tests/lib-rtsp-probe.sh` (`rtsp_req`, `rtsp_lan_addr`); the caller sources both.
- Produces:
  - `rtsp_v12_verdict APPLIED SCOPE SOURCE CRED_DIR HAS_APP PROBE` → one line `KIND<TAB>message`, rc 0. Marker args are the word or `-` (missing); `CRED_DIR`/`HAS_APP` are `1`/`0`; `PROBE` is `rtsp_req`'s answer. `KIND` ∈ `PASS FAIL SKIP OPEN`.
  - `rtsp_v12_gather` → reads the host (read-only: three marker files, one directory test, one file test, one probe) and prints `rtsp_v12_verdict`'s line. Without a non-loopback IPv4 address it does not probe and passes `PROBE=noaddr` (M1): a pre-W-16 host stays `SKIP`. Roots and port are overridable for tests: `W16_ROOT` (prefix for `/var/snap` and `/snap`, default empty) and `W16_RTSP_PORT` (default 8554). Needs root to read the 0600 markers. Used by Task 7 (smoke), Task 8 (refresh script) and S5 (the hub, through `ssh-exec.sh`; bash only: `bash timeout ip sed head`).

Rows, in order (A6's labels verbatim in rows 1–3; row 4 added by the plan review, finding 10):

| # | Condition | KIND | message |
|---|---|---|---|
| 1 | a marker missing, `HAS_APP=1` | FAIL | `rtsp V12: go2rtc never started (markers missing on a revision that ships rtsp-credentials)` |
| 2 | a marker missing, `HAS_APP=0`, `CRED_DIR=1` | FAIL | `rtsp V12: pre-W-16 after revert (markers missing, /var/snap/frigate/common/credentials present)` |
| 3 | a marker missing, `HAS_APP=0`, `CRED_DIR=0` | SKIP | `rtsp V12: PRE-W16 (installed revision predates W-16); anonymous LAN DESCRIBE answered PROBE` |
| 4 | no marker missing, `HAS_APP=0` | FAIL | `rtsp V12: pre-W-16 after revert (stale markers on a revision without rtsp-credentials)` — a forward refresh to a non-W-16 build copies `$SNAP_DATA`, markers included |
| 5 | scope `loopback`/`off`, probe `refused` | PASS | `rtsp V12: loopback (scope SCOPE, LAN connect refused)` |
| 6 | scope `loopback`/`off`, other | FAIL | `rtsp V12: scope SCOPE but the LAN address answered PROBE, want refused` |
| 7 | `lan`, source `snap`/`operator`, `401` | PASS | `rtsp V12: 401 (scope lan, source SOURCE)` |
| 8 | `lan`, source `snap`/`operator`, other | FAIL | `rtsp V12: scope lan, source SOURCE, anonymous LAN DESCRIBE answered PROBE, want 401` |
| 9 | `lan`, source `none`, applied `open` | OPEN | `rtsp V12: OPEN (rtsp.access=open set by the owner; LAN RTSP is anonymous, anonymous DESCRIBE answered PROBE)` |
| 10 | `lan`, source `none`, applied other | FAIL | `rtsp V12: anonymous LAN RTSP (scope lan, source none) with rtsp.access applied APPLIED` |
| 11 | anything else | FAIL | `rtsp V12: unexpected markers (applied APPLIED, scope SCOPE, source SOURCE)` |

- [ ] **Step 1: Write the failing test** `tests/lib-rtsp-v12.test.sh`:

```bash
#!/usr/bin/env bash
# rtsp_v12_verdict's table (plan Task 6), and rtsp_v12_gather against a fake host tree + fake RTSP server.
# Run: bash tests/lib-rtsp-v12.test.sh
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
. tests/lib-rtsp-probe.sh; . tests/lib-rtsp-v12.sh
fail=0; T=$(mktemp -d); SRV=""; trap '[ -n "$SRV" ] && kill "$SRV" 2>/dev/null; rm -rf "${T:?}"' EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
v() { rtsp_v12_verdict "$@" | tr '\t' '|'; }
check "1 never started"        'FAIL|rtsp V12: go2rtc never started (markers missing on a revision that ships rtsp-credentials)' "$(v - - - 1 1 401)"
check "1 beats 2"              'FAIL|rtsp V12: go2rtc never started (markers missing on a revision that ships rtsp-credentials)' "$(v auth - snap 1 1 401)"
check "2 revert"               'FAIL|rtsp V12: pre-W-16 after revert (markers missing, /var/snap/frigate/common/credentials present)' "$(v - - - 1 0 200)"
check "3 PRE-W16"              'SKIP|rtsp V12: PRE-W16 (installed revision predates W-16); anonymous LAN DESCRIBE answered 200' "$(v - - - 0 0 200)"
check "3 PRE-W16 without a LAN address (M1)" 'SKIP|rtsp V12: PRE-W16 (installed revision predates W-16); anonymous LAN DESCRIBE answered noaddr' "$(v - - - 0 0 noaddr)"
check "7/8 lan snap without a LAN address -> FAIL" FAIL "$(v auth lan snap 1 1 noaddr | cut -d'|' -f1)"
for m in "- lan snap" "auth - snap" "auth lan -"; do
  # shellcheck disable=SC2086  # word-split on purpose
  check "3 any single missing marker ($m)" SKIP "$(v $m 0 0 200 | cut -d'|' -f1)"
done
check "4 stale markers"        'FAIL|rtsp V12: pre-W-16 after revert (stale markers on a revision without rtsp-credentials)' "$(v auth lan snap 1 0 200)"
check "5 loopback refused"     'PASS|rtsp V12: loopback (scope loopback, LAN connect refused)' "$(v auth loopback snap 1 1 refused)"
check "5 off refused"          'PASS|rtsp V12: loopback (scope off, LAN connect refused)' "$(v auth off none 1 1 refused)"
check "6 loopback but 401"     'FAIL|rtsp V12: scope loopback but the LAN address answered 401, want refused' "$(v auth loopback snap 1 1 401)"
check "7 lan snap 401"         'PASS|rtsp V12: 401 (scope lan, source snap)' "$(v auth lan snap 1 1 401)"
check "7 lan operator 401"     'PASS|rtsp V12: 401 (scope lan, source operator)' "$(v open lan operator 1 1 401)"
check "8 lan snap 200"         'FAIL|rtsp V12: scope lan, source snap, anonymous LAN DESCRIBE answered 200, want 401' "$(v auth lan snap 1 1 200)"
check "8 lan snap noanswer"    FAIL "$(v auth lan snap 1 1 noanswer | cut -d'|' -f1)"
check "9 explicit open (nit D)" 'OPEN|rtsp V12: OPEN (rtsp.access=open set by the owner; LAN RTSP is anonymous, anonymous DESCRIBE answered 200)' "$(v open lan none 1 1 200)"
check "10 none without open"   'FAIL|rtsp V12: anonymous LAN RTSP (scope lan, source none) with rtsp.access applied auth' "$(v auth lan none 1 1 200)"
check "11 unexpected"          'FAIL|rtsp V12: unexpected markers (applied auth, scope wan, source snap)' "$(v auth wan snap 1 1 401)"
# gather: a fake host tree and a fake server answering 401 on this machine's LAN address
if LAN=$(rtsp_lan_addr); then
  R=$T/root; mkdir -p "$R/var/snap/frigate/current" "$R/var/snap/frigate/common/credentials" "$R/snap/frigate/current/bin"
  : > "$R/snap/frigate/current/bin/rtsp-credentials"
  echo auth > "$R/var/snap/frigate/current/rtsp-access.applied"; echo lan > "$R/var/snap/frigate/current/rtsp-listen.scope"
  echo snap > "$R/var/snap/frigate/current/rtsp-credentials.source"
  python3 -I -c 'import socket,sys
s=socket.socket(); s.bind(("0.0.0.0",0)); s.listen(4); open(sys.argv[1],"w").write(str(s.getsockname()[1]))
while True:
    c,_=s.accept(); c.recv(4096); c.sendall(b"RTSP/1.0 401 Unauthorized\r\nCSeq: 1\r\n\r\n"); c.close()' "$T/port" &
  SRV=$!; for _ in $(seq 50); do [ -s "$T/port" ] && break; sleep 0.1; done
  check "gather: lan/snap + 401 -> PASS" 'PASS|rtsp V12: 401 (scope lan, source snap)' "$(W16_ROOT=$R W16_RTSP_PORT=$(cat "$T/port") rtsp_v12_gather | tr '\t' '|')"
  echo loopback > "$R/var/snap/frigate/current/rtsp-listen.scope"
  CLOSED=$(python3 -c 'import socket; s=socket.socket(); s.bind(("",0)); print(s.getsockname()[1])')
  check "gather: loopback + closed port -> PASS" 'PASS|rtsp V12: loopback (scope loopback, LAN connect refused)' "$(W16_ROOT=$R W16_RTSP_PORT=$CLOSED rtsp_v12_gather | tr '\t' '|')"
  rm -f "$R/var/snap/frigate/current/rtsp-listen.scope" "$R/snap/frigate/current/bin/rtsp-credentials"
  check "gather: missing marker, no app, cred dir -> revert FAIL" FAIL "$(W16_ROOT=$R W16_RTSP_PORT=$CLOSED rtsp_v12_gather | cut -f1)"
  rmdir "$R/var/snap/frigate/common/credentials"; mkdir -p "$T/ipnone"
  printf '#!/bin/sh\necho "1.1.1.1 dev lo src 127.0.0.1 uid 0"\n' > "$T/ipnone/ip"; chmod +x "$T/ipnone/ip"
  check "gather: pre-W-16 host without a LAN address -> SKIP (M1)" SKIP "$(PATH="$T/ipnone:$PATH" W16_ROOT=$R W16_RTSP_PORT=$CLOSED rtsp_v12_gather | cut -f1)"
else
  echo "SKIP - lib-rtsp-v12.test: gather cases need a non-loopback IPv4 address"
fi
exit "$fail"
```

- [ ] **Step 2: Run, see it fail** → `bash tests/lib-rtsp-v12.test.sh`: `lib-rtsp-v12.sh: No such file`, exit 1.

- [ ] **Step 3: Implement** `tests/lib-rtsp-v12.sh`:

```bash
# W-16 V12 (spec §7; A6 SF4; plan Task 6, PD5, PD6): the read-only RTSP login verdict. Bash, sourced after
# tests/lib-rtsp-probe.sh. Used by tests/spike-smoke.sh, tests/w16-refresh.sh and the hub check (S5).
rtsp_v12_verdict() {
  local a=$1 s=$2 src=$3 cred=$4 app=$5 p=$6 missing=0
  if [ "$a" = - ] || [ "$s" = - ] || [ "$src" = - ]; then missing=1; fi
  if [ "$missing" = 1 ] && [ "$app" = 1 ]; then printf 'FAIL\trtsp V12: go2rtc never started (markers missing on a revision that ships rtsp-credentials)\n'; return 0; fi
  if [ "$missing" = 1 ] && [ "$cred" = 1 ]; then printf 'FAIL\trtsp V12: pre-W-16 after revert (markers missing, /var/snap/frigate/common/credentials present)\n'; return 0; fi
  if [ "$missing" = 1 ]; then printf 'SKIP\trtsp V12: PRE-W16 (installed revision predates W-16); anonymous LAN DESCRIBE answered %s\n' "$p"; return 0; fi
  if [ "$app" = 0 ]; then printf 'FAIL\trtsp V12: pre-W-16 after revert (stale markers on a revision without rtsp-credentials)\n'; return 0; fi
  case "$s/$src/$p/$a" in
    loopback/*/refused/*|off/*/refused/*) printf 'PASS\trtsp V12: loopback (scope %s, LAN connect refused)\n' "$s" ;;
    loopback/*|off/*) printf 'FAIL\trtsp V12: scope %s but the LAN address answered %s, want refused\n' "$s" "$p" ;;
    lan/snap/401/*|lan/operator/401/*) printf 'PASS\trtsp V12: 401 (scope lan, source %s)\n' "$src" ;;
    lan/snap/*|lan/operator/*) printf 'FAIL\trtsp V12: scope lan, source %s, anonymous LAN DESCRIBE answered %s, want 401\n' "$src" "$p" ;;
    lan/none/*/open) printf 'OPEN\trtsp V12: OPEN (rtsp.access=open set by the owner; LAN RTSP is anonymous, anonymous DESCRIBE answered %s)\n' "$p" ;;
    lan/none/*) printf 'FAIL\trtsp V12: anonymous LAN RTSP (scope lan, source none) with rtsp.access applied %s\n' "$a" ;;
    *) printf 'FAIL\trtsp V12: unexpected markers (applied %s, scope %s, source %s)\n' "$a" "$s" "$src" ;;
  esac
}
_w16_marker() { local v=-; if [ -r "$1" ]; then read -r v < "$1" || true; fi; printf '%s' "${v:--}"; }
rtsp_v12_gather() {
  local r=${W16_ROOT:-} port=${W16_RTSP_PORT:-8554} a s src cred=0 app=0 lan p
  a=$(_w16_marker "$r/var/snap/frigate/current/rtsp-access.applied")
  s=$(_w16_marker "$r/var/snap/frigate/current/rtsp-listen.scope")
  src=$(_w16_marker "$r/var/snap/frigate/current/rtsp-credentials.source")
  [ -d "$r/var/snap/frigate/common/credentials" ] && cred=1
  [ -e "$r/snap/frigate/current/bin/rtsp-credentials" ] && app=1
  # M1: no non-loopback IPv4 -> probe answer "noaddr"; rows 1-4 need no probe (a pre-W-16 host stays SKIP), and
  # rows 6/8 FAIL on it (a loopback probe cannot show a login).
  if lan=$(rtsp_lan_addr); then
    case "$s" in
      loopback|off) p=$(rtsp_req OPTIONS "$lan" "$port" /) ;;
      *)            p=$(rtsp_req DESCRIBE "$lan" "$port" /test) ;;
    esac
  else
    p=noaddr
  fi
  rtsp_v12_verdict "$a" "$s" "$src" "$cred" "$app" "$p"
}
```

- [ ] **Step 4: Run, see it pass** → `bash tests/lib-rtsp-v12.test.sh`: every line `ok`, exit 0.

- [ ] **Step 5: Mutants** (add `lib-rtsp-v12` to the baseline loop; each pattern was written against the code above):

```bash
V=tests/lib-rtsp-v12.sh
mutate "V1 SF4: PRE-W16 is a hard FAIL"   $V 's/printf \x27SKIP\\trtsp V12: PRE-W16/printf \x27FAIL\\trtsp V12: PRE-W16/' lib-rtsp-v12
mutate "V2 revert not caught"             $V 's/printf \x27FAIL\\trtsp V12: pre-W-16 after revert \(markers missing/printf \x27SKIP\\trtsp V12: pre-W-16 after revert (markers missing/' lib-rtsp-v12
mutate "V3 never-started not caught"      $V 's/printf \x27FAIL\\trtsp V12: go2rtc never started/printf \x27SKIP\\trtsp V12: go2rtc never started/' lib-rtsp-v12
mutate "V4 loopback scope accepts 401"    $V 's/loopback\/\*\/refused\/\*\|off\/\*\/refused\/\*\)/loopback\/*\/refused\/*|off\/*\/refused\/*|loopback\/*\/401\/*)/' lib-rtsp-v12
mutate "V5 lan accepts 200"               $V 's/lan\/snap\/401\/\*\|lan\/operator\/401\/\*\)/lan\/snap\/401\/*|lan\/operator\/401\/*|lan\/snap\/200\/*)/' lib-rtsp-v12
mutate "V6 any anonymous LAN is OPEN"     $V 's/lan\/none\/\*\/open\)/lan\/none\/*)/' lib-rtsp-v12
mutate "V7 stale markers accepted"        $V 's/if \[ "\$app" = 0 \]; then printf/if false; then printf/' lib-rtsp-v12
```

Run: `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/w16.mutate.sh` → 41 `killed`, exit 0.

- [ ] **Step 6: Commit**

```bash
git add tests/lib-rtsp-v12.sh tests/lib-rtsp-v12.test.sh tests/w16.mutate.sh
git commit -m "test(smoke): V12 verdict and gather — SF4 pre-W-16 branches, stale markers, loopback, 401, labelled OPEN (W-16 T6)"
```

---

## Task 7: wire V12 and the full-gate checks into `spike-smoke.sh`

**Files:**
- Modify: `tests/spike-smoke.sh`: source the two libraries next to `lib-go2rtc-logs.sh` (`:95-97`); declare `W16_CFG_BAK=""` and `W16_IMMUTABLE=""` beside `BRIDGE_CFG_BAK` (`:79`) and extend the EXIT trap (restore `W16_CFG_BAK` the way it restores `BRIDGE_CFG_BAK` at `:390-392`; `[ -n "$W16_IMMUTABLE" ] && chattr -i -- "$W16_IMMUTABLE" 2>/dev/null`); V12 after the net checks (`:1163`); the full-gate block after the bridge block (`:1799`); one finding line after the AppArmor count echo (`:2091`).

**Interfaces:**
- Consumes: Tasks 3 and 6 (`rtsp_req`, `rtsp_token_file`, `rtsp_lan_addr`, `rtsp_v12_gather`, `rtsp_pw_usable` via `/snap/frigate/current/bin/lib-rtsp.sh`); `nginx_settle`; `m9_wait_api`; `check`/`pass_`/`fail_`.

The gate's decision logic lives in the libraries mutated in Tasks 3 and 6 (`rtsp_req`, `rtsp_v12_verdict`, `rtsp_v12_gather`). This task is wiring: it has no hermetic test, because it needs an installed snap, and no mutants of its own. It is verified only by the Task 10 VM run, where every `w16:` line must appear with its expected result on the W-16 artifact; V12's wiring is also exercised by Task 8 on a real refresh and revert. (Plan review M5, accepted: a stub-gather unit test of the 6-line `case` was offered as optional and is not added.)

- [ ] **Step 1: V12 (both modes, read-only).** After `:1163`:

```bash
# --- W-16 V12: the restream login state (read-only; nvr-safe). Plan Task 6 has the branch table (SF4). ---
IFS=$'\t' read -r W16_K W16_MSG < <(rtsp_v12_gather)
case "$W16_K" in
  PASS) pass_ "w16: $W16_MSG" ;;
  SKIP) echo "SKIP (version-skew): w16: $W16_MSG" ;;
  OPEN) echo "OPEN: w16: $W16_MSG" ;;
  *)    fail_ "w16: $W16_MSG" ;;
esac
```

- [ ] **Step 2: The full-gate block**, after `:1799`, gated `if [ "$NVR_SAFE" -eq 0 ]; then … else echo "SKIP (nvr-safe): w16: RTSP login gate (snap set, restarts, chattr)"; fi`. Helpers at its top:

```bash
. "/snap/$SNAP_NAME/current/bin/lib-rtsp.sh"      # rtsp_pw_usable, the shipped constants
PWF=/var/snap/$SNAP_NAME/common/credentials/GO2RTC_RTSP_PASSWORD
w16_settle() { local i; for i in $(seq 60); do snap services "$SNAP_NAME.go2rtc" | grep -q ' active' && ss -tln | grep -q ':8554 ' && return 0; sleep 1; done; return 1; }
w16_restart() { systemctl reset-failed "snap.$SNAP_NAME.go2rtc.service" 2>/dev/null; snap restart "$SNAP_NAME.go2rtc" 2>/dev/null; w16_settle; }  # D6's recovery form (nit B)
w16_retry() { local i r; for i in 1 2 3; do r=$("$@"); case "$r" in 404|noanswer) sleep 5 ;; *) break ;; esac; done; printf '%s' "$r"; }  # exec producer start-up
w16_cnt() { local n; n=$(grep -F -c -f "$PWF" "$1" 2>/dev/null); printf '%s' "${n:-0}"; }   # secret occurrences, count only
# w16_inject PY-SNIPPET: back up config.yml (W16_CFG_BAK, trap-restored) and set go2rtc.rtsp keys with the snap's python,
# exactly as the bridge block does (:1739-1757). The snippet edits the dict `r`; a password is read from a file by path.
```

  Checks, in this order; every label starts `w16:`:
  1. `W16_LAN=$(rtsp_lan_addr)` or `fail_ "w16: no non-loopback IPv4 address"` and skip the rest of the block.
  2. `snap set frigate rtsp.access=auth`; `w16_settle`; `W16_M=$(date '+%F %T')`.
  3. **V3** `rtsp_req DESCRIBE $W16_LAN 8554 /test` → `401`; `/testclip` → `401`. **V7** `ANNOUNCE … /test` → `401`.
  4. **V4** `w16_retry rtsp_req DESCRIBE $W16_LAN 8554 /test "$(rtsp_token_file frigate "$PWF")"` → `200`. **V4b** the literal-placeholder token → `401`.
  5. **V5** token `frigate:QZWRONG` → `401`; `journalctl -u snap.frigate.go2rtc --since "$W16_M" > "$EVIDENCE/w16-g2r-journal.txt"`; its `failed authentication` count ≥ 1; `w16_cnt` of it and of `/var/snap/frigate/current/go2rtc-logs/current` = 0. The journal copy is deleted at the end of the block (it may hold a URL a client sent).
  6. **V6** anonymous loopback `DESCRIBE 127.0.0.1 /test` → `200`; within 90 s the gate camera's `camera_fps > 0` in `curl -s 127.0.0.1:5001/api/stats -H 'Remote-User: admin'`.
  7. **V9** `stat -c '%a %U'` → `700 root` (dir), `600 root` (file). Positive controls first: `curl -s 127.0.0.1:1984/api/config` holds the placeholder line once; `curl -s -H 'Remote-User: admin' 127.0.0.1:5001/api/config` contains `"go2rtc"`. Then secret count 0 in both bodies (saved to temp files under `$EVIDENCE`, deleted after), in `go2rtc.yaml` and in `config/config.yml`; the placeholder line count in `go2rtc.yaml` = 1.
  8. **V14** `curl -s 127.0.0.1:1984/api/streams`: `/snap/frigate/` ≥ 1 and `/snap/***/` = 0; `/snap/***/` = 0 in the journal copy and in `go2rtc-logs/current`.
  9. **V13** Non-root leg only when `SUDO_USER` is set and `id -u "$SUDO_USER"` is not 0 (else `SKIP: w16: V13 non-root leg (no non-root SUDO_USER)`): `runuser -u "$SUDO_USER" -- snap run frigate.rtsp-credentials` → rc 1, stdout 0 bytes, stderr `run with sudo`. As root: exactly 3 lines, prefixes `username: frigate`, `password: `, `ha-template: rtsp://frigate:` (counts only).
  10. **V15, Home Assistant's hookup shape (U13):** `w16_inject` `r["listen"] = "127.0.0.1:8554"`; `w16_restart`; markers `loopback`/`snap`; `ss -tln` has `127.0.0.1:8554` and no `0.0.0.0:8554`/`[::]:8554`; `rtsp_req OPTIONS $W16_LAN 8554 /` → `refused`; `w16_retry rtsp_req DESCRIBE 127.0.0.1 8554 /test` → `200` (the integration's own URL shape, no credentials); `rtsp-credentials` → `RTSP is bound to loopback; no LAN credential needed`; no D3 line in the journal since this restart. Restore; `w16_restart`.
  11. **Operator credentials:** generate a password into a root 0600 file with `python3 -c 'import secrets,sys; sys.stdout.write(secrets.token_urlsafe(24))'`; `w16_inject` sets `r["username"]="qzop"` and `r["password"]=open(<that file>).read()` (path in the snippet, value never on argv); `w16_restart`; source `operator`; anonymous LAN → `401`; `rtsp_token_file qzop <file>` → `200` (retry); `rtsp-credentials` → the operator line. Restore; `w16_restart`; `rm -f` the literal temp file.
  12. **V8** `snap set frigate rtsp.access=loopback`; `w16_settle`: `ss` shows `:8554` only on `127.0.0.1`; `OPTIONS $W16_LAN /` → `refused`; `rtsp-credentials` → the loopback line. `=open`: `w16_retry` anonymous `DESCRIBE $W16_LAN /test` → `200`; `rtsp_v12_gather` → `OPEN`. `=auth` → V3 again → `401`. `check "w16: reject rtsp.access=bogus → snap set fails" sh -c "! snap set frigate rtsp.access=bogus 2>/dev/null"`. Then `P0=$(systemctl show -p MainPID --value snap.frigate.go2rtc)`; `snap set frigate certsync.interval=60`; `nginx_settle`; MainPID unchanged; `snap unset frigate certsync.interval`; `nginx_settle`.
  13. **V2 / V2b / V2c** (fail closed), for each of `empty`, `newline`, `dir`: `snap stop frigate.go2rtc`; `rm -f -- "$PWF"`; create an empty file / a file holding `\n` / a directory at `$PWF`; for files `W16_IMMUTABLE=$PWF; chattr +i -- "$PWF"`; `M2=$(date '+%F %T')`; `snap start frigate.go2rtc 2>/dev/null || true`; within 30 s `systemctl is-active snap.frigate.go2rtc` is not `active`, the journal since `$M2` has `go2rtc-run: ERROR rtsp credentials unavailable; refusing to start`, `ss -tln` has no `:8554`. Then `chattr -i -- "$PWF" 2>/dev/null; W16_IMMUTABLE=""`; `rm -f -- "$PWF"` (files) or `rmdir -- "$PWF"` (dir); `w16_restart`; active; `rtsp_pw_usable "$PWF"`; anonymous LAN → `401`.
  14. End state: `snap unset frigate rtsp.access` (no go2rtc restart expected: applied `auth` = the default; assert MainPID unchanged); go2rtc active; `m9_wait_api 180`.

- [ ] **Step 3: V11 finding line** after `:2091`: `echo "  w16 finding: $(grep -cE 'profile="snap\.frigate\.(go2rtc|rtsp-credentials)"' "$EVIDENCE/denials.txt") go2rtc/rtsp-credentials denial line(s); the unexpected count above covers them"`. V11's assertion is the existing global `UNEXPECTED == 0` check, which already fails on any new denial from these profiles; no allowlist entry is added.

- [ ] **Step 4: Lint**

Run: `shellcheck --severity=warning -x -e SC2148,SC2034,SC2164 tests/spike-smoke.sh tests/lib-rtsp-probe.sh tests/lib-rtsp-v12.sh`
Expected: no output, exit 0.

- [ ] **Step 5: Commit**

```bash
git add tests/spike-smoke.sh
git commit -m "test(smoke): W-16 gate — V12 in both modes; V2-V9, V13-V15 in the full gate (W-16 T7)"
```

---

## Task 8: the refresh/revert script (V10, SF4 at runtime)

**Files:**
- Create: `tests/w16-refresh.sh`, `tests/w16-refresh.test.sh`

**Interfaces:**
- `sudo tests/w16-refresh.sh --old <pre-W-16 .snap> --new <W-16 .snap>`; the gate VM only. Prints `PASS:`/`FAIL:` lines; exit 0 iff no FAIL. Sources `tests/lib-rtsp-probe.sh` and `tests/lib-rtsp-v12.sh`.

- [ ] **Step 1: Write the failing guard test** `tests/w16-refresh.test.sh`:

```bash
#!/usr/bin/env bash
# tests/w16-refresh.sh's guards, with a stub `snap` on PATH that records every call (no real snap is ever touched).
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
fail=0; T=$(mktemp -d); trap 'rm -rf "${T:?}"' EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
mkdir -p "$T/bin"; : > "$T/a.snap"; : > "$T/b.snap"
printf '#!/bin/sh\necho "$*" >> "%s/calls"\n[ "$1 $2" = "list frigate" ] && [ -n "${STUB_INSTALLED:-}" ] && exit 0\n[ "$1" = list ] && exit 1\nexit 0\n' "$T" > "$T/bin/snap"
chmod +x "$T/bin/snap"
run() { : > "$T/calls"; env PATH="$T/bin:$PATH" "$@" bash tests/w16-refresh.sh "${ARGS[@]}" > "$T/out" 2>&1; echo $?; }
ARGS=();                                   check "no args: exit 2" 2 "$(run W16_EUID=0)"
ARGS=(--old "$T/a.snap" --new "$T/missing.snap"); check "missing file: exit 2" 2 "$(run W16_EUID=0)"
ARGS=(--old "$T/a.snap" --new "$T/b.snap"); check "not root: exit 2" 2 "$(run W16_EUID=1000)"; check "not root: message" 1 "$(grep -c '^w16-refresh: run as root$' "$T/out")"
check "installed: exit 2" 2 "$(run W16_EUID=0 STUB_INSTALLED=1)"
check "installed: message (nit C)" 1 "$(grep -cF "frigate is installed: run 'snap remove --purge frigate' first (nit C: rtsp.access must start unset)" "$T/out")"
check "no install/remove/revert/set called by any guard" 0 "$(grep -cE '^(install|remove|revert|set|refresh)' "$T/calls")"
exit "$fail"
```

- [ ] **Step 2: Run, see it fail** → `bash tests/w16-refresh.test.sh`: exit 1 (`No such file`).

- [ ] **Step 3: Implement** `tests/w16-refresh.sh`:

```bash
#!/usr/bin/env bash
# W-16 V10 + SF4 at runtime, in the gate VM only: pre-W-16 install -> W-16 refresh -> restart -> revert -> forward.
# Usage: sudo tests/w16-refresh.sh --old <pre-W-16 .snap> --new <W-16 .snap>   (frigate must not be installed: nit C)
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
. tests/lib-rtsp-probe.sh; . tests/lib-rtsp-v12.sh
die() { echo "w16-refresh: $1" >&2; exit 2; }
OLD=""; NEW=""
while [ $# -gt 0 ]; do case "$1" in --old) OLD=${2:-}; shift 2 ;; --new) NEW=${2:-}; shift 2 ;; *) die "usage: --old <snap> --new <snap>" ;; esac; done
[ -n "$OLD" ] && [ -n "$NEW" ] || die "usage: --old <snap> --new <snap>"
[ -f "$OLD" ] && [ -f "$NEW" ] || die "no such file: $OLD or $NEW"
[ "${W16_EUID:-$EUID}" -eq 0 ] || die "run as root"
snap list frigate > /dev/null 2>&1 && die "frigate is installed: run 'snap remove --purge frigate' first (nit C: rtsp.access must start unset)"
FAIL=0; pass_() { echo "PASS: w16-refresh: $1"; }; fail_() { echo "FAIL: w16-refresh: $1"; FAIL=1; }
want() { if [ "$2" = "$3" ]; then pass_ "$1"; else fail_ "$1 [want $2 got $3]"; fi; }
PWF=/var/snap/frigate/common/credentials/GO2RTC_RTSP_PASSWORD
settle() { local i; for i in $(seq 90); do snap services frigate.go2rtc 2>/dev/null | grep -q ' active' && ss -tln | grep -q ':8554 ' && return 0; sleep 1; done; fail_ "go2rtc did not settle"; }
anon() { local i r; for i in 1 2 3; do r=$(rtsp_req DESCRIBE "$LAN" 8554 /test); case "$r" in 404|noanswer) sleep 5 ;; *) break ;; esac; done; printf '%s' "$r"; }
v12() { rtsp_v12_gather | cut -f1,2 | tr '\t' ' '; }
d3() { journalctl -u snap.frigate.go2rtc --since "$1" 2>/dev/null | grep -c "go2rtc-run: RTSP login now required for LAN clients"; }
sha() { sha256sum "$PWF" | cut -d' ' -f1; }   # kept in variables, never printed
LAN=$(rtsp_lan_addr) || die "no non-loopback IPv4 address"
snap install --dangerous "$OLD" > /dev/null; settle
want "1 old revision: V12 is PRE-W16 (SF4 branch 3)" SKIP "$(v12 | cut -d' ' -f1)"
want "1 old revision: anonymous LAN DESCRIBE (precondition: open)" 200 "$(anon)"
M=$(date '+%F %T'); snap install --dangerous "$NEW" > /dev/null; settle
NEW_REV=$(snap list frigate | awk 'NR==2{print $3}')
want "2 refresh: rtsp.access still unset (nit C)" "" "$(snap get frigate rtsp.access 2>/dev/null)"
want "2 refresh: password file usable" yes "$(. /snap/frigate/current/bin/lib-rtsp.sh; rtsp_pw_usable "$PWF" && echo yes || echo no)"
want "2 refresh: D3 line logged once" 1 "$(d3 "$M")"
want "2 refresh: anonymous LAN DESCRIBE" 401 "$(anon)"
want "2 refresh: V12" "PASS rtsp V12: 401 (scope lan, source snap)" "$(v12)"
S1=$(sha)
M=$(date '+%F %T'); snap restart frigate.go2rtc; settle
want "3 restart: password unchanged" same "$([ "$(sha)" = "$S1" ] && echo same || echo changed)"
want "3 restart: no second D3 line" 0 "$(d3 "$M")"
snap revert frigate > /dev/null; settle
want "4 revert: anonymous LAN DESCRIBE (R7)" 200 "$(anon)"
want "4 revert: V12 reports pre-W-16 after revert (SF4 branch 2)" "FAIL rtsp V12: pre-W-16 after revert" "$(v12 | cut -d'(' -f1 | sed 's/ $//')"
snap revert frigate --revision="$NEW_REV" > /dev/null; settle
want "5 forward: same password" same "$([ "$(sha)" = "$S1" ] && echo same || echo changed)"
want "5 forward: anonymous LAN DESCRIBE" 401 "$(anon)"
want "5 forward: V12" "PASS rtsp V12: 401 (scope lan, source snap)" "$(v12)"
echo "done: remove with 'snap remove --purge frigate'"
exit "$FAIL"
```

- [ ] **Step 4: Run, see it pass** → `bash tests/w16-refresh.test.sh`: exit 0. `shellcheck --severity=warning -x tests/w16-refresh.sh tests/w16-refresh.test.sh` → clean. (The real run is Task 10 Step 5.)

- [ ] **Step 5: Commit**

```bash
git add tests/w16-refresh.sh tests/w16-refresh.test.sh
git commit -m "test(vm): W-16 refresh/revert script — V10, SF4 PRE-W16 and revert branches on a real install (W-16 T8)"
```

---

## Task 9: operator-facing docs

**Files:**
- Modify: `README.md` (`## Configuration (\`snap set\`)` table `:255-261`; a new `## Network exposure` section after that section, before `## Upgrading to 0.18` `:280`)

- [ ] **Step 1: Failing check.** Add to `tests/rtsp-credentials.test.sh` (docs checks, fixed strings): the README has a `| \`rtsp.access\` |` row; a `## Network exposure` heading; the lines `sudo frigate.rtsp-credentials`, `sudo systemctl reset-failed snap.frigate.go2rtc.service && sudo snap restart frigate.go2rtc`, `sudo rm /var/snap/frigate/common/credentials/GO2RTC_RTSP_PASSWORD && sudo snap restart frigate.go2rtc`, and `{{ live.streams.values() | first }}`; and the README does **not** contain `programs on this machine never do` (finding 14's overclaim). Run → FAIL.

- [ ] **Step 2: Write the README text.** Options row:

```markdown
| `rtsp.access` | `auth` | `auth` \| `loopback` \| `open` | Who may use the camera restream on port 8554. `auth`: LAN clients need the snap's login (`sudo frigate.rtsp-credentials`); `loopback`: only this machine; `open`: anyone on the LAN, no login. Changing it restarts go2rtc (a few seconds' gap in recordings). `snap unset` returns to `auth`. See "Network exposure". |
```

Section (exact copy):

```markdown
## Network exposure

| Port | Bound to | Who can use it |
|---|---|---|
| `8971` (`ports.https`) | all addresses | Frigate web UI and API; Frigate login required |
| `8554` | all addresses (`rtsp.access=loopback`: this machine only) | go2rtc RTSP restream. With `rtsp.access=auth` (the default) LAN clients need the RTSP login; clients that connect to `127.0.0.1` (or `localhost`) never do (go2rtc exempts by the client's address, not by machine) |
| `8555` | all addresses | WebRTC media, after a signalling exchange through the logged-in web UI |
| `1984`, `5000`, `5001` | `127.0.0.1` only | go2rtc API and Frigate's internal API |

**The RTSP login.** Since this revision go2rtc asks every LAN client of port 8554 for a username and password. The snap generates the password on first start and keeps it in `/var/snap/frigate/common/credentials/` (root only), never in `config.yml`. Show it with:

    sudo frigate.rtsp-credentials

The login is Basic authentication over plain RTSP: it keeps other LAN users out, but anyone who can capture traffic on your LAN can read it and the video. If nothing on your LAN needs RTSP, `sudo snap set frigate rtsp.access=loopback` is the stronger choice.

**After upgrading:** an RTSP client on another machine that used to connect without a login now gets `401 Unauthorized` until you give it the login. Frigate itself, and any program that connects to `127.0.0.1:8554`, keeps working unchanged. A program on this machine that connects to the machine's LAN address is treated like a LAN client and needs the login too. go2rtc logs `go2rtc-run: RTSP login now required for LAN clients; see 'sudo frigate.rtsp-credentials'` once.

**Home Assistant.** If its Frigate integration reaches Frigate at `127.0.0.1` (Home Assistant on the same machine), nothing changes: it reads `rtsp://127.0.0.1:8554/...`, which needs no login. If it reaches Frigate at a LAN address (another machine, or the same machine configured with its LAN address), set the Frigate integration's **RTSP URL Template** (advanced mode) to the `ha-template:` line that `sudo frigate.rtsp-credentials` prints, with `<frigate-host>` replaced by this machine's address:

    rtsp://frigate:<password>@<frigate-host>:8554/{{ live.streams.values() | first }}

The integration uses the template only for cameras whose stream it has already found. `rtsp.access=loopback` stops RTSP live video in a Home Assistant that does not connect over `127.0.0.1`.

**Your own login instead.** A `go2rtc: rtsp: {username: ..., password: ...}` block in `config.yml` (both set, not empty, not the `{FRIGATE_...}` form, which this snap does not substitute) replaces the snap's login; `sudo frigate.rtsp-credentials` then says so. Note that Frigate shows that password to every logged-in Frigate user through its API. After editing it, run `sudo snap restart frigate.go2rtc`: Frigate's own restart does not regenerate go2rtc's configuration. An `rtsp.listen` of a single LAN address, or an empty one, stops Frigate's own camera inputs, which read `rtsp://127.0.0.1:8554`.

**New password:** `sudo rm /var/snap/frigate/common/credentials/GO2RTC_RTSP_PASSWORD && sudo snap restart frigate.go2rtc`, then update every LAN client.

**If go2rtc will not start** and its journal says `go2rtc-run: ERROR rtsp credentials unavailable; refusing to start`, the password file is not usable (for example it is a directory, or cannot be written). Fix the cause, then run `sudo systemctl reset-failed snap.frigate.go2rtc.service && sudo snap restart frigate.go2rtc` (a plain restart is refused for a short while after repeated failures).

**Reverting** to an older revision (`snap revert frigate`) brings back the old, login-free restream; the password file stays and is used again when you refresh forward. Hold refreshes (`sudo snap refresh --hold frigate`) if you want to stay on the older revision.
```

- [ ] **Step 3: Run, see it pass** → `bash tests/rtsp-credentials.test.sh` exit 0.

- [ ] **Step 4: Commit**

```bash
git add README.md tests/rtsp-credentials.test.sh
git commit -m "docs: network exposure, the rtsp.access option and the RTSP login (W-16 T9)"
```

---

## Task 10: verification battery (heavy; under the lock)

- [ ] **Step 1: Every CI suite**, as CI runs them:

```bash
cd <repo>/.worktrees/w16-build
flock -w 3600 /tmp/claude-1000/chim-suites.lock bash -c '
  set -e
  shellcheck --severity=warning -x -e SC2148,SC2034,SC2164 spike/bin/* snap/hooks/* tests/*.sh tests/hub/*.sh tests/ezviz/*.sh
  for t in tests/*.test.sh tests/*/*.test.sh; do echo "== $t"; bash "$t"; done
  python3 -m unittest discover -s tests -p "test_*.py"
  python3 -m unittest discover -s tests/arm64-vm -p "test_*.py"'
```

Expected: exit 0. `go2rtc-auth.test.sh` prints no SKIP. Record the tail and `shellcheck --version` in `docs/w16-findings.md`. CI runs shellcheck **0.11** (ubuntu-26.04); a clean run under an older local shellcheck is not CI evidence (plan review M6, accepted): S1, the CI run on the PR head, is.

- [ ] **Step 2: Mutation run** → `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/w16.mutate.sh`. Expected: 41 `killed`, 0 `SURVIVED`, 0 `NOT APPLIED`, exit 0. Record the list, and the E-G6 run's E7 FAIL lines (V14's mutation proof).

- [ ] **Step 3: Build** → `flock -w 3600 /tmp/claude-1000/chim-suites.lock snapcraft pack` at the worktree root (amd64). Record the file name, size and sha256. Get a pre-W-16 `.snap` for Step 5, in this order, into a new `mktemp -d`: (a) `snap download frigate --channel=latest/edge --basename=frigate-pre-w16` (needs a store login if the snap is private; it was private at M7c); (b) else the newest pre-W-16 evidence `.snap` already on the laptop, named in `docs/m9-findings.md`; (c) else `snapcraft pack` of `origin/main` in a separate scratch worktree under `.worktrees/`, under the lock. Record which, its revision or commit, and its sha256.

- [ ] **Step 4: Full gate in the VM.** Check the VM first (U17): `lxc info m8-gate` (if it is gone, stop: report blocked with what you saw). Follow the gate-VM lessons: `lxc start m8-gate`; `lxc exec m8-gate -- snap wait system seed.loaded`; `snap list frigate` shows nothing; no `/var/tmp/frigate-operator-config.stash`. Copy the tree and the W-16 `.snap` in, then `sudo tests/spike-smoke.sh` (full gate), all under the lock. Expected: `SPIKE SMOKE: ALL PASS`; every `w16:` and `rtsp V12:` line PASS; `== denials: N total, 0 unexpected ==`. Record the PASS/FAIL/SKIP counts against the last recorded full-gate baseline (`docs/m9-findings.md`) and every `w16:` line.

- [ ] **Step 5: Refresh script in the VM** → `snap remove --purge frigate`, then `sudo tests/w16-refresh.sh --old <frigate-pre-w16.snap> --new <W-16 .snap>` under the lock. Expected: exit 0, including `PASS: w16-refresh: V12 reports pre-W-16 after revert`.

- [ ] **Step 6: nvr-safe in the VM** (the W-16 install left by Step 5): `sudo tests/spike-smoke.sh --nvr-safe`. Expected: `PASS: rtsp V12: 401 (scope lan, source snap)`, the three harmlessness checks PASS.

- [ ] **Step 7: Write `docs/w16-findings.md`** (commands and output lines for Steps 1–6, what was not run, any finding) and commit. It also carries, as follow-ups (none is fixed here):
  - the spec's §8/§9 note: go2rtc's unauthenticated loopback `/api/config` returns the raw `go2rtc.yaml` (and accepts POST/PATCH plus restart) to any local process; camera passwords in it are an existing local exposure (spec E2);
  - Frigate's missing `_redact_go2rtc_credentials` at 0.18.2: tracked as W-17;
  - `tests/hub/ha-check.sh:66` "the restream has no login (W-16)": stale after W-16, for W-15's owner (U13);
  - whether the hook's `snapctl services` branch fired on install (Task 4, nit 22), from the Step 4 journal.

```bash
git add docs/w16-findings.md
git commit -m "docs(w16): verification battery — suites, mutants, VM gate, refresh/revert, nvr-safe (W-16 T10)"
```

---

## Task 11: merge main in, whole-branch review, hand-off

- [ ] **Step 1: Merge `origin/main` into `feat/w16-rtsp-login`** (the maintainer's rule: bring main in, resolve by adapting this branch's code to main's shape; never restructure another item's lines). W-15 is already in (U13), so `tests/test_go2rtc_config_gen.py` should merge cleanly. Possible conflicts: `spike/bin/go2rtc-run` if W-11 landed (keep its exec line exactly; this branch's lines are all above `:23`); `README.md` if a later item added a Home Assistant section (then Task 9's "Home Assistant" paragraph becomes one short pointer under it, per D11). Re-run Task 10 Steps 1–2 after the merge.
- [ ] **Step 2: Whole-branch review** by a fresh reviewer (spec, this plan, A6, the diff against `origin/main`), then one fix wave, then a scoped re-review.
- [ ] **Step 3: Push and PR — only on the controller's go.** One push (Section 5: one Launchpad build and `latest/edge/PR<N>` upload per push that touches `snap/**`/`spike/**`). The maintainer merges.
- [ ] **Step 4: Merge-step note for the maintainer** (R9, §4a under decision 1): merging releases to `latest/edge`. A host on `latest/edge` with a LAN-bound restream gets the login at its next refresh, and a LAN RTSP client there needs the `ha-template:` line. The hub (held install, restream bound to loopback, firewall 22/443 only) is `auth / loopback / snap` once it runs the new revision: Home Assistant on the hub keeps live video with no change; `sudo frigate.rtsp-credentials` prints `RTSP is bound to loopback; no LAN credential needed`. `spike-smoke.sh` cannot run on the hub (Ubuntu Core: no curl, jq or python3); the hub check is S5's bash-only form, and only with the maintainer's go for that run (hub rules):

```bash
X=<repo>/tests/hub/ssh-exec.sh
cat <repo>/tests/lib-rtsp-probe.sh <repo>/tests/lib-rtsp-v12.sh <(echo rtsp_v12_gather) | "$X" exec 'bash -s'
# expected: PASS<TAB>rtsp V12: loopback (scope loopback, LAN connect refused)
<repo>/tests/hub/ha-check.sh --stage after      # W-15's read-only check; asserts 8554 is loopback-only
"$X" exec 'snap run frigate.rtsp-credentials'   # expected: RTSP is bound to loopback; no LAN credential needed
```

`bash` on the hub and `ip` in its PATH are **[UNVERIFIED]**: if `bash -s` is missing, stop and report it; do not adapt the gather on the hub.

## Rollback

- **Before merge:** delete the branch; nothing shipped.
- **On a host, without a code change:** `sudo snap set frigate rtsp.access=open` restores the pre-W-16 behaviour (anonymous LAN RTSP) and restarts go2rtc once; `sudo snap unset frigate rtsp.access` returns to the login.
- **On a host, to the previous revision:** `sudo snap revert frigate`, then `sudo snap refresh --hold frigate` (without the hold, auto-refresh brings W-16 back). The reverted revision runs from its own data directory, which has no markers; the password file stays in `/var/snap/frigate/common/credentials/` and is reused on a refresh forward. V12 on that host reports `FAIL rtsp V12: pre-W-16 after revert (markers missing, …)`, by design (A6). To clear that, remove the snap's credential: `sudo rm /var/snap/frigate/common/credentials/GO2RTC_RTSP_PASSWORD && sudo rmdir /var/snap/frigate/common/credentials`; V12 then reports `PRE-W16` (SKIP).
- **On main:** the maintainer reverts the merge commit. A host that then *refreshes* forward to that build keeps W-16's markers, because snapd copies `$SNAP_DATA` on refresh; V12 there reports `FAIL rtsp V12: pre-W-16 after revert (stale markers on a revision without rtsp-credentials)` (row 4). Clearing it takes the credential removal above plus `sudo rm /var/snap/frigate/current/rtsp-access.applied /var/snap/frigate/current/rtsp-listen.scope /var/snap/frigate/current/rtsp-credentials.source`.

## Acceptance steps (proposed; the card has none yet)

The card has no acceptance steps, so a plan slot cannot re-tag any. The controller adds these (S1–S7) and the plan worker then re-tags:

| Step | Text | Tag |
|---|---|---|
| S1 | Agent: CI `lint-test` green on the PR head, including `go2rtc-auth.test.sh` with no SKIP | agent |
| S2 | Agent: `tests/w16.mutate.sh` — every mutant killed (count and list in the report) | agent |
| S3 | Agent: full gate in the gate VM on the W-16 artifact: `ALL PASS`, every `w16:` line PASS, 0 unexpected denials; and `tests/ezviz/serve-ezviz.test.sh` on the laptop (CI SKIPs it): `53 ok, 0 FAIL` (plan review I1) | agent |
| S4 | Agent: `tests/w16-refresh.sh` in the gate VM: exit 0, including the `PRE-W16` and `pre-W-16 after revert` V12 results; nvr-safe in the VM on the W-16 install: `PASS: rtsp V12: 401 (scope lan, source snap)` | agent |
| S5 | Agent: on the hub, once it runs the W-16 revision and with the maintainer's go for the run: the bash-only V12 gather through `tests/hub/ssh-exec.sh` prints `PASS rtsp V12: loopback (scope loopback, LAN connect refused)`, and `tests/hub/ha-check.sh --stage after` passes (Task 11 Step 4) | agent |
| S6 | Agent: on the hub, `sudo frigate.rtsp-credentials` prints `RTSP is bound to loopback; no LAN credential needed` | agent |
| S7 | Maintainer (a «Him:» step on the card): Home Assistant on the hub still plays both cameras' live video after the hub runs the W-16 revision | yours (the maintainer's eyes) |
