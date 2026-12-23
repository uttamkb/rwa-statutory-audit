import socket
import sys
from pathlib import Path

from rwa_audit.api import entry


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
