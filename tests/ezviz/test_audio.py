# tests/ezviz/test_audio.py: the audio clock (spec 5.2, D23) and the audio track (5.5, D5', D26, D27)
import _path  # noqa: F401
import math
import random
import statistics
import unittest

from ezviz_source import aac, audio

FRAME = 5760                                           # 1024 samples at 16 kHz, in 90 kHz ticks
SILENT_ADTS = aac.adts_header(4, 16000, 1) + aac.SILENT_AU[(16000, 1)]
B = 0x3E8A11C0                                         # an audio epoch that is not the video's
V0 = 123456789                                         # the video's RTP epoch


class Clk:
    def __init__(self, t=100.0):
        self.t = t

    def __call__(self):
        return self.t


def make_track_clock(clock="arrival", anchor_s=1.0):
    clk = Clk()
    return audio.AudioTrack(16000, 1, clock, 1.0, now=clk, anchor_s=anchor_s), clk


# The candidate step shapes of findings GB2 a (docs/w25-gb2/shapes.py): k is the frame index.
SHAPES = {
    "1024": lambda k: (B + 1024 * k) % 2**32,
    "1024sh": lambda k: (round(16000 * V0 / 90000) + 480 + 1024 * k) % 2**32,   # cam1: the video's epoch, +30 ms
    "tick10": lambda k: (B + 160 * math.floor(6.4 * k + 1e-9)) % 2**32,       # cam2's stand-in: a 10-ms tick
    "pair": lambda k: (B + 2048 * (k // 2)) % 2**32,
    "90k": lambda k: (B + 5760 * k) % 2**32,
}


def session(shape="1024", mode="arrival", seconds=30, first_late=0.0, vlate=0.0, jitter=0.008, hold=False,
            lost=None, gap=None, seed=7, track=None):
    """A camera session through AudioTrack with an injected clock: a picture every 40 ms (capture T0 + 0.04 i, PTS
    90000 + 3600 i), an audio frame every 64 ms (capture T0 + 0.03 + 0.064 k), each arriving 0..jitter s after its
    capture, in order per stream (TCP). first_late / vlate: the audio / video due before T0 + late is held until then.
    hold: every stream held from 10.045 to 10.545 s of each 20 s. lost: an audio index the camera skips. gap: (from, to)
    seconds with no audio. Returns (lip-sync errors in ms by capture second, every PTS written, counters)."""
    rnd = random.Random(seed)
    clk = Clk(0.0)
    tr = track or audio.AudioTrack(16000, 1, mode, 1.0, now=clk)
    if track is not None:
        tr._now = clk
    t0, f = 0.9, SHAPES[shape]

    def held(c, a):
        if hold:
            s = (c - t0) % 20.0
            if 10.045 <= s < 10.545:
                a = max(a, c - s + 10.545)
        return a
    ev, prev = [], [0.0, 0.0]
    for i in range(int(seconds / 0.040)):
        c = t0 + 0.040 * i
        a = held(c, max(c + rnd.uniform(0, 0.002), t0 + vlate if c < t0 + vlate else 0.0))
        prev[0] = a = max(a, prev[0] + 1e-4)
        ev.append((a, 0, i))
    for k in range(int(seconds / 0.064)):
        c = t0 + 0.03 + 0.064 * k
        if k == lost or (gap and gap[0] <= c - t0 < gap[1]):
            continue
        a = held(c, max(c + rnd.uniform(0, jitter), t0 + first_late if c < t0 + first_late else 0.0))
        prev[1] = a = max(a, prev[1] + 1e-4)
        ev.append((a, 1, k))
    out, err, started, fed = [], {}, False, 0
    for t, kind, x in sorted(ev):
        clk.t = t
        if kind == 0:
            pts = 90000 + 3600 * x
            if not started:
                tr.start((16000, 1), pts)
                started = True
            out += [p for _, p in tr.on_video(pts, (V0 + 3600 * x) % 2**32, False)]
        elif started:
            fed += 1
            for _, p in tr.on_audio(b"\x01" * 9, f(x)):
                out.append(p)
                err[0.03 + 0.064 * x] = (p - 90000 - (0.03 + 0.064 * x) * 90000) / 90
    return err, out, {**tr.counters(), "fed": fed}       # fed: the audio frames the track was given


def lip(err, lo=5.0, hi=25.0):
    return statistics.median(e for t, e in err.items() if lo <= t < hi)


class Clock(unittest.TestCase):
    def _begun(self, rtp=0):
        c = audio.AudioClock(16000, "arrival")
        c.begin(rtp)
        return c

    def test_steps_of_one_frame(self):
        c = self._begun(5000)
        self.assertEqual([c.pos(5000 + k * 1024) for k in range(1, 3)], [FRAME, 2 * FRAME])

    def test_jitter_within_one_ms_is_a_step(self):
        c = self._begun()
        self.assertEqual(c.pos(1024 + 16), round(1040 * 90000 / 16000))
        self.assertEqual((c.rebases, c.one), (0, 0))

    def test_two_frames_missing_is_a_step(self):
        self.assertEqual(self._begun().pos(3 * 1024), 3 * FRAME)

    def test_jump_rebases(self):
        c = self._begun()
        self.assertIsNone(c.pos(0x7000_0000))
        self.assertEqual((c.rebases, c.needs_anchor), (1, True))
        self.assertIsNone(c.pos(0x7000_0000 + 1024))                  # nothing until begin() again
        c.begin(0x7000_0000)
        self.assertEqual((c.needs_anchor, c.pos(0x7000_0000 + 1024)), (False, FRAME))

    def test_wrap_is_a_step(self):
        self.assertEqual(self._begun(2**32 - 512).pos(512), FRAME)

    def test_a_repeated_timestamp_keeps_the_position_and_counts_zero(self):    # the track drops it as late; D27, I1
        c = self._begun()
        c.pos(1024)
        self.assertEqual((c.pos(1024), c.rebases, c.zero), (FRAME, 0, 1))

    def test_shared_base_uses_the_library_arithmetic(self):
        from pyezvizapi.streaming.media.rtp_timing import shared_rtp_clock_offsets
        for v, a in ((90000, 16000), (2**32 - 3600, 2**32 - 640), (5, 2**32 - 100), (180000, 32000 + 160), (0, 160)):
            c = audio.AudioClock(16000, "shared")
            vo, ao = shared_rtp_clock_offsets(v, a, 16000)
            self.assertEqual(c.shared_base(10**7, v, a), 10**7 + ao - vo, (v, a))

    def test_shared_out_of_bound_is_none_and_counted(self):
        c = audio.AudioClock(16000, "shared")
        self.assertEqual((c.shared_base(0, 0, 10**9), c.fallbacks), (None, 1))

    def test_bad_mode(self):
        with self.assertRaises(ValueError):
            audio.AudioClock(16000, "wall")

    def test_pos_before_begin_is_none(self):
        self.assertIsNone(audio.AudioClock(16000, "arrival").pos(0))

    # Task 5 review N1: one second in the 1/den units is TICKS * den, at every rate.
    def test_shared_bound_at_16k_accepts_the_bound_and_falls_back_one_past(self):
        c = audio.AudioClock(16000, "shared")                        # num 45, den 8: d = 45 * a - 8 * v
        self.assertEqual((c.shared_base(0, 0, 16000), c.fallbacks), (90000, 0))     # d == 720000
        self.assertEqual((c.shared_base(0, 28, 16005), c.fallbacks), (None, 1))     # d == 720001

    def test_shared_bound_scales_with_the_rate(self):
        c = audio.AudioClock(44100, "shared")                        # num 100, den 49: the bound is 90000 * 49
        self.assertEqual((c.shared_base(0, 0, 44100), c.fallbacks), (90000, 0))     # d == 4410000
        self.assertEqual((c.shared_base(0, 51, 44125), c.fallbacks), (None, 1))     # d == 4410001

    # Task 5 review N2, ported to D23 (rev 9 r3): each step rule on its own.
    def test_step_of_1000_samples_is_one_frame(self):                # was: rebases (D23 takes it, residual -24)
        c = self._begun()
        self.assertEqual(c.pos(1000), FRAME)
        self.assertEqual((c.rebases, c.needs_anchor, c.one, c.rmin, c.rmax), (0, False, 1, -24, 0))

    def test_step_under_the_lower_bound_rebases_even_when_near_a_frame_multiple(self):
        c = self._begun()                                            # 8: residual -1016, beyond half a frame
        self.assertIsNone(c.pos(8))
        self.assertEqual((c.rebases, c.one), (1, 0))

    def test_step_at_the_lower_bound_is_a_step(self):
        c = self._begun()
        self.assertEqual(c.pos(1008), round(1008 * 90000 / 16000))
        self.assertEqual((c.rebases, c.one), (0, 0))

    def test_step_off_a_frame_by_more_than_a_millisecond_is_one_frame(self):    # was: rebases (D23, residual +17)
        c = self._begun()
        self.assertEqual(c.pos(1024 + 17), FRAME)
        self.assertEqual((c.rebases, c.one, c.rmax), (0, 1, 17))

    def test_whole_frame_steps_at_the_cap_are_steps_and_above_it_rebase(self):
        from ezviz_source.constants import SOCKET_TIMEOUT_S
        cap = int(SOCKET_TIMEOUT_S * 16000)
        ok = cap // 1024 * 1024                                      # the largest whole-frame step at or under the cap
        c = self._begun()
        c.pos(ok)
        self.assertEqual(c.rebases, 0)
        c = self._begun()
        self.assertIsNone(c.pos(ok + 1024))
        self.assertEqual(c.rebases, 1)

    # D23
    def test_tick10_steps_are_one_frame_each_with_no_rebase(self):
        c = self._begun(SHAPES["tick10"](0))
        got = [c.pos(SHAPES["tick10"](k)) for k in range(1, 2001)]
        self.assertEqual({b - a for a, b in zip([0] + got, got)}, {FRAME})
        self.assertEqual((c.rebases, c.zero, c.one, c.rmin, c.rmax), (0, 0, 2000, -128, 0))   # 960 or 1120: never whole

    def test_a_one_frame_step_across_the_wrap(self):                 # plan rev 9 Review Focus 1: cam2 wraps in 74.5 h
        c = self._begun(2**32 - 480)
        self.assertEqual((c.pos(480), c.pos(480 + 1120)), (FRAME, 2 * FRAME))   # 960 across the wrap, then 1120
        self.assertEqual((c.rebases, c.one, c.rmin, c.rmax), (0, 2, -64, 32))

    def test_a_residual_past_half_a_frame_rebases(self):
        c = self._begun()
        for k in range(1, 6):                                       # +100 each: 100..500, then 600 > 512
            self.assertEqual(c.pos(1124 * k), k * FRAME)
        self.assertIsNone(c.pos(1124 * 6))
        self.assertEqual((c.rebases, c.one, c.rmax), (1, 5, 500))

    def test_a_lost_frame_on_a_tick10_shape_rebases(self):
        c = self._begun(SHAPES["tick10"](0))
        for k in range(1, 50):
            c.pos(SHAPES["tick10"](k))
        self.assertIsNone(c.pos(SHAPES["tick10"](51)))              # frame 50 lost: the residual passes 512
        self.assertEqual(c.rebases, 1)

    def test_cam1_shape_positions_are_the_revision_7_rule_frame_for_frame(self):   # D23 is reached only where it declined
        rnd = random.Random(3)
        ts, c = [B], self._begun(B)
        for _ in range(3000):
            ts.append((ts[-1] + 1024 * rnd.choice((1, 1, 1, 2)) + rnd.randint(-16, 16)) % 2**32)
        got = [c.pos(t) for t in ts[1:]]
        want, p = [], 0
        for a, b in zip(ts, ts[1:]):
            p += round(((b - a) % 2**32) * 90000 / 16000)
            want.append(p)
        self.assertEqual((got, c.one, c.rebases), (want, 0, 0))

    def test_a_90k_shape_still_rebases_on_every_frame(self):
        c = self._begun(SHAPES["90k"](0))
        for k in range(1, 20):
            self.assertIsNone(c.pos(SHAPES["90k"](k)))
            c.begin(SHAPES["90k"](k))
        self.assertEqual((c.rebases, c.one), (19, 0))

    def test_begin_resets_the_residual(self):
        c = self._begun()
        c.pos(1024 + 400)                                            # residual 400
        c.begin(10**6)
        self.assertEqual(c.pos(10**6 + 1024 + 400), FRAME)           # 400 again, not 800: no re-base
        self.assertEqual((c.rebases, c.rmax), (0, 400))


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
        t, clk = make_track_clock(anchor_s=0.0)                     # a zero window: the first frame is written
        t.start((16000, 1), 0); t.on_video(0, 0, False)
        self.assertEqual(t.on_audio(b"\x01", 0), [])                   # at the fill's PTS: dropped (start)
        clk.t += 0.064
        self.assertEqual(len(t.on_audio(b"\x01", 1024)), 1)
        t.on_meta((8000, 1)); t.on_meta((16000, 1))
        self.assertEqual((t.status, t.counters()["drops"]["mutation"]), ("silent", 1))

    def test_silence_from_the_first_idr_until_real_audio(self):   # A3 I4: the silent track starts at the IDR's PTS
        t, _ = make_track_clock()
        t.start((16000, 1), 90000)
        self.assertEqual([p for _, p in t.on_video(90000, 0, False)], [90000])
        self.assertEqual([p for _, p in t.on_video(113040, 2070, False)], [95760, 101520, 107280, 113040])
        self.assertEqual(t.on_video(116000, 2340, False), [])                  # never past the latest video PTS

    def test_long_gap_fills_without_backlog(self):              # Review Focus 2
        t, clk = make_track_clock()
        t.start((16000, 1), 0)
        for k in range(40):                                      # 2.5 s of video and audio: the window closes at 1 s
            clk.t = 100.0 + 0.064 * k
            v = round(0.064 * k * 90000)
            t.on_video(v, v, False)
            t.on_audio(b"\x01", 1024 * k)
        self.assertGreater(t.counters()["frames"], 0)
        widest, v = 0, round(0.064 * 39 * 90000)
        for k in range(1, 25 * 120 + 1):                         # 120 s of video, no audio
            clk.t += 0.04
            widest = max(widest, len(t.on_video(v + k * 3600, k * 3600, False)))
        self.assertLessEqual(widest, 17)                         # gap_s (1 s) worth of frames plus one: no backlog burst
        c = t.counters()
        self.assertAlmostEqual(c["silent"], 120 * 16000 / 1024, delta=40)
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

    def test_written_pts_strictly_increase_and_tile_through_every_handover(self):     # rev 5 I6, review m1; D26
        for kw in ({}, {"gap": (10.0, 12.5)}, {"first_late": 0.255}, {"hold": True}, {"lost": 150}):
            with self.subTest(**kw):
                _, out, c = session("tick10", seconds=30, **kw)
                self.assertTrue(all(b > a for a, b in zip(out, out[1:])))
                self.assertEqual(c["drops"].get("late", 0), 0)
                self.assertEqual(c["frames"] + sum(c["drops"].values()), c["fed"])   # R4: no frame lost uncounted

    def test_real_audio_resumes_after_a_gap_through_a_new_window(self):          # review m1, D26
        err, out, c = session("1024", seconds=30, gap=(10.0, 12.5))
        self.assertEqual((c["gaps"], c["windows"]), (1, 2))
        self.assertLess(abs(lip(err, 15, 25) - lip(err, 2, 9.9)), 2)
        self.assertEqual(set(t for t in err if 10.0 <= t < 13.5), set())          # the gap, then its 1-s window

    def test_a_video_rebase_opens_a_window(self):                 # Review Focus 4; D26
        t, clk = make_track_clock()
        t.start((16000, 1), 90000)
        for k in range(30):                                      # 1.9 s: the first window closes
            clk.t = 100.0 + 0.064 * k
            t.on_video(90000 + 5760 * k, 5760 * k, False)
            t.on_audio(b"\x01", 1024 * k)
        written = t.counters()["frames"]
        self.assertGreater(written, 0)
        clk.t += 0.064
        t.on_video(90000 + 5760 * 30, 0, True)                   # a video re-base
        self.assertEqual(t.on_audio(b"\x02", 1024 * 30), [])     # watched, not written
        self.assertEqual(t.counters()["drops"]["window"], 16 + 1)

    # D26: the start lateness (A6 C1) and the ratchet (D23)
    def test_a_late_first_frame_does_not_reach_the_session(self):
        for shape, mode in (("1024", "arrival"), ("tick10", "arrival"), ("1024sh", "shared"), ("1024sh", "arrival")):
            on_time = lip(session(shape, mode)[0])
            for late in (0.142, 0.255):
                with self.subTest(shape=shape, mode=mode, late=late):
                    err, out, c = session(shape, mode, first_late=late)
                    self.assertLess(abs(lip(err) - on_time), 2)
                    self.assertEqual((c["windows"], c["rebases"], c["zero"]), (1, 0, 0))

    def test_a_late_first_picture_does_not_move_the_sound(self):
        on_time = lip(session("1024")[0])
        self.assertLess(abs(lip(session("1024", vlate=0.255)[0]) - on_time), 2)

    def test_the_anchor_holds_under_40_ms_of_arrival_jitter(self):
        err, _, c = session("1024", jitter=0.040)
        self.assertLess(abs(lip(err)), 5)

    def test_a_hold_does_not_ratchet_the_sound(self):            # D23's ratchet test, on the D26 track
        err, _, c = session("tick10", seconds=40, hold=True)
        self.assertLess(abs(lip(err, 11, 19) - lip(err, 2, 9.9)), 1)
        self.assertLess(abs(lip(err, 31, 39) - lip(err, 2, 9.9)), 1)
        self.assertEqual(c["rebases"], 0)

    def test_an_on_time_cam1_session_counts_nothing_absorbed(self):   # rev 9 r3: the prototype's zero=1 slip
        err, out, c = session("1024")
        self.assertEqual((c["zero"], c["one"], c["rebases"], c["windows"], c["rmin"], c["rmax"]), (0, 0, 0, 1, 0, 0))
        self.assertEqual(c["drops"].get("late", 0), 0)
        self.assertLessEqual(c["anchor_ms"], 1)

    def test_tick10_counts_its_one_frame_steps(self):
        _, _, c = session("tick10")
        self.assertEqual((c["zero"], c["rebases"], c["rmin"], c["rmax"]), (0, 0, -128, 0))
        self.assertGreater(c["one"], 300)

    def test_the_pair_shape_drops_half_and_counts_zero(self):    # A6 I1
        _, _, c = session("pair")
        self.assertGreater(c["zero"], 200)
        self.assertGreater(c["drops"]["late"], 200)

    def test_the_window_watches_one_second_and_drops_behind_the_floor(self):
        t, clk = make_track_clock()
        t.start((16000, 1), 90000)
        wrote = []
        for k in range(20):
            clk.t = 100.0 + 0.064 * k
            v = 90000 + 5760 * k
            t.on_video(v, v, False)
            wrote += t.on_audio(b"\x01", 1024 * k)
        c = t.counters()
        self.assertEqual(c["drops"]["window"], 16)               # frames 0-15 arrive inside the first second
        self.assertEqual(c["windows"], 1)
        self.assertEqual(len(wrote) + c["drops"].get("start", 0), 4)
        self.assertGreaterEqual(wrote[0][1], 90000 + 5760 * 16)   # never at or behind the fill

    def test_a_frame_less_than_one_frame_past_the_last_pts_is_dropped(self):   # plan review M4: the floor is last + frame
        t, clk = make_track_clock()
        t.start((16000, 1), 90000)
        for k in range(20):
            clk.t = 100.0 + 0.064 * k
            t.on_video(90000 + 5760 * k, 5760 * k, False)
            t.on_audio(b"\x01", 1024 * k)
        last = t._last_pts
        clk.t += 0.064
        self.assertEqual(t.on_audio(b"\x02", 1024 * 19 + 1008), [])   # a whole step 16 samples short: last + 5670 ticks
        self.assertEqual(t.counters()["drops"].get("late"), 1)
        self.assertEqual(t._last_pts, last)

    def run_late_window(self, on_time_from):
        """Audio 50 ms late until frame on_time_from, then on time; pictures on time throughout."""
        t, clk = make_track_clock()
        t.start((16000, 1), 90000)
        for k in range(on_time_from + 20):
            clk.t = 100.0 + 0.064 * k
            t.on_video(90000 + 5760 * k, 5760 * k, False)
            clk.t += 0.05 if k < on_time_from else 0.0
            t.on_audio(b"\x01", 1024 * k)
        return t.counters()

    def test_anchor_ms_reads_the_check_period_after_the_window(self):   # plan review M5: D27's window + 10 s
        self.assertEqual(self.run_late_window(20)["anchor_ms"], 50)     # on time 0.2 s after the commit: counted
        self.assertEqual(self.run_late_window(180)["anchor_ms"], 0)     # on time only past the 10 s: not counted

    def test_anchor_ms_is_the_largest_over_the_sessions_windows(self):   # branch review I2: D27, every window counts
        t, clk = make_track_clock()
        t.start((16000, 1), 90000)
        for k in range(110):
            clk.t = 100.0 + 0.064 * k
            t.on_video(90000 + 5760 * k, 5760 * k, False)
            if 40 <= k < 70:                                      # 1.9 s of video only: a gap ends the first window
                continue
            clk.t += 0.05 if k < 20 else 0.0                      # the first window 50 ms late, the second on time
            t.on_audio(b"\x01", 1024 * k)
        c = t.counters()
        self.assertEqual((c["windows"], c["gaps"]), (2, 1))
        self.assertEqual(c["anchor_ms"], 50)                      # the first window's, not only the last one's 0

    def test_a_window_whose_audio_stops_starts_over(self):
        t, clk = make_track_clock()
        t.start((16000, 1), 0)
        for k in range(5):                                       # 0.3 s of audio, then 2 s of video only
            clk.t = 100.0 + 0.064 * k
            t.on_video(5760 * k, 5760 * k, False)
            t.on_audio(b"\x01", 1024 * k)
        for k in range(5, 40):
            clk.t = 100.0 + 0.064 * k
            t.on_video(5760 * k, 5760 * k, False)
        clk.t += 0.064
        self.assertEqual(t.on_audio(b"\x02", 10**6), [])        # opens a new window, not a stale commit
        self.assertEqual((t.counters()["windows"], t.counters()["gaps"]), (0, 0))

    def test_a_window_whose_audio_stops_starts_over_on_a_whole_frame_step(self):   # branch review I3: no D23 re-base
        t, clk = make_track_clock()
        t.start((16000, 1), 0)
        for k in range(5):                                       # 0.3 s of audio, then 2 s of video only
            clk.t = 100.0 + 0.064 * k
            t.on_video(5760 * k, 5760 * k, False)
            t.on_audio(b"\x01", 1024 * k)
        for k in range(5, 40):
            clk.t = 100.0 + 0.064 * k
            t.on_video(5760 * k, 5760 * k, False)
        wrote = []
        for j in range(40):                                      # stamps go on by frame count: a step of one frame
            clk.t = 100.0 + 0.064 * (40 + j)
            t.on_video(5760 * (40 + j), 5760 * (40 + j), False)
            wrote += t.on_audio(b"\x02", 1024 * (5 + j))
        c = t.counters()
        self.assertEqual(c["rebases"], 0)                        # only the abandonment can open the new window
        self.assertEqual((c["windows"], c["gaps"]), (1, 0))
        self.assertLessEqual(c["drops"].get("start", 0), 1)      # the new window's own floor at most, not a stale commit
        self.assertEqual(c["drops"]["window"], 5 + 16)           # the stale window's 5, the new window's 1 s
        self.assertEqual(c["frames"], len(wrote))
        self.assertGreaterEqual(len(wrote), 20)

    def test_anchor_ms_reports_a_late_anchor(self):
        t, clk = make_track_clock()
        t._estimate = lambda w: round(90000 * (w["min_a"] - w["min_v"]))
        err, _, c = session("1024", track=t)
        self.assertLessEqual(c["anchor_ms"], 1)
        t2, _ = make_track_clock()
        real = t2._estimate
        calls = []

        def late_once(w):
            calls.append(1)
            return real(w) + (4500 if len(calls) == 1 else 0)    # the committed anchor 50 ms late
        t2._estimate = late_once
        _, _, c2 = session("1024", track=t2)
        self.assertEqual(c2["anchor_ms"], 50)


if __name__ == "__main__":
    unittest.main()
