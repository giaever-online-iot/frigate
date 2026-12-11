"""W-34 D1-D4: one session's start timeline, written as the end record's `st` key. Stdlib only.

Marks are integer milliseconds since the session's `attempt`, on the monotonic clock; `rsa` and `hk` are durations in
milliseconds. `c` lists the socket factory's calls in order as [start_ms, connect_ms] (connect_ms -1: the connect
raised): call 1 is the login socket, calls 2-11 the plan's 10 steps, call 12 room for one lazy reconnect. Every value
is clamped to 0..ST_MAX_MS, calls past ST_MAX_CALLS are dropped, and the serialized object is at most ST_MAX_BYTES
(D4). Only the fixed KEYS and integers: no host, serial, login, IP or key, by construction (D1).
"""
import json
import threading
import time

from . import constants as C

KEYS = ("imp", "rsa", "hk", "c", "pk", "idr", "out", "fx")


def clamp(v) -> int:
    return max(0, min(C.ST_MAX_MS, int(round(v))))


class Timeline:
    def __init__(self, now=time.monotonic):
        self._now = now
        self.t0 = None
        self._marks = {}
        self._calls = []
        self._lock = threading.Lock()         # the keepalive thread may reach the socket factory too

    def start(self) -> None:
        """The session's attempt: the time base (called inside gate.admit's critical section)."""
        self.t0 = self._now()

    def at(self, key: str, t) -> None:
        """Mark `key` at monotonic time `t`; the first mark of a key wins, None and an unstarted timeline are ignored."""
        if self.t0 is not None and t is not None and key not in self._marks:
            self._marks[key] = (t - self.t0) * 1000.0

    def mark(self, key: str) -> None:
        self.at(key, self._now())

    def dur(self, key: str, seconds: float) -> None:
        if key not in self._marks:
            self._marks[key] = seconds * 1000.0

    def call(self, start: float, connect_s) -> None:
        """One factory call: its monotonic start and its connect time in seconds, or None if the connect raised."""
        if self.t0 is None:
            return
        with self._lock:
            if len(self._calls) < C.ST_MAX_CALLS:
                self._calls.append([clamp((start - self.t0) * 1000.0),
                                    -1 if connect_s is None else clamp(connect_s * 1000.0)])

    def build(self):
        """The `st` object, or None when nothing was marked."""
        with self._lock:
            calls = [list(p) for p in self._calls]
        st = {}
        for k in KEYS:
            if k == "c":
                if calls:
                    st["c"] = calls
            elif k in self._marks:
                st[k] = clamp(self._marks[k])
        while st.get("c") and len(json.dumps(st, separators=(",", ":"))) > C.ST_MAX_BYTES:
            st["c"].pop()                     # unreachable with the fixed keys (287 bytes at the clamp); a guard
        return st or None
