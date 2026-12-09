# W-29 reproduction (spec §3.3). Run with snapcraft's own Python against repro-server.py:
#   /snap/snapcraft/current/bin/python -I repro-two-files.py <port> <empty dir>
# Calls snapcraft 9.2.2's own RequestService.download_files_with_progress.
import pathlib, sys, time
from craft_application.services.request import RequestService
from craft_application.application import AppMetadata
import craft_cli
craft_cli.emit.init(craft_cli.EmitterMode.QUIET, "repro", "repro")
svc = RequestService(AppMetadata("snapcraft"), None)
out = pathlib.Path(sys.argv[2]); port = sys.argv[1]
files = {f"http://127.0.0.1:{port}/{a}.snap": out / f"{a}.snap" for a in ("amd64", "arm64")}
t = time.time()
try:
    svc.download_files_with_progress(files); print("client: OK")
except Exception as e:
    print(f"client: {type(e).__name__}: {e}")
finally:
    craft_cli.emit.ended_ok()
print(f"client: {time.time()-t:.1f}s;", {p.name: p.stat().st_size for p in out.glob('*.snap')})
