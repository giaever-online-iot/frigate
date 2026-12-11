"""W-34 D5: ffmpeg's push time (`out`) from `-progress pipe:1 -nostats`, and the exit time (`fx`)."""
import _path  # noqa: F401
import time
import unittest
from pathlib import Path

import fixtures
from ezviz_source import output

URL = "rtsp://127.0.0.1:8554/x"


def wait_for(pred, limit):
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.02)
    return pred()


class ProgressTest(unittest.TestCase):
    def setUp(self):
        self.tmp = str(fixtures.tmpdir(self))
        self.outs = []

    def tearDown(self):
        for o in self.outs:
            o.close(wait=0.2)

    def make(self, **knobs):
        o = output.Output(fixtures.fake_ffmpeg(self.tmp, **knobs), URL)
        self.outs.append(o)
        return o

    def test_progress_options_sit_after_the_input(self):                 # D5, review N8
        self.assertEqual(output.PROGRESS, ["-progress", "pipe:1", "-nostats"])
        for on in (False, True):
            argv = output.child_argv("/f", URL, "rtp", audio=on)
            i = argv.index("pipe:0")
            self.assertEqual(argv[i + 1:i + 4], output.PROGRESS)
            self.assertEqual(argv[argv.index("-i") - 1], "mpegts")        # probe.py's child_f stays the input format

    def test_first_block_with_a_frame_marks_out(self):                   # D5
        t0 = time.monotonic()
        o = self.make(progress_after_s=0.6)
        self.assertTrue(wait_for(lambda: o.progress_at is not None, 5.0))
        self.assertGreaterEqual(o.progress_at - t0, 0.5)                  # the frame=0 blocks before it do not count

    def test_no_progress_no_out(self):
        o = self.make()
        time.sleep(1.0)
        self.assertIsNone(o.progress_at)

    def test_unparsable_flood_is_drained(self):                           # D5: the pipe never fills, the reader never raises
        flooded = Path(self.tmp) / "ff.flooded"
        o = self.make(progress_flood=1 << 20, flooded=flooded, progress_after_s=0.2)
        self.assertTrue(wait_for(flooded.exists, 10.0), "ffmpeg blocked on a full stdout pipe")
        time.sleep(0.6)
        self.assertIsNone(o.progress_at)                                  # parsing stopped at the first bad block
        self.assertIsNone(o._proc.poll())

    def test_exit_seen_marks_fx_once(self):                               # D5: fx when poll() first sees the exit
        o = self.make(exit_after_s=0.3)
        self.assertIsNone(o.exit_seen())
        self.assertTrue(wait_for(lambda: o.exit_seen() is not None, 5.0))
        first = o.exit_seen()
        time.sleep(0.1)
        self.assertEqual(o.exit_seen(), first)


if __name__ == "__main__":
    unittest.main()
