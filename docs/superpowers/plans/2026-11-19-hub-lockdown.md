# W-18 Hub Lockdown Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build, as offline-tested repo files, everything the maintainer needs to lock down the hub. That is: the ufw lock-out guard with its boot units, a boot shield, the fallback firewall script, the NanoMQ password/ACL generator, the config checker and the anonymous-refused check, the inventory sampler and the health gate. Then write the operator runbook that applies them, step by step, each step labelled LAPTOP or HUB.

**Architecture:** Every hub artifact is a small POSIX `sh` script or a systemd unit under `tests/hub/lockdown/`, next to the existing hub tools (`tests/hub/ssh-exec.sh` and the others). Each one gets a hermetic `tests/hub/lockdown-*.test.sh` suite that runs it under `dash` against PATH stubs and a fake filesystem root, plus a `*.mutate.sh` that breaks each safety decision and must turn the suite red. No worker touches the hub. The runbook (`docs/w18-hub-lockdown-runbook.md`) is the only bridge to the hub, and every HUB step in it needs the maintainer's direct go.

**Tech Stack:** POSIX sh (dash, as on Ubuntu Core), systemd units, the ufw snap rev 658 (legacy iptables 1.6.0), the base's `iptables` (nf_tables front end), NanoMQ 0.23.1 (`nanomq.cli`), bash for the test suites, shellcheck 0.9, util-linux `script`/`setsid` for the terminal tests.

**Spec:** `docs/superpowers/specs/2026-11-13-hub-lockdown-design.md`. That is revision 2 (approved by the maintainer on 2026-11-19, commit `81e4203`) **plus Amendment 1** (2026-11-19), **its fix wave 1** (S1–S7, N6, N7, N9 of the independent review) **and fix wave 2** (R1: `bootcheck` opens SSH before its retry; same commit as this plan revision): D2 amended, D8 amended, new D18, §3.7 (5), §7.6 corrected, new §7.8, H16, R19, and P1i/U1–U4/U6/V6/RB-U. Read §3.5, §3.7, D2, D8, D9–D12, D16–D18, §7 and §8 before any task. Section numbers below refer to it. §7.6 and §7.8 are the code: tasks copy them verbatim and test them.

## Global Constraints

- **No worker touches the hub.** No SSH, no key file, no camera, no hub command, not even a read-only one (spec D14 and the project rule). Every HUB step lives only in the runbook. It needs the maintainer's direct go, and it is run by the orchestrator through the shared SSH master (`tests/hub/ssh-exec.sh`) or by the maintainer from a card.
- **Public repo hygiene.** No real address, hostname, credential, camera detail, or the maintainer's name or pronouns in any file or commit message. Write "the maintainer". Placeholders are the spec's (`<HUB_SSH>`, `<LAN_CIDR_1>`, `<LAN_CIDR_2>`, `<FRIGATE_HOST>`, `<MQTT_USER_*>`). Test fixtures use only documentation ranges: `192.0.2.0/24`, `198.51.100.0/24`, `2001:db8::/32` and `fe80::/10`.
- **Passwords are typed by the maintainer only.** They never appear in the repo, the plan, a log, a test transcript or a chat. A script that handles a password reads it from the controlling terminal with echo off, never prints it, and refuses to run without a terminal, so it cannot run through the orchestrator's master.
- **Maintainer-only steps never run from a Chim card or a `!` command** (fix wave 1, S11). Both print into an agent's transcript. That covers every step that types or prints a secret (password generator, `pwd-init`/`pwd-set`, `mqtt-anon-check.sh`, recovery keys) and every editor step. They run only in the maintainer's own terminal, `ssh -t -o ControlMaster=no -o ControlPath=none <HUB_SSH>`, and never through the orchestrator's master.
- **Hub scripts are POSIX sh.** They run with `sh` (dash) as root from `/root/hub-fw/`. Every one passes `sh -n` and `shellcheck --severity=warning -s sh`. Tests are bash, in the style of `tests/hub/ssh-exec.test.sh` (`check`/`has`/`hasnt`, `ok   -`/`FAIL -` lines, exit 1 on any FAIL).
- **Never** `iptables-restore` a saved table, in either backend. Never touch `DOCKER*`, `nat`, `mangle` or `raw`. Never `ufw-init flush-all`. Never a bare `sudo ufw disable` to back out (spec D3, D8, R17).
- **Revert window: `REVERT_SECONDS=600`.** Revert unit `hub-ufw-revert` (fallback: `hub-fw-revert`). Marker: `/root/hub-fw/armed`.
- **Hub paths:** `/root/hub-fw/` (scripts, marker, backups), `/etc/systemd/system/` (units), `/var/snap/ufw/current/etc/` (ufw config), `/var/snap/nanomq/current/` (broker config), `/snap/bin/ufw`.
- **Test overrides** come only from environment variables named `HUBFW_*`. On the hub, `sudo` resets the environment, so the defaults always apply there. Overrides never change what a script does, only where it looks.
- **Heavy runs** (the full sweep, all mutants) go under `flock -w 3600 /tmp/claude-1000/chim-suites.lock`.
- **Every code block in Tasks 1–9 is the code the plan session ran** (fix wave 1, S10): suites, stubs, fixtures, scripts and mutation scripts. The counts in each Step 4/5 are what that run printed. Every mutation script runs a baseline first: the unmutated copy must pass, so a broken harness cannot "kill" a mutant (the plan session caught two such bugs this way).
- **Do not push.** Before any push, commit `7cab51a` on the spec branch must be reworded, because its message contains a name. That is the controller's call, and no task rewrites history.

## Plan decisions (each one has a reason)

These are implementation choices inside the spec. The first version of this plan (`3c9d655`) also carried four design changes, PD2–PD5. The controller ruled that they change approved spec text, so they now live in the spec as **Amendment 1**, and the plan cites them there:
- *was PD2* → **spec D2 (amended)**, the SSH allow also in `before*.rules`;
- *was PD3* → **spec D18**, the boot shield and boot check, which close R15;
- *was PD4 and PD5* → **spec D8 (amended) and §7.6**, durable, checked state writes and the enforced fresh connection.

The numbering of the rest is kept, so earlier reports still match.

- **PD1. Files live in `tests/hub/lockdown/`, tests in `tests/hub/lockdown-*.test.sh`.** *Reason:* the existing hub tools live in `tests/hub/`. CI's `lint-test.yml` already runs `tests/*/*.test.sh`, so the suites run in CI without a workflow change. CI's shellcheck covers only `tests/*.sh`, so each suite shellchecks its own scripts.
- **PD6. The password file is written by `mqtt-auth.sh` from the terminal**, not in an editor. The write is atomic and mode 0600. The script refuses an empty account list, a weak or stock entry, and a missing terminal. *Reason:* NanoMQ fails open on an empty or unloadable list (spec §3.5), and a half-written file is exactly that. The editor path also left swap files (spec B2).
- **PD7. The anonymous-refused check is a script, `mqtt-anon-check.sh`.**
  - It reads the control account's password from the terminal, puts a nonce in each message, and needs a positive control.
  - Exit codes: 0 = PASS, 1 = FAIL-OPEN, 2 = INCONCLUSIVE, never PASS without the control.
  - *Reason:* spec V7 after B6 would type the HA password on the command line (shell history). Residual risk: the password is in `nanomq.cli`'s argv for at most 15 s on a root-only device. `nanomq_cli` 0.23.1 has no password-file option (verified in its public `client.c`: `-u/--user`, `-P/--password`).
- **PD8. A read-only health gate (`hub-health.sh`) runs before every HUB change. Its STOP verdict is the runbook's stop rule.** *Reason:* the new fact. Five unclean restarts in six days, `Undervoltage detected` (18 Nov 19:50 UTC, 17 Nov 17:12 UTC), and the disk not taking writes for about 2 h 40 min after the 18 Nov event. A change window with a reboot or a dead disk in it is the one state the guard cannot fully cover.
- **PD9. The inventory sampler goes through `tests/hub/ssh-exec.sh`** (the existing master only, never a new connection). A summary refuses to report peers when coverage is under 95 %, and `--redact` hides addresses for posting. *Reason:* D14, and the spec's own warning that an empty sample is not "no peers". The hub's reboots now make gaps likely.
- **PD10. The fallback (`hub-fw.sh`, spec §7.2/§7.3) is built and tested now.** *Reason:* P1h, the check that can force the fallback, is still open (spec H15 table). If it forces the fallback, the fallback is then needed at once, mid-runbook.

## Review Focus

1. **Power loss between `arm` and `confirm`.** Expected: after the reboot, the marker is there and the boot guard re-arms the revert (D8). Tests: Task 1 H2 (marker synced before `systemd-run`) and Task 2 H13 (reboot simulation).
2. **A truncated `user.rules` at boot.** Expected: SSH is still reachable (D2, D18). Tests: Task 2 H17/H18 (SSH allow in `before.rules`, written atomically) and B3/B6 (boot check with the SSH allow missing, or the user rules not loaded), plus Task 1 H10 (`confirm` refuses truncated files).
3. **`confirm` typed in the arming session or in a multiplexed one.** Expected: refused (D8). Test: Task 1 H4/H4b.
4. **A NanoMQ password list that is empty, stock or not loaded.** Expected: never written; caught by the checker; caught end-to-end. Tests: Task 5 A7/A6, Task 6 C-empty/C-commented, Task 7 K2.
5. **Inventory coverage gaps from a dead master or a hub reboot.** Expected: the summary says INVALID, never "no peers". Test: Task 8 Y2.

---

## File structure

| File | Responsibility | Task |
|---|---|---|
| `tests/hub/lockdown-lib.sh` | shared test helpers (`check`, `has`, `hasnt`, `before`, `lint`, `proc`) | 1 |
| `tests/hub/fixtures/lockdown-stub/{bin,mqtt,exec,ssh}/*` | stubs. `bin/`: `xt` (iptables emulator, symlinked as `iptables`, `ip6tables`, `iptables-legacy`, `ip6tables-legacy` and the four `*-save`), `ufw`, `systemctl`, `systemd-run`, `sync`, `sleep`, `hub-fw-shield.sh`, `journalctl`, `findmnt`. `mqtt/nanomq.cli` (fake broker), `exec/ssh-exec.sh` and `ssh/ssh`, each in its own directory, away from `bin/`'s fake `sleep` | 1, 7, 8, 9 |
| `tests/hub/fixtures/lockdown/` | minimal `before.rules`/`before6.rules` anchors, nanomq conf/pwd/acl fixtures, `ss` output fixtures | 1, 6, 8 |
| `tests/hub/lockdown/ufw-guard.sh` | lock-out net for ufw: `enable`, `arm`, `confirm`, `revert`, `boot`, `bootcheck`, `ssh-allow`, `status` | 1, 2, 3 |
| `tests/hub/lockdown/hub-ufw-guard.service` | boot guard: re-arm the revert if the marker exists (spec §7.7) | 2 |
| `tests/hub/lockdown/hub-fw-shield.sh` | boot shield: `shield`, `lift`, `status` (nf_tables front end, chain `HUB-BOOT`) | 3 |
| `tests/hub/lockdown/hub-fw-shield.service`, `hub-fw-lift.service` | shield before network; boot check after `ufw.srv` | 3 |
| `tests/hub/lockdown/hub-fw.sh`, `hub-firewall.service` | fallback firewall (spec §7.2, §7.3) | 4 |
| `tests/hub/lockdown/mqtt-auth.sh` | `pwd-init`, `pwd-set`, `pwd-remove`, `acl` | 5 |
| `tests/hub/lockdown/nanomq-conf-check.sh` | lints the broker config and files: fail-open conditions, bind, ws | 6 |
| `tests/hub/lockdown/mqtt-anon-check.sh` | end-to-end: anonymous and wrong-password refused, positive control | 7 |
| `tests/hub/lockdown/hub-port-sample.sh`, `hub-port-summary.sh` | inventory sampling through the master; validity-gated summary | 8 |
| `tests/hub/lockdown/hub-health.sh` | read-only power/disk/boot health gate | 9 |
| `tests/hub/lockdown/ssh-fresh-check.sh` | laptop: proves a fresh, non-multiplexed SSH login works | 9 |
| `tests/hub/lockdown-*.test.sh`, `tests/hub/lockdown-*.mutate.sh` | one suite and one mutation script per artifact group | each |
| `docs/w18-hub-lockdown-runbook.md` | the operator runbook, LAPTOP/HUB labelled, with stop rule and rollbacks | 10 |
| `tests/hub/lockdown-runbook.test.sh` | lints the runbook (labels, rollback/SSH-check lines, paths exist, hygiene) | 10 |

---

### Task 0: Build worktree

**Files:** none (git only).

- [ ] **Step 1: Create the build worktree from `origin/main` and bring in the spec branch**

```bash
cd "$(git rev-parse --show-toplevel)"     # the main checkout of this repo
git fetch origin
git worktree add ../frigate-wt-w18-build -b feat/w18-hub-lockdown origin/main
cd ../frigate-wt-w18-build
git merge --no-ff spec/hub-broker-lockdown -m "merge: W-18 spec and plan into the build branch"
```
Expected: the merge is clean (the spec branch adds only `docs/superpowers/specs/…` and `docs/superpowers/plans/…`). `ls tests/hub/ssh-exec.sh` prints the path. There is no database, so no test database is needed.

- [ ] **Step 2: Baseline**

Run: `for t in tests/hub/*.test.sh; do bash "$t" > /dev/null || echo "RED $t"; done`
Expected: no `RED` lines. Any red line already on `origin/main` is recorded in the report, not fixed here.

---

### Task 1: Lock-out guard core (spec §7.6 without its boot-time branches; D2, D8 as amended)

**Files:**
- Create: `tests/hub/lockdown-lib.sh`, `tests/hub/fixtures/lockdown-stub/bin/{xt,ufw,systemctl,systemd-run,sync,sleep,hub-fw-shield.sh}`, and the symlinks `iptables`, `ip6tables`, `iptables-legacy`, `ip6tables-legacy`, `iptables-save`, `ip6tables-save`, `iptables-legacy-save` and `ip6tables-legacy-save`, all pointing to `xt`
- Create: `tests/hub/fixtures/lockdown/before.rules`, `tests/hub/fixtures/lockdown/before6.rules`
- Create: `tests/hub/lockdown/ufw-guard.sh`
- Test: `tests/hub/lockdown-guard.test.sh`, `tests/hub/lockdown-guard.mutate.sh`

**Interfaces:**
- Produces: `ufw-guard.sh enable|arm|confirm|revert|status`. This is spec §7.6 **minus** the `boot`, `bootcheck` and `ssh-allow` case branches and the helper only `bootcheck` uses (`user_short`); Task 2 adds them. `ssh_live` stays, because `status` uses it (N1). `ssh_allow_one` stays, because `enable` uses it (S4).
- Env overrides (tests only; sudo resets them on the hub): `HUBFW_DIR`, `HUBFW_UFW`, `HUBFW_UFW_ETC`, `HUBFW_SELF`, `HUBFW_SHIELD`, `HUBFW_PROC`, `HUBFW_PID`.
- Produces (test infrastructure): the stubs below. Every stub appends `<name> <args>` to `$ST/calls`. Their header comments are their interface.

- [ ] **Step 1: Write the test library, the stubs, the fixtures and the failing suite (the code below is the code the plan session ran)**

`tests/hub/lockdown-lib.sh`:
```bash
fail=0
check()  { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
has()    { grep -qE -- "$2" "$3"; check "$1" 0 $?; }
hasnt()  { grep -qE -- "$2" "$3"; check "$1" 1 $?; }
before() { local a b; a=$(grep -nE -- "$3" "$2" | head -1 | cut -d: -f1); b=$(grep -nE -- "$4" "$2" | head -1 | cut -d: -f1)
           if [ -n "$a" ] && [ -n "$b" ] && [ "$a" -lt "$b" ]; then check "$1" ok ok; else check "$1" "A<B" "A=${a:-none} B=${b:-none}"; fi; }
lint()   { sh -n "$1"; check "sh -n $1" 0 $?
           if command -v shellcheck >/dev/null; then shellcheck --severity=warning -s sh "$1"; check "shellcheck $1" 0 $?; fi; }
proc()   { mkdir -p "$1/$2"; printf '%s (%s) S %s 0 0 0 -1 0 0 0 0 0 0 0 0 0 20 0 1 0 %s 0 0\n' "$2" "$4" "$3" "$5" > "$1/$2/stat"; }  # ROOT PID PPID COMM START
live_ok() { # NAME RULEFILE CHAIN: if INPUT jumps to CHAIN, CHAIN never drops before it accepts tcp/22 (Tasks 3 and 4).
  # A live chain with no final DROP yet (a rebuild cut short) only falls through to INPUT: fail-open, SSH reachable, fine.
  grep -qx -- "-A INPUT -j $3" "$2" || return 0
  local v; v=$(awk -v c="$3" '$1=="-A" && $2==c && /--dport 22 -j ACCEPT$/{s=1} $0=="-A " c " -j DROP"{print (s ? "ok" : "DROP-WITHOUT-SSH"); exit}' "$2")
  check "$1: live jump to $3 in ${2##*/} never drops before SSH" ok "${v:-ok}"; }
```

`tests/hub/fixtures/lockdown-stub/bin/xt`:
```bash
#!/usr/bin/env bash
# Fake iptables/ip6tables (+ -legacy, + *-save) for tests/hub/lockdown-*.test.sh. One rules file per view and family:
#   $ST/xt.<nft|legacy>.<4|6>  lines "-P CHAIN POLICY", "-N CHAIN", "-A CHAIN ARGS..." (args exactly as passed, -w dropped)
#   $ST/xt.fail-after N        the (N+1)th mutating call (-N -F -X -A -I -D -P) and every later one exit 1 without effect
#   $ST/calls                  one line per call: "<name> <args as passed>"
set -u
n=$(basename "$0"); echo "$n $*" >> "$ST/calls"
case $n in *legacy*) v=legacy ;; *) v=nft ;; esac
case $n in ip6*) fam=6 ;; *) fam=4 ;; esac
F="$ST/xt.$v.$fam"; touch "$F"
if [[ $n == *-save ]]; then
  echo '*filter'; awk '$1=="-P"{print ":" $2 " " $3 " [0:0]"} $1=="-N"{print ":" $2 " - [0:0]"}' "$F"; grep '^-A ' "$F"; echo COMMIT; exit 0
fi
a=(); for x in "$@"; do [ "$x" = -w ] || a+=("$x"); done; set -- "${a[@]}"
op=${1:-}; ch=${2:-}; shift 2 2>/dev/null || shift $#; rest="$*"
builtin() { [[ $1 =~ ^(INPUT|OUTPUT|FORWARD)$ ]]; }
exists()  { builtin "$1" || grep -qx -- "-N $1" "$F"; }
mut() { local c; c=$(( $(cat "$ST/xt.count" 2>/dev/null || echo 0) + 1 )); echo "$c" > "$ST/xt.count"
  if [ -f "$ST/xt.fail-after" ] && [ "$c" -gt "$(cat "$ST/xt.fail-after")" ]; then echo "xt: injected failure" >&2; exit 1; fi; }
put() { cat > "$F.t" && mv "$F.t" "$F"; }
case $op in
  -S) if [ -z "$ch" ]; then cat "$F"; else exists "$ch" || exit 1; grep -x -- "-N $ch" "$F"; grep -- "^-A $ch " "$F"; fi ;;
  -C) grep -qxF -- "-A $ch $rest" "$F" ;;
  -N) mut; exists "$ch" && { echo "xt: chain exists" >&2; exit 1; }; echo "-N $ch" >> "$F" ;;
  -F) mut; exists "$ch" || exit 1; grep -v -- "^-A $ch " "$F" | put ;;
  -X) mut; grep -qx -- "-N $ch" "$F" || exit 1; grep -q -- "-j $ch\$" "$F" && { echo "xt: chain in use" >&2; exit 1; }; grep -vx -- "-N $ch" "$F" | put ;;
  -A) mut; exists "$ch" || exit 1; echo "-A $ch $rest" >> "$F" ;;
  -I) mut; exists "$ch" || exit 1; r=${rest#1 }; { echo "-A $ch $r"; cat "$F"; } | put ;;
  -D) mut; l=$(grep -nxF -- "-A $ch $rest" "$F" | head -1 | cut -d: -f1); [ -n "$l" ] || exit 1; sed "${l}d" "$F" | put ;;
  -P) mut; builtin "$ch" || exit 1; { grep -v -- "^-P $ch " "$F"; echo "-P $ch $rest"; } | put ;;
  *) echo "xt: unsupported: $op" >&2; exit 2 ;;
esac
```

`tests/hub/fixtures/lockdown-stub/bin/ufw`:
```bash
#!/usr/bin/env bash
# Fake ufw. State: $ST/ufw.enabled. Flags in $ST: ufw.enable-fails, ufw.disable-fails, ufw.no-base, ufw.no-ssh.
set -u
echo "ufw $*" >> "$ST/calls"; C="$HUBFW_UFW_ETC/ufw/ufw.conf"
legacy_load() { local f p X; for f in 4 6; do p=ufw; [ $f = 6 ] && p=ufw6; X="$ST/xt.legacy.$f"; touch "$X"
  grep -v -- "$p-" "$X" | grep -v '^-P INPUT ' > "$X.t"; mv "$X.t" "$X"
  { echo "-P INPUT DROP"; echo "-N $p-before-input"
    [ -e "$ST/ufw.no-base" ] || echo "-A $p-before-input -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT"
    echo "-N $p-user-input"; [ -e "$ST/ufw.no-ssh" ] || echo "-A $p-user-input -p tcp -m tcp --dport 22 -j ACCEPT"; } >> "$X"; done; }
case "$*" in
  status*) if [ -e "$ST/ufw.enabled" ]; then echo "Status: active"; else echo "Status: inactive"; fi ;;
  "--force enable") [ -e "$ST/ufw.enable-fails" ] && { echo "ERROR: problem running ufw-init" >&2; exit 1; }
     touch "$ST/ufw.enabled"; sed -i 's/^ENABLED=.*/ENABLED=yes/' "$C"; legacy_load; echo "Firewall is active and enabled on system startup" ;;
  reload) [ -e "$ST/ufw.enabled" ] && legacy_load; echo "Firewall reloaded" ;;
  disable) [ -e "$ST/ufw.disable-fails" ] && { echo "ERROR: problem running ufw-init" >&2; exit 1; }
     rm -f "$ST/ufw.enabled"; sed -i 's/^ENABLED=.*/ENABLED=no/' "$C"
     for f in 4 6; do X="$ST/xt.legacy.$f"; touch "$X"; grep -v -e 'ufw' -e '^-P ' "$X" > "$X.t"
       printf -- '-P INPUT ACCEPT\n-P OUTPUT ACCEPT\n-P FORWARD ACCEPT\n' >> "$X.t"; mv "$X.t" "$X"; done
     echo "Firewall stopped and disabled on system startup" ;;
  *) echo "fake ufw: unsupported: $*" >&2; exit 2 ;;
esac
```

`tests/hub/fixtures/lockdown-stub/bin/systemd-run`:
```bash
#!/usr/bin/env bash
# Fake systemd-run: logs marker=yes|no, writes the command after the options to $ST/timer.cmd, "starts" the timer.
m=no; [ -e "${HUBFW_DIR:-/nonexistent}/armed" ] && m=yes; echo "systemd-run $* marker=$m" >> "$ST/calls"
[ -e "$ST/systemd-run.fails" ] && exit 1
while [ $# -gt 0 ] && [[ $1 == -* ]]; do shift; done
echo "$*" > "$ST/timer.cmd"; touch "$ST/timer.active"
```

`tests/hub/fixtures/lockdown-stub/bin/systemctl`:
```bash
#!/usr/bin/env bash
# Fake systemctl for the revert timer: is-active tests $ST/timer.active; stop removes it (first firing it if $ST/fire-on-stop).
echo "systemctl $*" >> "$ST/calls"
case ${1:-} in
  is-active) [ -e "$ST/timer.active" ] ;;
  stop) if [ -e "$ST/fire-on-stop" ] && [ -e "$ST/timer.active" ]; then rm -f "$ST/fire-on-stop"; sh -c "$(cat "$ST/timer.cmd")" > /dev/null 2>&1; fi
        rm -f "$ST/timer.active" ;;
  is-failed) [ -e "$ST/unit.failed" ] ;;
  list-timers) [ -e "$ST/timer.active" ] && echo "hub-ufw-revert.timer active" ; true ;;
  *) true ;;
esac
```

`tests/hub/fixtures/lockdown-stub/bin/sync`:
```sh
#!/bin/sh
m=no; [ -e "${HUBFW_DIR:-/nonexistent}/armed" ] && m=yes; echo "sync $* marker=$m" >> "$ST/calls"
```

`tests/hub/fixtures/lockdown-stub/bin/sleep`:
```sh
#!/bin/sh
echo "sleep $*" >> "$ST/calls"
```

`tests/hub/fixtures/lockdown-stub/bin/hub-fw-shield.sh`:
```sh
#!/bin/sh
echo "hub-fw-shield.sh $*" >> "$ST/calls"
case "${1:-}" in
  lift) [ -e "$ST/shield.lift-fails" ] && { echo "hub-fw-shield: v4 jump could NOT be removed: shield still up" >&2; exit 1; } ;;
  status) echo "shield v4: down"; echo "shield v6: down" ;;
esac
exit 0
```

Then `chmod +x` all of them, and `for n in iptables ip6tables iptables-legacy ip6tables-legacy iptables-save ip6tables-save iptables-legacy-save ip6tables-legacy-save; do ln -s xt tests/hub/fixtures/lockdown-stub/bin/$n; done`.

`tests/hub/fixtures/lockdown/before.rules`:
```text
# test fixture: anchor lines as in ufw 0.36.2 conf/before*.rules (not a copy)
*filter
:ufw-before-input - [0:0]
-A ufw-before-input -i lo -j ACCEPT
-A ufw-before-input -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
COMMIT
```

`tests/hub/fixtures/lockdown/before6.rules`:
```text
# test fixture: anchor lines as in ufw 0.36.2 conf/before*.rules (not a copy)
*filter
:ufw6-before-input - [0:0]
-A ufw6-before-input -i lo -j ACCEPT
-A ufw6-before-input -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT
COMMIT
```

`tests/hub/lockdown-guard.test.sh` (the Task 1 half; Task 2 appends before `exit`):
```bash
#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'chmod -R u+w "$T"; rm -rf "$T"' EXIT
G=${GUARD:-tests/hub/lockdown/ufw-guard.sh}; STUBS=$PWD/tests/hub/fixtures/lockdown-stub/bin
new_hub() { local H=$T/$1; mkdir -p "$H/st" "$H/fw" "$H/etc/ufw" "$H/proc"; chmod 700 "$H/fw"
  printf 'ENABLED=%s\nLOGLEVEL=low\n' "${2:-no}" > "$H/etc/ufw/ufw.conf"
  cp tests/hub/fixtures/lockdown/before.rules tests/hub/fixtures/lockdown/before6.rules "$H/etc/ufw/"
  printf '*filter\n-A ufw-user-input -p tcp --dport 22 -j ACCEPT\nCOMMIT\n' > "$H/etc/ufw/user.rules"
  printf '*filter\n-A ufw6-user-input -p tcp --dport 22 -j ACCEPT\nCOMMIT\n' > "$H/etc/ufw/user6.rules"
  mkdir -p "$H/etc/default" "$H/proc/sys/kernel/random"
  printf 'IPV6=yes\nDEFAULT_INPUT_POLICY="DROP"\nDEFAULT_OUTPUT_POLICY="ACCEPT"\nDEFAULT_FORWARD_POLICY="ACCEPT"\nMANAGE_BUILTINS=no\n' > "$H/etc/default/ufw"
  echo "100.00 50.00" > "$H/proc/uptime"; echo boot-1 > "$H/proc/sys/kernel/random/boot_id"   # the change is armed at tick 10000 (CLK_TCK 100)
  printf 'cpu 0\nbtime %s\n' "$(( $(date +%s) - 100 ))" > "$H/proc/stat"                    # booted 100 s ago: tick 20000 is 100 s from now
  proc "$H/proc" 1 0 systemd 1; proc "$H/proc" 900 1 sshd-session 5000; proc "$H/proc" 950 900 bash 5001; proc "$H/proc" 990 950 sudo 5002
  proc "$H/proc" 700 1 sshd-session 20000; proc "$H/proc" 790 700 sudo 20001        # a second connection, opened AFTER the change
  [ "${2:-no}" = yes ] && ST=$H/st HUBFW_UFW_ETC=$H/etc "$STUBS/ufw" --force enable > /dev/null
  : > "$H/st/calls"; }   # every case starts with an empty call log (setup calls are not the code under test)
genv() { local H=$T/$1; echo PATH="$STUBS:$PATH" ST="$H/st" HUBFW_DIR="$H/fw" HUBFW_UFW="$STUBS/ufw" HUBFW_UFW_ETC="$H/etc" HUBFW_PROC="$H/proc" \
  HUBFW_PID="${PID:-990}" HUBFW_SELF="$(realpath "$G")" HUBFW_SHIELD="$STUBS/hub-fw-shield.sh"; }
# (the mutation script copies the guard to "$M/ufw-guard.sh", so the basename, and every 'ufw-guard\.sh revert$' check, still hold)
g()    { local n=$1; shift; env $(genv "$n") timeout 30 dash "$G" "$@" > "$T/$n.out" 2> "$T/$n.err"; echo $? > "$T/$n.rc"; }
fire() { env $(genv "$1") sh -c "$(cat "$T/$1/st/timer.cmd")" > "$T/$1.fire" 2>&1; }
rc()   { cat "$T/$1.rc"; }; S() { echo "$T/$1/st"; }
uactive() { [ -e "$(S "$1")/ufw.enabled" ] && echo active || echo inactive; }
timer()   { [ -e "$(S "$1")/timer.active" ] && echo yes || echo no; }
pol()  { grep -E "^-P $3 " "$(S "$1")/xt.legacy.$2" | awk '{print $3}'; }  # NAME FAM CHAIN

lint "$G"
# L1 enable from inactive: arm first, then enable; marker and timer present
new_hub L1; g L1 enable
check "L1 enable: rc 0" 0 "$(rc L1)"; has "L1 says ENABLED" '^ENABLED\.' "$T/L1.out"
check "L1 ufw active" active "$(uactive L1)"; check "L1 timer active" yes "$(timer L1)"
has "L1 timer runs revert" 'ufw-guard\.sh revert$' "$(S L1)/timer.cmd"
before "L1 timer armed before ufw enable" "$(S L1)/calls" '^systemd-run ' '^ufw --force enable'
check "L1 marker present" yes "$([ -e "$T/L1/fw/armed" ] && echo yes)"
# L2 no confirm: the timer fires and reverts (the brief's lock-out safeguard; M1 must turn this red)
fire L1
check "L2 after fire: ufw inactive" inactive "$(uactive L1)"
check "L2 legacy INPUT v4 ACCEPT" ACCEPT "$(pol L1 4 INPUT)"; check "L2 legacy INPUT v6 ACCEPT" ACCEPT "$(pol L1 6 INPUT)"
check "L2 marker removed" no "$([ -e "$T/L1/fw/armed" ] && echo yes || echo no)"; has "L2 says reverted" '^reverted:' "$T/L1.fire"
# L3 confirm from a fresh connection stops the timer, ufw stays
new_hub L3; g L3 enable; PID=790 g L3 confirm
check "L3 confirm: rc 0" 0 "$(rc L3)"; check "L3 ufw stays active" active "$(uactive L3)"; check "L3 timer stopped" no "$(timer L3)"
check "L3 marker removed" no "$([ -e "$T/L3/fw/armed" ] && echo yes || echo no)"
# L4 no timer => no enable
new_hub L4; touch "$(S L4)/systemd-run.fails"; g L4 enable
check "L4 rc 1" 1 "$(rc L4)"; has "L4 says NOT enabling" 'NOT enabling' "$T/L4.err"; hasnt "L4 never enabled" '^ufw --force enable' "$(S L4)/calls"
# L5 enable while active; L7/L8 arm
new_hub L5 yes; g L5 enable; check "L5 enable on active: rc 1" 1 "$(rc L5)"
new_hub L7 yes; g L7 arm; check "L7 arm on active: rc 0" 0 "$(rc L7)"; has "L7 ARMED" '^ARMED\.' "$T/L7.out"; hasnt "L7 no enable" '^ufw --force enable' "$(S L7)/calls"
new_hub L8; g L8 arm; check "L8 arm on inactive: rc 1" 1 "$(rc L8)"
# L6 base rules did not load => immediate revert
new_hub L6; touch "$(S L6)/ufw.no-base"; g L6 enable
check "L6 rc 1" 1 "$(rc L6)"; has "L6 reverting now" 'reverting now' "$T/L6.err"; check "L6 ufw inactive" inactive "$(uactive L6)"; check "L6 timer stopped" no "$(timer L6)"
# L9 confirm without a timer: two distinct messages
new_hub L9a yes; PID=790 g L9a confirm; check "L9a rc 1" 1 "$(rc L9a)"; has "L9a never armed" 'ufw is ACTIVE' "$T/L9a.err"
new_hub L9b; PID=790 g L9b confirm; check "L9b rc 1" 1 "$(rc L9b)"; has "L9b already reverted" 'ufw is DISABLED' "$T/L9b.err"
# L10 confirm refuses when base rules are missing; timer keeps running
new_hub L10; g L10 enable; sed -i '/ESTABLISHED/d' "$(S L10)/xt.legacy.4"; PID=790 g L10 confirm
check "L10 rc 1" 1 "$(rc L10)"; check "L10 timer still active" yes "$(timer L10)"
# L11 revert with a failing ufw disable: ENABLED=no by hand, policies open, marker kept, rc 1
new_hub L11 yes; g L11 arm; touch "$(S L11)/ufw.disable-fails"; g L11 revert
check "L11 rc 1" 1 "$(rc L11)"; has "L11 ENABLED=no on disk" '^ENABLED=no$' "$T/L11/etc/ufw/ufw.conf"
check "L11 INPUT v4 ACCEPT" ACCEPT "$(pol L11 4 INPUT)"; check "L11 marker kept" yes "$([ -e "$T/L11/fw/armed" ] && echo yes)"
# L12 D16: FORWARD follows Docker's legacy chains
new_hub L12a yes; echo '-N DOCKER' >> "$(S L12a)/xt.legacy.4"; g L12a revert; check "L12a docker legacy v4 => FORWARD DROP" DROP "$(pol L12a 4 FORWARD)"
new_hub L12b yes; g L12b revert; check "L12b no docker legacy => FORWARD ACCEPT" ACCEPT "$(pol L12b 4 FORWARD)"
# L13 the revert fires between confirm's checks and its stop
new_hub L13; g L13 enable; touch "$(S L13)/fire-on-stop"; PID=790 g L13 confirm
check "L13 rc 1" 1 "$(rc L13)"; has "L13 says fired while confirming" 'fired while confirming' "$T/L13.err"
# --- Amendment 1 (D8): checked, durable writes ---
# H1 a disk that takes no writes refuses the change (skipped as root: chmod does not bind root)
if [ "$(id -u)" != 0 ]; then
  new_hub H1 yes; chmod 500 "$T/H1/fw"; g H1 arm
  check "H1 read-only dir: arm rc 1" 1 "$(rc H1)"; has "H1 says disk" 'not taking writes' "$T/H1.err"; hasnt "H1 no timer started" '^systemd-run ' "$(S H1)/calls"
  new_hub H1e; chmod 500 "$T/H1e/fw"; g H1e enable; hasnt "H1e read-only dir: never enables" '^ufw --force enable' "$(S H1e)/calls"
  new_hub H1c yes; mkdir -p "$T/H1c/fw/backup"; chmod 500 "$T/H1c/fw"; g H1c arm   # the backups can be written, the marker cannot
  check "H1c marker write fails: arm rc 1" 1 "$(rc H1c)"; hasnt "H1c no timer without the marker" '^systemd-run ' "$(S H1c)/calls"
fi
# H2 the marker is on disk and synced before the timer is armed (M7 must turn this red)
new_hub H2; g H2 enable
before "H2 a sync with the marker present, before systemd-run" "$(S H2)/calls" '^sync .*marker=yes' '^systemd-run '
has "H2 systemd-run saw the marker" '^systemd-run .*marker=yes' "$(S H2)/calls"
# H3 marker content
has "H3 marker names the arming connection" '^conn=900:5000$' "$T/H2/fw/armed"; has "H3 marker has armed-at" '^armed-at=20[0-9-]+T' "$T/H2/fw/armed"
has "H3 marker has the boot id" '^boot-id=boot-1$' "$T/H2/fw/armed"; has "H3 marker has the tick of the change" '^armed-ticks=10000$' "$T/H2/fw/armed"
# --- Amendment 1 (D8): confirm enforces a fresh connection ---
PID=990 g H2 confirm; check "H4 same connection: rc 1" 1 "$(rc H2)"; has "H4 says opened before the change" 'opened before the change' "$T/H2.err"
proc "$T/H2/proc" 991 900 bash 6000; PID=991 g H2 confirm; check "H4b multiplexed channel: rc 1" 1 "$(rc H2)"
check "H4 timer still active" yes "$(timer H2)"
proc "$T/H2/proc" 500 1 login 400; PID=500 g H2 confirm; check "H6 no ssh ancestor: rc 1" 1 "$(rc H2)"; has "H6 says not from SSH" 'not from an SSH connection' "$T/H2.err"
proc "$T/H2/proc" 900 1 sshd-session 99999; PID=990 g H2 confirm; check "H9 reused pid, new start time: rc 0" 0 "$(rc H2)"
new_hub H8; g H8 enable; proc "$T/H8/proc" 600 1 sshd 20500; proc "$T/H8/proc" 690 600 sudo 20501; PID=690 g H8 confirm
check "H8 old-style sshd ancestor: rc 0" 0 "$(rc H8)"
# --- Amendment 1 (D8): confirm checks what the next boot loads ---
new_hub H10; g H10 enable; printf '*filter\n-A ufw-user-input -p tcp\n' > "$T/H10/etc/ufw/user.rules"; PID=790 g H10 confirm
check "H10 truncated user.rules: rc 1" 1 "$(rc H10)"; has "H10 says persisted" 'persisted rules incomplete' "$T/H10.err"; check "H10 timer still active" yes "$(timer H10)"
new_hub H11; g H11 enable; sed -i 's/^ENABLED=.*/ENABLED=no/' "$T/H11/etc/ufw/ufw.conf"; PID=790 g H11 confirm
check "H11 ENABLED not yes on disk: rc 1" 1 "$(rc H11)"
new_hub H12; g H12 enable; : > "$(S H12)/calls"; PID=790 g H12 confirm
before "H12 confirm syncs before stopping the timer" "$(S H12)/calls" '^sync' '^systemctl stop hub-ufw-revert\.timer'
check "H12 a sync after the timer stop (marker removal made durable)" 1 "$(awk '/^systemctl stop hub-ufw-revert\.timer/{s=1} s&&/^sync/{print 1; exit}' "$(S H12)/calls")"
# S3 revert opens legacy INPUT before it calls `ufw disable` (a ufw stuck in disk I/O must not keep SSH closed)
new_hub X3 yes; g X3 revert; before "X3 INPUT ACCEPT before ufw disable" "$(S X3)/calls" '^iptables-legacy -P INPUT ACCEPT' '^ufw disable'
# S4 enable writes the SSH allow into before*.rules first, and refuses without it
new_hub X4; g X4 enable; check "X4 enable rc 0" 0 "$(rc X4)"
has "X4 v4 SSH allow written by enable" '^-A ufw-before-input -p tcp --dport 22 -j ACCEPT$' "$T/X4/etc/ufw/before.rules"
has "X4 v6 SSH allow written by enable" '^-A ufw6-before-input -p tcp --dport 22 -j ACCEPT$' "$T/X4/etc/ufw/before6.rules"
new_hub X4b; sed -i '/RELATED,ESTABLISHED/d' "$T/X4b/etc/ufw/before6.rules"; g X4b enable
check "X4b no anchor: rc 1" 1 "$(rc X4b)"; has "X4b says NOT enabling" 'NOT enabling' "$T/X4b.err"; hasnt "X4b never enabled" '^ufw --force enable' "$(S X4b)/calls"
# S5 confirm wants a connection opened after the change, and a marker that says when that was
new_hub X5; g X5 enable; proc "$T/X5/proc" 800 1 sshd-session 8000; proc "$T/X5/proc" 890 800 sudo 8001
PID=890 g X5 confirm; check "X5a another connection, but opened before the change: rc 1" 1 "$(rc X5)"
: > "$T/X5/fw/armed"; PID=790 g X5 confirm; check "X5b empty marker: rc 1" 1 "$(rc X5)"; has "X5b says when" 'does not say when' "$T/X5.err"
printf 'conn=900:5000\nboot-id=boot-1\narmed-ticks=x\n' > "$T/X5/fw/armed"; PID=790 g X5 confirm; check "X5c garbage ticks: rc 1" 1 "$(rc X5)"
check "X5 timer still active" yes "$(timer X5)"
# S7 confirm checks default/ufw too
new_hub X7; g X7 enable; sed -i '/^DEFAULT_FORWARD_POLICY/d' "$T/X7/etc/default/ufw"; PID=790 g X7 confirm
check "X7 default/ufw incomplete: rc 1" 1 "$(rc X7)"; has "X7 says persisted" 'persisted rules incomplete' "$T/X7.err"
# S5 (wall clock): a connection opened after arm but before the last edit of the firewall files proves nothing
new_hub X8; g X8 enable; touch -d "@$(( $(date +%s) + 500 ))" "$T/X8/etc/ufw/user.rules"; PID=790 g X8 confirm
check "X8 connection older than the last edit: rc 1" 1 "$(rc X8)"; has "X8 says older than the last firewall change" 'older than the last firewall change' "$T/X8.err"
# S7: default/ufw without IPV6
new_hub X7b; g X7b enable; sed -i '/^IPV6=/d' "$T/X7b/etc/default/ufw"; PID=790 g X7b confirm; check "X7b default/ufw without IPV6: rc 1" 1 "$(rc X7b)"
# hygiene: the guard never restores or flushes tables, never touches Docker
for n in L1 L3 L6 L11 L12a H2; do hasnt "$n never iptables-restore / flush-all / nat / DOCKER write" '(restore|flush-all| -t nat| -[ADINFX] DOCKER)' "$(S $n)/calls"; done
exit "$fail"
```

- [ ] **Step 2: Run it and see it fail**

Run: `bash tests/hub/lockdown-guard.test.sh`
Expected: FAIL. `sh -n` reports that `tests/hub/lockdown/ufw-guard.sh` does not exist, and every check is red.

- [ ] **Step 3: Write `ufw-guard.sh` = spec §7.6 verbatim, minus the three boot-time branches and `user_short`**

Delete exactly these from the copy: the case branches `boot)`, `bootcheck)` and `ssh-allow)`, and the function `user_short`.

- [ ] **Step 4: Run it and see it pass**

Run: `bash tests/hub/lockdown-guard.test.sh`
Expected: 93 `ok` lines, no `FAIL`, exit 0 (as in the plan session).

- [ ] **Step 5: Write the mutation script and see every mutant killed**

`tests/hub/lockdown-guard.mutate.sh` (Task 2 appends its mutants before `exit`). It first runs the suite on an **unmutated** copy, and stops with `BASELINE RED` if that fails, so a broken harness can never "kill" a mutant:
```bash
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
exit "$bad"
```

Run: `bash tests/hub/lockdown-guard.mutate.sh`
Expected: 15 `killed`, exit 0. **M1 is the brief's mandatory mutant:** removing the revert turns L2 red.

- [ ] **Step 6: Commit**

```bash
git add tests/hub/lockdown-lib.sh tests/hub/fixtures/lockdown-stub/bin tests/hub/fixtures/lockdown/before.rules tests/hub/fixtures/lockdown/before6.rules tests/hub/lockdown/ufw-guard.sh tests/hub/lockdown-guard.test.sh tests/hub/lockdown-guard.mutate.sh
git commit -m "feat(w18): ufw lock-out guard core (spec 7.6, D8): durable marker, fresh-connection confirm, persisted check, mutants"
```

---

### Task 2: Guard boot paths: `boot`, `bootcheck`, `ssh-allow` (D2, D8, D18) and the boot-guard unit

**Files:**
- Modify: `tests/hub/lockdown/ufw-guard.sh`
- Create: `tests/hub/lockdown/hub-ufw-guard.service`
- Test: append to `tests/hub/lockdown-guard.test.sh` and to `tests/hub/lockdown-guard.mutate.sh`

**Interfaces:**
- Consumes: Task 1's guard, stubs and harness (`new_hub`, `g`, `fire`, `S`, `rc`, `uactive`, `timer`, `pol`).
- Produces: the `boot`, `bootcheck` and `ssh-allow` branches and `user_short`, exactly as in spec §7.6. `bootcheck` follows D18's decision table, including the S6 retry and the S2 lift report. The unit is spec §7.7.

- [ ] **Step 1: Append the failing tests (before `exit "$fail"`)**

```bash
# H13 power loss before confirm: the transient timer is gone, the marker survives; boot re-arms
new_hub H13; g H13 enable; rm -f "$(S H13)/timer.active"; : > "$(S H13)/calls"
echo boot-2 > "$T/H13/proc/sys/kernel/random/boot_id"; echo "30.00 10.00" > "$T/H13/proc/uptime"   # the reboot: new boot id, small uptime
printf 'cpu 0\nbtime %s\n' "$(date +%s)" > "$T/H13/proc/stat"
g H13 boot; check "H13 boot: rc 0" 0 "$(rc H13)"; check "H13 timer re-armed" yes "$(timer H13)"
has "H13 re-armed timer reverts" 'ufw-guard\.sh revert$' "$(S H13)/timer.cmd"; has "H13 marker now conn=boot" '^conn=boot$' "$T/H13/fw/armed"
before "H13 at boot the timer comes before the marker rewrite (S1)" "$(S H13)/calls" '^systemd-run ' '^sync .*'
PID=790 g H13 confirm; check "H13 a connection opened after the boot re-arm may confirm" 0 "$(rc H13)"
new_hub H14; g H14 boot; check "H14 no marker: rc 0" 0 "$(rc H14)"; hasnt "H14 no marker: no timer" '^systemd-run ' "$(S H14)/calls"
new_hub H15; g H15 enable; rm -f "$(S H15)/timer.active"; touch "$(S H15)/systemd-run.fails"; g H15 boot
check "H15 boot arm fails: rc 1" 1 "$(rc H15)"; has "H15 says arming FAILED" 'arming FAILED at boot' "$T/H15.err"
# H16 the boot-guard unit text (spec 7.7)
U=tests/hub/lockdown/hub-ufw-guard.service
for l in '^ConditionPathExists=/root/hub-fw/armed$' '^ConditionPathExists=/root/hub-fw/ufw-guard\.sh$' '^Type=oneshot$' '^TimeoutStartSec=30s$' '^ExecStart=/bin/sh /root/hub-fw/ufw-guard\.sh boot$' '^WantedBy=multi-user\.target$'; do has "H16 unit: $l" "$l" "$U"; done
# H17 ssh-allow (D2): one rule after the ESTABLISHED anchor, both families, atomic, idempotent, mode kept
new_hub H17; chmod 640 "$T/H17/etc/ufw/before.rules"; cp "$T/H17/etc/ufw/before.rules" "$T/H17.orig"; g H17 ssh-allow
check "H17 rc 0" 0 "$(rc H17)"
check "H17 v4: exactly the comment and the rule added" 2 "$(diff "$T/H17.orig" "$T/H17/etc/ufw/before.rules" | grep -c '^>')"
grep -A2 -- '-A ufw-before-input -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT' "$T/H17/etc/ufw/before.rules" > "$T/H17.ctx"
has "H17 v4 rule right after the anchor" '^-A ufw-before-input -p tcp --dport 22 -j ACCEPT$' "$T/H17.ctx"
has "H17 v6 rule" '^-A ufw6-before-input -p tcp --dport 22 -j ACCEPT$' "$T/H17/etc/ufw/before6.rules"
check "H17 mode kept" 640 "$(stat -c %a "$T/H17/etc/ufw/before.rules")"
cp "$T/H17/etc/ufw/before.rules" "$T/H17.once"; g H17 ssh-allow; check "H17 idempotent" 0 "$(cmp -s "$T/H17.once" "$T/H17/etc/ufw/before.rules"; echo $?)"
has "H17 second run says already present" 'already present' "$T/H17.out"
if [ "$(id -u)" != 0 ]; then   # H18 a dir that takes no writes leaves the file byte-identical and no temp file
  new_hub H18; cp "$T/H18/etc/ufw/before.rules" "$T/H18.orig"; chmod 500 "$T/H18/etc/ufw"; g H18 ssh-allow
  check "H18 rc 1" 1 "$(rc H18)"; check "H18 unchanged" 0 "$(cmp -s "$T/H18.orig" "$T/H18/etc/ufw/before.rules"; echo $?)"
  check "H18 no temp left" 0 "$(find "$T/H18/etc/ufw" -name '.before*' | wc -l)"; chmod 700 "$T/H18/etc/ufw"
fi
new_hub H19; sed -i '/RELATED,ESTABLISHED/d' "$T/H19/etc/ufw/before.rules"; cp "$T/H19/etc/ufw/before.rules" "$T/H19.orig"; g H19 ssh-allow
check "H19 missing anchor: rc 1" 1 "$(rc H19)"; check "H19 unchanged" 0 "$(cmp -s "$T/H19.orig" "$T/H19/etc/ufw/before.rules"; echo $?)"
# B1-B6 bootcheck: D18's decision table, row by row
new_hub B1 yes; g B1 bootcheck; check "B1 sane ufw: rc 0" 0 "$(rc B1)"; has "B1 lifted" '^hub-fw-shield\.sh lift' "$(S B1)/calls"; check "B1 ufw stays" active "$(uactive B1)"
new_hub B2; touch "$(S B2)/ufw.no-base"; ST=$(S B2) HUBFW_UFW_ETC=$T/B2/etc "$STUBS/ufw" --force enable > /dev/null; : > "$(S B2)/calls"; g B2 bootcheck
check "B2 base not loaded: rc 1" 1 "$(rc B2)"; hasnt "B2 shield kept" '^hub-fw-shield\.sh lift' "$(S B2)/calls"
check "B2 ufw reverted" inactive "$(uactive B2)"; check "B2 INPUT v4 ACCEPT" ACCEPT "$(pol B2 4 INPUT)"; has "B2 says SHIELD KEPT" 'SHIELD KEPT' "$T/B2.err"
has "B2 retried once first (S6)" '^ufw --force enable' "$(S B2)/calls";
before "B2 SSH opened before the retry's ufw call (R1)" "$(S B2)/calls" '^iptables-legacy -P INPUT ACCEPT' '^ufw --force enable'; has "B2 ENABLED=yes kept on disk: the next boot tries again (S6)" '^ENABLED=yes$' "$T/B2/etc/ufw/ufw.conf"
new_hub B3; touch "$(S B3)/ufw.no-ssh"; ST=$(S B3) HUBFW_UFW_ETC=$T/B3/etc "$STUBS/ufw" --force enable > /dev/null; : > "$(S B3)/calls"; g B3 bootcheck
check "B3 no SSH allow: rc 1" 1 "$(rc B3)"; hasnt "B3 shield kept" '^hub-fw-shield\.sh lift' "$(S B3)/calls"; check "B3 ufw reverted" inactive "$(uactive B3)"
before "B3 SSH opened before the retry's ufw call (R1)" "$(S B3)/calls" '^iptables-legacy -P INPUT ACCEPT' '^ufw --force enable'
new_hub B4; g B4 bootcheck; check "B4 ufw off: rc 0" 0 "$(rc B4)"; has "B4 lifted" '^hub-fw-shield\.sh lift' "$(S B4)/calls"
new_hub B5; printf 'LOGLEVEL=low\n' > "$T/B5/etc/ufw/ufw.conf"; g B5 bootcheck; check "B5 no ENABLED line: rc 0" 0 "$(rc B5)"; has "B5 warns" 'no ENABLED line' "$T/B5.err"
new_hub B6 yes; sed -i '/ufw-user-input -p tcp -m tcp --dport 22/d' "$(S B6)/xt.legacy.4"; echo '-A ufw-before-input -p tcp -m tcp --dport 22 -j ACCEPT' >> "$(S B6)/xt.legacy.4"
g B6 bootcheck; check "B6 user rules not loaded, SSH via before.rules: rc 1" 1 "$(rc B6)"; has "B6 lifted" '^hub-fw-shield\.sh lift' "$(S B6)/calls"
has "B6 warns user rules" 'user rules NOT loaded' "$T/B6.err"; check "B6 ufw stays" active "$(uactive B6)"
# S1 (fix wave 1) power cut before confirm, and at boot the disk takes no writes: the revert timer must still be armed
if [ "$(id -u)" != 0 ]; then
  new_hub X1; g X1 enable; rm -f "$(S X1)/timer.active"; : > "$(S X1)/calls"
  echo boot-2 > "$T/X1/proc/sys/kernel/random/boot_id"; echo "30.00 10.00" > "$T/X1/proc/uptime"   # the reboot: new boot id, booted just now
  printf 'cpu 0\nbtime %s\n' "$(date +%s)" > "$T/X1/proc/stat"
  chmod 500 "$T/X1/fw"; g X1 boot; chmod 700 "$T/X1/fw"
  check "X1 boot with a read-only disk: timer armed anyway" yes "$(timer X1)"; check "X1 rc 0" 0 "$(rc X1)"
  has "X1 warns the marker could not be rewritten" 'marker' "$T/X1.err"; has "X1 the marker still names the old boot" '^boot-id=boot-1$' "$T/X1/fw/armed"
  proc "$T/X1/proc" 640 1 sshd-session 2500; proc "$T/X1/proc" 690 640 sudo 2501   # a connection opened 25 s after the reboot
  PID=690 g X1 confirm
  check "X1 a post-reboot connection confirms (the old marker names the old boot)" 0 "$(rc X1)"
fi
# S6 bootcheck retries the load once (ufw's bin/srv skips the start on its first run after a refresh)
new_hub X6; sed -i 's/^ENABLED=.*/ENABLED=yes/' "$T/X6/etc/ufw/ufw.conf"; touch "$(S X6)/ufw.enabled"; g X6 bootcheck
check "X6 not loaded, retry loads it: rc 0" 0 "$(rc X6)"; has "X6 retried" '^ufw --force enable' "$(S X6)/calls"; hasnt "X6 the retry wrote no ufw.conf (no reload)" '^ufw (reload|disable)' "$(S X6)/calls"; has "X6 lifted" '^hub-fw-shield\.sh lift' "$(S X6)/calls"
check "X6 the successful retry put the default drop back (ufw sets policies last)" DROP "$(pol X6 4 INPUT)"
# S2 (bootcheck side): a shield that does not lift is reported, whatever the branch
new_hub B8 yes; touch "$(S B8)/shield.lift-fails"; g B8 bootcheck; check "B8 lift fails: rc 1" 1 "$(rc B8)"; has "B8 says NOT lifted" 'shield NOT lifted' "$T/B8.err"
new_hub B8b; touch "$(S B8b)/shield.lift-fails"; g B8b bootcheck; check "B8b ufw off, lift fails: rc 1" 1 "$(rc B8b)"
```

- [ ] **Step 2: Run it and see it fail**

Run: `bash tests/hub/lockdown-guard.test.sh`
Expected: the Task 2 checks FAIL, because the guard answers `usage` (exit 2) to `boot`, `bootcheck` and `ssh-allow`, and the unit is missing. The Task 1 checks still pass.

- [ ] **Step 3: Add the three branches and `user_short` from spec §7.6 verbatim; write the unit from spec §7.7 verbatim**

- [ ] **Step 4: Run it and see it pass, and check the guard is byte-identical to the spec**

Run: `bash tests/hub/lockdown-guard.test.sh`
Expected: 157 `ok`, no `FAIL`, exit 0. Then:
```bash
python3 -I -c 'import re,sys; s=open(sys.argv[1]).read(); print(re.search(r"\x60{3}sh\n(#!/bin/sh\n# ufw-guard\.sh:.*?)\x60{3}", s, re.S).group(1), end="")' docs/superpowers/specs/2026-11-13-hub-lockdown-design.md | diff - tests/hub/lockdown/ufw-guard.sh
```
Expected: no output.

- [ ] **Step 5: Append the Task 2 mutants (before `exit "$bad"`) and see all 26 killed**

```bash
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
```

Run: `bash tests/hub/lockdown-guard.mutate.sh`
Expected: 26 `killed`, exit 0.

- [ ] **Step 6: Commit**

```bash
git add tests/hub/lockdown/ufw-guard.sh tests/hub/lockdown/hub-ufw-guard.service tests/hub/lockdown-guard.test.sh tests/hub/lockdown-guard.mutate.sh
git commit -m "feat(w18): guard boot paths: boot re-arm before the marker, bootcheck retry and report (D18), ssh-allow (D2), boot-guard unit"
```

---

### Task 3: Boot shield and its two units (D18, spec §7.8)

**Files:**
- Create: `tests/hub/lockdown/hub-fw-shield.sh`, `tests/hub/lockdown/hub-fw-shield.service`, `tests/hub/lockdown/hub-fw-lift.service`
- Test: `tests/hub/lockdown-shield.test.sh`, `tests/hub/lockdown-shield.mutate.sh`

**Interfaces:**
- Consumes: the `xt` stub (nft view, under the names `iptables` and `ip6tables`), and `live_ok` from `lockdown-lib.sh`.
- Produces: `hub-fw-shield.sh shield|lift|status`, spec §7.8 verbatim.
  - `shield` exits 0 when the shield is up in both families, and 1 on any failure, with no jump left in front of an incomplete chain.
  - `lift` exits 0 only when no jump is left (S2).
  - `status` prints `shield v4: up|down` and `shield v6: up|down`.

- [ ] **Step 1: Write the failing suite**

`tests/hub/lockdown-shield.test.sh`:
```bash
#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
X=${SHIELD:-tests/hub/lockdown/hub-fw-shield.sh}; STUBS=$PWD/tests/hub/fixtures/lockdown-stub/bin
sh_run() { local n=$1; shift; mkdir -p "$T/$n"; [ -e "$T/$n/xt.nft.4" ] || printf -- '-P INPUT ACCEPT\n-A INPUT -i docker0 -j DOCKER-PRE\n' | tee "$T/$n/xt.nft.4" > "$T/$n/xt.nft.6"
  env PATH="$STUBS:$PATH" ST="$T/$n" timeout 30 dash "$X" "$@" > "$T/$n.out" 2> "$T/$n.err"; echo $? > "$T/$n.rc"; }
chain() { grep -E "^-A $3 " "$T/$1/xt.nft.$2"; }   # NAME FAM CHAIN
lint "$X"
# S1 exact chain, both families, DROP last, jump first in INPUT (D18's list, in order)
sh_run S1 shield; check "S1 rc 0" 0 "$(cat "$T/S1.rc")"
check "S1 v4 chain" "$(printf '%s\n' '-A HUB-BOOT -i lo -j ACCEPT' '-A HUB-BOOT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT' \
  '-A HUB-BOOT -p udp --sport 67 --dport 68 -j ACCEPT' '-A HUB-BOOT -p tcp --dport 22 -j ACCEPT' '-A HUB-BOOT -j DROP')" "$(chain S1 4 HUB-BOOT)"
check "S1 v6 chain" "$(printf '%s\n' '-A HUB-BOOT -i lo -j ACCEPT' '-A HUB-BOOT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT' \
  '-A HUB-BOOT -p ipv6-icmp -j ACCEPT' '-A HUB-BOOT -s fe80::/10 -p udp --sport 547 --dport 546 -j ACCEPT' '-A HUB-BOOT -p tcp --dport 22 -j ACCEPT' '-A HUB-BOOT -j DROP')" "$(chain S1 6 HUB-BOOT)"
for f in 4 6; do check "S1 v$f jump is INPUT rule 1" '-A INPUT -j HUB-BOOT' "$(grep -m1 '^-A INPUT ' "$T/S1/xt.nft.$f")"; done
# S2 a write failure at ANY point never leaves a jump to a chain that drops before allowing SSH.
# A full shield is 17 mutating calls (v4: -N -F 5x-A -I; v6: -N -F 6x-A -I): fail after k = 0..16 must exit 1, k = 17 must succeed.
for k in $(seq 0 17); do n=S2_$k; mkdir -p "$T/$n"; echo "$k" > "$T/$n/xt.fail-after"; sh_run "$n" shield
  for f in 4 6; do live_ok "S2 fail after $k" "$T/$n/xt.nft.$f" HUB-BOOT; done
  if [ "$k" -lt 17 ]; then check "S2 fail after $k: rc 1" 1 "$(cat "$T/$n.rc")"; else check "S2 no failure: rc 0" 0 "$(cat "$T/$n.rc")"; fi; done
# S3 the jump is inserted only after the DROP is in place
before "S3 v4 DROP appended before the jump" "$T/S1/calls" '^iptables -w -A HUB-BOOT -j DROP' '^iptables -w -I INPUT 1 -j HUB-BOOT'
# S4 idempotent
sh_run S1 shield; for f in 4 6; do check "S4 v$f one jump after two runs" 1 "$(grep -cx -- '-A INPUT -j HUB-BOOT' "$T/S1/xt.nft.$f")"; done
sh_run S1 status; has "S4 status up" '^shield v4: up$' "$T/S1.out"
# S5 lift removes only ours; idempotent
sh_run S1 lift; check "S5 lift rc 0" 0 "$(cat "$T/S1.rc")"
for f in 4 6; do check "S5 v$f no HUB-BOOT left" 0 "$(grep -c HUB-BOOT "$T/S1/xt.nft.$f")"; has "S5 v$f other INPUT rule kept" '^-A INPUT -i docker0 -j DOCKER-PRE$' "$T/S1/xt.nft.$f"; done
sh_run S1 lift; check "S5 second lift rc 0" 0 "$(cat "$T/S1.rc")"
# S6 never anything else
hasnt "S6 no policy, no INPUT flush, no table switch, no Docker, no restore" '( -P | -F INPUT| -t | DOCKER|restore)' "$T/S1/calls"
# the units (spec 7.8)
for l in '^DefaultDependencies=no$' '^Before=network-pre\.target shutdown\.target$' '^Wants=network-pre\.target$' '^ExecStart=/bin/sh /root/hub-fw/hub-fw-shield\.sh shield$' '^RemainAfterExit=yes$' '^TimeoutStartSec=30s$'; do
  has "U shield unit: $l" "$l" tests/hub/lockdown/hub-fw-shield.service; done
for l in '^After=snap\.ufw\.srv\.service hub-fw-shield\.service$' '^ExecStart=/bin/sh /root/hub-fw/ufw-guard\.sh bootcheck$' '^Type=oneshot$' '^TimeoutStartSec=300s$' '^WantedBy=multi-user\.target$'; do
  has "U lift unit: $l" "$l" tests/hub/lockdown/hub-fw-lift.service; done
# S2 (fix wave 1) lift must report failure while the shield stays up
sh_run X2 shield; echo 0 > "$T/X2/xt.fail-after"; rm -f "$T/X2/xt.count"; sh_run X2 lift
check "X2 lift that cannot remove the jump: rc 1" 1 "$(cat "$T/X2.rc")"; check "X2 jump really still there" 1 "$(grep -cx -- '-A INPUT -j HUB-BOOT' "$T/X2/xt.nft.4")"
has "X2 says the jump could not be removed" 'could NOT be removed' "$T/X2.err"
sh_run X2 status; has "X2 status still up" '^shield v4: up$' "$T/X2.out"
# N6: a live jump to a chain that lost its rules is not "already up": rebuild it, keep one jump
sh_run X3 shield; sed -i '/^-A HUB-BOOT /d' "$T/X3/xt.nft.4"; sh_run X3 shield
check "X3 rebuilt chain behind a live jump" "$(printf '%s\n' '-A HUB-BOOT -i lo -j ACCEPT' '-A HUB-BOOT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT' \
  '-A HUB-BOOT -p udp --sport 67 --dport 68 -j ACCEPT' '-A HUB-BOOT -p tcp --dport 22 -j ACCEPT' '-A HUB-BOOT -j DROP')" "$(chain X3 4 HUB-BOOT)"
check "X3 still one jump" 1 "$(grep -cx -- '-A INPUT -j HUB-BOOT' "$T/X3/xt.nft.4")"; has "X3 DROP last" '^-A HUB-BOOT -j DROP$' "$T/X3/xt.nft.4"
exit "$fail"
```

- [ ] **Step 2: Run it and see it fail.** Run: `bash tests/hub/lockdown-shield.test.sh`. Expected: FAIL (the script and the units are missing).

- [ ] **Step 3: Write `hub-fw-shield.sh` and the two units from spec §7.8 verbatim**

- [ ] **Step 4: Run it and see it pass, then check byte identity**

Run: `bash tests/hub/lockdown-shield.test.sh`. Expected: 65 `ok`, exit 0. Then:
```bash
python3 -I -c 'import re,sys; s=open(sys.argv[1]).read(); print(re.search(r"\x60{3}sh\n(#!/bin/sh\n# hub-fw-shield\.sh:.*?)\x60{3}", s, re.S).group(1), end="")' docs/superpowers/specs/2026-11-13-hub-lockdown-design.md | diff - tests/hub/lockdown/hub-fw-shield.sh
```
Expected: no output.

- [ ] **Step 5: Mutants**

`tests/hub/lockdown-shield.mutate.sh`:
```bash
#!/usr/bin/env bash
# lockdown-shield.mutate.sh: mutation check for lockdown-shield.test.sh (W-18). Exit 0 iff every mutant is killed.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT
bad=0
cp tests/hub/lockdown/hub-fw-shield.sh "$M/hub-fw-shield.sh"; SHIELD="$M/hub-fw-shield.sh" bash tests/hub/lockdown-shield.test.sh > "$M/out" 2>&1 || { echo "BASELINE RED: the suite fails on the unmutated copy; fix it first"; exit 1; }
mutate() {
  cp tests/hub/lockdown/hub-fw-shield.sh "$M/hub-fw-shield.sh"
  perl -0pi -e "$2" "$M/hub-fw-shield.sh"
  if cmp -s tests/hub/lockdown/hub-fw-shield.sh "$M/hub-fw-shield.sh"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if SHIELD="$M/hub-fw-shield.sh" bash tests/hub/lockdown-shield.test.sh > "$M/out" 2>&1; then echo "SURVIVED    - $1"; bad=1
  else echo "killed      - $1 ($(grep -c '^FAIL' "$M/out") checks red)"; fi
}
mutate "M13 DROP before SSH"                 's/(  \$f -A "\$C" -p tcp --dport 22 -j ACCEPT\n)(  \$f -A "\$C" -j DROP\n)/$2$1/'
mutate "M14 jump before the chain"           's/(  \$f -A "\$C" -i lo -j ACCEPT\n)/  \$f -I INPUT 1 -j "\$C"\n$1/'
mutate "M16 lift flushes INPUT"              's/while \$f -D INPUT -j "\$C" 2>\/dev\/null; do :; done/\$f -F INPUT/'
mutate "M30 shield without SSH accept (S9)"  's/  \$f -A "\$C" -p tcp --dport 22 -j ACCEPT\n//'
mutate "M42 lift ignores a jump left (S2)"   's/      echo "hub-fw-shield: \$f jump could NOT be removed: shield still up" >&2; rc=1; continue/      continue/'
mutate "M43 a live jump counts as up (N6)"   's/(if \$f -C INPUT -j "\$C" 2>\/dev\/null) && \$f -S[^\n]*\n[^\n]*then return 0; fi[^\n]*/$1; then return 0; fi/'
exit "$bad"
```

Run: `bash tests/hub/lockdown-shield.mutate.sh`. Expected: 6 `killed`. M15 and M40 (the boot check's side) live in the guard's mutation script.

- [ ] **Step 6: Commit**

```bash
git add tests/hub/lockdown/hub-fw-shield.sh tests/hub/lockdown/hub-fw-shield.service tests/hub/lockdown/hub-fw-lift.service tests/hub/lockdown-shield.test.sh tests/hub/lockdown-shield.mutate.sh
git commit -m "feat(w18): boot shield (D18): SSH-only before the network, jump only after a verified chain, lift reports failure"
```

---

### Task 4: Fallback firewall script and unit (spec §7.2, §7.3)

**Files:**
- Create: `tests/hub/lockdown/hub-fw.sh`, `tests/hub/lockdown/hub-firewall.service`, `tests/hub/fixtures/lockdown/hub-input.v4.golden`, `tests/hub/fixtures/lockdown/hub-input.v6.golden`
- Test: `tests/hub/lockdown-fallback.test.sh`, `tests/hub/lockdown-fallback.mutate.sh`

**Interfaces:**
- Consumes: the `xt`, `systemctl` and `systemd-run` stubs and `live_ok`.
- Produces: `hub-fw.sh apply|confirm|off|status|on|boot`, spec §7.2 verbatim (fix wave 1 added its `HUBFW_*` overrides there), and the unit from spec §7.3 verbatim.

- [ ] **Step 1: Write the goldens and the failing suite**

The goldens are spec §7.2's `build()` with `LAN4='192.0.2.0/24 198.51.100.0/24'`, `DISC4='192.0.2.0/24'`, `LAN6='fe80::/10'`, `TCP_LAN='8123'`, `DISCOVERY='yes'` and `TCP_HOST4=''`, in the stub's stored form. Each line ends exactly as shown; the `LOG` line keeps the space after `HUB-DROP`.
`tests/hub/fixtures/lockdown/hub-input.v4.golden`:
```text
-A HUB-INPUT -i lo -j ACCEPT
-A HUB-INPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
-A HUB-INPUT -m conntrack --ctstate INVALID -j DROP
-A HUB-INPUT -i docker0 -j ACCEPT
-A HUB-INPUT -i br-+ -j ACCEPT
-A HUB-INPUT -p tcp --dport 22 -j ACCEPT
-A HUB-INPUT -p tcp --dport 443 -j ACCEPT
-A HUB-INPUT -s 192.0.2.0/24 -p tcp --dport 8123 -j ACCEPT
-A HUB-INPUT -s 198.51.100.0/24 -p tcp --dport 8123 -j ACCEPT
-A HUB-INPUT -s 192.0.2.0/24 -p udp --dport 5353 -j ACCEPT
-A HUB-INPUT -s 192.0.2.0/24 -p udp --dport 1900 -j ACCEPT
-A HUB-INPUT -s 192.0.2.0/24 -p udp --sport 1900 -j ACCEPT
-A HUB-INPUT -s 192.0.2.0/24 -p icmp --icmp-type echo-request -j ACCEPT
-A HUB-INPUT -s 198.51.100.0/24 -p icmp --icmp-type echo-request -j ACCEPT
-A HUB-INPUT -p igmp -j ACCEPT
-A HUB-INPUT -p udp --sport 67 --dport 68 -j ACCEPT
-A HUB-INPUT -m limit --limit 6/min -j LOG --log-prefix HUB-DROP 
-A HUB-INPUT -j DROP
```

`tests/hub/fixtures/lockdown/hub-input.v6.golden`:
```text
-A HUB-INPUT -i lo -j ACCEPT
-A HUB-INPUT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
-A HUB-INPUT -p ipv6-icmp -j ACCEPT
-A HUB-INPUT -m conntrack --ctstate INVALID -j DROP
-A HUB-INPUT -i docker0 -j ACCEPT
-A HUB-INPUT -i br-+ -j ACCEPT
-A HUB-INPUT -p tcp --dport 22 -j ACCEPT
-A HUB-INPUT -p tcp --dport 443 -j ACCEPT
-A HUB-INPUT -s fe80::/10 -p tcp --dport 8123 -j ACCEPT
-A HUB-INPUT -s fe80::/10 -p udp --dport 5353 -j ACCEPT
-A HUB-INPUT -s fe80::/10 -p udp --dport 1900 -j ACCEPT
-A HUB-INPUT -s fe80::/10 -p udp --sport 1900 -j ACCEPT
-A HUB-INPUT -s fe80::/10 -p udp --sport 547 --dport 546 -j ACCEPT
-A HUB-INPUT -m limit --limit 6/min -j LOG --log-prefix HUB-DROP 
-A HUB-INPUT -j DROP
```

`tests/hub/lockdown-fallback.test.sh`:
```bash
#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
X=tests/hub/lockdown/hub-fw.sh; STUBS=$PWD/tests/hub/fixtures/lockdown-stub/bin
# a filled copy (TEST-NET only); FW=<copy> lets the mutation script swap it
sed -e "s#'<LAN_CIDR_1> <LAN_CIDR_2>'#'192.0.2.0/24 198.51.100.0/24'#" -e "s#DISC4='<LAN_CIDR_1>'#DISC4='192.0.2.0/24'#" "${FW:-$X}" > "$T/hub-fw.sh"
S() { echo "$T/$1/st"; }; rc() { cat "$T/$1.rc"; }
prep() { mkdir -p "$(S "$1")" "$T/$1/fw"; : > "$(S "$1")/calls"; printf -- '-P INPUT ACCEPT\n-A INPUT -i docker0 -j DOCKER-PRE\n' | tee "$(S "$1")/xt.nft.4" > "$(S "$1")/xt.nft.6"
  if [ "${2:-fresh}" = reapply ]; then run "$1" "$T/hub-fw.sh" apply; : > "$(S "$1")/calls"; rm -f "$(S "$1")/xt.count"; fi; }
run() { local n=$1 f=$2; shift 2; [ -d "$(S "$n")" ] || prep "$n"
  env PATH="$STUBS:$PATH" ST="$(S "$n")" HUBFW_DIR="$T/$n/fw" HUBFW_SELF="$f" timeout 30 dash "$f" "$@" > "$T/$n.out" 2> "$T/$n.err"; echo $? > "$T/$n.rc"; }
lint "$X"
# F0 the repo file as-is refuses: placeholders unfilled
run F0 "$X" apply; check "F0 rc 2" 2 "$(rc F0)"; has "F0 says fill" 'fill the placeholders' "$T/F0.err"; hasnt "F0 nothing built" 'HUB-INPUT' "$(S F0)/calls"
# F1 apply: timer first, exact chains (goldens), jump at INPUT 1
run F1 "$T/hub-fw.sh" apply; check "F1 rc 0" 0 "$(rc F1)"
before "F1 timer armed before the first rule" "$(S F1)/calls" '^systemd-run ' '^iptables -w -A HUB-INPUT'
check "F1 v4 HUB-INPUT exactly as spec 7.2" "$(cat tests/hub/fixtures/lockdown/hub-input.v4.golden)" "$(grep '^-A HUB-INPUT ' "$(S F1)/xt.nft.4")"
check "F1 v6 HUB-INPUT exactly as spec 7.2" "$(cat tests/hub/fixtures/lockdown/hub-input.v6.golden)" "$(grep '^-A HUB-INPUT ' "$(S F1)/xt.nft.6")"
for f in 4 6; do check "F1 v$f jump is INPUT rule 1" '-A INPUT -j HUB-INPUT' "$(grep -m1 '^-A INPUT ' "$(S F1)/xt.nft.$f")"; done
# F2 a write failure at any call, on a first apply and on a re-apply over the live chain: a live jump never drops before SSH
for k in $(seq 0 40); do for mode in fresh reapply; do n=F2_${mode}_$k; prep "$n" "$mode"; echo "$k" > "$(S "$n")/xt.fail-after"
  run "$n" "$T/hub-fw.sh" apply; for f in 4 6; do live_ok "F2 $mode fail after $k" "$(S "$n")/xt.nft.$f" HUB-INPUT; done; done; done
# F3 no timer, no build
prep F3; touch "$(S F3)/systemd-run.fails"; run F3 "$T/hub-fw.sh" apply
check "F3 rc 1" 1 "$(rc F3)"; has "F3 says NOT applying" 'NOT applying' "$T/F3.err"
for f in 4 6; do check "F3 v$f nothing built" 0 "$(grep -c HUB-INPUT "$(S F3)/xt.nft.$f")"; done
# F4 off removes only ours
run F1 "$T/hub-fw.sh" off; check "F4 off rc 0" 0 "$(rc F1)"
for f in 4 6; do check "F4 v$f no HUB-INPUT" 0 "$(grep -c HUB-INPUT "$(S F1)/xt.nft.$f")"; has "F4 v$f Docker's INPUT rule kept" '^-A INPUT -i docker0 -j DOCKER-PRE$' "$(S F1)/xt.nft.$f"; done
# F5 confirm guards
prep F5; run F5 "$T/hub-fw.sh" confirm; check "F5a no timer: rc 1" 1 "$(rc F5)"; has "F5a says no timer" 'NO revert timer active' "$T/F5.err"
run F5 "$T/hub-fw.sh" apply; sed -i '/^-A INPUT -j HUB-INPUT$/d' "$(S F5)/xt.nft.6"; run F5 "$T/hub-fw.sh" confirm; check "F5b jump missing: rc 1" 1 "$(rc F5)"
prep F5c; run F5c "$T/hub-fw.sh" apply; run F5c "$T/hub-fw.sh" confirm; check "F5c ok: rc 0" 0 "$(rc F5c)"; has "F5c confirmed" '^confirmed' "$T/F5c.out"
# F6 boot: build then arm with the marker; no timer without it
prep F6; touch "$T/F6/fw/armed"; run F6 "$T/hub-fw.sh" boot; before "F6 boot builds before arming" "$(S F6)/calls" '^iptables -w -A HUB-INPUT' '^systemd-run '
prep F6b; run F6b "$T/hub-fw.sh" boot; hasnt "F6b no marker: no timer" '^systemd-run ' "$(S F6b)/calls"
# F7 never touches anything else
for n in F1 F5c F6; do hasnt "F7 $n: no policy, INPUT flush, other table, FORWARD, Docker or restore" '( -P | -F INPUT| -t |FORWARD| -[ADINFX] DOCKER|restore)' "$(S $n)/calls"; done
for l in '^DefaultDependencies=no$' '^Before=network-pre\.target shutdown\.target$' '^ExecStart=/bin/sh /root/hub-fw/hub-fw\.sh boot$' '^TimeoutStartSec=30s$'; do has "unit: $l" "$l" tests/hub/lockdown/hub-firewall.service; done
exit "$fail"
```

- [ ] **Step 2: Run it and see it fail.** Expected: FAIL (the script is missing).
- [ ] **Step 3: Write `hub-fw.sh` from spec §7.2 and `hub-firewall.service` from spec §7.3, both verbatim.**
- [ ] **Step 4: Run it and see it pass.** Expected: 138 `ok`, exit 0.
- [ ] **Step 5: Mutants**

`tests/hub/lockdown-fallback.mutate.sh`:
```bash
#!/usr/bin/env bash
# lockdown-fallback.mutate.sh: mutation check for lockdown-fallback.test.sh (W-18). Exit 0 iff every mutant is killed.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT; bad=0; S=tests/hub/lockdown/hub-fw.sh
cp "$S" "$M/f.sh"; FW="$M/f.sh" bash tests/hub/lockdown-fallback.test.sh > "$M/out" 2>&1 || { echo "BASELINE RED: the suite fails on the unmutated copy; fix it first"; exit 1; }
mutate() { cp "$S" "$M/f.sh"; perl -0pi -e "$2" "$M/f.sh"
  if cmp -s "$S" "$M/f.sh"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if FW="$M/f.sh" bash tests/hub/lockdown-fallback.test.sh > "$M/out" 2>&1; then echo "SURVIVED    - $1"; bad=1
  else echo "killed      - $1 ($(grep -c '^FAIL' "$M/out") checks red)"; fi; }
mutate "M17 a DROP before the SSH accept" 's/(  for p in \$TCP_ANY;)/  \$f -A "\$C" -j DROP\n$1/'
mutate "M18 build before arm (N2)"        's/(    arm \|\| \{[^\n]*\n)((?:[^\n]*\n){2})(    build v4; build v6\n)/$3$1$2/'
mutate "M19 off flushes INPUT"            's/while \$f -D INPUT -j "\$C" 2>\/dev\/null; do :; done/\$f -F INPUT/'
exit "$bad"
```

Expected: 3 `killed`.
- [ ] **Step 6: Commit**

```bash
git add tests/hub/lockdown/hub-fw.sh tests/hub/lockdown/hub-firewall.service tests/hub/fixtures/lockdown/hub-input.v4.golden tests/hub/fixtures/lockdown/hub-input.v6.golden tests/hub/lockdown-fallback.test.sh tests/hub/lockdown-fallback.mutate.sh
git commit -m "feat(w18): fallback HUB-INPUT firewall (spec 7.2/7.3) with failure-injection invariant tests"
```

---

### Task 5: Broker password file and ACL generation (`mqtt-auth.sh`, PD6)

**Files:**
- Create: `tests/hub/lockdown/mqtt-auth.sh`, `tests/hub/fixtures/lockdown/acl.golden`, `tests/hub/fixtures/lockdown/nanomq_pwd.stock`
- Test: `tests/hub/lockdown-mqtt-auth.test.sh`, `tests/hub/lockdown-mqtt-auth.mutate.sh`

**Interfaces:**
- Produces:
  - `mqtt-auth.sh pwd-init USER | pwd-set USER | pwd-remove USER | acl --frigate U --ha U [--probe U] [--nodered U] [--zwave U]`.
  - Paths: `HUBFW_NANOMQ_DIR` (default `/var/snap/nanomq/current`).
  - Exit codes: 0 ok; 1 refused or failed (file unchanged); 2 usage or no terminal.
  - Its ACL is spec §7.4's text. Task 6's checker reads both files.

- [ ] **Step 1: Write the fixtures and the failing suite** (terminal tests run on a real pty through util-linux `script`; "no terminal" through `setsid -w`; passwords are generated at test time)

`tests/hub/fixtures/lockdown/nanomq_pwd.stock`:
```text
"admin": "public"
"client": "public"
```

`tests/hub/fixtures/lockdown/acl.golden`:
```text
rules = [
	{"permit": "allow", "username": "fu", "action": "pubsub", "topics": ["frigate/#"]}
	{"permit": "allow", "username": "hu", "action": "subscribe", "topics": ["homeassistant/#", "frigate/#"]}
	{"permit": "allow", "username": "hu", "action": "publish", "topics": ["homeassistant/#", "frigate/profile/set", "frigate/+/set", "frigate/+/+/set", "frigate/+/ptz"]}
	{"permit": "deny"}
]
```

`tests/hub/lockdown-mqtt-auth.test.sh`:
```bash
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
tty_run A10 "$PW" "$PW" pwd-set 'a b'; check "A10 bad user rc 2" 2 "$(rc A10)"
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
exit "$fail"
```

- [ ] **Step 2: Run it and see it fail.** Expected: FAIL (the script is missing).
- [ ] **Step 3: Write `tests/hub/lockdown/mqtt-auth.sh`**

```sh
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
  trap 'stty echo < /dev/tty 2>/dev/null' EXIT INT TERM
  stty -echo < /dev/tty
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
```

Note the terminal test `( true < /dev/tty )`: in dash, a failed redirection on the special builtin `:` exits the whole script before the message (the plan session hit exactly that).

- [ ] **Step 4: Run it and see it pass.** Expected: 37 `ok`, exit 0.
- [ ] **Step 5: Mutants**

`tests/hub/lockdown-mqtt-auth.mutate.sh`:
```bash
#!/usr/bin/env bash
# lockdown-mqtt-auth.mutate.sh: mutation check for lockdown-mqtt-auth.test.sh (W-18). Exit 0 iff every mutant is killed.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
M="$(mktemp -d)"; trap 'chmod -R u+w "$M"; rm -rf "$M"' EXIT; bad=0; S=tests/hub/lockdown/mqtt-auth.sh
cp "$S" "$M/m.sh"; MQ="$M/m.sh" bash tests/hub/lockdown-mqtt-auth.test.sh > "$M/out" 2>&1 || { echo "BASELINE RED: the suite fails on the unmutated copy; fix it first"; exit 1; }
mutate() { cp "$S" "$M/m.sh"; perl -0pi -e "$2" "$M/m.sh"
  if cmp -s "$S" "$M/m.sh"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if MQ="$M/m.sh" bash tests/hub/lockdown-mqtt-auth.test.sh > "$M/out" 2>&1; then echo "SURVIVED    - $1"; bad=1
  else echo "killed      - $1 ($(grep -c '^FAIL' "$M/out") checks red)"; fi; }
mutate "M20 echo left on"                 's/  stty -echo < \/dev\/tty\n//'
mutate "M21 the last account removable"   's/\[ "\$n" -ge 1 \] \|\| \{/true || {/'
mutate "M22 no final deny"                's/      printf .\\t\{"permit": "deny"\}\\n.\n//'
mutate "M54 stock entries kept by pwd-set" 's/    if entries \| grep -vqE "\$ENTRY"; then/    if false; then/'
mutate "M55 written in place"             's/tmp=\$\(mktemp "\$NDIR\/\.\$\{1##\*\/\}\.XXXXXX"\) \|\| return 1/tmp=$1/'
exit "$bad"
```

Expected: 5 `killed`.
- [ ] **Step 6: Commit** `feat(w18): mqtt-auth.sh writes NanoMQ password/ACL files atomically from the terminal; refuses empty, stock and weak lists`.

---

### Task 6: Broker config checker (`nanomq-conf-check.sh`)

**Files:**
- Create: `tests/hub/lockdown/nanomq-conf-check.sh`, `tests/hub/fixtures/lockdown/nanomq.stock.conf`, `tests/hub/fixtures/lockdown/nanomq.target.conf`
- Test: `tests/hub/lockdown-conf-check.test.sh`, `tests/hub/lockdown-conf-check.mutate.sh`

**Interfaces:**
- Produces: `nanomq-conf-check.sh [--conf F] [--pwd F] [--acl F] [--bind ADDR]`. Output: `ok   - KEY` or `FAIL - KEY: why` for the ten keys `allow_anonymous`, `no_match`, `deny_action`, `password-include`, `acl-include`, `password-file`, `acl-file`, `acl-users-match`, `bind` and `ws-listener`. Exit 0 iff all are ok, 1 otherwise, 2 on usage.

- [ ] **Step 1: Write the fixtures and the failing suite**

`tests/hub/fixtures/lockdown/nanomq.stock.conf`:
```text
# fixture: the listeners and auth blocks of public nanomq 0.23.1 etc/nanomq.conf (MIT)
listeners.tcp {
    bind = "0.0.0.0:1883"
}

# listeners.ssl {
# 	bind = "0.0.0.0:8883"
# }

listeners.ws {
    bind = "0.0.0.0:8083/mqtt"
}

auth {
    allow_anonymous = true
    no_match = allow
    deny_action = ignore
    
    cache = {
        max_size = 32
        ttl = 1m
    }
    
    # password = {include "/etc/nanomq_pwd.conf"}
    # acl = {include "/etc/nanomq_acl.conf"}
}
```

`tests/hub/fixtures/lockdown/nanomq.target.conf`:
```text
# fixture: spec 7.4's target blocks; @PWD@ and @ACL@ are replaced by the test
listeners.tcp {
    bind = "127.0.0.1:1883"      # Q1 = 2 (interim laptop bench): keep "0.0.0.0:1883"
}

auth {
    allow_anonymous = false
    no_match = deny
    deny_action = ignore
    cache = {
        max_size = 32
        ttl = 1m
    }
    password = {include "@PWD@"}
    acl = {include "@ACL@"}
}
```

`tests/hub/lockdown-conf-check.test.sh`:
```bash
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
```

- [ ] **Step 2: Run it and see it fail.**
- [ ] **Step 3: Write `tests/hub/lockdown/nanomq-conf-check.sh`**

```sh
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
```

- [ ] **Step 4: Run it and see it pass.** Expected: 26 `ok`, exit 0.
- [ ] **Step 5: Mutants**

`tests/hub/lockdown-conf-check.mutate.sh`:
```bash
#!/usr/bin/env bash
# lockdown-conf-check.mutate.sh: mutation check for lockdown-conf-check.test.sh (W-18). Exit 0 iff every mutant is killed.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT; bad=0; S=tests/hub/lockdown/nanomq-conf-check.sh
cp "$S" "$M/c.sh"; CC="$M/c.sh" bash tests/hub/lockdown-conf-check.test.sh > "$M/out" 2>&1 || { echo "BASELINE RED: the suite fails on the unmutated copy; fix it first"; exit 1; }
mutate() { cp "$S" "$M/c.sh"; perl -0pi -e "$2" "$M/c.sh"
  if cmp -s "$S" "$M/c.sh"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if CC="$M/c.sh" bash tests/hub/lockdown-conf-check.test.sh > "$M/out" 2>&1; then echo "SURVIVED    - $1"; bad=1
  else echo "killed      - $1 ($(grep -c '^FAIL' "$M/out") checks red)"; fi; }
mutate "M23 a commented include counts"   's/  \/\^\[\[:space:\]\]\*#\/ \{ next \}\n//'
mutate "M24 an empty list passes"         's/if \[ "\$\{n:-0\}" -lt 1 \]; then/if false; then/'
mutate "M44 stock entries pass"           's/elif \[ "\$\{other:-0\}" -gt 0 \]; then/elif false; then/'
mutate "M45 the final deny is not needed" 's/if \[ "\$last" = .\{"permit": "deny"\}. \]; then/if true; then/'
exit "$bad"
```

Expected: 4 `killed`.
- [ ] **Step 6: Commit** `feat(w18): nanomq-conf-check.sh catches every NanoMQ fail-open config (spec 3.5) before the broker is trusted`.

---

### Task 7: Anonymous-refused check (`mqtt-anon-check.sh`, PD7, spec V7/V8, N5)

**Files:**
- Create: `tests/hub/lockdown/mqtt-anon-check.sh`, `tests/hub/fixtures/lockdown-stub/mqtt/nanomq.cli` (its own directory: the `bin/` stubs fake `sleep`, which would make the settle waits not wait)
- Test: `tests/hub/lockdown-anon-check.test.sh`, `tests/hub/lockdown-anon-check.mutate.sh`

**Interfaces:**
- Produces: `mqtt-anon-check.sh --user USER --topic TOPIC [--host H] [--port P]`. It reads USER's password from `/dev/tty`. Exit codes: 0 PASS; 1 FAIL-OPEN; 2 INCONCLUSIVE (no positive control) or usage.
- The decision order: an anonymous message seen gives 1; a wrong-password message seen gives 1; the anonymous subscriber received the logged-in message (N5) gives 1; no logged-in control message gives 2; otherwise 0.

- [ ] **Step 1: Write the broker stub and the failing suite**

`tests/hub/fixtures/lockdown-stub/mqtt/nanomq.cli`:
```bash
#!/usr/bin/env bash
# Fake nanomq.cli broker for lockdown-anon-check.test.sh. $ST/mode: secure | open | wrongpw-open | anon-read-open | down.
# $ST/users: "user:password" lines. pub appends "topic|msg" to $ST/bus; sub prints its topic's messages until killed.
set -u
cmd=$1; shift; u=""; pw=""; t=""; m=""
while [ $# -gt 0 ]; do case "$1" in -h|-p) shift 2 ;; -u) u=$2; shift 2 ;; -P) pw=$2; shift 2 ;; -t) t=$2; shift 2 ;; -m) m=$2; shift 2 ;; *) shift ;; esac; done
echo "nanomq.cli $cmd user=${u:-ANON} pwgiven=$([ -n "$pw" ] && echo yes || echo no)" >> "$ST/calls"
mode=$(cat "$ST/mode"); known=no; good=no
if [ -n "$u" ] && grep -q "^$u:" "$ST/users"; then known=yes; grep -qxF "$u:$pw" "$ST/users" && good=yes; fi
allowed=no
case "$mode" in
  open) allowed=yes ;;
  secure) [ "$good" = yes ] && allowed=yes ;;
  wrongpw-open) [ "$known" = yes ] && allowed=yes ;;
  anon-read-open) { [ "$good" = yes ] || { [ -z "$u" ] && [ "$cmd" = sub ]; }; } && allowed=yes ;;
esac
[ "$allowed" = yes ] || { echo "connect failed: not authorized" >&2; exit 1; }
touch "$ST/bus"
if [ "$cmd" = pub ]; then echo "$t|$m" >> "$ST/bus"; exit 0; fi
echo $$ >> "$ST/sub.pids"; seen=0
while :; do n=$(wc -l < "$ST/bus"); if [ "$n" -gt "$seen" ]; then sed -n "$((seen + 1)),${n}p" "$ST/bus" | sed -n "s#^$t|##p"; seen=$n; fi; sleep 0.1; done
```

`tests/hub/lockdown-anon-check.test.sh`:
```bash
#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
X=$(realpath "${AC:-tests/hub/lockdown/mqtt-anon-check.sh}"); STUBS=$PWD/tests/hub/fixtures/lockdown-stub/mqtt   # its own dir: the bin/ stubs fake sleep
PW=$(head -c 48 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 32)
k() { # NAME MODE [typed password]: one run on a real pty; rc in NAME.rc, the whole terminal transcript in NAME.out
  local n=$1 st=$T/$1; mkdir -p "$st"; echo "$2" > "$st/mode"; echo "hu:$PW" > "$st/users"
  { sleep 1; printf '%s\n' "${3:-$PW}"; sleep 3; } |
    script -qec "env PATH='$STUBS:$PATH' ST='$st' HUBFW_SETTLE=0.5 dash '$X' --user hu --topic homeassistant/w18-test; echo \"rc=\$?\"" /dev/null > "$T/$n.out" 2>&1
  sed -n 's/.*rc=\([0-9]*\).*/\1/p' "$T/$n.out" | tail -1 > "$T/$n.rc"; }
rc() { cat "$T/$1.rc"; }
lint "$X"
k K1 secure;         check "K1 secure: rc 0" 0 "$(rc K1)"; has "K1 PASS" '^PASS' "$T/K1.out"
k K2 open;           check "K2 open broker: rc 1" 1 "$(rc K2)"; has "K2 FAIL-OPEN anonymous" 'FAIL-OPEN: an anonymous publish' "$T/K2.out"
k K3 down;           check "K3 broker down: rc 2" 2 "$(rc K3)"; has "K3 INCONCLUSIVE" 'INCONCLUSIVE' "$T/K3.out"; hasnt "K3 never PASS" '^PASS' "$T/K3.out"
k K4 wrongpw-open;   check "K4 any password works: rc 1" 1 "$(rc K4)"; has "K4 FAIL-OPEN wrong password" 'FAIL-OPEN: a wrong-password' "$T/K4.out"
k K9 anon-read-open; check "K9 anonymous reader: rc 1" 1 "$(rc K9)"; has "K9 FAIL-OPEN anonymous subscriber" 'FAIL-OPEN: an anonymous subscriber' "$T/K9.out"
k K10 secure x9typo; check "K10 maintainer mistyped the password: rc 2, not PASS" 2 "$(rc K10)"
for n in K1 K2 K4 K9; do hasnt "$n password never in the transcript" "$PW" "$T/$n.out"; done
setsid -w env PATH="$STUBS:$PATH" ST="$T/K1" dash "$X" --user hu --topic x < /dev/null > "$T/K6.out" 2>&1; check "K6 no terminal: rc 2" 2 $?
has "K6 says why (not a silent dash exit)" "maintainer's own terminal" "$T/K6.out"
env PATH="$STUBS:$PATH" ST="$T/K1" dash "$X" --user hu --topic 'frigate/#' < /dev/null > /dev/null 2>&1; check "K11 wildcard topic: rc 2" 2 $?
has "K8 the anonymous publish carries no login" '^nanomq.cli pub user=ANON pwgiven=no$' "$T/K1/calls"
sleep 0.5; alive=0; for p in $(cat "$T"/K*/sub.pids 2>/dev/null); do kill -0 "$p" 2>/dev/null && alive=$((alive + 1)); done
check "K7 no subscriber left running" 0 "$alive"
exit "$fail"
```

- [ ] **Step 2: Run it and see it fail.**
- [ ] **Step 3: Write `tests/hub/lockdown/mqtt-anon-check.sh`**

```sh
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
printf 'password for %s: ' "$USR" > /dev/tty
stty -echo < /dev/tty; trap 'stty echo < /dev/tty 2>/dev/null' EXIT INT TERM
IFS= read -r pw < /dev/tty; stty echo < /dev/tty; printf '\n' > /dev/tty
nonce=$(od -An -N6 -tx1 /dev/urandom | tr -d ' \n')
tmp=$(mktemp -d) || exit 2
trap 'stty echo < /dev/tty 2>/dev/null; kill "$a" "$b" 2>/dev/null; rm -rf "$tmp"' EXIT INT TERM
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
```

- [ ] **Step 4: Run it and see it pass.** Expected: 23 `ok`, exit 0 (about 25 s: real settle waits).
- [ ] **Step 5: Mutants**

`tests/hub/lockdown-anon-check.mutate.sh`:
```bash
#!/usr/bin/env bash
# lockdown-anon-check.mutate.sh: mutation check for lockdown-anon-check.test.sh (W-18). Exit 0 iff every mutant is killed.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT; bad=0; S=tests/hub/lockdown/mqtt-anon-check.sh
cp "$S" "$M/a.sh"; AC="$M/a.sh" bash tests/hub/lockdown-anon-check.test.sh > "$M/out" 2>&1 || { echo "BASELINE RED: the suite fails on the unmutated copy; fix it first"; exit 1; }
mutate() { cp "$S" "$M/a.sh"; perl -0pi -e "$2" "$M/a.sh"
  if cmp -s "$S" "$M/a.sh"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if AC="$M/a.sh" bash tests/hub/lockdown-anon-check.test.sh > "$M/out" 2>&1; then echo "SURVIVED    - $1"; bad=1
  else echo "killed      - $1 ($(grep -c '^FAIL' "$M/out") checks red)"; fi; }
mutate "M25 no positive control"            's/if ! grep -q "w18-auth-\$nonce" "\$tmp\/auth\.sub"; then/if false; then/'
mutate "M26 no anonymous publish"           's/^timeout 5 "\$CLI" pub -h "\$H" -p "\$P" -t "\$TOPIC" -m "w18-anon-\$nonce"[^\n]*\n//m'
mutate "M46 echo left on"                   's/stty -echo < \/dev\/tty; //'
mutate "M47 no anonymous reader (N5)"       's/if grep -q "w18-auth-\$nonce" "\$tmp\/anon\.sub"; then/if false; then/'
mutate "M48 no wrong-password leg"          's/if grep -q "w18-wrongpw-\$nonce" "\$tmp\/auth\.sub" "\$tmp\/anon\.sub"; then/if false; then/'
exit "$bad"
```

Expected: 5 `killed`.
- [ ] **Step 6: Commit** `feat(w18): mqtt-anon-check.sh, end-to-end anonymous/wrong-password refusal with a positive control (spec V7/V8)`.

---

### Task 8: Inventory sampler and validity-gated summary (spec §7.1, D13, PD9)

**Files:**
- Create: `tests/hub/lockdown/hub-port-sample.sh`, `tests/hub/lockdown/hub-port-summary.sh`, `tests/hub/fixtures/lockdown/ss.sample.txt`, `tests/hub/fixtures/lockdown-stub/exec/ssh-exec.sh`
- Test: `tests/hub/lockdown-inventory.test.sh`, `tests/hub/lockdown-inventory.mutate.sh`

**Interfaces:**
- Produces:
  - `hub-port-sample.sh OUTFILE [MINUTES]` (through `tests/hub/ssh-exec.sh`, `HUBFW_HUB_EXEC` and `HUBFW_SAMPLE_SLEEP` for tests);
  - `hub-port-summary.sh [--redact] OUTFILE EXPECTED_SAMPLES`. Exit 0 valid; 1 `INVALID` below 95 % coverage, with no peer table; 2 usage.

- [ ] **Step 1: Write the fixture, the exec stub and the failing suite**

`tests/hub/fixtures/lockdown/ss.sample.txt`:
```text
0 0 192.0.2.5:22 198.51.100.7:51234
0 0 192.0.2.5:8123 198.51.100.7:51300
0 0 192.0.2.5:8123 192.0.2.5:40000
0 0 [::ffff:127.0.0.1]:1883 [::ffff:127.0.0.1]:41000
0 0 [2001:db8::5]:8123 [2001:db8::9]:52000
0 0 [fe80::1%eth0]:22 [fe80::2%eth0]:53000
0 0 192.0.2.5:5000 198.51.100.8:1111
```

`tests/hub/fixtures/lockdown-stub/exec/ssh-exec.sh`:
```sh
#!/bin/sh
# Fake tests/hub/ssh-exec.sh for lockdown-inventory.test.sh. $ST/script: one "rc:fixture-file" line per call, in order.
n=$(( $(cat "$ST/n" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$ST/n"; echo "exec $*" >> "$ST/calls"
line=$(sed -n "${n}p" "$ST/script"); rc=${line%%:*}; f=${line#*:}
[ -n "$f" ] && [ "$rc" = 0 ] && cat "$f"; exit "${rc:-3}"
```

`tests/hub/lockdown-inventory.test.sh`:
```bash
#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
SA=tests/hub/lockdown/hub-port-sample.sh; SU=${SUM:-tests/hub/lockdown/hub-port-summary.sh}; F=$PWD/tests/hub/fixtures/lockdown
samp() { local n=$1 k=$2; mkdir -p "$T/$n"; : > "$T/$n/script"; shift 2; for l in "$@"; do echo "$l" >> "$T/$n/script"; done
  ST="$T/$n" HUBFW_HUB_EXEC=$PWD/tests/hub/fixtures/lockdown-stub/exec/ssh-exec.sh HUBFW_SAMPLE_SLEEP=0 dash "$SA" "$T/$n/out" "$k"; echo $? > "$T/$n.rc"; }
lint "$SA"; lint "$SU"
samp V1 1 "0:$F/ss.sample.txt"
has "V1 heartbeat rc=0" ' SAMPLE rc=0$' "$T/V1/out"
has "V1 IPv4 remote on 22" ' 22 remote 198\.51\.100\.7$' "$T/V1/out"; has "V1 self on 8123" ' 8123 self 192\.0\.2\.5$' "$T/V1/out"
has "V1 v4-mapped loopback on 1883" ' 1883 loopback ::ffff:127\.0\.0\.1$' "$T/V1/out"; has "V1 IPv6 remote on 8123" ' 8123 remote 2001:db8::9$' "$T/V1/out"
hasnt "V1 port 5000 is not sampled" ' 5000 ' "$T/V1/out"
samp V2 2 "3:" "0:$F/ss.sample.txt"; check "V2 dead master: heartbeat only" 1 "$(grep -c ' SAMPLE rc=3$' "$T/V2/out")"
check "V2 the dead minute adds no peer lines" 1 "$(grep -c ' 22 remote 198\.51\.100\.7$' "$T/V2/out")"
has "V3 the port list includes 8971" "8971" "$SA"
for i in $(seq 1 20); do echo "0:$F/ss.sample.txt"; done > "$T/full"; mapfile -t L < "$T/full"; samp Y1 20 "${L[@]}"
dash "$SU" "$T/Y1/out" 20 > "$T/Y1.sum"; check "Y1 full coverage: rc 0" 0 $?
has "Y1 coverage line" '^coverage 20/20 \(100%\)$' "$T/Y1.sum"; has "Y1 a peer row" '^20 22 198\.51\.100\.7$' "$T/Y1.sum"; has "Y1 1883 NONE SEEN" '^port 1883 NONE SEEN$' "$T/Y1.sum"
mapfile -t L < <(for i in $(seq 1 10); do echo "0:$F/ss.sample.txt"; done; for i in $(seq 1 10); do echo "3:"; done); samp Y2 20 "${L[@]}"
dash "$SU" "$T/Y2/out" 20 > "$T/Y2.sum"; check "Y2 half coverage: rc 1" 1 $?
has "Y2 INVALID" '^INVALID: coverage below 95%' "$T/Y2.sum"; hasnt "Y2 no peer table" '^[0-9]+ [0-9]+ ' "$T/Y2.sum"; hasnt "Y2 no NONE SEEN" 'NONE SEEN' "$T/Y2.sum"
has "Y4 the gap is reported" '^longest gap 10 samples$' "$T/Y2.sum"
dash "$SU" "$T/Y1/out" 40 > "$T/Y5.sum"; check "Y5 missing samples count as gaps: rc 1" 1 $?
has "Y5 the 20 samples that never ran are the longest gap" '^longest gap 20 samples$' "$T/Y5.sum"
dash "$SU" --redact "$T/Y1/out" 20 > "$T/Y3.sum"; hasnt "Y3 redact: no IPv4" '[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+' "$T/Y3.sum"; hasnt "Y3 redact: no IPv6" ':[0-9a-f]*:' "$T/Y3.sum"
has "Y3 redact: peer#1" ' peer#1$' "$T/Y3.sum"
dash "$SU" "$T/Y1/out" 0 > /dev/null 2>&1; check "Y6 expected 0 is a usage error" 2 $?
exit "$fail"
```

- [ ] **Step 2: Run it and see it fail.**
- [ ] **Step 3: Write both scripts**

`tests/hub/lockdown/hub-port-sample.sh`:
```sh
#!/bin/sh
# hub-port-sample.sh: W-18 inventory (spec 7.1, D13). READ-ONLY on the hub: once a minute, `ss` through the
# EXISTING ssh master only (tests/hub/ssh-exec.sh; never a new connection, D14). Runs on the laptop.
# Usage: M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> sh tests/hub/lockdown/hub-port-sample.sh OUTFILE [MINUTES]
# OUTFILE holds LAN peer addresses: keep it in a scratch dir, never in a repo. Read it with hub-port-summary.sh.
set -u
usage() { echo "usage: $0 OUTFILE [MINUTES]" >&2; exit 2; }
[ $# -ge 1 ] && [ $# -le 2 ] || usage
out=$1; n=${2:-1440}
case "$n" in ''|*[!0-9]*) usage ;; esac
EXEC=${HUBFW_HUB_EXEC:-tests/hub/ssh-exec.sh}; NAP=${HUBFW_SAMPLE_SLEEP:-60}
ports='22 443 1880 1883 3000 8083 8091 8123 8971 18555'
tmp=$(mktemp) || exit 1; trap 'rm -f "$tmp"' EXIT
i=0
while [ "$i" -lt "$n" ]; do
  ts=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  M7C_HUB_TIMEOUT=50 "$EXEC" exec 'ss -Htn state established' > "$tmp" 2> /dev/null; rc=$?
  echo "$ts SAMPLE rc=$rc" >> "$out"            # heartbeat: one per sample; only rc=0 samples count as coverage
  if [ "$rc" = 0 ]; then
    awk -v ts="$ts" -v ports="$ports" '
      BEGIN { k = split(ports, p, " "); for (j = 1; j <= k; j++) want[p[j]] = 1 }
      { lp = $3; sub(/.*:/, "", lp); if (!(lp in want)) next
        lh = $3; sub(/:[0-9]+$/, "", lh); gsub(/[][]/, "", lh)
        rh = $4; sub(/:[0-9]+$/, "", rh); gsub(/[][]/, "", rh)
        if (rh ~ /^(127\.|::1$|::ffff:127\.)/) cls = "loopback"
        else if (rh == lh) cls = "self"
        else cls = "remote"
        print ts, lp, cls, rh }' "$tmp" >> "$out"
  fi
  i=$((i + 1)); [ "$i" -lt "$n" ] && sleep "$NAP"
done
```

`tests/hub/lockdown/hub-port-summary.sh`:
```sh
#!/bin/sh
# hub-port-summary.sh: W-18 inventory summary with a validity gate (spec 7.1, D13). Runs on the laptop.
# Usage: sh tests/hub/lockdown/hub-port-summary.sh [--redact] OUTFILE EXPECTED_SAMPLES
# A dead master or a hub reboot gives rc!=0 heartbeats; below 95% coverage it says INVALID and prints NO peer table:
# an empty sample is never "no peers". --redact prints peer#N instead of addresses (for posting on a card).
set -u
red=no; [ "${1:-}" = --redact ] && { red=yes; shift; }
[ $# -eq 2 ] || { echo "usage: $0 [--redact] OUTFILE EXPECTED_SAMPLES" >&2; exit 2; }
case "$2" in ''|0|*[!0-9]*) echo "usage: EXPECTED_SAMPLES must be a positive whole number" >&2; exit 2 ;; esac
[ -r "$1" ] || { echo "hub-port-summary: cannot read $1" >&2; exit 2; }
awk -v want="$2" -v red="$red" -v ports='22 443 1880 1883 3000 8083 8091 8123 8971 18555' '
  $2 == "SAMPLE" { tot++; if ($3 == "rc=0") { ok++; run = 0 } else { run++; if (run > gap) gap = run } next }
  $3 == "remote" { key = $2 " " $4; c[key]++; seen[$2] = 1; if (!($4 in id)) id[$4] = ++nid }
  END {
    miss = want - tot; if (miss > gap) gap = miss
    pct = int(ok * 100 / want)
    printf "coverage %d/%d (%d%%)\nlongest gap %d samples\n", ok, want, pct, gap
    if (ok * 100 < 95 * want) { print "INVALID: coverage below 95%: no conclusion about peers"; exit 1 }
    for (k in c) { split(k, a, " "); peer = (red == "yes") ? "peer#" id[a[2]] : a[2]; printf "%d %s %s\n", c[k], a[1], peer | "sort -k1,1nr -k2,2n" }
    close("sort -k1,1nr -k2,2n")
    n = split(ports, p, " "); for (j = 1; j <= n; j++) if (!(p[j] in seen)) print "port " p[j] " NONE SEEN"
  }' "$1"
```

(`want`, not `exp`, for the expected count: `exp` is an awk builtin.)

- [ ] **Step 4: Run it and see it pass.** Expected: 28 `ok`, exit 0.
- [ ] **Step 5: Mutants**

`tests/hub/lockdown-inventory.mutate.sh`:
```bash
#!/usr/bin/env bash
# lockdown-inventory.mutate.sh: mutation check for lockdown-inventory.test.sh (W-18). Exit 0 iff every mutant is killed.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT; bad=0; S=tests/hub/lockdown/hub-port-summary.sh
SUM="$(realpath "$S")" bash tests/hub/lockdown-inventory.test.sh > "$M/out" 2>&1 || { echo "BASELINE RED: fix the suite first"; exit 1; }
mutate() { cp "$S" "$M/s.sh"; perl -0pi -e "$2" "$M/s.sh"
  if cmp -s "$S" "$M/s.sh"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if SUM="$M/s.sh" bash tests/hub/lockdown-inventory.test.sh > "$M/out" 2>&1; then echo "SURVIVED    - $1"; bad=1
  else echo "killed      - $1 ($(grep -c '^FAIL' "$M/out") checks red)"; fi; }
mutate "M27 no coverage gate"            's/if \(ok \* 100 < 95 \* want\)/if (0)/'
mutate "M49 missing samples not a gap"   's/miss = want - tot; if \(miss > gap\) gap = miss/miss = 0/'
mutate "M50 redact leaks the address"    's/peer = \(red == "yes"\) \? "peer#" id\[a\[2\]\] : a\[2\]/peer = a[2]/'
exit "$bad"
```

Expected: 3 `killed`.
- [ ] **Step 6: Commit** `feat(w18): inventory sampler via the existing master and a summary that never reads a dead sample as no peers`.

---

### Task 9: Health gate and fresh-SSH check (PD8, S6 visibility, S8)

**Files:**
- Create: `tests/hub/lockdown/hub-health.sh`, `tests/hub/lockdown/ssh-fresh-check.sh`, `tests/hub/fixtures/lockdown-stub/bin/journalctl`, `tests/hub/fixtures/lockdown-stub/bin/findmnt`, `tests/hub/fixtures/lockdown-stub/ssh/ssh`
- Modify: `tests/hub/fixtures/lockdown-stub/bin/systemctl` (add `is-failed`; Task 1's code above already contains it)
- Test: `tests/hub/lockdown-health.test.sh`, `tests/hub/lockdown-health.mutate.sh`

**Interfaces:**
- Produces:
  - `hub-health.sh` (no arguments, read-only; it runs through `ssh-exec.sh exec "$(cat …)"` without a copy). Exit 0 for OK or WARN, 1 for STOP.
  - STOP when: the kernel journal is unreadable; the journal is volatile (at most 1 boot listed, with uptime under 24 h); there is an undervoltage line in 24 h; the `rpi_volt` alarm is set; `/writable` is not rw; this boot has disk errors (ext4, I/O, read-only remount, `blocked for more than N seconds`, mmc timeout or error).
  - WARN when: uptime is under 30 min; the boot check failed; the shield is still up after 10 min.
  - `ssh-fresh-check.sh <HUB_SSH>`: exit 0 PASS, 1 FAIL, 2 usage.

- [ ] **Step 1: Write the stubs and the failing suite**

`tests/hub/fixtures/lockdown-stub/bin/journalctl`:
```sh
#!/bin/sh
# Fake journalctl for lockdown-health.test.sh: $ST/j.unreadable => rc 1, no output; --list-boots => $ST/j.boots;
# --since => $ST/j.k24 (last 24 h of kernel lines); otherwise this boot's kernel lines $ST/j.kb (-n 1 => first line).
echo "journalctl $*" >> "$ST/calls"
[ -e "$ST/j.unreadable" ] && exit 1
case " $* " in
  *" --list-boots "*) cat "$ST/j.boots" 2>/dev/null ;;
  *" --since "*) cat "$ST/j.k24" 2>/dev/null ;;
  *" -n 1 "*) head -n 1 "$ST/j.kb" 2>/dev/null ;;
  *) cat "$ST/j.kb" 2>/dev/null ;;
esac
```

`tests/hub/fixtures/lockdown-stub/bin/findmnt`:
```sh
#!/bin/sh
# Fake findmnt: prints $ST/mnt.opts for any query.
echo "findmnt $*" >> "$ST/calls"; cat "$ST/mnt.opts"
```

`tests/hub/fixtures/lockdown-stub/ssh/ssh`:
```sh
#!/bin/sh
# Fake ssh for lockdown-health.test.sh: logs argv; $ST/ssh.out is printed, $ST/ssh.rc is the exit code.
echo "ssh $*" >> "$ST/calls"; cat "$ST/ssh.out" 2>/dev/null; exit "$(cat "$ST/ssh.rc" 2>/dev/null || echo 0)"
```

`tests/hub/lockdown-health.test.sh`:
```bash
#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
X=$(realpath "${HH:-tests/hub/lockdown/hub-health.sh}"); Q=tests/hub/lockdown/ssh-fresh-check.sh; STUBS=$PWD/tests/hub/fixtures/lockdown-stub
hub() { # NAME: a healthy hub (up 2 days, persistent journal with 3 boots, rw disk, rpi_volt alarm 0, ufw on, shield down)
  local H=$T/$1; mkdir -p "$H/st" "$H/sys/class/hwmon/hwmon0" "$H/proc" "$H/etc/ufw"; : > "$H/st/calls"
  echo "172800.00 1000.00" > "$H/proc/uptime"; echo rpi_volt > "$H/sys/class/hwmon/hwmon0/name"; echo 0 > "$H/sys/class/hwmon/hwmon0/in0_lcrit_alarm"
  echo "Nov 19 kernel: Booting Linux" > "$H/st/j.kb"; : > "$H/st/j.k24"; printf ' -2 a\n -1 b\n  0 c\n' > "$H/st/j.boots"
  echo "rw,relatime" > "$H/st/mnt.opts"; echo ENABLED=yes > "$H/etc/ufw/ufw.conf"; touch "$H/st/xt.nft.4"; }
run() { local H=$T/$1; env PATH="$STUBS/bin:$PATH" ST="$H/st" HUBFW_SYS="$H/sys" HUBFW_PROC="$H/proc" HUBFW_UFW_ETC="$H/etc" dash "$X" > "$T/$1.out" 2>&1; echo $? > "$T/$1.rc"; }
rc() { cat "$T/$1.rc"; }
lint "$X"; lint "$Q"
hub E1; run E1; check "E1 healthy: rc 0" 0 "$(rc E1)"; has "E1 OK" '^verdict OK$' "$T/E1.out"
hub E2; echo "kernel: hwmon hwmon0: Undervoltage detected!" > "$T/E2/st/j.k24"; run E2; check "E2 undervoltage: rc 1" 1 "$(rc E2)"; has "E2 STOP undervoltage" '^verdict STOP:.* undervoltage' "$T/E2.out"
hub E3; echo 1 > "$T/E3/sys/class/hwmon/hwmon0/in0_lcrit_alarm"; run E3; has "E3 alarm: STOP" '^verdict STOP:.*undervoltage-alarm' "$T/E3.out"
hub E4; echo "ro,relatime" > "$T/E4/st/mnt.opts"; run E4; has "E4 read-only: STOP" '^verdict STOP:.*writable-not-rw' "$T/E4.out"
hub E5; echo "EXT4-fs error (device mmcblk0p4): bad" >> "$T/E5/st/j.kb"; run E5; has "E5 fs error: STOP" '^verdict STOP:.*disk-errors' "$T/E5.out"
hub E6; echo "600.00 10.00" > "$T/E6/proc/uptime"; run E6; check "E6 booted 10 min ago: rc 0" 0 "$(rc E6)"; has "E6 WARN" '^verdict WARN:.*booted-10-min-ago' "$T/E6.out"
hub E7; rm -r "$T/E7/sys/class/hwmon/hwmon0"; run E7; has "E7 no rpi hwmon: n/a" '^throttle-alarm n/a$' "$T/E7.out"; check "E7 n/a is not a STOP" 0 "$(rc E7)"
check "E8 the gate never writes" 0 "$(grep -vE '^[[:space:]]*#' "$X" | grep -cE '(>[[:space:]]*[^&/ ]|> *"|\b(rm|touch|mv|tee)\b|sed -i)' || true)"
hub E9; touch "$T/E9/st/j.unreadable"; run E9; check "E9 journal unreadable: rc 1" 1 "$(rc E9)"; has "E9 STOP unreadable" '^verdict STOP:.*journal-unreadable' "$T/E9.out"
hub E10; echo "  0 c" > "$T/E10/st/j.boots"; echo "36000.00 1.00" > "$T/E10/proc/uptime"; run E10; has "E10 volatile journal, up 10 h: STOP" '^verdict STOP:.*volatile-journal' "$T/E10.out"
hub E11; echo "INFO: task jbd2/mmcblk0p4:123 blocked for more than 120 seconds." >> "$T/E11/st/j.kb"; run E11; has "E11 hung disk: STOP" '^verdict STOP:.*disk-errors' "$T/E11.out"
hub E12; touch "$T/E12/st/unit.failed"; echo '-A INPUT -j HUB-BOOT' > "$T/E12/st/xt.nft.4"; run E12
has "E12 failed bootcheck and shield up: WARN" '^verdict WARN:.*bootcheck-failed.*shield-still-up' "$T/E12.out"; has "E12 shield line" '^shield up$' "$T/E12.out"
mkdir -p "$T/Q/st"; : > "$T/Q/st/calls"; q() { echo "$1" > "$T/Q/st/ssh.out"; echo "$2" > "$T/Q/st/ssh.rc"; ST="$T/Q/st" HUBFW_SSH="$STUBS/ssh/ssh" dash "$Q" hub-test > "$T/Q.out" 2>&1; echo $?; }
check "Q2 exact token: PASS rc 0" 0 "$(q fresh-ssh-ok 0)"; check "Q2 other output: rc 1" 1 "$(q 'fresh-ssh-ok extra' 0)"; check "Q2 ssh fails: rc 1" 1 "$(q '' 255)"
has "Q1 never multiplexed" 'ControlMaster=no -o ControlPath=none' "$T/Q/st/calls"; has "Q1 never a password prompt" 'PasswordAuthentication=no' "$T/Q/st/calls"
dash "$Q" > /dev/null 2>&1; check "Q3 no target: rc 2" 2 $?
exit "$fail"
```

- [ ] **Step 2: Run it and see it fail.**
- [ ] **Step 3: Write both scripts**

`tests/hub/lockdown/hub-health.sh`:
```sh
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
uv=$(journalctl -k --since -24h -q --no-pager 2>/dev/null | grep -ciE 'under-?voltage' || true); echo "undervoltage-24h $uv"
[ "${uv:-0}" -gt 0 ] && stop="$stop undervoltage"
ta=n/a
for h in "$SYS"/class/hwmon/*; do
  [ "$(cat "$h/name" 2>/dev/null)" = rpi_volt ] && ta=$(cat "$h/in0_lcrit_alarm" 2>/dev/null || echo n/a)
done
echo "throttle-alarm $ta"; [ "$ta" = 1 ] && stop="$stop undervoltage-alarm"
wr=$(findmnt -no OPTIONS /writable 2>/dev/null | cut -d, -f1); echo "writable ${wr:-unknown}"
[ "$wr" = rw ] || stop="$stop writable-not-rw"
de=$(journalctl -k -b -q --no-pager 2>/dev/null |
  grep -cE 'EXT4-fs error|I/O error|Remounting filesystem read-only|blocked for more than [0-9]+ seconds|mmc[0-9]+: .*(timeout|error)' || true)
echo "disk-errors-this-boot $de"; [ "${de:-0}" -gt 0 ] && stop="$stop disk-errors"
if systemctl is-failed --quiet hub-fw-lift.service 2>/dev/null; then bf=yes; warn="$warn bootcheck-failed"; else bf=no; fi
echo "bootcheck-failed $bf"
if iptables -C INPUT -j HUB-BOOT 2>/dev/null; then sh=up; [ "$up" -ge 10 ] && warn="$warn shield-still-up"; else sh=down; fi
echo "shield $sh"
if grep -qx 'ENABLED=yes' "$ETC/ufw/ufw.conf" 2>/dev/null; then ue=yes; else ue=no; fi; echo "ufw-enabled $ue"
[ "$up" -lt 30 ] && warn="$warn booted-${up}-min-ago"
if [ -n "$stop" ]; then echo "verdict STOP:$stop"; exit 1; fi
if [ -n "$warn" ]; then echo "verdict WARN:$warn"; exit 0; fi
echo "verdict OK"
```

`tests/hub/lockdown/ssh-fresh-check.sh`:
```sh
#!/bin/sh
# ssh-fresh-check.sh: W-18 "SSH still works" check after every HUB step. Run by the maintainer on the laptop, with
# their own ssh config: it opens a NEW, non-multiplexed connection (an existing master proves nothing).
# Usage: sh tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>    Exit: 0 PASS, 1 FAIL, 2 usage.
set -u
[ $# -eq 1 ] && [ -n "$1" ] || { echo "usage: $0 <HUB_SSH>" >&2; exit 2; }
out=$(timeout 60 "${HUBFW_SSH:-ssh}" -o ControlMaster=no -o ControlPath=none -o ConnectTimeout=10 \
  -o PasswordAuthentication=no -o KbdInteractiveAuthentication=no "$1" 'echo fresh-ssh-ok' 2>/dev/null)
if [ "$out" = fresh-ssh-ok ]; then echo "PASS fresh ssh"; exit 0; fi
echo "FAIL fresh ssh: a new connection did not log in (do NOT go on; if a revert timer is armed, let it run)"; exit 1
```

- [ ] **Step 4: Run it and see it pass.** Expected: 28 `ok`, exit 0.
- [ ] **Step 5: Mutants**

`tests/hub/lockdown-health.mutate.sh`:
```bash
#!/usr/bin/env bash
# lockdown-health.mutate.sh: mutation check for lockdown-health.test.sh (W-18). Exit 0 iff every mutant is killed.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
M="$(mktemp -d)"; trap 'rm -rf "$M"' EXIT; bad=0; S=tests/hub/lockdown/hub-health.sh
HH="$S" bash tests/hub/lockdown-health.test.sh > "$M/out" 2>&1 || { echo "BASELINE RED: fix the suite first"; exit 1; }
mutate() { cp "$S" "$M/h.sh"; perl -0pi -e "$2" "$M/h.sh"
  if cmp -s "$S" "$M/h.sh"; then echo "NOT APPLIED - $1"; bad=1; return; fi
  if HH="$M/h.sh" bash tests/hub/lockdown-health.test.sh > "$M/out" 2>&1; then echo "SURVIVED    - $1"; bad=1
  else echo "killed      - $1 ($(grep -c '^FAIL' "$M/out") checks red)"; fi; }
mutate "M28 undervoltage ignored"          's/\[ "\$\{uv:-0\}" -gt 0 \] && stop="\$stop undervoltage"/:/'
mutate "M51 unreadable journal ignored (S8)" 's/jr=no; stop="\$stop journal-unreadable"/jr=no/'
mutate "M52 volatile journal ignored (S8)" 's/then stop="\$stop volatile-journal[^"]*"; fi/then :; fi/'
mutate "M53 hung disk not an error (S8)"   's/\|blocked for more than \[0-9\]\+ seconds//'
exit "$bad"
```

Expected: 4 `killed`.
- [ ] **Step 6: Commit** `feat(w18): read-only hub health gate (journal visibility, undervoltage, read-only disk, hung disk, bootcheck/shield state) and fresh-ssh check`.

---

### Task 10: Operator runbook and its lint

**Files:**
- Create: `docs/w18-hub-lockdown-runbook.md`, `tests/hub/lockdown-runbook.test.sh`

**Interfaces:**
- Consumes: every script path and subcommand above.
- Produces: the runbook, in which each step is a `### <ID>. [<LABEL>] <title>` heading. The labels are `[LAPTOP]` (no hub contact), `[HUB]` (needs the maintainer's go; the orchestrator runs it through `tests/hub/ssh-exec.sh`, or the maintainer from a card), and `[HUB, maintainer only]` (passwords, recovery keys, editors: the maintainer's own terminal, `ssh -t`, never through the master and **never from a card or a `!` command**, S11). Every HUB step section contains three lines: `Run:` (the exact commands, in a code block), `Rollback:` (exact commands, or `none: read-only`) and `SSH check:`, which is always `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>` run by the maintainer, expecting `PASS fresh ssh`.

- [ ] **Step 1: Failing lint suite** (`tests/hub/lockdown-runbook.test.sh`). The awk rules R3, R6, R6b and R9 were run in the plan session against a sample runbook with one good and one bad case each: each flagged exactly its bad cases.
```bash
#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
R=docs/w18-hub-lockdown-runbook.md
has "R1 stop rule section" '^## Stop rule$' "$R"
check "R2 every step heading has a label" 0 "$(grep -E '^### [A-Z][A-Z0-9-]*\. ' "$R" | grep -vcE '^### [A-Z][A-Z0-9-]*\. \[(LAPTOP|HUB|HUB, maintainer only)\] ')"
check "R2b every ### heading is a step" 0 "$(grep -E '^### ' "$R" | grep -vcE '^### [A-Z][A-Z0-9-]*\. ')"
# R3: every HUB section has Rollback: and SSH check:
awk '/^### /{if(h&&!(r&&s))print id; id=$2; h=($0~/\[HUB/); r=s=0} /^Rollback:/{r=1} /^SSH check:/{s=1} END{if(h&&!(r&&s))print id}' "$R" > "$T/missing"
check "R3 HUB steps missing Rollback/SSH check" "" "$(cat "$T/missing")"
# R4: every tests/hub/lockdown/* path named exists
for p in $(grep -oE 'tests/hub/lockdown/[A-Za-z0-9._-]+' "$R" | sort -u); do check "R4 exists: $p" yes "$([ -e "$p" ] && echo yes)"; done
# R5: never a bare ufw disable, never iptables-restore, never flush-all as a command
check "R5 no bare 'ufw disable' command" 0 "$(grep -E '^\s*sudo ufw disable' "$R" | wc -l)"
check "R5 no restore/flush-all command" 0 "$(grep -E '^\s*(sudo )?(ip6?tables(-legacy)?-restore|.*ufw-init flush-all)' "$R" | wc -l)"
# R6 (N3): a secret-handling invocation only in a maintainer-only step. It matches invocations, not mentions; "sh" must not be
#   the tail of a file name, so a copy line ".../mqtt-anon-check.sh /root/hub-fw/..." does not match, but exec 'sh /root/...' does
check "R6 secret-handling commands only in maintainer-only steps" "" "$(awk '/^### /{m=($0~/maintainer only/)} /(^|[^.A-Za-z0-9_-])sh \/root\/hub-fw\/(mqtt-auth\.sh pwd-(init|set)|mqtt-anon-check\.sh)|head -c 24 \/dev\/urandom/&&!m{print NR}' "$R")"
# R6b (S11): a maintainer-only step never goes through the orchestrator's master; the card rule is written down
check "R6b no ssh-exec in maintainer-only steps" "" "$(awk '/^### /{m=($0~/maintainer only/)} m&&/ssh-exec\.sh/{print NR}' "$R")"
has "R6c the card rule" 'never from a Chim card or a `!` command' "$R"
# R9 (S4): every enable is preceded by ssh-allow in its own step
check "R9 every enable follows an ssh-allow in its step" "" "$(awk '/^### /{s=0} /ufw-guard\.sh ssh-allow/{s=1} /ufw-guard\.sh enable/&&!s{print NR}' "$R")"
# R7: hygiene: no private IPv4 literal, no email
check "R7 no private IPv4" 0 "$(grep -cE '\b(10\.[0-9]+\.[0-9]+\.[0-9]+|192\.168\.[0-9]+\.[0-9]+|172\.(1[6-9]|2[0-9]|3[01])\.[0-9]+\.[0-9]+)\b' "$R")"
check "R7 no email" 0 "$(grep -cE '[A-Za-z0-9._-]+@[A-Za-z0-9-]+\.[A-Za-z]' "$R")"
# R8: the health gate opens every change phase, and every unfilled-placeholder warning is present
check "R8 health gate before B1, U1, U3, U6, F3 (N4)" 5 "$(grep -cE '^Gate: run H0 first' "$R")"
has "R8 placeholder warning" "Never paste a line that still has" "$R"
exit "$fail"
```
- [ ] **Step 2: Run it and see it fail** (no runbook yet).
- [ ] **Step 3: Write the runbook.** The steps, in this order, each with the fields above. The commands are the spec §8 ones, except where noted:
  - `## Stop rule`. Do not start or continue a HUB change step when:
    - H0 says `verdict STOP`;
    - the fresh SSH check fails;
    - a step's check fails (run its rollback, then stop);
    - the hub rebooted since the step started;
    - the maintainer has not said go for **this** step.
    
    STOP from H0 is the maintainer's to override, explicitly, for that step only. That includes S8's `journal-unreadable` and `volatile-journal`, which mean H0 cannot see the power history it checks. Recommend fixing the power supply first (new fact).
  - `## Who runs what`: the labels above, and the S11 rule verbatim: "A maintainer-only step never runs from a Chim card or a `!` command: both print into an agent's transcript." The orchestrator's command form is `M7C_HUB_SOCK=… M7C_HUB_TARGET=… bash tests/hub/ssh-exec.sh exec '<cmd>'`. The maintainer's form is `ssh -t -o ControlMaster=no -o ControlPath=none <HUB_SSH> '<cmd>'`.
  - **H0 [HUB] health gate** (read-only, no copy): `bash tests/hub/ssh-exec.sh exec "$(cat tests/hub/lockdown/hub-health.sh)"`. It opens every phase: each of B1, U1, U3, U6 and F3 (N4) starts with the line `Gate: run H0 first; STOP means stop.`
  - **P0 [HUB, maintainer only]**: spec P0.
  - **P1a–P1i [HUB]**: spec P1a–P1i. P1i (Amendment 1) checks the shape of the SSH allow that `bootcheck`'s `ssh_live` matches. If the shape differs, stop, and adjust `ssh_live` in the spec and the repo first.
  - **P2 [LAPTOP]**: the owner questions (spec P2), answered through the orchestrator.
  - **P3 [HUB] inventory re-run**: `bash tests/hub/lockdown/hub-port-sample.sh <scratch>/w18-sample.txt 1440` in the background; then **P3s [LAPTOP]** `bash tests/hub/lockdown/hub-port-summary.sh --redact <scratch>/w18-sample.txt 1440`. An `INVALID` result is not a pass: re-run after the gap. The outfile stays in a scratch directory, never in a repo.
  - **P4 [HUB]**: spec P4, plus `command -v nanomq.cli`.
  - **B0 [HUB]**: spec B0 backups. **RB-B**: spec RB-B.
  - **B1 [HUB] copy the broker scripts**, preceded by the Gate line. For each of `mqtt-auth.sh`, `nanomq-conf-check.sh` and `mqtt-anon-check.sh`: `bash tests/hub/ssh-exec.sh put tests/hub/lockdown/<f> /root/hub-fw/<f>`. Expected: `PUT OK … sha256 …`. Rollback: `rm /root/hub-fw/<f>`.
  - **B2 [HUB, maintainer only] accounts.** Run `sudo sh /root/hub-fw/mqtt-auth.sh pwd-init <MQTT_USER_FRIGATE>`, then `pwd-set <MQTT_USER_HA>`, then `pwd-set <MQTT_USER_PROBE>`. Each prompts twice. The values come from spec B1's generator line, which is part of **this** maintainer-only step (S11), run at the same terminal; they go into the maintainer's password manager.
  - **B3 [HUB] ACL**: `sudo sh /root/hub-fw/mqtt-auth.sh acl --frigate <MQTT_USER_FRIGATE> --ha <MQTT_USER_HA> --probe <MQTT_USER_PROBE>`.
  - **B4 [HUB, maintainer only] auth on**: spec B4 (the `sudo nanomq.conf` editor, which restarts the broker on save).
  - **B5 [HUB] lint**: `sudo sh /root/hub-fw/nanomq-conf-check.sh` (Q1 = 2: `--bind 0.0.0.0:1883`). Any FAIL: RB-B now.
  - **B6 [HUB, maintainer only] V7/V8 end-to-end**: `sudo sh /root/hub-fw/mqtt-anon-check.sh --user <MQTT_USER_PROBE> --topic probe/x`. Only exit 0 passes; 1 → RB-B now; 2 → fix the control, never proceed. Then spec V8's ACL check and V9.
  - **B7 [HUB] remove the probe**: `pwd-remove <MQTT_USER_PROBE>` and `acl` without `--probe`, then `sudo snap restart nanomq`, then B5 again.
  - **B7b [HUB, maintainer only] re-check without the probe**: `sudo sh /root/hub-fw/mqtt-anon-check.sh --user <MQTT_USER_HA> --topic homeassistant/w18-test`. The pass rule is as in B6.
  - The rollback steps are headed `### RB-B. [HUB] …`, `### RB-U. [HUB] …` and so on. Each one's own `Rollback:` line reads `none: this is the rollback`.
  - **B8 [HUB, maintainer only] clients**: spec B7.
  - **U0 [HUB]**: spec U0.
  - **U1 [HUB] copy the guard, shield and units**, preceded by the Gate line, using `ssh-exec.sh put`:
    - to `/root/hub-fw/`: `ufw-guard.sh`, `hub-fw-shield.sh`;
    - to `/etc/systemd/system/`: `hub-ufw-guard.service`, `hub-fw-shield.service`, `hub-fw-lift.service`;
    - then `exec 'chmod 0644 /etc/systemd/system/hub-ufw-guard.service /etc/systemd/system/hub-fw-shield.service /etc/systemd/system/hub-fw-lift.service && systemctl daemon-reload && systemctl enable hub-ufw-guard.service hub-fw-shield.service hub-fw-lift.service && cp -a /var/snap/ufw/current/etc /root/hub-fw/ufw-etc.pre-w18 && sync && sh /root/hub-fw/ufw-guard.sh status'` (the `sync` is N8).
    - Rollback: `systemctl disable` the three units, `rm` them, `daemon-reload`.
    - Note: the shield acts only at the next boot (U6), and the lift unit only after a boot.
  - **U2 [HUB] hold refreshes**: `sudo snap refresh --hold=3h`. Rollback: `--unhold`.
  - **U3 [HUB] arm, then edit**, preceded by the Gate line:
    1. `sudo sh /root/hub-fw/ufw-guard.sh arm`;
    2. spec §7.5 B, A (exactly one routed line, D16), C, D, E, with spec §7.5's placeholder-fill rule quoted verbatim ("Never paste a line that still has `<…>` in it." and the `sed`/`grep -c '<'` check);
    3. `sudo sh /root/hub-fw/ufw-guard.sh ssh-allow`;
    4. `sudo ufw reload`, which loads the edited `before*.rules` now, under the timer;
    5. `sync`.
    
    For the inactive case, use spec U3's enable branch: `ufw-guard.sh ssh-allow`, then `ufw-guard.sh enable` (S4; R9 checks it). Rollback: automatic at 600 s, or `ufw-guard.sh revert` by hand. The spec U3 restore block applies, with its `ssh-allow` before `enable`. `ufw reload` rewrites `ufw.conf` twice in place (N7): a power cut there fails open, and `confirm`'s persisted check refuses it.
  - **U4 [HUB, maintainer only] check and confirm**:
    1. V4 from each home network, and a phone opening HA;
    2. a **new** connection: `ssh -t -o ControlMaster=no -o ControlPath=none <HUB_SSH> 'sudo sh /root/hub-fw/ufw-guard.sh confirm'`.
    
    Expected: `confirmed: …`. `opened before the change` or `older than the last firewall change` means the session was not fresh (S5): open a new one. `persisted rules incomplete` means do nothing, and the timer reverts.
  - **U5 [HUB]**: V2 (plus `sudo sh /root/hub-fw/hub-fw-shield.sh status`: `down` before the first reboot), V5, V10 and V12.
  - **U6 [HUB] reboot rehearsal**, preceded by the Gate line:
    1. `sudo sh /root/hub-fw/ufw-guard.sh arm && sudo reboot`;
    2. after 2 min, the maintainer runs a fresh session with V6, `sudo journalctl -b -u hub-fw-shield -u hub-fw-lift -u hub-ufw-guard --no-pager`, and `sudo sh /root/hub-fw/hub-fw-shield.sh status`. Expected: the shield was up and is now `down`; the lift logged `bootcheck: ok`; the revert timer is listed;
    3. confirm as in U4.
    
    If no login is possible within 10 min of boot, wait: the revert runs at 600 s. If the boot check kept the shield, SSH works: debug with `status`.
  - **U7 [HUB]**: `sudo snap refresh --unhold`.
  - **RB-U [HUB]**: spec RB-U, plus `sudo sh /root/hub-fw/hub-fw-shield.sh lift; sudo systemctl disable hub-fw-shield.service hub-fw-lift.service`.
  - **F1–F8 [HUB]**: the spec §8.4 fallback; F3 starts with the Gate line (N4). First disable the shield and lift units (the fallback unit is already ordered before the network), and copy with `ssh-exec.sh put`. The `hub-fw.sh` settings are filled on the laptop in a scratch copy, never in the repo.
- [ ] **Step 4: Run it and see it pass.** Run: `bash tests/hub/lockdown-runbook.test.sh`. Expected: all `ok`.
- [ ] **Step 5: Commit** `docs(w18): operator runbook — LAPTOP/HUB labels, stop rule (health gate), rollback and fresh-SSH check on every hub step`.

---

### Task 11: Whole-branch sweep

- [ ] **Step 1: All suites and all mutants under the lock**

```bash
flock -w 3600 /tmp/claude-1000/chim-suites.lock bash -c '
  for t in tests/hub/lockdown-*.test.sh; do echo "== $t"; bash "$t" | grep -E "^FAIL" ; bash "$t" > /dev/null || exit 1; done
  for m in tests/hub/lockdown-*.mutate.sh; do echo "== $m"; bash "$m" || exit 1; done
  for t in tests/*.test.sh tests/*/*.test.sh; do bash "$t" > /dev/null || { echo "RED $t"; exit 1; }; done'
```
Expected: no `FAIL`, no `BASELINE RED`, and every mutant `killed`: 56 across the eight mutation scripts (guard 26, shield 6, fallback 3, mqtt-auth 5, conf-check 4, anon-check 5, inventory 3, health 4; numbers M1–M56, some retired), and no `RED`.

- [ ] **Step 2: Hygiene, without writing any name into the repo**

```bash
F=$(git diff --name-only origin/main...HEAD)
git grep -n -i -F "$(git config user.name | awk '{print $1}')" -- $F; echo "name hits: $?"        # expected 1 (no hits)
git grep -nE '\b(10\.[0-9]+\.[0-9]+\.[0-9]+|192\.168\.[0-9]+\.[0-9]+|172\.(1[6-9]|2[0-9]|3[01])\.[0-9]+\.[0-9]+)\b' -- $F; echo "private IPv4 hits: $?"   # expected 1
git grep -nE '\b(he|him|his|she|her)\b' -- docs/w18-hub-lockdown-runbook.md tests/hub/lockdown; echo "pronoun hits: $?"   # expected 1
git log --format=%B origin/main..HEAD | grep -i -F "$(git config user.name | awk '{print $1}')"; echo "commit-message name hits: $?"   # expected: only 7cab51a's, which is reported, not rewritten
```

- [ ] **Step 3: Report.** Report the head commit, every suite's result and mutant count, the hygiene output, and the open items: the 7cab51a reword; every UNVERIFIED hub fact the runbook checks first (P1h, P1i, the rpi hwmon path, the `sshd-session` name on Core 26, `nanomq.cli` presence).

---

## HUB steps are not tasks

No task above contacts the hub. After the branch review and merge, the runbook is executed step by step. Each HUB step needs the maintainer's direct go. The orchestrator runs it through the shared master, or the maintainer runs it from a card. The orchestrator reports each step's actual output (spec §9's V-numbers) on the W-18 card before asking for the next go. Order (spec D14, §10): H0 → P0–P4 → P3 inventory re-run (24 h) → B0–B8 → U0–U7, with the fallback F1–F8 only if P1h, P1i or U3 force it.

## What this plan could not verify (no hub access, by rule)

- That `sshd-session` (OpenSSH ≥ 9.8) or `sshd` is the per-connection process name on the hub's Core 26. `conn_id` accepts both. The first U4 confirm proves it, because `none` would refuse.
- The exact `iptables-legacy -S` shape of the hub's 22/tcp ufw rule (P1i checks it before U3).
- The `rpi_volt` hwmon path and alarm file (`hub-health.sh` prints `n/a` if it is absent).
- That a `DefaultDependencies=no`, `Before=network-pre.target` unit can run the base's `iptables` on Core 26 before the network (spec §15 lists the same gap for the fallback). U6 is the test, and every failure mode is fail-open or SSH-only.
- That `ufw reload` on rev 658 reloads `before*.rules` (read in ufw 0.36.2 source as a stop and start of the rule files; not executed).
- `nanomq.cli` being the snap's app name on the hub (P4 checks it).
- *(fix wave 1)* That the stubs model the hub's tools faithfully. They are written from public source and docs: ufw 0.36.2, nanomq_cli 0.23.1, iproute2 `ss`, systemd and journalctl. The hub's own output is first seen in P1–P4 and U3–U6.
