from pathlib import Path
import pytest

from rwa_audit.db import init_db
from rwa_audit.parsers.balance_check import BalanceMismatchError, verify_running_balances
from rwa_audit.parsers.base import ParsedBankTxn
from rwa_audit.parsers.registry import is_bank_statement_spreadsheet


def test_verify_running_balances_chronological_reverse_and_mismatch():
    # Chronological: opening 1000.00 -> +500.00 = 1500.00 -> -200.50 = 1299.50
    txns_asc = [
        ParsedBankTxn(1, "T1", "2026-04-01", "", "Credit", 0, 50000, 150000, 1),
        ParsedBankTxn(2, "T2", "2026-04-02", "", "Debit", 20050, 0, 129950, 1),
    ]
    opening, closing, debits, credits, ordered = verify_running_balances(txns_asc, "asc.csv")
    assert opening == 100000
    assert closing == 129950
    assert debits == 20050
    assert credits == 50000
    assert [t.txn_id for t in ordered] == ["T1", "T2"]

    # Reverse-chronological (newest-first): auto-reversed and verified to 0 paise!
    txns_desc = list(reversed(txns_asc))
    opening2, closing2, debits2, credits2, ordered2 = verify_running_balances(txns_desc, "desc.csv")
    assert opening2 == 100000
    assert closing2 == 129950
    assert debits2 == 20050
    assert credits2 == 50000
    assert [t.txn_id for t in ordered2] == ["T1", "T2"]

    # 1-paisa mismatch raises BalanceMismatchError
    bad = [
        ParsedBankTxn(1, "T1", "2026-04-01", "", "Credit", 0, 50000, 150000, 1),
        ParsedBankTxn(2, "T2", "2026-04-02", "", "Debit", 20050, 0, 129951, 1),
    ]
    with pytest.raises(BalanceMismatchError):
        verify_running_balances(bad, "bad.csv")


def test_bank_csv_profiles_table_and_spreadsheet_disambiguation(tmp_path: Path):
    conn = init_db(tmp_path / "mb.db")
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "bank_csv_profiles" in tables
    conn.close()

    bank_csv = tmp_path / "hdfc_stmt.csv"
    bank_csv.write_text(
        "Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
        "01/04/26,NEFT-BESCOM,REF1,01/04/26,94559.00,0.00,655441.00\n",
        encoding="utf-8",
    )
    assert is_bank_statement_spreadsheet(bank_csv) is True

    tracker_csv = tmp_path / "Expense_tracker_2026.csv"
    tracker_csv.write_text(
        "date,Month,Quarter,Category,Subcategory,Description,Amount,Payment Method,Vendor Name,Receipt Number,Approved By\n"
        "2026-04-05,April,Q1,Utilities,Electricity,Bescom,94559,NEFT,BESCOM,,Treasurer\n",
        encoding="utf-8",
    )
    assert is_bank_statement_spreadsheet(tracker_csv) is False
