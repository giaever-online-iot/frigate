import _path
import unittest

from ezviz_source import constants as C
from ezviz_source.limits import Limits
from ezviz_source.policy import decide, phase_of_open_session

T0 = 1_800_000_000.0


def R(t, ev, **kw):
    return dict({"t": T0 + t, "ev": ev, "dur": None}, **kw)


def P2(t, end_ev, end_after=9):
    """A session that logged in at t+2 and ended (end_ev) before publishing."""
    return [R(t, "attempt"), R(t + 2, "login_ok"), R(t + end_after, end_ev)]


def P3(t, end_ev, end_at):
    """A session published at t+9 that ended (end_ev) at t+end_at."""
    return [R(t, "attempt"), R(t + 2, "login_ok"), R(t + 9, "published"), R(t + end_at, end_ev)]


def P1(t):
    return [R(t, "attempt"), R(t + 1, "net_fail")]


def at(recs, t, latch_file=False, ceiling=C.DEFAULT_LOGINS_PER_HOUR):
    return decide(recs, T0 + t, latch_file=latch_file, limits=Limits(ceiling, "file"))


class TestTEnd(unittest.TestCase):
    def test_E1_empty_ledger_allows(self):
        d = at([], 0)
        self.assertEqual((d.allow, d.cls, d.synthetic, d.attempts_in_window), (True, "ok", None, 0))

    def test_E2_auth_fail_latches(self):
        d = at([R(0, "attempt"), R(1, "auth_fail")], 7200)
        self.assertEqual((d.allow, d.cls, d.latch_now), (False, "latched", True))

    def test_E2_latch_file_present_means_no_second_latch_record(self):
        d = at([R(0, "attempt"), R(1, "auth_fail")], 7200, latch_file=True)
        self.assertEqual((d.cls, d.latch_now), ("latched", False))

    def test_E3_net_fail_is_rung_60(self):
        d = at([R(0, "attempt"), R(5, "net_fail")], 30)
        self.assertEqual(d.next_allowed, T0 + 65)

    def test_E5_open_P1_gets_synthetic_net_fail_once(self):          # D21, H3
        recs = [R(0, "attempt")]
        d = at(recs, 100)
        self.assertEqual((d.synthetic["ev"], d.synthetic["syn"], d.synthetic["t"]), ("net_fail", True, T0 + 100))
        self.assertEqual(d.next_allowed, T0 + 160)
        d2 = at(recs + [d.synthetic], 130)                             # a refused decision 30 s later
        self.assertIsNone(d2.synthetic)
        self.assertEqual(d2.next_allowed, d.next_allowed)

    def test_E6_published_resets_the_ladder(self):                      # replaces test_E6_published_resets_row
        recs = P2(0, "start_timeout") + P2(1000, "start_timeout") + P3(2000, "stop", 100) + P2(3000, "start_timeout")
        self.assertEqual((at(recs, 3010).cls, at(recs, 3010).next_allowed), ("budget_wait", T0 + 3069))
        self.assertEqual(at(recs, 9000).cls, "ok")                       # the old E6 assertion still holds

    def test_E7_E8_E9_E10_are_rungs_and_never_latch(self):              # K3, D2
        for ev in ("start_timeout", "session_end", "output_end", "protocol_fail"):
            d = at(P2(0, ev) + P2(100, ev) + P2(500, ev), 600)
            self.assertEqual((d.cls, d.next_allowed), ("budget_wait", T0 + 1409), ev)

    def test_30_P2_ends_not_latched_next_900_after_last_end(self):     # D2, S1
        recs = []
        for i in range(30):
            recs += P2(i * 935, "start_timeout", end_after=35)           # D3's pace: end + 900
        last_end = 29 * 935 + 35
        d = at(recs, last_end + 1)
        self.assertEqual((d.cls, d.next_allowed, d.latch_now), ("budget_wait", T0 + last_end + 900, False))

    def test_E2_after_30_published_sessions_latches_at_once_default_ceiling(self):   # D1, S1
        recs = []
        for i in range(30):
            recs += P3(i * 100, "stop", 20)
        d = at(recs + [R(3000, "attempt"), R(3001, "auth_fail")], 3100)
        self.assertEqual((d.cls, d.latch_now), ("latched", True))

    def test_two_P2_ends_do_not_latch(self):
        self.assertEqual(at(P2(0, "session_end") + P2(7200, "session_end"), 30000).cls, "ok")

    def test_E11_open_P2_gets_unknown_end_as_a_rung(self):
        recs = P2(0, "start_timeout") + P2(7200, "start_timeout") + [R(14400, "attempt"), R(14402, "login_ok")]
        d = at(recs, 14500)
        self.assertEqual((d.synthetic["ev"], d.cls, d.latch_now, d.next_allowed),
                         ("unknown_end", "budget_wait", False, T0 + 14560))

    def test_E13_stop_after_published_has_no_wait_but_spacing(self):
        recs = P3(0, "stop", 20)
        self.assertEqual(at(recs, 30).next_allowed, T0 + 60)
        self.assertTrue(at(recs, 60).allow)

    def test_E14_session_end_after_published_is_rung(self):
        self.assertEqual(at(P3(0, "session_end", 100), 120).next_allowed, T0 + 160)

    def test_E17_open_P3_waits_fixed_60_and_does_not_climb(self):
        recs = [R(0, "attempt"), R(2, "login_ok"), R(9, "published")]
        d = at(recs, 500)
        self.assertEqual((d.synthetic["ev"], d.next_allowed), ("unknown_end", T0 + 560))
        recs2 = recs + [d.synthetic, R(600, "attempt"), R(602, "login_ok"), R(609, "published")]
        d2 = at(recs2, 900)
        self.assertEqual((d2.synthetic["ev"], d2.next_allowed), ("unknown_end", T0 + 960))

    def test_phase_of_open_session(self):
        self.assertEqual(phase_of_open_session([R(0, "attempt")]), "P1")
        self.assertEqual(phase_of_open_session([R(0, "attempt"), R(1, "login_ok")]), "P2")
        self.assertEqual(phase_of_open_session(P3(0, "stop", 20)[:3]), "P3")
        self.assertIsNone(phase_of_open_session(P3(0, "stop", 20)))


class TestBudget(unittest.TestCase):
    def test_fourth_attempt_in_60_min_refused(self):
        recs = P3(0, "stop", 60) + P3(70, "stop", 60) + P3(140, "stop", 60)
        d = at(recs, 300, ceiling=3)
        self.assertEqual((d.allow, d.cls, d.next_allowed, d.attempts_in_window), (False, "budget_wait", T0 + 3600, 3))
        self.assertTrue(at(recs, 3600, ceiling=3).allow)

    def test_attempt_within_60_s_refused(self):
        recs = P3(0, "stop", 20)
        d = at(recs, 59)
        self.assertEqual((d.allow, d.next_allowed), (False, T0 + 60))
        self.assertTrue(at(recs, 60).allow)

    def test_cap_counts_attempt_records_only(self):
        recs = [R(0, "attempt"), R(100, "net_fail", syn=True), R(200, "attempt"), R(205, "net_fail"), R(206, "latch")]
        self.assertEqual(at(recs, 300).attempts_in_window, 2)

    def test_ladder_climbs_60_300_900_then_repeats_900(self):        # D3 (A2 F1), replaces ..._then_window
        recs, got = [], []
        for t in (0, 61, 362, 3600):                                    # each attempt at its allowed time
            recs += [R(t, "attempt"), R(t + 1, "net_fail")]
            got.append(at(recs, t + 2, ceiling=3).next_allowed - T0)
        self.assertEqual(got, [61, 362, 3600, 4501])                    # the ceiling of 3 holds rung 3; rung 4 waits 900
        recs, got, t = [], [], 0.0                                      # at the default ceiling: the ladder alone
        for _ in range(6):
            recs += [R(t, "attempt"), R(t + 1, "net_fail")]
            t = at(recs, t + 2).next_allowed - T0
            got.append(t)
        self.assertEqual(got, [61, 362, 1263, 2164, 3065, 3966])        # S1: after the third rung, 900 s each time

    def test_D3b_resets_the_main_ladder_and_the_flap_count_still_sees_the_three_failed_logins(self):     # D3b, S1
        recs = P1(0) + P1(61) + P1(362) + [R(1263, "attempt"), R(1265, "login_ok"), R(1270, "published"),
                                             R(1280, "session_end")]   # three rungs, then 10 s published, then a drop
        self.assertEqual(at(recs, 1281).next_allowed, T0 + 1880)        # D3b: main ladder back to 60; W-38 D6: the 4th wasted login in the hour waits 600 s

    def test_third_rung_waits_900(self):                               # older attempts: the cap does not bind
        self.assertEqual(at(P1(0) + P1(3000) + P1(3400), 3402).next_allowed, T0 + 3401 + 900)

    def test_ladder_resets_after_60_min_published(self):              # D4: resets TO 60 s (SF1)
        recs = P1(0) + P1(61) + P3(362, "session_end", 9 + 3600)     # published 3600 s, then dropped
        self.assertEqual(at(recs, 3980).next_allowed, T0 + 362 + 3609 + 60)

    def test_ladder_resets_after_60_min_idle(self):                   # SF1(c)
        recs = P1(0) + P1(61) + P1(362) + P1(362 + 3600)               # k=3, then an attempt 3600 s later
        self.assertEqual(at(recs, 3970).next_allowed, T0 + 3963 + 60)

    def test_ladder_back_to_60_s_at_decision_time_after_idle_hour(self):
        recs = P1(0) + P1(61) + P2(362, "session_end", end_after=3138)   # k=3: wait until 3500 + 900
        self.assertEqual(at(recs, 3961).next_allowed, T0 + 4400)       # 3599 s since the last attempt
        self.assertTrue(at(recs, 3962).allow)                          # 3600 s: rung back to 60 s, long past

    def test_future_dated_attempt_counts_in_window_and_spacing(self):  # Review Focus 1
        d = at([R(600, "attempt"), R(605, "net_fail")], 0)
        self.assertEqual((d.allow, d.attempts_in_window), (False, 1))
        self.assertGreaterEqual(d.next_allowed, T0 + 660)

    def test_latch_file_alone_latches(self):
        self.assertEqual(at([], 0, latch_file=True).cls, "latched")

    def test_unlatch_resets_ladder_not_cap(self):                     # P6, D2
        recs = P2(0, "start_timeout") + P2(600, "start_timeout") + P2(1200, "start_timeout")
        d = at(recs, 1400)
        self.assertEqual((d.cls, d.next_allowed), ("budget_wait", T0 + 2109))
        self.assertTrue(at(recs + [R(1300, "unlatch")], 1400).allow)
        d = at(recs + [R(1300, "unlatch")], 1400, ceiling=3)
        self.assertEqual((d.cls, d.next_allowed), ("budget_wait", T0 + 3600))

    def test_auth_fail_before_unlatch_no_longer_latches(self):
        recs = [R(0, "attempt"), R(1, "auth_fail"), R(1, "latch"), R(4000, "unlatch")]
        self.assertTrue(at(recs, 4100).allow)

    def test_J2_start_timeout_net_fail_start_timeout_start_timeout_does_not_latch(self):
        recs = P2(0, "start_timeout") + P1(7200) + P2(14400, "start_timeout") + P2(21600, "start_timeout")
        self.assertEqual(at(recs, 30000).cls, "ok")

    def test_P1_net_fail_never_latches(self):                # K2
        recs = P1(0) + P1(7200) + P1(14400)
        self.assertEqual(at(recs, 30000).cls, "ok")

    def test_spacing_counts_from_the_latest_attempt(self):             # D4 >= 60 s
        recs = P3(0, "stop", 20) + P3(100, "stop", 115)
        d = at(recs, 120)
        self.assertEqual((d.allow, d.next_allowed), (False, T0 + 160))

    def test_unlatch_resets_ladder_when_cap_does_not_bind(self):       # P6
        recs = P2(0, "start_timeout") + P2(1000, "start_timeout") + P2(2000, "start_timeout", end_after=1500)
        d = at(recs + [R(3500, "latch"), R(3600, "unlatch")], 3700, ceiling=3)   # k=3 would wait until 4400; cap free
        self.assertTrue(d.allow)

    def test_unlatch_resets_ladder_for_a_rung_after_it(self):          # P6, fix wave 1 S1
        # Two rungs and an auth_fail before the unlatch, one rung after it. The ladder counts only the session after
        # the unlatch (k = 1: 6210 + 60), so the cap binds (3000 + 3600). Counting every session gives k = 3
        # (6210 + 900 = 7110).
        recs = [R(0, "attempt"), R(10, "net_fail"), R(3000, "attempt"), R(3010, "net_fail"),
                R(6000, "attempt"), R(6001, "auth_fail"), R(6001, "latch"), R(6100, "unlatch"),
                R(6200, "attempt"), R(6210, "net_fail")]
        d = at(recs, 6300, ceiling=3)
        self.assertEqual((d.cls, d.next_allowed - T0), ("budget_wait", 6600))

    def test_relatch_after_unlatch_writes_latch_again(self):           # P9
        recs = [R(0, "attempt"), R(1, "auth_fail"), R(1, "latch"), R(4000, "unlatch"),
                R(4100, "attempt"), R(4101, "auth_fail")]
        d = at(recs, 4200)
        self.assertEqual((d.cls, d.latch_now), ("latched", True))

    def test_default_ceiling_60th_allowed_61st_refused(self):            # D6, S1
        recs = []
        for i in range(59):
            recs += P3(i * 30, "stop", 20)                               # 30 s apart: only a ledger, not video's pace
        d = at(recs, 1800)
        self.assertEqual((d.allow, d.attempts_in_window), (True, 59))
        recs += P3(59 * 30, "stop", 20)
        d = at(recs, 1830)                                               # the spacing allows 1830
        self.assertEqual((d.allow, d.cls, d.next_allowed, d.attempts_in_window), (False, "budget_wait", T0 + 3600, 60))

    def test_ceiling_3_fourth_refused_default_allows(self):             # D6, S1
        recs = P3(0, "stop", 60) + P3(70, "stop", 60) + P3(140, "stop", 60)
        self.assertEqual(at(recs, 300, ceiling=3).next_allowed, T0 + 3600)
        self.assertTrue(at(recs, 300).allow)

    def test_lowering_counts_attempts_already_in_window(self):          # D9, S2
        recs = []
        for i in range(5):
            recs += P3(i * 120, "stop", 20)
        self.assertTrue(at(recs, 600).allow)
        self.assertEqual(at(recs, 600, ceiling=3).next_allowed, T0 + 240 + 3600)

    def test_limits_is_required(self):                                  # D8 (A2 F8): no silent default
        with self.assertRaises(TypeError):
            decide([], T0, latch_file=False)


class TestWhy(unittest.TestCase):
    """W-27 D4, D5: a why field changes nothing in T-END; spec section 5 test 4."""
    def strip(self, recs):
        return [{k: v for k, v in r.items() if k != "why"} for r in recs]

    def test_p3_stall_is_one_rung_and_resets_the_row(self):
        recs = P2(0, "start_timeout") + P2(4000, "start_timeout") + P3(8000, "output_end", 600)
        recs[-1]["why"] = "stall"
        d = at(recs, 8601)
        self.assertEqual((d.cls, d.next_allowed, d.synthetic), ("budget_wait", T0 + 8600 + 60, None))   # rung 1
        self.assertNotEqual(at(recs + P2(9000, "start_timeout"), 20000).cls, "latched")    # (no row: W-33 D2)
        self.assertEqual(d, at(self.strip(recs), 8601))

    def test_p2_stall_is_a_rung_and_does_not_latch(self):
        recs = P2(0, "start_timeout") + P2(100, "start_timeout") + P2(1000, "output_end")
        recs[-1]["why"] = "stall"
        d = at(recs, 1100)
        self.assertEqual((d.cls, d.next_allowed), ("budget_wait", T0 + 1909))
        self.assertEqual(d, at(self.strip(recs), 1100))

    def test_three_stalls_in_an_hour_hold_the_cap_as_before(self):
        recs = P3(0, "output_end", 600) + P3(1000, "session_end", 1600) + P3(2000, "output_end", 2600)
        for r, w in ((recs[3], "stall"), (recs[7], "no_video"), (recs[11], "stall")):
            r["why"] = w
        d = at(recs, 2700, ceiling=3)
        self.assertEqual((d.cls, d.attempts_in_window), ("budget_wait", 3))
        self.assertEqual(d, at(self.strip(recs), 2700, ceiling=3))


if __name__ == "__main__":
    unittest.main()
