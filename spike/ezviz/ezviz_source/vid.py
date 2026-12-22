"""W-38 §5.2a (D17): the end record's `vid`, what the helper wrote to Frigate in one session. Stdlib only.

au counts write_au calls and idr the IDR ones; kg is the longest gap, in ms, between write_au calls of an IRAP access
unit (BLA, IDR or CRA), the open gap from the last one to the end included, 0 before the first; sk and dr are the
session reassembler's (annexb.Reassembler). Every value is an int clamped to 0..2^32-1.
"""

KEYS = ("au", "idr", "kg", "sk", "dr")
_MAX = 2**32 - 1


def _clamp(x) -> int:
    return max(0, min(int(x), _MAX))


class Counters:
    def __init__(self):
        self.au = 0
        self.idr = 0
        self._kg = 0.0                 # s: the longest closed gap between IRAP writes
        self._last = None              # monotonic time of the last IRAP write

    def wrote(self, idr: bool, irap: bool, t: float) -> None:
        """One write_au call at monotonic t."""
        self.au += 1
        if idr:
            self.idr += 1
        if irap:
            if self._last is not None:
                self._kg = max(self._kg, t - self._last)
            self._last = t

    def record(self, reasm, t: float) -> dict:
        """The five counters at monotonic t; reasm None gives sk and dr 0."""
        kg = round(1000 * max(self._kg, t - self._last if self._last is not None else 0))
        sk, dr = (reasm.sk, reasm.dr) if reasm is not None else (0, 0)
        return {k: _clamp(v) for k, v in zip(KEYS, (self.au, self.idr, kg, sk, dr))}
