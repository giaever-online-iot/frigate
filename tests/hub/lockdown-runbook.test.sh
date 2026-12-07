#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
R=docs/w18-hub-lockdown-runbook.md
has "R1 stop rule section" '^## Stop rule$' "$R"
check "R2 every step heading has a label" 0 "$(grep -E '^### [A-Z][A-Z0-9-]*\. ' "$R" | grep -vcE '^### [A-Z][A-Z0-9-]*\. \[(LAPTOP|HUB|HUB, maintainer only)\] ')"
check "R2b every ### heading is a step" 0 "$(grep -E '^### ' "$R" | grep -vcE '^### [A-Z][A-Z0-9-]*\. ')"
# R3: every HUB section has Rollback: and SSH check:
awk '/^### /{if(h&&!(r&&s))print id; id=$2; h=($0~/\[HUB/); r=s=0} /^Rollback:/{r=1} /^SSH check:/{s=1} END{if(h&&!(r&&s))print id}' "$R" > "$T/missing"
check "R3 HUB steps missing Rollback/SSH check" "" "$(cat "$T/missing")"
# R4: every tests/hub/lockdown/* path named exists
for p in $(grep -oE 'tests/hub/lockdown/[A-Za-z0-9._-]+' "$R" | sort -u); do check "R4 exists: $p" yes "$([ -e "$p" ] && echo yes)"; done
# R5: never a bare ufw disable, never iptables-restore, never flush-all as a command
check "R5 no bare 'ufw disable' command" 0 "$(grep -E '^\s*sudo ufw disable' "$R" | wc -l)"
check "R5 no restore/flush-all command" 0 "$(grep -E '^\s*(sudo )?(ip6?tables(-legacy)?-restore|.*ufw-init flush-all)' "$R" | wc -l)"
# R6 (N3): a secret-handling invocation only in a maintainer-only step. It matches invocations, not mentions; "sh" must not be
#   the tail of a file name, so a copy line ".../mqtt-anon-check.sh /root/hub-fw/..." does not match, but exec 'sh /root/...' does
check "R6 secret-handling commands only in maintainer-only steps" "" "$(awk '/^### /{m=($0~/maintainer only/)} /(^|[^.A-Za-z0-9_-])sh \/root\/hub-fw\/(mqtt-auth\.sh pwd-(init|set)|mqtt-anon-check\.sh)|head -c 24 \/dev\/urandom/&&!m{print NR}' "$R")"
# R6b (S11): a maintainer-only step never goes through the orchestrator's master; the card rule is written down
check "R6b no ssh-exec in maintainer-only steps" "" "$(awk '/^### /{m=($0~/maintainer only/)} m&&/ssh-exec\.sh/{print NR}' "$R")"
has "R6c the card rule" 'never from a Chim card or a `!` command' "$R"
# R9 (S4): every enable is preceded by ssh-allow in its own code block (ruling R7: the fence resets, so a step with
#   two enables needs an ssh-allow before each)
check "R9 every enable follows an ssh-allow in its code block" "" "$(awk '/^### /{s=0} /^```/{s=0} /ufw-guard\.sh ssh-allow/{s=1} /ufw-guard\.sh enable/&&!s{print NR}' "$R")"
# R7: hygiene: no private IPv4 literal, no email
check "R7 no private IPv4" 0 "$(grep -cE '\b(10\.[0-9]+\.[0-9]+\.[0-9]+|192\.168\.[0-9]+\.[0-9]+|172\.(1[6-9]|2[0-9]|3[01])\.[0-9]+\.[0-9]+)\b' "$R")"
check "R7 no email" 0 "$(grep -cE '[A-Za-z0-9._-]+@[A-Za-z0-9-]+\.[A-Za-z]' "$R")"
# R8: the health gate opens every change phase, and every unfilled-placeholder warning is present
check "R8 health gate before B1, U1, U3, U6, F3, F7 (N4)" 6 "$(grep -cE '^Gate: run H0 first' "$R")"
has "R8 placeholder warning" "Never paste a line that still has" "$R"
exit "$fail"
