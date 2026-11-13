# W-18 Design Spec: lock down the hub (host firewall + logins on its MQTT broker)

**Date:** 2026-11-13 · **Branch:** `spec/hub-broker-lockdown` (from `origin/main` at `a39bfb0`)
**Status:** draft for Joachim's review. Nothing in the runbook is applied to the hub without his direct go.

**Classification: bounded.** This is an operator change on one device: one root-owned shell script, one systemd unit, and edits to three NanoMQ config files. There is no snap code, no build and no new daemon in any of our snaps, and none of the other projects' snaps changes. It is not a spike, because every mechanism used is standard, documented iptables/systemd/NanoMQ behaviour, cited below. It is not architectural, because nothing in how the hub's services are put together changes. What stays open is policy (the holes list, §6) and the runtime checks (§8).

**Scope.** (A) a host firewall on the hub: default drop inbound, with a short list of holes, which survives reboots and snap refreshes and can never lock out SSH. (B) logins and per-application ACLs on the hub's NanoMQ broker. (C) an inventory of what actually talks to the hub before anything is closed. (D) the operator runbook with a rollback for every step. An optional laptop-side UFW section is included (§11).

**Placeholders** (the repo is public, so no real addresses, names or secrets appear anywhere): `<HUB_HOST>` (the hub as the LAN reaches it), `<FRIGATE_HOST>` (the laptop test bench running the Frigate snap), `<LAN_CIDR>` (the home LAN, IPv4 CIDR), `<LAN6_CIDR>` (the LAN's IPv6 prefix, only if it has one), `<HUB_SSH>` (Joachim's SSH target for the hub), `<MQTT_USER_FRIGATE>`, `<MQTT_USER_HA>`, `<MQTT_USER_NODERED>`, `<MQTT_USER_ZWAVE>`, `<MQTT_USER_PROBE>`, and the matching `<…_PASSWORD>` names. A password is only ever typed at the hub by Joachim.

**Evidence tags.** **[VERIFIED: how]** means checked in this session or in the orchestrator's read-only hub session, and says which. **[RESEARCHED: source + version]** means read in upstream source or docs at the stated version. **[UNVERIFIED]** means not checked, with the reason. I had no access to the hub. Every hub fact below comes from the W-18 card or from the orchestrator's messages, and each one is labelled that way.

---

## 1. Goal and exit

**Goal.** Joachim's steer, in his words: close the ports, keep HTTPS (443) and SSH, "everything else is installed locally on that device". The device serves only what it must to the LAN. Every MQTT client must log in, and each one is limited to its own topics.

**Target state** (orchestrator correction, 2026-11-13 ~01:46). Frigate will run **on the hub**, next to Home Assistant (HA, host networking) and NanoMQ. So Frigate↔broker and HA↔Frigate traffic are both loopback. The hub is aarch64, and the Frigate snap is amd64-only until the arm64 port (W-7). Until then the laptop remains a test bench. [VERIFIED by the orchestrator: no Frigate snap on the hub today; the snap is amd64-only.]

**Exit.**
1. From another LAN machine, only the ports the holes table keeps open (§6) answer. Everything else times out. (V4)
2. SSH survives: a new SSH session works after apply and after a reboot. (V3, V6)
3. Docker's iptables chains are unchanged by the apply. (V5)
4. The broker refuses anonymous clients and wrong passwords, and a client cannot subscribe outside its ACL. (V7–V9)
5. The phones, the wall kiosk and the Cloudflare tunnel still reach HA. (V10)

---

## 2. Facts about the hub (from the W-18 card and the orchestrator; I did not check any of them myself)

| # | Fact | Tag |
|---|---|---|
| H1 | Ubuntu Core. Snaps: home-assistant (HA in a Docker container, via the docker snap), nanomq 0.23.1 (candidate), node-red, zwave-js-ui, charmed-cloudflared, ubuntu-frame + wpe-webkit (kiosk), go-core, docker | [VERIFIED by orchestrator, read-only, 2026-11-13 ~01:40] |
| H2 | No UFW (Core has no apt). An empty `/etc/ufw` exists. **`iptables -V` and `ip6tables -V` print `v1.8.11 (nf_tables)`**: `/usr/sbin/iptables` is `iptables-nft`. The legacy binaries (`iptables-legacy*`, `xtables-legacy-multi`) also exist. The kernel has **both** `nf_tables`/`nft_compat` and `ip_tables`/`iptable_filter`/`ip6table_filter` loaded. There is no `nft` binary. The modules `xt_LOG`, `xt_limit`, `nft_log`, `nft_limit`, `xt_conntrack`, `xt_multiport` and the matching `libxt_*` extension files exist, so the LOG, limit and conntrack rules in §7.2 will build. **Which backend holds Docker's chains, and whether any rules are active now, is unknown** (reading them needs root; P1c). *(Corrected in review: the brief first said "legacy".)* | [VERIFIED by orchestrator, read-only, 2026-11-13 ~02:05] / rules and Docker's backend [UNVERIFIED; orchestrator's guess: the docker snap's own iptables is legacy] |
| H3 | TCP listeners on all interfaces: 22 (also IPv6), 1880, 1883, 3000, 8083, 8091, 8123 (also IPv6), 18555. Loopback only: 18554, 39000, DNS stub. **Nothing on 443.** UDP: 1900, 5353 and two unidentified high ports | [VERIFIED by orchestrator, `ss` without `-p`, so no owners] |
| H4 | NanoMQ config `/var/snap/nanomq/current/nanomq.conf`: `allow_anonymous = true`, `no_match = allow`, password and ACL includes commented out, no TLS. Both include files are NanoMQ's stock examples and neither is referenced. The data dir is world-readable (files 0644) | [VERIFIED by orchestrator] |
| H5 | No client connected to the broker at one snapshot (01:36). The HA team knows of no MQTT client on the hub broker (nanomq was installed in Sept 2026). The NanoMQ REST API (8081) is not listening | [VERIFIED by orchestrator] / HA team's records [UNVERIFIED] |
| H6 | HA runs with `--network=host`. The Cloudflare tunnel reaches it on loopback. 8091 and 1880 are shown in HA's sidebar by `hass_ingress`, which proxies them server-side over 127.0.0.1 | [HA team's records, relayed by the orchestrator: UNVERIFIED]. Host networking also matches the HA project's design doc (`home-assistant/docs/superpowers/specs/2026-07-09-addons-phase3-design.md`, decision 1) [VERIFIED: read] |
| H7 | cloudflared runs `--protocol http2`, metrics on 127.0.0.1:39000. It needs **outbound** TCP 7844 to Cloudflare, not inbound 443 | [VERIFIED by orchestrator, process args] |
| H8 | 18554 (loopback) and 18555 (all interfaces) belong to HA's built-in go2rtc | [RESEARCHED: home-assistant/core `dev`, `homeassistant/components/go2rtc/server.py:53,56`: `rtsp: listen: "127.0.0.1:18554"`, `webrtc: listen: ":18555/tcp"`]. That this is the owning process on the hub is [UNVERIFIED: needs `sudo ss -ltnp`] |
| H9 | 3000 is probably zwave-js-ui's Z-Wave JS websocket server, which HA's `zwave_js` integration uses | [UNVERIFIED: owner needs root] |
| H10 | The HA project may later run add-ons, possibly a Mosquitto broker, on a Docker bridge `ha-addons`. Ports are published to **127.0.0.1 by default**, and a LAN-wide publish (`0.0.0.0:1883:1883`) is an explicit opt-in | [VERIFIED: read `home-assistant/docs/superpowers/specs/2026-07-09-addons-phase3-design.md` decisions 1–2]. Not deployed today [orchestrator] |

**Owners.** Other projects own these services. The runbook therefore makes asking each owner a step before anything of theirs is closed (P2). §6 names the owner of each port.

---

## 3. Research answers

### 3.1 Which firewall mechanism on Ubuntu Core

- **What persists on Core 26.** `/etc/systemd`, `/root`, `/var/snap` and `/etc/sysctl.d` are persistent writable paths. `/etc/iptables`, `/usr/local` and `/usr/sbin` are not, because they sit on the read-only base. [RESEARCHED: canonical/core-base `main` (name `core26`), `static/usr/lib/tmpfiles.d/core-writable.conf`: `C /writable/system-data/etc/systemd`, `C /writable/system-data/root`; core24's `static/etc/system-image/writable-paths` lists the same paths as `persistent`.] The base ships the iptables binaries (`snapcraft.yaml` slice `iptables_bins`) [RESEARCHED: same repo]. On the hub the front end is `/usr/sbin/iptables` → `iptables-nft` (H2) [VERIFIED by orchestrator]. Whether `iptables-save`/`ip6tables-save` and the `-legacy-save` variants are all on PATH is [UNVERIFIED]; P1b checks.
- **So a plain systemd unit in `/etc/systemd/system/` plus a script in `/root/hub-fw/` survives reboots.** Snap refreshes do not touch either path. A base (`core26`) refresh replaces only the read-only image [RESEARCHED: same files; the writable data lives in `/writable/system-data`].
- **Own snap with `firewall-control`.** The interface is `deny-auto-connection: true` [RESEARCHED: canonical/snapd master `interfaces/builtin/firewall_control.go:24-30`]. Outside the store, that means installing with `--dangerous` (no refreshes, no signature) or uploading a private snap, then `snap connect` by hand. It adds a package, a build and a store identity, only to run the same iptables commands. Rejected (§4).
- **Gadget or cloud-init.** The gadget would mean rebuilding the device image. cloud-init on Core runs at first boot, and whether it is even enabled on this hub is [UNVERIFIED]. Rejected.
- **iptables-persistent / netfilter-persistent** are Debian packages, and Core has no apt. Their unit's ordering pattern (`DefaultDependencies=no`, `Before=network-pre.target`) is the model for ours [RESEARCHED: Debian `netfilter-persistent.service`].

### 3.2 Coexistence with Docker and snapd

- Docker creates `DOCKER-USER`, `DOCKER-FORWARD`, `DOCKER`, `DOCKER-BRIDGE`, `DOCKER-INTERNAL`, `DOCKER-CT` and `DOCKER-INGRESS` in `filter`, and `DOCKER` in `nat`. It also adds a drop rule in `raw PREROUTING` for routed access to container addresses. Docker adds **no rules for host networking** [RESEARCHED: docs.docker.com/engine/network/firewall-iptables and /packet-filtering-firewalls, fetched 2026-11-13]. Neither page mentions Docker writing to `INPUT`.
- **Published ports bypass `INPUT`.** Published container traffic is DNAT'ed in `nat PREROUTING` and goes through `FORWARD`, "before it reaches the INPUT and OUTPUT chains" [RESEARCHED: same]. The place to filter it is `DOCKER-USER`, matching on `--ctorigdstport` [RESEARCHED: same].
- **Consequence for this hub.** HA uses host networking (H6), so 8123 and 18555 traffic **does** pass through `INPUT` and our chain filters it. A bridge-published LAN port would not be filtered. P1 lists `nat DOCKER` DNAT rules to show whether one exists today. HA project add-ons are loopback-published by default (H10), and those are unreachable from the LAN anyway.
- **Design rule (D3).** The firewall owns one chain per family (`HUB-INPUT`) and one jump at the top of `INPUT`. It never flushes `INPUT`, never changes a chain policy, and never touches any `DOCKER*` chain, `FORWARD`, `nat` or `raw`. Restarting Docker therefore cannot undo it, and turning it off cannot break Docker.
- **snapd** adds no iptables rules of its own that I know of [UNVERIFIED: P1c's saves show the baseline].
- **Backend (corrected in review).** The hub's `iptables` front end is nf_tables, and the legacy `ip_tables` tables are loaded too (H2). Docker may write to either one; the docker snap may ship its own (legacy) iptables [UNVERIFIED].
  - **The design does not depend on the backend.** Our chain and jump live wherever the front end `iptables`/`ip6tables` puts them (nf_tables). Every command in §7.2, the revert timer included, uses only that front end. We never touch Docker's chains, so it does not matter which backend holds them.
  - **Mixed backends: both are evaluated.** The nf_tables and legacy `INPUT` hooks each see every packet, and a DROP in either one drops it. An ACCEPT in one does **not** override a DROP in the other [RESEARCHED: netfilter hook semantics; both tables register on the same hook]. So our nf_tables DROP applies whatever a legacy INPUT says, and a legacy INPUT DROP rule (if one exists) would still drop traffic our chain accepts. P1c therefore lists `INPUT` rules in **both** views, and stops if there are any.
  - Conntrack is shared between them, so our `ESTABLISHED,RELATED` sees every connection.
  - P1c records both views, and V5 compares both views before and after.

### 3.3 IPv6

SSH and HA listen on IPv6 (H3). `ip6tables` gets the same chain. **ICMPv6 must be accepted** before any state-based drop, because blocking neighbour discovery breaks IPv6 on the link. Whether the LAN has a routed IPv6 prefix is [UNVERIFIED]. P1 checks `ip -6 addr show scope global`. Without one, LAN IPv6 means link-local `fe80::/10` only. If a phone tries 8123 over IPv6 and that is dropped, a dual-stack browser falls back to IPv4 [UNVERIFIED for HA's companion app].

### 3.4 Discovery traffic (mDNS 5353, SSDP 1900)

HA's zeroconf and SSDP discovery send multicast queries. The answers come back as multicast (mDNS, to 224.0.0.251:5353 / ff02::fb) or as unicast from the device's port 1900 (SSDP). Conntrack does not link those answers to the query, because the original destination was a multicast group. A default-drop chain therefore **silently breaks HA discovery** (new devices stop showing up as "Discovered") and HA's own mDNS announcement, which the companion app uses to find HA, unless 5353 and 1900 are allowed from the LAN. [UNVERIFIED: reasoning from conntrack semantics; not tested on this hub.] Q2 asks him to choose. The recommendation is to keep both open to the LAN.

### 3.5 NanoMQ 0.23.1: logins and ACLs (read in upstream source)

Sources: nanomq/nanomq tag `0.23.1` (`etc/nanomq.conf`, `etc/nanomq_acl.conf`, `etc/nanomq_pwd.conf`, `nanomq/acl_handler.c`, `nanomq/pub_handler.c`, `nanomq/sub_handler.c`) and its NanoNNG submodule at `8bc759b` (`src/supplemental/nanolib/conf_ver2.c`, `acl_conf.c`, `src/sp/protocol/mqtt/mqtt_parser.c`). Snap packaging: the sibling repo `giaever-online-iot/nanomq` (`snap/snapcraft.yaml`, `snap/hooks/install`, `post-refresh`, `src/bin/conf`).

- **Config keys.** `auth { allow_anonymous, no_match = allow|deny, deny_action = ignore|disconnect, cache {max_size, ttl}, password = {include "<file>"}, acl = {include "<file>"} }` [RESEARCHED: `conf_ver2.c:322-334, 1831-1842`]. The snap rewrites the commented include paths to `/var/snap/nanomq/current/nanomq_pwd.conf` and `/var/snap/nanomq/current/nanomq_acl.conf` [RESEARCHED: sibling `snap/snapcraft.yaml` override-build]. Whether the hub's own commented lines carry those paths is [UNVERIFIED]. P4 greps them.
- **Password file.** One `"user": "password"` per line [RESEARCHED: stock `etc/nanomq_pwd.conf`; parsed as a HOCON object of strings, `conf_ver2.c:685-702`].
- **Passwords are compared in plaintext with `strcmp`, and there is no hashing** [RESEARCHED: `mqtt_parser.c:1269-1299`, `verify_connect`]. The only alternative is `auth.http_auth`, which delegates to an HTTP service. That is out of scope.
- **⚠ Fail-open trap.** `verify_connect` accepts every client when `allow_anonymous = true`, **or when the password list is empty or failed to load** (`!auths.enable || auths.count == 0`) [RESEARCHED: `mqtt_parser.c:1275-1279`]. A wrong include path, a file that does not parse, or an empty file silently leaves the broker open, even with `allow_anonymous = false`. **V7 (anonymous refused) is therefore mandatory after every broker config change.**
- **Empty credentials** are refused once auth is active. The broker returns CONNACK 0x04 (v3.1.1) or "bad username or password" (v5). Wrong credentials get 0x05 or the v5 equivalent [RESEARCHED: same function].
- **ACL file.** `rules = [ {…} {…} ]`, where each rule has `permit` (`allow`|`deny`), optional `action` (`publish`|`subscribe`|`pubsub`, default both), optional `topics` (list of filters), and **one** of `username`, `clientid`, `ipaddr`, `ipaddrs`, `and`, `or`. `"#"` as a username means everyone. Topics may use `${username}` / `${clientid}` [RESEARCHED: `acl_conf.c:9-160`, `acl_handler.c:6-9`].
- **ACL evaluation is first match wins, top to bottom.** If no rule matches, `no_match` decides [RESEARCHED: `acl_handler.c:102-260`]. Two quirks: `ipaddr` compares the IPv4 string only, and the `and` operator's `sub_match` flag is not reset between rules. **D10 therefore uses only `username` rules** [RESEARCHED: same file].
- **What a denial does.** A publish is dropped with reason `BANNED` (`deny_action = ignore`), or the client is disconnected (`disconnect`). A subscribe gets a failure reason code, and the `disconnect` branch there is an unimplemented TODO. Both log `acl deny` at WARN [RESEARCHED: `pub_handler.c:1206-1221`, `sub_handler.c:323-340`]. The ACL cache (stock `max_size = 32`, `ttl = 1m`) means a rule change acts on connected clients within about a minute, or at once after a restart.
- **Listeners.** Removing the `listeners.ws` block turns the websocket listener off (`websocket->enable = false`) [RESEARCHED: `conf_ver2.c:388-398`]. TLS (8883) would need `listeners.ssl` with key, cert and CA under `/var/snap/nanomq/current/certs` (the snap's `/etc/certs` layout), plus each client's CA config. Out of scope (§12).
- **Reload.** There is no hot reload. `sudo snap restart nanomq` restarts the daemon, and the snap's `sudo nanomq.conf` editor restarts it on save [RESEARCHED: sibling `src/bin/conf`, `edit()`]. Connected clients are disconnected and must reconnect with credentials. In-memory sessions and retained messages are probably lost on restart unless persistence is configured [UNVERIFIED for this config]. Frigate republishes its retained topics on reconnect (W-15 §2.3).
- **File permissions across refreshes.** snapd copies `$SNAP_DATA` to the new revision with `cp -av`, which preserves mode and owner [RESEARCHED: canonical/snapd master `overlord/snapstate/backend/snapdata.go:373-380`, `osutil/cp.go:64-68,187`; the hub's snapd version not checked]. The snap's install and post-refresh hooks copy the stock files **only when they are missing** [RESEARCHED: sibling `snap/hooks/install`, `post-refresh`], so a `chmod 600` survives a refresh. V9 rechecks it after the next refresh.

### 3.6 Exact Frigate and HA topics (from W-15, `spec/home-assistant-hookup` at `7b65909`)

- Frigate: prefix `frigate`, client id `frigate`. It publishes `frigate/available` (retained, last will `offline`), `frigate/<cam>/…` state, `frigate/<cam>/<obj>/snapshot` (retained JPEG), events, reviews and stats, and it **subscribes `frigate/#`**. So the account needs pubsub on `frigate/#` (W-15 §2.3) [VERIFIED by W-15: Frigate source read].
- HA's Frigate integration subscribes `frigate/#` and publishes on `frigate/+/+/set` (switches, numbers, camera on/off) (W-15 P3 notes). HA's own MQTT integration uses the discovery prefix `homeassistant/#`, including `homeassistant/status` for birth and will [RESEARCHED: HA MQTT docs, default discovery prefix]. Any other HA MQTT topics are [UNVERIFIED: none known, H5].
- In the target state, Frigate's `mqtt.host` is `127.0.0.1` (W-15 F2 with `<BROKER_HOST>` = `127.0.0.1`).

---

## 4. Options considered

**Firewall mechanism**

| Option | Persists reboot / refresh | Moving parts | Lock-out safety | Verdict |
|---|---|---|---|---|
| (a) systemd unit in `/etc/systemd/system` + script in `/root/hub-fw` calling the base's iptables | yes / yes (both writable paths, §3.1) | 2 files | timed revert + armed boot (D8) | **chosen (D2)** |
| (b) own snap, daemon + `firewall-control` | yes / yes | build, `--dangerous` or store, manual connect, AppArmor on the snap's own iptables | same | rejected: more parts, same commands |
| (c) gadget or cloud-init | needs an image rebuild / first boot only | heavy | none | rejected |
| (d) router or AP isolation only | n/a | none on the hub | n/a | not a substitute: same-LAN peers still reach the hub. A good complement, out of scope |

**Where the drop lives**

| Option | Docker-safe | Clean revert | Verdict |
|---|---|---|---|
| own chain `HUB-INPUT`, final `-j DROP`, one jump at the top of INPUT | yes, INPUT policy and other chains untouched | `off` removes the jump and the chain | **chosen (D3, D4)** |
| `iptables -P INPUT DROP` + rules in INPUT | yes, but a half-applied state locks you out | must restore the policy | rejected: fail-closed |
| `iptables-restore` of a whole saved table | **no**, it overwrites Docker's chains | — | rejected |

**Broker exposure**

| Option | Who can connect | Verdict |
|---|---|---|
| bind `127.0.0.1:1883`, ws off, logins + ACL | local processes with a login | **target (D11)**: matches his "everything is local" |
| bind `0.0.0.0:1883` + firewall hole for `<FRIGATE_HOST>` only, logins + ACL | the laptop test bench + local | **interim only, if Q1 = 2** |
| anonymous, firewall only | any local process, unauthenticated | rejected: Frigate, HA, node-red and zwave-js-ui are separate trust domains |

**Inventory**

| Option | Catches | Change on hub | Verdict |
|---|---|---|---|
| (i) `ss` established-socket sampling, once a minute for 24 h, from the laptop over the existing SSH master | long-lived connections, MQTT, websockets, HA sessions | none | **chosen (D13)** |
| (ii) counting-only rules (`HUB-COUNT`, no target) for 24 h | every new connection, including short ones | yes (needs his go) | fallback if (i) is inconclusive |
| (iii) the NanoMQ REST API client list | MQTT only | enabling the API | rejected: the API is off (H5) |

---

## 5. Decisions record

- **D1. Bounded, operator-only.** No snap or repo code changes. The deliverables are this spec and, at plan stage, the script and unit text copied out of §7. *Reason:* the hub's services belong to other projects. A host-level firewall and broker config change nothing in their packaging.
- **D2. Mechanism: a systemd oneshot unit `/etc/systemd/system/hub-firewall.service` running `/bin/sh /root/hub-fw/hub-fw.sh boot`, ordered like netfilter-persistent (`DefaultDependencies=no`, `Before=network-pre.target`).** *Reason:* both paths are persistent writable paths on Core 26, and snap refreshes never touch them (§3.1). It uses only binaries the base already ships. Rules are in place before the network comes up. Calling the script through `/bin/sh` avoids depending on exec permission under `/root`.
- **D3. One chain per family, `HUB-INPUT`, and one jump at the top of `INPUT`. Nothing else is touched.** *Reason:* Docker's chains, the `FORWARD` policy and the `nat`/`raw` tables stay exactly as Docker manages them (§3.2). A Docker restart cannot undo our rules. `off` restores the pre-apply `INPUT` exactly, by deleting only what we added.
- **D4. Default drop is the chain's last rule, not the `INPUT` policy. Egress is not filtered.** *Reason:* while the chain is being rebuilt, a partial state is fail-open, never fail-closed. The script flushes and appends ACCEPTs and adds `DROP` last, so a failure mid-way (with `set -e`) leaves the hub reachable. Outbound stays default-allow: cloudflared needs outbound 7844 (H7), HA needs outbound to Frigate and cloud services, and the cameras are reached outbound.
- **D5. Base allows, both families unless noted:** loopback; `ESTABLISHED,RELATED`; ICMPv6, all types, placed before the `INVALID` drop; drop `INVALID`; traffic from the hub's own Docker bridges (`docker0`, `br-+`); a rate-limited `LOG` (prefix `HUB-DROP `, 6/min) before the final DROP, so a silent break is visible in `journalctl -k`; TCP 22 from any source; TCP 443 from any source; IPv4 ICMP echo from `<LAN_CIDR>`; IGMP (IPv4) from any source; DHCPv4 replies (udp 67→68); DHCPv6 replies from link-local (udp 547→546). *Reasons:* loopback carries HA↔ingress panels, HA↔zwave-js (3000), the tunnel→HA leg, Frigate↔broker (target) and a kiosk on the hub using the hub's own LAN address, because Linux delivers to a local address via `lo` [UNVERIFIED on the hub: V10 checks the kiosk]. SSH comes from any source so a renumbered LAN or a remote path can never lock it out. **443 stays because Joachim asked for it. Today it has no effect at all, because nothing listens there and the tunnel is outbound-only (H3, H7). It only matters if a local HTTPS service is ever added.** The Docker bridges carry the hub's own containers, which the HA project controls. Blocking them would silently break add-ons that reach host services (R3). **IGMP** must be accepted because a default-drop INPUT also drops IGMP membership queries. The hub then stops answering them, and IGMP-snooping switches/APs expire its multicast groups after about 260 s, which silently breaks mDNS/SSDP receive. IPv6's MLD is already covered by the ICMPv6 accept *(review)* [UNVERIFIED: reasoned from IGMP snooping behaviour, not tested; V12].
- **D6. Holes are explicit, per port, with an owner (table §6). The secure default is that only SSH, 443 and the tunnel work, plus the listed holes.** 8123 is KEEP from `<LAN_CIDR>` (phones and kiosk). 1883, 8083, 8091, 1880 and 3000 are **closed to the LAN**. 18555 and discovery follow Q3 and Q2. *Reason:* his steer, the orchestrator's owner facts (H6), and the inventory rule (D13).
- **D7. The firewall does not depend on which broker runs, and Docker-published LAN ports are out of `INPUT`'s reach.** The rules filter by port, not by product: a Mosquitto add-on on 1883 later is closed just the same if it listens on the host. If P1 finds a bridge-published LAN port (a `DNAT` rule in `nat DOCKER`), that port goes on the holes list, and filtering it in `DOCKER-USER` becomes a follow-up item, not part of this one. *Reason:* H10, §3.2. One mechanism per item keeps the revert exact.
- **D8. Lock-out safety: arm, apply, confirm from a fresh connection, then persist.**
  - `apply` saves backups of both backends' views (front end and `-legacy-save`), **arms first** a transient timer that runs `off` (`systemd-run --no-block --on-active=600`, with `DefaultDependencies=no` and `RemainAfterElapse=no`), and **refuses to build if the timer is not active**.
  - Joachim checks reachability (V4 and a phone on 8123), then confirms from a **new, non-multiplexed** SSH connection (`-o ControlMaster=no -o ControlPath=none`). That proves new connections are accepted, not just the existing one.
  - `confirm` refuses if the timer has already fired or the jump is missing, so it cannot "confirm" a state that has already been reverted.
  - The unit is enabled only after confirm.
  - A reboot rehearsal runs with the marker file `/root/hub-fw/armed` present. At boot the script **builds first and then arms** (non-blocking, so an early-boot unit cannot deadlock on `sysinit.target`), and the unit has `TimeoutStartSec=30s`.
  - The marker is removed only after a confirmed post-reboot session.

  *Reason:* every state can be recovered without console access, either by the timer or by the reboot before persistence. R1 covers what happens on a reboot with wrong rules. *(The `--no-block`, build-then-arm order, the confirm guards, the non-multiplexed proof session and the 600 s window all come from the builder check.)*
- **D9. Broker auth on: `allow_anonymous = false`, `no_match = deny`, `deny_action = ignore`, password and ACL includes active.** *Reason:* §3.5. `deny` makes the ACL default-closed. `ignore` because `disconnect` is only implemented for publish, and both modes log `acl deny`.
- **D10. One account per application that actually uses MQTT, `username` rules only, and a final deny-all rule.** Frigate and HA get accounts now. node-red and zwave-js-ui get one **only if their owners confirm they use MQTT** (P2): no client is known (H5), and zwave-js-ui talks to HA over its own websocket (3000). A temporary `<MQTT_USER_PROBE>` is used for V8 and removed afterwards. *Reason:* separate trust domains (orchestrator, Joachim's "one per application"). A leaked password exposes only that application's topics. `username` rules avoid the `and`/`ipaddr` quirks (§3.5).
- **D11. Target listener: `bind = "127.0.0.1:1883"`, websocket listener removed, no TLS.** *Reason:* in the target state every client is on the hub (Frigate, HA, node-red, zwave-js-ui), so the broker need not be on the LAN at all. This is defence in depth beside the firewall. Nothing is known to use 8083 (H5). If Q1 = 2 (interim laptop bench), the bind stays `0.0.0.0:1883` and the firewall's `TCP_HOST4="1883/<FRIGATE_HOST>"` row opens it to the laptop only, until the bench moves.
- **D12. Credentials: the password file is `0600 root:root`, passwords are generated and typed at the hub, and nothing goes in the repo.** *Reason:* NanoMQ stores and compares plaintext (§3.5). The data dir is world-readable today (H4), and `cp -av` keeps a tightened mode across refreshes. Passwords use `[A-Za-z0-9]` only, which avoids HOCON quoting problems with `"` and `\`. Each client's own copy lives in that client's config (Frigate `config.yml` 0600; HA's `.storage`), as W-15 R1 accepts.
- **D13. Inventory before closing anything:** 24 h of read-only socket sampling from the laptop over the orchestrator's existing SSH master (§7.1), plus a question to each owner project (P2). **Decision rule:** a port with no non-loopback peer in 24 h **and** an owner who knows of no LAN client is low risk to close. Any peer seen, or any owner who says "used", puts the port on the holes list with that owner's source. *Reason:* one snapshot showed nothing (H5), and one-minute sampling misses short connections (R10). The owner question covers the rare client.
- **D14. Order across items: W-18 inventory, then broker (B), then firewall (A), then W-15 on the hub once W-7 lands. W-16 is independent** (§10). *Reason:* the broker change is safe now because no clients exist. The firewall should be in place **before** Frigate arrives on the hub, so Frigate's 8971/8554/8555 start closed to the LAN by default.
- **D15. Laptop-side UFW is optional, low priority and Joachim's go only** (§11).

---

## 6. Holes table (inbound to the hub from the LAN)

"Closed" means the LAN gets a timeout. Loopback is never affected (D5), so every local consumer keeps working.

| Port | Owner (ask first, P2) | What it is for | Default | What breaks if closed to the LAN |
|---|---|---|---|---|
| 22/tcp (v4+v6) | Joachim (Ubuntu Core sshd) | terminal, orchestrator's read-only master | **OPEN, any source** | everything remote; never closed |
| 443/tcp | none, nothing listens (H3) | his steer; future local HTTPS | **OPEN, any source (no effect today)** | nothing today |
| 8123/tcp (v4+v6) | home-assistant project | HA UI for phones on Wi-Fi and the wall kiosk; kiosk auto-login needs its own address to reach 8123 directly | **KEEP, from `<LAN_CIDR>`** (+ `fe80::/10`, `<LAN6_CIDR>` if any) | phones on Wi-Fi and the kiosk lose HA (the tunnel still works) |
| 18555/tcp | home-assistant project (HA's go2rtc, H8) | WebRTC media for HA camera live view on LAN devices | **Q3** (recommend OPEN from `<LAN_CIDR>` once cameras are in HA) | LAN live view in HA falls back to a slower path or fails [UNVERIFIED which] |
| 5353/udp, 1900/udp | home-assistant project | mDNS/SSDP discovery and HA's own announcement (§3.4) | **Q2** (recommend OPEN from the LAN) | new devices are no longer auto-discovered; the companion app cannot find HA by mDNS |
| 1883/tcp | nanomq project (giaever-online-iot/nanomq); clients: Frigate, HA | MQTT | **CLOSED** (bind loopback, D11) | nothing in the target state. Interim (Q1 = 2): open to `<FRIGATE_HOST>` only |
| 8083/tcp | nanomq project | MQTT over websocket | **CLOSED** (listener removed, D11) | nothing known (H5) |
| 8091/tcp | zwave-js-ui project | zwave-js-ui UI; HA shows it via ingress over loopback (H6) | **CLOSED** | opening the UI directly from another machine; HA's sidebar panel keeps working |
| 1880/tcp | node-red project | node-red editor/UI; HA ingress over loopback (H6) | **CLOSED** | same as 8091 |
| 3000/tcp | zwave-js-ui project (probably, H9) | Z-Wave JS websocket for HA's `zwave_js` (local) | **CLOSED** | a Z-Wave JS client on another machine (none known) |
| 2 high UDP ports | unknown, P1 identifies them | unknown | **CLOSED** unless P1/P2 say otherwise | unknown until identified |
| 8971, 8554, 8555 (future, Frigate on hub) | frigate project (this repo) | Frigate UI, RTSP restream (W-16), WebRTC | **CLOSED** until decided when W-7 deploys | nothing on the hub today. HA reaches Frigate over loopback in the target state |

**A source-address rule is a reachability limit, not authentication.** On the same LAN segment, a device can spoof a source address or take over an IP by ARP spoofing. "From `<FRIGATE_HOST>` only" and "from `<LAN_CIDR>`" do not prove who is connecting. The real controls are the broker logins (B), HA's own login and SSH keys.

---

## 7. Artifacts (text only; the plan copies them into files)

### 7.1 Inventory sampler (read-only; runs on the laptop; writes only to a local file)

```sh
#!/bin/sh
# hub-port-sample.sh: W-18 inventory. READ-ONLY: runs `ss` on the hub once a minute.
# Usage: SSH_OPTS='-S <control-socket>' sh hub-port-sample.sh <HUB_SSH> <outfile> [minutes]
# The outfile holds LAN peer addresses: keep it in a scratch dir, never in a repo.
set -u
target=$1; out=$2; n=${3:-1440}
ports='22 443 1880 1883 3000 8083 8091 8123 18555'
tmp=$(mktemp) || exit 1
i=0
while [ "$i" -lt "$n" ]; do
  ts=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  # shellcheck disable=SC2086
  ssh -n -o BatchMode=yes ${SSH_OPTS:-} "$target" 'ss -Htn state established' > "$tmp" 2>/dev/null
  rc=$?
  echo "$ts SAMPLE rc=$rc" >> "$out"          # heartbeat: one per minute, rc=0 when the sample worked
  awk -v ts="$ts" -v ports="$ports" '
      BEGIN { n = split(ports, p, " "); for (k = 1; k <= n; k++) want[p[k]] = 1 }
      { lp = $3; sub(/.*:/, "", lp); if (!(lp in want)) next
        lh = $3; sub(/:[0-9]+$/, "", lh); gsub(/[][]/, "", lh)
        rh = $4; sub(/:[0-9]+$/, "", rh); gsub(/[][]/, "", rh)
        if (rh ~ /^(127\.|::1$|::ffff:127\.)/) cls = "loopback"
        else if (rh == lh) cls = "self"      # the hub talking to its own LAN address (e.g. a local kiosk)
        else cls = "remote"
        print ts, lp, cls, rh }' "$tmp" >> "$out"
  i=$((i + 1)); sleep 60
done
rm -f "$tmp"
```
**Validity check first:** `grep -c 'SAMPLE rc=0' <outfile>` must be close to 1440 for a 24 h run. A dead SSH master gives `rc=255` lines, and **an empty sample must never be read as "no peers"**. Then the summary: `awk '$3=="remote"{print $2, $4}' <outfile> | sort | uniq -c | sort -rn`. With `state established`, `ss` drops the State column, so `$3` is the local and `$4` the peer address [VERIFIED: the awk run against stubbed `ss` lines for IPv4, IPv4-mapped IPv6 and IPv6; RESEARCHED: iproute2 `ss` output format]. UDP discovery is not seen this way (connectionless); Q2 decides it. The orchestrator's own SSH session shows up on 22, and that is expected.

### 7.2 Firewall script `/root/hub-fw/hub-fw.sh`

```sh
#!/bin/sh
# hub-fw.sh: W-18 host firewall for the hub (Ubuntu Core). Run as root.
# Usage: sh /root/hub-fw/hub-fw.sh apply|confirm|off|status|on|boot
# Owns ONE chain per family (HUB-INPUT) and ONE jump at the top of INPUT.
# Never flushes INPUT, never changes a policy, never touches DOCKER*, FORWARD, nat or raw.
set -eu

# ---- settings (spec section 6) -----------------------------------------
LAN4='<LAN_CIDR>'      # home LAN, IPv4 CIDR(s), space-separated
LAN6='fe80::/10'       # add the LAN's IPv6 prefix if it has one: 'fe80::/10 <LAN6_CIDR>'
TCP_ANY='22 443'       # any source
TCP_LAN='8123'         # LAN only; add 18555 if Q3 = open
TCP_HOST4=''           # 'port/addr' pairs, e.g. '1883/<FRIGATE_HOST>' (interim, Q1 = 2)
DISCOVERY='yes'        # Q2: mDNS 5353 + SSDP 1900 from the LAN
REVERT_SECONDS=600
# -------------------------------------------------------------------------
DIR=/root/hub-fw
C=HUB-INPUT

case "$LAN4 $LAN6 $TCP_HOST4" in *'<'*) echo "hub-fw: fill the placeholders first" >&2; exit 2;; esac

v4() { iptables -w "$@"; }
v6() { ip6tables -w "$@"; }

build() {   # $1 = v4 | v6
  f=$1
  $f -N "$C" 2>/dev/null || true
  $f -F "$C"
  $f -A "$C" -i lo -j ACCEPT
  $f -A "$C" -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
  if [ "$f" = v6 ]; then $f -A "$C" -p ipv6-icmp -j ACCEPT; fi
  $f -A "$C" -m conntrack --ctstate INVALID -j DROP
  $f -A "$C" -i docker0 -j ACCEPT
  $f -A "$C" -i br-+ -j ACCEPT
  for p in $TCP_ANY; do $f -A "$C" -p tcp --dport "$p" -j ACCEPT; done
  if [ "$f" = v4 ]; then nets=$LAN4; else nets=$LAN6; fi
  for n in $nets; do
    for p in $TCP_LAN; do $f -A "$C" -s "$n" -p tcp --dport "$p" -j ACCEPT; done
    if [ "$DISCOVERY" = yes ]; then
      $f -A "$C" -s "$n" -p udp --dport 5353 -j ACCEPT
      $f -A "$C" -s "$n" -p udp --dport 1900 -j ACCEPT
      $f -A "$C" -s "$n" -p udp --sport 1900 -j ACCEPT
    fi
  done
  if [ "$f" = v4 ]; then
    for n in $nets; do $f -A "$C" -s "$n" -p icmp --icmp-type echo-request -j ACCEPT; done
    $f -A "$C" -p igmp -j ACCEPT    # answer IGMP queries, or snooping switches/APs prune the hub's mDNS/SSDP groups (~260 s)
    $f -A "$C" -p udp --sport 67 --dport 68 -j ACCEPT
    for hp in $TCP_HOST4; do $f -A "$C" -s "${hp#*/}" -p tcp --dport "${hp%%/*}" -j ACCEPT; done
  else
    $f -A "$C" -s fe80::/10 -p udp --sport 547 --dport 546 -j ACCEPT
  fi
  $f -A "$C" -m limit --limit 6/min -j LOG --log-prefix "HUB-DROP "
  $f -A "$C" -j DROP
  $f -C INPUT -j "$C" 2>/dev/null || $f -I INPUT 1 -j "$C"
}

off() {
  for f in v4 v6; do
    while $f -D INPUT -j "$C" 2>/dev/null; do :; done
    $f -F "$C" 2>/dev/null || true
    $f -X "$C" 2>/dev/null || true
  done
}

arm() {   # --no-block + DefaultDependencies=no: never waits on sysinit.target (safe from an early-boot unit)
  systemctl stop hub-fw-revert.timer hub-fw-revert.service 2>/dev/null || true
  systemctl reset-failed hub-fw-revert.timer hub-fw-revert.service 2>/dev/null || true
  systemd-run --no-block --unit=hub-fw-revert --on-active="$REVERT_SECONDS" \
    --timer-property=DefaultDependencies=no --timer-property=RemainAfterElapse=no \
    /bin/sh "$DIR/hub-fw.sh" off
}

confirm() {
  systemctl is-active --quiet hub-fw-revert.timer ||
    { echo "hub-fw: NO revert timer active: it already fired (firewall is OFF) or was never armed. Check: status" >&2; exit 1; }
  for f in v4 v6; do $f -C INPUT -j "$C" ||
    { echo "hub-fw: $f jump missing: not confirming; let the timer revert" >&2; exit 1; }; done
  systemctl stop hub-fw-revert.timer
  echo "confirmed: revert timer stopped, rules stay"
}

status() {
  for f in v4 v6; do
    echo "== $f"; $f -S INPUT | sed -n '1,3p'
    $f -L "$C" -n -v --line-numbers 2>/dev/null || echo "(no $C chain)"
  done
  systemctl list-timers --all --no-pager hub-fw-revert.timer 2>/dev/null || true
}

case "${1:-}" in
  apply)
    umask 077; mkdir -p "$DIR/backup"; ts=$(date -u +%Y%m%dT%H%M%SZ)
    iptables-save > "$DIR/backup/$ts.nft.v4"; ip6tables-save > "$DIR/backup/$ts.nft.v6"   # front end (nf_tables on the hub)
    if command -v iptables-legacy-save >/dev/null; then
      iptables-legacy-save > "$DIR/backup/$ts.legacy.v4"; ip6tables-legacy-save > "$DIR/backup/$ts.legacy.v6"
    fi
    arm; sleep 1
    systemctl is-active --quiet hub-fw-revert.timer || { echo "hub-fw: revert timer did not start: NOT applying" >&2; exit 1; }
    build v4; build v6
    echo "APPLIED. Revert in ${REVERT_SECONDS}s unless confirmed from a NEW ssh session: sudo sh $DIR/hub-fw.sh confirm" ;;
  confirm) confirm ;;
  boot)    build v4; build v6; if [ -e "$DIR/armed" ]; then arm || echo "hub-fw: arming failed at boot" >&2; fi ;;
  on)      build v4; build v6 ;;   # no safety net: use apply
  off)     off ;;
  status)  status ;;
  *) echo "usage: $0 apply|confirm|off|status|on|boot" >&2; exit 2 ;;
esac
```

### 7.3 Unit `/etc/systemd/system/hub-firewall.service`

```ini
[Unit]
Description=Hub host firewall (W-18): HUB-INPUT chains
DefaultDependencies=no
Wants=network-pre.target systemd-modules-load.service local-fs.target
After=systemd-modules-load.service local-fs.target
Before=network-pre.target shutdown.target
Conflicts=shutdown.target
ConditionPathExists=/root/hub-fw/hub-fw.sh

[Service]
Type=oneshot
RemainAfterExit=yes
TimeoutStartSec=30s
ExecStart=/bin/sh /root/hub-fw/hub-fw.sh boot

[Install]
WantedBy=multi-user.target
```

### 7.4 Broker files (target state; `<…>` filled at the hub only)

`/var/snap/nanomq/current/nanomq_pwd.conf` (mode 0600):
```
"<MQTT_USER_FRIGATE>": "<MQTT_PASSWORD_FRIGATE>"
"<MQTT_USER_HA>": "<MQTT_PASSWORD_HA>"
```
(add `<MQTT_USER_NODERED>` / `<MQTT_USER_ZWAVE>` only if P2 says they use MQTT; `<MQTT_USER_PROBE>` only during V8)

`/var/snap/nanomq/current/nanomq_acl.conf`:
```
rules = [
	{"permit": "allow", "username": "<MQTT_USER_FRIGATE>", "action": "pubsub", "topics": ["frigate/#"]}
	{"permit": "allow", "username": "<MQTT_USER_HA>", "action": "subscribe", "topics": ["homeassistant/#", "frigate/#"]}
	{"permit": "allow", "username": "<MQTT_USER_HA>", "action": "publish", "topics": ["homeassistant/#", "frigate/+/set", "frigate/+/+/set", "frigate/+/ptz"]}
	# only if P2 confirms MQTT use:
	# {"permit": "allow", "username": "<MQTT_USER_NODERED>", "action": "pubsub", "topics": ["node-red/#"]}
	# {"permit": "allow", "username": "<MQTT_USER_ZWAVE>", "action": "pubsub", "topics": ["zwave/#", "homeassistant/#"]}
	# only during V8:
	# {"permit": "allow", "username": "<MQTT_USER_PROBE>", "action": "pubsub", "topics": ["probe/#"]}
	{"permit": "deny"}
]
```
The node-red and zwave-js-ui topic roots are those apps' defaults [UNVERIFIED: their owners give the real prefixes in P2]. If HA also needs MQTT entities outside `homeassistant/#`, the HA project names them in P2. HA's publish list covers W-15's `frigate/+/+/set` plus `frigate/+/set` (e.g. `frigate/notifications/set`) and `frigate/<cam>/ptz` *(builder check)*. Whether the integration publishes anything else is [UNVERIFIED]. A missing topic is dropped silently (`deny_action = ignore`) and logged as `acl deny`, which V11 watches. Every client must connect to **`127.0.0.1`, not `localhost`**, because the broker binds IPv4 loopback only and `localhost` may resolve to `::1`.

`nanomq.conf`, the changed blocks only (everything else stays as is):
```
listeners.tcp {
    bind = "127.0.0.1:1883"      # Q1 = 2 (interim laptop bench): keep "0.0.0.0:1883"
}
# listeners.ws block: deleted (or fully commented out)

auth {
    allow_anonymous = false
    no_match = deny
    deny_action = ignore
    cache = {
        max_size = 32
        ttl = 1m
    }
    password = {include "/var/snap/nanomq/current/nanomq_pwd.conf"}
    acl = {include "/var/snap/nanomq/current/nanomq_acl.conf"}
}
```

---

## 8. Operator runbook

Who runs what: **P** steps are read-only, and the orchestrator may run them over its SSH master (the `sudo` reads change nothing). **B** and **F** steps change the hub and need **Joachim's direct go** at the hub. Every command is in a code block, so copy it from there (*builder check*: commands inside table cells carried markdown escapes).

**A "new SSH session" means a fresh TCP connection.** If the laptop's SSH config multiplexes (ControlMaster/ControlPersist, as the orchestrator's master does), a plain `ssh` reuses the old connection and proves nothing. Always open the proof session with:
```sh
ssh -o ControlMaster=no -o ControlPath=none <HUB_SSH>
```

### 8.1 Preflight (read-only)

**P0. Recovery readiness** *(builder check)*. Find out whether the data partition is encrypted and whether a console login exists. R1's last-resort disk route depends on both.
```sh
sudo snap recovery --show-keys 2>&1 | head -3     # keys shown => FDE is on: store them in his password manager
grep -c . /var/lib/extrausers/shadow 2>/dev/null   # >0 => some local user exists; whether it has a console password is his to know
```

**P1a. Who owns each port** (fills the Owner column in §6 for 3000, 18555 and the two UDP ports; amend §6 if any owner differs):
```sh
sudo ss -ltnup
```

**P1b. Tools and front end.** All paths must print. `iptables -V` is expected to say `(nf_tables)` (H2). That is fine, because the script uses only this front end (§3.2). The `-legacy-save` tools are only used to read the legacy view.
```sh
command -v iptables ip6tables iptables-save ip6tables-save iptables-legacy-save ip6tables-legacy-save systemd-run
sudo iptables -V; sudo ip6tables -V
```

**P1c. Baseline**, kept in a root-only persistent place, because a 24 h inventory may span a reboot:
```sh
sudo install -d -m 0700 /root/hub-fw
sudo sh -c 'cd /root/hub-fw && iptables-save > pre.nft.v4 && ip6tables-save > pre.nft.v6 && iptables-legacy-save > pre.legacy.v4 && ip6tables-legacy-save > pre.legacy.v6'
sudo grep -c '^:DOCKER' /root/hub-fw/pre.nft.v4 /root/hub-fw/pre.legacy.v4      # record which view holds Docker's chains
sudo grep -E '^-A INPUT' /root/hub-fw/pre.*.v4 /root/hub-fw/pre.*.v6             # expected: nothing, in either backend
```
Record which backend shows `:DOCKER` chains (expected ≥ 1 in exactly one view while Docker runs). **Zero in the nft view is not a stop on its own**, because the design does not depend on the backend (§3.2). If **any** `-A INPUT` line exists in **either** backend, **stop** and add its ports to §6. A legacy DROP would still apply next to ours, and our final DROP would override an ACCEPT in either view.

**P1d. Docker-published LAN ports** (these bypass INPUT, D7):
```sh
sudo grep -h -E '^-A DOCKER .*DNAT' /root/hub-fw/pre.nft.v4 /root/hub-fw/pre.legacy.v4 | grep -v -- '-d 127\.'
```
Expected: nothing. Loopback publishes (`-d 127.0.0.1/32`) are filtered out, because they cannot be reached from the LAN anyway. Any line left is a LAN-published port: add it to §6 and **stop** (filtering it in DOCKER-USER is a follow-up).

**P1e. IPv6 prefix** (a global or ULA address means put that prefix in `LAN6`):
```sh
ip -6 addr show scope global
```

**P1f. The LAN's IPv4 CIDR**, from the default-route interface only, so the Docker bridges do not show up:
```sh
ip -4 route show scope link dev "$(ip -4 route show default | awk '{print $5; exit}')"
```

**P2. Ask each owner project's orchestrator** (home-assistant, zwave-js-ui, node-red, nanomq, and the kiosk owner, probably go-core): *"Does anything on another machine use port N on the hub? Does your app take inbound callbacks on any other port? Does your app use MQTT, with which client and which topics? Will HA stay on host networking?"* Record one answer per §6 row. A "yes" turns the row into a hole with that owner's source.

**P3. Inventory** (only if Q4 = 1): the orchestrator runs §7.1 with `n=1440`. Apply D13's rule only when the heartbeat count is close to 1440 (§7.1 validity check).

**P4. Broker state:**
```sh
grep -n -E 'allow_anonymous|no_match|include|bind' /var/snap/nanomq/current/nanomq.conf
stat -c '%a %U %n' /var/snap/nanomq/current/nanomq*.conf
```
Expected: the auth lines as in H4, include paths under `/var/snap/nanomq/current/` (if they differ, use the hub's paths in §7.4), and mode `644 root`.

### 8.2 Broker (B), done before the firewall (D14)

**B0. Back up the three files:**
```sh
cd /var/snap/nanomq/current && for f in nanomq.conf nanomq_pwd.conf nanomq_acl.conf; do sudo cp -p "$f" "$f.pre-w18"; done
```
**RB-B (broker rollback, any time):**
```sh
cd /var/snap/nanomq/current && for f in nanomq.conf nanomq_pwd.conf nanomq_acl.conf; do sudo cp -p "$f.pre-w18" "$f"; done && sudo snap restart nanomq
```

**B1. Generate one password per account at the hub**: Frigate, HA, the probe, and node-red/zwave only if P2 said so. Run the line once per account and keep the results in his password manager:
```sh
head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9'; echo
```

**B2. Lock the password file down, then fill it.** In the editor, pick `nanomq_pwd.conf` and replace the stock pairs with the §7.4 lines **plus** the probe line `"<MQTT_USER_PROBE>": "<MQTT_PASSWORD_PROBE>"`, using his values. Saving restarts the broker. Auth is still off at this point, so the restart is harmless.
```sh
sudo chmod 600 /var/snap/nanomq/current/nanomq_pwd.conf
sudo nanomq.conf '*'
stat -c '%a %U' /var/snap/nanomq/current/nanomq_pwd.conf          # expected: 600 root
ls -la /var/snap/nanomq/current/ | grep -E '~$|\.sw[po]$'          # expected: nothing (no editor leftovers)
```

**B3. ACL.** Run `sudo nanomq.conf '*'`, pick `nanomq_acl.conf`, and replace its contents with §7.4, **with the probe rule uncommented**. Save.

**B4. Auth on.** Run `sudo nanomq.conf`, which opens `nanomq.conf`, and apply the §7.4 blocks: bind, websocket removed, auth. Save. The broker restarts with auth on.
```sh
sudo snap services nanomq                 # expected: active
sudo snap logs nanomq -n 50               # expected: no parse/include error
```
If either check fails: RB-B.

**B5. Run V7, V8 and V9** (§9). If any fails: RB-B.

**B6. Remove the probe.** Delete the probe line from `nanomq_pwd.conf` and comment the probe rule out again in `nanomq_acl.conf` (both with `sudo nanomq.conf '*'`). Then rerun V7 and V9's `stat`/`ls` checks.

**B7. Clients.** HA: the HA project (or Joachim in HA › Settings › Devices & services › MQTT) uses broker `127.0.0.1`, port 1883, and `<MQTT_USER_HA>`. Frigate: W-15 F2 with `host: 127.0.0.1` and `<MQTT_USER_FRIGATE>`. Expected: HA's MQTT integration shows connected. Rollback: remove HA's MQTT entry.

### 8.3 Firewall (A)

Keep session **S1** open on the hub throughout. Session **S2** is the fresh-connection proof (the command at the top of §8).

**F1. Prepare the script on the laptop**, outside any repo: save §7.2 as `hub-fw.sh`. Fill `LAN4` (from P1f) and `LAN6` (from P1e), and set `TCP_LAN`, `TCP_HOST4` and `DISCOVERY` from the answers to Q1–Q3. Save §7.3 as `hub-firewall.service`. Then copy both over (`cat` over SSH works without sftp-server on the hub):
```sh
sh -n hub-fw.sh && ssh <HUB_SSH> 'cat > hub-fw.sh' < hub-fw.sh && ssh <HUB_SSH> 'cat > hub-firewall.service' < hub-firewall.service
```

**F2. Install the script** (on the hub):
```sh
sudo install -d -m 0700 /root/hub-fw && sudo install -m 0700 ~/hub-fw.sh /root/hub-fw/hub-fw.sh && rm ~/hub-fw.sh
sudo ls -l /root/hub-fw/hub-fw.sh          # expected: -rwx------ root root
```
Rollback: `sudo rm /root/hub-fw/hub-fw.sh`.

**F3. Re-check the listeners, then apply** (in S1). Run P1a again first. Any new listener since P1a goes into §6 before applying.
```sh
sudo ss -ltnup
sudo sh /root/hub-fw/hub-fw.sh apply
```
Expected: `APPLIED. Revert in 600s…`, and S1 stays alive (ESTABLISHED). The script refuses to apply if the revert timer did not start. Rollback is **automatic** after 600 s. To revert by hand: `sudo sh /root/hub-fw/hub-fw.sh off`.

**F4. Check, then confirm. All of this must fit inside the 10 minutes.**
1. From the laptop: V4.
2. From a phone on Wi-Fi: open HA (8123).
3. Open S2 with the fresh-connection command. If S2 cannot log in, **do nothing**: the timer reverts at 600 s, and then you debug with `status`.
4. In S2:
```sh
sudo sh /root/hub-fw/hub-fw.sh confirm
```
Expected: `confirmed: revert timer stopped, rules stay`. If it says `NO revert timer active`, the window has passed and the rules are already off. Re-run F3.

**F5. Run V2, V5 and V10.** If any fails: `sudo sh /root/hub-fw/hub-fw.sh off`.

**F6. Persist with the armed marker:**
```sh
sudo install -m 0644 ~/hub-firewall.service /etc/systemd/system/hub-firewall.service && rm ~/hub-firewall.service
sudo systemctl daemon-reload
sudo touch /root/hub-fw/armed
sudo systemctl enable hub-firewall.service
systemctl is-enabled hub-firewall.service      # expected: enabled
```
Rollback: `sudo systemctl disable hub-firewall.service`.

**F7. Reboot rehearsal.** Run `sudo reboot`. After about 1–2 min, open a fresh-connection session and run **V6 first**, then confirm:
```sh
sudo sh /root/hub-fw/hub-fw.sh status
sudo sh /root/hub-fw/hub-fw.sh confirm
```
If you cannot log in: wait until 10 min after boot, when the armed revert runs `off`. Then log in and run `sudo systemctl disable hub-firewall.service`.

**F8. Disarm** (future boots then apply without a revert timer):
```sh
sudo rm /root/hub-fw/armed
```
Rollback: `sudo touch /root/hub-fw/armed`.

**RB-A (full firewall rollback, any time):**
```sh
sudo systemctl disable hub-firewall.service; sudo sh /root/hub-fw/hub-fw.sh off
```
That restores the pre-apply `INPUT` exactly (D3). Optionally, also remove the files:
```sh
sudo rm /etc/systemd/system/hub-firewall.service && sudo systemctl daemon-reload && sudo rm -r /root/hub-fw
```
The `pre.*` and `backup/*` files are a record only. **Never `iptables-restore` (or `iptables-legacy-restore`) them**, because that would overwrite Docker's current chains in whichever backend holds them.

**Changing a hole later:** edit the settings on the laptop copy, then run F1, F2, F3 and F4 again. `apply` rebuilds the chain and re-arms the timer. **Never use `on` for a changed rule set**, because it has no timer.

---

## 9. Verification

**V1. Preflight complete.** P0–P4 are recorded: owners known, the front end recorded (`(nf_tables)` expected), the backend holding Docker's chains recorded, no LAN-published DNAT in either view (or rows added), no prior `-A INPUT` in either view.

**V2. Chains in place, both families:**
```sh
sudo sh /root/hub-fw/hub-fw.sh status
```
Expected, for v4 and for v6: the first INPUT rule is `-A INPUT -j HUB-INPUT`, and the last two `HUB-INPUT` rules are `LOG … HUB-DROP` and `DROP`.

**V3. A new SSH connection works.** S2 in F4 and the F7 session, each opened with the fresh-connection command.

**V4. From the laptop, on the LAN:**
```sh
for p in 22 443 1880 1883 3000 8083 8091 8123 18555; do nc -zv -w3 <HUB_HOST> $p; done
```
Expected:
- 22 and 8123 `succeeded`.
- 443 `refused` (open, but nothing listens).
- 18555 `succeeded` if Q3 = 1, otherwise it times out.
- 1883 `succeeded` from the laptop only if Q1 = 2, otherwise it times out.
- Every other port **times out** (not "refused").
- Over IPv6, if the hub has a link-local address on the LAN interface, `nc -6 -zv -w3 <HUB_LINKLOCAL>%<laptop_iface> 8123` succeeds and the same command for 1880 times out.

**V5. Docker untouched, in both backends.** Compare every non-HUB rule in each saved view with the same view now (run as root, because the files are 0700):
```sh
sudo sh -c 'd=/root/hub-fw; ts=$(ls $d/backup | sed -n "s/\.nft\.v4\$//p" | tail -1); for v in nft.v4:iptables-save nft.v6:ip6tables-save legacy.v4:iptables-legacy-save legacy.v6:ip6tables-legacy-save; do f=${v%%:*}; c=${v#*:}; [ -e "$d/backup/$ts.$f" ] || continue; grep "^-A" "$d/backup/$ts.$f" | grep -v HUB-INPUT | sort > $d/a; $c | grep "^-A" | grep -v HUB-INPUT | sort > $d/b; if cmp -s $d/a $d/b; then echo "$f SAME"; else echo "$f DIFF:"; diff $d/a $d/b; fi; done; rm -f $d/a $d/b'
```
Expected: `SAME` for every view. A difference means Docker changed its rules in the meantime (a container restarted). Read the diff: only `DOCKER*` lines may differ, and `INPUT` and `FORWARD` must not.

**V6. After reboot, before confirm:**
```sh
sudo sh /root/hub-fw/hub-fw.sh status
```
Expected: the V2 picture, and `hub-fw-revert.timer` listed while `armed` exists.

**V7. Anonymous clients are refused (end-to-end, mandatory after every broker change, R4).** In S1, start a logged-in subscriber:
```sh
sudo nanomq.cli sub -h 127.0.0.1 -p 1883 -u <MQTT_USER_PROBE> -P <MQTT_PASSWORD_PROBE> -t probe/x
```
In S2, publish anonymously, then with the probe login:
```sh
sudo nanomq.cli pub -h 127.0.0.1 -p 1883 -t probe/x -m anon-should-not-arrive
sudo nanomq.cli pub -h 127.0.0.1 -p 1883 -u <MQTT_USER_PROBE> -P <MQTT_PASSWORD_PROBE> -t probe/x -m probe-should-arrive
```
**Pass only if** S1 shows `probe-should-arrive` and **never** `anon-should-not-arrive`. If a refused `pub` keeps retrying instead of exiting, stop it with Ctrl-C after about 5 s. The anonymous publish's exact error text and retry behaviour are [UNVERIFIED]. The pass criterion relies only on whether the message arrives. After B6 (probe removed), V7 is rerun with the HA login in place of the probe on a `homeassistant/w18-test` topic.

**V8. Wrong password and ACL.** With S1's subscriber still running:
```sh
sudo nanomq.cli pub -h 127.0.0.1 -p 1883 -u <MQTT_USER_PROBE> -P wrong -t probe/x -m wrongpw-should-not-arrive
sudo nanomq.cli sub -h 127.0.0.1 -p 1883 -u <MQTT_USER_PROBE> -P <MQTT_PASSWORD_PROBE> -t 'frigate/#'   # stop with Ctrl-C after a few seconds
sudo snap logs nanomq -n 20 | grep -i 'acl deny'
```
Expected: S1 never shows `wrongpw-should-not-arrive`, and the log shows `acl deny` for the `frigate/#` subscription. The probe password appears in `ps` and in shell history, so it is throwaway: B6 removes the account.

**V9. Listener and file mode** (repeat after the next nanomq refresh):
```sh
ss -ltn | grep -E ':(1883|8083)\b'
stat -c '%a %U' /var/snap/nanomq/current/nanomq_pwd.conf
```
Expected: only `127.0.0.1:1883` (or `0.0.0.0:1883` if Q1 = 2), no 8083, and `600 root`.

**V10. People and panels unaffected.**
- A phone on Wi-Fi opens HA.
- The kiosk shows HA and stays logged in.
- HA over the tunnel address works.
- HA's Z-Wave and node-red/zwave panels work.
- Nothing unexpected in the drop log:
```sh
sudo journalctl -k --since -15min | grep HUB-DROP | head
```
Any steady `HUB-DROP` from a LAN device to a port is a candidate hole: check it with its owner.

**V12. Multicast discovery survives IGMP snooping** (at least 10 min after apply, so past the ~260 s snooping timeout). From the laptop, if `avahi-browse` is installed:
```sh
avahi-browse -rt _home-assistant._tcp
```
Expected: the hub's HA instance is listed, as it was before apply. HA › Settings › Devices & services also still shows new "Discovered" devices when one is added. This is reasoned, not tested (§15).

**V11. Frigate** (once W-15 runs on the hub): W-15 F4, where `frigate/available` reads `online` in HA's MQTT listener. Toggle one Frigate switch in HA and check there is no `acl deny` in `sudo snap logs nanomq -n 20`.

---

## 10. Order of operations across W-18, W-16 and W-15

1. **W-18 P1–P4 + inventory (24 h)**: read-only, now.
2. **W-18 B (broker logins)**: safe now, because no client uses the broker (H5). Create the Frigate and HA accounts before any client connects.
3. **W-18 A (firewall)**: before Frigate moves to the hub. Frigate's future ports then start closed to the LAN (§6 last row).
4. **W-15 on the hub** (after W-7, the arm64 port): `mqtt.host: 127.0.0.1` with `<MQTT_USER_FRIGATE>`. HA reaches Frigate at `https://127.0.0.1:8971` and RTSP at `127.0.0.1:8554`. Both are loopback, so no LAN hole is needed. This makes W-16's `rtsp.access=loopback` outcome viable on the hub without breaking HA live view (W-15 R6). That choice belongs to W-16; this spec only notes it.
5. **Interim (only if Q1 = 2):** the laptop test bench uses the hub broker. 1883 stays bound to `0.0.0.0`, and the firewall opens it to `<FRIGATE_HOST>` only (`TCP_HOST4='1883/<FRIGATE_HOST>'`). W-15's P7 (`nc -zv <BROKER_HOST> 1883` from the laptop) must succeed. In this interim, HA on the hub reaches the laptop Frigate outbound (8971, 8554), and our INPUT rules do not affect that.
6. **W-16** is independent of W-18: it closes anonymous RTSP on whichever host runs Frigate.

---

## 11. Frigate laptop side (optional, low priority, Joachim's go only)

Only relevant while the laptop runs Frigate and the hub's HA talks to it. First check what is there:
```sh
command -v ufw && sudo ufw status verbose
```
Either way, add the allow rules first:
```sh
sudo ufw allow from <HUB_HOST> to any port 8971 proto tcp   # HA -> Frigate UI/API
sudo ufw allow from <HUB_HOST> to any port 8554 proto tcp   # HA -> RTSP restream (W-15 R6)
sudo ufw allow from <LAN_CIDR> to any port 8971 proto tcp   # only if he opens Frigate from his phone
sudo ufw allow 22/tcp                                       # only if he SSHes into the laptop
```
- **If it was `Status: inactive`:** then `sudo ufw default deny incoming && sudo ufw enable`. Run `ufw enable` at the laptop's own keyboard, because it asks a yes/no question.
- **If it was `Status: active`:** do not change the defaults. Review the existing rules first.

Rollback: `sudo ufw disable` (or `sudo ufw delete allow …` for the added rules). Caveat [UNVERIFIED]: UFW's default `DEFAULT_FORWARD_POLICY="DROP"` can interfere with the libvirt/LXD test VMs (m8-gate). Run the VM gate's network smoke after enabling, or keep forwarding as it is.

---

## 12. Risks

- **R1. Lock-out.** Mitigated by D8: arm before build, confirm from a new session, persist only after confirm, and an armed reboot rehearsal. Residual: after F8, a later rule edit applied with `on` (no timer) or a broken edit followed by a reboot. **What happens on a reboot with wrong rules:** with `armed` present, the revert runs 5 min after boot. Without it, the hub stays filtered. SSH (22, any source) is still open, because no setting removes it. If even SSH fails, recovery needs the disk: remove `/writable/system-data/etc/systemd/system/multi-user.target.wants/hub-firewall.service` from another machine. **That fails if the data partition is encrypted and the recovery key is unknown** *(builder check)*. P0 checks for encryption and keeps the key. Console login on Core needs a local password user [UNVERIFIED whether the hub has one; P0 asks].
- **R2. Spoofing on the same LAN** (§6 note). Source rules are not authentication.
- **R3. Docker paths.** Bridge-published LAN ports bypass INPUT (D7, P1d). Traffic from the hub's own Docker bridges is accepted (D5), so a compromised container can reach host ports, which is the same as today. If the HA project moves HA onto the bridge (its "model B"), 8123 becomes Docker-published and bypasses INPUT, and the loopback broker becomes unreachable from HA. That is a change the HA project must announce (P2).
- **R4. NanoMQ fail-open** when the password list is empty or does not load (§3.5). V7 after every broker change.
- **R5. Plaintext passwords** in `nanomq_pwd.conf` and in `snap save` snapshots. Root only after D12.
- **R6. IPv6 prefix unknown** (P1e). A missing `<LAN6_CIDR>` means IPv6 clients fall back to IPv4.
- **R7. Discovery** breaks silently if Q2 = close.
- **R8. Broker restarts** drop sessions, and probably retained messages (§3.5).
- **R9. Core base changes.** If a future base changes the writable paths, the unit or the script could vanish. V2 after any `core26` refresh that changes the major version.
- **R10. Sampling misses short-lived connections.** That is why the owner question (P2) and the counting fallback (§4 option ii) exist.
- **R11. Unknown owners** of 3000, 18555 and the two UDP ports until P1a.
- **R12. Mixed iptables backends** (H2, §3.2). Rules in either backend are evaluated, and an ACCEPT in one does not override a DROP in the other. `status` shows only the front-end (nf_tables) view, so P1c and V5 read both. Never `iptables-restore` a saved table, in either backend.

## 13. Out of scope

MQTT TLS (8883): it would need `listeners.ssl` plus certs in `/var/snap/nanomq/current/certs` and the CA in each client. Egress filtering. `DOCKER-USER` rules (D7 follow-up). Router or AP-level isolation. The kiosk's auto-login (HA project). Any change to another project's snap. W-16's and W-15's own decisions. NanoMQ's REST API (stays off).

## 14. Questions for Joachim (pick one each; recommended first)

- **Q1. Broker on the LAN?** 1 = loopback only: everything that uses it runs on the hub, and the laptop test bench does not use the hub broker (recommended). 2 = also reachable from the laptop test bench only, until Frigate moves to the hub.
- **Q2. Device discovery (mDNS/SSDP) from the LAN?** 1 = keep it open, so HA keeps auto-discovering devices and the app can find HA (recommended). 2 = close it.
- **Q3. HA camera live view (port 18555) on phones at home?** 1 = open to the home LAN once cameras are in HA (recommended). 2 = closed.
- **Q4. 24-hour connection check before closing anything?** 1 = yes, the orchestrator samples over the existing SSH link, read-only (recommended). 2 = skip it and rely on the owner projects' answers.

## 15. What I did not verify

- Nothing on the hub. All hub facts are the orchestrator's (labelled). Owner processes, active iptables rules, the IPv6 prefix, the include paths and the binary paths are all left to P1/P4.
- NanoMQ's CLI output text on a refused connect (V7). Retained-message loss on restart.
- HA behaviour with 5353/1900/18555 closed (reasoned, not tested). The node-red and zwave-js-ui MQTT prefixes.
- The snapd version on the hub (the `cp -av` behaviour was read on snapd master).
- That systemd-run works from an early-boot `DefaultDependencies=no` unit on Core 26 (standard systemd, not tested here). F7 is the test.
- Which backend holds Docker's chains on the hub (P1c records it).
- The IGMP-snooping failure mode without the IGMP accept, and that the accept prevents it: reasoned, not tested (V12).

**Builder check** (a fresh subagent cold-read this spec, ran `sh -n`/shellcheck and exercised §7.2 against stubbed `iptables`/`systemctl`/`systemd-run`): it raised 23 points, and **all 23 were folded in**, each as my own call; none needed Joachim. The safety-relevant ones:
- an early-boot deadlock: `systemd-run` waiting on `sysinit.target` from a `Before=network-pre.target` unit, fixed with `--no-block`, `DefaultDependencies=no`, build-then-arm at boot and `TimeoutStartSec`;
- `confirm` "succeeding" after the revert had already fired (guards added);
- a multiplexed SSH connection faking the "new session" proof (fresh-connection command);
- V7 not able to tell a refused client from a connected one (now end-to-end: whether the message arrives);
- markdown `\|` escapes breaking commands copied from table cells (every command now in a code block);
- the sampler reading a dead SSH master as "no peers" (heartbeat lines + validity check);
- P1d passing falsely on a missing chain or failing falsely on loopback publishes;
- the FDE recovery-key caveat (P0).

The others: probe account creation (B1/B2), the mode recheck after re-edits (B2/B6), the default-interface CIDR (P1f), the full V4 port list plus IPv6, F7/V6 order, HA's extra Frigate topics, the drop LOG, multi-CIDR ICMP, the 600 s window with checks before confirm, `cat`-over-SSH instead of `scp`/paste, the `self` class in the sampler, `127.0.0.1` not `localhost`, and the split §11 UFW block. §14's questions did not change.

**Spec review** (orchestrator, approve_with_changes at `088b34c`). Two required changes, both folded:
1. **Backend:** the hub's front end is nf_tables, not legacy, and both kernel backends are loaded. H2, §3.2, P1b, P1c, P1d, V1, V5, the `apply` backups and R12 were rewritten to be backend-independent, with dual-view checks and the mixed-backend note. The module and extension availability is recorded as verified (H2).
2. **IGMP:** IPv4 IGMP is now accepted in `build()` (D5), and V12 checks multicast discovery after the snooping timeout.
