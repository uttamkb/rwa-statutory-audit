import os
from pathlib import Path
import stat
import pytest

from rwa_audit.db import init_db
from rwa_audit.sync.auth import GDriveAuthManager
from rwa_audit.sync.url_parser import extract_drive_folder_id


def test_extract_drive_folder_id_variants():
    assert (
        extract_drive_folder_id("https://drive.google.com/drive/folders/1q9SkI3x1D-Qmj_wzASiWdk6Ywl8UhbTl")
        == "1q9SkI3x1D-Qmj_wzASiWdk6Ywl8UhbTl"
    )
    assert (
        extract_drive_folder_id(
            "https://drive.google.com/drive/u/1/folders/1GxjyWYYAdri9exEYqTKppxBHyneyyO9N?usp=sharing"
        )
        == "1GxjyWYYAdri9exEYqTKppxBHyneyyO9N"
    )
    assert (
        extract_drive_folder_id("https://drive.google.com/open?id=1AbCdEfGhIjKlMnOpQrStUvWxYz12345")
        == "1AbCdEfGhIjKlMnOpQrStUvWxYz12345"
    )
    assert (
        extract_drive_folder_id("  1q9SkI3x1D-Qmj_wzASiWdk6Ywl8UhbTl  ")
        == "1q9SkI3x1D-Qmj_wzASiWdk6Ywl8UhbTl"
    )

    with pytest.raises(ValueError):
        extract_drive_folder_id("https://example.com/not-a-drive-url")
    with pytest.raises(ValueError):
        extract_drive_folder_id("too-short")
    with pytest.raises(ValueError):
        extract_drive_folder_id("")


def test_gdrive_auth_manager_redacts_secrets_and_sets_0600(tmp_path: Path):
    mgr = GDriveAuthManager(data_dir=tmp_path)
    st0 = mgr.status()
    assert st0["client_configured"] is False
    assert st0["connected"] is False
    assert "client_secret" not in st0

    mgr.save_client_config(
        client_id="1234567890-abcdefg.apps.googleusercontent.com",
        client_secret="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k",
    )
    cfg_path = tmp_path / "gdrive_client_config.json"
    assert cfg_path.exists()
    mode = stat.S_IMODE(os.stat(cfg_path).st_mode)
    if os.name == "nt":
        assert mode & stat.S_IREAD
    else:
        assert mode == 0o600

    st1 = mgr.status()
    assert st1["client_configured"] is True
    assert st1["connected"] is False
    assert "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k" not in str(st1)
    assert st1["client_id_masked"].endswith(".apps.googleusercontent.com")

    # Test disconnect clears token cleanly even when not connected
    mgr.disconnect()
    assert mgr.status()["connected"] is False


def test_sync_manifest_table_exists(tmp_path: Path):
    conn = init_db(tmp_path / "sync_test.db")
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "sync_manifest" in tables
    conn.close()
