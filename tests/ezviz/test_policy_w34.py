"""W-34 D7 (the pace of a dead start at 60 s) and D1/D11/D16 (the readers ignore `st` and `logout`). Pure functions."""
import _path  # noqa: F401
import json
import unittest

from ezviz_source import ledger, limits, policy

ST = {"imp": 180, "rsa": 240, "hk": 35, "c": [[430, 6]] + [[995 + 15 * i, 4] for i in range(10)], "pk": 1890}


def rec(t, ev, dur=None, **kw):
    return dict({"t": t, "ev": ev, "dur": dur}, **kw)


def dead_starts(start_s: float, hours: float = 24) -> list:
    """Attempt times of a camera that logs in and never delivers: each start ends start_s after its attempt as
    start_timeout (a P2 end, a rung); the next attempt is the earliest time policy.decide allows after that end."""
    recs, t, times = [], 0.0, []
    while t < hours * 3600:
        times.append(t)
        recs += [rec(t, "attempt"), rec(t + 1, "login_ok"), rec(t + start_s, "start_timeout", start_s)]
        end = t + start_s
        d = policy.decide(recs, end, latch_file=False, limits=limits.DEFAULT)
        t = end if d.allow else d.next_allowed
    return times


class PaceTest(unittest.TestCase):                                         # D7
    def test_60_s_starts(self):
        times = dead_starts(60)
        self.assertEqual([round(x) for x in times if x < 3600], [0, 120, 480, 1440, 2400, 3360])
        self.assertEqual(len(times), 92)

    def test_35_s_starts_as_w33_counted(self):                              # W-33 §4's model, for comparison
        times = dead_starts(35)
        self.assertEqual([round(x) for x in times if x < 3600], [0, 95, 430, 1365, 2300, 3235])
        self.assertEqual(len(times), 94)


class ReadersIgnoreTest(unittest.TestCase):                                # D1, D11, D16
    def p3(self, a, **end_extra):
        return [rec(a, "attempt"), rec(a + 2, "login_ok"), rec(a + 9, "published"),
                rec(a + 70, "stop", 70.0, **end_extra)]

    def test_st_changes_no_decision(self):
        for recs_of in (lambda a, **k: self.p3(a, **k),
                        lambda a, **k: [rec(a, "attempt"), rec(a + 2, "login_ok"),
                                        rec(a + 60, "start_timeout", 60.0, **k)]):
            plain, with_st = recs_of(1000.0), recs_of(1000.0, st=ST)
            for now in (1061.0, 1100.0, 5000.0):
                self.assertEqual(policy.decide(plain, now, latch_file=False, limits=limits.DEFAULT),
                                 policy.decide(with_st, now, latch_file=False, limits=limits.DEFAULT))

    def test_logout_records_change_no_decision(self):                      # D11, review N5
        a = 1000.0
        base = self.p3(a) + [rec(a + 60, "attempt")]                         # stop has no ladder wait: next at +60
        late = self.p3(a) + [rec(a + 60, "attempt"), rec(a + 70.5, "logout", 0.4, res="tmo", sent=1, a=a)]
        early = self.p3(a) + [rec(a + 70.5, "logout", 0.05, res="ok", sent=1, a=a), rec(a + 60.1, "attempt")]
        for recs in (late, early):
            for now in (a + 61, a + 200, a + 7200):
                got = policy.decide(recs, now, latch_file=False, limits=limits.DEFAULT)
                want = policy.decide(base, now, latch_file=False, limits=limits.DEFAULT)
                self.assertEqual((got.allow, got.cls, got.attempts_in_window), (want.allow, want.cls, want.attempts_in_window))
        self.assertEqual(policy.phase_of_open_session(late), "P1")          # the logout does not close the new session
        self.assertIsNone(policy.phase_of_open_session(self.p3(a) + [rec(a + 70.5, "logout", 0.05, res="ok", sent=1, a=a)]))

    def test_ledger_parses_st_and_logout(self):
        recs = self.p3(1000.0, st=ST) + [rec(1070.5, "logout", 0.05, res="ok", sent=1, a=1000.0)]
        data = b"".join((json.dumps(r, separators=(",", ":")) + "\n").encode() for r in recs)
        self.assertEqual(ledger.parse(data), recs)


class RollbackTest(unittest.TestCase):                                     # D16, review N9: as W-27 pinned it
    def test_frozen_w23_policy_reads_st_and_logout_as_absent(self):
        from frozen_d495a0c import policy as frozen
        a = 1000.0
        plain = [rec(a, "attempt"), rec(a + 2, "login_ok"), rec(a + 60, "start_timeout", 60.0),
                 rec(a + 200, "attempt"), rec(a + 202, "login_ok"), rec(a + 209, "published"), rec(a + 270, "stop", 70.0)]
        marked = [dict(r, st=ST) if r["ev"] in ("start_timeout", "stop") else r for r in plain]
        marked = marked[:3] + [rec(a + 60.4, "logout", 0.3, res="tmo", sent=1, a=a)] + marked[3:] \
            + [rec(a + 270.2, "logout", 0.05, res="ok", sent=1, a=a + 200)]
        for now in (a + 100, a + 271, a + 400, a + 9000):
            self.assertEqual(frozen.decide(plain, now, latch_file=False), frozen.decide(marked, now, latch_file=False))


if __name__ == "__main__":
    unittest.main()
