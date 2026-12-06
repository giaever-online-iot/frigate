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

    def emit(line):
        print(line, flush=True)

    try:
        import cv2
    except Exception as e:
        emit("cv2_import_error %s: %s" % (type(e).__name__, str(e).replace("\n", " ")[:300]))
        emit("PROOF FAIL: cv2_import %s" % type(e).__name__)
        return 1

    cv2_file = getattr(cv2, "__file__", None) or ""
    emit("cv2_file %s" % cv2_file)
    want = os.path.realpath(snap) + "/usr/lib/python3.11/site-packages/cv2/"
    if not os.path.realpath(cv2_file).startswith(want):
        reasons.append("cv2_file not under %s" % want)

    version = getattr(cv2, "version", None)
    contrib = getattr(version, "contrib", None) is True
    headless = getattr(version, "headless", None) is not False
    emit("cv2_contrib %s" % contrib)
    emit("cv2_headless %s" % (getattr(version, "headless", None) is True))
    if not contrib:
        reasons.append("contrib is not True")
    if headless:
        reasons.append("headless is not False")

    has_face = hasattr(cv2, "face")
    emit("cv2_face %s" % has_face)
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
    emit("cv2_facemark %s" % facemark)

    paths = set()
    try:
        with open(maps_path) as f:
            for line in f:
                cols = line.split(None, 5)
                if len(cols) >= 6:
                    paths.add(cols[5].rstrip("\n"))
    except OSError as e:
        reasons.append("maps unreadable: %s" % type(e).__name__)
    tree = os.path.realpath(snap) + "/"
    pysp = "usr/lib/python3.11/site-packages/"

    def outside(p):
        # Inside the snap tree only the tree-relative part counts, so a scratch
        # dir named "*opencv*" is not an offender.
        if p.startswith(tree):
            rel = p[len(tree):]
            return ("opencv" in rel.lower()
                    and not rel.startswith(pysp + "opencv_contrib_python.libs/")
                    and not rel.startswith(pysp + "cv2/"))
        return ("opencv" in p.lower()
                and "/opencv_contrib_python.libs/" not in p
                and "/site-packages/cv2/" not in p)

    heads = sorted(p for p in paths if "/opencv_python_headless.libs/" in p)
    outs = sorted(p for p in paths if outside(p))
    m_head = len(heads)
    m_contrib = sum(1 for p in paths if "/opencv_contrib_python.libs/" in p)
    m_out = len(outs)
    emit("maps_headless %d" % m_head)
    emit("maps_contrib %d" % m_contrib)
    emit("maps_opencv_outside %d" % m_out)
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
    emit("build_info_contrib %s" % bic)
    if not bic:
        reasons.append("build_info_contrib False")
    for p in heads:
        emit("maps_headless_path %s" % p)
    for p in outs:
        emit("maps_outside_path %s" % p)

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
        ok = 0
        for m in sorted(set(mods)):
            try:
                r = subprocess.run(py + ["-c", "import %s" % m], cwd=root, timeout=timeout,
                                   capture_output=True, text=True, errors="replace")
            except subprocess.TimeoutExpired:
                emit("module FAIL %s Timeout" % m)
                emit("module_err %s Timeout" % m)
                continue
            if r.returncode == 0:
                ok += 1
                emit("module OK %s" % m)
            else:
                found = exc_re.findall(r.stderr or "")
                emit("module FAIL %s %s" % (m, found[-1] if found else "Error"))
                tail = [l for l in (r.stderr or "").splitlines() if l.strip()]
                emit("module_err %s %s" % (m, tail[-1].strip()[:300] if tail else "exit %d" % r.returncode))
        emit("modules_total %d" % len(set(mods)))
        emit("modules_ok %d" % ok)

    emit("PROOF FAIL: " + "; ".join(reasons) if reasons else "PROOF PASS")
    return 1 if reasons else 0


sys.exit(main())
