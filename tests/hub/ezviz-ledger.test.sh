#!/usr/bin/env bash
# shellcheck disable=SC2016  # PRE strings are single-quoted on purpose: run() evals them with its own $T and $n
# tests/hub/ezviz-ledger.sh against a fake hub: the stub ssh runs the remote command with /var/snap/frigate/common
# mapped to $STUB_ST/common (fixtures/ledger-responder.sh). Fixture ledgers only; no camera value exists anywhere.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; fail=0; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
FX=$PWD/tests/hub/fixtures; E=1794000000
L() { printf '{"t":%s,"ev":"%s","dur":null}\n' "$(( E + $1 ))" "$2"; }   # L <offset s> <ev>
run() {  # run NAME -- args; PRE seeds $T/$n/st/common/ezviz/state
  local n=$1; shift; [ "$1" = -- ] && shift
  mkdir -p "$T/$n/st/common/ezviz/state"; : > "$T/$n/st/log"; : > "$T/$n/st/cmds"; [ -n "${PRE:-}" ] && eval "$PRE"
  env STUB_ST="$T/$n/st" STUB_RESPONDER="$FX/ledger-responder.sh" M7C_SSH="$FX/stub/ssh" M7C_HUB_SOCK=/run/test/m7c.sock \
    M7C_HUB_TARGET=hub-test timeout 30 bash tests/hub/ezviz-ledger.sh "$@" > "$T/$n.out" 2>&1; echo $? > "$T/$n.rc"
}
rc() { cat "$T/$1.rc"; }; O() { cat "$T/$1.out"; }; S='$T/$n/st/common/ezviz/state'; LJ='$T/$n/st/common/ezviz'
PRE="{ L 0 attempt; L 2 login_ok; L 9 published; L 3000 stop; L 3010 attempt; L 3012 login_ok; L 3020 published; } > $S/cam1.ledger; { L 0 attempt; L 1 net_fail; L 100 attempt; L 102 login_ok; L 110 published; } > $S/cam2.ledger" run a -- --since $((E + 3005))
check "two healthy ledgers: exit 0" 0 "$(rc a)"
check "cam1 line" "ledger cam1: attempts=2 login_ok=2 published=2 ends=stop:1 open=P3 latched=0 max_attempts_any_60min=2 attempts_since=1 login_ok_since=1 last=published@2026-11-06T22:10:20Z audio_last=- audio_since=none:1 logouts_since=- aud_since=-" "$(O a | head -n 1)"
check "cam2 line" "ledger cam2: attempts=2 login_ok=1 published=1 ends=net_fail:1 open=P3 latched=0 max_attempts_any_60min=2 attempts_since=0 login_ok_since=0 last=published@2026-11-06T21:21:50Z audio_last=- audio_since=- logouts_since=- aud_since=-" "$(O a | grep '^ledger cam2:')"
check "the last line is the limits line (no file: the default ceiling)" "limits logins_per_hour=60 source=default" "$(O a | tail -n 1)"
check "one remote command, and it reads limits.json" "1 1" "$(grep -c 'ezviz/limits.json' "$T/a/st/cmds") $(wc -l < "$T/a/st/cmds")"
F4="{ L 0 attempt; L 1 net_fail; L 61 attempt; L 62 net_fail; L 400 attempt; L 401 net_fail; L 3599 attempt; } > $S/cam1.ledger"
PRE="$F4; mkdir -p $LJ; printf '{\"logins_per_hour\": 3}\n' > $LJ/limits.json" run b --
check "4 attempts inside one rolling hour, hub ceiling 3: exit 1" 1 "$(rc b)"; check "says 4" 1 "$(O b | grep -c 'max_attempts_any_60min=4')"
check "limits line: 3 from the file" 1 "$(O b | grep -c '^limits logins_per_hour=3 source=file$')"
PRE="$F4; mkdir -p $LJ; printf '{\"logins_per_hour\": 4}\n' > $LJ/limits.json" run b4 --
check "the same ledger, hub ceiling 4: exit 0" 0 "$(rc b4)"
PRE="$F4" run b60 --
check "the same ledger, no limits file: exit 0 (default 60)" 0 "$(rc b60)"
PRE="$F4; mkdir -p $LJ; printf 'true\n' > $LJ/limits.json" run inv --
check "the same ledger, invalid limits file: exit 1, ceiling 3" "1 1" "$(rc inv) $(O inv | grep -c '^limits logins_per_hour=3 source=invalid$')"
PRE="$F4; mkdir -p $LJ; printf '{\"logins_per_hour\": 3}' > $LJ/limits.json" run nn --
check "a limits file without a trailing newline: ceiling 3 from the file, exit 1" "1 1" "$(rc nn) $(O nn | grep -c '^limits logins_per_hour=3 source=file$')"
PRE="$F4; mkdir -p $LJ; : > $LJ/limits.json" run em --
check "an empty limits file: invalid, ceiling 3, exit 1" "1 1" "$(rc em) $(O em | grep -c '^limits logins_per_hour=3 source=invalid$')"
PRE="$F4; mkdir -p $LJ; printf '== end\n' > $LJ/limits.json" run mh --
check "a limits file that holds '== end': malformed answer, no counts, exit 1" "1 0" "$(rc mh) $(O mh | grep -c '^ledger ')"
PRE="{ L 0 attempt; L 1 auth_fail; L 1 latch; } > $S/cam1.ledger; : > $S/cam1.latch" run c --
check "latched: exit 1" 1 "$(rc c)"; check "latched=1" 1 "$(O c | grep -c 'ledger cam1: .*latched=1')"
PRE="{ L 0 attempt; echo garbage; L 9 stop; } > $S/cam1.ledger" run d --
check "damaged middle line: exit 1, says damaged" "1 ledger cam1: damaged" "$(rc d) $(O d | head -n 1)"
PRE="{ L 0 attempt; L 2 login_ok; printf '{\"t\":'; } > $S/cam1.ledger" run e --
check "torn last line ignored: exit 0" 0 "$(rc e)"; check "torn: last is login_ok" 1 "$(O e | grep -c 'last=login_ok@')"
PRE='touch "$T/$n/st/gone"' run f --; check "master gone: exit 3" 3 "$(rc f)"
run g -- --since x; check "bad --since: exit 2" 2 "$(rc g)"
# --- controller rulings C5, R2-N6, C7: the remote loop only fetches bytes; the laptop parses them with the repo's
# own ezviz_source.ledger.parse and decides latched with policy.decide (no second parser) ---
# recs NAME CAM: "<records> <last ev>" summed from the printed counts (fixtures hold only counted event names)
recs() { O "$1" | awk -v c="$2:" '$1 == "ledger" && $2 == c { n = 0; last = ""
  for (i = 3; i <= NF; i++) { split($i, kv, "=")
    if (kv[1] == "attempts" || kv[1] == "login_ok" || kv[1] == "published") n += kv[2]
    if (kv[1] == "ends" && kv[2] != "-") { m = split(kv[2], e, ","); for (j = 1; j <= m; j++) { split(e[j], q, ":"); n += q[2] } }
    if (kv[1] == "last") { split(kv[2], l, "@"); last = l[1] } }
  print n, last }'; }
PRE="{ L 0 attempt; L 2 login_ok; printf '{\"t\":'; } > $S/cam1.ledger; { L 0 attempt; L 2 login_ok; L 9 published; } > $S/cam2.ledger" run t --
check "C5: torn cam1 and healthy cam2: exit 0" 0 "$(rc t)"
check "C5: cam1 parsed with the torn line dropped" 1 "$(O t | grep -c '^ledger cam1: attempts=1 login_ok=1 published=0 .*last=login_ok@2026-11-06T21:20:02Z audio_last=- audio_since=- logouts_since=- aud_since=-$')"
check "C5: cam2 present and correct" "ledger cam2: attempts=1 login_ok=1 published=1 ends=- open=P3 latched=0 max_attempts_any_60min=1 attempts_since=1 login_ok_since=1 last=published@2026-11-06T21:20:09Z audio_last=- audio_since=none:1 logouts_since=- aud_since=-" "$(O t | grep '^ledger cam2:')"
PRE="{ L 0 attempt; L 2 login_ok; L 9 published; L 70 stop; L 200 attempt; L 201 net_fail; } > $S/cam1.ledger" run lc --
loc=$(python3 -I -B -c 'import sys; sys.path.insert(0, sys.argv[1]); from ezviz_source.ledger import parse
r = parse(open(sys.argv[2], "rb").read()); print(len(r), r[-1]["ev"])' spike/ezviz "$T/lc/st/common/ezviz/state/cam1.ledger")
check "a complete last line: the same records as a local ledger.parse of the file" "6 net_fail 6 net_fail" "$loc $(recs lc cam1)"
PRE="{ L 0 attempt; L 2 login_ok; printf '{\"t\":2,\"ev\":\n'; } > $S/cam1.ledger" run tn --
check "a torn last line that kept its newline (C7) is still the torn last line, not damage: exit 0" 0 "$(rc tn)"
check "C7 shape: the records before it are kept" "2 login_ok" "$(recs tn cam1)"
PRE="{ L 0 attempt; L 2 login_ok; L 5 session_end; L 100 attempt; L 102 login_ok; L 105 session_end; L 400 attempt; L 402 login_ok; L 405 session_end; } > $S/cam1.ledger" run n6 --
check "R2-N6: three P2 ends and no latch file: exit 0 (W-33 D2: no latch row)" 0 "$(rc n6)"
check "R2-N6: latched=0 (policy.decide, W-33 D2)" 1 "$(O n6 | grep -c '^ledger cam1: .*latched=0 ')"
check "R2-N6: the fixture has no latch file" 1 "$([ -e "$T/n6/st/common/ezviz/state/cam1.latch" ] && echo 0 || echo 1)"
PRE="{ L 0 attempt; echo '{\"t\":5}'; L 9 stop; } > $S/cam1.ledger; { L 0 attempt; L 2 login_ok; } > $S/cam2.ledger" run d2 --
check "mid-file bad record: cam1 damaged, exit 1" "1 ledger cam1: damaged" "$(rc d2) $(O d2 | head -n 1)"
check "a damaged cam1 does not hide cam2" 1 "$(O d2 | grep -c '^ledger cam2: attempts=1 login_ok=1 ')"
# m1: the open session's phase (policy.phase_of_open_session); two P2 ends + an open P2 do not latch (W-33 D2)
PRE="{ L 0 attempt; L 2 login_ok; L 5 session_end; L 100 attempt; L 102 login_ok; L 105 start_timeout; L 400 attempt; L 402 login_ok; } > $S/cam1.ledger; { L 0 attempt; L 1 net_fail; } > $S/cam2.ledger" run op --
check "two P2 ends and an open P2: open=P2 latched=0, exit 0" "0 1" "$(rc op) $(O op | grep -c '^ledger cam1: .* open=P2 latched=0 ')"
check "no open session: open=-" 1 "$(O op | grep -c '^ledger cam2: .* open=- latched=0 ')"
PRE="{ L 0 attempt; echo '== cam2'; L 9 stop; } > $S/cam1.ledger" run m --
check "a ledger line that looks like a header: malformed answer, no counts, exit 1" "1 0" "$(rc m) $(O m | grep -c '^ledger ')"
# W-27 D8: an end that carries a why counts as <ev>+<why> next to the plain classes
LW() { printf '{"t":%s,"ev":"%s","dur":null,"why":%s}\n' "$(( E + $1 ))" "$2" "$3"; }   # LW <offset> <ev> <why json>
PRE="{ L 0 attempt; L 2 login_ok; L 9 published; LW 3000 output_end '\"stall\"'; L 3100 attempt; L 3102 login_ok; L 3110 published; } > $S/cam1.ledger" run w1 --
check "a stall is counted as output_end+stall" 1 "$(O w1 | grep -c 'ends=output_end+stall:1 ')"
PRE="{ L 0 attempt; L 2 login_ok; L 9 published; LW 3000 session_end 7; } > $S/cam1.ledger" run w2 --
check "a non-string why counts as the plain class, no crash (Review Focus 5)" "0 1" "$(rc w2) $(O w2 | grep -c 'ends=session_end:1 ')"
# W-37 §5.2: a cause why counts as <ev>+<why> like a watchdog's (W-27 D8, unchanged in ezviz-ledger.sh)
PRE="{ L 0 attempt; LW 4 net_fail '\"EHOSTUNREACH\"'; L 100 attempt; L 102 login_ok; L 109 published; LW 900 session_end '\"tmo\"'; } > $S/cam1.ledger" run w3 --
check "a cause why counts: net_fail+EHOSTUNREACH and session_end+tmo (W-37)" "0 1" "$(rc w3) $(O w3 | grep -c 'ends=net_fail+EHOSTUNREACH:1,session_end+tmo:1 ')"
# W-25 rev 4 (spec D21): the published record's audio field
LA() { printf '{"t":%s,"ev":"published","dur":null,"audio":"%s"}\n' "$(( E + $1 ))" "$2"; }   # LA <offset s> <audio>
PRE="{ L 0 attempt; L 2 login_ok; LA 9 off; L 3000 stop; L 3010 attempt; L 3012 login_ok; LA 3020 on; L 4000 stop; L 4100 attempt; L 4102 login_ok; LA 4110 silent; } > $S/cam1.ledger; { L 0 attempt; L 2 login_ok; L 9 published; } > $S/cam2.ledger" run au -- --since $((E + 3005))
check "audio: exit 0" 0 "$(rc au)"
check "audio: the last published says silent; since: on 1, silent 1 (the off one is older)" 1 "$(O au | grep -c '^ledger cam1: .* audio_last=silent audio_since=on:1,silent:1 logouts_since=- aud_since=-$')"
check "audio: a record without the field (an older helper) reads as -" 1 "$(O au | grep -c '^ledger cam2: .* audio_last=- audio_since=- logouts_since=- aud_since=-$')"
# W-34 D12: last= skips logout records; logouts_since= counts them by res; st is never printed
LO() { printf '{"t":%s,"ev":"logout","dur":0.05,"res":"%s","sent":1,"a":%s}\n' "$(( E + $1 ))" "$2" "$(( E + $3 ))"; }   # LO <offset> <res> <attempt offset>
LS() { printf '{"t":%s,"ev":"stop","dur":2991.0,"st":{"imp":180,"rsa":211,"hk":3,"c":[[430,6]],"pk":1890,"idr":1907,"out":2412,"fx":2990}}\n' "$(( E + $1 ))"; }
PRE="{ L 0 attempt; L 2 login_ok; L 9 published; LS 3000; LO 3001 ok 0; L 3060 attempt; L 3062 login_ok; L 3070 start_timeout; LO 3070 tmo 3060; L 3200 attempt; L 3202 login_ok; L 3210 published; L 3300 stop; LO 3301 nak 3200; } > $S/cam1.ledger; { L 0 attempt; L 2 login_ok; L 9 published; } > $S/cam2.ledger" run lo -- --since $((E + 3050))
check "logout: exit 0" 0 "$(rc lo)"
check "logout: last= is the session's end, not its logout; since: nak 1, tmo 1 (the ok one is older)" 1 "$(O lo | grep -c '^ledger cam1: attempts=3 login_ok=3 published=2 ends=start_timeout:1,stop:2 open=- .* last=stop@2026-11-06T22:15:00Z audio_last=- audio_since=none:1 logouts_since=nak:1,tmo:1 aud_since=-$')"
check "logout: st is not printed (no st key, no st value)" 0 "$(O lo | grep -cE '(^|[^a-z_])(st|imp|rsa|hk|c|pk|idr|out|fx)["'"'"']?[:=]|1890|2412')"
check "logout: a ledger without logouts reads -" 1 "$(O lo | grep -c '^ledger cam2: .* logouts_since=- aud_since=-$')"
PRE="{ L 0 attempt; L 2 login_ok; L 9 published; L 3000 stop; LO 3001 skip 0; L 3010 attempt; L 3012 login_ok; L 3020 published; L 3030 stop; LO 3031 zzz 3010; } > $S/cam1.ledger" run lk -- --since $E
check "logout skip/other: exit 0" 0 "$(rc lk)"
check "logout: skip has its own bucket, an unknown res is other" 1 "$(O lk | grep -c '^ledger cam1: .* last=stop@2026-11-06T22:10:30Z .* logouts_since=skip:1,other:1 aud_since=-$')"
# W-25 rev 9 (spec D28): the end records' aud, summed per camera since --since; never more than its six numbers
LD() { printf '{"t":%s,"ev":"stop","dur":1.0,"aud":{"skew_ms":%s,"anchor_ms":%s,"rebases":%s,"one":%s,"zero":%s,"windows":%s}}\n' "$(( E + $1 ))" "$2" "$3" "$4" "$5" "$6" "$7"; }   # LD <offset> skew anchor rebases one zero windows
PRE="{ L 0 attempt; L 2 login_ok; LA 9 on; LD 100 99 77 5 5 5 5; L 3010 attempt; L 3012 login_ok; LA 3020 on; LD 3100 -8 12 0 100 0 1; L 3200 attempt; L 3202 login_ok; LA 3210 on; LD 3300 40 3 1 200 0 2; L 3400 attempt; L 3402 login_ok; LA 3410 on; printf '{\"t\":%s,\"ev\":\"stop\",\"dur\":1.0,\"aud\":\"x\"}\n' \$(( E + 3500 )); printf '{\"t\":%s,\"ev\":\"stop\",\"dur\":1.0,\"aud\":{\"skew_ms\":1,\"anchor_ms\":1,\"rebases\":0,\"one\":0,\"zero\":0}}\n' \$(( E + 3510 )); printf '{\"t\":%s,\"ev\":\"stop\",\"dur\":1.0,\"aud\":{\"skew_ms\":1,\"anchor_ms\":1,\"rebases\":0,\"one\":0,\"zero\":\"0\",\"windows\":1}}\n' \$(( E + 3520 )); printf '{\"t\":%s,\"ev\":\"stop\",\"dur\":1.0,\"aud\":{\"skew_ms\":1,\"anchor_ms\":1,\"rebases\":0,\"one\":0,\"zero\":0,\"windows\":1,\"extra\":0}}\n' \$(( E + 3530 )); } > $S/cam1.ledger; { L 0 attempt; L 2 login_ok; LA 9 off; L 100 stop; } > $S/cam2.ledger" run ad -- --since $((E + 3005))
check "aud: exit 0" 0 "$(rc ad)"
check "aud: two sessions since, the older one left out; a string, a missing key, a string number and a seventh key (review M2: exactly the six) each counted as bad, never summed" 1 "$(O ad | grep -c '^ledger cam1: .* aud_since=n:2,anchor_ms_max:12,skew_ms:-8..40,rebases:1,one:300,zero:0,windows:3,bad:4$')"
check "aud: a switch-off ledger (no aud) reads -" 1 "$(O ad | grep -c '^ledger cam2: .* aud_since=-$')"
# W-38 §5.3: the causes line (at, net, vid since --since); the first line and the exit code are unchanged
LC() { printf '{"t":%s,"ev":"%s","dur":1.0,"why":"%s"%s}\n' "$(( E + $1 ))" "$2" "$3" "$4"; }   # LC <off> <ev> <why> <,extra json>
NET1=',"at":"media.read","net":{"ts":1,"lr":10000,"rtt":3,"rtx":0,"si":2000,"ooo":30},"vid":{"au":100,"idr":5,"kg":25000,"sk":3,"dr":1}'
NET0=',"net":{"ts":1,"lr":5,"rtt":3,"rtx":0,"si":1000,"ooo":900}'
PRE="{ L 0 attempt; L 2 login_ok; L 9 published; LC 500 session_end fin '$NET0'; L 1000 attempt; L 1002 login_ok; LC 1010 session_end rst ',\"at\":\"keyframe.read\"'; L 2000 attempt; L 2002 login_ok; L 2009 published; LC 2900 session_end tmo '$NET1'; L 3000 attempt; L 3002 login_ok; L 3009 published; printf '{\"t\":%s,\"ev\":\"net_fail\",\"dur\":1.0,\"at\":\"login\",\"net\":{\"ts\":2,\"lr\":9000,\"rtt\":3,\"rtx\":0,\"si\":3000,\"ooo\":60},\"vid\":{\"au\":50,\"idr\":2,\"kg\":100,\"sk\":4,\"dr\":2}}\n' \$(( E + 3050 )); printf '{\"t\":%s,\"ev\":\"stop\",\"dur\":1.0,\"net\":\"x\",\"vid\":{\"au\":1}}\n' \$(( E + 3100 )); } > $S/cam1.ledger; { L 0 attempt; L 2 login_ok; L 9 published; } > $S/cam2.ledger" run cz -- --since $((E + 1000))
check "causes: exit 0" 0 "$(rc cz)"
check "causes: cam1's line, the older net left out, a bad net and a bad vid counted" \
  "ledger cam1 causes: at_since=net_fail@login:1,session_end+rst@keyframe.read:1,session_end+tmo@media.read:1 net_since=n:2,ooo_pm:18,lr_ge9s:2,ts:1:1,ts:2:1,bad:1 vid_since=n:2,kg_ge20s:1,sk:7,dr:3,bad:1" \
  "$(O cz | grep '^ledger cam1 causes:')"
check "causes: right after the camera's first line" "ledger cam1 causes:" "$(O cz | sed -n 2p | cut -d' ' -f1-3)"
check "causes: a ledger without the fields reads -" "ledger cam2 causes: at_since=- net_since=- vid_since=-" "$(O cz | grep '^ledger cam2 causes:')"
check "causes: the old fixtures' first lines are unchanged (a)" 1 "$(O a | sed -n 1p | grep -c '^ledger cam1: attempts=2 ')"
# W-38 §5.3: a net or vid is summed only with exactly its keys, each an int: a bool and an extra key are bad (one at a
# time, so each rule stands alone); a kg of exactly 20000 is a 20 s gap
LN() { printf '{"t":%s,"ev":"session_end","dur":1.0,"net":{"ts":1,"lr":%s,"rtt":3,"rtx":0,"si":1000,"ooo":10%s},"vid":{"au":9,"idr":1,"kg":%s,"sk":%s,"dr":0%s}}\n' "$(( E + $1 ))" "$2" "$3" "$4" "$5" "$6"; }   # LN <off> <lr> <,extra net> <kg> <sk> <,extra vid>
PRE="{ L 0 attempt; L 2 login_ok; L 9 published; LN 100 5 '' 20000 1 ''; LN 200 true '' 19999 true ''; LN 300 5 ',\"x\":0' 19999 1 ',\"x\":0'; } > $S/cam1.ledger" run cv --
check "causes: a bool and a seventh key are bad, never summed; kg 20000 counts" \
  "ledger cam1 causes: at_since=- net_since=n:1,ooo_pm:10,lr_ge9s:0,ts:1:1,bad:2 vid_since=n:1,kg_ge20s:1,sk:1,dr:0,bad:2" \
  "$(O cv | grep '^ledger cam1 causes:')"
[ "$fail" = 0 ] && echo "ezviz-ledger.test: all ok" || echo "ezviz-ledger.test: FAILURES"
exit "$fail"
