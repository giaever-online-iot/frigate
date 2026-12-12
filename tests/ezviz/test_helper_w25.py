"""W-25 helper: the audio argument, the published and end lines (plan Task 9)."""
import _path  # noqa: F401
import json
import re
import subprocess
import unittest
from pathlib import Path
from unittest import mock

import fixtures
from fixtures import Helper, HelperCase, desc43, rfc3640, rtp_body, tlvs
from ezviz_source import audio, ledger, main, output
from test_mpegts import packets, pmt_entries


def wire(sink):
    data = sink.read_bytes()
    return data[:len(data) // 188 * 188]                          # the last packet may be cut at the stop


class HelperW25(HelperCase):
    def run_cam(self, fake_args, extra_args=()):
        sink, dump = self.tmp / "ffmpeg.stdin", self.tmp / "ffmpeg.json"
        h = Helper(self.tmp, "cam1", fake_args, ffmpeg_knobs={"stdin": sink, "dump": dump}, extra_args=extra_args)
        h.wait_ev("published", 30)
        # R9: main._published writes the ledger record inside signals.critical() and says `published audio=...` only
        # after the section exits; a TERM sent in between fires first and the line is never written. Wait for it.
        h.wait_stderr("published audio=", 10)
        h.term()
        h.wait_exit(10)
        argv = json.loads(dump.read_text())["argv"]
        return h, argv[argv.index("-hide_banner"):], wire(sink)

    def test_switch_off_argv_and_line_are_todays(self):                    # spec 5.4, S3(e)
        h, argv, ts = self.run_cam([])
        self.assertEqual(argv, output.child_argv("ff", h.url, "rtp")[1:])
        self.assertIn("ezviz-source cam1: published audio=off\n", h.stderr)
        self.assertEqual(pmt_entries(ts)[0], [(0x24, 0x0100)])
        self.assertNotIn(" audio frames=", h.stderr)                       # the end line is today's
        self.assertEqual([r for r in h.new() if "aud" in r], [])           # spec D28: no aud with the switch off
        pub = [r for r in h.new() if r["ev"] == "published"]
        self.assertEqual([(sorted(r), r["audio"]) for r in pub], [(["audio", "dur", "ev", "t"], "off")])   # spec D21

    def test_switch_on_silent_with_the_old_fake_shape(self):               # D5': no valid 0x43 -> silent, same track
        h, argv, ts = self.run_cam(["--real-shape"], ["audio"])
        self.assertEqual(argv, output.child_argv("ff", h.url, "rtp", audio=True)[1:])
        self.assertIn("ezviz-source cam1: published audio=silent aac/16000/1\n", h.stderr)
        self.assertEqual(pmt_entries(ts)[0], [(0x24, 0x0100), (0x0F, 0x0101)])
        self.assertGreater(sum(1 for p in packets(ts) if p["pid"] == 0x0101 and p["pusi"]), 50)   # ~5 s of silence
        self.assertEqual([r["audio"] for r in h.new() if r["ev"] == "published"], ["silent"])
        self.assertRegex(h.stderr, r"ezviz-source cam1: stop audio frames=0 silent=[1-9][0-9]* gaps=0 "
                                   r"drops=shape:[1-9][0-9]*,size:0,nometa:0,late:0,window:0,start:0,mutation:0 rebases=0 "
                                   r"one=0 zero=0 resid=0\.\.0 windows=0 anchor_ms=0 skew_ms=-?[0-9]+ late_meta=0 errors=0\n")
        end = [r for r in h.new() if r["ev"] == "stop"]                     # spec D28: the end record carries aud
        self.assertEqual(len(end), 1)
        aud = end[0]["aud"]
        self.assertEqual(sorted(aud), ["anchor_ms", "one", "rebases", "skew_ms", "windows", "zero"])
        self.assertTrue(all(type(v) is int for v in aud.values()), aud)
        self.assertEqual({k: aud[k] for k in ("anchor_ms", "one", "rebases", "windows", "zero")},
                         {"anchor_ms": 0, "one": 0, "rebases": 0, "windows": 0, "zero": 0})

    def test_audio_only_still_ends_no_video(self):                         # Review Focus 3; A3 I3
        tone = self.tmp / "tone.aac"
        subprocess.run([fixtures.real_ffmpeg(), "-v", "error", "-f", "lavfi", "-i", "sine=f=440:r=16000:d=10",
                        "-c:a", "aac", "-b:a", "32k", "-ac", "1", "-f", "adts", "-y", str(tone)], check=True, timeout=60)
        h = Helper(self.tmp, "cam1", ["--real-shape", "--audio", str(tone), "--no-video-after-s", "8"],
                   extra_args=["audio"])
        h.wait_ev("published", 30)
        end = h.wait_ev("session_end", 40)
        h.wait_exit(10)
        self.assertEqual((h.rc, end.get("why")), (75, "no_video"), h.new())
        self.assertEqual([r["audio"] for r in h.new() if r["ev"] == "published"], ["on"])
        gap = end["t"] - h.stats()["no_video_at"]
        self.assertGreaterEqual(gap, 19.0, f"gap {gap:.2f} s")
        self.assertLessEqual(gap, 24.0, f"gap {gap:.2f} s")
        self.assertIn("ezviz-source cam1: published audio=on aac/16000/1\n", h.stderr)
        self.assertGreater(h.stats()["audio_after_no_video"], 200)          # the AAC kept coming for ~20 s
        m = re.search(r"session_end no_video audio frames=([0-9]+) ", h.stderr)
        self.assertGreater(int(m.group(1)), 200)                            # and the helper wrote it: write_audio ran

    def test_bad_third_argument_is_usage(self):
        for extra in (["audio=on"], ["AUDIO"], ["audio", "x"]):
            with self.subTest(extra=extra):
                h = Helper(self.tmp / "-".join(extra), "cam1", None, extra_args=extra)
                h.wait_exit(10)
                self.assertEqual(h.rc, 64, h.stderr)
                self.assertEqual(h.new(), [])                               # no ledger write
                self.assertIn("ezviz-source: usage: ezviz-source <name> <rtsp://127.0.0.1:...> [audio]\n", h.stderr)


URL = "rtsp://127.0.0.1:8554/cam1"
IDR = b"\x00\x00\x00\x01\x26\x01\x80abc"
VALID = rtp_body(104, 1, 0, rfc3640(b"\x01" * 9), ext=tlvs(desc43(16000, 1)))      # a valid AAC body with a matching 0x43


class AudioStep(unittest.TestCase):
    """The audio part of the per-body step, in process (the fake camera has no valid audio until Task 10)."""

    def setUp(self):
        tmp = str(fixtures.tmpdir(self))
        self.h = main.Helper("cam1", URL, True)
        self.h.out = output.Output(fixtures.fake_ffmpeg(tmp), URL, mode="rtp", audio=audio.AudioTrack())
        self.addCleanup(self.h.out.close, 0.2)

    def test_late_0x43_within_the_hold_publishes_silent_and_counts_late_meta(self):   # spec 5.5 / review m3
        self.h.out.write_au(IDR, True, 0)
        self.h._audio_step(VALID, {})                                    # the 0x43 arrives after the first IDR
        self.assertEqual(self.h.out.audio_status, "on")
        self.assertEqual(self.h._published_text(), "published audio=silent aac/16000/1")   # as at the first IDR
        self.assertRegex(self.h._audio_end(), r" skew_ms=-?[0-9]+ late_meta=1 errors=0$")

    def test_published_record_is_the_status_at_the_first_idr(self):       # spec D21: the published line's own value
        self.h.lp = Path(fixtures.tmpdir(self)) / "cam1.ledger"
        self.h.out.write_au(IDR, True, 0)
        self.h._audio_step(VALID, {})                                    # 0x43 after the IDR: on now, silent at the IDR
        self.h._published()
        self.assertEqual(ledger.read_path(self.h.lp)[-1],
                         {"t": mock.ANY, "ev": "published", "dur": None, "audio": "silent"})

    def test_aud_is_the_end_lines_numbers(self):                          # spec D27, D28
        self.h.out.write_au(IDR, True, 0)
        self.h._audio_step(VALID, {})
        aud = self.h._aud()
        line = self.h._audio_end()
        for k, v in aud.items():
            self.assertIn(f" {k}={v} ", line + " ")
        self.assertIsNone(main.Helper("cam1", URL, False)._aud())          # switch off: no aud

    def test_aud_and_the_end_line_carry_each_counter_in_its_own_place(self):   # branch review M1: distinct, non-zero
        c = {"frames": 11, "silent": 12, "gaps": 13, "drops": {"nometa": 14, "late": 15, "window": 16, "start": 17,
                                                               "mutation": 18},
             "rebases": 19, "late_meta": 20, "skew_ms": -21, "one": 22, "zero": 23, "rmin": -24, "rmax": 25,
             "windows": 26, "anchor_ms": 27}
        self.h.out.audio_counters = lambda: c
        self.h.route.drops.update(shape=28, size=29)
        self.h.audio_errors = 30
        self.assertEqual(self.h._aud(), {"skew_ms": -21, "anchor_ms": 27, "rebases": 19, "one": 22, "zero": 23,
                                         "windows": 26})
        self.assertEqual(self.h._audio_end(),
                         " audio frames=11 silent=12 gaps=13 drops=shape:28,size:29,nometa:14,late:15,window:16,"
                         "start:17,mutation:18 rebases=19 one=22 zero=23 resid=-24..25 windows=26 anchor_ms=27 skew_ms=-21"
                         " late_meta=20 errors=30")

    def test_aud_never_raises(self):
        self.h.out.audio_counters = lambda: 1 / 0
        self.assertIsNone(self.h._aud())

    def test_0x43_known_at_the_first_idr_publishes_on(self):
        self.h._audio_step(VALID, {})                                    # before any IDR: stored
        self.h.out.write_au(IDR, True, 0)
        self.assertEqual(self.h._published_text(), "published audio=on aac/16000/1")
        self.assertRegex(self.h._audio_end(), r" late_meta=0 errors=0$")

    def test_an_audio_path_exception_is_counted_and_the_session_goes_on(self):          # D6
        self.h.out.write_au(IDR, True, 0)

        def boom(body, desc):
            raise ValueError("synthetic")
        self.h.route.push = boom
        self.h._audio_step(VALID, {})
        self.h._audio_step(VALID, {})
        self.h.out.write_au(IDR, True, 3600)                              # video keeps flowing
        self.assertRegex(self.h._audio_end(), r" errors=2$")

    def test_ffmpeg_exit_is_not_swallowed(self):
        def boom(body, desc):
            raise output.OutputStalled("x")
        self.h.route.push = boom
        with self.assertRaises(output.OutputStalled):
            self.h._audio_step(VALID, {})

    def test_switch_off_published_text_and_no_suffix(self):
        h = main.Helper("cam1", URL)
        h.out = output.Output(fixtures.fake_ffmpeg(str(fixtures.tmpdir(self))), URL, mode="rtp")
        self.addCleanup(h.out.close, 0.2)
        self.assertEqual(h._published_text(), "published audio=off")
        self.assertEqual(h._audio_end(), "")
