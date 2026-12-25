"""Keep imported and typed text from executing as formulas in exported workbooks."""

from __future__ import annotations

import openpyxl


def store_formulas_as_text(workbook: openpyxl.Workbook) -> None:
    """openpyxl treats any string starting with '=' as a formula; no exporter writes real ones."""
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                if cell.data_type == "f":
                    cell.data_type = "s"
