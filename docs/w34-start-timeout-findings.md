# W-34 findings: the helper logs in, then go2rtc's 30 s start timeout fires

Spike, 2026-12-10. Read-only: the hub's ledgers, go2rtc's journal and log file, the process table and the
established TCP connections, all read through the operator's existing SSH master. No camera contact, no
restart, no write on the hub. The library source is pyEzvizApi 2.0.0. The local copy's
`streaming/local/session.py` hash matches the wheel RECORD (`Eqv8nhHPjLsvzuUBn0qlbp-zhHj5FCjwpJaW2fMoPOg`).
The hub runs snap revision x3 with go2rtc `1.9.14 (b5948cf) linux/arm64`.
Cameras are named cam1 and cam2 only. cam2 is the strong-signal camera that has most of the failures.

## Short answer

**This is camera-side, not the request we send.** I found no difference in our code path or in what we send
between the sessions that fail and the ones that work. The thing that predicts a failure is how slowly the
camera answers the login. That slowness is measured before any video is requested.
When the camera is slow to answer the login, it is also slow, or silent, on the nine further connections the
start-up plan makes before the first frame. go2rtc gives the whole start 30 s, so it times out.
Slow periods come in runs that last minutes. They hit cam2 and almost never cam1. During every cam2 run, cam1's
session on the same hub link carried on streaming. So the hub's own link is not the cause. Today the helper
cannot say which start-up step stalls, because nothing records step timings.

## 1. What makes the 30 s

- go2rtc runs the helper, then waits for an RTSP publish on the `{output}` path. The wait is fulfilled only when a
  client's RTSP request reaches the exec handler on that path (`internal/exec/exec.go`: `handleRTSP` arms a
  `waiter`; `rtsp.HandleFunc` hands the conn over). Our client is the helper's ffmpeg, which sends that request
  once its RTSP muxer writes its header. If nothing arrives in time, go2rtc logs `[exec] timeout` and SIGTERMs the
  helper (`#killsignal=15`). The default is 30 s. We write no `#starttimeout`, because
  `spike/bin/go2rtc-config-gen.py:521-524` adds one only when `STARTTIMEOUT_S != 30`. The hub's generated config:
  `cam2: exec:/snap/frigate/x3/bin/ezviz-source cam2 {output}#killsignal=15#killtimeout=5`.
- The helper, from exec start to that RTSP request:
  1. `gate.admit` writes `attempt` (`main.py:179`).
  2. pyEzvizApi is imported, and a 1024-bit RSA key is generated (`camera.py:314`; library `session.py:1498-1501`;
     `HCNETSDK_COMMAND_PORT_RSA_BITS = 1024`).
  3. One TCP connect to the camera's command port and the login exchange (`session.py:1536-1553`).
  4. The library renders the whole plan, including 4320 keepalive frames (`session.py:1555-1560`).
  5. The plan's first socket connect calls our factory, which writes `login_ok` and spawns ffmpeg
     (`camera.py:304-310`, `main.py:39-47`). So **`attempt` → `login_ok` covers steps 2-4**.
  6. Then come 10 sequential steps, each on a **new TCP connection**. Each is connect, send and read one
     response: `control-0` … `control-5`, `control-111050`, `play-login`, `media` (no read; it becomes the media
     socket), and `keyframe` (an I-frame request, read 1 response). See library `session.py:397-503` and
     `start()` `session.py:1254-1337`. Each read has the helper's 10 s socket timeout
     (`constants.py:16`, `SOCKET_TIMEOUT_S = 10.0`).
  7. The library reads the first media frame. Our loop drops every access unit until the first IDR
     (`output.py:108-110`).
  8. ffmpeg (`-f mpegts -i pipe:0`, default probing) probes about 5 s of input, then sends the RTSP request.
     W-25 findings R7/R9 measured about 5-6 s from session start to the push, and `-analyzeduration 500000
     -muxdelay 0` cut it by about 4.5 s (K2).
  9. The helper writes `published` at first IDR + 5 s if ffmpeg is still alive (`output.py:133-139`). That is
     close to, but not the same moment as, go2rtc accepting the push (W-23 spec D22's "narrow window").
- When it works: `login_ok` → `published` takes 5.4-6.4 s. So steps 6 and 7 take about 1 s, and ffmpeg's probe
  takes about 5 s. The 30 s budget then has about 22 s to spare.

## 2. Every session since 2026-12-09 (both ledgers)

The ledgers were copied read-only and grouped by **login delay** (`login_ok` minus `attempt`). Ledger
times are UTC.

| camera | login delay | sessions | published | `login_ok`→`published` (s) | ends without publish |
|---|---|---|---|---|---|
| cam1 | ≤ 1.5 s | 16 | 15 | 5.4-7.8, one 11.0 | 1 `start_timeout` (12-10 13:38:42, first start after boot, see §4) |
| cam1 | ≥ 2.5 s | 2 | 1 | 7.2 | 1 `session_end` at 15 s |
| cam2 | ≤ 1.5 s | 11 | **11** | 5.5-6.4, then 9.3 and 12.4 | none (one was still killed at 30 s, see §4) |
| cam2 | 1.6-2.4 s | 3 | 3 | 5.8, 11.2, 14.1 | none |
| cam2 | ≥ 2.5 s | 18 | **4** | 8.8, 10.0, 10.4, 11.1 (all slow) | **9 `start_timeout`, 5 `session_end` at 16-30 s** |

Every cam2 `start_timeout` had a login delay of 2.7-17.4 s: 5.6, 5.8, 3.8, 2.9, 11.7, 17.4, 5.1, 5.5 and 2.7 s.
The session at 12-10 13:38:42 is the exception, at 0.9 s; it published and is covered in §4.
The examples on the item match the ledger:

```
12-10 15:54:53 attempt   15:54:59 login_ok (5.5 s)   15:55:23 start_timeout dur 29.946
12-10 16:01:23 attempt   16:01:26 login_ok (2.7 s)   16:01:53 start_timeout dur 29.945
go2rtc: 15:55:23.521 ERR [exec] timeout source="exec:/snap/frigate/x3/bin/ezviz-source cam2 rtsp://127.0.0.1:8554/…"
go2rtc: 16:01:53.821 ERR [exec] timeout source="exec:/snap/frigate/x3/bin/ezviz-source cam2 rtsp://127.0.0.1:8554/…"
```

The journal has 11 `[exec] timeout` lines since 12-09. They match the ledgers' 10 `start_timeout` records and the
cam2 `stop` at 12-10 13:39:12, one for one.

**The slow periods come in runs.** These are the cam2 runs, as login delay → end:

- 12-09 05:14-05:34: 4.1 → published late; 4.3 → `session_end`; 5.6 → `start_timeout`.
- 12-09 07:14-07:17: 5.8 → `start_timeout`; 4.9 and 6.4 → `session_end`. The latch row filled and cam2 latched at
  07:17.
- 12-09 14:53-15:56: 3.8 and 2.9 → `start_timeout`; then 2.6, 2.9 and 5.6 → published, but late (8.8-11.1 s), and
  those sessions ended by `output_end/stall` or `session_end` within 94-165 s.
- 12-09 17:34-17:36: 5.7 and 3.7 → `session_end`.
- 12-09 19:13-19:21: 11.7, 17.4 and 5.1 → `start_timeout` three times; latched at 19:22.
- 12-10 15:54-16:01: 5.5 and 2.7 → `start_timeout`. At 16:39:56 a fresh login took 1.0 s and published at
  +6.1 s. That session was still running at 16:57 (pid 131547, `etimes` 1065).

**The other camera was fine during each run.** cam1 was in a published session through cam2's runs at
12-09 14:53-14:56 (cam1's 13:48:56 session), 17:34-17:36 and 19:13-19:21 (cam1's session from 15:47:36 ran until the
12-10 reboot). The same holds for 12-10 15:54 and 16:01 (cam1 session 15:50:54 → 16:08:41). Both cameras share the
hub's Wi-Fi link, so **the hub's link and CPU were carrying cam1's video while cam2 failed**.

**Hub link (netprobe).** The netprobe unit's journal lines since 12-09 show `onset`/`recovered` samples only at
12-09 03:12-03:13 and 12-10 14:49-14:51. Neither falls inside a cam2 failure run. The other lines are hourly
`baseline`s. I did not read `/root/netprobe`. I did not check how often netprobe samples, so a link drop shorter
than its period would not show there. cam1 streaming through the runs is the stronger evidence.

**Who else holds the camera.** `ss -tnp state established` on the hub showed exactly one connection to each
camera's command port, both owned by our helpers (`python3.12`). Nothing else on the hub talks to the cameras:
the other go2rtc process on the hub (`/bin/go2rtc -c /tmp/go2rtc-…`) has no camera connection. I could not see
clients off the hub, such as his phone app or the camera's own cloud uploads.

**Time since the previous session ended.** This does not separate the outcomes. Failures follow a previous end
by 0-723 s. Successes follow by 0 s to hours. The previous end is usually abnormal (`no_video`, `stall`,
`session_end`, `start_timeout`), but on cam1 the same abnormal ends are followed by normal 1 s logins (for
example, 12-09 05:19:34 `no_video` → 05:19:39 login 0.8 s, published).

## 3. Ranked hypotheses

**H1 (most likely): cam2 has periods of minutes when it answers its LAN command port slowly or not at all.**

- *For:*
  - Login delay alone separates the outcomes. With cam2's login at 1.5 s or less, 11 of 11 sessions published.
    At 2.5 s or more, 4 of 18 published, and all 4 were late.
  - The 5 pre-publish `session_end`s at 16-30 s fit library read failures inside the plan. After a 4-6 s login,
    one or two 10 s socket timeouts on the step reads give those durations. A `start_timeout` is the same
    slowness when the 30 s mark comes first.
  - The runs last minutes, then clear (16:39:56 on 12-10).
  - cam1 on the same hub link was fine at the same moments.
  - The same camera also stops sending video in the middle of sessions: `no_video` and `output_end/stall` ends,
    with the go2rtc WRN `read tcp 127.0.0.1:8554->…: i/o timeout` on its producer at 12-10 15:42:41.
- *Against or open:*
  - Not measured per step: we do not know which of the 10 steps, the first media read or the first IDR is slow.
  - The cause on the camera is unknown. It could be motion-event or cloud-upload load, his app's live view, a
    session limit or Wi-Fi retries on its side. The run times (05:27, 07:14, 14:53, 17:34, 19:13 and 15:54 UTC)
    are times of day when people come and go. That fits event load, but it is a reading, not a check.

**H2: the camera's limit on logins or preview sessions, filled by sessions we never log out.**

- *For:*
  - The library's `close()` only shuts the sockets down (`session.py:993-1003`). It sends no
    `NET_DVR_Logout_V30`, although the library has the request (`hcnetsdk/api.py:1170`
    `hcnetsdk_logout_v30_request`). Every helper run, including every timed-out one, leaves a logged-in session
    for the camera to expire on its own timer.
  - Runs often start after an abnormal end.
- *Against:*
  - A full session table usually refuses quickly. Here the login itself becomes slow.
  - cam1 gets the same unclean ends and recovers at once.
  - The 12-10 15:54 failure came 723 s after the previous end, a long time for a stale session to linger.
  - Unknown: the camera's limit and its expiry timer.

**H3 (minor contributor, hub-side): RSA key generation on the hub's CPU.** The key is generated on every start,
inside `attempt` → `login_ok`. On the laptop, 30 runs of RSA-1024 took 0.04-0.41 s (median 0.14 s). A Pi may be
several times slower, so this can add 1-3 s of jitter to the measured login delay.

- *Against:* it is random per start, while the slow logins come in runs. And cam1, on the same CPU, nearly always
  logs in within 1.5 s. Not measured on the hub.

**H4 (one case): ffmpeg's probe did not reach the push.** On 12-10 13:38:42, minutes after the hub booted, both
helpers started together. cam2 logged in in 0.9 s and wrote `published` at 13:38:56, but go2rtc still timed out at
13:39:12. cam1 timed out at the same moment without publishing. So the IDR reached ffmpeg about 21 s before the
timeout, and ffmpeg's RTSP request never came. A trickle of frames after the first IDR, or CPU contention at boot,
could hold ffmpeg's probe (stream-time `analyzeduration` 5 s). This is one instance, and the helper records
nothing more about it.

**Ruled out, or not supported, as the cause of these timeouts:**

- The request shape. The same plan and code run in the failing and the working sessions. The plan mirrors the
  app's LAN sequence and asks for an I-frame (`keyframe` step).
- The 0xB2 descriptor bug of W-23 (fixed in 92fe4ff, an ancestor of c4abe30; I did not prove which commit x3
  was built from). That bug failed every session on its camera, not in
  runs.
- The hub link. See cam1 in §2.
- Another client on the hub.

**His observation, "the app streams flawlessly".** He wrote this at 16:43Z. By then the hub was also streaming
cam2: `published` at 16:40:03, and the session was still alive at 16:57. So we have no moment when the app
worked while our LAN start failed. That leaves H1's "camera busy" reading open, not refuted.

## 4. What I could not check

- The helper's stderr on a timeout. go2rtc prints a helper's stderr only when it exits before publishing; on its
  own timeout it prints nothing (`exec.go` `handleRTSP`, read in a 1.9.13 source copy; the hub runs 1.9.14,
  whose matching lines W-23's spec verified). The library's logging is silenced (W-23 N8), and
  ffmpeg's stderr goes to `/dev/null` (`output.py:93-95`). **No record says which start step stalled.** That is
  the main gap.
- Clients that are not on the hub: his app, the camera's cloud and event uploads, and the camera's Wi-Fi
  events. These are UniFi or app data that only he can open.
- RSA timing on the hub. I ran nothing on the hub beyond reads.

## 5. Fix options

1. **Instrument the start (recommended first). Cost: small, about half a day with tests. No behaviour change and
   no camera contact to build it.** Our `socket_factory` is already called once per plan step (`camera.py:298`).
   Time each call, the first packet, the first IDR, and ffmpeg's first output byte or exit. Write it on the end
   record as a short `why`-style field, for example `start=steps:7/10,slow:control-3:8.1s,first_pkt:-,idr:-`.
   Also split the RSA time out of the login delay. The ledger schema already carries `why` (W-27 D5). It holds no
   host, serial or login. The next run then shows which step stalls, and tells H1 from H2 from H4.
2. **Widen the start budget and shorten the probe. Cost: small, plus one real-camera check.** Set
   `STARTTIMEOUT_S` to 60, so the generator writes `#starttimeout=60`. The re-arm client timeout follows
   (2 × 60 + 15 = 135 s). Also take W-25's K2 (`-analyzeduration 500000 -muxdelay 0`), which saves about 4.5 s of
   every start.
   - *Saves:* the slow-but-alive starts (the 4 late publishes took 8.8-11.1 s after `login_ok`; how close the 9
     timed-out ones came is unknown until option 1).
   - *Does not save:* starts whose step reads time out (the 5 `session_end`s).
   - *Cost:* a dead start holds its slot for 60 s.
3. **Log out on close. Cost: medium.** Build the Logout_V30 frame ourselves, because the library's close does not
   send one, then test it against a real camera. Worth it only if option 1's data points at H2.

Independent of these, **W-33** (already built) lifts the 3-per-hour cap. A miss then costs a ladder wait
(60/300/900 s) instead of up to an hour. That is the biggest relief for him while the cause is open.

## 6. Proposals that need his go (camera contact or his data)

- **His data, no camera contact:**
  - The EZVIZ app's event list for cam2's camera around the run times: 12-09 05:14-05:34, 07:14-07:17,
    14:53-15:56, 17:34-17:36 and 19:13-19:22 UTC; 12-10 15:42-16:02 UTC. Also whether he had its live view open
    then.
  - UniFi's client events for that camera (roams, disconnects, retries) at the same times.
- **Camera contact, his go:** after option 1 is on the hub, nothing extra is needed. The next natural failure
  records its own step timings. A forced test, such as starting cam2 while he watches the app's live view, would
  check the "app holds the stream" reading directly, at the cost of one login.
