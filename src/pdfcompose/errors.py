"""Shared exception types — kept in their own module (no other imports) so
every other module can raise/import them without circular dependencies
(composer.py -> elements.py -> text_render.py already; text_render.py needs to
raise ComposeError on unrenderable text)."""


class PdfError(Exception):
    """Base class for every error pdfcompose raises on bad input or limits."""


class PdfCorruptError(PdfError):
    """The input is not a readable PDF (or image), even after repair."""


class PdfPasswordRequired(PdfError):
    """The PDF is password-protected and no password was supplied."""


class PdfWrongPassword(PdfError):
    """A password was supplied but does not unlock the PDF."""


class PdfPageSelectionError(PdfError, ValueError):
    """A page number or page-selection string is invalid or out of range."""


class PdfLimitError(PdfError):
    """A configured size limit (for example the rasterizer's pixel cap) was exceeded."""


class ComposeError(PdfError):
    """Raised for any failure that must fail the whole compose request —
    callers typically map this to a 422. Contrast with the plain built-in
    exceptions (ValueError, ZeroDivisionError, ...) that composer.py's
    per-element loop catches and skips instead: ComposeError always means
    "the whole request fails," never "skip this one element.\""""
