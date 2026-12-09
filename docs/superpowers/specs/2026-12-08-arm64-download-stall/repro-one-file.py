# W-29 reproduction (spec §3.3). Run with snapcraft's own Python against repro-server.py:
#   /snap/snapcraft/current/bin/python -I repro-one-file.py <port> <empty dir>
import pathlib, sys
from craft_application.services.request import RequestService
from craft_application.application import AppMetadata
import craft_cli
craft_cli.emit.init(craft_cli.EmitterMode.QUIET, "repro", "repro")
svc = RequestService(AppMetadata("snapcraft"), None)
out = pathlib.Path(sys.argv[2])
for a in ("amd64", "arm64"):
    try: svc.download_with_progress(f"http://127.0.0.1:{sys.argv[1]}/{a}.snap", out / f"{a}.snap"); print("single", a, "OK", (out / f"{a}.snap").stat().st_size)
    except Exception as e: print("single", a, type(e).__name__, e)
craft_cli.emit.ended_ok()
