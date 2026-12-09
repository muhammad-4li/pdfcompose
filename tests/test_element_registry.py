import os

import pymupdf as fitz
import pytest
from conftest import _FakeHttpClient, _manifest, _valid_pdf_bytes
from pydantic import ValidationError

import pdfcompose
from pdfcompose import ElementIn, Position, UnknownElementError, get_element, list_elements
from pdfcompose.composer import compose_document
from pdfcompose.elements import reference_markdown

POS = Position.pt(20, 20, 120, 24)


def _compose(*elements):
    client = _FakeHttpClient({"pdf://source": _valid_pdf_bytes()})
    return compose_document(_manifest(list(elements)), client)


def _page(pdf_bytes):
    return fitz.open(stream=pdf_bytes, filetype="pdf")[0]


# ---------- registry ----------

def test_list_elements_returns_every_type_once():
    types = [spec.type for spec in list_elements()]

    assert types == ["text", "note", "checkbox", "choice", "signature", "image", "attachment", "table", "line", "badge"]
    assert len(set(types)) == len(types)


def test_every_listed_type_can_be_built_and_drawn():
    samples = {
        "text": dict(value="hello"), "note": dict(value="hello"), "checkbox": dict(value=True),
        "choice": dict(value=["a", "b"]), "line": {}, "badge": dict(value=True, label="OK"),
        "attachment": dict(label="file.pdf"), "table": dict(table=pdfcompose.TableConfig(cell_data=[["a"]])),
        "signature": {}, "image": {},
    }
    assert set(samples) == {spec.type for spec in list_elements()}
    for type_, fields in samples.items():
        result = _compose(ElementIn(type=type_, position=POS, **fields))
        assert result[2] == [], type_


def test_aliases_resolve_to_the_canonical_type():
    pairs = {
        "date": "text", "prefilled_text": "note", "prefilled_number": "note", "prefilled_date": "note",
        "radio": "choice", "dropdown": "choice", "select": "choice", "initial": "signature", "stamp": "signature",
    }
    for alias, canonical in pairs.items():
        assert ElementIn(type=alias, position=POS).type == canonical
        assert get_element(alias).type == canonical


@pytest.mark.parametrize("name", ["reviewer_note", "comments", "approve", "Text", "", "workflow"])
def test_unknown_types_are_rejected_with_the_supported_list(name):
    with pytest.raises(ValidationError, match="supported types: text, note"):
        ElementIn(type=name, position=POS)
    with pytest.raises(UnknownElementError):
        get_element(name)


def test_unknown_element_error_is_a_value_error():
    assert issubclass(UnknownElementError, ValueError)


def test_category_comes_from_the_registry():
    assert ElementIn(type="signature", position=POS).category == "image"
    assert ElementIn(type="table", position=POS).category == "table"


def test_alias_names_do_not_collide_with_types():
    names = [n for spec in list_elements() for n in (spec.type, *spec.aliases)]
    assert len(names) == len(set(names))


# ---------- drawing semantics ----------

def test_checkbox_draws_a_box_and_a_checkmark_only_when_checked():
    unchecked = _page(_compose(ElementIn(type="checkbox", position=Position.pt(10, 10, 20, 20), value=False))[0])
    checked = _page(_compose(ElementIn(type="checkbox", position=Position.pt(10, 10, 20, 20), value=True))[0])

    assert len(unchecked.get_drawings()) >= 1
    assert unchecked.get_text().strip() == ""
    # the checkmark is a glyph drawn in the ZapfDingbats font
    assert any("Dingbats" in f[3] or "zadb" in f[3].lower() for f in checked.get_fonts())
    assert not any("Dingbats" in f[3] for f in unchecked.get_fonts())


def test_line_uses_fill_color_and_defaults_to_black():
    def fill_of(**kwargs):
        pdf = _compose(ElementIn(type="line", position=Position.pt(10, 10, 100, 4), **kwargs))[0]
        return [d["fill"] for d in _page(pdf).get_drawings() if d.get("fill")][-1]

    assert fill_of(fill_color="#ff0000") == (1.0, 0.0, 0.0)
    assert fill_of() == (0.0, 0.0, 0.0)


def test_badge_is_only_drawn_when_true_and_uses_fill_color():
    def fills(*elements):
        return [d["fill"] for d in _page(_compose(*elements)[0]).get_drawings() if d.get("fill")]

    baseline = fills()  # the source page's own drawing
    shown = fills(ElementIn(type="badge", position=POS, value=True, label="OK", fill_color="#ff0000"))
    hidden = fills(ElementIn(type="badge", position=POS, value=False, label="OK", fill_color="#ff0000"))

    assert (1.0, 0.0, 0.0) in shown
    assert hidden == baseline
    hidden_text = _page(_compose(ElementIn(type="badge", position=POS, value=False, label="OK"))[0]).get_text()
    assert "OK" not in hidden_text


def test_attachment_fill_color_is_used():
    pdf = _compose(ElementIn(type="attachment", position=POS, label="f.pdf", fill_color="#00ff00"))[0]

    assert (0.0, 1.0, 0.0) in [d["fill"] for d in _page(pdf).get_drawings() if d.get("fill")]


def test_position_units_place_the_element_where_expected():
    # the test page is 200px x 200px = 150pt x 150pt
    pdf = _compose(
        ElementIn(type="line", position=Position(x="50%", y="10pt", width="100px", height=5), fill_color="#ff0000")
    )[0]

    rect = [d["rect"] for d in _page(pdf).get_drawings() if d.get("fill") == (1.0, 0.0, 0.0)][0]
    assert (round(rect.x0), round(rect.y0), round(rect.width), round(rect.height)) == (75, 10, 75, 5)


def test_url_valued_image_is_validated_through_the_registry_flag():
    manifest = _manifest(
        [ElementIn(type="stamp", position=POS, value="https://evil.example/s.png")],
        source_url="https://good.example/base.pdf",
    )

    with pytest.raises(ValueError, match="not in allowlist"):
        manifest.validate_asset_urls({"good.example"})


# ---------- generated reference docs ----------

def test_reference_markdown_mentions_every_element_alias_and_font():
    text = reference_markdown()

    for spec in list_elements():
        assert f"`{spec.type}`" in text
        for alias in spec.aliases:
            assert f"`{alias}`" in text
    for family in pdfcompose.list_fonts():
        assert f"`{family}`" in text


def test_checked_in_reference_doc_is_up_to_date():
    path = os.path.join(os.path.dirname(__file__), "..", "docs", "elements-and-fonts.md")
    if not os.path.exists(path):
        pytest.skip("docs/elements-and-fonts.md is not part of this checkout")
    with open(path, encoding="utf-8") as f:
        assert f.read() == reference_markdown(), (
            "regenerate it: python -c \"from pdfcompose.elements import reference_markdown; "
            "print(reference_markdown())\" > docs/elements-and-fonts.md"
        )
