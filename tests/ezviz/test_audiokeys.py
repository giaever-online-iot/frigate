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
        self.assertEqual(audiokeys.check({"Cam-1": {"audio": "on"}}), ["ezviz.'Cam-1'.audio: not a camera name"])

    def test_a_bad_name_is_printed_with_repr_not_verbatim(self):    # branch review item 12: no raw control bytes
        out = audiokeys.check({"a\nb\x1b[31m": {"audio": "on"}})
        self.assertEqual(out, ["ezviz.'a\\nb\\x1b[31m'.audio: not a camera name"])
        self.assertNotIn("\n", out[0])
        self.assertNotIn("\x1b", out[0])

    def test_no_audio_key_is_no_problem(self):
        self.assertEqual(audiokeys.check({"cam1": {"unlatch": 5}, "cam2": "x"}), [])


class Enabled(unittest.TestCase):
    def test_sorted_names_that_are_on(self):
        cfg = {"cam2": {"audio": "on"}, "cam1": {"audio": "on"}, "cam3": {"audio": "off"}, "Bad-1": {"audio": "on"}}
        self.assertEqual(audiokeys.enabled(cfg), ["cam1", "cam2"])


import io
import json
import subprocess
from contextlib import redirect_stdout
from unittest import mock


def _cp(rc=0, out="", err=""):
    return subprocess.CompletedProcess(["snapctl"], rc, out, err)


def _main(arg, cp=None, exc=None):
    buf = io.StringIO()
    with mock.patch.object(audiokeys.subprocess, "run", side_effect=exc, return_value=cp), redirect_stdout(buf):
        rc = audiokeys.main([arg])
    return rc, buf.getvalue()


UNSET = _cp(1, "", 'error: snap "frigate" has no "ezviz" configuration option\n')


class EnabledCli(unittest.TestCase):
    def test_valid_answer_prints_names(self):
        ans = json.dumps({"ezviz": {"cam2": {"audio": "on"}, "cam1": {"audio": "on"}, "cam3": {"audio": "off"}}})
        self.assertEqual(_main("enabled", _cp(0, ans)), (0, "cam1,cam2"))

    def test_unset_key_is_empty_and_ok(self):
        self.assertEqual(_main("enabled", UNSET), (0, ""))

    def test_other_nonzero_is_1(self):
        self.assertEqual(_main("enabled", _cp(1, "", "error: boom"))[0], 1)

    def test_garbage_stdout_is_1(self):
        self.assertEqual(_main("enabled", _cp(0, "not json"))[0], 1)

    def test_missing_binary_is_1(self):
        self.assertEqual(_main("enabled", exc=FileNotFoundError("snapctl"))[0], 1)

    def test_non_object_answers_are_1(self):
        for ans in ('[1]', '"x"', '{"ezviz": [1]}', '{"ezviz": "x"}'):
            with self.subTest(ans=ans):
                self.assertEqual(_main("enabled", _cp(0, ans))[0], 1)


class CheckCli(unittest.TestCase):
    def test_problem_is_printed_and_exit_1(self):
        ans = json.dumps({"ezviz": {"cam1": {"audio": "yes"}}})
        self.assertEqual(_main("check", _cp(0, ans)), (1, "configure: ezviz.cam1.audio must be on or off\n"))

    def test_note_when_an_audio_key_is_set(self):
        ans = json.dumps({"ezviz": {"cam1": {"audio": "off"}}})
        self.assertEqual(_main("check", _cp(0, ans)),
                         (0, "configure: ezviz audio takes effect at the next go2rtc start "
                             "(a restart, a refresh or a reboot)\n"))

    def test_no_audio_key_is_silent(self):
        self.assertEqual(_main("check", _cp(0, json.dumps({"ezviz": {"cam1": {"unlatch": 5}}}))), (0, ""))

    def test_unset_nonzero_and_non_object_read_as_empty(self):
        for cp in (UNSET, _cp(1, "", "x"), _cp(0, "[1]"), _cp(0, "garbage")):
            with self.subTest(cp=cp):
                self.assertEqual(_main("check", cp), (0, ""))


class UnsetShapes(unittest.TestCase):
    """Every shape of an unset ezviz key reads as no camera (round 2)."""

    def _both(self, cp):
        self.assertEqual(_main("enabled", cp), (0, ""))
        self.assertEqual(_main("check", cp), (0, ""))

    def test_shape2_rc0_empty_stdout(self):
        for out in ("", "  \n"):
            with self.subTest(out=out):
                self._both(_cp(0, out))

    def test_shape3_rc0_empty_object(self):
        self._both(_cp(0, "{}"))

    def test_shape4_ezviz_empty_or_null(self):
        for out in ('{"ezviz": {}}', '{"ezviz": null}'):
            with self.subTest(out=out):
                self._both(_cp(0, out))

    def test_falsy_non_objects_are_errors(self):
        for out in ('{"ezviz": 0}', '{"ezviz": false}', '{"ezviz": ""}', '{"ezviz": []}'):
            with self.subTest(out=out):
                self.assertEqual(_main("enabled", _cp(0, out))[0], 1)
                self.assertEqual(_main("check", _cp(0, out)), (0, ""))
