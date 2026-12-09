"""'Renders without raising, produces a structurally valid PDF' coverage for
element categories the composition round-trip tests in test_pdf_compose.py
don't already exercise directly (table/workflow are covered there via the
Unicode round-trip tests)."""
import pymupdf as fitz
import pytest
from conftest import (
    _FakeHttpClient,
    _manifest,
    _requires_font,
    _valid_pdf_bytes,
    _valid_png_data_uri,
)

from pdfcompose.composer import compose_document
from pdfcompose.position import Position
from pdfcompose.schema import ElementIn


@pytest.mark.parametrize("checked", [True, False])
def test_checkbox_renders_without_raising(checked):
    element = ElementIn(
        type="checkbox", position=Position(x="10%", y="10%", width="20px", height="20px"), value=checked,
    )
    manifest = _manifest([element])
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    pdf_bytes, _, skipped = compose_document(manifest, client)

    assert skipped == []
    fitz.open(stream=pdf_bytes, filetype="pdf")


@pytest.mark.parametrize("angle", [0, 90])
def test_line_renders_without_raising(angle):
    element = ElementIn(
        type="line", position=Position(x="10%", y="10%", width="100px", height="5px"),
        angle=angle, fill_color="#ff0000",
    )
    manifest = _manifest([element])
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    pdf_bytes, _, skipped = compose_document(manifest, client)

    assert skipped == []
    fitz.open(stream=pdf_bytes, filetype="pdf")


@_requires_font
def test_attachment_with_download_url_renders_without_raising():
    element = ElementIn(
        type="attachment", position=Position(x="10%", y="10%", width="150px", height="20px"),
        value="report.pdf", label="report.pdf", download_url="https://s3.example/signed-url",
    )
    manifest = _manifest([element])
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    pdf_bytes, _, skipped = compose_document(manifest, client)

    assert skipped == []
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    links = list(doc[0].get_links())
    assert any(link.get("uri") == "https://s3.example/signed-url" for link in links)


@_requires_font
def test_attachment_without_download_url_renders_without_raising():
    # download_url=None means the referenced file doesn't exist, so no
    # link annotation should be created, but the element must still render.
    element = ElementIn(
        type="attachment", position=Position(x="10%", y="10%", width="150px", height="20px"),
        value="missing.pdf", label="missing.pdf", download_url=None,
    )
    manifest = _manifest([element])
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    pdf_bytes, _, skipped = compose_document(manifest, client)

    assert skipped == []
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    assert list(doc[0].get_links()) == []


def test_signature_image_renders_without_raising():
    element = ElementIn(
        type="signature", position=Position(x="10%", y="10%", width="100px", height="50px"),
        value=_valid_png_data_uri(),
    )
    manifest = _manifest([element])
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    pdf_bytes, _, skipped = compose_document(manifest, client)

    assert skipped == []
    fitz.open(stream=pdf_bytes, filetype="pdf")
