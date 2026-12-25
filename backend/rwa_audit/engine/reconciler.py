"""Month-by-month deterministic Bank <-> Expense Tracker reconciler."""

from __future__ import annotations

from datetime import datetime
from functools import partial
from itertools import combinations
from os.path import commonprefix
import re
import sqlite3

from rwa_audit.engine.transfers import pair_internal_transfers_and_reversals, society_words
from rwa_audit.fiscal_year import FiscalYear
from rwa_audit.money import format_inr

_TOKEN_RE = re.compile(r"[a-z0-9]{3,}")
_STOPWORDS = {
    "upi", "neft", "imps", "mmt", "inf", "inft", "bil", "onl", "payment", "from",
    "bank", "ltd", "hdfc", "icici", "axis", "sbi", "state", "kotak", "paytm", "sent",
    "using", "transfer", "for", "the", "and", "bill", "society",
}
_CC_BANK_RE = re.compile(
    r"(credit\s*card|i\s*cici\s*bank\s*cred|autodebitcc|cc\s*bill|card\s*payment|pvc|pavc|icici\s*card)",
    re.I,
)
_CC_DESC_RE = re.compile(
    r"(credit\s*card\s*bill|add\s*on.*credit\s*card|credit\s*card\s*charges)",
    re.I,
)
_CASH_BANK_RE = re.compile(r"(\bvat\b|\bmat\b|\batm\b|cash\s*withdraw|self\s*cheque|petty\s*cash|pettycash)", re.I)
_TDS_CHALLAN_RE = re.compile(r"(\bnsdl\b|\btds\b|\bdtax\b|\bgib\b|income\s*tax|challan)", re.I)
_TDS_RATES = (1, 2, 10)  # Standard Indian Sec 194C (1%/2%) & 194J (10%)
_GENERIC_RECEIPT_RE = re.compile(
    r"^(?:photo|img|image|dsc|pxl|whatsapp|scanned|scan|document|file|receipt|bill|screenshot)[\s_\-0-9a-z]*$",
    re.I,
)
_GENERIC_PHOTO_PREFIX_RE = re.compile(r"^(?:photo|img|dsc|pxl|whatsapp|scanned)[_\-\s]+\d", re.I)


def _norm_inv(val: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (val or "").lower())


def _is_generic_filename(file_name: str) -> bool:
    stem = file_name.rsplit(".", 1)[0].strip()
    if not stem or _GENERIC_PHOTO_PREFIX_RE.match(stem):
        return True
    toks = _tokens(stem)
    return not toks or all(t.isdigit() for t in toks)


def _adjacent_months(month_key: str) -> list[str]:
    y, m = int(month_key[:4]), int(month_key[5:7])
    prev_m = f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"
    next_m = f"{y + 1}-01" if m == 12 else f"{y}-{m + 1:02d}"
    return [prev_m, next_m]


def _auto_match_vouchers(conn: sqlite3.Connection, society_id: int, month_key: str) -> int:
    """Deterministically link bills (digital PDFs, OCR'd photos, named files) to every expense row of the month.

    Covers bank-matched rows AND register rows with no bank debit yet (e.g. months without a bank
    statement, Credit Card swipes). Generic photo_*.jpg names are only matched via their OCR'd
    amount + vendor/date evidence, never by guessing.
    """
    society = conn.execute("SELECT name FROM societies WHERE id = ?", (society_id,)).fetchone()
    own = society_words(society["name"] if society else "")
    # Every non-transfer expense row of the month that has no bill linked anywhere yet
    matches = conn.execute(
        """
        SELECT (SELECT rm.id FROM reconciliation_matches rm
                WHERE rm.society_id = ee.society_id AND rm.month_key = ee.month_key
                  AND rm.expense_entry_id = ee.id
                ORDER BY rm.id LIMIT 1) AS match_id,
               ee.id AS expense_entry_id, ee.txn_date,
               ee.vendor_name, ee.description, ee.amount_paise, ee.receipt_no
        FROM expense_entries ee
        WHERE ee.society_id = ? AND ee.month_key = ? AND ee.is_non_expense_transfer = 0
          AND ee.content_key NOT IN (
              SELECT target_content_key FROM monthly_overrides
              WHERE society_id = ee.society_id AND target_type = 'EXPENSE_VOUCHER'
          )
          AND NOT EXISTS (
              SELECT 1 FROM reconciliation_matches rv
              WHERE rv.society_id = ee.society_id AND rv.expense_entry_id = ee.id
                AND rv.voucher_id IS NOT NULL
          )
        ORDER BY ee.txn_date, ee.id
        """,
        (society_id, month_key),
    ).fetchall()
    matches = [dict(m) for m in matches]
    for m in matches:
        m["key"] = m["expense_entry_id"]
    if not matches:
        return 0

    reserved_hashes = {
        r[0]
        for r in conn.execute(
            """
            SELECT linked_content_key FROM monthly_overrides
            WHERE society_id = ? AND month_key = ?
              AND target_type = 'EXPENSE_VOUCHER' AND linked_content_key != ''
            """,
            (society_id, month_key),
        )
    }
    already_linked_vids = {
        r[0]
        for r in conn.execute(
            "SELECT voucher_id FROM reconciliation_matches WHERE society_id = ? AND voucher_id IS NOT NULL",
            (society_id,),
        )
    }
    def _load_vouchers(months: list[str]) -> list[dict]:
        ph = ",".join("?" for _ in months)
        return [
            dict(v)
            for v in conn.execute(
                f"""
                SELECT id, month_key, file_name, file_hash, ocr_invoice_no, ocr_amount_paise,
                       ocr_confidence, ocr_raw_text, ocr_vendor, ocr_date
                FROM vouchers
                WHERE society_id = ? AND month_key IN ({ph})
                  AND ocr_confidence != 'PASSWORD_REQUIRED'
                ORDER BY id
                """,
                (society_id, *months),
            ).fetchall()
            if v["id"] not in already_linked_vids and v["file_hash"] not in reserved_hashes
        ]

    vouchers = _load_vouchers([month_key])
    # Bills are often filed in the month the invoice was raised, not the month it was paid
    neighbour_vouchers = _load_vouchers(_adjacent_months(month_key))
    if not vouchers and not neighbour_vouchers:
        return 0

    used_vids: set[int] = set()
    matched_mids: set[int] = set()
    linked = 0
    by_key = {m["key"]: m for m in matches}

    def _assign(match_key: int, voucher_id: int) -> None:
        nonlocal linked
        used_vids.add(voucher_id)
        matched_mids.add(match_key)
        m = by_key[match_key]
        if m["match_id"] is not None:
            conn.execute(
                "UPDATE reconciliation_matches SET voucher_id = ? WHERE id = ?",
                (voucher_id, m["match_id"]),
            )
        else:
            # Register row without a bank debit (no statement / CC swipe): vouch it directly
            conn.execute(
                """
                INSERT INTO reconciliation_matches (
                    society_id, month_key, expense_entry_id, voucher_id, match_tier, status, notes
                ) VALUES (?, ?, ?, ?, 'AUTO_VOUCHER', 'VOUCHED', 'Bill auto-matched (amount + vendor/date)')
                """,
                (society_id, month_key, m["expense_entry_id"], voucher_id),
            )
        linked += 1

    # Tier V1: Exact Receipt / Invoice Number match
    for m in matches:
        if m["key"] in matched_mids:
            continue
        rcpt_norm = _norm_inv(m["receipt_no"])
        if len(rcpt_norm) < 3:
            continue
        for v in vouchers:
            if v["id"] in used_vids:
                continue
            v_inv = _norm_inv(v["ocr_invoice_no"])
            v_fname = _norm_inv(v["file_name"])
            if (v_inv and (rcpt_norm == v_inv or rcpt_norm in v_inv or v_inv in rcpt_norm)) or (
                rcpt_norm in v_fname
            ):
                _assign(m["key"], v["id"])
                break

    def _vendor_overlap(v: dict, m: dict) -> bool:
        # Vendor name is the strong signal; description words ("diesel", "maintenance") are weak
        blob = f"{v['file_name']} {v['ocr_vendor']} {v['ocr_raw_text']}"
        return _has_token_overlap(blob, m["vendor_name"], "", own)

    def _date_close(v: dict, m: dict, days: int = 20) -> bool:
        try:
            return bool(v["ocr_date"]) and _days_between(v["ocr_date"], m["txn_date"]) <= days
        except ValueError:
            return False

    def _date_rank(v: dict, m: dict) -> tuple:
        """Bills dated nearest on or before the payment first, then later ones, then undated."""
        try:
            days = _days_between(v["ocr_date"], m["txn_date"])
        except (TypeError, ValueError):
            return (2, 0, v["id"])
        return (int(v["ocr_date"] > m["txn_date"]), days, v["id"])

    # Tier V2: Exact bill amount match + vendor overlap (or unique exact amount with supporting evidence)
    amt_counts: dict[int, int] = {}
    for m in matches:
        if m["key"] not in matched_mids and m["amount_paise"] > 0:
            amt_counts[m["amount_paise"]] = amt_counts.get(m["amount_paise"], 0) + 1
    for m in matches:
        if m["key"] in matched_mids or m["amount_paise"] <= 0:
            continue
        for v in sorted(vouchers, key=lambda v: _date_rank(v, m)):
            if v["id"] in used_vids or v["ocr_amount_paise"] != m["amount_paise"]:
                continue
            unique_amt = amt_counts.get(m["amount_paise"]) == 1
            if v["ocr_confidence"] in ("IMAGE_OCR", "SCANNED_PDF_OCR"):
                # OCR reads can be noisy: need vendor overlap, or a unique amount with a nearby bill date
                ok = _vendor_overlap(v, m) or (unique_amt and _date_close(v, m))
            else:
                blob = f"{v['file_name']} {v['ocr_raw_text']}"
                ok = _has_token_overlap(blob, m["vendor_name"], m["description"], own) or unique_amt
            if ok:
                _assign(m["key"], v["id"])
                break

    # Tier V2b: Bill filed in the neighbouring month -> exact amount AND vendor overlap required
    for m in matches:
        if m["key"] in matched_mids or m["amount_paise"] <= 0:
            continue
        for v in sorted(neighbour_vouchers, key=lambda v: _date_rank(v, m)):
            if v["id"] in used_vids or v["ocr_amount_paise"] != m["amount_paise"]:
                continue
            if _vendor_overlap(v, m):
                _assign(m["key"], v["id"])
                break

    # Tier V3: Descriptive filename / extracted PDF text vendor match (never generic photo_*.jpg)
    for m in matches:
        if m["key"] in matched_mids:
            continue
        v_toks_target = _tokens(m["vendor_name"], own)
        if not v_toks_target:
            continue
        candidates = []
        for v in vouchers:
            if v["id"] in used_vids:
                continue
            if v["ocr_confidence"] in ("IMAGE_OCR", "SCANNED_PDF_OCR"):
                continue  # OCR'd photos must match on amount (Tier V2), never on vendor words alone
            if _is_generic_filename(v["file_name"]) and not (v["ocr_raw_text"] or "").strip():
                continue
            if v["ocr_amount_paise"] > 0 and v["ocr_amount_paise"] != m["amount_paise"]:
                continue
            blob_toks = _tokens(f"{v['file_name']} {v['ocr_raw_text']}", own)
            overlap = len(v_toks_target & blob_toks)
            if overlap > 0:
                candidates.append((overlap, v["id"]))
        if len(candidates) == 1:
            _assign(m["key"], candidates[0][1])
        elif len(candidates) > 1:
            candidates.sort(reverse=True)
            if candidates[0][0] > candidates[1][0]:
                _assign(m["key"], candidates[0][1])

    return linked


def _days_between(d1: str, d2: str) -> int:
    return abs((datetime.strptime(d1, "%Y-%m-%d") - datetime.strptime(d2, "%Y-%m-%d")).days)


def _tokens(text: str, ignore: frozenset[str] = frozenset()) -> set[str]:
    return {t for t in _TOKEN_RE.findall((text or "").lower()) if t not in _STOPWORDS and t not in ignore}


def _has_token_overlap(narration: str, vendor: str, desc: str, ignore: frozenset[str] = frozenset()) -> bool:
    """``ignore`` holds the society's own name words: they appear on every bill and prove nothing."""
    n_toks = _tokens(narration, ignore)
    e_toks = _tokens(f"{vendor} {desc}", ignore)
    if not n_toks or not e_toks:
        return False
    for nt in n_toks:
        for et in e_toks:
            if nt == et or (len(nt) >= 4 and len(et) >= 4 and (nt in et or et in nt)):
                return True
    return False


def is_petty_row(entry) -> bool:
    """A register row recording a petty-cash imprest top-up."""
    text = f"{entry['category']} {entry['subcategory']} {entry['description']} {entry['vendor_name']}"
    return "petty" in text.lower()


def _names_payee(narration: str, vendor: str) -> bool:
    if _has_token_overlap(narration, vendor, ""):
        return True
    # Banks often squash and truncate the payee: "abwatcheries" for "AB WATCHERY SERVICES"
    squashed = _norm_inv(vendor)
    return any(len(commonprefix([part, squashed])) >= 8 for part in re.findall(r"[a-z]+", narration.lower()))


def near_split_hint(debit, rows) -> str | None:
    """Describe same-vendor register rows that add up to within 2% of an unmatched debit.

    Only a hint: the auditor decides, nothing is linked.
    """
    group = [
        r for r in rows
        if not _is_cc_method(r["payment_method"]) and not _is_cash_method(r["payment_method"])
        and _days_between(debit["txn_date"], r["txn_date"]) <= 7
        and _names_payee(debit["narration"], r["vendor_name"])
    ]
    if len(group) < 2:
        return None
    total = sum(r["amount_paise"] for r in group)
    difference = total - debit["debit_paise"]
    if difference == 0 or abs(difference) * 50 > debit["debit_paise"]:
        return None
    numbers = ", ".join(str(r["source_row_no"]) for r in group)
    direction = "more" if difference > 0 else "less"
    return (
        f"Possible split payment: register rows {numbers} total {format_inr(total)}, "
        f"{format_inr(abs(difference))} {direction} than this debit."
    )


def _is_cc_method(method: str) -> bool:
    m = (method or "").lower()
    return "credit" in m or m in {"cc", "card"}


def _is_cash_method(method: str) -> bool:
    return "cash" in (method or "").lower()


def _link_card_items(conn, society_id: int, month_key: str, cc_expenses: list, payments: list) -> tuple[list[int], int]:
    """Match card-statement lines to Credit Card register rows by exact amount, date (<=7d) and merchant.

    Only a 1-to-1 match is linked (to the month's card-bill payment, so it shows as matched);
    anything with several candidates is left alone. Returns (linked expense ids, ambiguous items).
    """
    if not cc_expenses or not payments:
        return [], 0
    items = conn.execute(
        "SELECT id, txn_date, merchant, amount_paise FROM credit_card_items WHERE society_id = ?",
        (society_id,),
    ).fetchall()
    if not items:
        return [], 0

    def _cands(e) -> list:
        near = [
            i for i in items
            if i["amount_paise"] == e["amount_paise"] and _days_between(i["txn_date"], e["txn_date"]) <= 7
        ]
        if len(near) > 1:
            named = [i for i in near if _has_token_overlap(i["merchant"], e["vendor_name"], e["description"])]
            near = named or near
        return near

    by_exp = {e["id"]: _cands(e) for e in cc_expenses}
    exp_per_item: dict[int, int] = {}
    for cands in by_exp.values():
        for i in cands:
            exp_per_item[i["id"]] = exp_per_item.get(i["id"], 0) + 1
    ambiguous_items = {
        i["id"] for cands in by_exp.values() for i in cands
        if len(cands) > 1 or exp_per_item[i["id"]] > 1
    }
    linked: list[int] = []
    for e in cc_expenses:
        cands = by_exp[e["id"]]
        if len(cands) != 1 or exp_per_item[cands[0]["id"]] != 1:
            continue
        pay = min(payments, key=lambda p: (_days_between(p["txn_date"], e["txn_date"]), p["id"]))
        item = cands[0]
        conn.execute(
            """
            INSERT INTO reconciliation_matches (
                society_id, month_key, bank_txn_id, expense_entry_id, match_tier, tds_paise, status, notes
            ) VALUES (?, ?, ?, ?, 'TIER3_SPLIT_CC', 0, 'MATCHED', ?)
            """,
            (society_id, month_key, pay["id"], e["id"],
             f"Card statement line: {item['merchant']} on {item['txn_date']} (settled via card bill payment)"),
        )
        conn.execute("UPDATE credit_card_items SET linked_bank_txn_id = ? WHERE id = ?", (pay["id"], item["id"]))
        linked.append(e["id"])
    return linked, len(ambiguous_items)


def reconcile_month(conn: sqlite3.Connection, society_id: int, month_key: str) -> dict:
    """Run deterministic reconciliation for a single month_key (YYYY-MM), preserving manual overrides."""
    society = conn.execute(
        "SELECT name, financial_year, opening_petty_cash_paise FROM societies WHERE id = ?",
        (society_id,),
    ).fetchone()
    if not society:
        raise ValueError(f"Society id={society_id} not found")
    fiscal_year = FiscalYear.from_label(society["financial_year"])
    if not fiscal_year.contains_month(month_key):
        raise ValueError(f"Month {month_key!r} is outside {society['financial_year']}.")
    overlaps = partial(_has_token_overlap, ignore=society_words(society["name"]))

    # Reset previous non-manual matches & bank classifications for this month
    conn.execute(
        """
        DELETE FROM reconciliation_matches
        WHERE society_id = ? AND month_key = ? AND match_tier != 'MANUAL_OVERRIDE'
        """,
        (society_id, month_key),
    )
    conn.execute(
        """
        UPDATE bank_transactions
        SET classification = 'UNMATCHED'
        WHERE month_key = ?
          AND account_id IN (SELECT id FROM bank_accounts WHERE society_id = ?)
          AND id NOT IN (
              SELECT bank_txn_id FROM reconciliation_matches
              WHERE society_id = ? AND month_key = ? AND match_tier = 'MANUAL_OVERRIDE' AND bank_txn_id IS NOT NULL
          )
        """,
        (month_key, society_id, society_id, month_key),
    )

    # Re-apply persisted monthly_overrides (by content_key)
    overrides = conn.execute(
        "SELECT * FROM monthly_overrides WHERE society_id = ? AND month_key = ?",
        (society_id, month_key),
    ).fetchall()
    for ov in overrides:
        if ov["target_type"] == "BANK_TXN":
            b = conn.execute(
                """
                SELECT bt.id FROM bank_transactions bt
                JOIN bank_accounts ba ON ba.id = bt.account_id
                WHERE ba.society_id = ? AND bt.content_key = ?
                """,
                (society_id, ov["target_content_key"]),
            ).fetchone()
            if not b:
                continue
            e_id = None
            v_id = None
            if ov["linked_content_key"]:
                e = conn.execute(
                    "SELECT id FROM expense_entries WHERE society_id = ? AND content_key = ?",
                    (society_id, ov["linked_content_key"]),
                ).fetchone()
                if e:
                    e_id = e["id"]
                v = conn.execute(
                    "SELECT id FROM vouchers WHERE society_id = ? AND file_hash = ?",
                    (society_id, ov["linked_content_key"]),
                ).fetchone()
                if v:
                    v_id = v["id"]
            conn.execute(
                "UPDATE bank_transactions SET classification = ? WHERE id = ?",
                (ov["resolution_type"], b["id"]),
            )
            exists = conn.execute(
                """
                SELECT id FROM reconciliation_matches
                WHERE society_id = ? AND month_key = ? AND bank_txn_id = ? AND match_tier = 'MANUAL_OVERRIDE'
                """,
                (society_id, month_key, b["id"]),
            ).fetchone()
            if not exists:
                conn.execute(
                    """
                    INSERT INTO reconciliation_matches (
                        society_id, month_key, bank_txn_id, expense_entry_id, voucher_id,
                        match_tier, status, notes
                    ) VALUES (?, ?, ?, ?, ?, 'MANUAL_OVERRIDE', ?, ?)
                    """,
                    (society_id, month_key, b["id"], e_id, v_id, ov["resolution_type"], ov["note"]),
                )

    # Step 1: Pair Corpus<->Operating internal transfers, reversals, and FD transfers
    transfer_stats = pair_internal_transfers_and_reversals(conn, society_id, month_key)

    # Load remaining unmatched bank debits for this month
    bank_debits = conn.execute(
        """
        SELECT bt.id, bt.account_id, ba.fund_type, bt.txn_date, bt.txn_id,
               bt.narration, bt.debit_paise, bt.classification
        FROM bank_transactions bt
        JOIN bank_accounts ba ON ba.id = bt.account_id
        WHERE ba.society_id = ? AND bt.month_key = ? AND bt.debit_paise > 0
        ORDER BY bt.txn_date, bt.id
        """,
        (society_id, month_key),
    ).fetchall()

    # Load all expense entries for this month
    expenses = conn.execute(
        """
        SELECT * FROM expense_entries
        WHERE society_id = ? AND month_key = ?
        ORDER BY txn_date, id
        """,
        (society_id, month_key),
    ).fetchall()

    matched_bank_ids: set[int] = {
        b["id"] for b in bank_debits if b["classification"] != "UNMATCHED"
    }
    matched_exp_ids: set[int] = {
        r[0]
        for r in conn.execute(
            "SELECT expense_entry_id FROM reconciliation_matches WHERE society_id = ? AND expense_entry_id IS NOT NULL AND bank_txn_id IS NOT NULL",
            (society_id,),
        )
    }

    # Separate CC register swipes & Cash register expenses (they don't match 1-to-1 to normal bank debits)
    cc_expenses = [e for e in expenses if e["is_non_expense_transfer"] == 0 and _is_cc_method(e["payment_method"])]
    cash_expenses = [e for e in expenses if e["is_non_expense_transfer"] == 0 and _is_cash_method(e["payment_method"])]
    bank_eligible_expenses = [
        e for e in expenses
        if e["id"] not in matched_exp_ids
        and not _is_cc_method(e["payment_method"])
        and not _is_cash_method(e["payment_method"])
        and not _CC_DESC_RE.search(e["description"] or "")
    ]

    # Step 2: Classify Credit Card bill payments & Petty Cash withdrawals on bank side
    cc_bill_payments_paise = 0
    cc_payment_txns: list = []
    cash_withdrawals_paise = 0
    tds_challans_paise = 0

    for b in bank_debits:
        if b["id"] in matched_bank_ids:
            continue
        if _CC_BANK_RE.search(b["narration"]):
            matched_bank_ids.add(b["id"])
            cc_bill_payments_paise += b["debit_paise"]
            cc_payment_txns.append(b)
            conn.execute(
                "UPDATE bank_transactions SET classification = 'CC_BILL_PAYMENT' WHERE id = ?",
                (b["id"],),
            )
            conn.execute(
                """
                INSERT INTO reconciliation_matches (
                    society_id, month_key, bank_txn_id, match_tier, status, notes
                ) VALUES (?, ?, ?, 'TIER3_SPLIT_CC', 'CC_BILL_PAYMENT', 'Credit card bill settlement (bridged to CC swipes)')
                """,
                (society_id, month_key, b["id"]),
            )
        elif _CASH_BANK_RE.search(b["narration"]):
            matched_bank_ids.add(b["id"])
            cash_withdrawals_paise += b["debit_paise"]
            conn.execute(
                "UPDATE bank_transactions SET classification = 'PETTY_CASH_WITHDRAWAL' WHERE id = ?",
                (b["id"],),
            )
            # The register often records the same top-up; pair it so it does not linger as unmatched.
            # The row may be dated across the month end, so look beyond this month.
            top_ups = [
                e for e in conn.execute(
                    """
                    SELECT * FROM expense_entries
                    WHERE society_id = ? AND amount_paise = ? AND is_non_expense_transfer = 0
                      AND txn_date BETWEEN date(?, '-3 days') AND date(?, '+3 days')
                    ORDER BY id
                    """,
                    (society_id, b["debit_paise"], b["txn_date"], b["txn_date"]),
                )
                if e["id"] not in matched_exp_ids and is_petty_row(e)
                and not _is_cc_method(e["payment_method"]) and not _is_cash_method(e["payment_method"])
            ]
            top_up_id = None
            if top_ups:
                top_up_id = min(top_ups, key=lambda e: _days_between(b["txn_date"], e["txn_date"]))["id"]
                matched_exp_ids.add(top_up_id)
            conn.execute(
                """
                INSERT INTO reconciliation_matches (
                    society_id, month_key, bank_txn_id, expense_entry_id, match_tier, status, notes
                ) VALUES (?, ?, ?, ?, 'PETTY_CASH', 'MATCHED', 'Bank cash withdrawal to Petty Cash imprest')
                """,
                (society_id, month_key, b["id"], top_up_id),
            )

    tier_counts = {"TIER1_EXACT": 0, "TIER2_WINDOW": 0, "TIER3_TDS_NET": 0, "TIER3_SPLIT_CC": 0}

    def _record_match(b_row, e_row, tier: str, tds_p: int = 0, note: str = ""):
        matched_bank_ids.add(b_row["id"])
        matched_exp_ids.add(e_row["id"])
        tier_counts[tier] = tier_counts.get(tier, 0) + 1
        cls = "NON_EXPENSE_TRANSFER" if e_row["is_non_expense_transfer"] else "MATCHED"
        conn.execute(
            "UPDATE bank_transactions SET classification = ? WHERE id = ?",
            (cls, b_row["id"]),
        )
        conn.execute(
            """
            INSERT INTO reconciliation_matches (
                society_id, month_key, bank_txn_id, expense_entry_id,
                match_tier, tds_paise, status, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (society_id, month_key, b_row["id"], e_row["id"], tier, tds_p, cls, note),
        )

    # Step 3A: Tier 1 Exact (exact amount + <=3 days + token overlap)
    for b in bank_debits:
        if b["id"] in matched_bank_ids:
            continue
        for e in bank_eligible_expenses:
            if e["id"] in matched_exp_ids:
                continue
            if (
                b["debit_paise"] == e["amount_paise"]
                and _days_between(b["txn_date"], e["txn_date"]) <= 3
                and overlaps(b["narration"], e["vendor_name"], e["description"])
            ):
                _record_match(b, e, "TIER1_EXACT", note="Exact amount, date <=3d, vendor match")
                break

    # Step 3B: Tier 2 Window (exact amount + <=7 days, closest date first)
    for b in bank_debits:
        if b["id"] in matched_bank_ids:
            continue
        candidates = [
            e for e in bank_eligible_expenses
            if e["id"] not in matched_exp_ids
            and b["debit_paise"] == e["amount_paise"]
            and _days_between(b["txn_date"], e["txn_date"]) <= 7
        ]
        if candidates:
            candidates.sort(key=lambda e: _days_between(b["txn_date"], e["txn_date"]))
            _record_match(b, candidates[0], "TIER2_WINDOW", note="Exact amount, date <=7d")

    # Step 3C: Tier 3 Split / Consolidated (1 bank debit covering 2..6 same-window register rows with exact sum)
    for b in bank_debits:
        if b["id"] in matched_bank_ids:
            continue
        window_exps = [
            e for e in bank_eligible_expenses
            if e["id"] not in matched_exp_ids
            and e["amount_paise"] < b["debit_paise"]
            and _days_between(b["txn_date"], e["txn_date"]) <= 4
        ]
        if len(window_exps) < 2:
            continue
        # Prioritize vendor-overlapping rows first so we never combine unrelated expenses
        vendor_exps = [
            e for e in window_exps
            if overlaps(b["narration"], e["vendor_name"], e["description"])
        ]
        pool = vendor_exps if len(vendor_exps) >= 2 else window_exps[:12]
        found_combo = None
        for r_len in range(2, min(7, len(pool) + 1)):
            for combo in combinations(pool, r_len):
                if sum(e["amount_paise"] for e in combo) == b["debit_paise"]:
                    if any(overlaps(b["narration"], e["vendor_name"], e["description"]) for e in combo):
                        found_combo = combo
                        break
            if found_combo:
                break
        if found_combo:
            matched_bank_ids.add(b["id"])
            tier_counts["TIER3_SPLIT_CC"] = tier_counts.get("TIER3_SPLIT_CC", 0) + 1
            conn.execute(
                "UPDATE bank_transactions SET classification = 'MATCHED' WHERE id = ?",
                (b["id"],),
            )
            for e in found_combo:
                matched_exp_ids.add(e["id"])
                conn.execute(
                    """
                    INSERT INTO reconciliation_matches (
                        society_id, month_key, bank_txn_id, expense_entry_id,
                        match_tier, tds_paise, status, notes
                    ) VALUES (?, ?, ?, ?, 'TIER3_SPLIT_CC', 0, 'MATCHED', ?)
                    """,
                    (
                        society_id,
                        month_key,
                        b["id"],
                        e["id"],
                        f"1-to-{len(found_combo)} split payment match (sum = ₹{b['debit_paise']/100:,.2f})",
                    ),
                )

    # Step 3D: Tier 3 TDS-Net (requires vendor/narration token overlap & excludes Petty Cash)
    total_tds_deducted_paise = 0
    for b in bank_debits:
        if b["id"] in matched_bank_ids:
            continue
        matched_tds = False
        for e in bank_eligible_expenses:
            if e["id"] in matched_exp_ids or e["amount_paise"] <= b["debit_paise"]:
                continue
            if "petty" in (e["category"] or "").lower():
                continue
            if _days_between(b["txn_date"], e["txn_date"]) > 7:
                continue
            if not overlaps(b["narration"], e["vendor_name"], e["description"]):
                continue
            for rate in _TDS_RATES:
                expected_tds = round(e["amount_paise"] * rate / 100)
                expected_net = e["amount_paise"] - expected_tds
                if abs(b["debit_paise"] - expected_net) <= 100:
                    actual_tds = e["amount_paise"] - b["debit_paise"]
                    total_tds_deducted_paise += actual_tds
                    _record_match(
                        b, e, "TIER3_TDS_NET", tds_p=actual_tds,
                        note=f"Net of {rate}% TDS (₹{actual_tds/100:,.2f})",
                    )
                    matched_tds = True
                    break
            if matched_tds:
                break

    # Step 3D: Identify TDS government/NSDL challan debits
    for b in bank_debits:
        if b["id"] in matched_bank_ids:
            continue
        if _TDS_CHALLAN_RE.search(b["narration"]):
            tds_challans_paise += b["debit_paise"]
            matched_bank_ids.add(b["id"])
            conn.execute(
                "UPDATE bank_transactions SET classification = 'TDS_CHALLAN' WHERE id = ?",
                (b["id"],),
            )
            conn.execute(
                """
                INSERT INTO reconciliation_matches (
                    society_id, month_key, bank_txn_id, match_tier, status, notes
                ) VALUES (?, ?, ?, 'TDS_CHALLAN', 'MATCHED', 'Statutory TDS remittance to Govt/NSDL')
                """,
                (society_id, month_key, b["id"]),
            )

    # Step 3C: link card-statement lines to the register's Credit Card rows (unique matches only)
    cc_linked, cc_ambiguous = _link_card_items(
        conn, society_id, month_key,
        [e for e in cc_expenses if e["id"] not in matched_exp_ids],
        cc_payment_txns,
    )
    for eid in cc_linked:
        matched_exp_ids.add(eid)
    tier_counts["TIER3_SPLIT_CC"] += len(cc_linked)

    # Step 4: Petty Cash Imprest Roll-Forward
    opening_pc = int(society["opening_petty_cash_paise"])
    # Add prior months' net petty cash movement
    prior_wd = conn.execute(
        """
        SELECT COALESCE(SUM(bt.debit_paise), 0)
        FROM bank_transactions bt
        JOIN bank_accounts ba ON ba.id = bt.account_id
        WHERE ba.society_id = ? AND bt.month_key >= ? AND bt.month_key < ?
          AND bt.classification = 'PETTY_CASH_WITHDRAWAL'
        """,
        (society_id, fiscal_year.start_month_key, month_key),
    ).fetchone()[0]
    prior_cash_exp = conn.execute(
        """
        SELECT COALESCE(SUM(amount_paise), 0)
        FROM expense_entries
        WHERE society_id = ? AND month_key >= ? AND month_key < ? AND is_non_expense_transfer = 0
          AND LOWER(payment_method) LIKE '%cash%'
        """,
        (society_id, fiscal_year.start_month_key, month_key),
    ).fetchone()[0]
    month_pc_opening = opening_pc + prior_wd - prior_cash_exp
    month_cash_exp_paise = sum(e["amount_paise"] for e in cash_expenses)
    month_pc_closing = month_pc_opening + cash_withdrawals_paise - month_cash_exp_paise

    # Restore confirmed links before automatic matching, including shared bills.
    confirmed = conn.execute(
        """
        SELECT e.id AS expense_id, v.id AS voucher_id
        FROM receipt_reviews rr
        JOIN expense_entries e ON e.society_id = rr.society_id AND e.content_key = rr.expense_content_key
        JOIN vouchers v ON v.society_id = rr.society_id AND v.file_hash = rr.voucher_file_hash
        WHERE rr.society_id = ? AND e.month_key = ?
          AND NOT EXISTS (
              SELECT 1 FROM reconciliation_matches m
              WHERE m.society_id = e.society_id AND m.expense_entry_id = e.id
                AND m.voucher_id IS NOT NULL
          )
        """,
        (society_id, month_key),
    ).fetchall()
    for row in confirmed:
        updated = conn.execute(
            "UPDATE reconciliation_matches SET voucher_id = ? "
            "WHERE society_id = ? AND month_key = ? AND expense_entry_id = ?",
            (row["voucher_id"], society_id, month_key, row["expense_id"]),
        ).rowcount
        if not updated:
            conn.execute(
                """
                INSERT INTO reconciliation_matches
                    (society_id, month_key, expense_entry_id, voucher_id, match_tier, status, notes)
                VALUES (?, ?, ?, ?, 'AUTO_VOUCHER', 'VOUCHED', 'Previously confirmed receipt')
                """,
                (society_id, month_key, row["expense_id"], row["voucher_id"]),
            )

    # Step 5: Auto-match unlocked digital PDFs / named bills to reconciled expenses
    # (runs before manual EXPENSE_VOUCHER overrides so human links always win)
    _auto_match_vouchers(conn, society_id, month_key)

    # Re-apply any voucher overrides linked to expense_entries
    for ov in overrides:
        if ov["target_type"] == "EXPENSE_VOUCHER" and ov["linked_content_key"]:
            e = conn.execute(
                "SELECT id FROM expense_entries WHERE society_id = ? AND content_key = ?",
                (society_id, ov["target_content_key"]),
            ).fetchone()
            v = conn.execute(
                "SELECT id FROM vouchers WHERE society_id = ? AND file_hash = ?",
                (society_id, ov["linked_content_key"]),
            ).fetchone()
            if e and v:
                updated = conn.execute(
                    """
                    UPDATE reconciliation_matches SET voucher_id = ?
                    WHERE society_id = ? AND month_key = ? AND expense_entry_id = ?
                    """,
                    (v["id"], society_id, month_key, e["id"]),
                ).rowcount
                has_bank_match = conn.execute(
                    """
                    SELECT 1 FROM reconciliation_matches
                    WHERE society_id = ? AND month_key = ? AND expense_entry_id = ? AND bank_txn_id IS NOT NULL
                    LIMIT 1
                    """,
                    (society_id, month_key, e["id"]),
                ).fetchone() is not None
                if has_bank_match:
                    conn.execute(
                        """
                        DELETE FROM reconciliation_matches
                        WHERE society_id = ? AND month_key = ? AND expense_entry_id = ?
                          AND bank_txn_id IS NULL AND match_tier = 'MANUAL_OVERRIDE'
                        """,
                        (society_id, month_key, e["id"]),
                    )
                elif updated == 0:
                    conn.execute(
                        """
                        INSERT INTO reconciliation_matches (
                            society_id, month_key, expense_entry_id, voucher_id,
                            match_tier, status, notes
                        ) VALUES (?, ?, ?, ?, 'MANUAL_OVERRIDE', 'VOUCHED', ?)
                        """,
                        (society_id, month_key, e["id"], v["id"], ov["note"]),
                    )

    conn.commit()

    unrecorded_debits = [b for b in bank_debits if b["id"] not in matched_bank_ids]
    unmatched_expenses = [e for e in bank_eligible_expenses if e["id"] not in matched_exp_ids]
    cc_register_swipes_paise = sum(e["amount_paise"] for e in cc_expenses)

    return {
        "month_key": month_key,
        "total_bank_debits_count": len(bank_debits),
        "total_bank_debits_paise": sum(b["debit_paise"] for b in bank_debits),
        "matched_bank_debits_count": len(bank_debits) - len(unrecorded_debits),
        "unrecorded_bank_debits_count": len(unrecorded_debits),
        "unrecorded_bank_debits_paise": sum(b["debit_paise"] for b in unrecorded_debits),
        "unmatched_register_count": len(unmatched_expenses),
        "unmatched_register_paise": sum(e["amount_paise"] for e in unmatched_expenses),
        "tier_counts": tier_counts,
        "tds_matches": tier_counts["TIER3_TDS_NET"],
        "total_tds_deducted_paise": total_tds_deducted_paise,
        "tds_challans_paise": tds_challans_paise,
        "cc_bill_payments_paise": cc_bill_payments_paise,
        "cc_register_swipes_paise": cc_register_swipes_paise,
        "cc_variance_paise": cc_bill_payments_paise - cc_register_swipes_paise,
        "cc_items_linked": len(cc_linked),
        "cc_items_ambiguous": cc_ambiguous,
        "transfers": transfer_stats,
        "petty_cash": {
            "opening_paise": month_pc_opening,
            "withdrawals_paise": cash_withdrawals_paise,
            "cash_expenses_paise": month_cash_exp_paise,
            "closing_paise": month_pc_closing,
        },
    }
