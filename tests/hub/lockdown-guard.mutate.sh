#!/usr/bin/env bash
# lockdown-guard.mutate.sh: mutation check for lockdown-guard.test.sh (W-18). Each mutant breaks one safety decision
# of tests/hub/lockdown/ufw-guard.sh; the suite must go red on every one. Not a *.test.sh: run by hand and by reviewers.
#   bash tests/hub/lockdown-guard.mutate.sh      # exit 0 iff every mutant is killed
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT
bad=0
cp tests/hub/lockdown/ufw-guard.sh "$M/ufw-guard.sh"; GUARD="$M/ufw-guard.sh" bash tests/hub/lockdown-guard.test.sh > "$M/out" 2>&1 || { echo "BASELINE RED: the suite fails on the unmutated copy; fix it first"; exit 1; }
mutate() { # NAME PERL-SUBSTITUTION, applied to a copy named ufw-guard.sh (the suite matches 'ufw-guard\.sh revert$')
  cp tests/hub/lockdown/ufw-guard.sh "$M/ufw-guard.sh"
  perl -0pi -e "$2" "$M/ufw-guard.sh"
  if cmp -s tests/hub/lockdown/ufw-guard.sh "$M/ufw-guard.sh"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if GUARD="$M/ufw-guard.sh" bash tests/hub/lockdown-guard.test.sh > "$M/out" 2>&1; then echo "SURVIVED    - $1"; bad=1
  else echo "killed      - $1 ($(grep -c '^FAIL' "$M/out") checks red)"; fi
}
mutate "M1 the timer does not revert"        's#/bin/sh "\$SELF" revert#/bin/true#'
mutate "M2 enable before arming"             's/(    if ! arm "\$\(conn_id\)"; then rm -f "\$DIR\/armed"; echo "ufw-guard: revert timer did not start: NOT enabling")/    timeout 120 "\$UFW" --force enable || true\n$1/'
mutate "M3 confirm without the timer check"  's/    if ! systemctl is-active --quiet "\$U\.timer"; then\n/    if false; then\n/'
mutate "M4 docker_fwd inverted"              's/then echo DROP; else echo ACCEPT; fi/then echo ACCEPT; else echo DROP; fi/'
mutate "M5 confirm without base-rules check" 's/^    loaded_ok \|\| \{ echo "ufw-guard: ufw.s base rules[^\n]*\n//m'
mutate "M6 revert without ENABLED=no"        's/ok=no; set_conf_disabled \|\| true/ok=no/'
mutate "M7 marker not synced"                's/sync && mv -f "\$DIR\/\.armed\.tmp" "\$DIR\/armed" && sync && grep/mv -f "\$DIR\/.armed.tmp" "\$DIR\/armed" && grep/'
mutate "M8 confirm accepts an older connection" 's/if \[ "\$m_boot" = "\$\(boot_id\)" \] && \[ "\$\{me#\*:\}" -le "\$m_ticks" \]; then/if false; then/'
mutate "M9 confirm skips persisted_ok"       's/persisted_ok \|\| \{/true || {/'
mutate "M11 marker failure masked"           's/write_marker "\$1" \|\| return 1/write_marker "\$1" || true/'
mutate "M33 revert opens INPUT last (S3)"    's/^  open_input +# S3: first[^\n]*\n//m'
mutate "M34 enable skips ssh-allow (S4)"     's/    ssh_allow_one before\.rules ufw > \/dev\/null && ssh_allow_one before6\.rules ufw6 > \/dev\/null \|\|\n/    true ||\n/'
mutate "M37 persisted_ok skips the policies (S7)" 's/for p in INPUT OUTPUT FORWARD; do/for p in; do/'
mutate "M38 persisted_ok skips IPV6/MANAGE_BUILTINS (S7)" 's/for k in IPV6 MANAGE_BUILTINS; do/for k in; do/'
mutate "M39 confirm skips the last-edit clock check (S5)" 's/\[ "\$ce" -gt "\$nc" \]/true/'
mutate "M10 boot does not re-arm"            's/      start_timer \|\| \{ echo "ufw-guard: arming FAILED at boot"/      true || { echo "ufw-guard: arming FAILED at boot"/'
mutate "M12 ssh-allow writes in place"       's/"\$f" > "\$tmp" &&/"\$f" > "\$f" \&\&/'
mutate "M15 bootcheck lifts on a bad load"   's/(taking ufw down for this boot, SHIELD KEPT: SSH only" >&2\n)/$1      sh "\$SHIELD" lift\n/'
mutate "M29 ssh-allow writes no rule (S9)"   's/; print r \}/ }/'
mutate "M31 ssh_live always true (S9)"       's/^ssh_live\(\) \{ /ssh_live() { return 0; /m'
mutate "M32 boot: marker before timer (S1)"  's/      start_timer \|\| \{ echo "ufw-guard: arming FAILED at boot" >&2; exit 1; \}\n      write_marker boot 2> \/dev\/null \|\|/      arm boot || { echo "ufw-guard: arming FAILED at boot" >&2; exit 1; }\n      true ||/'
mutate "M35 bootcheck persists the disable (S6)" 's/sed -i \x27s\/\^ENABLED=\.\*\/ENABLED=yes\/\x27 "\$CONF" && sync \|\|/false ||/'
mutate "M36 bootcheck never retries (S6)"    's/      timeout -k 5 120 "\$UFW" --force enable > \/dev\/null 2>&1 \|\| true[^\n]*\n/      true\n/'
mutate "M40 bootcheck ignores a failed lift (S2)" 's/sh "\$SHIELD" lift \|\| \{ echo "ufw-guard: bootcheck: shield NOT lifted: SSH only" >&2; exit 1; \}/sh "\$SHIELD" lift || true/g'
mutate "M41 bootcheck ignores ssh_live (S9)"  's/if ! loaded_ok \|\| ! ssh_live; then/if ! loaded_ok; then/g'
mutate "M56 bootcheck retries before opening SSH (R1)" 's/      ok=yes; open_input   # R1:[^\n]*\n//'
exit "$bad"
