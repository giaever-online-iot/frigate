"""Every number the W-23 spec pins (D4, D17, D19, D22, §4.1, §4.3). Stdlib only.

KEEPALIVE_FORM, KEEPALIVE_COUNT, STARTTIMEOUT_S and TIMESTAMP_MODE are set by Task 21 from gate GA's probe lines (the
63-minute sessions on both real cameras), by the plan's rules; docs/w23-findings.md section A has the lines and the
`chosen:` line these must equal (test_constants_match_findings). One part stays an estimate: KEEPALIVE_COUNT's render
cap assumes the hub is 4 x slower than the laptop at rendering the plan; S5 measures the hub's publish time.
W-34 D6 later set STARTTIMEOUT_S to 60 (the chosen: line keeps gate GA's 30, with a note under it).
"""
WINDOW_S = 3600
SPACING_S = 60
LADDER_S = (60, 300, 900)
LADDER_RESET_IDLE_S = 3600
FLAP_SHORT_S = 300            # W-38 D6: a session with less video than this before a camera-side end is wasted
FLAP_S = (60, 120, 300, 600)  # W-38 D6: the flap wait after a short live session, by wasted-login count (last repeats)
FIXED_WAIT_S = 60
DEFAULT_LOGINS_PER_HOUR = 60   # W-33 D6: the hourly login ceiling when limits.json is absent
MAX_LOGINS_PER_HOUR = 60       # W-33 D7: the top of the settable range 1-60
W23_LOGINS_PER_HOUR = 3        # W-33 D8: the ceiling for an invalid limits.json (W-23's old cap)
SOCKET_TIMEOUT_S = 10.0
PUBLISH_HOLD_S = 5.0
FFMPEG_EXIT_GRACE_S = 1.0
ALARM_S = 4
STARTTIMEOUT_S = 60            # W-34 D6: slow-but-alive starts (gate GA chose 30; w23-findings keeps that line)
KEEPALIVE_FORM = "extend"      # gate GA: 3780 s on both cameras, keepalive_failed=0
KEEPALIVE_COUNT = 4320         # gate GA: max(4320, ceil(3780.319 / 5) = 757); render 0.248 s x 4 = 0.99 s <= 3 s
TIMESTAMP_MODE = "rtp"         # gate GA: rtp_ts_monotonic 1.0000 (>= 0.999), p99_dev <= 2 (<= 360) on every probe
TRIM_KEEP_S = 7 * 86400
EXIT_STOP, EXIT_TEMP, EXIT_AUTH, EXIT_CONFIG, EXIT_USAGE = 0, 75, 77, 78, 64
NAME_RE = r"^[a-z0-9_]{1,32}$"
END_EVENTS = frozenset({"auth_fail", "net_fail", "session_end", "output_end", "stop",
                        "start_timeout", "unknown_end", "protocol_fail"})
OUTPUT_STALL_S = 20            # W-27 D2: no byte into ffmpeg's stdin for this long ends the session
NO_VIDEO_S = 20                # W-27 D3: in P3, no access unit for this long while packets arrive ends it
OUT_IDLE_S = 15                # W-37 D1: go2rtc 1.9.14's read deadline for a publisher (pkg/rtsp/conn.go)
AUDIO_RATE = 16000             # gate GB (Task 15)
AUDIO_CHANNELS = 1             # gate GB (Task 15)
AUDIO_CLOCK = "arrival"        # gate GB (Task 15)
AUDIO_BITRATE = 64000          # W-25 D24: the larger of the two GB lines (cam1 32000, cam2 64000)
AUDIO_GAP_S = 1.0              # gate GB (Task 15)
AUDIO_ANCHOR_S = 1.0           # W-25 D26: the start window, seconds of real frames watched before the anchor
AUDIO_ANCHOR_CHECK_S = 10.0    # W-25 D27: anchor_ms compares the anchor with the window plus this many seconds
ST_MAX_MS = 600000             # W-34 D4: every st value is clamped to 0..600000 ms
ST_MAX_CALLS = 12              # W-34 D4, R1: login + 10 plan steps + one lazy reconnect
ST_MAX_BYTES = 384             # W-34 D4: the serialized st
LOGOUT_S = 1.5                 # W-34 D10: connect + send + one read of the logout
LOGOUT_RESERVE_S = 1.5         # W-34 D10: kept from a running alarm for the record and ffmpeg's kill
LOGOUT_MIN_S = 0.25            # W-34 D10: under this the frame is not sent (res skip)
