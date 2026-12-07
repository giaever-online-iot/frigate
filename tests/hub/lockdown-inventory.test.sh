#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
SA=${SAMP:-tests/hub/lockdown/hub-port-sample.sh}; SU=${SUM:-tests/hub/lockdown/hub-port-summary.sh}; F=$PWD/tests/hub/fixtures/lockdown
samp() { local n=$1 k=$2; mkdir -p "$T/$n"; : > "$T/$n/script"; shift 2; for l in "$@"; do echo "$l" >> "$T/$n/script"; done
  ST="$T/$n" HUBFW_HUB_EXEC=$PWD/tests/hub/fixtures/lockdown-stub/exec/ssh-exec.sh HUBFW_SAMPLE_SLEEP=0 dash "$SA" "$T/$n/out" "$k"; echo $? > "$T/$n.rc"; }
lint "$SA"; lint "$SU"
samp V1 1 "0:$F/ss.sample.txt"
has "V1 heartbeat rc=0" ' SAMPLE rc=0$' "$T/V1/out"
has "V1 IPv4 remote on 22" ' 22 remote 198\.51\.100\.7$' "$T/V1/out"; has "V1 self on 8123" ' 8123 self 192\.0\.2\.5$' "$T/V1/out"
has "V1 v4-mapped loopback on 1883" ' 1883 loopback ::ffff:127\.0\.0\.1$' "$T/V1/out"; has "V1 IPv6 remote on 8123" ' 8123 remote 2001:db8::9$' "$T/V1/out"
hasnt "V1 port 5000 is not sampled" ' 5000 ' "$T/V1/out"
samp V2 2 "3:" "0:$F/ss.sample.txt"; check "V2 dead master: heartbeat only" 1 "$(grep -c ' SAMPLE rc=3$' "$T/V2/out")"
check "V2 the dead minute adds no peer lines" 1 "$(grep -c ' 22 remote 198\.51\.100\.7$' "$T/V2/out")"
has "V3 the port list includes 8971" "8971" "$SA"
for i in $(seq 1 20); do echo "0:$F/ss.sample.txt"; done > "$T/full"; mapfile -t L < "$T/full"; samp Y1 20 "${L[@]}"
dash "$SU" "$T/Y1/out" 20 > "$T/Y1.sum"; check "Y1 full coverage: rc 0" 0 $?
has "Y1 coverage line" '^coverage 20/20 \(100%\)$' "$T/Y1.sum"; has "Y1 a peer row" '^20 22 198\.51\.100\.7$' "$T/Y1.sum"; has "Y1 1883 NONE SEEN" '^port 1883 NONE SEEN$' "$T/Y1.sum"
mapfile -t L < <(for i in $(seq 1 10); do echo "0:$F/ss.sample.txt"; done; for i in $(seq 1 10); do echo "3:"; done); samp Y2 20 "${L[@]}"
dash "$SU" "$T/Y2/out" 20 > "$T/Y2.sum"; check "Y2 half coverage: rc 1" 1 $?
has "Y2 INVALID" '^INVALID: coverage below 95%' "$T/Y2.sum"; hasnt "Y2 no peer table" '^[0-9]+ [0-9]+ ' "$T/Y2.sum"; hasnt "Y2 no NONE SEEN" 'NONE SEEN' "$T/Y2.sum"
has "Y4 the gap is reported" '^longest gap 10 samples$' "$T/Y2.sum"
dash "$SU" "$T/Y1/out" 40 > "$T/Y5.sum"; check "Y5 missing samples count as gaps: rc 1" 1 $?
has "Y5 the 20 samples that never ran are the longest gap" '^longest gap 20 samples$' "$T/Y5.sum"
dash "$SU" --redact "$T/Y1/out" 20 > "$T/Y3.sum"; hasnt "Y3 redact: no IPv4" '[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+' "$T/Y3.sum"; hasnt "Y3 redact: no IPv6" ':[0-9a-f]*:' "$T/Y3.sum"
has "Y3 redact: peer#1" ' peer#1$' "$T/Y3.sum"
dash "$SU" "$T/Y1/out" 0 > /dev/null 2>&1; check "Y6 expected 0 is a usage error" 2 $?
# R5 fixes: over-full/stale files, used OUTFILE, 95% boundary, exact ssh-exec arguments
cat "$T/Y1/out" "$T/Y1/out" > "$T/Y7.out"; dash "$SU" "$T/Y7.out" 20 > "$T/Y7.sum"; check "Y7 40 samples against 20 expected: rc 1" 1 $?
has "Y7 says why" '^INVALID: more samples than expected: stale or reused file$' "$T/Y7.sum"; hasnt "Y7 no peer table" '^[0-9]+ [0-9]+ ' "$T/Y7.sum"
hb() { local i; for i in $(seq 1 "$1"); do echo "2026-01-01T00:00:00Z SAMPLE rc=0"; done; for i in $(seq 1 "$2"); do echo "2026-01-01T00:00:00Z SAMPLE rc=3"; done; }
hb 19 1 > "$T/Y8.out"; dash "$SU" "$T/Y8.out" 20 > /dev/null; check "Y8 19/20 is valid: rc 0" 0 $?
hb 18 2 > "$T/Y9.out"; dash "$SU" "$T/Y9.out" 20 > /dev/null; check "Y9 18/20 is invalid: rc 1" 1 $?
mkdir -p "$T/B"; : > "$T/B/script"; echo "0:$F/ss.sample.txt" >> "$T/B/script"
ST="$T/B" HUBFW_HUB_EXEC=$PWD/tests/hub/fixtures/lockdown-stub/exec/ssh-exec.sh HUBFW_SAMPLE_SLEEP=0 dash "$SA" "$T/B/out" 1; check "B1 first run into a new OUTFILE: rc 0" 0 $?
cp "$T/B/out" "$T/B/out.keep"
ST="$T/B" HUBFW_HUB_EXEC=$PWD/tests/hub/fixtures/lockdown-stub/exec/ssh-exec.sh HUBFW_SAMPLE_SLEEP=0 dash "$SA" "$T/B/out" 1 2> /dev/null; check "B2 second run into a used OUTFILE: rc 2" 2 $?
check "B3 the refused run made no hub call" 1 "$(wc -l < "$T/B/calls")"; cmp -s "$T/B/out" "$T/B/out.keep"; check "B4 the used OUTFILE is untouched" 0 $?
check "E1 every sample is exactly one plain ss exec" "exec exec ss -Htn state established" "$(sort -u "$T/V1/calls")"
check "E2 one exec per sample" 20 "$(wc -l < "$T/Y1/calls")"
exit "$fail"
