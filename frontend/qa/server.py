"""Start a synthetic QA sidecar on an already-reserved loopback socket."""

import argparse
from pathlib import Path
import socket

import uvicorn

from rwa_audit.api.app import create_app


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--static-dir", required=True)
    args = parser.parse_args()

    app = create_app(data_dir=Path(args.data_dir), static_dir=Path(args.static_dir))
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(socket.SOMAXCONN)
        print(f"READY:{listener.getsockname()[1]}", flush=True)
        uvicorn.Server(uvicorn.Config(app, log_level="warning")).run(sockets=[listener])


if __name__ == "__main__":
    main()
