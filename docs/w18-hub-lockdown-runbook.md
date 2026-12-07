# W-18 hub lockdown: operator runbook

This runbook is the step list for locking down the hub: logins on its MQTT broker first, then the host firewall (the ufw snap under a lock-out guard), with the own-script fallback at the end. The commands come from the design spec, `docs/superpowers/specs/2026-11-13-hub-lockdown-design.md` (§7.5 and §8); the reasons are there (§3.5, D2, D6, D8, D14, D16, D18). Where this runbook differs from the spec's §8, it says so. The scripts it names live in `tests/hub/lockdown/`, and `tests/hub/lockdown-runbook.test.sh` lints this file.

**Placeholders.** Every `<…>` is a placeholder: `<HUB_SSH>` (the maintainer's ssh destination for the hub), `<HUB_HOST>` (the hub's LAN address), `<LAN_CIDR_1>` (the hub's own network), `<LAN_CIDR_2>` (the Wi-Fi network), `<FRIGATE_HOST>`, `<MQTT_USER_FRIGATE>`, `<MQTT_USER_HA>`, `<MQTT_USER_PROBE>` (and `<MQTT_USER_NODERED>`, `<MQTT_USER_ZWAVE>` only if P2 says so), `<MQTT_PASSWORD_PROBE>` (the probe's throwaway password, typed by the maintainer in B6 only), `<LAN6_CIDR>` (a routed IPv6 prefix, only if P1E finds one), `<socket>` and `<target>` (the orchestrator's ssh master), `<scratch>` (a scratch directory outside any repo), `<outfile>` (the inventory file name that P3 prints), `<fwdir>` (the scratch directory that F1 step 2 prints). The syntax placeholders in this text (`<cmd>`, `<file>`, `<local file>`, `<hub path>`, `<hex>`, `<f>`) stand for the obvious value. **Never paste a line that still has `<…>` in it.** To the shell, `<LAN_CIDR_1>` is an input redirection, not an argument. Real values never go into this repo.

**Step IDs are upper case**, because the lint's step pattern is `[A-Z][A-Z0-9-]*`: `P1A`…`P1I` here are the spec's P1a…P1i, `P3S` is the summary half of P3, and `B7B` is the re-check after the probe is gone.

## Stop rule

Do not start or continue a HUB change step when:

- H0 says `verdict STOP`;
- the fresh SSH check fails (`FAIL fresh ssh`);
- a step's check fails (run its rollback, then stop);
- the hub rebooted since the step started (U6's own reboot and F7's own reboot are the planned exceptions);
- P1F found more than the two home networks and the maintainer has not yet said whether the Frigate UI (8971) should be reachable from the new one (P1F; this blocks U3 and F1);
- the maintainer has not said go for **this** step. The one exception is U4, which has no go of its own: the U3 go covers it, and it runs inside U3's 600 s window.

A STOP from H0 is the maintainer's to override, explicitly, for that step only. That includes S8's `journal-unreadable` and `volatile-journal(…)`, and `journal-query-failed` (ruling R6: a journal query that failed), which all mean H0 cannot see the power or disk history it checks. Before overriding any of them, the recommendation is to fix the power supply first: undervoltage on this hub is a new fact, and a firewall change on a hub that browns out is how a half-written rule file happens.

Exit codes that are never a pass:

- `tests/hub/ssh-exec.sh` exit 3: the orchestrator's master is gone. Stop. Do not open a new connection; ask the maintainer. The exception is right after U6's or F7's own `reboot`, where it is expected; the maintainer re-opens the master before the next orchestrator step.
- `mqtt-auth.sh` and `mqtt-anon-check.sh` exit 130 (Ctrl-C) or 143 (TERM): the script was stopped and turned the terminal echo back on. Not passed: run the line again.
- `mqtt-anon-check.sh`: only exit 0 passes. Exit 1 is FAIL-OPEN (RB-B now). Exit 2 is INCONCLUSIVE: the logged-in control did not arrive, the prompt got EOF, or `stty -echo` failed. Fix the cause and run it again; never proceed on 2.

## Who runs what

Each step is a `### <ID>. [<LABEL>] <title>` heading. The labels:

- `[LAPTOP]`: no hub contact.
- `[HUB]`: needs the maintainer's go for this step. The orchestrator runs it through its existing ssh master with `tests/hub/ssh-exec.sh`, or the maintainer runs it from a card.
- `[HUB, maintainer only]`: passwords, recovery keys, editors. The maintainer's own terminal, `ssh -t`, never through the master and never from a Chim card or a `!` command (S11).

S11, verbatim: "A maintainer-only step never runs from a Chim card or a `!` command: both print into an agent's transcript."

The orchestrator's command form (it may export the two variables once per shell instead; they never go into a file):
```sh
M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> bash tests/hub/ssh-exec.sh exec '<cmd>'
```
`exec` runs `<cmd>` as root (`sudo -n sh -c`), so the `sudo` in front of a hub command is a no-op there. That shell has **no `set -e`**: a failed line does not stop the lines after it. So a Run block is passed whole (`bash tests/hub/ssh-exec.sh exec "$(cat <file>)"` with the block saved in `<scratch>/<file>`, as H0 does with its script) **only** when it is read-only, or when each line may run whatever the line before it did. Where a later line must not run after an earlier one failed, the block chains them with `&&` or a `||` guard, or it is split into numbered invocations with an explicit stop after each (U3). Run those one at a time and read each output before the next. Copies to the hub use `bash tests/hub/ssh-exec.sh put <local file> <hub path>`, which prints `PUT OK <hub path> sha256 <hex>` and leaves the file root-owned, mode 0600.

The maintainer's command form, a new connection that bypasses any master:
```sh
ssh -t -o ControlMaster=no -o ControlPath=none <HUB_SSH> '<cmd>'
```
(or the same without `'<cmd>'` for an interactive session, typing the commands at the prompt).

Every HUB step has three lines: `Run:` (the exact commands, in a code block), `Rollback:` (exact commands, or `none: read-only`) and `SSH check:`, which is always `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`, run by the maintainer on the laptop, expecting `PASS fresh ssh`. On `FAIL fresh ssh`, do not go on; if a revert timer is armed, let it run.

The health gate H0 opens every change phase: each of B1, U1, U3, U6 and F3 starts with the line `Gate: run H0 first; STOP means stop.`

**Sessions.** S1 is the session that makes a change (the orchestrator's master, or the maintainer's first session). S2 is a fresh-connection proof session, opened with the maintainer's form above. A plain `ssh` through a ControlMaster reuses the old connection and proves nothing.

## Health gate

### H0. [HUB] Health gate (read-only, no copy)

Run:
```sh
M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> bash tests/hub/ssh-exec.sh exec "$(cat tests/hub/lockdown/hub-health.sh)"
```
Expected: one `key value` line per fact (`uptime-min`, `journal-readable`, `journal-boots`, `undervoltage-24h`, `throttle-alarm`, `writable`, `disk-errors-this-boot`, `bootcheck-failed`, `shield` (the IPv4 boot shield), `shield6` (the IPv6 one), `ufw-enabled`), then `verdict OK` (exit 0), `verdict WARN: …` (exit 0) or `verdict STOP: …` (exit 1).

- `STOP` reasons: `journal-unreadable`, `volatile-journal(undervoltage-before-this-boot-is-invisible)`, `journal-query-failed`, `undervoltage`, `undervoltage-alarm`, `writable-not-rw`, `disk-errors` (EXT4 errors, I/O errors, a read-only remount, a hung task, or an mmc/mmcblk timeout or error line). Apply the stop rule.
- `WARN` reasons (`bootcheck-failed`, `shield-still-up` (either shield still up 10 min or more after boot), `booted-N-min-ago`) do not stop by themselves. Read them out with the go request for the next step.

Rollback: none: read-only.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`, run by the maintainer; expected `PASS fresh ssh`.

## Preflight (read-only)

### P0. [HUB, maintainer only] Recovery readiness

It prints the disk recovery key, which must never reach an agent's transcript. Find out whether the data partition is encrypted and whether a console login exists; the last-resort disk route (R1) depends on both.

Run (in the maintainer's own `ssh -t -o ControlMaster=no -o ControlPath=none <HUB_SSH>` session):
```sh
sudo snap recovery --show-keys 2>&1 | head -3     # keys shown => FDE is on: store them in the maintainer's password manager
grep -c . /var/lib/extrausers/shadow 2>/dev/null   # >0 => some local user exists; whether it has a console password is the maintainer's to know
```

Rollback: none: read-only.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### P1A. [HUB] Who owns each port

Fills the Owner column in spec §6 for 3000, 18555 and the two UDP ports; amend §6 if any owner differs.

Run:
```sh
sudo ss -ltnup
```

Rollback: none: read-only.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### P1B. [HUB] Tools and front end

All paths must print. `iptables -V` is expected to say `(nf_tables)` (H2); the `-legacy-save` tools only read the legacy view.

Run:
```sh
command -v iptables ip6tables iptables-save ip6tables-save iptables-legacy iptables-legacy-save ip6tables-legacy ip6tables-legacy-save systemd-run timeout
sudo iptables -V; sudo ip6tables -V
```

Rollback: none: read-only.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### P1C. [HUB] Baseline

Kept in a root-only persistent place, because a 24 h inventory may span a reboot. It writes only the four `pre.*` files under `/root/hub-fw`.

Run:
```sh
sudo install -d -m 0700 /root/hub-fw
sudo sh -c 'cd /root/hub-fw && iptables-save > pre.nft.v4 && ip6tables-save > pre.nft.v6 && iptables-legacy-save > pre.legacy.v4 && ip6tables-legacy-save > pre.legacy.v6'
sudo grep -c '^:DOCKER' /root/hub-fw/pre.nft.v4 /root/hub-fw/pre.legacy.v4      # record which view holds Docker's chains
sudo grep -E '^-A INPUT' /root/hub-fw/pre.*.v4 /root/hub-fw/pre.*.v6 | grep -v -E -- '-j ufw6?-'   # expected: nothing besides ufw's jumps
```
Record which backend shows `:DOCKER` chains (expected ≥ 1 in exactly one view while Docker runs, or 0 in both if Docker uses its native nftables). Zero in the nft view is not a stop on its own. If **any other** `-A INPUT` line exists in **either** backend (ufw's own `-A INPUT -j ufw-…` jumps are filtered out), **stop** and add its ports to §6.

Rollback: none: read-only (the `pre.*` files are a record; never `iptables-restore` them).

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### P1D. [HUB] Docker-published LAN ports

These bypass INPUT (D7).

Run:
```sh
sudo grep -h -E '^-A DOCKER .*DNAT' /root/hub-fw/pre.nft.v4 /root/hub-fw/pre.legacy.v4 | grep -v -- '-d 127\.'
```
Expected: nothing. Any line left is a LAN-published port: add it to §6 and **stop**.

Rollback: none: read-only.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### P1E. [HUB] IPv6 prefix

A global or ULA address means: put that prefix in `LAN6` (fallback) and add the C and E lines of §7.5 again with `<LAN6_CIDR>`.

Run:
```sh
ip -6 addr show scope global
```

Rollback: none: read-only.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### P1F. [HUB] Every home IPv4 network

The hub's own route shows only `<LAN_CIDR_1>`. Read it from the default-route interface, so the Docker bridges do not show up.

Run:
```sh
ip -4 route show scope link dev "$(ip -4 route show default | awk '{print $5; exit}')"
```
The other networks (`<LAN_CIDR_2>` for the Wi-Fi the laptop and phones use, plus any guest or IoT network) cannot be seen from the hub: get them from the router's LAN/DHCP settings or from the maintainer. Never assume a single network. Write the list down (outside the repo): each network gets its own C and E lines in §7.5, and its own V4 run. Discovery (D) is for `<LAN_CIDR_1>` only.

**STOP if the list has more than the two home networks the maintainer named** (`<LAN_CIDR_1>` and `<LAN_CIDR_2>`): ask the maintainer whether the Frigate UI (TCP 8971) should be reachable from the new network, and do it before U3 (the guarded ufw edit) and before F1 (the fallback copy). The ufw path has no 8971 rule for a new network, but the fallback's `TCP_LAN4` would open 8971 to every `LAN4` network, and `LAN4` also carries 8123 and the other LAN holes, so the new network cannot simply be left out of it. This runbook gives no command for that case: tell the controller the maintainer's answer, and the controller decides how the fallback handles it (spec D19, point 4).

Rollback: none: read-only.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### P1G. [HUB] ufw state and Docker's backend

Run:
```sh
sudo ufw status verbose
sudo ufw status numbered
sudo iptables-legacy -S | grep '^-P'; sudo ip6tables-legacy -S | grep '^-P'
sudo iptables-legacy-save | grep -c '^:DOCKER'; sudo iptables-save | grep -c '^:DOCKER'
sudo grep -cE '^(IPV6|MANAGE_BUILTINS|DEFAULT_(INPUT|OUTPUT|FORWARD)_POLICY)=' /var/snap/ufw/current/etc/default/ufw   # S7: expected 5
```
Record:

- **SSH.** If no rule allows `22/tcp` from anywhere, only SSH sessions that are already open survive, and every new SSH connection is dropped. U0 fixes it at once.
- **Routed default vs D16.** The legacy `:DOCKER` count is `0` (case A) and `Default:` shows `deny (routed)`: the legacy `FORWARD DROP` is already dropping new connections from bridge containers, and U3 sets `allow routed` under the guard. The count is `> 0` (case B): `deny (routed)` is right. Both counts `0` while Docker runs: treat it as case A.
- **Which networks the existing rules cover.** Compare them with the P1F list. U0 adds what is missing for 8123.
- **Every rule that is there now**, numbered, so U3's edit and any later rollback can be compared with it.

> **Frigate UI, TCP 8971 (decided):** the hub's ufw already has two IPv4 allow rules for TCP 8971 (the Frigate UI), one from `<LAN_CIDR_1>` and one from `<LAN_CIDR_2>`. They were added on the maintainer's instruction on 22 Nov, and they are expected in `ufw status numbered`: they are not a stop. They stay exactly as they are. This runbook never adds, changes or deletes an 8971 rule on the ufw path. There is no IPv6 8971 rule: the instruction named the two home networks only, and Home Assistant reaches Frigate over loopback.

Rollback: none: read-only.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### P1H. [HUB] Kernel matches, sysctls and interfaces for ufw

Run:
```sh
k=/lib/modules/$(uname -r); for m in xt_conntrack xt_addrtype xt_limit xt_LOG xt_tcpudp xt_hl ip6t_rt ipt_REJECT ip6t_REJECT; do if grep -q "/$m\.ko" "$k/modules.builtin" "$k/modules.dep" 2>/dev/null; then echo "$m ok"; else echo "$m MISSING"; fi; done
sudo iptables-legacy -S ufw-before-input | grep -c ESTABLISHED; sudo ip6tables-legacy -S ufw6-before-input | grep -c -e ESTABLISHED -e hl-eq
sysctl net.ipv4.conf.all.rp_filter net.ipv4.conf.default.rp_filter
ip -4 -br addr show | grep -v -E '^(lo|docker|br-|veth)'
```
Expected: all nine `ok`, and both counts above 0 (the runtime proof that ufw's base rules really loaded). **Any `MISSING` or a count of 0 means switching to the fallback** (F1). If more than one interface listed has an address in a home network, apply D17 in U3.

Rollback: none: read-only.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### P1I. [HUB] The shape of the SSH allow (Amendment 1)

The boot check (D18) recognises the SSH allow by its line in the legacy view: `ufw-guard.sh`'s `ssh_live` matches `-A ufw-(before|user)-input -p tcp (-m tcp )?--dport 22 -j ACCEPT` (v4) and the `ufw6-` twin (v6), with no `-s`.

Run:
```sh
sudo iptables-legacy -S | grep -E -- '--dport 22 '; sudo ip6tables-legacy -S | grep -E -- '--dport 22 '
```
Expected: at least one `-A ufw-user-input -p tcp -m tcp --dport 22 -j ACCEPT` line, and one `-A ufw6-user-input …` line for v6, each with no `-s`. If the hub prints a different shape, **stop**: adjust `ssh_live` in the spec (§7.6) and in the repo first, or every boot would keep the shield and take ufw down.

Rollback: none: read-only.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### P2. [LAPTOP] Ask each owner project

The orchestrator asks each owner project's orchestrator (home-assistant, zwave-js-ui, node-red, nanomq, and the kiosk owner): *"Does anything on another machine use port N on the hub? Does your app take inbound callbacks on any other port? Does your app use MQTT, with which client and which topics? Will HA stay on host networking?"* Record one answer per spec §6 row. A "yes" turns the row into a hole with that owner's source. A "uses MQTT" from node-red or zwave-js-ui adds its account in B2 and B3.

### P3. [HUB] Inventory re-run (only if Q4 = 1)

The orchestrator samples `ss` once a minute for 24 h over its existing master (read-only on the hub; never a new connection). The outfile holds LAN peer addresses: it stays in a scratch directory, never in a repo.

**Use a NEW outfile name on every run** (ruling R5): `hub-port-sample.sh` refuses an OUTFILE that already exists and is not empty (exit 2, before any hub call), so a re-run never mixes old samples with new ones. A timestamp in the name does it.

Run, on the laptop, from the repo root (the sampler calls `tests/hub/ssh-exec.sh` by that path):

1. Pick a new name and record it as `<outfile>` (P3S needs it a day later):
```sh
echo <scratch>/w18-sample-$(date -u +%Y%m%dT%H%M%SZ).txt
```
2. Start the sampler with the orchestrator harness's own background mode, which keeps it running across turns and reports when it exits. Not with a bare `&`: that dies with the shell and reports nothing.
```sh
M7C_HUB_SOCK=<socket> M7C_HUB_TARGET=<target> sh tests/hub/lockdown/hub-port-sample.sh <outfile> 1440
```
Exit 2 at the start (`already exists and is not empty`) means the name was used before: go back to 1.

Rollback: none: read-only (on the hub; on the laptop, delete the outfile when W-18 is done).

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### P3S. [LAPTOP] Inventory summary

Run, after P3 has finished, with the `<outfile>` that P3 recorded:
```sh
sh tests/hub/lockdown/hub-port-summary.sh --redact <outfile> 1440
```
Expected: `coverage N/1440 (P%)`, `longest gap N samples`, then the peer table (`peer#N` instead of addresses, safe for a card) and one `port N NONE SEEN` line per port with no remote peer. Apply D13's rule to the result.

An `INVALID` result (rc 1) is **not** a pass and gives no peer table: coverage below 95 % (a dead master or a hub reboot), or more samples than expected (a stale or reused file). Re-run P3 after the gap, with a **new** outfile name, then P3S on that new file.

### P4. [HUB] Broker state

Run:
```sh
grep -n -E 'allow_anonymous|no_match|include|bind' /var/snap/nanomq/current/nanomq.conf
stat -c '%a %U %n' /var/snap/nanomq/current/nanomq*.conf
command -v nanomq.cli
```
Expected: the auth lines as in H4; include paths under `/var/snap/nanomq/current/` (if they differ, use the hub's paths in §7.4, and pass `--pwd`/`--acl` to `nanomq-conf-check.sh` in B5); mode `644 root`; and a path for `nanomq.cli` (B6 and B7B need it).

Rollback: none: read-only.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

## Broker (B), done before the firewall (D14)

### B0. [HUB] Back up the three broker files

Run B0 **once**. A second run after B2 would overwrite the backups with changed files, and RB-B would then restore the changed state. The first line refuses a second run by itself.

Run:
```sh
[ ! -e /var/snap/nanomq/current/nanomq.conf.pre-w18 ] || { echo 'B0 already ran: backups kept, nothing copied'; exit 1; }
cd /var/snap/nanomq/current && for f in nanomq.conf nanomq_pwd.conf nanomq_acl.conf; do sudo cp -p "$f" "$f.pre-w18" || exit 1; done && sync && ls -l /var/snap/nanomq/current/*.pre-w18
```
Expected: three `*.pre-w18` files. `B0 already ran` is not an error: the existing backups are the right ones. Keep them.

Rollback: none: it only adds the three `*.pre-w18` copies, which RB-B needs; keep them.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### RB-B. [HUB] Broker rollback (any time)

Run:
```sh
cd /var/snap/nanomq/current && for f in nanomq.conf nanomq_pwd.conf nanomq_acl.conf; do sudo cp -p "$f.pre-w18" "$f" || exit 1; done && sudo snap restart nanomq
```
This puts back the broker as it was before W-18: **anonymous access open again**. It is the safe state only in the sense that it is the known one; report it.

Rollback: none: this is the rollback.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### B1. [HUB] Copy the broker scripts

Gate: run H0 first; STOP means stop.

Run (the orchestrator, from the repo root on the laptop):
```sh
bash tests/hub/ssh-exec.sh put tests/hub/lockdown/mqtt-auth.sh /root/hub-fw/mqtt-auth.sh
bash tests/hub/ssh-exec.sh put tests/hub/lockdown/nanomq-conf-check.sh /root/hub-fw/nanomq-conf-check.sh
bash tests/hub/ssh-exec.sh put tests/hub/lockdown/mqtt-anon-check.sh /root/hub-fw/mqtt-anon-check.sh
```
Expected, for each: `PUT OK /root/hub-fw/<f> sha256 <hex>`. Anything else (`SHA MISMATCH`, exit 1) removed the file on the hub: run that line again.

Rollback:
```sh
bash tests/hub/ssh-exec.sh exec 'rm -f /root/hub-fw/mqtt-auth.sh /root/hub-fw/nanomq-conf-check.sh /root/hub-fw/mqtt-anon-check.sh'
```

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### B2. [HUB, maintainer only] Accounts

One password per account, generated at the hub and kept in the maintainer's password manager: Frigate, HA, the probe, and node-red/zwave only if P2 said so. The generator line is part of **this** step (S11), run at the same terminal; it is never run from a card. Auth is still off at this point, so writing the password file changes nothing for clients.

Run (in the maintainer's own `ssh -t -o ControlMaster=no -o ControlPath=none <HUB_SSH>` session):
```sh
head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9'; echo        # once per account; into the password manager
sudo sh /root/hub-fw/mqtt-auth.sh pwd-init <MQTT_USER_FRIGATE>      # prompts twice, echo off
sudo sh /root/hub-fw/mqtt-auth.sh pwd-set <MQTT_USER_HA>
sudo sh /root/hub-fw/mqtt-auth.sh pwd-set <MQTT_USER_PROBE>
```
Add `pwd-set <MQTT_USER_NODERED>` / `pwd-set <MQTT_USER_ZWAVE>` only if P2 said they use MQTT. Each line prompts twice and prints `written: /var/snap/nanomq/current/nanomq_pwd.conf (N account(s))`. `pwd-init` discards the stock pairs. Exit 1 (`the two passwords differ`, `must be 20 or more of A-Z a-z 0-9`, `would leave NO account`, `could not write`) leaves the file unchanged: run the line again. Exit 2: usage, or no terminal (it was not run in the maintainer's own `ssh -t` session). Exit 130 or 143: stopped, echo restored; run the line again.

Rollback: RB-B's command, in this same session.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### B3. [HUB] ACL

Run:
```sh
sudo sh /root/hub-fw/mqtt-auth.sh acl --frigate <MQTT_USER_FRIGATE> --ha <MQTT_USER_HA> --probe <MQTT_USER_PROBE>
```
Add `--nodered <MQTT_USER_NODERED>` / `--zwave <MQTT_USER_ZWAVE>` only if B2 created those accounts: B5 checks that the ACL users and the password users match exactly. Expected: `written: /var/snap/nanomq/current/nanomq_acl.conf`. The file ends with the deny-all rule (spec §7.4, with the probe rule in).

Rollback: RB-B.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### B4. [HUB, maintainer only] Auth on

`sudo nanomq.conf` opens `nanomq.conf` in an editor. Apply the spec §7.4 blocks: `listeners.tcp` bind `"127.0.0.1:1883"` (Q1 = 2: keep `"0.0.0.0:1883"`), the `listeners.ws` block deleted, and the `auth` block (`allow_anonymous = false`, `no_match = deny`, `deny_action = ignore`, the cache, and the `password` and `acl` includes of `/var/snap/nanomq/current/nanomq_pwd.conf` and `/var/snap/nanomq/current/nanomq_acl.conf`). Save: the broker restarts with auth on.

Run (in the maintainer's own `ssh -t -o ControlMaster=no -o ControlPath=none <HUB_SSH>` session):
```sh
sudo nanomq.conf
sudo snap services nanomq                 # expected: active
sudo snap logs nanomq -n 50               # expected: no parse/include error
ls -la /var/snap/nanomq/current/ | grep -E '~$|\.sw[po]$'          # expected: nothing (no editor leftovers)
```
If either of the first two checks fails: RB-B.

Rollback: RB-B's command, in this same session.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### B5. [HUB] Lint the broker config

Run:
```sh
sudo sh /root/hub-fw/nanomq-conf-check.sh
```
With Q1 = 2, add `--bind 0.0.0.0:1883`. Expected: every line `ok   - …` (allow_anonymous, no_match, deny_action, password-include, acl-include, password-file, acl-file, acl-users-match, bind, ws-listener) and exit 0. **Any `FAIL - …` (exit 1): RB-B now.** NanoMQ fails open when its password list is empty or does not load (spec §3.5).

Rollback: none: read-only (a FAIL means RB-B now).

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### B6. [HUB, maintainer only] V7/V8 end-to-end

Run (in the maintainer's own `ssh -t -o ControlMaster=no -o ControlPath=none <HUB_SSH>` session):
```sh
sudo sh /root/hub-fw/mqtt-anon-check.sh --user <MQTT_USER_PROBE> --topic probe/x
```
It prompts for the probe password (echo off). **Only exit 0 passes** (`PASS: anonymous and wrong-password clients refused; the logged-in control arrived`). Exit 1 (`FAIL-OPEN: …`) → RB-B now. Exit 2 (`INCONCLUSIVE: …`, an EOF at the prompt, or a failed `stty -echo`) → fix the control (broker down, wrong password, ACL) and run it again; never proceed. Exit 130 or 143 → not passed; run it again.

Then spec V8's ACL check and V9 (the probe password is throwaway: it lands in `ps` and shell history, and B7 removes the account; fill it at the prompt line, never paste the placeholder):
```sh
sudo nanomq.cli sub -h 127.0.0.1 -p 1883 -u <MQTT_USER_PROBE> -P <MQTT_PASSWORD_PROBE> -t 'frigate/#'   # stop with Ctrl-C after a few seconds
sudo snap logs nanomq -n 20 | grep -i 'acl deny'                                                         # expected: an acl deny for frigate/#
ss -ltn | grep -E ':(1883|8083)\b'                                                                       # expected: only 127.0.0.1:1883 (0.0.0.0:1883 if Q1 = 2), no 8083
stat -c '%a %U' /var/snap/nanomq/current/nanomq_pwd.conf                                                 # expected: 600 root
```
If any fails: RB-B.

Rollback: none: read-only (exit 1 or a failed V8/V9 means RB-B now).

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### B7. [HUB] Remove the probe

Run:
```sh
sudo sh /root/hub-fw/mqtt-auth.sh pwd-remove <MQTT_USER_PROBE> && sudo sh /root/hub-fw/mqtt-auth.sh acl --frigate <MQTT_USER_FRIGATE> --ha <MQTT_USER_HA> && sudo snap restart nanomq
sudo sh /root/hub-fw/nanomq-conf-check.sh
```
The first line restarts the broker only if both files were written. The conf check runs either way (it is read-only), so a half-done change shows up as a `FAIL`.
(`acl` with the same `--nodered`/`--zwave` flags as B3, and the conf check with `--bind 0.0.0.0:1883` if Q1 = 2.) Expected: two `written: …` lines, then every check `ok` (exit 0). Any `FAIL`: RB-B now.

Rollback: RB-B.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### B7B. [HUB, maintainer only] Re-check without the probe

Run (in the maintainer's own `ssh -t -o ControlMaster=no -o ControlPath=none <HUB_SSH>` session):
```sh
sudo sh /root/hub-fw/mqtt-anon-check.sh --user <MQTT_USER_HA> --topic homeassistant/w18-test
```
It prompts for HA's password. The pass rule is as in B6: only exit 0 passes; 1 → RB-B now; 2 → fix the control, never proceed; 130 or 143 → run it again.

Rollback: none: read-only (exit 1 means RB-B now).

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### B8. [HUB, maintainer only] Clients

HA: the HA project (or the maintainer in HA › Settings › Devices & services › MQTT) uses broker `127.0.0.1` (not `localhost`), port 1883, and `<MQTT_USER_HA>` with its password. Frigate: W-15 F2 with `host: 127.0.0.1` and `<MQTT_USER_FRIGATE>`. Expected: HA's MQTT integration shows connected.

Run (the HA settings above in HA's UI; then, in the maintainer's own `ssh -t -o ControlMaster=no -o ControlPath=none <HUB_SSH>` session):
```sh
sudo snap logs nanomq -n 20 | grep -i 'acl deny'     # expected: nothing from HA's login
```

Rollback: remove HA's MQTT entry (HA › Settings › Devices & services › MQTT › Delete).

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

## Firewall (A) with the ufw snap

ufw is already active. Keep S1 open throughout. U0 to U7 run in order; refreshes are held from U2 to U7.

### U0. [HUB] The SSH allow (every time), plus the 8123 rules P1G found missing

Adding an allow rule cannot lock anyone out, so these run without the guard. The 22 line runs **every time**, even when P1G found no gap: the boot check's `ssh_live` (D18, P1I) looks for an any-source 22 allow, and until U3's `ssh-allow` that is the only one. The 8123 line runs only for the networks P1G found missing.

Run:
```sh
sudo ufw allow 22/tcp comment 'W-18 ssh'
sudo ufw allow proto tcp from <LAN_CIDR_2> to any port 8123 comment 'W-18 HA UI'
```
Run the 22 line **every time**: re-running it is a no-op (`Skipping adding existing rule`), and a 22 rule limited to one network is not enough. Repeat the second line for each network from P1F that the existing rules miss. The routed-default fix changes a default, so it waits for U3.

Rollback: (never delete the 22 rule)
```sh
sudo ufw delete allow proto tcp from <LAN_CIDR_2> to any port 8123
```

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### U1. [HUB] Copy the guard, the shield and the units

Gate: run H0 first; STOP means stop.

Run (the orchestrator, from the repo root on the laptop):
```sh
bash tests/hub/ssh-exec.sh put tests/hub/lockdown/ufw-guard.sh /root/hub-fw/ufw-guard.sh
bash tests/hub/ssh-exec.sh put tests/hub/lockdown/hub-fw-shield.sh /root/hub-fw/hub-fw-shield.sh
bash tests/hub/ssh-exec.sh put tests/hub/lockdown/hub-ufw-guard.service /etc/systemd/system/hub-ufw-guard.service
bash tests/hub/ssh-exec.sh put tests/hub/lockdown/hub-fw-shield.service /etc/systemd/system/hub-fw-shield.service
bash tests/hub/ssh-exec.sh put tests/hub/lockdown/hub-fw-lift.service /etc/systemd/system/hub-fw-lift.service
bash tests/hub/ssh-exec.sh exec 'chmod 0644 /etc/systemd/system/hub-ufw-guard.service /etc/systemd/system/hub-fw-shield.service /etc/systemd/system/hub-fw-lift.service && systemctl daemon-reload && systemctl enable hub-ufw-guard.service hub-fw-shield.service hub-fw-lift.service && if [ -e /root/hub-fw/ufw-etc.pre-w18 ]; then echo "ufw-etc.pre-w18 exists: kept, not copied again"; else cp -a /var/snap/ufw/current/etc /root/hub-fw/ufw-etc.pre-w18; fi && sync && sh /root/hub-fw/ufw-guard.sh status'
```
Run the last line only after all five `PUT OK … sha256 …` lines. Expected from it: the status: ufw status, the legacy policies, `base rules: loaded`, `ssh allow: …`, `shield v4: down`, `shield v6: down`, `armed marker: absent`. The `sync` (N8) puts the copy of ufw's config on disk before anything depends on it. The copy is made once: on a re-run, the line keeps the existing `ufw-etc.pre-w18` (the config from before the first U1) instead of nesting a second `etc` inside it.

Note: enabling the shield and lift units changes nothing now. The shield acts only at the next boot (U6), and the lift unit only after a boot.

Rollback: only before U3, with no revert timer armed (`systemctl is-active hub-ufw-revert.timer` says `inactive`). Once U3 has armed, the guard and its units are what reverts the hub: use U3's rollback or RB-U instead.
```sh
bash tests/hub/ssh-exec.sh exec 'systemctl disable hub-ufw-guard.service hub-fw-shield.service hub-fw-lift.service && rm /etc/systemd/system/hub-ufw-guard.service /etc/systemd/system/hub-fw-shield.service /etc/systemd/system/hub-fw-lift.service /root/hub-fw/ufw-guard.sh /root/hub-fw/hub-fw-shield.sh && systemctl daemon-reload'
```

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### U2. [HUB] Hold refreshes

So that no snap or kernel refresh lands mid-change (U3 to U6).

Run:
```sh
sudo snap refresh --hold=3h
```

Rollback:
```sh
sudo snap refresh --unhold
```

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### U3. [HUB] Arm, then edit

Gate: run H0 first; STOP means stop.

**Timing.** U3's `arm` starts a 600 s revert timer. U3 (b) to (e) **and all of U4** must happen inside those 600 s, with no pause for a new go in between. So the maintainer gets ready for U4 *before* giving the go for U3's arm: a device on each home network, a phone on Wi-Fi, and a laptop terminal for S2. The go for U3 covers going straight on to U4. If the window runs out, the timer reverts (the hub is then unfiltered; see Rollback) and U3 starts again from (a) after a new go.

**The rule set (spec §7.5).** **Fill the placeholders before pasting. Never paste a line that still has `<…>` in it.** To the shell, `<LAN_CIDR_1>` is an input redirection, not an argument. It fails with `cannot open LAN_CIDR_1`, or, if such a file exists, it silently creates a different rule (a source-port rule from any address). Fill them on the laptop, for example with `sed -e 's#<LAN_CIDR_1>#…#g' -e 's#<LAN_CIDR_2>#…#g'` on a copy outside any repo, then check with `grep -c '<' copy` (expected `0`).

Keep only what this run needs from the block below: the first line (the NOT ARMED guard, always); B; A with **exactly one** routed line uncommented (D16, per P1G: case A → `allow routed`, case B → `deny routed`); C; D (Q2 = 1); E only if Q3 = 1; F only if Q1 = 2. There is no G: the 8971 allows already exist and are never in the copy, because a copy line would only repeat, re-comment or (if edited wrongly) replace them. Every `<LAN_CIDR_n>` line is repeated once per network that P1F lists. If P1E found a routed IPv6 prefix, add the C and E lines again with `<LAN6_CIDR>`.
```sh
systemctl is-active --quiet hub-ufw-revert.timer || { echo 'NOT ARMED: no edit made'; exit 1; }

# B. Always, FIRST (D5). The 22 line stops the whole copy if it fails: no default is set without it
sudo ufw allow 22/tcp comment 'W-18 ssh' || { echo 'ssh rule failed: stop'; exit 1; }
sudo ufw allow 443/tcp comment 'W-18 https, owner steer'
sudo ufw allow in on docker0 comment 'W-18 hub containers'
sudo ufw allow in on br-+ comment 'W-18 hub containers'
sudo ufw allow proto igmp from any to 224.0.0.0/4 comment 'W-18 IGMP'

# A. Defaults (D4, D16). UNCOMMENT exactly ONE routed line, per P1G:
#    legacy :DOCKER chains = 0 (case A) -> allow;  > 0 (case B) -> deny
sudo ufw default deny incoming
sudo ufw default allow outgoing
# sudo ufw default allow routed
# sudo ufw default deny routed
sudo ufw logging low

# C. HA UI from EVERY home network (D6, H13, H14), plus IPv6 link-local
sudo ufw allow proto tcp from <LAN_CIDR_1> to any port 8123 comment 'W-18 HA UI'
sudo ufw allow proto tcp from <LAN_CIDR_2> to any port 8123 comment 'W-18 HA UI'
sudo ufw allow proto tcp from fe80::/10 to any port 8123 comment 'W-18 HA UI v6'

# D. Discovery, Q2 = 1: the hub's OWN network only (multicast is not routed, section 3.4)
sudo ufw allow proto udp from <LAN_CIDR_1> to any port 5353 comment 'W-18 mDNS'
sudo ufw allow proto udp from <LAN_CIDR_1> to any port 1900 comment 'W-18 SSDP'
sudo ufw allow proto udp from <LAN_CIDR_1> port 1900 to any comment 'W-18 SSDP replies'
sudo ufw allow proto udp from fe80::/10 to any port 5353 comment 'W-18 mDNS v6'
sudo ufw allow proto udp from fe80::/10 port 1900 to any comment 'W-18 SSDP replies v6'

# E. Q3 = 1 only: HA camera live view (go2rtc WebRTC) from every home network
sudo ufw allow proto tcp from <LAN_CIDR_1> to any port 18555 comment 'W-18 HA WebRTC'
sudo ufw allow proto tcp from <LAN_CIDR_2> to any port 18555 comment 'W-18 HA WebRTC'

# F. Q1 = 2 only (interim laptop bench; remove when Frigate moves to the hub)
sudo ufw allow proto tcp from <FRIGATE_HOST> to any port 1883 comment 'W-18 interim bench MQTT'
```

> **Frigate UI, TCP 8971 (decided):** the two existing IPv4 8971 allows (from `<LAN_CIDR_1>` and `<LAN_CIDR_2>`, added on the maintainer's instruction on 22 Nov) are kept as they are. Never delete the two existing 8971 allows in this step or in any rollback; the copy above has no 8971 line (section G is not in it), so nothing here adds, changes or re-creates one. There is no IPv6 8971 rule. V4's expectation for 8971 in U4: with the allows in place and nothing listening on the hub yet, 8971 answers `refused`, not a timeout; it answers `succeeded` once Frigate runs there. The fallback's `TCP_LAN4` (F1) holds 8971 from every `LAN4` network, IPv4 only: today the same two home networks (a third network: the P1F stop, spec D19 point 4).

**Expected output of each `ufw` line:** `Rule added`, `Rule added (v6)`, `Rules updated` or `Rules updated (v6)` (the last two when ufw is inactive); `Skipping adding existing rule`; or `Rule updated` (the same rule existed with a different comment or action, and was replaced). Anything starting with `ERROR` is a fail. The existing rules that overlap C and D stay: a different form with the same effect is a harmless duplicate.

Run, *if `sudo ufw status` says `active`* (the case now). These are **separate invocations, one at a time**. After each one, read its output; on its stop condition, go no further.

(a) Laptop: save the kept lines as `<scratch>/ufw-75.sh`, fill every placeholder that the kept lines hold, and check (`…` = the real value from P1E/P1F, or the bench host for F):
```sh
sed -i -e 's#<LAN_CIDR_1>#…#g' -e 's#<LAN_CIDR_2>#…#g' -e 's#<FRIGATE_HOST>#…#g' -e 's#<LAN6_CIDR>#…#g' <scratch>/ufw-75.sh
grep -c '<' <scratch>/ufw-75.sh                                  # expected: 0 (any other count: a placeholder is left; fix it)
sh -n <scratch>/ufw-75.sh && head -1 <scratch>/ufw-75.sh         # expected: no error, then the NOT ARMED guard line
```
Stop unless the count is `0` and the first line is the guard.

(b) Hub (S1): re-read the listeners (any new one goes into §6 first), then arm:
```sh
sudo ss -ltnup
sudo sh /root/hub-fw/ufw-guard.sh arm
```
Stop unless `arm` printed `ARMED. …`. Anything else: make no edit.

(c) Hub (S1): the filled copy. Orchestrator form:
```sh
bash tests/hub/ssh-exec.sh exec "$(cat <scratch>/ufw-75.sh)"
```
`NOT ARMED: no edit made` means (b) did not arm or the timer already fired: stop. Read every `ufw` line's output: any `ERROR` means stop, and let the timer revert (or run Rollback now).

(d) Hub (S1): the SSH allow into `before*.rules` (D2), then load the edited files now, under the timer (passed whole, like (c); each line stops the block on failure):
```sh
systemctl is-active --quiet hub-ufw-revert.timer || { echo 'NOT ARMED: no edit made'; exit 1; }
sudo sh /root/hub-fw/ufw-guard.sh ssh-allow || { echo 'ssh-allow refused: stop, let the timer revert'; exit 1; }
sudo ufw reload && sync
```
If `ssh-allow` refuses (no anchor line, or the disk is not taking writes), stop and let the timer revert. `ufw reload` rewrites `ufw.conf` twice in place (N7): a power cut there fails open, and `confirm`'s persisted check refuses it.

(d17) Only if D17 applies (two interfaces in a home network), still inside the window, passed whole:
```sh
systemctl is-active --quiet hub-ufw-revert.timer || { echo 'NOT ARMED: no edit made'; exit 1; }
sudo sed -i -E 's@^(net/ipv4/conf/(all|default)/rp_filter=1)@#\1@' /var/snap/ufw/current/etc/ufw/sysctl.conf && sudo systemctl restart systemd-sysctl
```

(e) Hub (S1): the checks (read-only):
```sh
sudo sh /root/hub-fw/ufw-guard.sh status | grep -E 'base rules|ssh allow'   # expected: "base rules: loaded", "ssh allow: loaded"
sudo iptables-legacy -S ufw-before-input | grep -- '--dport 22'; sudo ip6tables-legacy -S ufw6-before-input | grep -- '--dport 22'   # expected: one line each
```
Any other result: stop, and let the timer revert. Otherwise go straight on to U4.

Run, *if `sudo ufw status` says `inactive`* (for example after a revert). Nothing is loaded until `enable`, and `enable` arms its own timer, so the copy runs without `arm`. It gets an "inactive" guard in place of the NOT ARMED line:

(i) Laptop: (a) as above, then:
```sh
{ printf '%s\n' "sudo ufw status | grep -qx 'Status: inactive' || { echo 'ufw is ACTIVE: use the armed path; no edit made'; exit 1; }"; sed 1d <scratch>/ufw-75.sh; } > <scratch>/ufw-75-inactive.sh
```
(ii) Hub: `bash tests/hub/ssh-exec.sh exec "$(cat <scratch>/ufw-75-inactive.sh)"`. Stop on `ufw is ACTIVE` or any `ERROR`.

(iii) Hub: check the rules with `sudo ufw show added` and the defaults with `sudo grep POLICY /var/snap/ufw/current/etc/default/ufw`.

(iv) Hub (fix wave S4), passed whole; the guard is ready for U4 from here, so the 600 s run from `ENABLED.`:
```sh
sudo sh /root/hub-fw/ufw-guard.sh ssh-allow || { echo 'ssh-allow refused: NOT enabling'; exit 1; }
sudo sh /root/hub-fw/ufw-guard.sh enable
```
A refusal from `ssh-allow` stops the step. Expected: `ENABLED. …`. If `ufw enable` fails, or its base rules did not load, the guard reverts on the spot: then use the fallback (F1).

Rollback: either case, **automatic after 600 s** (ufw disabled, policies per D16). By hand:
```sh
sudo sh /root/hub-fw/ufw-guard.sh revert
```
**After a revert, the hub is unfiltered.** To go back to the maintainer's config as it was before U3 (the U1 copy), and re-enable it under the guard, run these three invocations one at a time:

1. The revert, as above. Go on only after `reverted: …`.
2. Swap the config back. The W-18 config is kept under a timestamped name, so a second use never nests one `etc` inside another:
```sh
cd /var/snap/ufw/current && [ ! -e etc.new ] && t=$(date -u +%Y%m%dT%H%M%SZ) && [ ! -e "etc.w18-$t" ] && sudo cp -a /root/hub-fw/ufw-etc.pre-w18 etc.new && sudo mv etc "etc.w18-$t" && sudo mv etc.new etc && sync && echo "restored; W-18 config kept as etc.w18-$t"
```
Stop unless it printed `restored; …`. A leftover `etc.new` from an earlier failed try is moved aside by hand first.
3. Re-enable under the guard (passed whole):
```sh
sudo sh /root/hub-fw/ufw-guard.sh ssh-allow || { echo 'ssh-allow refused: NOT enabling'; exit 1; }
sudo sh /root/hub-fw/ufw-guard.sh enable
```
The restored pre-W-18 `before*.rules` lack the D2 line, so `ssh-allow` runs again before re-enabling (S4). `enable` sets `ENABLED=no` before it starts, so the restored `ENABLED=yes` cannot hide a failed start. Then confirm as in U4, inside the 600 s from `ENABLED.`.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`. (Inside the window this is also the first proof that a new connection gets in; on FAIL, do nothing and let the timer revert.)

### U4. [HUB, maintainer only] Check, then confirm

All of this must fit inside the 600 s that started at U3's `arm` (or at `ENABLED.` in U3's inactive case). There is no separate go for U4: the maintainer was ready before giving the go for U3, and goes straight on.

Run:

1. V4 from a device on **each** home network (the laptop on `<LAN_CIDR_2>`, and a machine on `<LAN_CIDR_1>`), and a phone on Wi-Fi opening HA (8123):
```sh
for p in 22 443 1880 1883 3000 8083 8091 8123 8971 18555; do nc -zv -w3 <HUB_HOST> $p; done
```
Expected on every network: 22 and 8123 `succeeded`; 443 `refused`; 18555 `succeeded` only if Q3 = 1; 1883 `succeeded` from the laptop only if Q1 = 2; 8971 `refused` while nothing listens (Frigate is not yet on the hub) from the two home networks, `succeeded` once Frigate runs there; every other port **times out** (not "refused").

2. A **new** connection (S2), from the laptop:
```sh
ssh -t -o ControlMaster=no -o ControlPath=none <HUB_SSH> 'sudo sh /root/hub-fw/ufw-guard.sh confirm'
```
Expected: `confirmed: revert timer stopped, ufw stays as it is`.

- `opened before the change` or `older than the last firewall change`: the session was not fresh (S5). Open a new one with the command above, and run `confirm` again.
- `not from an SSH connection`: run it from S2.
- `the marker does not say when the change was made` or `the marker has no boot id`: the marker file is damaged and `confirm` refuses. Do nothing; the timer reverts. Then start again from U3.
- `the revert fired while confirming`: ufw is now disabled. Run `status`, then start again from U3 after a new go.
- `marker could not be removed: the next boot will arm a revert`: the timer is stopped and ufw stays on, but the marker is still on disk (disk not taking writes?). Check the disk (H0), then run `sudo rm /root/hub-fw/armed`; until it is gone, the next boot arms a revert.
- `persisted rules incomplete`: do nothing; the timer reverts. Check the disk (H0) before trying again.
- `base rules … missing` or `ufw is not active`: do nothing; let the timer revert.
- `NO revert timer, ufw is DISABLED`: the window has passed. Re-run U3 (the inactive case).
- `NO revert timer, ufw is ACTIVE`: the timer was never armed. Run `arm` and check again.
- If S2 cannot log in at all: **do nothing**. The timer reverts at 600 s.

Rollback: do nothing, and the timer reverts at 600 s; or, at once:
```sh
ssh -t -o ControlMaster=no -o ControlPath=none <HUB_SSH> 'sudo sh /root/hub-fw/ufw-guard.sh revert'
```

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### U5. [HUB] V2, V5, V10 and V12

After at least 10 min (V12 needs the IGMP snooping timeout to pass).

Run:
```sh
sudo ufw status verbose
sudo sh /root/hub-fw/ufw-guard.sh status | grep 'base rules'      # expected: base rules: loaded
sudo iptables-legacy -S INPUT | head -3; sudo ip6tables-legacy -S INPUT | head -3
sudo iptables -S INPUT | head -3
sysctl net.ipv4.conf.all.rp_filter
sudo sh /root/hub-fw/hub-fw-shield.sh status                       # expected: shield v4: down, shield v6: down (before the first reboot)
sudo sh -c 'd=/root/hub-fw; ts=$(ls $d/backup | sed -n "s/\.nft\.v4\$//p" | tail -1); for v in nft.v4:iptables-save nft.v6:ip6tables-save legacy.v4:iptables-legacy-save legacy.v6:ip6tables-legacy-save; do f=${v%%:*}; c=${v#*:}; [ -e "$d/backup/$ts.$f" ] || continue; grep "^-A" "$d/backup/$ts.$f" | grep -v -E "HUB-INPUT|ufw6?-" | sort > $d/a; $c | grep "^-A" | grep -v -E "HUB-INPUT|ufw6?-" | sort > $d/b; if cmp -s $d/a $d/b; then echo "$f SAME"; else echo "$f DIFF:"; diff $d/a $d/b; fi; done; rm -f $d/a $d/b'
sudo iptables-legacy -S FORWARD | head -1; sudo iptables-legacy-save | grep -c '^:DOCKER'
sudo journalctl -k --since -15min | grep -E 'UFW BLOCK|HUB-DROP' | head
# laptop (V12):
avahi-browse -rt _home-assistant._tcp
```
Expected (spec §9):

- V2: `Status: active`; `Default: deny (incoming), allow (outgoing), allow (routed)` (or `deny (routed)` in case B), `Logging: on (low)`; the §7.5 rules listed once per network; the legacy views start `-P INPUT DROP`, then `-A INPUT -j ufw-before-logging-input`; the nf_tables view shows no ufw lines; `rp_filter` is `1` (or the D17/unchanged value, recorded).
- V5: `SAME` for every view (only `DOCKER*` lines may differ); `-P FORWARD ACCEPT` with a count of `0` (case A), or `-P FORWARD DROP` with a count above `0` (case B).
- V10: a phone on Wi-Fi opens HA; the kiosk shows HA and stays logged in; HA over the tunnel works; the Z-Wave and node-red panels work; no steady `[UFW BLOCK]` from a LAN device (a block from a home network with no rule means P1F missed that network).
- V12: the hub's HA instance is listed.

Rollback: if any fails,
```sh
sudo sh /root/hub-fw/ufw-guard.sh revert
```

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### U6. [HUB] Reboot rehearsal

Gate: run H0 first; STOP means stop.

The marker makes the boot guard arm a revert, and the reboot exercises the shield and the boot check (D18). `arm` writes the marker durably; a bare `touch` would not be synced before the reboot.

Run:

1. In S1:
```sh
sudo sh /root/hub-fw/ufw-guard.sh arm && sudo reboot
```
Through the orchestrator, the reboot ends its ssh master, so `tests/hub/ssh-exec.sh` returning **exit 3 here is expected**, not the stop-rule case. Step 2 is the maintainer's fresh session. The maintainer must re-open the orchestrator's master before U7 and before any later H0.
2. After about 2 min, the maintainer opens a fresh session (`ssh -t -o ControlMaster=no -o ControlPath=none <HUB_SSH>`) and runs V6 first:
```sh
sudo sh /root/hub-fw/ufw-guard.sh status
sudo journalctl -b -u hub-fw-shield -u hub-fw-lift -u hub-ufw-guard --no-pager
sudo sh /root/hub-fw/hub-fw-shield.sh status
```
Expected: the V2 picture, `hub-ufw-revert.timer` listed, `armed marker: present (conn=boot)`, `ssh allow: loaded`; the journal shows `shield up: …`, then the lift unit's `bootcheck: ok: ufw loaded with SSH allowed; shield lifted`; the shield is now `shield v4: down` and `shield v6: down`.
3. Confirm as in U4, from that fresh session:
```sh
sudo sh /root/hub-fw/ufw-guard.sh confirm
```

If no login is possible within 10 min of boot, wait: the revert runs at 600 s. Then log in and debug with `status`. If the boot check kept the shield (`SHIELD KEPT` in the journal), ufw did not load with SSH allowed and the boot check took it down: SSH works and the LAN holes do not. Debug with `status`; `sudo sh /root/hub-fw/hub-fw-shield.sh lift` reopens the LAN, unfiltered. If `status` lists **no** `hub-ufw-revert.timer` although the marker is present, the boot guard failed to arm: run `sudo journalctl -b -u hub-ufw-guard`; if ufw works and SSH is fine, run `sudo rm /root/hub-fw/armed`, stop there, and report.

H0 after this reboot shows `WARN booted-N-min-ago`, and, if the journal is volatile, `STOP volatile-journal(…)` for the next 24 h: the stop rule applies to any later change step.

Rollback: automatic: the boot guard's revert runs 600 s after boot unless confirmed. By hand:
```sh
sudo sh /root/hub-fw/ufw-guard.sh revert
sudo sh /root/hub-fw/hub-fw-shield.sh lift && sudo systemctl disable hub-fw-shield.service hub-fw-lift.service
```

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### U7. [HUB] End the refresh hold

Run:
```sh
sudo snap refresh --unhold
```

Rollback: none: it only ends the hold (`sudo snap refresh --hold=3h` holds again).

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### RB-U. [HUB] Full firewall rollback (any time)

Run:
```sh
sudo sh /root/hub-fw/ufw-guard.sh revert
sudo sh /root/hub-fw/hub-fw-shield.sh lift; sudo systemctl disable hub-fw-shield.service hub-fw-lift.service
```
This leaves the hub **unfiltered**, not in its pre-W-18 state: ufw disabled (`ENABLED=no`; rules files kept); the legacy `INPUT`/`OUTPUT` policies at ACCEPT; the legacy `FORWARD` per D16; ufw's sysctl values in place until reboot. U3's restore block brings the maintainer's own config back. The shield is lifted and kept from coming back at the next boot.

Optionally, also remove our files:
```sh
sudo systemctl disable hub-ufw-guard.service hub-fw-shield.service hub-fw-lift.service && sudo rm /etc/systemd/system/hub-ufw-guard.service /etc/systemd/system/hub-fw-shield.service /etc/systemd/system/hub-fw-lift.service && sudo systemctl daemon-reload && sudo rm -r /root/hub-fw
```
The `before*.rules` SSH lines (D2) stay in ufw's config; they are harmless with ufw disabled. `sudo snap remove ufw` is the maintainer's call, and only after `revert`, because the snap has no remove hook (§3.7). **Never** a bare `sudo ufw disable` (D8), never `ufw-init` with `flush-all`, and never `iptables-restore`.

Rollback: none: this is the rollback.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

## Changing a hole later (ufw)

- **To add one:** `sudo ufw allow …` (live and safe), then V4 for that port from each network.
- **To delete a rule or change a default:** (the two existing 8971 allows stay) H0, then `arm`, then the edit, then `confirm` from S2 (as in U3 and U4).
- **SSH (22) cannot be closed or limited with `ufw` alone** (N9): the D2 lines in `before*.rules` accept it first, and `ufw status` does not show them. Remove those lines under `arm` first.

## Fallback (option a): firewall with the own script

Only if the ufw path is abandoned (P1H, or a failed U3 enable). Keep S1 open throughout; S2 is the fresh-connection proof.

### F1. [HUB] Leave the ufw path, prepare the script and copy it

First revert ufw and check it is off, then retire the shield and lift units: the fallback unit is already ordered before the network. Then fill the script's settings on the laptop, in a scratch copy (never in the repo): `LAN4` (every network from P1F), `DISC4` (`<LAN_CIDR_1>` only), `LAN6` (from P1E), and `TCP_LAN`, `TCP_HOST4` and `DISCOVERY` from the answers to Q1–Q3. `TCP_LAN4` (8971, the Frigate UI, from the `LAN4` networks only, never IPv6) is already `8971` in the script and is kept.

Run, as separate invocations, one at a time:

1. Hub: leave the ufw path. One chain, so nothing after a failed link runs:
```sh
sudo systemctl stop hub-ufw-revert.timer 2>/dev/null; sudo sh /root/hub-fw/ufw-guard.sh revert && sudo ufw status | grep -x 'Status: inactive' && sudo sh /root/hub-fw/hub-fw-shield.sh lift && sudo systemctl disable hub-fw-shield.service hub-fw-lift.service hub-ufw-guard.service
```
The pending revert timer is stopped first (`;` and `2>/dev/null`: `systemctl stop` exits non-zero when no timer exists, and that must not end the chain): if ufw is abandoned within 600 s of a guard `arm`, the timer would later run the guard's `revert`, which deletes the fallback's `/root/hub-fw/armed` marker, possibly after F6 has set it. The guard unit is disabled too: left enabled, it would arm `hub-ufw-revert` at the F7 boot, and the guard's revert would delete the fallback's `/root/hub-fw/armed` marker (the two scripts share that file). Expected: `reverted: …`, `Status: inactive`, `shield lifted` (or nothing to lift), and the three units disabled. Stop if the chain stops.
2. Laptop (the orchestrator), outside any repo: make the copy, then edit its settings block (`LAN4`, `DISC4`, `LAN6`, `TCP_LAN`, `TCP_LAN4`, `TCP_HOST4`, `DISCOVERY`; leave `TCP_LAN4='8971'` as it is):
```sh
d=$(mktemp -d) && cp tests/hub/lockdown/hub-fw.sh "$d/hub-fw.sh" && echo "$d"
```
The directory it prints is `<fwdir>`; use that literal path in steps 3 and 4 (shell variables do not survive between invocations).
3. Laptop: check the filled copy. The script's comments and its own placeholder guard hold `<` too, so this counts only the setting values, with their comments stripped:
```sh
sh -n <fwdir>/hub-fw.sh && grep -E '^(LAN4|DISC4|LAN6|TCP_HOST4)=' <fwdir>/hub-fw.sh | sed 's/[[:space:]]*#.*//' | grep -c '<'    # expected: 0
```
Any count above 0 means a setting still holds a placeholder: fix it. (`hub-fw.sh` itself also refuses to run with one left, exit 2.)
4. Laptop: copy both files, staged in `/root/hub-fw/`:
```sh
bash tests/hub/ssh-exec.sh put <fwdir>/hub-fw.sh /root/hub-fw/hub-fw.sh
bash tests/hub/ssh-exec.sh put tests/hub/lockdown/hub-firewall.service /root/hub-fw/hub-firewall.service
```
Expected: two `PUT OK … sha256 …` lines. The unit is staged in `/root/hub-fw/` and installed in F6.

Rollback:
```sh
bash tests/hub/ssh-exec.sh exec 'rm -f /root/hub-fw/hub-fw.sh /root/hub-fw/hub-firewall.service'
```
To go back to the ufw path instead: `sudo systemctl enable hub-fw-shield.service hub-fw-lift.service hub-ufw-guard.service`, then U3 (the inactive case).

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### F2. [HUB] Check the installed script

Run:
```sh
sudo ls -l /root/hub-fw/hub-fw.sh /root/hub-fw/hub-firewall.service    # expected: -rw------- root root (put writes 0600; sh runs it)
sudo sh -n /root/hub-fw/hub-fw.sh
```

Rollback:
```sh
sudo rm /root/hub-fw/hub-fw.sh
```

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### F3. [HUB] Re-check the listeners, then apply

Gate: run H0 first; STOP means stop.

In S1. Any new listener since P1A goes into §6 before applying.

Run:
```sh
sudo ss -ltnup
sudo sh /root/hub-fw/hub-fw.sh apply
```
Expected: `APPLIED. Revert in 600s…`, and S1 stays alive (ESTABLISHED). The script refuses to apply if the revert timer did not start.

Rollback: **automatic** after 600 s. By hand:
```sh
sudo sh /root/hub-fw/hub-fw.sh off
```

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`. (On FAIL, do nothing: the timer reverts.)

### F4. [HUB] Check, then confirm

All of this must fit inside the 10 minutes.

Run:

1. From the laptop, V4 (as in U4, including 8971 `refused` while nothing listens), and from a phone on Wi-Fi, open HA (8123).
2. From S2, a new connection:
```sh
ssh -t -o ControlMaster=no -o ControlPath=none <HUB_SSH> 'sudo sh /root/hub-fw/hub-fw.sh confirm'
```
Expected: `confirmed: revert timer stopped, rules stay`. `NO revert timer active`: the window has passed and the rules are already off; re-run F3. If S2 cannot log in, **do nothing**: the timer reverts at 600 s, then debug with `status`.

Rollback: do nothing (the timer reverts), or `sudo sh /root/hub-fw/hub-fw.sh off`.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### F5. [HUB] V2, V5 and V10 (fallback)

Run:
```sh
sudo sh /root/hub-fw/hub-fw.sh status
```
plus U5's V5 and V10 commands. Expected: for v4 and v6, the first INPUT rule is `-A INPUT -j HUB-INPUT`, and the last two `HUB-INPUT` rules are `LOG … HUB-DROP` and `DROP`; V5 `SAME`; V10 as in U5.

Rollback: if any fails,
```sh
sudo sh /root/hub-fw/hub-fw.sh off
```

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### F6. [HUB] Persist with the armed marker

Run:
```sh
sudo install -m 0644 /root/hub-fw/hub-firewall.service /etc/systemd/system/hub-firewall.service && sudo rm /root/hub-fw/hub-firewall.service && sudo systemctl daemon-reload && sudo touch /root/hub-fw/armed && sync && sudo systemctl enable hub-firewall.service
systemctl is-enabled hub-firewall.service      # expected: enabled
```
The first line is one chain: the unit is enabled only once the marker is on disk (`touch … && sync`, as U6 notes for the ufw marker).

Rollback:
```sh
sudo systemctl disable hub-firewall.service
```

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### F7. [HUB] Reboot rehearsal (fallback)

Gate: run H0 first; STOP means stop.

Run:
```sh
sudo reboot
```
As in U6: through the orchestrator, `ssh-exec.sh` exit 3 here is expected, and the maintainer re-opens the master before F8 or any later H0. After about 1–2 min, the maintainer opens a fresh session and runs V6 first, then confirms:
```sh
sudo sh /root/hub-fw/hub-fw.sh status          # expected: the V2 picture, hub-fw-revert.timer listed
sudo sh /root/hub-fw/hub-fw.sh confirm
```

Rollback: if no login is possible, wait until 10 min after boot, when the armed revert runs `off`; then log in and run:
```sh
sudo systemctl disable hub-firewall.service
```

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### F8. [HUB] Disarm

Future boots then apply without a revert timer.

Run:
```sh
sudo rm /root/hub-fw/armed
```

Rollback:
```sh
sudo touch /root/hub-fw/armed
```

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

### RB-A. [HUB] Full fallback rollback (any time)

Run:
```sh
sudo systemctl disable hub-firewall.service; sudo sh /root/hub-fw/hub-fw.sh off
```
That restores the pre-apply `INPUT` exactly (D3). Optionally, also remove the files:
```sh
sudo rm /etc/systemd/system/hub-firewall.service && sudo systemctl daemon-reload && sudo rm -r /root/hub-fw
```
The `pre.*` and `backup/*` files are a record only. **Never `iptables-restore` (or `iptables-legacy-restore`) them**: that would overwrite Docker's current chains in whichever backend holds them.

Rollback: none: this is the rollback.

SSH check: `bash tests/hub/lockdown/ssh-fresh-check.sh <HUB_SSH>`; expected `PASS fresh ssh`.

## Changing a hole later (fallback)

Edit the settings in the scratch copy `<fwdir>` that F1 printed (the same literal path; if it is gone, stop and tell the controller: a fresh copy from the repo would silently drop the earlier edits to `TCP_LAN`, `TCP_LAN4` (8971 from the home networks, IPv4 only; it is kept), `TCP_HOST4` and `DISCOVERY`). Never run F1's copy-from-the-repo command again. Then run F1 steps 3 and 4 (the check, and the copy of the edited `<fwdir>/hub-fw.sh`), F2, then the apply and confirm steps F3 and F4. First set the marker, so a power loss during the change boots into an armed revert (the same reason F6 sets it): `sudo touch /root/hub-fw/armed && sync`, before the copy and `apply`. After the F4 confirm, remove it as F8 does: `sudo rm /root/hub-fw/armed`. `apply` rebuilds the chain and re-arms the timer. **Never use `on` for a changed rule set**: it has no timer.
