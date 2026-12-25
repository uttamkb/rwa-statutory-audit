"""Pure-Python multi-page vector PDF generator for real pdfplumber table tests.

Draws genuine PDF vector table grids (horizontal & vertical rules) and positioned
Helvetica text so ``pdfplumber.open()`` parses real binary PDFs without mocks or
extra third-party PDF writer dependencies.
"""

from __future__ import annotations

from pathlib import Path
from typing import Sequence


def _pdf_escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace("(", "\\(")
        .replace(")", "\\)")
        .encode("latin-1", "replace")
        .decode("latin-1")
    )


def _render_page_stream(
    header_lines: Sequence[str],
    columns: Sequence[tuple[str, float]],
    rows: Sequence[Sequence[str]],
    *,
    page_width: float = 842.0,
    page_height: float = 595.0,
) -> bytes:
    """Build a landscape A4 PDF content stream with header text and a bordered table."""
    ops: list[str] = []
    left_x = 30.0
    y = page_height - 36.0

    # Header metadata lines
    ops.append("BT")
    ops.append("/F1 9 Tf")
    for line in header_lines:
        ops.append(f"1 0 0 1 {left_x:.1f} {y:.1f} Tm ({_pdf_escape(line)}) Tj")
        y -= 13.0
    ops.append("ET")

    y -= 8.0
    col_xs = [left_x]
    for _, width in columns:
        col_xs.append(col_xs[-1] + width)
    right_x = col_xs[-1]

    all_rows: list[list[str]] = [[title for title, _ in columns]] + [list(r) for r in rows]
    row_tops: list[float] = [y]
    row_bottoms: list[float] = []
    cur_y = y

    # Compute row heights (support multi-line cells via '\n')
    for row in all_rows:
        max_lines = max(1, *(len(str(cell).split("\n")) for cell in row))
        row_h = 10.0 + max_lines * 11.0
        cur_y -= row_h
        row_bottoms.append(cur_y)
        row_tops.append(cur_y)
    row_tops.pop()  # align length with all_rows
    table_top = y
    table_bottom = cur_y

    # Draw table grid lines so pdfplumber's default line-based table detector extracts every cell
    ops.append("0.5 w")
    # Horizontal lines
    ops.append(f"{left_x:.1f} {table_top:.1f} m {right_x:.1f} {table_top:.1f} l S")
    for rb in row_bottoms:
        ops.append(f"{left_x:.1f} {rb:.1f} m {right_x:.1f} {rb:.1f} l S")
    # Vertical lines
    for cx in col_xs:
        ops.append(f"{cx:.1f} {table_top:.1f} m {cx:.1f} {table_bottom:.1f} l S")

    # Draw cell text
    ops.append("BT")
    ops.append("/F1 8 Tf")
    for row_idx, row in enumerate(all_rows):
        top = row_tops[row_idx]
        for col_idx, cell in enumerate(row):
            cx = col_xs[col_idx] + 4.0
            for line_idx, line in enumerate(str(cell).split("\n")):
                ty = top - 12.0 - line_idx * 10.5
                ops.append(f"1 0 0 1 {cx:.1f} {ty:.1f} Tm ({_pdf_escape(line)}) Tj")
    ops.append("ET")

    return ("\n".join(ops) + "\n").encode("latin-1")


def write_multipage_table_pdf(
    out_path: Path,
    pages: Sequence[tuple[Sequence[str], Sequence[tuple[str, float]], Sequence[Sequence[str]]]],
    *,
    page_width: float = 842.0,
    page_height: float = 595.0,
) -> Path:
    """Write a standards-compliant multi-page PDF to ``out_path``."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Object layout:
    # 1 = Catalog, 2 = Pages, 3 = Font (/F1 Helvetica)
    # For each page i: (4 + 2*i) = Page dict, (5 + 2*i) = Content stream
    objects: list[bytes] = []
    page_obj_nums = [4 + 2 * i for i in range(len(pages))]
    kids = " ".join(f"{n} 0 R" for n in page_obj_nums)

    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode("ascii"))
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    for i, (hdr, cols, rows) in enumerate(pages):
        stream = _render_page_stream(hdr, cols, rows, page_width=page_width, page_height=page_height)
        content_num = 5 + 2 * i
        page_dict = (
            f"<< /Type /Page /Parent 2 0 R "
            f"/MediaBox [0 0 {page_width:.0f} {page_height:.0f}] "
            f"/Resources << /Font << /F1 3 0 R >> >> "
            f"/Contents {content_num} 0 R >>"
        ).encode("ascii")
        stream_obj = (
            f"<< /Length {len(stream)} >>\nstream\n".encode("ascii")
            + stream
            + b"endstream"
        )
        objects.append(page_dict)
        objects.append(stream_obj)

    buf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = [0]
    for obj_num, body in enumerate(objects, start=1):
        offsets.append(len(buf))
        buf.extend(f"{obj_num} 0 obj\n".encode("ascii"))
        buf.extend(body)
        buf.extend(b"\nendobj\n")

    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )

    out_path.write_bytes(bytes(buf))
    return out_path
