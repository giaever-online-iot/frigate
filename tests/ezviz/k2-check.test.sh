#!/usr/bin/env bash
# tests/ezviz/k2-check.sh with SYNTHETIC inputs only (W-25 plan Task 12b): a synthetic env dir (TEST-NET addresses,
# made-up ids, canary codes, as probe-run.test.sh's) and a STUB k2_check.py that records its argv and the camera files
# it was given. No go2rtc, no ffmpeg, no camera; the real M7C_ENV_DIR and key file are never read.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1; fail=0; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
# probe-run.test.sh's synthetic values, taken from it so both tests share them: CA CB NC (canary codes), IP1 IP2
# (TEST-NET addresses), ID1 ID2 (made-up serials) and the CANARIES array
eval "$(grep -E '^(CA=|CANARIES=)' tests/ezviz/probe-run.test.sh)"
[ -n "${CA:-}" ] && [ "${#CANARIES[@]}" -ge 7 ] || { echo "FAIL - k2-check.test: probe-run.test.sh's values not found"; exit 1; }

TREE=$T/tree; mkdir -p "$TREE/tests/ezviz" "$TREE/tests/hub"
cp tests/ezviz/k2-check.sh "$TREE/tests/ezviz/"; cp tests/hub/lib-cameras.sh "$TREE/tests/hub/"
cat > "$TREE/tests/ezviz/k2_check.py" <<'STUB_END'
import os, signal, stat, sys, time
out = os.environ["STUB_OUT"]
open(out + "/argv", "w").write("\n".join(sys.argv[1:]) + "\n")
camdir = sys.argv[2]
open(out + "/camdir", "w").write(camdir + "\n")
with open(out + "/files", "w") as f:
    f.write("dir %o\n" % stat.S_IMODE(os.stat(camdir).st_mode))
    for name in sorted(os.listdir(camdir)):
        f.write("file %s %o\n" % (name, stat.S_IMODE(os.stat(camdir + "/" + name).st_mode)))
        f.write(open(camdir + "/" + name).read())
def term(*_):
    open(out + "/term", "w").write("TERM\n")
    sys.exit(143)
signal.signal(signal.SIGTERM, term)
open(out + "/pid", "w").write(str(os.getpid()))
time.sleep(float(os.environ.get("STUB_SLEEP", "0.2")))
print("k2-check %s: PASS switch=%s sessions=%s ok=%s" % (sys.argv[3], sys.argv[4], sys.argv[5], sys.argv[5]))
sys.exit(int(os.environ.get("STUB_RC", "0")))
STUB_END
printf 'command -v python3\n' > "$TREE/tests/ezviz/venv.sh"
K2=$TREE/tests/ezviz/k2-check.sh

mkenv() {  # synthetic env dir: pairs + env 0600, a CRLF key file (probe-run.test.sh's)
  local d=$1; mkdir -p "$d"
  printf '%s %s\r\n%s %s\r\n' "$ID1" "$IP1" "$ID2" "$IP2" > "$d/cameras.pairs"
  printf 'M7C_KEYFILE=%s\n' "$d/keys.yaml" > "$d/env"
  printf 'new:\r\n  common: %s\r\noriginal QR Code keys:\r\n  %s: %s\r\n  %s: %s\r\n' "$NC" "$ID1" "$CA" "$ID2" "$CB" > "$d/keys.yaml"
  chmod 600 "$d/cameras.pairs" "$d/env" "$d/keys.yaml"
}
envs() {  # envs NAME: the environment every run gets, one VAR=value per line
  printf '%s\n' TMPDIR="$T/$1/tmp" XDG_RUNTIME_DIR="$T/$1/tmp" STUB_OUT="$T/$1/out" M7C_ENV_DIR="$T/$1/envd" K2_PYTHON=python3
}
run() {  # run NAME [env...] -- args
  local n=$1; shift; local -a e=() base=(); while [ "$1" != -- ]; do e+=("$1"); shift; done; shift
  mkdir -p "$T/$n/out" "$T/$n/tmp"; [ -d "$T/$n/envd" ] || mkenv "$T/$n/envd"
  mapfile -t base < <(envs "$n")
  env "${base[@]}" "${e[@]}" timeout 60 bash "$K2" "$@" > "$T/$n.out" 2> "$T/$n.err"; echo $? > "$T/$n.rc"
}
rc() { cat "$T/$1.rc"; }
started() { [ -e "$T/$1/out/argv" ] && echo 1 || echo 0; }
noleak() {  # noleak NAME: no canary or TEST-NET mark in the script's output or the tool's argv
  local n=$1 c f
  for c in "${CANARIES[@]}"; do
    for f in "$T/$n.out" "$T/$n.err" "$T/$n/out/argv"; do
      [ -e "$f" ] || continue
      if grep -aqF -- "$c" "$f"; then check "$n: no '$c' in ${f##*/}" absent present; return; fi
    done
  done
  check "$n: no canary, host or serial in the output or the tool's argv" 0 0
}

# --- usage: refused before any camera file is written ---
for u in "u1 both on 5 strict" "u2 cam1 maybe 5 strict" "u3 cam1 on 0 strict" "u4 cam1 on 100 strict" \
         "u5 cam1 on 5 loose" "u6 cam1 on 5"; do
  read -r -a a <<< "$u"
  run "${a[0]}" -- "${a[@]:1}"
  check "usage ${a[*]:1}: exit 2, the tool never started, no camera file" "2 0 0" \
    "$(rc "${a[0]}") $(started "${a[0]}") $(find "$T/${a[0]}/tmp" -name '*.conf' | wc -l)"
done

# --- one run: the tool's arguments, the camera files, cleanup ---
run k1 -- cam1 on 5 silent-ok
check "k1: exit 0 (the tool's)" 0 "$(rc k1)"
check "k1: the tool gets state, cam, switch, sessions, mode" "$T/k1/envd/w23-probe-state|cam1|on|5|silent-ok" \
  "$(sed -n '1p;3,6p' "$T/k1/out/argv" | paste -sd'|')"
check "k1: camera dir 0700, files 0600" "dir 700 file cam1.conf 600 file cam2.conf 600" \
  "$(grep -E '^(dir|file)' "$T/k1/out/files" | paste -sd' ')"
check "k1: cam1.conf holds cam1's host and code" "host=$IP1 login=$CA" \
  "$(sed -n '/^file cam1.conf/,/^file cam2.conf/p' "$T/k1/out/files" | grep -E '^(host|login)=' | paste -sd' ')"
check "k1: the camera dir is gone after the run" 0 "$(find "$(cat "$T/k1/out/camdir")" 2>/dev/null | wc -l)"
check "k1: the state dir is 0700" 700 "$(stat -c %a "$T/k1/envd/w23-probe-state")"
noleak k1
run r1 STUB_RC=1 -- cam2 off 5 strict
check "r1: the tool's exit code passes through" 1 "$(rc r1)"

# --- TERM: passed on to the tool; the camera dir is still removed ---
mkdir -p "$T/tm/out" "$T/tm/tmp"; mkenv "$T/tm/envd"; mapfile -t base < <(envs tm)
env "${base[@]}" STUB_SLEEP=30 bash "$K2" cam1 on 5 strict > "$T/tm.out" 2>&1 & sp=$!
for _ in $(seq 100); do [ -s "$T/tm/out/pid" ] && break; sleep 0.1; done
kill -TERM "$sp"; wait "$sp"; echo $? > "$T/tm.rc"
check "TERM: the tool got it, the script exits 143, the camera dir is gone" "TERM 143 0" \
  "$(cat "$T/tm/out/term" 2>/dev/null) $(rc tm) $(find "$(cat "$T/tm/out/camdir")" 2>/dev/null | wc -l)"

[ "$fail" = 0 ] && echo "ok - k2-check.test" || echo "FAIL - k2-check.test"
[ "$fail" = 0 ]
