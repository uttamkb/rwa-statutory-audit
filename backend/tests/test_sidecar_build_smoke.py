from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "desktop" / "scripts" / "smoke_sidecar.py"


def _smoke(command: list[str], static_dir: Path, timeout: float = 5) -> None:
    assert SCRIPT.is_file(), "The build must verify the frozen sidecar before packaging"
    spec = spec_from_file_location("smoke_sidecar", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    module.smoke_sidecar(command, static_dir, timeout=timeout)


def _server(tmp_path: Path, ocr: str = "installed", serve_ui: bool = True) -> list[str]:
    server = tmp_path / "server.py"
    server.write_text(
        f"""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
import sys
import time

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({{"status": "ok", "ocr": {ocr!r}}}).encode())
        elif {serve_ui!r} and self.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b'<html><div id="root"></div></html>')
        else:
            self.send_error(404)
    def log_message(self, *args):
        pass

server = HTTPServer(("127.0.0.1", 0), Handler)
print("REA", end="", flush=True)
time.sleep(0.05)
print(f"DY:{{server.server_port}}", flush=True)
server.serve_forever()
""",
        encoding="utf-8",
    )
    return [sys.executable, str(server)]


def test_smoke_requires_ready_health_ocr_and_served_frontend(tmp_path: Path):
    _smoke(_server(tmp_path), tmp_path)


@pytest.mark.parametrize(
    ("ocr", "serve_ui", "message"),
    [("missing", True, "OCR"), ("installed", False, "frontend")],
)
def test_smoke_rejects_incomplete_bundle(tmp_path: Path, ocr: str, serve_ui: bool, message: str):
    with pytest.raises(RuntimeError, match=message):
        _smoke(_server(tmp_path, ocr, serve_ui), tmp_path)


def test_smoke_fails_if_process_exits_before_ready(tmp_path: Path):
    with pytest.raises(RuntimeError, match="exited"):
        _smoke([sys.executable, "-c", "raise SystemExit(7)"], tmp_path)


def test_smoke_times_out_and_stops_unresponsive_process(tmp_path: Path):
    pid_file = tmp_path / "pid"
    command = [
        sys.executable,
        "-c",
        f"import os,time; from pathlib import Path; Path({str(pid_file)!r}).write_text(str(os.getpid())); time.sleep(60)",
    ]
    with pytest.raises(RuntimeError, match="Timed out"):
        _smoke(command, tmp_path, timeout=0.5)
    if sys.platform != "win32":
        import os

        with pytest.raises(ProcessLookupError):
            os.kill(int(pid_file.read_text()), 0)
