"""W-34 D1-D4: the start timeline (`st`) builder, without a camera."""
import _path  # noqa: F401
import json
import threading
import unittest

from ezviz_source import constants as C
from ezviz_source import timeline


class Clock:
    def __init__(self, t: float = 100.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


class TimelineTest(unittest.TestCase):
    def tl(self):
        clk = Clock()
        t = timeline.Timeline(now=clk)
        t.start()
        return t, clk

    def test_marks_are_ms_since_the_attempt(self):                       # D2
        t, clk = self.tl()
        clk.t += 0.18
        t.mark("imp")
        t.dur("rsa", 0.2404)
        t.at("pk", 101.89)
        self.assertEqual(t.build(), {"imp": 180, "rsa": 240, "pk": 1890})

    def test_first_mark_wins_and_unknown_time_is_ignored(self):
        t, clk = self.tl()
        t.at("idr", 101.0)
        t.at("idr", 102.0)
        t.at("out", None)
        self.assertEqual(t.build(), {"idr": 1000})

    def test_no_marks_before_start(self):
        t = timeline.Timeline(now=Clock())
        t.mark("imp")
        t.call(100.0, 0.005)
        self.assertIsNone(t.build())

    def test_calls_in_order_with_a_failed_connect(self):                 # D2: connect_ms -1 when it raised
        t, clk = self.tl()
        t.call(100.430, 0.0061)
        t.call(100.995, None)
        self.assertEqual(t.build(), {"c": [[430, 6], [995, -1]]})

    def test_key_order_is_fixed(self):
        t, clk = self.tl()
        t.at("fx", 105.0)
        t.call(100.5, 0.001)
        t.dur("hk", 0.035)
        t.mark("imp")
        self.assertEqual(list(t.build()), ["imp", "hk", "c", "fx"])

    def test_clamp_out_of_range_values(self):                            # D4, review S7: above 600000 and below 0
        t, clk = self.tl()
        t.dur("rsa", 9999.0)                                             # 9 999 000 ms
        t.dur("hk", -0.5)
        t.at("pk", 99.0)                                                 # before the attempt: -1000 ms
        t.at("idr", 100.0 + 700.0)                                       # 700 000 ms
        t.call(100.0 + 900.0, 650.0)
        t.call(50.0, -1.0)
        st = t.build()
        self.assertEqual((st["rsa"], st["hk"], st["pk"], st["idr"]), (C.ST_MAX_MS, 0, 0, C.ST_MAX_MS))
        self.assertEqual(st["c"], [[C.ST_MAX_MS, C.ST_MAX_MS], [0, 0]])
        self.assertEqual(C.ST_MAX_MS, 600000)

    def test_at_most_12_calls(self):                                      # D4, R1: 11 + one lazy reconnect
        t, clk = self.tl()
        for i in range(15):
            t.call(100.0 + i, 0.001)
        self.assertEqual(len(t.build()["c"]), 12)
        self.assertEqual(C.ST_MAX_CALLS, 12)

    def test_worst_case_fits_384_bytes(self):                             # D4
        t, clk = self.tl()
        for k in ("imp", "pk", "idr", "out", "fx"):
            t.at(k, 100.0 + 9999.0)
        for k in ("rsa", "hk"):
            t.dur(k, 9999.0)
        for i in range(12):
            t.call(100.0 + 9999.0, 9999.0)
        n = len(json.dumps(t.build(), separators=(",", ":")))
        print(f"evidence - st at the clamp, 12 pairs: {n} bytes", file=__import__("sys").stderr)
        self.assertLessEqual(n, C.ST_MAX_BYTES)
        self.assertEqual(C.ST_MAX_BYTES, 384)

    def test_only_fixed_keys_and_integers(self):                          # D1 privacy, by construction
        t, clk = self.tl()
        for k in ("imp", "pk", "idr", "out", "fx"):
            t.mark(k)
        for k in ("rsa", "hk"):
            t.dur(k, 0.01)
        t.call(100.0, 0.001)
        st = t.build()
        self.assertLessEqual(set(st), set(timeline.KEYS))
        flat = [v for k, v in st.items() if k != "c"] + [x for p in st["c"] for x in p]
        self.assertTrue(all(type(v) is int for v in flat), st)

    def test_calls_from_two_threads(self):                                # the keepalive thread may call the factory
        t, clk = self.tl()
        ths = [threading.Thread(target=lambda: [t.call(100.0, 0.001) for _ in range(50)]) for _ in range(4)]
        for th in ths:
            th.start()
        for th in ths:
            th.join()
        self.assertEqual(len(t.build()["c"]), 12)


if __name__ == "__main__":
    unittest.main()
