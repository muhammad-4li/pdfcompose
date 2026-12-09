import io

import pymupdf as fitz
import pytest
from PIL import Image

from pdfcompose.errors import (
    PdfCorruptError,
    PdfLimitError,
    PdfPageSelectionError,
    PdfPasswordRequired,
    PdfWrongPassword,
)
from pdfcompose.rasterize import PdfRasterizer, page_sizes, rasterize_page


def _pdf(pages=((300, 200),), rotation=0) -> bytes:
    doc = fitz.open()
    for width, height in pages:
        page = doc.new_page(width=width, height=height)
        page.draw_rect(fitz.Rect(0, 0, width / 2, height / 2), fill=(1, 0, 0))
        if rotation:
            page.set_rotation(rotation)
    data = doc.tobytes()
    doc.close()
    return data


def _decode(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data))


def test_render_png_at_72_dpi_matches_the_page_size_in_points():
    result = rasterize_page(_pdf(), 1, dpi=72)

    image = _decode(result.data)
    assert (result.width, result.height) == (300, 200) == image.size
    assert image.format == "PNG" and result.format == "png"
    assert result.media_type == "image/png"
    assert image.getpixel((10, 10))[:3] == (255, 0, 0)       # the red quarter
    assert image.getpixel((250, 150))[:3] == (255, 255, 255)  # white elsewhere


def test_default_dpi_is_150():
    result = rasterize_page(_pdf(), 1)

    assert (result.width, result.height) == (625, 417)  # 300pt * 150/72, 200pt * 150/72


def test_dpi_scales_the_output():
    assert rasterize_page(_pdf(), 1, dpi=144).width == 600


def test_width_px_sets_the_output_width():
    result = rasterize_page(_pdf(), 1, width_px=150)

    assert (result.width, result.height) == (150, 100)


def test_jpeg_output_and_quality():
    high = rasterize_page(_pdf(), 1, format="jpeg", quality=95)
    low = rasterize_page(_pdf(), 1, format="jpeg", quality=10)

    assert _decode(high.data).format == "JPEG" and high.media_type == "image/jpeg"
    assert len(low.data) < len(high.data)


def test_rotation_is_applied_like_a_viewer():
    result = rasterize_page(_pdf(rotation=90), 1, dpi=72)

    assert (result.width, result.height) == (200, 300)


def test_select_a_page_and_render_all():
    pdf = _pdf(pages=((100, 100), (200, 100), (300, 100)))

    with PdfRasterizer(pdf) as r:
        assert r.page_count == 3
        assert r.render(2, dpi=72).width == 200
        widths = [p.width for p in r.render_all(dpi=72)]

    assert widths == [100, 200, 300]


def test_page_sizes_do_not_render_and_report_rotation():
    pdf = _pdf(pages=((300, 200), (100, 400)))
    rotated = _pdf(rotation=90)

    sizes = page_sizes(pdf)

    assert [(s.width_pt, s.height_pt) for s in sizes] == [(300, 200), (100, 400)]
    assert sizes[0].width_px(96) == 400
    assert page_sizes(rotated)[0].rotation == 90
    assert (page_sizes(rotated)[0].width_pt, page_sizes(rotated)[0].height_pt) == (200, 300)


@pytest.mark.parametrize("page", [0, 2, -1, True, 1.5])
def test_bad_page_numbers_are_rejected(page):
    with pytest.raises(PdfPageSelectionError):
        rasterize_page(_pdf(), page)


def test_pixel_cap_stops_huge_renders():
    with PdfRasterizer(_pdf(), max_pixels=10_000) as r:
        with pytest.raises(PdfLimitError, match="limit"):
            r.render(1, dpi=150)
        assert r.render(1, dpi=20).width > 0  # under the cap still works


def test_pixel_cap_also_applies_to_width_px():
    with pytest.raises(PdfLimitError):
        rasterize_page(_pdf(), 1, width_px=1_000_000)


def test_invalid_options_are_rejected():
    with pytest.raises(ValueError, match="either dpi or width_px"):
        rasterize_page(_pdf(), 1, dpi=72, width_px=100)
    with pytest.raises(ValueError, match="format"):
        rasterize_page(_pdf(), 1, format="gif")
    with pytest.raises(ValueError, match="quality"):
        rasterize_page(_pdf(), 1, format="jpeg", quality=0)
    with pytest.raises(ValueError, match="dpi"):
        rasterize_page(_pdf(), 1, dpi=0)


def test_encrypted_pdf():
    doc = fitz.open()
    doc.new_page(width=100, height=100).draw_rect(fitz.Rect(0, 0, 50, 50), fill=(0, 0, 1))
    locked = doc.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="owner")

    with pytest.raises(PdfPasswordRequired):
        PdfRasterizer(locked)
    with pytest.raises(PdfWrongPassword):
        PdfRasterizer(locked, "bad")
    assert rasterize_page(locked, 1, password="pw", dpi=72).width == 100


def test_corrupt_input():
    with pytest.raises(PdfCorruptError):
        PdfRasterizer(b"nope")
