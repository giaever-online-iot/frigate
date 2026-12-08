# W-29 Design Spec — CI remote build: fetch the built snaps ourselves, bounded, instead of snapcraft's broken two-file download

**Date:** 2026-12-08
**Status:** draft for review (controller review first, then the maintainer).
**Class:** bounded. Only `.github/**` and its tests change; no `snap/**` change, so the snap built from this branch is main's snap.
**Branch:** `spec/w29-download-stall`, off `origin/main` at `a5b18d4` (W-27 and W-28 merged).
**The maintainer's word:** W-28 Q3, 2026-12-08, option 1: «Fix the CI download first». The fix comes first; then one pull-request build brings the hub an arm64 snap that holds W-27 and W-28.
**Evidence base:** the job logs of runs 47813691038, 47859595923, 47861497661 and 47921161300 (both attempts), fetched with `gh api repos/<repo>/actions/jobs/<job>/logs`; the job log of run 43838113093 (PR #10, which dumped a snapcraft log file); the snapcraft 9.2.2 source as installed (`/snap/snapcraft/19607/lib/python3.12/site-packages/`, craft-application 7.4.1, cited as `ca/`), compared with 9.3.0 (craft-application 7.5.1); a local reproduction that runs snapcraft 9.2.2's own downloader (§3.3); and three read-only probes of Launchpad (§3.4). Launchpad owner and project names are written `<owner>` and `<project>` here.

## 1. Problem

Every two-arch PR build since 2026-12-07 built both archs on Launchpad, then lost one of them in the download back to the runner, after a wait of up to 2 h. A rebuild of the lost arch starts only if the previous attempt's duration still fits in `BUILD_BUDGET` (18000 s). It fitted in three runs and did not fit in W-28's two, so arm64 is missing from main's build. It is also missing from latest/edge, because release-on-merge promotes only what the PR channel holds. Run 47921161300's first attempt also overran the budget by 3528 s, because `--launchpad-timeout` bounds only the wait for Launchpad, not the download. GitHub's 6 h job limit then killed the job during the amd64 upload.

## 2. Evidence (from the job logs)

All times are UTC. "Drain" is the time from `Downloading 2 files (--->)` to the error. Expected size = bytes read + bytes "more expected".

| Run (job) | Attempt | Launchpad: start → both Succeeded | Drain | Arrived whole | Broken (bytes read / expected) | Then |
|---|---|---|---|---|---|---|
| 47813691038 (146610307144) | 1, amd64+arm64 | 11:48:46 → 12:27:40 (39 min) | 12:27:43 → 12:28:40, **57 s** | arm64 (978.6 MB) | **amd64**: 771 128 / 1 180 102 656 | attempt 2 rebuilt amd64; its single-file download took 13:05:39 → 14:11:03 (65 min) and arrived whole; then the *build-log* fetch hit `SSLEOFError`, which the script already tolerates |
| 47859595923 (146769785599) | 1 | 15:53:57 → 16:48:55 (55 min) | 16:48:57 → 17:25:30, **36 min 33 s** | amd64 | arm64: 98 304 / 978 567 168 | attempt 2 rebuilt arm64; single-file download 18:16:58 → 18:19:16 (2 min 18 s), whole; revisions 31 and 32 |
| 47861497661 (146776497585) | 1 | 16:03:24 → 17:19:43 (76 min) | 17:19:45 → 17:35:48, **16 min 3 s** | amd64 | arm64: 102 400 / 978 579 456 | attempt 2 rebuilt arm64; single-file download 18:33:31 → 19:33:59 (60 min 28 s), whole; then the build-log `SSLEOFError`; revisions 33 and 34 (W-27) |
| 47921161300 #1 (146984215449) | 1 | 21:17:49 → 02:16:36 (**4 h 59 min**) | 02:16:39 → 03:16:36, **59 min 57 s** | amd64 | arm64: 102 400 / 978 563 072 | the attempt took 21528 s, which is more than the 18000 s budget, so no rebuild; the job was cancelled by the 6 h limit at 03:17:34, during the amd64 upload |
| 47921161300 #2 (147180535860) | 1 | 03:21:43 → 04:26:31 (65 min) | 04:26:35 → 06:27:20, **2 h 0 min 45 s** | amd64 | arm64: 102 400 / 978 542 592 | the attempt took 11137 s, so no rebuild (11137 + 15 + 11137 > 18000); amd64 uploaded as revision 35 (W-28) |

Earlier two-arch runs broke the same way: PR #9 (arm64, 763 316 bytes read) and PR #10 (amd64, 578 594 bytes read); see the W-24 spec §1. **So all 7 two-file downloads that CI has run broke, and all 3 single-file artifact downloads arrived whole.** Every CI run used snapcraft **9.2.2** (`snapcraft 9.2.2 from Canonical** installed`), not 9.2.1 as the card says.

Two of the card's facts need correcting (§11). **It is not only arm64:** in run 47813691038 amd64 broke and arm64 arrived whole. **And it is not a hang of the broken file:** the wait is the *other* file downloading slowly (§3.2).

## 3. Root cause

### 3.1 The code (ca/services/request.py, `RequestService.download_files_with_progress` and `download_chunks`)

```python
downloads.add(self.download_chunks(url, path))       # one generator per file
...
sizes = [next(dl) for dl in downloads]               # (1) opens EVERY connection: GET, stream=True, headers read
...
for dl in downloads.copy():
    for chunk_size in dl:                            # (2) drains ONE file to the end...
        progress.advance(chunk_size)
    downloads.remove(dl)                             #     ...then the next
```

`download_chunks` calls `self.get(url, stream=True)` with **no timeout** (requests' default is to wait for ever), and `iter_content(None)`. `fetch_artifacts` (`ca/services/remotebuild.py:210`) passes every build's artifacts to this one call. With two archs:

1. At (1), snapcraft opens both connections and reads both headers.
2. At (2), it reads file A to the end. File B's connection stays open but unread: the kernel's receive buffer fills (≈100 KB; this is the "98 304 / 102 400 bytes read" of 5 runs) and the server's sends block.
3. The server side drops B's stalled connection at some point. Its timeout is not visible from the runner; in run 47813691038 it dropped within 57 s.
4. When A is complete, snapcraft reads B, gets what the buffer holds, and fails with `ChunkedEncodingError(... IncompleteRead ...)`. The exception skips the `else:` branch that would run `builder.cleanup()` (`ca/commands/remote.py:163-182`).

So the 16 min to 2 h "hang" is **file A downloading slowly**, and file B was already lost. Which arch is A depends on set iteration order (arm64 was A once, amd64 four times). The time is set by Launchpad's librarian throughput, which in these logs ranged from about 17 MB/s (978.6 MB in 57 s) to about 0.16 MB/s (1.18 GB in 2 h 0 min 45 s).

### 3.2 Not fixed upstream

`services/request.py` is byte-identical in craft-application 7.4.1 (snapcraft 9.2.2) and 7.5.1 (snapcraft 9.3.0, latest/stable today), and the same loop is on craft-application's default branch as fetched today. Upstream issue canonical/craft-application#993 (open, January 2026) reports the same `ChunkedEncodingError` from rockcraft with 6 files and asks for retries; it does not name the sequential drain. Upgrading snapcraft therefore does not help.

### 3.3 Local reproduction (run, not just read)

A throttled local HTTP server sends 8 MB per request at 1 MB/s and closes a connection whose send blocks for 3 s. snapcraft 9.2.2's own `RequestService` was run under the snap's Python (`/snap/snapcraft/19607/bin/python`):

- `download_files_with_progress` with two URLs: `ChunkedEncodingError: ('Connection broken: IncompleteRead(1835008 bytes read, 6164992 more expected)'...)` after 8.1 s. arm64 arrived whole (8 000 000 bytes) and amd64 did not. The server logged `amd64.snap dropped after 1835008 bytes: TimeoutError`.
- The control, `download_with_progress` called once per file: both arrived whole.
- The control, two `curl` processes in parallel: both arrived whole (`200 8000000` each).

This confirms the mechanism. It does not prove the librarian's exact drop rule, which cannot be seen from outside.

### 3.4 Launchpad facts this design relies on (three read-only probes, 2026-12-08)

- **Anonymous access works.** The recipe left by run 47861497661's attempt 2 (not cleaned up, because of the build-log error) answered `GET https://api.launchpad.net/devel/~<owner>/<project>/+snap/<build-name>/builds` without credentials: `arm64  Successfully built  <self_link>`. `GET <self_link>?ws.op=getFileUrls` returned the `.snap` URL. `curl -I -L` on that URL gave `303` to `https://launchpadlibrarian.net/<n>/frigate_0.18.2_arm64.snap`, then `200`, `Content-Length: 978587648`.
- **No resume.** The librarian sends `Accept-Ranges: none`, and a request with `Range: bytes=1000-1099` got `200` with the full body. A retry therefore always starts from byte 0.
- **Slow per connection.** A 15 s sample from the laptop got 114 KB/s.
- **Where the build name comes from.** snapcraft writes it on every attempt to its own log file, at debug level, before the push (`ca/services/remotebuild.py:333`): `Using https url for public repository: ParseResult(scheme='https', netloc='<user>:<token>@git.launchpad.net', path='/~<owner>/<project>/+git/<build-name>', ...)`. The format was confirmed in run 43838113093's dumped log (line 981). The netloc holds a git access token that expires after 300 s (`remotebuild.py:303`). The console output carries the path too, as git's `To https://git.launchpad.net/~<owner>/<project>/+git/<build-name>` and Launchpad's merge-proposal hint, but in 6 of 7 attempts only: run 47813691038's attempt 1 printed neither. The log file's path is printed on the console as `Logging execution to '<file>'`.
- The recipe for build `<build-name>` lives at `~<owner>/<project>/+snap/<build-name>`, the git path with `+git` replaced by `+snap`. This was seen in every `Downloading https://launchpad.net/~<owner>/<project>/+snap/<build-name>/+build/<n>/+files/...` line.

## 4. What the fix must keep (from the brief and W-24)

- Partial-tolerant: `remote-build.sh` exits 0 always, and the completeness gate downstream decides (W-24 D8).
- A genuine single-arch build failure (`Stopped`) stays tolerated and is never rebuilt (W-24 D5).
- It never makes a passing build fail. Wherever the new path cannot work, it falls back to today's behaviour.
- A truncated or corrupt file never reaches `snapcraft upload` (`prune_corrupt` and `snap_ok` stay).
- Nothing that is not a validated snap is written into the project dir, because snapcraft would commit and push it (W-24 D5a).
- No credential is ever printed (the repo and its CI logs are public).

## 5. Approaches weighed

| | Approach | Verdict |
|---|---|---|
| (a) | A stall timeout on snapcraft's download: a setting, or a watchdog that kills it when the file stops growing | **Rejected.** snapcraft has no download timeout setting (§3.1). A growth watchdog watches the wrong thing: file A grows the whole time, and file B is already dead but is never read until A ends, so no growth signal separates "waiting its turn" from "lost". A short whole-download time limit would end the wait sooner. But it would also kill healthy slow downloads (1 GB took 60 to 120 min in 3 of these runs), and every attempt would still end in a full rebuild of the lost arch, which costs another Launchpad build of about 40 to 75 min. |
| (b) | Fetch the finished build's files ourselves: curl, a stall timeout, retries, no rebuild | **Chosen** (D2–D7). It removes the cause (one connection per file, each one read as it arrives), and a broken transfer is retried in seconds without a new build. No credentials are needed (§3.4). |
| (b′) | One snapcraft process per arch, so each process downloads one file | Rejected. It doubles the Launchpad repositories and recipes and needs a project-dir copy per arch so that the build ids differ. It rewrites the attempt loop and most tests. snapcraft's single-file download still has no stall timeout. |
| (b″) | Upgrade snapcraft | Rejected: 9.3.0 has the same code (§3.2). |
| (c) | A `timeout-minutes` on the job or step | Rejected (D9). It does not keep a run alive; the budget bound in D6 does. |
| (d) | `BUILD_BUDGET` accounting so that attempt 2 always fits | Taken in part (D6). The fetch is now inside the budget. The rebuild rule is unchanged, but with (b) a rebuild is needed only after a real build failure on Launchpad or a fetch that fails all its tries. |

## 6. Decisions

**D1 (finding). The cause is snapcraft's sequential drain of pre-opened connections (§3.1), not the network and not arm64.** Every two-file download breaks once file A takes longer than the server tolerates an idle connection. *Why it binds:* it rules out the fixes that only shorten the wait (a, c), and it means attempt 1 of every two-arch build loses an arch today.

**D2. `remote-build.sh` fetches the artifacts itself; snapcraft only builds and monitors.** When an attempt reaches snapcraft's `Fetching build artifacts...` line, the script finds the artifact URLs (D4). If it finds them, it stops snapcraft (D3) and downloads every missing requested arch that Launchpad built (D5). *Why:* it is the only option that removes the cause and turns a broken transfer into a re-fetch of seconds or minutes instead of a rebuild of about an hour (§5).

**D3. snapcraft is stopped only after the URLs are in hand. If they are not, snapcraft goes on as today.** The script watches snapcraft's output line by line as it streams. Only snapcraft's own process, by the PID the script started it under, gets `SIGTERM`; snapcraft has no `SIGTERM` handler, so it ends at once and skips its cleanup. If snapcraft has already exited (a fast download), nothing is signalled. If the URLs cannot be found (no path, an API error, or `jq` or `curl` missing), the script prints `::warning::could not resolve the artifact URLs (<reason>); snapcraft fetches them` and leaves snapcraft to download, with today's behaviour, bounded by D6. *Why:* the new path can only add. The worst case is today's case, now with a hard time limit.

**D4. The URLs come from Launchpad's anonymous API, found from the build's path in snapcraft's own output.**
1. The path `/~<owner>/<project>/+git/<build-name>` is taken from the attempt's snapcraft log file, named by its `Logging execution to '<file>'` line: the `path='...'` field of the `Using https url for public repository:` line. If that is missing, it is taken from the console's `To https://git.launchpad.net/~...` or merge-proposal line. The extraction is a strict pattern that keeps only `~<owner>/<project>/+git/<build-name>` (characters `[A-Za-z0-9.+_-]` per segment, and `<build-name>` must start with `snapcraft-`). **The matched line is never printed, logged or stored**, because its netloc holds a git access token (§3.4).
2. `GET https://api.launchpad.net/devel/~<owner>/<project>/+snap/<build-name>/builds`. For each entry with `buildstate == "Successfully built"` whose `arch_tag` is requested and still missing: `GET <self_link>?ws.op=getFileUrls`, and keep the URL ending in `.snap`.
3. Each API call: `curl --fail --silent --show-error --max-time 60`, up to 3 tries.

*Why:* no credentials are needed (verified, §3.4). It is exact: the name is snapcraft's own, and there is no hash to replicate. It is pure `curl` and `jq` (both on the runner image), so it can be tested with stubs in the house style. The log file is the primary source because the console lines were missing in 1 of 7 attempts.

**D5. One curl per arch, all in parallel, each with a stall limit, validated, retried from byte 0.**
- `curl --fail --location --silent --show-error --speed-limit "$FETCH_STALL_RATE" --speed-time "$FETCH_STALL_SECS" --max-time <budget left> -o <tmp>`. `<tmp>` is outside the project dir, in the script's own temp dir. curl fails on a body shorter than its `Content-Length` (exit 18), and that is the idle-drop case.
- Accept a file only if curl exits 0 **and** `snap_ok` passes; then `mv` it to `./<file name from the URL>`. A partial file that snapcraft left under that name is removed first.
- Up to `FETCH_ATTEMPTS` tries per arch. Each try starts from byte 0 (no `-C -`: the librarian ignores ranges, §3.4), after `RETRY_DELAY`, and only while at least 1 s of budget is left.
- Defaults: `FETCH_STALL_RATE=10240` (B/s), `FETCH_STALL_SECS=300`, `FETCH_ATTEMPTS=3`. They are validated by `int_or_default` like the existing variables.
- One line per try: `fetch <arch> try <k>/<n>: ok in <s>s (<bytes> bytes)` or `... failed: curl exit <c>` (the URL may be printed; it holds no secret).

*Why:* parallel, because the librarian is slow per connection (§3.4) and the two files then take the time of the slower one, not the sum. The stall limit is 16 times below the slowest healthy rate in these logs (about 163 KB/s), and 5 min allows for a pause. Today's failure (an idle drop) shows as a curl error within seconds, so a re-fetch starts at once.

**D6. The fetch and the whole snapcraft process are inside `BUILD_BUDGET`.** Each curl's `--max-time` is the budget left when that try starts. snapcraft runs under `timeout -s TERM <left + 60>`, so even the fallback download of D3 ends by then. snapcraft's own `--launchpad-timeout=<left>` still fires first in the deadline case and keeps its exit 75. The remote-build step therefore ends within about `BUILD_BUDGET + 60 s`, plus seconds for validation. With today's 18000 s budget that leaves at least 59 min of the 6 h for setup (about 1 min) and the uploads (about 13 to 18 min per arch in these logs). The rebuild rule of W-24 D6 is unchanged; an attempt's `took` now includes the fetch. *Why:* run 47921161300 #1 ended its build step at 21528 s, because nothing bounded the download, and it died in the upload (§2). W-24 §6 had assumed "the last push and fetch (minutes)", and that assumption was wrong.

**D7. How an attempt that the script stopped is classified.** If the script stopped snapcraft (D3), or `timeout` ended it (exit 124), the attempt goes down the existing non-75 path: `prune_corrupt`, then `rebuild_archs` from the last `Succeeded:` line. An arch that Launchpad built but that no fetch try delivered is rebuilt if the budget fits. An arch Launchpad reported `Stopped` is never fetched (D4 keeps only `Successfully built`) and never rebuilt. Exit-75 handling (W-24 Amendment 1, D12) is unchanged. *Why:* it reuses the tested decisions and keeps the promises in §4.

**D8. Rejected: (a), (b′), (b″).** The reasons are in §5.

**D9. Rejected: `timeout-minutes` (option c).** A job-level limit only moves GitHub's 6 h kill earlier. A step-level limit on the build step would end the step without writing `snaps=`. The upload step's condition `steps.build.outputs.snaps != '0'` is *true* for an empty value, so it would then upload whatever `*.snap` files exist, unvalidated. D6 is the bound instead, and GitHub's 6 h remains the outer backstop. (The condition's latent hazard is recorded as follow-up F2.)

**D10. Launchpad cleanup is not added.** A stopped snapcraft skips `cleanup()`, so the recipe and the git repository of each attempt stay on Launchpad. Every failed attempt leaves them today too, and snapcraft deletes a same-named recipe when it starts. Deleting them needs credentials, which this design otherwise avoids. *Why:* it keeps the change credential-free; the leftovers are public copies of an already public source. Follow-up F3.

**D11. Tests in the house style, red first, with mutants** (§8). *Why:* it is the W-24 standard; `remote-build.mutate.sh` already guards 22 decisions.

**D12. The follow-on build is this fix's own pull request.** It is opened off main with the `snap-artifact` label set at creation (`pull_request` runs read the labels at event time; `labeled` is not a trigger). It changes `.github/**`, so `pr-build-snap` runs with the new script and builds both archs of main's unchanged `snap/**`, which holds W-27 and W-28. Its run is the live proof of D2–D7 (§9). Its arm64 artifact is what the controller sideloads on the hub (W-27); the hub step is the controller's. When the maintainer merges the PR, release-on-merge promotes the PR channel to latest/edge, and that channel then holds arm64 too. *Why:* one PR does both jobs, and the brief asks for one.

**D13. No snap version bump and no `snap/**` change.** *Why:* the fix is CI-only. The PR's snaps are main's snap; only the Store revision numbers are new.

## 7. Behaviour after the change

| Case | Today | After |
|---|---|---|
| Both archs built, two-file download (every two-arch build) | one file lost after 16 min to 2 h; rebuild if the budget fits, else missing | snapcraft is stopped at `Fetching`; both files are fetched in parallel; attempt 1 completes, with no rebuild |
| A fetch is cut (idle drop, reset) | n/a | that arch is re-fetched from byte 0 at once, up to 3 tries |
| A fetch stalls (open socket, no data) | snapcraft waits for ever | curl gives up after 300 s below 10 KB/s; re-fetch |
| All fetch tries fail for an arch | n/a | the existing rule: rebuild if Launchpad built it and the budget fits |
| An arch `Stopped` on Launchpad | kept missing, tolerated | same |
| URLs cannot be resolved | n/a | warning; snapcraft downloads as today, bounded by D6 |
| Launchpad queue takes ~5 h (47921161300 #1) | the download overran the budget by 1 h; the job died mid-upload | the fetch gets only what is left of the budget; what does not arrive is missing; the step ends by about 18060 s; uploads and the gate run |
| Exit 75 (any) | W-24 rules | unchanged |

## 8. Tests (`remote-build.test.sh`, `remote-build.mutate.sh`)

**Stubs** (no network, as now):
- `snapcraft`: new modes print `Logging execution to '<file>'` and write that file with a `Using https url for public repository: ParseResult(scheme='https', netloc='user:SECRET-TOKEN@git.launchpad.net', path='/~owner/project/+git/snapcraft-frigate-<id>', ...)` line. Each mode also prints the push lines (or omits them), the state lines, and `Fetching build artifacts...`. It then blocks in a real wait (not the `sleep` stub) "downloading", writes a partial `frigate_*_<arch>.snap`, and records in `$work/stopped` that it got `SIGTERM`. Variants: no path anywhere; the path only on the console; snapcraft finishes its download before it can be stopped.
- `curl`: it answers the API URLs from JSON fixtures (builds with `Successfully built` or `Failed to build`, and `getFileUrls`). For file URLs, per-arch modes: `ok`, `cut` (writes part, exit 18), `stall` (exit 28), `corrupt` (exit 0, bad content), `ok-after-<k>`. It ignores `Range` and `-C` (it writes the full body, as the librarian does). It records each call's arguments and start/end order in `$work/curl`, and advances the fake clock by `STUB_FETCH_COST`.
- `timeout`: real, with a test-only grace (`TIMEOUT_GRACE`, default 60) so that a hang test ends in seconds.

**Red first.** On the main script these fail: "two archs built: 1 snapcraft call, snaps=2, snapcraft stopped, both fetched by curl"; "a cut fetch is re-fetched, no rebuild"; "fetch uses `--speed-limit`/`--speed-time` and `--max-time` ≤ budget left"; "no output line contains `SECRET-TOKEN`"; "the fallback download ends by the budget".

**Cases** (beyond the existing ones, which keep passing; some get a fetch-capable mode):
1. Both built: 1 snapcraft call; snapcraft stopped; both archs fetched; snaps=2; no rebuild; no stray file in the project dir at any call; temp files removed.
2. A cut on try 1: re-fetched on try 2; one snapcraft call.
3. A stall on every try: 3 tries; then the arch is rebuilt (new build id, D7); budget respected.
4. A corrupt body (curl exit 0): rejected by `snap_ok`, never moved into place; re-fetched.
5. `Stopped: amd64; Succeeded: arm64`: only arm64 is fetched (the fixture's amd64 build is `Failed to build`); amd64 is not rebuilt; exit 0.
6. The path only on the console (log file without it): resolved. The path nowhere: warning; snapcraft is not stopped; today's behaviour (the old `cut` case).
7. API error (curl exit 22 on `/builds`) after 3 tries: warning, fallback.
8. snapcraft fetched everything before the stop: nothing is signalled; nothing is re-fetched.
9. Budget: with little budget left, `--max-time` equals the budget left; at 0 left, no try starts. A fallback snapcraft that never ends is ended by `timeout` at budget + grace.
10. Secrets: `SECRET-TOKEN` appears in no output line and in no file the script writes.
11. Parallel: the stub records overlapping starts: the second fetch starts before the first ends.
12. Input guard: `FETCH_ATTEMPTS`, `FETCH_STALL_RATE` and `FETCH_STALL_SECS` with bad values warn and use the defaults.

**New mutants** (each must turn the suite red, as M1–M22 do): never stop snapcraft; stop it before the URLs are resolved (the fallback is lost); serial fetch; drop `--speed-limit`/`--speed-time`; `--max-time` the whole budget instead of what is left; unbounded fetch tries; skip `snap_ok` on a fetched file; download into the project dir; add `-C -`; fetch `Stopped`/failed builds too; print the matched push-URL line; drop the `timeout` wrapper; take the first `Succeeded` line instead of the last after a stop.

## 9. Acceptance steps (proposed; agent steps, none needs the maintainer's eyes)

- **S1** Agent: `bash .github/scripts/remote-build.test.sh` fails on `origin/main`'s `remote-build.sh` in the new cases (§8 "Red first") and passes on the branch, every case green.
- **S2** Agent: `bash .github/scripts/remote-build.mutate.sh` reports every mutant killed: M1–M22 and the new ones.
- **S3** Agent: the PR's `lint-test` run is green (shellcheck on the changed scripts included).
- **S4** Agent: the PR's `pr-build-snap` run, attempt 1: the log shows `Fetching build artifacts...`, then the script stopping snapcraft and fetching both archs itself (`fetch amd64 ... ok`, `fetch arm64 ... ok`), `valid snaps after attempt 1: 2/2`, no rebuild, and the step ends before `BUILD_BUDGET + 60 s`. If Launchpad itself fails or times out a build, that is recorded and not counted against the fix.
- **S5** Agent: both archs are uploaded to `latest/edge/PR<N>` (two `Revision ... created` lines), and the `snap-artifact` artifact holds both `.snap` files. The arm64 file's size and sha256 are recorded on the card, and `unsquashfs -l` passes on it.
- **S6** Agent: the PR run's log contains no Launchpad token: `grep -c '@git.launchpad.net'` and `grep -c "netloc='"` over the build step's output are 0.

## 10. Timing (6 h = 21600 s)

- Typical, from these runs: Launchpad 39 to 76 min, then a parallel fetch at the slower of two librarian rates. From the logs that is 1 to 120 min for a 1 GB file; a re-fetch adds at most one more such time. Then 2 uploads of about 15 min each. That is about 1.5 to 4.5 h, inside 6 h, with no rebuild.
- Worst case: the step ends by about 18060 s; uploads and the gate take about 36 min more; the job ends by about 5 h 38 min.
- Today's two-arch run (47921161300 #2) would have been: 65 min of Launchpad, then about 2 h for both files in parallel (amd64, the larger, took 2 h at 0.16 MB/s in that run), then about 30 min of uploads, ≈ 3 h 40 min with both archs, against 3 h 20 min and arm64 missing.

## 11. Records to correct

- W-29 card, Facts: "the truncated arm64 .snap is discarded; amd64 always arrived whole": in run 47813691038 amd64 was cut and arm64 arrived whole. "after hanging 1 to 2 hours": the wait was 57 s to 2 h, and it is the other file's download, not a hang (§3.1).
- W-29 card and the W-24 spec: "snapcraft 9.2.1": CI ran 9.2.2. The `--recover` defect W-24 found is unaffected.
- W-28 F2 ("IncompleteRead at ~100 KB, then a 1–2 h hang"): the order is the reverse. The wait comes first (file A), and the error is reported when B is finally read.
- W-24 spec §6 "plus the last push and fetch (minutes)": the fetch took up to 2 h; D6 now bounds it.

## 12. NOT PROVEN (and what would prove it)

- The librarian's exact rule for dropping a stalled connection: not visible from outside. The design does not depend on it, because it never leaves a connection unread.
- That parallel fetches are faster than serial on the runner: inferred from per-connection rates (§3.4). S4's timings will show it. Serial would still be correct, only slower.
- That the log-file path line is present in every 9.2.2 attempt: read in the source (`remotebuild.py:333`, an unconditional `emit.debug` that craft-cli always writes to the log file) and seen in one dumped log. Cases 6 and 7 cover its absence, and S4 shows it live.

## 13. Follow-ups (not in this wish)

- **F1** (pre-existing, security): the `Dump snapcraft log on build failure` step prints the whole snapcraft log, including the push URL's netloc with a Launchpad git access token, into the public job log and the PR comment. Run 43838113093 line 981 shows it. The token expires 300 s after creation, so a dump happens after it is dead, but the step should redact `netloc='...'` and `//...@` anyway.
- **F2** (pre-existing): the upload condition `steps.build.outputs.snaps != '0'` is true when the build step wrote no output. Use `!= '' && != '0'`, or fail closed.
- **F3**: stopped and failed attempts leave Launchpad recipes and repositories behind (D10); a periodic cleanup with credentials could remove them.
- **F4** (outward-facing, needs the maintainer's go): add the root cause (§3.1, §3.3) to canonical/craft-application#993.
