"""The PT-104 audio route: one hub-camera RTP body to one raw AAC access unit (W-25 D2, D3, spec 5.1). Stdlib only.

Follows pyEzvizApi 2.0.0, pyezvizapi/streaming/media/rtp.py, line for line, and is differential-tested against it
(tests/ezviz/test_aac.py). It reuses annexb's frame and RTP parsing; it never writes an audio byte anywhere (D11).
"""
from collections import Counter

from . import annexb

SAMPLE_RATES = (96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000, 7350)
# rtp.py:33-47 (IDMX_AAC_SAMPLE_RATES), the ADTS sampling_frequency_index order
AAC_STREAM_TYPE = 0x0F                  # a 0x45 descriptor naming this stream type marks an AAC payload type
DEFAULT_AAC_PT = 104                    # the fallback when no 0x45 names AAC
SAMPLES_PER_FRAME = 1024
ADTS_HEADER_SIZE = 7                    # rtp.py:30
ADTS_MAX = 0x1FFF                       # rtp.py:31 (IDMX_AAC_ADTS_MAX_FRAME_LENGTH)
EXT_PROFILE_AUDIO = 0x4000              # rtp.py:625 (_idmx_audio_extension_is_aac)
# One AAC-LC frame of digital silence per (rate, channels), the raw AU without an ADTS header. Synthetic: ffmpeg n8.1.1
# `anullsrc=r=16000:cl=mono -c:a aac -b:a 32k`, a steady-state frame (only frame 0, the 21-byte priming frame, differs); the decode test
# in tests/ezviz/test_aac.py pins it.
SILENT_AU = {(16000, 1): bytes.fromhex("01182007")}


def descriptor(ext: bytes):
    """rtp.py:595-614 (idmx_aac_descriptor): the first valid 0x43 TLV of an extension body -> (rate, channels)."""
    o = 0
    while o + 2 <= len(ext):
        length = ext[o + 1]
        end = o + length + 2
        if end > len(ext):
            break
        if ext[o] == 0x43 and length >= 10:
            channels = (ext[o + 4] & 0x01) + 1
            rate = (ext[o + 5] << 14) | (ext[o + 6] << 6) | (ext[o + 7] >> 2)
            if rate in SAMPLE_RATES and channels in (1, 2):
                return rate, channels
        o = end
    return None


def access_unit(payload: bytes):
    """rtp.py:635-644 (_idmx_aac_access_unit): one RFC 3640 AU (AU-headers-length 16, index 0), else None."""
    if len(payload) < 4 or int.from_bytes(payload[:2], "big") != 16:
        return None
    header = int.from_bytes(payload[2:4], "big")
    if header & 0x07 or header >> 3 != len(payload) - 4:
        return None
    return payload[4:]


def adts_header(n: int, rate: int, channels: int) -> bytes:
    """rtp.py:658-677 (_aac_adts_header): 7 bytes, AAC-LC, no CRC. ValueError for an unknown rate or past ADTS_MAX."""
    try:
        index = SAMPLE_RATES.index(rate)
    except ValueError as err:
        raise ValueError(f"unsupported AAC sample rate: {rate}") from err
    length = n + ADTS_HEADER_SIZE
    if length > ADTS_MAX:
        raise ValueError("AAC access unit exceeds the ADTS frame limit")
    profile = 1                          # object type 2 (AAC-LC) minus 1
    return bytes((0xFF, 0xF1, (profile << 6) | (index << 2) | (channels >> 2),
                  ((channels & 0x03) << 6) | (length >> 11), (length >> 3) & 0xFF,
                  ((length & 0x07) << 5) | 0x1F, 0xFC))


def aac_pts(desc: dict) -> frozenset:
    """rtp.py:547-562 (rtp_codec_payload_types) with the fallback: the PTs a 0x45 names 0x0F, else {104} minus
    every assigned PT."""
    named = frozenset(pt for pt, st in desc.items() if st == AAC_STREAM_TYPE)
    return named or frozenset({DEFAULT_AAC_PT}) - frozenset(desc)


class AacRoute:
    """push(body, desc) -> (raw_au, rtp_ts) for a valid AAC body, else None.

    meta: the latest valid 0x43 seen on any payload type. drops: 'shape' (not one RFC 3640 AU) and 'size' (too big for
    ADTS); a body on a payload type that is not AAC is passed over without a count. ext_4000: bodies whose RTP
    extension profile is 0x4000 (read by GB).
    """

    def __init__(self):
        self.meta = None
        self.drops = Counter()
        self.ext_4000 = 0

    def push(self, body: bytes, desc: dict):
        framed = annexb._frame_of(body)
        if framed is None:
            return None
        pkt = annexb._rtp_of(framed[0])
        if pkt is None:
            return None
        if pkt.has_ext:
            found = descriptor(pkt.ext)
            if found is not None:
                self.meta = found
            if pkt.profile == EXT_PROFILE_AUDIO:
                self.ext_4000 += 1
        if pkt.pt not in aac_pts(desc):
            return None
        au = access_unit(pkt.payload)
        if au is None:
            self.drops["shape"] += 1
            return None
        if len(au) + ADTS_HEADER_SIZE > ADTS_MAX:
            self.drops["size"] += 1
            return None
        return au, pkt.ts
