# W-18 Design Spec: lock down the hub (host firewall + logins on its MQTT broker)

**Date:** 2026-11-13 · **Branch:** `spec/hub-broker-lockdown` (from `origin/main` at `a39bfb0`)
**Status:** draft for the maintainer's review, **revision 2** (firewall half rebuilt on the Canonical `ufw` snap that the maintainer installed on the hub, §3.7; the own-script design stays as the documented fallback). Revision 2 was approved by the maintainer on 2026-11-19. **Amendment 1** and **Amendment 2** follow. Nothing in the runbook is applied to the hub without the maintainer's direct go.

**Amendment 1 (2026-11-19).** *Reason:* a new fact from the orchestrator's read-only health check on 19 Nov (H16):
- the hub restarted uncleanly five times in six days;
- its kernel logged `Undervoltage detected` (17 Nov 17:12 UTC, 18 Nov 19:50 UTC);
- after the 18 Nov event, its disk stopped taking writes for about 2 h 40 min.

The approved design assumed clean reboots and a disk that takes writes. A power cut while a ufw rule is being written, or a marker write that silently fails, could lock out SSH with no revert armed (§3.7 (5)). The amendment changes four things, all in this file:
- **D2 amended:** the SSH allow also lives in ufw's `before.rules`/`before6.rules`, written atomically by the guard;
- **new D18:** a boot shield closes the boot window (R15 closed), and a boot check after `ufw.srv` lifts it or keeps the hub SSH-only;
- **D8 and §7.6 corrected:** durable, checked state writes, and a fresh connection enforced by `confirm` itself, with the persisted files checked first;
- **§7.2 corrected:** `apply` prints its refusal message.

The runbook steps that use these (P1i, U1–U4, U6, V6, RB-U, F1) and the risks (R1, R15, new R19) follow. Every amended passage is marked *(Amendment 1)*. The plan that implements this is `docs/superpowers/plans/2026-11-19-hub-lockdown.md`.

**Amendment 1, fix wave 1 (2026-11-19).** An independent review of Amendment 1 approved it with changes (S1–S11, N1–N9; no blocker, no lock-out path on the main runbook path). The changes that touch this spec are marked *(fix wave 1, Sn)*:
- **S1:** `boot` arms the revert timer before it rewrites the marker. A disk that takes no writes at boot must not stop the revert; this was a regression from Amendment 1.
- **S2:** `lift` reports a jump it could not remove, and `bootcheck` says so.
- **S3:** `revert` opens the legacy policies before it calls ufw, and every ufw call is `timeout -k`.
- **S4:** `enable` writes the D2 SSH allow itself.
- **S5:** `confirm` wants a connection opened after the change and after the last edit of the firewall files.
- **S6:** `bootcheck` retries the load once, and never persists the disable.
- **S7:** the persisted check covers `default/ufw`.
- **N6:** an existing shield jump counts only with a whole chain.
- **N7, N9:** two notes, in §3.7 (5) and D2.

§7.6, §7.8 and §7.2 now carry the exact code the plan's offline suites run against: 153, 65 and 138 checks respectively, and 25, 6 and 3 mutants, all killed (fix wave 2 corrected this pairing).

**Amendment 1, fix wave 2 (2026-11-19).** A scoped re-review of fix wave 1 approved it with one should-fix and three nits.
- **R1:** `bootcheck`'s retry (`ufw --force enable`, S6) ran **before** the policies were opened. In D18 rows 3 and 4, ufw has committed legacy `INPUT DROP` without an SSH allow. The snap's ufw takes a lock file under `$SNAP_DATA`, so the retry touches the disk, and on a hung disk (H16) it could hang past `TimeoutStartSec=300s` with SSH still dropped for that boot. The check now opens legacy `INPUT`/`OUTPUT` first (`open_input`), then retries. A full load sets ufw's policies back last, so a successful retry still ends with the default drop.
- **Nits:** `confirm`'s refusal text now names `default/ufw` (S7); the counts above are paired with the right sections; the plan's X1 test confirms from a connection opened after the simulated reboot.

§7.6 now runs against 157 checks and 26 mutants.

**Amendment 2 (2026-12-07).** *Reason:* it records the controller's ruling on TCP 8971, the Frigate UI (W-18 Q3, final), and reconciles a drift on the hub. On 22 Nov two IPv4 ufw allows for 8971 were added on the maintainer's instruction, one from `<LAN_CIDR_1>` and one from `<LAN_CIDR_2>`. The spec's rule picture did not have them: it planned 8971 as section G of §7.5, "only once Frigate runs on the hub", with an IPv6 link-local line. The amendment adds **D19** and aligns every passage that carried the old plan: §3.4, D5, D6, D14, the holes table (§6), §7.2 (the fallback's `TCP_LAN4`), §7.5 G, P1f, §8.3, §8.4 F1, V4, §10, R18 and §15. Every amended passage is marked *(Amendment 2)*. The code already carries the ruling (the build's fix for Q3); §7.2 is byte-identical to `tests/hub/lockdown/hub-fw.sh` again, and the fallback suite now checks that (F8). The plan document is not changed.

**Classification: bounded.** This is an operator change on one device: `ufw` rules and two `ufw` defaults in the already installed `ufw` snap, one small root-owned guard script with one boot-guard unit (the lock-out safety net), and edits to three NanoMQ config files. There is no snap code, no build and no new daemon in any of our snaps, and none of the other projects' snaps changes. It is not a spike, because every mechanism used is standard, documented ufw/iptables/systemd/NanoMQ behaviour, cited below, and the ufw snap's own code was read at the hub's revision. It is not architectural, because nothing in how the hub's services are put together changes. What stays open is policy (the holes list, §6) and the runtime checks (§8).

**Scope.** (A) a host firewall on the hub: default drop inbound, with a short list of holes, which survives reboots and snap refreshes and can never lock out SSH. (B) logins and per-application ACLs on the hub's NanoMQ broker. (C) an inventory of what actually talks to the hub before anything is closed. (D) the operator runbook with a rollback for every step. An optional laptop-side UFW section is included (§11).

**Placeholders** (the repo is public, so no real addresses, names or secrets appear anywhere): `<HUB_HOST>` (the hub as the LAN reaches it), `<FRIGATE_HOST>` (the laptop test bench running the Frigate snap), `<LAN_CIDR_1>` (the hub's own IPv4 network), `<LAN_CIDR_2>` (the routed home network the laptop and phones use on Wi-Fi; `<LAN_CIDR_3>`… if P1f finds more). *Revision 2:* the home LAN is **not one network** (H14). Wherever the text says `<LAN_CIDR>`, it means **each** of `<LAN_CIDR_1>`, `<LAN_CIDR_2>`, …, one rule per network. `<LAN6_CIDR>` (the LAN's IPv6 prefix, only if it has one), `<HUB_SSH>` (the maintainer's SSH target for the hub), `<MQTT_USER_FRIGATE>`, `<MQTT_USER_HA>`, `<MQTT_USER_NODERED>`, `<MQTT_USER_ZWAVE>`, `<MQTT_USER_PROBE>`, and the matching `<…_PASSWORD>` names. A password is only ever typed at the hub by the maintainer.

**Evidence tags.** **[VERIFIED: how]** means checked in this session or in the orchestrator's read-only hub session, and says which. **[RESEARCHED: source + version]** means read in upstream source or docs at the stated version. **[UNVERIFIED]** means not checked, with the reason. I had no access to the hub. Every hub fact below comes from the W-18 card or from the orchestrator's messages, and each one is labelled that way.

---

## 1. Goal and exit

**Goal.** The maintainer's steer, in their words: close the ports, keep HTTPS (443) and SSH, "everything else is installed locally on that device". The device serves only what it must to the LAN. Every MQTT client must log in, and each one is limited to its own topics.

**Target state** (orchestrator correction, 2026-11-13 ~01:46). Frigate will run **on the hub**, next to Home Assistant (HA, host networking) and NanoMQ. So Frigate↔broker and HA↔Frigate traffic are both loopback. The hub is aarch64, and the Frigate snap is amd64-only until the arm64 port (W-7). Until then the laptop remains a test bench. [VERIFIED by the orchestrator: no Frigate snap on the hub today; the snap is amd64-only.]

**Exit.**
1. From another LAN machine, only the ports the holes table keeps open (§6) answer. Everything else times out. (V4)
2. SSH survives: a new SSH session works after apply and after a reboot. (V3, V6)
3. Docker's iptables chains are unchanged by the apply, and the forward policy is what it was. (V5)
4. The broker refuses anonymous clients and wrong passwords, and a client cannot subscribe outside its ACL. (V7–V9)
5. The phones, the wall kiosk and the Cloudflare tunnel still reach HA. (V10)

---

## 2. Facts about the hub (from the W-18 card and the orchestrator; I did not check any of them myself)

| # | Fact | Tag |
|---|---|---|
| H1 | Ubuntu Core. Snaps: home-assistant (HA in a Docker container, via the docker snap), nanomq 0.23.1 (candidate), node-red, zwave-js-ui, charmed-cloudflared, ubuntu-frame + wpe-webkit (kiosk), go-core, docker | [VERIFIED by orchestrator, read-only, 2026-11-13 ~01:40] |
| H2 | No UFW from apt (Core has no apt); *revision 2: the ufw **snap** is now installed, H11*. An empty `/etc/ufw` exists. **`iptables -V` and `ip6tables -V` print `v1.8.11 (nf_tables)`**: `/usr/sbin/iptables` is `iptables-nft`. The legacy binaries (`iptables-legacy*`, `xtables-legacy-multi`) also exist. The kernel has **both** `nf_tables`/`nft_compat` and `ip_tables`/`iptable_filter`/`ip6table_filter` loaded. There is no `nft` binary. The modules `xt_LOG`, `xt_limit`, `nft_log`, `nft_limit`, `xt_conntrack`, `xt_multiport` and the matching `libxt_*` extension files exist, so the LOG, limit and conntrack rules in §7.2 will build. **Which backend holds Docker's chains, and whether any rules are active now, is unknown** (reading them needs root; P1c). *(Corrected in review: the brief first said "legacy".)* | [VERIFIED by orchestrator, read-only, 2026-11-13 ~02:05] / rules and Docker's backend [UNVERIFIED; orchestrator's guess: the docker snap's own iptables is legacy] |
| H3 | TCP listeners on all interfaces: 22 (also IPv6), 1880, 1883, 3000, 8083, 8091, 8123 (also IPv6), 18555. Loopback only: 18554, 39000, DNS stub. **Nothing on 443.** UDP: 1900, 5353 and two unidentified high ports | [VERIFIED by orchestrator, `ss` without `-p`, so no owners] |
| H4 | NanoMQ config `/var/snap/nanomq/current/nanomq.conf`: `allow_anonymous = true`, `no_match = allow`, password and ACL includes commented out, no TLS. Both include files are NanoMQ's stock examples and neither is referenced. The data dir is world-readable (files 0644) | [VERIFIED by orchestrator] |
| H5 | No client connected to the broker at one snapshot (01:36). The HA team knows of no MQTT client on the hub broker (nanomq was installed in Sept 2026). The NanoMQ REST API (8081) is not listening | [VERIFIED by orchestrator] / HA team's records [UNVERIFIED] |
| H6 | HA runs with `--network=host`. The Cloudflare tunnel reaches it on loopback. 8091 and 1880 are shown in HA's sidebar by `hass_ingress`, which proxies them server-side over 127.0.0.1 | [HA team's records, relayed by the orchestrator: UNVERIFIED]. Host networking also matches the HA project's design doc (`home-assistant/docs/superpowers/specs/2026-07-09-addons-phase3-design.md`, decision 1) [VERIFIED: read] |
| H7 | cloudflared runs `--protocol http2`, metrics on 127.0.0.1:39000. It needs **outbound** TCP 7844 to Cloudflare, not inbound 443 | [VERIFIED by orchestrator, process args] |
| H8 | 18554 (loopback) and 18555 (all interfaces) belong to HA's built-in go2rtc | [RESEARCHED: home-assistant/core `dev`, `homeassistant/components/go2rtc/server.py:53,56`: `rtsp: listen: "127.0.0.1:18554"`, `webrtc: listen: ":18555/tcp"`]. That this is the owning process on the hub is [UNVERIFIED: needs `sudo ss -ltnp`] |
| H9 | 3000 is probably zwave-js-ui's Z-Wave JS websocket server, which HA's `zwave_js` integration uses | [UNVERIFIED: owner needs root] |
| H10 | The HA project may later run add-ons, possibly a Mosquitto broker, on a Docker bridge `ha-addons`. Ports are published to **127.0.0.1 by default**, and a LAN-wide publish (`0.0.0.0:1883:1883`) is an explicit opt-in | [VERIFIED: read `home-assistant/docs/superpowers/specs/2026-07-09-addons-phase3-design.md` decisions 1–2]. Not deployed today [orchestrator] |
| H11 | *(revision 2)* The maintainer installed the Canonical `ufw` snap on the hub (2026-11-13, 17:16 UTC): revision 658, version 0.36.2, from `latest/candidate`. Its `firewall-control` plug is connected. The service `ufw.srv` is enabled but inactive. At first, ufw itself was not enabled and had no rules. **Later the same evening, the maintainer enabled ufw** with allow rules only for the hub's own network `<LAN_CIDR_1>`: 8123/tcp, 5353/udp and 1900/udp (H14). The SSH user has passwordless sudo. Whether those rules include 22/tcp, and which routed default is in force, is not stated [UNVERIFIED; P1g reads both] | [VERIFIED by orchestrator, read-only, 2026-11-13] |
| H14 | *(revision 2)* **The home LAN is at least two IPv4 networks.** The hub is on one network (`<LAN_CIDR_1>`). The maintainer's laptop is on another (`<LAN_CIDR_2>`, Wi-Fi, routed via the router). With ufw on and rules for `<LAN_CIDR_1>` only, 8123 **timed out from the laptop** until a rule for its network was added. That also shows the router forwards between them **without NAT**: the hub sees the laptop's own address | [VERIFIED by orchestrator, 2026-11-13]. "No NAT" is my inference from the timeout [UNVERIFIED directly] |
| H15 | *(revision 2, spec review)* **Hub state at ~18:35 CET on 2026-11-13.**
- **ufw is active** with the maintainer's own rules: `22/tcp` and `443` (IPv4 and IPv6), and from the hub's network (`<LAN_CIDR_1>`, IPv4) `5353/udp`, `1900/udp` and `8123/tcp`.
- **Defaults:** `deny (incoming)`, `deny (routed)`. The legacy `FORWARD` policy is `DROP`. `:DOCKER` chains: **7 in nf_tables, 0 in legacy**, so **D16 case A**: the right setting is `ufw default allow routed`, not yet applied.
- **Only the `homeassistant` container runs** (host network), so the forward `DROP` has no victim today. It would hit the first bridge container (W-1 tests, add-ons).
- **No 8123 rule yet for `<LAN_CIDR_2>`:** 26 `[UFW BLOCK]` lines in 10 minutes.
- **No IGMP rule.**
- The snap's `meta/snap.yaml` has no `base:`. The config has `ENABLED=yes`, `DEFAULT_FORWARD_POLICY="DROP"` and `MANAGE_BUILTINS=no`. `ufw.srv` is `Type=oneshot`, `After=network.target`.
- The maintainer applies commands themselves; agents never run anything on the hub. | [VERIFIED by orchestrator, read-only, 2026-11-13 ~18:35 CET; matches §3.7 and H12] |
| H12 | *(revision 2)* What rev 658 contains. Its `snap.yaml` declares **no `base`**, so it runs on `core` (Ubuntu 16.04). It bundles its own **iptables 1.6.0** (`sbin/iptables` → `xtables-multi`, manifest `iptables=1.6.0-2ubuntu3`), which only speaks the **legacy** `ip_tables` backend. Its wrappers put `$SNAP/sbin` first on `PATH`, and `ufw-init-functions` sets `PATH=/sbin:/bin:/usr/sbin:/usr/bin`, which inside the snap is also the 16.04 base. **So ufw's rules land in the legacy tables, not in the nf_tables view that the hub's `iptables` command shows (H2).** On arm64, `latest/stable` and `latest/candidate` are both rev 658. `latest/edge` is rev 735, 0.37+git, built on `core20` | [VERIFIED: downloaded rev 658 with `UBUNTU_STORE_ARCH=arm64 snap download ufw --channel=latest/candidate` (assertion says `snap-revision: 658`), unpacked it with `unsquashfs` and read `meta/snap.yaml`, `snap/snapcraft.yaml`, `snap/manifest.yaml`, the wrappers, `bin/srv`, `lib/ufw/ufw-init*`, the shipped `etc/` and the Python package; channel map from the store API, `architecture=arm64`, 2026-11-13]. That the hub's file is byte-identical is [UNVERIFIED: same revision number and architecture] |
| H13 | *(revision 2)* Owner answers. The HA orchestrator says: **8123 stays open to the LAN**; **8091, 1880 and 3000 need only loopback**; **18555 and 18554 are HA's go2rtc**. NanoMQ: **no client on 1883/8083** across a 9-hour overnight sample. The orchestrator's sampler saw **one always-on remote client on 8123** (the wall kiosk or similar). Frigate will sit on the hub, so its `:5000` stays loopback-only | [relayed by the orchestrator, 2026-11-13: HA orchestrator's answer and the orchestrator's own §7.1 sample; I did not see the raw samples] |
| H16 | *(Amendment 1)* **The hub's power is unstable.** It restarted uncleanly five times in six days. The kernel logged `Undervoltage detected` on 17 Nov at 17:12 UTC and on 18 Nov at 19:50 UTC. After the 18 Nov event, its disk stopped taking writes for about 2 h 40 min. So any change window can contain a power cut or a write failure | [VERIFIED by the orchestrator, read-only health check, 2026-11-19, relayed in the plan brief; I did not see the raw log] |

**Owners.** Other projects own these services. The runbook therefore makes asking each owner a step before anything of theirs is closed (P2). §6 names the owner of each port.

---

## 3. Research answers

### 3.1 Which firewall mechanism on Ubuntu Core

- **What persists on Core 26.** `/etc/systemd`, `/root`, `/var/snap` and `/etc/sysctl.d` are persistent writable paths. `/etc/iptables`, `/usr/local` and `/usr/sbin` are not, because they sit on the read-only base. [RESEARCHED: canonical/core-base `main` (name `core26`), `static/usr/lib/tmpfiles.d/core-writable.conf`: `C /writable/system-data/etc/systemd`, `C /writable/system-data/root`; core24's `static/etc/system-image/writable-paths` lists the same paths as `persistent`.] The base ships the iptables binaries (`snapcraft.yaml` slice `iptables_bins`) [RESEARCHED: same repo]. On the hub the front end is `/usr/sbin/iptables` → `iptables-nft` (H2) [VERIFIED by orchestrator]. Whether `iptables-save`/`ip6tables-save` and the `-legacy-save` variants are all on PATH is [UNVERIFIED]; P1b checks.
- **So a plain systemd unit in `/etc/systemd/system/` plus a script in `/root/hub-fw/` survives reboots.** Snap refreshes do not touch either path. A base (`core26`) refresh replaces only the read-only image [RESEARCHED: same files; the writable data lives in `/writable/system-data`].
- **Own snap with `firewall-control`.** The interface is `deny-auto-connection: true` [RESEARCHED: canonical/snapd master `interfaces/builtin/firewall_control.go:24-30`]. Outside the store, that means installing with `--dangerous` (no refreshes, no signature) or uploading a private snap, then `snap connect` by hand. It adds a package, a build and a store identity, only to run the same iptables commands. Rejected (§4).
- **Gadget or cloud-init.** The gadget would mean rebuilding the device image. cloud-init on Core runs at first boot, and whether it is even enabled on this hub is [UNVERIFIED]. Rejected.
- **iptables-persistent / netfilter-persistent** are Debian packages, and Core has no apt. Their unit's ordering pattern (`DefaultDependencies=no`, `Before=network-pre.target`) is the model for the fallback unit [RESEARCHED: Debian `netfilter-persistent.service`].
- **The Canonical `ufw` snap** *(revision 2)*. The maintainer has installed it (H11), and it is now the preferred mechanism (D2). §3.7 answers how it persists, which backend it uses and how it sits next to Docker. The own-script design (§7.2, §7.3, §8.4) stays as the fallback.

### 3.2 Coexistence with Docker and snapd

- Docker creates `DOCKER-USER`, `DOCKER-FORWARD`, `DOCKER`, `DOCKER-BRIDGE`, `DOCKER-INTERNAL`, `DOCKER-CT` and `DOCKER-INGRESS` in `filter`, and `DOCKER` in `nat`. It also adds a drop rule in `raw PREROUTING` for routed access to container addresses. Docker adds **no rules for host networking** [RESEARCHED: docs.docker.com/engine/network/firewall-iptables and /packet-filtering-firewalls, fetched 2026-11-13]. Neither page mentions Docker writing to `INPUT`.
- **Published ports bypass `INPUT`.** Published container traffic is DNAT'ed in `nat PREROUTING` and goes through `FORWARD`, "before it reaches the INPUT and OUTPUT chains" [RESEARCHED: same]. The place to filter it is `DOCKER-USER`, matching on `--ctorigdstport` [RESEARCHED: same].
- **Consequence for this hub.** HA uses host networking (H6), so 8123 and 18555 traffic **does** pass through `INPUT` and our chain filters it. A bridge-published LAN port would not be filtered. P1 lists `nat DOCKER` DNAT rules to show whether one exists today. HA project add-ons are loopback-published by default (H10), and those are unreachable from the LAN anyway.
- **Design rule (D3).** With the ufw snap (preferred): ufw owns only its `ufw-*`/`ufw6-*` chains plus their jumps in the **legacy** `INPUT`/`OUTPUT`/`FORWARD`, and the legacy built-in policies. It never touches `nat`, `mangle` or `raw` (`MANAGE_BUILTINS=no`), and never any `DOCKER*` chain (§3.7). Fallback (own script): one chain per family (`HUB-INPUT`) and one jump at the top of `INPUT`; it never flushes `INPUT`, never changes a chain policy, and never touches any `DOCKER*` chain, `FORWARD`, `nat` or `raw`. Either way, restarting Docker cannot undo the rules, and turning the firewall off cannot break Docker.
- **snapd** adds no iptables rules of its own that I know of [UNVERIFIED: P1c's saves show the baseline].
- **Backend (corrected in review).** The hub's `iptables` front end is nf_tables, and the legacy `ip_tables` tables are loaded too (H2). Docker may write to either one; the docker snap may ship its own (legacy) iptables [UNVERIFIED].
  - **Fallback design: does not depend on the backend.** Its chain and jump live wherever the front end `iptables`/`ip6tables` puts them (nf_tables). Every command in §7.2, the revert timer included, uses only that front end. It never touches Docker's chains, so it does not matter which backend holds them.
  - **ufw design: always legacy** (H12), whatever the front end is. It does not touch Docker's chains either, but **its forward policy does interact with Docker** (§3.7, D16).
  - **Mixed backends: both are evaluated.** The nf_tables and legacy `INPUT` hooks each see every packet, and a DROP in either one drops it. An ACCEPT in one does **not** override a DROP in the other [RESEARCHED: netfilter hook semantics; both tables register on the same hook]. So our nf_tables DROP applies whatever a legacy INPUT says, and a legacy INPUT DROP rule (if one exists) would still drop traffic our chain accepts. P1c therefore lists `INPUT` rules in **both** views, and stops if there are any.
  - Conntrack is shared between them, so an `ESTABLISHED,RELATED` accept in either backend sees every connection.
  - P1c records both views, and V5 compares both views before and after.

### 3.3 IPv6

SSH and HA listen on IPv6 (H3). `ip6tables` gets the same chain. **ICMPv6 must be accepted** before any state-based drop, because blocking neighbour discovery breaks IPv6 on the link. Whether the LAN has a routed IPv6 prefix is [UNVERIFIED]. P1 checks `ip -6 addr show scope global`. Without one, LAN IPv6 means link-local `fe80::/10` only. If a phone tries 8123 over IPv6 and that is dropped, a dual-stack browser falls back to IPv4 [UNVERIFIED for HA's companion app].

### 3.4 Discovery traffic (mDNS 5353, SSDP 1900)

HA's zeroconf and SSDP discovery send multicast queries. The answers come back as multicast (mDNS, to 224.0.0.251:5353 / ff02::fb) or as unicast from the device's port 1900 (SSDP). Conntrack does not link those answers to the query, because the original destination was a multicast group. A default-drop chain therefore **silently breaks HA discovery** (new devices stop showing up as "Discovered") and HA's own mDNS announcement, which the companion app uses to find HA, unless 5353 and 1900 are allowed from the LAN. [UNVERIFIED: reasoning from conntrack semantics; not tested on this hub.] Q2 asks the maintainer to choose. The recommendation is to keep both open to the LAN.

*(Revision 2, H14.)* **Discovery is only needed for the hub's own network, `<LAN_CIDR_1>`.**
- mDNS (`224.0.0.251`, `ff02::fb`) is link-local multicast, which routers do not forward [RESEARCHED: RFC 6762 §11, with source-address check on received packets; RFC 5771, 224.0.0.0/24 not forwarded].
- SSDP's `239.255.255.250` crosses a router only if it does multicast routing, or if a relay or mDNS reflector runs there [RESEARCHED: UPnP Device Architecture 2.0 §1.1, multicast TTL default 2]. Whether this router does that is [UNVERIFIED]. Without it, nothing on `<LAN_CIDR_2>` discovers or is discovered by the hub, so the discovery rules go on `<LAN_CIDR_1>` only.
- The TCP holes (8123, 8971, 18555) are needed **from every network** people use. *(Amendment 2)* 8971 from the IPv4 home networks only (D19).

### 3.5 NanoMQ 0.23.1: logins and ACLs (read in upstream source)

Sources: nanomq/nanomq tag `0.23.1` (`etc/nanomq.conf`, `etc/nanomq_acl.conf`, `etc/nanomq_pwd.conf`, `nanomq/acl_handler.c`, `nanomq/pub_handler.c`, `nanomq/sub_handler.c`) and its NanoNNG submodule at `8bc759b` (`src/supplemental/nanolib/conf_ver2.c`, `acl_conf.c`, `src/sp/protocol/mqtt/mqtt_parser.c`). Snap packaging: the sibling `nanomq` snap repo (same organisation) (`snap/snapcraft.yaml`, `snap/hooks/install`, `post-refresh`, `src/bin/conf`).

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
- Frigate's account needs subscribe on `frigate/#` **only for its own prefix**: it reads the `…/set` and `…/ptz` commands that HA publishes there. Nothing outside `frigate/` [W-15 rev 2 at `ec6b271`, relayed by the orchestrator].
- HA's Frigate integration subscribes `frigate/#` and publishes on `frigate/+/+/set` (switches, numbers, camera on/off) (W-15 P3 notes). *(Revision 2)* At v5.15.6 it also publishes **`frigate/profile/set`** (`select.py:62`) and **`frigate/<cam>/ptz`** (`camera.py:469`) [W-15 rev 2 at `ec6b271`: a grep of `async_publish`, relayed by the orchestrator; I did not re-read the integration]. HA's own MQTT integration uses the discovery prefix `homeassistant/#`, including `homeassistant/status` for birth and will [RESEARCHED: HA MQTT docs, default discovery prefix]. Any other HA MQTT topics are [UNVERIFIED: none known, H5].
- In the target state, Frigate's `mqtt.host` is `127.0.0.1` (W-15 F2 with `<BROKER_HOST>` = `127.0.0.1`).

### 3.7 The ufw snap, rev 658 (revision 2)

Everything here was read in the downloaded rev 658 (H12) [VERIFIED: read, file named], unless it is tagged otherwise. I did not run the snap's code: a dry run on the laptop was refused by the session's permission check, so the command syntax in §7.5 is checked against ufw's parser source, not executed.

**(1) Persistence.**
- **Where the config lives.** In `$SNAP_DATA/etc` = `/var/snap/ufw/current/etc/`, not `/etc/ufw`. That covers `default/ufw` (the policies), `ufw/ufw.conf` (`ENABLED`, `LOGLEVEL`), `ufw/user.rules` and `ufw/user6.rules` (the rules added by `ufw allow`), the before/after rules and `ufw/sysctl.conf`. The CLI wrapper runs ufw with `--rootdir=$SNAP --datadir=$SNAP_DATA` (`bin/cli`). On first run, `bin/srv` copies `$SNAP/etc` into `$SNAP_DATA` and sets `chmod 640` on the rules files.
- **What `ufw.srv` is.** A `oneshot` daemon with no stop command. snapd therefore writes a unit with `Type=oneshot` and **no** `RemainAfterExit`, ordered `After=snap-ufw-<rev>.mount network.target snapd.apparmor.service` with `Wants=network.target` [RESEARCHED: canonical/snapd master `wrappers/internal/service_unit_gen.go` (template lines 135–191; `remain` set only with a stop command, 245–252; `After` assembly, 330–360) and `systemd/systemd.go:550`, `PrerequisiteTarget = "network.target"`]. "Enabled but inactive" (H11) is therefore its normal state after it has run.
- **At boot.** `bin/srv` runs `ufw-init start`, which loads the rules **only if `ENABLED=yes`** in `ufw.conf`, and otherwise prints `Skip starting firewall: ufw (not enabled)` (`lib/ufw/ufw-init-functions`, `ufw_start`). `ufw enable` writes `ENABLED=yes` and starts the firewall; `ufw disable` writes `ENABLED=no` and stops it (`ufw/frontend.py`, `set_enabled`). **So `ufw enable` is persistent the moment it runs**, unlike the fallback, which persists only after confirm. D8 compensates with a boot guard.
- **Boot timing.** Because the unit is ordered after `network.target`, ufw alone would leave the hub unfiltered for a few seconds after the network comes up at each boot. The fallback unit closes that window (`Before=network-pre.target`). *(Amendment 1)* With ufw, the boot shield (D18) closes it: SSH only, until the boot check has seen ufw load. R15.
- **Snap refresh of ufw.** snapd copies `$SNAP_DATA` into the new revision (mechanism in §3.5), so rules, policies and `ENABLED` carry over. The service has no stop command, so stopping it for the refresh removes nothing from the kernel. On the new revision's first run, `bin/srv` merges shipped-file changes only into files the admin has not edited, then **skips start/reload on upgrade** (its comment: "we don't want to tear down the firewall"). The rules loaded in the kernel stay as they are, and the next boot loads them from the carried-over files.
- **Refresh of `core`, snapd or the kernel.** Nothing in ufw reacts to it, and the loaded rules stay until the next reboot, when `ufw.srv` loads them again. A **kernel without the legacy `ip_tables`** would make that load fail, leaving the hub unfiltered (fail-open). R13, V13.
- **`snap remove ufw`.** The snap has no hooks at all (`meta/` holds only `snap.yaml` and `gui`), so its loaded rules stay in the kernel until reboot. RB-U therefore runs `ufw disable` first.

**(2) Backend, Docker and IPv6.**
- **Legacy, always** (H12). On the hub, `sudo iptables -S` (the nf_tables front end) **will not show ufw's rules**. Use `sudo ufw status verbose`, `sudo ufw show raw` or `sudo iptables-legacy -S`. Both backends are evaluated (§3.2), so ufw's legacy `INPUT` drop applies to every inbound packet, whatever the nf_tables side says.
- **What `ufw-init start` touches.** Only the `filter` table:
  - it creates its own chains and **appends** their jumps to the end of the legacy `INPUT`, `OUTPUT` and `FORWARD` (`iptables-restore -n`, no flush);
  - it loads `before*.rules`, `after*.rules` and `user*.rules` into its own chains;
  - it sets the legacy built-in **policies last**, from `default/ufw` (its comment cites LP: 1946804, "so not to break network rootfs w/ INPUT DROP during ufw init").
  
  With the shipped `MANAGE_BUILTINS=no`, it never flushes a built-in chain and never touches `nat`, `mangle` or `raw`. **`ufw disable`** runs `ufw-init force-stop` (`backend_iptables.py`, `stop_firewall`). That flushes and deletes only ufw's own chains (the empty primary ones linger until reboot, by design), then sets the legacy `INPUT`, `OUTPUT` and `FORWARD` policies to **ACCEPT**. `ufw-init flush-all` would flush everything in the legacy tables, Docker's chains included, but no `ufw` CLI command calls it, and this runbook never does.
- **Shipped defaults** (`etc/default/ufw`): `DEFAULT_INPUT_POLICY="DROP"`, `DEFAULT_OUTPUT_POLICY="ACCEPT"`, **`DEFAULT_FORWARD_POLICY="DROP"`**, `IPV6=yes`, `MANAGE_BUILTINS=no`. `LOGLEVEL=low` is in `ufw.conf`.
- **The forward policy is the trap.** Docker turns on IP forwarding, and "when it does that, it also configures the firewall to drop forwarded packets unless they are explicitly accepted" [RESEARCHED: docs.docker.com/engine/network/packet-filtering-firewalls, "Docker on a router", fetched 2026-11-13]. What ufw's own forward policy does depends on where Docker's rules are:
  - **Case A: Docker's chains are not in the legacy tables.** They are in nf_tables, or Docker uses its native nftables backend, which shows up in neither `iptables` view. Then the legacy `FORWARD` holds only ufw's rules, and ufw's `DROP` policy there drops every **new** forwarded connection. Only `ESTABLISHED` passes, via `ufw-before-forward`. That breaks outbound traffic from bridge containers (the HA project's W-1 test containers, any add-on on `ha-addons`) and every published port. HA itself runs on the host network, so it is not forwarded and is unaffected.
  - **Case B: Docker's chains are in the legacy tables.** Docker has already set the legacy `FORWARD` policy to `DROP`, and its own jumps sit ahead of ufw's appended ones. ufw's `DROP` is then identical and changes nothing. In this case, setting `ACCEPT` would weaken Docker's own isolation.
  
  **So D16: ufw's routed default follows where Docker's chains are.** If they are in the legacy table (case B), use `ufw default deny routed`. Otherwise (case A), use `ufw default allow routed`. ufw is already enabled with its shipped `deny` (H11), so the pre-ufw policy can no longer be read, which is why the rule keys on Docker's chains rather than on a snapshot.
- **Published ports bypass ufw.** "When you publish a container's ports using Docker, traffic to and from that container gets diverted before it goes through the ufw firewall settings … in the nat table" [RESEARCHED: same page, "Docker and ufw"]. This is D7, unchanged. The `ufw-docker` approach (filtering in `DOCKER-USER` from `after.rules`) would write `DOCKER-USER` into the **legacy** table, where Docker never jumps if its rules are in nf_tables (case A). It is therefore not used, and filtering published ports stays a follow-up.
- **Host networking.** HA's 8123 and 18555 go through `INPUT`, so ufw filters them, which is what we want. **Container → host** traffic arrives on `docker0`/`br-*` and also goes through `INPUT`. It needs `ufw allow in on docker0` and `ufw allow in on br-+` (D5). ufw accepts `+` in an interface name (`ufw/common.py`, `set_interface`, regex `^[a-zA-Z0-9_\-\.\+,=%@]+$`).
- **IPv6** (`IPV6=yes`). The same rules go into the legacy `ip6tables`. `before6.rules` already accepts:
  - ICMPv6 errors and echo;
  - neighbour and router discovery (hop limit 255);
  - MLD from link-local (types 130–132 and 143);
  - DHCPv6 replies (`fe80::/10` port 547 → 546);
  - mDNS to `ff02::fb:5353` and SSDP to `ff02::f:1900`.
  
  A rule with no address (`ufw allow 22/tcp`) covers both families, and a rule with an IPv4 source is IPv4-only (`ufw/parser.py`, the `from`/`to` type logic).
- **What `before.rules` already accepts (IPv4).** Loopback; `RELATED,ESTABLISHED`; ICMP destination-unreachable, time-exceeded, parameter-problem and echo-request **from any source**; DHCP replies (udp 67 → 68); mDNS **to `224.0.0.251:5353`**; SSDP **to `239.255.255.250:1900`**. It **drops `INVALID`**, and it **does not accept IGMP**, which D5 adds as a user rule.
- **ufw changes sysctls.** `ufw-init start` applies `$SNAP_DATA/etc/ufw/sysctl.conf`: `rp_filter=1` (strict) for `all` and `default`, `accept_redirects=0`, `accept_source_route=0`, `icmp_echo_ignore_broadcasts=1`, `icmp_ignore_bogus_error_responses=1`, `log_martians=0`. It does **not** touch `ip_forward` (commented out). Strict `rp_filter` can drop traffic on a host with two interfaces in the same LAN, for example Wi-Fi and Ethernet [RESEARCHED: kernel `Documentation/networking/ip-sysctl.rst`, `rp_filter`]. Whether `firewall-control` lets the snap write these is [UNVERIFIED]; the call is `sysctl -e -q -p … || true`, so a failure is silent. P1h records the current values and the interfaces. R16.
- **Kernel matches** used by the shipped rules: `conntrack`, `addrtype`, `limit` and `LOG` (IPv4); `rt` and `hl` (IPv6). The orchestrator verified LOG, limit and conntrack (H2). `addrtype`, `ip6t_rt` and `ip6t_hl` are [UNVERIFIED], and P1h checks them.
  - **If one is missing**, `ufw_start` records the error, carries on, and **still sets `INPUT DROP` at the end**. Each rules file loads atomically, so a failed `before.rules` means no loopback and no `ESTABLISHED` accept, and everything is dropped, the current SSH session included.
  - `ufw enable` then prints the error and writes `ENABLED=no` back, but it **does not undo the loaded policy** (`frontend.py`, `set_enabled`).
  - This is the concrete reason the revert timer is armed **before** `enable` (D8). Its `ufw disable` runs `force-stop`, which works even when `ENABLED=no` and sets every policy back to ACCEPT.

**(3) SSH and the prompts.**
- `ufw enable` without `--force` asks `Command may disrupt existing ssh connections. Proceed with operation (y|n)?` when it finds an `(sshd)` process among its ancestors (`usr/sbin/ufw:137-138`, `frontend.py`, `continue_under_ssh`; `util.py`, `under_ssh`). `ufw --force enable` skips the question, and the guard script uses it only after arming the timer.
- `ufw reset` asks unless `--force` is given. `ufw disable` and rule edits never ask.
- **ufw adds no SSH rule itself.** `allow 22/tcp` must be in place before `enable`. The SSH session already open survives through `RELATED,ESTABLISHED` in `before.rules`.
- **Rule edits while ufw is disabled** only write `user*.rules` (`Rules updated`) and are loaded at `enable`. **Edits while it is enabled** take effect at once, with no timer, so risky edits go through the guard's `arm` (D8).
- `ufw default …` while enabled stops and restarts the firewall (`frontend.py`, `set_default_policy`). The window is brief and fail-open.

**(4) What `disable` and `reset` leave behind.**
- **`ufw disable`:** `ENABLED=no`; ufw's chains are flushed (the empty primary ones remain until reboot); the legacy `INPUT`, `OUTPUT` and `FORWARD` policies are set to ACCEPT. The rules files are kept, so a later `enable` restores the same rule set.
  - **Side effect in case B:** the legacy `FORWARD` policy that Docker had set to `DROP` becomes `ACCEPT` until Docker restarts. The guard's `revert` therefore sets each family's legacy `FORWARD` policy per D16 (`DROP` if Docker's chains are in that legacy table, `ACCEPT` otherwise; §7.6). A **bare `sudo ufw disable` outside the guard does not do this**, so the runbook always reverts through the guard.
- **`ufw --force reset`:** first `disable`, then each `*.rules` file is renamed to `*.rules.<YYYYMMDD_HHMMSS>` and replaced by the shipped default from `$SNAP/usr/share/ufw/iptables` (`backend_iptables.py`, `reset`). **`default/ufw` (the policies) and `sysctl.conf` are not reset.** The sysctl values ufw wrote stay until reboot.

**(5) Power cuts and failed writes** *(Amendment 1, H16)*.
- **How ufw writes its files.** `ufw allow`/`delete`/`default`/`enable` write `user.rules`, `user6.rules`, `default/ufw` and `ufw.conf` through `ufw.util.open_files`/`close_files`. `close_files` copies a temporary file **over** the original with `shutil.copy`. That is an in-place truncate-and-write, with **no rename and no fsync** [RESEARCHED: ufw 0.36.2 `src/util.py` lines 226–275 and `src/backend_iptables.py` `_write_rules` lines 785–950, public Launchpad git tag `0.36.2`, read 2026-11-19; that rev 658 carries the same code is inferred from its version 0.36.2].
- **What a power cut can therefore leave:**
  - `user.rules` empty or cut short. At the next boot, `ufw-init` loads `before.rules` (with its `ESTABLISHED` accept), fails on `user.rules` (each file loads atomically, §3.7 (2)), and **still sets `INPUT DROP`**. If the SSH allow is only a user rule, that boot drops every new SSH connection, and no timer is armed, because adding a rule is not "risky" (D8). That is a lock-out.
  - `ufw.conf` without an `ENABLED` line. ufw then does not start, and the hub boots unfiltered (fail-open).
- **What ufw never rewrites:** `before.rules`, `before6.rules`, `after*.rules`. No `ufw` command writes them. An admin edit survives snap refreshes, because `bin/srv` merges shipped changes only into unedited files (§3.7 (1)).
- *(fix wave 1, S3)* **A ufw stuck on the disk cannot be stopped.** `timeout` sends TERM, and with `-k` KILL, but a process in uninterruptible disk I/O ignores both until the I/O ends (the H16 hang). So the guard's `revert` forces the legacy `INPUT`/`OUTPUT` policies to ACCEPT **before** it calls ufw. Those `iptables-legacy -P` calls touch no file.
- *(fix wave 1, S6)* **ufw's `bin/srv` skips the start on a new revision's first run** ("skipping start/reload on upgrade"), and its `.upgraded_<rev>` marker is a `touch` without `sync`. A ufw refresh followed by an unclean shutdown can therefore give a boot with nothing loaded. `bootcheck` retries the load once with `ufw --force enable`: on an already-enabled ufw that writes no config (`frontend.py` `set_enabled`, `changed=False`), and `ufw_start` returns at once when ufw's chains already exist (`ufw-init-functions` 111–114) [RESEARCHED by the reviewer: public ufw 0.36.2].
- *(fix wave 1, N7)* **`ufw reload` is disable then enable** (`frontend.py` 679–683), so it rewrites `ufw.conf` twice, in place. A power cut there leaves `ENABLED` unset or `no`: fail-open, never a lock-out, and `confirm`'s persisted check refuses it before the change is kept.
- **Our own writes.** The guard's marker `/root/hub-fw/armed` decides whether a reboot re-arms the revert (D8). Spec revision 2 wrote it with a bare `touch` inside `arm()`. Because `arm` is called as `if ! arm`, POSIX suspends `set -e` inside it, so a failed `touch` (a disk not taking writes, H16) was ignored: the timer was armed and ufw changed with no marker, and a power cut before confirm then came back filtered with no revert. Amendment 1 fixes this in §7.6 (D8).

---

## 4. Options considered

**Firewall mechanism**

| Option | Persists reboot / refresh | Moving parts | Lock-out safety | Verdict |
|---|---|---|---|---|
| (e) *(revision 2)* the Canonical `ufw` snap the maintainer installed (rev 658), plus our guard script and boot-guard unit | yes / yes (`$SNAP_DATA`, `ufw.srv` at boot; refresh keeps the loaded rules, §3.7) | the snap (already installed) + 2 small files | timed `ufw disable` + boot guard (D8) | **chosen (D2)**: the maintainer's choice, a standard tool they can read (`ufw status`), live rule edits, no rule code of ours |
| (a) systemd unit in `/etc/systemd/system` + script in `/root/hub-fw` calling the base's iptables | yes / yes (both writable paths, §3.1) | 2 files | timed revert + armed boot (D8) | **fallback** (§7.2, §7.3, §8.4) |
| (b) own snap, daemon + `firewall-control` | yes / yes | build, `--dangerous` or store, manual connect, AppArmor on the snap's own iptables | same | rejected: more parts, same commands; (e) is this, already built and signed |
| (c) gadget or cloud-init | needs an image rebuild / first boot only | heavy | none | rejected |
| (d) router or AP isolation only | n/a | none on the hub | n/a | not a substitute: same-LAN peers still reach the hub. A good complement, out of scope |

**Where the drop lives**

| Option | Docker-safe | Clean revert | Verdict |
|---|---|---|---|
| ufw: its own chains appended to the legacy built-ins, legacy `INPUT` policy `DROP` set **last** | yes, if the routed default follows Docker's backend (D16) | `ufw disable`: own chains flushed, policies ACCEPT (+ forward policy set per D16 by the guard) | **chosen with (e) (D3, D4)** |
| own chain `HUB-INPUT`, final `-j DROP`, one jump at the top of INPUT | yes, INPUT policy and other chains untouched | `off` removes the jump and the chain | **fallback (a)** |
| `iptables -P INPUT DROP` + rules in INPUT, by hand | yes, but a half-applied state locks you out | must restore the policy | rejected: fail-closed. ufw has the same property on a failed load (§3.7), which is why the timer is armed first |
| `iptables-restore` of a whole saved table | **no**, it overwrites Docker's chains | — | rejected |

**ufw snap (e) vs own script (a)** *(revision 2)*.

| | ufw snap (e) | own script (a) |
|---|---|---|
| **Parts** | Canonical's signed snap (already installed and connected), about 15 `ufw` commands and our ~60-line guard script with a boot-guard unit | our ~110-line script and a unit, and no third-party code |
| **Persistence** | `ENABLED=yes` in `$SNAP_DATA`, and the rules survive snap refreshes untouched | a systemd unit in a persistent path |
| **Boot** | rules load after `network.target`; *(Amendment 1)* the boot shield (D18) keeps the hub SSH-only from before the network until ufw has loaded | rules load before the network |
| **Persistence timing** | immediate (so the boot guard is needed) | only after confirm |
| **Risk** | old userspace (2023 build on the 16.04 `core` base, iptables 1.6.0) and legacy-only, so its rules are invisible in the hub's default `iptables -S` and sit beside an nf_tables front end. Its forward-policy default can break bridge containers unless D16 is applied. It changes four sysctls. It fails open if a future kernel drops legacy `ip_tables`. | written and tested only by us (stubs, not the hub) |
| **For the maintainer** | they can read and change it with `ufw status` and `ufw allow` (both of which they know), with no file copying | each hole change means editing the file, copying it over and re-applying |
| **Lock-out handling** | equal: armed timer first, fresh-session confirm, boot guard | equal |

**Recommendation: (e), the ufw snap**, because it is what the maintainer chose and installed, and it is the simpler thing to own. The ufw-specific risks are each pinned by a step: D16 for the forward policy, P1h for modules and sysctls, V13 after kernel or snap refreshes, R13–R16. Keep (a) as the fallback, used only if P1h finds a missing kernel match, if `ufw enable` fails under the timer, or if a future kernel drops legacy `ip_tables`.

**Broker exposure**

| Option | Who can connect | Verdict |
|---|---|---|
| bind `127.0.0.1:1883`, ws off, logins + ACL | local processes with a login | **target (D11)**: matches the maintainer's "everything is local" |
| bind `0.0.0.0:1883` + firewall hole for `<FRIGATE_HOST>` only, logins + ACL | the laptop test bench + local | **interim only, if Q1 = 2** |
| anonymous, firewall only | any local process, unauthenticated | rejected: Frigate, HA, node-red and zwave-js-ui are separate trust domains |

**Inventory**

| Option | Catches | Change on hub | Verdict |
|---|---|---|---|
| (i) `ss` established-socket sampling, once a minute for 24 h, from the laptop over the existing SSH master | long-lived connections, MQTT, websockets, HA sessions | none | **chosen (D13)** |
| (ii) counting-only rules (`HUB-COUNT`, no target) for 24 h | every new connection, including short ones | yes (needs the maintainer's go) | fallback if (i) is inconclusive |
| (iii) the NanoMQ REST API client list | MQTT only | enabling the API | rejected: the API is off (H5) |

---

## 5. Decisions record

- **D1. Bounded, operator-only.** No snap or repo code changes. The deliverables are this spec and, at plan stage, the script and unit text copied out of §7. *Reason:* the hub's services belong to other projects. A host-level firewall and broker config change nothing in their packaging.
- **D2 (revision 2). Mechanism: the Canonical `ufw` snap the maintainer installed (rev 658, H11), configured only with `ufw` commands (§7.5), plus our guard script `/root/hub-fw/ufw-guard.sh` (§7.6) and boot-guard unit `/etc/systemd/system/hub-ufw-guard.service` (§7.7). The own script and unit (§7.2, §7.3) are the documented fallback.** *Reason:* it is the maintainer's choice ("we can use ufw"). It persists in `$SNAP_DATA` and is re-applied by `ufw.srv` at boot, and a refresh keeps the loaded rules (§3.7 (1)). The maintainer can read and change it with commands they know. No firewall rule code of ours runs on the hub, only the lock-out net. The comparison and the ufw-specific risks are in §4 and R13–R16. *Was:* own script and unit, now the fallback.
  - *(Amendment 1)* **The SSH allow lives in two places.** It is in `user.rules` (the `ufw allow 22/tcp` rule, §7.5 B) **and** in `before.rules`/`before6.rules`: one line, `-A ufw-before-input -p tcp --dport 22 -j ACCEPT` (`ufw6-` for v6), directly after the `RELATED,ESTABLISHED` accept, from any source. The guard writes it (`ufw-guard.sh ssh-allow`, §7.6) under an armed timer, and `sudo ufw reload` loads it at once (U3).
  - *Reason:* ufw rewrites `user.rules` in place, with no rename and no fsync (§3.7 (5)). A power cut (H16) can leave it truncated, and the next boot then sets `INPUT DROP` with no SSH allow and no armed timer. `before.rules` is never rewritten by a `ufw` command. It loads in one atomic `iptables-restore` together with the `ESTABLISHED` accept, so it either loads the SSH allow or fails as a whole. A whole failure is caught by the boot check (D18).
  - **The edit rule:** the guard edits `before*.rules` only by writing a temporary file in the same directory, copying the mode, `sync`ing it, renaming it over the original and `sync`ing again. It refuses if the anchor line is missing, and it is idempotent. These are the only ufw files we edit by hand (besides D17's `sysctl.conf` lines). `bin/srv` then treats them as admin-edited and keeps them across refreshes, at the cost of not receiving upstream changes to them (V13 rechecks after a ufw refresh).
  - *(fix wave 1, S4)* **`ufw-guard.sh enable` writes the SSH allow itself, before it arms**, and refuses to enable without it. Every enable path therefore has it, the recovery paths included: U3's inactive branch, and the restore of the pre-W-18 config, whose `before*.rules` lack the line. The runbook still runs `ssh-allow` explicitly before each `enable`, so the step reads as it acts.
  - *(fix wave 1, N9)* **This accept wins over any later `ufw deny 22`, `ufw limit 22` or `ufw delete` of the 22 rule**, because `before.rules` is evaluated first, and `ufw status` does not show it. Closing or rate-limiting SSH later means removing these two lines first (under `arm`).
- **D3 (revision 2). ufw owns only its `ufw-*`/`ufw6-*` chains, their jumps and the legacy built-in policies. Nothing is done to Docker's chains, `nat`, `mangle` or `raw`.** `MANAGE_BUILTINS=no` stays as shipped, and the runbook never runs `ufw-init flush-all` and never `iptables-restore`s a table. *Reason:* §3.7 (2): with `MANAGE_BUILTINS=no`, `start` only appends and `disable` only removes ufw's own chains, so Docker's chains in either backend are never flushed. The one shared knob, the legacy `FORWARD` policy, is handled by D16. *Was:* own `HUB-INPUT` chain (still the fallback's rule).
- **D4 (revision 2). Default deny incoming (`ufw default deny incoming`, the legacy `INPUT` policy `DROP`), default allow outgoing, and the routed default per D16. Egress is not filtered.** *Reason:* this is ufw's model. It sets the policy **after** loading its rules (§3.7 (2)), so a normal start is not fail-closed half-way. The one fail-closed case, a rules file that fails to load, is covered by arming the revert timer before `enable` (D8). Outbound stays default-allow: cloudflared needs outbound 7844 (H7), HA needs outbound to Frigate and cloud services, and the cameras are reached outbound. *Fallback:* the drop is the last rule of `HUB-INPUT`, and the policy is never changed.
- **D5 (revision 2: ufw commands in §7.5; the fallback builds the same set in §7.2). Base allows, both families unless noted.** Already in ufw's `before*.rules`: loopback, `ESTABLISHED,RELATED`, ICMP errors and echo from any source, all needed ICMPv6, DHCP/DHCPv6 replies, `INVALID` dropped, and mDNS/SSDP to their multicast groups. Added as user rules: TCP 22 and 443 from any; traffic in on `docker0` and `br-+`; IGMP; the LAN holes from D6. Logging is `ufw logging low` (rate-limited `[UFW BLOCK]` lines in `journalctl -k`). *Fallback list (§7.2), unchanged:* loopback; `ESTABLISHED,RELATED`; ICMPv6, all types, placed before the `INVALID` drop; drop `INVALID`; traffic from the hub's own Docker bridges (`docker0`, `br-+`); a rate-limited `LOG` (prefix `HUB-DROP `, 6/min) before the final DROP, so a silent break is visible in `journalctl -k`; TCP 22 from any source; TCP 443 from any source; IPv4 ICMP echo from `<LAN_CIDR>`; *(Amendment 2, D19)* TCP 8971 from `<LAN_CIDR>`, IPv4 only (`TCP_LAN4`); IGMP (IPv4) from any source; DHCPv4 replies (udp 67→68); DHCPv6 replies from link-local (udp 547→546). *Reasons:* loopback carries HA↔ingress panels, HA↔zwave-js (3000), the tunnel→HA leg, Frigate↔broker (target) and a kiosk on the hub using the hub's own LAN address, because Linux delivers to a local address via `lo` [UNVERIFIED on the hub: V10 checks the kiosk]. SSH comes from any source so a renumbered LAN or a remote path can never lock it out. **443 stays because the maintainer asked for it. Today it has no effect at all, because nothing listens there and the tunnel is outbound-only (H3, H7). It only matters if a local HTTPS service is ever added.** The Docker bridges carry the hub's own containers, which the HA project controls. Blocking them would silently break add-ons that reach host services (R3). **IGMP** must be accepted because a default-drop INPUT also drops IGMP membership queries. The hub then stops answering them, and IGMP-snooping switches/APs expire its multicast groups after about 260 s, which silently breaks mDNS/SSDP receive. IPv6's MLD is already covered by the ICMPv6 accept *(review)* [UNVERIFIED: reasoned from IGMP snooping behaviour, not tested; V12].
- **D6. Holes are explicit, per port, with an owner (table §6). The secure default is that only SSH, 443 and the tunnel work, plus the listed holes.** 8123 is KEEP from `<LAN_CIDR>` (phones and kiosk). 1883, 8083, 8091, 1880 and 3000 are **closed to the LAN**. 18555 and discovery follow Q3 and Q2. *(Revision 2; Amendment 2, D19)* **8971** (Frigate's own login, TLS) is open from the two IPv4 home networks (`<LAN_CIDR_1>`, `<LAN_CIDR_2>`) through the two ufw allows that already exist, and from no IPv6 source. While nothing listens there, it answers `refused`. Frigate's 5000, 8554 and 8555 stay loopback-only, so they get no row and no rule. *Reason:* the maintainer's steer, the owner facts (H6, H13: the HA orchestrator says 8091/1880/3000 need loopback only; no client was seen on 1883/8083 in 9 h), the inventory rule (D13), W-15 D2/D3/D12 (8971 is the people path, 5000 is anonymous admin), and W-16 (8554/8555 loopback).
- **D7. The firewall does not depend on which broker runs, and Docker-published LAN ports are out of `INPUT`'s reach.** The rules filter by port, not by product: a Mosquitto add-on on 1883 later is closed just the same if it listens on the host. If P1 finds a bridge-published LAN port (a `DNAT` rule in `nat DOCKER`), that port goes on the holes list, and filtering it in `DOCKER-USER` becomes a follow-up item, not part of this one. *Reason:* H10, §3.2. One mechanism per item keeps the revert exact.
- **D8 (revision 2). Lock-out safety for ufw: record, arm, enable, confirm from a fresh connection; a boot guard covers an unconfirmed reboot.**
  - If ufw is inactive, all rules and defaults are added first (they only go into `user*.rules`, §3.7 (3)) and reviewed with `ufw show added` before anything is loaded. If it is active, as now, they are added under `arm`.
  - **ufw is already active on the hub** (H11). So the runbook starts with `ufw-guard.sh arm` (§7.6), then makes the edits under the armed timer, then confirms. `enable` is for an inactive ufw, for example after a revert.
  - Both `arm` and `enable` first save all four iptables views and the `$SNAP_DATA/etc` tree (a record only), then create the marker `/root/hub-fw/armed`. Next they **arm** a transient timer (`systemd-run --no-block --on-active=600`, `RemainAfterElapse=no`) whose job runs `ufw-guard.sh revert`, and they **refuse to go on if the timer is not active**. Only then does `enable` run `ufw --force enable` (no prompt; the timer is the safety net), and only then does `arm` tell the operator to make the edits. If `ufw enable` fails, `enable` reverts at once.
  - `revert` runs `ufw disable`, which works even if `ENABLED=no` after a failed load. It then forces the legacy `INPUT`/`OUTPUT` policies to ACCEPT, in case `disable` itself failed, sets each family's legacy `FORWARD` policy **per D16** (because `disable` would leave it at ACCEPT, §3.7 (4)), and removes the marker.
  - The maintainer checks reachability (V4 and a phone on 8123), then runs `confirm` from a **new, non-multiplexed** SSH connection. `confirm` refuses if the timer has already fired or `ufw status` is not `active`. Otherwise it stops the timer and removes the marker.
  - **Boot guard.** `ufw enable` is persistent at once (§3.7 (1)), so a reboot before confirm would come back filtered with no timer. The boot-guard unit (§7.7) is installed **before** the first enable and is conditioned on the marker. If the hub boots with `armed` present, it re-arms the same 600 s revert (non-blocking).
  - A **reboot rehearsal** runs with the marker set: after the reboot, the maintainer confirms from a fresh session.
  - **Risky later edits** on an active ufw (changing defaults, deleting a rule) go through `ufw-guard.sh arm`, then the edit, then `confirm`. Adding an allow rule is not risky.
  - **Never a bare `sudo ufw disable`** to back out, because it leaves the legacy `FORWARD` at ACCEPT. Use `ufw-guard.sh revert`.
  - *(Amendment 1)* **State writes are checked and durable.**
    - The marker is written through a temporary file, `sync`ed, renamed, `sync`ed again and read back, all **before** the timer is armed (`write_marker`). The marker holds the arming connection, the boot id and the boot-clock tick of the change.
    - *(fix wave 1, S1)* **At boot, the order is the other way round:** the timer first, then a best-effort marker rewrite. A marker that is already on disk is the reason to re-arm, and a disk that takes no writes at boot (H16) must not stop the revert. The old marker then still names the old boot, so `confirm` still works.
    - If any step fails, nothing is changed: no timer and no ufw edit (`the disk is not taking writes: NOT changing anything`).
    - `record` checks each write the same way.
    - The marker's removal (by `confirm` or `revert`) is followed by `sync`.
    - Every step that must not fail silently says `|| return 1`, because POSIX suspends `set -e` inside a function called from `if`, `||` or `&&` (§3.7 (5)).
    - *Reason:* H16. A power cut between arm and confirm must find the marker on disk, so the boot guard re-arms the revert.
  - *(Amendment 1, fix wave 1 S5)* **`confirm` enforces a fresh connection: one opened after the change.**
    - The connection is identified by the nearest ancestor process named `sshd` or `sshd-session`: its pid and its start time in boot-clock ticks (`/proc/PID/stat` field 22). One server-side process serves a connection and every channel multiplexed over it.
    - `confirm` refuses:
      - when there is no SSH connection at all;
      - when the marker is missing, or does not say when the change was made;
      - in the same boot, when the connection started at or before the tick the marker records. That covers the arming connection, its channels, and **any** session opened before `arm`, which would be ESTABLISHED and prove nothing;
      - when the connection is not younger than the newest mtime of the firewall files and the marker (wall clock, from `/proc/stat` `btime`). That covers a session opened after `arm` but before the edits.
    - After a reboot (another boot id), the tick test does not apply, and the clock test still does.
    - The hub has no RTC, so a clock jump between the edits and confirm can make the clock test refuse a good connection (the timer then reverts: safe), or, in a forward jump, pass an old one. The tick test does not depend on the clock and still refuses any connection older than the change.
    - *Reason:* revision 2 relied on the operator remembering to open a new connection. A confirm from an old one proves nothing about new connections.
  - *(Amendment 1)* **`confirm` checks what the next boot will load.** After `sync`, it refuses unless:
    - `user.rules` and `user6.rules` end in `COMMIT`;
    - `ufw.conf` says `ENABLED=yes`;
    - *(fix wave 1, S7)* `default/ufw` holds `IPV6=`, `MANAGE_BUILTINS=` and all three `DEFAULT_*_POLICY` lines with a valid value. `ufw default` and `ufw logging` rewrite it in place too, `ufw-init` aborts on an empty file, and a cut one leaves policies unset.
    
    Then the timer still reverts a change whose files did not reach the disk whole.
  - *(fix wave 1, S3)* **`revert` opens before it calls ufw.** It forces the legacy `INPUT`/`OUTPUT` to ACCEPT, then runs `ufw disable` (`timeout -k 5 120`), then forces them again and sets `FORWARD` per D16. A `ufw` stuck on a hung disk therefore cannot keep SSH closed.

  *Reason:* every state can be recovered without console access, either by the timer or by the boot guard. The failed-load case of §3.7 (2) is exactly the one only a pre-armed timer can catch. Disabling is the simplest safe revert, because ufw keeps the rules files, so nothing is lost. R1 covers what happens on a reboot with wrong rules.
- **D8 for the fallback (own script), unchanged:**
  - `apply` saves backups of both backends' views (front end and `-legacy-save`), **arms first** a transient timer that runs `off` (`systemd-run --no-block --on-active=600`, with `DefaultDependencies=no` and `RemainAfterElapse=no`), and **refuses to build if the timer is not active**.
  - The maintainer checks reachability (V4 and a phone on 8123), then confirms from a **new, non-multiplexed** SSH connection (`-o ControlMaster=no -o ControlPath=none`). That proves new connections are accepted, not just the existing one.
  - `confirm` refuses if the timer has already fired or the jump is missing, so it cannot "confirm" a state that has already been reverted.
  - The unit is enabled only after confirm.
  - A reboot rehearsal runs with the marker file `/root/hub-fw/armed` present. At boot the script **builds first and then arms** (non-blocking, so an early-boot unit cannot deadlock on `sysinit.target`), and the unit has `TimeoutStartSec=30s`.
  - The marker is removed only after a confirmed post-reboot session.

  *Reason:* every state can be recovered without console access, either by the timer or by the reboot before persistence. R1 covers what happens on a reboot with wrong rules. *(The `--no-block`, build-then-arm order, the confirm guards, the non-multiplexed proof session and the 600 s window all come from the builder check.)*
- **D9. Broker auth on: `allow_anonymous = false`, `no_match = deny`, `deny_action = ignore`, password and ACL includes active.** *Reason:* §3.5. `deny` makes the ACL default-closed. `ignore` because `disconnect` is only implemented for publish, and both modes log `acl deny`.
- **D10. One account per application that actually uses MQTT, `username` rules only, and a final deny-all rule.** Frigate and HA get accounts now. node-red and zwave-js-ui get one **only if their owners confirm they use MQTT** (P2): no client is known (H5), and zwave-js-ui talks to HA over its own websocket (3000). A temporary `<MQTT_USER_PROBE>` is used for V8 and removed afterwards. *Reason:* separate trust domains (orchestrator, the maintainer's "one per application"). A leaked password exposes only that application's topics. `username` rules avoid the `and`/`ipaddr` quirks (§3.5).
- **D11. Target listener: `bind = "127.0.0.1:1883"`, websocket listener removed, no TLS.** *Reason:* in the target state every client is on the hub (Frigate, HA, node-red, zwave-js-ui), so the broker need not be on the LAN at all. This is defence in depth beside the firewall. Nothing is known to use 8083 (H5). If Q1 = 2 (interim laptop bench), the bind stays `0.0.0.0:1883`, and the firewall opens it to the laptop only until the bench moves: `ufw allow from <FRIGATE_HOST> to any port 1883 proto tcp` (fallback: `TCP_HOST4="1883/<FRIGATE_HOST>"`).
- **D12. Credentials: the password file is `0600 root:root`, passwords are generated and typed at the hub, and nothing goes in the repo.** *Reason:* NanoMQ stores and compares plaintext (§3.5). The data dir is world-readable today (H4), and `cp -av` keeps a tightened mode across refreshes. Passwords use `[A-Za-z0-9]` only, which avoids HOCON quoting problems with `"` and `\`. Each client's own copy lives in that client's config (Frigate `config.yml` 0600; HA's `.storage`), as W-15 R1 accepts.
- **D13. Inventory before closing anything:** 24 h of read-only socket sampling from the laptop over the orchestrator's existing SSH master (§7.1), plus a question to each owner project (P2). **Decision rule:** a port with no non-loopback peer in 24 h **and** an owner who knows of no LAN client is low risk to close. Any peer seen, or any owner who says "used", puts the port on the holes list with that owner's source. *Reason:* one snapshot showed nothing (H5), and one-minute sampling misses short connections (R10). The owner question covers the rare client.
- **D14. Order across items: W-18 inventory, then broker (B), then firewall (A), then W-15 on the hub once W-7 lands. W-16 is independent** (§10). *Reason:* the broker change is safe now because no clients exist. The firewall should be in place **before** Frigate arrives on the hub, so Frigate's 8554/8555 start closed to the LAN by default. *(Amendment 2)* 8971 is the exception: it is already open from the two IPv4 home networks (D19).
- **D15. Laptop-side UFW is optional, low priority and the maintainer's go only** (§11).
- **D16 (new in revision 2). ufw's routed (forward) default follows where Docker's chains are (P1c/P1g):**
  - `:DOCKER` chains in the **legacy** IPv4 table → `ufw default deny routed`;
  - otherwise (in nf_tables, in Docker's native nftables, or none) → `ufw default allow routed`.
  
  The guard's `revert` applies the same rule **per family** to the legacy `FORWARD` policy. ufw's own routed default is a single setting for both families. Keying it on the IPv4 table is correct in every realistic case, because Docker writes both families with the same binary. A mismatch shows up in V5. *Reason:* §3.7 (2). The shipped `DROP` silently breaks new forwarded connections for bridge containers whenever Docker's rules are not in the legacy table (case A). `ACCEPT` in case B would weaken Docker's own isolation. With this rule, ufw changes nothing about forwarding, which is Docker's business (D3, D7). It keys on Docker's chains, not on a pre-ufw snapshot, because ufw is already enabled (H11) and the pre-ufw policy is gone. V5 checks it. **Urgent now:** if the hub is in case A, the maintainer's enable has already set the legacy `FORWARD` to `DROP` (shipped default). P1g checks this first, and §8.3 U3 fixes it under the guard.
- **D17 (new in revision 2). ufw's sysctl file stays as shipped, unless P1h shows two interfaces in the LAN.** In that case, comment out the two `rp_filter` lines in `/var/snap/ufw/current/etc/ufw/sysctl.conf` before enabling. *Reason:* the other values are standard hardening with no effect on this hub's traffic. Strict `rp_filter` is the only one that can drop legitimate traffic, and only on a multi-homed host (§3.7 (2), R16). An edited file is kept across ufw refreshes (`bin/srv` does not overwrite admin-edited files).
- **D18 (Amendment 1). A boot shield keeps the hub SSH-only from before the network until ufw has loaded, and a boot check after `ufw.srv` lifts it, or keeps it and takes ufw down.** It closes R15.
  - **Shield:** `/etc/systemd/system/hub-fw-shield.service` runs `/root/hub-fw/hub-fw-shield.sh shield` (§7.8). The unit has `DefaultDependencies=no`, `After=systemd-modules-load.service local-fs.target` and `Before=network-pre.target`: the ordering of §7.3, so it runs before any interface is configured and before any service can listen on the LAN.
  - **Where the shield lives:** one chain per family, `HUB-BOOT`, with one jump at the top of `INPUT`, in the base's front end (`iptables`/`ip6tables`, nf_tables, H2). That is not ufw's legacy table, so ufw's start and the shield never touch each other's rules (both backends are evaluated, §3.2).
  - **What the shield allows**, in this order:
    1. loopback (`-i lo`): HA's ingress panels, the tunnel to HA, Frigate to the broker;
    2. `ESTABLISHED,RELATED`;
    3. *v6 only:* all ICMPv6 (neighbour and router discovery);
    4. DHCP replies (v4: udp 67→68; v6: udp 547→546 from `fe80::/10`), so the network can come up;
    5. **TCP 22 from any source.**
    
    Then `DROP`.
  - **What it blocks while it is up:** every other inbound connection from the LAN. That is HA's UI on 8123 for phones and the kiosk, go2rtc 18555, mDNS/SSDP discovery, IGMP queries, 443, and everything §6 closes anyway. Also traffic from the Docker bridges to host ports (HA itself uses host networking, H6, so it is unaffected).
  - **What it never blocks:** outbound connections. The Cloudflare tunnel connects outbound (H7), so HA stays reachable through the tunnel throughout. A kiosk on the hub reaches 8123 over `lo`.
  - **How long it is up:** normally from before the network until `ufw.srv` has finished, a few seconds to a minute.
  - **The boot check:** `/etc/systemd/system/hub-fw-lift.service`, `After=snap.ufw.srv.service hub-fw-shield.service`, runs `ufw-guard.sh bootcheck` (§7.6). It decides:
  
    | `ufw.conf` | ufw's base rules loaded | SSH allow loaded (both families) | action | exit |
    |---|---|---|---|---|
    | no `ENABLED` line | any | any | lift the shield, warn | 0 |
    | `ENABLED=no` | any | any | lift the shield (ufw is off on purpose) | 0 |
    | `ENABLED=yes` | no | any | open legacy `INPUT`/`OUTPUT` first (R1), then retry the load once (S6); still no: `revert` ufw, put `ENABLED=yes` back, **keep the shield** (SSH only) | 1 |
    | `ENABLED=yes` | yes | no | open legacy `INPUT`/`OUTPUT` first (R1), then retry the load once (S6); still no: `revert` ufw, put `ENABLED=yes` back, **keep the shield** (SSH only) | 1 |
    | `ENABLED=yes` | yes | yes, but a user rules file did not load | lift the shield, warn: LAN holes closed by ufw's DROP, SSH open | 1 |
    | `ENABLED=yes` | yes | yes | lift the shield | 0 |
    
    "SSH allow loaded" means `-A ufw[6]-(before|user)-input -p tcp [-m tcp] --dport 22 -j ACCEPT`, with no source, in the legacy view. P1i checks that shape on the hub first.
    
    *(fix wave 1, S2)* In every row that lifts, a lift that leaves a jump behind makes the check exit 1 with `shield NOT lifted: SSH only`. The shield's `lift` itself exits 1 and names the family, and leaves that family's chain whole. *(S6)* The lift unit's `TimeoutStartSec` is 300 s, because the retry plus a revert can exceed 180 s. *(S6, S8)* The plan's read-only health gate (H0) prints `bootcheck-failed`, `shield` and `ufw-enabled`, and warns on a failed check or a shield still up after 10 min.
  - **Why every failure mode is safe:**
    - The shield builds its whole chain, verifies that the SSH accept is there and that `DROP` is last, and **only then** inserts the jump. A build that fails part-way leaves a chain with no jump, which filters nothing: the hub is as open as it is today, and SSH works.
    - A shield that comes up in one family only still allows SSH in it.
    - A boot check that never runs (unit failed, ufw never started, timeout) leaves the shield up: SSH plus the tunnel work, the LAN holes do not, and `sudo sh /root/hub-fw/hub-fw-shield.sh lift` restores them.
    - The boot check takes ufw down only when ufw would drop SSH, and only after one retry. *(fix wave 1, S6)* `revert` opens the legacy policies and sets ENABLED=no, and the check then puts `ENABLED=yes` back. So **this** boot stays SSH-only behind the shield, and the **next** boot tries again behind the shield. One bad load (a ufw refresh plus a power cut is a real trigger, §3.7 (5)) therefore never leaves the hub unfiltered for good. A permanent fault keeps every boot SSH-only until it is repaired, which the failed `hub-fw-lift` unit and H0 show.
    - The shield never touches a policy, Docker's chains or ufw's tables.
  - **Fallback path:** the fallback's own unit already runs before the network (§7.3), so the shield and the lift units are disabled before F1 (§8.4).
  - *Reason:* the brief after H16 requires that rules apply before any service listens, that SSH from the maintainer's networks is always reachable, and that no reboot leaves the default drop without the SSH allow. ufw alone loads after `network.target` (§3.7 (1)), and a partly-loaded ufw drops SSH (§3.7 (2), (5)). The shield costs one small script and two units, uses only the base's front end (which the fallback already relies on), and all of its failures land in "SSH works". *Was:* R15 accepted the boot window.
- **D19 (Amendment 2). TCP 8971, the Frigate UI: keep the two existing IPv4 allows, no IPv6 rule, and the fallback opens it from the IPv4 home networks only.** This reconciles a drift: on 22 Nov two ufw allows for 8971 were added on the hub on the maintainer's instruction, one from `<LAN_CIDR_1>` and one from `<LAN_CIDR_2>`, and the spec's rule picture (§7.5 G, "only once Frigate runs on the hub") did not have them. The controller's ruling (W-18 Q3, final):
  1. **The two existing IPv4 ufw allows for TCP 8971 are kept exactly as they are and are never deleted.** The U3 copy of §7.5 has no 8971 line, and no rollback deletes them. *Reason:* they were added on the maintainer's own instruction. A copy line would only repeat them, re-comment them (`Rule updated`) or, if edited wrongly, replace them.
  2. **There is no IPv6 8971 rule, on the ufw path or the fallback.** *Reason:* the maintainer's instruction named the two home networks only, and Home Assistant reaches Frigate over loopback (W-15 D1, D7), so no IPv6 client needs the port.
  3. **The fallback firewall opens 8971 from the IPv4 LAN networks only** (`TCP_LAN4='8971'` in §7.2, built in the v4 chain only, from each `LAN4` network). *Reason:* without it, the Frigate UI would go dark on the fallback path, which the ufw path keeps open.
  4. **A home network beyond the two gets 8971 only on the maintainer's word.** If P1f lists more than `<LAN_CIDR_1>` and `<LAN_CIDR_2>`, the runbook stops at P1f, before U3 and before F1, and asks the maintainer whether the Frigate UI should be reachable from the new network. The runbook gives no command for that case; the controller decides it with his answer. *Reason:* his instruction named two networks. Today there are exactly two, so both paths open 8971 to exactly those two and no code changes. The one gap is the fallback: `TCP_LAN4` is built from every `LAN4` network, and `LAN4` also carries 8123 and the other LAN holes. So a "no" for a new network cannot be met by leaving that network out of `LAN4`. It would need a separate list for 8971, which is a code change made only if that case ever comes up.
  - *Was:* D6's "opens from `<LAN_CIDR>` once Frigate runs on the hub, and stays closed until then", and §7.5 G with three lines including `fe80::/10`.

---

## 6. Holes table (inbound to the hub from the LAN)

"Closed" means the LAN gets a timeout. Loopback is never affected (D5), so every local consumer keeps working.

| Port | Owner (ask first, P2) | What it is for | Default | What breaks if closed to the LAN |
|---|---|---|---|---|
| 22/tcp (v4+v6) | The maintainer (Ubuntu Core sshd) | terminal, orchestrator's read-only master | **OPEN, any source** | everything remote; never closed. Plain `allow`, not `ufw limit` (6 connections in 30 s would throttle the orchestrator's sampler and the fresh-session checks) |
| 443/tcp | none, nothing listens (H3) | The maintainer's steer; future local HTTPS | **OPEN, any source (no effect today)** | nothing today |
| 8123/tcp (v4+v6) | home-assistant project | HA UI for phones on Wi-Fi and the wall kiosk; kiosk auto-login needs its own address to reach 8123 directly. One always-on remote client was seen in the sample (H13) | **KEEP, from `<LAN_CIDR>`** (+ `fe80::/10`, `<LAN6_CIDR>` if any) (HA orchestrator, H13) | phones on Wi-Fi and the kiosk lose HA (the tunnel still works) |
| 8971/tcp *(revision 2; Amendment 2)* | frigate project (this repo) | Frigate's own UI for people (phones, laptop): Frigate login over TLS (W-15 D2, D12) | **OPEN from `<LAN_CIDR_1>` and `<LAN_CIDR_2>`, IPv4 only** (the two existing allows, D19); `refused` while nothing listens; no IPv6 rule | people use the SSH tunnel from W-15 D12 instead. HA is unaffected (it uses loopback :5000) |
| 18555/tcp | home-assistant project (HA's go2rtc, H8; confirmed by the HA orchestrator, H13) | WebRTC media for HA camera live view on LAN devices | **Q3** (recommend OPEN from `<LAN_CIDR>` once cameras are in HA) | LAN live view in HA falls back to a slower path or fails [UNVERIFIED which] |
| 5353/udp, 1900/udp | home-assistant project | mDNS/SSDP discovery and HA's own announcement (§3.4) | **Q2** (recommend OPEN from the LAN) | new devices are no longer auto-discovered; the companion app cannot find HA by mDNS |
| 1883/tcp | nanomq project (sibling `nanomq` snap repo); clients: Frigate, HA | MQTT | **CLOSED** (bind loopback, D11) | nothing in the target state; no client in the 9 h sample (H13). Interim (Q1 = 2): open to `<FRIGATE_HOST>` only |
| 8083/tcp | nanomq project | MQTT over websocket | **CLOSED** (listener removed, D11) | nothing known (H5, H13) |
| 8091/tcp | zwave-js-ui project | zwave-js-ui UI; HA shows it via ingress over loopback (H6) | **CLOSED** (loopback only needed, H13) | opening the UI directly from another machine; HA's sidebar panel keeps working |
| 1880/tcp | node-red project | node-red editor/UI; HA ingress over loopback (H6) | **CLOSED** (loopback only needed, H13) | same as 8091 |
| 3000/tcp | zwave-js-ui project (probably, H9) | Z-Wave JS websocket for HA's `zwave_js` (local) | **CLOSED** (loopback only needed, H13) | a Z-Wave JS client on another machine (none known) |
| 2 high UDP ports | unknown, P1 identifies them | unknown | **CLOSED** unless P1/P2 say otherwise | unknown until identified |
| 8554, 8555 (future, Frigate on hub) | frigate project (this repo) | RTSP restream (W-16), WebRTC | **CLOSED: loopback only** (W-16) | nothing on the hub today. HA reaches Frigate over loopback in the target state |

Frigate's **5000** has no row: the snap binds it to `127.0.0.1` by construction, and it is anonymous admin, so it is never opened (W-15 D1, D3).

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

### 7.2 Fallback (option a): firewall script `/root/hub-fw/hub-fw.sh`

Use this only if the ufw path is abandoned (§4), and then only after ufw is reverted and disabled (`sudo sh /root/hub-fw/ufw-guard.sh revert`, then `sudo ufw status` shows `inactive`). Two firewalls in the two backends would both apply (§3.2). *Revision 2:* discovery rules now use `DISC4`, the hub's own network only (§3.4), and `LAN4` lists every LAN network. *(Amendment 2, D19)* `TCP_LAN4` opens 8971 from each `LAN4` network, in the IPv4 chain only.

```sh
#!/bin/sh
# hub-fw.sh: W-18 host firewall for the hub (Ubuntu Core). Run as root.
# Usage: sh /root/hub-fw/hub-fw.sh apply|confirm|off|status|on|boot
# Owns ONE chain per family (HUB-INPUT) and ONE jump at the top of INPUT.
# Never flushes INPUT, never changes a policy, never touches DOCKER*, FORWARD, nat or raw.
set -eu

# ---- settings (spec section 6) -----------------------------------------
LAN4='<LAN_CIDR_1> <LAN_CIDR_2>'   # EVERY home IPv4 network people use, space-separated (P1f)
DISC4='<LAN_CIDR_1>'   # the hub's own network only: multicast discovery is not routed (section 3.4)
LAN6='fe80::/10'       # add the LAN's IPv6 prefix if it has one: 'fe80::/10 <LAN6_CIDR>'
TCP_ANY='22 443'       # any source
TCP_LAN='8123'         # LAN only; add 18555 if Q3 = open
TCP_LAN4='8971'        # IPv4 LAN only (LAN4), never IPv6: Frigate UI (spec D19)
TCP_HOST4=''           # 'port/addr' pairs, e.g. '1883/<FRIGATE_HOST>' (interim, Q1 = 2)
DISCOVERY='yes'        # Q2: mDNS 5353 + SSDP 1900 from the LAN
REVERT_SECONDS=600
# -------------------------------------------------------------------------
DIR=${HUBFW_DIR:-/root/hub-fw}   # HUBFW_* are test overrides; sudo resets them on the hub
C=HUB-INPUT

case "$LAN4 $DISC4 $LAN6 $TCP_HOST4" in *'<'*) echo "hub-fw: fill the placeholders first" >&2; exit 2;; esac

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
  if [ "$f" = v4 ]; then nets=$LAN4; disc=$DISC4; else nets=$LAN6; disc=$LAN6; fi
  for n in $nets; do
    for p in $TCP_LAN; do $f -A "$C" -s "$n" -p tcp --dport "$p" -j ACCEPT; done
  done
  if [ "$DISCOVERY" = yes ]; then
    for n in $disc; do
      $f -A "$C" -s "$n" -p udp --dport 5353 -j ACCEPT
      $f -A "$C" -s "$n" -p udp --dport 1900 -j ACCEPT
      $f -A "$C" -s "$n" -p udp --sport 1900 -j ACCEPT
    done
  fi
  if [ "$f" = v4 ]; then
    for n in $nets; do for p in $TCP_LAN4; do $f -A "$C" -s "$n" -p tcp --dport "$p" -j ACCEPT; done; done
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
    /bin/sh "${HUBFW_SELF:-$DIR/hub-fw.sh}" off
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
    arm || { echo "hub-fw: revert timer did not start: NOT applying" >&2; exit 1; }   # Amendment 1: a bare `arm` exited under set -e without this message
    sleep 1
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

*(fix wave 1)* `DIR` and the timer payload take the `HUBFW_*` test overrides, as in §7.6. [VERIFIED in the plan session: the plan's Task 4 suite against exactly this code, **138 checks ok**, including the failure invariant on a first apply and on a re-apply over a live chain. **3 of 3 mutants killed.**] *(Amendment 2)* Those counts were for the code before `TCP_LAN4` and are superseded. On the code above, the build's fallback suite (`tests/hub/lockdown-fallback.test.sh`) gives **147 checks ok** and **11 of 11 mutants killed** (`tests/hub/lockdown-fallback.mutate.sh`). The suite also checks that this block is byte-identical to `tests/hub/lockdown/hub-fw.sh` (F8).

### 7.3 Fallback (option a): unit `/etc/systemd/system/hub-firewall.service`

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
	{"permit": "allow", "username": "<MQTT_USER_HA>", "action": "publish", "topics": ["homeassistant/#", "frigate/profile/set", "frigate/+/set", "frigate/+/+/set", "frigate/+/ptz"]}
	# only if P2 confirms MQTT use:
	# {"permit": "allow", "username": "<MQTT_USER_NODERED>", "action": "pubsub", "topics": ["node-red/#"]}
	# {"permit": "allow", "username": "<MQTT_USER_ZWAVE>", "action": "pubsub", "topics": ["zwave/#", "homeassistant/#"]}
	# only during V8:
	# {"permit": "allow", "username": "<MQTT_USER_PROBE>", "action": "pubsub", "topics": ["probe/#"]}
	{"permit": "deny"}
]
```
The node-red and zwave-js-ui topic roots are those apps' defaults [UNVERIFIED: their owners give the real prefixes in P2]. If HA also needs MQTT entities outside `homeassistant/#`, the HA project names them in P2. HA's publish list covers W-15's `frigate/+/+/set` plus `frigate/+/set` (e.g. `frigate/notifications/set`) and `frigate/<cam>/ptz` *(builder check)*. *Revision 2:* `frigate/profile/set` (W-15 rev 2: `select.py:62`) is listed explicitly. `frigate/+/set` already matches it, so the explicit entry only documents it. Frigate's own `frigate/#` pubsub is for its own prefix only (§3.6). Whether the integration publishes anything else is [UNVERIFIED]. A missing topic is dropped silently (`deny_action = ignore`) and logged as `acl deny`, which V11 watches. Every client must connect to **`127.0.0.1`, not `localhost`**, because the broker binds IPv4 loopback only and `localhost` may resolve to `::1`.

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

### 7.5 The ufw rule set (revision 2; run on the hub; D5, D6, D16)

The syntax was checked against ufw 0.36.2's parser (`ufw/parser.py`: the full form `proto … from … port … to … port …`, `in on <iface>`, `comment`; `igmp` is an IPv4-only, portless protocol, `util.py:41-43`). It was **not executed** (§3.7).

**Fill the placeholders before pasting. Never paste a line that still has `<…>` in it.** To the shell, `<LAN_CIDR_1>` is an input redirection, not an argument. It fails with `cannot open LAN_CIDR_1`, or, if such a file exists, it silently creates a different rule (a source-port rule from any address) *(builder check)*. Fill them on the laptop, for example with `sed -e 's#<LAN_CIDR_1>#…#g' -e 's#<LAN_CIDR_2>#…#g'` on a copy outside any repo, then check with `grep -c '<' copy` (expected `0`).

**Expected output of each `ufw` line:**
- `Rule added`, `Rule added (v6)`, `Rules updated` or `Rules updated (v6)` (the last two when ufw is inactive);
- `Skipping adding existing rule` (the identical rule is already there);
- `Rule updated`: the same rule existed with a different comment or action, and was replaced, not duplicated.

Anything starting with `ERROR` is a fail. Every `<LAN_CIDR_n>` line is repeated once per network that P1f lists.

```sh
# B. Always, FIRST (D5)
sudo ufw allow 22/tcp comment 'W-18 ssh'
sudo ufw allow 443/tcp comment 'W-18 https, owner steer'
sudo ufw allow in on docker0 comment 'W-18 hub containers'
sudo ufw allow in on br-+ comment 'W-18 hub containers'
sudo ufw allow proto igmp from any to 224.0.0.0/4 comment 'W-18 IGMP'

# A. Defaults (D4, D16). UNCOMMENT exactly ONE routed line, per P1g:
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

# G. (Amendment 2) none: the two existing IPv4 8971 allows stay as they are (D19)
```
*(Amendment 2, D19)* There is no G line. The two IPv4 allows for 8971 (from `<LAN_CIDR_1>` and `<LAN_CIDR_2>`) already exist on the hub, are kept exactly as they are and are never deleted; there is no IPv6 8971 rule.
If P1e found a routed IPv6 prefix, add the C and E lines again with `<LAN6_CIDR>`. Not needed as user rules, because `before*.rules` already has them (§3.7): loopback, established, ICMP/ICMPv6, DHCP/DHCPv6 replies, and mDNS/SSDP **to** their multicast groups. The maintainer's existing rules (H11) overlap C and D. Keep them. A rule that matches one of ours apart from its comment is **replaced** (`Rule updated`). A rule written in a different form but with the same effect (for example, no `proto`) stays as a harmless duplicate. `sudo ufw status numbered` lists them all.

### 7.6 Guard script `/root/hub-fw/ufw-guard.sh` (D8, D2, D18; corrected in Amendment 1)

*(Amendment 1)* Changes from revision 2:
- `write_marker` (durable, checked) replaces the bare `touch`;
- `arm` takes the connection id, and every step in `arm` and `record` is checked (`|| return 1`);
- `confirm` refuses the arming connection, refuses no connection, and refuses incomplete persisted files (D8);
- `revert` counts a failed policy write and syncs the marker removal;
- new subcommands: `bootcheck` (D18) and `ssh-allow` (D2);
- `HUBFW_*` test overrides (sudo resets the environment on the hub, so the defaults always apply there).

*(fix wave 1)* Since Amendment 1:
- `start_timer` is split out of `arm`, and `boot` arms the timer first (S1);
- `open_input` runs first in `revert` (S3), and every ufw call is `timeout -k`;
- `enable` writes the SSH allow (S4);
- `confirm` checks the marker's boot id and tick, and compares the connection with the newest firewall-file mtime (S5);
- `bootcheck` retries, puts `ENABLED=yes` back, and reports a failed lift (S6, S2);
- `persisted_ok` covers `default/ufw` (S7).

```sh
#!/bin/sh
# ufw-guard.sh: W-18 lock-out safety net for the ufw snap on the hub. Run as root.
# Usage: sh /root/hub-fw/ufw-guard.sh enable|arm|confirm|revert|boot|bootcheck|ssh-allow|status
#   enable    record state, arm the revert timer, then `ufw --force enable` (ufw must be inactive)
#   arm       arm the revert timer only, before a risky edit on an ACTIVE ufw; then edit, then confirm
#   confirm   from an ssh connection opened AFTER the change (enforced): stop the timer, keep ufw as it is
#   revert    what the timer runs: ufw disable, legacy policies to what the system/Docker need (D16)
#   boot      run by hub-ufw-guard.service: re-arm the timer if a change was never confirmed
#   bootcheck run by hub-fw-lift.service after ufw.srv: lift the boot shield, or keep it and take ufw down (D18)
#   ssh-allow put the SSH allow into ufw's before.rules/before6.rules, atomically (D2)
# Never touches Docker's chains; never runs iptables-restore.
# Fix wave 1: boot arms the timer before the marker write (S1); revert opens INPUT before `ufw disable` (S3);
# enable writes the SSH allow first (S4); confirm wants a connection opened after the change and after the last
# edit of the firewall files (S5); bootcheck retries the load and never persists a disable (S6); persisted_ok
# checks default/ufw too (S7); bootcheck reports a shield that did not lift (S2); `timeout -k` on every ufw call.
# Fix wave 2: bootcheck opens legacy INPUT/OUTPUT before its retry's ufw call (R1).
# Amendment 1: every state write is checked and made durable (sync). POSIX suspends `set -e` inside a
# function called from `if`, `||` or `&&`, so each step that must not fail silently says `|| return 1`.
set -eu
umask 077
REVERT_SECONDS=600
DIR=${HUBFW_DIR:-/root/hub-fw}                  # HUBFW_* are test overrides; sudo resets them on the hub
UFW=${HUBFW_UFW:-/snap/bin/ufw}
ETC=${HUBFW_UFW_ETC:-/var/snap/ufw/current/etc}
SELF=${HUBFW_SELF:-$DIR/ufw-guard.sh}
SHIELD=${HUBFW_SHIELD:-$DIR/hub-fw-shield.sh}
PROC=${HUBFW_PROC:-/proc}
CONF=$ETC/ufw/ufw.conf
U=hub-ufw-revert

disk() { echo "ufw-guard: the disk is not taking writes: NOT changing anything" >&2; }

ufw_active() { timeout -k 5 60 "$UFW" status | grep -q '^Status: active'; }   # ufw's lock waits forever: bound it

loaded_ok() {   # before*.rules really loaded: ESTABLISHED accept present in both families
  iptables-legacy -S ufw-before-input 2>/dev/null | grep -q ESTABLISHED &&
    ip6tables-legacy -S ufw6-before-input 2>/dev/null | grep -q ESTABLISHED
}

ssh_live() {    # an SSH allow from any source is loaded in both families (before.rules or user rules)
  iptables-legacy -S 2>/dev/null | grep -Eq -- '^-A ufw-(before|user)-input -p tcp (-m tcp )?--dport 22 -j ACCEPT$' &&
    ip6tables-legacy -S 2>/dev/null | grep -Eq -- '^-A ufw6-(before|user)-input -p tcp (-m tcp )?--dport 22 -j ACCEPT$'
}

user_short() {  # a user rules file holds more rules than its loaded chain: that file did not load
  for fam in 4 6; do
    if [ "$fam" = 4 ]; then file=user.rules; c=ufw-user-input; b=iptables-legacy
    else file=user6.rules; c=ufw6-user-input; b=ip6tables-legacy; fi
    want=$(grep -c "^-A $c " "$ETC/ufw/$file" 2>/dev/null || true)
    have=$($b -S "$c" 2>/dev/null | grep -c '^-A ' || true)
    if [ "${have:-0}" -lt "${want:-0}" ]; then return 0; fi
  done
  return 1
}

last_line() { awk 'NF { l = $0 } END { print l }' "$1" 2>/dev/null || true; }

persisted_ok() {   # what the next boot loads: complete user rules files, a whole default/ufw, ENABLED=yes
  [ "$(last_line "$ETC/ufw/user.rules")" = COMMIT ] && [ "$(last_line "$ETC/ufw/user6.rules")" = COMMIT ] &&
    grep -qx 'ENABLED=yes' "$CONF" || return 1
  for k in IPV6 MANAGE_BUILTINS; do grep -q "^$k=" "$ETC/default/ufw" || return 1; done   # ufw-init aborts on an empty file
  for p in INPUT OUTPUT FORWARD; do grep -Eq "^DEFAULT_${p}_POLICY=\"(ACCEPT|DROP|REJECT)\"\$" "$ETC/default/ufw" || return 1; done
}

set_conf_disabled() { sed -i 's/^ENABLED=.*/ENABLED=no/' "$CONF" && sync; }   # so a reboot never reloads a bad set

record() {   # all four iptables views + ufw's config (a record only: never restored with iptables-restore)
  ts=$(date -u +%Y%m%dT%H%M%SZ)
  mkdir -p "$DIR/backup" || return 1
  iptables-save > "$DIR/backup/$ts.nft.v4" || return 1
  ip6tables-save > "$DIR/backup/$ts.nft.v6" || return 1
  iptables-legacy-save > "$DIR/backup/$ts.legacy.v4" || return 1
  ip6tables-legacy-save > "$DIR/backup/$ts.legacy.v6" || return 1
  cp -a "$ETC" "$DIR/backup/$ts.ufw-etc" || return 1
}

docker_fwd() {   # $1 = iptables-legacy-save | ip6tables-legacy-save. Docker's chains in that legacy table
  if "$1" | grep -q '^:DOCKER'; then echo DROP; else echo ACCEPT; fi   # => Docker set FORWARD DROP there
}

conn_id() {   # pid:starttime of the nearest sshd/sshd-session ancestor = this SSH connection; "none" without one
  pid=${HUBFW_PID:-$$}; n=0
  while [ "$n" -lt 64 ] && [ "$pid" -gt 1 ]; do
    line=$(cat "$PROC/$pid/stat" 2>/dev/null) || break
    comm=${line#*(}; comm=${comm%)*}; rest=${line##*) }
    # shellcheck disable=SC2086
    set -- $rest                          # $2 = ppid, $20 = starttime (fields 4 and 22 of /proc/PID/stat)
    case "$comm" in sshd|sshd-session) echo "$pid:${20}"; return 0 ;; esac
    pid=$2; n=$((n + 1))
  done
  echo none
}

boot_id() { cat "$PROC/sys/kernel/random/boot_id" 2>/dev/null || echo unknown; }
conn_epoch() {   # $1 = pid:starttime -> when that sshd process started, in seconds since the epoch
  bt=$(awk '$1 == "btime" { print $2 }' "$PROC/stat" 2>/dev/null) && [ -n "$bt" ] || return 1
  hz=$(getconf CLK_TCK 2>/dev/null || echo 100); echo $((bt + ${1#*:} / hz))
}
newest_change() {   # newest mtime among the files a firewall change writes, and the marker
  stat -c %Y "$CONF" "$ETC/default/ufw" "$ETC/ufw/user.rules" "$ETC/ufw/user6.rules" \
    "$ETC/ufw/before.rules" "$ETC/ufw/before6.rules" "$DIR/armed" 2>/dev/null | sort -n | tail -n 1
}
now_ticks() { awk -v t="$(getconf CLK_TCK 2>/dev/null || echo 100)" '{ printf "%d\n", $1 * t }' "$PROC/uptime"; }   # same clock as /proc/PID/stat field 22

write_marker() {   # $1 = connection id. Durable: temp file, sync, rename, sync, read back
  { printf 'conn=%s\nboot-id=%s\narmed-ticks=%s\narmed-at=%s\n' "$1" "$(boot_id)" "$(now_ticks)" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$DIR/.armed.tmp" &&
      sync && mv -f "$DIR/.armed.tmp" "$DIR/armed" && sync && grep -qx "conn=$1" "$DIR/armed"; } ||
    { rm -f "$DIR/.armed.tmp"; disk; return 1; }
}

start_timer() {   # --no-block: never waits on boot ordering; RemainAfterElapse=no: a fired timer is not "active"
  systemctl stop "$U.timer" "$U.service" 2>/dev/null || true
  systemctl reset-failed "$U.timer" "$U.service" 2>/dev/null || true
  systemd-run --no-block --unit="$U" --on-active="$REVERT_SECONDS" \
    --timer-property=DefaultDependencies=no --timer-property=RemainAfterElapse=no \
    /bin/sh "$SELF" revert || return 1
  sleep 1
  systemctl is-active --quiet "$U.timer"
}

arm() {   # $1 = connection id. The marker is on disk BEFORE the timer and the change (D8)
  write_marker "$1" || return 1
  start_timer || return 1
}

open_input() {   # legacy INPUT/OUTPUT to ACCEPT, without ufw: SSH must not wait on a ufw that may hang in disk I/O
  for f in iptables-legacy ip6tables-legacy; do
    $f -P INPUT ACCEPT || ok=no; $f -P OUTPUT ACCEPT || ok=no
  done
}

revert() {
  ok=yes
  open_input                                          # S3: first, so a `ufw disable` stuck in disk I/O cannot keep SSH closed
  if ! timeout -k 5 120 "$UFW" disable; then
    ok=no; set_conf_disabled || true
    echo "ufw-guard: 'ufw disable' FAILED: set ENABLED=no by hand, forcing the policies" >&2
  fi
  open_input                                          # again, whatever ufw did
  p4=$(docker_fwd iptables-legacy-save); p6=$(docker_fwd ip6tables-legacy-save)   # D16: ufw disable leaves ACCEPT
  iptables-legacy -P FORWARD "$p4" || ok=no; ip6tables-legacy -P FORWARD "$p6" || ok=no
  if [ "$ok" = yes ] && rm -f "$DIR/armed" && sync; then
    echo "reverted: ufw disabled, legacy INPUT/OUTPUT ACCEPT, FORWARD v4=$p4 v6=$p6"
  else   # keep the marker: the boot guard re-arms another revert after a reboot
    echo "PARTLY reverted: policies forced open where possible (FORWARD v4=$p4 v6=$p6), ENABLED=no; ufw's chains may remain. Check: status" >&2
    return 1
  fi
}

ssh_allow_one() {   # $1 = before.rules | before6.rules, $2 = ufw | ufw6. Atomic: temp file in the same dir, sync, rename
  f=$ETC/ufw/$1; tmp=$ETC/ufw/.$1.w18
  rule="-A $2-before-input -p tcp --dport 22 -j ACCEPT"
  anchor="-A $2-before-input -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT"
  if grep -qxF -- "$rule" "$f"; then echo "$1: already present"; return 0; fi
  grep -qxF -- "$anchor" "$f" || { echo "ufw-guard: $1 has no ESTABLISHED anchor line: NOT editing" >&2; return 1; }
  { awk -v a="$anchor" -v r="$rule" '{ print } $0 == a { print "# W-18: ssh from any source (ufw-guard.sh ssh-allow)"; print r }' "$f" > "$tmp" &&
      chmod --reference="$f" "$tmp" && sync "$tmp" && mv -f "$tmp" "$f" && sync; } ||
    { rm -f "$tmp"; echo "ufw-guard: could not write $1 (disk not taking writes?): unchanged" >&2; return 1; }
  echo "$1: ssh allow written"
}

case "${1:-}" in
  enable)
    if ufw_active; then echo "ufw-guard: ufw is already active: use 'arm' before a risky edit" >&2; exit 1; fi
    record || { disk; exit 1; }
    ssh_allow_one before.rules ufw > /dev/null && ssh_allow_one before6.rules ufw6 > /dev/null ||
      { echo "ufw-guard: the SSH allow could not be written into before*.rules: NOT enabling" >&2; exit 1; }   # S4, D2
    set_conf_disabled || { disk; exit 1; }   # ENABLED=no first, so ufw reports a failed start instead of hiding it
    if ! arm "$(conn_id)"; then rm -f "$DIR/armed"; echo "ufw-guard: revert timer did not start: NOT enabling" >&2; exit 1; fi
    if timeout -k 5 120 "$UFW" --force enable && loaded_ok; then
      echo "ENABLED. ufw is disabled again in ${REVERT_SECONDS}s unless confirmed from a NEW ssh session: sudo sh $DIR/ufw-guard.sh confirm"
    else
      echo "ufw-guard: 'ufw enable' FAILED or its base rules did not load: reverting now" >&2
      revert || true; systemctl stop "$U.timer" 2>/dev/null || true; exit 1
    fi ;;
  arm)
    if ! ufw_active; then echo "ufw-guard: ufw is not active: use 'enable'" >&2; exit 1; fi
    record || { disk; exit 1; }
    if ! arm "$(conn_id)"; then rm -f "$DIR/armed"; echo "ufw-guard: revert timer did not start: do NOT make the edit" >&2; exit 1; fi
    echo "ARMED. Make the edit now; ufw is disabled in ${REVERT_SECONDS}s unless confirmed from a NEW ssh session" ;;
  confirm)
    if ! systemctl is-active --quiet "$U.timer"; then
      if ufw_active; then
        echo "ufw-guard: NO revert timer, ufw is ACTIVE: never armed, or arming failed (journalctl -b -u hub-ufw-guard). Nothing to confirm." >&2
      else
        echo "ufw-guard: NO revert timer, ufw is DISABLED: the revert already ran. Check: status" >&2
      fi
      exit 1
    fi
    ufw_active || { echo "ufw-guard: ufw is not active: not confirming; let the timer revert" >&2; exit 1; }
    loaded_ok || { echo "ufw-guard: ufw's base rules (ESTABLISHED) are missing: not confirming; let the timer revert" >&2; exit 1; }
    me=$(conn_id)
    if [ "$me" = none ]; then echo "ufw-guard: not from an SSH connection: confirm from a NEW ssh connection" >&2; exit 1; fi
    m_boot=$(sed -n 's/^boot-id=//p' "$DIR/armed" 2>/dev/null || true)
    m_ticks=$(sed -n 's/^armed-ticks=//p' "$DIR/armed" 2>/dev/null || true)
    case "$m_ticks" in ''|*[!0-9]*)
      echo "ufw-guard: the marker does not say when the change was made: not confirming; let the timer revert" >&2; exit 1 ;; esac
    if [ -z "$m_boot" ]; then echo "ufw-guard: the marker has no boot id: not confirming; let the timer revert" >&2; exit 1; fi
    if [ "$m_boot" = "$(boot_id)" ] && [ "${me#*:}" -le "$m_ticks" ]; then   # same boot: the connection must be younger than the change
      echo "ufw-guard: this SSH connection was opened before the change (the arming one, or a channel of it): open a NEW one (ssh -o ControlMaster=no -o ControlPath=none)" >&2
      exit 1
    fi
    if ce=$(conn_epoch "$me") && nc=$(newest_change) && [ -n "$nc" ] && [ "$ce" -gt "$nc" ]; then :; else   # and after the last edit
      echo "ufw-guard: this SSH connection is older than the last firewall change: open a NEW one (ssh -o ControlMaster=no -o ControlPath=none)" >&2
      exit 1
    fi
    sync
    persisted_ok || { echo "ufw-guard: persisted rules incomplete (user*.rules without COMMIT, ENABLED not yes, or default/ufw cut short): not confirming; let the timer revert" >&2; exit 1; }
    systemctl stop "$U.timer"
    if [ -e "$DIR/armed" ] && ufw_active; then   # the timer did not fire between the checks and the stop
      if rm -f "$DIR/armed" && sync; then echo "confirmed: revert timer stopped, ufw stays as it is"
      else echo "ufw-guard: marker could not be removed: the next boot will arm a revert" >&2; exit 1; fi
    else
      echo "ufw-guard: the revert fired while confirming: ufw is DISABLED. Check: status" >&2; exit 1
    fi ;;
  revert) revert ;;
  boot)   # S1: the timer first; the marker rewrite is best effort (a disk that takes no writes must not stop the revert)
    if [ -e "$DIR/armed" ]; then
      start_timer || { echo "ufw-guard: arming FAILED at boot" >&2; exit 1; }
      write_marker boot 2> /dev/null ||
        echo "ufw-guard: revert timer armed, but the marker could not be rewritten (disk not taking writes?); confirm still works: the boot id changed" >&2
    fi ;;
  bootcheck)   # D18: runs after ufw.srv at every boot
    if ! grep -q '^ENABLED=' "$CONF" 2>/dev/null; then
      echo "ufw-guard: bootcheck: ufw.conf has no ENABLED line (ufw absent or file damaged): lifting the shield" >&2
      sh "$SHIELD" lift || { echo "ufw-guard: bootcheck: shield NOT lifted: SSH only" >&2; exit 1; }; exit 0
    fi
    if ! grep -qx 'ENABLED=yes' "$CONF"; then echo "bootcheck: ufw off: lifting the shield"
      sh "$SHIELD" lift || { echo "ufw-guard: bootcheck: shield NOT lifted: SSH only" >&2; exit 1; }; exit 0; fi
    if ! loaded_ok || ! ssh_live; then   # S6: one retry first (ufw's bin/srv skips the start on its first run after a refresh)
      echo "ufw-guard: bootcheck: ufw is on but its base rules or its SSH allow did not load: retrying the load once" >&2
      ok=yes; open_input   # R1: SSH first: the retry's ufw call takes a lock file on the disk and may hang (H16); a full load sets the policies back
      timeout -k 5 120 "$UFW" --force enable > /dev/null 2>&1 || true   # already ENABLED: ufw writes no conf; loads only if nothing is loaded
    fi
    if ! loaded_ok || ! ssh_live; then
      echo "ufw-guard: bootcheck: still not loaded: taking ufw down for this boot, SHIELD KEPT: SSH only" >&2
      revert || true
      sed -i 's/^ENABLED=.*/ENABLED=yes/' "$CONF" && sync ||   # S6: not persisted: the next boot tries again, behind the shield
        echo "ufw-guard: bootcheck: could not restore ENABLED=yes: the next boot comes up with ufw off" >&2
      exit 1
    fi
    sh "$SHIELD" lift || { echo "ufw-guard: bootcheck: shield NOT lifted: SSH only" >&2; exit 1; }
    if user_short; then
      echo "ufw-guard: bootcheck: user rules NOT loaded: LAN holes closed, SSH open (repair: arm, sudo ufw reload, confirm)" >&2; exit 1
    fi
    echo "bootcheck: ok: ufw loaded with SSH allowed; shield lifted" ;;
  ssh-allow)
    ssh_allow_one before.rules ufw || exit 1
    ssh_allow_one before6.rules ufw6 || exit 1
    echo "ssh-allow: takes effect at the next ufw start (sudo ufw reload under arm, or boot)" ;;
  status)
    timeout -k 5 60 "$UFW" status verbose || true
    echo "== legacy policies"; iptables-legacy -S | grep '^-P' || true; ip6tables-legacy -S | grep '^-P' || true
    if loaded_ok; then echo "base rules: loaded"; else echo "base rules: NOT loaded"; fi
    if ssh_live; then echo "ssh allow: loaded"; else echo "ssh allow: NOT loaded"; fi
    sh "$SHIELD" status 2>/dev/null || echo "shield: unknown"
    systemctl list-timers --all --no-pager "$U.timer" 2>/dev/null || true
    if [ -e "$DIR/armed" ]; then echo "armed marker: present ($(head -n 1 "$DIR/armed"))"; else echo "armed marker: absent"; fi ;;
  *) echo "usage: $0 enable|arm|confirm|revert|boot|bootcheck|ssh-allow|status" >&2; exit 2 ;;
esac
```
*(Amendment 1)* [VERIFIED in the plan session, not on the hub. `sh -n` (dash) and `shellcheck --severity=warning -s sh` are clean. It was smoke-tested against throwaway stubs (`ufw`, `systemctl`, `systemd-run`, `sync`, an iptables emulator, a fake `/proc`):
- `enable` writes and syncs the marker (`conn=<pid>:<start>`) before `systemd-run`, and before `ufw --force enable`;
- the fired timer reverts and removes the marker;
- `confirm` from the arming connection is refused, and from another one it succeeds;
- `boot` after a lost timer re-arms with `conn=boot`;
- a truncated `user.rules` makes `confirm` refuse;
- `bootcheck` with ufw's base rules missing reverts and does not lift the shield, and with a sane ufw it lifts it;
- `ssh-allow` adds exactly the comment and the rule after the anchor, and a second run says `already present`;
- `arm` on a directory that takes no writes refuses before any `systemd-run`.

The full stub suites and the mutants are the plan's Tasks 1 and 2.]

*(fix wave 1)* [VERIFIED in the plan session, not on the hub: the plan's own Task 1 and Task 2 suites, with the plan's stubs, against exactly this code: **153 checks ok**. Every fix-wave check (S1–S7) was first run red against the Amendment 1 code (29 red), then green. **25 of 25 mutants killed** (`tests/hub/lockdown-guard.mutate.sh`), each after a passing baseline.]
*(fix wave 2)* [VERIFIED in the plan session: R1's two order checks (B2, B3) were red on the fix-wave-1 code, then green. Now **157 checks ok** (with X6's check that a successful retry ends with `INPUT DROP`) and **26 of 26 mutants killed** (new M56 restores the old order).]

*(Revision 2 note, kept for its mutants:)* [VERIFIED in this session, against stubbed `ufw`, `systemctl`, `systemd-run` and `iptables*`, not on the hub. `sh -n` and `shellcheck` are clean. After the builder check, the script does the following:
- enable then confirm works, and the marker and the timer are gone afterwards;
- `enable` first sets `ENABLED=no`, so a stale `ENABLED=yes` cannot hide a failed start;
- `enable` reverts at once if the base rules (ESTABLISHED) did not load, and stops the timer;
- `confirm` refuses when the base rules are missing, refuses with no timer (with separate messages for "ufw active, never armed" and "revert already ran"), and refuses if the revert fires between its checks and stopping the timer;
- `revert` with a failing `ufw disable` sets `ENABLED=no` by hand, forces the policies open, **keeps** the marker and exits 1;
- `revert` sets FORWARD per D16 (DROP with legacy `:DOCKER` chains, ACCEPT without);
- `boot` exits 1 when arming fails;
- no timer means no `enable`.

Mutation tests: each of these makes its case fail as it should:
- removing confirm's timer check;
- enabling before arming;
- inverting `docker_fwd`;
- removing confirm's base-rules check;
- removing the `ENABLED=no` fallback in `revert`.]

### 7.7 Boot-guard unit `/etc/systemd/system/hub-ufw-guard.service` (D8)

```ini
[Unit]
Description=W-18 ufw lock-out guard: re-arm the revert timer after an unconfirmed change
ConditionPathExists=/root/hub-fw/armed
ConditionPathExists=/root/hub-fw/ufw-guard.sh

[Service]
Type=oneshot
TimeoutStartSec=30s
ExecStart=/bin/sh /root/hub-fw/ufw-guard.sh boot

[Install]
WantedBy=multi-user.target
```
It has default dependencies, so it runs after `basic.target`. `systemd-run --no-block` cannot wait on boot ordering. Without the marker, the unit is skipped, so it can stay enabled for good. The revert runs 600 s after this unit starts, when `/snap/bin/ufw` is long available [UNVERIFIED on the hub: rehearsed in U6].

### 7.8 Boot shield `/root/hub-fw/hub-fw-shield.sh` and its two units (D18, Amendment 1)

```sh
#!/bin/sh
# hub-fw-shield.sh: W-18 boot shield (D18). Run as root by hub-fw-shield.service, before the network.
# Usage: sh /root/hub-fw/hub-fw-shield.sh shield|lift|status
# ONE chain per family (HUB-BOOT) and ONE jump at the top of INPUT, in the base's front end (nf_tables).
# Allows only: loopback, ESTABLISHED/RELATED, ICMPv6 (v6), DHCP/DHCPv6 replies, TCP 22 from any source.
# Never flushes INPUT, never changes a policy, never touches DOCKER*, FORWARD, nat, raw or ufw's legacy chains.
# Fix wave 1: lift fails (rc 1) while a jump is left (S2); an existing jump counts only with a whole chain (N6).
set -eu
C=HUB-BOOT
v4() { iptables -w "$@"; }
v6() { ip6tables -w "$@"; }

build() {   # $1 = v4 | v6. The jump goes in only after the chain is complete and verified.
  f=$1
  if $f -C INPUT -j "$C" 2>/dev/null && $f -S "$C" | grep -q -- '--dport 22 -j ACCEPT$' &&
    [ "$($f -S "$C" | tail -n 1)" = "-A $C -j DROP" ]; then return 0; fi   # N6: an existing jump counts only with a whole chain
  $f -N "$C" 2>/dev/null || true
  $f -F "$C"
  $f -A "$C" -i lo -j ACCEPT
  $f -A "$C" -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
  if [ "$f" = v6 ]; then
    $f -A "$C" -p ipv6-icmp -j ACCEPT
    $f -A "$C" -s fe80::/10 -p udp --sport 547 --dport 546 -j ACCEPT
  else
    $f -A "$C" -p udp --sport 67 --dport 68 -j ACCEPT
  fi
  $f -A "$C" -p tcp --dport 22 -j ACCEPT
  $f -A "$C" -j DROP
  $f -S "$C" | grep -q -- '--dport 22 -j ACCEPT$'
  [ "$($f -S "$C" | tail -n 1)" = "-A $C -j DROP" ]
  $f -C INPUT -j "$C" 2>/dev/null || $f -I INPUT 1 -j "$C"
}

lift() {
  rc=0
  for f in v4 v6; do
    while $f -D INPUT -j "$C" 2>/dev/null; do :; done
    if $f -C INPUT -j "$C" 2>/dev/null; then
      echo "hub-fw-shield: $f jump could NOT be removed: shield still up" >&2; rc=1; continue
    fi
    $f -F "$C" 2>/dev/null || true
    $f -X "$C" 2>/dev/null || true
  done
  if [ "$rc" = 0 ]; then echo "shield lifted"; fi
  return "$rc"
}

case "${1:-}" in
  shield) build v4; build v6; echo "shield up: SSH, DHCP, ICMPv6, loopback and established only" ;;
  lift)   lift ;;
  status) for f in v4 v6; do if $f -C INPUT -j "$C" 2>/dev/null; then echo "shield $f: up"; else echo "shield $f: down"; fi; done ;;
  *) echo "usage: $0 shield|lift|status" >&2; exit 2 ;;
esac
```
[VERIFIED in the plan session, not on the hub. `sh -n` and shellcheck are clean. Against an iptables emulator with a write failure injected after each of its 17 writes, no run ever left a jump to a chain that drops before it accepts SSH. A complete run builds the chains shown in D18, a second run adds no second jump, and `lift` removes only `HUB-BOOT` and its jump, keeping other `INPUT` rules.]
*(fix wave 1)* [VERIFIED in the plan session: the plan's Task 3 suite against exactly this code, **65 checks ok**: S2's failed lift (red on the Amendment 1 code first), N6's rebuild behind a live jump, and the failure invariant at all 18 points. **6 of 6 mutants killed.** Not run on the hub.]

`/etc/systemd/system/hub-fw-shield.service`:
```ini
[Unit]
Description=W-18 boot shield: SSH-only until ufw has loaded
DefaultDependencies=no
Wants=network-pre.target
After=systemd-modules-load.service local-fs.target
Before=network-pre.target shutdown.target
Conflicts=shutdown.target
ConditionPathExists=/root/hub-fw/hub-fw-shield.sh

[Service]
Type=oneshot
RemainAfterExit=yes
TimeoutStartSec=30s
ExecStart=/bin/sh /root/hub-fw/hub-fw-shield.sh shield

[Install]
WantedBy=multi-user.target
```

`/etc/systemd/system/hub-fw-lift.service`:
```ini
[Unit]
Description=W-18 boot check: ufw loaded with SSH allowed, then lift the boot shield
After=snap.ufw.srv.service hub-fw-shield.service
ConditionPathExists=/root/hub-fw/ufw-guard.sh

[Service]
Type=oneshot
TimeoutStartSec=300s
ExecStart=/bin/sh /root/hub-fw/ufw-guard.sh bootcheck

[Install]
WantedBy=multi-user.target
```
`After=snap.ufw.srv.service` waits for ufw's oneshot to finish when both are in the boot transaction. If ufw's unit is absent, the check runs at once and sees `ENABLED` as it is on disk. `TimeoutStartSec=300s` bounds it (fix wave 1: the S6 retry plus a revert can exceed 180 s); a timeout leaves the shield up (SSH only, D18) [UNVERIFIED on the hub: U6 rehearses it].

---

## 8. Operator runbook

*(fix wave 1, S11)* **A maintainer-only step never runs from a Chim card or a `!` command.** Both print into an agent's transcript. That covers P0 (recovery keys), B1 (the password generator), every step that types a password (B2, B6) and the editor steps. These run only in the maintainer's own terminal, `ssh -t -o ControlMaster=no -o ControlPath=none <HUB_SSH>`, and never through the orchestrator's master.

Who runs what: **P** steps are read-only, and the orchestrator may run them over its SSH master, **except P0, which is the maintainer's alone** (the `sudo` reads change nothing). **B**, **U** (and fallback **F**) steps change the hub and need **the maintainer's direct go** at the hub. *Revision 2:* U0 is the exception only in urgency, not in authority: it still needs the maintainer's go. Every command is in a code block, so copy it from there (*builder check*: commands inside table cells carried markdown escapes).

**A "new SSH session" means a fresh TCP connection.** If the laptop's SSH config multiplexes (ControlMaster/ControlPersist, as the orchestrator's master does), a plain `ssh` reuses the old connection and proves nothing. Always open the proof session with:
```sh
ssh -o ControlMaster=no -o ControlPath=none <HUB_SSH>
```

### 8.1 Preflight (read-only)

**P0. Recovery readiness** *(builder check)*. **The maintainer only, at their own terminal.** It prints the disk recovery key, which must never reach an agent's transcript *(revision 2 builder check)*. Find out whether the data partition is encrypted and whether a console login exists. R1's last-resort disk route depends on both.
```sh
sudo snap recovery --show-keys 2>&1 | head -3     # keys shown => FDE is on: store them in the maintainer's password manager
grep -c . /var/lib/extrausers/shadow 2>/dev/null   # >0 => some local user exists; whether it has a console password is the maintainer's to know
```

**P1a. Who owns each port** (fills the Owner column in §6 for 3000, 18555 and the two UDP ports; amend §6 if any owner differs):
```sh
sudo ss -ltnup
```

**P1b. Tools and front end.** All paths must print. `iptables -V` is expected to say `(nf_tables)` (H2). That is fine, because the script uses only this front end (§3.2). The `-legacy-save` tools are only used to read the legacy view.
```sh
command -v iptables ip6tables iptables-save ip6tables-save iptables-legacy iptables-legacy-save ip6tables-legacy ip6tables-legacy-save systemd-run timeout
sudo iptables -V; sudo ip6tables -V
```

**P1c. Baseline**, kept in a root-only persistent place, because a 24 h inventory may span a reboot:
```sh
sudo install -d -m 0700 /root/hub-fw
sudo sh -c 'cd /root/hub-fw && iptables-save > pre.nft.v4 && ip6tables-save > pre.nft.v6 && iptables-legacy-save > pre.legacy.v4 && ip6tables-legacy-save > pre.legacy.v6'
sudo grep -c '^:DOCKER' /root/hub-fw/pre.nft.v4 /root/hub-fw/pre.legacy.v4      # record which view holds Docker's chains
sudo grep -E '^-A INPUT' /root/hub-fw/pre.*.v4 /root/hub-fw/pre.*.v6 | grep -v -E -- '-j ufw6?-'   # expected: nothing besides ufw's jumps
```
Record which backend shows `:DOCKER` chains (expected ≥ 1 in exactly one view while Docker runs, or 0 in both if Docker uses its native nftables). **Zero in the nft view is not a stop on its own**, because the design does not depend on the backend (§3.2). *Revision 2:* ufw is on now (H11), so the legacy view shows ufw's own `-A INPUT -j ufw-…` jumps; those are expected and filtered out. If **any other** `-A INPUT` line exists in **either** backend, **stop** and add its ports to §6. A DROP in one backend applies whatever the other accepts.

**P1d. Docker-published LAN ports** (these bypass INPUT, D7):
```sh
sudo grep -h -E '^-A DOCKER .*DNAT' /root/hub-fw/pre.nft.v4 /root/hub-fw/pre.legacy.v4 | grep -v -- '-d 127\.'
```
Expected: nothing. Loopback publishes (`-d 127.0.0.1/32`) are filtered out, because they cannot be reached from the LAN anyway. Any line left is a LAN-published port: add it to §6 and **stop** (filtering it in DOCKER-USER is a follow-up).

**P1e. IPv6 prefix** (a global or ULA address means put that prefix in `LAN6`):
```sh
ip -6 addr show scope global
```

**P1f. Every home IPv4 network** *(revision 2: the LAN is more than one network, H14)*. The hub's own route shows **only `<LAN_CIDR_1>`**. Read it from the default-route interface, so the Docker bridges do not show up:
```sh
ip -4 route show scope link dev "$(ip -4 route show default | awk '{print $5; exit}')"
```
The other networks (`<LAN_CIDR_2>` for the Wi-Fi the laptop and phones use, plus any guest or IoT network) **cannot be seen from the hub**. Get them from the router's LAN/DHCP settings or from the maintainer, the owner. Never assume a single network. Write the list down: each network gets its own C and E lines in §7.5, and its own V4 run. *(Amendment 2)* No network gets a G line: the ufw path adds no 8971 rule (D19). If the list has more than the two home networks, stop and ask the maintainer whether 8971 should be reachable from the new one, before U3 and F1 (D19, point 4). Discovery (D) is for `<LAN_CIDR_1>` only.

**P1g. ufw state and Docker's backend** *(revision 2; read-only)*:
```sh
sudo ufw status verbose
sudo ufw status numbered
sudo iptables-legacy -S | grep '^-P'; sudo ip6tables-legacy -S | grep '^-P'
sudo iptables-legacy-save | grep -c '^:DOCKER'; sudo iptables-save | grep -c '^:DOCKER'
sudo grep -cE '^(IPV6|MANAGE_BUILTINS|DEFAULT_(INPUT|OUTPUT|FORWARD)_POLICY)=' /var/snap/ufw/current/etc/default/ufw   # fix wave 1, S7: expected 5
```
Record:
- **SSH.** If no rule allows `22/tcp` from anywhere, only SSH sessions that are already open survive, and every new SSH connection, from any network, is dropped. U0 fixes it at once.
- **Routed default vs D16.**
  - The legacy `:DOCKER` count is `0` (case A) and `Default:` shows `deny (routed)`: the legacy `FORWARD DROP` is **already dropping** new connections from bridge containers. U3 sets `allow routed` under the guard.
  - The count is `> 0` (case B): `deny (routed)` is right.
  - Both counts are `0` while Docker runs: Docker uses its native nftables or has no bridge network. Treat it as case A.
- **Which networks the maintainer's rules cover.** Compare them with the P1f list. U0 adds what is missing for 8123.

**P1h. Kernel matches, sysctls and interfaces for ufw** *(revision 2; read-only)*:
```sh
k=/lib/modules/$(uname -r); for m in xt_conntrack xt_addrtype xt_limit xt_LOG xt_tcpudp xt_hl ip6t_rt ipt_REJECT ip6t_REJECT; do if grep -q "/$m\.ko" "$k/modules.builtin" "$k/modules.dep" 2>/dev/null; then echo "$m ok"; else echo "$m MISSING"; fi; done
sudo iptables-legacy -S ufw-before-input | grep -c ESTABLISHED; sudo ip6tables-legacy -S ufw6-before-input | grep -c -e ESTABLISHED -e hl-eq
sysctl net.ipv4.conf.all.rp_filter net.ipv4.conf.default.rp_filter
ip -4 -br addr show | grep -v -E '^(lo|docker|br-|veth)'
```
Expected:
- All nine `ok`. `ip6t_hl` is only an alias of `xt_hl` on current kernels, so the check names `xt_hl` *(builder check)*. `ipt_REJECT`/`ip6t_REJECT` are needed by the shipped `user*.rules`.
- **Both counts above 0.** That is the runtime proof that ufw's base rules really loaded. ufw is already on, and the maintainer enabled it from the command line, so a load error would have gone to their terminal, not to a log.

**Any `MISSING` or a count of 0 means switching to the fallback** (§8.4), which does not use `addrtype`, `rt` or `hl`. If more than one interface listed has an address in a home network, apply D17 in U3.

**P1i. The shape of the SSH allow** *(Amendment 1; read-only)*. The boot check (D18) recognises the SSH allow by its line in the legacy view:
```sh
sudo iptables-legacy -S | grep -E -- '--dport 22 '; sudo ip6tables-legacy -S | grep -E -- '--dport 22 '
```
Expected: at least one `-A ufw-user-input -p tcp -m tcp --dport 22 -j ACCEPT` line, and one `-A ufw6-user-input …` line for v6, each with no `-s`. If the hub prints a different shape, **stop**: the boot check's `ssh_live` pattern (§7.6) must be adjusted to it first, or every boot would keep the shield and take ufw down.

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

**B1. Generate one password per account at the hub** (*the maintainer only, at their own terminal, never from a card*, S11): Frigate, HA, the probe, and node-red/zwave only if P2 said so. Run the line once per account and keep the results in the maintainer's password manager:
```sh
head -c 24 /dev/urandom | base64 | tr -dc 'A-Za-z0-9'; echo
```

**B2. Lock the password file down, then fill it.** In the editor, pick `nanomq_pwd.conf` and replace the stock pairs with the §7.4 lines **plus** the probe line `"<MQTT_USER_PROBE>": "<MQTT_PASSWORD_PROBE>"`, using the maintainer's values. Saving restarts the broker. Auth is still off at this point, so the restart is harmless.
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

**B7. Clients.** HA: the HA project (or the maintainer in HA › Settings › Devices & services › MQTT) uses broker `127.0.0.1`, port 1883, and `<MQTT_USER_HA>`. Frigate: W-15 F2 with `host: 127.0.0.1` and `<MQTT_USER_FRIGATE>`. Expected: HA's MQTT integration shows connected. Rollback: remove HA's MQTT entry.

### 8.3 Firewall (A) with the ufw snap (preferred, revision 2)

Keep session **S1** open on the hub throughout. Session **S2** is the fresh-connection proof (the command at the top of §8). ufw is **already active** (H11). U3 covers that state and the inactive one (after a revert).

**Status on the hub per H15 (~18:35 CET, 2026-11-13).** The maintainer applies every step; this list only records what is already in place.

| Step | Status |
|---|---|
| P1g | **done** by the orchestrator (read-only), results in H15. Case A, so the routed default must become `allow` |
| P1h | **remaining** (kernel matches and the runtime ESTABLISHED check) |
| U0, 22/tcp | **done**: the maintainer's `22/tcp` rule covers every source, IPv4 and IPv6 |
| U0, 8123 from `<LAN_CIDR_2>` | **remaining**: it is being blocked now (H15) |
| U1, U2 (guard + boot unit; *Amendment 1:* + shield and lift units) | **remaining** |
| U3, §7.5 B | partly done: `22/tcp` and `443/tcp` are in; **remaining**: `in on docker0`, `in on br-+` and the IGMP rule |
| U3, §7.5 A | partly done: `deny incoming` and `allow outgoing` are in place; **remaining**: `ufw default allow routed` (case A) and `ufw logging low` (unconfirmed) |
| U3, §7.5 C | partly done: 8123 from `<LAN_CIDR_1>` (IPv4) is in; **remaining**: 8123 from `<LAN_CIDR_2>` (also U0) and from `fe80::/10` |
| U3, §7.5 D | partly done: `5353/udp` and `1900/udp` from `<LAN_CIDR_1>` are in; **remaining**: SSDP replies (source port 1900) and the two `fe80::/10` lines |
| U3, §7.5 E, F | per Q3 and Q1: **not started** |
| 8971 *(Amendment 2: a 22 Nov fact, after H15)* | done: the two IPv4 allows from `<LAN_CIDR_1>` and `<LAN_CIDR_2>` (22 Nov, the maintainer's instruction); kept as they are, no step changes them (D19) |
| U4, U5, U6 | **remaining** (confirm, V-checks, reboot rehearsal) |

Because ufw went on without the guard, the first change made **under** the guard (U3 `arm`) is the first point at which a bad edit can be recovered automatically. Adding the 8123 rule for `<LAN_CIDR_2>` (U0) is safe without it.

**U0. Urgent fixes, only if P1g found them.** Adding an allow rule cannot lock anyone out, so these run at once, without the guard:
```sh
sudo ufw allow 22/tcp comment 'W-18 ssh'
sudo ufw allow proto tcp from <LAN_CIDR_2> to any port 8123 comment 'W-18 HA UI'
```
Run the 22 line **every time**: re-running it is a no-op (`Skipping adding existing rule`), and a 22 rule limited to one network is not enough *(builder check)*. Repeat the second line for each network from P1f that the maintainer's rules miss. Rollback: `sudo ufw delete allow proto tcp from <LAN_CIDR_2> to any port 8123` (never delete the 22 rule). The routed-default fix changes a default, so it waits for U3, where the guard is armed.

**U1. Copy the guard, the shield and the three units over** (on the laptop, outside any repo). Save:
- §7.6 as `ufw-guard.sh` and §7.7 as `hub-ufw-guard.service`;
- *(Amendment 1)* §7.8 as `hub-fw-shield.sh`, `hub-fw-shield.service` and `hub-fw-lift.service`.

Then:
```sh
sh -n ufw-guard.sh && sh -n hub-fw-shield.sh && for f in ufw-guard.sh hub-fw-shield.sh hub-ufw-guard.service hub-fw-shield.service hub-fw-lift.service; do ssh <HUB_SSH> "cat > $f" < "$f" || { echo "copy of $f FAILED"; break; }; done
```

**U2. Install them, and keep a copy of ufw's config as it is now** (on the hub):
```sh
sudo install -d -m 0700 /root/hub-fw && for f in ufw-guard.sh hub-fw-shield.sh; do sudo install -m 0700 ~/$f /root/hub-fw/$f && rm ~/$f; done
for u in hub-ufw-guard hub-fw-shield hub-fw-lift; do sudo install -m 0644 ~/$u.service /etc/systemd/system/$u.service && rm ~/$u.service; done
sudo systemctl daemon-reload && sudo systemctl enable hub-ufw-guard.service hub-fw-shield.service hub-fw-lift.service
sudo cp -a /var/snap/ufw/current/etc /root/hub-fw/ufw-etc.pre-w18 && sync     # fix wave 1, N8: on disk before anything depends on it
sudo sh /root/hub-fw/ufw-guard.sh status          # expected: ufw status, legacy policies, "shield v4: down", "shield v6: down", "armed marker: absent"
```
*(Amendment 1)* Enabling the shield and lift units changes nothing until the next boot. U6 is their first real run.
Rollback:
```sh
sudo systemctl disable hub-ufw-guard.service hub-fw-shield.service hub-fw-lift.service && sudo rm /etc/systemd/system/hub-ufw-guard.service /etc/systemd/system/hub-fw-shield.service /etc/systemd/system/hub-fw-lift.service /root/hub-fw/ufw-guard.sh /root/hub-fw/hub-fw-shield.sh && sudo systemctl daemon-reload
```

**U3. Arm, then apply §7.5** (in S1). Run P1a again first, and put any new listener into §6.

*If `sudo ufw status` says `active`* (the case now):
```sh
sudo ss -ltnup
sudo sh /root/hub-fw/ufw-guard.sh arm
```
Expected: `ARMED. …`. Within the window, run §7.5 B, A, C, D and E in that order: B first, then A with exactly one routed line uncommented per D16/P1g, and E only if Q3 = 1. F is only for Q1 = 2. *(Amendment 2)* There is no G: never add, change or delete an 8971 rule (D19). If D17 applies (two interfaces in a home network), also put the system's own `rp_filter` back:
```sh
sudo sed -i -E 's@^(net/ipv4/conf/(all|default)/rp_filter=1)@#\1@' /var/snap/ufw/current/etc/ufw/sysctl.conf
sudo systemctl restart systemd-sysctl
```
After that, ufw no longer sets `rp_filter`, and `systemd-sysctl` re-applies the base's own `sysctl.d` values. Which value that is, is [UNVERIFIED on Core 26], so read it with P1h's `sysctl` line.

*(Amendment 1, D2)* Still inside the window, put the SSH allow into `before*.rules`, load it now under the timer, and check it:
```sh
sudo sh /root/hub-fw/ufw-guard.sh ssh-allow
sudo ufw reload
sync
sudo sh /root/hub-fw/ufw-guard.sh status | grep -E 'base rules|ssh allow'   # expected: "base rules: loaded", "ssh allow: loaded"
sudo iptables-legacy -S ufw-before-input | grep -- '--dport 22'; sudo ip6tables-legacy -S ufw6-before-input | grep -- '--dport 22'   # expected: one line each
```
If `ssh-allow` refuses (no anchor line, or the disk is not taking writes), stop and let the timer revert.

*If `sudo ufw status` says `inactive`* (for example after a revert): run §7.5 B, A, C, D and E first (they only write files). Check the rules with `sudo ufw show added` and the defaults with `sudo grep POLICY /var/snap/ufw/current/etc/default/ufw`, then *(fix wave 1, S4)*:
```sh
sudo sh /root/hub-fw/ufw-guard.sh ssh-allow
sudo sh /root/hub-fw/ufw-guard.sh enable
```
A refusal from `ssh-allow` stops the step. `enable` writes the same lines again if they are missing.
Expected: `ENABLED. …`. If `ufw enable` fails, or its base rules did not load, the guard reverts on the spot. Then use the fallback (§8.4).

Rollback, either case: **automatic after 600 s** (ufw disabled, policies per D16). By hand: `sudo sh /root/hub-fw/ufw-guard.sh revert`. **After a revert, the hub is unfiltered.** That is not the state before W-18, when the maintainer's own partial ufw was active. To go back to **the maintainer's** config as it was before U3, and re-enable it under the guard *(builder check)*:
```sh
sudo sh /root/hub-fw/ufw-guard.sh revert
sudo cp -a /root/hub-fw/ufw-etc.pre-w18 /var/snap/ufw/current/etc.new && sudo mv /var/snap/ufw/current/etc /var/snap/ufw/current/etc.w18 && sudo mv /var/snap/ufw/current/etc.new /var/snap/ufw/current/etc
sudo sh /root/hub-fw/ufw-guard.sh ssh-allow
sudo sh /root/hub-fw/ufw-guard.sh enable
```
*(fix wave 1, S4)* The restored pre-W-18 `before*.rules` lack the D2 line, so `ssh-allow` runs again before re-enabling.
`enable` sets `ENABLED=no` before it starts, so the restored `ENABLED=yes` cannot hide a failed start. Then confirm as in U4. `etc.w18` keeps the W-18 config for comparison.

**U4. Check, then confirm. All of this must fit inside the 10 minutes.**
1. V4 from a device on **each** home network: the laptop on `<LAN_CIDR_2>`, and a machine on `<LAN_CIDR_1>`.
2. From a phone on Wi-Fi: open HA (8123).
3. Open S2 with the fresh-connection command. If S2 cannot log in, **do nothing**: the timer reverts at 600 s.
4. In S2:
```sh
sudo sh /root/hub-fw/ufw-guard.sh confirm
```
Expected: `confirmed: revert timer stopped, ufw stays as it is`.
- `NO revert timer, ufw is DISABLED`: the window has passed. Re-run U3 (the inactive case).
- `NO revert timer, ufw is ACTIVE`: the timer was never armed. Run `arm` and check again.
- `base rules … missing`: do nothing, and let the timer revert.
- *(Amendment 1)* `same SSH connection as the one that armed`: S2 is not a fresh connection (it reused S1's, or it *is* S1). Open S2 with the fresh-connection command, and run `confirm` again.
- *(Amendment 1)* `not from an SSH connection`: `confirm` was run from a console or a timer. Run it from S2.
- *(Amendment 1)* `persisted rules incomplete`: the rules files did not reach the disk whole. Do nothing, and let the timer revert. Then check the disk (H16) before trying again.

**U5. Run V2, V5, V10, and V12 after at least 10 min.** If any fails: `sudo sh /root/hub-fw/ufw-guard.sh revert`.

**U6. Reboot rehearsal** (the marker makes the boot guard arm a revert). *(Amendment 1)* `arm` writes the marker durably (a bare `touch` is not synced before the reboot), and the reboot also exercises the shield and the boot check (D18):
```sh
sudo sh /root/hub-fw/ufw-guard.sh arm
sudo reboot
```
After about 1–2 min, open a fresh-connection session, run **V6 first**, then confirm:
```sh
sudo sh /root/hub-fw/ufw-guard.sh status
sudo journalctl -b -u hub-fw-shield -u hub-fw-lift -u hub-ufw-guard --no-pager | tail -20   # expected: "shield up: …", then "bootcheck: ok: …"
sudo sh /root/hub-fw/ufw-guard.sh confirm
```
*(Amendment 1)* If the journal shows `SHIELD KEPT`, ufw did not load with SSH allowed, and the boot check reverted it. SSH works and the LAN holes do not. Debug with `status`. `sudo sh /root/hub-fw/hub-fw-shield.sh lift` reopens the LAN, unfiltered.
If `status` lists **no** `hub-ufw-revert.timer` although the marker is present, the boot guard failed to arm *(builder check)*. Run `sudo journalctl -b -u hub-ufw-guard`. If ufw works and SSH is fine, run `sudo rm /root/hub-fw/armed` and stop there, then report. If you cannot log in: wait until 10 min after boot, when the boot guard's revert disables ufw. Then log in and debug with `status`.
**Hold auto-refresh during U0–U6**, so that no snap or kernel refresh lands mid-change: `sudo snap refresh --hold=3h` at the start, and `sudo snap refresh --unhold` at the end. Rollback: `--unhold`.

**RB-U (full firewall rollback, any time):**
```sh
sudo sh /root/hub-fw/ufw-guard.sh revert
```
This leaves the hub **unfiltered**, not in its pre-W-18 state (the maintainer's partial ufw); U3 shows how to get that config back. Concretely:
- ufw disabled (`ENABLED=no`; rules files kept);
- the legacy `INPUT`/`OUTPUT` policies at ACCEPT;
- the legacy `FORWARD` per D16;
- ufw's sysctl values in place until reboot.

*(Amendment 1)* If the shield is still up (`status` shows `shield v4: up`), lift it too, and keep it from coming back at the next boot:
```sh
sudo sh /root/hub-fw/hub-fw-shield.sh lift && sudo systemctl disable hub-fw-shield.service hub-fw-lift.service
```

Optionally, also remove our files:
```sh
sudo systemctl disable hub-ufw-guard.service hub-fw-shield.service hub-fw-lift.service && sudo rm /etc/systemd/system/hub-ufw-guard.service /etc/systemd/system/hub-fw-shield.service /etc/systemd/system/hub-fw-lift.service && sudo systemctl daemon-reload && sudo rm -r /root/hub-fw
```
The `before*.rules` SSH lines (D2) stay in ufw's config. They are harmless with ufw disabled. The U3 restore puts the pre-W-18 files back.
`sudo snap remove ufw` is the maintainer's call, and only after `revert`, because the snap has no remove hook (§3.7). **Never** a bare `sudo ufw disable` (D8), never `ufw-init flush-all`, and never `iptables-restore`.

**Changing a hole later:**
- **To add one:** `sudo ufw allow …` (live and safe), then V4 for that port from each network.
- **To delete a rule or change a default:** `arm`, then the edit, then `confirm` from S2.
- *(fix wave 1, N9)* **SSH (22) cannot be closed or limited with `ufw` alone:** the D2 lines in `before*.rules` accept it first, and `ufw status` does not show them. Remove those lines under `arm` first.

### 8.4 Fallback (option a): firewall with the own script

Only if the ufw path is abandoned (§4, §7.2): first `sudo sh /root/hub-fw/ufw-guard.sh revert` and check that `sudo ufw status` shows `inactive`. *(Amendment 1)* Then retire the shield, because the fallback unit already runs before the network: `sudo sh /root/hub-fw/hub-fw-shield.sh lift && sudo systemctl disable hub-fw-shield.service hub-fw-lift.service`. Keep session **S1** open on the hub throughout. Session **S2** is the fresh-connection proof (the command at the top of §8).

**F1. Prepare the script on the laptop**, outside any repo: save §7.2 as `hub-fw.sh`. Fill `LAN4` (every network from P1f), `DISC4` (`<LAN_CIDR_1>` only) and `LAN6` (from P1e), and set `TCP_LAN`, `TCP_HOST4` and `DISCOVERY` from the answers to Q1–Q3. *(Amendment 2)* `TCP_LAN4='8971'` is preset; keep it (D19). Save §7.3 as `hub-firewall.service`. Then copy both over (`cat` over SSH works without sftp-server on the hub):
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

**V1. Preflight complete.** P0–P4 are recorded: owners known; the front end recorded (`(nf_tables)` expected); the backend holding Docker's chains recorded (case A or B, D16); no LAN-published DNAT in either view (or rows added); no `-A INPUT` in either view besides ufw's jumps; *(revision 2)* the list of home networks (P1f); ufw's state, rules and routed default (P1g); all nine kernel matches `ok` (P1h; *Amendment 1:* "six" was a leftover from revision 1); *(Amendment 1)* the SSH allow's shape (P1i).

**V2. Rules in place, both families** *(revision 2: ufw)*:
```sh
sudo ufw status verbose
sudo sh /root/hub-fw/ufw-guard.sh status | grep 'base rules'      # expected: base rules: loaded
sudo iptables-legacy -S INPUT | head -3; sudo ip6tables-legacy -S INPUT | head -3
sudo iptables -S INPUT | head -3
sysctl net.ipv4.conf.all.rp_filter
```
Expected:
- `Status: active`, and `Default: deny (incoming), allow (outgoing), allow (routed)`, or `deny (routed)` in case B (D16), with `Logging: on (low)`.
- The rules from §7.5 are listed, with each TCP hole once per network from P1f, and the `(v6)` twins for the any-source rules.
- The legacy views start `-P INPUT DROP` and then `-A INPUT -j ufw-before-logging-input` (`ufw6-…` for v6).
- The nf_tables view (`iptables -S`) shows **no** ufw lines, as expected (§3.7).
- `rp_filter` is `1`. Two exceptions: if D17 was applied, it is the value the base's `sysctl.d` sets, read in P1h; if the snap may not write sysctls, it is unchanged from P1h. Both are acceptable. Record which one.

*Fallback:* `sudo sh /root/hub-fw/hub-fw.sh status`. For v4 and v6, the first INPUT rule is `-A INPUT -j HUB-INPUT`, and the last two `HUB-INPUT` rules are `LOG … HUB-DROP` and `DROP`.

**V3. A new SSH connection works**, from a device on **each** home network: S2 in U4/F4 and the U6/F7 session, each opened with the fresh-connection command, plus one fresh `ssh` from the other network.

**V4. From a device on EACH home network** *(revision 2, H14)*: the laptop on `<LAN_CIDR_2>`, and a machine on `<LAN_CIDR_1>`. Run it on every network from P1f, because a missing per-network rule shows up only from that network:
```sh
for p in 22 443 1880 1883 3000 8083 8091 8123 8971 18555; do nc -zv -w3 <HUB_HOST> $p; done
```
Expected, on every network:
- 22 and 8123 `succeeded`.
- 443 `refused` (open, but nothing listens).
- 18555 `succeeded` if Q3 = 1, otherwise it times out.
- 1883 `succeeded` from the laptop only if Q1 = 2, otherwise it times out.
- *(Amendment 2, D19)* 8971 `refused` from the two home networks while nothing listens (Frigate is not yet on the hub), because the two existing allows let the connection reach the hub; `succeeded` once Frigate runs there.
- Every other port **times out** (not "refused").
- Over IPv6, **from a machine on `<LAN_CIDR_1>`** (link-local addresses do not cross the router): if the hub has a link-local address on the LAN interface, `nc -6 -zv -w3 <HUB_LINKLOCAL>%<iface> 8123` succeeds, and the same command for 1880 times out.

**V5. Docker untouched, in both backends; forward policy per D16.** Compare every rule that is not ours (not `HUB-INPUT`, not `ufw-`/`ufw6-`) in the newest saved view (from `arm`/`enable`/`apply`) with the same view now. Run as root, because the files are 0700:
```sh
sudo sh -c 'd=/root/hub-fw; ts=$(ls $d/backup | sed -n "s/\.nft\.v4\$//p" | tail -1); for v in nft.v4:iptables-save nft.v6:ip6tables-save legacy.v4:iptables-legacy-save legacy.v6:ip6tables-legacy-save; do f=${v%%:*}; c=${v#*:}; [ -e "$d/backup/$ts.$f" ] || continue; grep "^-A" "$d/backup/$ts.$f" | grep -v -E "HUB-INPUT|ufw6?-" | sort > $d/a; $c | grep "^-A" | grep -v -E "HUB-INPUT|ufw6?-" | sort > $d/b; if cmp -s $d/a $d/b; then echo "$f SAME"; else echo "$f DIFF:"; diff $d/a $d/b; fi; done; rm -f $d/a $d/b'
sudo iptables-legacy -S FORWARD | head -1; sudo iptables-legacy-save | grep -c '^:DOCKER'
```
Expected:
- `SAME` for every view. A difference means Docker changed its rules in the meantime (a container restarted). Read the diff: only `DOCKER*` lines may differ, and `INPUT` and `FORWARD` must not.
- `-P FORWARD ACCEPT` with a count of `0` (case A), or `-P FORWARD DROP` with a count above `0` (case B).
- *Functional check (HA project):* a bridge container still reaches the internet, for example W-1's test container. [UNVERIFIED which container is running; ask the HA orchestrator]

**V6. After reboot, before confirm:**
```sh
sudo sh /root/hub-fw/ufw-guard.sh status
```
Expected: the V2 picture (ufw `active`, loaded by `ufw.srv` at boot), `hub-ufw-revert.timer` listed, and `armed marker: present (conn=boot)`. *(Amendment 1)* Also `ssh allow: loaded`, `shield v4: down` and `shield v6: down` (lifted by the boot check), and the boot check's `bootcheck: ok` line in `journalctl -b -u hub-fw-lift`. *Fallback:* `sudo sh /root/hub-fw/hub-fw.sh status` with `hub-fw-revert.timer` listed while `armed` exists.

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
sudo journalctl -k --since -15min | grep -E 'UFW BLOCK|HUB-DROP' | head
```
Any steady `[UFW BLOCK]` (or fallback `HUB-DROP`) from a LAN device to a port is a candidate hole: check it with its owner. A block whose `SRC=` is on a home network that has no rule means P1f missed that network.

**V12. Multicast discovery survives IGMP snooping** (at least 10 min after apply, so past the ~260 s snooping timeout). From the laptop, if `avahi-browse` is installed:
```sh
avahi-browse -rt _home-assistant._tcp
```
Expected: the hub's HA instance is listed, as it was before apply. HA › Settings › Devices & services also still shows new "Discovered" devices when one is added. This is reasoned, not tested (§15).

**V13. ufw still loaded after a kernel, `core` or ufw refresh, or any reboot** *(revision 2; R13, R14)*:
```sh
sudo ufw status | head -1; sudo iptables-legacy -S INPUT | grep -c ufw; snap list ufw; grep '^base' /snap/ufw/current/meta/snap.yaml
```
Expected: `Status: active`; a count above 0; revision 658, or a newer revision whose `meta/snap.yaml` still has **no** `base` line (`core`). A `base: core20` or later means the bundled iptables changed: re-run V2, V5 and P1h. If the rules are gone while `ENABLED=yes`, the hub is unfiltered (fail-open, R13). In that case check `sudo snap logs ufw`, and move to the fallback if the legacy `ip_tables` is gone.

**V11. Frigate** (once W-15 runs on the hub): W-15 F4, where `frigate/available` reads `online` in HA's MQTT listener. Toggle one Frigate switch in HA and check there is no `acl deny` in `sudo snap logs nanomq -n 20`.

---

## 10. Order of operations across W-18, W-16 and W-15

1. **W-18 P1–P4 + inventory**: read-only. *Revision 2:* a 9-hour overnight sample has been done (H13), and **P1g runs first**, because ufw is already on (H11). Then **U0** (SSH and missing-network 8123 rules) if P1g found gaps, with the maintainer's go.
2. **W-18 B (broker logins)**: safe now, because no client uses the broker (H5). Create the Frigate and HA accounts before any client connects.
3. **W-18 A (firewall, ufw, §8.3)**: before Frigate moves to the hub. ufw is already enabled with partial rules (H11), so U1–U6 bring it under the guard and complete it, including the D16 routed fix. Frigate's future ports then start closed to the LAN. *(Amendment 2)* 8971 is already open from the two IPv4 home networks (D19), so it answers as soon as Frigate is installed.
4. **W-15 on the hub** (after W-7, the arm64 port): `mqtt.host: 127.0.0.1` with `<MQTT_USER_FRIGATE>`. *Revision 2 (W-15 rev 2 D1, D7):* HA reaches Frigate at `http://127.0.0.1:5000` and RTSP at `127.0.0.1:8554`. Both are loopback, so no LAN hole is needed for HA. People reach Frigate on 8971 from the two IPv4 home networks through the existing allows (W-15 D12; *Amendment 2*, D19). This makes W-16's `rtsp.access=loopback` outcome viable on the hub without breaking HA live view (W-15 R6). That choice belongs to W-16; this spec only notes it.
5. **Interim (only if Q1 = 2):** the laptop test bench uses the hub broker. 1883 stays bound to `0.0.0.0`, and the firewall opens it to `<FRIGATE_HOST>` only (§7.5 F; fallback `TCP_HOST4='1883/<FRIGATE_HOST>'`). W-15's P7 (`nc -zv <BROKER_HOST> 1883` from the laptop) must succeed. In this interim, HA on the hub reaches the laptop Frigate outbound (8971, 8554), and our INPUT rules do not affect that.
6. **W-16** is independent of W-18: it closes anonymous RTSP on whichever host runs Frigate.

---

## 11. Frigate laptop side (optional, low priority, the maintainer's go only)

Only relevant while the laptop runs Frigate and the hub's HA talks to it. First check what is there:
```sh
command -v ufw && sudo ufw status verbose
```
Either way, add the allow rules first:
```sh
sudo ufw allow from <HUB_HOST> to any port 8971 proto tcp   # HA -> Frigate UI/API
sudo ufw allow from <HUB_HOST> to any port 8554 proto tcp   # HA -> RTSP restream (W-15 R6)
sudo ufw allow from <LAN_CIDR_2> to any port 8971 proto tcp # only if the maintainer opens Frigate from a phone (repeat per network)
sudo ufw allow 22/tcp                                       # only if the maintainer SSHes into the laptop
```
- **If it was `Status: inactive`:** then `sudo ufw default deny incoming && sudo ufw enable`. Run `ufw enable` at the laptop's own keyboard, because it asks a yes/no question.
- **If it was `Status: active`:** do not change the defaults. Review the existing rules first.

Rollback: `sudo ufw disable` (or `sudo ufw delete allow …` for the added rules). Caveat [UNVERIFIED]: UFW's default `DEFAULT_FORWARD_POLICY="DROP"` can interfere with the libvirt/LXD test VMs (m8-gate). Run the VM gate's network smoke after enabling, or keep forwarding as it is.

---

## 12. Risks

- **R1. Lock-out.** *ufw path (revision 2):* mitigated by D8. The timer is armed before every enable or risky edit. `revert` = `ufw disable` plus forced ACCEPT policies. Confirm comes from a new session, the boot guard re-arms after an unconfirmed reboot, and a reboot rehearsal is done. Residual risks:
  - a later risky edit made without `arm`;
  - **ufw is already enabled without the guard** (H11). Until U2 installs the guard, a bad edit has no timer, and if 22 is missing (P1g), new SSH connections already fail. U0 comes first for that reason.
  - **Reboot with wrong rules (ufw):** ufw loads them at boot. Without the marker there is no revert, but 22/tcp from any source stays open, because no step removes it. *(Amendment 1)* That holds even when a power cut truncated `user.rules` (§3.7 (5)): the SSH allow is also in `before*.rules` (D2), and if ufw's base rules or its SSH allow did not load at all, the boot check reverts ufw and keeps the shield, so SSH works (D18). If even SSH fails, recovery needs the disk: set `ENABLED=no` in `/writable/system-data/var/snap/ufw/current/etc/ufw/ufw.conf` from another machine [UNVERIFIED path mapping: `/var/snap` lives under `/writable/system-data` on Core, §3.1]. The FDE caveat below applies.
  
  *Fallback path:* mitigated the same way: arm before build, confirm from a new session, persist only after confirm, and an armed reboot rehearsal. Residual: after F8, a later rule edit applied with `on` (no timer) or a broken edit followed by a reboot. **What happens on a reboot with wrong rules:** with `armed` present, the revert runs 5 min after boot. Without it, the hub stays filtered. SSH (22, any source) is still open, because no setting removes it. If even SSH fails, recovery needs the disk: remove `/writable/system-data/etc/systemd/system/multi-user.target.wants/hub-firewall.service` from another machine. **That fails if the data partition is encrypted and the recovery key is unknown** *(builder check)*. P0 checks for encryption and keeps the key. Console login on Core needs a local password user [UNVERIFIED whether the hub has one; P0 asks].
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
- **R12. Mixed iptables backends** (H2, §3.2). Rules in either backend are evaluated, and an ACCEPT in one does not override a DROP in the other. *Revision 2:* ufw always writes the legacy backend, and the hub's `iptables -S` shows only nf_tables, so **ufw's rules are invisible to anyone who checks with plain `iptables`**. V2 says where to look, and P1c and V5 read both. Never `iptables-restore` a saved table, in either backend.
- **R13 (revision 2). Legacy `ip_tables` removed from a future kernel.** ufw's start would fail, and the hub would boot **unfiltered** (fail-open), while `ufw.conf` still says `ENABLED=yes`. V13 after every kernel refresh or reboot. The fallback works without legacy.
- **R14 (revision 2). An old, unmaintained userspace.** Rev 658 is a 2023-05 build on the 16.04 `core` base with iptables 1.6.0 (H12). arm64 `latest/edge` (rev 735, 0.37) is built on `core20`, and a future refresh onto a newer base may change the bundled iptables and **move ufw's rules to a different backend** at the next boot. V13 after any ufw refresh. Do not switch the ufw snap to `edge`. *Note:* `latest/stable` and `latest/candidate` are the same revision on arm64 today (658), so the channel the maintainer chose makes no difference now. Moving to `latest/stable` (`sudo snap refresh ufw --channel=latest/stable`) avoids future candidate builds, and that is the maintainer's call [no question asked; low stakes].
- **R15 (revision 2; CLOSED by Amendment 1). Boot window.** `ufw.srv` starts after `network.target` (§3.7 (1)), so ufw alone would leave each boot with a few seconds of no filtering. *(Amendment 1)* The boot shield (D18) closes this window on the ufw path: from before the network until the boot check, only SSH, DHCP, ICMPv6, loopback and established traffic is accepted. The fallback closes it with its own early unit.
- **R16 (revision 2). ufw's sysctls** (`rp_filter=1` strict, and three more) apply at every ufw start. On a hub with two interfaces in a home network (for example Wi-Fi plus Ethernet), strict reverse-path filtering can drop legitimate traffic. P1h detects that case, and D17 handles it.
- **R17 (revision 2). A bare `ufw disable` or `ufw reset`** sets the legacy `FORWARD` policy to ACCEPT. In case B that weakens Docker's own isolation until Docker restarts. The guard's `revert` sets it per D16, and the runbook never uses a bare `disable`.
- **R18 (revision 2). More home networks than listed.** A network missing from P1f gets timeouts on 8123 and 8971 (as H14 showed). *(Amendment 2)* For 8971, a network beyond the two gets the port only on the maintainer's word (D19, point 4; P1f stops to ask). V4 is run from every network, and V10's `[UFW BLOCK]` lines with an unknown `SRC=` reveal a missing one.
- **R19 (Amendment 1). Unstable power and a disk that stops taking writes (H16).**
  - A power cut can leave ufw's rules files half-written (§3.7 (5)). Mitigations: D2 (the SSH allow in `before*.rules`), D18 (shield and boot check), and `confirm` refusing incomplete persisted files (D8).
  - A failed write of our own refuses the change before anything is armed or edited (D8).
  - A power cut inside a change window comes back with the marker on disk, so the boot guard re-arms the revert.
  - Residual risks:
    - *(fix wave 1, S6)* after a boot whose check took ufw down, the next boot tries again behind the shield, so a permanent fault keeps every boot SSH-only (the tunnel still works; the LAN holes do not) until it is repaired. The failed `hub-fw-lift` unit and H0's `bootcheck-failed`/`shield` lines are the signal;
    - a power cut **during** `ufw reload`/`enable` itself is covered only by the timer and the boot check, not prevented;
    - NanoMQ's own files are covered by atomic writes in the plan, not by this design.
  - Doing hub changes while the power is unstable is the maintainer's call. The plan's runbook adds a read-only health gate as its stop rule.

## 13. Out of scope

*Revision 2:* the `ufw-docker` approach (filtering published ports through `after.rules` in `DOCKER-USER`, §3.7). Moving the ufw snap to another channel. MQTT TLS (8883): it would need `listeners.ssl` plus certs in `/var/snap/nanomq/current/certs` and the CA in each client. Egress filtering. `DOCKER-USER` rules (D7 follow-up). Router or AP-level isolation. The kiosk's auto-login (HA project). Any change to another project's snap. W-16's and W-15's own decisions. NanoMQ's REST API (stays off).

## 14. Questions for the maintainer (pick one each; recommended first)

- **Q1. Broker on the LAN?** 1 = loopback only: everything that uses it runs on the hub, and the laptop test bench does not use the hub broker (recommended). 2 = also reachable from the laptop test bench only, until Frigate moves to the hub.
- **Q2. Device discovery (mDNS/SSDP) on the hub's own network?** 1 = keep it open, so HA keeps auto-discovering devices and the app can find HA there (recommended). 2 = close it. (It does not cross to the routed Wi-Fi network either way.)
- **Q3. HA camera live view (port 18555) on phones at home?** 1 = open to every home network once cameras are in HA (recommended). 2 = closed.
- **Q4. 24-hour connection check before closing anything?** 1 = yes, the orchestrator samples over the existing SSH link, read-only (recommended). 2 = skip it and rely on the owner projects' answers. *(Revision 2: a 9-hour overnight sample exists, H13, and the owners have answered. If the maintainer already answered "skip", this is settled.)*

*Revision 2 and Amendment 1 add no question.* The maintainer chose ufw themselves. D16 (routed default) and D17 (`rp_filter`) are technical choices, each tied to a read-only check, not preferences.

## 15. What I did not verify

- Nothing on the hub. All hub facts are the orchestrator's (labelled). Owner processes, active iptables rules, the IPv6 prefix, the include paths and the binary paths are all left to P1/P4.
- NanoMQ's CLI output text on a refused connect (V7). Retained-message loss on restart.
- HA behaviour with 5353/1900/18555 closed (reasoned, not tested). The node-red and zwave-js-ui MQTT prefixes.
- The snapd version on the hub (the `cp -av` behaviour was read on snapd master).
- That systemd-run works from an early-boot `DefaultDependencies=no` unit on Core 26 (standard systemd, not tested here). F7 is the test.
- Which backend holds Docker's chains on the hub (P1c records it).
- The IGMP-snooping failure mode without the IGMP accept, and that the accept prevents it: reasoned, not tested (V12).
- *Revision 2 (ufw):*
  - **I did not run ufw at all.** A dry run of the snap's ufw code on the laptop was refused by this session's permission check. The §7.5 commands are checked against the parser source only, not executed.
  - That the hub's rev 658 is byte-identical to the one I downloaded (same revision and architecture).
  - That iptables 1.6.0 from the 16.04 base works against the hub's kernel. The orchestrator's report of an enabled ufw with working 8123 rules suggests it does, but I did not see `ufw status` myself.
  - Whether `firewall-control` lets the snap write its sysctls.
  - Whether the hub's legacy `FORWARD` is `DROP` right now, and which case (A or B) the hub is in. P1g reads both.
  - Whether the maintainer's rules include 22/tcp (P1g).
  - That the boot guard and `systemd-run` work on this hub (U6 rehearses them).
  - What `rp_filter` value the Core base's own `sysctl.d` sets (D17).
  - Whether the router forwards SSDP multicast between the home networks (§3.4).
  - The recovery path in R1 for an encrypted disk.
- *Amendment 1:*
  - **Nothing ran on the hub.** §7.6 and §7.8 were smoke-tested only against throwaway stubs in the plan session (an iptables emulator, fake `ufw`/`systemctl`/`systemd-run`/`sync`, a fake `/proc`).
  - That rev 658's ufw writes its files exactly as ufw 0.36.2's public source does (same version number, not the same bytes read).
  - That a `DefaultDependencies=no`, `Before=network-pre.target` unit can run the base's `iptables`/`ip6tables` on Core 26 before the network (U6 rehearses it; a failure is fail-open).
  - That `After=snap.ufw.srv.service` orders the boot check after ufw's oneshot on this hub (U6 checks it in the journal).
  - The per-connection process name of sshd on Core 26 (`sshd` or `sshd-session`). `conn_id` accepts both, and a wrong guess makes `confirm` refuse (`not from an SSH connection`), never accept wrongly.
  - The exact `iptables-legacy -S` shape of the hub's 22/tcp rule (P1i checks it before U3).
  - That `sudo ufw reload` re-reads `before*.rules` on rev 658 (read in ufw 0.36.2 source as stop plus start of all rules files; U3's check after the reload is the proof).
  - H16 itself: relayed by the orchestrator; I did not read the hub's log.
- *Amendment 2:*
  - The two 22 Nov allows for 8971 were not read on the hub by this amendment: their existence comes from the W-18 card (F1, from W-15's plan and W-23 F4). P1g's `ufw status numbered` shows them.
- *Fix wave 1:*
  - `getconf CLK_TCK` on the hub (the tick test assumes the same clock as `/proc/PID/stat`), `/proc/stat` `btime` and `/proc/sys/kernel/random/boot_id` on Core 26: standard Linux, not read on the hub.
  - That `ufw --force enable` on an already-enabled rev 658 loads the rules when nothing is loaded, and writes no config. The reviewer read this in public ufw 0.36.2 source; the plan's stubs model it.
  - That `timeout -k` ends a `ufw` that is stuck on the disk. It cannot, while the I/O hangs (§3.7 (5)), which is why `revert` opens the policies first.
  - That the hub's `default/ufw` has the five keys `persisted_ok` requires (P1g should show them).

**Builder check** (a fresh subagent cold-read this spec, ran `sh -n`/shellcheck and exercised §7.2 against stubbed `iptables`/`systemctl`/`systemd-run`): it raised 23 points, and **all 23 were folded in**, each as my own call; none needed the maintainer. The safety-relevant ones:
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

**Builder check, revision 2** (a fresh subagent cold-read the ufw runbook at `6dd6e25`, traced the §7.5 commands through ufw 0.36.2's parser and exercised §7.6 against its own stubs). It raised 13 points, and **all were folded in**, each as my own call. None needs the maintainer.
- **Blocker:** P1h named `ip6t_hl`, which is only an alias of `xt_hl` on current kernels, so the check would have forced the fallback for nothing. It also missed `xt_tcpudp` and REJECT. P1h now checks `xt_hl`, `xt_tcpudp`, `ipt_REJECT` and `ip6t_REJECT`, plus a **runtime** check that ufw's base rules loaded (ESTABLISHED present in both families). It no longer relies on a log that a command-line enable never writes to.
- **Guard (§7.6):**
  - a failed `ufw disable` used to report success and remove the marker. Now it sets `ENABLED=no` by hand, keeps the marker and exits 1;
  - `ufw` calls are bounded with `timeout`, because ufw's lock waits forever;
  - `enable` sets `ENABLED=no` first, because with a stale `ENABLED=yes`, ufw hides a failed start (`frontend.py`, `set_enabled`: the error is kept only if the setting changed);
  - `enable` and `confirm` require the base rules to be loaded;
  - `confirm` stops the timer first, then re-checks, which closes a race;
  - `confirm` tells "never armed" from "already reverted";
  - `boot` exits 1 when arming fails.
- **Runbook:**
  - P0 (it prints the recovery key) is maintainer-only;
  - the claim that unfilled placeholders are harmless was wrong (`<…>` is a shell redirection). §7.5 now says to fill them with `sed` and check with `grep -c '<'`;
  - expected outputs per `ufw` line, including `Rule updated`;
  - U0 always adds 22;
  - block B runs before A, and both routed lines are commented out;
  - the U3 restore leaves `ENABLED` consistent and re-enables under the guard, with `mv` instead of `rm`;
  - RB-U says plainly that the result is unfiltered;
  - U6 says what to do when no timer is listed;
  - V4's IPv6 test runs from `<LAN_CIDR_1>`;
  - P1b checks `iptables-legacy`, `ip6tables-legacy` and `timeout`;
  - V2's `rp_filter` exceptions are spelled out;
  - V13 checks the snap's base;
  - the inactive case shows the defaults;
  - auto-refresh is held during U0–U6.
