"""The ffmpeg child and the publish point (W-23 T10): scrubbed env, pdeathsig, first-IDR + 5 s publish point (D22)."""
import _path
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

import fakecam
import fixtures
from ezviz_source import aac, audio, mpegts
from ezviz_source import constants as C
from ezviz_source import output
from fixtures import alive
from test_mpegts import audio_pes, packets, pmt_entries


def wait_gone(pid, limit):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if not alive(pid):
            return True
        time.sleep(0.05)
    return not alive(pid)


def wait_listening(port, proc, timeout_s=30.0):
    """True once 127.0.0.1:port is in LISTEN state (polled every 50 ms, from /proc/net/tcp); False at the timeout or as
    soon as `proc` has exited. It does not connect: an ffmpeg `-rtsp_flags listen` accepts ONE connection, and a probe
    connect would use it up (restart_gate.wait_listen, for go2rtc, connects and so cannot be reused here)."""
    want = {"0100007F:%04X" % port, "00000000:%04X" % port}
    end = time.monotonic() + timeout_s
    while proc.poll() is None and time.monotonic() < end:
        with open("/proc/net/tcp") as f:
            for line in f.read().splitlines()[1:]:
                cols = line.split()
                if len(cols) > 3 and cols[1] in want and cols[3] == "0A":
                    return True
        time.sleep(0.05)
    return False


class WaitListening(unittest.TestCase):
    def test_true_for_a_listener_false_for_none_and_for_an_exited_process(self):
        class Proc:
            def __init__(self, rc):
                self.rc = rc

            def poll(self):
                return self.rc
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
            self.assertFalse(wait_listening(port, Proc(None), 0.2))      # bound, not listening
            s.listen(1)
            self.assertTrue(wait_listening(port, Proc(None), 5))
            self.assertFalse(wait_listening(port, Proc(1), 5))           # the process has exited: ends at once
        self.assertFalse(wait_listening(port, Proc(None), 0.2))          # closed again


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class OutputTest(unittest.TestCase):
    def setUp(self):
        self.tmp = str(fixtures.tmpdir(self))
        self.outs = []

    def tearDown(self):
        for o in self.outs:
            o.close(wait=0.2)

    def make(self, ffmpeg=None, **kw):
        o = output.Output(ffmpeg or fixtures.fake_ffmpeg(self.tmp), "rtsp://127.0.0.1:8554/x", **kw)
        self.outs.append(o)
        return o

    def _slow_fake(self, **knobs):                                           # plan rev 2, B1
        ready = Path(self.tmp) / "ff.ready"
        o = self.make(fixtures.fake_ffmpeg(self.tmp, pipe_sz=4096, ready=ready, **knobs), mode="wallclock")
        end = time.monotonic() + 10
        while not ready.exists():                                            # no write before the pipe is 4 KiB
            self.assertIsNone(o._proc.poll(), "the fake ffmpeg exited before ready (F_SETPIPE_SZ failed?)")
            self.assertLess(time.monotonic(), end, "the fake ffmpeg never became ready")
            time.sleep(0.02)
        return o

    def _write_in_thread(self, o, data):
        res = {}

        def run():
            t0 = time.monotonic()
            try:
                o.write_au(data, True)
                res["ok"] = time.monotonic() - t0
            except BaseException as e:            # noqa: BLE001 - the test inspects it
                res["exc"], res["t"] = e, time.monotonic() - t0
        th = threading.Thread(target=run, daemon=True)
        th.start()
        return th, res

    def test_stalled_reader_raises_output_stalled_after_20s(self):          # W-27 D2
        self.assertEqual(C.OUTPUT_STALL_S, 20)
        o = self._slow_fake(stop_read_after_s=0)
        th, res = self._write_in_thread(o, b"\x00\x00\x00\x01\x26" + b"\x5a" * 65536)
        th.join(40)
        self.assertIn("exc", res, "write_au still blocked after 40 s")
        self.assertIsInstance(res["exc"], output.OutputStalled)
        self.assertIsInstance(res["exc"], output.FfmpegExited)
        self.assertGreaterEqual(res["t"], 19.5)
        self.assertLessEqual(res["t"], 23.0)

    def test_slow_reader_is_not_a_stall(self):                                # W-27 D2: progress restarts the clock
        o = self._slow_fake(read_chunk=4096, read_every_s=2)
        th, res = self._write_in_thread(o, b"\x00\x00\x00\x01\x26" + b"\x5a" * (64 * 1024))   # ~32 s at 2 KiB/s
        th.join(60)
        self.assertNotIn("exc", res, res.get("exc"))
        self.assertIn("ok", res, "write_au still blocked after 60 s")
        self.assertGreater(res["ok"], 25.0)

    def test_reader_exit_during_wait_is_ffmpeg_exited_not_stall(self):       # Review Focus 2
        o = self._slow_fake(stop_read_after_s=0, exit_after_s=3)
        th, res = self._write_in_thread(o, b"\x00\x00\x00\x01\x26" + b"\x5a" * 65536)
        th.join(15)
        self.assertIn("exc", res)
        self.assertIs(type(res["exc"]), output.FfmpegExited)
        self.assertLess(res["t"], 8.0)

    def test_argv_wallclock(self):
        self.assertEqual(output.child_argv("/f", "rtsp://127.0.0.1:8554/x", "wallclock"),
                         ["/f", "-hide_banner", "-loglevel", "error", "-use_wallclock_as_timestamps", "1",
                          "-f", "hevc", "-i", "pipe:0", "-c", "copy", "-an", "-f", "rtsp",
                          "-rtsp_transport", "tcp", "rtsp://127.0.0.1:8554/x"])

    def test_argv_rtp(self):                                           # W-23 T21; rev 4: spec D16-D18, switch off
        self.assertEqual(output.child_argv("/f", "rtsp://127.0.0.1:8554/x", "rtp"),
                         ["/f", "-hide_banner", "-loglevel", "error", "-analyzeduration", "500000", "-f", "mpegts",
                          "-i", "pipe:0", "-progress", "pipe:1", "-nostats", "-c", "copy", "-an", "-muxdelay", "0",
                          "-f", "rtsp", "-rtsp_transport", "tcp", "rtsp://127.0.0.1:8554/x"])   # W-34 D5: -progress
        with self.assertRaises(ValueError):
            output.child_argv("/f", "rtsp://127.0.0.1:8554/x", "pts")

    def capture(self, o):
        got, real = [], o._proc.stdin

        class Keep:
            def write(self, b):
                got.append(bytes(b))
                return len(b)

            def close(self):
                real.close()

        o._proc.stdin = Keep()
        return got

    def test_rtp_mode_writes_mpegts_stamped_with_the_ts(self):
        from test_mpegts import AUD, pes_list
        o = self.make(mode="rtp")
        got = self.capture(o)
        o.write_au(b"\x00\x00\x00\x01\x02\x01", False, 1)                 # before the first IDR: nothing at all
        idr, trail = b"\x00\x00\x00\x01\x26\x01\x80abc", b"\x00\x00\x00\x01\x02\x01\x80de"
        base = (1 << 32) - 3600                                             # the second picture wraps the 32-bit ts
        o.write_au(idr, True, base)
        o.write_au(trail, False, (base + 3600) % (1 << 32))
        o.write_au(trail, False, (base + 7200) % (1 << 32))
        pes = pes_list(b"".join(got))
        self.assertEqual([e["pts"] for e in pes], [base, base + 3600, base + 7200])
        self.assertEqual([e["es"] for e in pes], [AUD + idr, AUD + trail, AUD + trail])

    def test_rtp_mode_needs_the_ts(self):
        o = self.make(mode="rtp")
        got = self.capture(o)
        with self.assertRaises(ValueError):
            o.write_au(b"\x00\x00\x00\x01\x26\x01\x80", True)
        self.assertEqual(got, [])

    def test_rtp_mode_publish_point_is_unchanged(self):
        clock = Clock()
        o = self.make(now=clock, mode="rtp")
        o.write_au(b"\x00\x00\x00\x01\x02\x01\x80", False, 0)
        clock.t += 6.0
        self.assertFalse(o.published_due())
        o.write_au(b"\x00\x00\x00\x01\x26\x01\x80", True, 3600)
        clock.t += 4.9
        self.assertFalse(o.published_due())
        clock.t += 0.1
        self.assertTrue(o.published_due())

    def test_env_is_path_and_ld_library_path_only(self):
        with unittest.mock.patch.dict(os.environ, {"EZVIZ_CHILD_LD_LIBRARY_PATH": "/l", "CANARY_VAR": "x"}):
            self.assertEqual(output.child_env(), {"PATH": "/usr/bin:/bin", "LD_LIBRARY_PATH": "/l"})
            dump = Path(self.tmp) / "dump.json"
            o = self.make(fixtures.fake_ffmpeg(self.tmp, dump=dump))
            for _ in range(100):
                if dump.exists() and dump.stat().st_size:
                    break
                time.sleep(0.05)
        got = json.loads(dump.read_text())["env"]
        self.assertNotIn("CANARY_VAR", got)
        self.assertNotIn("EZVIZ_CHILD_LD_LIBRARY_PATH", got)
        self.assertEqual(got["LD_LIBRARY_PATH"], "/l")

    def test_child_gets_pdeathsig(self):
        ff = fixtures.fake_ffmpeg(self.tmp, linger=1)  # survives stdin EOF: only pdeathsig can end it
        code = ("import _path, sys, time\nfrom ezviz_source import output\n"
                "o = output.Output(sys.argv[1], 'rtsp://127.0.0.1:8554/x')\n"
                "print(o.pid, flush=True)\ntime.sleep(60)\n")
        p = subprocess.Popen([sys.executable, "-c", code, ff], stdout=subprocess.PIPE, text=True,
                             env=_path.child_env(), cwd=str(Path(__file__).resolve().parent))
        pid = int(p.stdout.readline())
        p.stdout.close()
        self.assertTrue(alive(pid))
        p.kill()
        p.wait()
        self.assertTrue(wait_gone(pid, 2.0), "orphan ffmpeg outlived the helper")

    def test_no_publish_before_idr(self):
        clock = Clock()
        o = self.make(now=clock, mode="wallclock")
        for _ in range(10):
            o.write_au(b"\x00\x00\x00\x01\x02", False)
        clock.t += 6.0
        self.assertFalse(o.published_due())

    def test_publish_after_5s_alive(self):
        clock = Clock()
        o = self.make(now=clock, mode="wallclock")
        o.write_au(b"\x00\x00\x00\x01\x26", True)
        clock.t += 4.9
        self.assertFalse(o.published_due())
        clock.t += 0.1
        self.assertTrue(o.published_due())
        clock.t += 10
        self.assertFalse(o.published_due())

    def test_short_writes_are_completed(self):
        o = self.make(mode="wallclock")
        got = []
        real = o._proc.stdin

        class Half:
            def write(self, b):
                n = max(1, len(b) // 2)
                got.append(bytes(b[:n]))
                return n

            def close(self):
                real.close()

        o._proc.stdin = Half()
        o.write_au(b"\x00\x00\x00\x01\x26abcdefgh", True)
        self.assertEqual(b"".join(got), b"\x00\x00\x00\x01\x26abcdefgh")
        self.assertGreater(len(got), 2)

    def test_exited_child_raises(self):
        o = self.make(fixtures.fake_ffmpeg(self.tmp, exit_after_s=0.5), mode="wallclock")
        o._proc.wait(30)                       # N4: wait for the exit itself; a fixed 1 s sleep flaked under load
        with self.assertRaises(output.FfmpegExited):
            o.write_au(b"\x00\x00\x00\x01\x26", True)

    def test_close_wait_is_bounded(self):
        """R2-N3: close(wait=) bounds the SIGTERM wait, then SIGKILLs and reaps."""
        o = self.make(fixtures.fake_ffmpeg(self.tmp, ignore_term=1))
        time.sleep(0.5)
        t0 = time.monotonic()
        o.close(wait=0.3)
        self.assertLess(time.monotonic() - t0, 1.0)
        self.assertFalse(alive(o.pid))
        o.close(wait=0.3)  # idempotent


IDR, TRAIL = b"\x00\x00\x00\x01\x26\x01\x80abc", b"\x00\x00\x00\x01\x02\x01\x80de"
URL = "rtsp://127.0.0.1:8554/x"
SWITCH_ON = ["/f", "-hide_banner", "-loglevel", "error", "-analyzeduration", "500000", "-f", "mpegts", "-i", "pipe:0",
             "-progress", "pipe:1", "-nostats", "-map", "0:v", "-map", "0:a?", "-c:v", "copy", "-c:a", "aac", "-b:a", "32000", "-ar", "16000", "-ac",
             "1", "-max_interleave_delta", "500000", "-muxdelay", "0", "-f", "rtsp", "-rtsp_transport", "tcp", URL]


def track():
    """A track whose D26 window closes at the first real frame and whose clock stands still (rev 9): the anchor is then
    the latest picture's PTS exactly, so a frame at the fill's PTS is dropped (`start`) and the next one is written."""
    return audio.AudioTrack(16000, 1, "arrival", 1.0, now=lambda: 100.0, anchor_s=0.0)


class AudioOutput(unittest.TestCase):
    setUp, tearDown, make, capture = OutputTest.setUp, OutputTest.tearDown, OutputTest.make, OutputTest.capture

    def test_argv_rtp_audio(self):                                          # spec 5.4, D7, D13'
        self.assertEqual(output.child_argv("/f", URL, "rtp", audio=True), SWITCH_ON)

    def test_k2_is_one_line(self):                                          # spec D16: dropping K2 is ANALYZE = []
        self.assertEqual(output.ANALYZE, ["-analyzeduration", "500000"])
        for on in (False, True):
            argv = output.child_argv("/f", URL, "rtp", audio=on)
            i = argv.index("mpegts") - 1                                     # the "-f" of the input
            self.assertEqual(argv[i - len(output.ANALYZE):i], output.ANALYZE)   # rev 5, review I5: holds for []

    def test_muxdelay_zero_right_before_the_rtsp_output(self):             # spec D17, D18: both switch states
        for on in (False, True):
            self.assertEqual(output.child_argv("/f", URL, "rtp", audio=on)[-7:-5], ["-muxdelay", "0"])

    def test_argv_never_spells_interleave_in_seconds(self):                 # spec I1, findings R5
        self.assertNotIn("0.5s", output.child_argv("/f", URL, "rtp", audio=True))

    def test_audio_needs_rtp_mode(self):
        with self.assertRaises(ValueError):
            output.child_argv("/f", URL, "wallclock", audio=True)

    def test_switch_off_is_todays_stream(self):                             # spec 5.4, S3(e)
        o = self.make(mode="rtp")
        got = self.capture(o)
        o.audio_meta((16000, 1))
        o.write_au(IDR, True, 0)
        o.write_audio(b"\x01" * 9, 0)
        ts = b"".join(got)
        self.assertIn(mpegts.PMT, ts)
        self.assertEqual(audio_pes(ts)[0], [])
        self.assertEqual(o.audio_status, "off")

    def test_audio_written_after_first_idr_only(self):
        o = self.make(mode="rtp", audio=track())
        got = self.capture(o)
        o.audio_meta((16000, 1))
        o.write_audio(b"\x01" * 9, 0)                                        # before the first IDR: nothing
        self.assertEqual(got, [])
        o.write_au(IDR, True, 90000)
        ts = b"".join(got)
        self.assertEqual(pmt_entries(ts)[0], [(0x24, 0x0100), (0x0F, 0x0101)])
        self.assertEqual([e["pts"] for e in audio_pes(ts)[0]], [90000])      # silence from the IDR's PTS (A3 I4)
        o.write_audio(b"\x01" * 9, 16000)                                    # at the fill's PTS: dropped (D26)
        o.write_audio(b"\x01" * 9, 17024)
        self.assertEqual([e["pts"] for e in audio_pes(b"".join(got))[0]], [90000, 95760])   # never over the fill
        self.assertEqual(o.audio_status, "on")

    def test_silence_follows_each_au(self):                                  # no 0x43: audio=silent, same track
        o = self.make(mode="rtp", audio=track())
        got = self.capture(o)
        o.write_au(IDR, True, 0)
        for k in range(1, 26):
            o.write_au(TRAIL, False, k * 3600)
        self.assertEqual([e["pts"] for e in audio_pes(b"".join(got))[0]], [k * 5760 for k in range(16)])
        self.assertEqual(o.audio_status, "silent")

    def test_late_0x43_after_the_first_idr_turns_audio_on(self):             # R6 M1
        o = self.make(mode="rtp", audio=track())
        got = self.capture(o)
        o.write_au(IDR, True, 0)                                             # no 0x43 yet: silent
        self.assertEqual(o.audio_status, "silent")
        o.audio_meta((16000, 1))
        o.write_audio(b"\x01" * 9, 16000)                                    # dropped at the fill's PTS (D26)
        o.write_audio(b"\x01" * 9, 17024)
        self.assertEqual(o.audio_status, "on")
        pes = audio_pes(b"".join(got))[0]
        self.assertEqual([e["es"] for e in pes][1:], [aac.adts_header(9, 16000, 1) + b"\x01" * 9])   # one real PES

    def test_a_video_rtp_jump_reaches_the_track_as_rebased(self):           # R6 M2
        seen = []

        class Spy(audio.AudioTrack):
            def on_video(self, pts, rtp_ts, rebased):
                seen.append(rebased)
                return super().on_video(pts, rtp_ts, rebased)
        o = self.make(mode="rtp", audio=Spy(16000, 1, "arrival", 1.0))
        o.write_au(IDR, True, 0)
        o.write_au(TRAIL, False, 3600)
        o.write_au(TRAIL, False, 0x40000000)
        self.assertEqual(seen, [False, False, True])

    def test_video_bytes_precede_the_silence_they_trigger(self):            # R6 M3
        o = self.make(mode="rtp", audio=track())
        got = self.capture(o)
        o.write_au(IDR, True, 0)
        o.write_au(TRAIL, False, 5760)                                       # one silent frame is due at this PTS
        self.assertEqual([next(packets(c))["pid"] for c in got[-2:]], [mpegts.VIDEO_PID, mpegts.AUDIO_PID])

    def test_audio_write_stall_raises_output_stalled(self):                  # Review Focus 5
        ready = Path(self.tmp) / "ff.ready"
        o = self.make(fixtures.fake_ffmpeg(self.tmp, pipe_sz=4096, ready=ready, stop_read_after_s=0), mode="rtp",
                      audio=track())
        end = time.monotonic() + 10
        while not ready.exists():
            self.assertLess(time.monotonic(), end, "the fake ffmpeg never became ready")
            time.sleep(0.02)
        o.audio_meta((16000, 1))
        o.write_au(IDR, True, 0)
        res = {}

        def run():
            t0 = time.monotonic()
            try:
                o.write_audio(bytes(8000), 1024)                              # dropped at the fill's PTS (D26)
                o.write_audio(bytes(8000), 2048)                              # one ~8.4 KB PES into a 4 KiB pipe
                res["ok"] = time.monotonic() - t0
            except BaseException as e:            # noqa: BLE001 - the test inspects it
                res["exc"], res["t"] = e, time.monotonic() - t0
        th = threading.Thread(target=run, daemon=True)
        th.start()
        th.join(40)
        self.assertIsInstance(res.get("exc"), output.OutputStalled, res)
        self.assertGreaterEqual(res["t"], 19.5)
        self.assertLessEqual(res["t"], 23.0)

    def test_switch_on_argv_runs_on_real_ffmpeg(self):
        """The exact switch-on argv pushes to an ffmpeg RTSP listener (A3 m11: CI has no go2rtc; Task 11 S1 runs the
        argv through go2rtc 1.9.14, with the 0.5s mutant). Laptop: the snap's n8.1.1; CI: apt 8.0.1 (m8)."""
        ff, fp, tmp = fixtures.real_ffmpeg(), fixtures.real_ffprobe(), Path(self.tmp)
        clip = fixtures.make_es(ff, tmp / "clip.hevc", 4)
        aus = fakecam.access_units(fakecam.split_nals(clip.read_bytes()))
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        url = "rtsp://127.0.0.1:%d/x" % port
        rx = subprocess.Popen([ff, "-hide_banner", "-loglevel", "error", "-rtsp_flags", "listen", "-listen_timeout",
                               "30", "-i", url, "-c", "copy", "-f", "mpegts", "-y", str(tmp / "got.ts")],
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        self.addCleanup(lambda: rx.poll() is None and rx.kill())
        self.addCleanup(rx.stderr.close)
        self.assertTrue(wait_listening(port, rx), "the ffmpeg RTSP listener never listened on port %d (rc %s)" % (
            port, rx.poll()))
        o = output.Output(ff, url, mode="rtp", audio=track())
        self.outs.append(o)
        o.audio_meta((16000, 1))
        for k, a in enumerate(aus):
            o.write_au(b"".join(b"\x00\x00\x00\x01" + n for n in a), any((n[0] >> 1) & 0x3F in (19, 20) for n in a),
                       90000 + k * 3600)
            time.sleep(0.04)
        o._proc.stdin.close()                                                 # EOF: ffmpeg flushes and exits by itself
        self.assertEqual(o._proc.wait(20), 0)
        rx.wait(20)
        p = subprocess.run([fp, "-v", "error", "-show_entries", "stream=codec_name,sample_rate,channels", "-of",
                            "csv=p=0", str(tmp / "got.ts")], capture_output=True, text=True, timeout=60)
        self.assertEqual(sorted(set(p.stdout.split())), ["aac,16000,1", "hevc"], rx.stderr.read())


if __name__ == "__main__":
    unittest.main()
