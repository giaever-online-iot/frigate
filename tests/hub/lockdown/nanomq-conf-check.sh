#!/bin/sh
# nanomq-conf-check.sh: W-18 read-only lint of the hub broker's login config (spec 3.5, D9-D12, V7). Run as root.
# Usage: sh nanomq-conf-check.sh [--conf F] [--pwd F] [--acl F] [--bind ADDR]   (Q1 = 2: --bind 0.0.0.0:1883)
# Prints one line per check, "ok   - KEY" or "FAIL - KEY: why"; exit 0 iff every check is ok, 1 otherwise, 2 on usage.
# NanoMQ FAILS OPEN when the password list is empty or does not load: this checks the files before the broker is trusted.
set -u
NDIR=${HUBFW_NANOMQ_DIR:-/var/snap/nanomq/current}
CONF=$NDIR/nanomq.conf; PWDF=$NDIR/nanomq_pwd.conf; ACLF=$NDIR/nanomq_acl.conf; BIND=127.0.0.1:1883
usage() { echo "usage: $0 [--conf F] [--pwd F] [--acl F] [--bind ADDR]" >&2; exit 2; }
while [ $# -gt 0 ]; do
  [ $# -ge 2 ] || usage
  case "$1" in --conf) CONF=$2 ;; --pwd) PWDF=$2 ;; --acl) ACLF=$2 ;; --bind) BIND=$2 ;; *) usage ;; esac
  shift 2
done
bad=0
ok()   { echo "ok   - $1"; }
fail() { echo "FAIL - $1: $2"; bad=1; }
[ -r "$CONF" ] || { fail conf "$CONF not readable"; exit 1; }

# One pass over the HOCON-ish config: skip comment lines, track { } nesting, print "path.key=value" facts.
facts=$(awk '
  /^[[:space:]]*#/ { next }
  { line = $0; sub(/[[:space:]]+#.*$/, "", line) }
  line ~ /^[[:space:]]*(password|acl)[[:space:]]*=[[:space:]]*\{[[:space:]]*include[[:space:]]+"[^"]*"[[:space:]]*\}/ {
    k = line; sub(/^[[:space:]]*/, "", k); sub(/[[:space:]=].*/, "", k)
    p = line; sub(/^[^"]*"/, "", p); sub(/".*/, "", p)
    print "include." (n ? stack[n] : "") "." k "=" p; next }
  line ~ /\{[[:space:]]*$/ { b = line; sub(/[[:space:]]*=?[[:space:]]*\{[[:space:]]*$/, "", b); sub(/^[[:space:]]*/, "", b)
    n++; stack[n] = (n > 1 ? stack[n-1] "." : "") b; print "block=" stack[n]; next }
  line ~ /^[[:space:]]*\}/ { if (n) n--; next }
  line ~ /^[[:space:]]*[A-Za-z_.]+[[:space:]]*=/ { k = line; sub(/^[[:space:]]*/, "", k); v = k
    sub(/[[:space:]]*=.*/, "", k); sub(/^[^=]*=[[:space:]]*/, "", v); sub(/[[:space:]]*$/, "", v)
    print (n ? stack[n] "." : "") k "=" v }' "$CONF")
fact() { printf '%s\n' "$facts" | sed -n "s/^$1=//p" | tail -n 1; }

[ "$(fact 'auth\.allow_anonymous')" = false ] && ok allow_anonymous || fail allow_anonymous "want false, got '$(fact 'auth\.allow_anonymous')'"
[ "$(fact 'auth\.no_match')" = deny ] && ok no_match || fail no_match "want deny, got '$(fact 'auth\.no_match')'"
[ "$(fact 'auth\.deny_action')" = ignore ] && ok deny_action || fail deny_action "want ignore, got '$(fact 'auth\.deny_action')'"

pinc=$(fact 'include\.auth\.password'); ainc=$(fact 'include\.auth\.acl')
if [ "$pinc" = "$PWDF" ]; then ok password-include; else fail password-include "include is '${pinc:-none or commented out}', want $PWDF (NanoMQ FAILS OPEN without it)"; fi
if [ "$ainc" = "$ACLF" ]; then ok acl-include; else fail acl-include "include is '${ainc:-none or commented out}', want $ACLF"; fi

# password file: mode 600, at least one account, every entry "user": "password" with [A-Za-z0-9]{20,}
if [ ! -f "$PWDF" ]; then fail password-file "missing"
else
  n=$(grep -cE '^"[A-Za-z0-9_-]{1,64}": "[A-Za-z0-9]{20,}"$' "$PWDF" || true)
  other=$(grep -vE '^[[:space:]]*(#|$)' "$PWDF" | grep -cvE '^"[A-Za-z0-9_-]{1,64}": "[A-Za-z0-9]{20,}"$' || true)
  mode=$(stat -c %a "$PWDF")
  if [ "${n:-0}" -lt 1 ]; then fail password-file "no accounts (NanoMQ FAILS OPEN)"
  elif [ "${other:-0}" -gt 0 ]; then fail password-file "weak or stock entry ($other line(s))"
  elif [ "$mode" != 600 ]; then fail password-file "mode $mode, want 600"
  else ok password-file; fi
fi

# ACL file: the last rule is the deny-all; the usernames match the password file exactly
if [ ! -f "$ACLF" ]; then fail acl-file "missing"
else
  last=$(grep -vE '^[[:space:]]*(#|$|\]|rules[[:space:]]*=)' "$ACLF" | tail -n 1 | sed 's/^[[:space:]]*//; s/[[:space:]]*$//')
  if [ "$last" = '{"permit": "deny"}' ]; then ok acl-file; else fail acl-file "last rule is '$last', want {\"permit\": \"deny\"}"; fi
  au=$(grep -vE '^[[:space:]]*#' "$ACLF" | sed -n 's/.*"username": "\([^"]*\)".*/\1/p' | sort -u)
  pu=$(sed -n 's/^"\([A-Za-z0-9_-]*\)": ".*/\1/p' "$PWDF" 2>/dev/null | sort -u)
  if [ "$au" = "$pu" ]; then ok acl-users-match; else fail acl-users-match "acl users [$(echo $au)] vs password users [$(echo $pu)]"; fi
fi

[ "$(fact 'listeners\.tcp\.bind')" = "\"$BIND\"" ] && ok bind || fail bind "want \"$BIND\", got $(fact 'listeners\.tcp\.bind')"
if printf '%s\n' "$facts" | grep -qx 'block=listeners\.ws'; then fail ws-listener "listeners.ws block still active"; else ok ws-listener; fi
exit "$bad"
