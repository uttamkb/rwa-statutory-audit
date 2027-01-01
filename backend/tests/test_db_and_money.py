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
def test_receipt_review_migration_preserves_existing_links(tmp_path: Path):
    db_file = tmp_path / "legacy.db"
    conn = init_db(db_file)
    conn.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES ('Test', 'FY 2026-27', '/legacy')"
    )
    conn.execute(
        "INSERT INTO expense_entries (society_id, content_key, txn_date, month_key) VALUES (1, 'expense', '2026-04-01', '2026-04')"
    )
    conn.execute(
        "INSERT INTO vouchers (society_id, voucher_code, month_key, file_path, file_name, file_hash) "
        "VALUES (1, 'bill', '2026-04', '/bill', 'bill.pdf', 'bill-hash')"
    )
    conn.execute(
        "INSERT INTO reconciliation_matches (society_id, month_key, expense_entry_id, voucher_id, match_tier) "
        "VALUES (1, '2026-04', 1, 1, 'AUTO_VOUCHER')"
    )
    conn.execute(
        "INSERT INTO monthly_overrides (society_id, month_key, target_type, target_content_key, resolution_type) "
        "VALUES (1, '2026-04', 'EXPENSE_ENTRY', 'expense', 'CHECKED')"
    )
    conn.execute("DROP TABLE IF EXISTS receipt_reviews")
    conn.commit()
    conn.close()

    for _ in range(2):
        conn = init_db(db_file)
        assert conn.execute("SELECT COUNT(*) FROM reconciliation_matches").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM monthly_overrides").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM receipt_reviews").fetchone()[0] == 0
        conn.close()


def test_card_schema_migrates_existing_database_twice(tmp_path: Path):
    db_file = tmp_path / "legacy-card.db"
    conn = init_db(db_file)
    conn.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES ('Test', 'FY 2026-27', '/legacy-card')"
    )
    conn.execute(
        "INSERT INTO credit_card_items (society_id, content_key, txn_date, merchant) VALUES (1, 'legacy-line', '2026-04-01', 'Merchant')"
    )
    conn.commit()
    conn.close()

    for _ in range(2):
        conn = init_db(db_file)
        assert conn.execute("SELECT COUNT(*) FROM credit_card_items").fetchone()[0] == 1
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert {"card_statements", "card_statement_lines", "card_statement_sources", "card_decisions"} <= tables
        conn.close()
