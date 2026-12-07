#!/bin/sh
# mqtt-auth.sh: W-18 writes the hub broker's password and ACL files (spec 7.4, D9, D10, D12). Run as root.
# Usage: sh mqtt-auth.sh pwd-init USER | pwd-set USER | pwd-remove USER
#        sh mqtt-auth.sh acl --frigate U --ha U [--probe U] [--nodered U] [--zwave U]
# pwd-init/pwd-set read the password twice from /dev/tty with echo off, never print it, and refuse without a terminal:
# the maintainer runs them at their own terminal only, never from a card or through the orchestrator's master.
# Every write is atomic (temp file in the same dir, 0600, sync, rename). The broker FAILS OPEN on an empty or
# unloadable list (spec 3.5), so an empty list, a weak or stock entry, or a half-written file is never written.
# Exit: 0 ok; 1 refused or failed (the file is unchanged); 2 usage or no terminal.
set -u
umask 077
NDIR=${HUBFW_NANOMQ_DIR:-/var/snap/nanomq/current}; PWDF=$NDIR/nanomq_pwd.conf; ACLF=$NDIR/nanomq_acl.conf
HDR='# W-18 nanomq_pwd.conf: written by mqtt-auth.sh; mode 0600 root; never copy off the hub'
ENTRY='^"[A-Za-z0-9_-]{1,64}": "[A-Za-z0-9]{20,}"$'
usage() { echo "usage: $0 pwd-init USER | pwd-set USER | pwd-remove USER | acl --frigate U --ha U [--probe U] [--nodered U] [--zwave U]" >&2; exit 2; }
user_ok() { case "$1" in ''|*[!A-Za-z0-9_-]*) return 1 ;; esac; [ "${#1}" -le 64 ]; }

write_atomic() {   # $1 = target; the content on stdin
  tmp=$(mktemp "$NDIR/.${1##*/}.XXXXXX") || return 1
  { cat > "$tmp" && chmod 600 "$tmp" && sync "$tmp" && mv -f "$tmp" "$1" && sync "$NDIR"; } || { rm -f "$tmp"; return 1; }
}

entries() { grep -vE '^[[:space:]]*(#|$)' "$PWDF" 2>/dev/null || true; }   # the non-comment lines of the current file

readpw() {   # $1 = user; sets pw, or exits
  ( true < /dev/tty ) 2>/dev/null ||   # a subshell: in dash a failed redirection on `:` exits the script
    { echo "mqtt-auth: needs the maintainer's own terminal (passwords are typed, never piped)" >&2; exit 2; }
  trap 'stty echo < /dev/tty 2>/dev/null' EXIT; trap 'exit 130' INT; trap 'exit 143' TERM
  stty -echo < /dev/tty || { echo "mqtt-auth: could not turn echo off: nothing read" >&2; exit 1; }
  printf 'password for %s: ' "$1" > /dev/tty; IFS= read -r p1 < /dev/tty
  printf '\nagain: ' > /dev/tty; IFS= read -r p2 < /dev/tty
  stty echo < /dev/tty; printf '\n' > /dev/tty
  [ "$p1" = "$p2" ] || { echo "mqtt-auth: the two passwords differ: nothing written" >&2; exit 1; }
  printf '%s\n' "$p1" | grep -Eq '^[A-Za-z0-9]{20,}$' ||
    { echo "mqtt-auth: the password must be 20 or more of A-Z a-z 0-9 (D12): nothing written" >&2; exit 1; }
  pw=$p1
}

put_pwd() {   # the full new list on stdin (entries only); validates it, then writes the header and the entries
  new=$(cat)
  n=$(printf '%s\n' "$new" | grep -c . || true)
  [ "$n" -ge 1 ] || { echo "mqtt-auth: that would leave NO account, and NanoMQ would FAIL OPEN on an empty list: refused" >&2; exit 1; }
  if printf '%s\n' "$new" | grep -vqE "$ENTRY"; then echo "mqtt-auth: a weak or stock entry would remain: start over with pwd-init" >&2; exit 1; fi
  { printf '%s\n' "$HDR"; printf '%s\n' "$new"; } | write_atomic "$PWDF" ||
    { echo "mqtt-auth: could not write $PWDF (disk not taking writes?): unchanged" >&2; exit 1; }
  echo "written: $PWDF ($n account(s))"
}

cmd=${1:-}; [ $# -ge 1 ] && shift
case "$cmd" in
  pwd-init)
    [ $# -eq 1 ] && user_ok "$1" || usage
    readpw "$1"; printf '"%s": "%s"\n' "$1" "$pw" | put_pwd ;;
  pwd-set)
    [ $# -eq 1 ] && user_ok "$1" || usage
    if entries | grep -vqE "$ENTRY"; then
      echo "mqtt-auth: $PWDF holds a weak or stock entry: start over with pwd-init (it discards the stock pairs)" >&2; exit 1
    fi
    readpw "$1"
    { entries | grep -v "^\"$1\": "; printf '"%s": "%s"\n' "$1" "$pw"; } | put_pwd ;;
  pwd-remove)
    [ $# -eq 1 ] && user_ok "$1" || usage
    entries | grep -q "^\"$1\": " || { echo "mqtt-auth: no account $1" >&2; exit 1; }
    entries | grep -v "^\"$1\": " | put_pwd ;;
  acl)
    fu=""; hu=""; pu=""; nu=""; zu=""
    while [ $# -gt 0 ]; do
      [ $# -ge 2 ] && user_ok "$2" || usage
      case "$1" in --frigate) fu=$2 ;; --ha) hu=$2 ;; --probe) pu=$2 ;; --nodered) nu=$2 ;; --zwave) zu=$2 ;; *) usage ;; esac
      shift 2
    done
    [ -n "$fu" ] && [ -n "$hu" ] || usage
    {
      echo 'rules = ['
      printf '\t{"permit": "allow", "username": "%s", "action": "pubsub", "topics": ["frigate/#"]}\n' "$fu"
      printf '\t{"permit": "allow", "username": "%s", "action": "subscribe", "topics": ["homeassistant/#", "frigate/#"]}\n' "$hu"
      printf '\t{"permit": "allow", "username": "%s", "action": "publish", "topics": ["homeassistant/#", "frigate/profile/set", "frigate/+/set", "frigate/+/+/set", "frigate/+/ptz"]}\n' "$hu"
      if [ -n "$nu" ]; then printf '\t{"permit": "allow", "username": "%s", "action": "pubsub", "topics": ["node-red/#"]}\n' "$nu"; fi
      if [ -n "$zu" ]; then printf '\t{"permit": "allow", "username": "%s", "action": "pubsub", "topics": ["zwave/#", "homeassistant/#"]}\n' "$zu"; fi
      if [ -n "$pu" ]; then printf '\t{"permit": "allow", "username": "%s", "action": "pubsub", "topics": ["probe/#"]}\n' "$pu"; fi
      printf '\t{"permit": "deny"}\n'
      echo ']'
    } | write_atomic "$ACLF" || { echo "mqtt-auth: could not write $ACLF: unchanged" >&2; exit 1; }
    echo "written: $ACLF" ;;
  *) usage ;;
esac
