# W-28 import proof. Run by the snap's own python3.11, script on stdin:
#   python3.11 - [--cv2-only] < tests/opencv-import-proof.py
# Env: SNAP (required), W28_FRIGATE_ROOT (/opt/frigate), W28_MAPS (/proc/self/maps),
#      W28_TIMEOUT (300 s per module import), W28_PY (command prefix for the per-module
#      subprocesses, shlex.split, default: this interpreter).
# Stdlib only; must run on Python 3.11 and newer.
import os
import re
import shlex
import subprocess
import sys


def main():
    cv2_only = "--cv2-only" in sys.argv[1:]
    snap = os.environ.get("SNAP")
    if not snap:
        print("SNAP is not set", file=sys.stderr)
        return 2
    root = os.environ.get("W28_FRIGATE_ROOT", "/opt/frigate")
    maps_path = os.environ.get("W28_MAPS", "/proc/self/maps")
    timeout = float(os.environ.get("W28_TIMEOUT", "300"))
    py = shlex.split(os.environ.get("W28_PY", "")) or [sys.executable]

    reasons = []
    out = []

    try:
        import cv2
    except Exception as e:
        print("PROOF FAIL: cv2_import %s" % type(e).__name__)
        return 1

    cv2_file = getattr(cv2, "__file__", None) or ""
    out.append("cv2_file %s" % cv2_file)
    want = os.path.realpath(snap) + "/usr/lib/python3.11/site-packages/cv2/"
    if not os.path.realpath(cv2_file).startswith(want):
        reasons.append("cv2_file not under %s" % want)

    version = getattr(cv2, "version", None)
    contrib = getattr(version, "contrib", None) is True
    headless = getattr(version, "headless", None) is not False
    out.append("cv2_contrib %s" % contrib)
    out.append("cv2_headless %s" % (getattr(version, "headless", None) is True))
    if not contrib:
        reasons.append("contrib is not True")
    if headless:
        reasons.append("headless is not False")

    has_face = hasattr(cv2, "face")
    out.append("cv2_face %s" % has_face)
    if not has_face:
        reasons.append("cv2_face missing")

    facemark = "error"
    if has_face:
        try:
            obj = cv2.face.createFacemarkLBF()
            if obj is None:
                reasons.append("cv2_facemark returned None")
            else:
                facemark = type(obj).__name__
        except Exception as e:
            facemark = type(e).__name__
            reasons.append("cv2_facemark raised %s" % facemark)
    out.append("cv2_facemark %s" % facemark)

    paths = set()
    try:
        with open(maps_path) as f:
            for line in f:
                cols = line.split()
                if len(cols) >= 6:
                    paths.add(cols[5])
    except OSError as e:
        reasons.append("maps unreadable: %s" % type(e).__name__)
    m_head = sum(1 for p in paths if "/opencv_python_headless.libs/" in p)
    m_contrib = sum(1 for p in paths if "/opencv_contrib_python.libs/" in p)
    m_out = sum(1 for p in paths
                if "opencv" in p.lower()
                and "/opencv_contrib_python.libs/" not in p
                and "/site-packages/cv2/" not in p)
    out.append("maps_headless %d" % m_head)
    out.append("maps_contrib %d" % m_contrib)
    out.append("maps_opencv_outside %d" % m_out)
    if m_head != 0:
        reasons.append("maps_headless %d != 0" % m_head)
    if m_contrib < 1:
        reasons.append("maps_contrib %d < 1" % m_contrib)
    if m_out != 0:
        reasons.append("maps_opencv_outside %d != 0" % m_out)

    try:
        bic = "opencv_contrib" in cv2.getBuildInformation()
    except Exception:
        bic = False
    out.append("build_info_contrib %s" % bic)
    if not bic:
        reasons.append("build_info_contrib False")

    if not cv2_only:
        pat = re.compile(r"^\s*(import cv2|from cv2)")
        mods = []
        base = os.path.join(root, "frigate")
        for d, _dirs, files in os.walk(base):
            for fn in files:
                if not fn.endswith(".py"):
                    continue
                p = os.path.join(d, fn)
                try:
                    with open(p, encoding="utf-8", errors="replace") as f:
                        hit = any(pat.match(l) for l in f)
                except OSError:
                    continue
                if not hit:
                    continue
                rel = os.path.relpath(p, root)[:-3].replace(os.sep, ".")
                if rel.endswith(".__init__"):
                    rel = rel[:-len(".__init__")]
                mods.append(rel)
        exc_re = re.compile(r"^(\w+(?:Error|Exception))\b", re.M)
        for m in sorted(set(mods)):
            try:
                r = subprocess.run(py + ["-c", "import %s" % m], cwd=root, timeout=timeout,
                                   capture_output=True, text=True, errors="replace")
            except subprocess.TimeoutExpired:
                out.append("module FAIL %s Timeout" % m)
                continue
            if r.returncode == 0:
                out.append("module OK %s" % m)
            else:
                found = exc_re.findall(r.stderr or "")
                out.append("module FAIL %s %s" % (m, found[-1] if found else "Error"))
        out.append("modules_total %d" % len(set(mods)))

    out.append("PROOF FAIL: " + "; ".join(reasons) if reasons else "PROOF PASS")
    print("\n".join(out))
    return 1 if reasons else 0


sys.exit(main())
