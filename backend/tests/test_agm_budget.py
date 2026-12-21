from datetime import date
from pathlib import Path

import openpyxl

from rwa_audit.db import init_db
from rwa_audit.exporters.agm_budget import (
    build_agm_budget_analysis,
    export_agm_budget_markdown,
    export_agm_budget_workbook,
)


def _seed_agm_workspace(db_path: Path, financial_year: str = "FY 2026-27"):
    conn = init_db(db_path)
    society_id = conn.execute(
        "INSERT INTO societies (name, financial_year, workspace_dir) VALUES (?, ?, ?)",
        ("Test RWA", financial_year, str(db_path.parent / "workspace")),
    ).lastrowid
    entries = [
        ("prior-fy", "2026-03-31", "Utilities", "Electricity - Common Areas", 50000, 0),
        ("april", "2026-04-15", "Utilities", "Electricity - Common Areas", 10000, 0),
        ("may", "2026-05-15", "Utilities", "Electricity - Common Areas", 20000, 0),
        ("future", "2026-07-01", "Maintenance & Repairs", "Plumbing", 90000, 0),
        ("transfer", "2026-06-15", "Utilities", "Water Tankers", 50000, 1),
    ]
    for key, txn_date, category, subcategory, amount_paise, is_transfer in entries:
        conn.execute(
            """
            INSERT INTO expense_entries (
                society_id, content_key, txn_date, month_key, category, subcategory,
                amount_paise, is_non_expense_transfer
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                society_id,
                key,
                txn_date,
                txn_date[:7],
                category,
                subcategory,
                amount_paise,
                is_transfer,
            ),
        )
    conn.commit()
    return conn, society_id


def test_agm_analysis_scopes_fy_as_of_date_and_excludes_transfers(tmp_path: Path):
    conn, society_id = _seed_agm_workspace(tmp_path / "audit.db")
    try:
        analysis = build_agm_budget_analysis(conn, society_id, date(2026, 6, 30))
    finally:
        conn.close()

    assert analysis["elapsed_months"] == 3
    assert analysis["expense_entry_count"] == 2
    assert analysis["actual_total_paise"] == 30000
    assert analysis["forecast_total_paise"] == 120000
    assert analysis["months_with_entries"] == 2
    assert analysis["categories"][0]["category"] == "Utilities"
    assert analysis["categories"][0]["active_months"] == 2
    assert analysis["categories"][0]["confidence"] == "Low"
    assert analysis["monthly_totals"][-1]["amount_paise"] is None
    assert any("energy" in idea["title"].casefold() for idea in analysis["recommendations"])
    assert any("sparse" in idea["guardrail"].casefold() for idea in analysis["recommendations"])


def test_agm_exports_include_method_references_and_workbook_sheets(tmp_path: Path):
    conn, society_id = _seed_agm_workspace(tmp_path / "audit.db")
    try:
        for key, category, amount_paise in (
            ("admin", "Admin & Legal", 8000),
            ("community", "Community & Events", 6000),
            ("petty-cash", "Petty Cash", 5000),
        ):
            conn.execute(
                """
                INSERT INTO expense_entries (
                    society_id, content_key, txn_date, month_key, category, amount_paise
                ) VALUES (?, ?, '2026-04-20', '2026-04', ?, ?)
                """,
                (society_id, key, category, amount_paise),
            )
        conn.commit()
        analysis = build_agm_budget_analysis(conn, society_id, date(2026, 6, 30))
    finally:
        conn.close()

    markdown_path = export_agm_budget_markdown(analysis, tmp_path / "AGM_Insights.md")
    workbook_path = export_agm_budget_workbook(analysis, tmp_path / "AGM_Insights.xlsx")

    markdown = markdown_path.read_text(encoding="utf-8")
    assert "Indicative full-year run-rate" in markdown
    assert "not an approved budget" in markdown
    assert "beeindia.gov.in" in markdown
    assert "| Petty Cash |" in markdown
    workbook = openpyxl.load_workbook(workbook_path, data_only=True)
    try:
        assert workbook.sheetnames == [
            "Summary",
            "Category Analysis",
            "Monthly Trend",
            "Review Ideas",
            "Research References",
        ]
        assert workbook["Category Analysis"]["D2"].value == 1200.0
    finally:
        workbook.close()


def test_agm_analysis_does_not_report_zero_budget_for_future_fy(tmp_path: Path):
    conn, society_id = _seed_agm_workspace(tmp_path / "audit.db", "FY 2027-28")
    try:
        analysis = build_agm_budget_analysis(conn, society_id, date(2026, 12, 21))
    finally:
        conn.close()

    assert analysis["elapsed_months"] == 0
    assert analysis["forecast_total_paise"] is None
    assert analysis["categories"] == []


def test_agm_run_rate_uses_one_month_minimum_exposure(tmp_path: Path):
    conn, society_id = _seed_agm_workspace(tmp_path / "audit.db")
    try:
        analysis = build_agm_budget_analysis(conn, society_id, date(2026, 4, 15))
    finally:
        conn.close()

    assert analysis["actual_total_paise"] == 10000
    assert analysis["forecast_total_paise"] == 120000
