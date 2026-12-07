#!/bin/sh
# hub-health.sh: W-18 READ-ONLY health gate, run before every HUB change (the runbook's stop rule; spec H16, R19).
# Needs no copy: bash tests/hub/ssh-exec.sh exec "$(cat tests/hub/lockdown/hub-health.sh)"   (runs as root via sudo -n)
# Prints one "key value" line per fact, then "verdict OK|WARN|STOP: reasons". Exit 0 for OK or WARN, 1 for STOP.
# It never writes: no redirection to a file, no rm/touch/mv/tee/sed -i.
set -u
SYS=${HUBFW_SYS:-/sys}; PROC=${HUBFW_PROC:-/proc}; ETC=${HUBFW_UFW_ETC:-/var/snap/ufw/current/etc}
stop=""; warn=""
up=$(awk '{ printf "%d", $1 / 60 }' "$PROC/uptime"); echo "uptime-min $up"
if journalctl -k -b -n 1 -q --no-pager 2>/dev/null | grep -q .; then jr=yes; else jr=no; stop="$stop journal-unreadable"; fi
echo "journal-readable $jr"
boots=$(journalctl --list-boots -q --no-pager 2>/dev/null | grep -c . || true); echo "journal-boots $boots"
if [ "${boots:-0}" -le 1 ] && [ "$up" -lt 1440 ]; then stop="$stop volatile-journal(undervoltage-before-this-boot-is-invisible)"; fi
uvq=$(journalctl -k --since -24h -q --no-pager 2>/dev/null) || stop="$stop journal-query-failed"
uv=$(printf '%s\n' "$uvq" | grep -ciE 'under-?voltage' || true); echo "undervoltage-24h $uv"
[ "${uv:-0}" -gt 0 ] && stop="$stop undervoltage"
ta=n/a
for h in "$SYS"/class/hwmon/*; do
  [ "$(cat "$h/name" 2>/dev/null)" = rpi_volt ] && ta=$(cat "$h/in0_lcrit_alarm" 2>/dev/null || echo n/a)
done
echo "throttle-alarm $ta"; [ "$ta" = 1 ] && stop="$stop undervoltage-alarm"
wr=$(findmnt -no OPTIONS /writable 2>/dev/null | cut -d, -f1); echo "writable ${wr:-unknown}"
[ "$wr" = rw ] || stop="$stop writable-not-rw"
deq=$(journalctl -k -b -q --no-pager 2>/dev/null) || stop="$stop journal-query-failed"
de=$(printf '%s\n' "$deq" |
  grep -ciE 'EXT4-fs error|I/O error|Remounting filesystem read-only|blocked for more than [0-9]+ seconds|mmc(blk)?[0-9]+(p[0-9]+)?: .*(time(d )?out|error)' || true)
echo "disk-errors-this-boot $de"; [ "${de:-0}" -gt 0 ] && stop="$stop disk-errors"
if systemctl is-failed --quiet hub-fw-lift.service 2>/dev/null; then bf=yes; warn="$warn bootcheck-failed"; else bf=no; fi
echo "bootcheck-failed $bf"
if iptables -C INPUT -j HUB-BOOT 2>/dev/null; then sh=up; [ "$up" -ge 10 ] && warn="$warn shield-still-up"; else sh=down; fi
echo "shield $sh"
if ip6tables -C INPUT -j HUB-BOOT 2>/dev/null; then sh6=up; [ "$up" -ge 10 ] && warn="$warn shield-still-up"; else sh6=down; fi
echo "shield6 $sh6"
if grep -qx 'ENABLED=yes' "$ETC/ufw/ufw.conf" 2>/dev/null; then ue=yes; else ue=no; fi; echo "ufw-enabled $ue"
[ "$up" -lt 30 ] && warn="$warn booted-${up}-min-ago"
if [ -n "$stop" ]; then echo "verdict STOP:$stop"; exit 1; fi
if [ -n "$warn" ]; then echo "verdict WARN:$warn"; exit 0; fi
echo "verdict OK"
