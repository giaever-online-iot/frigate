"""cam2 candidate audio RTP timestamp shapes. ts(k) for AU k (k from 0), all mod 2**32."""
import math
B = 0x2C5A71E0
def ts_1024(k):  return (B + 1024 * k) % 2**32
def ts_90k(k):   return (B + 5760 * k) % 2**32
def ts_tick10(k): return (B + 160 * math.floor(6.4 * k + 1e-9)) % 2**32   # 16 kHz units of a 10-ms system tick
def ts_pair(k):  return (B + 2048 * (k // 2)) % 2**32
def ts_alt40(k): return (B + 1024 * k + (40 if k % 2 else 0)) % 2**32
def ts_8k(k):    return (B + 512 * k) % 2**32
SHAPES = {"1024": ts_1024, "90k": ts_90k, "tick10": ts_tick10, "pair": ts_pair, "alt40": ts_alt40, "8k": ts_8k}
