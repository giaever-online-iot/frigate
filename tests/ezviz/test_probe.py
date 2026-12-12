"""Item A's long-session probe (W-23 T12, plan P15, C18) against the loopback fake camera. No real camera.

probe.py <state-dir> <camdir> <name> <minutes> <form> <count> <ffmpeg>; its ledger lives in
<state-dir>/ezviz/state (C18). A 0.5-minute run is the "1-minute run" of the brief.
"""
import _path  # noqa: F401
import json
import math
import os
import random
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import fixtures
from ezviz_source import limits, policy
from test_audio import B, SHAPES
from fixtures import CANARIES, CODE, LOOPBACK, SERIAL, SNAP_FILE, evs, rec, real_ffmpeg  # noqa: F401
from fixtures import desc43, rfc3640, rtp_body, tlvs

HERE = Path(__file__).resolve().parent
PROBE = HERE / "probe.py"
LINE = re.compile(
    r"^probe cam1: end=(?P<end>\w+) login_ok=(?P<login_ok>\d+) published=(?P<published>[01]) "
    r"session_s=(?P<session_s>[\d.]+) first_irap_s=(?P<first_irap_s>[\d.]+) render_s=(?P<render_s>[\d.]+) "
    r"keepalive_sent=(?P<keepalive_sent>\d+) keepalive_failed=(?P<keepalive_failed>\d+) "
    r"frames=(?P<frames>\d+) decode_errors=(?P<decode_errors>\d+) rtp_ts_monotonic=(?P<mono>[\d.]+) "
    r"rtp_ts_step_mode=(?P<mode>\d+) rtp_ts_step_p99_dev=(?P<dev>\d+) pts_seen=(?P<pts>\[[\d, ]*\])$")


def _pgrp(stat: Path):
    """The process group of a live (non-zombie) /proc/<pid>/stat, else None."""
    try:
        f = stat.read_text().rsplit(")", 1)[1].split()
    except (OSError, IndexError):
        return None
    return int(f[2]) if f[0] != "Z" else None


class ProbeCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="w23-probe-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cams = self.tmp / "cams"
        self.cams.mkdir(mode=0o700)
        self.fake = None
        self.addCleanup(self._stop_fake)

    def _stop_fake(self):
        if self.fake is not None:
            try:
                os.killpg(self.fake.pid, 15)
                self.fake.wait(5)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                pass
            try:
                os.killpg(self.fake.pid, 9)
            except ProcessLookupError:
                pass

    def start_fake(self, ffmpeg: str, *args, clip=None) -> int:
        clip = clip or fixtures.make_es(ffmpeg, self.tmp / "clip.h265", 4)
        self.stats = self.tmp / "fake.stats.json"
        port_file = self.tmp / "fake.port"
        self.fake = subprocess.Popen(
            [_path.isolated_python(), "-I", str(HERE / "fakecam.py"), "--code", CODE, "--es", str(clip), "--stats",
             str(self.stats), "--port-file", str(port_file), *args],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        end = time.monotonic() + 15
        while not port_file.exists():
            self.assertLess(time.monotonic(), end, "fake camera did not start")
            time.sleep(0.02)
        port = int(port_file.read_text())
        f = self.cams / "cam1.conf"
        f.write_text(f"host={LOOPBACK}\nport={port}\nserial={SERIAL}\nlogin={CODE}\n")
        f.chmod(0o600)
        return port

    def probe_cmd(self, ffmpeg: str, minutes="0.5", name="cam1", count="300", diag=False, helper=False):
        return [_path.isolated_python(), "-I", "-B", str(PROBE), *(["--diag"] if diag else []),
                *(["--helper"] if helper else []), str(self.tmp / "common"), str(self.cams), name, minutes, "extend",
                count, ffmpeg]

    def probe(self, ffmpeg: str, minutes="0.5", name="cam1", count="300", diag=False, helper=False):
        env = _path.child_env()
        for k in ("SNAP", "SNAP_DATA", "SNAP_COMMON"):
            env.pop(k, None)                      # the probe sets its own (C18)
        (self.tmp / "tmp").mkdir(exist_ok=True)
        env["TMPDIR"] = str(self.tmp / "tmp")     # so a leftover hash dir is this run's, and visible
        p = subprocess.run(self.probe_cmd(ffmpeg, minutes, name, count, diag, helper), env=env, stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=180)
        return p

    def ledger(self):
        return fixtures.read_ledger(self.tmp)


class Probe(ProbeCase):
    def test_probe_against_fakecam_prints_one_line_no_marker(self):
        ff = real_ffmpeg()
        self.start_fake(ff)
        p = self.probe(ff)
        self.assertEqual(p.returncode, 0, p.stderr)
        lines = p.stdout.splitlines()
        self.assertEqual(len(lines), 1, p.stdout)
        m = LINE.match(lines[0])
        self.assertIsNotNone(m, lines[0])
        self.assertEqual(m["end"], "stop")
        self.assertEqual(m["login_ok"], "1")
        self.assertGreaterEqual(int(m["frames"]), 600, lines[0])
        self.assertEqual(m["published"], "1")
        self.assertEqual(m["decode_errors"], "0")
        self.assertEqual(m["pts"], "[96]")
        self.assertGreaterEqual(float(m["session_s"]), 29.0)
        self.assertLess(float(m["session_s"]), 0.5 * 60 + 15)                         # the deadline is the deadline
        self.assertEqual(evs(self.ledger()), ["attempt", "login_ok", "published", "stop"])   # D22; D4 applies across runs
        self.assertEqual(self.fake.poll(), None)
        for where, data in (("stdout", p.stdout), ("stderr", p.stderr),
                            ("ledger", (self.tmp / "common/ezviz/state/cam1.ledger").read_text())):
            for marker in (*CANARIES, LOOPBACK, SERIAL, CODE):
                self.assertNotIn(marker, data, f"{marker} in {where}")
        self.assertEqual(list((self.tmp / "tmp").iterdir()), [])    # the hash file is gone

    def test_probe_respects_budget(self):
        ff = real_ffmpeg()
        self.start_fake(ff)
        now = time.time()
        fixtures.seed_ledger(self.tmp, [rec(now - 3000 + 100 * i, "attempt") if i % 2 == 0 else
                                        rec(now - 3000 + 100 * i, "net_fail", 1.0) for i in range(6)])
        before = (self.tmp / "common/ezviz/state/cam1.ledger").read_text()
        t0 = time.monotonic()
        p = self.probe(ff)
        self.assertIn("probe cam1: end=budget_wait", p.stdout, p.stderr)
        self.assertEqual(p.returncode, 75)
        self.assertLess(time.monotonic() - t0, 10)
        self.assertEqual(json.loads(self.stats.read_text())["connects"], 0)
        self.assertEqual((self.tmp / "common/ezviz/state/cam1.ledger").read_text(), before)   # a refusal writes nothing

    def test_probe_writes_ceiling_3_and_its_gate_honours_it(self):     # D12, S3
        ff = real_ffmpeg()
        self.start_fake(ff)
        for _ in range(3):
            self.assertEqual(self.probe(ff, "0.2").returncode, 0)
            fixtures.shift_ledger(self.tmp, 120)                         # past the 60 s spacing, still in the hour
        lf = self.tmp / "common/ezviz/limits.json"
        self.assertEqual((lf.read_text(), lf.stat().st_mode & 0o777), ('{"logins_per_hour": 3}\n', 0o600))
        p = self.probe(ff, "0.2")                                        # the 4th inside the hour
        self.assertEqual(p.returncode, 75, p.stdout + p.stderr)
        self.assertIn("budget_wait", p.stdout + p.stderr)

    def test_probe_limits_write_failed_is_rc_75_and_leaves_nothing(self):   # M2: D12's refusal branch
        ez = self.tmp / "common" / "ezviz"
        ez.parent.mkdir(parents=True)
        ez.write_text("not a directory")                  # the limits write's mkdir fails
        p = self.probe(real_ffmpeg())
        self.assertEqual(p.returncode, 75, p.stderr)
        self.assertEqual(p.stdout, "")
        self.assertEqual(p.stderr.splitlines(), ["probe cam1: limits_write_failed"])
        self.assertTrue(ez.is_file())                     # no state dir, so no ledger
        self.assertEqual(list((self.tmp / "tmp").iterdir()), [])   # the work dir is gone

    def test_rtp_ts_stats(self):
        ff = real_ffmpeg()
        self.start_fake(ff)                                 # fakecam's TS_STEP is a constant 3600 per picture
        p = self.probe(ff)
        m = LINE.match(p.stdout.strip())
        self.assertIsNotNone(m, p.stdout + p.stderr)
        self.assertEqual(m["mode"], "3600")
        self.assertEqual(float(m["mono"]), 1.0)
        self.assertEqual(m["dev"], "0")

    def test_rtp_ts_stats_are_video_only(self):
        # GA run 2 on the real camera: the audio-like PT 104 and the descriptor PT 112 have their own timestamp bases;
        # mixed into the list they gave monotonic 0.62 and a p99 deviation of 2.8e9. Task 21's TIMESTAMP_MODE reads
        # these three numbers, so they describe the HEVC video route only (here the promoted PT 96)
        ff = real_ffmpeg()
        self.start_fake(ff, "--real-shape")
        p = self.probe(ff, "0.2")
        m = LINE.match(p.stdout.strip())
        self.assertIsNotNone(m, p.stdout + p.stderr)
        self.assertEqual(m["pts"], "[96, 104, 112]")
        self.assertEqual((m["mono"], m["mode"], m["dev"]), ("1.0000", "3600", "0"), p.stdout)

    def test_three_clean_probe_runs_do_not_latch(self):                 # I2a: published makes a clean stop a P3 end
        ff = real_ffmpeg()
        self.start_fake(ff)
        for _ in range(3):
            p = self.probe(ff, "0.2")
            self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
            self.assertIn("end=stop", p.stdout)
            self.assertIn("published=1", p.stdout)
            fixtures.shift_ledger(self.tmp, 120)                           # past the 60 s spacing
        recs = self.ledger()
        self.assertEqual(evs(recs), ["attempt", "login_ok", "published", "stop"] * 3)
        d = policy.decide(recs, time.time(), latch_file=False, limits=limits.DEFAULT)
        self.assertNotEqual(d.cls, "latched")                              # published makes a clean stop a P3 end (no rung); P2 ends no longer latch either (W-33 D2)
        self.assertFalse(d.latch_now)

    def test_pre_admit_checks_cost_no_attempt(self):                     # M1
        ff = real_ffmpeg()
        self.start_fake(ff)
        p = self.probe(ff, count="1")                                      # build_plan needs >= 6
        self.assertEqual(p.returncode, 64, p.stdout + p.stderr)
        p = self.probe(str(self.tmp / "no-such-ffmpeg"))
        self.assertEqual(p.returncode, 78, p.stdout + p.stderr)
        self.assertFalse((self.tmp / "common/ezviz/state/cam1.ledger").exists())
        self.assertEqual(json.loads(self.stats.read_text())["connects"], 0)

    def test_b2_descriptor_camera_publishes(self):
        # GA A1 diagnosis, H1: a camera that announces its video as 0x45 stream type 0xB2 on PT 96 (hevc in the
        # library's table) must publish like the plain fake; before the fix every packet was dropped (frames=0)
        ff = real_ffmpeg()
        self.start_fake(ff, "--desc-stream-type", "0xb2")
        p = self.probe(ff, "0.2")
        m = LINE.match(p.stdout.strip())
        self.assertIsNotNone(m, p.stdout + p.stderr)
        self.assertEqual((m["end"], m["published"], m["decode_errors"]), ("stop", "1", "0"), p.stdout)
        self.assertGreaterEqual(int(m["frames"]), 200, p.stdout)

    def test_h264_descriptor_camera_is_not_hevc(self):                  # the control: 0x1B owns PT 96, no video
        ff = real_ffmpeg()
        self.start_fake(ff, "--desc-stream-type", "0x1b")
        p = self.probe(ff, "0.2")
        m = LINE.match(p.stdout.strip())
        self.assertIsNotNone(m, p.stdout + p.stderr)
        self.assertEqual((m["login_ok"], m["published"], m["frames"]), ("1", "0", "0"), p.stdout)

    def diag_of(self, p):
        """--diag: the ONE line is the default line, then ` diag=` and compact JSON (no spaces)."""
        lines = p.stdout.splitlines()
        self.assertEqual(len(lines), 1, p.stdout + p.stderr)
        head, sep, js = lines[0].partition(" diag=")
        self.assertEqual(sep, " diag=", lines[0])
        m = LINE.match(head)
        self.assertIsNotNone(m, head)
        self.assertNotIn(" ", js)
        for marker in (*CANARIES, LOOPBACK, SERIAL, CODE):
            self.assertNotIn(marker, p.stdout + p.stderr)
        return m, json.loads(js)

    def test_diag_counters_on_the_plain_fake(self):                     # GA A1 diagnosis: the output shape
        ff = real_ffmpeg()
        self.start_fake(ff)
        p = self.probe(ff, "0.2", diag=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        m, d = self.diag_of(p)
        self.assertEqual((m["end"], m["published"]), ("stop", "1"))
        self.assertEqual(sorted(d), ["au", "desc", "drop", "first", "multi", "nal", "per_min", "pkts", "pt", "route_pt",
                                     "rtp_rej"])
        self.assertGreater(d["pkts"], 200)
        self.assertEqual(sum(d["per_min"]), d["pkts"])
        self.assertEqual(len(d["per_min"]), 1)                          # 0.2 minutes: the first minute only
        self.assertEqual(d["pt"], {"96": d["pkts"]})
        self.assertEqual((d["desc"], d["route_pt"], d["rtp_rej"], d["multi"]), ({}, {}, {}, 0))
        self.assertLessEqual(set(d["drop"]), {"frame", "rtp", "param", "route", "evidence", "direct", "short",
                                              "plausible", "fu_gap", "fu_cap", "fu_part", "held"})
        self.assertGreater(d["drop"].get("fu_part", 0), 0)               # the fake fragments its IDR pictures
        self.assertEqual(sum(v for k, v in d["drop"].items() if k != "fu_part"), 0, d["drop"])
        self.assertTrue({"32", "33", "34", "1"} <= set(d["nal"]), d["nal"])
        idrs = d["nal"].get("19", 0) + d["nal"].get("20", 0)               # x265's clip: IDR_N_LP (20), then CRA (21)
        self.assertGreater(idrs, 0, d["nal"])
        self.assertGreater(d["au"]["n"], 100)
        self.assertIn(d["au"]["idr"], (idrs - 1, idrs))                    # the last AU may still be pending at the stop
        self.assertEqual(d["au"]["vcl"].get("21", 0) + d["au"]["vcl"].get("20", 0) + d["au"]["vcl"].get("19", 0),
                         d["au"]["idr"] + d["au"]["vcl"].get("21", 0))
        self.assertEqual(sum(d["au"]["vcl"].values()), d["au"]["n"])
        self.assertEqual(len(d["first"]), 20)
        for e in d["first"]:
            self.assertEqual(len(e), 5, e)
            ln, hs, pt, tlvs, b2 = e
            self.assertIsInstance(ln, int)
            self.assertEqual((hs, pt, tlvs), (12, 96, []))
            self.assertRegex(b2, r"^[0-9a-f]{4}$")
        self.assertEqual(d["first"][0][4], "4001")                        # VPS (type 32), layer 0, TID 1

    def test_diag_names_the_route_drop(self):                            # 0x1B owns PT 96: every video packet at route
        ff = real_ffmpeg()
        self.start_fake(ff, "--desc-stream-type", "0x1b")
        p = self.probe(ff, "0.2", diag=True)
        m, d = self.diag_of(p)
        self.assertEqual((m["published"], m["frames"]), ("0", "0"))
        self.assertEqual(d["desc"], {"96": 0x1B})
        self.assertEqual(d["drop"], {"route": d["pkts"]})
        self.assertEqual(d["route_pt"], {"96": d["pkts"]})
        self.assertEqual((d["nal"], d["au"]), ({}, {"n": 0, "idr": 0, "vcl": {}}))
        self.assertEqual(d["first"][0][3], [0x45])                        # the descriptor rides on a picture's first packet

    def test_real_shape_camera_publishes(self):
        # GA A1 diagnosis round 2: the real camera announces hevc on PT 15 (never used) and sends it on PT 96. The
        # library promotes PT 96 (payloads.py:1125-1157); before the fix every packet was dropped at route (frames=0)
        ff = real_ffmpeg()
        self.start_fake(ff, "--real-shape")
        p = self.probe(ff, "0.2", diag=True)
        m, d = self.diag_of(p)
        self.assertEqual(d["desc"], {"15": 0x24})
        self.assertEqual(set(d["pt"]), {"96", "104", "112"})
        self.assertEqual(d["first"][0][:4], [64, 12, 112, [0x40, 0x45, 0x41]])
        self.assertEqual(d["first"][1][:4], [44, 12, 112, [0x42, 0x43]])
        self.assertEqual([e[4] for e in d["first"][2:5]], ["4001", "4201", "4401"])
        self.assertEqual(set(d["route_pt"]), {"104", "112"}, d["route_pt"])     # PT 96 is never dropped at route
        self.assertEqual((m["end"], m["published"], m["decode_errors"]), ("stop", "1", "0"), p.stdout)
        self.assertGreaterEqual(int(m["frames"]), 200, p.stdout)

    HELPER_LINE = re.compile(
        r"^probe-helper cam1: rc=(?P<rc>\d+) records=(?P<recs>[a-z_,]*) published=(?P<pub>[01]) "
        r"published_s=(?P<pub_s>[\d.]+|-) frames=(?P<frames>\d+) decode_errors=(?P<derr>\d+) "
        r"pts_step_mode_ms=(?P<mode>[\d.]+) pts_p99_dev_ms=(?P<dev>[\d.]+) child_f=(?P<cf>[a-z0-9]+|-) "
        r"stderr_lines=(?P<sl>\d+) stderr_words=(?P<sw>[a-z_,]*) logout=(?P<lo>[a-z]+|-)$")      # W-34 D14

    def test_helper_mode_runs_the_production_path(self):              # round 9: the real helper, rtp mode, E13
        ff = real_ffmpeg()
        self.start_fake(ff)
        p = self.probe(ff, "0.25", helper=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        lines = p.stdout.splitlines()
        self.assertEqual(len(lines), 1, p.stdout + p.stderr)
        m = self.HELPER_LINE.match(lines[0])
        self.assertIsNotNone(m, lines[0])
        self.assertEqual((m["rc"], m["recs"], m["pub"], m["cf"]), ("0", "attempt,login_ok,published,stop", "1", "mpegts"))
        self.assertEqual(m["lo"], "ok", p.stdout)                         # W-34: records= skips it; logout= says it
        self.assertTrue(5.0 <= float(m["pub_s"]) < 10.0, lines[0])         # first IDR + 5 s (D22)
        self.assertGreaterEqual(int(m["frames"]), 150, lines[0])           # 15 s at 25 fps, from the first IDR
        self.assertEqual((m["derr"], m["mode"], m["dev"]), ("0", "40.000", "0.000"), lines[0])
        self.assertLessEqual(set(m["sw"].split(",")), {"attempt", "login_ok", "published", "stop"}, lines[0])
        self.assertEqual(int(m["sl"]), len(m["sw"].split(",")))
        self.assertEqual(evs(self.ledger()), ["attempt", "login_ok", "published", "stop"])   # the helper's real gate
        self.assertEqual(json.loads(self.stats.read_text())["logins_ok"], 1)
        for marker in (*CANARIES, LOOPBACK, SERIAL, CODE):
            self.assertNotIn(marker, p.stdout + p.stderr)
        self.assertEqual(list((self.tmp / "tmp").iterdir()), [])          # the work dir is gone

    def test_helper_mode_sigterm_mid_run_is_a_stop(self):              # R1: the probe passes its SIGTERM on (E13)
        ff = real_ffmpeg()
        self.start_fake(ff)
        env = _path.child_env()
        for k in ("SNAP", "SNAP_DATA", "SNAP_COMMON"):
            env.pop(k, None)
        p = subprocess.Popen(self.probe_cmd(ff, "5", helper=True), env=env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
        self.addCleanup(lambda: p.poll() is None and os.killpg(p.pid, 9))
        t0, group = time.monotonic(), lambda: [ln for ln in Path("/proc").glob("[0-9]*/stat") if _pgrp(ln) == p.pid]
        while time.monotonic() - t0 < 8 or "published" not in evs(self.ledger()):
            self.assertLess(time.monotonic() - t0, 60, "never published")
            self.assertIsNone(p.poll(), "probe ended early")
            time.sleep(0.1)
        self.assertGreaterEqual(len(group()), 3)                          # the probe, the helper, its consumer
        p.send_signal(15)                                                  # to the probe's PID only
        out, err = p.communicate(timeout=40)
        self.assertEqual((p.returncode, err), (0, ""), out)
        m = self.HELPER_LINE.match(out.rstrip("\n"))
        self.assertIsNotNone(m, out)
        self.assertEqual((m["rc"], m["recs"], m["pub"]), ("0", "attempt,login_ok,published,stop", "1"), out)
        self.assertEqual(evs(self.ledger()), ["attempt", "login_ok", "published", "stop"])
        self.assertEqual(group(), [])                                      # no helper (or consumer) left

    def test_helper_mode_counts_a_broken_stream(self):                 # R3: decode_errors on a corrupted picture
        import fakecam
        ff = real_ffmpeg()
        aus = fakecam.access_units(fakecam.split_nals(fixtures.make_es(ff, self.tmp / "full.h265", 4).read_bytes()))
        bad = [n[:4] + b"\xff" * (len(n) - 4) if (n[0] >> 1) & 0x3F < 32 and k % 50 == 49 else n
               for k, au in enumerate(aus) for n in au]               # garbage slice data in each GOP's last picture
        (self.tmp / "bad.h265").write_bytes(b"".join(b"\x00\x00\x00\x01" + n for n in bad))
        self.start_fake(ff, clip=self.tmp / "bad.h265")
        p = self.probe(ff, "0.2", helper=True)
        m = self.HELPER_LINE.match(p.stdout.strip())
        self.assertIsNotNone(m, p.stdout + p.stderr)
        self.assertEqual((m["recs"], m["cf"]), ("attempt,login_ok,published,stop", "mpegts"), p.stdout)
        self.assertGreater(int(m["derr"]), 0, p.stdout)
        self.assertGreaterEqual(int(m["frames"]), 100, p.stdout)

    def test_non_idr_start_is_not_fed_until_the_first_idr(self):        # the IDR gate
        import fakecam
        ff = real_ffmpeg()
        full = fixtures.make_es(ff, self.tmp / "full.h265", 4)
        aus = fakecam.access_units(fakecam.split_nals(full.read_bytes()))
        lead = 12                                                          # 12 P pictures (0.48 s at 25 fps) first
        clip = [n for au in aus[1:1 + lead] + aus[:50] for n in au]
        (self.tmp / "lead.h265").write_bytes(b"".join(b"\x00\x00\x00\x01" + n for n in clip))
        self.start_fake(ff, clip=self.tmp / "lead.h265")
        p = self.probe(ff, "0.2")
        m = LINE.match(p.stdout.strip())
        self.assertIsNotNone(m, p.stdout + p.stderr)
        self.assertGreaterEqual(float(m["first_irap_s"]), 0.4, p.stdout)  # not at the first picture
        self.assertEqual(m["published"], "1")

    def test_sigterm_after_published_is_a_stop(self):                    # signals.install(): a SIGTERM is E13, rc 0
        ff = real_ffmpeg()
        self.start_fake(ff)
        env = _path.child_env()
        for k in ("SNAP", "SNAP_DATA", "SNAP_COMMON"):
            env.pop(k, None)
        (self.tmp / "tmp").mkdir(exist_ok=True)
        env["TMPDIR"] = str(self.tmp / "tmp")
        p = subprocess.Popen(self.probe_cmd(ff, "5"), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, start_new_session=True)
        self.addCleanup(lambda: p.poll() is None and p.kill())
        end = time.monotonic() + 60
        while "published" not in evs(self.ledger()):
            self.assertLess(time.monotonic(), end, "never published")
            if p.poll() is not None:
                self.fail("probe ended before it published: " + p.communicate()[0])
            time.sleep(0.1)
        p.terminate()
        out, err = p.communicate(timeout=20)
        self.assertEqual(p.returncode, 0, out + err)
        self.assertEqual(evs(self.ledger()), ["attempt", "login_ok", "published", "stop"])
        self.assertEqual(list((self.tmp / "tmp").iterdir()), [])           # the Terminating path removes the hash dir too


class DiagUnit(unittest.TestCase):
    """The counters without a camera or ffmpeg: per-minute bins (minutes=3 gives 3), the 20-packet sample, frames
    that never reach RTP."""

    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("w23_probe", PROBE)
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        from ezviz_source import annexb
        self.annexb = annexb

    def run_diag(self, bodies_at):
        d, r = self.mod.Diag(self.annexb), self.annexb.Reassembler()
        for t, body in bodies_at:
            d.packet(t, body, r, r.push(body))
        return d.result(r)

    def test_per_minute_bins_for_a_three_minute_run(self):
        body = fixtures.rtp_body(104, 1, 0, b"\x01\x02\x03\x04\x05")
        res = self.run_diag([(t, body) for t in (0.0, 59.9, 60.0, 61.0, 125.0, 179.9)])
        self.assertEqual(res["per_min"], [2, 2, 2])
        self.assertEqual(res["pkts"], 6)
        self.assertEqual((res["pt"], res["drop"], res["route_pt"]), ({"104": 6}, {"route": 6}, {"104": 6}))

    def test_per_minute_bins_stop_at_five(self):
        body = fixtures.rtp_body(104, 1, 0, b"\x01\x02\x03\x04\x05")
        res = self.run_diag([(t * 30.0, body) for t in range(20)])   # 0 .. 570 s
        self.assertEqual(res["per_min"], [2, 2, 2, 2, 2])
        self.assertEqual(res["pkts"], 20)

    def test_helper_child_import_guard(self):                          # round 9: S3 for the --helper child
        self.assertEqual(self.mod.child_import_error(sys.executable), "")
        fake = Path(fixtures.tmpdir(self)) / "python"
        fake.write_text("#!/bin/sh\necho /elsewhere/spike/ezviz/ezviz_source/__init__.py\n")
        fake.chmod(0o700)
        self.assertIn("wrong_checkout", self.mod.child_import_error(str(fake)))
        fake.write_text("#!/bin/sh\nexit 1\n")
        self.assertIn("wrong_checkout", self.mod.child_import_error(str(fake)))

    def test_helper_counters_from_the_consumer_outputs(self):          # R3: frames are decoded rows, not packets
        pk = lambda *ts: "#format: frame checksums\n#tb 0: 1/90000\n#media_type 0: video\n\n" + "".join(
            f"0, {t}, {t}, 3600, 99, {t:032x}\n" for t in ts)
        fr = "#tb 0: 1/25\n0, 0, 0, 1, 3110400, aa\n\n0, 2, 2, 1, 3110400, bb\n"
        err = "\n[hevc @ 0x1] Could not find ref with POC 3\n[hevc @ 0x1] Error constructing the frame RPS.\n"
        self.assertEqual(self.mod.counters(pk(0, 3600, 7200), fr, err), (2, 2, 40.0, 0.0))   # 3 packets, 2 frames
        self.assertEqual(self.mod.counters(pk(0, 3600, 10800), "", ""), (0, 0, 40.0, 40.0))
        self.assertEqual(self.mod.counters("", "", ""), (0, 0, 0.0, 0.0))

    def test_helper_late_sigterm_after_the_helper_ended_still_prints_the_line(self):   # R2
        import contextlib
        import io
        import signal
        real = subprocess.Popen

        class LateTerm(real):                         # a helper that has ended, then a SIGTERM reaches the probe
            def wait(self, timeout=None):
                rc = super().wait(timeout)
                os.kill(os.getpid(), signal.SIGTERM)
                return rc
        for s in (signal.SIGTERM, signal.SIGINT):
            self.addCleanup(signal.signal, s, signal.getsignal(s))
        work, out = Path(fixtures.tmpdir(self)), io.StringIO()
        with unittest.mock.patch.dict(os.environ, SNAP_COMMON=str(work)), \
                unittest.mock.patch.object(self.mod, "child_import_error", return_value=""), \
                unittest.mock.patch.object(subprocess, "Popen", lambda argv, **kw: LateTerm(["true"], **kw)), \
                contextlib.redirect_stdout(out):
            rc = self.mod._run_helper("cam1", 0.5, "/bin/true", work)
        self.assertEqual(rc, 0)
        self.assertRegex(out.getvalue(), r"^probe-helper cam1: rc=0 records= published=0 ")

    def test_first_twenty_and_non_rtp_frames(self):
        legacy = b"\xfa" + bytes([0x80, 96, 0, 1, 0, 0, 0, 0]) + b"\x55\x66\x77\x88" + b"\x40\x01\x0c"
        lbody = len(legacy).to_bytes(4, "little") + legacy
        agg = fixtures.rtp_body(96, 1, 0, b"\x40\x01\x0c\x01") + fixtures.rtp_body(96, 2, 0, b"\x42\x01\x01\x01")
        res = self.run_diag([(0.0, lbody)] * 15 + [(1.0, b"\x00\x01\x02")] * 5 + [(2.0, agg)] * 3)
        self.assertEqual(len(res["first"]), 20)
        self.assertEqual(res["first"][0], [len(lbody), 13, None, [], "4001"])   # header size 13, no RTP, payload 40 01
        self.assertEqual(res["first"][19], [3, None, None, [], ""])
        self.assertEqual(res["rtp_rej"], {"13:fa": 15})
        self.assertEqual(res["multi"], 3)                                        # two sentinels in one body
        self.assertEqual(res["drop"], {"rtp": 15, "frame": 8})


def _load_probe():
    import importlib.util
    spec = importlib.util.spec_from_file_location("w25_probe", PROBE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


probe = _load_probe()


class AudioDiagTest(unittest.TestCase):
    """W-25 Task 3: the --audio counters (gate GB's tooling), fed directly with bodies from fixtures.rtp_body."""

    def test_counts_and_chosen_line(self):
        ff = fixtures.real_ffmpeg()
        d = probe.AudioDiag(ff)
        with tempfile.TemporaryDirectory() as tmp:
            tone = fixtures.aac_tone(ff, tmp, seconds=12)               # list of raw AUs, 16 kHz mono
        d.packet(0.00, rtp_body(112, 1, 0, b"", ext=tlvs(desc43(16000, 1))), reasm_desc={})
        d.video(0.05, rtp_ts=90000, idr=True)                          # first IDR after the first 0x43
        for k, au in enumerate(tone):
            t = 0.06 + k * 0.064
            d.packet(t, rtp_body(104, k, 16000 + k * 1024, rfc3640(au)), reasm_desc={})
            d.video(t, rtp_ts=90000 + int(k * 0.064 * 90000), idr=False)
        r = d.result()
        self.assertEqual(r["pkts"], len(tone))
        self.assertEqual(r["desc43"], {"len": 10, "rate": 16000, "ch": 1, "n": 1})
        self.assertEqual(r["bad"], {"shape": 0, "size": 0})
        self.assertEqual(r["steps"]["other"], 0)
        self.assertEqual(r["desc43_before_idr"], 1)
        self.assertEqual(r["decode"]["errors"], 0)
        self.assertAlmostEqual(r["decode"]["s"], len(tone) * 0.064, delta=0.07)
        self.assertEqual(r["chosen"]["rate"], 16000)
        self.assertIn(r["chosen"]["clock"], ("shared", "arrival"))

    def test_no_payload_reaches_disk(self):                          # D11: no audio byte in any file
        canary = b"QZPAYLOADCANARY" * 4
        cwd, old = os.getcwd(), tempfile.tempdir
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            tempfile.tempdir = tmp
            try:
                d = probe.AudioDiag(fixtures.real_ffmpeg())
                d.packet(0.0, rtp_body(112, 1, 0, b"", ext=tlvs(desc43(16000, 1))), reasm_desc={})
                d.video(0.01, rtp_ts=0, idr=True)
                for k in range(20):
                    d.packet(0.02 + k * 0.064, rtp_body(104, k + 2, k * 1024, rfc3640(canary)), reasm_desc={})
                d.result()
            finally:
                os.chdir(cwd)
                tempfile.tempdir = old
            hits = [f for f in Path(tmp).rglob("*") if f.is_file() and canary[:15] in f.read_bytes()]
        self.assertEqual(hits, [])

    def test_bad_shape_counted(self):
        d = probe.AudioDiag(fixtures.real_ffmpeg())
        for k in range(3):                                           # the old fake's G.711-like body
            d.packet(k * 0.02, rtp_body(104, k, k * 160, b"\xd5" * 160), reasm_desc={})
        r = d.result()
        self.assertEqual((r["bad"]["shape"], r["decode"]["frames"]), (3, 0))

    def test_shared_clock_when_audio_and_video_share_an_epoch(self):  # A3 m3 (Step 5's mutant), m14 (idr)
        # Both streams on one epoch: audio frame j at 0.064 j s (RTP 1024 j), video every 40 ms for 10 s, then every
        # 200 ms (a night-mode frame-rate drop), an IDR every 2 s. With the arrival term skew720 is 0 throughout; without
        # it the medians are 11520 and 69120 (worked on 2026-12-09), so the m3 mutant chooses "arrival".
        ff = fixtures.real_ffmpeg()
        d = probe.AudioDiag(ff)
        with tempfile.TemporaryDirectory() as tmp:
            tone = fixtures.aac_tone(ff, tmp, seconds=20)
        d.packet(0.0, rtp_body(112, 1, 0, b"", ext=tlvs(desc43(16000, 1))), reasm_desc={})
        ev, t = [], 0.0
        while t < 20.0 - 1e-9:
            ev.append((round(t, 6), 0, round(t * 90000)))
            t += 0.040 if t < 10.0 - 1e-9 else 0.200
        ev += [(round(j * 0.064, 6), 1, j) for j in range(min(len(tone), 312))]
        for t, kind, x in sorted(ev):
            if kind == 0:
                d.video(t, rtp_ts=x, idr=x % 180000 == 0)
            else:
                d.packet(t, rtp_body(104, x + 2, x * 1024, rfc3640(tone[x])), reasm_desc={})
        r = d.result()
        self.assertEqual(r["skew720"]["first_med"], 0)
        self.assertEqual(r["skew720"]["last_med"], 0)
        self.assertEqual(r["chosen"]["clock"], "shared")
        self.assertEqual((r["idr"]["n"], r["idr"]["med_s"], r["idr"]["max_s"]), (9, 2.0, 2.0))

    def _feed(self, d, rows, size=60):
        """rows: (arrival t, rtp ts) per audio frame, after a 0x43 and an IDR."""
        d.packet(0.0, rtp_body(112, 1, 0, b"", ext=tlvs(desc43(16000, 1))), reasm_desc={})
        d.video(0.01, rtp_ts=0, idr=True)
        for k, (t, ts) in enumerate(rows):
            n = size(k) if callable(size) else size
            d.packet(t, rtp_body(104, k + 2, ts, rfc3640(b"x" * n)), reasm_desc={})

    def test_step_semantics(self):                                   # Task 3b M4: +-1 ms is rate // 1000 samples
        d = probe.AudioDiag(fixtures.real_ffmpeg())
        # steps: 1024 on time | 1024 after a 0.2 s gap (jitter) | 1024 only 10 ms later (jitter) | 928 (other)
        # | 1040 (within +-16 of 1024, on time) | 1041 (other: 17 off)
        rows = [(0.1, 0), (0.164, 1024), (0.364, 2048), (0.374, 3072), (0.438, 4000), (0.502, 5040), (0.566, 6081)]
        self._feed(d, rows)
        r = d.result()
        self.assertEqual({k: r["steps"][k] for k in ("1024", "other", "jitter")},
                         {"1024": 4, "other": 2, "jitter": 2})              # jitter is a subset of "1024"
        self.assertEqual((r["steps"]["min"], r["steps"]["max"]), (928, 1041))   # rev 9: the signed values too

    def test_kbps_and_bitrate_from_the_unrounded_value(self):        # Task 3b M7: 32.04 kbit/s -> 40000, not 32000
        d = probe.AudioDiag(fixtures.real_ffmpeg())
        self._feed(d, [(0.1 + k * 0.064, k * 1024) for k in range(100)], size=lambda k: 257 if k < 32 else 256)
        r = d.result()
        self.assertEqual(r["kbps"], 32.0)
        self.assertEqual(r["chosen"]["bitrate"], 40000)
        d = probe.AudioDiag(fixtures.real_ffmpeg())
        self._feed(d, [(0.1 + k * 0.064, k * 1024) for k in range(100)], size=256)
        r = d.result()
        self.assertEqual((r["kbps"], r["chosen"]["bitrate"]), (32.0, 32000))

    def test_desc43_before_idr_is_zero_when_late_or_never(self):     # Task 3b M4
        d = probe.AudioDiag(fixtures.real_ffmpeg())
        d.video(0.0, rtp_ts=0, idr=True)
        d.packet(0.5, rtp_body(112, 1, 0, b"", ext=tlvs(desc43(16000, 1))), reasm_desc={})
        self.assertEqual(d.result()["desc43_before_idr"], 0)
        d = probe.AudioDiag(fixtures.real_ffmpeg())
        d.video(0.0, rtp_ts=0, idr=True)
        self.assertEqual(d.result()["desc43_before_idr"], 0)

    # W-25 plan rev 9 Task 5 (spec D25, D26, r1): the step values, d23 and start
    def _session(self, shape, seconds=60, first_late=0.0, seed=5, slow_until=0.0):
        """A probe session on one of findings GB2's shapes: 0x43, then a picture every 40 ms (IDR every 2 s) and an audio
        frame every 64 ms, each arriving 0-8 ms after its capture, the audio due before first_late held until then, and
        the audio captured before slow_until 100 ms later still."""
        rnd, d = random.Random(seed), probe.AudioDiag(fixtures.real_ffmpeg())
        d.packet(0.0, rtp_body(112, 1, 0, b"", ext=tlvs(desc43(16000, 1))), reasm_desc={})
        ev = [(0.01 + 0.04 * i + rnd.uniform(0, 0.002), 0, i) for i in range(int(seconds / 0.04))]
        prev = 0.0
        for k in range(int(seconds / 0.064)):
            c = 0.04 + 0.064 * k
            a = max(c + rnd.uniform(0, 0.008) + (0.1 if c < slow_until else 0.0), first_late if c < first_late else 0.0,
                    prev + 1e-4)
            prev = a
            ev.append((a, 1, k))
        for t, kind, x in sorted(ev):
            if kind == 0:
                d.video(t, rtp_ts=(7 + 3600 * x) % 2**32, idr=x % 50 == 0)
            else:
                d.packet(t, rtp_body(104, x + 2, SHAPES[shape](x), rfc3640(b"x" * 60)), reasm_desc={})
        return d.result()

    def test_steps_top_min_max_are_the_signed_step_values(self):
        r = self._session("tick10")
        self.assertEqual(sorted(v for v, _ in r["steps"]["top"]), [960, 1120])
        self.assertEqual(sum(n for _, n in r["steps"]["top"]), r["pkts"] - 1)
        self.assertEqual((r["steps"]["min"], r["steps"]["max"]), (960, 1120))
        r = self._session("pair")
        self.assertEqual((r["steps"]["min"], r["steps"]["max"]), (0, 2048))
        self.assertEqual(self._session("1024")["steps"]["top"], [[1024, r["pkts"] - 1]])
        SHAPES["back"] = lambda k: (B + 1024 * k - (2048 if k == 30 else 0)) % 2**32   # one stamp a frame behind
        try:
            r = self._session("back")
        finally:
            del SHAPES["back"]
        self.assertEqual((r["steps"]["min"], r["steps"]["max"]), (-1024, 3072))    # plan review M7: signed, not 2**32-1024
        self.assertIn([-1024, 1], r["steps"]["top"])

    def test_d23_is_the_helpers_clock_over_the_session(self):
        want = {"1024": (0, 0, 0, 0, 0, 0), "tick10": (0, 0, -128, 0, 0, 0)}
        for shape, (rebases, zero, rmin, rmax, drops, holes) in want.items():
            with self.subTest(shape=shape):
                d23 = self._session(shape)["d23"]
                self.assertEqual((d23["rebases"], d23["zero"], d23["rmin"], d23["rmax"],
                                  d23["round"]["drops"], d23["round"]["holes"]),
                                 (rebases, zero, rmin, rmax, drops, holes))
                self.assertLess(abs(d23["slope"]), 0.05)               # samples per second
                self.assertGreaterEqual(d23["to512_h"], 24)          # no drift worth a re-base
        self.assertGreater(self._session("tick10")["d23"]["one"], 800)

    def test_d23_equals_a_direct_run_of_the_helpers_clock(self):    # plan review M6 (spec 8): the same stamps, by hand
        from ezviz_source import audio
        for shape in ("tick10", "pair", "90k"):
            with self.subTest(shape=shape):
                c = audio.AudioClock(16000, "arrival")
                c.begin(SHAPES[shape](0))                            # _session's first audio frame follows a picture
                for k in range(1, int(60 / 0.064)):
                    if c.pos(SHAPES[shape](k)) is None:
                        c.begin(SHAPES[shape](k))
                d23 = self._session(shape)["d23"]
                self.assertEqual((d23["rebases"], d23["zero"], d23["one"], d23["rmin"], d23["rmax"]),
                                 (c.rebases, c.zero, c.one, c.rmin, c.rmax))

    def test_drift_caps_the_hours_at_999(self):                      # plan review M7
        self.assertEqual(probe.drift([[(0.0, 0), (100.0, 0.001)]])[1], 999.0)    # 1e-5 samples/s: 14222 h, capped
        self.assertEqual(probe.drift([[(0.0, 0), (100.0, 0)]]), (0.0, 999.0))      # flat
        self.assertEqual(probe.drift([[(0.0, 0), (3600.0, 256)]])[1], 1.0)        # 256 samples an hour from 256: 1 h

    def test_d23_begins_at_the_first_frame_after_a_picture(self):   # spec D25: anchored as the helper anchors
        d = probe.AudioDiag(fixtures.real_ffmpeg())
        d.packet(0.0, rtp_body(112, 1, 0, b"", ext=tlvs(desc43(16000, 1))), reasm_desc={})
        for k in range(3):                                           # before any picture: two steps of 0, not counted
            d.packet(0.01 + k * 0.001, rtp_body(104, k + 2, 5000, rfc3640(b"x" * 60)), reasm_desc={})
        d.video(0.05, rtp_ts=0, idr=True)
        for k in range(10):
            d.packet(0.06 + k * 0.064, rtp_body(104, k + 5, 5000 + 1024 * k, rfc3640(b"x" * 60)), reasm_desc={})
        d23 = d.result()["d23"]
        self.assertEqual((d23["zero"], d23["rebases"], d23["one"]), (0, 0, 0))

    def test_d25_fails_pair_and_90k(self):                           # A6 I1: pair has steps of 0; 90k re-bases
        pair = self._session("pair")["d23"]
        self.assertGreater(pair["zero"], 400)
        self.assertEqual((pair["round"]["drops"] > 400, pair["round"]["holes"] > 400), (True, True))
        self.assertGreater(self._session("90k")["d23"]["rebases"], 100)

    def test_drift_is_a_least_squares_slope_with_the_rounding_alternative(self):   # r1
        # stamps 300 ppm fast: the residual grows 0.3072 samples a frame (4.8 a second), so D23 re-bases once (at +-512)
        # inside 120 s; the slope is pooled over the segments either side of it, and the rounding rule (spec 13) shows
        # the same drift as a 2-frame step instead
        SHAPES["drift"] = lambda k: (B + 160 * math.floor(6.4 * k * 1.0003 + 1e-9)) % 2**32
        try:
            d23 = self._session("drift", seconds=120)["d23"]
        finally:
            del SHAPES["drift"]
        self.assertEqual(d23["rebases"], 1)
        self.assertAlmostEqual(d23["slope"], 4.8, delta=0.3)       # samples per second, least squares
        self.assertLess(d23["to512_h"], 1.0)                         # fails D25's 1-hour rule
        self.assertGreater(d23["resid_med"][1], d23["resid_med"][0])
        self.assertGreaterEqual(d23["round"]["holes"], 1)            # the rounding rule's evidence for the same drift

    def test_start_gives_the_first_frames_lateness_and_the_windows_anchor(self):   # C1, D26
        on = self._session("1024")["start"]
        late = self._session("1024", first_late=0.04 + 0.255)["start"]   # the first frame (captured at 0.04) 255 ms late
        late142 = self._session("1024", first_late=0.04 + 0.142)["start"]   # plan review M6: cam2's GB value too
        self.assertLess(abs(on["first_ms"]), 15)
        self.assertAlmostEqual(late["first_ms"], -255, delta=20)
        self.assertAlmostEqual(late142["first_ms"], -142, delta=20)
        for s in (on, late, late142):
            self.assertLessEqual(s["anchor_ms"], 5)
            self.assertEqual(s["windows"], 1)
        slow = self._session("1024", slow_until=2.0)["start"]          # the window saw only audio 100 ms slow
        self.assertAlmostEqual(slow["anchor_ms"], 100, delta=10)       # D27: the check period's estimate disagrees

    def test_close_is_idempotent_and_ends_the_decoder(self):         # Task 3b M8: AudioDiag.close() itself
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "ffmpeg"
            fake.write_text("#!/bin/sh\ncat > /dev/null\n")
            fake.chmod(0o755)
            d = probe.AudioDiag(str(fake))
            self._feed(d, [(0.1, 0)])
            proc = d.proc
            self.assertTrue(proc)
            self.assertIsNone(proc.poll())
            d.close()
            self.assertIsNotNone(proc.poll())
            d.close()                                                # idempotent
            self.assertEqual(d.result()["pkts"], 1)                  # result() after close() still works


DRIVER = r"""
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("w25_probe_drv", sys.argv[1])
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
made = []
class Faulty(mod.AudioDiag):                         # a real AudioDiag whose decoder is the fake, failing mid-session
    def __init__(self, ffmpeg):
        super().__init__(sys.argv[2])
        made.append(self)
    def packet(self, t, body, reasm_desc):
        if self.proc is None:
            self._start_decoder()                    # the decoder is up ...
            made.append(self.proc)
            return
        raise RuntimeError("mid-session")           # ... then the session raises
def boom(_):
    raise RuntimeError("after the session")         # ... and the code after the session raises too, before result()
mod.AudioDiag, mod.ts_stats = Faulty, boom
try:
    mod.main(sys.argv[3:])
except RuntimeError:
    pass
p = made[1]
print("started=%d exited=%d" % (bool(p), bool(p) and p.poll() is not None), flush=True)
if p and p.poll() is None:
    p.kill()
os._exit(0)
"""


class ProbeRunClosesDecoder(ProbeCase):
    def test_run_closes_the_decoder_when_the_session_raises(self):   # Task 3b I1: the `finally: ad.close()` in _run
        ff = real_ffmpeg()
        self.start_fake(ff, "--real-shape")
        fake = self.tmp / "fake-ffmpeg"
        fake.write_text("#!/bin/sh\ncat > /dev/null\n")
        fake.chmod(0o755)
        drv = self.tmp / "driver.py"
        drv.write_text(DRIVER)
        argv = self.probe_cmd(ff, minutes="0.5")
        i = argv.index(str(PROBE))
        env = _path.child_env()
        for k in ("SNAP", "SNAP_DATA", "SNAP_COMMON"):
            env.pop(k, None)
        p = subprocess.run([*argv[:i], str(drv), str(PROBE), str(fake), "--audio", *argv[i + 1:]], env=env,
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
        self.assertEqual(p.stdout.strip().splitlines()[-1:], ["started=1 exited=1"], p.stdout + p.stderr)


class ProbeCheckout(ProbeCase):
    """Fix wave 1, S4: the probe refuses an ezviz_source that is not its own checkout's, before the gate and any
    contact. No ffmpeg is needed: the refusal comes before the ffmpeg check."""

    def test_foreign_ezviz_source_exits_2_with_no_connect(self):
        plant = self.tmp / "plant"                 # a full, working copy elsewhere: without the guard it would run
        shutil.copytree(_path.PKG / "ezviz_source", plant / "ezviz_source",
                        ignore=shutil.ignore_patterns("__pycache__"))
        srv = socket.socket()
        self.addCleanup(srv.close)
        srv.bind((LOOPBACK, 0))
        srv.listen(8)
        srv.settimeout(0.2)
        connects, stop = [], threading.Event()

        def accept():
            while not stop.is_set():
                try:
                    c, _ = srv.accept()
                except (socket.timeout, OSError):
                    continue
                connects.append(1)
                c.close()
        th = threading.Thread(target=accept, daemon=True)
        th.start()
        f = self.cams / "cam1.conf"
        f.write_text(f"host={LOOPBACK}\nport={srv.getsockname()[1]}\nserial={SERIAL}\nlogin={CODE}\n")
        f.chmod(0o600)
        env = _path.child_env()
        for k in ("SNAP", "SNAP_DATA", "SNAP_COMMON"):
            env.pop(k, None)
        env["PYTHONPATH"] = str(plant)             # ahead of the venv's .pth: the planted package is found first
        cmd = [sys.executable, "-B", str(PROBE), str(self.tmp / "common"), str(self.cams), "cam1", "0.5", "extend",
               "300", "/bin/true"]
        p = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
        stop.set()
        th.join(5)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (2, "", "probe cam1: wrong_checkout\n"))
        self.assertEqual(connects, [])
        self.assertFalse((self.tmp / "common/ezviz/state/cam1.ledger").exists())   # the gate was never called

    def test_helper_child_from_another_install_is_refused(self):       # round 9: the guard is wired into --helper
        srv = socket.socket()
        self.addCleanup(srv.close)
        srv.bind((LOOPBACK, 0))
        srv.listen(8)
        f = self.cams / "cam1.conf"
        f.write_text(f"host={LOOPBACK}\nport={srv.getsockname()[1]}\nserial={SERIAL}\nlogin={CODE}\n")
        f.chmod(0o600)
        env = _path.child_env()                                 # PYTHONPATH = this checkout: the probe's own import
        for k in ("SNAP", "SNAP_DATA", "SNAP_COMMON"):         # passes, but a `-I` child of the base interpreter has no
            env.pop(k, None)                                    # venv .pth, so it cannot import this checkout
        cmd = [sys._base_executable, "-B", str(PROBE), "--helper", str(self.tmp / "common"), str(self.cams), "cam1",
               "0.5", "extend", "300", "/bin/true"]
        p = subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120)
        self.assertEqual((p.returncode, p.stdout, p.stderr), (2, "", "probe cam1: wrong_checkout\n"))
        srv.settimeout(0.2)
        with self.assertRaises(socket.timeout):
            srv.accept()                                        # no connect
        self.assertFalse((self.tmp / "common/ezviz/state/cam1.ledger").exists())


if __name__ == "__main__":
    unittest.main()
