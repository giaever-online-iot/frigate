"""W-25 gate S3(d) (spec D14, R7): does Frigate's ONE detect+record ffmpeg survive helper restarts with audio on?

Loopback only: the snap's go2rtc 1.9.14 and ffmpeg n8.1.1 (unsquashed from the local amd64 file), no hub, no camera.
go2rtc runs an `exec:` source that plays one session per start; when a session ends, go2rtc restarts the source for
its consumer, exactly as it restarts ezviz-source. The consumer is Frigate 0.18.2's command for a camera whose one input
has roles [detect, record] (frigate/config/camera/camera.py `_get_ffmpeg_cmd`: global args, input args, `-i`, the
record output, then the detect output; tests/hub/make-config.sh ezviz mode; detect fps 5).

Sources (--source):
  synth   each session pushes a pre-made TS with the helper's switch-on argv (spec §5.4), so the gate can run before
          the helper exists (plan Task 1); --sessions names each session's track set: av (HEVC + AAC tone),
          s (HEVC + AAC silence, spec `audio=silent`), v (HEVC only, today's switch-off shape);
  exec    --exec CMD is the exec line's command, with `{output}` where go2rtc puts its URL (appended when absent)
          (plan Task 11: the built helper against the fake camera); --starts-ledger PATH is the helper's ledger, whose
          `attempt` records are the source's (re)starts (a helper refused by its login budget writes none).

Pass (spec S3(d)), over a run of --sessions sessions (plan fix log A3: I1, m12, m14):
  P0 at least MIN_RESTARTS (3) restarts of the source, and the sessions played include on -> silent -> on in that
     order (synth: from --sessions; exec: the helper's `published audio=` lines in go2rtc's log, which must agree
     with the `audio` of the ledger's `published` records, else INVALID: spec D21, review m3), when audio is on.
     With the switch off (every published line `audio=off`) the run wants no audio: P0 asks for restarts only, P4 is
     not assessed (spec D22);
  P1 the consumer's stderr has no muxer error (`Error muxing`, `pts/dts pair unsupported`, `non monotonically`);
  P2 a new segment at least every SEGMENT_S + --keyint-s + RESTART_OUTAGE_S seconds (10 + 2 + 8 = 20 s at a 2-s
     keyframe interval: a segment starts only at a keyframe, and one helper restart costs up to 8 s; spec D15), and
     one within that bound of the end;
  P3 the detect pipe, over each stretch between restarts (RESTART_GUARD_S cut off at both ends), runs at 0.9 to
     1.5 x its fps (above 1.5 x is ffmpeg duplicating frames over a timestamp jump: a flood, not detection);
     RESTART_GUARD_S (4 s) on each side of a restart is not judged by P3: 8 s of each 20-s synthetic session;
  P3b inside the guard too: no detect stall over STALL_MAX_S (10 s) anywhere after the first 6 s. With a 10-s bound,
     P3b no longer fails on a stall wholly inside the guard; it is the backstop wherever P3 averages a stall away;
  P4 with --record full and audio in the sessions: the last complete segment has an audio stream.
Prints one `restart-gate:` line per check and a final `restart-gate: PASS|FAIL ...` line; exit 0 on PASS, 1 on FAIL,
2 on INVALID (the source never started, or the consumer never got a frame: a setup failure, not a measurement), 77
when a tool is missing (SKIP).
"""
import argparse
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

SEGMENT_S = 10.0                   # preset-record-generic(-audio-copy): -segment_time 10
KEYINT_S = 2.0                     # the synthetic source: libx265 keyint=50 at 25 fps
MIN_RESTARTS = 3
STALL_MAX_S = 10.0                 # spec D15: the video-only helper's restart stalls were 6.0-7.5 s (findings R8 A)
RESTART_OUTAGE_S = 8.0             # spec D15: one helper restart's outage, 5.77-7.59 s measured (findings R8 A)
STATE_OF = {"av": "on", "s": "silent", "v": "off"}
PUBLISHED = re.compile(r"published audio=(on|silent|off)\b")
RESTART_GUARD_S = 4.0
DETECT_FPS = 5
DETECT_MAX = 1.5
DETECT_W, DETECT_H = 320, 180
MUX_ERRORS = re.compile(r"Error muxing|pts/dts pair unsupported|non monotonically increasing dts", re.I)
INPUTS = {   # frigate/ffmpeg_presets.py (v0.18.2) PRESETS_INPUT; -user_agent dropped (it changes nothing here)
    "restream": ["-rtsp_transport", "tcp", "-timeout", "10000000"],
    "genpts": ["-rtsp_transport", "tcp", "-timeout", "10000000", "-fflags", "+genpts"],
    "generic": ["-avoid_negative_ts", "make_zero", "-fflags", "+genpts+discardcorrupt", "-rtsp_transport", "tcp",
                "-timeout", "10000000", "-use_wallclock_as_timestamps", "1"],
}
RECORD_AUDIO_COPY = ["-f", "segment", "-segment_time", "10", "-segment_format", "mp4", "-reset_timestamps", "1",
                     "-strftime", "1", "-c", "copy"]          # preset-record-generic-audio-copy
SWITCH_ON = ["-map", "0:v", "-map", "0:a?", "-c:v", "copy", "-c:a", "aac", "-b:a", "64k", "-ar", "16000", "-ac", "1",
             "-max_interleave_delta", "500000"]               # spec §5.4 (D7, D13')
SNAP_FILE = Path(os.environ.get("M7C_AMD64_SNAP")
                 or Path.home() / ".cache/frigate-m7c-evidence/amd64/frigate_0.18.2_amd64.snap")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_listen(port: int, timeout_s: float, proc) -> bool:
    """True once 127.0.0.1:port accepts a TCP connection (polled every 50 ms); False at the timeout or as soon as
    `proc` (go2rtc) has exited. Under a parallel wave go2rtc can take seconds to listen; a fixed sleep let the
    consumer connect first (connection refused, the source never started)."""
    end = time.monotonic() + timeout_s
    while proc.poll() is None and time.monotonic() < end:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.05)
    return False


def tools(work: Path) -> dict:
    """ffmpeg, ffprobe and go2rtc from the snap file, as tests/ezviz/serve-ezviz.test.sh takes them."""
    if not SNAP_FILE.is_file() or not shutil.which("unsquashfs"):
        print("restart-gate: SKIP no local amd64 frigate file or no unsquashfs")
        sys.exit(77)
    x = work / "x"
    subprocess.run(["unsquashfs", "-q", "-n", "-d", str(x), str(SNAP_FILE), "usr/lib/ffmpeg/8.0/bin/ffmpeg",
                    "usr/lib/ffmpeg/8.0/bin/ffprobe", "usr/local/go2rtc/bin/go2rtc"],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    b = x / "usr/lib/ffmpeg/8.0/bin"
    return {"ff": str(b / "ffmpeg"), "fp": str(b / "ffprobe"), "g": str(x / "usr/local/go2rtc/bin/go2rtc")}


def make_sessions(t: dict, work: Path, seconds: int) -> dict:
    """One TS per track-set kind, HEVC 640x360 25 fps keyint 50, AAC-LC 16 kHz mono in ADTS (the helper's shape)."""
    v = ["-f", "lavfi", "-i", "testsrc2=s=640x360:r=25:d=%d" % seconds]
    enc = ["-c:v", "libx265", "-x265-params", "log-level=none:keyint=50"]
    a = {"av": ["-f", "lavfi", "-i", "sine=f=440:r=16000:d=%d" % seconds],
         "s": ["-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", str(seconds)], "v": []}
    out = {}
    for kind, ain in a.items():
        p = work / ("%s.ts" % kind)
        aenc = ["-c:a", "aac", "-b:a", "32k", "-ac", "1"] if ain else []
        subprocess.run([t["ff"], "-y", "-loglevel", "error", *v, *ain, *enc, *aenc, "-f", "mpegts", str(p)], check=True)
        out[kind] = p
    return out


def synth_exec(t: dict, work: Path, files: dict, kinds: list, continuous_s: int = 0) -> str:
    """An exec script: start k plays session k's file with the switch-on argv, then exits (go2rtc restarts it).
    Starts past the list repeat the last kind, so the stream never goes away inside the watched window.
    continuous_s > 0 (D14 mitigation 1): start n's timestamps are shifted by (n-1) x continuous_s, so the source's PTS
    never go back across sessions."""
    sh = work / "session.sh"
    cases = "".join("  %d) in=%s;;\n" % (k + 1, files[kind]) for k, kind in enumerate(kinds))
    sh.write_text("#!/bin/sh\n"
                  "n=$(cat %s 2>/dev/null || echo 0); n=$((n+1)); echo $n > %s\n"
                  "echo \"$(date +%%s.%%N) $n\" >> %s\n"
                  "case $n in\n%s  *) in=%s;;\nesac\n"
                  "exec %s -hide_banner -loglevel error -re -itsoffset $(( (n-1) * %d )) -f mpegts -i \"$in\" %s -f rtsp -rtsp_transport tcp \"$1\"\n"
                  % (work / "n", work / "n", work / "starts", cases, files[kinds[-1]], t["ff"], continuous_s, " ".join(SWITCH_ON)))
    sh.chmod(0o755)
    return str(sh)


def frigate_cmd(ff: str, url: str, inargs: str, segdir: Path) -> list:
    return [ff, "-hide_banner", "-loglevel", "warning", "-threads", "2", *INPUTS[inargs], "-i", url,
            *RECORD_AUDIO_COPY, str(segdir / "cam1@%Y%m%d%H%M%S%z.mp4"),
            "-r", str(DETECT_FPS), "-vf", "fps=%d,scale=%d:%d" % (DETECT_FPS, DETECT_W, DETECT_H),
            "-threads", "2", "-f", "rawvideo", "-pix_fmt", "yuv420p", "pipe:"]


class Watch:
    """Counts detect frames from the consumer's stdout and the first time each segment file is seen."""

    def __init__(self, proc, segdir: Path):
        self.t0 = time.monotonic()
        self.frames = []                 # (t, cumulative frames), every 0.5 s
        self.segs = {}                   # name -> first seen t
        self._proc, self._segdir, self._stop = proc, segdir, threading.Event()
        self._n = 0
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._poll, daemon=True).start()

    def _read(self):
        fb, buf = DETECT_W * DETECT_H * 3 // 2, 0
        while True:
            d = self._proc.stdout.read(65536)
            if not d:
                return
            buf += len(d)
            self._n, buf = self._n + buf // fb, buf % fb

    def _poll(self):
        while not self._stop.wait(0.5):
            t = time.monotonic() - self.t0
            self.frames.append((t, self._n))
            for f in self._segdir.glob("*.mp4"):
                self.segs.setdefault(f.name, t)

    def stop(self):
        self._stop.set()


def stalls(w: "Watch") -> list:
    """(start, length) of every stretch in which the detect pipe got no frame, longest first."""
    out, last_t, last_n = [], None, None
    for t, n in w.frames:
        if last_n is None or n > last_n:
            if last_t is not None and t - last_t > 1.0:
                out.append((last_t, t - last_t))
            last_t, last_n = t, n
    if w.frames and last_t is not None and w.frames[-1][0] - last_t > 1.0:
        out.append((last_t, w.frames[-1][0] - last_t))
    return sorted(out, key=lambda x: -x[1])


def ledger_starts(path: Path, epoch0: float) -> list:
    """exec mode (--starts-ledger): the helper's (re)starts are its ledger's `attempt` records (epoch seconds), as
    seconds since epoch0. Only newline-terminated lines are records (a torn last line is not); a line that is not
    JSON is skipped; a missing or empty file gives [] (so the run is INVALID, never a pass)."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return []
    out = []
    for line in data.split(b"\n")[:-1]:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("ev") == "attempt" and isinstance(r.get("t"), (int, float)):
            out.append(r["t"] - epoch0)
    return out


def published_states(go2rtc_log: str) -> list:
    """exec mode: the helper's `published audio=` states, in session order."""
    return PUBLISHED.findall(go2rtc_log)


def ledger_played(path) -> list:
    """exec mode (spec D21): the `audio` of each `published` record in the helper's ledger, in order. Only
    newline-terminated lines are records; a record without the field (an older helper) is skipped."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return []
    out = []
    for line in data.split(b"\n")[:-1]:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get("ev") == "published" and r.get("audio") in ("on", "silent", "off"):
            out.append(r["audio"])
    return out


def played_states(log_states: list, ledger_states: list):
    """exec mode (spec D21, D22; review m3): the sessions' audio states from go2rtc's log and from the ledger. Either
    alone when the other is empty; None when both have states and they differ (the run is INVALID)."""
    if log_states and ledger_states and log_states != ledger_states:
        return None
    return log_states or ledger_states


def wants_audio(record: str, source: str, kinds, played) -> bool:
    """Whether the run is judged on P0's on -> silent -> on order and P4 (spec D22): never with --record video; in
    exec mode unless every published line (at least one) says off; in synth mode when a session has audio."""
    if record != "full":
        return False
    if source == "exec":
        return not (played and all(s == "off" for s in played))
    return any(k in ("av", "s") for k in kinds)


def has_on_silent_on(played: list) -> bool:
    want, i = ["on", "silent", "on"], 0
    for st in played:
        if i < 3 and st == want[i]:
            i += 1
    return i == 3


def valid(starts: list, w: "Watch") -> bool:
    """A run is a measurement only if the source started and the consumer got at least one frame."""
    return bool(starts) and bool(w.frames) and w.frames[-1][1] > 0


def judge(w: "Watch", starts: list, end_t: float, stderr: str, last_seg_streams: str, want_audio: bool,
          played: list = (), keyint_s: float = KEYINT_S) -> list:
    res = []
    restarts = max(0, len(starts) - 1)
    order_ok = has_on_silent_on(list(played)) if want_audio else True
    res.append(("P0 >= %d restarts%s" % (MIN_RESTARTS, ", on -> silent -> on" if want_audio else ""),
                restarts >= MIN_RESTARTS and order_ok,
                "%d restarts, sessions %s" % (restarts, ",".join(played) or "-")))
    errs = [ln for ln in stderr.splitlines() if MUX_ERRORS.search(ln)]
    res.append(("P1 no muxer error", not errs, "%d lines%s" % (len(errs), (": " + errs[0][:120]) if errs else "")))
    seen = sorted(w.segs.values())
    gap_max = SEGMENT_S + keyint_s + RESTART_OUTAGE_S
    gaps = [b - a for a, b in zip(seen, seen[1:])] + ([end_t - seen[-1]] if seen else [end_t])
    res.append(("P2 a segment every <= %g s" % gap_max, bool(seen) and max(gaps) <= gap_max,
                "%d segments, max gap %.1f s" % (len(seen), max(gaps))))
    # P3 (spec S3(d)): the detect rate over each stretch BETWEEN restarts, the restart's own guard excluded
    bounds = [6.0] + [s for s in starts if s > 6.0] + [end_t]
    bad, rates = [], []
    for lo, hi in zip(bounds, bounds[1:]):
        lo, hi = lo + RESTART_GUARD_S * (lo != 6.0), hi - RESTART_GUARD_S * (hi != end_t)
        pts = [(t, n) for t, n in w.frames if lo <= t <= hi]
        if len(pts) < 2 or pts[-1][0] - pts[0][0] < 4:
            continue
        rate = (pts[-1][1] - pts[0][1]) / (pts[-1][0] - pts[0][0])
        rates.append("%.0f-%.0f s %.2f fps" % (lo, hi, rate))
        if not 0.9 * DETECT_FPS <= rate <= DETECT_MAX * DETECT_FPS:
            bad.append(rates[-1])
    res.append(("P3 detect 0.9-%g x %d fps between restarts" % (DETECT_MAX, DETECT_FPS), not bad and bool(rates),
                "%s" % ("; ".join(bad) if bad else "; ".join(rates))))
    if want_audio:
        res.append(("P4 the last complete segment has audio", "audio" in last_seg_streams,
                    "streams: %s" % (last_seg_streams.replace("\n", " ").strip() or "none")))
    st = stalls(w)
    long_ = [x for x in st if x[0] + x[1] > 6.0 and x[1] > STALL_MAX_S]
    res.append(("P3b no detect stall over %g s" % STALL_MAX_S, not long_,
                ", ".join("%.0f s for %.1f s" % x for x in long_) or "none"))
    res.append(("info detect stalls > 1 s", True, ", ".join("%.0f s for %.1f s" % x for x in st[:4]) or "none"))
    res.append(("info restarts at", True, ", ".join("%.1f" % s for s in starts)))
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--source", choices=("synth", "exec"), default="synth")
    ap.add_argument("--sessions", default="av,s,av,av", help="synth: one track-set kind per session (av, s, v)")
    ap.add_argument("--session-s", type=int, default=20)
    ap.add_argument("--exec", dest="exec_cmd", help="exec: the exec line's command, {output} included (else appended)")
    ap.add_argument("--starts-ledger", help="exec: the helper's ledger; its attempt records are the (re)starts")
    ap.add_argument("--run-s", type=float, help="exec: how long to watch (default: sessions x session-s + 15)")
    ap.add_argument("--input", choices=sorted(INPUTS), default="restream")
    ap.add_argument("--record", choices=("full", "video"), default="full", help="video: the record input asks ?video")
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--continuous", action="store_true", help="synth: PTS continue across sessions (D14 mitigation 1)")
    ap.add_argument("--keyint-s", type=float, default=KEYINT_S, help="the source's keyframe interval (P2's bound)")
    a = ap.parse_args(argv)
    if a.source == "exec" and not (a.exec_cmd and a.starts_ledger):
        ap.error("--source exec needs --exec and --starts-ledger")
    work = Path(tempfile.mkdtemp(prefix="w25-gate-"))
    procs = []
    try:
        t = tools(work)
        kinds = a.sessions.split(",")
        if a.source == "synth":
            cmd = synth_exec(t, work, make_sessions(t, work, a.session_s), kinds, a.session_s if a.continuous else 0)
            run_s = a.run_s or len(kinds) * a.session_s + 15
        else:
            cmd, run_s = a.exec_cmd, a.run_s or 120
        api, rtsp = free_port(), free_port()
        # exec mode: go2rtc's exec module at debug logs each stderr line of the source ("DBG [exec] ..."), so P0 can
        # read the helper's `published audio=` lines from go2rtc.log (at info, go2rtc logs them only inside the error of
        # an exec that never published)
        (work / "g.yaml").write_text(
            ('log: {exec: debug}\n' if a.source == "exec" else '')
            + 'api: {listen: "127.0.0.1:%d"}\nrtsp: {listen: "127.0.0.1:%d"}\nwebrtc: {listen: ""}\n'
            'srtp: {listen: ""}\nstreams:\n  cam1: "exec:%s"\n' % (api, rtsp, cmd if "{output}" in cmd else cmd + " {output}"))
        g = subprocess.Popen([t["g"], "-config", str(work / "g.yaml")], stdout=open(work / "go2rtc.log", "w"),
                             stderr=subprocess.STDOUT, start_new_session=True)
        procs.append(g)
        if not wait_listen(rtsp, 15, g):
            print("restart-gate: go2rtc's RTSP port on 127.0.0.1 did not come up in 15 s; starting the consumer anyway",
                  file=sys.stderr, flush=True)
        segdir = work / "segs"
        segdir.mkdir()
        url = "rtsp://127.0.0.1:%d/cam1%s" % (rtsp, "?video" if a.record == "video" else "")
        c = subprocess.Popen(frigate_cmd(t["ff"], url, a.input, segdir), stdout=subprocess.PIPE,
                             stderr=open(work / "consumer.err", "w"), start_new_session=True)
        procs.append(c)
        w = Watch(c, segdir)
        time.sleep(run_s)
        end_t = time.monotonic() - w.t0
        w.stop()
        starts = []
        if a.source == "exec":
            starts = ledger_starts(Path(a.starts_ledger), time.time() - (time.monotonic() - w.t0))
        elif (work / "starts").exists():
            starts = [float(ln.split()[0]) - (time.time() - time.monotonic()) - w.t0
                      for ln in (work / "starts").read_text().split("\n") if ln.strip()]
        done = sorted(segdir.glob("*.mp4"))[:-1]       # the newest one is still being written
        streams = subprocess.run([t["fp"], "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0",
                                  str(done[-1])], capture_output=True, text=True).stdout if done else ""
        (work / "frames.txt").write_text("".join("%.1f %d\n" % x for x in w.frames))
        (work / "segs.txt").write_text("".join("%.1f %s\n" % (t, n) for n, t in sorted(w.segs.items(), key=lambda x: x[1])))
        if a.source == "synth":
            played = [STATE_OF[kinds[min(i, len(kinds) - 1)]] for i in range(len(starts))]
        else:
            played = played_states(published_states((work / "go2rtc.log").read_text(errors="replace")),
                                   ledger_played(Path(a.starts_ledger)))
            if played is None:
                print("restart-gate: INVALID source=exec: the ledger's published audio and go2rtc's log disagree")
                return 2
        want_audio = wants_audio(a.record, a.source, kinds, played)
        if not valid(starts, w):
            print("restart-gate: INVALID source=%s: the source never started or the consumer got no frame "
                  "(restarts at %s; frames %d)" % (a.source, tuple(round(x, 1) for x in starts),
                                                   w.frames[-1][1] if w.frames else 0))
            return 2
        res = judge(w, starts, end_t, (work / "consumer.err").read_text(), streams, want_audio, played, a.keyint_s)
        for name, ok, why in res:
            print("restart-gate: %s %s (%s)" % ("ok  " if ok else "FAIL", name, why))
        verdict = all(ok for _, ok, _ in res)
        print("restart-gate: %s source=%s sessions=%s input=%s record=%s continuous=%d restarts=%d" % (
            "PASS" if verdict else "FAIL", a.source, a.sessions if a.source == "synth" else "-", a.input, a.record, a.continuous,
            max(0, len(starts) - 1)))
        return 0 if verdict else 1
    finally:
        for p in reversed(procs):
            try:
                os.killpg(p.pid, signal.SIGTERM)       # the groups this run created, by PGID
            except ProcessLookupError:
                pass
        time.sleep(0.5)
        for p in procs:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if a.keep:
            print("restart-gate: kept %s" % work)
        else:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
