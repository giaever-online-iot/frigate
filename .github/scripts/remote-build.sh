#!/usr/bin/env bash
# remote-build.sh — `snapcraft remote-build` for the given archs. When Launchpad
# built an arch but the DOWNLOAD of its artifact broke, start a NEW remote build
# of just the archs still missing, within MAX_ATTEMPTS and BUILD_BUDGET.
#
# Why: the Launchpad build can SUCCEED while snapcraft's download of the artifact
# breaks mid-stream ("Connection broken: IncompleteRead"; PR 9 and PR 10, the
# first two two-arch runs). That leaves a truncated .snap on disk which would
# fail to unsquash at upload. Every fetched snap is validated and a truncated
# one is dropped, so a bad file never reaches `snapcraft upload`.
#
# Why a new build and not `--recover`: snapcraft 9.2.1 creates the Launchpad
# repository under its remote-build project (~<owner>/<project>/+git/<id>), but
# `--recover` looks it up without the project (~<owner>/+git/<id>), so recovery
# never finds it (PR 10: "Could not find repository" for the very id attempt 1
# had pushed). A new build walks the same path attempt 1 does on every run.
#
# Each attempt gets its own build id. snapcraft's id is an md5 over the CONTENTS
# of every file in the project dir, .git included (craft_application
# remote/utils.py _compute_hash), so the attempt number written to
# .git/remote-build-attempt changes it, while the source snapcraft pushes stays
# the PR's commit (nothing under .git is committed). Removed at exit.
#
# Exit 75 ("Timed out waiting for build.") is snapcraft's answer to ANY
# TimeoutError while it monitors the build, not only to its own deadline: a
# Launchpad API call that times out at the socket ends the attempt the same way
# (PR 10: 13 min into an 18000 s timeout). Launchpad's state is then unknown and
# nothing was fetched, so the retry builds every missing arch except one the last
# state line reported Stopped. A real deadline is never retried: it ends only once
# the whole budget is used, so the budget check below always refuses it.
#
# Not retried: an arch Launchpad reported Stopped (a genuine build failure), or,
# after any exit other than 75, an arch it did not report as Succeeded; it is left
# to the caller's completeness gate, as before.
# A rebuild only starts if the previous attempt's duration still fits in
# BUILD_BUDGET, and each attempt passes --launchpad-timeout=<budget left>, so the
# job reaches its upload step inside GitHub's 6 h job limit. No attempt starts
# with less than 1 s left: snapcraft reads --launchpad-timeout=0 as "no timeout"
# and a negative value as an internal error.
#
# Fetch (D2-D5): at "Fetching build artifacts..." the script resolves the artifact URLs, stops
# snapcraft's group, and downloads each arch itself with a stall limit and bounded tries.
# Cleanup (D15-D17): after an attempt that reached Fetching with a known build path, the helper
# lp-cleanup.py deletes that attempt's Launchpad recipe and repository, bounded by CLEANUP_TIMEOUT.
# It never decides the build, and nothing it prints is echoed: only fixed lines reach the log.
#
# Usage:  remote-build.sh <comma-separated-archs>        # e.g. amd64,arm64,armhf
# Env:    MAX_ATTEMPTS (default 3), RETRY_DELAY seconds (default 15),
#         BUILD_BUDGET seconds for all attempts (default 21600 - 1200 - 2400 x archs, D6a:
#           15600 s for two archs; leaves each arch's upload and the rest of the job their time),
#         FETCH_ATTEMPTS tries per artifact download (default 3),
#         FETCH_STALL_RATE bytes/s below which a download counts as stalled (default 10240),
#         FETCH_STALL_SECS seconds of stall before a download is cut (default 300),
#         STOP_GRACE seconds a stopped child gets before KILL (default 10),
#         TIMEOUT_GRACE seconds added to the budget left for the snapcraft timeout (default 60),
#         CLEANUP_TIMEOUT seconds the Launchpad cleanup may take (default 60),
#         SNAPCRAFT_PYTHON snapcraft's own Python, which has launchpadlib
#           (default /snap/snapcraft/current/bin/python)
#         (a value that is not an integer in range gets a ::warning:: and the default)
#         GITHUB_OUTPUT (optional) — receives "snaps=<valid-count>"
# Exit:   0 always (partial-tolerant).
set -uo pipefail

ARCHS="${1:?usage: remote-build.sh <archs>, e.g. amd64,arm64,armhf}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# $1 = variable name, $2 = default, $3 = smallest valid value. Keeps the variable if it
# holds an integer >= $3; otherwise warns (on stdout, where the Actions runner reads
# workflow commands) and sets the default.
int_or_default() {
    local v="${!1:-$2}"
    case "$v" in
        ''|*[!0-9]*) ;;
        *) if [ "${#v}" -le 9 ] && [ "$((10#$v))" -ge "$3" ]; then printf -v "$1" '%s' "$((10#$v))"; return; fi ;;
    esac
    echo "::warning::$1='$v' is not an integer >= $3; using $2"
    printf -v "$1" '%s' "$2"
}
IFS=',' read -ra WANT <<< "$ARCHS"
want="${#WANT[@]}"
# D6a: the default budget leaves room for the uploads after this step: GitHub's 21600 s job
# limit, minus 1200 s (setup, this step's overshoot, cleanup, the steps after, margin), minus
# 2400 s per arch uploaded (the slowest upload seen took 38 min). At least 1 s.
DEFAULT_BUDGET=$((21600 - 1200 - 2400 * want))   # D6a
[ "$DEFAULT_BUDGET" -ge 1 ] || DEFAULT_BUDGET=1
int_or_default MAX_ATTEMPTS 3 1
int_or_default RETRY_DELAY 15 0
int_or_default BUILD_BUDGET "$DEFAULT_BUDGET" 1
int_or_default FETCH_ATTEMPTS 3 1
int_or_default FETCH_STALL_RATE 10240 1
int_or_default FETCH_STALL_SECS 300 1
int_or_default STOP_GRACE 10 0
int_or_default TIMEOUT_GRACE 60 0
int_or_default CLEANUP_TIMEOUT 60 1
# D16: snapcraft's own Python, which has launchpadlib (the runner's apt Python has not).
SNAPCRAFT_PYTHON="${SNAPCRAFT_PYTHON:-/snap/snapcraft/current/bin/python}"

# The snap's name: the artifacts are <name>_<version>_<arch>.snap (D5), the build ids
# snapcraft-<name>-<32 hex> (D15).
snap_name="$(sed -n 's/^name:[[:space:]]*\([a-z0-9-]\{1,40\}\)[[:space:]]*$/\1/p' snap/snapcraft.yaml 2>/dev/null | head -n1)"
LP_API=https://api.launchpad.net/devel

# 0 iff $1 is a complete, readable squashfs. `unsquashfs -l` reads the inode and
# directory tables (near the END of the archive), so a truncated download fails
# here — unlike a superblock-only check, which a tail-truncated file would pass.
snap_ok() { unsquashfs -l "$1" >/dev/null 2>&1; }

# Drop truncated/corrupt artifacts so a bad file never reaches `snapcraft upload`.
prune_corrupt() {
    local f
    for f in ./*.snap; do
        [ -e "$f" ] || continue
        if ! snap_ok "$f"; then
            echo "discarding corrupt/truncated artifact: $f"
            rm -f "$f"
        fi
    done
}

# 0 iff a snap for arch $1 is in the project dir (run after prune_corrupt). Same suffix
# match as the workflow's upload step ("${SNAP_NAME}"*"${arch}".snap).
have_arch() { local f; for f in ./*"$1".snap; do [ -e "$f" ] && return 0; done; return 1; }

valid_count() { local a n=0; for a in "${WANT[@]}"; do have_arch "$a" && n=$((n + 1)); done; echo "$n"; }

missing_archs() { local a out=(); for a in "${WANT[@]}"; do have_arch "$a" || out+=("$a"); done; (IFS=,; echo "${out[*]}"); }

# Missing archs that Launchpad reported as built in the attempt whose output is in $1:
# the last "Succeeded: amd64, arm64" state line snapcraft printed before fetching.
rebuild_archs() {
    local a out=() built
    built=",$(sed -n 's/.*Succeeded: \([^;]*\).*/\1/p' "$1" | tail -n1 | tr -d ' '),"
    for a in "${WANT[@]}"; do
        have_arch "$a" && continue
        case "$built" in *",$a,"*) out+=("$a") ;; esac
    done
    (IFS=,; echo "${out[*]}")
}

# Missing archs to rebuild after an exit 75, whose output is in $1: every missing arch
# except one the last "Stopped: amd64" state line reported (a build failure stays final).
timeout_archs() {
    local a out=() stopped
    stopped=",$(sed -n 's/.*Stopped: \([^;]*\).*/\1/p' "$1" | tail -n1 | tr -d ' '),"
    for a in "${WANT[@]}"; do
        have_arch "$a" && continue
        case "$stopped" in *",$a,"*) ;; *) out+=("$a") ;; esac
    done
    (IFS=,; echo "${out[*]}")
}

# D4.1: this attempt's build path, ~<owner>/<project>/+git/snapcraft-<...>. It comes from the log
# file snapcraft names on the console (its "Using https url for public repository:" debug line),
# else from git's "To https://git.launchpad.net/..." line or Launchpad's merge-proposal hint.
# Only the path is printed. The matched line is never printed, logged or stored, because its
# netloc holds a git access token (D19), and the pattern cannot match ":" or "@".
BUILD_PATH_RE='~[A-Za-z0-9.+_-]+/[A-Za-z0-9.+_-]+/\+git/snapcraft-[A-Za-z0-9.+_-]+'
build_path() {
    local f p=""
    f="$(sed -n "s/.*Logging execution to '\([^']*\)'.*/\1/p" "$1" | tail -n1)"
    if [ -n "$f" ] && [ -f "$f" ]; then
        p="$(grep -F 'Using https url for public repository:' "$f" | grep -oE "path='/${BUILD_PATH_RE}'" | tail -n1)"   # N11
        p="${p#path=\'/}"; p="${p%\'}"
    fi
    [ -n "$p" ] || p="$(grep -oE "(To https://git\.launchpad\.net/|https://code\.launchpad\.net/)${BUILD_PATH_RE}" "$1" \
        | tail -n1 | sed -E 's#^(To https://git\.launchpad\.net/|https://code\.launchpad\.net/)##')"
    printf '%s' "$p"
}

# D4.3: GET $1 into the file $2: at most 3 tries, each with --max-time min(60, budget left),
# none with less than 1 s left. curl's own messages go to a temp file, not the job log.
api_get() {
    local left
    for _ in 1 2 3; do
        left="$(budget_left)"
        [ "$left" -ge 1 ] || { resolve_why="the budget is used up"; return 1; }
        curl --fail --silent --show-error --max-time "$(( left < 60 ? left : 60 ))" -o "$2" "$1" 2>>"$TMPD/curl.err" && return 0   # N19
    done
    resolve_why="the Launchpad API did not answer"
    return 1
}

# D4.2: for each arch of this attempt, the newest "Successfully built" build of its recipe
# (~<owner>/<project>/+snap/<build-name>: the git path with +git -> +snap), and that build's .snap
# URL, written to $TMPD/url.<arch>. Returns 1 with resolve_why set if no URL was found.
resolve_urls() {
    local a self n=0 req
    IFS=',' read -ra req <<< "$build_for"
    rm -f "$TMPD"/url.*
    api_get "${LP_API}/${1/\/+git\//\/+snap\/}/builds" "$TMPD/builds.json" || return 1
    jq -e '.entries | type == "array"' "$TMPD/builds.json" >/dev/null 2>&1 \
        || { resolve_why="the Launchpad API's answer was not the expected JSON"; return 1; }
    for a in "${req[@]}"; do
        self="$(jq -r --arg a "$a" '[.entries[] | select(.arch_tag == $a and .buildstate == "Successfully built")] | sort_by(.datebuilt // "") | last | .self_link // empty' "$TMPD/builds.json" 2>/dev/null)"   # N10 N18
        [ -n "$self" ] || continue
        api_get "${self}?ws.op=getFileUrls" "$TMPD/files.json" || return 1
        jq -r 'if type == "array" then [.[] | strings | select(endswith(".snap"))] | first // empty else empty end' \
            "$TMPD/files.json" > "$TMPD/url.$a" 2>/dev/null
        if [ -s "$TMPD/url.$a" ]; then n=$((n + 1)); else rm -f "$TMPD/url.$a"; fi
    done
    [ "$n" -gt 0 ] || { resolve_why="Launchpad lists no built artifact for this attempt"; return 1; }
}

resolved_archs() { local a out=() req; IFS=',' read -ra req <<< "$build_for"; for a in "${req[@]}"; do [ -s "$TMPD/url.$a" ] && out+=("$a"); done; echo "${out[*]}"; }

# D3a: stop snapcraft's process group by its id (from setsid), never anything matched by name: TERM;
# up to STOP_GRACE s for the group to empty; KILL; then wait until no process of it is left (at
# most 30 s). 0 iff the group is gone. Only then may a fetched file be moved into ./, because
# snapcraft opens every ./<name>_<arch>.snap with "wb" and would truncate it.
stop_group() {
    local target="-$1" i   # N16 the group, not one PID
    kill -TERM -- "$target" 2>/dev/null || return 0
    for ((i = 0; i < STOP_GRACE * 10; i++)); do
        # "gone" relies on bash reaping the setsid child (the group leader, a job of this shell) when SIGCHLD interrupts nap: a zombie leader keeps kill -0 succeeding, so do not move this polling into a subshell
        kill -0 -- "$target" 2>/dev/null || return 0
        nap 0.1
    done
    kill -KILL -- "$target" 2>/dev/null   # N15 KILL after the grace
    for ((i = 0; i < 300; i++)); do
        kill -0 -- "$target" 2>/dev/null || return 0
        nap 0.1
    done
    echo "::warning::snapcraft's process group outlived KILL by 30 s; nothing fetched is moved into place"
    return 1
}

# D5: up to FETCH_ATTEMPTS tries, each from byte 0 (the librarian ignores ranges), each after
# RETRY_DELAY, bounded by the budget left and by the stall limit, and none with less than 1 s left.
# A try counts only if curl exits 0 and the file is a complete squashfs. 0 iff a valid snap is at $3.
fetch_arch() {
    local a="$1" url="$2" dest="$3" k c t0 left
    for ((k = 1; k <= FETCH_ATTEMPTS; k++)); do   # N6
        if [ "$k" -gt 1 ]; then sleep "$RETRY_DELAY"; fi
        left="$(budget_left)"
        [ "$left" -ge 1 ] || { echo "fetch ${a} try ${k}/${FETCH_ATTEMPTS}: not started, the budget is used up"; break; }
        t0="$(date +%s)"
        curl --fail --location --silent --show-error --speed-limit "$FETCH_STALL_RATE" --speed-time "$FETCH_STALL_SECS" \
            --max-time "$left" -o "$dest" "$url" 2>>"$TMPD/curl.err"   # N4 N5 N9
        c=$?
        if [ "$c" -eq 0 ] && snap_ok "$dest"; then   # N7
            echo "fetch ${a} try ${k}/${FETCH_ATTEMPTS}: ok in $(( $(date +%s) - t0 ))s ($(wc -c < "$dest" | tr -d ' ') bytes)"
            return 0
        fi
        if [ "$c" -eq 0 ]; then echo "fetch ${a} try ${k}/${FETCH_ATTEMPTS}: failed: not a valid snap"
        else echo "fetch ${a} try ${k}/${FETCH_ATTEMPTS}: failed: curl exit ${c}"; fi
        rm -f "$dest"
    done
    return 1
}

# D5: one curl per arch still missing after the stop (and the prune), all at once; then each
# fetched file goes into ./. snapcraft's group is gone by now (D3a).
fetch_missing() {
    local a pids=() req
    IFS=',' read -ra req <<< "$build_for"
    for a in "${req[@]}"; do
        have_arch "$a" && continue
        [ -s "$TMPD/url.$a" ] || continue
        fetch_arch "$a" "$(cat "$TMPD/url.$a")" "$TMPD/fetch.$a" &   # N3 parallel
        pids+=("$!")
    done
    [ "${#pids[@]}" -eq 0 ] || wait "${pids[@]}"
    for a in "${req[@]}"; do
        if [ -s "$TMPD/fetch.$a" ]; then place "$a" "$(cat "$TMPD/url.$a")"; fi
    done
}

# D5 (m4): the file name is network data that becomes a path in ./. Take the URL's last segment,
# URL-decode it as snapcraft does, and use it only if it is <snap>_<version>_<arch>.snap for the
# arch fetched, with no "/". Otherwise the arch counts as not fetched.
place() {
    local a="$1" seg name
    seg="${2##*/}"
    name="$(printf '%b' "${seg//%/\\x}")"
    if [[ "$name" == */* ]] || ! [[ "$name" =~ ^${snap_name}_[A-Za-z0-9.+~_-]+_${a}\.snap$ ]]; then   # N17
        echo "::warning::fetch ${a}: the artifact's file name is not <snap>_<version>_${a}.snap; not used"
        rm -f "$TMPD/fetch.$a"
        return 1
    fi
    rm -f "./$name"
    mv "$TMPD/fetch.$a" "./$name"
}

# D15-D17, D19: delete this attempt's Launchpad recipe and repository with lp-cleanup.py. It never
# decides the build: its result only adds one line, and the caller ignores its status. It takes at
# most CLEANUP_TIMEOUT + 5 s. Only the helper reads the credentials file. Its stderr goes to a temp
# file that is never printed, its cache to the temp dir, and xtrace is off around the call. Its
# answer is printed only through the fixed lines below, never echoed.
cleanup_attempt() { # $1 attempt, $2 build path
    local xt=0
    case "$-" in *x*) xt=1 ;; esac
    set +x   # C7 D19
    local name="${2##*/}" helper="$HERE/lp-cleanup.py" res rc line
    local creds="${HOME:-}/.local/share/snapcraft/launchpad-credentials"
    if ! [ -x "$SNAPCRAFT_PYTHON" ]; then
        echo "::warning::Launchpad cleanup skipped: no snapcraft Python with launchpadlib"
        [ "$xt" -eq 0 ] || set -x
        return 0
    fi
    res="$(timeout -s TERM -k 5 "$CLEANUP_TIMEOUT" "$SNAPCRAFT_PYTHON" -I "$helper" attempt --path "$2" \
        --snap-name "$snap_name" --credentials "$creds" --cache-dir "$TMPD/lpcache" 2>>"$TMPD/cleanup.err")"   # C5 C8
    rc=$?
    res="${res%%$'\n'*}"
    if [ "$rc" -eq 124 ] || [ "$rc" -eq 137 ]; then line="::warning::cleanup attempt ${1}: timed out after ${CLEANUP_TIMEOUT}s; left for the sweep"
    elif [ "$rc" -eq 3 ] && [ "$res" = nolib ]; then line="::warning::Launchpad cleanup skipped: no snapcraft Python with launchpadlib"
    elif [ "$rc" -ne 0 ]; then line="::warning::cleanup attempt ${1}: unexpected helper result (exit ${rc}); left for the sweep"
    elif [ "$res" = deleted ]; then line="cleanup attempt ${1}: deleted recipe and repository ${name}"
    elif [ "$res" = gone ]; then line="cleanup attempt ${1}: nothing to delete (already gone)"
    elif [[ "$res" =~ ^busy\ ([A-Za-z\ ]{1,40})$ ]]; then line="::warning::cleanup attempt ${1}: a build is ${BASH_REMATCH[1]}; left for the sweep"
    elif [[ "$res" =~ ^refused\ (owner|project|name|link)$ ]]; then line="::warning::cleanup attempt ${1}: refused (${BASH_REMATCH[1]} check); left for the sweep"
    elif [[ "$res" =~ ^error\ (http\ [0-9]{3}|[A-Za-z_][A-Za-z0-9_]{0,60})$ ]]; then line="::warning::cleanup attempt ${1}: ${res}; left for the sweep"
    else line="::warning::cleanup attempt ${1}: unexpected helper result (exit ${rc}); left for the sweep"
    fi
    echo "$line"
    [ "$xt" -eq 0 ] || set -x
    return "$rc"
}

# P1: right after snapcraft's first output line (so setsid has run, and the FIFO is open), check that $!
# leads its own process group, as stop_group assumes. Under `set -m` setsid forks and $! is not the
# leader: a stop by -$! would find "no such group" and look like success while snapcraft lives. With
# a mismatch there is no stop and no fetch of ours (snapcraft downloads itself, as in the fallback).
# A $! that is already gone is not stopped either, and not warned about. Matched by id, never by name.
check_group() {
    local pg
    pg="$(ps -o pgid= -p "$sc_pid" 2>/dev/null | tr -d ' ')"
    if [ -z "$pg" ]; then return 0; fi
    if [ "$pg" = "$sc_pid" ]; then sc_group=1; return 0; fi
    echo "::warning::snapcraft is not the leader of its own process group; it is not stopped and downloads itself"
}

# D2/D3: at "Fetching build artifacts..." find the artifact URLs. Only with URLs in hand is
# snapcraft stopped and the fetch done here (Task 4). Otherwise snapcraft downloads as before,
# bounded by D6.
on_fetching() {
    local why=""
    path="$(build_path "$LOG")"
    [ "$sc_group" -eq 1 ] || return 0   # P1: snapcraft is not in a group we can stop; it downloads itself
    if [ -z "$path" ]; then why="no build path in snapcraft's output"
    elif [ -z "$snap_name" ]; then why="no name: in snap/snapcraft.yaml"
    elif ! command -v curl >/dev/null 2>&1 || ! command -v jq >/dev/null 2>&1; then why="curl or jq is missing"
    elif ! resolve_urls "$path"; then why="$resolve_why"
    fi
    if [ -n "$why" ]; then
        echo "::warning::could not resolve the artifact URLs (${why}); snapcraft fetches them"
        return 0
    fi
    echo "artifact URLs resolved for: $(resolved_archs)"
    if ! stop_group "$sc_pid"; then return 0; fi   # N1: the group must be gone before any mv (D3a)
    prune_corrupt   # D3a: drop what the stopped snapcraft left half-written
    fetch_missing
}

MARK=.git/remote-build-attempt
# snapcraft's output (D5 parses its state lines) must stay OUT of the project dir:
# snapcraft copies the whole dir and auto-commits every file that is not ignored,
# so a file here would be pushed to the public Launchpad repository and change the
# build id. Each attempt truncates it (`: > "$LOG"` below), so each is parsed on its own.
LOG="$(mktemp "${TMPDIR:-/tmp}/remote-build-out.XXXXXX")"
# Everything else the script writes lives here, never in ./ (W-24 D5a): the FIFO, fetches (D5),
# API answers (D4), the helper's stderr and cache (D16).
TMPD="$(mktemp -d "${TMPDIR:-/tmp}/remote-build-tmp.XXXXXX")"   # N8
rm -f "$MARK"
trap 'rm -f "$MARK" "$LOG"; rm -rf "${TMPD:?}"' EXIT
FIFO="$TMPD/out"; mkfifo "$FIFO" "$TMPD/nap"
exec {NAP_FD}<>"$TMPD/nap"   # a FIFO no one writes: read -t on it is a sleep without `sleep`
nap() { read -r -t "$1" -u "$NAP_FD" _ || :; }
budget_left() { echo $((BUILD_BUDGET - ($(date +%s) - start))); }
[ -d .git ] || echo "::warning::.git is not a directory; a rebuild would reuse attempt 1's build id"

start="$(date +%s)"
build_for="$ARCHS"
attempt=1
while :; do
    left=$((BUILD_BUDGET - ($(date +%s) - start)))
    if [ "$left" -lt 1 ]; then
        echo "::warning::not starting attempt ${attempt}: the ${BUILD_BUDGET}s budget is used up"
        break
    fi
    echo "::group::remote-build attempt ${attempt}/${MAX_ATTEMPTS} (${build_for}; ${left}s of budget left)"
    # A new build every time (never --recover); attempts 2+ write their number into
    # .git so snapcraft computes a new build id. A failed attempt does not abort the
    # script: its exit code is kept (75 = timed out) and what was fetched is validated
    # below.
    if [ "$attempt" -gt 1 ] && [ -d .git ]; then echo "$attempt" > "$MARK"; fi
    t0="$(date +%s)"
    : > "$LOG"   # M12: each attempt is parsed on its own
    fetching=0; sc_group=0; sc_seen=0; path=""
    # D6, D3a: snapcraft and its timeout in a process group of their own. setsid, run in a child
    # that leads no group, makes that child the group's leader, so $! is the group's id. The
    # timeout ends even snapcraft's own (fallback) download by left + TIMEOUT_GRACE, KILL 30 s on.
    setsid timeout -s TERM -k 30 "$((left + TIMEOUT_GRACE))" \
        snapcraft remote-build -v --launchpad-accept-public-upload --build-for="$build_for" \
        --launchpad-timeout="$left" >"$FIFO" 2>&1 &
    sc_pid=$!
    # Read in this shell, not in a pipeline: on_fetching's variables must outlive the loop.
    while IFS= read -r line || [ -n "$line" ]; do
        printf '%s\n' "$line"
        printf '%s\n' "$line" >> "$LOG"
        if [ "$sc_seen" -eq 0 ]; then sc_seen=1; check_group; fi
        if [ "$fetching" -eq 0 ] && [[ "$line" == *"Fetching build artifacts..."* ]]; then
            fetching=1
            on_fetching </dev/null   # nothing in it may read snapcraft's output from our stdin
        fi
    done < "$FIFO"
    wait "$sc_pid"; rc=$?
    t1="$(date +%s)"
    echo "::endgroup::"
    took=$((t1 - t0))
    # D15: clean up an attempt that reached Fetching with its build path known. Its builds were
    # final there (snapcraft's monitor returns only then), its fetch tries are over (on_fetching
    # returned) and snapcraft is gone (wait). An exit 75 or an early error never gets here: its
    # builds may still run, so it is left for the sweep (D18). Not counted in `took` (D17).
    if [ "$fetching" -eq 1 ] && [ -n "$path" ]; then   # D15
        cleanup_attempt "$attempt" "$path" || :   # C4 D17: never decides the build
    fi
    used=$(($(date +%s) - start))   # R1: after the cleanup, so the rebuild check counts its time too
    if [ "$rc" -eq 75 ]; then
        # snapcraft sets its deadline after t0, so the deadline cannot end an attempt
        # shorter than `left`; a shorter one ended on a Launchpad call that timed out.
        if [ "$took" -lt "$left" ]; then kind="a Launchpad call timed out, not the deadline"; else kind="the deadline, or a timeout too close to it to tell"; fi
        echo "::warning::attempt ${attempt}: snapcraft exited 75 after ${took}s of its ${left}s --launchpad-timeout: ${kind}"
    fi

    prune_corrupt
    count="$(valid_count)"
    echo "valid snaps after attempt ${attempt}: ${count}/${want}"
    [ "$count" -ge "$want" ] && break
    if [ "$attempt" -ge "$MAX_ATTEMPTS" ]; then
        echo "::warning::still missing $(missing_archs) after ${MAX_ATTEMPTS} attempts"
        break
    fi
    if [ "$rc" -eq 75 ]; then
        rebuild="$(timeout_archs "$LOG")"
        why="Launchpad reported it Stopped in attempt ${attempt} (a build failure)"
    else
        rebuild="$(rebuild_archs "$LOG")"
        why="Launchpad did not report it Succeeded in attempt ${attempt} (a build failure or an error before the build, not a broken download)"
    fi
    if [ -z "$rebuild" ]; then
        echo "::warning::not rebuilding $(missing_archs): ${why}"
        break
    fi
    if [ $((used + RETRY_DELAY + took)) -gt "$BUILD_BUDGET" ]; then
        echo "::warning::not rebuilding ${rebuild}: attempt ${attempt} took ${took}s, ${used}s of the ${BUILD_BUDGET}s budget are used"
        break
    fi
    echo "incomplete (${count}/${want}) — new remote build of ${rebuild} in ${RETRY_DELAY}s"
    sleep "$RETRY_DELAY"
    build_for="$rebuild"
    attempt=$((attempt + 1))
done

count="$(valid_count)"
ls -1 ./*.snap 2>/dev/null || echo "(no .snap files produced)"
echo "snaps=${count}"
[ -n "${GITHUB_OUTPUT:-}" ] && echo "snaps=${count}" >> "$GITHUB_OUTPUT"
exit 0
