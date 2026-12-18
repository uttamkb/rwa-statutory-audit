from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest

from rwa_audit.parsers.balance_check import BalanceMismatchError
from rwa_audit.parsers.hdfc_bank import HdfcBankParser
from rwa_audit.parsers.sbi_bank import SbiBankParser


def _fake_pdf(text: str, tables: list[list[list[str]]]):
    page = MagicMock()
    page.extract_text.return_value = text
    page.extract_tables.return_value = tables
    pdf = MagicMock()
    pdf.pages = [page]
    cm = MagicMock()
    cm.__enter__.return_value = pdf
    cm.__exit__.return_value = False
    return cm


def test_hdfc_pdf_parser_parses_and_verifies_zero_paise(tmp_path: Path):
    dummy_pdf = tmp_path / "HDFC_Operating_Apr2026.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4")

    p1_text = (
        "HDFC BANK LIMITED\n"
        "Account Branch : WHITEFIELD BENGALURU\n"
        "Account Name : GREENWOODS RESIDENCY ASSOCIATION\n"
        "Account No : 50100234567890\n"
        "RTGS/NEFT IFSC : HDFC0000123\n"
        "Statement From : 01/04/2026 To : 30/04/2026\n"
    )
    tables = [
        [
            ["Date", "Narration", "Chq./Ref.No.", "Value Dt", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"],
            ["02/04/26", "NEFT CR-MAINTENANCE COLLECTION", "N09226001", "02/04/26", "", "1,50,000.00", "6,50,000.00"],
            ["05/04/26", "NEFT DR-BESCOM ELECTRICITY", "N09526002", "05/04/26", "45,250.50", "", "6,04,749.50"],
        ]
    ]

    parser = HdfcBankParser()
    with patch("rwa_audit.parsers.hdfc_bank.pdfplumber.open", return_value=_fake_pdf(p1_text, tables)):
        assert parser.can_parse(dummy_pdf) is True
        res = parser.parse(dummy_pdf)

    assert res.account.bank_name == "HDFC Bank"
    assert res.account.account_no == "50100234567890"
    assert res.account.fund_type == "OPERATING"
    assert res.balance_verified is True
    assert res.variance_paise == 0
    assert res.opening_balance_paise == 50000000
    assert res.closing_balance_paise == 60474950
    assert len(res.transactions) == 2
    assert res.transactions[1].txn_date == "2026-04-05"
    assert res.transactions[1].debit_paise == 4525050


def test_sbi_pdf_parser_parses_corpus_and_rejects_balance_mismatch(tmp_path: Path):
    dummy_pdf = tmp_path / "SBI_Corpus_Apr2026.pdf"
    dummy_pdf.write_bytes(b"%PDF-1.4")

    p1_text = (
        "STATE BANK OF INDIA\n"
        "Account Name : SANVI OWNERS ASSOCIATION CORPUS FUND\n"
        "Account Number : 00000038123456789\n"
        "IFS Code : SBIN0004321\n"
        "Account Statement from 1 Apr 2026 to 30 Apr 2026\n"
    )
    tables = [
        [
            ["Txn Date", "Value Date", "Description", "Ref No./Cheque No.", "Debit", "Credit", "Balance"],
            ["03 Apr 2026", "03 Apr 2026", "BY TRANSFER-CORPUS DEPOSIT", "SBINR101", "", "2,00,000.00", "12,00,000.00"],
            ["15 Apr 2026", "15 Apr 2026", "TO TRANSFER-LIFT MODERNIZATION", "SBINR102", "85,000.00", "", "11,15,000.00"],
        ]
    ]

    parser = SbiBankParser()
    with patch("rwa_audit.parsers.sbi_bank.pdfplumber.open", return_value=_fake_pdf(p1_text, tables)):
        assert parser.can_parse(dummy_pdf) is True
        res = parser.parse(dummy_pdf)

    assert res.account.bank_name == "SBI"
    assert res.account.account_no == "00000038123456789"
    assert res.account.fund_type == "CORPUS"
    assert res.balance_verified is True
    assert res.opening_balance_paise == 100000000
    assert res.closing_balance_paise == 111500000
    assert len(res.transactions) == 2

    # Corrupt 1 paisa -> must raise BalanceMismatchError
    bad_tables = [
        [
            ["Txn Date", "Value Date", "Description", "Ref No./Cheque No.", "Debit", "Credit", "Balance"],
            ["03 Apr 2026", "03 Apr 2026", "BY TRANSFER-CORPUS DEPOSIT", "SBINR101", "", "2,00,000.00", "12,00,000.00"],
            ["15 Apr 2026", "15 Apr 2026", "TO TRANSFER-LIFT MODERNIZATION", "SBINR102", "85,000.00", "", "11,15,000.01"],
        ]
    ]
    with patch("rwa_audit.parsers.sbi_bank.pdfplumber.open", return_value=_fake_pdf(p1_text, bad_tables)):
        with pytest.raises(BalanceMismatchError):
            parser.parse(dummy_pdf)
