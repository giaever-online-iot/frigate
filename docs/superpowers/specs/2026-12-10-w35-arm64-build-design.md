# W-35 Design Spec: build the hub's arm64 snap on a GitHub arm64 runner, without Launchpad

**Status:** rev 2, 2026-12-10. Bounded work (one new workflow, one helper script, their tests, one amended W-23 test rule). Spec slot of W-35.
**Branch:** `spec/w35-arm64-build`, based on main f9d19b2 (W-33 merged).
**Rev 2** answers the rev 1 review (`docs/superpowers/reviews/2026-12-10-w35-spec-review.md` at 2dceb58, verdict revise). R1 → D16 and Q1 to him; R2 → D6; R3 → D11/D12; S1 → D6a; S2 → D7; S3 → D13(e); S4 → D11/D12; S5 → §9; N1–N11 folded in where named. Rev 2 changes are marked *(rev 2)*.

## 1. Why

His pick on W-33 Q7 («Merge now on the passing tests (recommended)») came with the promise to come back with a way to build the hub's arm64 snap without Launchpad, for his go.

On 2026-12-10 the W-33 and W-31 snap builds sat *Pending* on Launchpad from 13:31 to 17:51Z, timed out and built nothing (runs 48499786859 and 48356354756, both `failure`). Launchpad's own queue estimate was amd64 1527 builds (about 22 days) and arm64 409 (about 15 days). The hub (Pi 5, arm64) runs a sideloaded `--dangerous` snap, x3, which is W-29's PR #18 arm64 artifact (sha256 `3132b7cd…a634`, 978 706 432 bytes). W-33 (f9d19b2 on main), and later W-25, W-26 and W-34, reach the hub only through a new arm64 snap. Waiting two to three weeks stalls every hub fix.

**Success:** a dispatched GitHub Actions run builds `frigate_<version>_arm64.snap` from one exact, reviewed commit, in a few hours at no cost, and the controller can prove on the laptop, before anything touches the hub, that the file it downloaded is that run's output from that commit.

## 2. Goals, non-goals, anti-goals

**Goals**
- G1. Build the arm64 snap natively on a GitHub-hosted arm64 runner, with no Launchpad and no Store involved.
- G2. Make the result traceable: the source commit, a sha256, and a signed build-provenance attestation that the laptop checks against GitHub's attestation API and Sigstore, independently of the job log *(rev 2, N3: rev 1 said "offline", which `--repo` verification is not)*.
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
- *(rev 2, N1)* `ubuntu-latest` moved to 26.04 between 19 Oct and 19 Nov 2026 (runner-images #14748; GitHub changelog 2026-09-17), which matches our job logs (`Image: ubuntu-26.04` since 16 Nov, runs 43966710974 and 44555133103). The docs page's 24.04 mapping is stale. The design still names `ubuntu-26.04-arm` explicitly (D3).
- **Free disk on the arm64 image is not documented.** "14 GB SSD" is the documented total; I found no `df` figure for the arm image (§11, R1).
- *(rev 2, N7)* snapd is configured on both 26.04 images (`configure-snap.sh` in the arm64 packer template), and snapd depends on `squashfs-tools`, so `unsquashfs` and `mksquashfs` are present on the runners.

**F2. How snapcraft builds this snap.** `snap/snapcraft.yaml` has `base: core26` and `platforms: {amd64: , arm64: }`. That shorthand means build-on = build-for for each arch. The snapcraft docs (*explanation/platforms*, via Context7 `/canonical/snapcraft`) say "Snapcraft then filters the build plan to entries where ``build-on`` matches the host's architecture", and "When building locally, you're constrained to entries where ``build-on`` matches your host's architecture" (re-checked 2026-12-10) *(rev 2, N4: rev 1 quoted the complex-plan example instead)*. So an arm64 runner builds the arm64 snap with **no change to `snap/**`**. Every arch-specific part already switches on `$CRAFT_ARCH_BUILD_FOR` (libedgetpu, va-tools, ezviz-py, ffmpeg and go2rtc, at lines 299–461).

**F3. Build environments** (snapcraft docs, *build-environment-options*). Destructive mode "should match the snap base. For example, a core26 snap should be built inside of an Ubuntu 26.04 LTS environment … While destructive mode can be used in CI to save time, using an OCI image or a LXD container is recommended." `--use-lxd` builds in an LXD container. Since core24, a destructive build whose build-base does not match the host fails with an error.

**F4. LXD beside Docker** (LXD docs, *network_bridge_firewalld*): "Docker sets the global FORWARD policy to `drop`, which prevents LXD from forwarding traffic." The documented fix that keeps Docker running is `iptables -I DOCKER-USER -i <bridge> -j ACCEPT` and `iptables -I DOCKER-USER -o <bridge> -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT`, plus the same rules with `ip6tables`.

**F5. Size.** The lean amd64 artifact is 989 868 032 bytes. Its squashfs holds **3 824 451 514 bytes uncompressed** (measured on the laptop: `unsquashfs -lls frigate_0.17.2_amd64.snap`, summing the size column). The arm64 snap was 978.6 MB (W-29 §2). *(rev 2, N5)* That snap was 0.17.2, and main is 0.18.2. craft-parts moves install → stage → prime by hard link first (`link_or_copy`), so the tree is not stored twice. The build's disk lies in the parts' build trees (a Python 3.11 compiled from source, nginx, two Frigate clones, about 1 GB of `node_modules`, a wheel install of about 3.8 GB), the LXD base instance and its copy (on the `dir` driver, a full copy), the build packages and the 1 GB squashfs. **Estimate: 11 to 16 GB** (the reviewer's figure, which I accept; not measured).

**F6. Today's Launchpad timings** (W-29 spec §2): Launchpad took 39 to 76 min from start to *both archs Succeeded*, and once 4 h 59 min. That excludes the queue, which is now weeks. No native build time has been measured (§11, R7).

**F7. Provenance.** `actions/attest` (README, `@v4`) lists `id-token: write`, `attestations: write` and `artifact-metadata: write`; the third serves a storage record that this job never creates, so D12 drops it *(rev 2, S4)*. "If the repository initiating the GitHub Actions workflow is public, the public-good instance of Sigstore will be used." `actions/attest-build-provenance` v4 is a wrapper around it. `gh attestation verify <file> --repo <owner>/<repo>` checks a file against its attestation. `--signer-workflow`, `--source-digest`, `--source-ref` and `--deny-self-hosted-runners` pin the workflow, the commit, the ref and a GitHub-hosted runner (cli.github.com/manual/gh_attestation_verify).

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

**D1. A new workflow, `.github/workflows/native-build.yml` ("Native snap build (no Launchpad)"), with one job `build`. Nothing existing changes except `lint-test.yml`'s path filter (D13) and W-23's rule A6 in `artifact-step.test.sh` (D16).** *(rev 2, R1: rev 1 said only the path filter changed, which was false.)* *Why:* the Launchpad workflows are W-29's and W-31's tested ground, and W-31 is changing `pr-build-snap.yml` right now. A separate file cannot break them, and it merges without conflicts.

**D2. Trigger: `workflow_dispatch` only, with inputs `sha` (string, required) and `arch` (choice `arm64` | `amd64`, default `arm64`). There is no `push`, `pull_request`, `schedule` or label trigger.** *Why:* (1) M7c D16 already makes arm64 a manual act. (2) In a dispatch run `github.sha` is the dispatched branch's head, so the commit the attestation records (F7) is exactly the commit built. A `pull_request` run's `github.sha` is the synthetic merge commit, so its attestation would name a commit nobody reviewed, and a head checkout would not match it. (3) No fork can start it: a dispatch needs write access.

**D3. Runner: `arm64` → `ubuntu-26.04-arm`, `amd64` → `ubuntu-26.04`, by explicit label, never `ubuntu-latest`.** *Why:* the label is pinned against the next `-latest` move (F1, *rev 2, N1*: rev 1's reason, "the sources disagree", rested on a stale docs page); a 26.04 host also keeps D4's fallback valid for core26.

**D4. Build in LXD: `snapcraft pack --use-lxd --platform "$ARCH"`, with snapcraft from `9.x/stable` and LXD from `5.21/stable`; the job logs both revisions.** *Why:* F3 recommends LXD for CI, and it keeps the hosted image's software out of the build. `--platform` pins the plan to one snap even if `platforms:` grows. The pinned tracks stop a snapcraft or LXD major release from changing the build under us between runs. Destructive mode (approach a′) is the fallback only if S2 shows LXD cannot work on the runner, and switching to it is a spec change for review, not a builder's call.

**D5. The commit guard is the first step, before checkout, and it is fatal.** It requires: `inputs.sha` to be 40 lowercase hex; `github.ref` to start with `refs/heads/`; `github.sha == inputs.sha`; `arch` to be exactly `arm64` or `amd64`, checked in the script rather than left to the dispatch form's choice validation *(rev 2, N6)*; and `uname -m` to match `arch` (`aarch64` for arm64, `x86_64` for amd64). After `actions/checkout@v7` (`persist-credentials: false`, `fetch-depth: 1`), `git rev-parse HEAD` must equal `inputs.sha`. *Why:* the dispatcher names the reviewed commit in advance, so a branch that moved between the review and the dispatch fails in seconds instead of silently building something else. Inputs reach the shell only through `env` (no `${{ inputs.* }}` in a `run`), so a crafted input cannot become script text.

**D6. Disk: measure, reclaim, guard and sample.** The job:
1. prints `df -B1` for every mounted filesystem;
2. deletes the hosted image's large preinstalled trees that a snap build never uses, each only if present, and logs the bytes each deletion reclaimed. *(rev 2, N2)* The plan takes the list from the arm64 image's own sources, `Ubuntu2604-Arm64-Readme.md` and `build.ubuntu-26_04-arm64.pkr.hcl` (for example the toolcache, Homebrew, Swift, .NET, Java and PowerShell). It does not copy the x64 lists: Rust's `free-disk-space-linux.sh` marks `/usr/local/lib/android` and `/usr/local/.ghcup` as x86-only.
3. places the LXD pool as D6a says;
4. *(rev 2, R2)* applies a two-level guard on the pool's filesystem: below `FLOOR_GB` = **8** it fails with `::error::` before LXD starts; between 8 GB and `NEED_GB` = **16** (the top of F5's estimate) it writes `::warning::` and builds anyway;
5. samples free space every 30 s in the background and writes the minimum to the job summary.

*Why:* R1 is the largest unknown. A build that dies at 95 % with ENOSPC wastes an hour and says little; the sampler turns the first run into a measurement. *(rev 2, R2)* Rev 1's single 20 GB guard was to be "set from S2's measured peak", but S2 is the first run: if the image had less than 20 GB free, the guard would trip before anything was measured, and the run would teach only "below 20". With a soft band, a tight first run still builds and records its real minimum. 8 GB is below any plausible need (a 1 GB squashfs plus a 3.8 GB install tree alone come close to it), so a trip there means "it cannot fit", not "unmeasured". **If the floor trips on S2,** the run has measured the free space after the reclaim. The next step is a spec change: a longer reclaim list, or destructive mode, which drops the base-instance copy (D4). It is not a retry.

**D6a *(rev 2, S1)*. The LXD pool uses the `dir` driver, on the filesystem with the most free space.** `lxd init --auto` defaults to `dir` (canonical/lxd `lxd/main_init_auto.go`, main and stable-5.21) under `/var/snap/lxd/common/lxd/storage-pools/default` on the root filesystem. A loop-backed driver is ruled out, because its default size is "20% of the free disk space, with a minimum of 5 GiB and a maximum of 30 GiB" (Context7 `/canonical/lxd`), which is fatal here. If a filesystem other than `/` (for example `/mnt`) has more free space, the job creates `<fs>/lxd-pool` and initialises LXD with `lxd init --preseed`. The preseed holds what `--auto` would create, a `lxdbr0` bridge and a `default` profile whose root disk is on pool `default`, and makes that pool `driver: dir` with `config: {source: <fs>/lxd-pool}`. The `dir` driver's `source` is "Path to an existing directory" (LXD docs, *storage_dir*, via Context7). Otherwise the job runs `lxd init --auto`. The step prints the pool's `lxc storage show default`, and D6's guard measures that pool's filesystem. *Why:* the reviewer read the source and found that `--storage-pool` is refused with `dir`, so rev 1's "put the pool on the largest filesystem" had no mechanism. On `dir` there is no copy-on-write, so craft-providers' base-instance copy is a full copy. F5's estimate includes it.

**D7. LXD networking: add the DOCKER-USER ACCEPT rules of F4 for `lxdbr0` (iptables and ip6tables) when the `DOCKER-USER` chain exists, then check loudly.** *(rev 2, S2)* After this step, the job requires either that the `FORWARD` policy is `ACCEPT`, or that the `DOCKER-USER` rules for `lxdbr0` are in place (`iptables -C`). Otherwise it fails with `::error::LXD egress: FORWARD drops and no DOCKER-USER rule`. *Why:* F4. The rules touch only an ephemeral runner, and they leave Docker as it is. Rev 1 skipped silently when the chain was missing. A Docker on a future image that drops FORWARD without creating that chain would then cut the container's network, and the build would fail minutes later inside apt or pip with a misleading error. The check makes that a one-line failure before the build.

**D8. After the build, validate it with a new helper, `.github/scripts/native-snap-check.sh <snap> <arch> <version>`.** It requires all of:
- a complete squashfs (`unsquashfs -l` exits 0, the same test as `remote-build.sh`'s `snap_ok`);
- `meta/snap.yaml` with `name: frigate`, `version:` equal to `yq .version snap/snapcraft.yaml`, `architectures: [<arch>]` and `confinement: strict`;
- a size of at least `MIN_BYTES` (default 500 000 000; the arm64 snap is about 979 MB, F5).

It prints the size and the sha256, and exits non-zero with a one-line reason otherwise. *Why:* a wrong-arch, wrong-version or truncated file must fail the run, never become a hub candidate. A script gets hermetic tests; inline YAML does not.

**D9. The Launchpad path is kept unchanged.** `pr-build-snap.yml` still queues both archs on Launchpad for any PR touching `snap/**`, `spike/**` or `.github/**`, and `release-on-merge` still promotes amd64 to `latest/edge`. *Why:* it is the only Store path, and it may recover when the queue drains. Changing it is outside this wish. A PR's Launchpad check will keep timing out red while the queue is long (R5). Merging on lint-test alone, as on W-33, is his call per PR.

**D10. No Store upload from the native job.** *Why:* the hub runs a sideloaded file and needs no Store; an upload would put `SNAPCRAFT_STORE_CREDENTIALS` into a job that today holds no secret (G4); and D16 keeps arm64 off edge unless he releases it by hand. Moving the Store path to native builds is a follow-up (F-1 in §12), not this wish.

**D11. The run's outputs.** All of these carry the source commit:
- **Artifact** `frigate-<arch>-<sha>-run<run_id>`, holding the `.snap` and `<snap>.sha256` (a `sha256sum` line). `retention-days: 1`, `compression-level: 0`, `if-no-files-found: error`.
- **Attestation**: `actions/attest@v4` with `subject-path:` the snap and no predicate input. *(rev 2, S4)* With no predicate, "By default, this generates a SLSA build provenance attestation" (actions/attest README). That README says new code should use `actions/attest`; `attest-build-provenance` v4 is only a wrapper around it.
- **Job summary**: source sha, ref, arch, size, sha256, snapcraft and LXD revisions, the runner image (`$ImageOS`/`$ImageVersion`), build duration and minimum free disk.
- **When the build did not succeed**: the snapcraft log files, as an artifact with `retention-days: 3`. They are safe to keep because the job holds no secret. Its `path` is snapcraft's log directory and its files (`*.log`), and it can never match `*.snap` (D16).

*(rev 2, R3)* **The log upload must also run after a timeout or a cancel.**
- The `snapcraft pack` step (`id: pack`) gets a step-level `timeout-minutes: 270`. The job keeps `timeout-minutes: 300` as a backstop.
- The log upload's condition is `if: ${{ always() && steps.pack.outcome != 'success' && steps.pack.outcome != 'skipped' }}`, and the upload has its own `timeout-minutes: 10`.

The GitHub docs give these grounds:
- A job's `timeout-minutes` is the time "The maximum number of minutes to let a job run before GitHub automatically cancels it. Default: 360" (workflow-syntax reference, re-fetched 2026-12-10).
- `failure()` "Returns `true` when any previous step of a job fails", while `always()` "Causes the step to always execute, and returns `true`, even when canceled" (expressions reference, fetched 2026-12-10).
- A step's `timeout-minutes` is "The maximum number of minutes to run the step before killing the process" (workflow-syntax reference).

So `failure()` alone, rev 1's N15, misses a job-timeout cancel. `always()` covers the job timeout, a manual cancel and a failed pack alike. I did not find the docs saying how a step killed by its own timeout is reported (failed or cancelled), so the condition does not depend on it: `outcome != 'success'` holds in either case. The upload's own 10-minute limit answers the docs' warning that an `always()` step "could" hang the job. The 30 min between 270 and 300 is enough for the log upload and the summary.

*Why:* the summary and the artifact name let the controller see what to fetch. The attestation lets the laptop prove it (S3) without trusting the log. One day matches W-23's rule for a private-Store snap in a public repo. The logs matter most in the case rev 1 lost them, a runaway build (R7).

**D12. Permissions, at job level: `contents: read`, `id-token: write`, `attestations: write`, and nothing else. There are no `secrets.*` anywhere in the file. `concurrency: native-build-${{ inputs.arch }}-${{ inputs.sha }}`, `cancel-in-progress: false`. `timeout-minutes: 300` on the job and 270 on the pack step (D11).**
- *(rev 2, S4)* `artifact-metadata: write` is dropped. The actions/attest README says it is "necessary to create the artifact storage record", and the action emits that record only when `push-to-registry` is true; this job pushes to no registry. The README's required-permissions block lists it without that condition, though. **If S2 shows `actions/attest` refuses to run without it,** the plan adds it back, with that run as the reason.

*Why:* F7 names these permissions for attestation. With no secrets, W-31's rule holds trivially and its S2 count of allowed secret uses (6) is unchanged. The concurrency group stops a double dispatch of one commit from building twice. W-29 D9's objection to `timeout-minutes` (a timed-out build step skips the uploads after it) does not apply here: when the pack step times out there is no snap to upload, and the one upload that matters then, the logs, runs under `always()` (D11, *rev 2, R3*). 300 min frees the runner before GitHub's 6 h limit.

**D13. Tests, in the house style, red first.** *(rev 2: (a′), (c) and (e) changed, for R1, R3 and S3.)*
- (a) **`.github/scripts/w35-workflows.test.sh`**: a static yq test of `native-build.yml`, with rules N1… (§8).
- (b) **`.github/scripts/native-snap-check.test.sh`**: hermetic. It builds tiny real squashfs fixtures with `mksquashfs` (a good one, a wrong arch, a wrong version, a wrong name, devmode, a truncated file and an undersized one under `MIN_BYTES`) and asserts each verdict. No stubs, because the point is the real `meta/snap.yaml` read.
- (a′) *(rev 2, R1)* **`artifact-step.test.sh`** with rule A6 amended as D16 says, red first: with `native-build.yml` present and A6 unamended, the suite fails (the reviewer reproduced `FAIL - A6 exactly one upload-artifact uses …`, rc 1).
- (c) **`.github/scripts/w35-workflows.mutate.sh`**: mutants of the workflow, each of which must be killed by (a) or (a′):
  - drop the guard;
  - compare against `inputs.sha` where `github.sha` belongs;
  - add a `pull_request` trigger;
  - add a secret;
  - widen the permissions;
  - raise the snap's retention to 2 days (A6);
  - add a third `upload-artifact`, in `native-build.yml` or in any other workflow (A6);
  - point the log upload's path at `*.snap` (A6);
  - use `ubuntu-latest`;
  - drop the pack step's `timeout-minutes` (R3);
  - replace the log upload's `always()` with `failure()` (R3).
- (d) `lint-test.yml`'s `pull_request.paths` gains `.github/workflows/native-build.yml`. If W-31 has merged first, its `.github/workflows/**` already covers it and the explicit line stays harmless.
- (e) Lint: shellcheck 0.11 with CI's flags (`--severity=warning -x`, no exclusions for `.github/scripts`) on the new scripts. *(rev 2, S3)* **actionlint is dropped from the gate.**
  - It proves little here. actionlint v1.7.12 (2026-03-30), the latest release, knows no `ubuntu-26.04*` label, and with a `runs-on` that holds an expression it skips the label check entirely (`rule_runner_label.go`, as the reviewer read it). The labels are pinned by N3 instead.
  - It cannot be run as planned. In the reviewer's session, downloading and running its release binary on the laptop was denied by the permission classifier, so the plan cannot assume a worker may run it.
  - N1–N17 carry the gate. Adding actionlint as a pinned CI step is F-3, which needs his yes because it adds a CI tool.

*Why:* the existing `.github/scripts/*.test.sh` loop in lint-test runs (a), (a′) and (b) with no further wiring. W-29 and W-31 set the mutation standard.

**D14. The first live run builds main.** After his merge, the controller dispatches `native-build.yml` on `main` with `sha` = main's head. That head holds W-33 (f9d19b2) and W-35. Its arm64 snap is the hub candidate x4. *Why:* F8 rules out a pre-merge run, and main is exactly what the hub should run next. The run that proves the workflow and the run that builds the hub's snap are the same run.

**D15. Hub delivery stays the controller's, and the laptop check comes first.** On the laptop: `gh run download`, `sha256sum -c`, then `gh attestation verify <snap> --repo giaever-online-iot/frigate --signer-workflow giaever-online-iot/frigate/.github/workflows/native-build.yml --source-digest <sha> --source-ref refs/heads/main --deny-self-hosted-runners`. Then delete the artifact (`gh api -X DELETE repos/…/actions/artifacts/<id>`) and confirm it is gone. Only then, with his separate go, comes the `--dangerous` install on the hub (as x3), followed by `tests/hub/probe.sh`. *Why:* G2, and W-23's delete-after-download rule. The hub keeps x3 as the rollback revision.

**D16 *(rev 2, R1)*. W-23's rule A6 is amended narrowly, as part of this wish's build.** Today A6 requires exactly one `upload-artifact` use across all workflows, `pr-build-snap.yml: actions/upload-artifact@v7`, and `native-build.yml` adds two. The amended A6 allows exactly three uses and nothing else:
- `pr-build-snap.yml`'s one upload, with A1–A5 and A7 unchanged;
- `native-build.yml`'s snap upload, with `retention-days: 1`, `compression-level: 0` and `if-no-files-found: error`, whose path is the validated snap and its `.sha256`;
- `native-build.yml`'s log upload, with `retention-days: 3`, whose path is snapcraft's `*.log` files and contains no `.snap` pattern.

Every other A6 clause stays as it is: no local action (`uses: ./…`) in any workflow, and no file under `.github/actions` mentions `upload-artifact`. A new rule A10 pins the two native uploads' retention and paths. The header comment of `artifact-step.test.sh` names W-35 D16 as the reason.

*Why:*
- **Precedent.** A6 guards his W-23 trade-off: a private-Store snap in a public repo's artifact only by an explicit human act, for one day, deleted after download. His W-23 answers were Q7.a1 «1», the short-lived artifact deleted on download, and Q8.a1 «Re-run the same build once more, artifact step still on, I delete the copy when downloaded». A dispatch of `native-build.yml` is the same kind of act as applying the `snap-artifact` label (write access, on purpose, never automatic: D2), with the same one-day window and the same delete step (D15). So the amendment extends his rule to a second path; it does not loosen it.
- **Narrow.** It names the second path exactly and pins its retention, so A6 still catches any other upload anywhere (D13(c)'s mutants).
- **The logs carry no snap.** By path and by test.
- **Whose call.** Whether his W-23 answers cover a second path is a visibility judgement. The controller's rev-2 brief rules that the test change is in scope, with this reason. If the controller judges that he must be asked, the question is one line: allow native-build's one-day snap artifact (1, recommended), or encrypt the snap to a laptop-held key before upload (2: no public window, but a key to keep).
- **S7's amd64 artifact** *(N10)* falls under the same rule: one more one-day window, by the same kind of dispatch.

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
    permissions: { contents: read, id-token: write, attestations: write }            # rev 2, S4
    steps:
      - guard (D5; inputs via env)        - checkout@v7 (persist-credentials: false) + HEAD check
      - disk: df, reclaim (bytes logged), sampler (D6)
      - snapcraft 9.x/stable, lxd 5.21/stable, lxd init (dir pool, D6a), two-level disk guard (D6)
      - DOCKER-USER rules + fail-loud egress check (D7)
      - id: pack, timeout-minutes: 270: snapcraft pack --use-lxd --platform "$ARCH"   # rev 2, R3
      - native-snap-check.sh (D8) -> sha256 file
      - actions/attest@v4, subject-path: the snap (D11)                                # rev 2, S4
      - upload-artifact@v7: snap + .sha256, 1 day (D11, D16)
      - job summary (D11)
      - if: always() && pack not success/skipped, timeout-minutes: 10:
          upload-artifact@v7: snapcraft *.log, 3 days (D11, D16)                       # rev 2, R3
```

## 7. Behaviour

| Case | Result |
|---|---|
| Dispatch on `main`, `sha` = main head, arch arm64 | builds on `ubuntu-26.04-arm`; artifact, attestation and summary |
| `sha` ≠ the branch head (the branch moved, or a typo) | the guard fails in seconds, before checkout |
| Dispatch from a tag | the guard fails (`refs/heads/` only) |
| Free disk on the pool's filesystem below `FLOOR_GB` (8) after the reclaim *(rev 2, R2)* | `::error::` with the measured figure, before LXD starts any instance |
| Free disk between 8 and `NEED_GB` (16) *(rev 2, R2)* | `::warning::`, the build goes on, and the sampler records the real minimum |
| FORWARD drops and no DOCKER-USER rule is in place *(rev 2, S2)* | `::error::` before the build |
| snapcraft fails | red run; snapcraft logs kept for 3 days; no snap artifact |
| The pack step exceeds 270 min, the job exceeds 300 min, or someone cancels the run *(rev 2, R3)* | red or cancelled run; the log upload still runs (`always()`) |
| A snap built but wrong (arch, version, name, confinement, truncated or small) | `native-snap-check.sh` fails the run; no artifact and no attestation |
| Same commit and arch dispatched twice | the second waits in the concurrency group, then builds again (a new run id, so a new artifact name) |
| A PR, a push or a fork | no run |

## 8. Static test rules (`w35-workflows.test.sh`)

- N1: `on` has exactly one key, `workflow_dispatch`.
- N2: input `sha` is required with type string; input `arch` is a choice of exactly `arm64,amd64`, default `arm64`.
- N3: the job's `runs-on` maps arm64 to `ubuntu-26.04-arm` and anything else to `ubuntu-26.04`; no `-latest` string appears anywhere.
- N4: top-level `permissions` is `{}`, and the job's permissions are exactly the three of D12 *(rev 2, S4: was four)*.
- N5: no string in the file contains `secrets.`.
- N6: no `run` contains `${{ inputs.`, `${{ github.event.inputs.` or `${{ github.head_ref`; inputs reach scripts only through `env`.
- N7: the first step is the guard, and its script tests `GITHUB_SHA` against the input, `refs/heads/`, the 40-hex pattern, the arch value `arm64|amd64` *(rev 2, N6)* and `uname -m`.
- N8: checkout is `actions/checkout@v7` with `persist-credentials: false`, and a step after it compares `git rev-parse HEAD` with the input.
- N9: exactly one step runs `snapcraft pack`, with `--use-lxd` and `--platform`; no `--destructive-mode` appears anywhere.
- N10: `native-snap-check.sh` runs after `snapcraft pack` and before the attest and upload steps.
- N11: the upload has `retention-days: 1`, `compression-level: 0`, `if-no-files-found: error`, and its name contains the arch, `inputs.sha` and `github.run_id`.
- N12: `actions/attest@v4` attests the snap path, with no `predicate`, `predicate-path`, `predicate-type` or `push-to-registry` input *(rev 2, S4)*.
- N13: the job has `timeout-minutes: 300`; the step with `id: pack` has `timeout-minutes: 270` *(rev 2, R3)*; the concurrency group names arch and sha with `cancel-in-progress: false`.
- N14: `lint-test.yml`'s `pull_request.paths` covers `native-build.yml` (literally, or through `.github/workflows/**`).
- N15 *(rev 2, R3)*: the log upload's `if` is exactly `${{ always() && steps.pack.outcome != 'success' && steps.pack.outcome != 'skipped' }}`. It has `timeout-minutes: 10` and `retention-days: 3`, and its path names `*.log` files only, with no `.snap` in it.
- N16 *(rev 2, S2)*: the network step's script holds the fail-loud check: a FORWARD policy test, `iptables -C DOCKER-USER`, and `::error::`.
- N17 *(rev 2, R2)*: the disk guard's script holds `FLOOR_GB=8` with `::error::` and `NEED_GB=16` with `::warning::`.

*(rev 2, R1)* `artifact-step.test.sh` rule A6 as amended, and its new rule A10 (D16), are tested there, not here.

## 9. Acceptance steps (for the card)

- **S1 Agent:** the static gate is green.
  - `w35-workflows.test.sh` and `native-snap-check.test.sh` pass.
  - `w35-workflows.mutate.sh` kills every mutant.
  - `artifact-step.test.sh` passes with A6 amended and A10 *(rev 2, R1)*, and it failed on A6 before the amendment (the red run is recorded).
  - shellcheck 0.11 (`--severity=warning -x`) is clean. actionlint is not part of the gate *(rev 2, S3)*.
  - `w29-workflows.test.sh` and (when merged) `w31-workflows.test.sh` still pass.
  - lint-test is green on the PR.
- **S2 Agent:** after his merge, a dispatch on `main` with `sha` = main's head and arch arm64 finishes green on `ubuntu-26.04-arm`.
  - The summary gives the sha256, a size between 800 and 1200 MB, the source sha, the snapcraft and LXD revisions, the duration (under 300 min), the minimum free disk and the pool's filesystem.
  - *(rev 2, R2)* `NEED_GB` is set to the measured peak use plus 25 % in a follow-up commit, if that differs from 16 GB. `FLOOR_GB` stays at 8.
  - If the floor trips, S2 fails with the measured free space, and D6's next step applies (a spec change, not a retry).
  - If `actions/attest` refuses without `artifact-metadata: write`, that failure is recorded and D12's fallback applies.
- **S3 Agent:** on the laptop, S2's artifact is checked and then deleted.
  - The artifact holds exactly two files, the `.snap` and its `.sha256` *(rev 2, S5)*.
  - `sha256sum -c` gives OK, and `gh attestation verify` passes with the D15 flags.
  - *(rev 2, S5)* The same `gh attestation verify` **fails** with `--source-ref refs/heads/some-other-branch`, and **fails** with `--source-digest` set to main's parent. This shows that the ref and commit claims bind, so a build dispatched from a non-main branch cannot pass D15's hub check. It needs no extra run.
  - `unsquashfs -cat … meta/snap.yaml` shows `architectures: [arm64]` and the version.
  - The artifact is deleted, and `gh api …/actions/runs/<id>/artifacts` lists none.
- **S4 Agent:** a dispatch on `main` with a wrong `sha` (main's parent) fails at the guard step, in under 2 min, without starting LXD.
- **S5 Agent:** a file-list comparison of S2's snap with x3 (`unsquashfs -lls`, names and sizes). Every difference is explained by a commit between PR #18's head and main's head, or by the builder. The report is committed and noted on the card.
- **S6 Agent (needs his separate go for the hub):** the controller installs S2's snap on the hub with `--dangerous`, keeping x3 as the rollback. `tests/hub/probe.sh` gives 7 PASS, 0 FAIL, as for x3.
- **S7 Agent:** a dispatch with arch amd64 on the same sha finishes green on `ubuntu-26.04`, and its artifact passes S3's checks. This proves that the second runner mapping works, for the W-16 gate VM (amd64), and nothing goes to the Store. Its artifact is a second one-day window under D16 *(rev 2, N10)*, and it is deleted on download, as in S3.

None needs his eyes, ears, voice or fingerprint. S6 needs his go, as every hub deploy does.

## 10. Cost

- **Money:** 0. Standard GitHub-hosted runners are "free and unlimited on public repositories" (F1), and the arm64 one is a standard runner. Artifact storage is up to about 1 GB for at most a day per run.
- **Time:** one build is expected to take 45 to 150 min on 4 arm64 cores (not measured: R7), against a 15 to 22 day queue.
- **Build work:** one workflow (about 170 lines), one helper (about 60), three new test scripts, an amended A6 with a new A10 in `artifact-step.test.sh`, and a one-line path filter.

## 11. Risks and what is NOT PROVEN

- **R1. Disk (largest).** The free space of `ubuntu-26.04-arm` is undocumented beyond a 14 GB SSD (F1). The estimate is 11 to 16 GB (F5). *Mitigation:* D6's reclaim, two-level guard and sampler, and D6a's pool placement. *If it still does not fit:* first, destructive mode (no LXD image or container overhead) by a spec change (D4). Second, cut the build's footprint (the plan may set `SNAPCRAFT_…` to clean parts after prime, if snapcraft 9 allows it). Last, a larger runner, which costs money and is his decision.
- **R2. LXD networking on the runner.** F4's fix is documented, but it has not been tried on this image. D7's check makes a gap fail loudly *(rev 2, S2)*, and S2 proves it.
- **R3. A native build is not Launchpad's build.** The snapcraft revision may differ (Launchpad's own choice versus 9.3.0) and so may the LXD base image. *Mitigation:* the same archive and the same recipe; S5's file-list comparison; S6's hub probe. *Not proven:* bit-for-bit equality, which is not a goal.
- **R4. A private-Store snap in a public repo's artifact** for up to a day: the W-23 trade-off as he accepted it for `snap-artifact`, extended by D16. D15 deletes it right after download. *(rev 2, N8)* In addition, because the repo is public, the attestation goes to Sigstore's public-good instance. That is a permanent public entry naming the repo, the workflow, the commit and the snap's sha256, but none of its content. The repo and its commits are already public.
- **R5. The Launchpad check stays red** on every PR touching `.github/**`, `snap/**` or `spike/**` while the queue is long (D9). This wish's own PR is one of them.
- **R6. No pre-merge live run.** GitHub dispatches only workflows that exist on the default branch (F8), so the first live run comes after his merge (D14). A fix found then needs a new PR and merge; later fixes can be dispatched from their branch, since the file then exists on main. *Mitigation:* S1's static gate and mutants. The workflow holds no secret and cannot start on its own, so an unproven version on main harms nothing. *(rev 2, N9)* A pre-merge smoke run was considered: a temporary `pull_request` trigger running only the disk and LXD steps, with no artifact and no attestation, since a `pull_request` run uses the PR's own file. It is not taken. It would break D2's no-PR-trigger rule (and N1) for the life of the PR, and it would have to be removed again before merge, so the file that merges would not be the file that ran.
- **R7. Build time** is not measured (F6). The 300 min limit stops a runaway build.
- **R8. Image churn.** `ubuntu-26.04-arm` is new (GA 2026-09). An image update can change the preinstalled set D6 reclaims; the reclaim only deletes what exists, and the guard catches a shortfall.
- **NOT PROVEN, as well:**
  - That `snapcraft pack --use-lxd` runs as the runner user once it joins the `lxd` group within the same job. The plan chooses `sg lxd` or `sudo`, and S2 proves it.
  - *(rev 2, S1)* That the LXD snap can use a `dir` pool whose `source` is on `/mnt`, and whether the arm image has a `/mnt` with more space at all. If not, the pool stays on `/` (D6a), and S2 shows which happened.
  - *(rev 2, S1)* That craft-providers copies a base instance for each build. The reviewer believes so; I have not verified it, and F5's estimate assumes it does.
  - *(rev 2, R3)* How GitHub reports a step killed by its own `timeout-minutes`, as failed or as cancelled. The docs I read do not say, and D11's condition does not depend on it.
  - *(rev 2, N7: answered)* `mksquashfs` on lint-test's runner. snapd depends on squashfs-tools, and both 26.04 images configure snapd. The fixture test still fails loudly, never skips, if it is missing.

## 12. Follow-ups (not in this wish)

- **F-1.** Move the Store path off Launchpad: native builds of both archs, uploaded to `latest/edge/PR<N>` from a job that takes the Store credential through `env` only (W-31). Needs its own wish and his words. *(rev 2, N11)* That wish should attest in a second job that alone holds `id-token: write`, so the job running third-party build code (npm and pip inside LXD) never holds the OIDC capability. Here the value is low, because the build runs inside LXD and gets no runner environment.
- **F-2.** A Launchpad-queue-aware skip, or a lower priority for `pr-build-snap` while the queue is long, so PRs are not red for hours (R5).
- **F-3.** actionlint as a pinned CI step in lint-test for every workflow, with a `.github/actionlint.yaml` listing the 26.04 labels. It needs his yes because it adds a CI tool, and D13(e) leaves it out of this wish *(rev 2, S3)*.

## 13. Calls I made (for the reviewer)

My calls:
- the dispatch-only trigger (D2) and the amd64 option in the same file (D2, S7);
- the pinned snapcraft and LXD tracks (D4);
- the disk guard: an 8 GB floor and a 16 GB warning (D6, *rev 2*);
- the 270 min step limit and the 300 min job limit (D11, D12);
- no Store upload (D10);
- the first run is on main and builds the hub candidate (D14).

None of them seemed to be his to make: none changes what reaches the hub or the Store, and his hub go (S6) stays separate.

*(rev 2, R1)* One judgement touches his W-23 decision: D16 extends his one-day public-artifact rule to a second, dispatch-started path. The controller's rev-2 brief puts the test change in scope. D16 records the precedent and the one-line question to put to him if the controller judges it his. **There is no open question for him in this spec.**

## 14. Change log

**Rev 2 (2026-12-10)**, for the rev 1 review (2dceb58, revise). Each reviewer claim was re-checked in its source before it was taken:
- **R1 (A6 red):** D1 corrected; D16 added (A6 amended to exactly three named uses, a new A10, his W-23 Q7.a1 and Q8.a1 as precedent); D13(a′) and its mutants; S1. Re-checked: `artifact-step.test.sh` lines 62–76 assert exactly one `upload-artifact` use across all workflows.
- **R2 (guard bootstrap):** D6 now has a two-level guard (an 8 GB fail and a 16 GB warning) instead of one 20 GB guard; F5 gives the 11–16 GB estimate; §7, N17 and S2 updated, including what S2 does if the floor trips.
- **R3 (logs lost on timeout):** D11 adds a 270 min step limit on pack and an `always()`-based log upload with its own 10 min limit; D12, N13, N15, two mutants and §7 updated. Re-checked in the GitHub docs: a job timeout cancels; `failure()` is about failed steps; `always()` runs "even when canceled"; a step's limit "kills the process" (how that step is then reported is not documented, and the condition does not depend on it).
- **S1 (pool mechanism):** D6a: the `dir` driver, a preseed with `source` on the larger filesystem, otherwise `--auto`. Re-checked: LXD stable-5.21 `main_init_auto.go` lines 28–30 and 58–59, and the LXD docs on the dir `source` option. The `/mnt` placement and the base-instance copy are NOT PROVEN.
- **S2 (silent skip):** D7's fail-loud egress check; N16; §7.
- **S3 (actionlint):** dropped from the gate, with its reasons; F-3 reworded. Not re-run: the reviewer's permission denial is a fact of its session, not a claim to check.
- **S4 (permissions):** `artifact-metadata` dropped, with a fallback if S2 shows it is needed; `actions/attest@v4` instead of the wrapper. Re-checked in the actions/attest README: default SLSA provenance; the permission serves the storage record. The README also lists it in its required block without a condition, hence the fallback.
- **S5 (acceptance):** S1 adds artifact-step; S3 adds the exactly-two-files check and the negative `--source-ref` and `--source-digest` verifications.
- **Notes:** N1 (D3's reason; F1), N2 (D6 reclaim list from the arm sources; bytes logged), N3 (G2: online verification), N4 (F2 citation), N5 (F5: hard links; the estimate), N6 (D5: the arch check), N7 (F1; NOT PROVEN answered), N8 (R4: Sigstore entry), N9 (R6: the smoke run considered), N10 (S7 under D16), N11 (F-1).
