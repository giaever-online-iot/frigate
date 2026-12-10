"""W-25 the per-camera sound switch ezviz.<name>.audio (plan Task 12, spec 5.7)."""
import _path  # noqa: F401
import unittest

from ezviz_source import audiokeys


class Check(unittest.TestCase):
    def test_on_and_off_are_fine(self):
        self.assertEqual(audiokeys.check({"cam1": {"audio": "on"}, "cam2": {"audio": "off", "unlatch": 5}}), [])

    def test_other_values_are_refused(self):
        for v in ("yes", "ON", "", True, 1, None, {"x": 1}):
            with self.subTest(v=v):
                self.assertEqual(audiokeys.check({"cam1": {"audio": v}}), ["ezviz.cam1.audio must be on or off"])

    def test_a_bad_name_is_refused(self):
        self.assertEqual(audiokeys.check({"Cam-1": {"audio": "on"}}), ["ezviz.Cam-1.audio: not a camera name"])

    def test_no_audio_key_is_no_problem(self):
        self.assertEqual(audiokeys.check({"cam1": {"unlatch": 5}, "cam2": "x"}), [])


class Enabled(unittest.TestCase):
    def test_sorted_names_that_are_on(self):
        cfg = {"cam2": {"audio": "on"}, "cam1": {"audio": "on"}, "cam3": {"audio": "off"}, "Bad-1": {"audio": "on"}}
        self.assertEqual(audiokeys.enabled(cfg), ["cam1", "cam2"])
