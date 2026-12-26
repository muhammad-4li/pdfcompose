"""PdfNormalizer: turns any PDF into a plain, predictable PDF.

What "normalized" means here:
  - password-protected input is unlocked with the password you supply, and the
    output is not encrypted;
  - damaged files are repaired where PyMuPDF can (rebuilt cross-reference
    table, recovered objects);
  - active content is removed: JavaScript and Launch actions, and file
    attachments (embedded files and FileAttachment annotations);
  - every page ends up with rotation 0: a page that was shown rotated by
    /Rotate gets its content turned instead, so downstream code never has to
    think about rotation;
  - output is written with unused objects dropped and streams compressed.

Page content, text, fonts, images and hyperlinks are kept. Annotations other
than hyperlinks on a page that had to be un-rotated are dropped (a warning is
logged), because the page has to be rebuilt to turn its content.
"""
import logging
import re
from dataclasses import dataclass

import pymupdf

from ._io import PdfInput, open_pdf_ex, read_input
from ._links import _copy_link_annotations

_logger = logging.getLogger(__name__)

# Actions that run code or start programs. Matched anywhere in an action's
# object text, so an action that chains to one of these through /Next is caught too.
_DANGEROUS_ACTION = re.compile(r"/(JavaScript|Launch)\b|/JS\b")
_DANGEROUS_ACTION_SUBTYPE = re.compile(r"/S\s*/(JavaScript|Launch)\b")
_ACTION_KEYS_TO_CLEAR = ("S", "JS", "F", "Win", "Mac", "Unix", "P", "Next")


@dataclass(frozen=True)
class NormalizeResult:
    """The normalized PDF plus a report of what was done to it."""

    data: bytes
    page_count: int
    was_encrypted: bool
    was_repaired: bool
    javascript_removed: int
    embedded_files_removed: int
    pages_unrotated: int


class PdfNormalizer:
    """Configurable normalizer. All options default to on, except `strip_metadata`.

    >>> result = PdfNormalizer().normalize("locked.pdf", password="secret")
    >>> open("clean.pdf", "wb").write(result.data)
    """

    def __init__(
        self,
        *,
        strip_javascript: bool = True,
        strip_embedded_files: bool = True,
        flatten_rotation: bool = True,
        strip_metadata: bool = False,
    ):
        self.strip_javascript = strip_javascript
        self.strip_embedded_files = strip_embedded_files
        self.flatten_rotation = flatten_rotation
        self.strip_metadata = strip_metadata

    def normalize(self, source: PdfInput, password: str | None = None) -> NormalizeResult:
        """Raises PdfCorruptError, PdfPasswordRequired or PdfWrongPassword."""
        data = read_input(source)
        doc, was_encrypted = open_pdf_ex(data, password)
        try:
            was_repaired = doc.is_repaired

            js_removed = _strip_active_content(doc) if self.strip_javascript else 0
            files_removed = _strip_attachments(doc) if self.strip_embedded_files else 0

            unrotated = 0
            if self.flatten_rotation and any(page.rotation for page in doc):
                doc, unrotated = _flatten_rotation(doc)

            if self.strip_metadata:
                doc.set_metadata({})
                doc.del_xml_metadata()

            out = doc.tobytes(
                garbage=4, clean=True, deflate=True, encryption=pymupdf.PDF_ENCRYPT_NONE
            )
            page_count = doc.page_count
        finally:
            doc.close()
        return NormalizeResult(
            data=out,
            page_count=page_count,
            was_encrypted=was_encrypted,
            was_repaired=was_repaired,
            javascript_removed=js_removed,
            embedded_files_removed=files_removed,
            pages_unrotated=unrotated,
        )


def normalize_pdf(source: PdfInput, password: str | None = None, **options) -> bytes:
    """Shortcut: normalize and return just the bytes. `options` go to PdfNormalizer."""
    return PdfNormalizer(**options).normalize(source, password).data


def _action_text(doc: pymupdf.Document, kind: str, value: str) -> str:
    if kind == "xref":
        return doc.xref_object(int(value.split()[0]), compressed=True)
    return value


def _is_dangerous(doc: pymupdf.Document, kind: str, value: str) -> bool:
    return bool(_DANGEROUS_ACTION.search(_action_text(doc, kind, value)))


def _clear_key(doc: pymupdf.Document, xref: int, key: str) -> bool:
    kind, _ = doc.xref_get_key(xref, key)
    if kind == "null":
        return False
    doc.xref_set_key(xref, key, "null")
    return True


def _strip_active_content(doc: pymupdf.Document) -> int:
    """Removes JavaScript and Launch actions everywhere they can be attached.
    Returns how many references were removed."""
    removed = 0
    catalog = doc.pdf_catalog()

    kind, value = doc.xref_get_key(catalog, "OpenAction")
    if kind != "null" and _is_dangerous(doc, kind, value):
        removed += _clear_key(doc, catalog, "OpenAction")
    removed += _clear_key(doc, catalog, "AA")
    kind, _ = doc.xref_get_key(catalog, "Names/JavaScript")
    if kind != "null":
        doc.xref_set_key(catalog, "Names/JavaScript", "null")
        removed += 1

    for pno in range(doc.page_count):
        page_xref = doc.page_xref(pno)
        removed += _clear_key(doc, page_xref, "AA")
        for annot_xref in doc[pno].annot_xrefs():
            annot_xref = annot_xref[0] if isinstance(annot_xref, tuple) else annot_xref
            removed += _clear_key(doc, annot_xref, "AA")
            kind, value = doc.xref_get_key(annot_xref, "A")
            if kind != "null" and _is_dangerous(doc, kind, value):
                removed += _clear_key(doc, annot_xref, "A")

    # Backstop: neutralize any action object still reachable under another
    # path (form-field trees, outlines, nested /Next chains).
    for xref in range(1, doc.xref_length()):
        try:
            text = doc.xref_object(xref, compressed=True)
        except Exception:
            continue
        if _DANGEROUS_ACTION_SUBTYPE.search(text):
            for key in _ACTION_KEYS_TO_CLEAR:
                _clear_key(doc, xref, key)
            removed += 1
    return removed


def _strip_attachments(doc: pymupdf.Document) -> int:
    removed = 0
    try:
        names = list(doc.embfile_names())
    except Exception:
        names = []
    for name in names:
        try:
            doc.embfile_del(name)
            removed += 1
        except Exception as exc:
            _logger.warning("could not remove embedded file %r: %s", name, exc)
    for page in doc:
        for annot in list(page.annots(types=[pymupdf.PDF_ANNOT_FILE_ATTACHMENT])):
            page.delete_annot(annot)
            removed += 1
    return removed


def _flatten_rotation(doc: pymupdf.Document) -> tuple[pymupdf.Document, int]:
    """Returns a new document in which every page has rotation 0 (and closes
    the old one). Un-rotated pages are rebuilt by placing the original
    (rotation-cleared) page content turned to match what a viewer showed."""
    rotations = [page.rotation for page in doc]
    displayed = [page.rect for page in doc]

    # show_pdf_page() sizes its placement from the source page's rotated
    # rect but draws the unrotated content, so clear /Rotate on a copy first.
    work = pymupdf.open(stream=doc.tobytes(), filetype="pdf")
    for pno in range(work.page_count):
        work.xref_set_key(work.page_xref(pno), "Rotate", "0")
    # Reload so no page object keeps the old rotation cached (its link rects
    # would otherwise still come back in the rotated frame).
    work_bytes = work.tobytes()
    work.close()
    work = pymupdf.open(stream=work_bytes, filetype="pdf")

    out = pymupdf.open()
    unrotated = 0
    try:
        for pno, rotation in enumerate(rotations):
            if rotation == 0:
                out.insert_pdf(work, from_page=pno, to_page=pno)
                continue
            rect = displayed[pno]
            new_page = out.new_page(width=rect.width, height=rect.height)
            # show_pdf_page's rotate is counter-clockwise; /Rotate is clockwise.
            turn = (360 - rotation) % 360
            if work[pno].get_contents():  # older PyMuPDF raises on a blank source page
                new_page.show_pdf_page(new_page.rect, work, pno, rotate=turn)
            _copy_link_annotations(new_page, work[pno], turn)
            unrotated += 1
        out.set_metadata(doc.metadata or {})
        toc = doc.get_toc(simple=True)
        if toc:
            try:
                out.set_toc(toc)
            except Exception as exc:
                _logger.warning("could not carry over the outline: %s", exc)
    except Exception:
        out.close()
        raise
    finally:
        work.close()
        doc.close()
    return out, unrotated
