#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
X=${CC:-tests/hub/lockdown/nanomq-conf-check.sh}; F=tests/hub/fixtures/lockdown
genpw() { head -c 48 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 32; }
setup() { # NAME: a broker dir with the target conf, a 2-account 0600 password file and the matching ACL
  local d=$T/$1; mkdir -p "$d"
  sed -e "s#@PWD@#$d/nanomq_pwd.conf#" -e "s#@ACL@#$d/nanomq_acl.conf#" "$F/nanomq.target.conf" > "$d/nanomq.conf"
  printf '# hdr\n"fu": "%s"\n"hu": "%s"\n' "$(genpw)" "$(genpw)" > "$d/nanomq_pwd.conf"; chmod 600 "$d/nanomq_pwd.conf"
  printf 'rules = [\n\t{"permit": "allow", "username": "fu", "action": "pubsub", "topics": ["frigate/#"]}\n\t{"permit": "allow", "username": "hu", "action": "subscribe", "topics": ["homeassistant/#", "frigate/#"]}\n\t{"permit": "deny"}\n]\n' > "$d/nanomq_acl.conf"; }
run() { local n=$1; shift; HUBFW_NANOMQ_DIR="$T/$n" dash "$X" "$@" > "$T/$n.out" 2>&1; echo $? > "$T/$n.rc"; }
rc() { cat "$T/$1.rc"; }
lint "$X"
setup C1; run C1; check "C1 target: rc 0" 0 "$(rc C1)"; check "C1 ten checks ok" 10 "$(grep -c '^ok' "$T/C1.out")"
setup C2; cp "$F/nanomq.stock.conf" "$T/C2/nanomq.conf"; run C2; check "C2 stock: rc 1" 1 "$(rc C2)"
for k in allow_anonymous no_match password-include acl-include bind ws-listener; do has "C2 stock fails $k" "^FAIL - $k:" "$T/C2.out"; done
has "C2 stock passes deny_action" '^ok   - deny_action$' "$T/C2.out"
setup C3; sed -i 's/^    password = {include/    # password = {include/' "$T/C3/nanomq.conf"; run C3
has "C3 commented password include fails" '^FAIL - password-include:' "$T/C3.out"
setup C4; sed -i "s#$T/C4/nanomq_pwd.conf#$T/C4/elsewhere.conf#" "$T/C4/nanomq.conf"; run C4; has "C4 include elsewhere fails" '^FAIL - password-include:' "$T/C4.out"
setup C5; rm "$T/C5/nanomq_pwd.conf"; run C5; has "C5 missing password file" '^FAIL - password-file: missing' "$T/C5.out"
setup C6; printf '# hdr only\n' > "$T/C6/nanomq_pwd.conf"; chmod 600 "$T/C6/nanomq_pwd.conf"; run C6
has "C6 empty list: FAILS OPEN" '^FAIL - password-file: no accounts \(NanoMQ FAILS OPEN\)' "$T/C6.out"
setup C7; chmod 644 "$T/C7/nanomq_pwd.conf"; run C7; has "C7 mode 644" '^FAIL - password-file: mode 644, want 600' "$T/C7.out"
setup C8; cat "$F/nanomq_pwd.stock" >> "$T/C8/nanomq_pwd.conf"; run C8; has "C8 stock entry" '^FAIL - password-file: weak or stock entry' "$T/C8.out"
setup C9; sed -i '/"permit": "deny"/d' "$T/C9/nanomq_acl.conf"; run C9; has "C9 no final deny" '^FAIL - acl-file:' "$T/C9.out"
setup C10; sed -i 's/"username": "hu"/"username": "zz"/' "$T/C10/nanomq_acl.conf"; run C10; has "C10 users differ" '^FAIL - acl-users-match:' "$T/C10.out"
setup C11; printf 'listeners.ws {\n    bind = "0.0.0.0:8083/mqtt"\n}\n' >> "$T/C11/nanomq.conf"; run C11; has "C11 ws on" '^FAIL - ws-listener:' "$T/C11.out"
setup C12; sed -i 's/127.0.0.1:1883/0.0.0.0:1883/' "$T/C12/nanomq.conf"; run C12; has "C12 bind any without --bind" '^FAIL - bind:' "$T/C12.out"
run C12 --bind 0.0.0.0:1883; check "C12 bind any with --bind (Q1 = 2): rc 0" 0 "$(rc C12)"
setup C13; sed -i 's/allow_anonymous = false/allow_anonymous = true/' "$T/C13/nanomq.conf"; run C13; has "C13 anonymous on" '^FAIL - allow_anonymous:' "$T/C13.out"
run C13 --frob x; check "C13 unknown option: rc 2" 2 "$(rc C13)"
hasnt "no password ever printed" '[A-Za-z0-9]{32}' "$T/C1.out"
exit "$fail"
