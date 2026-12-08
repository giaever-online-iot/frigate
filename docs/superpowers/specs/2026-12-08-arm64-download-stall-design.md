# W-29 Design Spec — CI remote build: fetch the built snaps ourselves, bounded, instead of snapcraft's broken two-file download

**Date:** 2026-12-08
**Status:** rev 4, for re-review. Rev 1 (`fd9070d`) was reviewed `approve_with_changes` (W-29 A1: I1–I4, m1–m10). Every change in rev 2 (`7a04a9c`) is marked *(rev 2)*; the reviewer re-checked rev 2 and approved it. The maintainer then answered the approval request with «Approve, and add Launchpad cleanup». So rev 2 stands, except D10: rev 3 brings Launchpad cleanup into this wish (D10 rewritten, D14–D18 new), and every change in rev 3 is marked *(rev 3)*. The reviewer's re-review of rev 3 approved D14–D17, D19, S6 and S7, and asked for R1–R5 on the sweep and the checks. Rev 4 makes those changes only, each marked *(rev 4)*.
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

*(rev 2, m7)* The workflow installs snapcraft from latest/stable, so the PR run of this fix (S4) will run **9.3.0**, not the 9.2.2 of the runs in §2. The parts this design reads are the same in both versions: `request.py` and `commands/remote.py` are byte-identical, and `remotebuild.py` differs only in a `datetime as dt` alias, which moves the debug line of §3.4 from :333 (9.2.2) to :332 (9.3.0). The reviewer checked this independently. The test stubs model the line formats that both versions print.

### 3.3 Local reproduction (run, not just read)

A throttled local HTTP server sends 8 MB per request at 1 MB/s and closes a connection whose send blocks for 3 s. snapcraft 9.2.2's own `RequestService` was run under the snap's Python (`/snap/snapcraft/19607/bin/python`):

- `download_files_with_progress` with two URLs: `ChunkedEncodingError: ('Connection broken: IncompleteRead(1835008 bytes read, 6164992 more expected)'...)` after 8.1 s. arm64 arrived whole (8 000 000 bytes) and amd64 did not. The server logged `amd64.snap dropped after 1835008 bytes: TimeoutError`.
- The control, `download_with_progress` called once per file: both arrived whole.
- The control, two `curl` processes in parallel: both arrived whole (`200 8000000` each).

This confirms the mechanism. It does not prove the librarian's exact drop rule, which cannot be seen from outside. The reviewer repeated it on snapcraft 9.3.0 and got the same result (W-29 A1, check 3).

*(rev 2, m8)* The scripts are committed beside this spec, in `docs/superpowers/specs/2026-12-08-arm64-download-stall/`: `repro-server.py`, `repro-two-files.py` and `repro-one-file.py`. They are small, use only the standard library or snapcraft's own Python, and talk only to 127.0.0.1. To rerun: `python3 -I repro-server.py 18731 &`, then `/snap/snapcraft/current/bin/python -I repro-two-files.py 18731 <empty dir>`, then stop the server by its PID. Rerun from the committed files on snapcraft 9.3.0 (2026-12-08): the two-file call broke the same way (`IncompleteRead(1835008 bytes read, 6164992 more expected)`, one file whole), and both single-file calls arrived whole.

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
| (b) | Fetch the finished build's files ourselves: curl, a stall timeout, retries, no rebuild | **Chosen** (D2–D7; cleanup D14–D18 *(rev 3)*). It removes the cause (one connection per file, each one read as it arrives), and a broken transfer is retried in seconds without a new build. The fetch needs no credentials (§3.4); only the cleanup of D14–D17 uses them *(rev 3)*. |
| (b′) | One snapcraft process per arch, so each process downloads one file | Rejected. It doubles the Launchpad repositories and recipes and needs a project-dir copy per arch so that the build ids differ. It rewrites the attempt loop and most tests. snapcraft's single-file download still has no stall timeout. |
| (b″) | Upgrade snapcraft | Rejected: 9.3.0 has the same code (§3.2). |
| (c) | A `timeout-minutes` on the job or step | Rejected (D9). It does not keep a run alive; the budget bound in D6 does. |
| (d) | `BUILD_BUDGET` accounting so that attempt 2 always fits | Taken in part (D6, D6a *(rev 2)*). The fetch is now inside the budget, and the default budget leaves room for the uploads. The rebuild rule is unchanged, but with (b) a rebuild is needed only after a real build failure on Launchpad or a fetch that fails all its tries. |

## 6. Decisions

**D1 (finding). The cause is snapcraft's sequential drain of pre-opened connections (§3.1), not the network and not arm64.** Every two-file download breaks once file A takes longer than the server tolerates an idle connection. *Why it binds:* it rules out the fixes that only shorten the wait (a, c), and it means attempt 1 of every two-arch build loses an arch today.

**D2. `remote-build.sh` fetches the artifacts itself; snapcraft only builds and monitors.** When an attempt reaches snapcraft's `Fetching build artifacts...` line, the script finds the artifact URLs (D4). If it finds them, it stops snapcraft (D3) and downloads every missing requested arch that Launchpad built (D5). *Why:* it is the only option that removes the cause and turns a broken transfer into a re-fetch of seconds or minutes instead of a rebuild of about an hour (§5).

**D3. snapcraft is stopped only after the URLs are in hand. If they are not, snapcraft goes on as today.** The script watches snapcraft's output line by line as it streams. If the URLs cannot be found (no path, an API error, or `jq` or `curl` missing), the script prints `::warning::could not resolve the artifact URLs (<reason>); snapcraft fetches them` and leaves snapcraft to download with today's behaviour, bounded by D6. *Why:* the new path can only add. The worst case is today's case, now with a hard time limit.

**D3a *(rev 2, I1)*. How snapcraft is stopped, and the rule that nothing is moved into `./` while it lives.**
- snapcraft and its `timeout` wrapper (D6) run in a process group of their own, started with `setsid`. The script records that group's id (`<pgid>`). Rev 1 said to signal "the PID the script started it under", but with D6's wrapper that PID is `timeout`'s, and inside today's pipeline `$!` would be `tee`'s. Rev 2 signals the group.
- The stop is: `kill -TERM -- -<pgid>`. Then up to `STOP_GRACE` s (default 10) for the group to empty. Then `kill -KILL -- -<pgid>`. Then the script waits until no process of the group is left (`kill -0 -- -<pgid>` fails) and reaps its child with `wait`. Only the script's own group is signalled, by its id; nothing is matched by name.
- The protocol relies on neither `timeout` forwarding a signal nor on snapcraft obeying `TERM`. snapcraft has no `TERM` handler, so in practice it ends at the first `TERM` and skips its cleanup; the reviewer confirmed that the shell's PID through `snap run` is snapcraft's own Python, with no children at that stage.
- **No `mv` into `./` happens before snapcraft's group is gone.** curl may run, and validation may run into the script's temp dir, but moving a file into place waits for the stop to complete. *Why:* snapcraft opens every destination `./frigate_*_<arch>.snap` with `"wb"` about 3 s after `Fetching build artifacts...` (the first `next(dl)`). A snapcraft that is still alive could truncate a file that has already been validated and moved, or write into it during the upload step.
- If snapcraft has already exited on its own (a fast or broken download), there is nothing to signal; the same "gone" check passes at once.

**D4. The URLs come from Launchpad's anonymous API, found from the build's path in snapcraft's own output.**
1. The path `/~<owner>/<project>/+git/<build-name>` is taken from the attempt's snapcraft log file, named by its `Logging execution to '<file>'` line: the `path='...'` field of the `Using https url for public repository:` line. If that is missing, it is taken from the console. *(rev 2, m10)* Both console forms are accepted, because each one has been missing on its own: git's `To https://git.launchpad.net/~...` line (absent in job 147180535860) and Launchpad's merge-proposal hint `https://code.launchpad.net/~.../+git/<build-name>/+ref/...`. The extraction is a strict pattern that keeps only `~<owner>/<project>/+git/<build-name>` (characters `[A-Za-z0-9.+_-]` per segment, and `<build-name>` must start with `snapcraft-`). It cannot capture `:` or `@`, so it cannot capture the netloc. **The matched line is never printed, logged or stored**, because its netloc holds a git access token (§3.4).
2. `GET https://api.launchpad.net/devel/~<owner>/<project>/+snap/<build-name>/builds`. For each entry with `buildstate == "Successfully built"` whose `arch_tag` is requested and still missing: `GET <self_link>?ws.op=getFileUrls`, and keep the URL ending in `.snap`. *(rev 2, m6)* If `/builds` lists more than one `Successfully built` entry for an arch (for example a Launchpad retry), the one with the newest `datebuilt` is used. A build without `datebuilt` is the oldest.
3. Each API call: `curl --fail --silent --show-error --max-time <min(60, budget left)>`, up to 3 tries, and no try starts with less than 1 s of budget left. *(rev 2, m5)* So the API calls are inside the budget like the fetches (D6). Rev 1 allowed 3 × 60 s per call outside it.

*Why:* no credentials are needed (verified, §3.4). It is exact: the name is snapcraft's own, and there is no hash to replicate. It is pure `curl` and `jq` (both on the runner image), so it can be tested with stubs in the house style. The log file is the primary source because the console lines were missing in 1 of 7 attempts.

**D5. One curl per arch, all in parallel, each with a stall limit, validated, retried from byte 0.**
- `curl --fail --location --silent --show-error --speed-limit "$FETCH_STALL_RATE" --speed-time "$FETCH_STALL_SECS" --max-time <budget left> -o <tmp>`. `<tmp>` is outside the project dir, in the script's own temp dir. curl fails on a body shorter than its `Content-Length` (exit 18), and that is the idle-drop case.
- Accept a file only if curl exits 0 **and** `snap_ok` passes; then, once snapcraft is gone (D3a), `mv` it to `./<file name from the URL>`. A partial file that snapcraft left under that name is removed first.
- *(rev 2, m4)* The file name is network data that becomes a path in the project dir, so it is checked before use. Take the last path segment of the URL and URL-decode it, as snapcraft does (`urllib.parse.unquote`). It must then match `^frigate_[A-Za-z0-9.+~_-]+_<arch>\.snap$` for the arch it was fetched for, and it contains no `/`. If not, the arch counts as not fetched, and a `::warning::` names the arch (not the name).
- Up to `FETCH_ATTEMPTS` tries per arch. Each try starts from byte 0 (no `-C -`: the librarian ignores ranges, §3.4), after `RETRY_DELAY`, and only while at least 1 s of budget is left.
- Defaults: `FETCH_STALL_RATE=10240` (B/s), `FETCH_STALL_SECS=300`, `FETCH_ATTEMPTS=3`. They are validated by `int_or_default` like the existing variables.
- One line per try: `fetch <arch> try <k>/<n>: ok in <s>s (<bytes> bytes)` or `... failed: curl exit <c>` (the URL may be printed; it holds no secret).

*Why:* parallel, because the librarian is slow per connection (§3.4) and the two files then take the time of the slower one, not the sum. The stall limit is 16 times below the slowest healthy rate in these logs (about 163 KB/s), and 5 min allows for a pause. Today's failure (an idle drop) shows as a curl error within seconds, so a re-fetch starts at once.

**D6. The fetch and the whole snapcraft process are inside `BUILD_BUDGET`.** Each curl's `--max-time` is the budget left when that try starts (API calls too, D4.3). snapcraft runs under `timeout -s TERM -k 30 <left + 60>` *(rev 2: `-k 30` added)*, inside the process group of D3a, so even the fallback download of D3 ends by then. snapcraft's own `--launchpad-timeout=<left>` still fires first in the deadline case and keeps its exit 75. The remote-build step therefore ends within about `BUILD_BUDGET + 60 s + 30 s`, plus seconds for validation and the API calls. The rebuild rule of W-24 D6 is unchanged; an attempt's `took` now includes the fetch. *Why:* run 47921161300 #1 ended its build step at 21528 s, because nothing bounded the download, and it died in the upload (§2). W-24 §6 had assumed "the last push and fetch (minutes)", and that assumption was wrong.

**D6a *(rev 2, I3)*. The default `BUILD_BUDGET` leaves room for the uploads: `21600 − 1200 − 2400 × <number of requested archs>` s.** For the two archs built today that is **15600 s (4 h 20 min)**, down from 18000 s. For one arch it stays 18000 s, so W-24's single-arch arithmetic is unchanged. An explicit `BUILD_BUDGET` in the environment still overrides it, and is validated as now.
- **The measured uploads** (`Uploading ...` to `Revision ... created`, from the job logs; no upload retry happened in any of them):

  | Job | amd64 | arm64 |
  |---|---|---|
  | 146610307144 (run 47813691038) | **37 min 56 s** | 28 min 33 s |
  | 146769785599 (run 47859595923) | 15 min 10 s | 17 min 59 s |
  | 146776497585 (run 47861497661) | 13 min 5 s | 12 min 45 s |
  | 147180535860 (run 47921161300 #2) | 13 min 51 s | — |

  So the typical range is 13 to 18 min per arch, and up to 38 min has been seen. The two uploads together took up to 3989 s.
- **The reserve.** 2400 s (40 min) per arch covers the slowest upload seen. The fixed 1200 s covers:
  - the job's setup before the step (about 90 s);
  - the step's own overshoot (D6: 60 s + 30 s, plus about 60 s for the API calls and validation);
  - the steps after the uploads (about 30 s);
  - `retry.sh 3 15`'s delays (2 × 15 s per arch);
  - and about 14 min of margin, for example for an upload that `retry.sh` restarts part of the way through.
- **The arithmetic for two archs:**
  - Worst case at 40 min per upload: 90 + 15600 + 150 + 2 × 2400 + 30 = **20670 s ≤ 21600 s**, with 15 min to spare.
  - With the slowest pair seen (3989 s): 19859 s, with 29 min to spare.
  - Rev 1's 18000 s gave 18000 + 150 + 90 + 3989 = 22229 s, more than 6 h. The reviewer found this (I3).
- **The cost.** For a two-arch build, the longest Launchpad wait snapcraft will sit through drops from 5 h to 4 h 20 min. The waits seen were 39 to 76 min, plus one of 4 h 59 min (47921161300 #1), which lost its upload anyway.
- *Why a formula and not a lower constant:* the reserve really does grow with each arch uploaded, and a constant would have to be recomputed by hand when an arch is added.

**D7. How an attempt that the script stopped is classified.** If the script stopped snapcraft (D3), or `timeout` ended it (exit 124, or 137 after `-k`; *(rev 2)*), the attempt goes down the existing non-75 path: `prune_corrupt`, then `rebuild_archs` from the last `Succeeded:` line. An arch that Launchpad built but that no fetch try delivered is rebuilt if the budget fits. An arch Launchpad reported `Stopped` is never fetched (D4 keeps only `Successfully built`) and never rebuilt. Exit-75 handling (W-24 Amendment 1, D12) is unchanged. *Why:* it reuses the tested decisions and keeps the promises in §4.

**D8. Rejected: (a), (b′), (b″).** The reasons are in §5.

**D9. Rejected: `timeout-minutes` (option c).** *(rev 2, I2: the reason is rewritten; rev 1's reason was wrong.)* A job-level limit only moves GitHub's 6 h kill earlier. A step-level limit on the build step would make the step fail when it fires. The upload step's `if:` holds no status-check function, so GitHub applies `success()` to it, and after a failed build step **the upload step is skipped**. The archs that *did* arrive whole would then not be uploaded either. D6 and D6a bound the step from inside and keep those uploads, and GitHub's 6 h remains the outer backstop. Rev 1 said that the upload step would instead "upload whatever `*.snap` files exist, unvalidated". That is false, because of the implicit `success()`, and rev 1's follow-up F2 built on it is dropped (§13).

**D10 *(rev 3: superseded)*. Launchpad cleanup is part of this wish (D14–D18).** The maintainer's answer to the approval request was «Approve, and add Launchpad cleanup». Rev 2's text is kept below for the record, because it states the side effect that cleanup now removes. Rev 2's "not added in this wish" and F3 no longer hold.

*Rev 2's D10, as it was:* **Launchpad cleanup is not added in this wish, and the side effect is stated plainly.** *(rev 2, I4: rewritten.)*
- **After this change, every attempt that reaches the download leaves its Launchpad snap recipe and its git repository behind,** because a stopped snapcraft skips `cleanup()`. That includes every successful two-arch build. Each build id is a hash of the tree, so it is new for every commit, and snapcraft's "delete a same-named recipe at start" never removes them.
- Today the count is nearly the same, for a different reason. Attempt 1 of every two-arch build fails in the download (7 of 7, §2) and leaves its recipe and repository. Only a single-arch rebuild that succeeds cleans up after itself, and only its own. So today about one leftover per two-arch build; after the change, exactly one per attempt. Rebuilds become rare, so that is also about one per build.
- What is left: a public git repository holding a copy of this already public source tree, and a recipe with its builds and their files under the CI's Launchpad account. No credential is in either.
- Deleting them needs Launchpad credentials, which this design otherwise avoids entirely.
- *Why it is not done here:* it keeps the fix credential-free and small. The leftovers are public copies of public source. **The controller puts this side effect in front of the maintainer with the approval request.** Cleanup is follow-up F3, priority **next**: it should land before the leftovers reach the hundreds.

**D11. Tests in the house style, red first, with mutants** (§8). *Why:* it is the W-24 standard; `remote-build.mutate.sh` already guards 22 decisions.

**D12. The follow-on build is this fix's own pull request.** It is opened off main with the `snap-artifact` label set at creation (`pull_request` runs read the labels at event time; `labeled` is not a trigger). It changes `.github/**`, so `pr-build-snap` runs with the new script and builds both archs of main's unchanged `snap/**`, which holds W-27 and W-28. Its run is the live proof of D2–D7 (§9). Its arm64 artifact is what the controller sideloads on the hub (W-27); the hub step is the controller's. When the maintainer merges the PR, release-on-merge promotes the PR channel to latest/edge, and that channel then holds arm64 too. *Why:* one PR does both jobs, and the brief asks for one.

**D13. No snap version bump and no `snap/**` change.** *Why:* the fix is CI-only. The PR's snaps are main's snap; only the Store revision numbers are new.

### Launchpad cleanup *(rev 3)*

**D14 *(rev 3)*. What snapcraft's own cleanup deletes, and how this design names the same objects.** Read in craft-application 7.4.1 (snapcraft 9.2.2); the code is the same in 7.5.1 (snapcraft 9.3.0).
- `start_builds` (`ca/services/remotebuild.py:141-146`) sets `self._name = get_build_id(app, project.name, project_dir)`. That gives `snapcraft-frigate-<32 hex>`, the same `<build-name>` that D4 reads.
- `_ensure_project` (`:270-281`) uses the Launchpad project `<user>-craft-remote-build`, where `<user> = lp.me.name` (`ca/launchpad/launchpad.py:45`).
- `_ensure_repository` (`:284-316`) creates the git repository `<build-name>` in that project, at path `~<user>/<user>-craft-remote-build/+git/<build-name>`. That is the `path='...'` D4 reads.
- `_ensure_recipe` and `_new_recipe` (`:341-383`) create the snap recipe `<build-name>` owned by `<user>`, in that project.
- `cleanup()` (`:241-246`) runs `self._recipe.delete()` and then `self._repository.delete()`. Each is `lp_delete()` on the object (`ca/launchpad/models/base.py:83-88`). Recipe first, because the recipe refers to the repository.
- Rev 3 finds the same two objects by the same identity, with the calls craft-application itself uses to find them:
  - the recipe: `lp.snaps.getByName(owner=lp.me, name=<build-name>)` (`SnapRecipe.get`, `ca/launchpad/models/recipe.py`). Snap recipe names are unique per owner;
  - the repository: `lp.git_repositories.getByPath(path="~<user>/<user>-craft-remote-build/+git/<build-name>")` (`GitRepository.get`, `ca/launchpad/models/code.py:121`). The full path is used here, *not* the owner-only lookup that breaks `--recover`.
  - Both are deleted in snapcraft's order: recipe, then repository.

**D15 *(rev 3)*. When an attempt is cleaned up, and the delete-safety rules.**
- **Which attempts.** An attempt is cleaned up only if its `<build-name>` was resolved (D4) **and** it reached `Fetching build artifacts...`. snapcraft's monitor returns only once every build is stopped or stopping (`monitor_builds`, `:165-184`), so at that point no build of the recipe is running. That covers three cases:
  - the script stopped snapcraft (D3, D3a);
  - snapcraft's own download broke, today's case; snapcraft skips `cleanup()` then;
  - snapcraft finished on its own. It then cleaned up itself, so the cleanup finds nothing and counts it as done (D16).

  An attempt that ended before `Fetching` (an exit 75, an early error, or a path that was never resolved) is **not** cleaned up: its builds may still be running. It is left for the sweep (D18).
- **When.** After all of the attempt's fetch tries have ended (D5), so a recipe is never deleted while its build files are still being downloaded, and after snapcraft's process group is gone (D3a). It runs before the next attempt starts and before the script exits.
- **Exact identity, never a pattern.** The helper deletes only these two objects. It first checks, and refuses with a warning if any check fails:
  - the path's `<owner>` equals `lp.me.name` (the CI's own account);
  - `<project>` equals `<owner>-craft-remote-build`;
  - `<build-name>` matches `^snapcraft-<snap name>-[0-9a-f]{32}$` in full, where `<snap name>` is `name:` in `snap/snapcraft.yaml`, passed in by the script;
  - the recipe's `git_repository_link` is the `self_link` of that same repository (a field the anonymous API shows on such a recipe).
  - *(rev 4, R2)* A snap recipe has **no `project_link` field**. Only these were seen on such a recipe: `self_link`, `owner_link`, `git_repository_link`, `git_repository_url`, `git_ref_link`, `git_path`, `date_created`. So the recipe's project is read from the path of its `self_link`, `.../~<owner>/<project>/+snap/<build-name>`, and cross-checked against its `git_repository_link`, `.../~<owner>/<project>/+git/<build-name>`. Both must name `<owner>-craft-remote-build`.
- **Never while a build runs.** Before deleting, the helper reads the recipe's builds. If any build is not in a final state (`Successfully built`, `Failed to build`, `Failed to upload`, `Chroot problem`, `Build for superseded Source`, `Cancelled build`), it deletes nothing and says `left for the sweep: a build is <state>`. This is craft-application's `BuildState.is_stopped` set; `Cancelling build` does not count as final. This also covers the other arch.

*Why:* the brief's rules (only this attempt's objects, exact ids, nothing while a build runs), applied with snapcraft's own identity and its own order.

**D16 *(rev 3)*. The tool: a small Python helper run with snapcraft's own Python and launchpadlib, with the credentials file CI already writes.**
- `.github/scripts/lp-cleanup.py`. It is run as `"$SNAPCRAFT_PYTHON" -I .github/scripts/lp-cleanup.py attempt --path <path> --snap-name <name> --credentials "$HOME/.local/share/snapcraft/launchpad-credentials"`.
- `SNAPCRAFT_PYTHON` defaults to `/snap/snapcraft/current/bin/python`, the interpreter that snapcraft's own launcher `bin/snapcraft` execs. The workflow installs snapcraft before this step, so it is there; the runner's apt Python (3.14, with no 3.12 package and no launchpadlib) is never used for it.
  - **Checked on the laptop:** `/snap/snapcraft/19676/bin/python -I` (9.3.0, the latest/stable revision the runner installs today) imports `launchpadlib` 2.3.0 and `lazr.restfulclient`, under Python 3.12.3. The snap's contents are the same on any amd64 host, but the runner itself has not run it yet; S7 shows it live.
  - If the interpreter or the import is missing, the script prints `::warning::Launchpad cleanup skipped: no snapcraft Python with launchpadlib` and goes on.
- **Login without any interactive path.** The helper uses `Launchpad(Credentials.load_from_path(<file>), None, None, service_root="production", version="devel", timeout=30)`, not `login_with`. `login_with` falls back to a browser authorisation flow when the credentials are bad; a bad credential here only raises `Unauthorized`.
- Not chosen:
  - the REST API with OAuth via `curl`: it would put the token and the signature into a shell variable and onto command lines (`ps`);
  - craft-application's own `RemoteBuildService`: it is internal API and needs a project and a service factory;
  - the runner's apt Python: it has no launchpadlib.

- *(rev 4, R3)* **Nothing of the helper's lands in the project dir.** Its stderr temp file is created with `mktemp` under `${TMPDIR:-/tmp}`, and its `Launchpad(...)` call passes `cache=<that temp dir>/cache` (the constructor's cache argument, D16's login), so launchpadlib's cache goes there too, never to `./` or `~/.launchpadlib`. Both are removed at exit. *Why:* snapcraft commits and pushes every file in the project dir that is not ignored (W-24 D5a), so a file left in `./` would be pushed by the next attempt and would change its build id. The test stub of `SNAPCRAFT_PYTHON` writes a cache file into the cache directory it is given; case 27 checks that no file appears in the project dir.

*Why:* launchpadlib is the API snapcraft itself uses, so the identity and the delete calls are the same; the credentials never pass through bash.

**D17 *(rev 3)*. Cleanup never decides the build, and it has its own hard time limit.**
- Each cleanup runs under `timeout -s TERM -k 5 60`, so it takes at most 65 s, whatever Launchpad does.
- Its exit status and output never change `snaps=`, the exit code (still 0, W-24 D8), the rebuild decision or the uploads.
- One line per attempt:
  - `cleanup attempt <n>: deleted recipe and repository <build-name>`, or
  - `cleanup attempt <n>: nothing to delete (already gone)`, or
  - `::warning::cleanup attempt <n>: <reason>; left for the sweep`.

  `<reason>` is fixed text plus an HTTP status or an exception class name, never a message body.
- **Budget.** The cleanup is *not* bounded by the budget left, so that an attempt that used up the budget still gets cleaned up. Its time comes out of D6a's fixed 1200 s reserve instead. At most `MAX_ATTEMPTS` = 3 attempts × 65 s = 195 s, which brings that reserve's margin down from about 14 min to about 11 min.
- **Worst case for two archs:** 90 + 15600 + 150 + 195 + 2 × 2400 + 30 = **20865 s ≤ 21600 s**, with 12 min to spare. With the slowest pair of uploads seen: 20054 s.

*Why:* the maintainer asked for cleanup, not for builds that depend on it. A slow or failing Launchpad must not cost an upload.

**D18 *(rev 3)*. The existing leftovers: an opt-in sweep, a dry run by default. Recommended; the controller rules.**
- **Size.** *(rev 4, R1: recounted, deduplicated by `self_link`.)* Anonymous counts on 2026-12-08, taken by walking every page of `+snaps?ws.op=findByOwner` and of `+git?ws.op=getRepositories` on the remote-build project, three full passes each:
  - **Recipes.** Each pass listed 154 entries but only **112 unique `self_link`s**: Launchpad's paged listing repeats entries. The reviewer saw 112 to 113 unique on two listings, so a single pass can also miss one. Of these, **35 are named `snapcraft-frigate-<32 hex>`** and **77 are other projects' recipes** (78 on one of the reviewer's listings).
  - **Repositories.** 149 entries and 149 unique on each pass: **38 named `snapcraft-frigate-<32 hex>`** and **111 others**.
  - The frigate ones run from 2026-07-08 to 13:59 that day. Rev 3 said "119 other recipes"; that counted duplicates. The others are never touched.
- **R4 *(rev 4)*. What the name match also catches.** `snapcraft-frigate-<32 hex>` is snapcraft's remote-build naming for *any* snap named `frigate` that this Launchpad account builds remotely. So the sweep also selects the leftovers of a **manual `snapcraft remote-build`** of a frigate snap run with the same account, from a laptop for example, not only CI's. That is intended: they are the same kind of leftover. But the **dry-run list is where the maintainer sees them** (S8), with name, age and builds, before any delete.
- **R1 *(rev 4)*. How the sweep lists safely, because the paged listing is not stable.**
  - **Collect first, then delete.** The sweep never deletes while it walks page offsets: deleting shifts the offsets of the pages still to come.
  - Each listing pass walks every page, follows `next_collection_link`, and **deduplicates by `self_link`**. The candidate set is the union over the passes.
  - Passes repeat, at most 5, until a full pass adds no new candidate.
  - Then the sweep deletes from the collected set: recipes first, each re-read by its `self_link` and re-checked (name, owner, project, age, builds final) just before its delete. Then repositories, each re-checked by `getByPath`, and only if no remaining recipe refers to it.
  - After the deletes, it runs one more full listing pass. Any candidate still listed is reported as `still present`, and so is a new one; in a `delete` run they are deleted in a further round, at most 5 rounds in all.
  - *Why:* one pass cannot be trusted to see every object, or to see it only once (the reviewer's listings and these counts). Deleting while paging would skip objects too.
- **Proposal.**
  - A new manual workflow, `.github/workflows/lp-sweep.yml`: `workflow_dispatch` only, with a boolean input `delete`, default `false`.
  - It installs snapcraft (for its Python), writes the same credentials file as pr-build-snap, and runs `lp-cleanup.py sweep --snap-name frigate --min-age-hours 24 [--delete]`.
  - Selection, all of these at once:
    - recipes owned by `lp.me`, in project `<me>-craft-remote-build` (read from the `self_link` path and cross-checked with `git_repository_link`, D15 *(rev 4, R2)*), whose name matches `^snapcraft-frigate-[0-9a-f]{32}$` in full;
    - `date_created` older than 24 h;
    - every build final (D15);
    - then repositories in that project with the same name pattern, older than 24 h, that no remaining recipe refers to.
  - Without `delete`, it lists each candidate (name, `date_created`, build states) and the totals, and deletes nothing.
  - With `delete`, it deletes recipes first and then repositories, one line each, warning on failure and never failing on a single object.
- **The current run's objects are never touched.** A run's own objects are at most 6 h old (GitHub's job limit), well under 24 h. The sweep runs only by hand from main, never inside a PR build.
- **Who runs it.** `workflow_dispatch` works only from the default branch, so the sweep exists only after the merge, which is the maintainer's. A dry run is read-only. The first run with `delete: true` deletes objects on the CI's Launchpad account, so it needs the maintainer's go (S8).
- **Not chosen:**
  - sweeping inside every PR build: wide deletes on every run, for a backlog that is cleared once;
  - a one-off sweep from the laptop: no credentialed Launchpad call from the laptop, and the credentials live in the GitHub secret;
  - no sweep at all: the backlog of 73 objects (35 recipes and 38 repositories) would stay, and attempts that end before `Fetching` (exit 75, early errors) would keep adding a few.

*Why:* it clears the backlog the maintainer's «add Launchpad cleanup» is about, with the same exact-identity rules as D15, a read-only first step, and no change to the PR build.

**D19 *(rev 3)*. No secret reaches a log.** D4's rule still holds: the netloc line is never printed, and the extracting pattern cannot capture `:` or `@`. In addition:
- the credentials file is read only by the helper's `Credentials.load_from_path`; no shell command `cat`s, `echo`es, `source`s or greps it;
- `remote-build.sh` has no `set -x` and turns xtrace off (`set +x`) around the helper call in case a caller enabled it;
- the helper prints only the fixed lines of D17; its stderr goes to a temp file that is never printed, and it is removed at exit;
- the helper never prints a launchpadlib object's `repr`, a request or a response body.
- S6 is extended accordingly (§9).

## 7. Behaviour after the change

| Case | Today | After |
|---|---|---|
| Both archs built, two-file download (every two-arch build) | one file lost after 16 min to 2 h; rebuild if the budget fits, else missing | snapcraft is stopped at `Fetching`; both files are fetched in parallel; attempt 1 completes, with no rebuild |
| A fetch is cut (idle drop, reset) | n/a | that arch is re-fetched from byte 0 at once, up to 3 tries |
| A fetch stalls (open socket, no data) | snapcraft waits for ever | curl gives up after 300 s below 10 KB/s; re-fetch |
| All fetch tries fail for an arch | n/a | the existing rule: rebuild if Launchpad built it and the budget fits |
| An arch `Stopped` on Launchpad | kept missing, tolerated | same |
| URLs cannot be resolved | n/a | warning; snapcraft downloads as today, bounded by D6 |
| Launchpad queue takes ~5 h (47921161300 #1) | the download overran the budget by 1 h; the job died mid-upload | snapcraft's own deadline (4 h 20 min for two archs, D6a *(rev 2)*) ends the wait with exit 75 and nothing is fetched; the step ends by about 15750 s; the gate runs and goes red, which is a visible failure instead of a job killed mid-upload |
| snapcraft ignores `TERM` *(rev 2)* | n/a | `KILL` after 10 s (D3a); nothing is moved into `./` before its group is gone |
| Exit 75 (any) | W-24 rules | unchanged; the attempt is not cleaned up (its builds may still run, D15) and is left for the sweep *(rev 3)* |
| After an attempt that reached `Fetching` *(rev 3)* | snapcraft's cleanup ran only on a clean exit, so attempt 1 of every two-arch build left a recipe and a repository | that attempt's recipe and repository are deleted after its fetch, within 65 s; a failure only warns (D15–D17) |
| Leftovers of earlier builds *(rev 3)* | 35 recipes and 38 repositories stay | listed by a manual dry-run sweep, and deleted by a sweep run with `delete` after the maintainer's go (D18) |

## 8. Tests (`remote-build.test.sh`, `remote-build.mutate.sh`)

**Stubs** (no network, as now):
- `snapcraft`: new modes print `Logging execution to '<file>'` and write that file with a `Using https url for public repository: ParseResult(scheme='https', netloc='user:SECRET-TOKEN@git.launchpad.net', path='/~owner/project/+git/snapcraft-frigate-<id>', ...)` line. Each mode also prints the push lines (or omits them), the state lines, and `Fetching build artifacts...`. It then blocks in a real wait (not the `sleep` stub) "downloading", writes a partial `frigate_*_<arch>.snap`, and records in `$work/stopped` that it got `SIGTERM`. Variants: no path anywhere; the path only on the console; snapcraft finishes its download before it can be stopped.
- `curl`: it answers the API URLs from JSON fixtures (builds with `Successfully built` or `Failed to build`, and `getFileUrls`). For file URLs, per-arch modes: `ok`, `cut` (writes part, exit 18), `stall` (exit 28), `corrupt` (exit 0, bad content), `ok-after-<k>`. It ignores `Range` and `-C` (it writes the full body, as the librarian does). It records each call's arguments and start/end order in `$work/curl`, and advances the fake clock by `STUB_FETCH_COST`.
- `timeout`: real, with a test-only grace (`TIMEOUT_GRACE`, default 60) so that a hang test ends in seconds. *(rev 2)* `setsid` and `kill` are real too. Because `lint-test` runs this suite on the runner (ubuntu-26.04), **that job is where the runner's own `timeout` gets exercised**. That `timeout` may be the uutils one, and how it handles signals has not been checked (§12). D3a does not depend on it forwarding signals, but D6's deadline does depend on it signalling its child when it expires, and on `-k`.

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
13. *(rev 2, I1)* A snapcraft stub that **ignores `TERM`** and keeps writing to its `./frigate_*_<arch>.snap` until it is killed. The run still ends with a valid file in place: `KILL` follows after `STOP_GRACE`, the `mv` happens only after the group is gone, and the file's content after the run is the fetched content, with no stub write after the `mv` (the stub logs every write with a sequence number, and the script's `mv` is recorded against it).
14. *(rev 2, m2)* snapcraft **exits on its own** with one arch cut (today's error), after the URLs were resolved and before the stop: the script fetches the missing arch, with no rebuild and one snapcraft call.
15. *(rev 2, m10)* The path only in the merge-proposal line (no `To https://...` line, no log-file line) is resolved. So is the path only in the `To` line.
16. *(rev 2, m6)* Two `Successfully built` entries for one arch: the newer `datebuilt` is fetched.
17. *(rev 2, m4)* A `getFileUrls` answer whose last segment is not a valid snap file name (for example `..%2Fx.snap` or `frigate_1_arm64.snap` for amd64) is refused; nothing is written outside the temp dir.
18. *(rev 2, m5)* With 30 s of budget left, the API calls get `--max-time 30`; with 0 left, none is made.
19. *(rev 2, I3)* With no `BUILD_BUDGET` set, two archs get `--launchpad-timeout=15600` and one arch gets 18000.

**Cleanup cases** *(rev 3)*. `remote-build.test.sh` stubs the helper through `SNAPCRAFT_PYTHON`: a stub interpreter records its argv and the moment it was called, relative to the snapcraft stub's "group gone" marker and to the fetch stub's last end. Its modes are `ok`, `already-gone`, `fail` (exit 1, prints a fake body containing `SECRET-TOKEN`) and `hang` (ignores `TERM`).
20. A two-arch attempt that the script stopped: the helper is called once, with `attempt --path ~owner/project/+git/snapcraft-frigate-<id> --snap-name frigate`, the exact path of that attempt; after the group is gone and after the last fetch try. The log has `cleanup attempt 1: deleted recipe and repository snapcraft-frigate-<id>`.
21. A rebuild: attempt 2 is cleaned up with **its own** build name, and attempt 1 with attempt 1's; never one name twice.
22. Not cleaned up: an exit-75 attempt, an attempt whose path was never resolved, an attempt that failed before `Fetching`.
23. A cleanup failure (`fail`): one `::warning::cleanup attempt 1: ...; left for the sweep`; `snaps=` unchanged; exit 0; the fetched snaps stay in place; `SECRET-TOKEN` appears in no output.
24. A hanging cleanup (`hang`): ended by its `timeout` within its limit (a test-only `CLEANUP_TIMEOUT` keeps it to seconds); the run goes on; a warning.
25. No snapcraft Python (`SNAPCRAFT_PYTHON` points at a missing file): one warning, no call, the run goes on.
26. No credential leak, even under xtrace: the test's credentials file is a fixture holding `SECRET-CRED`. With the script run under `bash -x`, no output line (xtrace lines included) contains `SECRET-CRED`. The file's *path* may appear; its content is read only by the helper.

**Helper tests** *(rev 3)*: `tests/test_lp_cleanup.py`, run by `lint-test`'s `python3 -m unittest discover -s tests`. They load `.github/scripts/lp-cleanup.py` with `importlib` and pass in a fake Launchpad object (`me.name`, `snaps.getByName`, `git_repositories.getByPath`, `+snaps findByOwner`, `+git getRepositories`, builds with states and dates), so launchpadlib is never imported in the test. *(rev 4, R2)* The fakes carry **only fields the real API has**: a recipe has `self_link`, `name`, `owner_link`, `git_repository_link`, `git_repository_url`, `git_ref_link`, `git_path`, `date_created` and its builds, and **no `project_link`**. A repository has `self_link`, `name`, `date_created` and its path. The fake listings can return the same entry on two pages, and can leave one out of one pass, as the real one did (R1). Cases:
- `attempt` deletes the recipe, then the repository, with the exact names;
- it refuses an owner that is not `me`, a project that is not `<me>-craft-remote-build`, a name that does not match `^snapcraft-frigate-[0-9a-f]{32}$`, another snap's name, and a recipe whose `git_repository_link` is another repository;
- it deletes nothing while any build is `Currently building`, `Needs building`, `Uploading build`, `Gathering build output` or `Cancelling build`;
- a 404 counts as "already gone";
- an HTTP error prints a status and no body.
- `sweep` without `--delete` lists and deletes nothing, and skips: objects younger than 24 h, other snaps' names, other owners' and projects' objects, recipes with a non-final build, and repositories a remaining recipe refers to;
- `sweep --delete` deletes recipes before repositories and goes on after a single failure.
- *(rev 4, R1)* A listing that repeats an entry across pages yields one candidate, not two. An entry missing from pass 1 but present in pass 2 is still swept. No delete happens until listing has finished: the fake records the call order, and a delete between two page reads fails the test. Passes stop after one that adds nothing, and never exceed 5.
- *(rev 4, R2)* A recipe whose `self_link` names another project, or whose `git_repository_link` disagrees with it, is refused.

*(rev 4, R3)* **27.** In `remote-build.test.sh`: after a cleanup, with a stub helper that writes a cache file into the cache directory it is given, no new file appears in the project dir, and the temp dir is removed at exit.

*(rev 4)* New mutants in `lp-cleanup.mutate.sh`: delete while paging; no deduplication; a single listing pass; read the project from a `project_link` field.

**Cleanup mutants** *(rev 3)*. In `remote-build.mutate.sh`:
- clean up before the group is gone;
- clean up before the last fetch try;
- clean up exit-75 attempts;
- let a cleanup failure change `snaps=` or the exit code;
- drop the cleanup `timeout`;
- clean up only the last attempt.

In a new `lp-cleanup.mutate.sh`, run against `tests/test_lp_cleanup.py`:
- drop the owner check;
- drop the project check;
- loosen the name pattern to a prefix;
- drop the build-state check;
- repository before recipe;
- sweep deletes without `--delete`;
- sweep minimum age 0;
- print the exception text.

**Red first** *(rev 3)*: cases 20, 21, 23 and the helper tests fail before the cleanup exists. The helper tests fail because the module is absent.

**New mutants** (each must turn the suite red, as M1–M22 do): never stop snapcraft; stop it before the URLs are resolved (the fallback is lost); serial fetch; drop `--speed-limit`/`--speed-time`; `--max-time` the whole budget instead of what is left; unbounded fetch tries; skip `snap_ok` on a fetched file; download into the project dir; add `-C -`; fetch `Stopped`/failed builds too; print the matched push-URL line; drop the `timeout` wrapper; take the first `Succeeded` line instead of the last after a stop. *(rev 2)* Also: **no wait before `mv`** (I1); `TERM` only, no `KILL` escalation; signal `$!` instead of the group; skip the file-name check (m4); take the oldest of two successful builds (m6); API calls with a fixed 60 s instead of the budget left (m5); default budget 18000 s for two archs (I3).

**Notes for the plan** *(rev 2)*:
- *(m1)* Mutants M8, M12, M15 and M19 match the literal `snapcraft ... --launchpad-timeout="$left" 2>&1 | tee "$LOG" || rc="${PIPESTATUS[0]}"` (`remote-build.mutate.sh:27,32,35,39`). The restructured call (D3a, D6) changes that line, so those four would report `NOT APPLIED`, which `mutate.sh` counts as a failure. The plan re-expresses them against the new code with the same intent: drop `--launchpad-timeout`; append to `$LOG` instead of truncating it; leave stderr unread; lose the exit code. S2 counts them as re-expressed, not new.
- *(m3)* The fake clock's `date` stub does a read-modify-write of `$work/clock`. With two `curl` stubs running at once, an update can be lost and the budget tests can flake. The plan serialises the clock with `flock` (or gives each arch its own clock offset that the stub sums).
- The streaming mechanism is left to the plan: how the script reads snapcraft's lines live while keeping `$LOG` and the exit code (`coproc`, a FIFO or process substitution).

## 9. Acceptance steps (proposed; agent steps, none needs the maintainer's eyes; S8's delete run needs his go *(rev 3)*)

- **S1** Agent: `bash .github/scripts/remote-build.test.sh` fails on `origin/main`'s `remote-build.sh` in the new cases (§8 "Red first") and passes on the branch, every case green.
- **S2** Agent: `bash .github/scripts/remote-build.mutate.sh` reports every mutant killed: M1–M22 and the new ones.
- **S3** Agent: the PR's `lint-test` run is green (shellcheck on the changed scripts included).
- **S4** Agent: the PR's `pr-build-snap` run, attempt 1: the log shows `Fetching build artifacts...`, then the script stopping snapcraft and fetching both archs itself (`fetch amd64 ... ok`, `fetch arm64 ... ok`), `valid snaps after attempt 1: 2/2`, no rebuild, and the step ends before `BUILD_BUDGET + 150 s` *(rev 2; 15600 + 150 s for two archs, D6a)*. If Launchpad itself fails or times out a build, that is recorded and not counted against the fix. *(rev 2, m7)* The run uses snapcraft 9.3.0 from latest/stable; the version line is recorded.
- **S5** Agent: both archs are uploaded to `latest/edge/PR<N>` (two `Revision ... created` lines), and the `snap-artifact` artifact holds both `.snap` files. The arm64 file's size and sha256 are recorded on the card, and `unsquashfs -l` passes on it.
- **S6** Agent: the PR run's log contains no Launchpad token: `grep -c '@git.launchpad.net'` and `grep -c "netloc='"` over the **whole job log, every step** *(rev 2, m9)* are 0. If the `Dump snapcraft log on build failure` step ran (snaps=0), its hits are recorded as F1's pre-existing leak, not as a failure of this fix, and the count is taken over the other steps. *(rev 3, D19)* Over the same log: `grep -ci 'oauth_\|access_token\|access_secret\|consumer_secret'` is 0, and no `+ ` xtrace line shows the helper's command.
- **S7** *(rev 3)* Agent: the PR run's log shows a cleanup line for each attempt that reached `Fetching` (`cleanup attempt <n>: deleted recipe and repository snapcraft-frigate-<id>`, or `nothing to delete (already gone)`). For each such `<id>`, after the run, the anonymous API returns **404** for both `https://api.launchpad.net/devel/~<owner>/<owner>-craft-remote-build/+snap/snapcraft-frigate-<id>` and `.../+git/snapcraft-frigate-<id>`. The cleanup lines take at most 65 s each.
- *(rev 4, R5)* **URL encoding in every curl check** (S7, S8 and the tests). A `+` *inside a query parameter* is sent as `%2B`, because a literal `+` in a query string is decoded as a space. Example: `ws.op=getByPath&path=~<owner>/<owner>-craft-remote-build/%2Bgit/<name>`. A `+` in a URL *path*, as in S7's `.../+snap/...` and `.../+git/...`, stays literal. The test stubs of `curl` assert that query values carry `%2B` and never a bare `+`.
- **S8** *(rev 3; rev 4, R1/R4)* Agent, after the maintainer's merge:
  1. Before anything is deleted, record on the card the **deduplicated set of non-matching `self_link`s**: every recipe and repository of the account whose name does *not* match `^snapcraft-frigate-[0-9a-f]{32}$`. They are collected with the same paging, deduplication and up to 5 passes as D18 (about 77 to 78 recipes and 111 repositories on 2026-12-08). The links are put on the card as a file, without names in the card's text.
  2. Dispatch `lp-sweep.yml` with `delete: false` on main. Put its list on the card: count, names and ages, with none younger than 24 h and none outside `snapcraft-frigate-<32 hex>`. Any item that is not from CI, for example a manual remote-build (R4), is pointed out.
  3. Then, **with the maintainer's go**, dispatch it with `delete: true`.
  4. Afterwards:
     - an anonymous deduplicated count finds no `snapcraft-frigate-*` recipe or repository older than 24 h;
     - **each recorded non-matching `self_link` is probed one by one, and each still answers 200.** Probing each link replaces rev 3's comparison of counts, which the unstable listing cannot support.

## 10. Timing (6 h = 21600 s)

- Typical, from these runs: Launchpad 39 to 76 min, then a parallel fetch at the slower of two librarian rates. From the logs that is 1 to 120 min for a 1 GB file; a re-fetch adds at most one more such time, inside the budget. Then 2 uploads of 13 to 18 min each, or up to 38 min (D6a). That is about 1.5 to 4.5 h, inside 6 h, with no rebuild.
- Worst case *(rev 2, I3)*: about 90 s of setup, the step ending by 15600 + 150 s, two uploads at 40 min each and about 30 s after them: 20670 s ≈ **5 h 45 min**. With the slowest pair of uploads seen, 19859 s ≈ 5 h 31 min. Rev 1's worst case went over 6 h (D6a). *(rev 3)* With up to 3 cleanups of at most 65 s each (D17): **20865 s ≈ 5 h 48 min**, or 20054 s with the slowest pair of uploads seen.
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
- *(rev 2)* How the runner's `timeout` (ubuntu-26.04, possibly the uutils one) handles `-s TERM -k 30` and signals its child: not verified. The lint-test run (S3) is the first place it runs (§8). D3a does not rely on it.
- *(rev 2)* That 40 min per arch always covers an upload: 38 min is the slowest seen, in 7 uploads. A slower one would eat into D6a's margin first (14 min, or about 11 min after D17's cleanup time *(rev 3)*).
- *(rev 3)* That the runner's snapcraft Python imports launchpadlib, and that the CI credentials may delete the recipe and the repository: the import was checked on the laptop's identical snap revision; no credentialed call was made from the laptop (brief). S7 is the first live proof. If the delete is refused, D17 only warns and S7 fails.
- *(rev 3)* That deleting a recipe after its builds are final is accepted by Launchpad: snapcraft's own `cleanup()` does exactly that on every clean exit.

## 13. Follow-ups (not in this wish)

- **F1** (pre-existing, security): the `Dump snapcraft log on build failure` step prints the whole snapcraft log, including the push URL's netloc with a Launchpad git access token, into the public job log and the PR comment. Run 43838113093 line 981 shows it. The token expires 300 s after creation, so a dump happens after it is dead, but the step should redact `netloc='...'` and `//...@` anyway.
- **F2** *(rev 2, I2: dropped)*. Rev 1 claimed that the upload step would upload unvalidated files when the build step writes no output. That is false: the step's implicit `success()` skips the upload when the build step fails, and `remote-build.sh` always exits 0 and writes `snaps=`. Nothing is left of it.
- **F3** *(rev 3: resolved, moved into this wish)*. Rev 2 recorded the Launchpad leftovers as a follow-up with priority next. The maintainer's «Approve, and add Launchpad cleanup» moved the cleanup into this wish: the per-attempt cleanup is D14–D17, and the backlog sweep is D18.
- **F4** (outward-facing, needs the maintainer's go): add the root cause (§3.1, §3.3) to canonical/craft-application#993.
