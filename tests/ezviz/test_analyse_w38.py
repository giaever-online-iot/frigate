"""W-38 §3: the E7 rule as analyse.py [L] applies it, on hand-written session lists."""
import _path
import importlib.util
import unittest

_spec = importlib.util.spec_from_file_location("w38_analyse", _path.REPO / "docs" / "w38" / "analyse.py")
an = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(an)


def row(starved, fps=25.0, kg=2000, sk=0, band=2, mins=60.0):
    return {"starved": starved, "mins": mins, "au": int(fps * mins * 60), "kg": kg, "sk": sk, "band": band}


FED = [row(False) for _ in range(3)]


class E7Rule(unittest.TestCase):
    def out(self, rows):
        return an.e7_rule(rows)["outcome"]

    def test_one_case_per_row(self):
        self.assertEqual(self.out(FED + [row(True, sk=120)] * 3), "packet gaps")
        self.assertEqual(self.out(FED + [row(True, kg=30000)] * 3), "long keyframe gaps")
        self.assertEqual(self.out(FED + [row(True, fps=10)] * 3), "fewer frames")
        self.assertEqual(self.out(FED + [row(True)] * 3), "downstream")

    def test_night_case_is_a_keyframe_gap_not_fewer_frames(self):          # R12: kg before the frame rate
        fed = [row(False, band=0) for _ in range(3)]
        self.assertEqual(self.out(fed + [row(True, fps=12.5, kg=30000, band=0)] * 3), "long keyframe gaps")

    def test_frame_rate_compares_within_the_band(self):
        fed = [row(False, fps=12.5, band=0) for _ in range(3)] + [row(False, band=1) for _ in range(3)]
        self.assertEqual(self.out(fed + [row(True, fps=12.5, band=0)] * 3), "downstream")

    def test_too_few_fed_in_the_band_is_undecided(self):
        self.assertEqual(self.out(FED + [row(True, fps=10, band=0)] * 3), "undecided")

    def test_controls(self):
        noisy = [row(False, sk=12) for _ in range(3)]                      # 0.2 a minute
        self.assertEqual(self.out(noisy + [row(True, sk=120)] * 3), "undecided")
        long_fed = [row(False, kg=30000), row(False, kg=30000), row(False)]
        self.assertEqual(self.out(long_fed + [row(True, kg=30000)] * 3), "undecided")

    def test_split_and_too_few(self):
        self.assertEqual(self.out(FED + [row(True, sk=120)] * 2 + [row(True)] * 2), "undecided")
        self.assertEqual(self.out(FED + [row(True, sk=120)] * 2), "too few")

    def test_the_share_is_two_thirds(self):                               # spec §3: at least 2/3, so 3 of 5 is not enough
        gaps, plain = row(True, sk=120), row(True)
        self.assertEqual(self.out(FED + [gaps] * 3 + [plain] * 2), "undecided")
        self.assertEqual(self.out(FED + [gaps] * 4 + [plain] * 2), "packet gaps")      # exactly 2/3

    def test_one_skipped_packet_a_minute_is_a_packet_gap(self):          # spec §3 row 1: 1 a minute or more
        self.assertEqual(self.out(FED + [row(True, sk=60)] * 3), "packet gaps")
        self.assertEqual(self.out(FED + [row(True, sk=59)] * 3), "downstream")

    def test_band_holds_most_of_the_time(self):                          # n13: 12-20 13:38Z for 3.3 h
        pub = an.T("2026-12-20T13:38:00Z")
        self.assertEqual(an.band(pub, pub + 3.3 * 3600), 1)
        self.assertEqual(an.band(an.T("2026-12-20T23:00:00Z"), an.T("2026-12-21T03:00:00Z")), 0)


class VidRow(unittest.TestCase):
    PUB = an.T("2026-12-20T13:38:00Z")

    def ses(self, **vid_over):
        vid = {"au": 90000, "idr": 40, "kg": 2000, "sk": 3, "dr": 0}
        vid.update(vid_over)
        return {"published": self.PUB, "end": {"t": self.PUB + 3600, "vid": vid}}

    def test_valid_vid_makes_a_row(self):
        r = an.vid_row(self.ses(), 1.5)
        self.assertEqual(r, {"starved": True, "mins": 60.0, "au": 90000, "kg": 2000, "sk": 3, "band": 1})
        self.assertFalse(an.vid_row(self.ses(), 0.5)["starved"])

    def test_invalid_vid_or_rate_makes_none(self):
        self.assertIsNone(an.vid_row(self.ses(), None))
        self.assertIsNone(an.vid_row(self.ses(kg=True), 1.5))
        self.assertIsNone(an.vid_row(self.ses(kg=2000.0), 1.5))
        self.assertIsNone(an.vid_row(self.ses(extra=1), 1.5))
        bad = self.ses()
        del bad["end"]["vid"]["dr"]
        self.assertIsNone(an.vid_row(bad, 1.5))
        bad["end"]["vid"] = [1, 2, 3, 4, 5]
        self.assertIsNone(an.vid_row(bad, 1.5))
        bad["end"] = None
        self.assertIsNone(an.vid_row(bad, 1.5))


if __name__ == "__main__":
    unittest.main()
