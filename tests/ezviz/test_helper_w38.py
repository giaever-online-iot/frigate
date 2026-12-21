"""W-38: at (§5.1), net (§5.2) and vid (§5.2a) on the helper's end records."""
import _path  # noqa: F401
import unittest
from unittest import mock

import fixtures
from fixtures import Helper, HelperCase, hevc_nal, rtp_body
from ezviz_source import camera, main
from test_helper_w37 import URL, Clock


def ends(h):
    return [r for r in fixtures.plain(h.new()) if r["ev"] not in ("latch",)]


class EndsCase(HelperCase):
    """The shared runner, with no tests of its own: AtEnds, NetEnds and VidEnds subclass it, not each other, so no
    helper run happens twice (plan review n2). `sub` gives a run its own tree, for subtests."""

    def end_of(self, fake_args, published=True, sub=None, **kw):
        h = Helper(self.tmp / sub if sub else self.tmp, "cam1", fake_args, **kw)
        if published:
            h.wait_ev("published", 30)
        h.wait_exit(45)
        return h, ends(h)[-1]


class AtEnds(EndsCase):

    def test_close_is_fin_at_media_read(self):
        h, end = self.end_of(["--close-after-s", "8"])
        self.assertEqual((end["ev"], end.get("why"), end.get("at")), ("session_end", "fin", "media.read"), h.new())

    def test_reset_is_rst_at_media_read(self):
        h, end = self.end_of(["--rst-after-s", "8"])
        self.assertEqual((end["ev"], end.get("why"), end.get("at")), ("session_end", "rst", "media.read"), h.new())

    def test_stall_is_tmo_at_media_read(self):
        h, end = self.end_of(["--stall-after-s", "8"])
        self.assertEqual((end["ev"], end.get("why"), end.get("at")), ("session_end", "tmo", "media.read"), h.new())

    def test_reset_steps(self):                                           # cam2's question: keyframe or media
        for step in ("keyframe", "control-3"):
            with self.subTest(step=step):
                h, end = self.end_of(["--reset-step", step], published=False, sub=step)
                self.assertEqual((end["ev"], end.get("why"), end.get("at")), ("session_end", "rst", f"{step}.read"),
                                 h.new())

    def test_a_p1_net_fail_is_at_login(self):                             # n12: the login row
        h, end = self.end_of(None, published=False)
        self.assertEqual((end["ev"], end.get("at")), ("net_fail", "login"), h.new())

    def test_a_raising_where_still_writes_the_end_with_other(self):
        h, end = self.end_of(["--close-after-s", "8"], hooks="raise_where")
        self.assertEqual((end["ev"], end.get("at")), ("session_end", "other"), h.new())
        self.assertNotIn("Traceback", h.stderr)

    def test_a_sigterm_after_a_classified_end_writes_no_at(self):          # Review Focus 2
        h = Helper(self.tmp, "cam1", ["--close-after-s", "8"], hooks="pause_close")
        h.wait_ev("published", 30)                       # P3: a SIGTERM in finish() makes it stop (E13), not start_timeout
        h.wait_stderr("exception", 40)                   # run() classified session_end; _close() pauses 1 s (as test_helper_s14)
        h.term()
        h.wait_exit(10)
        end = ends(h)[-1]
        self.assertEqual(end["ev"], "stop", h.new())
        self.assertNotIn("at", end)
        self.assertEqual(sorted(end["net"]), ["lr", "ooo", "rtt", "rtx", "si", "ts"], h.new())   # Review Focus 2
        self.assertEqual(sorted(end["vid"]), ["au", "dr", "idr", "kg", "sk"], h.new())


NET_KEYS = ["lr", "ooo", "rtt", "rtx", "si", "ts"]
VID_KEYS = ["au", "dr", "idr", "kg", "sk"]


class NetEnds(EndsCase):
    def test_stall_has_a_silent_established_socket(self):
        h, end = self.end_of(["--stall-after-s", "8"])         # after the publish (5 s after the first IDR)
        self.assertEqual((sorted(end["net"]), end["net"]["ts"]), (NET_KEYS, 1), h.new())
        self.assertGreaterEqual(end["net"]["lr"], 9000)
        self.assertTrue(all(type(v) is int for v in end["net"].values()))

    def test_close_has_close_wait(self):
        h, end = self.end_of(["--close-after-s", "8"])
        self.assertEqual(end["net"]["ts"], 8, h.new())

    def test_p2_end_before_media_has_no_net(self):
        h, end = self.end_of(["--reset-step", "control-3"], published=False)
        self.assertNotIn("net", end)

    def test_p3_stop_has_net_and_vid(self):                              # Review Focus 2
        h = Helper(self.tmp, "cam1", [])
        h.wait_ev("published", 30)
        h.term()
        h.wait_exit(10)
        end = ends(h)[-1]
        self.assertEqual((end["ev"], sorted(end.get("net", {})), sorted(end.get("vid", {}))),
                         ("stop", NET_KEYS, VID_KEYS), h.new())


class VidEnds(EndsCase):
    def vid_of(self, args, sub=None):
        h, end = self.end_of(args, sub=sub)
        self.assertEqual(sorted(end.get("vid", {})), VID_KEYS, h.new())
        self.assertTrue(all(type(v) is int for v in end["vid"].values()))
        return h, end["vid"]

    def test_healthy_2_s_gop(self):
        h, v = self.vid_of(["--gop-s", "2", "--close-after-s", "30"])
        sent = h.stats()["aus_sent"]
        self.assertIn(v["au"], range(sent - 2, sent + 1))      # AccessUnits returns an AU one picture late; one in flight
        self.assertLessEqual(abs(v["idr"] - 15), 1)
        self.assertLessEqual(abs(v["kg"] - 2000), 300)
        self.assertEqual((v["sk"], v["dr"]), (0, 0))

    def test_a_25_s_gop(self):                    # spec §7 says a 60 s session; 27 s already holds one whole 25 s gap
        h, v = self.vid_of(["--gop-s", "25", "--close-after-s", "27"])
        self.assertGreaterEqual(v["kg"], 24000)

    def test_cra_keyframes_count_for_kg_not_idr(self):
        h, v = self.vid_of(["--gop-s", "2", "--cra", "--close-after-s", "12"])
        self.assertEqual(v["idr"], 1)
        self.assertLessEqual(abs(v["kg"] - 2000), 300)

    def test_skipped_packets(self):
        # The keyframe is 7000 bytes: 6 packets, so first-cont, mid and last are indexes 1, 3 and 5. 14 s at a 2 s GOP
        # sends 7 keyframes; :2 skips in the 2nd, 4th and 6th (the 1st never: the session still publishes). Every
        # TRAIL is one packet, so single:3 skips about a hundred.
        for where, every in (("first-cont", 2), ("mid", 2), ("last", 2), ("single", 3)):
            with self.subTest(where=where):
                h, v = self.vid_of(["--gop-s", "2", "--skip-pkt", f"{where}:{every}", "--close-after-s", "14"], sub=where)
                n = h.stats()["pkts_skipped"]
                self.assertGreaterEqual(n, 3)
                self.assertIn(v["sk"], (n - 1, n))                   # the last skip can be after the helper's last read
                self.assertEqual(v["dr"], 0)

    def test_p2_end_before_media_and_p1_end_have_no_vid(self):
        h, end = self.end_of(["--reset-step", "control-3"], published=False, sub="p2")
        self.assertNotIn("vid", end)
        h, end = self.end_of(None, published=False, sub="p1")     # its own tree: the P2 end's backoff refuses a 2nd start
        self.assertEqual(end["ev"], "net_fail", h.new())
        self.assertNotIn("vid", end)

    def test_p2_end_after_media_has_net_and_vid(self):                   # factory call 10 reached, not published
        h, end = self.end_of(["--reset-step", "keyframe"], published=False)
        self.assertEqual((end["ev"], sorted(end.get("net", {})), sorted(end.get("vid", {}))),
                         ("session_end", NET_KEYS, VID_KEYS), h.new())
        self.assertTrue(all(type(v) is int for v in [*end["net"].values(), *end["vid"].values()]))


class OpenGap(unittest.TestCase):
    """kg counts the open gap at the end: IDR every 2 s to 10 s, then TRAIL only to 35 s, on a fake clock."""

    def test_open_gap(self):
        clock = Clock()
        steps, seq = [], 1
        for t in range(0, 36):
            nals = [hevc_nal(32, 24), hevc_nal(19, 300)] if t <= 10 and t % 2 == 0 else [hevc_nal(1, 300)]
            for n in nals:
                steps.append((float(t), rtp_body(96, seq, t * 90000, n, marker=True)))
                seq += 1

        class Sess:
            def __init__(self, *a, **k): pass
            def __enter__(self): return self
            def __exit__(self, *e): pass
            def keepalive_failed(self): return False
            def reached_media(self): return True
            def packets(self):
                for t, body in steps:
                    clock.t = t
                    yield body

        class Out:
            first_idr_at, last_write = 0.0, 0.0
            def write_au(self, *a): self.last_write = clock.t
            def published_due(self): return False

        h = main.Helper("cam1", URL)
        h.phase, h.out = "P3", Out()
        with mock.patch.object(camera, "CameraSession", Sess), mock.patch.object(camera, "build_plan", return_value=object()), \
                mock.patch.object(main, "time", clock):
            h.run()
            v = h._vid()
        self.assertEqual(v["kg"], 24000)          # the IDR of 10 s is written at 11 s (one picture late); end at 35 s

    def test_a_raising_record_gives_none(self):
        h = main.Helper("cam1", URL)
        h.sess = mock.Mock(reached_media=lambda: True)
        with mock.patch.object(h.vid, "record", side_effect=RuntimeError("x")):
            self.assertIsNone(h._vid())
