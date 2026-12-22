"""The loopback fake camera (W-23 T8), driven by the real pyEzvizApi 2.0.0 client and its built-in plan."""
import _path
import contextlib
import io
import json
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import fakecam
import fixtures
from ezviz_source.annexb import Reassembler
from pyezvizapi.exceptions import PyEzvizError
from pyezvizapi.streaming.media import rtp as lib
from pyezvizapi.streaming.local.hcnetsdk.protocol_types.endpoints import HcNetSdkLanEndpoint
from pyezvizapi.streaming.local.session import (
    hcnetsdk_command_port_native_lan_live_view_plan,
    open_hcnetsdk_command_port_generated_multi_socket_stream,
)

CODE, WRONG = "QZFAKECODEA", "QZFAKEWRONG"
FAKECAM = Path(__file__).resolve().parent / "fakecam.py"


def wait_for(pred, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.02)
    return pred()


def open_stream(port: int, password: str = CODE):
    ep = HcNetSdkLanEndpoint(serial="TESTCAM-0001", host="127.0.0.1", command_port=port)
    return open_hcnetsdk_command_port_generated_multi_socket_stream(
        ep, hcnetsdk_command_port_native_lan_live_view_plan(), password=password, username="admin", timeout=5.0)


class FakeCamTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.es = self.tmp / "clip.h265"
        self.es.write_bytes(fixtures.SYNTH_ES)

    def server(self, **kw) -> "fakecam.Server":
        s = fakecam.Server(code=CODE, es=self.es, port=0, **kw)
        self.addCleanup(s.close)
        return s

    def test_login_ok_counts_one_and_11_connects(self):
        s = self.server()
        with open_stream(s.port) as st:
            got = list(st.iter_packets(max_packets=10))
        self.assertEqual(len(got), 10)
        self.assertEqual(s.stats["logins_ok"], 1)
        self.assertEqual(s.stats["connects"], 11)
        self.assertEqual(s.stats["logins_rejected"], 0)
        self.assertEqual(s.stats["media_sessions"], 1)

    def test_reject_raises_login_failed(self):
        # Through the CLI, as Tasks 11/15 run it: -I proves it needs nothing beyond stdlib + pycryptodome.
        stats, portf = self.tmp / "stats.json", self.tmp / "port"
        p = subprocess.Popen([_path.isolated_python(), "-I", str(FAKECAM), "--port", "0", "--code", CODE, "--stats", str(stats),
                              "--es", str(self.es), "--reject", "--port-file", str(portf)],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: p.poll() is None and p.kill())
        self.assertTrue(wait_for(lambda: portf.exists() and portf.read_text().strip().isdigit(), 5.0))
        with self.assertRaisesRegex(PyEzvizError, "HCNetSDK command-port login failed"):
            with open_stream(int(portf.read_text())) as st:
                list(st.iter_packets(max_packets=1))
        s = json.loads(stats.read_text())
        self.assertEqual(sorted(s), sorted(["connects", "logins_ok", "logins_rejected", "keepalives",
                                            "media_sessions", "attempt_on_disk_at_accept", "no_video_at",
                                            "logouts"]))                                  # W-34 D8
        self.assertEqual((s["logins_rejected"], s["connects"], s["logins_ok"]), (1, 1, 0))
        p.send_signal(signal.SIGTERM)
        out, err = p.communicate(timeout=5)
        self.assertEqual(p.returncode, 0, err)

    def test_slow_steps_delay_each_bare_reply(self):                     # W-34 D14: --slow-steps-s
        s = self.server(slow_steps_s=0.3)
        t0 = time.monotonic()
        with open_stream(s.port) as st:
            list(st.iter_packets(max_packets=1))
        took = time.monotonic() - t0
        self.assertGreaterEqual(took, 8 * 0.3)                           # control-0..5, 111050, play-login
        self.assertLess(took, 8 * 0.3 + 2.0)

    def test_logout_cli_flags(self):                                      # W-34 D14: the shell scenarios' knobs
        a = fakecam.parse_args(["--code", CODE, "--es", "x", "--logout-silent", "--slow-steps-s", "8"])
        self.assertEqual((a.logout_mode, a.slow_steps_s), ("silent", 8.0))
        self.assertEqual(fakecam.parse_args(["--code", CODE, "--es", "x"]).logout_mode, "ack")
        for flag, mode in (("--logout-nak", "nak"), ("--logout-close", "close")):
            self.assertEqual(fakecam.parse_args(["--code", CODE, "--es", "x", flag]).logout_mode, mode)

    def test_w38_argument_refusals(self):                                 # parse only: no server starts
        base = ["--code", CODE, "--es", "x"]
        for argv, why in ((["--cra"], "--cra needs --gop-s"),
                          (["--gop-s", "2", "--real-shape"], "--gop-s does not go with --real-shape"),
                          (["--skip-pkt", "mid:2", "--real-shape"], "--skip-pkt cannot be used with --real-shape"),
                          (["--skip-pkt", "mid:1"], "--skip-pkt WHERE:N needs N >= 2")):
            with self.subTest(argv=argv):
                err = io.StringIO()
                with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as e:
                    fakecam.parse_args(base + argv)
                self.assertEqual(e.exception.code, 2)
                self.assertIn("error: " + why, err.getvalue())
        a = fakecam.parse_args(base + ["--gop-s", "2", "--cra", "--skip-pkt", "mid:2"])
        self.assertEqual((a.gop_s, a.cra, a.skip_pkt), (2.0, True, ("mid", 2)))

    def test_wrong_code_is_rejected(self):
        s = self.server()
        with self.assertRaisesRegex(PyEzvizError, "HCNetSDK command-port login failed"):
            with open_stream(s.port, WRONG) as st:
                list(st.iter_packets(max_packets=1))
        self.assertEqual((s.stats["logins_rejected"], s.stats["logins_ok"], s.stats["connects"]), (1, 0, 1))

    def test_media_packets_reassemble(self):
        s = self.server()
        r, types = Reassembler(), set()
        with open_stream(s.port) as st:
            for pkt in st.iter_packets(max_packets=50):
                for nal in r.push(pkt.body):
                    types.add((nal[4] >> 1) & 0x3F)
        self.assertTrue({32, 33, 34, 19, 1} <= types, types)

    def test_keepalives_counted(self):
        s = self.server()
        with open_stream(s.port) as st:
            n = sum(1 for _ in st.iter_packets(duration_seconds=13.0))   # keepalives at ~5 s and ~10 s; margin for CI
        self.assertGreater(n, 200)                    # 25 fps for 11 s, paced
        self.assertTrue(wait_for(lambda: s.stats["keepalives"] >= 2), s.stats)

    def test_ledger_at_accept_records_attempt_presence(self):
        ledger = self.tmp / "cam1.ledger"
        ledger.write_text('{"t":1,"ev":"attempt","dur":null}\n{"t":2,"ev":"login_o')
        partial = self.tmp / "partial.ledger"
        partial.write_text('{"t":1,"ev":"attempt","dur":null}')     # no newline: not a complete line
        for path, want in ((ledger, [True]), (self.tmp / "missing.ledger", [False]), (partial, [False])):
            s = self.server(ledger_at_accept=path)
            with socket.create_connection(("127.0.0.1", s.port), timeout=2):
                self.assertTrue(wait_for(lambda: s.stats["connects"] == 1), s.stats)
            self.assertEqual(s.stats["attempt_on_disk_at_accept"], want, path.name)
            s.close()


class FakeCamAudio(unittest.TestCase):
    setUp, server = FakeCamTests.setUp, FakeCamTests.server               # not a subclass: no test runs twice

    def bodies(self, seconds, **kw):
        s = self.server(real_shape=True, audio=self.tone_file(), **kw)
        out, end = [], time.monotonic() + seconds
        with open_stream(s.port) as st:
            for pkt in st.iter_packets(max_packets=100000):
                out.append(lib.parse_rtp_packet(pkt.body[4:], idmx=True))
                if time.monotonic() >= end:
                    break
        return s, out

    def tone_file(self):
        ff = fixtures.real_ffmpeg()
        f = self.tmp / "tone.aac"
        subprocess.run([ff, "-v", "error", "-f", "lavfi", "-i", "sine=f=440:r=16000:d=10", "-c:a", "aac", "-b:a", "32k",
                        "-ac", "1", "-f", "adts", "-y", str(f)], check=True, timeout=60)
        return f

    def aac(self, pkts):
        return lib.decrypt_idmx_aac_packets(pkts, b"", decrypt_audio=False, allow_timestamp_jitter=True,
                                            require_contiguous=False)

    def test_audio_is_rfc3640_with_a_ten_byte_0x43(self):
        _, pkts = self.bodies(5)
        a = self.aac(pkts)
        self.assertEqual((a.sample_rate, a.channels), (16000, 1))
        self.assertAlmostEqual(a.frame_count, 5 * 16000 / 1024, delta=4)
        self.assertEqual(lib.idmx_aac_descriptor(pkts), (16000, 1))

    def test_no_desc43_gives_no_stream(self):
        _, pkts = self.bodies(3, no_desc43=True)
        self.assertIsNone(lib.idmx_aac_descriptor(pkts))
        self.assertIsNone(self.aac(pkts))

    def test_audio_gap_leaves_a_hole(self):
        _, pkts = self.bodies(5, audio_gaps=[(2.0, 1.0)])
        ts = [p.timestamp for p in pkts if p.payload_type == 104]
        self.assertIn(max((b - a) & 0xFFFFFFFF for a, b in zip(ts, ts[1:])) // 1024, (15, 16, 17))   # 1 s = 15.6 frames

    def test_bad_aac_every_tenth(self):
        _, pkts = self.bodies(5, bad_aac_every=10)
        aud = [p for p in pkts if p.payload_type == 104]
        bad = sum(1 for p in aud if lib._idmx_aac_access_unit(p.payload) is None)
        self.assertAlmostEqual(bad, len(aud) / 10, delta=1)

    def test_no_video_keeps_valid_aac(self):                                # A3 I3
        s, pkts = self.bodies(6, no_video_after_s=2)
        late = [p for p in pkts if p.payload_type == 104][-20:]
        self.assertTrue(all(lib._idmx_aac_access_unit(p.payload) is not None for p in late))
        self.assertGreater(s.stats["audio_after_no_video"], 40)

    def test_desc43_change_names_8000(self):
        _, pkts = self.bodies(5, desc43_change_at=2.0)
        # only the second PT-112 packet of a keyframe's pair carries the 0x43; the read can stop between the two
        rates = [r for r in (lib.idmx_aac_descriptor([p]) for p in pkts if p.payload_type == 112) if r is not None]
        self.assertIn((16000, 1), rates)
        self.assertEqual(rates[-1], (8000, 1))

    def timed(self, seconds, **kw):                                         # W-25 rev 9: (arrival, packet)
        s = self.server(real_shape=True, audio=self.tone_file(), **kw)
        out, end = [], time.monotonic() + seconds
        with open_stream(s.port) as st:
            t0 = time.monotonic()
            for pkt in st.iter_packets(max_packets=100000):
                out.append((time.monotonic() - t0, lib.parse_rtp_packet(pkt.body[4:], idmx=True)))
                if time.monotonic() >= end:
                    break
        return out

    def test_audio_steps_tick10_is_cam2s_stand_in(self):                   # spec S2 (rev 9), findings GB2 a
        _, pkts = self.bodies(3, audio_steps="tick10")
        ts = [p.timestamp for p in pkts if p.payload_type == 104]
        steps = [(b - a) & 0xFFFFFFFF for a, b in zip(ts, ts[1:])]
        self.assertEqual(set(steps), {960, 1120})
        self.assertEqual(ts[0], fakecam.AUDIO_TS_BASE)
        self.assertEqual(ts[5] - ts[0], 5 * 1024)                          # the 10-ms tick holds the frame count

    def test_audio_first_late_holds_the_first_frames_then_sends_them_in_order(self):   # spec S2: 255 ms, 142 ms
        got = self.timed(2, audio_first_late=0.255)
        aud = [(t, p.timestamp) for t, p in got if p.payload_type == 104]
        self.assertGreaterEqual(aud[0][0], 0.24)
        self.assertEqual([ts for _, ts in aud], sorted(ts for _, ts in aud))
        burst = [t for t, ts in aud if (ts - fakecam.AUDIO_TS_BASE) // 1024 < 4]   # due at 0, 64, 128, 192 ms
        self.assertEqual(len(burst), 4)
        self.assertLess(burst[-1] - burst[0], 0.03)                        # held, then sent together
        pic0 = [t for t, p in got if p.payload_type == 96][0]             # pictures are not held: the first comes
        self.assertGreater(aud[0][0] - pic0, 0.15)                         # well before the audio (hold 0.255 s)

    def test_hold_stops_everything_then_sends_it_in_order(self):            # spec S2: cam2 with the 0.5-s hold
        got = self.timed(3, holds=[(1.0, 0.5)])
        gaps = [(b[0] - a[0], a[0]) for a, b in zip(got, got[1:])]
        g, at = max(gaps)
        self.assertGreater(g, 0.4)
        self.assertAlmostEqual(at - got[0][0], 1.0, delta=0.1)              # from the first packet: the camera's start
        aud = [p.timestamp for _, p in got if p.payload_type == 104]
        self.assertEqual(aud, sorted(aud))

    def test_rev9_options_reach_the_server(self):                          # the CLI, as serve-ezviz-audio's S2 uses it
        from unittest import mock
        got = {}
        with mock.patch.object(fakecam, "Server", side_effect=lambda *a, **kw: got.update(kw) or (_ for _ in ()).throw(
                SystemExit(9))):
            with self.assertRaises(SystemExit):
                fakecam.main(["--code", "x", "--es", "f", "--real-shape", "--audio", "a", "--audio-steps", "tick10",
                              "--audio-first-late", "0.142", "--hold", "10.045:0.5", "--hold", "30:1"])
        self.assertEqual((got["audio_steps"], got["audio_first_late"], got["holds"]),
                         ("tick10", 0.142, [(10.045, 0.5), (30.0, 1.0)]))

    def test_audio_shared_uses_the_video_epoch(self):
        _, pkts = self.bodies(3, audio_shared=True)
        v = [p for p in pkts if p.payload_type == 96][0].timestamp
        a = [p for p in pkts if p.payload_type == 104][0].timestamp
        self.assertEqual(v, 0)
        self.assertEqual(a, 0)
        # m3: a later pair, sent at about the same instant (the last audio packet and the video packet sent just
        # before it, at most one picture earlier): the audio RTP clock is the video's, rescaled to 16 kHz
        last = max(i for i, p in enumerate(pkts) if p.payload_type == 104)
        a = pkts[last].timestamp
        v = [p for p in pkts[:last] if p.payload_type == 96][-1].timestamp
        self.assertGreater(a, 16000)                                       # a later pair: past the first second
        self.assertLessEqual(abs(a - round(v * 16000 / 90000)), 1024, (a, v))
        _, pkts = self.bodies(3)
        self.assertGreater([p for p in pkts if p.payload_type == 104][0].timestamp, 1 << 20)

    def test_without_audio_the_old_shape_stays(self):                      # controller ruling R1
        s = self.server(real_shape=True)
        with open_stream(s.port) as st:
            pkts = [lib.parse_rtp_packet(p.body[4:], idmx=True) for p in st.iter_packets(max_packets=60)]
        self.assertEqual(fakecam.REAL_DESC_B, bytes([0x42, 14]) + bytes(14) + bytes([0x43, 6]) + bytes(6))
        self.assertIn(b"\xd5" * 160, [p.payload for p in pkts if p.payload_type == 104])
        self.assertNotIn("audio_bodies", s.stats)

    def test_desc43_sessions_per_media_session(self):                    # Task 11: --desc43-sessions 0,1
        s = self.server(real_shape=True, audio=self.tone_file(), desc43_sessions=[0, 1])
        got = []
        for _ in range(3):                                                  # past the list: its last value
            with open_stream(s.port) as st:
                pkts = [lib.parse_rtp_packet(p.body[4:], idmx=True) for p in st.iter_packets(max_packets=120)]
            got.append(lib.idmx_aac_descriptor(pkts))
        self.assertEqual(got, [None, (16000, 1), (16000, 1)])
        self.assertEqual(s.stats["media_sessions"], 3)

    def test_desc43_sessions_cli(self):
        self.assertEqual(fakecam.desc43_sessions("1,0,1,1,1"), [1, 0, 1, 1, 1])
        for bad in ("", "1,2", "on,off", "1,,0"):
            with self.assertRaises(Exception, msg=bad):
                fakecam.desc43_sessions(bad)

    def test_audio_without_real_shape_is_a_usage_error(self):           # m7: not silently ignored
        err = io.StringIO()
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stderr(err), \
                mock.patch.object(fakecam, "Server", side_effect=AssertionError("Server reached: no usage error")):
            fakecam.main(["--code", CODE, "--es", str(self.es), "--audio", str(self.es)])
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("--audio needs --real-shape", err.getvalue())

    def test_make_av_click_tone_has_no_priming_and_loops_with_the_clip(self):   # Task 11, S2
        ff = fixtures.real_ffmpeg()
        _, tone = fixtures.make_av_click(ff, self.tmp, 4.0, seconds=8)
        self.assertEqual(len(fakecam.adts_aus(tone.read_bytes())), 125)    # 8 s x 16000 / 1024: the clip's loop
        meta = self.tmp / "a.txt"
        subprocess.run([ff, "-v", "error", "-i", str(tone), "-af", "asetnsamples=n=160,astats=metadata=1:reset=1,"
                        "ametadata=print:key=lavfi.astats.Overall.Peak_level:file=%s" % meta, "-f", "null", "-"],
                       check=True, capture_output=True, timeout=120)
        t, click = None, None
        for ln in meta.read_text().splitlines():                           # the first 10-ms block over -6 dB
            if ln.startswith("frame:"):
                t = float(ln.split("pts_time:")[1])
            elif ln.startswith("lavfi.astats.Overall.Peak_level=") and float(ln.split("=")[1]) > -6:
                click = t
                break
        self.assertAlmostEqual(click, 4.0, delta=0.011)                    # not 4.064: the priming is gone

    def test_make_av_click_files_exist_and_decode(self):
        ff = fixtures.real_ffmpeg()
        fixtures.make_av_click(ff, self.tmp, 1.0)
        for name, kind in (("clip.hevc", "hevc"), ("tone.aac", "aac")):
            f = self.tmp / name
            self.assertGreater(f.stat().st_size, 1000, name)
            r = subprocess.run([ff, "-v", "error", "-i", str(f), "-f", "null", "-"], capture_output=True, timeout=120)
            self.assertEqual((r.returncode, r.stderr), (0, b""), name)


if __name__ == "__main__":
    unittest.main()
