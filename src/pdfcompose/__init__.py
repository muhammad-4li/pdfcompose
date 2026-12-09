"""pdfcompose: compose, merge and sign PDFs.

The core (composing pages from a manifest, fonts, element drawing) needs only
the base dependencies. PAdES signing needs the `sign` extra; form-field
detection (`pdfcompose.detect`) needs the `detect` extra.
"""
from .builder import ComposeResult, PdfComposer
from .composer import (
    ComposeOptions,
    ComposeTimeoutError,
    DisallowedUrlError,
    compose_document,
)
from .elements import ElementSpec, UnknownElementError, get_element, list_elements
from .errors import (
    ComposeError,
    PdfCorruptError,
    PdfError,
    PdfLimitError,
    PdfPageSelectionError,
    PdfPasswordRequired,
    PdfWrongPassword,
)
from .fonts import list_fonts, register_font
from .merge import PdfMerger, merge_pdfs
from .normalize import NormalizeResult, PdfNormalizer, normalize_pdf
from .position import Position
from .rasterize import PageSize, PdfRasterizer, RenderedPage, page_sizes, rasterize_page
from .schema import ComposeManifest, ElementIn, FileSource, PageIn, TableConfig
from .signing import SigningConfig, SigningError, generate_self_signed_cert

__version__ = "0.1.0"

__all__ = [
    "ComposeError",
    "ComposeManifest",
    "ComposeOptions",
    "ComposeResult",
    "ComposeTimeoutError",
    "DisallowedUrlError",
    "ElementIn",
    "ElementSpec",
    "FileSource",
    "NormalizeResult",
    "PageIn",
    "PageSize",
    "PdfComposer",
    "PdfCorruptError",
    "PdfError",
    "PdfLimitError",
    "PdfMerger",
    "PdfNormalizer",
    "PdfPageSelectionError",
    "PdfPasswordRequired",
    "PdfRasterizer",
    "PdfWrongPassword",
    "Position",
    "RenderedPage",
    "SigningConfig",
    "SigningError",
    "TableConfig",
    "UnknownElementError",
    "compose_document",
    "generate_self_signed_cert",
    "get_element",
    "list_elements",
    "list_fonts",
    "merge_pdfs",
    "normalize_pdf",
    "page_sizes",
    "rasterize_page",
    "register_font",
]
