"""Input handling shared by the normalizer, merger and rasterizer."""
import os
from typing import BinaryIO, Union

import pymupdf

from .errors import PdfCorruptError, PdfPasswordRequired, PdfWrongPassword

PdfInput = Union[bytes, bytearray, memoryview, str, "os.PathLike[str]", BinaryIO]


def read_input(source: PdfInput) -> bytes:
    """Accepts raw bytes, a filesystem path (str or PathLike) or a binary file object."""
    if isinstance(source, (bytes, bytearray, memoryview)):
        return bytes(source)
    if isinstance(source, (str, os.PathLike)):
        with open(source, "rb") as f:
            return f.read()
    if hasattr(source, "read"):
        return source.read()
    raise TypeError(f"expected bytes, a path or a binary file object, got {type(source).__name__}")


def open_pdf(data: bytes, password: str | None = None) -> pymupdf.Document:
    """Opens PDF bytes, repairing damage where possible and unlocking with
    `password` when the document is encrypted. The caller closes the result.

    Raises PdfCorruptError, PdfPasswordRequired or PdfWrongPassword.
    """
    return open_pdf_ex(data, password)[0]


def open_pdf_ex(data: bytes, password: str | None = None) -> tuple[pymupdf.Document, bool]:
    """Like open_pdf(), also returning whether the file was encrypted (an
    unlocked document no longer reports it)."""
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise PdfCorruptError(f"not a readable PDF: {exc}") from exc
    was_encrypted = doc.is_encrypted
    if doc.needs_pass:
        if not password:
            doc.close()
            raise PdfPasswordRequired("the PDF is password-protected")
        if not doc.authenticate(password):
            doc.close()
            raise PdfWrongPassword("the password does not unlock the PDF")
    if doc.page_count == 0:
        doc.close()
        raise PdfCorruptError("the PDF has no readable pages")
    return doc, was_encrypted
