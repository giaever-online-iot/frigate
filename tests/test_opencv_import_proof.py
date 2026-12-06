import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "opencv-import-proof.py")

CONTRIB_LINE = ("7f0000000000-7f0000100000 r-xp 00000000 08:01 1234 "
                "/snap/x/usr/lib/python3.11/site-packages/opencv_contrib_python.libs/"
                "libavcodec-76c43bf0.so.59.37.100\n")
HEADLESS_LINE = ("7f0000200000-7f0000300000 r-xp 00000000 08:01 1235 "
                 "/snap/x/usr/lib/python3.11/site-packages/opencv_python_headless.libs/"
                 "libavcodec-aaaa.so.59\n")
OUTSIDE_LINE = ("7f0000400000-7f0000500000 r-xp 00000000 08:01 1236 "
                "/usr/lib/x86_64-linux-gnu/libopencv_core.so.406\n")
DEFAULT_BI = "Extra modules: Location (extra): /io/opencv_contrib/modules"

CV2_INIT = '''\
import os
from . import version


class Facemark:
    pass


class face:
    createFacemarkLBF = staticmethod(lambda: Facemark())


def getBuildInformation():
    with open(os.path.join(os.path.dirname(__file__), "bi.txt")) as f:
        return f.read()
'''

CV2_INIT_NOFACE = CV2_INIT.replace("class face:\n    createFacemarkLBF = staticmethod(lambda: Facemark())\n", "")
CV2_INIT_RAISES = CV2_INIT.replace("staticmethod(lambda: Facemark())", "staticmethod(_boom)").replace(
    "class Facemark:", "def _boom():\n    raise RuntimeError('boom')\n\n\nclass Facemark:")


class ImportProof(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="w28-proof-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.snap = os.path.join(self.tmp, "snap")
        self.site = os.path.join(self.snap, "usr", "lib", "python3.11", "site-packages")
        self.root = os.path.join(self.tmp, "frigate")
        self.maps = os.path.join(self.tmp, "maps")
        self.build(init=CV2_INIT)

    def write(self, path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)

    def build(self, init, contrib=True, bi=DEFAULT_BI, maps=CONTRIB_LINE):
        cv2 = os.path.join(self.site, "cv2")
        self.write(os.path.join(cv2, "__init__.py"), init)
        self.write(os.path.join(cv2, "version.py"),
                   "contrib = %s\nheadless = %s\n" % (contrib, not contrib))
        self.write(os.path.join(cv2, "bi.txt"), bi)
        self.write(self.maps, maps)
        pkg = os.path.join(self.root, "frigate")
        self.write(os.path.join(pkg, "__init__.py"), "")
        self.write(os.path.join(pkg, "good.py"), "import cv2\n")
        self.write(os.path.join(pkg, "bad.py"), "import cv2\nimport not_a_module_w28\n")
        self.write(os.path.join(pkg, "plain.py"), "x = 1\n")

    def run_proof(self, args=(), env_extra=None, snap="default"):
        env = {k: v for k, v in os.environ.items()
               if k not in ("SNAP", "W28_PY", "PYTHONPATH")}
        env["PYTHONPATH"] = self.site
        if snap == "default":
            env["SNAP"] = self.snap
        elif snap is not None:
            env["SNAP"] = snap
        env["W28_FRIGATE_ROOT"] = self.root
        env["W28_MAPS"] = self.maps
        env["W28_TIMEOUT"] = "60"
        env.update(env_extra or {})
        with open(SCRIPT) as stdin:
            p = subprocess.run([sys.executable, "-", *args], stdin=stdin,
                               capture_output=True, text=True, env=env, timeout=120)
        return p.returncode, p.stdout, p.stderr

    def last(self, out):
        return out.rstrip("\n").split("\n")[-1]

    def test_pass(self):
        rc, out, err = self.run_proof()
        self.assertEqual(rc, 0, out + err)
        lines = out.splitlines()
        for want in ("cv2_contrib True", "cv2_headless False", "cv2_face True",
                     "cv2_facemark Facemark", "maps_contrib 1", "maps_headless 0",
                     "maps_opencv_outside 0", "build_info_contrib True",
                     "module OK frigate.good", "module FAIL frigate.bad ModuleNotFoundError",
                     "modules_total 2", "modules_ok 1"):
            self.assertIn(want, lines)
        self.assertFalse([l for l in lines if "frigate.plain" in l])
        self.assertEqual(self.last(out), "PROOF PASS")
        keys = [l.split(" ")[0] for l in lines]
        self.assertEqual(keys[:9], ["cv2_file", "cv2_contrib", "cv2_headless", "cv2_face",
                                    "cv2_facemark", "maps_headless", "maps_contrib",
                                    "maps_opencv_outside", "build_info_contrib"])
        self.assertEqual(lines.index("modules_ok 1"), lines.index("modules_total 2") + 1)
        self.assertLess(lines.index("module FAIL frigate.bad ModuleNotFoundError"),
                        lines.index("module OK frigate.good"))

    def test_cv2_only(self):
        rc, out, err = self.run_proof(["--cv2-only"])
        self.assertEqual(rc, 0, out + err)
        self.assertNotIn("module", out)
        self.assertEqual(self.last(out), "PROOF PASS")

    def test_headless_won(self):
        self.build(CV2_INIT, contrib=False)
        rc, out, err = self.run_proof(["--cv2-only"])
        self.assertEqual(rc, 1, out + err)
        self.assertTrue(self.last(out).startswith("PROOF FAIL:"))
        self.assertIn("contrib", self.last(out))

    def test_no_face(self):
        self.build(CV2_INIT_NOFACE)
        rc, out, err = self.run_proof(["--cv2-only"])
        self.assertEqual(rc, 1, out + err)
        self.assertTrue(self.last(out).startswith("PROOF FAIL:"))
        self.assertIn("cv2_face", self.last(out))

    def test_headless_only(self):
        self.write(os.path.join(self.site, "cv2", "version.py"), "contrib = True\nheadless = True\n")
        rc, out, err = self.run_proof(["--cv2-only"])
        self.assertEqual(rc, 1, out + err)
        self.assertTrue(self.last(out).startswith("PROOF FAIL:"))
        self.assertIn("headless", self.last(out))

    def test_facemark_raises(self):
        self.build(CV2_INIT_RAISES)
        rc, out, err = self.run_proof(["--cv2-only"])
        self.assertEqual(rc, 1, out + err)
        self.assertIn("cv2_facemark RuntimeError", out.splitlines())
        self.assertIn("cv2_facemark", self.last(out))

    def test_headless_mapped(self):
        self.build(CV2_INIT, maps=CONTRIB_LINE + HEADLESS_LINE)
        rc, out, err = self.run_proof(["--cv2-only"])
        self.assertEqual(rc, 1, out + err)
        self.assertIn("maps_headless", self.last(out))
        self.assertIn("maps_headless_path /snap/x/usr/lib/python3.11/site-packages/"
                      "opencv_python_headless.libs/libavcodec-aaaa.so.59", out.splitlines())

    def test_no_contrib_mapped(self):
        self.build(CV2_INIT, maps="")
        rc, out, err = self.run_proof(["--cv2-only"])
        self.assertEqual(rc, 1, out + err)
        self.assertIn("maps_contrib", self.last(out))

    def test_cv2_outside_snap(self):
        other = os.path.join(self.tmp, "othersnap")
        os.makedirs(other)
        rc, out, err = self.run_proof(["--cv2-only"], snap=other)
        self.assertEqual(rc, 1, out + err)
        self.assertIn("cv2_file", self.last(out))

    def test_no_snap_env(self):
        rc, out, err = self.run_proof(["--cv2-only"], snap=None)
        self.assertEqual(rc, 2, out + err)

    def test_opencv_outside_mapped(self):
        self.build(CV2_INIT, maps=CONTRIB_LINE + OUTSIDE_LINE)
        rc, out, err = self.run_proof(["--cv2-only"])
        self.assertEqual(rc, 1, out + err)
        self.assertIn("maps_opencv_outside", self.last(out))
        self.assertIn("maps_outside_path /usr/lib/x86_64-linux-gnu/libopencv_core.so.406",
                      out.splitlines())

    def test_no_contrib_build_info(self):
        self.build(CV2_INIT, bi="General configuration for OpenCV")
        rc, out, err = self.run_proof(["--cv2-only"])
        self.assertEqual(rc, 1, out + err)
        self.assertIn("build_info_contrib", self.last(out))

    def test_opencv_in_root_dir_name(self):
        tmp2 = os.path.realpath(tempfile.mkdtemp(prefix="w28-opencv-"))
        self.addCleanup(shutil.rmtree, tmp2, ignore_errors=True)
        self.snap = os.path.join(tmp2, "snap")
        self.site = os.path.join(self.snap, "usr", "lib", "python3.11", "site-packages")
        self.root = os.path.join(tmp2, "frigate")
        self.maps = os.path.join(tmp2, "maps")
        lines = (CONTRIB_LINE + "7f0000600000-7f0000700000 r-xp 00000000 08:01 1237 %s/usr/bin/python3.11\n"
                 % self.snap)
        self.build(CV2_INIT, maps=lines)
        rc, out, err = self.run_proof(["--cv2-only"])
        self.assertEqual(rc, 0, out + err)
        self.assertIn("maps_opencv_outside 0", out.splitlines())
        self.assertEqual(self.last(out), "PROOF PASS")

    def test_opencv_in_tree_relative_outside(self):
        tmp2 = os.path.realpath(tempfile.mkdtemp(prefix="w28-opencv-"))
        self.addCleanup(shutil.rmtree, tmp2, ignore_errors=True)
        self.snap = os.path.join(tmp2, "snap")
        self.site = os.path.join(self.snap, "usr", "lib", "python3.11", "site-packages")
        self.root = os.path.join(tmp2, "frigate")
        self.maps = os.path.join(tmp2, "maps")
        bad = "%s/usr/lib/libopencv_core.so.406" % self.snap
        self.build(CV2_INIT, maps=CONTRIB_LINE
                   + "7f0000600000-7f0000700000 r-xp 00000000 08:01 1237 %s\n" % bad)
        rc, out, err = self.run_proof(["--cv2-only"])
        self.assertEqual(rc, 1, out + err)
        self.assertIn("maps_outside_path " + bad, out.splitlines())

    def test_maps_path_with_spaces(self):
        p = "/usr/lib/my opencv dir/libx.so"
        self.build(CV2_INIT, maps=CONTRIB_LINE + "7f0000600000-7f0000700000 r-xp 00000000 08:01 1237 " + p + "\n")
        rc, out, err = self.run_proof(["--cv2-only"])
        self.assertEqual(rc, 1, out + err)
        self.assertIn("maps_outside_path " + p, out.splitlines())

    def test_modules_ok_zero_with_broken_py(self):
        rc, out, err = self.run_proof(env_extra={"W28_PY": "/bin/false"})
        self.assertEqual(rc, 0, out + err)
        lines = out.splitlines()
        self.assertIn("modules_total 2", lines)
        self.assertIn("modules_ok 0", lines)
        self.assertEqual(self.last(out), "PROOF PASS")

    def test_module_err_line(self):
        rc, out, err = self.run_proof()
        errs = [l for l in out.splitlines() if l.startswith("module_err frigate.bad ")]
        self.assertEqual(len(errs), 1, out)
        self.assertIn("not_a_module_w28", errs[0])
        self.assertFalse([l for l in out.splitlines()
                          if l.startswith("module ") and "not_a_module_w28" in l])
        self.assertFalse([l for l in out.splitlines() if l.startswith("module_err frigate.good")])

    def test_cv2_import_error(self):
        self.build('raise ImportError("libGL.so.1: cannot open")\n')
        rc, out, err = self.run_proof(["--cv2-only"])
        self.assertEqual(rc, 1, out + err)
        self.assertIn("libGL.so.1: cannot open", out)
        self.assertTrue(self.last(out).startswith("PROOF FAIL: cv2_import"))

    def test_w28_py_prefix(self):
        marker = os.path.join(self.tmp, "marker")
        wrapper = os.path.join(self.tmp, "wrap.sh")
        self.write(wrapper, '#!/bin/sh\necho x >> "%s"\nexec "%s" "$@"\n' % (marker, sys.executable))
        os.chmod(wrapper, 0o755)
        rc, out, err = self.run_proof(env_extra={"W28_PY": wrapper})
        self.assertEqual(rc, 0, out + err)
        with open(marker) as f:
            self.assertEqual(len(f.read().splitlines()), 2)
        self.assertIn("module OK frigate.good", out.splitlines())


if __name__ == "__main__":
    unittest.main()
