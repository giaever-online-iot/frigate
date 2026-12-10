"""The hourly login ceiling's one source: $SNAP_COMMON/ezviz/limits.json (W-33 D7, D8). Stdlib only."""
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from . import constants as C
from . import paths
from .ledger import _fsync_dir


@dataclass(frozen=True)
class Limits:
    logins_per_hour: int
    source: str            # "file", "default" or "invalid"


DEFAULT = Limits(C.DEFAULT_LOGINS_PER_HOUR, "default")
INVALID = Limits(C.W23_LOGINS_PER_HOUR, "invalid")
_KEY = "logins_per_hour"
_USAGE = "usage: ezviz_source.limits write [1-60]"


def parse(data: bytes) -> Limits:
    try:
        obj = json.loads(data)
    except (ValueError, UnicodeDecodeError):
        return INVALID
    if not isinstance(obj, dict) or set(obj) != {_KEY}:
        return INVALID
    n = obj[_KEY]
    if type(n) is not int or not 1 <= n <= C.MAX_LOGINS_PER_HOUR:
        return INVALID
    return Limits(n, "file")


def load(path: Path | None = None) -> Limits:
    path = paths.limits_file() if path is None else path
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            with os.fdopen(fd, "rb", closefd=False) as f:
                data = f.read()
        finally:
            os.close(fd)
    except FileNotFoundError:
        return DEFAULT
    except OSError:
        return INVALID
    return parse(data)


def write(value: int, path: Path | None = None) -> None:
    if type(value) is not int or not 1 <= value <= C.MAX_LOGINS_PER_HOUR:
        raise ValueError(f"logins_per_hour must be an integer 1-{C.MAX_LOGINS_PER_HOUR}")
    path = paths.limits_file() if path is None else path
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.unlink()
    except FileNotFoundError:
        pass
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        os.write(fd, (json.dumps({_KEY: value}) + "\n").encode())
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)
    _fsync_dir(path.parent)


def main(argv: list) -> int:
    os.umask(0o077)
    if not argv or argv[0] != "write" or len(argv) > 2:
        print(_USAGE, file=sys.stderr)
        return 2
    if len(argv) == 2:
        if not re.fullmatch(r"[1-9][0-9]*", argv[1]) or int(argv[1]) > C.MAX_LOGINS_PER_HOUR:
            print(_USAGE, file=sys.stderr)
            return 2
        value = int(argv[1])
    else:
        value = C.DEFAULT_LOGINS_PER_HOUR
    try:
        write(value)
    except OSError as e:
        print(f"configure: ezviz limits write failed ({type(e).__name__})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
