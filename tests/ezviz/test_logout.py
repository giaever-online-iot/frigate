"""W-34 D8, D11: the clean logout at the library boundary, against the in-process loopback fake camera."""
import _path  # noqa: F401
import shutil
import tempfile
import time
import unittest
from pathlib import Path

import fakecam
import fixtures
from ezviz_source import camera
from ezviz_source.camfile import Camera
from pyezvizapi.exceptions import DeviceException, EzvizLocalSdkDeadlineExpired, PyEzvizError

CODE = "QZFAKECODEA"


class LogoutTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.es = self.tmp / "clip.h265"
        self.es.write_bytes(fixtures.SYNTH_ES)

    def server(self, **kw) -> "fakecam.Server":
        s = fakecam.Server(code=CODE, es=self.es, port=0, **kw)
        self.addCleanup(s.close)
        return s

    def ended(self, s) -> "camera.CameraSession":
        """A session that logged in, ran the plan, read one packet and was closed, as the helper's end leaves it."""
        cam = Camera("cam1", "127.0.0.1", s.port, "TESTCAM-0001", CODE)
        cs = camera.CameraSession(cam, plan=camera.build_plan("extend", 6), timeout=5.0, on_login_ok=lambda: None)
        self.addCleanup(cs.__exit__, None, None, None)
        with cs:
            next(iter(cs.packets()))
        return cs

    def test_ack_is_ok_on_one_new_connection_and_no_login(self):          # D8; mutation 7 (login again) -> 2
        s = self.server()
        cs = self.ended(s)
        self.assertTrue(cs.login_captured())                             # survives close() (session.py L1482, L1491-1496)
        self.assertEqual(cs.local_ip, "127.0.0.1")                       # read at factory call 1 (review S3)
        self.assertEqual(cs.logout(1.5), ("ok", 1))
        st = s.stats
        self.assertEqual((st["logouts"], st["logins_ok"], st["connects"]), (1, 1, 12))   # 11 + the logout
        self.assertEqual(cs.logout(1.5), ("err", 1))                     # D14: the ack dropped the session (no reply)

    def test_nak(self):                                                   # D11: field_8 != 1
        cs = self.ended(self.server(logout_mode="nak"))
        self.assertEqual(cs.logout(1.5), ("nak", 1))

    def test_silent_camera_is_tmo_within_the_budget(self):                # D10, D11; review S8: sent 1
        s = self.server(logout_mode="silent")
        cs = self.ended(s)
        t0 = time.monotonic()
        self.assertEqual(cs.logout(0.5), ("tmo", 1))
        self.assertLess(time.monotonic() - t0, 1.0)
        self.assertEqual(s.stats["logouts"], 1)

    def test_closed_connection_is_err(self):                              # D11: the camera closes without a reply
        cs = self.ended(self.server(logout_mode="close"))
        self.assertEqual(cs.logout(1.5), ("err", 1))

    def test_refused_connect_is_err_not_sent(self):                       # D11; review S8: sent 0
        s = self.server()
        cs = self.ended(s)
        s.close()
        self.assertEqual(cs.logout(1.5), ("err", 0))

    def test_class_order(self):                                           # D11, review S2: tmo before err
        self.assertTrue(issubclass(EzvizLocalSdkDeadlineExpired, DeviceException))
        self.assertTrue(issubclass(TimeoutError, OSError))
        for exc, want in ((EzvizLocalSdkDeadlineExpired("x"), "tmo"), (TimeoutError(), "tmo"),
                          (ConnectionResetError(), "err"), (PyEzvizError("x"), "err"), (ValueError("x"), "err")):
            self.assertEqual(camera.logout_class(exc), want, exc)

    def test_rejected_login_captures_nothing(self):                       # D9: no session, no logout
        s = self.server(reject=True)
        cam = Camera("cam1", "127.0.0.1", s.port, "TESTCAM-0001", CODE)
        cs = camera.CameraSession(cam, plan=camera.build_plan("extend", 6), timeout=5.0, on_login_ok=lambda: None)
        with self.assertRaises(PyEzvizError):
            cs.__enter__()
        self.assertFalse(cs.login_captured())


if __name__ == "__main__":
    unittest.main()
