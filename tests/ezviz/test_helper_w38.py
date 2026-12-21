"""W-38: at (§5.1), net (§5.2) and vid (§5.2a) on the helper's end records."""
import _path  # noqa: F401
import unittest

import fixtures
from fixtures import Helper, HelperCase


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


NET_KEYS = ["lr", "ooo", "rtt", "rtx", "si", "ts"]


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

    def test_p3_stop_has_net(self):
        h = Helper(self.tmp, "cam1", [])
        h.wait_ev("published", 30)
        h.term()
        h.wait_exit(10)
        end = ends(h)[-1]
        self.assertEqual((end["ev"], sorted(end.get("net", {}))), ("stop", NET_KEYS), h.new())
