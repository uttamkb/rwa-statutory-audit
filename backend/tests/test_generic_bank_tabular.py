from pathlib import Path
import openpyxl
import pytest

from rwa_audit.db import init_db
from rwa_audit.parsers.generic_bank_tabular import (
    GenericBankTabularParser,
    UnrecognizedBankFormatError,
    save_bank_csv_profile,
)


def test_generic_csv_split_debit_credit_with_preamble_and_xlsx(tmp_path: Path):
    # 1. Axis Bank style CSV with metadata preamble
    axis_csv = tmp_path / "Axis_Operating_Q1.csv"
    axis_csv.write_text(
        "AXIS BANK LTD\n"
        "Account Number: 918010012345678\n"
        "Account Name: SANVI OWNERS ASSOCIATION\n"
        "\n"
        "Tran Date,CHQNO,PARTICULARS,DR,CR,BAL\n"
        "01-04-2026,,NEFT/MAINTENANCE RECEIPTS,,200000.00,700000.00\n"
        "05-04-2026,,NEFT/BESCOM POWER,50000.25,,649999.75\n",
        encoding="utf-8",
    )
    parser = GenericBankTabularParser()
    res = parser.parse(axis_csv)
    assert res.account.bank_name == "Axis Bank"
    assert res.account.account_no == "918010012345678"
    assert res.balance_verified is True
    assert res.opening_balance_paise == 50000000
    assert res.closing_balance_paise == 64999975
    assert res.transactions[1].debit_paise == 5000025

    # 2. Excel (.xlsx) bank statement
    xl_path = tmp_path / "HDFC_Corpus_Statement.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["HDFC BANK"])
    ws.append(["Account No", "50100999888777"])
    ws.append(["Date", "Narration", "Chq./Ref.No.", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"])
    ws.append(["02/04/2026", "CORPUS CONTRIBUTION", "R1", 0, 100000, 1100000])
    ws.append(["10/04/2026", "STP MOTOR REPLACEMENT", "R2", 25000, 0, 1075000])
    wb.save(xl_path)

    res_xl = parser.parse(xl_path)
    assert res_xl.account.bank_name == "HDFC Bank"
    assert res_xl.account.fund_type == "CORPUS"
    assert res_xl.account.account_no == "50100999888777"
    assert res_xl.balance_verified is True
    assert res_xl.closing_balance_paise == 107500000


def test_generic_csv_single_amount_dr_cr_and_reverse_chronological(tmp_path: Path):
    # Kotak style: newest-first + single Amount + Dr/Cr column!
    kotak_csv = tmp_path / "Kotak_NewestFirst.csv"
    kotak_csv.write_text(
        "Kotak Mahindra Bank\n"
        "Account No: 123456789012\n"
        "Transaction Date,Description,Ref No,Amount,Dr / Cr,Balance\n"
        "12-04-2026,UPI/VENDOR WATER,REF2,4250.50,DR,545749.50\n"
        "02-04-2026,MAINTENANCE CREDIT,REF1,50000.00,CR,550000.00\n",
        encoding="utf-8",
    )
    parser = GenericBankTabularParser()
    res = parser.parse(kotak_csv)
    assert res.account.bank_name == "Kotak Mahindra Bank"
    assert res.balance_verified is True
    assert res.opening_balance_paise == 50000000
    assert res.closing_balance_paise == 54574950
    # Must be returned oldest-first!
    assert [t.txn_date for t in res.transactions] == ["2026-04-02", "2026-04-12"]
    assert res.transactions[1].debit_paise == 425050


def test_unrecognized_csv_prompts_and_remembers_1time_custom_mapping(tmp_path: Path):
    conn = init_db(tmp_path / "profiles.db")
    soc_id = conn.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Sanvi RWA", "FY 2026-27", str(tmp_path)),
    ).lastrowid
    conn.commit()

    weird_csv = tmp_path / "CoopBank_Export.csv"
    weird_csv.write_text(
        "PostingDay,MemoText,OutflowCol,InflowCol,EndBalCol\n"
        "2026-04-01,Society Maintenance,0,10000,60000\n"
        "2026-04-04,Plumber Bill,1500,0,58500\n",
        encoding="utf-8",
    )

    parser = GenericBankTabularParser(conn=conn, society_id=soc_id)
    with pytest.raises(UnrecognizedBankFormatError) as exc_info:
        parser.parse(weird_csv)

    err = exc_info.value
    assert err.headers == ["PostingDay", "MemoText", "OutflowCol", "InflowCol", "EndBalCol"]
    assert len(err.sample_rows) == 2

    # Save 1-time mapping profile -> next parse succeeds automatically!
    save_bank_csv_profile(
        conn,
        soc_id,
        header_signature=err.header_signature,
        bank_name="Karnataka Coop Bank",
        account_no="COOP-998877",
        fund_type="OPERATING",
        mapping={
            "date_col": "PostingDay",
            "narration_col": "MemoText",
            "debit_col": "OutflowCol",
            "credit_col": "InflowCol",
            "balance_col": "EndBalCol",
        },
    )

    res = parser.parse(weird_csv)
    assert res.account.bank_name == "Karnataka Coop Bank"
    assert res.account.account_no == "COOP-998877"
    assert res.balance_verified is True
    assert res.opening_balance_paise == 5000000
    assert res.closing_balance_paise == 5850000
    conn.close()


def test_review_fixes_trailing_comma_cr_suffix_timestamps_and_legacy_icici_dedup(tmp_path: Path):
    from rwa_audit.db import content_hash
    from rwa_audit.parsers.base import BankStatementResult, ParsedAccountMeta, ParsedBankTxn
    from rwa_audit.parsers.registry import is_bank_statement_spreadsheet, upsert_bank_statement_result

    # 1. Trailing comma + single Amount + Dr / Cr + negative debit + "Deposit" + "Cr" balance suffix + timestamps
    tricky_csv = tmp_path / "SBI_Tricky_Export.csv"
    tricky_csv.write_text(
        "Transaction Date,Description,Ref No,Amount,Dr / Cr,Balance,\n"
        '02/04/2026 09:15:00,MAINTENANCE CREDIT,R1,50000.00,Deposit,"5,50,000.00 Cr",\n'
        '05/04/2026 14:20:30,WATER TANKER,R2,-4250.50,DR,"5,45,749.50 Cr",\n',
        encoding="utf-8",
    )
    assert is_bank_statement_spreadsheet(tricky_csv) is True
    res = GenericBankTabularParser().parse(tricky_csv)
    assert res.balance_verified is True
    assert res.opening_balance_paise == 50000000
    assert res.closing_balance_paise == 54574950
    assert res.transactions[0].credit_paise == 5000000
    assert res.transactions[1].debit_paise == 425050

    # 2. Multi-column metadata preamble above unrecognized header row picks real header row
    preamble_csv = tmp_path / "Preamble_Weird.csv"
    preamble_csv.write_text(
        "Bank Name,Canara Bank,Branch,Whitefield\n"
        "PostDt,Memo,Outflow,Inflow,EndBal\n"
        "2026-04-01,Maintenance,0,10000,60000\n",
        encoding="utf-8",
    )
    with pytest.raises(UnrecognizedBankFormatError) as exc_info:
        GenericBankTabularParser().parse(preamble_csv)
    assert exc_info.value.headers == ["PostDt", "Memo", "Outflow", "Inflow", "EndBal"]

    # 3. Legacy ICICI content_key re-import does NOT duplicate historical transactions
    conn = init_db(tmp_path / "legacy.db")
    soc_id = conn.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Sanvi RWA", "FY 2026-27", str(tmp_path)),
    ).lastrowid
    acc_id = conn.execute(
        "INSERT INTO bank_accounts (society_id, account_no, account_name, fund_type, bank_name) VALUES (?, ?, ?, 'OPERATING', 'ICICI Bank')",
        (soc_id, "004701099001", "SANVI OPERATING"),
    ).lastrowid
    legacy_ckey = content_hash(soc_id, "004701099001", "2026-04-05", "S1002", 9455900, 0, 65544100)
    conn.execute(
        """
        INSERT INTO bank_transactions (
            account_id, content_key, sno, txn_date, txn_id, cheque_no, narration,
            debit_paise, credit_paise, running_balance_paise, source_file, source_page, month_key
        ) VALUES (?, ?, 1, '2026-04-05', 'S1002', '', 'NEFT-BESCOM', 9455900, 0, 65544100, 'icici.pdf', 1, '2026-04')
        """,
        (acc_id, legacy_ckey),
    )
    conn.commit()

    icici_res = BankStatementResult(
        account=ParsedAccountMeta("004701099001", "SANVI OPERATING", "OPERATING", "ICICI Bank"),
        transactions=[ParsedBankTxn(1, "S1002", "2026-04-05", "", "NEFT-BESCOM", 9455900, 0, 65544100, 1)],
        opening_balance_paise=75000000,
        closing_balance_paise=65544100,
        total_debits_paise=9455900,
        total_credits_paise=0,
        balance_verified=True,
        variance_paise=0,
        source_file="icici.pdf",
    )
    upsert_bank_statement_result(conn, soc_id, icici_res)
    cnt = conn.execute("SELECT COUNT(*) FROM bank_transactions WHERE account_id = ?", (acc_id,)).fetchone()[0]
    assert cnt == 1
    conn.close()
