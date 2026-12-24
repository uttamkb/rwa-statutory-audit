"""Generate a synthetic password-protected card statement for tests."""

from pathlib import Path
import sys

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

TEST_PDF_PASSWORD = "fixture-only-password"


def create_protected_statement(path: Path) -> None:
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({
            NameObject("/F1"): DictionaryObject({
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            })
        })
    })
    content = DecodedStreamObject()
    content.set_data(
        b"BT /F1 14 Tf 50 720 Td (Corporate credit card statement) Tj "
        b"0 -22 Td (06/04/2026 SAMPLE MERCHANT 123.00 DR) Tj ET"
    )
    page[NameObject("/Contents")] = writer._add_object(content)
    writer.encrypt(TEST_PDF_PASSWORD, algorithm="AES-128")
    with path.open("wb") as stream:
        writer.write(stream)


if __name__ == "__main__":
    create_protected_statement(Path(sys.argv[1]))
