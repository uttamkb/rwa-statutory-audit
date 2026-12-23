from pathlib import Path

import pytest

from rwa_audit.db import content_hash, init_db
from rwa_audit.parsers import registry
from rwa_audit.parsers.registry import (
    can_parse_bank_pdf,
    get_pdf_bank_parsers,
    import_any_bank_statement,
    is_bank_statement_spreadsheet,
)


def _society(tmp_path: Path):
    db = init_db(tmp_path / "t.db")
    soc = db.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES ('S', 'FY 2026-27', ?)",
        (str(tmp_path),),
    ).lastrowid
    return db, soc


def test_get_pdf_bank_parsers_registers_icici_hdfc_and_sbi():
    names = [type(p).__name__ for p in get_pdf_bank_parsers()]
    assert names == ["IciciBankParser", "HdfcBankParser", "SbiBankParser"]


def test_unsupported_bank_pdf_gives_actionable_error(tmp_path: Path):
    db, soc = _society(tmp_path)
    pdf = tmp_path / "random.pdf"
    pdf.write_bytes(b"%PDF-1.4\nnot a bank statement\n")
    with pytest.raises(ValueError, match="Unsupported bank PDF format") as exc:
        import_any_bank_statement(db, soc, pdf)
    assert "CSV" in str(exc.value)


def test_unsupported_file_type_is_rejected(tmp_path: Path):
    db, soc = _society(tmp_path)
    f = tmp_path / "notes.txt"
    f.write_text("hello")
    with pytest.raises(ValueError, match="Unsupported bank statement file type"):
        import_any_bank_statement(db, soc, f)


def test_can_parse_bank_pdf_false_for_non_pdf_and_non_bank_pdf(tmp_path: Path):
    txt = tmp_path / "a.txt"
    txt.write_text("x")
    assert can_parse_bank_pdf(txt) is False
    pdf = tmp_path / "random.pdf"
    pdf.write_bytes(b"%PDF-1.4\nnothing\n")
    assert can_parse_bank_pdf(pdf) is False


def test_spreadsheet_detection_rejects_wrong_extension_and_corrupt_files(tmp_path: Path):
    txt = tmp_path / "a.txt"
    txt.write_text("Date,Debit,Credit,Balance")
    assert is_bank_statement_spreadsheet(txt) is False
    bad = tmp_path / "broken.xlsx"
    bad.write_bytes(b"junk")
    assert is_bank_statement_spreadsheet(bad) is False


def test_spreadsheet_detection_bank_vs_expense_tracker(tmp_path: Path):
    bank = tmp_path / "bank.csv"
    bank.write_text("Date,Narration,Debit,Credit,Balance\n2026-04-01,X,10,,100\n")
    tracker = tmp_path / "tracker.csv"
    tracker.write_text("Date,Category,Subcategory,Description,Amount,Vendor Name\n2026-04-01,a,b,c,10,d\n")
    assert is_bank_statement_spreadsheet(bank) is True
    assert is_bank_statement_spreadsheet(tracker) is False


def test_spreadsheet_detection_uses_saved_signature(tmp_path: Path):
    odd = tmp_path / "odd.csv"
    odd.write_text("Foo,Bar,Baz\n1,2,3\n")
    assert is_bank_statement_spreadsheet(odd) is False
    sig = content_hash("foo", "bar", "baz")
    assert is_bank_statement_spreadsheet(odd, saved_signatures={sig}) is True


def test_pdf_parser_registry_survives_missing_optional_parser(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def fake_import(name, *a, **k):
        if name in {"rwa_audit.parsers.hdfc_bank", "rwa_audit.parsers.sbi_bank"}:
            raise ImportError(name)
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    assert [type(p).__name__ for p in registry.get_pdf_bank_parsers()] == ["IciciBankParser"]
