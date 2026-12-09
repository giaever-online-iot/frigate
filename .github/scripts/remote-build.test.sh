#!/usr/bin/env bash
# Stub-driven unit tests for remote-build.sh. No network: fake `snapcraft`,
# `unsquashfs` and `date` on PATH.
#
# The snapcraft stub models what snapcraft 9.2.1 does (W-24 spec §3, D10):
# - the build id is craft_application's _compute_hash: md5 over the
#   concatenated md5 hex digests of every file in the project dir, sorted by
#   path, .git included; file names do not enter it, only contents (tree_id below);
# - `--recover` fails with the text CI got on PR 10 ("Could not find repository
#   at path ~<owner>/+git/snapcraft-frigate-<id>"), because snapcraft looks the
#   repository up without the project it created it under;
# - before fetching, it prints build-state lines on STDERR, where snapcraft's
#   emit.progress puts them in verbose mode (craft_cli messages.py:645-648), the last
#   one listing every arch that built ("Building: amd64; Succeeded: arm64", then
#   "Succeeded: amd64, arm64"); a genuine build failure shows as "Stopped: amd64";
# - `--launchpad-timeout=<s>`: an attempt that would take longer prints one last
#   state line (stderr), "Timed out waiting for build." (stdout: emit.message,
#   messages.py:553), fetches nothing and exits 75;
# - an early exit 75: a Launchpad call that times out while snapcraft monitors the
#   build ends the attempt the same way (craft_application commands/remote.py catches every TimeoutError),
#   long before the deadline, after its last state line and with nothing fetched;
# - a file in the project dir that is neither the tracked snapcraft.yaml nor an
#   ignored frigate_*.snap would be auto-committed and pushed: the stub records it
#   in $work/stray and fails.
# Every call appends "n|id|build-for|recover|launchpad-timeout" to $work/calls.
# `date +%s` reads a fake clock; each snapcraft call advances it by STUB_COST
# seconds (default 60), and each `date +%s` by STUB_DATE_TICK (default 0).
# `sleep` records its argument in $work/sleeps and returns at once.
set -uo pipefail  # no -e: keep all tests running even if one fails

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RB="${RB:-$HERE/remote-build.sh}"   # RB=<mutant> runs the suite against a mutated copy
fail=0
check() { # desc expected actual
  if [ "$2" = "$3" ]; then
    printf 'ok   - %s\n' "$1"
  else
    printf 'FAIL - %s\n       expected: [%s]\n       actual:   [%s]\n' "$1" "$2" "$3"
    fail=1
  fi
}

# snapcraft's build id hash of directory $1 (the stub computes the same in its cwd)
tree_id() { (cd "$1" && find . -type f -print0 | LC_ALL=C sort -z | xargs -0 -r md5sum | awk '{printf "%s", $1}' | md5sum | cut -c1-32); }

# Build a throwaway workspace; $1 = mode -> echoes workdir.
# mode=cut:         PR 10's case. Launchpad builds every requested arch. On call 1 the
#                   download of the FIRST requested arch is cut (truncated file, exit 1),
#                   the others arrive whole; later calls fetch everything whole.
# mode=alwayscut:   like cut, but the first requested arch's download is cut on EVERY call.
# mode=cutthenfail: call 1 as cut; every later call fails before any state line.
# mode=authfail:    snapcraft fails before any build starts (no state line, no file).
# mode=buildfail:   amd64 fails to BUILD on Launchpad (Stopped); the others build and
#                   arrive whole; snapcraft exits 0 (_monitor_and_complete returns 0).
# mode=early75:     call 1 ends as PR 10's second run did: state lines (Pending, then
#                   Building), "Timed out waiting for build." and exit 75 after STUB_COST
#                   seconds, before the deadline, nothing fetched; later calls build and
#                   fetch everything whole.
# mode=early75stopped: as early75, but call 1's last state line reports the FIRST
#                   requested arch Stopped (a build failure) and the others Building.
# mode=alwaysearly75: every call ends as early75's call 1 does.
# mode=cutthen75:   call 1 as cut (the first requested arch cut, the others whole); call 2
#                   ends as early75's call 1 does; later calls fetch everything whole.
# mode=lp:         the W-29 stub, see bin/snapcraft-lp's header.
# Layout: $work/bin (stubs), $work/calls + $work/n + $work/clock (+ stray, sleeps) (stub
# state), $work/proj (the project dir: one tracked file and a .git dir, as a checkout has).
setup() {
  local mode="$1" work bin
  work="$(mktemp -d)"; bin="$work/bin"; mkdir -p "$bin" "$work/proj/.git" "$work/proj/snap" "$work/home"
  echo 'name: frigate' > "$work/proj/snap/snapcraft.yaml"
  echo 'ref: refs/heads/main' > "$work/proj/.git/HEAD"
  echo 1000000 > "$work/clock"
  cat > "$bin/unsquashfs" <<'EOF'
#!/usr/bin/env bash
# stub: `unsquashfs -l <file>` succeeds unless the file is marked CORRUPT
f=""; for f; do :; done
grep -q CORRUPT "$f" 2>/dev/null && exit 1
exit 0
EOF
  cat > "$bin/date" <<EOF
#!/usr/bin/env bash
# stub: \`date +%s\` reads the fake clock (then ticks it) under a lock, because parallel fetch
# stubs advance it too; anything else is the real date
if [ "\${1:-}" = "+%s" ]; then
  exec 9>"$work/clock.lock"; flock 9
  c="\$(cat "$work/clock")"; echo "\$c"; echo \$(( c + \${STUB_DATE_TICK:-0} )) > "$work/clock"
else exec /bin/date "\$@"; fi
EOF
  cat > "$bin/sleep" <<EOF
#!/usr/bin/env bash
# stub: record the delay, do not wait
echo "\$*" >> "$work/sleeps"
EOF
  cat > "$bin/stub-lib.sh" <<'EOF'
# sourced by the W-29 stubs; STUB_WORK is the test's work dir (run() exports it)
W="$STUB_WORK"
seq_next()  { ( flock 9; s=$(( $(cat "$W/seq" 2>/dev/null || echo 0) + 1 )); echo "$s" > "$W/seq"; echo "$s" ) 9>"$W/seq.lock"; }
clock_add() { ( flock 9; echo $(( $(cat "$W/clock") + $1 )) > "$W/clock" ) 9>"$W/clock.lock"; }
EOF
  cat > "$bin/snapcraft-lp" <<'EOF'
#!/usr/bin/env bash
# snapcraft stub, mode lp (W-29). Args: n id build-for launchpad-timeout. As far as
# remote-build.sh can see, it does what snapcraft 9.2.2 and 9.3.0 do:
# - prints "Logging execution to '<file>'"; the file holds the push URL's debug line, whose netloc
#   is a git token (SECRET-TOKEN), if STUB_PATH_IN has "log";
# - prints git's "To https://git.launchpad.net/~owner/project/+git/<name>" ("to") and Launchpad's
#   merge-proposal hint ("mp") on stderr. STUB_PATH_IN defaults to log,to,mp; "none" prints no path;
# - writes this attempt's Launchpad builds for the curl stub to $W/lp/<name>.builds, as lines
#   "arch|state|datebuilt|k". STUB_STOPPED_ARCH makes one arch fail to build; STUB_DUP_BUILD adds
#   an older second successful build of that arch, listed last;
# - prints the state lines, then "Fetching build artifacts...", then "downloads": every 0.1 s it
#   re-opens (truncates) each built ./frigate_0.18.2_<arch>.snap, as snapcraft's "wb" open does,
#   and logs "<seq>|write|<file>" in $W/writes. It does this for STUB_DL_SECS real seconds
#   (default 8). On TERM it logs "TERM n=<n>" in $W/stopped and exits 143, unless
#   STUB_IGNORE_TERM is set;
# - if the download ran to its end ($W/selfend), it leaves whole files. STUB_CUT_FIRST=1 (the
#   default) cuts the first built arch on call 1 only, "all" cuts it on every call, 0 never.
#   A cut is today's ChunkedEncodingError and exit 1.
# STUB_EXIT75: exits 75 after the push ("Timed out waiting for build."). STUB_FAIL_BEFORE_FETCH:
# an error after the push, before Fetching, exit 1. STUB_NO_EOL: the last console line has no newline.
. "$STUB_WORK/bin/stub-lib.sh"
n="$1"; id="$2"; bf="$3"; to="$4"; cost="${STUB_COST:-60}"
name="snapcraft-frigate-$id"; echo "$$" > "$W/sc.pid"
mkdir -p "$W/sclog" "$W/lp"
in=",${STUB_PATH_IN:-log,to,mp},"
log="$W/sclog/$n.log"; : > "$log"
case "$in" in *,log,*) printf "2026-12-08 10:00:00.000 Using https url for public repository: ParseResult(scheme='https', netloc='user:SECRET-TOKEN@git.launchpad.net', path='/~owner/project/+git/%s', params='', query='', fragment='')\n" "$name" >> "$log" ;; esac
echo "Logging execution to '$log'"
[ "${STUB_DL_SECS:-8}" = 0 ] && /bin/sleep 0.3   # an instant download must not end before remote-build.sh's process-group check (P1) on the first line
case "$in" in *,to,*) echo "To https://git.launchpad.net/~owner/project/+git/$name" >&2 ;; esac
case "$in" in *,mp,*) echo "remote:       https://code.launchpad.net/~owner/project/+git/$name/+ref/main/+register-merge" >&2 ;; esac
IFS=',' read -ra req <<< "$bf"
if [ -n "${STUB_FAIL_BEFORE_FETCH:-}" ]; then echo "Craft error: the build request failed" >&2; exit 1; fi
if [ -n "${STUB_EXIT75:-}" ]; then clock_add "$cost"; echo "Building: ${bf//,/, }" >&2; echo "Timed out waiting for build."; exit 75; fi
if [ -n "$to" ] && [ "$to" -gt 0 ] && [ "$cost" -gt "$to" ]; then
  clock_add "$to"; echo "Building: ${bf//,/, }" >&2; echo "Timed out waiting for build."; exit 75
fi
clock_add "$cost"
: > "$W/lp/$name.builds"; ok=(); i=0
for a in "${req[@]}"; do
  k=$(( n * 10 + i )); i=$((i + 1))
  if [ "$a" = "${STUB_STOPPED_ARCH:-}" ]; then echo "$a|Failed to build||$k" >> "$W/lp/$name.builds"; continue; fi
  echo "$a|Successfully built|2026-12-08T1${n}:00:00+00:00|$k" >> "$W/lp/$name.builds"; ok+=("$a")
done
[ -n "${STUB_DUP_BUILD:-}" ] && echo "$STUB_DUP_BUILD|Successfully built|2026-12-08T0${n}:00:00+00:00|$(( n * 10 + 9 ))" >> "$W/lp/$name.builds"
okl="$(IFS=,; echo "${ok[*]}")"
if [ -n "${STUB_STOPPED_ARCH:-}" ]; then
  echo "Stopped: $STUB_STOPPED_ARCH; Succeeded: ${okl//,/, }" >&2
else
  [ "${#req[@]}" -gt 1 ] && echo "Building: ${req[0]}; Succeeded: $(IFS=,; echo "${req[*]:1}" | sed 's/,/, /g')" >&2
  echo "Succeeded: ${okl//,/, }" >&2
fi
trap 'echo "TERM n=$n" >> "$W/stopped"; [ -n "${STUB_IGNORE_TERM:-}" ] || exit 143' TERM
echo "Fetching build artifacts..." >&2
for ((t = 0; t < ${STUB_DL_SECS:-8} * 10; t++)); do
  for a in "${ok[@]}"; do f="frigate_0.18.2_${a}.snap"; printf 'PARTIAL CORRUPT' > "$f"; echo "$(seq_next)|write|$f" >> "$W/writes"; done
  /bin/sleep 0.1 & wait $!
done
echo "n=$n" >> "$W/selfend"
for a in "${ok[@]}"; do printf 'OK' > "frigate_0.18.2_${a}.snap"; done
cut="${STUB_CUT_FIRST:-1}"; rc=0
if [ "${#ok[@]}" -gt 0 ] && { [ "$cut" = all ] || { [ "$cut" = 1 ] && [ "$n" -eq 1 ]; }; }; then
  printf 'CORRUPT' > "frigate_0.18.2_${ok[0]}.snap"
  echo "snapcraft internal error: ChunkedEncodingError(ProtocolError('Connection broken: IncompleteRead(102400 bytes read, 978464768 more expected)'))" >&2
  rc=1
fi
[ -n "${STUB_NO_EOL:-}" ] && printf 'stub-last-line'
exit "$rc"
EOF
  chmod +x "$bin/snapcraft-lp"
  cat > "$bin/snapcraft" <<EOF
#!/usr/bin/env bash
n=0; [ -f "$work/n" ] && n="\$(cat "$work/n")"; n=\$((n+1)); echo "\$n" > "$work/n"
clock_add() { ( flock 9; echo \$(( \$(cat "$work/clock") + \$1 )) > "$work/clock" ) 9>"$work/clock.lock"; }
[ "\$n" -gt 10 ] && { echo "stub: runaway, call \$n" >&2; exit 1; }
recover=0; bf=""; to=""
for a in "\$@"; do
  case "\$a" in
    --recover) recover=1 ;;
    --build-for=*) bf="\${a#--build-for=}" ;;
    --launchpad-timeout=*) to="\${a#--launchpad-timeout=}" ;;
  esac
done
id="\$(find . -type f -print0 | LC_ALL=C sort -z | xargs -0 -r md5sum | awk '{printf "%s", \$1}' | md5sum | cut -c1-32)"
echo "\$n|\$id|\$bf|\$recover|\$to" >> "$work/calls"
stray="\$(find . -path ./.git -prune -o -type f ! -name snapcraft.yaml ! -name 'frigate_*.snap' -print)"
if [ -n "\$stray" ]; then
  echo "call \$n: \$stray" >> "$work/stray"
  echo "stub: these files would be committed and pushed: \$stray" >&2; exit 1
fi
cost="\${STUB_COST:-60}"
if [ "\$recover" -eq 1 ]; then
  echo "Recovering build snapcraft-frigate-\$id"
  echo "Could not find repository at path ~owner/+git/snapcraft-frigate-\$id" >&2; exit 1
fi
if [ "$mode" = lp ]; then exec "$work/bin/snapcraft-lp" "\$n" "\$id" "\$bf" "\$to"; fi
if [ "$mode" = authfail ] || { [ "$mode" = cutthenfail ] && [ "\$n" -gt 1 ]; }; then
  echo "Craft error: authorization failed" >&2; exit 1
fi
IFS=',' read -ra req <<< "\$bf"
first="\${req[0]}"
if [ -n "\$to" ] && [ "\$to" -gt 0 ] && [ "\$cost" -gt "\$to" ]; then
  clock_add \$to
  echo "Succeeded: \$first" >&2
  echo "Timed out waiting for build."
  echo "To resume, run 'snapcraft remote-build --recover'"
  exit 75
fi
early=0
case "$mode" in
  early75|early75stopped) [ "\$n" -eq 1 ] && early=1 ;;
  alwaysearly75) early=1 ;;
  cutthen75) [ "\$n" -eq 2 ] && early=1 ;;
esac
if [ "\$early" -eq 1 ]; then
  clock_add \$cost
  echo "Pending: \$(echo "\$bf" | sed 's/,/, /g')" >&2
  rest="\$(IFS=,; echo "\${req[*]:1}" | sed 's/,/, /g')"
  if [ "$mode" = early75stopped ]; then
    echo "Stopped: \$first\${rest:+; Building: \$rest}" >&2
  else
    echo "Building: \$(echo "\$bf" | sed 's/,/, /g')" >&2
  fi
  echo "Timed out waiting for build."
  echo "To resume, run 'snapcraft remote-build --recover'"
  exit 75
fi
clock_add \$cost
if [ "$mode" = buildfail ]; then
  ok=(); for a in "\${req[@]}"; do [ "\$a" = amd64 ] || ok+=("\$a"); done
  echo "Stopped: amd64; Succeeded: \$(IFS=,; echo "\${ok[*]}" | sed 's/,/, /g')" >&2
  for a in "\${ok[@]}"; do printf 'OK' > "frigate_0.18.2_\${a}.snap"; done
  exit 0
fi
if [ "\${#req[@]}" -gt 1 ]; then
  echo "Building: \$first; Succeeded: \$(IFS=,; echo "\${req[*]:1}" | sed 's/,/, /g')" >&2
fi
echo "Succeeded: \$(echo "\$bf" | sed 's/,/, /g')" >&2
echo "Fetching build artifacts..." >&2
for a in "\${req[@]}"; do printf 'OK' > "frigate_0.18.2_\${a}.snap"; done
if [ "$mode" = alwayscut ] || [ "\$n" -eq 1 ]; then
  printf 'CORRUPT' > "frigate_0.18.2_\${first}.snap"
  echo "snapcraft internal error: ChunkedEncodingError(ProtocolError('Connection broken: IncompleteRead(578594 bytes read, 1109240798 more expected)'))" >&2
  exit 1
fi
exit 0
EOF
  cat > "$bin/curl" <<'EOF'
#!/usr/bin/env bash
# curl stub (W-29): Launchpad's anonymous API and its librarian, offline. Each call is logged in
# $W/curl.log as "<seq>|<kind>|<url>|<max-time>|<speed-limit>|<speed-time>|<resume>|<out>"
# (kind: builds, files, fetch). Fetch tries also log "<seq>|start|<arch>" and "<seq>|end|<arch>",
# and $W/curl.active counts the tries running.
# A "+" in a query value must be sent as %2B (spec R5): a bare one fails the call (exit 3) and is
# logged in $W/r5.
# Knobs:
# - STUB_API_COST: fake seconds per API call (default 0). STUB_API_DELAY: real seconds.
# - STUB_API_FAIL=builds|files: that call exits 22. STUB_API_BODY=html: a 200 that is not JSON.
# - STUB_FILES_NOSNAP=1: getFileUrls lists only a build log.
# - STUB_FILENAME_<arch>: the file name in that arch's .snap URL.
# - STUB_FETCH_<arch>: the outcome of each fetch try, consumed in order over the whole run, the
#   last one repeating. ok | cut (part written, exit 18) | stall (exit 28) | corrupt (exit 0, bad
#   content). Default ok.
# - STUB_FETCH_COST: fake seconds per fetch try (default 0). STUB_FETCH_REAL: real seconds per try.
# The files it writes go to curl's -o target (or stdout).
. "$STUB_WORK/bin/stub-lib.sh"
out=""; mt=""; sl=""; st=""; resume=0; url=""
while [ $# -gt 0 ]; do
  case "$1" in
    -o|--output) out="$2"; shift ;;
    --max-time) mt="$2"; shift ;;
    --speed-limit) sl="$2"; shift ;;
    --speed-time) st="$2"; shift ;;
    -C|--continue-at) resume=1; shift ;;
    -*) ;;
    *) url="$1" ;;
  esac
  shift
done
emit() { if [ -n "$out" ]; then cat > "$out"; else cat; fi; }
case "$url" in *\?*+*) echo "$url" >> "$W/r5"; exit 3 ;; esac
case "$url" in
  */builds) kind=builds ;;
  *\?ws.op=getFileUrls) kind=files ;;
  */+files/*) kind=fetch ;;
  *) echo "curl stub: unexpected URL" >&2; exit 6 ;;
esac
echo "$(seq_next)|$kind|$url|$mt|$sl|$st|$resume|$out" >> "$W/curl.log"
if [ "$kind" != fetch ]; then
  clock_add "${STUB_API_COST:-0}"
  [ -n "${STUB_API_DELAY:-}" ] && /bin/sleep "$STUB_API_DELAY"
  [ "${STUB_API_FAIL:-}" = "$kind" ] && { echo "curl: (22) The requested URL returned error: 503" >&2; exit 22; }
  [ "${STUB_API_BODY:-}" = html ] && { echo '<html>Launchpad is down</html>' | emit; exit 0; }
fi
case "$kind" in
  builds)
    name="$(basename "$(dirname "$url")")"; base="${url%/builds}"
    while IFS='|' read -r a s d k; do
      jq -cn --arg a "$a" --arg s "$s" --arg d "$d" --arg l "$base/+build/$k" \
        '{arch_tag: $a, buildstate: $s, datebuilt: (if $d == "" then null else $d end), self_link: $l}'
    done < "$W/lp/$name.builds" | jq -cs '{total_size: length, start: 0, entries: .}' | emit ;;
  files)
    b="${url%\?ws.op=getFileUrls}"; k="${b##*/+build/}"; name="$(basename "$(dirname "$(dirname "$b")")")"
    a="$(awk -F'|' -v k="$k" '$4 == k {print $1}' "$W/lp/$name.builds")"
    fn_var="STUB_FILENAME_$a"; fn="${!fn_var:-frigate_0.18.2_${a}.snap}"
    web="https://launchpad.net/~owner/project/+snap/$name/+build/$k/+files"
    if [ -n "${STUB_FILES_NOSNAP:-}" ]; then jq -cn --arg l "$web/buildlog_snap_ubuntu_${a}.txt.gz" '[$l]' | emit
    else jq -cn --arg l "$web/buildlog_snap_ubuntu_${a}.txt.gz" --arg u "$web/$fn" '[$l, $u]' | emit; fi ;;
  fetch)
    k="${url##*/+build/}"; k="${k%%/*}"; name="${url%/+build/*}"; name="${name##*/}"
    a="$(awk -F'|' -v k="$k" '$4 == k {print $1}' "$W/lp/$name.builds")"
    ( flock 9; echo $(( $(cat "$W/curl.active" 2>/dev/null || echo 0) + 1 )) > "$W/curl.active" ) 9>"$W/curl.active.lock"
    echo "$(seq_next)|start|$a" >> "$W/curl.log"
    plan_var="STUB_FETCH_$a"; IFS=',' read -ra outcomes <<< "${!plan_var:-ok}"
    try=$(( $(cat "$W/fetch.$a.n" 2>/dev/null || echo 0) + 1 )); echo "$try" > "$W/fetch.$a.n"
    o="${outcomes[$(( try <= ${#outcomes[@]} ? try - 1 : ${#outcomes[@]} - 1 ))]}"
    /bin/sleep "${STUB_FETCH_REAL:-0}"
    clock_add "${STUB_FETCH_COST:-0}"
    case "$o" in
      ok)      printf 'FETCHED %s' "$a" | emit; rc=0 ;;
      corrupt) printf 'CORRUPT body' | emit; rc=0 ;;
      cut)     printf 'PARTIAL CORRUPT' | emit; echo "curl: (18) end of response with 977 bytes missing" >&2; rc=18 ;;
      stall)   printf 'PARTIAL CORRUPT' | emit; echo "curl: (28) Operation too slow" >&2; rc=28 ;;
    esac
    echo "$(seq_next)|end|$a" >> "$W/curl.log"
    ( flock 9; echo $(( $(cat "$W/curl.active") - 1 )) > "$W/curl.active" ) 9>"$W/curl.active.lock"
    exit "$rc" ;;
esac
EOF
  cat > "$bin/snapcraft-python" <<'EOF'
#!/usr/bin/env bash
# SNAPCRAFT_PYTHON stub (W-29): never contacts Launchpad. Each call appends
# "<seq>|<argv>|alive=<snapcraft stub still running 0/1>|active=<fetch tries running>|tmptoken=<0/1>"
# to $W/helper.calls, and writes a file into the --cache-dir it is given (case 27).
# STUB_HELPER_COST: seconds the call adds to the fake clock (default 0).
# STUB_HELPER: ok (default, prints "deleted") | already-gone ("gone") | busy ("busy Currently
# building") | fail (exit 1; a body holding SECRET-TOKEN on stdout and stderr) | hang (ignores TERM,
# runs about 20 s) | nolib (prints "nolib", exit 3).
. "$STUB_WORK/bin/stub-lib.sh"
alive=0; p="$(cat "$W/sc.pid" 2>/dev/null)"; [ -n "$p" ] && kill -0 "$p" 2>/dev/null && alive=1
active="$(cat "$W/curl.active" 2>/dev/null || echo 0)"
cache=""; prev=""; for x in "$@"; do [ "$prev" = --cache-dir ] && cache="$x"; prev="$x"; done
tok=0; [ -n "$cache" ] && grep -rqs SECRET-TOKEN "$(dirname "$cache")" && tok=1
echo "$(seq_next)|$*|alive=$alive|active=$active|tmptoken=$tok" >> "$W/helper.calls"
clock_add "${STUB_HELPER_COST:-0}"   # the cleanup takes fake time (case 30)
echo "$EPOCHSECONDS" >> "$W/helper.t0"   # plan rev 2: real start time (date is the fake clock), case 24
[ -n "$cache" ] && mkdir -p "$cache" && echo cached > "$cache/stub-cache-file"
case "${STUB_HELPER:-ok}" in
  ok) echo deleted ;;
  already-gone) echo gone ;;
  busy) echo "busy Currently building" ;;
  fail) echo '{"error": "SECRET-TOKEN in a response body"}'; echo 'Traceback: SECRET-TOKEN' >&2; exit 1 ;;
  hang) trap '' TERM; for i in $(seq 1 200); do /bin/sleep 0.1; done; echo hang >> "$W/helper.selfend"; echo deleted ;;
  nolib) echo nolib; exit 3 ;;
esac
EOF
  cat > "$bin/mv" <<'EOF'
#!/usr/bin/env bash
# mv stub (W-29): moves, then logs "<seq>|mv|<target's base name>" in $W/writes, so a test can see
# whether snapcraft's stub wrote to a file after the script moved it into place.
. "$STUB_WORK/bin/stub-lib.sh"
/bin/mv "$@" || exit
for last; do :; done
echo "$(seq_next)|mv|$(basename "$last")" >> "$W/writes"
EOF
  chmod +x "$bin/curl" "$bin/mv" "$bin/snapcraft-python"
  chmod +x "$bin/unsquashfs" "$bin/date" "$bin/sleep" "$bin/snapcraft"
  echo "$work"
}

run() { # $1 = work, $2 = archs, then env assignments -> stdout+stderr of the script
  local work="$1" archs="$2"; shift 2
  local home_arg=(HOME="$work/home")
  [ "${1:-}" = UNSET_HOME=1 ] && { shift; home_arg=(-u HOME); }   # case 28
  ( cd "$work/proj" && env "${home_arg[@]}" PATH="$work/bin:$PATH" MAX_ATTEMPTS=3 RETRY_DELAY=0 TMPDIR="$work" \
      STUB_WORK="$work" SNAPCRAFT_PYTHON="$work/bin/snapcraft-python" \
      "$@" timeout 120 bash "$RB" "$archs" ) 2>&1
}
hcalls() { [ -f "$1/helper.calls" ] && wc -l < "$1/helper.calls" | tr -d ' ' || echo 0; }   # work
hcall()  { sed -n "${2}p" "$1/helper.calls" 2>/dev/null; }                                # work, nth
runx() { # run() under bash -x (case 26)
  local work="$1" archs="$2"; shift 2
  ( cd "$work/proj" && env PATH="$work/bin:$PATH" MAX_ATTEMPTS=3 RETRY_DELAY=0 TMPDIR="$work" \
      STUB_WORK="$work" SNAPCRAFT_PYTHON="$work/bin/snapcraft-python" \
      "$@" timeout 120 bash -x "$RB" "$archs" ) 2>&1
}
proj_files() { find "$1/proj" -path "$1/proj/.git" -prune -o -type f ! -name snapcraft.yaml -print | sed "s|^$1/proj/||" | sort | tr '\n' ' ' | sed 's/ $//'; }
snaps_line() { printf '%s\n' "$1" | grep -oE 'snaps=[0-9]+' | tail -1; }
log_n()    { local n; n="$(grep -c -- "$2" "$1/curl.log" 2>/dev/null)"; echo "${n:-0}"; }       # work, pattern: 0 when there is no curl.log
curl_n()   { log_n "$1" "^[0-9]*|$2|"; }                                                          # work, kind
curl_f()   { grep "^[0-9]*|$2|" "$1/curl.log" 2>/dev/null | sed -n "${3}p" | cut -d'|' -f"$4"; } # work, kind, nth, field
no_token() { printf '%s\n' "$1" | grep -c SECRET-TOKEN; }                                          # output
token_files() { grep -rl SECRET-TOKEN "$1" 2>/dev/null | grep -v -e '/sclog/' -e '/bin/' | wc -l | tr -d ' '; }   # work: not the stubs' own source (bin/) or the stub's log (sclog/)
stopped_by() { sort -u "$1/stopped" 2>/dev/null | tr '\n' ' ' | sed 's/ $//'; }   # work -> "TERM n=1" etc., once each
calls()      { [ -f "$1/calls" ] && wc -l < "$1/calls" | tr -d ' ' || echo 0; }
field()      { sed -n "${2}p" "$1/calls" | cut -d'|' -f"$3"; }   # work, call n, field
on_disk()    { (cd "$1/proj" && ls -1 ./*.snap 2>/dev/null | sed 's|^\./||' | tr '\n' ' ' | sed 's/ $//'); }
corrupt()    { grep -l CORRUPT "$1"/proj/*.snap 2>/dev/null | wc -l | tr -d ' '; }
strays()     { [ -f "$1/stray" ] && wc -l < "$1/stray" | tr -d ' ' || echo 0; }
warned()     { printf '%s\n' "$1" | grep -c -- "^::warning::$2"; }       # output, warning prefix
written_after_mv() { # work -> number of stub writes to a file after the script's mv of that file
  [ -f "$1/writes" ] || { echo 0; return; }
  awk -F'|' '$2 == "mv" {mv[$3] = $1 + 0} $2 == "write" {s[NR] = $1 + 0; f[NR] = $3}
             END {n = 0; for (i in s) if ((f[i] in mv) && s[i] > mv[f[i]]) n++; print n}' "$1/writes"
}
content() { cat "$1/proj/frigate_0.18.2_$2.snap" 2>/dev/null; }   # work, arch
min_timeout() { cut -d'|' -f5 "$1/calls" | sort -n | head -1; }

# --- PR 10's case: amd64 download cut, arm64 whole -> one NEW build of amd64 only ---
work="$(setup cut)"
clean_id="$(tree_id "$work/proj")"
out="$(run "$work" amd64,arm64 STUB_COST=1726 BUILD_BUDGET=18000)"
check "cut: reports 2 valid snaps"              "snaps=2" "$(snaps_line "$out")"
check "cut: 2 snapcraft calls"                  "2"       "$(calls "$work")"
check "cut: no call uses --recover"             "0 0"     "$(field "$work" 1 4) $(field "$work" 2 4)"
check "cut: call 1 builds both archs"           "amd64,arm64" "$(field "$work" 1 3)"
check "cut: call 1 id is the clean tree's (no marker)" "$clean_id" "$(field "$work" 1 2)"
check "cut: call 2 rebuilds only amd64"         "amd64"   "$(field "$work" 2 3)"
check "cut: call 2 has a new build id"          "differ"  "$( [ "$(field "$work" 1 2)" != "$(field "$work" 2 2)" ] && echo differ || echo same )"
check "cut: both snaps on disk"                 "frigate_0.18.2_amd64.snap frigate_0.18.2_arm64.snap" "$(on_disk "$work")"
check "cut: no corrupt file remains"            "0"       "$(corrupt "$work")"
check "cut: call 1 timeout is the whole budget" "18000"   "$(field "$work" 1 5)"
check "cut: call 2 timeout is what is left"     "16274"   "$(field "$work" 2 5)"
check "cut: no stray file in the project dir at any call" "0" "$(strays "$work")"
check "cut: attempt marker removed at exit"     "absent"  "$( [ -e "$work/proj/.git/remote-build-attempt" ] && echo present || echo absent )"
check "cut: no temp files left behind"          "0"       "$(find "$work" -maxdepth 1 -name 'remote-build-*' | wc -l | tr -d ' ')"
rm -rf "$work"

# --- one arch, its download cut: nothing valid is fetched, so the tree is as it was
#     and only the attempt marker can give call 2 a new build id ---
work="$(setup cut)"
out="$(run "$work" amd64)"
check "single cut: reports 1 valid snap"        "snaps=1" "$(snaps_line "$out")"
check "single cut: 2 snapcraft calls"           "2"       "$(calls "$work")"
check "single cut: call 2 has a new build id"   "differ"  "$( [ "$(field "$work" 1 2)" != "$(field "$work" 2 2)" ] && echo differ || echo same )"
rm -rf "$work"

# --- the cut repeats: bounded at MAX_ATTEMPTS, each attempt a new id, exit 0 ---
work="$(setup alwayscut)"
out="$(run "$work" amd64,arm64)"
rc=$?
check "alwayscut: exactly 3 snapcraft calls"    "3"       "$(calls "$work")"
check "alwayscut: reports 1 valid snap"         "snaps=1" "$(snaps_line "$out")"
check "alwayscut: exit 0 (tolerant)"            "0"       "$rc"
check "alwayscut: 3 distinct build ids"         "3"       "$(cut -d'|' -f2 "$work/calls" | sort -u | wc -l | tr -d ' ')"
check "alwayscut: retries rebuild only amd64"   "amd64 amd64" "$(field "$work" 2 3) $(field "$work" 3 3)"
check "alwayscut: only the valid arm64 kept"    "frigate_0.18.2_arm64.snap" "$(on_disk "$work")"
check "alwayscut: no stray file at any call"    "0"       "$(strays "$work")"
rm -rf "$work"

# --- a retry that fails before printing any state: attempt 1's "Succeeded" line must
#     not be read again (the output is parsed per attempt) ---
work="$(setup cutthenfail)"
out="$(run "$work" amd64,arm64)"
check "cutthenfail: exactly 2 snapcraft calls"  "2"       "$(calls "$work")"
check "cutthenfail: keeps the valid arm64"      "snaps=1" "$(snaps_line "$out")"
check "cutthenfail: says attempt 2 built nothing" "1"     "$(warned "$out" 'not rebuilding amd64: Launchpad did not report it Succeeded in attempt 2')"
rm -rf "$work"

# --- a genuine BUILD failure is not rebuilt: keep what built, one call, exit 0 ---
work="$(setup buildfail)"
out="$(run "$work" amd64,arm64,armhf)"
rc=$?
check "buildfail: 1 snapcraft call"             "1"       "$(calls "$work")"
check "buildfail: reports 2 valid snaps"        "snaps=2" "$(snaps_line "$out")"
check "buildfail: exit 0 (tolerant)"            "0"       "$rc"
check "buildfail: says why it does not rebuild" "1"       "$(warned "$out" 'not rebuilding amd64: Launchpad did not report it Succeeded')"
rm -rf "$work"

# --- snapcraft fails before building (auth, network): one call, nothing to rebuild ---
work="$(setup authfail)"
out="$(run "$work" amd64,arm64)"
check "authfail: 1 snapcraft call"              "1"       "$(calls "$work")"
check "authfail: reports 0 valid snaps"         "snaps=0" "$(snaps_line "$out")"
check "authfail: says why it does not rebuild"  "1"       "$(warned "$out" 'not rebuilding amd64,arm64: Launchpad did not report it Succeeded')"
rm -rf "$work"

# --- PR 9's timing: an attempt of 15022 s leaves no room for a second in 18000 s ---
work="$(setup cut)"
out="$(run "$work" amd64,arm64 STUB_COST=15022 BUILD_BUDGET=18000)"
check "budget: 1 snapcraft call"                "1"       "$(calls "$work")"
check "budget: keeps the valid arm64"           "snaps=1" "$(snaps_line "$out")"
check "budget: says why it does not rebuild"    "1"       "$(warned "$out" 'not rebuilding amd64: attempt 1 took 15022s')"
rm -rf "$work"

# --- the timeout is hit: snapcraft prints one more "Succeeded: amd64", fetches nothing,
#     exits 75; the budget is used up, so nothing is rebuilt ---
work="$(setup cut)"
out="$(run "$work" amd64,arm64 STUB_COST=20000 BUILD_BUDGET=18000)"
check "timeout: 1 snapcraft call"               "1"       "$(calls "$work")"
check "timeout: call 1 got the whole budget"    "18000"   "$(field "$work" 1 5)"
check "timeout: nothing fetched"                "snaps=0" "$(snaps_line "$out")"
check "timeout: says why it does not rebuild"   "1"       "$(warned "$out" 'not rebuilding amd64,arm64: attempt 1 took 18000s')"
check "timeout: says it was the deadline"       "1"       "$(warned "$out" 'attempt 1: snapcraft exited 75 after 18000s of its 18000s --launchpad-timeout: the deadline, or a timeout too close to it to tell')"
rm -rf "$work"

# --- PR 10's second run: snapcraft exits 75 ("Timed out waiting for build.") 869 s into
#     the attempt (782 s after it set its 18000 s timeout), both archs still Building,
#     nothing fetched. Not the deadline, so a NEW build of every missing arch, with a new
#     build id ---
work="$(setup early75)"
out="$(run "$work" amd64,arm64 STUB_COST=869 BUILD_BUDGET=18000)"
check "early75: 2 snapcraft calls"              "2"       "$(calls "$work")"
check "early75: call 2 rebuilds every missing arch" "amd64,arm64" "$(field "$work" 2 3)"
check "early75: call 2 has a new build id"      "differ"  "$( [ "$(calls "$work")" -ge 2 ] && [ "$(field "$work" 1 2)" != "$(field "$work" 2 2)" ] && echo differ || echo same )"
check "early75: call 2 timeout is what is left" "17131"   "$(field "$work" 2 5)"
check "early75: reports 2 valid snaps"          "snaps=2" "$(snaps_line "$out")"
check "early75: says it was not the deadline"   "1"       "$(warned "$out" 'attempt 1: snapcraft exited 75 after 869s of its 18000s --launchpad-timeout: a Launchpad call timed out, not the deadline')"
rm -rf "$work"

# --- an early exit 75 with the first arch already Stopped (a build failure): only the
#     other arch is rebuilt ---
work="$(setup early75stopped)"
out="$(run "$work" amd64,arm64 STUB_COST=869)"
check "early75stopped: 2 snapcraft calls"       "2"       "$(calls "$work")"
check "early75stopped: call 2 rebuilds only arm64" "arm64" "$(field "$work" 2 3)"
check "early75stopped: reports 1 valid snap"    "snaps=1" "$(snaps_line "$out")"
rm -rf "$work"

# --- the only arch Stopped, then exit 75: nothing to rebuild ---
work="$(setup early75stopped)"
out="$(run "$work" amd64 STUB_COST=869)"
check "early75 all stopped: 1 snapcraft call"   "1"       "$(calls "$work")"
check "early75 all stopped: says it was Stopped" "1"      "$(warned "$out" 'not rebuilding amd64: Launchpad reported it Stopped in attempt 1')"
rm -rf "$work"

# --- an early exit 75 on every attempt: bounded at MAX_ATTEMPTS, each a new id, exit 0 ---
work="$(setup alwaysearly75)"
out="$(run "$work" amd64,arm64 STUB_COST=869)"
rc=$?
check "alwaysearly75: exactly 3 snapcraft calls" "3"      "$(calls "$work")"
check "alwaysearly75: 3 distinct build ids"     "3"       "$(cut -d'|' -f2 "$work/calls" | sort -u | wc -l | tr -d ' ')"
check "alwaysearly75: snaps=0, exit 0"          "snaps=0 0" "$(snaps_line "$out") $rc"
check "alwaysearly75: says what is still missing" "1"     "$(warned "$out" 'still missing amd64,arm64 after 3 attempts')"
rm -rf "$work"

# --- a cut download (arm64 arrives whole), then an early exit 75: the next build is of
#     amd64 only; the valid arm64 is neither rebuilt nor fetched again (D2) ---
work="$(setup cutthen75)"
out="$(run "$work" amd64,arm64 STUB_COST=869)"
check "cutthen75: 3 snapcraft calls"            "3"       "$(calls "$work")"
check "cutthen75: call 2 rebuilds only amd64"   "amd64"   "$(field "$work" 2 3)"
check "cutthen75: call 3 rebuilds only amd64"   "amd64"   "$(field "$work" 3 3)"
check "cutthen75: reports 2 valid snaps"        "snaps=2" "$(snaps_line "$out")"
rm -rf "$work"

# --- an early exit 75 that took too long to fit a second attempt in the budget ---
work="$(setup early75)"
out="$(run "$work" amd64,arm64 STUB_COST=10000 BUILD_BUDGET=18000)"
check "early75 late: 1 snapcraft call"          "1"       "$(calls "$work")"
check "early75 late: says why it does not rebuild" "1"    "$(warned "$out" 'not rebuilding amd64,arm64: attempt 1 took 10000s')"
rm -rf "$work"

# --- the budget runs out between attempts (every clock read costs 1 s here): never
#     start an attempt with less than 1 s, which snapcraft would read as no timeout ---
work="$(setup cut)"
out="$(run "$work" amd64,arm64 STUB_COST=0 STUB_DATE_TICK=1 BUILD_BUDGET=5)"
check "no budget left: 1 snapcraft call"        "1"       "$(calls "$work")"
check "no budget left: no timeout below 1"      "yes"     "$( [ "$(min_timeout "$work")" -ge 1 ] 2>/dev/null && echo yes || echo "no ($(min_timeout "$work"))" )"
check "no budget left: says so"                 "1"       "$(warned "$out" 'not starting attempt 2: the 5s budget is used up')"
rm -rf "$work"

# --- input guard: values that are not integers in range get a warning and the default ---
for bad in 0 -100 5h; do
  work="$(setup cut)"
  out="$(run "$work" amd64,arm64 BUILD_BUDGET="$bad")"
  check "BUILD_BUDGET=$bad: warns"               "1"       "$(warned "$out" "BUILD_BUDGET='$bad' is not an integer >= 1; using 15600")"
  check "BUILD_BUDGET=$bad: call 1 gets 15600"   "15600"   "$(field "$work" 1 5)"
  check "BUILD_BUDGET=$bad: still completes"     "snaps=2" "$(snaps_line "$out")"
  rm -rf "$work"
done
work="$(setup cut)"
out="$(run "$work" amd64,arm64 RETRY_DELAY=x)"
rc=$?
check "RETRY_DELAY=x: warns"                    "1"       "$(warned "$out" "RETRY_DELAY='x' is not an integer >= 0; using 15")"
check "RETRY_DELAY=x: waits the default 15 s"   "15"      "$(cat "$work/sleeps" 2>/dev/null)"
check "RETRY_DELAY=x: completes, exit 0"        "snaps=2 0" "$(snaps_line "$out") $rc"
rm -rf "$work"
work="$(setup alwayscut)"
out="$(run "$work" amd64,arm64 MAX_ATTEMPTS=x)"
check "MAX_ATTEMPTS=x: warns and uses 3"        "1 3"     "$(warned "$out" "MAX_ATTEMPTS='x' is not an integer >= 1; using 3") $(calls "$work")"
rm -rf "$work"

# --- a marker left by an earlier run is removed before attempt 1, so attempt 1's id is
#     the plain tree's id ---
work="$(setup cut)"
clean_id="$(tree_id "$work/proj")"
echo 2 > "$work/proj/.git/remote-build-attempt"
run "$work" amd64 >/dev/null
check "stale marker: attempt 1 id is the clean tree's" "$clean_id" "$(field "$work" 1 2)"
rm -rf "$work"

# --- D6a (case 19): with no BUILD_BUDGET, the default leaves 2400 s per arch for its upload
#     and 1200 s for the rest of the job: 21600 - 1200 - 2400 x archs ---
for spec in "amd64:18000" "amd64,arm64:15600" "amd64,arm64,armhf:13200"; do
  work="$(setup cut)"
  out="$(run "$work" "${spec%%:*}")"
  check "D6a: ${spec%%:*} gets --launchpad-timeout=${spec##*:}" "${spec##*:}" "$(field "$work" 1 5)"
  rm -rf "$work"
done
# --- Review Focus 2: 9 archs would make the formula negative; never a timeout below 1 ---
work="$(setup cut)"
out="$(run "$work" a1,a2,a3,a4,a5,a6,a7,a8,a9)"
check "D6a: 9 archs: no call gets a timeout below 1" "yes" "$( [ "$(min_timeout "$work")" -ge 1 ] 2>/dev/null && echo yes || echo "no ($(min_timeout "$work"))" )"
rm -rf "$work"

# --- case 12: the new knobs are validated like the old ones ---
for kv in FETCH_ATTEMPTS=x:3:1 FETCH_STALL_RATE=0:10240:1 FETCH_STALL_SECS=-1:300:1 \
          STOP_GRACE=x:10:0 TIMEOUT_GRACE=1m:60:0 CLEANUP_TIMEOUT=0:60:1; do
  IFS=: read -r assign def min <<< "$kv"
  work="$(setup cut)"
  out="$(run "$work" amd64,arm64 "$assign")"
  check "${assign}: warns and uses ${def}" "1" "$(warned "$out" "${assign%%=*}='${assign#*=}' is not an integer >= ${min}; using ${def}")"
  check "${assign}: still completes"       "snaps=2" "$(snaps_line "$out")"
  rm -rf "$work"
done

# --- GITHUB_OUTPUT receives the count ---
work="$(setup cut)"; gho="$work/gho"
run "$work" amd64,arm64 GITHUB_OUTPUT="$gho" >/dev/null
check "writes snaps= to GITHUB_OUTPUT"          "snaps=2" "$(grep -oE 'snaps=[0-9]+' "$gho" | tail -1)"
rm -rf "$work"

# --- D6 (case 9b): a download that never ends is ended by timeout at the budget + grace,
#     inside snapcraft's process group (the stub's sleep children go with it) ---
work="$(setup lp)"
t0=$SECONDS
out="$(run "$work" amd64 BUILD_BUDGET=3 STUB_COST=2 TIMEOUT_GRACE=1 STUB_PATH_IN=none STUB_DL_SECS=30)"
took=$((SECONDS - t0))
check "9b: snapcraft got TERM from timeout"        "TERM n=1" "$(stopped_by "$work")"
check "9b: its download did not run to its end"    "absent"   "$( [ -e "$work/selfend" ] && echo present || echo absent )"
check "9b: the step ended by budget + grace + 10 s" "yes"     "$( [ "$took" -le 14 ] && echo yes || echo "no (${took}s)" )"
check "9b: nothing valid, tolerated"               "snaps=0"  "$(snaps_line "$out")"
check "9b: no rebuild (the budget is used)"        "1"        "$(calls "$work")"
check "9b: no temp files left behind"              "0"        "$(find "$work" -maxdepth 1 -name 'remote-build-*' | wc -l | tr -d ' ')"
rm -rf "$work"

# --- Review Focus 4: a last console line without a newline is read and logged as a line ---
work="$(setup lp)"
out="$(run "$work" amd64 STUB_DL_SECS=0 STUB_CUT_FIRST=0 STUB_NO_EOL=1 STUB_PATH_IN=none)"
check "no-EOL: the last line is kept as its own line" "1" "$(printf '%s\n' "$out" | grep -cx 'stub-last-line')"
rm -rf "$work"

# --- D4 (cases 6a, 15): the path comes from the log file, else from either console line; the API
#     calls are bounded by min(60, budget left) (D4.3); nothing printed or stored holds the token
#     (case 10); no bare "+" in a query (R5) ---
for src in log to mp to,mp; do
  work="$(setup lp)"
  out="$(run "$work" amd64,arm64 STUB_PATH_IN="$src" STUB_DL_SECS=0 STUB_CUT_FIRST=0)"
  check "path from $src: /builds of this attempt's recipe" \
    "https://api.launchpad.net/devel/~owner/project/+snap/snapcraft-frigate-$(field "$work" 1 2)/builds" "$(curl_f "$work" builds 1 3)"
  check "path from $src: both archs resolved"         "1" "$(printf '%s\n' "$out" | grep -cx 'artifact URLs resolved for: amd64 arm64')"
  check "path from $src: API --max-time 60"           "60 60" "$(curl_f "$work" builds 1 4) $(curl_f "$work" files 1 4)"
  check "path from $src: no output line has the token" "0" "$(no_token "$out")"
  check "path from $src: no file has the token"       "0" "$(token_files "$work")"
  check "path from $src: no bare + in a query (R5)"   "absent" "$( [ -e "$work/r5" ] && echo present || echo absent )"
  rm -rf "$work"
done

# --- D3 (case 6b): no path anywhere: a warning, no API call, snapcraft downloads as today ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_PATH_IN=none STUB_DL_SECS=0)"
check "no path: warns on each of the 2 attempts, snapcraft fetches" "2" "$(warned "$out" "could not resolve the artifact URLs (no build path in snapcraft's output); snapcraft fetches them")"
check "no path: snapcraft not stopped" "absent" "$( [ -e "$work/stopped" ] && echo present || echo absent )"
check "no path: no API call"             "0" "$(curl_n "$work" builds)"
check "no path: today's result"           "snaps=2 2" "$(snaps_line "$out") $(calls "$work")"
rm -rf "$work"

# --- D4.3 (case 7): /builds fails 3 times: a warning and the fallback ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_API_FAIL=builds STUB_DL_SECS=0 STUB_CUT_FIRST=0)"
check "API error: 3 tries"     "3" "$(curl_n "$work" builds)"
check "API error: warns"       "1" "$(warned "$out" "could not resolve the artifact URLs (the Launchpad API did not answer); snapcraft fetches them")"
rm -rf "$work"

# --- Review Focus 1: a 200 that is not JSON is a fallback, not a crash ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_API_BODY=html STUB_DL_SECS=0 STUB_CUT_FIRST=0)"
check "not JSON: fallback warning" "1" "$(warned "$out" "could not resolve the artifact URLs (the Launchpad API's answer was not the expected JSON); snapcraft fetches them")"
check "not JSON: still completes"  "snaps=2" "$(snaps_line "$out")"
rm -rf "$work"

# --- Review Focus 3: getFileUrls lists no .snap: nothing to fetch, fallback ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_FILES_NOSNAP=1 STUB_DL_SECS=0 STUB_CUT_FIRST=0)"
check "no .snap URL: fallback warning" "1" "$(warned "$out" "could not resolve the artifact URLs (Launchpad lists no built artifact for this attempt); snapcraft fetches them")"
rm -rf "$work"

# --- D4.2 (case 16): two successful builds of arm64: the newer datebuilt is used ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_DUP_BUILD=arm64 STUB_DL_SECS=0 STUB_CUT_FIRST=0)"
check "two builds: the newer one's files" "1 0" "$(log_n "$work" '/+build/11?ws.op=getFileUrls') $(log_n "$work" '/+build/19?ws.op=getFileUrls')"   # plan rev 2: log_n
rm -rf "$work"

# --- D4.2 (case 5, API side): a build that failed is never resolved ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_STOPPED_ARCH=amd64 STUB_DL_SECS=0 STUB_CUT_FIRST=0)"
check "Stopped amd64: only arm64 resolved" "1" "$(printf '%s\n' "$out" | grep -cx 'artifact URLs resolved for: arm64')"
check "Stopped amd64: no getFileUrls for it" "0" "$(log_n "$work" '/+build/10?ws.op=getFileUrls')"   # plan rev 2: log_n
rm -rf "$work"

# --- D4.3 (case 18): 30 s of budget left: the API calls get --max-time 30; 0 left: none ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 BUILD_BUDGET=1000 STUB_COST=970 STUB_DL_SECS=0 STUB_CUT_FIRST=0)"
check "30 s left: API --max-time 30" "30 30" "$(curl_f "$work" builds 1 4) $(curl_f "$work" files 1 4)"
rm -rf "$work"
work="$(setup lp)"
out="$(run "$work" amd64,arm64 BUILD_BUDGET=1000 STUB_COST=1000 STUB_DL_SECS=0 STUB_CUT_FIRST=0)"
check "0 s left: no API call"  "0" "$(curl_n "$work" builds)"
check "0 s left: says why"     "1" "$(warned "$out" "could not resolve the artifact URLs (the budget is used up); snapcraft fetches them")"
rm -rf "$work"

# --- D2/D3/D3a/D5 (case 1): both built; snapcraft is stopped at Fetching; both archs fetched by
#     curl into the temp dir with the stall limit and the budget left, then moved into place ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64)"
check "case 1: 1 snapcraft call"                    "1"        "$(calls "$work")"
check "case 1: snapcraft stopped by TERM"           "TERM n=1" "$(stopped_by "$work")"
check "case 1: its download did not end by itself"  "absent"   "$( [ -e "$work/selfend" ] && echo present || echo absent )"
check "case 1: amd64 fetched"  "1" "$(printf '%s\n' "$out" | grep -c '^fetch amd64 try 1/3: ok in [0-9]*s ([0-9]* bytes)$')"
check "case 1: arm64 fetched"  "1" "$(printf '%s\n' "$out" | grep -c '^fetch arm64 try 1/3: ok in [0-9]*s ([0-9]* bytes)$')"
check "case 1: the files are the fetched ones"      "FETCHED amd64|FETCHED arm64" "$(content "$work" amd64)|$(content "$work" arm64)"
check "case 1: no stub write after the mv"          "0"        "$(written_after_mv "$work")"
check "case 1: 2 valid snaps, no rebuild"           "snaps=2 0" "$(snaps_line "$out") $(printf '%s\n' "$out" | grep -c 'not rebuilding\|new remote build')"
check "case 1: stall limit 10240 B/s for 300 s"     "10240 300 10240 300" "$(curl_f "$work" fetch 1 5) $(curl_f "$work" fetch 1 6) $(curl_f "$work" fetch 2 5) $(curl_f "$work" fetch 2 6)"
check "case 1: --max-time is the budget left"       "15540 15540" "$(curl_f "$work" fetch 1 4) $(curl_f "$work" fetch 2 4)"
check "case 1: no resume (-C)"                      "0 0"      "$(curl_f "$work" fetch 1 7) $(curl_f "$work" fetch 2 7)"
check "case 1: fetched into the script's temp dir"  "2" "$(grep '^[0-9]*|fetch|' "$work/curl.log" | cut -d'|' -f8 | grep -cE "^$work/remote-build-tmp\.[^/]+/fetch\.(amd64|arm64)$")"
check "case 1: no stray file at any call"           "0"        "$(strays "$work")"
check "case 1: no temp files left behind"           "0"        "$(find "$work" -maxdepth 1 -name 'remote-build-*' | wc -l | tr -d ' ')"
check "case 1: no output line has the token"        "0"        "$(no_token "$out")"
rm -rf "$work"

# --- case 8: snapcraft fetched everything before the stop: nothing signalled, nothing re-fetched ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_DL_SECS=0 STUB_CUT_FIRST=0 STUB_API_DELAY=0.5)"
check "case 8: snapcraft not signalled" "absent"    "$( [ -e "$work/stopped" ] && echo present || echo absent )"
check "case 8: nothing fetched"         "0"         "$(grep -c '|start|' "$work/curl.log")"
check "case 8: 2 valid snaps, 1 call"   "snaps=2 1" "$(snaps_line "$out") $(calls "$work")"
rm -rf "$work"

# --- case 14: snapcraft exits by itself with amd64 cut, after the URLs were resolved: the script
#     fetches only amd64, with no rebuild ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_DL_SECS=0 STUB_CUT_FIRST=1 STUB_API_DELAY=0.5)"
check "case 14: only amd64 fetched"      "1 0"       "$(grep -c '|start|amd64$' "$work/curl.log") $(grep -c '|start|arm64$' "$work/curl.log")"
check "case 14: amd64 is the fetched one" "FETCHED amd64" "$(content "$work" amd64)"
check "case 14: 2 valid snaps, 1 call"   "snaps=2 1" "$(snaps_line "$out") $(calls "$work")"
rm -rf "$work"

# --- D5 (case 11): the fetches run in parallel ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_FETCH_REAL=1)"
check "case 11: the second fetch starts before the first ends" "start start" \
  "$(grep -E '^[0-9]+\|(start|end)\|' "$work/curl.log" | sort -t'|' -k1,1n | head -2 | cut -d'|' -f2 | tr '\n' ' ' | sed 's/ $//')"
rm -rf "$work"

# --- D3a (case 13): a snapcraft that ignores TERM is KILLed after STOP_GRACE, and nothing is
#     moved into ./ before its whole group is gone ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_IGNORE_TERM=1 STOP_GRACE=1)"
check "case 13: it got TERM (and ignored it)"   "TERM n=1" "$(stopped_by "$work")"
check "case 13: KILLed, not run to its end"     "absent"   "$( [ -e "$work/selfend" ] && echo present || echo absent )"
check "case 13: the files are the fetched ones" "FETCHED amd64|FETCHED arm64" "$(content "$work" amd64)|$(content "$work" arm64)"
check "case 13: no stub write after the mv"     "0"        "$(written_after_mv "$work")"
check "case 13: 2 valid snaps"                  "snaps=2"  "$(snaps_line "$out")"
rm -rf "$work"

# --- D5 (case 2): a cut on try 1 is re-fetched on try 2, from byte 0, with no rebuild ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_FETCH_amd64=cut,ok)"
check "case 2: try 1 cut"                 "1" "$(printf '%s\n' "$out" | grep -cx 'fetch amd64 try 1/3: failed: curl exit 18')"
check "case 2: try 2 ok"                  "1" "$(printf '%s\n' "$out" | grep -c '^fetch amd64 try 2/3: ok in ')"
check "case 2: 1 snapcraft call, 2 valid" "1 snaps=2" "$(calls "$work") $(snaps_line "$out")"
check "case 2: amd64 is the fetched one"  "FETCHED amd64" "$(content "$work" amd64)"
check "case 2: no try resumes (-C)"       "0" "$(grep '^[0-9]*|fetch|' "$work/curl.log" | cut -d'|' -f7 | grep -c 1)"
rm -rf "$work"
work="$(setup lp)"
out="$(run "$work" amd64,arm64 RETRY_DELAY=7 STUB_FETCH_amd64=cut,ok)"
check "case 2: one RETRY_DELAY sleep before try 2" "1" "$(grep -cx 7 "$work/sleeps" 2>/dev/null)"
rm -rf "$work"

# --- D5/D7 (case 3): a stall on every try: 3 tries, then a new build of amd64 only (non-75 path,
#     the LAST Succeeded line), inside the budget ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 BUILD_BUDGET=18000 STUB_FETCH_amd64=stall,stall,stall,ok)"
check "case 3: tries 1,2,3 once each, no try 4 (one attempt)" "1 1 1 0" "$(for t in 1/3 2/3 3/3 4/3; do printf '%s\n' "$out" | grep -cx "fetch amd64 try $t: failed: curl exit 28"; done | tr '\n' ' ' | sed 's/ $//')"
check "case 3: then a new build of amd64 only" "2 amd64" "$(calls "$work") $(field "$work" 2 3)"
check "case 3: call 2 has a new build id"     "differ" "$( [ "$(field "$work" 1 2)" != "$(field "$work" 2 2)" ] && echo differ || echo same )"
check "case 3: call 2 gets the budget left"   "17940" "$(field "$work" 2 5)"
check "case 3: 2 valid snaps"                 "snaps=2" "$(snaps_line "$out")"
rm -rf "$work"

# --- D5 (case 4): a body curl accepts but snap_ok refuses is never moved into place; re-fetched ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_FETCH_amd64=corrupt,ok)"
check "case 4: try 1 refused"             "1" "$(printf '%s\n' "$out" | grep -cx 'fetch amd64 try 1/3: failed: not a valid snap')"
check "case 4: amd64 is the second fetch" "FETCHED amd64" "$(content "$work" amd64)"
check "case 4: 1 snapcraft call, 2 valid" "1 snaps=2" "$(calls "$work") $(snaps_line "$out")"
rm -rf "$work"

# --- D4/D7 (case 5): amd64 Stopped on Launchpad, arm64 built: only arm64 fetched, amd64 never
#     rebuilt, exit 0 ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_STOPPED_ARCH=amd64)"
rc=$?
check "case 5: only arm64 fetched"        "0 1" "$(grep -c '|start|amd64$' "$work/curl.log") $(grep -c '|start|arm64$' "$work/curl.log")"
check "case 5: amd64 not rebuilt, exit 0" "1 0" "$(calls "$work") $rc"
check "case 5: 1 valid snap"              "snaps=1" "$(snaps_line "$out")"
check "case 5: says why"                  "1" "$(warned "$out" 'not rebuilding amd64: Launchpad did not report it Succeeded in attempt 1')"
rm -rf "$work"

# --- D6 (case 9a): each try's --max-time is the budget left; at 0 left no try starts ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 BUILD_BUDGET=1000 STUB_COST=900)"
check "case 9a: --max-time is the 100 s left" "100 100" "$(curl_f "$work" fetch 1 4) $(curl_f "$work" fetch 2 4)"
rm -rf "$work"
work="$(setup lp)"
# plan rev 2: amd64 alone. With two archs, arm64's parallel try also charges STUB_FETCH_COST and
# could use up the budget before amd64's try 1 starts.
out="$(run "$work" amd64 BUILD_BUDGET=1000 STUB_COST=900 STUB_FETCH_COST=200 STUB_FETCH_amd64=cut,ok)"
check "case 9a: no try with the budget used up" "1" "$(printf '%s\n' "$out" | grep -cx 'fetch amd64 try 2/3: not started, the budget is used up')"
check "case 9a: one amd64 try, no rebuild"      "1 1" "$(log_n "$work" '|start|amd64$') $(calls "$work")"
check "case 9a: the cut try is not kept"        "snaps=0" "$(snaps_line "$out")"
rm -rf "$work"

# --- D5 m4 (case 17): a file name from the network that is not <snap>_<version>_<arch>.snap is
#     refused; nothing is written outside the temp dir and ./frigate_*.snap ---
for bad in '..%2Fx.snap' 'frigate_1_arm64.snap'; do
  work="$(setup lp)"
  out="$(run "$work" amd64,arm64 STUB_FILENAME_amd64="$bad")"
  check "case 17 ($bad): refused with a warning" "yes" "$( [ "$(warned "$out" "fetch amd64: the artifact's file name is not <snap>_<version>_amd64.snap; not used")" -ge 1 ] && echo yes || echo no )"
  check "case 17 ($bad): nothing outside ./"     "absent" "$( [ -e "$work/x.snap" ] && echo present || echo absent )"
  check "case 17 ($bad): ./ holds only arm64"    "frigate_0.18.2_arm64.snap" "$(find "$work/proj" -path "$work/proj/.git" -prune -o -type f ! -name snapcraft.yaml -print | sed "s|^$work/proj/||" | sort | tr '\n' ' ' | sed 's/ $//')"
  check "case 17 ($bad): 1 valid snap"           "snaps=1" "$(snaps_line "$out")"
  rm -rf "$work"
done

# --- D5 (case 17, positive): a %2B in the name is decoded to + and the file is placed ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_FILENAME_amd64='frigate_0.18.2%2Bgit_amd64.snap')"
check "case 17+: placed as the decoded name" "present" "$( [ -e "$work/proj/frigate_0.18.2+git_amd64.snap" ] && echo present || echo absent )"
check "case 17+: 2 valid snaps, no warning"  "snaps=2 0" "$(snaps_line "$out") $(warned "$out" "file name is not")"
rm -rf "$work"

# --- D15/D16/D19 (cases 20, 27): an attempt the script stopped is cleaned up once, with its exact
#     path, after snapcraft's group is gone and after the last fetch try; the cache and the
#     helper's stderr stay in the temp dir ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64)"
id="$(field "$work" 1 2)"
check "case 20: the helper is called once" "1" "$(hcalls "$work")"
check "case 20: with this attempt's exact identity" "1" "$(hcall "$work" 1 | grep -cE "^[0-9]+\|-I [^ ]*/lp-cleanup\.py attempt --path ~owner/project/\+git/snapcraft-frigate-$id --snap-name frigate --credentials $work/home/\.local/share/snapcraft/launchpad-credentials --cache-dir $work/remote-build-tmp\.[^/ ]+/lpcache\|")"
check "case 20: snapcraft's group gone, no fetch running" "alive=0 active=0" "$(hcall "$work" 1 | grep -oE 'alive=[01]|active=[0-9]+' | tr '\n' ' ' | sed 's/ $//')"
check "case 20: after the last fetch try ended" "yes" "$( [ "$(hcall "$work" 1 | cut -d'|' -f1)" -gt "$(grep -E '^[0-9]+\|end\|' "$work/curl.log" | cut -d'|' -f1 | sort -n | tail -1)" ] && echo yes || echo no )"
check "case 20: says it deleted them" "1" "$(printf '%s\n' "$out" | grep -cx "cleanup attempt 1: deleted recipe and repository snapcraft-frigate-$id")"
check "case 10: no token in the temp dir at cleanup time" "tmptoken=0" "$(hcall "$work" 1 | grep -oE 'tmptoken=[01]')"
check "case 27: ./ holds only the snaps"   "frigate_0.18.2_amd64.snap frigate_0.18.2_arm64.snap" "$(proj_files "$work")"
check "case 27: the temp dir is removed"   "0" "$(find "$work" -maxdepth 1 -name 'remote-build-*' | wc -l | tr -d ' ')"
rm -rf "$work"

# --- case 21: a rebuild: each attempt is cleaned up with its own build name, never one twice ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_FETCH_amd64=stall,stall,stall,ok)"
check "case 21: one cleanup per attempt"       "2" "$(hcalls "$work")"
check "case 21: attempt 1's name, then 2's"    "snapcraft-frigate-$(field "$work" 1 2) snapcraft-frigate-$(field "$work" 2 2)" \
  "$(grep -oE 'snapcraft-frigate-[0-9a-f]{32}' "$work/helper.calls" | tr '\n' ' ' | sed 's/ $//')"
check "case 21: both lines in the log"         "2" "$(printf '%s\n' "$out" | grep -c '^cleanup attempt [12]: deleted recipe and repository snapcraft-frigate-')"
rm -rf "$work"

# --- D15 (case 22): not cleaned up: an exit-75 attempt, an attempt whose path was never found,
#     an attempt that failed before Fetching (their builds may still run: left for the sweep) ---
for knob in STUB_EXIT75=1 STUB_PATH_IN=none STUB_FAIL_BEFORE_FETCH=1; do
  work="$(setup lp)"
  out="$(run "$work" amd64,arm64 "$knob" STUB_DL_SECS=0)"
  check "case 22 ($knob): no cleanup" "0" "$(hcalls "$work")"
  rm -rf "$work"
done

# --- D17/D19 (case 23): a failing helper: one fixed warning; snaps=, the exit code and the snaps
#     in place are unchanged; its text (with SECRET-TOKEN) is never printed ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_HELPER=fail)"
rc=$?
check "case 23: one fixed warning"           "1" "$(warned "$out" 'cleanup attempt 1: unexpected helper result (exit 1); left for the sweep')"
check "case 23: snaps= and exit 0 unchanged" "snaps=2 0" "$(snaps_line "$out") $rc"
check "case 23: the snaps stay in place"     "FETCHED amd64|FETCHED arm64" "$(content "$work" amd64)|$(content "$work" arm64)"
check "case 23: no output line has the token" "0" "$(no_token "$out")"
rm -rf "$work"
# --- D17: the other answers map to their fixed lines ---
for pair in "already-gone|cleanup attempt 1: nothing to delete (already gone)" \
            "busy|::warning::cleanup attempt 1: a build is Currently building; left for the sweep" \
            "nolib|::warning::Launchpad cleanup skipped: no snapcraft Python with launchpadlib"; do
  work="$(setup lp)"
  out="$(run "$work" amd64,arm64 STUB_HELPER="${pair%%|*}")"
  check "D17 (${pair%%|*}): its line" "1" "$(printf '%s\n' "$out" | grep -cxF -- "${pair#*|}")"
  rm -rf "$work"
done

# --- D17, W-24 D8 (case 28): HOME unset: the helper gets no credentials file and fails; the script
#     still prints snaps=2, exits 0, and warns once about the cleanup ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 UNSET_HOME=1 STUB_HELPER=fail)"   # the real helper fails on the missing file; the stub is told to
rc=$?
check "case 28: snaps=2 and exit 0 without HOME" "snaps=2 0" "$(snaps_line "$out") $rc"
check "case 28: one cleanup warning"             "1" "$(warned "$out" 'cleanup attempt 1: unexpected helper result (exit 1); left for the sweep')"
check "case 28: no unbound variable"             "0" "$(printf '%s\n' "$out" | grep -c 'unbound variable')"
rm -rf "$work"

# --- D15 (case 29): the fallback path: the path is resolved, the URLs are not (snapcraft downloads
#     itself): each attempt that reached Fetching is still cleaned up, once, with its own path ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_API_FAIL=builds STUB_DL_SECS=0 STUB_CUT_FIRST=0)"
check "case 29: one helper call"        "1" "$(hcalls "$work")"
check "case 29: with this attempt's path" "1" "$(hcall "$work" 1 | grep -cF -- "--path ~owner/project/+git/snapcraft-frigate-$(field "$work" 1 2) ")"
check "case 29: says it deleted them"   "1" "$(printf '%s\n' "$out" | grep -cx "cleanup attempt 1: deleted recipe and repository snapcraft-frigate-$(field "$work" 1 2)")"
rm -rf "$work"

# --- D17 (case 24): a helper that hangs and ignores TERM is ended by its timeout; the run goes on ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 STUB_HELPER=hang CLEANUP_TIMEOUT=2)"
t1=$EPOCHSECONDS
# plan rev 2: time the cleanup span only, from the helper's own start to the run's end. Both fetches
# are done by then, so only the script's last lines follow the cleanup. The hang stub runs about
# 20 s unless it is killed at 2 + 5 s.
span=$(( t1 - $(head -n1 "$work/helper.t0" 2>/dev/null || echo "$t1") ))
check "case 24: ended, not run to its end"   "absent" "$( [ -e "$work/helper.selfend" ] && echo present || echo absent )"
check "case 24: says it timed out"           "1" "$(warned "$out" 'cleanup attempt 1: timed out after 2s; left for the sweep')"
check "case 24: helper started"              "1" "$(hcalls "$work")"
check "case 24: cleanup within 2 + 5 s (+3 s slack)" "yes" "$( [ "$span" -le 10 ] && echo yes || echo "no (${span}s)" )"
check "case 24: the run goes on"             "snaps=2" "$(snaps_line "$out")"
rm -rf "$work"

# --- D16 (case 25): no snapcraft Python: one warning, no call, the run goes on ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 SNAPCRAFT_PYTHON="$work/no-such-python")"
check "case 25: one warning"     "1" "$(warned "$out" 'Launchpad cleanup skipped: no snapcraft Python with launchpadlib')"
check "case 25: no helper call"  "0" "$(hcalls "$work")"
check "case 25: the run goes on" "snaps=2" "$(snaps_line "$out")"
rm -rf "$work"

# --- D19 (case 26): under bash -x, neither the credentials' content nor the helper's command
#     appears in any line ---
work="$(setup lp)"
mkdir -p "$work/home/.local/share/snapcraft"
echo 'SECRET-CRED' > "$work/home/.local/share/snapcraft/launchpad-credentials"
out="$(runx "$work" amd64,arm64)"
check "case 26: the helper was called"        "1" "$(hcalls "$work")"
check "case 26: the credentials' content in no line" "0" "$(printf '%s\n' "$out" | grep -c SECRET-CRED)"
check "case 26: no xtrace line shows the helper's command" "0" "$(printf '%s\n' "$out" | grep -E '^\++ ' | grep -c 'lp-cleanup\.py')"
rm -rf "$work"

# --- D17, D6a (case 30): the cleanup's time counts for the rebuild decision, not for `took`:
#     attempt 1 took 60 s and its cleanup 100 s, so 160 s of the 200 s are used: 160 + 0 + 60 > 200,
#     no rebuild. (Without the cleanup's time: 60 + 0 + 60 <= 200 would rebuild.) ---
work="$(setup lp)"
out="$(run "$work" amd64,arm64 BUILD_BUDGET=200 STUB_HELPER_COST=100 STUB_FETCH_amd64=stall,stall,stall,ok)"
check "case 30: one snapcraft call, no rebuild" "1 0" "$(calls "$work") $(printf '%s\n' "$out" | grep -c 'new remote build')"
check "case 30: says why, took is its own 60 s, used counts the cleanup" "1" "$(warned "$out" "not rebuilding amd64: attempt 1 took 60s, 160s of the 200s budget are used")"
rm -rf "$work"
work="$(setup lp)"
out="$(run "$work" amd64,arm64 BUILD_BUDGET=200 STUB_HELPER_COST=10 STUB_FETCH_amd64=stall,stall,stall,ok)"
check "case 30: a cleanup that leaves room: the rebuild happens" "2 1" "$(calls "$work") $(printf '%s\n' "$out" | grep -c 'new remote build of amd64')"
rm -rf "$work"

# --- D3a (case 31): $! is not the leader of its own process group (setsid forks, as under
#     `set -m`): a warning, no stop, no fetch of ours, no mv while snapcraft runs; snapcraft
#     downloads itself. --wait keeps $! alive with another group id; without it $! is gone. ---
for variant in "--fork --wait" "--fork"; do
work="$(setup lp)"
printf '#!/usr/bin/env bash\nexec %s %s "$@"\n' "$(command -v -p setsid || echo /usr/bin/setsid)" "$variant" > "$work/bin/setsid"; chmod +x "$work/bin/setsid"
out="$(run "$work" amd64,arm64 STUB_DL_SECS=1 STUB_CUT_FIRST=0)"
check "case 31 ($variant): snapcraft not signalled"  "absent" "$( [ -e "$work/stopped" ] && echo present || echo absent )"
check "case 31 ($variant): nothing fetched by the script" "0" "$(log_n "$work" '|start|')"
check "case 31 ($variant): no mv by the script"      "0" "$(cat "$work/writes" 2>/dev/null | awk -F'|' '$2 == "mv" {n++} END {print n + 0}')"
check "case 31 ($variant): snapcraft downloaded itself: 2 valid snaps, 1 call" "snaps=2 1" "$(snaps_line "$out") $(calls "$work")"
[ "$variant" = "--fork --wait" ] && check "case 31: one fixed warning" "1" "$(warned "$out" "snapcraft is not the leader of its own process group; it is not stopped and downloads itself")"
check "case 31 ($variant): the attempt is still cleaned up" "1" "$(hcalls "$work")"
rm -rf "$work"
done

[ "$fail" -eq 0 ] && echo "All remote-build tests passed." || echo "Some remote-build tests FAILED."
exit "$fail"
