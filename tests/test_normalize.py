import io

import pymupdf as fitz
import pytest

from pdfcompose.errors import PdfCorruptError, PdfPasswordRequired, PdfWrongPassword
from pdfcompose.normalize import PdfNormalizer, normalize_pdf


def _pdf(rotation: int = 0, pages: int = 1) -> fitz.Document:
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page(width=300, height=100)
        page.insert_text((10, 50), f"HELLO PAGE {i + 1}", fontsize=20)
        page.draw_rect(fitz.Rect(0, 0, 30, 30), fill=(1, 0, 0))
        page.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(10, 30, 80, 60), "uri": "https://example.com"})
        if rotation:
            page.set_rotation(rotation)
    return doc


def _bytes(doc: fitz.Document, **save_kwargs) -> bytes:
    buf = io.BytesIO()
    doc.save(buf, **save_kwargs)
    return buf.getvalue()


def _reload(data: bytes) -> fitz.Document:
    return fitz.open(stream=data, filetype="pdf")


def _all_object_text(doc: fitz.Document) -> str:
    return "\n".join(doc.xref_object(x, compressed=True) for x in range(1, doc.xref_length()))


def _differing_samples(a: fitz.Pixmap, b: fitz.Pixmap) -> int:
    assert (a.width, a.height) == (b.width, b.height)
    return sum(1 for x, y in zip(a.samples, b.samples, strict=True) if abs(x - y) > 40)


# ---------- password ----------

def _encrypted_bytes(user_pw: str = "open-sesame") -> bytes:
    return _bytes(
        _pdf(), encryption=fitz.PDF_ENCRYPT_AES_256, user_pw=user_pw, owner_pw="owner-pw"
    )


def test_encrypted_pdf_is_unlocked_with_the_password():
    result = PdfNormalizer().normalize(_encrypted_bytes(), password="open-sesame")

    out = _reload(result.data)
    assert result.was_encrypted is True
    assert not out.needs_pass and not out.is_encrypted
    assert "HELLO PAGE 1" in out[0].get_text()


def test_encrypted_pdf_without_a_password_raises():
    with pytest.raises(PdfPasswordRequired):
        PdfNormalizer().normalize(_encrypted_bytes())


def test_wrong_password_raises():
    with pytest.raises(PdfWrongPassword):
        PdfNormalizer().normalize(_encrypted_bytes(), password="nope")


def test_owner_locked_pdf_with_empty_user_password_is_decrypted_without_a_password():
    data = _bytes(
        _pdf(), encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="", owner_pw="owner-pw",
        permissions=fitz.PDF_PERM_PRINT,
    )

    out = _reload(PdfNormalizer().normalize(data).data)

    assert not out.is_encrypted


# ---------- corrupt / repair ----------

def test_not_a_pdf_raises_corrupt():
    with pytest.raises(PdfCorruptError):
        PdfNormalizer().normalize(b"this is definitely not a pdf")


def test_empty_input_raises_corrupt():
    with pytest.raises(PdfCorruptError):
        PdfNormalizer().normalize(b"")


def test_damaged_pdf_with_a_broken_xref_is_repaired():
    good = _bytes(_pdf(pages=2))
    broken = good.replace(b"startxref", b"startxrex")  # xref pointer unreadable

    result = PdfNormalizer().normalize(broken)

    out = _reload(result.data)
    assert out.page_count == 2
    assert "HELLO PAGE 2" in out[1].get_text()


def test_truncated_pdf_is_repaired_when_pages_survive():
    good = _bytes(_pdf(pages=3), garbage=0, deflate=False)
    cut = good[: int(len(good) * 0.97)]  # lose the trailer/xref

    result = PdfNormalizer().normalize(cut)

    assert result.data.startswith(b"%PDF")
    assert result.page_count >= 1


# ---------- active content ----------

def _add_javascript(doc: fitz.Document) -> None:
    js = doc.get_new_xref()
    doc.update_object(js, "<</S/JavaScript/JS(app.alert('hi');)>>")
    doc.xref_set_key(doc.pdf_catalog(), "OpenAction", f"{js} 0 R")

    link_js = doc.get_new_xref()
    doc.update_object(link_js, "<</S/JavaScript/JS(this.print();)>>")
    page = doc[0]
    link_xref = page.get_links()[0]["xref"]
    doc.xref_set_key(link_xref, "A", f"{link_js} 0 R")

    aa = doc.get_new_xref()
    doc.update_object(aa, "<</O <</S/JavaScript/JS(1+1;)>>>>")
    doc.xref_set_key(doc.page_xref(0), "AA", f"{aa} 0 R")

    launch = doc.get_new_xref()
    doc.update_object(launch, "<</S/Launch/F(calc.exe)>>")
    doc.xref_set_key(doc.pdf_catalog(), "AA", f"<</WC {launch} 0 R>>")


def test_javascript_and_launch_actions_are_removed():
    doc = _pdf()
    doc[0].insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(10, 70, 80, 90), "uri": "https://kept.example"})
    _add_javascript(doc)
    data = _bytes(doc)
    assert b"JavaScript" in data  # sanity: the fixture really has JS

    result = PdfNormalizer().normalize(data)

    out = _reload(result.data)
    text = _all_object_text(out)
    assert "JavaScript" not in text and "/JS" not in text and "Launch" not in text
    assert result.javascript_removed >= 3
    assert "HELLO PAGE 1" in out[0].get_text()
    # the harmless hyperlink survives; the one that carried JavaScript has no action left
    assert [link["uri"] for link in out[0].get_links() if link.get("uri")] == ["https://kept.example"]


def test_strip_javascript_can_be_turned_off():
    doc = _pdf()
    _add_javascript(doc)

    result = PdfNormalizer(strip_javascript=False).normalize(_bytes(doc))

    assert "JavaScript" in _all_object_text(_reload(result.data))
    assert result.javascript_removed == 0


def test_embedded_files_and_file_attachment_annotations_are_removed():
    doc = _pdf()
    doc.embfile_add("secret.txt", b"payload")
    doc[0].add_file_annot(fitz.Point(50, 50), b"more payload", "note.txt")
    data = _bytes(doc)
    assert b"EmbeddedFile" in data

    result = PdfNormalizer().normalize(data)

    out = _reload(result.data)
    assert out.embfile_names() == []
    text = _all_object_text(out)
    assert "/Type/EmbeddedFile" not in text and "/Filespec" not in text and "FileAttachment" not in text
    assert b"payload" not in result.data
    assert result.embedded_files_removed == 2


def test_strip_embedded_files_can_be_turned_off():
    doc = _pdf()
    doc.embfile_add("secret.txt", b"payload")

    result = PdfNormalizer(strip_embedded_files=False).normalize(_bytes(doc))

    assert _reload(result.data).embfile_names() == ["secret.txt"]


# ---------- rotation ----------

@pytest.mark.parametrize("rotation", [90, 180, 270])
def test_rotation_is_flattened_and_the_page_looks_the_same(rotation):
    original = _reload(_bytes(_pdf(rotation=rotation)))
    before = original[0].get_pixmap(dpi=72)

    result = PdfNormalizer().normalize(_bytes(_pdf(rotation=rotation)))

    out = _reload(result.data)
    assert out[0].rotation == 0
    assert result.pages_unrotated == 1
    assert _differing_samples(before, out[0].get_pixmap(dpi=72)) == 0
    # text is still real, extractable text
    assert "HELLO PAGE 1" in out[0].get_text()


@pytest.mark.parametrize("rotation", [90, 180, 270])
def test_hyperlinks_follow_the_rotated_page(rotation):
    src = _reload(_bytes(_pdf(rotation=rotation)))
    expected = [tuple(round(v) for v in link["from"]) for link in src[0].get_links()]

    out = _reload(normalize_pdf(_bytes(_pdf(rotation=rotation))))

    assert [tuple(round(v) for v in link["from"]) for link in out[0].get_links()] == expected


def test_only_rotated_pages_are_rebuilt_and_page_order_is_kept():
    doc = _pdf(pages=3)
    doc[1].set_rotation(90)

    result = PdfNormalizer().normalize(_bytes(doc))

    out = _reload(result.data)
    assert result.pages_unrotated == 1
    assert [p.rotation for p in out] == [0, 0, 0]
    assert [f"HELLO PAGE {i}" in out[i - 1].get_text() for i in (1, 2, 3)] == [True, True, True]
    assert (out[1].rect.width, out[1].rect.height) == (100, 300)


def test_flatten_rotation_can_be_turned_off():
    result = PdfNormalizer(flatten_rotation=False).normalize(_bytes(_pdf(rotation=90)))

    assert _reload(result.data)[0].rotation == 90


# ---------- output ----------

def test_metadata_is_kept_by_default_and_removed_on_request():
    doc = _pdf()
    doc.set_metadata({"title": "Quarterly", "author": "Someone"})
    data = _bytes(doc)

    kept = _reload(PdfNormalizer().normalize(data).data).metadata
    stripped = _reload(PdfNormalizer(strip_metadata=True).normalize(data).data).metadata

    assert kept["title"] == "Quarterly"
    assert not stripped["title"] and not stripped["author"]


def test_accepts_paths_and_file_objects(tmp_path):
    path = tmp_path / "in.pdf"
    path.write_bytes(_bytes(_pdf()))

    from_path = PdfNormalizer().normalize(path)
    with open(path, "rb") as f:
        from_file = PdfNormalizer().normalize(f)

    assert from_path.page_count == from_file.page_count == 1


def test_normalizing_twice_is_stable():
    once = normalize_pdf(_bytes(_pdf(rotation=90)))
    twice = normalize_pdf(once)

    assert _reload(twice).page_count == 1
    assert _reload(twice)[0].rotation == 0


def test_blank_rotated_page_is_flattened():
    doc = fitz.open()
    doc.new_page(width=300, height=100).set_rotation(90)
    result = PdfNormalizer().normalize(doc.tobytes())
    page = fitz.open(stream=result.data, filetype="pdf")[0]
    assert result.pages_unrotated == 1
    assert (page.rotation, page.rect.width, page.rect.height) == (0, 100, 300)
