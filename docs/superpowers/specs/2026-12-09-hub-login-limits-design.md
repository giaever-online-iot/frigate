# W-33 Spec: hub camera logins — limit only what can hurt

**Classification: bounded.** The rules live in one pure function, `policy.decide`. The rules change, and one number
(the hourly ceiling) becomes a snap setting. There is one new small module, a few lines in the configure hook, test
updates and one tool fix. No new daemon, and no change to go2rtc, Frigate, the T-END end classes or the ledger format.

**Status:** draft for spec review, 2026-12-10. Revision 6.
**Fix log:**
- Revision 1 (`f37b2a4`): 10 logins an hour and 10 in a row, as two snap settings.
- Revision 2 (`46ef6fb`): D3 (the 15-minute rung repeats) decided by his answer to Q2.
- **Revision 3:** his answer to Q4, «Limit only what can hurt», with the controller's seatbelt (its Q5 ruling, which it
  told him as a correction), **replaces the 10/10 design**. Revision 2's D1 (10 an hour, 10 in a row) and its D5
  settings pair (`ezviz.logins-per-hour` 1-10 and `ezviz.latch-after` 1-10) are superseded by D2, D6 and D7 here.
  The spec review of revision 2 (card W-33 A2, `review/w33-spec` `37c6ce5`, approve_with_changes, F1-F9) is folded in
  where its findings still apply to the new design. Each such place is marked *(A2 Fn)*. Where a finding changed shape
  with the design, the mark says how.
- **Revision 4:** the spec review of revision 3 (card W-33 A5, `review/w33-spec` `94b3958`, approve_with_changes,
  N1-N6) with the controller's rulings on the card: N1, N2 and N3 yes; N4, N5 and N6 taken. Each change is marked
  *(rev 4, Nn)*. New: D3b (a published session resets the ladder), D15 (the ledger trim), and D5's video reserve,
  talk record names and talk failure ladder. Two points are worded more narrowly than the finding:
  - N2: the ruling's `keep_from = min(now - WINDOW_S, t of the last unlatch)`, read literally, never trims after an
    unlatch older than a week (checked: 8,050 of 8,053 records kept on a 30-day ledger). D15 applies the ruling's
    "bounded by TRIM_KEEP_S" as an explicit clamp.
  - N4: W-23 S2 does say "a clean go2rtc restart after a long session gives exactly 1 new login per camera, with no
    60 s gap" (W-23 spec line 450). D4 keeps the citation, adds its line, and adds the code and the test that prove it.
- **Revision 5:** the re-check of revision 4 (card W-33 A8, `review/w33-spec` `4ae4d52`, approve_with_changes,
  R1-R3), as the controller briefed it. Each change is marked *(rev 5, Rn)*.
  - R1: D15 gains a positional rule. The trim never drops the last `unlatch`, and drops every `auth_fail` /
    `talk_auth_fail` that sits before it. A clock behind at boot could otherwise stamp an unlatch before the
    `auth_fail` it clears, and the 7-day cut would drop the unlatch, keep the `auth_fail`, and latch the camera again
    in silence. D11 gains the clock-behind ledger and its mutations. The gate's trim trigger skips the last unlatch, so
    a pinned old unlatch does not make the gate rewrite the ledger at every login.
  - R2: §8 is unchanged in substance. S1 names the clock-behind ledger. The card's S1-S7, which still held revision 1's
    text, are to be replaced with §8's.
  - R3: D15's cut is written plainly: the last 7 days. The `max(…, min(…))` clamp is gone, because it always reduced
    to the 7-day cut.
  - D4's W-23 S2 citation is unchanged from revision 4 (A8 withdrew A5's N4).
- **Revision 6:** the re-check of revision 5 (`review/w33-spec` `35554c0`, approve_with_changes, F1-F2), with the
  controller's rulings. Each change is marked *(rev 6, Fn)*.
  - F1: D15 keeps the last `unlatch` and drops nothing else by position. Revision 5's second exception (drop every
    `auth_fail` / `talk_auth_fail` before the last unlatch) is removed, with its D11 mutation and its record assertion.
    It did not change any decision, and it hid a cleared `auth_fail` from `ezviz-ledger.sh`'s `ends=` count, which §7
    and S6 read. D15 now says what the tool prints (it has no latch or unlatch counts), and §7 and S6 name its fields.
    The clock-behind test stays.
  - F2: §3 and D11 list the two `test_ledger.py` tests that call `Ledger.trim` with `keep_from`, and how each changes.
**Builds on:** the W-23 design (`docs/superpowers/specs/2026-11-16-hub-real-cameras-design.md`, "W-23 spec"): D4 (the
login budget), T-END (§4.3) and D7 (state in `$SNAP_COMMON`). Also the W-27 design
(`docs/superpowers/specs/2026-12-06-hub-helper-stall-design.md`). Everything in them stays as it is, except where a
decision here says otherwise.
**Source read at:** `origin/main` `05323ac`. Line numbers below are from that commit.

## 1. Why

On 9 Dec the porch camera (cam2) latched at 19:22:39Z after three logins in a row that did not publish video
(`start_timeout` at 18:57-19:21Z). Its logins took 5-17 s instead of about 1 s. Since the stability run began (T5) it
had made 24 logins, all `login_ok`: 12 published and 7 `start_timeout`. Nobody had the EZVIZ app open.

How the answer developed, in his words and on the card:
- «Raise the login attempts to 10.» Q1 picked 10 an hour and 10 in a row; Q2 picked "wait 15 minutes between tries"
  after the third failure.
- Then he asked why the limits exist at all. The controller relayed it as «Why do we have these limitations at all?»
  (Q3). The honest answer: W-23 set them as a precaution, because nobody had measured the cameras' own lockout. Nothing
  shows that a camera punishes logins that work. The real dangers are wrong passwords (a camera locks out after
  several) and a runaway loop.
- His point about talk (W-26): «But what if I want to talk to the person by the door several times? Do I have to wait
  1 minute for each time I can open the audio connection?»
- Q4, his answer: **«Limit only what can hurt».** The controller's seatbelt (its Q5 ruling, told to him as a
  correction to option 1): a ceiling of 60 logins per camera per hour, which a person never reaches; talk never waits
  after a login that worked; video keeps its 60 s spacing.

## 2. The rules after W-33

| What happens | Today (W-23 D4) | After W-33 |
|---|---|---|
| A wrong password (`auth_fail`, T-END E2) | latches the camera at once | **the same** (D1) |
| Logins in a row that give no video (P2 ends, E7-E11) | 3 in a row latch the camera until he unlatches it | **never latch**. They climb the ladder like any failed session (D2) |
| After a failed session (T-END *rung*) | 60 s, 5 min, 15 min, then until the 3-per-hour window allows | 60 s, 5 min, 15 min, then **15 min again and again**, with no end (D3) |
| The ladder goes back to 60 s | after a session published for 60 min, or after 60 min with no login | after **any session that published**, or after 60 min with no login (D3b, *rev 4, N1*) |
| Between two video logins | at least 60 s, measured from the earlier login | **the same** (D4) |
| A talk login after a login that worked | (W-26 not built; its spec shares the 3-per-hour cap) | **no wait**, unless the hour already holds 58 logins: the last 2 are kept for video (D5, *rev 4, N3*) |
| Logins per camera in any rolling hour | at most 3 | at most **60**, video and talk together, a snap setting from 1 to 60 (D6, D7) |
| How much ledger the gate keeps | the last 7 days, and everything since the last `published` or `unlatch` | the last 7 days, and always the last `unlatch` (D15, *rev 4, N2; rev 5, R1*) |

## 3. What reads or assumes the old cap and the latch row

Found with `grep` over `05323ac` for the constant names, `decide(` and `policy`, the seeded ledgers, and "3 an hour"
in its spellings. The A2 review's additions are marked.

| Where | What it assumes | W-33 |
|---|---|---|
| `ezviz_source/constants.py:8,15` | `CAP_ATTEMPTS = 3`, `LATCH_ROW = 3` | **both names removed** (D8, *A2 F2*). `DEFAULT_LOGINS_PER_HOUR = 60` and `W23_LOGINS_PER_HOUR = 3` (for tests and the invalid-file fallback) take their place |
| `ezviz_source/policy.py:80-88` | the latch row: counts P2 ends; `row >= C.LATCH_ROW` latches | **removed**: `latched = latch_file or auth` (D2) |
| `ezviz_source/policy.py:112-113` | rung 4+ waits `attempts[-C.CAP_ATTEMPTS] + WINDOW_S` | replaced by the repeated 15-min rung (D3) |
| `ezviz_source/policy.py:119` | the cap: `attempts[-C.CAP_ATTEMPTS] + WINDOW_S` when the window is full | reads the ceiling in effect (D6, D8) |
| `ezviz_source/gate.py:36` | the line `attempt n/3 in window` | prints the ceiling in effect (D10) |
| `ezviz_source/check.py:34`, `unlatch.py:52` | `policy.decide(...)` with the constants; `unlatch` treats a ledger-only row latch as latched | pass the loaded limits; a ledger-only latch can now only be an `auth_fail` (D10) |
| `tests/hub/ezviz-ledger.sh:14,74,85` | exits 1 when a rolling hour holds `> 3` attempts; `:14`'s comment says `> 3` *(A2 F3: `:14` added)* | compares with the hub's ceiling in effect, and the comment says so (D10) |
| `tests/hub/observe.sh` | nothing: it only labels helpers | unchanged (checked) |
| `tests/ezviz/test_runtime.py:30` | pins `(3, 3600, 60, (60, 300, 900), 3)` | pins the new constants (D11) |
| `tests/ezviz/test_policy.py`, cap tests (`test_fourth_attempt_in_60_min_refused`, the W-27 `test_three_stalls_in_an_hour_hold_the_cap_as_before`, `test_unlatch_resets_row_and_ladder_not_cap`'s cap part) | a cap of 3 | run at an explicit ceiling of 3 (D11) |
| `tests/ezviz/test_policy.py`, row tests (E7-E10 `test_E7_E8_E9_E10_each_add_one`, `test_two_P2_ends_do_not_latch`, E11, J2, E6's row reset, the W-27 `test_p2_stall_adds_one_to_the_row` and `test_p3_stall_is_one_rung_and_resets_the_row`'s row part, `test_unlatch_resets_row_and_ladder_not_cap`'s latch part) | three P2 ends latch | **rewritten**: the same ledgers never latch, and the ladder still climbs (D11) |
| `tests/ezviz/test_policy.py` `test_ladder_climbs_60_300_900_then_window` | rung 4 waits for the 3-per-hour window: `[61, 362, 3600, 3661]` | **rewritten** *(A2 F1)*: D3 removes that rule, so at a ceiling of 3 the 4th value is 4501 (checked: with D3 applied, 33 of 34 tests pass and this one gives `[61.0, 362.0, 3600.0, 4501.0]`). It is renamed for the repeated rung (D11) |
| `tests/ezviz/test_helper_s15.py:84,102` (J2, K3), `:54-58` (the "control: row 3") *(A2 F3: `:54-58` added)* | real helpers that latch after 3 P2 ends | **rewritten**: the next helper is admitted when the ladder allows, with no latch (D11) |
| `tests/ezviz/test_helper_s14.py:56-57,70` (row 2 / row 3) *(A2 F3)* | `policy.decide` latches at row 3 | **rewritten**: not latched (D11) |
| `tests/ezviz/test_helper_s1.py` | the auth latch and the cap of 3 | the auth tests unchanged; cap cases at an explicit ceiling of 3 (D11) |
| `tests/ezviz/test_unlatch.py` `setUp` (`row_full()`), `:65` (N3, a ledger-only latch), `:81` *(A2 F3)* | a row-full ledger is latched by the ledger alone | seeded with an `auth_fail` instead, the only ledger-only latch left (D11) |
| `tests/ezviz/test_gate.py:219`, `tests/ezviz/test_probe.py:175` *(A2 F3)* | `budget_wait` with 1 attempt; "three P2 ends would latch" | pass the limits; `test_probe`'s comment and assertion follow D2 (D11) |
| `tests/ezviz/test_ledger.py:82-90` (`test_trim_keeps_last_7_days_and_keep_from`), `:115` (`L.trim(now, keep_from=now)` in the SF12 waiter test) *(rev 6, F2)* | `Ledger.trim` takes a `keep_from` argument; the first asserts that `keep_from` keeps an 8-day-old record | the first is **rewritten** for D15's rule; the second only drops the argument (D11, D15) |
| `tests/ezviz/probe-run.sh:44` and the laptop probe's helper mode (`probe.py --helper`) *(A2 F3)* | `--status` decides `latched` with `policy.decide`; `--helper` runs the real gate against a **real camera** from the laptop, in a probe state dir with no `limits.json` | the probe writes a limits file with a ceiling of 3 into its state dir (D12) |
| `tests/ezviz/serve-ezviz.test.sh:400`, `:455`, `:474`, and the header at `:21-22` *(A2 F3: `:455`, `:474` and the header added)* | scenarios 6, 8b and 9 seed 3 attempts to get `budget_wait` | each scenario writes a limits file with a ceiling of 3 (D11) |
| `tests/hub/ezviz-ledger.test.sh:21-22` (case b), `:50-53` (n6), `:58-59` (op) *(A2 F3: n6 and op added)* | case b: 4 attempts in an hour exit 1; n6: three P2 ends give `latched=1`; op: two P2 ends and an open P2 give `latched=1` | case b at the fixture's ceiling; n6 and op now give `latched=0`, with the exit codes to match (D10, D11) |
| `tests/ezviz/frozen_d495a0c/` | its own frozen `constants.py` and `policy.py`, pinned by hash (`test_helper_w27.py:27-31`) | **not touched** (D11) |
| `docs/w23-findings.md:125` | "up to 3 more logins that hour" | reworded (D13) |
| W-23 spec D4, §4.3, §4.5, S1, S8; W-27 spec D3, D4; the W-23 plan | "3 per hour", "three in a row" | records of their time, **not edited** (D13) |

`SPACING_S`, `WINDOW_S`, `LADDER_RESET_IDLE_S` and `FIXED_WAIT_S` keep their values and code.
`LADDER_RESET_PUBLISHED_S` is no longer used (D3b). The ledger trim changes: its keep rule (`ledger.py:160`), its
call (`gate.py:97`, `_row_start`) and its trigger (`gate.py:96`) (D15, *rev 4, N2; rev 5, R1*).

## 4. What the new rules do, in numbers

These come from the real `policy.decide` at `05323ac`, patched to the rev 4 rules: no row latch, the 15-min rung
repeats, any published session resets the ladder (D3b), the ceiling of 60. The numbers are the reviewer's `sim3r.py`
(card A6, mode `rev3r`), which I re-ran with the same results. Its sessions publish 9 s after the login. My `sim3.py`
(A4) gives the same counts, one fewer in the loop rows (it stops before a start at exactly 24 h). Each case is a camera
in that state for 24 hours, with every login at the first moment `decide` allows (refused decisions cost no login).

| Camera state for 24 h | Logins in 24 h | Most in any hour | Video up | Latches? | Today (3/3): logins · video up |
|---|---|---|---|---|---|
| logs in, never gets video (cam2's 9 Dec case; login +10 s, start timeout +35 s) | **94** (first ten at 0, 1.6, 7.2, 22.8, 38.3, 53.9, 69.5, … min) | 6 | 0 % | no | 3, then latched until he unlatches it |
| cannot be reached (`net_fail` +10 s) | 97 | 6 | 0 % | no | 73 · 0 % |
| **delivers video, drops after 10 min** (Wi-Fi flaps) *(rev 4, N1)* | 130 | 6 | **89.7 %** | no | 73 · 50.0 % |
| delivers video, drops after 50 min *(rev 4, N1)* | 29 | 2 | 97.8 % | no | 26 · 88.0 % |
| **runaway loop: publishes, then stopped after 11 s** (a go2rtc restart loop, E13) | **1441** (one a minute) | 60 | 18.3 % | no | 73 · 0.9 % (A5) |
| helper dies after publishing (E17, fixed 60 s) | 1081 | 45 | 13.8 % | no | — |

Without D3b (rev 3), the 10-minute flapper was up only 40.6 % (59 logins), less than today's 50.0 %. That is A5's N1.

A video-only loop is held to one login a minute by the spacing (D4), which is also 60 an hour: the ceiling binds
only when talk logins add to video's (D6).

## 5. Decisions

- **D1. A wrong password still latches the camera at once. Unchanged.** `policy.py:88` becomes
  `latched = latch_file or auth`: `auth` is set by any `auth_fail` end after the last `unlatch` (`:86-87`). *Why:*
  this is the one danger everyone agrees on. A camera locks out after several wrong passwords, and a lockout cost
  about a day (W-23 D4). A lockout that shows itself as an authentication failure is also caught here, after one
  login. *Proved by* `test_policy.py::TestTEnd::test_E2_auth_fail_latches` and
  `test_helper_s1.py::test_auth_fail_latches_and_next_helper_opens_no_socket`, unchanged, plus one new policy test:
  E2 after 30 sessions that published, at the default ceiling (mutation: drop `auth` from the line → not latched).

- **D2. No latch row: logins that give no video never latch.** The row count (`policy.py:80-85`) and `LATCH_ROW` are
  removed. A P2 end (E7-E11) is a failed session: it climbs the ladder (D3) and nothing more. T-END's *Latch row*
  column no longer applies. Its *Ladder* column is unchanged.
  *Why:* his Q4 answer. A login that works but brings no video is not a password failure. Nothing shows that the
  camera counts it toward a lockout. Latching on it is what took cam2 dark on 9 Dec until someone unlatched it by hand.
  *The cost:* a camera that logs in and never delivers now keeps trying, about 4 times an hour (94 a day, §4), until
  it delivers or someone stops it. The ledger shows it (§7).
  *Supersedes:* rev 2's "10 in a row" (its D1, Q1.a1).

- **D3. After a failed session: 60 s, 5 min, 15 min, then 15 min again, forever (Q2.a1).** The ladder is
  `LADDER_S = (60, 300, 900)`, and every rung after the third waits `LADDER_S[-1]` from the end. W-23's rung-4 rule
  ("until the window allows", W-23 plan P7) goes away. Which ends are rungs, and the ladder's resets (after 60 min
  published, after 60 min with no attempt), are as T-END and W-23 D4 say.
  *Why:* his Q2 answer, «Wait 15 minutes between tries». Spread-out tries ride out a Wi-Fi spell of an hour or more,
  and they spend few logins against a lockout nobody has measured (6 in the first hour, then about 4 an hour, §4).
  *At every ceiling* *(A2 F1)*: D3 holds whatever the ceiling is, 3 included. So a ceiling of 3 on W-33 code (rollback
  1, §7) gives today's hourly number with D3's pacing and no latch row, not today's behaviour.

- **D3b. Any session that published resets the ladder to rung 1** *(rev 4, N1; controller ruling)*. In the ladder loop
  (`policy.py:98`), the reset condition `s["published"] is not None and s["end"]["t"] - s["published"] >=
  LADDER_RESET_PUBLISHED_S` becomes `s["published"] is not None`. As today, the reset happens before the session's own
  end is counted, so a drop after video waits `LADDER_S[0]` = 60 s. This supersedes W-23 D4's "resets after a session
  that stayed published for at least 60 minutes". The idle reset (60 min with no attempt) stays.
  *Why:* «limit only what can hurt». A camera that has just delivered video is not hurting. Under rev 3 such a camera
  climbed to 900 s after three drops and was up only 40.6 % of a day of 10-minute drops, against 50.0 % today: a step
  backwards for the case this wish is about. With D3b it is up 89.7 %, with at most 6 logins in any hour (§4).
  *What still holds it:* a loop that publishes and then fails waits 60 s after each drop. The 60 s spacing (D4) and the
  ceiling (D6) still bound it to 60 an hour, as for the stop loop. A camera that never publishes never resets, so
  D3's 15-min pace stands for it.
  *Test:* a session that published for 10 s and then ended `session_end`, after three rung ends, gives a next allowed
  time 60 s after its end (mutation: the 3600 s condition back → 900 s).

- **D4. Video logins stay at least 60 s apart, measured from the earlier login, as today.**
  `spacing = attempts[-1] + SPACING_S` (`policy.py:118`) is unchanged and counts video `attempt` records only.
  *Why:* this is the controller's seatbelt (Q5 ruling, "video helper logins keep the 60 s spacing"). A video
  reconnect is not urgent, and the spacing holds a restart loop to one login a minute (§4: 1440 a day, against no bound
  without it).
  *Why from the earlier login, not from the session end* (the brief wrote "60 s after any session end"): measured from
  the end, every clean go2rtc restart after a long session would leave the cameras dark for 60 s. W-23 S2 requires
  that "a clean go2rtc restart after a long session gives exactly 1 new login per camera, with no 60 s gap" (W-23
  spec line 450). Today's code gives it (`policy.py:118`), and `serve-ezviz.test.sh` checks it (`:373-387`,
  check "7 (E13)") *(rev 4, N4: line, code and test added)*. Measured from
  the login, a loop is still held to one a minute. The failure path already waits from the end: rung 1 is 60 s after
  the failed session ends (D3). So "after a failed login, at least 60 s" holds as the brief wants. The reviewer
  confirmed this reading (A5).

- **D5. Talk logins never wait after a login that worked.** W-33 builds no talk code. It fixes the rule that W-26
  builds on:
  - a `talk_attempt` counts toward the hourly ceiling (D6) and nothing else in video's decision;
  - video's spacing (D4) counts video `attempt` records only, so a call never delays a video reconnect by the spacing;
  - talk has no spacing after a login that worked, video or talk;
  - **a video reserve** *(rev 4, N3; controller ruling)*: talk is refused while the window holds `ceiling − 2` or more
    logins of either kind (58 at the default). Talk never takes video's last 2 logins of the hour. *Why:* video alone
    never reaches the ceiling, because the spacing holds it to 60 an hour, but talk has no spacing. A talk loop, or an
    automation that plays sounds often, could fill the hour and refuse video's next reconnect for up to an hour. A
    person never notices a limit of 58 calls in an hour;
  - **talk records never look like video's** *(rev 4, N5)*: W-26's records use `talk_*` names (`talk_attempt`,
    `talk_ok`, `talk_end`, `talk_auth_fail`), and none of them is ever in `END_EVENTS`. `decide` tells the two apart by
    `ev` only. *Why:* `policy._split` closes the open video session on any record whose `ev` is in `END_EVENTS`
    (`policy.py:35`), so a talk end with a video name would end the video session in the ledger;
  - **a failed talk login climbs the D3 ladder over talk's own ends** *(rev 4, N6: a requirement on W-26, no longer a
    recommendation)*: 60 s, 5 min, 15 min, then 15 min again. *Why:* otherwise a failing talk path would run at the
    ceiling, with nothing but the ceiling to stop it;
  - an `auth_fail` or `talk_auth_fail` latches both paths (W-26 D8, unchanged).
  *Why:* his door point: calling back at once must work. The ceiling, the reserve and the talk ladder still bound a
  loop of talk logins.

- **D6. A ceiling of 60 logins per camera in any rolling 60 minutes, video and talk together.** The window check is
  unchanged in form: `attempts[-N] + WINDOW_S` once the window holds N, with N the ceiling in effect. W-26 counts
  `talk_attempt` in it.
  *Why:* the seatbelt against a runaway loop (Q5 ruling). A person never reaches 60 calls and reconnects in an hour.
  Video alone is already held to 60 an hour by D4. The ceiling is what bounds talk plus video together.

- **D7. The ceiling is a snap setting, `ezviz.logins-per-hour`: an integer from 1 to 60, unset means 60. The spacing
  and the ladder stay constants.**
  - *Validation in the configure hook, by the W-23 rules* (as `disk-floor-gib`, `snap/hooks/configure:36-39`): a value
    that is not digits only (no leading zero), or is outside 1-60, makes the hook `fail`. That fails the `snap set`, so
    snapd never stores the value.
  - *Why a setting:* it is the one number he may want to lower quickly while the lockout is unmeasured: back to 3 is
    rollback 1 (§7). As a setting that is one `snap set`, with no build, no restart and no login. As a constant it
    would be a build, an install on the hub on his go, and a go2rtc restart, which is a login per camera.
  - *Why 60 is the top:* it is the controller's ruling. Going higher is a new risk decision, so it needs a spec and a
    build.
  - *Why the spacing and the ladder are not settings:* they are the loop guard (D4) and his Q2 choice (D3). Nothing on
    the card asks to tune them, and every setting adds a validation path and tests.
  - *Why a hyphenated name:* `unlatch.py` reads all of `snapctl get -d ezviz` and treats each key as a camera name that
    must match `^[a-z0-9_]{1,32}$` (`unlatch.py:37-40`). A hyphenated key can never be a camera, so the current code and
    older revisions skip it. (A2 checked this by running `unlatch.run` with such keys.)
  - *Supersedes:* rev 2's D5 pair. `ezviz.latch-after` no longer exists.

- **D8. One source for the ceiling: the hook writes a limits file, and every reader uses the same loader.**
  - The configure hook writes `$SNAP_COMMON/ezviz/limits.json`, `{"logins_per_hour": 60}`: root, mode 0600, in a
    0700 directory. It writes a temporary file, fsyncs it and renames it into place. It always writes the value in
    effect, set or default.
  - *Order and directory* *(A2 F6)*:
    - The file is written **after** the unlatch step (`configure:48`), as the last step that can fail. If it were
      written first and the unlatch then failed, snapd would roll the `snap set` back, but the file would keep the new
      value.
    - The hook creates `$SNAP_COMMON/ezviz` (0700) when it is missing. At install it does not exist yet: today only the
      gate makes it.
    - A write failure fails the hook. During a `snap refresh` that makes snapd undo the refresh. That is accepted: a
      refresh whose limits cannot be written must not run.
  - A new stdlib module, `ezviz_source/limits.py`, reads the file. The gate, `check.py`, `unlatch.py`, `probe-run.sh`
    and `ezviz-ledger.sh` pass what it loads to `policy.decide`.
  - *The API* *(A2 F8)*: `policy.decide(records, now, *, latch_file, limits)`. `limits` is keyword-only and has
    **no default**, so no caller silently gets the hub's default. That covers W-26's planned `talk_decide`, the probe
    and the tests.
  - *The file schema* *(A2 F8, now one key)*: exactly the one key `logins_per_hour`, a real integer from 1 to 60.
    JSON `true` is refused: Python reads it as a `bool`, which `isinstance(x, int)` and `1 <= x <= 60` would both
    accept as 1. Any other shape is `invalid`.
  - *A missing file* means the default, 60: an unset setting means the default. *An invalid file* means
    `W23_LOGINS_PER_HOUR = 3`, and the helper prints one fixed line, `limits_invalid`. *Why:* a file we cannot trust
    must never raise the budget.
  - *The names* *(A2 F2)*: `CAP_ATTEMPTS` and `LATCH_ROW` are removed. *Why:* left in place, `CAP_ATTEMPTS = 3` would
    be a stale number that some reader takes for the cap in effect, as W-25's plan does today (§6). Removed, such a
    reader fails loudly. The ceiling in effect is read from `ezviz-ledger.sh`'s `limits` line or from `limits.json`.
  - *Why not `snapctl get` in the helper:* it would add a subprocess to every dial, and the `budget_wait` refusal has a
    150 ms bound (W-23 N5, `test_gate.py:91`).
  - *Why not an argument on the go2rtc exec line:* a change would then need a go2rtc restart, which is a login per
    camera.
  - *Why `$SNAP_COMMON`:* settings belong to the whole snap, not to one revision. The latch and the ledger live there
    for the same reason (W-23 D7). An older revision never reads the file.

- **D9. A change takes effect at the next decision, with no restart and no login.**
  - Lowering the ceiling counts the attempts already in the window.
  - A latch file stays until `ezviz.<name>.unlatch` clears it. That includes cam2's row latch from 9 Dec: removing the
    row (D2) does not clear an existing latch file.
  - A `snap set` of this key restarts nginx and certsync, as every `snap set` does today (`configure:52`), which costs
    no camera login. It does not restart go2rtc: that happens only when `rtsp.access` changes (`configure:66-75`).

- **D10. The tools show and use the rules in effect.**
  - The gate prints `attempt n/<ceiling> in window`.
  - `check.py` and `unlatch.py` decide with the loaded limits. `latched` now means a latch file, or an `auth_fail`
    after the last `unlatch`.
  - `ezviz-ledger.sh` fetches the hub's `limits.json` in the same one read-only command (a new `== limits` section
    before `== end`). It prints `limits logins_per_hour=<n> source=file|default|invalid`, and exits 1 when a rolling
    hour holds more attempts than that ceiling. Its `:14` comment follows *(A2 F3)*.
  - `observe.sh` needs no change.

- **D11. Tests.**
  - The tests that rest on a cap of 3 pass an explicit ceiling of 3: as the `limits` argument, or as a limits file in
    the test's state directory. Their meaning does not change.
  - The tests that assert the latch row are **rewritten**, not just re-pointed (§3 lists them). The same ledgers must
    now give "not latched", and the ladder wait each rung gives. *Why:* their old assertion is the behaviour D2
    removes. Kept, they would test a rule that no longer exists.
  - `test_ladder_climbs_60_300_900_then_window` is rewritten and renamed for the repeated rung *(A2 F1)*.
  - `test_unlatch.py` seeds an `auth_fail` where it seeded a full row (`setUp`, N3 at `:65`) *(A2 F3)*.
  - *(rev 6, F2)* `test_ledger.py`'s two trim tests lose the `keep_from` argument, which D15 removes:
    - `test_trim_keeps_last_7_days_and_keep_from` (`:82-90`) is **rewritten** and renamed for D15's rule: of `stop`
      records 9, 8 and 6 days old, `trim(now)` keeps only the 6-day one; and with an `unlatch` 8 days old that is the
      last `unlatch`, `trim(now)` keeps that `unlatch` and the 6-day record, while an older `unlatch` before it is
      trimmed by `t`;
    - the SF12 waiter test (`:115`) calls `L.trim(now)`. Its 9-day-old record is still trimmed, so the test means what
      it meant.
  - New tests:
    - a ledger of 30 P2 ends is not latched, and the next allowed time is 900 s after the last end (mutation: put the
      row back → latched);
    - the ceiling: at the default, the 60th video login in an hour is allowed when the spacing allows, and the 61st is
      refused;
    - at a ceiling of 3, the 4th attempt is refused;
    - E2 at the default ceiling (D1);
    - *(rev 4, N1)* D3b: a 10-s published session after three rung ends gives 60 s, not 900 s (mutation: the 3600 s
      reset condition back → 900 s);
    - *(rev 4, N2; rev 5, R1 and R3; rev 6, F1)* D15, through the real `Ledger.trim` on a ledger file: a 30-day P2
      ledger at D3's pace is trimmed to the last `TRIM_KEEP_S`, and the next decision is the same as on the untrimmed
      ledger. Four ledgers: no unlatch; an old `auth_fail` + `unlatch` on day 1; an `auth_fail` on day 20 and its
      `unlatch` on day 26 (the cut falls between them); and **the clock-behind ledger**: an `auth_fail` at day 20,
      then its `unlatch` written after it but stamped day 11, then P2 sessions to day 27. After the trim, the last
      `unlatch` is still there, and `decide` gives the same answer as before the trim. Mutation, red: the last
      `unlatch` trimmed by `t` like any record, which is the plain 7-day cut, revision 4's rule (the clock-behind
      ledger reads `latched`);
    - *(rev 5, R1)* the trim trigger: a ledger whose first record is an `unlatch` 30 days old, and whose oldest other
      record is between 7 days and 7 days and an hour old, is not rewritten by the next admitted attempt (mutation:
      the trigger reads `recs[0]` again → the trim runs and drops that record);
    - an `auth_fail` older than 7 days with no `unlatch` after it: trimmed by `t`, and the camera stays latched by its
      latch file;
    - each case of the D8 loader: missing, valid, `true`, 0, 61, `"60"`, an extra key, not JSON;
    - D9's lowering;
    - the hook's accepts and refusals.
  - Each new test is mutation-checked: the ceiling back to 3, the loader ignoring the file, the `invalid` case falling
    back to 60, the row put back. Each mutation must turn its test red.
  - `tests/ezviz/frozen_d495a0c/` is not edited. It is W-27's frozen reader of old ledgers, pinned by hash, and W-33
    adds no record type it would have to read.

- **D12. The laptop probe keeps a ceiling of 3** *(A2 F3)*. `probe.py --helper` and `probe-run.sh` write
  `{"logins_per_hour": 3}` to the probe's own state dir (`<state-dir>/ezviz/limits.json`, the file the loader reads
  there) before the gate runs. `--status` reads it.
  - *Why:* the probe logs in to a **real camera** from the laptop, outside the hub's ledger. Those logins count
    toward the same unmeasured lockout. A probe run is a measurement made on his go, one login per camera, and needs no
    more.
  - Without the file the probe would run at the default 60. W-25's gate GB uses this probe.

- **D13. Documents.**
  - `docs/w23-findings.md:125` is reworded to "up to the hourly ceiling".
  - The W-23 and W-27 specs and plans are not edited: they record their own time. This spec replaces W-23 D4's cap,
    rung-4 rule and latch row, and W-23 S8's "≤ 3 logins in every rolling hour". For any later soak the bound is the
    ceiling in effect.
  - The hub runbook gains the `snap set` line, its range, and rollback 1. The plan names the file.

- **D14. The deploy is on his go, after the stability run (10 Dec 03:37 CET), with a post on AM-821 before any hub
  change.**
  - The install restarts go2rtc, which costs one login per camera.
  - cam2's latch from 9 Dec survives the deploy (D9). Clearing it is a separate `snap set frigate
    ezviz.cam2.unlatch=$(date +%s)`, also on his go.
  - The setting stays unset, so the ceiling is 60.

- **D15. The ledger trim keeps the last 7 days** *(rev 4, N2; controller ruling)*. With no row, `_row_start` (the last
  `published` or `unlatch`) is no longer the bound. A camera that never delivers writes about 4 sessions an hour forever,
  and nothing it writes moves `_row_start`, so today's rule would never trim its ledger. A5 measured `parse` +
  `decide` on such a ledger: 7 days 10 ms, 30 days 39 ms, a year 416 ms on the laptop. At W-23's estimate of a Pi 4 times
  slower, a month passes N5's 150 ms `budget_wait` bound.
  - *The rule* *(rev 5, R1 and R3; rev 6, F1)*. `ledger.trim` keeps a record when its `t` is within the last 7 days
    (`t >= now - TRIM_KEEP_S`), with one positional exception, by its place in the file and not by its `t`: the
    **last `unlatch` record is always kept**, whatever its `t`. Nothing else is kept or dropped by position.
    The `keep_from` argument and `_row_start` go (`gate.py:97`, `ledger.py:160`). *(R3)* Revision 4 wrote this cut as
    `max(now - TRIM_KEEP_S, min(now - WINDOW_S, last unlatch))`. Since `ledger.trim` keeps a record when
    `t >= now - TRIM_KEEP_S` **or** `t >= keep_from`, and that `keep_from` is never earlier than `now - TRIM_KEEP_S`,
    the second test could never keep anything the first did not. The unlatch's `t` never mattered, so the formula is
    gone.
  - *Why the positional rule* *(R1)*. `decide` finds the unlatch by its place in the ledger (`policy.py:76`). The trim
    cut goes by `t`. The two agree only while the clock moves forward. The hub has no clock battery, and after a cold
    boot its clock can be behind until NTP syncs (W-23 findings, N9). Then an `unlatch` written after an `auth_fail`
    can carry an earlier `t`. A week later the 7-day cut falls between the two stamps. A plain cut by `t` drops the
    unlatch and keeps the `auth_fail`, and the next decision reads the camera as latched again. No latch file is
    written, because the old `latch` record is still in the tail, so the camera goes dark in silence until he unlatches
    it again. Checked (scratchpad, the real `Ledger.trim` on a file with the line patched, decisions by `05323ac`'s
    `policy.decide` with rev 4's rules patched in): the plain cut gives `budget_wait` before the trim and `latched`
    after; the rule above gives `budget_wait` both times. The W-23 rule did not have this hole, because its
    `keep_from` was the back-dated unlatch itself. D15 is what makes it reachable.
  - *Why no `auth_fail` is dropped by position* *(rev 6, F1)*. Revision 5 also dropped every `auth_fail` /
    `talk_auth_fail` before the last unlatch. That changed no decision: `decide` reads only what lies after the last
    `unlatch`, which is always kept, so a cleared `auth_fail` before it is never read as a live one, kept or not. It
    did cost the record. `ezviz-ledger.sh` (`:82-84`) prints `attempts`, `login_ok`, `published`, `ends=` (a count of
    each end class in the ledger as kept), `open`, `latched`, `max_attempts_any_60min`, `attempts_since`,
    `login_ok_since` and `last=`. It has **no `latch` or `unlatch` count**, and D10 adds only the `limits` line. A
    cleared `auth_fail` therefore shows only in `ends=`, and revision 5's drop removed it at the first trim after the
    unlatch. Checked (scratchpad, the tool's own `ends=` count over `05323ac`'s `END_EVENTS`; 10 days of P2 history,
    then an `auth_fail` an hour ago, its latch, his unlatch and one login): untrimmed `ends=auth_fail:1,start_timeout:917`;
    after revision 5's trim `ends=-`; after this rule `ends=auth_fail:1`. Under this rule an `auth_fail` stays in
    `ends=` for 7 days, cleared or not, and §7 and S6 read it there.
  - *The trigger* *(rev 5, R1)*. The gate trims only when the oldest record is older than 7 days and an hour
    (`gate.py:96`, `recs[0]`), so a trim drops about an hour of records at a time. A kept old unlatch is often the
    first record, and with `recs[0]` the trigger would then fire at every admitted attempt and rewrite the file each
    time (checked: 2,122 rewrites in 30 days after an unlatch on day 0, against 425 when the trigger skips it). The
    trigger reads the first record that is not the last `unlatch`.
  - *Size:* the trim keeps the last 7 days (1,941 records at D3's pace, 1,942 with the unlatch), and the ledger peaks
    at about 7 days plus an hour of records.
  - *Why the next decision does not change* (A5's reasons and A8's, checked on all four D11 ledgers through the real
    `Ledger.trim`: the same `Decision` before and after the trim, `budget_wait`, next allowed in 899 s; *rev 6, F1:*
    re-run with this rule, and the clock-behind ledger keeps 1,936 records, its `auth_fail` among them):
    - the ladder still gives 900 s: at D3's pace the last hour always holds at least 3 failed sessions;
    - the idle reset reads `attempts[-1]`, which is kept;
    - the last `unlatch` is kept, so `decide`'s cut falls at the same place in the records it reads, and every
      `auth_fail` after it is kept or older than 7 days. An `auth_fail` with no `unlatch` after it that ages out of
      the 7 days leaves the camera latched by its latch file (written when it latched; checked). A latched camera
      makes no attempts, so its ledger is not trimmed anyway;
    - the window and the spacing read only the last hour.
  - *Test:* in D11.

## 6. What this changes for W-25, W-26 and W-27 (for the controller; their files are not edited here)

- **W-25** (spec `f113a58`; plan rev 3 `27683f9` on `spec/w25-camera-audio`):
  - Gate GB's "2 logins per camera, inside the 3-an-hour cap" still holds, with far more room. The laptop probe keeps
    a ceiling of 3 (D12). Its login still counts toward the camera's own lockout, as W-25 says.
  - W-25 S10's "W-23 S8's login bounds hold" should read "at most the ceiling in effect per rolling hour".
  - *The plan* *(A2 F2)*: Task 4 Step 2 (lines 679-681), H2 (lines 1781-1782) and the rev 3 note (line 1831) read
    the cap with `grep -E '^CAP_ATTEMPTS = [0-9]+$' …/ezviz_source/constants.py`. After W-33 that name is gone (D8),
    so the grep finds nothing. Those steps should read the ceiling from `ezviz-ledger.sh`'s `limits` line (or
    `limits.json`). At 60 their "`CAP − attempts in the last hour ≥ 1`" check almost always passes.
  - Task 11's private package copy (line 1480) sets `CAP_ATTEMPTS = 100` by `sed` and asserts a three-line diff. After
    W-33 that constant no longer exists. The default ceiling of 60 and the D3 ladder already allow its N ≥ 3 restarts
    with its `SPACING_S = 1` and `LADDER_S = (1, 1, 1)`. If it needs more than 60, it can change
    `DEFAULT_LOGINS_PER_HOUR` in its copy, because a limits file accepts at most 60 (D7).
- **W-26** (spec `41c0d59`; plan `7ed9867`) *(A2 F7, reshaped by D5)*:
  - The budget question changes shape. Its D5 ("talk only when video + talk attempts in the last hour ≤ 1", that is
    cap − 2 at a cap of 3), OQ1 ("about one sound or call per hour") and C6 ("from 3 logins to 2") rest on the
    3-per-hour cap. Under D5 and D6 here, talk shares only the ceiling of 60, has no spacing after a login that worked,
    and never delays video's spacing. W-26's own Q3 about its share has nothing left to decide.
  - **Requirements on W-26** *(rev 4)*:
    - **talk never takes video's last logins** (N3): a talk login is refused while the window holds `ceiling − 2` or more
      logins of either kind (58 at the default). This keeps W-26 D5's headline guard, now at the new ceiling;
    - **talk records use `talk_*` names that are never in `END_EVENTS`** (N5), and W-26 adds a test that a talk end
      inside an open video session leaves that session open;
    - **a failed talk login climbs the D3 ladder over talk's own ends** (N6): 60 s, 5 min, 15 min, then 15 min again.
  - Its D6 change to `policy.decide` (count `talk_attempt` in the cap and the spacing) becomes: count `talk_attempt`
    in the ceiling only (D5).
  - Its planned `talk_decide(records, now, *, latch_file)` needs the `limits` argument (D8), read from the same file,
    never its own copy of the numbers.
  - Its plan's tests (lines 448-510, for example `talk_decide(P2(0) + P2(1000) + P2(2000), …)` → latched) assume a
    latch row and a cap of 3 at the defaults. W-26 S6's "every existing video policy test passes unchanged" is no
    longer true after D2 and D3. W-26 S12 and plan line 855 say "≤ 3 logins of any kind per camera per hour", and its
    revert note says "video could make 3 logins". Each must be restated against D2-D6.
  - W-26 states its wait after a failed talk login (D5).
- **W-27** (merged): D3's "three in a row latch the camera, about 20-25 minutes after the first end" no longer holds.
  A camera that stalls into P2 every time now keeps trying on the ladder (D2, D3). W-27's own code does not depend
  on 3; its tests are in D11.

## 7. Risk, what to watch, and the rollback

- **The risk.** Nobody has measured how many logins the cameras accept before they lock themselves out (W-23 spec
  §10 item 6). Provoking a lockout on purpose is not acceptable, so it stays unmeasured. What limits the risk:
  - A wrong password is never sent twice: any authentication failure latches at once (D1). A lockout that shows
    itself as an authentication failure therefore costs one login.
  - A camera that fails in any other way tries at most 6 times in an hour, then about 4 times an hour (D3, §4).
  - A lockout that shows itself as refused connections ends sessions as `net_fail`. Those never latch, and they climb
    the same ladder: about 4 an hour.
- **The sustained worst case** *(A2 F4, recomputed for rev 3)*. Some ends do not climb the ladder: `stop` (E13), and
  `unknown_end` after publishing (E17, a fixed 60 s). A go2rtc restart loop, or a consumer that keeps stopping and
  starting the stream, therefore makes **one successful login a minute, 60 an hour, 1440 a day per camera**, without
  end. A helper that dies after publishing makes 1080 a day. Today the same loop makes 73 a day; at rev 2's 10/10 it
  was 241. With talk added, the ceiling holds the total to 60 an hour. This is the price of his Q4 answer. Its guard
  is that it is visible in the ledger at once.
- **What to watch** after the deploy, from `ezviz-ledger.sh`'s line per camera *(rev 6, F1: its real fields)*:
  `max_attempts_any_60min`, `login_ok` against `attempts`, the `ends=` mix, `latched`, and `attempts_since` and
  `login_ok_since`. Only the two `_since` fields are bounded by `--since`; the others count the ledger as kept (the
  last 7 days, D15). The tool has no latch or unlatch count: an `auth_fail` shows as `auth_fail:n` in `ends=`, and a
  latch as `latched=1`. Warning signs:
  - an `auth_fail` in `ends=` on a camera whose password has not changed;
  - a run of `net_fail` straight after a run of successful logins;
  - *(A2 F4)* `max_attempts_any_60min` above 6 together with `published` > 0. A failing camera never makes more than 6
    logins in an hour (D3), so this means churn outside the ladder: the loop above;
  - a camera with a long run of `start_timeout` and no `published`. It no longer goes dark by latching (D2), so this is
    how a camera that logs in without delivering shows itself.
  Any of them means stop, and roll back on his go.
- **Rollback, fastest first:**
  1. `sudo snap set frigate ezviz.logins-per-hour=3`. No restart, no login. It applies at the next decision.
     *(A2 F1)* This restores the hourly number of today, not today's behaviour: W-33's code keeps D3's pacing and has
     no latch row at any ceiling.
  2. *(A2 F5, reshaped by D2)* First rollback 1, so `limits.json` says 3 and a later refresh back to W-33 starts at
     3. Then `sudo snap revert frigate` to the revision before W-33. This restarts go2rtc (one login per camera).
     - The old code uses its own constants: a cap of 3 and the latch row of 3. It applies them to the ledger written
       under W-33. A row of 3 or more P2 ends latches at the next decision, and a full window waits up to an hour.
     - **Read the ledgers after a revert with the tools of the reverted revision** (`git -C <checkout> show
       <old commit>:tests/hub/ezviz-ledger.sh`, run with its own `spike/ezviz`). W-33's copy of `ezviz-ledger.sh`
       has no latch row, so it would print `latched=0` for a camera that the reverted helper latches at its next
       decision. A2 F5's original fix, a 3/3 limits file, cannot help here, because the row is gone from W-33's code.

## 8. Acceptance steps

| Step | Text | Who |
|---|---|---|
| S1 | Agent: on the laptop, the policy tests pass and each new one fails under its mutation. 30 P2 ends are not latched, and the next login is allowed 900 s after the last end. After the third rung every rung waits 900 s, and a session that published resets the ladder to 60 s (D3b). A 30-day P2 ledger is trimmed to the last 7 days with the same next decision, also when its last unlatch is stamped before the `auth_fail` it clears (the clock-behind ledger: the unlatch is kept, and the camera is not latched again), and a pinned old unlatch does not make the gate rewrite the ledger at every login (D15). At the default ceiling the 61st login in an hour is refused; at a ceiling of 3 the 4th is. Video logins stay 60 s apart from the earlier login. E2 latches at once at the default ceiling. The rewritten row tests and the ladder test pass | agent |
| S2 | Agent: the configure hook test accepts 1-60 and unset for `ezviz.logins-per-hour`, and refuses `0`, `61`, `-1`, `1.5`, `010` and `abc` (the `snap set` fails). After a set, `limits.json` holds the value at mode 0600, written after the unlatch step, in a directory the hook created when it was missing. The hook does not restart go2rtc for this key. The loader gives 60 for a missing file, and 3 plus `limits_invalid` for each invalid shape (`true`, 0, 61, a string, an extra key, not JSON). A lowered ceiling counts the attempts already in the window. A latch file stays when the row is gone | agent |
| S3 | Agent: the helper-level suites (`tests/ezviz`, `serve-ezviz.test.sh`, `tests/hub/ezviz-ledger.test.sh`, `tests/configure-ezviz.test.sh`) pass on the laptop and in CI on the PR's head. One helper test shows three P2 sessions in a row followed by an admitted fourth (no latch), and one shows a ceiling-3 limits file honoured. The probe writes its ceiling-3 file (D12). The `budget_wait` refusal still meets W-23 N5's bound. `frozen_d495a0c` is unchanged | agent |
| S4 | Agent: `ezviz-ledger.sh`, against a fixture answer, prints the `limits` line for each of file, default and invalid; exits 1 only above the ceiling in effect; and prints `latched=0` for the n6 and op ledgers and `latched=1` for an `auth_fail` | agent |
| S5 | Agent: the hub deploy, on his go after 10 Dec 03:37 CET, with the AM-821 post first. Afterwards: `snap get frigate ezviz` shows the key unset; `ezviz-ledger.sh` shows `limits logins_per_hour=60 source=file`; `frigate.ezviz-check` is `ok` for cam1, and for cam2 after the unlatch he decides on; each ledger shows at most 1 new `login_ok` from the restart | agent (on his go) |
| S6 | Agent: 24 h after S5, `ezviz-ledger.sh --since <S5 time>` per camera, with the numbers from its line *(rev 6, F1)*: `max_attempts_any_60min`; `attempts_since` and `login_ok_since`; `published`; the `ends=` counts of `start_timeout`, `net_fail` and `auth_fail`; and `latched`. Any `auth_fail` in `ends=` that was not there at S5, or `latched=1`, is reported. *(A2 F4)* A `max_attempts_any_60min` above 6 with `published` > 0 is reported as churn outside the ladder. Any warning sign from §7 is reported to him with rollback 1 as the proposal | agent |
| S7 | Him: the day after the deploy, open Frigate's live view of the porch camera. It shows live video, and you have not had to unlatch it since the unlatch that followed the deploy *(A2 F9)* | his eyes |

No agent opens a camera frame (W-23 §9.2), so S7 needs his eyes. Talk is W-26's to accept; W-33 has no talk step.

## 9. Out of scope, and follow-ups noticed

- Why cam2's logins took 5-17 s and then reached go2rtc's 30 s start timeout. A slow login uses up most of that budget
  before the first picture. Whether `STARTTIMEOUT_S` should grow is a separate question, for the measured timings on
  the card.
- The talk helper itself and its failure wait (W-26).
- Measuring the cameras' lockout limit.

## 10. What I could not verify

- §4's numbers come from a model of the sessions, run through the real `policy.decide` with the rev 3 rules patched
  in. They are not from the hub. The patched rules are the ones D2, D3 and D6 state, in the plan's words to come.
- That snapd runs the configure hook on `snap revert`. D8 does not depend on it: the file lives in `$SNAP_COMMON`,
  and an older revision ignores it.
- The gate's 150 ms bound with the extra file read is to be measured (S3), not assumed.
- D4's reading of the brief ("60 s after any session end" read as today's 60 s from the earlier login, with the
  failure path already waiting from the end) was confirmed by the reviewer (A5); the controller has not ruled on it.
- D15's checks ran through the real `Ledger.trim` on a ledger file, with its keep line replaced by revision 6's rule
  *(rev 6, F1: re-run; revision 5's rule before it)*, and through `policy.decide` with rev 4's rules patched in, not
  through `gate.admit` *(rev 5, R1)*. The trigger count
  (2,122 against 425 rewrites) is from a loop that applies the rule as a filter, not from the gate. The plan's tests
  run the real gate.
- That the hub's clock can be stamped back by days, as the clock-behind ledger assumes. W-23 N9 records a clock
  behind at boot as an open risk; how far behind is not measured. The rule holds for any offset.
