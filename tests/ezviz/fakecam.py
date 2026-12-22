"""Loopback fake EZVIZ camera for the W-23 tests (T8): the HCNetSDK port-8000 RSA login, the built-in 10-socket
plan and a paced `$`-framed IDMX/RTP/FU H.265 stream, as seen from pyEzvizApi 2.0.0's client.

Self-contained (stdlib + pycryptodome) so it also runs as `python3.12 -I fakecam.py` with the snap's interpreter.
Library references are pyezvizapi/streaming/local/{session.py, hcnetsdk/...} at 2.0.0:
- frames: 16-byte header, u32 BE total length (header included) + three u32 BE fields
  (hcnetsdk/protocol_types/framing.py L126-155, L286-300; reader hcnetsdk/requests.py L623-648);
- login frame A / B: hcnetsdk/authentication.py L172-189 / L192-256 (prefix L334-339, username requests.py L2343-2347,
  PKCS#1 DER requests.py L706-711), client hcnetsdk/api.py L4425-4493, R2 parse hcnetsdk/discovery.py L423-445;
  NB the login prefix is 20 bytes (8 + IPv4 word + 8), not 16;
- control frames 0x63: framing.py L303-336; plan session.py L397-503; executor session.py L1019-1088 (one response per
  non-media frame), start() L1254-1337 (media socket kept), keepalives L1090-1164 (first after 5 s, then every 5 s);
- media framing: hcnetsdk/requests.py L1689-1725 (`$`, channel, u16 LE total length incl. the 4-byte header).
"""
import argparse
import hashlib
import hmac
import json
import os
import signal
import socket
import struct
import sys
import threading
import time
from pathlib import Path

from Crypto.Cipher import PKCS1_v1_5
from Crypto.PublicKey import RSA
from Crypto.Util.asn1 import DerSequence

LOGIN_FAMILY = 0x5A000000          # hcnetsdk/api.py L502
CONTROL_FAMILY = 0x63000000        # hcnetsdk/constants.py L208 (1660944384)
CMD_MEDIA, CMD_KEEPALIVE = 0x30000, 0x30006
CMD_LOGOUT = 0x10100                             # W-34 D8: the library's LAN logout (sd_session.py)
# W-38 D3: the plan's step names in order (session.py L440-503); a copy of camera.STEP_NAMES (self-contained)
PLAN_STEPS = ("control-0", "control-1", "control-2", "control-3", "control-4", "control-5", "control-111050",
              "play-login", "media", "keyframe")
PREFIX_LEN, USER_LEN = 20, 48      # 8+4+8: authentication.py L334-339, api.py L504-506, wire_crypto.py L157-161
SERIAL = b"TESTCAM-0001"           # made-up; R2 body[4:48] (discovery.py L441)
SSRC = b"\x55\x66\x77\x88"
MAX_RTP_PAYLOAD = 1400
TS_STEP = 3600                     # 90 kHz / 25 fps
MAX_FRAME = 1 << 20


# ---------------------------------------------------------------- the clip
def split_nals(es: bytes) -> list:
    """Annex-B -> NALs (no start codes)."""
    nals, i = [], es.find(b"\x00\x00\x01")
    while i >= 0:
        j = es.find(b"\x00\x00\x01", i + 3)
        nal = es[i + 3:len(es) if j < 0 else j].rstrip(b"\x00")
        if nal:
            nals.append(nal)
        i = j
    return nals


def access_units(nals: list) -> list:
    """NALs -> AUs: a new AU at VPS/SPS/PPS/AUD/prefix-SEI or a first-slice VCL NAL after a VCL NAL."""
    aus, cur, has_vcl = [], [], False
    for nal in nals:
        t = (nal[0] >> 1) & 0x3F
        vcl = t < 32
        first = vcl and len(nal) >= 3 and bool(nal[2] & 0x80)
        if has_vcl and (t in (32, 33, 34, 35, 39) or first):
            aus.append(cur)
            cur, has_vcl = [], False
        cur.append(nal)
        has_vcl = has_vcl or vcl
    if cur:
        aus.append(cur)
    return aus


def rtp_payloads(nal: bytes, max_payload: int = MAX_RTP_PAYLOAD) -> list:
    """One payload if the NAL fits, else RFC 7798 FUs (type 49) of at most `max_payload` bytes each."""
    if len(nal) <= max_payload:
        return [nal]
    ind = bytes([(nal[0] & 0x81) | (49 << 1), nal[1]])
    t, rest, size = (nal[0] >> 1) & 0x3F, nal[2:], max_payload - 3
    chunks = [rest[k:k + size] for k in range(0, len(rest), size)]
    return [ind + bytes([t | (0x80 if n == 0 else 0) | (0x40 if n == len(chunks) - 1 else 0)]) + c
            for n, c in enumerate(chunks)]


def _nal(t: int, size: int) -> bytes:
    """W-38 --gop-s: a plausible HEVC NAL of `size` bytes, shaped like fixtures.hevc_nal (layer 0, tid 1, first slice)."""
    return bytes([t << 1, 1, 0x80]) + b"\x5a" * (size - 3)


def gop(first_type: int, n: int) -> list:
    """W-38 --gop-s: one GOP of n access units, [VPS, SPS, PPS, keyframe of 7000 bytes] then n - 1 of [TRAIL(600)]."""
    return [[_nal(32, 24), _nal(33, 40), _nal(34, 12), _nal(first_type, 7000)]] + [[_nal(1, 600)]] * (n - 1)


SKIP_WHERE = ("first-cont", "mid", "last", "single")      # W-38 --skip-pkt


def skip_index(where: str, pkts: list, nal: bytes):
    """W-38 --skip-pkt: the index of the packet left out if this NAL is of the kind `where` counts, else None."""
    if where == "single":
        return 0 if len(pkts) == 1 and (nal[0] >> 1) & 0x3F < 32 else None
    if len(pkts) < 2:
        return None
    return {"first-cont": 1, "mid": len(pkts) // 2, "last": len(pkts) - 1}[where]


def descriptor_ext(stream_type: int, pt: int = 96) -> bytes:
    """An RTP header extension carrying one 0x45 stream descriptor (stream type, payload type), as
    pyezvizapi/streaming/media/rtp.py idmx_rtp_stream_descriptors reads it; padded to whole 32-bit words."""
    tlv = bytes([0x45, 2, stream_type & 0xFF, pt & 0x7F])
    tlv += b"\x00" * (-len(tlv) % 4)
    return b"\xbe\xde" + (len(tlv) // 4).to_bytes(2, "big") + tlv


# --real-shape (GA A1 diagnosis): the real camera's stream as the counters-only diagnostic saw it. Before each keyframe
# two PT-112 packets with an empty payload: TLVs 0x40, 0x45, 0x41 (body 64 bytes; the 0x45 announces hevc, stream type
# 0x24, on PT 15, which never carries a packet) and TLVs 0x42, 0x43 (body 44 bytes); the video as plain RFC 7798 HEVC on
# PT 96 (VPS, SPS, PPS, SEI, then FU bodies of 1152 bytes); one audio-like PT 104 packet per picture.
REAL_FU_PAYLOAD = 1152 - 4 - 12           # body = 4-byte prefix + 12-byte RTP header + payload
REAL_DESC_A = bytes([0x40, 18]) + bytes(18) + bytes([0x45, 2, 0x24, 15]) + bytes([0x41, 18]) + bytes(18)
REAL_DESC_B = bytes([0x42, 14]) + bytes(14) + bytes([0x43, 6]) + bytes(6)
REAL_TS112_BASE = 0x40000000              # PT 112 and PT 104 timestamps are not the video's (GA run 2)
AUDIO_TS_BASE = 0x2C5A71E0                # W-25 D12: the audio's own RTP epoch (--audio-shared: the video's)
AAC_SAMPLES, AAC_RATE = 1024, 16000       # one AU per 1024 samples at 16 kHz: 64 ms


def desc43(rate: int, channels: int, length: int = 10) -> bytes:
    """One 0x43 audio descriptor TLV, the layout the library reads (rtp.py idmx_aac_descriptor: bytes 2..5 of the value)."""
    value = bytearray(length)
    value[2] = channels - 1
    value[3] = (rate >> 14) & 0xFF
    value[4] = (rate >> 6) & 0xFF
    value[5] = (rate & 0x3F) << 2
    return bytes([0x43, length]) + bytes(value)


def adts_aus(data: bytes) -> list:
    """The raw access units of an ADTS stream (7-byte header, 9 with a CRC)."""
    aus, o = [], 0
    while o + 7 <= len(data):
        n = ((data[o + 3] & 0x03) << 11) | (data[o + 4] << 3) | (data[o + 5] >> 5)
        hdr = 7 if data[o + 1] & 1 else 9
        if n < hdr or o + n > len(data):
            break
        aus.append(data[o + hdr:o + n])
        o += n
    return aus


def rfc3640_body(au: bytes, bad: bool = False) -> bytes:
    """RFC 3640 AAC-hbr: AU-headers-length 16 bits, one AU header (size << 3), the AU; `bad` claims 32 bits of headers."""
    return (b"\x00\x20" if bad else b"\x00\x10") + (len(au) << 3).to_bytes(2, "big") + au


def tlv_ext(tlvs: bytes) -> bytes:
    tlvs += b"\x00" * (-len(tlvs) % 4)
    return b"\xbe\xde" + (len(tlvs) // 4).to_bytes(2, "big") + tlvs


def media_frame(seq: int, ts: int, marker: bool, payload: bytes, ext: bytes = b"", pt: int = 96) -> bytes:
    rtp = bytes([0x90 if ext else 0x80, (0x80 if marker else 0) | pt]) + (seq & 0xFFFF).to_bytes(2, "big") \
        + (ts & 0xFFFFFFFF).to_bytes(4, "big") + SSRC + ext + payload
    idmx = len(rtp).to_bytes(4, "little") + rtp
    return b"$\x00" + (4 + len(idmx)).to_bytes(2, "little") + idmx


# ---------------------------------------------------------------- wire helpers
def frame(body: bytes = b"", field_4: int = 0, field_8: int = 0, field_12: int = 0) -> bytes:
    return b"".join(v.to_bytes(4, "big") for v in (16 + len(body), field_4, field_8, field_12)) + body


def recv_exact(sock, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError
        buf += chunk
    return bytes(buf)


def read_frame(sock):
    hdr = recv_exact(sock, 16)
    total = int.from_bytes(hdr[:4], "big")
    if not 16 <= total <= MAX_FRAME:
        raise EOFError
    fields = [int.from_bytes(hdr[k:k + 4], "big") for k in (4, 8, 12)]
    return fields, recv_exact(sock, total - 16)


def md5_hmac(key: bytes, msg: bytes) -> bytes:
    return hmac.new(key, msg, hashlib.md5).digest()


def attempt_on_disk(path) -> bool:
    try:
        data = Path(path).read_bytes()
    except OSError:
        return False
    for line in data.split(b"\n")[:-1]:            # only newline-terminated lines are complete
        try:
            if json.loads(line).get("ev") == "attempt":
                return True
        except (ValueError, AttributeError):
            pass
    return False


# ---------------------------------------------------------------- the server
class Server:
    def __init__(self, code: str, es, *, port: int = 0, stats_path=None, reject: bool = False,
                 silent_before_challenge: bool = False, silent_after_login: bool = False, close_after_s=None,
                 stall_after_s=None, rst_after_s=None, no_media: bool = False, ledger_at_accept=None, fps: float = 25.0,
                 desc_stream_type=None, real_shape: bool = False, no_video_after_s=None, audio=None,
                 audio_shared: bool = False, audio_gaps=(), no_desc43: bool = False, desc43_change_at=None,
                 bad_aac_every: int = 0, desc43_sessions=(), logout_mode: str = "ack", slow_steps_s: float = 0.0,
                 audio_steps: str = "1024", audio_first_late: float = 0.0, holds=(), video_gap=None,
                 reset_step=None, gop_s=None, cra: bool = False, skip_pkt=None):
        self.code = code.encode()
        self.aus = access_units(split_nals(Path(es).read_bytes()))
        if not self.aus:
            raise ValueError("no NAL units in the clip")
        self.aus_later = self.aus                     # W-38: the AUs after the first len(self.aus), repeating
        if gop_s is not None:                         # W-38 --gop-s: synthetic GOPs replace the clip
            n = round(gop_s * fps)
            if n < 1:
                raise ValueError(gop_s)
            self.aus = gop(19, n)
            self.aus_later = gop(21, n) if cra else self.aus
        self.skip_pkt = skip_pkt                      # W-38: (where, every) or None
        self.stats_path = Path(stats_path) if stats_path else None
        self.reject, self.no_media = reject, no_media
        self.silent_before_challenge, self.silent_after_login = silent_before_challenge, silent_after_login
        self.close_after_s, self.stall_after_s = close_after_s, stall_after_s
        self.rst_after_s = rst_after_s
        self.video_gap = tuple(video_gap) if video_gap else None     # W-37: (at, len) on media session 1
        if reset_step is not None and reset_step not in PLAN_STEPS:
            raise ValueError(reset_step)
        self.reset_step = reset_step                  # W-38 D3: RST that step's socket after its first frame
        self.ledger_at_accept, self.fps = ledger_at_accept, fps
        self.desc_stream_type = desc_stream_type      # None: no 0x45 descriptors (the legacy PT 96 route)
        self.real_shape = real_shape
        self._t0 = time.monotonic()                   # re-set when the media session starts (_send_media_av)
        self.no_video_after_s = no_video_after_s      # W-27: from here on only the audio-like PT-104 frame is sent
        # W-25 D12: with `audio` (an ADTS file) the PT-104 body is RFC 3640 AAC, looped, on its own 64 ms schedule
        self.audio_aus = adts_aus(Path(audio).read_bytes()) if audio else []
        if audio and not self.audio_aus:
            raise ValueError("no AAC frames in the audio file")
        self.audio_shared, self.audio_gaps = audio_shared, [tuple(g) for g in audio_gaps]
        self.no_desc43, self.desc43_change_at, self.bad_aac_every = no_desc43, desc43_change_at, bad_aac_every
        self.desc43_sessions = list(desc43_sessions)  # W-25 Task 11: media session n sends the 0x43 iff entry n is 1
        self.logout_mode = logout_mode                # W-34 D8/D11: ack (field_8 1), nak (field_8 0), silent, close
        self.slow_steps_s = slow_steps_s              # W-34 D14: a pause before each bare control reply
        if audio_steps not in AUDIO_STEPS:
            raise ValueError(audio_steps)
        self.audio_steps = audio_steps                # W-25 rev 9 (spec S2): the audio RTP step shape
        self.audio_first_late = audio_first_late      # the audio due before t0 + this is held until then, in order
        self.holds = [tuple(h) for h in holds]        # (at, len): every event due in [at, at + len) is sent at at + len
        self._stats = {"connects": 0, "logins_ok": 0, "logins_rejected": 0, "keepalives": 0, "media_sessions": 0,
                       "attempt_on_disk_at_accept": [], "no_video_at": None, "logouts": 0}
        if self.audio_aus:                            # only then, so the reject test's exact key list stays
            self._stats.update(audio_bodies=0, audio_after_no_video=0)
        if gop_s is not None:                         # W-38: likewise
            self._stats.update(aus_sent=0)
        if skip_pkt is not None:
            self._stats.update(pkts_skipped=0)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._sessions = set()
        self._steps = {}                              # W-38 D3: session id -> control connections seen (no logout)
        self._socks, self._threads = set(), []
        self._lsock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._lsock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._lsock.bind(("127.0.0.1", port))
        self._lsock.listen(32)
        self._lsock.settimeout(0.1)
        self.port = self._lsock.getsockname()[1]
        self._write_stats()
        self._spawn(self._accept_loop)

    @property
    def stats(self) -> dict:
        with self._lock:
            return json.loads(json.dumps(self._stats))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self) -> None:
        self._stop.set()
        with self._lock:
            socks = list(self._socks)
        for s in socks:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        for t in list(self._threads):
            if t is not threading.current_thread():
                t.join(timeout=5)
        try:
            self._lsock.close()
        except OSError:
            pass

    # -- bookkeeping
    def _spawn(self, fn, *args) -> None:
        t = threading.Thread(target=fn, args=args, daemon=True)
        with self._lock:
            if self._stop.is_set():
                return
            self._threads = [x for x in self._threads if x.is_alive()] + [t]
        t.start()

    def _event(self, key: str, attempt=None) -> None:
        with self._lock:
            self._stats[key] += 1
            if attempt is not None:
                self._stats["attempt_on_disk_at_accept"].append(attempt)
            self._write_stats_locked()

    def _write_stats(self) -> None:
        with self._lock:
            self._write_stats_locked()

    def _write_stats_locked(self) -> None:
        if self.stats_path is None:
            return
        tmp = self.stats_path.with_name(self.stats_path.name + ".tmp")
        tmp.write_text(json.dumps(self._stats))
        os.replace(tmp, self.stats_path)

    # -- connections
    def _accept_loop(self) -> None:
        while not self._stop.is_set():
            try:
                sock, _ = self._lsock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            # C2: look at the ledger right after accept() returns, before the connection thread exists or a byte is
            # read, so an attempt written after the client connected cannot count as present at accept
            seen = attempt_on_disk(self.ledger_at_accept) if self.ledger_at_accept else None
            sock.settimeout(None)
            with self._lock:
                self._socks.add(sock)
            self._spawn(self._conn, sock, seen)

    def _conn(self, sock, seen) -> None:
        try:
            self._event("connects", attempt=seen)
            fields, body = read_frame(sock)
            if fields[0] == LOGIN_FAMILY:
                self._login(sock, body)
            elif fields[0] == CONTROL_FAMILY:
                self._control(sock, fields, body)
        except (EOFError, OSError, ValueError):
            pass
        finally:
            with self._lock:
                self._socks.discard(sock)
            try:
                sock.close()
            except OSError:
                pass

    def _hold(self, sock) -> None:
        """Say nothing; keep the connection until the client or close() ends it."""
        while not self._stop.is_set() and sock.recv(4096):
            pass

    def _login(self, sock, body_a: bytes) -> None:
        user = body_a[PREFIX_LEN:PREFIX_LEN + USER_LEN].rstrip(b"\x00")
        n_e = DerSequence().decode(body_a[PREFIX_LEN + USER_LEN:])    # PKCS#1 RSAPublicKey (requests.py L706-711)
        pub = RSA.construct((int(n_e[0]), int(n_e[1])))
        if self.silent_before_challenge:
            return self._hold(sock)
        challenge = os.urandom(32)
        while challenge[-1] == 0:                    # the client strips trailing NULs (authentication.py L222)
            challenge = os.urandom(32)
        seed = os.urandom(64)
        sock.sendall(frame(PKCS1_v1_5.new(pub).encrypt(challenge) + seed))
        _, body_b = read_frame(sock)
        digest = hashlib.sha256(user + seed + self.code).hexdigest().encode()
        p = PREFIX_LEN                               # B = prefix + user HMAC (NUL-padded to 32) + 16-byte code proof
        ok = (len(body_b) >= p + 48
              and hmac.compare_digest(body_b[p:p + 16], md5_hmac(challenge, user))
              and hmac.compare_digest(body_b[p + 32:p + 48], md5_hmac(challenge, digest)[:16]))
        if ok and not self.reject:
            sid = b"\x00\x00\x00\x00"
            while sid == b"\x00\x00\x00\x00":
                sid = os.urandom(4)
            with self._lock:
                self._sessions.add(sid)
            self._event("logins_ok")                 # counted before R2 leaves, so a caller sees it on return
            auth_seed = int.from_bytes(os.urandom(4), "big")
        else:
            sid, auth_seed = b"\x00\x00\x00\x00", 0
            self._event("logins_rejected")
        sock.sendall(frame(sid + SERIAL.ljust(44, b"\x00"), field_4=auth_seed))

    def _reset_here(self, sid: bytes) -> bool:
        """W-38 D3: count a session's control connection (its first frame); True if it is the --reset-step one."""
        with self._lock:
            n = self._steps[sid] = self._steps.get(sid, 0) + 1
        return self.reset_step is not None and n <= len(PLAN_STEPS) and PLAN_STEPS[n - 1] == self.reset_step

    def _control(self, sock, fields, body) -> None:
        first = True
        while True:
            with self._lock:
                known = body[4:8] in self._sessions
            if fields[0] != CONTROL_FAMILY or not known:
                return
            if fields[2] == CMD_LOGOUT:              # W-34 D8: counted on arrival, whatever the reply
                self._event("logouts")
                if self.logout_mode == "silent":
                    return self._hold(sock)
                if self.logout_mode == "close":
                    return None
                if self.logout_mode == "ack":
                    with self._lock:
                        self._sessions.discard(body[4:8])   # the camera forgets the session
                sock.sendall(frame(field_8=1 if self.logout_mode == "ack" else 0))
                return None
            if first:                                # a logout is not counted (above)
                first = False
                if self._reset_here(body[4:8]):      # unanswered; _conn's close() then sends the RST
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                    return None
            if self.silent_after_login:
                return self._hold(sock)
            if fields[2] == CMD_MEDIA:
                return self._media(sock)
            if self.slow_steps_s:
                self._stop.wait(self.slow_steps_s)   # W-34 D14: a slow-but-alive camera
            sock.sendall(frame())                    # a bare 16-byte header
            fields, body = read_frame(sock)

    def _media(self, sock) -> None:
        self._event("media_sessions")
        with self._lock:
            n = self._stats["media_sessions"]
        if not self.no_media:
            self._spawn(self._send_media, sock, n)
        while not self._stop.is_set():
            fields, _ = read_frame(sock)
            if fields[2] == CMD_KEEPALIVE:
                self._event("keepalives")

    def _send_media(self, sock, n: int = 1) -> None:
        if self.audio_aus and self.real_shape:
            return self._send_media_av(sock, n)
        t0, seq, k = time.monotonic(), 0, 0
        counted = 0                                   # W-38 --skip-pkt: NALs of the counted kind in this session
        try:
            while not self._stop.is_set():
                elapsed = time.monotonic() - t0
                if self.close_after_s is not None and elapsed >= self.close_after_s:
                    sock.shutdown(socket.SHUT_RDWR)
                    return
                if self.stall_after_s is not None and elapsed >= self.stall_after_s:
                    return                           # silent, socket left open
                if self.rst_after_s is not None and elapsed >= self.rst_after_s:      # W-37: an RST, not a FIN
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                    sock.shutdown(socket.SHUT_RD)    # wakes _media's read; _conn's close() then sends the RST
                    return
                g = self.video_gap
                if g is not None and n == 1 and g[0] <= elapsed < g[0] + g[1]:     # W-37: a gap, then video again
                    sock.sendall(media_frame(k, k * 320, True, b"\xd5" * 160, pt=104))   # audio-like only
                    k += 1
                    self._stop.wait(max(0.0, t0 + k / self.fps - time.monotonic()))
                    continue
                if self.no_video_after_s is not None and elapsed >= self.no_video_after_s:
                    with self._lock:
                        first = self._stats["no_video_at"] is None
                        if first:
                            self._stats["no_video_at"] = time.time()
                            self._write_stats_locked()
                    sock.sendall(media_frame(k, k * 320, True, b"\xd5" * 160, pt=104))   # audio-like only
                    k += 1
                    self._stop.wait(max(0.0, t0 + k / self.fps - time.monotonic()))
                    continue
                if self.real_shape:
                    out, seq = self._real_shape_picture(k, seq)
                    sock.sendall(out)
                    k += 1
                    self._stop.wait(max(0.0, t0 + k / self.fps - time.monotonic()))
                    continue
                au = self.aus[k] if k < len(self.aus) else \
                    self.aus_later[(k - len(self.aus)) % len(self.aus_later)]
                pkts, skipped = [], 0                 # (seq, payload); a skipped payload's seq stays used (W-38)
                for nal in au:
                    payloads = rtp_payloads(nal)
                    i = skip_index(self.skip_pkt[0], payloads, nal) if self.skip_pkt else None
                    if i is not None:
                        counted += 1
                        if counted % self.skip_pkt[1] != 0:
                            i = None
                    pkts += [(seq + len(pkts) + skipped + m, p) for m, p in enumerate(payloads)]
                    if i is not None:
                        del pkts[len(pkts) - len(payloads) + i]
                        skipped += 1
                ext = descriptor_ext(self.desc_stream_type) if self.desc_stream_type is not None else b""
                out = b"".join(media_frame(q, k * TS_STEP, n == len(pkts) - 1, p, ext if n == 0 else b"")
                               for n, (q, p) in enumerate(pkts))
                sock.sendall(out)
                seq, k = seq + len(pkts) + skipped, k + 1
                if skipped:
                    with self._lock:
                        self._stats["pkts_skipped"] += skipped
                        self._write_stats_locked()
                if "aus_sent" in self._stats:
                    self._event("aus_sent")
                self._stop.wait(max(0.0, t0 + k / self.fps - time.monotonic()))
        except OSError:
            pass

    def _send_media_av(self, sock, n: int = 1) -> None:
        """--real-shape with --audio: the picture schedule (k / fps) and the audio schedule (j * 1024 / 16000), one
        clock, the earlier event first. After no_video_after_s only the audio events are sent. `n` is the media
        session's number (from 1): with desc43_sessions, its entry (the last one past the list) says if the 0x43 is sent."""
        send43 = not self.desc43_sessions or bool(self.desc43_sessions[min(n, len(self.desc43_sessions)) - 1])
        t0, seq, k, j, sent = time.monotonic(), 0, 0, 0, 0
        self._t0, gone = t0, False
        try:
            while not self._stop.is_set():
                now = time.monotonic()
                elapsed = now - t0
                if self.close_after_s is not None and elapsed >= self.close_after_s:
                    sock.shutdown(socket.SHUT_RDWR)
                    return
                if self.stall_after_s is not None and elapsed >= self.stall_after_s:
                    return
                if not gone and self.no_video_after_s is not None and elapsed >= self.no_video_after_s:
                    gone = True
                    with self._lock:
                        self._stats["no_video_at"] = time.time()
                        self._write_stats_locked()
                t_pic = float("inf") if gone else t0 + k / self.fps
                t_aud = max(t0 + j * AAC_SAMPLES / AAC_RATE, t0 + self.audio_first_late)
                due = min(t_pic, t_aud)
                for a, n in self.holds:                                   # a TCP hold: nothing goes out, then all
                    if a <= due - t0 < a + n:
                        due = t0 + a + n
                self._stop.wait(max(0.0, due - time.monotonic()))
                if t_pic <= t_aud:
                    out, seq = self._real_shape_picture(k, seq, audio=True, send43=send43)
                    sock.sendall(out)
                    k += 1
                    continue
                at = j * AAC_SAMPLES / AAC_RATE
                if not any(a <= at < a + n for a, n in self.audio_gaps):
                    sent += 1
                    body = rfc3640_body(self.audio_aus[j % len(self.audio_aus)],
                                        bad=bool(self.bad_aac_every) and sent % self.bad_aac_every == 0)
                    ts = ((0 if self.audio_shared else AUDIO_TS_BASE) + AUDIO_STEPS[self.audio_steps](j)) % 2**32
                    sock.sendall(media_frame(j, ts, True, body, pt=104))
                    with self._lock:
                        self._stats["audio_bodies"] += 1
                        if gone:
                            self._stats["audio_after_no_video"] += 1
                        self._write_stats_locked()
                j += 1
        except OSError:
            pass

    def _real_shape_picture(self, k: int, seq: int, audio: bool = False, send43: bool = True):
        au = self.aus[k % len(self.aus)]
        out = b""
        if any((n[0] >> 1) & 0x3F == 32 for n in au):                    # a keyframe: the two PT-112 descriptor packets
            ts112 = REAL_TS112_BASE + k * TS_STEP                         # its own timestamp base, as on the camera
            out += media_frame(2 * k, ts112, False, b"", tlv_ext(REAL_DESC_A), pt=112)
            desc_b = REAL_DESC_B
            if audio:                                                     # R1: only with --audio the 0x43 is the 10-byte one
                desc_b = bytes([0x42, 14]) + bytes(14)
                if not self.no_desc43 and send43:
                    late = self.desc43_change_at is not None and \
                        time.monotonic() - self._t0 >= self.desc43_change_at
                    desc_b += desc43(8000 if late else AAC_RATE, 1)
            out += media_frame(2 * k + 1, ts112, False, b"", tlv_ext(desc_b), pt=112)
        pkts = [p for nal in au for p in rtp_payloads(nal, REAL_FU_PAYLOAD)]
        out += b"".join(media_frame(seq + n, k * TS_STEP, n == len(pkts) - 1, p) for n, p in enumerate(pkts))
        if not audio:
            out += media_frame(k, k * 320, True, b"\xd5" * 160, pt=104)    # audio-like, 8 kHz clock
        return out, seq + len(pkts)


AUDIO_STEPS = {                                    # W-25 rev 9: frame j's offset in samples from the audio epoch
    "1024": lambda j: j * AAC_SAMPLES,                 # cam1 (GB)
    "tick10": lambda j: 160 * ((64 * j) // 10),        # cam2: findings GB2 a stand-in, UNVERIFIED until the repeat
}


def hold(v: str) -> tuple:
    """--hold AT:LEN."""
    a, n = (float(x) for x in v.split(":"))
    return a, n


def desc43_sessions(v: str) -> list:
    """--desc43-sessions 1,0,1,1: one 0 or 1 per media session."""
    out = [int(x) for x in v.split(",")]
    if not out or any(x not in (0, 1) for x in out):
        raise ValueError(v)
    return out


def skip_pkt(v: str) -> tuple:
    """--skip-pkt WHERE:N."""
    where, _, n = v.partition(":")
    if where not in SKIP_WHERE or not n.isdigit() or int(n) < 1:
        raise ValueError(v)
    return where, int(n)


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--code", required=True)
    ap.add_argument("--stats")
    ap.add_argument("--es", required=True)
    ap.add_argument("--reject", action="store_true")
    ap.add_argument("--silent-before-challenge", action="store_true")
    ap.add_argument("--silent-after-login", action="store_true")
    ap.add_argument("--close-after-s", type=float)
    ap.add_argument("--stall-after-s", type=float)
    ap.add_argument("--video-gap", type=hold, metavar="AT:LEN", help="W-37: on media session 1, from AT s for LEN s only the PT-104 frame (audio off)")
    ap.add_argument("--rst-after-s", type=float, help="W-37: reset the media socket (SO_LINGER 0) after S s")
    ap.add_argument("--no-media", action="store_true")
    ap.add_argument("--port-file")
    ap.add_argument("--ledger-at-accept")
    ap.add_argument("--real-shape", action="store_true",
                    help="the real camera's shape: hevc announced on PT 15 by PT-112 packets, video on PT 96, audio PT 104")
    ap.add_argument("--no-video-after-s", type=float,
                    help="from N s after the media session starts, send only the audio-like PT-104 frame")
    ap.add_argument("--desc-stream-type", type=lambda v: int(v, 0),
                    help="send a 0x45 descriptor (this stream type, PT 96) on each picture's first packet")
    ap.add_argument("--audio", help="an ADTS file (16 kHz mono AAC-LC): with --real-shape the PT-104 body is RFC 3640 AAC")
    ap.add_argument("--audio-shared", action="store_true", help="the audio RTP timestamps share the video's epoch")
    ap.add_argument("--audio-gap", action="append", default=[], metavar="AT:LEN",
                    help="no PT-104 body from AT s for LEN s (repeatable)")
    ap.add_argument("--no-desc43", action="store_true", help="with --audio: no 0x43 descriptor at all")
    ap.add_argument("--desc43-change-at", type=float, help="from S s the 0x43 names 8000/1")
    ap.add_argument("--bad-aac-every", type=int, default=0, help="every Nth PT-104 body has AU-headers-length 32")
    ap.add_argument("--desc43-sessions", type=desc43_sessions, default=[], metavar="1,0,1",
                    help="with --audio: per media session, send the 0x43 (1) or not (0); past the list, its last value")
    ap.add_argument("--audio-steps", choices=sorted(AUDIO_STEPS), default="1024",
                    help="W-25 rev 9: the audio RTP step shape (tick10: cam2's 10-ms stamping tick)")
    ap.add_argument("--audio-first-late", type=float, default=0.0, metavar="S",
                    help="hold the audio due before S s after the media start, then send it in order")
    ap.add_argument("--hold", type=hold, action="append", default=[], metavar="AT:LEN",
                    help="send nothing (pictures or audio) from AT s for LEN s, then everything due, in order (repeatable)")
    ap.add_argument("--click-at", type=float,
                    help="informational: the test generated clip and tone with a click at S s (fixtures.make_av_click)")
    lo = ap.add_mutually_exclusive_group()           # W-34 D8/D11: the reply to a logout frame
    lo.add_argument("--logout-nak", dest="logout_mode", action="store_const", const="nak")
    lo.add_argument("--logout-silent", dest="logout_mode", action="store_const", const="silent")
    lo.add_argument("--logout-close", dest="logout_mode", action="store_const", const="close")
    ap.set_defaults(logout_mode="ack")
    ap.add_argument("--slow-steps-s", type=float, default=0.0, help="W-34 D14: a pause before each bare control reply")
    ap.add_argument("--reset-step", choices=PLAN_STEPS, metavar="NAME",
                    help="W-38 D3: reset that plan step's socket (SO_LINGER 0) after its first frame, unanswered")
    ap.add_argument("--gop-s", type=float, metavar="S",
                    help="W-38: synthetic GOPs of S s ([VPS, SPS, PPS, IDR 7000 B], then TRAIL 600 B) instead of the clip")
    ap.add_argument("--cra", action="store_true", help="W-38: with --gop-s, every GOP after the first starts with a CRA")
    ap.add_argument("--skip-pkt", type=skip_pkt, metavar="WHERE:N",
                    help="W-38: leave out one packet of every Nth NAL of a kind (first-cont, mid, last, single); "
                         "its sequence number stays used")
    a = ap.parse_args(argv)
    if a.audio and not a.real_shape:                 # m7: the AAC body exists only in the real shape; say so, exit 2
        ap.error("--audio needs --real-shape")
    if a.gop_s is not None and a.real_shape:         # W-38: the synthetic GOPs are the non-real-shape path only
        ap.error("--gop-s does not go with --real-shape")
    if a.cra and a.gop_s is None:                    # W-38: the CRA is a synthetic-GOP feature
        ap.error("--cra needs --gop-s")
    if a.skip_pkt is not None and a.real_shape:      # W-38: the packet skipper counts the synthetic path's NALs only
        ap.error("--skip-pkt cannot be used with --real-shape")
    if a.skip_pkt is not None and a.skip_pkt[1] < 2:  # W-38: N=1 would skip the first counted NAL; no session would publish
        ap.error("--skip-pkt WHERE:N needs N >= 2")
    return a


def main(argv=None) -> int:
    a = parse_args(argv)
    gaps = [tuple(float(x) for x in g.split(":")) for g in a.audio_gap]
    done = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: done.set())
    srv = Server(a.code, a.es, port=a.port, stats_path=a.stats, reject=a.reject,
                 silent_before_challenge=a.silent_before_challenge, silent_after_login=a.silent_after_login,
                 close_after_s=a.close_after_s, stall_after_s=a.stall_after_s, rst_after_s=a.rst_after_s, no_media=a.no_media,
                 ledger_at_accept=a.ledger_at_accept, desc_stream_type=a.desc_stream_type, real_shape=a.real_shape,
                 no_video_after_s=a.no_video_after_s, audio=a.audio, audio_shared=a.audio_shared, audio_gaps=gaps,
                 no_desc43=a.no_desc43, desc43_change_at=a.desc43_change_at, bad_aac_every=a.bad_aac_every,
                 desc43_sessions=a.desc43_sessions, logout_mode=a.logout_mode, slow_steps_s=a.slow_steps_s,
                 audio_steps=a.audio_steps, audio_first_late=a.audio_first_late, holds=a.hold, video_gap=a.video_gap,
                 reset_step=a.reset_step, gop_s=a.gop_s, cra=a.cra, skip_pkt=a.skip_pkt)
    if a.port_file:
        tmp = Path(a.port_file + ".tmp")
        tmp.write_text(f"{srv.port}\n")
        os.replace(tmp, a.port_file)
    while not done.wait(0.5):
        pass
    srv.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
