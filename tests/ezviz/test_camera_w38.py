"""W-38: F4 (§5.7), where() (§5.1) and tcp_counters() (§5.2)."""
import _path  # noqa: F401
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
