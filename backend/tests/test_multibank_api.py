from pathlib import Path
from fastapi.testclient import TestClient

from rwa_audit.api.app import create_app


def test_multibank_api_detection_import_custom_mapping_and_fund_toggle(tmp_path: Path):
    ws = tmp_path / "multibank_ws"
    (ws / "statements").mkdir(parents=True)
    (ws / "register").mkdir(parents=True)

    # 1. Standard HDFC CSV in root (must be auto-detected as Bank Statement, NOT Expense Tracker!)
    (ws / "HDFC_Operating.csv").write_text(
        "HDFC BANK\n"
        "Account No: 50100112233445\n"
        "Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
        "05/04/2026,NEFT-BESCOM POWER,R1,05/04/2026,15000.00,0.00,485000.00\n",
        encoding="utf-8",
    )

    # 2. Unrecognized Coop Bank CSV inside statements/ -> must return unmapped_bank_files!
    (ws / "statements" / "CoopBank_Weird.csv").write_text(
        "PostingDay,MemoText,OutflowCol,InflowCol,EndBalCol\n"
        "2026-04-10,Housekeeping Garbage Bags,8500,0,191500\n",
        encoding="utf-8",
    )

    # 3. Expense Tracker in register/
    (ws / "register" / "Expense_tracker_2026.csv").write_text(
        "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By\n"
        "2026-04-05,April,Q1,Utilities,Electricity,BESCOM Power,15000,NEFT,BESCOM,,Treasurer\n"
        "2026-04-10,April,Q1,Housekeeping,Cleaning,Garbage Bags,8500,UPI,Cleaning Mart,,Manager\n",
        encoding="utf-8",
    )

    app = create_app(data_dir=tmp_path / "data")
    client = TestClient(app)

    open_resp = client.post(
        "/workspaces/open",
        json={"workspace_dir": str(ws), "society_name": "MultiBank RWA", "financial_year": "FY 2026-27"},
    )
    assert open_resp.status_code == 200
    soc_id = open_resp.json()["society_id"]
    detected = open_resp.json()["detected_files"]
    assert len(detected["bank_pdfs"]) == 2  # both HDFC_Operating.csv and statements/CoopBank_Weird.csv!
    assert len(detected["trackers"]) == 1   # ONLY register/Expense_tracker_2026.csv!

    # First import: HDFC imports cleanly, CoopBank returned in unmapped_bank_files
    imp1 = client.post(f"/workspaces/{soc_id}/import", json={"fy_start_year": 2026})
    assert imp1.status_code == 200, imp1.text
    b1 = imp1.json()
    assert len(b1["bank_statements"]) == 1
    assert b1["bank_statements"][0]["bank_name"] == "HDFC Bank"
    assert b1["bank_statements"][0]["account_id"] >= 1
    assert len(b1["unmapped_bank_files"]) == 1
    unmapped = b1["unmapped_bank_files"][0]
    assert unmapped["file_name"] == "CoopBank_Weird.csv"

    # Save 1-time column mapping profile for CoopBank
    prof_resp = client.post(
        f"/workspaces/{soc_id}/bank-csv-profiles",
        json={
            "header_signature": unmapped["header_signature"],
            "bank_name": "Karnataka Coop Bank",
            "account_no": "COOP-887766",
            "fund_type": "OPERATING",
            "mapping": {
                "date_col": "PostingDay",
                "narration_col": "MemoText",
                "debit_col": "OutflowCol",
                "credit_col": "InflowCol",
                "balance_col": "EndBalCol",
            },
        },
    )
    assert prof_resp.status_code == 200, prof_resp.text

    # Re-import: now BOTH accounts import with 0 unmapped files!
    imp2 = client.post(f"/workspaces/{soc_id}/import", json={"fy_start_year": 2026})
    assert imp2.status_code == 200, imp2.text
    b2 = imp2.json()
    assert len(b2["unmapped_bank_files"]) == 0
    assert len(b2["bank_statements"]) == 2
    coop_acc = [s for s in b2["bank_statements"] if s["bank_name"] == "Karnataka Coop Bank"][0]

    # Reconcile April -> 0 Fund Separation findings when CoopBank is OPERATING
    rec = client.post(f"/workspaces/{soc_id}/reconcile-all")
    assert rec.status_code == 200
    apr_before = client.get(f"/workspaces/{soc_id}/months/2026-04").json()
    assert not any(f["area"] == "Fund Separation" for f in apr_before["findings"])

    # Toggle CoopBank to CORPUS -> Fund Separation control MUST auto-refresh immediately!
    tog = client.post(
        f"/workspaces/{soc_id}/accounts/{coop_acc['account_id']}/fund-type",
        json={"fund_type": "CORPUS"},
    )
    assert tog.status_code == 200
    apr_after = client.get(f"/workspaces/{soc_id}/months/2026-04").json()
    assert any(f["area"] == "Fund Separation" for f in apr_after["findings"])
