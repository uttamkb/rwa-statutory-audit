from pathlib import Path
import pytest

from rwa_audit.db import init_db
from rwa_audit.parsers.icici_bank import (
    BalanceMismatchError,
    IciciBankParser,
    import_bank_statement,
    verify_running_balances,
)
from rwa_audit.parsers.base import ParsedBankTxn

SCRATCH = Path("/Users/uttamkumar_barik/.gemini/antigravity/brain/f8f5d6da-dc9b-41ab-8318-8e371e39f65d/scratch")
CORPUS_PDF = SCRATCH / "Statement_1795504250348005.pdf"
OPERATING_PDF = SCRATCH / "Statement_1795504373889487.pdf"


def test_verify_running_balances_catches_one_paisa_mismatch():
    txns = [
        ParsedBankTxn(
            sno=1, txn_id="S1", txn_date="2026-04-02", cheque_no="",
            narration="Deposit\nLine 2", debit_paise=0, credit_paise=726000,
            running_balance_paise=102928880, source_page=1,
        ),
        ParsedBankTxn(
            sno=2, txn_id="S2", txn_date="2026-04-10", cheque_no="",
            narration="Bad balance", debit_paise=10000, credit_paise=0,
            running_balance_paise=102918881, source_page=1,  # off by 1 paisa
        ),
    ]
    with pytest.raises(BalanceMismatchError):
        verify_running_balances(txns)


@pytest.mark.skipif(not CORPUS_PDF.exists(), reason="Real Corpus PDF not present")
def test_icici_parser_real_corpus_statement(tmp_path: Path):
    parser = IciciBankParser()
    assert parser.can_parse(CORPUS_PDF)
    result = parser.parse(CORPUS_PDF)

    assert result.account.account_no == "743001000468"
    assert result.account.fund_type == "CORPUS"
    assert len(result.transactions) == 58
    assert result.closing_balance_paise == 10921700
    assert result.balance_verified is True
    assert result.variance_paise == 0

    conn = init_db(tmp_path / "test.db")
    soc_id = conn.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Sanvi", "FY 2026-27", str(tmp_path)),
    ).lastrowid
    import_bank_statement(conn, soc_id, CORPUS_PDF)
    import_bank_statement(conn, soc_id, CORPUS_PDF)  # idempotent re-import
    count = conn.execute("SELECT COUNT(*) FROM bank_transactions").fetchone()[0]
    assert count == 58
    conn.close()


@pytest.mark.skipif(not OPERATING_PDF.exists(), reason="Real Operating PDF not present")
def test_icici_parser_real_operating_statement():
    parser = IciciBankParser()
    result = parser.parse(OPERATING_PDF)

    assert result.account.account_no == "743001000469"
    assert result.account.fund_type == "OPERATING"
    assert len(result.transactions) > 1000
    assert result.closing_balance_paise == 100172592
    assert result.balance_verified is True
    assert result.variance_paise == 0
