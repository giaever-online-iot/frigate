"""W-27: the helper's stall and no-video ends (spec §5 tests 1, 2, 3, 5; D2-D5, D7)."""
import _path  # noqa: F401
import hashlib
import time
import unittest
from pathlib import Path

import fixtures
from fixtures import Helper, HelperCase, evs, rec
from frozen_d495a0c import policy as frozen_policy

FROZEN = Path(__file__).resolve().parent / "frozen_d495a0c"


def later_session(t):
    return [rec(t, "attempt"), rec(t + 2, "login_ok"), rec(t + 9, "published"), rec(t + 100, "stop", 91.0)]


def wchan(pid):
    try:
        return Path(f"/proc/{pid}/wchan").read_text()
    except OSError:
        return ""


class FrozenFixture(unittest.TestCase):
    def test_frozen_copy_is_d495a0c(self):
        self.assertEqual(hashlib.sha256((FROZEN / "policy.py").read_bytes()).hexdigest(),
                         "e0afa1857602a931676eee59426cbc0edde651024d4252ed620e964a8335341c")
        self.assertEqual(hashlib.sha256((FROZEN / "constants.py").read_bytes()).hexdigest(),
                         "f96cc0454cdb307e4b63b1cd4c2b6f521cac64e912895559d71ea0f00f0c0ef0")


class HelperW27(HelperCase):
    def test_output_stall_ends_the_session(self):                             # §5 tests 1 and 5
        stopped = self.tmp / "ff.stopped"
        h = Helper(self.tmp, "cam1", [], ffmpeg_knobs={"stop_read_after_s": 3, "stopped": stopped})   # rev 2, B1
        h.wait_ev("login_ok", 30)
        ff = h.ffmpeg_pid()
        h.wait_exit(45)
        # test 5 first (SF2b): the REAL end record, as a middle session, read by the pre-change policy
        recs = h.ledger() + later_session(time.time() + 10)
        try:
            frozen_policy.decide(recs, time.time() + 7200, latch_file=False)
        except Exception as e:                                               # noqa: BLE001
            self.fail(f"the d495a0c policy cannot read this ledger: {type(e).__name__}: {e}")
        # test 1
        self.assertEqual(h.rc, 75, h.stderr)
        end = fixtures.plain(h.new())[-1]                                   # W-34: not its logout
        self.assertEqual((end["ev"], end.get("why")), ("output_end", "stall"), h.new())
        stall_s = end["t"] - float(stopped.read_text())
        self.assertGreaterEqual(stall_s, 20.0)
        self.assertLessEqual(stall_s, 25.0)
        self.assertIn("ezviz-source cam1: output_end stall\n", h.stderr)
        self.assertFalse(fixtures.alive(ff), "ffmpeg not reaped")
        fixtures.shift_ledger(self.tmp, 2 * 3600)                             # the budget allows the next run
        nxt = Helper(self.tmp, "cam1", [], share_fake=h)
        nxt.wait_ev("attempt", 15)                                            # admitted: the session lock was free
        self.assertNotIn("busy", nxt.stderr)

    def test_sigterm_during_a_stall_is_stop_without_why(self):               # Review Focus 1: SIGTERM in poll()
        stopped = self.tmp / "ff.stopped"
        h = Helper(self.tmp, "cam1", [], ffmpeg_knobs={"stop_read_after_s": 7, "stopped": stopped})
        h.wait_ev("published", 30)
        h._until(stopped.exists, 30, "the fake ffmpeg stopped reading")
        time.sleep(5)                                    # the 64 KiB pipe fills within about a second; the stall is ~20 s away
        h.term()
        h.wait_exit(10)
        self.assertEqual(h.rc, 0, h.stderr)
        self.assertLess(h.elapsed, 5.0)
        end = fixtures.plain(h.new())[-1]                                   # W-34: not its logout
        self.assertEqual(end["ev"], "stop", h.new())
        self.assertNotIn("why", end)
        self.assertIn("ezviz-source cam1: stop\n", h.stderr)

    def test_sigterm_after_the_stall_is_classified_is_stop_without_why(self):   # plan rev 2, S1
        # The SIGTERM lands AFTER run() classified the stall (self.why is set) and before the record: in finish()'s
        # _close(), held there by the stall_close hook (a 60 s sleep; wchan hrtimer_nanosleep, measured on this laptop).
        stopped = self.tmp / "ff.stopped"
        h = Helper(self.tmp, "cam1", [], hooks="stall_close", ffmpeg_knobs={"stop_read_after_s": 7, "stopped": stopped})
        h.wait_ev("published", 30)
        h._until(stopped.exists, 30, "the fake ffmpeg stopped reading")
        t_stop = float(stopped.read_text())
        time.sleep(max(0.0, t_stop + 19 - time.time()))                      # until then the helper is in poll()
        h._until(lambda: wchan(h.proc.pid) in ("hrtimer_nanosleep", "do_nanosleep"), 15,
                 "the helper in the stall_close sleep")                       # plan deviation: either kernel's name
        self.assertEqual([r["ev"] for r in h.new()][-1], "published")         # no end record yet
        h.term()
        h.wait_exit(10)
        self.assertLess(h.elapsed, 5.0)
        self.assertEqual(h.rc, 0, h.stderr)
        end = fixtures.plain(h.new())[-1]                                   # W-34: not its logout
        self.assertEqual(end["ev"], "stop", h.new())
        self.assertNotIn("why", end)
        self.assertIn("ezviz-source cam1: stop\n", h.stderr)
        self.assertNotIn("stall", h.stderr)

    def test_no_video_in_p3_with_audio_off_ends_out_idle(self):  # §5 test 3, moved by W-37 C1 (D1: out_idle first)
        h = Helper(self.tmp, "cam1", ["--no-video-after-s", "8"])
        h.wait_ev("published", 30)
        end = h.wait_ev("session_end", 40)
        h.wait_exit(10)
        self.assertEqual(h.rc, 75, h.stderr)
        self.assertEqual(end.get("why"), "out_idle", h.new())
        gap = end["t"] - h.stats()["no_video_at"]           # the last AU is written one frame before no_video_at
        self.assertGreaterEqual(gap, 14.5, f"gap {gap:.2f} s")
        self.assertLessEqual(gap, 17.0, f"gap {gap:.2f} s")
        self.assertIn("ezviz-source cam1: session_end out_idle\n", h.stderr)

    def test_slow_consumer_with_big_idr_is_not_a_stall(self):               # §5 test 2, SF3
        big = fixtures._annexb(fixtures.hevc_nal(32, 24), fixtures.hevc_nal(33, 40), fixtures.hevc_nal(34, 12),
                               fixtures.hevc_nal(19, 140 * 1024), fixtures.hevc_nal(1, 600))
        (self.tmp / "clip.h265").write_bytes(big)                             # Helper keeps an existing clip
        import fakecam
        idr = [a for a in fakecam.access_units(fakecam.split_nals(big)) if any((n[0] >> 1) & 0x3F == 19 for n in a)]
        self.assertGreaterEqual(min(sum(len(n) for n in a) for a in idr), 128 * 1024)   # asserted before the run
        h = Helper(self.tmp, "cam1", [], ffmpeg_knobs={"read_chunk": 4096, "read_every_s": 2})
        h.wait_ev("login_ok", 30)
        time.sleep(45)
        self.assertIsNone(h.poll(), h.stderr)
        self.assertNotIn("output_end", evs(h.new()))


if __name__ == "__main__":
    unittest.main()
