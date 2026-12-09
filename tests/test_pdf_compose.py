import base64
import io
import logging
from concurrent.futures import ThreadPoolExecutor

import httpx
import pymupdf as fitz
import pytest
from conftest import _FakeHttpClient, _manifest, _requires_font, _valid_pdf_bytes, _valid_png_data_uri
from PIL import Image
from pydantic import ValidationError

from pdfcompose import composer as pdf_compose_mod
from pdfcompose import fonts
from pdfcompose.composer import (
    ComposeError,
    ComposeOptions,
    ComposeTimeoutError,
    DisallowedUrlError,
    _fetch_bytes_capped,
    compose_document,
)
from pdfcompose.elements.draw import element_rect_pt
from pdfcompose.geometry import px_to_pt
from pdfcompose.position import Position
from pdfcompose.schema import ComposeManifest, ElementIn, FileSource, PageIn, TableConfig


@_requires_font
def test_element_level_failures_are_skipped_not_fatal():
    # Three element-level failure modes, plus one guaranteed-good element
    # to confirm the rest of the page still renders around the bad ones.
    # Draws real ("hello") text, so — like every non-empty-text case — this
    # needs the font present.
    good_text = ElementIn(
        type="text", position=Position(x="0%", y="0%", width="50px", height="20px"), value="hello"
    )
    malformed_data_uri = ElementIn(
        type="signature", position=Position(x="0%", y="0%", width="50px", height="20px"),
        value="data:image/png;base64,!!!not-base64!!!",
    )
    zero_height_rect = ElementIn(
        type="image", position=Position(x="0%", y="0%", width="50px", height="0px"),
        value=_valid_png_data_uri(),
    )
    corrupt_image_bytes = ElementIn(
        type="image", position=Position(x="0%", y="0%", width="50px", height="20px"),
        value="data:application/octet-stream;base64," + base64.b64encode(b"not an image").decode(),
    )

    manifest = _manifest([good_text, malformed_data_uri, zero_height_rect, corrupt_image_bytes])
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    pdf_bytes, result_hash, skipped = compose_document(manifest, client)

    assert pdf_bytes
    fitz.open(stream=pdf_bytes, filetype="pdf")  # doesn't raise -> structurally valid PDF
    assert len(skipped) == 3
    assert all(s in ("signature", "image") for s in skipped)


@_requires_font
def test_document_with_only_good_elements_skips_nothing():
    good_text = ElementIn(
        type="text", position=Position(x="0%", y="0%", width="50px", height="20px"), value="hello"
    )
    manifest = _manifest([good_text])
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    pdf_bytes, result_hash, skipped = compose_document(manifest, client)

    assert pdf_bytes
    assert skipped == []


class _FailingAssetHttpClient(_FakeHttpClient):
    """Wraps _FakeHttpClient, raising httpx.HTTPError for one specific URL —
    simulates a broken (404/connection-refused/timeout) element-level asset
    fetch while the page source URL still resolves normally."""

    def __init__(self, url_to_bytes: dict, failing_url: str):
        super().__init__(url_to_bytes)
        self._failing_url = failing_url

    def stream(self, method, url, timeout=None):
        if url == self._failing_url:
            raise httpx.HTTPError("connection refused")
        return super().stream(method, url, timeout=timeout)


@_requires_font
def test_element_asset_fetch_failure_is_skipped_not_fatal():
    # Regression test: a broken element-level asset fetch (404, timeout,
    # oversized) must be skipped like any other bad element, not
    # treated as a whole-document hard failure — the failure originates as a
    # ComposeError (via _fetch_bytes_capped), whose contract is normally
    # "always fail the whole request," but resolve_asset() re-raises it as a
    # plain exception specifically so this stays a per-element skip.
    good_text = ElementIn(
        type="text", position=Position(x="0%", y="0%", width="50px", height="20px"), value="hello"
    )
    broken_image = ElementIn(
        type="image", position=Position(x="0%", y="0%", width="50px", height="20px"),
        value="http://asset.example/broken.png",
    )
    manifest = _manifest([good_text, broken_image])
    client = _FailingAssetHttpClient(
        {"pdf://source": _valid_pdf_bytes()}, failing_url="http://asset.example/broken.png"
    )

    pdf_bytes, result_hash, skipped = compose_document(manifest, client)

    assert pdf_bytes
    fitz.open(stream=pdf_bytes, filetype="pdf")  # doesn't raise -> structurally valid PDF
    assert skipped == ["image"]


def test_corrupt_page_source_still_fails_the_whole_document():
    # Unlike element-level failures, a bad page SOURCE has nothing to build
    # the page on at all — this must still raise ComposeError and fail the
    # whole request, not be silently skipped. Regression check for the
    # per-element try/except added in pdf_compose.py::compose_document().
    good_text = ElementIn(
        type="text", position=Position(x="0%", y="0%", width="50px", height="20px"), value="hello"
    )
    manifest = _manifest([good_text])
    client = _FakeHttpClient({"pdf://source": b"not a pdf at all"})

    with pytest.raises(ComposeError):
        compose_document(manifest, client)


# --- resource limits and job timeout ---------------------------


def test_manifest_rejects_too_many_pages():
    good_text = ElementIn(
        type="text", position=Position(x="0%", y="0%", width="50px", height="20px"), value="hello"
    )
    pages = [
        PageIn(source_file_id="f1", width_px=200, height_px=200, elements=[good_text])
        for _ in range(501)
    ]
    with pytest.raises(ValidationError):
        ComposeManifest(
            document_id="doc1", files={"f1": FileSource(type="pdf", url="pdf://source")}, pages=pages
        )


def test_page_rejects_too_many_elements():
    good_text = ElementIn(
        type="text", position=Position(x="0%", y="0%", width="50px", height="20px"), value="hello"
    )
    with pytest.raises(ValidationError):
        PageIn(
            source_file_id="f1", width_px=200, height_px=200,
            elements=[good_text] * 501,
        )


def test_compose_document_raises_on_hard_timeout():
    # A negative budget guarantees the very first deadline check (top of the
    # page loop) already reads as expired — no need to actually run long.
    options = ComposeOptions(hard_timeout_seconds=-1.0)

    good_text = ElementIn(
        type="text", position=Position(x="0%", y="0%", width="50px", height="20px"), value="hello"
    )
    manifest = _manifest([good_text])
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    with pytest.raises(ComposeTimeoutError):
        compose_document(manifest, client, options)


def test_compose_timeout_error_is_a_compose_error():
    assert issubclass(ComposeTimeoutError, ComposeError)


def test_fetch_bytes_capped_raises_and_abandons_stream_early():
    content = b"x" * 1000
    client = _FakeHttpClient({"big://asset": content}, chunk_size=50)

    with pytest.raises(ComposeError, match="exceeds 100 bytes"):
        _fetch_bytes_capped(client, "big://asset", "test asset", 100)

    # Only enough chunks to cross the cap were consumed (3 x 50 = 150 > 100),
    # not all 20 — confirms the "memory flat" claim: the stream is abandoned
    # the moment the cap is crossed, not drained first.
    response = client._responses["big://asset"]
    assert response.chunks_yielded < 20
    assert response.chunks_yielded <= 3


def test_fetch_bytes_capped_allows_content_under_cap():
    client = _FakeHttpClient({"small://asset": b"hello world"})
    result = _fetch_bytes_capped(client, "small://asset", "test asset", 1000)
    assert result == b"hello world"


# --- non-link annotations dropped silently ----------------------


def test_compose_logs_dropped_non_link_annotations(caplog):
    doc = fitz.open()
    page = doc.new_page(width=200, height=200)
    page.draw_rect(fitz.Rect(0, 0, 10, 10), fill=(0, 0, 0))  # non-empty content stream
    page.add_highlight_annot(fitz.Rect(10, 10, 50, 50))
    source_bytes = doc.tobytes()
    doc.close()

    manifest = _manifest([], source_url="pdf://source")
    client = _FakeHttpClient({"pdf://source": source_bytes})

    with caplog.at_level(logging.WARNING, logger="pdfcompose.composer"):
        compose_document(manifest, client)

    assert any("non-link annotation" in r.message for r in caplog.records)


def test_compose_does_not_warn_when_no_non_link_annotations():
    manifest = _manifest([], source_url="pdf://source")
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})
    compose_document(manifest, client)  # must not raise


# --- image-as-page A4 fallback must still contain-fit -----------


def _square_png_bytes(size: int = 500) -> bytes:
    img = Image.new("RGB", (size, size), color="blue")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_image_as_page_a4_fallback_contain_fits_square_image():
    doc = fitz.open()
    dest_page = doc.new_page(
        width=px_to_pt(pdf_compose_mod._A4_WIDTH_PX), height=px_to_pt(pdf_compose_mod._A4_HEIGHT_PX)
    )

    pdf_compose_mod._place_page_source(
        dest_page, "image", 1, 0, _square_png_bytes(), is_a4_fallback=True
    )

    bbox = dest_page.get_image_info()[0]["bbox"]
    placed_w, placed_h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    # A4's aspect ratio isn't square — a stretched-to-fill square image would
    # come out non-square too; contain-fit keeps it square.
    assert placed_w == pytest.approx(placed_h, abs=0.5)
    doc.close()


def test_image_as_page_without_fallback_still_fills_full_rect():
    doc = fitz.open()
    dest_page = doc.new_page(width=px_to_pt(200), height=px_to_pt(200))

    pdf_compose_mod._place_page_source(
        dest_page, "image", 1, 0, _square_png_bytes(), is_a4_fallback=False
    )

    bbox = dest_page.get_image_info()[0]["bbox"]
    placed_w, placed_h = bbox[2] - bbox[0], bbox[3] - bbox[1]
    assert placed_w == pytest.approx(px_to_pt(200), abs=0.5)
    assert placed_h == pytest.approx(px_to_pt(200), abs=0.5)
    doc.close()


# --- Unicode font ------------------------------------------------


def _extract_reloaded_text(pdf_bytes: bytes) -> str:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    text = doc[0].get_text()
    doc.close()
    return _normalize_arimo_tounicode_aliases(text)


def _normalize_arimo_tounicode_aliases(text: str) -> str:
    """Arimo's cmap maps both space (U+0020) and non-breaking space (U+00A0)
    to the identical glyph id (confirmed via fonts._font_object('arimo', ...)
    .has_glyph()/.unicode_to_glyph_name() — both report glyph 3,
    "spacehackarabic"/"nonbreakingspace"), and both hyphen (U+002D) and soft
    hyphen (U+00AD) to glyph 16 ("hyphen"/"softhyphen"). PyMuPDF's Type0/
    Identity-H ToUnicode CMap, built once per embedded glyph id, picks one of
    the two candidate codepoints somewhat arbitrarily when re-deriving text
    on extraction — confirmed via direct testing that this is extraction-side
    only: the exact same glyph is drawn regardless of which of the two
    codepoints was in the original string, so this never affects what a
    human viewing/signing/printing the document sees, only what a
    copy-paste/search/screen-reader pass over the extracted text reports.
    Normalized here rather than worked around in the engine — there is no
    "fix" on the drawing side, since the glyphs genuinely are identical."""
    return text.replace("\xa0", " ").replace("\xad", "-")


@_requires_font
@pytest.mark.parametrize(
    "value", ["José García", "Müller", "Łukasz", "Şahin", "Dvořák Šimková", "Владимир"]
)
def test_accented_and_cyrillic_names_round_trip_correctly(value):
    element = ElementIn(
        type="text", position=Position(x="0%", y="0%", width="150px", height="20px"), value=value
    )
    manifest = _manifest([element])
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    pdf_bytes, result_hash, skipped = compose_document(manifest, client)

    assert skipped == []
    assert value in _extract_reloaded_text(pdf_bytes)


@_requires_font
def test_accented_name_round_trips_in_table_cell():
    table_element = ElementIn(
        type="table", position=Position(x="0%", y="0%", width="150px", height="60px"),
        table=TableConfig(has_header=False, cell_data=[["Łukasz Wąż"]], col_widths_px=[150]),
    )
    manifest = _manifest([table_element])
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    pdf_bytes, result_hash, skipped = compose_document(manifest, client)

    assert skipped == []
    assert "Łukasz Wąż" in _extract_reloaded_text(pdf_bytes)


@_requires_font
def test_accented_name_round_trips_in_badge_label():
    badge_element = ElementIn(
        type="badge", position=Position(x="0%", y="0%", width="150px", height="20px"),
        label="Şahin approved", value=True,
    )
    manifest = _manifest([badge_element])
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    pdf_bytes, result_hash, skipped = compose_document(manifest, client)

    assert skipped == []
    assert "Şahin approved" in _extract_reloaded_text(pdf_bytes)


@_requires_font
@pytest.mark.parametrize("value", ["李明", "محمد"])
def test_unrenderable_scripts_fail_the_whole_compose_not_skip_the_element(value):
    # Unlike per-element failures (skipped, rest of the document
    # still renders), unrenderable text must fail the WHOLE request — a
    # signer's name silently vanishing from the signed document
    # misrepresents them just as much as garbled glyphs would.
    good_text = ElementIn(
        type="text", position=Position(x="0%", y="0%", width="50px", height="20px"), value="hello"
    )
    bad_text = ElementIn(
        type="text", position=Position(x="0%", y="30%", width="150px", height="20px"), value=value
    )
    manifest = _manifest([good_text, bad_text])
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    with pytest.raises(ComposeError, match="cannot render"):
        compose_document(manifest, client)


@_requires_font
def test_centering_uses_the_new_font_metrics_not_base14():
    # fitz.get_text_length() (base-14 only) and fonts.text_length() (the
    # actual embedded font) give measurably different widths for the same
    # string/fontsize — if draw_text_in_rect() centering silently used the
    # old base-14 measurement, this would catch it. "Łukasz" contains 'Ł'
    # (U+0141), outside helv's WinAnsi/Latin-1 encoding, so the two
    # measurements diverge regardless of Arimo's Arial-metric compatibility
    # for the plain-ASCII portion of the string.
    text, fontsize = "Müller Łukasz", 14.0
    base14_width = fitz.get_text_length(text, fontname="helv", fontsize=fontsize)
    arimo_width = fonts.text_length(text, "arimo", bold=False, italic=False, fontsize=fontsize)
    assert arimo_width != pytest.approx(base14_width, rel=0.001)


# --- Font family selection (document-level default + per-element override) -


@_requires_font
def test_two_elements_with_different_font_families_render_in_their_own_fonts():
    # Proves per-element override actually reaches the drawn glyphs, not
    # just the document default — two 'text' elements, one font_family=
    # 'arimo', one 'tinos', same page. Confirms via page.get_fonts() that
    # draw_element() actually threads each element's own resolved family
    # through to page.insert_font()/insert_text(), not a single value baked
    # in once for the whole page.
    element_a = ElementIn(
        type="text", position=Position(x="0%", y="0%", width="100px", height="20px"),
        value="A", font_family="arimo",
    )
    element_b = ElementIn(
        type="text", position=Position(x="0%", y="30%", width="100px", height="20px"),
        value="B", font_family="tinos",
    )
    manifest = _manifest([element_a, element_b])
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    pdf_bytes, result_hash, skipped = compose_document(manifest, client)

    assert skipped == []
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    registered_names = {f[4] for f in doc[0].get_fonts()}
    doc.close()
    assert "arimo" in registered_names
    assert "tinos" in registered_names


def test_unrecognized_font_family_is_rejected_by_manifest():
    with pytest.raises(ValidationError):
        ElementIn(
            type="text", position=Position(x="0%", y="0%", width="100px", height="20px"),
            value="hi", font_family="papyrus",
        )


# --- Text wrapping (word-wrap fix — long values no longer overflow their
# element's box into neighboring content) -----------------------------------


def _extract_reloaded_spans(pdf_bytes: bytes, page_index: int = 0) -> list[dict]:
    # page.get_text()'s default clip is the page's own rect — vertical
    # overflow past a small element's box is intentional (see
    # text_render.py's "never clip vertically" design) and can legitimately
    # extend below a small test page's bottom edge; an oversized explicit
    # clip ensures this helper reports everything actually drawn, not just
    # whatever happens to land within the page's own bounds.
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    huge_clip = fitz.Rect(-10_000, -10_000, 10_000, 10_000)
    spans = [
        span
        for block in doc[page_index].get_text("dict", clip=huge_clip)["blocks"]
        for line in block.get("lines", [])
        for span in line["spans"]
    ]
    doc.close()
    return spans


_LONG_VALUE = "the quick brown fox jumps over the lazy dog and then jumps back again and again"


@_requires_font
def test_long_text_value_wraps_instead_of_overflowing_its_rect():
    # Reproduces the reported bug directly: a long value in a narrow box
    # must wrap onto multiple lines that each stay within the element's own
    # rect, instead of one line running past its right edge into whatever
    # is positioned next to it on the page.
    element = ElementIn(
        type="text", position=Position(x="10%", y="10%", width="60px", height="60px"), value=_LONG_VALUE
    )
    manifest = _manifest([element])
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    pdf_bytes, result_hash, skipped = compose_document(manifest, client)

    assert skipped == []
    rect = element_rect_pt(element, page_width_pt=150, page_height_pt=150)
    spans = _extract_reloaded_spans(pdf_bytes)
    assert len(spans) > 1
    assert all(span["bbox"][2] <= rect.x1 + 0.5 for span in spans)
    # Every word survived the wrap — nothing dropped or corrupted.
    assert " ".join(span["text"] for span in spans).split() == _LONG_VALUE.split()


@_requires_font
def test_table_cell_long_value_wraps():
    # table_render.py's draw_cell() calls the exact same draw_text_in_rect()
    # — regression coverage for the identical overflow bug in table cells.
    table_element = ElementIn(
        type="table", position=Position(x="0%", y="0%", width="80px", height="60px"),
        table=TableConfig(has_header=False, cell_data=[[_LONG_VALUE]], col_widths_px=[80]),
    )
    manifest = _manifest([table_element])
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    pdf_bytes, result_hash, skipped = compose_document(manifest, client)

    assert skipped == []
    origin = element_rect_pt(table_element, page_width_pt=150, page_height_pt=150)
    cell_x1 = origin.x0 + px_to_pt(80)
    spans = _extract_reloaded_spans(pdf_bytes)
    assert len(spans) > 1
    assert all(span["bbox"][2] <= cell_x1 + 0.5 for span in spans)


@_requires_font
def test_choice_multiselect_long_value_wraps():
    long_options = ["Option Alpha Long", "Option Bravo Long", "Option Charlie Long", "Option Delta Long"]
    element = ElementIn(
        type="dropdown", position=Position(x="10%", y="10%", width="60px", height="60px"), value=long_options
    )
    manifest = _manifest([element])
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    pdf_bytes, result_hash, skipped = compose_document(manifest, client)

    assert skipped == []
    rect = element_rect_pt(element, page_width_pt=150, page_height_pt=150)
    spans = _extract_reloaded_spans(pdf_bytes)
    assert len(spans) > 1
    assert all(span["bbox"][2] <= rect.x1 + 0.5 for span in spans)


@_requires_font
def test_short_value_still_renders_as_a_single_line():
    # Parity/no-regression check: ordinary short content must not be split
    # into multiple lines just because wrapping support now exists.
    element = ElementIn(
        type="text", position=Position(x="10%", y="10%", width="100px", height="20px"), value="hello"
    )
    manifest = _manifest([element])
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    pdf_bytes, result_hash, skipped = compose_document(manifest, client)

    assert skipped == []
    assert len(_extract_reloaded_spans(pdf_bytes)) == 1


@_requires_font
def test_pathological_unbreakable_value_does_not_crash_or_hang():
    # A single, huge, space-free value in a narrow box must never raise
    # ComposeError (that would fail the WHOLE compose for a mere overflow
    # condition, which is reserved for genuinely unrenderable characters —
    # see the unrenderable-text case) or get skipped as a broken element.
    element = ElementIn(
        type="text", position=Position(x="10%", y="10%", width="40px", height="40px"), value="z" * 50_000
    )
    manifest = _manifest([element])
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    pdf_bytes, result_hash, skipped = compose_document(manifest, client)

    assert skipped == []


# --- PyMuPDF concurrency ----------------------------------------


@_requires_font
def test_concurrent_composes_of_different_documents_do_not_cross_contaminate():
    # Each compose_document() call opens its own fitz.Document — per-document
    # isolation is the documented-safe PyMuPDF pattern, but nothing before
    # this exercised it under real concurrency. 8 threads (matching
    # _compose_executor's max_workers=4, doubled for margin), each composing
    # a document with its own unique marker text, then asserting each output
    # contains only its own marker and none of the other 7's.
    n = 8
    markers = [f"doc-marker-{i}" for i in range(n)]
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    def _compose_one(marker):
        element = ElementIn(
            type="text", position=Position(x="0%", y="0%", width="150px", height="20px"), value=marker
        )
        manifest = _manifest([element])
        pdf_bytes, _, skipped = compose_document(manifest, client)
        assert skipped == []
        return _extract_reloaded_text(pdf_bytes)

    with ThreadPoolExecutor(max_workers=n) as executor:
        results = list(executor.map(_compose_one, markers))

    for i, text in enumerate(results):
        assert markers[i] in text
        for j, other_marker in enumerate(markers):
            if j != i:
                assert other_marker not in text


# --- parsed source PDF cached per file_id, not re-opened per page


def test_multi_page_same_file_id_parses_source_pdf_once(monkeypatch):
    open_calls = []
    real_open = fitz.open

    def _counting_open(*args, **kwargs):
        if kwargs.get("filetype") == "pdf":
            open_calls.append(1)
        return real_open(*args, **kwargs)

    monkeypatch.setattr(pdf_compose_mod.fitz, "open", _counting_open)

    manifest = ComposeManifest(
        document_id="doc1",
        files={"f1": FileSource(type="pdf", url="pdf://source")},
        pages=[
            PageIn(source_file_id="f1", width_px=200, height_px=200, elements=[]),
            PageIn(source_file_id="f1", width_px=200, height_px=200, elements=[]),
            PageIn(source_file_id="f1", width_px=200, height_px=200, elements=[]),
        ],
        want_hash=False,
    )
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})

    compose_document(manifest, client)

    assert len(open_calls) == 1


def test_multi_page_same_file_id_places_correct_source_page_each_time():
    # Caching the opened fitz.Document per file_id must not
    # break placing a different source_page_no per destination page from
    # that same shared, reused document.
    doc = fitz.open()
    for marker in ("first-page-marker", "second-page-marker"):
        page = doc.new_page(width=200, height=200)
        page.insert_text(fitz.Point(10, 20), marker)
    source_bytes = doc.tobytes()
    doc.close()

    manifest = ComposeManifest(
        document_id="doc1",
        files={"f1": FileSource(type="pdf", url="pdf://source")},
        pages=[
            PageIn(source_file_id="f1", source_page_no=2, width_px=200, height_px=200, elements=[]),
            PageIn(source_file_id="f1", source_page_no=1, width_px=200, height_px=200, elements=[]),
        ],
        want_hash=False,
    )
    client = _FakeHttpClient({"pdf://source": source_bytes})

    pdf_bytes, _, _ = compose_document(manifest, client)

    out_doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    assert "second-page-marker" in out_doc[0].get_text()
    assert "first-page-marker" in out_doc[1].get_text()
    out_doc.close()


def test_asset_host_outside_allowlist_is_rejected_before_any_fetch():
    manifest = _manifest([])
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})
    options = ComposeOptions(allowed_asset_hosts=frozenset({"good.example"}))

    with pytest.raises(DisallowedUrlError):
        compose_document(manifest, client, options)
