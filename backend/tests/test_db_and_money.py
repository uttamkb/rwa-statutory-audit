from decimal import Decimal
from pathlib import Path
from rwa_audit.money import to_paise, from_paise, format_inr
from rwa_audit.db import init_db, content_hash


def test_money_exact_paise_conversion():
    assert to_paise("109217.00") == 10921700
    assert to_paise("5,00,011.80") == 50001180
    assert to_paise("₹ 1,56,936") == 15693600
    assert to_paise(None) == 0
    assert to_paise("") == 0
    assert from_paise(50001180) == Decimal("500011.80")
    assert format_inr(10921700) == "₹1,09,217.00"
    assert format_inr(-50000) == "-₹500.00"


def test_init_db_creates_all_tables_idempotently(tmp_path: Path):
    db_file = tmp_path / "rwa_audit.db"
    conn = init_db(db_file)
    conn.close()
    conn = init_db(db_file)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    expected = {
        "societies",
        "bank_accounts",
        "bank_transactions",
        "expense_entries",
        "credit_card_items",
        "vouchers",
        "reconciliation_matches",
        "monthly_overrides",
        "audit_findings",
        "sync_log",
        "expense_tracker_sync_queue",
    }
    assert expected.issubset(tables)
    assert content_hash("2026-04-02", 1000000, "CCTV") == content_hash("2026-04-02", "1000000", "cctv ")
    conn.close()
