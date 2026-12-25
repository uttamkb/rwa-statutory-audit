"""Real-PDF (unmocked pdfplumber) tests for HDFC Bank and SBI statement parsers."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from bank_pdf_fixtures import write_multipage_table_pdf
from rwa_audit.api.app import create_app
from rwa_audit.parsers.balance_check import BalanceMismatchError
from rwa_audit.parsers.hdfc_bank import HdfcBankParser
from rwa_audit.parsers.sbi_bank import SbiBankParser

_HDFC_COLS = [
    ("Date", 65.0),
    ("Narration", 245.0),
    ("Chq./Ref.No.", 95.0),
    ("Value Dt", 65.0),
    ("Withdrawal Amt.", 95.0),
    ("Deposit Amt.", 95.0),
    ("Closing Balance", 110.0),
]

_SBI_COLS = [
    ("Txn Date", 75.0),
    ("Value Date", 75.0),
    ("Description", 230.0),
    ("Ref No./Cheque No.", 95.0),
    ("Debit", 95.0),
    ("Credit", 95.0),
    ("Balance", 110.0),
]


def _build_hdfc_multipage_pdf(path: Path, *, corrupt_last_paisa: bool = False) -> Path:
    header_p1 = [
        "HDFC BANK LIMITED",
        "Account Branch : WHITEFIELD BENGALURU",
        "Account Name : GREENWOODS RESIDENCY ASSOCIATION",
        "Account No : 50100234567890",
        "RTGS/NEFT IFSC : HDFC0000123",
        "Statement From : 01/04/2026 To : 31/05/2026",
    ]
    rows_p1 = [
        ["02/04/26", "NEFT CR-MAINTENANCE\nCOLLECTION APR", "N09226001", "02/04/26", "", "1,50,000.00", "6,50,000.00"],
        ["05/04/26", "NEFT DR-BESCOM\nCOMMON AREA POWER", "N09526002", "05/04/26", "45,250.50", "", "6,04,749.50"],
    ]
    final_bal = "5,68,353.51" if corrupt_last_paisa else "5,68,353.50"
    header_p2 = ["HDFC BANK LIMITED - Statement Continuation (Page 2)"]
    rows_p2 = [
        ["12/05/26", "NEFT DR-SURYA POWER\nDG DIESEL 400L", "N13226003", "12/05/26", "36,396.00", "", final_bal],
    ]
    return write_multipage_table_pdf(
        path,
        [(header_p1, _HDFC_COLS, rows_p1), (header_p2, _HDFC_COLS, rows_p2)],
    )


def _build_sbi_multipage_pdf(path: Path, *, corrupt_last_paisa: bool = False) -> Path:
    header_p1 = [
        "STATE BANK OF INDIA",
        "Account Name : GREENWOODS RESIDENCY CORPUS FUND",
        "Account Number : 00000038123456789",
        "IFS Code : SBIN0004321",
        "Account Statement from 1 Apr 2026 to 31 May 2026",
    ]
    rows_p1 = [
        ["03 Apr 2026", "03 Apr 2026", "BY TRANSFER-CORPUS\nCONTRIBUTION Q1", "SBINR101", "", "2,00,000.00", "12,00,000.00"],
        ["15 Apr 2026", "15 Apr 2026", "TO TRANSFER-LIFT\nMODERNIZATION ADV", "SBINR102", "85,000.00", "", "11,15,000.00"],
    ]
    final_bal = "10,65,000.01" if corrupt_last_paisa else "10,65,000.00"
    header_p2 = ["STATE BANK OF INDIA - Page 2"]
    rows_p2 = [
        ["20 May 2026", "20 May 2026", "TO TRANSFER-STP\nPUMP OVERHAUL", "SBINR103", "50,000.00", "", final_bal],
    ]
    return write_multipage_table_pdf(
        path,
        [(header_p1, _SBI_COLS, rows_p1), (header_p2, _SBI_COLS, rows_p2)],
    )


def test_hdfc_real_multipage_pdf_parses_through_pdfplumber_and_verifies_balance(tmp_path: Path):
    pdf_path = _build_hdfc_multipage_pdf(tmp_path / "HDFC_Operating_FY26_27.pdf")
    parser = HdfcBankParser()

    assert parser.can_parse(pdf_path) is True
    res = parser.parse(pdf_path)

    assert res.account.bank_name == "HDFC Bank"
    assert res.account.account_no == "50100234567890"
    assert res.account.fund_type == "OPERATING"
    assert res.balance_verified is True
    assert res.variance_paise == 0
    assert res.opening_balance_paise == 50_000_000
    assert res.closing_balance_paise == 56_835_350
    assert len(res.transactions) == 3
    assert [t.source_page for t in res.transactions] == [1, 1, 2]
    assert "COMMON AREA POWER" in res.transactions[1].narration
    assert res.transactions[2].txn_date == "2026-05-12"
    assert res.transactions[2].debit_paise == 3_639_600

    bad_pdf = _build_hdfc_multipage_pdf(tmp_path / "HDFC_Corrupt.pdf", corrupt_last_paisa=True)
    with pytest.raises(BalanceMismatchError):
        parser.parse(bad_pdf)


def test_sbi_real_multipage_pdf_parses_through_pdfplumber_and_verifies_balance(tmp_path: Path):
    pdf_path = _build_sbi_multipage_pdf(tmp_path / "SBI_Corpus_FY26_27.pdf")
    parser = SbiBankParser()

    assert parser.can_parse(pdf_path) is True
    res = parser.parse(pdf_path)

    assert res.account.bank_name == "SBI"
    assert res.account.account_no == "00000038123456789"
    assert res.account.fund_type == "CORPUS"
    assert res.balance_verified is True
    assert res.variance_paise == 0
    assert res.opening_balance_paise == 100_000_000
    assert res.closing_balance_paise == 106_500_000
    assert len(res.transactions) == 3
    assert [t.source_page for t in res.transactions] == [1, 1, 2]
    assert "STP PUMP OVERHAUL" in res.transactions[2].narration

    bad_pdf = _build_sbi_multipage_pdf(tmp_path / "SBI_Corrupt.pdf", corrupt_last_paisa=True)
    with pytest.raises(BalanceMismatchError):
        parser.parse(bad_pdf)


def test_workspace_import_autodetects_real_hdfc_and_sbi_pdfs_end_to_end(tmp_path: Path):
    ws = tmp_path / "multibank_pdf_ws"
    (ws / "statements").mkdir(parents=True)
    (ws / "register").mkdir(parents=True)

    _build_hdfc_multipage_pdf(ws / "statements" / "HDFC_Operating.pdf")
    _build_sbi_multipage_pdf(ws / "statements" / "SBI_Corpus.pdf")
    (ws / "register" / "Expense_tracker_2026.csv").write_text(
        "date,Category,Description,Amount,Payment Method,Vendor Name,Approved By\n"
        "2026-04-05,Utilities,BESCOM Power,45250.50,NEFT,BESCOM,Treasurer\n"
        "2026-05-12,Utilities,DG Diesel,36396.00,NEFT,Surya Power,Treasurer\n",
        encoding="utf-8",
    )

    client = TestClient(create_app(data_dir=tmp_path / "appdata"))
    opened = client.post(
        "/workspaces/open",
        json={
            "workspace_dir": str(ws),
            "society_name": "Greenwoods RWA",
            "financial_year": "FY 2026-27",
        },
    )
    assert opened.status_code == 200
    soc_id = opened.json()["society_id"]
    assert len(opened.json()["detected_files"]["bank_pdfs"]) == 2

    imported = client.post(f"/workspaces/{soc_id}/import", json={"fy_start_year": 2026})
    assert imported.status_code == 200
    banks = {b["bank_name"]: b for b in imported.json()["bank_statements"]}
    assert set(banks) == {"HDFC Bank", "SBI"}
    assert banks["HDFC Bank"]["balance_verified"] is True
    assert banks["SBI"]["fund_type"] == "CORPUS"

    reconciled = client.post(f"/workspaces/{soc_id}/reconcile-all")
    assert reconciled.status_code == 200


_LOCAL_HDFC_PDF = Path(os.environ.get("RWA_REAL_HDFC_PDF", ""))
_LOCAL_SBI_PDF = Path(os.environ.get("RWA_REAL_SBI_PDF", ""))


@pytest.mark.skipif(not _LOCAL_HDFC_PDF.is_file(), reason="Set RWA_REAL_HDFC_PDF to test a real HDFC PDF")
def test_optional_local_real_hdfc_pdf():
    parser = HdfcBankParser()
    assert parser.can_parse(_LOCAL_HDFC_PDF) is True
    res = parser.parse(_LOCAL_HDFC_PDF)
    assert res.balance_verified is True and res.variance_paise == 0


@pytest.mark.skipif(not _LOCAL_SBI_PDF.is_file(), reason="Set RWA_REAL_SBI_PDF to test a real SBI PDF")
def test_optional_local_real_sbi_pdf():
    parser = SbiBankParser()
    assert parser.can_parse(_LOCAL_SBI_PDF) is True
    res = parser.parse(_LOCAL_SBI_PDF)
    assert res.balance_verified is True and res.variance_paise == 0
