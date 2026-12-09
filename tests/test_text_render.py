import os

import pymupdf as fitz
import pytest

from pdfcompose import fonts
from pdfcompose.geometry import px_to_pt
from pdfcompose.text_render import _MAX_WRAP_LINES, _split_word_by_chars, _wrap_lines, draw_text_in_rect

_FONT_AVAILABLE = all(
    os.path.exists(filepath)
    for variants in fonts.FONT_REGISTRY.values()
    for _, filepath in variants.values()
)

pytestmark = pytest.mark.skipif(
    not _FONT_AVAILABLE,
    reason="bundled font files are missing from src/pdfcompose/fonts/data",
)

_FONTSIZE = 12.0
_FAMILY = "arimo"


def _width_of(text: str) -> float:
    return fonts.text_length(text, _FAMILY, bold=False, italic=False, fontsize=_FONTSIZE)


def test_wrap_lines_single_line_when_text_fits():
    text = "hello world"
    lines = _wrap_lines(text, 1000.0, _FAMILY, bold=False, italic=False, fontsize_pt=_FONTSIZE)
    assert lines == [text]


def test_wrap_lines_splits_long_text_and_each_line_fits_width():
    text = "the quick brown fox jumps over the lazy dog and then jumps back again"
    # Narrow enough to force multiple lines, wide enough that no real word
    # in this sentence needs the character-level fallback.
    max_width_pt = _width_of("the quick brown")

    lines = _wrap_lines(text, max_width_pt, _FAMILY, bold=False, italic=False, fontsize_pt=_FONTSIZE)

    assert len(lines) > 1
    assert all(_width_of(line) <= max_width_pt for line in lines)
    # No word was dropped or corrupted by wrapping.
    assert " ".join(lines).split() == text.split()


def test_wrap_lines_collapses_whitespace_and_newlines():
    lines = _wrap_lines("a\n\nb   c", 1000.0, _FAMILY, bold=False, italic=False, fontsize_pt=_FONTSIZE)
    assert lines == ["a b c"]


def test_wrap_lines_empty_or_whitespace_only_returns_single_empty_line():
    assert _wrap_lines("", 100.0, _FAMILY, bold=False, italic=False, fontsize_pt=_FONTSIZE) == [""]
    assert _wrap_lines("   \n  ", 100.0, _FAMILY, bold=False, italic=False, fontsize_pt=_FONTSIZE) == [""]


def test_wrap_lines_unbreakable_long_token_splits_without_dropping_chars():
    token = "x" * 50  # well under _MAX_WRAP_LINES, exercises the plain char-split path
    max_width_pt = _width_of("xx")  # forces roughly 2 chars per line

    lines = _wrap_lines(token, max_width_pt, _FAMILY, bold=False, italic=False, fontsize_pt=_FONTSIZE)

    assert len(lines) > 1
    assert "".join(lines) == token


def test_wrap_lines_nonpositive_max_width_does_not_hang_or_crash():
    for max_width_pt in (0.0, -5.0):
        lines = _wrap_lines("hello", max_width_pt, _FAMILY, bold=False, italic=False, fontsize_pt=_FONTSIZE)
        assert "".join(lines) == "hello"
        assert len(lines) == 5  # one character per line — no width fits at all


def test_wrap_lines_respects_the_line_cap_for_a_pathological_unbreakable_token():
    token = "x" * 100_000
    max_width_pt = _width_of("x")  # forces one character per line, worst case

    lines = _wrap_lines(token, max_width_pt, _FAMILY, bold=False, italic=False, fontsize_pt=_FONTSIZE)

    assert len(lines) <= _MAX_WRAP_LINES
    assert "".join(lines) == token  # cap dumps the remainder verbatim — nothing dropped


def test_split_word_by_chars_caps_cost_independent_of_word_length():
    word = "y" * 100_000
    max_width_pt = _width_of("y")

    chunks = _split_word_by_chars(word, max_width_pt, _FAMILY, bold=False, italic=False, fontsize_pt=_FONTSIZE)

    assert len(chunks) <= _MAX_WRAP_LINES
    assert "".join(chunks) == word


def _spans_on(page: fitz.Page) -> list[dict]:
    return [
        span
        for block in page.get_text("dict")["blocks"]
        for line in block.get("lines", [])
        for span in line["spans"]
    ]


def test_draw_text_in_rect_single_line_baseline_matches_original_formula():
    # Regression/pixel-parity proof: for any value that fits on one line (the
    # common case — every existing checkbox/dropdown/short-text element),
    # wrapping support must not move a single pixel versus the original,
    # pre-wrap single-line formula.
    doc = fitz.open()
    page = doc.new_page(width=200, height=200)
    rect = fitz.Rect(10, 20, 150, 60)
    fontsize_px = 14.0
    fontsize_pt = px_to_pt(fontsize_px)

    draw_text_in_rect(page, rect, "hi", fontsize_px, "#000000", _FAMILY, vcenter=True)

    spans = _spans_on(page)
    doc.close()

    assert len(spans) == 1
    expected_baseline_y = rect.y0 + rect.height / 2 + fontsize_pt * 0.32
    assert spans[0]["origin"][1] == pytest.approx(expected_baseline_y, abs=0.5)


def test_draw_text_in_rect_uses_the_requested_family():
    # Direct proof that font_family actually reaches PyMuPDF's insert_font()/
    # insert_text() rather than a hardcoded default winning silently.
    doc = fitz.open()
    page = doc.new_page(width=200, height=200)
    rect = fitz.Rect(10, 20, 150, 60)

    draw_text_in_rect(page, rect, "hi", 14.0, "#000000", "tinos", vcenter=True)

    # page.get_fonts() tuples are (xref, ext, type, basefont, name, encoding) —
    # "name" (index 4) is the registered fontname passed to insert_font(),
    # not "basefont" (index 3, the TTF's own internal name).
    assert any(f[4] == "tinos" for f in page.get_fonts())
    doc.close()
