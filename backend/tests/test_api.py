from pathlib import Path
from fastapi.testclient import TestClient

from rwa_audit.api.app import create_app


def test_api_end_to_end_workspace_flow(tmp_path: Path):
    ws_dir = tmp_path / "sanvi_ws"
    bills_apr = ws_dir / "All Bills" / "April"
    bills_apr.mkdir(parents=True)
    (bills_apr / "photo_001.jpg").write_bytes(b"\xff\xd8\xff\xe0testjpg")

    csv_file = ws_dir / "Expense_tracker_2026.csv"
    csv_file.write_text(
        "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By\n"
        "2026-04-05,April,Q2,Utilities,Diesel,Generator Diesel,36396,NEFT,Surya Power,,\n",
        encoding="utf-8",
    )

    app = create_app(data_dir=tmp_path / "appdata")
    client = TestClient(app)

    assert client.get("/health").json()["status"] == "ok"

    # 1. Open workspace
    r_open = client.post(
        "/workspaces/open",
        json={
            "workspace_dir": str(ws_dir),
            "society_name": "Sowparnika Sanvi Ph-1",
            "financial_year": "FY 2026-27",
            "opening_petty_cash_inr": 5000,
        },
    )
    assert r_open.status_code == 200
    soc_id = r_open.json()["society_id"]
    assert len(r_open.json()["detected_files"]["trackers"]) == 1

    # 2. Import
    r_imp = client.post(f"/workspaces/{soc_id}/import", json={})
    assert r_imp.status_code == 200
    assert r_imp.json()["vouchers_added"] == 1
    assert r_imp.json()["expense_rows_imported"] == 1

    # 3. Months list & reconcile
    r_months = client.get(f"/workspaces/{soc_id}/months")
    assert r_months.status_code == 200
    assert "2026-04" in [m["month_key"] for m in r_months.json()["months"]]

    r_rec = client.post(f"/workspaces/{soc_id}/months/2026-04/reconcile")
    assert r_rec.status_code == 200

    r_detail = client.get(f"/workspaces/{soc_id}/months/2026-04")
    assert r_detail.status_code == 200
    detail = r_detail.json()
    assert len(detail["vouchers"]) == 1
    voucher_id = detail["vouchers"][0]["id"]
    expense_id = detail["unmatched_expenses"][0]["id"]

    # 4. Stream voucher file
    r_file = client.get(f"/workspaces/{soc_id}/vouchers/{voucher_id}/file")
    assert r_file.status_code == 200
    assert r_file.content.startswith(b"\xff\xd8")

    # 5. Link voucher via override
    r_ov = client.post(
        f"/workspaces/{soc_id}/overrides",
        json={
            "month_key": "2026-04",
            "target_type": "EXPENSE_VOUCHER",
            "target_id": expense_id,
            "resolution_type": "VOUCHED",
            "linked_id": voucher_id,
            "note": "Verified receipt visually",
        },
    )
    assert r_ov.status_code == 200

    # 6. Export Audit Pack
    r_exp = client.post(f"/workspaces/{soc_id}/export", json={"months": ["2026-04"]})
    assert r_exp.status_code == 200
    assert Path(r_exp.json()["excel_path"]).exists()
    assert Path(r_exp.json()["report_path"]).exists()
