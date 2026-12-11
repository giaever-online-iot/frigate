"""Unit tests for spike/bin/go2rtc-config-gen.py (the snap's go2rtc config bridge). Run:
python3 -m unittest discover -s tests -p 'test_*.py' -v"""
import contextlib, hashlib, importlib.util, io, os, re, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

import yaml

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("g2r", REPO / "spike/bin/go2rtc-config-gen.py")
g2r = importlib.util.module_from_spec(_spec)
sys.dont_write_bytecode = True  # spike/bin is dumped verbatim into the snap by the wrappers part; no .pyc there
_spec.loader.exec_module(g2r)
BASELINE = (REPO / "spike/config/go2rtc.yaml.in").read_text()
SNAP = "/snap/frigate/x1"


def run_main(baseline_text, config_text):
    """Run g2r.main() on temp files exactly as go2rtc-run does (4 positional args).
    config_text=None means config.yml is absent. Returns (rc, output-yaml-or-None, stderr)."""
    with tempfile.TemporaryDirectory() as d:
        base = Path(d, "go2rtc.yaml.in"); base.write_text(baseline_text)
        cfg = Path(d, "config.yml")
        if config_text is not None:
            cfg.write_text(config_text)
        out = Path(d, "go2rtc.yaml")
        err = io.StringIO()
        argv = ["go2rtc-config-gen.py", str(base), str(cfg), SNAP, str(out)]
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stderr(err):
            rc = g2r.main()
        data = yaml.safe_load(out.read_text()) if out.exists() else None
    return rc, data, err.getvalue()


class TestResolveFfmpegPath(unittest.TestCase):
    def test_default(self):
        self.assertEqual(g2r.resolve_ffmpeg_path("default", "ffmpeg", SNAP), f"{SNAP}/usr/lib/ffmpeg/8.0/bin/ffmpeg")

    def test_alias_7(self):
        self.assertEqual(g2r.resolve_ffmpeg_path("7.0", "ffmpeg", SNAP), f"{SNAP}/usr/lib/ffmpeg/7.0/bin/ffmpeg")

    def test_unknown_alias_falls_back(self):
        self.assertEqual(g2r.resolve_ffmpeg_path("6.0", "ffmpeg", SNAP), f"{SNAP}/usr/lib/ffmpeg/8.0/bin/ffmpeg")

    def test_absolute(self):
        self.assertEqual(g2r.resolve_ffmpeg_path("/opt/ff", "ffprobe", SNAP), "/opt/ff/bin/ffprobe")

    def test_main_default_without_config(self):
        rc, out, _ = run_main(BASELINE, None)
        self.assertEqual(rc, 0)
        self.assertEqual(out["ffmpeg"]["bin"], f"{SNAP}/usr/lib/ffmpeg/8.0/bin/ffmpeg")

    def test_main_honours_top_level_ffmpeg_path(self):
        rc, out, _ = run_main(BASELINE, 'ffmpeg:\n  path: "7.0"\n')
        self.assertEqual(rc, 0)
        self.assertEqual(out["ffmpeg"]["bin"], f"{SNAP}/usr/lib/ffmpeg/7.0/bin/ffmpeg")

    def test_operator_go2rtc_ffmpeg_bin_wins(self):
        rc, out, _ = run_main(BASELINE, 'ffmpeg:\n  path: "7.0"\ngo2rtc:\n  ffmpeg:\n    bin: /x/ffmpeg\n')
        self.assertEqual(rc, 0)
        self.assertEqual(out["ffmpeg"]["bin"], "/x/ffmpeg")

    def test_unparseable_config_uses_default(self):
        rc, out, err = run_main(BASELINE, "ffmpeg: [unclosed\n")
        self.assertEqual(rc, 0)
        self.assertEqual(out["ffmpeg"]["bin"], f"{SNAP}/usr/lib/ffmpeg/8.0/bin/ffmpeg")
        self.assertIn("failed to parse", err)


def run_main5(baseline_text, config_text, cams, extra_files=(), extra_dirs=(), symlinks=(),
              chmod000=False, cams_dir_missing=False, opts=()):
    """Run g2r.main() with the optional 5th argument: a temp cameras dir holding empty
    <name>.conf files for `cams`, plus `extra_files`, `extra_dirs` and `symlinks` (names
    of symlinks to a real file). Returns (rc, output-yaml-or-None, stderr)."""
    with tempfile.TemporaryDirectory() as d:
        base = Path(d, "go2rtc.yaml.in"); base.write_text(baseline_text)
        cfg = Path(d, "config.yml")
        if config_text is not None:
            cfg.write_text(config_text)
        out = Path(d, "go2rtc.yaml")
        cams_dir = Path(d, "cameras")
        if not cams_dir_missing:
            cams_dir.mkdir()
            for n in list(cams) + list(extra_files):
                f = cams_dir / (n if n in extra_files else n + ".conf")
                f.write_text("")
                if chmod000:
                    f.chmod(0)
            for n in extra_dirs:
                (cams_dir / n).mkdir()
            target = Path(d, "target"); target.write_text("")
            for n in symlinks:
                (cams_dir / n).symlink_to(target)
        err = io.StringIO()
        argv = ["go2rtc-config-gen.py", *opts, str(base), str(cfg), SNAP, str(out), str(cams_dir)]
        try:
            with mock.patch.object(sys, "argv", argv), contextlib.redirect_stderr(err):
                rc = g2r.main()
            data = yaml.safe_load(out.read_text()) if out.exists() else None
        finally:
            if chmod000 and cams_dir.exists():
                for f in cams_dir.iterdir():
                    f.chmod(0o600)
    return rc, data, err.getvalue()


def exec_line(name):                                                     # W-34 D6: #starttimeout=60
    return f"exec:{SNAP}/bin/ezviz-source {name} {{output}}#killsignal=15#killtimeout=5#starttimeout=60"


class TestEzvizAudio(unittest.TestCase):                                   # W-25 Task 12
    def test_audio_line_only_for_listed_cameras(self):
        rc, out, _ = run_main5(BASELINE, None, ["cam1", "cam2"], opts=["--ezviz-audio=cam1"])
        self.assertEqual(rc, 0)
        self.assertEqual(out["streams"]["cam1"],
                         f"exec:{SNAP}/bin/ezviz-source cam1 {{output}} audio#killsignal=15#killtimeout=5#starttimeout=60")
        self.assertEqual(out["streams"]["cam2"], exec_line("cam2"))           # byte for byte today's
        self.assertIn("/bin/ezviz-source cam1 ", out["streams"]["cam1"])      # ha-check's prefix still matches

    def test_without_cameras_on_every_line_is_todays(self):
        _, a, _ = run_main5(BASELINE, None, ["cam1", "cam2"])
        _, b, _ = run_main5(BASELINE, None, ["cam1", "cam2"], opts=["--ezviz-audio="])
        self.assertEqual(a, b)

    def test_audio_keeps_its_place_with_a_start_timeout(self):             # W-34 will set 60
        with mock.patch.object(g2r, "STARTTIMEOUT_S", 60):
            rc, out, _ = run_main5(BASELINE, None, ["cam1", "cam2"], opts=["--ezviz-audio=cam1"])
        self.assertEqual(rc, 0)
        self.assertEqual(out["streams"]["cam1"],
                         f"exec:{SNAP}/bin/ezviz-source cam1 {{output}} audio#killsignal=15#killtimeout=5#starttimeout=60")
        self.assertEqual(out["streams"]["cam2"],
                         f"exec:{SNAP}/bin/ezviz-source cam2 {{output}}#killsignal=15#killtimeout=5#starttimeout=60")

    def test_bad_audio_option_is_usage(self):
        for opts in (["--ezviz-audio=cam1", "--ezviz-audio=cam2"], ["--ezviz-audio=Cam 1"], ["--ezviz-audio=cam1,,cam2"]):
            with self.subTest(opts=opts):
                rc, _, err = run_main5(BASELINE, None, ["cam1"], opts=opts)
                self.assertEqual(rc, 2)
                self.assertIn("ERROR usage", err)


class TestEzvizEmission(unittest.TestCase):
    def test_stream_and_preload_per_camera(self):
        rc, out, _ = run_main5(BASELINE, None, ["cam1", "cam2"])
        self.assertEqual(rc, 0)
        self.assertEqual(out["streams"]["cam1"], exec_line("cam1"))
        self.assertEqual(out["streams"]["cam2"], exec_line("cam2"))
        self.assertEqual(out["preload"], {"cam1": "video", "cam2": "video"})

    def test_operator_cam1_dropped_redacted(self):  # N7
        cfg = 'go2rtc:\n  streams:\n    cam1: rtsp://admin:QZFAKECODEA@192.0.2.11/x\n'
        rc, out, err = run_main5(BASELINE, cfg, ["cam1"])
        self.assertEqual(rc, 0)
        self.assertEqual(out["streams"]["cam1"], exec_line("cam1"))
        self.assertIn("WARNING operator go2rtc stream cam1 replaced by the snap-owned ezviz camera", err)
        for secret in ("QZFAKECODEA", "192.0.2.11", "admin"):
            self.assertNotIn(secret, err)

    def test_operator_cam1_sub_kept(self):
        cfg = 'go2rtc:\n  streams:\n    cam1_sub: rtsp://u:QZSUB@192.0.2.12/y\n'
        rc, out, err = run_main5(BASELINE, cfg, ["cam1"])
        self.assertEqual(out["streams"]["cam1_sub"], "rtsp://u:QZSUB@192.0.2.12/y")
        self.assertEqual(out["streams"]["cam1"], exec_line("cam1"))
        self.assertNotIn("replaced", err)

    def test_operator_empty_placeholder_replaced(self):  # W-15 plan PD1
        # config.yml carries cam1: [] / cam2: [] so that Frigate's /api/config names the streams for HA's
        # integration; go2rtc must still serve the helper for each, never an empty stream.
        cfg = 'go2rtc:\n  streams:\n    cam1: []\n    cam2: []\n'
        rc, out, err = run_main5(BASELINE, cfg, ["cam1", "cam2"])
        self.assertEqual(rc, 0)
        self.assertEqual(out["streams"]["cam1"], exec_line("cam1"))
        self.assertEqual(out["streams"]["cam2"], exec_line("cam2"))
        self.assertEqual(out["preload"], {"cam1": "video", "cam2": "video"})
        self.assertIn("WARNING operator go2rtc stream cam1 replaced by the snap-owned ezviz camera", err)
        self.assertIn("WARNING operator go2rtc stream cam2 replaced by the snap-owned ezviz camera", err)

    def test_empty_placeholder_without_camera_file_stays_inert(self):  # W-15 plan PD1, rollback side
        # Without a camera file (e.g. after a rollback to the stand-in) the placeholder is an empty stream:
        # no source, nothing started, no preload.
        cfg = 'go2rtc:\n  streams:\n    cam1: []\n'
        rc, out, err = run_main5(BASELINE, cfg, [])
        self.assertEqual(rc, 0)
        self.assertEqual(out["streams"]["cam1"], [])
        self.assertNotIn("cam1", out.get("preload") or {})
        self.assertNotIn("replaced", err)

    def test_only_valid_camera_files_become_streams(self):  # Review Focus 5
        extras = ["cam1.conf.m7c-new", "CAM2.conf", "x.txt", "cam3.conf.bak", ".conf",
                  "a-b.conf", "x" * 33 + ".conf"]
        rc, out, _ = run_main5(BASELINE, None, ["cam1"], extra_files=extras,
                               extra_dirs=["d.conf"], symlinks=["lnk.conf"])
        self.assertEqual(rc, 0)
        self.assertEqual(out["preload"], {"cam1": "video"})
        base_streams = yaml.safe_load(BASELINE.replace("__SNAP__", SNAP))["streams"]
        self.assertEqual(set(out["streams"]), set(base_streams) | {"cam1"})

    def test_name_length_limit(self):
        rc, out, _ = run_main5(BASELINE, None, ["a" * 32, "b" * 33])
        self.assertIn("a" * 32, out["preload"])
        self.assertNotIn("b" * 33, out["preload"])

    def test_camera_files_never_opened(self):
        with mock.patch("builtins.open", wraps=open) as m:
            rc, out, _ = run_main5(BASELINE, None, ["cam1"])
        opened = [str(c.args[0]) for c in m.call_args_list if c.args]
        self.assertEqual(rc, 0)
        self.assertFalse([p for p in opened if p.endswith("cam1.conf")], opened)
        rc, out, _ = run_main5(BASELINE, None, ["cam1", "cam2"], chmod000=True)
        self.assertEqual(rc, 0)
        self.assertEqual(set(out["preload"]), {"cam1", "cam2"})

    def test_missing_cameras_dir_is_no_cameras(self):  # fix wave 1, N1: the normal state without ezviz cameras
        rc, out, err = run_main5(BASELINE, None, [], cams_dir_missing=True)
        self.assertEqual(rc, 0)
        self.assertNotIn("preload", out)
        self.assertNotIn("WARNING", err)
        self.assertNotIn("cameras dir", err)
        self.assertNotIn("Traceback", err)

    def test_missing_cameras_dir_logs_nothing(self):  # fix wave 1, N1: ENOENT is silent
        with tempfile.TemporaryDirectory() as d:
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                names = g2r.list_camera_names(str(Path(d, "absent")))
        self.assertEqual((names, err.getvalue()), ([], ""))

    def test_other_cameras_dir_errors_still_warn(self):  # fix wave 1, N1: only ENOENT is silent
        with tempfile.TemporaryDirectory() as d:
            notdir = Path(d, "cameras")
            notdir.write_text("")
            cases = {"NotADirectoryError": (str(notdir), None),
                     "PermissionError": (d, PermissionError(13, "denied", "QZSECRETPATH"))}
            for cls, (path, exc) in cases.items():
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    if exc is None:
                        names = g2r.list_camera_names(path)
                    else:
                        with mock.patch.object(g2r.os, "listdir", side_effect=exc):
                            names = g2r.list_camera_names(path)
                self.assertEqual((names, err.getvalue()),
                                 ([], f"go2rtc-config-gen: WARNING ezviz cameras dir unreadable ({cls}); "
                                      "no ezviz cameras emitted\n"), cls)

    def test_main_argument_counts(self):
        for argv in (["g"], ["g", "a", "b", "c"], ["g"] + ["a"] * 6):
            err = io.StringIO()
            with mock.patch.object(sys, "argv", argv), contextlib.redirect_stderr(err):
                self.assertEqual(g2r.main(), 2)
            self.assertIn("ERROR usage", err.getvalue())

    def test_no_dir_arg_is_unchanged(self):  # C3: D20 is unconditional
        # The generator before W-23 T13, frozen as a fixture so the test needs no git history (CI checks out at depth
        # 1, and a squash merge or rewrite would drop the commit): tests/fixtures/go2rtc-config-gen.main-9000f91.py is
        # byte for byte spike/bin/go2rtc-config-gen.py at origin/main 9000f91, the same blob as at 72e03be (the last
        # branch commit before T13 changed it): git blob 0e9fe06e77c82d178867ddb8fb130907198178ab, checked below.
        old_src = (REPO / "tests/fixtures/go2rtc-config-gen.main-9000f91.py").read_bytes()
        self.assertEqual(hashlib.sha1(b"blob %d\0" % len(old_src) + old_src).hexdigest(),
                         "0e9fe06e77c82d178867ddb8fb130907198178ab", "the frozen pre-T13 generator was edited")
        old_src = old_src.decode()
        with tempfile.TemporaryDirectory() as d:
            old_py = Path(d, "old_gen.py"); old_py.write_text(old_src)
            base = Path(d, "go2rtc.yaml.in"); base.write_text(BASELINE)
            old_out = Path(d, "old.yaml")
            subprocess.run([sys.executable, "-B", str(old_py), str(base), str(Path(d, "nocfg")),
                            SNAP, str(old_out)], check=True, capture_output=True)
            old = yaml.safe_load(old_out.read_text())
        rc, new, _ = run_main(BASELINE, None)
        self.assertEqual(rc, 0)
        self.assertNotIn("preload", new)
        self.assertEqual(new["streams"], old["streams"])
        expected_api = dict(old["api"], local_auth=False, base_path="")
        self.assertEqual(new["api"], expected_api)

    def test_api_forced_keys(self):  # D20
        cfg = ('go2rtc:\n  api:\n    username: u\n    password: QZPASS\n    local_auth: true\n'
               '    base_path: /x\n    allow_paths: [/api/streams]\n')
        rc, out, err = run_main5(BASELINE, cfg, ["cam1"])
        self.assertEqual((out["api"]["local_auth"], out["api"]["base_path"]), (False, ""))
        self.assertIn("/api/preload", out["api"]["allow_paths"])
        self.assertIn("/api/streams", out["api"]["allow_paths"])
        for k in ("local_auth", "base_path", "allow_paths"):
            self.assertIn(f"go2rtc.api.{k} overridden", err)
        for secret in ("QZPASS", "/x", "/api/streams"):
            self.assertNotIn(secret, err)

    def test_allow_paths_already_has_preload_untouched(self):
        cfg = 'go2rtc:\n  api:\n    allow_paths: [/api/preload, /api/streams]\n'
        rc, out, err = run_main5(BASELINE, cfg, ["cam1"])
        self.assertEqual(out["api"]["allow_paths"], ["/api/preload", "/api/streams"])
        self.assertNotIn("allow_paths overridden", err)

    def test_no_override_no_warning(self):
        rc, out, err = run_main5(BASELINE, None, ["cam1"])
        self.assertNotIn("overridden", err)
        self.assertNotIn("allow_paths", out["api"])

    def test_starttimeout_constant_matches_helper(self):
        gen = (REPO / "spike/bin/go2rtc-config-gen.py").read_text()
        helper = (REPO / "spike/ezviz/ezviz_source/constants.py").read_text()
        rx = re.compile(r"^STARTTIMEOUT_S\s*=\s*(\d+)", re.M)
        g, h = rx.search(gen), rx.search(helper)
        self.assertTrue(g and h)
        self.assertEqual(g.group(1), h.group(1))
        self.assertEqual(int(g.group(1)), g2r.STARTTIMEOUT_S)

    def test_starttimeout_is_60(self):                                    # W-34 D6
        self.assertEqual(g2r.STARTTIMEOUT_S, 60)


def run_rtsp(config_text, mode=None, extra=()):
    """g2r.main() with --rtsp-access (when mode is given) and --marker-dir in the temp dir.
    Returns (rc, data, text, stderr, source, scope, marker_modes); data/text None when no output was written."""
    with tempfile.TemporaryDirectory() as d:
        base = Path(d, "go2rtc.yaml.in"); base.write_text(BASELINE)
        cfg = Path(d, "config.yml")
        if config_text is not None:
            cfg.write_text(config_text)
        out = Path(d, "go2rtc.yaml"); mk = Path(d, "markers"); mk.mkdir()
        argv = ["go2rtc-config-gen.py", str(base), str(cfg), SNAP, str(out), f"--marker-dir={mk}"]
        if mode is not None:
            argv.append(f"--rtsp-access={mode}")
        argv += list(extra)
        err = io.StringIO()
        with mock.patch.object(sys, "argv", argv), contextlib.redirect_stderr(err):
            rc = g2r.main()
        text = out.read_text() if out.exists() else None
        rd = lambda n: Path(mk, n).read_text() if Path(mk, n).exists() else None
        modes = {n: oct(Path(mk, n).stat().st_mode & 0o777) for n in ("rtsp-credentials.source", "rtsp-listen.scope") if Path(mk, n).exists()}
        if out.exists():
            modes["go2rtc.yaml"] = oct(out.stat().st_mode & 0o777)   # spec V1(h): the output is 0600 too
        return (rc, yaml.safe_load(text) if text else None, text, err.getvalue(),
                rd("rtsp-credentials.source"), rd("rtsp-listen.scope"), modes)

PW_LINE = '  password: "${GO2RTC_RTSP_PASSWORD}"'
OP = 'go2rtc:\n  rtsp:\n    username: %s\n    password: %s\n'


class TestRtspPolicy(unittest.TestCase):
    def test_a_no_operator_auth(self):                       # V1(a)
        rc, d, t, err, src, scope, modes = run_rtsp(None, "auth")
        self.assertEqual(rc, 0)
        self.assertEqual(d["rtsp"]["username"], "frigate")
        self.assertIn(PW_LINE, t.splitlines())
        self.assertIn("  username: frigate", t.splitlines())
        self.assertNotIn("GO2RTC_RTSP_USERNAME", t)
        self.assertEqual((src, scope), ("snap\n", "lan\n"))
        self.assertEqual(modes, {"rtsp-credentials.source": "0o600", "rtsp-listen.scope": "0o600", "go2rtc.yaml": "0o600"})

    def test_b_operator_literal_kept(self):                  # V1(b), V1(i)
        rc, d, t, err, src, *_ = run_rtsp(OP % ("op", "QZOPPASS1"), "auth")
        self.assertEqual((d["rtsp"]["username"], d["rtsp"]["password"]), ("op", "QZOPPASS1"))
        self.assertEqual(src, "operator\n")
        self.assertIn("go2rtc-config-gen: operator rtsp credentials in use", err)
        self.assertNotIn("QZOPPASS1", err)

    def test_c1_frigate_placeholder_password(self):          # V1(c1)
        rc, d, t, err, src, *_ = run_rtsp(OP % ("op", '"{FRIGATE_GO2RTC_RTSP_PASSWORD}"'), "auth")
        self.assertEqual(d["rtsp"]["username"], "frigate")
        self.assertIn(PW_LINE, t.splitlines())
        self.assertIn("credentials invalid (rtsp.password); using the snap credential", err)
        self.assertEqual(src, "snap\n")

    def test_c2_frigate_placeholder_username(self):          # V1(c2)
        rc, d, t, err, src, *_ = run_rtsp(OP % ('"{FRIGATE_RTSP_USER}"', "QZOPPASS2"), "auth")
        self.assertEqual(d["rtsp"]["username"], "frigate")
        self.assertIn("credentials invalid (rtsp.username); using the snap credential", err)
        self.assertNotIn("QZOPPASS2", err)

    def test_c3_missing_or_empty_password(self):             # V1(c3)
        for cfg in ('go2rtc:\n  rtsp:\n    username: op\n', OP % ("op", '""')):
            rc, d, t, err, src, *_ = run_rtsp(cfg, "auth")
            self.assertEqual((d["rtsp"]["username"], src), ("frigate", "snap\n"), cfg)
            self.assertIn("(rtsp.password)", err)

    def test_c4_invalid_in_open_removed(self):               # V1(c4)
        rc, d, t, err, src, *_ = run_rtsp(OP % ("op", '"{FRIGATE_GO2RTC_RTSP_PASSWORD}"'), "open")
        self.assertNotIn("username", d["rtsp"]); self.assertNotIn("password", d["rtsp"])
        self.assertIn("removed (rtsp.access=open: LAN RTSP is anonymous)", err)
        self.assertEqual(src, "none\n")

    def test_d_loopback_forces_listen(self):                 # V1(d)
        rc, d, t, err, src, scope, _ = run_rtsp('go2rtc:\n  rtsp:\n    listen: ":8554"\n', "loopback")
        self.assertEqual(d["rtsp"]["listen"], "127.0.0.1:8554")
        self.assertIn("rtsp.listen override ignored; forcing loopback 127.0.0.1:8554", err)
        self.assertEqual((src, scope), ("none\n", "loopback\n"))
        err = run_rtsp(None, "loopback")[3]                   # no operator listen: nothing to warn about
        self.assertNotIn("rtsp.listen override", err)

    def test_e_open_no_operator(self):                       # V1(e)
        rc, d, t, err, src, *_ = run_rtsp(None, "open")
        self.assertNotIn("username", d["rtsp"]); self.assertNotIn("password", d["rtsp"])
        self.assertEqual(src, "none\n")

    def test_f_bad_mode_and_options(self):                   # V1(f), PD2
        for extra in (["--rtsp-access=AUTH"], ["--rtsp-access=bogus"], ["--nope=1"],
                      ["--rtsp-access=auth", "--rtsp-access=open"]):
            rc, d, t, err, *_ = run_rtsp(None, None, extra)
            self.assertEqual((rc, d), (2, None), extra)
            # red before the change (M4): main's usage line does not name the options
            self.assertIn("[--rtsp-access=auth|loopback|open] [--marker-dir=<dir>]", err, extra)

    def test_g_no_option_is_auth(self):                      # V1(g)
        rc, d, t, err, src, *_ = run_rtsp(None, None)
        self.assertEqual((rc, d["rtsp"]["username"], src), (0, "frigate", "snap\n"))
        rc, out, _ = run_main(BASELINE, None)               # the 4-argument shape, no options at all
        self.assertEqual(out["rtsp"]["username"], "frigate")

    def test_h_no_secret_on_stderr(self):                    # V1(h)
        for mode in ("auth", "open", "loopback"):
            for pw in ("QZOPPASS3", '"   "', '"${QZREF:QZDEFAULT}"'):
                rc, _d, _t, err = run_rtsp(OP % ("QZOPUSER", pw), mode)[:4]
                self.assertEqual(rc, 0, (mode, pw))
                for canary in ("QZOPPASS3", "QZOPUSER", "QZREF", "QZDEFAULT"):
                    self.assertNotIn(canary, err, (mode, pw))

    def test_j_scope_from_effective_listen(self):            # V1(j), U13: the hub's shape
        hub = 'go2rtc:\n  rtsp:\n    listen: "127.0.0.1:8554"\n'
        rc, d, t, err, src, scope, _ = run_rtsp(hub, "auth")
        self.assertEqual((scope, src, d["rtsp"]["username"]), ("loopback\n", "snap\n", "frigate"))
        self.assertIn(PW_LINE, t.splitlines())
        for cfg, want in ((None, "lan\n"), ('go2rtc:\n  rtsp:\n    listen: ":8554"\n', "lan\n"),
                          ('go2rtc:\n  rtsp:\n    listen: ""\n', "off\n"),
                          ('go2rtc:\n  rtsp:\n    listen: "192.0.2.5:8554"\n', "lan\n")):
            self.assertEqual(run_rtsp(cfg, "auth")[5], want, cfg)
        self.assertEqual(run_rtsp(None, "loopback")[5], "loopback\n")

    def test_scope_ipv6_and_names(self):                     # Review Focus 3
        for listen, want in (("[::]:8554", "lan"), ("[::1]:8554", "loopback"), ("localhost:8554", "loopback"),
                             ("127.8.9.1:8554", "loopback"), ("0.0.0.0:8554", "lan")):
            self.assertEqual(g2r.listen_scope(listen), want, listen)
        self.assertEqual(g2r.listen_scope(""), "off")
        self.assertEqual(g2r.listen_scope(8554), "lan")

    def test_k_operator_ref_kept_with_warn(self):            # V1(k), N3
        rc, d, t, err, src, *_ = run_rtsp(OP % ("op", '"${SOME_NAME}"'), "auth")
        self.assertEqual((d["rtsp"]["password"], src), ("${SOME_NAME}", "operator\n"))
        self.assertIn("operator go2rtc.rtsp rtsp.password is a ${...} reference", err)
        self.assertNotIn("SOME_NAME", err)

    def test_operator_ref_emitted_double_quoted(self):      # R31-I2d: never a plain scalar
        for mode in ("auth", "open"):
            rc, d, t, err, src, *_ = run_rtsp(OP % ('"${MYUSER:op}"', '"${MYPW}"'), mode)
            self.assertEqual((rc, src), (0, "operator\n"), mode)
            self.assertIn('  password: "${MYPW}"', t.splitlines(), mode)
            self.assertIn('  username: "${MYUSER:op}"', t.splitlines(), mode)
        rc, d, t, err, src, *_ = run_rtsp(OP % ("op", "QZOPPASS6"), "auth")   # a literal stays as the dumper likes it
        self.assertIn("  password: QZOPPASS6", t.splitlines())

    def test_r34_every_reference_value_quoted(self):        # R34: the whole tree, not only rtsp credentials
        cfg = ('go2rtc:\n  streams:\n    cam1: ["${X}", "rtsp://h/${Y:d}/s"]\n    cam2: "${Z}"\n'
               '  webrtc:\n    candidates: ["${CAND}:8555"]\n')
        rc, d, t, err, *_ = run_rtsp(cfg, "auth")
        lines = t.splitlines()
        for want in ('  - "${X}"', '  - "rtsp://h/${Y:d}/s"', '  cam2: "${Z}"', '  - "${CAND}:8555"'):
            self.assertIn(want, lines)
        self.assertEqual(d["streams"]["cam1"], ["${X}", "rtsp://h/${Y:d}/s"])   # same values once parsed
        self.assertIn("  test: exec:/snap/frigate/x1/usr/lib/ffmpeg/8.0/bin/ffmpeg -re -f lavfi -i testsrc2=size=1280x720:rate=15",
                      lines)   # a value without ${ keeps today's style

    def test_r32_long_reference_is_folded(self):            # R32: the shape tests/go2rtc-run.test.sh f1 scans
        v = ("exec:ffmpeg -hide_banner -rtsp_transport tcp -i rtsp://admin:${OPPW:no password set}"
             "@192.0.2.10:554/ch1 -c copy -f rtsp {output}")
        rc, d, t, err, *_ = run_rtsp('go2rtc:\n  streams:\n    cam1: "%s"\n' % v, "auth")
        self.assertIn('  cam1: "exec:ffmpeg -hide_banner -rtsp_transport tcp -i rtsp://admin:${OPPW:no password\\\n'
                      '    \\ set}@192.0.2.10:554/ch1 -c copy -f rtsp {output}"\n', t)
        self.assertEqual(d["streams"]["cam1"], v)

    def test_r33_referenced_env_values_checked(self):      # R33: go2rtc's own env: section
        ERR = "go2rtc-config-gen: ERROR go2rtc env CAM_PW referenced as ${CAM_PW} is not one line of A-Z a-z 0-9 - _; refusing"
        for env, ref in (("'p\"w'", "${CAM_PW}"), ("'p\\w'", "${CAM_PW:dflt}"), ("'ab: cd'", "${CAM_PW}"),
                         ('"two\\nlines"', "${CAM_PW}"), ("''", "${CAM_PW}"), ("1234", "${CAM_PW}")):
            for where in ("  rtsp:\n    username: op\n    password: \"%s\"\n", "  streams:\n    cam1: \"rtsp://u:%s@h/s\"\n"):
                cfg = "go2rtc:\n  env:\n    CAM_PW: %s\n" % env + where % ref
                rc, d, t, err, src, *_ = run_rtsp(cfg, "open")
                self.assertEqual((rc, t, src), (1, None, None), cfg)
                self.assertIn(ERR, err.splitlines(), cfg)
                for secret in ('p"w', "p\\w", "ab: cd", "two", "1234"):
                    self.assertNotIn(secret, err, cfg)
        for cfg in ("go2rtc:\n  env:\n    CAM_PW: good-Pw_1\n  streams:\n    cam1: \"rtsp://u:${CAM_PW}@h/s\"\n",
                    "go2rtc:\n  env:\n    OTHER: 'p\"w'\n  streams:\n    cam1: \"rtsp://u:${CAM_PW}@h/s\"\n"):
            rc, d, t, err, *_ = run_rtsp(cfg, "open")
            self.assertEqual(rc, 0, cfg)            # a good value, or an unreferenced bad one, is left alone
            self.assertNotIn("ERROR", err, cfg)

    R43_ERR = "go2rtc-config-gen: ERROR a ${...} reference in a mapping key; refusing"

    def test_r39_reference_formed_across_key_and_value(self):   # R39's shape; since R43 the key itself is refused
        cfg = 'go2rtc:\n  env:\n    CAM_PW: %s\n  streams:\n    "cam${CAM_PW": "rtsp://192.0.2.1/s}"\n'
        for value in ("'p\"w'", "goodPw1"):
            rc, d, t, err, src, *_ = run_rtsp(cfg % value, "open")     # the key's ${ closes in the value
            self.assertEqual((rc, t, src), (1, None, None), value)
            self.assertIn(self.R43_ERR, err.splitlines(), value)
            self.assertNotIn('p"w', err)

    def test_r40_reference_in_a_key(self):                  # R40's shape; since R43 refused whatever the value
        cfg = 'go2rtc:\n  env:\n    CAM_PW: %s\n  streams:\n    "${CAM_PW}": "rtsp://192.0.2.1/s"\n'
        for value in ("'p\"w'", "good-Pw_1"):
            rc, d, t, err, src, *_ = run_rtsp(cfg % value, "open")
            self.assertEqual((rc, t, src), (1, None, None), value)
            self.assertIn(self.R43_ERR, err.splitlines(), value)
            self.assertNotIn('p"w', err)

    def test_r43_reference_in_a_mapping_key_refused(self):  # R43 (I-A, M-1, M-3)
        long = "a" * 1100
        for name, body in (
                ("becomes the forced api section", '  env:\n    X: api\n  "${X}": {}\n'),
                ("becomes the rtsp section", '  env:\n    X: rtsp\n  "${X}": {}\n'),
                ("no env value at all", '  "${X}": {}\n'),
                ("equals a sibling stream", '  env:\n    A: cam1\n  streams:\n    cam1: x\n    "${A}": y\n'),
                ("a 1100-character value", '  env:\n    X: %s\n  streams:\n    "${X}": y\n' % long),
                ("with a default", '  streams:\n    "cam${NOPE:*a}": y\n'),
                ("an unclosed ${", '  streams:\n    "cam${": y\n'),
                ("nested in a list", '  streams:\n    cam1: [{"${X}": y}]\n'),
                ("a set member", '  foo: !!set {"${D} b"}\n'),
                ("a set in a list", '  foo: [!!set {"x${D}"}]\n'),
                ("an env key", '  env:\n    "${X}": abc\n')):
            for mode in ("auth", "loopback", "open"):
                rc, d, t, err, src, scope, _ = run_rtsp("go2rtc:\n" + body, mode)
                self.assertEqual((rc, t, src, scope), (1, None, None, None), (name, mode))
                self.assertIn(self.R43_ERR, err.splitlines(), (name, mode))
                for secret in ("aaaa", "cam1", "abc"):
                    self.assertNotIn(secret, err, (name, mode))
        rc, d, t, err, *_ = run_rtsp('go2rtc:\n  foo: !!set {"a$b", "c{d}"}\n  streams:\n    "a$b}": "$ {x}"\n', "auth")
        self.assertEqual(rc, 0, err)                         # no "${": left alone

    def test_r44_non_string_env_key_refused(self):          # R44 (I-B): go2rtc reads env keys as strings
        for key, shown in (("123", "123"), ("true", "True"), ("1.5", "1.5"), ("~", "None")):
            for ref in ("${%s}" % key, "plain"):             # referenced or not
                cfg = "go2rtc:\n  env:\n    %s: 'p\"w'\n  streams:\n    cam1: \"rtsp://u:%s@192.0.2.1/s\"\n" % (key, ref)
                rc, d, t, err, src, scope, _ = run_rtsp(cfg, "auth")
                self.assertEqual((rc, t, src, scope), (1, None, None, None), cfg)
                self.assertIn("go2rtc-config-gen: ERROR go2rtc env key %s is not a string; refusing" % shown, err.splitlines(), cfg)
                self.assertNotIn('p"w', err, cfg)
        rc, d, t, err, *_ = run_rtsp("go2rtc:\n  env:\n    '123': good1\n  streams:\n    cam1: \"rtsp://u:${123}@192.0.2.1/s\"\n", "auth")
        self.assertEqual(rc, 0, err)                         # a quoted (str) key is fine
        rc, d, t, err, *_ = run_rtsp("go2rtc:\n  env:\n    '123': 'p\"w'\n  streams:\n    cam1: \"rtsp://u:${123}@192.0.2.1/s\"\n", "auth")
        self.assertEqual(rc, 1)
        self.assertIn("go2rtc-config-gen: ERROR go2rtc env 123 referenced as ${123} is not one line of A-Z a-z 0-9 - _; refusing", err.splitlines())

    def test_r45_name_escaped_by_the_dump(self):            # R45 (M-2): R39's rule, the TEXT go2rtc reads and not the tree
        # the env key is a, two backslashes, b; the stream value's reference name is a, one backslash, b, which the dump
        # writes as ${a\\b} inside double quotes: go2rtc reads the name with two backslashes and finds the env value
        cfg = "go2rtc:\n  env:\n    'a\\\\b': %s\n  streams:\n    cam1: \"rtsp://u:${a\\\\b}@192.0.2.1/s\"\n"
        rc, d, t, err, src, *_ = run_rtsp(cfg % "'p\"w'", "auth")
        self.assertEqual((rc, t, src), (1, None, None))
        self.assertIn("go2rtc-config-gen: ERROR go2rtc env a\\\\b referenced as ${a\\\\b} is not one line of A-Z a-z 0-9 - _; refusing",
                      err.splitlines())
        self.assertNotIn('p"w', err)
        rc, d, t, err, *_ = run_rtsp(cfg % "goodPw1", "auth")
        self.assertEqual(rc, 0, err)
        self.assertIn('  cam1: "rtsp://u:${a\\\\b}@192.0.2.1/s"', t.splitlines())
        self.assertEqual(d["streams"]["cam1"], "rtsp://u:${a\\b}@192.0.2.1/s")

    R41_ERR = "go2rtc-config-gen: ERROR a ${...} reference crosses a YAML scalar boundary; refusing"

    def test_r41_reference_crossing_a_scalar_boundary_refused(self):   # R41: whatever the value, go2rtc's YAML breaks
        for name, body in (
                ("key into its value", '  streams:\n    "cam${CAM_PW": "rtsp://192.0.2.1/s}"\n'),
                ("value into the next entry", '  streams:\n    cam1: "rtsp://u:${CAM_PW@192.0.2.1/s"\n    cam2: "rtsp://192.0.2.2/s}"\n'),
                ("list item into the next item", '  streams:\n    cam1: ["rtsp://u:${CAM_PW@192.0.2.1/s", "rtsp://192.0.2.2/s}"]\n'),
                ("key into the next key", '  streams:\n    "a${CAM_PW": x\n    "b}": y\n'),
                # the next two still parse once substituted (both ends inside double quotes), but to another tree:
                ("value into the next quoted value", '  streams:\n    cam1: "rtsp://u:${CAM_PW@192.0.2.1/s"\n    cam2: "rtsp://192.0.2.2/s}${B}"\n'),
                ("key into the next quoted key", '  streams:\n    "a${CAM_PW": x\n    "b}${B}": y\n'),
                ("value into a later key", '  streams:\n    cam1: "rtsp://u:${CAM_PW@192.0.2.1/s"\n    "cam2}": x\n'),
                ("key with a default into its value", '  streams:\n    "cam${CAM_PW:dflt": "rtsp://192.0.2.1/s}"\n'),
                ("with a default", '  streams:\n    cam1: "rtsp://u:${CAM_PW:dflt@192.0.2.1/s"\n    cam2: "rtsp://192.0.2.2/s}"\n')):
            for env in ("  env:\n    CAM_PW: goodPw1\n", ""):          # a VALID env value, or no env value at all
                for mode in ("auth", "loopback", "open"):
                    rc, d, t, err, src, scope, _ = run_rtsp("go2rtc:\n" + env + body, mode)
                    self.assertEqual((rc, t, src, scope), (1, None, None, None), (name, env, mode))
                    self.assertIn(self.R43_ERR if name.startswith("key ") else self.R41_ERR, err.splitlines(), (name, env, mode))
                    for secret in ("goodPw1", "192.0.2", "dflt"):
                        self.assertNotIn(secret, err, (name, env, mode))

    def test_r41_reference_inside_one_scalar_kept(self):    # R41: legal shapes stay legal
        v = ("exec:ffmpeg -hide_banner -rtsp_transport tcp -i rtsp://admin:${OPPW:no password set}"
             "@192.0.2.10:554/ch1 -c copy -f rtsp {output}")   # folded over two lines by the dump (R32)
        cfg = ('go2rtc:\n  env:\n    CAM_PW: goodPw1\n  streams:\n'
               '    cam1: "rtsp://u:${CAM_PW}@192.0.2.1/s"\n'                 # inside one value
               '    cam2: ["${CAM_PW}", "rtsp://h/${Y:d}/s", "a } b ${ c", "x: ${Q:a \\"b\\" # c}"]\n'
               '    cam3: "${X:dflt}"\n'
               '    "plain}": "no ${ here"\n'
               '    cam4: "a${Z{"\n    cam5: "b}"\n'                         # "{" between: go2rtc forms no reference
               '    cam9: "%s"\n' % v)
        for mode in ("auth", "loopback", "open"):
            rc, d, t, err, *_ = run_rtsp(cfg, mode)
            self.assertEqual(rc, 0, (mode, err))
            self.assertNotIn("ERROR", err, mode)
            s = d["streams"]
            self.assertEqual((s["cam1"], s["cam3"], s["cam9"], s["plain}"], s["cam4"], s["cam5"]),
                             ("rtsp://u:${CAM_PW}@192.0.2.1/s", "${X:dflt}", v, "no ${ here", "a${Z{", "b}"), mode)
            self.assertEqual(s["cam2"], ["${CAM_PW}", "rtsp://h/${Y:d}/s", "a } b ${ c", 'x: ${Q:a "b" # c}'], mode)

    def test_r46_reference_in_omap_or_pairs_quoted(self):   # R46(a), O-1: PyYAML loads !!omap / !!pairs as tuples
        cfg = ('go2rtc:\n  foo: !!omap [ {k: "${NOPE:[a}"}, {"k2": "plain"} ]\n  bar: !!pairs [ {k: "${NOPE:*a}"}, {k: ["${D} b"]} ]\n'
               '  baz: [ !!omap [ {"${X}": "- ${D}: #"} ] ]\n')
        for mode in ("auth", "loopback", "open"):
            rc, d, t, err, *_ = run_rtsp(cfg, mode)
            self.assertEqual(rc, 0, (mode, err))
            lines = t.splitlines()
            for want in ('  - "${NOPE:[a}"', '  - "${NOPE:*a}"', '  - - "${D} b"', '- - - "${X}"', '    - "- ${D}: #"', '  - plain'):
                self.assertIn(want, lines, mode)
            self.assertEqual(d["foo"], [["k", "${NOPE:[a}"], ["k2", "plain"]], mode)
            self.assertEqual(d["bar"], [["k", "${NOPE:*a}"], ["k", ["${D} b"]]], mode)
            self.assertEqual(d["baz"], [[["${X}", "- ${D}: #"]]], mode)
            # what go2rtc parses with the defaults substituted and D = "-" is still the same shape
            sub = yaml.safe_load(t.replace("${NOPE:[a}", "[a").replace("${NOPE:*a}", "*a").replace("${D}", "-"))
            self.assertEqual((sub["foo"][0], sub["bar"]), (["k", "[a"], [["k", "*a"], ["k", ["- b"]]]), mode)

    def test_r46_token_refuses_an_unquoted_reference(self):  # R46(b): R41 alone, whatever left the reference unquoted
        for item in ("${NOPE:[a}", "${NOPE:*a}", "${X}", "cam${X}", "${X}cam", "a ${X} b", "${A}${B}"):
            tree = {"foo": [["k", item]], "bar": {"k": item}}
            for text in ("bar:\n  k: %s\nfoo:\n- - k\n  - %s\n" % (item, item),          # plain, as O-1 wrote it
                         "bar:\n  k: plain\n  more\n  %s\nfoo: []\n" % item):           # a plain continuation line
                self.assertFalse(g2r.refs_keep_structure(text, tree), (item, text))
            for q in ('"%s"', "'%s'"):                       # quoted, the same reference is inside one scalar
                text = "bar:\n  k: %s\nfoo:\n- - k\n  - %s\n" % (q % item, q % item)
                self.assertEqual(yaml.safe_load(text), tree)
                self.assertTrue(g2r.refs_keep_structure(text, tree), (item, q))
            for block in ("|-", ">-"):                       # literal and folded block scalars keep it inside one scalar too
                text = "bar:\n  k: %s\n    %s\nfoo:\n- - k\n  - %s\n    %s\n" % (block, item, block, item)
                self.assertEqual(yaml.safe_load(text), tree)
                self.assertTrue(g2r.refs_keep_structure(text, tree), (item, block))
        for c in "\"'\\\n":                                  # the token needs no escaping in either quote style
            self.assertNotIn(c, g2r.R41_TOKEN)
        # a reference the tree holds after an earlier unclosed ${ is replaced once, as go2rtc substitutes once
        tree = {"k": "${A ${B}} x"}
        self.assertTrue(g2r.refs_keep_structure('k: "${A ${B}} x"\n', tree))

    def test_m_whitespace_and_defaults(self):                # V1(m), SF3, nit 5
        rc, d, t, err, src, *_ = run_rtsp(OP % ("op", '"   "'), "auth")
        self.assertEqual((d["rtsp"]["username"], src), ("frigate", "snap\n"))
        rc, d, t, err, src, *_ = run_rtsp(OP % ('"${X:}"', "QZOPPASS4"), "auth")
        self.assertEqual((d["rtsp"]["username"], src), ("frigate", "snap\n"))
        self.assertIn("(rtsp.username)", err)
        rc, d, t, err, src, *_ = run_rtsp(OP % ('"${X:secret}"', "QZOPPASS5"), "auth")
        self.assertEqual((d["rtsp"]["username"], src), ("${X:secret}", "operator\n"))
        self.assertIn("rtsp.username is a ${...} reference", err)

    def test_snap_ref_in_operator_field_is_invalid(self):
        rc, d, t, err, src, *_ = run_rtsp(OP % ("op", '"${GO2RTC_RTSP_PASSWORD}"'), "auth")
        self.assertEqual((d["rtsp"]["username"], src), ("frigate", "snap\n"))

    def test_rtsp_section_not_mapping_or_null_listen(self):  # Review Focus 1, PD7
        for cfg in ("go2rtc:\n  rtsp:\n", "go2rtc:\n  rtsp: x\n", "go2rtc:\n  rtsp:\n    listen:\n"):
            rc, d, t, err, src, scope, _ = run_rtsp(cfg, "auth")
            self.assertEqual((rc, d["rtsp"]["listen"], scope, src), (0, ":8554", "lan\n", "snap\n"), cfg)
            self.assertIn("go2rtc.rtsp is not a mapping, or has no listen; using listen :8554", err)
        # loopback mode with a non-mapping section: operator_rtsp is the string "x"; no traceback (plan review nit 18)
        rc, d, t, err, src, scope, _ = run_rtsp("go2rtc:\n  rtsp: x\n", "loopback")
        self.assertEqual((rc, d["rtsp"]["listen"], scope), (0, "127.0.0.1:8554", "loopback\n"))

    def test_unparseable_config_still_auth(self):            # Review Focus 4
        rc, d, t, err, src, scope, _ = run_rtsp("go2rtc: [unclosed\n", "auth")
        self.assertEqual((rc, d["rtsp"]["username"], src, scope), (0, "frigate", "snap\n", "lan\n"))

    def test_constants_match_lib_rtsp(self):                 # PD1
        lib = (REPO / "spike/bin/lib-rtsp.sh").read_text()
        val = lambda k: re.search(r"^%s=(\S+)" % k, lib, re.M).group(1)
        self.assertEqual(val("RTSP_ACCESS_DEFAULT"), g2r.DEFAULT_RTSP_ACCESS)
        self.assertEqual(val("RTSP_USER"), g2r.SNAP_RTSP_USERNAME)
        self.assertEqual(val("RTSP_PW_NAME"), g2r.SNAP_RTSP_PASSWORD_NAME)
        self.assertEqual(g2r.SNAP_RTSP_PASSWORD_REF, "${%s}" % g2r.SNAP_RTSP_PASSWORD_NAME)

    def test_default_marker_dir_is_output_dir(self):         # R5
        with tempfile.TemporaryDirectory() as d:
            base = Path(d, "go2rtc.yaml.in"); base.write_text(BASELINE)
            out = Path(d, "go2rtc.yaml")
            argv = ["go2rtc-config-gen.py", str(base), str(Path(d, "config.yml")), SNAP, str(out)]
            with mock.patch.object(sys, "argv", argv), contextlib.redirect_stderr(io.StringIO()):
                rc = g2r.main()
            self.assertEqual(rc, 0)
            self.assertEqual(Path(d, "rtsp-credentials.source").read_text(), "snap\n")
            self.assertEqual(Path(d, "rtsp-listen.scope").read_text(), "lan\n")



if __name__ == "__main__":
    unittest.main()
