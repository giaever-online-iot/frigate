import _path
import errno
import fcntl
import json
import os
import threading
import time
import unittest
from unittest import mock

from fixtures import tmpdir
from ezviz_source import ledger, limits, policy
from ezviz_source.ledger import Ledger, LedgerDamaged, LedgerIOError, parse

A = b'{"t":1,"ev":"attempt","dur":null}\n'

T0 = 1_800_000_000.0
DAY = 86400


def ev(t, e):
    return {"t": T0 + t, "ev": e, "dur": None}


def d3(t, until):
    """P2 sessions (attempt t, login_ok t+10, start_timeout t+35) while t+35 <= until, stepping t by 935."""
    recs = []
    while t + 35 <= until:
        recs += [ev(t, "attempt"), ev(t + 10, "login_ok"), {"t": T0 + t + 35, "ev": "start_timeout", "dur": 25}]
        t += 935
    return recs, t


class TestLedger(unittest.TestCase):
    def setUp(self):
        self.d = tmpdir(self)
        self.p = self.d / "cam1.ledger"

    def evs(self):
        return [r["ev"] for r in parse(self.p.read_bytes())]

    def test_roundtrip(self):
        with Ledger(self.p) as L:
            L.append({"t": 1.0, "ev": "attempt", "dur": None})
            L.append({"t": 2.0, "ev": "login_ok", "dur": None})
            self.assertEqual([r["ev"] for r in L.records()], ["attempt", "login_ok"])

    def test_torn_last_line_no_newline_is_skipped(self):
        self.assertEqual([r["ev"] for r in parse(A + b'{"t":2,"ev":"pub')], ["attempt"])

    def test_torn_last_line_bad_json_with_newline_is_skipped(self):
        self.assertEqual([r["ev"] for r in parse(A + b'{"t":2,"ev":\n')], ["attempt"])

    def test_torn_login_ok_leaves_session_in_P1(self):
        self.assertEqual(parse(A + b'{"t":2,"ev":"login_o'), [{"t": 1, "ev": "attempt", "dur": None}])

    def test_next_append_starts_on_a_new_line(self):
        self.p.write_bytes(A + b'{"t":2,"ev":"lo')
        with Ledger(self.p) as L:
            L.append({"t": 3, "ev": "net_fail", "dur": 2, "syn": True})
        self.assertEqual(self.p.read_bytes().count(b"\n"), 2)
        self.assertEqual(self.evs(), ["attempt", "net_fail"])

    def test_newline_terminated_torn_last_line_is_dropped_before_append(self):    # C7
        self.p.write_bytes(A + b'{"t":2,"ev":\n')
        with Ledger(self.p) as L:
            L.append({"t": 3, "ev": "net_fail", "dur": 2, "syn": True})
            self.assertEqual([r["ev"] for r in L.records()], ["attempt", "net_fail"])
        self.assertEqual(self.evs(), ["attempt", "net_fail"])

    def test_append_never_erases_mid_file_damage(self):    # C7, P8
        self.p.write_bytes(A + b"bad\n" + b'{"t":2,"ev')
        with Ledger(self.p) as L:
            L.append({"t": 3, "ev": "net_fail", "dur": 2, "syn": True})
            with self.assertRaises(LedgerDamaged):
                L.records()

    def test_mid_file_damage_is_reported(self):
        with self.assertRaises(LedgerDamaged):
            parse(A + b"garbage\n" + b'{"t":3,"ev":"stop","dur":2}\n')

    def test_non_numeric_t_mid_file_is_damage(self):
        with self.assertRaises(LedgerDamaged):
            parse(b'{"t":"x","ev":"attempt"}\n' + A)

    def test_file_mode_0600_and_append_fsyncs_file_and_dir(self):
        with mock.patch.object(ledger.os, "fsync", wraps=os.fsync) as fs:
            with Ledger(self.p) as L:
                L.append({"t": 1.0, "ev": "attempt", "dur": None})
            self.assertEqual(fs.call_count, 2)
        self.assertEqual(self.p.stat().st_mode & 0o777, 0o600)

    def test_append_oserror_becomes_ledgerioerror(self):
        with Ledger(self.p) as L:
            with mock.patch.object(ledger.os, "write", side_effect=OSError(errno.ENOSPC, "full")):
                with self.assertRaises(LedgerIOError):
                    L.append({"t": 1.0, "ev": "attempt", "dur": None})

    def test_trim_keeps_last_7_days_and_the_last_unlatch(self):
        now, day = 2_000_000_000.0, 86400
        self.p.write_bytes(b"".join(b'{"t":%d,"ev":"stop","dur":null}\n' % (now - n * day) for n in (9, 8, 6)))
        with Ledger(self.p) as L:
            L.trim(now)
        self.assertEqual([r["t"] for r in parse(self.p.read_bytes())], [now - 6 * day])
        self.p.write_bytes(b"".join(b'{"t":%d,"ev":"%s","dur":null}\n' % (now - n * day, e)
                                    for n, e in ((10, b"unlatch"), (9, b"stop"), (8, b"unlatch"), (6, b"stop"))))
        with Ledger(self.p) as L:
            L.trim(now)
        self.assertEqual([(r["ev"], r["t"]) for r in parse(self.p.read_bytes())],
                         [("unlatch", now - 8 * day), ("stop", now - 6 * day)])

    def test_lock_excludes_second_holder(self):
        with Ledger(self.p):
            fd = os.open(self.p, os.O_RDWR)
            try:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                os.close(fd)

    def test_waiter_on_a_trimmed_file_appends_to_the_new_file(self):    # SF12
        now = 2_000_000_000.0
        self.p.write_bytes(b'{"t":%d,"ev":"stop","dur":null}\n' % (now - 9 * 86400) + A)
        done = threading.Event()

        def unlatcher():
            with Ledger(self.p) as L:                 # blocks until the trimmer releases
                L.append({"t": now, "ev": "unlatch", "dur": None})
            done.set()
        with Ledger(self.p) as L:
            th = threading.Thread(target=unlatcher)
            th.start()
            time.sleep(0.3)
            self.assertFalse(done.is_set())
            L.trim(now)                                # replaces the file: the waiter holds the old inode
        th.join(5)
        self.assertEqual(self.evs(), ["unlatch"])

    def test_symlinked_ledger_refused(self):
        os.symlink(self.d / "elsewhere", self.p)
        with self.assertRaises(LedgerIOError):
            with Ledger(self.p):
                pass


class TestTrimD15(unittest.TestCase):          # D15, D11, S1: through the real Ledger.trim on a file
    def check(self, recs, now, kept_len, has_unlatch):
        p = tmpdir(self) / "cam1.ledger"
        p.write_bytes(b"".join((json.dumps(r) + "\n").encode() for r in recs))
        before = policy.decide(recs, now, latch_file=False, limits=limits.DEFAULT)
        with Ledger(p) as L:
            L.trim(now)
        after = parse(p.read_bytes())
        self.assertEqual(policy.decide(after, now, latch_file=False, limits=limits.DEFAULT), before)
        self.assertEqual((len(after), any(r["ev"] == "unlatch" for r in after)), (kept_len, has_unlatch))
        lu = ledger.last_unlatch_index(after)
        self.assertTrue(all(r["t"] >= now - 7 * DAY for i, r in enumerate(after) if i != lu))
        return before, after

    def test_30_day_p2_no_unlatch(self):           # 30 days of P2: 8319 records -> 1941
        recs, _ = d3(0, 30 * DAY); self.check(recs, T0 + 30 * DAY, 1941, False)

    def test_old_auth_and_unlatch_on_day_1(self):  # 8311 -> 1942
        a, t = d3(0, DAY)
        recs = a + [ev(t, "attempt"), ev(t + 1, "auth_fail"), ev(t + 1, "latch"), ev(t + 3600, "unlatch")]
        recs += d3(t + 3700, 30 * DAY)[0]
        self.check(recs, T0 + 30 * DAY, 1942, True)

    def test_cut_between_auth_on_day_20_and_unlatch_on_day_26(self):   # 6661 -> 1111
        a, t = d3(0, 20 * DAY)
        recs = a + [ev(t, "attempt"), ev(t + 1, "auth_fail"), ev(t + 1, "latch"), ev(26 * DAY, "unlatch")]
        recs += d3(26 * DAY + 100, 30 * DAY)[0]
        self.check(recs, T0 + 30 * DAY, 1111, True)

    def test_clock_behind_unlatch_stamped_before_its_auth_fail(self):  # R1: 7471 -> 1936, not latched
        now = 27 * DAY - 3600
        a, _ = d3(0, 20 * DAY)
        recs = a + [ev(20 * DAY, "attempt"), ev(20 * DAY + 1, "auth_fail"), ev(20 * DAY + 1, "latch"),
                    ev(11 * DAY, "unlatch")]                           # written after, stamped day 11
        recs += d3(20 * DAY + 3600, now - 1)[0]
        before, after = self.check(recs, T0 + now, 1936, True)
        self.assertEqual(before.cls, "budget_wait")
        self.assertIn("auth_fail", [r["ev"] for r in after])           # F1: a cleared auth_fail is kept by t

    def test_old_auth_fail_without_unlatch_trimmed_latch_file_holds(self):
        p = tmpdir(self) / "cam1.ledger"
        p.write_bytes(b"".join((json.dumps(ev(t, e)) + "\n").encode() for t, e in ((0, "attempt"), (1, "auth_fail"), (1, "latch"))))
        with Ledger(p) as L:
            L.trim(T0 + 9 * DAY)
        self.assertEqual(parse(p.read_bytes()), [])
        self.assertEqual(policy.decide([], T0 + 9 * DAY, latch_file=True, limits=limits.DEFAULT).cls, "latched")


if __name__ == "__main__":
    unittest.main()
