from pathlib import Path

from fastapi.testclient import TestClient

from rwa_audit.api.app import create_app
from rwa_audit.db import content_hash


def seed_society(db, tmp_path: Path):
    soc_id = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir, opening_petty_cash_paise) VALUES (?, ?, ?, ?)",
        ("Sanvi", "FY 2026-27", str(tmp_path), 500000),  # ₹5,000 opening petty cash
    ).lastrowid
    corp_id = db.execute(
        "INSERT INTO bank_accounts (society_id, account_no, account_name, fund_type) VALUES (?, ?, ?, ?)",
        (soc_id, "743001000468", "SANVI CORPUS", "CORPUS"),
    ).lastrowid
    oper_id = db.execute(
        "INSERT INTO bank_accounts (society_id, account_no, account_name, fund_type) VALUES (?, ?, ?, ?)",
        (soc_id, "743001000469", "SANVI OPERATING", "OPERATING"),
    ).lastrowid
    return soc_id, corp_id, oper_id


def add_bank_txn(db, acct_id, txn_date, txn_id, narration, debit_p=0, credit_p=0, bal_p=10000000):
    ck = content_hash(acct_id, txn_date, txn_id, debit_p, credit_p, bal_p)
    return db.execute(
        """
        INSERT INTO bank_transactions (
            account_id, content_key, sno, txn_date, txn_id, narration,
            debit_paise, credit_paise, running_balance_paise, month_key
        ) VALUES (?, ?, 1, ?, ?, ?, ?, ?, ?, ?)
        """,
        (acct_id, ck, txn_date, txn_id, narration, debit_p, credit_p, bal_p, txn_date[:7]),
    ).lastrowid


def add_expense(db, soc_id, txn_date, amount_p, vendor, desc, cat="Utilities", method="NEFT", approved="", is_nt=0):
    ck = content_hash(soc_id, txn_date, amount_p, method, vendor, desc, is_nt)
    return db.execute(
        """
        INSERT INTO expense_entries (
            society_id, content_key, source_row_no, txn_date, month_key,
            category, description, amount_paise, payment_method, vendor_name,
            approved_by, is_non_expense_transfer
        ) VALUES (?, ?, 2, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (soc_id, ck, txn_date, txn_date[:7], cat, desc, amount_p, method, vendor, approved, is_nt),
    ).lastrowid


def findings_workspace(tmp_path: Path, rows: list[str]):
    ws_dir = tmp_path / "ws"
    ws_dir.mkdir()
    (ws_dir / "Expense_tracker_2026.csv").write_text(
        "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By\n"
        + "\n".join(rows)
        + "\n",
        encoding="utf-8",
    )
    client = TestClient(create_app(data_dir=tmp_path / "appdata"))
    soc_id = client.post(
        "/workspaces/open",
        json={
            "workspace_dir": str(ws_dir),
            "society_name": "Sanvi",
            "financial_year": "FY 2026-27",
            "opening_petty_cash_inr": 5000,
        },
    ).json()["society_id"]
    imported = client.post(
        f"/workspaces/{soc_id}/import",
        json={"fy_start_year": 2026, "bank_pdf_paths": [], "tracker_paths": [str(ws_dir / "Expense_tracker_2026.csv")]},
    )
    assert imported.status_code == 200
    return client, soc_id
