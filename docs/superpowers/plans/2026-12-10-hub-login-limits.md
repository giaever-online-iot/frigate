# W-33 Hub Login Limits Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The EZVIZ helper limits only what can hurt. A wrong password latches a camera at once. Logins that bring no
video never latch: they climb a 60 s / 5 min / 15 min ladder, and the 15-min rung repeats. Any session that published
resets the ladder. The hourly cap of 3 becomes a ceiling of 60, set by `snap set frigate ezviz.logins-per-hour=<1-60>`.
The ledger trim keeps the last 7 days and always keeps the last unlatch.

**Architecture:** The rules stay in the pure function `policy.decide`, which gains a required keyword `limits`. A new
stdlib module, `ezviz_source/limits.py`, reads and writes `$SNAP_COMMON/ezviz/limits.json`. The configure hook
validates the setting and writes the file after the unlatch step. Every caller of `decide` passes what the module loads:
the gate, `check`, `unlatch`, `ezviz-ledger.sh` and `probe-run.sh`. `Ledger.trim` loses `keep_from`. It keeps the
last 7 days by `t`, plus the last `unlatch` by position. The gate's trim trigger skips that unlatch.

**Tech Stack:** Python 3.12 stdlib (the helper; the hub runs the snap's `python3.12`), POSIX sh (the configure
hook), bash (the hub and probe tools), `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-09-hub-login-limits-design.md`, revision 6 (`9daf7f4`), approved by him on
10 Dec. Read it with this plan: every task names the D-numbers it builds, and the spec gives each one's reason.
**Source read at:** `origin/main` `05323ac`. Line numbers below are from that commit.

## Global Constraints

- The helper code under `spike/ezviz/ezviz_source/` imports the **stdlib only** before the decision (W-23 spec 4.1;
  `test_gate.py` checks this with `-X importtime`). `limits.py` imports only `dataclasses`, `json`, `os`, `re`, `sys`,
  `pathlib` and `ezviz_source` modules.
- `limits.json` schema: exactly `{"logins_per_hour": N}`, N a JSON integer from 1 to 60. JSON `true` is refused. A
  missing file means `60` (`source=default`). Any other shape means `3` (`source=invalid`), and the gate prints the
  fixed line `ezviz-source <name>: limits_invalid`.
- The writer writes `json.dumps({"logins_per_hour": N}) + "\n"`, that is `{"logins_per_hour": 60}` plus a newline,
  at mode 0600 in a 0700 directory, through a temporary file that is fsynced and renamed into place.
- Hook range: digits only, no leading zero, from 1 to 60. Refused (the hook `fail`s): `0`, `61`, `-1`, `1.5`, `010`
  and `abc`. The message is `configure: ezviz.logins-per-hour must be an integer 1-60`.
- `policy.decide(records, now, *, latch_file, limits)`: `limits` is keyword-only and has **no default**.
- `CAP_ATTEMPTS` and `LATCH_ROW` are removed from `constants.py`. Nothing may read them afterwards.
- `SPACING_S = 60`, `WINDOW_S = 3600`, `LADDER_S = (60, 300, 900)`, `LADDER_RESET_IDLE_S = 3600`, `FIXED_WAIT_S = 60`
  and `TRIM_KEEP_S = 7 * 86400` keep their values. `LADDER_RESET_PUBLISHED_S` stays in `constants.py` unused (spec
  §3: "no longer used"; the spec does not remove it).
- `tests/ezviz/frozen_d495a0c/` is **not edited** (pinned by hash in `test_helper_w27.py:27-31`).
- The W-23 and W-27 specs and plans are not edited (D13).
- Public repo: no host names, addresses, serials, logins or credentials in code, tests, docs or commit messages.
- Heavy suites run under `flock -w 3600 /tmp/claude-1000/chim-suites.lock`: the whole `tests/ezviz` unittest
  discover, `serve-ezviz.test.sh`, `probe-run.test.sh`, and `tests/ezviz/test_helper_*.py` when run as a group.
- No hub, no camera, no push and no deploy in Tasks 0-10. Tasks 11-13 say which of their steps need his go.

## Review Focus

These are inputs the spec implies but its listed tests do not exercise. Each one gets a test in the task named.
1. **A `limits.json` that cannot be read as a file** (a directory, mode 000, a dangling symlink). The loader returns
   `invalid` (3), and the gate admits or refuses by that ceiling. It never raises, and never refuses as `internal`.
   *(Task 1, `test_unreadable_or_odd_path_is_invalid`; Task 7, `test_limits_dir_is_invalid_not_internal`.)*
2. **`snap unset` after a set.** The hook writes the value in effect, so the file returns to 60. A stale 5 must not
   survive. *(Task 8, case `unset-after-set`.)*
3. **A stale `limits.json.tmp` left by a crashed writer.** It may have another mode. The next write still gives a
   0600 file with the new value, and the loader never reads the tmp file. *(Task 1,
   `test_write_replaces_stale_tmp_at_0600`.)*
4. **The `ezviz.logins-per-hour` key inside `snapctl get -d ezviz`.** `unlatch` must skip it silently: it is not a
   camera (D7's reason for the hyphen). *(Task 8, case `u3`.)*
5. **A number too big for `[`** (`99999999999999999999`). dash's `[` fails with "Illegal number". The hook must
   refuse it through `fail`, not abort without the message. *(Task 8, case `big`.)*

---

## Files

| File | Change | Tasks |
|---|---|---|
| `spike/ezviz/ezviz_source/limits.py` | **new**: `Limits`, `DEFAULT`, `INVALID`, `parse`, `load`, `write`, `main` | 1 |
| `spike/ezviz/ezviz_source/constants.py` | `+DEFAULT_LOGINS_PER_HOUR = 60`, `+MAX_LOGINS_PER_HOUR = 60`, `+W23_LOGINS_PER_HOUR = 3`; `-CAP_ATTEMPTS` (Task 3), `-LATCH_ROW` (Task 5) | 1, 3, 5 |
| `spike/ezviz/ezviz_source/paths.py` | `+limits_file()` | 1 |
| `spike/ezviz/ezviz_source/policy.py` | ladder (D3, D3b), `limits` keyword and ceiling (D6, D8), no row (D2) | 3, 4, 5 |
| `spike/ezviz/ezviz_source/ledger.py` | `+last_unlatch_index()`, `Ledger.trim(now)` (D15) | 6 |
| `spike/ezviz/ezviz_source/gate.py` | loads limits, passes them, `Admitted.ceiling`, `say(..., ceiling=)`, `limits_invalid`, trim call and trigger, `-_row_start` | 3, 6, 7 |
| `spike/ezviz/ezviz_source/main.py:189` | passes `ceiling=adm.ceiling` | 7 |
| `spike/ezviz/ezviz_source/check.py:34`, `unlatch.py:52` | pass `limits=limits.load()` | 3 |
| `snap/hooks/configure` | validates `ezviz.logins-per-hour`; writes the file after the unlatch | 8 |
| `tests/hub/ezviz-ledger.sh` | `== limits` section, `limits` line, exit at the ceiling in effect | 3 (interim), 9 |
| `tests/ezviz/probe.py`, `tests/ezviz/probe-run.sh` | the probe writes ceiling 3; `--status` passes the loaded limits | 2, 3 |
| `tests/ezviz/test_limits.py` | **new** | 1 |
| `tests/ezviz/test_policy.py`, `test_runtime.py`, `test_ledger.py`, `test_gate.py`, `test_unlatch.py`, `test_check.py`, `test_helper_s1.py`, `test_helper_s14.py`, `test_helper_s15.py`, `test_probe.py` | as each task says | 1-9 |
| `tests/configure-ezviz.test.sh`, `tests/hub/ezviz-ledger.test.sh`, `tests/ezviz/probe-run.test.sh`, `tests/ezviz/serve-ezviz.test.sh` | as each task says | 2, 3, 5, 8, 9 |
| `docs/w23-findings.md` | `:125` reworded; the Part B runbook gains the setting and the rollback | 10 |

**Two test files the spec's §3 does not list, which D2 still breaks** (found while writing this plan; both are
rewritten in Task 5 under D11's rule "the tests that assert the latch row are rewritten"):
- `tests/ezviz/test_gate.py:126-145`: `test_row_full_writes_latch_file_and_record_once` and
  `test_latch_write_failure_is_ledger_io` seed three P2 ends to make the gate latch.
- `tests/ezviz/probe-run.test.sh:157-160` (`t4`): "3 P2 ends, no latch file: latched=1".

## Decision and acceptance map

| Spec | Task(s) | | Step | Task(s) |
|---|---|---|---|---|
| D1 auth_fail latches at once | 5 | | S1 policy tests + mutations | 3, 4, 5, 6, 11 |
| D2 no latch row | 5 | | S2 hook, loader, D9, latch file | 1, 3, 5, 8, 11 |
| D3 15-min rung repeats | 4 | | S3 helper-level suites, probe, N5, frozen | 2, 3, 5, 7, 11 |
| D3b published resets the ladder | 4 | | S4 `ezviz-ledger.sh` | 9, 11 |
| D4 video spacing 60 s from the earlier login | 3 (kept; its tests stay) | | S5 deploy, on his go | 12 |
| D5 talk rules | none: W-26 builds talk. W-33 changes no talk code, and the plan adds none (spec D5: "W-33 builds no talk code") | | S6 24 h read | 13 |
| D6 ceiling 60, rolling hour | 3 | | S7 his eyes | his (after 12) |
| D7 the setting, 1-60 | 1 (range), 8 | | | |
| D8 one source: hook writes, one loader | 1, 3, 7, 8 | | | |
| D9 effect at the next decision | 3, 5 | | | |
| D10 tools show the rules in effect | 7, 9 | | | |
| D11 tests | 1-9 | | | |
| D12 probe ceiling 3 | 2 | | | |
| D13 documents | 10 | | | |
| D14 deploy on his go | 12 | | | |
| D15 trim: 7 days + the last unlatch | 6 | | | |

## Conventions for every task

- Work in the build worktree from Task 0. `PY` is the helper venv's python: `PY=$(bash tests/ezviz/venv.sh)`.
- One test module: `"$PY" -m unittest discover -s tests/ezviz -p 'test_policy.py' -v` (add `-k <name>` for one test).
- **Mutations.** Mutate only after the task's commit. Apply the edit the step names, run the named test and see it
  **fail**, then `git checkout -- <file>` and see it pass again. Put any script you need in the session scratchpad,
  never in the repo. Record each mutation's red line in the task's report.
- Policy tests use `test_policy.py`'s helpers (`R`, `P1`, `P2`, `P3`, `T0`). Task 3 extends `at()` to
  `at(recs, t, latch_file=False, ceiling=C.DEFAULT_LOGINS_PER_HOUR)`, which passes
  `limits=Limits(ceiling, "file")`.

---

### Task 0: Build worktree and baseline

**Files:** none changed.

- [ ] **Step 1: Make the worktree** from the main checkout. The build branch starts at the plan's commit on
  `spec/w33-login-limits`, so the spec and the plan travel with the PR.

```bash
cd "$(git rev-parse --path-format=absolute --git-common-dir)/.."     # the main checkout, from any worktree
git fetch origin
git worktree add -b feat/w33-login-limits .worktrees/w33-build spec/w33-login-limits
cd .worktrees/w33-build
git merge-base --is-ancestor origin/main HEAD && echo "on main 05323ac or later"
```

Expected: `on main 05323ac or later`. If `origin/main` has moved past `05323ac`, merge it in now and re-read the
line numbers this plan cites.

- [ ] **Step 2: Baseline the suites** (heavy: under the lock):

```bash
PY=$(bash tests/ezviz/venv.sh)
flock -w 3600 /tmp/claude-1000/chim-suites.lock "$PY" -m unittest discover -s tests/ezviz -p 'test_*.py' 2>&1 | tail -n 3
bash tests/configure-ezviz.test.sh | tail -n 1
bash tests/hub/ezviz-ledger.test.sh | tail -n 1
PATH="/snap/bin:$PATH" flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/ezviz/probe-run.test.sh | tail -n 1
```

Expected: unittest `OK`, then `configure-ezviz.test: all ok`, `ezviz-ledger.test: all ok` and `probe-run.test: all
ok` (or that script's own all-ok line). Record the `Ran N tests` count. `probe-run.test.sh` needs `yq`, which is
only in `/snap/bin`. `serve-ezviz.test.sh` is baselined in Task 3, where it changes.

---

### Task 1: The limits module (D7 range, D8 loader and writer)

**Files:**
- Create: `spike/ezviz/ezviz_source/limits.py`
- Modify: `spike/ezviz/ezviz_source/constants.py` (after `:15`), `spike/ezviz/ezviz_source/paths.py`
- Test: `tests/ezviz/test_limits.py` (new), `tests/ezviz/test_runtime.py:28-30,49-53`

**Interfaces:**
- Produces:
  - `constants.DEFAULT_LOGINS_PER_HOUR = 60`, `constants.MAX_LOGINS_PER_HOUR = 60`, `constants.W23_LOGINS_PER_HOUR = 3`.
  - `paths.limits_file() -> Path`, which is `$SNAP_COMMON/ezviz/limits.json` and raises `KeyError` when the variable is
    unset, as the other functions in `paths.py` do.
  - `limits.Limits`: `@dataclass(frozen=True)` with `logins_per_hour: int` and `source: str` (`"file"`, `"default"`
    or `"invalid"`).
  - `limits.DEFAULT = Limits(60, "default")` and `limits.INVALID = Limits(3, "invalid")`, both built from the
    constants.
  - `limits.parse(data: bytes) -> Limits`: `Limits(n, "file")` or `INVALID`.
  - `limits.load(path: Path | None = None) -> Limits`. The path defaults to `paths.limits_file()`.
    `FileNotFoundError` gives `DEFAULT`. Any other `OSError` gives `INVALID`. Otherwise `parse(bytes)`.
  - `limits.write(value: int, path: Path | None = None) -> None`. It raises `ValueError` when the value is outside
    1..`MAX_LOGINS_PER_HOUR` or is a `bool`, and `OSError` on an I/O failure.
  - `limits.main(argv: list) -> int`, the command line `python3.12 -I -B -m ezviz_source.limits write [N]`. Without N
    it writes `DEFAULT_LOGINS_PER_HOUR`. It returns 0 when written. A bad argument prints
    `usage: ezviz_source.limits write [1-60]` and returns 2. An `OSError` prints
    `configure: ezviz limits write failed (<ExceptionClassName>)` and returns 1. It calls `os.umask(0o077)` first.

- [ ] **Step 1: Write the failing tests** in `tests/ezviz/test_limits.py` (use `fixtures.tmpdir(self)` for a
  directory):

```python
class TestParse(unittest.TestCase):
    def test_valid(self):
        for n in (1, 3, 60):
            self.assertEqual(limits.parse(json.dumps({"logins_per_hour": n}).encode()), limits.Limits(n, "file"))

    def test_each_invalid_shape_is_3_invalid(self):            # D8, S2: true, 0, 61, a string, an extra key, not JSON
        for data in (b'{"logins_per_hour": true}', b'{"logins_per_hour": 0}', b'{"logins_per_hour": 61}',
                     b'{"logins_per_hour": "60"}', b'{"logins_per_hour": 60, "x": 1}', b'not json', b'',
                     b'{"logins_per_hour": 60.0}', b'[60]', b'{"logins_per_hour": -1}'):
            self.assertEqual(limits.parse(data), limits.Limits(3, "invalid"), data)


class TestLoad(unittest.TestCase):
    def test_missing_file_is_60_default(self):
        self.assertEqual(limits.load(tmpdir(self) / "limits.json"), limits.Limits(60, "default"))

    def test_file_is_read(self):
        p = tmpdir(self) / "limits.json"; p.write_text('{"logins_per_hour": 7}\n')
        self.assertEqual(limits.load(p), limits.Limits(7, "file"))

    def test_unreadable_or_odd_path_is_invalid(self):         # Review Focus 1
        d = tmpdir(self)
        (d / "dir.json").mkdir()
        self.assertEqual(limits.load(d / "dir.json").source, "invalid")
        os.symlink(d / "nowhere", d / "dangling.json")
        self.assertEqual(limits.load(d / "dangling.json").source, "invalid")   # not "default": a link is there
        if os.geteuid() != 0:
            p = d / "m000.json"; p.write_text('{"logins_per_hour": 60}'); p.chmod(0)
            self.assertEqual(limits.load(p).source, "invalid")

    def test_default_path_is_snap_common(self):
        with mock.patch.dict(os.environ, {"SNAP_COMMON": "/c"}):
            self.assertEqual(str(paths.limits_file()), "/c/ezviz/limits.json")


class TestWrite(unittest.TestCase):
    def test_write_then_load_roundtrip_0600_in_0700_dir(self):    # D8, S2
        root = tmpdir(self); p = root / "ezviz" / "limits.json"     # the directory does not exist yet
        limits.write(5, p)
        self.assertEqual(p.read_text(), '{"logins_per_hour": 5}\n')
        self.assertEqual((p.stat().st_mode & 0o777, p.parent.stat().st_mode & 0o777), (0o600, 0o700))
        self.assertEqual(limits.load(p), limits.Limits(5, "file"))

    def test_write_refuses_out_of_range_and_bool(self):
        for v in (0, 61, True, -1):
            with self.assertRaises(ValueError):
                limits.write(v, tmpdir(self) / "limits.json")

    def test_write_replaces_stale_tmp_at_0600(self):               # Review Focus 3
        d = tmpdir(self); p = d / "limits.json"
        (d / "limits.json.tmp").write_text("garbage"); (d / "limits.json.tmp").chmod(0o644)
        limits.write(9, p)
        self.assertEqual((p.read_text(), p.stat().st_mode & 0o777), ('{"logins_per_hour": 9}\n', 0o600))
        self.assertFalse((d / "limits.json.tmp").exists())

    def test_write_fsyncs_file_and_dir_then_renames(self):
        p = tmpdir(self) / "limits.json"
        with mock.patch.object(limits.os, "fsync", wraps=os.fsync) as fs, \
             mock.patch.object(limits.os, "replace", wraps=os.replace) as rp:
            limits.write(60, p)
        self.assertEqual((fs.call_count, rp.call_count), (2, 1))


class TestMain(unittest.TestCase):
    def run_main(self, args, common):
        return subprocess.run([sys.executable, "-m", "ezviz_source.limits", *args], capture_output=True, text=True,
                              env=_path.child_env(SNAP_COMMON=str(common)))

    def test_cli_write_default_and_value(self):
        c = tmpdir(self)
        self.assertEqual(self.run_main(["write"], c).returncode, 0)
        self.assertEqual((c / "ezviz/limits.json").read_text(), '{"logins_per_hour": 60}\n')
        self.assertEqual(self.run_main(["write", "12"], c).returncode, 0)
        self.assertEqual((c / "ezviz/limits.json").read_text(), '{"logins_per_hour": 12}\n')

    def test_cli_bad_argument_is_2_and_writes_nothing(self):
        c = tmpdir(self)
        for a in (["write", "0"], ["write", "010"], ["write", "x"], ["write", "1", "2"], []):
            p = self.run_main(a, c)
            self.assertEqual((p.returncode, p.stderr.strip()), (2, "usage: ezviz_source.limits write [1-60]"), a)
        self.assertFalse((c / "ezviz/limits.json").exists())

    def test_cli_io_failure_is_1_one_line(self):
        c = tmpdir(self); (c / "ezviz").write_text("a file where the directory should be")
        p = self.run_main(["write", "5"], c)
        self.assertEqual(p.returncode, 1)
        self.assertRegex(p.stderr.strip(), r"^configure: ezviz limits write failed \(\w+\)$")
```

In `test_runtime.py`, add `test_limits_constants`:
`self.assertEqual((C.DEFAULT_LOGINS_PER_HOUR, C.MAX_LOGINS_PER_HOUR, C.W23_LOGINS_PER_HOUR), (60, 60, 3))`. Leave
`test_budget_constants` as it is: Tasks 3 and 5 change it. Add `paths.limits_file()` to `test_paths_from_env`:
`"/c/ezviz/limits.json"`.

- [ ] **Step 2: Run the tests and see them fail.**
  Run: `"$PY" -m unittest discover -s tests/ezviz -p 'test_limits.py' -v`
  Expected: `ModuleNotFoundError: No module named 'ezviz_source.limits'`. `test_runtime` fails on the missing
  constants.

- [ ] **Step 3: Implement.** Add the constants after `LATCH_ROW` in `constants.py`, each with a comment naming
  W-33 D6/D7/D8. Add `limits_file()` to `paths.py`. Write `limits.py`:
  - `parse`: `json.loads`. Valid means a `dict` with exactly the keys `{"logins_per_hour"}`, a value of type
    `int` and not `bool`, and 1 ≤ value ≤ `MAX_LOGINS_PER_HOUR`. Anything else, `ValueError` and
    `UnicodeDecodeError` included, gives `INVALID`.
  - `load`: `os.open(path, O_RDONLY | O_NOFOLLOW | O_CLOEXEC)`, read it, and parse, with the open **and** the read
    inside one `try` (a directory opens fine and fails at the read with `IsADirectoryError`).
  - `write`: unlink a stale `<name>.tmp` (ignore `FileNotFoundError`). Then `mkdir(mode=0o700, parents=True,
    exist_ok=True)` the parent. Then `os.open(tmp, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, 0o600)`,
    write, fsync, `os.replace`, and fsync the directory (reuse `ledger._fsync_dir`).
  - `main`: the argument must match `[1-9][0-9]*` and be ≤ 60, else usage and 2.

- [ ] **Step 4: Run the tests and see them pass.**
  Run: `"$PY" -m unittest discover -s tests/ezviz -p 'test_limits.py' -v && "$PY" -m unittest discover -s tests/ezviz -p 'test_runtime.py' -v`
  Expected: `OK` for both.

- [ ] **Step 5: Commit.**

```bash
git add spike/ezviz/ezviz_source/limits.py spike/ezviz/ezviz_source/constants.py spike/ezviz/ezviz_source/paths.py tests/ezviz/test_limits.py tests/ezviz/test_runtime.py
git commit -m "feat(ezviz): limits.json loader and writer, the hourly ceiling's one source (W-33 D7, D8)"
```

- [ ] **Step 6: Mutations** (D11: "the `invalid` case falling back to 60", "the loader ignoring the file"):
  - In `parse`, return `DEFAULT` where it returns `INVALID` → `test_each_invalid_shape_is_3_invalid` red.
  - In `load`, return `DEFAULT` before reading → `test_file_is_read` red.
  - In `parse`, drop the `bool` check → `test_each_invalid_shape_is_3_invalid` red on `true`.

---

### Task 2: The laptop probe keeps a ceiling of 3 (D12)

**Files:**
- Modify: `tests/ezviz/probe.py:12-23` (the docstring's budget sentence) and `main()` inside its `try:` (`:216`)
- Test: `tests/ezviz/test_probe.py` (a new test)

This task comes before the ceiling (Task 3) on purpose (plan review F3). `test_probe.py::test_probe_respects_budget`
seeds three P1 sessions inside the hour and expects the probe refused. Once Task 3 sets the default to 60, only the
probe's own ceiling-3 file keeps that true. It needs only Task 1's `limits.write`.

**Interfaces:**
- Consumes: `limits.write`, `paths.limits_file()`, `C.W23_LOGINS_PER_HOUR`.
- Produces: `probe.py`, in **both** modes, writes `{"logins_per_hour": 3}` to `<state-dir>/ezviz/limits.json`. The
  write is the first statement inside `main()`'s `try:`, after the environment lines (C18: no `ezviz_source` import
  before them) and before `_run_helper` or `_run`, so before any gate. An `OSError` prints
  `probe <name>: limits_write_failed` and returns 75. Being inside the `try:`, that return still runs the `finally`
  that removes `work` (plan review N2). This is the one writer for the probe: `probe-run.sh` runs every probe
  through `probe.py`, and `--status` must create nothing (`probe-run.test.sh`: "status creates nothing").

- [ ] **Step 1: Write the failing tests** in `test_probe.py`:

```python
def test_probe_writes_ceiling_3_and_its_gate_honours_it(self):     # D12, S3
    ff = real_ffmpeg()
    self.start_fake(ff)
    for _ in range(3):
        self.assertEqual(self.probe(ff, "0.2").returncode, 0)
        fixtures.shift_ledger(self.tmp, 120)                         # past the 60 s spacing, still in the hour
    lf = self.tmp / "common/ezviz/limits.json"
    self.assertEqual((lf.read_text(), lf.stat().st_mode & 0o777), ('{"logins_per_hour": 3}\n', 0o600))
    p = self.probe(ff, "0.2")                                        # the 4th inside the hour
    self.assertEqual(p.returncode, 75, p.stdout + p.stderr)
    self.assertIn("budget_wait", p.stdout + p.stderr)
```

- [ ] **Step 2: Run and see it fail.**
  Run: `"$PY" -m unittest discover -s tests/ezviz -p 'test_probe.py' -k ceiling_3 -v` (under the lock: real
  ffmpeg)
  Expected: an ERROR, `FileNotFoundError` on `limits.json`. The 4th probe is already refused here, by origin/main's
  cap of 3. From Task 3 on, only the file keeps it refused.

- [ ] **Step 3: Implement** the Interfaces above. In the docstring, "the D4 budget (3 attempts per 3600 s, 60 s
  apart, the latch)" becomes "the helper's budget at a ceiling of 3 (W-33 D12: the probe writes its own limits.json),
  60 s apart, the auth latch".

- [ ] **Step 4: Run and see them pass.**
  Run: `test_probe.py` (under the lock), then
  `PATH="/snap/bin:$PATH" flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/ezviz/probe-run.test.sh`.
  Expected: `OK` (with `test_probe_respects_budget`) and all ok (`t2`, "status creates nothing", still passes).

- [ ] **Step 5: Commit.**

```bash
git add tests/ezviz/probe.py tests/ezviz/test_probe.py
git commit -m "test(ezviz): the laptop probe writes a ceiling-3 limits.json before its gate (W-33 D12)"
```

- [ ] **Step 6: Mutation.** Remove the write in `probe.py` → `test_probe_writes_ceiling_3_and_its_gate_honours_it`
  red. Run this one again after Task 3, where `test_probe_respects_budget` goes red with it (the probe logs in at
  60).

---

### Task 3: The ceiling (D6), the `limits` argument (D8) and lowering (D9)

**Files:**
- Modify: `policy.py:65,112-113,119`, `constants.py:8` (remove `CAP_ATTEMPTS`), `gate.py:36,83`, `check.py:34`,
  `unlatch.py:52`, `tests/ezviz/probe-run.sh:36,44`, `tests/hub/ezviz-ledger.sh:39,71` (interim, see Step 3)
- Test: `test_policy.py`, `test_runtime.py:28-30`, `test_unlatch.py:65,81`, `test_gate.py:219`,
  `test_helper_s1.py:67,178`, `test_helper_s14.py:56-57,70,83,85`, `test_helper_s15.py:54,56,58`,
  `test_probe.py:175`, `tests/ezviz/serve-ezviz.test.sh:21-22,400,455,474`

**Interfaces:**
- Consumes: `limits.Limits`, `limits.load()` and `limits.DEFAULT` (Task 1).
- Produces: `policy.decide(records: list, now: float, *, latch_file: bool, limits: limits.Limits) -> Decision`.
  The window check uses `n = limits.logins_per_hour`: `cap = attempts[-n] + C.WINDOW_S if len(window) >= n else
  0.0`. The rung-4 rule at `:112-113` reads the same `n` until Task 4 removes it. `gate.say` keeps its signature
  in this task (Task 7 finishes D10).

- [ ] **Step 1: Write the failing tests** in `test_policy.py`. Extend `at()` as in "Conventions". Pass
  `ceiling=3` in the tests that rest on the cap: `test_fourth_attempt_in_60_min_refused`,
  `test_ladder_climbs_60_300_900_then_window`, `test_unlatch_resets_row_and_ladder_not_cap`,
  `test_unlatch_resets_ladder_for_a_rung_after_it`, `test_unlatch_resets_ladder_when_cap_does_not_bind` and
  `test_three_stalls_in_an_hour_hold_the_cap_as_before`. Checked against a scratch copy: with the ceiling patched in
  at the default 60, exactly the first four fail, and all 34 pass at 3. The last two pass either way and get the 3
  for their meaning. New tests:

```python
def test_default_ceiling_60th_allowed_61st_refused(self):            # D6, S1
    recs = []
    for i in range(59):
        recs += P3(i * 30, "stop", 20)                               # 30 s apart: only a ledger, not video's pace
    d = at(recs, 1800)
    self.assertEqual((d.allow, d.attempts_in_window), (True, 59))
    recs += P3(59 * 30, "stop", 20)
    d = at(recs, 1830)                                               # the spacing allows 1830
    self.assertEqual((d.allow, d.cls, d.next_allowed, d.attempts_in_window), (False, "budget_wait", T0 + 3600, 60))

def test_ceiling_3_fourth_refused_default_allows(self):             # D6, S1
    recs = P3(0, "stop", 60) + P3(70, "stop", 60) + P3(140, "stop", 60)
    self.assertEqual(at(recs, 300, ceiling=3).next_allowed, T0 + 3600)
    self.assertTrue(at(recs, 300).allow)

def test_lowering_counts_attempts_already_in_window(self):          # D9, S2
    recs = []
    for i in range(5):
        recs += P3(i * 120, "stop", 20)
    self.assertTrue(at(recs, 600).allow)
    self.assertEqual(at(recs, 600, ceiling=3).next_allowed, T0 + 240 + 3600)

def test_limits_is_required(self):                                  # D8 (A2 F8): no silent default
    with self.assertRaises(TypeError):
        decide([], T0, latch_file=False)
```

`test_spacing_counts_from_the_latest_attempt` and `test_attempt_within_60_s_refused` (D4) stay as they are, at the
default ceiling.

In `probe-run.test.sh`, add `t6`: the `t1` state plus `$S/../limits.json` containing `true`. `--status` exits 0 and
prints exactly two lines (`--status` passes the loaded limits, and an invalid file does not break it).

- [ ] **Step 2: Run and see them fail.**
  Run: `"$PY" -m unittest discover -s tests/ezviz -p 'test_policy.py' -v`
  Expected: errors with `TypeError: decide() got an unexpected keyword argument 'limits'`.

- [ ] **Step 3: Implement.**
  - `policy.decide` gains `limits` (no default) and uses `n` in the window check and, for now, in the rung-4 rule.
    Remove `CAP_ATTEMPTS` from `constants.py`. Until Task 4, a 4th rung at the default ceiling waits only the
    spacing: Task 4's tests show it (`1323` where `2164` is wanted). Nothing ships between the two tasks.
  - In `test_runtime.py:30`, pin `(C.WINDOW_S, C.SPACING_S, C.LADDER_S, C.LATCH_ROW) == (3600, 60, (60, 300, 900),
    3)` and add `self.assertFalse(hasattr(C, "CAP_ATTEMPTS"))`.
  - Callers:
    - `gate.admit` loads `lim = limits.load()` after the camera file and before `signals.hook("pause_gate")`, outside
      the ledger lock, and passes `limits=lim`. In `say`, `/{C.CAP_ATTEMPTS}` becomes
      `/{C.DEFAULT_LOGINS_PER_HOUR}` as a placeholder, which Task 7 replaces with the ceiling in effect.
    - `check.py` and `unlatch.py` pass `limits=limits.load()`.
    - `probe-run.sh --status`: import `limits` and pass `limits=limits.load(st.parent / "limits.json")`.
      `--status` must still create nothing.
    - `ezviz-ledger.sh` passes `limits=limits.DEFAULT` with the comment `# latched does not depend on the ceiling;
      Task 9 of W-33 replaces this with the hub's limits.json`.
  - Tests that call `decide` pass `limits=limits.DEFAULT`: `test_unlatch.py:65,81`, `test_gate.py:219`,
    `test_helper_s1.py:67,178`, `test_helper_s14.py:56-57,70,83,85`, `test_helper_s15.py:54,56,58` and
    `test_probe.py:175`. Their latch assertions stay until Task 5.
  - `serve-ezviz.test.sh`: add `ceiling3() { mkdir -p -m 700 "$1/common/ezviz"; printf '{"logins_per_hour":
    3}\n' > "$1/common/ezviz/limits.json"; chmod 600 "$1/common/ezviz/limits.json"; }`. Call `ceiling3 "$E"` right
    after `mkenv` in scenarios 6 (`:400`), 8b (`:455`) and 9 (`:474`). Header `:21-22`: "6, 8b and 9 write a
    ceiling-3 limits.json (W-33 D11) and seed the ledger with 3 finished (published, stop) sessions, so the ceiling
    holds the camera in budget_wait at go2rtc's start."

- [ ] **Step 4: Run and see them pass.**
  Run: `"$PY" -m unittest discover -s tests/ezviz -p 'test_policy.py' -v`, then the whole helper suite under the
  lock (Task 0's command), then `bash tests/hub/ezviz-ledger.test.sh` and
  `PATH="/snap/bin:$PATH" flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/ezviz/probe-run.test.sh`.
  Expected: `OK` and all ok. No latch assertion changed in this task, because the row still exists.
  `test_probe.py::test_probe_respects_budget` stays green only because Task 2's probe writes its ceiling-3 file. If it
  is red here, Task 2 is missing.

- [ ] **Step 5: Run `serve-ezviz.test.sh` and see 6, 8b and 9 pass** (heavy, needs the local amd64 snap file):
  Run: `flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/ezviz/serve-ezviz.test.sh 2>&1 | tail -n 40`
  Expected: every check `ok`, including `6 (G1)`, `8b (H1b)` and `9`. A `SKIP` (no local snap file) is not a pass:
  report it, and run it later on a machine that has the file.

- [ ] **Step 6: Commit.**

```bash
git add -A spike/ezviz tests/ezviz tests/hub/ezviz-ledger.sh   # tests/ezviz includes probe-run.sh and probe-run.test.sh
git commit -m "feat(ezviz): an hourly ceiling read from limits.json, default 60; decide() requires limits (W-33 D6, D8, D9)"
```

- [ ] **Step 7: Mutations.**
  - `n = 3` in `decide` (the ceiling back to 3) → `test_default_ceiling_60th_allowed_61st_refused` and
    `test_ceiling_3_fourth_refused_default_allows` red.
  - Drop `ceiling3 "$E"` from scenario 6 → check `6 (G1)` FAIL, because the start is no longer in `budget_wait`.
    Run it under the lock, and only this once.

---

### Task 4: The ladder: the 15-min rung repeats, and a published session resets it (D3, D3b)

**Files:**
- Modify: `spike/ezviz/ezviz_source/policy.py:98,110-113` and the module and `Decision` docstrings where they
  describe the ladder
- Test: `tests/ezviz/test_policy.py:57-59,114-119` and new tests

**Interfaces:**
- Consumes: `decide(..., limits=)` and `at(..., ceiling=)` (Task 3).
- Produces: the ladder that Task 5 and Task 6 assume. Every rung after the third waits `LADDER_S[-1]`, and any
  published session puts `k` back to 0 before its own end is counted.

- [ ] **Step 1: Write the failing tests** in `TestBudget` and `TestTEnd`:

```python
def test_ladder_climbs_60_300_900_then_repeats_900(self):        # D3 (A2 F1), replaces ..._then_window
    recs, got = [], []
    for t in (0, 61, 362, 3600):                                    # each attempt at its allowed time
        recs += [R(t, "attempt"), R(t + 1, "net_fail")]
        got.append(at(recs, t + 2, ceiling=3).next_allowed - T0)
    self.assertEqual(got, [61, 362, 3600, 4501])                    # the ceiling of 3 holds rung 3; rung 4 waits 900
    recs, got, t = [], [], 0.0                                      # at the default ceiling: the ladder alone
    for _ in range(6):
        recs += [R(t, "attempt"), R(t + 1, "net_fail")]
        t = at(recs, t + 2).next_allowed - T0
        got.append(t)
    self.assertEqual(got, [61, 362, 1263, 2164, 3065, 3966])        # S1: after the third rung, 900 s each time
```

Both lists, and every value below, come from a scratch copy of `05323ac` with the plan's rules patched in.

```python
def test_D3b_a_published_session_resets_the_ladder_to_60(self):     # D3b, S1
    recs = P1(0) + P1(61) + P1(362) + [R(1263, "attempt"), R(1265, "login_ok"), R(1270, "published"),
                                         R(1280, "session_end")]   # three rungs, then 10 s published, then a drop
    self.assertEqual(at(recs, 1281).next_allowed, T0 + 1340)        # 60 s after its end, not 900 s

def test_E6_published_resets_the_ladder(self):                      # replaces test_E6_published_resets_row
    recs = P2(0, "start_timeout") + P2(1000, "start_timeout") + P3(2000, "stop", 100) + P2(3000, "start_timeout")
    self.assertEqual((at(recs, 3010).cls, at(recs, 3010).next_allowed), ("budget_wait", T0 + 3069))
    self.assertEqual(at(recs, 9000).cls, "ok")                       # the old E6 assertion still holds
```

Rewrite `test_ladder_back_to_60_s_at_decision_time_after_idle_hour` (`:132-135`; plan review F1). Its third session
is a `P3` that published, and under D3b that resets the ladder, so the test would go red. It tests the idle reset at
decision time, so make the third session a rung that did not publish:

```python
def test_ladder_back_to_60_s_at_decision_time_after_idle_hour(self):
    recs = P1(0) + P1(61) + P2(362, "session_end", end_after=3138)   # k=3: wait until 3500 + 900
    self.assertEqual(at(recs, 3961).next_allowed, T0 + 4400)          # 3599 s since the last attempt
    self.assertTrue(at(recs, 3962).allow)                             # 3600 s: rung back to 60 s, long past
```

It passes before and after this task's change (a `P2` never resets the ladder). Kept unchanged, the `P3` version
fails after it with `1800003961.0 != 1800004400.0`.

- [ ] **Step 2: Run them and see them fail.**
  Run: `"$PY" -m unittest discover -s tests/ezviz -p 'test_policy.py' -k ladder -k D3b -k E6 -v`
  Expected: three FAILs. The ladder test's first list ends `3661` and its second is `[61, 362, 1263, 1323, 1383,
  1443]` (Task 3's interim rung-4 rule). D3b gives `1323`. E6 gives `3909`.

- [ ] **Step 3: Implement.**
  - `policy.py:98` becomes `if s["published"] is not None:`, which still sits before `_effect(s)`.
  - `:110-113` become `wait_end = e + C.LADDER_S[min(k, len(C.LADDER_S)) - 1]`.
  - Update the comments: the reset happens after **any** published session (D3b), and every rung after the third
    waits `LADDER_S[-1]` (D3).
  - `_effect` still raises `TypeError` on a session with `published` and no end (checked). So
    `test_helper_s1.py::test_internal_error_before_contact_is_one_fixed_line_and_75` keeps its control.

- [ ] **Step 4: Run the policy module and see it pass.**
  Run: `"$PY" -m unittest discover -s tests/ezviz -p 'test_policy.py' -v`
  Expected: `OK`. `test_ladder_resets_after_60_min_published` (published 3600 s) still passes: under D3b it resets
  too. The rewritten `test_ladder_back_to_60_s_at_decision_time_after_idle_hour` passes (4400, then allowed at 3962).

- [ ] **Step 5: Commit.**

```bash
git add spike/ezviz/ezviz_source/policy.py tests/ezviz/test_policy.py
git commit -m "feat(ezviz): the 15-min rung repeats; any published session resets the ladder (W-33 D3, D3b)"
```

- [ ] **Step 6: Mutations.**
  - Put the 3600 s condition back on `:98` → `test_D3b_...` red (`2180`), and `test_E6_...` red (`3909`).
  - Put the rung-4 window rule back (`elif len(attempts) >= n: wait_end = attempts[-n] + C.WINDOW_S`) →
    `test_ladder_..._repeats_900` red.

---

### Task 5: No latch row; a wrong password still latches (D2, D1)

**Files:**
- Modify: `policy.py:1-6,20,80-88`, `constants.py:15` (remove `LATCH_ROW`), comments in
  `tests/hub/ezviz-ledger.sh:7,10-11,71`
- Test: `test_policy.py`, `test_runtime.py`, `test_gate.py:126-145`, `test_unlatch.py:18-31,62-66`, `test_check.py`,
  `test_helper_s14.py:44-70`, `test_helper_s15.py:31-58,84-110`, `test_probe.py:164-177`,
  `tests/ezviz/probe-run.test.sh:157-160`, `tests/hub/ezviz-ledger.test.sh:50-53,58-59`

**Interfaces:**
- Produces: `latched = latch_file or auth`, where `auth` means an `auth_fail` end after the last `unlatch`.
  `Decision.latch_now` keeps its meaning. A ledger-only latch can now only come from an `auth_fail`.

- [ ] **Step 1: Write the failing tests and rewrites.** Policy (`test_policy.py`):

```python
def test_30_P2_ends_not_latched_next_900_after_last_end(self):     # D2, S1
    recs = []
    for i in range(30):
        recs += P2(i * 935, "start_timeout", end_after=35)           # D3's pace: end + 900
    last_end = 29 * 935 + 35
    d = at(recs, last_end + 1)
    self.assertEqual((d.cls, d.next_allowed, d.latch_now), ("budget_wait", T0 + last_end + 900, False))

def test_E2_after_30_published_sessions_latches_at_once_default_ceiling(self):   # D1, S1
    recs = []
    for i in range(30):
        recs += P3(i * 100, "stop", 20)
    d = at(recs + [R(3000, "attempt"), R(3001, "auth_fail")], 3100)
    self.assertEqual((d.cls, d.latch_now), ("latched", True))
```

Rewrites:
- `test_E7_E8_E9_E10_each_add_one` becomes `test_E7_E8_E9_E10_are_rungs_and_never_latch`. For each `ev`:
  `at(P2(0, ev) + P2(100, ev) + P2(500, ev), 600)` gives `("budget_wait", T0 + 1409)` as `(cls, next_allowed)`.
- `test_E11_open_P2_gets_unknown_end_and_adds_to_row` becomes `test_E11_open_P2_gets_unknown_end_as_a_rung`. Same
  ledger, at 14500: `(synthetic ev, cls, latch_now, next_allowed) == ("unknown_end", "budget_wait", False, T0 +
  14560)`.
- `test_J2_...latches` becomes `test_J2_start_timeout_net_fail_start_timeout_start_timeout_does_not_latch`:
  `cls == "ok"`.
- `test_unlatch_resets_row_and_ladder_not_cap` becomes `test_unlatch_resets_ladder_not_cap`. Same three P2 ends. At
  the default ceiling: without the unlatch, `("budget_wait", T0 + 2109)`; with `R(1300, "unlatch")` (no latch
  record), `allow` is True. At `ceiling=3` with the unlatch: `("budget_wait", T0 + 3600)`.
- `test_P1_net_fail_never_adds_to_latch_row` (K2) stays, renamed `test_P1_net_fail_never_latches`.
  `test_two_P2_ends_do_not_latch` stays.
- `TestWhy.test_p2_stall_adds_one_to_the_row` becomes `test_p2_stall_is_a_rung_and_does_not_latch`: `at(recs,
  1100)` gives `("budget_wait", T0 + 1909)`, and equality with `self.strip(recs)` still holds.
  `test_p3_stall_is_one_rung_and_resets_the_row` keeps its assertions. Its row comment becomes "(no row: W-33 D2)".
- `test_runtime.py`: pin `(C.WINDOW_S, C.SPACING_S, C.LADDER_S) == (3600, 60, (60, 300, 900))` and add
  `assertFalse(hasattr(C, "LATCH_ROW"))`.

Gate (`test_gate.py`):
- `test_row_full_writes_latch_file_and_record_once` becomes `test_auth_fail_writes_latch_file_and_record_once`. Seed
  `[rec(-30000, "attempt"), rec(-29999, "auth_fail")]`, with no latch record. After two `run_gate`, both rc 75, the
  latch file exists and there is one `latch` record.
- New `test_three_p2_ends_are_admitted_without_latch` (D2). Seed the old three P2 ends (`-30000`, `-20000`,
  `-10000`). Then `run_gate` gives `(0, "ADMITTED")`, no latch file, and no `latch` in the records.
- `test_latch_write_failure_is_ledger_io`: seed the `auth_fail` ledger instead of the row.

Unlatch (`test_unlatch.py`):
- `row_full()` becomes `auth_latched()`, which returns `[rec(-30000, "attempt"), rec(-29999, "auth_fail"),
  rec(-29999, "latch")]`.
- `test_ledger_only_latch_is_cleared` (N3) stays: the ledger-only latch is now the `auth_fail`.
- New `test_three_p2_ends_and_no_file_is_not_latched`: three P2 ends and no latch file print
  `configure: ezviz cam1 not latched`, and no `unlatch` record is appended.

Check (`test_check.py`, D10):
- New `test_three_p2_ends_are_ok`: the ledger holds three P2 ends ending 30000, 20000 and 10000 s ago, and there is
  no latch file. Expected: `(0, "ezviz-check cam1: ok", "")`.
- New `test_auth_fail_without_latch_file_is_latched`: expected `(1, "ezviz-check cam1: latched")`.
- New `test_latch_file_after_three_p2_ends_stays_latched` (S2, plan review N3; cam2's state on 9 Dec): three P2 ends,
  then a `latch` record, and the latch file present. Expected: `(1, "ezviz-check cam1: latched")`. It passes before
  and after this task: it pins that the file, not the row, holds the latch once the row is gone.

Helpers (S3):
- `test_helper_s15.py`: `latched_next` becomes `admitted_next(prev)`. It shifts the ledger 2 h, runs the next
  helper, and waits for `login_ok`. Then it asserts `connects >= 1`, no `latch` record and no latch file, and
  terminates the helper.
  - `test_J2_...` becomes `..._then_admitted`, and `test_K3_three_session_end_before_publish_latch` becomes
    `test_K3_three_session_end_before_publish_then_a_fourth_is_admitted`. Each ends in `admitted_next(h)`.
  - In `test_published_written_at_publish_point_and_resets_row`, which becomes
    `test_published_written_at_publish_point`, the two `decide` assertions become "not latched", and the
    "control: row 3" line goes: it tested the row.
- `test_helper_s14.py`:
  - `:56-58`: "ok", then "not latched" with the comment "(no row: W-33 D2)".
  - `:70`: `cls == "ok"` (`test_sigterm_P2_is_start_timeout_with_row` becomes `test_sigterm_P2_is_start_timeout`).
  - `two_p2_ends`' docstring drops "latch row".
- `test_probe.py:176`: the comment becomes "published makes a clean stop a P3 end (no rung); P2 ends no longer latch
  either (W-33 D2)". The assertion stays.

Shell tests:
- `probe-run.test.sh:157-160` (`t4`): `... latched=0`, with the comment "three P2 ends and no latch file are not a
  latch (W-33 D2)".
- `ezviz-ledger.test.sh`:
  - `n6`: `rc 0`, `latched=0`, and the check texts say D2.
  - `op`: `"0 1"` with `open=P2 latched=0`.

- [ ] **Step 2: Run and see them fail.**
  Run: `"$PY" -m unittest discover -s tests/ezviz -p 'test_policy.py' -v` and `bash tests/hub/ezviz-ledger.test.sh`
  Expected: the new and rewritten policy tests FAIL (`latched` where they want `budget_wait` or `ok`), and `n6` and
  `op` FAIL.

- [ ] **Step 3: Implement.** In `policy.py`:
  - Delete the row loop's counting (`:80-85` keeps only `auth`), and make `:88` `latched = latch_file or auth`.
  - In the docstrings, drop "latch row" and "a full row".
  - Remove `LATCH_ROW` from `constants.py`.
  - In `tests/hub/ezviz-ledger.sh`, change the comments at `:7` and `:10-11` from "the T-END latch row" to "auth_fail
    and the latch file (W-33 D2: no latch row)". At `:71`, drop "T-END latch row".

- [ ] **Step 4: Run everything this task touched, and see it pass.**
  Run: the helper suite under the lock (Task 0's command), `bash tests/hub/ezviz-ledger.test.sh`, and
  `PATH="/snap/bin:$PATH" flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/ezviz/probe-run.test.sh`.
  Expected: `OK` (including `test_probe.py::test_probe_respects_budget`, still held by the probe's ceiling 3), all
  ok, all ok.

- [ ] **Step 5: Commit.**

```bash
git add -A spike/ezviz tests/ezviz tests/hub
git commit -m "feat(ezviz): no latch row: logins without video climb the ladder and never latch; auth_fail still latches at once (W-33 D1, D2)"
```

- [ ] **Step 6: Mutations.**
  - Put the row back (`row >= 3` in `latched`, with the old counting) → `test_30_P2_ends_not_latched_...`,
    `test_three_p2_ends_are_admitted_without_latch`, `test_K3_..._admitted` and `n6` red.
  - Drop `auth` from `latched` → `test_E2_after_30_published_...`, `test_E2_auth_fail_latches` and
    `test_auth_fail_writes_latch_file_and_record_once` red.
  - Drop `latch_file` from `latched` (`latched = auth`) → `test_latch_file_after_three_p2_ends_stays_latched` red.

---

### Task 6: The ledger trim: the last 7 days, and always the last unlatch (D15)

**Files:**
- Modify: `ledger.py:158-160` (and a new module function), `gate.py:55-57,95-97`
- Test: `test_ledger.py:82-90,115` and a new `TestTrimD15` class; `test_gate.py` (trigger tests)

**Interfaces:**
- Produces:
  - `ledger.last_unlatch_index(recs: list) -> int`: the index of the last `unlatch` record, `-1` if there is none.
  - `Ledger.trim(self, now: float) -> None` keeps `r` when `r["t"] >= now - C.TRIM_KEEP_S` or its index is
    `last_unlatch_index(recs)`.
  - The gate's trigger reads the first record whose index is not `last_unlatch_index(recs)`, and trims when that
    record's `t < t - C.TRIM_KEEP_S - 3600`.
  - `gate._row_start` is deleted.

- [ ] **Step 1: Write the failing tests.** In `test_ledger.py`:
  - `test_trim_keeps_last_7_days_and_keep_from` becomes `test_trim_keeps_last_7_days_and_the_last_unlatch`. Stop
    records 9, 8 and 6 days old: `trim(now)` keeps only the 6-day one. Then the file `[unlatch 10 d, stop 9 d, unlatch
    8 d, stop 6 d]`: `trim(now)` keeps `[unlatch 8 d, stop 6 d]`.
  - The SF12 test (`:115`) calls `L.trim(now)`.

  New class, with every ledger built exactly as follows so the counts are pinned. `T0 = 1_800_000_000.0`, `DAY =
  86400`. `d3(t, until)` appends sessions `attempt t`, `login_ok t+10`, `start_timeout t+35` (dur 25) while `t + 35 <=
  until`, stepping `t += 935`, and returns `(records, next t)`. The decisions use `limits.DEFAULT`.

```python
class TestTrimD15(unittest.TestCase):          # D15, D11, S1: through the real Ledger.trim on a file
    def check(self, recs, now, kept_len, has_unlatch):
        p = tmpdir(self) / "cam1.ledger"
        p.write_bytes(b"".join((json.dumps(r) + "\n").encode() for r in recs))
        before = policy.decide(recs, now, latch_file=False, limits=limits.DEFAULT)
        with Ledger(p) as L:
            L.trim(now)
        after = parse(p.read_bytes())
        self.assertEqual(policy.decide(after, now, latch_file=False, limits=limits.DEFAULT), before)
        self.assertEqual((len(after), any(r["ev"] == "unlatch" for r in after)), (kept_len, has_unlatch))
        lu = ledger.last_unlatch_index(after)
        self.assertTrue(all(r["t"] >= now - 7 * DAY for i, r in enumerate(after) if i != lu))
        return before, after

    def test_30_day_p2_no_unlatch(self):           # 30 days of P2: 8319 records -> 1941
        recs, _ = d3(0, 30 * DAY); self.check(recs, T0 + 30 * DAY, 1941, False)

    def test_old_auth_and_unlatch_on_day_1(self):  # 8311 -> 1942
        a, t = d3(0, DAY)
        recs = a + [ev(t, "attempt"), ev(t + 1, "auth_fail"), ev(t + 1, "latch"), ev(t + 3600, "unlatch")]
        recs += d3(t + 3700, 30 * DAY)[0]
        self.check(recs, T0 + 30 * DAY, 1942, True)

    def test_cut_between_auth_on_day_20_and_unlatch_on_day_26(self):   # 6661 -> 1111
        a, t = d3(0, 20 * DAY)
        recs = a + [ev(t, "attempt"), ev(t + 1, "auth_fail"), ev(t + 1, "latch"), ev(26 * DAY, "unlatch")]
        recs += d3(26 * DAY + 100, 30 * DAY)[0]
        self.check(recs, T0 + 30 * DAY, 1111, True)

    def test_clock_behind_unlatch_stamped_before_its_auth_fail(self):  # R1: 7471 -> 1936, not latched
        now = 27 * DAY - 3600
        a, _ = d3(0, 20 * DAY)
        recs = a + [ev(20 * DAY, "attempt"), ev(20 * DAY + 1, "auth_fail"), ev(20 * DAY + 1, "latch"),
                    ev(11 * DAY, "unlatch")]                           # written after, stamped day 11
        recs += d3(20 * DAY + 3600, now - 1)[0]
        before, after = self.check(recs, T0 + now, 1936, True)
        self.assertEqual(before.cls, "budget_wait")
        self.assertIn("auth_fail", [r["ev"] for r in after])           # F1: a cleared auth_fail is kept by t

    def test_old_auth_fail_without_unlatch_trimmed_latch_file_holds(self):
        p = tmpdir(self) / "cam1.ledger"
        p.write_bytes(b"".join((json.dumps(ev(t, e)) + "\n").encode() for t, e in ((0, "attempt"), (1, "auth_fail"), (1, "latch"))))
        with Ledger(p) as L:
            L.trim(T0 + 9 * DAY)
        self.assertEqual(parse(p.read_bytes()), [])
        self.assertEqual(policy.decide([], T0 + 9 * DAY, latch_file=True, limits=limits.DEFAULT).cls, "latched")
```

(`ev(t, e)` is `{"t": T0 + t, "ev": e, "dur": None}`. The counts 1941, 1942, 1111 and 1936 come from a scratch run
of `05323ac`'s `Ledger.trim` with this rule, and they match the spec's §5 D15 numbers. All four decisions are
`budget_wait`, the same before and after the trim.)

In `test_gate.py` (D15 trigger; `old` = `-(7 * 86400 + 1800)`):

```python
def test_trim_trigger_skips_the_last_unlatch(self):          # rev 5 R1: no rewrite at every login
    t = Tree()
    t.seed([rec(-30 * 86400, "unlatch")] + [rec(old + i, e) for i, e in enumerate(("attempt", "login_ok", "published", "stop"))])
    ino = t.ledger().stat().st_ino
    self.assertEqual(run_gate(t)[:2], (0, "ADMITTED\n"))
    self.assertEqual(self.evs(t), ["unlatch", "attempt", "login_ok", "published", "stop", "attempt"])
    self.assertEqual(t.ledger().stat().st_ino, ino)          # not rewritten

def test_trim_keeps_the_last_unlatch(self):
    t = Tree()
    t.seed([rec(-30 * 86400, "unlatch"), rec(-9 * 86400, "attempt"), rec(-9 * 86400 + 1, "net_fail")])
    self.assertEqual(run_gate(t)[:2], (0, "ADMITTED\n"))
    self.assertEqual(self.evs(t), ["unlatch", "attempt"])
```

- [ ] **Step 2: Run and see them fail.**
  Run: `"$PY" -m unittest discover -s tests/ezviz -p 'test_ledger.py' -v` and the two gate tests with `-k trim`.
  Expected: `TypeError: Ledger.trim() missing 1 required positional argument: 'keep_from'`,
  `AttributeError: ... has no attribute 'last_unlatch_index'`, and both gate tests FAIL. Today the trigger reads the
  30-day unlatch as `recs[0]` and trims from `_row_start` (the `published`), so the file is rewritten as `published,
  stop, attempt`. In the second test, `keep_from` is the 30-day unlatch, so nothing is dropped.

- [ ] **Step 3: Implement** the Interfaces above. The gate's trim call becomes `L.trim(t)`. Keep B1's check after it
  unchanged.

- [ ] **Step 4: Run and see them pass.**
  Run: `test_ledger.py`, then `test_gate.py`. Expected: `OK` for both.

- [ ] **Step 5: Commit.**

```bash
git add spike/ezviz/ezviz_source/ledger.py spike/ezviz/ezviz_source/gate.py tests/ezviz/test_ledger.py tests/ezviz/test_gate.py
git commit -m "feat(ezviz): trim keeps the last 7 days and always the last unlatch; the trigger skips it (W-33 D15)"
```

- [ ] **Step 6: Mutations.**
  - In `trim`, drop `or i == lu` (the plain 7-day cut, revision 4's rule) →
    `test_clock_behind_unlatch_stamped_before_its_auth_fail` red (the decision after the trim is `latched`), and
    `test_trim_keeps_the_last_unlatch` red.
  - The trigger reads `recs[0]` again → `test_trim_trigger_skips_the_last_unlatch` red: the 7 d + 30 min session is
    dropped.

---

### Task 7: The gate shows the ceiling in effect; an invalid file means 3 (D10, D8)

**Files:**
- Modify: `gate.py:33-40` (`say`), `gate.admit` (the `limits_invalid` line), `main.py:189`
- Test: `test_gate.py`, `test_helper_s1.py`, `test_gate.py:91` and `test_helper_s1.py:150` (N5 with the file present)

**Interfaces:**
- Produces:
  - `gate.Admitted` gains `ceiling: int`, set from the loaded `logins_per_hour`.
  - `gate.say(name, cls, *, attempt=None, ceiling=None, next_in=None)`. Its layout does not change: the line is
    `ezviz-source <name>: <cls>`, and with `attempt` it appends ` attempt <attempt>/<ceiling> in window`. `main.py`
    passes `cls="attempt"`, so the helper's line is `ezviz-source <name>: attempt attempt <n>/<ceiling> in window`,
    as it is today with `/3`. Nothing parses that line (plan review F2), and D10 asks only for the ceiling in it.
  - When `lim.source == "invalid"`, `gate.admit` calls `say(name, "limits_invalid")` once, before the decision.
  - `main.py` calls `gate.say(h.name, "attempt", attempt=adm.attempts_in_window, ceiling=adm.ceiling)`.

- [ ] **Step 1: Write the failing tests.**

```python
# test_gate.py
def test_say_names_the_ceiling(self):
    with mock.patch("sys.stderr.write") as w:
        gate.say("cam1", "attempt", attempt=2, ceiling=60)
    self.assertEqual(w.call_args_list[0].args[0], "ezviz-source cam1: attempt attempt 2/60 in window\n")

def limits_file(self, t, text):
    (t.common / "ezviz").mkdir(parents=True, exist_ok=True, mode=0o700)
    (t.common / "ezviz" / "limits.json").write_text(text)

def test_invalid_limits_file_prints_one_line_and_means_3(self):    # D8, S2
    t = Tree()
    t.seed([rec(dt, e) for d in (-1200, -800, -400) for dt, e in ((d, "attempt"), (d + 2, "login_ok"),
            (d + 9, "published"), (d + 20, "stop"))])               # 3 attempts in the hour; spacing and ladder free
    self.limits_file(t, "true")
    rc, out, err, _ = run_gate(t)
    self.assertEqual((rc, err.splitlines()[0]), (75, "ezviz-source cam1: limits_invalid"))
    self.assertIn("ezviz-source cam1: budget_wait", err)            # the ceiling is 3
    self.limits_file(t, '{"logins_per_hour": 60}\n')
    self.assertEqual(run_gate(t)[:2], (0, "ADMITTED\n"))            # control: a valid 60 admits the same ledger

def test_limits_dir_is_invalid_not_internal(self):                 # Review Focus 1
    t = Tree()
    (t.common / "ezviz" / "limits.json").mkdir(parents=True)
    rc, out, err, _ = run_gate(t)
    self.assertEqual((rc, out, err.strip()), (0, "ADMITTED\n", "ezviz-source cam1: limits_invalid"))
```

In `test_helper_s1.py`:
- New `test_attempt_line_names_the_ceiling_in_effect`. Write a limits file of 5 (the same way, in
  `h.common/ezviz/limits.json`, before the Helper starts with `start=False`, or seeded through the tmp tree), run the
  helper to `published`, and stop it. Its stderr must contain `ezviz-source cam1: attempt attempt 1/5 in window`.
- New `test_ceiling_3_file_is_honoured` (S3). Seed the three published-and-stopped sessions above, write
  `{"logins_per_hour": 3}`, run the helper, and expect rc 75 with `budget_wait`, the fake's `connects` at 0, and no
  new `attempt`. Without the file, the same seed gives `login_ok` (a control in the same test, with a fresh tree).
- The N5 tests (`test_gate.py::test_budget_wait_refusal_under_150_ms_and_no_pyezvizapi`,
  `test_helper_s1.py::test_budget_wait_refusal_on_main_entry_fast_and_no_library_import`) write a valid
  `{"logins_per_hour": 60}` file first, so the measured path includes the extra read (spec §10). Their bounds do not
  change.

- [ ] **Step 2: Run and see them fail.**
  Run: `"$PY" -m unittest discover -s tests/ezviz -p 'test_gate.py' -v` and `-p 'test_helper_s1.py'` (under the lock).
  Expected: `say() got an unexpected keyword argument 'ceiling'`, no `limits_invalid` line, and `attempt attempt 1/60`
  where `attempt attempt 1/5` is wanted.

- [ ] **Step 3: Implement** the Interfaces above, and remove Task 3's placeholder text from `say`.

- [ ] **Step 4: Run and see them pass.**
  Run: `test_gate.py`, `test_helper_s1.py`, `test_check.py` and `test_unlatch.py`. Expected: `OK`. Record the N5
  evidence line that `test_helper_s1` prints (`evidence - budget_wait on the main entry: … ms`) for S3.

- [ ] **Step 5: Commit.**

```bash
git add spike/ezviz/ezviz_source/gate.py spike/ezviz/ezviz_source/main.py tests/ezviz/test_gate.py tests/ezviz/test_helper_s1.py
git commit -m "feat(ezviz): the gate prints attempt n/<ceiling> and limits_invalid; an invalid file means 3 (W-33 D8, D10)"
```

- [ ] **Step 6: Mutations.**
  - `INVALID` built from 60 (the `invalid` case falling back to 60) → `test_invalid_limits_file_prints_one_line_and_means_3`
    red.
  - `gate.admit` uses `limits.DEFAULT` instead of `limits.load()` (the loader ignoring the file) →
    `test_ceiling_3_file_is_honoured` red.

---

### Task 8: The configure hook: validate, then write after the unlatch (D7, D8, D9)

**Files:**
- Modify: `snap/hooks/configure` (validation after `:39`; the write after `:48`)
- Test: `tests/configure-ezviz.test.sh`

**Interfaces:**
- Consumes: `python3.12 -I -B -m ezviz_source.limits write [N]` (Task 1).
- Produces: the file the gate reads, written on every hook run with the value in effect.

- [ ] **Step 1: Write the failing tests** in `tests/configure-ezviz.test.sh`.
  - Stub: add `"get ezviz.logins-per-hour") [ -n "${CFG_LPH:-}" ] && echo "$CFG_LPH"; exit 0 ;;` before `get\ *)`.
  - Let `LF='$c/common/ezviz/limits.json'` be evaluated inside the checks, as the existing ones do.

```bash
for v in 0 61 -1 1.5 010 abc 99999999999999999999; do   # S2 and Review Focus 5
  n=r$(printf '%s' "$v" | tr -c 'a-z0-9' '_'); run "$n" CFG_LPH="$v"
  check "logins-per-hour=$v: exit 1" 1 "$(rc "$n")"
  check "logins-per-hour=$v: says 1-60" 1 "$(out "$n" | grep -c '^configure: ezviz.logins-per-hour must be an integer 1-60$')"
  check "logins-per-hour=$v: no limits.json" 0 "$(find "$SB/$n/common" -name limits.json | wc -l)"
done
for v in 1 60; do run "a$v" CFG_LPH="$v"
  check "logins-per-hour=$v: exit 0" 0 "$(rc "a$v")"
  check "logins-per-hour=$v: file" "{\"logins_per_hour\": $v}" "$(cat "$SB/a$v/common/ezviz/limits.json")"
  check "logins-per-hour=$v: mode 600" 600 "$(stat -c %a "$SB/a$v/common/ezviz/limits.json")"
done
run un;  check "unset: writes 60" '{"logins_per_hour": 60}' "$(cat "$SB/un/common/ezviz/limits.json")"
PRE='mkdir -p "$c/common/ezviz"; printf "{\"logins_per_hour\": 5}\n" > "$c/common/ezviz/limits.json"' run unset-after-set
check "unset after a set: back to 60 (Review Focus 2)" '{"logins_per_hour": 60}' "$(cat "$SB/unset-after-set/common/ezviz/limits.json")"
PRE='rm -rf "$c/common/ezviz"' run nd CFG_LPH=7
check "no ezviz dir: created 700, file 600, value 7" "700 600 7" "$(stat -c %a "$SB/nd/common/ezviz") $(stat -c %a "$SB/nd/common/ezviz/limits.json") $(sed 's/[^0-9]//g' "$SB/nd/common/ezviz/limits.json")"
# D8 (A2 F6): written AFTER the unlatch: a failing unlatch (a damaged ledger, a new value) leaves no new file
PRE='printf "garbage\n{\"t\":1,\"ev\":\"attempt\",\"dur\":null}\n" > "$c/common/ezviz/state/cam1.ledger"' \
  run ord CFG_LPH=5 CFG_EZVIZ='{"ezviz":{"cam1":{"unlatch":1794000002}}}'
check "unlatch fails -> hook fails, limits.json not written" "1 0" "$(rc ord) $(find "$SB/ord/common" -name limits.json | wc -l)"
# D7: the hyphenated key in `get -d ezviz` is not a camera (Review Focus 4)
PRE="$PRE_AUTH_LATCH" run u3 CFG_LPH=5 CFG_EZVIZ='{"ezviz":{"logins-per-hour":5,"cam1":{"unlatch":1794000003}}}'
check "u3: only cam1 is acted on" "configure: ezviz cam1 unlatched" "$(out u3)"
# D9: this key never restarts go2rtc (stamps equal: the restart logic has nothing to do); control: a differing stamp restarts
PRE='printf "auth\n" > "$c/data/rtsp-access.starting"; printf "auth\n" > "$c/data/rtsp-access.applied"' run g1 CFG_LPH=5
check "no go2rtc restart for logins-per-hour" 0 "$(grep -c 'restart frigate.go2rtc' "$SB/g1/log")"
PRE='printf "auth\n" > "$c/data/rtsp-access.starting"; printf "open\n" > "$c/data/rtsp-access.applied"' run g2 CFG_LPH=5
check "control: a differing applied stamp does restart go2rtc" 1 "$(grep -c '^restart frigate.go2rtc' "$SB/g2/log")"
```

`PRE_AUTH_LATCH` is the existing `u1` `PRE` string (`:37`), moved into a variable so that `u1` and `u3` share it.
Check `lib-rtsp.sh`'s `RTSP_ACCESS_DEFAULT` is `auth` before you rely on `g1`. If it is not, seed the stamps with that
value.

- [ ] **Step 2: Run and see them fail.**
  Run: `bash tests/configure-ezviz.test.sh`
  Expected: the refusal checks FAIL (exit 0, because the key is not validated), and no `limits.json` is written
  anywhere.

- [ ] **Step 3: Implement.** After the `disk-floor-gib` block (`:39`):

```sh
# W-33 D7: the hourly login ceiling per camera, 1-60 (unset: 60). Digits only, no leading zero.
H=$(snapctl get ezviz.logins-per-hour) || H=""
[ -z "$H" ] || { case "$H" in *[!0-9]*|0*) fail "ezviz.logins-per-hour must be an integer 1-60";; esac
                 [ "$H" -le 60 ] 2>/dev/null || fail "ezviz.logins-per-hour must be an integer 1-60"; }
```

After the unlatch line (`:48`):

```sh
# W-33 D8: the ceiling in effect, for the helper. After the unlatch, as the last step that can fail: if the unlatch
# fails, snapd rolls the snap set back, and the file must not keep the new value.
"$SNAP/opt/ezviz-py/bin/python3.12" -I -B -m ezviz_source.limits write ${H:+"$H"} || fail "ezviz limits could not be written"
```

Update the header comment (`:2`) to mention the ezviz ceiling file.

- [ ] **Step 4: Run and see them pass.**
  Run: `bash tests/configure-ezviz.test.sh` and
  `shellcheck --severity=warning -x -e SC2148,SC2034,SC2164 snap/hooks/configure tests/configure-ezviz.test.sh`
  Expected: `configure-ezviz.test: all ok`, and no shellcheck output. (CI runs shellcheck 0.11. Use the 0.11 binary
  if the laptop's is older.)

- [ ] **Step 5: Commit.**

```bash
git add snap/hooks/configure tests/configure-ezviz.test.sh
git commit -m "feat(configure): ezviz.logins-per-hour 1-60, written to limits.json after the unlatch (W-33 D7, D8)"
```

- [ ] **Step 6: Mutations.**
  - Move the write line above the unlatch line → check `unlatch fails -> ... not written` red.
  - Drop `|0*` from the `case` → the "says 1-60" checks for `0` and `010` red. Their "exit 1" and "no
    limits.json" checks stay green: `0` and `010` pass the `case` and `-le 60`, then `limits write` refuses them by
    its own pattern, and the hook fails with `ezviz limits could not be written` (plan review N1).

---

### Task 9: `ezviz-ledger.sh` reads the hub's limits (D10, S4)

**Files:**
- Modify: `tests/hub/ezviz-ledger.sh` (the header `:1-14`, the remote command `:30`, the Python)
- Test: `tests/hub/ezviz-ledger.test.sh`

**Interfaces:**
- Consumes: `limits.parse`, `limits.DEFAULT` (Task 1).
- Produces:
  - The remote command, still one read-only command: `…; done; [ -e $CL ] && { echo '== limits'; cat $CL; echo; };
    echo '== end'`, with `CL=/var/snap/frigate/common/ezviz/limits.json`.
  - The answer shape: `cam1 (latchfile )?cam2 (latchfile )?(limits )?end`. A `limits` body ends in exactly the one
    `\n` the remote `echo` added.
  - After the camera lines, one line: `limits logins_per_hour=<n> source=file|default|invalid`.
  - Exit 1 when `max_attempts_any_60min > n`, as well as on the existing causes.
  - `decide(..., limits=lim)`.

- [ ] **Step 1: Write the failing tests** in `tests/hub/ezviz-ledger.test.sh`. Let `LJ='$T/$n/st/common/ezviz'`,
  to be evaluated by `run()`:
  - `a`: the cam2 check takes `grep '^ledger cam2:'` instead of `tail -n 1`. New check: the last line is `limits
    logins_per_hour=60 source=default`.
  - `b` (4 attempts in an hour): `PRE` also runs `mkdir -p $LJ; printf '{"logins_per_hour": 3}\n' >
    $LJ/limits.json`. Expected: exit 1, `max_attempts_any_60min=4`, and `limits logins_per_hour=3 source=file`.
  - `b4`: the same ledger with a file of 4 → exit 0. `b60`: the same ledger with no file → exit 0.
  - `inv`: the same ledger with the file `true` → exit 1 and `limits logins_per_hour=3 source=invalid`.
  - `one`: `grep -c 'ezviz/limits.json' "$T/a/st/cmds"` is `1`, and `wc -l < "$T/a/st/cmds"` is `1` (still one
    remote command).
  - `c`: `latched=1` for an `auth_fail` stays as it is. `n6` and `op` already give `latched=0` (Task 5).
  - `mh`: a `limits.json` whose content is `== end` gives a malformed answer, no counts, and exit 1.

- [ ] **Step 2: Run and see them fail.**
  Run: `bash tests/hub/ezviz-ledger.test.sh`
  Expected: `b`, `inv`, `one` and the `limits` line checks FAIL.

- [ ] **Step 3: Implement** the Interfaces above. Replace Task 3's interim `limits.DEFAULT` with
  `lim = limits.parse(body[:-1]) if "limits" in tags else limits.DEFAULT`. The header line `:14` becomes: "Exit: 0 ok;
  1 a camera is latched, its ledger is damaged, a rolling 60 min holds more attempts than the hub's ceiling in effect
  (the `limits` line: limits.json, else the default 60), or the hub's answer is incomplete; …". Also document the
  `limits` line, and that the hub's file is fetched in the same command.

- [ ] **Step 4: Run and see them pass.**
  Run: `bash tests/hub/ezviz-ledger.test.sh` and shellcheck on both files (Task 8's flags).
  Expected: `ezviz-ledger.test: all ok`, and no shellcheck output.

- [ ] **Step 5: Commit.**

```bash
git add tests/hub/ezviz-ledger.sh tests/hub/ezviz-ledger.test.sh
git commit -m "feat(hub): ezviz-ledger.sh prints the hub's ceiling in effect and exits 1 only above it (W-33 D10)"
```

- [ ] **Step 6: Mutations.**
  - `bad = bad or latched or mx > 3` → `b4` and `b60` red.
  - Ignore the `limits` section (`lim = limits.DEFAULT`) → `b` and `inv` red.

---

### Task 10: Documents (D13)

**Files:**
- Modify: `docs/w23-findings.md:123-125` and its "Part B notes (the hub steps)" section (`:101`)

- [ ] **Step 1: Reword `:125`.** "Otherwise the move forgets the last hour's attempts (up to 3 more logins that hour)
  and the latch row." becomes "Otherwise the move forgets the last hour's attempts (up to the hourly ceiling in
  effect more logins that hour) and the ladder."

- [ ] **Step 1b: The N9 paragraph (`:104-110`; plan review N4).** Its framing says "(the 3-per-3600 s cap and the 60
  s spacing)". Make that "(the hourly cap: 3 per 3600 s under W-23, the ceiling in effect since W-33; and the 60 s
  spacing)". The quotation of the W-23 plan that follows stays as written. After it, add one sentence: "Since W-33
  the 3 in that quotation is the ceiling in effect (`ezviz.logins-per-hour`, 60 unless set)."

- [ ] **Step 2: Add a paragraph to Part B**, after the `ledger_damaged` paragraph. It is the runbook D13 asks for,
  and it holds no host, address or login:

```markdown
**The hourly login ceiling (W-33).** `sudo snap set frigate ezviz.logins-per-hour=<1-60>`; unset means 60. Each
camera may log in at most that many times in any rolling hour, video and (W-26) talk together. The configure hook
refuses any other value and writes the value in effect to `$SNAP_COMMON/ezviz/limits.json`. The helper reads it at
its next decision: no restart and no login. `tests/hub/ezviz-ledger.sh` prints the ceiling in effect as its
`limits` line. A wrong password still latches a camera at once. Logins that bring no video never latch: they wait
60 s, 5 min and 15 min, then 15 min again. Any session that published resets the ladder to 60 s.
- **Rollback 1** (fastest): `sudo snap set frigate ezviz.logins-per-hour=3`. This restores today's hourly number,
  not W-23's behaviour: the 15-min pacing stays, and no latch row comes back.
- **Rollback 2:** rollback 1 first, so that a later refresh back to W-33 starts at 3. Then `sudo snap revert
  frigate`, which restarts go2rtc (one login per camera). A revert goes back to the whole previous revision: when
  W-33's install was also W-16's first on the hub, it takes W-16 back too. The reverted helper applies its own cap of 3 and its latch
  row of 3 to the ledger W-33 wrote, so a row of 3 or more P2 ends latches at its next decision. After a revert, read
  the ledgers with the reverted revision's own `tests/hub/ezviz-ledger.sh` and `spike/ezviz`
  (`git show <old commit>:tests/hub/ezviz-ledger.sh`): W-33's copy has no latch row.
```

- [ ] **Step 3: Check the wording** against spec §7. Then run
  `git diff --check && grep -n "3 more logins that hour" docs/w23-findings.md`.
  Expected: no whitespace errors, and no match. (The N9 quotation's "up to 3 more logins inside the real hour" stays:
  it quotes the W-23 plan.)

- [ ] **Step 4: Commit.**

```bash
git add docs/w23-findings.md
git commit -m "docs(w23-findings): the hourly login ceiling setting, its range and the rollback (W-33 D13)"
```

---

### Task 11: Whole-branch verification (S1-S4 on the laptop), review, PR

**Files:** none, unless the review finds something.

- [ ] **Step 1: Run every suite on the head** (heavy ones under the lock), and record each command's last lines:

```bash
PY=$(bash tests/ezviz/venv.sh)
flock -w 3600 /tmp/claude-1000/chim-suites.lock "$PY" -m unittest discover -s tests/ezviz -p 'test_*.py' -v 2>&1 | tail -n 4
bash tests/configure-ezviz.test.sh | tail -n 1
bash tests/hub/ezviz-ledger.test.sh | tail -n 1
PATH="/snap/bin:$PATH" flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/ezviz/probe-run.test.sh | tail -n 1
flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/ezviz/serve-ezviz.test.sh 2>&1 | tail -n 5
python3 -m unittest discover -s tests -p 'test_*.py' 2>&1 | tail -n 3
git diff --quiet origin/main -- tests/ezviz/frozen_d495a0c && echo "frozen unchanged"
git grep -n -E 'CAP_ATTEMPTS|LATCH_ROW|_row_start|keep_from' -- spike tests ':!tests/ezviz/frozen_d495a0c' || echo "no old names"
```

Expected: `OK` with no skips, then each script's all-ok line and `serve-ezviz`'s all-ok summary, then `frozen
unchanged` and `no old names`. Copy the N5 evidence line from `test_helper_s1`. A `serve-ezviz` SKIP is reported as
not run, never as a pass.

- [ ] **Step 2: Mutation summary.** List every mutation from Tasks 1-9, each with its red test name, in the hand-off
  note. S1's list maps onto them: 30 P2 ends (Task 5), 900 repeats and D3b (Task 4), the trim and the clock-behind
  ledger and the trigger (Task 6), 61st and 4th (Task 3), E2 (Task 5), the row tests and the ladder test (Tasks 4 and
  5).

- [ ] **Step 3: Whole-branch review** by a fresh reviewer against the spec. Then one fix wave and a scoped
  re-review (his sequence, steps 6-7). Before he merges, bring `origin/main` into the branch: adapt this branch to
  main's shape, never the reverse.

- [ ] **Step 4: Push and open the PR, only if the build slot's brief allows a push.** Otherwise hand off the head to
  the controller. S3 needs CI (`lint-test.yml`: shellcheck, the helper unittest step, the `*.test.sh` loop) green on
  the PR's head. Record the run id.

---

### Task 12: Deploy to the hub and S5 — **his go**

Every step that touches the hub needs his go, given to the session that runs it. Do not start before **10 Dec 03:37
CET**, the end of the stability run (D14).

`$SCRATCH` is the session's scratchpad directory. `HUB` stands for the operator's
`M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target>` environment, which every hub command below runs with (export both in
the shell; never write them to a file in the repo).

- [ ] **Step 1: Preconditions and what the install carries (plan review F4).** The PR's head is green, and its build
  has an arm64 snap artifact (its sha256 is recorded). Task 11's review fixes are in. List what the install brings
  onto the hub that it does not run yet:

```bash
git log --oneline c4abe30..<build head>     # c4abe30: the commit of the revision the hub runs (.worktrees/hub-deploy)
```

  Name every wish in that list in the go ask and in the AM-821 post. Today the list is **W-16** (the go2rtc RTSP login,
  merged as `05323ac`, never yet on the hub) and **W-33**. Whether W-16 may go onto the hub is his call at the deploy
  go; the controller puts it to him. This plan only makes it visible. His go, naming both, is on the item (his reply
  id).

- [ ] **Step 2: Post on AM-821 before any hub command:** "frigate: installing a new build on the hub: W-33 (login
  limits) and W-16 (the go2rtc RTSP login, first time on the hub). go2rtc restarts once: one login per camera, two if
  W-16's documented first-refresh restart happens. No setting changes. cam2's latch stays until he decides."

- [ ] **Step 3: Baseline (N1 nit: S6 compares with this).** Run the hub's current tool from the checkout that
  matches the running revision (`.worktrees/hub-deploy`, detached at `c4abe30`), and then the W-33 tool from the
  build head:

```bash
date -u +%s > "$SCRATCH/w33-s5-t0"
bash .worktrees/hub-deploy/tests/hub/ezviz-ledger.sh | tee "$SCRATCH/w33-s5-before-old.txt"
bash .worktrees/w33-build/tests/hub/ezviz-ledger.sh | tee "$SCRATCH/w33-s5-before-new.txt"
```

(Run from the main checkout, with `HUB` exported.) Before the install the hub has no `limits.json`, so the new tool
prints `source=default`.

- [ ] **Step 4: Install**, in the same way as the x3 sideload (`tests/hub/ssh-exec.sh put` checks the sha256 on the
  hub):

```bash
X() { bash tests/hub/ssh-exec.sh "$@"; }          # with HUB exported
X put <local arm64 .snap> /root/frigate-w33.snap
X exec 'snap install --dangerous /root/frigate-w33.snap && snap list frigate && snap refresh --hold frigate'
```

- [ ] **Step 5: S5 checks**, recording each output:

```bash
X exec 'snap get frigate ezviz'                         # no logins-per-hour key
bash tests/hub/ezviz-ledger.sh | tee "$SCRATCH/w33-s5-after.txt"   # last line: limits logins_per_hour=60 source=file
X exec 'frigate.ezviz-check cam1; frigate.ezviz-check cam2'
```

Expected:
- the key is not set;
- the line `limits logins_per_hour=60 source=file`;
- `ezviz-check cam1: ok`;
- `ezviz-check cam2: latched`, because the 9 Dec latch file survives (D9), until the unlatch he decides on;
- per camera, `login_ok` up by at most 1 against the baseline. A 2 is W-16's documented case, not a W-33 failure:
  `snap/hooks/configure:59-62`, the first refresh from a pre-W-16 revision may give one extra go2rtc restart, so one
  extra login. Record it as that;
- W-16's hub check, the read-only probe of W-16's spec §E3 (`docs/superpowers/specs/2026-11-12-go2rtc-rtsp-restream-
  exposure-design.md`): loopback `GET :5000/api/config`: every ffmpeg input is `rtsp://127.0.0.1:8554/…` and none
  is elsewhere. Record the count as a number; do not compare it with a fixed value. The hub's config comes from
  `tests/hub/make-config.sh:126-138`, which gives 2 or 3 inputs, not the 4 of W-16's earlier host (plan re-check R1).
  Print counts only, no URL. Loopback `GET :5000/api/stats` gives `camera_fps` > 0 for cam1 (and for cam2 once
  unlatched); `X exec 'snap get frigate rtsp.access'` reports the key unset.

A failed S5 check goes to him with rollback 1 first (`snap set frigate ezviz.logins-per-hour=3`), on his go and after
an AM-821 post; rollback 2 (`snap revert`) also takes W-16 back (plan re-check R2).

If he decides to unlatch cam2, that is a separate go and a separate AM-821 post:
`X exec 'snap set frigate ezviz.cam2.unlatch=$(date +%s)'`. Then `ezviz-check cam2: ok`.

- [ ] **Step 6: Remove the uploaded file** once the S5 checks pass (plan review N6): `X exec 'rm -f
  /root/frigate-w33.snap'`. snapd keeps its own copy of the revision, which is what `snap revert` uses.

- [ ] **Step 7: Report S5** on the item (mark with the evidence lines), and post on AM-821 that the hub change is
  done.

---

### Task 13: S6, 24 h after S5 — **his go** (a read-only hub command)

No AM-821 post for this task (plan review N5). D14 asks for the post before a hub *change*, and S6 only reads the
ledgers. A rollback proposed from its result is a change: that one gets its post.

- [ ] **Step 1:** At `$(cat "$SCRATCH/w33-s5-t0") + 86400` or later:
  `bash tests/hub/ezviz-ledger.sh --since "$(cat "$SCRATCH/w33-s5-t0")"`.

- [ ] **Step 2: Record per camera:**
  - `max_attempts_any_60min`;
  - `attempts_since` and `login_ok_since`;
  - `published`;
  - the `ends=` counts of `start_timeout`, `net_fail` and `auth_fail`;
  - `latched`.

  Report:
  - any `auth_fail` in `ends=` that was not in the S5 baseline (`w33-s5-after.txt`);
  - any `latched=1`;
  - `max_attempts_any_60min` above 6 together with `published` > 0 (churn outside the ladder).

  Any warning sign from spec §7 goes to him with rollback 1 as the proposal (`snap set` on his go).

- [ ] **Step 3:** Mark S6 with the line, and record a `followUp` for anything noticed. S7 (his eyes, the porch
  camera's live view the day after) is his.

---

## Merge order beside W-25 (a note for the controller)

W-25 (`feat/w25-camera-audio`) is being built, and its head moves. So this note names files, not a commit. Files
both plans touch:
- **so far on its branch** (`git diff --stat origin/main...feat/w25-camera-audio`): `tests/ezviz/probe.py`,
  `probe-run.sh`, `probe-run.test.sh`, `test_probe.py`, and `spike/ezviz/ezviz_source/constants.py`, where W-25
  appends `AUDIO_*` at the end;
- **in its later tasks** (its plan's file map): `spike/ezviz/ezviz_source/main.py` (its Task 9: the argument, the
  route, the published and end lines; W-33 edits `:189`), `constants.py` again (its Tasks 5 and 15), and
  **`snap/hooks/configure`** (its Task 12: `audiokeys`, "before the unlatch call").

W-25 does not change `policy.py`, `gate.py`, `ledger.py`, `check.py`, `unlatch.py` or `tests/hub/ezviz-ledger.sh`.

**Recommendation: merge and deploy W-33 first, then W-25 merges `main` in and adapts.** Reasons:
- W-33 fixes a live problem: cam2 goes dark by latching.
- W-33 is smaller.
- W-25's next steps, Task 4 gate GB on the real cameras and the H steps, are the first to read the login budget on
  the hub. If W-33 deploys before them, they read the new source once. If W-33 deployed after them, the same step
  would have run under the old cap and would read nothing afterwards.

What W-25 must change when it takes `main` with W-33 (its files; this plan does not edit them):
1. **Plan Task 4 Step 2 (lines 679-681), H2 (lines 1781-1782) and the rev 3 note (line 1831).** These grep
   `^CAP_ATTEMPTS = [0-9]+$` in the deployed `constants.py`. After W-33 the name is gone (D8), so the grep finds
   nothing. Read the ceiling from `tests/hub/ezviz-ledger.sh`'s last line, `limits logins_per_hour=<n> source=…`. At
   60, its "`CAP − attempts in the last hour ≥ 1`" check almost always passes.
2. **Plan Task 11's private package copy (line 1480).** It sets `CAP_ATTEMPTS = 100` by `sed` and asserts a
   three-line diff. Drop that line: the diff becomes two lines (`SPACING_S = 1`, `LADDER_S = (1, 1, 1)`). The
   default ceiling of 60 and the repeating rung already allow its N ≥ 3 restarts. If it needs more than 60, change
   `DEFAULT_LOGINS_PER_HOUR` in the copy, because a limits file accepts at most 60. Note also that its restart helpers
   run with no `limits.json`, so the default applies.
3. **Text conflicts to expect** when W-25 merges `main`:
   - `snap/hooks/configure`: W-33 adds a validation block after `:39` and the limits write after the unlatch line
     (`:48`). **Resolution rule:** W-33's `limits write` stays **after** the unlatch, as the last step that can fail
     (D8, spec review A2 F6). W-25's `audiokeys` step goes **before** the unlatch, as its plan says.
   - `spike/ezviz/ezviz_source/constants.py`: W-33 deletes `CAP_ATTEMPTS` (`:8`) and `LATCH_ROW` (`:15`) and inserts
     its three constants after `:15`; W-25 appends `AUDIO_*` at the end. Probably a clean merge; keep both.
   - `spike/ezviz/ezviz_source/main.py`: W-33 changes only the `gate.say` call at `:189` (adds `ceiling=`). If W-25's
     Task 9 touches that line, keep its change and add `ceiling=adm.ceiling`.
   - `tests/ezviz/probe.py`: W-33 writes the limits file as the first statement inside `main()`'s `try:`; W-25 edits
     the `_run` call inside that `try:` and the flag parsing above. The hunks are adjacent, so expect a conflict
     there: keep W-33's write first, then W-25's call.
   - `tests/ezviz/probe-run.sh`: W-33 edits the `--status` Python (`:33-50`); W-25 edits the header and the run
     loop. They do not overlap.
   - `tests/ezviz/test_probe.py`: W-33 edits `:164-177` and adds one test; W-25 adds tests.
   - `tests/ezviz/probe-run.test.sh`: W-33 edits `t4` and adds `t6`; W-25 adds its own cases.

   Resolve on W-25's branch by keeping both changes.
4. **W-25's new tests and the probe.** Any W-25 test that runs `probe.py` or the helper more than 3 times in a
   simulated hour now meets the probe's ceiling of 3 (D12) or the default 60. Its `--audio` probe runs in the same
   state dir, so gate GB's "2 logins per camera, inside the 3-an-hour cap" holds unchanged.
5. **W-25 S10** says "W-23 S8's login bounds hold". It should read "at most the ceiling in effect per rolling hour".

If W-25 merges first, nothing in W-33's plan changes. W-33 then merges `main` in, and the files above conflict the
same way, resolved on W-33's branch by the same rules (the hook: W-25's step before the unlatch, W-33's write after
it). W-25's hub steps (GB, H1-H5) must then run before W-33's deploy,
or be re-read as above.
