# W-35 Design Spec: build the hub's arm64 snap on a GitHub arm64 runner, without Launchpad

**Status:** rev 1, 2026-12-10. Bounded work (one new workflow, one helper script, their tests). Spec slot of W-35.
**Branch:** `spec/w35-arm64-build`, based on main f9d19b2 (W-33 merged).

## 1. Why

His pick on W-33 Q7 («Merge now on the passing tests (recommended)») came with the promise to come back with a way to build the hub's arm64 snap without Launchpad, for his go.

On 2026-12-10 the W-33 and W-31 snap builds sat *Pending* on Launchpad from 13:31 to 17:51Z, timed out and built nothing (runs 48499786859 and 48356354756, both `failure`). Launchpad's own queue estimate was amd64 1527 builds (about 22 days) and arm64 409 (about 15 days). The hub (Pi 5, arm64) runs a sideloaded `--dangerous` snap, x3, which is W-29's PR #18 arm64 artifact (sha256 `3132b7cd…a634`, 978 706 432 bytes). W-33 (f9d19b2 on main), and later W-25, W-26 and W-34, reach the hub only through a new arm64 snap. Waiting two to three weeks stalls every hub fix.

**Success:** a dispatched GitHub Actions run builds `frigate_<version>_arm64.snap` from one exact, reviewed commit, in a few hours at no cost, and the controller can prove on the laptop, before anything touches the hub, that the file it downloaded is that run's output from that commit.

## 2. Goals, non-goals, anti-goals

**Goals**
- G1. Build the arm64 snap natively on a GitHub-hosted arm64 runner, with no Launchpad and no Store involved.
- G2. Make the result traceable: the source commit, a sha256, and a signed build-provenance attestation that can be checked offline from the run's own word.
- G3. Start only by hand (dispatch), only for a commit named in advance.
- G4. Use no secrets at all.

**Non-goals**
- Changing the Launchpad path (`pr-build-snap.yml`, `release-on-merge.yml`, `remote-build.sh`, `lp-sweep.yml`), the Store channels or `.github/release-archs.env`. They stay exactly as they are (D9).
- Uploading the native build to the Store (D10).
- The hub install. It stays the controller's step and needs his own separate go (S6).
- Making the build bit-for-bit reproducible against Launchpad's.

**Anti-goals** (a failure even if a snap comes out)
- A snap whose source commit cannot be proven from outside the job log.
- A credential in the job, its log or an artifact.
- A run that starts on its own (on a push, a schedule or a fork's pull request).
- A private-Store snap left downloadable for longer than the W-23 rule allows.

## 3. Facts this design rests on (with sources, checked 2026-12-10)

**F1. GitHub arm64 runners.** The GitHub docs page *Supported runners and hardware resources* (docs.github.com/en/actions/reference/runners/github-hosted-runners) lists `ubuntu-24.04-arm`, `ubuntu-22.04-arm` and `ubuntu-26.04-arm` for public repositories. A public-repo Linux arm64 runner has 4 CPUs, 16 GB RAM and a 14 GB SSD. The page says: "Use of the standard GitHub-hosted runners is free and unlimited on public repositories." actions/runner-images issue #14747 says the Ubuntu 26.04 and Ubuntu 26.04 Arm64 images are generally available (labels `ubuntu-26.04`, `ubuntu-26.04-arm`), with a target date of 2026-09-17.
- The repository is public: `gh repo view` gives `"visibility":"PUBLIC"`.
- The same docs page maps `ubuntu-latest` to 24.04. Our job logs have said `Image: ubuntu-26.04` since 16 Nov (memory note *ci-runner-ubuntu-2604*, runs 43966710974 and 44555133103). The two sources disagree, so this design names `ubuntu-26.04-arm` explicitly and never relies on `-latest` (D3).
- **Free disk on the arm64 image is not documented.** "14 GB SSD" is the documented total; I found no `df` figure for the arm image (§11, R1).

**F2. How snapcraft builds this snap.** `snap/snapcraft.yaml` has `base: core26` and `platforms: {amd64: , arm64: }`. That shorthand means build-on = build-for for each arch. The snapcraft docs (*select-platforms*, via Context7 `/canonical/snapcraft`) say: "Building on ARM64 will produce one snap built for ARM64," and "Snapcraft will raise an error when building on another architecture." So an arm64 runner builds the arm64 snap with **no change to `snap/**`**. Every arch-specific part already switches on `$CRAFT_ARCH_BUILD_FOR` (libedgetpu, va-tools, ezviz-py, ffmpeg and go2rtc, at lines 299–461).

**F3. Build environments** (snapcraft docs, *build-environment-options*). Destructive mode "should match the snap base. For example, a core26 snap should be built inside of an Ubuntu 26.04 LTS environment … While destructive mode can be used in CI to save time, using an OCI image or a LXD container is recommended." `--use-lxd` builds in an LXD container. Since core24, a destructive build whose build-base does not match the host fails with an error.

**F4. LXD beside Docker** (LXD docs, *network_bridge_firewalld*): "Docker sets the global FORWARD policy to `drop`, which prevents LXD from forwarding traffic." The documented fix that keeps Docker running is `iptables -I DOCKER-USER -i <bridge> -j ACCEPT` and `iptables -I DOCKER-USER -o <bridge> -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT`, plus the same rules with `ip6tables`.

**F5. Size.** The lean amd64 artifact is 989 868 032 bytes. Its squashfs holds **3 824 451 514 bytes uncompressed** (measured on the laptop: `unsquashfs -lls frigate_0.17.2_amd64.snap`, summing the size column). The arm64 snap was 978.6 MB (W-29 §2). A build holds that tree at least twice (stage and prime), plus the parts' build trees (a Python 3.11 compiled from source, nginx, the web UI's node build), the LXD base image and the 1 GB squashfs.

**F6. Today's Launchpad timings** (W-29 spec §2): Launchpad took 39 to 76 min from start to *both archs Succeeded*, and once 4 h 59 min. That excludes the queue, which is now weeks. No native build time has been measured (§11, R7).

**F7. Provenance.** `actions/attest` (README, `@v4`) needs `id-token: write`, `attestations: write` and `artifact-metadata: write`. "If the repository initiating the GitHub Actions workflow is public, the public-good instance of Sigstore will be used." `actions/attest-build-provenance` v4 is a wrapper around it. `gh attestation verify <file> --repo <owner>/<repo>` checks a file against its attestation. `--signer-workflow`, `--source-digest`, `--source-ref` and `--deny-self-hosted-runners` pin the workflow, the commit, the ref and a GitHub-hosted runner (cli.github.com/manual/gh_attestation_verify).

**F8. Dispatch.** A `workflow_dispatch` run executes the workflow file as it is at the dispatched ref, and `github.sha` is that ref's head at dispatch time. GitHub lists a dispatchable workflow only once the file is on the default branch (R6).

**F9. What W-29, W-23 and M7c already set.**
- M7c D16 (`.github/release-archs.env`): `REQUIRED_ARCHS=EDGE_ARCHS=BETA_ARCHS=amd64`. arm64 is built but not required, and its edge and beta releases are manual, revision-pinned and arch-checked.
- W-23: the opt-in `snap-artifact` label keeps the built snaps for **one day** (`retention-days: 1`, `compression-level: 0`). The repo is public while the Store listing is private, so whoever applies the label deletes the artifact right after downloading it (`artifact-step.test.sh`).
- W-29 D12: the hub's snap came from a PR run's one-day artifact, and the hub step was the controller's. W-29's download limits apply to Launchpad's librarian, which a native build never touches.
- W-31 (`feat/w31-ci-hygiene`, not yet merged): secrets reach a step only through `env`, never as script text, and its `w31-workflows.test.sh` checks every workflow for that. Its `lint-test.yml` change adds `.github/workflows/**` to the path filter.

**F10. Tools on the laptop.** snapcraft `9.x/stable` = 9.3.0 (2026-12-08), and LXD `5.21/stable` = 5.21.11 (`snap info`). shellcheck 0.11 is at `~/.cache/frigate-w23/shellcheck011/bin/shellcheck`. actionlint is not installed and is not used anywhere in the repo.

## 4. Approaches weighed

| | Approach | For | Against | Verdict |
|---|---|---|---|---|
| a | **GitHub `ubuntu-26.04-arm` runner, snapcraft in LXD** | free; native arm64, no emulation; LXD is the environment the docs recommend and closest to Launchpad's clean builder; Sigstore provenance from a GitHub-hosted runner | free disk unknown (R1); LXD needs the Docker FORWARD fix (F4); first run only after merge (R6) | **chosen** |
| a′ | Same runner, `--destructive-mode` | no LXD setup; the 26.04 host matches core26 | the hosted image has toolcaches and `/usr/local` software on PATH that can leak into parts that compile (python311, nginx); the docs advise against it (F3) | fallback only, by a spec change (D4) |
| a″ | `canonical/action-build` | one step | hides the LXD setup we need to adjust (disk, firewall); its LXD helper `canonical/setup-lxd` calls itself "currently in alpha" and defaults to `latest/candidate` | rejected |
| b | An arm64 machine we own | full control | the only one is the hub, the production box running HA and Frigate; a laptop build of arm64 means QEMU emulation (hours) and a file with no outside provenance | rejected |
| c | Wait for Launchpad | no work | 15 to 22 days per build at today's queue; every hub fix stalls | rejected |

## 5. Decisions

**D1. A new workflow, `.github/workflows/native-build.yml` ("Native snap build (no Launchpad)"), with one job `build`. Nothing existing changes except `lint-test.yml`'s path filter (D13).** *Why:* the Launchpad workflows are W-29's and W-31's tested ground, and W-31 is changing `pr-build-snap.yml` right now. A separate file cannot break them, and it merges without conflicts.

**D2. Trigger: `workflow_dispatch` only, with inputs `sha` (string, required) and `arch` (choice `arm64` | `amd64`, default `arm64`). There is no `push`, `pull_request`, `schedule` or label trigger.** *Why:* (1) M7c D16 already makes arm64 a manual act. (2) In a dispatch run `github.sha` is the dispatched branch's head, so the commit the attestation records (F7) is exactly the commit built. A `pull_request` run's `github.sha` is the synthetic merge commit, so its attestation would name a commit nobody reviewed, and a head checkout would not match it. (3) No fork can start it: a dispatch needs write access.

**D3. Runner: `arm64` → `ubuntu-26.04-arm`, `amd64` → `ubuntu-26.04`, by explicit label, never `ubuntu-latest`.** *Why:* F1 (the docs and our logs disagree about `-latest`); a 26.04 host also keeps D4's fallback valid for core26.

**D4. Build in LXD: `snapcraft pack --use-lxd --platform "$ARCH"`, with snapcraft from `9.x/stable` and LXD from `5.21/stable`; the job logs both revisions.** *Why:* F3 recommends LXD for CI, and it keeps the hosted image's software out of the build. `--platform` pins the plan to one snap even if `platforms:` grows. The pinned tracks stop a snapcraft or LXD major release from changing the build under us between runs. Destructive mode (approach a′) is the fallback only if S2 shows LXD cannot work on the runner, and switching to it is a spec change for review, not a builder's call.

**D5. The commit guard is the first step, before checkout, and it is fatal.** It requires: `inputs.sha` to be 40 lowercase hex; `github.ref` to start with `refs/heads/`; `github.sha == inputs.sha`; and `uname -m` to match `arch` (`aarch64` for arm64, `x86_64` for amd64). After `actions/checkout@v7` (`persist-credentials: false`, `fetch-depth: 1`), `git rev-parse HEAD` must equal `inputs.sha`. *Why:* the dispatcher names the reviewed commit in advance, so a branch that moved between the review and the dispatch fails in seconds instead of silently building something else. Inputs reach the shell only through `env` (no `${{ inputs.* }}` in a `run`), so a crafted input cannot become script text.

**D6. Disk: measure, reclaim, guard and sample.** The job (1) prints `df -B1` for every mounted filesystem; (2) deletes the hosted image's large preinstalled trees that a snap build never uses, each only if present (the plan lists them from the 26.04-arm image README, at least `/opt/hostedtoolcache`, `/usr/local/lib/android`, `/usr/share/dotnet`, `/opt/ghc`, `/usr/local/.ghcup`); (3) puts the LXD storage pool on the filesystem with the most free space; (4) fails with `::error::` if less than `NEED_GB` is free (the starting value is 20 GB, set from S2's measured peak plus a 25 % margin); and (5) samples free space every 30 s in the background and writes the minimum to the job summary. *Why:* R1 is the largest unknown. A build that dies at 95 % with ENOSPC wastes an hour and says little; a guard and a sampler turn the first run into a measurement.

**D7. LXD networking: add the DOCKER-USER ACCEPT rules of F4 for `lxdbr0` (iptables and ip6tables), only if the `DOCKER-USER` chain exists.** *Why:* F4. The rules touch only an ephemeral runner, and they leave Docker as it is.

**D8. After the build, validate it with a new helper, `.github/scripts/native-snap-check.sh <snap> <arch> <version>`.** It requires all of:
- a complete squashfs (`unsquashfs -l` exits 0, the same test as `remote-build.sh`'s `snap_ok`);
- `meta/snap.yaml` with `name: frigate`, `version:` equal to `yq .version snap/snapcraft.yaml`, `architectures: [<arch>]` and `confinement: strict`;
- a size of at least `MIN_BYTES` (default 500 000 000; the arm64 snap is about 979 MB, F5).

It prints the size and the sha256, and exits non-zero with a one-line reason otherwise. *Why:* a wrong-arch, wrong-version or truncated file must fail the run, never become a hub candidate. A script gets hermetic tests; inline YAML does not.

**D9. The Launchpad path is kept unchanged.** `pr-build-snap.yml` still queues both archs on Launchpad for any PR touching `snap/**`, `spike/**` or `.github/**`, and `release-on-merge` still promotes amd64 to `latest/edge`. *Why:* it is the only Store path, and it may recover when the queue drains. Changing it is outside this wish. A PR's Launchpad check will keep timing out red while the queue is long (R5). Merging on lint-test alone, as on W-33, is his call per PR.

**D10. No Store upload from the native job.** *Why:* the hub runs a sideloaded file and needs no Store; an upload would put `SNAPCRAFT_STORE_CREDENTIALS` into a job that today holds no secret (G4); and D16 keeps arm64 off edge unless he releases it by hand. Moving the Store path to native builds is a follow-up (F-1 in §12), not this wish.

**D11. The run's outputs.** All of these carry the source commit:
- **Artifact** `frigate-<arch>-<sha>-run<run_id>`, holding the `.snap` and `<snap>.sha256` (a `sha256sum` line). `retention-days: 1`, `compression-level: 0`, `if-no-files-found: error`.
- **Attestation**: `actions/attest-build-provenance@v4` with `subject-path:` the snap.
- **Job summary**: source sha, ref, arch, size, sha256, snapcraft and LXD revisions, the runner image (`$ImageOS`/`$ImageVersion`), build duration and minimum free disk.
- **On failure only**: the snapcraft log files as an artifact with `retention-days: 3`. They are safe to keep because the job holds no secret.

*Why:* the summary and the artifact name let the controller see what to fetch. The attestation lets the laptop prove it (S3) without trusting the log. One day matches W-23's rule for a private-Store snap in a public repo.

**D12. Permissions, at job level: `contents: read`, `id-token: write`, `attestations: write`, `artifact-metadata: write`, and nothing else. There are no `secrets.*` anywhere in the file. `concurrency: native-build-${{ inputs.arch }}-${{ inputs.sha }}`, `cancel-in-progress: false`. `timeout-minutes: 300` on the job.** *Why:* F7 names exactly these permissions for attestation. With no secrets, W-31's rule holds trivially and its S2 count of allowed secret uses (6) is unchanged. The concurrency group stops a double dispatch of one commit from building twice. W-29 D9's objection to `timeout-minutes` (it skips the uploads after a timed-out build) does not apply here, because nothing worth uploading exists when the build step times out; 300 min frees the runner before GitHub's 6 h limit.

**D13. Tests, in the house style, red first.**
- (a) **`.github/scripts/w35-workflows.test.sh`**: a static yq test of `native-build.yml`, with rules N1… (§8).
- (b) **`.github/scripts/native-snap-check.test.sh`**: hermetic. It builds tiny real squashfs fixtures with `mksquashfs` (a good one, a wrong arch, a wrong version, a wrong name, devmode, a truncated file and an undersized one under `MIN_BYTES`) and asserts each verdict. No stubs, because the point is the real `meta/snap.yaml` read.
- (c) **`.github/scripts/w35-workflows.mutate.sh`**: mutants of the workflow (drop the guard, swap `github.sha` for `inputs.sha`, add a `pull_request` trigger, add a secret, widen permissions, raise retention, use `ubuntu-latest`). Every mutant must be killed by (a).
- (d) `lint-test.yml`'s `pull_request.paths` gains `.github/workflows/native-build.yml`. If W-31 has merged first, its `.github/workflows/**` already covers it and the explicit line stays harmless.
- (e) Lint: shellcheck 0.11 with CI's flags (`--severity=warning -x`, no exclusions for `.github/scripts`) on the two new scripts, and actionlint (a pinned release binary, checksum-verified, run on the laptop only) on the new workflow.

*Why:* the existing `.github/scripts/*.test.sh` loop in lint-test runs (a) and (b) with no further wiring. W-29 and W-31 set the mutation standard.

**D14. The first live run builds main.** After his merge, the controller dispatches `native-build.yml` on `main` with `sha` = main's head. That head holds W-33 (f9d19b2) and W-35. Its arm64 snap is the hub candidate x4. *Why:* F8 rules out a pre-merge run, and main is exactly what the hub should run next. The run that proves the workflow and the run that builds the hub's snap are the same run.

**D15. Hub delivery stays the controller's, and the laptop check comes first.** On the laptop: `gh run download`, `sha256sum -c`, then `gh attestation verify <snap> --repo giaever-online-iot/frigate --signer-workflow giaever-online-iot/frigate/.github/workflows/native-build.yml --source-digest <sha> --source-ref refs/heads/main --deny-self-hosted-runners`. Then delete the artifact (`gh api -X DELETE repos/…/actions/artifacts/<id>`) and confirm it is gone. Only then, with his separate go, comes the `--dangerous` install on the hub (as x3), followed by `tests/hub/probe.sh`. *Why:* G2, and W-23's delete-after-download rule. The hub keeps x3 as the rollback revision.

## 6. The workflow, in outline (the plan writes the real file)

```yaml
name: Native snap build (no Launchpad)
on:
  workflow_dispatch:
    inputs:
      sha:  { description: "Reviewed commit (40 hex) = the dispatched branch's head", required: true, type: string }
      arch: { description: "Architecture", required: true, type: choice, options: [arm64, amd64], default: arm64 }
permissions: {}            # job-level grants only (D12)
concurrency: { group: "native-build-${{ inputs.arch }}-${{ inputs.sha }}", cancel-in-progress: false }
jobs:
  build:
    runs-on: ${{ inputs.arch == 'arm64' && 'ubuntu-26.04-arm' || 'ubuntu-26.04' }}
    timeout-minutes: 300
    permissions: { contents: read, id-token: write, attestations: write, artifact-metadata: write }
    steps:
      - guard (D5; inputs via env)        - checkout@v7 (persist-credentials: false) + HEAD check
      - disk: df, reclaim, guard, sampler (D6)
      - snapcraft 9.x/stable, lxd 5.21/stable, lxd init, DOCKER-USER rules (D4, D7)
      - snapcraft pack --use-lxd --platform "$ARCH"
      - native-snap-check.sh (D8) -> sha256 file
      - attest-build-provenance@v4 (D11)
      - upload-artifact@v7: snap + .sha256, 1 day (D11)
      - job summary (D11)
      - on failure: snapcraft logs, 3 days (D11)
```

## 7. Behaviour

| Case | Result |
|---|---|
| Dispatch on `main`, `sha` = main head, arch arm64 | builds on `ubuntu-26.04-arm`; artifact, attestation and summary |
| `sha` ≠ the branch head (the branch moved, or a typo) | the guard fails in seconds, before checkout |
| Dispatch from a tag | the guard fails (`refs/heads/` only) |
| Free disk below `NEED_GB` after the reclaim | `::error::` with the measured figure, before LXD starts |
| snapcraft fails | red run; snapcraft logs kept for 3 days; no snap artifact |
| A snap built but wrong (arch, version, name, confinement, truncated or small) | `native-snap-check.sh` fails the run; no artifact and no attestation |
| Same commit and arch dispatched twice | the second waits in the concurrency group, then builds again (a new run id, so a new artifact name) |
| A PR, a push or a fork | no run |

## 8. Static test rules (`w35-workflows.test.sh`)

- N1: `on` has exactly one key, `workflow_dispatch`.
- N2: input `sha` is required with type string; input `arch` is a choice of exactly `arm64,amd64`, default `arm64`.
- N3: the job's `runs-on` maps arm64 to `ubuntu-26.04-arm` and anything else to `ubuntu-26.04`; no `-latest` string appears anywhere.
- N4: top-level `permissions` is `{}`, and the job's permissions are exactly the four of D12.
- N5: no string in the file contains `secrets.`.
- N6: no `run` contains `${{ inputs.`, `${{ github.event.inputs.` or `${{ github.head_ref`; inputs reach scripts only through `env`.
- N7: the first step is the guard, and its script tests `GITHUB_SHA` against the input, `refs/heads/`, the 40-hex pattern and `uname -m`.
- N8: checkout is `actions/checkout@v7` with `persist-credentials: false`, and a step after it compares `git rev-parse HEAD` with the input.
- N9: exactly one step runs `snapcraft pack`, with `--use-lxd` and `--platform`; no `--destructive-mode` appears anywhere.
- N10: `native-snap-check.sh` runs after `snapcraft pack` and before the attest and upload steps.
- N11: the upload has `retention-days: 1`, `compression-level: 0`, `if-no-files-found: error`, and its name contains the arch, `inputs.sha` and `github.run_id`.
- N12: `actions/attest-build-provenance@v4` attests the snap path.
- N13: the job has `timeout-minutes: 300`, and the concurrency group names arch and sha with `cancel-in-progress: false`.
- N14: `lint-test.yml`'s `pull_request.paths` covers `native-build.yml` (literally, or through `.github/workflows/**`).
- N15: the failure-log upload runs only under `failure()` and keeps logs for 3 days.

## 9. Acceptance steps (for the card)

- **S1 Agent:** the static gate is green.
  - `w35-workflows.test.sh` and `native-snap-check.test.sh` pass.
  - `w35-workflows.mutate.sh` kills every mutant.
  - shellcheck 0.11 (`--severity=warning -x`) and actionlint are clean.
  - `w29-workflows.test.sh` and (when merged) `w31-workflows.test.sh` still pass.
  - lint-test is green on the PR.
- **S2 Agent:** after his merge, a dispatch on `main` with `sha` = main's head and arch arm64 finishes green on `ubuntu-26.04-arm`.
  - The summary gives the sha256, a size between 800 and 1200 MB, the source sha, the snapcraft and LXD revisions, the duration (under 300 min) and the minimum free disk.
  - `NEED_GB` is reset from that minimum in a follow-up commit if it differs from 20 GB by more than the margin.
- **S3 Agent:** on the laptop, S2's artifact is checked and then deleted.
  - `sha256sum -c` gives OK, and `gh attestation verify` passes with the D15 flags.
  - `unsquashfs -cat … meta/snap.yaml` shows `architectures: [arm64]` and the version.
  - The artifact is deleted, and `gh api …/actions/runs/<id>/artifacts` lists none.
- **S4 Agent:** a dispatch on `main` with a wrong `sha` (main's parent) fails at the guard step, in under 2 min, without starting LXD.
- **S5 Agent:** a file-list comparison of S2's snap with x3 (`unsquashfs -lls`, names and sizes). Every difference is explained by a commit between PR #18's head and main's head, or by the builder. The report is committed and noted on the card.
- **S6 Agent (needs his separate go for the hub):** the controller installs S2's snap on the hub with `--dangerous`, keeping x3 as the rollback. `tests/hub/probe.sh` gives 7 PASS, 0 FAIL, as for x3.
- **S7 Agent:** a dispatch with arch amd64 on the same sha finishes green on `ubuntu-26.04`, and its artifact passes S3's checks. This proves that the second runner mapping works, for the W-16 gate VM (amd64), and nothing goes to the Store.

None needs his eyes, ears, voice or fingerprint. S6 needs his go, as every hub deploy does.

## 10. Cost

- **Money:** 0. Standard GitHub-hosted runners are "free and unlimited on public repositories" (F1), and the arm64 one is a standard runner. Artifact storage is up to about 1 GB for at most a day per run.
- **Time:** one build is expected to take 45 to 150 min on 4 arm64 cores (not measured: R7), against a 15 to 22 day queue.
- **Build work:** one workflow (about 150 lines), one helper (about 60), three test scripts and a one-line path filter.

## 11. Risks and what is NOT PROVEN

- **R1. Disk (largest).** The free space of `ubuntu-26.04-arm` is undocumented beyond a 14 GB SSD (F1). The build may need well over 10 GB (F5). *Mitigation:* D6's reclaim, guard and sampler. *If it still does not fit:* first, destructive mode (no LXD image or container overhead) by a spec change (D4). Second, cut the build's footprint (the plan may set `SNAPCRAFT_…` to clean parts after prime, if snapcraft 9 allows it). Last, a larger runner, which costs money and is his decision.
- **R2. LXD networking on the runner.** F4's fix is documented, but it has not been tried on this image. S2 proves it.
- **R3. A native build is not Launchpad's build.** The snapcraft revision may differ (Launchpad's own choice versus 9.3.0) and so may the LXD base image. *Mitigation:* the same archive and the same recipe; S5's file-list comparison; S6's hub probe. *Not proven:* bit-for-bit equality, which is not a goal.
- **R4. A private-Store snap in a public repo's artifact** for up to a day: the W-23 trade-off as he accepted it for `snap-artifact`. D15 deletes it right after download.
- **R5. The Launchpad check stays red** on every PR touching `.github/**`, `snap/**` or `spike/**` while the queue is long (D9). This wish's own PR is one of them.
- **R6. No pre-merge live run.** GitHub dispatches only workflows that exist on the default branch (F8), so the first live run comes after his merge (D14). A fix found then needs a new PR and merge; later fixes can be dispatched from their branch, since the file then exists on main. *Mitigation:* S1's static gate and mutants. The workflow holds no secret and cannot start on its own, so an unproven version on main harms nothing.
- **R7. Build time** is not measured (F6). The 300 min limit stops a runaway build.
- **R8. Image churn.** `ubuntu-26.04-arm` is new (GA 2026-09). An image update can change the preinstalled set D6 reclaims; the reclaim only deletes what exists, and the guard catches a shortfall.
- **NOT PROVEN, as well:** that `snapcraft pack --use-lxd` runs as the runner user once it joins the `lxd` group within the same job (the plan chooses `sg lxd` or `sudo` and S2 proves it); and that `mksquashfs` is on lint-test's runner (if not, the plan adds `squashfs-tools` in lint-test's install step, so the test fails loudly rather than skipping).

## 12. Follow-ups (not in this wish)

- **F-1.** Move the Store path off Launchpad: native builds of both archs, uploaded to `latest/edge/PR<N>` from a job that takes the Store credential through `env` only (W-31). Needs its own wish and his words.
- **F-2.** A Launchpad-queue-aware skip, or a lower priority for `pr-build-snap` while the queue is long, so PRs are not red for hours (R5).
- **F-3.** actionlint in lint-test for every workflow, if he wants it (D13(e) keeps it on the laptop for now).

## 13. Calls I made (for the reviewer)

The dispatch-only trigger (D2) and the amd64 option in the same file (D2, S7). The pinned snapcraft and LXD tracks (D4). `NEED_GB` = 20 to start (D6). The 300 min limit (D12). No Store upload (D10). The first run is on main and builds the hub candidate (D14). None of them seemed to be his to make: none changes what reaches the hub or the Store, and his hub go (S6) stays separate. **There is no open question for him.**
