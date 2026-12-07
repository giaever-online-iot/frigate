#!/usr/bin/env bash
# tests/lib-rtsp-probe.sh against a fake one-request-per-connection RTSP server on loopback, and a stub `ip`.
# Run: bash tests/lib-rtsp-probe.test.sh
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
. tests/lib-rtsp-probe.sh
fail=0; T=$(mktemp -d); SRV=""
trap '[ -n "$SRV" ] && kill "$SRV" 2>/dev/null; rm -rf "${T:?}"' EXIT
check() { if [ "$2" = "$3" ]; then echo "ok   - $1"; else echo "FAIL - $1 [want $2 got $3]"; fail=1; fi; }
# The server answers "RTSP/1.0 <status in $T/status> X" and appends each request to $T/req.
python3 -I - "$T" <<'PY' &
import socket, sys, pathlib
t = pathlib.Path(sys.argv[1]); s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen(8)
(t / "port").write_text(str(s.getsockname()[1]))
while True:
    c, _ = s.accept(); data = b""
    while b"\r\n\r\n" not in data:
        chunk = c.recv(4096)
        if not chunk: break
        data += chunk
    with open(t / "req", "ab") as f: f.write(data)
    c.sendall(b"RTSP/1.0 %s X\r\nCSeq: 1\r\n\r\n" % (t / "status").read_text().strip().encode()); c.close()
PY
SRV=$!
for _ in $(seq 50); do [ -s "$T/port" ] && break; sleep 0.1; done
P=$(cat "$T/port")
echo 401 > "$T/status"; : > "$T/req"
check "anonymous DESCRIBE -> status" 401 "$(rtsp_req DESCRIBE 127.0.0.1 "$P" /test)"
check "no token -> no Authorization header" 0 "$(grep -c '^Authorization:' "$T/req")"
check "request line" 1 "$(grep -c "^DESCRIBE rtsp://127.0.0.1:$P/test RTSP/1.0"$'\r'"\$" "$T/req")"
echo 200 > "$T/status"; : > "$T/req"
check "token DESCRIBE -> status" 200 "$(rtsp_req DESCRIBE 127.0.0.1 "$P" /test QZTOK)"
check "token -> Authorization: Basic" 1 "$(grep -c "^Authorization: Basic QZTOK"$'\r'"\$" "$T/req")"
: > "$T/req"; rtsp_req ANNOUNCE 127.0.0.1 "$P" /test > /dev/null
check "ANNOUNCE carries Content-Length: 0" 1 "$(grep -c "^Content-Length: 0"$'\r'"\$" "$T/req")"
CLOSED=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')
# R23: only a three-digit status token is a status; anything else (e.g. one with a "/", which could alias the V12
# verdict's case key) is noanswer.
for tok in 'QZ/401' '40' '4011' 'abc'; do
  echo "$tok" > "$T/status"
  check "non-numeric status token '$tok' -> noanswer" noanswer "$(rtsp_req DESCRIBE 127.0.0.1 "$P" /test)"
done
check "closed port -> refused" refused "$(rtsp_req OPTIONS 127.0.0.1 "$CLOSED" /)"
printf 'QZPW\r\n' > "$T/pw1"; printf 'QZPW' > "$T/pw2"
check "token file with CRLF" "$(printf 'frigate:QZPW' | base64 -w0)" "$(rtsp_token_file frigate "$T/pw1")"
check "token file without newline" "$(printf 'frigate:QZPW' | base64 -w0)" "$(rtsp_token_file frigate "$T/pw2")"
mkdir -p "$T/ip1" "$T/ip2"
printf '#!/bin/sh\necho "1.1.1.1 dev lo src 127.0.0.1 uid 0"\n' > "$T/ip1/ip"
printf '#!/bin/sh\necho "1.1.1.1 via 192.0.2.1 dev eth0 src 192.0.2.7 uid 1000"\n' > "$T/ip2/ip"
chmod +x "$T/ip1/ip" "$T/ip2/ip"
out=$(PATH="$T/ip1:$PATH" rtsp_lan_addr); rc=$?
check "loopback source -> rc 1" 1 "$rc"; check "loopback source -> nothing printed" "" "$out"
check "LAN source printed" 192.0.2.7 "$(PATH="$T/ip2:$PATH" rtsp_lan_addr)"
exit "$fail"
