from pathlib import Path

import pytest

from rwa_audit.sync.drive_client import GoogleDriveTransport


class _Req:
    def __init__(self, result):
        self._result = result

    def execute(self):
        return self._result


class _Files:
    """Records calls and replays scripted results per Drive method."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []
        self.results: dict[str, list] = {}

    def script(self, method: str, *results):
        self.results.setdefault(method, []).extend(results)

    def _call(self, method: str, kwargs: dict):
        self.calls.append((method, kwargs))
        queue = self.results.get(method, [])
        return _Req(queue.pop(0) if queue else {})

    def get(self, **kw):
        return self._call("get", kw)

    def list(self, **kw):
        return self._call("list", kw)

    def create(self, **kw):
        return self._call("create", kw)

    def update(self, **kw):
        return self._call("update", kw)

    def get_media(self, **kw):
        return self._call("get_media", kw)

    def names(self):
        return [c[0] for c in self.calls]


class _Service:
    def __init__(self):
        self.fake_files = _Files()

    def files(self):
        return self.fake_files


class _Upload:
    def __init__(self, path, mimetype=None, resumable=False):
        self.path, self.mimetype = path, mimetype


class _Download:
    chunks_needed = 3

    def __init__(self, fh, request):
        self.fh, self.calls = fh, 0

    def next_chunk(self):
        self.calls += 1
        self.fh.write(b"x")
        return None, self.calls >= self.chunks_needed


@pytest.fixture
def drive(monkeypatch):
    import googleapiclient.discovery as discovery
    import googleapiclient.http as http

    service = _Service()
    monkeypatch.setattr(discovery, "build", lambda *a, **k: service)
    monkeypatch.setattr(http, "MediaFileUpload", _Upload)
    monkeypatch.setattr(http, "MediaIoBaseDownload", _Download)
    return GoogleDriveTransport(credentials=object()), service.fake_files


FOLDER = GoogleDriveTransport.FOLDER_MIME


def test_verify_folder_access_ok(drive):
    t, f = drive
    f.script("get", {"id": "F1", "name": "Society", "mimeType": FOLDER, "trashed": False})
    assert t.verify_folder_access("F1") == {"id": "F1", "name": "Society"}
    kw = f.calls[0][1]
    assert kw["fileId"] == "F1" and kw["supportsAllDrives"] is True
    assert "trashed" in kw["fields"] and "mimeType" in kw["fields"]


def test_verify_folder_access_rejects_trashed(drive):
    t, f = drive
    f.script("get", {"id": "F1", "mimeType": FOLDER, "trashed": True})
    with pytest.raises(ValueError, match="Trash"):
        t.verify_folder_access("F1")


def test_verify_folder_access_rejects_file_link(drive):
    t, f = drive
    f.script("get", {"id": "X", "mimeType": "application/pdf", "trashed": False})
    with pytest.raises(ValueError, match="file, not a folder"):
        t.verify_folder_access("X")


def test_ensure_subfolder_returns_existing_without_creating(drive):
    t, f = drive
    f.script("list", {"files": [{"id": "SUB1", "name": "Reports"}]})
    assert t.ensure_subfolder("P", "Reports") == "SUB1"
    assert "create" not in f.names()


def test_ensure_subfolder_creates_when_missing(drive):
    t, f = drive
    f.script("list", {"files": []})
    f.script("create", {"id": "NEW"})
    assert t.ensure_subfolder("P", "Reports") == "NEW"
    body = [kw for m, kw in f.calls if m == "create"][0]["body"]
    assert body["mimeType"] == FOLDER and body["parents"] == ["P"]
    assert all(kw["supportsAllDrives"] is True for _, kw in f.calls)


def test_find_file_escapes_quotes_and_returns_none(drive):
    t, f = drive
    f.script("list", {"files": []})
    assert t.find_file("P", "O'Brien.pdf") is None
    q = [kw for m, kw in f.calls if m == "list"][0]["q"]
    assert "O\\'Brien.pdf" in q


def test_upload_creates_when_absent_and_updates_when_present(drive, tmp_path: Path):
    t, f = drive
    src = tmp_path / "a.txt"
    src.write_text("hi")
    f.script("list", {"files": []})
    f.script("create", {"id": "C1"})
    assert t.upload_or_update_file("P", "a.txt", src) == "C1"
    assert f.names() == ["list", "create"]
    assert [kw for m, kw in f.calls if m == "create"][0]["body"] == {"name": "a.txt", "parents": ["P"]}

    f.calls.clear()
    f.script("list", {"files": [{"id": "E1"}]})
    f.script("update", {"id": "E1"})
    assert t.upload_or_update_file("P", "a.txt", src) == "E1"
    assert f.names() == ["list", "update"]
    assert [kw for m, kw in f.calls if m == "update"][0]["fileId"] == "E1"
    assert "body" not in [kw for m, kw in f.calls if m == "update"][0]  # updating never moves the file

    f.calls.clear()
    f.script("update", {"id": "E2"})
    assert t.upload_or_update_file("P", "a.txt", src, existing_file_id="E2") == "E2"
    assert f.names() == ["update"]  # find_file skipped


def test_upload_guesses_mime_from_extension(drive, tmp_path: Path, monkeypatch):
    import googleapiclient.http as http

    seen = []
    monkeypatch.setattr(http, "MediaFileUpload", lambda p, mimetype=None, resumable=False: seen.append(mimetype) or object())
    t, f = drive
    src = tmp_path / "bill.pdf"
    src.write_bytes(b"%PDF")
    f.script("list", {"files": []})
    f.script("create", {"id": "C"})
    t.upload_or_update_file("P", "bill.pdf", src)
    assert seen == ["application/pdf"]


def test_download_file_writes_chunks_and_creates_parent_dirs(drive, tmp_path: Path):
    t, f = drive
    dest = tmp_path / "new" / "sub" / "out.bin"
    assert t.download_file("F", dest) == dest
    assert f.calls[0][1]["fileId"] == "F"
    assert dest.read_bytes() == b"xxx"
