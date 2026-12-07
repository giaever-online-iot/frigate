#!/usr/bin/env bash
# W-23 P12 / SF10, W-27 F7: read-only check that the hub kernel logged no "Undervoltage detected" line since a time.
# It reads journald's KERNEL transport per boot, across ALL boots (`journalctl -k` would imply -b, the current boot
# only, and miss an undervoltage that crashed or rebooted the hub, as on 18 Nov). The hub has no RTC: a boot's early
# kernel lines carry a stale clock (before the time sync), so boots are NOT counted by a "Linux version" line's stamp.
# Rule (D10): --list-boots names every boot; a boot counts if its LAST entry is at or after the time. The boot that
# held the time (the newest kernel entry at or before it) is read from the time on, every later boot WHOLE (its
# stale-dated early lines included, the boot being new). Boots = counted boots minus that start boot. It also proves
# the journal reaches back to the time: one KERNEL-transport entry at or before it (the counted stream itself, so a
# per-user journal file cannot satisfy it). The start boot must be the FIRST live boot in --list-boots order (oldest
# first), else INCONCLUSIVE (W-27 final review F1): a new boot whose restored clock lies after the old boot's newest
# kernel line before the time, but still before it, would be taken as the start boot and read from the time only,
# dropping its stale-dated early lines (an undervoltage line among them) and turning a FAIL into a PASS. The same
# guard reads a start boot that is not live (the old boot's last entry before the time) as INCONCLUSIVE.
# Known limits: a boot that never synced its clock before it died has only stale stamps and can fall outside the
# window; when the boot before the start boot left no entry at or after the time, a start boot whose early lines are
# stale-dated before the time is read from the time on (no live boot before it to tell it from the boot that held the
# time). One command on the hub through tests/hub/ssh-exec.sh (the operator's existing master only).
# Usage: M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> tests/hub/power-check.sh --since <epoch> [--allow-boots N]
# Exit: 0 PASS (0 undervoltage, boots <= N); 1 FAIL; 2 usage; 3 the master is gone; 4 INCONCLUSIVE (the journal
# cannot be read or does not cover the window: never reported as 0).
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); EXEC="$HERE/ssh-exec.sh"
usage() { echo "usage: power-check.sh --since <epoch> [--allow-boots N]" >&2; exit 2; }
SINCE=""; ALLOW=0
while [ $# -gt 0 ]; do
  case "$1" in
    --since) [ $# -ge 2 ] || usage; SINCE=$2; shift 2 ;;
    --allow-boots) [ $# -ge 2 ] || usage; ALLOW=$2; shift 2 ;;
    *) usage ;;
  esac
done
case "$SINCE" in ''|*[!0-9]*) usage ;; esac
case "$ALLOW" in ''|*[!0-9]*) usage ;; esac
ISO=$(date -u -d "@$SINCE" +%Y-%m-%dT%H:%M:%SZ)
# shellcheck disable=SC2016  # expanded on the hub, not here
REMOTE='S='"$SINCE"'; krc=0
k0=$(journalctl _TRANSPORT=kernel --until @$S -r -n 1 --no-pager -q -o export 2>/dev/null) || krc=1
c=$(printf "%s\n" "$k0" | grep -c "^__REALTIME_TIMESTAMP=")
b0=$(printf "%s\n" "$k0" | sed -n "s/^_BOOT_ID=//p" | head -n 1)
lb=$(journalctl --list-boots --no-pager -q 2>/dev/null) || krc=1
boots=0; uv=0; live=0
for id in $(printf "%s\n" "$lb" | awk "length(\$2) == 32 && \$2 ~ /^[0-9a-f]+\$/ { print \$2 }"); do
  last=$(journalctl -b "$id" -r -n 1 --no-pager -q -o short-unix 2>/dev/null | awk "NR == 1 { print int(\$1) }")
  [ -n "$last" ] || { krc=1; continue; }
  [ "$last" -ge "$S" ] || continue
  live=$((live + 1))
  [ "$live" = 1 ] && [ "$id" != "$b0" ] && krc=1  # W-27 F1: the start boot must be the first live boot listed
  if [ "$id" = "$b0" ]; then k=$(journalctl _TRANSPORT=kernel -b "$id" --since @$S --no-pager -q -o cat 2>/dev/null) || krc=1
  else boots=$((boots + 1)); k=$(journalctl _TRANSPORT=kernel -b "$id" --no-pager -q -o cat 2>/dev/null) || krc=1  # W-27 D10: a new boot, whole
  fi
  uv=$((uv + $(printf "%s\n" "$k" | grep -c "Undervoltage detected")))
done
[ "$live" -gt 0 ] || krc=1  # the boot running this command is live: none parsed means a failure
printf "krc=%s\ncover=%s\nuv=%s\nboots=%s\n" "$krc" "$c" "$uv" "$boots"'
out=$("$EXEC" exec "$REMOTE" 2>&1 </dev/null); rc=$?
[ "$rc" = 3 ] && { echo "power-check: MASTER GONE; nothing was read" >&2; exit 3; }
get() { printf '%s\n' "$out" | sed -n "s/^$1=//p" | head -n 1; }
krc=$(get krc); cover=$(get cover); uv=$(get uv); boots=$(get boots)
for v in "$krc" "$cover" "$uv" "$boots"; do case "$v" in ''|*[!0-9]*) rc=99 ;; esac; done
if [ "$rc" != 0 ] || [ "$krc" != 0 ] || [ "$cover" != 1 ]; then
  echo "power-check: INCONCLUSIVE: the kernel journal since $ISO cannot be read or does not reach back that far"; exit 4
fi
echo "power-check: since $ISO: undervoltage lines $uv, boots $boots (allowed $ALLOW)"
if [ "$uv" != 0 ] || [ "$boots" -gt "$ALLOW" ]; then echo "power-check: FAIL"; exit 1; fi
echo "power-check: PASS"
