import io

import pymupdf as fitz
import pytest
from PIL import Image

from pdfcompose.errors import (
    PdfCorruptError,
    PdfPageSelectionError,
    PdfPasswordRequired,
    PdfWrongPassword,
)
from pdfcompose.merge import PdfMerger, merge_pdfs, parse_pages


def _pdf(label: str, pages: int = 1, size=(300, 200)) -> bytes:
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page(width=size[0], height=size[1])
        page.insert_text((10, 50), f"{label}{i + 1}", fontsize=20)
    data = doc.tobytes()
    doc.close()
    return data


def _image(fmt="PNG", size=(200, 100), color="red", mode="RGB") -> bytes:
    buf = io.BytesIO()
    Image.new(mode, size, color=color).save(buf, format=fmt)
    return buf.getvalue()


def _texts(pdf: bytes) -> list[str]:
    doc = fitz.open(stream=pdf, filetype="pdf")
    return [p.get_text().strip() for p in doc]


# ---------- page selection ----------

@pytest.mark.parametrize(
    "selection,expected",
    [
        (None, [0, 1, 2, 3, 4]),
        ("1", [0]),
        ("2-4", [1, 2, 3]),
        ("1-2,5", [0, 1, 4]),
        ("4-", [3, 4]),
        ("-2", [0, 1]),
        ("3,1,2", [2, 0, 1]),
        ("1,1", [0, 0]),
        (" 2 , 4 ", [1, 3]),
        ([5, 1], [4, 0]),
    ],
)
def test_parse_pages(selection, expected):
    assert parse_pages(selection, 5) == expected


@pytest.mark.parametrize(
    "selection", ["", "0", "6", "a", "3-2", "1,,2", "1-x", [], [0], [6], [True], "1;2", "-"]
)
def test_parse_pages_rejects_bad_selections(selection):
    with pytest.raises(PdfPageSelectionError):
        parse_pages(selection, 5)


def test_page_selection_error_is_a_value_error():
    assert issubclass(PdfPageSelectionError, ValueError)


# ---------- PDFs ----------

def test_merges_pdfs_in_order():
    merged = PdfMerger().add_pdf(_pdf("A", 2)).add_pdf(_pdf("B", 1)).build()

    assert _texts(merged) == ["A1", "A2", "B1"]


def test_page_selection_picks_and_orders_pages():
    merged = PdfMerger().add_pdf(_pdf("A", 4), pages="3,1").add_pdf(_pdf("B", 3), pages="2-").build()

    assert _texts(merged) == ["A3", "A1", "B2", "B3"]


def test_page_count_is_known_before_build():
    merger = PdfMerger().add_pdf(_pdf("A", 4), pages="1-2").add_image(_image())

    assert merger.page_count == 3


def test_page_sizes_are_preserved():
    merged = PdfMerger().add_pdf(_pdf("A", size=(300, 200))).add_pdf(_pdf("B", size=(100, 400))).build()

    doc = fitz.open(stream=merged, filetype="pdf")
    assert [(p.rect.width, p.rect.height) for p in doc] == [(300, 200), (100, 400)]


def test_hyperlinks_survive_the_merge():
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((10, 50), "link page")
    page.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(5, 30, 80, 60), "uri": "https://example.com"})

    merged = PdfMerger().add_pdf(doc.tobytes()).build()

    out = fitz.open(stream=merged, filetype="pdf")
    assert [link["uri"] for link in out[0].get_links()] == ["https://example.com"]


def test_encrypted_pdf_needs_its_password():
    doc = fitz.open()
    doc.new_page().insert_text((10, 50), "SECRET")
    locked = doc.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="owner")

    with pytest.raises(PdfPasswordRequired):
        PdfMerger().add_pdf(locked)
    with pytest.raises(PdfWrongPassword):
        PdfMerger().add_pdf(locked, password="bad")
    merged = PdfMerger().add_pdf(_pdf("A")).add_pdf(locked, password="pw").build()
    assert _texts(merged) == ["A1", "SECRET"]
    assert not fitz.open(stream=merged, filetype="pdf").is_encrypted


def test_corrupt_pdf_is_rejected_when_added():
    with pytest.raises(PdfCorruptError):
        PdfMerger().add_pdf(b"not a pdf")


def test_bad_page_selection_is_rejected_when_added():
    with pytest.raises(PdfPageSelectionError):
        PdfMerger().add_pdf(_pdf("A", 2), pages="3")


def test_build_with_nothing_added_fails():
    with pytest.raises(ValueError, match="nothing to merge"):
        PdfMerger().build()


def test_merge_pdfs_shortcut_and_paths(tmp_path):
    a = tmp_path / "a.pdf"
    a.write_bytes(_pdf("A"))

    merged = merge_pdfs(a, _pdf("B", 2))

    assert _texts(merged) == ["A1", "B1", "B2"]


# ---------- images ----------

def test_image_page_fits_the_image_at_96_dpi():
    merged = PdfMerger().add_image(_image(size=(192, 96))).build()

    page = fitz.open(stream=merged, filetype="pdf")[0]
    assert (round(page.rect.width), round(page.rect.height)) == (144, 72)  # 192px*72/96
    assert len(page.get_images()) == 1


def test_image_on_a4_is_centered_and_keeps_proportions():
    merged = PdfMerger().add_image(_image(size=(100, 100)), page_size="a4").build()

    page = fitz.open(stream=merged, filetype="pdf")[0]
    assert (round(page.rect.width), round(page.rect.height)) == (595, 842)
    rect = page.get_image_rects(page.get_images()[0][0])[0]
    assert round(rect.width) == round(rect.height)  # square stays square
    assert round(rect.width) == 595  # as wide as the page allows
    assert abs((rect.x0 + rect.x1) / 2 - page.rect.width / 2) < 1
    assert abs((rect.y0 + rect.y1) / 2 - page.rect.height / 2) < 1


def test_landscape_image_turns_a_fixed_page_to_landscape():
    wide = PdfMerger().add_image(_image(size=(300, 100)), page_size="letter").build()
    kept = PdfMerger().add_image(_image(size=(300, 100)), page_size="letter", auto_orient=False).build()

    wide_page = fitz.open(stream=wide, filetype="pdf")[0]
    kept_page = fitz.open(stream=kept, filetype="pdf")[0]
    assert (wide_page.rect.width, wide_page.rect.height) == (792, 612)
    assert (kept_page.rect.width, kept_page.rect.height) == (612, 792)


def test_custom_page_size_and_margin():
    merged = PdfMerger().add_image(_image(size=(100, 100)), page_size=(200, 300), margin_pt=20).build()

    page = fitz.open(stream=merged, filetype="pdf")[0]
    assert (page.rect.width, page.rect.height) == (200, 300)
    rect = page.get_image_rects(page.get_images()[0][0])[0]
    assert round(rect.x0) == 20 and round(rect.x1) == 180


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP", "GIF", "BMP", "TIFF"])
def test_common_image_formats_are_accepted(fmt):
    merged = PdfMerger().add_image(_image(fmt=fmt)).build()

    assert len(fitz.open(stream=merged, filetype="pdf")[0].get_images()) == 1


def test_transparent_png_is_accepted():
    merged = PdfMerger().add_image(_image(mode="RGBA", color=(255, 0, 0, 128))).build()

    assert fitz.open(stream=merged, filetype="pdf").page_count == 1


def test_exif_rotation_is_applied():
    img = Image.new("RGB", (200, 100), "blue")
    exif = Image.Exif()
    exif[274] = 6  # needs a 90-degree turn: shown as 100 wide x 200 tall
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)

    merged = PdfMerger().add_image(buf.getvalue()).build()

    page = fitz.open(stream=merged, filetype="pdf")[0]
    assert page.rect.height > page.rect.width


def test_unreadable_image_is_rejected():
    with pytest.raises(PdfCorruptError):
        PdfMerger().add_image(b"not an image")


def test_bad_page_size_and_margin_are_rejected():
    with pytest.raises(ValueError, match="unknown page_size"):
        PdfMerger().add_image(_image(), page_size="a9")
    with pytest.raises(ValueError, match="positive"):
        PdfMerger().add_image(_image(), page_size=(0, 100))
    with pytest.raises(ValueError, match="margin"):
        PdfMerger().add_image(_image(), margin_pt=-1)
    with pytest.raises(ValueError, match="no room"):
        PdfMerger().add_image(_image(), page_size=(100, 100), margin_pt=60).build()


# ---------- mixed ----------

def test_pdfs_and_images_merge_in_the_order_added():
    merged = (
        PdfMerger()
        .add_pdf(_pdf("A", 1))
        .add_image(_image(), page_size="a4")
        .add_pdf(_pdf("B", 1))
        .build()
    )

    doc = fitz.open(stream=merged, filetype="pdf")
    assert doc.page_count == 3
    assert "A1" in doc[0].get_text() and "B1" in doc[2].get_text()
    assert len(doc[1].get_images()) == 1 and not doc[1].get_text().strip()
