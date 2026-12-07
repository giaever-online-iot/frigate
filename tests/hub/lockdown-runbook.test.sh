#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
R=${RUNBOOK:-docs/w18-hub-lockdown-runbook.md}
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
# R10 (Q2 item 1): F1 stops a pending hub-ufw-revert.timer before its revert: the first command line of step 1's code
#   block is the stop, and no `ufw-guard.sh revert` precedes it inside the F1 section
check "R10 F1 step 1 first command stops hub-ufw-revert.timer" "sudo systemctl stop hub-ufw-revert.timer" "$(awk '/^### /{f=($0~/^### F1\. /); b=0; n=0} f&&/^1\. /{o=1} f&&o&&/^```/{b++; next} f&&o&&b==1&&!n&&NF{n=1; sub(/ *(2>\/dev\/null)? *;.*$/,""); print; exit}' "$R")"
check "R10 F1: stop precedes the first ufw-guard.sh revert" ok "$(awk '/^### /{f=($0~/^### F1\. /)} f&&/systemctl stop hub-ufw-revert\.timer/&&!s{s=NR} f&&/ufw-guard\.sh revert/&&!r{r=NR} END{print (s&&r&&s<=r ? "ok" : "s=" s+0 " r=" r+0)}' "$R")"
# R11 (Q2 item 2): "Changing a hole later (fallback)" edits <fwdir> and never takes a fresh copy from the repo
sec11=$(awk '/^## /{f=($0~/^## Changing a hole later \(fallback\)/)} f' "$R")
check "R11 change-later names <fwdir>" 1 "$(printf '%s\n' "$sec11" | grep -c '<fwdir>' | awk '{print ($1>0)}')"
check "R11 change-later: no 'steps 2' / fresh copy instruction" 0 "$(printf '%s\n' "$sec11" | grep -cE 'steps? 2|tests/hub/lockdown/hub-fw\.sh|steps 2 to 4')"
check "R11 change-later section found" 1 "$(printf '%s\n' "$sec11" | grep -c 'Changing a hole later (fallback)' | awk '{print ($1>0)}')"
# R12 (Q3, port 8971): the two existing IPv4 8971 allows stay; the runbook never adds, changes or deletes one; no IPv6 line
r12a() { grep -E 'ufw( insert [0-9]+| prepend| route)? (allow|limit)' "$1" | grep -cE '(^|[^0-9])8971([^0-9]|$)'; }   # ufw allow/limit lines that open 8971, short form (8971, 8971/tcp) or full (port 8971); not ranges or \-continued lines
printf '%s\n' 'sudo ufw allow 8971/tcp' 'sudo ufw allow 8971' 'sudo ufw insert 1 allow 8971/tcp' 'sudo ufw allow proto tcp from <LAN_CIDR_1> to any port 8971' \
  'sudo ufw prepend allow 8971/tcp' 'sudo ufw limit 8971/tcp' \
  'sudo ufw allow proto tcp from <LAN_CIDR_1> to any port 8123' 'sudo ufw allow 18971/tcp' > "$T/r12a.md"
check "R12a self-test: catches the short, full, insert, prepend and limit forms (6 of 6), not 8123 or 18971" 6 "$(r12a "$T/r12a.md")"
check "R12a no ufw allow line for port 8971" 0 "$(r12a "$R")"
check "R12b no fe80::/10 together with 8971" 0 "$(grep -cE 'fe80::/10.*8971|8971.*fe80::/10' "$R")"
check "R12c no ufw delete or reset line that mentions 8971" 0 "$(grep -E 'ufw (delete|reset)' "$R" | grep -c 8971)"
has "R12c U3 states the existing 8971 allows are never deleted" "Never delete the two existing 8971 allows" "$R"
check "R12d no 'Controller item' text that mentions 8971" 0 "$(grep -E 'Controller item' "$R" | grep -c 8971)"
check "R12d no 'Controller item' blockquote left" 0 "$(grep -c 'Controller item' "$R")"
check "R12e every V4 expectation naming 8971 says refused while nothing listens" 1 "$(grep -E '^Expected on every network' "$R" | grep -cE '8971 `refused` while nothing listens' | awk '{print ($1>0)}')"
check "R12e no V4 line leaves 8971 to a Controller item or says it times out" 0 "$(grep -E '^Expected on every network|^Expected.*8971' "$R" | grep -cE 'Controller item|8971[^.;]*times out')"
check "R12f F1 intro paragraph names TCP_LAN4" 1 "$(awk '/^### /{f=($0~/^### F1\. /)} f&&/^First revert ufw/' "$R" | grep -c 'TCP_LAN4' | awk '{print ($1>0)}')"
check "R12f F1 step 2 settings list names TCP_LAN4 after TCP_LAN" 1 "$(awk '/^### /{f=($0~/^### F1\. /)} f&&/^2\. Laptop/' "$R" | grep -c '`TCP_LAN`, `TCP_LAN4`, `TCP_HOST4`' | awk '{print ($1>0)}')"
# R13 (Q5): a home network beyond the two the maintainer named gets 8971 only on his word: P1F stops and asks, before U3 or F1
check "R13a P1F: STOP and ask about 8971 when it finds more than the two home networks" 1 "$(awk '/^### /{f=($0~/^### P1F\. /)} f' "$R" | grep -E '\*\*STOP' | grep -E 'more than the two' | grep -E '8971' | grep -cE 'U3.*F1|F1.*U3' | awk '{print ($1>0)}')"
check "R13b the stop rule lists the new-network 8971 question" 1 "$(awk '/^## /{f=($0~/^## Stop rule$/)} f' "$R" | grep -E 'more than the two' | grep -c 8971 | awk '{print ($1>0)}')"
check "R12f change-later (fallback) lists TCP_LAN4" 1 "$(awk '/^## /{f=($0~/^## Changing a hole later \(fallback\)/)} f' "$R" | grep -c 'TCP_LAN4' | awk '{print ($1>0)}')"
exit "$fail"
