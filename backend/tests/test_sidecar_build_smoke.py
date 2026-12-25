from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import os
import signal
import sys
import tempfile
from urllib.error import URLError
from urllib.request import build_opener, ProxyHandler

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
import socketserver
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

class LocalHTTPServer(HTTPServer):
    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

server = LocalHTTPServer(("127.0.0.1", 0), Handler)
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


def test_synthetic_server_does_not_depend_on_reverse_dns(tmp_path: Path):
    command = _server(tmp_path)
    server = Path(command[1])
    source = server.read_text(encoding="utf-8").replace(
        "import socketserver",
        "import socketserver, socket\ndef delayed_dns(host): time.sleep(15); return host\nsocket.getfqdn = delayed_dns",
    )
    server.write_text(source, encoding="utf-8")
    _smoke(command, tmp_path)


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


def test_smoke_reports_output_when_process_exits_before_ready(tmp_path: Path):
    with pytest.raises(RuntimeError, match="synthetic startup failure"):
        _smoke([sys.executable, "-c", "print('synthetic startup failure', flush=True); raise SystemExit(7)"], tmp_path)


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


def test_smoke_timeout_reports_sidecar_startup_output(tmp_path: Path):
    command = [sys.executable, "-c", "import time; print('starting synthetic sidecar', flush=True); time.sleep(60)"]
    with pytest.raises(RuntimeError, match="starting synthetic sidecar"):
        _smoke(command, tmp_path, timeout=1)


def test_smoke_retries_transient_temporary_directory_permission_error(tmp_path: Path, monkeypatch):
    cleanup = tempfile.TemporaryDirectory.cleanup
    attempts = 0

    def transient_cleanup(directory):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise PermissionError("file is still being released")
        return cleanup(directory)

    monkeypatch.setattr(tempfile.TemporaryDirectory, "cleanup", transient_cleanup)
    _smoke(_server(tmp_path), tmp_path)
    assert attempts == 2


def test_smoke_stops_sidecar_descendants(tmp_path: Path):
    child_script = tmp_path / "child.py"
    child_pid = tmp_path / "child.pid"
    child_port = tmp_path / "child.port"
    child_script.write_text(
        "import os, signal, socketserver\nfrom pathlib import Path\nfrom http.server import HTTPServer, BaseHTTPRequestHandler\n"
        "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
        f"Path({str(child_pid)!r}).write_text(str(os.getpid()))\n"
        "class Handler(BaseHTTPRequestHandler):\n"
        "    def do_GET(self): self.send_response(200); self.end_headers()\n"
        "class LocalHTTPServer(HTTPServer):\n"
        "    def server_bind(self):\n"
        "        socketserver.TCPServer.server_bind(self)\n"
        "        self.server_name, self.server_port = self.server_address[:2]\n"
        "server = LocalHTTPServer(('127.0.0.1', 0), Handler)\n"
        f"Path({str(child_port)!r}).write_text(str(server.server_port))\n"
        "server.serve_forever()\n",
        encoding="utf-8",
    )
    command = _server(tmp_path)
    parent_script = Path(command[1])
    source = parent_script.read_text(encoding="utf-8")
    source = source.replace(
        'server = LocalHTTPServer(("127.0.0.1", 0), Handler)',
        f"import subprocess\nfrom pathlib import Path\n"
        f"subprocess.Popen([{sys.executable!r}, {str(child_script)!r}])\n"
        f"while not Path({str(child_port)!r}).exists(): time.sleep(0.01)\n"
        'server = LocalHTTPServer(("127.0.0.1", 0), Handler)',
    )
    parent_script.write_text(source, encoding="utf-8")
    child_stopped = False
    try:
        _smoke(command, tmp_path)
        port = int(child_port.read_text())
        with pytest.raises((URLError, ConnectionResetError, TimeoutError)):
            build_opener(ProxyHandler({})).open(f"http://127.0.0.1:{port}/", timeout=1)
        child_stopped = True
    finally:
        if not child_stopped and child_pid.exists():
            try:
                os.kill(int(child_pid.read_text()), signal.SIGTERM if sys.platform == "win32" else signal.SIGKILL)
            except ProcessLookupError:
                pass
