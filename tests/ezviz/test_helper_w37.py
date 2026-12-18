"""W-37: the out_idle watchdog (spec §5.1, D1-D3) and the end cause on the ledger (§5.2, D5, D11-D13)."""
import _path  # noqa: F401
import errno
import subprocess
import time
import unittest
from unittest import mock

import fixtures
from ezviz_source import camera, main, output
from ezviz_source import constants as C
from fixtures import Helper, HelperCase
from pyezvizapi.exceptions import DeviceException, PyEzvizError

URL = "rtsp://127.0.0.1:8554/cam1"
IDR = b"\x00\x00\x00\x01\x26\x01\x80abc"           # NAL type 19 (IDR_W_RADL)
P_SLICE = b"\x00\x00\x00\x01\x02\x01\xd0abc"        # NAL type 1


class OutputLastWrite(unittest.TestCase):
    """D2: every byte ffmpeg's stdin accepts counts, video or audio."""

    def setUp(self):
        self.clock = [0.0]
        self.out = output.Output(fixtures.fake_ffmpeg(str(fixtures.tmpdir(self))), URL, mode="rtp",
                                 now=lambda: self.clock[0])
        self.addCleanup(self.out.close, 0.2)

    def test_none_until_the_first_write(self):
        self.assertIsNone(self.out.last_write)
        self.out.write_au(P_SLICE, False, 0)                 # before the first IDR nothing is written
        self.assertIsNone(self.out.last_write)

    def test_every_accepted_write_moves_it(self):
        self.clock[0] = 3.0
        self.out.write_au(IDR, True, 0)
        self.assertEqual(self.out.last_write, 3.0)
        self.clock[0] = 7.5
        self.out._write(b"\x47" + bytes(187))                # any chunk: write_audio's frames go through here too
        self.assertEqual(self.out.last_write, 7.5)


class Clock:
    """A fake monotonic clock for main.run(); replaces main's `time` module (monotonic and time)."""

    def __init__(self):
        self.t = 0.0

    def monotonic(self):
        return self.t

    @staticmethod
    def time():
        return time.time()


class StandIn:
    """A camera session that yields one empty body (no NAL) per `dt` of fake time, `n` times, then raises `exc` or
    ends (the iterator's end)."""
    clock, n, dt, on_body, ka_failed, exc = None, 0, 0.5, None, False, None

    def __init__(self, cam, *, plan, timeout, on_login_ok, timeline=None):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def packets(self):
        for _ in range(self.n):
            self.clock.t += self.dt
            if self.on_body is not None:
                self.on_body(self.clock.t)
            yield b""
        if self.exc is not None:
            raise self.exc

    def keepalive_failed(self):
        return self.ka_failed


class Out:
    def __init__(self, first_idr_at=0.0, last_write=0.0):
        self.first_idr_at, self.last_write = first_idr_at, last_write

    def write_au(self, *a):
        raise AssertionError("no access unit expected")

    def published_due(self):
        return False


def run_stand_in(phase, out, n, *, dt=0.5, on_body=None, ka_failed=False, exc=None):
    """main.Helper.run() in process, against StandIn on a fake clock: (helper, run()'s result, the clock's end)."""
    clock = Clock()
    sess = type("S", (StandIn,), {"clock": clock, "n": n, "dt": dt, "ka_failed": ka_failed, "exc": exc,
                                  "on_body": staticmethod(on_body) if on_body else None})
    h = main.Helper("cam1", URL)
    h.phase, h.out = phase, out
    with mock.patch.object(camera, "CameraSession", sess), \
            mock.patch.object(camera, "build_plan", return_value=object()), \
            mock.patch.object(main, "time", clock):
        got = h.run()
    return h, got, clock.t


class OutIdle(unittest.TestCase):
    """§8 (A): with no write for 15 s after the first IDR the session ends session_end why out_idle."""

    def test_15_s_without_a_write_ends_out_idle(self):
        h, got, t = run_stand_in("P3", Out(), 100)
        self.assertEqual((got, h.why), (("session_end", C.EXIT_TEMP), ("session_end", "out_idle")))
        self.assertEqual(t, 15.0)   # P-R1: D1's ">= 15 s" exactly, on the fake clock

    def test_14_s_without_a_write_does_not_end(self):
        h, got, t = run_stand_in("P3", Out(), 28)          # the bodies run out at 14 s
        self.assertEqual(t, 14.0)
        self.assertNotEqual(h.why, ("session_end", "out_idle"))

    def test_writes_keep_it_alive_until_no_video(self):     # audio bytes only: no AU, but last_write moves
        out = Out()
        h, got, t = run_stand_in("P3", out, 100, on_body=lambda now: setattr(out, "last_write", now))
        self.assertEqual(h.why, ("session_end", "no_video"))
        self.assertEqual(t, 20.0)

    def test_never_before_the_first_idr(self):
        h, got, t = run_stand_in("P2", Out(first_idr_at=None, last_write=0.0), 60)   # 30 s in P2
        self.assertEqual(t, 30.0)
        self.assertNotEqual(h.why, ("session_end", "out_idle"))

    def test_sparse_packets_end_late_but_out_idle(self):    # Review Focus 1: one body every 9 s
        h, got, t = run_stand_in("P3", Out(), 10, dt=9.0)
        self.assertEqual(h.why, ("session_end", "out_idle"))
        self.assertEqual(t, 18.0)                           # the first tick at or after 15 s


class WhyInProcess(unittest.TestCase):
    """§5.2: run()'s why for each end it classifies, and for keepalive failure and the iterator's end."""

    def test_keepalive_failure_is_ka(self):
        h, got, _ = run_stand_in("P3", Out(), 10, ka_failed=True)
        self.assertEqual((got, h.why), (("session_end", C.EXIT_TEMP), ("session_end", "ka")))

    def test_the_iterator_end_is_eof(self):
        h, got, _ = run_stand_in("P3", Out(), 4)
        self.assertEqual((got, h.why), (("session_end", C.EXIT_TEMP), ("session_end", "eof")))

    def test_classified_ends_carry_the_cause(self):
        tmo = DeviceException("offline")
        tmo.__cause__ = TimeoutError("timed out")
        cases = [("P3", tmo, ("session_end", "tmo")),
                 ("P1", OSError(errno.EHOSTUNREACH, "no route"), ("net_fail", "EHOSTUNREACH")),
                 ("P3", PyEzvizError("interleaved frame length is invalid"), ("protocol_fail", "other"))]
        for phase, exc, want in cases:
            with self.subTest(want=want):
                h, got, _ = run_stand_in(phase, Out() if phase != "P1" else None, 0, exc=exc)
                self.assertEqual((got[0], h.why), (want[0], want))

    def test_auth_fail_carries_no_why(self):                     # D5
        h, got, _ = run_stand_in("P1", None, 0, exc=PyEzvizError(camera.LOGIN_FAILED))
        self.assertEqual((got, h.why), (("auth_fail", C.EXIT_AUTH), None))

    def test_a_raising_cause_gives_other(self):                  # D11, the call site's own guard
        with mock.patch.object(camera, "cause", side_effect=RuntimeError("boom")):
            h, got, _ = run_stand_in("P3", Out(), 0, exc=DeviceException("d"))
        self.assertEqual(h.why, ("session_end", "other"))


class AudioOnGuard(HelperCase):
    def test_audio_on_picture_gap_still_ends_no_video(self):     # S4, D2: audio keeps last_write fresh
        tone = self.tmp / "tone.aac"
        subprocess.run([fixtures.real_ffmpeg(), "-v", "error", "-f", "lavfi", "-i", "sine=f=440:r=16000:d=10",
                        "-c:a", "aac", "-b:a", "32k", "-ac", "1", "-f", "adts", "-y", str(tone)], check=True, timeout=60)
        h = Helper(self.tmp, "cam1", ["--real-shape", "--audio", str(tone), "--no-video-after-s", "8"],
                   extra_args=["audio"])
        h.wait_ev("published", 30)
        end = h.wait_ev("session_end", 40)
        h.wait_exit(10)
        self.assertEqual((h.rc, end.get("why")), (75, "no_video"), h.new())
        gap = end["t"] - h.stats()["no_video_at"]
        self.assertGreaterEqual(gap, 19.0, f"gap {gap:.2f} s")
        self.assertLessEqual(gap, 24.0, f"gap {gap:.2f} s")
        self.assertNotIn("out_idle", h.stderr)
        self.assertEqual([r.get("why") for r in h.new() if r["ev"] == "session_end"], ["no_video"])


class EndCause(HelperCase):
    def end_of(self, fake_args, **kw):
        h = Helper(self.tmp, "cam1", fake_args, **kw)
        h.wait_ev("published", 30)
        h.wait_exit(45)
        return h, fixtures.plain(h.new())[-1]

    def test_a_camera_close_is_fin(self):
        h, end = self.end_of(["--close-after-s", "8"])
        self.assertEqual((h.rc, end["ev"], end.get("why")), (75, "session_end", "fin"), h.new())
        self.assertIn("ezviz-source cam1: session_end fin\n", h.stderr)

    def test_a_camera_reset_is_rst(self):
        h, end = self.end_of(["--rst-after-s", "8"])
        self.assertEqual((h.rc, end["ev"], end.get("why")), (75, "session_end", "rst"), h.new())
        self.assertIn("ezviz-source cam1: session_end rst\n", h.stderr)

    def test_a_silent_camera_is_tmo(self):
        h, end = self.end_of(["--stall-after-s", "8"])
        self.assertEqual((h.rc, end["ev"], end.get("why")), (75, "session_end", "tmo"), h.new())
        self.assertIn("ezviz-source cam1: session_end tmo\n", h.stderr)

    def test_a_raising_cause_still_writes_the_end_and_logs_out(self):     # D11 in the real process
        h, end = self.end_of(["--close-after-s", "8"], hooks="raise_cause")
        self.assertEqual((h.rc, end["ev"], end.get("why")), (75, "session_end", "other"), h.new())
        self.assertEqual(fixtures.evs(h.new(), logout=True)[-1], "logout")
        self.assertNotIn("Traceback", h.stderr)
        self.assertIn("ezviz-source cam1: session_end other\n", h.stderr)

    def test_sigterm_in_p1_keeps_the_net_fail_cause(self):                # D13
        h = Helper(self.tmp, "cam1", None, hooks="pause_close")             # a closed port: net_fail
        h.wait_stderr("exception", 30)            # run() classified net_fail; finish() pauses 1 s in _close()
        h.term()
        h.wait_exit(10)
        self.assertEqual(h.rc, 0, h.stderr)
        end = fixtures.plain(h.new())[-1]
        self.assertEqual((end["ev"], end.get("why")), ("net_fail", "ECONNREFUSED"), h.new())
        self.assertIn("ezviz-source cam1: net_fail ECONNREFUSED\n", h.stderr)


if __name__ == "__main__":
    unittest.main()
