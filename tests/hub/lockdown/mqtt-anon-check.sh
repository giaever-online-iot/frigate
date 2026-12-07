#!/bin/sh
# mqtt-anon-check.sh: W-18 end-to-end check that the hub broker refuses anonymous and wrong-password clients
# (spec V7/V8; NanoMQ FAILS OPEN when its password list is empty or does not load, spec 3.5). Run as root, by the
# maintainer only, at their own terminal: it reads USER's password from /dev/tty and never prints it.
# Usage: sh mqtt-anon-check.sh --user USER --topic TOPIC [--host 127.0.0.1] [--port 1883]
# Exit: 0 PASS; 1 FAIL-OPEN (something unauthenticated got through); 2 INCONCLUSIVE (no positive control) or usage.
set -u
CLI=${HUBFW_MQTT_CLI:-nanomq.cli}; SETTLE=${HUBFW_SETTLE:-2}
H=127.0.0.1; P=1883; USR=""; TOPIC=""
usage() { echo "usage: $0 --user USER --topic TOPIC [--host H] [--port P]" >&2; exit 2; }
while [ $# -gt 0 ]; do
  [ $# -ge 2 ] || usage
  case "$1" in --user) USR=$2 ;; --topic) TOPIC=$2 ;; --host) H=$2 ;; --port) P=$2 ;; *) usage ;; esac
  shift 2
done
case "$USR" in ''|*[!A-Za-z0-9_-]*) usage ;; esac
case "$TOPIC" in ''|*[!A-Za-z0-9/_-]*) usage ;; esac          # a plain topic: no wildcards
( true < /dev/tty ) 2>/dev/null ||   # a subshell: in dash a failed redirection on `:` exits the script
    { echo "mqtt-anon-check: needs the maintainer's own terminal (the password is typed, never piped)" >&2; exit 2; }
set +x
a=""; b=""; tmp=""   # set before the trap: the cleanup runs on EXIT only; INT/TERM exit (a handler that returns would let the script read the next line with echo on)
trap 'stty echo < /dev/tty 2>/dev/null; [ -z "$a" ] || kill "$a" 2>/dev/null; [ -z "$b" ] || kill "$b" 2>/dev/null; [ -z "$tmp" ] || rm -rf "$tmp"' EXIT
trap 'exit 130' INT; trap 'exit 143' TERM
stty -echo < /dev/tty || { echo "mqtt-anon-check: could not turn echo off: nothing read" >&2; exit 2; }
printf 'password for %s: ' "$USR" > /dev/tty
IFS= read -r pw < /dev/tty || { echo "mqtt-anon-check: no password read (EOF at the prompt): nothing published" >&2; exit 2; }
stty echo < /dev/tty; printf '\n' > /dev/tty
nonce=$(od -An -N6 -tx1 /dev/urandom | tr -d ' \n')
tmp=$(mktemp -d) || exit 2
timeout 15 "$CLI" sub -h "$H" -p "$P" -u "$USR" -P "$pw" -t "$TOPIC" > "$tmp/auth.sub" 2>&1 & a=$!   # the positive control
timeout 15 "$CLI" sub -h "$H" -p "$P" -t "$TOPIC" > "$tmp/anon.sub" 2>&1 & b=$!                      # an anonymous reader
sleep "$SETTLE"
timeout 5 "$CLI" pub -h "$H" -p "$P" -t "$TOPIC" -m "w18-anon-$nonce" > /dev/null 2>&1 || true
timeout 5 "$CLI" pub -h "$H" -p "$P" -u "$USR" -P "w18wrong$nonce" -t "$TOPIC" -m "w18-wrongpw-$nonce" > /dev/null 2>&1 || true
timeout 5 "$CLI" pub -h "$H" -p "$P" -u "$USR" -P "$pw" -t "$TOPIC" -m "w18-auth-$nonce" > /dev/null 2>&1 || true
sleep "$SETTLE"
kill "$a" "$b" 2>/dev/null; wait "$a" "$b" 2>/dev/null
if grep -q "w18-anon-$nonce" "$tmp/auth.sub" "$tmp/anon.sub"; then echo "FAIL-OPEN: an anonymous publish arrived"; exit 1; fi
if grep -q "w18-wrongpw-$nonce" "$tmp/auth.sub" "$tmp/anon.sub"; then echo "FAIL-OPEN: a wrong-password publish arrived"; exit 1; fi
if grep -q "w18-auth-$nonce" "$tmp/anon.sub"; then echo "FAIL-OPEN: an anonymous subscriber received"; exit 1; fi
if ! grep -q "w18-auth-$nonce" "$tmp/auth.sub"; then
  echo "INCONCLUSIVE: the logged-in control message did not arrive (broker down, wrong password or ACL?)"; exit 2
fi
echo "PASS: anonymous and wrong-password clients refused; the logged-in control arrived"
