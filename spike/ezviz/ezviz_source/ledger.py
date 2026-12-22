"""The per-camera ledger (spec §4.3, D18, D21; plan P8, SF12). Stdlib only.

One JSON object per line: {"t": epoch, "ev": str, "dur": float|None} plus "syn": true on synthetic records,
"why" on an end a watchdog chose (W-27 D5), or the end's cause (W-37), "audio" on "published" (W-25 D21) and
"st" on an end (W-34 D1, the start timeline), "at", "net" and "vid" on an end (W-38). W-34 D11 adds "logout"
records ({"res", "sent", "a"}), written after their session's end. Every reader ignores a key, and a record class,
it does not know.
A torn LAST line is skipped; any other bad line raises LedgerDamaged (P8). The ledger lock is flock on the
ledger file itself (D18); because trim() replaces the file, a locker re-checks after flock that it holds the
inode the path names now, and retries if not (SF12). trim() must be the last operation under a lock.
"""
import fcntl
import json
import os
from pathlib import Path

from . import constants as C
from . import signals


class LedgerDamaged(Exception):
    pass


class LedgerIOError(Exception):
    pass


def _valid(rec) -> bool:
    t = rec.get("t") if isinstance(rec, dict) else None
    return (isinstance(t, (int, float)) and not isinstance(t, bool)
            and isinstance(rec.get("ev"), str))


def last_unlatch_index(recs: list) -> int:
    """The index of the last unlatch record, -1 if there is none."""
    for i in range(len(recs) - 1, -1, -1):
        if recs[i]["ev"] == "unlatch":
            return i
    return -1


def parse(data: bytes) -> list:
    lines = data.split(b"\n")
    tail = lines.pop()                       # bytes after the last newline: a torn line if not empty
    out = []
    for i, line in enumerate(lines):
        try:
            rec = json.loads(line)
        except ValueError:
            rec = None
        if not _valid(rec):
            if i == len(lines) - 1 and tail == b"":
                continue                     # the last line, newline-terminated but bad: torn
            raise LedgerDamaged()
        out.append(rec)
    return out                               # a non-empty tail has no newline: torn, skipped


def _accepted_end(data: bytes) -> int:
    """Offset just past the last line parse() would accept: a torn last line is cut whether or not it ends in a newline (C7)."""
    end = data.rfind(b"\n") + 1             # drops a non-empty tail without newline
    if end == len(data) and end:             # no torn tail: examine the last line only then (a bad line before a tail is mid-file damage, P8)
        start = data.rfind(b"\n", 0, end - 1) + 1
        try:
            rec = json.loads(data[start:end])
        except ValueError:
            rec = None
        if not _valid(rec):
            return start                     # newline-terminated but bad: torn too
    return end


def _fsync_dir(d: Path) -> None:
    fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def read_path(path) -> list:
    """The records of the file the PATH names now (not a held fd's inode, which trim() may have replaced)."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        try:
            chunks = []
            while True:
                b = os.read(fd, 65536)
                if not b:
                    break
                chunks.append(b)
        finally:
            os.close(fd)
    except OSError as e:
        raise LedgerIOError(type(e).__name__) from None
    return parse(b"".join(chunks))


class Ledger:
    """Context manager: holds flock(LOCK_EX) on the ledger file for its whole body."""

    def __init__(self, path):
        self.path = Path(path)
        self._fd = None

    def __enter__(self):
        try:
            while True:
                fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX)
                    held = os.fstat(fd)
                except OSError:
                    os.close(fd)             # do not leak the fd on a lock failure
                    raise
                try:
                    now = os.stat(self.path, follow_symlinks=False)
                except FileNotFoundError:
                    now = None
                if now is not None and (held.st_ino, held.st_dev) == (now.st_ino, now.st_dev):
                    self._fd = fd
                    return self
                os.close(fd)                 # trim() replaced the file while we waited: lock the new one
        except OSError as e:
            raise LedgerIOError(type(e).__name__) from None

    def __exit__(self, *exc):
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None
        return False

    def _read(self) -> bytes:
        os.lseek(self._fd, 0, os.SEEK_SET)
        chunks = []
        while True:
            b = os.read(self._fd, 65536)
            if not b:
                return b"".join(chunks)
            chunks.append(b)

    def records(self) -> list:
        try:
            return parse(self._read())
        except OSError as e:
            raise LedgerIOError(type(e).__name__) from None

    def append(self, rec: dict) -> None:
        line = (json.dumps(rec, separators=(",", ":")) + "\n").encode()
        try:
            signals.hook("enospc_append")
            data = self._read()
            end = _accepted_end(data)
            if end != len(data):
                os.ftruncate(self._fd, end)  # never join a new record to a torn one, nor bury it mid-file (C7)
            os.lseek(self._fd, 0, os.SEEK_END)
            if signals.hook_active("pause_cs:" + rec["ev"]):    # K1 test: a SIGTERM lands mid-record
                half = len(line) // 2
                os.write(self._fd, line[:half])
                signals.hook("pause_cs:" + rec["ev"])
                line = line[half:]
            if os.write(self._fd, line) != len(line):
                raise OSError("short write")
            os.fsync(self._fd)
            _fsync_dir(self.path.parent)
        except OSError as e:
            raise LedgerIOError(type(e).__name__) from None

    def trim(self, now: float) -> None:
        """Keep the last 7 days and always the last unlatch (D15): a latch is cleared by the unlatch record."""
        recs = self.records()
        lu = last_unlatch_index(recs)
        keep = [r for i, r in enumerate(recs) if r["t"] >= now - C.TRIM_KEEP_S or i == lu]
        if len(keep) == len(recs):
            return
        tmp = self.path.with_name(self.path.name + ".tmp")
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
            try:
                data = b"".join((json.dumps(r, separators=(",", ":")) + "\n").encode() for r in keep)
                if os.write(fd, data) != len(data):    # B1: a partial file must never be renamed over the ledger
                    raise OSError("short write")
                os.fsync(fd)
            finally:
                os.close(fd)
            os.replace(tmp, self.path)
            _fsync_dir(self.path.parent)
        except OSError as e:
            raise LedgerIOError(type(e).__name__) from None
