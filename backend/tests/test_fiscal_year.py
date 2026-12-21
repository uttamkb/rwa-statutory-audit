import pytest

from rwa_audit.fiscal_year import FiscalYear


@pytest.mark.parametrize("label", ["FY 2026-27", "2026-27", "FY 2026-2027", "2026/27"])
def test_fiscal_year_accepts_supported_labels(label: str):
    fy = FiscalYear.from_label(label)

    assert fy.start_date.isoformat() == "2026-04-01"
    assert fy.end_date.isoformat() == "2027-03-31"


def test_fiscal_year_date_and_month_boundaries_are_inclusive():
    fy = FiscalYear.from_label("FY 2026-27")

    assert not fy.contains_date("2026-03-31")
    assert fy.contains_date("2026-04-01")
    assert fy.contains_date("2027-03-31")
    assert not fy.contains_date("2027-04-01")
    assert not fy.contains_month("2026-03")
    assert fy.contains_month("2026-04")
    assert fy.contains_month("2027-03")
    assert not fy.contains_month("2027-04")
    assert not fy.contains_month("2027-13")


@pytest.mark.parametrize("label", ["", "FY 2026", "FY 2026-28", "FY 2026-2028"])
def test_fiscal_year_rejects_invalid_labels(label: str):
    with pytest.raises(ValueError, match="financial year"):
        FiscalYear.from_label(label)
