"""PdfRasterizer: render PDF pages to PNG or JPEG, and read page sizes
without rendering.

    with PdfRasterizer("report.pdf") as r:
        sizes = r.page_sizes()                  # cheap: no rendering
        first = r.render(1, dpi=150)            # RenderedPage(data=..., width=..., height=...)
        thumb = r.render(2, width_px=300, format="jpeg")

Rendering shows what a viewer shows: page rotation and crop box are applied.
A pixel cap (`max_pixels`) stops a huge page or a huge dpi from exhausting
memory.
"""
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

import pymupdf

from ._io import PdfInput, open_pdf, read_input
from .errors import PdfLimitError, PdfPageSelectionError

ImageFormat = Literal["png", "jpeg"]

DEFAULT_MAX_PIXELS = 100_000_000  # 100 megapixels, about 400 MB of RGB


@dataclass(frozen=True)
class PageSize:
    """Displayed size of a page in points (1/72 inch), after rotation."""

    width_pt: float
    height_pt: float
    rotation: int = 0

    def width_px(self, dpi: float = 96) -> float:
        return self.width_pt * dpi / 72

    def height_px(self, dpi: float = 96) -> float:
        return self.height_pt * dpi / 72


@dataclass(frozen=True)
class RenderedPage:
    data: bytes
    width: int
    height: int
    format: str

    @property
    def media_type(self) -> str:
        return "image/png" if self.format == "png" else "image/jpeg"


class PdfRasterizer:
    """Opens a PDF once and renders any of its pages. Use as a context manager
    (or call close()). Raises PdfCorruptError, PdfPasswordRequired or
    PdfWrongPassword when opened."""

    def __init__(
        self,
        source: PdfInput,
        password: str | None = None,
        *,
        max_pixels: int = DEFAULT_MAX_PIXELS,
    ):
        self._doc = open_pdf(read_input(source), password)
        self.max_pixels = max_pixels

    def __enter__(self) -> "PdfRasterizer":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    def close(self) -> None:
        self._doc.close()

    @property
    def page_count(self) -> int:
        return self._doc.page_count

    def page_sizes(self) -> list[PageSize]:
        """Displayed size of every page, read from the page boxes. No rendering."""
        return [
            PageSize(page.rect.width, page.rect.height, page.rotation) for page in self._doc
        ]

    def render(
        self,
        page: int = 1,
        *,
        dpi: float | None = None,
        width_px: int | None = None,
        format: ImageFormat = "png",
        quality: int = 90,
    ) -> RenderedPage:
        """Renders one page (1-based).

        Give `dpi` (default 150) or `width_px` (the page is scaled to that
        width), not both. `quality` applies to JPEG only (1 to 100). Raises
        PdfPageSelectionError for a bad page number and PdfLimitError when
        the image would exceed `max_pixels`.
        """
        if dpi is not None and width_px is not None:
            raise ValueError("give either dpi or width_px, not both")
        if format not in ("png", "jpeg"):
            raise ValueError(f"format must be 'png' or 'jpeg', got {format!r}")
        if not 1 <= quality <= 100:
            raise ValueError("quality must be between 1 and 100")
        if isinstance(page, bool) or not isinstance(page, int) or not 1 <= page <= self.page_count:
            raise PdfPageSelectionError(f"page {page!r} is out of range (the document has {self.page_count})")

        pdf_page = self._doc[page - 1]
        rect = pdf_page.rect
        if width_px is not None:
            if width_px < 1:
                raise ValueError("width_px must be at least 1")
            scale = width_px / rect.width
        else:
            scale = (dpi if dpi is not None else 150) / 72
            if scale <= 0:
                raise ValueError("dpi must be positive")

        out_w = max(1, round(rect.width * scale))
        out_h = max(1, round(rect.height * scale))
        if out_w * out_h > self.max_pixels:
            raise PdfLimitError(
                f"page {page} would render at {out_w}x{out_h} "
                f"({out_w * out_h:,} pixels); the limit is {self.max_pixels:,}"
            )

        pixmap = pdf_page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
        if format == "png":
            data = pixmap.tobytes("png")
        else:
            data = pixmap.tobytes("jpeg", jpg_quality=quality)
        return RenderedPage(data=data, width=pixmap.width, height=pixmap.height, format=format)

    def render_all(self, **kwargs) -> Iterator[RenderedPage]:
        """Renders every page in order, one at a time. Keyword arguments go to render()."""
        for number in range(1, self.page_count + 1):
            yield self.render(number, **kwargs)


def rasterize_page(
    source: PdfInput, page: int = 1, password: str | None = None, **render_options
) -> RenderedPage:
    """Shortcut: open, render one page, close."""
    with PdfRasterizer(source, password) as rasterizer:
        return rasterizer.render(page, **render_options)


def page_sizes(source: PdfInput, password: str | None = None) -> list[PageSize]:
    """Shortcut: displayed page sizes without rendering."""
    with PdfRasterizer(source, password) as rasterizer:
        return rasterizer.page_sizes()
