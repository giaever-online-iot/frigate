"""W-25 gate S3(d): the restart gate's verdict (judge) on recorded data. Pure Python: runs in CI without the snap."""
import _path  # noqa: F401
import contextlib
import io
import shutil
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import restart_gate as rg


class W:                                   # what judge() reads from a Watch
    def __init__(self, frames, segs):
        self.frames, self.segs = frames, segs


def steady(end=95.0, fps=5.0, gaps=()):
    """Frames every 0.5 s at fps, none inside any (start, length) gap; segments every 10 s."""
    out, n = [], 0.0
    for k in range(int(end / 0.5) + 1):
        t = k * 0.5
        if not any(a <= t < a + ln for a, ln in gaps):
            n += fps * 0.5
        out.append((t, int(n)))
    return out


SEGS = {"cam1@%02d.mp4" % k: 2.0 + 10 * k for k in range(10)}
STARTS = [0.0, 19.8, 39.6, 59.4, 79.2]
PLAYED = ["on", "silent", "on", "on", "on"]                              # --sessions av,s,av,av (+ the last repeated)
AV = "video\naudio\n"


def run(frames=None, segs=SEGS, starts=STARTS, err="", streams=AV, audio=True, played=PLAYED, keyint=2.0):
    return verdict(rg.judge(W(steady() if frames is None else frames, segs), starts, 95.0, err, streams, audio,
                            played, keyint))


def verdict(res):
    return {name.split()[0]: ok for name, ok, _ in res if not name.startswith("info")}


class Judge(unittest.TestCase):
    def test_clean_run_passes(self):
        self.assertEqual(run(), {"P0": True, "P1": True, "P2": True, "P3": True, "P3b": True, "P4": True})

    def test_fewer_than_three_restarts_fails_p0(self):                    # A3 I1
        self.assertFalse(run(starts=STARTS[:3], played=PLAYED[:3])["P0"])   # 2 restarts

    def test_zero_restarts_fails_p0(self):                                 # A3 I1: one session, no restart
        self.assertFalse(run(starts=[0.0], played=["on"])["P0"])

    def test_no_silent_session_fails_p0(self):                             # A3 I1: on -> silent -> on is required
        self.assertFalse(run(played=["on"] * 5)["P0"])
        self.assertFalse(run(played=["silent", "on", "on", "on", "on"])["P0"])

    def test_order_is_not_asked_without_audio(self):
        self.assertTrue(run(audio=False, played=["off"] * 5, streams="video\n")["P0"])

    def test_a_run_that_never_started_is_invalid(self):                    # A3 I1: not FAIL, not PASS
        self.assertFalse(rg.valid([], W(steady(), SEGS)))
        self.assertFalse(rg.valid(STARTS, W([], {})))
        self.assertFalse(rg.valid(STARTS, W([(0.5, 0), (1.0, 0)], {})))
        self.assertTrue(rg.valid(STARTS, W(steady(), SEGS)))

    def test_published_states_in_order(self):                              # exec mode's P0 source
        log = ("12:00:01 ezviz-source cam1: published audio=on aac/16000/1\n"
               "12:00:30 ezviz-source cam1: published audio=silent aac/16000/1\n"
               "12:01:00 ezviz-source cam1: published audio=on aac/16000/1\n")
        self.assertEqual(rg.published_states(log), ["on", "silent", "on"])

    def test_ledger_starts_are_the_attempt_records(self):                 # Task 11: --starts-ledger (exec mode)
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, True)
        p = d / "cam1.ledger"
        p.write_text('{"t": 1000.5, "ev": "attempt", "dur": null}\n{"t": 1001.0, "ev": "login_ok", "dur": null}\n'
                     '{"t": 1007.0, "ev": "published", "dur": null}\n{"t": 1027.0, "ev": "session_end", "dur": 26.5}\n'
                     '{"t": 1030.0, "ev": "attempt", "dur": null}\nnot json\n{"t": 1060.0, "ev": "attempt", "dur": null}')   # no newline yet: not a record
        self.assertEqual(rg.ledger_starts(p, 1000.0), [0.5, 30.0])
        (d / "empty").write_text("")
        self.assertEqual(rg.ledger_starts(d / "empty", 1000.0), [])
        self.assertEqual(rg.ledger_starts(d / "missing", 1000.0), [])

    def test_muxer_error_fails_p1(self):
        self.assertFalse(run(err="[mp4 @ 0x1] pts/dts pair unsupported\n")["P1"])

    def test_segment_gap_fails_p2(self):
        segs = {k: t for k, t in SEGS.items() if not 30 <= t <= 50}            # 20 s without a segment
        self.assertFalse(run(segs=segs)["P2"])

    def test_no_segment_near_the_end_fails_p2(self):
        self.assertFalse(run(segs={k: t for k, t in SEGS.items() if t < 70})["P2"])

    def test_p2_bound_follows_the_keyframe_interval(self):                 # A3 m14; rev 4: + one restart's outage (D15)
        segs = {"cam1@%02d.mp4" % k: 2.0 + 10 * k + (11.0 if k >= 5 else 0.0) for k in range(9)}   # one 21-s gap
        self.assertFalse(run(segs=segs, keyint=2.0)["P2"])                    # bound 10 + 2 + 8 = 20 s
        self.assertTrue(run(segs=segs, keyint=4.0)["P2"])                     # bound 10 + 4 + 8 = 22 s

    def test_p2_allows_one_restart_outage(self):                           # rev 4, D15: findings R8 A's 16.5-s gap
        segs = {"cam1@%02d.mp4" % k: 2.0 + 10 * k + (6.5 if k >= 5 else 0.0) for k in range(9)}
        self.assertTrue(run(segs=segs, keyint=2.0)["P2"])

    def test_detect_stall_between_restarts_fails_p3(self):
        self.assertFalse(run(frames=steady(gaps=[(63.0, 32.0)]))["P3"])        # the measured restream failure

    def test_duplicate_flood_fails_p3(self):
        frames = [(t, n + (4000 + int((t - 30) * 300) if t >= 30 else 0)) for t, n in steady()]
        self.assertFalse(run(frames=frames)["P3"])

    def test_restart_dip_inside_the_guard_is_allowed(self):
        frames = steady(gaps=[(s - 1.0, 3.0) for s in STARTS[1:]])              # 3 s dark at each restart
        v = run(frames=frames)
        self.assertTrue(v["P3"] and v["P3b"])

    def test_long_stall_inside_the_guard_fails_p3b(self):                  # A3 m12; rev 4: over 10 s (D15)
        v = run(frames=steady(gaps=[(36.0, 11.0)]))                             # 11 s dark around the 39.6-s restart
        self.assertFalse(v["P3b"])          # rev 5, review I4: no P3 assert; no 11-s stall fits an 8-s guard

    def test_p3b_allows_the_measured_restart_stall(self):                  # rev 4, D15: findings R8 A's 6.0-7.5 s
        self.assertTrue(run(frames=steady(gaps=[(38.0, 7.5)]))["P3b"])
        self.assertTrue(run(frames=steady(gaps=[(36.0, 9.0)]))["P3b"])        # rev 5, m8: measures 9.5 s

    def test_p3b_stall_of_exactly_the_bound_passes(self):                  # rev 5, review m8: the edge, on purpose
        self.assertTrue(run(frames=steady(gaps=[(36.0, 9.5)]))["P3b"])        # measures exactly 10.0 s on the 0.5-s grid

    def test_no_audio_in_last_segment_fails_p4(self):
        self.assertFalse(run(streams="video\n")["P4"])

    def test_p4_only_when_audio_is_expected(self):
        self.assertNotIn("P4", run(audio=False, played=["off"] * 5, streams="video\n"))


class WantAudio(unittest.TestCase):                                         # rev 4, spec D22
    def test_exec_with_the_switch_off_wants_no_audio(self):
        self.assertFalse(rg.wants_audio("full", "exec", (), ["off", "off", "off", "off"]))

    def test_exec_without_a_published_line_still_wants_audio(self):        # a lost log is not a video-only run
        self.assertTrue(rg.wants_audio("full", "exec", (), []))

    def test_exec_with_any_audio_session_wants_audio(self):
        self.assertTrue(rg.wants_audio("full", "exec", (), ["off", "on", "off"]))
        self.assertTrue(rg.wants_audio("full", "exec", (), ["silent"]))

    def test_synth_and_record_video_as_before(self):
        self.assertTrue(rg.wants_audio("full", "synth", ("v", "av"), []))
        self.assertFalse(rg.wants_audio("full", "synth", ("v",), []))
        self.assertFalse(rg.wants_audio("video", "exec", (), ["on"]))

    def test_switch_off_run_passes_without_p0_order_and_p4(self):          # judge() as main() now calls it
        v = run(audio=rg.wants_audio("full", "exec", (), ["off"] * 5), played=["off"] * 5, streams="video\n")
        self.assertTrue(v["P0"])
        self.assertNotIn("P4", v)


class Played(unittest.TestCase):                                            # rev 5, review m3; spec D21, D22
    def test_ledger_played_reads_the_audio_field(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d)
        (d / "cam1.ledger").write_text(
            '{"t": 1, "ev": "attempt", "dur": null}\n'
            '{"t": 2, "ev": "published", "dur": null, "audio": "on"}\n'
            '{"t": 3, "ev": "published", "dur": null}\n'                       # an older helper: skipped
            '{"t": 4, "ev": "published", "dur": null, "audio": "silent"}\n'
            '{"t": 5, "ev": "published", "dur": null, "audio": "off"')        # a torn last line is not a record
        self.assertEqual(rg.ledger_played(d / "cam1.ledger"), ["on", "silent"])
        self.assertEqual(rg.ledger_played(d / "none.ledger"), [])

    def test_played_states_must_agree(self):
        self.assertEqual(rg.played_states(["on", "silent"], ["on", "silent"]), ["on", "silent"])
        self.assertEqual(rg.played_states([], ["off", "off"]), ["off", "off"])      # no debug log: the ledger
        self.assertEqual(rg.played_states(["on"], []), ["on"])
        self.assertIsNone(rg.played_states(["off", "off"], ["on", "on"]))           # they disagree: INVALID


class Commands(unittest.TestCase):
    def test_frigate_command_shape(self):                                     # Frigate 0.18.2 _get_ffmpeg_cmd order
        c = rg.frigate_cmd("ff", "rtsp://127.0.0.1:1/cam1", "generic", rg.Path("/s"))
        self.assertLess(c.index("-use_wallclock_as_timestamps"), c.index("-i"))
        self.assertLess(c.index("segment"), c.index("rawvideo"))
        self.assertEqual(c[-1], "pipe:")

    def test_exec_needs_a_starts_ledger(self):                              # no restart source: refused, not INVALID
        err = io.StringIO()
        with self.assertRaises(SystemExit) as cm, contextlib.redirect_stderr(err), \
                mock.patch.object(rg, "tools", side_effect=AssertionError("tools() reached: nothing may start")):
            rg.main(["--source", "exec", "--exec", "true {output}"])
        self.assertEqual(cm.exception.code, 2)
        self.assertIn("--source exec needs --exec and --starts-ledger", err.getvalue())

    def test_switch_on_argv_is_the_spec_one(self):
        self.assertIn("500000", rg.SWITCH_ON)
        self.assertNotIn("0.5s", rg.SWITCH_ON)

    def test_switch_on_bitrate_follows_the_constant(self):                   # W-25 D24 (review A6): the synthetic argv
        from ezviz_source import constants as C
        self.assertEqual(rg.SWITCH_ON[rg.SWITCH_ON.index("-b:a") + 1], "%dk" % (C.AUDIO_BITRATE // 1000))


class WaitListen(unittest.TestCase):
    """The gate waits for go2rtc's RTSP listen instead of a fixed second (W-25 Task 14: the S3dm wave)."""

    def test_true_once_a_socket_starts_listening_late(self):
        port = rg.free_port()
        srv = socket.socket()
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

        def late():
            time.sleep(0.5)
            srv.bind(("127.0.0.1", port))
            srv.listen(5)
        th = threading.Thread(target=late)
        th.start()
        t0 = time.monotonic()
        try:
            self.assertTrue(rg.wait_listen(port, 10, mock.Mock(poll=lambda: None)))
            self.assertGreaterEqual(time.monotonic() - t0, 0.4)      # it did wait for the listen
            self.assertLess(time.monotonic() - t0, 2.0)
        finally:
            th.join()
            srv.close()

    def test_false_at_the_timeout_when_nothing_listens(self):
        t0 = time.monotonic()
        self.assertFalse(rg.wait_listen(rg.free_port(), 0.5, mock.Mock(poll=lambda: None)))
        self.assertGreaterEqual(time.monotonic() - t0, 0.45)
        self.assertLess(time.monotonic() - t0, 2.0)

    def test_false_at_once_when_the_process_has_exited(self):
        t0 = time.monotonic()
        self.assertFalse(rg.wait_listen(rg.free_port(), 10, mock.Mock(poll=lambda: 1)))
        self.assertLess(time.monotonic() - t0, 0.5)


if __name__ == "__main__":
    unittest.main()
