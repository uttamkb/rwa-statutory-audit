"""PyInstaller / Electron sidecar entrypoint binding an ephemeral localhost port."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import signal
import socket
import sys
import threading
import time

import uvicorn

from rwa_audit.api.app import create_app
from rwa_audit.api.guards import harden_for_loopback


def _find_free_port(preferred: int = 0) -> int:
    if preferred and preferred > 0:
        return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _stop_when_parent_is_gone() -> None:
    """The app holds the other end of stdin, so its closing means the app quit, crashed or was killed."""
    if sys.platform == "win32":
        # A blocking read on this pipe can stall later library loads on Windows, so poll instead
        import _winapi
        import msvcrt

        pipe = msvcrt.get_osfhandle(sys.stdin.fileno())
        try:
            while True:
                _winapi.PeekNamedPipe(pipe, 0)
                time.sleep(1)
        except OSError:
            pass
    else:
        sys.stdin.buffer.read()
    os.kill(os.getpid(), signal.SIGTERM)


def main():
    parser = argparse.ArgumentParser(description="RWA Statutory Audit Local Sidecar")
    parser.add_argument("--port", type=int, default=0, help="Port to bind (0 = ephemeral free port)")
    parser.add_argument("--data-dir", type=str, default="", help="App data directory for SQLite DB")
    parser.add_argument("--static-dir", type=str, default="", help="Optional built frontend dist directory")
    parser.add_argument(
        "--exit-with-parent", action="store_true", help="Stop when the launching app closes the stdin pipe"
    )
    args = parser.parse_args()

    port = _find_free_port(args.port)
    data_dir = Path(args.data_dir) if args.data_dir else None
    static_dir = Path(args.static_dir) if args.static_dir else None
    app = harden_for_loopback(create_app(data_dir=data_dir, static_dir=static_dir))

    # Signal Electron main process immediately with chosen port
    print(f"READY:{port}", flush=True)
    if args.exit_with_parent:
        threading.Thread(target=_stop_when_parent_is_gone, daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    sys.exit(main())
