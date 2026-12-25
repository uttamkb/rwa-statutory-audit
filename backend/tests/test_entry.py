import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

import pytest
from fastapi.testclient import TestClient

from rwa_audit.api import entry
from rwa_audit.api.app import create_app
from rwa_audit.api.guards import harden_for_loopback


@pytest.fixture(autouse=True)
def _stub_hardening(monkeypatch):
    # main() is exercised with a placeholder app, which cannot take middleware
    monkeypatch.setattr(entry, "harden_for_loopback", lambda app: app)


def test_hardened_app_rejects_foreign_hosts_and_cross_site_writes(tmp_path: Path):
    app = harden_for_loopback(create_app(data_dir=tmp_path))
    client = TestClient(app, base_url="http://127.0.0.1:8123")
    assert client.get("/workspaces").status_code == 200
    assert client.get("/workspaces", headers={"Host": "attacker.example"}).status_code == 400

    def post(headers: dict) -> int:
        return client.post("/workspaces/999/reconcile-all", headers=headers).status_code

    assert post({"Origin": "https://attacker.example"}) == 403
    assert post({"Origin": "null"}) == 403
    assert post({"Origin": "http://127.0.0.1:5173"}) == 404
    assert post({}) == 404


def test_engine_started_by_the_app_reads_bills_and_exits_when_its_pipe_closes(tmp_path: Path):
    bills = tmp_path / "ws" / "All Bills" / "April 2026"
    bills.mkdir(parents=True)
    (bills / "bill.jpg").write_bytes(b"\xff\xd8\xff\xe0not-an-image")
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])}
    engine = subprocess.Popen(
        [sys.executable, "-m", "rwa_audit.api.entry", "--exit-with-parent", "--data-dir", str(tmp_path / "data")],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env, text=True,
    )
    try:
        ready = engine.stdout.readline()
        assert ready.startswith("READY:")
        threading.Thread(target=engine.stdout.read, daemon=True).start()
        opener = build_opener(ProxyHandler({}))

        def post(route: str, body: dict) -> dict:
            request = Request(
                f"http://127.0.0.1:{ready.split(':')[1].strip()}{route}",
                data=json.dumps(body).encode(), headers={"Content-Type": "application/json"},
            )
            for attempt in range(100):
                try:
                    with opener.open(request, timeout=180) as response:
                        return json.load(response)
                except URLError as exc:  # READY is printed just before the port is bound
                    if attempt == 99 or not isinstance(exc.reason, ConnectionRefusedError):
                        raise
                    time.sleep(0.1)

        # Importing a bill loads the OCR libraries, which the stdin watcher must not stall
        society = post("/workspaces/open", {"workspace_dir": str(tmp_path / "ws")})["society_id"]
        post(f"/workspaces/{society}/import", {})
        engine.stdin.close()
        engine.wait(timeout=15)
    finally:
        engine.kill()


def test_find_free_port_returns_preferred_when_given():
    assert entry._find_free_port(8123) == 8123


def test_find_free_port_zero_returns_bindable_port():
    port = entry._find_free_port(0)
    assert port > 0
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", port))


def test_main_announces_port_and_runs_server_on_localhost(tmp_path: Path, monkeypatch, capsys):
    runs = []
    monkeypatch.setattr(sys, "argv", ["x", "--port", "8123", "--data-dir", str(tmp_path)])
    monkeypatch.setattr(entry, "create_app", lambda **kw: "APP")
    monkeypatch.setattr(entry.uvicorn, "run", lambda app, **kw: runs.append((app, kw)))
    entry.main()
    assert capsys.readouterr().out.startswith("READY:8123")
    assert runs == [("APP", {"host": "127.0.0.1", "port": 8123, "log_level": "warning"})]


def test_main_passes_data_and_static_dirs_to_create_app(tmp_path: Path, monkeypatch):
    seen = {}
    monkeypatch.setattr(
        sys, "argv", ["x", "--port", "8124", "--data-dir", str(tmp_path / "d"), "--static-dir", str(tmp_path / "s")]
    )
    monkeypatch.setattr(entry, "create_app", lambda **kw: seen.update(kw) or "APP")
    monkeypatch.setattr(entry.uvicorn, "run", lambda *a, **k: None)
    entry.main()
    assert seen == {"data_dir": tmp_path / "d", "static_dir": tmp_path / "s"}


def test_main_defaults_to_no_dirs_and_ephemeral_port(monkeypatch, capsys):
    seen, runs = {}, []
    monkeypatch.setattr(sys, "argv", ["x"])
    monkeypatch.setattr(entry, "create_app", lambda **kw: seen.update(kw) or "APP")
    monkeypatch.setattr(entry.uvicorn, "run", lambda app, **kw: runs.append(kw))
    entry.main()
    assert seen == {"data_dir": None, "static_dir": None}
    out = capsys.readouterr().out.strip()
    assert out.startswith("READY:") and int(out.split(":")[1]) == runs[0]["port"] > 0
