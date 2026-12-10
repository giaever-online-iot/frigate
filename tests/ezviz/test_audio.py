# tests/ezviz/test_audio.py (head; dry-run on a prototype of audio.py, 2026-12-09: 17 tests with Task 6, OK)
import _path  # noqa: F401
import unittest

from ezviz_source import aac, audio

FRAME = 5760                                           # 1024 samples at 16 kHz, in 90 kHz ticks
SILENT_ADTS = aac.adts_header(4, 16000, 1) + aac.SILENT_AU[(16000, 1)]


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

    # Task 5 review N1: one second in the 1/den units is TICKS * den, at every rate.
    def test_shared_bound_at_16k_accepts_the_bound_and_falls_back_one_past(self):
        c = audio.AudioClock(16000, "shared")                        # num 45, den 8: d = 45 * a - 8 * v
        c.anchor(video_pts=0, video_rtp=0, video_t=0.0, audio_rtp=16000, now=7.0)       # d == 720000
        self.assertEqual((c.fallbacks, c.pts(16000)), (0, 90000))
        c = audio.AudioClock(16000, "shared")
        c.anchor(video_pts=0, video_rtp=28, video_t=0.0, audio_rtp=16005, now=7.0)       # d == 720001
        self.assertEqual((c.fallbacks, c.pts(16005)), (1, 7 * 90000))

    def test_shared_bound_scales_with_the_rate(self):
        c = audio.AudioClock(44100, "shared")                        # num 100, den 49: the bound is 90000 * 49
        c.anchor(video_pts=0, video_rtp=0, video_t=0.0, audio_rtp=44100, now=7.0)       # d == 4410000
        self.assertEqual((c.fallbacks, c.pts(44100)), (0, 90000))
        c = audio.AudioClock(44100, "shared")
        c.anchor(video_pts=0, video_rtp=51, video_t=0.0, audio_rtp=44125, now=7.0)       # d == 4410001
        self.assertEqual(c.fallbacks, 1)

    # Task 5 review N2: each step rule on its own.
    def _stepped(self):
        c = audio.AudioClock(16000, "arrival"); c.anchor(0, 0, 0.0, 0, 0.0); c.pts(0)
        return c

    def test_step_of_1000_samples_rebases(self):
        c = self._stepped()
        c.pts(1000)
        self.assertEqual((c.rebases, c.needs_anchor), (1, True))

    def test_step_under_the_lower_bound_rebases_even_when_near_a_frame_multiple(self):
        c = self._stepped()                                          # 8 is within the jitter of 0 frames: only the bound rejects
        c.pts(8)
        self.assertEqual(c.rebases, 1)

    def test_step_at_the_lower_bound_is_a_step(self):
        c = self._stepped()
        self.assertEqual(c.pts(1008), round(1008 * 90000 / 16000))
        self.assertEqual(c.rebases, 0)

    def test_step_off_a_frame_by_more_than_a_millisecond_rebases(self):
        c = self._stepped()
        c.pts(1024 + 17)
        self.assertEqual(c.rebases, 1)

    def test_whole_frame_steps_at_the_cap_are_steps_and_above_it_rebase(self):
        from ezviz_source.constants import SOCKET_TIMEOUT_S
        cap = int(SOCKET_TIMEOUT_S * 16000)
        ok = cap // 1024 * 1024                                      # the largest whole-frame step at or under the cap
        c = self._stepped()
        c.pts(ok)
        self.assertEqual(c.rebases, 0)
        c = self._stepped()
        c.pts(ok + 1024)
        self.assertEqual(c.rebases, 1)

    def test_shift_before_any_anchor_changes_nothing(self):
        c = audio.AudioClock(16000, "arrival")
        c.shift(12345)
        self.assertIsNone(c.pts(0))
        c.anchor(500, 0, 0.0, 0, 0.0)
        self.assertEqual(c.pts(0), 500)

    def test_anchor_after_a_rebase_clears_needs_anchor_and_sets_the_pts(self):
        c = self._stepped()
        c.pts(0x7000_0000)
        self.assertTrue(c.needs_anchor)
        c.anchor(1_000_000, 0, 0.0, 0x7000_0000, 0.0)
        self.assertFalse(c.needs_anchor)
        self.assertEqual([c.pts(0x7000_0000), c.pts(0x7000_0000 + 1024)], [1_000_000, 1_000_000 + FRAME])


class Track(unittest.TestCase):
    def test_on_when_meta_matches_at_the_first_idr(self):
        t, _ = make_track_clock()
        self.assertEqual(t.start((16000, 1), 90000), "on")

    def test_unknown_format_has_no_silent_frame(self):
        with self.assertRaises(KeyError):
            audio.AudioTrack(8000, 1)

    def test_late_or_other_0x43_is_silent_same_track(self):     # Review Focus 1
        for meta in (None, (8000, 1), (16000, 2)):
            t, _ = make_track_clock()
            self.assertEqual(t.start(meta, 90000), "silent")
            self.assertEqual(t.on_video(pts=90000, rtp_ts=0, rebased=False), [(SILENT_ADTS, 90000)])
            self.assertEqual(t.on_audio(b"\x01" * 9, 0), [])
            self.assertEqual(t.counters()["drops"], {"nometa": 1})

    def test_audio_before_any_video_is_counted_as_nometa(self):    # R4: no drop is ever counted invisibly
        t, _ = make_track_clock()
        t.start((16000, 1), 0)
        self.assertEqual(t.on_audio(b"\x01", 0), [])
        self.assertEqual(t.counters()["drops"], {"nometa": 1})

    def test_late_matching_meta_turns_on(self):
        t, _ = make_track_clock()
        t.start(None, 0)
        t.on_meta((16000, 1))
        self.assertEqual((t.status, t.counters()["late_meta"]), ("on", 1))

    def test_mutation_after_real_audio_is_silent_for_the_session(self):
        t, _ = make_track_clock()
        t.start((16000, 1), 0); t.on_video(0, 0, False); t.on_audio(b"\x01", 0)
        t.on_meta((8000, 1)); t.on_meta((16000, 1))
        self.assertEqual((t.status, t.counters()["drops"]["mutation"]), ("silent", 1))

    def test_silence_from_the_first_idr_until_real_audio(self):   # A3 I4: the silent track starts at the IDR's PTS
        t, _ = make_track_clock()
        t.start((16000, 1), 90000)
        self.assertEqual([p for _, p in t.on_video(90000, 0, False)], [90000])
        self.assertEqual([p for _, p in t.on_video(113040, 2070, False)], [95760, 101520, 107280, 113040])
        self.assertEqual(t.on_video(116000, 2340, False), [])                  # never past the latest video PTS

    def test_first_real_frame_after_silence_snaps_forward(self):   # A3 m5: no overlap with the last silent frame
        t, clk = make_track_clock()
        t.start((16000, 1), 90000)
        t.on_video(90000, 0, False)                                            # silent frame at 90000
        self.assertEqual(t.on_audio(b"\x01", 1000), [(aac.adts_header(1, 16000, 1) + b"\x01", 90000 + FRAME)])
        clk.t += 0.064
        self.assertEqual([p for _, p in t.on_audio(b"\x02", 2024)], [90000 + 2 * FRAME])
        self.assertEqual(t.counters()["rebases"], 1)

    def test_long_gap_fills_without_backlog(self):              # Review Focus 2
        t, clk = make_track_clock()
        t.start((16000, 1), 0); t.on_video(0, 0, False); t.on_audio(b"\x01", 0)
        widest = 0
        for k in range(1, 25 * 120 + 1):                         # 120 s of video, no audio after the first frame
            clk.t += 0.04
            widest = max(widest, len(t.on_video(k * 3600, k * 3600, False)))
        self.assertLessEqual(widest, 17)                         # gap_s (1 s) worth of frames plus one: no backlog burst
        c = t.counters()
        self.assertAlmostEqual(c["silent"], 120 * 16000 / 1024, delta=20)
        self.assertEqual(c["gaps"], 1)
        self.assertLessEqual(abs(c["skew_ms"]), 64)

    def test_0x43_change_before_the_first_real_frame_goes_silent(self):      # review I1: no wrong-format audio
        t, _ = make_track_clock()
        t.start((16000, 1), 0); t.on_video(0, 0, False)
        t.on_meta((8000, 1))
        self.assertEqual(t.status, "silent")
        self.assertEqual(t.on_audio(b"\x01", 0), [])
        self.assertEqual(t.counters()["drops"], {"nometa": 1})
        t.on_meta((16000, 1))                                    # not session-final before real audio: matching turns it on
        self.assertEqual((t.status, t.counters()["late_meta"]), ("on", 1))

    def test_silent_to_on_to_other_before_real_audio_is_silent(self):
        t, _ = make_track_clock()
        t.start(None, 0); t.on_video(0, 0, False)
        t.on_meta((16000, 1)); t.on_meta((16000, 2))
        self.assertEqual(t.status, "silent")
        self.assertEqual(t.on_audio(b"\x01", 0), [])
        self.assertEqual(t.counters()["drops"], {"nometa": 1})

    def test_real_audio_resumes_after_a_gap_re_anchored_without_overlap(self):     # review m1
        t, clk = make_track_clock()
        t.start((16000, 1), 0); t.on_video(0, 0, False); t.on_audio(b"\x01", 0)
        fill = []
        for k in range(1, 51):                                   # 2 s of video, no audio: the gap opens after 1 s
            clk.t += 0.04
            fill += t.on_video(k * 3600, k * 3600, False)
        self.assertEqual(t.counters()["gaps"], 1)
        last_silent = fill[-1][1]
        out = t.on_audio(b"\x02", 777777)                        # resumed audio, an unrelated RTP clock
        self.assertEqual(len(out), 1)
        self.assertGreaterEqual(out[0][1], last_silent + FRAME)  # re-anchored on the latest video, no overlap
        self.assertLess(out[0][1], last_silent + 4 * FRAME)
        for k in range(51, 56):                                  # 0.2 s more of video: the fill has stopped
            clk.t += 0.04
            self.assertEqual(t.on_video(k * 3600, k * 3600, False), [])
        self.assertEqual([p for _, p in t.on_audio(b"\x03", 777777 + 1024)], [out[0][1] + FRAME])
        self.assertEqual(t.counters()["gaps"], 1)

    def test_fill_after_real_audio_starts_one_frame_after_the_last_real_frame(self):   # rev 5, review I6
        t, clk = make_track_clock()
        t.start((16000, 1), 0); t.on_video(0, 0, False)
        reals = []
        for k in range(10):                                      # 10 real frames, one every 64 ms
            reals += [p for _, p in t.on_audio(b"\x01", 1024 * k)]
            clk.t += 0.064
            v = round(clk.t * 90000)
            self.assertEqual(t.on_video(v, v, False), [])        # real audio flowing: no fill
        fill = []
        for k in range(1, 51):                                   # 2 s of video, no audio: the gap opens after 1 s
            clk.t += 0.04
            v = round(clk.t * 90000)
            fill += [p for _, p in t.on_video(v, v, False)]
        self.assertEqual(fill[0], reals[-1] + FRAME)             # the handover: no overlap, no hole
        self.assertEqual({b - a for a, b in zip(fill, fill[1:])}, {FRAME})
        self.assertEqual({b - a for a, b in zip(reals, reals[1:])}, {FRAME})

    def test_never_backwards(self):                             # Review Focus 4
        t, clk = make_track_clock()
        t.start((16000, 1), 90000); t.on_video(90000, 0, False)
        first = t.on_audio(b"\x01", 1000)
        self.assertEqual(t.on_audio(b"\x02", 1000), [])          # the same timestamp again: late, dropped
        clk.t -= 0.5                                             # an arrival anchor that would land 0.5 s earlier
        t.on_video(90000, 0, True)                               # a video re-base: the audio re-anchors
        again = t.on_audio(b"\x03", 99999)
        self.assertGreater(again[0][1], first[0][1])
        self.assertEqual(t.counters()["drops"]["late"], 1)


if __name__ == "__main__":
    unittest.main()
