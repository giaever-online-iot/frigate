"""W-38: F4 (§5.7), where() (§5.1) and tcp_counters() (§5.2)."""
import _path  # noqa: F401
import random
import re
import shutil
import socket
import string
import struct
import subprocess
import time
import unittest
from unittest import mock

import fakecam
from ezviz_source import camera
from pyezvizapi.exceptions import PyEzvizError


def chain(*links):
    """links[0] is the top; each next one is the previous one's __cause__."""
    for a, b in zip(links, links[1:]):
        a.__cause__ = b
    return links[0]


class UnnamedErrno(unittest.TestCase):                                    # F4, D10
    def test_unnamed_errno_above_a_timeout_is_tmo(self):
        self.assertEqual(camera.cause(chain(PyEzvizError("x"), OSError(9999, "?"), TimeoutError())), "tmo")

    def test_unnamed_errno_below_a_timeout_is_skipped(self):
        self.assertEqual(camera.cause(chain(PyEzvizError("x"), TimeoutError(), OSError(9999, "?"))), "tmo")

    def test_a_lone_unnamed_errno_is_still_other(self):                   # test_camera.py:135 keeps passing too
        self.assertEqual(camera.cause(chain(PyEzvizError("x"), OSError(9999, "?"))), "other")


PRE = "HCNetSDK command-port "
AT_SET = ({f"{n}.{k}" for n in camera.STEP_NAMES for k in ("send", "read")}
          | {"media.first", "media.drain", "media.read", "login", "other"})


def lib(msg, under=None):
    e = PyEzvizError(PRE + msg)
    e.__cause__ = under if under is not None else ConnectionResetError()
    return e


class Where(unittest.TestCase):                                           # §5.1, D3
    def test_each_row(self):
        cases = {
            "step 10 'keyframe' frame 1 command 0x90100 response 1 failed: x": "keyframe.read",
            "step 1 'control-0' frame 1 command 0x111020 response 1 failed: x": "control-0.read",
            "step 7 'control-111050' frame 1 command 0x111050 response 1 failed: x": "control-111050.read",
            "step 8 'play-login' frame 1 command 0x30003 send failed: x": "play-login.send",
            "step 9 'media' first media read failed: x": "media.first",
            "step 9 'media' media drain failed: x": "media.drain",
            "media packet read failed: x": "media.read",
        }
        for msg, want in cases.items():
            with self.subTest(want=want):
                self.assertEqual(camera.where(lib(msg)), want)

    def test_unknown_or_address_like_step_names_are_other(self):
        for name in ("nope", "192.0.2.11:8000", "media.read"):
            self.assertEqual(camera.where(lib(f"step 3 '{name}' frame 1 command 0x1 send failed: x")), "other")

    def test_media_rows_need_the_media_step(self):                        # §5.1's rows are for step 'media'
        for msg in ("step 10 'keyframe' first media read failed: x", "step 10 'keyframe' media drain failed: x"):
            with self.subTest(msg=msg):
                self.assertEqual(camera.where(lib(msg)), "other")

    def test_the_fake_cameras_steps_are_the_step_names(self):             # fakecam keeps its own copy
        self.assertEqual(fakecam.PLAN_STEPS, camera.STEP_NAMES)

    def test_random_tails_stay_in_the_closed_set(self):
        rnd = random.Random(38)
        for _ in range(500):
            tail = "".join(rnd.choice(string.printable) for _ in range(rnd.randint(0, 60)))
            head = rnd.choice(["step 10 'keyframe' ", "step 2 '", "media packet read", "", "step 9 'media' first "])
            self.assertIn(camera.where(lib(head + tail)), AT_SET, head + tail)

    def test_the_walk_finds_a_library_link_beneath(self):
        top = RuntimeError("wrapper")
        top.__cause__ = lib("step 9 'media' media drain failed: x")
        self.assertEqual(camera.where(top), "media.drain")

    def test_a_link_that_is_not_the_librarys_gives_no_word(self):         # its text may only look like the library's
        top = RuntimeError(PRE + "media packet read failed: x")
        top.__cause__ = lib("step 9 'media' media drain failed: x")
        self.assertEqual(camera.where(top), "media.drain")
        self.assertEqual(camera.where(RuntimeError(PRE + "media packet read failed: x")), "other")

    def test_never_raises(self):
        class Bad(PyEzvizError):
            def __str__(self):
                raise RuntimeError("no")
        self.assertEqual(camera.where(Bad()), "other")


class FakeSock:
    def __init__(self, buf=None, fd=3, exc=None):
        self.buf, self.fd, self.exc = buf, fd, exc

    def fileno(self):
        return self.fd

    def getsockopt(self, *a):
        if self.exc:
            raise self.exc
        return self.buf


class TcpCounters(unittest.TestCase):                                     # §5.2, D4
    def test_offsets(self):
        b = bytearray(256)
        b[0] = 8
        for off, v in ((52, 9500), (68, 31000), (100, 4), (140, 2200), (224, 33), (228, 77), (48, 66)):
            struct.pack_into("<I", b, off, v)
        self.assertEqual(camera.tcp_counters(FakeSock(bytes(b))),
                         {"ts": 8, "lr": 9500, "rtt": 31, "rtx": 4, "si": 2200, "ooo": 33})

    def test_closed_socket_gives_none(self):                              # Review Focus 3
        self.assertIsNone(camera.tcp_counters(FakeSock(bytes(256), fd=-1)))
        self.assertIsNone(camera.tcp_counters(FakeSock(exc=OSError(9, "bad fd"))))
        self.assertIsNone(camera.tcp_counters(FakeSock(bytes(200))))

    def pair(self):
        ls = socket.socket(); ls.bind(("127.0.0.1", 0)); ls.listen(1)
        c = socket.create_connection(ls.getsockname()); a, _ = ls.accept(); ls.close()
        self.addCleanup(c.close); self.addCleanup(a.close)
        return c, a

    def test_live_socket_matches_ss(self):
        c, a = self.pair()
        a.sendall(b"x" * 1_000_000)
        got = 0
        while got < 1_000_000:
            got += len(c.recv(65536))
        net = camera.tcp_counters(c)
        self.assertEqual((net["ts"], sorted(net)), (1, ["lr", "ooo", "rtt", "rtx", "si", "ts"]))
        self.assertLess(net["lr"], 1000)
        if shutil.which("ss") is None:
            self.skipTest("no ss")                                       # CI has iproute2: a skip fails there
        out = subprocess.run(["ss", "-tinH", "sport", "=", f":{c.getsockname()[1]}"], capture_output=True, text=True).stdout
        self.assertEqual(net["si"], int(re.search(r"segs_in:(\d+)", out).group(1)))
        self.assertLess(abs(net["rtt"] - float(re.search(r"\brtt:([\d.]+)", out).group(1))), 1.0)

    def test_fin_is_8_and_rst_is_7(self):
        c, a = self.pair()
        a.close()
        time.sleep(0.2)
        self.assertEqual(camera.tcp_counters(c)["ts"], 8)
        c2, a2 = self.pair()
        a2.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0)); a2.close()
        time.sleep(0.2)
        try:
            c2.recv(1)
        except ConnectionResetError:
            pass
        self.assertEqual(camera.tcp_counters(c2)["ts"], 7)


class SessionNet(unittest.TestCase):
    def session(self):
        s = camera.CameraSession.__new__(camera.CameraSession)           # no library objects: the bookkeeping only
        s._calls, s.net, s._stream = {}, None, mock.Mock()
        return s

    def test_media_socket_is_call_12_else_10(self):
        s = self.session()
        s._calls = {1: "login", 10: "media", 11: "keyframe"}
        self.assertEqual((s.media_socket(), s.reached_media()), ("media", True))
        s._calls[12] = "lazy"
        self.assertEqual(s.media_socket(), "lazy")
        s._calls = {1: "login", 9: "play"}
        self.assertEqual((s.media_socket(), s.reached_media()), (None, False))

    def test_second_exit_keeps_the_first_sample(self):                    # Review Focus 3
        s = self.session()
        s._calls = {10: "media"}
        with mock.patch.object(camera, "tcp_counters", side_effect=[{"ts": 1}, {"ts": 7}]):
            s.__exit__(None, None, None)
            s.__exit__(None, None, None)
        self.assertEqual(s.net, {"ts": 1})
