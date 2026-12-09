#!/usr/bin/env bash
# w16.mutate.sh: mutation check for the W-16 suites. Each mutant breaks one decision in a scratch copy of the
# tree; the named suites, run in that copy, must go red. Not a *.test.sh: run by hand, by the executor and by
# reviewers.   bash tests/w16.mutate.sh   # exit 0 iff every mutant is killed
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
REPO=$PWD; M=$(mktemp -d); trap 'rm -rf "${M:?}"' EXIT
export W16_E2E_REQUIRED=1   # the real-go2rtc suite must run, never SKIP, under mutation
PATHS=(spike/bin spike/config spike/ezviz snap tests README.md)   # README.md: rtsp-credentials.test.sh checks the docs (T9)
mkdir -p "$M/base"; (cd "$REPO" && cp -a --parents "${PATHS[@]}" "$M/base/")
bad=0
suite() { # suite DIR NAME: run one suite in DIR, exit status of the suite
  case "$2" in
    gen)   (cd "$1" && python3 -m unittest discover -s tests -p 'test_go2rtc_config_gen.py') ;;
    *)     (cd "$1" && bash "tests/$2.test.sh") ;;
  esac
}
for s in gen go2rtc-run lib-rtsp-probe lib-rtsp-settle go2rtc-auth configure-rtsp rtsp-credentials lib-rtsp-v12; do suite "$M/base" "$s" > "$M/out" 2>&1 || { echo "BASELINE RED: $s"; cat "$M/out"; exit 1; }; done
mutate() { # NAME FILE PERL-SUBSTITUTION SUITE...
  local name=$1 file=$2 sub=$3; shift 3
  local W="$M/w"; rm -rf "${W:?}"; cp -a "$M/base" "$W"
  perl -0pi -e "$sub" "$W/$file"
  if cmp -s "$M/base/$file" "$W/$file"; then echo "NOT APPLIED - $name"; bad=1; return; fi
  local s; for s in "$@"; do
    if ! suite "$W" "$s" > "$M/out" 2>&1; then echo "killed      - $name (by $s)"; return; fi
  done
  echo "SURVIVED    - $name"; bad=1
}
G=spike/bin/go2rtc-config-gen.py
mutate "G1 validity tests the username only"   $G 's/for key, value in \(\("rtsp\.username", username\), \("rtsp\.password", password\)\)/for key, value in (("rtsp.username", username),)/' gen
mutate "G2 placeholder unquoted"               $G 's/QuotedStr\(SNAP_RTSP_PASSWORD_REF\)/SNAP_RTSP_PASSWORD_REF/; s/    quote_refs\(cfg\)\n//' gen   # R34: quote_refs quotes it too
mutate "G3 loopback force dropped"             $G 's/rtsp\["listen"\] = FORCED_RTSP_LOOPBACK_LISTEN/pass/' gen
mutate "G4 FRIGATE placeholder accepted"       $G 's/FRIGATE_PLACEHOLDER_RE\.fullmatch\(value\)/False/' gen
mutate "G5 invalid kept in open"               $G 's/for key in \("username", "password"\): rtsp\.pop\(key, None\)  # D7 open: drop invalid/pass  # D7 open: drop invalid/' gen
mutate "G6 username through \${}"              $G 's/rtsp\["username"\] = SNAP_RTSP_USERNAME/rtsp["username"] = QuotedStr("\${GO2RTC_RTSP_USERNAME}")/' gen
mutate "G7 scope from the mode"                $G 's/scope = listen_scope\(rtsp\.get\("listen"\)\)/scope = "loopback" if mode == "loopback" else "lan"/' gen
mutate "G8 snap credential beats valid operator" $G 's/(if not problems and has_op:)/if False:/' gen
mutate "G9 whitespace password valid"          $G 's/value\.strip\(\) == ""/value == ""/' gen
mutate "G10 empty-default reference valid"     $G 's/EMPTY_DEFAULT_REF_RE\.fullmatch\(value\)/False/' gen
mutate "G11 default mode open"                 $G 's/DEFAULT_RTSP_ACCESS = "auth"/DEFAULT_RTSP_ACCESS = "open"/' gen
mutate "G12 default marker dir not the output dir" $G 's/marker_dir = os\.path\.dirname\(output_path\)/marker_dir = "."/' gen
R=spike/bin/go2rtc-run
mutate "R1 -s instead of the non-whitespace test" spike/bin/lib-rtsp.sh 's/grep -q \x27\[\^\[:space:\]\]\x27 "\$1"/[ -s "\$1" ]/' go2rtc-run gen
mutate "R2 no D6 check"                $R 's/    rtsp_pw_usable "\$PW_FILE" \|\| cred_fail   # D6: fail closed\n//' go2rtc-run
mutate "R3 regenerate on every start"  $R 's/if \[ ! -e "\$PW_FILE" \] \|\| \{ \[ -f "\$PW_FILE" \] && rtsp_pw_blank "\$PW_FILE"; \}; then/if true; then/' go2rtc-run
mutate "R4 credentials dir only in auth (SF4)" $R 's/\{ mkdir -p "\$CRED_DIR" && chmod 0700 "\$CRED_DIR"; \} \|\| cred_fail\n/[ "\$MODE" != auth ] || { mkdir -p "\$CRED_DIR" \&\& chmod 0700 "\$CRED_DIR"; } || cred_fail\n/' go2rtc-run
mutate "R5 notice ignores the scope"   $R 's/\[ "\$SCOPE" = lan \] && //' go2rtc-run
mutate "R6 CREDENTIALS_DIRECTORY not exported" $R 's/export CREDENTIALS_DIRECTORY="\$CRED_DIR"\n//' go2rtc-run
mutate "R7 applied written before the D6 check" $R 's/(\{ mkdir -p "\$CRED_DIR" && chmod 0700 "\$CRED_DIR"; \} \|\| cred_fail\n)/$1printf \x27%s\\n\x27 "\$MODE" > "\$SNAP_DATA\/rtsp-access.applied"\n/' go2rtc-run
mutate "R8 bad mode accepted"          $R 's/rtsp_access_valid "\$MODE" \|\|/true ||/' go2rtc-run
mutate "R9 directory overwritten"      $R 's/\{ \[ -f "\$PW_FILE" \] && rtsp_pw_blank "\$PW_FILE"; \}/rtsp_pw_blank "\$PW_FILE"/' go2rtc-run
P=tests/lib-rtsp-probe.sh
mutate "P1 probe drops the token"            $P 's/hdr="Authorization: Basic/hdr="X-Ignored: Basic/' lib-rtsp-probe
mutate "P2 loopback accepted as LAN address" $P 's/\x27\x27\|127\.\*\) return 1/\x27\x27) return 1/' lib-rtsp-probe
mutate "P3 refused reported as noanswer"     $P 's/3\) printf refused/3) printf noanswer/' lib-rtsp-probe
mutate "E-G6 username through \${} (V14)"    $G 's/rtsp\["username"\] = SNAP_RTSP_USERNAME/rtsp["username"] = QuotedStr("\${GO2RTC_RTSP_USERNAME}")/' go2rtc-auth
mutate "E-G12 no snap password written"      $G 's/rtsp\["password"\] = QuotedStr\(SNAP_RTSP_PASSWORD_REF\)/pass/' go2rtc-auth
H=snap/hooks/configure
mutate "H1 restart on every set"     $H 's/\{ \[ "\$W" = "\$S" \] && \[ "\$S" = "\$A" \]; \} \|\| snapctl/snapctl/; s/\[ "\$W" = "\$A" \] \|\| snapctl/snapctl/' configure-rtsp
mutate "H2 never restart on change"  $H 's/\{ \[ "\$W" = "\$S" \] && \[ "\$S" = "\$A" \]; \} \|\| snapctl restart frigate\.go2rtc/: || true/; s/\[ "\$W" = "\$A" \] \|\| snapctl restart frigate\.go2rtc/: || true/' configure-rtsp
mutate "H3 no validation"            $H 's/\|\| rtsp_access_valid "\$R" \|\| fail/|| true || fail/' configure-rtsp
mutate "H4 unset compared as open"   $H 's/\$\{R:-\$RTSP_ACCESS_DEFAULT\}/\${R:-open}/' configure-rtsp
mutate "H5 no first-start restart"   $H 's/elif snapctl services/elif false \&\& snapctl services/' configure-rtsp
C=spike/bin/rtsp-credentials
mutate "C1 loopback scope not recognised" $C 's/  loopback\) echo "RTSP is bound/  loopbackX) echo "RTSP is bound/' rtsp-credentials
mutate "C2 non-root allowed"            $C 's/\[ "\$\(id -u\)" -eq 0 \] \|\|/true ||/' rtsp-credentials
mutate "C3 missing markers exit 0"      $C 's/go2rtc has not started on this revision" >&2; exit 1/go2rtc has not started on this revision" >&2; exit 0/' rtsp-credentials
mutate "C4 an unusable file is printed"  $C 's/if ! rtsp_pw_usable "\$PWF"; then/if false; then/' rtsp-credentials   # R31-I2: replaces "CR kept" (a CR now fails the rule)
V=tests/lib-rtsp-v12.sh
mutate "V1 SF4: PRE-W16 is a hard FAIL"   $V 's/printf \x27SKIP\\trtsp V12: PRE-W16/printf \x27FAIL\\trtsp V12: PRE-W16/' lib-rtsp-v12
mutate "V2 revert not caught"             $V 's/printf \x27FAIL\\trtsp V12: pre-W-16 after revert \(markers missing/printf \x27SKIP\\trtsp V12: pre-W-16 after revert (markers missing/' lib-rtsp-v12
mutate "V3 never-started not caught"      $V 's/printf \x27FAIL\\trtsp V12: go2rtc never started/printf \x27SKIP\\trtsp V12: go2rtc never started/' lib-rtsp-v12
mutate "V4 loopback scope accepts 401"    $V 's/loopback\/\*\/refused\/\*\|off\/\*\/refused\/\*\)/loopback\/*\/refused\/*|off\/*\/refused\/*|loopback\/*\/401\/*)/' lib-rtsp-v12
mutate "V5 lan accepts 200"               $V 's/lan\/snap\/401\/\*\|lan\/operator\/401\/\*\)/lan\/snap\/401\/*|lan\/operator\/401\/*|lan\/snap\/200\/*)/' lib-rtsp-v12
mutate "V6 any anonymous LAN is OPEN"     $V 's/lan\/none\/\*\/open\)/lan\/none\/*)/' lib-rtsp-v12
mutate "V7 stale markers accepted"        $V 's/if \[ "\$app" = 0 \]; then printf/if false; then printf/' lib-rtsp-v12
# T7 review (R16): rtsp_settle / rtsp_retry, killed by the hermetic stub suite.
mutate "ST1 settle: OLDPID guard dropped"      $P 's/ \|\| \[ "\$pid" = "\$old" \]//' lib-rtsp-settle
mutate "ST2 settle: active match loosened"     $P 's/grep \x27 active\x27/grep \x27active\x27/' lib-rtsp-settle
mutate "ST3 settle: port anchor dropped"       $P 's/grep \x27:8554 \x27 >\/dev\/null; then/grep \x27:8554\x27 >\/dev\/null; then/' lib-rtsp-settle
mutate "ST4 settle: MainPID 0 accepted"        $P 's/ \|\| \[ "\$pid" = 0 \]//' lib-rtsp-settle
mutate "ST5 retry: retries a 401"              $P 's/404\|noanswer\)/404|noanswer|401)/' lib-rtsp-settle
mutate "ST6 retry: one try only"               $P 's/for i in 1 2 3; do/for i in 1; do/' lib-rtsp-settle
# W-16 final review: R22 (D3 pending flag) and R25 (starting stamp, the hook's redundant restart).
mutate "R10 D3 pending flag ignored"            $R 's/if \[ -e "\$SNAP_DATA\/rtsp-d3\.pending" \]; then/if false; then/' go2rtc-run
mutate "R11 starting stamp not written"         $R 's/printf \x27%s\\n\x27 "\$MODE" > "\$SNAP_DATA\/rtsp-access\.starting"\n//' go2rtc-run
mutate "H6 hook ignores the starting stamp"     $H 's/if \[ -n "\$S" \]; then/if false; then/' configure-rtsp
# W-16 fix wave 2 (I1): a stale applied marker must not skip a restart while a start is in flight.
mutate "H7 hook prefers applied over starting"  $H 's/if \[ -n "\$S" \]; then/if [ -n "\$S" ] && [ -z "\$A" ]; then/' configure-rtsp
mutate "H8 hook ignores starting != applied"    $H 's/\{ \[ "\$W" = "\$S" \] && \[ "\$S" = "\$A" \]; \}/[ "\$W" = "\$S" ]/' configure-rtsp
# W-16 fix wave 2 (I2, R31): a credential file that breaks go2rtc's YAML must make go2rtc-run fail closed.
L=spike/bin/lib-rtsp.sh
mutate "I2-1 accept any non-empty file"         $L 's/rtsp_pw_usable\(\) \{ rtsp_cred_ok "\$1" 16; \}/rtsp_pw_usable() { [ -f "\$1" ] \&\& [ -r "\$1" ] \&\& grep -q \x27[^[:space:]]\x27 "\$1"; }/' go2rtc-run
mutate "I2-2 operator refs not checked"         $R 's/if \[ -n "\$REF" \] && \[ -e "\$CRED_DIR\/\$REF" \] && ! rtsp_cred_ok/if false \&\& ! rtsp_cred_ok/' go2rtc-run
mutate "I2-3 operator ref unquoted"             $G 's/    quote_refs\(cfg\)\n/    quote_refs({k: v for k, v in cfg.items() if k != "rtsp"})\n/' gen   # R34 moved I2d into quote_refs
mutate "I2-4 min length 1 for the snap password" $L 's/rtsp_cred_ok "\$1" 16/rtsp_cred_ok "\$1" 1/' go2rtc-run
mutate "I2-5 ref default part kept in the name" $R 's/\*\) REF=\$\{REF%%:\*\} ;;/*) ;;/' go2rtc-run
mutate "I2-6 second line accepted"              $L 's/\[ "\$\(grep -ac \x27\x27 "\$1"\)" = 1 \] && //' go2rtc-run
mutate "I2-7 invalid file told to restart"      $C 's/if \[ -f "\$PWF" \] && ! rtsp_pw_blank "\$PWF"; then/if false; then/' rtsp-credentials
# W-16 fix wave 2, FW3 fix round 1 (R32-R36) and the FW1 follow-up (H9).
mutate "R32 scan line by line"                  $R 's/tr \x27\\n\x27 \x27 \x27 < "\$SNAP_DATA\/go2rtc\.yaml" \| grep -o (\x27[^\x27]*\x27)/grep -o $1 "\$SNAP_DATA\/go2rtc.yaml"/' go2rtc-run
mutate "R33 env values not checked"             $G 's/if name in env and not/if False and not/' gen
mutate "R34 only rtsp creds quoted"             $G 's/    quote_refs\(cfg\)\n/    quote_refs(cfg["rtsp"])\n/' gen
mutate "R35 path-shaped name accepted"          $R 's/case "\$REF" in \*\/\*\)/case "\$REF" in NEVER)/' go2rtc-run
mutate "R36a only the first reference checked" $R 's/(grep -o \x27[^\x27]*\x27)\)/$1 | head -1)/' go2rtc-run
mutate "R36b -f instead of -e (directory skipped)" $R 's/\[ -e "\$CRED_DIR\/\$REF" \]/[ -f "\$CRED_DIR\/\$REF" ]/' go2rtc-run
mutate "R36c name cut at the last colon"        $R 's/REF=\$\{REF%%:\*\}/REF=\${REF%:*}/' go2rtc-run
mutate "R36d leading colon split like any other" $R 's/""\|:\*\) ;;/"") ;;/' go2rtc-run
mutate "H9 hook skips when starting == applied, ignoring requested" $H 's/\[ "\$W" = "\$S" \] &&/true \&\&/' configure-rtsp
# FW3 fix round 3 (R39, R40): the env: check reads the text go2rtc reads, keys included.
# R45: a tree walk instead of the text scan (R39). Killed by the name the dump escapes (test_r45).
mutate "R33 walks the parsed config"            $G 's/sorted\(ref_names\(text\)\)/sorted((lambda f: f(f, cfg))(lambda f, n: set().union(*(f(f, x) for x in (list(n) + list(n.values()) if isinstance(n, dict) else n))) if isinstance(n, (dict, list)) else ref_names(n) if isinstance(n, str) else set()))/' gen
# "R40 a whole-key reference not scanned" (round 3) is gone. It hid lines of the text that start with a bare "${...}": and no
# accepted text has one: a str that holds a reference is double-quoted wherever it is a value (R34; in tuples too since R46),
# where an inner quote is written \", and it is refused where it is a key (R43).
# FW3 fix round 4 (R41): a reference must lie inside one scalar of the text go2rtc reads.
mutate "R41 structural check skipped"           $G 's/if not refs_keep_structure\(text, cfg\):/if False:/' gen
mutate "R41 parse success only, no comparison"  $G 's/return repr\(_r41_shape\(got, False\)\) == repr\(_r41_shape\(cfg, True\)\)/return True/' gen
mutate "R41 a parse failure accepted"           $G 's/(    except \(yaml\.YAMLError, ValueError\):.*\n        return) False\n    return repr/$1 True\n    return repr/' gen
# "R41 mappings loaded as dicts" (round 4) is gone: its case was two whole-key references in one mapping, which R43 refuses.
mutate "E-R41 structural check skipped (real go2rtc-run)" $G 's/if not refs_keep_structure\(text, cfg\):/if False:/' go2rtc-auth
# FW3 fix round 5 (R43, R44): no reference in a mapping key or set member; env: keys are strings.
mutate "R43 reference keys accepted"            $G 's/    if key_has_ref\(cfg\):/    if False:/' gen
mutate "R43 set members not checked"            $G 's/        return any\(key_has_ref\(v, True\) for v in node\)/        return False/' gen
mutate "R43 only top-level keys checked"        $G 's/key_has_ref\(k, True\) or key_has_ref\(v, key\) for k, v in node\.items\(\)/key_has_ref(k, True) for k in node/' gen
mutate "R44 non-string env keys accepted"       $G 's/        if not isinstance\(name, str\):\n/        if False:\n/' gen
mutate "E-R43 reference keys accepted (real go2rtc-run)" $G 's/    if key_has_ref\(cfg\):/    if False:/' go2rtc-auth
# FW3 post-cap fix (R46): references in !!omap / !!pairs tuples are quoted; R41's token refuses any unquoted reference.
mutate "R46 tuples not walked"                  $G 's/        if isinstance\(v, tuple\):\n            v = node\[k\] = list\(v\)\n//' gen
mutate "R46 token without YAML-special characters" $G 's/R41_TOKEN = "R41: [^"]*"/R41_TOKEN = "R41ref"/' gen
mutate "E-R46 tuples not walked (real go2rtc-run)" $G 's/        if isinstance\(v, tuple\):\n            v = node\[k\] = list\(v\)\n//' go2rtc-auth
# FW2 (m6): the hermetic go2rtc-run test runs go2rtc-run's real generator, so a weakened generator is killed there.
mutate "X7 password only 4 random bytes"        $R 's/token_urlsafe\(24\)/token_urlsafe(4)/' go2rtc-run
mutate "X7b password with a trailing newline"   $R 's/sys\.stdout\.write\(secrets\.token_urlsafe\(24\)\)/print(secrets.token_urlsafe(24))/' go2rtc-run
mutate "X7c constant password"                  $R 's/secrets\.token_urlsafe\(24\)/"QZCONSTANTPW0123456789abcdefghij"/' go2rtc-run
exit "$bad"
