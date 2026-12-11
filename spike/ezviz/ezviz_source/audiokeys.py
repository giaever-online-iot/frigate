"""The per-camera sound switch (spec §5.7, D9): `snap set frigate ezviz.<name>.audio=on|off`. Stdlib only.

`check` (the configure hook) refuses a bad value before anything else is applied; `enabled` (go2rtc-run) names the
cameras whose switch is on, so the generator can append ` audio` to their exec line.
"""
import json
import re
import subprocess
import sys

from . import constants as C


def _audio(cfg, name):
    v = cfg.get(name)
    return (True, v["audio"]) if isinstance(v, dict) and "audio" in v else (False, None)


def check(cfg: dict) -> list:
    problems = []
    for name in sorted(cfg):
        has, val = _audio(cfg, name)
        if not has:
            continue
        if not re.fullmatch(C.NAME_RE, name):
            problems.append(f"ezviz.{name!r}.audio: not a camera name")   # repr: a bad name is not printed verbatim
        elif not (isinstance(val, str) and val in ("on", "off")):
            problems.append(f"ezviz.{name}.audio must be on or off")
    return problems


def enabled(cfg: dict) -> list:
    return sorted(n for n in cfg if re.fullmatch(C.NAME_RE, n) and _audio(cfg, n) == (True, "on"))


def _snapctl_get() -> dict:
    out = subprocess.run(["snapctl", "get", "-d", "ezviz"], capture_output=True, text=True)
    if out.returncode != 0:
        # R11: an unset ezviz key reads as no camera, in every shape: (1) rc 1 with stderr 'has no "ezviz" configuration
        # option', (2) rc 0 with empty or blank stdout, (3) rc 0 with {}, (4) rc 0 with {"ezviz": {}} or {"ezviz": null}.
        # S5 confirms the real snapctl wording and shape on the snap. Any other non-zero answer stays an error.
        if 'has no "ezviz" configuration option' in (out.stderr or ""):
            return {}
        raise RuntimeError("snapctl get failed")
    if not out.stdout.strip():
        return {}
    top = json.loads(out.stdout)
    if not isinstance(top, dict):
        raise ValueError("not an object")
    cfg = top.get("ezviz")
    if cfg is None:
        return {}
    if not isinstance(cfg, dict):
        raise ValueError("not an object")
    return cfg


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1 or argv[0] not in ("check", "enabled"):
        sys.stderr.write("usage: python -m ezviz_source.audiokeys check|enabled\n")
        return 2
    try:
        cfg = _snapctl_get()
    except (RuntimeError, ValueError, OSError):
        if argv[0] == "enabled":
            return 1
        # `check` stays fail-open when `snapctl get` itself fails: `enabled` honours only the literal "on", so an
        # unreadable config can never switch sound on, and failing closed here would block every `snap set`
        # (W-25 branch review m1). Do not "fix" this toward fail-closed.
        cfg = {}
    if argv[0] == "enabled":
        sys.stdout.write(",".join(enabled(cfg)))
        return 0
    problems = check(cfg)
    for p in problems:
        sys.stdout.write("configure: " + p + "\n")
    if problems:
        return 1
    if any(_audio(cfg, n)[0] for n in cfg):
        sys.stdout.write("configure: ezviz audio takes effect at the next go2rtc start "
                         "(a restart, a refresh or a reboot)\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
