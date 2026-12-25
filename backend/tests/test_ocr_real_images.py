"""Real-image offline RapidOCR integration tests.

Renders realistic invoice and thermal-bill images with Pillow and runs them through
the real RapidOCR ONNX engine (no mocks) to catch regressions in image OCR,
preprocessing, and Indian-invoice field extraction.
"""

from __future__ import annotations

from pathlib import Path
import pytest

from rwa_audit.parsers.ocr import ocr_image, ocr_installed

pytestmark = pytest.mark.skipif(
    not ocr_installed(),
    reason="RapidOCR / onnxruntime not installed in this Python environment",
)


def _load_font(size: int):
    from PIL import ImageFont

    candidates = (
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "C:/Windows/Fonts/arial.ttf",
    )
    for path in candidates:
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def _render_receipt_image(
    out_path: Path,
    lines: list[str],
    *,
    bg: tuple[int, int, int] = (255, 255, 255),
    fg: tuple[int, int, int] = (20, 20, 20),
    rotate_deg: float = 0.0,
    blur_radius: float = 0.0,
) -> Path:
    from PIL import Image, ImageDraw, ImageFilter

    font = _load_font(28)
    width = 920
    line_h = 44
    height = 120 + len(lines) * line_h
    img = Image.new("RGB", (width, height), color=bg)
    draw = ImageDraw.Draw(img)

    y = 50
    for line in lines:
        draw.text((60, y), line, fill=fg, font=font)
        y += line_h

    if rotate_deg:
        img = img.rotate(rotate_deg, expand=True, fillcolor=bg)
    if blur_radius > 0:
        img = img.filter(ImageFilter.GaussianBlur(radius=blur_radius))

    img.save(out_path)
    return out_path


def test_real_rapidocr_extracts_gst_invoice_grand_total_over_subtotal(tmp_path: Path):
    img_path = _render_receipt_image(
        tmp_path / "surya_gst_invoice.png",
        [
            "SURYA POWER SOLUTIONS",
            "TAX INVOICE",
            "Invoice No: SPS-2026-041",
            "Date: 15/04/2026",
            "Description: DG Diesel 400 Litres",
            "Sub Total: 30,844.07",
            "CGST 9%: 2,775.97",
            "SGST 9%: 2,775.96",
            "Grand Total: Rs. 36,396.00",
        ],
    )

    result = ocr_image(img_path)
    assert result is not None
    assert result.amount_paise == 3_639_600
    assert result.txn_date == "2026-04-15"
    assert "SURYA" in result.vendor.upper()
    assert "SPS" in result.invoice_no.upper()


def test_real_rapidocr_handles_slightly_skewed_low_contrast_thermal_bill(tmp_path: Path):
    img_path = _render_receipt_image(
        tmp_path / "om_shakthi_thermal.jpg",
        [
            "OM SHAKTHI WATER TANKERS",
            "Bill No: OST-882",
            "Date: 18-01-2027",
            "Item: 3 Water Tanker Loads",
            "Total Payable: Rs. 4,500.00",
        ],
        bg=(242, 239, 232),
        fg=(55, 55, 55),
        rotate_deg=2.5,
        blur_radius=0.6,
    )

    result = ocr_image(img_path)
    assert result is not None
    assert result.amount_paise == 450_000
    assert result.txn_date == "2027-01-18"
