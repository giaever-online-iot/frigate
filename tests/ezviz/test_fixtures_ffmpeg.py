"""W-27 D11 / spec §5 test 11: the unsquashed ffmpeg outlives another module's cleanup, extracted exactly once."""
import _path
import json
import os
import subprocess
import unittest
from pathlib import Path

import fixtures

HERE = Path(__file__).resolve().parent
CHILD = r"""
import json, os, sys, unittest
sys.path.insert(0, sys.argv[1])
import fixtures
a = fixtures.real_ffmpeg()
unittest.case.doModuleCleanups()          # another test module finishing
b = fixtures.real_ffmpeg()
print(json.dumps({"a": a, "b": b, "x": os.access(b, os.X_OK)}))
"""
UNSQUASHFS = """#!/bin/sh
# stub: unsquashfs -q -n -d <dir> <file> <path>; counts its calls, makes an executable stand-in ffmpeg
echo call >> "$STUB_COUNT"
while [ "$1" != -d ]; do shift; done; d=$2
mkdir -p "$d/usr/lib/ffmpeg/8.0/bin"
printf '#!/bin/sh\\necho "ffmpeg version stub"\\n' > "$d/usr/lib/ffmpeg/8.0/bin/ffmpeg"
chmod 755 "$d/usr/lib/ffmpeg/8.0/bin/ffmpeg"
"""


class RealFfmpegCache(unittest.TestCase):
    def test_one_extraction_survives_module_cleanup(self):
        tmp = fixtures.tmpdir(self)
        (tmp / "bin").mkdir()
        stub = tmp / "bin" / "unsquashfs"
        stub.write_text(UNSQUASHFS)
        stub.chmod(0o755)
        snap = tmp / "stand-in.snap"
        snap.write_bytes(b"not a squashfs")
        count = tmp / "count"
        env = {k: v for k, v in os.environ.items() if k != "W23_REAL_FFMPEG"}
        env.update(PATH=f"{tmp / 'bin'}:/usr/bin:/bin", M7C_AMD64_SNAP=str(snap), STUB_COUNT=str(count))
        p = subprocess.run([_path.isolated_python(), "-I", "-c", CHILD, str(HERE)], env=env, capture_output=True, text=True,
                           timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        got = json.loads(p.stdout.strip().splitlines()[-1])
        self.assertTrue(got["x"], got)                                   # still executable after the cleanup
        self.assertEqual(got["a"], got["b"])                             # the same path both times
        self.assertEqual(count.read_text().count("call"), 1)             # exactly one extraction (SF1)
