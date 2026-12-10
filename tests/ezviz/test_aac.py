# tests/ezviz/test_aac.py
import _path  # noqa: F401
import random
import subprocess
import unittest

import fixtures
from fixtures import desc43, rfc3640, rtp_body, tlvs
from ezviz_source import aac
from pyezvizapi.streaming.media import rtp as lib


def libpkt(ext: bytes = b"", payload: bytes = b"", profile=0xBEDE):
    return lib.RtpPacket(payload=payload, payload_type=104, sequence=1, timestamp=0, ssrc=0x55667788, marker=False,
                         extension_profile=profile if ext else None, extension_data=ext)


class Descriptor(unittest.TestCase):
    def test_reads_rate_and_channels(self):
        self.assertEqual(aac.descriptor(tlvs(desc43(16000, 1))), (16000, 1))
        self.assertEqual(aac.descriptor(tlvs(desc43(48000, 2))), (48000, 2))

    def test_needs_ten_bytes(self):                       # the fake camera's old 6-byte 0x43 (spec B5)
        self.assertIsNone(aac.descriptor(tlvs(desc43(16000, 1, length=6))))

    def test_unknown_rate_is_none(self):
        self.assertIsNone(aac.descriptor(tlvs(desc43(15999, 1))))

    def test_matches_the_library(self):
        rng = random.Random(25)
        cases = [tlvs(desc43(r, c, length=n)) for r in aac.SAMPLE_RATES + (15999, 0) for c in (1, 2)
                 for n in (6, 10, 12)]
        cases += [tlvs(bytes([0x42, 14]) + bytes(14), desc43(8000, 2)), bytes(rng.randrange(256) for _ in range(40))]
        for ext in cases:
            self.assertEqual(aac.descriptor(ext), lib.idmx_aac_descriptor([libpkt(ext)]), ext.hex())


class AccessUnit(unittest.TestCase):
    def test_one_au(self):
        au = bytes(range(256)) + bytes(20)                # 276 bytes: AU header 0x08A0 (spec §2.2)
        self.assertEqual(rfc3640(au)[2:4], b"\x08\xa0")
        self.assertEqual(aac.access_unit(rfc3640(au)), au)

    def test_matches_the_library(self):
        au = bytes(100)
        for p in (rfc3640(au), b"\x00\x20" + rfc3640(au)[2:], rfc3640(au)[:3] + b"\x21" + au,
                  rfc3640(au)[:-1], b"\x00\x10", b"", rfc3640(b"")):
            self.assertEqual(aac.access_unit(p), lib._idmx_aac_access_unit(p), p[:6].hex())


class Adts(unittest.TestCase):
    def test_matches_the_library(self):
        for n, rate, ch in ((276, 16000, 1), (1, 8000, 2), (8184, 48000, 1), (0, 7350, 1)):
            self.assertEqual(aac.adts_header(n, rate, ch), lib._aac_adts_header(n, rate, ch))

    def test_limits(self):
        with self.assertRaises(ValueError):
            aac.adts_header(8185, 16000, 1)               # 8185 + 7 > 0x1FFF
        with self.assertRaises(ValueError):
            aac.adts_header(10, 15999, 1)


class Route(unittest.TestCase):
    def test_pt104_after_meta(self):
        r = aac.AacRoute()
        self.assertIsNone(r.push(rtp_body(112, 1, 0, b"", ext=tlvs(desc43(16000, 1))), {15: 0x24}))
        self.assertEqual(r.meta, (16000, 1))
        self.assertEqual(r.push(rtp_body(104, 2, 5000, rfc3640(b"\x21" * 9)), {15: 0x24}), (b"\x21" * 9, 5000))

    def test_meta_is_not_needed_to_route(self):           # the track decides on/silent (D5'); the route only frames
        r = aac.AacRoute()
        self.assertEqual(r.push(rtp_body(104, 2, 1024, rfc3640(b"\x01")), {}), (b"\x01", 1024))
        self.assertIsNone(r.meta)

    def test_rejects_are_counted(self):
        r = aac.AacRoute()
        r.push(rtp_body(104, 1, 0, b"\xd5" * 160), {})                     # the old fake's G.711-like body
        r.push(rtp_body(104, 2, 0, rfc3640(bytes(8185))), {})               # ADTS frame too large
        r.push(rtp_body(96, 3, 0, rfc3640(b"\x01")), {})                     # not an AAC payload type
        self.assertEqual(r.drops, {"shape": 1, "size": 1})                   # A3 m4: no route count

    def test_video_bodies_are_not_counted(self):          # A3 m4: about 60 video bodies a second must not swell drops
        r = aac.AacRoute()
        for k in range(100):
            self.assertIsNone(r.push(rtp_body(96, k, k * 3600, b"\x40\x01" + bytes(50)), {96: 0x24}))
        self.assertEqual(r.drops, {})

    def test_ext_4000_counts_the_audio_extension_profile(self):   # Task 2 review: ext_4000 and _Rtp.profile
        r = aac.AacRoute()
        r.push(rtp_body(104, 1, 0, rfc3640(b"\x01"), ext=tlvs(desc43(16000, 1)), profile=0x4000), {})
        r.push(rtp_body(104, 2, 1024, rfc3640(b"\x01"), ext=tlvs(desc43(16000, 1))), {})            # 0xBEDE
        r.push(rtp_body(104, 3, 2048, rfc3640(b"\x01")), {})                                        # no extension
        self.assertEqual(r.ext_4000, 1)

    def test_descriptor_routes(self):
        self.assertEqual(aac.aac_pts({}), frozenset({104}))
        self.assertEqual(aac.aac_pts({15: 0x24}), frozenset({104}))
        self.assertEqual(aac.aac_pts({15: 0x24, 97: 0x0F}), frozenset({97}))
        self.assertEqual(aac.aac_pts({104: 0x24}), frozenset())             # 104 assigned to video: no AAC route


class Silent(unittest.TestCase):
    def test_pinned_frame_decodes_as_silence(self):
        ff = fixtures.real_ffmpeg()
        au = aac.SILENT_AU[(16000, 1)]
        adts = (aac.adts_header(len(au), 16000, 1) + au) * 50
        p = subprocess.run([ff, "-v", "error", "-f", "aac", "-i", "pipe:0", "-f", "s16le", "-ac", "1", "-"],
                           input=adts, capture_output=True, timeout=30)
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        self.assertEqual(len(p.stdout), 50 * 1024 * 2)
        self.assertEqual(max(abs(int.from_bytes(p.stdout[i:i + 2], "little", signed=True))
                             for i in range(0, len(p.stdout), 2)), 0)
