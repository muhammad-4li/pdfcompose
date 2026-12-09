import os

import pymupdf as fitz
import pytest

from pdfcompose import fonts
from pdfcompose.errors import ComposeError

_FONT_AVAILABLE = all(
    os.path.exists(filepath)
    for variants in fonts.FONT_REGISTRY.values()
    for _, filepath in variants.values()
)

pytestmark = pytest.mark.skipif(
    not _FONT_AVAILABLE,
    reason="bundled font files are missing from src/pdfcompose/fonts/data",
)

_FAMILIES = ["arimo", "tinos", "carlito", "cousine"]


@pytest.mark.parametrize("family", _FAMILIES)
@pytest.mark.parametrize(
    "text",
    ["José García", "Müller", "Łukasz", "Şahin", "Dvořák Šimková", "Владимир", "Ελληνικά"],
)
def test_covered_scripts_have_no_unsupported_chars(family, text):
    assert fonts.unsupported_chars(text, family, bold=False, italic=False) == []


@pytest.mark.parametrize("family", _FAMILIES)
@pytest.mark.parametrize("text", ["李明", "محمد", "שלום", "สวัสดี", "नमस्ते"])
def test_uncovered_or_unshapeable_scripts_are_flagged(family, text):
    # CJK/Thai/Devanagari: no glyph coverage in any of the 4 whitelisted
    # fonts at all. Arabic/Hebrew: these fonts *have* glyphs, but PyMuPDF's
    # plain insert_text() can't correctly shape/order them — deliberately
    # excluded regardless of glyph presence (see fonts._UNSHAPEABLE_RANGES).
    assert fonts.unsupported_chars(text, family, bold=False, italic=False) != []


@pytest.mark.parametrize("family", _FAMILIES)
def test_empty_text_has_no_unsupported_chars(family):
    assert fonts.unsupported_chars("", family, bold=False, italic=False) == []


def test_fontname_for_is_distinct_per_family_and_variant():
    names = {
        fonts.fontname_for(family, b, i)
        for family in _FAMILIES
        for b in (False, True)
        for i in (False, True)
    }
    assert len(names) == len(_FAMILIES) * 4


@pytest.mark.parametrize("family", _FAMILIES)
def test_text_length_is_positive_and_scales_with_text(family):
    short = fonts.text_length("a", family, bold=False, italic=False, fontsize=12)
    long = fonts.text_length("a" * 10, family, bold=False, italic=False, fontsize=12)
    assert short > 0
    assert long > short


def test_unknown_font_family_reaching_fonts_py_raises_compose_error():
    # Defense-in-depth only — manifest.py's ElementIn.font_family is a
    # Pydantic Literal restricted to exactly FONT_REGISTRY's keys, so this
    # should be unreachable via a real request; see test_manifest.py for the
    # request-level rejection.
    with pytest.raises(ComposeError, match="unknown font_family"):
        fonts.fontname_for("papyrus", bold=False, italic=False)


def test_arimo_width_is_near_parity_with_base14_helvetica():
    """DejaVu Sans measures +13.62% wider than PyMuPDF's base-14 Helvetica
    for ordinary Latin text at the same fontsize, which makes composed text
    visibly "bigger" than the same font size looks elsewhere. Arimo is the
    default specifically for Arial-metric compatibility. 5% tolerance: generous enough
    to allow for Arial/Helvetica's historically-close-but-not-byte-identical
    core Latin advance widths, tight enough to prove the +13.62% regression
    is actually resolved, not merely "a different number."""
    text, fontsize = "The quick brown fox jumps", 10.5
    helv_width = fitz.get_text_length(text, fontname="helv", fontsize=fontsize)
    arimo_width = fonts.text_length(text, "arimo", bold=False, italic=False, fontsize=fontsize)
    assert arimo_width == pytest.approx(helv_width, rel=0.05)


def test_bundled_fonts_ship_inside_the_package():
    # The fonts must not depend on any system font directory.
    import pdfcompose

    package_dir = os.path.dirname(pdfcompose.__file__)
    for variants in fonts.FONT_REGISTRY.values():
        for _, filepath in variants.values():
            assert os.path.commonpath([package_dir, filepath]) == package_dir


def test_list_fonts_returns_the_four_bundled_families():
    assert fonts.list_fonts() == ["arimo", "carlito", "cousine", "tinos"]


def test_register_font_adds_a_family_and_it_can_measure_text(monkeypatch):
    monkeypatch.setattr(fonts, "FONT_REGISTRY", dict(fonts.FONT_REGISTRY))
    regular = fonts.FONT_REGISTRY["arimo"][(False, False)][1]
    bold = fonts.FONT_REGISTRY["arimo"][(True, False)][1]

    fonts.register_font("My-Font", regular=regular, bold=bold)

    assert "my-font" in fonts.list_fonts()
    assert fonts.fontname_for("my-font", True, False) == "my-font-bold"
    # italic falls back to the regular file
    assert fonts.FONT_REGISTRY["my-font"][(False, True)][1] == regular
    assert fonts.text_length("hello", "my-font", False, False, 10) > 0


def test_register_font_rejects_bad_name_and_bad_file(monkeypatch):
    monkeypatch.setattr(fonts, "FONT_REGISTRY", dict(fonts.FONT_REGISTRY))
    regular = fonts.FONT_REGISTRY["arimo"][(False, False)][1]

    with pytest.raises(ValueError, match="invalid font family"):
        fonts.register_font("bad name!", regular=regular)
    with pytest.raises(ValueError, match="cannot load font file"):
        fonts.register_font("ok", regular="/nonexistent/font.ttf")
