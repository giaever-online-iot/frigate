"""W-25 K2 check (spec 7.1, D16; plan Task 12b, run by Task 4 Step 5b). TEST TOOLING: never in the snap.

    k2_check.py <state-dir> <camdir> <name> <on|off> <sessions> <strict|silent-ok>

<sessions> helper sessions on ONE camera, each a real login, with the argv that ships: this checkout's ezviz_source,
unchanged, run by spike/bin/ezviz-source from a private $SNAP under the snap's go2rtc 1.9.14 on 127.0.0.1, with the
generator's line `exec:<snap>/bin/ezviz-source <name> {output}[ audio]#killsignal=15#killtimeout=5`, no preload.
$SNAP/usr/lib/ffmpeg/8.0/bin/ffmpeg is a wrapper (findings R8 A's "diagnostic copy"): it turns the helper's
`-loglevel error` into `-loglevel info`, appends ffmpeg's stderr to <work>/ff.<helper pid>.log, and runs the snap's
ffmpeg n8.1.1 with every other argument unchanged. SNAP_COMMON = <state-dir> (the helper's own gate, ledger, budget
and latch, as built); SNAP_DATA = <work>/data, whose ezviz/cameras links to <camdir>.
Needs W-33 (plan Task 12c): the budget is policy.decide's with the ceiling limits.load reads from
<state-dir>/ezviz/limits.json (absent: 60 an hour); under K2_MIN_CEILING the tool refuses before any login.
The tool takes no lock: run it inside Task 4's hold of /tmp/claude-1000/chim-suites.lock (rev 5, I2).
Per session: wait until policy.decide allows an attempt; then go2rtc starts; a decoding consumer starts the
producer; once the session's
`published` record is in the ledger, go2rtc's producer medias and an ffprobe through go2rtc (the default 5-s probe:
the reference size and fps) are read; the consumer ends, go2rtc stops the helper (`stop`), go2rtc stops.
One line per session, then a verdict line; no host, serial, login, path or payload byte (D11):
  k2-check <name> s<k>/<n> switch=<on|off> video=<WxH@fps|-> audio=<rate/layout|-> ref=<WxH@fps|-> nocodec=<0|1>
    medias=<m|m> published=<on|silent|off|-> frames10=<N>
    anchor_ms=<n|-> rebases=<n|-> one=<n|-> zero=<n|-> windows=<n|-> aud_verdict=<ok|over|unread|unexpected>
    ok|FAIL <reasons>
  k2-check <name>: PASS|FAIL switch=<on|off> sessions=<n> ok=<k>
  k2-check <name> audio: PASS|FAIL switch=<on|off> sessions=<n> ok=<k> over=<k> unread=<k> unexpected=<k>
W-25 rev 9 (spec 7.1, D27, D28, S4): the anchor_ms..windows numbers are the session's end record's `aud`, in spec 7.1's
form. Branch review I1, controller ruling: they never change the K2 verdict (spec 7.1's list only, as before rev 9);
aud_verdict is the session's S4 audio result: with the switch on, a missing or malformed aud is `unread` (review r2:
not a pass; the go's one-retry login re-runs it, or S4 fails) and anchor_ms over 40 is `over`; with the switch off, an
aud is `unexpected`. The audio line is PASS only when every session's aud_verdict is ok.
Exit: the K2 verdict's bit 1 (K2 FAIL: drop K2, D16) OR the audio line's bit 4 (audio FAIL: S4 fails, the spec comes
back, K2 kept): 0 both PASS, 1 K2 FAIL only, 4 audio FAIL only, 5 both; 2 usage, wrong checkout or a low ceiling,
3 latched (no login tried), 77 auth_fail or a tool missing, 143 a TERM.
"""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "spike" / "ezviz"))
sys.path.insert(0, str(HERE))                    # -I leaves the script's own directory off sys.path
from ezviz_source import constants as C, ledger, limits, policy  # noqa: E402  (limits: W-33)
import restart_gate                                       # noqa: E402  tools(), free_port()
import probe                                              # noqa: E402  child_import_error() (rev 6, re-check N5)

K2_MIN_CEILING = 12               # rev 5: GB's probe login + 10 K2 sessions + 1 retry inside one hour (spec 7.1)
LAYOUT = {1: "mono", 2: "stereo"}
VIDEO = re.compile(r"Stream #0:\d+\S*: Video: hevc\b.*?, (\d+)x(\d+)\b.*?, ([\d.]+) fps")
AUDIO = re.compile(r"Stream #0:\d+\S*: Audio: aac \(LC\).*?, (\d+) Hz, (mono|stereo)")
NOCODEC = re.compile(r"could not find codec parameters|unspecified size|unspecified sample", re.I)
WRAPPER = '''#!/usr/bin/python3 -I
import os, sys
a = sys.argv[1:]
a[a.index("-loglevel") + 1] = "info"                  # the helper's -loglevel error; nothing else changes
fd = os.open("%(work)s/ff.%%d.log" %% os.getppid(), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
os.write(fd, ("k2-argv " + " ".join(a) + "\\n").encode())
os.dup2(fd, 2)
os.execv("%(ff)s", ["%(ff)s"] + a)
'''


def input_streams(log: str) -> dict:
    """The helper ffmpeg's `Input #0` streams (until `Output #0` or `Stream mapping`), and any codec-parameter line."""
    sect, on = [], False
    for ln in log.splitlines():
        if ln.startswith("Input #0"):
            on = True
        elif ln.startswith(("Output #0", "Stream mapping")):
            on = False
        elif on:
            sect.append(ln)
    v = next((m for m in map(VIDEO.search, sect) if m), None)
    a = next((m for m in map(AUDIO.search, sect) if m), None)
    return {"video": (int(v[1]), int(v[2]), float(v[3])) if v else None,
            "audio": (int(a[1]), a[2]) if a else None,
            "nocodec": int(bool(NOCODEC.search(log)))}


def frames_in_10s(framecrc: str) -> int:
    """Decoded frames in the 10 s after the consumer's first one (framecrc: `#tb 0: a/b`, then `0, dts, pts, …`)."""
    tb, pts = None, []
    for ln in framecrc.splitlines():
        m = re.match(r"#tb 0: (\d+)/(\d+)", ln)
        if m:
            tb = int(m[1]) / int(m[2])
        elif tb and ln.startswith("0,"):
            pts.append(int(ln.split(",")[2]) * tb)
    return sum(1 for p in pts if pts[0] <= p < pts[0] + 10.0) if pts else 0


AUD_KEYS = ("anchor_ms", "skew_ms", "rebases", "one", "zero", "windows")
AUD_SHOW = ("anchor_ms", "rebases", "one", "zero", "windows")   # spec 7.1's session-line form (branch review I1, M3)
ANCHOR_MAX_MS = 40                 # W-25 D27's bound (presumes AUDIO_CLOCK "arrival"; review r4)


def aud_of(recs: list):
    """The aud of the session's last end record, or None (no end record, no aud, or not D28's six integers)."""
    end = [r for r in recs if r["ev"] in C.END_EVENTS]
    a = end[-1].get("aud") if end else None
    if isinstance(a, dict) and sorted(a) == sorted(AUD_KEYS) and all(type(a[x]) is int for x in AUD_KEYS):
        return a
    return None


def judge(s: dict, switch: str, ref, published_ok: tuple) -> list:
    """Spec 7.1's pass list for one session: the reasons it fails, in a fixed order (empty: ok)."""
    why = []
    if ref is None:
        why.append("no reference")
    elif s["video"] is None or s["video"][:2] != ref[:2] or abs(s["video"][2] - ref[2]) > 0.01 * ref[2]:
        why.append("video")
    if s["audio"] != ((C.AUDIO_RATE, LAYOUT[C.AUDIO_CHANNELS]) if switch == "on" else None):
        why.append("audio")
    if s["nocodec"]:
        why.append("nocodec")
    want = ["video, recvonly, H265"] + (["audio, recvonly, MPEG4-GENERIC/%d" % C.AUDIO_RATE] if switch == "on" else [])
    if sorted(s["medias"]) != sorted(want):
        why.append("medias")
    if s["published"] not in published_ok:
        why.append("published")
    if ref is not None and s["frames10"] < 0.9 * ref[2] * 10:
        why.append("frames10")
    return why


def aud_verdict(s: dict, switch: str) -> str:
    """Branch review I1, controller ruling: the session's audio result, judged under S4 (spec 7.1), never K2's."""
    if switch == "off":
        return "ok" if s["aud"] is None else "unexpected"
    if s["aud"] is None:
        return "unread"
    return "over" if s["aud"]["anchor_ms"] > ANCHOR_MAX_MS else "ok"


def reference(fp: str, url: str):
    """(w, h, fps) of the video through go2rtc with ffprobe's default probe, or None."""
    out = subprocess.run([fp, "-v", "error", "-rtsp_transport", "tcp", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height,r_frame_rate", "-of", "csv=p=0", url],
                         capture_output=True, text=True, timeout=60).stdout.strip()
    m = re.fullmatch(r"(\d+),(\d+),(\d+)/(\d+)", out)
    return (int(m[1]), int(m[2]), int(m[3]) / int(m[4])) if m else None


def medias(api: int, name: str) -> list:
    """go2rtc's producer medias for <name> (as serve-ezviz-audio.test.sh's `t medias` reads them)."""
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with op.open("http://127.0.0.1:%d/api/streams?src=%s" % (api, name), timeout=5) as r:
        j = json.load(r)
    return sorted(m for p in (j.get("producers") or []) for m in (p.get("medias") or []))


def records(lp: Path) -> list:
    return ledger.read_path(lp) if lp.exists() else []


def wait_budget(lp: Path, latch: Path, lim) -> None:
    """Sleep until the helper's own policy allows an attempt, so no login is refused at the camera's door."""
    while True:
        d = policy.decide(records(lp), time.time(), latch_file=latch.exists(), limits=lim)   # W-33's signature
        if d.cls == "latched":
            print("k2-check: the camera is latched; no login tried", flush=True)
            sys.exit(3)
        if d.allow:
            return
        time.sleep(max(1.0, min(60.0, d.next_allowed - time.time() + 1.0)))


def session(t: dict, work: Path, name: str, lp: Path, env: dict) -> tuple:
    api, rtsp = restart_gate.free_port(), restart_gate.free_port()
    cfg = (work / "g.yaml").read_text().replace("API_PORT", str(api)).replace("RTSP_PORT", str(rtsp))
    (work / "g.run.yaml").write_text(cfg)
    url = "rtsp://127.0.0.1:%d/%s" % (rtsp, name)
    t0 = time.time() - 1.0                  # rev 5, m4: this session's records by time (gate.admit may trim the file)
    new = lambda: [r for r in records(lp) if r["t"] >= t0]   # noqa: E731
    g = cons = None
    try:
        g = subprocess.Popen([t["g"], "-config", str(work / "g.run.yaml")], env=env, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        time.sleep(1.0)
        cons = subprocess.Popen([t["ff"], "-v", "error", "-rtsp_transport", "tcp", "-i", url, "-map", "0:v:0", "-t",
                                 "20", "-f", "framecrc", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                start_new_session=True)
        pub, end = None, time.monotonic() + 60
        while pub is None and time.monotonic() < end and cons.poll() is None:
            pub = next((r for r in new() if r["ev"] == "published"), None)
            time.sleep(0.5)
        md = medias(api, name) if pub else []
        ref = reference(t["fp"], url) if pub else None
        try:
            out = cons.communicate(timeout=60)[0].decode(errors="replace")
        except subprocess.TimeoutExpired:
            os.killpg(cons.pid, signal.SIGKILL)
            out = cons.communicate()[0].decode(errors="replace")
        end = time.monotonic() + 30                        # no consumer left: go2rtc stops the helper (stop)
        while time.monotonic() < end and not any(r["ev"] in C.END_EVENTS for r in new()):
            time.sleep(0.5)
    finally:                                               # rev 5, m5: the consumer's group too (SIGTERM mid-session)
        for p in (cons, g):
            if p is not None and p.poll() is None:
                os.killpg(p.pid, signal.SIGTERM)
        for p in (cons, g):
            if p is not None:
                try:
                    p.wait(15)
                except subprocess.TimeoutExpired:
                    os.killpg(p.pid, signal.SIGKILL)
                    p.wait()
    evs = [r["ev"] for r in new()]
    logs = sorted(work.glob("ff.*.log"), key=lambda p: p.stat().st_mtime)
    log = logs[-1].read_text(errors="replace") if logs else ""
    for p in logs:
        p.unlink()
    s = {**input_streams(log), "medias": md, "published": (pub or {}).get("audio", "-"),
         "frames10": frames_in_10s(out), "aud": aud_of(new())}
    return s, ref, evs


def fmt(name, k, n, switch, s, ref, why) -> str:
    v = "%dx%d@%g" % s["video"] if s["video"] else "-"
    au = "%d/%s" % s["audio"] if s["audio"] else "-"
    r = "%dx%d@%g" % ref if ref else "-"
    ad = " ".join("%s=%s" % (x, s["aud"][x] if s["aud"] else "-") for x in AUD_SHOW)
    return ("k2-check %s s%d/%d switch=%s video=%s audio=%s ref=%s nocodec=%d medias=%s published=%s frames10=%d %s"
            " aud_verdict=%s %s"
            % (name, k, n, switch, v, au, r, s["nocodec"], "|".join(s["medias"]) or "-", s["published"],
               s["frames10"], ad, aud_verdict(s, switch), "ok" if not why else "FAIL " + ",".join(why)))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("state")
    ap.add_argument("camdir")
    ap.add_argument("name", choices=("cam1", "cam2"))
    ap.add_argument("switch", choices=("on", "off"))
    ap.add_argument("sessions", type=int, choices=range(1, 100))
    ap.add_argument("mode", choices=("strict", "silent-ok"))
    a = ap.parse_args(argv)
    if probe.child_import_error(sys.executable):                    # the helper must be THIS checkout's (probe.py S3)
        print("k2-check: wrong_checkout", flush=True)                # rev 6 (re-check N5): through test_checkout's guard
        return 2
    lim = limits.load(Path(a.state) / "ezviz" / "limits.json")      # rev 5, I1: W-33's ceiling for this state
    print("k2-check %s: ceiling logins_per_hour=%d source=%s" % (a.name, lim.logins_per_hour, lim.source),
          flush=True)
    if lim.source == "invalid" or lim.logins_per_hour < K2_MIN_CEILING:   # branch review I1: before tools(), no snap needed
        print("k2-check %s: the ceiling is under %d; no login tried" % (a.name, K2_MIN_CEILING), flush=True)
        return 2
    ok_pub = ("off",) if a.switch == "off" else (("on", "silent") if a.mode == "silent-ok" else ("on",))
    work = None
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))          # finally: go2rtc's group, the work dir
    signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})        # a TERM during mkdtemp waits for the try below
    try:
        work = Path(tempfile.mkdtemp(prefix="k2-"))
        signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGTERM})  # a pending TERM raises here, inside the try
        t = restart_gate.tools(work)                                # 77 without the snap file or unsquashfs
        snap = work / "snap"
        (snap / "bin").mkdir(parents=True)
        shutil.copy(HERE.parents[1] / "spike" / "bin" / "ezviz-source", snap / "bin")
        (snap / "opt").mkdir()
        (snap / "opt" / "ezviz-py").symlink_to(Path(sys.executable).parents[1])   # the venv checked above
        ffd = snap / "usr" / "lib" / "ffmpeg" / "8.0" / "bin"
        ffd.mkdir(parents=True)
        (ffd / "ffmpeg").write_text(WRAPPER % {"work": work, "ff": t["ff"]})
        (ffd / "ffmpeg").chmod(0o755)
        (work / "data" / "ezviz").mkdir(parents=True)
        (work / "data" / "ezviz" / "cameras").symlink_to(Path(a.camdir).resolve())
        line = "exec:%s/bin/ezviz-source %s {output}%s#killsignal=15#killtimeout=5" % (
            snap, a.name, " audio" if a.switch == "on" else "")
        if C.STARTTIMEOUT_S != 30:                       # W-34 D6: the generator's line has #starttimeout=60
            line += "#starttimeout=%d" % C.STARTTIMEOUT_S
        (work / "g.yaml").write_text('log: {exec: debug}\napi: {listen: "127.0.0.1:API_PORT"}\n'
                                     'rtsp: {listen: "127.0.0.1:RTSP_PORT"}\nwebrtc: {listen: ""}\nsrtp: {listen: ""}\n'
                                     'streams:\n  %s: "%s"\n' % (a.name, line))
        lp = Path(a.state) / "ezviz" / "state" / ("%s.ledger" % a.name)
        env = dict(os.environ, SNAP=str(snap), SNAP_DATA=str(work / "data"), SNAP_COMMON=str(Path(a.state).resolve()))
        fps, oks, auds = set(), 0, dict.fromkeys(("ok", "over", "unread", "unexpected"), 0)
        for k in range(1, a.sessions + 1):
            wait_budget(lp, lp.with_suffix(".latch"), lim)
            s, ref, evs = session(t, work, a.name, lp, env)               # rev 5, I2: no lock here
            if "auth_fail" in evs:
                print("k2-check %s s%d/%d: auth_fail; stopped (one attempt per go)" % (a.name, k, a.sessions), flush=True)
                return 77
            why = judge(s, a.switch, ref, ok_pub)
            if s["video"]:
                fps.add(s["video"][2])
            oks += not why
            auds[aud_verdict(s, a.switch)] += 1
            print(fmt(a.name, k, a.sessions, a.switch, s, ref, why), flush=True)
        ok = oks == a.sessions and len(fps) == 1                    # one frame rate in every session (spec 7.1)
        print("k2-check %s: %s switch=%s sessions=%d ok=%d%s" % (a.name, "PASS" if ok else "FAIL", a.switch,
              a.sessions, oks, "" if len(fps) <= 1 else " fps differs between sessions"), flush=True)
        aok = auds["ok"] == a.sessions                              # S4's, never K2's (branch review I1)
        print("k2-check %s audio: %s switch=%s sessions=%d %s" % (a.name, "PASS" if aok else "FAIL", a.switch,
              a.sessions, " ".join("%s=%d" % kv for kv in auds.items())), flush=True)
        return (0 if ok else 1) | (0 if aok else 4)
    finally:
        if work is not None:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
