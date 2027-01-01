"""SQLite database initialization, schema migrations, and content-hash helpers."""

from __future__ import annotations

import hashlib
import re
import sqlite3
from pathlib import Path

_WS_RE = re.compile(r"\s+")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS societies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    financial_year TEXT NOT NULL,
    workspace_dir TEXT NOT NULL UNIQUE,
    corpus_account_no TEXT DEFAULT '',
    operating_account_no TEXT DEFAULT '',
    opening_petty_cash_paise INTEGER NOT NULL DEFAULT 0,
    approval_threshold_paise INTEGER NOT NULL DEFAULT 2500000,
    drive_folder_id TEXT DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS bank_accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    society_id INTEGER NOT NULL REFERENCES societies(id) ON DELETE CASCADE,
    account_no TEXT NOT NULL,
    account_name TEXT NOT NULL,
    fund_type TEXT NOT NULL CHECK (fund_type IN ('CORPUS', 'OPERATING')),
    bank_name TEXT NOT NULL DEFAULT 'ICICI Bank',
    opening_balance_paise INTEGER NOT NULL DEFAULT 0,
    closing_balance_paise INTEGER NOT NULL DEFAULT 0,
    statement_start TEXT DEFAULT '',
    statement_end TEXT DEFAULT '',
    balance_verified INTEGER NOT NULL DEFAULT 0,
    UNIQUE(society_id, account_no)
);

CREATE TABLE IF NOT EXISTS bank_transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES bank_accounts(id) ON DELETE CASCADE,
    content_key TEXT NOT NULL,
    sno INTEGER,
    txn_date TEXT NOT NULL,
    txn_id TEXT NOT NULL DEFAULT '',
    cheque_no TEXT NOT NULL DEFAULT '',
    narration TEXT NOT NULL DEFAULT '',
    debit_paise INTEGER NOT NULL DEFAULT 0,
    credit_paise INTEGER NOT NULL DEFAULT 0,
    running_balance_paise INTEGER NOT NULL DEFAULT 0,
    source_file TEXT NOT NULL DEFAULT '',
    source_page INTEGER NOT NULL DEFAULT 0,
    month_key TEXT NOT NULL,
    classification TEXT NOT NULL DEFAULT 'UNMATCHED',
    UNIQUE(account_id, content_key)
);

CREATE TABLE IF NOT EXISTS expense_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    society_id INTEGER NOT NULL REFERENCES societies(id) ON DELETE CASCADE,
    content_key TEXT NOT NULL UNIQUE,
    source TEXT NOT NULL DEFAULT 'IMPORTED_XLSX',
    source_sheet TEXT NOT NULL DEFAULT '',
    source_row_no INTEGER NOT NULL DEFAULT 0,
    txn_date TEXT NOT NULL,
    month_key TEXT NOT NULL,
    quarter TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    subcategory TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    amount_paise INTEGER NOT NULL DEFAULT 0,
    payment_method TEXT NOT NULL DEFAULT '',
    vendor_name TEXT NOT NULL DEFAULT '',
    receipt_no TEXT NOT NULL DEFAULT '',
    approved_by TEXT NOT NULL DEFAULT '',
    is_non_expense_transfer INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS expense_advances (
    expense_entry_id INTEGER PRIMARY KEY REFERENCES expense_entries(id) ON DELETE CASCADE,
    agreed_total_paise INTEGER NOT NULL CHECK (agreed_total_paise > 0)
);

CREATE TABLE IF NOT EXISTS pdf_passwords (
    society_id INTEGER NOT NULL REFERENCES societies(id) ON DELETE CASCADE,
    file_name TEXT NOT NULL,
    password TEXT NOT NULL,
    PRIMARY KEY (society_id, file_name)
);

CREATE TABLE IF NOT EXISTS credit_card_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    society_id INTEGER NOT NULL REFERENCES societies(id) ON DELETE CASCADE,
    content_key TEXT NOT NULL UNIQUE,
    statement_file TEXT NOT NULL DEFAULT '',
    statement_month TEXT NOT NULL DEFAULT '',
    txn_date TEXT NOT NULL,
    merchant TEXT NOT NULL DEFAULT '',
    amount_paise INTEGER NOT NULL DEFAULT 0,
    linked_bank_txn_id INTEGER REFERENCES bank_transactions(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS vouchers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    society_id INTEGER NOT NULL REFERENCES societies(id) ON DELETE CASCADE,
    voucher_code TEXT NOT NULL,
    month_key TEXT NOT NULL,
    file_path TEXT NOT NULL,
    file_name TEXT NOT NULL,
    file_hash TEXT NOT NULL,
    file_type TEXT NOT NULL DEFAULT '',
    drive_url TEXT NOT NULL DEFAULT '',
    ocr_vendor TEXT NOT NULL DEFAULT '',
    ocr_date TEXT NOT NULL DEFAULT '',
    ocr_invoice_no TEXT NOT NULL DEFAULT '',
    ocr_amount_paise INTEGER NOT NULL DEFAULT 0,
    ocr_confidence TEXT NOT NULL DEFAULT 'UNREAD',
    ocr_raw_text TEXT NOT NULL DEFAULT '',
    card_manual_details_verified INTEGER NOT NULL DEFAULT 0,
    UNIQUE(society_id, file_hash)
);

CREATE TABLE IF NOT EXISTS receipt_reviews (
    society_id INTEGER NOT NULL REFERENCES societies(id) ON DELETE CASCADE,
    expense_content_key TEXT NOT NULL,
    voucher_file_hash TEXT NOT NULL,
    confirmed_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (society_id, expense_content_key)
);

CREATE TABLE IF NOT EXISTS card_statements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    society_id INTEGER NOT NULL REFERENCES societies(id) ON DELETE CASCADE,
    file_hash TEXT NOT NULL,
    source_path TEXT NOT NULL,
    period_start TEXT,
    period_end TEXT,
    opening_paise INTEGER,
    purchases_paise INTEGER,
    payments_credits_paise INTEGER,
    total_due_paise INTEGER,
    card_ref TEXT,
    issues_json TEXT NOT NULL DEFAULT '[]',
    complete INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    UNIQUE(society_id, file_hash)
);

CREATE TABLE IF NOT EXISTS card_statement_sources (
    society_id INTEGER NOT NULL REFERENCES societies(id) ON DELETE CASCADE,
    source_path TEXT NOT NULL,
    statement_id INTEGER REFERENCES card_statements(id) ON DELETE SET NULL,
    observed_hash TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('readable', 'locked', 'unreadable', 'not_statement')),
    PRIMARY KEY (society_id, source_path)
);

CREATE TABLE IF NOT EXISTS card_statement_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    statement_id INTEGER NOT NULL REFERENCES card_statements(id) ON DELETE CASCADE,
    source_key TEXT NOT NULL,
    page INTEGER NOT NULL,
    line INTEGER NOT NULL,
    txn_date TEXT NOT NULL,
    merchant TEXT NOT NULL,
    amount_paise INTEGER NOT NULL CHECK(amount_paise > 0),
    kind TEXT NOT NULL CHECK(kind IN ('purchase', 'fee', 'payment', 'refund', 'credit_unknown')),
    reference TEXT,
    UNIQUE(statement_id, source_key)
);

CREATE TABLE IF NOT EXISTS card_expense_links (
    line_id INTEGER PRIMARY KEY REFERENCES card_statement_lines(id) ON DELETE CASCADE,
    expense_entry_id INTEGER NOT NULL REFERENCES expense_entries(id) ON DELETE CASCADE,
    origin TEXT NOT NULL CHECK(origin IN ('automatic', 'human')),
    stale INTEGER NOT NULL DEFAULT 0,
    evidence_hash TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS card_receipt_links (
    line_id INTEGER PRIMARY KEY REFERENCES card_statement_lines(id) ON DELETE CASCADE,
    voucher_id INTEGER NOT NULL REFERENCES vouchers(id) ON DELETE CASCADE,
    origin TEXT NOT NULL CHECK(origin IN ('automatic', 'human')),
    stale INTEGER NOT NULL DEFAULT 0,
    evidence_hash TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS card_receipt_active_voucher
    ON card_receipt_links(voucher_id) WHERE stale = 0;

CREATE TABLE IF NOT EXISTS card_settlements (
    statement_id INTEGER PRIMARY KEY REFERENCES card_statements(id) ON DELETE CASCADE,
    bank_txn_id INTEGER NOT NULL REFERENCES bank_transactions(id) ON DELETE CASCADE,
    origin TEXT NOT NULL CHECK(origin IN ('automatic', 'human')),
    stale INTEGER NOT NULL DEFAULT 0,
    evidence_hash TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT ''
);
CREATE UNIQUE INDEX IF NOT EXISTS card_settlement_active_bank
    ON card_settlements(bank_txn_id) WHERE stale = 0;

CREATE TABLE IF NOT EXISTS card_link_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    society_id INTEGER NOT NULL REFERENCES societies(id) ON DELETE CASCADE,
    link_type TEXT NOT NULL,
    target_id INTEGER NOT NULL,
    linked_id INTEGER NOT NULL,
    origin TEXT NOT NULL,
    evidence_hash TEXT NOT NULL,
    note TEXT NOT NULL,
    archived_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS card_decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    society_id INTEGER NOT NULL REFERENCES societies(id) ON DELETE CASCADE,
    action TEXT NOT NULL,
    target_type TEXT NOT NULL DEFAULT 'line',
    target_id INTEGER NOT NULL,
    linked_id INTEGER NOT NULL DEFAULT 0,
    note TEXT NOT NULL DEFAULT '',
    stale INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(society_id, action, target_type, target_id, linked_id)
);

CREATE TABLE IF NOT EXISTS reconciliation_matches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    society_id INTEGER NOT NULL REFERENCES societies(id) ON DELETE CASCADE,
    month_key TEXT NOT NULL,
    bank_txn_id INTEGER REFERENCES bank_transactions(id) ON DELETE CASCADE,
    expense_entry_id INTEGER REFERENCES expense_entries(id) ON DELETE CASCADE,
    voucher_id INTEGER REFERENCES vouchers(id) ON DELETE SET NULL,
    paired_bank_txn_id INTEGER REFERENCES bank_transactions(id) ON DELETE SET NULL,
    match_tier TEXT NOT NULL,
    tds_paise INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'MATCHED',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS monthly_overrides (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    society_id INTEGER NOT NULL REFERENCES societies(id) ON DELETE CASCADE,
    month_key TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target_content_key TEXT NOT NULL,
    resolution_type TEXT NOT NULL,
    linked_content_key TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    resolved_by TEXT NOT NULL DEFAULT 'Auditor',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(society_id, target_type, target_content_key, resolution_type)
);

CREATE TABLE IF NOT EXISTS income_overrides (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    society_id INTEGER NOT NULL REFERENCES societies(id) ON DELETE CASCADE,
    bank_content_key TEXT NOT NULL,
    category TEXT NOT NULL,
    UNIQUE(society_id, bank_content_key)
);

CREATE TABLE IF NOT EXISTS licences (
    society_id INTEGER NOT NULL REFERENCES societies(id) ON DELETE CASCADE,
    fy TEXT NOT NULL,
    key TEXT NOT NULL,
    PRIMARY KEY (society_id, fy)
);

CREATE TABLE IF NOT EXISTS audit_findings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    society_id INTEGER NOT NULL REFERENCES societies(id) ON DELETE CASCADE,
    month_key TEXT NOT NULL,
    severity TEXT NOT NULL,
    area TEXT NOT NULL,
    finding TEXT NOT NULL,
    impact_paise INTEGER NOT NULL DEFAULT 0,
    evidence TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Open',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sync_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    society_id INTEGER NOT NULL REFERENCES societies(id) ON DELETE CASCADE,
    synced_at TEXT NOT NULL DEFAULT (datetime('now')),
    drive_folder_id TEXT NOT NULL DEFAULT '',
    files_uploaded INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'PENDING'
);

CREATE TABLE IF NOT EXISTS sync_manifest (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    society_id INTEGER NOT NULL REFERENCES societies(id) ON DELETE CASCADE,
    relative_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    drive_file_id TEXT NOT NULL,
    drive_folder_id TEXT NOT NULL,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    synced_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(society_id, relative_path)
);

CREATE TABLE IF NOT EXISTS bank_csv_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    society_id INTEGER NOT NULL REFERENCES societies(id) ON DELETE CASCADE,
    header_signature TEXT NOT NULL,
    bank_name TEXT NOT NULL DEFAULT 'Bank',
    account_no TEXT NOT NULL DEFAULT '',
    fund_type TEXT NOT NULL DEFAULT 'OPERATING' CHECK (fund_type IN ('CORPUS', 'OPERATING')),
    mapping_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(society_id, header_signature)
);

CREATE TABLE IF NOT EXISTS expense_tracker_sync_queue (
    society_id INTEGER PRIMARY KEY REFERENCES societies(id) ON DELETE CASCADE,
    last_error TEXT NOT NULL DEFAULT '',
    queued_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_bank_txns_month ON bank_transactions(account_id, month_key);
CREATE INDEX IF NOT EXISTS idx_expenses_month ON expense_entries(society_id, month_key);
CREATE INDEX IF NOT EXISTS idx_vouchers_month ON vouchers(society_id, month_key);
CREATE INDEX IF NOT EXISTS idx_matches_month ON reconciliation_matches(society_id, month_key);
CREATE INDEX IF NOT EXISTS idx_sync_manifest_soc ON sync_manifest(society_id);
"""


def content_hash(*parts: str | int | None) -> str:
    """Stable SHA-256 hash over normalized string/int components."""
    normalized = []
    for part in parts:
        if part is None:
            normalized.append("")
        else:
            text = _WS_RE.sub(" ", str(part).strip().lower())
            normalized.append(text)
    payload = "|".join(normalized).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def init_db(db_path: Path) -> sqlite3.Connection:
    """Open SQLite DB at db_path, enable WAL + FKs, and ensure all tables exist."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.executescript(SCHEMA_SQL)
    for table, columns in {
        "card_expense_links": ("evidence_hash", "note"),
        "card_receipt_links": ("note",),
        "card_settlements": ("evidence_hash", "note"),
    }.items():
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        for column in columns:
            if column not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
    voucher_columns = {row["name"] for row in conn.execute("PRAGMA table_info(vouchers)")}
    if "card_manual_details_verified" not in voucher_columns:
        conn.execute("ALTER TABLE vouchers ADD COLUMN card_manual_details_verified INTEGER NOT NULL DEFAULT 0")
    conn.commit()
    return conn
