#!/usr/bin/env bash
# Test of the W-35 native build workflow (spec docs/superpowers/specs/2026-12-10-w35-arm64-build-design.md,
# §8). No network: it parses the workflow with yq, and runs the guard, head, network, check and
# log-copy scripts from the workflow text with bash against stubs (G, H, E, K and C cases below),
# and the job summary's (J cases).
# Rules:
#   N1  on: exactly workflow_dispatch
#   N2  input sha: required string; input arch: choice of exactly arm64,amd64, default arm64
#   N3  runs-on maps arm64 to ubuntu-26.04-arm, else ubuntu-26.04; no "-latest" anywhere
#   N4  top-level permissions {}; job permissions exactly attestations, contents read, id-token
#   N5  no "secrets." and no "github.token" anywhere in the file
#   N6  no ${{ in any run: inputs and outputs reach scripts only through env
#   N7  the first step is the guard; G1-G9 run it
#   N8  checkout@v7, persist-credentials false, fetch-depth 1, then the head step; H1-H4 run it
#   N9  exactly one step runs snapcraft pack, with --use-lxd and --platform; no --destructive-mode
#   N10 order: lxd-net < pack < check < attest < upload-snap; the check runs native-snap-check.sh; K1-K4
#   N11 upload-snap: upload-artifact@v7, 1 day, level 0, error when no files, name arch+sha+run id
#   N12 attest: actions/attest@v4 with only subject-path = the checked snap
#   N13 job timeout 300; pack timeout 270; concurrency names arch and sha, never cancels
#   N14 lint-test.yml's pull_request paths cover native-build.yml
#   N15 copy-logs and upload-logs: if always() && pack not success/skipped, 10 min, 3 days, *.log; C1
#   N16 the network step fails loudly when egress stays blocked; E1-E3 run it
#   N17 the disk guard step runs native-disk-guard.sh on the pool's filesystem, no threshold override
#   N18 D5/D8 stay fatal: no step from guard through upload-snap has if: or continue-on-error:, nor the job
# Usage: w35-workflows.test.sh [workflows-dir]   (default: ../workflows)
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WFDIR="${1:-$HERE/../workflows}"
NB="$WFDIR/native-build.yml"; LINT="$WFDIR/lint-test.yml"
fail=0
check() { # desc expected actual
  if [ "$2" = "$3" ]; then printf 'ok   - %s\n' "$1"
  else printf 'FAIL - %s\n       expected: [%s]\n       actual:   [%s]\n' "$1" "$2" "$3"; fail=1; fi
}
command -v yq >/dev/null 2>&1 || { echo "FAIL - yq is not on PATH"; exit 1; }
for f in "$NB" "$LINT"; do [ -f "$f" ] || { echo "FAIL - no workflow file at $f"; exit 1; }; done
# On stdin: a strictly confined yq (the snap) cannot open files under /tmp.
yf() { yq "$1" - <"$2"; }
n() { yf "$1" "$NB"; }
[ "$(n '.jobs | type' 2>&1)" = "!!map" ] || { echo "FAIL - yq cannot parse $NB as a workflow"; exit 1; }
S='.jobs.build.steps'
idx() { n "$S | to_entries | map(select(.value.id == \"$1\")) | .[0].key // \"none\""; }
step() { printf '%s[%s]' "$S" "$(idx "$1")"; }
runof() { n "$(step "$1").run // \"\""; }
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
# shellcheck disable=SC2016  # ${{ }} below is literal workflow text, never a shell expansion
{
check "N1 only workflow_dispatch" "workflow_dispatch" "$(n '.on | keys | join(",")')"
check "N2 sha required string" "true string" "$(n '.on.workflow_dispatch.inputs.sha | (.required | tostring) + " " + .type')"
check "N2 arch choice arm64,amd64 default arm64" "choice arm64,amd64 arm64" \
  "$(n '.on.workflow_dispatch.inputs.arch | .type + " " + (.options | join(",")) + " " + .default')"
check "N3 runs-on" "\${{ inputs.arch == 'arm64' && 'ubuntu-26.04-arm' || 'ubuntu-26.04' }}" "$(n '.jobs.build."runs-on"')"
check "N3 no -latest anywhere" "0" "$(grep -c -- '-latest' "$NB")"
check "N4 top-level permissions {}" "!!map 0" "$(n '.permissions | type + " " + (length | tostring)')"
check "N4 job permissions" "attestations=write,contents=read,id-token=write" \
  "$(n '.jobs.build.permissions | to_entries | map(.key + "=" + .value) | sort | join(",")')"
check "N4 exactly one job, build" "build" "$(n '.jobs | keys | join(",")')"
check "N5 no secrets. anywhere" "0" "$(grep -c 'secrets\.' "$NB")"
check "N5 no github.token anywhere" "0" "$(grep -ciE 'github\s*\.\s*token' "$NB")"
check "N6 no \${{ in any run" "0" "$(n "[${S}[].run // \"\" | select(test(\"[$][{][{]\"))] | length")"
check "N7 the first step is the guard" "0" "$(idx guard)"
check "N7 the guard takes sha and arch through env" '${{ inputs.sha }} ${{ inputs.arch }}' "$(n "$(step guard).env | .WANT_SHA + \" \" + .ARCH")"
check "N8 checkout@v7, no persisted credentials, depth 1" "actions/checkout@v7 false 1" \
  "$(n "${S}[1] | .uses + \" \" + (.with.\"persist-credentials\" | tostring) + \" \" + (.with.\"fetch-depth\" | tostring)")"
check "N8 the head step follows checkout" "2" "$(idx head)"
check "N8 the head step takes the sha through env" '${{ inputs.sha }}' "$(n "$(step head).env.WANT_SHA")"
check "N9 exactly one snapcraft pack" "1" "$(n "[${S}[] | select((.run // \"\") | test(\"snapcraft pack\"))] | length")"
check "N9 pack uses LXD and --platform" "1 1" "$(runof pack | grep -c -- '--use-lxd') $(runof pack | grep -c -- '--platform \$ARCH')"
check "N9 no --destructive-mode anywhere" "0" "$(grep -c -- '--destructive-mode' "$NB")"
check "N9 snapcraft 9.x/stable, installed or refreshed" "2" "$(runof tools | grep -cE 'sudo snap (install|refresh) snapcraft --classic --channel=9\.x/stable')"
check "N9 LXD 5.21/stable, installed or refreshed" "2" "$(runof tools | grep -cE 'sudo snap (install|refresh) lxd --channel=5\.21/stable')"
order="$(for i in lxd-net pack check attest upload-snap; do idx "$i"; done | paste -sd' ')"
check "N10 lxd-net < pack < check < attest < upload-snap" "yes" \
  "$(awk '{ ok = ($0 !~ /none/); for (i = 2; i <= NF; i++) if ($i + 0 <= $(i-1) + 0) ok = 0; print ok ? "yes" : "no" }' <<<"$order")"
check "N10 the check step runs native-snap-check.sh" "1" "$(runof check | grep -c '^\.github/scripts/native-snap-check\.sh "\$f" "\$ARCH" "\$VERSION"$')"
U="$(step upload-snap)"
check "N11 upload-snap: upload-artifact@v7, 1 day, level 0, error" "actions/upload-artifact@v7 1 0 error" \
  "$(n "$U | .uses + \" \" + (.with.\"retention-days\" | tostring) + \" \" + (.with.\"compression-level\" | tostring) + \" \" + .with.\"if-no-files-found\"")"
check "N11 upload-snap name" 'frigate-${{ inputs.arch }}-${{ inputs.sha }}-run${{ github.run_id }}' "$(n "$U.with.name")"
A="$(step attest)"
check "N12 attest uses actions/attest@v4" "actions/attest@v4" "$(n "$A.uses")"
check "N12 attest has only subject-path = the checked snap" 'subject-path=${{ steps.check.outputs.snap }}' \
  "$(n "$A.with | to_entries | map(.key + \"=\" + .value) | join(\",\")")"
check "N13 job timeout 300" "300" "$(n '.jobs.build."timeout-minutes"')"
check "N13 pack timeout 270" "270" "$(n "$(step pack).\"timeout-minutes\"")"
check "N13 concurrency" 'native-build-${{ inputs.arch }}-${{ inputs.sha }} false' \
  "$(n '.concurrency | .group + " " + (."cancel-in-progress" | tostring)')"
check "N14 lint-test's paths cover native-build.yml" "1" \
  "$(yf '.on.pull_request.paths[]' "$LINT" | grep -cxE '\.github/workflows/(native-build\.yml|\*\*)' | awk '{ print ($1 >= 1) ? 1 : 0 }')"
COND='${{ always() && steps.pack.outcome != '"'success'"' && steps.pack.outcome != '"'skipped'"' }}'
for s in copy-logs upload-logs; do
  check "N15 $s: if, 10 min" "$COND 10" "$(n "$(step "$s") | .if + \" \" + (.\"timeout-minutes\" | tostring)")"
done
L="$(step upload-logs)"
check "N15 upload-logs: 3 days, the collected *.log files" 'actions/upload-artifact@v7 3 ${{ runner.temp }}/snapcraft-logs/*.log' \
  "$(n "$L | .uses + \" \" + (.with.\"retention-days\" | tostring) + \" \" + .with.path")"
check "N15 upload-logs after copy-logs" "yes" "$([ "$(idx upload-logs)" -gt "$(idx copy-logs)" ] && echo yes || echo no)"
check "N16 the network step's loud failure" "1" "$(runof lxd-net | grep -c '::error::LXD egress: FORWARD drops and no DOCKER-USER rule')"
check "N17 the disk guard runs on the pool's filesystem" "1" "$(runof diskguard | grep -cx '\.github/scripts/native-disk-guard\.sh "\$POOL_FS"')"
check "N17 no threshold override" "0" "$(grep -cE '(FLOOR|NEED)_GB' "$NB")"
check "N17 the disk guard runs before pack" "yes" "$([ "$(idx diskguard)" -lt "$(idx pack)" ] && echo yes || echo no)"
g="$(idx guard)"; u="$(idx upload-snap)"
if [ "$g" = none ] || [ "$u" = none ]; then lax="guard or upload-snap missing"
else lax="$(n "[$S | to_entries | .[] | select(.key >= $g and .key <= $u) | select(.value | (has(\"if\") or has(\"continue-on-error\"))) | (.value.id // .value.name)] | join(\",\")")"; fi
check "N18 no step from guard through upload-snap has if or continue-on-error" "" "$lax"
check "N18 the job has no if or continue-on-error" "false false" \
  "$(n '.jobs.build | (has("if") | tostring) + " " + (has("continue-on-error") | tostring)')"
}

# Behavioural cases: the step's own script, run as GitHub runs it (bash -eo pipefail), with stubs.
mkdir -p "$T/bin"
runstep() { # id dir [VAR=value...] -> "rc=<n>|<first ::error:: or last line>"
  local id="$1" dir="$2"; shift 2; local o rc=0
  runof "$id" >"$T/$id.sh"
  o="$(cd "$dir" && env PATH="$T/bin:$PATH" "$@" bash --noprofile --norc -eo pipefail "$T/$id.sh" 2>&1)" || rc=$?
  printf 'rc=%s|%s' "$rc" "$( (grep -m1 '^::error::' <<<"$o") || tail -n 1 <<<"$o")"
}
printf '%s\n' '#!/usr/bin/env bash' 'echo "$FAKE_M"' >"$T/bin/uname"; chmod +x "$T/bin/uname"
H40=0123456789abcdef0123456789abcdef01234567
gd() { runstep guard "$T" GITHUB_REF="${REF:-refs/heads/main}" GITHUB_SHA="${GSHA:-$H40}" WANT_SHA="${WSHA-$H40}" ARCH="${AR:-arm64}" FAKE_M="${FM:-aarch64}"; }
check "G1 the named branch head, arm64 on aarch64" "rc=0|guard: building $H40 (refs/heads/main) for arm64" "$(gd)"
check "G2 the branch moved" "rc=1|::error::guard: the branch head 1123456789abcdef0123456789abcdef01234567 is not the named commit $H40" "$(GSHA=1123456789abcdef0123456789abcdef01234567 gd)"
check "G3 a tag" "rc=1|::error::guard: dispatch from a branch, not refs/tags/v1" "$(REF=refs/tags/v1 gd)"
check "G4 upper-case hex" "rc=1|::error::guard: sha must be 40 lowercase hex" "$(WSHA=0123456789ABCDEF0123456789abcdef01234567 gd)"
check "G5 39 characters" "rc=1|::error::guard: sha must be 40 lowercase hex" "$(WSHA=${H40%7} gd)"
check "G6 a pasted trailing space" "rc=1|::error::guard: sha must be 40 lowercase hex" "$(WSHA="$H40 " gd)"
check "G7 an arch outside the two" "rc=1|::error::guard: arch must be arm64 or amd64" "$(AR=riscv64 gd)"
check "G8 arm64 asked, x86_64 runner" "rc=1|::error::guard: the runner is x86_64, not aarch64" "$(FM=x86_64 gd)"
check "G9 amd64 on x86_64" "rc=0|guard: building $H40 (refs/heads/main) for amd64" "$(AR=amd64 FM=x86_64 gd)"

# H: the head step in a scratch git repo; its output file is read back.
hd() { # version-line -> "rc=..|..|<GITHUB_OUTPUT>"
  rm -rf "$T/repo"; mkdir -p "$T/repo/snap"; printf 'name: frigate\n%s\nbase: core26\n' "$1" >"$T/repo/snap/snapcraft.yaml"
  git -C "$T/repo" init -q && git -C "$T/repo" -c user.name=t -c user.email=t@t add -A \
    && git -C "$T/repo" -c user.name=t -c user.email=t@t commit -qm t
  : >"$T/out"
  printf '%s|%s' "$(runstep head "$T/repo" WANT_SHA="${HW:-$(git -C "$T/repo" rev-parse HEAD)}" GITHUB_OUTPUT="$T/out")" "$(cat "$T/out")"
}
check "H1 a quoted version" "rc=0||version=0.18.2" "$(hd "version: '0.18.2'" | sed 's/|[^|]*|/||/')"
check "H2 an unquoted version" "rc=0||version=0.18.2" "$(hd "version: 0.18.2" | sed 's/|[^|]*|/||/')"
check "H3 no version line" "rc=1|::error::no version line in snap/snapcraft.yaml|" "$(hd "summary: x")"
h4="$(HW=$H40 hd "version: 0.18.2")"
check "H4 HEAD is not the named commit" "rc=1|::error::checked out $(git -C "$T/repo" rev-parse HEAD), not the named commit $H40|" "$h4"

# E: the network step against stub sudo and iptables. STATE/<tool>.chain present = DOCKER-USER exists.
printf '%s\n' '#!/usr/bin/env bash' 'exec "$@"' >"$T/bin/sudo"
cat >"$T/bin/iptables" <<'EOF'
#!/usr/bin/env bash
t="$(basename "$0")"; s="$STATE/$t"
case "$1 $2" in
  "-n -L") [ -e "$s.chain" ] ;;
  "-I DOCKER-USER") [ -e "$s.chain" ] || exit 1; shift 2; printf '%s\n' "$*" >>"$s.rules" ;;
  "-C DOCKER-USER") shift 2; grep -qxF -- "$*" "$s.rules" 2>/dev/null ;;
  "-S FORWARD") echo "-P FORWARD $(cat "$STATE/policy")" ;;
  *) exit 2 ;;
esac
EOF
chmod +x "$T/bin/sudo" "$T/bin/iptables"; ln -sf iptables "$T/bin/ip6tables"
eg() { # policy chain(yes|no)
  rm -rf "$T/st"; mkdir "$T/st"; echo "$1" >"$T/st/policy"
  if [ "$2" = yes ]; then : >"$T/st/iptables.chain"; : >"$T/st/ip6tables.chain"; fi
  runstep lxd-net "$T" STATE="$T/st"
}
check "E1 Docker's chain present, FORWARD drops: rules added, ok" "rc=0|LXD egress: ok" "$(eg DROP yes)"
check "E1 both families got both rules" "2 2" "$(wc -l <"$T/st/iptables.rules" | tr -d ' ') $(wc -l <"$T/st/ip6tables.rules" | tr -d ' ')"
check "E2 no chain, FORWARD drops: loud failure" "rc=1|::error::LXD egress: FORWARD drops and no DOCKER-USER rule" "$(eg DROP no)"
check "E3 no chain, FORWARD accepts: ok" "rc=0|LXD egress: ok" "$(eg ACCEPT no)"

# K: the check step with a stub native-snap-check.sh that records its arguments.
ck() { # snap files... -> result
  rm -rf "$T/ck"; mkdir -p "$T/ck/.github/scripts"
  printf '%s\n' '#!/usr/bin/env bash' 'echo "$*" >"$CK_ARGS"' >"$T/ck/.github/scripts/native-snap-check.sh"
  chmod +x "$T/ck/.github/scripts/native-snap-check.sh"
  local f; for f in "$@"; do echo "$f" >"$T/ck/$f"; done
  : >"$T/out"
  runstep check "$T/ck" ARCH=arm64 VERSION=0.18.2 GITHUB_OUTPUT="$T/out" CK_ARGS="$T/ck.args"
}
check "K1 no snap" "rc=1|::error::expected exactly one .snap, found 0: " "$(ck)"
check "K2 two snaps" "rc=1|::error::expected exactly one .snap, found 2: frigate_0.18.2_amd64.snap frigate_0.18.2_arm64.snap" "$(ck frigate_0.18.2_amd64.snap frigate_0.18.2_arm64.snap)"
check "K3 the wrong name" "rc=1|::error::built frigate_0.18.1_arm64.snap, expected frigate_0.18.2_arm64.snap" "$(ck frigate_0.18.1_arm64.snap)"
ck frigate_0.18.2_arm64.snap >/dev/null
check "K4 one right snap: checked, sha256 file, outputs" \
  "frigate_0.18.2_arm64.snap arm64 0.18.2|snap=frigate_0.18.2_arm64.snap|$(sha256sum "$T/ck/frigate_0.18.2_arm64.snap" | cut -d' ' -f1)" \
  "$(cat "$T/ck.args")|$(sed -n 1p "$T/out")|$(cut -d' ' -f1 "$T/ck/frigate_0.18.2_arm64.snap.sha256")"

# C: the log copy with no snapcraft logs at all (pack failed before snapcraft wrote one).
mkdir -p "$T/home" "$T/rt"
check "C1 no logs: the copy still succeeds" "rc=0|snapcraft logs collected: 0" "$(runstep copy-logs "$T" HOME="$T/home" RUNNER_TEMP="$T/rt")"

# J: the always() job summary after a run that stopped at the guard: no step outputs, no disk samples.
js() { # sha -> "rc=..|<source row>"
  : >"$T/summary.md"
  local r; r="$(runstep summary "$T" WANT_SHA="$1" ARCH=arm64 GITHUB_REF=refs/heads/main \
    GITHUB_STEP_SUMMARY="$T/summary.md" RUNNER_TEMP="$T/rt")"
  printf '%s|%s' "${r%%|*}" "$(grep '^| source |' "$T/summary.md")"
}
check "J1 no disk samples: the summary is still written" "rc=0|| source | \`$H40\` (refs/heads/main) |" "$(js "$H40")"
printf '%s\n' 900 300 700 >"$T/rt/disk-samples"; js "$H40" >/dev/null
check "J2 with disk samples: their minimum" "| minimum free | 300 bytes |" "$(grep '^| minimum free |' "$T/summary.md")"
rm -f "$T/rt/disk-samples"
check "J3 a sha the guard rejects is not printed" "rc=0|| source | (invalid) (refs/heads/main) |" "$(js "$H40\` <b>x</b>")"

[ "$fail" -eq 0 ] && echo "All w35-workflows tests passed." || echo "Some w35-workflows tests FAILED."
exit "$fail"
