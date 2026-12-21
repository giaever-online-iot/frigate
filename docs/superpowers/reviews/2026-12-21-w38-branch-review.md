# W-38 branch review: `feat/w38-camera-drops-2` at 7138d1e

Reviewer: slot 5, 2026-12-21, restating slot 4's review after that session stopped. Base: origin/main 72019c7.
The branch is judged against spec rev 5 (`docs/superpowers/specs/2026-12-21-w38-camera-drops-2-design.md`) and
plan rev 2 (`docs/superpowers/plans/2026-12-21-w38-camera-drops-2.md`), and the builder's report (item rev 93).
Work trees: `.worktrees/w38-brv5` (suites), `.worktrees/w38-brv5-mut` (mutants), both detached at 7138d1e and
removed afterwards. `$S` is the session scratchpad; it is not in the repo. Slot 4's runs were left alone; every
result below is from this slot's own runs.

## Verdict: approve

The branch builds what the spec asks, and nothing beyond it. Every suite the brief names passes under the lock on
7138d1e. Shellcheck 0.11 is clean. Old ledgers give the same tool output as main's tool, apart from the new
`causes:` line. The privacy canary is clean. No mutant I ran on the production logic that the spec pins survives;
the 12 survivors are test gaps on code that is correct (§3), listed as follow-ups and nits, none must-fix. F7 and F8 are
follow-ups (§6).

## 1. Spec compliance

| spec | what I checked | result |
|---|---|---|
| §5.1 `at` (D2) | `camera.where()` maps a `PyEzvizError` message to the closed word set; `main.py` writes `at` only on the end it classified (`self.at[0] == ev`), `login` for a `net_fail` | as specified |
| §5.2 `net` (D4) | `tcp_counters` reads ts@0, lr@52, rtt@68 /1000, rtx@100, si@140, ooo@224, refuses a buffer under 228; sampled once in `CameraSession.__exit__` **before** `close()`; socket = call 12 if present, else call 10 | as specified |
| §5.3 `vid` (D5, R13) | `vid.Counters` au/idr/kg; the reassembler's `sk` is recorded **before** the parameter check; `dr` counts only `fu_cap`, `plausible`, `short`; `vid` only once media was reached | as specified |
| §5.4 flap ladder (D6) | `FLAP_SHORT_S = 300`, `FLAP_S = (60, 120, 300, 600)`, `u` = wasted logins with attempt in `(end-3600, end]`, tail after the last unlatch, last rung repeats; wait only after a short live session; `next_allowed = max(now, spacing, cap, wait_end, flap_end)` | as specified |
| D6, auth | `_effect` still returns `auth` for `auth_fail` first; `auth_fail` is never wasted, so the latch is unchanged | as specified |
| D6, existing tests | `test_policy.py`: only the D3b test moved (to T0+1880) and was renamed; no other policy test changed | as specified |
| §5.5 ledger tool | `tests/hub/ezviz-ledger.sh` adds one `ledger <cam> causes: at_since=… net_since=… vid_since=…` line per camera; no new write | as specified |
| §3 E7 rule | `docs/w38/analyse.py` [L]: `e7_rule`, `vid_row`, `band` match spec §3 | as specified |
| old fixtures | first lines of every existing fixture byte-identical (§4 below) | as specified |
| F2 | `system-observe` plug on the harnesses, plus `tests/harness-plugs.test.sh` (structural) | as specified |
| F3 | wording edits in `docs/w37-findings.md` and the W-37 spec | as specified |
| F4 | `errorcode.get()` instead of indexing | as specified |
| D7 ceiling | `limits.py` and `snap/` unchanged; `DEFAULT_LOGINS_PER_HOUR` unchanged | not changed in code |

Built but not asked for: nothing beyond the builder's declared deviation X1 (`test_helper_w34.py`'s exact key sets gain
`net` and `vid`), which spec §5.2 requires: a key-set test must learn the new keys.

**The rig fix (7138d1e) is in scope and correct.** The audio suite's `budget*` variants copy the package and shrink
`SPACING_S` and `LADDER_S` to 1 s so the restart gate runs in minutes. Its sessions are short live sessions, so
under D6 each restart now also earns a flap wait of 60-600 s. That would starve the gate. The fix shrinks
`FLAP_S` to `(1, 1, 1, 1)` the same way (lines 379, 383, 386, anchored on the commented constant line), and its
`want` strings check the copy differs in exactly those lines. The gate's own expectation (restarts 3-9) is
unchanged. This is a direct consequence of D6, not new behaviour.

## 2. Suites (this slot's run, under `flock -w 3600 /tmp/claude-1000/chim-suites.lock`)

Waited 18:50:45-19:28:45Z for the lock (slot 4's leftover run held it), ran 19:28:45-20:18:32Z at head
`7138d1e716aed753076991d88acb32e21cc3ea29`, `PATH=/snap/bin:$PATH`, `TMPDIR=$S/tmp`.

```
unit rc=0 Ran 704 tests in 1697.692s  OK
serve-ezviz rc=0 ok=115 FAIL=0 serve-ezviz.test: all ok
serve-ezviz-audio rc=0 ok=75 FAIL=0 serve-ezviz-audio.test: all ok
tests/hub/coverage.test.sh rc=0          tests/hub/ezviz-ledger.test.sh rc=0   tests/hub/ha-check.test.sh rc=0
tests/hub/lockdown-anon-check.test.sh rc=0  lockdown-conf-check rc=0  lockdown-fallback rc=0  lockdown-guard rc=0
tests/hub/lockdown-health.test.sh rc=0   lockdown-inventory rc=0  lockdown-mqtt-auth rc=0  lockdown-runbook rc=0
tests/hub/lockdown-shield.test.sh rc=0   make-clips rc=0  make-config rc=0  observe rc=0  power-check rc=0
tests/hub/probe.test.sh rc=0  serve rc=0  ssh-exec rc=0  watch rc=0
tests/m9-packaging.test.sh rc=0
tests/arm64-vm/battery.test.sh rc=0  lib-checks.test.sh rc=0  vm.test.sh rc=0
tests/harness-plugs.test.sh rc=0
```

Shellcheck 0.11.0 (`~/.cache/frigate-w23/shellcheck011/bin/shellcheck --severity=warning -x -e SC2148,SC2034,SC2164`)
on the 9 changed shell files: rc=0, no output.

CI on draft PR #26 at 7138d1e: `lint-test` pass (33m26s); `build-and-release` still pending when this was written.

## 3. Mutants

`$S/mut.py` applies one exact-once text change, runs the named tests, restores the file. 50 distinct mutants;
one (`R-flap-every`) raised a `NameError`, so it is not counted, and one (`L-at-nowhy`) had an ambiguous anchor and
was not run. Of the 49 that count, **34 killed and 15 survive: 3 equivalent, 12 test gaps on correct code**.

**Builder's sample, re-run (7/7 killed):** FL-600-cap (flap cap), FL-nofail, FL-failtrig, V-R13 (`sk` after the
parameter check), F4-1 (errorcode), N-call11 (net socket call), V-open (the vid open gap).

**Mine, policy and units (13/13 killed):** R-short-le (`<` → `<=` on 300 s), R-win-incl, R-win-now, R-u-excl-self,
R-flap-off, R-wasted-any-end, R-irap-noCRA, R-dr-fugap, R-sk-renum, R-rtt-us, R-tcp-min, R-exit-resample,
R-where-name-any.

**Ledger tool (2/2 killed), E7 rule (4/4 killed), harness plugs (2/2 killed):** L-since, L-lr-gt; E7-band-all,
E7-order, E7-kgctl, E7-min; H-1, and the `snapcraft.yaml` plug line (by hand on a backup copy, restored; `git
status` clean).

**Helper level, through the fake camera and the real library, under the lock (6/6 killed, 20:18:32-20:20:27Z):**

```
N-after: KILLED rc=1 | FAILED (failures=1, errors=2)     net sampled after close()
V-gate: KILLED rc=1 | FAILED (failures=1)                vid written without media reached
V-kg-idr: KILLED rc=1 | FAILED (failures=1)              kg counts IDR only, not CRA
AT-login: KILLED rc=1 | FAILED (failures=1)              net_fail no longer forced to `login`
AT-anyev: KILLED rc=1 | FAILED (failures=1)              `at` written on an end it did not classify
N-net-p2: KILLED rc=1 | FAILED (failures=1)              no `net` on a P2 end after media
```

N-after, V-gate and V-kg-idr also ran in the unit run, where they survived as expected: only the helper tests
reach them.

**Survivors (test gaps, the code is right):**

| id | change | why it survives | weight |
|---|---|---|---|
| R-irap-noBLA | IRAP set drops BLA (types 16-18) | no fixture sends BLA | follow-up |
| R-dr-noshort | `dr` stops counting `short` | no test drops a short FU | follow-up |
| R-sk-1000 | `sk` boundary 1001/1002 | boundary untested | nit |
| R-sk-back-moves | a step back ≥ 0x8000 moves the last seq | spec asked only for a repeat | nit |
| R-sk-held | `sk` counts PT 96 held packets | untested | nit |
| R-sk-anypt | `sk` counts gaps on any PT, audio included | the healthy test's audio has no gaps, so the video-route condition is untested | follow-up |
| R-where-anylink | `where()` follows any exception link | only `PyEzvizError` links occur | nit |
| L-kg-gt | ledger tool's 20000 `kg` bound `>` → `>=` | boundary | nit |
| L-bool-ok | ledger tool accepts a bool as an int | untested (aud's review had the same gap) | follow-up |
| L-extra-key | ledger tool accepts `net`/`vid` with a seventh key | not tested as bad, unlike aud's review M2 | follow-up |
| E7-share | E7 share 2/3 instead of >1/2 | a 3-of-5 case would kill it | follow-up |
| E7-sk-ge | E7 `sk` boundary | boundary | nit |
| R-tcp-noclamp | drop the clamp on a u32 field | equivalent: `struct` unpack is u32 | — |
| R-vid-clamp | drop the `vid` clamp | equivalent in practice | — |
| L-ends-only | tool reads every record, not only ends | equivalent: only ends carry the fields | — |

## 4. Hub safety

- **Old ledgers:** main's tool (run read-only from `.worktrees/hub-deploy`, clean at 72019c7) and the branch's
  tool over all 28 fixture cases: byte-identical output once the new `causes:` lines are removed, same exit codes.
  Main's tool fails only the 3 new `causes:` checks (52 ok / 3 FAIL); the branch passes 55/0.
- **No new hub write path:** the ledger tool adds no write; `docs/w38/*.py` contain no `ssh`, `subprocess` or file
  write.
- **The ceiling (D7):** `limits.py` and `snap/` unchanged; `DEFAULT_LOGINS_PER_HOUR` unchanged.

## 5. Privacy canary (the 4826 added lines)

| pattern | hits |
|---|---|
| his names (four spellings) | 0 |
| `192.168` | 2, both prose about the canary itself |
| full private IPv4 | 0 (one `192.0.2.11` test-net address) |
| MAC pattern | 1 false positive: the times `17:02:46-17:57:10Z` |
| `/home/` | 0 |
| e-mail pattern | only `ev@at` strings |
| serial-like tokens | 0 |
| the laptop's 42 saved Wi-Fi names | 0 (counted, names never printed) |

## 6. F7 and F8

- **F7 (other docs that name him): follow-up, not must-fix.** 14 files under `docs/` on main match; most are a
  `/home/<user>` path, plus one e-mail and his name in a few older plans and design docs. D9 scoped them out of
  W-38, and the branch adds none.
- **F8:** the CI half is closed: `lint-test` ran green on PR #26 at 7138d1e. The fake camera's three argument
  refusals (`--reset-step`, `--gop-s`, `--cra`/`--skip-pkt` combinations) have no parse-only test: a nit, follow-up.

## 7. Nits (no re-review needed)

- **n1, spec wording:** D6 says "a `stop` and an `unknown_end` are never wasted logins", while its definition
  ("a failed start = P1 or P2 with a rung end") counts a P2 `unknown_end` (T-END E11) and a P2 `start_timeout` (a
  SIGTERM during a start) as wasted. The code follows the definition. A `stop` only ever ends P3, so the `stop`
  half holds. The effect is small: these only raise `u`; they never start a flap wait, which needs a short live
  session. Suggest a one-line spec clarification.
- **n2, spec wording:** §5.6 says "four other docs" but lists two files.
