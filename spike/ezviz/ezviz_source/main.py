"""ezviz-source <name> <rtsp output>: the go2rtc exec helper (spec §4, T-END in §4.3).

Phases: P0 until the "attempt" record, P1 until "login_ok", P2 until "published", P3 after it. The phase is
switched INSIDE the critical section that wrote its record (SF2), so a SIGTERM held pending by that section
is classed by the new phase. Exactly one end record is written per session, by end(); after mark_ended()
nothing can raise (SF3), and the process leaves through os._exit (D17).
"""
import os
import re
import signal
import sys
import time

from . import aac, annexb, gate, ledger, output, paths, signals, timeline, vid
from . import constants as C
from .audio import AudioTrack

SIG_EV = {"P1": "net_fail", "P2": "start_timeout", "P3": "stop"}      # T-END E4, E7, E13


def logout_budget(rem: float):
    """W-34 D10: the logout's seconds, given the armed alarm's remaining time (0: none armed); None means skip."""
    b = C.LOGOUT_S if rem == 0 else min(C.LOGOUT_S, rem - C.LOGOUT_RESERVE_S)
    return b if b >= C.LOGOUT_MIN_S else None


class _SessionEnd(Exception):
    pass


class Helper:
    def __init__(self, name: str, url: str, audio: bool = False):
        self.name, self.url, self.audio = name, url, audio
        self.route = aac.AacRoute() if audio else None     # W-25: no route at all with the switch off
        self.meta, self.audio_errors = None, 0
        self.phase, self.attempt_t, self.lp = "P0", None, None
        self.cam, self.sess, self.out = None, None, None
        self.why = None                                   # (ev, why) a watchdog chose (W-27 D5)
        self.at = None                                    # W-38 D3: (ev, word) beside why
        self.tl = timeline.Timeline()                     # W-34 D2: the start timeline, time base = the attempt
        self.vid = vid.Counters()                         # W-38 D17: what the helper wrote (§5.2a)
        self.reasm = None                                 # W-38 D17: this session's reassembler (sk, dr)

    # --- records -----------------------------------------------------------------------------------------
    def _append(self, ev: str, *, dur=None, **extra) -> None:
        with ledger.Ledger(self.lp) as L:
            L.append({"t": time.time(), "ev": ev, "dur": dur, **extra})

    def on_attempt(self, t: float, lp) -> None:          # called by gate.admit inside its critical section
        self.phase, self.attempt_t, self.lp = "P1", t, lp
        self.tl.start()

    def on_login_ok(self) -> None:                        # P2: the factory's 2nd call (plan P2)
        signals.hook("pause_login_ok")                    # W-34 N3 test (rev 2, C1): a slow hook lands in st.hk
        with signals.critical():
            self._append("login_ok")
            self.phase = "P2"                             # SF2: before the section can raise
        gate.say(self.name, "login_ok")
        try:
            self.out = output.Output(paths.ffmpeg(), self.url,
                                     audio=AudioTrack() if self.audio else None)   # ffmpeg only after login_ok (nit)
        except OSError:
            raise output.FfmpegExited()                   # ruling: a spawn failure is output_end, not session_end

    def _published(self) -> None:
        st = self.out.audio_status_at_idr                 # spec D21: the same value as the published line
        with signals.critical():
            self._append("published", audio=st)
            self.phase = "P3"                             # SF2
        gate.say(self.name, self._published_text())

    def _published_text(self) -> str:
        """audio=on only if the 0x43 matched at the first IDR (spec 5.5); a later silent->on is late_meta on the end line."""
        st = self.out.audio_status_at_idr                 # "on", "silent" (a track exists from the first IDR) or "off"
        return "published audio=%s" % (st if st == "off" else f"{st} aac/{C.AUDIO_RATE}/{C.AUDIO_CHANNELS}")

    def _audio_step(self, body: bytes, desc: dict) -> None:
        """The audio part of one body (plan Task 9). D6: audio never ends a session, so any exception but an ffmpeg
        exit or stall is counted (errors on the end line, no payload byte anywhere) and the session goes on."""
        try:
            got = self.route.push(body, desc)
            if self.route.meta is not None and self.route.meta != self.meta:
                self.meta = self.route.meta
                self.out.audio_meta(self.meta)
            if got:
                self.out.write_audio(*got)
        except (output.OutputStalled, output.FfmpegExited):
            raise
        except Exception:                                 # noqa: BLE001
            self.audio_errors += 1

    # --- the session -------------------------------------------------------------------------------------
    def run(self):
        """Returns (ev, code) for a non-signal end; a SIGTERM raises Terminating out of here."""
        camera = None
        try:
            from . import camera                          # pyezvizapi is imported only now (N5)
            self.tl.mark("imp")
            camera.silence_library_logging()
            plan = camera.build_plan(C.KEEPALIVE_FORM, C.KEEPALIVE_COUNT)
            self.sess = camera.CameraSession(self.cam, plan=plan, timeout=C.SOCKET_TIMEOUT_S,
                                             on_login_ok=self.on_login_ok, timeline=self.tl)
            reasm, aus, last_ka = annexb.Reassembler(), annexb.AccessUnits(), 0.0
            self.reasm = reasm                                # W-38 D17
            last_au = time.monotonic()                        # W-27 D3: the last AU handed to write_au
            with self.sess:
                for body in self.sess.packets():
                    for nal, ts in reasm.push_ts(body):
                        for au, idr, au_ts in aus.push_ts(nal, ts):   # C16: is_idr; T21: the AU's RTP ts
                            self.out.write_au(au, idr, au_ts)
                            last_au = time.monotonic()
                            self.vid.wrote(idr, aus.last_irap, last_au)    # W-38 D17
                    if self.route is not None:                # after the video loop, so a 0x45 in this body counts (plan Task 9)
                        self._audio_step(body, reasm.descriptors())
                    if self.phase == "P2" and self.out.published_due():
                        self._published()
                    now = time.monotonic()
                    if now - last_ka >= 1.0:                 # N5: once a second, not per packet
                        last_ka = now
                        if self.sess.keepalive_failed():     # a method; sampled before __exit__
                            self.why = ("session_end", "ka")
                            raise _SessionEnd()
                        if (self.out.first_idr_at is not None
                                and now - self.out.last_write >= C.OUT_IDLE_S):    # W-37 D1: nothing reached ffmpeg
                            self.why = ("session_end", "out_idle")
                            raise _SessionEnd()
                        if self.phase == "P3" and now - last_au >= C.NO_VIDEO_S:      # W-27 D3
                            self.why = ("session_end", "no_video")
                            raise _SessionEnd()
            self.why = ("session_end", "eof")
            raise _SessionEnd()                              # the packet iterator ended
        except output.OutputStalled:                         # W-27 D2: before its base class FfmpegExited
            self.why = ("output_end", "stall")
            return "output_end", C.EXIT_TEMP                 # W-27 D2 stall
        except output.FfmpegExited:
            signals.wait_for_sigterm(C.FFMPEG_EXIT_GRACE_S)  # a SIGTERM in this second decides (H5b)
            return "output_end", C.EXIT_TEMP
        except _SessionEnd:
            return "session_end", C.EXIT_TEMP
        except Exception as e:                               # noqa: BLE001 - classified; only its class name is printed
            sys.stderr.write(f"ezviz-source {self.name}: exception {type(e).__name__}\n")
            if camera is None:                               # the import itself failed: no camera contact
                return ("net_fail" if self.phase == "P1" else "protocol_fail"), C.EXIT_TEMP
            cls = camera.classify(e, logged_in=self.phase != "P1")       # P3: E2/E3 before, E8/E10/E14/E16 after
            if cls in ("net_fail", "session_end", "protocol_fail"):      # W-37 D5: not auth_fail
                try:
                    signals.hook("raise_cause")                          # W-37 D11 test
                    self.why = (cls, camera.cause(e))
                except Exception:                                        # noqa: BLE001 - D11: the end is written anyway
                    self.why = (cls, "other")
                try:                                                     # W-38 D3: classify gives net_fail only
                    signals.hook("raise_where")                          # before login, so login is P1 only
                    self.at = (cls, "login" if cls == "net_fail" else camera.where(e))
                except Exception:                                        # noqa: BLE001 - as D11
                    self.at = (cls, "other")
            return cls, (C.EXIT_AUTH if cls == "auth_fail" else C.EXIT_TEMP)

    # --- the end -----------------------------------------------------------------------------------------
    def _term(self, ev: str, code: int):
        """The end a first SIGTERM gives once run() has classified (ev, code): auth_fail keeps precedence (ruling),
        so its latch is still written; any other end becomes the phase's SIGTERM record (E4, E7, E13). A SIGTERM
        that lands while the library is still unwinding the login failure, before classify() returns, is
        classed as E4 net_fail by main(); that window is accepted (the next wrong-code login latches)."""
        return (ev, code) if ev == "auth_fail" else (SIG_EV[self.phase], C.EXIT_STOP)

    def _why(self, ev: str):
        """W-27 D5: the watchdog's why, only on the end it chose (a SIGTERM's stop carries none)."""
        return self.why[1] if self.why is not None and self.why[0] == ev else None

    def _at(self, ev: str):
        """W-38 D3: where the library raised, only on the end it was set for (as _why)."""
        return self.at[1] if self.at is not None and self.at[0] == ev else None

    def _audio_end(self) -> str:
        """W-25 5.6: the audio counters, only with the switch on. Never raises (the ledger record is written)."""
        try:
            c = self.out.audio_counters() if self.out is not None else None
            if c is None:
                return ""
            d = {k: self.route.drops[k] for k in ("shape", "size")}      # a Counter: absent is 0
            d |= {k: c["drops"].get(k, 0) for k in ("nometa", "late", "window", "start", "mutation")}
            return (" audio frames=%d silent=%d gaps=%d drops=%s rebases=%d one=%d zero=%d resid=%d..%d windows=%d"
                    " anchor_ms=%d skew_ms=%d late_meta=%d errors=%d"
                    % (c["frames"], c["silent"], c["gaps"], ",".join(f"{k}:{v}" for k, v in d.items()),
                       c["rebases"], c["one"], c["zero"], c["rmin"], c["rmax"], c["windows"], c["anchor_ms"],
                       c["skew_ms"], c["late_meta"], self.audio_errors))
        except Exception:                                    # noqa: BLE001
            return ""

    def _aud(self):
        """W-25 D28: the end record's `aud`, the end line's audio numbers as integers; None with the switch off or on
        any error (the record goes on without it)."""
        try:
            c = self.out.audio_counters() if self.out is not None else None
            if c is None:
                return None
            return {k: int(c[k]) for k in ("skew_ms", "anchor_ms", "rebases", "one", "zero", "windows")}
        except Exception:                                    # noqa: BLE001
            return None

    def _st(self):
        """W-34 D3: the end record's st, built before its critical section; None on any error (the record goes on)."""
        try:
            if self.out is not None:
                self.tl.at("idr", self.out.first_idr_at)
                self.tl.at("out", self.out.progress_at)
                self.tl.at("fx", self.out.exit_seen())
            signals.hook("raise_st")                         # W-34 D3 test
            return self.tl.build()
        except Exception:                                    # noqa: BLE001
            return None

    def _net(self):
        """W-38 D4 (§5.2): the media socket's TCP counters, sampled in CameraSession.__exit__; None when the session
        never reached the media socket or on any error (the record goes on without it)."""
        try:
            return self.sess.net if self.sess is not None and isinstance(self.sess.net, dict) else None
        except Exception:                                    # noqa: BLE001
            return None

    def _vid(self):
        """W-38 D17 (§5.2a): what the helper wrote; None when the session never reached the media socket or on any
        error (the record goes on without it)."""
        try:
            return (self.vid.record(self.reasm, time.monotonic())
                    if self.sess is not None and self.sess.reached_media() else None)
        except Exception:                                    # noqa: BLE001
            return None

    def _logout(self) -> None:
        """W-34 D8-D11: one bounded logout for a captured login, after the end record, and its own record."""
        try:
            if self.sess is None or not self.sess.login_captured():
                return
            budget = logout_budget(signal.getitimer(signal.ITIMER_REAL)[0])
            t0 = time.monotonic()
            res, sent = ("skip", 0) if budget is None else self.sess.logout(budget)
            t = time.time()
            with ledger.Ledger(self.lp) as L:
                L.append({"t": t, "ev": "logout", "dur": round(time.monotonic() - t0, 3), "res": res, "sent": sent,
                          "a": self.attempt_t})
        except Exception:                                    # noqa: BLE001 - D11: the end record already stands
            pass

    def _close(self) -> None:
        """The camera session only (R2-N3): ffmpeg is closed by end(), after the record (D17 order)."""
        signals.hook("pause_close")                          # L1 test: widen the window for a 2nd SIGTERM
        signals.hook("stall_close")                          # H5a test: a close that never returns
        try:
            if self.sess is not None:
                self.sess.__exit__(None, None, None)         # idempotent; closes the camera sockets first (D17)
        except Exception:                                    # noqa: BLE001
            pass

    def end(self, ev: str, code: int):
        """Write the one end record (T-END), then leave. Never returns; nothing raises after mark_ended()."""
        try:
            while True:
                try:
                    signals.hook("pause_end")                # R2-N9 test: a SIGTERM before the section
                    st = self._st()                          # W-34 D3: inside the retry, before the section
                    net = self._net()                        # W-38 D4: likewise
                    vid = self._vid()                        # W-38 D17: likewise
                    aud = self._aud()                        # W-25 D28: likewise
                    with signals.critical():
                        signals.mark_ended()
                        t = time.time()
                        with ledger.Ledger(self.lp) as L:
                            r = {"t": t, "ev": ev, "dur": round(t - self.attempt_t, 3)}
                            if self._why(ev) is not None:
                                r["why"] = self._why(ev)
                            if self._at(ev) is not None:
                                r["at"] = self._at(ev)       # W-38 D3
                            if st:
                                r["st"] = st                 # W-34 D1
                            if net is not None:
                                r["net"] = net               # W-38 D4
                            if vid is not None:
                                r["vid"] = vid               # W-38 D17
                            if aud is not None:
                                r["aud"] = aud               # W-25 D28
                            L.append(r)
                            if ev == "auth_fail":            # E2: the latch, in the same section (P9)
                                gate.write_latch(paths.state_dir(), self.name)
                                L.append({"t": t, "ev": "latch", "dur": None})
                    break
                except signals.Terminating:                  # R2-N9: raised at most once (L1), before the section
                    ev, code = self._term(ev, code)
            try:
                gate.say(self.name, (f"{ev} {self._why(ev)}" if self._why(ev) else ev) + self._audio_end())
            finally:                                         # W-34 D9: go2rtc gone (EPIPE on the line) logs out too
                self._logout()                               # W-34 D9: after the record, before ffmpeg's close
            if self.out is not None:                         # R2-N3: ffmpeg after the record, inside the alarm budget
                rem = signal.getitimer(signal.ITIMER_REAL)[0]    # alarm(4) and ITIMER_REAL share the timer
                wait = 2.0 if rem == 0 else min(2.0, max(0.0, rem - 0.5))
                try:
                    self.out.close(wait=wait)
                except Exception:                            # noqa: BLE001
                    pass
        finally:
            os._exit(code)                                   # ffmpeg also dies by pdeathsig here

    def finish(self, ev: str, code: int):
        try:
            try:
                self._close()
            except signals.Terminating:                      # the first SIGTERM arrived during the close
                ev, code = self._term(ev, code)
            self.end(ev, code)
        except signals.Terminating:                          # ...or between the close and end()'s section
            self.end(*self._term(ev, code))


def main(argv: list) -> None:
    if (len(argv) not in (2, 3) or (len(argv) == 3 and argv[2] != "audio") or not re.fullmatch(C.NAME_RE, argv[0])
            or not argv[1].startswith("rtsp://127.0.0.1:")):
        sys.stderr.write("ezviz-source: usage: ezviz-source <name> <rtsp://127.0.0.1:...> [audio]\n")
        os._exit(C.EXIT_USAGE)
    # R2-N4: the snap env and an executable ffmpeg FILE, checked before any lock, ledger or contact. With all three
    # variables set here, paths.* can no longer raise KeyError inside gate.admit.
    ff = paths.ffmpeg() if "SNAP" in os.environ else None
    if (not all(k in os.environ for k in ("SNAP", "SNAP_DATA", "SNAP_COMMON"))
            or not (os.path.isfile(ff) and os.access(ff, os.X_OK))):
        gate.say(argv[0], "config")
        os._exit(C.EXIT_CONFIG)
    h = Helper(argv[0], argv[1], len(argv) == 3)
    ev, code = None, None
    try:
        signals.install()                                    # inside the try: a SIGTERM right after it is E1
        try:
            adm = gate.admit(h.name, on_attempt=h.on_attempt)
        except gate.Refused:
            raise
        except Exception as e:                               # noqa: BLE001 - fix wave 1, N2
            # An unexpected error inside gate.admit or policy.decide (a hand-edited ledger, a bug): before any camera
            # contact, so fail closed through the Refused path below: one fixed-form line with the class word
            # `internal` and the exception's CLASS NAME only (no message, no args), then exit 75. If the attempt
            # was already written, the next decision closes it with a synthetic record (D21).
            raise gate.Refused(f"internal {type(e).__name__}", C.EXIT_TEMP) from None
        h.cam = adm.cam
        gate.say(h.name, "attempt", attempt=adm.attempts_in_window, ceiling=adm.ceiling)
        ev, code = h.run()
    except gate.Refused as r:
        try:
            gate.say(h.name, r.cls, next_in=r.next_in)       # a first SIGTERM here must not skip the exit code
        finally:
            os._exit(r.code)
    except signals.Terminating:
        if h.phase == "P0":
            os._exit(C.EXIT_STOP)                            # E1: nothing written
        ev, code = SIG_EV[h.phase], C.EXIT_STOP
    try:
        h.finish(ev, code)
    except signals.Terminating:
        # The bytecode-wide window between the handlers above and finish()'s own try (or end()'s): Terminating is
        # raised at most once (L1), so this end() runs to its os._exit. ev is always bound here (run() returned it
        # or the Terminating handler set it); the None check is only a guard.
        h.end(*(h._term(ev, code) if ev is not None else (SIG_EV[h.phase], C.EXIT_STOP)))


if __name__ == "__main__":
    main(sys.argv[1:])
