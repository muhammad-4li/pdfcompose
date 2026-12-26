import io

import pymupdf as fitz
import pytest
from PIL import Image
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign.validation import validate_pdf_signature

import pdfcompose
from pdfcompose import PdfComposer, SigningConfig
from pdfcompose.errors import ComposeError, PdfPageSelectionError, PdfPasswordRequired
from pdfcompose.position import Position


def _pdf(label: str, pages: int = 1, rotation: int = 0) -> bytes:
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page(width=300, height=200)
        page.insert_text((10, 30), f"{label}{i + 1}", fontsize=14)
        if rotation:
            page.set_rotation(rotation)
    return doc.tobytes()


def _png(size=(40, 20), color=(255, 0, 0)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def _open(data: bytes) -> fitz.Document:
    return fitz.open(stream=data, filetype="pdf")


def _text(page: fitz.Page) -> str:
    # Composed text uses non-breaking spaces so wrapping stays deterministic.
    return page.get_text().replace("\xa0", " ")


def test_text_is_drawn_on_the_chosen_page():
    pdf = (
        PdfComposer()
        .add_pdf(_pdf("A", 2))
        .text(2, "Approved by Łukasz", position=Position(x="10%", y="50%", width="250px", height="30px"), font_size=14)
        .build()
    )

    doc = _open(pdf)
    assert doc.page_count == 2
    assert "Approved" not in _text(doc[0])
    assert "Approved by Łukasz" in _text(doc[1])
    assert "A2" in doc[1].get_text()  # base page content is still there


def test_text_style_font_and_color_options():
    pdf = (
        PdfComposer()
        .add_pdf(_pdf("A"))
        .text(1, "Styled", position=Position(x="5%", y="50%", width="200px", height="30px"),
              font_family="tinos", bold=True, italic=True, underline=True, font_color="#ff0000")
        .build()
    )

    words = _open(pdf)[0].get_text("dict")["blocks"]
    fonts_used = {s["font"] for b in words if "lines" in b for link in b["lines"] for s in link["spans"]}
    assert any("Tinos" in f and "Bold" in f for f in fonts_used)


def test_unknown_font_is_rejected():
    composer = PdfComposer().add_pdf(_pdf("A"))

    with pytest.raises(ValueError, match="unknown font_family"):
        composer.text(1, "x", position=Position(x="0%", y="0%", width="50px", height="20px"), font_family="comic")


def test_image_is_placed_from_bytes_path_and_data_uri(tmp_path):
    path = tmp_path / "sig.png"
    path.write_bytes(_png())
    data_uri = "data:image/png;base64,"
    import base64
    data_uri += base64.b64encode(_png()).decode()

    pdf = (
        PdfComposer()
        .add_pdf(_pdf("A"))
        .image(1, _png(), position=Position(x="5%", y="60%", width="80px", height="40px"))
        .image(1, path, position=Position(x="40%", y="60%", width="80px", height="40px"))
        .image(1, data_uri, position=Position(x="70%", y="60%", width="80px", height="40px"))
        .build()
    )

    assert len(_open(pdf)[0].get_images()) >= 1  # identical images are stored once
    assert len(_open(pdf)[0].get_image_info()) == 3  # but each placement is drawn


def test_pdfs_and_images_merge_then_get_elements():
    pdf = (
        PdfComposer()
        .add_pdf(_pdf("A", 2), pages="2")
        .add_image(_png((200, 100)), page_size="a4")
        .text(2, "On the scan", position=Position(x="10%", y="10%", width="200px", height="30px"))
        .build()
    )

    doc = _open(pdf)
    assert doc.page_count == 2
    assert "A2" in doc[0].get_text()
    assert "On the scan" in _text(doc[1])
    # a landscape image turns the A4 page to landscape
    assert (round(doc[1].rect.width), round(doc[1].rect.height)) == (842, 595)


def test_rotated_source_pages_are_normalized_so_elements_land_where_expected():
    pdf = (
        PdfComposer()
        .add_pdf(_pdf("A", rotation=90))
        .text(1, "TOPLEFT", position=Position(x="0%", y="0%", width="100px", height="24px"), font_size=12)
        .build()
    )

    page = _open(pdf)[0]
    assert page.rotation == 0 and (page.rect.width, page.rect.height) == (200, 300)
    hit = page.search_for("TOPLEFT")[0]
    assert hit.x0 < 20 and hit.y0 < 20  # top-left corner of the displayed page


def test_encrypted_pdf_needs_a_password_and_is_unlocked_with_it():
    locked = fitz.open()
    locked.new_page().insert_text((10, 50), "LOCKED CONTENT")
    data = locked.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="o")

    with pytest.raises(PdfPasswordRequired):
        PdfComposer().add_pdf(data)
    pdf = PdfComposer().add_pdf(data, password="pw").build()
    assert "LOCKED CONTENT" in _open(pdf)[0].get_text()
    assert not _open(pdf).is_encrypted


def test_title_is_set_as_document_metadata():
    pdf = PdfComposer().add_pdf(_pdf("A")).title("Signed contract").build()

    assert _open(pdf).metadata["title"] == "Signed contract"


def test_unsigned_output_has_no_signature_and_signed_output_does():
    box = Position(x="5%", y="5%", width="100px", height="24px")
    composer = PdfComposer().add_pdf(_pdf("A")).text(1, "Hi", position=box)

    unsigned = composer.build()
    signed = composer.build_signed(SigningConfig.self_signed("Builder Test"))

    assert PdfFileReader(io.BytesIO(unsigned), strict=False).embedded_signatures == []
    sigs = PdfFileReader(io.BytesIO(signed), strict=False).embedded_signatures
    assert len(sigs) == 1
    status = validate_pdf_signature(sigs[0])
    assert status.intact is True
    assert "Hi" in _open(signed)[0].get_text()


def test_compose_reports_hash_and_skipped_elements():
    composer = (
        PdfComposer()
        .add_pdf(_pdf("A"))
        .image(1, b"not an image", position=Position(x="0%", y="0%", width="50px", height="50px"))
        .text(1, "still drawn", position=Position(x="5%", y="70%", width="150px", height="24px"))
    )

    result = composer.compose()

    assert result.skipped == ["image"]
    assert len(result.sha256) == 64
    assert "still drawn" in _text(_open(result.data)[0])


def test_unrenderable_text_fails_the_build():
    composer = PdfComposer().add_pdf(_pdf("A")).text(
        1, "李明", position=Position(x="0%", y="0%", width="100px", height="24px")
    )

    with pytest.raises(ComposeError):
        composer.build()


@pytest.mark.parametrize("page", [0, 2, -1, True, "1"])
def test_elements_need_an_existing_page(page):
    composer = PdfComposer().add_pdf(_pdf("A"))

    with pytest.raises(PdfPageSelectionError):
        composer.text(page, "x", position=Position(x="0%", y="0%", width="50px", height="20px"))


def test_elements_cannot_target_a_page_before_it_is_added():
    with pytest.raises(PdfPageSelectionError):
        PdfComposer().text(1, "x", position=Position(x="0%", y="0%", width="50px", height="20px"))


def test_build_without_pages_fails():
    with pytest.raises(ValueError, match="nothing to merge"):
        PdfComposer().build()


def test_can_build_twice_with_the_same_result_shape():
    box = Position(x="5%", y="5%", width="100px", height="24px")
    composer = PdfComposer().add_pdf(_pdf("A")).text(1, "once", position=box)

    first, second = composer.build(), composer.build()

    assert _open(first)[0].get_text() == _open(second)[0].get_text()


def test_public_api_is_importable_from_the_package_root():
    for name in pdfcompose.__all__:
        assert hasattr(pdfcompose, name), name


def test_elements_can_be_placed_on_a_blank_page():
    blank = fitz.open()
    blank.new_page(width=300, height=200)
    data = PdfComposer().add_pdf(blank.tobytes()).text(1, "Hello", Position.pt(20, 20, 200, 30)).build()
    assert "Hello" in fitz.open(stream=data, filetype="pdf")[0].get_text()
