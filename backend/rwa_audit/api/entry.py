"""PyInstaller / Electron sidecar entrypoint binding an ephemeral localhost port."""

from __future__ import annotations

import argparse
from pathlib import Path
import socket
import sys

import uvicorn

from rwa_audit.api.app import create_app
from rwa_audit.api.guards import harden_for_loopback


def _find_free_port(preferred: int = 0) -> int:
    if preferred and preferred > 0:
        return preferred
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def main():
    parser = argparse.ArgumentParser(description="RWA Statutory Audit Local Sidecar")
    parser.add_argument("--port", type=int, default=0, help="Port to bind (0 = ephemeral free port)")
    parser.add_argument("--data-dir", type=str, default="", help="App data directory for SQLite DB")
    parser.add_argument("--static-dir", type=str, default="", help="Optional built frontend dist directory")
    args = parser.parse_args()

    port = _find_free_port(args.port)
    data_dir = Path(args.data_dir) if args.data_dir else None
    static_dir = Path(args.static_dir) if args.static_dir else None
    app = harden_for_loopback(create_app(data_dir=data_dir, static_dir=static_dir))

    # Signal Electron main process immediately with chosen port
    print(f"READY:{port}", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    sys.exit(main())
