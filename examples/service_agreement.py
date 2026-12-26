"""Builds a small agreement from a blank page, signs it and renders page 1.

    pip install "pdfcompose[sign] @ git+https://github.com/muhammad-4li/pdfcompose@v0.1.0"
    python examples/service_agreement.py [output folder]

Writes agreement.pdf (unsigned), agreement-signed.pdf and agreement.png. The
people, prices and certificate are made up; the certificate is self-signed, so
PDF viewers will say the signer is not verified.
"""
import io
import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw

from pdfcompose import PdfComposer, PdfRasterizer, Position, SigningConfig, TableConfig

INK = "#1f2937"
MUTED = "#6b7280"
ACCENT = "#1d4ed8"


def blank_page() -> bytes:
    """A white image. In a real program, start from your own PDF with add_pdf()."""
    buffer = io.BytesIO()
    page = Image.new("RGB", (794, 620), "white")
    ImageDraw.Draw(page).rectangle((0, 0, 793, 619), outline="#d1d5db")
    page.save(buffer, format="PNG")
    return buffer.getvalue()


def scribble(seed: float) -> bytes:
    """A stand-in for a signature drawn by a person in your app."""
    image = Image.new("RGBA", (600, 200), (0, 0, 0, 0))
    points = [
        (
            60 + t * 3.0 + 34 * math.sin(t / 4.2 + seed),
            105 + (62 - t * 0.33) * math.cos(t / 4.2 + seed * 1.7) - t * 0.12,
        )
        for t in range(150)
    ]
    ImageDraw.Draw(image).line(points, fill=(29, 78, 216, 255), width=7, joint="curve")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def build() -> PdfComposer:
    px = Position.px
    doc = PdfComposer().add_image(blank_page()).title("Service agreement")

    doc.text(1, "Service agreement", px(56, 40, 460, 40), font_family="tinos", font_size=30, font_color=INK, bold=True)
    doc.place(1, "badge", px(656, 46, 82, 28), value=True, label="APPROVED", fill_color="#15803d", font_size=12)
    doc.place(1, "line", px(56, 90, 682, 2), fill_color=ACCENT)
    doc.place(
        1, "note", px(56, 108, 682, 48), font_size=14, font_color=INK,
        value="Example Studio will deliver the work listed below to Sample Ltd. "
              "Payment is due 30 days after delivery.",
    )
    doc.place(1, "table", px(56, 158, 682, 140), table=TableConfig(
        has_header=True,
        row_height_px=35,
        col_headers=["Item", "Quantity", "Price"],
        col_widths_px=[402, 130, 150],
        cell_data=[["Website design", "1", "2,400.00"], ["Content pages", "12", "1,800.00"], ["Total", "", "4,200.00"]],
    ))

    doc.checkbox(1, True, px(56, 326, 18, 18), color=ACCENT)
    doc.text(1, "I have read and accept the terms", px(84, 322, 420, 26), font_size=14, font_color=INK)
    doc.checkbox(1, False, px(56, 358, 18, 18), color=ACCENT)
    doc.text(1, "Send me product news", px(84, 354, 420, 26), font_size=14, font_color=INK)

    for x, name, seed in ((56, "Ada Example, Example Studio", 0.4), (418, "Sam Sample, Sample Ltd", 2.1)):
        doc.signature(1, scribble(seed), px(x, 410, 240, 80))
        doc.place(1, "line", px(x, 500, 320, 1), fill_color=MUTED)
        doc.text(1, name, px(x, 506, 320, 24), font_size=13, font_color=INK)
        doc.text(1, "2026-01-15", px(x, 530, 320, 22), font_family="cousine", font_size=12, font_color=MUTED)
    return doc


def main(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    composer = build()
    unsigned = composer.compose()
    if unsigned.skipped:
        raise SystemExit(f"could not draw: {unsigned.skipped}")
    (folder / "agreement.pdf").write_bytes(unsigned.data)
    (folder / "agreement-signed.pdf").write_bytes(composer.build_signed(SigningConfig.self_signed()))
    with PdfRasterizer(unsigned.data) as pages:
        (folder / "agreement.png").write_bytes(pages.render(1, width_px=1588).data)
    print(f"wrote agreement.pdf, agreement-signed.pdf and agreement.png to {folder}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("."))
