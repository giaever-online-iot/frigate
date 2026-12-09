# W-33 Spec: the hub cameras' login limits go to 10

**Classification: bounded.** Two numbers in a pure function become two snap settings that default to 10. One new
small module, a few lines in the configure hook, test updates, and one tool fix. No new daemon, no change to go2rtc,
Frigate, T-END's classes or the ledger format.

**Status:** draft for his approval, 2026-12-09. Revision 3.
**Fix log:**
- Revision 2: D3 is decided by his answer to Q2 (Q2.a1, 9 Dec); no other change from revision 1.
- Revision 3: the spec review of revision 2 (card W-33 A2, `review/w33-spec` `37c6ce5`, approve_with_changes) folded
  in: F1 to F9, each marked *(rev 3, Fn)*. Nothing else changed.
**Builds on:** the W-23 design (`docs/superpowers/specs/2026-11-16-hub-real-cameras-design.md`, called "W-23 spec"):
its D4 (the login budget), T-END (§4.3) and D7 (state in `$SNAP_COMMON`). Also the W-27 design
(`docs/superpowers/specs/2026-12-06-hub-helper-stall-design.md`). Everything in them stays as it is, except where a
decision here says otherwise.
**Source read at:** `origin/main` `05323ac`. Line numbers below are from that commit.

## 1. Why

On 9 Dec the porch camera (cam2) latched at 19:22:39Z after three logins in a row that did not publish video
(`start_timeout` at 18:57–19:21Z). Its logins took 5–17 s instead of about 1 s. Since the stability run began (T5) it
had made 24 logins, all `login_ok`: 12 published and 7 `start_timeout`. Nobody had the EZVIZ app open. Wi-Fi at the
porch is said to be better than at the terrace camera.

His words: «Raise the login attempts to 10.» His answer to Q1 (decision 1 on the card): **10 an hour and 10 in a row.**

Today both limits are 3, and both are hard-coded:
- `CAP_ATTEMPTS = 3` logins per camera in any rolling `WINDOW_S = 3600` s, with `SPACING_S = 60` s between two
  logins (`spike/ezviz/ezviz_source/constants.py:8-10`);
- `LATCH_ROW = 3`: three logins in a row that do not publish video latch the camera until he unlatches it
  (`constants.py:15`, `policy.py:88`).

An authentication failure latches at once, whatever the numbers (W-23 T-END E2).

## 2. What reads or assumes 3 today

Found with `grep` over `05323ac` for the constant names and for "3 an hour" in its spellings. Each row says what
W-33 does with it.

| Where | What assumes 3 | W-33 |
|---|---|---|
| `ezviz_source/constants.py:8,15` | `CAP_ATTEMPTS = 3`, `LATCH_ROW = 3` | the names are removed; the W-23 values for tests and the new defaults of 10 take their place under new names (D1, D6; *rev 3, F2*) |
| `ezviz_source/policy.py:88` | `row >= C.LATCH_ROW` | reads the effective latch value (D6) |
| `ezviz_source/policy.py:112-113` | rung 4+ waits `attempts[-C.CAP_ATTEMPTS] + WINDOW_S` | see D3 |
| `ezviz_source/policy.py:119` | the cap: `attempts[-C.CAP_ATTEMPTS] + WINDOW_S` when the window is full | reads the effective cap (D6) |
| `ezviz_source/gate.py:36` | the line `attempt n/3 in window` (via `C.CAP_ATTEMPTS`) | prints the effective cap (D8) |
| `ezviz_source/check.py:34`, `unlatch.py:52` | `policy.decide(...)` with the constants | pass the effective limits (D6, D8) |
| `tests/hub/ezviz-ledger.sh:14,74,85` | a rolling hour with `> 3` attempts makes it exit 1, and the exit-code comment at `:14` says `> 3` *(rev 3, F3: `:14` added)* | compares with the hub's effective cap, and the comment says so (D8) |
| `tests/hub/observe.sh` | nothing: it only labels helpers | unchanged (checked) |
| `tests/ezviz/test_runtime.py:30` | pins `(3, 3600, 60, (60, 300, 900), 3)` | pins the new defaults (D9) |
| `tests/ezviz/test_policy.py` | about ten tests build rows or windows of 3 (E7-E10, E11, `test_fourth_attempt_in_60_min_refused`, J2, the W-27 stall tests) | they run at an explicit 3/3 and keep proving the logic; new tests at 10/10 (D9) |
| `tests/ezviz/test_policy.py` `test_ladder_climbs_60_300_900_then_window` | rung 4 waits for the 3-per-hour window: `[61, 362, 3600, 3661]` | **rewritten** *(rev 3, F1)*: D3 removes that rule at every cap, so at 3/3 the 4th value becomes 4501 (checked: with D3 applied and the limits at 3/3, 33 of 34 tests pass and this one gives `[61.0, 362.0, 3600.0, 4501.0]`). It is renamed for the repeated rung (D9) |
| `tests/ezviz/test_helper_s15.py:84,102` (J2, K3), `test_helper_s1.py` | real helper processes that latch after 3 | run with a 3/3 limits file (D9) |
| `tests/ezviz/test_helper_s14.py:56-57,70` (row 2 / row 3), `test_helper_s15.py:54-58` (the "control: row 3"), `test_unlatch.py:65,81`, `test_gate.py:219`, `test_probe.py:175` *(rev 3, F3)* | `policy.decide` calls whose expected class rests on a row or a cap of 3 | pass the W-23 values explicitly (D9) |
| `tests/ezviz/probe-run.sh:44` and the laptop probe's helper mode (`probe.py --helper`) *(rev 3, F3)* | `--status` decides `latched` with `policy.decide`; `--helper` runs the real gate against a **real camera** from the laptop, in a probe state dir with no `limits.json` | the probe writes a 3/3 limits file into its state dir (D12) |
| `tests/ezviz/serve-ezviz.test.sh:400`, `:455`, `:474` and the header at `:21-22` *(rev 3, F3: `:455`, `:474` and the header added)* | scenarios 6, 8b and 9 seed 3 attempts to get `budget_wait` | seed a 3/3 limits file, or 10 attempts (the plan picks) (D9) |
| `tests/hub/ezviz-ledger.test.sh:21-22`, `:50-53`, `:58-59` *(rev 3, F3: `:50-53` and `:58-59` added)* | case b: 4 attempts in an hour exits 1; case n6: three P2 ends give `latched=1`; case op: two P2 ends and an open P2 give `latched=1` | at the effective limits, from the fixture's `limits` section (D8, D9) |
| `tests/ezviz/frozen_d495a0c/` | its own frozen copy of `constants.py`, pinned by hash (`test_helper_w27.py:27-31`) | **not touched** (D9) |
| `docs/w23-findings.md:125` | "up to 3 more logins that hour" | reworded to "up to the hourly cap" (D10) |
| W-23 spec D4, §4.3, §4.5, S1, S8; W-27 spec D3, D4; the W-23 plan | "3 per hour", "three in a row" | records of their time, **not edited**; this spec replaces the two numbers (D10) |

`SPACING_S`, `WINDOW_S`, `LADDER_RESET_*`, `FIXED_WAIT_S` and the ledger trim (`gate.py:97`, which keeps the window
and the row's start, whatever their size) do not assume 3.

## 3. How fast a failing camera now reaches the latch

Model: every session logs in after about 10 s and is ended by go2rtc's 30 s start timeout (T-END E7) about 35 s after
it starts, the way cam2's sessions ended on 9 Dec. Each new login starts at the first moment `policy.decide` allows.
The numbers come from the real `policy.decide` at `05323ac` with the constants patched; the script is a scratchpad
file, attached to the card, not committed.

| Limits and ladder | Logins start at (minutes after the first) | Latched | Most logins in any hour |
|---|---|---|---|
| today: 3 an hour, 3 in a row | 0, 1.6, 7.2 | after 7.8 min | 3 |
| 3 an hour, 10 in a row (Q1 option 1) | 0, 1.6, 7.2, 60, 61.6, 67.2, 120, 121.6, 127.2, 180 | after 3 h | 3 |
| **10 and 10, ladder as today** | 0, 1.6, 7.2, 22.8, 23.8, 24.8, 25.8, 26.8, 27.8, 28.8 | **after 29 min** | 10, and 7 of them within 6 min |
| **10 and 10, the 15-min rung repeats (D3)** | 0, 1.6, 7.2, 22.8, 38.3, 53.9, 69.5, 85.1, 100.7, 116.2 | **after 1 h 57 min** | 6 |

A camera that cannot be reached (every session a `net_fail` before the login result, E3) never latches. Today it
makes 3 tries an hour. With 10 and 10 and today's ladder it makes 10 an hour, every hour, 7 of them in a 6-minute burst.
With D3 it makes 6 in the first hour and about 4 an hour after that.

Why the ladder matters at 10: after the third rung (15 min), `policy.py:112-113` waits "until the window allows".
With a cap of 3 that meant the next hour. With a cap of 10 the window has room, so rungs 4 to 10 wait only the
60 s spacing.

## 4. Decisions

- **D1. Both defaults are 10:** at most 10 logins per camera in any rolling 60 minutes, and 10 logins in a row
  without video latch the camera. *Why:* his answer to Q1, «10 an hour and 10 in a row».

- **D2. Everything else in the W-23 budget stays:** the 60 s spacing, the 3600 s window, the ladder's first three
  rungs (60, 300, 900 s), its resets, the fixed 60 s wait, and T-END: which ends add to the row, which reset it, and
  which climb the ladder. *Why:* he asked for the two numbers only. The spacing is what stops a go2rtc crash loop from
  logging in many times a minute.

- **D3. After the third rung, the 15-minute rung repeats (decided: his answer to Q2, «Wait 15 minutes between tries»,
  Q2.a1, 9 Dec).** The
  ladder becomes 60 s, 5 min, 15 min, 15 min, …, and the hourly cap still applies on top. Today's "then until the
  window allows" (`policy.py:112-113`) goes away. With a cap of 10 that rule no longer waits at all (§3).
  *Why:* his complaint is that the porch camera gave up after a short bad spell. Ten tries spread over about 2 hours
  ride out a Wi-Fi spell of an hour or more. Ten tries in 29 minutes, 7 of them in the last 6, do not, and that burst
  is the pattern most likely to trip the camera's own lockout, whose limit nobody has measured (§6). The first three
  retries are as fast as today. The cap of 10 stays the ceiling for ends that do not climb the ladder (a stop after
  publishing, E13; the fixed 60 s, E17), for example a go2rtc restart loop.
  *The other choice, not taken (Q2 option 2):* keep the ladder as it is. That is the fastest retry. Its cost is shown
  in §3.
  *At every cap* *(rev 3, F1)*: D3 replaces W-23's rung-4 rule ("until the window allows", W-23 plan P7) for any
  value of the settings, 3/3 included. So 3/3 on W-33 code gives today's numbers with D3's pacing, not today's
  behaviour. For example, a camera that cannot be reached tries at 0, 1.2, 6.3, 60, 75.2 and 90.3 min instead of 0,
  1.2, 6.3, 60, 61.2 and 66.3 min (A3's sim).

- **D4. An authentication failure still latches at once.** `policy.py:88`,
  `latched = latch_file or auth or row >= <latch value>`: `auth` does not depend on either number. *Proved by* the
  existing `test_policy.py::TestTEnd::test_E2_auth_fail_latches` and
  `test_helper_s1.py::test_auth_fail_latches_and_next_helper_opens_no_socket`, plus one new policy test that runs E2 at
  10/10, where the row is 0 (mutation: make `auth` count as one row entry → not latched).

- **D5. The two numbers become snap settings, with these defaults (recommended):**
  `ezviz.logins-per-hour` and `ezviz.latch-after`. Each is an integer from **1 to 10**. Unset means 10. They apply to
  both cameras.
  - *Validation in the configure hook, by the W-23 rules* (as `disk-floor-gib`, `snap/hooks/configure:36-39`): a value
    that is not digits only (no leading zero), or is outside 1-10, makes the hook `fail`. That fails the `snap set`, so snapd never
    stores the value.
  - *Why settings:* the cameras' lockout limit is unmeasured, so he may want to lower the numbers quickly. Today a
    change means a code change, an arm64 build, an install on the hub on his go, and a go2rtc restart, which is one
    login per camera. As a setting it is one `snap set`, with no restart and no login (D7).
  - *Why the ceiling is 10:* 10 is the number he chose while the lockout limit is unmeasured. Going higher is a new
    risk decision, so it needs a spec and a build, not a setting.
  - *Why hyphenated names:* the unlatch code reads all of `snapctl get -d ezviz` and treats each key as a camera name
    that must match `^[a-z0-9_]{1,32}$` (`unlatch.py:37-40`). A hyphenated key can never be a camera, so it is
    skipped, by the current code and by older revisions.
  - *Why one pair for both cameras:* nothing yet calls for a different budget per camera. A per-camera key can be
    added later without breaking these.

- **D6. One source for the numbers: the hook writes a limits file, and every reader uses the same loader.**
  - After its checks, the configure hook writes `$SNAP_COMMON/ezviz/limits.json`, for example
    `{"logins_per_hour": 10, "latch_after": 10}`: root, mode 0600, in a 0700 directory, written to a temporary file,
    fsynced and renamed. The hook always writes the values in effect, set or default.
  - *Order and directory* *(rev 3, F6)*:
    - The file is written **after** the unlatch step (`configure:48`), as the last step that can fail. If it were
      written first and the unlatch then failed, snapd would roll the `snap set` back but the file would keep the new
      values.
    - The hook creates `$SNAP_COMMON/ezviz` (0700) when it is missing. At install it does not exist yet: today only
      the gate makes it.
    - A write failure fails the hook. During a `snap refresh` that makes snapd undo the refresh. That is accepted: a
      refresh whose limits cannot be written must not run.
  - A new stdlib module `ezviz_source/limits.py` reads it. `policy.decide` takes the limits as an argument, and the
    gate, `check.py`, `unlatch.py` and `ezviz-ledger.sh` all pass the loaded values. `constants.py` keeps the W-23
    values for tests, `W23_LOGINS_PER_HOUR = W23_LATCH_AFTER = 3`, and adds the defaults
    `DEFAULT_LOGINS_PER_HOUR = DEFAULT_LATCH_AFTER = 10`.
  - *The names `CAP_ATTEMPTS` and `LATCH_ROW` are removed* *(rev 3, F2)*. *Why:* left at 3 they would be a stale
    number that some reader takes for the cap in effect, which is what W-25's plan does today (§5). Removed, such a
    reader fails loudly. The cap in effect is read from `ezviz-ledger.sh`'s `limits` line or from `limits.json`.
  - *The API* *(rev 3, F8)*: `policy.decide(records, now, *, latch_file, limits)`, where `limits` is keyword-only and
    has **no default**, so no caller silently gets 10/10. That covers W-26's planned `talk_decide`, `probe-run.sh` and
    the tests.
  - *The file schema* *(rev 3, F8)*: exactly the two keys `logins_per_hour` and `latch_after`. Each must be a real
    integer from 1 to 10. JSON `true` is refused: Python reads it as a `bool`, which `isinstance(x, int)` and
    `1 <= x <= 10` would both accept as 1. Any other shape counts as `invalid`.
  - *A missing file* means the defaults: an unset setting means the default. *A file that does not parse, or holds a
    value outside 1-10,* means the W-23 values 3 and 3, and the helper prints one fixed line, `limits_invalid`.
    *Why:* a file we cannot trust must never raise the budget.
  - *Why not `snapctl get` in the helper:* it would add a subprocess to every dial, and the `budget_wait` refusal has a
    150 ms bound (W-23 N5, `test_gate.py:91`).
  - *Why not arguments on the go2rtc exec line:* a change would then need a go2rtc restart, which is a login per
    camera.
  - *Why `$SNAP_COMMON`:* settings belong to the whole snap, not to one revision. The latch and the ledger live there
    for the same reason (W-23 D7). An older revision never reads the file.

- **D7. A change takes effect at the next decision, with no restart and no login.**
  - *Lowering* applies to the existing ledger at once. If the current row is already at or above the new latch
    value, the next decision latches. Attempts already in the window count against the new cap.
  - *Raising never clears a latch.* The latch file stays until `ezviz.<name>.unlatch` clears it.
  - A `snap set` of these keys restarts nginx and certsync, as every `snap set` does today (`configure:52`), which
    costs no camera login. It does not restart go2rtc: that happens only when `rtsp.access` changes (`configure:66-75`).

- **D8. The tools show and use the numbers in effect.**
  - The gate prints `attempt n/<cap> in window`.
  - `check.py` and `unlatch.py` decide with the loaded limits.
  - `ezviz-ledger.sh` fetches the hub's limits file in the same one read-only command (a new `== limits` section
    before `== end`). It prints `limits logins_per_hour=<n> latch_after=<n> source=file|default|invalid`, and exits 1
    when a rolling hour holds more attempts than that cap.
  - `observe.sh` needs no change.

- **D9. The tests keep proving the W-23 and W-27 logic at 3/3, and new tests prove 10/10 and the settings.**
  - The existing policy and helper tests that build rows or windows of 3 pass the W-23 values explicitly, as an
    argument or a 3/3 limits file in the test's state directory. Their meaning does not change, **except one**
    *(rev 3, F1)*: `test_ladder_climbs_60_300_900_then_window` is rewritten, because D3 changes the ladder at every
    cap. Its 4th value goes from 3661 to 4501 at 3/3, and it is renamed for the repeated rung.
  - New tests: at the defaults, the 11th attempt in an hour is refused and the 10th allowed; 9 P2 ends do not latch
    and 10 do; E2 latches at 10/10 (D4); D3's repeated 15-min rung; each limits-file case of D6; D7's lowering and
    raising; the hook's accepts and refusals.
  - Each new test is mutation-checked: the cap or row back to 3, the loader ignoring the file, the `invalid` case
    falling back to 10. Each mutation must turn its test red.
  - `tests/ezviz/frozen_d495a0c/` is not edited. It is W-27's frozen reader of old ledgers, pinned by hash.

- **D10. Documents.**
  - `docs/w23-findings.md:125` is reworded.
  - The W-23 and W-27 specs and plans are not edited: they record their own time. This spec replaces D4's "3 per
    hour" and "three consecutive" and W-23 S8's "≤ 3 logins in every rolling hour". For any later soak the bound is
    the cap in effect.
  - The hub runbook steps gain the two `snap set` lines and their range. The plan names the file.

- **D11. The deploy is on his go, after the stability run (10 Dec 03:37 CET), with a post on AM-821 before any hub
  change.**
  - The install restarts go2rtc, which costs one login per camera.
  - cam2's latch from 9 Dec survives the deploy (D7). Clearing it is a separate `snap set frigate
    ezviz.cam2.unlatch=$(date +%s)`, also on his go.
  - The settings stay unset after the deploy, so the defaults (10 and 10) apply.

- **D12. The laptop probe keeps the W-23 budget** *(rev 3, F3)*. `probe.py --helper` and `probe-run.sh` write a
  3/3 `limits.json` into the probe's own state dir (`<state-dir>/ezviz/limits.json`, the file the loader reads there)
  before the gate runs. `--status` reads it.
  - *Why:* the probe logs in to a **real camera** from the laptop, outside the hub's ledger, and those logins count
    toward the same unmeasured lockout. A probe run is a measurement made on his go, one login per camera, and needs
    no higher budget.
  - Under the defaults the probe would silently run at 10/10. W-25's gate GB uses this probe.

## 5. What this changes for W-25 and W-26 (for the controller; their files are not edited here)

- **W-25** (spec `f113a58`, hub camera audio):
  - Gate GB's "2 logins per camera, inside the 3-an-hour cap" still holds, with more room under 10. The laptop
    probe's login stays outside the hub ledger but counts toward the camera's own lockout, as W-25 already says.
  - W-25 S10's "W-23 S8's login bounds hold" should read "at most the cap in effect per rolling hour".
  - Nothing in W-25's **design** depends on 3. Its **plan** does *(rev 3, F2)*, at rev 3 (`spec/w25-camera-audio`
    `27683f9`):
    - Task 4 Step 2 (lines 679-681), H2 (lines 1781-1782) and the rev 3 note (line 1831) read the cap with
      `grep -E '^CAP_ATTEMPTS = [0-9]+$' …/ezviz_source/constants.py`. After W-33 that name is gone (D6), so the
      grep finds nothing. Those steps should read the cap from `ezviz-ledger.sh`'s `limits` line (or `limits.json`).
    - Task 11's private package copy (line 1480) changes `CAP_ATTEMPTS = 100` by `sed` and asserts a three-line diff.
      After W-33 that constant no longer lifts the budget: the policy reads the limits. The private copy lifts it
      through its own limits file, or through `DEFAULT_LOGINS_PER_HOUR` with no file, because a file accepts at most
      10 (D5).
    - Gate GB uses the laptop probe, which keeps 3/3 (D12).
- **W-26** (spec `41c0d59`, two-way audio):
  - D5's rule "video `attempt` + `talk_attempt` in the last 3600 s ≤ 1" is "cap − 2" written for a cap of 3: talk
    keeps one login for video. Read literally at a cap of 10 it still allows about one call or sound an hour. Restated
    as "≤ cap − 2" it allows up to about 8.
  - OQ1's "about one sound or call per hour" and C6's "from 3 logins to 2" change with that choice. W-26 has to restate
    D5 against the limits in effect.
  - W-26's D6 change to `policy.decide` (counting `talk_attempt`) must sit on the limits argument from D6 here.
  - W-26 must read the same limits file, never its own copy of the numbers.
  - *(rev 3, F7)* W-26's **plan** (`7ed9867`) as well:
    - its new `talk_decide(records, now, *, latch_file)` has no limits parameter;
    - its tests (plan lines 448-510, for example `talk_decide(P2(0) + P2(1000) + P2(2000), …)` → latched) assume
      3/3 at the defaults;
    - W-26 S6's "every existing video policy test passes unchanged" is no longer true after W-33's D3 and D6;
    - W-26 S12 and plan line 855 say "≤ 3 logins of any kind per camera per hour", and its revert note says "video
      could make 3 logins".
    Each has to be restated against the limits in effect.
- **W-27** (merged): D3's "three in a row latch the camera, about 20-25 minutes after the first end" becomes the
  latch value in effect, with §3's timing. No code in W-27 depends on 3 beyond what D9 covers.

## 6. Risk, what to watch, and the rollback

- **The risk.** Nobody has measured how many logins the cameras accept before they lock themselves out (W-23 spec
  §10 item 6). Provoking a lockout on purpose is not acceptable, so it stays unmeasured. Two things limit the risk:
  - Successful logins are not password failures. We never send a wrong password twice: any authentication failure
    latches at once (D4). A lockout that shows up as an authentication failure therefore costs one login.
  - A lockout that shows up as refused connections ends sessions as `net_fail`, which never latches, so those
    attempts would keep coming at up to the cap. D3 slows that to about 4 an hour.
- **The new sustained worst case** *(rev 3, F4)*. Some ends do not climb the ladder: `stop` (E13) and `unknown_end`
  after publishing (E17). Those sessions published, so they never latch, and only the cap holds them. A go2rtc
  restart loop, or a helper that dies after publishing, therefore makes **10 successful logins in about 9-12
  minutes, every hour, with no end**. That is **241 `login_ok` in 24 h** in A3's sim, against 73 today (3.3 times as
  many).
- **What to watch** after the deploy, from `ezviz-ledger.sh`: per camera, `max_attempts_any_60min` (≤ the cap),
  `login_ok` against `attempts`, the `ends=` mix, `latched`, and any `auth_fail`. Warning signs:
  - an `auth_fail` on a camera whose password has not changed;
  - a run of `net_fail` straight after a run of successful logins;
  - *(rev 3, F4)* a `max_attempts_any_60min` of 7 to 10 together with `published` > 0. With D3 a failing camera never
    makes more than 6 logins in an hour, so this means churn outside the ladder (the worst case above).
  Any of them means stop and roll back on his go.
- **Rollback, fastest first:**
  1. `sudo snap set frigate ezviz.logins-per-hour=3 ezviz.latch-after=3`. No restart, no login. It applies at the
     next decision, and with a row of 3 or more already on the ledger it latches at once (D7). *(rev 3, F1)* This
     restores today's **numbers**, not today's behaviour: W-33's code keeps D3's pacing at 3/3 (D3, "At every cap").
  2. *(rev 3, F5: the order)* First rollback 1, so `limits.json` says 3/3. Then `sudo snap revert frigate` to the
     revision before W-33. *Why this order:* after a revert the settings and `limits.json` stay. If the file still
     said 10/10, the laptop's `ezviz-ledger.sh` (a W-33 checkout) would judge `latched` and its exit-1 cap with 10/10
     while the reverted helper uses 3/3: it would print `latched=0` for a camera whose helper latches at its next
     decision. In this order the tools and the old helper agree, and a later refresh back to W-33 keeps 3/3 until he
     raises it.
     The revert restarts go2rtc (one login per camera). The old code uses 3/3 on the ledger written under 10/10, so a
     row of 3 to 9 latches at its next decision and a full window waits up to an hour.

## 7. Acceptance steps

| Step | Text | Who |
|---|---|---|
| S1 | Agent: on the laptop, the policy tests at the defaults pass and each fails under its mutation: the 10th attempt in 60 min allowed and the 11th refused; 9 P2 ends not latched and 10 latched; with D3, after the third rung every rung waits 900 s; E2 latches at once at 10/10 (D4). The existing W-23 and W-27 policy tests pass at an explicit 3/3 | agent |
| S2 | Agent: the configure hook test accepts 1-10 and unset for both keys and refuses `0`, `11`, `-1`, `1.5`, `010` and `abc` (the `snap set` fails). After a set, `limits.json` holds the values at mode 0600. The hook does not restart go2rtc for these keys. The loader gives the defaults for a missing file and 3/3 plus `limits_invalid` for a malformed one. A lowered latch value latches at the next decision, and a raised one leaves a latch file in place | agent |
| S3 | Agent: the helper-level suites (`tests/ezviz`, `serve-ezviz.test.sh`, `tests/hub/ezviz-ledger.test.sh`, `tests/configure-ezviz.test.sh`) pass on the laptop and in CI on the PR's head. One helper test shows a 3/3 limits file honoured (latched after 3) and the default not (not latched after 3). The `budget_wait` refusal still meets W-23 N5's bound. `frozen_d495a0c` is unchanged | agent |
| S4 | Agent: `ezviz-ledger.sh`, against a fixture answer, prints the `limits` line for each of file, default and invalid, and exits 1 only above the cap in effect | agent |
| S5 | Agent: the hub deploy, on his go after 10 Dec 03:37 CET, with the AM-821 post first. Afterwards: `snap get frigate ezviz` shows the two keys unset; `ezviz-ledger.sh` shows `limits logins_per_hour=10 latch_after=10 source=file`; `frigate.ezviz-check` is `ok` for cam1 and, after the unlatch he decides on, for cam2; each ledger shows at most 1 new `login_ok` from the restart | agent (on his go) |
| S6 | Agent: 24 h after S5, `ezviz-ledger.sh --since <S5 time>` per camera: `max_attempts_any_60min` ≤ 10; no `auth_fail`; the `login_ok`, `published` and `start_timeout` counts and any latch, reported with the numbers; *(rev 3, F4)* a `max_attempts_any_60min` of 7 to 10 with `published` > 0 is reported as churn outside the ladder. A warning sign from §6 is reported to him with rollback 1 as the proposal | agent |
| S7 | Him: the day after the deploy, open Frigate's live view of the porch camera. It shows live video, and you have not had to unlatch it since the unlatch that followed the deploy *(rev 3, F9)* | his eyes |

No agent opens a camera frame (W-23 §9.2): S7 needs his eyes.

## 8. Out of scope, and follow-ups noticed

- Why cam2's logins took 5-17 s and then reached go2rtc's 30 s start timeout. A slow login uses up most of that
  budget before the first picture. Whether `STARTTIMEOUT_S` should grow is a separate question, for the measured
  timings on the card, not for this wish.
- A limit per camera.
- Measuring the cameras' lockout limit.

## 9. What I could not verify

- §3's timings come from a model of the sessions (about 35 s each), run through the real `policy.decide`. They are
  not from the hub.
- That snapd runs the configure hook on `snap revert`. D6 does not depend on it: the file lives in `$SNAP_COMMON`,
  and an older revision ignores it.
- The gate's 150 ms bound with the extra file read is to be measured (S3), not assumed.
