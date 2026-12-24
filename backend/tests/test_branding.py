from pathlib import Path

import openpyxl
from fastapi.testclient import TestClient

from helpers import findings_workspace
from rwa_audit.api.app import create_app

LINE = "© 2026 Uttam Kumar Barik · Support: uttamkb@gmail.com"


def test_about_endpoint_returns_owner_and_support(tmp_path: Path):
    client = TestClient(create_app(data_dir=tmp_path / "appdata"))
    body = client.get("/about").json()
    assert body["owner"] == "Uttam Kumar Barik"
    assert body["support_email"] == "uttamkb@gmail.com"
    assert body["copyright"] == LINE
    assert body["version"] and body["product"]


def _export(tmp_path):
    client, soc_id = findings_workspace(
        tmp_path, ["2026-04-05,April,Q2,Utilities,Diesel,Diesel,1000,NEFT,Surya,,"]
    )
    res = client.post(f"/workspaces/{soc_id}/export", json={"months": ["2026-04"]})
    assert res.status_code == 200, res.text
    return res.json()


def test_markdown_report_ends_with_copyright_line(tmp_path: Path):
    body = _export(tmp_path)
    assert body["report_markdown"].rstrip().endswith(LINE)


def test_excel_summary_sheet_contains_copyright_line(tmp_path: Path):
    body = _export(tmp_path)
    ws = openpyxl.load_workbook(body["excel_path"])["Executive Summary & Tie-Out"]
    cells = [c.value for row in ws.iter_rows() for c in row if c.value]
    assert LINE in cells
