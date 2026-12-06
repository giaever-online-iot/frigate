# W-28: keep the inert opencv-python-headless copy out of the snap (design)

**Classification:** bounded. One part's `prime:` filter, one static test, one artifact check.
**Origin:** W-10 Q1, the maintainer's answer (2026-12-06): «1. Do nothing for now, keep the kit
(recommended). But can we ensure it doesn't ship with the snap by using a fileset rule?»
**Base:** origin/main d495a0c.
**Revision 2** (2026-12-06): folds in the independent spec review (card A1, approve_with_changes,
no blockers): F4 and F6 corrected; plan requirements P1-P3 added (§4a); nits taken or rejected with
reasons (§4a). Each change is marked "(rev 2, ...)".
**Revision 3** (2026-12-06): records the controller's rulings on where the proofs run (D12-D14,
replacing D9) and the plan review's (card A2) effect on D7.3; S5 and S6 changed to match. Marked
"(rev 3, ...)".

## 1. What is shipped today (measured, read-only)

Artifacts measured: `frigate_0.18.2_amd64.snap` (1,109,827,584 B; Store rev 8, built from the PR #9
head 9a2e833) and `frigate_0.18.2_arm64.snap` (916,746,240 B; same Launchpad recipe). They are
older than main, but nothing that decides this has changed since: `git log 9a2e833..origin/main --
spike/wheels-src/requirements-core.txt` is empty, and main's snapcraft.yaml changes since then are
the W-23 parts (ezviz-py, disk-guard) only.

Commands: `unsquashfs -lls <snap>`, then `unsquashfs -d` of the two opencv dist-infos, both
`.libs` dirs and `cv2/`; RECORD comparison in Python; `readelf -d` on `cv2/cv2.abi3.so`.

| path under `usr/lib/python3.11/site-packages/` | amd64 | arm64 |
|---|---|---|
| `opencv_python_headless.libs/` | 12 files, 65,300,756 B | 11 files, 34,786,739 B |
| `opencv_python_headless-4.11.0.86.dist-info/` | 8 files, 183,483 B | 8 files, 183,367 B |
| apparent size of both (`du --apparent-size`) | **65,484,239 B** | **34,970,106 B** |
| headless files in `cv2/` that contrib does not also own | 0 | 0 |

(arm64 has no `libquadmath`, hence 11 libs.)

Findings:

- **F1 — every headless lib is byte-identical to its namesake in `opencv_contrib_python.libs/`**
  (`cmp`: 12/12 amd64, 11/11 arm64; same auditwheel hash suffixes). Both snaps' superblocks say
  "Duplicates are removed" (`unsquashfs -s`), so mksquashfs already stores each lib once.
- **F2 — so the real saving is about 12 KiB per arch, not 65 MB.** A/B with mksquashfs on the
  extracted `site-packages` subset, same settings as the artifact (`-comp xz`, 128 KiB blocks,
  `-no-fragments -all-root -no-xattrs`, dedup on): amd64 57,778,176 → 57,765,888 B, arm64
  38,031,360 → 38,019,072 B; **delta 12,288 B on both**. The download and the installed disk use
  of the snap shrink by about 12 KiB. Only the *apparent* size inside the mounted snap
  (`du /snap/frigate/current`) drops by 65.5 MB (amd64) / 35.0 MB (arm64).
- **F3 — the headless RECORD lists 112 (amd64) / 111 (arm64) paths: its `.libs`, its dist-info,
  and 92 `cv2/` paths, all 92 also listed by contrib's RECORD.** Seven of them differ in content
  (`cv2/cv2.abi3.so`, `cv2/version.py`, `cv2/typing/__init__.py`, four `*.pyi`); the shipped copy
  of each matches **contrib's** hash, and `cv2/version.py` reads `contrib = True`,
  `headless = False`. So contrib won the shared `cv2/` (pip installs `opencv-python-headless`
  first, `opencv-contrib-python` last, as W-10 reported), and no `cv2/` file belongs to headless
  alone.
- **F4 — the shipped `cv2/cv2.abi3.so` has `RPATH $ORIGIN/../opencv_contrib_python.libs`** (both
  arches) and 10 hash-suffixed NEEDED libs, all from that directory *(rev 2, review A1 §1: was "9";
  my count pattern missed `libopenblas-r0-<hash>.3.3.so`, where the hash is not followed by `.so`;
  re-checked with `readelf -d`: 10 on both arches, each present in `opencv_contrib_python.libs/`)*. `cv2/*.py` names no `.libs`
  dir. Nothing loads `opencv_python_headless.libs` (matches W-10's runtime map: 0 headless libs
  mapped in the upstream image).
- **F5 — nothing requires the headless distribution.** No dist-info in the snap has a
  `Requires-Dist` on `opencv-python-headless`; the only opencv requirements are
  `opencv-python` behind extras that are not installed (norfair `video`, transformers `agents`).
  No `.py` file in the snap (17,395 scanned, amd64) looks the distribution up by name;
  transformers uses `importlib.util.find_spec("cv2")`
  (`transformers/utils/import_utils.py:111-112`), openvino's benchmark tool only names it in an
  error message.
- **F6 — Frigate needs the contrib build.** 43 modules under `opt/frigate/frigate/` import cv2,
  and one uses `cv2.face` (a contrib-only module): `frigate/data_processing/common/face/model.py:24,46`
  (`cv2.face.createFacemarkLBF()`, face landmarks) *(rev 2, review A1 §4: was "two";
  `real_time/face.py` uses `cv2.FaceDetectorYN`, which is core objdetect and exists in headless
  builds too)*. If headless ever won `cv2/`, face landmark alignment
  would break regardless of this change.

## 2. Intent, goals, non-goals

**Intent:** the snap should not ship a dead second OpenCV distribution. His ask names the means:
a fileset rule. He confirmed it after learning the saving is about 12 KiB (D11).

**Goals**
- G1. No `opencv_python_headless*` path in the artifact, on amd64 and arm64.
- G2. `import cv2` still loads the contrib build from `opencv_contrib_python.libs`, and Frigate's
  cv2 users behave as before.
- G3. A test that fails if the headless files come back, or if the change is made the dangerous
  way (D4).

**Non-goals**
- Download or disk savings: F2 shows there are almost none (about 12 KiB). The item's title says
  "about 65 MB"; that figure is the apparent size only.
- Fixing the double install upstream or filing it (W-10, his option 1).
- Changing which opencv Frigate uses.

**Anti-goals** (a failure even if the files are gone)
- `import cv2` breaks, or loads anything from a headless path.
- The build environment of later parts changes (validate-deps' pip sees a different stage).

## 3. Approaches

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| A | `prime:` exclusions on the `spike-wheels` part | His words; same pattern as python311's pruning (snapcraft.yaml:230-240); stage and every later part's build unchanged; the pin list stays an upstream mirror | **chosen** |
| B | Drop `opencv-python-headless` from requirements-core.txt:38 | Also safe by F5 (pip would not pull it back), removes it at the source; but breaks the line-for-line mirror of upstream's requirements-wheels.txt:41-42, changes pip's install set, and rebuilds the 500 MB part | rejected (D3) |
| C | `pip uninstall -y opencv-python-headless` in spike-wheels' override-build | Removes every path in its RECORD, which includes the 92 `cv2/` paths contrib also owns (F3): `import cv2` breaks | rejected, and guarded against (D4) |
| D | `stage:` exclusions instead of `prime:` | Changes what validate-deps (`after: [python311, spike-wheels]`, snapcraft.yaml:654-656) sees in stage | rejected (D2) |

## 4. Decisions record

- **D1 — A prime fileset rule on the `spike-wheels` part.** Add to `spike-wheels`
  (snapcraft.yaml:241, which installs requirements-core.txt at :250-252):

  ```yaml
      prime:
        - -usr/lib/python3.11/site-packages/opencv_python_headless.libs
        - -usr/lib/python3.11/site-packages/opencv_python_headless-*.dist-info
  ```

  with a comment block in the style of python311's (each line with its measured bytes per arch,
  F1-F4 in one line each, "W-28"). *Reason:* it is what he asked for; the files come from that
  part's pip install, so the part that stages them filters them; an exclusion-only `prime:` list
  already works in this file (python311 drops `site-packages/pip` and rev 8 has no
  `site-packages/pip/` path).
- **D2 — `prime:`, not `stage:`.** *Reason:* validate-deps runs pip against the stage after
  spike-wheels; a stage filter would change its build environment (anti-goal). Prime affects only
  the artifact.
- **D3 — Keep requirements-core.txt:38-39 unchanged.** *Reason:* the file mirrors upstream's
  requirements-wheels.txt:41-42; a future Frigate bump diffs it against upstream, and an unexplained
  missing line costs more there than the fileset rule costs here. Approach B is recorded as safe
  (F5) in case the mirror is ever dropped.
- **D4 — Never remove headless with `pip uninstall`.** *Reason:* F3: its RECORD claims 92 `cv2/`
  paths that contrib owns; uninstall deletes them. The static test fails if
  `snapcraft.yaml` uninstalls an opencv distribution.
- **D5 — Two explicit entries, version globbed.** *Reason:* the pin is `4.11.0.*`, so the
  dist-info version can move (`4.11.0.86` today); a broader `opencv_python_headless*` would also
  work but hides what is removed. The `.libs` dir name carries no version.
- **D6 — The rule is safe only while contrib wins `cv2/`; the artifact check proves that on every
  build.** *Reason:* F4: the contrib `cv2.abi3.so` loads only from `opencv_contrib_python.libs`. If
  pip's install order ever flipped, headless's `cv2.abi3.so` would need the libs this rule removes
  and `import cv2` would fail; it would also already lose `cv2.face` (F6). The check asserts
  `cv2/version.py` says contrib, the RPATH names the contrib libs and every NEEDED lib resolves
  there, so a flip is caught at the artifact, not at a camera.
- **D7 — Three layers of proof.** *Reason:* a static test alone proves the YAML, not the artifact;
  an artifact listing alone does not prove imports.
  1. `tests/w28-opencv.test.sh` (hermetic, reads snap/snapcraft.yaml and requirements-core.txt;
     the `blk`/`part` helper of tests/w23-packaging.test.sh): spike-wheels' block has a `prime:`
     list with exactly the two D1 entries; it has no `stage:` key; no line of snapcraft.yaml runs
     `pip uninstall` on an opencv name; requirements-core.txt still pins both packages. Fails on
     main first. Mutations that must each FAIL it: drop either entry; rename `prime:` to `stage:`;
     add `pip uninstall -y opencv-python-headless` to spike-wheels.
  2. `tests/opencv-artifact.sh <snap-or-root>` plus `tests/opencv-artifact.test.sh` on fixture
     roots: exit 1 if any `site-packages/opencv_python_headless*` path exists, if
     `opencv_contrib_python-*.dist-info` or `opencv_contrib_python.libs/` is missing, if
     `cv2/version.py` lacks `contrib = True` / `headless = False`, if `cv2/cv2.abi3.so`'s RPATH is
     not `$ORIGIN/../opencv_contrib_python.libs`, or if a NEEDED hash-suffixed lib is not in that
     dir; exit 2 on unreadable input (fails closed, as tests/snap-census.sh). Run on the two
     rev-8 artifacts it must FAIL (headless present); on the new ones it must PASS.
  3. Runtime import proof *(rev 3: in an unsquashed copy of the built amd64 snap, run by the
     snap's own python3.11 on the laptop, D12; it was "in the installed snap")*: `import cv2`;
     `cv2.__file__` under `$SNAP/usr/lib/python3.11/site-packages/cv2/`; `cv2.version.contrib` is
     True; `cv2.face` exists; `cv2.getBuildInformation()` prints; no mapped file in
     `/proc/self/maps` contains `opencv_python_headless`. Then a differential import of Frigate's
     43 cv2-importing modules, each in its own subprocess: the set that imports must equal the set
     on the pre-change artifact (some plugin modules need SDKs the snap lacks; the comparison, not
     a fixed list, decides). *(rev 3, D12: also every mapped file whose path contains `opencv`
     lies under `cv2/` or `opencv_contrib_python.libs/`, and `cv2.getBuildInformation()` shows the
     contrib build.)* The size floor (tests/lib/harness-arch.sh:11-12) is checked by hand in S4;
     the spike-smoke gate (imports probe at tests/spike-smoke.sh:581) is not part of W-28's proof
     any more *(rev 3, D12)*: it covers confinement, which this change does not touch.
- **D8 — Report the size honestly.** *Reason:* F2. The report gives, per arch, the apparent
  unpacked delta (expected −65,484,239 B amd64, −34,970,106 B arm64) and the `.snap` file sizes,
  and says the file-size change is about 12 KiB plus build-to-build noise. The size floors do not
  move.
- **D9 — Where each proof runs.** *(rev 3: superseded by D12-D13; the original said amd64 in the
  laptop gate VM with spike-smoke, arm64 import-only in the TCG VM.)* No hub step (brief).
- **D10 — No upstream filing.** *Reason:* his W-10 answer, option 1.
- **D11 — Do it although the size saving is about 12 KiB (the maintainer's answer to W-28 Q1,
  2026-12-06: «1. Yes, do it anyway (recommended)»).** Asked after F1/F2 showed the 65 MB was
  apparent size only. *Reason:* the value is not size. (a) The artifact stops listing a dead
  package: today an `opencv_python_headless-4.11.0.86.dist-info` claims files that are contrib's
  (F3), and a scanner or SBOM run over the snap reports opencv-python-headless as installed,
  together with its own bundled copy of OpenSSL 1.1 (`libssl`/`libcrypto` 1.1 in
  `opencv_python_headless.libs/`), so the same end-of-life OpenSSL shows up twice. *(rev 2,
  review A1 §4 nit, taken: the rule removes the second **listing** of OpenSSL 1.1, not OpenSSL 1.1
  itself; contrib bundles byte-identical `libssl`/`libcrypto` 1.1, which stay. The plan and the PR
  text must not claim more.)* (b) The new
  artifact check (D6, D7.2) guards that the contrib build, which face recognition needs (F6),
  stays the one loaded. The change may go out with the next snap change; it needs no release of
  its own.
- **D12 — amd64 runtime proof on the laptop, from an unsquashed copy (controller ruling,
  2026-12-06, rev 3).** The snap's own `usr/bin/python3.11` runs from an unsquashed copy of each
  built amd64 snap (A = baseline, B = with the rule) in a scratch dir: no snapd, no sudo, no VM.
  The environment is what the snap's command chain would set, as far as the proof needs it
  (`SNAP`, the Python home, the library path with the snap's own `usr/lib`, mesa from the
  `mesa-2604` content snap as frigate-run/validate-config do, and core26's libc, since the
  laptop's glibc is older than core26's). The proof checks `cv2.__file__` under the tree, the
  contrib build info, `cv2.face.createFacemarkLBF()` (Frigate's one contrib call, F6), every
  mapped opencv `.so` under `opencv_contrib_python.libs/` (P3), none
  headless, and that Frigate's cv2-importing modules import as on A. *Reason:* this laptop user
  is not in the lxd group and the gate VM lives on another machine (docs/w23-findings.md:772).
  Which `.so` files load is a fact about the files in the artifact, not about confinement, and
  W-28 changes no confinement-relevant file; the existing gates cover confinement.
- **D13 — arm64 proof is static (controller ruling, 2026-12-06, rev 3).** On the arm64 artifact B
  only: the census (P2) plus `readelf -d` of `cv2/cv2.abi3.so`, its RPATH and every hash-suffixed
  NEEDED resolved into `opencv_contrib_python.libs/` (the static form of P3, i.e. D7.2 on arm64).
  No TCG VM. The arm64 runtime import proof rides on the next hub install of a snap that carries
  this change, recorded as a follow-up on the card. *Reason:* the maintainer ruled on 2026-11-14
  that the arm64 VM costs more laptop resources than he will spare; the loader graph is the same
  file-level fact on both arches, and the amd64 runtime proof (D12) shows that graph loads.
- **D14 — the maintainer's go to open the PR names the Store uploads (controller ruling, plan
  review A2 SF4, rev 3).** Every PR build uploads both arches to the private channel
  `latest/edge/PR<N>`; the plan expects two build pairs (four revisions), more if main must be
  merged in or a fix is pushed. *Reason:* "the merge and any Store action are his" (card
  constraints); the PR uploads are Store actions, so he approves them knowingly.

## 4a. Plan requirements from the review (rev 2)

Binding on the plan; each comes from review A1 and carries its reason.

- **P1 (rev 2, A1 §3) — exact-line matches in the static test.** The "no `stage:` key" assertion
  matches the line `^    stage:$` exactly inside spike-wheels' block, never a substring.
  *Reason:* spike-wheels already has `stage-packages:` (snapcraft.yaml:246); a looser match (such
  as `stage`) hits that line and is red on main and on the branch alike, so it could not tell the
  `prime:`→`stage:` mutant apart. Likewise
  the uninstall assertion matches `pip uninstall` followed by an **opencv** name only. *Reason:*
  ezviz-py legitimately runs `pip uninstall -y pip` (snapcraft.yaml:364); a generic match would be
  red on main and on the branch alike.
- **P2 (rev 2, A1 §3) — snap-census proof that the rule removed only the headless files.** Run
  `tests/snap-census.sh <baseline.snap> <branch.snap>` per arch, where the baseline is a build of
  the branch's merge-base made **the same way** as the branch build (same builder, same
  arch). Its REMOVED set must be exactly the headless files (20 on amd64: 12 libs + 8 dist-info
  files; 19 on arm64: 11 + 8; snap-census lists files and symlinks, not dirs), and its ADDED set
  must be empty. CHANGED lines outside snap-census' guarded prefixes are reported, not judged.
  *Reason:* D7.2 proves the headless paths are gone, not that **only** they are gone; snap-census
  is the existing fail-closed tool for that. The rev-8 snaps are not a valid baseline: they predate
  the W-23 parts. (snap-census exits 1 on any REMOVED, so the proof compares its output with the
  expected list rather than reading its exit code.)
- **P3 (rev 2, A1 §3 nit, taken) — positive mapping in the import proof.** D7.3 also asserts that
  `/proc/self/maps` maps **at least one** file under `opencv_contrib_python.libs/` after
  `import cv2`. *Reason:* without it the "no headless mapping" check would pass vacuously if cv2
  ever resolved its libs elsewhere (system libs).

Nits not taken (rev 2):

- **Transitive NEEDED check in D7.2 (A1 §3): rejected.** *Reason:* the contrib libs' own NEEDED
  lists include base-snap libraries (libc, libstdc++, libz…) that an unpacked artifact root does
  not hold, so a static transitive resolver would need the core26 root as well and would mostly
  test the base. The transitive libs that matter (avformat → libssl/libcrypto 1.1, etc.) live in
  the untouched contrib dir and resolve through their own `$ORIGIN` RPATH; the runtime proof (D7.3
  with P3) loads them for real on amd64 (S5) *(rev 3: "on both arches (S5, S6)" before D13; on
  arm64 only the direct NEEDED are checked statically, and the runtime load is the hub follow-up)*.
- **Final-component glob (A1 §2, "not proven"): no spec change, recorded.** `…/opencv_python_headless-*.dist-info`
  is the first exclusion in this file whose glob is the last path component. S3 (the artifact
  check on the real build) and P2 catch it if craft-parts does not expand it; the plan names this
  as the specific risk S3 retires.

## 5. Acceptance steps

- S1. Agent: `bash tests/w28-opencv.test.sh` FAILS on origin/main and PASSES on the branch; each of
  the D7.1 mutations makes it FAIL (output shown per mutation).
- S2. Agent: `bash tests/opencv-artifact.test.sh` passes, and each fixture fault (headless libs,
  headless dist-info, headless `version.py`, wrong RPATH, missing contrib lib, unreadable root)
  gives its exit code.
- S3. Agent: `tests/opencv-artifact.sh` FAILS on the rev-8 amd64 and arm64 snaps and PASSES on
  the new amd64 and arm64 builds of the branch.
- S4. Agent: per arch, the apparent-size delta and the `.snap` sizes are reported (D8), and the
  size-floor check passes.
- S5. Agent *(rev 3, D12)*: amd64, on the laptop, the snap's python3.11 from unsquashed copies of
  A and B: on B the D7.3 proof passes (cv2.__file__ under B's tree, contrib True, contrib build
  info, `cv2.face` present, every mapped opencv .so under `opencv_contrib_python.libs/` and at
  least one, none headless) and the set of Frigate cv2 modules that import equals A's.
- S6. Agent *(rev 3, D13)*: arm64 build B, static: `tests/opencv-artifact.sh` passes (RPATH and
  every hash-suffixed NEEDED of cv2.abi3.so resolved in `opencv_contrib_python.libs/`), with the
  readelf output and the resolution table recorded; the arm64 runtime import is a card follow-up
  for the next hub install.
- S7. Agent *(rev 2, P2)*: per arch, `tests/snap-census.sh` between a merge-base build and the
  branch build made the same way lists REMOVED = exactly the 20 (amd64) / 19 (arm64) headless
  files and ADDED = none.

## 6. Left to the plan

- How the two artifacts are built (CI remote-build for both arches vs a local amd64 build) and
  which merge-base build is P2's baseline *(rev 2)*. *(rev 3: S5 no longer compares with a gated
  run, D12; the plan uses its baseline build A for both P2 and S5.)*
- The exact comment text in snapcraft.yaml and the fixture layout for opencv-artifact.test.sh.
