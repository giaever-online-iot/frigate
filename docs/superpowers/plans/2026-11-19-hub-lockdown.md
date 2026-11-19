# W-18 Hub Lockdown Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build, as offline-tested repo files, everything the maintainer needs to lock down the hub. That is: the ufw lock-out guard with its boot units, a boot shield, the fallback firewall script, the NanoMQ password/ACL generator, the config checker and the anonymous-refused check, the inventory sampler and the health gate. Then write the operator runbook that applies them, step by step, each step labelled LAPTOP or HUB.

**Architecture:** Every hub artifact is a small POSIX `sh` script or a systemd unit under `tests/hub/lockdown/`, next to the existing hub tools (`tests/hub/ssh-exec.sh` and the others). Each one gets a hermetic `tests/hub/lockdown-*.test.sh` suite that runs it under `dash` against PATH stubs and a fake filesystem root, plus a `*.mutate.sh` that breaks each safety decision and must turn the suite red. No worker touches the hub. The runbook (`docs/w18-hub-lockdown-runbook.md`) is the only bridge to the hub, and every HUB step in it needs the maintainer's direct go.

**Tech Stack:** POSIX sh (dash, as on Ubuntu Core), systemd units, the ufw snap rev 658 (legacy iptables 1.6.0), the base's `iptables` (nf_tables front end), NanoMQ 0.23.1 (`nanomq.cli`), bash for the test suites, shellcheck 0.9, util-linux `script`/`setsid` for the terminal tests.

**Spec:** `docs/superpowers/specs/2026-11-13-hub-lockdown-design.md` (revision 2, approved by the maintainer on 2026-11-19, commit `81e4203`). Read §3.5, §3.7, D8, D9–D12, D16, D17, §7 and §8 before any task. Section numbers below refer to it.

## Global Constraints

- **No worker touches the hub.** No SSH, no key file, no camera, no hub command, not even a read-only one (spec D14 and the project rule). Every HUB step lives only in the runbook. It needs the maintainer's direct go, and it is run by the orchestrator through the shared SSH master (`tests/hub/ssh-exec.sh`) or by the maintainer from a card.
- **Public repo hygiene.** No real address, hostname, credential, camera detail, or the maintainer's name or pronouns in any file or commit message. Write "the maintainer". Placeholders are the spec's (`<HUB_SSH>`, `<LAN_CIDR_1>`, `<LAN_CIDR_2>`, `<FRIGATE_HOST>`, `<MQTT_USER_*>`). Test fixtures use only documentation ranges: `192.0.2.0/24`, `198.51.100.0/24`, `2001:db8::/32` and `fe80::/10`.
- **Passwords are typed by the maintainer only.** They never appear in the repo, the plan, a log, a test transcript or a chat. A script that handles a password reads it from the controlling terminal with echo off, never prints it, and refuses to run without a terminal, so it cannot run through the orchestrator's master.
- **Hub scripts are POSIX sh.** They run with `sh` (dash) as root from `/root/hub-fw/`. Every one passes `sh -n` and `shellcheck --severity=warning -s sh`. Tests are bash, in the style of `tests/hub/ssh-exec.test.sh` (`check`/`has`/`hasnt`, `ok   -`/`FAIL -` lines, exit 1 on any FAIL).
- **Never** `iptables-restore` a saved table, in either backend. Never touch `DOCKER*`, `nat`, `mangle` or `raw`. Never `ufw-init flush-all`. Never a bare `sudo ufw disable` to back out (spec D3, D8, R17).
- **Revert window: `REVERT_SECONDS=600`.** Revert unit `hub-ufw-revert` (fallback: `hub-fw-revert`). Marker: `/root/hub-fw/armed`.
- **Hub paths:** `/root/hub-fw/` (scripts, marker, backups), `/etc/systemd/system/` (units), `/var/snap/ufw/current/etc/` (ufw config), `/var/snap/nanomq/current/` (broker config), `/snap/bin/ufw`.
- **Test overrides** come only from environment variables named `HUBFW_*`. On the hub, `sudo` resets the environment, so the defaults always apply there. Overrides never change what a script does, only where it looks.
- **Heavy runs** (the full sweep, all mutants) go under `flock -w 3600 /tmp/claude-1000/chim-suites.lock`.
- **Do not push.** Before any push, commit `7cab51a` on the spec branch must be reworded, because its message contains a name. That is the controller's call, and no task rewrites history.

## Plan decisions (beyond the spec; each one has a reason)

The spec is approved. These choices go beyond it, or correct it. The controller decides whether any of them needs a spec amendment (PD2 and PD3 change spec text: D2 "only ufw commands" and R15 "the boot window is accepted").

- **PD1. Files live in `tests/hub/lockdown/`, tests in `tests/hub/lockdown-*.test.sh`.** *Reason:* the existing hub tools live in `tests/hub/`. CI's `lint-test.yml` already runs `tests/*/*.test.sh`, so the suites run in CI without a workflow change. CI's shellcheck covers only `tests/*.sh`, so each suite shellchecks its own scripts.
- **PD2. The SSH allow also goes into ufw's `before.rules`/`before6.rules` (`ufw-guard.sh ssh-allow`).** *Reason, verified in public ufw 0.36.2 source (`src/util.py`, `close_files`):* ufw rewrites `user.rules` **in place** with `shutil.copy`, with no rename and no fsync. With the hub's unclean power loss (new fact, 17 and 18 Nov), a truncated `user.rules` at boot means ufw loads `before.rules` and sets `INPUT DROP`, with **no SSH allow**: a lock-out with no armed timer. `before.rules` is never rewritten by a `ufw` command. It loads as one atomic `iptables-restore` together with the `ESTABLISHED` accept. An admin-edited file is kept across ufw refreshes (spec §3.7 (1)). The edit itself is atomic (temporary file in the same directory, `sync`, `mv`).
- **PD3. A boot shield closes the boot window, and a boot check verifies ufw after every boot.**
  - *The shield:* `hub-fw-shield.service`, ordered `DefaultDependencies=no`, `Before=network-pre.target`, the ordering of spec §7.3. It builds a `HUB-BOOT` chain in the base's front end (nf_tables): loopback, `ESTABLISHED,RELATED`, ICMPv6, DHCP/DHCPv6 replies, **TCP 22 from any source**, then DROP. The `INPUT` jump is inserted only after the chain is complete and verified.
  - *The boot check:* `hub-fw-lift.service`, `After=snap.ufw.srv.service`, runs `ufw-guard.sh bootcheck`. It lifts the shield only when ufw is off, or when ufw loaded its base rules **and** an SSH allow in both families. Otherwise it reverts ufw and **keeps** the shield, so the hub comes up SSH-only.
  - *Reason:* the brief requires that "persistent rules apply before any service listens", and that a reboot never leaves the default drop without the SSH allow. ufw alone loads after `network.target` (spec R15). Every failure mode of the shield is safe: a partial build has no jump (fail-open, as today), and a lift that never runs leaves SSH plus the tunnel working.
- **PD4. The guard's state writes are explicit and durable.**
  - The marker is written to a temporary file, `sync`ed, renamed, `sync`ed again and read back **before** the timer is armed. A marker that cannot be written refuses the change.
  - Marker removal is followed by `sync`.
  - *Reason:* spec §7.6 `arm()` runs `touch` inside `if ! arm`, where POSIX suspends `set -e`. A failed write (the disk stopped taking writes for about 2 h 40 min on 18 Nov) is therefore ignored: the timer is armed and ufw changed, but no marker exists, so a reboot does not re-arm the revert.
- **PD5. `confirm` enforces the fresh connection itself, and checks what is on disk.**
  - The guard finds its nearest `sshd`/`sshd-session` ancestor and records `pid:starttime` in the marker at `arm`/`enable`. `confirm` refuses from the same connection: a multiplexed `ControlMaster` channel shares one server-side process. It also refuses from no SSH connection at all.
  - After `sync`, `confirm` also refuses if `user.rules`/`user6.rules` do not end in `COMMIT`, or if `ufw.conf` lacks `ENABLED=yes`.
  - *Reason:* the spec relies on the operator remembering the fresh session (D8). The persisted check catches PD2's truncation while the timer can still revert it.
- **PD6. The password file is written by `mqtt-auth.sh` from the terminal**, not in an editor. The write is atomic and mode 0600. The script refuses an empty account list, a weak or stock entry, and a missing terminal. *Reason:* NanoMQ fails open on an empty or unloadable list (spec §3.5), and a half-written file is exactly that. The editor path also left swap files (spec B2).
- **PD7. The anonymous-refused check is a script, `mqtt-anon-check.sh`.**
  - It reads the control account's password from the terminal, puts a nonce in each message, and needs a positive control.
  - Exit codes: 0 = PASS, 1 = FAIL-OPEN, 2 = INCONCLUSIVE, never PASS without the control.
  - *Reason:* spec V7 after B6 would type the HA password on the command line (shell history). Residual risk: the password is in `nanomq.cli`'s argv for at most 15 s on a root-only device. `nanomq_cli` 0.23.1 has no password-file option (verified in its public `client.c`: `-u/--user`, `-P/--password`).
- **PD8. A read-only health gate (`hub-health.sh`) runs before every HUB change. Its STOP verdict is the runbook's stop rule.** *Reason:* the new fact. Five unclean restarts in six days, `Undervoltage detected` (18 Nov 19:50 UTC, 17 Nov 17:12 UTC), and the disk not taking writes for about 2 h 40 min after the 18 Nov event. A change window with a reboot or a dead disk in it is the one state the guard cannot fully cover.
- **PD9. The inventory sampler goes through `tests/hub/ssh-exec.sh`** (the existing master only, never a new connection). A summary refuses to report peers when coverage is under 95 %, and `--redact` hides addresses for posting. *Reason:* D14, and the spec's own warning that an empty sample is not "no peers". The hub's reboots now make gaps likely.
- **PD10. The fallback (`hub-fw.sh`, spec §7.2/§7.3) is built and tested now.** *Reason:* P1h, the check that can force the fallback, is still open (spec H15 table). If it forces the fallback, the fallback is then needed at once, mid-runbook.

## Review Focus

1. **Power loss between `arm` and `confirm`.** Expected: after the reboot, the marker is there and the boot guard re-arms the revert. Tests: Task 2 H2 (sync and marker before `systemd-run`) and H13 (reboot simulation).
2. **A truncated `user.rules` at boot.** Expected: SSH is still reachable. Tests: Task 2 H17/H18 (SSH allow in `before.rules`, written atomically), and Task 3 B3/B6 (boot check with the SSH allow missing or the user rules not loaded).
3. **`confirm` typed in the arming session or in a multiplexed one.** Expected: refused. Test: Task 2 H4/H4b.
4. **A NanoMQ password list that is empty, stock or not loaded.** Expected: never written; caught by the checker; caught end-to-end. Tests: Task 5 A7/A6, Task 6 C-empty/C-commented, Task 7 K2.
5. **Inventory coverage gaps from a dead master or a hub reboot.** Expected: the summary says INVALID, never "no peers". Test: Task 8 Y2.

---

## File structure

| File | Responsibility | Task |
|---|---|---|
| `tests/hub/lockdown-lib.sh` | shared test helpers (`check`, `has`, `hasnt`, `before`, `lint`, `proc`) | 1 |
| `tests/hub/fixtures/lockdown-stub/bin/*` | stubs: `xt` (iptables emulator; symlinked as `iptables`, `ip6tables`, `iptables-legacy`, `ip6tables-legacy` and the four `*-save`), `ufw`, `systemctl`, `systemd-run`, `sync`, `sleep`, `journalctl`, `findmnt`, `nanomq.cli`, `ssh` | 1 (+3, 7, 9) |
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
cd /home/joachimmgg/Development/giaever-online-iot/frigate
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

### Task 1: Lock-out guard baseline (spec §7.6) with the lock-out tests

**Files:**
- Create: `tests/hub/lockdown-lib.sh`, `tests/hub/fixtures/lockdown-stub/bin/{xt,ufw,systemctl,systemd-run,sync,sleep}` plus symlinks to `xt`, `tests/hub/fixtures/lockdown/{before.rules,before6.rules}`
- Create: `tests/hub/lockdown/ufw-guard.sh`
- Test: `tests/hub/lockdown-guard.test.sh`, `tests/hub/lockdown-guard.mutate.sh`

**Interfaces:**
- Produces: `ufw-guard.sh enable|arm|confirm|revert|status`, with exit codes and messages exactly as in spec §7.6. Env overrides (tests only): `HUBFW_DIR` (default `/root/hub-fw`), `HUBFW_UFW` (`/snap/bin/ufw`), `HUBFW_UFW_ETC` (`/var/snap/ufw/current/etc`), `HUBFW_SELF` (`$HUBFW_DIR/ufw-guard.sh`, the path the timer runs). Internal functions later tasks extend: `ufw_active`, `loaded_ok`, `docker_fwd`, `arm`, `revert`, `record`.
- Produces (test infrastructure): stub state lives in `$ST`, and every stub appends `<name> <args>` to `$ST/calls`.
  - `xt` keeps one rule file per view and family, `$ST/xt.<nft|legacy>.<4|6>`, with lines `-P C POL`, `-N C` and `-A C …`. It supports `-w` (ignored), `-N`, `-F`, `-X`, `-A`, `-I C 1`, `-D`, `-C`, `-S [C]`, `-P` and the `*-save` forms (`*filter`, `:C POL [0:0]`, rules, `COMMIT`).
  - `xt` injects failures with `$ST/xt.fail-after=N`: the (N+1)th mutating call and every later one exit 1 without effect.
  - `ufw` keeps its state in `$ST/ufw.enabled`. Flags: `ufw.enable-fails`, `ufw.disable-fails`, `ufw.no-base` (no ESTABLISHED line), `ufw.no-ssh` (no `--dport 22` user rule), `ufw.truncate-user` (write `user.rules` without `COMMIT`).
  - `systemd-run` writes everything after the options to `$ST/timer.cmd`, records `marker=yes|no` (whether `$HUBFW_DIR/armed` exists at that moment) in `$ST/calls`, and creates `$ST/timer.active` unless `systemd-run.fails` is set.
  - `systemctl`: `is-active --quiet X.timer` tests `$ST/timer.active`. `stop` removes it, but first runs `timer.cmd` if `$ST/fire-on-stop` exists (the race in spec §7.6).
  - `sync` and `sleep` only log.

- [ ] **Step 1: Write the test library and the failing lock-out suite**

`tests/hub/lockdown-lib.sh` (sourced, bash):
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
live_ok() { # NAME RULEFILE CHAIN: if INPUT jumps to CHAIN, CHAIN must accept tcp/22 before its DROP (used by Tasks 3 and 4)
  grep -qx -- "-A INPUT -j $3" "$2" || return 0
  local v; v=$(awk -v c="$3" '$1=="-A" && $2==c && /--dport 22 -j ACCEPT$/{s=1} $0=="-A " c " -j DROP"{print (s ? "ssh-before-drop" : "DROP-WITHOUT-SSH"); exit}' "$2")
  check "$1: live jump to $3 in ${2##*/} has SSH before DROP" ssh-before-drop "${v:-no-drop}"; }
```

`tests/hub/lockdown-guard.test.sh` sets up a fake hub per case:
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
  proc "$H/proc" 1 0 systemd 1; proc "$H/proc" 900 1 sshd-session 5000; proc "$H/proc" 950 900 bash 5001; proc "$H/proc" 990 950 sudo 5002
  [ "${2:-no}" = yes ] && ST=$H/st HUBFW_UFW_ETC=$H/etc "$STUBS/ufw" --force enable > /dev/null; }
genv() { local H=$T/$1; echo PATH="$STUBS:$PATH" ST="$H/st" HUBFW_DIR="$H/fw" HUBFW_UFW="$STUBS/ufw" HUBFW_UFW_ETC="$H/etc" HUBFW_PROC="$H/proc" HUBFW_PID="${PID:-990}" HUBFW_SELF="$(realpath "$G")"; }
# (the mutation script copies the guard to "$M/ufw-guard.sh", so the basename, and every 'ufw-guard\.sh revert$' check, still hold)
g()    { local n=$1; shift; env $(genv "$n") timeout 30 dash "$G" "$@" > "$T/$n.out" 2> "$T/$n.err"; echo $? > "$T/$n.rc"; }
fire() { env $(genv "$1") sh -c "$(cat "$T/$1/st/timer.cmd")" > "$T/$1.fire" 2>&1; }
rc()   { cat "$T/$1.rc"; }; S() { echo "$T/$1/st"; }
uactive() { [ -e "$(S "$1")/ufw.enabled" ] && echo active || echo inactive; }
pol()  { grep -E "^-P $3 " "$(S "$1")/xt.legacy.$2" | awk '{print $3}'; }  # NAME FAM CHAIN

lint "$G"
# L1 enable from inactive: arm first, then enable; marker and timer present
new_hub L1; g L1 enable
check "L1 enable: rc 0" 0 "$(rc L1)"; has "L1 says ENABLED" '^ENABLED\.' "$T/L1.out"
check "L1 ufw active" active "$(uactive L1)"; check "L1 timer active" yes "$([ -e "$(S L1)/timer.active" ] && echo yes)"
has "L1 timer runs revert" 'ufw-guard\.sh revert$' "$(S L1)/timer.cmd"
before "L1 timer armed before ufw enable" "$(S L1)/calls" '^systemd-run ' '^ufw --force enable'
check "L1 marker present" yes "$([ -e "$T/L1/fw/armed" ] && echo yes)"
# L2 no confirm: the timer fires and reverts
fire L1
check "L2 after fire: ufw inactive" inactive "$(uactive L1)"
check "L2 legacy INPUT v4 ACCEPT" ACCEPT "$(pol L1 4 INPUT)"; check "L2 legacy INPUT v6 ACCEPT" ACCEPT "$(pol L1 6 INPUT)"
check "L2 marker removed" no "$([ -e "$T/L1/fw/armed" ] && echo yes || echo no)"; has "L2 says reverted" '^reverted:' "$T/L1.fire"
# L3 confirm stops the timer, ufw stays (fresh connection: see Task 2; here PID 790 under its own sshd-session)
new_hub L3; g L3 enable; proc "$T/L3/proc" 700 1 sshd-session 7000; proc "$T/L3/proc" 790 700 sudo 7001; PID=790 g L3 confirm
check "L3 confirm: rc 0" 0 "$(rc L3)"; check "L3 ufw stays active" active "$(uactive L3)"
check "L3 timer stopped" no "$([ -e "$(S L3)/timer.active" ] && echo yes || echo no)"
# L4 no timer => no enable
new_hub L4; touch "$(S L4)/systemd-run.fails"; g L4 enable
check "L4 rc 1" 1 "$(rc L4)"; has "L4 says NOT enabling" 'NOT enabling' "$T/L4.err"; hasnt "L4 never enabled" '^ufw --force enable' "$(S L4)/calls"
# L5 enable while active; L7/L8 arm
new_hub L5 yes; g L5 enable; check "L5 enable on active: rc 1" 1 "$(rc L5)"
new_hub L7 yes; g L7 arm; check "L7 arm on active: rc 0" 0 "$(rc L7)"; has "L7 ARMED" '^ARMED\.' "$T/L7.out"; hasnt "L7 no enable" '^ufw --force enable' "$(S L7)/calls"
new_hub L8; g L8 arm; check "L8 arm on inactive: rc 1" 1 "$(rc L8)"
# L6 base rules did not load => immediate revert
new_hub L6; touch "$(S L6)/ufw.no-base"; g L6 enable
check "L6 rc 1" 1 "$(rc L6)"; has "L6 reverting now" 'reverting now' "$T/L6.err"; check "L6 ufw inactive" inactive "$(uactive L6)"
check "L6 timer stopped" no "$([ -e "$(S L6)/timer.active" ] && echo yes || echo no)"
# L9 confirm without a timer: two distinct messages
new_hub L9a yes; PID=790 g L9a confirm; check "L9a rc 1" 1 "$(rc L9a)"; has "L9a never armed" 'ufw is ACTIVE' "$T/L9a.err"
new_hub L9b; PID=790 g L9b confirm; check "L9b rc 1" 1 "$(rc L9b)"; has "L9b already reverted" 'ufw is DISABLED' "$T/L9b.err"
# L10 confirm refuses when base rules are missing; timer keeps running
new_hub L10; g L10 enable; sed -i '/ESTABLISHED/d' "$(S L10)/xt.legacy.4"; proc "$T/L10/proc" 700 1 sshd-session 7000; proc "$T/L10/proc" 790 700 sudo 7001
PID=790 g L10 confirm; check "L10 rc 1" 1 "$(rc L10)"; check "L10 timer still active" yes "$([ -e "$(S L10)/timer.active" ] && echo yes)"
# L11 revert with a failing ufw disable: ENABLED=no by hand, policies open, marker kept, rc 1
new_hub L11 yes; g L11 arm; touch "$(S L11)/ufw.disable-fails"; g L11 revert
check "L11 rc 1" 1 "$(rc L11)"; has "L11 ENABLED=no on disk" '^ENABLED=no$' "$T/L11/etc/ufw/ufw.conf"
check "L11 INPUT v4 ACCEPT" ACCEPT "$(pol L11 4 INPUT)"; check "L11 marker kept" yes "$([ -e "$T/L11/fw/armed" ] && echo yes)"
# L12 D16: FORWARD follows Docker's legacy chains
new_hub L12a yes; echo '-N DOCKER' >> "$(S L12a)/xt.legacy.4"; g L12a revert; check "L12a docker legacy v4 => FORWARD DROP" DROP "$(pol L12a 4 FORWARD)"
new_hub L12b yes; g L12b revert; check "L12b no docker legacy => FORWARD ACCEPT" ACCEPT "$(pol L12b 4 FORWARD)"
# L13 the revert fires between confirm's checks and its stop
new_hub L13; g L13 enable; touch "$(S L13)/fire-on-stop"; proc "$T/L13/proc" 700 1 sshd-session 7000; proc "$T/L13/proc" 790 700 sudo 7001
PID=790 g L13 confirm; check "L13 rc 1" 1 "$(rc L13)"; has "L13 says fired while confirming" 'fired while confirming' "$T/L13.err"
# hygiene: the guard never restores or flushes tables, never touches Docker
for n in L1 L3 L6 L11 L12a; do hasnt "$n never iptables-restore / flush-all / nat / DOCKER write" '(restore|flush-all| -t nat| -[ADINFX] DOCKER)' "$(S $n)/calls"; done
exit "$fail"
```
Note: L3, L9, L10 and L13 confirm from PID 790 (a different connection), so they keep passing once Task 2 enforces fresh connections.

`tests/hub/fixtures/lockdown/before.rules` and `before6.rules`: minimal, hand-written excerpts with only the structure and anchors the guard uses (`*filter`, the `:ufw-before-input - [0:0]` declarations, the `-i lo` line, `-A ufw-before-input -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT` for v4 and the `ufw6-` equivalent for v6, `COMMIT`), with a first-line comment `# test fixture: anchor lines as in ufw 0.36.2 conf/before*.rules (not a copy)`.

- [ ] **Step 2: Run it and see it fail**

Run: `bash tests/hub/lockdown-guard.test.sh`
Expected: FAIL. `sh -n` reports that `tests/hub/lockdown/ufw-guard.sh` does not exist, and every L-check is red.

- [ ] **Step 3: Write the stubs, then `ufw-guard.sh` = spec §7.6 verbatim plus the overrides**

The stubs implement the interface above. `ufw --force enable` writes the legacy view for both families: `-P INPUT DROP`, `-N ufw-before-input`, the ESTABLISHED line (unless `ufw.no-base`), and `-N ufw-user-input` with `-A ufw-user-input -p tcp -m tcp --dport 22 -j ACCEPT` (unless `ufw.no-ssh`). It then sets `ENABLED=yes` in `$HUBFW_UFW_ETC/ufw/ufw.conf`. `ufw disable` removes every `ufw*` line, sets the three legacy policies to ACCEPT and writes `ENABLED=no`. `ufw status` prints `Status: active|inactive`.

In the guard, copy §7.6 unchanged except:
- `DIR=${HUBFW_DIR:-/root/hub-fw}`, `UFW=${HUBFW_UFW:-/snap/bin/ufw}`, `ETC=${HUBFW_UFW_ETC:-/var/snap/ufw/current/etc}`, `CONF=$ETC/ufw/ufw.conf`, `SELF=${HUBFW_SELF:-$DIR/ufw-guard.sh}`;
- `record()` copies `$ETC`, and the timer payload is `/bin/sh "$SELF" revert`.

- [ ] **Step 4: Run it and see it pass**

Run: `bash tests/hub/lockdown-guard.test.sh`
Expected: every line `ok`, exit 0.

- [ ] **Step 5: Write the mutation script and see every mutant killed**

`tests/hub/lockdown-guard.mutate.sh`, in the pattern of `.github/scripts/remote-build.mutate.sh`. It copies the guard, applies a `perl -0pi` substitution, and runs the suite with `GUARD=<copy>`. A survivor or an unapplied mutant exits 1.
```bash
mutate "M1 the timer does not revert"        's#/bin/sh "\$SELF" revert#/bin/true#'
mutate "M2 enable before arming"             's/(    if ! arm; then rm -f "\$DIR\/armed"; echo "ufw-guard: revert timer did not start: NOT enabling" >&2; exit 1; fi\n)(    if timeout 120 "\$UFW" --force enable)/    timeout 120 "\$UFW" --force enable || true\n$1$2/'
mutate "M3 confirm without the timer check"  's/    if ! systemctl is-active --quiet "\$U\.timer"; then\n/    if false; then\n/'
mutate "M4 docker_fwd inverted"              's/then echo DROP; else echo ACCEPT; fi/then echo ACCEPT; else echo DROP; fi/'
mutate "M5 confirm without base-rules check" 's/^    loaded_ok \|\| \{ echo "ufw-guard: ufw.s base rules[^\n]*\n//m'
mutate "M6 revert without ENABLED=no"        's/ok=no; set_conf_disabled \|\| true/ok=no/'
```
Run: `bash tests/hub/lockdown-guard.mutate.sh`
Expected: six `killed` lines, exit 0. **M1 is the brief's mandatory mutant:** removing the revert must turn L2 red.

- [ ] **Step 6: Commit**

```bash
git add tests/hub/lockdown-lib.sh tests/hub/fixtures/lockdown-stub tests/hub/fixtures/lockdown tests/hub/lockdown/ufw-guard.sh tests/hub/lockdown-guard.test.sh tests/hub/lockdown-guard.mutate.sh
git commit -m "feat(w18): ufw lock-out guard (spec 7.6) with stubbed lock-out suite and mutants"
```

---

### Task 2: Guard hardening for unclean reboots (PD2, PD4, PD5) and the boot guard unit

**Files:**
- Modify: `tests/hub/lockdown/ufw-guard.sh`
- Create: `tests/hub/lockdown/hub-ufw-guard.service`
- Test: append to `tests/hub/lockdown-guard.test.sh` and `tests/hub/lockdown-guard.mutate.sh`

**Interfaces:**
- Consumes: Task 1's guard, stubs and `genv`/`g`/`fire`.
- Produces:
  - `conn_id` prints `PID:STARTTIME` of the nearest ancestor whose comm is `sshd` or `sshd-session`, starting at `${HUBFW_PID:-$$}` under `${HUBFW_PROC:-/proc}`, at most 64 levels. It prints `none` if there is none.
  - `write_marker CONN` writes the marker durably or returns 1. Its content is two lines: `conn=<id>` and `armed-at=<UTC ISO>`.
  - `persisted_ok` returns 0 iff `user.rules` and `user6.rules` end (last non-blank line) in `COMMIT`, and `ufw.conf` has `ENABLED=yes`.
  - `ssh_live` returns 0 iff both legacy families have `-A ufw[6]-(before|user)-input -p tcp( -m tcp)? --dport 22 -j ACCEPT` with no `-s`.
  - New subcommands: `boot` and `ssh-allow`.

- [ ] **Step 1: Write the failing tests (append before `exit "$fail"`)**

```bash
# H1 a disk that takes no writes refuses the change (skip as root: chmod does not bind root)
if [ "$(id -u)" != 0 ]; then
  new_hub H1 yes; chmod 500 "$T/H1/fw"; g H1 arm
  check "H1 read-only dir: arm rc 1" 1 "$(rc H1)"; has "H1 says disk" 'not taking writes' "$T/H1.err"; hasnt "H1 no timer started" '^systemd-run ' "$(S H1)/calls"
  new_hub H1e; chmod 500 "$T/H1e/fw"; g H1e enable; hasnt "H1e read-only dir: never enables" '^ufw --force enable' "$(S H1e)/calls"
fi
# H2 durable marker: sync'ed and present before the timer is armed and before ufw changes
new_hub H2; g H2 enable
before "H2 sync before systemd-run" "$(S H2)/calls" '^sync' '^systemd-run '
has "H2 systemd-run saw the marker" '^systemd-run .*marker=yes' "$(S H2)/calls"
# H3 marker content
has "H3 marker names the arming connection" '^conn=900:5000$' "$T/H2/fw/armed"; has "H3 marker has armed-at" '^armed-at=20[0-9-]+T' "$T/H2/fw/armed"
# H4 confirm from the arming connection, or a multiplexed channel of it, is refused
PID=990 g H2 confirm; check "H4 same connection: rc 1" 1 "$(rc H2)"; has "H4 says same SSH connection" 'same SSH connection' "$T/H2.err"
proc "$T/H2/proc" 991 900 bash 6000; PID=991 g H2 confirm; check "H4b multiplexed channel: rc 1" 1 "$(rc H2)"
check "H4 timer still active" yes "$([ -e "$(S H2)/timer.active" ] && echo yes)"
# H6 no SSH ancestor (console, cron) is refused
proc "$T/H2/proc" 500 1 login 400; PID=500 g H2 confirm; check "H6 no ssh ancestor: rc 1" 1 "$(rc H2)"; has "H6 says not from SSH" 'not from an SSH connection' "$T/H2.err"
# H5/H8/H9 a fresh connection is accepted: new sshd-session, or old-style sshd, or a reused pid with a new start time
proc "$T/H2/proc" 900 1 sshd-session 9999; PID=990 g H2 confirm; check "H9 reused pid, new start time: rc 0" 0 "$(rc H2)"
new_hub H8; g H8 enable; proc "$T/H8/proc" 600 1 sshd 8000; proc "$T/H8/proc" 690 600 sudo 8001; PID=690 g H8 confirm
check "H8 old-style sshd ancestor: rc 0" 0 "$(rc H8)"
# H10/H11 confirm refuses an incomplete persisted state; H12 it syncs first
new_hub H10; g H10 enable; printf '*filter\n-A ufw-user-input -p tcp\n' > "$T/H10/etc/ufw/user.rules"; proc "$T/H10/proc" 600 1 sshd 8000; proc "$T/H10/proc" 690 600 sudo 8001
PID=690 g H10 confirm; check "H10 truncated user.rules: rc 1" 1 "$(rc H10)"; has "H10 says persisted" 'persisted rules incomplete' "$T/H10.err"
check "H10 timer still active" yes "$([ -e "$(S H10)/timer.active" ] && echo yes)"
new_hub H11; g H11 enable; sed -i 's/^ENABLED=.*/ENABLED=no/' "$T/H11/etc/ufw/ufw.conf"; proc "$T/H11/proc" 600 1 sshd 8000; proc "$T/H11/proc" 690 600 sudo 8001
PID=690 g H11 confirm; check "H11 ENABLED not yes on disk: rc 1" 1 "$(rc H11)"
# H12 confirm itself syncs before it stops the timer, and again after removing the marker
new_hub H12; g H12 enable; proc "$T/H12/proc" 600 1 sshd 8000; proc "$T/H12/proc" 690 600 sudo 8001; : > "$(S H12)/calls"; PID=690 g H12 confirm
before "H12 confirm syncs before stopping the timer" "$(S H12)/calls" '^sync' '^systemctl stop hub-ufw-revert\.timer'
check "H12 a sync after the timer stop (marker removal made durable)" 1 "$(awk '/^systemctl stop hub-ufw-revert\.timer/{s=1} s&&/^sync/{print 1; exit}' "$(S H12)/calls")"
# H13 power loss before confirm: transient timer gone, marker survives; boot re-arms
new_hub H13; g H13 enable; rm -f "$(S H13)/timer.active"; : > "$(S H13)/calls"
g H13 boot; check "H13 boot: rc 0" 0 "$(rc H13)"; check "H13 timer re-armed" yes "$([ -e "$(S H13)/timer.active" ] && echo yes)"
has "H13 re-armed timer reverts" 'ufw-guard\.sh revert$' "$(S H13)/timer.cmd"; has "H13 marker now conn=boot" '^conn=boot$' "$T/H13/fw/armed"
new_hub H14; g H14 boot; check "H14 no marker: rc 0" 0 "$(rc H14)"; hasnt "H14 no marker: no timer" '^systemd-run ' "$(S H14)/calls"
new_hub H15; g H15 enable; rm -f "$(S H15)/timer.active"; touch "$(S H15)/systemd-run.fails"; g H15 boot
check "H15 boot arm fails: rc 1" 1 "$(rc H15)"; has "H15 says arming FAILED" 'arming FAILED at boot' "$T/H15.err"
# H16 the boot-guard unit text (spec 7.7)
U=tests/hub/lockdown/hub-ufw-guard.service
for l in '^ConditionPathExists=/root/hub-fw/armed$' '^ConditionPathExists=/root/hub-fw/ufw-guard\.sh$' '^Type=oneshot$' '^TimeoutStartSec=30s$' '^ExecStart=/bin/sh /root/hub-fw/ufw-guard\.sh boot$' '^WantedBy=multi-user\.target$'; do has "H16 unit: $l" "$l" "$U"; done
# H17 ssh-allow: one rule after the ESTABLISHED anchor, both families, atomic, idempotent, mode kept
new_hub H17; chmod 640 "$T/H17/etc/ufw/before.rules"; cp "$T/H17/etc/ufw/before.rules" "$T/H17.orig"; g H17 ssh-allow
check "H17 rc 0" 0 "$(rc H17)"
check "H17 v4: exactly the comment and the rule added" 2 "$(diff "$T/H17.orig" "$T/H17/etc/ufw/before.rules" | grep -c '^>')"
grep -A2 -- '-A ufw-before-input -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT' "$T/H17/etc/ufw/before.rules" > "$T/H17.ctx"
has "H17 v4 rule right after the anchor" '^-A ufw-before-input -p tcp --dport 22 -j ACCEPT$' "$T/H17.ctx"
has "H17 v6 rule" '^-A ufw6-before-input -p tcp --dport 22 -j ACCEPT$' "$T/H17/etc/ufw/before6.rules"
check "H17 mode kept" 640 "$(stat -c %a "$T/H17/etc/ufw/before.rules")"
cp "$T/H17/etc/ufw/before.rules" "$T/H17.once"; g H17 ssh-allow; check "H17 idempotent" 0 "$(cmp -s "$T/H17.once" "$T/H17/etc/ufw/before.rules"; echo $?)"
has "H17 second run says already present" 'already present' "$T/H17.out"
# H18 a dir that takes no writes leaves the file byte-identical and no temp file
if [ "$(id -u)" != 0 ]; then
  new_hub H18; cp "$T/H18/etc/ufw/before.rules" "$T/H18.orig"; chmod 500 "$T/H18/etc/ufw"; g H18 ssh-allow
  check "H18 rc 1" 1 "$(rc H18)"; check "H18 unchanged" 0 "$(cmp -s "$T/H18.orig" "$T/H18/etc/ufw/before.rules"; echo $?)"
  check "H18 no temp left" 0 "$(find "$T/H18/etc/ufw" -name '.before*' | wc -l)"; chmod 700 "$T/H18/etc/ufw"
fi
# H19 a missing anchor is refused, file unchanged
new_hub H19; sed -i '/RELATED,ESTABLISHED/d' "$T/H19/etc/ufw/before.rules"; cp "$T/H19/etc/ufw/before.rules" "$T/H19.orig"; g H19 ssh-allow
check "H19 rc 1" 1 "$(rc H19)"; check "H19 unchanged" 0 "$(cmp -s "$T/H19.orig" "$T/H19/etc/ufw/before.rules"; echo $?)"
```

- [ ] **Step 2: Run it and see it fail**

Run: `bash tests/hub/lockdown-guard.test.sh`
Expected: H1–H19 FAIL (no `conn=` marker, no `boot`/`ssh-allow` subcommands, no unit file). L1–L13 still pass.

- [ ] **Step 3: Implement the deltas in `ufw-guard.sh` and write the unit**

- `conn_id()`. Read `$PROC/$pid/stat`. The comm is between the first `(` and the **last** `)`. In the rest of the line, `$2` is the ppid and `$20` is the starttime. Loop at most 64 times, and stop at pid 0 or 1.
- `write_marker()`: `umask 077; printf 'conn=%s\narmed-at=%s\n' … > "$DIR/.armed.tmp" && sync && mv -f "$DIR/.armed.tmp" "$DIR/armed" && sync && grep -qx "conn=$1" "$DIR/armed"`, each step `|| { rm -f "$DIR/.armed.tmp"; echo "ufw-guard: the disk is not taking writes: NOT changing anything" >&2; return 1; }`.
- `arm CONN` replaces `touch` with `write_marker "$1" || return 1`. Every command inside it ends in `|| return 1`, because POSIX suspends `set -e` inside `if ! arm`. `enable` and `arm` call `arm "$(conn_id)"`; `boot` calls `arm boot`.
- `record()` gets the same treatment: every command ends in `|| return 1`, and both callers say `record || { echo "ufw-guard: the disk is not taking writes: NOT changing anything" >&2; exit 1; }`. A bare `record` under `set -e` would exit without that message, and inside `||` it would not exit at all.
- `confirm`. The order is:
  1. the existing timer, active and base-rules checks;
  2. `me=$(conn_id)`, `was=$(sed -n 's/^conn=//p' "$DIR/armed")`, then `if [ "$me" = none ] || [ "$me" = "$was" ]; then`. Refuse with `not from an SSH connection` when `$me` is `none`, otherwise with `same SSH connection as the one that armed: open a NEW one`;
  3. `sync`;
  4. `persisted_ok` (else `persisted rules incomplete: not confirming; let the timer revert`);
  5. stop the timer;
  6. the existing re-check, `rm -f "$DIR/armed" && sync`. If the `rm` fails, print `marker could not be removed: the next boot will arm a revert` and exit 1.
- `ssh-allow`: for each of `before.rules`/`v4` and `before6.rules`/`v6`:
  - if a line equal to the target rule exists, print `already present`;
  - else, if the ESTABLISHED anchor `-A ufw[6]-before-input -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT` is missing, refuse with exit 1;
  - else `awk` writes the file with `# W-18: ssh from any source (ufw-guard.sh ssh-allow)` and `-A ufw[6]-before-input -p tcp --dport 22 -j ACCEPT` after the anchor into `$ETC/ufw/.before.rules.w18` (same directory), then `chmod --reference`, `sync`, `mv -f`, `sync`. On any failure, remove the temporary file and exit 1.
  - It prints `ssh-allow written: takes effect at the next ufw start (ufw reload or boot)`.
- `status` also prints `armed marker: present (conn=…)`.
- The unit `hub-ufw-guard.service` is spec §7.7 verbatim.

- [ ] **Step 4: Run it and see it pass**

Run: `bash tests/hub/lockdown-guard.test.sh`
Expected: all `ok`, exit 0.

- [ ] **Step 5: Add the mutants and see them killed**

```bash
mutate "M7 no sync before arming"           's/ && sync && mv -f "\$DIR\/\.armed\.tmp"/ \&\& mv -f "\$DIR\/.armed.tmp"/'
mutate "M8 confirm skips the connection"    's/if \[ "\$me" = none \] \|\| \[ "\$me" = "\$was" \]; then/if false; then/'
mutate "M9 confirm skips persisted_ok"      's/persisted_ok \|\| \{/true || {/'
mutate "M10 boot does not re-arm"           's/^  boot\)\n    if \[ -e "\$DIR\/armed" \]; then arm/  boot)\n    if false; then arm/m'
mutate "M11 marker failure masked"          's/write_marker "\$1" \|\| return 1/write_marker "\$1" || true/'
mutate "M12 ssh-allow writes in place"      's/> "\$tmp"/> "\$f"/'
```
The `perl` patterns must match the code as written in Step 3. A mutant that does not apply prints `NOT APPLIED`, and the script exits 1. Fix the pattern, never the guard.
Run: `bash tests/hub/lockdown-guard.mutate.sh`
Expected: M1–M12 `killed`, exit 0.

- [ ] **Step 6: Commit**

```bash
git add tests/hub/lockdown/ufw-guard.sh tests/hub/lockdown/hub-ufw-guard.service tests/hub/lockdown-guard.test.sh tests/hub/lockdown-guard.mutate.sh
git commit -m "feat(w18): guard survives unclean reboots: durable marker, fresh-connection confirm, persisted check, boot re-arm, ssh-allow in before.rules"
```

---

### Task 3: Boot shield and boot check (PD3)

**Files:**
- Create: `tests/hub/lockdown/hub-fw-shield.sh`, `tests/hub/lockdown/hub-fw-shield.service`, `tests/hub/lockdown/hub-fw-lift.service`
- Modify: `tests/hub/lockdown/ufw-guard.sh` (add `bootcheck`)
- Test: `tests/hub/lockdown-shield.test.sh`, `tests/hub/lockdown-shield.mutate.sh`

**Interfaces:**
- Consumes: the `xt` stub (nft view, `iptables`/`ip6tables` names), and the guard's `loaded_ok`, `ssh_live` and `revert`.
- Produces:
  - `hub-fw-shield.sh shield|lift|status`. `shield` exits 0 when the shield is up in both families and 1 on any failure (with no jump left behind for a failed family). `lift` exits 0 whether or not a shield was present.
  - `ufw-guard.sh bootcheck` exits 0 when it lifted the shield with ufw sane or off, and 1 when it kept the shield or warned.
  - The shield script's path comes from `HUBFW_SHIELD` (default `$DIR/hub-fw-shield.sh`).

- [ ] **Step 1: Write the failing suite**

```bash
#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
X=${SHIELD:-tests/hub/lockdown/hub-fw-shield.sh}; STUBS=$PWD/tests/hub/fixtures/lockdown-stub/bin
sh_run() { local n=$1; shift; mkdir -p "$T/$n"; [ -e "$T/$n/xt.nft.4" ] || printf -- '-P INPUT ACCEPT\n-A INPUT -i docker0 -j DOCKER-PRE\n' | tee "$T/$n/xt.nft.4" > "$T/$n/xt.nft.6"
  env PATH="$STUBS:$PATH" ST="$T/$n" timeout 30 dash "$X" "$@" > "$T/$n.out" 2> "$T/$n.err"; echo $? > "$T/$n.rc"; }
chain() { grep -E "^-A $3 " "$T/$1/xt.nft.$2"; }   # NAME FAM CHAIN
lint "$X"
# S1 exact chain, both families, DROP last, jump first in INPUT
sh_run S1 shield; check "S1 rc 0" 0 "$(cat "$T/S1.rc")"
check "S1 v4 chain" "$(printf '%s\n' '-A HUB-BOOT -i lo -j ACCEPT' '-A HUB-BOOT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT' \
  '-A HUB-BOOT -p udp --sport 67 --dport 68 -j ACCEPT' '-A HUB-BOOT -p tcp --dport 22 -j ACCEPT' '-A HUB-BOOT -j DROP')" "$(chain S1 4 HUB-BOOT)"
check "S1 v6 chain" "$(printf '%s\n' '-A HUB-BOOT -i lo -j ACCEPT' '-A HUB-BOOT -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT' \
  '-A HUB-BOOT -p ipv6-icmp -j ACCEPT' '-A HUB-BOOT -s fe80::/10 -p udp --sport 547 --dport 546 -j ACCEPT' '-A HUB-BOOT -p tcp --dport 22 -j ACCEPT' '-A HUB-BOOT -j DROP')" "$(chain S1 6 HUB-BOOT)"
for f in 4 6; do check "S1 v$f jump is INPUT rule 1" '-A INPUT -j HUB-BOOT' "$(grep -m1 '^-A INPUT ' "$T/S1/xt.nft.$f")"; done
# S2 a write failure at ANY point never leaves a jump to a chain that drops before allowing SSH
# a full shield is 17 mutating calls (v4: -N -F 5x-A -I; v6: -N -F 6x-A -I): fail after k = 0..16 must exit 1, k = 17 must succeed
for k in $(seq 0 17); do n=S2_$k; mkdir -p "$T/$n"; echo "$k" > "$T/$n/xt.fail-after"; sh_run "$n" shield
  for f in 4 6; do live_ok "S2 fail after $k" "$T/$n/xt.nft.$f" HUB-BOOT; done
  if [ "$k" -lt 17 ]; then check "S2 fail after $k: rc 1" 1 "$(cat "$T/$n.rc")"; else check "S2 no failure: rc 0" 0 "$(cat "$T/$n.rc")"; fi; done
# S3 the jump is inserted only after the DROP is in place
before "S3 v4 DROP appended before the jump" "$T/S1/calls" '^iptables -w -A HUB-BOOT -j DROP' '^iptables -w -I INPUT 1 -j HUB-BOOT'
# S4 idempotent
sh_run S1 shield; for f in 4 6; do check "S4 v$f one jump after two runs" 1 "$(grep -cx -- '-A INPUT -j HUB-BOOT' "$T/S1/xt.nft.$f")"; done
# S5 lift removes only ours; idempotent
sh_run S1 lift; check "S5 lift rc 0" 0 "$(cat "$T/S1.rc")"
for f in 4 6; do check "S5 v$f no HUB-BOOT left" 0 "$(grep -c HUB-BOOT "$T/S1/xt.nft.$f")"; has "S5 v$f other INPUT rule kept" '^-A INPUT -i docker0 -j DOCKER-PRE$' "$T/S1/xt.nft.$f"; done
sh_run S1 lift; check "S5 second lift rc 0" 0 "$(cat "$T/S1.rc")"
# S6 never anything else
hasnt "S6 no policy, no INPUT flush, no nat, no Docker" '( -P | -F INPUT| -t | DOCKER|restore)' "$T/S1/calls"
# units
for l in '^DefaultDependencies=no$' '^Before=network-pre\.target' '^Wants=network-pre\.target$' '^ExecStart=/bin/sh /root/hub-fw/hub-fw-shield\.sh shield$' '^RemainAfterExit=yes$' '^TimeoutStartSec=30s$'; do
  has "U shield unit: $l" "$l" tests/hub/lockdown/hub-fw-shield.service; done
for l in '^After=snap\.ufw\.srv\.service hub-fw-shield\.service$' '^ExecStart=/bin/sh /root/hub-fw/ufw-guard\.sh bootcheck$' '^Type=oneshot$' '^TimeoutStartSec=180s$' '^WantedBy=multi-user\.target$'; do
  has "U lift unit: $l" "$l" tests/hub/lockdown/hub-fw-lift.service; done
# bootcheck matrix: reuses the guard harness (new_hub, g) from lockdown-guard.test.sh via a shared function file
. tests/hub/lockdown-guard-harness.sh   # new_hub, genv, g, S, uactive, pol (moved here from the guard suite in this task)
bc() { local n=$1; shift; HUBFW_SHIELD_STUB=1 g "$n" bootcheck; }
new_hub B1 yes; bc B1; check "B1 sane ufw: rc 0" 0 "$(rc B1)"; has "B1 lifted" '^hub-fw-shield.sh lift' "$(S B1)/calls"; check "B1 ufw stays" active "$(uactive B1)"
new_hub B2; touch "$(S B2)/ufw.no-base"; sed -i 's/^ENABLED=.*/ENABLED=yes/' "$T/B2/etc/ufw/ufw.conf"; ST=$(S B2) HUBFW_UFW_ETC=$T/B2/etc "$STUBS/ufw" --force enable >/dev/null
bc B2; check "B2 base not loaded: rc 1" 1 "$(rc B2)"; hasnt "B2 shield kept" '^hub-fw-shield.sh lift' "$(S B2)/calls"
check "B2 ufw reverted" inactive "$(uactive B2)"; check "B2 INPUT v4 ACCEPT" ACCEPT "$(pol B2 4 INPUT)"; has "B2 says SHIELD KEPT" 'SHIELD KEPT' "$T/B2.err"
new_hub B3; touch "$(S B3)/ufw.no-ssh"; sed -i 's/^ENABLED=.*/ENABLED=yes/' "$T/B3/etc/ufw/ufw.conf"; ST=$(S B3) HUBFW_UFW_ETC=$T/B3/etc "$STUBS/ufw" --force enable >/dev/null
bc B3; check "B3 no SSH allow: rc 1" 1 "$(rc B3)"; hasnt "B3 shield kept" '^hub-fw-shield.sh lift' "$(S B3)/calls"; check "B3 ufw reverted" inactive "$(uactive B3)"
new_hub B4; bc B4; check "B4 ufw off: rc 0" 0 "$(rc B4)"; has "B4 lifted" '^hub-fw-shield.sh lift' "$(S B4)/calls"
new_hub B5; printf 'LOGLEVEL=low\n' > "$T/B5/etc/ufw/ufw.conf"; bc B5; check "B5 no ENABLED line: rc 0" 0 "$(rc B5)"; has "B5 warns" 'no ENABLED line' "$T/B5.err"
new_hub B6 yes; sed -i '/ufw-user-input -p tcp -m tcp --dport 22/d' "$(S B6)/xt.legacy.4"; echo '-A ufw-before-input -p tcp -m tcp --dport 22 -j ACCEPT' >> "$(S B6)/xt.legacy.4"
bc B6; check "B6 user rules not loaded, ssh via before.rules: rc 1" 1 "$(rc B6)"; has "B6 lifted" '^hub-fw-shield.sh lift' "$(S B6)/calls"
has "B6 warns user rules" 'user rules NOT loaded' "$T/B6.err"; check "B6 ufw stays" active "$(uactive B6)"
exit "$fail"
```
In this task, move `new_hub`, `genv`, `g`, `fire`, `rc`, `S`, `uactive` and `pol` out of `lockdown-guard.test.sh` into `tests/hub/lockdown-guard-harness.sh`, and source that file from both suites. When `HUBFW_SHIELD_STUB=1`, `genv` adds `HUBFW_SHIELD=$STUBS/hub-fw-shield.sh`, a stub that only logs `hub-fw-shield.sh <args>`. B6's "user rules not loaded" check means: the `ufw-user-input` chain has fewer `-A` rules than `user.rules` has `-A ufw-user-input` lines.

- [ ] **Step 2: Run it and see it fail**

Run: `bash tests/hub/lockdown-shield.test.sh`
Expected: FAIL (the script, the units and `bootcheck` are missing).

- [ ] **Step 3: Implement**

- `hub-fw-shield.sh`, `set -eu`, with `v4() { iptables -w "$@"; }` and `v6() { ip6tables -w "$@"; }`.
- `build F`: `-N HUB-BOOT 2>/dev/null || true`. Then, **if the jump already exists, return 0** (idempotent). Otherwise `-F HUB-BOOT`, then `-A` the rules in S1's order, then verify: `-S HUB-BOOT` has a `--dport 22 -j ACCEPT` line, and its last line is `-A HUB-BOOT -j DROP`. Only then `-I INPUT 1 -j HUB-BOOT`.
- `shield`: `build v4`, then `build v6`, and exit 1 if either fails. A v4-only shield is still a valid SSH-only shield, so a v6 failure does not undo v4. An undo would itself be a write that can fail.
- `lift`: for each family, `while $f -D INPUT -j HUB-BOOT 2>/dev/null; do :; done; $f -F HUB-BOOT 2>/dev/null || true; $f -X HUB-BOOT 2>/dev/null || true`.
- `status`: `-S INPUT | grep -c HUB-BOOT` per family, printed as `shield v4: up|down`.
- Units:
  - `hub-fw-shield.service`: the text of spec §7.3, with `Description=W-18 boot shield: SSH-only until ufw has loaded`, `ConditionPathExists=/root/hub-fw/hub-fw-shield.sh` and `ExecStart=/bin/sh /root/hub-fw/hub-fw-shield.sh shield`.
  - `hub-fw-lift.service`: `[Unit] Description=W-18 boot check: ufw loaded with SSH allowed, then lift the boot shield`, `After=snap.ufw.srv.service hub-fw-shield.service`, `ConditionPathExists=/root/hub-fw/ufw-guard.sh`; `[Service] Type=oneshot`, `TimeoutStartSec=180s`, `ExecStart=/bin/sh /root/hub-fw/ufw-guard.sh bootcheck`; `[Install] WantedBy=multi-user.target`.
- `bootcheck` in the guard (decision table; each branch prints one `bootcheck:` line):

| `ufw.conf` | base loaded (`loaded_ok`) | SSH live (`ssh_live`) | action | rc |
|---|---|---|---|---|
| `ENABLED=no` | any | any | lift (`ufw off`) | 0 |
| no `ENABLED` line | any | any | lift, warn `no ENABLED line` on stderr | 0 |
| `ENABLED=yes` | no | any | `revert`, keep shield, stderr `SHIELD KEPT: SSH only` | 1 |
| `ENABLED=yes` | yes | no | `revert`, keep shield, `SHIELD KEPT` | 1 |
| `ENABLED=yes` | yes | yes, user rules short | lift, warn `user rules NOT loaded: LAN holes closed, SSH open` | 1 |
| `ENABLED=yes` | yes | yes | lift (`ok`) | 0 |

- [ ] **Step 4: Run both suites and see them pass**

Run: `bash tests/hub/lockdown-shield.test.sh && bash tests/hub/lockdown-guard.test.sh`
Expected: all `ok`.

- [ ] **Step 5: Mutants**

`tests/hub/lockdown-shield.mutate.sh` mutates `SHIELD` and `GUARD` copies, and kills each mutant with the shield suite:
```bash
mutate_shield "M13 DROP before SSH"        's/(\$f -A HUB-BOOT -p tcp --dport 22 -j ACCEPT\n)(\s*\$f -A HUB-BOOT -j DROP\n)/$2$1/'
mutate_shield "M14 jump before the verify" (a perl substitution that moves the `-I INPUT 1 -j HUB-BOOT` line above the first `-A HUB-BOOT`)
mutate_shield "M16 lift flushes INPUT"     's/while \$f -D INPUT -j HUB-BOOT 2>\/dev\/null; do :; done/$f -F INPUT/'
mutate_guard  "M15 lift on a bad load"     (a perl substitution that makes the base-not-loaded branch call the lift)
```
Run: `bash tests/hub/lockdown-shield.mutate.sh`
Expected: four `killed`.

- [ ] **Step 6: Commit**

```bash
git add tests/hub/lockdown/hub-fw-shield.sh tests/hub/lockdown/hub-fw-shield.service tests/hub/lockdown/hub-fw-lift.service tests/hub/lockdown/ufw-guard.sh tests/hub/lockdown-guard-harness.sh tests/hub/lockdown-guard.test.sh tests/hub/lockdown-shield.test.sh tests/hub/lockdown-shield.mutate.sh tests/hub/fixtures/lockdown-stub
git commit -m "feat(w18): boot shield (SSH-only before network) and post-ufw boot check that lifts it or keeps the hub SSH-only"
```

---

### Task 4: Fallback firewall script and unit (spec §7.2, §7.3)

**Files:**
- Create: `tests/hub/lockdown/hub-fw.sh`, `tests/hub/lockdown/hub-firewall.service`
- Test: `tests/hub/lockdown-fallback.test.sh`, `tests/hub/lockdown-fallback.mutate.sh`

**Interfaces:**
- Consumes: the `xt`, `systemctl` and `systemd-run` stubs.
- Produces: `hub-fw.sh apply|confirm|off|status|on|boot`, as in spec §7.2. The only change is `DIR=${HUBFW_DIR:-/root/hub-fw}` and the timer payload `/bin/sh "${HUBFW_SELF:-$DIR/hub-fw.sh}" off`. The settings block stays verbatim, placeholders included.

- [ ] **Step 1: Failing suite**

```bash
#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
X=tests/hub/lockdown/hub-fw.sh; STUBS=$PWD/tests/hub/fixtures/lockdown-stub/bin
# a filled copy (TEST-NET only); FW=<copy> lets the mutation script swap it
sed -e "s#'<LAN_CIDR_1> <LAN_CIDR_2>'#'192.0.2.0/24 198.51.100.0/24'#" -e "s#DISC4='<LAN_CIDR_1>'#DISC4='192.0.2.0/24'#" "${FW:-$X}" > "$T/hub-fw.sh"
S() { echo "$T/$1/st"; }; rc() { cat "$T/$1.rc"; }
prep() { mkdir -p "$(S "$1")" "$T/$1/fw"; printf -- '-P INPUT ACCEPT\n-A INPUT -i docker0 -j DOCKER-PRE\n' | tee "$(S "$1")/xt.nft.4" > "$(S "$1")/xt.nft.6"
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
check "F3 rc 1" 1 "$(rc F3)"; for f in 4 6; do check "F3 v$f nothing built" 0 "$(grep -c HUB-INPUT "$(S F3)/xt.nft.$f")"; done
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
Note: spec §7.2's `arm` ends with `systemd-run`, so under `set -e` a failing timer exits `apply` at once with rc 1, before the `NOT applying` message. F3 therefore pins rc and "nothing built", not the message. This is safe, and the report records it.
The goldens (`tests/hub/fixtures/lockdown/hub-input.v4.golden`, `.v6.golden`) are written by hand from spec §7.2's `build()`, with `LAN4`/`DISC4` filled as above, `TCP_LAN='8123'`, `DISCOVERY='yes'`, `TCP_HOST4=''` and `LAN6='fe80::/10'`. Each line is in the stub's stored form, `-A HUB-INPUT <args as passed>`.

- [ ] **Step 2: Run it and see it fail.** Run: `bash tests/hub/lockdown-fallback.test.sh`. Expected: FAIL, because the script is missing.
- [ ] **Step 3: Implement** spec §7.2 and §7.3 verbatim, plus the two override lines above.
- [ ] **Step 4: Run it and see it pass.** Expected: all `ok`.
- [ ] **Step 5: Mutants** (`hub-fw.sh` copies):
  - "M17 DROP before the LAN holes": move `$f -A "$C" -j DROP` above the `TCP_ANY` loop;
  - "M18 build before arm": swap `arm; sleep 1` with `build v4; build v6` in `apply`;
  - "M19 off flushes INPUT": replace the `-D INPUT` loop with `$f -F INPUT`.

  Run: `bash tests/hub/lockdown-fallback.mutate.sh`. Expected: three `killed`.
- [ ] **Step 6: Commit**

```bash
git add tests/hub/lockdown/hub-fw.sh tests/hub/lockdown/hub-firewall.service tests/hub/lockdown-fallback.test.sh tests/hub/lockdown-fallback.mutate.sh tests/hub/fixtures/lockdown tests/hub/lockdown-lib.sh
git commit -m "feat(w18): fallback HUB-INPUT firewall (spec 7.2/7.3) with failure-injection invariant tests"
```

---

### Task 5: Broker password file and ACL generation (`mqtt-auth.sh`, PD6)

**Files:**
- Create: `tests/hub/lockdown/mqtt-auth.sh`
- Test: `tests/hub/lockdown-mqtt-auth.test.sh`, `tests/hub/lockdown-mqtt-auth.mutate.sh`

**Interfaces:**
- Produces:
  - `mqtt-auth.sh pwd-init USER`, `pwd-set USER`, `pwd-remove USER`, and `acl --frigate U --ha U [--probe U] [--nodered U] [--zwave U]`.
  - Paths: `HUBFW_NANOMQ_DIR` (default `/var/snap/nanomq/current`); files `nanomq_pwd.conf` and `nanomq_acl.conf`.
  - Exit codes: 0 ok, 1 refused or failed (file unchanged), 2 usage or no terminal.
  - Rules: `USER` matches `^[A-Za-z0-9_-]{1,64}$`. A password matches `^[A-Za-z0-9]{20,}$` (D12, B1 gives about 32 characters). It is read twice from `/dev/tty` with `stty -echo`, echo is restored by a `trap`, and it is never printed.
  - Written pwd file: line 1 `# W-18 nanomq_pwd.conf: written by mqtt-auth.sh; mode 0600 root; never copy off the hub`, then one `"user": "password"` line per account.

- [ ] **Step 1: Failing suite**

Terminal tests use a real pty, through util-linux `script`. "No terminal" tests use `setsid -w`, which has no controlling terminal. Passwords are generated at test time, so no fixed password is ever committed.
```bash
#!/usr/bin/env bash
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; . tests/hub/lockdown-lib.sh; T=$(mktemp -d); trap 'chmod -R u+w "$T"; rm -rf "$T"' EXIT
X=$PWD/${MQ:-tests/hub/lockdown/mqtt-auth.sh}; D=$T/hub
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
cp tests/hub/fixtures/lockdown/nanomq_pwd.stock "$D/A11/nanomq_pwd.conf"; tty_run A11 "$PW" "$PW" pwd-init frigate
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
cp tests/hub/fixtures/lockdown/nanomq_pwd.stock "$D/A6/nanomq_pwd.conf"; tty_run A6 "$PW" "$PW" pwd-set ha
check "A6 rc 1" 1 "$(rc A6)"; has "A6 says pwd-init" 'pwd-init' "$T/A6.out"; unchanged A6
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
notty A9p acl --frigate fu --ha hu --probe pu; has "A9p probe rule" '^\t\{"permit": "allow", "username": "pu", "action": "pubsub", "topics": \["probe/#"\]\}$' "$D/A9p/nanomq_acl.conf"
check "A9p deny is last rule" '	{"permit": "deny"}' "$(grep -v '^]' "$D/A9p/nanomq_acl.conf" | tail -1)"
notty A9x acl --frigate 'f u' --ha hu; check "A9x bad user: rc 2" 2 "$(rc A9x)"
exit "$fail"
```
`A6` and `A11` start with `mkdir -p "$D/A6"` (and `"$D/A11"`) before copying the stock fixture. `tty_run`'s `snap` then takes the stock file as the baseline for `unchanged`. The stock fixture `tests/hub/fixtures/lockdown/nanomq_pwd.stock` is the two lines `"admin": "public"` and `"client": "public"` from public NanoMQ 0.23.1 `etc/nanomq_pwd.conf`.
`acl.golden` is spec §7.4's ACL text with `fu`/`hu` filled in. It has the three Frigate/HA rules and the final `{"permit": "deny"}`, tab-indented as in the spec. It has no comment lines.

- [ ] **Step 2: Run it and see it fail.** Expected: FAIL (the script is missing).
- [ ] **Step 3: Implement.**
  - Terminal check first: `{ : < /dev/tty; } 2>/dev/null || { echo "mqtt-auth: needs the maintainer's own terminal (passwords are typed, never piped)" >&2; exit 2; }`.
  - Reading: `stty -echo < /dev/tty; trap 'stty echo < /dev/tty' EXIT INT TERM; IFS= read -r p1 < /dev/tty; …`. Prompts go to `/dev/tty`.
  - Writes:
    1. `umask 077; tmp=$(mktemp "$NDIR/.nanomq_pwd.XXXXXX")`;
    2. write the content;
    3. re-read `tmp`: the entry count equals the expected count, and every entry passes the password rule;
    4. `sync "$tmp" && mv -f "$tmp" "$NDIR/nanomq_pwd.conf" && sync "$NDIR"`.
  - On failure, remove `tmp` and exit 1. The ACL is written the same way, mode 0600.
- [ ] **Step 4: Run it and see it pass.**
- [ ] **Step 5: Mutants:**
  - "M20 echo left on": delete `stty -echo < /dev/tty;`. A1's transcript check goes red: the pty echoes the typed password.
  - "M21 last account removable": drop the count guard in `pwd-remove`.
  - "M22 no final deny": delete the `{"permit": "deny"}` line from the ACL writer.

  Expected: three `killed`.
- [ ] **Step 6: Commit** `feat(w18): mqtt-auth.sh writes NanoMQ password/ACL files atomically from the terminal; refuses empty, stock and weak lists`.

---

### Task 6: Broker config checker (`nanomq-conf-check.sh`)

**Files:**
- Create: `tests/hub/lockdown/nanomq-conf-check.sh`, fixtures `tests/hub/fixtures/lockdown/nanomq.{stock,target,commented-include,wrong-path,ws-on,bind-any}.conf`
- Test: `tests/hub/lockdown-conf-check.test.sh`, `tests/hub/lockdown-conf-check.mutate.sh`

**Interfaces:**
- Produces: `nanomq-conf-check.sh [--conf F] [--pwd F] [--acl F] [--bind ADDR]`. The defaults are the hub paths and `127.0.0.1:1883`; `--bind 0.0.0.0:1883` is the Q1 = 2 interim.
- Output: one line per check, `ok   - <key>` or `FAIL - <key>: <why>`. Exit 0 iff all are ok.
- Keys: `allow_anonymous`, `no_match`, `deny_action`, `password-include`, `password-file`, `acl-include`, `acl-file`, `acl-users-match`, `bind`, `ws-listener`.

- [ ] **Step 1: Failing suite.**
  - `nanomq.stock.conf` holds the `listeners.tcp`, `listeners.ws` and `auth` blocks of public NanoMQ 0.23.1 `etc/nanomq.conf` (MIT), as excerpted in this plan's research. Its first line is `# fixture: blocks from nanomq 0.23.1 etc/nanomq.conf`.
  - `nanomq.target.conf` is the same, with spec §7.4's blocks applied: `bind = "127.0.0.1:1883"`, the ws block deleted, and the auth block as in §7.4 with the include paths set to the test's files via `@PWD@` and `@ACL@`, which the test seds.

  Cases:
  - `target` plus a valid 0600 pwd file (2 entries) and the matching ACL: rc 0, every key `ok`;
  - `stock`: rc 1, with FAIL on `allow_anonymous`, `no_match`, `password-include`, `acl-include`, `bind` and `ws-listener`;
  - `commented-include` (the target with `# password = {include …}`): `FAIL - password-include`;
  - `wrong-path`: `FAIL - password-file: missing`;
  - an empty pwd file (only the header line): `FAIL - password-file: no accounts (NanoMQ FAILS OPEN)`;
  - a pwd file with mode 644: `FAIL - password-file: mode 644, want 600`;
  - a stock `"admin": "public"` entry: `FAIL - password-file: weak or stock entry`;
  - an ACL whose last rule is not deny: `FAIL - acl-file`;
  - an ACL user without a pwd entry: `FAIL - acl-users-match`;
  - `ws-on`: `FAIL - ws-listener`;
  - `bind-any` without `--bind`: `FAIL - bind`, and with `--bind 0.0.0.0:1883`: `ok`.
- [ ] **Step 2: Run it and see it fail.**
- [ ] **Step 3: Implement.** One `awk` pass over the conf. It skips lines whose first non-blank character is `#`. It tracks block nesting with a stack (`name {` pushes, `}` pops). Include lines are matched first, as `^[[:space:]]*(password|acl)[[:space:]]*=[[:space:]]*\{include "([^"]+)"\}`, because they open and close on one line. The pass prints `key=value` facts, and the shell checks them. File checks: `stat -c %a`; the entry regex `^"[A-Za-z0-9_-]+": "[A-Za-z0-9]{20,}"$` (every other non-comment, non-blank line is weak); the last rule line before `]` must be exactly `{"permit": "deny"}`; and the username sets in the ACL and the pwd file must be equal.
- [ ] **Step 4: Run it and see it pass.**
- [ ] **Step 5: Mutants:**
  - "M23 commented include accepted": let the include regex accept a leading `#`;
  - "M24 empty list accepted": drop the entry-count check.

  Expected: both `killed`.
- [ ] **Step 6: Commit** `feat(w18): nanomq-conf-check.sh catches every NanoMQ fail-open config (spec 3.5) before the broker is trusted`.

---

### Task 7: Anonymous-refused check (`mqtt-anon-check.sh`, PD7, spec V7/V8)

**Files:**
- Create: `tests/hub/lockdown/mqtt-anon-check.sh`, stub `tests/hub/fixtures/lockdown-stub/bin/nanomq.cli`
- Test: `tests/hub/lockdown-anon-check.test.sh`, `tests/hub/lockdown-anon-check.mutate.sh`

**Interfaces:**
- Produces: `mqtt-anon-check.sh --user U --topic T [--host 127.0.0.1] [--port 1883]`. It reads U's password from `/dev/tty` (echo off). The CLI comes from `HUBFW_MQTT_CLI` (default `nanomq.cli`).
- Each run uses `nonce=$(od -An -N6 -tx1 /dev/urandom | tr -d ' \n')`. Messages: `w18-anon-$nonce`, `w18-wrongpw-$nonce`, `w18-auth-$nonce`.
- Exit codes:
  - 0 `PASS: anonymous and wrong-password publishes refused; logged-in control arrived`;
  - 1 `FAIL-OPEN: an anonymous publish arrived` or `FAIL-OPEN: a wrong-password publish arrived`;
  - 2 `INCONCLUSIVE: the logged-in control message did not arrive (broker down, wrong password or ACL?)`, also for a missing terminal or bad arguments.
- The stub broker:
  - `$ST/mode` is `secure|open|wrongpw-open|down`; `$ST/users` holds `user:password`;
  - `pub` appends `topic|msg` to `$ST/bus` when it is authorised;
  - `sub` prints the bus messages for its topic when it is authorised, polls every 0.2 s, and writes its pid to `$ST/sub.pid`.

- [ ] **Step 1: Failing suite.** The tty runs are as in Task 5; the password is generated at test time and written to `$ST/users`.
  - K1 `secure`: rc 0 and `PASS`.
  - K2 `open`: rc 1 and `FAIL-OPEN: an anonymous`.
  - K3 `down`: rc 2, `INCONCLUSIVE`, and no `PASS`.
  - K4 `wrongpw-open`: rc 1 and `FAIL-OPEN: a wrong-password`.
  - K5: the password never appears in the transcript.
  - K6: no terminal gives rc 2.
  - K7: after every case, the pid in `sub.pid` is not running (`kill -0` fails).
  - K8: the anonymous `pub` call in `$ST/calls` carries neither `-u` nor `-P`.
- [ ] **Step 2: Run it and see it fail.**
- [ ] **Step 3: Implement.**
  1. Start `timeout 15 "$CLI" sub -h H -p P -u U -P "$pw" -t T > "$tmp"` in the background, then `sleep 2`.
  2. Publish, each one under `timeout 5 … || true`: anonymously (`pub -h H -p P -t T -m w18-anon-$nonce`), with a wrong password (`-u U -P "w18wrong$nonce"`), and logged in.
  3. `sleep 2`, then `kill` the subscriber and `wait`.
  4. Decide in this order: an anonymous message seen gives 1; a wrong-password message seen gives 1; no `w18-auth-$nonce` gives 2; else 0.

  The script never echoes `$pw`, and `set +x` is forced at the top.
- [ ] **Step 4: Run it and see it pass.**
- [ ] **Step 5: Mutants:**
  - "M25 no positive control": drop the `w18-auth` check. K3 then exits 0, and the suite goes red.
  - "M26 no anonymous publish": delete the anonymous `pub` line.

  Expected: both `killed`.
- [ ] **Step 6: Commit** `feat(w18): mqtt-anon-check.sh, end-to-end anonymous/wrong-password refusal with a positive control (spec V7/V8)`.

---

### Task 8: Inventory sampler and validity-gated summary (spec §7.1, D13, PD9)

**Files:**
- Create: `tests/hub/lockdown/hub-port-sample.sh`, `tests/hub/lockdown/hub-port-summary.sh`, fixtures `tests/hub/fixtures/lockdown/ss.*.txt`
- Test: `tests/hub/lockdown-inventory.test.sh`, `tests/hub/lockdown-inventory.mutate.sh`

**Interfaces:**
- Produces:
  - `hub-port-sample.sh OUTFILE [MINUTES=1440]`. It runs on the laptop. Each minute it calls `${HUBFW_HUB_EXEC:-tests/hub/ssh-exec.sh} exec 'ss -Htn state established'` (the `M7C_HUB_*` env as for `ssh-exec.sh`). It writes `<ts> SAMPLE rc=<rc>`, then the spec §7.1 classified lines. The ports are `22 443 1880 1883 3000 8083 8091 8123 8971 18555`. `HUBFW_SAMPLE_SLEEP` defaults to 60.
  - `hub-port-summary.sh [--redact] OUTFILE EXPECTED`:
    - it prints `coverage <ok>/<EXPECTED> (<pct>%)` and `longest gap <n> samples`;
    - under 95 % it prints `INVALID: coverage below 95%: no conclusion about peers`, exits 1 and prints **no** peer table;
    - otherwise it prints `count port peer` for `remote` lines, sorted by count, and `port <p> NONE SEEN` for each port with no remote peer;
    - `--redact` replaces each peer with `peer#<n>` (n in order of first appearance).

- [ ] **Step 1: Failing suite.**
  - The fixtures are `ss` lines with `192.0.2.10`, `198.51.100.7`, `[::ffff:127.0.0.1]`, `[2001:db8::5]` and `[fe80::1%eth0]` peers on ports 8123 and 22.
  - The stub exec reads a scripted sequence of `rc:fixture` lines from `$ST/script`.
  - Cases:
    - V1: classification (`loopback`, `self`, `remote`) for IPv4, v4-mapped and IPv6;
    - V2: an `rc=3` minute writes only its heartbeat;
    - V3: the port list includes 8971;
    - Y1: full coverage gives the table, plus `NONE SEEN` for 1883;
    - Y2: coverage at 50 % gives rc 1, `INVALID`, and no line starting with a digit followed by a port;
    - Y3: `--redact` output matches no `[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+` and no `:[0-9a-f]*:`;
    - Y4: the gap length is reported.
- [ ] **Step 2: Run it and see it fail.**
- [ ] **Step 3: Implement.** The sampler is spec §7.1's loop with the `ssh` line replaced by the exec call and the sleep parameterised. The summary uses `awk`.
- [ ] **Step 4: Run it and see it pass.**
- [ ] **Step 5: Mutant** "M27 no coverage gate": the `INVALID` branch is disabled. Y2 must go red.
- [ ] **Step 6: Commit** `feat(w18): inventory sampler via the existing master and a summary that never reads a dead sample as no peers`.

---

### Task 9: Health gate and fresh-SSH check (PD8)

**Files:**
- Create: `tests/hub/lockdown/hub-health.sh`, `tests/hub/lockdown/ssh-fresh-check.sh`, stubs `journalctl`, `findmnt` and `ssh` in `lockdown-stub/bin`
- Test: `tests/hub/lockdown-health.test.sh`, `tests/hub/lockdown-health.mutate.sh`

**Interfaces:**
- Produces: `hub-health.sh`. It takes no arguments, is read-only, and can run through `ssh-exec.sh exec "$(cat tests/hub/lockdown/hub-health.sh)"` without being copied to the hub. Overrides: `HUBFW_SYS` (`/sys`), `HUBFW_PROC` (`/proc`). Output lines:
  - `uptime <min> min`;
  - `undervoltage-24h <n>` (`journalctl -k --since -24h | grep -ci 'under-\?voltage'`);
  - `throttle-alarm <0|1|n/a>`: `in0_lcrit_alarm` of the hwmon whose `name` is `rpi_volt`, n/a if absent [UNVERIFIED path on the hub];
  - `writable <rw|ro>` (`findmnt -no OPTIONS /writable`, first field);
  - `fs-errors-this-boot <n>` (`journalctl -k -b | grep -cE 'EXT4-fs error|I/O error|Remounting filesystem read-only'`);
  - `boots-7d <n|n/a>` (`journalctl --list-boots --since -7d`, n/a without a persistent journal).
- Verdict: `STOP` (rc 1) if undervoltage-24h > 0, throttle-alarm = 1, writable = ro, or fs-errors > 0. `WARN` (rc 0) if uptime < 30. Otherwise `OK` (rc 0). The verdict line is last: `verdict STOP: <reasons>`.
- Produces: `ssh-fresh-check.sh TARGET` (laptop, the maintainer's own ssh config). It runs `${HUBFW_SSH:-ssh} -o ControlMaster=no -o ControlPath=none -o ConnectTimeout=10 -o PasswordAuthentication=no -o KbdInteractiveAuthentication=no "$TARGET" 'echo fresh-ssh-ok'` under `timeout 60`, and prints `PASS fresh ssh` (rc 0) only if the output is exactly `fresh-ssh-ok`. Otherwise it prints `FAIL fresh ssh` (rc 1). An empty target gives rc 2.

- [ ] **Step 1: Failing suite.**
  - E1: all clear gives `verdict OK`, rc 0.
  - E2: one undervoltage line in the last 24 h gives `STOP`, rc 1, with the reason `undervoltage`.
  - E3: `in0_lcrit_alarm=1` gives STOP.
  - E4: `/writable` `ro,…` gives STOP.
  - E5: an `EXT4-fs error` gives STOP.
  - E6: uptime 600 s gives `WARN`, rc 0.
  - E7: no rpi hwmon gives `throttle-alarm n/a` and no STOP from it.
  - E8: the script contains no write: no `>` redirection to anything other than `/dev/null`, and no `rm`, `touch`, `mv`, `tee` or `sed -i` (grep the source).
  - Q1: the stub ssh gets both `ControlMaster=no` and `ControlPath=none`.
  - Q2: the exact token gives PASS; `fresh-ssh-ok extra` gives FAIL rc 1; ssh rc 255 gives FAIL rc 1; no target gives rc 2.
- [ ] **Step 2: Run it and see it fail.** **Step 3: Implement.** **Step 4: Run it and see it pass.**
- [ ] **Step 5: Mutant** "M28 undervoltage ignored": drop that clause from the STOP condition. E2 must go red.
- [ ] **Step 6: Commit** `feat(w18): read-only hub health gate (undervoltage, read-only disk, fs errors) and fresh-ssh check`.

---

### Task 10: Operator runbook and its lint

**Files:**
- Create: `docs/w18-hub-lockdown-runbook.md`, `tests/hub/lockdown-runbook.test.sh`

**Interfaces:**
- Consumes: every script path and subcommand above.
- Produces: the runbook, in which each step is a `### <ID>. [<LABEL>] <title>` heading. The labels are `[LAPTOP]` (no hub contact), `[HUB]` (needs the maintainer's go; the orchestrator runs it through `tests/hub/ssh-exec.sh`, or the maintainer from a card), and `[HUB, maintainer only]` (passwords, recovery keys, editors: the maintainer's own terminal, `ssh -t`, never through the master). Every HUB step section contains three lines: `Run:` (the exact commands, in a code block), `Rollback:` (exact commands, or `none: read-only`) and `SSH check:`, which is always `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>` run by the maintainer, expecting `PASS fresh ssh`.

- [ ] **Step 1: Failing lint suite** (`tests/hub/lockdown-runbook.test.sh`):
```bash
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
# R6: no password-shaped literal; P/B steps that read passwords are maintainer-only
check "R6 pwd-init/pwd-set/anon-check only in maintainer-only steps" "" "$(awk '/^### /{m=($0~/maintainer only/)} /(pwd-init|pwd-set|mqtt-anon-check)/&&!m{print FILENAME":"NR}' "$R")"
# R7: hygiene: no private IPv4 literal, no email
check "R7 no private IPv4" 0 "$(grep -cE '\b(10\.[0-9]+\.[0-9]+\.[0-9]+|192\.168\.[0-9]+\.[0-9]+|172\.(1[6-9]|2[0-9]|3[01])\.[0-9]+\.[0-9]+)\b' "$R")"
check "R7 no email" 0 "$(grep -cE '[A-Za-z0-9._-]+@[A-Za-z0-9-]+\.[A-Za-z]' "$R")"
# R8: the health gate opens every change phase, and every unfilled-placeholder warning is present
check "R8 health gate before B1, U1, U3, U6" 4 "$(grep -cE '^Gate: run H0 first' "$R")"
has "R8 placeholder warning" "Never paste a line that still has" "$R"
```
- [ ] **Step 2: Run it and see it fail** (no runbook yet).
- [ ] **Step 3: Write the runbook.** The steps, in this order, each with the fields above. The commands are the spec §8 ones, except where noted:
  - `## Stop rule`. Do not start or continue a HUB change step when:
    - H0 says `verdict STOP`;
    - the fresh SSH check fails;
    - a step's check fails (run its rollback, then stop);
    - the hub rebooted since the step started;
    - the maintainer has not said go for **this** step.
    
    STOP from H0 is the maintainer's to override, explicitly, for that step only. Recommend fixing the power supply first (new fact).
  - `## Who runs what`: the labels above. The orchestrator's command form is `M7C_HUB_SOCK=… M7C_HUB_TARGET=… bash tests/hub/ssh-exec.sh exec '<cmd>'`. The maintainer's form is `ssh -t -o ControlMaster=no -o ControlPath=none <HUB_SSH> '<cmd>'`.
  - **H0 [HUB] health gate** (read-only, no copy): `bash tests/hub/ssh-exec.sh exec "$(cat tests/hub/lockdown/hub-health.sh)"`. It opens every phase: each of B1, U1, U3 and U6 starts with the line `Gate: run H0 first; STOP means stop.`
  - **P0 [HUB, maintainer only]**: spec P0.
  - **P1a–P1h [HUB]**: spec P1a–P1h, plus **P1i**: `sudo iptables-legacy -S ufw-user-input | grep -- '--dport 22'; sudo ip6tables-legacy -S ufw6-user-input | grep -- '--dport 22'`. Expected: one `-A ufw[6]-user-input -p tcp -m tcp --dport 22 -j ACCEPT` line each, the shape `bootcheck`'s `ssh_live` matches. If the shape differs, stop and adjust `ssh_live` in the repo first.
  - **P2 [LAPTOP]**: the owner questions (spec P2), answered through the orchestrator.
  - **P3 [HUB] inventory re-run**: `bash tests/hub/lockdown/hub-port-sample.sh <scratch>/w18-sample.txt 1440` in the background; then **P3s [LAPTOP]** `bash tests/hub/lockdown/hub-port-summary.sh --redact <scratch>/w18-sample.txt 1440`. An `INVALID` result is not a pass: re-run after the gap. The outfile stays in a scratch directory, never in a repo.
  - **P4 [HUB]**: spec P4, plus `command -v nanomq.cli`.
  - **B0 [HUB]**: spec B0 backups. **RB-B**: spec RB-B.
  - **B1 [HUB] copy the broker scripts**, preceded by the Gate line. For each of `mqtt-auth.sh`, `nanomq-conf-check.sh` and `mqtt-anon-check.sh`: `bash tests/hub/ssh-exec.sh put tests/hub/lockdown/<f> /root/hub-fw/<f>`. Expected: `PUT OK … sha256 …`. Rollback: `rm /root/hub-fw/<f>`.
  - **B2 [HUB, maintainer only] accounts.** Run `sudo sh /root/hub-fw/mqtt-auth.sh pwd-init <MQTT_USER_FRIGATE>`, then `pwd-set <MQTT_USER_HA>`, then `pwd-set <MQTT_USER_PROBE>`. Each prompts twice. Values come from spec B1's generator, run at the same terminal, and go into the maintainer's password manager.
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
    - then `exec 'chmod 0644 /etc/systemd/system/hub-ufw-guard.service /etc/systemd/system/hub-fw-shield.service /etc/systemd/system/hub-fw-lift.service && systemctl daemon-reload && systemctl enable hub-ufw-guard.service hub-fw-shield.service hub-fw-lift.service && cp -a /var/snap/ufw/current/etc /root/hub-fw/ufw-etc.pre-w18 && sh /root/hub-fw/ufw-guard.sh status'`.
    - Rollback: `systemctl disable` the three units, `rm` them, `daemon-reload`.
    - Note: the shield acts only at the next boot (U6), and the lift unit only after a boot.
  - **U2 [HUB] hold refreshes**: `sudo snap refresh --hold=3h`. Rollback: `--unhold`.
  - **U3 [HUB] arm, then edit**, preceded by the Gate line:
    1. `sudo sh /root/hub-fw/ufw-guard.sh arm`;
    2. spec §7.5 B, A (exactly one routed line, D16), C, D, E, with spec §7.5's placeholder-fill rule quoted verbatim ("Never paste a line that still has `<…>` in it." and the `sed`/`grep -c '<'` check);
    3. `sudo sh /root/hub-fw/ufw-guard.sh ssh-allow`;
    4. `sudo ufw reload`, which loads the edited `before*.rules` now, under the timer;
    5. `sync`.
    
    For the inactive case, use spec U3's enable branch with `ufw-guard.sh enable`. Rollback: automatic at 600 s, or `ufw-guard.sh revert` by hand. The spec U3 restore block applies.
  - **U4 [HUB, maintainer only] check and confirm**:
    1. V4 from each home network, and a phone opening HA;
    2. a **new** connection: `ssh -t -o ControlMaster=no -o ControlPath=none <HUB_SSH> 'sudo sh /root/hub-fw/ufw-guard.sh confirm'`.
    
    Expected: `confirmed: …`. `same SSH connection` means the session was not fresh: open a new one. `persisted rules incomplete` means do nothing, and the timer reverts.
  - **U5 [HUB]**: V2 (plus `sudo sh /root/hub-fw/hub-fw-shield.sh status`: `down` before the first reboot), V5, V10 and V12.
  - **U6 [HUB] reboot rehearsal**, preceded by the Gate line:
    1. `sudo sh /root/hub-fw/ufw-guard.sh arm && sudo reboot`;
    2. after 2 min, the maintainer runs a fresh session with V6, `sudo journalctl -b -u hub-fw-shield -u hub-fw-lift -u hub-ufw-guard --no-pager`, and `sudo sh /root/hub-fw/hub-fw-shield.sh status`. Expected: the shield was up and is now `down`; the lift logged `bootcheck: ok`; the revert timer is listed;
    3. confirm as in U4.
    
    If no login is possible within 10 min of boot, wait: the revert runs at 600 s. If the boot check kept the shield, SSH works: debug with `status`.
  - **U7 [HUB]**: `sudo snap refresh --unhold`.
  - **RB-U [HUB]**: spec RB-U, plus `sudo sh /root/hub-fw/hub-fw-shield.sh lift; sudo systemctl disable hub-fw-shield.service hub-fw-lift.service`.
  - **F1–F8 [HUB]**: the spec §8.4 fallback. First disable the shield and lift units (the fallback unit is already ordered before the network), and copy with `ssh-exec.sh put`. The `hub-fw.sh` settings are filled on the laptop in a scratch copy, never in the repo.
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
Expected: no `FAIL`, every mutant `killed` (M1–M28), and no `RED`.

- [ ] **Step 2: Hygiene, without writing any name into the repo**

```bash
F=$(git diff --name-only origin/main...HEAD)
git grep -n -i -F "$(git config user.name | awk '{print $1}')" -- $F; echo "name hits: $?"        # expected 1 (no hits)
git grep -nE '\b(10\.[0-9]+\.[0-9]+\.[0-9]+|192\.168\.[0-9]+\.[0-9]+|172\.(1[6-9]|2[0-9]|3[01])\.[0-9]+\.[0-9]+)\b' -- $F; echo "private IPv4 hits: $?"   # expected 1
git grep -nE '\b(he|him|his|she|her)\b' -- docs/w18-hub-lockdown-runbook.md tests/hub/lockdown; echo "pronoun hits: $?"   # expected 1
git log --format=%B origin/main..HEAD | grep -i -F "$(git config user.name | awk '{print $1}')"; echo "commit-message name hits: $?"   # expected: only 7cab51a's, which is reported, not rewritten
```

- [ ] **Step 3: Report.** Report the head commit, every suite's result and mutant count, the hygiene output, and the open items: the 7cab51a reword; PD2/PD3 needing a ruling; every UNVERIFIED hub fact the runbook checks first (P1h, P1i, the rpi hwmon path, the `sshd-session` name on Core 26, `nanomq.cli` presence).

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
