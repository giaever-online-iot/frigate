"""W-25 gate S3(d): the restart gate's verdict (judge) on recorded data. Pure Python: runs in CI without the snap."""
import _path  # noqa: F401
import unittest

import restart_gate as rg


class W:                                   # what judge() reads from a Watch
    def __init__(self, frames, segs):
        self.frames, self.segs = frames, segs


def steady(end=95.0, fps=5.0, gaps=()):
    """Frames every 0.5 s at fps, none inside any (start, length) gap; segments every 10 s."""
    out, n = [], 0.0
    for k in range(int(end / 0.5) + 1):
        t = k * 0.5
        if not any(a <= t < a + ln for a, ln in gaps):
            n += fps * 0.5
        out.append((t, int(n)))
    return out


SEGS = {"cam1@%02d.mp4" % k: 2.0 + 10 * k for k in range(10)}
STARTS = [0.0, 19.8, 39.6, 59.4, 79.2]


def verdict(res):
    return {name.split()[0]: ok for name, ok, _ in res if not name.startswith("info")}


class Judge(unittest.TestCase):
    def test_clean_run_passes(self):
        v = verdict(rg.judge(W(steady(), SEGS), STARTS, 95.0, "", "video\naudio\n", True))
        self.assertEqual(v, {"P1": True, "P2": True, "P3": True, "P4": True})

    def test_muxer_error_fails_p1(self):
        err = "[mp4 @ 0x1] pts/dts pair unsupported\n"
        self.assertFalse(verdict(rg.judge(W(steady(), SEGS), STARTS, 95.0, err, "video\naudio\n", True))["P1"])

    def test_segment_gap_fails_p2(self):
        segs = {k: t for k, t in SEGS.items() if not 30 <= t <= 50}            # 20 s without a segment
        self.assertFalse(verdict(rg.judge(W(steady(), segs), STARTS, 95.0, "", "video\naudio\n", True))["P2"])

    def test_no_segment_near_the_end_fails_p2(self):
        segs = {k: t for k, t in SEGS.items() if t < 70}
        self.assertFalse(verdict(rg.judge(W(steady(), segs), STARTS, 95.0, "", "video\naudio\n", True))["P2"])

    def test_detect_stall_between_restarts_fails_p3(self):
        frames = steady(gaps=[(63.0, 32.0)])                                    # the measured restream failure
        self.assertFalse(verdict(rg.judge(W(frames, SEGS), STARTS, 95.0, "", "video\naudio\n", True))["P3"])

    def test_duplicate_flood_fails_p3(self):
        frames = steady()
        frames = [(t, n + (4000 if t >= 30 else 0) + (int((t - 30) * 300) if t >= 30 else 0)) for t, n in frames]
        self.assertFalse(verdict(rg.judge(W(frames, SEGS), STARTS, 95.0, "", "video\naudio\n", True))["P3"])

    def test_restart_dip_inside_the_guard_is_allowed(self):
        frames = steady(gaps=[(s - 1.0, 3.0) for s in STARTS[1:]])              # 3 s dark at each restart
        self.assertTrue(verdict(rg.judge(W(frames, SEGS), STARTS, 95.0, "", "video\naudio\n", True))["P3"])

    def test_no_audio_in_last_segment_fails_p4(self):
        self.assertFalse(verdict(rg.judge(W(steady(), SEGS), STARTS, 95.0, "", "video\n", True))["P4"])

    def test_p4_only_when_audio_is_expected(self):
        self.assertNotIn("P4", verdict(rg.judge(W(steady(), SEGS), STARTS, 95.0, "", "video\n", False)))


class Commands(unittest.TestCase):
    def test_frigate_command_shape(self):                                     # Frigate 0.18.2 _get_ffmpeg_cmd order
        c = rg.frigate_cmd("ff", "rtsp://127.0.0.1:1/cam1", "generic", rg.Path("/s"))
        self.assertLess(c.index("-use_wallclock_as_timestamps"), c.index("-i"))
        self.assertLess(c.index("segment"), c.index("rawvideo"))
        self.assertEqual(c[-1], "pipe:")

    def test_switch_on_argv_is_the_spec_one(self):
        self.assertIn("500000", rg.SWITCH_ON)
        self.assertNotIn("0.5s", rg.SWITCH_ON)


if __name__ == "__main__":
    unittest.main()
