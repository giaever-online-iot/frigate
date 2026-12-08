#!/usr/bin/env bash
# remote-build.mutate.sh — mutation check for remote-build.test.sh (W-24). Each
# mutant breaks one decision of remote-build.sh; the suite must go red on every
# one. Not a *.test.sh: run by hand (and by reviewers), not in CI.
#   bash .github/scripts/remote-build.mutate.sh      # exit 0 iff every mutant is killed
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT
bad=0
mutate() { # name, perl substitution applied to a copy of remote-build.sh
  case "$1" in "${ONLY:-}"*) ;; *) return ;; esac   # ONLY=<prefix> runs only matching mutants
  cp "$HERE/remote-build.sh" "$M/rb.sh"
  perl -0pi -e "$2" "$M/rb.sh"
  if cmp -s "$HERE/remote-build.sh" "$M/rb.sh"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if RB="$M/rb.sh" bash "$HERE/remote-build.test.sh" > "$M/out" 2>&1; then
    echo "SURVIVED    - $1"; bad=1
  else
    echo "killed      - $1 ($(grep -c '^FAIL' "$M/out") checks red)"
  fi
}
mutate "M1 re-add --recover on retries"  's/--build-for="\$build_for" \\/--build-for="\$build_for" \$([ "\$attempt" -gt 1 ] && echo --recover) \\/'
mutate "M2 same build id (no marker)"    's/^.*> "\$MARK"; fi\n//m'
mutate "M3 rebuild all archs on retry"   's/build_for="\$rebuild"/build_for="\$ARCHS"/'
mutate "M4 drop prune_corrupt"           's/^    prune_corrupt$/    : prune_corrupt/m'
mutate "M5 unbounded attempts"           's/if \[ "\$attempt" -ge "\$MAX_ATTEMPTS" \]; then/if false; then/'
mutate "M6 rebuild failed builds too"    's/rebuild="\$\(rebuild_archs "\$LOG"\)"/rebuild="\$(missing_archs)"/'
mutate "M7 drop the budget guard"        's/if \[ \$\(\(used \+ RETRY_DELAY \+ took\)\) -gt "\$BUILD_BUDGET" \]; then/if false; then/'
mutate "M8 drop --launchpad-timeout"     's/ \\\n\s*--launchpad-timeout="\$left"//'
mutate "M9 keep a stale marker"          's/^rm -f "\$MARK"\n//m'
mutate "M10 snapcraft output in ./"      's/mktemp "\$\{TMPDIR:-\/tmp\}\/remote-build-out/mktemp ".\/remote-build-out/'
mutate "M11a drop the input validation"  's/^int_or_default BUILD_BUDGET "\$DEFAULT_BUDGET" 1$/BUILD_BUDGET="\$\{BUILD_BUDGET:-\$DEFAULT_BUDGET\}"/m'
mutate "M11b start with < 1 s left"      's/if \[ "\$left" -lt 1 \]; then/if false; then/'
mutate "N20 default budget 18000 for two archs" 's/^DEFAULT_BUDGET=\$\(\(21600 - 1200 - 2400 \* want\)\)   # D6a$/DEFAULT_BUDGET=18000   # D6a/m'
mutate "M12 \$LOG not truncated per attempt" 's/^    : > "\$LOG"   # M12[^\n]*\n//m'
mutate "M13 first state line, not last"  's/tail -n1 \| tr -d/head -n1 | tr -d/'
mutate "M14 marker on attempt 1 too"     's/if \[ "\$attempt" -gt 1 \] && \[ -d \.git \]/if [ "\$attempt" -ge 1 ] \&\& [ -d .git ]/'
mutate "M15 drop 2>&1 (stderr unread)"  's/--launchpad-timeout="\$left" >"\$FIFO" 2>&1 &/--launchpad-timeout="\$left" >"\$FIFO" \&/'
mutate "M16 RETRY_DELAY not validated"   's/^int_or_default RETRY_DELAY 15 0$/RETRY_DELAY="\$\{RETRY_DELAY:-15\}"/m'
mutate "M17 exit 75 handled as any exit" 's/if \[ "\$rc" -eq 75 \]; then\n        rebuild=/if false; then\n        rebuild=/'
mutate "M18 after 75, rebuild Stopped too" 's/case "\$stopped" in \*",\$a,"\*\) ;; \*\) out\+=\("\$a"\) ;; esac/out+=("\$a")/'
mutate "M19 exit code not kept"         's/wait "\$sc_pid"; rc=\$\?/wait "\$sc_pid"; rc=0/'
mutate "N12 drop the timeout wrapper"   's/setsid timeout -s TERM -k 30 "\$\(\(left \+ TIMEOUT_GRACE\)\)" \\\n\s*snapcraft/setsid snapcraft/'
mutate "M20 no exit-75 diagnostic"       's/^ *echo "::warning::attempt \$\{attempt\}: snapcraft exited 75.*\n//m'
mutate "M21 deadline boundary -le"       's/if \[ "\$took" -lt "\$left" \]/if [ "\$took" -le "\$left" ]/'
mutate "M22 after 75, rebuild valid archs" 's/        have_arch "\$a" && continue\n(        case "\$stopped")/\1/'
mutate "N10 fetch failed builds too"       's/ and \.buildstate == "Successfully built"//'
mutate "N11 print the matched push-URL line" "s/grep -F 'Using https url for public repository:' \"\\\$f\" \\|/grep -F 'Using https url for public repository:' \"\\\$f\" | tee \\/dev\\/stderr |/"
mutate "N18 the oldest of two builds"      's/\| sort_by\(\.datebuilt \/\/ ""\) \| last \|/| sort_by(.datebuilt \/\/ "") | first |/'
mutate "N19 API calls with a fixed 60 s"   's/--max-time "\$\(\( left < 60 \? left : 60 \)\)"/--max-time 60/'
mutate "N1 never stop snapcraft"          's/    if ! stop_group "\$sc_pid"; then return 0; fi   # N1[^\n]*/    :   # N1/'
mutate "N2 stop before the URLs are resolved" 's/(on_fetching\(\) \{\n)/$1    stop_group "\$sc_pid"\n/'
mutate "N3 serial fetch"                  's/(fetch_arch "\$a" "\$\(cat "\$TMPD\/url\.\$a"\)" "\$TMPD\/fetch\.\$a") &   # N3/$1   # N3/'
mutate "N4 no stall limit"                's/ --speed-limit "\$FETCH_STALL_RATE" --speed-time "\$FETCH_STALL_SECS"//'
mutate "N8 download into the project dir" 's/TMPD="\$\(mktemp -d "\$\{TMPDIR:-\/tmp\}\/remote-build-tmp\.XXXXXX"\)"   # N8/TMPD="\$(mktemp -d ".\/remote-build-tmp.XXXXXX")"   # N8/'
mutate "N9 resume with -C -"              's/-o "\$dest" "\$url"/-C - -o "\$dest" "\$url"/'
mutate "N14 fetch and mv before the stop" 's/    if ! stop_group "\$sc_pid"; then return 0; fi   # N1[^\n]*\n    prune_corrupt   # D3a[^\n]*\n    fetch_missing\n/    fetch_missing\n    stop_group "\$sc_pid"\n/'
mutate "N15 TERM only, no KILL"           's/\n    kill -KILL -- "\$target" 2>\/dev\/null   # N15[^\n]*//'
mutate "N16 signal the PID, not the group" 's/local target="-\$1" i   # N16/local target="\$1" i   # N16/'
mutate "N5 --max-time the whole budget"    's/--max-time "\$left" -o "\$dest"/--max-time "\$BUILD_BUDGET" -o "\$dest"/'
mutate "N6 one fetch try too many"         's/k <= FETCH_ATTEMPTS; k\+\+/k <= FETCH_ATTEMPTS + 1; k++/'
mutate "N7 skip snap_ok on a fetch"        's/if \[ "\$c" -eq 0 \] && snap_ok "\$dest"; then   # N7/if [ "\$c" -eq 0 ]; then   # N7/'
mutate "N17 skip the file-name check"      's/^    if [^\n]*   # N17$/    if false; then   # N17/m'
mutate "N21 no delay between fetch tries"  's/\n        if \[ "\$k" -gt 1 \]; then sleep "\$RETRY_DELAY"; fi//'
mutate "C1 clean up before the group is gone" 's/(    if ! stop_group "\$sc_pid"; then return 0; fi   # N1)/    cleanup_attempt "\$attempt" "\$path"\n$1/'
mutate "C2 clean up before the last fetch"   's/(\n    fetch_missing\n)/\n    cleanup_attempt "\$attempt" "\$path"$1/'
mutate "C3 clean up exit-75 attempts too"    's/if \[ "\$fetching" -eq 1 \] && \[ -n "\$path" \]; then   # D15/path="\$\{path:-\$(build_path "\$LOG")\}"; if [ -n "\$path" ]; then   # D15/'
mutate "C4 a cleanup failure decides"        's/\|\| :   # C4/|| exit 1   # C4/'
mutate "C5 drop the cleanup timeout"         's/timeout -s TERM -k 5 "\$CLEANUP_TIMEOUT" "\$SNAPCRAFT_PYTHON"/"\$SNAPCRAFT_PYTHON"/'
mutate "C6 clean up only the last attempt"   's/\n    if \[ "\$fetching" -eq 1 \] && \[ -n "\$path" \]; then   # D15\n        cleanup_attempt [^\n]*\n    fi//; s/\ndone\n/\ndone\n[ "\$fetching" -eq 1 ] \&\& [ -n "\$path" ] \&\& cleanup_attempt "\$attempt" "\$path"\n/'
mutate "C7 drop set +x around the helper"    's/    set \+x   # C7 D19/    :   # C7 D19/'
mutate "C8 launchpadlib cache in ./"         's/--cache-dir "\$TMPD\/lpcache"/--cache-dir ".\/.lpcache"/'
mutate "C9 clean up only attempts with URLs"     's/if \[ "\$fetching" -eq 1 \] && \[ -n "\$path" \]; then   # D15/if [ "\$fetching" -eq 1 ] && [ -n "\$path" ] && [ -n "\$(resolved_archs)" ]; then   # D15/'
mutate "R1 rebuild check ignores the cleanup's time" 's/\n    used=\$\(\(\$\(date \+%s\) - start\)\)   # R1[^\n]*/\n    used=\$((t1 - start))/'
mutate "P1 no process-group leader check"     's/\n    \[ "\$sc_group" -eq 1 \] \|\| return 0   # P1[^\n]*//'
[ "$bad" -eq 0 ] && echo "All mutants killed." || echo "Some mutants SURVIVED or did not apply."
exit "$bad"
