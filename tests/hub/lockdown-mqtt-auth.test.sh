#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'chmod -R u+w "$T"; rm -rf "$T"' EXIT
X=$(realpath "${MQ:-tests/hub/lockdown/mqtt-auth.sh}"); D=$T/hub
genpw() { head -c 48 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 32; }; PW=$(genpw); PW2=$(genpw); PW3=$(genpw)
rc() { cat "$T/$1.rc"; }
snap() { mkdir -p "$D/$1"; [ -e "$D/$1/nanomq_pwd.conf" ] && cp -p "$D/$1/nanomq_pwd.conf" "$T/$1.before" || : > "$T/$1.before"; }
unchanged() { local r; if [ -s "$T/$1.before" ]; then cmp -s "$T/$1.before" "$D/$1/nanomq_pwd.conf"; r=$?; else [ ! -e "$D/$1/nanomq_pwd.conf" ]; r=$?; fi
  check "$1 file unchanged" 0 "$r"; }
tty_run() { local n=$1 a=$2 b=$3; shift 3; snap "$n"
  { sleep 1; printf '%s\n' "$a"; sleep 0.3; printf '%s\n' "$b"; sleep 1; } |
    script -qec "env HUBFW_NANOMQ_DIR='$D/$n' dash '$X' $*; echo \"rc=\$?\"" /dev/null > "$T/$n.out" 2>&1
  sed -n 's/.*rc=\([0-9]*\).*/\1/p' "$T/$n.out" | tail -1 > "$T/$n.rc"; }
notty() { local n=$1; shift; snap "$n"; HUBFW_NANOMQ_DIR="$D/$n" setsid -w dash "$X" "$@" < /dev/null > "$T/$n.out" 2> "$T/$n.err"; echo $? > "$T/$n.rc"; }
lint "$X"
# A1 pwd-init writes exactly the header and one entry, mode 600, password never in the transcript
tty_run A1 "$PW" "$PW" pwd-init frigate
check "A1 rc 0" 0 "$(rc A1)"; check "A1 mode" 600 "$(stat -c %a "$D/A1/nanomq_pwd.conf")"
check "A1 content" "$(printf '# W-18 nanomq_pwd.conf: written by mqtt-auth.sh; mode 0600 root; never copy off the hub\n"frigate": "%s"' "$PW")" "$(cat "$D/A1/nanomq_pwd.conf")"
hasnt "A1 password not echoed" "$PW" "$T/A1.out"
# A11 pwd-init discards the stock pairs
mkdir -p "$D/A11"; cp tests/hub/fixtures/lockdown/nanomq_pwd.stock "$D/A11/nanomq_pwd.conf"; tty_run A11 "$PW" "$PW" pwd-init frigate
hasnt "A11 stock admin gone" '"admin"' "$D/A11/nanomq_pwd.conf"; hasnt "A11 stock client gone" '"client"' "$D/A11/nanomq_pwd.conf"
# A2 mismatch, A3 weak, A10 bad user: refused, file unchanged
tty_run A2 "$PW" "${PW}x" pwd-set ha; check "A2 mismatch rc 1" 1 "$(rc A2)"; unchanged A2
tty_run A3 short short pwd-set ha; check "A3 weak rc 1" 1 "$(rc A3)"; unchanged A3
tty_run A3b 'abcdefghij"klmnopqrstu' 'abcdefghij"klmnopqrstu' pwd-set ha; check "A3b quote rc 1" 1 "$(rc A3b)"; unchanged A3b
tty_run A10 "$PW" "$PW" pwd-set 'bad!name'; check "A10 bad user rc 2" 2 "$(rc A10)"; hasnt "A10 refused before asking for a password" 'password for' "$T/A10.out"
# A4 no terminal
notty A4 pwd-set ha; check "A4 no tty rc 2" 2 "$(rc A4)"; has "A4 says terminal" "maintainer's own terminal" "$T/A4.err"; unchanged A4
# A5 upsert: other users kept, same user replaced once
tty_run A5 "$PW" "$PW" pwd-init frigate; tty_run A5 "$PW2" "$PW2" pwd-set ha; tty_run A5 "$PW3" "$PW3" pwd-set ha
check "A5 two accounts" 2 "$(grep -c '^"' "$D/A5/nanomq_pwd.conf")"; has "A5 ha has the new password" "^\"ha\": \"$PW3\"$" "$D/A5/nanomq_pwd.conf"
# A6 pwd-set on a file with stock/weak entries refuses and names pwd-init
mkdir -p "$D/A6"; cp tests/hub/fixtures/lockdown/nanomq_pwd.stock "$D/A6/nanomq_pwd.conf"; tty_run A6 "$PW" "$PW" pwd-set ha
check "A6 rc 1" 1 "$(rc A6)"; has "A6 says pwd-init" 'pwd-init' "$T/A6.out"; unchanged A6
hasnt "A6 refused before asking for a password" 'password for' "$T/A6.out"
# A7 pwd-remove: removes exactly one; never the last account (an empty list FAILS OPEN). It needs no terminal (no password involved)
mkdir -p "$D/A7"; printf '# hdr\n"frigate": "%s"\n"ha": "%s"\n' "$PW" "$PW2" > "$D/A7/nanomq_pwd.conf"; chmod 600 "$D/A7/nanomq_pwd.conf"
notty A7 pwd-remove ha; check "A7 remove one: rc 0" 0 "$(rc A7)"; hasnt "A7 ha gone" '^"ha"' "$D/A7/nanomq_pwd.conf"; has "A7 frigate kept" '^"frigate"' "$D/A7/nanomq_pwd.conf"
notty A7 pwd-remove frigate; check "A7 last account refused: rc 1" 1 "$(rc A7)"; has "A7 says fail open" 'FAIL OPEN' "$T/A7.err"; has "A7 frigate still there" '^"frigate"' "$D/A7/nanomq_pwd.conf"
# A8 atomic: a directory that takes no writes => rc 1, unchanged, no temporary file (skipped as root)
if [ "$(id -u)" != 0 ]; then
  cp -p "$D/A7/nanomq_pwd.conf" "$T/A8.keep"; mkdir -p "$D/A8"; cp -p "$T/A8.keep" "$D/A8/nanomq_pwd.conf"; chmod 500 "$D/A8"
  tty_run A8 "$PW3" "$PW3" pwd-set ha; check "A8 rc 1" 1 "$(rc A8)"
  check "A8 unchanged" 0 "$(cmp -s "$T/A8.keep" "$D/A8/nanomq_pwd.conf"; echo $?)"; check "A8 no temp file" 0 "$(find "$D/A8" -name '.nanomq_pwd.*' | wc -l)"
fi
# A9 acl golden text (spec 7.4, probe/nodered/zwave omitted), probe inserted before the final deny; bad user rc 2
notty A9 acl --frigate fu --ha hu; check "A9 acl" "$(cat tests/hub/fixtures/lockdown/acl.golden)" "$(cat "$D/A9/nanomq_acl.conf")"
notty A9p acl --frigate fu --ha hu --probe pu; has "A9p probe rule" '^[[:space:]]\{"permit": "allow", "username": "pu", "action": "pubsub", "topics": \["probe/#"\]\}$' "$D/A9p/nanomq_acl.conf"
check "A9p deny is last rule" '	{"permit": "deny"}' "$(grep -v '^]' "$D/A9p/nanomq_acl.conf" | tail -1)"
notty A9x acl --frigate 'f u' --ha hu; check "A9x bad user: rc 2" 2 "$(rc A9x)"
# A12/A13 a signal at the first prompt ends the script (130/143), never reads the second prompt, never echoes what is typed after, file unchanged
SECRET=visibleSecret$PW
sig_run() { local n=$1 how=$2 cmd; snap "$n"
  if [ "$how" = int ]; then cmd="trap : INT; env HUBFW_NANOMQ_DIR='$D/$n' dash '$X' pwd-set ha; echo \"rc=\$?\""
  else cmd="env HUBFW_NANOMQ_DIR='$D/$n' dash '$X' pwd-set ha & p=\$!; sleep 1; kill -TERM \$p; wait \$p; echo \"rc=\$?\""; fi
  { sleep 1; if [ "$how" = int ]; then printf '\003\n'; fi; sleep 1; printf '%s\n' "$SECRET"; sleep 1; } |
    script -qec "$cmd" /dev/null > "$T/$n.out" 2>&1
  sed -n 's/.*rc=\([0-9]*\).*/\1/p' "$T/$n.out" | tail -1 > "$T/$n.rc"; }
sig_run A12 int; check "A12 INT rc 130" 130 "$(rc A12)"; hasnt "A12 secret never shown" "$SECRET" "$T/A12.out"; hasnt "A12 no second prompt" 'again' "$T/A12.out"; unchanged A12
sig_run A13 term; check "A13 TERM rc 143" 143 "$(rc A13)"; hasnt "A13 secret never shown" "$SECRET" "$T/A13.out"; hasnt "A13 no second prompt" 'again' "$T/A13.out"; unchanged A13
exit "$fail"
