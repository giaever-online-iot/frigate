"""The library boundary (W-23 T9, plan P1/P2/P3/P5, N8). The only module that imports pyEzvizApi.

Library references are pyezvizapi/streaming/local/... at 2.0.0:
- P1 entry: session.py L1728-1753 (open_hcnetsdk_command_port_generated_multi_socket_stream);
- P2 factory order: generated start() L1525-1578 (login socket via _login_client L1503-1514, closed by `with`
  at L1543-1552, then the plan's sockets via _new_client L1005-1017 from multi-socket start() L1254-1337);
  the keepalive thread starts only after the plan has run (_start_keepalives L1090-1164, called at L1317);
- P3 sites: login failure hcnetsdk/discovery.py L432-436; _recv_exact timeout/close hcnetsdk/requests.py
  L2350-2366; step wrapping session.py L1046-1082; media read wrapping session.py L1435-1444;
- P5: built-in plan session.py L397-503; frames rendered up front session.py L282-319 / L375-394.
"""
import dataclasses
import errno
import logging
import re
import socket
import struct
import time
from typing import Callable, Iterator

from pyezvizapi.exceptions import (DeviceException, EzvizLocalSdkDeadlineExpired, EzvizLocalSdkStreamClosed,
                                   PyEzvizError)
from pyezvizapi.streaming.local.hcnetsdk.api import HcNetSdkCommandPortClient
from pyezvizapi.streaming.local.hcnetsdk.protocol_types.endpoints import HcNetSdkLanEndpoint
from pyezvizapi.streaming.local.hcnetsdk.protocol_types.framing import HcNetSdkCommandPortControlTemplate
from pyezvizapi.streaming.local.session import (
    hcnetsdk_command_port_native_lan_live_view_plan,
    open_hcnetsdk_command_port_generated_multi_socket_stream,
)

from . import signals
from . import timeline as _timeline
from .camfile import Camera

LOGIN_FAILED = "HCNetSDK command-port login failed"     # hcnetsdk/discovery.py L436
KEEPALIVE_CMD = 0x30006
LOGOUT_CMD = 0x10100                                      # W-34 D8: sd_session.py LanSdSession.logout
_BASE_DELTAS = (10, 16, 22, 28, 34, 40)                   # session.py L493
# W-38 D4 (§5.2): Linux struct tcp_info (include/uapi/linux/tcp.h): (key, byte offset, struct format)
TCP_FIELDS = (("ts", 0, "B"), ("lr", 52, "I"), ("rtt", 68, "I"), ("rtx", 100, "I"), ("si", 140, "I"),
              ("ooo", 224, "I"))
_TCP_INFO_MIN = 228                                       # through tcpi_rcv_ooopack (Linux 5.4 and later)
_U32_MAX = 2 ** 32 - 1
MEDIA_CALL, LAZY_CALL = 10, 12                            # §5.2: the plan's step 'media'; the one lazy reconnect


def tcp_counters(sock):
    """W-38 D4 (§5.2): six integers from the socket's TCP_INFO (rtt in ms), each clamped to 0..2^32-1; None for a
    closed socket object, a failed option or a short buffer. Reads no address or port. Never raises."""
    try:
        if sock.fileno() == -1:
            return None
        buf = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, 256)
        if len(buf) < _TCP_INFO_MIN:
            return None
        out = {}
        for key, off, fmt in TCP_FIELDS:
            v = struct.unpack_from("<" + fmt, buf, off)[0]
            if key == "rtt":
                v //= 1000                                 # µs to ms
            out[key] = min(max(int(v), 0), _U32_MAX)
        return out
    except Exception:                                      # noqa: BLE001 - the record goes on without net
        return None


def silence_library_logging() -> None:
    """N8: nothing the library logs reaches stderr (or the journal). Idempotent."""
    lg = logging.getLogger("pyezvizapi")
    if not any(isinstance(h, logging.NullHandler) for h in lg.handlers):
        lg.addHandler(logging.NullHandler())
    lg.propagate = False


def build_plan(form: str, count: int):
    """P5: the built-in plan with the media step's keepalive list replaced by `count` 0x30006 templates."""
    if form not in ("extend", "repeat"):
        raise ValueError("keepalive form must be 'extend' or 'repeat'")
    if not isinstance(count, int) or count < len(_BASE_DELTAS):
        raise ValueError("keepalive count must be >= 6")
    if form == "extend":
        deltas = [10 + 6 * i for i in range(count)]
    else:
        deltas = list(_BASE_DELTAS) + [40] * (count - len(_BASE_DELTAS))
    kas = tuple(HcNetSdkCommandPortControlTemplate(command_id=KEEPALIVE_CMD, addend_delta=d) for d in deltas)
    base = hcnetsdk_command_port_native_lan_live_view_plan()
    steps = tuple(dataclasses.replace(s, keepalive_templates=kas) if s.media_socket else s for s in base.steps)
    return dataclasses.replace(base, steps=steps)


def render_seconds(plan) -> float:
    """Wall time of the render the library does in start() after login (every frame, keepalives included)."""
    t0 = time.perf_counter()
    plan.to_socket_plan(session_id=b"\x12\x34\x56\x78", auth_seed=0x5A5A5A5A, key=bytes(range(32)),
                        local_ip="127.0.0.1")
    return time.perf_counter() - t0


class _HookFailed(BaseException):
    """Carries an on_login_ok exception through the library unwrapped.

    The library's step code wraps any OSError/PyEzvizError from a connect as PyEzvizError("... send failed ...")
    (session.py L1046-1052), which classify() would read as session_end. A BaseException subclass passes
    through its `except (OSError, PyEzvizError)` clauses; __enter__ unwraps it.
    """

    def __init__(self, err: Exception):
        super().__init__()
        self.err = err


def logout_class(exc: BaseException) -> str:
    """W-34 D11, review S2: a deadline is also a PyEzvizError and a timeout also an OSError, so tmo is tested first."""
    if isinstance(exc, (EzvizLocalSdkDeadlineExpired, TimeoutError)):
        return "tmo"
    return "err"


class CameraSession:
    """One login and one plan run against one camera. Not reusable."""

    def __init__(self, cam: Camera, *, plan, timeout: float, on_login_ok: Callable[[], None], timeline=None):
        self.logged_in = False
        self._on_login_ok = on_login_ok
        self._tl = timeline if timeline is not None else _timeline.Timeline()   # W-34 D2: rsa, hk, c, pk
        self.local_ip = None                    # W-34 D8: the login socket's own address, in memory only
        self._n = 0                             # W-38 D4: factory calls, numbered from 1 (W-34 D2's numbering)
        self._calls = {}                        # call number -> the socket it returned (successful calls only)
        self.net = None                         # the media socket's TCP counters, sampled once in __exit__
        endpoint = self._endpoint = HcNetSdkLanEndpoint(serial=cam.serial, host=cam.host, command_port=cam.port)
        self._stream = open_hcnetsdk_command_port_generated_multi_socket_stream(
            endpoint, plan, password=cam.login, username="admin", timeout=timeout, socket_factory=self._factory)

    def _factory(self, address, timeout):
        # P2: on 2.0.0's path, call 1 is the login socket and call 2 the plan's first socket, made only after login
        # returned and the login socket was closed. login_ok goes out here, on the main thread, before that connect.
        # The gate is "the first call that sees login_session set", which is call 2 there and survives an extra
        # pre-login connect. The keepalive thread can reach this factory lazily after a media-socket invalidation
        # (client.connect() reconnects on demand); the hook is latched by logged_in, so that is harmless.
        self._n += 1                            # W-38 D4: first, so a failed connect still takes its number
        n = self._n
        if not self.logged_in and self._stream.login_session is not None:
            signals.hook("pause_call2")         # W-34 D9 test: a SIGTERM after login() returned, before call 2
            self.logged_in = True
            h0 = time.monotonic()
            try:
                self._on_login_ok()
            except Exception as e:  # noqa: BLE001 - carried past the library's step wrapping, re-raised as is
                raise _HookFailed(e) from None
            self._tl.dur("hk", time.monotonic() - h0)              # W-34 N3: call 2's start is after the hook
        t0 = time.monotonic()
        try:
            sock = socket.create_connection(address, timeout)
        except BaseException:
            self._tl.call(t0, None)
            raise
        self._tl.call(t0, time.monotonic() - t0)                   # W-34 D2: [start, connect] per call
        if self.local_ip is None:
            self.local_ip = sock.getsockname()[0]                  # W-34 D8: call 1, the login socket
        self._calls[n] = sock                                      # W-38 D4: kept for media_socket()
        return sock

    def media_socket(self):
        """W-38 D4 (§5.2): call 12's socket (the one lazy reconnect) if there is one, else call 10's (step 'media'),
        else None."""
        if LAZY_CALL in self._calls:
            return self._calls[LAZY_CALL]
        return self._calls.get(MEDIA_CALL)

    def reached_media(self) -> bool:
        """W-38 D4: True once the factory returned call 10's socket (the plan's step 'media')."""
        return MEDIA_CALL in self._calls

    def login_captured(self) -> bool:
        """W-34 D9: a logout is owed iff the library holds a login session (it survives close())."""
        return self._stream.login_session is not None

    def logout(self, budget_s: float) -> tuple:
        """W-34 D8-D11: the library's 0x10100 frame, no addend, on one new connection, within budget_s for the
        connect, the send and the one read. Returns (res, sent): res in ok/nak/tmo/err, sent 1 once the send
        returned. Never logs in, never retries, never raises."""
        sent = 0
        try:
            deadline = time.monotonic() + budget_s
            ls = self._stream.login_session
            frame = HcNetSdkCommandPortControlTemplate(LOGOUT_CMD, b"").to_frame(
                session_id=ls.session_id, auth_seed=ls.auth_seed, key=ls.challenge, local_ip=self.local_ip)
            client = HcNetSdkCommandPortClient(self._endpoint, timeout=budget_s)
            try:
                client.send_command_frame(frame, deadline=deadline)
                sent = 1
                response = client.read_tcp_frame(max_frame_bytes=4096, deadline=deadline)
            finally:
                client.close()
            return ("ok" if response.header.field_8 == 1 else "nak"), sent
        except Exception as e:                                     # noqa: BLE001 - D11: recorded, harmless
            return logout_class(e), sent

    def __enter__(self) -> "CameraSession":
        try:
            t0 = time.monotonic()
            self._stream.prepare_startup()      # the RSA key, as iter_packets() would do (session.py L1593)
            self._tl.dur("rsa", time.monotonic() - t0)
            self._stream.start()                # login + plan + first media (P1)
        except _HookFailed as h:
            hook_err = h.err
            self.__exit__(None, None, None)
        except BaseException:
            self.__exit__(None, None, None)
            raise
        else:
            return self
        # Review fix 1: the hook's own exception object, re-raised outside the handler so its __cause__ and
        # __context__ stay as the hook left them.
        raise hook_err

    def packets(self) -> Iterator[bytes]:
        for pkt in self._stream.iter_packets():
            self._tl.mark("pk")                 # W-34 D2: the first media packet (later marks are ignored)
            yield pkt.body

    def keepalive_failed(self) -> bool:
        """A METHOD, not a property: True once any keepalive send failed (E8/E14).

        Sample it before __exit__: close() drops the rendered stream, after which the library's
        keepalive_events is () and this returns False. N5: that library property copies the whole
        event tuple; once a second that is cheap.
        """
        return any(not e.sent for e in self._stream.keepalive_events)

    def __exit__(self, *exc) -> None:
        # R2-N2: one __exit__. Idempotent (Task 11's finish() calls it again) and never raises.
        try:
            if self.net is None and self.media_socket() is not None:
                self.net = tcp_counters(self.media_socket())       # W-38 D4: once, before close() (§5.2)
            self._stream.close()
        except Exception:  # noqa: BLE001 - closing must not mask the end reason
            pass


def _chain(exc: BaseException):
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        yield exc
        exc = exc.__cause__ or exc.__context__


def classify(exc: BaseException, *, logged_in: bool) -> str:
    """P3: map a library failure to an end event."""
    if not logged_in:
        if isinstance(exc, PyEzvizError) and str(exc) == LOGIN_FAILED:
            return "auth_fail"          # E2: a wrong code and a lockout read the same; latching is right
        return "net_fail"               # E3
    if any(isinstance(e, (DeviceException, EzvizLocalSdkStreamClosed, OSError)) for e in _chain(exc)):
        return "session_end"            # E8/E14
    return "protocol_fail"              # E10/E16


def _shown(exc: BaseException):
    """W-37 D12: the chain as Python displays it: __cause__, else __context__ unless suppressed; each link once."""
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        yield exc
        exc = exc.__cause__ if exc.__cause__ is not None else (None if exc.__suppress_context__ else exc.__context__)


def _why_of(e: BaseException):
    if isinstance(e, EzvizLocalSdkStreamClosed):       # FIN; a DeviceException subclass, so first
        return "fin"
    if isinstance(e, ConnectionResetError):            # RST
        return "rst"
    if isinstance(e, TimeoutError) and e.errno is None:
        return "tmo"                                   # a socket silent for its timeout
    if isinstance(e, OSError) and e.errno is not None:
        return errno.errorcode.get(e.errno)            # an unnamed one gives None: the walk goes on (W-38 D10)
    if isinstance(e, DeviceException):
        return "dev"
    return None


def cause(exc: BaseException) -> str:
    """W-37 §5.2: the deepest recognized link's why. Never raises an Exception (D11): anything inside gives other."""
    try:
        why = "other"
        for e in _shown(exc):
            w = _why_of(e)
            if w is not None:
                why = w
        return why
    except Exception:                                  # noqa: BLE001 - D11
        return "other"


# W-38 D3: the built-in plan's ten step names, in plan order (session.py L440-503; build_plan keeps them)
STEP_NAMES = ("control-0", "control-1", "control-2", "control-3", "control-4", "control-5", "control-111050",
              "play-login", "media", "keyframe")
# The library's step context (session.py L607-621) and raise sites (L1046-1082, L1203, L1250, L1443)
_AT_STEP = re.compile(r"HCNetSDK command-port step \d+ '([^']*)'(?: frame \d+)?(?: command 0x[0-9a-f]+)? "
                      r"(send failed|response \d+ failed|first media read failed|media drain failed):")
_AT_READ = "HCNetSDK command-port media packet read failed:"
# send failed -> <name>.send; response N failed -> <name>.read; first media read failed -> media.first and media
# drain failed -> media.drain, for name media only (another name: no word from this link); a name outside STEP_NAMES
# -> no word from this link.


def _at_of(msg: str):
    """One link's word from the closed set, or None (a name is used only once it is one of STEP_NAMES)."""
    m = _AT_STEP.match(msg)
    if m is not None:
        name, kind = m.group(1), m.group(2)
        if name not in STEP_NAMES:
            return None
        if kind == "send failed":
            return f"{name}.send"
        if kind in ("first media read failed", "media drain failed"):     # §5.1's rows are for step 'media' only
            if name != "media":
                return None
            return "media.first" if kind == "first media read failed" else "media.drain"
        return f"{name}.read"
    if msg.startswith(_AT_READ):
        return "media.read"
    return None


def where(exc: BaseException) -> str:
    """W-38 D3 (§5.1): where the library raised, as one closed-set word: the first one a PyEzvizError link's text
    gives, walking the chain top first as Python displays it (_shown); else other. Never raises (as cause(), W-37
    D11): anything inside gives other."""
    try:
        for e in _shown(exc):
            if isinstance(e, PyEzvizError):
                w = _at_of(str(e))
                if w is not None:
                    return w
        return "other"
    except Exception:                                  # noqa: BLE001 - D11
        return "other"
