"""PdfMerger: combine PDFs and images into one PDF.

    merged = (
        PdfMerger()
        .add_pdf("contract.pdf", pages="1-3,7")
        .add_image("scan.jpg", page_size="a4")
        .add_pdf(locked_bytes, password="secret")
        .build()
    )

Pages come out in the order they were added. A page selection is also an
order: "3,1,2" yields page 3, then 1, then 2. Hyperlinks and annotations on
PDF pages are kept (pages are copied, not redrawn).
"""
import io
import logging
from collections.abc import Sequence

import pymupdf
from PIL import Image, ImageOps

from ._io import PdfInput, open_pdf, read_input
from .errors import PdfCorruptError, PdfPageSelectionError
from .geometry import DEFAULT_DPI, px_to_pt
from .image_normalize import contain_fit_rect, insert_image_compatible

_logger = logging.getLogger(__name__)

# Standard sizes in points, portrait.
PAGE_SIZES: dict[str, tuple[float, float]] = {
    "a3": (841.89, 1190.55),
    "a4": (595.28, 841.89),
    "a5": (419.53, 595.28),
    "letter": (612.0, 792.0),
    "legal": (612.0, 1008.0),
}

PageSizeSpec = str | tuple[float, float]
PageSelection = str | Sequence[int] | None


def parse_pages(selection: PageSelection, page_count: int) -> list[int]:
    """Turns a page selection into 0-based page indexes, in the order given.

    `selection` is None (every page), a list of 1-based page numbers, or a
    string of comma-separated numbers and ranges such as "1-3,5,8-" ("8-" runs
    to the last page; "-3" is pages 1 to 3). Raises PdfPageSelectionError for
    anything malformed or out of range.
    """
    if selection is None:
        return list(range(page_count))
    if isinstance(selection, str):
        numbers: list[int] = []
        for part in selection.split(","):
            part = part.strip()
            if not part:
                raise PdfPageSelectionError(f"empty entry in page selection {selection!r}")
            if "-" in part:
                lo_text, _, hi_text = part.partition("-")
                if not lo_text.strip() and not hi_text.strip():
                    raise PdfPageSelectionError(f"bad range {part!r} in {selection!r}")
                try:
                    lo = int(lo_text) if lo_text.strip() else 1
                    hi = int(hi_text) if hi_text.strip() else page_count
                except ValueError:
                    raise PdfPageSelectionError(f"bad range {part!r} in {selection!r}") from None
                if lo > hi:
                    raise PdfPageSelectionError(f"range {part!r} runs backwards")
                numbers.extend(range(lo, hi + 1))
            else:
                try:
                    numbers.append(int(part))
                except ValueError:
                    raise PdfPageSelectionError(f"bad page number {part!r} in {selection!r}") from None
    else:
        numbers = list(selection)
    if not numbers:
        raise PdfPageSelectionError("page selection is empty")
    for n in numbers:
        if isinstance(n, bool) or not isinstance(n, int) or n < 1 or n > page_count:
            raise PdfPageSelectionError(f"page {n!r} is out of range (the document has {page_count})")
    return [n - 1 for n in numbers]


class PdfMerger:
    """Collects PDFs and images, then builds one PDF with build().

    Inputs are checked when added (password, page selection, readable image),
    so mistakes surface at the call that caused them.
    """

    def __init__(self):
        self._parts: list[tuple] = []
        self._page_count = 0

    @property
    def page_count(self) -> int:
        """Pages the merged PDF will have."""
        return self._page_count

    def add_pdf(
        self,
        source: PdfInput,
        pages: PageSelection = None,
        password: str | None = None,
    ) -> "PdfMerger":
        """Adds pages from a PDF (bytes, path or file object). Encrypted PDFs
        need `password`. Raises PdfPasswordRequired, PdfWrongPassword,
        PdfCorruptError or PdfPageSelectionError."""
        data = read_input(source)
        doc = open_pdf(data, password)
        try:
            indexes = parse_pages(pages, doc.page_count)
        finally:
            doc.close()
        self._parts.append(("pdf", data, password, indexes))
        self._page_count += len(indexes)
        return self

    def add_image(
        self,
        source: PdfInput,
        *,
        page_size: PageSizeSpec = "fit",
        margin_pt: float = 0.0,
        auto_orient: bool = True,
    ) -> "PdfMerger":
        """Adds one page holding the image.

        page_size: "fit" makes the page as large as the image at 96 DPI;
            "a3", "a4", "a5", "letter", "legal" or a (width_pt, height_pt)
            tuple fit the image inside that page, centered, keeping its
            proportions.
        margin_pt: empty border around the image.
        auto_orient: for a fixed page size, turn the page to landscape for a
            landscape image (and to portrait for a portrait one).
        Camera rotation (EXIF) is applied. A multi-frame image (GIF, TIFF)
        contributes its first frame.
        """
        data = _prepare_image(read_input(source))
        _fixed_size(page_size)  # validate now
        if margin_pt < 0:
            raise ValueError("margin_pt cannot be negative")
        self._parts.append(("image", data, page_size, margin_pt, auto_orient))
        self._page_count += 1
        return self

    def build(self) -> bytes:
        """Returns the merged PDF. Raises ValueError if nothing was added."""
        if not self._parts:
            raise ValueError("nothing to merge: add at least one PDF or image")
        out = pymupdf.open()
        try:
            for part in self._parts:
                if part[0] == "pdf":
                    _, data, password, indexes = part
                    src = open_pdf(data, password)
                    try:
                        for index in indexes:
                            out.insert_pdf(src, from_page=index, to_page=index)
                    finally:
                        src.close()
                else:
                    _, data, page_size, margin_pt, auto_orient = part
                    _add_image_page(out, data, page_size, margin_pt, auto_orient)
            return out.tobytes(garbage=4, deflate=True)
        finally:
            out.close()


def merge_pdfs(*sources: PdfInput) -> bytes:
    """Shortcut: every page of every PDF, in order."""
    merger = PdfMerger()
    for source in sources:
        merger.add_pdf(source)
    return merger.build()


def _fixed_size(page_size: PageSizeSpec) -> tuple[float, float] | None:
    if page_size == "fit":
        return None
    if isinstance(page_size, str):
        try:
            return PAGE_SIZES[page_size.lower()]
        except KeyError:
            raise ValueError(
                f"unknown page_size {page_size!r}; use 'fit', one of {sorted(PAGE_SIZES)} or (width_pt, height_pt)"
            ) from None
    width, height = page_size
    if width <= 0 or height <= 0:
        raise ValueError("page_size must be positive")
    return float(width), float(height)


def _prepare_image(data: bytes) -> bytes:
    """Validates the image and bakes in EXIF rotation. Returns bytes the page
    placement can use (unchanged when nothing needed fixing)."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            if img.width <= 0 or img.height <= 0:
                raise PdfCorruptError("image has no pixels")
            needs_rotation = img.getexif().get(274, 1) not in (0, 1)
            if not needs_rotation:
                return data
            fixed = ImageOps.exif_transpose(img)
            buf = io.BytesIO()
            if fixed.mode in ("RGBA", "LA", "P"):
                fixed.convert("RGBA").save(buf, format="PNG")
            else:
                fixed.convert("RGB").save(buf, format="JPEG", quality=92)
            return buf.getvalue()
    except PdfCorruptError:
        raise
    except Exception as exc:
        raise PdfCorruptError(f"not a readable image: {exc}") from exc


def _add_image_page(
    out: pymupdf.Document,
    data: bytes,
    page_size: PageSizeSpec,
    margin_pt: float,
    auto_orient: bool,
) -> None:
    with Image.open(io.BytesIO(data)) as img:
        img_w, img_h = img.size
    fixed = _fixed_size(page_size)
    if fixed is None:
        page_w = px_to_pt(img_w, DEFAULT_DPI) + 2 * margin_pt
        page_h = px_to_pt(img_h, DEFAULT_DPI) + 2 * margin_pt
    else:
        page_w, page_h = fixed
        if auto_orient and (img_w > img_h) != (page_w > page_h):
            page_w, page_h = page_h, page_w
    page = out.new_page(width=page_w, height=page_h)
    box = pymupdf.Rect(margin_pt, margin_pt, page_w - margin_pt, page_h - margin_pt)
    if box.width <= 0 or box.height <= 0:
        raise ValueError("margin_pt leaves no room for the image")
    rect = contain_fit_rect(box, data)
    try:
        insert_image_compatible(page, rect, data, keep_proportion=False)
    except ValueError as exc:
        raise PdfCorruptError(str(exc)) from exc
