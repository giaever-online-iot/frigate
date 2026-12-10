import _path
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

from fixtures import tmpdir
from ezviz_source import limits, paths


class TestParse(unittest.TestCase):
    def test_valid(self):
        for n in (1, 3, 60):
            self.assertEqual(limits.parse(json.dumps({"logins_per_hour": n}).encode()), limits.Limits(n, "file"))

    def test_each_invalid_shape_is_3_invalid(self):            # D8, S2: true, 0, 61, a string, an extra key, not JSON
        for data in (b'{"logins_per_hour": true}', b'{"logins_per_hour": 0}', b'{"logins_per_hour": 61}',
                     b'{"logins_per_hour": "60"}', b'{"logins_per_hour": 60, "x": 1}', b'not json', b'',
                     b'{"logins_per_hour": 60.0}', b'[60]', b'{"logins_per_hour": -1}',
                     b'[' * 100000):
            self.assertEqual(limits.parse(data), limits.Limits(3, "invalid"), data)


class TestLoad(unittest.TestCase):
    def test_missing_file_is_60_default(self):
        self.assertEqual(limits.load(tmpdir(self) / "limits.json"), limits.Limits(60, "default"))

    def test_file_is_read(self):
        p = tmpdir(self) / "limits.json"; p.write_text('{"logins_per_hour": 7}\n')
        self.assertEqual(limits.load(p), limits.Limits(7, "file"))

    def test_unreadable_or_odd_path_is_invalid(self):         # Review Focus 1
        d = tmpdir(self)
        (d / "dir.json").mkdir()
        self.assertEqual(limits.load(d / "dir.json").source, "invalid")
        os.symlink(d / "nowhere", d / "dangling.json")
        self.assertEqual(limits.load(d / "dangling.json").source, "invalid")   # not "default": a link is there
        if os.geteuid() != 0:
            p = d / "m000.json"; p.write_text('{"logins_per_hour": 60}'); p.chmod(0)
            self.assertEqual(limits.load(p).source, "invalid")

    def test_default_path_is_snap_common(self):
        with mock.patch.dict(os.environ, {"SNAP_COMMON": "/c"}):
            self.assertEqual(str(paths.limits_file()), "/c/ezviz/limits.json")


class TestWrite(unittest.TestCase):
    def test_write_then_load_roundtrip_0600_in_0700_dir(self):    # D8, S2
        root = tmpdir(self); p = root / "ezviz" / "limits.json"     # the directory does not exist yet
        limits.write(5, p)
        self.assertEqual(p.read_text(), '{"logins_per_hour": 5}\n')
        self.assertEqual((p.stat().st_mode & 0o777, p.parent.stat().st_mode & 0o777), (0o600, 0o700))
        self.assertEqual(limits.load(p), limits.Limits(5, "file"))

    def test_write_refuses_out_of_range_and_bool(self):
        for v in (0, 61, True, -1):
            with self.assertRaises(ValueError):
                limits.write(v, tmpdir(self) / "limits.json")

    def test_write_replaces_stale_tmp_at_0600(self):               # Review Focus 3
        d = tmpdir(self); p = d / "limits.json"
        (d / "limits.json.tmp").write_text("garbage"); (d / "limits.json.tmp").chmod(0o644)
        limits.write(9, p)
        self.assertEqual((p.read_text(), p.stat().st_mode & 0o777), ('{"logins_per_hour": 9}\n', 0o600))
        self.assertFalse((d / "limits.json.tmp").exists())

    def test_write_fsyncs_file_and_dir_then_renames(self):
        p = tmpdir(self) / "limits.json"
        calls = []
        real_fsync, real_replace = os.fsync, os.replace
        def fsync(fd):
            calls.append(("fsync", os.path.isdir(f"/proc/self/fd/{fd}")))
            return real_fsync(fd)
        def replace(a, b):
            calls.append(("replace", None))
            return real_replace(a, b)
        with mock.patch.object(limits.os, "fsync", fsync), mock.patch.object(limits.os, "replace", replace):
            limits.write(60, p)
        self.assertEqual(calls, [("fsync", False), ("replace", None), ("fsync", True)])


class TestMain(unittest.TestCase):
    def run_main(self, args, common):
        return subprocess.run([sys.executable, "-m", "ezviz_source.limits", *args], capture_output=True, text=True,
                              env=_path.child_env(SNAP_COMMON=str(common)))

    def test_cli_write_default_and_value(self):
        c = tmpdir(self)
        self.assertEqual(self.run_main(["write"], c).returncode, 0)
        self.assertEqual((c / "ezviz/limits.json").read_text(), '{"logins_per_hour": 60}\n')
        self.assertEqual(((c / "ezviz/limits.json").stat().st_mode & 0o777, (c / "ezviz").stat().st_mode & 0o777),
                         (0o600, 0o700))
        self.assertEqual(self.run_main(["write", "12"], c).returncode, 0)
        self.assertEqual((c / "ezviz/limits.json").read_text(), '{"logins_per_hour": 12}\n')

    def test_cli_bad_argument_is_2_and_writes_nothing(self):
        c = tmpdir(self)
        for a in (["write", "0"], ["write", "010"], ["write", "x"], ["write", "1", "2"], [],
                  ["write", "1" * 4301]):
            p = self.run_main(a, c)
            self.assertEqual((p.returncode, p.stderr.strip()), (2, "usage: ezviz_source.limits write [1-60]"), a)
        self.assertFalse((c / "ezviz/limits.json").exists())

    def test_cli_io_failure_is_1_one_line(self):
        c = tmpdir(self); (c / "ezviz").write_text("a file where the directory should be")
        p = self.run_main(["write", "5"], c)
        self.assertEqual(p.returncode, 1)
        self.assertRegex(p.stderr.strip(), r"^configure: ezviz limits write failed \(\w+\)$")


if __name__ == "__main__":
    unittest.main()
