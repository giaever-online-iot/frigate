# Throttled HTTP server: each GET streams SIZE bytes at RATE B/s. A send that
# blocks longer than SEND_TIMEOUT s (client not reading) makes the server close
# the connection, as a proxy with a write/idle timeout does.
import socket, socketserver, sys, time, http.server
SIZE, RATE, SEND_TIMEOUT = 8_000_000, 1_000_000, 3
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Length", str(SIZE)); self.end_headers()
        self.connection.settimeout(SEND_TIMEOUT)
        sent, chunk = 0, b"x" * 65536
        try:
            while sent < SIZE:
                self.wfile.write(chunk[: SIZE - sent]); sent += min(len(chunk), SIZE - sent)
                time.sleep(len(chunk) / RATE)
        except (socket.timeout, OSError) as e:
            sys.stderr.write(f"server: {self.path} dropped after {sent} bytes: {e!r}\n")
            self.close_connection = True
    def log_message(self, *a): pass
socketserver.ThreadingTCPServer.allow_reuse_address = True
with socketserver.ThreadingTCPServer(("127.0.0.1", int(sys.argv[1])), H) as s: s.serve_forever()
