"""W-34: the start timeline on the end record (D1-D3) and the clean logout (D8-D11), with real helper runs."""
import _path  # noqa: F401
import os
import subprocess
import sys
import time
import unittest

import fixtures  # noqa: F401
from fixtures import Helper, HelperCase, evs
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
        self.assertEqual((end["ev"], set(end)), ("stop", {"t", "ev", "dur", "st", "net", "vid"}), end)   # st, never a why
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
        # frame>0 only 0.3 s after ffmpeg's first input byte, which is the first IDR (final review M1: not from spawn)
        h = Helper(self.tmp, "cam1", [],
                   ffmpeg_knobs={"progress_after_s": 0.3, "progress_from_input": 1, "exit_after_s": 9})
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
        self.assertEqual((end["ev"], set(end)), ("stop", {"t", "ev", "dur", "net", "vid"}), end)

    def test_rejected_login_st_has_one_call(self):                       # D1: every end the helper writes
        h = Helper(self.tmp, "cam1", ["--reject"])
        h.wait_exit(30)
        end = self.end_of(h)
        self.assertEqual(end["ev"], "auth_fail")
        self.assertEqual(len(end["st"]["c"]), 1)
        self.assertNotIn("pk", end["st"])


def logout_of(recs):
    return [r for r in recs if r["ev"] == "logout"]


class LogoutRuns(HelperCase):                                               # D8, D9, D11 with the real helper
    def test_stop_logs_out_once_after_the_end(self):                     # D9 order; mutations 6 and 10
        h = Helper(self.tmp, "cam1", [])
        h.wait_ev("published", 30)
        h.term()
        h.wait_exit(10)
        recs = h.new()
        self.assertEqual(evs(recs, logout=True)[-2:], ["stop", "logout"], recs)
        (lo,) = logout_of(recs)
        self.assertEqual((lo["res"], lo["sent"], lo["a"]), ("ok", 1, recs[0]["t"]))
        self.assertEqual(set(lo), {"t", "ev", "dur", "res", "sent", "a"})
        self.assertEqual((h.stats()["logouts"], h.stats()["logins_ok"]), (1, 1))
        self.assertEqual(h.rc, 0)
        self.assertEqual(evs(recs), ["attempt", "login_ok", "published", "stop"])   # the default leaves it out

    def test_stop_logs_out_when_go2rtc_is_gone(self):                    # D9: a go2rtc unit restart (S15)
        """go2rtc gone first: the helper's stderr pipe has no reader, so the end line's write fails (EPIPE).
        The end record stands, and the logout still goes out after it (the dry run's W5 found it missing)."""
        h = Helper(self.tmp, "cam1", [], start=False)
        r, w = os.pipe()
        h._out_path = h._err_path = self.tmp / "helper-gone.err"
        h._err_path.write_bytes(b"")
        h.t0 = time.monotonic()
        h.proc = subprocess.Popen(h.argv, env=h.env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=w,
                                  start_new_session=True)
        os.close(w)
        h.pid = h.pgid = h.proc.pid
        h.wait_ev("published", 30)
        os.close(r)                                                      # go2rtc, the reader, is gone
        h.term()
        h.wait_exit(10)
        recs = h.new()
        self.assertEqual(evs(recs, logout=True)[-2:], ["stop", "logout"], recs)
        self.assertEqual(logout_of(recs)[0]["res"], "ok")
        self.assertEqual(h.stats()["logouts"], 1)

    def test_p1_ends_send_no_logout(self):                                # D9; mutation 9
        for args in (["--reject"], ["--silent-before-challenge"]):
            with self.subTest(args=args):
                h = Helper(self.tmp / args[0][2:], "cam1", args)
                if args == ["--reject"]:
                    h.wait_exit(30)
                else:
                    h.wait_stats(lambda s: s.get("connects", 0) >= 1, 30)
                    h.term()
                    h.wait_exit(10)
                self.assertEqual(logout_of(h.new()), [], h.new())
                self.assertEqual((h.stats()["logouts"], h.stats()["connects"]), (0, 1))

    def test_p1_with_a_live_login_logs_out(self):                         # D9: SIGTERM between login() and call 2
        h = Helper(self.tmp, "cam1", [], hooks="pause_call2")
        h.wait_stats(lambda s: s.get("logins_ok") == 1, 30)
        h.term()
        h.wait_exit(10)
        recs = h.new()
        self.assertEqual(evs(recs, logout=True), ["attempt", "net_fail", "logout"], recs)
        self.assertEqual(logout_of(recs)[0]["res"], "ok")
        self.assertEqual(h.stats()["logouts"], 1)

    def test_no_media_is_session_end_then_logout(self):                   # D14 --no-media
        h = Helper(self.tmp, "cam1", ["--no-media"])
        h.wait_exit(40)
        recs = h.new()
        self.assertEqual(evs(recs, logout=True)[-2:], ["session_end", "logout"], recs)
        end = recs[-2]
        self.assertEqual(len(end["st"]["c"]), 11)
        self.assertNotIn("pk", end["st"])
        self.assertGreaterEqual(end["dur"] - end["st"]["c"][-1][0] / 1000, 9.5)   # the 10 s media read

    def test_slow_steps_term_in_p2_is_start_timeout_then_logout(self):    # D14 slow start, shortened (8 s -> 2 s)
        h = Helper(self.tmp, "cam1", ["--slow-steps-s", "2"])
        h.wait_ev("login_ok", 30)
        time.sleep(5)
        h.term()
        h.wait_exit(10)
        recs = h.new()
        self.assertEqual(evs(recs, logout=True)[-2:], ["start_timeout", "logout"], recs)
        st = recs[-2]["st"]
        self.assertLess(len(st["c"]), 11)
        self.assertNotIn("pk", st)
        gaps = [b[0] - a[0] for a, b in zip(st["c"][1:], st["c"][2:])]
        self.assertTrue(all(g >= 1900 for g in gaps), st)

    def test_each_logout_mode_is_recorded(self):                          # D11 through the helper
        for flag, res in (("--logout-nak", "nak"), ("--logout-close", "err")):
            with self.subTest(flag=flag):
                h = Helper(self.tmp / flag[2:], "cam1", [flag])
                h.wait_ev("published", 30)
                h.term()
                h.wait_exit(10)
                self.assertEqual(logout_of(h.new())[0]["res"], res)


class LogoutTiming(HelperCase):                                            # D10, review S1: 20 runs in P2 and P3
    RUNS = 20

    def run_one(self, d, args, wait_ev):
        h = Helper(d, "cam1", ["--logout-silent"] + args)
        h.wait_ev(wait_ev, 30)
        # P2: after the media step began, past ffmpeg's spawn. A SIGTERM inside the spawn's at-fork handler is lost
        # (pre-existing on W-23/W-25, logged as a W-34 follow-up), and this battery measures the logout, not that.
        h.wait_stats(lambda s: s.get("media_sessions") == 1, 30)
        h.term()
        h.wait_exit(10)
        recs = h.new()
        blob = h.ledger_path.read_bytes() + h.stderr.encode()             # S14 (card): no camera value anywhere
        for v in (fixtures.SERIAL, fixtures.CODE, "127.0.0.1", f":{h.cam_port}"):
            self.assertNotIn(v.encode(), blob, v)
        ends = [r["ev"] for r in recs if r["ev"] in ("start_timeout", "stop")]
        los = logout_of(recs)
        return h.elapsed, h.rc, ends, [lo["res"] for lo in los]

    def check(self, label, args, wait_ev, end_ev):
        worst = 0.0
        for i in range(self.RUNS):
            el, rc, ends, res = self.run_one(self.tmp / f"{label}{i}", args, wait_ev)
            worst = max(worst, el)
            self.assertLessEqual(el, 4.5, (i, el))
            self.assertEqual((rc, ends), (0, [end_ev]), (i, rc, ends, res))
            self.assertEqual(len(res), 1, (i, res))
            self.assertIn(res[0], ("tmo", "skip"), (i, res))
        print(f"evidence - D10 {label}: {self.RUNS} runs, worst exit {worst:.2f} s after SIGTERM, rc 0, logout tmo/skip",
              file=sys.stderr)

    def test_p2_sigterm_with_a_silent_logout(self):
        self.check("p2-", ["--no-media"], "login_ok", "start_timeout")

    def test_p3_sigterm_with_a_silent_logout(self):
        self.check("p3-", [], "published", "stop")


class AlarmBudget(HelperCase):                                             # D10 through the helper (final review I1)
    """The SIGTERM arms alarm(4); the logout gets min(1.5, remaining - 1.5) of it, and skips under 0.25 s."""

    def run_p3(self, hooks):
        h = Helper(self.tmp, "cam1", ["--logout-silent"], hooks=hooks)
        h.wait_ev("published", 30)
        h.term()
        h.wait_exit(10)
        return h, h.new()

    def test_a_late_logout_gets_what_the_alarm_leaves(self):
        h, recs = self.run_p3("pause_end")                                # 2.0 s before the end's section: rem ~2.0
        self.assertEqual(evs(recs, logout=True)[-2:], ["stop", "logout"], recs)
        (lo,) = logout_of(recs)
        self.assertEqual((h.rc, lo["res"], lo["sent"]), (0, "tmo", 1), (h.rc, lo))
        self.assertLess(lo["dur"], 1.0, lo)                               # ~0.5 s, not LOGOUT_S's 1.5
        self.assertLess(h.elapsed, 4.5, h.elapsed)
        print(f"evidence - D10 alarm budget: logout dur {lo['dur']} s, exit {h.elapsed:.2f} s after SIGTERM",
              file=sys.stderr)

    def test_no_budget_left_is_skip(self):
        h, recs = self.run_p3("pause_close,pause_end")                    # 1.0 + 2.0 s: rem ~1.0, under 1.75
        self.assertEqual(evs(recs, logout=True)[-2:], ["stop", "logout"], recs)
        (lo,) = logout_of(recs)
        self.assertEqual((h.rc, lo["res"], lo["sent"]), (0, "skip", 0), (h.rc, lo))
        self.assertEqual(h.stats()["logouts"], 0)                         # no frame reached the camera
        self.assertLess(h.elapsed, 4.5, h.elapsed)
        print(f"evidence - D10 skip: exit {h.elapsed:.2f} s after SIGTERM", file=sys.stderr)


class Budget(unittest.TestCase):                                           # D10 arithmetic
    def test_logout_budget(self):
        self.assertEqual(main.logout_budget(0.0), 1.5)                   # no alarm armed
        self.assertEqual(main.logout_budget(4.0), 1.5)
        self.assertAlmostEqual(main.logout_budget(2.5), 1.0)
        self.assertAlmostEqual(main.logout_budget(1.75), 0.25)
        self.assertIsNone(main.logout_budget(1.7))                       # under 0.25 s: skip
        self.assertIsNone(main.logout_budget(0.5))


class EvsDefault(unittest.TestCase):                                       # D14 (rev 2, S6)
    def test_evs_leaves_logout_out_unless_asked(self):
        recs = [{"ev": "attempt"}, {"ev": "stop"}, {"ev": "logout"}]
        self.assertEqual(evs(recs), ["attempt", "stop"])
        self.assertEqual(evs(recs, logout=True), ["attempt", "stop", "logout"])


class StBuilder(unittest.TestCase):
    def test_a_bad_mark_gives_no_st(self):                                # D3: the record never depends on st
        h = main.Helper("cam1", "rtsp://127.0.0.1:1/x")
        h.tl.start()
        h.tl._marks["pk"] = "not a number"
        self.assertIsNone(h._st())


if __name__ == "__main__":
    unittest.main()
