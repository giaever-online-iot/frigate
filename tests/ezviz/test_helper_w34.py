"""W-34: the start timeline on the end record (D1-D3) and the clean logout (D8-D11), with real helper runs."""
import _path  # noqa: F401
import sys
import unittest

from fixtures import Helper, HelperCase
from ezviz_source import main

ENDS = ("stop", "start_timeout", "session_end", "output_end", "net_fail", "auth_fail")


class StOnEndRecord(HelperCase):
    def end_of(self, h):
        return next(r for r in h.new() if r["ev"] in ENDS)

    def test_normal_start_writes_st_with_11_calls(self):                 # D1, D2, R1; mutations 1 and 3
        h = Helper(self.tmp, "cam1", [], ffmpeg_knobs={"progress_after_s": 0.3})
        h.wait_ev("published", 30)
        h.term()
        h.wait_exit(10)
        end = self.end_of(h)
        self.assertEqual((end["ev"], set(end)), ("stop", {"t", "ev", "dur", "st"}), end)   # st, never a why
        st = end["st"]
        self.assertEqual(len(st["c"]), 11, st)                           # the login + the plan's 10 steps
        for k in ("imp", "rsa", "hk", "pk", "idr", "out"):
            self.assertIn(k, st)
        self.assertNotIn("fx", st)
        self.assertGreater(st["imp"], 0, st)          # (rev 2, C2) the time base is the attempt: the import takes time
        starts = [p[0] for p in st["c"]]
        self.assertEqual(starts, sorted(starts))
        self.assertTrue(all(p[1] >= 0 for p in st["c"]), st)
        self.assertLess(st["imp"], starts[0])
        self.assertLessEqual(starts[-1], st["pk"])
        self.assertLessEqual(st["pk"], st["idr"])
        print(f"evidence - normal start st: {st}", file=sys.stderr)

    def test_call_2_starts_after_the_login_ok_hook(self):                # (rev 2, C1) D2, N3; mutant N3
        h = Helper(self.tmp, "cam1", [], hooks="pause_login_ok")           # the hook sleeps 2 s before login_ok
        h.wait_ev("published", 30)
        h.term()
        h.wait_exit(10)
        st = self.end_of(h)["st"]
        self.assertGreaterEqual(st["hk"], 2000, st)                       # the pause is the hook's duration...
        self.assertLess(st["c"][2][0] - st["c"][1][0], 1000, st)          # ...and not in call 2's start

    def test_push_and_exit_marks(self):                                    # D5: out, then fx on an ffmpeg exit
        h = Helper(self.tmp, "cam1", [], ffmpeg_knobs={"progress_after_s": 0.3, "exit_after_s": 9})
        h.wait_exit(40)
        end = self.end_of(h)
        self.assertEqual(end["ev"], "output_end")
        st = end["st"]
        self.assertLessEqual(st["idr"], st["out"])
        self.assertLess(st["out"], st["fx"])

    def test_a_raising_builder_keeps_the_end_record(self):              # D3 and its mutation
        h = Helper(self.tmp, "cam1", [], hooks="raise_st")
        h.wait_ev("published", 30)
        h.term()
        h.wait_exit(10)
        self.assertEqual(h.rc, 0)
        end = self.end_of(h)
        self.assertEqual((end["ev"], set(end)), ("stop", {"t", "ev", "dur"}), end)

    def test_rejected_login_st_has_one_call(self):                       # D1: every end the helper writes
        h = Helper(self.tmp, "cam1", ["--reject"])
        h.wait_exit(30)
        end = self.end_of(h)
        self.assertEqual(end["ev"], "auth_fail")
        self.assertEqual(len(end["st"]["c"]), 1)
        self.assertNotIn("pk", end["st"])


class StBuilder(unittest.TestCase):
    def test_a_bad_mark_gives_no_st(self):                                # D3: the record never depends on st
        h = main.Helper("cam1", "rtsp://127.0.0.1:1/x")
        h.tl.start()
        h.tl._marks["pk"] = "not a number"
        self.assertIsNone(h._st())


if __name__ == "__main__":
    unittest.main()
