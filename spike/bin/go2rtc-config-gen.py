#!/usr/bin/env python3.11
# shellcheck disable=SC1071
# ^ This is PYTHON, not shell. It lives in spike/bin/ because the wrappers dump part ships
# this directory to $SNAP/bin/, but CI's lint job shellchecks spike/bin/* wholesale; the
# python shebang + directive make shellcheck skip the file (unsupported dialect, disabled)
# instead of parsing python as sh. The shebang is documentation — bin/go2rtc-run invokes
# this explicitly via the snap's python3.11, so the file needs no +x bit.
"""Generate the go2rtc config from the snap baseline layered with the operator's
config.yml `go2rtc:` section.

WHY THIS EXISTS
---------------
Upstream Frigate GENERATES go2rtc's config from config.yml
(docker/main/rootfs/usr/local/go2rtc/create_config.py). The snap previously rendered
a STATIC template and never read config.yml, so cameras added the upstream-documented
way (a `go2rtc:` block in config.yml + camera inputs via rtsp://127.0.0.1:8554/<stream>)
produced RTSP 404s — go2rtc had never heard of those streams. This generator restores
upstream parity: config.yml's `go2rtc:` section now flows through to go2rtc.

Invoked by bin/go2rtc-run on EVERY start with:
    python3.11 go2rtc-config-gen.py --rtsp-access=<mode> --marker-dir=<dir> \
        <baseline.in> <config.yml> <SNAP> <output.yaml> [<ezviz cameras dir>]
(options may appear anywhere; without --rtsp-access the mode is auth, without --marker-dir
the markers go beside the output).

MODEL (mirrors create_config.py's layering; divergences flagged DIVERGENCE below):
  1. Start from the snap BASELINE (config/go2rtc.yaml.in: loopback api listen,
     rtsp :8554, webrtc :8555, the test/testclip exec streams). __SNAP__ -> $SNAP.
     Upstream has no template baseline — its "baseline" is only the defaults it seeds;
     the snap additionally ships fixed listens + synthetic test streams, so those live
     in the template and the operator's section layers OVER them.
  2. Deep-merge the operator's `go2rtc:` mapping OVER the baseline (operator wins per
     key; `streams` dicts UNION so operator cameras coexist with the test streams).
  3. FORCE api.listen = 127.0.0.1:1984 afterward, regardless of operator value
     (M5 security ruling: the go2rtc control API/UI is loopback-only in this snap;
     browsers reach it via nginx's authed /live/* proxy). A redacted warning is logged
     if the operator tried to change it — the attempted value is NEVER printed.
  4. Seed upstream defaults where the operator left keys absent (api.origin="*",
     log.format="text", webrtc.candidates=[...,"stun:8555"], ffmpeg.bin).
  5. Absent config.yml / absent `go2rtc:` key -> baseline only (first boot: go2rtc
     starts before frigate ever renders config.yml).

  6. Cameras (D8, optional 5th argument). Every regular file named
     ^[a-z0-9_]{1,32}\\.conf$ in the ezviz cameras dir is a snap-owned camera: listed by
     name only, NEVER opened. Its stream becomes the ezviz-source exec line (replacing an
     operator stream of the same name, with a redacted warning) and it is preloaded.
  7. API (D20), unconditional: api.local_auth=false and api.base_path="" are always set,
     and /api/preload is appended to an operator api.allow_paths list that lacks it.
     Each change of an operator value logs a warning naming the key, never the value.
  6b. RTSP policy (W-16, D7/D8; runs before 7). auth: a valid operator rtsp username +
     password pair is kept, anything else is replaced by username frigate and the quoted
     placeholder "${GO2RTC_RTSP_PASSWORD}" (go2rtc resolves it from $CREDENTIALS_DIRECTORY).
     loopback: listen forced to 127.0.0.1:8554. open: valid operator pair kept, invalid dropped.
     After the write, rtsp-credentials.source (snap|operator|none) and rtsp-listen.scope
     (loopback|off|lan) go to the marker dir, one word each.

Output is written under umask 077 (operator stream URLs may carry credentials) and its
contents are NEVER printed (config.yml embeds a camera secret on operator hosts).

DIVERGENCES from create_config.py (deliberate, documented):
  * hass.config default (/homeassistant) is NOT seeded — the snap is not the HA OS
    add-on; that path does not exist under strict confinement.
  * ffmpeg4 rtsp_args (LIBAVFORMAT_VERSION_MAJOR < 59) is NOT applied — the snap ships
    ffmpeg >= 7.0 (libavformat >= 59).
  * FRIGATE_* env-var substitution on stream URLs is NOT performed — the go2rtc app
    context carries no FRIGATE_* vars (secrets are embedded directly in config.yml under
    root 0600), and str.format() would additionally corrupt literal `{output}` in the
    baseline exec streams.
  * restricted-source (exec/echo/expr) filtering is NOT applied YET — pending M9 T11 /
    W-16 (spec D13). Upstream filters these sources in the operator's streams unless
    GO2RTC_ALLOW_ARBITRARY_EXEC is set. Since 0.18 an admin can save every config
    section, go2rtc streams included, from the web UI, so config.yml is a remote surface
    too; 0.18.2's own API rejects NEW exec/echo/expr sources on those saves, which leaves
    hand-edited config.yml unfiltered. The baseline's test/testclip exec streams are
    packaging, not operator input, and stay exempt once the filter lands.
  * birdseye restream stream generation is NOT wired — it needs frigate module imports
    in the go2rtc context; out of scope for the config bridge.
  * A config.yml that fails to parse falls back to BASELINE-ONLY (go2rtc still starts,
    serving the test streams) with a redacted warning, rather than aborting — frigate
    surfaces the same parse error loudly to the operator. Unexpected/internal errors
    (missing baseline, unwritable output) still exit non-zero so go2rtc-run's `set -e`
    trips.
"""

import ipaddress
import os
import re
import stat
import sys

import yaml

# DEFAULT_FFMPEG_VERSION in bin/frigate-run; go2rtc's `ffmpeg:` source module needs an
# absolute bin under confinement (bare "ffmpeg" is not on PATH here).
DEFAULT_FFMPEG_VERSION = "8.0"
# Bundled ffmpeg trees (INCLUDED_FFMPEG_VERSIONS in bin/frigate-run); an alias outside this
# set falls back to the default, exactly like upstream.
INCLUDED_FFMPEG_VERSIONS = ("8.0", "7.0", "5.0")

# Loopback-only control API (M5 ruling). Kept as a constant so the force + the
# override-detection compare against one source of truth.
FORCED_API_LISTEN = "127.0.0.1:1984"

# go2rtc's #starttimeout for the helper streams (D8, D17). Must equal STARTTIMEOUT_S in
# spike/ezviz/ezviz_source/constants.py: this script runs on the snap's python3.11 and
# cannot import that package, so a test compares the two as text.
STARTTIMEOUT_S = 60   # W-34 D6

CAMERA_FILE_RE = re.compile(r"[a-z0-9_]{1,32}\.conf")
CAMERA_NAME_RE = re.compile(r"[a-z0-9_]{1,32}")

# W-16 (D7, D8; plan PD1): must equal spike/bin/lib-rtsp.sh (a test compares the text).
DEFAULT_RTSP_ACCESS = "auth"
RTSP_ACCESS_MODES = ("auth", "loopback", "open")
SNAP_RTSP_USERNAME = "frigate"
SNAP_RTSP_PASSWORD_NAME = "GO2RTC_RTSP_PASSWORD"
SNAP_RTSP_PASSWORD_REF = "${GO2RTC_RTSP_PASSWORD}"
FORCED_RTSP_LOOPBACK_LISTEN = "127.0.0.1:8554"
DEFAULT_RTSP_LISTEN = ":8554"
FRIGATE_PLACEHOLDER_RE = re.compile(r"\{FRIGATE_[A-Za-z0-9_]+\}")
EMPTY_DEFAULT_REF_RE = re.compile(r"\$\{[^}:]+:\s*\}")
REF_RE = re.compile(r"\$\{[^}]+\}")
GO2RTC_REF_RE = re.compile(r"\$\{([^}{]+)\}")   # go2rtc v1.9.14 pkg/creds ReplaceVars
CRED_VALUE_RE = re.compile(r"[A-Za-z0-9_-]+")    # R31-I2a / R33: one line, URL- and YAML-safe
# R41/R46: stands in for any reference. Inside a quoted (or block) scalar it is plain text and needs no escaping; in a
# plain scalar its ": " and " #" change what the YAML means, so a reference that was left unquoted fails the check.
R41_TOKEN = "R41: #[]{},&*!|>%@"


class QuotedStr(str):
    """A str the dumper always emits double-quoted (the ${...} placeholder)."""


class _Dumper(yaml.SafeDumper):
    pass


_Dumper.add_representer(
    QuotedStr, lambda d, v: d.represent_scalar("tag:yaml.org,2002:str", str(v), style='"'))


def parse_args(argv):
    """(positional, mode, marker_dir, audio_names) or None on a usage error."""
    pos, mode, marker, audio = [], None, None, None
    for a in argv:
        if a.startswith("--rtsp-access="):
            if mode is not None:
                return None
            mode = a[len("--rtsp-access="):]
            if mode not in RTSP_ACCESS_MODES:
                return None
        elif a.startswith("--marker-dir="):
            if marker is not None:
                return None
            marker = a[len("--marker-dir="):]
        elif a.startswith("--ezviz-audio="):
            if audio is not None:
                return None
            audio = a[len("--ezviz-audio="):]
            audio = audio.split(",") if audio else []
            if not all(CAMERA_NAME_RE.fullmatch(n) for n in audio):
                return None
        elif a.startswith("--"):
            return None
        else:
            pos.append(a)
    if len(pos) not in (4, 5):
        return None
    return pos, (mode or DEFAULT_RTSP_ACCESS), marker, frozenset(audio or ())


def _invalid(value):
    if not isinstance(value, str):
        return True
    if value.strip() == "":
        return True
    if FRIGATE_PLACEHOLDER_RE.fullmatch(value):
        return True
    if value == SNAP_RTSP_PASSWORD_REF:
        return True
    if EMPTY_DEFAULT_REF_RE.fullmatch(value):
        return True
    return False


def cred_problems(username, password):
    """Offending keys; [] when valid or when both are unset (D7, SF3, nit 5)."""
    if username is None and password is None:
        return []
    problems = []
    for key, value in (("rtsp.username", username), ("rtsp.password", password)):
        if value is None or _invalid(value):
            problems.append(key)
    return problems


def ref_keys(username, password):
    return [k for k, v in (("rtsp.username", username), ("rtsp.password", password))
            if isinstance(v, str) and not _invalid(v) and REF_RE.search(v)]


def listen_scope(listen):
    if not isinstance(listen, str):
        return "lan"
    if listen == "":
        return "off"
    host = listen.rsplit(":", 1)[0].strip("[]")
    if host == "localhost":
        return "loopback"
    try:
        if ipaddress.ip_address(host).is_loopback:
            return "loopback"
    except ValueError:
        pass
    return "lan"


def apply_rtsp_policy(cfg, operator_rtsp, mode):
    """D7/D8/PD7 on cfg["rtsp"]; returns the source word. Never logs a value."""
    rtsp = cfg.get("rtsp")
    if not isinstance(rtsp, dict) or rtsp.get("listen") is None:
        log("WARNING operator go2rtc.rtsp is not a mapping, or has no listen; using listen "
            + DEFAULT_RTSP_LISTEN)
        rtsp = dict(rtsp) if isinstance(rtsp, dict) else {}
        rtsp["listen"] = DEFAULT_RTSP_LISTEN
    cfg["rtsp"] = rtsp
    if mode == "loopback":
        op_listen = operator_rtsp.get("listen") if isinstance(operator_rtsp, dict) else None
        if op_listen is not None and op_listen != FORCED_RTSP_LOOPBACK_LISTEN:
            log("WARNING operator go2rtc.rtsp.listen override ignored; forcing loopback "
                + FORCED_RTSP_LOOPBACK_LISTEN + " (rtsp.access=loopback)")
        rtsp["listen"] = FORCED_RTSP_LOOPBACK_LISTEN
        return "none"
    username, password = rtsp.get("username"), rtsp.get("password")
    problems = cred_problems(username, password)
    has_op = not (username is None and password is None)
    if not problems and has_op:
        log("operator rtsp credentials in use")
        refs = ref_keys(username, password)   # R31-I2d: quote_refs (step 6c) emits them double-quoted
        if refs:
            log("WARNING operator go2rtc.rtsp %s is a ${...} reference; go2rtc serves it "
                "literally if it does not resolve" % ", ".join(refs))
        return "operator"
    if mode == "open":
        if problems:
            log("WARNING operator go2rtc.rtsp credentials invalid (%s); removed "
                "(rtsp.access=open: LAN RTSP is anonymous)" % ", ".join(problems))
            for key in ("username", "password"): rtsp.pop(key, None)  # D7 open: drop invalid
        return "none"
    if problems:
        log("WARNING operator go2rtc.rtsp credentials invalid (%s); using the snap credential"
            % ", ".join(problems))
    rtsp["username"] = SNAP_RTSP_USERNAME
    rtsp["password"] = QuotedStr(SNAP_RTSP_PASSWORD_REF)
    return "snap"


def ref_names(text):
    """R39: the ${NAME} / ${NAME:default} names go2rtc forms in TEXT, the YAML it reads: its match spans lines, keys and
    values alike (lines joined, as go2rtc-run's scan, R32); split as go2rtc splits (first ":" at i > 0)."""
    names = set()
    for key in GO2RTC_REF_RE.findall(text.replace("\n", " ")):
        i = key.find(":")
        names.add(key[:i] if i > 0 else key)
    return names


class _Pairs(list):
    """R41: a mapping loaded as its (key, value) pairs, so two keys that become equal stay two entries."""


class _PairLoader(yaml.SafeLoader):
    pass


_PairLoader.add_constructor("tag:yaml.org,2002:map", lambda l, n: _Pairs(l.construct_pairs(n, deep=True)))


def _r41_shape(node, sub):
    """R41: NODE with every mapping as its sorted pairs and, with SUB, every reference in a str replaced by R41_TOKEN
    (once, as go2rtc substitutes once)."""
    if isinstance(node, str):
        return GO2RTC_REF_RE.sub(R41_TOKEN, node) if sub else str(node)
    if isinstance(node, (dict, _Pairs)):
        pairs = node.items() if isinstance(node, dict) else node
        return ("map", sorted(((_r41_shape(k, sub), _r41_shape(v, sub)) for k, v in pairs), key=repr))
    if isinstance(node, (list, tuple)):
        return [_r41_shape(v, sub) for v in node]
    if isinstance(node, (set, frozenset)):
        return ("set", sorted((_r41_shape(v, sub) for v in node), key=repr))
    return node


def refs_keep_structure(text, cfg):
    """R41: go2rtc substitutes each match of its reference regex in TEXT (a match spans lines, quotes and ": ") and
    parses the result. With one token in place of every match, the text must still parse, and to the tree CFG with the
    same replacement in every str key and value. A reference that starts in one scalar and ends in another swallows the
    YAML between them and fails this, whatever its value and wherever go2rtc would resolve it from. So does a reference
    in a plain scalar (R46): the token is not plain-scalar text, and there a default such as [a or *a breaks the YAML."""
    try:
        got = yaml.load(GO2RTC_REF_RE.sub(R41_TOKEN, text), Loader=_PairLoader)
    except (yaml.YAMLError, ValueError):   # ValueError: a scalar that became, say, an impossible date
        return False
    return repr(_r41_shape(got, False)) == repr(_r41_shape(cfg, True))


def key_has_ref(node, key=False):
    """R43: True when a mapping key or a set member, anywhere in NODE, holds "${". go2rtc would substitute into the key:
    a key that becomes "api" or "rtsp" is a duplicate of the section this script forces (go2rtc's parser keeps the first
    one, or rejects the file), and one that grows past 1024 characters is no key at all; go2rtc then runs on its defaults."""
    if isinstance(node, str):
        return key and "${" in node
    if isinstance(node, dict):
        return any(key_has_ref(k, True) or key_has_ref(v, key) for k, v in node.items())
    if isinstance(node, (set, frozenset)):
        return any(key_has_ref(v, True) for v in node)
    if isinstance(node, (list, tuple)):
        return any(key_has_ref(v, key) for v in node)
    return False


def quote_refs(node):
    """R34: every str value holding a ${...} reference, anywhere in the tree, is emitted double-quoted. R46: a tuple
    (PyYAML's !!omap and !!pairs entries) becomes a list, which dumps the same, so that its items are quoted too."""
    items = node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else ()
    for k, v in list(items):
        if isinstance(v, tuple):
            v = node[k] = list(v)
        if isinstance(v, str) and "${" in v:
            node[k] = QuotedStr(v)
        else:
            quote_refs(v)


def write_marker(path, word):
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(word + "\n")
    os.replace(tmp, path)


def resolve_ffmpeg_path(path: str, binary: str, snap: str) -> str:
    """Resolve Frigate's top-level `ffmpeg.path` (alias or absolute dir) to a binary path.
    Mirrors upstream v0.18.2 frigate/util/config.py resolve_ffmpeg_path, except bundled
    trees live under $SNAP: "default"/unknown alias -> default tree, INCLUDED alias -> that
    tree, absolute path -> <path>/bin/<binary>."""
    if path == "default" or (
        not path.startswith("/") and path not in INCLUDED_FFMPEG_VERSIONS
    ):
        version = DEFAULT_FFMPEG_VERSION
    elif path in INCLUDED_FFMPEG_VERSIONS:
        version = path
    else:
        return "%s/bin/%s" % (path, binary)
    return "%s/usr/lib/ffmpeg/%s/bin/%s" % (snap, version, binary)


def log(msg: str) -> None:
    """Redacted-safe status line to stderr (systemd journal). Never emits config data."""
    sys.stderr.write("go2rtc-config-gen: " + msg + "\n")


def deep_merge(base: dict, over: dict) -> dict:
    """Recursively merge `over` onto `base`; `over` wins per key. Nested mappings merge
    (so streams UNION); non-mapping values are replaced wholesale. Mirrors how upstream
    layers the operator section over its seeded keys."""
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def list_camera_names(cameras_dir: str) -> list:
    """Names of the snap-owned ezviz cameras: regular files `<name>.conf`, by name only.
    The files are never opened (they hold camera logins). A symlink, a directory or any
    other file type is not a camera. A missing/unreadable dir means no cameras. A missing dir
    (ENOENT) is the normal state of an install without ezviz cameras and logs nothing; any
    other error logs one fixed-form warning (W-23 fix wave 1, N1)."""
    try:
        entries = sorted(os.listdir(cameras_dir))
    except FileNotFoundError:
        return []
    except OSError as e:
        log("WARNING ezviz cameras dir unreadable (%s); no ezviz cameras emitted"
            % e.__class__.__name__)
        return []
    names = []
    for entry in entries:
        if not re.fullmatch(CAMERA_FILE_RE, entry):
            continue
        try:
            st = os.lstat(os.path.join(cameras_dir, entry))
        except OSError:
            continue
        if stat.S_ISREG(st.st_mode):
            names.append(entry[: -len(".conf")])
    return names


def main() -> int:
    parsed = parse_args(sys.argv[1:])
    if parsed is None:
        log("ERROR usage: go2rtc-config-gen.py <baseline.in> <config.yml> <SNAP> <output.yaml> "
            "[<ezviz cameras dir>] [--rtsp-access=auth|loopback|open] [--marker-dir=<dir>] [--ezviz-audio=<n1,n2>]")
        return 2
    pos, mode, marker_dir, audio_names = parsed
    baseline_path, config_path, snap, output_path = pos[:4]
    cameras_dir = pos[4] if len(pos) == 5 else None
    if marker_dir is None:
        marker_dir = os.path.dirname(output_path)

    # --- 1. baseline (template) --------------------------------------------------------
    # Missing baseline is an INTERNAL error (packaging bug) -> non-zero so go2rtc-run trips.
    try:
        with open(baseline_path) as f:
            baseline_raw = f.read()
    except OSError as e:
        log("ERROR cannot read baseline %s: %s" % (baseline_path, e.__class__.__name__))
        return 1
    baseline_raw = baseline_raw.replace("__SNAP__", snap)
    try:
        cfg = yaml.safe_load(baseline_raw) or {}
    except yaml.YAMLError as e:
        log("ERROR baseline template is not valid YAML: %s" % e.__class__.__name__)
        return 1
    if not isinstance(cfg, dict):
        log("ERROR baseline template did not parse to a mapping")
        return 1

    # --- 2. operator go2rtc section (deep-merge OVER baseline) --------------------------
    operator_g2r = {}
    top_path = "default"  # Frigate's top-level ffmpeg.path (create_config.py:94-95)
    if os.path.exists(config_path):
        try:
            with open(config_path) as f:
                full = yaml.safe_load(f.read()) or {}
            section = full.get("go2rtc") if isinstance(full, dict) else None
            if isinstance(full, dict) and isinstance(full.get("ffmpeg"), dict):
                top_path = str(full["ffmpeg"].get("path", "default"))
            if isinstance(section, dict):
                operator_g2r = section
                log("operator go2rtc: section merged from config.yml")
            elif section is not None:
                log("WARNING config.yml go2rtc: is not a mapping; ignored (baseline only)")
            else:
                log("no go2rtc: section in config.yml; using baseline only")
        except yaml.YAMLError:
            # DIVERGENCE: fall back to baseline rather than abort. Never echo the reason
            # detail (could quote credential-bearing lines); frigate reports it loudly.
            log("WARNING config.yml failed to parse; using baseline only (fix config.yml)")
        except OSError as e:
            log("WARNING cannot read config.yml (%s); using baseline only"
                % e.__class__.__name__)
    else:
        log("config.yml absent (first boot / not yet rendered); using baseline only")

    if operator_g2r:
        cfg = deep_merge(cfg, operator_g2r)

    # --- 3. FORCE loopback api.listen (M5) ---------------------------------------------
    api = cfg.get("api")
    if not isinstance(api, dict):
        api = {}
    attempted = api.get("listen")
    if attempted is not None and attempted != FORCED_API_LISTEN:
        # Redacted: the attempted value is not printed.
        log("WARNING operator go2rtc.api.listen override ignored; forcing loopback "
            + FORCED_API_LISTEN + " (control API is loopback-only in this snap)")
    api["listen"] = FORCED_API_LISTEN
    cfg["api"] = api

    # --- 4. upstream defaults where absent ---------------------------------------------
    # CORS origin so the frigate integration / card work (upstream parity; harmless on a
    # loopback listen).
    if cfg["api"].get("origin") is None:
        cfg["api"]["origin"] = "*"

    # Readable logs (upstream sets log.format=text).
    log_cfg = cfg.get("log")
    if not isinstance(log_cfg, dict):
        log_cfg = {}
        cfg["log"] = log_cfg
    if log_cfg.get("format") is None:
        log_cfg["format"] = "text"

    # webrtc STUN candidate default so webrtc can negotiate (upstream: stun:8555, plus the
    # add-on's discovered internal candidate if present — absent in the snap context).
    webrtc = cfg.get("webrtc")
    if not isinstance(webrtc, dict):
        webrtc = {}
        cfg["webrtc"] = webrtc
    if webrtc.get("candidates") is None:
        candidates = []
        internal = os.environ.get("FRIGATE_GO2RTC_WEBRTC_CANDIDATE_INTERNAL")
        if internal:
            candidates.append(internal)
        candidates.append("stun:8555")
        webrtc["candidates"] = candidates

    # ffmpeg bin so go2rtc's `ffmpeg:` source module resolves under confinement.
    ffmpeg = cfg.get("ffmpeg")
    if not isinstance(ffmpeg, dict):
        ffmpeg = {}
        cfg["ffmpeg"] = ffmpeg
    if ffmpeg.get("bin") is None:
        # Upstream parity: create_config.py:94-95 + util/config.py resolve_ffmpeg_path @ v0.18.2.
        ffmpeg["bin"] = resolve_ffmpeg_path(top_path, "ffmpeg", snap)

    # --- 6. snap-owned ezviz cameras (D8) ----------------------------------------------
    # After the operator merge, so the snap-owned stream wins over an operator stream of
    # the same name. The operator's value is never printed.
    if cameras_dir is not None:
        names = list_camera_names(cameras_dir)
        if names:
            streams = cfg.get("streams")
            if not isinstance(streams, dict):
                streams = {}
            preload = cfg.get("preload")
            if not isinstance(preload, dict):
                preload = {}
            for name in names:
                if name in streams:
                    del streams[name]
                    log("WARNING operator go2rtc stream %s replaced by the snap-owned "
                        "ezviz camera" % name)
                # Keep this literal exactly as it is: W-27's serve-ezviz.test.sh check 11m seds and diffs this exact
                # exec text, so any rewording or reordering of it fails that check (W-25 branch review item 20).
                line = "exec:%s/bin/ezviz-source %s {output}#killsignal=15#killtimeout=5" % (
                    snap, name)
                if name in audio_names:   # W-25: the helper's third argument sits between {output} and the options
                    line = line.replace("{output}#", "{output} audio#", 1)
                if STARTTIMEOUT_S != 30:
                    line += "#starttimeout=%d" % STARTTIMEOUT_S
                streams[name] = line
                preload[name] = "video"
            cfg["streams"] = streams
            cfg["preload"] = preload

    # --- 6b. RTSP policy (W-16, D7/D8). It runs BEFORE step 7 on purpose: the serve-ezviz 9m
    # mutation cuts step 7 up to the write, and the policy must survive that cut. ------------
    source = apply_rtsp_policy(cfg, operator_g2r.get("rtsp"), mode)
    rtsp = cfg["rtsp"]
    scope = listen_scope(rtsp.get("listen"))

    # --- 6c. ${...} references (W-16 R33/R34/R41/R43). go2rtc substitutes ${NAME} into this file's TEXT before parsing
    # it, from its own env: section first, then $CREDENTIALS_DIRECTORY/NAME (go2rtc-run checks those files), then its
    # process environment (snapd's, not operator input: out of scope). A value that breaks the YAML makes go2rtc run on
    # its defaults (an anonymous API and RTSP on every interface), so every str value holding a reference is emitted
    # double-quoted, where the [A-Za-z0-9_-] alphabet is always safe (R34), and step 5 refuses a reference in a key
    # (R43), and checks the referenced env: values (R33/R39) and the reference boundaries (R41) on the text it writes.
    # Before step 7 so serve-ezviz's 9m cut keeps it.
    quote_refs(cfg)

    # --- 7. force the API settings the re-arm relies on (D20), unconditional -----------
    api = cfg["api"]
    if api.get("local_auth") not in (None, False):
        log("WARNING operator go2rtc.api.local_auth overridden (forced false; the "
            "preload re-arm needs loopback requests without a login)")
    api["local_auth"] = False
    if api.get("base_path") not in (None, ""):
        log("WARNING operator go2rtc.api.base_path overridden (forced empty; the "
            "re-arm and frigate use fixed API paths)")
    api["base_path"] = ""
    allow = api.get("allow_paths")
    if isinstance(allow, list) and "/api/preload" not in allow:
        allow.append("/api/preload")
        log("WARNING operator go2rtc.api.allow_paths overridden (/api/preload added "
            "for the preload re-arm)")

    # --- 5. write (umask 077; contents NEVER printed) ----------------------------------
    text = yaml.dump(cfg, Dumper=_Dumper, default_flow_style=False, sort_keys=True)
    # R43: no "${" in a mapping key or a set member (see key_has_ref). Refused like R33: nothing is written.
    if key_has_ref(cfg):
        log("ERROR a ${...} reference in a mapping key; refusing")
        return 1
    # R44: go2rtc reads the env: keys as strings (123 is "123" to it), so a key that is not a str here would escape the
    # value check below. The key is named, never the value.
    for name in (cfg.get("env") if isinstance(cfg.get("env"), dict) else {}):
        if not isinstance(name, str):
            log("ERROR go2rtc env key %s is not a string; refusing" % (name,))
            return 1
    # R33/R39: a ${NAME} that go2rtc forms in this exact text, and whose NAME is a key of the env: section, needs an env
    # value of one line of [A-Za-z0-9_-]; otherwise refuse, so go2rtc-run (set -e) never execs go2rtc. Never the value.
    env = cfg.get("env") if isinstance(cfg.get("env"), dict) else {}
    for name in sorted(ref_names(text)):
        if name in env and not (isinstance(env[name], str) and CRED_VALUE_RE.fullmatch(env[name])):
            log("ERROR go2rtc env %s referenced as ${%s} is not one line of A-Z a-z 0-9 - _; refusing" % (name, name))
            return 1
    # R41: every reference must lie inside one scalar; with R31/R33 (a substituted value is one line of [A-Za-z0-9_-]),
    # R34 (double quotes) and R43 (no reference in a key) a substitution then never changes the YAML's structure.
    if not refs_keep_structure(text, cfg):
        log("ERROR a ${...} reference crosses a YAML scalar boundary; refusing")
        return 1
    os.umask(0o077)
    try:
        # Write to a temp sibling then rename, so a crash mid-write can't leave go2rtc a
        # truncated config on the next read.
        tmp = output_path + ".tmp"
        with open(tmp, "w") as f:
            f.write(text)
        os.replace(tmp, output_path)
    except OSError as e:
        log("ERROR cannot write %s: %s" % (output_path, e.__class__.__name__))
        return 1
    try:
        write_marker(os.path.join(marker_dir, "rtsp-credentials.source"), source)
        write_marker(os.path.join(marker_dir, "rtsp-listen.scope"), scope)
    except OSError as e:
        log("ERROR cannot write rtsp markers: %s" % e.__class__.__name__)
        return 1

    log("wrote %s (%d stream(s), api loopback-sealed)"
        % (output_path, len(cfg.get("streams") or {})))
    return 0


if __name__ == "__main__":
    sys.exit(main())
