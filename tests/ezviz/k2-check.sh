#!/usr/bin/env bash
set +x +o xtrace   # first: no trace of any value, even under `bash -x` or an inherited SHELLOPTS
# W-25 K2 check (spec 7.1, D16; plan Task 4 Step 5b) from the maintainer's laptop. TEST TOOLING: never in the snap.
#   k2-check.sh <cam1|cam2> <on|off> <sessions> <strict|silent-ok>     <sessions> REAL camera logins
# Inputs are make-config's (M7C_ENV_DIR), read by read_cameras; the camera files live in a mktemp -d directory (0700,
# files 0600) removed by an EXIT trap. State: $M7C_ENV_DIR/w23-probe-state, the laptop probe's, so the helper's own
# budget counts GB's probe login and every K2 login. Knob for tests: K2_PYTHON.
# The suite lock is the caller's: Task 4 holds it from before go2rtc stops on the hub until it starts (rev 5, I2).
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
say() { :; }
die() { echo "k2-check: error E$1: $2" >&2; exit "$1"; }
[ $# -eq 4 ] || die 2 "usage: k2-check.sh <cam1|cam2> <on|off> <sessions> <strict|silent-ok>"
case "$1" in cam1|cam2) ;; *) die 2 "one camera per run: cam1 or cam2" ;; esac
case "$2" in on|off) ;; *) die 2 "the switch is on or off" ;; esac
[[ "$3" =~ ^[1-9][0-9]?$ ]] || die 2 "sessions: 1-99"
case "$4" in strict|silent-ok) ;; *) die 2 "the last argument is strict or silent-ok" ;; esac
ENVD="${M7C_ENV_DIR:-$HOME/.local/state/m7c-hub}"; STATE="$ENVD/w23-probe-state"
IDS=(); IPS=(); PW=()
# shellcheck source=tests/hub/lib-cameras.sh
. "$HERE/../hub/lib-cameras.sh"
read_cameras
umask 077
TMPD=$(mktemp -d -p "${XDG_RUNTIME_DIR:-/tmp}") || die 2 "no temp directory"
trap 'rm -rf "$TMPD"' EXIT
CAMD="$TMPD/cams"; mkdir "$CAMD"; chmod 700 "$CAMD"
for i in 0 1; do
  printf 'host=%s\nport=8000\nserial=%s\nlogin=%s\n' "${IPS[$i]}" "${IDS[$i]}" "${PW[$i]}" > "$CAMD/cam$((i + 1)).conf"
  chmod 600 "$CAMD/cam$((i + 1)).conf"
done
mkdir -p "$STATE"; chmod 700 "$STATE"
export W23_VENV="${W23_VENV:-$HOME/.cache/frigate-w23/venv-probe}"
if [ -n "${K2_PYTHON:-}" ]; then PY=$K2_PYTHON; else PY=$(bash "$HERE/venv.sh") || die 2 "the venv could not be built"; fi
"$PY" -I -B "$HERE/k2_check.py" "$STATE" "$CAMD" "$1" "$2" "$3" "$4" & pid=$!
trap 'kill -TERM "$pid" 2>/dev/null; wait "$pid"; exit 143' TERM INT HUP
wait "$pid"
