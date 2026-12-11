#!/usr/bin/env bash
# bin/go2rtc-run against a stub $SNAP tree (no real snap, no real go2rtc): the generator gets the
# cameras dir as its 5th argument, ezviz-rearm starts before go2rtc, its output lands in the go2rtc
# log, and go2rtc is exec'd (same PID as the script). W-23 T14 (D19). W-16 T2: credential bootstrap.
# Run: bash tests/go2rtc-run.test.sh   (exit 0 = all checks ok)
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
RUN=${GO2RTC_RUN:-$PWD/spike/bin/go2rtc-run}
fail=0; T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }

S=$T/snap; D=$T/data; C=$T/common
mkdir -p "$S/usr/bin" "$S/bin" "$S/config" "$S/usr/local/go2rtc/bin" "$D/config" "$C" "$T/path"
cp spike/bin/lib-wait.sh spike/bin/lib-rtsp.sh "$S/bin/"
cat > "$S/usr/bin/python3.11" <<'STUB'
#!/bin/sh
# -I -c: go2rtc-run's password call; log it, then run the snippet go2rtc-run passed with the host python3 (the real generator).
if [ "$1" = "-I" ] && [ "$2" = "-c" ]; then
  echo pw >> "$SNAP_DATA/pw.calls"; [ -n "${STUB_PW_FAIL:-}" ] && exit 1
  exec python3 -I -c "$3"
fi
printf '%s\n' "$#" "$@" > "$SNAP_DATA/gen.argv"
[ -n "${STUB_GEN_FAIL:-}" ] && exit 1   # the generator fails (or the unit is killed) after the password exists
printf '%s\n' "${STUB_G2R_YAML:-}" > "$SNAP_DATA/go2rtc.yaml"   # R31-I2c: go2rtc-run scans it for ${NAME} references
for a in "$@"; do case "$a" in --marker-dir=*) md=${a#--marker-dir=} ;; esac; done
if [ -n "${md:-}" ]; then echo "${STUB_SCOPE:-lan}" > "$md/rtsp-listen.scope"; echo "${STUB_SOURCE:-snap}" > "$md/rtsp-credentials.source"; fi
exit 0
STUB
cat > "$T/path/snapctl" <<'STUB'
#!/bin/sh
[ "$*" = "get rtsp.access" ] && [ -n "${STUB_ACCESS:-}" ] && printf '%s\n' "$STUB_ACCESS"
exit 0
STUB
cat > "$S/bin/ezviz-rearm" <<'STUB'
#!/bin/sh
echo "rearm-started" > "$SNAP_DATA/rearm.marker"
echo "REARM-LINE"
STUB
cat > "$S/usr/local/go2rtc/bin/go2rtc" <<'STUB'
#!/bin/sh
echo "$$" > "$SNAP_DATA/go2rtc.pid"
printf '%s' "${CREDENTIALS_DIRECTORY:-unset}" > "$SNAP_DATA/g2r.credsdir"
# rearm is a background child: give it up to 2 s to have run (never, if it is started after this exec)
for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do [ -f "$SNAP_DATA/rearm.marker" ] && break; sleep 0.1; done
if [ -f "$SNAP_DATA/rearm.marker" ]; then echo yes > "$SNAP_DATA/rearm-before-go2rtc"; fi
echo "GO2RTC-LINE"
STUB
mkdir -p "$S/opt/ezviz-py/bin"
cat > "$S/opt/ezviz-py/bin/python3.12" <<'STUB'
#!/bin/sh
[ -n "${STUB_AUDIO_FAIL:-}" ] && { echo "Traceback (most recent call last):" >&2; exit 1; }
printf '%s' "${STUB_AUDIO:-}"
STUB
chmod +x "$S/opt/ezviz-py/bin/python3.12"
chmod +x "$S/usr/bin/python3.11" "$S/bin/ezviz-rearm" "$S/usr/local/go2rtc/bin/go2rtc" "$T/path/snapctl"
: > "$S/bin/go2rtc-config-gen.py"

PATH="$T/path:$PATH" SNAP=$S SNAP_DATA=$D SNAP_COMMON=$C bash -c 'echo "$$" > "$SNAP_DATA/script.pid"; exec "$0"' "$RUN" > "$T/out" 2>&1
check "go2rtc-run exits 0" 0 $?
sleep 0.5  # the tee processes drain asynchronously

check "generator got script + 2 options + 5 args" 8 "$(sed -n 1p "$D/gen.argv")"
check "generator option 1" "--rtsp-access=auth" "$(sed -n 3p "$D/gen.argv")"
check "generator option 2" "--marker-dir=$D" "$(sed -n 4p "$D/gen.argv")"
check "generator 5th arg is the cameras dir" "$D/ezviz/cameras" "$(sed -n 9p "$D/gen.argv")"
check "generator 4th arg unchanged" "$D/go2rtc.yaml" "$(sed -n 8p "$D/gen.argv")"
check "ezviz-rearm started before go2rtc exec" yes "$(cat "$D/rearm-before-go2rtc" 2>/dev/null || echo no)"
check "rearm output in go2rtc-logs/current" 1 "$(grep -c '^REARM-LINE$' "$D/go2rtc-logs/current")"
check "go2rtc output in go2rtc-logs/current" 1 "$(grep -c '^GO2RTC-LINE$' "$D/go2rtc-logs/current")"
check "go2rtc is exec'd (same PID as the script)" "$(cat "$D/script.pid")" "$(cat "$D/go2rtc.pid")"

# runcase NAME [VAR=value...]: one run with fresh $SNAP_DATA/$SNAP_COMMON under $T/NAME, unless KEEP=<name> reuses
# that case's dirs. PRE (eval'd) seeds state; $D and $C are set for it. rc in $T/NAME.rc, output in $T/NAME.out.
runcase() {
  local n=$1; shift; local base=$T/${KEEP:-$n}; D=$base/data; C=$base/common
  mkdir -p "$D/config" "$C"; rm -f "$D/go2rtc.pid" "$D/gen.argv" "$D/rtsp-access.applied" "$D/rtsp-access.starting" "$D/pw.calls"
  [ -n "${PRE:-}" ] && eval "$PRE"
  env PATH="$T/path:$PATH" SNAP="$S" SNAP_DATA="$D" SNAP_COMMON="$C" "$@" bash "$RUN" > "$T/$n.out" 2>&1; echo $? > "$T/$n.rc"
  sleep 0.3
}
PWF() { printf '%s' "$C/credentials/GO2RTC_RTSP_PASSWORD"; }
D3='^go2rtc-run: RTSP login now required for LAN clients; see .sudo frigate.rtsp-credentials.$'
D6='^go2rtc-run: ERROR rtsp credentials unavailable; refusing to start$'
RC() { cat "$T/$1.rc"; }
NPW() { if [ -f "$D/pw.calls" ]; then wc -l < "$D/pw.calls"; else echo 0; fi; }
EX() { [ -e "$1" ] && echo yes || echo no; }

runcase a1
check "a1: rc 0" 0 "$(RC a1)"
check "a1: cred dir 700" 700 "$(stat -c %a "$C/credentials")"
check "a1: password file 600" 600 "$(stat -c %a "$(PWF)")"
check "a1: 32 bytes" 32 "$(wc -c < "$(PWF)")"
# The password call runs go2rtc-run's real generator (host python3), so length, alphabet and randomness are asserted on
# what it wrote; the value itself is never printed.
check "a1: no trailing newline" 0 "$(tail -c 1 "$(PWF)" | wc -l)"
check "a1: urlsafe alphabet, 32 chars" yes "$(grep -qxE '[A-Za-z0-9_-]{32}' "$(PWF)" && echo yes || echo no)"
check "a1: passes rtsp_pw_usable" yes "$(bash -c '. spike/bin/lib-rtsp.sh; rtsp_pw_usable "$1"' _ "$(PWF)" && echo yes || echo no)"
check "a1: D3 once" 1 "$(grep -c "$D3" "$T/a1.out")"
check "a1: applied auth" auth "$(cat "$D/rtsp-access.applied")"
check "a1: starting stamp auth (R25)" auth "$(cat "$D/rtsp-access.starting" 2>/dev/null)"
check "a1: CREDENTIALS_DIRECTORY" "$C/credentials" "$(cat "$D/g2r.credsdir")"
check "a1: secret not in output" 0 "$(grep -F -c -f "$(PWF)" "$T/a1.out")"
PRE='cp "$(PWF)" "$T/a1.pw"' KEEP=a1 runcase a2
check "a2: password unchanged" same "$(cmp -s "$(PWF)" "$T/a1.pw" && echo same || echo changed)"
check "a2: D3 count 0" 0 "$(grep -c "$D3" "$T/a2.out")"
check "a2: no pw call" 0 "$(NPW)"
check "a2: no D3 pending flag (password existed)" no "$(EX "$D/rtsp-d3.pending")"
cp "$(PWF)" "$T/a1.first"
runcase a1r
check "a1r: rc 0" 0 "$(RC a1r)"
check "a1r: second generation differs (random)" differ "$(cmp -s "$(PWF)" "$T/a1.first" && echo same || echo differ)"
runcase a3 STUB_SCOPE=loopback
check "a3: file created" yes "$(EX "$(PWF)")"; check "a3: D3 count 0" 0 "$(grep -c "$D3" "$T/a3.out")"
check "a3: D3 pending flag consumed" no "$(EX "$D/rtsp-d3.pending")"
runcase a4 STUB_SOURCE=operator
check "a4: D3 count 0" 0 "$(grep -c "$D3" "$T/a4.out")"
# R31-I2a: an owner-written password is kept and used when it is one line of [A-Za-z0-9_-], at least 16 characters.
for v in 'QZHANDWRITTEN0123456789abcdefghi\n' 'QZHANDWRITTEN0123456789abcdefghi' 'QZHAND_writ-0016'; do
  PRE="mkdir -p \"\$C/credentials\"; printf '$v' > \"\$(PWF)\"; cp \"\$(PWF)\" \"\$T/a5.want\"" runcase a5
  check "a5 ($v): rc 0" 0 "$(RC a5)"; check "a5 ($v): go2rtc exec'd" yes "$(EX "$D/go2rtc.pid")"
  check "a5 ($v): content unchanged" same "$(cmp -s "$(PWF)" "$T/a5.want" && echo same || echo changed)"
  check "a5 ($v): no pw call" 0 "$(NPW)"; check "a5 ($v): D3 count 0" 0 "$(grep -c "$D3" "$T/a5.out")"
  check "a5 ($v): no D3 pending flag" no "$(EX "$D/rtsp-d3.pending")"
done
for v in '' '  \n'; do
  PRE="mkdir -p \"\$C/credentials\"; printf '$v' > \"\$(PWF)\"" runcase a6
  check "a6 ('$v'): regenerated" yes "$(grep -qxE '[A-Za-z0-9_-]{32}' "$(PWF)" && echo yes || echo no)"; check "a6 ('$v'): rc 0" 0 "$(RC a6)"
done
# R31-I2a/b: a non-blank password file that is not one line of [A-Za-z0-9_-] (16 or more) is NOT regenerated (the owner
# wrote it) and go2rtc never runs: go2rtc would substitute it into the YAML text, and a broken YAML starts it on its
# defaults (an anonymous API and RTSP on every interface). The seed is written with printf %b from fixed fake values.
i=0
for v in 'ab"cdefghijklmnopq' 'ab\\cdefghijklmnopq' 'abcdefghijklmnop\nqrstuvwxyz012345' 'abcdefgh: ijklmnop' 'abcdefgh#ijklmnopq' \
         '#abcdefghijklmnop' 'abcdefghijklmno' 'QZVALIDTOKEN0123456789abcdefghij\r\n' 'abcdefghijklmnopq\0'; do
  i=$((i+1)); printf '%b' "$v" > "$T/bad$i.seed"
  PRE="mkdir -p \"\$C/credentials\"; cp \"\$T/bad$i.seed\" \"\$(PWF)\"" runcase bad$i
  check "bad$i ($v): rc 1" 1 "$(RC bad$i)"; check "bad$i ($v): D6" 1 "$(grep -c "$D6" "$T/bad$i.out")"
  check "bad$i ($v): go2rtc not exec'd" no "$(EX "$D/go2rtc.pid")"; check "bad$i ($v): no pw call" 0 "$(NPW)"
  check "bad$i ($v): file not overwritten" same "$(cmp -s "$(PWF)" "$T/bad$i.seed" && echo same || echo changed)"
  check "bad$i ($v): no applied marker" no "$(EX "$D/rtsp-access.applied")"
done
# R31-I2c: a ${NAME} reference in go2rtc.yaml whose $CRED_DIR/NAME file exists must name one line of [A-Za-z0-9_-], in
# every mode; the name is printed, never the content. A reference without a file is left alone.
REFL='^go2rtc-run: ERROR credential file OPPW is not one line of A-Z a-z 0-9 - _; refusing to start$'
for c in 'o1 auth ${OPPW} bad"x' 'o2 open ${OPPW} bad"x' 'o3 loopback ${OPPW:dflt} bad"x' 'o4 auth ${OPPW} goodValue_1' \
         'o5 open ${OPPW} goodValue_1' 'o6 auth ${NOFILE} -' 'o7 open ${OPPW} two\nlines'; do
  read -r n mode ref val <<< "$c"
  if [ "$val" = - ]; then PRE='mkdir -p "$C/credentials"'
  else printf '%b' "$val" > "$T/$n.seed"; PRE="mkdir -p \"\$C/credentials\"; cp \"\$T/$n.seed\" \"\$C/credentials/OPPW\""; fi
  PRE="$PRE" runcase "$n" STUB_ACCESS="$mode" "STUB_G2R_YAML=  password: \"$ref\""
  case "$val" in
    goodValue_1|-) check "$n ($mode $ref $val): rc 0" 0 "$(RC "$n")"; check "$n: go2rtc exec'd" yes "$(EX "$D/go2rtc.pid")"
                   check "$n: no refusal line" 0 "$(grep -c 'refusing to start' "$T/$n.out")" ;;
    *) check "$n ($mode $ref): rc 1" 1 "$(RC "$n")"; check "$n: the R31-I2c line" 1 "$(grep -c "$REFL" "$T/$n.out")"
       check "$n: go2rtc not exec'd" no "$(EX "$D/go2rtc.pid")"; check "$n: no applied marker" no "$(EX "$D/rtsp-access.applied")"
       check "$n: content not printed" 0 "$(grep -c 'bad"x\|lines' "$T/$n.out")" ;;
  esac
done
# refcase NAME MODE YAML FILE CONTENT WANT: go2rtc.yaml = YAML; $CRED_DIR/FILE = CONTENT (printf %b; "DIR" = a directory)
# and GOOD = a valid value; WANT = "start" or the exact refusal line.
refcase() {
  local n=$1 mode=$2 yaml=$3 file=$4 val=$5 want=$6
  if [ "$val" = DIR ]; then PRE="mkdir -p \"\$C/credentials/$file\""; else printf '%b' "$val" > "$T/$n.seed"
    PRE="mkdir -p \"\$C/credentials\"; cp \"\$T/$n.seed\" \"\$C/credentials/$file\""; fi
  PRE="$PRE; printf goodValue_2 > \"\$C/credentials/GOOD\"" runcase "$n" STUB_ACCESS="$mode" "STUB_G2R_YAML=$yaml"
  if [ "$want" = start ]; then
    check "$n ($mode): rc 0" 0 "$(RC "$n")"; check "$n: go2rtc exec'd" yes "$(EX "$D/go2rtc.pid")"
  else
    check "$n ($mode): rc 1" 1 "$(RC "$n")"; check "$n: the refusal line" 1 "$(grep -cxF "$want" "$T/$n.out")"
    check "$n: go2rtc not exec'd" no "$(EX "$D/go2rtc.pid")"; check "$n: no applied marker" no "$(EX "$D/rtsp-access.applied")"
    check "$n: content not printed" 0 "$(grep -c 'bad"x' "$T/$n.out")"
  fi
}
L_OPPW='go2rtc-run: ERROR credential file OPPW is not one line of A-Z a-z 0-9 - _; refusing to start'
# R32: the generator's YAML dump folds a long double-quoted value past column 80, here inside the reference (this is the
# real generator's shape, tests/test_go2rtc_config_gen.py pins it); go2rtc's ${...} match spans the newline, so must the scan.
FOLD='  cam1: "exec:ffmpeg -hide_banner -rtsp_transport tcp -i rtsp://admin:${OPPW:no password\
    \ set}@192.0.2.10:554/ch1 -c copy -f rtsp {output}"'
refcase f1 auth "$FOLD" OPPW 'bad"x' "$L_OPPW"
refcase f2 open "$FOLD" OPPW goodValue_1 start
# R36: every reference is checked, not only the first; the name is cut at the FIRST ":"; a directory refuses (go2rtc would
# substitute ""); a leading ":" keeps the whole name, as go2rtc does (i > 0).
refcase f3 auth '  a: "${GOOD}"
  b: "${OPPW:a:b}"' OPPW 'bad"x' "$L_OPPW"
refcase f4 open '  password: "${OPPW}"' OPPW DIR "$L_OPPW"
refcase f5 open '  x: "${:x}"' :x 'bad"x' 'go2rtc-run: ERROR credential file :x is not one line of A-Z a-z 0-9 - _; refusing to start'
# R35: go2rtc reads filepath.Join(dir, NAME), which cleans the path; a name with "/" is refused whatever the files hold.
refcase f6 auth '  password: "${nodir/../OPPW}"' OPPW 'bad"x' 'go2rtc-run: ERROR credential reference nodir/../OPPW is not a plain name; refusing to start'
refcase f7 open '  password: "${OPPW/}"' OPPW goodValue_1 'go2rtc-run: ERROR credential reference OPPW/ is not a plain name; refusing to start'
PRE='mkdir -p "$(PWF)"' runcase a7
check "a7: rc 1" 1 "$(RC a7)"; check "a7: D6" 1 "$(grep -c "$D6" "$T/a7.out")"
check "a7: no go2rtc.pid" no "$(EX "$D/go2rtc.pid")"; check "a7: no applied (N6)" no "$(EX "$D/rtsp-access.applied")"
check "a7: starting stamp written before the fail-closed exit (R25)" auth "$(cat "$D/rtsp-access.starting" 2>/dev/null)"
check "a7: still a directory" yes "$([ -d "$(PWF)" ] && echo yes || echo no)"
check "a7: nothing moved into it" 0 "$(ls -A "$(PWF)" | wc -l)"; check "a7: no pw call" 0 "$(NPW)"
runcase a8 STUB_PW_FAIL=1
check "a8: rc 1" 1 "$(RC a8)"; check "a8: D6" 1 "$(grep -c "$D6" "$T/a8.out")"
check "a8: no go2rtc.pid" no "$(EX "$D/go2rtc.pid")"; check "a8: no tmp" no "$(EX "$(PWF).tmp")"
# R22: a run killed (here: the generator fails) after the new password's mv and before the D3 echo keeps the notice
# pending; the next start prints it once, the one after does not.
runcase r1 STUB_GEN_FAIL=1
check "r1: rc non-zero" yes "$([ "$(RC r1)" != 0 ] && echo yes || echo no)"; check "r1: password created" yes "$(EX "$(PWF)")"
check "r1: no D3" 0 "$(grep -c "$D3" "$T/r1.out")"; check "r1: D3 pending flag present" yes "$(EX "$D/rtsp-d3.pending")"
check "r1: no go2rtc.pid" no "$(EX "$D/go2rtc.pid")"
KEEP=r1 runcase r2
check "r2: rc 0" 0 "$(RC r2)"; check "r2: no pw call (password kept)" 0 "$(NPW)"
check "r2: D3 once" 1 "$(grep -c "$D3" "$T/r2.out")"; check "r2: D3 pending flag gone" no "$(EX "$D/rtsp-d3.pending")"
KEEP=r1 runcase r3
check "r3: rc 0" 0 "$(RC r3)"; check "r3: no D3" 0 "$(grep -c "$D3" "$T/r3.out")"
runcase m1 STUB_ACCESS=loopback
check "m1: rc 0" 0 "$(RC m1)"; check "m1: cred dir 700 (SF4)" 700 "$(stat -c %a "$C/credentials")"
check "m1: no password file" no "$(EX "$(PWF)")"; check "m1: applied" loopback "$(cat "$D/rtsp-access.applied")"
check "m1: starting stamp loopback (R25)" loopback "$(cat "$D/rtsp-access.starting" 2>/dev/null)"
check "m1: gen option" "--rtsp-access=loopback" "$(sed -n 3p "$D/gen.argv")"
runcase m2 STUB_ACCESS=open
check "m2: rc 0" 0 "$(RC m2)"; check "m2: cred dir 700 (SF4)" 700 "$(stat -c %a "$C/credentials")"
check "m2: no password file" no "$(EX "$(PWF)")"; check "m2: applied" open "$(cat "$D/rtsp-access.applied")"
check "m2: gen option" "--rtsp-access=open" "$(sed -n 3p "$D/gen.argv")"
# W-25 Task 12; A3 m7: fail toward video.
runcase w1 STUB_AUDIO=cam1
check "audio on: 3 options + 5 args" 9 "$(sed -n 1p "$D/gen.argv")"
check "audio on: the option after --marker-dir" "--ezviz-audio=cam1" "$(sed -n 5p "$D/gen.argv")"
runcase w2 STUB_AUDIO_FAIL=1
check "audiokeys fails: go2rtc-run still exits 0 (A3 m7)" 0 "$(RC w2)"
check "audiokeys fails: go2rtc started" 1 "$(grep -c '^GO2RTC-LINE$' "$T/w2.out")"
check "audiokeys fails: one line" 1 "$(grep -c '^go2rtc-run: ezviz audio switch unreadable; every ezviz camera starts video only$' "$T/w2.out")"
check "audiokeys fails: no option, today's argv" 8 "$(sed -n 1p "$D/gen.argv")"
check "audiokeys fails: its stderr is not in the log" 0 "$(grep -c Traceback "$T/w2.out")"
runcase w3 STUB_AUDIO='cam1;x'
check "a malformed answer: video only, one line" 1 "$(grep -c '^go2rtc-run: ezviz audio switch unreadable' "$T/w3.out")"
check "a malformed answer: no option, today's argv (8 words, as w2)" 8 "$(sed -n 1p "$D/gen.argv")"
runcase m3 STUB_ACCESS=bogus
check "m3: rc 1" 1 "$(RC m3)"; check "m3: message" 1 "$(grep -cF 'go2rtc-run: ERROR rtsp.access is not auth|loopback|open; refusing to start' "$T/m3.out")"
check "m3: no go2rtc.pid" no "$(EX "$D/go2rtc.pid")"; check "m3: no gen.argv" no "$(EX "$D/gen.argv")"
check "m3: no starting stamp for an invalid mode" no "$(EX "$D/rtsp-access.starting")"
runcase m4
check "m4: gen option auth" "--rtsp-access=auth" "$(sed -n 3p "$D/gen.argv")"
exit "$fail"
