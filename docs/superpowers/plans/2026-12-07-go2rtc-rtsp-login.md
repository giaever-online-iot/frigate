# W-16 go2rtc RTSP login by default: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a Frigate snap install no longer serves the go2rtc RTSP restream on `:8554` to anonymous LAN clients. go2rtc asks every non-loopback RTSP client for a login, with a random password the snap generates and keeps outside `config.yml`. `sudo frigate.rtsp-credentials` shows it, and `snap set frigate rtsp.access=auth|loopback|open` changes the policy.

**Architecture:** `bin/go2rtc-run` reads `rtsp.access` (default `auth`), creates the password file in `$SNAP_COMMON/credentials` when it is missing or unusable, refuses to start without a usable one, and calls the config generator with the mode. The generator writes `rtsp.username: frigate` and `rtsp.password: "${GO2RTC_RTSP_PASSWORD}"` into `go2rtc.yaml`; go2rtc resolves the placeholder from `$CREDENTIALS_DIRECTORY` itself, so the secret is never in `config.yml` or `go2rtc.yaml`. Loopback clients (Frigate's own inputs, Home Assistant on the same host) are never challenged by go2rtc. The configure hook validates the option and restarts go2rtc only when the mode changes. A new on-demand app prints the credential. The smoke harness gains the gate checks and a read-only production check (V12).

**Tech Stack:** bash and POSIX sh (snap wrappers, hooks, test harnesses), Python 3.11 + PyYAML (generator; tests run on the CI's Python), go2rtc v1.9.14 (pinned in `snap/snapcraft.yaml`), snapd/systemd, LXD gate VM.

**Spec:** `docs/superpowers/specs/2026-11-12-go2rtc-rtsp-restream-exposure-design.md` at `1941ee0` (revision 3, approved), on this branch by merge. Reviewer reports A4, A5, A6 on the W-16 card. **The maintainer's decision 1 (card Q5): option 1, login required on every install, existing ones at their next refresh.** Decision 2 (card Q4): closing `:8554` on the production host now is moot.

---

## 1. Updates since the spec (main `a7ba54b`, 2026-12-07) and how this plan handles each

The spec was written against `a39bfb0` and re-checked at `9000f91`. Every repository fact it cites was checked again on `origin/main` at `a7ba54b`. None of the deltas changes a binding choice (D1–D13); U2 changes a call shape that D8/C2 describe, and is flagged for the controller in the hand-off report.

| # | What the spec says | What main has now | Effect on this plan |
|---|---|---|---|
| U1 | Evidence base `a39bfb0`/`9000f91` | `origin/main` `a7ba54b` (PR #5 merged). Frigate **0.18.2** (`snap/snapcraft.yaml:3`), arm64 a release arch (`:81-83`), go2rtc **v1.9.14** for both arches, sha256-pinned (`:437-444`). | Unchanged facts; citations below are re-anchored on `a7ba54b`. The E4 `/api/config` leak (no `_redact_go2rtc_credentials` at 0.18.2) still motivates D4. |
| U2 | C2/D8: the mode is the generator's **5th positional argument**; with 4 arguments it defaults to `auth`; the marker directory is an optional **6th** | The 5th positional argument is now W-23's **ezviz cameras dir** (`go2rtc-config-gen.py:20-22,164-171`; `go2rtc-run:17-22` passes it on every start). `test_main_argument_counts` pins 1, 4 and 7 argv items → exit 2. | **Call-shape adaptation, not a policy change:** the mode and the marker dir become named options, `--rtsp-access=<mode>` and `--marker-dir=<dir>`. Positional arguments stay 4 or 5. Without `--rtsp-access` the generator defaults to `auth` (the spec's 4-argument rule, kept). D8's binding parts (one option, read with `cfg_get`, passed to the generator) are unchanged. (PD2) |
| U3 | Generator line refs `:120`, `:121-146`, `:148-158` | The generator is 331 lines: operator merge `:218-219`, api.listen force `:221-231`, defaults `:233-268`, ezviz streams (step 6) `:270-294`, forced API keys (step 7, D20) `:296-310`, write `:312-323`. | The RTSP policy runs after step 7, before the write. |
| U4 | C5: extend `tests/test_go2rtc_config_gen.py` (4-argument `run_main`) | 257 lines; helpers `run_main` (4 args) and `run_main5` (cameras dir); `test_no_dir_arg_is_unchanged` compares `streams` and `api` against a frozen pre-W-23 generator (`tests/fixtures/go2rtc-config-gen.main-9000f91.py`, blob-hash pinned). | New `run_rtsp` helper; the frozen-fixture test stays green because it compares only `streams` and `api`. The fixture is never edited. |
| U5 | C1: `go2rtc-run` is the generator call plus the exec line | `go2rtc-run` is 37 lines: generator call `:17-22`, `/logs` tee setup `:33`, the W-23 `ezviz-rearm` background child `:36`, exec/tee line `:37`. `tests/go2rtc-run.test.sh` (W-23 T14) runs it against a stub `$SNAP` and pins "script + 5 args". | The bootstrap goes between `umask` and the generator call; `:33-37` are untouched. The existing test is extended; its "script + 5 args" check becomes "script + 5 args + 2 options" (an adaptation of W-23's assertion to the new shape, nothing else in it changes). |
| U6 | W-11 D9 adds a `sed` stage on the exec line | W-11 is **not on main**; the exec line has no `sed`. | Unchanged rule: this plan never edits `:33-37`. |
| U7 | E7: configure hook `:13-38`, restarts nginx and certsync | 47 lines: validations `:13-39` (W-23 added `disk-floor-gib` `:37-39`), the ezviz unlatch `:43` (snap's python3.12), restart `:47`. `tests/configure-ezviz.test.sh` stubs `snapctl` on PATH. | The `rtsp.access` validation goes after `:39`; the D9 restart after `:47`. A new hermetic suite follows the configure-ezviz pattern, with a stub python3.12 so the unlatch line is a no-op. |
| U8 | D8: `cfg_get` at `lib-wait.sh:28`, sourced by five scripts | Unchanged: `:28`; sourced by `validate-config`, `imports-probe`, `nginx-run`, `certsync-run`, `frigate-run`. Not by `go2rtc-run`. | `go2rtc-run` sources it (all functions, no side effects at source time). |
| U9 | E8/C4: new app, no plugs | W-23 added two apps (`ezviz-check`, `disk-guard`). The smoke app census pins **exactly 5 daemon apps** (`spike-smoke.sh:261-277`); `tests/w23-packaging.test.sh:23` pins the go2rtc app block. | `rtsp-credentials` is not a daemon, so the census stays 5; the go2rtc app block is untouched. A packaging check pins the new app block. |
| U10 | E3/V6: smoke loopback ffprobe at `:580-581`/`:716` | `spike-smoke.sh` is 2284 lines: loopback ffprobe `:714-718`, net checks `:1153-1163` (no `:8554` check today), PR#3 bridge block `:1724-1799`, AppArmor scan `:2057+` (already allowlists `comm="go2rtc-run".*capname="dac_override"`), nvr-safe harmlessness proof `:2272-2280`. The app census's `SKIP (version-skew):` rule (`:268-273`) is the house precedent for SF4. | V12 goes after the net checks (both modes); the full-gate W-16 block after the bridge block. |
| U11 | `tests/*.mutate.sh` pattern | Main has no mutate script yet; W-15's branch adds `tests/hub/ha-check.mutate.sh` (copy, perl-mutate, run the suite, report killed/SURVIVED/NOT APPLIED). | `tests/w16.mutate.sh` follows that shape, mutating a scratch copy of the tree. |
| U12 | CI runs `python3 -m unittest discover -s tests` (`lint-test.yml:68-76`) | Now `lint-test.yml:90-102`; it also runs every `tests/*.test.sh` and `tests/*/*.test.sh`. Shellcheck targets are `spike/bin/* snap/hooks/* tests/*.sh tests/hub/*.sh tests/ezviz/*.sh` (`:44`); **`tests/lib/*.sh` is not a target**. CI is ubuntu-26.04, Python 3.14, shellcheck 0.11. | New harness libraries go at `tests/lib-rtsp-*.sh` (beside `tests/lib-go2rtc-logs.sh`) so shellcheck covers them. Every new `tests/*.test.sh` runs in CI automatically. |
| U13 | E5/D11: Home Assistant on a separate machine | **W-15 (PR #13, `feat/w15-ha-hookup`, not merged):** Home Assistant runs **on the hub** and reads `rtsp://127.0.0.1:8554/<cam>` over loopback with the RTSP URL template **empty** (W-15 plan PD3). The hub's config binds `rtsp.listen: 127.0.0.1:8554` (`tests/hub/make-config.sh:21-25,68`); W-15's `ha-check.sh` asserts 8554 is loopback-only. W-15 also found the integration reads the template only once it has found a stream (W-15 plan C2). | Under decision 1 the hub is `auth / loopback / snap`: no D3 notice, `frigate.rtsp-credentials` prints the loopback line, V12 expects `loopback`, HA unchanged. **The brief's requirement "loopback must keep working" is pinned three times:** V1(j) (generator, hub shape), E6/E10 in the real-go2rtc suite (Task 3), V15 in the gate VM (Task 7). The README's template line says it applies to a Home Assistant on another machine. W-15 adds 22 lines to `tests/test_go2rtc_config_gen.py`: expect a textual merge there (Task 11). |
| U14 | D3/R9: the production host tracks `latest/edge` | The laptop's Frigate is gone; Frigate runs on the hub, bound to loopback, and the hub's firewall admits only 22 and 443 (decision 2). The hub runs a held `--dangerous` install (W-23). | Appendix A is not executed (decision 2). The merge step quotes §4a row "1 / 3" adapted to the hub's loopback bind: `auth / loopback / snap`, HA unchanged, V12 `loopback`. |
| U15 | §4a/D3/C8/V10: twelve answer pairs, an install hook for option 2 | Decision 1 = option 1. | **Built:** option 1 only. **Not built:** `snap/hooks/install` (C8), the option-2 anonymous-LAN notice, the V10 variants for options 2–4. `RTSP_ACCESS_DEFAULT=auth` is the single constant (PD1). |
| U16 | Main had no install hook | Still none (`snap/hooks/` = `configure`, `pre-refresh`). | Nothing to adapt (U15). |
| U17 | V2–V14 on `m8-gate` | From this session the LXD socket is not accessible, so the VM's existence was **not verified**. | Task 10 checks it first and stops (reports blocked) if it is gone. |

## 2. Plan decisions

- **PD1. One shipped default, one source.** `spike/bin/lib-rtsp.sh` holds `RTSP_ACCESS_DEFAULT=auth`, `RTSP_USER=frigate` and `RTSP_PW_NAME=GO2RTC_RTSP_PASSWORD`. `go2rtc-run`, the configure hook and `rtsp-credentials` source it. The generator's `DEFAULT_RTSP_ACCESS`, `SNAP_RTSP_USERNAME` and placeholder name must equal them (a unit test compares the text, as `test_starttimeout_constant_matches_helper` does). V12 reads the installed snap's copy. *Reason:* the spec's V12 rule asks for "the same single constant the snap uses".
- **PD2. Named generator options** (U2). *Reason:* the 5th positional slot is taken; named options cannot be confused with the cameras dir and keep `test_main_argument_counts` meaningful.
- **PD3. The credentials directory is created in every mode** (SF4, A6's fix). Its existence means "a W-16 revision ran here" and survives `snap revert`.
- **PD4. A real-go2rtc suite runs before any snap build** (`tests/go2rtc-auth.test.sh`, Task 3): the real generator plus the pinned go2rtc v1.9.14 binary on the laptop/CI, probed on loopback and on the machine's own non-loopback address. It proves V3, V4, V4b, V5, V7, V14 and the loopback exemption in seconds, and gives the mutation script a fast kill path. It needs no ffmpeg: a correct login on an unknown stream answers `404` (auth passed), an anonymous one `401`. *Reason:* the VM gate is slow and serialized; the auth behaviour is go2rtc's, not the snap's.
- **PD5. V12 is a pure function** (`rtsp_v12_verdict` in `tests/lib-rtsp-v12.sh`) fed by a few read-only facts that `spike-smoke.sh` gathers. *Reason:* SF4's branch table is the riskiest logic on the production path; a pure function is unit- and mutation-testable without a host.
- **PD6. Nit D taken as a label:** under decision 1, scope `lan` with source `none` can only come from an explicit `rtsp.access=open`; V12 reports it as `OPEN` (not a pass, not failing) when the applied mode is `open`, and FAILs otherwise. *Reason:* D8 calls `open` an explicit owner opt-in; the gate must not fail a documented owner choice, and must still catch an anonymous LAN listener the owner did not choose.
- **PD7. An `rtsp` section that is not a mapping, or a missing or null `listen`, is normalised** to the go2rtc default `listen: ":8554"` with a WARN. *Reason:* go2rtc then listens on `:8554` on every address; the scope marker must say `lan`, not `off` (Review Focus 1).
- **PD8. Invalid `rtsp.access` at go2rtc start fails closed** with `go2rtc-run: ERROR rtsp.access is not auth|loopback|open; refusing to start`. *Reason:* a pre-W-16 revision accepted any value (no validation), so a refresh can meet one; the generator would exit 2 silently under `set -e`.

### SF4 and nits A–D (A6)

| Item | Taken in | How |
|---|---|---|
| **SF4** | PD3 (Task 2), Task 6, Task 7, Task 8 | A6's three branches, with A6's labels verbatim: markers missing **and** the installed revision has no `bin/rtsp-credentials` **and** `/var/snap/frigate/common/credentials` exists → **FAIL `pre-W-16 after revert`**; markers missing, no `bin/rtsp-credentials`, no credentials dir → a labelled **`PRE-W16`** result, reported but not failing, printed as `SKIP (version-skew):` (the app census's convention) with the anonymous DESCRIBE result for information; markers missing on a revision that **does** ship `bin/rtsp-credentials` → **FAIL `go2rtc never started`**. The credentials dir is created in every mode (PD3). Task 8's refresh script proves both the `PRE-W16` and the `pre-W-16 after revert` branches on a real install. |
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
2. **A password file an owner wrote by hand with a trailing newline or CRLF** (`echo pw > file`). It is usable; it must not be regenerated, and `rtsp-credentials` must print it without `\r`. → Task 2 case `a5`, Task 4 case `crlf`.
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
| `tests/go2rtc-auth.test.sh` | create | PD4 real-go2rtc suite |
| `tests/configure-rtsp.test.sh` | create | hook validation and D9 |
| `tests/rtsp-credentials.test.sh` | create | D10 behaviour + packaging pin |
| `tests/lib-rtsp-probe.sh`, `tests/lib-rtsp-probe.test.sh` | create | raw RTSP request helper, LAN address |
| `tests/lib-rtsp-v12.sh`, `tests/lib-rtsp-v12.test.sh` | create | PD5 verdict |
| `tests/spike-smoke.sh` | modify | V12 (both modes); full-gate W-16 block (V2–V9, V13–V15) |
| `tests/w16-refresh.sh`, `tests/w16-refresh.test.sh` | create | V10 + SF4 runtime proof (VM only); hermetic guard test |
| `tests/w16.mutate.sh` | create | mutation check over all W-16 suites |
| `README.md` | modify | "Network exposure", options row, notes |
| `docs/w16-findings.md` | create | gate evidence |

**Tasks that change `snap/**` or `spike/**`: Tasks 1, 2, 4 and 5 (four of twelve).** On a PR, `pr-build-snap.yml` builds amd64 + arm64 on Launchpad and uploads both to `latest/edge/PR<N>` on **every push whose diff touches `snap/**`, `spike/**` or `.github/**`**. The plan pushes once, at the end (Task 11), and only on the controller's go; every later fix push that touches those paths costs one more build and upload. Tests-only and README pushes run only `lint-test.yml`.

## 6. Heavy runs (under the lock)

Run each of these as `flock -w 3600 /tmp/claude-1000/chim-suites.lock <command>`:
- the whole CI-equivalent loop (Task 10 step 1): it builds the ezviz venv;
- `bash tests/w16.mutate.sh` (Task 10 step 2): ~60 suite runs;
- `snapcraft pack` (Task 10 step 3);
- every VM run (Task 10 steps 4–5).

Single unit suites (`python3 -m unittest …`, one `bash tests/<x>.test.sh`) run without the lock.

---

## Task 0: build worktree

- [ ] **Step 1: Create it from this plan branch** (it carries the spec and this plan):

```bash
cd /home/joachimmgg/Development/giaever-online-iot/frigate
git fetch origin
git worktree add -b feat/w16-rtsp-login .worktrees/w16-build plan/w16-rtsp-login
cd /home/joachimmgg/Development/giaever-online-iot/frigate/.worktrees/w16-build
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
- Modify: `spike/bin/go2rtc-config-gen.py` (docstring `:20-75`, constants after `:100`, `main()` `:164-171` and before the write `:312`)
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

Policy after the merge and step 7 (D7, D8, PD7):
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
        self.assertEqual(modes, {"rtsp-credentials.source": "0o600", "rtsp-listen.scope": "0o600"})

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
            rc, d, *_ = run_rtsp(None, None, extra)
            self.assertEqual((rc, d), (2, None), extra)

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
Expected: FAILED (errors: `run_rtsp` gets exit 2 for the unknown `--marker-dir` option; `AttributeError: … listen_scope`; `FileNotFoundError … lib-rtsp.sh`). The pre-existing tests still pass.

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

Then the generator, per the Interfaces block: `parse_args` replaces the `len(sys.argv)` check at `:165-171` (usage line gains `[--rtsp-access=auth|loopback|open] [--marker-dir=<dir>]`); `apply_rtsp_policy` and `listen_scope` are called after step 7; the write switches to `_Dumper`; after `os.replace` write the two markers (on `OSError` log `ERROR cannot write rtsp markers: <class>` and return 1). Docstring: the invocation line gains the options; MODEL gains "8. RTSP policy (W-16, D7/D8)" in four lines; the restricted-source DIVERGENCE bullet keeps its text.

- [ ] **Step 4: Run, see them pass**

Run: `python3 -m unittest discover -s tests -p 'test_go2rtc_config_gen.py' 2>&1 | tail -3`
Expected: `OK` (all old and new tests).

- [ ] **Step 5: Create `tests/w16.mutate.sh`** with the generator mutants (Tasks 2–6 append theirs):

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

Run: `bash tests/w16.mutate.sh`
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
- Modify: `tests/w16.mutate.sh` (R-mutants)

**Interfaces:**
- Consumes: `lib-wait.sh` `cfg_get`; `lib-rtsp.sh` (Task 1); generator options (Task 1).
- Produces: `$SNAP_COMMON/credentials/` (0700, **every mode**, PD3), `GO2RTC_RTSP_PASSWORD` (0600, `auth` only), `$SNAP_DATA/rtsp-access.applied` (one word), `CREDENTIALS_DIRECTORY` in go2rtc's environment, the D3 and D6 lines.

- [ ] **Step 1: Write the failing tests.** In `tests/go2rtc-run.test.sh`:
  - make the stub tree carry the two libraries: `cp spike/bin/lib-wait.sh spike/bin/lib-rtsp.sh "$S/bin/"`;
  - replace the python3.11 stub with one that answers the password call and models the generator:

```sh
#!/bin/sh
# -I -c: the password generator call (go2rtc-run's only -c use); print a fixed 32-char token, no newline.
if [ "$1" = "-I" ] && [ "$2" = "-c" ]; then [ -n "${STUB_PW_FAIL:-}" ] && exit 1; printf '%s' QZSTUBTOKEN0123456789abcdefghijk; exit 0; fi
printf '%s\n' "$#" "$@" > "$SNAP_DATA/gen.argv"
for a in "$@"; do case "$a" in --marker-dir=*) md=${a#--marker-dir=} ;; esac; done
[ -n "${md:-}" ] && { echo "${STUB_SCOPE:-lan}" > "$md/rtsp-listen.scope"; echo "${STUB_SOURCE:-snap}" > "$md/rtsp-credentials.source"; }
exit 0
```

  - a stub `snapctl` in `$T/path` (`get rtsp.access` prints `$STUB_ACCESS` when set, else nothing, exit 0);
  - the go2rtc stub also writes `printf '%s' "${CREDENTIALS_DIRECTORY:-unset}" > "$SNAP_DATA/g2r.credsdir"`;
  - every run gets `SNAP_COMMON=$C` and `PATH=$T/path:$PATH`;
  - update the existing argv checks: `"generator got script + 5 args + 2 options" 8`, and add `"generator option 1" "--rtsp-access=auth"` (line 8 of `gen.argv`) and `"generator option 2" "--marker-dir=$D"` (line 9). Lines 2–7 keep their existing checks.

Then add a `runcase NAME [VAR=value ...]` helper that runs the script with fresh `$D`/`$C` per name (or the previous name's dirs when `KEEP=<name>`), and these cases (each `check` names its case):

| Case | Setup | Expected |
|---|---|---|
| `a1` fresh auth | — | rc 0; `$C/credentials` mode 700; `GO2RTC_RTSP_PASSWORD` mode 600, 32 bytes (`wc -c`), equal to the stub token; D3 line count 1 in output; `rtsp-access.applied` = `auth`; `g2r.credsdir` = `$C/credentials`; token count in output 0 (`grep -c -F -f` the password file) |
| `a2` restart | `KEEP=a1` | file bytes unchanged (`cmp` against a copy taken after a1); D3 count 0 |
| `a3` loopback scope | `STUB_SCOPE=loopback` | file created; D3 count 0 |
| `a4` operator source | `STUB_SOURCE=operator` | D3 count 0 |
| `a5` hand-written files | pre-seed `printf 'QZHAND\n'`, then `printf 'QZHAND\r\n'` | not regenerated (content unchanged); D3 count 0 |
| `a6` empty / whitespace | pre-seed `: >` then `printf '  \n'` | regenerated to the stub token; rc 0 |
| `a7` directory in place | `mkdir $C/credentials/GO2RTC_RTSP_PASSWORD` | rc 1; the D6 ERROR line; no `go2rtc.pid`; no `rtsp-access.applied` (N6); still a directory |
| `a8` generator of password fails | `STUB_PW_FAIL=1` | rc 1; D6 ERROR line; no `go2rtc.pid`; no `GO2RTC_RTSP_PASSWORD.tmp` left |
| `m1` loopback mode | `STUB_ACCESS=loopback` | rc 0; `$C/credentials` exists, mode 700 (**SF4**); no password file; applied = `loopback`; option `--rtsp-access=loopback` |
| `m2` open mode | `STUB_ACCESS=open` | as m1 with `open` |
| `m3` bad value | `STUB_ACCESS=bogus` | rc 1; the PD8 ERROR line; no `go2rtc.pid`; generator not called (no `gen.argv`) |
| `m4` unset | — (as a1) | `--rtsp-access=auth` |

- [ ] **Step 2: Run, see it fail**

Run: `bash tests/go2rtc-run.test.sh`
Expected: exit 1; `FAIL - generator got script + 5 args + 2 options [want 8 got 6]` and FAIL lines for every new case.

- [ ] **Step 3: Implement.** Replace `go2rtc-run:15-22` with (the header comment gains one paragraph on the credential model, D4–D6):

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
    "$SNAP/config/go2rtc.yaml.in" \
    "$SNAP_DATA/config/config.yml" \
    "$SNAP" \
    "$SNAP_DATA/go2rtc.yaml" \
    "$SNAP_DATA/ezviz/cameras" \
    --rtsp-access="$MODE" --marker-dir="$SNAP_DATA"
SCOPE=""; SOURCE=""
read -r SCOPE < "$SNAP_DATA/rtsp-listen.scope" || true
read -r SOURCE < "$SNAP_DATA/rtsp-credentials.source" || true
if [ "$NEW_PW" = 1 ] && [ "$SCOPE" = lan ] && [ "$SOURCE" = snap ]; then
    echo "go2rtc-run: RTSP login now required for LAN clients; see 'sudo frigate.rtsp-credentials'"
fi
printf '%s\n' "$MODE" > "$SNAP_DATA/rtsp-access.applied"
export CREDENTIALS_DIRECTORY="$CRED_DIR"
```

- [ ] **Step 4: Run, see it pass**

Run: `bash tests/go2rtc-run.test.sh`
Expected: every line `ok`, exit 0.

- [ ] **Step 5: Mutants.** Append to `tests/w16.mutate.sh` (and add `go2rtc-run` to the baseline loop's suites):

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

Run: `bash tests/w16.mutate.sh`
Expected: 20 `killed`, exit 0.

- [ ] **Step 6: Commit**

```bash
git add spike/bin/go2rtc-run tests/go2rtc-run.test.sh tests/w16.mutate.sh
git commit -m "feat(go2rtc): generate the RTSP password at start, fail closed, export CREDENTIALS_DIRECTORY (W-16 T2)"
```

---

## Task 3: the real-go2rtc suite (PD4)

**Files:**
- Create: `tests/lib-rtsp-probe.sh`, `tests/lib-rtsp-probe.test.sh`
- Create: `tests/go2rtc-auth.test.sh`
- Modify: `tests/w16.mutate.sh`

**Interfaces:**
- Produces, `tests/lib-rtsp-probe.sh` (bash, sourced):
  - `rtsp_req METHOD HOST PORT PATH [TOKEN]` → prints the status code (`401`, `200`, `404`, …), `refused` or `noanswer`; one request, ≤ 5 s (`timeout 5`); `TOKEN` is a base64 Basic token, sent as `Authorization: Basic TOKEN`; `ANNOUNCE` sends `Content-Type: application/sdp` and `Content-Length: 0`.
  - `rtsp_token_file USER FILE` → prints `base64(USER:<first line of FILE with \r\n stripped>)`; the value never touches argv.
  - `rtsp_lan_addr` → the IPv4 source address of the default route (`ip -4 route get 1.1.1.1`), printed only if it is not in `127.0.0.0/8`; else exit 1.
- Consumed by Tasks 6, 7, 8.

- [ ] **Step 1: Write the probe test** `tests/lib-rtsp-probe.test.sh`: a python3 one-connection fake RTSP server on `127.0.0.1:<random>` that records the request to a file and answers a status given in an env var; checks: `rtsp_req DESCRIBE` returns `401`/`200` as configured; the recorded request has the `Authorization: Basic <token>` line only when a token is given; `ANNOUNCE` carries `Content-Length: 0`; a closed port → `refused`; `rtsp_token_file frigate <file with "QZPW\r\n">` equals `printf 'frigate:QZPW' | base64 -w0`; `rtsp_lan_addr` prints nothing starting with `127.`. The server is stopped by its PID in the EXIT trap.

- [ ] **Step 2: Write the e2e test** `tests/go2rtc-auth.test.sh`:

```bash
#!/usr/bin/env bash
# W-16 PD4: the REAL generator + the REAL pinned go2rtc v1.9.14 binary, probed on loopback and on this machine's own
# non-loopback address. No snap, no ffmpeg: a correct login on an unknown stream answers 404 (auth passed), an
# anonymous non-loopback request 401. go2rtc is fetched once by the URL and sha256 pinned in snap/snapcraft.yaml into
# ${XDG_CACHE_HOME:-~/.cache}/frigate-tests/ (or GO2RTC_BIN). SKIPs (exit 0) offline or off amd64, unless CI=true or
# W16_E2E_REQUIRED=1, which turn a SKIP into a FAIL.   Run: bash tests/go2rtc-auth.test.sh
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
. tests/lib-rtsp-probe.sh
fail=0; T=$(mktemp -d); PIDS=()
trap 'for p in "${PIDS[@]}"; do kill "$p" 2>/dev/null; done; rm -rf "${T:?}"' EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
skip() { if [ "${CI:-}" = true ] || [ "${W16_E2E_REQUIRED:-}" = 1 ]; then echo "FAIL - $1"; exit 1; fi; echo "SKIP - go2rtc-auth.test: $1"; exit 0; }
```

then, in order:
  1. go2rtc binary: `GO2RTC_BIN` if set; else on `x86_64` parse `URL` (`grep -oE 'https://github.com/AlexxIT/go2rtc/releases/download/v[0-9.]+/go2rtc_linux_amd64'`) and `SHA` (the 64-hex on the line after it) from `snap/snapcraft.yaml`, reuse `$CACHE/go2rtc-$SHA` when `sha256sum -c` passes, else `curl -fsSL` to a temp file, verify, `mv`. Failure → `skip "go2rtc v1.9.14 unavailable"`. `LAN=$(rtsp_lan_addr) || skip "no non-loopback IPv4 address"`.
  2. `start NAME MODE CONFIG_TEXT`: writes `config.yml`, runs `python3 -I spike/bin/go2rtc-config-gen.py spike/config/go2rtc.yaml.in "$T/NAME/config.yml" "$T/NAME/snap/frigate/x1" "$T/NAME/go2rtc.yaml" --rtsp-access=MODE --marker-dir="$T/NAME"` (`GEN` env overrides the path, for the mutate script), rewrites only `127.0.0.1:1984` → `127.0.0.1:$AP` in the output (a test-only port move), writes `$T/NAME/creds/GO2RTC_RTSP_PASSWORD` from `python3 -c 'import secrets,sys; sys.stdout.write(secrets.token_urlsafe(24))'`, starts `CREDENTIALS_DIRECTORY=$T/NAME/creds "$G2R" -config "$T/NAME/go2rtc.yaml" > "$T/NAME/log" 2>&1 &`, records the PID, and waits ≤ 10 s for `RP` to listen. Ports `RP`, `AP`, `WP` come from a python `socket.bind(('',0))` helper; the config text sets `rtsp: {listen: ":RP"}` (or the variant below) and `webrtc: {listen: "127.0.0.1:WP"}`. `stop NAME` kills that PID.
  3. Checks, case `auth` (`start auth auth` with `listen: ":RP"`):

| Id | Probe | Want |
|---|---|---|
| E1 (V3) | `rtsp_req DESCRIBE $LAN $RP /test` | `401` |
| E2 (V7) | `rtsp_req ANNOUNCE $LAN $RP /test` | `401` |
| E3 (V4) | `rtsp_req DESCRIBE $LAN $RP /qznosuch "$(rtsp_token_file frigate $PWF)"` | `404` |
| E4 (V4b) | token `frigate:${GO2RTC_RTSP_PASSWORD}` (literal) | `401` |
| E5 (V5) | token `frigate:QZWRONG` | `401`; then `grep -c 'failed authentication' log` ≥ 1; `grep -F -c -f $PWF log` = 0 |
| E6 (loopback exemption) | `rtsp_req DESCRIBE 127.0.0.1 $RP /qznosuch` (no token) | `404` |
| E7 (V14) | `curl -s 127.0.0.1:$AP/api/streams` | count of `/snap/frigate/` ≥ 1 and of `/snap/***/` = 0, in the body and in `log` |
| E8 (V9) | `grep -F -c -f $PWF go2rtc.yaml` / `curl -s 127.0.0.1:$AP/api/config` | `0` / `0`; `grep -cxF '  password: "${GO2RTC_RTSP_PASSWORD}"' go2rtc.yaml` = 1 |

  E7 is the first run of the spec's **[UNVERIFIED]** V14 field: if the unmutated tree gives a `/snap/frigate/` count of 0, stop and report it (record which top-level keys the body has, names only); do not weaken the check.

  Case `nocreds` (same config, go2rtc started **without** `CREDENTIALS_DIRECTORY`): E9: `DESCRIBE $LAN /qznosuch` with the right token → `401`, and with the literal-placeholder token → `404` (documents V4's catch: without the export the password is the public string `${GO2RTC_RTSP_PASSWORD}`). Case `open`: E10 anonymous `$LAN /qznosuch` → `404`. Case `hub` (`auth` mode, `listen: "127.0.0.1:RP"`, W-15's shape): E11 anonymous loopback `/qznosuch` → `404` (Home Assistant on the hub keeps reading without a login); `rtsp_req OPTIONS $LAN $RP /` → `refused`; markers read `loopback` and `snap`.

- [ ] **Step 3: Run, see it fail** — before the generator change this task cannot fail (Task 1 is in). So prove the suite can fail: run it against the pre-W-16 generator:

Run: `git show origin/main:spike/bin/go2rtc-config-gen.py > "$(mktemp -d)/gen.py"` then `GEN=<that path> bash tests/go2rtc-auth.test.sh`
Expected: exit 1 (the old generator rejects the options with exit 2, so the start fails); record the output. Then `GEN=<a copy of the current generator with the snap credential block deleted>` → `FAIL - E1 … [want 401 got 404]`.

- [ ] **Step 4: Run, see it pass**

Run: `bash tests/lib-rtsp-probe.test.sh && bash tests/go2rtc-auth.test.sh`
Expected: every line `ok`, both exit 0, no SKIP line on the laptop (if it SKIPs, fix the cause; the SKIP is only for offline runs).

- [ ] **Step 5: Mutants.** Add `go2rtc-auth` and `lib-rtsp-probe` to the baseline loop and append:

```bash
mutate "E-G6 username through \${} (e2e)"     $G 's/rtsp\["username"\] = SNAP_RTSP_USERNAME/rtsp["username"] = QuotedStr("\${GO2RTC_RTSP_USERNAME}")/' go2rtc-auth
mutate "E-G12 no snap credential written"     $G 's/(rtsp\["password"\] = QuotedStr\(SNAP_RTSP_PASSWORD_REF\))/pass/' go2rtc-auth
mutate "P1 probe drops the token"             tests/lib-rtsp-probe.sh 's/Authorization: Basic/X-Ignored: Basic/' lib-rtsp-probe
mutate "P2 loopback accepted as LAN address"  tests/lib-rtsp-probe.sh 's/grep -v \x27\^127\\\.\x27/cat/' lib-rtsp-probe
```

Run: `bash tests/w16.mutate.sh`
Expected: 24 `killed`, exit 0.

- [ ] **Step 6: Commit**

```bash
git add tests/lib-rtsp-probe.sh tests/lib-rtsp-probe.test.sh tests/go2rtc-auth.test.sh tests/w16.mutate.sh
git commit -m "test(go2rtc): real go2rtc v1.9.14 login suite — LAN 401, loopback exempt, placeholder resolved, no mangling (W-16 T3)"
```

---

## Task 4: configure hook: validation and the D9 restart

**Files:**
- Modify: `snap/hooks/configure` (after `:39`; after `:47`)
- Create: `tests/configure-rtsp.test.sh`
- Modify: `tests/w16.mutate.sh`

**Interfaces:**
- Consumes: `lib-rtsp.sh`; `$SNAP_DATA/rtsp-access.applied` (Task 2).

- [ ] **Step 1: Write the failing test** `tests/configure-rtsp.test.sh`, on the `configure-ezviz.test.sh` pattern: stub `snapctl` on PATH (logs every call to `$CFG_LOG`; `get rtsp.access` prints `$CFG_ACCESS` if set; `services frigate.go2rtc` prints the two-line table with `$CFG_G2R_STATE` (`active`/`inactive`) in the Current column); `$SNAP/opt/ezviz-py/bin/python3.12` is a stub that exits 0; `$SNAP/bin/lib-rtsp.sh` is a copy of the real one. Cases (`R` = the rtsp restart line count, `grep -c '^restart frigate.go2rtc$'`):

| Case | Input | Want |
|---|---|---|
| `bogus` | `CFG_ACCESS=bogus` | rc 1; output has `configure: rtsp.access must be auth|loopback|open`; R 0 |
| `case` | `CFG_ACCESS=AUTH` | rc 1 (Review Focus 5) |
| `space` | `CFG_ACCESS=' auth'` | rc 1 (Review Focus 5) |
| `same` | applied `auth`, `CFG_ACCESS=auth` | rc 0; R 0; nginx/certsync restart line still 1 |
| `unset` | applied `auth`, unset | rc 0; R 0 (unset = `auth`, nit 1) |
| `change` | applied `auth`, `CFG_ACCESS=loopback` | rc 0; R 1 |
| `unset-from-open` | applied `open`, unset | R 1 |
| `first-active` | no applied file, `CFG_G2R_STATE=active` | R 1 |
| `install` | no applied file, `CFG_G2R_STATE=inactive` | R 0; rc 0 |
| `ports` | `CFG_PORTS=5000` | rc 1 (existing check unaffected) |

- [ ] **Step 2: Run, see it fail**

Run: `bash tests/configure-rtsp.test.sh`
Expected: exit non-zero; `bogus`, `case`, `space`, `change`, `unset-from-open`, `first-active` FAIL.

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
A=""; if [ -r "$SNAP_DATA/rtsp-access.applied" ]; then read -r A < "$SNAP_DATA/rtsp-access.applied" || true; fi
if [ -n "$A" ]; then
    [ "${R:-$RTSP_ACCESS_DEFAULT}" = "$A" ] || snapctl restart frigate.go2rtc 2>/dev/null || true
elif snapctl services frigate.go2rtc 2>/dev/null | grep -q ' active'; then
    snapctl restart frigate.go2rtc 2>/dev/null || true
fi
```

The header comment's "restart … only nginx and certsync" sentence gains "and go2rtc when rtsp.access changed (W-16 D9)".

- [ ] **Step 4: Run, see it pass**

Run: `bash tests/configure-rtsp.test.sh && bash tests/configure-ezviz.test.sh`
Expected: both exit 0.

- [ ] **Step 5: Mutants** (add `configure-rtsp` to the baseline loop):

```bash
H=snap/hooks/configure
mutate "H1 restart on every set"     $H 's/\[ "\$\{R:-\$RTSP_ACCESS_DEFAULT\}" = "\$A" \] \|\| snapctl/snapctl/' configure-rtsp
mutate "H2 never restart on change"  $H 's/\[ "\$\{R:-\$RTSP_ACCESS_DEFAULT\}" = "\$A" \] \|\| snapctl restart frigate\.go2rtc/: || true/' configure-rtsp
mutate "H3 no validation"            $H 's/\|\| rtsp_access_valid "\$R" \|\| fail/|| true || fail/' configure-rtsp
mutate "H4 unset compared as open"   $H 's/\$\{R:-\$RTSP_ACCESS_DEFAULT\}/${R:-open}/' configure-rtsp
mutate "H5 no first-start restart"   $H 's/elif snapctl services/elif false \&\& snapctl services/' configure-rtsp
```

Run: `bash tests/w16.mutate.sh` → 29 `killed`, exit 0.

- [ ] **Step 6: Commit**

```bash
git add snap/hooks/configure tests/configure-rtsp.test.sh tests/w16.mutate.sh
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
- Produces: exact output (D10, F4, nit 6):

| State | stdout | stderr | rc |
|---|---|---|---|
| non-root (`$EUID` ≠ 0) | — | `run with sudo` | 1 |
| either marker missing | — | `go2rtc has not started on this revision` | 1 |
| scope `loopback` | `RTSP is bound to loopback; no LAN credential needed` | — | 0 |
| scope `off` | `RTSP listener is off` | — | 0 |
| scope `lan`, source `operator` | `RTSP login: the operator's credentials in config.yml (go2rtc.rtsp) are in use` | — | 0 |
| scope `lan`, source `none` | `no RTSP credential is in use; LAN clients connect without a login (rtsp.access=open)` | — | 0 |
| scope `lan`, source `snap`, file usable | `username: frigate` / `password: <value>` / `ha-template: rtsp://frigate:<value>@<frigate-host>:8554/{{ live.streams.values() \| first }}` (3 lines; `<frigate-host>` literal; value = first line, `\r` stripped) | — | 0 |
| scope `lan`, source `snap`, file unusable | — | `the RTSP password file is missing or unusable; restart go2rtc` | 1 |
| any other marker value | — | `unexpected marker value; restart go2rtc` | 1 |

- [ ] **Step 1: Write the failing test** `tests/rtsp-credentials.test.sh`: runs `bash spike/bin/rtsp-credentials` with `SNAP` = a stub tree holding `bin/lib-rtsp.sh`, `SNAP_DATA`/`SNAP_COMMON` = temp dirs, and `W16_EUID` overriding `$EUID` (the script uses `${W16_EUID:-$EUID}`; the variable is a test seam only and the README does not mention it). One case per table row, plus `crlf` (file `QZPW\r\n` → `password: QZPW`, no `\r` in any line, Review Focus 2). Checks compare stdout and stderr exactly and the rc; the non-root case asserts `wc -c` of stdout is 0. Packaging checks, in the same file, with the `blk` helper copied from `tests/w23-packaging.test.sh`: the `rtsp-credentials` app block is exactly `command: bin/rtsp-credentials` with no `plugs`, `daemon` or `extensions`; `spike/bin/rtsp-credentials` is executable; the `go2rtc` app block is unchanged (same check as `w23-packaging.test.sh:23`).

- [ ] **Step 2: Run, see it fail**

Run: `bash tests/rtsp-credentials.test.sh`
Expected: exit 1; every case FAIL (`No such file`).

- [ ] **Step 3: Implement** `spike/bin/rtsp-credentials` per the table (header comment: D10, why markers and not `snapctl get`), and the app entry:

```yaml
  # W-16 D10: on-demand; prints the RTSP login (root only). Reads markers + $SNAP_COMMON only, so no plugs.
  rtsp-credentials:
    command: bin/rtsp-credentials
```

- [ ] **Step 4: Run, see it pass**

Run: `bash tests/rtsp-credentials.test.sh && bash tests/w23-packaging.test.sh`
Expected: both exit 0.

- [ ] **Step 5: Mutants** (add `rtsp-credentials` to the baseline loop):

```bash
C=spike/bin/rtsp-credentials
mutate "C1 source checked before scope" $C 's/case "\$SCOPE" in/case "loopbackX" in/' rtsp-credentials
mutate "C2 non-root allowed"            $C 's/\[ "\$\{W16_EUID:-\$EUID\}" -eq 0 \] \|\|/true ||/' rtsp-credentials
mutate "C3 missing markers exit 0"      $C 's/go2rtc has not started on this revision" >&2; exit 1/go2rtc has not started on this revision" >\&2; exit 0/' rtsp-credentials
mutate "C4 CR kept"                     $C 's/PW=\$\{PW%\$\x27\\r\x27\}/:/' rtsp-credentials
```

Run: `bash tests/w16.mutate.sh` → 33 `killed`, exit 0.

- [ ] **Step 6: Commit**

```bash
git add spike/bin/rtsp-credentials snap/snapcraft.yaml tests/rtsp-credentials.test.sh tests/w16.mutate.sh
git commit -m "feat(snap): frigate.rtsp-credentials — print the RTSP login or why none is needed (W-16 T5)"
```

---

## Task 6: V12 verdict (SF4, nit D)

**Files:**
- Create: `tests/lib-rtsp-v12.sh`, `tests/lib-rtsp-v12.test.sh`
- Modify: `tests/w16.mutate.sh`

**Interfaces:**
- Produces: `rtsp_v12_verdict APPLIED SCOPE SOURCE CRED_DIR HAS_APP PROBE` → prints exactly one line `KIND<TAB>message` and returns 0. `APPLIED`, `SCOPE`, `SOURCE` are the marker words or `-` when the file is missing; `CRED_DIR` and `HAS_APP` are `1`/`0`; `PROBE` is `rtsp_req`'s answer (Task 3). `KIND` ∈ `PASS FAIL SKIP OPEN`.

Order and messages (the labels in **bold** are A6's, verbatim):

| # | Condition | KIND | message |
|---|---|---|---|
| 1 | any marker `-`, `HAS_APP=1` | FAIL | `rtsp V12: **go2rtc never started** (markers missing on a revision that ships rtsp-credentials)` |
| 2 | any marker `-`, `HAS_APP=0`, `CRED_DIR=1` | FAIL | `rtsp V12: **pre-W-16 after revert** (markers missing, /var/snap/frigate/common/credentials present)` |
| 3 | any marker `-`, `HAS_APP=0`, `CRED_DIR=0` | SKIP | `rtsp V12: **PRE-W16** (installed revision predates W-16); anonymous LAN DESCRIBE answered PROBE` |
| 4 | scope `loopback`/`off`, probe `refused` | PASS | `rtsp V12: loopback (scope SCOPE, LAN connect refused)` |
| 5 | scope `loopback`/`off`, other probe | FAIL | `rtsp V12: scope SCOPE but the LAN address answered PROBE, want refused` |
| 6 | scope `lan`, source `snap`/`operator`, probe `401` | PASS | `rtsp V12: 401 (scope lan, source SOURCE)` |
| 7 | scope `lan`, source `snap`/`operator`, other | FAIL | `rtsp V12: scope lan, source SOURCE, anonymous LAN DESCRIBE answered PROBE, want 401` |
| 8 | scope `lan`, source `none`, applied `open` | OPEN | `rtsp V12: OPEN (rtsp.access=open set by the owner; LAN RTSP is anonymous, anonymous DESCRIBE answered PROBE)` |
| 9 | scope `lan`, source `none`, applied ≠ `open` | FAIL | `rtsp V12: anonymous LAN RTSP (scope lan, source none) with rtsp.access applied APPLIED` |
| 10 | anything else | FAIL | `rtsp V12: unexpected markers (applied APPLIED, scope SCOPE, source SOURCE)` |

Rows 1–3 are SF4. Row 1 is checked before row 2: a W-16 revision whose markers are missing has never started go2rtc, whatever the credentials dir says.

- [ ] **Step 1: Write the failing test** `tests/lib-rtsp-v12.test.sh`: one `check` per row (and per probe/scope variant inside rows 4–7: `off`+`refused`, `loopback`+`401`, `lan`+`200`, `lan`+`noanswer`), asserting the whole output line. Plus: each of the three markers alone set to `-` reaches rows 1–3; `HAS_APP=1 CRED_DIR=1` with markers missing is row 1.

- [ ] **Step 2: Run, see it fail**

Run: `bash tests/lib-rtsp-v12.test.sh` → exit 1 (`lib-rtsp-v12.sh: No such file`).

- [ ] **Step 3: Implement** `rtsp_v12_verdict` (a `case` ladder in the table's order; no I/O besides the one `printf`).

- [ ] **Step 4: Run, see it pass** → `bash tests/lib-rtsp-v12.test.sh` exit 0.

- [ ] **Step 5: Mutants** (add `lib-rtsp-v12` to the baseline loop):

```bash
V=tests/lib-rtsp-v12.sh
mutate "V1 SF4 hard FAIL on every missing marker" $V 's/printf \x27SKIP\\t/printf \x27FAIL\\t/' lib-rtsp-v12
mutate "V2 revert not caught"           $V 's/printf \x27FAIL\\trtsp V12: pre-W-16 after revert/printf \x27SKIP\\trtsp V12: pre-W-16 after revert/' lib-rtsp-v12
mutate "V3 never-started not caught"    $V 's/printf \x27FAIL\\trtsp V12: go2rtc never started/printf \x27SKIP\\trtsp V12: go2rtc never started/' lib-rtsp-v12
mutate "V4 loopback scope accepts 401"  $V 's/(loopback\|off\)\/refused\))/$1|loopback\/401|off\/401)/' lib-rtsp-v12
mutate "V5 lan accepts 200"             $V 's/lan\/snap\/401\|lan\/operator\/401\)/lan\/snap\/401|lan\/operator\/401|lan\/snap\/200)/' lib-rtsp-v12
mutate "V6 any none is OPEN (nit D)"    $V 's/lan\/none\/open\)/lan\/none\/*)/' lib-rtsp-v12
```

(The patterns assume the ladder keys on `"$SCOPE/$SOURCE/$PROBE"`-style strings; write the implementation so that these keys exist, or adjust the patterns without changing what each mutant breaks.)

Run: `bash tests/w16.mutate.sh` → 39 `killed`, exit 0.

- [ ] **Step 6: Commit**

```bash
git add tests/lib-rtsp-v12.sh tests/lib-rtsp-v12.test.sh tests/w16.mutate.sh
git commit -m "test(smoke): V12 verdict — SF4 pre-W-16 branches, loopback, 401, labelled OPEN (W-16 T6)"
```

---

## Task 7: wire V12 and the full-gate checks into `spike-smoke.sh`

**Files:**
- Modify: `tests/spike-smoke.sh`: source the two libraries next to `lib-go2rtc-logs.sh` (`:95-97`); V12 after the net checks (`:1163`); the full-gate block after the bridge block (`:1799`); one finding line after the AppArmor count (`:2079`).

**Interfaces:**
- Consumes: Tasks 3 and 6; `nginx_settle` (`tests/lib/nginx-settle.sh`); `m9_mark`; existing `check`/`pass_`/`fail_`.

The smoke harness itself has no hermetic test (it needs a snap); its verification is Task 10's VM run. The TDD loop here is: shellcheck red → green, and the VM run in Task 10 red-proved by the mutants below.

- [ ] **Step 1: V12 (both modes, read-only).** After `:1163`:

```bash
# --- W-16 V12: the restream login state (read-only; nvr-safe). Plan Task 6 has the branch table (SF4). ---
W16_D=/var/snap/$SNAP_NAME/current; W16_C=/var/snap/$SNAP_NAME/common
w16_m() { local v="-"; [ -r "$1" ] && read -r v < "$1"; printf '%s' "${v:--}"; }
W16_APPLIED=$(w16_m "$W16_D/rtsp-access.applied"); W16_SCOPE=$(w16_m "$W16_D/rtsp-listen.scope")
W16_SOURCE=$(w16_m "$W16_D/rtsp-credentials.source")
W16_CRED=0; [ -d "$W16_C/credentials" ] && W16_CRED=1
W16_APP=0; [ -e "/snap/$SNAP_NAME/current/bin/rtsp-credentials" ] && W16_APP=1
if W16_LAN=$(rtsp_lan_addr); then
  case "$W16_SCOPE" in
    loopback|off) W16_PROBE=$(rtsp_req OPTIONS "$W16_LAN" 8554 /) ;;
    *)            W16_PROBE=$(rtsp_req DESCRIBE "$W16_LAN" 8554 /test) ;;
  esac
  IFS=$'\t' read -r W16_K W16_MSG < <(rtsp_v12_verdict "$W16_APPLIED" "$W16_SCOPE" "$W16_SOURCE" "$W16_CRED" "$W16_APP" "$W16_PROBE")
  case "$W16_K" in
    PASS) pass_ "$W16_MSG" ;; SKIP) echo "SKIP (version-skew): $W16_MSG" ;;
    OPEN) echo "OPEN: $W16_MSG" ;; *) fail_ "$W16_MSG" ;;
  esac
else
  fail_ "rtsp V12: no non-loopback IPv4 address to probe from (a loopback probe cannot show a login)"
fi
```

- [ ] **Step 2: The full-gate block**, gated `if [ "$NVR_SAFE" -eq 0 ]; then … else echo "SKIP (nvr-safe): W-16 RTSP login gate (snap set, restarts, chattr)"; fi`, after `:1799`. Helpers inside it:
  - `w16_settle` — ≤ 60 s until `snap services frigate.go2rtc` shows ` active` and `ss -tln` has `:8554`;
  - `w16_restart` — `systemctl reset-failed snap.frigate.go2rtc.service; snap restart frigate.go2rtc; w16_settle` (D6's recovery form, nit B);
  - `PWF=/var/snap/frigate/common/credentials/GO2RTC_RTSP_PASSWORD`; tokens only via `rtsp_token_file`; secret counts only via `grep -F -c -f "$PWF"`;
  - `W16_CFG_BAK` (declared beside `BRIDGE_CFG_BAK` at the top, restored by the EXIT trap the same way) for the config injections, done with the bridge block's python-yaml edit (`:1739-1757`), writing `go2rtc.rtsp` keys.

  Checks, in this order (each a `check`/`pass_`/`fail_` line whose text starts `w16:`):
  1. `LAN=$(rtsp_lan_addr)` or `fail_` and skip the block.
  2. `snap set frigate rtsp.access=auth`; `w16_settle`; `M=$(date '+%F %T')`.
  3. **V3** `DESCRIBE $LAN /test` → 401 and `/testclip` → 401. **V7** `ANNOUNCE $LAN /test` → 401.
  4. **V4** with the file token → `200` (retry up to 3 times, 5 s apart, while it answers 404/noanswer: the exec producer is starting). **V4b** literal-placeholder token → 401.
  5. **V5** `frigate:QZWRONG` → 401; `journalctl -u snap.frigate.go2rtc --since "$M"` has ≥ 1 `failed authentication`; `grep -F -c -f "$PWF"` over that journal text and over `/var/snap/frigate/current/go2rtc-logs/current` → 0.
  6. **V6** anonymous loopback `DESCRIBE 127.0.0.1 /test` → 200; within 90 s `/api/stats` (`:5001`, as the existing checks read it) shows the gate camera's `camera_fps > 0`.
  7. **V9** `stat -c '%a %U'` → `700 root` (dir) and `600 root` (file); secret count 0 in `go2rtc.yaml`, `curl -s 127.0.0.1:1984/api/config`, `curl -s 127.0.0.1:5001/api/config -H 'Remote-User: admin'`, `config/config.yml`; the placeholder line count 1 in `go2rtc.yaml`.
  8. **V14** `curl -s 127.0.0.1:1984/api/streams`: `/snap/frigate/` ≥ 1, `/snap/***/` 0; `/snap/***/` 0 in the journal since `$M` and in `go2rtc-logs/current`.
  9. **V13** as `$SUDO_USER` (`runuser -u "$SUDO_USER" -- snap run frigate.rtsp-credentials`; no `SUDO_USER` → `SKIP: w16: V13 non-root (no SUDO_USER)`): rc 1, stdout 0 bytes, stderr has `run with sudo`. As root: 3 lines, prefixes `username: frigate`, `password: `, `ha-template: rtsp://frigate:` (counts only).
  10. **V15, the Home Assistant hookup shape (U13):** inject `go2rtc.rtsp.listen: "127.0.0.1:8554"`; `w16_restart`; markers read `loopback`/`snap`; `ss -tln` shows `127.0.0.1:8554` and no `0.0.0.0:8554`/`[::]:8554`; `OPTIONS $LAN /` → `refused`; anonymous loopback `DESCRIBE 127.0.0.1 /test` → 200 (the integration's own URL shape, no credentials); `rtsp-credentials` → `RTSP is bound to loopback; no LAN credential needed`; no D3 line since this restart. Restore the config; `w16_restart`.
  11. **Operator credentials:** inject `username: qzop`, `password: <python secrets.token_urlsafe(24), held in a root 0600 temp file, never printed>`; `w16_restart`; source `operator`; anonymous LAN → 401; the operator token → 200; `rtsp-credentials` → the operator line. Restore; `w16_restart`.
  12. **V8** `snap set frigate rtsp.access=loopback` → (settle) `ss` shows `:8554` only on `127.0.0.1`; `OPTIONS $LAN /` → `refused`; `rtsp-credentials` → loopback line. `=open` → anonymous `DESCRIBE $LAN /test` → 200 (retry as V4); V12's function on the live markers → `OPEN`. `=auth` → V3 again → 401. `check "reject: rtsp.access=bogus → snap set fails" sh -c "! snap set frigate rtsp.access=bogus 2>/dev/null"`. Record `systemctl show -p MainPID --value snap.frigate.go2rtc`; `snap set frigate certsync.interval=60`; `nginx_settle`; MainPID unchanged; `snap unset frigate certsync.interval`; `nginx_settle`.
  13. **V2 / V2b / V2c** (fail closed), one loop over `empty`, `newline`, `dir`: stop go2rtc; replace `$PWF` with an empty file / a file holding `\n` / a directory; `chattr +i` (files only); `snap start frigate.go2rtc || true` (the start is expected to fail); within 30 s the unit is `failed` or `activating` (`systemctl is-active` not `active`), the journal since the mark has `go2rtc-run: ERROR rtsp credentials unavailable; refusing to start`, `ss -tln` has no `:8554`. Then `chattr -i`; `rm -f -- "$PWF"` (files) or `rmdir -- "$PWF"` (dir); `w16_restart` (reset-failed form, nit B); active; `rtsp_pw_usable` true; anonymous LAN → 401.
  14. End state: `rtsp.access` unset (`snap unset frigate rtsp.access`; no restart expected: applied `auth` = default), go2rtc active, frigate API answers (`m9_wait_api 180`).

- [ ] **Step 3: The V11 finding line** after the AppArmor count (`:2079`): `echo "  w16 finding: $(grep -cE 'profile="snap\.frigate\.(go2rtc|rtsp-credentials)"' "$EVIDENCE/denials.txt") go2rtc/rtsp-credentials denial line(s), all covered by the allowlist above when 'unexpected' is 0"`. V11's assertion is the existing global `UNEXPECTED == 0` check, which already fails on any new denial from these profiles; no allowlist entry is added.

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
- `sudo tests/w16-refresh.sh --old <pre-W-16 .snap> --new <W-16 .snap>`; run in the gate VM only. Exit 0 = all PASS. Prints `PASS:`/`FAIL:` lines like the smoke harness.

- [ ] **Step 1: Write the failing guard test** `tests/w16-refresh.test.sh` (hermetic: a stub `snap` on PATH; the script is never allowed to reach a real `snap install`): no arguments → exit 2 and a usage line; a missing file → exit 2; not root (`W16_EUID=1000`) → exit 2 `run as root`; stub `snap list frigate` succeeding (frigate installed) → exit 2 with `frigate is installed: run 'snap remove --purge frigate' first (nit C: rtsp.access must start unset)`; the stub records that no `install`/`remove`/`revert` call was made in any of these cases.

- [ ] **Step 2: Run, see it fail** → `bash tests/w16-refresh.test.sh` exits 1.

- [ ] **Step 3: Implement** `tests/w16-refresh.sh` (sources `tests/lib-rtsp-probe.sh` and `tests/lib-rtsp-v12.sh`; V12 is computed by the same gather as Task 7 Step 1, as a function in this script):
  1. Guards as tested. `snap install --dangerous <old>`; settle. `V12` → `SKIP … PRE-W16` (no credentials dir yet; SF4 branch 3 on a real host). Anonymous `DESCRIBE $LAN /test` → `200` (precondition: the old revision is open).
  2. `M=$(date '+%F %T')`; `snap install --dangerous <new>` (a refresh); settle. `snap get frigate rtsp.access` prints nothing (nit C). Password file usable. D3 line count since `$M` = 1. Anonymous → 401. `V12` → `PASS 401`. `S1=$(sha256sum "$PWF" | cut -d' ' -f1)` (kept in a variable, never printed).
  3. `M=$(date '+%F %T')`; `snap restart frigate.go2rtc`; settle. Same sha; D3 count since `$M` = 0.
  4. `snap revert frigate`; settle. Anonymous → 200 (R7). `V12` → `FAIL … pre-W-16 after revert` **expected** (SF4 branch 2 on a real host); the script asserts that exact KIND and label and prints `PASS: w16-refresh: V12 reports pre-W-16 after revert`.
  5. `snap revert frigate --revision=<the new revision from step 2>`; settle. Same sha as `S1`; anonymous → 401; `V12` → `PASS 401`.
  6. Leaves the snap installed for inspection and prints `done: remove with 'snap remove --purge frigate'`.

- [ ] **Step 4: Run, see it pass** → `bash tests/w16-refresh.test.sh` exit 0. (The real run is Task 10.)

- [ ] **Step 5: Commit**

```bash
git add tests/w16-refresh.sh tests/w16-refresh.test.sh
git commit -m "test(vm): W-16 refresh/revert script — V10, SF4 PRE-W16 and revert branches on a real install (W-16 T8)"
```

---

## Task 9: operator-facing docs

**Files:**
- Modify: `README.md` (`## Configuration (\`snap set\`)` table `:255-261`; a new `## Network exposure` section after that section, before `## Upgrading to 0.18` `:280`)

- [ ] **Step 1: Failing check.** Add to `tests/rtsp-credentials.test.sh` (docs checks, fixed strings): the README has a `| \`rtsp.access\` |` row; a `## Network exposure` heading; the lines `sudo frigate.rtsp-credentials`, `sudo systemctl reset-failed snap.frigate.go2rtc.service && sudo snap restart frigate.go2rtc`, `sudo rm /var/snap/frigate/common/credentials/GO2RTC_RTSP_PASSWORD && sudo snap restart frigate.go2rtc`, and `{{ live.streams.values() | first }}`. Run → FAIL.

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
| `8554` | all addresses (`rtsp.access=loopback`: this machine only) | go2rtc RTSP restream. With `rtsp.access=auth` (the default) LAN clients need the RTSP login; programs on this machine never do (go2rtc exempts loopback) |
| `8555` | all addresses | WebRTC media, after a signalling exchange through the logged-in web UI |
| `1984`, `5000`, `5001` | `127.0.0.1` only | go2rtc API and Frigate's internal API |

**The RTSP login.** Since this revision go2rtc asks every LAN client of port 8554 for a username and password. The snap generates the password on first start and keeps it in `/var/snap/frigate/common/credentials/` (root only), never in `config.yml`. Show it with:

    sudo frigate.rtsp-credentials

The login is Basic authentication over plain RTSP: it keeps other LAN users out, but anyone who can capture traffic on your LAN can read it and the video. If nothing on your LAN needs RTSP, `sudo snap set frigate rtsp.access=loopback` is the stronger choice.

**After upgrading:** an RTSP client on another machine that used to connect without a login now gets `401 Unauthorized` until you give it the login. Frigate itself, and anything else on the same machine, keeps working unchanged. go2rtc logs `go2rtc-run: RTSP login now required for LAN clients; see 'sudo frigate.rtsp-credentials'` once.

**Home Assistant.** On the same machine as Frigate, nothing changes: it reads `rtsp://127.0.0.1:8554/...`, which needs no login. On another machine, set the Frigate integration's **RTSP URL Template** (advanced mode) to the `ha-template:` line that `sudo frigate.rtsp-credentials` prints, with `<frigate-host>` replaced by this machine's address:

    rtsp://frigate:<password>@<frigate-host>:8554/{{ live.streams.values() | first }}

The integration uses the template only for cameras whose stream it has already found. `rtsp.access=loopback` stops RTSP live video in a Home Assistant on another machine.

**Your own login instead.** A `go2rtc: rtsp: {username: ..., password: ...}` block in `config.yml` (both set, not empty, not the `{FRIGATE_...}` form, which this snap does not substitute) replaces the snap's login; `sudo frigate.rtsp-credentials` then says so. Note that Frigate shows that password to every logged-in Frigate user through its API. After editing it, run `sudo snap restart frigate.go2rtc`: Frigate's own restart does not regenerate go2rtc's configuration. An `rtsp.listen` of a single LAN address, or an empty one, stops Frigate's own camera inputs, which read `rtsp://127.0.0.1:8554`.

**New password:** `sudo rm /var/snap/frigate/common/credentials/GO2RTC_RTSP_PASSWORD && sudo snap restart frigate.go2rtc`, then update every LAN client.

**If go2rtc will not start** and its journal says `go2rtc-run: ERROR rtsp credentials unavailable; refusing to start`, the password file is not usable (for example it is a directory, or cannot be written). Fix the cause, then run `sudo systemctl reset-failed snap.frigate.go2rtc.service && sudo snap restart frigate.go2rtc` (a plain restart is refused for a short while after repeated failures).

**Reverting** to an older revision (`snap revert frigate`) brings back the old, login-free restream; the password file stays and is used again when you refresh forward.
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
cd /home/joachimmgg/Development/giaever-online-iot/frigate/.worktrees/w16-build
flock -w 3600 /tmp/claude-1000/chim-suites.lock bash -c '
  set -e
  shellcheck --severity=warning -x -e SC2148,SC2034,SC2164 spike/bin/* snap/hooks/* tests/*.sh tests/hub/*.sh tests/ezviz/*.sh
  for t in tests/*.test.sh tests/*/*.test.sh; do echo "== $t"; bash "$t"; done
  python3 -m unittest discover -s tests -p "test_*.py"
  python3 -m unittest discover -s tests/arm64-vm -p "test_*.py"'
```

Expected: exit 0. `go2rtc-auth.test.sh` prints no SKIP. Record the tail in `docs/w16-findings.md`.

- [ ] **Step 2: Mutation run** → `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/w16.mutate.sh`. Expected: 39 `killed`, 0 `SURVIVED`, 0 `NOT APPLIED`, exit 0. Record the list.

- [ ] **Step 3: Build** → `flock -w 3600 /tmp/claude-1000/chim-suites.lock snapcraft pack` at the worktree root (amd64). Record the file name, size and sha256. Fetch the pre-W-16 file for Step 5 read-only: `snap download frigate --channel=latest/edge --basename=frigate-pre-w16` into a new `mktemp -d`; record its revision and sha256.

- [ ] **Step 4: Full gate in the VM.** Check the VM first (U17): `lxc info m8-gate` (if it is gone, stop: report blocked with what you saw). Follow the gate-VM lessons: `lxc start m8-gate`; `lxc exec m8-gate -- snap wait system seed.loaded`; `snap list frigate` shows nothing; no `/var/tmp/frigate-operator-config.stash`. Copy the tree and the W-16 `.snap` in, then `sudo tests/spike-smoke.sh` (full gate), all under the lock. Expected: `SPIKE SMOKE: ALL PASS`; every `w16:` and `rtsp V12:` line PASS; `== denials: N total, 0 unexpected ==`. Record the PASS/FAIL/SKIP counts against the last recorded full-gate baseline (`docs/m9-findings.md`) and every `w16:` line.

- [ ] **Step 5: Refresh script in the VM** → `snap remove --purge frigate`, then `sudo tests/w16-refresh.sh --old <frigate-pre-w16.snap> --new <W-16 .snap>` under the lock. Expected: exit 0, including `PASS: w16-refresh: V12 reports pre-W-16 after revert`.

- [ ] **Step 6: nvr-safe in the VM** (the W-16 install left by Step 5): `sudo tests/spike-smoke.sh --nvr-safe`. Expected: `PASS: rtsp V12: 401 (scope lan, source snap)`, the three harmlessness checks PASS.

- [ ] **Step 7: Write `docs/w16-findings.md`** (commands and output lines for Steps 1–6, what was not run, any finding) and commit:

```bash
git add docs/w16-findings.md
git commit -m "docs(w16): verification battery — suites, mutants, VM gate, refresh/revert, nvr-safe (W-16 T10)"
```

---

## Task 11: merge main in, whole-branch review, hand-off

- [ ] **Step 1: Merge `origin/main` into `feat/w16-rtsp-login`** (the maintainer's rule: bring main in, resolve by adapting this branch's code to main's shape; never restructure another item's lines). Expected conflicts: `tests/test_go2rtc_config_gen.py` if W-15 (PR #13) landed (keep both test blocks); `spike/bin/go2rtc-run` if W-11 landed (keep its exec line exactly; this branch's lines are all above `:23`); `README.md`, if W-15 added a Home Assistant section (move the "Home Assistant" paragraph of Task 9 under it as one short pointer, per D11). Re-run Task 10 Steps 1–2 after the merge.
- [ ] **Step 2: Whole-branch review** by a fresh reviewer (spec, this plan, A6, the diff against `origin/main`), then one fix wave, then a scoped re-review.
- [ ] **Step 3: Push and PR — only on the controller's go.** One push (Section 5: one Launchpad build and `latest/edge/PR<N>` upload per push that touches `snap/**`/`spike/**`). The maintainer merges.
- [ ] **Step 4: Merge-step note for the maintainer** (R9, §4a under decision 1): merging releases to `latest/edge`. A host on `latest/edge` with a LAN-bound restream gets the login at its next refresh, and a LAN RTSP client there needs the `ha-template:` line. The hub (held install, restream bound to loopback, firewall 22/443 only) is `auth / loopback / snap` once it runs the new revision: Home Assistant on the hub keeps live video with no change; `sudo frigate.rtsp-credentials` prints `RTSP is bound to loopback; no LAN credential needed`; nvr-safe V12 reports `PASS: rtsp V12: loopback`. Running nvr-safe on the hub needs the maintainer's go for that run (hub rules).

## Rollback

- **Before merge:** delete the branch; nothing shipped.
- **On a host, without a code change:** `sudo snap set frigate rtsp.access=open` restores the pre-W-16 behaviour (anonymous LAN RTSP) and restarts go2rtc once; `sudo snap unset frigate rtsp.access` returns to the login. Or `sudo snap revert frigate` to the previous revision (R7: anonymous again; the password file stays in `/var/snap/frigate/common/credentials/` and is reused on refresh forward). To remove the snap's credential entirely after a revert: `sudo rm /var/snap/frigate/common/credentials/GO2RTC_RTSP_PASSWORD` (V12 then classifies the host as `pre-W-16 after revert` until the directory is removed too: `sudo rmdir /var/snap/frigate/common/credentials`).
- **On main:** the maintainer reverts the merge commit; the next `latest/edge` build serves the anonymous restream again; hosts that ran W-16 keep an unused credentials directory (harmless; V12 on them reports `pre-W-16 after revert` — expected, and the reason to remove the directory as above).

## Acceptance steps (proposed; the card has none yet)

The card has no acceptance steps, so a plan slot cannot re-tag any. The controller adds these (S1–S7) and the plan worker then re-tags:

| Step | Text | Tag |
|---|---|---|
| S1 | Agent: CI `lint-test` green on the PR head, including `go2rtc-auth.test.sh` with no SKIP | agent |
| S2 | Agent: `tests/w16.mutate.sh` — every mutant killed (count and list in the report) | agent |
| S3 | Agent: full gate in the gate VM on the W-16 artifact: `ALL PASS`, every `w16:` line PASS, 0 unexpected denials | agent |
| S4 | Agent: `tests/w16-refresh.sh` in the gate VM: exit 0, including the `PRE-W16` and `pre-W-16 after revert` V12 results | agent |
| S5 | Agent: nvr-safe on the hub once it runs the W-16 revision (with his go for the run): `PASS: rtsp V12: loopback`, harmlessness PASS | agent |
| S6 | Agent: on the hub, `sudo frigate.rtsp-credentials` prints `RTSP is bound to loopback; no LAN credential needed` | agent |
| S7 | Him: Home Assistant on the hub still plays both cameras' live video after the hub runs the W-16 revision | yours (his eyes) |
