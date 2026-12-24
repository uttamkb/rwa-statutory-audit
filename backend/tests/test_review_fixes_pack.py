from pathlib import Path

import openpyxl
import pytest
from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from helpers import add_bank_txn, add_expense, findings_workspace, seed_society
from rwa_audit.db import init_db
from rwa_audit.engine.income import classify_credit
from rwa_audit.exporters.statements import build_statements
from rwa_audit.licensing import issue_licence, verify_licence


def _db(tmp_path):
    db = init_db(tmp_path / "r.db")
    soc, corp, oper = seed_society(db, tmp_path)
    return db, soc, corp, oper


# C1 -------------------------------------------------------------------------
def test_idle_account_balance_is_carried_not_zeroed(tmp_path: Path):
    db, soc, corp, oper = _db(tmp_path)
    add_bank_txn(db, corp, "2026-03-20", "P1", "prior FY row", credit_p=10, bal_p=5000000)  # ₹50,000 corpus
    add_bank_txn(db, oper, "2026-04-05", "M1", "UPI/1/A-101", credit_p=100000, bal_p=1100000)
    st = build_statements(db, soc, ["2026-04"])
    corpus = next(a for a in st["accounts"] if a["fund_type"] == "CORPUS")
    assert (corpus["opening_paise"], corpus["closing_paise"]) == (5000000, 5000000)
    assert st["closing_total_paise"] == 5000000 + 1100000


def test_account_with_no_history_is_flagged_incomplete(tmp_path: Path):
    db, soc, corp, oper = _db(tmp_path)
    add_bank_txn(db, oper, "2026-04-05", "M1", "UPI/1/A-101", credit_p=100000, bal_p=1100000)
    st = build_statements(db, soc, ["2026-04"])
    assert st["incomplete_accounts"] == [next(a["account_no"] for a in st["accounts"] if a["fund_type"] == "CORPUS")]


# I1 / I2 / I3 ------------------------------------------------------------------
@pytest.mark.parametrize("n", ["Int.Pd on FD 1234", "FD INTEREST", "INTEREST ON FD A/C 99", "TDR INT", "SB INT"])
def test_fd_interest_is_interest(n):
    assert classify_credit(n, "CORPUS") == "INTEREST"


def test_fd_redemption_without_interest_stays_transfer():
    assert classify_credit("FD MATURITY PROCEEDS", "CORPUS") == "TRANSFER"


def test_bounced_payment_pair_is_not_income():
    assert classify_credit("NEFT RETURN", "OPERATING", "REVERSAL") == "TRANSFER"


@pytest.mark.parametrize("n", ["INF/INFT/0012 from corpus", "INTERNAL TRF 743001000468", "SELF TRF corpus sweep"])
def test_unpaired_internal_transfer_narration_is_transfer(n):
    assert classify_credit(n, "OPERATING") == "TRANSFER"


def test_upi_credit_mentioning_society_name_is_still_maintenance():
    assert classify_credit("UPI/123/Sanvi A-101 maintenance", "OPERATING") == "MAINTENANCE"


# I4 -----------------------------------------------------------------------------
def test_gap_month_is_reported(tmp_path: Path):
    db, soc, corp, oper = _db(tmp_path)
    add_bank_txn(db, oper, "2026-04-05", "A", "UPI/1/x", credit_p=1000, bal_p=101000)
    add_bank_txn(db, oper, "2026-05-05", "B", "UPI/2/x", credit_p=500000, bal_p=601000)
    add_bank_txn(db, oper, "2026-06-05", "C", "UPI/3/x", credit_p=1000, bal_p=602000)
    st = build_statements(db, soc, ["2026-04", "2026-06"])
    assert st["gap_months"] == ["2026-05"]
    assert build_statements(db, soc, ["2026-04", "2026-05", "2026-06"])["gap_months"] == []


# I6 -----------------------------------------------------------------------------
def test_income_excludes_corpus_and_refunds_but_receipts_keep_them(tmp_path: Path):
    db, soc, corp, oper = _db(tmp_path)
    add_bank_txn(db, oper, "2026-04-02", "M1", "UPI/1/A-101", credit_p=300000, bal_p=1300000)
    add_bank_txn(db, corp, "2026-04-03", "K1", "corpus contribution NEFT", credit_p=700000, bal_p=900000)
    add_bank_txn(db, oper, "2026-04-04", "R1", "REFUND from vendor", credit_p=20000, bal_p=1320000)
    add_expense(db, soc, "2026-04-05", 100000, "BESCOM", "power")
    st = build_statements(db, soc, ["2026-04"])
    assert st["total_receipts_paise"] == 1020000
    assert st["income"] == [{"category": "MAINTENANCE", "amount_paise": 300000}]
    assert {r["category"] for r in st["non_income_receipts"]} == {"CORPUS_FUND", "REFUND"}
    assert st["total_income_paise"] == 300000
    assert st["surplus_paise"] == 300000 - 100000


# I7 -----------------------------------------------------------------------------
def test_licence_survives_fy_label_spelling():
    priv = Ed25519PrivateKey.generate()
    pem = priv.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption())
    key = issue_licence(pem, "Sanvi", "FY 2026-27")
    for label in ("2026-27", "FY 2026-2027", "fy 2026-27", "FY 2026/27"):
        try:
            ok, _ = verify_licence(key, "Sanvi", label, priv.public_key())
        except Exception:
            ok = False
        assert ok, label


# I8 -----------------------------------------------------------------------------
def test_draft_banner_in_cell_a1_of_every_sheet(tmp_path: Path):
    client, soc_id = findings_workspace(tmp_path, ["2026-04-05,April,Q2,Utilities,Diesel,Diesel,1000,NEFT,Surya,,"])
    body = client.post(f"/workspaces/{soc_id}/export", json={"months": ["2026-04"]}).json()
    wb = openpyxl.load_workbook(body["excel_path"])
    for ws in wb.worksheets:
        row1 = " ".join(str(c.value) for c in ws[1] if c.value)
        assert "DRAFT — UNLICENSED COPY" in row1, ws.title


# ---- deferred minors ----------------------------------------------------------
LINE = "© 2026 Uttam Kumar Barik · Support: uttamkb@gmail.com"


def test_agm_exports_carry_copyright(tmp_path: Path):
    client, soc_id = findings_workspace(tmp_path, ["2026-04-05,April,Q2,Utilities,Diesel,Diesel,1000,NEFT,Surya,,"])
    body = client.post(f"/workspaces/{soc_id}/agm-budget-insights").json()
    assert body["report_markdown"].rstrip().endswith(LINE)
    wb = openpyxl.load_workbook(body["excel_path"])
    assert any(c.value == LINE for ws in wb.worksheets for row in ws.iter_rows() for c in row)


def test_fingerprint_covers_signoff_facts(tmp_path: Path):
    db, soc, corp, oper = _db(tmp_path)
    before = build_statements(db, soc, ["2026-04"])["fingerprint"]
    db.execute(
        "INSERT INTO audit_findings (society_id, month_key, severity, area, finding) VALUES (?, '2026-04', 'High', 'x', 'y')",
        (soc,),
    )
    db.commit()
    assert build_statements(db, soc, ["2026-04"])["fingerprint"] != before


def test_months_param_edge_cases(tmp_path: Path):
    client, soc_id = findings_workspace(tmp_path, ["2026-04-05,April,Q2,Utilities,Diesel,Diesel,1000,NEFT,Surya,,"])
    blank = client.get(f"/workspaces/{soc_id}/statements").json()
    assert client.get(f"/workspaces/{soc_id}/statements?months=,,").json() == blank
    bad = client.get(f"/workspaces/{soc_id}/statements?months=2026-4")
    assert bad.status_code == 400 and "not a valid month" in bad.json()["detail"]


def test_statement_reads_do_not_reconcile_again_when_nothing_changed(tmp_path: Path, monkeypatch):
    import rwa_audit.api.app as app_mod

    client, soc_id = findings_workspace(tmp_path, ["2026-04-05,April,Q2,Utilities,Diesel,Diesel,1000,NEFT,Surya,,"])
    calls = []
    real = app_mod.reconcile_month
    monkeypatch.setattr(app_mod, "reconcile_month", lambda *a, **k: (calls.append(a[2]), real(*a, **k))[1])
    for _ in range(3):
        assert client.get(f"/workspaces/{soc_id}/statements?months=2026-04").status_code == 200
        assert client.get(f"/workspaces/{soc_id}/income?months=2026-04").status_code == 200
    assert len(calls) <= 1


def test_neft_reversal_charges_is_not_a_refund():
    assert classify_credit("NEFT REV CHGS", "OPERATING") == "MAINTENANCE"
    assert classify_credit("PAYMENT REVERSAL", "OPERATING") == "REFUND"
