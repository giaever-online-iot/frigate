"""W-25 K2 check, the pure parts (plan Task 12b, spec §7.1). No go2rtc, no camera."""
import _path  # noqa: F401
import itertools
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import k2_check as k

ON_LOG = """k2-argv -hide_banner -loglevel info -analyzeduration 500000 -f mpegts -i pipe:0 -map 0:v -map 0:a? -c:v copy
Input #0, mpegts, from 'pipe:0':
  Duration: N/A, start: 1.400000, bitrate: N/A
  Program 1
  Stream #0:0[0x100]: Video: hevc (Main) ([36][0][0][0] / 0x0024), yuv420p(tv), 1920x1080, 25 fps, 25 tbr, 90k tbn
  Stream #0:1[0x101]: Audio: aac (LC) ([15][0][0][0] / 0x000F), 16000 Hz, mono, fltp, 1 kb/s
Stream mapping:
  Stream #0:0 -> #0:0 (copy)
  Stream #0:1 -> #0:1 (aac (native) -> aac (native))
Output #0, rtsp, to 'rtsp://127.0.0.1:1/cam1':
  Stream #0:0: Video: hevc (Main), yuv420p(tv), 1920x1080, q=2-31, 25 fps, 25 tbr, 90k tbn
  Stream #0:1: Audio: aac (LC), 16000 Hz, mono, fltp, 32 kb/s
"""
OFF_LOG = ON_LOG.replace(
    "  Stream #0:1[0x101]: Audio: aac (LC) ([15][0][0][0] / 0x000F), 16000 Hz, mono, fltp, 1 kb/s\n", "")
MEDIAS_ON = ["audio, recvonly, MPEG4-GENERIC/16000", "video, recvonly, H265"]
REF = (1920, 1080, 25.0)


AUD = {"skew_ms": -8, "anchor_ms": 3, "rebases": 0, "one": 0, "zero": 0, "windows": 1}


def sess(log=ON_LOG, medias=MEDIAS_ON, published="on", frames10=250, aud=AUD):
    return {**k.input_streams(log), "medias": medias, "published": published, "frames10": frames10, "aud": aud}


class InputStreams(unittest.TestCase):
    def test_switch_on_input(self):
        self.assertEqual(k.input_streams(ON_LOG), {"video": (1920, 1080, 25.0), "audio": (16000, "mono"), "nocodec": 0})

    def test_the_output_section_is_not_read(self):    # order of this suite's logs (Stream mapping first): OFF_LOG's output lists audio
        self.assertIsNone(k.input_streams(OFF_LOG)["audio"])

    def test_the_output_section_is_not_read_in_the_old_log_order(self):   # older ffmpeg: Output #0 before Stream mapping
        head, rest = OFF_LOG.split("Stream mapping:\n")
        mapping, output = rest.split("Output #0")
        swapped = head + "Output #0" + output + "Stream mapping:\n" + mapping
        self.assertLess(swapped.index("Output #0"), swapped.index("Stream mapping:"))
        self.assertIn("Audio: aac (LC), 16000 Hz", swapped)                # the output's audio line is there to be misread
        self.assertIsNone(k.input_streams(swapped)["audio"])
        self.assertEqual(k.input_streams(swapped)["video"], (1920, 1080, 25.0))

    def test_codec_parameter_line(self):
        log = ON_LOG + "[mpegts @ 0x1] Could not find codec parameters for stream 1 (Audio: aac)\n"
        self.assertEqual(k.input_streams(log)["nocodec"], 1)


class Judge(unittest.TestCase):
    def test_aud_never_changes_the_k2_verdict(self):         # branch review I1, controller ruling: spec 7.1's list only
        self.assertEqual(k.judge(sess(aud={**AUD, "anchor_ms": 41}), "on", REF, ("on",)), [])
        self.assertEqual(k.judge(sess(aud=None), "on", REF, ("on",)), [])
        self.assertEqual(k.judge(sess(OFF_LOG, ["video, recvonly, H265"], "off"), "off", REF, ("off",)), [])

    def test_aud_verdict(self):                              # W-25 rev 9: spec D27, D28, S4; review r2; I1 ruling
        self.assertEqual(k.aud_verdict(sess(aud={**AUD, "anchor_ms": 40}), "on"), "ok")
        self.assertEqual(k.aud_verdict(sess(aud={**AUD, "anchor_ms": 41}), "on"), "over")
        self.assertEqual(k.aud_verdict(sess(aud=None), "on"), "unread")          # r2: no aud is not a pass
        self.assertEqual(k.aud_verdict(sess(OFF_LOG, aud=None), "off"), "ok")
        self.assertEqual(k.aud_verdict(sess(OFF_LOG), "off"), "unexpected")     # an audio clock with the switch off

    def test_aud_of(self):
        end = {"t": 1.0, "ev": "stop", "dur": 9.0, "aud": AUD}
        self.assertEqual(k.aud_of([{"t": 0.5, "ev": "published"}, end]), AUD)
        self.assertIsNone(k.aud_of([{"t": 0.5, "ev": "published"}]))               # no end record (F3: rc -14)
        self.assertIsNone(k.aud_of([{**end, "aud": {**AUD, "zero": "0"}}]))      # not integers: unread
        self.assertIsNone(k.aud_of([{**end, "aud": {"anchor_ms": 3}}]))          # not the six keys
        self.assertIsNone(k.aud_of([{**end, "aud": {**AUD, "extra": 0}}]))       # review M2: exactly the six
        self.assertEqual(k.aud_of([end, {**end, "aud": {**AUD, "anchor_ms": 99}}, {"t": 2.0, "ev": "logout"}])["anchor_ms"],
                         99)                                                  # the last end record's; a logout is none

    def test_fmt_gives_the_aud_numbers_in_spec_7_1s_form(self):   # branch review I1 (M3): spec 7.1's tokens
        aud = {"skew_ms": -8, "anchor_ms": 3, "rebases": 4, "one": 5, "zero": 6, "windows": 7}
        line = k.fmt("cam1", 1, 5, "on", sess(aud=aud), REF, [])
        self.assertIn(" frames10=250 anchor_ms=3 rebases=4 one=5 zero=6 windows=7 aud_verdict=ok ok", line)
        self.assertNotIn("skew_ms", line)
        self.assertIn(" anchor_ms=- rebases=- one=- zero=- windows=- aud_verdict=ok ok",
                      k.fmt("cam1", 1, 5, "off", sess(OFF_LOG, aud=None), REF, []))
        self.assertTrue(k.fmt("cam1", 1, 5, "on", sess(aud={**aud, "anchor_ms": 41}), REF, []).endswith(
            " anchor_ms=41 rebases=4 one=5 zero=6 windows=7 aud_verdict=over ok"))    # over 40: the session stays K2 ok
        self.assertTrue(k.fmt("cam1", 1, 5, "on", sess(aud=None), REF, ["frames10"]).endswith(
            " anchor_ms=- rebases=- one=- zero=- windows=- aud_verdict=unread FAIL frames10"))

    def test_a_good_session_on_and_off(self):
        self.assertEqual(k.judge(sess(), "on", REF, ("on",)), [])
        self.assertEqual(k.judge(sess(OFF_LOG, ["video, recvonly, H265"], "off", aud=None), "off", REF, ("off",)), [])

    def test_each_failure_is_named(self):
        self.assertEqual(k.judge(sess(OFF_LOG), "on", REF, ("on",)), ["audio"])             # the probe missed it
        self.assertEqual(k.judge(sess(aud=None), "off", REF, ("off",)), ["audio", "medias", "published"])
        self.assertEqual(k.judge(sess(), "on", (1280, 720, 25.0), ("on",)), ["video"])
        self.assertEqual(k.judge(sess(), "on", (1920, 1080, 15.0), ("on",)), ["video"])
        self.assertEqual(k.judge(sess(ON_LOG + "Could not find codec parameters\n"), "on", REF, ("on",)), ["nocodec"])
        self.assertEqual(k.judge(sess(published="silent"), "on", REF, ("on",)), ["published"])
        self.assertEqual(k.judge(sess(published="silent"), "on", REF, ("on", "silent")), [])
        self.assertEqual(k.judge(sess(frames10=224), "on", REF, ("on",)), ["frames10"])      # < 0.9 x 25 x 10
        self.assertEqual(k.judge(sess(), "on", None, ("on",)), ["no reference"])


class Frames(unittest.TestCase):
    def test_frames_in_the_10_s_after_the_first(self):
        fc = "#tb 0: 1/25\n" + "".join("0, %d, %d, 1, 3110400, 0x0\n" % (i, i) for i in range(30, 430))
        self.assertEqual(k.frames_in_10s(fc), 250)
        self.assertEqual(k.frames_in_10s(""), 0)



class FakeProc:                                  # Popen's stand-in: running until communicate()/wait(), then exited
    pid = 0

    def __init__(self, *a, **kw):
        self.done = False

    def poll(self):
        return 0 if self.done else None

    def communicate(self, timeout=None):
        self.done = True
        return b"", None

    def wait(self, timeout=None):
        self.done = True
        return 0


class Session(unittest.TestCase):
    """Review I1 (plan rev 9 r2): session()'s own `aud` read, with the ledger a real file and no process started."""

    def run_session(self, lines):
        from unittest import mock
        with tempfile.TemporaryDirectory() as d:
            work, lp = Path(d), Path(d) / "ledger"
            (work / "g.yaml").write_text("api: API_PORT rtsp: RTSP_PORT\n")
            (work / "ff.1.log").write_text(ON_LOG)
            now = k.time.time()
            lp.write_text("".join(json.dumps({**r, "t": now + dt}) + "\n" for dt, r in lines))
            with mock.patch.object(k.subprocess, "Popen", FakeProc), mock.patch.object(k.os, "killpg"), \
                    mock.patch.object(k, "medias", return_value=MEDIAS_ON), \
                    mock.patch.object(k, "reference", return_value=REF), \
                    mock.patch.object(k, "frames_in_10s", return_value=250), \
                    mock.patch.object(k.time, "sleep"), \
                    mock.patch.object(k.time, "monotonic", side_effect=itertools.count(0, 10)):   # each wait: 10 s
                return k.session({"g": "g", "ff": "ff", "fp": "fp"}, work, "cam1", lp, {})

    def test_the_sessions_end_record_aud_is_read_and_judged(self):
        old = dict(AUD, anchor_ms=99)
        s, ref, evs = self.run_session([(-30, {"ev": "stop", "aud": old}),            # an older session's end
                                        (1, {"ev": "published", "audio": "on"}), (2, {"ev": "stop", "aud": AUD})])
        self.assertEqual(s["aud"], AUD)
        self.assertEqual(evs, ["published", "stop"])
        self.assertEqual(k.judge(s, "on", ref, ("on",)), [])
        self.assertEqual(k.aud_verdict(s, "on"), "ok")

    def test_a_session_without_its_own_end_record_is_unread_not_the_older_sessions(self):
        s, ref, _ = self.run_session([(-30, {"ev": "stop", "aud": AUD}), (1, {"ev": "published", "audio": "on"})])
        self.assertIsNone(s["aud"])
        self.assertEqual(k.aud_verdict(s, "on"), "unread")
        self.assertEqual(k.judge(s, "on", ref, ("on",)), [])

CHILD = """
import os, signal, sys
import k2_check as k
real = k.tempfile.mkdtemp
def mkdtemp_then_term(*a, **kw):
    d = real(*a, **kw)
    os.kill(os.getpid(), signal.SIGTERM)       # the TERM arrives right after the work dir exists
    return d
k.tempfile.mkdtemp = mkdtemp_then_term
k.probe.child_import_error = lambda *_: None
sys.exit(k.main(["/nonexistent", "/nonexistent", "cam1", "off", "1", "strict"]))
"""


class CeilingRefusal(unittest.TestCase):
    """Branch review I1: a low or invalid W-33 ceiling is refused before tools(), session() or any login, and the
    refusal needs neither the snap file, ffmpeg nor go2rtc."""

    def run_main(self, limits_text):
        import contextlib
        import io
        import unittest.mock as mock
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "ezviz").mkdir()
            (Path(tmp) / "ezviz" / "limits.json").write_text(limits_text)
            boom = AssertionError("reached past the ceiling refusal")
            out = io.StringIO()
            with mock.patch.object(k.probe, "child_import_error", return_value=""), \
                    mock.patch.object(k.restart_gate, "tools", side_effect=boom), \
                    mock.patch.object(k, "session", side_effect=boom), \
                    contextlib.redirect_stdout(out):
                rc = k.main([tmp, "/nonexistent", "cam1", "off", "1", "strict"])
        return rc, out.getvalue()

    def test_a_low_ceiling_is_refused_before_tools(self):
        rc, out = self.run_main('{"logins_per_hour": 3}')
        self.assertEqual(rc, 2, out)
        self.assertIn("ceiling logins_per_hour=3", out)
        self.assertIn("no login tried", out)

    def test_an_invalid_limits_file_is_refused_before_tools(self):
        rc, out = self.run_main("{not json")
        self.assertEqual(rc, 2, out)
        self.assertIn("source=invalid", out)
        self.assertIn("no login tried", out)


class Verdicts(unittest.TestCase):
    """Branch review I1, controller ruling: K2's verdict and exit come from spec 7.1's list only; the audio result
    (S4) has its own summary line and its own exit bit, 4, so a K2 FAIL (1: drop K2, D16) and an audio failure
    (4: the spec comes back, K2 kept) can be told apart; both is 5."""

    def run_main(self, switch, sessions):
        import contextlib
        import io
        import unittest.mock as mock
        with tempfile.TemporaryDirectory() as tmp:
            out = io.StringIO()
            with mock.patch.object(k.probe, "child_import_error", return_value=""), \
                    mock.patch.object(k.restart_gate, "tools", return_value={"ff": "ff", "g": "g", "fp": "fp"}), \
                    mock.patch.object(k, "wait_budget"), \
                    mock.patch.object(k, "session", side_effect=[(s, REF, ["published", "stop"]) for s in sessions]), \
                    contextlib.redirect_stdout(out):
                rc = k.main([tmp, "/nonexistent", "cam1", switch, str(len(sessions)), "strict"])
        return rc, out.getvalue()

    def test_all_good_exits_0(self):
        rc, out = self.run_main("on", [sess(), sess()])
        self.assertEqual(rc, 0, out)
        self.assertIn("k2-check cam1: PASS switch=on sessions=2 ok=2\n", out)
        self.assertIn("k2-check cam1 audio: PASS switch=on sessions=2 ok=2 over=0 unread=0 unexpected=0\n", out)

    def test_anchor_ms_over_40_is_an_audio_failure_not_a_k2_failure(self):
        rc, out = self.run_main("on", [sess(), sess(aud={**AUD, "anchor_ms": 41})])
        self.assertEqual(rc, 4, out)
        self.assertIn("k2-check cam1: PASS switch=on sessions=2 ok=2\n", out)
        self.assertIn("k2-check cam1 audio: FAIL switch=on sessions=2 ok=1 over=1 unread=0 unexpected=0\n", out)

    def test_a_missing_aud_is_an_audio_failure_not_a_k2_failure(self):
        rc, out = self.run_main("on", [sess(aud=None), sess()])
        self.assertEqual(rc, 4, out)
        self.assertIn("k2-check cam1: PASS switch=on sessions=2 ok=2\n", out)
        self.assertIn("k2-check cam1 audio: FAIL switch=on sessions=2 ok=1 over=0 unread=1 unexpected=0\n", out)

    def test_a_k2_failure_with_good_audio_exits_1(self):
        rc, out = self.run_main("on", [sess(frames10=224), sess()])
        self.assertEqual(rc, 1, out)
        self.assertIn("k2-check cam1: FAIL switch=on sessions=2 ok=1\n", out)
        self.assertIn("k2-check cam1 audio: PASS switch=on sessions=2 ok=2 over=0 unread=0 unexpected=0\n", out)

    def test_both_fail_exits_5(self):
        rc, out = self.run_main("on", [sess(frames10=224, aud={**AUD, "anchor_ms": 41})])
        self.assertEqual(rc, 5, out)
        self.assertIn("k2-check cam1: FAIL switch=on sessions=1 ok=0\n", out)
        self.assertIn("k2-check cam1 audio: FAIL switch=on sessions=1 ok=0 over=1 unread=0 unexpected=0\n", out)

    def test_switch_off_aud_is_an_audio_failure_only(self):
        off = sess(OFF_LOG, ["video, recvonly, H265"], "off")
        rc, out = self.run_main("off", [off, {**off, "aud": None}])
        self.assertEqual(rc, 4, out)
        self.assertIn("k2-check cam1: PASS switch=off sessions=2 ok=2\n", out)
        self.assertIn("k2-check cam1 audio: FAIL switch=off sessions=2 ok=1 over=0 unread=0 unexpected=1\n", out)


class EarlyTerm(unittest.TestCase):
    def test_term_right_after_mkdtemp_leaves_no_work_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = subprocess.run([sys.executable, "-c", CHILD], cwd=Path(__file__).resolve().parent, timeout=60,
                               env=_path.child_env(TMPDIR=tmp), stdin=subprocess.DEVNULL, capture_output=True)
            self.assertEqual(p.returncode, 143, p.stderr[-300:])      # the handler ran: SystemExit(143), finally ran
            self.assertEqual(os.listdir(tmp), [])
