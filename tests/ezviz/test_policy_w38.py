"""W-38 D6: the flap ladder. Pure functions; replay.py is the spec's committed replay (D16)."""
import _path  # noqa: F401
import importlib.util
import unittest

from ezviz_source import constants as C
from test_policy import P1, P2, P3, R, T0, at

_spec = importlib.util.spec_from_file_location("w38_replay", _path.REPO / "docs" / "w38" / "replay.py")
replay = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(replay)


def short(t, video):
    """A session attempted at t, published at t+9, dropped (session_end) `video` s later."""
    return P3(t, "session_end", 9 + video)


class FlapLadder(unittest.TestCase):
    def test_constants(self):
        self.assertEqual((C.FLAP_SHORT_S, C.FLAP_S), (300, (60, 120, 300, 600)))

    def test_one_short_after_a_long_waits_60(self):
        recs = P3(0, "session_end", 9 + 3600) + short(3700, 44)
        self.assertEqual(at(recs, 3754).next_allowed, T0 + 3753 + 60)

    def test_short_sessions_climb_60_120_300_600_600(self):
        recs, t, waits = [], 0.0, []
        for _ in range(5):
            recs += short(t, 44)
            end = t + 53
            na = at(recs, end).next_allowed - T0
            waits.append(na - end)
            t = na
        self.assertEqual(waits, [60, 120, 300, 600, 600])

    def test_R1_a_long_session_between_does_not_reset_the_count(self):
        recs, t, waits = [], 0.0, []
        for _ in range(4):
            recs += P3(t, "session_end", 9 + 300)                          # 300 s: not short
            t = at(recs, t + 309).next_allowed - T0
            recs += short(t, 1)
            end = t + 10
            t = at(recs, end).next_allowed - T0
            waits.append(t - end)
        self.assertEqual(waits, [60, 120, 300, 600])

    def test_boundary_299_9_is_short_300_is_not(self):                   # the P1 makes it the 2nd wasted login
        self.assertEqual(at(P1(0) + P3(61, "session_end", 9 + 299.9), 400).next_allowed, T0 + 61 + 308.9 + 120)
        self.assertEqual(at(P1(0) + P3(61, "session_end", 9 + 300.0), 400).next_allowed, T0 + 61 + 309.0 + 60)

    def test_window_3600_0_before_the_end_is_out_3599_9_in(self):         # measured from the end, not from now
        self.assertEqual(at(P1(0) + P3(3500, "session_end", 100.0), 3630).next_allowed, T0 + 3600.0 + 60)
        self.assertEqual(at(P1(0) + P3(3500, "session_end", 99.9), 3629.9).next_allowed, T0 + 3599.9 + 120)

    def test_failed_starts_count_but_never_trigger(self):                 # the main ladder alone after them
        recs = short(0, 44) + short(200, 44) + short(600, 44) + P2(1300, "start_timeout")
        self.assertEqual(at(recs, 1310).next_allowed, T0 + 1309 + 300)    # main ladder's 2nd rung; a 4th flap: 600

    def test_stop_neither_counts_nor_waits(self):                         # E13
        recs = P3(0, "stop", 20)
        self.assertEqual(at(recs, 21).next_allowed, T0 + 60)
        self.assertEqual(at(recs + short(60, 31), 100).next_allowed, T0 + 100 + 60)

    def test_a_stop_loop_stays_at_one_a_minute(self):
        recs = []
        for i in range(10):
            recs += P3(i * 60, "stop", 20)
            self.assertEqual(at(recs, i * 60 + 21).next_allowed, T0 + i * 60 + 60)

    def test_unknown_end_keeps_the_fixed_60(self):                        # E17
        self.assertEqual(at(P3(0, "unknown_end", 20), 21).next_allowed, T0 + 80)

    def test_synthetic_ends(self):                                        # Review Focus 5 (D21)
        d = at([R(0, "attempt"), R(2, "login_ok"), R(9, "published")], 100)       # open P3 -> unknown_end at 100
        self.assertEqual((d.synthetic["ev"], d.next_allowed), ("unknown_end", T0 + 160))
        d = at(short(0, 44) + [R(200, "attempt")], 300)                            # open P1 -> net_fail: no flap
        self.assertEqual((d.synthetic["ev"], d.next_allowed), ("net_fail", T0 + 600))   # the main ladder's 2nd rung

    def test_an_unlatch_cuts_the_count(self):
        recs = short(0, 44) + short(200, 44) + short(600, 44) + [R(1300, "unlatch")] + short(1400, 44)
        self.assertEqual(at(recs, 1454).next_allowed, T0 + 1453 + 60)

    def test_auth_fail_after_four_shorts_latches_at_once(self):
        recs = short(0, 44) + short(200, 44) + short(600, 44) + short(1300, 44) + [R(2000, "attempt"), R(2001, "auth_fail")]
        d = at(recs, 2002)
        self.assertEqual((d.allow, d.cls, d.latch_now), (False, "latched", True))


class Bounds(unittest.TestCase):                                          # [R2], [R4], [R5], S13
    def test_patterns_at_ceiling_60(self):
        for pat, most in (((300, 1), 10), ((305, 1, 1), 10), (("N", 300), 12)):
            with self.subTest(pat=pat):
                self.assertLessEqual(replay.by_lengths(pat, 6, 60, None)[2], most)

    def test_the_12_12_like_spell_at_ceiling_60(self):
        for seed in range(1, 6):
            with self.subTest(seed=seed):
                self.assertLessEqual(replay.by_drops(replay.spell(seed), 0.0, 3.5 * 3600, 60, None)[2], 8)
