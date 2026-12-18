"""Universal CSV & Excel (.xlsx) bank statement parser for all Indian banks."""

from __future__ import annotations

import csv
from datetime import date, datetime
import json
from pathlib import Path
import re
import sqlite3
from typing import Any

import openpyxl

from rwa_audit.db import content_hash
from rwa_audit.money import to_paise
from rwa_audit.parsers.balance_check import verify_running_balances
from rwa_audit.parsers.base import (
    BankParser,
    BankStatementResult,
    ParsedAccountMeta,
    ParsedBankTxn,
)

_BANK_PATTERNS: list[tuple[str, str]] = [
    ("hdfc", "HDFC Bank"),
    ("icici", "ICICI Bank"),
    ("state bank", "SBI"),
    ("sbin", "SBI"),
    ("sbi", "SBI"),
    ("axis", "Axis Bank"),
    ("kotak", "Kotak Mahindra Bank"),
    ("canara", "Canara Bank"),
    ("idfc", "IDFC First Bank"),
    ("indusind", "IndusInd Bank"),
    ("punjab national", "PNB"),
    ("pnb", "PNB"),
    ("union bank", "Union Bank"),
    ("bank of baroda", "Bank of Baroda"),
    ("yes bank", "Yes Bank"),
    ("federal bank", "Federal Bank"),
]

_ACCT_NO_RE = re.compile(
    r"(?:account\s*(?:no\.?|number)|a/c\s*(?:no\.?|number))\s*[:\-]?\s*([A-Za-z0-9]{6,22})",
    re.IGNORECASE,
)

_DATE_ALIASES = {"date", "tran date", "txn date", "transaction date", "value date", "value dt", "posting date", "dt"}
_NARRATION_ALIASES = {
    "narration",
    "particulars",
    "description",
    "transaction remarks",
    "remarks",
    "details",
    "transaction particulars",
}
_REF_ALIASES = {"chq./ref.no.", "ref no./cheque no.", "ref no", "ref no.", "cheque no", "cheque number", "chqno", "chq no", "utr", "reference", "transaction id", "txn id"}
_DEBIT_ALIASES = {"debit", "debit amount", "dr", "withdrawal", "withdrawal amt", "withdrawal amt.", "withdrawal amount", "withdrawal amount(inr)", "dr amount"}
_CREDIT_ALIASES = {"credit", "credit amount", "cr", "deposit", "deposit amt", "deposit amt.", "deposit amount", "deposit amount(inr)", "cr amount"}
_AMOUNT_ALIASES = {"amount", "txn amount", "transaction amount", "amount(inr)", "amount (inr)"}
_DRCR_ALIASES = {"dr/cr", "dr / cr", "cr/dr", "cr / dr", "type", "txn type", "transaction type", "d/c"}
_BAL_ALIASES = {"balance", "closing balance", "running balance", "bal", "balance(inr)", "balance (inr)", "available balance"}


class UnrecognizedBankFormatError(ValueError):
    """Raised when a bank CSV/Excel needs a 1-time user column mapping."""

    def __init__(
        self,
        file_path: Path,
        header_signature: str,
        headers: list[str],
        sample_rows: list[list[str]],
        message: str = "",
    ) -> None:
        super().__init__(
            message
            or f"[{file_path.name}] Unrecognized bank statement columns. Please map the columns once."
        )
        self.file_path = str(file_path)
        self.file_name = file_path.name
        self.header_signature = header_signature
        self.headers = headers
        self.sample_rows = sample_rows


def compute_header_signature(headers: list[str]) -> str:
    norm = [re.sub(r"\s+", " ", (h or "").strip().lower()) for h in headers]
    return content_hash(*norm)


def save_bank_csv_profile(
    conn: sqlite3.Connection,
    society_id: int,
    header_signature: str,
    bank_name: str,
    account_no: str,
    fund_type: str,
    mapping: dict[str, str],
) -> dict[str, Any]:
    """Persist a 1-time column mapping profile in SQLite for future auto-imports."""
    ft = (fund_type or "OPERATING").upper()
    if ft not in {"CORPUS", "OPERATING"}:
        raise ValueError("fund_type must be CORPUS or OPERATING")
    if not mapping.get("date_col"):
        raise ValueError("date_col is required in column mapping")
    has_split = bool(mapping.get("debit_col") and mapping.get("credit_col"))
    has_single = bool(mapping.get("amount_col") and mapping.get("drcr_col"))
    if not (has_split or has_single):
        raise ValueError("Provide either (debit_col + credit_col) or (amount_col + drcr_col)")
    if has_split and mapping["debit_col"] == mapping["credit_col"]:
        raise ValueError("debit_col and credit_col must be different columns")
    if has_single and mapping["amount_col"] == mapping["drcr_col"]:
        raise ValueError("amount_col and drcr_col must be different columns")

    conn.execute(
        """
        INSERT INTO bank_csv_profiles (
            society_id, header_signature, bank_name, account_no, fund_type, mapping_json
        ) VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(society_id, header_signature) DO UPDATE SET
            bank_name = excluded.bank_name,
            account_no = excluded.account_no,
            fund_type = excluded.fund_type,
            mapping_json = excluded.mapping_json
        """,
        (
            society_id,
            header_signature,
            (bank_name or "Bank").strip(),
            (account_no or "").strip(),
            ft,
            json.dumps(mapping),
        ),
    )
    conn.commit()
    row = conn.execute(
        "SELECT * FROM bank_csv_profiles WHERE society_id = ? AND header_signature = ?",
        (society_id, header_signature),
    ).fetchone()
    return dict(row)


def _read_all_rows(file_path: Path) -> list[list[Any]]:
    ext = file_path.suffix.lower()
    if ext == ".csv":
        with file_path.open("r", encoding="utf-8-sig", errors="replace", newline="") as fh:
            return [list(r) for r in csv.reader(fh)]
    if ext in {".xlsx", ".xlsm"}:
        wb = openpyxl.load_workbook(file_path, read_only=True, data_only=True)
        try:
            ws = wb.active
            return [list(r) for r in ws.iter_rows(values_only=True)]
        finally:
            wb.close()
    raise ValueError(f"Unsupported tabular bank format: {ext}")


def _parse_any_date(val: Any) -> str | None:
    if isinstance(val, datetime):
        return val.strftime("%Y-%m-%d")
    if isinstance(val, date):
        return val.strftime("%Y-%m-%d")
    if isinstance(val, (int, float)) and 20000 <= float(val) <= 80000:
        from datetime import timedelta

        base = date(1899, 12, 30)
        return (base + timedelta(days=int(val))).strftime("%Y-%m-%d")
    raw = re.sub(r"\s+", " ", str(val or "").strip())
    if not raw:
        return None
    # Strip trailing time components (e.g. "05/04/2026 11:23:45" or "2026-04-05T11:23:45")
    if "T" in raw and len(raw.split("T", 1)[0]) >= 8:
        raw = raw.split("T", 1)[0].strip()
    elif re.search(r"\s+\d{1,2}:\d{2}(:\d{2})?(\s*[AP]M)?$", raw, re.IGNORECASE):
        raw = re.sub(r"\s+\d{1,2}:\d{2}(:\d{2})?(\s*[AP]M)?$", "", raw, flags=re.IGNORECASE).strip()
    for fmt in (
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%d/%m/%y",
        "%d-%m-%Y",
        "%d-%m-%y",
        "%d.%m.%Y",
        "%d.%m.%y",
        "%d-%b-%Y",
        "%d %b %Y",
        "%d-%b-%y",
        "%d %b %y",
        "%m/%d/%Y",
    ):
        try:
            return datetime.strptime(raw, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _parse_bank_amount_paise(val: Any, allow_signed_dr_cr: bool = False) -> int:
    """Parse bank cell amounts tolerating Rs./INR prefixes and trailing Cr/Dr suffixes."""
    if val is None:
        return 0
    if isinstance(val, (int, float)):
        return to_paise(val)
    raw = str(val).strip()
    if not raw or raw in {"-", "--", "NA", "N/A"}:
        return 0
    is_dr = False
    m_suffix = re.search(r"\b(cr|dr)\.?$", raw, re.IGNORECASE)
    if m_suffix:
        is_dr = m_suffix.group(1).lower() == "dr"
        raw = raw[: m_suffix.start()].strip()
    raw = re.sub(r"^(?:inr|rs\.?|₹)\s*", "", raw, flags=re.IGNORECASE).strip()
    if not raw:
        return 0
    paise = to_paise(raw)
    if allow_signed_dr_cr and is_dr and paise > 0:
        return -paise
    return paise


def _detect_bank_name(preamble_text: str, filename: str) -> str:
    combined = f"{preamble_text} {filename}".lower()
    for token, label in _BANK_PATTERNS:
        if token in combined:
            return label
    return "Bank"


def _detect_preamble_account_no(preamble_rows: list[list[Any]]) -> str:
    for row in preamble_rows:
        cells = [str(c or "").strip() for c in row if str(c or "").strip()]
        joined = " ".join(cells)
        m = _ACCT_NO_RE.search(joined)
        if m:
            return m.group(1).strip()
        if len(cells) >= 2 and re.search(r"account\s*(?:no|number)|a/c", cells[0], re.I):
            digits = re.sub(r"[^A-Za-z0-9]", "", cells[1])
            if len(digits) >= 6:
                return digits[:22]
    return ""


def _detect_account_no(preamble_rows: list[list[Any]], filename: str) -> str:
    explicit = _detect_preamble_account_no(preamble_rows)
    if explicit:
        return explicit
    m_fn = re.search(r"(\d{9,18})", filename)
    if m_fn:
        return m_fn.group(1)
    stem = re.sub(r"[^A-Za-z0-9_-]", "", Path(filename).stem)[:20]
    return stem or "BANK-ACCOUNT"


def _auto_map_headers(headers: list[str]) -> dict[str, str] | None:
    norm = [re.sub(r"\s+", " ", (h or "").strip().lower()) for h in headers]

    def _find(aliases: set[str], substrings: tuple[str, ...] = ()) -> str | None:
        for orig, n in zip(headers, norm):
            if n in aliases:
                return orig
        for orig, n in zip(headers, norm):
            if any(sub in n for sub in substrings):
                return orig
        return None

    date_col = _find(_DATE_ALIASES, ("tran date", "txn date", "transaction date", "date"))
    narr_col = _find(_NARRATION_ALIASES, ("narration", "particular", "remark", "description"))
    ref_col = _find(_REF_ALIASES, ("chq", "cheque", "ref", "utr"))
    debit_col = _find(_DEBIT_ALIASES, ("withdrawal", "debit"))
    credit_col = _find(_CREDIT_ALIASES, ("deposit", "credit"))
    amount_col = _find(_AMOUNT_ALIASES, ("amount",))
    drcr_col = _find(_DRCR_ALIASES, ("dr/cr", "dr / cr", "cr/dr"))
    bal_col = _find(_BAL_ALIASES, ("balance",))

    if not date_col:
        return None
    has_split = bool(debit_col and credit_col and debit_col != credit_col)
    has_single = bool(amount_col and drcr_col)
    if not (has_split or has_single):
        return None

    mapping: dict[str, str] = {"date_col": date_col}
    if narr_col:
        mapping["narration_col"] = narr_col
    if ref_col:
        mapping["ref_col"] = ref_col
    if has_split:
        mapping["debit_col"] = debit_col  # type: ignore[assignment]
        mapping["credit_col"] = credit_col  # type: ignore[assignment]
    else:
        mapping["amount_col"] = amount_col  # type: ignore[assignment]
        mapping["drcr_col"] = drcr_col  # type: ignore[assignment]
    if bal_col:
        mapping["balance_col"] = bal_col
    return mapping


class GenericBankTabularParser(BankParser):
    """Universal Indian bank CSV/Excel statement parser with saved custom mappings."""

    def __init__(self, conn: sqlite3.Connection | None = None, society_id: int | None = None) -> None:
        self.conn = conn
        self.society_id = society_id

    def can_parse(self, file_path: Path) -> bool:
        return Path(file_path).suffix.lower() in {".csv", ".xlsx", ".xlsm"}

    def _lookup_saved_profile(self, header_sig: str) -> dict[str, Any] | None:
        if self.conn is None or self.society_id is None:
            return None
        row = self.conn.execute(
            "SELECT * FROM bank_csv_profiles WHERE society_id = ? AND header_signature = ?",
            (self.society_id, header_sig),
        ).fetchone()
        return dict(row) if row else None

    def parse(self, file_path: Path) -> BankStatementResult:
        file_path = Path(file_path)
        all_rows = _read_all_rows(file_path)

        header_idx: int | None = None
        headers: list[str] = []
        mapping: dict[str, str] | None = None
        saved_profile: dict[str, Any] | None = None

        # 1. Scan first 40 rows for either a saved profile signature or recognized Indian bank headers
        for idx, row in enumerate(all_rows[:40]):
            str_cells = [str(c or "").strip() for c in row]
            non_empty = [c for c in str_cells if c]
            if len(non_empty) < 3:
                continue
            sig = compute_header_signature(str_cells)
            prof = self._lookup_saved_profile(sig)
            if prof:
                header_idx = idx
                headers = str_cells
                mapping = json.loads(prof["mapping_json"])
                saved_profile = prof
                break
            auto = _auto_map_headers(str_cells)
            if auto:
                header_idx = idx
                headers = str_cells
                mapping = auto
                break

        if header_idx is None or mapping is None:
            # Prefer the header row immediately preceding rows that contain parseable dates
            cand_idx = 0
            cand_headers: list[str] = []
            for idx, row in enumerate(all_rows[:40]):
                str_cells = [str(c or "").strip() for c in row]
                if len([c for c in str_cells if c]) < 3:
                    continue
                next_row = all_rows[idx + 1] if idx + 1 < len(all_rows) else []
                next_has_date = any(_parse_any_date(c) is not None for c in next_row)
                curr_has_date = any(_parse_any_date(c) is not None for c in row)
                if next_has_date and not curr_has_date:
                    cand_idx = idx
                    cand_headers = str_cells
                    break
            if not cand_headers:
                for idx, row in enumerate(all_rows[:40]):
                    str_cells = [str(c or "").strip() for c in row]
                    if len([c for c in str_cells if c]) >= 3:
                        cand_idx = idx
                        cand_headers = str_cells
                        break
            samples = [
                [str(c or "").strip() for c in r]
                for r in all_rows[cand_idx + 1 : cand_idx + 5]
                if any(str(c or "").strip() for c in r)
            ]
            raise UnrecognizedBankFormatError(
                file_path=file_path,
                header_signature=compute_header_signature(cand_headers),
                headers=cand_headers,
                sample_rows=samples,
            )

        # Ignore empty header cells (e.g. trailing commas) so omitted optional mappings stay None
        col_idx = {h: i for i, h in enumerate(headers) if h}
        preamble_rows = all_rows[:header_idx]
        preamble_text = " ".join(str(c or "") for r in preamble_rows for c in r)

        def _opt_col(key: str) -> int | None:
            name = mapping.get(key)
            return col_idx.get(name) if name else None

        date_i = col_idx[mapping["date_col"]]
        narr_i = _opt_col("narration_col")
        ref_i = _opt_col("ref_col")
        debit_i = _opt_col("debit_col")
        credit_i = _opt_col("credit_col")
        amount_i = _opt_col("amount_col")
        drcr_i = _opt_col("drcr_col")
        bal_i = _opt_col("balance_col")

        txns: list[ParsedBankTxn] = []
        sno = 0
        for row_num, row in enumerate(all_rows[header_idx + 1 :], start=header_idx + 2):
            if date_i >= len(row):
                continue
            dt = _parse_any_date(row[date_i])
            if not dt:
                continue

            def _cell(i: int | None) -> Any:
                return row[i] if (i is not None and i < len(row)) else ""

            narration = re.sub(r"\s+", " ", str(_cell(narr_i) or "")).strip()
            ref_no = re.sub(r"\s+", " ", str(_cell(ref_i) or "")).strip()

            if debit_i is not None and credit_i is not None:
                debit_paise = abs(_parse_bank_amount_paise(_cell(debit_i)))
                credit_paise = abs(_parse_bank_amount_paise(_cell(credit_i)))
            else:
                amt = abs(_parse_bank_amount_paise(_cell(amount_i)))
                drcr = str(_cell(drcr_i) or "").strip().lower()
                if drcr.startswith("c") or "credit" in drcr or "deposit" in drcr:
                    debit_paise, credit_paise = 0, amt
                else:
                    debit_paise, credit_paise = amt, 0

            if debit_paise == 0 and credit_paise == 0:
                continue

            bal_paise = _parse_bank_amount_paise(_cell(bal_i), allow_signed_dr_cr=True) if bal_i is not None else 0
            sno += 1
            txns.append(
                ParsedBankTxn(
                    sno=sno,
                    txn_id=ref_no or f"ROW-{row_num}",
                    txn_date=dt,
                    cheque_no=ref_no,
                    narration=narration,
                    debit_paise=debit_paise,
                    credit_paise=credit_paise,
                    running_balance_paise=bal_paise,
                    source_page=row_num,
                )
            )

        if bal_i is not None:
            opening, closing, total_debits, total_credits, ordered = verify_running_balances(
                txns, file_path.name
            )
            balance_verified = True
        else:
            ordered = txns
            total_debits = sum(t.debit_paise for t in ordered)
            total_credits = sum(t.credit_paise for t in ordered)
            opening = 0
            closing = total_credits - total_debits
            balance_verified = False

        bank_name = (
            saved_profile["bank_name"]
            if (saved_profile and saved_profile.get("bank_name"))
            else _detect_bank_name(preamble_text, file_path.name)
        )
        explicit_acct = _detect_preamble_account_no(preamble_rows)
        account_no = (
            explicit_acct
            or (saved_profile["account_no"] if (saved_profile and saved_profile.get("account_no")) else "")
            or _detect_account_no(preamble_rows, file_path.name)
        )
        if saved_profile and saved_profile.get("fund_type"):
            fund_type = saved_profile["fund_type"]
        else:
            fund_type = (
                "CORPUS"
                if ("CORPUS" in preamble_text.upper() or "CORPUS" in file_path.name.upper())
                else "OPERATING"
            )

        meta = ParsedAccountMeta(
            account_no=account_no,
            account_name=f"{bank_name} ({account_no})",
            fund_type=fund_type,
            bank_name=bank_name,
            statement_start=ordered[0].txn_date if ordered else "",
            statement_end=ordered[-1].txn_date if ordered else "",
        )
        return BankStatementResult(
            account=meta,
            transactions=ordered,
            opening_balance_paise=opening,
            closing_balance_paise=closing,
            total_debits_paise=total_debits,
            total_credits_paise=total_credits,
            balance_verified=balance_verified,
            variance_paise=0,
            source_file=file_path.name,
        )
