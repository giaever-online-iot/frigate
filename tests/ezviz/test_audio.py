# tests/ezviz/test_audio.py (head; dry-run on a prototype of audio.py, 2026-12-09: 17 tests with Task 6, OK)
import _path  # noqa: F401
import unittest

from ezviz_source import aac, audio

FRAME = 5760                                           # 1024 samples at 16 kHz, in 90 kHz ticks


class Clk:
    def __init__(self, t=100.0):
        self.t = t

    def __call__(self):
        return self.t


def make_track_clock(clock="arrival"):
    clk = Clk()
    return audio.AudioTrack(16000, 1, clock, 1.0, now=clk), clk


class Clock(unittest.TestCase):
    def test_steps_of_one_frame(self):
        c = audio.AudioClock(16000, "arrival")
        c.anchor(video_pts=900000, video_rtp=0, video_t=10.0, audio_rtp=5000, now=10.0)
        self.assertEqual([c.pts(5000 + k * 1024) for k in range(3)], [900000, 905760, 911520])

    def test_jitter_within_one_ms_is_a_step(self):
        c = audio.AudioClock(16000, "arrival")
        c.anchor(900000, 0, 10.0, 0, 10.0)
        c.pts(0)
        self.assertEqual(c.pts(1024 + 16), 900000 + round(1040 * 90000 / 16000))
        self.assertEqual(c.rebases, 0)

    def test_two_frames_missing_is_a_step(self):
        c = audio.AudioClock(16000, "arrival"); c.anchor(0, 0, 0.0, 0, 0.0); c.pts(0)
        self.assertEqual(c.pts(3 * 1024), 3 * FRAME)

    def test_jump_rebases_with_continuity(self):
        c = audio.AudioClock(16000, "arrival"); c.anchor(0, 0, 0.0, 0, 0.0); c.pts(0)
        self.assertEqual(c.pts(0x7000_0000), FRAME)
        self.assertEqual((c.rebases, c.needs_anchor), (1, True))

    def test_wrap_is_a_step(self):
        c = audio.AudioClock(16000, "arrival"); c.anchor(0, 0, 0.0, 2**32 - 512, 0.0); c.pts(2**32 - 512)
        self.assertEqual(c.pts(512), FRAME)

    def test_a_repeated_timestamp_keeps_the_pts(self):           # the track drops it as late
        c = audio.AudioClock(16000, "arrival"); c.anchor(0, 0, 0.0, 0, 0.0); c.pts(0); c.pts(1024)
        self.assertEqual((c.pts(1024), c.rebases), (FRAME, 0))

    def test_arrival_anchor(self):
        c = audio.AudioClock(16000, "arrival")
        c.anchor(video_pts=1_000_000, video_rtp=123, video_t=50.0, audio_rtp=7, now=50.02)
        self.assertEqual(c.pts(7), 1_000_000 + 1800)

    def test_shared_anchor_uses_the_library_arithmetic(self):
        from pyezvizapi.streaming.media.rtp_timing import shared_rtp_clock_offsets
        for v, a in ((90000, 16000), (2**32 - 3600, 2**32 - 640), (5, 2**32 - 100), (180000, 32000 + 160), (0, 160)):
            c = audio.AudioClock(16000, "shared")
            c.anchor(video_pts=10**7, video_rtp=v, video_t=0.0, audio_rtp=a, now=99.0)
            vo, ao = shared_rtp_clock_offsets(v, a, 16000)
            self.assertEqual(c.pts(a), 10**7 + ao - vo, (v, a))

    def test_shared_out_of_bound_falls_back(self):
        c = audio.AudioClock(16000, "shared")
        c.anchor(video_pts=0, video_rtp=0, video_t=1.0, audio_rtp=10**9, now=1.5)
        self.assertEqual((c.pts(10**9), c.fallbacks), (45000, 1))

    def test_bad_mode(self):
        with self.assertRaises(ValueError):
            audio.AudioClock(16000, "wall")

    def test_pts_before_anchor_is_none(self):
        self.assertIsNone(audio.AudioClock(16000, "arrival").pts(0))

    def test_shift_moves_the_pts(self):
        c = audio.AudioClock(16000, "arrival"); c.anchor(0, 0, 0.0, 0, 0.0); c.shift(90)
        self.assertEqual(c.pts(0), 90)


if __name__ == "__main__":
    unittest.main()
