"""Item A's long-session probe (W-23 T12, plan P15, controller ruling C18). TEST TOOLING: never part of the snap.

    probe.py [--diag] [--audio] [--helper] <state-dir> <camdir> <name> <minutes> <form> <count> <ffmpeg>

--helper (round 9): the PRODUCTION path instead of the probe's own reader. The real helper (`python -I -B -m
ezviz_source.main <name> rtsp://127.0.0.1:1/<name>`, as go2rtc's exec runs it; its own gate and ledger, in <state-dir>)
with $SNAP a private tree whose usr/lib/ffmpeg/8.0/bin/ffmpeg is a consumer: `<ffmpeg> -f mpegts -i pipe:0` into
framemd5 (packets, 90 kHz PTS, and decoded frames), so it reads exactly what the helper's ffmpeg child would. After
<minutes> the helper gets SIGTERM by PID (E13); a SIGTERM to the probe is passed on. <form> and <count> are not used
(the helper's constants apply). One line: `probe-helper <name>: rc= records= published= published_s= frames=
decode_errors= pts_step_mode_ms= pts_p99_dev_ms= child_f= stderr_lines= stderr_words= logout=` (class words only;
records= leaves W-34's logout record out, logout= gives its res or -).

One login to the camera named <name>, one CameraSession on build_plan(<form>, <count>), the access units into
`ffmpeg -v error -f hevc -i pipe:0 -f framemd5 <tmp>/hashes` (hashes only, never an image; the hash dir is deleted),
a clean close (`stop`) after <minutes>. It prints ONE line, never a host, serial or login.

State layout (C18). gate.admit has no state-dir parameter and reads paths.state_dir()/camera_dir() from the
environment, so this script sets, in its own os.environ BEFORE it imports or calls the gate:
    SNAP_COMMON = <state-dir>                 -> paths.state_dir()  = <state-dir>/ezviz/state
    SNAP_DATA   = <tmp>/data                  -> paths.camera_dir() = <tmp>/data/ezviz/cameras, a symlink to <camdir>
                                                 (the smallest mapping that fits any <camdir> name)
so `<state-dir>/ezviz/state/<name>.{ledger,session,latch}` are the helper's files and the helper's budget at a
ceiling of 3 (W-33 D12: the probe writes its own limits.json), 60 s apart, the auth latch applies to probe runs
across runs. `probe-run.sh --status` reads that same place.

Ledger: the probe writes what the helper writes for a session it ends itself: `attempt` (by the gate), `login_ok`
(from the factory hook), `published` (D22: the first complete IDR access unit reached the framemd5 ffmpeg AND that
ffmpeg is still alive C.PUBLISH_HOLD_S = 5 s later; output.Output's published_due() rule, mirrored here because
Output owns an rtsp-publishing ffmpeg argv and a hevc framemd5 one does not fit it), then the end record. Without
`published` every clean probe stop would be a P2 end, which is a rung (a wait before the next login); a P2 end never
latches (W-33 D2). Ends follow the helper's SIG_EV: a clean end or SIGTERM/SIGINT in P3 is `stop`, in P2 `start_timeout`, in
P1 `net_fail`; `auth_fail` adds its latch. `published=1` in the output line means the record was written;
first_irap_s is the time from the start of the camera session to the first IDR AU written (0.000 when no IDR AU was written).

rtp_ts_*: per-picture RTP timestamps (packets of one picture share a timestamp), from annexb's own RTP parser, of the
VIDEO only: packets whose payload type the reassembler routes as HEVC right after their push (GA run 2: the audio-like
PT 104 and the descriptor PT 112 have their own timestamp bases and made these numbers meaningless).
step = (ts - previous ts) mod 2**32; monotonic = fraction of steps in (0, 2**31); mode = the most common step;
p99_dev = 99th percentile of |step - mode|.

--diag (GA A1 diagnosis; counters only): the same ONE line, followed by ` diag=` and compact JSON (no spaces):
  pkts      packet bodies the library handed over;          per_min  bodies per minute, the first 5 minutes only
  pt        RTP-parsed bodies per payload type;              drop     Reassembler.drop counts (annexb: frame, rtp, param,
  route_pt  route drops per payload type                              route, evidence, direct, short, plausible, fu_gap,
  rtp_rej   "<header size>:<lead byte>" of frames _rtp_of             fu_cap; fu_part = an FU fragment held, held = a
                                                                      PT-96 body awaiting the promotion: no loss yet)
            refused (legacy, non-RTP IDMX records);          multi    bodies with more than one IDMX sentinel (aggregates)
  desc      the 0x45 map, payload type -> stream type;       nal      NAL types out of the reassembler
  au        access units: n, idr, vcl = first VCL NAL type per AU
  first     the first 20 bodies: [length, header size, payload type, TLV ids in the RTP extension, first 2 payload
            bytes as hex] (None where that stage was not reached)
No payload beyond 2 bytes per packet for 20 packets, no video, nothing that names a camera.

--audio (W-25 gate GB; counters only, D11): the same ONE line, followed by ` audio=` and compact JSON (no spaces) from
AudioDiag: the PT-104 route's counts (pkts, ext4000, bad), the 0x43 descriptor, AU sizes, RTP steps, the bitrate, the
first-seen times, the 720 kHz audio/video skew and the clock it chooses, a decode check (the ADTS frames into
`<ffmpeg> -f aac ... -f framecrc -`, only the CRC LINES counted, in memory) and the camera's IDR interval. No audio
byte is written to a file, a log or the line (D11).
"""
import importlib.util
import json
import math
import statistics
import threading
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

EXIT_USAGE = 64


def _own_checkout(name: str) -> None:
    """Fix wave 1, S4: the ezviz_source this probe imports must be its own checkout's (spike/ezviz next to this
    tests/ directory), not whichever checkout a shared venv's .pth or a PYTHONPATH names. find_spec locates the
    package without running any of its code. Checked before the gate and any camera contact; the line carries no path."""
    own = Path(__file__).resolve().parents[2] / "spike" / "ezviz" / "ezviz_source"
    try:
        spec = importlib.util.find_spec("ezviz_source")
    except (ImportError, ValueError):
        spec = None
    origin = spec.origin if spec is not None else None
    if not origin or Path(origin).resolve().parent != own:
        sys.stderr.write(f"probe {name}: wrong_checkout\n")
        sys.stderr.flush()
        os._exit(2)


def child_import_error(python: str) -> str:
    """S3 for the --helper child: a `python -I` child ignores PYTHONPATH and imports ezviz_source through the venv's
    .pth, which can name another checkout; this checks, without the camera, that `python -I` imports THIS checkout's
    package (as _own_checkout requires of the probe). "" when it does, else a `wrong_checkout` text (no path)."""
    own = Path(__file__).resolve().parents[2] / "spike" / "ezviz" / "ezviz_source"
    try:
        out = subprocess.run([python, "-I", "-B", "-c", "import ezviz_source; print(ezviz_source.__file__)"],
                             capture_output=True, text=True, timeout=60).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        out = ""
    return "" if out and Path(out).resolve().parent == own else "wrong_checkout"


def _usage():
    sys.stderr.write("probe: usage: probe.py [--diag] [--audio] [--helper] <state-dir> <camdir> <name> <minutes> <form> <count> "
                     "<ffmpeg>\n")
    os._exit(EXIT_USAGE)


class _Ended(Exception):
    def __init__(self, ev):
        super().__init__(ev)
        self.ev = ev


class Diag:
    """The --diag counters. packet() is called once per body with the seconds since the session start, the
    Reassembler (after its push) and the NALs that push returned; result() gives the JSON object."""

    def __init__(self, annexb):
        self.ax = annexb
        self.pkts, self.multi = 0, 0
        self.per_min = [0] * 5
        self.pt, self.drop, self.route_pt, self.rtp_rej, self.nal = Counter(), Counter(), Counter(), Counter(), Counter()
        self.first = []
        self.aus = annexb.AccessUnits()
        self.au_n, self.au_idr, self.au_vcl = 0, 0, Counter()

    @staticmethod
    def _tlv_ids(ext: bytes) -> list:
        ids, o = [], 0
        while o + 2 <= len(ext):
            end = o + ext[o + 1] + 2
            if end > len(ext):
                break
            ids.append(ext[o])
            o = end
        return ids

    def packet(self, t: float, body: bytes, reasm, nals: list) -> None:
        ax = self.ax
        self.pkts += 1
        if 0 <= t < 300:
            self.per_min[int(t // 60)] += 1
        if body.count(ax.SENTINEL) > 1:
            self.multi += 1
        got = ax._frame_of(body)
        hs = pt = None
        tlvs, b2 = [], ""
        if got is not None:
            frame, hs = got
            pkt = ax._rtp_of(frame)
            if pkt is None:
                self.rtp_rej[f"{hs}:{frame[0]:02x}"] += 1
                b2 = frame[hs:hs + 2].hex()
            else:
                pt, tlvs, b2 = pkt.pt, self._tlv_ids(pkt.ext), pkt.payload[:2].hex()
                self.pt[str(pt)] += 1
        if reasm.drop is not None:
            self.drop[reasm.drop] += 1
            if reasm.drop == "route" and pt is not None:
                self.route_pt[str(pt)] += 1
        if len(self.first) < 20:
            self.first.append([len(body), hs, pt, tlvs, b2])
        for nal in nals:
            self.nal[str(ax._nal_type(nal[4:]))] += 1
            for au, idr in self.aus.push(nal):
                self._au(au, idr)

    def _au(self, au: bytes, idr: bool) -> None:
        self.au_n += 1
        self.au_idr += idr
        for n in au.split(self.ax.START):
            if n and self.ax._nal_type(n) < 32:
                self.au_vcl[str(self.ax._nal_type(n))] += 1
                break

    def result(self, reasm) -> dict:
        for au, idr in self.aus.flush():
            self._au(au, idr)
        last = max((i for i, v in enumerate(self.per_min) if v), default=-1)
        return {"pkts": self.pkts, "per_min": self.per_min[:last + 1], "pt": dict(self.pt), "drop": dict(self.drop),
                "route_pt": dict(self.route_pt), "rtp_rej": dict(self.rtp_rej), "multi": self.multi,
                "desc": {str(k): v for k, v in sorted(reasm.descriptors().items())} if reasm else {},
                "nal": dict(self.nal), "au": {"n": self.au_n, "idr": self.au_idr, "vcl": dict(self.au_vcl)},
                "first": self.first}


class AudioDiag:
    """The --audio counters (gate GB). packet(t, body, reasm_desc) once per body and video(t, rtp_ts, idr) once per video
    picture, t the seconds since the session start (monotonic); result() closes the decoder and gives the JSON object.
    Nothing of an access unit is kept: sizes and times only, and the decoder's stdout is counted, never stored (D11).
    steps: "1024" counts every RTP step within +-(rate // 1000) samples of 1024, "other" every other step, and "jitter"
    is a SEPARATE count, a subset of "1024": those steps whose arrival gap was over half a frame off nominal. One late
    packet shows as two jitter counts (the long gap before it and the short one after it).
    close() ends the decoder child and is idempotent; the caller runs it on every exit path, result() runs it too.
    W-25 rev 9 (spec D25, D26, review r1): steps.top/min/max are the signed step values; d23 runs the helper's own
    AudioClock (arrival, begun at the first frame after a picture, begun again after each re-base) over the stamps:
    rebases, zero, one, the residual's range, resid_med (first and last 10 s), slope (samples a second, least squares
    pooled over the segments between re-bases), to512_h (hours until the last segment's fit reaches +-512, at most
    999) and round, spec 13's rounding alternative over the same stamps (drops: a step of 0 frames or fewer; holes: 2 or
    more). start gives first_ms (skew720 first - first_med, in ms) and the helper's own AudioTrack's D26 window run
    over the arrival times: anchor_ms, windows."""

    def __init__(self, ffmpeg):
        from ezviz_source import aac, annexb, output
        self.aac, self.ax, self.output, self.ffmpeg = aac, annexb, output, ffmpeg
        self.route = aac.AacRoute()
        self.pkts, self.sizes, self.steps = 0, [], Counter()
        self.d43_n, self.d43_len = 0, 0
        self.first = {"desc43_s": None, "aac_s": None, "idr_s": None}
        self.last_ts = self.last_t = None
        self.v = None                                               # (rtp_ts, t) of the latest video picture
        self.skew = []                                              # (t, skew720) per audio frame after a picture
        self.idr_ts = []
        self.proc, self.frames, self.errors, self._threads = None, 0, 0, []
        from ezviz_source import audio, constants as C
        self.signed = Counter()                                     # every step value, signed int32 (D25)
        self.clock = None                                           # d23: the helper's AudioClock
        self.seg = []                                               # d23: [(t, residual)] per segment between re-bases
        self.rnd = None                                             # spec 13: (first stamp, unwrapped, last index)
        self.rdrops = self.rholes = 0
        self.now = 0.0
        self.track = audio.AudioTrack(C.AUDIO_RATE, C.AUDIO_CHANNELS, "arrival", C.AUDIO_GAP_S, now=lambda: self.now)
        self.audio = audio
        self.v0 = None                                              # the first IDR's RTP stamp: the track's PTS 0

    @staticmethod
    def _desc_len(ext: bytes) -> int:
        """The length byte of the first 0x43 TLV that is at least 10 bytes (the one aac.descriptor reads)."""
        o = 0
        while o + 2 <= len(ext) and o + ext[o + 1] + 2 <= len(ext):
            if ext[o] == 0x43 and ext[o + 1] >= 10:
                return ext[o + 1]
            o += ext[o + 1] + 2
        return 0

    def _start_decoder(self) -> bool:
        try:
            self.proc = subprocess.Popen([self.ffmpeg, "-v", "error", "-f", "aac", "-i", "pipe:0", "-f", "framecrc", "-"],
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                         env=self.output.child_env(), close_fds=True, bufsize=0)
        except OSError:
            self.proc = False
            return False

        def count(stream, rows):
            n = 0
            for line in stream:
                if line.strip() and (rows is None or not line.startswith(b"#")):
                    n += 1
            setattr(self, "frames" if rows else "errors", n)
        self._threads = [threading.Thread(target=count, args=(self.proc.stdout, True), daemon=True),
                         threading.Thread(target=count, args=(self.proc.stderr, None), daemon=True)]
        for th in self._threads:
            th.start()
        return True

    def packet(self, t: float, body: bytes, reasm_desc: dict) -> None:
        ax, aac = self.ax, self.aac
        got = ax._frame_of(body)
        pkt = ax._rtp_of(got[0]) if got else None
        if pkt is not None and pkt.has_ext and aac.descriptor(pkt.ext) is not None:
            self.d43_n += 1
            self.d43_len = self.d43_len or self._desc_len(pkt.ext)
            if self.first["desc43_s"] is None:
                self.first["desc43_s"] = t
        res = self.route.push(body, reasm_desc)
        if res is None:
            return
        au, ts = res
        self.pkts += 1
        self.sizes.append(len(au))
        if self.first["aac_s"] is None:
            self.first["aac_s"] = t
        if self.last_ts is not None:
            step = (ts - self.last_ts) & 0xFFFFFFFF
            sstep = step - (1 << 32) if step >= 1 << 31 else step
            self.signed[sstep] += 1
            if self.rnd is not None:                                # spec 13: round((stamp - first) / 1024)
                first, run, last = self.rnd
                run += sstep
                idx = round(run / aac.SAMPLES_PER_FRAME)
                if idx - last <= 0:
                    self.rdrops += 1
                else:
                    self.rholes += idx - last >= 2
                    last = idx
                self.rnd = (first, run, last)
            rate = self.route.meta[0] if self.route.meta else 16000
            nominal = aac.SAMPLES_PER_FRAME
            if abs(step - nominal) <= rate // 1000:                 # spec 5.2: a step is 1024 within +-1 ms of samples
                self.steps[str(nominal)] += 1
                if abs((t - self.last_t) - nominal / rate) > nominal / rate / 2:
                    self.steps["jitter"] += 1                       # and it ARRIVED over half a frame off (a subset)
            else:
                self.steps["other"] += 1
        self.last_ts, self.last_t = ts, t
        if self.v is not None:                                      # d23 from the first frame after a picture
            if self.clock is None:
                self.clock = self.audio.AudioClock(self.route.meta[0] if self.route.meta else 16000, "arrival")
                self.clock.begin(ts)
                self.seg.append([(t, 0)])
                self.rnd = (ts, 0, 0)
            elif self.clock.pos(ts) is None:
                self.clock.begin(ts)
                self.seg.append([(t, 0)])
            else:
                self.seg[-1].append((t, self.clock.resid))
        if self.v0 is not None:                                     # D26's window, the helper's own track
            self.now = t
            self.track.on_meta(self.route.meta)
            self.track.on_audio(au, ts)
        if self.v is not None:                                      # 45a - 8v in 720 kHz units, the library's wrap, then
            wrap = ((45 * ts - 8 * self.v[0] + 2 ** 31) % 2 ** 32) - 2 ** 31      # the arrival term (m3)
            self.skew.append((t, round(wrap - 720000 * (t - self.v[1]))))
        if self.route.meta is not None and self.proc is None:
            self._start_decoder()
        if self.route.meta is not None and self.proc:
            try:
                self.proc.stdin.write(aac.adts_header(len(au), *self.route.meta) + au)
            except (BrokenPipeError, ValueError, OSError):
                self.proc = False

    def video(self, t: float, rtp_ts: int, idr: bool) -> None:
        self.v = (rtp_ts, t)
        if idr and self.v0 is None:
            self.v0 = rtp_ts
            self.now = t
            self.track.start(self.route.meta, 0)
        if self.v0 is not None:
            self.now = t
            self.track.on_video((rtp_ts - self.v0) & 0xFFFFFFFF, rtp_ts, False)
        if idr:
            self.idr_ts.append(rtp_ts)
            if self.first["idr_s"] is None:
                self.first["idr_s"] = t

    def _d23(self) -> dict:
        c, rows = self.clock, [x for s in self.seg for x in s]
        if c is None:
            return None
        t0, t1 = rows[0][0], rows[-1][0]
        med = lambda xs: round(statistics.median(xs)) if xs else None
        slope, h = drift(self.seg)
        return {"rebases": c.rebases, "zero": c.zero, "one": c.one, "rmin": c.rmin, "rmax": c.rmax,
                "resid_med": [med([r for t, r in rows if t <= t0 + 10]), med([r for t, r in rows if t >= t1 - 10])],
                "slope": slope, "to512_h": h, "round": {"drops": self.rdrops, "holes": self.rholes}}

    def close(self) -> None:
        proc, self.proc = self.proc, False                          # idempotent; later packets see no decoder
        if proc:
            try:
                proc.stdin.close()
            except OSError:
                pass
            for th in self._threads:
                th.join(30)
            try:
                proc.wait(30)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            proc.stdout.close()
            proc.stderr.close()

    def result(self) -> dict:
        self.close()
        meta = self.route.meta
        rate, ch = meta if meta else (0, 0)
        n = len(self.sizes)
        kbps_raw = sum(self.sizes) * 8 / (n * self.aac.SAMPLES_PER_FRAME / (rate or 16000)) / 1000 if n else 0.0
        kbps = round(kbps_raw, 1)                                   # reported to one decimal; the bitrate uses the raw value
        med = lambda xs: round(statistics.median(xs)) if xs else None
        sk = self.skew
        window = lambda lo, hi: [v for t, v in sk if lo <= t <= hi]
        first_med = med(window(sk[0][0], sk[0][0] + 10)) if sk else None
        last_med = med(window(sk[-1][0] - 10, sk[-1][0])) if sk else None
        # The literal 16000 is intended (W-25 branch review m4): the skew above is `45 * ts`, 720000 / 16000 = 45, so it
        # is in 720 kHz units only for a 16 kHz audio clock. Any other measured rate makes that skew meaningless, so
        # `shared` stays off and the clock choice falls to "arrival", the spec's fail-safe.
        shared = (sk != [] and abs(sk[0][1]) <= 720000 and abs(last_med - first_med) <= 14400 and rate == 16000)
        idr = [((b - a) & 0xFFFFFFFF) / 90000 for a, b in zip(self.idr_ts, self.idr_ts[1:])]
        f = self.first
        r3 = lambda x: None if x is None else round(x, 3)
        tc = self.track.counters()
        return {"pkts": self.pkts, "ext4000": self.route.ext_4000,
                "desc43": {"len": self.d43_len, "rate": rate, "ch": ch, "n": self.d43_n},
                "bad": {"shape": self.route.drops["shape"], "size": self.route.drops["size"]},
                "au": {"min": min(self.sizes, default=0), "med": med(self.sizes) or 0, "max": max(self.sizes, default=0)},
                "steps": {"1024": self.steps["1024"], "other": self.steps["other"], "jitter": self.steps["jitter"],
                          "top": [[v, n] for v, n in sorted(self.signed.items(), key=lambda x: (-x[1], x[0]))[:8]],
                          "min": min(self.signed, default=None), "max": max(self.signed, default=None)},
                "d23": self._d23(),
                "start": {"first_ms": round((sk[0][1] - first_med) / 720, 1) if sk else None,
                          "anchor_ms": tc["anchor_ms"], "windows": tc["windows"]},
                "kbps": kbps,
                "first": {"desc43_s": r3(f["desc43_s"]), "aac_s": r3(f["aac_s"]), "idr_s": r3(f["idr_s"])},
                "desc43_before_idr": int(f["desc43_s"] is not None and f["idr_s"] is not None
                                         and f["desc43_s"] <= f["idr_s"]),
                "skew720": {"first": sk[0][1] if sk else None, "last": sk[-1][1] if sk else None,
                            "first_med": first_med, "last_med": last_med},
                "decode": {"errors": self.errors, "s": round(self.frames * self.aac.SAMPLES_PER_FRAME / rate, 3)
                           if rate else 0.0, "frames": self.frames},
                "idr": {"n": len(idr), "med_s": r3(statistics.median(idr)) if idr else None,
                        "max_s": r3(max(idr)) if idr else None},
                "chosen": {"rate": rate, "ch": ch, "clock": "shared" if shared else "arrival",
                           "bitrate": 1000 * min(64, max(32, math.ceil(kbps_raw / 8) * 8))}}


def drift(segs: list):
    """D25, review r1: the residual's slope in samples a second, least squares pooled over the segments (one intercept
    each), and the hours until the last segment's fitted line reaches +-512 (at most 999; 999 when flat)."""
    sxy = sxx = 0.0
    for s in segs:
        if len(s) < 2:
            continue
        mx, my = statistics.fmean(t for t, _ in s), statistics.fmean(r for _, r in s)
        sxy += sum((t - mx) * (r - my) for t, r in s)
        sxx += sum((t - mx) ** 2 for t, _ in s)
    slope = sxy / sxx if sxx else 0.0
    last = segs[-1] if segs else []
    if not last or slope == 0:
        return round(slope, 3), 999.0
    mx, my = statistics.fmean(t for t, _ in last), statistics.fmean(r for _, r in last)
    end = my + slope * (last[-1][0] - mx)
    h = max(0.0, (512 - end) / slope if slope > 0 else (end + 512) / -slope) / 3600
    return round(slope, 3), round(min(h, 999.0), 3)


def ts_stats(tss: list):
    steps = [(b - a) & 0xFFFFFFFF for a, b in zip(tss, tss[1:])]
    if not steps:
        return 0.0, 0, 0
    mono = sum(1 for s in steps if 0 < s < 1 << 31) / len(steps)
    mode = Counter(steps).most_common(1)[0][0]
    devs = sorted(abs(s - mode) for s in steps)
    return mono, mode, devs[max(0, -(-99 * len(devs) // 100) - 1)]


def main(argv: list) -> int:
    flags = []
    while argv and argv[0] in ("--diag", "--audio", "--helper") and argv[0] not in flags:
        flags.append(argv[0])
        argv = argv[1:]
    diag, audio, helper = "--diag" in flags, "--audio" in flags, "--helper" in flags
    if len(argv) != 7:
        _usage()
    state_dir, camdir, name, minutes, form, count, ffmpeg = argv
    try:
        minutes_f, count_i = float(minutes), int(count)
    except ValueError:
        _usage()
    if not re.fullmatch(r"[a-z0-9_]{1,32}", name) or minutes_f <= 0 or form not in ("extend", "repeat"):
        _usage()
    _own_checkout(name)                                              # S4: before the gate, the ledger, any contact
    work = Path(tempfile.mkdtemp(prefix="w23-probe-hash"))          # 0700: hashes, ffmpeg stderr, the camdir link
    (work / "data" / "ezviz").mkdir(parents=True)
    (work / "data" / "ezviz" / "cameras").symlink_to(Path(camdir).resolve())
    os.environ["SNAP_COMMON"] = str(Path(state_dir).resolve())      # C18: before any ezviz_source import
    os.environ["SNAP_DATA"] = str(work / "data")
    os.environ["SNAP"] = str(work / "unused")
    try:
        from ezviz_source import constants as C, limits, paths     # after the environment lines (C18)
        try:                                                        # D12: the probe's own ceiling, before any gate
            limits.write(C.W23_LOGINS_PER_HOUR, paths.limits_file())
        except OSError:
            sys.stderr.write(f"probe {name}: limits_write_failed\n")
            return 75
        if helper:
            return _run_helper(name, minutes_f, ffmpeg, work)
        return _run(name, minutes_f, form, count_i, ffmpeg, work, diag, audio)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def counters(pk: str, fr: str, err: str):
    """R3: the consumer's numbers from its three outputs (the stream-copied framemd5, the decoded framemd5, its
    `-v error` stderr): frames = decoded rows, decode_errors = non-empty stderr lines, and the PTS step mode and the
    p99 deviation from 40 ms, in ms in the packets' #tb. framemd5 comment lines (#) and blank lines are not rows."""
    rows = lambda s: [ln for ln in s.splitlines() if ln and not ln.startswith("#")]
    tb = next((ln.split(":", 1)[1].strip() for ln in pk.splitlines() if ln.startswith("#tb 0:")), "1/90000")
    ms = 1000 * int(tb.split("/")[0]) / int(tb.split("/")[1])
    pts = [int(r.split(",")[2]) for r in rows(pk)]
    steps = [(b - a) * ms for a, b in zip(pts, pts[1:])]
    mode = Counter(round(x, 3) for x in steps).most_common(1)[0][0] if steps else 0.0
    devs = sorted(abs(x - 40.0) for x in steps)
    return len(rows(fr)), len(rows(err)), mode, devs[max(0, -(-99 * len(devs) // 100) - 1)] if devs else 0.0


def _run_helper(name, minutes, ffmpeg, work) -> int:
    from ezviz_source import ledger, paths
    if not (os.path.isfile(ffmpeg) and os.access(ffmpeg, os.X_OK)):
        sys.stderr.write(f"probe {name}: config: ffmpeg is not an executable file\n")
        return 78
    py = sys.executable
    if child_import_error(py):                                      # before the gate, the ledger, any contact
        sys.stderr.write(f"probe {name}: wrong_checkout\n")
        return 2
    q = shlex.quote
    bindir = work / "snap" / "usr" / "lib" / "ffmpeg" / "8.0" / "bin"
    bindir.mkdir(parents=True)
    (bindir / "ffmpeg").write_text(                                # the helper's child: record -f, then consume
        f"#!/bin/sh\nprintf '%s\\n' \"$@\" > {q(str(work / 'child.argv'))}\n"
        f"exec {q(ffmpeg)} -hide_banner -v error -f mpegts -i pipe:0 -map 0:v -c copy -f framemd5 "
        f"{q(str(work / 'pk'))} -map 0:v -f framemd5 {q(str(work / 'fr'))} 2> {q(str(work / 'ff.err'))}\n")
    (bindir / "ffmpeg").chmod(0o700)
    os.environ["SNAP"] = str(work / "snap")
    lp = paths.state_dir() / f"{name}.ledger"
    read = (lambda: ledger.parse(lp.read_bytes()) if lp.exists() else [])
    base = len(read())
    with open(work / "helper.err", "wb") as err:
        p = subprocess.Popen([py, "-I", "-B", "-m", "ezviz_source.main", name, f"rtsp://127.0.0.1:1/{name}"],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err, close_fds=True)
    for sig in (signal.SIGTERM, signal.SIGINT):                     # a stop of the probe stops the helper (E13);
        signal.signal(sig, lambda *_: p.send_signal(signal.SIGTERM))  # R2: a no-op once p is reaped (no stray PID)
    try:
        rc = p.wait(minutes * 60)                                   # a refusal or a session end returns early
    except subprocess.TimeoutExpired:
        os.kill(p.pid, signal.SIGTERM)                              # by PID only
        try:
            rc = p.wait(30)
        except subprocess.TimeoutExpired:
            p.kill()
            rc = p.wait()
    recs = read()[base:]
    ev = [r["ev"] for r in recs if r["ev"] != "logout"]               # W-34 D14: the session's own records
    lo = next((r.get("res") for r in recs if r["ev"] == "logout"), None)
    t = {r["ev"]: r["t"] for r in recs}
    pub_s = f"{t['published'] - t['attempt']:.3f}" if "published" in t and "attempt" in t else "-"
    txt = (lambda f: f.read_text(errors="replace") if f.exists() else "")
    frames, derr, mode, p99 = counters(txt(work / "pk"), txt(work / "fr"), txt(work / "ff.err"))
    argv = (work / "child.argv").read_text().splitlines() if (work / "child.argv").exists() else []
    child_f = argv[argv.index("-i") - 1] if "-i" in argv and argv.index("-i") >= 1 else "-"
    lines = (work / "helper.err").read_text(errors="replace").splitlines()
    words = [m.group(1) if (m := re.match(rf"ezviz-source {name}: ([a-z_]+)", ln)) else "other" for ln in lines]
    print(f"probe-helper {name}: rc={rc} records={','.join(ev)} published={int('published' in ev)} published_s={pub_s} "
          f"frames={frames} decode_errors={derr} pts_step_mode_ms={mode:.3f} pts_p99_dev_ms={p99:.3f} "
          f"child_f={child_f if re.fullmatch(r'[a-z0-9]+', child_f) else '-'} stderr_lines={len(lines)} "
          f"stderr_words={','.join(words)} logout={lo if isinstance(lo, str) and lo.isalpha() else '-'}", flush=True)
    return 0 if rc == 0 else 75


def _run(name, minutes, form, count, ffmpeg, work, diag=False, audio=False) -> int:
    from ezviz_source import annexb, camera, gate, ledger, output, paths, signals
    from ezviz_source import constants as C

    # M1: everything that can be wrong without a camera is checked BEFORE gate.admit, so a bad ffmpeg path or
    # keepalive count costs no attempt (as the helper's R2-N4 check does). No ledger write on these exits.
    if not (os.path.isfile(ffmpeg) and os.access(ffmpeg, os.X_OK)):
        sys.stderr.write(f"probe {name}: config: ffmpeg is not an executable file\n")
        return 78
    try:
        plan = camera.build_plan(form, count)
        render = camera.render_seconds(plan)
    except ValueError:
        _usage()

    S = {"phase": "P0", "lp": None, "t0": None, "login_ok": 0, "published": 0, "first_irap": 0.0, "render": render,
         "ka_sent": 0, "ka_failed": 0, "proc": None, "first_idr": None}
    tss = []
    SIG_EV = {"P1": "net_fail", "P2": "start_timeout", "P3": "stop"}      # the helper's T-END E4, E7, E13

    def on_attempt(t, lp):
        S["phase"], S["t0"], S["lp"] = "P1", t, lp

    def on_login_ok():
        with signals.critical():
            with ledger.Ledger(S["lp"]) as L:
                L.append({"t": time.time(), "ev": "login_ok", "dur": None})
            S["phase"], S["login_ok"] = "P2", 1
        errf = open(work / "ffmpeg.err", "wb")
        try:
            S["proc"] = subprocess.Popen(
                [ffmpeg, "-hide_banner", "-v", "error", "-f", "hevc", "-i", "pipe:0", "-f", "framemd5",
                 str(work / "hashes")], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errf,
                env=output.child_env(), close_fds=True, bufsize=0)
        except OSError:
            raise _Ended("output_end") from None
        finally:
            errf.close()

    def published_due(now):
        return (S["phase"] == "P2" and S["first_idr"] is not None and now - S["first_idr"] >= C.PUBLISH_HOLD_S
                and S["proc"].poll() is None)

    signals.install()
    signal.signal(signal.SIGINT, signal.getsignal(signal.SIGTERM))    # Ctrl-C in a direct run ends like a SIGTERM
    try:
        adm = gate.admit(name, on_attempt=on_attempt)
    except gate.Refused as r:
        print(f"probe {name}: end={r.cls}", flush=True)
        return r.code
    except signals.Terminating:
        return 0
    cam, ev, code = adm.cam, "session_end", 75
    sess = reasm = None
    dg = Diag(annexb) if diag else None
    ad = AudioDiag(ffmpeg) if audio else None
    pend = None                                       # the latest video picture, held until its IDR flag is known
    try:
        sess = camera.CameraSession(cam, plan=plan, timeout=C.SOCKET_TIMEOUT_S, on_login_ok=on_login_ok)
        reasm, aus = annexb.Reassembler(), annexb.AccessUnits()
        deadline, last_ka, t_start = time.monotonic() + minutes * 60, 0.0, time.monotonic()

        def feed(au, idr):
            if S["first_idr"] is None and not idr:
                return
            try:
                S["proc"].stdin.write(au)
            except (BrokenPipeError, ValueError, OSError):
                raise _Ended("output_end") from None
            if S["first_idr"] is None:
                S["first_idr"] = time.monotonic()
                S["first_irap"] = S["first_idr"] - t_start

        with sess:
            for body in sess.packets():
                got = annexb._frame_of(body)                       # the reassembler's own RTP parser
                pkt = annexb._rtp_of(got[0]) if got else None
                nals = reasm.push(body)
                # video only: the PT the reassembler routes as HEVC after this push (the promoted PT 96 included)
                now = time.monotonic()
                if pkt is not None and reasm._is_hevc_route(pkt.pt) and (not tss or tss[-1] != pkt.ts):
                    tss.append(pkt.ts)
                    if ad is not None:
                        if pend is not None:
                            ad.video(*pend)
                        pend = [now - t_start, pkt.ts, False]
                if pend is not None and any(annexb._nal_type(nal[4:]) in (19, 20) for nal in nals):
                    pend[2] = True
                if ad is not None:
                    ad.packet(now - t_start, body, reasm.descriptors())
                now = time.monotonic()
                if dg is not None:
                    dg.packet(now - t_start, body, reasm, nals)
                for nal in nals:
                    for au, idr in aus.push(nal):
                        feed(au, idr)
                now = time.monotonic()
                if published_due(now):
                    with signals.critical():
                        with ledger.Ledger(S["lp"]) as L:
                            L.append({"t": time.time(), "ev": "published", "dur": None})
                        S["phase"], S["published"] = "P3", 1
                if now - last_ka >= 1.0:
                    last_ka = now
                    kes = list(sess._stream.keepalive_events)    # sampled before __exit__ drops them
                    S["ka_sent"] = sum(1 for e in kes if e.sent)
                    S["ka_failed"] = len(kes) - S["ka_sent"]
                    if sess.keepalive_failed():
                        raise _Ended("session_end")
                if now >= deadline:
                    raise _Ended(SIG_EV[S["phase"]] if S["phase"] != "P1" else "net_fail")
            raise _Ended("session_end")
    except _Ended as e:
        ev, code = e.ev, (0 if e.ev == "stop" else 75)
    except signals.Terminating:
        ev = SIG_EV[S["phase"]]
        code = 0 if ev == "stop" else 75
    except Exception as e:                                    # noqa: BLE001 - only its class is used
        sys.stderr.write(f"probe {name}: exception {type(e).__name__}\n")
        cls = camera.classify(e, logged_in=S["phase"] != "P1")
        ev, code = cls, (C.EXIT_AUTH if cls == "auth_fail" else 75)
    finally:
        if ad is not None:
            ad.close()                                    # M8: the decoder child ends on every exit path
    try:
        if sess is not None:
            sess.__exit__(None, None, None)
        p = S["proc"]
        if p is not None:
            try:
                p.stdin.close()
            except OSError:
                pass
            try:
                p.wait(2.0 if signals.sigterm_seen() else 30.0)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
    except signals.Terminating:
        pass
    with signals.critical():
        signals.mark_ended()
        t = time.time()
        with ledger.Ledger(S["lp"]) as L:
            L.append({"t": t, "ev": ev, "dur": round(t - S["t0"], 3)})
            if ev == "auth_fail":
                gate.write_latch(paths.state_dir(), name)
                L.append({"t": t, "ev": "latch", "dur": None})
    hashes = work / "hashes"
    frames = 0
    if hashes.exists():
        frames = sum(1 for ln in hashes.read_text(errors="replace").splitlines() if ln and not ln.startswith("#"))
    errfile = work / "ffmpeg.err"
    derr = len([ln for ln in errfile.read_text(errors="replace").splitlines() if ln.strip()]) if errfile.exists() else 0
    mono, mode, dev = ts_stats(tss)
    t_end = time.time()
    if ad is not None and pend is not None:
        ad.video(*pend)
    print(f"probe {name}: end={ev} login_ok={S['login_ok']} published={S['published']} "
          f"session_s={t_end - S['t0']:.3f} first_irap_s={S['first_irap']:.3f} render_s={S['render']:.3f} "
          f"keepalive_sent={S['ka_sent']} keepalive_failed={S['ka_failed']} frames={frames} decode_errors={derr} "
          f"rtp_ts_monotonic={mono:.4f} rtp_ts_step_mode={mode} rtp_ts_step_p99_dev={dev} "
          f"pts_seen={sorted(reasm.pts_seen()) if reasm else []}"
          + (" diag=" + json.dumps(dg.result(reasm), separators=(",", ":")) if dg is not None else "")
          + (" audio=" + json.dumps(ad.result(), separators=(",", ":")) if ad is not None else ""), flush=True)
    return code


if __name__ == "__main__":
    rc = main(sys.argv[1:])
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(rc)
