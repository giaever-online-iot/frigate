#!/usr/bin/env bash
# W-25 S1, S2, S3 (a)-(e) (spec §9) end to end on the LAPTOP, loopback only (no hub, no camera, no network):
#   the snap's go2rtc 1.9.14 and ffmpeg n8.1.1 (unsquashed from the local amd64 file) -> an exec stream with the switch-on
#   line `ezviz-source cam1 {output} audio#killsignal=15#killtimeout=5` (plan Task 12's form; the generator gets the
#   switch in Task 12, so here the line is written by hand, and S3(e) runs the generator's own switch-off line) -> the
#   real ezviz-source wrapper on the W-23 venv -> tests/ezviz/fakecam.py on 127.0.0.1 with --real-shape --audio.
#
# S3(d)'s bounds are spec D15's (a segment at least every 20 s, no detect stall over 10 s: one helper restart,
# measured on the video-only helper, findings R8 A); S3(b)'s timestamp count leaves out each consumer's 2-s start-up
# window (K1, spec D19); the push packs one AAC frame per RTP packet (`-muxdelay 0`, spec D17).
# S3(b) allows, at the Frigate-shaped consumer's real-to-silence handover only, the burst's shape: K1 lines on the audio
# stream in 39-43 s, each a step back of at most one AAC frame, at most HANDOVER_MAX (16, the fill's first burst) in
# all: plan Task 13 Part C found the cause outside our code, in the consumer's wall-clock stamps (spec D19; findings R11).
#
# No preload: the first consumer starts the helper. go2rtc has no GOP cache, so even that consumer can miss the first
# IDR; S1, S3(a) and S3(c) count frames from the first decoded keyframe and want no decoder error after it (rate()).
# S3(d) is the gate (D14), on the real helper: tests/ezviz/restart_gate.py --source exec with a private package copy
# whose constants.py differs in exactly three lines (SPACING_S 1, LADDER_S (1, 1, 1), and W-38's FLAP_S (1, 1, 1, 1), or the
# flap ladder's 60 s after a short session holds the restarts back) and whose state holds a ceiling-60
# limits.json (W-33), so N >= 3 helper restarts fit the login budget; the test asserts that diff.
# Mutants (plan Task 11 Step 3), each on a PRIVATE copy made with sed, each asserting the real check's verdict is FAIL:
#   S1m -max_interleave_delta 0.5s (output.py); S2m every real frame's PTS + 11520 (2 audio frames: the D26 anchor's
#   `pts = self._base + pos`, audio.py; W-25 rev 9, review r3: the package check proves the sed matched); S3bm on_video returns []
#   (no silence, audio.py); S3dm1 the wall-clock option cut from restart_gate.INPUTS["generic"]; S3dm2 the fake with
#   --desc43-sessions 1,1,1,1,1 (no silent session); S3dm3 --starts-ledger an empty file (exit 2, INVALID);
#   S3bm2 a private copy with MUXDELAY = [] (K1's window still catches it); S3dm4 every helper RESTART 12 s slower
#   (a private main.py sleeps before the gate when its ledger already holds a published record).
# Processes: every process runs in a session/process group this test created (restart_gate.py makes its own groups and
# kills them by PGID; its work dir is under this test's temp dir via TMPDIR); cleanup kills ours by PGID and the last
# checks assert that no process names the temp dir and that every check ran.
# Run it under: flock -w 3600 /tmp/claude-1000/chim-suites.lock bash tests/ezviz/serve-ezviz-audio.test.sh
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1
REPO=$PWD; T=$(mktemp -d); : > "$T/pgs"; : > "$T/results"
CODE=QZFAKECODEA   # the fixtures' canary login code (spec §4.5 markers), never a real one
# rev 5, spec D19 (rev 7), review I6, re-check N1: the handover's shape at the Frigate-shaped consumer's real-to-silence
# handover: every line on the audio stream, in 39-43 s, each at most one AAC frame back (t.py k1), and at most this many
# in all: the fill's first burst, 16 frames at 16 kHz. Task 13 Part C (findings R11) keeps 16: the helper's TS
# and the pushed stream step exactly one frame here; the consumer's wall-clock stamps (Frigate's
# `preset-rtsp-generic`, chosen by D14 2b) make the step back. The silence fill writes the gap's first second at
# once when the gap opens (spec §5.5), so its frames arrive together, which wall-clock stamping cannot spread.
# (3 tapped runs: helper TS steps 5760 at the handover; 15 runs: the fresh consumer's DTS steps 1024 in 39-43 s;
# 6 + 6 alternating runs: generic 6, 0, 4, 0, 0, 6 lines, the one-option cut without the wall clock 0 in all 6.)
HANDOVER_MAX=16

# shellcheck disable=SC2317  # cleanup runs from the EXIT trap
cleanup() {
  local j pg
  for j in $(jobs -p); do kill "$j" 2>/dev/null; done
  while read -r pg; do kill -TERM -- "-$pg" 2>/dev/null; done < "$T/pgs"
  for _ in $(seq 1 25); do
    left=0; while read -r pg; do pgrep -g "$pg" >/dev/null && left=1; done < "$T/pgs"
    [ "$left" = 0 ] && break; sleep 0.2
  done
  while read -r pg; do kill -KILL -- "-$pg" 2>/dev/null; done < "$T/pgs"
  rm -rf "$T"
}
trap cleanup EXIT
trap 'exit 130' INT TERM HUP
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; echo ok >> "$T/results"; else echo "FAIL - $1 [want $2 got $3]"; echo FAIL >> "$T/results"; fi; }
skip() { echo "SKIP - serve-ezviz-audio.test: $*"; exit 0; }
EV="$HOME/.cache/frigate-m7c-evidence"; SNAP_FILE="${M7C_AMD64_SNAP:-$EV/amd64/frigate_0.18.2_amd64.snap}"
SHA_FILE="${M7C_AMD64_SHA:-$EV/amd64.sha256}"
if [ ! -r "$SNAP_FILE" ] || [ ! -r "$SHA_FILE" ]; then skip "no local amd64 frigate file ($SNAP_FILE)"; fi
command -v unsquashfs >/dev/null || skip "no unsquashfs"
for tool in curl git pgrep setsid timeout; do command -v "$tool" >/dev/null || { echo "FAIL - $tool missing"; exit 1; }; done
python3 -I -c 'import yaml' 2>/dev/null || { echo "FAIL - python3 has no PyYAML (the generator needs it)"; exit 1; }
SNAP_SHA=$(sha256sum "$SNAP_FILE" | awk '{ print $1 }')
[ "$SNAP_SHA" = "$(awk 'NR == 1 { print $1 }' "$SHA_FILE")" ] || { echo "FAIL - the amd64 file does not match its sha256"; exit 1; }
PY=$(bash tests/ezviz/venv.sh) || { echo "FAIL - tests/ezviz/venv.sh"; exit 1; }
VENV=$(dirname "$(dirname "$PY")")

# --- tools from the snap file: go2rtc, ffmpeg and ffprobe (n8.1.1, in the 8.0 dir) ----------------------------------
X=$T/x
unsquashfs -q -n -d "$X" "$SNAP_FILE" usr/lib/ffmpeg/8.0/bin/ffmpeg usr/lib/ffmpeg/8.0/bin/ffprobe \
  usr/local/go2rtc/bin/go2rtc >/dev/null 2>&1
FF=$X/usr/lib/ffmpeg/8.0/bin/ffmpeg; FP=$X/usr/lib/ffmpeg/8.0/bin/ffprobe; G=$X/usr/local/go2rtc/bin/go2rtc
check "tools extracted from the snap file (ffmpeg, ffprobe, go2rtc)" 1 "$([ -x "$FF" ] && [ -x "$FP" ] && [ -x "$G" ] && echo 1 || echo 0)"
GV=$("$G" -version 2>&1 | head -1); FV=$("$FF" -version 2>&1 | head -1)
echo "info - snap file sha256 $SNAP_SHA"; echo "info - go2rtc: $GV"; echo "info - ffmpeg: $FV"
check "go2rtc from the snap file is 1.9.14 [$GV]" 1 "$(case "$GV" in "go2rtc version 1.9.14 "*) echo 1;; *) echo 0;; esac)"

# --- the media: the W-23 clip (fixtures.make_es: 1080p25 H.265, IDR every 2 s), a 10-s tone, the S2 click pair -------
CLIP=$T/clip.h265; TONE=$T/tone.aac; AV=$T/av; mkdir -p "$AV"
"$PY" -I -c 'import sys, pathlib; sys.path.insert(0, sys.argv[1]); import fixtures; fixtures.make_es(sys.argv[2], pathlib.Path(sys.argv[3]))' \
  "$REPO/tests/ezviz" "$FF" "$CLIP" 2> "$T/clip.err"
"$FF" -v error -nostdin -f lavfi -i sine=f=440:r=16000:d=10 -c:a aac -b:a 32k -ac 1 -f adts -y "$TONE" 2> "$T/tone.err"
"$PY" -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import fixtures; fixtures.make_av_click(sys.argv[2], sys.argv[3], 4.0, seconds=8)' \
  "$REPO/tests/ezviz" "$FF" "$AV" 2> "$T/av.err"
AVC=$AV/clip.hevc; AVT=$AV/tone.aac
check "media: clip (make_es), 10-s 440 Hz tone, S2 click pair (make_av_click at 4 s, 8 s long) [$(stat -c %s "$CLIP" "$TONE" "$AVC" "$AVT" 2>/dev/null | tr '\n' ' ')bytes]" \
  1 "$([ -s "$CLIP" ] && [ -s "$TONE" ] && [ -s "$AVC" ] && [ -s "$AVT" ] && echo 1 || echo 0)"
CLOCK=$(sed -n 's/^AUDIO_CLOCK = "\([a-z]*\)".*/\1/p' spike/ezviz/ezviz_source/constants.py)
SHARED=(); [ "$CLOCK" = shared ] && SHARED=(--audio-shared)
echo "info - AUDIO_CLOCK=$CLOCK"

# --- small tools ----------------------------------------------------------------------------------------------------
cat > "$T/t.py" <<'EOF'
import json, os, re, subprocess, sys
from fractions import Fraction
# K1 (spec D19): the A3 m5 count without each consumer's 2-s start-up window
K1_WARN = re.compile(r"non monotonically|non-monotonic|backward|timestamp|queue input", re.I)
K1_NM = re.compile(r"\[([av])ost#0:(\d+)/[^\]]*\] Non-monotonic DTS; previous: (-?\d+), current: (-?\d+);")   # file #0
K1_HANDOVER = (39.0, 43.0)       # rev 5, spec D19 (rev 6): the fake's real-to-silence handover (--audio-gap 40:30)
K1_FRAME = Fraction(1024, 16000)  # rev 5: one AAC frame at the fake's 16 kHz, in seconds
K1_UNSET = "Timestamps are unset in a packet"
def time_bases(fp, src):
    """{output stream index: time base}: from an .mp4 segment by ffprobe, else from a framecrc file's `#tb` lines."""
    if not os.path.exists(src):
        return {}
    if src.endswith(".mp4"):
        out = subprocess.run([fp, "-v", "error", "-show_entries", "stream=index,time_base", "-of", "csv=p=0", src],
                             capture_output=True, text=True, timeout=60).stdout
        return {int(i): Fraction(tb) for i, tb in (ln.split(",") for ln in out.split())}
    tbs = {}
    for ln in open(src, errors="replace"):
        m = re.match(r"#tb (\d+): (\d+)/(\d+)", ln)
        if m:
            tbs[int(m.group(1))] = Fraction(int(m.group(2)), int(m.group(3)))
    return tbs
def k1(fp, err, src):
    """A3 m5's lines in <err>, less K1's window: a Non-monotonic DTS line whose `previous:` DTS is under 2 s of its
    stream, and the first `Timestamps are unset` line. Only output file #0 is excused (both consumers record there:
    the fresh consumer's framecrc, the Frigate-shaped one's segments; its detect output is #1, whose time bases the
    segment does not give). A stream whose time base is unknown is excused nothing.
    rev 5 (spec D19, rev 6; review I6): returns "n h". h counts the lines of the measured exception, an audio line
    whose `previous:` lies in K1_HANDOVER and whose step back is at most one AAC frame; n counts every other line."""
    tbs, n, h, unset_seen = time_bases(fp, src), 0, 0, False
    for ln in open(err, errors="replace"):
        if not K1_WARN.search(ln):
            continue
        m = K1_NM.search(ln)
        if m and int(m.group(2)) in tbs:
            tb, prev, cur = tbs[int(m.group(2))], int(m.group(3)), int(m.group(4))
            if prev * tb < 2:
                continue
            if m.group(1) == "a" and K1_HANDOVER[0] <= prev * tb <= K1_HANDOVER[1] and 0 < (prev - cur) * tb <= K1_FRAME:
                h += 1
                continue
        if K1_UNSET in ln and not unset_seen:
            unset_seen = True
            continue
        n += 1
    return "%d %d" % (n, h)
def recs(p):
    try:
        data = open(p, "rb").read()
    except FileNotFoundError:
        return []
    out = []
    for line in data.split(b"\n")[:-1]:          # a torn last line is not a record
        try:
            out.append(json.loads(line))
        except ValueError:
            pass
    return out
def first(path, key, thr):
    t = None
    try:
        lines = open(path).read().splitlines()
    except OSError:
        return None
    for ln in lines:
        if ln.startswith("frame:"):
            m = re.search(r"pts_time:(\S+)", ln)
            t = float(m.group(1)) if m else None
        elif ln.startswith(key + "="):
            try:
                v = float(ln.split("=", 1)[1])
            except ValueError:
                continue
            if v > thr and t is not None:
                return t
    return None
cmd, args = sys.argv[1], sys.argv[2:]
if cmd == "count":          # count LEDGER EV
    print(sum(1 for r in recs(args[0]) if r["ev"] == args[1]))
elif cmd == "evs":          # evs LEDGER
    print(" ".join(r["ev"] for r in recs(args[0])))
elif cmd == "stat":         # stat STATS KEY: a fake camera counter
    try:
        print(json.load(open(args[0])).get(args[1], 0))
    except (OSError, ValueError):
        print(0)
elif cmd == "medias":       # medias < /api/streams?src=cam1: the producers' medias, sorted, "|"-joined
    try:
        d = json.load(sys.stdin)
        print("|".join(sorted(m for p in d.get("producers") or [] for m in p.get("medias") or [])))
    except (ValueError, AttributeError, TypeError):
        print("")
elif cmd == "fc":           # fc FRAMECRC STREAM: "frames fps max_gap_s" of one stream (pts in its #tb)
    tb, pts = {}, []
    try:
        lines = open(args[0]).read().splitlines()
    except OSError:
        lines = []
    for ln in lines:
        m = re.match(r"#tb (\d+): (\d+)/(\d+)", ln)
        if m:
            tb[m.group(1)] = int(m.group(2)) / int(m.group(3))
        elif not ln.startswith("#") and ln.strip():
            f = [x.strip() for x in ln.split(",")]
            if f[0] == args[1]:
                pts.append(int(f[2]) * tb.get(f[0], 0))
    pts.sort()
    span = pts[-1] - pts[0] if len(pts) > 1 else 0
    gap = max((b - a for a, b in zip(pts, pts[1:])), default=99)
    print("%d %.2f %.3f" % (len(pts), (len(pts) - 1) / span if span else 0, gap))
elif cmd == "rate":         # rate LOG WINDOW: "video audio errors_after errors_before lead_in key0" (see rate() below)
    w, first, key, v, a, after, before = float(args[1]), None, 0, 0, 0, 0, 0
    try:
        lines = open(args[0], errors="replace").read().splitlines()
    except OSError:
        lines = []
    for ln in lines:
        m = re.search(r" pts_time:([-0-9.]+)", ln)
        if "Parsed_showinfo" in ln and m:
            t = float(m.group(1))
            if first is None:
                first, key = t, int(bool(re.search(r" n: *0 ", ln)) and " iskey:1 " in ln)
            v += t < first + w
        elif "Parsed_ashowinfo" in ln and m:
            a += first is not None and first <= float(m.group(1)) < first + w
        elif re.search(r"\[(hevc|aac) @|rror", ln):
            if first is None:
                before += 1
            else:
                after += 1
    print("%d %d %d %d %s %d" % (v, a, after, before, "%.3f" % first if first is not None else "99", key))
elif cmd == "offsets":      # offsets V.txt A.txt: W-25 rev 9 (S2): every white frame's nearest click, "n maxabs_ms list"
    def events(path, key, thr):
        t, out = None, []
        for ln in open(path, errors="replace"):
            m = re.search(r"pts_time:([\d.]+)", ln)
            if m:
                t = float(m.group(1))
            elif ln.startswith(key + "="):
                try:
                    v = float(ln.split("=", 1)[1])
                except ValueError:
                    continue
                if v > thr and t is not None and (not out or t - out[-1] > 0.5):   # one event per 0.5 s
                    out.append(t)
        return out
    w = events(args[0], "lavfi.signalstats.YAVG", 200)
    c = events(args[1], "lavfi.astats.Overall.Peak_level", -6)
    d = [round((min(c, key=lambda y: abs(y - x)) - x) * 1000) for x in w] if c else []
    print("%d %s %s" % (len(d), max((abs(x) for x in d), default="none"), ",".join("%+d" % x for x in d) or "-"))
elif cmd == "offset":       # offset V.txt A.txt: the first white frame, the first click, their distance in ms
    tv = first(args[0], "lavfi.signalstats.YAVG", 200)
    ta = first(args[1], "lavfi.astats.Overall.Peak_level", -6)
    print("%s %s %s" % (tv, ta, "none" if tv is None or ta is None else "%.0f" % ((ta - tv) * 1000)))
elif cmd == "k1":           # k1 FFPROBE ERR SRC: "n h" (see k1() above)
    print(k1(args[0], args[1], args[2]))
elif cmd == "fcmd":         # fcmd FF URL SEGDIR: restart_gate.frigate_cmd(ff, url, "generic", segdir), NUL-separated
    sys.path.insert(0, args[3])
    import restart_gate
    from pathlib import Path
    sys.stdout.write("\0".join(restart_gate.frigate_cmd(args[0], args[1], "generic", Path(args[2]))) + "\0")
elif cmd == "seg":          # seg FFPROBE FILE: "complete frames fps max_gap_s" of the video packets
    r = subprocess.run([args[0], "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time",
                        "-of", "csv=p=0", args[1]], capture_output=True, text=True)
    pts = sorted(float(x.strip().rstrip(",")) for x in r.stdout.split() if x.strip().rstrip(",") not in ("", "N/A"))
    span = pts[-1] - pts[0] if len(pts) > 1 else 0
    gap = max((b - a for a, b in zip(pts, pts[1:])), default=99)
    print("%d %d %.2f %.3f" % (r.returncode == 0 and r.stderr == "" and len(pts) > 0, len(pts),
                               (len(pts) - 1) / span if span else 0, gap))
elif cmd == "argv":         # argv PID FF URL: 1 if /proc/PID/cmdline is output.child_argv(FF, URL, "rtp")
    from ezviz_source import output
    got = open("/proc/%s/cmdline" % args[0], "rb").read().split(b"\0")[:-1]
    want = [w.encode() for w in output.child_argv(args[1], args[2], "rtp")]
    print(1 if got == want else 0)
    if got != want:
        sys.stderr.write("argv got  %r\nargv want %r\n" % (got, want))
elif cmd == "pmt":          # pmt TS: 1 if the first PMT section (PID 0x1000) on the wire is mpegts.PMT
    from ezviz_source import mpegts
    data = open(args[0], "rb").read()
    sec = None
    for o in range(0, len(data) - 187, 188):
        p = data[o:o + 188]
        if p[0] != 0x47 or ((p[1] & 0x1F) << 8 | p[2]) != mpegts.PMT_PID or not p[1] & 0x40:
            continue
        i = 4 + (1 + p[4] if p[3] & 0x20 else 0)
        s = p[i + 1 + p[i]:]
        sec = s[:3 + ((s[1] & 0x0F) << 8 | s[2])]
        break
    print("%d %s" % (sec == mpegts.PMT, sec.hex() if sec else "none"))
elif cmd == "gen":          # gen YAML: the cam1 exec line and its preload (the generator's output)
    import yaml
    d = yaml.safe_load(open(args[0]))
    print("%s|%s" % ((d.get("streams") or {}).get("cam1"), (d.get("preload") or {}).get("cam1")))
EOF
t() { "$PY" -I "$T/t.py" "$@"; }
printf '%s\n' '[aost#0:1/copy] Non-monotonic DTS; previous: 1026, current: 1000; changing to 1027.' \
  '[aost#0:1/copy] Non-monotonic DTS; previous: 40000, current: 39000; changing to 40001.' \
  '[segment @ 0x1] Timestamps are unset in a packet for stream 0.' \
  '[segment @ 0x1] Timestamps are unset in a packet for stream 0.' \
  '[aost#0:1/copy] Non-monotonic DTS; previous: 644782, current: 644780; changing to 644783.' \
  '[aost#0:1/copy] Non-monotonic DTS; previous: 645000, current: 640000; changing to 645001.' > "$T/k1.err"
printf '#tb 0: 1/90000\n#tb 1: 1/16000\n' > "$T/k1.fc"
check "K1 self-check (spec D19; rev 5, I6): 6 lines; 1026 and the first unset line excused; 644782->644780 (40.3 s, 2 ticks) is the handover; 3 count" \
  "3 1" "$(t k1 "$FP" "$T/k1.err" "$T/k1.fc")"
now() { date +%s.%N; }
port() { python3 -I -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1])'; }
wait_until() { local end=$((SECONDS + $1)); shift; while [ "$SECONDS" -lt "$end" ]; do "$@" && return 0; sleep 0.2; done; "$@"; }
absle() { awk -v a="$1" -v b="$2" 'BEGIN { if (a == "none" || a == "") { print 0; exit } if (a < 0) a = -a; print (a <= b) ? 1 : 0 }'; }

# spawn PGFILE OUT ERR CMD...: CMD becomes the leader of a new session; its PID (= its PGID) goes to PGFILE and $T/pgs.
spawn() {
  local pgf=$1 out=$2 err=$3; shift 3; : > "$pgf"
  # shellcheck disable=SC2016  # $$ and $1 belong to the inner shell
  setsid bash -c 'echo $$ > "$1"; shift; exec "$@"' _ "$pgf" "$@" > "$out" 2> "$err" < /dev/null &
  for _ in $(seq 1 50); do [ -s "$pgf" ] && break; sleep 0.1; done
  cat "$pgf" >> "$T/pgs"; cat "$pgf"
}
# stop_group PG: SIGTERM to the whole group, up to 10 s, then SIGKILL; prints how many processes are left.
stop_group() {
  kill -TERM -- "-$1" 2>/dev/null
  for _ in $(seq 1 50); do pgrep -g "$1" >/dev/null || break; sleep 0.2; done
  kill -KILL -- "-$1" 2>/dev/null
  for _ in $(seq 1 25); do pgrep -g "$1" >/dev/null || break; sleep 0.2; done
  pgrep -g "$1" | wc -l
}
gone() { ! pgrep -g "$1" >/dev/null; }
wait_gone() { wait_until "$2" gone "$1" || stop_group "$1" > /dev/null; }
ledger() { echo "$1/common/ezviz/state/cam1.ledger"; }
st() { t stat "$1/fake.json" "$2"; }
url() { echo "rtsp://127.0.0.1:$(cat "$1/pr")/cam1"; }
api_up() { [ "$(curl -s --noproxy '*' -m 5 -o /dev/null -w '%{http_code}' "http://127.0.0.1:$(cat "$1/pa")/api/streams")" != 000 ]; }
medias() { curl -s --noproxy '*' -m 5 "http://127.0.0.1:$(cat "$1/pa")/api/streams?src=cam1" | t medias; }
published() { [ "$(t count "$(ledger "$1")" published)" -ge 1 ]; }
pub_or_gone() { published "$1" || gone "$2"; }
segs_ge() { [ "$(find "$1" -name '*.mp4' | wc -l)" -ge "$2" ]; }
hsays() { grep -c "DBG \[exec\] ezviz-source cam1: $2" "$1/g.log"; }   # the helper's stderr lines, in go2rtc's log
VPAT="signalstats,metadata=print:key=lavfi.signalstats.YAVG:file="
APAT="asetnsamples=n=160,astats=metadata=1:reset=1,ametadata=print:key=lavfi.astats.Overall.Peak_level:file="
ON_LINE='exec:%s/bin/ezviz-source cam1 {output} audio#killsignal=15#killtimeout=5'      # plan Task 12's switch-on line

# slowrestart P (rev 5, review I3): a private main.py that sleeps 12 s before the gate when its ledger already holds
# a published record, so every RESTART is slow and the first start is not (a slow first start trips the Frigate-shaped
# consumer's 10-s -timeout and makes the run INVALID, spec D15). One added line, before `h = Helper(...)`.
SLOW='    lp0 = paths.state_dir() / (argv[0] + ".ledger"); time.sleep(12 if lp0.exists() and any(r["ev"] == "published" for r in ledger.read_path(lp0)) else 0)   # S3dm4 (rev 5, I3)'
slowrestart() {
  "$PY" -I -c 'import sys
p, line = sys.argv[1], sys.argv[2]
s = open(p).read()
a = "    h = Helper(argv[0], argv[1], len(argv) == 3)\n"
assert s.count(a) == 1, "anchor"
open(p, "w").write(s.replace(a, line + "\n" + a))' "$1/main.py" "$SLOW"
}

# limits60 E: the W-33 ceiling at its top, 60 logins an hour, as limits.json under $SNAP_COMMON/ezviz (W-33 D7)
limits60() { mkdir -p "$1/common/ezviz" && chmod 700 "$1/common/ezviz"; printf '{"logins_per_hour": 60}\n' > "$1/common/ezviz/limits.json"; chmod 600 "$1/common/ezviz/limits.json"; }

# tap E (rev 5, Task 13 Part C): the helper's ffmpeg child reads its stdin through tee; the TS goes to $E/helper.ts
tap() {
  local b=$1/snap/usr/lib/ffmpeg/8.0/bin
  rm -f "$b/ffmpeg"
  printf '#!/bin/sh\ntee -a %s | exec %s "$@"\n' "$1/helper.ts" "$FF" > "$b/ffmpeg"; chmod 755 "$b/ffmpeg"
}

# mkenv ID MUTATION: a fake $SNAP (the real ezviz-source wrapper, the snap's ffmpeg), $SNAP_DATA, $SNAP_COMMON.
#   MUTATION none (the venv: the real package) | budget (S3(d): constants.py SPACING_S 1, LADDER_S (1, 1, 1), FLAP_S (1, 1, 1, 1) (W-38 D6), and a
#   ceiling-60 limits.json, W-33) | budget+slowrestart (S3dm4) | interleave (S1m) | anchor (S2m) | nosilence (S3bm) | nomuxdelay (S3bm2): a PRIVATE package copy run by a python3.12 shim, as
#   serve-ezviz.test.sh's 12m does. The diff against spike/ezviz/ezviz_source is asserted to be exactly the named lines.
mkenv() {
  local E=$T/$1 mut=$2 s d want
  s=$E/snap
  mkdir -p "$s/bin" "$s/opt" "$s/usr/lib/ffmpeg/8.0/bin" "$E/data/ezviz/cameras" "$E/common"
  chmod 700 "$E/data/ezviz/cameras"
  cp spike/bin/ezviz-source "$s/bin/"
  ln -s "$FF" "$s/usr/lib/ffmpeg/8.0/bin/ffmpeg"
  port > "$E/pr"; port > "$E/pa"
  if [ "$mut" = none ]; then ln -s "$VENV" "$s/opt/ezviz-py"; return 0; fi
  mkdir -p "$s/opt/ezviz-py/bin" "$E/pkg"; cp -r spike/ezviz/ezviz_source "$E/pkg/"
  local P=$E/pkg/ezviz_source
  case "$mut" in
    nomuxdelay) sed -i 's/^MUXDELAY = \["-muxdelay", "0"\]$/MUXDELAY = []/' "$P/output.py"; want='> MUXDELAY = []|' ;;
    budget+slowrestart) sed -i -e 's/^SPACING_S = 60$/SPACING_S = 1/' -e 's/^LADDER_S = (60, 300, 900)$/LADDER_S = (1, 1, 1)/' -e 's/^FLAP_S = (60, 120, 300, 600) .*$/FLAP_S = (1, 1, 1, 1)/' "$P/constants.py"
            limits60 "$E"
            slowrestart "$P"
            want="> SPACING_S = 1|> LADDER_S = (1, 1, 1)|> FLAP_S = (1, 1, 1, 1)|> $SLOW|" ;;
    budget) sed -i -e 's/^SPACING_S = 60$/SPACING_S = 1/' -e 's/^LADDER_S = (60, 300, 900)$/LADDER_S = (1, 1, 1)/' -e 's/^FLAP_S = (60, 120, 300, 600) .*$/FLAP_S = (1, 1, 1, 1)/' "$P/constants.py"
            limits60 "$E"
            want="> SPACING_S = 1|> LADDER_S = (1, 1, 1)|> FLAP_S = (1, 1, 1, 1)|" ;;
    budget+noK2) sed -i -e 's/^SPACING_S = 60$/SPACING_S = 1/' -e 's/^LADDER_S = (60, 300, 900)$/LADDER_S = (1, 1, 1)/' -e 's/^FLAP_S = (60, 120, 300, 600) .*$/FLAP_S = (1, 1, 1, 1)/' "$P/constants.py"
            limits60 "$E"
            sed -i 's/^ANALYZE = \["-analyzeduration", "500000"\]$/ANALYZE = []/' "$P/output.py"
            want='> SPACING_S = 1|> LADDER_S = (1, 1, 1)|> FLAP_S = (1, 1, 1, 1)|> ANALYZE = []|' ;;
    interleave) sed -i 's/"-max_interleave_delta", "500000"/"-max_interleave_delta", "0.5s"/' "$P/output.py"
            want=$(grep -- '"-max_interleave_delta", "500000"' spike/ezviz/ezviz_source/output.py | sed 's/"500000"/"0.5s"/; s/^/> /; s/$/|/') ;;
    # anchor (S2m, W-25 rev 9 r3): every real frame's PTS + 11520 ticks (2 audio frames) at D26's one PTS line, so the
    # whole session's audio moves by exactly 2 frames (rev 9 drops, never snaps: nothing absorbs it). If the sed stops
    # matching, the diff is empty and the package check below fails: the mutant cannot silently stop mutating.
    anchor) sed -i 's/^        pts = self\._base + pos$/        pts = self._base + pos + 11520   # S2m/' "$P/audio.py"
            want="> $(printf '%s' '        pts = self._base + pos + 11520   # S2m')|" ;;
    nosilence) sed -i 's/^        if not self._started:$/        if True:                               # S3bm: on_video returns []/' "$P/audio.py"
            want="> $(grep -- '^        if not self._started:$' spike/ezviz/ezviz_source/audio.py | sed 's/if not self._started:/if True:                               # S3bm: on_video returns []/')|" ;;
  esac
  cat > "$s/opt/ezviz-py/bin/python3.12" <<EOF
#!/bin/sh
# private package only: the venv's python with $E/pkg first on sys.path; any other call is the venv's
[ "\$1 \$2 \$3 \$4" = "-I -B -m ezviz_source.main" ] || exec "$VENV/bin/python3.12" "\$@"
shift 4
exec "$VENV/bin/python3.12" -I -B -c 'import sys, runpy; sys.path.insert(0, sys.argv.pop(1)); runpy.run_module(sys.argv.pop(1), run_name="__main__", alter_sys=True)' "$E/pkg" ezviz_source.main "\$@"
EOF
  chmod 755 "$s/opt/ezviz-py/bin/python3.12"
  d=$(diff -r -x __pycache__ spike/ezviz/ezviz_source "$P")
  check "$1: private helper package = the real one with only the $mut lines changed [$(printf '%s\n' "$d" | grep '^>' | tr '\n' '|')]" \
    "$want 0" "$(printf '%s\n' "$d" | grep '^>' | tr '\n' '|') $(printf '%s\n' "$d" | grep -c '^Only in ')"
  # every changed line is the named one: as many removed lines as added ones
  [ "$(printf '%s\n' "$d" | grep -c '^<')" = "$(printf '%s\n' "$d" | grep -c '^>')" ] || echo "info - $1: unequal diff: $d"
}

# start_fake ENV ARGS...: one fake camera on 127.0.0.1 (a random port), its camera file.
start_fake() {
  local E=$1; shift
  spawn "$E/pg.fake" /dev/null "$E/fake.err" "$PY" -I "$REPO/tests/ezviz/fakecam.py" --code "$CODE" \
    --stats "$E/fake.json" --port-file "$E/fake.port" "$@" > /dev/null
  wait_until 15 test -s "$E/fake.port"
  printf 'host=127.0.0.1\nport=%s\nserial=TESTCAM-0001\nlogin=%s\n' "$(cat "$E/fake.port")" "$CODE" \
    > "$E/data/ezviz/cameras/cam1.conf"
  chmod 600 "$E/data/ezviz/cameras/cam1.conf"
}
# g2rcfg ENV LINE [preload]: go2rtc's config: API and RTSP on free loopback ports, no WebRTC/SRTP listener; the exec
# module at debug, so go2rtc logs each line the helper writes to stderr ("DBG [exec] ezviz-source cam1: ..."; at info
# it logs them only inside the error of an exec that never published).
g2rcfg() {
  { printf 'log:\n  format: text\n  exec: debug\napi:\n  listen: "127.0.0.1:%s"\nrtsp:\n  listen: "127.0.0.1:%s"\nwebrtc:\n  listen: ""\nsrtp:\n  listen: ""\nstreams:\n  cam1: "%s"\n' \
      "$(cat "$1/pa")" "$(cat "$1/pr")" "$2"
    [ "${3:-}" = preload ] && printf 'preload:\n  cam1: video\n'; } > "$1/g.yaml"
}
# start_g2r ENV: go2rtc under timeout in its own group, with the snap env the wrapper needs.
start_g2r() {
  local E=$1
  spawn "$E/pg.g" "$E/g.log" "$E/g.log.err" env -i PATH=/usr/bin:/bin HOME="$E" LANG=C.UTF-8 SNAP="$E/snap" \
    SNAP_DATA="$E/data" SNAP_COMMON="$E/common" timeout 900 "$G" -config "$E/g.yaml" > /dev/null
  wait_until 20 api_up "$E"
}
teardown() {   # ENV ID: stop go2rtc and the fake; check the groups are empty
  local lg lf; lg=$(stop_group "$(cat "$1/pg.g")"); lf=$(stop_group "$(cat "$1/pg.fake")")
  check "$2: teardown, groups empty" "0 0" "$lg $lf"
}
# rate ENV NAME WINDOW: a fresh go2rtc consumer that decodes video and audio for WINDOW + 3 s with showinfo/ashowinfo
# (and framecrc to a file); prints "video audio errors_after errors_before lead_in key0" for the WINDOW seconds after its
# first decoded video frame. As serve-ezviz.test.sh's rate(): go2rtc has no GOP cache, and a consumer whose PLAY lands
# after the producer's first packets (the producer is started by this very consumer, ~2 ms earlier) misses the first
# IDR, so its decoder rejects the frames before the next one ("Could not find ref with POC"): that is the join, not the
# stream. Decoder errors after the first decoded frame count; the ones before it are reported as join errors.
rate() {
  local pg
  pg=$(spawn "$1/pg.$2" /dev/null "$1/$2.log" timeout $(($3 + 90)) "$FF" -hide_banner -nostdin -loglevel info \
    -rtsp_transport tcp -i "$(url "$1")" -t $(($3 + 3)) -map 0:v -map 0:a -vf showinfo -af ashowinfo -f framecrc "$1/$2.fc")
  wait_gone "$pg" $(($3 + 150))
  t rate "$1/$2.log" "$3"
}
# consume ENV NAME SECONDS LOGLEVEL: a fresh go2rtc consumer that decodes video and audio to framecrc (S3(b)).
consume() {
  local pg
  pg=$(spawn "$1/pg.$2" /dev/null "$1/$2.err" timeout $(($3 + 90)) "$FF" -hide_banner -nostdin -loglevel "$4" \
    -rtsp_transport tcp -i "$(url "$1")" -t "$3" -map 0:v -map 0:a -f framecrc "$1/$2.fc")
  echo "$pg"
}

# ---------------------------------------------------------------- S1 / S1m
scen_S1() {
  local id=$1 mut=$2 E=$T/$1 md v a er eb li k0 lo pon pred info pv pa rp
  mkenv "$id" "$mut"; start_fake "$E" --es "$CLIP" --real-shape --audio "$TONE"
  # shellcheck disable=SC2059  # the line is the format
  g2rcfg "$E" "$(printf "$ON_LINE" "$E/snap")"; start_g2r "$E"
  rate "$E" s1 10 > "$E/s1.res" & rp=$!
  wait_until 60 published "$E"; sleep 1; md=$(medias "$E"); echo "$md" > "$E/medias"
  wait "$rp"; read -r v a er eb li k0 < "$E/s1.res"
  lo=$(st "$E" logins_ok); pon=$(hsays "$E" 'published audio=on aac/16000/1')
  pv=0; case "|$md|" in *"|video, recvonly, H265|"*) pv=1;; esac
  pa=0; case "|$md|" in *"|audio, recvonly, MPEG4-GENERIC/16000|"*) pa=1;; esac
  pred=$([ "$pv$pa" = 11 ] && [ "$v" -ge 250 ] && [ "$a" -ge 140 ] && [ "$er" = 0 ] && [ "$k0" = 1 ] && [ "$lo" = 1 ] && echo 1 || echo 0)
  info="producer medias=[$md]; consumer, 10 s from its first decoded frame: video=$v audio=$a frames, decoder errors after it=$er (join errors before it=$eb, lead-in $li s, first frame key=$k0); fake logins_ok=$lo; helper 'published audio=on' lines=$pon; ledger: $(t evs "$(ledger "$E")")"
  if [ "$mut" = none ]; then
    check "S1: switch on -> go2rtc lists video H265 + audio MPEG4-GENERIC/16000; a consumer gets >= 250 video and >= 140 audio frames in 10 s, 0 decoder errors once synced on a keyframe; 1 login [$info]" 1 "$pred"
    check "S1: the helper said published audio=on aac/16000/1 (in go2rtc's log)" 1 "$pon"
  else
    check "S1m: S1's own verdict is FAIL under -max_interleave_delta 0.5s [$info]" 0 "$pred"
    check "S1m: no producer media and no video frame (ffmpeg refuses 0.5s: no push) [medias=[$md] video=$v]" "0 0" "$(printf '%s' "$md" | grep -c .) $v"
  fi
  teardown "$E" "$id"
}

# ---------------------------------------------------------------- S2 / S2m: lip-sync at two consumers
# The click pair (make_av_click, 8 s, click at 4 s; the tone without the encoder's priming frame and exactly 125 AAC
# frames, so the fake's audio loop equals the clip's 200 pictures and every loop's click lines up with its white frame).
# The fresh consumer starts the session and measures the clip's first white frame and click (stream time 4 s). The
# Frigate-shaped consumer (--input generic: wall-clock stamps) joins the running session, as Frigate joins a preloaded
# stream, 3 s after `published`: past the helper ffmpeg's start-up burst (it writes its ~5 s mpegts probe backlog at
# once, which wall-clock stamping squeezes into a fraction of a second); it records the first white frame and click
# after its join (stream time 12 s) in its first segment.
# W-25 rev 9 (spec S2, D26, D27): scen_S2 ID MUT [FAKE OPTIONS] runs the fake with the options given (the matrix:
# --audio-steps tick10, --audio-first-late, --hold); the fresh consumer reads W25_S2_T s (default 24: clicks at 4, 12
# and 20 s) and every white frame's nearest click must be within 100 ms, as many as the read holds; the helper's end
# line must give anchor_ms <= 40 (D27's bound; AUDIO_CLOCK "arrival", review r4).
scen_S2() {
  local id=$1 mut=$2 E=$T/$1 fpg pg fc seg tv ta d ftv fta fd pred info segs n mx ds want an end
  shift 2
  mkenv "$id" "$mut"; start_fake "$E" --es "$AVC" --real-shape --audio "$AVT" --click-at 4 "${SHARED[@]}" "$@"
  # shellcheck disable=SC2059
  g2rcfg "$E" "$(printf "$ON_LINE" "$E/snap")"; start_g2r "$E"
  pg=$(spawn "$E/pg.c2" /dev/null "$E/s2.err" timeout 120 "$FF" -hide_banner -nostdin -v error -rtsp_transport tcp \
    -i "$(url "$E")" -t "${W25_S2_T:-24}" -vf "${VPAT}$E/v.txt" -af "${APAT}$E/a.txt" -f null -)
  wait_until 60 published "$E"; sleep 3
  mkdir -p "$E/segs"; mapfile -d '' fc < <(t fcmd "$FF" "$(url "$E")" "$E/segs" "$REPO/tests/ezviz")
  fpg=$(spawn "$E/pg.fr" /dev/null "$E/fr.err" timeout 180 "${fc[@]}")
  wait_gone "$pg" 150
  wait_until 60 segs_ge "$E/segs" 2
  stop_group "$fpg" > /dev/null
  segs=$(find "$E/segs" -name '*.mp4' | sort | tr '\n' ' ')
  seg=$(find "$E/segs" -name '*.mp4' | sort | head -1)
  timeout 120 "$FF" -hide_banner -nostdin -v error -i "$seg" -vf "${VPAT}$E/fv.txt" -af "${APAT}$E/fa.txt" -f null - 2> "$E/fseg.err"
  read -r tv ta d < <(t offset "$E/v.txt" "$E/a.txt"); read -r ftv fta fd < <(t offset "$E/fv.txt" "$E/fa.txt")
  read -r n mx ds < <(t offsets "$E/v.txt" "$E/a.txt")
  want=$(( (${W25_S2_T:-24} - 1 - 4) / 8 + 1 ))                            # white frames at 4 + 8k s inside the read
  pred=$([ "$n" -ge "$want" ] && [ "$(absle "$mx" 100)" = 1 ] && [ "$(absle "$fd" 100)" = 1 ] && echo 1 || echo 0)
  wait_until 30 grep -q 'ezviz-source cam1: stop audio ' "$E/g.log"
  end=$(grep -o 'ezviz-source cam1: stop audio .*' "$E/g.log" | head -1)
  an=$(printf '%s\n' "$end" | sed -n 's/.* anchor_ms=\([0-9]*\) .*/\1/p')
  info="fake options: ${*:-none}; fresh consumer: white frame $tv s, click $ta s, audio-video $d ms, every pair ($n of $want wanted): $ds ms; Frigate-shaped (generic) recorded segment 1: white $ftv s, click $fta s, $fd ms; segments: $(echo "$segs" | wc -w); stderr lines fresh/frigate/segment analysis=$(grep -c . "$E/s2.err")/$(grep -c . "$E/fr.err")/$(grep -c . "$E/fseg.err"); AUDIO_CLOCK=$CLOCK"
  echo "evidence - $id: $info"
  if [ "$mut" = none ]; then
    check "$id: lip-sync: every white frame and its click within 100 ms at the fresh consumer, the first in the Frigate-shaped recording [$info]" 1 "$pred"
    check "$id: the helper's end line gives anchor_ms <= 40 (D27) [$end]" 1 "$([ -n "$an" ] && [ "$an" -le 40 ] && echo 1 || echo 0)"
  else
    check "S2m: S2's own verdict is FAIL with every real frame's PTS + 11520 (2 audio frames, D26's base + pos line) [$info]" 0 "$pred"
  fi
  teardown "$E" "$id"
}

# ---------------------------------------------------------------- S3(a): no 0x43 -> audio=silent, the same producer
scen_S3a() {
  local E=$T/S3a md v a er eb li k0 sil rp
  mkenv S3a none; start_fake "$E" --es "$CLIP" --real-shape --audio "$TONE" --no-desc43
  # shellcheck disable=SC2059
  g2rcfg "$E" "$(printf "$ON_LINE" "$E/snap")"; start_g2r "$E"
  rate "$E" s3a 10 > "$E/s3a.res" & rp=$!
  wait_until 60 published "$E"; sleep 1; md=$(medias "$E"); echo "$md" > "$E/medias"
  wait "$rp"; read -r v a er eb li k0 < "$E/s3a.res"; sil=$(hsays "$E" 'published audio=silent aac/16000/1')
  check "S3(a): --no-desc43 -> the helper says published audio=silent aac/16000/1; video as in S1 (>= 250 frames in 10 s, 0 decoder errors once synced) [silent lines=$sil video=$v audio=$a errors after sync=$er (join $eb, lead-in $li s) medias=[$md]]" \
    "1 1 0" "$sil $([ "$v" -ge 250 ] && echo 1 || echo 0) $er"
  teardown "$E" S3a
}

# ---------------------------------------------------------------- S3(b) / S3bm: audio gaps, two consumers, 80 s
scen_S3b() {
  local id=$1 mut=$2 E=$T/$1 fpg pg fc v vf vg sg n ok bad gmax fmin wn wr wh fn fh gn gh k1ok pred info s c fps gap d
  mkenv "$id" "$mut"; start_fake "$E" --es "$CLIP" --real-shape --audio "$TONE" --audio-gap 0:20 --audio-gap 40:30
  [ "${W25_TAP:-}" = 1 ] && tap "$E"
  # shellcheck disable=SC2059
  g2rcfg "$E" "$(printf "$ON_LINE" "$E/snap")"; start_g2r "$E"
  local fdir=$REPO/tests/ezviz
  if [ "${W25_FCMD_NOWALL:-}" = 1 ]; then   # rev 6 (re-check N2): S3dm1's one-option cut, for Task 13 Part C
    mkdir -p "$E/rg"; cp "$REPO/tests/ezviz/restart_gate.py" "$E/rg/restart_gate.py"
    sed -i 's/, "-use_wallclock_as_timestamps", "1"\],$/],/' "$E/rg/restart_gate.py"
    d=$(diff "$REPO/tests/ezviz/restart_gate.py" "$E/rg/restart_gate.py")
    check "$id: private restart_gate.py = the real one with only -use_wallclock_as_timestamps 1 cut from INPUTS[\"generic\"] (W25_FCMD_NOWALL) [$(printf '%s' "$d" | grep '^>' | tr -s ' ')]" \
      "1 1 1" "$(printf '%s\n' "$d" | grep -c '^>') $(printf '%s\n' "$d" | grep -c '^<.*"-use_wallclock_as_timestamps", "1"\],$') $(printf '%s\n' "$d" | grep -c '^>.*"-timeout", "10000000"\],$')"
    fdir=$E/rg
  fi
  mkdir -p "$E/segs"; mapfile -d '' fc < <(t fcmd "$FF" "$(url "$E")" "$E/segs" "$fdir")
  fpg=$(spawn "$E/pg.fr" /dev/null "$E/s3b.frigate.err" timeout 240 "${fc[@]}")
  sleep 0.3
  pg=$(consume "$E" s3b.fresh 80 warning)
  wait_gone "$pg" 200
  sleep 2; stop_group "$fpg" > /dev/null
  wait_until 15 grep -q 'ezviz-source cam1: stop audio ' "$E/g.log"
  read -r v vf vg < <(t fc "$E/s3b.fresh.fc" 0)
  # the Frigate-shaped record output: every segment but the newest (it may have been cut by the stop)
  n=0; ok=0; bad=""; gmax=0; fmin=99
  for s in $(find "$E/segs" -name '*.mp4' | sort | head -n -1); do
    read -r c _ fps gap < <(t seg "$FP" "$s"); n=$((n + 1)); ok=$((ok + c))
    gmax=$(awk -v a="$gmax" -v b="$gap" 'BEGIN { print (b > a) ? b : a }'); fmin=$(awk -v a="$fmin" -v b="$fps" 'BEGIN { print (b < a) ? b : a }')
    [ "$c" = 1 ] || bad="$bad $(basename "$s")"
  done
  wr=$(grep -Eic 'non monotonically|non-monotonic|backward|timestamp|queue input' "$E/s3b.fresh.err" "$E/s3b.frigate.err" | awk -F: '{s+=$NF} END {print s+0}')
  read -r fn fh <<< "$(t k1 "$FP" "$E/s3b.fresh.err" "$E/s3b.fresh.fc")"           # rev 5: "n h" (I6)
  read -r gn gh <<< "$(t k1 "$FP" "$E/s3b.frigate.err" "$(find "$E/segs" -name '*.mp4' | sort | head -n 1)")"
  k1ok=1; for x in "$fn" "$fh" "$gn" "$gh"; do [[ "$x" =~ ^[0-9]+$ ]] || k1ok=0; done   # rev 6 (n1): a crashed `t k1` fails closed
  if [ "$k1ok" = 1 ]; then wn=$((fn + fh + gn)); wh=$gh; else wn=k1_error; wh=k1_error; fi   # the allowance is the Frigate-shaped consumer's only
  echo "evidence - $id: K1 lines: fresh $fn+$fh, frigate $gn, at the handover $wh; $(grep -h 'Non-monotonic DTS' "$E/s3b.frigate.err" | grep -o 'previous: [0-9]*, current: [0-9]*' | tr '\n' ';')"   # rev 6 (n3): every line, no tail
  sg=$(awk -v a="$gmax" 'BEGIN { print (a <= 1.0) ? 1 : 0 }')
  pred=$([ "$(awk -v f="$vf" 'BEGIN { print (f >= 20) ? 1 : 0 }')" = 1 ] && [ "$(awk -v g="$vg" 'BEGIN { print (g <= 1.0) ? 1 : 0 }')" = 1 ] \
         && [ "$n" -ge 5 ] && [ "$ok" = "$n" ] && [ "$(awk -v f="$fmin" 'BEGIN { print (f >= 20) ? 1 : 0 }')" = 1 ] && [ "$sg" = 1 ] && echo 1 || echo 0)
  info="fresh: $v video frames, $vf fps, max gap $vg s; Frigate-shaped: $n complete segments judged, ffprobe-clean $ok, min fps $fmin, max gap $gmax s${bad:+, incomplete:$bad}; timestamp warnings $wn after K1's window, $wh at the handover ($wr raw); helper end: $(grep -o 'ezviz-source cam1: [a-z_]* audio frames=.*' "$E/g.log" | head -1)"
  echo "evidence - $id: $info"
  if [ "$mut" = none ]; then
    check "S3(b): no audio 0-20 s and 40-70 s: both consumers >= 20 fps, no video gap over 1 s, segments complete [$info]" 1 "$pred"
    check "S3(b): no timestamp warning after K1's 2-s window at either consumer; at the Frigate-shaped consumer's real-to-silence handover only the burst's shape (audio, 39-43 s, each at most one AAC frame back, at most $HANDOVER_MAX) (A3 m5, spec D19 rev 7) [$wr raw; handover $wh]" \
      "0 1" "$wn $([ "$k1ok" = 1 ] && [ "$wh" -le "$HANDOVER_MAX" ] && echo 1 || echo 0)"
  else
    check "$id: S3(b)'s own verdict (with K1's A3 m5 count) is FAIL with the $mut mutant [$info]" 0 "$(if [ "$k1ok" != 1 ]; then echo k1_error; elif [ "$pred" = 1 ] && [ "$wn" = 0 ] && [ "$wh" -le "$HANDOVER_MAX" ]; then echo 1; else echo 0; fi)"
  fi
  teardown "$E" "$id"
}

# ---------------------------------------------------------------- S3(c): malformed bodies and a 0x43 change
scen_S3c() {
  local E=$T/S3c v a er eb li k0 end sh mu
  mkenv S3c none; start_fake "$E" --es "$CLIP" --real-shape --audio "$TONE" --bad-aac-every 10 --desc43-change-at 20
  # shellcheck disable=SC2059
  g2rcfg "$E" "$(printf "$ON_LINE" "$E/snap")"; start_g2r "$E"
  read -r v a er eb li k0 < <(rate "$E" s3c 30)
  wait_until 20 grep -q 'ezviz-source cam1: stop audio ' "$E/g.log"
  end=$(grep -o 'ezviz-source cam1: stop audio .*' "$E/g.log" | head -1)
  sh=$(printf '%s' "$end" | sed -n 's/.* drops=shape:\([0-9]*\),.*/\1/p'); mu=$(printf '%s' "$end" | sed -n 's/.*,mutation:\([0-9]*\) .*/\1/p')
  check "S3(c): --bad-aac-every 10 --desc43-change-at 20 -> the end line counts drops=shape:N (N > 0) and mutation:1; video as S1 (>= 750 frames in 30 s, 0 decoder errors once synced) [end: $end; video=$v audio=$a errors after sync=$er (join $eb, lead-in $li s)]" \
    "1 1 1 0" "$([ "${sh:-0}" -gt 0 ] && echo 1 || echo 0) ${mu:-x} $([ "$v" -ge 750 ] && echo 1 || echo 0) $er"
  teardown "$E" S3c
}

# ---------------------------------------------------------------- S3(e): the switch off is today's
scen_S3e() {
  local E=$T/S3e gh gm line hp fp u av pon E2 pg pm
  mkenv S3e none; start_fake "$E" --es "$CLIP" --real-shape --audio "$TONE"
  # the generator, this branch's and origin/main's, on the same input
  git show origin/main:spike/bin/go2rtc-config-gen.py > "$E/gen-main.py"
  printf 'go2rtc:\n  rtsp:\n    listen: 127.0.0.1:1\n' > "$E/config.yml"
  mkdir -p "$E/mk.head" "$E/mk.main"
  python3 -I spike/bin/go2rtc-config-gen.py --rtsp-access=loopback --marker-dir="$E/mk.head" spike/config/go2rtc.yaml.in \
    "$E/config.yml" "$E/snap" "$E/gen.head.yaml" "$E/data/ezviz/cameras" > "$E/gen.head.log" 2>&1
  python3 -I "$E/gen-main.py" --rtsp-access=loopback --marker-dir="$E/mk.main" spike/config/go2rtc.yaml.in \
    "$E/config.yml" "$E/snap" "$E/gen.main.yaml" "$E/data/ezviz/cameras" > "$E/gen.main.log" 2>&1
  gh=$(python3 -I "$T/t.py" gen "$E/gen.head.yaml"); gm=$(python3 -I "$T/t.py" gen "$E/gen.main.yaml")
  # W-34 D6 appends #starttimeout=60 on purpose: the two are compared without it, until W-34 is on origin/main too
  check "S3(e): the generator's line for the camera equals origin/main's [head: $gh; origin/main: $gm]" \
    "1 exec:$E/snap/bin/ezviz-source cam1 {output}#killsignal=15#killtimeout=5#starttimeout=60|video" \
    "$([ "${gh/'#starttimeout=60'/}" = "${gm/'#starttimeout=60'/}" ] && echo 1 || echo 0) $gh"
  # that line, run: the ffmpeg child's argv is child_argv(ff, url, "rtp")
  line=${gh%|*}; g2rcfg "$E" "$line" preload; start_g2r "$E"
  wait_until 60 published "$E"
  hp=$(pgrep -g "$(cat "$E/pg.g")" -f 'ezviz_source[.]main cam1 ' | head -1)
  fp=$(pgrep -P "$hp" -x ffmpeg | head -1)
  u=$(tr '\0' '\n' < "/proc/$hp/cmdline" | tail -1)
  av=$(t argv "$fp" "$E/snap/usr/lib/ffmpeg/8.0/bin/ffmpeg" "$u" 2> "$E/argv.err")
  wait_until 10 grep -q 'ezviz-source cam1: published' "$E/g.log"; pon=$(hsays "$E" 'published audio=off$')
  check "S3(e): switch off -> /proc/<ffmpeg>/cmdline equals child_argv(ff, url, \"rtp\"); the helper says published audio=off [helper $hp ffmpeg $fp url ${u%/*}/...; $(head -c 300 "$E/argv.err" | tr '\n' ' ')]" \
    "1 1" "$av $pon"
  teardown "$E" S3e
  # the first PMT on the wire: the real wrapper, switch off, its ffmpeg the tap (fakeffmpeg.py keeps stdin)
  E2=$T/S3e2; mkenv S3e2 none; rm -f "$E2/snap/usr/lib/ffmpeg/8.0/bin/ffmpeg"
  "$PY" -I -c 'import sys; sys.path.insert(0, sys.argv[1]); import fixtures; fixtures.fake_ffmpeg(sys.argv[2], stdin=sys.argv[3])' \
    "$REPO/tests/ezviz" "$E2/snap/usr/lib/ffmpeg/8.0/bin" "$E2/tap.ts"
  start_fake "$E2" --es "$CLIP" --real-shape --audio "$TONE"
  pg=$(spawn "$E2/pg.h" /dev/null "$E2/h.err" env -i PATH=/usr/bin:/bin HOME="$E2" LANG=C.UTF-8 SNAP="$E2/snap" \
    SNAP_DATA="$E2/data" SNAP_COMMON="$E2/common" timeout 120 "$E2/snap/bin/ezviz-source" cam1 rtsp://127.0.0.1:1/cam1)
  wait_until 60 published "$E2"; wait_until 10 grep -q 'published' "$E2/h.err"
  local lh lf; lh=$(stop_group "$pg"); lf=$(stop_group "$(cat "$E2/pg.fake")")
  pm=$(t pmt "$E2/tap.ts")
  check "S3(e): the first PMT on the wire (switch off) is mpegts.PMT, video only [$pm; helper: $(tr '\n' ' ' < "$E2/h.err")]" 1 "${pm%% *}"
  check "S3e2: teardown, groups empty" "0 0" "$lh $lf"
}

# ---------------------------------------------------------------- S3(d): the GATE (D14) on the real helper
# MODE: gate | nowallclock (S3dm1) | nosilent (S3dm2) | emptyledger (S3dm3) | slowrestart (S3dm4) | noaudioarg (S3dm5)
scen_S3d() {
  local id=$1 mode=$2 E=$T/$1 rg=$REPO/tests/ezviz/restart_gate.py sess=1,0,1,1,1 led rc out pred npass np0 np4 d arg=" audio"
  [ "$mode" = noaudioarg ] && arg=""
  if [ "$mode" = slowrestart ]; then mkenv "$id" budget+slowrestart; else mkenv "$id" budget; fi
  [ "$mode" = nosilent ] && sess=1,1,1,1,1
  start_fake "$E" --es "$CLIP" --real-shape --audio "$TONE" --close-after-s 25 --desc43-sessions "$sess"
  led=$(ledger "$E")
  if [ "$mode" = emptyledger ]; then : > "$E/empty.ledger"; led=$E/empty.ledger; fi
  if [ "$mode" = nowallclock ]; then
    cp "$rg" "$E/restart_gate.py"; rg=$E/restart_gate.py
    sed -i 's/, "-use_wallclock_as_timestamps", "1"\],$/],/' "$rg"
    d=$(diff "$REPO/tests/ezviz/restart_gate.py" "$rg")
    check "$id: private restart_gate.py = the real one with only -use_wallclock_as_timestamps 1 cut from INPUTS[\"generic\"] [$(printf '%s' "$d" | grep '^>' | tr -s ' ')]" \
      "1 1 1" "$(printf '%s\n' "$d" | grep -c '^>') $(printf '%s\n' "$d" | grep -c '^<.*"-use_wallclock_as_timestamps", "1"\],$') $(printf '%s\n' "$d" | grep -c '^>.*"-timeout", "10000000"\],$')"
  fi
  mkdir -p "$E/tmp"
  # shellcheck disable=SC2016  # $0 and $@ belong to the inner sh
  spawn "$E/pg.gate" "$E/gate.out" "$E/gate.err" sh -c '"$@"; echo "$?" > "$0"' "$E/gate.rc" \
    env TMPDIR="$E/tmp" SNAP="$E/snap" SNAP_DATA="$E/data" SNAP_COMMON="$E/common" "$PY" -I "$rg" --source exec --exec "$E/snap/bin/ezviz-source cam1 {output}$arg" \
    --starts-ledger "$led" --input generic --record full --keyint-s 2 --run-s 150 --keep > /dev/null
  wait_gone "$(cat "$E/pg.gate")" 400
  rc=$(cat "$E/gate.rc" 2>/dev/null)
  out=$(grep '^restart-gate:' "$E/gate.out")
  printf '%s\n' "$out" | sed "s/^/evidence - $id: /"
  echo "evidence - $id: published lines in go2rtc's log: $(cat "$E"/tmp/w25-gate-*/go2rtc.log 2>/dev/null | grep -o 'published audio=[a-z]*' | sed 's/published audio=//' | tr '\n' ' ')"
  echo "evidence - $id: ledger: $(t evs "$(ledger "$E")")"
  npass=$(printf '%s\n' "$out" | grep -Ec '^restart-gate: PASS source=exec .* restarts=[3-9]$')
  np0=$(printf '%s\n' "$out" | grep -c '^restart-gate: ok   P0 >= 3 restarts, on -> silent -> on ')
  np4=$(printf '%s\n' "$out" | grep -c '^restart-gate: ok   P4 ')
  pred=$(( npass + np0 + np4 ))
  case "$mode" in
    gate)
      check "S3(d) GATE (D14): restart_gate --source exec on the real helper: PASS ... restarts=[3-9], P0 names on -> silent -> on, P4 ok (rev 5, m3), exit 0 [rc=$rc; $(printf '%s\n' "$out" | tail -1)]" \
        "3 0" "$pred $rc" ;;
    noaudioarg)
      check "S3dm5 (rev 5, review m3; controller): the exec line without ' audio' -> restart_gate passes by D22: the PASS line present, the P0 'on -> silent -> on' line and the P4 line absent (PASS $npass, P0 $np0, P4 $np4), so S3(d)'s own check (pred 3) does not [rc=$rc; $(printf '%s\n' "$out" | tail -1)]" \
        "1 0 0" "$npass $np0 $np4" ;;
    nowallclock)
      check "S3dm1: without -use_wallclock_as_timestamps 1 in INPUTS[\"generic\"] -> restart-gate: FAIL, exit 1 [rc=$rc; $(printf '%s\n' "$out" | grep -E 'FAIL' | cut -c1-140 | tr '\n' '|')]" \
        "1 1" "$(printf '%s\n' "$out" | grep -c '^restart-gate: FAIL source=exec') $rc" ;;
    nosilent)
      check "S3dm2: --desc43-sessions 1,1,1,1,1 (no silent session) -> restart-gate: FAIL P0, exit 1 [rc=$rc; $(printf '%s\n' "$out" | grep -E 'P0' | cut -c1-140)]" \
        "1 1 1" "$(printf '%s\n' "$out" | grep -c '^restart-gate: FAIL P0 ') $(printf '%s\n' "$out" | grep -c '^restart-gate: FAIL source=exec') $rc" ;;
    emptyledger)
      check "S3dm3: --starts-ledger an empty file -> exit 2, INVALID (never a pass) [rc=$rc; $(printf '%s\n' "$out" | cut -c1-140 | tr '\n' '|')]" \
        "1 0 2" "$(printf '%s\n' "$out" | grep -c '^restart-gate: INVALID') $(printf '%s\n' "$out" | grep -c 'PASS') $rc" ;;
    slowrestart)
      check "S3dm4 (spec D15; rev 5 I3): every restart 12 s slower, the first start not -> restart-gate: FAIL with P3b failed, exit 1 [rc=$rc; P2 (information): $(printf '%s\n' "$out" | grep -E ' P2 ' | cut -c1-110); $(printf '%s\n' "$out" | grep -E ' P3b ' | cut -c1-110)]" \
        "1 1 1" "$(printf '%s\n' "$out" | grep -c '^restart-gate: FAIL P3b ') $(printf '%s\n' "$out" | grep -c '^restart-gate: FAIL source=exec') $rc" ;;
  esac
  local lf; lf=$(stop_group "$(cat "$E/pg.fake")")
  check "$id: teardown, groups empty (fake; restart_gate killed its own groups) [left in the gate's groups: $(pgrep -fc -- "$E/tmp")]" "0 0" "$lf $(pgrep -fc -- "$E/tmp")"
}

# scen_first ID MUT SWITCH (plan Task 14 Step 0; only through W25_ONLY): one gate-shaped run of 40 s against the fake,
# and the first segment's LENGTH (segs.txt line 2 - line 1) as an evidence line. MUT: budget (K2) | budget+noK2.
scen_first() {
  local id=$1 mut=$2 sw=$3 E=$T/$1 arg="" len
  mkenv "$id" "$mut"
  [ "$sw" = on ] && arg=" audio"
  start_fake "$E" --es "$CLIP" --real-shape --audio "$TONE" --close-after-s 25 --desc43-sessions 1,0,1,1,1
  mkdir -p "$E/tmp"
  # shellcheck disable=SC2016  # $0 and $@ belong to the inner sh
  spawn "$E/pg.gate" "$E/gate.out" "$E/gate.err" sh -c '"$@"; echo "$?" > "$0"' "$E/gate.rc" \
    env TMPDIR="$E/tmp" SNAP="$E/snap" SNAP_DATA="$E/data" SNAP_COMMON="$E/common" "$PY" -I "$REPO/tests/ezviz/restart_gate.py" \
    --source exec --exec "$E/snap/bin/ezviz-source cam1 {output}$arg" --starts-ledger "$(ledger "$E")" --input generic \
    --record full --keyint-s 2 --run-s 40 --keep > /dev/null
  wait_gone "$(cat "$E/pg.gate")" 200
  len=$(awk 'NR == 1 {a = $1} NR == 2 {printf "%.1f", $1 - a}' "$E"/tmp/w25-gate-*/segs.txt 2>/dev/null)
  echo "evidence - first-segment $id mut=$mut switch=$sw length=${len:--}"
  check "$id: two segments seen, so the first one's length is measured" 1 "$([ -n "$len" ] && echo 1 || echo 0)"
  local lf; lf=$(stop_group "$(cat "$E/pg.fake")")
  check "$id: teardown, groups empty" "0 0" "$lf $(pgrep -fc -- "$E/tmp")"
}

# ---------------------------------------------------------------- run, in waves (load: each consumer decodes 1080p25)
# W25_ONLY='<scen_ function> <args>' (rev 5): the setup, then only that one call; no waves, no count line. Exit 0 when
# none of its checks failed. W25_KEEP=<dir>: copy the scenario's work dir ($T/<id>) there first (fake camera files
# hold only the fixture's canary code). For scen_S3b only (Task 13 Part C, default unset: no change): W25_TAP=1 tees
# the helper's TS into $E/helper.ts (delete it after reading); W25_FCMD_NOWALL=1 runs the Frigate-shaped consumer
# without -use_wallclock_as_timestamps 1 (S3dm1's one-option cut).
if [ -n "${W25_ONLY:-}" ]; then
  read -r -a only <<< "$W25_ONLY"
  case "${only[0]}" in scen_*) ;; *) echo "W25_ONLY must name a scen_ function" >&2; exit 2 ;; esac
  "${only[@]}"
  if [ -n "${W25_KEEP:-}" ]; then mkdir -p "$W25_KEEP" && cp -r "$T/${only[1]:-${only[0]#scen_}}" "$W25_KEEP/"; fi   # no-argument scenarios (S3a, S3c, S3e): their id is the name
  ! grep -q '^FAIL' "$T/results"
  exit
fi
TS=$SECONDS
scen_S1 S1 none > "$T/out.S1" 2>&1 & p1=$!
scen_S1 S1m interleave > "$T/out.S1m" 2>&1 & p2=$!
scen_S2 S2 none > "$T/out.S2" 2>&1 & p3=$!
scen_S2 S2m anchor > "$T/out.S2m" 2>&1 & p4=$!
scen_S3a > "$T/out.S3a" 2>&1 & p5=$!
scen_S3c > "$T/out.S3c" 2>&1 & p6=$!
scen_S3e > "$T/out.S3e" 2>&1 & p7=$!
wait "$p1" "$p2" "$p3" "$p4" "$p5" "$p6" "$p7"
for s in S1 S1m S2 S2m S3a S3c S3e; do cat "$T/out.$s"; done
check "S3(a): the producer medias equal S1's [S1: $(cat "$T/S1/medias" 2>/dev/null); S3(a): $(cat "$T/S3a/medias" 2>/dev/null)]" \
  1 "$([ -s "$T/S1/medias" ] && cmp -s "$T/S1/medias" "$T/S3a/medias" && echo 1 || echo 0)"
# W-25 rev 9 (spec S2): the matrix, in two waves of three: cam1's shape and cam2's (tick10), the first audio frame 255 ms
# (cam1's GB value) and 142 ms (cam2's) late, and cam2's with the 0.5-s hold (findings GB2 a: at 10.045 s)
scen_S2 S2c1l255 none --audio-first-late 0.255 > "$T/out.S2c1l255" 2>&1 & p1=$!
scen_S2 S2c1l142 none --audio-first-late 0.142 > "$T/out.S2c1l142" 2>&1 & p2=$!
scen_S2 S2t none --audio-steps tick10 > "$T/out.S2t" 2>&1 & p3=$!
wait "$p1" "$p2" "$p3"; cat "$T/out.S2c1l255" "$T/out.S2c1l142" "$T/out.S2t"
scen_S2 S2tl255 none --audio-steps tick10 --audio-first-late 0.255 > "$T/out.S2tl255" 2>&1 & p1=$!
scen_S2 S2tl142 none --audio-steps tick10 --audio-first-late 0.142 > "$T/out.S2tl142" 2>&1 & p2=$!
scen_S2 S2th none --audio-steps tick10 --hold 10.045:0.5 > "$T/out.S2th" 2>&1 & p3=$!
wait "$p1" "$p2" "$p3"; cat "$T/out.S2tl255" "$T/out.S2tl142" "$T/out.S2th"
scen_S3b S3b none > "$T/out.S3b" 2>&1 & p1=$!
scen_S3b S3bm nosilence > "$T/out.S3bm" 2>&1 & p2=$!
scen_S3b S3bm2 nomuxdelay > "$T/out.S3bm2" 2>&1 & p3=$!
wait "$p1" "$p2" "$p3"; cat "$T/out.S3b" "$T/out.S3bm" "$T/out.S3bm2"
scen_S3d S3d gate > "$T/out.S3d" 2>&1; cat "$T/out.S3d"
scen_S3d S3dm1 nowallclock > "$T/out.S3dm1" 2>&1 & p1=$!
scen_S3d S3dm2 nosilent > "$T/out.S3dm2" 2>&1 & p2=$!
scen_S3d S3dm3 emptyledger > "$T/out.S3dm3" 2>&1 & p3=$!
scen_S3d S3dm4 slowrestart > "$T/out.S3dm4" 2>&1 & p4=$!
scen_S3d S3dm5 noaudioarg > "$T/out.S3dm5" 2>&1 & p5=$!
wait "$p1" "$p2" "$p3" "$p4" "$p5"; cat "$T/out.S3dm1" "$T/out.S3dm2" "$T/out.S3dm3" "$T/out.S3dm4" "$T/out.S3dm5"

# --- nothing of ours is left: no process names the test's temp dir ---------------------------------------------------
while read -r pg; do kill -KILL -- "-$pg" 2>/dev/null; done < "$T/pgs"; sleep 0.5
check "cleanup: no process left that names the test's temp dir" 0 "$(pgrep -fc -- "$T")"
# Every check must have run. Before this one: setup 3; K1 self-check 1; S1 3 (2 + teardown); S1m 4 (package, 2, teardown); S2 3
# (lip-sync, anchor_ms, teardown); S2m 3; the S2 matrix 6 x 3 (rev 9); S3a 2; S3c 2; S3e 5 (generator, argv, teardown, PMT, teardown); S3(a) medias 1; S3b 3 (2 + teardown);
# S3bm 3 (package, verdict, teardown); S3bm2 3 (same); S3d 3 (package, gate, teardown); S3dm1 4 (package, restart_gate diff,
# verdict, teardown); S3dm2 3; S3dm3 3; S3dm4 3 (package, verdict, teardown); S3dm5 3 (same); cleanup 1.
EXPECTED=$((3 + 1 + 3 + 4 + 3 + 3 + 18 + 2 + 2 + 5 + 1 + 3 + 3 + 3 + 3 + 4 + 3 + 3 + 3 + 3 + 1))
ran=$(($(grep -c '^ok' "$T/results") + $(grep -c '^FAIL' "$T/results")))
check "check count: all $EXPECTED checks ran [ran=$ran]" "$EXPECTED" "$ran"
oks=$(grep -c '^ok' "$T/results"); fails=$(grep -c '^FAIL' "$T/results")
echo "serve-ezviz-audio.test: $oks ok, $fails FAIL in $((SECONDS - TS)) s of scenarios"
[ "$fails" = 0 ] && echo "serve-ezviz-audio.test: all ok" || echo "serve-ezviz-audio.test: FAILURES"
[ "$fails" = 0 ]
