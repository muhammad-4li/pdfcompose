"""PdfComposer: a fluent builder on top of the compose engine.

    pdf = (
        PdfComposer()
        .add_pdf("contract.pdf", pages="1-2")
        .add_image("scan.jpg", page_size="a4")
        .title("Signed contract")
        .text(1, "Approved", Position.pct(10, 80, 40, 4), font_size=14)
        .signature(3, signature_png_bytes, Position(x="60%", y="85%", width="180px", height="60px"))
        .build()                                   # unsigned
    )
    signed = composer.build_signed(SigningConfig(pfx_path="signer.pfx", passphrase="..."))

Source PDFs go through the normalizer as they are added (unlock, repair, strip
scripts and attachments, un-rotate), then everything is merged into one base
document. Page numbers in the element methods are 1-based over that merged
document. Positions are `Position` objects: points, CSS pixels or percent of
the page, per field (see pdfcompose.position).
"""
import base64
import logging
from dataclasses import dataclass

import pymupdf

from ._io import PdfInput, read_input
from .composer import ComposeOptions, compose_document
from .errors import PdfPageSelectionError
from .geometry import DEFAULT_DPI
from .merge import PageSelection, PageSizeSpec, PdfMerger
from .normalize import PdfNormalizer
from .position import Position
from .schema import ComposeManifest, ElementIn, FileSource, PageIn
from .signing import SigningConfig

_logger = logging.getLogger(__name__)

_BASE_FILE_ID = "base"
_PT_TO_PX = DEFAULT_DPI / 72


@dataclass(frozen=True)
class ComposeResult:
    """A built PDF. `skipped` lists elements that could not be drawn
    (as "type:subtype"); each one is also logged."""

    data: bytes
    sha256: str | None
    skipped: list[str]


class PdfComposer:
    def __init__(self, *, options: ComposeOptions | None = None, normalize: bool = True):
        """`normalize=False` skips the normalizer for added PDFs (faster, but
        encrypted or rotated inputs then need handling by you)."""
        self._options = options
        self._normalizer = PdfNormalizer() if normalize else None
        self._merger = PdfMerger()
        self._elements: dict[int, list[ElementIn]] = {}
        self._title: str | None = None

    @property
    def page_count(self) -> int:
        return self._merger.page_count

    # ----- pages -----

    def add_pdf(
        self, source: PdfInput, pages: PageSelection = None, password: str | None = None
    ) -> "PdfComposer":
        """Appends pages from a PDF. See PdfMerger.add_pdf for `pages`."""
        data = read_input(source)
        if self._normalizer is not None:
            data = self._normalizer.normalize(data, password).data
            password = None  # the normalized copy is not encrypted
        self._merger.add_pdf(data, pages=pages, password=password)
        return self

    def add_image(
        self,
        source: PdfInput,
        *,
        page_size: PageSizeSpec = "fit",
        margin_pt: float = 0.0,
        auto_orient: bool = True,
    ) -> "PdfComposer":
        """Appends one page holding an image. See PdfMerger.add_image."""
        self._merger.add_image(source, page_size=page_size, margin_pt=margin_pt, auto_orient=auto_orient)
        return self

    def title(self, title: str) -> "PdfComposer":
        """Sets the document title shown by PDF viewers."""
        self._title = title
        return self

    # ----- elements -----

    def element(self, page: int, element: ElementIn) -> "PdfComposer":
        """Places a ready-made ElementIn on a page (1-based)."""
        self._check_page(page)
        self._elements.setdefault(page, []).append(element)
        return self

    def place(self, page: int, type: str, position: Position, **fields) -> "PdfComposer":
        """Places any element type (see pdfcompose.list_elements()). `fields`
        are ElementIn fields such as value, label, fill_color, table."""
        return self.element(page, ElementIn(type=type, position=position, **fields))

    def text(
        self,
        page: int,
        value: str,
        position: Position,
        *,
        font_family: str = "arimo",
        font_size: float = 13,
        font_color: str = "#000000",
        bold: bool = False,
        italic: bool = False,
        underline: bool = False,
    ) -> "PdfComposer":
        """Places text. It wraps inside the box; it is never clipped or shrunk,
        so give the box enough height."""
        style = [name for name, on in (("bold", bold), ("italic", italic), ("underline", underline)) if on]
        return self.place(
            page, "text", position, value=value, font_family=font_family,
            font_size=font_size, font_color=font_color, font_style=style,
        )

    def checkbox(
        self, page: int, checked: bool, position: Position, *, color: str = "#000000"
    ) -> "PdfComposer":
        """Places a box, with a checkmark when `checked`."""
        return self.place(page, "checkbox", position, value=checked, font_color=color)

    def image(self, page: int, source: PdfInput | str, position: Position) -> "PdfComposer":
        """Places an image inside the box, keeping its proportions. `source`
        is image bytes, a path, or a `data:` URI string."""
        return self.place(page, "image", position, value=_image_value(source))

    def signature(self, page: int, source: PdfInput | str, position: Position) -> "PdfComposer":
        """Like image(), for a signature, initials or stamp."""
        return self.place(page, "signature", position, value=_image_value(source))

    # ----- output -----

    def compose(self, signing: SigningConfig | None = None) -> ComposeResult:
        """Builds the PDF. With `signing`, applies a PAdES signature. Raises
        ValueError when no page was added, ComposeError when a page or the
        signature fails."""
        base = self._merger.build()
        doc = pymupdf.open(stream=base, filetype="pdf")
        try:
            pages = [
                PageIn(
                    source_file_id=_BASE_FILE_ID,
                    source_page_no=number,
                    width_px=page.rect.width * _PT_TO_PX,
                    height_px=page.rect.height * _PT_TO_PX,
                    elements=self._elements.get(number, []),
                )
                for number, page in enumerate(doc, start=1)
            ]
        finally:
            doc.close()
        manifest = ComposeManifest(
            document_id="pdfcompose",
            document_name=self._title,
            files={_BASE_FILE_ID: FileSource(type="pdf", content=base)},
            pages=pages,
            apply_digital_signature=signing is not None,
        )
        data, sha256, skipped = compose_document(manifest, None, self._options, signing)
        if skipped:
            _logger.warning("%d element(s) could not be drawn: %s", len(skipped), skipped)
        return ComposeResult(data=data, sha256=sha256, skipped=skipped)

    def build(self) -> bytes:
        """The unsigned PDF."""
        return self.compose().data

    def build_signed(self, signing: SigningConfig) -> bytes:
        """The PDF with an invisible PAdES signature covering the whole file."""
        return self.compose(signing).data

    # ----- internals -----

    def _check_page(self, page: int) -> None:
        if isinstance(page, bool) or not isinstance(page, int) or not 1 <= page <= self.page_count:
            raise PdfPageSelectionError(
                f"page {page!r} is not in the document yet (it has {self.page_count} page(s)); add pages first"
            )


def _image_value(source: PdfInput | str) -> str:
    if isinstance(source, str) and source.startswith("data:"):
        return source
    payload = base64.b64encode(read_input(source)).decode()
    return f"data:application/octet-stream;base64,{payload}"
