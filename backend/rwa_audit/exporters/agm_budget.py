"""Local AGM expense analysis and shareable budget-planning exports."""

from __future__ import annotations

from calendar import monthrange
from datetime import date
from pathlib import Path
import sqlite3
from typing import Any

import openpyxl

from rwa_audit.branding import COPYRIGHT_LINE
from rwa_audit.exporters.safe_cells import store_formulas_as_text
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill

from rwa_audit.fiscal_year import FiscalYear
from rwa_audit.money import format_inr, from_paise

_HEADER_FILL = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
_HEADER_FONT = Font(color="FFFFFF", bold=True, size=10)
_TITLE_FONT = Font(bold=True, size=14, color="1F4E78")
_INR_FMT = '₹#,##,##0.00'

_REFERENCES = {
    "BEE_SNL": {
        "title": "Bureau of Energy Efficiency — Standards & Labelling",
        "url": "https://beeindia.gov.in/show_content.php?lang=1&level=1&ls_id=372&lid=322",
        "relevance": "BEE describes energy-efficiency choices that reduce consumption without diminishing service levels.",
    },
    "CPHEEO_WATER": {
        "title": "CPHEEO Manual on Water Supply and Treatment Systems",
        "url": "https://www.nitiforstates.gov.in/policy-viewer?id=PNC518E000041",
        "relevance": "A government-hosted technical reference for water-supply and treatment design, operation, and maintenance.",
    },
    "MNRE_SOLAR": {
        "title": "PM Surya Ghar — National Portal for Rooftop Solar",
        "url": "https://pmsuryaghar.gov.in/",
        "relevance": "Official MNRE portal; check current eligibility and utility requirements rather than assuming a common-area subsidy.",
    },
}


def _round_ratio_half_up(value: int, denominator: int) -> int:
    if denominator <= 0:
        raise ValueError("denominator must be positive")
    sign = -1 if value < 0 else 1
    quotient, remainder = divmod(abs(value), denominator)
    if remainder * 2 >= denominator:
        quotient += 1
    return sign * quotient


def _forecast_paise(actual_paise: int, elapsed_months: int, cutoff_date: date) -> int:
    days_in_current_month = monthrange(cutoff_date.year, cutoff_date.month)[1]
    elapsed_month_units = max(
        days_in_current_month,
        (elapsed_months - 1) * days_in_current_month + cutoff_date.day,
    )
    return _round_ratio_half_up(
        actual_paise * 12 * days_in_current_month,
        elapsed_month_units,
    )


def _month_keys(fiscal_year: FiscalYear, count: int) -> list[str]:
    keys: list[str] = []
    for offset in range(count):
        month_index = 3 + offset
        year = fiscal_year.start_year + month_index // 12
        month = month_index % 12 + 1
        keys.append(f"{year:04d}-{month:02d}")
    return keys


def _confidence(active_months: int, elapsed_months: int) -> str:
    if elapsed_months >= 6 and active_months >= 6:
        return "Moderate"
    if elapsed_months >= 3 and active_months >= 3:
        return "Moderate"
    return "Low"


def _recommendations(
    category_signals: dict[str, str],
    categories: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    recommendations: list[dict[str, Any]] = []

    def add(
        title: str,
        evidence: str,
        action: str,
        guardrail: str,
        references: list[str] | None = None,
    ) -> None:
        recommendations.append({
            "title": title,
            "evidence": evidence,
            "action": action,
            "guardrail": guardrail,
            "references": references or [],
        })

    signal_text = " ".join(category_signals.values()).casefold()
    if any(term in signal_text for term in ("electricity", "generator fuel", "diesel", "power")):
        add(
            "Review common-area energy use",
            "The register includes electricity or generator-fuel expenses.",
            "Track consumption by common meter and major load; review operating schedules and compare energy-efficient equipment when replacements are already due.",
            "Do not reduce emergency lighting, lift availability, ventilation, or other agreed service levels. BEE guidance explicitly pairs energy savings with maintaining service.",
            ["BEE_SNL"],
        )
    if any(term in signal_text for term in ("water", "tanker", "stp", "pump", "treatment")):
        add(
            "Check water and treatment operating costs",
            "The register includes water-supply, pump, or treatment expenses.",
            "Compare tanker volume and cost per delivery; check meter readings, leaks, overflow controls, pump schedules, and treatment-plant operating logs before setting the next provision.",
            "Do not reduce potable-water quality checks, required treatment, or reliable water availability.",
            ["CPHEEO_WATER"],
        )
    if any(term in signal_text for term in ("lift", "maintenance", "repair", "equipment")):
        add(
            "Benchmark maintenance against service outcomes",
            "The register includes maintenance, repair, lift, or equipment expenses.",
            "At renewal, compare like-for-like scope, response times, uptime, exclusions, and lifecycle cost across quotations; review repeat call-outs for preventable causes.",
            "Do not defer safety inspections or preventive maintenance to create a short-term budget reduction.",
        )
    if any(term in signal_text for term in ("security", "cctv", "access control", "gate")):
        add(
            "Review security contract scope",
            "The register includes security or access-control expenses.",
            "Compare the contracted roster, site coverage, response expectations, and equipment uptime with actual service records before renewal.",
            "Do not reduce required coverage or emergency response without a documented risk review and society approval.",
        )
    if any(term in signal_text for term in ("housekeeping", "cleaning", "garbage", "pest", "garden")):
        add(
            "Measure housekeeping outcomes",
            "The register includes housekeeping, cleaning, waste, pest-control, or gardening expenses.",
            "Review common-area checklists, complaint trends, and task frequency; adjust low-use-area schedules only where hygiene and resident service remain unchanged.",
            "Do not reduce sanitation, waste handling, pest-control, or essential cleaning standards.",
        )
    if any(term in signal_text for term in ("solar", "electricity - common areas")):
        add(
            "Assess rooftop-solar feasibility",
            "The register includes common-area electricity expenses.",
            "If the society controls a suitable roof, request a technical and tariff-feasibility review for the common meter and confirm current DISCOM and scheme requirements.",
            "Treat savings and subsidies as unconfirmed until a site assessment, approvals, and current eligibility are verified.",
            ["MNRE_SOLAR"],
        )

    sparse_categories = [
        row
        for row in categories
        if row["active_months"] < 3 and row["actual_paise"] > 0
    ][:3]
    for row in sparse_categories:
        add(
            f"Validate the {row['category']} provision",
            f"Only {row['active_months']} month(s) contain entries for this category so far.",
            "Check annual contracts, seasonal work, planned replacements, and statutory obligations with the responsible committee before using the run-rate as a budget.",
            "Sparse register history is not evidence that the service or expense will not recur.",
        )

    return recommendations


def build_agm_budget_analysis(
    conn: sqlite3.Connection,
    society_id: int,
    as_of_date: date | None = None,
) -> dict[str, Any]:
    """Summarize in-FY expense entries and calculate a transparent run-rate projection."""
    society = conn.execute(
        "SELECT name, financial_year FROM societies WHERE id = ?",
        (society_id,),
    ).fetchone()
    if society is None:
        raise ValueError(f"Society {society_id} was not found")

    fiscal_year = FiscalYear.from_label(society["financial_year"])
    report_date = as_of_date or date.today()
    cutoff_date = min(report_date, fiscal_year.end_date)
    elapsed_months = 0
    if cutoff_date >= fiscal_year.start_date:
        elapsed_months = min(
            12,
            (cutoff_date.year - fiscal_year.start_year) * 12 + cutoff_date.month - 3,
        )
    months = _month_keys(fiscal_year, elapsed_months)
    coverage_start = fiscal_year.start_date.isoformat()
    categories_by_name: dict[str, dict[str, Any]] = {}
    monthly_totals: dict[str, dict[str, Any]] = {
        month_key: {"month_key": month_key, "amount_paise": 0, "entry_count": 0}
        for month_key in months
    }

    rows = []
    if elapsed_months:
        rows = conn.execute(
            """
            SELECT txn_date, category, subcategory, amount_paise
            FROM expense_entries
            WHERE society_id = ? AND txn_date >= ? AND txn_date <= ?
              AND is_non_expense_transfer = 0
            ORDER BY txn_date, id
            """,
            (society_id, coverage_start, cutoff_date.isoformat()),
        ).fetchall()

    for row in rows:
        category = (row["category"] or "").strip() or "Uncategorised"
        month_key = row["txn_date"][:7]
        amount_paise = int(row["amount_paise"])
        summary = categories_by_name.setdefault(
            category,
            {
                "category": category,
                "actual_paise": 0,
                "active_month_keys": set(),
                "signals": [],
            },
        )
        summary["actual_paise"] += amount_paise
        if amount_paise:
            summary["active_month_keys"].add(month_key)
        summary["signals"].append(f"{category} {row['subcategory'] or ''}")
        if month_key in monthly_totals:
            monthly_totals[month_key]["amount_paise"] += amount_paise
            monthly_totals[month_key]["entry_count"] += 1
    actual_total_paise = sum(item["actual_paise"] for item in categories_by_name.values())
    category_rows: list[dict[str, Any]] = []
    category_signals: dict[str, str] = {}
    for category, item in categories_by_name.items():
        actual_paise = item["actual_paise"]
        active_months = len(item["active_month_keys"])
        forecast_paise = (
            _forecast_paise(actual_paise, elapsed_months, cutoff_date)
            if elapsed_months
            else None
        )
        category_rows.append({
            "category": category,
            "actual_paise": actual_paise,
            "share_percent": round(actual_paise * 100 / actual_total_paise, 2)
            if actual_total_paise
            else 0.0,
            "forecast_paise": forecast_paise,
            "active_months": active_months,
            "confidence": _confidence(active_months, elapsed_months),
        })
        category_signals[category] = " ".join(item["signals"])
    category_rows.sort(key=lambda item: (-item["actual_paise"], item["category"].casefold()))

    has_expenses = bool(rows)
    forecast_total_paise = (
        sum(int(item["forecast_paise"]) for item in category_rows)
        if has_expenses and elapsed_months
        else None
    )
    months_with_entries = sum(1 for item in monthly_totals.values() if item["entry_count"])
    overall_confidence = (
        _confidence(months_with_entries, elapsed_months)
        if has_expenses and elapsed_months
        else "Not available"
    )
    for item in monthly_totals.values():
        if not item["entry_count"]:
            item["amount_paise"] = None

    return {
        "society_name": society["name"],
        "financial_year": society["financial_year"],
        "as_of_date": report_date.isoformat(),
        "data_through": cutoff_date.isoformat(),
        "elapsed_months": elapsed_months,
        "remaining_months": max(0, 12 - elapsed_months),
        "months_with_entries": months_with_entries,
        "expense_entry_count": len(rows),
        "actual_total_paise": actual_total_paise,
        "forecast_total_paise": forecast_total_paise,
        "confidence": overall_confidence,
        "categories": category_rows,
        "monthly_totals": list(monthly_totals.values()),
        "recommendations": _recommendations(category_signals, category_rows),
        "method": (
            "For each category, annualized run-rate = in-scope actual spend to the data-through date "
            "divided by completed FY months plus the elapsed fraction of the current month (with a one-month "
            "minimum exposure), multiplied by 12. "
            "This is a planning baseline, not an approved budget or a seasonal forecast."
        ),
        "references": _REFERENCES,
    }


def _markdown_cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def render_agm_budget_markdown(analysis: dict[str, Any]) -> str:
    lines = [
        f"# AGM Budget & Expense Insights — {analysis['society_name']} ({analysis['financial_year']})",
        "",
        f"**Report date:** {analysis['as_of_date']}  ",
        f"**Expense data included through:** {analysis['data_through']}  ",
        f"**Register coverage:** {analysis['months_with_entries']} month(s) with entries out of "
        f"{analysis['elapsed_months']} elapsed FY month(s); {analysis['expense_entry_count']} expense entries",
        "",
        "## Executive summary",
        "",
        f"- **Actual expense entries:** {format_inr(analysis['actual_total_paise'])}",
    ]
    if analysis["forecast_total_paise"] is None:
        lines.append("- **Indicative full-year run-rate:** Not available — no in-scope expense entries or no elapsed FY months.")
    else:
        lines.append(
            f"- **Indicative full-year run-rate:** {format_inr(analysis['forecast_total_paise'])} "
            f"({analysis['confidence']} confidence)"
        )
    lines.extend([
        "",
        "The projection is a transparent run-rate baseline from the expense register, not a guaranteed outcome. "
        "It does not include future contract changes, inflation, seasonal timing, planned capital work, or expenses "
        "missing from the register. A partial current month is pro-rated by days elapsed, but payment timing can still skew it.",
        "",
        "## Spend by category",
        "",
        "| Category | Actual to date | Share | Indicative FY run-rate | Active months | Confidence |",
        "|---|---:|---:|---:|---:|---|",
    ])
    for item in analysis["categories"]:
        forecast = (
            format_inr(item["forecast_paise"])
            if item["forecast_paise"] is not None
            else "Not available"
        )
        lines.append(
            f"| {_markdown_cell(item['category'])} | {format_inr(item['actual_paise'])} "
            f"| {item['share_percent']:.2f}% | {forecast} | {item['active_months']} "
            f"| {item['confidence']} |"
        )
    if not analysis["categories"]:
        lines.append("| No in-scope expense entries | — | — | Not available | 0 | Not available |")

    lines.extend(["", "## Monthly register coverage", "", "| Month | Entries | Actual spend |", "|---|---:|---:|"])
    for item in analysis["monthly_totals"]:
        amount = format_inr(item["amount_paise"]) if item["amount_paise"] is not None else "No entries"
        lines.append(f"| {item['month_key']} | {item['entry_count']} | {amount} |")
    if not analysis["monthly_totals"]:
        lines.append("| No elapsed months in this FY | — | — |")

    lines.extend(["", "## Operational review ideas", ""])
    if analysis["recommendations"]:
        for item in analysis["recommendations"]:
            refs = ", ".join(f"[{reference}]" for reference in item["references"])
            lines.extend([
                f"### {item['title']}",
                "",
                f"- **What the register shows:** {item['evidence']}",
                f"- **Review action:** {item['action']}",
                f"- **Service-quality guardrail:** {item['guardrail']}",
            ])
            if refs:
                lines.append(f"- **References:** {refs}")
            lines.append("")
    else:
        lines.append(
            "No category-specific suggestions were generated. Import or record in-scope expenses before drawing "
            "operational conclusions; missing entries are not treated as proof of zero need."
        )

    lines.extend([
        "## Method and limitations",
        "",
        analysis["method"],
        "",
        "Confidence describes the number of months with recorded category activity; it does not verify that the "
        "register is complete or that invoices, bank transactions, and service quality have been independently "
        "checked. Sparse or one-off categories require committee review and a manual provision for known annual "
        "contracts, statutory duties, reserves, and planned works. Do not use the run-rate alone to approve service cuts.",
        "",
        "## References",
        "",
    ])
    for key, reference in analysis["references"].items():
        lines.append(f"- [{reference['title']}]({reference['url']}) — {reference['relevance']}")
    lines.append("")
    return "\n".join(lines)


def _style_headers(ws, row_idx: int, col_count: int) -> None:
    for column in range(1, col_count + 1):
        cell = ws.cell(row=row_idx, column=column)
        cell.fill = _HEADER_FILL
        cell.font = _HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.freeze_panes = f"A{row_idx + 1}"


def _auto_widths(ws) -> None:
    for column in ws.columns:
        max_length = 10
        column_letter = column[0].column_letter
        for cell in column[:200]:
            value = str(cell.value or "")
            max_length = min(max(max_length, len(value)), 60)
        ws.column_dimensions[column_letter].width = max_length + 3


def export_agm_budget_workbook(analysis: dict[str, Any], out_path: Path) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    workbook = openpyxl.Workbook()

    summary = workbook.active
    summary.title = "Summary"
    summary["A1"] = f"{analysis['society_name']} — AGM Budget & Expense Insights"
    summary["A1"].font = _TITLE_FONT
    summary.append(["Financial year", analysis["financial_year"]])
    summary.append(["Report date", analysis["as_of_date"]])
    summary.append(["Expense data through", analysis["data_through"]])
    summary.append(["Elapsed FY months", analysis["elapsed_months"]])
    summary.append(["Months with entries", analysis["months_with_entries"]])
    summary.append(["Expense entry count", analysis["expense_entry_count"]])
    summary.append(["Actual spend to date (₹)", float(from_paise(analysis["actual_total_paise"]))])
    summary.append([
        "Indicative FY run-rate (₹)",
        float(from_paise(analysis["forecast_total_paise"]))
        if analysis["forecast_total_paise"] is not None
        else None,
    ])
    summary.append(["Confidence", analysis["confidence"]])
    summary.append(["Method", analysis["method"]])
    summary["B11"].alignment = Alignment(wrap_text=True, vertical="top")
    summary.row_dimensions[11].height = 48
    summary["A14"] = "Limitations"
    summary["A14"].font = Font(bold=True)
    summary.merge_cells("A15:B16")
    summary["A15"] = (
        "Run-rate is not an approved budget. Validate data completeness, seasonal costs, contracts, statutory "
        "duties, planned capital work, and reserves before presenting a final budget."
    )
    summary["A15"].alignment = Alignment(wrap_text=True, vertical="top")
    summary.row_dimensions[15].height = 48
    summary.column_dimensions["A"].width = 34
    summary.column_dimensions["B"].width = 100
    for row in (7, 8):
        summary.cell(row=row + 1, column=2).number_format = _INR_FMT

    categories = workbook.create_sheet("Category Analysis")
    categories.append([
        "Category",
        "Actual to Date (₹)",
        "Share of Actual",
        "Indicative FY Run-rate (₹)",
        "Active Months",
        "Confidence",
    ])
    _style_headers(categories, 1, 6)
    for item in analysis["categories"]:
        categories.append([
            item["category"],
            float(from_paise(item["actual_paise"])),
            item["share_percent"] / 100,
            float(from_paise(item["forecast_paise"]))
            if item["forecast_paise"] is not None
            else None,
            item["active_months"],
            item["confidence"],
        ])
        for column in (2, 4):
            categories.cell(row=categories.max_row, column=column).number_format = _INR_FMT
        categories.cell(row=categories.max_row, column=3).number_format = "0.00%"
    if analysis["categories"]:
        chart = BarChart()
        chart.type = "bar"
        chart.style = 10
        chart.title = "Indicative FY run-rate by category"
        chart.y_axis.title = "Category"
        chart.x_axis.title = "INR"
        chart.height = max(7, min(14, len(analysis["categories"]) * 0.45))
        chart.width = 16
        data = Reference(categories, min_col=4, min_row=1, max_row=categories.max_row)
        labels = Reference(categories, min_col=1, min_row=2, max_row=categories.max_row)
        chart.add_data(data, titles_from_data=True)
        chart.set_categories(labels)
        categories.add_chart(chart, "H2")

    monthly = workbook.create_sheet("Monthly Trend")
    monthly.append(["Month", "Expense Entries", "Actual Spend (₹)"])
    _style_headers(monthly, 1, 3)
    for item in analysis["monthly_totals"]:
        monthly.append([
            item["month_key"],
            item["entry_count"],
            float(from_paise(item["amount_paise"]))
            if item["amount_paise"] is not None
            else None,
        ])
        monthly.cell(row=monthly.max_row, column=3).number_format = _INR_FMT

    recommendations = workbook.create_sheet("Review Ideas")
    recommendations.append(["Review Area", "Register Evidence", "Suggested Review", "Quality Guardrail", "References"])
    _style_headers(recommendations, 1, 5)
    for item in analysis["recommendations"]:
        recommendations.append([
            item["title"],
            item["evidence"],
            item["action"],
            item["guardrail"],
            ", ".join(item["references"]),
        ])
    for column in ("B", "C", "D"):
        for cell in recommendations[column]:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    recommendations.column_dimensions["A"].width = 32
    recommendations.column_dimensions["B"].width = 42
    recommendations.column_dimensions["C"].width = 65
    recommendations.column_dimensions["D"].width = 65
    recommendations.column_dimensions["E"].width = 24

    references = workbook.create_sheet("Research References")
    references.append(["Source", "URL", "Relevance"])
    _style_headers(references, 1, 3)
    for item in analysis["references"].values():
        references.append([item["title"], item["url"], item["relevance"]])
    references.column_dimensions["A"].width = 48
    references.column_dimensions["B"].width = 88
    references.column_dimensions["C"].width = 100
    for worksheet in (summary, categories, monthly):
        if worksheet is not summary:
            _auto_widths(worksheet)

    summary.append([])
    summary.append([COPYRIGHT_LINE])
    store_formulas_as_text(workbook)
    workbook.save(out_path)
    return out_path


def export_agm_budget_markdown(analysis: dict[str, Any], out_path: Path) -> Path:
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    text = render_agm_budget_markdown(analysis).rstrip() + f"\n\n---\n{COPYRIGHT_LINE}\n"
    out_path.write_text(text, encoding="utf-8")
    return out_path
