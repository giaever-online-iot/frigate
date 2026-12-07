#!/bin/sh
# hub-fw-shield.sh: W-18 boot shield (D18). Run as root by hub-fw-shield.service, before the network.
# Usage: sh /root/hub-fw/hub-fw-shield.sh shield|lift|status
# ONE chain per family (HUB-BOOT) and ONE jump at the top of INPUT, in the base's front end (nf_tables).
# Allows only: loopback, ESTABLISHED/RELATED, ICMPv6 (v6), DHCP/DHCPv6 replies, TCP 22 from any source.
# Never flushes INPUT, never changes a policy, never touches DOCKER*, FORWARD, nat, raw or ufw's legacy chains.
# Fix wave 1: lift fails (rc 1) while a jump is left (S2); an existing jump counts only with a whole chain (N6).
set -eu
C=HUB-BOOT
v4() { iptables -w "$@"; }
v6() { ip6tables -w "$@"; }

build() {   # $1 = v4 | v6. The jump goes in only after the chain is complete and verified.
  f=$1
  if $f -C INPUT -j "$C" 2>/dev/null && $f -S "$C" | grep -q -- '--dport 22 -j ACCEPT$' &&
    [ "$($f -S "$C" | tail -n 1)" = "-A $C -j DROP" ]; then return 0; fi   # N6: an existing jump counts only with a whole chain
  $f -N "$C" 2>/dev/null || true
  $f -F "$C"
  $f -A "$C" -i lo -j ACCEPT
  $f -A "$C" -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
  if [ "$f" = v6 ]; then
    $f -A "$C" -p ipv6-icmp -j ACCEPT
    $f -A "$C" -s fe80::/10 -p udp --sport 547 --dport 546 -j ACCEPT
  else
    $f -A "$C" -p udp --sport 67 --dport 68 -j ACCEPT
  fi
  $f -A "$C" -p tcp --dport 22 -j ACCEPT
  $f -A "$C" -j DROP
  $f -S "$C" | grep -q -- '--dport 22 -j ACCEPT$'
  [ "$($f -S "$C" | tail -n 1)" = "-A $C -j DROP" ]
  $f -C INPUT -j "$C" 2>/dev/null || $f -I INPUT 1 -j "$C"
}

lift() {
  rc=0
  for f in v4 v6; do
    while $f -D INPUT -j "$C" 2>/dev/null; do :; done
    if $f -C INPUT -j "$C" 2>/dev/null; then
      echo "hub-fw-shield: $f jump could NOT be removed: shield still up" >&2; rc=1; continue
    fi
    $f -F "$C" 2>/dev/null || true
    $f -X "$C" 2>/dev/null || true
  done
  if [ "$rc" = 0 ]; then echo "shield lifted"; fi
  return "$rc"
}

case "${1:-}" in
  shield) build v4; build v6; echo "shield up: SSH, DHCP, ICMPv6, loopback and established only" ;;
  lift)   lift ;;
  status) for f in v4 v6; do if $f -C INPUT -j "$C" 2>/dev/null; then echo "shield $f: up"; else echo "shield $f: down"; fi; done ;;
  *) echo "usage: $0 shield|lift|status" >&2; exit 2 ;;
esac
