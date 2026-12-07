#!/bin/sh
# hub-fw.sh: W-18 host firewall for the hub (Ubuntu Core). Run as root.
# Usage: sh /root/hub-fw/hub-fw.sh apply|confirm|off|status|on|boot
# Owns ONE chain per family (HUB-INPUT) and ONE jump at the top of INPUT.
# Never flushes INPUT, never changes a policy, never touches DOCKER*, FORWARD, nat or raw.
set -eu

# ---- settings (spec section 6) -----------------------------------------
LAN4='<LAN_CIDR_1> <LAN_CIDR_2>'   # EVERY home IPv4 network people use, space-separated (P1f)
DISC4='<LAN_CIDR_1>'   # the hub's own network only: multicast discovery is not routed (section 3.4)
LAN6='fe80::/10'       # add the LAN's IPv6 prefix if it has one: 'fe80::/10 <LAN6_CIDR>'
TCP_ANY='22 443'       # any source
TCP_LAN='8123'         # LAN only; add 18555 if Q3 = open
TCP_LAN4='8971'        # IPv4 LAN only (LAN4), never IPv6: Frigate UI (spec D19)
TCP_HOST4=''           # 'port/addr' pairs, e.g. '1883/<FRIGATE_HOST>' (interim, Q1 = 2)
DISCOVERY='yes'        # Q2: mDNS 5353 + SSDP 1900 from the LAN
REVERT_SECONDS=600
# -------------------------------------------------------------------------
DIR=${HUBFW_DIR:-/root/hub-fw}   # HUBFW_* are test overrides; sudo resets them on the hub
C=HUB-INPUT

case "$LAN4 $DISC4 $LAN6 $TCP_HOST4" in *'<'*) echo "hub-fw: fill the placeholders first" >&2; exit 2;; esac

v4() { iptables -w "$@"; }
v6() { ip6tables -w "$@"; }

build() {   # $1 = v4 | v6
  f=$1
  $f -N "$C" 2>/dev/null || true
  $f -F "$C"
  $f -A "$C" -i lo -j ACCEPT
  $f -A "$C" -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
  if [ "$f" = v6 ]; then $f -A "$C" -p ipv6-icmp -j ACCEPT; fi
  $f -A "$C" -m conntrack --ctstate INVALID -j DROP
  $f -A "$C" -i docker0 -j ACCEPT
  $f -A "$C" -i br-+ -j ACCEPT
  for p in $TCP_ANY; do $f -A "$C" -p tcp --dport "$p" -j ACCEPT; done
  if [ "$f" = v4 ]; then nets=$LAN4; disc=$DISC4; else nets=$LAN6; disc=$LAN6; fi
  for n in $nets; do
    for p in $TCP_LAN; do $f -A "$C" -s "$n" -p tcp --dport "$p" -j ACCEPT; done
  done
  if [ "$DISCOVERY" = yes ]; then
    for n in $disc; do
      $f -A "$C" -s "$n" -p udp --dport 5353 -j ACCEPT
      $f -A "$C" -s "$n" -p udp --dport 1900 -j ACCEPT
      $f -A "$C" -s "$n" -p udp --sport 1900 -j ACCEPT
    done
  fi
  if [ "$f" = v4 ]; then
    for n in $nets; do for p in $TCP_LAN4; do $f -A "$C" -s "$n" -p tcp --dport "$p" -j ACCEPT; done; done
    for n in $nets; do $f -A "$C" -s "$n" -p icmp --icmp-type echo-request -j ACCEPT; done
    $f -A "$C" -p igmp -j ACCEPT    # answer IGMP queries, or snooping switches/APs prune the hub's mDNS/SSDP groups (~260 s)
    $f -A "$C" -p udp --sport 67 --dport 68 -j ACCEPT
    for hp in $TCP_HOST4; do $f -A "$C" -s "${hp#*/}" -p tcp --dport "${hp%%/*}" -j ACCEPT; done
  else
    $f -A "$C" -s fe80::/10 -p udp --sport 547 --dport 546 -j ACCEPT
  fi
  $f -A "$C" -m limit --limit 6/min -j LOG --log-prefix "HUB-DROP "
  $f -A "$C" -j DROP
  $f -C INPUT -j "$C" 2>/dev/null || $f -I INPUT 1 -j "$C"
}

off() {
  for f in v4 v6; do
    while $f -D INPUT -j "$C" 2>/dev/null; do :; done
    $f -F "$C" 2>/dev/null || true
    $f -X "$C" 2>/dev/null || true
  done
}

arm() {   # --no-block + DefaultDependencies=no: never waits on sysinit.target (safe from an early-boot unit)
  systemctl stop hub-fw-revert.timer hub-fw-revert.service 2>/dev/null || true
  systemctl reset-failed hub-fw-revert.timer hub-fw-revert.service 2>/dev/null || true
  systemd-run --no-block --unit=hub-fw-revert --on-active="$REVERT_SECONDS" \
    --timer-property=DefaultDependencies=no --timer-property=RemainAfterElapse=no \
    /bin/sh "${HUBFW_SELF:-$DIR/hub-fw.sh}" off
}

confirm() {
  systemctl is-active --quiet hub-fw-revert.timer ||
    { echo "hub-fw: NO revert timer active: it already fired (firewall is OFF) or was never armed. Check: status" >&2; exit 1; }
  for f in v4 v6; do $f -C INPUT -j "$C" ||
    { echo "hub-fw: $f jump missing: not confirming; let the timer revert" >&2; exit 1; }; done
  systemctl stop hub-fw-revert.timer
  echo "confirmed: revert timer stopped, rules stay"
}

status() {
  for f in v4 v6; do
    echo "== $f"; $f -S INPUT | sed -n '1,3p'
    $f -L "$C" -n -v --line-numbers 2>/dev/null || echo "(no $C chain)"
  done
  systemctl list-timers --all --no-pager hub-fw-revert.timer 2>/dev/null || true
}

case "${1:-}" in
  apply)
    umask 077; mkdir -p "$DIR/backup"; ts=$(date -u +%Y%m%dT%H%M%SZ)
    iptables-save > "$DIR/backup/$ts.nft.v4"; ip6tables-save > "$DIR/backup/$ts.nft.v6"   # front end (nf_tables on the hub)
    if command -v iptables-legacy-save >/dev/null; then
      iptables-legacy-save > "$DIR/backup/$ts.legacy.v4"; ip6tables-legacy-save > "$DIR/backup/$ts.legacy.v6"
    fi
    arm || { echo "hub-fw: revert timer did not start: NOT applying" >&2; exit 1; }   # Amendment 1: a bare `arm` exited under set -e without this message
    sleep 1
    systemctl is-active --quiet hub-fw-revert.timer || { echo "hub-fw: revert timer did not start: NOT applying" >&2; exit 1; }
    build v4; build v6
    echo "APPLIED. Revert in ${REVERT_SECONDS}s unless confirmed from a NEW ssh session: sudo sh $DIR/hub-fw.sh confirm" ;;
  confirm) confirm ;;
  boot)    build v4; build v6; if [ -e "$DIR/armed" ]; then arm || echo "hub-fw: arming failed at boot" >&2; fi ;;
  on)      build v4; build v6 ;;   # no safety net: use apply
  off)     off ;;
  status)  status ;;
  *) echo "usage: $0 apply|confirm|off|status|on|boot" >&2; exit 2 ;;
esac
