#!/bin/sh
# ufw-guard.sh: W-18 lock-out safety net for the ufw snap on the hub. Run as root.
# Usage: sh /root/hub-fw/ufw-guard.sh enable|arm|confirm|revert|boot|bootcheck|ssh-allow|status
#   enable    record state, arm the revert timer, then `ufw --force enable` (ufw must be inactive)
#   arm       arm the revert timer only, before a risky edit on an ACTIVE ufw; then edit, then confirm
#   confirm   from an ssh connection opened AFTER the change (enforced): stop the timer, keep ufw as it is
#   revert    what the timer runs: ufw disable, legacy policies to what the system/Docker need (D16)
#   boot      run by hub-ufw-guard.service: re-arm the timer if a change was never confirmed
#   bootcheck run by hub-fw-lift.service after ufw.srv: lift the boot shield, or keep it and take ufw down (D18)
#   ssh-allow put the SSH allow into ufw's before.rules/before6.rules, atomically (D2)
# Never touches Docker's chains; never runs iptables-restore.
# Fix wave 1: boot arms the timer before the marker write (S1); revert opens INPUT before `ufw disable` (S3);
# enable writes the SSH allow first (S4); confirm wants a connection opened after the change and after the last
# edit of the firewall files (S5); bootcheck retries the load and never persists a disable (S6); persisted_ok
# checks default/ufw too (S7); bootcheck reports a shield that did not lift (S2); `timeout -k` on every ufw call.
# Fix wave 2: bootcheck opens legacy INPUT/OUTPUT before its retry's ufw call (R1).
# Amendment 1: every state write is checked and made durable (sync). POSIX suspends `set -e` inside a
# function called from `if`, `||` or `&&`, so each step that must not fail silently says `|| return 1`.
set -eu
umask 077
REVERT_SECONDS=600
DIR=${HUBFW_DIR:-/root/hub-fw}                  # HUBFW_* are test overrides; sudo resets them on the hub
UFW=${HUBFW_UFW:-/snap/bin/ufw}
ETC=${HUBFW_UFW_ETC:-/var/snap/ufw/current/etc}
SELF=${HUBFW_SELF:-$DIR/ufw-guard.sh}
SHIELD=${HUBFW_SHIELD:-$DIR/hub-fw-shield.sh}
PROC=${HUBFW_PROC:-/proc}
CONF=$ETC/ufw/ufw.conf
U=hub-ufw-revert

disk() { echo "ufw-guard: the disk is not taking writes: NOT changing anything" >&2; }

ufw_active() { timeout -k 5 60 "$UFW" status | grep -q '^Status: active'; }   # ufw's lock waits forever: bound it

loaded_ok() {   # before*.rules really loaded: ESTABLISHED accept present in both families
  iptables-legacy -S ufw-before-input 2>/dev/null | grep -q ESTABLISHED &&
    ip6tables-legacy -S ufw6-before-input 2>/dev/null | grep -q ESTABLISHED
}

ssh_live() {    # an SSH allow from any source is loaded in both families (before.rules or user rules)
  iptables-legacy -S 2>/dev/null | grep -Eq -- '^-A ufw-(before|user)-input -p tcp (-m tcp )?--dport 22 -j ACCEPT$' &&
    ip6tables-legacy -S 2>/dev/null | grep -Eq -- '^-A ufw6-(before|user)-input -p tcp (-m tcp )?--dport 22 -j ACCEPT$'
}

user_short() {  # a user rules file holds more rules than its loaded chain: that file did not load
  for fam in 4 6; do
    if [ "$fam" = 4 ]; then file=user.rules; c=ufw-user-input; b=iptables-legacy
    else file=user6.rules; c=ufw6-user-input; b=ip6tables-legacy; fi
    want=$(grep -c "^-A $c " "$ETC/ufw/$file" 2>/dev/null || true)
    have=$($b -S "$c" 2>/dev/null | grep -c '^-A ' || true)
    if [ "${have:-0}" -lt "${want:-0}" ]; then return 0; fi
  done
  return 1
}

last_line() { awk 'NF { l = $0 } END { print l }' "$1" 2>/dev/null || true; }

persisted_ok() {   # what the next boot loads: complete user rules files, a whole default/ufw, ENABLED=yes
  [ "$(last_line "$ETC/ufw/user.rules")" = COMMIT ] && [ "$(last_line "$ETC/ufw/user6.rules")" = COMMIT ] &&
    grep -qx 'ENABLED=yes' "$CONF" || return 1
  for k in IPV6 MANAGE_BUILTINS; do grep -q "^$k=" "$ETC/default/ufw" || return 1; done   # ufw-init aborts on an empty file
  for p in INPUT OUTPUT FORWARD; do grep -Eq "^DEFAULT_${p}_POLICY=\"(ACCEPT|DROP|REJECT)\"\$" "$ETC/default/ufw" || return 1; done
}

set_conf_disabled() { sed -i 's/^ENABLED=.*/ENABLED=no/' "$CONF" && sync; }   # so a reboot never reloads a bad set

record() {   # all four iptables views + ufw's config (a record only: never restored with iptables-restore)
  ts=$(date -u +%Y%m%dT%H%M%SZ)
  mkdir -p "$DIR/backup" || return 1
  iptables-save > "$DIR/backup/$ts.nft.v4" || return 1
  ip6tables-save > "$DIR/backup/$ts.nft.v6" || return 1
  iptables-legacy-save > "$DIR/backup/$ts.legacy.v4" || return 1
  ip6tables-legacy-save > "$DIR/backup/$ts.legacy.v6" || return 1
  cp -a "$ETC" "$DIR/backup/$ts.ufw-etc" || return 1
}

docker_fwd() {   # $1 = iptables-legacy-save | ip6tables-legacy-save. Docker's chains in that legacy table
  if "$1" | grep -q '^:DOCKER'; then echo DROP; else echo ACCEPT; fi   # => Docker set FORWARD DROP there
}

conn_id() {   # pid:starttime of the nearest sshd/sshd-session ancestor = this SSH connection; "none" without one
  pid=${HUBFW_PID:-$$}; n=0
  while [ "$n" -lt 64 ] && [ "$pid" -gt 1 ]; do
    line=$(cat "$PROC/$pid/stat" 2>/dev/null) || break
    comm=${line#*(}; comm=${comm%)*}; rest=${line##*) }
    # shellcheck disable=SC2086
    set -- $rest                          # $2 = ppid, $20 = starttime (fields 4 and 22 of /proc/PID/stat)
    case "$comm" in sshd|sshd-session) echo "$pid:${20}"; return 0 ;; esac
    pid=$2; n=$((n + 1))
  done
  echo none
}

boot_id() { cat "$PROC/sys/kernel/random/boot_id" 2>/dev/null || echo unknown; }
conn_epoch() {   # $1 = pid:starttime -> when that sshd process started, in seconds since the epoch
  bt=$(awk '$1 == "btime" { print $2 }' "$PROC/stat" 2>/dev/null) && [ -n "$bt" ] || return 1
  hz=$(getconf CLK_TCK 2>/dev/null || echo 100); echo $((bt + ${1#*:} / hz))
}
newest_change() {   # newest mtime among the files a firewall change writes, and the marker
  stat -c %Y "$CONF" "$ETC/default/ufw" "$ETC/ufw/user.rules" "$ETC/ufw/user6.rules" \
    "$ETC/ufw/before.rules" "$ETC/ufw/before6.rules" "$DIR/armed" 2>/dev/null | sort -n | tail -n 1
}
now_ticks() { awk -v t="$(getconf CLK_TCK 2>/dev/null || echo 100)" '{ printf "%d\n", $1 * t }' "$PROC/uptime"; }   # same clock as /proc/PID/stat field 22

write_marker() {   # $1 = connection id. Durable: temp file, sync, rename, sync, read back
  { printf 'conn=%s\nboot-id=%s\narmed-ticks=%s\narmed-at=%s\n' "$1" "$(boot_id)" "$(now_ticks)" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$DIR/.armed.tmp" &&
      sync && mv -f "$DIR/.armed.tmp" "$DIR/armed" && sync && grep -qx "conn=$1" "$DIR/armed"; } ||
    { rm -f "$DIR/.armed.tmp"; disk; return 1; }
}

start_timer() {   # --no-block: never waits on boot ordering; RemainAfterElapse=no: a fired timer is not "active"
  systemctl stop "$U.timer" "$U.service" 2>/dev/null || true
  systemctl reset-failed "$U.timer" "$U.service" 2>/dev/null || true
  systemd-run --no-block --unit="$U" --on-active="$REVERT_SECONDS" \
    --timer-property=DefaultDependencies=no --timer-property=RemainAfterElapse=no \
    /bin/sh "$SELF" revert || return 1
  sleep 1
  systemctl is-active --quiet "$U.timer"
}

arm() {   # $1 = connection id. The marker is on disk BEFORE the timer and the change (D8)
  write_marker "$1" || return 1
  start_timer || return 1
}

open_input() {   # legacy INPUT/OUTPUT to ACCEPT, without ufw: SSH must not wait on a ufw that may hang in disk I/O
  for f in iptables-legacy ip6tables-legacy; do
    $f -P INPUT ACCEPT || ok=no; $f -P OUTPUT ACCEPT || ok=no
  done
}

revert() {
  ok=yes
  open_input                                          # S3: first, so a `ufw disable` stuck in disk I/O cannot keep SSH closed
  if ! timeout -k 5 120 "$UFW" disable; then
    ok=no; set_conf_disabled || true
    echo "ufw-guard: 'ufw disable' FAILED: set ENABLED=no by hand, forcing the policies" >&2
  fi
  open_input                                          # again, whatever ufw did
  p4=$(docker_fwd iptables-legacy-save); p6=$(docker_fwd ip6tables-legacy-save)   # D16: ufw disable leaves ACCEPT
  iptables-legacy -P FORWARD "$p4" || ok=no; ip6tables-legacy -P FORWARD "$p6" || ok=no
  if [ "$ok" = yes ] && rm -f "$DIR/armed" && sync; then
    echo "reverted: ufw disabled, legacy INPUT/OUTPUT ACCEPT, FORWARD v4=$p4 v6=$p6"
  else   # keep the marker: the boot guard re-arms another revert after a reboot
    echo "PARTLY reverted: policies forced open where possible (FORWARD v4=$p4 v6=$p6), ENABLED=no; ufw's chains may remain. Check: status" >&2
    return 1
  fi
}

ssh_allow_one() {   # $1 = before.rules | before6.rules, $2 = ufw | ufw6. Atomic: temp file in the same dir, sync, rename
  f=$ETC/ufw/$1; tmp=$ETC/ufw/.$1.w18
  rule="-A $2-before-input -p tcp --dport 22 -j ACCEPT"
  anchor="-A $2-before-input -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT"
  if grep -qxF -- "$rule" "$f"; then echo "$1: already present"; return 0; fi
  grep -qxF -- "$anchor" "$f" || { echo "ufw-guard: $1 has no ESTABLISHED anchor line: NOT editing" >&2; return 1; }
  { awk -v a="$anchor" -v r="$rule" '{ print } $0 == a { print "# W-18: ssh from any source (ufw-guard.sh ssh-allow)"; print r }' "$f" > "$tmp" &&
      chmod --reference="$f" "$tmp" && sync "$tmp" && mv -f "$tmp" "$f" && sync; } ||
    { rm -f "$tmp"; echo "ufw-guard: could not write $1 (disk not taking writes?): unchanged" >&2; return 1; }
  echo "$1: ssh allow written"
}

case "${1:-}" in
  enable)
    if ufw_active; then echo "ufw-guard: ufw is already active: use 'arm' before a risky edit" >&2; exit 1; fi
    record || { disk; exit 1; }
    ssh_allow_one before.rules ufw > /dev/null && ssh_allow_one before6.rules ufw6 > /dev/null ||
      { echo "ufw-guard: the SSH allow could not be written into before*.rules: NOT enabling" >&2; exit 1; }   # S4, D2
    set_conf_disabled || { disk; exit 1; }   # ENABLED=no first, so ufw reports a failed start instead of hiding it
    if ! arm "$(conn_id)"; then rm -f "$DIR/armed"; echo "ufw-guard: revert timer did not start: NOT enabling" >&2; exit 1; fi
    if timeout -k 5 120 "$UFW" --force enable && loaded_ok; then
      echo "ENABLED. ufw is disabled again in ${REVERT_SECONDS}s unless confirmed from a NEW ssh session: sudo sh $DIR/ufw-guard.sh confirm"
    else
      echo "ufw-guard: 'ufw enable' FAILED or its base rules did not load: reverting now" >&2
      revert || true; systemctl stop "$U.timer" 2>/dev/null || true; exit 1
    fi ;;
  arm)
    if ! ufw_active; then echo "ufw-guard: ufw is not active: use 'enable'" >&2; exit 1; fi
    record || { disk; exit 1; }
    if ! arm "$(conn_id)"; then rm -f "$DIR/armed"; echo "ufw-guard: revert timer did not start: do NOT make the edit" >&2; exit 1; fi
    echo "ARMED. Make the edit now; ufw is disabled in ${REVERT_SECONDS}s unless confirmed from a NEW ssh session" ;;
  confirm)
    if ! systemctl is-active --quiet "$U.timer"; then
      if ufw_active; then
        echo "ufw-guard: NO revert timer, ufw is ACTIVE: never armed, or arming failed (journalctl -b -u hub-ufw-guard). Nothing to confirm." >&2
      else
        echo "ufw-guard: NO revert timer, ufw is DISABLED: the revert already ran. Check: status" >&2
      fi
      exit 1
    fi
    ufw_active || { echo "ufw-guard: ufw is not active: not confirming; let the timer revert" >&2; exit 1; }
    loaded_ok || { echo "ufw-guard: ufw's base rules (ESTABLISHED) are missing: not confirming; let the timer revert" >&2; exit 1; }
    me=$(conn_id)
    if [ "$me" = none ]; then echo "ufw-guard: not from an SSH connection: confirm from a NEW ssh connection" >&2; exit 1; fi
    m_boot=$(sed -n 's/^boot-id=//p' "$DIR/armed" 2>/dev/null || true)
    m_ticks=$(sed -n 's/^armed-ticks=//p' "$DIR/armed" 2>/dev/null || true)
    case "$m_ticks" in ''|*[!0-9]*)
      echo "ufw-guard: the marker does not say when the change was made: not confirming; let the timer revert" >&2; exit 1 ;; esac
    if [ -z "$m_boot" ]; then echo "ufw-guard: the marker has no boot id: not confirming; let the timer revert" >&2; exit 1; fi
    if [ "$m_boot" = "$(boot_id)" ] && [ "${me#*:}" -le "$m_ticks" ]; then   # same boot: the connection must be younger than the change
      echo "ufw-guard: this SSH connection was opened before the change (the arming one, or a channel of it): open a NEW one (ssh -o ControlMaster=no -o ControlPath=none)" >&2
      exit 1
    fi
    if ce=$(conn_epoch "$me") && nc=$(newest_change) && [ -n "$nc" ] && [ "$ce" -gt "$nc" ]; then :; else   # and after the last edit
      echo "ufw-guard: this SSH connection is older than the last firewall change: open a NEW one (ssh -o ControlMaster=no -o ControlPath=none)" >&2
      exit 1
    fi
    sync
    persisted_ok || { echo "ufw-guard: persisted rules incomplete (user*.rules without COMMIT, ENABLED not yes, or default/ufw cut short): not confirming; let the timer revert" >&2; exit 1; }
    systemctl stop "$U.timer"
    if [ -e "$DIR/armed" ] && ufw_active; then   # the timer did not fire between the checks and the stop
      if rm -f "$DIR/armed" && sync; then echo "confirmed: revert timer stopped, ufw stays as it is"
      else echo "ufw-guard: marker could not be removed: the next boot will arm a revert" >&2; exit 1; fi
    else
      echo "ufw-guard: the revert fired while confirming: ufw is DISABLED. Check: status" >&2; exit 1
    fi ;;
  revert) revert ;;
  boot)   # S1: the timer first; the marker rewrite is best effort (a disk that takes no writes must not stop the revert)
    if [ -e "$DIR/armed" ]; then
      start_timer || { echo "ufw-guard: arming FAILED at boot" >&2; exit 1; }
      write_marker boot 2> /dev/null ||
        echo "ufw-guard: revert timer armed, but the marker could not be rewritten (disk not taking writes?); confirm still works: the boot id changed" >&2
    fi ;;
  bootcheck)   # D18: runs after ufw.srv at every boot
    if ! grep -q '^ENABLED=' "$CONF" 2>/dev/null; then
      echo "ufw-guard: bootcheck: ufw.conf has no ENABLED line (ufw absent or file damaged): lifting the shield" >&2
      sh "$SHIELD" lift || { echo "ufw-guard: bootcheck: shield NOT lifted: SSH only" >&2; exit 1; }; exit 0
    fi
    if ! grep -qx 'ENABLED=yes' "$CONF"; then echo "bootcheck: ufw off: lifting the shield"
      sh "$SHIELD" lift || { echo "ufw-guard: bootcheck: shield NOT lifted: SSH only" >&2; exit 1; }; exit 0; fi
    if ! loaded_ok || ! ssh_live; then   # S6: one retry first (ufw's bin/srv skips the start on its first run after a refresh)
      echo "ufw-guard: bootcheck: ufw is on but its base rules or its SSH allow did not load: retrying the load once" >&2
      ok=yes; open_input   # R1: SSH first: the retry's ufw call takes a lock file on the disk and may hang (H16); a full load sets the policies back
      timeout -k 5 120 "$UFW" --force enable > /dev/null 2>&1 || true   # already ENABLED: ufw writes no conf; loads only if nothing is loaded
    fi
    if ! loaded_ok || ! ssh_live; then
      echo "ufw-guard: bootcheck: still not loaded: taking ufw down for this boot, SHIELD KEPT: SSH only" >&2
      revert || true
      sed -i 's/^ENABLED=.*/ENABLED=yes/' "$CONF" && sync ||   # S6: not persisted: the next boot tries again, behind the shield
        echo "ufw-guard: bootcheck: could not restore ENABLED=yes: the next boot comes up with ufw off" >&2
      exit 1
    fi
    sh "$SHIELD" lift || { echo "ufw-guard: bootcheck: shield NOT lifted: SSH only" >&2; exit 1; }
    if user_short; then
      echo "ufw-guard: bootcheck: user rules NOT loaded: LAN holes closed, SSH open (repair: arm, sudo ufw reload, confirm)" >&2; exit 1
    fi
    echo "bootcheck: ok: ufw loaded with SSH allowed; shield lifted" ;;
  ssh-allow)
    ssh_allow_one before.rules ufw || exit 1
    ssh_allow_one before6.rules ufw6 || exit 1
    echo "ssh-allow: takes effect at the next ufw start (sudo ufw reload under arm, or boot)" ;;
  status)
    timeout -k 5 60 "$UFW" status verbose || true
    echo "== legacy policies"; iptables-legacy -S | grep '^-P' || true; ip6tables-legacy -S | grep '^-P' || true
    if loaded_ok; then echo "base rules: loaded"; else echo "base rules: NOT loaded"; fi
    if ssh_live; then echo "ssh allow: loaded"; else echo "ssh allow: NOT loaded"; fi
    sh "$SHIELD" status 2>/dev/null || echo "shield: unknown"
    systemctl list-timers --all --no-pager "$U.timer" 2>/dev/null || true
    if [ -e "$DIR/armed" ]; then echo "armed marker: present ($(head -n 1 "$DIR/armed"))"; else echo "armed marker: absent"; fi ;;
  *) echo "usage: $0 enable|arm|confirm|revert|boot|bootcheck|ssh-allow|status" >&2; exit 2 ;;
esac
