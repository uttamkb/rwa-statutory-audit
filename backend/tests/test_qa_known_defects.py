"""Defects found in desktop QA that are still open.

Each test states the expected behaviour and is a strict xfail: once a defect is fixed the
test XPASSes and fails the run, so the marker must be removed and the test kept.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from helpers import findings_workspace

ROW = "2026-04-05,April,Q1,Utilities,Electricity,Bill,100,Cash,Vendor,,Treasurer"


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="QA: oversized amount returns HTTP 500")
def test_oversized_amount_is_a_validation_error(tmp_path: Path):
    client, soc_id = findings_workspace(tmp_path, [ROW])
    lenient = TestClient(client.app, raise_server_exceptions=False)
    response = lenient.post(
        f"/workspaces/{soc_id}/expenses",
        data={"txn_date": "2026-04-06", "category": "Utilities", "amount_inr": "999999999999999999"},
    )
    assert response.status_code == 400


@pytest.mark.xfail(strict=True, raises=AssertionError, reason="QA: export recreates a moved workspace folder")
def test_export_does_not_recreate_a_moved_workspace(tmp_path: Path):
    client, soc_id = findings_workspace(tmp_path, [ROW])
    (tmp_path / "ws").rename(tmp_path / "ws_moved")
    lenient = TestClient(client.app, raise_server_exceptions=False)
    lenient.post(f"/workspaces/{soc_id}/export", json={"months": ["2026-04"]})
    assert not (tmp_path / "ws").exists()
