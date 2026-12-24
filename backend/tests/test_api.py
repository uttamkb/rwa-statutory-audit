from pathlib import Path
import openpyxl
from fastapi.testclient import TestClient

from helpers import findings_workspace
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
    assert all(f["remediation"] and "target_tab" in f for f in detail["findings"])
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

    r_agm = client.post(f"/workspaces/{soc_id}/agm-budget-insights")
    assert r_agm.status_code == 200
    agm_data = r_agm.json()
    assert Path(agm_data["excel_path"]).exists()
    assert Path(agm_data["report_path"]).exists()
    assert "AGM Budget & Expense Insights" in agm_data["report_markdown"]
    assert agm_data["analysis"]["expense_entry_count"] == 1


def test_voucher_only_override_stays_in_unmatched_expenses(tmp_path: Path):
    ws_dir = tmp_path / "voucher_only_ws"
    (ws_dir / "All Bills" / "April").mkdir(parents=True)
    (ws_dir / "All Bills" / "April" / "receipt.jpg").write_bytes(b"\xff\xd8\xff\xe0testjpg")
    (ws_dir / "Expense_tracker_2026.csv").write_text(
        "date,Category,Description,Amount,Payment Method,Vendor Name,Approved By\n"
        "2026-04-05,Utilities,Repair,500,UPI,Local Repair,\n",
        encoding="utf-8",
    )
    client = TestClient(create_app(data_dir=tmp_path / "appdata"))
    opened = client.post(
        "/workspaces/open",
        json={
            "workspace_dir": str(ws_dir),
            "society_name": "Sanvi",
            "financial_year": "FY 2026-27",
        },
    )
    society_id = opened.json()["society_id"]
    imported = client.post(f"/workspaces/{society_id}/import", json={})
    assert imported.status_code == 200
    assert client.post(f"/workspaces/{society_id}/months/2026-04/reconcile").status_code == 200

    before = client.get(f"/workspaces/{society_id}/months/2026-04").json()
    expense = before["unmatched_expenses"][0]
    voucher_id = before["vouchers"][0]["id"]
    linked = client.post(
        f"/workspaces/{society_id}/overrides",
        json={
            "month_key": "2026-04",
            "target_type": "EXPENSE_VOUCHER",
            "target_id": expense["id"],
            "resolution_type": "VOUCHED",
            "linked_id": voucher_id,
            "note": "Receipt checked",
        },
    )
    assert linked.status_code == 200

    detail = client.get(f"/workspaces/{society_id}/months/2026-04").json()
    assert any(row["id"] == expense["id"] and row["voucher_id"] == voucher_id
               for row in detail["unmatched_expenses"])
    assert all(row["bank_txn_id"] is not None for row in detail["matched"])


def test_vouchers_include_cross_month_expense_allocations_and_fy_scope(tmp_path: Path):
    ws_dir = tmp_path / "cross_month_ws"
    for month in ("April", "May"):
        bills_dir = ws_dir / "All Bills" / month
        bills_dir.mkdir(parents=True)
        (bills_dir / f"bill_{month.lower()}.jpg").write_bytes(
            b"\xff\xd8\xff\xe0testjpg" + month.encode()
        )
    (ws_dir / "Expense_tracker_2026.csv").write_text(
        "date,Category,Description,Amount,Payment Method,Vendor Name,Approved By\n"
        "2026-04-05,Utilities,Advance payment,40000,UPI,Local Repair,\n"
        "2026-05-05,Utilities,Final payment,60000,UPI,Local Repair,\n",
        encoding="utf-8",
    )
    client = TestClient(create_app(data_dir=tmp_path / "appdata"))
    opened = client.post(
        "/workspaces/open",
        json={
            "workspace_dir": str(ws_dir),
            "society_name": "Sanvi",
            "financial_year": "FY 2026-27",
        },
    )
    society_id = opened.json()["society_id"]
    imported = client.post(f"/workspaces/{society_id}/import", json={})
    assert imported.status_code == 200
    assert imported.json()["vouchers_added"] == 2
    for month_key in ("2026-04", "2026-05"):
        assert client.post(
            f"/workspaces/{society_id}/months/{month_key}/reconcile"
        ).status_code == 200

    april = client.get(f"/workspaces/{society_id}/months/2026-04").json()
    may = client.get(f"/workspaces/{society_id}/months/2026-05").json()
    assert april["vouchers"] and may["vouchers"], (april["vouchers"], may["vouchers"])
    vouchers_by_month = {v["month_key"]: v for v in april["vouchers"] + may["vouchers"]}
    april_voucher = vouchers_by_month["2026-04"]
    april_expense = april["unmatched_expenses"][0]
    may_expense = may["unmatched_expenses"][0]

    for month_key, expense in (("2026-04", april_expense), ("2026-05", may_expense)):
        linked = client.post(
            f"/workspaces/{society_id}/overrides",
            json={
                "month_key": month_key,
                "target_type": "EXPENSE_VOUCHER",
                "target_id": expense["id"],
                "resolution_type": "VOUCHED",
                "linked_id": april_voucher["id"],
            },
        )
        assert linked.status_code == 200

    may_after_link = client.get(f"/workspaces/{society_id}/months/2026-05").json()
    cross_month_voucher = next(
        v for v in may_after_link["vouchers"] if v["id"] == april_voucher["id"]
    )
    assert cross_month_voucher["is_other_month"] is True
    assert cross_month_voucher["linked_paise"] == 10_000_000
    assert len(cross_month_voucher["linked_expenses"]) == 2
    assert {row["month_key"] for row in cross_month_voucher["linked_expenses"]} == {
        "2026-04",
        "2026-05",
    }

    fy_vouchers = client.get(f"/workspaces/{society_id}/vouchers?scope=fy")
    assert fy_vouchers.status_code == 200
    assert {v["id"] for v in fy_vouchers.json()} == {
        v["id"] for v in vouchers_by_month.values()
    }
    assert next(v for v in fy_vouchers.json() if v["id"] == april_voucher["id"])[
        "linked_paise"
    ] == 10_000_000

    assert client.post(
        f"/workspaces/{society_id}/vouchers/unlink",
        json={"expense_entry_id": may_expense["id"]},
    ).status_code == 200
    april_after_unlink = client.get(f"/workspaces/{society_id}/months/2026-04").json()
    remaining = next(v for v in april_after_unlink["vouchers"] if v["id"] == april_voucher["id"])
    assert remaining["linked_paise"] == 4_000_000
    assert len(remaining["linked_expenses"]) == 1


def test_selected_fiscal_year_scopes_workspace_and_exports(tmp_path: Path):
    ws_dir = tmp_path / "scoped_ws"
    ws_dir.mkdir()
    tracker = ws_dir / "Expense_tracker_2026.csv"
    tracker.write_text(
        "date,Category,Description,Amount,Payment Method,Vendor Name,Approved By\n"
        "2026-03-31,Utilities,Prior FY,100,NEFT,Vendor,\n"
        "2026-04-01,Utilities,FY start,200,NEFT,Vendor,\n"
        "2027-03-31,Utilities,FY end,300,NEFT,Vendor,\n"
        "2027-04-01,Utilities,Next FY,400,NEFT,Vendor,\n",
        encoding="utf-8",
    )
    statement = ws_dir / "statement.csv"
    statement.write_text(
        "Account Number,123456789\n"
        "Date,Narration,Debit,Credit,Balance\n"
        "2026-03-31,Before FY,10.00,0,990.00\n"
        "2026-04-01,Start FY,20.00,0,970.00\n"
        "2027-03-31,End FY,0,5.00,975.00\n"
        "2027-04-01,After FY,5.00,0,970.00\n",
        encoding="utf-8",
    )

    client = TestClient(create_app(data_dir=tmp_path / "appdata"))
    opened = client.post(
        "/workspaces/open",
        json={
            "workspace_dir": str(ws_dir),
            "society_name": "Scoped RWA",
            "financial_year": "FY 2026-27",
        },
    )
    assert opened.status_code == 200
    society_id = opened.json()["society_id"]
    assert set(opened.json()["created_folders"]) == {
        "statements",
        "register",
        "All Bills",
        "audit_output",
        "audit_output/consolidated",
        "All Bills/April 2026",
        "All Bills/May 2026",
        "All Bills/June 2026",
        "All Bills/July 2026",
        "All Bills/August 2026",
        "All Bills/September 2026",
        "All Bills/October 2026",
        "All Bills/November 2026",
        "All Bills/December 2026",
        "All Bills/January 2027",
        "All Bills/February 2027",
        "All Bills/March 2027",
    }
    assert (ws_dir / "All Bills").is_dir()
    assert (ws_dir / "All Bills" / "April 2026").is_dir()
    assert (ws_dir / "All Bills" / "March 2027").is_dir()
    assert len(list((ws_dir / "All Bills").iterdir())) == 12
    assert (ws_dir / "audit_output" / "consolidated").is_dir()
    reopened = client.post(
        "/workspaces/open",
        json={
            "workspace_dir": str(ws_dir),
            "society_name": "Scoped RWA",
            "financial_year": "FY 2026-27",
        },
    )
    assert reopened.status_code == 200
    assert reopened.json()["created_folders"] == []

    imported = client.post(
        f"/workspaces/{society_id}/import",
        json={
            "fy_start_year": 2026,
            "bank_pdf_paths": [str(statement)],
            "tracker_paths": [str(tracker)],
        },
    )
    assert imported.status_code == 200
    import_data = imported.json()
    assert import_data["bank_statements"][0]["balance_verified"] is True
    assert import_data["expense_rows_imported"] == 4
    assert import_data["audit_scope"]["out_of_scope"] == {
        "bank_transactions": 2,
        "expense_entries": 2,
        "vouchers": 0,
    }

    months = client.get(f"/workspaces/{society_id}/months")
    assert [m["month_key"] for m in months.json()["months"]] == ["2026-04", "2027-03"]

    reconciled = client.post(f"/workspaces/{society_id}/reconcile-all")
    assert reconciled.json()["months_reconciled"] == ["2026-04", "2027-03"]
    assert client.post(f"/workspaces/{society_id}/months/2026-03/reconcile").status_code == 400
    assert client.get(f"/workspaces/{society_id}/months/2027-04").status_code == 400
    listed_expenses = client.get(f"/workspaces/{society_id}/expenses").json()["expenses"]
    assert len(listed_expenses) == 2
    assert client.get(
        f"/workspaces/{society_id}/expenses",
        params={"month_key": "2026-03"},
    ).status_code == 400
    assert client.post(
        f"/workspaces/{society_id}/export",
        json={"months": ["2026-03"]},
    ).status_code == 400

    register = client.post(f"/workspaces/{society_id}/expenses/export-xlsx")
    assert register.status_code == 200
    workbook = openpyxl.load_workbook(register.json()["excel_path"], data_only=True)
    try:
        dates = [
            str(row[0])
            for row in workbook["Expense Entry 2026"].iter_rows(min_row=2, values_only=True)
        ]
    finally:
        workbook.close()
    assert dates == ["2026-04-01", "2027-03-31"]

    audit_export = client.post(
        f"/workspaces/{society_id}/export",
        json={"months": ["2026-04", "2027-03"]},
    )
    assert audit_export.status_code == 200
    audit_data = audit_export.json()
    audit_workbook = openpyxl.load_workbook(audit_data["excel_path"], data_only=True)
    try:
        summary = audit_workbook["Executive Summary & Tie-Out"]
        assert summary["D5"].value == 990.0
        assert summary["G5"].value == 975.0
    finally:
        audit_workbook.close()
    assert "₹990.00" in audit_data["report_markdown"]
    assert "₹975.00" in audit_data["report_markdown"]
    assert "full imported source statement" in audit_data["report_markdown"]

    mismatch = client.post(
        f"/workspaces/{society_id}/import",
        json={"fy_start_year": 2025, "tracker_paths": [str(tracker)]},
    )
    assert mismatch.status_code == 400


def test_findings_summary_counts_months_per_area(tmp_path: Path):
    client, soc_id = findings_workspace(
        tmp_path,
        [
            "2026-04-05,April,Q2,Utilities,Power,Power bill,30000,NEFT,BESCOM,,",
            "2026-05-05,May,Q2,Utilities,Power,Power bill,40000,NEFT,BESCOM,,",
        ],
    )
    assert client.post(f"/workspaces/{soc_id}/reconcile-all").status_code == 200
    r = client.get(f"/workspaces/{soc_id}/findings/summary")
    assert r.status_code == 200
    areas = {a["area"]: a for a in r.json()["areas"]}
    appr = areas["Approval Control"]
    assert appr["months"] == 2
    assert appr["month_keys"] == ["2026-04", "2026-05"]
    assert appr["total_impact_paise"] == 7_000_000
    assert appr["severity"] == "High"
    ordered = r.json()["areas"]
    assert [a["months"] for a in ordered] == sorted((a["months"] for a in ordered), reverse=True)


def test_findings_summary_empty(tmp_path: Path):
    client, soc_id = findings_workspace(
        tmp_path, ["2026-04-05,April,Q2,Utilities,Power,Power bill,1000,Cash,BESCOM,,"]
    )
    r = client.get(f"/workspaces/{soc_id}/findings/summary")
    assert r.status_code == 200
    assert r.json() == {"areas": []}
