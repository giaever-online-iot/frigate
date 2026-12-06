# W-28 opencv-python-headless prime prune — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** the snap stops shipping the inert `opencv_python_headless.libs/` and
`opencv_python_headless-*.dist-info/` (amd64 and arm64), proven by a static test, an artifact
check, a snap-census of the removed set and a runtime import proof.

**Architecture:** two `prime:` exclusions on the `spike-wheels` part (spec D1/D2/D5). The
requirements file stays as it is (D3); nothing runs `pip uninstall` (D4). New hermetic tests run
in CI via lint-test.yml's existing `tests/*.test.sh` and `tests/test_*.py` loops
(.github/workflows/lint-test.yml:97,101). CI's Launchpad remote-build makes the artifacts; the
`snap-artifact` label (pr-build-snap.yml:157-166) hands them to the laptop for S3-S7.

**Tech Stack:** snapcraft 9 / craft-parts filesets, bash (shellcheck 0.11 clean), Python 3.11 in
the snap (3.14 on the CI runner), unsquashfs/readelf, LXD gate VM `m8-gate`, qemu TCG arm64 VM
(tests/arm64-vm).

**Spec:** `docs/superpowers/specs/2026-12-06-opencv-headless-prune-design.md` rev 2 (3ba040a).
The executor reads it first; D-numbers and P1-P3 below are the spec's.

## Global Constraints

- The prime entries, verbatim (D1, D5):
  `- -usr/lib/python3.11/site-packages/opencv_python_headless.libs` and
  `- -usr/lib/python3.11/site-packages/opencv_python_headless-*.dist-info`, on `spike-wheels` only.
- `spike/wheels-src/requirements-core.txt:38-39` unchanged (D3). No `pip uninstall` of an opencv
  name anywhere (D4). No `stage:` filter on spike-wheels (D2).
- The repo is public: no hostnames, addresses, personal names or secrets in any file. Say "the
  maintainer".
- New shell scripts pass `shellcheck --severity=warning -x` with **0.11** (the runner's version).
  Locally put only a `shellcheck` symlink to `~/.cache/frigate-w23/shellcheck011` on PATH.
- The import proof script runs under the snap's Python 3.11 and under CI's 3.14: stdlib only.
- Heavy work (unsquashfs of whole snaps, VM runs) under `flock -w 3600 /tmp/claude-1000/chim-suites.lock`.
- Workers never push, never open or label a PR, never merge. Pushes, the PR, the label and the
  artifact deletion are the **controller's**; opening the PR needs the maintainer's go; merging
  is his.
- Size claims follow D8/D11: about 12 KiB of file size, 65,484,239 B (amd64) / 34,970,106 B
  (arm64) apparent; OpenSSL 1.1 loses its second *listing*, not its presence.

## Review Focus

1. **A NEEDED name whose hash is not followed by `.so`** (`libopenblas-r0-f650aae0.3.3.so`; the
   slip behind F4's "9"). The artifact check must treat it as hash-suffixed → fixture `nf-openblas`
   in Task 1.
2. **The headless dist-info version moves** (`4.11.0.90`). The prime glob and the artifact check
   must still catch it → Task 1 fixture `headless-other-version`, Task 4 assertion T2 checks the
   glob text, not a version.
3. **pip's install order flips and headless wins `cv2/`** (D6). → Task 1 fixture `headless-won`
   (`version.py` headless=True) must exit 1; Task 2's proof asserts `cv2.version.contrib`.
4. **A headless path that is a symlink, dangling or not** (snap-census lists symlinks). → Task 1
   fixture `headless-symlink` must exit 1 (`-e || -L`).
5. **Unreadable input** (a root dir without site-packages, a readelf that fails). Must exit 2, never
   0 → Task 1 fixtures `no-site-packages`, `readelf-fails`.

---

## Files

| File | Task | Responsibility |
|---|---|---|
| `tests/opencv-artifact.sh` (create) | 1 | D7.2 artifact check on a `.snap` or an unpacked root |
| `tests/opencv-artifact.test.sh` (create) | 1 | fixtures for it (stub readelf), S2 |
| `tests/opencv-import-proof.py` (create) | 2 | D7.3 + P3 proof, run by the snap's python from stdin |
| `tests/test_opencv_import_proof.py` (create) | 2 | host unittest of the proof with a fake cv2 and a fake Frigate tree |
| `snap/snapcraft.yaml` (modify, spike-wheels at :241-273) | 3, 4 | the comment block (3), the `prime:` rule (4) |
| `tests/w28-opencv.test.sh` (create) | 4 | D7.1 static test with P1's exact-line rules, S1 |
| `docs/w28-findings.md` (create) | 9 | evidence for S1-S7 |

## Push sequence (controller)

Every push to the PR starts "PR Build Snap" (the paths filter is evaluated on the whole PR diff),
about 4 h on Launchpad, and **a new push cancels the running build** (`cancel-in-progress: true`,
pr-build-snap.yml:22-24). The label is read from the triggering event, and the workflow does not
run on `labeled` (docs/w23-findings.md:244-262), so the label must be on the PR **before** the
push that should keep an artifact.

| Push | Head | What it does |
|---|---|---|
| P0 | Task 2's last commit (tests + docs only) | Controller opens the PR **on the maintainer's go**, base `main`. The PR diff touches only `tests/**` and `docs/**`: lint-test runs, PR Build Snap does not. Then `gh pr edit <N> --add-label snap-artifact`. |
| PA | Task 3's commit (comment block only, no rule) | Baseline build A, both arches. When the run has finished: `gh run download <run> -n snaps-pr<N>-<shaA> -D <scratch>/A`, then at once `gh api -X DELETE repos/<owner>/<repo>/actions/artifacts/<id>`. |
| PB | Task 4's commit (rule + static test), pushed **only after A's artifact is downloaded** | Build B. Same download and immediate delete into `<scratch>/B`. Then `gh pr edit <N> --remove-label snap-artifact`. |
| PC (only if main moved) | `git merge origin/main` on the branch | If W-27 (helper-stall fix) or anything else merged to main **before P0**, merge main in before P0 instead and skip PC. If main moves after PA, do **not** merge between PA and PB (it would spoil P2's baseline); merge after Task 7 passes, push PC without the label, and Task 6's S3 artifact check reruns on PC's build only if main's merge touched `snap/**` or `spike/**` (the label goes back on for that push). |

Tasks 1-4 run before P0 (all commits local). Tasks 5-9 need the builds.

---

### Task 0: build worktree

- [ ] **Step 1:** from the main checkout:
  `git fetch origin && git worktree add -b feat/w28-opencv-headless .worktrees/w28-build origin/main`
  then in `.worktrees/w28-build`: `git merge --no-ff spec/w28-opencv-headless -m "merge spec/w28-opencv-headless (W-28 spec + plan)"`.
- [ ] **Step 2:** verify: `git log --oneline -3` shows the merge; `git check-ignore -q .worktrees/x && echo ignored` prints `ignored` (the spec branch's 1a7af98 brings `/.worktrees/`).
- [ ] **Step 3:** baseline suite on the untouched branch, so later reds are ours:
  `for t in tests/*.test.sh; do bash "$t" >/dev/null 2>&1 || echo "RED $t"; done` → note any RED
  (tests/arm64-vm `vm.test.sh` "down killed the recorded pid" is a known load flake; rerun it).

### Task 1: artifact check (D7.2, S2)

**Files:** Create `tests/opencv-artifact.sh`, `tests/opencv-artifact.test.sh`.

**Interfaces:**
- Produces: `tests/opencv-artifact.sh <snap-file|root-dir>`. Root = the snap root (contains
  `usr/lib/python3.11/site-packages`). Prints one line per check, `ok   - <name>` or
  `FAIL - <name>: <detail>`, then `opencv-artifact: PASS` or `opencv-artifact: FAIL (<n>)`.
  Exit 0 all ok, 1 any FAIL, 2 usage error or unreadable input (fails closed, as
  tests/snap-census.sh). Env `OPENCV_ARTIFACT_READELF` (default `readelf`) is the readelf to call.
  For a `.snap` input it extracts only
  `usr/lib/python3.11/site-packages/cv2` and `usr/lib/python3.11/site-packages/opencv_*` with
  `unsquashfs -n -d "$T/r"` into a `mktemp -d` removed by an EXIT trap; unsquashfs failing → exit 2.

Checks, in order (SP = `<root>/usr/lib/python3.11/site-packages`; SP missing → exit 2):
1. `no headless path`: no entry matching `$SP/opencv_python_headless*` exists (`-e` or `-L`).
2. `contrib dist-info`: exactly one `$SP/opencv_contrib_python-*.dist-info` dir.
3. `contrib libs dir`: `$SP/opencv_contrib_python.libs` is a dir.
4. `version.py contrib`: `$SP/cv2/version.py` has a line `contrib = True` and a line `headless = False`.
5. `rpath`: `$READELF -d $SP/cv2/cv2.abi3.so` has an `(RPATH)` or `(RUNPATH)` entry whose value is
   exactly `[$ORIGIN/../opencv_contrib_python.libs]`. readelf exit ≠ 0 or cv2.abi3.so missing → exit 2.
6. `needed in contrib libs`: every NEEDED name matching `-[0-9a-f]{8}(\.|$)` exists in
   `$SP/opencv_contrib_python.libs/`; at least one such name exists (else FAIL: "no hash-suffixed NEEDED").

- [ ] **Step 1: Write the failing test** `tests/opencv-artifact.test.sh`. Helpers as in
  tests/snap-census.test.sh: `check <name> <want> <got>`, `fail=0`, `T=$(mktemp -d)` + trap.
  `mkroot <dir>` builds a clean fixture: `cv2/version.py` (`opencv_version = "4.11.0.86"`,
  `contrib = True`, `headless = False`), an empty `cv2/cv2.abi3.so`,
  `opencv_contrib_python-4.11.0.86.dist-info/METADATA`, and in `opencv_contrib_python.libs/` the
  files `libavcodec-76c43bf0.so.59.37.100` and `libopenblas-r0-f650aae0.3.3.so`.
  A stub readelf `$T/readelf` (prints `$STUB_OUT` from a file, exits `${STUB_RC:-0}`); its default
  output:
  ```
   0x000000000000000f (RPATH)              Library rpath: [$ORIGIN/../opencv_contrib_python.libs]
   0x0000000000000001 (NEEDED)             Shared library: [libavcodec-76c43bf0.so.59.37.100]
   0x0000000000000001 (NEEDED)             Shared library: [libopenblas-r0-f650aae0.3.3.so]
   0x0000000000000001 (NEEDED)             Shared library: [libc.so.6]
  ```
  Cases (`check "<case>: exit" <want> <rc>`), each on a fresh `mkroot` plus one fault:

  | case | fault | exit |
  |---|---|---|
  | `clean` | none | 0 |
  | `headless-libs` | `mkdir opencv_python_headless.libs` | 1 |
  | `headless-dist-info` | `mkdir opencv_python_headless-4.11.0.86.dist-info` | 1 |
  | `headless-other-version` | `mkdir opencv_python_headless-4.11.0.90.dist-info` (RF2) | 1 |
  | `headless-symlink` | `ln -s nowhere opencv_python_headless.libs` (RF4) | 1 |
  | `headless-won` | version.py `contrib = False`, `headless = True` (RF3) | 1 |
  | `no-contrib-dist-info` | remove the contrib dist-info | 1 |
  | `wrong-rpath` | stub prints `[$ORIGIN/../opencv_python_headless.libs]` | 1 |
  | `runpath-ok` | stub prints `(RUNPATH)` with the right value | 0 |
  | `nf-openblas` | remove `libopenblas-r0-f650aae0.3.3.so` from the libs dir (RF1) | 1 |
  | `no-hashed-needed` | stub prints only the `libc.so.6` NEEDED | 1 |
  | `readelf-fails` | `STUB_RC=3` (RF5) | 2 |
  | `no-site-packages` | pass an empty dir (RF5) | 2 |
  | `no-args` | no argument | 2 |
  | `snap-file` | only if `mksquashfs` exists: pack the clean root (`mksquashfs <root> $T/x.snap -noappend -quiet`) → 0; else print `SKIP - snap-file: no mksquashfs` | 0 |

  Also assert the `clean` output contains `opencv-artifact: PASS` and the `headless-libs` output
  contains `FAIL - no headless path`. End: `exit $fail`.
- [ ] **Step 2: Run it, see it fail:** `bash tests/opencv-artifact.test.sh; echo rc=$?` →
  `FAIL` lines (no such script), `rc=1`.
- [ ] **Step 3: Implement `tests/opencv-artifact.sh`** per the Interfaces block (`set -uo
  pipefail`, `LC_ALL=C`, usage text in the header comment like snap-census.sh).
- [ ] **Step 4: Run, see it pass:** `bash tests/opencv-artifact.test.sh` → every line `ok`, rc 0;
  `PATH=<scbin>:$PATH shellcheck --severity=warning -x tests/opencv-artifact.sh tests/opencv-artifact.test.sh` → no output.
- [ ] **Step 5: Mutants (each must turn the test red; revert after each):**
  - K1 regex `-[0-9a-f]{8}(\.|$)` → `-[0-9a-f]{8}\.so` → `nf-openblas` FAIL.
  - K2 `-e` only (drop `-L`) in check 1 → `headless-symlink` FAIL.
  - K3 return 1 instead of 2 when readelf fails → `readelf-fails` FAIL.
  - K4 delete check 4 → `headless-won` FAIL (the fixture passes every other check).
  - K5 accept any RPATH value containing `opencv` → `wrong-rpath` FAIL.
  Record each mutant's FAIL line for docs/w28-findings.md.
- [ ] **Step 6: Commit** `test: W-28 artifact check — no headless opencv, contrib cv2 with its RPATH and libs (fixtures, stub readelf)`.

### Task 2: import proof (D7.3 + P3)

**Files:** Create `tests/opencv-import-proof.py`, `tests/test_opencv_import_proof.py`.

**Interfaces:**
- Produces: `opencv-import-proof.py [--cv2-only]`, meant to run as
  `"$SNAP/usr/bin/python3.11" - [--cv2-only] < tests/opencv-import-proof.py` inside the snap with
  cwd `/opt/frigate`. Env: `SNAP` (required), `W28_FRIGATE_ROOT` (default `/opt/frigate`),
  `W28_MAPS` (default `/proc/self/maps`), `W28_TIMEOUT` (seconds per module import, default 300).
  Output lines (stdout, in this order):
  `cv2_file <path>`, `cv2_contrib <True|False>`, `cv2_headless <True|False>`, `cv2_face <True|False>`,
  `maps_headless <n>`, `maps_contrib <n>`, `build_info_has_contrib <True|False>` (INFO only),
  then unless `--cv2-only`: `module OK <dotted>` / `module FAIL <dotted> <ExcName>` sorted by name and
  `modules_total <n>`; last line `PROOF PASS` or `PROOF FAIL: <reason>; <reason>…`.
  Exit 0 on PROOF PASS, 1 on PROOF FAIL, 2 if `SNAP` is unset.
  PASS requires: `cv2_file` starts with `$SNAP/usr/lib/python3.11/site-packages/cv2/`;
  `cv2.version.contrib is True`; `cv2.version.headless is False`; `hasattr(cv2, "face")`;
  `maps_headless == 0`; `maps_contrib >= 1` (P3). Module results never decide PASS (the sets are
  compared on the host, Task 7).
  Modules: every `*.py` under `$W28_FRIGATE_ROOT/frigate` with a line matching
  `^\s*(import cv2|from cv2)`, as a dotted name relative to `$W28_FRIGATE_ROOT`; each imported in
  its own `subprocess.run([sys.executable, "-c", f"import {m}"], cwd=W28_FRIGATE_ROOT,
  timeout=W28_TIMEOUT)`; a timeout is `FAIL <m> Timeout`; the exception name is the last
  `^\w+(Error|Exception)\b` word of stderr, else `Error`.
  The maps counts: lines of `$W28_MAPS` containing `/opencv_python_headless.libs/` resp.
  `/opencv_contrib_python.libs/`, read **after** `import cv2`.

- [ ] **Step 1: Write the failing test** `tests/test_opencv_import_proof.py` (unittest). A
  fixture builder makes, in a temp dir: `snap/usr/lib/python3.11/site-packages/cv2/__init__.py`
  (`face = object()`; `def getBuildInformation(): return "Extra modules: opencv_contrib"`),
  `cv2/version.py` (`contrib = True`, `headless = False`), a maps file with one
  `.../opencv_contrib_python.libs/libavcodec-76c43bf0.so.59.37.100` line, and
  `frigate/frigate/__init__.py`, `frigate/frigate/good.py` (`import cv2`),
  `frigate/frigate/bad.py` (`import cv2\nimport not_a_module_w28`), `frigate/frigate/plain.py`
  (no cv2). Run the script with `sys.executable` and `PYTHONPATH=<site-packages>`,
  `SNAP=<tmp>/snap`, `W28_FRIGATE_ROOT=<tmp>/frigate`, `W28_MAPS=<maps>`, stdin = the script.
  Tests:
  - `test_pass`: exit 0; stdout has `cv2_contrib True`, `maps_contrib 1`, `maps_headless 0`,
    `module OK frigate.good`, `module FAIL frigate.bad ModuleNotFoundError`, `modules_total 2`
    (plain.py not listed), last line `PROOF PASS`.
  - `test_cv2_only`: `--cv2-only` → no `module` lines, `PROOF PASS`.
  - `test_headless_won`: version.py `contrib = False`/`headless = True` → exit 1, last line
    starts `PROOF FAIL:` and names `contrib`.
  - `test_no_face`: no `face` attribute → exit 1.
  - `test_headless_mapped`: maps gains a `/opencv_python_headless.libs/` line → exit 1.
  - `test_no_contrib_mapped` (P3): maps without the contrib line → exit 1, reason names `maps_contrib`.
  - `test_cv2_outside_snap`: SNAP points elsewhere → exit 1, reason names `cv2_file`.
  - `test_no_snap_env`: SNAP unset → exit 2.
- [ ] **Step 2: Run, see it fail:** `python3 -m unittest tests.test_opencv_import_proof -v` →
  errors (script missing).
- [ ] **Step 3: Implement `tests/opencv-import-proof.py`** per Interfaces (stdlib only; no f-string
  features newer than 3.11).
- [ ] **Step 4: Run, see it pass:** the same command → 8 tests OK. Also run it with the snap-like
  interpreter version if one is at hand (`python3.11`), else note "3.11 run deferred to Task 7".
- [ ] **Step 5: Mutants:** K6 drop the `maps_contrib >= 1` condition → `test_no_contrib_mapped`
  FAIL. K7 drop the `cv2_file` prefix check → `test_cv2_outside_snap` FAIL. K8 count module
  results into PASS → `test_pass` FAIL (bad.py fails). Revert each.
- [ ] **Step 6: Commit** `test: W-28 import proof — contrib cv2 from the snap, cv2.face, P3 positive contrib mapping, per-module Frigate imports`.

### Task 3: the baseline commit (comment block only)

**Files:** Modify `snap/snapcraft.yaml` spike-wheels (insert after `source: spike/wheels-src`, :245).

This commit exists so push PA builds the **unchanged** snap content (plus this comment in the
shipped `snap/snapcraft.yaml`) as P2's baseline, made the same way as B.

- [ ] **Step 1:** insert a comment block in the style of python311's (:216-229), naming W-28 and,
  one line each: `opencv_python_headless.libs` 65,300,756 B amd64 / 34,786,739 B arm64; dist-info
  183,483 / 183,367 B; every lib byte-identical to contrib's and deduplicated by mksquashfs (file
  delta ~12 KiB); contrib wins `cv2/` (version.py contrib=True); cv2.abi3.so RPATH
  `$ORIGIN/../opencv_contrib_python.libs`; never `pip uninstall` headless (its RECORD claims 92
  `cv2/` paths contrib owns). The last comment line says the `prime:` rule follows in W-28's next
  commit. No key changes.
- [ ] **Step 2:** `yq '.parts.spike-wheels | keys' snap/snapcraft.yaml` is unchanged vs
  `git show HEAD:snap/snapcraft.yaml | yq '.parts.spike-wheels | keys'`; `bash tests/w23-packaging.test.sh` still all ok.
- [ ] **Step 3: Commit** `docs(snap): W-28 measured headless-opencv leftovers in spike-wheels (comment only; baseline build)`.

### Task 4: the prime rule and its static test (D1, D7.1, P1, S1)

**Files:** Create `tests/w28-opencv.test.sh`; modify `snap/snapcraft.yaml` spike-wheels.

**Interfaces:** `bash tests/w28-opencv.test.sh` (env `W28_YAML`, default `snap/snapcraft.yaml`;
`W28_REQ`, default `spike/wheels-src/requirements-core.txt`). Prints `ok   - <name>` / `FAIL - <name>`;
exit = number of FAILs capped at 1. Uses the `blk`/`part` helper copied from
tests/w23-packaging.test.sh:10-12.

Assertions:
- T1 `prime key`: spike-wheels' block has exactly one line equal to `    prime:`.
- T2 `prime entries`: the `      - ` items directly under it, comments stripped and trailing
  spaces trimmed, are exactly (in this order)
  `-usr/lib/python3.11/site-packages/opencv_python_headless.libs` and
  `-usr/lib/python3.11/site-packages/opencv_python_headless-*.dist-info`.
- T3 `no stage filter (P1)`: no line of the block equals `    stage:` (exact; `stage-packages:` at
  :246 must not count).
- T4 `no opencv uninstall (P1, D4)`: no line of the whole file matches the ERE
  `pip[^#]*uninstall[^#]*opencv` (ezviz-py's `pip uninstall -y pip` at :364 must not count).
- T5 `requirements mirror (D3)`: `$W28_REQ` has the exact lines `opencv-python-headless == 4.11.0.*`
  and `opencv-contrib-python == 4.11.0.*`.
- T6 `T4 regex is opencv-specific`: the regex does not match the literal string
  `env -i PATH=/usr/bin:/bin "$D/bin/python3.12" -I -m pip uninstall -y pip` (self-check, guards
  a broadened T4 that would be red on main and branch alike).

- [ ] **Step 1: Write the test.**
- [ ] **Step 2: Run it, see it fail for the right reason:** `bash tests/w28-opencv.test.sh` →
  `FAIL - prime key`, `FAIL - prime entries`; T3-T6 `ok`; rc 1. Same on origin/main:
  `git show origin/main:snap/snapcraft.yaml > $S/main.yaml; W28_YAML=$S/main.yaml bash tests/w28-opencv.test.sh` → the same two FAILs.
- [ ] **Step 3: Implement:** under spike-wheels, after `override-build` (end of the part, before
  `probes:`), the `prime:` list of the Global Constraints, each entry with a short trailing comment
  (bytes per arch). Replace Task 3's "rule follows" comment line with "W-28 rule below".
- [ ] **Step 4: Run, see it pass:** `bash tests/w28-opencv.test.sh` → all `ok`, rc 0;
  `yq '.parts.spike-wheels.prime' snap/snapcraft.yaml` lists the two entries;
  `bash tests/w23-packaging.test.sh` and `bash tests/m9-packaging.test.sh` unchanged from Task 0;
  shellcheck 0.11 clean.
- [ ] **Step 5: Mutants (S1), each on a scratch copy `W28_YAML=$S/m.yaml`, each must give rc 1:**
  - M1 `sed '/opencv_python_headless\.libs$/d'` (drop the libs entry) → T2.
  - M2 `sed '/opencv_python_headless-\*\.dist-info/d'` → T2.
  - M3 in spike-wheels `sed 's/^    prime:$/    stage:/'` → T1, T3.
  - M4 append `      "$CRAFT_STAGE/usr/bin/python3.11" -m pip uninstall -y opencv-python-headless`
    as the last override-build line of spike-wheels → T4.
  - M5 replace both entries with `- -usr/lib/python3.11/site-packages/opencv_*` → T2.
  - M6 `W28_REQ` copy with the headless line deleted → T5.
  Record the command and FAIL line of each (S1 evidence).
- [ ] **Step 6: Commit** `fix(snap): W-28 prime out the inert opencv-python-headless copy (spike-wheels fileset rule) + static test`.

### Task 5: pre-push gate (controller)

- [ ] **Step 1:** if origin/main moved since Task 0 (W-27 in particular), `git merge origin/main`
  now, adapting only this branch's files; rerun every `tests/*.test.sh`, `tests/*/*.test.sh`,
  `python3 -m unittest discover -s tests -p 'test_*.py'` and shellcheck 0.11 on `tests/*.sh`.
- [ ] **Step 2:** whole-branch review by a fresh reviewer (one fix wave, scoped re-review), per the
  maintainer's sequence.
- [ ] **Step 3:** P0, PA, PB as in "Push sequence". Between PA and PB: wait for build A's
  "Fail if build/upload incomplete" step, check `gh pr checks <N>` early (lint-test fails within
  minutes if it fails), download A, delete the artifact, then push PB.

### Task 6: artifact checks on the host (S3, S4, S7)

Inputs: `A/frigate_0.18.2_{amd64,arm64}.snap`, `B/…`, rev 8 files in
`~/.cache/frigate-m7c-evidence/{amd64,arm64}/`. All under the suites lock.

- [ ] **Step 1:** `sha256sum` of the four new files → docs/w28-findings.md.
- [ ] **Step 2 (S3):** `bash tests/opencv-artifact.sh <file>` for rev-8 amd64, rev-8 arm64,
  A amd64, A arm64 → each `FAIL - no headless path`, rc 1; B amd64, B arm64 → `opencv-artifact: PASS`, rc 0.
- [ ] **Step 3 (S4):** per arch: `stat -c %s` of A and B; apparent size of
  `usr/lib/python3.11/site-packages` from `unsquashfs -lls` (sum of regular-file sizes) for A and
  B; expected apparent delta −65,484,239 (amd64) / −34,970,106 (arm64) give or take build drift;
  file delta reported as is. Floors: `. tests/lib/harness-arch.sh; [ "$(stat -c %s B_amd64)" -ge "$(size_floor_for_arch amd64)" ]`, same for arm64.
- [ ] **Step 4 (S7, P2):** `bash tests/snap-census.sh A/<arch>.snap B/<arch>.snap > $S/census-<arch>.txt; echo rc=$?`
  (rc 1 expected: REMOVED lines exist). Then
  `grep '^REMOVED ' census | sed 's/^REMOVED //' | sort` must equal, exactly, the 20 (amd64) /
  19 (arm64) paths under `usr/lib/python3.11/site-packages/opencv_python_headless.libs/` and
  `…/opencv_python_headless-4.11.0.86.dist-info/` taken from A's `unsquashfs -lls` listing, and
  `grep -c '^ADDED '` must be 0. CHANGED outside the guarded prefixes: listed, not judged; CHANGED
  under them: expect only `snap/snapcraft.yaml` and `snap/manifest.yaml`.
  **If any other REMOVED/ADDED appears** (a floating dependency resolved differently between the
  two builds, as fastapi-cli did between rev 7 and rev 8): S7 fails as written; stop and report the
  pairs to the controller, who decides between a rebuild pair and a spec amendment. Do not relax
  the check here.

### Task 7: amd64 gate VM (S5)

Runs in the LXD VM `m8-gate` by a user in the lxd group on the machine that hosts it (this
laptop user is not, docs/w23-findings.md:772): the controller names who runs it before the task
starts. Gate-VM lessons apply: `lxc exec m8-gate -- snap wait system seed.loaded` first;
`snap list frigate` empty; move a leftover `/var/tmp/frigate-operator-config.stash` aside (sha
first) and restore it afterwards.

- [ ] **Step 1:** push the branch head as `git archive` tar and A's and B's amd64 files into the
  VM (`lxc file push`), as `~/.cache/m7c/gate.sh` does.
- [ ] **Step 2 (baseline):** `snap install --dangerous A`, connect `raw-usb hardware-observe
  mount-observe shm-private`, `snap stop frigate`, then
  `lxc exec m8-gate -- snap run --shell frigate.frigate -c 'cd /opt/frigate && "$SNAP/usr/bin/python3.11" - ' < tests/opencv-import-proof.py > $S/proof-A-amd64.txt`
  (if `snap run --shell` does not put the mesa lib dir on LD_LIBRARY_PATH, prepend the
  validate-config wrapper's MESA_LIB lines, spike/bin/validate-config:15-20). Expected: A is
  pre-change, so `PROOF PASS` holds there too (contrib already wins); keep its module lines.
- [ ] **Step 3 (baseline smoke):** with A's file as the newest `frigate*_amd64.snap` in the repo
  dir, `tests/spike-smoke.sh` (timeout 3600) → `$S/smoke-A.txt`; then `snap remove --purge frigate`.
- [ ] **Step 4 (branch):** same as Steps 2-3 with B → `proof-B-amd64.txt`, `smoke-B.txt`.
- [ ] **Step 5 (S5 verdict):** proof-B ends `PROOF PASS`, `maps_contrib` ≥ 1, `maps_headless 0`;
  `diff <(grep '^module ' proof-A-amd64.txt) <(grep '^module ' proof-B-amd64.txt)` is empty and
  `modules_total` is 43 in both; the FAIL lines of smoke-B are a subset of smoke-A's (no new FAIL),
  and the PASS/FAIL/SKIP totals of both go into the findings.

### Task 8: arm64 TCG VM (S6)

- [ ] **Step 1:** under the lock: `M7C_VM_DIR=~/.cache/m7c/vm tests/arm64-vm/vm.sh up && … wait`;
  copy B's arm64 file to `$M7C_VM_DIR/out/w28/`; in the guest (`vm.sh exec`) copy it to disk,
  `sha256sum` it (must equal Task 6's), `snap install --dangerous`, connect the four plugs,
  `snap stop frigate` (TCG: keep the guest quiet).
- [ ] **Step 2:** copy `tests/opencv-import-proof.py` into `$M7C_VM_DIR/out/w28/`, then
  `vm.sh exec 'snap run --shell frigate.frigate -c "cd /opt/frigate && \"\$SNAP/usr/bin/python3.11\" - --cv2-only" < /mnt/out/w28/opencv-import-proof.py'`
  → `PROOF PASS` with `maps_contrib` ≥ 1 (P3) and `maps_headless 0`. `--cv2-only` is this plan's
  ruling: the module-set comparison is arch-neutral Python and runs on amd64 (S5); 43 subprocess
  imports under TCG (~×19) would hold the lock for hours.
- [ ] **Step 3:** `snap remove --purge frigate`; `vm.sh down`; release the lock.

### Task 9: findings and report

- [ ] **Step 1:** create `docs/w28-findings.md`: S1-S7, each with its command and output lines
  (mutant table of Tasks 1, 2 and 4; sha256s; S3 exits; S4 sizes; S7 census lists; S5 proof and
  smoke totals; S6 proof), what was **not** proven (no hub, no GPU/Coral in the VMs, arm64 module
  set not run), and the D11 wording on OpenSSL.
- [ ] **Step 2:** commit `docs: W-28 findings — artifact, census, import proofs (amd64 VM, arm64 TCG)`;
  the controller pushes it **without** the label (docs-only: no build).
- [ ] **Step 3:** record any follow-up noticed (e.g. pip install order as an unguarded assumption
  upstream) on the card before marking the last step.

## Acceptance mapping

| Step | Task | Tag |
|---|---|---|
| S1 static test red on main, green on branch, mutants M1-M6 red | 4 | agent |
| S2 artifact-check fixtures incl. RF1-RF5 | 1 | agent |
| S3 artifact check red on rev 8 and A, green on B (both arches) | 6 | agent |
| S4 sizes and floors | 6 | agent |
| S5 amd64 VM proof, module set equal, no new smoke FAIL | 7 | agent |
| S6 arm64 VM proof (`--cv2-only`, P3) | 8 | agent |
| S7 census A→B removes only the headless files | 6 | agent |

No step needs the maintainer's eyes, ears, voice or fingerprint. His acts are outside the steps:
the go to open the PR (P0) and the merge.
