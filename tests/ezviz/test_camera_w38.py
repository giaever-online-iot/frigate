"""W-38: F4 (§5.7), where() (§5.1) and tcp_counters() (§5.2)."""
import _path  # noqa: F401
import random
import string
import unittest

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

    def test_never_raises(self):
        class Bad(PyEzvizError):
            def __str__(self):
                raise RuntimeError("no")
        self.assertEqual(camera.where(Bad()), "other")
