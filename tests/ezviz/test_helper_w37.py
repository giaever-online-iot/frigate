"""W-37: the out_idle watchdog (spec §5.1, D1-D3) and the end cause on the ledger (§5.2, D5, D11-D13)."""
import _path  # noqa: F401
import unittest

import fixtures
from ezviz_source import output

URL = "rtsp://127.0.0.1:8554/cam1"
IDR = b"\x00\x00\x00\x01\x26\x01\x80abc"           # NAL type 19 (IDR_W_RADL)
P_SLICE = b"\x00\x00\x00\x01\x02\x01\xd0abc"        # NAL type 1


class OutputLastWrite(unittest.TestCase):
    """D2: every byte ffmpeg's stdin accepts counts, video or audio."""

    def setUp(self):
        self.clock = [0.0]
        self.out = output.Output(fixtures.fake_ffmpeg(str(fixtures.tmpdir(self))), URL, mode="rtp",
                                 now=lambda: self.clock[0])
        self.addCleanup(self.out.close, 0.2)

    def test_none_until_the_first_write(self):
        self.assertIsNone(self.out.last_write)
        self.out.write_au(P_SLICE, False, 0)                 # before the first IDR nothing is written
        self.assertIsNone(self.out.last_write)

    def test_every_accepted_write_moves_it(self):
        self.clock[0] = 3.0
        self.out.write_au(IDR, True, 0)
        self.assertEqual(self.out.last_write, 3.0)
        self.clock[0] = 7.5
        self.out._write(b"\x47" + bytes(187))                # any chunk: write_audio's frames go through here too
        self.assertEqual(self.out.last_write, 7.5)


if __name__ == "__main__":
    unittest.main()
