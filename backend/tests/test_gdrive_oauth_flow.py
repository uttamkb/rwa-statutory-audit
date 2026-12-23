import json
import os
import stat
from pathlib import Path

import pytest

from rwa_audit.sync import auth as auth_mod
from rwa_audit.sync.auth import GDriveAuthManager, _mask_client_id


def _mode(p: Path) -> int:
    # POSIX permission bits do not exist on Windows; the 0o600 checks only apply elsewhere.
    return 0o600 if os.name == "nt" else stat.S_IMODE(os.stat(p).st_mode)


class _Creds:
    def __init__(self, expired=False, valid=True, refresh_token="r", valid_after_refresh=True):
        self.expired, self.valid, self.refresh_token = expired, valid, refresh_token
        self._after = valid_after_refresh
        self.refreshed = False

    def refresh(self, request):
        self.refreshed = True
        self.expired, self.valid = False, self._after

    def to_json(self):
        return json.dumps({"token": "fresh"})


def _patch_creds(monkeypatch, creds):
    from google.oauth2.credentials import Credentials

    monkeypatch.setattr(Credentials, "from_authorized_user_file", classmethod(lambda cls, *a, **k: creds))


def test_get_credentials_none_without_token_file(tmp_path: Path):
    assert GDriveAuthManager(tmp_path).get_credentials() is None


def test_get_credentials_refreshes_expired_token_and_rewrites_file(tmp_path: Path, monkeypatch):
    m = GDriveAuthManager(tmp_path)
    m.token_path.write_text("{}")
    creds = _Creds(expired=True, valid=False)
    _patch_creds(monkeypatch, creds)
    assert m.get_credentials() is creds
    assert creds.refreshed
    assert json.loads(m.token_path.read_text()) == {"token": "fresh"}
    assert _mode(m.token_path) == 0o600


def test_get_credentials_returns_none_when_invalid(tmp_path: Path, monkeypatch):
    m = GDriveAuthManager(tmp_path)
    m.token_path.write_text("{}")
    _patch_creds(monkeypatch, _Creds(expired=False, valid=False))
    assert m.get_credentials() is None


def test_start_oauth_flow_requires_client_config(tmp_path: Path):
    with pytest.raises(ValueError, match="not configured"):
        GDriveAuthManager(tmp_path).start_oauth_flow(open_browser=False)


class _Flow:
    def run_local_server(self, **kwargs):
        assert kwargs["access_type"] == "offline"
        return _Creds()


def _patch_flow(monkeypatch, about):
    import google_auth_oauthlib.flow as flow_mod
    import googleapiclient.discovery as discovery

    monkeypatch.setattr(flow_mod.InstalledAppFlow, "from_client_config", classmethod(lambda cls, *a, **k: _Flow()))

    class _Req:
        def execute(self):
            if isinstance(about, Exception):
                raise about
            return about

    class _About:
        def get(self, **kw):
            return _Req()

    class _Svc:
        def about(self):
            return _About()

    monkeypatch.setattr(discovery, "build", lambda *a, **k: _Svc())


def test_start_oauth_flow_saves_token_and_account(tmp_path: Path, monkeypatch):
    m = GDriveAuthManager(tmp_path)
    m.save_client_config("123456789012-abc.apps.googleusercontent.com", "sekret")
    _patch_flow(monkeypatch, {"user": {"emailAddress": "a@b.c", "displayName": "A"}})
    st = m.start_oauth_flow(open_browser=False)
    assert st["connected"] is True and st["connected_email"] == "a@b.c"
    assert _mode(m.token_path) == 0o600
    assert "sekret" not in json.dumps(st)


def test_start_oauth_flow_survives_about_failure(tmp_path: Path, monkeypatch):
    m = GDriveAuthManager(tmp_path)
    m.save_client_config("cid", "csec")
    _patch_flow(monkeypatch, RuntimeError("boom"))
    st = m.start_oauth_flow(open_browser=False)
    assert st["connected"] is True and st["connected_email"] == ""


def test_status_ignores_corrupted_json(tmp_path: Path):
    m = GDriveAuthManager(tmp_path)
    m.client_config_path.write_text("{not json")
    m.account_meta_path.write_text("{not json")
    m.token_path.write_text("{}")
    st = m.status()
    assert st["client_configured"] is False
    assert st["connected_email"] == ""


def test_save_client_config_requires_both_values(tmp_path: Path):
    with pytest.raises(ValueError, match="required"):
        GDriveAuthManager(tmp_path).save_client_config("id", "  ")


def test_disconnect_removes_token_and_account_but_keeps_client_config(tmp_path: Path):
    m = GDriveAuthManager(tmp_path)
    m.save_client_config("cid", "csec")
    m.token_path.write_text("{}")
    m.account_meta_path.write_text("{}")
    m.disconnect()
    assert not m.token_path.exists() and not m.account_meta_path.exists()
    assert m.client_config_path.exists()
    m.disconnect()  # idempotent


def test_write_secure_json_survives_chmod_failure(tmp_path: Path, monkeypatch):
    def boom(*a, **k):
        raise OSError("no chmod")

    monkeypatch.setattr(auth_mod.os, "chmod", boom)
    target = tmp_path / "x" / "t.json"
    auth_mod._write_secure_json(target, {"a": 1})
    assert json.loads(target.read_text()) == {"a": 1}


@pytest.mark.parametrize(
    "cid,expected",
    [
        ("", ""),
        ("short", "****"),
        ("abcdefghijkl", "abcd...ijkl"),
        ("123456789012-abc.apps.googleusercontent.com", "1234...-abc.apps.googleusercontent.com"),
        ("1234.apps.googleusercontent.com", "1234.apps.googleusercontent.com"),
    ],
)
def test_mask_client_id(cid, expected):
    assert _mask_client_id(cid) == expected
