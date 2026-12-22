# W-37 findings: why cam1's sessions end in spells, and the AppArmor flood

Spike, 2026-12-13, laptop only. No hub, no camera, no push. Evidence (read-only, outside the repo): both
cameras' ledgers 12-09 02:34Z to 12-13 15:47Z, and the go2rtc unit's journal from 12-12 11:30Z to 12-13 16:00Z,
both pulled by the controller. This file holds counts and times only: no address, serial, login or stream path.
All times are UTC.

**What the hub runs.** The hub runs revision x4, built from main `146734b` (W-33 + W-35, deployed 12-11). That is
before W-25 and W-34. So the hub's ledger has no `st` timeline and no `logout` records, the start budget is 30 s
(start_timeout ends at 29.9 s), and the helper never logs out. Main (`a4c83ef`) has both.

**Which camera cam1 is.** The controller's 12-10 camera map (hub sockets checked against Home Assistant) says
cam1 is the **terrace** camera, with a Wi-Fi signal of -74 dBm, and cam2 the porch camera at -49 dBm. The wish title
says "porch camera (cam1)". Everything below is about the ledger name cam1. The controller should confirm which
camera the operator means.

## Summary

1. **The spells come in the evening, not after a boot.** cam1's 1-4 minute sessions ran on **two evenings in a
   row**: 12-11 from 18:00 to 20:xxZ (10 of 10 sessions short at 18Z, 7 of 11 at 19Z), and 12-12 from 18:33 to
   22:20Z (39 of 41 sessions short, 18-21Z). The 12-12 spell stopped at 22:20Z, almost an hour **before** the
   ~23:11Z hub reset, so it is not tied to boots. Shorter spells also showed on 12-13 05-06Z and 10-11Z.
2. **cam2 was fine during cam1's spell.** On 12-12 cam2 held one session from 18:06 to 19:58Z and the next until
   22:57Z, while cam1 dropped about every minute. So the hub's own link, go2rtc and the helper were working: the
   fault is on cam1's side (the camera or its Wi-Fi path).
3. **During the spells cam1 drops off the network.** 15 net_fail ends: 12 of them lasted 3.51-3.70 s from the
   attempt, plus one each at 3.98, 1.59 and 0.46 s. A normal attempt reaches login_ok in 0.94 s (median of 195).
   Linux gives up on an address that does not answer ARP after 3 probes 1 s apart (laptop defaults:
   `mcast_solicit=3`, `retrans_time_ms=1000`), so connect fails with "no route to host" about 3 s after it starts.
   That fits a camera that has **left the Wi-Fi** for a while. This is an inference from the timings; the hub's
   ledger keeps no error code (see 6).
4. **No missing keepalive.** The helper runs the app's own port-8000 LAN live-view plan (pyezvizapi 2.0.0's
   built-in "app LAN live view": the same probes, play-login, media socket and 0x30006 keepalives every 5 s). The
   app stops after 6 keepalives; we send up to 4320. Gate GA ran cam1 for 63 minutes with 755 keepalives and none
   failed. pyezvizapi's local port-8000 code has no other heartbeat. The app's view at 15:59Z came **outside** any
   spell: our own session was also up then (published 15:21:59Z). So that view does not show the app would survive
   an evening spell.
5. **Who closes: not go2rtc, and not our watchdogs.** Of cam1's 71 session_end records since 12-12 11:30Z, 65 have
   no `why` (not our no_video watchdog). For 56 of those 65, go2rtc logged `EOF` at the same second: the helper
   ended first, and go2rtc only saw its ffmpeg leave. go2rtc 1.9.14 waits 15 s for an RTSP publisher such as
   ffmpeg (`pkg/rtsp/conn.go`, ModePassiveProducer) and the helper's camera socket times out after 10 s, so go2rtc
   cannot have caused those 56. In 4 others go2rtc's 15 s timeout fired 0.3-4 s before the helper ended. There, cam1
   kept sending something (enough to keep the 10 s socket alive) but no video for 15 s or more: a trickle, not a
   clean stop.
6. **The hub's records cannot say more, and neither can full logging.** Reproduced on the fake camera (below): a
   camera that closes (FIN), resets (RST) or goes silent all produce the same `PyEzvizError` on stderr and the same
   plain `session_end` in the ledger. pyezvizapi wraps every media read failure in `PyEzvizError("... media packet
   read failed")`, and only the exception chain beneath it tells them apart. Turning on go2rtc's exec debug log would
   only add that same top class name.
7. **A second, separate loss: `output_end stall`.** 19 of cam1's 20 output_end stall ends (and 3 of cam2's 4) follow
   a go2rtc `i/o timeout` on that camera's publisher 68-150 s earlier (median about 100 s). Our reading: a video gap of
   15-20 s is long enough for go2rtc to drop ffmpeg's publish connection (15 s), but too short for the helper's
   no_video watchdog (20 s). ffmpeg then lingers for about 100 s before it stops reading its input, and only then does
   the helper's 20 s stall watchdog end the session. Each time the camera is dark in Frigate for about 2 minutes,
   while the helper still holds a live camera session. This is our own defect. It is not proven, and the spec should
   reproduce it with go2rtc and ffmpeg on the laptop.
8. **The AppArmor flood** comes from Frigate's own psutil scans of every process on the hub (code below). The
   smallest fix is to plug `system-observe` into the frigate app. Its snapd policy grants exactly the two denied
   accesses: `ptrace (read)` and `@{PROC}/*/{,task/*/}cmdline r`.

**Most likely cause** (not proven): cam1's Wi-Fi link breaks down in the evenings. It starts with a stream that
trickles or closes, and ends with the camera unreachable for minutes. The checks in "Hub reads needed" would prove or
refute this. Which side ends the sessions is W-38's question (`docs/w38-findings.md`). Our part is to waste less dark time
around each drop (7, and the 3 logins an hour cap), and to record the cause (6).

## The evidence, in counts

### cam1's ends since 12-12 11:30Z, against go2rtc's line within 15 s

| ledger end | why | go2rtc line | count |
|---|---|---|---|
| session_end | — | `EOF` at the same second | 56 |
| session_end | — | publisher `i/o timeout` 0.3-4 s before | 4 |
| session_end | — | none (outside the journal or no line) | 5 |
| session_end | no_video | `i/o timeout` 5-9 s before | 4 |
| session_end | no_video | none | 2 |
| output_end | stall | none within 15 s (see 7: 19 have an `i/o timeout` 68-150 s before) | 20 |
| net_fail | — | — | 13 |
| start_timeout | — | `[exec] timeout` (go2rtc's 30 s) | 6 |
| stop / unknown_end | — | — | 2 / 4 |

### Short sessions (published to end, under 300 s) per hour, cam1

```
12-11 11Z 4/6   12Z 3/7   14Z 8/8   16Z 1/5   17Z 2/5   18Z 10/10   19Z 7/11   20Z 3/3
12-12 17Z 2/3   18Z 9/10  19Z 11/11 20Z 11/12 21Z 8/8   22Z 2/5     23Z 0/5
12-13 00Z 1/3   05Z 2/5   06Z 4/9   10Z 2/4   11Z 2/4   (other hours: 0 short)
```

cam2 in the same hours of 12-12, 18-22Z: 2 sessions, 0 short.

### Reproduction: what the helper can see (fake camera, loopback)

`repro_end_cause.py` (in the worker's scratchpad, not committed) drives `camera.CameraSession` with the production
plan (extend, 4320) and the 10 s socket timeout against `tests/ezviz/fakecam.Server`. The fault comes 3 s after the
first media packet. Run under the suites lock on 2026-12-13:

```
{'mode': 'fin',    'top': 'PyEzvizError', 'ledger_ev': 'session_end', 'chain': ['PyEzvizError', 'EzvizLocalSdkStreamClosed'],             's_after_fault': 0.0,  'keepalive_failed': False}
{'mode': 'rst',    'top': 'PyEzvizError', 'ledger_ev': 'session_end', 'chain': ['PyEzvizError', 'ConnectionResetError'],                  's_after_fault': 2.0,  'keepalive_failed': False}
{'mode': 'silent', 'top': 'PyEzvizError', 'ledger_ev': 'session_end', 'chain': ['PyEzvizError', 'DeviceException', 'TimeoutError'], 's_after_fault': 10.0, 'keepalive_failed': False}
```

The helper writes `exception PyEzvizError` and `session_end` in all three cases. The ledger record is
`{"ev":"session_end"}` in all three. A `why` taken from the chain's root (`fin`, `rst`, `tmo`, plus `ka` for a
failed keepalive and `eof` for an iterator that ends) would say who closed, with no address in it.

## AppArmor: the source and the smallest fix

The source is Frigate 0.18.2. The four files below are byte-identical to upstream's `v0.18.2` tag (checked with `cmp`):
- `frigate/record/maintainer.py:158-167`, in the recording manager's loop (comm `frigate.recordi`): it runs
  `psutil.process_iter()`, then `process.name()` on every process on the host, and `open_files()` on the ffmpeg
  ones. psutil's `name()` falls back to `/proc/<pid>/cmdline` when the 15-character comm is cut short. Every
  process outside the snap is an out-of-profile peer, so each gets a `ptrace read` denial and a cmdline `open`
  denial on every loop. This is the loud one: the m7c hub pull counted ptrace 9,164 for `frigate.recordi` and 509
  for `python3.11`, plus 2,041 `/proc/PID/cmdline` opens.
- `frigate/util/services.py:122`, `get_cpu_stats()`, called by the stats emitter (comm `python3.11`):
  `psutil.process_iter(["pid","name","cpu_percent","cmdline"])` reads the cmdline of every process to find the
  ffmpeg, go2rtc and frigate ones.
- `frigate/app.py:228` and `frigate/api/export.py:1097` run the same scan, once at start and on each export.

None of these denials makes anything fail (m3 and m7c findings): psutil skips processes it cannot read. The
recording manager only needs its own ffmpeg children, which share the snap's label.

Fix options, smallest first:
1. **Plug `system-observe` into the `frigate` app** (snapcraft.yaml `apps.frigate.plugs`), and connect it on the
   hub (`snap connect frigate:system-observe`; snap-feasibility.md lists it as a manual connect). snapd's policy for
   it (the laptop's snapd 2.78, the generated profile of a snap that has it connected) contains `ptrace (read),`,
   `@{PROC}/*/{,task/*/}cmdline r,`, `.../stat r` and `.../status r`. Those are the denied accesses. In return
   Frigate's System page gets go2rtc's and the other processes' CPU and memory. The cost: the frigate app can read
   every process's command line on the hub, which upstream's Docker image can do anyway. The smoke test's
   expected-denial arms for `ptrace frigate.recordi` and `ptrace python3.11` then come out.
2. A quiet deny (an `audit deny` rule) is not possible: a strict snap cannot add its own AppArmor rules, only plugs.
3. A code patch to Frigate (scan only the frigate process's children) also works, but it is a lasting patch to
   upstream code for log noise. Not recommended.

Not verified: that the hub's snapd builds the same policy, and the denial count before and after (hub step).

## Hub reads needed (for the controller)

These are on the item's Q&A. Counts only; nothing copied into the repo.
- **R1. The hub's own link in both evening spells.** `journalctl -k -u NetworkManager -u wpa_supplicant
  -u systemd-networkd --since "2026-12-11 17:30Z" --until "2026-12-11 21:00Z"`, and the same for 12-12
  17:40-22:30Z. Count the link-down, disassociation, roam and beacon-loss lines. Also say whether the hub is wired or
  on Wi-Fi now (`ip -br link`), and its ARP settings (`sysctl net.ipv4.neigh.default.mcast_solicit
  net.ipv4.neigh.default.retrans_time_ms`).
- **R2. Tonight, 12-13 17:30-22:30Z, a watch on cam1's path.** Once a minute: `ping -c 3 -W 1 <cam1>` (loss),
  `ip neigh show <cam1>` (state), and `ss -tin dst <cam1>` on the port-8000 sockets (rtt, retrans, lost). Plus a
  header-only capture of the closes alone: `tcpdump -nn -s 96 -i <iface> 'host <cam1> and tcp port 8000 and
  (tcp[tcpflags] & (tcp-fin|tcp-rst) != 0)'`. This says who sends FIN or RST first, next to the ledger's session_end
  times. With 3 logins an hour there will be few sessions, but a spell still shows.
- **R3. Him or his UniFi controller:** cam1's client history (signal, retries, disconnects, roams) for 12-11 and
  12-12 18-22Z. Is anything on in the evenings near cam1 or its access point?

## What we can fix in our code (for the spec, after R1-R3)

- **D-a. Record the cause.** Put a `why` on session_end from the chain's root (`fin`/`rst`/`tmo`/`ka`/`eof`) and on
  net_fail (`unreach`/`refused`/`tmo`). It is small and can be tested on the fake camera; the reproduction above
  becomes the test.
- **D-b. The 2-minute dark gaps of the output_end stall (finding 7).** Reproduce first. Then pick one of: make
  ffmpeg fail fast once go2rtc drops its publish connection (an RTSP output I/O timeout), or watch ffmpeg's progress
  (W-34 already reads `-progress`), or line the no_video threshold up with go2rtc's 15 s.
- **D-c. Deploy main.** The hub has neither W-34's logout nor its `st` timeline. Both help read the next spell. The
  logout may also stop stale camera sessions piling up on cam1 across about 20 logins an hour (not shown to matter).
- **D-d. The login cap.** At 3 an hour, every drop in a spell costs up to 20 minutes of dark. Rolling it back is the
  controller's call (W-33 F1).
